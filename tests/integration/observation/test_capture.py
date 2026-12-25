from copy import deepcopy
import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.monitoring import replay
from ai_chem_input.monitoring.assessment import compare, evaluate, to_replay_cases
from ai_chem_input.monitoring.capture import raw_stream, spec_for, FIELD
from ai_chem_input.provenance import canonical
from ai_chem_input.queue import preview
from ai_chem_input.queue.observed import observation_case
from ai_chem_input.queue.simulation.controller import create
from ai_chem_input.submission.models import DispatchOutcome
from queue_support import batch, node, queue_case
from f1_support import T, INV, DETAIL, ACCT, EMPTY, profile, revise, sample, scenario


@pytest.mark.parametrize('raw,expected',[('r','RUNNING'),('qw','QUEUED'),('hqw','HELD'),('Eqw','ERROR'),
                                         ('s','SUSPENDED'),('dr','DELETING')])
def test_timeline_and_queue(raw,expected):
    p, records, ledger = scenario()
    records[INV] = records[INV].replace(b'<state>r',b'<state>'+raw.encode())
    seen = []
    cap = sample(p,records,ledger,seen=seen)
    assert [s.argv[1:] for s in seen] == [INV,DETAIL,ACCT,INV]
    original = canonical(cap)
    report = evaluate(cap)
    assert report['quality'] == []
    assert report['jobs']['1001']['state'] == expected
    replay_case, = to_replay_cases(cap)
    assert replay(replay_case) == report['linked']['intent_1001']
    assert replay(replay_case)['axes']['scheduler']['state'] == expected
    assert compare(cap,report)['matched'] and canonical(cap) == original
    projected = preview(observation_case(cap))
    assert projected['selected_request_id'] is None and not projected['live_dispatch_allowed']
    assert projected['resource_breakdown']['S_seen'] == 32 and projected['resource_breakdown']['S_unseen'] == 0
    assert projected['global_reasons'] == ['PILOT_LIMIT']
    assert not projected['reservation_releases']


def test_empty_inventory_never_implies_empty_ledger():
    p, _, ledger = scenario('absent')
    no_ledger = evaluate(sample(p,{INV:EMPTY}))
    assert no_ledger['exit_code'] == 0 and no_ledger['resources']['S_seen'] == 0
    assert no_ledger['resources']['S_unseen'] is None
    ledger['cases'] = []
    projected = preview(observation_case(sample(p,{INV:EMPTY},ledger)))
    assert projected['resource_breakdown']['S_unseen'] == 0 and projected['eligibility'] == 'RESOURCE_WINDOW_ONLY'
    assert not projected['live_dispatch_allowed'] and not projected['selected_request_id']


def test_unseen_and_delayed_exact_master():
    p, records, ledger = scenario('absent')
    early = sample(p,records,ledger)
    first = evaluate(early)
    assert first['resources']['S_unseen'] == 32
    assert first['linked']['intent_1001']['axes']['scheduler']['state'] == 'AWAITING_ACCOUNTING'
    assert not first['linked']['intent_1001']['release_eligible']
    ledger['cases'] = to_replay_cases(early)
    wait = sample(p,records,ledger,at=T+2,clock=lambda:T+2,policy={'max_accounting_delay_seconds':1})
    assert 'ACCOUNTING_DELAY_1001' in evaluate(wait)['anomalies']['flags']
    records[ACCT] = scenario('pending')[1][ACCT]
    records[ACCT] = records[ACCT].replace(str(T-10).encode(),str(T+1).encode())
    late = evaluate(sample(p,records,ledger,at=T+3,clock=lambda:T+3))
    assert late['resources']['S_unseen'] == 0 and late['reservation_releases'] == 0
    report = late['linked']['intent_1001']
    assert report['release_eligible'] and report['axes']['execution']['state'] == 'UNKNOWN'
    assert not report['child_eligible'] and not report['reference_eligible']


@pytest.mark.parametrize('fault,reason',[
    (dict(returncode=1),'QUERY_FAILED'),(dict(returncode=1,stderr=b'Permission denied'),'PERMISSION_DENIED'),
    (dict(stderr=b'Authentication failed'),'AUTHENTICATION_FAILED'),(dict(timed_out=True),'QUERY_TIMEOUT'),
    (dict(output_overflow=True),'QUERY_TRUNCATED'),(dict(stdout=b'<job_info>'),'SGE_XML_INVALID'),
    (dict(stdout=b'<job_info><job_info/></job_info>'),'SNAPSHOT_INCOMPLETE'),
    (dict(stdout=b'\xff\x00'),'SGE_XML_UNSAFE'),(dict(stdout=b'<wrong/>'),'SGE_DIALECT_UNKNOWN')])
