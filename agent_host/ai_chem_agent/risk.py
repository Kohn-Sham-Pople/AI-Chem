"""B4-A. Ephemeral decision desk and dedicated, persistent *fixture* journals only."""
from dataclasses import asdict, dataclass, replace
from pathlib import Path
import threading
import time
from uuid import uuid4

from ai_chem_input.config import loads
from ai_chem_input.early_integration import contracts
from ai_chem_input.provenance import canonical, sha256
from . import Stop, check, s2, tariff_evidence as rates
from .profiles import MODELS, PRICE_VERSION, maximum
from .smoke_policy import (COUNT_MATRIX, ENDPOINTS, RISK_LANES, S2_MATRIX, RiskFixture,
                           digest, integer, scope)
from .smoke_store import day
from .smoke_wire import Replica, count_matrix, wire
from .transport import PATH

BASE = Path(__file__).resolve().parents[2]/'docs/phase_2/ei_c2_b4_a_policy'
PIN = '86505705dc1bb02ff2b0ef29a444a62247de87018de34c7e171e77a265917040'
TEXT = 'efcc946e788871f1dc61fd09eaa115de62225653d0aa2a98e793a8dd4ee9cebe'
WARNING = '이미 전송된 요청의 실제 청구가 내부 한도를 초과할 수 있습니다. 외부 강제 한도도 집행이 지연될 수 있습니다.'
ESTIMATE = tuple(maximum(m,8192,1024) for m in MODELS)
DECISIONS = ('개정안 발효','잔여 위험 수용','계정 및 가격 조건 확인','예산 한도 승인','일회 실행 승인','직전 전송 확인')
TARGET = digest('B4-A synthetic account only')


def policy():
    raw = BASE.with_suffix('.json').read_bytes()
    doc = BASE.with_suffix('.md').read_bytes()
    check(sha256(raw)==PIN and sha256(doc)==TEXT and doc.count(b'```json\n'+raw+b'```')==1,
          'ADDENDUM_CHANGED')
    p = loads(raw)
    check(p['status']=='PROPOSED' and not p['active'] and p['default']=='STRICT'
          and p['contract']==contracts.PIN==sha256(contracts.FILE.read_bytes())
          and tuple(p['models'])==MODELS and tuple(p['estimate_nusd'])==ESTIMATE
          and p['matrix']==S2_MATRIX and digest(count_matrix())==COUNT_MATRIX,'POLICY_SCOPE')
    return p


def assessment(plan):
    p = policy()
    costs = plan['scenarios']
    check([costs[k]['s2_nusd'] for k in 'CFGIJ']==[60823900,147763200,284160000,170496000,26022748000]
          and [costs['G']['models'][m]['total_nusd'] for m in MODELS]==list(ESTIMATE)
          and costs['G']['campaign_nusd']==3694080000,'ARITHMETIC')
    return dict(policy=p,addendum_sha256=PIN,text_sha256=TEXT,warning=WARNING,
                provider_bound_status='UNVERIFIED',strict='BOUND_UNVERIFIED',
                managed_risk_active=False,residual_risk_accepted=False,account_evidence='UNKNOWN',
                operational_budget_nusd=0,live_api_approval=False,generation_approval=False,
                exception_review='BLOCKED',basis='ESTIMATED',unused_candidate_nusd=215840000,
                missing=['ADDENDUM_NOT_EFFECTIVE','RESIDUAL_RISK_NOT_ACCEPTED',
                         'ACCOUNT_UNVERIFIED','PRICE_SCOPE_UNVERIFIED','NO_VERIFIED_BUDGET',
                         'APPROVAL_REQUIRED','FINAL_CONFIRMATION_REQUIRED','OFFLINE_RELEASE'])


