"""Fixed synthetic G4 pairs in disposable ledgers. No credentials, DNS or network."""
from dataclasses import replace
import http.client
import multiprocessing
import socket

import pytest

from ai_chem_agent import Stop, s2, smoke_secret, smoke_policy as policy, smoke_wire
from ai_chem_agent.profiles import MODELS
from ai_chem_agent.security import create_private
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import Replica, wire
from ai_chem_agent.transport import COUNT, PATH, Reply
from ai_chem_input.config import loads

CTX = policy.scope('1'*40)
NOW = 1798330000
INSTALL = 'c'*64
PIN = '266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e'


@pytest.fixture(autouse=True)
def no_io(monkeypatch):
    def deny(*a,**kw):
        pytest.fail('unexpected I/O')
    for obj,attr in ((socket,'getaddrinfo'),(socket,'create_connection'),
                     (http.client.HTTPSConnection,'connect'),(smoke_secret,'_console'),
                     (smoke_secret,'_pipe')):
        monkeypatch.setattr(obj,attr,deny)


@pytest.fixture
def db(tmp_path):
    create_private(tmp_path/'s2-offline')
    return Journal(tmp_path/'s2-offline',CTX,True)


class Recording(Replica):
    def __init__(self,fault=None,at=2):
        self.calls = []
        self.fault,self.at = fault,at

    def send(self,path,raw,seconds,cancelled):
        body = loads(raw)
        self.calls.append((body['model'],path))
        assert not body['tools'] and body['tool_choice']=='none'
        reply = super().send(path,raw,seconds,cancelled)
        if not self.fault or len(self.calls)!=self.at:
            return reply
        if type(self.fault) is int:
            return Reply(self.fault,b'{"error":{"message":"PRIVATE_CANARY"}}','bad')
        if isinstance(self.fault,BaseException):
            raise self.fault
        if self.fault=='bad':
            return replace(reply,raw=b'{"broken":')
        data = loads(reply.raw)
        self.fault(data)
        return replace(reply,raw=wire(data))


def run(db,client=None,g=None,**kw):
    kw.setdefault('wall',lambda:NOW)
    return s2.execute(db,INSTALL,g or s2.fixture(db,INSTALL,NOW),client or Recording(),**kw)


def test_matrix_and_rehearsal(db):
    p = s2.plan(CTX)
    assert p['matrix']==PIN==policy.digest(p['requests'])!=p['s1']
    assert [(r['seq'],r['stage'],r['case'],r['turn'],r['category']) for r in p['requests']]==[
        (n,'S2','G4',1,'count' if n%2 else 'generation') for n in range(1,9)]
    assert [r['bytes'] for r in p['requests']]==[2549,2689,2552,2692,2550,2690,2552,2692]
    assert p['counts']==p['generations']==4 and p['tools']==0 and p['s2_budget_nusd'] is None
    assert p['remaining_after_success']==dict(counts=48,generations=48)
    tape = Recording()
    g = s2.fixture(db,INSTALL,NOW)
    result = run(db,tape,g)
    assert tape.calls==[(m,p) for m in MODELS for p in (COUNT,PATH)]
    assert result==s2.review(db) and result['disposition']=='COMPLETE'
    t = result['totals']
    assert t['token_count_requests']==t['generation_requests']==4
    assert t['unresolved']==result['duplicate_attempts']==0
    amounts = [2048*i+128*o for i,o in ((100,500),(1000,5000),(2000,10000),(8000,40000))]
    assert t['settled_nusd']==sum(amounts)==29836800
    assert [result['models'][m]['settled_nusd'] for m in MODELS]==amounts
    assert all(r['tools']==0 for r in result['models'].values())
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        run(db,tape,g)
    assert len(tape.calls)==8 and s2.review(db)==result


@pytest.mark.parametrize('key,total,full',[
    ('C',60823900,790710700),('F',147763200,1920921600),('G',284160000,3694080000),
    ('I',170496000,2216448000),('J',26022748000,338295724000)])
