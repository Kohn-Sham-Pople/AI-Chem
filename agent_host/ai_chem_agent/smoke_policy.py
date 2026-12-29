"""Immutable smoke and S1 release scopes. A Windows operator grant cannot certify a provider cost bound."""
from dataclasses import asdict, dataclass
import re

from ai_chem_input.early_integration import contracts
from ai_chem_input.provenance import canonical, sha256
from . import check, tariff_evidence as evidence
from .campaign import SET, code_identity, corpus
from .bounds import Ceiling
from .profiles import MODELS, PRICE_VERSION, PIN, Usage, INPUT, OUTPUT, maximum, prices, profile, validate
from .transport import COUNT, HOST, PATH

VERSION = 'ei-c2-b4-b36-1'
# SHA-256 of the four reviewed B2.1 rows, including canonical and wire digests.
COUNT_MATRIX = '1cecb60b5750206436d936ea8f7aaeb2be35fb51226ccc118b4aa1f1cc8cdbb4'
COUNT_URL = 'https://api.openai.com/v1/responses/input_tokens'
COUNT_TTL = 900
# Each tuple is one isolated question. S4 compares two different evidence scopes locally.
STAGES = {'S1': ('G4',), 'S2': ('G4',), 'S3': ('U2',), 'S4': ('S2','R1'), 'S5': ('P1',)}
ENDPOINTS = ('https://api.openai.com/v1/responses/input_tokens','https://api.openai.com/v1/responses')
STATES = ('TECHNICALLY_READY','READY_FOR_APPROVAL','APPROVAL_REQUIRED','APPROVED_FOR_SMOKE',
          'APPROVED_FOR_EVALUATION','BLOCKED','EXPIRED')


def digest(value):
    return sha256(canonical(value))


def integer(x, low, high):
    return type(x) is int and low <= x <= high


def scope(commit):
    check(re.fullmatch('[a-f0-9]{40}',commit), 'SOURCE')
    corpus()
    check(tuple('https://'+HOST+p for p in (COUNT,PATH)) == ENDPOINTS, 'ENDPOINT')
    return dict(policy=VERSION, commit=commit, code=code_identity(), contract=contracts.PIN,
                contract_version=contracts.VERSION, dataset=SET, fixtures=digest(STAGES),
                pricing=PIN, price_version=PRICE_VERSION, tariff=evidence.RATE_PIN,
                count_matrix=COUNT_MATRIX,
                count_fee=evidence.COUNT_PIN, output_bound=evidence.OUTPUT_PIN, effort='medium', service_tier='default',
                data='SYNTHETIC', endpoints=list(ENDPOINTS))


@dataclass(frozen=True)
class Tariff:
    """Historical pricing evidence cannot establish a billable generation ceiling."""
    model: str
    profile_digest: str
    count_fee: int
    count_evidence: str
    pricing_evidence: str
    output_evidence: str
    billable_input_ceiling: object = None
    bound_evidence: object = None


@dataclass(frozen=True)
class BillingProof:
    """Release review only. No CLI, receipt or operator-supplied proof."""
    ceiling: Ceiling
    source_sha256: str
    valid_from: int
    valid_until: int
    tier: str
    endpoints: tuple
    fixed_price_version: str
    all_extras_excluded: bool
    includes_failed_requests: bool
    cache_policy: str


# No paid ceiling. The general SmokeRun entry stays disabled. Only a bound
# CountGrant can authorize the dedicated S1 path.
REVIEWED_TARIFFS = ()
LIVE_OPERATIONS = ()


