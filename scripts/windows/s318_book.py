"""Atomic exclusion with B3.17, one full S4 envelope and no retry."""
from uuid import uuid4

from ai_chem_agent import check, persistence, security
from ai_chem_agent.smoke_policy import digest, integer
import s3_book as ledger
import s315_engine as previous
from s315_engine import expiry, targets
import s318_policy as p

NOTICE = dict(p.AMEND,**p.DECISIONS,
              claim='이후 중단해도 일회 기회 영구 소모. B3.17 Sol S2도 영구 차단하고 S4 네 세션을 한 번만 선점',
              review='관측·비용 및 네 독립 세션 검토 완료',
              practice='비밀키 없는 연습만 완료. 채택·승인 아님',
              revoke='이번 설치의 실행권 영구 철회. 전송 취소·비용 환불 보장 없음',
              final='계정·가격·전체 활동·보관·여력·변경권 유지. 지금 S4 네 세션만 유료 전송')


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


class Campaign(previous.Sample):
    policy = p
    order = tuple((m,case,t,k) for m,case in p.ORDER for t in range(1,4) for k in ('count','generation'))
    requests = len(order)

    def check_install(self):
        ledger.Book.check_install(self)
        b = self.binding
        check(b['event']==digest(self.prior) and b['matrix']==p.MATRIX and b['text']==p.TEXT
              and self.root.name==p.ROOT and self.prior['evidence']==(
                  'ISOLATED_HTTP' if self.memory else 'PROVIDER_USAGE'),'B318_LANE')

    def decide(self,name,token):
        if self.memory:
            return name in NOTICE and len(token)==64
        return self.panel.confirm(name,token)

    def _decision(self,form,now,record):
        self.validate(form,now)
        check(form['kind']=='practice','PRACTICE_REQUIRED')
        result = dict(release=self.identity,form=digest(form),policy=p.PIN,
                      scope=["S4",p.allocations(),p.TOTAL,p.MATRIX],event=self.binding['event'],choices=[])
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
        check(values['stage']==p.TOTAL and
              not p.gaps(values,p.limits(True)),'ADOPTED_LIMITS')
        return digest(record)

    def check_activity(self,form):
        if not self.memory:
            check(form["obs"]["activity"]==digest(self.activity),"ACTIVITY_CHANGED")

    def vacant(self):
        super().vacant()
        check(not ledger.exists(self.root.parent/(p.ROOT+'-revoked')),'REVOKED')

    def issue(self):
        self.vacant()
        _,form = self.latest()
        self.check_activity(form)
        now = self.clock.now()
        amendment = self.permission(form,now)
        end = deadline(form,now)
        check(end-now>=p.MIN_ISSUE,'TIME_SHORT')
        names = p.required(form['obs'])
        opened = now
        self.panel = Questions('Issue',[*names,'claim'],end-p.MIN_ISSUE)
        draft = dict(version='B318',release=self.identity,id=uuid4().hex,form=digest(form),
                     amendment=amendment,allocations=p.allocations(),reserve=p.TOTAL,choices=[])
        # Confirm the entire budget before crossing the shared irreversible boundary.
        for name in [*names,'claim']:
            check(self.decide(name,digest([draft,name])) is True,'DECLINED')
            at = self.clock.now()
            check(now<=at<=end-p.MIN_ISSUE,'TIME_SHORT')
            draft['choices'].append([name,at])
            now = at
        self.vacant()
        start = self.clock.now()
        check(start>=now and form==self.latest()[1] and
              amendment==self.permission(form,start),'REVIEW_CHANGED')
        check(end-self.clock.now()>=p.MIN_ISSUE,'TIME_SHORT')
        security.create_private(self.anchor)
        claim = dict(draft,start=start,end=end,opened=opened,
                     anchor=persistence.identity(self.anchor,True))
        ledger.append(self.anchor/'claim',claim)
        security.create_private(self.log)
        ledger.append(self.log/'claim',claim)
        self.check_install()
        check(not self.revoked() and form==self.latest()[1],'REVOKED_OR_CHANGED')
        grant = dict(version='B318',claim=digest(claim))
        ledger.append(self.anchor/'grant',grant)
        ledger.append(self.log/'grant',grant)
        return self.authority(True,self.requests)

    def revoked(self):
        return ledger.exists(self.stopped) or ledger.exists(self.root.parent/(p.ROOT+'-revoked'))

    def authority(self,current=False,remaining=0):
        self.check_install()
        _,form = self.latest()
        ledger.checked_directory(self.log)
        ledger.checked_directory(self.anchor)
        claim,grant = (ledger.read(self.anchor/name) for name in ('claim','grant'))
        check(set(claim)==set('version release id form amendment allocations reserve choices start end opened anchor'.split())
              and claim['version']=='B318' and claim['release']==self.identity
              and claim['form']==digest(form) and claim['anchor']==persistence.identity(self.anchor,True)
              and claim['allocations']==p.allocations() and claim['reserve']==p.TOTAL
              and grant==dict(version='B318',claim=digest(claim))
              and claim==ledger.read(self.log/'claim') and grant==ledger.read(self.log/'grant'),
              'SHARED_CLAIM_CHANGED')
        opened,start,end = (claim[k] for k in ('opened','start','end'))
        check(integer(opened,form['at'],start) and end==deadline(form,opened) and
              start<=end-p.MIN_ISSUE and claim['amendment']==self.permission(form,start),
              'CLAIM_PERIOD')
        choices = claim['choices']
        check([entry[0] for entry in choices]==[*p.required(form['obs']),'claim'],'DECISIONS')
        last = opened
        for _,at in choices:
            check(integer(at,last,start),'DECISION_TIME')
            last = at
        if current:
            check(not self.revoked(),'REVOKED')
            self.check_activity(form)
            now = self.clock.now()
            self.validate(form,now)
            check(start<=now<end and end-now>=remaining*31,'TIME_SHORT')
            if not ledger.exists(self.used):
                for root in (self.log,self.anchor):
                    check({x.name for x in root.iterdir()}=={'claim','grant'},'PARTIAL_RUN')
        return dict(id=digest(grant),end=end,issued=start)

    def consume(self):
        check(not ledger.exists(self.used),'ALREADY_USED')
        auth = self.authority(True,self.requests)
        check(auth['end']-self.clock.now()>=p.MIN_RUN,'TIME_SHORT')
        ledger.append(self.used,auth)
        ledger.append(self.log/'started',auth)
        return auth

    def rows(self,auth):
        check(ledger.read(self.used)==auth==ledger.read(self.log/'started'),'RUN_CHANGED')
        files = sorted(self.log.glob('e*'))
        mirror = sorted(self.anchor.glob('e*'))
        check(len(files)==len(mirror)<=121,'AUDIT_GAP')
        for root in (self.log,self.anchor):
            allowed = {'claim','grant','started',*(path.name for path in files)}
            if root==self.anchor and ledger.exists(self.stopped):
                allowed.add('revoked')
                check(ledger.read(self.stopped)['release']==self.identity,'REVOKED')
            check({path.name for path in root.iterdir()}==allowed,'AUDIT_GAP')
        previous = digest(auth)
        rows = []
        for i,path in enumerate(files):
            check(path.name==mirror[i].name=='e%03d'%i,'AUDIT_GAP')
            row = ledger.read(path)
            check(row['previous']==previous and ledger.read(mirror[i])==dict(pin=digest(row)),'AUDIT_CHANGED')
            previous = digest(row)
            rows.append(row)
        return rows


def deadline(form,start):
    return min(start+p.TTL,form['obs']['expires'],(p.gate.day(start)+1)*86400-9*3600)
