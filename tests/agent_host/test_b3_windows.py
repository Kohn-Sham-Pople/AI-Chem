"""Exercise the Windows command, grant, production channel and isolated worker offline.

The test installation has a fictional Git identity. No approval file is written.
The only HTTPSConnection is a local stand-in under a network-denying audit hook.
"""
import os
from pathlib import Path
from types import SimpleNamespace
import socket
import subprocess

import pytest

from ai_chem_agent import Stop, persistence, smoke_secret, transport
from ai_chem_agent.security import create_private, write_new
from ai_chem_agent.smoke_policy import CountGrant, MODELS
from ai_chem_input.provenance import sha256

ROOT=Path(__file__).resolve().parents[2]
MARK='B3_PRIVATE_TEST_ONLY_'+'x'*32
HEAD='d'*40

CHILD="""
import hashlib,sys,http.client,json
def deny(event,args):
    if event.startswith(('socket.', 'http.client.')):
        raise SystemExit(90)
sys.addaudithook(deny)
class Local:
    def __init__(self,host,context,timeout):
        assert host=='api.openai.com' and context.check_hostname and context.verify_mode==2
        assert 0<timeout<=30
        self.sock=self
    def set_debuglevel(self,n): assert n==0
    def connect(self): pass
    def settimeout(self,seconds): assert 0<seconds<=30
    def request(self,method,path,body,headers):
        assert method=='POST' and path=='/v1/responses/input_tokens'
        assert hashlib.sha256(headers['Authorization'].encode()).hexdigest()==AUTH_HASH
        data=json.loads(body)
        assert data['model']==EXPECTED_MODEL and data['tools']==[] and 'max_output_tokens' not in data
        assert data['input'][0]['role']=='user'
    def getresponse(self): return self
    status=200
    def getheader(self,key,default=None):
        return 'req_'+EXPECTED_MODEL.split('-')[-1] if key=='x-request-id' else default
    def read(self,n): return b'{"object":"response.input_tokens","input_tokens":42}'
    def close(self): pass
http.client.HTTPSConnection=Local
"""


