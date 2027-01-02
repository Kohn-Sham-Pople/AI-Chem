"""Versioned page contract. Only a fresh, current UI claim can consume this batch."""
from dataclasses import asdict
import re
import time

from ai_chem_agent import Stop, adapter, check, compatibility, provider, transport
from ai_chem_agent.profiles import Usage
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_agent.smoke_wire import COUNT, PATH, count_receipt, wire
from ai_chem_input.config import loads
from ai_chem_input.early_integration import contracts
from ai_chem_input.provenance import canonical, sha256
import s3_book as ledger
import s3_engine as base
import s316_matrix as matrix
import s319_book as books
import s319_policy as p
import s319_output as diagnostic
from s318_session import (declaration, elapsed, validate_pair, comparison, layout,
                          tranche, Witness)


def usage(reply,data,request,model,case,turn,tokens,seen):
    if reply.status!=200 or data.get('error') is not None:
        raise Stop(provider.provider_error(reply.status,data.get('error')))
    defaults = declaration(request,data,model,case,turn)
    check(data.get('object')=='response' and data.get('service_tier')=='default'
          and data.get('status') in ('completed','failed','incomplete')
          and data.get('background',False) is False and data.get('modalities',['text'])==['text']
          and data.get('prompt_cache_retention') in (None,'24h','30m'),'BILLING_SCOPE')
    compatibility.generation_terms(data)
    bill = Usage.parse(data.get('usage'))
    check(bill.inputs==tokens and bill.outputs<=p.OUTPUT and not bill.write12,'USAGE_MISMATCH')
    amount = bill.cost(model)
    check(amount<=p.tranches(model,p.INPUT)[turn-1],'OVER_LIMIT')
    base.remember(seen,data.get('id'))
    return dict(usage=asdict(bill),amount=amount,defaults=defaults,
                identity=digest([reply.request_id,data['id']]))


class Channel:
    def __init__(self,writer,panel):
        book = writer.book
        check(base.os.name=='nt' and not book.memory and book.panel is panel
              and panel.issued==writer.auth and panel.release==book.identity,'LANE')
        self.writer = writer
        self.key,panel.secret = panel.secret,None
        self.route = panel.route()
        base.remainder.credential_boundary(self.key,book.prior['target']['key_label'])
        self.last = -1

    def send(self,path,body,cancelled):
        writer = self.writer
        check(type(writer.book) is books.Campaign and not writer.book.memory,'LANE')
        seq = writer.rows[-1]['seq']
        check(seq>self.last,'DUPLICATE')
        permit(writer,seq,path,body)
        self.last = seq
        left = min(30,writer.deadline-time.monotonic())
        check(left>0,'TIMEOUT')
        return transport.IsolatedHTTP()._exchange(body,left,cancelled,
            lambda:base.smoke_secret._pipe(path,left,self.key,route=self.route))


def permit(writer,seq,path,body):
    check(0<=seq<24 and type(writer.book) is books.Campaign,'PERMIT')
    writer.check(24-seq)
    reserve,attempt = writer.rows[-2:]
    gen = seq%2
    check(reserve['kind']=='reserve' and attempt['kind']=='attempt' and
          reserve['seq']==attempt['seq']==seq and
          (reserve['model'],reserve['case'],reserve['turn'],reserve['category'])==writer.book.order[seq] and
          reserve['reserved']==tranche(seq) and
          path==(PATH if gen else COUNT) and
          sha256(body)==reserve['binding']['create' if gen else 'count'] and
          not writer.book.revoked() and time.monotonic()<writer.deadline,'PERMIT')


