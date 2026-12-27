"""Read-only Standard token scenarios. This module has no authority to reserve money."""
from . import check, tariff_evidence as evidence
from .profiles import MODELS, Usage, nano, PRICE_VERSION
from .smoke_policy import COUNT_MATRIX, STAGES, estimate, volumes, digest, scope
from .smoke_wire import count_matrix

CANDIDATE = nano('5.00')
# User's B3-B summary only. Never used by the request or authorization code.
REFERENCE = dict(zip(MODELS, (349, 349, 408, 349)))
CONTEXT = 1050000
MAX_INPUT = dict(zip(MODELS, (None, None, 922000, 922000)))


def pricing_review(version=PRICE_VERSION):
    check(version=='standard-ref-2026-12-27' and evidence.DATE=='2026-12-27','STALE_REVIEW')
    evidence.verified(evidence.REVIEW,evidence.REVIEW_PIN,'SOURCE_CHANGED')
    check(evidence.REVIEW['pricing']['sha256']==evidence.SOURCE['pricing'][1]
          and evidence.count_fee_usd()==0 and evidence.output_pin(),'SOURCE_CHANGED')
    for model in MODELS:
        evidence.price_pin(model)
    return dict(source_digest=evidence.REVIEW_PIN,sources=evidence.REVIEW,
                date=evidence.DATE,tariff_version=version,standard=evidence.CARDS,
                scope='HISTORICAL_STANDARD_USD',current_account_terms='UNVERIFIED')