def test_s2_scenarios(key,total,full):
    s = s2.plan(CTX)['scenarios'][key]
    assert s['classification']=='ESTIMATED' and s['s2_nusd']==total and s['campaign_nusd']==full
    assert sum(r['ordinary_nusd']+r['output_nusd']+r['write_extra_nusd']
               for r in s['models'].values())==total


@pytest.mark.parametrize('field',['request_limit','stage_limit','daily_limit','total_limit','model_limits'])
@pytest.mark.parametrize('minus',[0,1])
def test_budget_before_even_free_count(db,field,minus):
    g = s2.fixture(db,INSTALL,NOW)
    cap = getattr(g,field)
    value = (cap[0]-minus,*cap[1:]) if field=='model_limits' else cap-minus
    g = replace(g,**{field:value})
    tape = Recording()
    if minus:
        with pytest.raises(Stop,match='BUDGET'):
            run(db,tape,g)
        assert not db.read().steps and not tape.calls
    else:
        assert run(db,tape,g)['disposition']=='COMPLETE'


@pytest.mark.parametrize('change',[
    dict(installation='1'*64),dict(journal_id='2'*32),dict(commit='2'*40),
    dict(contract='3'*64),dict(models=MODELS[::-1]),dict(operation='COUNT_ONLY'),
    dict(stages=('S3',)),dict(input_limit=8191),dict(output_limit=1023),
    dict(endpoints=policy.ENDPOINTS[::-1]),dict(tier='priority'),dict(plan_digest=policy.COUNT_MATRIX),
    dict(tariffs_digest='0'*64),dict(max_generations=5),dict(max_counts=5),dict(max_requests=9),
    dict(initial_tip='0'*64),dict(mode='API_SYNTHETIC'),dict(expires=NOW)])
def test_invalid_grants_never_send(db,change):
    tape = Recording()
    with pytest.raises(Stop):
        run(db,tape,replace(s2.fixture(db,INSTALL,NOW),**change))
    assert not tape.calls and not db.read().steps


@pytest.mark.parametrize('status',[400,401,403,404,429,500,302,307,'bad',
                                   TimeoutError('PRIVATE_CANARY'),ConnectionError('PRIVATE_CANARY')])
def test_second_model_halts_batch(db,status):
    tape = Recording(status,4)
    with pytest.raises(Stop) as err:
        run(db,tape)
    result = s2.review(db)
    assert result['disposition']=='HOLD' and len(tape.calls)==4
    assert list(result['models'])==list(MODELS[:2])
    assert result['totals']['unknown_exposure_nusd']==10240000
    assert result['totals']['unresolved']==1 and not result['automatic_retry']
    assert 'PRIVATE_CANARY' not in str(err.value)+str(result)
    assert b'PRIVATE_CANARY' not in db.path.read_bytes()


@pytest.mark.parametrize('mutate,status',[
    (lambda d:d.pop('usage'),'USAGE_UNKNOWN'),
    (lambda d:d['usage']['output_tokens_details'].update(reasoning_tokens=129),'USAGE_UNKNOWN'),
    (lambda d:d['usage']['input_tokens_details'].update(cached_tokens=2049),'USAGE_UNKNOWN'),
    (lambda d:d.update(tool_usage={'paid':1}),'USAGE_UNKNOWN'),
    (lambda d:d.update(service_tier='priority'),'USAGE_UNKNOWN'),
    (lambda d:d.update(model=MODELS[1]),'USAGE_UNKNOWN'),
    (lambda d:d.update(status='incomplete',incomplete_details={'reason':'max_output_tokens'}),'SETTLED'),
    (lambda d:d['output'][1].update(content=[{'type':'refusal'}]),'SETTLED'),
    (lambda d:d['output'][1]['content'][0].update(text='{}'),'SETTLED'),
    (lambda d:d['output'][1].update(type='function_call',call_id='call',name='wrong',arguments='{}'),'SETTLED'),
    (lambda d:d['usage'].update(output_tokens=2048,total_tokens=4096),'OVER_LIMIT')])
