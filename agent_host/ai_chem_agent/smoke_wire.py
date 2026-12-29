"""No caller-supplied input. Build and re-derive both bodies from a single EI session."""
from dataclasses import asdict, dataclass, field
import json

from ai_chem_input.config import loads
from ai_chem_input.early_integration import cases, contracts, protocol, scripted
from ai_chem_input.early_integration.audit import Audit
from ai_chem_input.early_integration.render import render
from ai_chem_input.provenance import sha256
from . import Stop, check, tariff_evidence
from .adapter import Conversation, _id, decode
from .campaign import corpus
from .fixtures import Fixture
from .grading import grade
from .profiles import MODELS, OUTPUT
from .provider import provider_error
from .smoke_policy import (COUNT_MATRIX, STAGES, digest, reservation_basis, reservation_amount, integer,
                           tariff as reviewed_tariff)
from .transport import COUNT, PATH, ENVELOPE, Reply

COUNT_FIELDS = ('model','input','instructions','tools','tool_choice','parallel_tool_calls',
                'reasoning','text','truncation')


def wire(obj):
    raw = json.dumps(obj,separators=(',',':'),allow_nan=False).encode('ascii')
    check(0 < len(raw) <= ENVELOPE,'SIZE')
    return raw


@dataclass(frozen=True)
class Candidate:
    create: bytes = field(repr=False)
    count: bytes = field(repr=False)

    @property
    def binding(self):
        create, count = loads(self.create), loads(self.count)
        check(type(create) is dict and type(count) is dict and
              set(create)==set(COUNT_FIELDS) | {'include','store','background','stream',
                                                'service_tier','max_output_tokens'},'COUNT_BINDING')
        common = {k:create[k] for k in COUNT_FIELDS}
        # Canonical object identity plus exact wire order, including schema properties.
        check(count==common and wire(common)==self.count and create['model'] in MODELS
              and create['service_tier']=='default' and create['reasoning']=={'effort':'medium'}
              and create['include']==['reasoning.encrypted_content']
              and create['store'] is create['background'] is create['stream'] is False
              and create['parallel_tool_calls'] is False and create['truncation']=='disabled'
              and integer(create['max_output_tokens'],1,OUTPUT)
              and wire(create['text'])==wire(dict(format=dict(type='json_schema',name='ei_answer',
                                                              strict=True,schema=protocol.FINAL))),
              'COUNT_BINDING')
        tools = create['tools']
        check(type(tools) is list and len(tools)<=1 and (not tools or type(tools[0]) is dict)
              and create['tool_choice']==('required' if tools else 'none')
              and wire(tools)==wire(contracts.wire_tools([t.get('name') for t in tools])),
              'COUNT_BINDING')
        return dict(create=sha256(self.create),count=sha256(self.count),common=digest(common))


class Question:
    def __init__(self, stage, key, model, output):
        check(key in STAGES[stage], 'FIXTURE')
        self._start(next(c for c in corpus() if c['case_id']==key),model,output)

    def _start(self,case,model,output):
        self.case = case
        key = case['case_id']
        self.key, self.output = key, output
        self.audit = Audit()
        session = scripted.session(self.case['snapshot'],self.audit)
        self.conv = Conversation(session,model,key)

    def build(self):
        self.conv.build()
        return self.current()

    def current(self):
        c = self.conv
        c.recheck()
        check(c.prefix == [dict(role='user',content=s) for s in cases.messages(self.key)], 'FIXTURE')
        allowed, rows = c.waiting
        check(tuple(r[1] for r in rows)==self.case['tools'][:len(rows)] and
              len(rows)<7 and len(rows)==len(self.audit.events), 'AUDIT')
        # Only the next synthetic read/draft operation. Last turn is answer-only.
        step = self.case['tools'][len(rows):len(rows)+1]
        check(set(step)<=set(allowed), 'ACCESS')
        body = loads(c.rebuild(step,rows))
        body.update(max_output_tokens=self.output, include=['reasoning.encrypted_content'])
        if step:
            body['tool_choice'] = 'required'
        if self.key == 'P1':
            body['instructions'] += ' FM, AFM1 순서로 각각 3600초, 저장량 null, 이후 REVIEW 한 건으로 계획하세요.'
        return Candidate(wire(body),wire({k:body[k] for k in COUNT_FIELDS}))

    def accept(self, data, item, *, remainder=False):
        c = self.conv
        rows = c.waiting[1]
        step = self.case['tools'][len(rows):len(rows)+1]
        if item['type']=='function_call':
            check((item['name'],)==step and item['call_id'] not in c.calls, 'TOOL_CHOICE')
        else:
            check(not step,'TOOL_CHOICE')
        try:
            answer = c.accept(data)
        except Stop as exc:
            if remainder and str(exc) in ('ANSWER_SCHEMA','ANSWER_BINDING'):
                from . import g4_review
                return g4_review.invalid(self.case,item,remainder,str(exc))
            raise
        if answer is None:
            return False
        _,rows = c.view()
        if remainder:
            from . import g4_review
            return g4_review.grade(self.case,rows,answer,render(rows,answer),remainder)
        grade(self.case,rows,answer,render(rows,answer))
        if self.key=='P1':
            draft, preview = rows[-2][3],rows[-1][3]
            check(draft['status']==preview['status']=='DRAFT_ONLY'
                  and preview['data']['mode']=='STATIC_DRAFT'
                  and draft['data']['estimate']==preview['data']['estimate']==dict(
                      jobs=2,slot_seconds=230400,storage_bytes=None)
                  and [n['spin_ref'] for n in draft['data']['nodes'] if n['stage']=='STATIC']
                      ==rows[0][3]['data']['items'][0]['spin_refs']
                  and [n['walltime_s'] for n in draft['data']['nodes'] if n['stage']=='STATIC']
                      ==[3600,3600], 'PLAN')
        return True