def test_failure_preserves_raw(fault,reason):
    p = profile()
    value = dict(stdout=EMPTY,returncode=0)
    value.update(fault)
    response = DispatchOutcome('PROCESS_STARTED',started_at=T,finished_at=T,**value)
    cap = sample(p,{INV:response})
    assert raw_stream(cap['queries'][0],'stdout') == response.stdout
    assert raw_stream(cap['queries'][0],'stderr') == response.stderr
    result = evaluate(cap)
    assert reason in result['quality'] and result['exit_code'] in (3,4)
    assert result['inventory'] == 'UNKNOWN' and result['resources'] is None
    assert compare(cap,result)['matched'] and not result['live_dispatch_allowed']


@pytest.mark.parametrize('mutation,code',[
    ('disappeared','INVENTORY_CHANGED'),('new','INVENTORY_CHANGED'),('changed','INVENTORY_CHANGED'),
    ('owner','RESOURCE_UNKNOWN'),('wrong_detail','DETAIL_CONFLICT'),('reused','WEAK_IDENTITY'),
    ('slots','WEAK_IDENTITY'),('duplicate','PE_CONFLICT'),('state','LIVE_STATE_CONFLICT'),
    ('active_accounting','LIVE_TERMINAL_CONFLICT'),('ar','AR_STATUS_UNKNOWN'),
    ('detail_failed','QUERY_FAILED'),('limit','QUERY_LIMIT'),('defaults','QSTAT_DEFAULTS_UNVERIFIED')])
def test_conflicting_or_unusable(mutation,code):
    p, records, ledger = scenario()
    defaults = None
    if mutation == 'disappeared':
        records[INV] = [records[INV],EMPTY]
    elif mutation == 'new':
        records[INV] = [EMPTY,records[INV]]
    elif mutation == 'changed':
        records[INV] = [records[INV],records[INV].replace(b'>r<',b'>s<')]
    elif mutation == 'owner':
        records[INV] = records[INV].replace(b'synthetic_owner',b'foreign')
    elif mutation == 'wrong_detail':
        records[DETAIL] = records[DETAIL].replace(b'job_number: 1001',b'job_number: 2001')
    elif mutation == 'reused':
        records[DETAIL] = records[DETAIL].replace(b'/SYNTHETIC/parent',b'/SYNTHETIC/other')
    elif mutation == 'slots':
        records[DETAIL] = records[DETAIL].replace(b'range: 32',b'range: 16')
    elif mutation in ('duplicate','state'):
        xml = records[INV]
        extra = xml[xml.index(b'<job_list>'):xml.index(b'</queue_info>')]
        extra = extra.replace(b'>32<',b'>16<') if mutation == 'duplicate' else extra.replace(b'>r<',b'>s<')
        records[INV] = xml.replace(b'</queue_info>',extra+b'</queue_info>')
    elif mutation == 'active_accounting':
        records[ACCT] = scenario('pending')[1][ACCT]
    elif mutation == 'ar':
        records[DETAIL] = records[DETAIL].replace(b'ar_id: 0',b'ar_id: 4')
    elif mutation == 'detail_failed':
        records[DETAIL] = DispatchOutcome('PROCESS_STARTED',1,started_at=T,finished_at=T)
    elif mutation == 'limit':
        p['max_queries'] = 1
        ledger = None
    else:
        defaults = lambda:dict(user='-q other',cell=None)
    r = evaluate(sample(p,records,ledger,defaults=defaults))
    assert code in r['quality'] and r['exit_code'] in (3,4)
    assert not r['reservation_releases'] and not any(x['release_eligible'] for x in r['linked'].values())


@pytest.mark.parametrize('value,ok',[('0',True),('1',False),('undefined',False),('',False)])
def test_explicit_ar_fallback(value,ok):
    p, records, ledger = scenario()
    name = 'ac_'+ledger['cases'][0]['submission']['intent']['token']
    records[DETAIL] = records[DETAIL].replace(b'ar_id: 0\n',b'')
    records[('-xml','-j','1001')] = (f'<detailed_job_info><djob_info><element><JB_job_number>1001</JB_job_number>'
        f'<JB_owner>synthetic_owner</JB_owner><JB_uid>123</JB_uid><JB_job_name>{name}</JB_job_name>'
        f'<JB_submission_time>{T-100}</JB_submission_time><JB_ar>{value}</JB_ar>'
        '</element></djob_info><messages/></detailed_job_info>').encode()
    cap = sample(p,records,ledger)
    assert cap['queries'][2]['role'] == 'ar'
    assert (evaluate(cap)['inventory'] == 'VERIFIED') == ok


