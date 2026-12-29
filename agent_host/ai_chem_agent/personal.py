"""Proposed S2 personal evidence. No access to the dashboard or a credential."""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone, timedelta
from decimal import Decimal
import re

from ai_chem_input.config import loads
from ai_chem_input.provenance import sha256
from . import account, check, risk, tariff_evidence as rates
from .profiles import MODELS, PRICE_VERSION
from .smoke_policy import ENDPOINTS, S2_MATRIX, digest, integer, s2_plan, tariff

BASE = risk.BASE.with_name('ei_c2_b4_b2_policy')
PIN = 'c6c825d61374ab55bd34ebbacebf4a54c30fad82dfe97af89ccca29125ad290f'
TEXT = '856b6074b3a181f14ea08f9dd02f7f167437b56de7ca473bc6240a127958c9e5'
ID = 'EI-7.2-S2-G4-personal-v1'
WARNING = ('직접 확인에는 오류와 반영 시차가 있습니다. 실제 키 귀속은 독립적으로 확인되지 않습니다. '
           '다른 사용이나 계정·요금·한도 변경 시 즉시 철회하세요.')
ATTESTED = 'OPERATOR_ATTESTED'
VERIFIED = 'INDEPENDENTLY_VERIFIED'
UNKNOWN = 'UNKNOWN'
KST = timezone(timedelta(hours=9))
TARGET = ('organization','project','key_label')
LIMITS = ('organization_limit','project_limit','key_limit')
QUESTIONS = {
    'organization': '조직 설정에서 조직 ID (org-… 또는 org_…)',
    'project': '프로젝트 설정에서 대상 ID (proj_…)',
    'key_label': 'API Keys에서 해당 프로젝트의 고유한 키 표시명 (예 연구용1). 비밀키 입력 금지',
    'project_scope': '프로젝트·멤버·키 목록과 사용 기록에서 Default가 아닌 본인 전용 프로젝트·키, '
                     '다른 사용 없음 확인 시 EXCLUSIVE_PROJECT_KEY',
    'history': 'Usage 및 본인 기록에서 해당 프로젝트가 신규 미사용이면 UNUSED_NEW_PROJECT, '
               '대조한 무료 S1만 같은 프로젝트에서 사용했다면 ONLY_RECONCILED_FREE_S1',
    'access': 'Limits 모델 사용 설정과 키 권한에서 네 모델(' + ', '.join(MODELS) +
              ') 및 두 POST(count/생성) 허용, 변경 반영 후 확인 시 ALL_FOUR_AND_BOTH',
    'region': '프로젝트 설정·계약에서 지역 추가 요금 없는 글로벌 적용 확인 시 GLOBAL',
    'plan': '결제 조건·계약에서 표준 공개 요율, 별도 계약·FedRAMP 적용 없음 확인 시 STANDARD_PUBLIC',
    'organization_limit': '조직 Limits 및 해당 기간 Usage에서 조직 한도',
    'project_limit': '프로젝트 Limits 및 Usage에서 강제 한도와 잔여액 (알림만으로 불가)',
    'key_limit': 'API Keys의 해당 키 지출 제한과 기간별 사용 내역에서 키 한도',
}
FORMAT = ('각각 KST 시작·종료와 잔여 USD. 예 ENFORCED 202612010900 202701010900 0.50 '
          '또는 ALERT와 같은 형식. 한도 없음이 확인된 조직·키만 NO_LIMIT')
EXPECTED = dict(project_scope='EXCLUSIVE_PROJECT_KEY',history=('UNUSED_NEW_PROJECT','ONLY_RECONCILED_FREE_S1'),
                access='ALL_FOUR_AND_BOTH',region='GLOBAL',plan='STANDARD_PUBLIC')
SUPPORT = dict(failure='실패·중단 시 무료 또는 동일 토큰 요율임을 보장하는 공급자 조건',
               extras='해당 프로젝트에 다른 추가 요금이 없음을 명시한 공급자 조건',
               cache='기본 30분 캐시 조건의 실제 적용 근거')


