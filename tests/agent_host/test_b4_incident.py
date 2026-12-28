"""Disposable replicas only. The original Luna response was not retained."""
import pytest

from ai_chem_agent import Stop, s2
from ai_chem_agent import compatibility, incident, operations as ops
from ai_chem_agent.security import create_private, write_new
from ai_chem_agent.smoke_policy import digest
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import wire
from ai_chem_agent.transport import COUNT
from ai_chem_input.config import loads
from test_b4_key_limit import desk, prepared, SCRIPTS
from test_s2 import Recording, db, no_io, run


def zero_tools():
    return dict(image_gen=dict(input_tokens=0, output_tokens=0, total_tokens=0,
                               input_tokens_details=dict(text_tokens=0, image_tokens=0),
                               output_tokens_details=dict(text_tokens=0, image_tokens=0)),
                web_search=dict(num_requests=0))


def test_documented_unused_tools(db):
    tape = Recording(lambda data: data.update(tool_usage=zero_tools()))
    assert run(db, tape)['disposition'] == 'COMPLETE'


@pytest.mark.parametrize('edit,code,field,kind',[
    (lambda d:d.pop('service_tier'),'SERVICE_TIER','service_tier','MISSING'),
    (lambda d:d.update(service_tier=None),'SERVICE_TIER','service_tier','NULL'),
    (lambda d:d.update(service_tier='priority'),'SERVICE_TIER','service_tier','STRING'),
    (lambda d:d.update(tool_usage={'PRIVATE_CANARY':1}),'HOSTED_USAGE','tool_usage','OBJECT'),
    (lambda d:d.update(tool_usage=False),'HOSTED_USAGE','tool_usage','BOOLEAN'),
    (lambda d:d.update(tool_choice='auto'),'TOOL_POLICY','tool_choice','STRING'),
    (lambda d:d.update(tools=['PRIVATE_CANARY']),'TOOLS','tools','ARRAY'),
    (lambda d:d.update(modalities=[]),'MODALITIES','modalities','ARRAY'),
    (lambda d:d.update(prompt_cache_retention='12h'),'RETENTION','prompt_cache_retention','STRING'),
    (lambda d:d.update(prompt_cache_retention='PRIVATE_CANARY'),'RETENTION','prompt_cache_retention','STRING'),
    (lambda d:d.update(prompt_cache_options=[]),'CACHE_FORMAT','prompt_cache_options','ARRAY'),
    (lambda d:d.update(prompt_cache_options={'PRIVATE_CANARY':1}),'CACHE_KEYS','prompt_cache_options','OBJECT'),
    (lambda d:d.update(prompt_cache_options={'mode':'explicit'}),'CACHE_MODE','prompt_cache_options.mode','STRING'),
    (lambda d:d.update(prompt_cache_options={'ttl':'12h'}),'CACHE_TTL','prompt_cache_options.ttl','STRING'),
    (lambda d:d.update(prompt_cache_options={'comparison_response_id':'PRIVATE_CANARY'}),
     'CACHE_COMPARISON','prompt_cache_options.comparison_response_id','STRING'),
    (lambda d:d.update(reasoning=[]),'REASONING_FORMAT','reasoning','ARRAY'),
    (lambda d:d['reasoning'].update(mode='pro'),'REASONING_MODE','reasoning.mode','STRING'),
    (lambda d:d['reasoning'].update(experimental={'persistent':None}),'EXPERIMENTAL','reasoning.experimental','OBJECT')
])
def test_unpriced_diagnostics(db,edit,code,field,kind):
    tape = Recording(edit)
    with pytest.raises(Stop,match='^INCOMPATIBLE$'):
        run(db,tape)
    reopened = Journal(db.root,db.context,readonly=True)
    report = s2.review(reopened)
    row = report['requests'][-1]
    assert row['diagnostic']==dict(stage='BILLING',reason=code,field=field,observed=kind)
    assert row['actual_usage_cost'] is None and row['usage'] is None
    assert row['accounting']=='UNKNOWN_EXPOSURE' and report['disposition']=='HOLD'
    t = report['totals']
    assert t['unresolved']==1 and not t['settled_nusd']
    assert t['exposure_nusd']==t['pending_nusd']==t['reserved_nusd']==t['unknown_exposure_nusd']
    assert len(tape.calls)==2 and 'PRIVATE_CANARY' not in str(report)
    assert b'PRIVATE_CANARY' not in db.path.read_bytes()


