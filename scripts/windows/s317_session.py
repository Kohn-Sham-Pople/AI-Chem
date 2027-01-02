"""Sol S4/S2 only. No S3 permit or receipt can open this transport."""
from dataclasses import asdict
import re
import time

from ai_chem_agent import Stop, adapter, check, compatibility, provider, transport
from ai_chem_agent.profiles import Usage
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_agent.smoke_wire import COUNT, PATH, Question, Replica, count_receipt, wire
from ai_chem_input.config import loads
from ai_chem_input.early_integration import contracts
from ai_chem_input.provenance import canonical, sha256
import s3_book as ledger
import s3_engine as base
import s311_engine as compare
import s316_matrix as matrix
import s317_book as books
import s317_policy as p


def tools(turn):
    check(type(turn) is int and 1<=turn<=3,'TURN')
    return contracts.wire_tools(['list_calculations','get_job_status'][turn-1:turn])


def declaration(request,data,turn):
    # Compare against this turn's independent contract, including answer-only.
    expected = tools(turn)
    choice = 'required' if expected else 'none'
    check(request['model']==data.get('model')==p.MODEL and request['tool_choice']==choice
          and data.get('tool_choice')==choice and canonical(request['tools'])==canonical(expected),
          'TOOL_SCOPE')
    actual = data.get('tools')
    check(type(actual) is list and len(actual)==len(expected),'TOOL_COUNT')
    defaults = []
    if expected:
        check(type(actual[0]) is dict,'TOOL_TYPE')
        for key,value in [('allowed_callers',['direct']),('defer_loading',False),('output_schema',None)]:
            if key in actual[0] and key not in expected[0]:
                check(canonical(actual[0][key])==canonical(value),'TOOL_DEFAULT')
                expected[0][key] = value
                defaults.append(key)
    check(canonical(expected)==canonical(actual),'TOOL_DECLARATION')
    check(compare.hosted(data.get('tool_usage',compare.MISSING))=='ZERO','TOOL_CHARGE_UNKNOWN')
    return defaults


def validate_pair(pair,turn,first,history,plan):
    body = loads(pair.create)
    spec = plan[turn-1]
    if turn==1:
        check(pair.binding==spec['first'],'FIRST_REQUEST')
    else:
        expected = dict(first,input=history,tools=tools(turn),
                        tool_choice='none' if turn==3 else 'required')
        check(wire(expected)==pair.create,'DYNAMIC_REQUEST')
    check(body['model']==p.MODEL and body['max_output_tokens']==p.OUTPUT and
          body['tools']==tools(turn) and pair.binding,'REQUEST')
    return body


def usage(reply,data,request,turn,tokens,seen):
    if reply.status!=200 or data.get('error') is not None:
        raise Stop(provider.provider_error(reply.status,data.get('error')))
    defaults = declaration(request,data,turn)
    check(data.get('object')=='response' and data.get('service_tier')=='default'
          and data.get('status') in ('completed','failed','incomplete')
          and data.get('background',False) is False and data.get('modalities',['text'])==['text']
          and data.get('prompt_cache_retention') in (None,'24h','30m'),'BILLING_SCOPE')
    compatibility.generation_terms(data)
    bill = Usage.parse(data.get('usage'))
    check(bill.inputs==tokens and bill.outputs<=p.OUTPUT and not bill.write12,'USAGE_MISMATCH')
    amount = bill.cost(p.MODEL)
    check(amount<=p.RESERVES[turn-1],'OVER_LIMIT')
    base.remember(seen,data.get('id'))
    output = data.get('output')
    check(type(output) is list and 1<=len(output)<=16,'OUTPUT_SHAPE')
    for part in output:
        check(type(part) is dict and part.get('type') in ('message','function_call','reasoning'),
              'UNSUPPORTED_ITEM')
        base.remember(seen,part.get('id'))
        if part['type']=='function_call':
            base.remember(seen,part.get('call_id'))
    return dict(usage=asdict(bill),amount=amount,defaults=defaults,
                identity=digest([reply.request_id,data['id']]))


