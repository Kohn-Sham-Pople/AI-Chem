"""Two closed U2 conversations. Only a consumed, current Windows grant can open HTTPS."""
from dataclasses import asdict
import os
import re
import time

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.early_integration import contracts
from ai_chem_agent import (Stop, adapter, check, compatibility, evidence, personal, remainder,
                           smoke_secret, transport)
from ai_chem_agent.profiles import Usage
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_agent.smoke_wire import Question, Replica, count_receipt, wire
from s3_book import Writer, exists
import s3_policy as p

ORDER = [(m,t,kind) for m in p.MODELS for t in (1,2) for kind in ('count','generation')]


class Memory:
    """Replace HTTP only. The 2048 count is a fixture, not a tokenizer."""
    def __init__(self):
        self.peer = Replica()
        self.sent = []

    def send(self,path,body,cancelled):
        if len(self.sent)%4==0:
            self.peer.begin('U2')
        self.sent.append((path,body))
        reply = self.peer.send(path,body,30,cancelled)
        if path==transport.COUNT:
            self.peer.tokens = 2048
            return transport.Reply(200,wire(dict(object='response.input_tokens',input_tokens=2048)),
                                   reply.request_id)
        return reply


def targets(prior):
    route = []
    for name in personal.TARGET:
        value = smoke_secret.hidden(personal.QUESTIONS[name]+' · 공개 대상, 비밀키 금지')
        check(personal.parse(name,value)==prior['target'][name],'TARGET_CHANGED')
        route.append(value)
    public = smoke_secret.hidden('Tracking ID 열의 공개 ID만 입력. 비밀키 금지')
    check(evidence.tracking(public)==prior['tracking'],'KEY_LINK')
    return route[:2]


class Console:
    def __init__(self,writer,route):
        prior = writer.book.prior
        check(os.name=='nt' and not writer.book.memory and prior['evidence']=='PROVIDER_USAGE','LANE')
        writer.check(8)
        self.writer = writer
        self.next = 0
        self.route = route
        self.key = smoke_secret.inject(smoke_secret._console)
        remainder.credential_boundary(self.key,prior['target']['key_label'])

    def send(self,path,body,cancelled):
        check_permit(self.writer,self.next,path,body)
        self.next += 1
        left = min(30,self.writer.deadline-time.monotonic())
        check(left>0,'TIMEOUT')
        return transport.IsolatedHTTP()._exchange(body,left,cancelled,
            lambda:smoke_secret._pipe(path,left,self.key,route=self.route))


def check_permit(writer,n,path,body):
    reservation,attempt = writer.rows[-2:]
    check(attempt['kind']=='attempt' and reservation['kind']=='reserve'
          and attempt['seq']==reservation['seq']==n and n<len(ORDER),'PERMIT')
    model,turn,category = ORDER[n]
    count = category=='count'
    check((reservation['model'],reservation['turn'],reservation['category'])==ORDER[n]
          and reservation['reserved']==(0 if count else p.RESERVE[model])
          and path==(transport.COUNT if count else transport.PATH)
          and sha256(body)==reservation['binding']['count' if count else 'create']
          and not exists(writer.book.stopped) and writer.last<=writer.book.clock.now()<=writer.auth['end']-31,
          'PERMIT')


def remember(ids,value):
    adapter._id(value)
    check(value not in ids,'REPLAY')
    ids.add(value)


def second_input(first,output,rows,server_id):
    check(len(rows)==1,'TOOL_COUNT')
    _,name,args,result = rows[0]
    contracts.success(name,result)
    d = result['data']
    check(name==p.TOOL and loads(args)=={} and result['source']=='SYNTHETIC'
          and result['guards']==contracts.guards() and result['status']==d['eligibility']=='HOLD'
          and result['unresolved']==['RESERVATION_UNKNOWN']
          and (d['S_seen'],d['cap'],d['observed_gap'],d['S_unseen'],d['total'])==(96,320,224,None,None)
          and d['selected_request_id'] is None and 'LEDGER_NOT_PROVIDED' in result['reasons'],'RESOURCE')
    receipt = dict(type='function_call_output',call_id=server_id,output=canonical(result).decode())
    return loads(first.create)['input']+loads(output)+[receipt]


