"""B4-A tests have no credentials, real account, network, or live approval files."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
import socket
from types import SimpleNamespace

import pytest

from ai_chem_agent import Stop, persistence, risk, s2, smoke_secret
from ai_chem_agent.profiles import MODELS
from ai_chem_agent.security import create_private, write_new
from ai_chem_agent.smoke_policy import digest, scope, S2Grant
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import Replica, wire
from ai_chem_agent.transport import COUNT, PATH
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical

HERE = Path(__file__).resolve().parents[2]/'scripts/windows'
CTX = scope('c'*40)
NOW = 1798330000
INSTALL = 'e'*64
G = (2560000,25600000,51200000,204800000)


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.syspath_prepend(str(HERE))
    def fail(*a,**kw):
        pytest.fail('unexpected access')
    for obj,key in ((socket,'getaddrinfo'),(socket.socket,'connect'),(smoke_secret,'_console'),
                    (smoke_secret,'_pipe'),(smoke_secret,'inject')):
        monkeypatch.setattr(obj,key,fail)


@pytest.fixture
def db(tmp_path):
    root = tmp_path/'risk-offline'
    create_private(root)
    return Journal(root,CTX,True)


def session(db,now=NOW,**kw):
    a = risk.Account(risk.TARGET,'INDEPENDENT_FIXTURE',digest('mock monthly project statement'),
                     now,now+900)
    return risk.Session(db,INSTALL,digest('sid'),digest('previous'),a,now,**kw)


def issue(s):
    return {k:s.issue(k,lambda text:text.splitlines()[-1],s.start) for k in risk.DECISIONS}


def run(s,client=None,**kw):
    g = s.read(issue(s),s.start)
    kw.setdefault('wall',lambda:s.start)
    return s2.execute(s.db,INSTALL,g,client or Replica(),session=s,**kw)


def test_policy_and_strict(db):
    p = risk.assessment(s2.plan(CTX))
    assert p['strict']=='BOUND_UNVERIFIED' and p['provider_bound_status']=='UNVERIFIED'
    assert p['policy']['status']=='PROPOSED' and p['exception_review']=='BLOCKED'
    assert not p['managed_risk_active'] and not p['residual_risk_accepted']
    assert tuple(p['policy']['estimate_nusd'])==G
    assert p['policy']['candidate_nusd']==loads(canonical(asdict(risk.Limits())))
    assert s2.inspect_bounds(NOW)[1] is None
    assert all(v['status']=='UNVERIFIED' for v in s2.inspect_bounds(NOW)[0].values())


@pytest.mark.parametrize('suffix',['.md','.json'])
def test_edit_does_not_activate(tmp_path,monkeypatch,suffix):
    for ext in ('.md','.json'):
        raw = risk.BASE.with_suffix(ext).read_bytes()
        (tmp_path/'policy').with_suffix(ext).write_bytes(
            raw.replace(b'PROPOSED',b'ACTIVE') if ext==suffix else raw)
    monkeypatch.setattr(risk,'BASE',tmp_path/'policy')
    with pytest.raises(Stop,match='ADDENDUM_CHANGED'):
        risk.policy()


@pytest.mark.parametrize('change',[
    dict(target=digest('unrelated')),dict(level='UNKNOWN'),dict(level='USER_CONFIRMED'),
    dict(source=''),dict(valid_until=NOW),dict(observed=NOW+1),dict(period=''),
    dict(remaining_nusd=sum(G)-1),dict(delay_acknowledged=False),dict(project='ALERT'),
    dict(tier='priority'),dict(price_version='stale'),dict(region='unknown'),
    dict(tariff=''),dict(models=MODELS[::-1]),dict(billing='extras')])
def test_unverified_account(db,change):
    s = session(db)
    s.account = replace(s.account,**change)
    with pytest.raises(Stop,match='ACCOUNT_UNVERIFIED|EXTERNAL_LIMIT|PRICE_CHANGED'):
        issue(s)
    assert not db.read().steps


@pytest.mark.parametrize('only',[None,*risk.DECISIONS[:-1]])
def test_incomplete_decisions(db,only):
    s = session(db)
    records = {} if not only else {only:s.issue(only,lambda x:x.splitlines()[-1],NOW)}
    with pytest.raises(Stop,match='APPROVAL_REQUIRED'):
        s.read(records,NOW)
    with pytest.raises(Stop,match='APPROVAL_REQUIRED'):
        s.issue(risk.DECISIONS[-1],lambda x:x.splitlines()[-1],NOW)
    assert not db.read().steps


@pytest.mark.parametrize('reply',[None,'','Y','COUNT_ONLY'])
def test_no_implicit_consent(db,reply):
    def answer(text):
        assert risk.WARNING in text and all(m in text for m in MODELS)
        assert 'BOUND_UNVERIFIED' in text and '284160000' in text
        return reply
    with pytest.raises(Stop,match='CANCELLED'):
        session(db).issue(risk.DECISIONS[0],answer,NOW)


def test_forgery_revocation_and_expiry(db):
    s = session(db)
    records = issue(s)
    for altered in (issue(session(db)),dict(records,extra=b'x'),
                    {k:r+b' ' for k,r in records.items()}):
        with pytest.raises(Stop,match='APPROVAL_REQUIRED'):
            s.read(altered,NOW)
    with pytest.raises(Stop,match='EXPIRED'):
        s.read(records,NOW+900)
    s.revoke()
    with pytest.raises(Stop,match='REVOKED'):
        s.read(records,NOW)


@pytest.mark.parametrize('change',[
    dict(operator='a'*64),dict(installation='b'*64),dict(commit='1'*40),dict(receipts='f'*64),
    dict(journal_id='2'*32),dict(operation='COUNT_ONLY'),dict(decision_digest='0'*64),
    dict(contract='0'*64),dict(plan_digest='0'*64),dict(endpoints=()),dict(stage_limit=1)])
def test_scope_and_live_isolation(db,change):
    from smoke_actions import decode_grant
    s = session(db)
    g = s.read(issue(s),NOW)
    with pytest.raises(Stop,match='APPROVAL_CHANGED'):
        s2.execute(db,INSTALL,replace(g,**change),Replica(),session=s,wall=lambda:NOW)
    with pytest.raises(Stop,match='OFFLINE_ONLY'):
        g.verify(CTX,NOW,False)
    with pytest.raises(Stop,match='APPROVAL_SCOPE'):
        decode_grant(canonical(asdict(g)),S2Grant)
    with pytest.raises(Stop,match='LIVE_DISABLED'):
        smoke_secret.S2Channel(g,db,None)
    assert not db.read().steps


def test_exact_budget_and_settlement(db):
    lim = risk.Limits(sum(G),sum(G),sum(G),max(G),G)
    s = session(db,limits=lim)
    records = issue(s)
    g = s.read(records,NOW)
    t = s2.execute(db,INSTALL,g,Replica(),wall=lambda:NOW,session=s)['totals']
    assert t['unresolved']==0 and t['reserved_nusd']==sum(G)
    assert t['settled_nusd']==29836800
    rows = db.read().calls
    assert [(r['stage'],r['model'],r['category']) for r in rows]==[
        ('S2',m,k) for m in MODELS for k in ('count','generation')]
    assert [r['actual_usage_cost'] for r in rows[1::2]]==[268800,2688000,5376000,21504000]
    assert [r['reserved_maximum_cost'] for r in rows[1::2]]==list(G)
    with pytest.raises(Stop,match='REPLAY'):
        s2.execute(db,INSTALL,g,Replica(),wall=lambda:NOW,session=s)
    event = db.read().results[2].copy()
    for k in ('event','at','attempt'):
        del event[k]
    before = db.read().tip
    db.record('RESULT',rows[1]['attempt'],NOW+1,**event)
    assert db.read().tip==before
    with pytest.raises(Stop,match='REPLAY'):
        db.record('RESULT',rows[1]['attempt'],NOW+1,**dict(event,actual_usage_cost=0))


@pytest.mark.parametrize('change',[dict(stage=sum(G)-1),dict(daily=sum(G)-1),
    dict(campaign=sum(G)-1),dict(request=max(G)-1),dict(models=(*G[:-1],max(G)-1))])
def test_short_one_before_count(db,change):
    with pytest.raises(Stop,match='BUDGET'):
        run(session(db,limits=risk.Limits(**change)))
    assert not db.read().steps


@pytest.mark.parametrize('status',['RESERVED','USAGE_UNKNOWN','OVER_LIMIT'])
def test_prior_holds_survive_day_and_install(db,status):
    with pytest.raises(Stop,match='REVIEW_REQUIRED'):
        run(session(db,prior=(('prior',MODELS[0],NOW-86400,status,1),)))
    assert not db.read().steps


def test_prior_spending(db):
    prior = (('previous',MODELS[0],NOW-86400,'SETTLED',1),)
    with pytest.raises(Stop,match='BUDGET'):
        run(session(db,prior=prior,limits=risk.Limits(campaign=sum(G))))
    result = run(session(db,prior=prior,limits=risk.Limits(campaign=sum(G)+1,daily=sum(G))))
    assert result['remaining_nusd']==sum(G)-29836800


class Fault(Replica):
    sends = 0
    def __init__(self,mutate):
        self.mutate = mutate

    def send(self,path,raw,seconds,cancelled):
        self.sends += 1
        reply = super().send(path,raw,seconds,cancelled)
        if self.sends!=4:
            return reply
        if self.mutate=='timeout':
            raise TimeoutError
        if self.mutate=='http':
            return replace(reply,status=429)
        if self.mutate=='broken':
            return replace(reply,raw=b'{')
        data = loads(reply.raw)
        self.mutate(data)
        return replace(reply,raw=wire(data))


@pytest.mark.parametrize('fault,status',[
    ('timeout','USAGE_UNKNOWN'),('broken','USAGE_UNKNOWN'),('http','USAGE_UNKNOWN'),
    (lambda d:d.pop('usage'),'USAGE_UNKNOWN'),
    (lambda d:d['usage'].update(total_tokens=0),'USAGE_UNKNOWN'),
    (lambda d:d.update(tool_usage={'other':1}),'USAGE_UNKNOWN'),
    (lambda d:d.update(service_tier='priority'),'USAGE_UNKNOWN'),
    (lambda d:d.update(status='incomplete',incomplete_details={'reason':'max_output_tokens'}),'SETTLED'),
    (lambda d:d['output'][1].update(content=[dict(type='refusal')]),'SETTLED'),
    (lambda d:d['output'][1]['content'][0].update(text='{'),'SETTLED'),
    (lambda d:d['usage'].update(output_tokens=1025,total_tokens=3073),'OVER_LIMIT')])
def test_incident_no_restart(db,fault,status):
    client = Fault(fault)
    with pytest.raises(Stop):
        run(session(db),client)
    r = risk.summary(Journal(db.root,CTX))
    assert client.sends==4 and r['disposition']=='HOLD'
    assert r['requests'][-1]['cost_status']==status
    if status=='USAGE_UNKNOWN':
        assert r['totals']['unknown_exposure_nusd']==G[1]
        assert r['requests'][-1]['accounting']=='UNKNOWN_EXPOSURE'
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        session(db,NOW+86400)


@pytest.mark.parametrize('point',['BEFORE_RESERVE','RESERVED','SENDING','RECEIVED','BEFORE_SETTLE','COMMIT'])
def test_crash(db,point,monkeypatch):
    original = db.append
    def append(conn,event):
        original(conn,event)
        if point=='COMMIT' and event['event']=='RESULT' and event['seq']==2:
            raise SystemExit
    monkeypatch.setattr(db,'append',append)
    def crash(name):
        if name==point and len(db.read().calls)>=(1 if point=='BEFORE_RESERVE' else 2):
            raise SystemExit
    with pytest.raises(SystemExit):
        run(session(db),checkpoint=crash)
    r = risk.summary(Journal(db.root,CTX))
    assert r['disposition']=='HOLD'
    assert r['totals']['pending_nusd']==(0 if point=='BEFORE_RESERVE' else G[0])
    assert r['totals']['unknown_exposure_nusd']==(0 if point in ('BEFORE_RESERVE','RESERVED') else G[0])
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        session(db)


@pytest.mark.parametrize('change',['price','account','revoke','day','cancel','expired'])
def test_stop_before_send(db,change):
    now = [((NOW+32400)//86400+1)*86400-32401]
    s = session(db,now[0])
    client = Fault('http')
    def interrupt(event):
        if event=='RESERVED' and client.sends==1:
            if change=='price':
                s.account = replace(s.account,price_version='changed')
            if change=='account':
                s.account = replace(s.account,target='other')
            if change=='revoke':
                s.revoke()
            if change=='day':
                now[0]+=2
            if change=='expired':
                now[0]+=900
            if change=='cancel':
                raise KeyboardInterrupt
    with pytest.raises(Stop):
        run(s,client,checkpoint=interrupt,wall=lambda:now[0])
    assert client.sends==1 and db.read().held


def test_competing_use(db):
    s = session(db)
    g = s.read(issue(s),NOW)
    def enter(_):
        try:
            return s2.execute(db,INSTALL,g,Replica(),wall=lambda:NOW,session=s)['disposition']
        except Stop as exc:
            return str(exc)
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(enter,range(2)))==['COMPLETE','REPLAY']
    assert len(db.read().calls)==8


def test_windows_handoff():
    import agent
    assert agent.BASE=='45a7bde09ed963610c913ec351476ebc013f8eab'
    ps = (HERE/'Invoke-B4AOffline.ps1').read_text('ascii')
    assert all(a in ps for a in ('AI-Chem-B3-C-1-src','AI-Chem-B4-A','INDEPENDENT_RUN',
        'PERSISTENCE_PASS','S2Preflight','S2Rehearsal','ExportS2Report','S2Reconcile',
        'Write-Progress','-Lane offline','29836800','30640000',agent.BASE))
    assert all(a not in ps for a in ('S2Run','-Lane live','CountOnlyRun','Remove-Item','Write-Host $raw'))
    assert ps.index('Final comparison')<ps.index('Offline acceptance complete')
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')


def test_windows_export_reopen_and_closed_entry(tmp_path,monkeypatch):
    import s2_actions as cmd
    import smoke_actions as host
    old = digest('prior')
    root = tmp_path/cmd.B4
    create_private(root)
    write_new(root/'runtime.id',b'test')
    for folder in ('offline','reports'):
        create_private(root/folder)
    def fail(*a,**kw):
        pytest.fail('no operational approvals or credentials')
    for mod in (host,cmd):
        monkeypatch.setattr(mod,'WIN',True)
        monkeypatch.setattr(mod,'load_grant',fail)
    monkeypatch.setattr(cmd,'prompt',fail)
    monkeypatch.setattr(cmd,'operator',lambda:digest('sid'))
    monkeypatch.setattr(cmd,'history',lambda _:dict(evidence_digest=old))
    out = dict(commit=CTX['commit'],offline_validation='PASS',venv=True)
    host.setup(root,CTX['commit'],True,out)
    offline = dict(full_replay=True,audit_tip=Journal(root/'offline',CTX).read().tip)
    def action(name):
        host.setup(root,CTX['commit'],False,out)
        args = SimpleNamespace(action=name,lane='live' if name=='S2Run' else 'offline',
                               expected=CTX['commit'],stage=None,model=None,host_pid=5)
        result = out.copy()
        cmd.commands(root,args,result,CTX,offline,lambda:True)
        return result
    assert action('S2Preflight')['s2']['readiness']=='BLOCKED'
    first = action('S2Rehearsal')['s2']
    assert action('S2Rehearsal')['s2']==action('S2Reconcile')['s2']==first
    assert set(first['blockers'])==set(first['required_evidence'])
    assert first['risk']['examples']['risk-offline']['totals']['reserved_nusd']==sum(G)
    bad = first['risk']['examples']['overspend-offline']
    assert bad['incident']=='OVER_LIMIT' and len(bad['requests'])==4
    assert bad['requests'][-1]['settlement_difference']==5040000
    assert bad['totals']['incident_exposure_nusd']==30640000
    report = action('ExportS2Report')
    raw = (root/'reports'/'b2'/report['export']).read_bytes()
    assert raw==canonical(first) and str(root).encode() not in raw
    assert b'FIXTURE_ONLY' in raw and b'nonce' not in raw and b'Bearer ' not in raw
    with pytest.raises(Stop,match='PILOT_BLOCKED'):
        action('S2Run')
    assert not Journal(root/'live',CTX).read().steps
    assert not (root/'state'/'s2-consumed').exists()
    old = digest('changed')
    with pytest.raises(Stop,match='PRIOR_CHANGED'):
        action('S2Reconcile')


def test_existing_installation_not_upgraded(monkeypatch,tmp_path):
    import agent
    monkeypatch.setattr(agent,'WIN',True)
    monkeypatch.setattr(agent,'source',lambda _:('a'*40,'synthetic'))
    with pytest.raises(Stop,match='VERSIONED_ROOT'):
        agent.main(SimpleNamespace(action='InitializePersistent',runtime=str(tmp_path/'AI-Chem-B3-C-1'),
                                   expected='a'*40,wheel=None,download=False),{})
