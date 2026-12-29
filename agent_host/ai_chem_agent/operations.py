"""Local, single-use G4 authority. No callbacks for policy decisions or cost validation."""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hmac
import os
import re
import sys
import time
from uuid import uuid4

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
from . import Stop, account, check, key_limit, personal, residual as b3, risk
from .profiles import MODELS
from . import resume
from .smoke_policy import CARRY_ID, CAPACITY_ID, REMAINDER_ID
from .security import verify, write_new
from .smoke_policy import (CHECK_LANES, PERSONAL_LANES, RESIDUAL_LANES, KEY_LANES, ENDPOINTS, S2_MATRIX, S2Grant, ManagedGrant, digest,
                           integer, scope, tariff)

ROOT = 'AI-Chem-B4-B3-1'
RECOVERY_ROOT = 'AI-Chem-B4-B3-2'
CARRY_ROOT = 'AI-Chem-B4-B3-4'
REMAINDER_ROOT = 'AI-Chem-B4-B3-6'
B36_PARENT = '861d04e9bc1d746cd19a396f5934571121e1605d'
CAPACITY_ROOT = 'AI-Chem-B4-B3-5'
B35_PARENT = '486c795bcdb9b8d6a0c8df55bb872223542aedee'
B34_PARENT = 'b2055d9eab1b71883786bf8f4596d967c8a9d3b2'
RESUME_ROOT = 'AI-Chem-B4-B3-3'
B33_PARENT = 'e3cad95a3280e687d61460f2d86e3493e6b18329'
RESUME_ACTIONS = ('S2ManualSettle','S2ResumeSelect','S2ResumeRecord','S2ResumeReleaseReview',
                  'S2ResumeIssue','S2ResumeRun')
B32_PARENT = '7b7d20e3ed12ce6694ed6dac409364f5d91a289b'
B31_PARENT = '5d0915bf2f13e5f80d0a9eaf292528a434a1d5bc'
KEY_ACTIONS = ('S2KeyReleaseReview','S2KeyIssue','S2KeyRun')
B3_PARENT = '08285bf535c7a7b49deb7afcffdae7744b9d9920'
RESIDUAL_ACTIONS = ('S2ResidualReleaseReview','S2ResidualIssue','S2ResidualRun')
PARENT = 'b8d71080ed717a046945ae937042196c2c0cc01d'
BASE = '2511e7e0192e7531d2d88a5f1fcc96932ca9f85c'
PERSONAL_ACTIONS = ('S2PersonalReleaseReview','S2PersonalIssue','S2PersonalRun')
ACTIONS = ('S2ReleaseReview','S2Issue','S2ManagedRun','S2Revoke',*PERSONAL_ACTIONS,*RESIDUAL_ACTIONS,*KEY_ACTIONS)
REQUIRED = ('ADDENDUM_NOT_EFFECTIVE','RESIDUAL_RISK_NOT_ACCEPTED','ACCOUNT_UNVERIFIED',
            'NO_VERIFIED_BUDGET','APPROVAL_REQUIRED','FINAL_CONFIRMATION_REQUIRED')
MIN_SEND = 31   # leave a complete 30 second exchange and epoch rounding margin