class Witness:
    def __init__(self):
        self.sent = []
        self.peer = Replica()
        self.peer.begin('S2')
        self.identities = set()

    def send(self,path,body,cancelled):
        self.sent.append(path)
        reply = self.peer.send(path,body,30,cancelled)
        if path==COUNT:
            return reply
        value = loads(reply.raw)
        turn = len(self.sent)//2
        details = dict(text_tokens=0,image_tokens=0)
        value.update(tools=[dict(t,output_schema=None) for t in tools(turn)],
                     tool_choice='required' if turn<3 else 'none',
                     tool_usage=dict(web_search=dict(num_requests=0),image_gen=dict(
                         input_tokens=0,output_tokens=0,total_tokens=0,input_tokens_details=details)))
        return transport.Reply(reply.status,canonical(value),reply.request_id)


class Console(base.Console):
    def send(self,path,body,cancelled):
        writer = self.writer
        check(type(writer.book) is books.Pilot and not writer.book.memory,'LANE')
        permit(writer,self.next,path,body)
        self.next+=1
        left = min(30,writer.deadline-time.monotonic())
        check(left>0,'TIMEOUT')
        return transport.IsolatedHTTP()._exchange(body,left,cancelled,
            lambda:base.smoke_secret._pipe(path,left,self.key,route=self.route))


