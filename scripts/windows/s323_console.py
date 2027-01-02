"""Interactive console only. Never accept a confirmation via a script argument."""

from uuid import uuid4
import re

from ai_chem_agent import check, smoke_secret, remainder
from ai_chem_agent.smoke_policy import digest
from s320_console import interactive, ask
import s319_archive as history
import s323_policy as p
import s323_book as books
import s323_session as session


def read_word(prompt,allowed):
    # Never echo arbitrary text (including credentials accidentally pasted here).
    import msvcrt
    interactive()
    print(prompt,"· 지금 입력 후 Enter",flush=True)
    text = ''
    invalid = False
    while True:
        key = msvcrt.getwch()
        if key in ('\x03','\x1b'):
            raise KeyboardInterrupt
        if key=='\r':
            if msvcrt.kbhit():
                while msvcrt.kbhit():
                    msvcrt.getwch()
                check(False,'PRIVATE_INPUT')
            word = text.strip(' ')
            if invalid or word not in allowed:
                print('다시 입력',flush=True)
                return None
            print(word,flush=True)
            return word
        if key=='\x15':
            text,invalid = '',False
        elif key=='\b':
            text = text[:-1]
        elif len(text)<32:
            text += key
        else:
            invalid = True
        if 'RUN' in allowed:
            # Show only confirmation prefixes, never arbitrary pasted input.
            visible = text if text and any(x.startswith(text) for x in ('RUN','실행')) else ''
            print('\r'+visible.ljust(8),end='\r',flush=True)


def confirm_word(prompt,*choices):
    allowed = (*choices,'','취소','N','CANCEL')
    while True:
        value = read_word(prompt,allowed)
        if value is not None:
            check(value in choices,'DECLINED')
            return value


def correction(prompt,valid):
    while True:
        word = ask(prompt).strip()
        check(word,'DECLINED')
        if valid(word):
            return word
        print('해당 항목만 다시 입력하세요.')