def check_managed(g, simulated, rows):
    from . import carry
    if g.policy_id==REMAINDER_ID:
        from . import remainder
        policy,lanes = remainder.policy(),KEY_LANES
    elif g.policy_id==CAPACITY_ID:
        from . import capacity
        policy,lanes = capacity.policy(),KEY_LANES
        check(g.models==MODELS[1:],'RESUME_SCOPE')
    elif g.policy_id==CARRY_ID:
        policy,lanes = carry.policy(),KEY_LANES
        check(g.lane in lanes and g.models==MODELS[1:],'POLICY_INACTIVE')
    elif g.policy_id==resume.ID:
        policy,lanes = resume.policy(),KEY_LANES
    elif g.policy_id==key_limit.ID:
        policy,lanes = key_limit.policy(),KEY_LANES
    elif g.policy_id==b3.ID:
        policy,lanes = b3.policy(),RESIDUAL_LANES
    elif g.policy_id==personal.ID:
        policy,lanes = personal.policy(),PERSONAL_LANES
    else:
        policy,lanes = risk.policy(),CHECK_LANES
    b = policy['candidate_nusd']
    if g.policy_id==REMAINDER_ID:
        remainder.check_scope(g,policy)
    elif g.policy_id in (CARRY_ID,CAPACITY_ID):
        from .smoke_store import day
        check(day(g.not_before)==day(g.expires-1),'PERIOD')
        check(any(all(getattr(g,k)==v for k,v in carry.scope_fields(
              dict(policy,held=risk.ESTIMATE[0],previous_day=d),g.not_before).items())
              for d in (-1,day(g.not_before))),'CARRY_SCOPE')
    elif g.policy_id==resume.ID:
        paid = b['stage']-g.stage_limit
        check(any(all(getattr(g,k)==v for k,v in resume.limits(g.models,paid,same).items())
                  for same in (True,False)),'MANAGED_SCOPE')
    else:
        check((g.total_limit,g.stage_limit,g.daily_limit,g.request_limit,g.model_limits)==
              (b['campaign'],b['stage'],b['daily'],b['request'],tuple(b['models'])),'MANAGED_SCOPE')
    check(not simulated and g.lane in ('live',*lanes)
          and all(account.pin(v) for v in (g.release_digest,g.decisions_digest,g.account_review))
          and g.policy_id==policy['id'] and 0<g.duration<=policy['approval_seconds']
          and all(r.bound_evidence is None and r.billable_input_ceiling is None for r in rows),
          'MANAGED_SCOPE')


def verify_local(g, db, installation, owner, receipts, now, *, desk=None):
    check(type(g) in (S2Grant,ManagedGrant) and
          g.campaign==('managed-g4' if type(g) is ManagedGrant else 'paid-s2')
          and g.mode=='API_SYNTHETIC' and not db.simulated,'APPROVAL_SCOPE')
    h = db.read()
    check(g.installation==installation and g.journal_id==h.installation and
          g.operator==owner and g.receipts==receipts,'INSTALLATION_CHANGED')
    if not h.steps:
        check(g.initial_tip==h.tip,'AUDIT_CHANGED')
    else:
        check(all(c['approval']==g.fingerprint for c in h.claims),'APPROVAL_CHANGED')
    if type(g) is ManagedGrant and g.policy_id in (personal.ID,b3.ID,key_limit.ID,resume.ID,CARRY_ID,CAPACITY_ID,REMAINDER_ID):
        check(type(desk) is Desk and desk.personal and desk.db is db and g.lane==db.root.name
              and desk.key==(g.policy_id in (key_limit.ID,resume.ID,CARRY_ID,CAPACITY_ID,REMAINDER_ID))
              and (desk.book is not None)==(g.policy_id in (resume.ID,CARRY_ID,CAPACITY_ID,REMAINDER_ID))
              and desk.residual==(g.policy_id!=personal.ID),'MANAGED_SCOPE')
        _,_,_,p,form,facts,_ = desk._required()
        if desk.book:
            check(all(getattr(g,k)==v for k,v in desk.choice_policy.scope_fields(p,g.not_before).items()),
                  'RESUME_SCOPE')
        check(g.account_review==digest(form) and g.release_digest==digest(desk.load('release'))
              and g.expires<=facts['expires'] and g.policy_id==p['id'],'APPROVAL_CHANGED')
    g.verify(db.context,now,False)


def expiry(epoch):
    return dict(utc_epoch=epoch,kst=datetime.fromtimestamp(
        epoch,timezone(timedelta(hours=9))).isoformat())


