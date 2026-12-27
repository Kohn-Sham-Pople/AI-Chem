"""B3 S1 release. The existing Stage, Claim/Reserve journal and worker own every send."""
from dataclasses import asdict
import re
import time

from . import check
from .profiles import MODELS, PRICE_VERSION
from .smoke import Stage
from .smoke_policy import COUNT_MATRIX, COUNT_URL, CountGrant, digest, integer
from .smoke_report import reconcile
from .smoke_wire import count_matrix
from .tariff_evidence import COUNT_PIN, count_fee_usd


def plan(context):
    check(count_fee_usd()==0, 'COUNT_TARIFF_UNVERIFIED')
    return dict(operation='COUNT_ONLY', method='POST', endpoint=COUNT_URL, context=digest(context),
                commit=context['commit'], contract=context['contract'], matrix=COUNT_MATRIX,
                requests=count_matrix(), max_counts=4, generations=0, budget_nusd=0,
                fee_usd='0', fee_evidence=COUNT_PIN, effort='medium', retries=0)


def verify_grant(db, installation, grant, now):
    check(type(grant) is CountGrant, 'APPROVAL_REQUIRED')
    check(grant.installation==installation and grant.journal_id==db.read().installation,
          'INSTALLATION_CHANGED')
    return grant.verify(db.context,now,db.simulated)


def _hash(value):
    return type(value) is str and re.fullmatch('[a-f0-9]{64}',value)


def report(db, installation, grant):
    """Verify and replay past observations even when the execution window has closed."""
    h = db.read()
    summary = reconcile(db)
    check(h.tip==summary['audit_tip'] and not h.tools, 'AUDIT_CHANGED')
    rows = count_matrix()
    observations = []
    if h.steps:
        check(type(grant) is CountGrant and integer(grant.not_before,0,2**40),'APPROVAL_REQUIRED')
        tariffs = verify_grant(db,installation,grant,grant.not_before)
        manifest = digest([asdict(grant),[asdict(t) for t in tariffs]])
        limits = asdict(grant)
        del limits['approval_id']
        check(h.manifest==manifest and digest(h.plan)==digest(limits) and
              len(h.calls)<=len(h.steps)<=4, 'APPROVAL_CHANGED')
        observations = _observations(h,db.simulated,rows,tariffs,limits,grant.fingerprint)
    return dict(version='count-s1-1',source='SYNTHETIC' if db.simulated else 'API_SYNTHETIC',
                run_id=grant.fingerprint if grant else None, installation=installation,
                commit=db.context['commit'],contract=db.context['contract'],matrix=COUNT_MATRIX,
                audit_tip=h.tip,endpoint=COUNT_URL,fee_evidence=COUNT_PIN,observations=observations,
                disposition=summary['disposition'] if h.steps else 'NOT_RUN',
                measured=sum(o['disposition']=='MEASURED' for o in observations),
                unresolved=summary['totals']['unresolved'],generation_requests=0,
                counting_attempts=summary['totals']['token_count_requests'],
                budget_nusd=0,live_dispatch='HOLD',automatic_retry=False)


def _observations(h, simulated, rows, tariffs, limits, approval):
    observations = []
    for index,step in enumerate(h.steps):
        claim, expected = h.claims[index], rows[index]
        check(claim['approval']==approval and step['model']==expected['model']
              and step['stage']=='S1' and limits['not_before']<=step['started']<limits['expires'],
              'COUNT_CLAIM')
        # A crash before RESERVE is a held attempt with no measured count.
        obs = dict(attempt=1,attempt_id=step['attempt'],stage='S1',case='G4',model=step['model'],
                   canonical=expected['binding']['common'],wire=expected['binding']['count'],
                   started=step['started'],status=step['status'],failure=step.get('reason'),
                   disposition='NOT_SENT',input_tokens=None,http=None,response_sha256=None,
                   request_id_sha256=None,fee_usd='0',approval=approval)
        observations.append(obs)
        if index>=len(h.calls):
            check(step['status']!='PASS' and index==len(h.steps)-1,'COUNT_INCOMPLETE')
            continue
        r = h.calls[index]
        check(r['attempt']==step['attempt'] and r['seq']==index+1 and r['category']=='count'
              and r['key']=='G4' and r['turn']==1 and r['binding']==expected['binding']
              and r['model']==step['model'] and r['tariff']==digest(asdict(tariffs[index]))
              and r['price_version']==PRICE_VERSION and r['reserved_maximum_cost']==0
              and r['bound']==dict(basis='SYNTHETIC' if simulated else 'COUNT_TARIFF',maximum=0)
              and step['started']<=r['reserved_at']<limits['expires'],'COUNT_RECEIPT')
        obs.update(timestamp=r['at'],http=r.get('http'),failure=r.get('failure',obs['failure']),
                   request_id_sha256=r.get('request'),response_sha256=r.get('response_digest'))
        if r['cost_status']!='SETTLED':
            check(step['status']!='PASS' and 'verified_input_tokens' not in r, 'COUNT_INCOMPLETE')
            if r['dispatch']!='NOT_STARTED':
                obs['disposition']='REJECTED' if r.get('http') else 'UNKNOWN'
            continue
        check(r['http']==200 and r['dispatch']=='REPLIED' and r['actual_usage_cost']==0
              and integer(r['at'],r['reserved_at'],limits['expires']-1)
              and _hash(r['request']) and _hash(r['response_digest'])
              and integer(r['verified_input_tokens'],1,limits['input_limit'])
              and r['input_count_source']==('SYNTHETIC' if simulated else 'RESPONSE_INPUT_TOKENS'),
              'COUNT_RECEIPT')
        receipt = dict(**r['binding'], model=r['model'], verified_input_tokens=r['verified_input_tokens'],
                       request=r['request'], response=r['response_digest'], evidence=r['tariff'])
        check(r['count_receipt']==digest(receipt), 'COUNT_RECEIPT')
        obs.update(input_tokens=r['verified_input_tokens'],receipt=digest(receipt),
                   disposition='MEASURED' if step['status']=='PASS' else 'SETTLED_HELD')
    return observations