@dataclass(frozen=True)
class Account:
    target: str
    level: str
    source: str
    observed: int
    valid_until: int
    price_version: str = PRICE_VERSION
    tariff: str = rates.RATE_PIN
    models: tuple = MODELS
    region: str = 'GLOBAL'
    tier: str = 'default'
    billing: str = 'TEXT_ONLY_NO_EXTRAS_INCLUDING_FAILURES'
    organization: str = 'ALERT'
    project: str = 'ENFORCED'
    key_limit: str = 'UNAVAILABLE'
    delay_acknowledged: bool = True
    period: str = 'MONTHLY'
    remaining_nusd: int = 500000000

    def verify(self, now, expires):
        # No operational registry. A declaration of independent review is not proof.
        check(self.target==TARGET and self.level=='INDEPENDENT_FIXTURE'
              and self.source==digest('mock monthly project statement')
              and self.region=='GLOBAL' and self.tier=='default' and self.models==MODELS
              and self.billing=='TEXT_ONLY_NO_EXTRAS_INCLUDING_FAILURES'
              and integer(self.observed,0,now) and integer(self.valid_until,expires,2**40)
              and now<self.valid_until,'ACCOUNT_UNVERIFIED')
        check(self.project=='ENFORCED' and self.organization=='ALERT'
              and self.key_limit=='UNAVAILABLE' and self.period=='MONTHLY'
              and self.delay_acknowledged is True and integer(self.remaining_nusd,sum(ESTIMATE),10**14),
              'EXTERNAL_LIMIT')
        check(self.price_version==PRICE_VERSION and all(rates.price_pin(m)==self.tariff for m in MODELS)
              and rates.count_fee_usd()==0 and rates.output_pin()==rates.OUTPUT_PIN,'PRICE_CHANGED')


@dataclass(frozen=True)
class Limits:
    campaign: int = 5000000000
    stage: int = 500000000
    daily: int = 500000000
    request: int = 204800000
    models: tuple = (5000000, 45000000, 90000000, 360000000)


def carry(rows,now):
    """Prior settled debits only. Never roll an open item into a new grant."""
    seen, totals, today = set(), [0]*4, 0
    for ref,model,at,status,amount in rows:
        check(ref not in seen and model in MODELS and integer(at,0,now)
              and integer(amount,0,10**14),'PRIOR_LEDGER')
        check(status=='SETTLED','REVIEW_REQUIRED')
        seen.add(ref)
        totals[MODELS.index(model)] += amount
        if day(at)==day(now):
            today += amount
    return tuple(totals),today