def _matrix_questions(stage):
    # One validated corpus per matrix, still one independent session per model.
    # Do not cache between checks, prompts, or sends.
    check(STAGES[stage]==('G4',),'SCOPE')
    case = next(c for c in corpus() if c['case_id']=='G4')
    for model in MODELS:
        q = Question.__new__(Question)
        q._start(case,model,1024)
        yield model,q


def count_matrix():
    # Rebuild the entire approved material. No file, user text, prior response or
    # caller-provided schema can become part of an S1 transmission.
    rows = []
    for model,q in _matrix_questions('S1'):
        try:
            pair = q.build()
            rows.append(dict(model=model,case='G4',stage='S1',bytes=len(pair.count),
                             binding=pair.binding))
        finally:
            q.conv.close()
    check(digest(rows)==COUNT_MATRIX,'COUNT_MATRIX')
    return rows


def reviewed_binding(model):
    return count_matrix()[MODELS.index(model)]['binding']


def read_count(reply, model, limit=10**10, strict=False):
    check(type(reply) is Reply and type(reply.status) is int,'TRANSPORT')
    if strict and 300<=reply.status<400:
        raise Stop('REDIRECT')
    data = decode(reply)
    if reply.status!=200 or data.get('error') is not None:
        raise Stop(provider_error(reply.status,data.get('error')))
    _id(reply.request_id)
    check(data.get('model',model)==model,'MODEL_MISMATCH')
    check((not strict or 'model' not in data) and data.keys()-{'model'}=={'object','input_tokens'}
          and data['object']=='response.input_tokens' and integer(data['input_tokens'],1,limit),
          'COUNT_RESPONSE')
    return data['input_tokens']


def count_receipt(pair, reply, model, tariff, *, release=False):
    # This specific nonempty G4 payload cannot legitimately encode to zero.
    n = read_count(reply,model,8192 if release else 10**10,strict=release)
    check(model==tariff.model==loads(pair.count)['model'],'COUNT_BINDING')
    return dict(**pair.binding,model=model,verified_input_tokens=n,
                request=sha256(reply.request_id.encode()), response=sha256(reply.raw),
                evidence=digest(asdict(tariff)))


def generation_bound(pair, receipt, grant, tariff, simulated, now=0):
    check(grant.mode==('OFFLINE_TRANSPORT' if simulated else 'API_SYNTHETIC')
          and reviewed_tariff(tariff.model,now,simulated)==tariff, 'BOUND_UNVERIFIED')
    check(grant.operation!='COUNT_ONLY','COUNT_ONLY')
    binding = pair.binding
    check(binding=={k:receipt.get(k) for k in binding}
          and receipt['model']==tariff.model==loads(pair.create)['model']
          and receipt['evidence']==digest(asdict(tariff))
          and loads(pair.create)['max_output_tokens']==grant.output_limit,'COUNT_BINDING')
    if not simulated:
        check(tariff.output_evidence==tariff_evidence.output_pin() and
              tariff.pricing_evidence==tariff_evidence.price_pin(tariff.model),'BOUND_UNVERIFIED')
    measured = receipt['verified_input_tokens']
    check(integer(measured,1,grant.input_limit),'INPUT_LIMIT')
    basis,ceiling = reservation_basis(grant,tariff,measured,simulated,now)
    return dict(basis=basis,receipt=digest(receipt),
                input_ceiling=ceiling,output_ceiling=grant.output_limit,
                maximum=reservation_amount(grant,tariff.model,ceiling,grant.output_limit,simulated))


class Replica:
    """No network factory and no secrets. Deterministic token quantities, not tokenization."""
    def begin(self,key):
        self.tape = Fixture(scripted.TAPES[key])
        self.pair = None

    def send(self,path,raw,seconds,cancelled):
        from uuid import uuid4
        check(not cancelled() and 0<seconds<=30,'CANCELLED')
        if path==COUNT:
            self.pair = raw
            self.tokens = 2048+512*self.tape.count
            return Reply(200,wire(dict(object='response.input_tokens',input_tokens=self.tokens)),
                         'req_'+uuid4().hex)
        check(path==PATH and self.pair==wire({k:loads(raw)[k] for k in COUNT_FIELDS}), 'COUNT_BINDING')
        self.pair = None
        reply = self.tape.send(raw,seconds,cancelled)
        body = loads(reply.raw)
        body['usage'].update(input_tokens=self.tokens,total_tokens=self.tokens+128)
        return Reply(200,wire(body),reply.request_id)


def s2_matrix():
    """Eight ordered payloads. S1 has the same G4 bytes but a different scope."""
    rows = []
    for model,q in _matrix_questions('S2'):
        try:
            pair = q.build()
            check(not loads(pair.create)['tools'] and STAGES['S2']==('G4',),'SCOPE')
            for category,raw,path in (('count',pair.count,COUNT),('generation',pair.create,PATH)):
                rows.append(dict(seq=len(rows)+1,model=model,case='G4',stage='S2',turn=1,
                                 category=category,path=path,bytes=len(raw),
                                 canonical_sha256=digest(loads(raw)),binding=pair.binding))
        finally:
            q.conv.close()
    return rows
