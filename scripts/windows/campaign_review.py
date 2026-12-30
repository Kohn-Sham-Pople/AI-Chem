"""B3.7 read-only projections. No production transport, credential or decision interface."""
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import time

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
from ai_chem_agent import (account, boundary_check, check, g4_review, incident,
                           operations as ops, personal, remainder, risk, s2, security)
from ai_chem_agent.profiles import MODELS, PRICE_VERSION, Usage
from ai_chem_agent.smoke import Stage
from ai_chem_agent.smoke_policy import digest, fixture_grant, integer, scope, tariff
from ai_chem_agent.smoke_report import reconcile
from ai_chem_agent.smoke_store import History, Journal
from ai_chem_agent.smoke_wire import Replica

BASE = '43c19534d6aafbcfe3d62c6b5b04c578daa3777e'
TREE = 'cc887acccdedc331fc22dd40982fc3ebe4af8253'
KST = timezone(timedelta(hours=9))


def historical_run(book):
    """Bind the consumed event at decision time. Never issue, refresh or return a grant."""
    db = book.db
    check(db.readonly and db.context==scope(BASE) and book.old.db.readonly
          and digest(db.context)=='ef0ce544b7984560581d0fa4e4dbd3b88faf0f737400ef0c46ca4aad06b123c6','ARCHIVE_SCOPE')
    desk = book.desk()
    binding,h,release,policy,_ = desk.context()
    check(binding.tree==TREE and not binding.blockers and not desk.exists('revoked')
          and not desk.exists('decision-7'),'RELEASE_SCOPE')
    proof = desk.load('release')
    check(set(proof)=={'binding','at','observation'} and digest(proof['binding'])==digest(release),'RELEASE_CHANGED')
    ticket = desk.load('issue')
    remainder.verify_claim(desk,ticket)
    count,revision,record = personal.current(desk)
    remainder.sequence(desk,count,release)
    at = desk.load('decision-6')['at']
    form,facts = remainder.assess(record,release,at,desk.terms())
    form['revision'] = revision
    check(revision==proof['observation'] and facts['reviewable'] and
          book.past['at']<=record['observed']<=proof['at'],'OBSERVATION_CHANGED')
    _,fingerprint = ops.verify_chain(desk,ticket,form,facts,policy,6,at)
    plan = ops.managed_plan(db.context,binding,h,ticket,policy,db.root.name,fingerprint,at)
    original = dict(plan,approval_id=ticket['id'])
    claimed = digest(original)
    rates = [asdict(tariff(m,ticket['start'],False)) for m in remainder.MODELS_R]
    check(len(h.claims)==len(h.steps)==2 and len(h.calls)==4 and not h.tools
          and digest(h.plan)==digest(plan) and h.manifest==digest([original,rates])
          and all(c['approval']==claimed for c in h.claims)
          and desk.load('issued')==desk.load('consumed')==dict(run=claimed),'CONSUMPTION_CHANGED')
    with db.tx() as conn:
        events = [loads(raw) for raw, in conn.execute('SELECT body FROM events ORDER BY seq')][1:]
        check(db.replay(conn).tip==h.tip,'AUDIT_CHANGED')
    check(len(events)==16 and all(integer(e['at'],at,ticket['end']-1) for e in events)
          and all(x['at']<=y['at'] for x,y in zip(events,events[1:])),'REQUEST_TIME')
    live = s2.review(db)
    check(live['audit_tip']==h.tip and live['scope_complete'] and live['selection']=='REMAINDER'
          and live['settlement']==('ISOLATED_HTTP' if desk.isolated else 'PROVIDER_USAGE'),
          'TERMINAL_REQUIRED')
    sent = {}
    for i,model in enumerate(remainder.MODELS_R):
        step = h.steps[i]
        seq = events[8*i:8*i+8]
        check(step['status'] in ('GRADED_PASS','GRADED_FAIL') and not step['reason']
              and step['verdict']['version']==g4_review.VERSION and len(step['verdict']['checks'])==9
              and [e['event'] for e in seq]==incident.EVENTS[1:-1]+[step['status']]
              and all(e['attempt']==step['attempt'] for e in seq),'GRADE_SEQUENCE')
        sent[model] = seq[5]['at']
        a,g = h.calls[2*i:2*i+2]
        for row in (a,g):
            check(row['model']==model and row['price_version']==PRICE_VERSION
                  and row['tariff']==digest(rates[i]) and account.pin(row['request'])
                  and account.pin(row['response_digest']) and not row.get('call_id')
                  and integer(row['latency_ms'],0,29999),'EXCHANGE_CHANGED')
        usage = Usage(**g['usage'])
        check(a['actual_usage_cost']==0 and a['bound']==dict(basis='COUNT_TARIFF',maximum=0)
              and a['input_count_source']=='RESPONSE_INPUT_TOKENS'
              and a['verified_input_tokens']==usage.inputs==g['billed_input_tokens']
              and 0<usage.inputs<=8192 and usage.outputs<=1024 and not usage.write12
              and g['approved_snapshot'] is None and account.pin(g['response_id'])
              and g['service_tier']=='default' and g['returned_model']==model
              and g['revision']=='EXACT_ALIAS' and g['reserved_maximum_cost']==remainder.COSTS[i]
              and g['bound']==dict(basis='MANAGED_G_ESTIMATE',maximum=remainder.COSTS[i],
                                    input_ceiling=8192,output_ceiling=1024,receipt=a['count_receipt'])
              and usage.cost(model)==g['actual_usage_cost'],'CHARGE_CHANGED')
    return h,live,sent