def test_count_orchestrator_windows_with_fake_child(tmp_path,monkeypatch,capsys,caplog):
    monkeypatch.syspath_prepend(str(ROOT/'scripts/windows'))
    import smoke_actions as actions

    # Emulate a Windows installation and its two launches only inside this test.
    root=tmp_path/'AI-Chem-B3-A'
    old=tmp_path/'AI-Chem-B2-1'
    create_private(old)
    write_new(old/'runtime.id',b'previous')
    create_private(root)
    write_new(root/'runtime.id',b'new')
    for name in ('offline','reports'):
        create_private(root/name)
    monkeypatch.setattr(actions,'WIN',True)
    monkeypatch.setattr(persistence,'native_locations',lambda root:None)
    monkeypatch.setattr(smoke_secret,'os',SimpleNamespace(name='nt',environ={'SystemRoot':''}))
    monkeypatch.setattr(persistence,'launch',lambda n:dict(shell=10*n,agent=10*n+1,nonce=str(n)*32))
    # The fake credential never reaches a real connection or process command line.
    def forbidden(*args,**kwargs):
        pytest.fail('unapproved action')
    monkeypatch.setattr(socket,'getaddrinfo',forbidden)
    monkeypatch.setattr(socket,'create_connection',forbidden)
    sent=[]
    original=subprocess.Popen
    def launch(cmd,**kw):
        assert cmd[1:5]==['-I','-S','-B','-c'] and cmd[5]==smoke_secret._CHILD
        assert MARK not in repr((cmd,kw)) and kw['stderr']==subprocess.DEVNULL
        assert not set(kw['env'])-{'SystemRoot'}
        model=MODELS[len(sent)]
        sent.append(model)
        guard=CHILD.replace('AUTH_HASH',repr(sha256(('Bearer '+MARK).encode())))
        guard=guard.replace('EXPECTED_MODEL',repr(model))
        return original(cmd[:-1]+[guard+cmd[-1]],**kw)
    monkeypatch.setattr(subprocess,'Popen',launch)
    inputs=[]
    monkeypatch.setattr(smoke_secret,'_console',lambda: inputs.append('masked') or MARK)
    prompts=[]
    monkeypatch.setattr(actions,'prompt_count',lambda a,*rest:prompts.append(a))
    virtual={}
    def save(path,raw):
        assert path==root/'state'/'count-only.json' and path not in virtual
        virtual[path]=raw
    original_load=actions.load_grant
    def read(path,cls):
        if path in virtual:
            assert cls is CountGrant
            return actions.decode_grant(virtual[path],cls)
        return original_load(path,cls)
    monkeypatch.setattr(actions,'write_new',save)
    monkeypatch.setattr(actions,'load_grant',read)
    monkeypatch.setattr(actions,'os',SimpleNamespace(path=SimpleNamespace(
        lexists=lambda p:p in virtual or os.path.lexists(p))))
    def command(name,live=False,pid=1):
        out=dict(commit=HEAD,gates={'WINDOWS_BOOTSTRAP':'PASS','WINDOWS_NATIVE_ACL':'PASS'},
                 offline_validation='PASS',venv=True)
        actions.setup(root,HEAD,False,out)
        args=SimpleNamespace(action=name,lane='live' if live else 'offline',expected=HEAD,
                             host_pid=pid,stage=None,model=None)
        actions.commands(root,args,out,lambda:True)
        return out

    actions.setup(root,HEAD,True,{})
    assert (old/'runtime.id').read_bytes()==b'previous'
    assert command('CountOnlyPlan')['count_plan']['max_counts']==4
    with pytest.raises(Stop,match='WINDOWS_PERSISTENCE'):
        command('CountOnlyApprove',True)
    assert command('SmokeDryRun')['smoke']['full_replay']
    assert command('PersistenceStart')['windows_persistence']=='PENDING'
    assert command('PersistenceVerify',pid=2)['windows_persistence']=='PASS'
    with pytest.raises(Stop,match='APPROVAL_REQUIRED'):
        command('CountOnlyRun',True)
    assert not inputs and not sent and not virtual
    assert command('CountOnlyApprove',True)['count_only']['approval']=='VALID'
    assert not inputs and not sent
    status=command('CountOnlyStatus')
    assert status['count_only']['readiness']=='READY_FOR_CONFIRMATION'
    assert status['smoke_readiness']['GENERATION_READINESS']=='BLOCKED'
    assert status['smoke_readiness']['GENERATION_COST_BOUND']=='UNVERIFIED'
    with pytest.raises(Stop,match='APPROVAL_EXISTS'):
        command('CountOnlyApprove',True)
    with pytest.raises(Stop,match='EXPLICIT_SCOPE'):
        command('CountOnlyRun')
    result=command('CountOnlyRun',True)
    assert sent==list(MODELS) and inputs==['masked'] and prompts==['APPROVE COUNT_ONLY','RUN COUNT_ONLY']
    assert result['actual_api_requests']==4 and result['actual_cost_usd']==0  # intercepted HTTP
    assert result['count_report']['generation_requests']==0
    assert [r['input_tokens'] for r in result['count_report']['observations']]==[42]*4
    assert result['count_report']==command('CountOnlyReconcile')['count_report']
    export=command('ExportCountReport')
    assert export['count_report']==result['count_report']
    assert command('ExportCountReport')['export']==export['export']
    with pytest.raises(Stop,match='SCOPE_COMPLETE'):
        command('CountOnlyRun',True)
    assert sent==list(MODELS) and inputs==['masked']
    assert not (root/'state'/'count-only.json').exists()
    assert MARK not in repr((virtual,result,export,caplog.text,capsys.readouterr()))
    for f in root.rglob('*'):
        if f.is_file():
            assert MARK.encode() not in f.read_bytes()
    assert list(old.iterdir())==[old/'runtime.id'] and (old/'runtime.id').read_bytes()==b'previous'


@pytest.mark.parametrize('path',[transport.PATH,'/v1/chat/completions','/v1/models','/v1/files',
                                 '/v1/batches','//other','https://api.openai.com/v1/responses/input_tokens',
                                 '/v1/responses/input_tokens?redirect=1','http://malformed'])