@pytest.mark.parametrize('edit,code',[
    (lambda d:d.pop('reasoning'),'REASONING_REQUIRED'),
    (lambda d:d.update(reasoning=None),'REASONING_REQUIRED'),
    (lambda d:d.update(reasoning={}), 'EFFORT'),
    (lambda d:d.update(store=True),'STORE'),
    (lambda d:d.update(background=True),'BACKGROUND'),
    (lambda d:d.update(parallel_tool_calls=True),'PARALLEL'),
    (lambda d:d.update(previous_response_id='PRIVATE_CANARY'),'PREVIOUS')
])
def test_priced_without_evaluation_pass(db,edit,code):
    tape = Recording(edit)
    with pytest.raises(Stop,match='^INCOMPATIBLE$'):
        run(db,tape)
    review = s2.review(Journal(db.root,db.context,readonly=True))
    r = review['requests'][-1]
    assert r['diagnostic']['stage']=='EVALUATION' and r['diagnostic']['reason']==code
    assert r['accounting']=='SETTLED' and r['usage']['inputs']==2048
    assert review['disposition']=='HOLD' and len(tape.calls)==2
    assert r['actual_usage_cost']==review['totals']['settled_nusd']==268800
    assert not review['totals']['unresolved'] and review['totals']['external_bill']=='NOT_VERIFIED'
    assert b'PRIVATE_CANARY' not in db.path.read_bytes()


@pytest.mark.parametrize('change',[
    lambda x:x['image_gen'].update(total_tokens=1),
    lambda x:x['image_gen']['input_tokens_details'].update(image_tokens=False),
    lambda x:x['image_gen'].pop('output_tokens_details'),
    lambda x:x['web_search'].update(num_requests=1),
    lambda x:x.update(other={}),
])
def test_only_exact_zero_families(change):
    values = zero_tools()
    change(values)
    assert not compatibility.unused_tools(values)


@pytest.mark.parametrize('fault,reason',[
    (lambda d:d.update(output=[dict(type='web_search_call')]),'UNSUPPORTED_ITEM'),
    (lambda d:d['usage'].update(total_tokens=1),'USAGE_UNKNOWN'),
    (lambda d:d.pop('usage'),'USAGE_UNKNOWN'),
    (lambda d:d.update(model='gpt-6.1-terra'),'MODEL_MISMATCH')
])
def test_zero_summary_alone_does_not_enable_billing(db,fault,reason):
    def invalid(data):
        data.update(tool_usage=zero_tools(),reasoning=None)
        fault(data)
    with pytest.raises(Stop,match=reason):
        run(db,Recording(invalid))
    assert s2.review(db)['requests'][-1]['accounting']=='UNKNOWN_EXPOSURE'


def test_maximum_retention_is_not_a_write_ttl(db):
    def documented(data):
        data.update(tool_usage=zero_tools(),prompt_cache_retention='24h',
                    prompt_cache_options=dict(mode='implicit',ttl='30m',comparison_response_id=None))
    assert run(db,Recording(documented))['disposition']=='COMPLETE'
    with pytest.raises(Stop,match='INCOMPATIBLE'):
        compatibility.billing(dict(service_tier='default',tool_usage=zero_tools()),False)
    with pytest.raises(Stop,match='INCOMPATIBLE'):
        compatibility.billing(dict(service_tier='default',prompt_cache_retention='24h'),False)