def prior_s1(root):
    """Read the frozen B3-A journals in place. Never load or construct an approval."""
    from . import persistence
    from .generation_review import REFERENCE
    from .smoke_store import Journal
    from .smoke_policy import scope, tariff, COUNT_TTL
    check(root.name=='AI-Chem-B3-A','PRIOR_ROOT')
    ctx = scope('f539f92bb097011fe50cf38e8e9d2ca596222e91')
    ctx.update(policy='ei-c2-b3-a-1',
               code='00a546cdbd9e2c99489c358778cb379ddf6f3b51159467522b0d80d41d810b85')
    binding = digest(ctx)
    check(binding=='93bcab9507b2ea8ba23df36368483fedb6ae2d4c628dc72a3a83d5c94dcc3c0d',
          'PRIOR_RELEASE')
    installation = persistence.marker(root,ctx,('offline','live'),readonly=True)
    check(persistence.continuity(root,installation,'PersistenceStatus')[0]=='PASS','PRIOR_RECEIPTS')
    db = Journal(root/'live',ctx,readonly=True)
    h = db.read()
    summary = reconcile(db)
    check(summary['audit_tip']==h.tip and summary['disposition']=='COMPLETE'
          and not h.tools and len(h.steps)==len(h.calls)==4,'PRIOR_INCOMPLETE')
    g = h.plan
    check(g['operation']=='COUNT_ONLY' and g['campaign']=='count-b3' and g['mode']=='API_SYNTHETIC'
          and g['scope_digest']==binding and g['commit']==ctx['commit']
          and g['models']==list(MODELS) and g['stages']==['S1'] and g['endpoint']==COUNT_URL
          and g['plan_digest']==COUNT_MATRIX and g['installation']==installation
          and g['journal_id']==h.installation and g['max_counts']==g['max_requests']==4
          and g['duration']==g['expires']-g['not_before']==COUNT_TTL
          and g['input_limit']==8192 and g['output_limit']==1024
          and g['model_limits']==[0]*4 and g['max_generations']==g['total_limit']==0
          and g['request_limit']==g['daily_limit']==0,'PRIOR_SCOPE')
    approval = h.claims[0]['approval']
    check(_hash(approval) and _hash(h.manifest),'PRIOR_SCOPE')
    tariffs = [tariff(m,g['not_before'],False,count_only=True) for m in MODELS]
    obs = _observations(h,False,count_matrix(),tariffs,g,approval)
    check(all(o['disposition']=='MEASURED' and o['input_tokens']==REFERENCE[o['model']]
              for o in obs) and db.read().tip==h.tip,'PRIOR_COUNTS')
    return dict(source='B3_A_READ_ONLY',release=ctx['commit'],s1_matrix=COUNT_MATRIX,
                evidence_digest=digest([installation,h.tip]),counts=REFERENCE,measured=len(obs),
                generation_authority=False,approval_imported=False)


def execute(db, installation, grant, client, *, wall=time.time, checkpoint=lambda _:None):
    """Explicit invocation only. An interrupted or ambiguous claim permanently stops the batch."""
    try:
        verify_grant(db,installation,grant,int(wall()))
        before = report(db,installation,grant)
        check(before['disposition'] in ('NOT_RUN','PARTIAL'), 'CAMPAIGN_HELD')
        for model in MODELS[before['measured']:]:
            Stage(db,grant,client,wall=wall,checkpoint=checkpoint).run(model,'S1')
        result = report(db,installation,grant)
        check(result['disposition']=='COMPLETE' and result['measured']==4, 'COUNT_INCOMPLETE')
        return result
    finally:
        if not db.simulated:
            client.close()
