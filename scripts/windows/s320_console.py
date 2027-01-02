"""Direct Windows console only. No answer file, canned operational answers or API switches."""
import os
import sys
from uuid import uuid4

from ai_chem_agent import check, smoke_secret, remainder
from ai_chem_agent.smoke_policy import digest
import s319_archive as history
import s320_policy as p
import s320_book as books
import s320_session as session


def interactive():
    check(os.name=='nt' and all(s and s.isatty() for s in (sys.stdin,sys.stdout,sys.stderr)),
          'CONSOLE_REQUIRED')


def ask(prompt):
    interactive()
    return smoke_secret.hidden(prompt+' (입력 비표시, Enter 제출, Esc 취소)')


def display(costs,fields):
    short = max(0,costs['values']['month']-2000000000)
    print('UTC',costs['prior']['utc_month'],'월 USD 2.00 기준 부족',short,'nUSD')
    if short:
        print('현재 월 약정이 1,308,800,000 이하가 되면 2.00 유지 가능. 이번 전량은 2.50 필요.')
        print('미적용 시 취소 후 기존 키만 확인 https://platform.openai.com/api-keys · 이미 적용 시 변경 불필요')
    print('제안 · 조직/프로젝트 Spend, 월 키 USD, 순액, 안전한 첫 목록 오답 처리',
          fields['org'],fields['project'],fields['key'],fields['balance'],fields['wrong'])
    print('기존 대비 부족 nUSD',costs['shortfalls'])
    print('CONTINUE는 정산·안전 확인된 첫 목록 범위 내 오답만 실패로 닫고 다음 세션 진행')
    print('nUSD 신규 포함 요청/단계/일/월/캠페인/Sol/Astra',
          *(costs['values'][k] for k in ('request','stage','daily','month','campaign','sol','astra')))
    print('월 내부 잔여',costs['remaining_internal'],'· 청구 보장 아님 · 노출 기준',costs['combined_risk'])
    print('\n'.join(p.SUMMARY))


class Console:
    def __init__(self,book,public):
        check(type(book) is books.Campaign and book.active is None,'SESSION_CHANGED')
        self.book,self.public = book,dict(public)
        self.auth = self.paid = self.secret = None
        self.spent = False
        self.nonce = digest(uuid4().hex)
        book.active = self

    def route(self):
        for k in history.PUBLIC:
            history.match(self.book.prior,k,self.public[k])
        return [self.public[k] for k in history.PUBLIC[:2]]

    def target(self):
        for key in history.PUBLIC:
            if key not in self.public:
                self.public[key] = ask('누락된 공개 항목만 입력 '+key+' · 비밀키 금지')
        self.route()
        print('원장 대조 완료 · 조직/프로젝트/표시명/Tracking ID 지문 접두',
              *(self.book.prior['target'][k][:10] for k in history.PUBLIC[:3]),
              self.book.prior['tracking'][:10])

    def review_offer(self):
        book = self.book
        fields = p.offer(book.prior,book.clock.now(),{})
        book.meter.stage = 'review'
        while True:
            at = book.clock.now()
            costs = p.projection(book.prior,at)
            # Never echo unchecked input from the correction prompt.
            self.form = books.offer(book,at,fields,self.nonce)
            display(self.form['costs'],fields)
            check(not costs['after_amendment'],'LIMIT_SCOPE')
            book.meter.until = min(at+3600,(p.gate.day(at)+1)*86400-9*3600)
            self.target()
            action = ask('동의 시 승인 / 수정 / 상세 / 그 외 취소')
            if action=='상세':
                print(p.artifact('policy.md',p.TEXT).decode().split('~~~json')[0],p.PIN)
                continue
            if action=='수정':
                name = ask('변경 항목 하나 org / project / key / balance / wrong')
                check(name in fields,'FIELD')
                value = ask(dict(org='NOT_VISIBLE 또는 명시 무제한 NO_LIMIT',project='NOT_VISIBLE만 허용',
                                 key='2.00 또는 2.50',balance='NOT_DISPLAYED 또는 REMAINING 금액',
                                 wrong='STOP 또는 CONTINUE')[name])
                check(name!='balance' or value=='NOT_DISPLAYED' or
                      value.startswith('REMAINING '),'BALANCE_FORMAT')
                fields = dict(fields,**{name:value})
                continue
            check(action=='승인','DECLINED')
            self.review = books.decision(self.form,book.clock.now())
            break

    def confirm(self):
        b = self.book
        b.vacant()
        at = b.clock.now()
        check(books.deadline(self.form['at'],at)-at>=p.MIN_ISSUE,'ISSUE_MARGIN')
        b.meter.stage = 'credential'
        self.secret = smoke_secret.inject(smoke_secret._console)
        remainder.credential_boundary(self.secret,b.prior['target']['key_label'])
        self.route()
        check(self.secret not in self.public.values(),'CREDENTIAL_SCOPE')
        now = b.clock.now()
        left = books.deadline(self.form['at'],now)-now
        check(left>=p.MIN_ISSUE,'ISSUE_MARGIN')
        print('전용 키 대상 지문',b.prior['tracking'][:12],
              '기존 유료 Sol S2 2건 보존 · 신규 Sol/Astra S2와 R1 총 4세션')
        print('USD 0.691200 내부 예약, 실제 초과 가능 · 발급 시 최대 잔여',left,'초')
        b.meter.stage = 'final'
        check(ask('지금 실행 입력 직후 일회 선점·영구 소모 및 유료 발송, 그 외 취소')=='실행','DECLINED')
        self.paid = books.final(self.review,b.clock.now())
        b.meter.stage = 'claim'

    def run(self):
        b = self.book
        check(not b.memory and self.paid is None,'LANE')
        interactive()
        try:
            b.vacant()
            self.review_offer()
            self.confirm()
            self.seal = digest([self.form,self.review,self.paid])
            b.issue(self)
            return session.run(b)
        finally:
            self.secret = None
            self.public.clear()

    def simulate(self):
        b = self.book
        check(b.memory,'MEMORY_ONLY')
        at = b.clock.now()
        self.form = books.offer(b,at,p.offer(b.prior,at,{}),self.nonce)
        self.review = books.decision(self.form,at)
        self.paid = books.final(self.review,at)
        self.seal = digest([self.form,self.review,self.paid])
        b.issue(self)
        return session.run(b,session.Witness())