def _scenario(inputs, output, write, stages):
    """Charge each token once. Extra is the premium over ordinary input, not another write."""
    rows = {}
    turns = sum(s['generation'] for s in stages.values())
    for m in MODELS:
        n = inputs[m] if isinstance(inputs,dict) else inputs
        base = Usage(n,0).cost(m)
        output_cost = Usage(n,output).cost(m)-base
        extra = Usage(n,0,write30=n if write=='30m' else 0,
                      write12=n if write=='12h' else 0).cost(m)-base
        unit = base+output_cost+extra
        rows[m] = dict(assumed_input=n,assumed_output=output,write=write,
                       counts=turns, generations=turns, prior_counts=1,
                       input_nusd=base*turns,output_nusd=output_cost*turns,
                       write_premium_nusd=extra*turns,per_request_nusd=unit,
                       by_stage_nusd={k:v['generation']*unit for k,v in stages.items()},
                       total_nusd=unit*turns,remaining_if_alone_nusd=CANDIDATE-unit*turns,
                       solo_requests_within_candidate=min(turns,CANDIDATE//unit))
    total = sum(r['total_nusd'] for r in rows.values())
    for r in rows.values():
        r['share_ppm_floor'] = r['total_nusd']*1000000//total
    by_stage = {s:sum(r['by_stage_nusd'][s] for r in rows.values()) for s in stages}
    check(total==sum(by_stage.values()),'ARITHMETIC')
    per_stage = {}
    for k,v in stages.items():
        count = v['generation']
        per_stage[k] = dict(counts=len(MODELS)*count, generations=len(MODELS)*count,
                            input_nusd=sum(r['input_nusd'] for r in rows.values())//turns*count,
                            output_nusd=sum(r['output_nusd'] for r in rows.values())//turns*count,
                            write_premium_nusd=sum(r['write_premium_nusd'] for r in rows.values())//turns*count,
                            total_nusd=by_stage[k],remaining_nusd=CANDIDATE-by_stage[k])
    return dict(classification='ESTIMATED',models=rows,by_stage_nusd=by_stage,stages=per_stage,
                total_nusd=total,remaining_nusd=CANDIDATE-total,
                fits_assumptions=total<=CANDIDATE,
                equal_turns_per_model=min(turns,CANDIDATE//by_stage['S2']))


def report(context):
    check(context==scope(context['commit']), 'SOURCE')
    evidence_report = pricing_review()
    rows = count_matrix()
    stages = {s:dict(cases=list(STAGES[s]),count=volumes(s)[0],generation=volumes(s)[1])
              for s in STAGES}
    check(sum(s['count'] for s in stages.values())==14 and
          sum(s['generation'] for s in stages.values())==13 and
          digest(rows)==COUNT_MATRIX, 'PLAN')
    # Context is a proxy for sensitivity analysis only. Do not deduct output or
    # assume that context limits all billable tokens, failed attempts or uplifts.
    proxy = {m:(MAX_INPUT[m] or CONTEXT) for m in MODELS}
    assumptions = dict(A=(REFERENCE,256,None), B=(REFERENCE,512,None), C=(REFERENCE,1024,None),
                       D=(2048,1024,None), E=(4096,1024,None), F=(8192,1024,None),
                       G=(8192,1024,'12h'), I=(8192,1024,'30m'), J=(proxy,1024,'30m'),
                       K=(4096,1024,'30m'), L=(CONTEXT,1024,'30m'))
    cases = {name:_scenario(*args,stages) for name,args in assumptions.items()}
    check(cases['G']['total_nusd']==estimate(count_fee=0)['generation_nusd']==3694080000,
          'ARITHMETIC')
    cases['H'] = dict(classification='UNVERIFIED',total_nusd=None,remaining_nusd=None,
                      by_stage_nusd={s:None for s in stages},
                      models={m:None for m in MODELS})
    return dict(version='ei-b3-c-1',release=context['commit'],contract=context['contract'],
                s1_matrix=COUNT_MATRIX, pricing=evidence_report, scenarios=cases, currency='nUSD',
                conditions='Global Standard text only. No other fees assumed. No forecast or approval.',
                observed=dict(classification='OBSERVED',source='USER_REPORTED_B3_B',
                              independently_reconciled=False,case='G4',stage='S1',tokens=REFERENCE,
                              total=sum(REFERENCE.values()),wire_bytes={r['model']:r['bytes'] for r in rows}),
                bounds={m:dict(methods={k:'UNVERIFIED' for k in 'ABCD'},context=CONTEXT,
                               max_input=MAX_INPUT[m],max_output=128000,requested_output=1024,
                               max_billable_input=None,verified_bound_nusd=None) for m in MODELS},
                plan_per_model=stages,counts=56,prior_counts=4,remaining_counts=52,generations=52,
                policy_candidate=dict(classification='POLICY_LIMIT',approved=False,
                                      candidate_nusd=CANDIDATE,local_input=8192),
                generation_cost_bound='UNVERIFIED',approved_requests=0,operational_budget_nusd=0,
                generation_approval=False,generation_readiness='BLOCKED',live_dispatch='HOLD',
                missing=['BILLABLE_INPUT_CEILING','AUXILIARY_AND_FAILURE_COVERAGE',
                         'ACCOUNT_AND_TARIFF_VALIDITY','PAID_RELEASE','BUDGET','GENERATION_APPROVAL'])


def summary(history):
    """Separate usage, response completion and task outcome. Never grade fixture model quality."""
    result = {}
    for model in MODELS:
        calls = [r for r in history.calls if r['category']=='generation' and r['model']==model]
        if not calls:
            continue
        # Count a task only after its stage has passed all grading and tool checks.
        passed = {s['attempt'] for s in history.steps if s['status']=='PASS'}
        successes = len({(r['attempt'],r['key']) for r in calls if r['attempt'] in passed})
        settled = [r for r in calls if r['cost_status']=='SETTLED']
        amount = sum(r['actual_usage_cost'] for r in settled)
        result[model] = dict(generations=len(calls),passed_stage_cases=successes,
                             response_latency_ms=[r.get('latency_ms') for r in calls],
                             task_failures=[s['reason'] for s in history.steps if
                                            s['model']==model and s.get('reason')],
                             structured_errors=sum(r.get('failure') in ('ANSWER_SCHEMA','PROTOCOL')
                                                   for r in calls),
                             incomplete=sum(r.get('response_status')=='incomplete' for r in calls),
                             refused=sum(r.get('failure')=='REFUSAL' for r in calls),
                             settled_nusd=amount,
                             cost_per_passed_case_nusd_ceiling=(
                                 (amount+successes-1)//successes if successes and len(settled)==len(calls)
                                 else None))
    return result
