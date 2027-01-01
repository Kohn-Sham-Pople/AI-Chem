"""B3.12. An amendment is neither a payment grant nor a second attempt."""
from uuid import uuid4

from ai_chem_agent import check, persistence, security, smoke_secret
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_agent.smoke_store import day
import s3_book as ledger
import s3_cli
import s3_engine as base
import s311_engine as sol
import s312_policy as p

NOTICE = dict(s3_cli.PROMPTS,**p.AMEND)
NOTICE.update(p.DECISIONS)
NOTICE.update(final='현재 사용·계정·가격·한도 변경 없음. 지금 Sol 한 표본만 유료 전송. 최대 HTTP 4회',
              practice='비밀키 없는 연습 완료. 아직 개정 결정이나 승인이 아님')


def confirm(name,token):
    phrase = name.upper()+' '+token[:10]
    return smoke_secret.hidden(NOTICE[name]+'\n개별 동의 시 정확히 입력  '+phrase)==phrase


class Independent(ledger.Book):
    policy = p
    order = sol.Sample.order
    requests = len(order)

    def check_install(self):
        super().check_install()
        b = self.binding
        check(b['text']==p.TEXT and b['event']==digest(self.prior)
              and self.prior['weekly']=='ARITHMETIC_ONLY','EVENT_CHANGED')
        check(b['lane']==('memory' if self.memory else 'operator') and
              self.prior['evidence']==('ISOLATED_HTTP' if self.memory else 'PROVIDER_USAGE'),
              'LANE')

    def decide(self,name,token):
        if self.memory:
            return name in NOTICE and len(token)==64
        return confirm(name,token)

    def decision_path(self,form):
        return self.root/('adoption-'+digest(form)[:24]+'.json')

    def adopt(self):
        self.vacant()
        _,form = self.latest()
        check(form['kind']=='practice','PRACTICE_REQUIRED')
        self.validate(form,self.clock.now())
        path = self.decision_path(form)
        check(not ledger.exists(path),'ALREADY_ADOPTED')
        record = dict(release=self.identity,form=digest(form),policy=p.PIN,
                      event=self.binding['event'],choices=[])
        for name in p.AMEND:
            token = digest([record,name])
            check(self.decide(name,token) is True,'DECLINED')
            at = self.clock.now()
            last = record['choices'][-1][1] if record['choices'] else form['at']
            check(at>=last,'DECISION_TIME')
            record['choices'].append([name,at,token])
        self.vacant()
        check(form==self.latest()[1],'REVIEW_CHANGED')
        now = self.clock.now()
        self.validate(form,now)
        check(now>=record['choices'][-1][1],'DECISION_TIME')
        ledger.append(path,record)
        self.permission(form,self.clock.now())

    def permission(self,form,now):
        path = self.decision_path(form)
        check(form['kind']=='practice' and ledger.exists(path),'ADOPTION_REQUIRED')
        self.validate(form,now)
        record = ledger.read(path)
        expected = dict(release=self.identity,form=digest(form),policy=p.PIN,
                        event=self.binding['event'],choices=[])
        choices = record.get('choices')
        check(type(choices) is list and len(choices)==len(p.AMEND),'AMENDMENT_INCOMPLETE')
        last = form['at']
        for name,row in zip(p.AMEND,choices):
            check(type(row) is list and len(row)==3 and integer(row[1],last,now),'DECISION_TIME')
            last = row[1]
            expected['choices'].append([name,last,digest([expected,name])])
        check(digest(record)==digest(expected),'AMENDMENT_INVALID')
        return digest(record)

    def issue(self):
        self.vacant()
        _,form = self.latest()
        amendment = self.permission(form,self.clock.now())
        check(self.decide('claim',digest([form,amendment])) is True,'DECLINED')
        self.vacant()
        start = self.clock.now()
        check(form==self.latest()[1] and amendment==self.permission(form,start),'REVIEW_CHANGED')
        end = min(start+900,form['obs']['expires'],(day(start)+1)*86400-9*3600)
        check(end-start>=self.requests*31,'TIME_SHORT')
        # One atomic claim across installations. A partial claim is permanently spent.
        security.create_private(self.anchor)
        claim = dict(id=uuid4().hex,release=self.identity,form=digest(form),start=start,end=end,
                     anchor=persistence.identity(self.anchor,True),amendment=amendment)
        ledger.append(self.anchor/'claim',claim)
        security.create_private(self.log)
        ledger.append(self.log/'claim',claim)
        choices = []
        for name in p.required(form['obs']):
            check(not ledger.exists(self.stopped),'REVOKED')
            check(self.decide(name,digest([claim,choices,name])) is True,'DECLINED')
            at = self.clock.now()
            check(integer(at,start if not choices else choices[-1][1],end-self.requests*31),'TIME_SHORT')
            choices.append([name,at])
        self.check_install()
        check(not ledger.exists(self.stopped) and form==self.latest()[1] and
              self.permission(form,self.clock.now())==amendment,'REVOKED_OR_CHANGED')
        grant = dict(claim=digest(claim),choices=choices)
        ledger.append(self.anchor/'grant',grant)
        ledger.append(self.log/'grant',grant)
        return self.authority(True,self.requests)

    def authority(self,current=False,remaining=0):
        ledger.checked_directory(self.anchor)
        claim = ledger.read(self.anchor/'claim')
        _,form = self.latest()
        check(claim['amendment']==self.permission(form,claim['start']),'AMENDMENT_CHANGED')
        auth = super().authority(current,remaining)
        check(ledger.read(self.anchor/'claim')==claim,'CLAIM_CHANGED')
        return auth

    def consume(self):
        # Even refusal at the console, expiry or clock rollback cannot restore this Run.
        check(not ledger.exists(self.used),'ALREADY_USED')
        auth = self.authority()
        ledger.append(self.used,auth)
        ledger.append(self.log/'started',auth)
        check(auth==self.authority(True,self.requests),'GRANT_CHANGED')
        return auth


