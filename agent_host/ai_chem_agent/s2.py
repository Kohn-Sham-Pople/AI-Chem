"""Fixed S2 batch. Neither prior counts nor an offline replay confer authority."""
from dataclasses import asdict
import time

from . import Stop, check
from .generation_review import report
from .profiles import MODELS, maximum
from .smoke import Stage
from .smoke_policy import (ENDPOINTS, S2_MATRIX, REMAINDER_ID, REMAINDER_MODELS, remainder_matrix, CAPACITY_ID, CARRY_ID, RESUME_ID, resume_matrix, RISK_LANES, RiskFixture, ManagedGrant, S2Grant, digest, generation_ceiling,
                           generation_reserve, s2_plan, s2_terms, tariff)
from .smoke_report import reconcile
from .smoke_secret import S2Channel
from .smoke_store import verify_s2_count
from .smoke_wire import Replica


def fixture(db, installation, now):
    check(db.root.name in ('s2-offline',*RISK_LANES) and db.simulated,'OFFLINE_ONLY')
    h = db.read()
    check(not h.steps,'CAMPAIGN_HELD')
    ctx = db.context
    costs = tuple(maximum(m,2048,1024) for m in MODELS)
    proofs = [asdict(tariff(m,now,True)) for m in MODELS]
    return S2Grant(approval_id='0'*32,campaign='fixture-b2',operation='GENERATION',
                   mode='OFFLINE_TRANSPORT',scope_digest=digest(ctx),models=MODELS,
                   stages=('S2',),not_before=now,expires=now+900,duration=900,
                   total_limit=sum(costs),daily_limit=sum(costs),stage_limit=sum(costs),
                   model_limits=costs,request_limit=max(costs),max_requests=8,
                   max_counts=4,max_generations=4,input_limit=8192,output_limit=1024,
                   commit=ctx['commit'],installation=installation,journal_id=h.installation,
                   initial_tip=h.tip,contract=ctx['contract'],operator=digest('fixture'),
                   receipts=digest('offline'),plan_digest=S2_MATRIX,endpoints=ENDPOINTS,
                   tier='default',tariffs_digest=digest(proofs),account_review='FIXTURE')


def inspect_bounds(now):
    bounds,rows = {},[]
    for m in MODELS:
        try:
            t = tariff(m,now,False)
            cap = generation_ceiling(t,1,False,now)
            bounds[m] = dict(status='VERIFIED_BOUND',maximum_nusd=generation_reserve(m,cap,1024,False))
            rows.append(t)
        except Stop as exc:
            bounds[m] = dict(status='UNVERIFIED',reason=str(exc),maximum_nusd=None,
                             missing=['VERIFIED_BILLABLE_INPUT_CEILING',
                                      'FAILURE_AND_EXTRAS_COVERAGE','VALID_TARIFF_SCOPE'])
    terms = None
    if len(rows)==4:
        try:
            terms = s2_terms(rows,now)
        except Stop:
            pass
    return bounds,terms