def permit(writer,seq,path,body):
    check(0<=seq<6 and type(writer.book) is books.Pilot,'PERMIT')
    writer.check(6-seq)
    reserve,attempt = writer.rows[-2:]
    gen = seq%2
    check(reserve['kind']=='reserve' and attempt['kind']=='attempt' and
          reserve['seq']==attempt['seq']==seq and
          (reserve['model'],reserve['turn'],reserve['category'])==writer.book.order[seq] and
          reserve['reserved']==(p.RESERVES[seq//2] if gen else 0) and
          path==(PATH if gen else COUNT) and
          sha256(body)==reserve['binding']['create' if gen else 'count'] and
          not ledger.exists(writer.book.stopped) and time.monotonic()<writer.deadline,'PERMIT')


class Session:
    def __init__(self,writer):
        self.writer = writer
        self.seen = set()
        self.field = 'confirmation'
        self.seq = 0
        self.peer = None
        self.plan = loads(p.artifact('matrix.json',p.MATRIX))['pilot']

    def post(self,question,pair,turn,receipt=None):
        w = self.writer
        seq = self.seq
        gen = receipt is not None
        self.field = 'generation' if gen else 'count'
        check((p.MODEL,turn,self.field)==w.book.order[seq],'ORDER')
        path,body = (PATH,pair.create) if gen else (COUNT,pair.count)
        rate = tariff(p.MODEL,w.book.clock.now(),False)
        check(digest(asdict(rate))==p.check_files()['rate'],'RATE_CHANGED')
        if gen:
            check(receipt['model']==p.MODEL and receipt['evidence']==digest(asdict(rate)) and
                  integer(receipt['verified_input_tokens'],1,p.INPUT[turn-1]) and
                  all(receipt[k]==v for k,v in pair.binding.items()) and
                  w.rows[-1]['receipt']==digest(receipt),'COUNT_BINDING')
        check(question.current()==pair,'COUNT_BINDING')
        w.add('reserve',seq=seq,model=p.MODEL,turn=turn,category=self.field,binding=pair.binding,
              reserved=p.RESERVES[turn-1] if gen else 0,size=len(body))
        w.check(6-seq)
        check(question.current()==pair and time.monotonic()<w.deadline,'PREFLIGHT')
        w.add('attempt',seq=seq)
        self.seq+=1
        if w.book.memory:
            permit(w,seq,path,body)
        reply = self.peer.send(path,body,lambda:ledger.exists(w.book.stopped))
        w.add('response',seq=seq,status=reply.status,body=sha256(reply.raw))
        base.remember(self.seen,reply.request_id)
        if not gen:
            result = count_receipt(pair,reply,p.MODEL,rate,release=True)
            tokens = result['verified_input_tokens']
            w.add('count',seq=seq,tokens=tokens,receipt=digest(result))
            check(tokens<=p.INPUT[turn-1],'INPUT_LIMIT')
            return result
        self.field = 'billing'
        data = adapter.decode(reply)
        terms = usage(reply,data,loads(body),turn,receipt['verified_input_tokens'],self.seen)
        w.add('cost',seq=seq,**terms)
        self.field = 'evaluation'
        compatibility.evaluation(data)
        return data,adapter.normalize(data)

    def conversation(self):
        w = self.writer
        w.deadline = time.monotonic()+90
        q = Question('S4','S2',p.MODEL,p.OUTPUT)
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
                w.check(6-self.seq)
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
                tool,args = matrix.expected('S2',turn,record)
                check(item['type']=='function_call' and item['name']==tool and data['output'][-1]==item
                      and type(item['arguments']) is str and canonical(loads(item['arguments']))==canonical(args),
                      'TOOL_ARGUMENTS')
                call = item['call_id']
                w.add('tool_entry',turn=turn,tool=tool,call=digest(call))
                frozen = wire(data['output'])
                check(q.accept(data,item) is False,'TOOL')
                event = q.audit.events[-1]
                result = q.conv.view()[1][-1][3]
                contracts.success(tool,result)
                check(len(q.audit.events)==turn==event['sequence'] and
                      result['tool']==tool==event['tool'] and result['source']=='SYNTHETIC' and
                      result['guards']==contracts.guards() and digest(result)==event['result_digest']
                      and result['snapshot_ref']==event['snapshot_ref'],'TOOL_RECEIPT')
                if turn==1:
                    row, = result['data']['items']
                    record,evidence = row['record_ref'],row['evidence_ref']
                    session,snapshot = event['session_ref'],event['snapshot_ref']
                    matrix.remember(self.seen,record,evidence,session,snapshot)
                else:
                    check(result['data']['record_ref']==record and session==event['session_ref']
                          and snapshot==event['snapshot_ref'] and
                          matrix.scope('S2',result['data'])==self.plan[1]['observations'],'CURRENT_SCOPE')
                check(event['evidence_refs']==[evidence]==[r['ref'] for r in result['evidence']] and
                      result['evidence'][0]['kind']==self.plan[turn-1]['evidence_kind'],'EVIDENCE')
                history.extend(loads(frozen))
                history.append(dict(type='function_call_output',call_id=call,output=canonical(result).decode()))
                w.add('tool',turn=turn,call=digest(call),result=digest(result),evidence=digest(evidence))
        finally:
            q.conv.close()


def run(book,memory=None):
    check(type(book) is books.Pilot and ((book.memory and type(memory) is Witness)
                                        or (not book.memory and memory is None)),'LANE')
    w = ledger.Writer(book,book.consume())
    session = Session(w)
    try:
        if book.memory:
            session.peer = memory
            session.seen = memory.identities
        else:
            panel = books.Questions('Run',(*base.personal.TARGET,'tracking','final','credential'),w.auth['end'])
            route = books.targets(book.prior,panel)
            w.check(6)
            panel.confirm('final',w.auth['id'])
            panel.label('credential')
            session.peer = Console(w,route)
        session.conversation()
        w.check(0)
        check(time.monotonic()<w.deadline,'TIMEOUT')
        w.add('complete')
    except (Exception,KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc,Stop) and re.fullmatch('[A-Z0-9_]{1,64}',str(exc)) else 'LOCAL_CHECK'
        if isinstance(exc,compatibility.Incompatible):
            code = exc.detail['reason']
        w.add('hold',reason=code,field=session.field)
    finally:
        session.peer = None
    return reconcile(book)


def reconcile(book):
    """Validate every durable prefix. A missing reply can never release a generation."""
    from ai_chem_agent.account import pin
    check(type(book) is books.Pilot,'LANE')
    auth = book.authority()
    if not ledger.exists(book.used):
        check(not ledger.exists(book.log/'started'),'PARTIAL_RUN')
        return dict(disposition='HOLD',execution='NOT_STARTED',reserved=p.TOTAL,live_dispatch='HOLD')
    rows = book.rows(auth)
    plan = loads(p.artifact('matrix.json',p.MATRIX))['pilot']
    layout = []
    for i in range(6):
        layout.extend((k,i) for k in ('reserve','attempt','response','cost' if i%2 else 'count'))
        if i in (1,3):
            layout.extend([('tool_entry',i),('tool',i)])
    layout.extend([('grade',5),('complete',5)])
    fields = dict(reserve='seq model turn category binding reserved size',attempt='seq',
                  response='seq status body',count='seq receipt tokens',cost='seq usage amount defaults identity',
                  tool_entry='turn tool call',tool='turn call result evidence',grade='evaluation evidence',
                  complete='',hold='reason field')
    keys = set()
    seen = set()
    charges = {}
    held = {}
    calls = tools_done = 0
    stop = None
    last = auth['issued']
    for idx,row in enumerate(rows):
        kind = row['kind']
        check(idx<len(layout) and kind in fields and
              set(row)=={'at','kind','previous',*fields[kind].split()} and
              integer(row['at'],last,2**40),'REPLAY_FIELDS')
        last = row['at']
        if kind=='hold':
            check(idx==len(rows)-1 and re.fullmatch('[A-Z0-9_]{1,64}',row['reason']) and
                  row['field'] in ('confirmation','request','generation','count','billing',
                                   'evaluation','tool','grade'),'HOLD_CHANGED')
            stop = dict(reason=row['reason'],field=row['field'])
            break
        expected,seq = layout[idx]
        turn = seq//2+1
        limit = p.RESERVES[turn-1] if seq%2 else 0
        check(kind==expected and ('seq' not in row or integer(row['seq'],seq,seq)) and
              ('turn' not in row or integer(row['turn'],turn,turn)),'REPLAY_ORDER')
        if kind=='reserve':
            pair = row['binding']
            check((row['model'],row['turn'],row['category'])==book.order[seq]
                  and integer(row['reserved'],limit,limit) and integer(row['size'],1,2**22)
                  and type(pair) is dict and set(pair)==set(plan[0]['first']) and all(map(pin,pair.values())),'RESERVE')
            if turn==1:
                check(pair==plan[0]['first'] and row['size']==plan[0][
                      'create_bytes' if seq else 'count_bytes'],'FIRST_REQUEST')
            if seq%2:
                check(pair==rows[idx-4]['binding'] and rows[idx-1]['tokens']<=p.INPUT[turn-1],'COUNT_BINDING')
            else:
                matrix.remember(keys,pair['create'],pair['count'])
        elif kind=='attempt':
            check(last<=auth['end']-31,'LATE_SEND')
            calls+=1
            if limit:
                held[seq] = limit
        elif kind=='response':
            check(pin(row['body']) and integer(row['status'],100,599),'RESPONSE')
        elif kind in ('count','cost'):
            check(rows[idx-1]['status']==200,'HTTP')
            if kind=='count':
                check(integer(row['tokens'],1,8192) and pin(row['receipt']),'COUNT')
                matrix.remember(seen,row['receipt'])
            else:
                u = Usage(**row['usage'])
                check(type(row['defaults']) is list and asdict(u)==row['usage'] and u.inputs==rows[idx-4]['tokens']
                      and u.outputs<=p.OUTPUT and not u.write12 and
                      integer(row['amount'],0,limit) and u.cost(p.MODEL)==row['amount']
                      and pin(row['identity']) and row['defaults']==[k for k in (
                          'allowed_callers','defer_loading','output_schema')
                          if turn<3 and k in row['defaults']],'COST')
                matrix.remember(seen,row['identity'])
                charges[seq] = row['amount']
                del held[seq]
        elif kind=='tool_entry':
            check(row['tool']==plan[turn-1]['tool'] and pin(row['call']),'TOOL')
            matrix.remember(seen,row['call'])
        elif kind=='tool':
            check(row['call']==rows[idx-1]['call'] and pin(row['result']) and pin(row['evidence']),'TOOL')
            matrix.remember(seen,row['result'])
            if turn==1:
                evidence = row['evidence']
            check(evidence==row['evidence'],'EVIDENCE')
            tools_done+=1
        elif kind=='grade':
            check(row['evaluation']=='GRADED_PASS' and row['evidence']==evidence,'GRADE')
        else:
            check(last<auth['end'] and tools_done==2 and calls==6 and len(charges)==3,'INCOMPLETE')
    check(rows==book.rows(auth),'AUDIT_CHANGED')
    revoked = ledger.exists(book.stopped)
    ok = bool(rows and rows[-1]['kind']=='complete' and not revoked)
    paid,pending = sum(charges.values()),sum(held.values())
    return dict(release=book.identity,grant=auth['id'],lane=book.binding['lane'],tip=digest(rows),
                stage='S4',case='S2',model=p.MODEL,disposition='COMPLETE' if ok else 'HOLD',
                evaluation='GRADED_PASS' if ok else 'UNAVAILABLE',revoked=revoked,stop=stop,
                http=calls,tools=tools_done,reserved=p.TOTAL,settled=paid,unresolved=pending,
                combined_paid=p.PAID+paid,combined_pending=p.PENDING+pending,exposure=p.PRIOR+paid+pending,
                released_prior=0,external_bill='NOT_VERIFIED',provider_bound='UNVERIFIED',
                s4='PARTIAL' if ok else 'HOLD',r1='HOLD',ranking='HOLD',live_dispatch='HOLD')
