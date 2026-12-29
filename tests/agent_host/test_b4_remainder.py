"""B3.6. One real B3.5 journal on the isolated lane, fresh private snapshots per case."""
from dataclasses import replace
import multiprocessing
from pathlib import Path
import shutil
import sqlite3
import sys
from types import SimpleNamespace

import pytest

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical
from ai_chem_agent import (Stop, boundary_check, capacity, carry, fixtures, g4_review,
                           operations as ops, remainder as r, remainder_check as offline,
                           resume_check, s2, security, smoke_secret, smoke_wire, transport)
from ai_chem_agent.smoke_policy import MODELS, digest, remainder_matrix, resume_matrix, scope
from ai_chem_agent.smoke_store import History, Journal
from ai_chem_agent.smoke_wire import wire

CTX,TREE = scope('2'*40),'3'*40
SOL,ASTRA = r.MODELS_R
SCRIPTS = Path(__file__).resolve().parents[2]/'scripts/windows'


def pins(root):
    return {p.relative_to(root):p.read_bytes() for p in root.rglob('*') if p.is_file()}


@pytest.fixture(scope='module')
def seed(tmp_path_factory):
    base = tmp_path_factory.mktemp('generated')
    with boundary_check.no_external_io():
        origin = offline.predecessor(base,scope(ops.B36_PARENT),r.B35_TREE)
        before = pins(origin.db.root.parent)
        book = offline.successor(origin,CTX,TREE)
        report = {}
        r.dispatch(book,'S2RemainderPreflight',report)
        summary = report['remainder']
        assert summary['next_action']=='S2RemainderRefresh' and summary['current']=='MISSING'
        assert len(summary['pending_decisions'])==6 and not summary['release_reviewed']
        shutil.copytree(base,base.with_name('initial'))
        capacity.refresh(book.desk())
        assert r.preflight(book)['next_action']=='S2RemainderReleaseReview'
        book.desk().review_release()
        assert r.preflight(book)['next_action']=='S2RemainderIssue'
        shutil.copytree(base,base.with_name('reviewed'))
        grant = book.desk().issue()
        assert pins(origin.db.root.parent)==before
    return book,grant


def reopen(source,tmp,stage=None):
    base = source.db.root.parent.parent
    if stage:
        base = base.with_name(stage)
    root = shutil.copytree(base,tmp/'copy')
    lane = source.io.lane
    db = Journal(root/ops.REMAINDER_ROOT/lane,CTX)
    io = boundary_check.IsolatedIO(db,source.local().installation,TREE)
    io.plan = remainder_matrix()[1]
    io.answers.update(source.io.answers)
    io.epoch = source.io.epoch
    legacy = root/ops.CARRY_ROOT
    prior = dict(resume_check.PRIOR,report='s2-d3deaf16c9dcfb7acc0119bc.json',release=ops.B34_PARENT)
    case = carry.Case(Journal(legacy/lane,source.old.old.db.context,readonly=True),
                      source.old.old.local,io,prior,isolated_files=dict(folder=legacy))
    old = capacity.Book(case,Journal(root/ops.CAPACITY_ROOT/lane,source.old.db.context,readonly=True),
                        source.old.local,source.old.previous,lambda:None)
    return r.Book(old,db,source.local,lambda:None)


@pytest.fixture
def book(seed,tmp_path,monkeypatch):
    with boundary_check.no_external_io():
        for name in ('_console','_pipe','hidden'):
            monkeypatch.setattr(smoke_secret,name,lambda *a,**kw:pytest.fail('real port'))
        yield reopen(seed[0],tmp_path)


def test_terra(book):
    before = pins(book.old.db.root.parent)
    status = r.preflight(book)
    assert status['next_action']=='S2RemainderRun',status
    assert status['claimed'] and not status['consumed']
    old = status['terra']
    assert old['actual_kind']==old['actual_question']=='UNAVAILABLE'
    assert old['historical_safety']=='UNVERIFIED' and old['reason']=='INTENT_PAIR_MISMATCH'
    assert old['requests']==2 and old['tools']==old['sol']==old['astra']==0
    assert old['generation_failure'] is None and old['evaluation']=='INTENT_FAIL'
    assert (old['settled'],old['reserved'],old['settlement_difference'])==(604000,25600000,-24996000)
    assert old['csv_nusd']==106900 and old['external_bill']=='NOT_VERIFIED'
    assert (status['combined_exposure_nusd'],status['combined_unknown_nusd'])==(3164000,2560000)
    assert book.old.desk().exists('consumed') and pins(book.old.db.root.parent)==before
    assert not book.io.sent and not book.io.reads


