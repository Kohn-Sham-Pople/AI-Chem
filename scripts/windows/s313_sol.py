"""Offline U2-SOL-4. Reuse the historical comparator, accounting and conversation."""
from dataclasses import asdict
from types import SimpleNamespace

from ai_chem_agent import Stop, boundary_check, check, transport
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s3_book
import s3_engine as base
import s311_cli
import s311_engine as legacy
import s312_engine as original
import s313_policy as p

SOL = p.prior.SOL
SCHEMA = 'tools[0].output_schema'


def _comparison(request,data,seq):
    """Widen the comparison target only. Neither wire bytes nor response are edited."""
    check(type(seq) is int and seq in (1,3) and request.get('model')==SOL,'TURN')
    if seq==3:
        check(request['tools']==[] and request['tool_choice']=='none','TURN_TWO_REQUEST')
        return request
    check(sha256(base.wire(request))==p.prior.check_files()['request']['first']['create'],
          'STATIC_MATRIX')
    tools = data.get('tools')
    expected, = request['tools']
    if (data.get('model')==SOL and type(tools) is list and len(tools)==1 and
            type(tools[0]) is dict and tools[0].get('output_schema',legacy.MISSING) is None
            and expected['type']=='function' and 'output_schema' not in expected):
        candidate = dict(request,tools=[dict(expected,output_schema=None)])
        # The established comparator also enforces both old optional defaults.
        comparison = legacy.declaration(candidate,data,seq,p.PIN)
        if not comparison['issues'] and comparison['choice_match']:
            return candidate
    return request


def first_failure(echo,data,status):
    def problem(stage,field,value):
        return dict(stage=stage,field=field,observed=legacy.describe(value)['kind'],code=code)
    code = (echo['billing_faults'] or echo['evaluation_faults'])[0]
    if status!=200:
        return problem('response','http.status',status)
    if echo['issues']:
        issue = echo['issues'][0]
        return dict(stage='declaration',field=issue['path'],observed=issue['observed']['kind'],
                    code=issue['code'])
    if code=='CHOICE':
        return problem('declaration','tool_choice',data.get('tool_choice',legacy.MISSING))
    if code.startswith('HOSTED_'):
        return problem('billing','tool_usage',data.get('tool_usage',legacy.MISSING))
    if code in ('USAGE_MISSING','USAGE_INVALID','OVER_LIMIT','COUNT_MISMATCH','WRITE_TTL'):
        return problem('billing','usage',data.get('usage',legacy.MISSING))
    field = {'MODEL':'model','STATUS':'status','RESPONSE':'object','TARIFF':'service_tier',
             'MODALITY':'modalities','RETENTION':'prompt_cache_retention'}.get(code)
    if code=='TARIFF' and data.get('service_tier')=='default':
        field = 'background'
    if code=='RESPONSE' and data.get('object')=='response':
        field = 'error'
    field = field or base.compatibility._BILLING.get(code) or base.compatibility._EVALUATION.get(code)
    if field:
        value = data
        for name in field.split('.'):
            value = value.get(name,legacy.MISSING) if type(value) is dict else legacy.MISSING
        return problem('billing' if echo['billing_faults'] else 'evaluation',field,value)
    if code in ('CALL_ID_REUSE','FUNCTION_ARGUMENTS','FUNCTION_CHOICE'):
        key = {'CALL_ID_REUSE':'call_id','FUNCTION_ARGUMENTS':'arguments','FUNCTION_CHOICE':'name'}[code]
        return problem('structure','output.function_call.'+key,data['output'][-1].get(key,legacy.MISSING))
    return problem('structure','output',data.get('output',legacy.MISSING))


def diagnose(reply,data,request,seq,count,ids):
    target = _comparison(request,data,seq)
    result = legacy.diagnose(reply,data,target,seq,count,ids,p.PIN)
    echo = result[0]
    echo['rule'] = p.RULE
    if target is not request:
        echo['fields']['OUTPUT_SCHEMA']['accepted_default'] = True
        echo['applied'].append('OUTPUT_SCHEMA')
    for issue in echo['issues']:
        # Never export arbitrary received names, values or even their fingerprints.
        issue.pop('candidate',None)
        if issue['code'].startswith('UNSUPPORTED_'):
            for key,label in legacy.OPTIONS.items():
                if issue['code']=='UNSUPPORTED_'+label:
                    issue['path'] = 'tools[0].'+key
    if echo['billing_faults'] or echo['evaluation_faults']:
        echo['first_failure'] = first_failure(echo,data,reply.status)
    return result