def test_usage_not_scientific_success(db,mutate,status):
    tape = Recording(mutate)
    with pytest.raises(Stop):
        run(db,tape)
    r = s2.review(db)
    assert len(tape.calls)==2 and not db.read().tools and r['disposition']=='HOLD'
    assert r['requests'][-1]['cost_status']==status
    t = r['totals']
    if status=='SETTLED':
        assert t['settled_nusd']==268800 and not t['unresolved']
    elif status=='OVER_LIMIT':
        assert t['over_limit_observed_nusd']==1228800 and t['over_limit']==1
    else:
        assert t['unknown_exposure_nusd']==1024000 and t['unresolved']==1


@pytest.mark.parametrize('point,n,unsettled',[
    ('BEFORE_RESERVE',1,0),('RESERVED',1,1),('SENDING',1,1),('RECEIVED',2,1),
    ('BEFORE_SETTLE',2,1),('SETTLED',2,0),('MODEL_COMPLETE',2,0)])
def test_process_loss_no_restart(db,point,n,unsettled):
    tape = Recording()
    g = s2.fixture(db,INSTALL,NOW)
    def crash(event):
        if event==point and (point=='MODEL_COMPLETE' or len(db.read().calls)>=
                             (1 if point=='BEFORE_RESERVE' else 2)):
            raise SystemExit
    with pytest.raises(SystemExit):
        run(db,tape,g,checkpoint=crash)
    reopened = Journal(db.root,CTX)
    first = s2.review(reopened)
    assert first['disposition']=='HOLD' and first['totals']['unresolved']==unsettled
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        run(reopened,tape,g)
    assert len(tape.calls)==n and first==s2.review(reopened)


def test_transaction_interrupted(db,monkeypatch):
    original = db.append
    def abort(conn,event):
        original(conn,event)
        if event['event']=='RESULT' and event['seq']==2:
            raise SystemExit
    monkeypatch.setattr(db,'append',abort)
    with pytest.raises(SystemExit):
        run(db)
    h = s2.review(Journal(db.root,CTX))
    assert h['totals']['unknown_exposure_nusd']==1024000 and h['totals']['settled_nusd']==0


