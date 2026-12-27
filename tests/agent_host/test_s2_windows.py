"""Exercise the dedicated Windows command surface with no network, key or live grant."""
from dataclasses import asdict, replace
import http.client
from pathlib import Path
import re
import socket
from types import SimpleNamespace

import pytest

from ai_chem_agent import Stop, persistence, smoke_policy as policy, s2, smoke_secret, transport
from ai_chem_agent.bounds import Ceiling
from ai_chem_agent.profiles import MODELS, PRICE_VERSION
from ai_chem_agent.security import create_private, write_new
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import Replica
from ai_chem_input.provenance import canonical

HERE = Path(__file__).resolve().parents[2]/'scripts/windows'
HEAD = 'c'*40
CTX = policy.scope(HEAD)
USER = policy.digest('mock user')


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.syspath_prepend(str(HERE))
    def deny(*a,**kw):
        pytest.fail('network/credential boundary')
    for obj,key in ((socket,'getaddrinfo'),(socket,'create_connection'),(socket.socket,'connect'),
                    (http.client.HTTPSConnection,'connect'),(smoke_secret,'_console'),
                    (smoke_secret,'_pipe'),(smoke_secret,'inject')):
        monkeypatch.setattr(obj,key,deny)


def test_two_window_actions():
    import agent
    ps = (HERE/'Invoke-B3C1Offline.ps1').read_text('ascii')
    wrapper = (HERE/'Invoke-AIChem.ps1').read_text('ascii')
    actions = set(re.findall(r'Invoke-B3C1Step ([A-Z]\w+)',ps))
    assert {'S2History','S2Rehearsal','S2Preflight','S2Reconcile','ExportS2Report'}<=actions
    assert actions<=set(agent.ACTIONS) and all("'"+a+"'" in wrapper for a in agent.ACTIONS)
    assert '-Lane offline' in ps and 'S2Run' not in ps and '-Lane live' not in ps
    assert 'Write-Progress' in ps and 'AI-Chem-B3-C-1' in ps and 'AI-Chem-B3-C-1' in wrapper
    assert all(w not in ps for w in ('CountOnlyRun','CountOnlyApprove','SmokeRun','Remove-Item'))
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')


@pytest.fixture
def install(tmp_path,monkeypatch):
    import smoke_actions as host
    import s2_actions as cmd
    root = tmp_path/cmd.ROOT
    create_private(root)
    write_new(root/'runtime.id',b'fixture')
    for folder in ('offline','reports'):
        create_private(root/folder)
    monkeypatch.setattr(host,'WIN',True)
    monkeypatch.setattr(cmd,'WIN',True)
    monkeypatch.setattr(cmd,'operator',lambda:USER)
    monkeypatch.setattr(persistence,'native_locations',lambda root:None)
    monkeypatch.setattr(cmd,'history',lambda root:dict(evidence_digest=policy.digest('prior')))
    out = dict(commit=HEAD,offline_validation='PASS',venv=True)
    host.setup(root,HEAD,True,out)
    for n,action in enumerate(('PersistenceStart','PersistenceVerify'),1):
        status,first,second = persistence.continuity(root,out['installation'],action,
            dict(shell=n*3,agent=n*3+1,nonce=str(n)*32))
    out.update(first_receipt=first,second_receipt=second,windows_persistence=status)
    offline = dict(full_replay=True,audit_tip=Journal(root/'offline',CTX).read().tip)
    def run(action):
        args = SimpleNamespace(lane='live' if action=='S2Run' else 'offline',expected=HEAD,
                               model=None,stage=None,action=action,host_pid=7)
        result = out.copy()
        cmd.commands(root,args,result,CTX,offline,lambda:True)
        return result
    return root,run,out