def test_pending_upper_not_urgency_and_duplicate_pe():
    p,records,_ = scenario()
    xml = records[INV].replace(b'>r<',b'>hqw<').replace(b'>32<',b'>1<')
    extra = xml[xml.index(b'<job_list>'):xml.index(b'</queue_info>')]
    records[INV] = xml.replace(b'</queue_info>', extra+b'</queue_info>')
    records[DETAIL] = records[DETAIL].replace(b'range: 32',b'range: 1-32')
    result = evaluate(sample(p,records))
    assert result['resources']['S_seen'] == 32 and result['jobs']['1001']['displayed_slots'] == 1


@pytest.mark.parametrize('old,new,reason',[
    (b'failed 0\n',b'', 'END_FIELDS_MISSING'),(b'exit_status 0\n',b'','END_FIELDS_MISSING'),
    (b'end_time ',b'extra ', 'END_FIELDS_MISSING'),(b'exit_status 0',b'exit_status x','END_FIELDS_INVALID'),
    (b'arid undefined',b'arid 9','AR_STATUS_UNKNOWN'),(b'jobnumber 1001',b'jobnumber 1002','IDENTITY_CONFLICT'),
    (b'owner synthetic_owner',b'owner other','IDENTITY_CONFLICT')])
def test_bad_accounting(old,new,reason):
    p,records,_ = scenario('pending')
    records[ACCT] = records[ACCT].replace(old,new)
    result = evaluate(sample(p,records,ids=['1001']))
    assert reason in result['quality'] and result['accounting']['1001']['state'] == 'UNKNOWN'
    assert not result['accounting']['1001']['release_eligible']


def test_accounting_alone_never_proves_execution():
    p,records,_ = scenario('pending')
    r = evaluate(sample(p,records,ids=['1001']))
    assert r['quality'] == [] and r['accounting']['1001']['state'] == 'TERMINAL'
    assert r['accounting']['1001']['execution'] == 'UNKNOWN'
    assert r['accounting']['1001']['scope'] == 'ACCOUNTING_ONLY'
    assert not r['accounting']['1001']['identity_verified']


@pytest.mark.parametrize('delta,reason',[(6,'SNAPSHOT_STALE'),(-1,'FUTURE_OBSERVATION')])
def test_clock(delta,reason):
    c = sample(*scenario())
    r = evaluate(revise(c,as_of=T+delta))
    assert reason in r['quality'] and r['resources'] is None


@pytest.mark.parametrize('key',['owner','epoch','profile','command','digest','stream','observation'])
def test_integrity(key):
    c = sample(*scenario())
    if key == 'owner':
        c['scope']['owner'] = 'foreign'
    elif key == 'epoch':
        c['scope']['cluster_epoch'] = 'other'
    elif key == 'profile':
        c['profile']['revision'] += 1
    elif key == 'command':
        c['queries'][1]['args'] = ['-j','9000']
    elif key == 'digest':
        c['queries'][1]['command_sha256'] = '0'*64
    elif key == 'stream':
        c['queries'][1]['stdout_b64'] = ''
    else:
        c['observation_id'] = '0'*64
    with pytest.raises(InputError):
        evaluate(c if key == 'observation' else revise(c))


@pytest.mark.parametrize('which',['as_of','policy_version','resources','linked','quality','anomalies','jobs'])
def test_comparison_fields(which):
    c = sample(*scenario())
    measured = deepcopy(evaluate(c))
    measured[which] = 'changed'
    diff = compare(c,measured)
    assert not diff['matched'] and diff['exit_code'] == 5 and diff['differences'] == ['/'+which]


@pytest.mark.parametrize('role,key',[('qsub','1'),('qdel','1'),('detail','1;touch'),('ar','-help'),
                                     ('accounting','--shell'),('opening','foreign')])
def test_command_allowlist(role,key):
    with pytest.raises(InputError):
        spec_for(profile(),role,key)