@pytest.mark.parametrize('what',['day','expiry','input','receipt','duplicate'])
def test_recheck_between_calls(db,monkeypatch,what):
    start = (NOW//86400+1)*86400-9*3600-2
    now = [start]
    tape = Recording()
    g = s2.fixture(db,INSTALL,start)
    def change(event):
        if event=='RESERVED' and len(tape.calls)==1:
            if what=='day':
                now[0]+=3
            if what=='expiry':
                now[0]+=900
        if event=='SETTLED' and len(tape.calls)==1 and what=='input':
            orig = smoke_wire.Question.current
            def different(q):
                pair = orig(q)
                return replace(pair,create=pair.create+b' ')
            monkeypatch.setattr(smoke_wire.Question,'current',different)
    if what=='receipt':
        original = smoke_wire.count_receipt
        def forged(*a,**kw):
            return dict(original(*a,**kw),request='a'*64)
        monkeypatch.setattr('ai_chem_agent.smoke.count_receipt',forged)
    if what=='duplicate':
        send = tape.send
        tape.send = lambda *args:replace(send(*args),request_id='same')
    with pytest.raises(Stop):
        run(db,tape,g,wall=lambda:now[0],checkpoint=change)
    assert len(tape.calls)==(2 if what=='duplicate' else 1)
    assert db.read().held


def compete(root,g,start,result):
    db = Journal(root,CTX)
    start.wait(15)
    try:
        result.put(run(db,g=g)['disposition'])
    except Stop as exc:
        result.put(str(exc))


def test_two_processes_only_one_campaign(db):
    ctx = multiprocessing.get_context('spawn')
    start, result = ctx.Event(),ctx.Queue()
    g = s2.fixture(db,INSTALL,NOW)
    jobs = [ctx.Process(target=compete,args=(db.root,g,start,result)) for _ in range(2)]
    for job in jobs:
        job.start()
    start.set()
    for job in jobs:
        job.join(30)
        assert job.exitcode==0
    assert sorted(result.get(timeout=2) for _ in jobs)==['CAMPAIGN_HELD','COMPLETE']
    assert s2.review(db)['totals']['total_provider_requests']==8


@pytest.mark.parametrize('field',['tools','input','reasoning','instructions','text'])
def test_payload_change_invalidates_pin(db,monkeypatch,field):
    original = smoke_wire.Question.current
    def changed(q):
        pair = original(q)
        d = loads(pair.create)
        d[field] = [{'type':'web_search'}] if field=='tools' else 'different'
        return replace(pair,create=wire(d),count=wire({k:d[k] for k in smoke_wire.COUNT_FIELDS}))
    monkeypatch.setattr(smoke_wire.Question,'current',changed)
    tape = Recording()
    with pytest.raises(Stop):
        run(db,tape)
    assert tape.calls==[]


def test_changed_rates_rejected_before_count(db,monkeypatch):
    from ai_chem_agent import profiles
    g = s2.fixture(db,INSTALL,NOW)
    monkeypatch.setitem(profiles._RATES,MODELS[0],profiles._RATES[MODELS[1]])
    tape = Recording()
    with pytest.raises(Stop,match='PRICE'):
        run(db,tape,g)
    assert not tape.calls


def test_broken_count_cannot_unlock_generation(db):
    tape = Recording(lambda d:d.update(input_tokens=8193),1)
    with pytest.raises(Stop,match='COUNT_RESPONSE'):
        run(db,tape)
    result = s2.review(db)
    assert result['totals']['generation_requests']==0 and result['totals']['unresolved']==1


def test_day_transition_retains_exposure(db):
    start = (NOW//86400+1)*86400-9*3600-2
    clock = [start]
    def change(event):
        if event=='MODEL_COMPLETE':
            clock[0] = start+3
    result = run(db,g=s2.fixture(db,INSTALL,start),wall=lambda:clock[0],checkpoint=change)
    assert result['totals']['settled_nusd']==29836800 and result['totals']['unresolved']==0


def test_day_rollover_never_releases_unknown(db):
    with pytest.raises(Stop,match='TIMEOUT'):
        run(db,Recording(TimeoutError()))
    before = s2.review(db)
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        s2.fixture(db,INSTALL,NOW+86400)
    assert before==s2.review(db) and before['requests'][-1]['accounting']=='UNKNOWN_EXPOSURE'


@pytest.mark.parametrize('replace_path',[False,True])
def test_rollback_sidecar_race_before_lock(db,monkeypatch,replace_path):
    from ai_chem_agent import smoke_store
    sidecar = db.path.with_name(db.path.name+'-journal')
    sidecar.touch(mode=0o600)
    verify = smoke_store.verify
    seen = []
    def raced(path,**kw):
        if path==sidecar and not seen:
            seen.append(True)
            path.unlink()
            if replace_path:
                sidecar.touch(mode=0o600)
            raise FileNotFoundError
        if path==db.path:
            seen_db.append(True)
        return verify(path,**kw)
    seen_db = []
    monkeypatch.setattr(smoke_store,'verify',raced)
    if replace_path:
        with pytest.raises(FileNotFoundError):
            db.read()
    else:
        assert not db.read().steps and len(seen_db)>=3
    assert seen


def test_unsafe_rollback_journal_blocks(db):
    sidecar = db.path.with_name(db.path.name+'-journal')
    sidecar.touch(mode=0o600)
    sidecar.chmod(0o666)
    with pytest.raises(Stop,match='PRIVATE'):
        db.read()
