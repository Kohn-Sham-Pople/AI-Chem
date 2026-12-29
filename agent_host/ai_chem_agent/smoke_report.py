"""S6 is local even for an incomplete stage. No raw responses, arguments or bearer material."""
import csv
import io
import json

from ai_chem_input.early_integration import contracts
from ai_chem_input.provenance import canonical
from . import check, tariff_evidence
from .profiles import MODELS
from .smoke_policy import STAGES, estimate, volumes, schedule
from .smoke_store import exposure


def totals(rows):
    sent = [r for r in rows if r['dispatch']!='NOT_STARTED']
    counts = [r for r in sent if r['category']=='count']
    uncertain = [r for r in rows if r['cost_status']!='SETTLED']
    outstanding = sum(exposure(r) for r in uncertain if r['cost_status']=='RESERVED')
    unknown = sum(exposure(r) for r in uncertain if r['cost_status']=='USAGE_UNKNOWN')
    incidents = [r for r in uncertain if r['cost_status']=='OVER_LIMIT']
    held = sum(map(exposure,incidents))
    check(outstanding+unknown+held==sum(map(exposure,uncertain)),'EXPOSURE')
    return dict(outstanding_reserved_nusd=outstanding,unknown_exposure_nusd=unknown,
                incident_exposure_nusd=held,over_limit=len(incidents),
                over_limit_observed_nusd=sum(r['actual_usage_cost'] for r in incidents),
                exposure_nusd=sum(map(exposure,rows)),
                token_count_requests=len(counts),generation_requests=len(sent)-len(counts),
                total_provider_requests=len(sent),possibly_sent=sum(r['dispatch']=='POSSIBLE' for r in sent),
                token_count_failures=sum(r['cost_status']!='SETTLED' for r in counts),
                count_response_latency_ms=[r.get('latency_ms') for r in counts],
                usage={k:sum(r.get('usage',{}).get(k,0) for r in rows)
                       for k in ('inputs','outputs','reasoning','cached','write30','write12')},
                reserved_nusd=sum(r['reserved_maximum_cost'] for r in rows),
                settled_nusd=sum(r['actual_usage_cost'] for r in rows if r['cost_status']=='SETTLED'),
                pending_nusd=sum(map(exposure,uncertain)),unresolved=len(uncertain),
                external_bill='NOT_VERIFIED')


def reconcile(journal):
    h = journal.read()
    check(len({(r['attempt'],r['key'],r['turn'],r['category']) for r in h.calls})==len(h.calls)
          and len({s['attempt'] for s in h.steps})==len(h.steps),'DUPLICATE')
    result = {}
    for step in h.steps:
        m,s = step['model'],step['stage']
        slots = result.setdefault(m,{})
        check(s not in slots,'DUPLICATE')
        slots[s] = step['status']
        if step['status'] not in ('PASS','GRADED_PASS','GRADED_FAIL'):
            continue
        rows = [r for r in h.calls if r['attempt']==step['attempt']]
        t = totals(rows)
        check((t['token_count_requests'],t['generation_requests'])==volumes(s)
              and not t['unresolved'] and all(r['dispatch']=='REPLIED' and
              r['settlement_difference']==r['actual_usage_cost']-r['reserved_maximum_cost']<=0
              and r['latency_ms']>=0 for r in rows),'RECONCILE')
        tools = [e for e in h.tools if e['attempt']==step['attempt']]
        check([e['call_id'] for e in tools]==[r['call_id'] for r in rows if 'call_id' in r],
              'AUDIT')
        for i,r in enumerate(rows):
            if r['category']=='generation':
                prev = rows[i-1]
                check(i and prev['category']=='count' and prev['binding']==r['binding'] and
                      r['bound']['receipt']==prev['count_receipt'] and
                      prev['verified_input_tokens']==r['counted_input_tokens']==r['billed_input_tokens'],
                      'RECONCILE')
    for i,r in enumerate(h.calls):
        if r['category']=='generation':
            prev = h.calls[i-1]
            check(i and prev['category']=='count' and prev['cost_status']=='SETTLED'
                  and all(prev[key]==r[key] for key in
                          ('attempt','stage','model','key','turn','binding','tariff'))
                  and r['bound']['receipt']==prev['count_receipt']
                  and prev['verified_input_tokens']==r['counted_input_tokens'], 'COUNT_BINDING')
    models = {}
    for model,stages in result.items():
        attempts = {s['attempt'] for s in h.steps if s['model']==model}
        models[model] = dict(stages=stages,tools=sum(t['attempt'] in attempts for t in h.tools),
                             **totals([r for r in h.calls if r['model']==model]))
    ordered = schedule(h.plan['models'],h.plan['stages']) if h.plan else []
    complete = bool(ordered and not h.held and len(h.steps)==len(ordered))
    next_stage = ordered[len(h.steps)] if ordered and not complete and not h.held else None
    remaining = h.plan['total_limit']-h.plan.get('prior_nusd',0)-sum(map(exposure,h.calls)) if h.plan else None
    t = totals(h.calls)
    if h.plan and not t['over_limit']:
        check(remaining>=0, 'BUDGET')
    return dict(incident='OVER_LIMIT' if t['over_limit'] else None,
                lane=journal.root.name,audit_tip=h.tip,disposition='HOLD' if h.held else
                ('COMPLETE' if complete else 'PARTIAL'),models=models,steps=h.steps,
                full_replay=all(result.get(m)==dict.fromkeys(STAGES,'PASS') for m in MODELS),
                next_in_scope=next_stage,remaining_nusd=remaining,
                totals=t,automatic_retry=False,live_dispatch='HOLD',
                guards=contracts.guards(),evaluation='NOT_RUN',duplicate_attempts=0,
                provider_replays=sum(s.get('reason')=='REPLAY' for s in h.steps),
                actual_api_requests=0 if journal.simulated else None,
                actual_cost_usd=0 if journal.simulated else None)


