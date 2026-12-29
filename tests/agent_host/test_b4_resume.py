"""B3.3. Synthetic exports and memory HTTP only, never a live installation."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from test_b4_incident import previous
from test_b4_key_limit import desk

from ai_chem_agent import (Stop, boundary_check as bench, key_limit, operations as ops,
                           personal, reconciliation as csvs, resume, s2, settlement, smoke_secret)
from ai_chem_agent.security import create_private, write_new
from ai_chem_agent.smoke_policy import KEY_LANES, MODELS, digest, scope
from ai_chem_agent.smoke_store import Journal
from ai_chem_input.provenance import canonical

from ai_chem_agent.resume_check import (DATA, TARGET, KEY, PRIOR, EVENT, USAGE, COST,
                                        export, pair, supplement)

CTX = scope('3'*40)
B = ops.Binding('b'*40,digest('sandbox'),digest('test sid'),digest('receipts'),())


@pytest.fixture
def book(tmp_path,request,monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail('external port')
    for name in ('_console','_pipe','hidden'):
        monkeypatch.setattr(smoke_secret,name,forbidden)
    with bench.no_external_io():
        root = tmp_path/ops.RESUME_ROOT
        create_private(root)
        path = root/getattr(request,'param',KEY_LANES[0])
        create_private(path)
        db = Journal(path,CTX,create=True)
        io = bench.IsolatedIO(db,B.installation,B.tree)
        io.answers.update(history=resume.HISTORY,key_id=KEY,key_limit='ENFORCED 202612 0.50 REMAINING 0.4998931')
        pair(tmp_path)
        yield settlement.Book(db,lambda:B,io,PRIOR,isolated_files=dict(folder=tmp_path))


def reopen(b):
    return ops.Desk(b.db,b.local,b.io,key=True,book=b)


def prepare(b,choice='B'):
    supplement(b.files['folder']/'sources')
    b.files['support'] = b.files['folder']/'sources'
    b.settle()
    b.io.ask = answers(b,choice)
    resume.select(b)
    b.io.plan = resume.resume_matrix(MODELS if choice=='B' else MODELS[1:])[1]
    return reopen(b)


def answers(book,choice,reject=False):
    ask = book.io.ask
    def answer(message):
        if message.startswith('정산 사건'):
            return choice
        if reject and 'PAID LUNA AGAIN' in message:
            return '!'
        return ask(message)
    return answer


def ready(book,choice='B'):
    d = prepare(book,choice)
    assert personal.interview(d,store=True)['reviewable']
    d.review_release()
    return reopen(book)


def test_files_alone_cannot_settle(book):
    s = book.summary(B)
    assert s['arithmetic']=='MATCH' and s['matched_requests']==1
    assert (s['input_nusd'],s['output_nusd'],s['calculated_nusd'],s['reported_nusd'],s['delta_nusd'])==(
        34900,72000,106900,106900,0)
    assert s['release_candidate_nusd']==2453100 and s['exposure_nusd']==2560000
    assert s['historical_unresolved']==s['effective_unresolved']==1
    assert s['key_binding']=='KEY_BINDING_UNVERIFIED' and s['cost_attribution']=='INSUFFICIENT'
    assert s['evaluation_status']=='UNAVAILABLE' and s['disposition']=='HOLD'
    assert all(x.encode() not in canonical(s) for x in [KEY,*TARGET.values(),'Example, Lab','user-example'])
    with pytest.raises(Stop,match='PRIOR_UNRESOLVED'):
        book.settle()
    with pytest.raises(Stop,match='PRIOR_UNRESOLVED'):
        resume.select(book)
    assert not book.state.exists() and not book.io.sent and not book.io.reads


@pytest.mark.parametrize('choice',['A','B'])
def test_resume_end_to_end(book,choice):
    d = ready(book,choice)
    summary = book.summary(B)
    assert summary['historical_unresolved']==1 and summary['effective_unresolved']==summary['exposure_nusd']==0
    assert summary['settled_nusd']==106900 and summary['evaluation_status']=='UNAVAILABLE'
    grant = d.issue()
    assert grant.policy_id==resume.ID and grant.duration<=900
    assert grant.models==(MODELS if choice=='B' else MODELS[1:])
    assert grant.stage_limit==499893100 and grant.total_limit==4999893100
    assert grant.plan_digest==resume.policy()['options'][choice]['matrix']
    if choice=='B':
        assert grant.model_limits[0]==4893100
    d = reopen(book)
    report = d.run()
    assert report['disposition']=='COMPLETE' and report['selection']==choice
    assert report['historical_luna_evaluation']=='UNAVAILABLE' and report['previous_settled_nusd']==106900
    assert report['totals']['reserved_nusd']+106900==(284266900 if choice=='B' else 281706900)
    assert [m for _,m in book.io.sent]==[m for m in grant.models for _ in range(2)]
    assert report==s2.review(Journal(book.db.root,CTX,readonly=True))
    assert all(d.exists('decision-'+str(i)) for i in range(1,7))
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        reopen(book).run()
    with pytest.raises(Stop,match='OFFLINE_RELEASE'):
        resume.select(book)


@pytest.mark.parametrize('field,value,reason',[
    ('organization_id','org-other','ORGANIZATION_MISMATCH'),('project_id','proj_other','PROJECT_MISMATCH'),
    ('model',MODELS[1],'USAGE_SCOPE'),('num_model_requests','2.0','USAGE_SCOPE'),
    ('input_tokens','348.5','CSV_INTEGER'),('input_tokens','348','TOKEN_SCOPE'),
    ('input_text_tokens','348','TOKEN_BREAKDOWN'),('input_tokens','','CSV_INTEGER'),
    ('input_cache_write_tokens','1','TOKEN_BREAKDOWN'),('input_cached_tokens','1.0','TOKEN_BREAKDOWN'),
    ('output_audio_tokens','1.0','TOKEN_BREAKDOWN'),('input_image_tokens','1.0','TOKEN_BREAKDOWN'),
    ('output_tokens','1025','TOKEN_SCOPE'),('batch','True','USAGE_SCOPE'),
    ('service_tier','priority','USAGE_SCOPE'),('amount_value','-0.0001069','NEGATIVE_ADJUSTMENT'),
    ('amount_value','0.000107','ROUNDED_USD'),('amount_value','0.00010690001','SUB_NUSD_PRECISION'),
    ('amount_value','NaN','USD_FORMAT'),('amount_value','Infinity','USD_FORMAT'),
    ('amount_value','','USD_FORMAT'),('amount_value','1e-7','USD_FORMAT'),
    ('amount_currency','eur','COST_SCOPE'),('quantity_unit','credits','COST_SCOPE'),
    ('api_key_id','','CSV_ID'),('user_id','','CSV_ID'),('line_item','adjustment','COST_SCOPE'),
    ('start_time_iso','2026-12-28T00:00:00','CSV_ISO'),('end_time','1798502401','CSV_WINDOW')])
def test_reject_export_field(field,value,reason):
    cost = field not in csvs.USAGE
    def change(rows):
        rows[6][rows[0].index(field)] = value
    with pytest.raises(Stop,match='^'+reason+'$'):
        csvs.compare(EVENT,export(False,None if cost else change),export(True,change if cost else None))


@pytest.mark.parametrize('change,reason',[
    (lambda r:r.pop(3),'CSV_GAP'),(lambda r:r.append(r[2]),'CSV_WINDOW'),
    (lambda r:r[0].pop(),'CSV_HEADER'),(lambda r:r[6].pop(),'CSV_ROW'),
    (lambda r:r[1].__setitem__(4,'other'),'OTHER_ACTIVITY'),
    (lambda r:r[6].__setitem__(2,'2026-12-28T09:00:00'),'CSV_ISO'),
    (lambda r:r.pop(),'PERIOD_MISMATCH'),
    (lambda r:r[6].__setitem__(10,'other'),'BILLING_ID_CONFLICT')])
def test_conflicting_cost(change,reason):
    with pytest.raises(Stop,match=reason):
        csvs.compare(EVENT,export(),export(True,change))


def test_boundary_and_unambiguous_pair(book):
    folder = book.files['folder']
    assert csvs.compare(dict(EVENT,sent=DATA),export(),export(True))['delta_nusd']==0
    with pytest.raises(Stop,match='EVENT_DAY_AMBIGUOUS'):
        csvs.compare(dict(EVENT,reply=DATA+86400),export(),export(True))
    write_new(folder/'cost_copy.csv',export(True))
    assert book.evidence()['missing_evidence']==['MULTIPLE_EXPORTS']
    book.files.update(usage=folder/USAGE,cost=folder/COST)
    assert book.evidence()['arithmetic']=='MATCH'
    book.files = dict(folder=folder/'absent')
    assert book.summary(B)['evidence_status']=='NO_EVIDENCE'


@pytest.mark.parametrize('fault',[
    ('key','key',digest('different')),('key','label',digest('changed')),
    ('activity','project',digest('other')),('activity','filter','SINGLE_PROJECT'),
    ('activity','requests',2),('activity','other_billable_items',1),('activity','inputs',350),
    ('activity','model',MODELS[1]),('activity','input_rate',101),
    ('billing','other_charges_nusd',1),('billing','adjustments_nusd',-1),
    ('billing','status','ESTIMATE'),('billing','amount_nusd',106901),('billing','finalized',DATA)])
def test_coincidence_is_insufficient(book,fault):
    folder = book.files['folder']/'sources'
    supplement(folder,fault=fault)
    book.files.update(support=folder)
    with pytest.raises(Stop,match='PRIOR_UNRESOLVED'):
        book.settle()
    assert book.summary(B)['effective_unresolved']==1 and not book.io.sent


def test_direct_request_and_decline(book):
    folder = book.files['folder']/'supplement'
    supplement(folder,basis='DIRECT_REQUEST')
    book.files.update(support=folder)
    assert book.summary(B)['cost_attribution']=='DIRECT_REQUEST'
    book.io.ask = lambda m:'!'
    with pytest.raises(Stop,match='CANCELLED'):
        book.settle()
    assert not book.state.exists()
    book.event = dict(EVENT,request=digest('different'))
    assert book.evidence()['missing_evidence']==['COST_SCOPE']


def test_manual_recheck_during_confirmation(book):
    folder = book.files['folder']/'sources'
    supplement(folder)
    book.files.update(support=folder)
    def change(prompt):
        (folder/'billing.source').write_bytes(b'revised')
        return prompt.splitlines()[-1]
    book.io.ask = change
    with pytest.raises(Stop,match='EVIDENCE_CHANGED'):
        book.settle()
    assert not book.state.exists()


def test_change_after_settlement_preserves_original(book):
    d = prepare(book)
    old = book.entry.read_bytes()
    source = book.files['folder']/COST
    before = source.read_bytes()
    source.write_bytes(before.replace(b'106900',b'106901'))
    assert book.summary(B)['settlement_status']=='ADJUSTMENT_REQUIRED'
    assert not book.hold.exists()
    with pytest.raises(Stop,match='ADJUSTMENT_REQUIRED'):
        d.review_release()
    source.write_bytes(before)
    assert book.hold.exists() and old==book.entry.read_bytes()
    with pytest.raises(Stop,match='ADJUSTMENT_REQUIRED'):
        d.issue()
    assert not book.io.sent


def compete(fn):
    def attempt(_):
        try:
            fn()
            return 1
        except (Stop,FileExistsError):
            return 0
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(attempt,range(2)))==1


def test_atomic_and_install_bound(book):
    folder = book.files['folder']/'sources'
    supplement(folder)
    book.files.update(support=folder)
    compete(book.settle)
    with pytest.raises(Stop,match='ALREADY_SETTLED'):
        book.settle()
    other = ops.Binding(B.tree,digest('new install'),B.owner,B.receipts,())
    assert book.summary(other)['settlement_status']=='ADJUSTMENT_REQUIRED'
    assert book.summary(B)['settled_nusd']==106900
    book.io.ask = answers(book,'B',True)
    with pytest.raises(Stop,match='REEVALUATION_DECLINED'):
        resume.select(book)
    assert not (book.state/'choice').exists() and not book.io.sent


@pytest.mark.parametrize('choice,amount,ok',[
    ('A','0.281599999',False),('A','0.281600000',True),
    ('B','0.284159999',False),('B','0.284160000',True),
    ('B','0.50',False),('A','0.499893101',False)])
def test_current_net_not_gross(book,choice,amount,ok):
    d = prepare(book,choice)
    book.io.answers['key_limit']='ENFORCED 202612 0.50 REMAINING '+amount
    facts = personal.interview(d)
    assert facts['fields']['key_limit']['eligible'] is ok
    if not ok:
        with pytest.raises(Stop,match='ACCOUNT_UNVERIFIED'):
            personal.interview(d,store=True)
    assert not book.io.sent


@pytest.mark.parametrize('field,value',[
    ('history','UNUSED_NEW_PROJECT'),('history','ONLY_RECONCILED_FREE_S1'),
    ('key_limit','ENFORCED 202612 0.50 ZERO_USAGE 0'),
    ('key_limit','ENFORCED 202612 1 REMAINING 0.4998931'),
    ('key_limit','ENFORCED 202611 0.50 REMAINING 0.4998931'),
    ('project_scope','UNKNOWN'),('project_limit','NO_LIMIT')])
def test_no_inherited_authority(book,field,value):
    d = prepare(book)
    book.io.answers[field] = value
    with pytest.raises(Stop,match='ACCOUNT_UNVERIFIED'):
        personal.interview(d,store=True)
    with pytest.raises(Stop,match='ALREADY_SELECTED'):
        resume.select(book)
    assert not d.exists('issue') and not book.io.reads


def test_new_month_is_not_new_internal_budget(book):
    book.io.epoch = 1799107200
    book.io.answers['key_limit'] = 'ENFORCED 202701 0.50 REMAINING 0.50'
    d = ready(book)
    g = d.issue()
    assert g.stage_limit==499893100 and g.daily_limit==500000000 and g.model_limits[0]==4893100
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        reopen(book).issue()
    d.io.epoch += 901
    with pytest.raises(Stop,match='EXPIRED'):
        reopen(book).run()
    assert not d.io.sent


def test_race_to_consume_and_target_changed(book):
    d = ready(book)
    d.issue()
    def claim():
        other = reopen(book)
        g,_ = other.read(5)
        ops.save(other.path('consumed'),dict(run=g.fingerprint))
    compete(claim)
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        d.run()
    assert not d.io.sent


@pytest.mark.parametrize('field,value,reason',[('key_label','another','CREDENTIAL_SCOPE'),
                                               ('key_id','other','KEY_LINK')])
def test_final_identity_mismatch(book,field,value,reason):
    d = ready(book)
    d.issue()
    d.io.answers[field] = value
    with pytest.raises(Stop,match=reason):
        d.run()
    assert d.exists('consumed') and not d.io.sent and not d.io.reads


@pytest.mark.parametrize('book',[KEY_LANES[2]],indirect=True)
def test_failed_reevaluation_blocks_remaining_models(book):
    d = ready(book)
    d.issue()
    with pytest.raises(Stop,match='USAGE_UNKNOWN'):
        d.run()
    r = s2.review(book.db)
    assert r['disposition']=='HOLD' and r['totals']['unknown_exposure_nusd']==2560000
    assert len(d.io.sent)==2 and set(r['evaluation'])=={MODELS[0]}
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        reopen(book).run()


def test_sanitized_summary_and_local_worksheet(book):
    import json
    folder = book.files['folder']/'sources'
    supplement(folder,basis='DIRECT_REQUEST')
    book.files['support'] = folder
    path = folder/'key.json'
    source = json.loads(path.read_bytes())
    for k in ('organization','project','label','key'):
        del source[k]
    source.update(organization_id=TARGET['organization'],project_id=TARGET['project'],
                  key_label=TARGET['key_label'],api_key_id=KEY)
    path.write_bytes(canonical(source))
    row = book.summary(B)
    assert row['evidence_status']=='MANUAL_REVIEW_CANDIDATE'
    assert not book.state.exists()
    book.settle()
    for raw in (canonical(row),book.entry.read_bytes()):
        assert all(x.encode() not in raw for x in (KEY,*TARGET.values(),'Example, Lab','user-example'))
    path.write_bytes(b'{')
    assert book.summary(B)['effective_unresolved']==1


def test_duplicate_receipt_and_extra_activity_hold(book):
    path = book.files['folder']/COST
    path.write_bytes(export(True,lambda r:r[6].__setitem__(4,'0.0001070')))
    s = book.summary(B)
    assert s['reported_nusd']==107000 and s['delta_nusd']==100 and s['arithmetic']=='MISMATCH'
    assert s['effective_unresolved']==1 and s['release_candidate_nusd'] is None
    path.write_bytes(export(True))
    folder = book.files['folder']/'sources'
    supplement(folder)
    book.files['support'] = folder
    (folder/'activity.source').write_bytes((folder/'key.source').read_bytes())
    assert book.evidence()['missing_evidence']==['INDEPENDENT_SOURCE']


def test_no_new_authority_for_old_desk(book):
    d = prepare(book)
    personal.interview(d,store=True)
    record = personal.current(d)[2]
    assert not key_limit.assess(record,d.context()[2],d.now(),())[1]['reviewable']
    assert not resume.policy()['active'] and not personal.REVIEWED_TERMS
    assert resume.policy()['default']=='STRICT' and settlement.context()['commit']==ops.B33_PARENT
    assert not book.io.sent


def test_windows_surface(monkeypatch):
    scripts = Path(__file__).resolve().parents[2]/'scripts/windows'
    monkeypatch.syspath_prepend(str(scripts))
    import agent
    import s2_actions
    assert agent.B33_BASE==ops.B33_PARENT and agent.RESUME==ops.RESUME_ACTIONS
    assert s2_actions.settlement.REPORT=='s2-32d45626b90ddc823f8cc3aa.json'
    ps = (scripts/'Invoke-B4B33Offline.ps1').read_text('ascii')
    assert all(k in ps for k in ('@(1,2)','powershell.exe','-Part $number','S2CSVReview','S2History',
        ops.RESUME_ROOT,ops.RECOVERY_ROOT+'-src',ops.B33_PARENT,'new_real_api_calls','effective_unresolved'))
    assert not any(k in ps for k in (*ops.RESUME_ACTIONS,*ops.ACTIONS,'-Lane live','S2Run'))
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')


def test_legacy_replay_supplies_event_without_changing_attachment(previous):
    from ai_chem_agent import incident
    desk,before = previous
    db = Journal(desk.db.root,desk.db.context,readonly=True)
    prior = db.path.read_bytes()
    event = {}
    view = incident._verify(db,desk.local(),desk.state,before,digest(before),'ISOLATED',event)
    assert view==incident._verify(db,desk.local(),desk.state,before,digest(before),'ISOLATED')
    assert event['target']==EVENT['target'] and event['inputs']==349 and event['reserved']==2560000
    assert event['request']==db.read().calls[1]['request'] and event['sent']<=event['reply']
    assert prior==db.path.read_bytes()


def test_legacy_grant_not_usable_in_resume(book):
    from dataclasses import replace
    from ai_chem_agent.operations import verify_local
    d = ready(book)
    grant = d.issue()
    for value in (replace(grant,policy_id=key_limit.ID),replace(grant,operator=digest('other')),
                  replace(grant,stage_limit=500000000),replace(grant,models=MODELS[1:])):
        with pytest.raises(Stop,match='MANAGED_SCOPE|INSTALLATION_CHANGED|RESUME_SCOPE'):
            verify_local(value,book.db,B.installation,B.owner,B.receipts,d.now(),desk=d)
    assert not book.io.sent