class Session(sol.Session):
    """Same U2-SOL-3 parser and request builder. Recheck after logging every intent."""
    @property
    def peer(self):
        return self

    @peer.setter
    def peer(self,value):
        self.channel = value

    def send(self,path,body,cancelled):
        check(type(self.channel) is base.Console or self.writer.book.memory,'LANE')
        self.writer.check(self.writer.book.requests-self.n+1)
        return self.channel.send(path,body,cancelled)


def reconcile(book):
    check(type(book) is Independent,'LANE')
    result = base._replay(book)
    rows = book.rows(book.authority())
    check(result['tip']==digest(rows),'AUDIT_CHANGED')
    for i,row in enumerate(rows):
        if row['kind']=='reserve' and row['turn']==1:
            check(row['binding']==p.check_files()['request']['first'],'AUDIT_MATRIX')
        if row['kind'] in ('cost','reference'):
            echo = row['echo']
            check(echo['rule']==p.RULE and echo['seq']==row['seq'],'AUDIT_ECHO')
            if row['kind']=='reference':
                check(echo['billing_faults'][0]==row['reason'],'AUDIT_REFERENCE')
            else:
                check(not echo['billing_faults'] and not echo['issues'] and echo['choice_match']
                      and echo['hosted']=='ZERO','AUDIT_BILLING')
                if echo['evaluation_faults']:
                    check(i+1==len(rows) or rows[i+1]['kind']=='hold','AUDIT_ASSESSMENT')
    pending = p.old.PENDING
    return dict(result,version='B3.12',ranking='HOLD',s4='HOLD',previous_unresolved_nusd=pending,
                combined_unresolved=pending+result['unresolved_nusd'],previous_settled_nusd=6682000)


def run(book,memory=None):
    check(type(book) is Independent,'LANE')
    return base._drive(book,book.decide,memory,Session,(p.SOL,),reconcile)