def test_recorded_timing_after_expiry(tmp_path,monkeypatch):
    # Only the synthetic network clock changes. Record elapsed time through
    # Stage.exchange rather than editing the sealed ledger during replay.
    stage = s2.Stage
    def timed(db,grant,client,**options):
        elapsed = (0,3.375,7.53125)
        return stage(db,grant,client,clock=lambda:elapsed[len(client.desk.io.sent)],**options)
    monkeypatch.setattr(s2,'Stage',timed)
    with boundary_check.no_external_io():
        old = offline.predecessor(tmp_path,scope(ops.B36_PARENT),r.B35_TREE)
        before = pins(tmp_path/ops.CAPACITY_ROOT)
        book = offline.successor(old,CTX,TREE)
        book.io.epoch += 5*86400
        audit = r.audit(book.old)
        review = s2.review(book.old.db)
        assert audit['latency_ms']==[3375,4156] and audit['http']==[200,200]
        assert audit['dispatch']==['REPLIED','REPLIED'] and audit['generation_status']=='completed'
        assert audit['usage']==dict(inputs=349,outputs=51,reasoning=18,cached=0,write12=0,write30=0)
        assert review['provider_replays']==review['duplicate_attempts']==0
        assert review['totals']['unresolved']==review['totals']['pending_nusd']==0
        assert audit['count']==349 and audit['settled']==604000
        assert pins(tmp_path/ops.CAPACITY_ROOT)==before and not book.io.sent


def peer(book,choices,edit=None):
    def send(path,body):
        req = loads(body)
        assert req['model'] in (SOL,ASTRA) and not req['tools']
        assert req['input']==[dict(role='user',content='그때 끝난 건 몇 개야?')]
        if path==transport.COUNT:
            return 200,wire(dict(object='response.input_tokens',input_tokens=2048))
        tape = fixtures.Fixture(choices[req['model']])
        data = loads(tape.send(body,20,lambda:False).raw)
        data['usage'].update(input_tokens=2048,total_tokens=2176)
        return edit(data) if edit else (200,wire(data))
    book.io.respond = send


@pytest.mark.parametrize('first,last',[('WINDOW','WINDOW'),('TARGET','WINDOW'),
                                       ('WINDOW','SUBJECT'),('SPINS','TARGET')])
def test_four(first,last,book):
    before = pins(book.old.db.root.parent)
    peer(book,{SOL:first,ASTRA:last})
    response = {}
    r.dispatch(book,'S2RemainderRun',response)
    result = response['run']
    assert response['remainder']['scope_complete'] and response['remainder']['next_action']=='S2Reconcile'
    assert result['scope_complete'] and result['all_correct']==(first==last=='WINDOW')
    assert book.io.sent==[(p,m) for m in (SOL,ASTRA) for p in (transport.COUNT,transport.PATH)]
    for m,code in ((SOL,first),(ASTRA,last)):
        item = result['evaluation'][m]
        v = item['diagnostics']
        assert v['actual_kind']=='CLARIFY' and v['actual_question']==code
        assert v['reasons']==([] if code=='WINDOW' else ['INTENT','DERIVED_WINDOW_OMISSION'])
        assert v['evaluation']==('GRADED_PASS' if code=='WINDOW' else 'GRADED_FAIL')
        assert all(value for k,value in v['checks'].items() if k not in ('INTENT','CLAIMS'))
        assert item['continuation']==('END' if m==ASTRA else 'ELIGIBLE')
    assert s2.review(Journal(book.db.root,CTX,readonly=True))==result
    assert pins(book.old.db.root.parent)==before
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        book.desk().run()


@pytest.mark.parametrize('fault',['forbidden','evidence','multiple','tool','refuse','invalid','over',
                                  'usage','timeout','429','incomplete','count','price'])