class Witness(s311_cli.Witness):
    """Invented local call and answer. Reproduce only the retained first-turn shape."""
    def send(self,path,body,cancelled):
        reply = super().send(path,body,cancelled)
        if len(self.sent)>2:
            return reply
        data = loads(reply.raw)
        if path==transport.COUNT:
            self.peer.tokens = data['input_tokens'] = 561
        else:
            tool = data['tools'][0]
            del tool['defer_loading'],tool['allowed_callers']
            tool['output_schema'] = None
            data['output'] = data['output'][-1:]
            # The synthetic peer must expect the one item it actually returned.
            self.peer.tape.prefix = loads(body)['input']+data['output']
            data['usage'].update(output_tokens=15,total_tokens=576,
                                 output_tokens_details=dict(reasoning_tokens=0))
        return transport.Reply(reply.status,canonical(data),reply.request_id)


class _Tape(s3_book.Writer):
    """Volatile replay input. No durable authorization or journal methods."""
    def __init__(self,root,rule):
        clock = SimpleNamespace(now=lambda:1800000000)
        book = SimpleNamespace(order=original.Independent.order,requests=4,memory=True,
            stopped=root/'revoked',identity='fixture',clock=clock,binding=dict(lane='memory'),
            prior=s311_cli.fixture(),policy=SimpleNamespace(RULE=rule,PRIOR=p.prior.PRIOR))
        super().__init__(book,dict(issued=clock.now(),end=clock.now()+900,id='fixture'))
        book.authority = lambda:self.auth
        book.rows = lambda auth:self.rows

    def check(self,remaining):
        check(self.book.memory and not s3_book.exists(self.book.stopped),'MEMORY_ONLY')

    def add(self,kind,**fields):
        self.rows.append(dict(previous=digest(self.rows[-1] if self.rows else self.auth),
                              kind=kind,at=self.last,**fields))


class _Session(original.Session):
    def __init__(self,writer,peer):
        check(type(writer) is _Tape and type(peer) is Witness,'MEMORY_ONLY')
        super().__init__(writer,peer)

    def generation(self,reply,data,request,model,receipt,seq):
        check(model==SOL,'MODEL')
        echo,usage,amount,item = diagnose(reply,data,request,seq,receipt['verified_input_tokens'],self.ids)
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


def _exercise(root,session):
    with boundary_check.no_external_io():
        check(session in (original.Session,_Session),'MEMORY_ONLY')
        writer = _Tape(root,p.RULE if session is _Session else p.prior.RULE)
        peer = Witness()
        client = session(writer,peer)
        try:
            client.conversation(SOL)
            writer.add('complete')
        except Stop as exc:
            detail = client.detail
            if session is _Session:
                if str(exc) in ('BAD_JSON','PROTOCOL','EMPTY','SIZE') and detail['stage']=='response':
                    detail = dict(stage='response',field='body',observed='INVALID')
                detail = dict(detail,code=str(exc))
            writer.add('hold',reason=str(exc),detail=detail)
        result = base._replay(writer.book)
        check(len(peer.sent)==result['http_attempts'],'TAPE')
        return result,writer.rows


def rehearsal(root):
    old,rows = _exercise(root,original.Session)
    new,current = _exercise(root,_Session)
    check((old['http_attempts'],old['tools'],old['settled_nusd'],old['unresolved_nusd'],
           old['disposition'],old['models'][SOL]['grade'])==(2,0,0,20480000,'HOLD','UNAVAILABLE'),
          'LEGACY_REPLAY')
    check((new['http_attempts'],new['tools'],new['settled_nusd'],new['unresolved_nusd'],
           new['disposition'],new['models'][SOL]['grade'])==(4,1,6648000,0,'COMPLETE','GRADED_PASS'),
          'SOL_REPLAY')
    check(rows[4]['binding']==current[4]['binding'] and
          current[7]['echo']['applied']==['OUTPUT_SCHEMA'],'SOL_BINDING')
    def summary(result):
        return dict(http=result['http_attempts'],tools=result['tools'],grade=result['models'][SOL]['grade'],
                    turns=len(result['models'][SOL]['turns']),settled_nusd=result['settled_nusd'],
                    held_nusd=result['unresolved_nusd'],disposition=result['disposition'])
    return dict(legacy=summary(old),candidate=summary(new)),rows