def screen(index, challenge, expires, account_id, operator=False, review=None):
    p = personal.policy() if operator else risk.policy()
    pin = personal.PIN if operator else risk.PIN
    conditions = '실패 과금은 같은 단가 또는 무료, 추가 요금 없음 조건'
    option = review.get('option') if review else None
    models = option['models'] if option else MODELS
    if review is not None:
        from . import carry, capacity, remainder
        module = {REMAINDER_ID:remainder, CAPACITY_ID:capacity, CARRY_ID:carry,
                  key_limit.ID:key_limit}.get(review['policy'],resume if option else b3)
        p,pin = module.policy(),module.PIN
        conditions = ('공개 요율과 실제 청구는 다를 수 있습니다. 미확인 위험 개별 선택 필요.\n'
                      '대상 지문 '+review['target_digest']+' · 위험 '+', '.join(review['required_choices'])+
                      '\n기본 30분, 할인 없는 G 예약. 장문 스트레스 J는 USD 26.022748로 한도 초과. '
                      '월 한도 집행 지연 가능. 반증·요율 차이가 있으면 거절하세요.')
        if module in (key_limit,resume,carry,capacity,remainder):
            conditions += '\n'+key_limit.summary(review)
        if module is remainder:
            conditions += '\n별도 미전송 Sol → Astra 전용 · 이전 A 소모 유지 · '+option['matrix']
            conditions += '\n안전한 다른 확인 질문은 오답으로 기록 후 다음 모델만 허용. 그 외 실패는 중단.'
        elif module in (carry,capacity):
            conditions += f"\n잠정 A · 이전 미확정 전액 보류 {review['held']} nUSD · "+option['matrix']
        elif option:
            conditions += ('\n'+('B · Luna 추가 유료 재평가 포함' if option['paid_reevaluation'] else
                        'A · 미전송 3개만, Luna 평가 불가')+f" · 선행 원가 {review['paid']} nUSD · "+option['matrix'])
        if index==2:
            conditions += '\n표준 글로벌 단가 USD/백만 토큰 (입력, 출력, 읽기, 30분 쓰기, 12시간 쓰기)'
            for m,row in review['public_rates'].items():
                conditions += '\n'+m+' 단기 '+', '.join(row['short'])+' · 장기 '+', '.join(row['long'])
            conditions += '\n반증이 있거나 계정 및 한도에 변경이 있으면 거절하세요.'
    return '\n'.join([risk.DECISIONS[index],p['id']+' '+pin,
        *([personal.WARNING] if operator else []),
        f'G4 Standard medium · 모델당 무료 count 1회, 유료 생성 1회 · 최대 HTTP {len(models)*2}회',
        '입력 8192, 출력 1024 이하 · '+conditions,
        '계정·가격 검토 지문 '+account_id,
        *[f'{m} 예약 {v} nUSD' for m,v in zip(models,risk.ESTIMATE[-len(models):])],
        ('내부 추정 '+str(option['reserve_nusd'])+' nUSD' if option else '내부 추정 USD 0.28416')+
        ' · 전체 후보 USD 5 안에 S2 USD 0.50 포함',
        '후보 한도 nUSD '+canonical(p['candidate_nusd']).decode(),
        risk.WARNING,('공급자 상한 미검증 · 초과·미확정·조건 변경·허용 외 평가 실패 시 중단, 재시도 없음'
                      if review and review['policy']==REMAINDER_ID else
                      '공급자 상한 미검증 · 초과·미확정·조건 변경·평가 실패 시 중단, 재시도 없음'),
        '만료 '+canonical(expiry(expires)).decode(),
        '동의하려면 마지막 줄을 정확히 입력하세요. 다른 입력은 중단합니다.', challenge])


class LocalIO:
    """No selectable transport, credential source, account registry or clock on the CLI."""
    wall = staticmethod(time.time)
    monotonic = staticmethod(time.monotonic)
    realm = 'WINDOWS'

    def evidence(self,state):
        return account.private_form(state),account.REVIEWED_SOURCES

    def ask(self,message):
        check(os.name=='nt' and sys.stdin.isatty() and sys.stderr.isatty(),'CONSOLE')
        if message.startswith(('[key_label]','[key_id]','[organization]','[project]','[csv_')):
            from .worksheet import hidden
            return hidden('비밀 API 키 입력 금지 · 비표시 입력\n'+message)
        print(message,file=sys.stderr,flush=True)
        return input()


@dataclass(frozen=True)
class Binding:
    tree: str
    installation: str
    owner: str
    receipts: str
    blockers: tuple


def revoke(state):
    verify(state,directory=True,root=True)
    write_new(state/'s2-revoked',b'STOP\n')


def read_record(path):
    verify(path)
    check(path.stat().st_size<=16384,'APPROVAL_CHANGED')
    raw = path.read_bytes()
    envelope = loads(raw)
    check(type(envelope) is dict and set(envelope)=={'body','seal'}
          and type(envelope['body']) is dict and canonical(envelope)==raw
          and envelope['seal']==digest(envelope['body']),'APPROVAL_CHANGED')
    return envelope['body']


