"""One independent installation. S3 claim/anchor logic, distinct S4 scope and decisions."""
from uuid import uuid4

from ai_chem_agent import check, persistence, security
from ai_chem_agent.smoke_policy import digest, integer
import s3_book as ledger
import s315_engine as previous
from s315_engine import deadline, expiry, targets
import s317_policy as p

NOTICE = dict(p.AMEND,**p.DECISIONS,
              claim='이후 중단해도 일회 기회 영구 소모. 지금 S4 Sol S2만 선점',
              review='관측·비용 및 독립 세션 한정 검토 완료',
              practice='비밀키 없는 연습만 완료. 채택·승인 아님',
              revoke='이번 설치의 실행권 영구 철회. 전송 취소·비용 환불 보장 없음',
              final='계정·가격·전체 활동·보관·여력·변경권 유지. 지금 Sol S4 S2 한 건만 유료 전송')


class Questions(previous.Questions):
    def label(self,name):
        check(self.i<len(self.fields) and name==self.fields[self.i],'PROMPT_ORDER')
        self.i+=1
        label = '%s %d/%d %s (남은 질문 %d개)'%(self.stage,self.i,len(self.fields),name,len(self.fields)-self.i)
        if self.end is not None:
            label+=' · 만료 '+expiry(self.end)+' · 남은 초 '+str(max(0,self.end-ledger.Clock().now()))
        print(label,flush=True)
        return 'Q%d_%s'%(self.i,name.upper())

    def confirm(self,name,token):
        phrase = name.upper()+' '+token[:10]
        def validate(value):
            check(value==phrase,'DECLINED')
            return True
        return self.ask(name,NOTICE[name]+'\n개별 동의 시 정확히 입력  '+phrase,validate)


def binding(root,prior,owner,head,tree,lane):
    return dict(lane=lane,head=head,tree=tree,operator=owner,policy=p.PIN,text=p.TEXT,
                matrix=p.MATRIX,installation=persistence.identity(root,True),
                prior=prior,event=digest(prior))


class Pilot(previous.Sample):
    policy = p
    order = tuple((p.MODEL,t,k) for t in range(1,4) for k in ('count','generation'))
    requests = len(order)

    def check_install(self):
        ledger.Book.check_install(self)
        b = self.binding
        check(b['event']==digest(self.prior) and b['matrix']==p.MATRIX and b['text']==p.TEXT
              and self.root.name==p.ROOT and self.prior['evidence']==(
                  'ISOLATED_HTTP' if self.memory else 'PROVIDER_USAGE'),'B317_LANE')

    def decide(self,name,token):
        if self.memory:
            return name in NOTICE and len(token)==64
        return self.panel.confirm(name,token)

    def _decision(self,form,now,record):
        self.validate(form,now)
        check(form['kind']=='practice','PRACTICE_REQUIRED')
        result = dict(release=self.identity,form=digest(form),policy=p.PIN,
                      scope=[p.MODEL,'S4','S2',p.CAP,p.TOTAL,p.MATRIX],event=self.binding['event'],choices=[])
        if record is not None:
            check(type(record.get('choices')) is list and len(record['choices'])==len(p.AMEND),
                  'AMENDMENT_INCOMPLETE')
        last = form['at']
        for i,name in enumerate(p.AMEND):
            token = digest([result,name])
            if record is None:
                check(self.decide(name,token) is True,'DECLINED')
                now = at = self.clock.now()
            else:
                at = record['choices'][i][1]
            check(integer(at,last,now),'DECISION_TIME')
            result['choices'].append([name,at,token])
            last = at
        return result

    def permission(self,form,now):
        path = self.decision_path(form)
        check(ledger.exists(path),'ADOPTION_REQUIRED')
        record = ledger.read(path)
        expected = self._decision(form,now,record)
        check(digest(record)==digest(expected),'AMENDMENT_INVALID')
        values = form['costs']['values']
        check(values['model']==p.CAP and values['stage']==p.TOTAL and
              not p.gaps(values,dict(p.limits(),model=p.CAP)),'ADOPTED_LIMITS')
        return digest(record)

    def check_activity(self,form):
        if not self.memory:
            check(form["obs"]["activity"]==digest(self.activity),"ACTIVITY_CHANGED")

    def authority(self,current=False,remaining=0):
        auth = super().authority(current,remaining)
        if current:
            self.check_activity(self.latest()[1])
        return auth

    def issue(self):
        self.vacant()
        _,form = self.latest()
        self.check_activity(form)
        now = self.clock.now()
        amendment = self.permission(form,now)
        end = deadline(form,now)
        check(end-now>=self.requests*31,'TIME_SHORT')
        self.panel = Questions('Issue',['claim',*p.required(form['obs'])],end)
        check(self.decide('claim',digest([form,amendment])) is True,'DECLINED')
        self.vacant()
        start = self.clock.now()
        check(start>=now and form==self.latest()[1] and
              amendment==self.permission(form,start),'REVIEW_CHANGED')
        end = self.panel.end = deadline(form,start)
        check(end-start>=self.requests*31,'TIME_SHORT')
        # Permanent one-use boundary, including refusal after this point.
        security.create_private(self.anchor)
        claim = dict(id=uuid4().hex,release=self.identity,form=digest(form),start=start,end=end,
                     anchor=persistence.identity(self.anchor,True),amendment=amendment)
        ledger.append(self.anchor/'claim',claim)
        security.create_private(self.log)
        ledger.append(self.log/'claim',claim)
        choices = []
        for name in p.required(form['obs']):
            check(not ledger.exists(self.stopped),'REVOKED')
            token = digest([claim,choices,name])
            check(self.decide(name,token) is True,'DECLINED')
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