def test_count_channel_cannot_redirect(path,monkeypatch):
    def unexpected(*a,**kw):
        pytest.fail('child or credential reached')
    monkeypatch.setattr(subprocess,'Popen',unexpected)
    monkeypatch.setattr(smoke_secret,'_console',unexpected)
    with pytest.raises(Stop,match='ENDPOINT'):
        smoke_secret._pipe(path,1,MARK,count_only=True)
    with pytest.raises(Stop,match='ENDPOINT'):
        smoke_secret.WindowsChannel.permit(None,'attempt',1,path,b'x')
    with pytest.raises(Stop,match='ENDPOINT'):
        smoke_secret.WindowsChannel.send(None,path,b'x',1,None)


@pytest.mark.parametrize('length,payload,reason',[(10,b'x','DISCONNECT'),(2**22,b'x','SIZE'),
                                                 (None,b'x'*(2**20+1),'SIZE')])
def test_truncated_or_oversize(length,payload,reason):
    def header(k,default=None):
        return str(length) if k=='Content-Length' and length is not None else default
    attempts=[]
    class Fake:
        def __init__(self,host,timeout):
            self.sock=self
        def connect(self): pass
        def request(self,method,path,**kw): attempts.append((method,path))
        def getresponse(self): return SimpleNamespace(getheader=header,read=lambda n:payload)
        def set_debuglevel(self,n): pass
        def settimeout(self,n): pass
        def close(self): pass
    with pytest.raises(Stop,match=reason):
        transport._post(b'{}',lambda:MARK,Fake,lambda:3,transport.COUNT)
    assert attempts==[('POST','/v1/responses/input_tokens')]


def test_host_guard_precedes_connection(monkeypatch):
    monkeypatch.setattr(transport,'HOST','other')
    with pytest.raises(Stop,match='ENDPOINT'):
        transport._post(b'{}',None,None,None,transport.COUNT)


def test_cancelled_prompt_does_not_create_authority(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT/'scripts/windows'))
    import smoke_actions
    monkeypatch.setattr(smoke_actions.sys,'stdin',SimpleNamespace(isatty=lambda:True))
    monkeypatch.setattr(smoke_actions.sys,'stderr',SimpleNamespace(
        isatty=lambda:True,write=lambda s:None,flush=lambda:None))
    monkeypatch.setattr('builtins.input',lambda:'no')
    with pytest.raises(Stop,match='CANCELLED'):
        smoke_actions.prompt_count('APPROVE COUNT_ONLY',{},'x',0)


def test_versioned_install_before_any_legacy_write(tmp_path,monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT/'scripts/windows'))
    import agent
    old=tmp_path/'AI-Chem-B2-1'
    create_private(old)
    write_new(old/'runtime.id',b'previous')
    monkeypatch.setattr(agent,'WIN',True)
    monkeypatch.setattr(agent,'source',lambda _: (HEAD,'synthetic'))
    monkeypatch.setattr(agent,'runtime',lambda *args:pytest.fail('legacy write'))
    with pytest.raises(Stop,match='VERSIONED_ROOT'):
        agent.main(SimpleNamespace(action='InitializePersistent',runtime=str(old),expected=HEAD),{})
    assert (old/'runtime.id').read_bytes()==b'previous'


@pytest.mark.parametrize('issue',['no_expected','wrong_stage','model','offline'])
def test_explicit_count_action_required(monkeypatch,issue):
    monkeypatch.syspath_prepend(str(ROOT/'scripts/windows'))
    import agent
    monkeypatch.setattr(agent,'WIN',True)
    monkeypatch.setattr(agent,'source',lambda *_:pytest.fail('must stop before source'))
    args=SimpleNamespace(action='CountOnlyRun',expected=HEAD,lane='live',stage=None,model=None,host_pid=1)
    setattr(args,*{'no_expected':('expected',None),'wrong_stage':('stage','S2'),
                   'model':('model',MODELS[0]),'offline':('lane','offline')}[issue])
    with pytest.raises(Stop,match='EXPLICIT_SCOPE'):
        agent.main(args,{})