class Session:
    def __init__(self,writer):
        self.writer = writer
        self.seen = set()
        self.field = 'confirmation'
        self.seq = 0
        self.failed_us = None
        self.peer = None
        self.plans = loads(p.artifact('matrix.json',p.MATRIX))['sessions']

    def post(self,question,pair,turn,receipt=None):
        w = self.writer
        seq = self.seq
        gen = receipt is not None
        self.field = 'generation' if gen else 'count'
        check((self.model,self.case,turn,self.field)==w.book.order[seq],'ORDER')
        path,body = (PATH,pair.create) if gen else (COUNT,pair.count)
        rate = tariff(self.model,w.book.clock.now(),False)
        check(digest(asdict(rate))==p.check_files()['rates'][self.model],'RATE_CHANGED')
        if gen:
            check(receipt['model']==self.model and receipt['evidence']==digest(asdict(rate)) and
                  integer(receipt['verified_input_tokens'],1,p.INPUT[turn-1]) and
                  all(receipt[k]==v for k,v in pair.binding.items()) and
                  w.rows[-1]['receipt']==digest(receipt),'COUNT_BINDING')
        check(question.current()==pair,'COUNT_BINDING')
        w.book.panel.progress(self.model,self.case,turn,self.field)
        w.add('reserve',seq=seq,model=self.model,case=self.case,turn=turn,category=self.field,binding=pair.binding,
              reserved=tranche(seq),size=len(body))
        w.check(24-seq)
        check(question.current()==pair and time.monotonic()<w.deadline,'PREFLIGHT')
        w.add('attempt',seq=seq)
        self.seq+=1
        if w.book.memory:
            permit(w,seq,path,body)
        started = time.monotonic()
        try:
            reply = self.peer.send(path,body,w.book.revoked)
        except (Exception,KeyboardInterrupt):
            self.failed_us = elapsed(started)
            raise
        duration = elapsed(started)
        # Keep a parseable usage observation even on a rejected status/echo.
        # It can increase a hold but never settle one.
        observed = None
        if gen:
            try:
                observed = asdict(Usage.parse(adapter.decode(reply).get('usage')))
            except (Stop,ValueError,AttributeError):
                pass
        w.add('response',seq=seq,status=reply.status,us=duration,body=sha256(reply.raw),observed=observed)
        base.remember(self.seen,reply.request_id)
        if not gen:
            result = count_receipt(pair,reply,self.model,rate,release=True)
            tokens = result['verified_input_tokens']
            w.add('count',seq=seq,tokens=tokens,receipt=digest(result))
            w.check(24-self.seq)
            check(tokens<=p.INPUT[turn-1],'INPUT_LIMIT')
            return result
        self.field = 'billing'
        data = adapter.decode(reply)
        terms = usage(reply,data,loads(body),self.model,self.case,turn,receipt['verified_input_tokens'],self.seen)
        output = data.get('output')
        if (type(output) is not list or not 1<=len(output)<=16 or
                any(type(i) is not dict or i.get('type') not in diagnostic.KINDS[:3] for i in output)):
            # A hidden hosted operation could have unpriced side effects. Retain the reservation.
            diagnostic.inspect(data,self.model,self.case,turn,self.record)
            raise Stop('OUTPUT_SHAPE')
        w.add('cost',seq=seq,**terms)
        w.check(24-self.seq)
        self.field = 'evaluation'
        compatibility.evaluation(data)
        self.field = 'tool' if turn<3 else 'grade'
        try:
            item = diagnostic.inspect(data,self.model,self.case,turn,self.record)
        except diagnostic.Difference as exc:
            if exc.record['comparison']=='WRONG':
                remember_output(data,self.seen)
            raise
        remember_output(data,self.seen)
        return data,item

    def conversation(self,index):
        check(self.seq==index*6,'ORDER')
        self.model,self.case = p.ORDER[index]
        self.plan = self.plans[index]['rows']
        w = self.writer
        w.deadline = time.monotonic()+90
        q = p.Question('S4',self.case,self.model,p.OUTPUT)
        self.record = None
        history = first = record = evidence = None
        try:
            for turn in (1,2,3):
                self.field = 'request'
                pair = q.build()
                body = validate_pair(pair,turn,first,history,self.plan)
                if turn==1:
                    first = body
                    history = list(body['input'])
                receipt = self.post(q,pair,turn)
                data,item = self.post(q,pair,turn,receipt)
                w.check(24-self.seq)
                check(time.monotonic()<w.deadline,'TIMEOUT')
                if turn==3:
                    self.field = 'grade'
                    check(item['type']=='message' and q.accept(data,item) is True and q.conv.done
                          and len(q.audit.events)==2,'ANSWER')
                    answer = loads(item['content'][0]['text'])
                    check(answer['evidence_refs']==[evidence] and
                          answer['answer_kind']==self.plan[-1]['answer'],'CITATION')
                    w.add('grade',evaluation='GRADED_PASS',evidence=digest(evidence))
                    return
                self.field = 'tool'
                tool,args = matrix.expected(self.case,turn,record)
                check(item['type']=='function_call' and item['name']==tool and data['output'][-1]==item
                      and type(item['arguments']) is str and canonical(loads(item['arguments']))==canonical(args),
                      'TOOL_ARGUMENTS')
                call = item['call_id']
                w.add('tool_entry',turn=turn,tool=tool,call=digest(call))
                frozen = wire(data['output'])
                started = time.monotonic()
                check(q.accept(data,item) is False,'TOOL')
                duration = elapsed(started)
                event = q.audit.events[-1]
                result = q.conv.view()[1][-1][3]
                contracts.success(tool,result)
                check(len(q.audit.events)==turn==event['sequence'] and
                      result['tool']==tool==event['tool'] and result['source']=='SYNTHETIC' and
                      result['guards']==contracts.guards() and digest(result)==event['result_digest']
                      and result['snapshot_ref']==event['snapshot_ref'],'TOOL_RECEIPT')
                if turn==1:
                    row, = result['data']['items']
                    self.record = record = row['record_ref']
                    evidence = row['evidence_ref']
                    session,snapshot = event['session_ref'],event['snapshot_ref']
                    matrix.remember(self.seen,record,evidence,session,snapshot)
                else:
                    check(result['data']['record_ref']==record and session==event['session_ref']
                          and snapshot==event['snapshot_ref'] and
                          matrix.scope(self.case,result['data'])==self.plan[1]['observations'],'CURRENT_SCOPE')
                check(event['evidence_refs']==[evidence]==[r['ref'] for r in result['evidence']] and
                      result['evidence'][0]['kind']==self.plan[turn-1]['evidence_kind'],'EVIDENCE')
                history.extend(loads(frozen))
                history.append(dict(type='function_call_output',call_id=call,output=canonical(result).decode()))
                w.add('tool',turn=turn,us=duration,call=digest(call),result=digest(result),evidence=digest(evidence))
        finally:
            q.conv.close()