def policy():
    parent = risk.policy()
    raw = BASE.with_suffix('.json').read_bytes()
    doc = BASE.with_suffix('.md').read_bytes()
    check(sha256(raw)==PIN and sha256(doc)==TEXT and doc.count(b'```json\n'+raw+b'```')==1,
          'ADDENDUM_CHANGED')
    p = loads(raw)
    check(p['id']==ID and p['inherits']==risk.PIN and p['inherits_text']==risk.TEXT
          and p['matrix']==S2_MATRIX and p['status']=='PROPOSED' and p['active'] is False
          and p['default']=='STRICT' and p['approval_seconds']==parent['approval_seconds']
          and p['minimum_remaining_nusd']==parent['candidate_nusd']['stage'],'POLICY_SCOPE')
    return dict(parent,**p,candidate='PERSONAL_G4')


@dataclass(frozen=True)
class Terms:
    """Supplemental provider facts, never read from a user record."""
    realm: str
    source: str
    target: str
    scope: str
    observed: int
    expires: int
    failure: str
    extras: str
    cache: str


# Public rates do not settle failure billing or all additional charges.
REVIEWED_TERMS = ()


def pricing(now):
    rows = [asdict(tariff(m,now,False)) for m in MODELS]
    check(digest(s2_plan())==S2_MATRIX and digest(rates.REVIEW)==rates.REVIEW_PIN
          and all(r['billable_input_ceiling'] is None for r in rows),'PRICE_EVIDENCE')
    return dict(models=list(MODELS),endpoints=list(ENDPOINTS),matrix=S2_MATRIX,version=PRICE_VERSION,
                tier='default',region='GLOBAL',plan='STANDARD_PUBLIC',review=rates.REVIEW_PIN,
                rates=rates.RATE_PIN,count=rates.COUNT_PIN,output=rates.OUTPUT_PIN,tariffs=digest(rows))


def target(values):
    return digest([values.get(k) for k in TARGET])


def parse(field,value):
    if value=='?':
        return None
    check(type(value) is str and value.strip()==value and 0<len(value)<=128
          and 'sk-' not in value.lower(),'ACCOUNT_FORMAT')
    if field in TARGET:
        pattern = {'organization':r'org[-_][A-Za-z0-9_-]{3,80}', 'project':r'proj_[A-Za-z0-9_-]{3,80}',
                    'key_label':r'[가-힣a-zA-Z0-9_. -]{1,64}'}
        check(re.fullmatch(pattern[field],value),'ACCOUNT_FORMAT')
        return digest([field,value])
    if field in LIMITS:
        if value=='NO_LIMIT':
            return dict(mode=value,remaining_nusd=None,start=None,end=None)
        check(re.fullmatch(r'(ALERT|ENFORCED) [0-9]{12} [0-9]{12} [0-9]{1,7}(?:\.[0-9]{1,9})?',value),
              'LIMIT_FORMAT')
        mode,start,end,amount = value.split()
        def epoch(text):
            instant = datetime.strptime(text,'%Y%m%d%H%M').replace(tzinfo=KST)
            check(2000<=instant.year<=2100,'LIMIT_FORMAT')
            return int(instant.timestamp())
        return dict(mode=mode,start=epoch(start),end=epoch(end),remaining_nusd=int(Decimal(amount)*10**9))
    check(re.fullmatch('[A-Z0-9_]{1,40}',value),'ACCOUNT_FORMAT')
    return value


def reason(field,value,observed,expires):
    if value is None:
        return 'UNKNOWN'
    if field in TARGET:
        return None if account.pin(value) else 'IDENTITY'
    if field in LIMITS:
        if (type(value) is not dict or set(value)!={'mode','remaining_nusd','start','end'}):
            return 'LIMIT_FORMAT'
        if field=='project_limit' and value['mode']!='ENFORCED':
            return 'HARD_LIMIT_REQUIRED'
        if value['mode']=='NO_LIMIT':
            return None if value==parse(field,'NO_LIMIT') else 'LIMIT_FORMAT'
        if value['mode'] not in ('ALERT','ENFORCED') or not (
                integer(value['start'],0,observed) and integer(value['end'],expires,2**40)):
            return 'PERIOD'
        return None if integer(value['remaining_nusd'],500000000,10**15) else 'REMAINING'
    valid = EXPECTED[field]
    return None if value in (valid if isinstance(valid,tuple) else (valid,)) else 'SCOPE'