def tariff(model, now, simulated, *, count_only=False):
    validate(profile(model), prices(model))
    if simulated:
        return Tariff(model,PIN,0,'FIXTURE','FIXTURE','FIXTURE')
    # Reject dates before the published review (2026-12-27 UTC).
    check(integer(now,1798329600,2**40), 'COUNT_TARIFF_UNVERIFIED')
    check(evidence.count_fee_usd()==0,'COUNT_TARIFF_UNVERIFIED')
    if count_only:
        return Tariff(model,PIN,0,evidence.COUNT_PIN,'NOT_APPLICABLE','NOT_APPLICABLE')
    base = Tariff(model,PIN,0,evidence.COUNT_PIN,evidence.price_pin(model),evidence.output_pin())
    rows = [r for r in REVIEWED_TARIFFS if r.model==model]
    if not rows:
        return base
    check(len(rows)==1, 'BOUND_UNVERIFIED')
    row, = rows
    generation_ceiling(row,1,False,now)
    return row


def generation_ceiling(row, measured, simulated, now=None):
    check(integer(measured,1,10**10),'INPUT_LIMIT')
    if simulated:
        check(row==tariff(row.model,0,True),'BOUND_UNVERIFIED')
        return measured
    # Only a separately reviewed absolute cap covering the entire paid exposure
    # could enter this branch. Neither context length nor a Grant is such a cap.
    proof = row.bound_evidence
    check(row in REVIEWED_TARIFFS and type(proof) is BillingProof
          and row.model in MODELS and row.profile_digest==PIN
          and row.count_fee==0 and row.count_evidence==evidence.COUNT_PIN
          and row.pricing_evidence==evidence.price_pin(row.model)
          and row.output_evidence==evidence.output_pin(), 'BOUND_UNVERIFIED')
    cap = proof.ceiling
    check(type(cap) is Ceiling and cap.model==row.model and cap.version
          and cap.includes_all_billable_input is True
          and integer(cap.input_limit,measured,10**10)
          and cap.input_limit==row.billable_input_ceiling and integer(cap.output_limit,1024,10**10)
          and proof.all_extras_excluded is True and proof.includes_failed_requests is True
          and proof.fixed_price_version==PRICE_VERSION and proof.tier=='default'
          and proof.endpoints==ENDPOINTS and proof.cache_policy=='DEFAULT_30M'
          and type(proof.source_sha256) is str and re.fullmatch('[0-9a-f]{64}',proof.source_sha256)
          and integer(proof.valid_from,1798329600,2**40) and integer(proof.valid_until,1,2**40)
          and integer(now,proof.valid_from,proof.valid_until-1),'BOUND_UNVERIFIED')
    return cap.input_limit


def generation_reserve(model, cap, output, simulated):
    # Keep historical synthetic accounting comparable. An approved Standard
    # default-TTL ceiling would use the full 30m write rate with no read discount.
    if simulated:
        return maximum(model,cap,output)
    check(integer(cap,1,10**10) and output==1024,'BOUND_UNVERIFIED')
    return Usage(cap,output,write30=cap).cost(model)


def schedule(models, stages):
    return [(m,s) for m in models for s in stages]


def volumes(stage):
    rows = {c['case_id']:c for c in corpus()}
    n = sum(len(rows[k]['tools'])+1 for k in STAGES[stage])
    return (n,0 if stage=='S1' else n)