def save(path,body):
    write_new(path,canonical(dict(body=body,seal=digest(body))))
    check(read_record(path)==body,'APPROVAL_CHANGED')


def release_binding(ctx,b,h,realm,lane,personal_scope,residual,key):
    release = dict(commit=ctx['commit'],tree=b.tree,code=ctx['code'],scope=digest(ctx),
                   realm=realm,lane=lane,operator=b.owner,
                   receipts=b.receipts,installation=b.installation,journal=h.installation,
                   initial=h.sentinel,contract=ctx['contract'],policy=risk.PIN,text=risk.TEXT,
                   matrix=S2_MATRIX)
    if personal_scope:
        release.update(personal=personal.PIN,personal_text=personal.TEXT)
    if residual:
        release.update(residual=b3.PIN,residual_text=b3.TEXT)
    if key:
        release.update(key_policy=key_limit.PIN,key_text=key_limit.TEXT)
    return release


def verify_chain(records,ticket,form,facts,p,count,now):
    """Validate the issue and decision links at the relevant observation time."""
    check(set(ticket)=={'id','start','end','release','evidence','policy','realm'}
          and type(ticket['id']) is str and re.fullmatch('[a-f0-9]{32}',ticket['id'])
          and ticket['release']==digest(records.load('release')) and ticket['realm']==records.io.realm
          and ticket['evidence']==digest(form) and ticket['policy']==digest(p),'APPROVAL_CHANGED')
    start,end = ticket['start'],ticket['end']
    check(integer(start,records.load('release')['at'],now)
          and integer(end,start+MIN_SEND,min(start+900,facts['expires'])) and now<end,'EXPIRED')
    previous,at = digest(ticket),start
    fingerprint = previous
    for i in range(1,count+1):
        check(records.exists('decision-'+str(i)),REQUIRED[i-1])
        d = records.load('decision-'+str(i))
        keys = {'index','action','previous','at'}
        if records.residual and i==2:
            keys.add('choices')
            check(d.get('choices')==b3.choices(form['required'],previous,policy_id=p['id'],
                  risks=records.choice_policy.RISKS),'RISK_CHOICES')
        check(set(d)==keys and integer(d['index'],i,i)
              and d['action']==risk.DECISIONS[i-1] and d['previous']==previous
              and integer(d['at'],at,now),'APPROVAL_CHANGED')
        previous,at = digest(d),d['at']
        if i<=5:
            fingerprint = previous
    return previous,fingerprint


def managed_plan(ctx,b,h,ticket,p,lane,fingerprint,now):
    """Public journal fields only. No approval id, grant or transport."""
    caps = p['candidate_nusd']
    start,end = ticket['start'],ticket['end']
    plan = dict(campaign='managed-g4',operation='GENERATION',
        mode='API_SYNTHETIC',scope_digest=digest(ctx),models=MODELS,stages=('S2',),
        not_before=start,expires=end,duration=end-start,total_limit=caps['campaign'],
        daily_limit=caps['daily'],stage_limit=caps['stage'],request_limit=caps['request'],
        model_limits=tuple(caps['models']),max_requests=8,max_counts=4,max_generations=4,
        input_limit=8192,output_limit=1024,commit=ctx['commit'],installation=b.installation,
        journal_id=h.installation,initial_tip=h.sentinel,contract=ctx['contract'],
        operator=b.owner,receipts=b.receipts,plan_digest=S2_MATRIX,endpoints=ENDPOINTS,
        tier='default',tariffs_digest=digest([asdict(tariff(m,now,False)) for m in MODELS]),
        account_review=ticket['evidence'],lane=lane,release_digest=ticket['release'],
        decisions_digest=fingerprint,policy_id=p['id'])
    if p['id']==REMAINDER_ID:
        from . import remainder
        plan.update(remainder.scope_fields(p,start))
    elif p['id'] in (CARRY_ID,CAPACITY_ID):
        from . import carry
        plan.update(carry.scope_fields(p,start))
    elif p['id']==resume.ID:
        plan.update(resume.scope_fields(p,start))
    return plan


