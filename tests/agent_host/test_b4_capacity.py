"""B3.5 replay, public observation, irreversible A and real orchestrator with a memory peer."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace

import pytest

from ai_chem_agent import (Stop, boundary_check, capacity as c, capacity_check, carry, evidence,
                           operations as ops, personal, resume_check as f, s2, settlement, smoke_secret)
from ai_chem_agent.security import create_private
from ai_chem_agent.smoke_policy import MODELS, digest, scope
from ai_chem_agent.smoke_store import Journal, History
from ai_chem_input.provenance import canonical

CTX = scope('4'*40)
HIDDEN = 'ENFORCED 202612 0.50 NOT_DISPLAYED'
NET = 'ENFORCED 202612 0.50 REMAINING '
SCRIPTS = Path(__file__).resolve().parents[2]/'scripts/windows'


@pytest.fixture
def book(tmp_path,request,monkeypatch):
    with boundary_check.no_external_io():
        for name in ('_console','_pipe','hidden'):
            monkeypatch.setattr(smoke_secret,name,lambda *a,**kw:pytest.fail('native input or transport'))
        yield capacity_check.sandbox(tmp_path,CTX,'2'*40,getattr(request,'param',0))


def command(book,name):
    out = {}
    c.dispatch(book,'S2Carry'+name,out)
    return out['capacity']


def ready(book):
    c.refresh(book.desk())
    desk = book.desk()
    desk.review_release()
    return desk


def test_windows(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import agent
    import s2_actions as host
    ps = (SCRIPTS/'Invoke-B4B35Offline.ps1').read_text('ascii')
    wrapper = (SCRIPTS/'Invoke-AIChem.ps1').read_text('ascii')
    assert agent.B35_BASE==ops.B35_PARENT==host.b34_context()['commit']
    assert set(agent.CARRY)<=set(agent.ACTIONS)
    assert all(k in wrapper for k in agent.CARRY)
    assert all(k in ps for k in (ops.CAPACITY_ROOT,ops.CARRY_ROOT+'-src',ops.B35_PARENT,
                                 'WaitForExit(15000)','@(1,2)','-Part $number','S2CarryPreflight'))
    assert not any(k in ps for k in (*agent.CARRY_LIVE,'S2CarryRefresh','-Lane live','S2ResumeRun'))
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')
    assert c.policy()['active'] is False and c.policy()['options']==carry.policy()['options']
    assert carry.policy()['authorization']=='ISOLATED_ONLY'


def test_history_and_refresh(book):
    old = book.old
    pins = {p:p.read_bytes() for p in old.review.iterdir()}
    assert len(pins)==2
    assert evidence.report(old)['review']['capacity']['reason']=='EXPIRED'
    data = old.files['folder']
    (data/f.USAGE).rename(data/'renamed.csv')
    assert command(book,'Preflight')['next_action']=='S2CarryRefresh'
    result = command(book,'Refresh')
    assert result['candidate']=='INTERNAL_CAPACITY_REVIEW_CANDIDATE'
    assert result['balance']['observed_remaining']=='UNKNOWN'
    assert result['balance']['internal_nusd']==497440000
    assert result['reported_nusd']==106900
    assert result['prior_until']<result['observed']
    assert not any(q.startswith(('[organization]','[project]','[key_id]','[key_label]')) for q in book.io.prompts)
    assert result['budget']['total_nusd']==284160000 and result['budget']['after_nusd']==215840000
    assert carry.budget(book.event,book.old.now(),'B')['excess_nusd']==120000
    book.io.epoch += 5
    assert command(book,'Refresh')['expires']==result['expires']
    assert command(book,'ReleaseReview')['next_action']=='S2CarryIssue'
    assert not book.state.exists() and not book.io.sent and not book.io.reads
    assert all(p.read_bytes()==raw for p,raw in pins.items())
    assert all(v.encode() not in canonical(result) for v in (*f.TARGET.values(),f.KEY))


@pytest.mark.parametrize('value,reason',[
    ('?','UNKNOWN'),('ERROR','ERROR'),('CONFLICT','CONFLICT'),
    ('ENFORCED 202612 0.49 NOT_DISPLAYED','KEY_HARD_LIMIT'),
    ('ENFORCED 202701 0.50 NOT_DISPLAYED','PERIOD'),
    (NET+'0.281599999','REMAINING'),(NET+'0.281600000','BALANCE_CONFLICT'),
    (NET+'0.50','BALANCE_CONFLICT'),(NET+'0.499893101','BALANCE_CONFLICT')])
def test_balance(book,value,reason):
    book.io.answers['key_limit'] = value
    result = command(book,'Refresh')
    assert result['candidate']=='HOLD' and result['balance']['reason']==reason
    with pytest.raises(Stop):
        book.desk().issue()
    assert not book.state.exists() and not book.io.sent


@pytest.mark.parametrize('text',['ENFORCED 202612 0.50','ENFORCED 202612 0.50 LIMIT_ONLY',
                                  'ALERT 202612 0.50 NOT_DISPLAYED','ENFORCED 202612 0.50 ZERO_USAGE 0',
                                  NET+'-1',NET+'NaN',NET+'0.0000000001','-',''])
def test_reject_limit(text):
    with pytest.raises(Stop):
        c.limit(text)


@pytest.mark.parametrize('field,value',[
    ('exclusive','?'),('activity','NO'),('custody','NO'),('project_scope','?'),
    ('access','?'),('region','OTHER'),('plan','OTHER'),('organization_limit','?'),
    ('organization_limit','ENFORCED 202612010900 202701010900 0.20'),('project_limit','NO_LIMIT')])
def test_reject_missing_month_or_account(book,field,value):
    book.io.answers[field] = value
    result = command(book,'Refresh')
    assert result['candidate']=='HOLD' and result['evidence_blockers']
    with pytest.raises(Stop):
        book.desk().review_release()
    assert not book.state.exists()


def test_balance_no_downgrade(book):
    book.io.answers['key_limit'] = NET+'0.281599999'
    c.refresh(book.desk())
    book.io.epoch += 8000
    book.io.answers['key_limit'] = HIDDEN
    with pytest.raises(Stop,match='BALANCE_CONFLICT'):
        c.refresh(book.desk())


def test_budget_next_month(book):
    c.refresh(book.desk())
    book.io.epoch = c.key.month_window('202701')[0]+86400
    assert command(book,'Preflight')['current']=='EXPIRED'
    book.io.answers['key_limit'] = HIDDEN.replace('202612','202701')
    data = command(book,'Refresh')
    assert data['balance']['internal_nusd']==500000000
    assert data['budget']['total_nusd']==284160000 and data['budget']['daily_prior_nusd']==0


@pytest.mark.parametrize('fault',['csv','missing','chain','gap','owner','withdraw','support','blocked'])
def test_history_reject(book,fault,tmp_path):
    folder = book.old.files['folder']
    prior = book.old.local()
    if fault=='csv':
        (folder/f.USAGE).write_bytes(f.export()+b'\n')
    elif fault=='missing':
        (folder/f.COST).unlink()
    elif fault=='chain':
        (book.old.review/'review-00001.json').write_bytes(b'{}')
    elif fault=='gap':
        (book.old.review/'review-00001.json').unlink()
    elif fault=='owner':
        book.old.local = lambda:replace(prior,owner=digest('other'))
    elif fault=='withdraw':
        (book.old.review/'withdrawn').touch()
    elif fault=='support':
        book.old.files['support'] = tmp_path/'review'
        f.supplement(book.old.files['support'])
    else:
        book.old.local = lambda:replace(prior,blockers=('CHANGED',))
    result = command(book,'Preflight')
    assert result['evidence_blockers'] and result['not_evaluated']
    with pytest.raises(Stop):
        c.refresh(book.desk())
    assert not book.state.exists() and not book.io.sent


def test_history_duplicate_paths(book):
    folder = book.old.files['folder']
    (folder/'another.csv').write_bytes(f.export())
    assert command(book,'Preflight')['evidence_blockers']==['MULTIPLE_EXPORTS']
    book.io.answers.update(csv_usage=f.USAGE,csv_cost=f.COST)
    assert command(book,'Refresh')['next_action']=='S2CarryReleaseReview'
    book.paths = None
    assert command(book,'Preflight')['public_id']=='MATCH_REUSED'
    book.paths = None
    book.old.files.update(usage=folder/f.COST,cost=folder/f.USAGE)
    assert command(book,'Preflight')['evidence_blockers']==['CSV_CHANGED']


@pytest.mark.parametrize('basis',[HIDDEN,NET+'0.4998931'])
def test_windows_dispatch_run_and_recovery(book,basis,tmp_path,monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import s2_actions as host
    book.io.answers['key_limit'] = basis
    monkeypatch.setattr(host,'capacity_book',lambda *args:book)
    for action in ('Preflight','Refresh','ReleaseReview','Issue','Run'):
        out = {}
        host.capacity_action(book.db.root.parent,SimpleNamespace(action='S2Carry'+action),out,None)
        if action=='Issue':
            assert out['capacity']['next_action']=='S2CarryRun'
            assert not book.io.sent and not book.io.reads
    assert len(book.io.sent)==6 and [m for _,m in book.io.sent]==[m for m in MODELS[1:] for _ in range(2)]
    assert book.io.reads==1 and out['run']['disposition']=='COMPLETE'
    assert out['run']['previous_exposure_nusd']==2560000 and out['run']['actual_api_requests']==0
    assert out['run']['totals']['reserved_nusd']==281600000
    choices = book.desk().load('decision-2')['choices']
    assert set(c.EXTRA).issubset({r['item'] for r in choices})==(basis==HIDDEN)
    tip = book.db.read().tip
    book.io.epoch += 10000
    assert c.report(book)['effective_unresolved']==1
    with pytest.raises(Stop,match='FINALITY_REQUIRED'):
        c.settle(book.desk())
    book.old.files.update(support=tmp_path/'final')
    f.supplement(tmp_path/'final')
    row = c.settle(book.desk())
    assert row['settled_nusd']==106900 and row['released_nusd']==2453100
    assert row['effective_unresolved']==0 and row['evaluation_status']=='UNAVAILABLE'
    assert row['new_totals']==out['run']['totals'] and book.db.read().tip==tip
    for action in ('Settle','Issue','Run','Refresh'):
        with pytest.raises(Stop):
            command(book,action)
    assert len(book.io.sent)==6


@pytest.mark.parametrize('book',[1,2],indirect=True)
def test_stop_terra(book):
    desk = ready(book)
    desk.issue()
    with pytest.raises(Stop):
        desk.run()
    audit = s2.review(book.db)
    assert len(book.io.sent)==2 and audit['disposition']=='HOLD'
    if book.io.lane.endswith('over'):
        assert audit['incident']=='OVER_LIMIT' and audit['requests'][1]['settlement_difference']==5040000
        assert audit['totals']['incident_exposure_nusd']==30640000
    else:
        assert audit['combined_unknown_nusd']==28160000 and audit['effective_unresolved']==2
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        book.desk().run()


@pytest.mark.parametrize('fault',['expired','revoke','crash','incompatible','timeout','429','early','account'])
def test_stop_after_one_or_two(book,fault):
    desk = ready(book)
    desk.issue()
    answer = book.io.respond

    def respond(path,body):
        if len(book.io.sent)==2:
            if fault=='timeout':
                raise TimeoutError
            if fault=='incompatible':
                return 200,b'{}'
            if fault=='429':
                return 429,b'{}'
        return answer(path,body)

    def boundary(label):
        if label=='SETTLED' and len(book.io.sent)==1:
            if fault=='expired':
                book.io.epoch += 901
            elif fault=='revoke':
                book.desk().revoke()
            elif fault=='account':
                book.old.review.joinpath('withdrawn').touch()
        if label=='BEFORE_SETTLE' and len(book.io.sent)==2 and fault=='crash':
            raise KeyboardInterrupt
        if label=='RESERVED' and fault=='early':
            raise KeyboardInterrupt
    book.io.respond = respond
    with pytest.raises(Stop):
        desk.run(boundary)
    sent = 0 if fault=='early' else 1 if fault in ('expired','revoke','account') else 2
    assert len(book.io.sent)==sent
    assert book.desk().exists('consumed')
    audit = s2.review(book.db)
    assert audit['disposition']=='HOLD'
    if fault in ('crash','timeout','incompatible'):
        assert audit['combined_unknown_nusd']==28160000
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        book.desk().run()


@pytest.mark.parametrize('fault',['lock','policy','not_displayed','estimate_error','external_delay',
                                  'provider_bound','budget','issue','final'])
def test_reject_each_choice(book,fault):
    d = ready(book)
    ask = book.io.ask
    def refuse(text):
        if (fault=='lock' and 'LOCK A ' in text or 'ACCEPT '+fault+' ' in text or
                any(fault==code and c.ID+' S2 '+str(i)+' ' in text for code,i in
                    [('policy',1),('budget',4),('issue',5),('final',6)])):
            return '!'
        return ask(text)
    book.io.ask = refuse
    with pytest.raises(Stop):
        d.issue()
        d.run()
    assert not book.io.sent and not book.io.reads
    assert book.state.exists()==(fault!='lock')
    if book.state.exists():
        with pytest.raises(Stop):
            book.desk().issue()
        with pytest.raises(Stop):
            book.desk().run()


@pytest.mark.parametrize('fault',['key','decision','incomplete','clock','31','installation','csv','expired'])
def test_reject_before_secret(book,fault):
    d = ready(book)
    g = d.issue()
    if fault=='key':
        book.io.answers['key_id']='sk-forbidden'
    elif fault=='decision':
        d.path('decision-2').unlink()
    elif fault=='incomplete':
        d.path('issued').unlink()
    elif fault=='clock':
        book.io.epoch -= 5
    elif fault=='31':
        book.io.epoch = g.expires-30
    elif fault=='expired':
        book.io.epoch = g.expires+1
    elif fault=='installation':
        b = book.local()
        book.local = lambda:replace(b,installation=digest('replacement'))
    else:
        (book.old.files['folder']/f.COST).write_bytes(b'changed')
    with pytest.raises(Stop):
        book.desk().run()
    assert not book.io.sent and not book.io.reads


def test_reject_partial_claim_and_separate_realms(book):
    desk = ready(book)
    create_private(book.state)
    assert 'CLAIMED' in command(book,'Preflight')['evidence_blockers']
    with pytest.raises(Stop):
        desk.issue()
    with pytest.raises(Stop):
        desk.run()
    with pytest.raises(Stop):
        c.Book(book.old,book.old.db,book.local,book.previous,book.guard)
    assert not book.io.sent


def test_race_prior_version(book,tmp_path):
    desk = ready(book)
    old = book.old
    root = tmp_path/ops.RESUME_ROOT
    if not root.exists():
        create_private(root)
        create_private(root/old.io.lane)
        previous = Journal(root/old.io.lane,CTX,create=True)
    else:
        previous = old.db
    other = settlement.Book(previous,old.local,old.io,f.PRIOR,isolated_files=dict(old.files))
    other.files['support'] = tmp_path/'sources'
    f.supplement(other.files['support'])
    assert other.state==book.state
    rendezvous = Barrier(2)
    ask = book.io.ask
    def pause(text):
        if 'LOCK A ' in text or 'SETTLE ' in text:
            rendezvous.wait(timeout=45)
        return ask(text)
    book.io.ask = pause
    def attempt(action):
        try:
            action()
            return 1
        except (Stop,FileExistsError):
            return 0
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(attempt,(other.settle,desk.issue)))==1
    assert (book.state/'capacity').exists()!=other.entry.exists()
    assert not book.io.sent


def test_budget_and_scope(book):
    g = ready(book).issue()
    assert g.models==MODELS[1:] and g.max_requests==6
    for change in (dict(models=MODELS),dict(models=MODELS[:1]),dict(models=MODELS[2:]),
                   dict(stages=('S1',)),dict(stage_limit=g.stage_limit+1)):
        with pytest.raises(Stop):
            replace(g,**change).verify(CTX,book.old.now(),False)
    h = History([])
    for change in (dict(stage_limit=281599999),dict(total_limit=281599999),
                   dict(model_limits=(*g.model_limits[:2],204799999)),dict(daily_limit=281599999)):
        with pytest.raises(Stop,match='CAPACITY_BUDGET'):
            h.budget(replace(g,**change),g.models[0],'count',0,book.old.now())
    assert not book.io.sent