@dataclass(frozen=True)
class Grant:
    approval_id: str
    campaign: str
    operation: str
    mode: str
    scope_digest: str
    models: tuple
    stages: tuple
    not_before: int
    expires: int
    duration: int
    total_limit: int
    daily_limit: int
    model_limits: tuple
    request_limit: int
    max_requests: int
    max_counts: int
    max_generations: int
    input_limit: int
    output_limit: int

    @property
    def fingerprint(self):
        return digest(asdict(self))

    def permits(self, category, stage):
        check(stage in self.stages and category in ('count','generation'),'APPROVAL_SCOPE')
        if self.operation=='COUNT_ONLY':
            check(category=='count' and stage=='S1' and self.max_generations==0,'COUNT_ONLY')
        if category=='generation':
            check(stage!='S1' and self.operation in ('GENERATION','IDENTIFY','SMOKE'),
                  'APPROVAL_SCOPE')

    def verify(self, context, now, simulated):
        check(self.mode == ('OFFLINE_TRANSPORT' if simulated else 'API_SYNTHETIC')
              and self.campaign == ('fixture-b2' if simulated else
                                    'count-b3' if type(self) is CountGrant else
                                    'managed-g4' if type(self) is ManagedGrant else
                                    'paid-s2' if type(self) is S2Grant else 'smoke-b2')
              and type(self.approval_id) is str and re.fullmatch('[0-9a-f]{32}',self.approval_id)
              and (self.operation in ('COUNT_ONLY','GENERATION','IDENTIFY')
                   or simulated and self.operation=='SMOKE')
              and self.scope_digest == digest(context), 'APPROVAL_REQUIRED')
        check(type(self.models) is tuple and self.models and
              self.models == tuple(m for m in MODELS if m in self.models)
              and type(self.stages) is tuple and self.stages and
              self.stages == tuple(s for s in STAGES if s in self.stages)
              and (self.operation != 'IDENTIFY' or self.stages==('S2',))
              and (self.operation != 'GENERATION' or 'S1' not in self.stages)
              and (self.operation != 'COUNT_ONLY' or self.stages==('S1',) and self.max_generations==0),
              'APPROVAL_SCOPE')
        check(integer(self.not_before,0,2**40) and integer(self.expires,1,2**40)
              and self.not_before <= now < self.expires and integer(self.duration,1,86400), 'EXPIRED')
        check(type(self.model_limits) is tuple and len(self.model_limits)==len(self.models)
              and all(integer(x,0,0) if self.operation=='COUNT_ONLY' else integer(x,1,10**14) for x in
                      (self.total_limit,self.daily_limit,self.request_limit,*self.model_limits))
              and integer(self.input_limit,1,INPUT) and integer(self.output_limit,1,OUTPUT)
              and integer(self.max_counts,1,56) and integer(self.max_generations,0,52)
              and integer(self.max_requests,1,108), 'LIMITS')
        if type(self) is CountGrant:
            self.check_release(context, simulated)
        if type(self) is RehearsalGrant:
            check(simulated and self.operation=='SMOKE' and self.models==MODELS
                  and self.stages==tuple(STAGES) and self.commit==context['commit']
                  and self.endpoints==ENDPOINTS and self.tier=='default'
                  and self.input_limit==8192 and self.output_limit==1024
                  and integer(self.daily_requests,1,108)
                  and integer(self.requests_per_model,1,27)
                  and type(self.stage_requests) is tuple and len(self.stage_requests)==len(self.stages)
                  and all(integer(v,1,len(MODELS)*sum(volumes(k)))
                          for k,v in zip(self.stages,self.stage_requests))
                  and type(self.stage_limits) is tuple and len(self.stage_limits)==len(self.stages)
                  and all(integer(v,0,self.total_limit) for v in self.stage_limits),
                  'REHEARSAL_SCOPE')
        rows = [tariff(m,now,simulated,count_only=self.operation=='COUNT_ONLY') for m in self.models]
        if not simulated:
            if self.operation!='COUNT_ONLY' and type(self) is not ManagedGrant:
                for row in rows:
                    generation_ceiling(row,1,False,now)
            check(type(self) in (CountGrant,S2Grant,ManagedGrant) or self.operation in LIVE_OPERATIONS,'LIVE_DISABLED')
        if type(self) in (S2Grant,RiskFixture,ManagedGrant):
            self.check_release(context,now,simulated,rows)
        return rows


