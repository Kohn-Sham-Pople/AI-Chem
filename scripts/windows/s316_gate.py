"""Admission analysis only. No method returns a grant, releases money or opens a channel."""
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from ai_chem_agent import check, profiles, risk, smoke_policy, key_limit
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_agent.smoke_store import day
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s315_policy as p
from s316_history import PARENT, TREE, SOL, ASTRA
from s316_matrix import MODELS, CASES, COUNTS, OPTIONS, OUTPUT

ROOT = 'AI-Chem-B4-B3-16'
DOC = Path(__file__).resolve().parents[2]/'docs/phase_2'
BASE = DOC/'ei_c2_b4_b316_policy'
PIN = '879cc1d5ba8ece8a6e270bf4326c156dff742faa0419713aff2c0181049afaa4'
TEXT = 'c257ab6f85cd1484cb6b442e2171a7530b1da51dfd14dd3474efaaa88a92b51f'
MATRIX = '987ec4a2ea70102a126f32f53786f4cfaae19a34338f11d2c05c4a683ebb4c7c'
BLOCKS = ['S2_PARTIAL','S3_PARTIAL','FOUR_UNRESOLVED','NO_S4_TRANSITION',
          'PRIOR_GRANTS_SPENT','NO_S4_RELEASE','NO_S4_APPROVAL','NO_S4_BUDGET',
          'PROVIDER_BOUND_UNVERIFIED','CURRENT_RATES_AND_COUNT_UNVERIFIED',
          'TOKEN_COUNTS_UNMEASURED','ACCOUNT_AND_KEY_UNKNOWN','RECENT_ACTIVITY_UNKNOWN',
          'BALANCE_AND_ADJUSTMENTS_UNKNOWN','EXTERNAL_BILL_NOT_VERIFIED']


def reference():
    return {m:digest(asdict(smoke_policy.tariff(m,1798329600,False))) for m in MODELS}


def specification():
    previous = p.policy()
    check(previous['limits']==p.base.check_files()['ceilings_nusd'] and
          previous['monthly_key']==key_limit.CAP and previous['active'] is False and
          previous['s4'] is False and previous['price']==profiles.PRICE_VERSION,'SOURCE_LIMITS')
    return dict(version='B3.16',parent=PARENT,tree=TREE,policy=p.PIN,text=p.TEXT,
                stage='S4',mode='MEMORY_ONLY',authority=False,adoptable=False,
                contract=smoke_policy.contracts.PIN,matrix=MATRIX,cases=list(CASES),
                options={k:list(v) for k,v in OPTIONS.items()},counts=list(COUNTS),output=OUTPUT,
                baseline=2048,smoke_input_limit=8192,price=profiles.PRICE_VERSION,tariffs=reference(),
                limits=previous['limits'],monthly_key=key_limit.CAP,blockers=BLOCKS,
                default='STRICT',provider_bound='UNVERIFIED',operational_budget=0,live_dispatch='HOLD',
                ranking='HOLD',s4_live='HOLD',released_prior=0,retry=False)


def artifacts():
    raw,md = (BASE.with_suffix(ext).read_bytes() for ext in ('.json','.md'))
    matrix = (DOC/'ei_c2_b4_b316_matrix.json').read_bytes()
    check(sha256(raw)==PIN and sha256(md)==TEXT and sha256(matrix)==MATRIX and
          md.count(b'~~~json\n'+raw+b'~~~')==1,'B316_DIGEST')
    check(canonical(specification())==canonical(loads(raw)),'POLICY_SCOPE')
    return loads(matrix)


def matrix_bytes(matrix):
    import json
    return (json.dumps(matrix,sort_keys=True,indent=2)+'\n').encode('ascii')


def plans(matrix):
    check(sha256(matrix_bytes(matrix))==MATRIX and matrix['scope']=='SYNTHETIC_ONLY' and
          matrix['real_calls']==0 and matrix['authority'] is False,'REHEARSAL_MATRIX')
    rows = matrix['rows']
    check([(r['model'],r['case'],r['turn']) for r in rows]==
          [(m,k,t) for m in MODELS for k in CASES for t in (1,2,3)],'SESSION_ORDER')
    result = {}
    for name,models in OPTIONS.items():
        subset = [r for r in rows if r['model'] in models]
        tools = sum(r['tool'] is not None for r in subset)
        check(tools==4*len(models) and len(subset)==6*len(models) and
              all(r.get('grade')=='FIXTURE_PASS' for r in subset if r['turn']==3),'S4_VOLUME')
        result[name] = dict(scope='ONE_MATRIX' if name=='ALL' else 'SUBSET_ONLY',
                            sessions=len(models)*2,counts=len(subset),generations=len(subset),
                            http=2*len(subset),tools=tools)
    return result