class Desk:
    """A permanent issue claim, chained decisions, and an exclusive dispatch fence."""
    def __init__(self,db,local,io,*,operator=False,residual=False,key=False,book=None):
        from .boundary_check import IsolatedIO
        self.db,self.local,self.io = db,local,io
        self.isolated = type(io) is IsolatedIO
        check(all(type(x) is bool for x in (operator,residual,key)) and
              sum((operator,residual,key))<=1,'MANAGED_SCOPE')
        self.key = key
        self.residual = residual or key
        self.personal = operator or self.residual
        from . import carry, capacity, remainder
        self.remainder = type(book) is remainder.Book
        self.capacity = type(book) is capacity.Book or self.remainder
        self.book = book
        self.carry = type(book) is carry.Case
        check(not self.carry or self.isolated,'POLICY_INACTIVE')
        if book is not None:
            from .settlement import Book
            check(key and type(book) in (Book,carry.Case,capacity.Book,remainder.Book) and book.db is db and book.io is io and book.local is local,
                  'RESUME_SCOPE')
        self.choice_policy = (remainder if self.remainder else capacity if self.capacity else
                              carry if self.carry else resume if book else key_limit if key else b3)
        self.route = self.session = None
        lanes = KEY_LANES if key else RESIDUAL_LANES if residual else PERSONAL_LANES if operator else CHECK_LANES
        check(not self.remainder or db.root.parent.name==REMAINDER_ROOT,'REMAINDER_SCOPE')
        check(book is None or self.capacity==(db.root.parent.name in (CAPACITY_ROOT,REMAINDER_ROOT)),'POLICY_INACTIVE')
        if db.root.parent.name==REMAINDER_ROOT:
            check(self.remainder or book is None,'POLICY_INACTIVE')
        check(not db.simulated and db.root.parent.name in (ROOT,RECOVERY_ROOT,RESUME_ROOT,CARRY_ROOT,CAPACITY_ROOT,REMAINDER_ROOT) and
              ((self.isolated and db.root.name in lanes and io.lane==db.root.name)
               or (type(io) is LocalIO and db.root.name=='live' and os.name=='nt')),
              'MANAGED_SCOPE')
        self.state = book.prep if self.capacity else book.state if book else db.root if self.isolated else db.root.parent/'state'
        self.last = 0
        self.first = None
        self.start = io.monotonic()
        self.active = None

    def now(self):
        now = int(self.io.wall())
        check(integer(now,max(account.MIN_TIME,self.last),2**40),'CLOCK')
        if self.first is None:
            self.first,self.start = now,self.io.monotonic()
        check(now-self.first+1>=self.io.monotonic()-self.start,'CLOCK')
        self.last = now
        return now

    def path(self,key):
        if self.capacity:
            if key=='release':
                key += '-'+str(personal.current(self)[0])
            if key in ('issue','issued','consumed') or key.startswith('decision-'):
                return self.book.state/('s2-'+key)
        return self.state/('s2-'+key)

    def exists(self,key):
        if self.book and key=='revoked' and os.path.lexists(self.db.root.parent/'state'/'s2-revoked'):
            return True
        return os.path.lexists(self.path(key))

    def load(self,key):
        return read_record(self.path(key))

    def revoke(self):
        # Even a malformed approval, changed price, or expired grant must be stoppable.
        revoke(self.state)

    def context(self):
        verify(self.state,directory=True,root=True)
        b = self.local()
        ctx = self.db.context
        h = self.db.read()
        now = self.now()
        check(self.isolated or self.db.root.parent.name!=CARRY_ROOT or not self.book,'POLICY_INACTIVE')
        check(type(b) is Binding and account.pin(b.installation) and account.pin(b.owner)
              and account.pin(b.receipts) and re.fullmatch('[a-f0-9]{40}',b.tree)
              and ctx==scope(ctx['commit']) and ctx['commit'] not in (BASE,PARENT,B3_PARENT,B31_PARENT,B32_PARENT,B33_PARENT),'INSTALLATION_CHANGED')
        check(h.last_time<=now,'CLOCK')
        p = self.choice_policy.policy() if self.residual else personal.policy() if self.personal else risk.policy()
        if self.personal:
            check(p['minimum_send_seconds']==MIN_SEND,'POLICY_SCOPE')
        release = release_binding(ctx,b,h,self.io.realm,self.db.root.name,self.personal,self.residual,self.key)
        if self.book:
            p = self.choice_policy.bind(self.book,b,release,p)
            check(release['choice']['at']<=now,'CLOCK')
        return b,h,release,p,now

    def assess(self,record,release,now,terms,*,draft=False):
        evaluate = self.choice_policy.assess if self.residual else personal.assess
        return evaluate(record,release,now,terms,draft=draft)

    def terms(self):
        return self.io.terms if self.isolated else personal.REVIEWED_TERMS

    def review_release(self):
        check(self.isolated or self.book is not None,'PRIOR_UNRESOLVED')
        b,h,release,_,now = self.context()
        check(not b.blockers and not h.steps and not self.exists('revoked')
              and not self.exists('issue') and not self.exists('consumed'),'OFFLINE_RELEASE')
        message = ('독립 검토한 B4-B3.1 릴리스의 커밋과 트리를 입력하세요. 운영 승인은 별도입니다.\n'
                   'REVIEW <commit> <tree>')
        if self.book:
            message = message.replace('B4-B3.1','B4-B3.6' if self.remainder else 'B4-B3.5' if self.capacity else 'B4-B3.4' if self.carry else 'B4-B3.3')
        if self.personal:
            message = (self.choice_policy.ID if self.residual else personal.ID)+' 개인용 경로\n'+message
        if self.capacity:
            message = self.choice_policy.release_screen(self,release)+message
        check(self.io.ask(message)=='REVIEW '+release['commit']+' '+release['tree'],'OFFLINE_RELEASE')
        current,ledger,bound,_,_ = self.context()
        check(current==b and bound==release and not ledger.steps
              and not self.exists('revoked'),'INSTALLATION_CHANGED')
        if self.capacity:
            check(self.choice_policy.release_screen(self,release) in message,'EVIDENCE_CHANGED')
        receipt = dict(binding=release,at=self.now())
        if self.capacity:
            receipt['observation'] = personal.current(self)[1]
        if self.remainder:
            self.book.guard()
        save(self.path('release'),receipt)

    def conditions(self):
        b,h,release,p,now = self.context()
        blockers = list(b.blockers)
        if not self.isolated and not self.book:
            blockers.append('PRIOR_UNRESOLVED')
        if not self.exists('release'):
            blockers.append('OFFLINE_RELEASE')
        else:
            r = self.load('release')
            fields = {'binding','at','observation'} if self.capacity else {'binding','at'}
            check(set(r)==fields and integer(r['at'],account.MIN_TIME,now),'CLOCK')
            if self.capacity:
                check(r['observation']==personal.current(self)[1],'OBSERVATION_CHANGED')
            if r['binding']!=release:
                blockers.append('OFFLINE_RELEASE')
        if self.personal:
            count,revision,record = personal.current(self)
            form,facts = self.assess(record,release,now,self.terms())
            if self.key and not self.book and facts['record']=='RECORDED':
                key_limit.check_history(self,count,record['values'])
            if self.capacity:
                self.choice_policy.sequence(self,count,release)
            form['revision'] = revision
            good_account = facts['account_eligible']
            # Reviewability permits entering the decision desk only. It never
            # certifies a price, and cannot substitute for decision 2 or 3.
            good_price = facts['reviewable'] if self.residual else facts['price_eligible']
            if self.residual and any(os.path.lexists(self.state/name) for name in
                                     ('s2-approval.json','count-only.json','smoke-approval.json')):
                blockers.append('APPROVAL_CHANGED')
        else:
            form,sources = self.io.evidence(self.state)
            facts = account.inspect(form,sources,self.io.realm,b.installation,h.installation,now)
            good_account,good_price = facts['account']=='VERIFIED',facts['price']=='VERIFIED'
        if not good_account:
            blockers.append('ACCOUNT_UNVERIFIED')
        if not good_price:
            blockers.append('PRICE_SCOPE_UNVERIFIED')
        if self.exists('revoked'):
            blockers.append('REVOKED')
        return blockers,b,h,release,p,form,facts,now

    def _required(self):
        blockers,*values = self.conditions()
        if blockers:
            raise Stop(blockers[0])
        return values

    def issue(self):
        b,h,release,p,form,facts,now = self._required()
        check(not h.steps and not self.exists('consumed'),'RUN_CONSUMED')
        end = min(now+p['approval_seconds'],facts['expires'])
        check(end-now>=MIN_SEND,'EXPIRED')
        if self.carry or self.capacity:
            from .smoke_store import day
            check(day(now)==day(end-1),'PERIOD')
        check(not self.exists('issue') and not any(self.exists('decision-'+str(i))
              for i in range(1,7)),'RUN_CONSUMED')
        if self.capacity:
            now,end = self.choice_policy.claim(self,b,release,form)
        # A long dashboard review on the same desk does not consume authority time.
        self.start = self.io.monotonic()
        self.first = now
        ticket = dict(id=uuid4().hex,start=now,end=end,release=digest(self.load('release')),
                      evidence=digest(form),policy=digest(p),realm=self.io.realm)
        save(self.path('issue'),ticket)
        try:
            for i in range(5):
                grant,last = self.read(i)
                self._decide(i,grant,last)
            grant,_ = self.read(5)
            if self.capacity:
                self.book.guard()
                check(self.read(5)[0]==grant and grant.expires-self.now()>=MIN_SEND,'EXPIRED')
                save(self.path('issued'),dict(run=grant.fingerprint))
            return grant
        except BaseException:
            if not self.exists('revoked'):
                self.revoke()
            raise

    def _decide(self,index,g,last):
        challenge = f'S2 {index+1} {last[:16]}'
        if self.personal:
            challenge = g.policy_id+' '+challenge
        extra = {}
        review = None
        if self.residual:
            _,_,_,_,form,review,_ = self._required()
            check(digest(form)==g.account_review,'APPROVAL_CHANGED')
        if self.residual and index==1:
            extra['choices'] = b3.ask(self.io,review['required_choices'],last,
                                      policy_id=g.policy_id,risks=self.choice_policy.RISKS)
        else:
            message = screen(index,challenge,g.expires,g.account_review,self.personal,review)
            check(self.io.ask(message)==challenge,'CANCELLED')
        check(self.read(index)==(g,last),'APPROVAL_CHANGED')
        save(self.path('decision-'+str(index+1)),
             dict(index=index+1,action=risk.DECISIONS[index],previous=last,at=self.now(),**extra))

    def read(self,count):
        b,h,release,p,form,facts,now = self._required()
        check(self.exists('issue'),'APPROVAL_REQUIRED')
        ticket = self.load('issue')
        if self.capacity:
            self.choice_policy.verify_claim(self,ticket)
        previous,fingerprint = verify_chain(self,ticket,form,facts,p,count,now)
        check(self.io.monotonic()-self.start<ticket['end']-ticket['start'],'EXPIRED')
        fields = managed_plan(self.db.context,b,h,ticket,p,self.db.root.name,fingerprint,now)
        g = ManagedGrant(approval_id=ticket['id'],**fields)
        verify_local(g,self.db,b.installation,b.owner,b.receipts,now,desk=self)
        return g,previous

    def status(self):
        blockers,b,h,release,p,form,facts,now = self.conditions()
        consumed = bool(h.steps or self.exists('consumed'))
        done = 0
        valid_until = None
        if not blockers and self.exists('issue'):
            for i in range(1,6):
                if not self.exists('decision-'+str(i)):
                    break
                done = i
            try:
                g,_ = self.read(done)
                valid_until = expiry(g.expires)
            except Stop as exc:
                done = 0
                blockers.append(str(exc))
        if self.capacity and done==5 and (not self.exists('issued') or
                self.load('issued')!=dict(run=g.fingerprint)):
            blockers.append('ISSUE_INCOMPLETE')
        if consumed:
            blockers.append('RUN_CONSUMED')
        elif self.residual and done<5 and self.exists('issue'):
            blockers.append('ISSUE_INCOMPLETE_OR_INVALID')
        if done<5:
            blockers.extend(REQUIRED[done:5])
            if done<3:
                blockers.append('PRICE_SCOPE_UNVERIFIED')
        if not consumed or not self.exists('decision-6'):
            blockers.append('FINAL_CONFIRMATION_REQUIRED')
        elif done==5:
            g,_ = self.read(6)
            check(self.load('consumed')==dict(run=g.fingerprint),'APPROVAL_CHANGED')
            done = 6
        details = {}
        if self.residual:
            details['review'] = b3.explain(facts,done,blockers)
        return dict(**details,implementation='CONNECTED',default='STRICT',provider_bound_status='UNVERIFIED',
                    strict_reason='BOUND_UNVERIFIED',managed_basis='G_ESTIMATE_REQUIRES_SEPARATE_REVIEW',
                    release_eligible='OFFLINE_RELEASE' not in blockers and not b.blockers,
                    evidence=facts,decisions=done,expires=valid_until,active=False,
                    user_authority='CONSUMED' if consumed else
                    'AWAITING_FINAL' if done==5 else 'BLOCKED',
                    blockers=sorted(set(blockers)),actual_result='SEE_LEDGER' if h.steps else 'NOT_RUN')

    def confirm(self):
        g,last = self.read(6)
        check(self.active==(g,last) and self.load('consumed')==dict(run=g.fingerprint),
              'RUN_CONSUMED')
        check(g.expires-self.now()>=MIN_SEND,'EXPIRED')
        check(not self.exists('revoked'),'REVOKED')

    def check_key(self,key):
        if self.personal:
            _,_,_,_,form,_,_ = self._required()
            check(self.active and digest(form)==self.active[0].account_review and self.route and
                  all(personal.parse(k,v)==form['record']['values'][k]
                      for k,v in zip(personal.TARGET,self.route)),'CREDENTIAL_SCOPE')
            if self.remainder:
                from .remainder import credential_boundary
                credential_boundary(key,form['record']['values']['key_label'])
            # Session continuity only. No assertion of provider key ownership.
            mark = sha256(key.encode())
            if self.session is None:
                self.session = mark
            check(hmac.compare_digest(mark,self.session),'CREDENTIAL_SCOPE')
            return
        form,_ = self.io.evidence(self.state)
        check(self.active and digest(form)==self.active[0].account_review
              and hmac.compare_digest(sha256(key.encode()),form['account']['credential_binding']),
              'CREDENTIAL_SCOPE')

    def run(self,checkpoint=lambda _:None):
        from . import s2
        from .smoke_secret import S2Channel
        check(not self.exists('consumed') and not self.exists('decision-6')
              and not self.db.read().steps,'RUN_CONSUMED')
        if self.capacity:
            check(self.exists('issued'),'ISSUE_INCOMPLETE')
            try:
                self.book.guard()
                g,last = self.read(5)
                check(self.load('issued')==dict(run=g.fingerprint),'APPROVAL_CHANGED')
                check(g.expires-self.now()>=MIN_SEND,'EXPIRED')
            except BaseException:
                if not self.exists('revoked') and not self.exists('consumed'):
                    self.revoke()
                raise
        else:
            g,last = self.read(5)
        # A crash or refusal during the final prompt is terminal too.
        if self.remainder:
            self.book.guard()
            check(not self.exists('revoked') and g.expires-self.now()>=MIN_SEND,'EXPIRED')
        save(self.path('consumed'),dict(run=g.fingerprint))
        try:
            if self.personal:
                self.route = personal.routing(self)
            if self.book:
                from .reconciliation import identifier
                warning = ('키·잔액 표시 상태·활동이나 한도 변경, 노출 우려 시 취소하세요.' if self.capacity else
                           '키 교체·유출 우려·귀속 또는 잔액 불확실 시 취소하세요.')
                current = self.io.ask('[key_id] 최종 전용 키의 공개 ID만 입력하세요. 비밀키 금지. '+warning)
                from .evidence import tracking
                pin = tracking(current) if self.capacity else identifier('key_id',current)
                check(pin==self.book.evidence().get('key_digest'),'KEY_LINK')
            self._decide(5,g,last)
            self.active = self.read(6)
            self.confirm()
            client = S2Channel(g,self.db,self.confirm,desk=self)
            return s2.execute(self.db,g.installation,g,client,wall=self.io.wall,checkpoint=checkpoint)
        finally:
            self.active = self.session = self.route = None