@dataclass(frozen=True)
class CountGrant(Grant):
    commit: str
    installation: str
    journal_id: str
    plan_digest: str
    endpoint: str

    def check_release(self, context, simulated):
        check(self.operation=='COUNT_ONLY' and self.stages==('S1',) and self.models==MODELS
              and self.max_requests==self.max_counts==4 and self.max_generations==0
              and self.input_limit==8192 and self.output_limit==1024
              and self.duration==self.expires-self.not_before==COUNT_TTL, 'COUNT_SCOPE')
        check(self.endpoint==COUNT_URL==ENDPOINTS[0] and self.plan_digest==COUNT_MATRIX
              and self.commit==context['commit'] and context==scope(self.commit), 'COUNT_BINDING')
        check(type(self.installation) is str and re.fullmatch('[a-f0-9]{64}',self.installation)
              and type(self.journal_id) is str and re.fullmatch('[a-f0-9]{32}',self.journal_id)
              and (self.approval_id=='0'*32)==simulated, 'APPROVAL_SCOPE')
        check(evidence.count_fee_usd()==0, 'COUNT_TARIFF_UNVERIFIED')


@dataclass(frozen=True)
class RehearsalGrant(Grant):
    """One offline journal and the existing dry run, never an operational grant."""
    journal_id: str
    commit: str
    stage_limits: tuple
    stage_requests: tuple
    requests_per_model: int = 27
    daily_requests: int = 108
    endpoints: tuple = ENDPOINTS
    tier: str = 'default'


def rehearsal_grant(db, now):
    check(db.simulated,'OFFLINE_ONLY')
    g = fixture_grant(db.context,now)
    return RehearsalGrant(**asdict(g),journal_id=db.read().installation,
                          commit=db.context['commit'],stage_limits=(0,)+(g.total_limit,)*4,
                          stage_requests=tuple(len(MODELS)*sum(volumes(k)) for k in STAGES))


def fixture_grant(context, now):
    return Grant('0'*32,'fixture-b2','SMOKE','OFFLINE_TRANSPORT',digest(context),MODELS,tuple(STAGES),
                 now,now+86400,3600,2*10**9,2*10**9,(2*10**9,)*4,10**9,108,56,52,8192,1024)


def estimate(limit=8192, output=1024, count_fee=None):
    """Illustration in nano-USD. Unknown count fees never enter an operational authorization."""
    counts = {s:volumes(s) for s in STAGES}
    n, g = map(sum,zip(*counts.values()))
    rows = {}
    for model in MODELS:
        unit = maximum(model,limit,output)
        rows[model] = dict(counts=n, generations=g, maximum_generation_nusd=unit*g,
                           maximum_all_nusd=None if count_fee is None else unit*g+n*count_fee,
                           by_stage_generation_nusd={s:b*unit for s,(_,b) in counts.items()})
    return dict(input_ceiling=limit,output_ceiling=output,count_fee_nusd=count_fee,
                count_generation_by_stage=counts, models=rows,
                generation_nusd=sum(x['maximum_generation_nusd'] for x in rows.values()),
                count_requests=4*n, generation_requests=4*g, basis='ESTIMATE_ONLY')


S2_MATRIX = '266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e'


REMAINDER_ID = 'EI-7.2-S2-G4-remainder-v1'
REMAINDER_MODELS = ('gpt-6.2-sol','gpt-6.3-astra')
CAPACITY_ID = 'EI-7.2-S2-G4-carry-capacity-v1'
CARRY_ID = 'EI-7.2-S2-G4-carry-v1'
RESUME_ID = 'EI-7.2-S2-G4-reconciled-v1'


def resume_matrix(models):
    check(models in (MODELS[1:],MODELS),'RESUME_SCOPE')
    return _selection(models,s2_plan())


def _selection(models,plan):
    rows = [dict(r,seq=i+1) for i,r in enumerate(plan[-2*len(models):])]
    choice = 'A' if models==MODELS[1:] else 'B'
    return digest([RESUME_ID,S2_MATRIX,choice,rows]),rows