def test_default_closed_and_repeat_export(install,monkeypatch):
    import s2_actions as cmd
    root,run,out = install
    before = run('S2Plan')['s2']
    assert set(before['blockers'])>={'BOUND_UNVERIFIED','ACCOUNT_UNVERIFIED','APPROVAL_REQUIRED',
                                    'NO_VERIFIED_BUDGET','REHEARSAL_REQUIRED'}
    assert all(r['status']=='UNVERIFIED' for r in before['bounds'].values())
    for _ in range(2):
        assert run('S2Rehearsal')['s2']['synthetic']['totals']['generation_requests']==4
    export = run('ExportS2Report')
    assert run('ExportS2Report')==export and run('S2Reconcile')['s2']==export['s2']
    data = (root/'reports'/'b2'/export['export']).read_bytes()
    assert data==canonical(export['s2']) and b'Bearer ' not in data and b'encrypted_content' not in data
    assert str(root).encode() not in data
    with pytest.raises(Stop,match='PILOT_BLOCKED'):
        run('S2Run')
    assert not Journal(root/'live',CTX).read().steps and not (root/'state'/'s2-consumed').exists()
    monkeypatch.setattr(cmd,'history',lambda root:dict(evidence_digest='z'*64))
    with pytest.raises(Stop,match='PRIOR_CHANGED'):
        run('S2Preflight')


def test_count_only_and_fixture_cannot_become_paid(install):
    import s2_actions as cmd
    from smoke_actions import decode_grant
    root,run,out = install
    live = Journal(root/'live',CTX)
    dry = Journal(root/'s2-offline',CTX)
    g = s2.fixture(dry,out['installation'],1798330000)
    with pytest.raises(Stop,match='APPROVAL_SCOPE'):
        decode_grant(canonical(asdict(policy.fixture_grant(CTX,1798330000))),policy.S2Grant)
    for value in (g,replace(g,operation='COUNT_ONLY')):
        with pytest.raises(Stop,match='APPROVAL_SCOPE'):
            cmd.verify_local(value,live,out['installation'],USER,'0'*64,1798330000)
        with pytest.raises(Stop,match='LIVE_DISABLED'):
            smoke_secret.S2Channel(value,live,None)


@pytest.mark.parametrize('change',['operator','receipts','initial_tip','installation','journal_id'])
def test_wrong_pc_or_receipts(install,change):
    import s2_actions as cmd
    root,run,out = install
    live = Journal(root/'live',CTX)
    dry = Journal(root/'s2-offline',CTX)
    g = replace(s2.fixture(dry,out['installation'],1798330000),campaign='paid-s2',
                mode='API_SYNTHETIC',operator=USER,receipts='1'*64,
                initial_tip=live.read().tip,journal_id=live.read().installation)
    with pytest.raises(Stop,match='INSTALLATION_CHANGED|AUDIT_CHANGED'):
        cmd.verify_local(replace(g,**{change:'0'*64}),live,out['installation'],USER,'1'*64,1798330000)