def plan(context):
    for model in MODELS:
        tariff_evidence.price_pin(model)
    fee = tariff_evidence.count_fee_usd()
    return dict(context=context,stages=STAGES,example=estimate(count_fee=int(fee)),budget_nusd=0,
                standard=tariff_evidence.CARDS, counting=tariff_evidence.COUNT,
                generation_cost_bound='UNVERIFIED',budget_reservation_permitted=False,
                live_api_approval=False,authorization='APPROVAL_REQUIRED',
                synthetic_only=True,stored='usage, digests, status, timing and cost only')


def documents(db, readiness):
    h = db.read()
    summary = reconcile(db)
    check(summary['audit_tip']==h.tip,'AUDIT_CHANGED')
    meta = dict(context=db.context,lane=db.root.name,audit_tip=h.tip)
    results = [dict(requested_model=r['model'],returned_model=r.get('returned_model'),
                    approved_snapshot=r.get('approved_snapshot'),revision=r.get('revision'),
                    returned_digest=r.get('returned_digest'),stage=r['stage'],case=r['key'],
                    turn=r['turn'],category=r['category'],seq=r['seq'],basis=r['bound']['basis'],
                    dispatch=r['dispatch'],cost_status=r['cost_status'],failure=r.get('failure'),
                    cost_class=('UNKNOWN_EXPOSURE' if r['cost_status']=='USAGE_UNKNOWN' else
                                r['cost_status'] if r['cost_status']!='SETTLED' else
                                'FIXTURE_SETTLEMENT' if db.simulated else 'ACTUAL_SETTLEMENT'),
                    http=r.get('http'),response_digest=r.get('response_digest'),
                    response_id_hash=r.get('response_id'),request_id_hash=r.get('request'),
                    tariff_digest=r['tariff'],service_tier=r.get('service_tier'),
                    response_status=r.get('response_status'),incomplete_reason=r.get('incomplete_reason'),
                    request_binding=r['binding'],reservation_id=[r['attempt'],r['seq']],
                    latency_ms=r.get('latency_ms'),
                    counted_input_tokens=r.get('verified_input_tokens',r['counted_input_tokens']),
                    generation_reported_input_tokens=r.get('billed_input_tokens'),
                    input_difference=r.get('input_difference'),input_count_source=r.get('input_count_source'),
                    reserved_maximum_cost=r['reserved_maximum_cost'],actual_usage_cost=r.get('actual_usage_cost'),
                    settlement_difference=r.get('settlement_difference'),price_profile_version=r['price_version'],
                    **({'diagnostic':r['diagnostic']} if 'diagnostic' in r else {}),
                    **r.get('usage',{})) for r in h.calls]
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream,fieldnames=sorted(set().union(*(r.keys() for r in results))) or ['seq'])
    writer.writeheader()
    writer.writerows(results)
    report = ['# EI-C2-B2',db.root.name,'All costs in nano-USD. No billing or evaluation verdict.',
              '~~~json',json.dumps(dict(**meta,summary=summary),indent=2),'~~~','']
    return {'smoke_plan.json':canonical(dict(plan(db.context),lane=db.root.name,
                                             recorded_scope=h.plan)),
            'smoke_readiness.json':canonical(dict(**meta,readiness=readiness)),
            'smoke_results.json':canonical(dict(**meta,requests=results,steps=h.steps)),
            'smoke_usage.csv':stream.getvalue().encode('utf-8-sig'),
            'smoke_cost_summary.json':canonical(dict(**meta,summary=summary)),
            'smoke_report.md':'\n'.join(report).encode()}
