"""Astra-only installation, adoption, admission and single-flight execution."""
from datetime import datetime, timezone, timedelta
import re
from uuid import uuid4

from ai_chem_agent import Stop, check, persistence, security, smoke_secret
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_agent.smoke_store import day
import s3_book as ledger
import s3_engine as base
import s3_cli
import s314_engine
import s315_policy as p
import s315_response as response

NOTICE = dict(s3_cli.PROMPTS,**p.AMEND)
NOTICE.update(p.DECISIONS)
NOTICE.update(final='현재 계정·요금·사용·여력 변경 없음. 지금 신규 Astra U2 한 건만 유료 전송, HTTP 최대 4회',
              practice='비밀키 없는 연습만 완료. 아직 채택·선점·승인 전')


def expiry(end):
    return datetime.fromtimestamp(end,timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M:%S KST')


def deadline(form,start):
    return min(start+900,form['obs']['expires'],(day(start)+1)*86400-9*3600)


class Questions:
    def __init__(self,stage,fields,end=None):
        self.stage,self.fields,self.end = stage,list(fields),end
        self.i = 0

    def label(self,name):
        check(self.i<len(self.fields) and self.fields[self.i]==name,'PROMPT_ORDER')
        self.i+=1
        label = '%s %d/%d %s (남은 질문 %d개)'%(self.stage,self.i,len(self.fields),name,len(self.fields)-self.i)
        if self.end is not None:
            label+=' · 만료 '+expiry(self.end)+' · 시작 최소 여유 124초'
        print(label,flush=True)
        return 'Q%d_%s'%(self.i,name.upper())

    def ask(self,name,prompt,validate):
        field = self.label(name)
        try:
            return validate(smoke_secret.hidden(prompt))
        except (Stop,ValueError,KeyError,KeyboardInterrupt) as exc:
            print(field+' 입력 중단',flush=True)
            if isinstance(exc,Stop):
                raise
            raise Stop('INPUT_STOP') from None

    def confirm(self,name,token):
        phrase = name.upper()+' '+token[:10]
        def validate(value):
            check(value==phrase,'DECLINED')
            return True
        return self.ask(name,NOTICE[name]+'\n개별 동의 시 정확히 입력  '+phrase,validate)


def targets(prior,panel):
    route = []
    for name in base.personal.TARGET:
        def match(value):
            check(base.personal.parse(name,value)==prior['target'][name],'TARGET_CHANGED')
            return value
        route.append(panel.ask(name,base.personal.QUESTIONS[name]+' · 공개 대상, 비밀키 금지',match))
    def tracking(value):
        check(base.evidence.tracking(value)==prior['tracking'],'KEY_LINK')
    panel.ask('tracking','Tracking ID 열의 공개 ID만 입력. 비밀키 금지',tracking)
    return route[:2]


class Sample(s314_engine.Sample):
    policy = p
    order = tuple(item for item in base.ORDER if item[0]==p.MODEL)
    requests = len(order)

    def check_install(self):
        ledger.Book.check_install(self)
        b = self.binding
        check(b['text']==p.TEXT and b['event']==digest(self.prior) and
              self.prior['weekly']=='ARITHMETIC_ONLY' and
              self.prior['success']['spent'] is True,'EVENT_CHANGED')
        check(b['lane']==('memory' if self.memory else 'operator') and
              self.prior['evidence']==('ISOLATED_HTTP' if self.memory else 'PROVIDER_USAGE'),'LANE')

    def decide(self,name,token):
        if self.memory:
            return name in NOTICE and len(token)==64
        return self.panel.confirm(name,token)

    def _decision(self,form,now,record):
        self.validate(form,now)
        check(form['kind']=='practice','PRACTICE_REQUIRED')
        result = dict(release=self.identity,form=digest(form),policy=p.PIN,
                      scope=[p.MODEL,'U2',1,p.CHANGES],event=self.binding['event'],choices=[])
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
        check(all(values[k]==v for k,v in p.CHANGES.items()) and
              not p.parent.deficits(values,dict(p.limits(),**p.CHANGES)),'ADOPTED_LIMITS')
        return digest(record)

    def authority(self,current=False,remaining=0):
        auth = super().authority(current,remaining)
        claim,grant = (ledger.read(self.anchor/name) for name in ('claim','grant'))
        check(set(claim)=={'id','release','form','start','end','anchor','amendment'} and
              re.fullmatch('[0-9a-f]{32}',claim['id']) and set(grant)=={'claim','choices'}
              and auth['id']==digest(grant) and grant['claim']==digest(claim),'GRANT_CHANGED')
        if current and not ledger.exists(self.used):
            for directory in (self.log,self.anchor):
                check({f.name for f in directory.iterdir()}=={'claim','grant'},'PARTIAL_RUN')
        return auth

    def issue(self):
        self.vacant()
        _,form = self.latest()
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


def reconcile(book):
    check(type(book) is Sample,'LANE')
    result = base._replay(book)
    rows = book.rows(book.authority())
    check(result['tip']==digest(rows),'AUDIT_CHANGED')
    matrix = p.check_files()['request']['first']
    for i,row in enumerate(rows):
        if row['kind']=='reserve' and row['turn']==1:
            check(row['binding']==matrix,'AUDIT_MATRIX')
        if row['kind'] not in ('cost','reference'):
            continue
        echo = row['echo']
        check(echo['rule']==p.RULE and echo['seq']==row['seq'],'AUDIT_ECHO')
        if row['kind']=='reference':
            check(echo['billing_faults'][0]==row['reason']==echo['first_failure']['code'],
                  'AUDIT_REFERENCE')
        else:
            check(not echo['billing_faults'] and not echo['issues'] and echo['choice_match']
                  and echo['hosted']=='ZERO','AUDIT_BILLING')
            if echo['evaluation_faults']:
                check(i+1==len(rows) or rows[i+1]['kind']=='hold','AUDIT_ASSESSMENT')
    pending = p.PENDING+result['unresolved_nusd']
    paid = p.PAID+result['settled_nusd']
    check(result['combined_nusd']==pending+paid,'DOUBLE_COUNT')
    return dict(result,version='B3.15',ranking='HOLD',s4='HOLD',previous_unresolved_nusd=p.PENDING,
                combined_unresolved=pending,previous_settled_nusd=p.PAID,combined_settled=paid,
                released_prior=0,evaluation=result['models'][p.MODEL]['grade'])


def run(book,memory=None):
    check(type(book) is Sample and ((book.memory and type(memory) is response.Witness)
                                  or (not book.memory and memory is None)),'LANE')
    writer = ledger.Writer(book,book.consume())
    session = response.Session(writer,None)
    try:
        if not book.memory:
            panel = Questions('Run',(*base.personal.TARGET,'tracking','final','credential'),writer.auth['end'])
            route = targets(book.prior,panel)
            writer.check(book.requests)
            panel.confirm('final',writer.auth['id'])
            field = panel.label('credential')
            try:
                session.peer = base.Console(writer,route)
            except (Stop,KeyboardInterrupt):
                print(field+' 중단',flush=True)
                raise
        else:
            session.peer = memory
        session.conversation(p.MODEL)
        writer.check(0)
        writer.add('complete')
    except (Exception,KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc,Stop) and re.fullmatch('[A-Z0-9_]{1,64}',str(exc)) else 'LOCAL_CHECK'
        writer.add('hold',reason=code,detail=getattr(exc,'detail',session.detail))
    finally:
        session.peer = None
    return reconcile(book)