def assess(record,release,now,terms,*,draft=False):
    """Return a private grant binding and a separate, redacted explanation."""
    p = policy()
    price = pricing(now)
    fields = {}
    values = {}
    observed,end = now,now+p['observation_seconds']
    status = 'MISSING'
    if record is not None:
        check(set(record)=={'observed','expires','release','values','price'} and
              type(record['values']) is dict and set(record['values'])==set(QUESTIONS),'ACCOUNT_FORMAT')
        observed,end = record['observed'],record['expires']
        check(integer(observed,account.MIN_TIME,now) and integer(end,observed+1,
              observed+p['observation_seconds']),'CLOCK')
        values = record['values']
        if record['release']!=digest(release) or record['price']!=digest(price):
            status = 'SCOPE_CHANGED'
        elif now>=end:
            status = 'EXPIRED'
        else:
            status = 'DRAFT' if draft else 'RECORDED'
    for k,help_text in QUESTIONS.items():
        value = values.get(k)
        why = reason(k,value,observed,end)
        if status not in ('DRAFT','RECORDED'):
            why = status
        fields[k] = dict(source=ATTESTED if value is not None else UNKNOWN,eligible=not why,
                         reason=why,needed=help_text+(' · '+FORMAT if k in LIMITS else ''),
                         resolution='OPERATOR_IF_VISIBLE')
    for key in ('rates','models','matrix','tier','count','output','endpoints'):
        fields[key] = dict(source=VERIFIED,eligible=True,basis=price[key])
    candidates = [t for t in terms if type(t) is Terms and t.realm==release['realm']
                  and t.target==target(values) and t.scope==digest(price)]
    row = candidates[0] if len(candidates)==1 else None
    trusted = (row is not None and account.pin(row.source) and integer(row.observed,account.MIN_TIME,now)
               and integer(row.expires,now+1,2**40))
    for k,needed in SUPPORT.items():
        valid = trusted and getattr(row,k)==p[k]
        fields[k] = dict(source=VERIFIED if trusted else UNKNOWN,eligible=valid,
                         reason=None if valid else 'TERMS_CONFLICT' if candidates else 'NO_PROVIDER_SCOPE',
                         needed=needed,resolution='REVIEWED_PROVIDER_EVIDENCE_ONLY')
    account_ok = all(fields[k]['eligible'] for k in QUESTIONS if k not in ('region','plan'))
    price_ok = all(fields[k]['eligible'] for k in ('region','plan',*TARGET,*SUPPORT))
    binding = dict(record=record,price=price,terms=asdict(row) if trusted else None)
    valid = account_ok and price_ok and status=='RECORDED'
    return binding,dict(record=status,observed_source='DASHBOARD_AND_OPERATOR_RECORDS',
                        observation_seconds=p['observation_seconds'],policy_digest=PIN,
                        price_version=price['version'],public_rates=rates.CARDS,
                        terms_expires=row.expires if trusted else None,
                        count_fee_usd='0',output_cap_includes_reasoning=True,account=ATTESTED if account_ok else UNKNOWN,
                        price='SUPPORTED' if price_ok else UNKNOWN,account_eligible=account_ok,
                        price_eligible=price_ok,eligible=valid,fields=fields,
                        hypothetical=release['realm']=='ISOLATED',key_attribution=UNKNOWN,
                        warning=WARNING,policy=ID,policy_status='PROPOSED',provider_bound='UNVERIFIED',
                        observed=observed if record else None,valid_until=end if record else None,
                        expires=min(end,row.expires) if valid else None)


def prompt(io,key,window):
    text = QUESTIONS[key]+(' · '+FORMAT if key in LIMITS else '')
    value = io.ask(f'[{key}] {text}\n{window} · 비밀키 금지 · 모름 ? · 취소 !')
    check(value and value!='!','CANCELLED')
    return value


