"""B4-B1. Drive the actual paid state machine up to an in-memory HTTPS peer only."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import http.client
from pathlib import Path
import socket
import sqlite3
import ssl
import threading

import pytest

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
from ai_chem_agent import (Stop, account, boundary_check as bench, operations as ops,
                           risk, s2, smoke_secret, transport)
from ai_chem_agent.security import create_private
from ai_chem_agent.smoke_policy import (CHECK_LANES, MODELS, S2_MATRIX, digest, generation_ceiling,
                                        scope, tariff)
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import Replica, wire

CTX = scope('a'*40)
TREE = 'b'*40
INSTALL = digest('private test installation')
SCRIPTS = Path(__file__).resolve().parents[2]/'scripts/windows'


@pytest.fixture(autouse=True)
def guard(monkeypatch):
    seen = []
    def forbidden(*a,**kw):
        seen.append(True)
        pytest.fail('external boundary')
    for obj,name in ((socket,'getaddrinfo'),(socket.socket,'connect'),(socket,'create_connection'),
                     (http.client.HTTPSConnection,'connect'),(smoke_secret,'_pipe'),
                     (smoke_secret,'_console'),(Replica,'send')):
        monkeypatch.setattr(obj,name,forbidden)
    yield
    assert not seen


@pytest.fixture
def factory(tmp_path):
    root = tmp_path/ops.ROOT
    create_private(root)
    def make(lane=CHECK_LANES[0]):
        create_private(root/lane)
        db = Journal(root/lane,CTX,create=True)
        io = bench.IsolatedIO(db,INSTALL,TREE)
        binding = ops.Binding(TREE,INSTALL,digest('owner'),digest('two receipts'),())
        return ops.Desk(db,lambda:binding,io)
    return make


@pytest.fixture
def desk(factory):
    return factory()


@pytest.fixture
def issued(desk):
    desk.review_release()
    desk.issue()
    return desk


def reopen(desk):
    return ops.Desk(Journal(desk.db.root,CTX),desk.local,desk.io)


@pytest.mark.parametrize('lane',CHECK_LANES)
def test_execution_and_replay(factory,lane,capsys):
    d = factory(lane)
    checks = []
    with bench.no_external_io():
        summary = bench.exercise(d.db,INSTALL,TREE,lambda:checks.append(d.db.read().installation))
    assert len(checks)>8 and summary==bench.summarize(reopen(d).db)
    r = s2.review(d.db)
    assert r['reservation_basis']=='ESTIMATED' and r['actual_api_requests']==0
    assert r['settlement']=='ISOLATED_HTTP'
    n = 8 if lane==CHECK_LANES[0] else 4
    assert len(r['requests'])==n and len(r['evaluation'])==n//2
    assert [x['model'] for x in r['requests']]==[m for m in MODELS for _ in range(2)][:n]
    assert r['evaluation'][MODELS[0]]['grounding']=='PASS'
    assert r['totals']['usage']['reasoning']==32*(n//2)
    if n==8:
        assert r['totals']['settled_nusd']==29836800
        assert [x['reserved_maximum_cost'] for x in r['requests'][1::2]]==list(risk.ESTIMATE)
    else:
        assert r['incident']=='OVER_LIMIT' and summary['last_difference']==5040000
    assert str(d.db.root).encode() not in canonical(r)
    assert not capsys.readouterr().out


def test_defaults_and_untrusted_self_report(desk):
    assert account.REVIEWED_SOURCES==()
    desk.io.sources = ()
    state = desk.status()
    assert state['default']=='STRICT' and state['strict_reason']=='BOUND_UNVERIFIED'
    assert set(state['blockers'])==set(ops.REQUIRED)|{'OFFLINE_RELEASE','PRICE_SCOPE_UNVERIFIED'}
    assert state['evidence']['account_fields']=='COMPATIBLE'
    assert not state['release_eligible']
    with pytest.raises(Stop,match='OFFLINE_RELEASE'):
        desk.issue()
    with pytest.raises(Stop,match='BOUND_UNVERIFIED'):
        generation_ceiling(tariff(MODELS[0],desk.now(),False),2048,False,desk.now())
    assert not desk.io.reads and not desk.io.sent


@pytest.mark.parametrize('part,key,bad',[
    ('account','organization',None),('account','project',None),('account','history','UNKNOWN'),
    ('account','project_scope','CLAIMED'),('account','credential_binding','prefix'),
    ('account','statement','INDEPENDENT_FIXTURE'),('account','installation',digest('other')),
    ('account','journal','new'),('account','limits',{}),('account','observed',True),
    ('account','expires',0),('price','terms',None),('price','tier','priority'),
    ('price','matrix','S1'),('price','cache','UNKNOWN'),('price','failure','UNKNOWN'),
    ('price','extras','UNKNOWN'),('price','models',[]),('price','endpoints',[]),
    ('price','price_version','new'),('price','rates','new'),('price','region','UNKNOWN')])
def test_invalid_scope_even_with_source(desk,part,key,bad):
    desk.review_release()
    io = desk.io
    io.form[part][key] = bad
    io.sources = (account.Source(digest(io.form['account']),digest(io.form['price']),io.realm),)
    reason = 'ACCOUNT_UNVERIFIED' if part=='account' else 'PRICE_SCOPE_UNVERIFIED'
    assert reason in desk.status()['blockers']
    with pytest.raises(Stop,match=reason):
        desk.issue()
    assert not io.sent and not io.reads


@pytest.mark.parametrize('field',('account','price','realm'))
def test_partial_provenance(desk,field):
    io = desk.io
    io.sources = (replace(io.sources[0],**{field:'missing'}),)
    facts = desk.status()['evidence']
    assert (facts['account']=='VERIFIED')==(field=='price')
    assert (facts['price']=='VERIFIED')==(field=='account')
    assert not facts['expires']


@pytest.mark.parametrize('field,bad',[('mode','ALERT'),('remaining_nusd',499999999),
                                      ('start',2**39),('end',0)])
def test_monthly_limit(desk,field,bad):
    a = desk.io.form['account']
    a['limits']['project'][field]=bad
    assert not account.limits_valid(a['limits'],a['observed'],a['expires'])


@pytest.mark.parametrize('index',range(6))
def test_all_six_independent_and_irreversible(desk,index):
    desk.review_release()
    prior = desk.io.ask
    evidence = []
    def ask(message):
        evidence.append(tuple(desk.status()['blockers']))
        return 'NO' if len(evidence)==index+1 else prior(message)
    desk.io.ask = ask
    with pytest.raises(Stop,match='CANCELLED'):
        desk.issue()
        desk.run()
    assert ops.REQUIRED[index] in evidence[-1]
    assert all(x not in evidence[-1] for x in ops.REQUIRED[:index])
    assert not desk.io.sent and not desk.io.reads
    with pytest.raises(Stop,match='REVOKED|RUN_CONSUMED'):
        reopen(desk).run()


def test_review_independent_and_receipt_bound(desk):
    binding = desk.local()
    desk.local = lambda:replace(binding,blockers=('INSTALLATION_RECEIPTS',))
    with pytest.raises(Stop,match='OFFLINE_RELEASE'):
        desk.review_release()
    desk.local = lambda:binding
    desk.io.release='REVIEW '+CTX['commit']
    with pytest.raises(Stop,match='OFFLINE_RELEASE'):
        desk.review_release()
    assert not desk.exists('release')


@pytest.mark.parametrize('field',('installation','owner','receipts','tree'))
def test_cross_installation(issued,field):
    d = reopen(issued)
    binding = d.local()
    d.local = lambda:replace(binding,**{field:'c'*len(getattr(binding,field))})
    with pytest.raises(Stop,match='OFFLINE_RELEASE'):
        d.run()
    assert not d.io.reads and not d.io.sent


@pytest.mark.parametrize('name',('release','issue','decision-1','decision-5'))
def test_corrupt_or_foreign(issued,name):
    issued.path(name).write_bytes(canonical(dict(operation='COUNT_ONLY',stage='S1')))
    with pytest.raises(Stop,match='APPROVAL_CHANGED'):
        reopen(issued).run()
    assert not issued.io.reads


def test_wrong_ledger_no_live_binding(issued,factory):
    other = factory(CHECK_LANES[1])
    with pytest.raises(Stop,match='MANAGED_SCOPE'):
        ops.Desk(other.db,issued.local,issued.io)
    g,_ = issued.read(5)
    with pytest.raises(Stop,match='INSTALLATION_CHANGED'):
        ops.verify_local(g,other.db,INSTALL,issued.local().owner,issued.local().receipts,issued.now())
    with pytest.raises(Stop,match='LIVE_DISABLED'):
        smoke_secret.S2Channel(g,issued.db,issued.confirm)
    with pytest.raises(Stop,match='PILOT_SCOPE'):
        replace(g,plan_digest='a'*64).verify(CTX,issued.now(),False)
    assert g.plan_digest==S2_MATRIX


@pytest.mark.parametrize('elapsed,code',[(900,'EXPIRED'),(899,'EXPIRED'),(-1,'CLOCK')])
def test_deadline(issued,elapsed,code):
    g,_ = issued.read(5)
    assert g.duration==900 and ops.expiry(g.expires)['kst'].endswith('+09:00')
    issued.io.epoch += elapsed
    with pytest.raises(Stop,match=code):
        reopen(issued).run()
    assert not issued.io.sent and not issued.io.reads


def test_earlier_terms(desk):
    d = desk.io
    d.form['price']['expires']=d.epoch+32
    d.sources=(replace(d.sources[0],price=digest(d.form['price'])),)
    desk.review_release()
    assert desk.issue().duration==32
    d.epoch+=2
    with pytest.raises(Stop,match='EXPIRED'):
        desk.run()
    assert not d.sent and not d.reads


@pytest.mark.parametrize('field',('total_limit','daily_limit','stage_limit','request_limit','model_limits'))
def test_budget_exact_nano_and_one_over(issued,field):
    g,_ = issued.read(5)
    model = MODELS[-1]
    amount = 204800000
    assert g.model_limits[-1]==360000000
    h = issued.db.read()
    def budget(x):
        v = g.model_limits[:-1]+(x,) if field=='model_limits' else x
        h.budget(replace(g,**{field:v}),model,'generation',amount,issued.now())
    budget(amount)
    with pytest.raises(Stop,match='BUDGET'):
        budget(amount-1)
    with pytest.raises(Stop,match='BUDGET'):
        h.budget(g,model,'generation',amount+1,issued.now())


def test_simultaneous_issue_and_consumption(desk):
    desk.review_release()
    def race(action):
        start = threading.Barrier(2)
        def worker():
            d = reopen(desk)
            start.wait()
            try:
                getattr(d,action)()
                return True
            except (Stop,FileExistsError):
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted([f.result() for f in [pool.submit(worker),pool.submit(worker)]])==[False,True]
    race('issue')
    race('run')
    assert len(desk.io.sent)==8 and desk.io.reads==1
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        reopen(desk).run()


def test_revocation_in_flight(issued):
    peer = issued.io.respond
    def respond(path,body):
        if path==transport.PATH:
            reopen(issued).revoke()
        return peer(path,body)
    issued.io.respond = respond
    with pytest.raises(Stop,match='REVOKED'):
        issued.run()
    assert len(issued.io.sent)==2
    assert s2.review(issued.db)['totals']['settled_nusd']==268800
    assert issued.db.read().calls[-1]['cost_status']=='SETTLED'


@pytest.mark.parametrize('point',('SENDING','BEFORE_SETTLE','RESERVED'))
def test_crash_recovery(issued,point):
    class Crash(BaseException):
        pass
    def checkpoint(label):
        if label==point and len(issued.db.read().calls)==2:
            raise Crash()
    with pytest.raises(Crash):
        issued.run(checkpoint)
    d = reopen(issued)
    t = s2.review(d.db)['totals']
    assert t['unresolved']==1 and t['exposure_nusd']==2560000
    assert t['unknown_exposure_nusd']==(0 if point=='RESERVED' else 2560000)
    issued.io.epoch += 86400
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        d.run()
    assert len(d.io.sent)==(2 if point=='BEFORE_SETTLE' else 1)


def test_ledger_corruption(issued):
    with sqlite3.connect(issued.db.path) as db:
        db.execute("UPDATE events SET seal='wrong'")
    with pytest.raises(Stop,match='CORRUPT'):
        reopen(issued)
    assert not issued.io.sent


@pytest.mark.parametrize('fault,reason',[(400,'BAD_REQUEST'),(401,'AUTH'),(403,'AUTH_FORBIDDEN'),
    (404,'NOT_FOUND'),(429,'RATE_LIMIT'),(500,'PROVIDER'),(302,'REDIRECT'),
    ('tls','CONNECTION'),('timeout','TIMEOUT'),('broken','BAD_JSON'),('usage','USAGE_UNKNOWN'),
    ('tier','INCOMPATIBLE'),('refusal','REFUSAL'),('incomplete','INCOMPLETE'),('tool','TOOL_CHOICE')])
def test_failures(issued,fault,reason,capsys):
    io = issued.io
    peer = io.respond
    def respond(path,body):
        status,raw = peer(path,body)
        if path==transport.COUNT:
            return status,raw
        if type(fault) is int:
            return fault,wire({'error':{'message':io.token}})
        if fault=='tls':
            raise ssl.SSLError(io.token)
        if fault=='timeout':
            raise TimeoutError(io.token)
        if fault=='broken':
            return status,b'{'
        data = loads(raw)
        if fault=='usage':
            del data['usage']
        if fault=='tier':
            data['service_tier']='priority'
        if fault=='incomplete':
            data['status']='incomplete'
        if fault=='refusal':
            data['output'][1]['content']=[dict(type='refusal',refusal=io.token)]
        if fault=='tool':
            data['output'][1]=dict(id='tool',type='function_call',call_id='unknown',
                                    name='untrusted',arguments='{}')
        return status,wire(data)
    io.respond = respond
    with pytest.raises(Stop,match=reason):
        issued.run()
    assert len(io.sent)==2
    r = s2.review(issued.db)
    assert r['disposition']=='HOLD' and not issued.db.read().tools
    if fault in ('refusal','incomplete','tool'):
        assert r['totals']['settled_nusd']==268800
    else:
        assert r['totals']['unknown_exposure_nusd']==2560000
    assert io.token.encode() not in canonical(r)+issued.db.path.read_bytes()
    assert io.token not in str(capsys.readouterr())


@pytest.mark.parametrize('before',('revoked','credential','tariff','issuer'))
def test_last_gate(issued,before):
    def credential():
        if before=='revoked':
            issued.revoke()
        if before=='tariff':
            issued.io.form['price']['rates']=digest('changed')
        if before=='issuer':
            issued.io.sources=()
        return 'X'*30 if before=='credential' else issued.io.token
    issued.io.credential = credential
    with pytest.raises(Stop,match='CREDENTIAL_SCOPE|REVOKED|ACCOUNT_UNVERIFIED'):
        issued.run()
    assert not issued.io.sent


def test_windows_surface(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import agent
    ps = (SCRIPTS/'Invoke-B4B1Offline.ps1').read_text('ascii')
    assert agent.B1_BASE==ops.BASE and set(ops.ACTIONS)<=set(agent.ACTIONS)
    assert all(w not in ps for w in (*ops.ACTIONS,'S2Run','-Lane live','Remove-Item'))
    assert all(w in ps for w in ('AI-Chem-B4-A-src','S2BoundaryCheck','PERSISTENCE_PASS',
                                'INDEPENDENT_RUN','boundary-over','5040000','$LASTEXITCODE'))
    assert ps.index('Final comparison')<ps.index('Offline acceptance complete')
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')


def test_rollback_in_same_session(issued):
    issued.io.epoch += 40
    assert issued.status()['decisions']==5
    issued.io.epoch -= 1
    with pytest.raises(Stop,match='CLOCK'):
        issued.run()
    assert not issued.io.sent


def test_free_count_revocation(issued):
    def stop(point):
        if point=='SETTLED':
            issued.revoke()
    with pytest.raises(Stop,match='REVOKED'):
        issued.run(stop)
    assert len(issued.io.sent)==len(issued.db.read().calls)==1
    assert s2.review(issued.db)['totals']['exposure_nusd']==0


def test_real_branch_rejects_isolated_anchors(desk):
    f,s = desk.io.evidence(None)
    report = account.inspect(f,s,'WINDOWS',INSTALL,desk.db.read().installation,desk.now())
    assert report['account']==report['price']=='UNKNOWN'
    assert report['expires'] is None
    with pytest.raises(Stop,match='MANAGED_SCOPE'):
        ops.Desk(desk.db,desk.local,ops.LocalIO())


def test_repeated_response_does_not_release_exposure(issued):
    io = issued.io
    peer = io.respond
    def response(path,body):
        status,raw = peer(path,body)
        if path==transport.PATH:
            data = loads(raw)
            data['id']='resp_duplicated'
            raw = wire(data)
        return status,raw
    io.respond = response
    with pytest.raises(Stop,match='REPLAY'):
        issued.run()
    r = s2.review(issued.db)
    assert len(io.sent)==4 and r['totals']['unknown_exposure_nusd']==25600000
    assert r['totals']['settled_nusd']==268800


def test_real_sql_transaction_failure(issued,monkeypatch):
    original = issued.db.append
    def crash(db,event):
        original(db,event)
        if event['event']=='RESULT' and event['seq']==2:
            raise sqlite3.OperationalError('interrupted commit')
    monkeypatch.setattr(issued.db,'append',crash)
    with pytest.raises(Stop,match='CONNECTOR'):
        issued.run()
    report = s2.review(reopen(issued).db)
    assert report['totals']['unknown_exposure_nusd']==2560000
    assert report['totals']['settled_nusd']==0 and len(issued.io.sent)==2


def test_stale_matrix_and_corrupt_limits(issued):
    g,_ = issued.read(5)
    for bad in (replace(g,stages=('S1',)),replace(g,operation='COUNT_ONLY'),
                replace(g,max_counts=5),replace(g,input_limit=8191),
                replace(g,model_limits=(*g.model_limits[:-1],204799999))):
        with pytest.raises(Stop):
            bad.verify(CTX,issued.now(),False)
    assert not issued.io.sent


def test_evidence_recheck_and_no_automatic_strict_fallback(issued):
    assert issued.status()['blockers']==['FINAL_CONFIRMATION_REQUIRED']
    issued.io.form['price']['tier']='priority'
    with pytest.raises(Stop,match='PRICE_SCOPE_UNVERIFIED'):
        issued.run()
    assert not issued.io.sent and not issued.io.reads


def test_nonce_reuse_and_durable_expiry(issued):
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        reopen(issued).issue()
    issued.io.epoch+=900
    with pytest.raises(Stop,match='EXPIRED'):
        reopen(issued).read(5)
    assert not issued.io.sent


def test_no_time_freeze(issued):
    frozen = issued.now()
    issued.io.monotonic = lambda:frozen+4
    with pytest.raises(Stop,match='CLOCK'):
        issued.run()
    assert not issued.io.sent


def test_response_http_failure_with_attributable_charge(issued):
    io = issued.io
    normal = io.respond
    def respond(path,body):
        status,raw = normal(path,body)
        if path==transport.PATH:
            data = loads(raw)
            data.update(status='failed',error={'code':'server_error'},output=[])
            return 500,wire(data)
        return status,raw
    io.respond = respond
    with pytest.raises(Stop,match='PROVIDER'):
        issued.run()
    r = s2.review(issued.db)
    assert r['disposition']=='HOLD' and r['totals']['settled_nusd']==268800
    assert len(io.sent)==2 and r['totals']['unresolved']==0