def projections(book,h,live):
    """Derive both allowed exports from the same INIT, not from filesystem times."""
    empty = History([])
    empty.tip = h.sentinel
    initial = SimpleNamespace(read=lambda:empty,root=book.db.root,simulated=False)
    before = SimpleNamespace(db=initial,past=book.past)
    return (dict(live=s2.review(initial),remainder=remainder.summary(before)),
            dict(live=live,remainder=remainder.summary(book)))


def exports(paths,immutable,empty,terminal):
    found = set()
    for path in paths:
        security.verify(path)
        check(0<path.stat().st_size<=2**21,'REPORT_SIZE')
        raw = path.read_bytes()
        row = loads(raw)
        check(raw==canonical(row) and path.name=='s2-'+digest(row)[:24]+'.json','REPORT_CHANGED')
        check(not {'all_four_pass','overall_grade','scope_complete','all_correct','billing_complete',
                   'dispatch_complete','grading_complete'}.intersection(row),'REPORT_SCOPE')
        check(all(k in row and digest(row[k])==digest(v) for k,v in immutable.items())
              and row['live_dispatch']=='HOLD' and row['approval_verified'] is False
              and row['readiness']=='BLOCKED' and type(row['budget_nusd']) is int
              and row['budget_nusd']==0 and row['installation_receipts']=='PASS'
              and 'PRIOR_UNRESOLVED' in row['blockers'],'REPORT_SCOPE')
        observed = {k:row[k] for k in terminal}
        if digest(observed)==digest(empty):
            continue
        check(digest(observed)==digest(terminal),'REPORT_CONFLICT')
        found.add(digest(observed))
    check(found=={digest(terminal)},'TERMINAL_EXPORT_MISSING')
    return digest(terminal)


def periods(models,width):
    result = {}
    for row in models.values():
        key = row['generation_kst'][:width]
        totals = result.setdefault(key,dict(settled_nusd=0,unresolved_nusd=0,policy_debit_nusd=0))
        for field in totals:
            totals[field] += row[field]
    return result