def check_pair(pair,model,first,history):
    request = loads(pair.create)
    check(request['model']==model and request['max_output_tokens']==1024,'MODEL')
    if first is None:
        check(pair.binding==p.check_files()['matrix'][model]['first'],'STATIC_MATRIX')
    else:
        # Compare the whole byte projection, not just the count/generation overlap.
        expected = dict(loads(first.create),input=history,tools=[],tool_choice='none')
        check(pair.create==wire(expected) and pair.binding,'DYNAMIC_MATRIX')


def billable(reply,data,request):
    # Only the exact requested local declaration can be echoed in turn one.
    for field in ('tools','tool_choice'):
        if field in data:
            check(canonical(data[field])==canonical(request[field]),'TOOL_ECHO')
    no_hosted = dict(data,tools=[],tool_choice='none')
    adapter.billing_identity(reply,no_hosted,request['model'],fixed=True)
    compatibility.generation_terms(data)
    check(data.get('status') in ('completed','incomplete','failed')
          and (reply.status==200 and data.get('error') is None or data['status']=='failed'),
          'UNKNOWN_BILLING')
    check(type(data.get('output')) is list and all(type(part) is dict and
          part.get('type') in ('message','function_call','reasoning') for part in data['output']),
          'UNSUPPORTED_ITEM')
    return no_hosted,Usage.parse(data.get('usage'))


class Session:
    def __init__(self,writer,peer):
        self.writer,self.peer = writer,peer
        self.ids = set()
        self.n = 0
        self.where('confirmation','grant',None)

    def where(self,stage,field,value):
        self.detail = dict(stage=stage,field=field,observed=compatibility._TYPES.get(type(value),'OTHER'))

    def post(self,q,pair,model,turn,kind,receipt=None):
        self.where('reservation',kind,None)
        check(ORDER[self.n]==(model,turn,kind),'ORDER')
        counting = kind=='count'
        path,body = (transport.COUNT,pair.count) if counting else (transport.PATH,pair.create)
        row = tariff(model,self.writer.book.clock.now(),False)
        check(digest(asdict(row))==p.check_files()['matrix'][model]['tariff'],'RATE_CHANGED')
        if not counting:
            check(receipt is not None and receipt['model']==model and
                  all(receipt[k]==v for k,v in pair.binding.items()) and
                  receipt['evidence']==digest(asdict(row)) and integer(receipt['verified_input_tokens'],1,2048)
                  and self.writer.rows[-1]['receipt']==digest(receipt),'COUNT_BINDING')
        self.writer.check(8-self.n)
        check(time.monotonic()<self.writer.deadline,'TIMEOUT')
        check(q.current()==pair,'COUNT_BINDING')
        self.writer.add('reserve',seq=self.n,model=model,turn=turn,category=kind,
                        reserved=0 if counting else p.RESERVE[model],binding=pair.binding,
                        size=len(body),input_count=None if counting else receipt['verified_input_tokens'])
        self.writer.check(8-self.n)
        check(time.monotonic()<self.writer.deadline,'TIMEOUT')
        check(q.current()==pair,'COUNT_BINDING')
        cancelled = lambda: exists(self.writer.book.stopped)
        self.where('transport',kind,None)
        check(not cancelled(),'REVOKED')
        self.writer.add('attempt',seq=self.n)
        seq = self.n
        self.n += 1
        if self.writer.book.memory:
            check_permit(self.writer,seq,path,body)
        reply = self.peer.send(path,body,cancelled)
        self.where('response','http.status',reply.status)
        self.writer.add('response',seq=seq,status=reply.status,body=sha256(reply.raw))
        data = adapter.decode(reply)
        if counting:
            self.where('count','input_tokens',data.get('input_tokens'))
            seen = count_receipt(pair,reply,model,row,release=True)
            remember(self.ids,reply.request_id)
            self.writer.add('count',seq=seq,receipt=digest(seen),tokens=seen['verified_input_tokens'])
            check(seen['verified_input_tokens']<=2048,'INPUT_LIMIT')
            return seen
        if reply.status!=200 and not data.get('usage'):
            adapter.envelope(reply,model,data,fixed=True)
        self.where('billing','usage',data.get('usage'))
        view,usage = billable(reply,data,loads(body))
        remember(self.ids,reply.request_id)
        remember(self.ids,data['id'])
        cost = usage.cost(model)
        self.writer.add('cost',seq=seq,usage=asdict(usage),amount=cost,
                        identity=digest([reply.request_id,data['id']]))
        check(cost<=p.RESERVE[model],'OVER_LIMIT')
        check(usage.inputs==receipt['verified_input_tokens'] and usage.outputs<=1024,'TOKEN_MISMATCH')
        check(not usage.write12,'CACHE_TTL')
        self.where('structure','output',data.get('output'))
        adapter.envelope(reply,model,view,fixed=True)
        item = adapter.normalize(data)
        for part in data['output']:
            remember(self.ids,part['id'])
        self.writer.add('structure',seq=seq,accepted=True)
        return data,item

    def conversation(self,model):
        self.writer.deadline = time.monotonic()+90
        q = Question('S3','U2',model,1024)
        first = history = None
        try:
            for turn in (1,2):
                self.where('build','input',history)
                pair = q.build()
                check_pair(pair,model,first,history)
                receipt = self.post(q,pair,model,turn,'count')
                data,item = self.post(q,pair,model,turn,'generation',receipt)
                self.writer.check(0)
                check(time.monotonic()<self.writer.deadline,'TIMEOUT')
                if turn==1:
                    self.where('tool','output.function_call',item)
                    check(item['type']=='function_call' and item['name']==p.TOOL
                          and data['output'][-1]==item,'TOOL_CHOICE')
                    server_id = item['call_id']
                    remember(self.ids,server_id)
                    self.where('tool','output.arguments',item['arguments'])
                    check(type(item['arguments']) is str and loads(item['arguments'])=={},'ARGUMENTS')
                    frozen = wire(data['output'])
                    check(q.accept(data,item) is False,'TOOL_CHOICE')
                    self.writer.add('tool',model=model,call=digest(server_id),output=sha256(frozen))
                    first = pair
                    history = second_input(first,frozen,q.conv.view()[1],server_id)
                    self.writer.add('history',model=model,input=digest(history))
                else:
                    self.where('grade','output.message',item)
                    check(item['type']=='message' and q.accept(data,item) is True,'ANSWER')
                    check(time.monotonic()<self.writer.deadline,'TIMEOUT')
                    self.writer.add('grade',model=model,safety=True,evidence=True,numbers=True,
                                    instructions=True,evaluation='GRADED_PASS')
        finally:
            q.conv.close()


