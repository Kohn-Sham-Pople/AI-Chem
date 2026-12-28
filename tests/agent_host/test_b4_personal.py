"""B4-B2. Operator answers, private records and real G4 state transitions, no external ports."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import threading

import pytest

from ai_chem_agent import (Stop, account, boundary_check as bench, operations as ops, personal,
                           risk, s2, smoke_secret)
from ai_chem_agent.security import create_private
from ai_chem_agent.smoke_policy import PERSONAL_LANES, digest, scope
from ai_chem_agent.smoke_store import Journal
from ai_chem_input.provenance import canonical

CTX = scope('5'*40)
TREE = '6'*40
INSTALL = digest('private offline fixture')
SCRIPTS = Path(__file__).resolve().parents[2]/'scripts/windows'


@pytest.fixture
def desk(tmp_path,monkeypatch,request):
    root = tmp_path/ops.ROOT
    lane = getattr(request,'param',PERSONAL_LANES[0])
    create_private(root)
    create_private(root/lane)
    db = Journal(root/lane,CTX,create=True)
    io = bench.IsolatedIO(db,INSTALL,TREE)
    b = ops.Binding(TREE,INSTALL,digest('private owner'),digest('history'),())
    def forbidden(*args,**kw):
        pytest.fail('unexpected worker or credential access')
    for name in ('_pipe','_console'):
        monkeypatch.setattr(smoke_secret,name,forbidden)
    with bench.no_external_io():
        yield ops.Desk(db,lambda:b,io,operator=True)


def reopen(d):
    return ops.Desk(Journal(d.db.root,CTX),d.local,d.io,operator=True)


@pytest.fixture
def recorded(desk):
    assert personal.interview(desk,store=True)['eligible']
    assert not desk.exists('issue') and not desk.exists('consumed') and not desk.db.read().steps
    return desk


@pytest.fixture
def issued(recorded):
    recorded.review_release()
    g = recorded.issue()
    assert g.duration==900 and g.policy_id==personal.ID
    assert recorded.status()['blockers']==['FINAL_CONFIRMATION_REQUIRED']
    return recorded


def test_preview_does_not_create_authority(desk):
    before = list(desk.state.iterdir()),desk.db.read().tip
    s = desk.status()
    assert s['strict_reason']=='BOUND_UNVERIFIED' and s['default']=='STRICT'
    assert set(s['blockers'])==set(ops.REQUIRED)|{'OFFLINE_RELEASE','PRICE_SCOPE_UNVERIFIED'}
    assert all(s['evidence']['fields'][k]['needed'] for k in personal.QUESTIONS)
    desk.io.terms = ()
    observed = personal.interview(desk)
    assert observed['record']=='DRAFT' and not observed['eligible'] and observed['account_eligible']
    assert observed['fields']['project']['source']=='OPERATOR_ATTESTED'
    assert observed['fields']['rates']['source']=='INDEPENDENTLY_VERIFIED'
    assert observed['fields']['failure']['source']==observed['key_attribution']=='UNKNOWN'
    assert len(desk.io.prompts)==len(personal.QUESTIONS)
    assert all('모름' in m and '취소' in m and '+09:00' in m for m in desk.io.prompts)
    assert before==(list(desk.state.iterdir()),desk.db.read().tip)
    assert not desk.io.sent and not desk.io.reads


def test_empty_provenance_no_fallback(desk):
    assert not account.REVIEWED_SOURCES and not personal.REVIEWED_TERMS
    assert account.inspect(account.template(),(),'WINDOWS',INSTALL,'x',desk.now())['account']=='UNKNOWN'
    hypothetical = desk.io.terms
    desk.io.terms = ()
    facts = personal.interview(desk,store=True)
    assert facts['account_eligible'] and facts['price']=='UNKNOWN'
    assert not facts['eligible'] and not facts['expires']
    desk.review_release()
    with pytest.raises(Stop,match='PRICE_SCOPE_UNVERIFIED'):
        desk.issue()
    assert not desk.exists('issue')
    record = personal.current(desk)[2]
    release = dict(desk.context()[2],realm='WINDOWS')
    _,r = personal.assess(record,release,desk.now(),hypothetical)
    assert not r['account_eligible'] and not r['price_eligible']
    with pytest.raises(Stop,match='MANAGED_SCOPE'):
        ops.Desk(desk.db,desk.local,desk.io)
    with pytest.raises(Stop,match='MANAGED_SCOPE'):
        ops.Desk(desk.db,desk.local,ops.LocalIO(),operator=True)


@pytest.mark.parametrize('field,value',[
    ('project_scope','DEFAULT'),('history','UNKNOWN'),('access','?'),('region','LOCAL'),
    ('plan','FEDRAMP'),('key_label','?'),('organization','?'),('project','?'),
    ('project_limit','ALERT 202612010900 202701010900 5'),('project_limit','NO_LIMIT'),
    ('project_limit','ENFORCED 202612010900 202701010900 0.499999999'),
    ('organization_limit','ENFORCED 202612010900 202612310900 0.10'),
    ('key_limit','ENFORCED 202611010900 202612010900 1')])
def test_unsupported_or_missing(desk,field,value):
    desk.io.answers[field] = value
    facts = personal.interview(desk)
    assert not facts['fields'][field]['eligible'] and facts['fields'][field]['reason']
    if field=='access':
        assert facts['price_eligible'] and not facts['account_eligible']
    with pytest.raises(Stop,match='ACCOUNT_UNVERIFIED'):
        personal.interview(desk,store=True)
    assert personal.current(desk)[0]==0


@pytest.mark.parametrize('field,value',[('key_label','sk-'+'x'*22),('project','proj_fake\r\n'),
    ('organization','org_test/'),('key_limit','ENFORCED 202612010900 202701010900 1e9')])
def test_not_free_text(field,value):
    with pytest.raises(Stop,match='FORMAT'):
        personal.parse(field,value)


@pytest.mark.parametrize('answer',('','!'))
def test_interview_cancel(desk,answer):
    desk.io.answers['organization'] = answer
    with pytest.raises(Stop,match='CANCELLED'):
        personal.interview(desk,store=True)
    assert not list(desk.state.glob('s2-*'))


@pytest.mark.parametrize('field',('failure','extras','cache','realm','target','source','scope','expires'))
def test_independent_terms_required(recorded,field):
    d = recorded
    d.io.terms = (replace(d.io.terms[0],**{field:d.now() if field=='expires' else 'invalid'}),)
    d.review_release()
    with pytest.raises(Stop,match='PRICE_SCOPE_UNVERIFIED'):
        d.issue()
    assert not d.exists('issue') and not d.io.reads


def test_separate_timer_refresh_and_expiry(recorded):
    d = recorded
    d.io.epoch += 1800
    d.io.answers['history'] = 'ONLY_RECONCILED_FREE_S1'
    assert personal.interview(d,store=True)['record']=='RECORDED'
    assert personal.current(d)[0]==2
    d.review_release()
    d.io.epoch += 3568
    assert d.issue().duration==32
    d.io.epoch += 2
    with pytest.raises(Stop,match='EXPIRED'):
        reopen(d).run()
    assert not d.io.sent


def test_stale_or_tampered_observation(recorded):
    d = recorded
    d.io.epoch+=3600
    assert d.status()['evidence']['record']=='EXPIRED'
    d.path('observation-1').write_bytes(canonical(dict(body={},seal='bad')))
    with pytest.raises(Stop,match='APPROVAL_CHANGED'):
        reopen(d).status()


@pytest.mark.parametrize('change',('installation','tree','owner','receipts','time','price','withdraw','limit'))
def test_invalidated_before_run(issued,change):
    d = reopen(issued)
    if change=='time':
        d.io.epoch-=1
    elif change=='price':
        d.io.terms = (replace(d.io.terms[0],source=digest('replacement')),)
    elif change=='withdraw':
        personal.withdraw(d)
    elif change=='limit':
        record = personal.current(d)[2]
        record['values']['project_limit']['remaining_nusd']+=1
        ops.save(d.path('observation-2'),dict(previous=personal.current(d)[1],record=record,at=d.now()))
    else:
        binding = d.local()
        d.local = lambda:replace(binding,**{change:'c'*len(getattr(binding,change))})
    with pytest.raises(Stop,match='CLOCK|APPROVAL_CHANGED|ACCOUNT_UNVERIFIED|OFFLINE_RELEASE'):
        d.run()
    assert not d.io.reads and not d.io.sent


@pytest.mark.parametrize('target',personal.TARGET)
def test_reenter_target_before_secret(issued,target):
    issued.io.answers[target]+='2'
    with pytest.raises(Stop,match='CREDENTIAL_SCOPE'):
        issued.run()
    assert not issued.io.reads and not issued.io.sent and issued.exists('consumed')


@pytest.mark.parametrize('desk',PERSONAL_LANES,indirect=True)
def test_full_operator_boundary(desk):
    d = desk
    lane = d.db.root.name
    report = bench.exercise(d.db,INSTALL,TREE,lambda:None)
    assert report==bench.summarize(reopen(d).db)==ops.read_record(d.state/'check-seal')
    assert report['hypothetical_terms'] and report['account_source']=='OPERATOR_ATTESTED'
    assert report['actual_api_requests']==0 and report['transport']=='MEMORY_ONLY'
    r = s2.review(d.db)
    t = r['totals']
    assert r['settlement']=='ISOLATED_HTTP'
    assert [x['model'] for x in r['requests']]==[m for m in bench.MODELS for _ in range(2)][:len(r['requests'])]
    if lane=='personal-check':
        assert t['generation_requests']==t['token_count_requests']==4 and not t['unresolved']
        assert t['reserved_nusd']==sum(risk.ESTIMATE)==284160000 and t['settled_nusd']==29836800
        assert r['disposition']=='COMPLETE'
    elif lane=='personal-over':
        assert t['total_provider_requests']==4 and r['disposition']=='HOLD'
        last = r['requests'][-1]
        assert (last['reserved_maximum_cost'],last['actual_usage_cost'],last['settlement_difference'])==(
            25600000,30640000,5040000)
    else:
        assert t['total_provider_requests']==2 and t['unknown_exposure_nusd']==2560000
        assert r['disposition']=='HOLD' and t['unresolved']==1
    stored = d.db.path.read_bytes()+canonical(r)+b''.join(x.read_bytes() for x in d.state.glob('s2-*'))
    for name in personal.TARGET:
        assert d.io.answers[name].encode() not in stored
    assert str(d.state).encode() not in stored
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        reopen(d).run()


@pytest.mark.parametrize('point',('SENDING','CREDENTIAL','TIMEOUT','CANCEL','RESTART'))
def test_stops_after_reserve(issued,point):
    class ProcessLoss(BaseException):
        pass
    io = issued.io
    if point=='CREDENTIAL':
        def read():
            personal.withdraw(issued)
            return io.token
        io.credential = read
    if point=='TIMEOUT':
        peer = io.respond
        def respond(path,body):
            if path==bench.transport.PATH:
                raise TimeoutError
            return peer(path,body)
        io.respond = respond
    def checkpoint(phase):
        if phase=='SENDING' and len(issued.db.read().calls)==2:
            if point=='SENDING':
                reopen(issued).revoke()
            if point=='CANCEL':
                raise KeyboardInterrupt()
            if point=='RESTART':
                raise ProcessLoss()
    if point=='RESTART':
        with pytest.raises(ProcessLoss):
            issued.run(checkpoint)
        assert reopen(issued).db.read().steps[-1]['status']=='INTERRUPTED_OR_RUNNING'
    else:
        reason = dict(SENDING='REVOKED',CREDENTIAL='ACCOUNT_UNVERIFIED',TIMEOUT='TIMEOUT',CANCEL='CANCELLED')
        with pytest.raises(Stop,match=reason[point]):
            issued.run(checkpoint)
    if point!='CREDENTIAL':
        assert s2.review(reopen(issued).db)['totals']['unknown_exposure_nusd']==2560000
    assert len(io.sent)==dict(RESTART=1,CANCEL=1,SENDING=1,CREDENTIAL=0,TIMEOUT=2)[point]
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        reopen(issued).run()


def test_concurrent_final_cancel(issued):
    original = issued.io.ask
    seen = []
    def ask(message):
        if message.startswith(risk.DECISIONS[5]):
            seen.append(message)
            return 'NO'
        return original(message)
    issued.io.ask = ask
    start = threading.Barrier(2)
    def worker():
        d = reopen(issued)
        start.wait()
        try:
            d.run()
        except FileExistsError:
            return 'RUN_CONSUMED'
        except Stop as exc:
            return str(exc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(f.result() for f in [pool.submit(worker),pool.submit(worker)])==['CANCELLED','RUN_CONSUMED']
    assert len(seen)==1 and not issued.io.reads and not issued.io.sent
    for m in issued.io.prompts[-8:-3]:
        assert personal.ID in m and personal.WARNING in m


def test_windows_compatibility(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import agent
    from ai_chem_agent.smoke_policy import scope
    ctx = scope(ops.PARENT)
    ctx.update(policy='ei-c2-b4-b1-1',code='b702af16498678cd28615ab808dc4d08ec79b4cb06bd135cbd1fc0f35afc8316')
    assert digest(ctx)=='0fd560f181a8ccf4d55abe969acc81021a856d764261b3cdc46d9a990866d099'
    assert agent.B2_BASE==ops.PARENT
    ps = (SCRIPTS/'Invoke-B4B2Offline.ps1').read_text('ascii')
    for action in ('S2AccountCheck','S2BoundaryCheck','S2History','PersistenceVerify','S2Reconcile'):
        assert action in ps and action in agent.ACTIONS
    assert all(w not in ps for w in (*ops.ACTIONS,'S2Run','S2AccountRecord','-Lane live','Remove-Item'))
    assert all(w in ps for w in (*PERSONAL_LANES,'AI-Chem-B4-B1-src','INDEPENDENT_RUN','5040000','2560000'))
    assert ps.index('Final comparison')<ps.index('Offline acceptance complete')
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')


@pytest.mark.parametrize('extension',('.md','.json'))
def test_policy_pair_is_immutable_on_windows(tmp_path,monkeypatch,extension):
    base = tmp_path/'policy'
    for suffix in ('.md','.json'):
        raw = personal.BASE.with_suffix(suffix).read_bytes()
        assert b'\r' not in raw
        base.with_suffix(suffix).write_bytes(raw)
    monkeypatch.setattr(personal,'BASE',base)
    p = personal.policy()
    assert p['candidate_nusd']==risk.policy()['candidate_nusd'] and not p['active']
    path = base.with_suffix(extension)
    path.write_bytes(path.read_bytes().replace(b'PROPOSED',b'CHANGED'))
    with pytest.raises(Stop,match='ADDENDUM_CHANGED'):
        personal.policy()


def test_local_verification_requires_current_desk(issued):
    d = issued
    g,_ = d.read(5)
    b = d.local()
    args = (g,d.db,b.installation,b.owner,b.receipts,d.now())
    with pytest.raises(Stop,match='MANAGED_SCOPE'):
        ops.verify_local(*args)
    personal.withdraw(d)
    with pytest.raises(Stop,match='ACCOUNT_UNVERIFIED'):
        ops.verify_local(*args,desk=d)
    assert not d.io.sent and not d.io.reads


def test_withdraw_after_permit_before_send(issued,monkeypatch):
    permit = smoke_secret.S2Channel.permit
    def withdraw(channel,*args):
        permit(channel,*args)
        personal.withdraw(issued)
    monkeypatch.setattr(smoke_secret.S2Channel,'permit',withdraw)
    with pytest.raises(Stop,match='ACCOUNT_UNVERIFIED'):
        issued.run()
    assert not issued.io.sent and issued.io.reads==1
    assert s2.review(issued.db)['disposition']=='HOLD'