def test_fenced_dispatch_with_replaced_transport(install,monkeypatch):
    """Test a hypothetical reviewed release in memory, never write an approval or start HTTPS."""
    import s2_actions as cmd
    import smoke_actions as host
    root,run,out = install
    dry = Journal(root/'s2-offline',CTX)
    live = Journal(root/'live',CTX)
    start = int(cmd.time.time())-10
    sample = s2.fixture(dry,out['installation'],start)
    result = run('S2Rehearsal')['s2']['synthetic']
    link = policy.digest([out['first_receipt'],out['second_receipt'],Journal(root/'offline',CTX).read().tip,
                          result['audit_tip'],policy.digest('prior')])
    tariffs = []
    for m in MODELS:
        proof = policy.BillingProof(Ceiling(m,2048,1024,True,'fictional'),policy.digest('invented'),
            start,start+900,'default',policy.ENDPOINTS,PRICE_VERSION,True,True,'DEFAULT_30M')
        tariffs.append(replace(policy.tariff(m,start,False),billable_input_ceiling=2048,bound_evidence=proof))
    td = policy.digest([asdict(t) for t in tariffs])
    terms = policy.S2Terms(policy.digest('fixture'),policy.S2_MATRIX,td,start,start+900)
    g = replace(sample,campaign='paid-s2',mode='API_SYNTHETIC',operator=USER,receipts=link,
                approval_id='b'*32,tariffs_digest=td,account_review=policy.digest(asdict(terms)),
                initial_tip=live.read().tip,journal_id=live.read().installation)
    assert not policy.REVIEWED_TARIFFS and not policy.REVIEWED_S2_TERMS
    with pytest.raises(Stop,match='BOUND_UNVERIFIED'):
        g.verify(CTX,start,False)

    # Intercept the isolated worker before installing hypothetical registry rows.
    calls,inputs,prompts = [],[],[]
    tape = Replica()
    def exchange(self,body,seconds,cancelled,launch):
        row = live.read().calls[-1]
        assert row['dispatch']=='POSSIBLE' and row['cost_status']=='USAGE_UNKNOWN'
        path = launch()
        assert path==(transport.COUNT if row['category']=='count' else transport.PATH)
        calls.append((path,row['model']))
        if path==transport.COUNT:
            tape.begin('G4')
        with live.tx():
            pass  # no DB transaction held across transport
        return tape.send(path,body,seconds,cancelled)
    monkeypatch.setattr(smoke_secret,'_pipe',lambda path,*a:path)
    monkeypatch.setattr(transport.IsolatedHTTP,'_exchange',exchange)
    monkeypatch.setattr(smoke_secret,'inject',lambda _:inputs.append('mock') or object())
    monkeypatch.setattr(smoke_secret,'os',SimpleNamespace(name='nt'))
    monkeypatch.setattr(cmd,'sys',SimpleNamespace(stdin=SimpleNamespace(isatty=lambda:True),
                                                 stderr=SimpleNamespace(isatty=lambda:True)))
    monkeypatch.setattr(cmd,'prompt',lambda grant:prompts.append(grant.fingerprint))
    path = root/'state'/'s2-approval.json'
    exists = cmd.os.path.lexists
    monkeypatch.setattr(cmd,'os',SimpleNamespace(path=SimpleNamespace(lexists=lambda p:p==path or exists(p))))
    def read(p,cls):
        assert p==path and cls is policy.S2Grant
        return host.decode_grant(canonical(asdict(g)),cls)
    monkeypatch.setattr(cmd,'load_grant',read)
    monkeypatch.setattr(cmd,'reconcile',lambda db:dict(audit_tip=db.read().tip))
    with pytest.raises(Stop,match='PILOT_BLOCKED'):
        run('S2Run')
    assert not inputs and not prompts and not calls
    monkeypatch.setattr(policy,'REVIEWED_TARIFFS',tuple(tariffs))
    assert 'ACCOUNT_UNVERIFIED' in run('S2Preflight')['s2']['blockers']
    monkeypatch.setattr(policy,'REVIEWED_S2_TERMS',(terms,))
    assert run('S2Preflight')['s2']['readiness']=='READY_FOR_CONFIRMATION'
    result = run('S2Run')['s2']['live']
    assert calls==[(p,m) for m in MODELS for p in (transport.COUNT,transport.PATH)]
    assert result['disposition']=='COMPLETE' and result['totals']['settled_nusd']==29836800
    assert len(inputs)==len(prompts)==1 and not path.exists()
    assert run('S2Reconcile')['s2']['live']==result
    with pytest.raises(Stop,match='PILOT_BLOCKED'):
        run('S2Run')
    assert len(calls)==8 and len(prompts)==1


@pytest.mark.parametrize('arg',[dict(model=MODELS[0]),dict(stage='S2'),dict(lane='offline'),
                                dict(host_pid=None),dict(expected=None)])
def test_explicit_run_only(monkeypatch,arg):
    import agent
    monkeypatch.setattr(agent,'WIN',True)
    d = dict(action='S2Run',lane='live',model=None,stage=None,host_pid=8,expected=HEAD)
    d.update(arg)
    with pytest.raises(Stop,match='EXPLICIT_SCOPE|WINDOWS_REQUIRED'):
        agent.main(SimpleNamespace(**d),{})


def test_plan_changed_after_part_one(install,monkeypatch):
    root,run,out = install
    run('S2Rehearsal')
    path = root/'state'/'s2-prior.json'
    path.write_bytes(b'{}')
    with pytest.raises(Stop,match='PRIOR_CHANGED'):
        run('S2Reconcile')


@pytest.mark.parametrize('directory',['AI-Chem-B3-C','AI-Chem-B3-A'])
def test_preserve_old_windows_installs(tmp_path,monkeypatch,directory):
    import agent
    monkeypatch.setattr(agent,'WIN',True)
    monkeypatch.setattr(agent,'source',lambda *_:(HEAD,'fake'))
    old = tmp_path/directory
    create_private(old)
    with pytest.raises(Stop,match='VERSIONED_ROOT'):
        agent.main(SimpleNamespace(action='InitializePersistent',runtime=str(old),expected=HEAD),{})
    assert not list(old.iterdir())