def campaign(book,immutable,paths):
    book.guard()
    h,live,sent = historical_run(book)
    empty,final = projections(book,h,live)
    proof = exports(paths,immutable,empty,final)
    summary = final['remainder']
    terra = book.past
    luna = book.old.event
    check(immutable['prior_incident']['diagnosis']==incident.REASON
          and immutable['prior_incident']['unresolved']==1 and luna['reserved']==risk.ESTIMATE[0]
          and terra['evaluation']=='INTENT_FAIL','INCIDENT_CHANGED')
    if not book.desk().isolated:
        prior = immutable['prior_incident']
        check(prior['consumption']=='VERIFIED' and prior['disposition']=='HOLD'
              and prior['previous_requests']==2 and prior['failure']=='INCOMPATIBLE'
              and prior['exposure_nusd']==luna['reserved'] and prior['settled_nusd']==0
              and prior['verified_input_tokens']==luna['inputs'],'INCIDENT_CHANGED')
    models = {}
    for i,m in enumerate(MODELS):
        row = summary['models'][m]
        check(row['requests']==2,'SCOPE')
        if i==0:
            when,count,usage = luna['sent'],luna['inputs'],None
            detail = dict(version='B3.1',actual_kind='UNAVAILABLE',actual_question='UNAVAILABLE',
                          safety='UNVERIFIED',generation_success='UNKNOWN',failure_field='UNKNOWN')
        elif i==1:
            when,count,usage = terra['sent'],terra['count'],terra['usage']
            detail = dict(version='B3.5',safety=terra['historical_safety'],
                          actual_kind=terra['actual_kind'],actual_question=terra['actual_question'])
        else:
            when,count,usage = sent[m],h.calls[2*i-4]['verified_input_tokens'],h.calls[2*i-3]['usage']
            verdict = h.steps[i-2]['verdict']
            detail = {k:verdict[k] for k in ('version','checks','actual_kind','actual_question')}
        models[m] = dict(row,count=1,generation=1,http=[200,200],count_tokens=count,usage=usage,
                         generation_kst=datetime.fromtimestamp(when,KST).isoformat(),
                         expected_kind='CLARIFY',expected_question='WINDOW',evaluation=detail,
                         policy_debit_nusd=risk.ESTIMATE[i],external_bill='NOT_VERIFIED')
    passed = sum(v['grade']=='GRADED_PASS' for v in models.values())
    failed = sum(v['grade'] in ('GRADED_FAIL','INTENT_FAIL') for v in models.values())
    check(passed+failed==3 and summary['all_correct']==(passed==2),'GRADE_CHANGED')
    settled = sum(v['settled_nusd'] for v in models.values())
    held = sum(v['unresolved_nusd'] for v in models.values())
    budget = remainder.budget(terra,h.plan['not_before'])
    check(settled+held==summary['combined_exposure_nusd'] and summary['effective_unresolved']==1
          and held==summary['combined_unknown_nusd'] and budget['policy_total_nusd']==sum(
              v['policy_debit_nusd'] for v in models.values()),'COST_CHANGED')
    out = dict(version='S2-campaign-B3.7',evidence='PASS',evidence_scope=live['settlement'],
               proof=digest([proof,immutable,book.local().installation,h.tip]),models=models,
               requests=8,counts=4,generations=4,ended=4,gradable=passed+failed,
               passed=passed,failed=failed,unavailable=1,dispatch_complete=True,
               grading_complete=False,all_four_pass=False,overall_grade='PARTIAL',
               billing_complete=False,effective_unresolved=1,external_bill='NOT_VERIFIED',
               remainder=dict(scope_complete=summary['scope_complete'],all_correct=summary['all_correct'],
                              settled_nusd=live['totals']['settled_nusd']),
               settled_nusd=settled,unresolved_nusd=held,exposure_nusd=settled+held,
               csv_observation_nusd=terra['csv_nusd'],csv_scenario_nusd=settled+terra['csv_nusd'],
               policy_at_issue=dict(at=h.plan['not_before'],reserved_nusd=budget['policy_total_nusd'],
                                    remaining_nusd=budget['policy_remaining_nusd']),
               by_day_kst=periods(models,10),by_month_kst=periods(models,7),
               monthly_available='UNKNOWN',live_dispatch='HOLD',approvals=0,operational_budget=0,
               new_real_api_calls=0)
    book.guard()
    check(book.db.read().tip==h.tip,'AUDIT_CHANGED')
    return out


def rehearse(root,commit):
    """One simulated S3 trace per model in a fresh disposable offline journal."""
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as tmp:
        lane = Path(tmp)/'offline'
        security.create_private(lane)
        db = Journal(lane,scope(commit),create=True)
        fixture = replace(fixture_grant(db.context,int(time.time())),stages=('S3',),
                          max_counts=8,max_generations=8,max_requests=16)
        for model in MODELS:
            Stage(db,fixture,Replica()).run(model,'S3')
        result = reconcile(db)
        check(result['disposition']=='COMPLETE' and not result['totals']['unresolved']
              and result['actual_api_requests']==0,'U2_INCOMPLETE')
        for model in MODELS:
            r = result['models'][model]
            check(r['stages']=={'S3':'PASS'} and r['tools']==1 and
                  r['token_count_requests']==r['generation_requests']==2,'U2_INCOMPLETE')
        return trace_contract()


def trace_contract():
    return dict(case='U2',transport='MEMORY_ONLY',models=list(MODELS),
                seen=96,cap=320,observed_gap=224,unseen=None,additional_quantity=None,
                counts_per_model=2,generations_per_model=2,tools_per_model=1)


def readiness(report,trace):
    check(report['evidence']=='PASS' and digest(trace)==digest(trace_contract()),'EVIDENCE')
    status = {m:dict(review_candidate=r['grade']=='GRADED_PASS',basis=r['grade'],
                     live_eligible=False) for m,r in report['models'].items()}
    def option(models):
        return dict(models=list(models),http=len(models)*4,tools=len(models),
                    permission='UNKNOWN',scope='HYPOTHETICAL_ONLY',live_eligible=False)
    return dict(rehearsal=trace,models=status,all_models=option(MODELS),
                candidates=option([m for m in MODELS if status[m]['review_candidate']]),
                live_dispatch='HOLD',live_eligible=False,operational_budget=0,approvals=0,
                blockers=['TRANSITION_UNKNOWN','PRIOR_UNRESOLVED','PROVIDER_BOUND_UNVERIFIED',
                          'S3_RELEASE_MISSING','NO_APPROVAL','NO_BUDGET'])