class Session:
    """Issue and read back six independent, single-process simulation receipts.

    Issued bytes are retained by the desk, never trusted from a caller/file. No
    import, resume or live signing facility. SQLite CLAIM fences other processes.
    """
    def __init__(self, db, installation, operator, receipts, account, now, *,
                 limits=Limits(), prior=()):
        check(db.simulated and db.root.name in RISK_LANES,'OFFLINE_ONLY')
        check(type(account) is Account and type(limits) is Limits,'ACCOUNT_UNVERIFIED')
        self.db,self.account,self.limits = db,account,limits
        self._issued = {}
        self.revoked = self.consumed = False
        self.lock = threading.Lock()
        self.policy = policy()
        self.run_id = uuid4().hex
        self.start = self.last = now
        self.prior = tuple(prior)
        self.installation = installation
        self.base = s2.fixture(db,installation,now)
        self.operator,self.receipts = operator,receipts
        self.binding = self._binding()

    def _binding(self):
        return digest(dict(kind='OFFLINE_DECISIONS_ONLY',run=self.run_id,base=asdict(self.base),
                           context=self.db.context,lane=self.db.root.name,installation=self.installation,
                           operator=self.operator,receipts=self.receipts,policy=self.policy,
                           addendum=PIN,text=TEXT,account=asdict(self.account),
                           limits=asdict(self.limits),prior=self.prior,start=self.start))

    def _verify(self,now):
        check(not self.revoked,'REVOKED')
        check(self.start<=now<self.base.expires and now>=self.last,'EXPIRED')
        self.last = now
        self.account.verify(now,self.base.expires)
        check(self._binding()==self.binding and self.db.simulated,'SCOPE_CHANGED')

    def screen(self, decision):
        check(decision in DECISIONS,'APPROVAL_SCOPE')
        return ('합성 전용 · '+decision+' · '+self.policy['id']+' · BOUND_UNVERIFIED\n'
                +'대상 '+', '.join(MODELS)+' 각 S2 G4 1회, 신규 입력 계산 후 생성, 총 8회.\n'
                +'계정 범위 '+self.account.target+' / '+self.account.region+' / '+self.account.price_version+'\n'
                +'POST '+' 및 '.join(ENDPOINTS)+'\n'
                +'합성 질문 “그때 끝난 건 몇 개야?”, 고정 지침과 출력 스키마, 도구 없음. '
                +'Standard, medium, 입력 8192, 출력 1024, store=false.\n'
                +'내부 추정 nUSD '+str(ESTIMATE)+' 합계 '+str(sum(ESTIMATE))
                +' 한도 nUSD '+str(asdict(self.limits))+' 만료 '+str(self.base.expires)+'\n'
                +WARNING+' 미확정·초과·변경·철회·오류 시 중지, 재시도 없음.\n'
                +'합성 확인 '+decision+' '+self.binding[:16])

    def issue(self, decision, respond, now):
        self._verify(now)
        check(not self.consumed and decision in DECISIONS and decision not in self._issued,'REPLAY')
        if decision==DECISIONS[-1]:
            check(len(self._issued)==len(DECISIONS)-1,'APPROVAL_REQUIRED')
        screen = self.screen(decision)
        try:
            confirmed = respond(screen)
        except (EOFError,KeyboardInterrupt):
            raise Stop('CANCELLED') from None
        check(confirmed==screen.splitlines()[-1],'CANCELLED')
        receipt = canonical(dict(kind='FIXTURE_ONLY',decision=decision,binding=self.binding,
                                 nonce=uuid4().hex,at=now))
        self._issued[decision] = receipt
        return receipt

    def read(self, records, now):
        self._verify(now)
        check(type(records) is dict and not self.consumed and len(self._issued)==len(DECISIONS)
              and set(records)==set(DECISIONS) and records==self._issued,'APPROVAL_REQUIRED')
        check(self.policy==policy() and self.db.context==scope(self.base.commit),'SCOPE_CHANGED')
        sums,today = carry(self.prior,self.start)
        lim = self.limits
        p = self.policy['candidate_nusd']
        check(len(lim.models)==4 and all(integer(v,1,cap) for v,cap in
              zip((lim.campaign,lim.stage,lim.daily,lim.request,*lim.models),
                  (p['campaign'],p['stage'],p['daily'],p['request'],*p['models']))),'BUDGET')
        fields = asdict(self.base)
        fields.update(operator=self.operator,receipts=self.receipts,total_limit=lim.campaign,
                      stage_limit=lim.stage,daily_limit=lim.daily,model_limits=lim.models,
                      request_limit=lim.request,lane=self.db.root.name,run_digest=digest(self.run_id),
                      decision_digest=digest([sha256(records[k]) for k in DECISIONS]),
                      prior_nusd=sum(sums),prior_daily_nusd=today,prior_day=day(self.start),
                      prior_models=sums)
        grant = RiskFixture(**fields)
        grant.verify(self.db.context,now,True)
        return grant

    def revoke(self):
        self.revoked = True

    def consume(self, grant, installation, now):
        with self.lock:
            check(not self.consumed,'REPLAY')
            check(installation==self.installation and grant==self.read(self._issued,now),
                  'APPROVAL_CHANGED')
            self.consumed = True
            self.authorized = grant.fingerprint

    def validate(self,grant,now):
        self._verify(now)
        check(self.policy==policy(),'ADDENDUM_CHANGED')
        check(self.consumed and self.authorized==grant.fingerprint,'APPROVAL_CHANGED')


