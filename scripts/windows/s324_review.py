"""One row per historical session, never one debit per report or ledger copy."""
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from ai_chem_agent import check
from ai_chem_agent.profiles import MODELS, Usage, PRICE_VERSION
from ai_chem_agent.smoke_policy import digest, S2_MATRIX
from ai_chem_input.provenance import sha256
from ai_chem_input.config import loads

PIN = '2540e1d61c2f6d9bbab47b4455c13cfa7ca8895be0265b8a152e7b1ea89b95d0'
STAGES = ('S2', 'S3', 'S4', 'S5')
SOL, ASTRA = PAIR = MODELS[-2:]
PASS = 'GRADED_PASS'
WRONG = ('INTENT_FAIL', 'GRADED_FAIL')
CASES = dict(S2=('G4',), S3=('U2',), S4=('S2', 'R1'), S5=('P1',))


def rules():
    raw = (Path(__file__).resolve().parents[2]/'docs/phase_2/ei_c2_b4_b324_rules.json').read_bytes()
    check(sha256(raw) == PIN, 'RULES')
    return loads(raw)


def natural(n):
    check(type(n) is int and n >= 0, 'INTEGER_UNIT')
    return n


def attempt(stage, case, model, version, source, authority, index, http, tools, grade,
            execution, paid, pending, reason, turns, sequence, **detail):
    check(model in MODELS and case in CASES[stage] and natural(http) == len(sequence)
          and http % 2 == 0 and natural(tools) <= http//2, 'SCOPE')
    check(natural(paid) == sum(natural(t['amount']) for t in turns)
          and len(turns) + int(bool(natural(pending))) == http//2, 'TURN_TOTAL')
    for t in turns:
        check(Usage(**t['usage']).cost(model) == t['amount'], 'PRICE')
        natural(t['at'])
    check(grade in (PASS, *WRONG, 'UNAVAILABLE', 'NOT_RUN') and
          (grade != PASS or (http and execution == 'COMPLETE' and not pending)), 'GRADE')
    kind = {None: None, 'TIMEOUT': 'TIMEOUT_ORIGIN_UNKNOWN', 'VIEW_VALUE': 'MODEL_VIEW',
            'TOOL_CHARGE_UNKNOWN': 'BILLING_UNKNOWN', 'INTENT_FAIL': 'MODEL_INTENT',
            'TOOL_ECHO': 'HOST_VALIDATION', 'UNSUPPORTED_OUTPUT_SCHEMA': 'HOST_VALIDATION',
            'TOOL_ARGUMENTS': 'HOST_VALIDATION'}.get(reason, 'UNKNOWN')
    return dict(stage=stage, case=case, model=model, version=version, source=source,
                session=digest([authority,index]), requests=[digest([authority,i]) for i in sequence],
                sequence=list(sequence), http=http, tools=tools, grade=grade, execution=execution,
                paid=paid, pending=pending, stop=reason, category=kind, turns=turns, **detail)


def early(s2, s3):
    check(s2['version']=='S2-campaign-B3.7' and s2['evidence']=='PASS' and
          s2['overall_grade']==s3['status']=='PARTIAL' and s3['audit_pass'] is True
          and s2['csv_observation_nusd']==106900 and set(s2['models'])==set(MODELS), 'SUMMARY')
    items = []
    for i,m in enumerate(MODELS):
        r = s2['models'][m]
        at = datetime.fromisoformat(r['generation_kst'])
        check(at.tzinfo and r['http']==[200,200] and r['grade']==
              ('UNAVAILABLE','INTENT_FAIL',PASS,PASS)[i], 'G4')
        paid = r['settled_nusd']
        usage = r['usage']
        check((usage is None) == (i==0) and (not usage or usage['inputs']==r['count_tokens']), 'G4_USAGE')
        when = int(at.timestamp())
        turns = [dict(at=when,amount=paid,usage=usage)] if usage else []
        items.append(attempt('S2','G4',m,('B3.1','B3.5','B3.6','B3.6')[i],digest(s2),
                             s2['proof'],i,2,0,r['grade'],'COMPLETE' if usage else 'UNAVAILABLE',
                             paid,r['unresolved_nusd'],('INCOMPATIBLE','INTENT_FAIL',None,None)[i],
                             turns,[2*i,2*i+1], at=when, matrix=S2_MATRIX, count_inputs=[r['count_tokens']],
                             grader=str(r['evaluation']['version'])))
    check(sum(r['paid'] for r in items)==s2['settled_nusd']==s3['s2']['settled']
          and sum(r['pending'] for r in items)==s2['unresolved_nusd']==s3['s2']['pending'], 'S2_TOTAL')
    check([(r['version'],r['model']) for r in s3['events']]==[
        ('B3.8',SOL),('B3.9',ASTRA),('B3.12a',SOL),('B3.14',SOL),('B3.15',ASTRA)],'U2_ORDER')
    for r in s3['events']:
        turns = [dict(at=t['at'],amount=t['amount'],usage=t['usage']) for t in r.get('turns',[])]
        items.append(attempt('S3','U2',r['model'],r['version'],r['report'],r['tip'],0,r['attempts'],
                             r['tools'],r['grade'],'COMPLETE' if 'complete' in r else 'PARTIAL',
                             r['settled'],r['held'],r['stop'],turns,range(r['attempts']),
                             at=r['at'], grader=r['rule']))
    check(len(items)==9 and [r['stop'] for r in items[4:]]==
          ['TOOL_ECHO','TOOL_CHARGE_UNKNOWN','UNSUPPORTED_OUTPUT_SCHEMA',None,None], 'S3_HISTORY')
    check([sum(x[k] for x in items[4:]) for k in ('paid','pending','http','tools')]==
          [s3[k] for k in ('settled','pending','http','tools')], 'S3_TOTAL')
    return items


def sessions(report, rows, lane):
    check(report['lane']==lane and report['consumed'] is True and report['revoked'] is False
          and not report['released_prior'] and report['tip']==digest(rows), 'HISTORY')
    sent = [r for r in rows if r['kind']=='attempt']
    replies = [r for r in rows if r['kind']=='response']
    charges = [r for r in rows if r['kind']=='cost']
    reserves = [r for r in rows if r['kind']=='reserve']
    seq = list(range(report['http']))
    check(all([x['seq'] for x in group]==seq for group in (sent,reserves,replies))
          and all(x['status']==200 for x in replies)
          and [x['seq'] for x in charges]==seq[1::2], 'HTTP_CHAIN')
    counts = [r for r in rows if r['kind']=='count']
    check([x['seq'] for x in counts]==seq[::2] and
          all(x['tokens']==y['usage']['inputs'] for x,y in zip(counts,charges)), 'COUNT_BINDING')
    out = []
    pos = 0
    for i,r in enumerate(report['sessions']):
        end = pos + r['http']
        ids = seq[pos:end]
        check(all((x['model'],x['case'])==(r['model'],r['case']) for x in reserves[pos:end]), 'SESSION')
        turns = [dict(at=sent[x['seq']]['at'],amount=x['amount'],usage=x['usage'])
                 for x in charges[pos//2:end//2]]
        check([t['usage'] for t in turns]==r['usage'], 'TURN_BINDING')
        stop = report['stop'] or {}
        metrics = {k:[natural(n) for n in r[k]] for k in ('generation_us','count_us','local_us')}
        check(len(metrics['generation_us'])==len(metrics['count_us'])==len(turns), 'HTTP_DURATION')
        version = report.get('version','B3.18')
        out.append(attempt(report['stage'],r['case'],r['model'],version,digest(report),report['grant'],i,
                           r['http'],r['evidence_verified'],r['evaluation'],r['execution'],r['settled'],
                           r['pending'],stop['reason'] if stop.get('session')==i+1 else None,turns,ids,
                           session_digest=digest(r), matrix=report.get('matrix'), grader=r.get('grade_source'),
                           bindings=[digest(x['binding']) for x in reserves[pos:end:2]],
                           session_ns=natural(r['session_ns']) if 'session_ns' in r else None, **metrics))
        pos = end
    check(pos==report['http'] and sum(r['tools'] for r in out)==report['tools']==
          sum(x['kind']=='tool' for x in rows) and sum(r['paid'] for r in out)==report['settled']
          and sum(r['pending'] for r in out)==report['unresolved']==0, 'SESSION_TOTAL')
    return out


def ratio(n,d):
    return f'{n}/{d}' if d else 'N/A'


def stats(rows, slots):
    attempted = sum(bool(r['http']) for r in rows)
    passed = sum(r['grade']==PASS for r in rows)
    wrong = sum(r['grade'] in WRONG for r in rows)
    picked = sum(r['selected'] for r in rows)
    return dict(attempted=attempted, unsent=len(rows)-attempted, not_attempted_cases=slots-len({
        (r['model'],r['case']) for r in rows if r['http']}),
        complete=sum(r['execution']=='COMPLETE' for r in rows), graded=passed+wrong, passed=passed,
        wrong=wrong, unavailable=attempted-passed-wrong, unresolved=sum(bool(r['pending']) for r in rows),
        accuracy=ratio(passed,passed+wrong), success=ratio(passed,attempted), coverage=ratio(picked,slots),
        **{k:sum(r[k] for r in rows) for k in ('http','tools','paid','pending')})


def commitments(b):
    month,campaign = (natural(b['values'][k]) for k in ('month','campaign'))
    applied = sum(map(natural,b['qualified'].values()))
    check(len(b['qualified'])==7 and applied==b['eligible']==b['applied'] and b['mode']=='PROVEN'
          and month-applied==b['monthly'] and b['key']-b['monthly']==b['remaining_internal']
          and b['proposed']['campaign']-campaign==b['table']['campaign'][-1]
          and b['released']==0, 'RESERVATIONS')
    return dict(gross=month, qualified_s4=len(b['qualified']), excluded=applied,
                historical_month=b['monthly'], historical_key=b['key'], internal_room=b['remaining_internal'],
                campaign=campaign, campaign_room=b['table']['campaign'][-1], current_available='UNKNOWN',
                utc_month=b['prior']['utc_month'], kst_day=b['prior']['kst_day'], daily=b['values']['daily'])


def reconcile(s1,s2,s3,archives,lane,level):
    rule = rules()
    check((level=='SYNTHETIC' and lane=='memory') or
          (lane=='operator' and level in ('SUMMARY_ONLY','LEDGER_REPLAY')), 'EVIDENCE_CLASS')
    check(lane in ('operator','memory') and len(archives)==6, 'SCOPE')
    check(s2['evidence_scope']==('PROVIDER_USAGE' if lane=='operator' else 'ISOLATED_HTTP'),'LANE')
    items = early(s2,s3)
    reports = [r for r,_ in archives]
    last = reports[-1]
    for i,(report,events) in enumerate(archives,18):
        check(report.get('version','B3.18')==f'B3.{i}' and report['stage']==('S4' if i<22 else 'S5'), 'VERSION')
        items.extend(sessions(report,events,lane))
        check(sum(r['paid'] for r in items)==report['combined_paid'] and
              sum(r['pending'] for r in items)==report['combined_pending'] and
              report['exposure']==report['combined_paid']+report['combined_pending'], 'CUMULATIVE')
    check([r['stop']['reason'] if r['stop'] else None for r in reports]==
          ['TOOL_ARGUMENTS','TIMEOUT','VIEW_VALUE',None,'COMPOUND',None],'STOP_HISTORY')
    check(Counter(r['kind'] for r in archives[-1][1])==rule['events'] and last['assessment_complete']
          and last['all_correct'] and last['disposition']=='COMPLETE' and last['terminated_normally']
          and last['s4']==reports[-2]['s4'], 'B323_COMPLETE')
    check(len({r['session'] for r in items})==len(items) and
          len({q for r in items for q in r['requests']})==sum(r['http'] for r in items), 'DUPLICATE')
    cells = last['s4']['cells']
    chosen = []
    for r in items:
        r['selected'] = r['model'] in PAIR and r['version']==rule['selection'][r['case']][PAIR.index(r['model'])]
        if r['selected']:
            check(r['grade']==PASS and r['execution']=='COMPLETE','SELECTION')
            chosen.append(r)
            if r['stage']=='S4':
                check(any((c['attempt'],c['source'],c['session_digest'],c['original_cost'],c['model'],c['case'])==
                          (r['session'],r['source'],r['session_digest'],r['paid'],r['model'],r['case'])
                          for c in cells), 'S4_LINK')
            if r['stage']=='S5':
                check(round(Decimal(r['session_ns'])/10**6)==(100281,100469)[PAIR.index(r['model'])], 'P1_TIME')
    check(len(cells)==4 and len(chosen)==10 and len({(r['case'],r['model']) for r in chosen})==10,'PAIRS')
    for item in items:
        item['evidence'] = level
        item['request_scope'] = 'SUMMARY_ORDINAL' if item['stage'] in ('S2','S3') else 'JOURNAL_SEQ'
    sums = {m:sum(r['paid'] for r in chosen if r['model']==m) for m in PAIR}
    stages = {}
    for k in STAGES:
        rows = [r for r in items if r['stage']==k]
        stages[k] = dict(stats(rows,len(CASES[k])*4), models={
            m:stats([r for r in rows if r['model']==m],len(CASES[k])) for m in MODELS},
            status={'S2':'PARTIAL','S3':'PARTIAL','S4':'MIXED_SELECTED_PASS','S5':'SELECTED_PASS'}[k])
    held = [dict(session=r['session'],model=r['model'],amount=r['pending']) for r in items if r['pending']]
    total = stats(items,20)
    cost = dict(unit='nUSD', tariff=PRICE_VERSION, paid=total['paid'], pending=total['pending'],
                exposure=last['exposure'], unresolved=held, released=0, new=0, selected=sums,
                nonselected=total['paid']-sum(sums.values()), last_only=last['settled'],
                historical=commitments(last['budget']), luna_observation_only=s2['csv_observation_nusd'],
                settlement='NOT_PERFORMED', final_bill='NOT_VERIFIED')
    check(len(held)==4 and sum(sums.values())+cost['nonselected']==total['paid']
          and cost['exposure']==total['paid']+total['pending'],'EXPOSURE')
    check(all(type(r.get('grader')) in (str,type(None)) for r in items),'GRADER')
    references = [dict(version=r.get('version','B3.18'),result=digest(r),tip=r['tip'],events=len(events),
                       copies=2,counted=1,unit='JOURNAL',monthly_deduction_allowed=i<3)
                  for i,(r,events) in enumerate(archives)]
    return dict(scope=rule['scope'],rules=PIN,lane=lane,evidence=level,s1=s1,stages=stages,total=total,
                unresolved_scope='S2–S5', reference='DOCUMENT_ONLY', unobserved='UNKNOWN',
                journals=references,attempts=items,selected=[r['session'] for r in chosen],cost=cost,
                ratio=str((Decimal(sums[ASTRA])/sums[SOL]).quantize(Decimal('.01'))),
                source=digest([s1,s2,s3,[digest(r) for r in reports]]), live_dispatch='HOLD',new_real_api_calls=0)
