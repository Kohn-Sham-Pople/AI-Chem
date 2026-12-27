"""Immutable smoke and S1 release scopes. A Windows operator grant cannot certify a provider cost bound."""
from dataclasses import asdict, dataclass
import re

from ai_chem_input.early_integration import contracts
from ai_chem_input.provenance import canonical, sha256
from . import check, tariff_evidence as evidence
from .campaign import SET, code_identity, corpus
from .profiles import MODELS, PRICE_VERSION, PIN, INPUT, OUTPUT, maximum, prices, profile, validate
from .transport import COUNT, HOST, PATH

VERSION = 'ei-c2-b3-a-1'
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
    return Tariff(model,PIN,0,evidence.COUNT_PIN,evidence.price_pin(model),evidence.output_pin())


def generation_ceiling(row, measured, simulated):
    check(integer(measured,1,10**10),'INPUT_LIMIT')
    if simulated:
        check(row==tariff(row.model,0,True),'BOUND_UNVERIFIED')
        return measured
    # Only a separately reviewed absolute cap covering the entire paid exposure
    # could enter this branch. Neither context length nor a Grant is such a cap.
    check(row in REVIEWED_TARIFFS and row.bound_evidence and
          integer(row.billable_input_ceiling,measured,10**10),'BOUND_UNVERIFIED')
    return row.billable_input_ceiling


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
                                    'count-b3' if type(self) is CountGrant else 'smoke-b2')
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
        rows = [tariff(m,now,simulated,count_only=self.operation=='COUNT_ONLY') for m in self.models]
        if not simulated:
            if self.operation!='COUNT_ONLY':
                for row in rows:
                    generation_ceiling(row,1,False)
            check(type(self) is CountGrant or self.operation in LIVE_OPERATIONS,'LIVE_DISABLED')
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
