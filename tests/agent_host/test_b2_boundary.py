"""Portable B2 gates. No real worker network, credentials, operational files or deployment."""
from dataclasses import replace
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from ai_chem_agent import Stop, smoke_secret, transport
from ai_chem_agent.security import create_private
from ai_chem_agent.smoke import Stage
from ai_chem_agent.smoke_policy import scope, fixture_grant, MODELS, STAGES, schedule
from ai_chem_agent.smoke_report import documents, reconcile
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import Replica
from ai_chem_input.early_integration import contracts

ROOT=Path(__file__).resolve().parents[2]
SCRIPTS=ROOT/'scripts/windows'
CONTRACT=contracts.FILE.relative_to(ROOT)
MARKER='OFFLINE_SENTINEL_'+'x'*27


@pytest.fixture
def driver(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import agent
    return agent


@pytest.mark.parametrize('autocrlf',['true','false'])
def test_independent_checkout_preserves_blob(tmp_path,autocrlf,driver):
    def git(*args,raw=None):
        return subprocess.run(['git','-c','core.autocrlf='+autocrlf,*args],cwd=tmp_path,
                              input=raw,capture_output=True,check=True).stdout.strip()
    git('init','-q')
    for name in (Path('.gitattributes'),CONTRACT):
        oid=git('hash-object','-w','--stdin',raw=(ROOT/name).read_bytes()).decode()
        git('update-index','--add','--cacheinfo','100644',oid,name.as_posix())
    git('checkout-index','--all')
    driver.contract_check(tmp_path/CONTRACT)
    assert sha256((tmp_path/CONTRACT).read_bytes()).hexdigest()==contracts.PIN
    assert git('check-attr','eol','--',CONTRACT.as_posix()).endswith(b'eol: lf')


@pytest.mark.parametrize('bytes_change,error',[(False,'CHECKOUT_LINE_ENDING_MISMATCH'),
                                               (True,'CONTRACT_DIGEST_MISMATCH')])
def test_diagnosis_does_not_admit_changed_contract(tmp_path,driver,bytes_change,error):
    path=tmp_path/'contract'
    raw=contracts.FILE.read_bytes().replace(b'\n',b'\r\n')
    path.write_bytes(raw+(b' ' if bytes_change else b''))
    with pytest.raises(Stop,match=error):
        driver.contract_check(path)


@pytest.mark.parametrize('value',[None,'','bad',MARKER+'\r\n',' '*40,MARKER*20])
def test_credential_rejected(value):
    with pytest.raises(Stop,match='^CREDENTIAL$'):
        smoke_secret.inject(lambda:value)


@pytest.mark.parametrize('exc,code',[(KeyboardInterrupt,'CANCELLED'),(EOFError,'CANCELLED'),
                                    (OSError,'CREDENTIAL'),(ValueError,'CREDENTIAL')])
def test_credential_exception_no_leak(exc,code,capsys,caplog):
    def fail():
        raise exc(MARKER)
    with pytest.raises(Stop,match=code) as stopped:
        smoke_secret.inject(fail)
    assert MARKER not in str(stopped.value)+caplog.text+str(capsys.readouterr())


@pytest.mark.parametrize('path',[transport.COUNT,transport.PATH])
def test_private_pipe_and_child_with_network_replaced_before_loading(monkeypatch,path):
    original=subprocess.Popen
    seen=[]
    # Exercise the fixed -I child with http.client replaced *in the child*.
    # Even dependency regressions cannot resolve a hostname.
    def safe(cmd,**kw):
        assert cmd[1:5]==['-I','-S','-B','-c']
        assert kw['stderr']==subprocess.DEVNULL and not kw['env'].keys()-{'SystemRoot'}
        assert MARKER not in repr((cmd,kw))
        before="""
import sys,http.client
def deny(event,args):
    if event.startswith(('socket.','http.client.')):
        raise SystemExit(81)
sys.addaudithook(deny)
class Local:
    def __init__(self,host,context,timeout):
        assert host=='api.openai.com' and context.check_hostname and context.verify_mode==2
        self.sock=self
    def set_debuglevel(self,n): assert n==0
    def connect(self): pass
    def settimeout(self,x): assert x>0
    def request(self,method,path,body,headers):
        import hashlib
        assert hashlib.sha256(headers['Authorization'].encode()).hexdigest()==HASH
        assert method=='POST' and body==b'{}'
        self.data=path.encode()
    def getresponse(self): return self
    status=200
    def getheader(self,name,default=None): return default
    def read(self,n): return self.data
    def close(self): pass
http.client.HTTPSConnection=Local
"""
        seen.append(True)
        return original(cmd[:-1]+[before.replace('HASH',repr(sha256(('Bearer '+MARKER).encode()).hexdigest()))
                                  +cmd[-1]],**kw)
    monkeypatch.setattr(subprocess,'Popen',safe)
    client=transport.IsolatedHTTP()
    value=smoke_secret.inject(lambda:MARKER)
    r=client._exchange(b'{}',10,lambda:False,lambda:smoke_secret._pipe(path,10,value))
    assert seen==[True] and r.raw==path.encode() and client.outstanding is None
    assert MARKER not in str(r)+str(transport.log_headers())


def test_wrong_endpoint_fails_before_factory():
    for target in ('http://untrusted','/v1/models','//other','/v1/responses?x'):
        with pytest.raises(Stop,match='ENDPOINT'):
            transport._post(b'{}',None,None,None,target)


def test_refuse_mixed_lanes_and_db_reset(tmp_path):
    ctx=scope('1'*40)
    for lane in ('offline','live'):
        create_private(tmp_path/lane)
    db=Journal(tmp_path/'offline',ctx,True)
    g=fixture_grant(ctx,int(time.time()))
    with pytest.raises(Stop,match='OFFLINE_ONLY'):
        Stage(db,g,transport.IsolatedHTTP())
    with pytest.raises(Stop,match='LIVE_DISABLED'):
        smoke_secret.WindowsChannel(g,db,None)
    with pytest.raises((FileExistsError,Stop)):
        Journal(db.root,ctx,True)
    (tmp_path/'live'/db.path.name).write_bytes(db.path.read_bytes())
    (tmp_path/'live'/db.path.name).chmod(0o600)
    with pytest.raises(Stop,match='CORRUPT'):
        Journal(tmp_path/'live',ctx)
    with pytest.raises(Stop,match='JOURNAL_SCOPE'):
        Journal(db.root,dict(ctx,commit='0'*40))


def test_all_stages_and_independent_tripwires(tmp_path,monkeypatch,capsys,caplog):
    from ai_chem_input.submission import runner,service,store,worker
    from ai_chem_input.monitoring import field
    from ai_chem_input.queue.simulation import controller
    from ai_chem_agent.readiness import observe_offline
    ctx=scope('1'*40)
    create_private(tmp_path/'offline')
    db=Journal(tmp_path/'offline',ctx,True)
    g=fixture_grant(ctx,int(time.time()))
    protected=('research','approval','fence','operations','scheduler')
    for name in protected:
        (tmp_path/name).write_text(MARKER)
    def stamp():
        return {p.name:(p.read_bytes(),p.stat().st_mtime_ns) for p in tmp_path.iterdir() if p.is_file()}
    before=stamp()
    calls=[]
    def stop(*args,**kw):
        calls.append('forbidden')
        raise AssertionError
    for obj,key in ((http.client.HTTPSConnection,'request'),(socket,'socket'),(socket,'getaddrinfo'),
                    (smoke_secret,'_console'),(smoke_secret,'inject'),(smoke_secret,'_pipe'),
                    (transport,'_live_credential'),(subprocess,'Popen'),(runner.BoundedRunner,'dispatch'),
                    (runner.BoundedRunner,'query'),(service,'submit'),(worker,'once'),
                    (store.SubmissionStore,'connect'),(field,'collect'),(controller,'create')):
        monkeypatch.setattr(obj,key,stop)
    connect=sqlite3.connect
    def private(target,*args,**kw):
        if target!=db.path.as_uri()+'?mode=rw':
            stop()
        return connect(target,*args,**kw)
    monkeypatch.setattr(sqlite3,'connect',private)
    active=False
    def guard(event,args):
        if active and event=='open' and str(args[0]).startswith(str(tmp_path)) and args[0]!=str(db.path):
            stop()
    sys.addaudithook(guard)
    with observe_offline(db.root,smoke=True):
        try:
            active=True
            for m,s in schedule(g.models,g.stages):
                Stage(db,g,Replica()).run(m,s)
            report=reconcile(db)
            files=documents(db,{})
        finally:
            active=False
    assert not calls and before==stamp() and report['disposition']=='COMPLETE'
    assert report['actual_api_requests']==report['actual_cost_usd']==0
    assert not any(report['guards'].values())
    for m in MODELS:
        row=report['models'][m]
        assert row['stages']==dict.fromkeys(STAGES,'PASS')
        assert (row['token_count_requests'],row['generation_requests'],row['tools'])==(14,13,8)
        assert row['usage']==dict(inputs=33280,outputs=1664,cached=0,reasoning=416,write30=0,write12=0)
        assert row['pending_nusd']==row['unresolved']==0
    assert len(files)==6 and len(files['smoke_usage.csv'].splitlines())==109
    assert len(json.loads(files['smoke_results.json'])['requests'])==108
    for raw in [*files.values(),db.path.read_bytes(),caplog.text.encode(),str(capsys.readouterr()).encode()]:
        assert not any(x in raw for x in (MARKER.encode(),b'Bearer ',b'SYNTHETIC_',b'encrypted_content',
                                         b'Authorization',str(tmp_path).encode()))


def test_persistent_actions_no_credential_or_network(tmp_path,monkeypatch,driver):
    import smoke_actions
    monkeypatch.setattr(driver,'source',lambda expected:('1'*40,'test'))
    monkeypatch.setattr(driver,'WIN',False)
    monkeypatch.setattr(smoke_actions,'WIN',False)
    calls=[]
    def forbidden(*args,**kw):
        calls.append(1)
        raise AssertionError
    for obj,key in ((smoke_secret,'inject'),(smoke_secret,'_console'),(smoke_secret,'_pipe'),
                    (subprocess,'Popen'),(socket,'getaddrinfo'),(http.client.HTTPSConnection,'connect')):
        monkeypatch.setattr(obj,key,forbidden)
    root=tmp_path/'새 runtime'
    def run(action):
        args=SimpleNamespace(action=action,runtime=str(root),download=False,wheel=None,expected='1'*40,
                             lane='live' if action=='SmokeRun' else 'offline',model=MODELS[0],stage='S1')
        out={}
        driver.main(args,out)
        return out
    assert not run('EnvironmentCheck')['runtime_exists']
    first=run('InitializePersistent')
    assert first['windows_persistence']=='NOT_RUN'
    assert run('InitializePersistent')['installation']==first['installation']
    assert run('OfflineValidate')['campaign']['fixture_pass']==384
    assert run('SmokePlan')['plan']['budget_nusd']==0
    preview=run('TokenCountPreview')['preview']
    assert set(preview)==set(MODELS) and not any(p['verified_input_tokens'] for p in preview.values())
    default=run('LivePreflight')
    policy=default['smoke_readiness']
    assert default['approval_state']=='BLOCKED' and 'COUNT_TARIFF_UNVERIFIED' not in default['blockers']
    assert policy['TARIFF_EVIDENCE']==policy['COUNT_FEE_EVIDENCE']=='PASS'
    assert policy['BILLABLE_INPUT_BOUND']==policy['GENERATION_COST_BOUND']=='UNVERIFIED'
    assert policy['BUDGET_RESERVATION']==policy['COUNT_ONLY_READINESS']==policy['GENERATION_READINESS']=='BLOCKED'
    # Exercise the original missing-count-evidence condition explicitly after B2.1.
    from ai_chem_agent import tariff_evidence
    monkeypatch.setattr(tariff_evidence,'COUNT',None)
    report=run('LivePreflight')
    assert 'COUNT_TARIFF_UNVERIFIED' in report['blockers'] and report['approval_state']=='BLOCKED'
    with pytest.raises(Stop,match='LIVE_DISABLED'):
        run('SmokeRun')
    assert not calls and not list((root/'live').iterdir())
    ps=(SCRIPTS/'Invoke-AIChem.ps1').read_text('ascii')
    assert all("'"+name+"'" in ps for name in driver.ACTIONS)
    assert 'API_KEY' not in ps