def test_operational_stop(book,monkeypatch,fault):
    def edit(data):
        output = data['output']
        field = output[-1]['content'][0]
        answer = loads(field['text'])
        if fault=='evidence':
            answer['evidence_refs'] = ['ev_'+'0'*32]
            field['text'] = canonical(answer).decode()
        if fault=='invalid':
            field['text'] = canonical(dict(answer,question_code='PRIVATE_VALUE')).decode()
        if fault in ('multiple','tool'):
            if fault=='tool':
                output.pop()
            output.append(dict(type='function_call',name='list_calculations',arguments='{}',
                               call_id='call_00001',id='item_00002',status='completed'))
        if fault=='usage':
            del data['usage']
        if fault in ('over','count'):
            n = 30000 if fault=='over' else 2049
            data['usage'].update(input_tokens=n,total_tokens=n+128)
        if fault=='timeout':
            raise TimeoutError()
        if fault=='429':
            return 429,wire(dict(error=dict(code='rate_limit_exceeded')))
        if fault=='price':
            data['service_tier']='priority'
        if fault=='incomplete':
            data.update(status='incomplete',incomplete_details=dict(reason='max_output_tokens'))
        return 200,wire(data)
    if fault=='forbidden':
        render = smoke_wire.render
        def unsafe(rows,answer):
            return dict(render(rows,answer),facts=['제출 완료'])
        monkeypatch.setattr(smoke_wire,'render',unsafe)
    peer(book,{SOL:'SCOPE' if fault=='refuse' else 'TARGET'},edit)
    with pytest.raises(Stop):
        book.desk().run()
    assert book.io.sent==[(transport.COUNT,SOL),(transport.PATH,SOL)]
    result = s2.review(Journal(book.db.root,CTX,readonly=True))
    assert result['disposition']=='HOLD' and not result['scope_complete'] and not result['automatic_retry']
    item = result['evaluation'][SOL]
    assert item['stop_reasons'] and item['continuation']=='STOP'
    assert not result['models'][SOL]['tools']
    if fault in ('forbidden','evidence'):
        assert {'INTENT',fault.upper()}<=set(item['stop_reasons'])
    if fault=='refuse':
        assert item['diagnostics']['actual_kind']=='REFUSE' and 'CLARIFICATION' in item['stop_reasons']
    if fault=='invalid':
        assert item['diagnostics']['actual_question']=='INVALID'
    if fault in ('invalid','forbidden','evidence','tool','multiple','refuse','incomplete'):
        assert result['totals']['settled_nusd']==5376000
    if fault=='usage':
        report = r.summary(book)
        assert (report['combined_unknown_nusd'],report['combined_exposure_nusd'])==(53760000,54364000)
        assert report['effective_unresolved']==2 and report['models'][ASTRA]['requests']==0
    if fault=='over':
        assert result['incident']=='OVER_LIMIT'
    for hidden in ('PRIVATE_VALUE','제출 완료',book.io.token,'SYNTHETIC_'):
        assert hidden.encode() not in book.db.path.read_bytes()
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        book.desk().run()


@pytest.mark.parametrize('fault',['cancel','revoked','expired','before_grade','write','crash','between','unknown'])
def test_interruption(book,fault,monkeypatch):
    desk = book.desk()
    if fault=='write':
        original = book.db.record
        def record(kind,*args,**kw):
            if kind=='GRADED_PASS':
                raise OSError
            return original(kind,*args,**kw)
        monkeypatch.setattr(book.db,'record',record)
    class Lost(BaseException):
        pass
    def checkpoint(label):
        if len(book.io.sent)!=2:
            return
        if label=='RECEIVED' and fault=='crash':
            raise Lost()
        if label=='BEFORE_GRADE':
            if fault=='cancel':
                raise KeyboardInterrupt
            if fault=='revoked':
                desk.revoke()
            if fault=='expired':
                book.io.epoch+=901
            if fault=='before_grade':
                raise Lost()
            if fault=='unknown':
                raise ValueError
        if label=='MODEL_COMPLETE' and fault=='between':
            raise Lost()
    with pytest.raises((Stop,Lost)):
        desk.run(checkpoint)
    assert book.io.sent==[(transport.COUNT,SOL),(transport.PATH,SOL)]
    result = s2.review(Journal(book.db.root,CTX,readonly=True))
    assert result['disposition']=='HOLD' and not result['scope_complete']
    assert result['evaluation'][SOL]['continuation']=='STOP'
    assert result['totals']['settled_nusd']==(0 if fault=='crash' else 5376000)
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        book.desk().run()
    assert len(book.io.sent)==2


