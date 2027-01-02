"""One new, separately adopted U2 sample. No continuation or release of past holds."""
from dataclasses import asdict

from ai_chem_agent import Stop, check, smoke_secret
from ai_chem_agent.smoke_policy import digest, integer
import s3_book as ledger
import s3_cli
import s3_engine as base
import s312_engine as old
import s313_sol as sol
import s314_policy as p

NOTICE = dict(s3_cli.PROMPTS,**p.AMEND)
NOTICE.update(p.DECISIONS)
NOTICE.update(final='계정·요금·한도·사용 변경 없음. 지금 Sol 신규 한 표본만 유료 전송, 최대 HTTP 4회',
              practice='키 없는 연습 완료. 채택·선점·승인 아님')


def confirm(name,token):
    phrase = name.upper()+' '+token[:10]
    return smoke_secret.hidden(NOTICE[name]+'\n개별 동의 시 정확히 입력  '+phrase)==phrase


class Sample(old.Independent):
    policy = p

    def check_install(self):
        ledger.Book.check_install(self)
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

    def _decision(self,form,now,record):
        self.validate(form,now)
        check(form['kind']=='practice','PRACTICE_REQUIRED')
        result = dict(release=self.identity,form=digest(form),policy=p.PIN,
                      event=self.binding['event'],scope=[p.SOL,'U2',1,p.CAP],choices=[])
        if record is not None:
            check(type(record.get('choices')) is list and
                  len(record['choices'])==len(p.AMEND),'AMENDMENT_INCOMPLETE')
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

    def adopt(self):
        self.vacant()
        _,form = self.latest()
        path = self.decision_path(form)
        check(not ledger.exists(path),'ALREADY_ADOPTED')
        record = self._decision(form,self.clock.now(),None)
        self.vacant()
        check(form==self.latest()[1],'REVIEW_CHANGED')
        self.validate(form,self.clock.now())
        ledger.append(path,record)
        self.permission(form,self.clock.now())

    def permission(self,form,now):
        path = self.decision_path(form)
        check(ledger.exists(path),'ADOPTION_REQUIRED')
        record = ledger.read(path)
        expected = self._decision(form,now,record)
        check(digest(record)==digest(expected),'AMENDMENT_INVALID')
        # Only a matching adoption may substitute the model ceiling. The
        # inherited atomic Issue uses the unchanged sequence of decision IDs.
        costs = form['costs']
        caps = dict(p.limits(),model=p.CAP)
        check(not p.deficits(costs['values'],caps) and costs['values']['model']==p.CAP,
              'ADOPTED_LIMIT')
        return digest(record)


class Session(old.Session):
    """Keep the legacy Console-only send gate. Never instantiate the B3.13 tape here."""
    def generation(self,reply,data,request,model,receipt,seq):
        check(model==p.SOL,'MODEL')
        echo,usage,amount,item = sol.diagnose(reply,data,request,seq,
                                               receipt['verified_input_tokens'],self.ids)
        if echo['billing_faults']:
            self.detail = echo['first_failure']
            self.writer.add('reference',seq=seq,usage=asdict(usage) if usage else None,
                            reference_nusd=amount,echo=echo,reason=self.detail['code'])
            raise Stop(self.detail['code'])
        self.writer.add('cost',seq=seq,usage=asdict(usage),amount=amount,echo=echo,
                        identity=digest([reply.request_id,data['id']]))
        if echo['evaluation_faults']:
            self.detail = echo['first_failure']
            raise Stop(self.detail['code'])
        self.writer.add('structure',seq=seq,accepted=True)
        return data,item

    def post(self,*args,**kwargs):
        try:
            return super().post(*args,**kwargs)
        except Stop as exc:
            if self.detail['stage']=='response' and str(exc) in ('BAD_JSON','PROTOCOL','EMPTY','SIZE'):
                self.detail = dict(stage='response',field='body',observed='INVALID')
            self.detail = dict(self.detail,code=str(exc))
            raise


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
    paid = 6682000+result['settled_nusd']
    check(result['combined_nusd']==pending+paid,'DOUBLE_COUNT')
    return dict(result,version='B3.14',ranking='HOLD',s4='HOLD',previous_unresolved_nusd=p.PENDING,
                combined_unresolved=pending,previous_settled_nusd=6682000,combined_settled=paid,
                released_prior=0)


def run(book,memory=None):
    check(type(book) is Sample and ((book.memory and type(memory) is sol.Witness)
                                  or (not book.memory and memory is None)),'LANE')
    return base._drive(book,book.decide,memory,Session,(p.SOL,),reconcile)
