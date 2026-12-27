"""Immutable B2 scopes. A Windows operator grant cannot certify a provider cost bound."""
from dataclasses import asdict, dataclass
import re

from ai_chem_input.early_integration import contracts
from ai_chem_input.provenance import canonical, sha256
from . import check
from .campaign import SET, code_identity, corpus
from .profiles import MODELS, PRICE_VERSION, PIN, INPUT, OUTPUT, maximum, prices, profile, validate
from .transport import COUNT, HOST, PATH

VERSION = 'ei-c2-b2-1'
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
                pricing=PIN, price_version=PRICE_VERSION, effort='medium', service_tier='default',
                data='SYNTHETIC', endpoints=list(ENDPOINTS))


@dataclass(frozen=True)
class Tariff:
    """Release-reviewed evidence. count_fee is an all-in ceiling *before* counting.
    overhead bounds all billable input beyond the count, across cache/tier transitions.
    """
    model: str
    profile_digest: str
    count_fee: int
    overhead: int
    valid_from: int
    expires: int
    count_evidence: str
    bound_evidence: str
    pricing_evidence: str


# Not operator-editable. No documented all-in count tariff or billing guarantee verified.
REVIEWED_TARIFFS = ()


def tariff(model, now, simulated):
    validate(profile(model), prices(model))
    if simulated:
        return Tariff(model,PIN,0,0,0,2**40,'FIXTURE','FIXTURE','FIXTURE')
    rows = [x for x in REVIEWED_TARIFFS if x.model == model]
    check(len(rows)==1, 'COUNT_TARIFF_UNVERIFIED')
    row, = rows
    check(type(row) is Tariff and row.profile_digest == PIN
          and row.valid_from <= now < row.expires and integer(row.count_fee,0,10**12)
          and integer(row.overhead,0,INPUT-1)
          and all(re.fullmatch('[0-9a-f]{64}',v) for v in
                  (row.count_evidence,row.bound_evidence,row.pricing_evidence)), 'BOUND_UNVERIFIED')
    return row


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

    def verify(self, context, now, simulated):
        check(self.mode == ('OFFLINE_TRANSPORT' if simulated else 'API_SYNTHETIC')
              and self.campaign == ('fixture-b2' if simulated else 'smoke-b2')
              and type(self.approval_id) is str and re.fullmatch('[0-9a-f]{32}',self.approval_id)
              and self.operation in ('SMOKE','IDENTIFY')
              and self.scope_digest == digest(context), 'APPROVAL_REQUIRED')
        check(type(self.models) is tuple and self.models and
              self.models == tuple(m for m in MODELS if m in self.models)
              and type(self.stages) is tuple and self.stages and
              self.stages == tuple(s for s in STAGES if s in self.stages)
              and (self.operation != 'IDENTIFY' or self.stages==('S2',)), 'APPROVAL_SCOPE')
        check(integer(self.not_before,0,2**40) and integer(self.expires,1,2**40)
              and self.not_before <= now < self.expires and integer(self.duration,1,86400), 'EXPIRED')
        check(type(self.model_limits) is tuple and len(self.model_limits)==len(self.models)
              and all(integer(x,1,10**14) for x in
                      (self.total_limit,self.daily_limit,self.request_limit,*self.model_limits))
              and integer(self.input_limit,1,INPUT) and integer(self.output_limit,1,OUTPUT)
              and integer(self.max_counts,1,56) and integer(self.max_generations,0,52)
              and integer(self.max_requests,1,108), 'LIMITS')
        return [tariff(m,now,simulated) for m in self.models]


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