def remember_output(data,seen):
    for part in data['output']:
        base.remember(seen,part.get('id'))
        if part['type']=='function_call':
            base.remember(seen,part.get('call_id'))


def run(book,memory=None):
    from s319_flow import Flow
    check(type(book) is books.Campaign and type(book.panel) is Flow and
          ((book.memory and type(memory) is Witness) or
           (not book.memory and memory is None)),'LANE')
    w = ledger.Writer(book,book.consume())
    session = Session(w)
    finding = None
    try:
        session.peer = memory if book.memory else Channel(w,book.panel)
        for index in range(4):
            try:
                session.conversation(index)
            except diagnostic.Difference as diff:
                finding = diff.record
                if not (finding['comparison']=='WRONG' and book.latest()[1]['obs']['continue_wrong'] is True):
                    raise
                w.check(24-session.seq)
                check(time.monotonic()<w.deadline and w.rows[-1]['kind']=='cost','SAFETY')
                diagnostic.verify(finding,*p.ORDER[index],1)
                w.add('wrong',diagnostic=finding)
                finding = None
                session.seq = 6*(index+1)
                continue
            w.check(24-session.seq)
            check(time.monotonic()<w.deadline,'TIMEOUT')
            w.add('complete')
    except (Exception,KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc,Stop) and re.fullmatch('[A-Z0-9_]{1,64}',str(exc)) else 'LOCAL_CHECK'
        if isinstance(exc,compatibility.Incompatible):
            code = exc.detail['reason']
        w.add('hold',reason=code,field=session.field,us=session.failed_us,diagnostic=finding)
    finally:
        session.peer = None
    return reconcile(book)