def commitments(report,prior):
    # Campaign/day/month use gross commitments. The S3 model ledger uses
    # settled S2 charges or the full unresolved Luna reservation, once each.
    history = prior['history']
    events = report['events']
    check([x['model'] for x in history]==list(MODELS) and
          tuple(r['debit'] for r in history)==risk.ESTIMATE and
          [x['paid']+x['held'] for x in history]==[2560000,604000,1126000,4952000],
          'S2_COMMITMENTS')
    initial = p.base.check_files()
    split = {m:2*initial['matrix'][m]['reserve_each'] for m in (SOL,ASTRA)}
    stages = [split,{ASTRA:p.astra.TOTAL},{SOL:p.parent.previous.old.TOTAL},
              {SOL:p.parent.TOTAL},{ASTRA:p.TOTAL}]
    models = {x['model']:x['paid']+x['held'] for x in history}
    ledger = [(r['sent'],r['debit']) for r in history]
    check(len(events)==5 and max(at for at,_ in ledger)<=events[0]['at'],'HISTORY_TIME')
    for event,part in zip(events,stages):
        ledger.append((event['at'],sum(part.values())))
        for model,value in part.items():
            models[model] += value
    check(sum(v for _,v in ledger[4:])==614400000 and sum(v for _,v in ledger)==898560000
          and models[SOL]==p.parent.CAP and models[ASTRA]==p.CHANGES['model'],'HISTORICAL_LIMITS')
    return ledger,models


def difference(value,cap):
    check(integer(value,0,10**14) and integer(cap,0,10**14),'LIMIT_TYPE')
    return max(0,value-cap)


def period(ledger,now):
    check(integer(now,max(t for t,_ in ledger),2**40),'CLOCK_REVERSED')
    month = datetime.fromtimestamp(now,timezone.utc).strftime('%Y%m')
    start,end = key_limit.month_window(month)
    return dict(utc_month=month,kst_day=day(now),clear_window=start<=now<now+3600<=end,
                month=sum(v for t,v in ledger if t>=start-26*3600),
                daily=sum(v for t,v in ledger if day(t)==day(now)),
                campaign=sum(v for _,v in ledger))


def project(report,prior,matrix,now):
    volumes = plans(matrix)
    ledger,used = commitments(report,prior)
    check(now>=report['events'][-1]['complete'],'CLOCK_REVERSED')
    window = period(ledger,now)
    limits = p.check_files()['limits']
    model_caps = dict(zip(MODELS,limits['models']))
    rates = {m:digest(asdict(smoke_policy.tariff(m,now,False))) for m in MODELS}
    blocks = list(BLOCKS)
    if rates!=reference():
        blocks.append('PRICE_CHANGED')
    if not window['clear_window']:
        blocks.append('AMBIGUOUS_MONTH')
    scenarios = {}
    for mode in ('flat_2048','replica','smoke_8192'):
        amounts = {}
        for model in MODELS:
            rows = [r for r in matrix['rows'] if r['model']==model]
            turns = [profiles.maximum(model,dict(flat_2048=2048,replica=r['tokens'],smoke_8192=8192)[mode],
                                      OUTPUT) for r in rows]
            if mode=='replica':
                check(turns==[r['reserved_nusd'] for r in rows],'RESERVE_CHANGED')
            amounts[model] = turns
        options = {}
        for name,models in OPTIONS.items():
            new = {m:sum(amounts[m]) for m in models}
            total = sum(new.values())
            combined = {m:used[m]+v for m,v in new.items()}
            largest = max(max(amounts[m]) for m in models)
            values = dict(request=largest,stage=total,**{k:window[k]+total for k in ('month','daily','campaign')})
            gaps = {k:difference(v,key_limit.CAP if k=='month' else limits[k]) for k,v in values.items()}
            gaps.update({m:difference(n,model_caps[m]) for m,n in combined.items()})
            faults = ['LIMIT_'+k for k,v in gaps.items() if v]
            if mode=='flat_2048':
                faults.append('FOLLOWUP_EXCEEDS_ASSUMPTION')
            if name!='ALL':
                faults.append('SUBSET_NEEDS_SEPARATE_SCOPE')
            options[name] = dict(volumes[name],new=new,cumulative=combined,values=values,shortfall=gaps,
                                 blocks=blocks+faults,budget_eligible=False,live_eligible=False)
        scenarios[mode] = options
    return dict(prior=window,prior_models=used,internal_headroom=key_limit.CAP-window['month'],
                provider_balance='UNKNOWN',price_scope='REFERENCE_ONLY',scenarios=scenarios,
                audit_pass=report['audit_pass'],rehearsal_pass=True,contract_eligible=False,
                budget_eligible=False,live_eligible=False,live_dispatch='HOLD',s4_live='HOLD',
                ranking='HOLD',operational_budget=0,real_calls=0)
