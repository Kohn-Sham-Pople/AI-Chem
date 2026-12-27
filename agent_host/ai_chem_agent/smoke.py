"""One explicit stage. The same accounting, deadline and dispatcher surround both transports."""
from dataclasses import asdict
import re
import time
from uuid import uuid4

from ai_chem_input.provenance import sha256
from . import Stop, check
from .adapter import decode, envelope, normalize
from .profiles import PRICE_VERSION, Usage
from .provider import identify
from .smoke_policy import STAGES, CountGrant, Grant, digest, scope
from .smoke_secret import WindowsChannel
from .smoke_wire import Question, Replica, count_receipt, generation_bound, reviewed_binding
from .transport import COUNT, PATH, ENVELOPE, Reply


def reason(exc):
    if isinstance(exc,Stop) and re.fullmatch('[A-Z_]{1,48}',str(exc)):
        return str(exc)
    if isinstance(exc,KeyboardInterrupt):
        return 'CANCELLED'
    if isinstance(exc,TimeoutError):
        return 'TIMEOUT'
    if isinstance(exc,ConnectionError):
        return 'CONNECTION'
    return 'CONNECTOR'


class Stage:
    def __init__(self, journal, grant, client, *, clock=time.monotonic, wall=time.time,
                 cancelled=lambda:False, checkpoint=lambda _:None):
        check(type(grant) in (Grant,CountGrant),'APPROVAL_REQUIRED')
        if journal.simulated:
            check(isinstance(client,Replica),'OFFLINE_ONLY')
        else:
            check(type(client) is WindowsChannel and client.journal is journal
                  and client.grant is grant,'LIVE_DISABLED')
        self.db,self.grant,self.client = journal,grant,client
        self.simulated = journal.simulated
        self.clock,self.wall,self.cancelled,self.checkpoint = clock,wall,cancelled,checkpoint
        self.attempt = uuid4().hex

    def record(self,event,**values):
        grant = None if event in ('TOOL','RESULT','STOP') else self.grant
        return self.db.record(event,self.attempt,int(self.wall()),grant=grant,**values)

    def check_time(self):
        check(not self.cancelled(),'CANCELLED')
        left = min(self.deadline-self.clock(), self.grant.expires-self.wall(),
                   self.end-self.wall())
        check(left>0,'TIMEOUT')
        return min(30,left)

    def run(self,model,stage):
        g = self.grant
        rows = g.verify(self.db.context,int(self.wall()),self.simulated)
        check(scope(self.db.context['commit'])==self.db.context,'SOURCE')
        check(model in g.models and stage in g.stages,'APPROVAL_SCOPE')
        self.tariff = rows[g.models.index(model)]
        self.model,self.stage = model,stage
        self.record('CLAIM',model=model,stage=stage)
        try:
            self.end = self.db.read().steps[0]['started']+g.duration
            self.checkpoint('CLAIMED')
            for key in STAGES[stage]:
                self.question(key)
            self.record('PASS')
        except (Exception,KeyboardInterrupt) as exc:
            code = reason(exc)
            self.record('STOP',reason=code)
            raise Stop(code) from None
        finally:
            # The four-call S1 batch owns its single console session.
            if not self.simulated and type(g) is not CountGrant:
                self.client.close()

    def question(self,key):
        self.deadline = self.clock()+90
        if self.simulated:
            self.client.begin(key)
        q = Question(self.stage,key,self.model,self.grant.output_limit)
        try:
            for turn in range(1,8):
                pair = q.build()
                receipt = self.exchange(q,pair,turn)
                if self.stage=='S1':
                    check(receipt['verified_input_tokens']<=self.grant.input_limit,
                          'INPUT_LIMIT')
                    return
                data, item = self.exchange(q,pair,turn,receipt)
                self.check_time()
                if self.grant.operation=='IDENTIFY':
                    return  # Even an exact match cannot drive a tool in this mode.
                done = q.accept(data,item)
                if done:
                    self.check_time()
                    return
                event = q.audit.events[-1]
                self.record('TOOL',call_id=digest(item['call_id']),tool=event['tool'],
                            result=event['result_digest'],args=event['arguments_digest'],
                            evidence=digest(event['evidence_refs']))
            raise Stop('CALL_LIMIT')
        finally:
            q.conv.close()

    def exchange(self,q,pair,turn,receipt=None):
        gen = receipt is not None
        path,raw = (PATH,pair.create) if gen else (COUNT,pair.count)
        kind = 'generation' if gen else 'count'
        self.grant.permits(kind,self.stage)
        release = type(self.grant) is CountGrant
        if release:
            check(q.key=='G4' and turn==1 and pair.binding==reviewed_binding(self.model),
                  'COUNT_BINDING')
        self.check_time()
        check(q.current()==pair,'COUNT_BINDING')
        bound = (generation_bound(pair,receipt,self.grant,self.tariff,self.simulated,int(self.wall())) if gen else
                 dict(basis='SYNTHETIC' if self.simulated else 'COUNT_TARIFF',
                      maximum=self.tariff.count_fee))
        self.checkpoint('BEFORE_RESERVE')
        entry = self.record('RESERVE',category=kind,key=q.key,turn=turn,binding=pair.binding,
                            bound=bound,tariff=digest(asdict(self.tariff)),price_version=PRICE_VERSION,
                            reserved_maximum_cost=bound['maximum'],
                            counted_input_tokens=receipt['verified_input_tokens'] if gen else None)
        seq = entry['seq']
        self.checkpoint('RESERVED')
        if not self.simulated:
            self.client.authorize()
        check(q.current()==pair and scope(self.db.context['commit'])==self.db.context,'COUNT_BINDING')
        self.check_time()
        self.record('SENDING',seq=seq)
        self.checkpoint('SENDING')
        if not self.simulated:
            self.client.permit(self.attempt,seq,path,raw)
        start = self.clock()
        seconds = self.check_time()
        info = {}
        try:
            reply = self.client.send(path,raw,seconds,self.cancelled)
            self.checkpoint('RECEIVED')
            elapsed = self.clock()-start
            check(0<=elapsed<seconds,'TIMEOUT')
            self.check_time()
            check(type(reply) is Reply and type(reply.status) is int
                  and 100<=reply.status<600 and type(reply.raw) is bytes
                  and type(reply.request_id) is str, 'TRANSPORT')
            info.update(dispatch='REPLIED',http=reply.status,request=sha256(reply.request_id.encode()))
            if release and len(reply.raw)<=ENVELOPE:
                info['response_digest'] = sha256(reply.raw)
            if not gen:
                value = count_receipt(pair,reply,self.model,self.tariff,release=release)
                info.update(verified_input_tokens=value['verified_input_tokens'],
                            count_receipt=digest(value),input_count_source=(
                                'SYNTHETIC' if self.simulated else 'RESPONSE_INPUT_TOKENS'))
                charge = self.tariff.count_fee
            else:
                value,charge = self.generation(reply,info,receipt,bound)
            self.checkpoint('BEFORE_SETTLE')
        except (Exception,KeyboardInterrupt) as exc:
            self.record('RESULT',seq=seq,latency_ms=int((self.clock()-start)*1000),
                        cost_status='USAGE_UNKNOWN',failure=reason(exc),**info)
            raise
        info.update(settlement_difference=charge-bound['maximum'],actual_usage_cost=charge)
        self.record('RESULT',seq=seq,latency_ms=int(elapsed*1000),cost_status='SETTLED',**info)
        self.checkpoint('SETTLED')
        return value

    def generation(self,reply,info,receipt,bound):
        data = decode(reply)
        try:
            data = envelope(reply,self.model,data)
        except Stop as exc:
            if str(exc)=='MODEL_REVISION_UNVERIFIED':
                # Never persist an arbitrary provider string. Only a date snapshot is displayable.
                returned = data['model']
                info.update(revision='QUARANTINED',returned_digest=digest(returned))
                if re.fullmatch(re.escape(self.model)+r'-[0-9]{4}-[0-9]{2}-[0-9]{2}',returned):
                    info['returned_model'] = returned
            raise
        identity = identify(self.model,data['model'])
        snapshot = identity['verified_snapshot_id']
        info.update(returned_model=data['model'],approved_snapshot=snapshot,
                    revision='APPROVED_SNAPSHOT' if snapshot else 'EXACT_ALIAS',
                    response_id=digest(data['id']))
        u = Usage.parse(data.get('usage'))
        charge = u.cost(self.model)
        difference = u.inputs-receipt['verified_input_tokens']
        info.update(usage=asdict(u),billed_input_tokens=u.inputs,input_difference=difference,
                    actual_usage_cost=charge,settlement_difference=charge-bound['maximum'])
        check(not difference,'COUNT_DIFFERENCE')
        check(u.outputs<=self.grant.output_limit and charge<=bound['maximum'],'OVER_LIMIT')
        if self.grant.operation=='IDENTIFY':
            check(data.get('status')=='completed' and not data.get('incomplete_details'),'INCOMPLETE')
            return (None,None),charge
        item = normalize(data)
        if item['type']=='function_call':
            info['call_id'] = digest(item['call_id'])
        return (data,item),charge