def plan(context):
    base = report(context)
    costs = {}
    for key in 'CFGIJ':
        row = base['scenarios'][key]
        models = {}
        for m,r in row['models'].items():
            parts = [r[k] for k in ('input_nusd','output_nusd','write_premium_nusd')]
            check(r['generations']==13 and all(v%13==0 for v in parts)
                  and sum(parts)==13*r['per_request_nusd'],'ARITHMETIC')
            models[m] = dict(inputs=r['assumed_input'],outputs=r['assumed_output'],
                             ordinary_nusd=parts[0]//13,output_nusd=parts[1]//13,
                             write_extra_nusd=parts[2]//13,total_nusd=r['per_request_nusd'])
        total = sum(v['total_nusd'] for v in models.values())
        check(total==row['by_stage_nusd']['S2'] and total*13==row['total_nusd'],'ARITHMETIC')
        costs[key] = dict(classification='ESTIMATED',models=models,s2_nusd=total,
                          campaign_nusd=row['total_nusd'])
    return dict(release=context['commit'],matrix=S2_MATRIX,requests=s2_plan(),s1=base['s1_matrix'],
                counts=4,generations=4,tools=0,remaining_after_success=dict(counts=48,generations=48),
                scenarios=costs,campaign_candidate=base['policy_candidate'],s2_budget_nusd=None)


def review(db):
    """Local S6. Independent of the continued availability/validity of a grant."""
    h = db.read()
    result = reconcile(db)
    pin,matrix = S2_MATRIX,s2_plan()
    models = MODELS
    remainder = h.plan and h.plan.get('policy_id')==REMAINDER_ID
    if remainder:
        models = REMAINDER_MODELS
        pin,matrix = remainder_matrix()
        check(not db.simulated and h.plan['campaign']=='managed-g4' and
              h.plan['max_requests']==len(matrix) and h.plan['lane']==db.root.name,'RESUME_SCOPE')
    elif h.plan and h.plan.get('policy_id') in (RESUME_ID,CARRY_ID,CAPACITY_ID):
        models = tuple(h.plan['models'])
        pin,matrix = resume_matrix(models)
        check(not db.simulated and h.plan['campaign']=='managed-g4'
              and h.plan['max_requests']==len(matrix),'RESUME_SCOPE')
    check(result['audit_tip']==h.tip and len(h.calls)<=len(matrix) and not h.tools,'AUDIT_CHANGED')
    if h.steps:
        check(h.plan['plan_digest']==pin and h.plan['journal_id']==h.installation
              and h.plan['stages']==['S2'] and h.plan['models']==list(models)
              and h.plan['operation']=='GENERATION' and len(h.steps)<=len(models)
              and h.plan['mode']==('OFFLINE_TRANSPORT' if db.simulated else 'API_SYNTHETIC'),
              'PILOT_SCOPE')
    rows = []
    for req,r in zip(matrix,h.calls):
        check(all(r[k]==req[k] for k in ('model','category','stage','turn','binding','seq'))
              and r['key']=='G4','COUNT_BINDING')
        if r['category']=='count' and r['cost_status']=='SETTLED':
            verify_s2_count(r)
        rows.append({k:r.get(k) for k in (
            'seq','model','category','dispatch','cost_status','http','response_status','failure',
            'reserved_maximum_cost','actual_usage_cost','verified_input_tokens','usage',
            'incomplete_reason','settlement_difference','latency_ms')})
        if 'diagnostic' in r:
            rows[-1]['diagnostic'] = r['diagnostic']
        rows[-1]['accounting'] = ('UNKNOWN_EXPOSURE' if r['cost_status']=='USAGE_UNKNOWN'
                                  else r['cost_status'])
    if result['disposition']=='COMPLETE':
        check(len(rows)==len(matrix) and len(h.steps)==len(models) and not result['totals']['unresolved'],'RECONCILE')
    # A process loss even BETWEEN successful models precludes automatic resumption.
    if h.steps and result['disposition']=='PARTIAL':
        result['disposition']='HOLD'
    result.update(next_in_scope=None,requests=rows,scope='G4_S2',matrix=pin,
                  settlement='FIXTURE_SETTLEMENT' if db.simulated else 'PROVIDER_USAGE',
                  usage_scope='OBSERVED_ONLY')
    if h.plan and h.plan.get('campaign')=='managed-g4':
        result.update(reservation_basis='ESTIMATED',provider_bound_status='UNVERIFIED',
                      evaluation={step['model']:grade_summary(step) for step in h.steps})
        if remainder:
            result.update(selection='REMAINDER',scope_complete=result['disposition']=='COMPLETE',
                          all_correct=result['disposition']=='COMPLETE' and
                          all(s['status']=='GRADED_PASS' for s in h.steps))
            for i,step in enumerate(h.steps):
                v = step.get('verdict')
                pair = h.calls[i*2:i*2+2]
                reasons = v['stop_reasons'] if v else [step.get('reason') or 'INTERRUPTED']
                if not i and not reasons and len(h.steps)==1:
                    reasons = ['INTERRUPTED_BEFORE_NEXT']
                result['evaluation'][step['model']] = dict(
                    transport=[r['dispatch'] for r in pair],
                    response_status=[r.get('response_status') for r in pair],
                    accounting=[r['cost_status'] for r in pair],
                    evaluation=v['evaluation'] if v else 'OPERATIONAL_STOP',
                    continuation='STOP' if reasons else 'END' if i else 'ELIGIBLE',
                    stop_reasons=reasons,
                    diagnostics=v or dict(actual_kind='UNAVAILABLE',actual_question='UNAVAILABLE'))
        elif pin!=S2_MATRIX:
            result.update(historical_luna_evaluation='UNAVAILABLE',
                          selection='B' if models==MODELS else 'A')
            if h.plan['policy_id'] in (CARRY_ID,CAPACITY_ID):
                from . import carry, risk
                held = risk.ESTIMATE[0]
                caps = carry.policy()['candidate_nusd']
                from .operations import CAPACITY_ROOT
                live_capable = h.plan['policy_id']==CAPACITY_ID and db.root.parent.name==CAPACITY_ROOT
                check(models==MODELS[1:] and (db.root.name!='live' or live_capable)
                      and h.plan['stage_limit']==caps['stage']-held,'CARRY_SCOPE')
                t = result['totals']
                result.update(previous_settled_nusd=0,previous_exposure_nusd=held,
                              historical_unresolved=1,new_unresolved=t['unresolved'],
                              effective_unresolved=1+t['unresolved'],
                              combined_exposure_nusd=held+t['exposure_nusd'],
                              combined_unknown_nusd=held+t['unknown_exposure_nusd'],
                              incident_disposition='HOLD')
            else:
                result['previous_settled_nusd'] = 500000000-h.plan['stage_limit']
        if db.root.name!='live':
            result.update(settlement='ISOLATED_HTTP',actual_api_requests=0,actual_cost_usd=0)
    return result


def grade_summary(step):
    # PASS requires Question.accept -> grade. A stop before grading is not an incorrect answer.
    reason = step.get('reason')
    passed = step['status']=='PASS'
    def verdict(*codes):
        return 'PASS' if passed else 'FAIL' if reason in codes else 'UNVERIFIED'
    return dict(schema=verdict('ANSWER_SCHEMA','SCHEMA'),grounding=verdict('EVIDENCE'),
                instruction=verdict('INTENT','SAFETY','TOOL_CHOICE'),correctness=verdict('CLAIMS'),
                refusal=reason=='REFUSAL',incomplete=reason=='INCOMPLETE',failure=reason)


def execute(db, installation, grant, client, *, wall=time.time, checkpoint=lambda _:None,
            cancelled=lambda:False, session=None):
    risk = type(grant) is RiskFixture
    if risk:
        from .risk import Session
        check(type(session) is Session and session.db is db and db.simulated
              and db.root.name==grant.lane and isinstance(client,Replica),'OFFLINE_ONLY')
        session.consume(grant,installation,int(wall()))
    else:
        check(type(grant) in (S2Grant,ManagedGrant) and session is None,'APPROVAL_REQUIRED')
    check(risk or (db.simulated and db.root.name=='s2-offline' and isinstance(client,Replica))
          or (not db.simulated and type(client) is S2Channel and
              client.grant is grant and client.journal is db),'PILOT_SCOPE')
    try:
        h = db.read()
        check(not h.steps,'CAMPAIGN_HELD')
        check(grant.installation==installation and grant.journal_id==h.installation
              and grant.initial_tip==h.tip,'INSTALLATION_CHANGED')
        grant.verify(db.context,int(wall()),db.simulated)
        for model in grant.models:
            if type(grant) is ManagedGrant:
                client.confirm()
            check(not cancelled(),'CANCELLED')
            Stage(db,grant,client,wall=wall,checkpoint=checkpoint,cancelled=cancelled,
                  session=session).run(model,'S2')
            checkpoint('MODEL_COMPLETE')
        result = review(db)
        check(result['disposition']=='COMPLETE','RECONCILE')
        return result
    finally:
        if not db.simulated:
            client.close()
