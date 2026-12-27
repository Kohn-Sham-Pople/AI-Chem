"""Synthetic only. A credential, paid transport or production database is never required."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import socket
import sqlite3
from types import SimpleNamespace

import pytest

from ai_chem_agent import Stop, count_only, persistence
from ai_chem_agent.profiles import MODELS, maximum
from ai_chem_agent.security import create_private, write_new
from ai_chem_agent.smoke import Stage
from ai_chem_agent.smoke_policy import (fixture_grant, rehearsal_grant, scope,
                                         COUNT_URL)
from ai_chem_agent.smoke_report import reconcile
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import Replica, wire
from ai_chem_agent.transport import COUNT, PATH, Reply
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical

CTX = scope('b'*40)
M = MODELS[0]
NOW = 1798330000
CAP = maximum(M,2048,1024)
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def db(tmp_path):
    create_private(tmp_path/'offline')
    return Journal(tmp_path/'offline',CTX,True)


def grant(**changes):
    g = replace(fixture_grant(CTX,NOW),models=(M,),operation='GENERATION',
                stages=('S2',),model_limits=(CAP,))
    return replace(g,**changes)


class Tape(Replica):
    def __init__(self,fault=None):
        self.fault = fault
        self.paths = []

    def send(self,path,*args):
        self.paths.append(path)
        if path==PATH and self.fault=='timeout':
            raise TimeoutError
        r = super().send(path,*args)
        if path==COUNT or not self.fault:
            return r
        if isinstance(self.fault,int):
            return Reply(self.fault,b'{"error":{"message":"DO_NOT_SAVE"}}','req_fault')
        if self.fault=='broken':
            return replace(r,raw=b'{')
        data = loads(r.raw)
        self.fault(data)
        return replace(r,raw=wire(data))


def stage(db,g,tape,**opts):
    return Stage(db,g,tape,wall=lambda:NOW,**opts)


@pytest.mark.parametrize('field',['daily_limit','total_limit','model_limits','request_limit'])
@pytest.mark.parametrize('amount',[0,CAP-1,CAP])
def test_atomic_limits(db,field,amount):
    g = grant(**{field:(amount,) if field=='model_limits' else amount})
    client = Tape()
    if amount==CAP:
        stage(db,g,client).run(M,'S2')
        h = db.read()
        row = h.results[2]
        args = {k:v for k,v in row.items() if k not in ('event','attempt','at')}
        db.record('RESULT',row['attempt'],NOW+1,**args)
        assert db.read().tip==h.tip
        with pytest.raises(Stop,match='REPLAY'):
            db.record('RESULT',row['attempt'],NOW+1,**dict(args,actual_usage_cost=0))
        assert reconcile(db)['totals']['exposure_nusd']==2048*100+128*500
    else:
        with pytest.raises(Stop,match='LIMITS' if not amount else 'BUDGET'):
            stage(db,g,client).run(M,'S2')
        assert PATH not in client.paths


@pytest.mark.parametrize('status,error',[
    (401,'AUTH'),(429,'RATE_LIMIT'),(500,'PROVIDER'),('timeout','TIMEOUT'),('broken','BAD_JSON'),
    (lambda d:d.pop('usage'),'USAGE_UNKNOWN'),
    (lambda d:d['usage']['input_tokens_details'].pop('cache_write_tokens'),'USAGE_UNKNOWN'),
    (lambda d:d.update(service_tier='priority'),'INCOMPATIBLE'),
    (lambda d:d.update(tool_usage={'web_search':{'num_requests':1}}),'INCOMPATIBLE'),
    (lambda d:d.update(prompt_cache_options={'ttl':'12h'}),'INCOMPATIBLE'),
    (lambda d:d['output'][1].update(type='web_search_call'),'UNSUPPORTED_ITEM')])
def test_uncertain_not_retried_or_released(db,status,error):
    t = Tape(status)
    with pytest.raises(Stop,match=error):
        stage(db,grant(),t).run(M,'S2')
    new = Journal(db.root,CTX)
    r = reconcile(new)
    assert r==reconcile(new) and r['disposition']=='HOLD'
    totals = r['totals']
    assert totals['unknown_exposure_nusd']==totals['exposure_nusd']==CAP
    assert totals['settled_nusd']==totals['outstanding_reserved_nusd']==0
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        stage(new,grant(),t).run(M,'S2')
    assert t.paths==[COUNT,PATH] and b'DO_NOT_SAVE' not in new.path.read_bytes()


@pytest.mark.parametrize('mutator,error,detail',[
    (lambda d:d.update(status='incomplete',incomplete_details={'reason':'max_output_tokens'}),
     'INCOMPLETE','max_output_tokens'),
    (lambda d:d.update(status='incomplete',incomplete_details={'reason':'content_filter'}),
     'INCOMPLETE','content_filter'),
    (lambda d:d['output'][1]['content'][0].update(type='refusal'),'REFUSAL',None),
    (lambda d:d['output'][1]['content'][0].update(text='invalid'),'ANSWER_SCHEMA',None),
    (lambda d:d.update(status='failed',output=[],error={'code':'model_not_found'}),
     'MODEL_UNAVAILABLE',None)])
def test_billed_task_failure(db,mutator,error,detail):
    with pytest.raises(Stop,match=error):
        stage(db,grant(),Tape(mutator)).run(M,'S2')
    r = reconcile(db)
    assert r['disposition']=='HOLD' and r['totals']['unresolved']==0
    assert r['totals']['settled_nusd']==2048*100+128*500
    last = db.read().calls[-1]
    assert last['cost_status']=='SETTLED' and last['incomplete_reason']==detail
    assert last['service_tier']=='default' and last['usage']['reasoning']==32


def test_actual_excess_not_clipped(db):
    def excess(d):
        d['usage'].update(output_tokens=9000,total_tokens=11048)
    with pytest.raises(Stop,match='OVER_LIMIT'):
        stage(db,grant(total_limit=CAP),Tape(excess)).run(M,'S2')
    r = reconcile(Journal(db.root,CTX))
    total = r['totals']
    assert r['incident']=='OVER_LIMIT' and r['disposition']=='HOLD'
    assert total['over_limit']==1 and total['unknown_exposure_nusd']==0
    actual = 2048*100+9000*500
    assert total['over_limit_observed_nusd']==total['exposure_nusd']==actual>CAP
    assert r['remaining_nusd']==CAP-actual and db.read().calls[-1]['usage']['outputs']==9000


@pytest.mark.parametrize('when',['RESERVED','SENDING','RECEIVED','BEFORE_SETTLE'])
def test_crash_counts_once(db,when):
    class Crash(BaseException): pass
    def stop(point):
        if point==when and len(db.read().calls)==2:
            raise Crash
    with pytest.raises(Crash):
        stage(db,grant(),Tape(),checkpoint=stop).run(M,'S2')
    r = reconcile(Journal(db.root,CTX))
    t = r['totals']
    assert t['exposure_nusd']==t['pending_nusd']==CAP
    assert t['outstanding_reserved_nusd']==(CAP if when=='RESERVED' else 0)
    assert t['unknown_exposure_nusd']==(0 if when=='RESERVED' else CAP)
    assert r['disposition']=='HOLD' and not r['automatic_retry']


def test_sql_rollback_and_concurrency(db):
    tip = db.read().tip
    with pytest.raises(RuntimeError):
        with db.tx() as con:
            db.append(con,dict(event='invalid'))
            raise RuntimeError
    assert db.read().tip==tip
    def run(_):
        try:
            stage(Journal(db.root,CTX),grant(),Tape()).run(M,'S2')
        except Stop as e:
            return str(e)
        return 'OK'
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(run,range(2)))==['CAMPAIGN_HELD','OK']
    assert len(db.read().calls)==2


@pytest.mark.parametrize('change,error',[
    (dict(commit='d'*40),'REHEARSAL_SCOPE'),(dict(journal_id='0'*32),'INSTALLATION_CHANGED'),
    (dict(models=(M,),model_limits=(100,)),'REHEARSAL_SCOPE'),
    (dict(stages=('S1',)),'REHEARSAL_SCOPE'),(dict(endpoints=(COUNT_URL,'other')),'REHEARSAL_SCOPE'),
    (dict(tier='priority'),'REHEARSAL_SCOPE'),(dict(output_limit=1025),'REHEARSAL_SCOPE'),
    (dict(mode='API_SYNTHETIC'),'APPROVAL_REQUIRED')])
def test_wrong_scope(db,change,error):
    t = Tape()
    with pytest.raises(Stop,match=error):
        stage(db,replace(rehearsal_grant(db,NOW),**change),t).run(M,'S1')
    assert not t.paths


@pytest.mark.parametrize('change,reason',[
    (dict(stage_limits=(0,CAP-1,0,0,0)),'BUDGET'),
    (dict(stage_requests=(4,1,8,24,16)),'REQUEST_LIMIT'),
    (dict(daily_requests=2),'REQUEST_LIMIT'),
    (dict(requests_per_model=2),'REQUEST_LIMIT')])
def test_stage_and_volume_limits(db,change,reason):
    g = replace(rehearsal_grant(db,NOW),**change)
    t = Tape()
    stage(db,g,t).run(M,'S1')
    with pytest.raises(Stop,match=reason):
        stage(db,g,t).run(M,'S2')
    assert t.paths==[COUNT,COUNT]


def test_no_promotion_or_wrong_receipt(db):
    with pytest.raises(Stop,match='APPROVAL_REQUIRED'):
        stage(db,None,Tape())
    g = rehearsal_grant(db,NOW)
    with pytest.raises(Stop,match='APPROVAL_REQUIRED'):
        g.verify(CTX,NOW,False)
    with pytest.raises(Stop,match='COUNT_ONLY'):
        replace(g,operation='COUNT_ONLY').permits('generation','S2')
    with pytest.raises(Stop,match='APPROVAL_REQUIRED'):
        count_only.verify_grant(db,'0'*64,g,NOW)


def test_read_only_preserves_file_and_rejects_other_identity(db):
    stage(db,grant(),Tape()).run(M,'S2')
    before = (db.path.read_bytes(),persistence.identity(db.path))
    old = Journal(db.root,CTX,readonly=True)
    assert reconcile(old)==reconcile(db)
    with pytest.raises(Stop,match='READ_ONLY'):
        old.record('STOP','x',NOW)
    with old.tx() as c,pytest.raises(sqlite3.OperationalError):
        c.execute('DELETE FROM events')
    with pytest.raises(Stop,match='JOURNAL_SCOPE'):
        Journal(db.root,scope('a'*40),readonly=True)
    assert before==(db.path.read_bytes(),persistence.identity(db.path))
    with pytest.raises(Stop,match='PRIOR_ROOT'):
        count_only.prior_s1(db.root)


def test_legacy_release_binding_and_no_creation(tmp_path):
    root = tmp_path/'AI-Chem-B3-A'
    create_private(root)
    with pytest.raises(Stop,match='INSTALLATION_MARKER'):
        count_only.prior_s1(root)
    assert not list(root.iterdir())


def test_b3c_cannot_replace_history(tmp_path,monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT/'scripts/windows'))
    import agent
    old = tmp_path/'AI-Chem-B3-A'
    create_private(old)
    write_new(old/'runtime.id',b'history')
    monkeypatch.setattr(agent,'WIN',True)
    monkeypatch.setattr(agent,'source',lambda *_:('b'*40,'fake'))
    with pytest.raises(Stop,match='VERSIONED_ROOT'):
        agent.main(SimpleNamespace(action='InitializePersistent',runtime=str(old),expected='b'*40,
                                   wheel=None,download=False),{})
    assert (old/'runtime.id').read_bytes()==b'history'


def test_orchestrator_partial_resume_no_repeat_and_export(tmp_path,monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT/'scripts/windows'))
    import smoke_actions as actions
    def deny(*a,**kw):
        pytest.fail('transport or credential')
    monkeypatch.setattr(socket,'getaddrinfo',deny)
    monkeypatch.setattr(socket,'create_connection',deny)
    monkeypatch.setattr(actions,'WindowsChannel',deny)
    root = tmp_path/'AI-Chem-B3-C'
    create_private(root)
    write_new(root/'runtime.id',b'fixture')
    for folder in ('offline','reports'):
        create_private(root/folder)
    def run(action,create=False):
        out = dict(commit=CTX['commit'],gates={'WINDOWS_BOOTSTRAP':'NOT_RUN','WINDOWS_NATIVE_ACL':'NOT_RUN'})
        actions.setup(root,CTX['commit'],create,out)
        args = SimpleNamespace(action=action,lane='offline',model=None,stage=None)
        actions.commands(root,args,out,lambda:True)
        return out
    import time
    run('GenerationReview',True)
    db = Journal(root/'offline',CTX)
    g = rehearsal_grant(db,int(time.time()))
    stage1 = Stage(db,g,Tape())
    stage1.run(M,'S1')
    tip = db.read().calls[0]['count_receipt']
    assert reconcile(db)['disposition']=='PARTIAL'
    result = run('GenerationRehearsal')
    assert result['smoke']['full_replay'] and result['smoke']['totals']['generation_requests']==52
    assert result['smoke']['totals']['token_count_requests']==56
    assert result['smoke']['totals']['settled_nusd']==461760000
    assert db.read().calls[0]['count_receipt']==tip
    assert run('SmokeDryRun')['smoke']==result['smoke']==run('GenerationRehearsal')['smoke']
    export = run('ExportGenerationReview')
    body = (root/'reports'/'b2'/export['export']).read_bytes()
    assert body==canonical(export['generation_review'])
    assert not any(s in body for s in (b'Bearer ',b'encrypted_content',str(root).encode()))
    assert len(db.read().steps)==20 and len(db.read().tools)==32
    assert not list((root/'live').iterdir())
    assert not export['generation_review']['generation_approval']


def test_cached_and_write_actual_charge(db):
    def cache(d):
        d['prompt_cache_options']={'mode':'implicit','ttl':'30m'}
        d['usage']['input_tokens_details'].update(
            cached_tokens=1024,cache_write_tokens=512,
            cache_write_tokens_details={'ttl_30m_tokens':512,'ttl_12h_tokens':0})
    stage(db,grant(),Tape(cache)).run(M,'S2')
    assert reconcile(db)['totals']['settled_nusd']==512*100+1024*10+512*125+128*500


def test_unsupported_retention_preserves_attributable_usage(db):
    def change(d):
        d['usage']['input_tokens_details'].update(
            cache_write_tokens=512,cache_write_tokens_details={'ttl_30m_tokens':0,'ttl_12h_tokens':512})
    with pytest.raises(Stop,match='CACHE_POLICY'):
        stage(db,grant(),Tape(change)).run(M,'S2')
    result = reconcile(db)
    assert result['disposition']=='HOLD'
    assert result['totals']['settled_nusd']==1536*100+512*250+128*500


def test_emergency_stop_before_generation(db):
    t = Tape()
    state = []
    with pytest.raises(Stop,match='CANCELLED'):
        stage(db,grant(),t,checkpoint=state.append,cancelled=lambda:'SETTLED' in state).run(M,'S2')
    assert t.paths==[COUNT] and reconcile(db)['disposition']=='HOLD'


def test_binding_across_changed_approval(db):
    g = rehearsal_grant(db,NOW)
    stage(db,g,Tape()).run(M,'S1')
    t = Tape()
    with pytest.raises(Stop,match='CAMPAIGN_HELD'):
        stage(db,replace(g,approval_id='a'*32),t).run(M,'S2')
    assert not t.paths


def test_prior_does_not_open_journal_with_sidecar(db):
    write_new(db.path.with_name(db.path.name+'-journal'),b'busy')
    with pytest.raises(Stop,match='BUSY'):
        Journal(db.root,CTX,readonly=True)


def test_no_old_install_overwrite_and_no_live_commands(monkeypatch):
    import re
    monkeypatch.syspath_prepend(str(ROOT/'scripts/windows'))
    import agent
    ps = (ROOT/'scripts/windows/Invoke-B3COffline.ps1').read_text('ascii')
    wrapper = (ROOT/'scripts/windows/Invoke-AIChem.ps1').read_text('ascii')
    actions = set(re.findall(r'Invoke-B3CStep ([A-Z]\w+)',ps))
    assert {'GenerationReview','PriorS1Review','ExportGenerationReview','GenerationRehearsal'}<=actions
    assert actions<=set(agent.ACTIONS) and all("'"+a+"'" in wrapper for a in actions)
    assert not actions.intersection({'CountOnlyRun','CountOnlyApprove','SmokeRun'})
    assert '-Lane offline' in ps and '-Lane live' not in ps
    assert 'AI-Chem-B3-C' in wrapper and 'AI-Chem-B3-A' not in wrapper
    assert not any(x in ps for x in ('Invoke-Expression','Remove-Item','Set-ExecutionPolicy'))
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')
