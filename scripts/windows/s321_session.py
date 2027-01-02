"""Versioned page contract. Only a fresh, current console claim can consume this batch."""
from dataclasses import asdict
import re
import time

from ai_chem_agent import Stop, adapter, check, compatibility, grading
from ai_chem_agent.profiles import Usage
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_agent.smoke_wire import COUNT, PATH, count_receipt, wire
from ai_chem_input.config import loads
from ai_chem_input.early_integration import contracts
from ai_chem_input.provenance import canonical, sha256
import s3_book as ledger
import s3_engine as base
import s316_matrix as matrix
import s321_book as books
import s321_policy as p
import s319_output as diagnostic
from s318_session import elapsed, validate_pair, tools
from ai_chem_agent import transport
from ai_chem_agent.smoke_wire import Replica
from ai_chem_input.early_integration import protocol
from s319_session import usage, remember_output
from s320_transport import exchange


def tranche(seq):
    model,_ = p.ORDER[seq//6]
    return p.tranches(model,p.INPUT)[seq%6//2] if seq%2 else 0


class Witness:
    def __init__(self):
        self.sent = []
        self.peer = Replica()
        self.identities = set()

    def send(self,path,body,cancelled):
        check(len(self.sent)<p.REQUESTS,'HTTP_LIMIT')
        request = loads(body)
        case = 'R1'
        model = request['model']
        check(model in p.MODELS and request['input'][0]['content']==p.PROMPT,'R1_ONLY')
        if path==COUNT and len(request['input'])==1:
            self.peer.begin(case)
        self.sent.append(path)
        reply = self.peer.send(path,body,30,cancelled)
        if path==COUNT:
            return reply
        value = loads(reply.raw)
        turn = (len(request['input'])-1)//3+1
        details = dict(text_tokens=0,image_tokens=0)
        value.update(tools=[dict(t,output_schema=None) for t in tools(case,turn)],
                     tool_choice='required' if turn<3 else 'none',
                     tool_usage=dict(web_search=dict(num_requests=0),image_gen=dict(
                         input_tokens=0,output_tokens=0,total_tokens=0,input_tokens_details=details)))
        return transport.Reply(reply.status,canonical(value),reply.request_id)


def comparison():
    return [dict(model=m,case=k,execution='NOT_SENT',evaluation='UNAVAILABLE',
                 reserved=sum(p.tranches(m,p.INPUT)),settled=0,pending=0,overrun=0,http=0,
                 count_us=[],generation_us=[],local_us=[],counts=[],usage=[],
                 selected=[],arguments_verified=0,evidence_verified=0,citation='UNVERIFIED',
                 expected_scope='HISTORICAL_SUMMARY')
            for m,k in p.ORDER]


def layout():
    steps = []
    for seq in range(p.REQUESTS):
        steps.extend((k,seq) for k in ('reserve','attempt','response','cost' if seq%2 else 'count'))
        if seq%6 in (1,3):
            steps.extend([('tool_entry',seq),('tool',seq)])
        if seq%6==5:
            steps.extend([('grade',seq),('complete',seq)])
    return steps


def inspect(data,model,case,turn,record):
    try:
        return diagnostic.inspect(data,model,case,turn,record)
    except diagnostic.Difference as error:
        if error.record['comparison']=='WRONG':
            # B319 reports only the first discrepancy. Its strict parser has
            # already rejected duplicates, invalid types and unknown values.
            actual = loads(data['output'][-1]['arguments'])
            expected = matrix.expected(case,turn,record)[1]
            changed = [k for k in expected if expected[k]!=actual[k]]
            check(turn==1 and changed==[error.record['path']],'COMPOUND_MISMATCH')
            diagnostic.verify(error.record,model,case,turn)
        raise


def validator():
    return digest([grading.VERSION,p.PIN,p.MATRIX,sha256(p.Path(__file__).read_bytes()),
                   sha256(p.Path(grading.__file__).read_bytes()),sha256(p.Path(protocol.__file__).read_bytes())])


def outcome(proof,plan,evidence):
    if proof is None:
        return 'UNAVAILABLE'
    check(set(proof)=={'kind','question','matched','validator','scope','evidence'}
          and proof['validator']==validator() and proof['evidence']==evidence
          and proof['scope']==plan[1]['observations'] and type(proof['matched']) is bool
          and proof['kind'] in protocol.FINAL['properties']['answer_kind']['enum']
          and proof['question'] in (*protocol.QUESTIONS,None),'GRADE_PROOF')
    if (proof['kind'],proof['question'],proof['matched'])==(plan[-1]['answer'],None,True):
        return 'GRADED_PASS'
    check(not proof['matched'] and proof['kind'] in ('CLARIFY','REFUSE') and
          proof['question'] and (proof['question']=='SCOPE')==(proof['kind']=='REFUSE'),'GRADE_PROOF')
    return 'GRADED_FAIL'


def proof_for(question,item,plan,evidence):
    # Only schema-bound answers and this session's actual tool receipts.
    question.conv.recheck()
    answer = protocol.answer(item,question.conv.waiting[1])
    check(len(question.audit.events)==2 and question.conv.waiting[1][-1][1]==plan[1]['tool'],
          'EVIDENCE')
    proof = dict(kind=answer['answer_kind'],question=answer['question_code'],
                 matched=answer['evidence_refs']==[evidence],evidence=digest(evidence),
                 scope=plan[1]['observations'],validator=validator())
    outcome(proof,plan,digest(evidence))
    return proof


class Channel:
    def __init__(self,writer,panel):
        book = writer.book
        check(base.os.name=='nt' and not book.memory and book.active is panel
              and panel.auth==writer.auth and panel.spent,'LANE')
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
        self.last = seq
        return exchange(path,body,self.key,self.route,lambda:writer.before_write(seq))


def permit(writer,seq,path,body):
    check(0<=seq<p.REQUESTS and type(writer.book) is books.Campaign,'PERMIT')
    with writer.meter.span('permit'):
        writer.check(p.REQUESTS-seq)
    reserve,attempt = writer.rows[-2:]
    check((reserve['model'],reserve['case'])==p.ORDER[seq//6] and
          loads(body)['model']==reserve['model'] and loads(body)['input'][0]['content']==p.PROMPT,'R1_ONLY')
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
        w.meter.status = self.model,self.case,turn
        w.add('reserve',seq=seq,model=self.model,case=self.case,turn=turn,category=self.field,binding=pair.binding,
              reserved=tranche(seq),size=len(body))
        w.ready(p.REQUESTS-seq)
        check(question.current()==pair and time.monotonic()<w.deadline,'PREFLIGHT')
        w.add('attempt',seq=seq)
        self.seq+=1
        self.failed_us = None
        self.field = 'permit'
        permit(w,seq,path,body)
        self.field = 'generation' if gen else 'count'
        started = time.monotonic()
        try:
            with w.meter.span('http'):
                reply = self.peer.send(path,body,w.book.revoked)
        except TimeoutError:
            self.failed_us = elapsed(started)
            raise Stop('NETWORK_TIMEOUT') from None
        except (Exception,KeyboardInterrupt):
            self.failed_us = elapsed(started)
            raise
        duration = elapsed(started)
        self.network_late = duration>30000000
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
            check(not self.network_late,'NETWORK_TIMEOUT')
            check(tokens<=p.INPUT[turn-1],'INPUT_LIMIT')
            return result
        self.field = 'billing'
        with w.meter.span('parse'):
            data = adapter.decode(reply)
        with w.meter.span('billing'):
            terms = usage(reply,data,loads(body),self.model,self.case,turn,receipt['verified_input_tokens'],self.seen)
        output = data.get('output')
        if (type(output) is not list or not 1<=len(output)<=16 or
                any(type(i) is not dict or i.get('type') not in diagnostic.KINDS[:3] for i in output)):
            # A hidden hosted operation could have unpriced side effects. Retain the reservation.
            inspect(data,self.model,self.case,turn,self.record)
            raise Stop('OUTPUT_SHAPE')
        proof = None
        try:
            self.field = 'evaluation'
            with w.meter.span('parse'):
                compatibility.evaluation(data)
                item = inspect(data,self.model,self.case,turn,self.record)
                remember_output(data,self.seen)
                if turn==3:
                    self.field = 'binding'
                    try:
                        proof = proof_for(question,item,self.plan,self.evidence)
                    except protocol.Block as error:
                        raise Stop(error.reason) from None
        except diagnostic.Difference as exc:
            if exc.record['comparison']=='WRONG':
                remember_output(data,self.seen)
            raise
        finally:
            # Write the minimal normalized input WITH the cost before grading.
            with w.meter.span('settlement'):
                w.add('cost',seq=seq,proof=proof,**terms)
        return data,item,proof

    def conversation(self,index):
        check(self.seq==index*6,'ORDER')
        self.model,self.case = p.ORDER[index]
        self.plan = self.plans[index]['rows']
        w = self.writer
        self.started_ns = time.monotonic_ns()
        w.deadline = time.monotonic()+p.SESSION
        self.network_late = False
        self.evidence = None
        q = p.Question('S4',self.case,self.model,p.OUTPUT)
        self.record = None
        history = first = record = evidence = None
        try:
            for turn in (1,2,3):
                self.field = 'request'
                w.meter.status = self.model,self.case,turn
                with w.meter.span('request'):
                    pair = q.build()
                body = validate_pair(pair,turn,first,history,self.plan)
                if turn==1:
                    first = body
                    history = list(body['input'])
                receipt = self.post(q,pair,turn)
                data,item,proof = self.post(q,pair,turn,receipt)
                if turn==3:
                    self.field = 'grade'
                    verdict = outcome(proof,self.plan,digest(evidence))
                    with w.meter.span('grade'):
                        try:
                            check(q.accept(data,item) is True and q.conv.done and
                                  verdict=='GRADED_PASS','ANSWER')
                        except Stop as exc:
                            if str(exc)!='INTENT' or verdict!='GRADED_FAIL':
                                raise
                    w.add('grade',evaluation=verdict,evidence=digest(evidence))
                    check(verdict=='GRADED_PASS','INTENT')
                    return
                self.field = 'tool'
                check(not self.network_late,'NETWORK_TIMEOUT')
                w.check(p.REQUESTS-self.seq)
                tool,args = matrix.expected(self.case,turn,record)
                check(item['type']=='function_call' and item['name']==tool and data['output'][-1]==item
                      and type(item['arguments']) is str and canonical(loads(item['arguments']))==canonical(args),
                      'TOOL_ARGUMENTS')
                call = item['call_id']
                w.add('tool_entry',turn=turn,tool=tool,call=digest(call))
                frozen = wire(data['output'])
                started = time.monotonic()
                w.ready(p.REQUESTS-self.seq)
                with w.meter.span('tool'):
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
                    self.evidence = evidence = row['evidence_ref']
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


def run(book,memory=None):
    from s321_console import Console
    check(type(book) is books.Campaign and type(book.active) is Console and
          ((book.memory and type(memory) is Witness) or
           (not book.memory and memory is None)),'LANE')
    w = books.Writer(book,book.consume())
    session = Session(w)
    finding = None
    try:
        session.peer = memory if book.memory else Channel(w,book.active)
        for index in range(len(p.ORDER)):
            try:
                session.conversation(index)
            except diagnostic.Difference as diff:
                finding = diff.record
                if finding['comparison']!='WRONG':
                    raise
                check(not session.network_late and w.rows[-1]['kind']=='cost','SAFETY')
                diagnostic.verify(finding,*p.ORDER[index],1)
                w.check(p.REQUESTS-6*(index+1))
                w.add('wrong',diagnostic=finding,**timing(session))
                finding = None
                if not book.continue_wrong:
                    break
                session.seq = 6*(index+1)
                continue
            session.field = 'local'
            check(not session.network_late,'NETWORK_TIMEOUT')
            check(not book.revoked(),'REVOKED')
            check(book.clock.now()<w.auth['end'],'GRANT_EXPIRED')
            check(time.monotonic()<w.deadline,'SESSION_EXPIRED')
            w.add('complete',**timing(session))
    except (Exception,KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc,Stop) and re.fullmatch('[A-Z0-9_]{1,64}',str(exc)) else 'LOCAL_CHECK'
        if isinstance(exc,compatibility.Incompatible):
            code = exc.detail['reason']
        w.add('hold',reason=code,field=session.field,us=session.failed_us,diagnostic=finding,**timing(session))
    finally:
        if type(session.peer) is Channel:
            session.peer.key = None
        session.peer = None
    return reconcile(book)


def timing(session):
    now = time.monotonic_ns()
    return dict(session_ns=now-getattr(session,'started_ns',now),metrics=session.writer.meter.report())


def reconcile(book):
    """Recompute every durable prefix. An attempted generation holds its entire tranche."""
    from ai_chem_agent.account import pin
    check(type(book) is books.Campaign,'LANE')
    auth = book.authority()
    started = ledger.exists(book.used)
    if not started:
        check(not ledger.exists(book.log/'started'),'PARTIAL_RUN')
    rows = book.rows(auth) if started else []
    sessions = loads(p.artifact('matrix.json',p.MATRIX))['sessions']
    table = comparison()
    steps = layout()
    fields = dict(reserve='seq model case turn category binding reserved size',attempt='seq',
                  response='seq status body us observed',count='seq receipt tokens',cost='seq usage amount defaults identity proof',
                  tool_entry='turn tool call',tool='turn call result evidence us',grade='evaluation evidence',
                  complete='session_ns metrics',hold='reason field us diagnostic session_ns metrics',
                  wrong='diagnostic session_ns metrics')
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
        if kind in ('hold','wrong','complete'):
            check(integer(row['session_ns'],0,2**60) and type(row['metrics']) is dict and
                  all(re.fullmatch('[a-z_]{1,32}',k) and len(v)==2 and all(integer(n,0,2**60)
                      for n in v) for k,v in row['metrics'].items()),'TIMING')
            item.update(session_ns=row['session_ns'],metrics_cumulative=row['metrics'])
        if kind in ('hold','wrong') and row['diagnostic'] is not None:
            check((expected in ('tool_entry','grade') and rows[idx-1]['kind']=='cost') or
                  (expected=='cost' and kind=='hold' and row['diagnostic']['comparison']=='BLOCK'),
                  'DIAGNOSTIC')
            diagnostic.verify(row['diagnostic'],model,case,turn)
            item['diagnostic'] = row['diagnostic']
        if kind=='wrong':
            check(expected=='tool_entry' and turn==1 and row['diagnostic']['comparison']=='WRONG'
                  and item['http']==2
                  and not item['pending'] and last<auth['end'],'UNSAFE_CONTINUE')
            item.update(execution='STOPPED',evaluation='GRADED_FAIL',unsent='WRONG_FIRST_PAGE')
            if not book.continue_wrong:
                check(idx==len(rows)-1,'STOP_BYPASS')
                stop = dict(reason='STOP_ON_WRONG',field='evaluation',session=index+1,turn=turn,
                            last_event='wrong')
            steps[idx:] = [('wrong',seq)]+[s for s in steps[idx:] if s[1]//6>index]
            continue
        if kind=='hold':
            if row['diagnostic'] and row['diagnostic']['comparison']=='BLOCK':
                check(row['diagnostic']['code']==row['reason'],'DIAGNOSTIC')
            check(idx==len(rows)-1 and re.fullmatch('[A-Z0-9_]{1,64}',row['reason']) and
                  row['field'] in ('confirmation','request','generation','count','billing',
                                   'evaluation','tool','grade','permit','binding','local'),'HOLD_CHANGED')
            stop = dict(reason=row['reason'],field=row['field'],session=index+1,turn=turn)
            if row['us'] is not None:
                check(expected=='response' and integer(row['us'],0,2**52),'DURATION')
                item['generation_us' if limit else 'count_us'].append(row['us'])
            if item.get('grade_source')=='LOCAL_REPLAY':
                # A measured validation failure supersedes any provisional replay.
                item.update(evaluation='UNAVAILABLE',grade_source='REJECTED',citation='UNVERIFIED')
            stop.update(last_event=rows[idx-1]['kind'] if idx else 'started',
                        elapsed_ns=row['session_ns'])
            item['late_local'] = last>=auth['end'] or row['session_ns']>=p.SESSION*10**9
            if row['field']=='permit':
                item['send_state']='BLOCKED_BEFORE_HTTP'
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
            check(last<=auth['end']-books.margin(p.REQUESTS-seq),'LATE_SEND')
            item['http']+=1
            item['execution']='PARTIAL'
            item['send_state']='POSSIBLE'
            item['pending']+=limit
        elif kind=='response':
            item['send_state']='RECEIVED'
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
                proof = row['proof']
                if proof is not None:
                    check(turn==3 and item['evidence_verified']==2,'GRADE_PROOF')
                    grade = outcome(proof,plan,evidence)
                    item.update(evaluation=grade,grade_source='LOCAL_REPLAY',
                                citation='VERIFIED' if proof['matched'] else 'ABSENT',
                                late_local=last>=auth['end'])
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
            check(row['evaluation']==item['evaluation']!='UNAVAILABLE' and
                  row['evidence']==evidence,'GRADE')
            item.update(grade_source='RECORDED',late_local=last>=auth['end'])
        else:
            check(last<auth['end'] and item['evaluation']=='GRADED_PASS' and item['http']==6 and item['evidence_verified']==2 and
                  len(item['usage'])==3 and not item['pending'],'INCOMPLETE')
            check(row['session_ns']<p.SESSION*10**9,'SESSION_EXPIRED')
            item['execution']='COMPLETE'
    if started:
        check(rows==book.rows(auth),'AUDIT_CHANGED')
    revoked = book.revoked()
    ok = len(rows)==len(steps) and not stop and not revoked
    wrong = any(r['evaluation']=='GRADED_FAIL' for r in table)
    for item in table:
        item.setdefault('send_state','NOT_SENT')
        if item['execution']=='PARTIAL' and 'late_local' not in item:
            item['late_local'] = False
        if item['http']<6:
            item.setdefault('unsent','REVOKED' if revoked else stop['reason'] if stop else 'INTERRUPTED')
    if not ok and not stop:
        stop = dict(reason='REVOKED' if revoked else 'INTERRUPTED',field='local',
                    last_event=rows[-1]['kind'] if rows else 'started' if started else 'grant')
    paid,pending = (sum(r[k] for r in table) for k in ('settled','pending'))
    check(all(0<=r['settled']+r['pending']<=r['reserved']+r['overrun'] for r in table) and
          sum(r['reserved'] for r in table)==p.TOTAL,'COST')
    return dict(release=book.identity,previous=book.prior['previous'],grant=auth['id'],lane=book.binding['lane'],tip=digest(rows),
                budget=book.form['costs'],wrong=book.form['fields']['wrong'],matrix=p.MATRIX,
                stage='S4',version='B3.21',predecessor=book.prior['incident'],
                disposition=('GRADED_FAIL' if wrong else 'COMPLETE') if ok else 'HOLD',sessions=table,
                consumed=started,revoked=revoked,stop=stop,full_four_model='NOT_RUN',s5='HOLD',
                http=sum(r['http'] for r in table),tools=sum(r['evidence_verified'] for r in table),
                reserved=p.TOTAL,settled=paid,unresolved=pending,
                combined_paid=p.PAID+paid,combined_pending=p.PENDING+pending,exposure=p.PRIOR+paid+pending,
                released_prior=0,external_bill='NOT_VERIFIED',provider_bound='UNVERIFIED',
                ranking='HOLD',live_dispatch='HOLD')