def interview(desk,store=False):
    from .operations import save, expiry
    b,h,release,p,now = desk.context()
    check(desk.personal and not h.steps and not desk.exists('issue') and not desk.exists('consumed')
          and not desk.exists('revoked'),'ACCOUNT_LOCKED')
    end = now+p['observation_seconds']
    window = f"직접 확인 · {expiry(now)['kst']} 관측 시작 · 최대 {expiry(end)['kst']}까지"
    if desk.residual:
        window += (' · 가격표·계정 조건에 요율 차이, 추가 요금 또는 반증이 있으면 중단(!). '
                   '월 한도 집행 지연 가능. 확인 불가 항목은 ?')
    prior = current(desk)
    if desk.key:
        from . import key_limit
        if desk.book:
            from . import resume
            now,values = resume.collect(desk,prior[2],release,now,window)
        else:
            now,values = key_limit.collect(desk.io,prior[2],release,now,window)
        end = now+p['observation_seconds']
        if prior[2] and prior[2]['observed']==now:
            end = min(end,prior[2]['expires'])
        if not desk.book:
            key_limit.check_history(desk,prior[0],values)
    else:
        values = {k:parse(k,prompt(desk.io,k,window)) for k in QUESTIONS}
    for k in LIMITS:
        if values[k] and values[k].get('end') and values[k]['end']>now:
            end = min(end,values[k]['end'])
    record = dict(observed=now,expires=end,release=digest(release),values=values,
                  price=digest(pricing(now)))
    _,preview = desk.assess(record,release,desk.now(),desk.terms(),draft=True)
    if not store:
        return preview
    check(not b.blockers and preview['record']=='DRAFT','ACCOUNT_UNVERIFIED')
    notice = WARNING
    if desk.key:
        # An explicitly incomplete observation has no approval effect. Reuse
        # known fields on the next interview, without renewing their lifetime.
        check(all(values[k] is None or preview['fields'][k]['reason']=='NEED_UNUSED_HISTORY'
                  for k in preview['missing_fields']),'ACCOUNT_UNVERIFIED')
        notice = key_limit.summary(preview)
        if record==prior[2]:
            check(prior==current(desk),'ACCOUNT_CHANGED')
            return desk.conditions()[6]
    else:
        check(preview['account_eligible'] and all(preview['fields'][k]['eligible']
              for k in ('region','plan')),'ACCOUNT_UNVERIFIED')
    if desk.residual:
        check(not preview['conflicts'],'PRICE_SCOPE_UNVERIFIED')
    token = 'RECORD '+digest(record)[:16]
    check(desk.io.ask(f"{notice}\n계정 관측만 기록합니다. 승인 효력 없음. {expiry(end)['kst']} 만료\n"
                      +token)==token,'CANCELLED')
    new,ledger,bound,_,at = desk.context()
    check(new==b and bound==release and not ledger.steps and at<end and not desk.exists('issue')
          and not desk.exists('revoked') and prior==current(desk),'ACCOUNT_CHANGED')
    save(desk.path('observation-'+str(prior[0]+1)),dict(previous=prior[1],record=record,at=at))
    return desk.conditions()[6]


def current(desk):
    """One append-only sequence for replacements and withdrawals. Never rewrite evidence."""
    index,previous,record,at = 0,None,None,0
    from .security import verify
    verify(desk.state,directory=True,root=True)
    paths = [path for path in desk.state.iterdir() if path.name.startswith('s2-observation-')]
    for index in range(1,len(paths)+1):
        entry = desk.load('observation-'+str(index))
        check(set(entry)=={'previous','record','at'} and entry['previous']==previous
              and integer(entry['at'],at,desk.now()),'ACCOUNT_CHANGED')
        previous,record,at = digest(entry),entry['record'],entry['at']
        if record is not None:
            check(type(record) is dict and integer(record.get('observed'),account.MIN_TIME,at)
                  and integer(record.get('expires'),at+1,2**40),'ACCOUNT_CHANGED')
    return index,previous,record


def withdraw(desk):
    from .operations import save
    index,previous,record = current(desk)
    check(desk.personal and record and desk.io.ask('저장된 확인을 철회하려면 입력하세요.\nWITHDRAW')
          =='WITHDRAW','CANCELLED')
    save(desk.path('observation-'+str(index+1)),dict(previous=previous,record=None,at=desk.now()))


def routing(desk):
    """Re-enter the target once at the final handoff. Keep raw IDs off disk."""
    _,_,record = current(desk)
    route = []
    for field in TARGET:
        raw = prompt(desk.io,field,'최종 전송 대상 대조')
        check(record and parse(field,raw)==record['values'][field],'CREDENTIAL_SCOPE')
        route.append(raw)
    return tuple(route[:2])