def display(costs,fields):
    vals = costs['values']
    print('UTC 월',costs['prior']['utc_month'],'기존 정산/미결 nUSD',p.PAID,p.PENDING)
    print('선택한 월 키 USD',fields['key'],'유지 가능' if costs['remaining_internal']>=0 else '부족',
          '월 총약정 / 적용 제외 / 신규 포함 유효액 / 내부 여력 nUSD',
          vals['month'],costs['applied'],costs['monthly'],costs['remaining_internal'])
    print('월 산식',fields['month'],'PROVEN은 동일 월 완전 미전송만 제외, GROSS는 전액 유지',
          '· 입증 후보',len(costs['qualified']),'개',costs['eligible'])
    print('조직·프로젝트 Spend, 순액, 안전한 목록 오답',fields['org'],fields['project'],fields['balance'],fields['wrong'])
    print('CONTINUE는 정산·안전 확인한 단일 목록 값 오답만 실패 기록 후 다음 표본 진행. STOP은 중단')
    print('신규 포함 요청/단계/일/캠페인/Sol/Astra',*(vals[k] for k in ('request','stage','daily','campaign','sol','astra')))
    print('한도별 현행/기존 총약정/신규/순부족/이번 한도/여력 (nUSD)')
    for label,row in costs['table'].items():
        print(label,*row)
    print('기존 노출',p.PRIOR,'포함',costs['combined_risk'],'내부 여력은 실제 가용액이 아닙니다.')
    print('변경 사항이나 모르는 사실이 있으면 승인 금지. 수정 또는 취소하세요.')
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
        for k in (*history.PUBLIC[:2],'tracking'):
            history.match(self.book.prior,k,self.public[k])
        return [self.public[k] for k in history.PUBLIC[:2]]

    def target(self):
        # Only org and project go to the provider. The display label is
        # already sealed as a digest and never needs to be typed again.
        absent = [k for k in (*history.PUBLIC[:2],'tracking') if k not in self.public]
        if not books.pin(self.book.prior['target'].get('key_label')):
            absent.append('key_label')
        if absent:
            print('기존 공개 정보 누락',*absent,'· 기존 CSV 쌍과 검토 경로를 확인하세요.')
            check(False,'MISSING_PUBLIC')
        self.route()
        print('원장 대조 완료 · 조직/프로젝트/표시명/Tracking ID 지문 접두',
              *(self.book.prior['target'][k][:10] for k in history.PUBLIC[:3]),
              self.book.prior['tracking'][:10])

    def review_offer(self):
        book = self.book
        fields = dict(p.DEFAULT)
        book.meter.stage = 'review'
        while True:
            at = book.clock.now()
            costs = p.projection(book.prior,at,fields['month'],fields['key'])
            blocked = set(costs['after_amendment'])-{'month'}
            if blocked:
                print('키 입력 전 중단',*sorted(blocked),'· 기간, 기존 약정과 가격 근거를 확인하세요.')
                check(False,'LIMIT_SCOPE')
            if costs['remaining_internal']<0:
                print('선택 월 한도 부족 nUSD',-costs['remaining_internal'],'기존 약정 유지')
                if costs['monthly']>3000000000:
                    print('USD 3.00도 부족합니다. 증명 범위와 기간만 재검토하세요. 증액·자동 전송 없음.')
                else:
                    print('기존 키의 실제 적용액과 미전송 입증 범위를 확인하세요. 자동 변경 없음.')
                action = confirm_word('수정 또는 취소','수정')
            else:
                self.form = books.offer(book,at,fields,self.nonce)
                display(self.form['costs'],fields)
                book.meter.until = min(at+3600,(p.gate.day(at)+1)*86400-9*3600)
                self.target()
                action = confirm_word('A(승인) / 수정 / 상세 / 빈 입력 취소','A','승인','수정','상세')
            if action=='상세':
                print(p.artifact('policy.md',p.TEXT).decode().split('~~~json')[0],p.PIN)
                continue
            if action=='수정':
                name = correction('변경 항목 하나 org / project / key / balance / wrong / month',
                                  lambda k:k in fields)
                options = dict(org=('NOT_VISIBLE','NO_LIMIT'),project=('NOT_VISIBLE',),
                               key=('2.50','3.00'),balance=('NOT_DISPLAYED','REMAINING 금액'),
                               month=('GROSS','PROVEN'),wrong=('STOP','CONTINUE'))
                def valid(v):
                    if name=='balance':
                        return v=='NOT_DISPLAYED' or re.fullmatch(r'REMAINING [0-9]{1,6}(?:[.][0-9]{1,9})?',v)
                    return v in options[name]
                value = correction(' 또는 '.join(options[name]),valid)
                fields = dict(fields,**{name:value})
                continue
            self.review = books.decision(self.form,book.clock.now())
            break

    def confirm(self):
        b = self.book
        b.meter.stage = 'preflight'
        b.vacant()
        at = b.clock.now()
        check(books.deadline(self.form['at'],at)-at>=p.MIN_ISSUE,'ISSUE_MARGIN')
        b.meter.stage = 'credential'
        print("전용 키 · 지금 입력 후 Enter",flush=True)
        self.secret = smoke_secret.inject(smoke_secret._console)
        remainder.credential_boundary(self.secret,b.prior['target']['key_label'])
        self.route()
        check(self.secret not in self.public.values(),'CREDENTIAL_SCOPE')
        b.meter.stage = 'final'
        while True:
            now = b.clock.now()
            left = books.deadline(self.form['at'],now)-now
            check(left>=p.MIN_ISSUE and not b.revoked(),'ISSUE_MARGIN')
            print('전용 키 지문',b.prior['tracking'][:12],'Sol P1 대체 → Astra P1 최초, 이전 단계 전송 0',
                  '· USD 0.486400 예약 · 초과 가능 · 발급 시 최대 잔여',left,'초')
            word = read_word('RUN(실행) 입력 후 영구 선점·유료 발송 / 빈 입력 취소',
                             ('RUN','실행','','취소','N','CANCEL'))
            if word is not None:
                check(word in ('RUN','실행'),'DECLINED')
                break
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
        self.form = books.offer(b,at,dict(p.DEFAULT),self.nonce)
        self.review = books.decision(self.form,at)
        self.paid = books.final(self.review,at)
        self.seal = digest([self.form,self.review,self.paid])
        b.issue(self)
        return session.run(b,session.Witness())