class Overspend(Replica):
    """Attributable, contradictory usage on the second generation."""
    def send(self,path,raw,seconds,cancelled):
        reply = super().send(path,raw,seconds,cancelled)
        if path==PATH and loads(raw)['model']==MODELS[1]:
            body = loads(reply.raw)
            body['usage'].update(input_tokens=30000,total_tokens=30128)
            return replace(reply,raw=wire(body))
        return reply


def rehearse(db,installation,operator,receipts):
    """Two independent examples. A prior claim, even interrupted, is review-only."""
    check(db.simulated and db.root.name in RISK_LANES,'OFFLINE_ONLY')
    if db.read().steps:
        return
    now = int(time.time())
    account = Account(TARGET,'INDEPENDENT_FIXTURE',digest('mock monthly project statement'),now,now+900)
    desk = Session(db,installation,operator,receipts,account,now)
    records = {k:desk.issue(k,lambda screen:screen.splitlines()[-1],now) for k in DECISIONS}
    grant = desk.read(records,now)
    fault = db.root.name==RISK_LANES[1]
    try:
        s2.execute(db,installation,grant,Overspend() if fault else Replica(),session=desk)
    except Stop as exc:
        if not fault or str(exc)!='COUNT_DIFFERENCE':
            raise


def summary(db):
    report = s2.review(db)
    history = db.read()
    check(report['audit_tip']==history.tip and db.simulated and db.root.name in RISK_LANES,'AUDIT_CHANGED')
    for row in history.calls:
        if row['category']=='generation':
            check(row['bound']['basis']=='FIXTURE_G_ESTIMATE' and
                  row['reserved_maximum_cost']==ESTIMATE[MODELS.index(row['model'])],'COST')
    t = report['totals']
    return dict(source='FIXTURE_ONLY',basis='ESTIMATED',provider_bound='UNVERIFIED',
                disposition=report['disposition'],audit_tip=history.tip,
                incident=report['incident'],totals=t,requests=report['requests'],
                evaluation={s['model']:s['status'] for s in report['steps']},
                automatic_retry=False)


REMEDY = {
    'WINDOWS_REQUIRED':'Windows 11 로컬 인수',
    'CONSOLE_REQUIRED':'독립 대화형 콘솔',
    'VERIFIED_INSTALLATION_REQUIRED':'릴리스·가상환경·384건 검증',
    'INSTALLATION_RECEIPTS':'새 설치의 독립 실행 영수증 두 건',
    'OFFLINE_REQUIRED':'384건 평가와 전체 합성 재생',
    'REHEARSAL_REQUIRED':'S2 합성 재생 완료',
    'BOUND_UNVERIFIED':'STRICT는 요청별 청구 상한과 실패·추가 비용 적용 근거 필요',
    'ACCOUNT_UNVERIFIED':'대상 계정·지역·유효 기간·집행 지연·잔여액 검증',
    'APPROVAL_REQUIRED':'새 설치와 원장에 결합한 일회 승인',
    'NO_VERIFIED_BUDGET':'전체·단계·모델·요청·일일 한도 별도 승인',
    'RUN_CONSUMED':'재개 금지, 기존 실행 대조만 허용',
    'REVIEW_REQUIRED':'원장과 청구 내역 대조, 자동 해제 금지',
    'ADDENDUM_NOT_EFFECTIVE':'부속 계약 별도 발효 결정',
    'RESIDUAL_RISK_NOT_ACCEPTED':'이미 보낸 요청의 초과 위험 별도 결정',
    'PRICE_SCOPE_UNVERIFIED':'모델별 Standard 요금 및 과금 범위 유효성',
    'FINAL_CONFIRMATION_REQUIRED':'전송 직전 독립 확인',
    'OFFLINE_RELEASE':'현 릴리스는 운영 전송 불가',
}