def reconcile(book):
    """Recompute every durable prefix. An attempted generation holds its entire tranche."""
    from ai_chem_agent.account import pin
    check(type(book) is books.Campaign,'LANE')
    auth = book.authority()
    started = ledger.exists(book.used)
    if not started:
        check(not ledger.exists(book.log/'started'),'PARTIAL_RUN')
    rows = book.rows(auth) if started else []
    if started:
        final = ledger.read(book.root/'final')
        check(final['grant']==auth and final['release']==book.identity and pin(final['event']) and
              integer(final['at'],auth['issued'],auth['end']-p.MIN_RUN),'FINAL_CHANGED')
    sessions = loads(p.artifact('matrix.json',p.MATRIX))['sessions']
    table = comparison()
    steps = layout()
    fields = dict(reserve='seq model case turn category binding reserved size',attempt='seq',
                  response='seq status body us observed',count='seq receipt tokens',cost='seq usage amount defaults identity',
                  tool_entry='turn tool call',tool='turn call result evidence us',grade='evaluation evidence',
                  complete='',hold='reason field us diagnostic',wrong='diagnostic')
    keys,seen = set(),set()
    last = auth['issued']
    stop = None
    for idx,row in enumerate(rows):
        kind = row['kind']
        check(idx<len(steps) and kind in fields and
              set(row)=={'at','kind','previous',*fields[kind].split()} and
              integer(row['at'],last,2**40),'REPLAY_FIELDS')
        last = row['at']
        expected,seq = steps[idx]
        index = seq//6
        item = table[index]
        model,case = p.ORDER[index]
        plan = sessions[index]['rows']
        turn = seq%6//2+1
        limit = tranche(seq)
        if kind in ('hold','wrong') and row['diagnostic'] is not None:
            check((expected in ('tool_entry','grade') and rows[idx-1]['kind']=='cost') or
                  (expected=='cost' and kind=='hold' and row['diagnostic']['comparison']=='BLOCK'),
                  'DIAGNOSTIC')
            diagnostic.verify(row['diagnostic'],model,case,turn)
            item['diagnostic'] = row['diagnostic']
        if kind=='wrong':
            check(expected=='tool_entry' and turn==1 and row['diagnostic']['comparison']=='WRONG'
                  and book.latest()[1]['obs']['continue_wrong'] is True and item['http']==2
                  and not item['pending'] and last<auth['end'],'UNSAFE_CONTINUE')
            item.update(execution='STOPPED',evaluation='GRADED_FAIL',unsent='WRONG_FIRST_PAGE')
            steps[idx:] = [('wrong',seq)]+[s for s in steps[idx:] if s[1]//6>index]
            continue
        if kind=='hold':
            if row['diagnostic'] and row['diagnostic']['comparison']=='BLOCK':
                check(row['diagnostic']['code']==row['reason'],'DIAGNOSTIC')
            check(idx==len(rows)-1 and re.fullmatch('[A-Z0-9_]{1,64}',row['reason']) and
                  row['field'] in ('confirmation','request','generation','count','billing',
                                   'evaluation','tool','grade'),'HOLD_CHANGED')
            stop = dict(reason=row['reason'],field=row['field'],session=index+1,turn=turn)
            if row['us'] is not None:
                check(expected=='response' and integer(row['us'],0,2**52),'DURATION')
                item['generation_us' if limit else 'count_us'].append(row['us'])
            if row['field']=='grade' and row['reason'] in ('INTENT','CLAIMS','CITATION','EVIDENCE'):
                item['evaluation'] = 'GRADED_FAIL'
            break
        check(kind==expected and ('seq' not in row or integer(row['seq'],seq,seq)) and
              ('turn' not in row or integer(row['turn'],turn,turn)),'REPLAY_ORDER')
        if 'us' in row:
            check(integer(row['us'],0,2**52),'DURATION')
        if kind=='reserve':
            pair = row['binding']
            check((row['model'],row['case'],row['turn'],row['category'])==book.order[seq]
                  and integer(row['reserved'],limit,limit) and integer(row['size'],1,2**22)
                  and type(pair) is dict and set(pair)==set(plan[0]['first']) and all(map(pin,pair.values())),'RESERVE')
            if turn==1:
                check(pair==plan[0]['first'] and row['size']==plan[0][
                      'create_bytes' if limit else 'count_bytes'],'FIRST_REQUEST')
            if limit:
                check(pair==rows[idx-4]['binding'] and rows[idx-1]['tokens']<=p.INPUT[turn-1],'COUNT_BINDING')
            else:
                matrix.remember(keys,pair['create'],pair['count'])
        elif kind=='attempt':
            check(last<=auth['end']-31,'LATE_SEND')
            item['http']+=1
            item['execution']='PARTIAL'
            item['pending']+=limit
        elif kind=='response':
            if row['observed'] is not None:
                check(limit,'UNEXPECTED_USAGE')
                excess = max(0,Usage(**row['observed']).cost(model)-limit)
                item['overrun']+=excess
                item['pending']+=excess
            check(pin(row['body']) and integer(row['status'],100,599),'RESPONSE')
            item['generation_us' if limit else 'count_us'].append(row['us'])
        elif kind in ('count','cost'):
            check(rows[idx-1]['status']==200,'HTTP')
            if kind=='count':
                check(integer(row['tokens'],1,8192) and pin(row['receipt']),'COUNT')
                matrix.remember(seen,row['receipt'])
                item['counts'].append(row['tokens'])
            else:
                u = Usage(**row['usage'])
                check(type(row['defaults']) is list and asdict(u)==row['usage']==rows[idx-1]['observed'] and u.inputs==rows[idx-4]['tokens']
                      and u.outputs<=p.OUTPUT and not u.write12 and
                      integer(row['amount'],0,limit) and u.cost(model)==row['amount']
                      and pin(row['identity']) and row['defaults']==[k for k in (
                          'allowed_callers','defer_loading','output_schema')
                          if turn<3 and k in row['defaults']],'COST')
                matrix.remember(seen,row['identity'])
                item['usage'].append(row['usage'])
                item['pending']-=limit
                item['settled']+=row['amount']
        elif kind=='tool_entry':
            check(row['tool']==plan[turn-1]['tool'] and pin(row['call']),'TOOL')
            matrix.remember(seen,row['call'])
            item['selected'].append(row['tool'])
            item['arguments_verified']+=1
        elif kind=='tool':
            check(row['call']==rows[idx-1]['call'] and pin(row['result']) and pin(row['evidence']),'TOOL')
            matrix.remember(seen,row['result'])
            if turn==1:
                evidence = row['evidence']
                matrix.remember(seen,evidence)
            check(evidence==row['evidence'],'EVIDENCE')
            item['local_us'].append(row['us'])
            item['evidence_verified']+=1
        elif kind=='grade':
            check(row['evaluation']=='GRADED_PASS' and row['evidence']==evidence,'GRADE')
            item.update(citation='VERIFIED',evaluation='GRADED_PASS')
        else:
            check(last<auth['end'] and item['http']==6 and item['evidence_verified']==2 and
                  len(item['usage'])==3 and not item['pending'],'INCOMPLETE')
            item['execution']='COMPLETE'
    if started:
        check(rows==book.rows(auth),'AUDIT_CHANGED')
    revoked = book.revoked()
    ok = len(rows)==len(steps) and not stop and not revoked
    wrong = any(r['evaluation']=='GRADED_FAIL' for r in table)
    for item in table:
        if item['http']<6:
            item.setdefault('unsent','REVOKED' if revoked else stop['reason'] if stop else 'INTERRUPTED')
    paid,pending = (sum(r[k] for r in table) for k in ('settled','pending'))
    check(all(0<=r['settled']+r['pending']<=r['reserved']+r['overrun'] for r in table) and
          sum(r['reserved'] for r in table)==p.TOTAL,'COST')
    return dict(release=book.identity,grant=auth['id'],lane=book.binding['lane'],tip=digest(rows),
                stage='S4',version='B3.19',predecessor=book.prior['incident'],
                disposition=('GRADED_FAIL' if wrong else 'COMPLETE') if ok else 'HOLD',sessions=table,
                consumed=started,revoked=revoked,stop=stop,full_four_model='NOT_RUN',s5='HOLD',
                http=sum(r['http'] for r in table),tools=sum(r['evidence_verified'] for r in table),
                reserved=p.TOTAL,settled=paid,unresolved=pending,
                combined_paid=p.PAID+paid,combined_pending=p.PENDING+pending,exposure=p.PRIOR+paid+pending,
                released_prior=0,external_bill='NOT_VERIFIED',provider_bound='UNVERIFIED',
                ranking='HOLD',live_dispatch='HOLD')