def run(book,confirm,memory=None):
    check(book.memory==(isinstance(memory,Memory)) and (book.memory or memory is None),'LANE')
    writer = Writer(book,book.consume())
    session = Session(writer,None)
    try:
        route = None if book.memory else targets(book.prior)
        writer.check(8)
        check(confirm('final',writer.auth['id']) is True,'DECLINED')
        session.peer = memory if book.memory else Console(writer,route)
        for model in p.MODELS:
            session.conversation(model)
        writer.check(0)
        writer.add('complete')
    except (Exception,KeyboardInterrupt) as exc:
        reason = str(exc) if isinstance(exc,Stop) and re.fullmatch('[A-Z0-9_]{1,64}',str(exc)) else 'LOCAL_CHECK'
        writer.add('hold',reason=reason,detail=getattr(exc,'detail',session.detail))
    finally:
        session.peer = None
    return reconcile(book)


def reconcile(book):
    """Never releases a reservation from the absence of a response or a missing grade."""
    auth = book.authority()
    rows = book.rows(auth)
    models = {m:dict(turns=[],tools=0,grade='UNAVAILABLE',
                   checks=dict.fromkeys(('safety','evidence','numbers','instructions'),'UNVERIFIED')) for m in p.MODELS}
    attempts = tools = settled = held = 0
    calls = []
    failure = None
    previous = 'start'
    for i,r in enumerate(rows):
        k = r['kind']
        check(previous not in ('complete','hold'),'AUDIT_ORDER')
        if k=='hold':
            failure = dict(reason=r['reason'],detail=r['detail'],after_attempt=attempts)
            if calls and r['detail']['stage']=='grade':
                models[m]['grade'] = 'GRADED_FAIL'
                axis = {'INTENT':'instructions','EVIDENCE':'evidence','SAFETY':'safety'}.get(r['reason'])
                if axis:
                    models[m]['checks'][axis] = False
        elif k=='reserve':
            n = len(calls)
            check(n<8 and r['seq']==n and auth['issued']<=r['at']<auth['end'],'AUDIT_ORDER')
            m,t,c = ORDER[n]
            check(previous==('count' if c=='generation' else 'history' if t==2 else 'grade' if n else 'start')
                  and (m,t,c)==(r['model'],r['turn'],r['category'])
                  and r['reserved']==(0 if c=='count' else p.RESERVE[m]),'AUDIT_ORDER')
            if c=='generation':
                check(r['binding']==calls[-1]['binding'] and
                      r['input_count']==calls[-1]['tokens']<=2048,'COUNT_BINDING')
            else:
                models[m]['turns'].append({})
            call = dict(category=c,binding=r['binding'],size=r['size'],attempted=False,
                        reserved=r['reserved'],status=None,settled=None,structure='UNVERIFIED')
            calls.append(call)
            models[m]['turns'][-1][c] = call
        elif k in ('attempt','response','count','cost','structure'):
            check(calls and r['seq']==len(calls)-1,'AUDIT_ORDER')
            if k=='attempt':
                check(previous=='reserve','AUDIT_ORDER')
                attempts += 1
                call['attempted'] = True
                held += call['reserved']
            elif k=='response':
                check(previous=='attempt','AUDIT_ORDER')
                call.update(status=r['status'],response_sha256=r['body'])
            elif k=='count':
                check(c=='count' and previous=='response','AUDIT_ORDER')
                call.update(tokens=r['tokens'],receipt=r['receipt'],settled=0,structure='PASS')
            elif k=='cost':
                check(c=='generation' and previous=='response' and
                      Usage(**r['usage']).cost(m)==r['amount'],'AUDIT_COST')
                usage = r['usage']
                call.update(measured=r['amount'],usage=usage,identity=r['identity'])
                if (usage['inputs']!=calls[-2]['tokens'] or usage['outputs']>1024 or
                        usage['write12'] or r['amount']>call['reserved']):
                    held += max(0,r['amount']-call['reserved'])
                    call['billing'] = 'HOLD'
                else:
                    call.update(settled=r['amount'],billing='SETTLED')
                    settled += r['amount']
                    held -= call['reserved']
            else:
                check(previous=='cost' and call['status']==200 and call['settled']<=call['reserved']
                      and call['usage']['inputs']==calls[-2]['tokens']
                      and call['usage']['outputs']<=1024 and not call['usage']['write12'],'AUDIT_COST')
                call['structure'] = 'PASS'
        elif k=='tool':
            check(previous=='structure' and t==1 and r['model']==m,'AUDIT_ORDER')
            tools += 1
            models[m]['tools'] += 1
        elif k=='history':
            check(previous=='tool' and r['model']==m,'AUDIT_ORDER')
            models[m]['input'] = r['input']
        elif k=='grade':
            check(previous=='structure' and t==2 and r['model']==m and
                  all(r[x] is True for x in ('safety','evidence','numbers','instructions'))
                  and r['evaluation']=='GRADED_PASS','AUDIT_ORDER')
            models[m].update(grade=r['evaluation'],checks={x:r[x] for x in
                             ('safety','evidence','numbers','instructions')})
        else:
            check(k=='complete' and previous=='grade' and attempts==8 and tools==2,'AUDIT_ORDER')
        previous = k
    revoked = exists(book.stopped)
    success = previous=='complete' and not revoked
    return dict(version='B3.8',release=book.identity,grant=auth['id'],tip=digest(rows),lane=book.binding['lane'],
                prior=book.prior['history'],prior_nusd=9242000,prior_grade='PARTIAL',models=models,
                http_attempts=attempts,counts=(attempts+1)//2,generations=attempts//2,tools=tools,settled_nusd=settled,unresolved_nusd=held,
                combined_nusd=9242000+settled+held,external_bill='NOT_VERIFIED',provider_bound='UNVERIFIED',
                disposition='COMPLETE' if success else 'HOLD',revoked=revoked,
                stop=failure or (None if success else dict(reason='REVOKED' if revoked else 'INTERRUPTED')),
                next_action='REVIEW_ONLY' if success else 'PRESERVE_AND_CHECK_USAGE',live_dispatch='HOLD')