def remainder_matrix():
    prior,rows = resume_matrix(MODELS[1:])
    check(prior=='db1d888608384a2f89f07b72bdb45e653da6225d86fd3adb42ca1d309ffa30b9','PLAN_CHANGED')
    selected = [r for r in rows if r['model'] in REMAINDER_MODELS]
    check([(r['model'],r['category']) for r in selected]==
          [(m,k) for m in REMAINDER_MODELS for k in ('count','generation')],'RESUME_SCOPE')
    result = [dict(r,seq=i) for i,r in enumerate(selected,1)]
    return digest([REMAINDER_ID,prior,result]),result


def authorized_plan(grant):
    if type(grant) is ManagedGrant and grant.policy_id==REMAINDER_ID:
        pin,rows = remainder_matrix()
        check(grant.models==REMAINDER_MODELS and grant.plan_digest==pin,'RESUME_SCOPE')
        return rows
    if type(grant) is ManagedGrant and grant.policy_id in (RESUME_ID,CARRY_ID,CAPACITY_ID):
        check(grant.policy_id!=CAPACITY_ID or grant.models==MODELS[1:],'RESUME_SCOPE')
        pin,rows = resume_matrix(grant.models)
        check(grant.plan_digest==pin,'RESUME_SCOPE')
        return rows
    return s2_plan()


def s2_plan():
    from .smoke_wire import s2_matrix
    rows = s2_matrix()
    check(len(rows)==8 and digest(rows)==S2_MATRIX, 'PLAN_CHANGED')
    return rows


@dataclass(frozen=True)
class S2Terms:
    """Separately reviewed account applicability of the four exact Standard proofs."""
    evidence_sha256: str
    plan_digest: str
    tariffs_digest: str
    valid_from: int
    valid_until: int


# A grant file cannot populate this registry or REVIEWED_TARIFFS.
REVIEWED_S2_TERMS = ()


def s2_terms(rows, now):
    fingerprints = digest([asdict(r) for r in rows])
    items = [v for v in REVIEWED_S2_TERMS if type(v) is S2Terms and
             v.plan_digest==S2_MATRIX and v.tariffs_digest==fingerprints and
             re.fullmatch('[a-f0-9]{64}',v.evidence_sha256) and
             integer(v.valid_from,1798329600,now) and integer(v.valid_until,now+1,2**40)]
    check(len(items)==1,'ACCOUNT_UNVERIFIED')
    return items[0]


@dataclass(frozen=True)
class S2Grant(Grant):
    """One run (approval_id), one installation and one empty journal. No S1 authority."""
    commit: str
    installation: str
    journal_id: str
    initial_tip: str
    contract: str
    operator: str
    receipts: str
    plan_digest: str
    endpoints: tuple
    tier: str
    tariffs_digest: str
    account_review: str
    stage_limit: int

    def check_release(self, context, now, simulated, rows):
        resume = type(self) is ManagedGrant and self.policy_id in (RESUME_ID,CARRY_ID,CAPACITY_ID,REMAINDER_ID)
        size = len(authorized_plan(self))//2
        check((resume or self.models==MODELS) and self.stages==('S2',) and self.operation=='GENERATION'
              and self.commit==context['commit'] and self.contract==contracts.PIN
              and context==scope(self.commit) and (resume or self.plan_digest==S2_MATRIX)
              and self.tier=='default' and self.endpoints==ENDPOINTS
              and self.max_generations==self.max_counts==size and self.max_requests==size*2
              and self.input_limit==8192 and self.output_limit==1024
              and self.duration==self.expires-self.not_before
              and (self.approval_id=='0'*32)==simulated
              and re.fullmatch('[a-f0-9]{32}',self.journal_id)
              and all(re.fullmatch('[a-f0-9]{64}',v) for v in
                      (self.installation,self.initial_tip,self.operator,self.receipts))
              and integer(self.stage_limit,1,10**14),'PILOT_SCOPE')
        check(self.tariffs_digest==digest([asdict(r) for r in rows]),'PRICE_EVIDENCE')
        if type(self) is ManagedGrant:
            from .operations import check_managed
            check_managed(self, simulated, rows)
            caps = [8192]*4
        elif simulated:
            check(self.account_review=='FIXTURE','OFFLINE_ONLY')
            caps = [8192 if type(self) is RiskFixture else 2048]*4  # Replica's first-turn contract, never used for a real request.
        else:
            terms = s2_terms(rows,now)
            check(self.account_review==digest(asdict(terms)) and
                  terms.valid_from<=self.not_before and self.expires<=terms.valid_until
                  and all(r.bound_evidence.valid_from<=self.not_before and
                          self.expires<=r.bound_evidence.valid_until for r in rows),
                  'ACCOUNT_UNVERIFIED')
            caps = [generation_ceiling(r,1,False,now) for r in rows]
        # No free count until all scoped paid requests fit independently.
        costs = [reservation_amount(self,m,c,1024,simulated) for m,c in zip(self.models,caps)]
        check(all(v<=min(self.request_limit,m) for v,m in zip(costs,self.model_limits))
              and sum(costs)<=min(self.stage_limit,self.total_limit,self.daily_limit),'BUDGET')