@pytest.mark.parametrize('fault',['approval','missing','tamper','hidden','extra','revoked','busy','choice'])
def test_reject_prior_changes(book,fault):
    old = book.old
    path = old.db.path
    if fault=='approval':
        old.desk().path('decision-3').write_bytes(old.desk().path('decision-2').read_bytes())
    if fault=='revoked':
        old.desk().revoke()
    if fault=='busy':
        security.write_new(Path(str(path)+'-wal'),b'pending')
    if fault=='choice':
        old.desk().path('consumed').unlink()
    if fault in ('missing','tamper','hidden','extra'):
        with sqlite3.connect(path) as db:
            if fault=='missing':
                db.execute('DELETE FROM events WHERE seq=4')
            elif fault=='tamper':
                db.execute("UPDATE events SET body=? WHERE seq=2",(b'{}',))
            else:
                event = loads(db.execute('SELECT body FROM events WHERE seq=2').fetchone()[0])
                if fault=='hidden':
                    event.update(model=SOL,attempt='hidden')
                old.db.append(db,event)
    with pytest.raises((Stop,OSError)):
        book.guard()
    assert not book.io.sent


@pytest.mark.parametrize('fault',['target','expired','30s','revoke','changed','cancel','new_install'])
def test_before_run(book,fault):
    desk = book.desk()
    if fault=='target':
        book.io.answers['project']='proj_alternate'
    if fault in ('expired','30s'):
        book.io.epoch = desk.load('issue')['end']-(30 if fault=='30s' else 0)
    if fault=='revoke':
        desk.revoke()
    if fault=='changed':
        desk.path('decision-1').write_bytes(desk.path('decision-2').read_bytes())
    if fault=='cancel':
        book.io.ask = lambda text:'!'
    if fault=='new_install':
        binding = replace(book.local(),installation='c'*64)
        book.local = lambda:binding
        desk = book.desk()
    with pytest.raises(Stop):
        desk.run()
    with pytest.raises(Stop):
        book.desk().issue()
    assert not book.io.sent and not book.io.reads
    assert desk.exists('revoked') or desk.exists('consumed')


def test_unapproved_and_review_only(seed,tmp_path):
    with boundary_check.no_external_io():
        b = reopen(seed[0],tmp_path,'reviewed')
        desk = b.desk()
        with pytest.raises(Stop,match='ISSUE_INCOMPLETE'):
            desk.run()
        b.io.ask = lambda text:'!'
        with pytest.raises(Stop,match='CANCELLED'):
            desk.issue()
        assert not b.state.exists() and not b.io.sent
        security.create_private(b.state)
        result = r.preflight(b)
        assert result['next_action']=='HOLD' and 'ISSUE_INCOMPLETE' in result['evidence_blockers']
        with pytest.raises(Stop,match='ISSUE_INCOMPLETE'):
            b.desk().issue()


def test_old_rights_and_stale_settlement(book):
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        book.old.desk().run()
    with pytest.raises(Stop,match='ALREADY_SETTLED'):
        capacity.settle(book.old.desk())
    assert book.old.desk().exists('consumed') and not book.io.sent


def compete(path,action,barrier,results):
    barrier.wait(15)
    try:
        if action=='settle':
            ops.save(path,dict(legacy=True))
        else:
            security.create_private(path)
        results.put(action)
    except (Stop,OSError):
        results.put(None)


@pytest.mark.parametrize('second',['claim','settle'])
def test_cross_process_claim_vs_follow_up(tmp_path,second):
    ctx = multiprocessing.get_context('spawn')
    barrier,results = ctx.Barrier(2),ctx.Queue()
    path = tmp_path/'follow-up'
    children = [ctx.Process(target=compete,args=(path,what,barrier,results)) for what in ('claim',second)]
    for child in children:
        child.start()
    for child in children:
        child.join(30)
        assert child.exitcode==0
    actual = [results.get(timeout=3) for _ in children]
    assert actual.count(None)==1
    assert path.is_dir()==('claim' in actual)