def test_forbid_arbitrary_journal_diagnostic():
    for field in ('stage','reason','field','observed','extra'):
        record = dict(stage='BILLING',reason='CACHE_KEYS',field='prompt_cache_options',observed='OBJECT')
        record[field] = 'PRIVATE_CANARY'
        with pytest.raises(Stop,match='DIAGNOSTIC'):
            compatibility.validate(record)


@pytest.fixture
def previous(desk,monkeypatch):
    """Build two synthetic events via the memory worker, including B3.1's old RESULT format."""
    d = prepared(desk)
    before = s2.review(d.db)
    d.issue()
    respond = d.io.respond
    def legacy(path,body):
        if path==COUNT:
            return 200,wire(dict(object='response.input_tokens',input_tokens=349))
        data = loads(respond(path,body)[1])
        data['service_tier'] = 'PRIVATE_CANARY'
        return 200,wire(data)
    d.io.respond = legacy
    record = d.db.record
    def with_legacy_measurements(event,*args,**values):
        if event=='RESULT':
            values['latency_ms'] = (3469,4140)[values['seq']-1]
            values.pop('diagnostic',None)
        return record(event,*args,**values)
    monkeypatch.setattr(d.db,'record',with_legacy_measurements)
    with pytest.raises(Stop,match='^INCOMPATIBLE$'):
        d.run()
    assert len(d.io.sent)==2
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        d.run()
    return d,before


def archive(d,before):
    reader = Journal(d.db.root,d.db.context,readonly=True)
    return incident._verify(reader,d.local(),d.state,before,digest(before),'ISOLATED')


def test_consumed_chain_survives_restart_and_attaches_once(previous,tmp_path):
    d,before = previous
    assert before['audit_tip']!=d.db.read().tip
    files = {p:p.read_bytes() for p in d.state.iterdir()}
    view = archive(d,before)
    assert view==archive(d,before) and view['diagnosis']==incident.REASON
    assert view['disposition']=='HOLD' and view['failure']=='INCOMPATIBLE'
    assert view['unresolved']==1 and view['exposure_nusd']==2560000
    assert view['verified_input_tokens']==349 and view['consumption']=='VERIFIED'
    assert not any(key in str(view) for key in ('PRIVATE_CANARY','org-offline','proj_isolated'))
    root = tmp_path/ops.RECOVERY_ROOT
    create_private(root)
    create_private(root/'state')
    prior = dict(release=ops.B32_PARENT,report=incident.REPORT,incident=view,evidence_digest=digest(view))
    with pytest.raises(Stop,match='INCIDENT_LINK_MISSING'):
        incident.attach(root,prior)
    incident.attach(root,prior,True)
    link = root/'state'/'s2-incident.json'
    record = link.stat().st_mtime_ns,link.read_bytes()
    incident.attach(root,prior,True)
    incident.attach(root,prior)
    with pytest.raises(Stop,match='INCIDENT_LINK_CHANGED'):
        incident.attach(root,dict(prior,evidence_digest='f'*64),True)
    assert record==(link.stat().st_mtime_ns,link.read_bytes())
    assert files=={p:p.read_bytes() for p in d.state.iterdir()}
    assert len(d.io.sent)==2 and s2.review(d.db)['requests'][-1]['failure']=='INCOMPATIBLE'
    with pytest.raises(Stop,match='PRIOR_SCOPE'):
        incident.replay(Journal(d.db.root,d.db.context,readonly=True),d.local(),d.state,before,digest(before))


def test_old_report_cannot_be_replaced_or_ledger_tampered(previous):
    d,before = previous
    with pytest.raises(Stop,match='PRIOR_INITIAL_TIP'):
        archive(d,dict(before,audit_tip=d.db.read().tip))
    with pytest.raises(Stop,match='PRIOR_INITIAL_TIP'):
        archive(d,s2.review(d.db))
    old = d.path('decision-6')
    original = old.read_bytes()
    old.write_bytes(original.replace(b'"index":6',b'"index":5'))
    with pytest.raises(Stop,match='APPROVAL_CHANGED'):
        archive(d,before)
    old.write_bytes(original)
    d.path('consumed').unlink()
    with pytest.raises(Stop,match='PRIOR_DECISION_MISSING'):
        archive(d,before)
    raw = d.db.path.read_bytes()
    assert b'INCOMPATIBLE' in raw
    d.db.path.write_bytes(raw.replace(b'INCOMPATIBLE',b'INCOMPATIBLX'))
    with pytest.raises(Stop,match='CORRUPT'):
        archive(d,before)


