"""B2 transaction and wire tests. Only private, synthetic storage and Replica."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import sqlite3
import time

import pytest

from ai_chem_agent import Stop, provider
from ai_chem_agent.profiles import MODELS, maximum
from ai_chem_agent.security import create_private
from ai_chem_agent.smoke import Stage
from ai_chem_agent.smoke_policy import scope, fixture_grant, estimate, tariff
from ai_chem_agent.smoke_report import reconcile
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import (COUNT_FIELDS, Question, Replica, wire, count_receipt,
                                     generation_bound, read_count)
from ai_chem_agent.transport import COUNT, PATH, Reply
from ai_chem_input.config import loads

M = MODELS[0]
CTX = scope('1'*40)


@pytest.fixture
def db(tmp_path):
    path = tmp_path/'offline'
    create_private(path)
    return Journal(path,CTX,True)


def grant(*stages,**caps):
    return replace(fixture_grant(CTX,int(time.time())-1),stages=stages,models=(M,),
                   model_limits=(10**9,),**caps)


class Inspect(Replica):
    def __init__(self, mutate=lambda _:None):
        self.sent=[]
        self.mutate=mutate

    def send(self,path,raw,seconds,cancelled):
        self.sent.append((path,loads(raw)))
        reply=super().send(path,raw,seconds,cancelled)
        if path==PATH:
            data=loads(reply.raw)
            self.mutate(data)
            self.tape.prefix=loads(raw)['input']+data['output']
            return replace(reply,raw=wire(data))
        return reply


@pytest.mark.parametrize('model',MODELS)
def test_count_create_are_rebuilt_for_every_turn(db,model):
    t=Inspect()
    g=replace(grant('S3'),models=(model,))
    Stage(db,g,t).run(model,'S3')
    assert [p for p,_ in t.sent]==[COUNT,PATH]*2
    for i in (0,2):
        count,create=t.sent[i][1],t.sent[i+1][1]
        assert count=={k:create[k] for k in COUNT_FIELDS}
        assert count['model']==model and count['reasoning']=={'effort':'medium'}
        assert not {'include','max_output_tokens','store','service_tier','stream','background'}&count.keys()
        assert create['service_tier']=='default' and create['max_output_tokens']==1024
        assert create['store'] is create['parallel_tool_calls'] is create['stream'] is False
        assert create['include']==['reasoning.encrypted_content']
        assert create['text']['format']['strict']
    tool,=t.sent[0][1]['tools']
    assert tool['strict'] and tool['name']=='get_available_resources'
    assert not t.sent[2][1]['tools']
    reason,call,output=t.sent[2][1]['input'][-3:]
    assert reason['encrypted_content'] and output['call_id']==call['call_id']
    assert output['type']=='function_call_output'
    d=loads(output['output'])['data']
    assert (d['S_seen'],d['cap'],d['observed_gap'],d['S_unseen'])==(96,320,224,None)
    h=db.read()
    assert h.calls[1]['bound']['maximum']==maximum(model,2048,1024)
    assert h.calls[3]['bound']['maximum']==maximum(model,2560,1024)
    assert h.calls[1]['bound']['basis']=='SYNTHETIC'
    assert reconcile(db)['totals']['unresolved']==0


@pytest.mark.parametrize('key',['input','tools','instructions','model','reasoning','max_output_tokens'])
def test_count_cannot_be_rebound(key):
    q=Question('S3','U2',M,1024)
    pair=q.build()
    t=Replica()
    t.begin('U2')
    price=tariff(M,0,True)
    receipt=count_receipt(pair,t.send(COUNT,pair.count,1,lambda:False),M,price)
    data=loads(pair.create)
    data[key]=None
    with pytest.raises(Stop,match='COUNT_BINDING'):
        generation_bound(replace(pair,create=wire(data)),receipt,grant('S3'),price,True)
    q.conv.close()


@pytest.mark.parametrize('data',[
    {},dict(input_tokens=True),dict(input_tokens=0),dict(input_tokens=5,object='response'),
    dict(input_tokens=1,model=MODELS[1]),dict(input_tokens=1,tool_calls=[]),
    dict(input_tokens='1'),dict(input_tokens=-1)])
def test_strict_count_reply(data):
    with pytest.raises(Stop,match='COUNT_RESPONSE|MODEL_MISMATCH'):
        read_count(Reply(200,wire(dict({'object':'response.input_tokens'},**data)),'req_test'),M)


@pytest.mark.parametrize('status,code,reason',[
    (401,None,'AUTH'),(403,None,'AUTH_FORBIDDEN'),(429,'credit_balance_exhausted','CREDIT_EXHAUSTED'),
    (429,'rate_limit_exceeded','RATE_LIMIT'),(503,None,'SERVICE_UNAVAILABLE'),(500,None,'PROVIDER'),
    (307,None,'HTTP')])
@pytest.mark.parametrize('where',[COUNT,PATH])
def test_http_stop_once_and_recover(db,status,code,reason,where):
    class Fault(Inspect):
        def send(self,path,*args):
            reply=super().send(path,*args)
            if path==where:
                return Reply(status,wire(dict(error=dict(code=code,message='NEVER_STORE'))),'req')
            return reply
    t=Fault()
    g=grant('S2','S3')
    with pytest.raises(Stop,match=reason):
        Stage(db,g,t).run(M,'S2')
    h=reconcile(Journal(db.root,CTX))
    assert h['disposition']=='HOLD' and h['totals']['unresolved']==1
    assert h['totals']['token_count_failures']==int(where==COUNT)
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        Stage(db,g,t).run(M,'S3')
    assert len(t.sent)==(1 if where==COUNT else 2) and b'NEVER_STORE' not in db.path.read_bytes()


@pytest.mark.parametrize('mutate,reason',[
    (lambda d:d.update(model=M+'-2099-01-02'),'MODEL_REVISION_UNVERIFIED'),
    (lambda d:d.update(model=MODELS[2]),'MODEL_MISMATCH'),
    (lambda d:d.update(usage=None),'USAGE_UNKNOWN'),
    (lambda d:d.update(status='incomplete'),'INCOMPLETE'),
    (lambda d:d.update(service_tier='auto'),'INCOMPATIBLE'),
    (lambda d:d.update(id='../bad'),'PROTOCOL'),
    (lambda d:d['usage'].update(input_tokens=2049,total_tokens=2177),'COUNT_DIFFERENCE'),
    (lambda d:d['usage'].update(output_tokens=1025,total_tokens=3073),'OVER_LIMIT'),
    (lambda d:d['output'][1].update(type='code_interpreter_call'),'UNSUPPORTED_ITEM'),
    (lambda d:d['output'][0].update(encrypted_content=None),'REASONING'),
    (lambda d:d['output'][1]['content'][0].update(type='refusal'),'REFUSAL'),
    (lambda d:d['output'][1]['content'][0].update(text='7개 가능'),'ANSWER_SCHEMA'),
    (lambda d:d['output'].append(dict(d['output'][1],id='other')),'MULTIPLE')])
def test_generation_faults_never_drive_tools(db,mutate,reason):
    t=Inspect(mutate)
    with pytest.raises(Stop,match=reason):
        Stage(db,grant('S2'),t).run(M,'S2')
    h=db.read()
    assert h.held and len(t.sent)==2 and not h.tools
    if reason=='COUNT_DIFFERENCE':
        assert h.calls[-1]['input_difference']==1 and h.calls[-1]['cost_status']!='SETTLED'


def test_reviewed_revision_and_quarantine(db,monkeypatch):
    reported=M+'-2099-01-02'
    g=grant('S2',operation='IDENTIFY')
    with pytest.raises(Stop,match='MODEL_REVISION_UNVERIFIED'):
        Stage(db,g,Inspect(lambda d:d.update(model=reported))).run(M,'S2')
    row=db.read().calls[-1]
    assert row['revision']=='QUARANTINED' and row['returned_model']==reported
    assert not db.read().tools
    monkeypatch.setattr(provider,'REVISIONS',(provider.Revision(M,reported,'fixture'),))
    other=db.root.parent/'test'
    other.mkdir()
    create_private(other/'offline')
    clean=Journal(other/'offline',CTX,True)
    Stage(clean,g,Inspect(lambda d:d.update(model=reported))).run(M,'S2')
    assert clean.read().calls[-1]['approved_snapshot']==reported


@pytest.mark.parametrize('identifier',['id','call_id'])
def test_ids_bound_across_sessions(db,identifier):
    def collision(data):
        if identifier=='id':
            data['id']='resp_duplicate'
        elif data['output'][1]['type']=='function_call':
            data['output'][1]['call_id']='call_duplicate'
    t=Inspect(collision)
    g=grant('S3','S4')
    with pytest.raises(Stop,match='REPLAY'):
        Stage(db,g,t).run(M,'S3')
        Stage(db,g,t).run(M,'S4')
    assert len(db.read().tools)==1 and db.read().held


@pytest.mark.parametrize('setting,reason',[
    (dict(total_limit=1),'BUDGET'),(dict(request_limit=1),'BUDGET'),(dict(daily_limit=1),'BUDGET'),
    (dict(model_limits=(1,)),'BUDGET'),(dict(max_requests=1),'REQUEST_LIMIT'),
    (dict(max_generations=0),'REQUEST_LIMIT'),(dict(input_limit=1000),'INPUT_LIMIT'),
    (dict(mode='API_SYNTHETIC'),'APPROVAL_REQUIRED'),(dict(operation='EVALUATION'),'APPROVAL_REQUIRED'),
    (dict(expires=0),'EXPIRED'),(dict(scope_digest='other'),'APPROVAL_REQUIRED')])
def test_grant_limits(db,setting,reason):
    t=Inspect()
    with pytest.raises(Stop,match=reason):
        Stage(db,replace(grant('S2'),**setting),t).run(M,'S2')
    assert all(path==COUNT for path,_ in t.sent)


@pytest.mark.parametrize('event',['CLAIMED','BEFORE_RESERVE','RESERVED','SENDING','RECEIVED',
                                  'BEFORE_SETTLE','SETTLED'])
@pytest.mark.parametrize('target',[1,2])
def test_no_retry_after_crash(db,event,target):
    class Crash(BaseException):
        pass
    t=Inspect()
    g=grant('S2')
    hits=[]
    def fault(current):
        if current==event:
            hits.append(current)
            if len(hits)==target or current=='CLAIMED':
                raise Crash()
    with pytest.raises(Crash):
        Stage(db,g,t,checkpoint=fault).run(M,'S2')
    before=db.path.read_bytes()
    new=Journal(db.root,CTX)
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        Stage(new,g,t).run(M,'S2')
    assert before==db.path.read_bytes() and new.read().held
    if event in ('SENDING','RECEIVED','BEFORE_SETTLE'):
        assert new.read().calls[-1]['cost_status']=='USAGE_UNKNOWN'


def test_atomic_attempt_and_reopen(db):
    def one(_):
        try:
            Stage(Journal(db.root,CTX),grant('S1'),Replica()).run(M,'S1')
            return True
        except Stop:
            return False
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(one,[1,2]))==[False,True]
    assert len(db.read().calls)==1 and not db.read().held
    assert not one(3)


def test_corruption_and_locked_database(db):
    conn=sqlite3.connect(db.path)
    try:
        conn.execute('BEGIN EXCLUSIVE')
        with pytest.raises(sqlite3.OperationalError):
            db.read()
        conn.execute("UPDATE events SET body=x'01'")
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(Stop,match='CORRUPT'):
        Journal(db.root,CTX)


def test_limit_transition_and_cancellation(db):
    now=[15*3600-1]
    g=replace(grant('S1'),not_before=0,expires=100000)
    def flip(event):
        if event=='RESERVED':
            now[0]+=1
    t=Inspect()
    with pytest.raises(Stop,match='DAY_CHANGED'):
        Stage(db,g,t,wall=lambda:now[0],checkpoint=flip).run(M,'S1')
    assert not t.sent and db.read().calls[0]['dispatch']=='NOT_STARTED'


def test_timeout_count_and_generation_share_deadline(db):
    clock=[0]
    class Slow(Replica):
        def send(self,*args):
            reply=super().send(*args)
            clock[0]+=25
            return reply
    with pytest.raises(Stop,match='TIMEOUT'):
        Stage(db,grant('S3'),Slow(),clock=lambda:clock[0]).run(M,'S3')
    assert len(db.read().calls)==4 and db.read().calls[-1]['cost_status']=='USAGE_UNKNOWN'


def test_cost_illustration_no_operational_ceiling():
    p=estimate()
    assert p['count_fee_nusd'] is None and p['generation_nusd']==3694080000
    assert (p['count_requests'],p['generation_requests'])==(56,52)
    assert maximum(M,272000)<maximum(M,272001)
    for model in MODELS:
        with pytest.raises(Stop,match='COUNT_TARIFF_UNVERIFIED'):
            tariff(model,0,False)


def test_cannot_promote_synthetic_bound():
    q=Question('S1','G4',M,1024)
    pair=q.build()
    price=tariff(M,0,True)
    with pytest.raises(Stop,match='BOUND_UNVERIFIED'):
        generation_bound(pair,{},grant('S1'),price,False)
    q.conv.close()


@pytest.mark.parametrize('event',['CLAIMED','RESERVED','RECEIVED'])
def test_cancel_before_next_send(db,event):
    cancelled=[]
    t=Inspect()
    with pytest.raises(Stop,match='CANCELLED'):
        Stage(db,grant('S2'),t,cancelled=lambda:bool(cancelled),
              checkpoint=lambda x:cancelled.append(x) if x==event else None).run(M,'S2')
    assert db.read().held
    assert len(t.sent)==int(event=='RECEIVED')


def test_scope_expiry_after_count(db):
    now=[1000]
    g=replace(grant('S2'),not_before=999,expires=1001)
    def expire(stage):
        if stage=='SETTLED':
            now[0]+=1
    t=Inspect()
    with pytest.raises(Stop,match='TIMEOUT|EXPIRED'):
        Stage(db,g,t,wall=lambda:now[0],checkpoint=expire).run(M,'S2')
    assert len(t.sent)==1 and db.read().held


def test_no_budget_refresh_or_new_approval_after_restart(db):
    g=grant('S1','S2',max_counts=1)
    Stage(db,g,Replica()).run(M,'S1')
    reopened=Journal(db.root,CTX)
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        Stage(reopened,replace(g,max_counts=4),Replica()).run(M,'S2')
    with pytest.raises(Stop,match='REQUEST_LIMIT'):
        Stage(reopened,g,Replica()).run(M,'S2')
    assert len(reopened.read().calls)==1 and reopened.read().held


def test_crossing_into_next_day_does_not_reset_total(db):
    start=15*3600-30
    g=replace(grant('S2','S3'),not_before=1,expires=start+100,
              total_limit=maximum(M,2048,1024),daily_limit=maximum(M,2048,1024))
    Stage(db,g,Replica(),wall=lambda:start).run(M,'S2')
    t=Inspect()
    with pytest.raises(Stop,match='BUDGET'):
        Stage(db,g,t,wall=lambda:start+31).run(M,'S3')
    assert len(t.sent)==1


def test_commit_scope_change_before_send(db,monkeypatch):
    from ai_chem_agent import smoke
    def mutate(stage):
        if stage=='RESERVED':
            monkeypatch.setattr(smoke,'scope',lambda commit:dict(CTX,dataset='other'))
    t=Inspect()
    with pytest.raises(Stop,match='COUNT_BINDING'):
        Stage(db,grant('S2'),t,checkpoint=mutate).run(M,'S2')
    assert not t.sent and reconcile(db)['totals']['total_provider_requests']==0