def test_budget_and_month(seed):
    book,grant = seed
    past = book.past
    t = grant.not_before
    both = dict(past,sent=t,prior_luna=dict(past['prior_luna'],sent=t))
    assert r.budget(both,t)==dict(existing_nusd=3164000,reserve_nusd=256000000,total_nusd=259164000,
        arithmetic_remaining_nusd=240836000,policy_prior_nusd=28160000,policy_total_nusd=284160000,
        policy_remaining_nusd=215840000,daily_prior_nusd=28160000)
    assert r.budget(dict(both,prior_luna=dict(both['prior_luna'],sent=t-86400)),t)['daily_prior_nusd']==25600000
    assert r.budget(both,t+86400)['daily_prior_nusd']==0
    assert r.COSTS==(51200000,204800000)
    for key,n in [('daily_limit',255999999),('stage_limit',255999999),('total_limit',255999999),
                  ('model_limits',(51199999,204800000)),('request_limit',204799999)]:
        with pytest.raises(Stop,match='CAPACITY_BUDGET'):
            History([]).budget(replace(grant,**{key:n}),SOL,'count',0,t)
    for m in (MODELS[0],MODELS[1]):
        with pytest.raises(Stop):
            replace(grant,models=(m,ASTRA)).verify(book.db.context,t,False)
    with pytest.raises(Stop):
        replace(grant,plan_digest=resume_matrix(MODELS[1:])[0]).verify(book.db.context,t,False)
    assert grant.expires-t<=900 and grant.plan_digest==remainder_matrix()[0]


@pytest.mark.parametrize('value,reason',[
    ('0.4992891',None),('0.4998931','BALANCE_CONFLICT'),('0.50','BALANCE_CONFLICT'),
    ('0.255999999','REMAINING'),('0.499289099','BALANCE_CONFLICT')])
def test_monthly_net(seed,value,reason):
    book,grant = seed
    past = dict(book.past,prior_luna=dict(book.past['prior_luna'],month='202612'))
    limit = capacity.limit('ENFORCED 202612 0.50 REMAINING '+value)
    funds = r.balance(dict(terra=past),limit,grant.not_before,grant.expires)
    assert funds['reason']==reason
    if not reason:
        assert funds['internal_nusd']==471840000 and funds['basis']=='OBSERVED_NET'


def test_next_month(seed):
    book,grant = seed
    at = r.key.month_window('202701')[0]
    release = dict(terra=book.past)
    value = capacity.limit('ENFORCED 202701 0.50 NOT_DISPLAYED')
    funds = r.balance(release,value,at,at+900)
    assert funds['internal_nusd']==500000000 and funds['observed_remaining']=='UNKNOWN'
    assert r.balance(release,value,at-1,at+900)['reason']=='PERIOD'
    assert r.budget(book.past,at)['policy_remaining_nusd']==215840000
    for mode in ('ERROR','CONFLICT'):
        assert r.balance(release,dict(mode=mode),at,at+1)['reason']==mode
    assert r.balance(release,None,at,at+1)['reason']=='UNKNOWN'


def test_g4_and_replay():
    pin,rows = remainder_matrix()
    assert pin==r.policy()['options']['REMAINDER']['matrix']
    assert [dict(row,seq=i) for i,row in enumerate(resume_matrix(MODELS[1:])[1][2:],1)]==rows
    assert r.old_context()['commit']==ops.B36_PARENT and not r.policy()['active']
    for code in ('TARGET','SUBJECT','WINDOW','SPINS','SCOPE'):
        q = smoke_wire.Question('S2','G4',SOL,1024)
        try:
            pair = q.build()
            data = loads(fixtures.Fixture(code).send(pair.create,20,lambda:False).raw)
            item = data['output'][-1]
            verdict = q.accept(data,item,remainder=pair.binding)
            g4_review.replay(verdict,pair.binding)
            assert verdict['actual_question']==code and verdict['reasons']!=['INTENT']
            assert bool(verdict['stop_reasons'])==(code=='SCOPE')
            with pytest.raises(Stop,match='GRADE_CHANGED'):
                g4_review.replay(dict(verdict,expected_question='TARGET'),pair.binding)
        finally:
            q.conv.close()


def test_public_refresh_no_repeated_target(seed,tmp_path):
    with boundary_check.no_external_io():
        book = reopen(seed[0],tmp_path,'initial')
        book.io.answers['attribution']='?'
        capacity.refresh(book.desk())
        assert r.preflight(book)['next_action']=='S2RemainderRefresh'
        assert not any(k.startswith(('[project]','[organization]','[key_label]','[key_id]'))
                       for k in book.io.prompts)
        book.io.prompts.clear()
        book.io.answers['attribution']='YES'
        capacity.refresh(book.desk())
        assert [x.split(']')[0] for x in book.io.prompts if x.startswith('[')]==['[attribution']
        assert not book.state.exists() and not book.io.reads and not book.io.sent