def test_empty_or_busy_predecessor_fails(desk):
    with pytest.raises(Stop,match='PRIOR_LIVE_EMPTY'):
        archive(desk,s2.review(desk.db))
    before = s2.review(desk.db)
    side = desk.db.path.with_name(desk.db.path.name+'-wal')
    write_new(side,b'untouched')
    with pytest.raises(Stop,match='BUSY'):
        archive(desk,before)
    assert side.read_bytes()==b'untouched'


@pytest.mark.parametrize('action',['S2Run',*(value for value in ops.ACTIONS if value!='S2Revoke')])
def test_recovery_release_is_closed_even_before_attachment(monkeypatch,action):
    from types import SimpleNamespace
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import agent
    monkeypatch.setattr(agent,'WIN',True)
    args = SimpleNamespace(action=action,model=None,stage=None,expected='1'*40,lane='live',host_pid=123)
    with pytest.raises(Stop,match='PRIOR_UNRESOLVED'):
        agent.main(args,{})


def test_incident_windows_script_and_pins(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import agent
    import s2_actions
    assert incident.context()['commit']==agent.B32_BASE==ops.B32_PARENT
    assert incident.context()['code']==incident.CODE
    ps = (SCRIPTS/'Invoke-B4B32Offline.ps1').read_text('ascii')
    assert ps.count('{')==ps.count('}') and ps.count('(')==ps.count(')')
    assert all(s in ps for s in (ops.RECOVERY_ROOT,ops.ROOT+'-src',ops.B32_PARENT,incident.REPORT,
               incident.REASON,'INDEPENDENT_RUN','PRIOR_UNRESOLVED','S2Reconcile','S2History',
               'new_real_api_calls','S2BoundaryCheck','ExportS2Report'))
    assert all(s not in ps for s in (*ops.ACTIONS,'S2KeyRecord','S2Run','-Lane live'))
    assert ps.index('Invoke-B4B32Step S2History') < ps.index('Invoke-B4B32Step InitializePersistent')
    assert s2_actions.incident.REPORT==incident.REPORT


def test_historical_source_and_report_anchor(tmp_path,monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import s2_actions as commands
    monkeypatch.setattr(commands.subprocess,'check_output',lambda *a,**k:b'bad source')
    with pytest.raises(Stop,match='PRIOR_SOURCE'):
        commands.prior_code(tmp_path)
    assert incident.REPORT=='s2-66f6e5442cda81c351fd5324.json'


def test_managed_evaluation_failure_retains_cost_and_consumption(desk):
    d = prepared(desk)
    d.issue()
    respond = d.io.respond
    def rejected(path,body):
        status,raw = respond(path,body)
        data = loads(raw)
        if path!=COUNT:
            data.update(reasoning=None,tool_usage=zero_tools(),prompt_cache_retention='24h')
        return status,wire(data)
    d.io.respond = rejected
    with pytest.raises(Stop,match='INCOMPATIBLE'):
        d.run()
    r = s2.review(Journal(d.db.root,d.db.context,readonly=True))
    assert r['disposition']=='HOLD' and r['totals']['settled_nusd']==268800
    assert r['requests'][-1]['diagnostic']['reason']=='REASONING_REQUIRED'
    assert r['totals']['external_bill']=='NOT_VERIFIED' and not r['totals']['unresolved']
    with pytest.raises(Stop,match='RUN_CONSUMED'):
        d.run()
    assert len(d.io.sent)==2