RISK_LANES = ('risk-offline', 'overspend-offline')


@dataclass(frozen=True)
class RiskFixture(S2Grant):
    """Simulation only. Neither live decoder nor WindowsChannel accepts this type."""
    lane: str
    decision_digest: str
    run_digest: str
    prior_nusd: int
    prior_daily_nusd: int
    prior_day: int
    prior_models: tuple

    def verify(self, context, now, simulated):
        check(simulated and self.lane in RISK_LANES and
              self.mode=='OFFLINE_TRANSPORT' and self.duration==900 and
              all(re.fullmatch('[0-9a-f]{64}', v) for v in (self.decision_digest,self.run_digest)),
              'OFFLINE_ONLY')
        rows = super().verify(context,now,simulated)
        total = sum(maximum(m,8192,1024) for m in MODELS)
        check(len(self.prior_models)==4 and sum(self.prior_models)==self.prior_nusd
              and all(integer(v,0,limit-maximum(m,8192,1024))
                      for v,limit,m in zip(self.prior_models,self.model_limits,MODELS))
              and integer(self.prior_nusd,0,self.total_limit-total)
              and integer(self.prior_daily_nusd,0,min(self.prior_nusd,self.daily_limit-total)),
              'BUDGET')
        return rows


CHECK_LANES = ('boundary-check','boundary-over')
KEY_LANES = ('key-check','key-over','key-unknown')
RESIDUAL_LANES = ('residual-check','residual-over','residual-unknown')
PERSONAL_LANES = ('personal-check','personal-over','personal-unknown')


@dataclass(frozen=True)
class ManagedGrant(S2Grant):
    """Only the six-decision controller can pair this with a managed S2Channel."""
    lane: str
    release_digest: str
    decisions_digest: str
    policy_id: str


def reservation_amount(grant, model, cap, output, simulated):
    if type(grant) is ManagedGrant:
        check(not simulated and cap==8192 and output==1024,'PILOT_SCOPE')
        return maximum(model,cap,output)
    return generation_reserve(model,cap,output,simulated)


def reservation_basis(grant,row,measured,simulated,now):
    if type(grant) is ManagedGrant:
        check(not simulated and row==tariff(row.model,now,False)
              and integer(measured,1,8192),'INPUT_LIMIT')
        return 'MANAGED_G_ESTIMATE',8192
    ceiling = generation_ceiling(row,measured,simulated,now)
    if type(grant) is RiskFixture:
        check(simulated and grant.mode=='OFFLINE_TRANSPORT' and 1<=measured<=8192,
              'OFFLINE_ONLY')
        return 'FIXTURE_G_ESTIMATE',8192
    return ('SYNTHETIC' if simulated else 'VERIFIED_BOUND'),ceiling