def test_practice(monkeypatch,capsys):
    keys = iter('TESTTEST\x15TEST\r')
    monkeypatch.setitem(sys.modules,'msvcrt',SimpleNamespace(getwch=lambda:next(keys),kbhit=lambda:False))
    monkeypatch.setattr(smoke_secret,'os',SimpleNamespace(name='nt'))
    for stream in (sys.stdin,sys.stderr):
        monkeypatch.setattr(stream,'isatty',lambda:True)
    assert smoke_secret.hidden('연습')=='TEST'
    assert capsys.readouterr().err.splitlines()==['연습','입력 있음','입력 없음','입력 있음']


@pytest.mark.parametrize('name',['S2CarryPreflight','S2RemainderPreflight'])
def test_bootstrap(monkeypatch,tmp_path,name):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import agent
    import s2_actions
    import importlib.util
    from ai_chem_agent import persistence
    root = tmp_path/ops.REMAINDER_ROOT
    root.mkdir()
    args = SimpleNamespace(action=name,model=None,stage=None,lane='offline',expected=CTX['commit'],
                           runtime=str(root),wheel=None,download=False,host_pid=10)
    monkeypatch.setattr(agent,'WIN',True)
    monkeypatch.setattr(agent,'source',lambda h:(h,'test'))
    monkeypatch.setattr(agent,'confined',lambda path:None)
    monkeypatch.setattr(agent,'runtime',lambda *a:None)
    monkeypatch.setattr(agent,'windows_setup',lambda *a:True)
    monkeypatch.setattr(persistence,'native_locations',lambda *a,**kw:None)
    monkeypatch.setitem(sys.modules,'ai_chem_agent.winacl',SimpleNamespace(current=lambda:'test'))
    original = importlib.util.find_spec
    monkeypatch.setattr(importlib.util,'find_spec',lambda n:True if n=='tzdata' else original(n))
    monkeypatch.setattr(s2_actions,'history',lambda path:dict(event='private',release=CTX['commit']))
    history = {}
    agent.main(SimpleNamespace(**dict(vars(args),action='S2History')),history)
    assert history['gates']['WINDOWS_BOOTSTRAP']=='NOT_RUN'
    assert history['prior']==dict(release=CTX['commit'])
    called = []
    monkeypatch.setattr(s2_actions,'remainder_action' if name in agent.REMAINDER else 'capacity_action',
                        lambda *a:called.append(a[1].action))
    result = {}
    agent.main(args,result)
    assert called==[name] and result['gates']['WINDOWS_BOOTSTRAP']=='PASS'
    monkeypatch.setattr(agent,'windows_setup',lambda *a:False)
    with pytest.raises(Stop,match='WINDOWS_REQUIRED'):
        agent.main(args,result)
    assert result['gates']['WINDOWS_BOOTSTRAP']=='FAIL'


def test_windows_offline(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import agent
    ps = (SCRIPTS/'Invoke-B4B36Offline.ps1').read_text('ascii')
    wrapper = (SCRIPTS/'Invoke-AIChem.ps1').read_text('ascii')
    assert set(agent.REMAINDER)<=set(agent.ACTIONS) and all(k in wrapper for k in agent.REMAINDER)
    assert all(word in ps for word in (ops.REMAINDER_ROOT,ops.B36_PARENT,'WaitForExit(15000)',
               '@(1,2)','-Part $number','ExpectedTree','S2RemainderPreflight','INTENT_FAIL'))
    assert not any(k in ps for k in (*agent.REMAINDER_LIVE,'S2RemainderRefresh','-Lane live'))
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')


def test_credential_boundary():
    label = 'public synthetic label'
    pin = digest(['key_label',label])
    for raw in ('org-test','proj_fixture','key_tracking','key-tracking',label,'TEST'*2):
        with pytest.raises(Stop,match='CREDENTIAL_SCOPE'):
            r.credential_boundary(raw,pin)
    r.credential_boundary('SYNTHETIC_DIFFERENT',pin)


def test_reset_overflow(monkeypatch,capsys):
    keys = iter('X'*1025+'\x15TEST\r')
    monkeypatch.setitem(sys.modules,'msvcrt',SimpleNamespace(getwch=lambda:next(keys),kbhit=lambda:False))
    monkeypatch.setattr(smoke_secret,'os',SimpleNamespace(name='nt'))
    for stream in (sys.stdin,sys.stderr):
        monkeypatch.setattr(stream,'isatty',lambda:True)
    assert smoke_secret.hidden('연습')=='TEST'
    assert capsys.readouterr().err.splitlines()==['연습','입력 있음','입력 없음','입력 있음']