def test_real_source_is_not_a_mock_permit():
    p,records,ledger = scenario()
    with pytest.raises(InputError,match='LEDGER_SCOPE'):
        sample(p,records,ledger,source=FIELD)
    ledger['source'] = FIELD
    with pytest.raises(InputError,match='LEDGER_SCOPE'):
        sample(p,records,ledger,source=FIELD)
    ledger['cases'][0]['source'] = 'archived_sge'
    with pytest.raises(InputError,match='MOCK_IDENTITY'):
        sample(p,records,ledger,source=FIELD)
    p,records,ledger = scenario(bundle='/ARCHIVE/example')
    ledger['source'] = FIELD
    ledger['cases'][0]['source'] = 'archived_sge'
    cap = sample(p,records,ledger,source=FIELD)
    with pytest.raises(InputError):
        create(observation_case(cap))
    exported, = to_replay_cases(cap)
    exported['source'] = 'synthetic_sge'
    assert replay(exported)['axes']['scheduler']['state'] == 'UNKNOWN'
    case = queue_case(batch(node('other')))
    case['inventory'] = exported['observations'][0]
    with pytest.raises(InputError,match='OBSERVATION_ONLY'):
        create(case)
    with pytest.raises(InputError):
        preview(dict(observation_case(cap), approvals=['synthetic']))


@pytest.mark.parametrize('problem', ['none', 'incomplete', 'old', 'digest', 'state', 'duplicate'])
def test_unarmed_controller_reservation(problem):
    p, records, ledger = scenario('absent')
    row = ledger['cases'].pop()['submission']['intent']
    ledger['pending'] = [dict(state='SUBMIT_PENDING', dispatch_fence=0, intent=row)]
    if problem == 'state':
        ledger['pending'][0]['state'] = 'COMPLETED'
    if problem == 'digest':
        row['request_digest'] = 'b'*64
    if problem == 'duplicate':
        ledger['pending'] *= 2
    if problem in ('state', 'digest', 'duplicate'):
        seen = []
        with pytest.raises(InputError, match={'state':'PENDING_INVALID', 'digest':'INTENT_DIGEST',
                                              'duplicate':'LEDGER_CONFLICT'}[problem]):
            sample(p, records, ledger, seen=seen)
        assert not seen
        return
    if problem == 'old':
        ledger['observed_at'] -= p['snapshot_max_age_seconds'] + 1
    ledger['complete'] = problem != 'incomplete'
    report = evaluate(sample(p, records, ledger))
    assert report['resources']['S_seen'] == 0
    if problem == 'none':
        assert report['resources']['S_unseen'] == 32 and report['resources']['total'] == 64
        assert report['resources']['reasons'] == ['PILOT_LIMIT']
    else:
        assert report['resources']['S_unseen'] is None and 'LEDGER_INCOMPLETE_OR_STALE' in report['quality']


def test_query_times_and_defaults_bracket():
    p, records, ledger = scenario()
    values = iter([dict(user=None,cell=None),dict(user='-q other',cell=None)])
    r = evaluate(sample(p,records,ledger,defaults=values.__next__))
    assert 'DEFAULTS_CHANGED' in r['quality'] and r['resources'] is None
    c = sample(p,records,ledger)
    c['queries'][1]['started_at'] -= 0.1
    assert 'QUERY_TIME' in evaluate(revise(c))['quality']


@pytest.mark.parametrize('policy', [{'expected_hosts':{'1001':['*']}}, {'expected_hosts':{'0':['a']}},
                                     {'max_elapsed_seconds':True}, {'min_free_bytes':-1}, {'cmd':'other'}])
def test_invalid_monitor_policy_before_query(policy):
    seen = []
    with pytest.raises(InputError):
        sample(*scenario(),policy=policy,seen=seen)
    assert not seen


def test_synthetic_policy_cannot_approve_observation_batch():
    from ai_chem_input.queue.resources import snapshot
    p, records, _ = scenario()
    c = queue_case(batch(node('parent')))
    actual = sample(p,records,source=FIELD)
    inv = dict(c['inventory'],observation_source=actual['source'])
    with pytest.raises(InputError,match='OBSERVATION_ONLY'):
        snapshot(inv,c['policy_evidence'],p,T)


@pytest.mark.parametrize('where',['ledger','summaries','nested'])
def test_field_data_rejected_before_simulation_persistence(where,monkeypatch):
    from ai_chem_input.queue.simulation.lab import Lab
    def forbidden(*args,**kwargs):
        pytest.fail('simulation allocated before source check')
    monkeypatch.setattr(Lab,'create',forbidden)
    case = queue_case(batch(node('other')))
    p,records,ledger = scenario(bundle='/ARCHIVE/example')
    ledger['source'] = FIELD
    ledger['cases'][0]['source'] = 'archived_sge'
    entry, = to_replay_cases(sample(p,records,ledger,source=FIELD))
    if where == 'nested':
        entry['source'] = 'synthetic_sge'
    case['summaries' if where == 'summaries' else 'ledger']['entry'] = entry
    for action in (create,preview):
        with pytest.raises(InputError,match='OBSERVATION_ONLY'):
            action(case)
