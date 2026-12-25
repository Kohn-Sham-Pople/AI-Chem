"""Synthetic raw exports. No scheduler, state store, clock or private records."""
from copy import deepcopy
from pathlib import Path

import pytest

from ai_chem_input.config import loads
from ai_chem_input.monitoring import replay
from ai_chem_input.monitoring.identity import fingerprint
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import sge
from ai_chem_input.submission.reconcile import strong_candidate

T = 1794153162
FIXTURES = Path('tests/fixtures/monitoring')


@pytest.fixture
def case():
    return loads((FIXTURES / 'delayed.json').read_bytes())


def put(query, text):
    query.update(stdout=text, stdout_sha256=sha256(text.encode()))


def acct(case):
    return case['observations'][-1]['queries'][-1]


def blocked(case, reason=None):
    result = replay(case)
    assert not result['release_eligible'] and not result['dispatch_allowed']
    assert result['axes']['execution']['state'] != 'PASS'
    assert not result['child_eligible']
    if reason:
        assert reason in result['axes']['scheduler']['reasons'], result
    return result


def unbound(case):
    export = case['submission']
    del export['binding'], export['receipt']
    for batch in case['observations']:
        batch['queries'][-1]['args'][-1] = 'ac_' + 'a' * 32


def reviewed(case):
    result = replay(case)
    case['review'] = review = dict(ids=result['ids'], profile_sha256=result['profile_sha256'],
                                   qsub_time=T, manifest_sha256='b'*64, observed_at=T+24,
                                   execution=dict(status='EXITED', disposition='PASS', cleanup='REAPED',
                                                  timeout=False, exit_status=0, forced_phase=None,
                                                  natural_waits=1, supervisor_failure=None),
                                   output='VERIFIED', scf='VERIFIED', collector='HELD',
                                   scientific_gate='PENDING')
    case['review_sha256'] = fingerprint(review)
    return review


@pytest.mark.parametrize('state,expected', [('qw', 'QUEUED'), ('hqw', 'HELD'), ('r', 'RUNNING'),
                                            ('Eqw', 'ERROR'), ('s', 'SUSPENDED'), ('dr', 'DELETING')])
def test_live(case, state, expected):
    case['as_of'] = T+4
    query = case['observations'][0]['queries'][0]
    text = query['stdout'].replace('>r<', '>'+state+'<')
    if state in sge.PENDING_STATES:
        text = text.replace('"running"', '"pending"')
    put(query, text)
    report = blocked(case)
    assert report['axes']['scheduler']['state'] == expected
    assert report['axes']['submission']['state'] == 'SUBMITTED'


def test_arrival_without_receipt_and_no_release_before_exact_master(case):
    unbound(case)
    case['as_of'] = T+13
    result = blocked(case, 'NO_ACCOUNTING_YET')
    assert result['reservation'] == 'HOLD'
    assert result['ids']['job_id'] == '1001'
    case['as_of'] = T+23
    result = replay(case)
    assert result['axes']['scheduler']['state'] == 'TERMINAL'
    assert result['release_eligible']
    assert all(result['axes'][k]['state'] == 'UNKNOWN' for k in
               ('execution', 'output', 'scf', 'collector', 'scientific_gate'))


@pytest.mark.parametrize('mode', ['count', 'elapsed'])
def test_deduplication_and_grace(case, mode):
    unbound(case)
    absent = case['observations'][1]
    case['observations'] = [absent, deepcopy(absent), dict(absent, observed_at=T+14)]
    pending = blocked(case)
    assert pending['observation_count'] == 1
    assert pending['axes']['submission']['state'] == 'SUBMISSION_UNCERTAIN'
    assert replay(case) == pending
    if mode == 'elapsed':
        case['as_of'] = T+59
    else:
        for dt in (4, 8):
            new = deepcopy(absent)
            new['observed_at'] += dt
            for q in new['queries']:
                q['started_at'] += dt
                q['finished_at'] += dt
            case['observations'].append(new)
    report = blocked(case, 'RECONCILE_LIMIT')
    assert report['review_required']
    assert report['axes']['submission']['state'] == 'REVIEW_REQUIRED'


def test_receipt_precedes_uncertain_observation(case):
    del case['submission']['binding']
    case['observations'] = []
    report = blocked(case, 'NO_OBSERVATION')
    assert report['ids']['job_id'] == '1001'
    assert report['axes']['submission']['reasons'] == ['DURABLE_RECEIPT']


@pytest.mark.parametrize('field', ['token', 'owner', 'command_digest', 'parsed_job_id', 'intent_sha256'])
def test_invalid_receipt_cannot_fall_back_to_scheduler(case, field):
    receipt = case['submission']['receipt']
    receipt['result'][field] = '9' * len(receipt['result'][field])
    receipt['sha256'] = fingerprint(receipt['result'])
    blocked(case, 'RECEIPT_INVALID')


@pytest.mark.parametrize('mutation', ['fence', 'epoch', 'owner', 'zone', 'revision', 'binding', 'armed',
                                      'manifest', 'receipt', 'as_of', 'query_scope', 'defaults'])
def test_scope_and_identity_fail_closed(case, mutation):
    export = case['submission']
    if mutation == 'fence':
        export['fence']['state_epoch'] = 'changed'
    elif mutation in ('epoch', 'owner', 'zone', 'revision'):
        profile = case['profile']
        if mutation == 'owner':
            profile['expected_owner']['name'] = 'stranger'
        elif mutation == 'zone':
            profile['cluster_timezone'] = 'local'
        elif mutation == 'epoch':
            profile['cluster_epoch'] = 'changed'
        else:
            profile['revision'] += 1
    elif mutation == 'binding':
        export['binding']['job_id'] = '1002'
    elif mutation == 'armed':
        export['dispatch_fence'] = 0
    elif mutation == 'manifest':
        export['intent']['manifest_sha256'] = '0'*64
    elif mutation == 'receipt':
        export['receipt']['stdout'] = '1002\n'
    elif mutation == 'as_of':
        del case['as_of']
    elif mutation == 'query_scope':
        acct(case)['args'][1] = 'stranger'
    else:
        case['observations'][-1]['defaults']['cell'] = '-q hidden'
    blocked(case)


@pytest.mark.parametrize('key,value', [('timeout', True), ('returncode', 1), ('truncated', True),
                                       ('success', False), ('stdout_sha256', '0'*64), ('stderr', 'x'),
                                       ('finished_at', T+50), ('returncode', False)])
@pytest.mark.parametrize('index', [0, -1])
def test_query_failure_is_not_a_job_failure(case, key, value, index):
    case['observations'][-1]['queries'][index][key] = value
    result = blocked(case)
    assert result['axes']['execution']['state'] == result['axes']['scheduler']['state'] == 'UNKNOWN'


@pytest.mark.parametrize('raw', ['<job_info>', '<job_info><queue_info/></job_info>',
                                 '<!DOCTYPE x><job_info><queue_info/><job_info/></job_info>', ''])
def test_incomplete_xml(case, raw):
    put(case['observations'][-1]['queries'][0], raw)
    blocked(case)


@pytest.mark.parametrize('key', ['exit_status', 'failed', 'hostname', 'end_time', 'arid', 'qsub_time'])
def test_incomplete_accounting(case, key):
    q = acct(case)
    put(q, ''.join(line for line in q['stdout'].splitlines(True) if not line.startswith(key)))
    blocked(case)


@pytest.mark.parametrize('replacement', ['exit_status 0.0', 'exit_status -1', 'exit_status false',
                                         'exit_status 300', 'exit_status 0\nexit_status 0'])
def test_bad_exit(case, replacement):
    q = acct(case)
    put(q, q['stdout'].replace('exit_status  0', replacement))
    blocked(case)


def test_pe_duplicate_master_and_task_preserve_parser_contract(case):
    q = acct(case)
    master = q['stdout']
    task = master.replace('slots        32', 'slots        1') + 'pe_taskid 1\n'
    put(q, master + task + task + master)
    report = replay(case)
    assert report['release_eligible'] and report['axes']['scheduler']['task_count'] == 1
    original, = sge.parse_accounting(q['stdout'].encode(), 'Asia/Seoul')
    assert 'failed' not in original and 'exit_status' not in original
    put(q, task)
    blocked(case, 'MASTER_MISSING')


@pytest.mark.parametrize('old,new', [('failed       0', 'failed 1'), ('exit_status  0', 'exit_status 73'),
                                     ('synthetic-node', 'other'), ('00:52:46', '00:52:47')])
def test_master_conflict_before_merge(case, old, new):
    q = acct(case)
    put(q, q['stdout'] + q['stdout'].replace(old, new))
    blocked(case, 'MASTER_CONFLICT')


def test_terminal_and_live_overlap(case):
    live, _, terminal = case['observations']
    terminal['queries'][:-1] = live['queries'][:-1]
    blocked(case, 'LIVE_TERMINAL_CONFLICT')


@pytest.mark.parametrize('old,new', [('1001', '1002'), ('00:52:42', '00:52:43')])
def test_reused_id_or_changed_identity(case, old, new):
    q = acct(case)
    put(q, q['stdout'].replace(old, new))
    result = blocked(case, 'IDENTITY_CONFLICT')
    assert result['axes']['submission']['state'] == 'IDENTITY_CONFLICT'


def test_multiple_identities(case):
    q = acct(case)
    put(q, q['stdout'] + q['stdout'].replace('1001', '1002'))
    blocked(case, 'IDENTITY_CONFLICT')


@pytest.mark.parametrize('old,new', [('a'*32, 'b'*32), ('b'*64, 'c'*64), ('/SYNTHETIC', '/OTHER'),
                                     ('range: 32', 'range: 16'), ('mpi_32', 'serial')])
def test_strong_identity_parity_and_sticky_conflict(case, old, new):
    detail = case['observations'][0]['queries'][1]
    intent = case['submission']['intent']
    row = dict(intent, armed_at=T-1, record_json=canonical(intent))
    assert strong_candidate(sge.parse_detail(detail['stdout'].encode(), 'Asia/Seoul'), row, T+4)
    put(detail, detail['stdout'].replace(old, new))
    assert not strong_candidate(sge.parse_detail(detail['stdout'].encode(), 'Asia/Seoul'), row, T+4)
    blocked(case, 'DETAIL_CONFLICT' if old == 'a'*32 else 'WEAK_IDENTITY')


@pytest.mark.parametrize('ar', ['missing', '0', '1', 'bad'])
def test_qmaster_required_for_absent_marker(case, ar):
    case['as_of'] = T+4
    queries = case['observations'][0]['queries']
    put(queries[1], queries[1]['stdout'].replace('ar_id: 0\n', ''))
    if ar != 'missing':
        aux = dict(queries[1], args=['-xml', '-j', '1001'])
        put(aux, '<detailed_job_info><djob_info><element><JB_job_number>1001</JB_job_number>'
            '<JB_owner>synthetic_owner</JB_owner><JB_uid>123</JB_uid><JB_job_name>ac_' + 'a'*32 +
            '</JB_job_name><JB_submission_time>1794153162</JB_submission_time><JB_ar>' + ar +
            '</JB_ar></element></djob_info><messages/></detailed_job_info>')
        queries.append(aux)
    assert blocked(case)['axes']['scheduler']['state'] == ('RUNNING' if ar == '0' else 'UNKNOWN')


@pytest.mark.parametrize('change,state', [({}, 'PASS'), ({'cleanup': 'FORCED'}, 'REJECTED'),
                                          ({'status': 'SIGNALED'}, 'REJECTED'),
                                          ({'timeout': True}, 'REJECTED'),
                                          ({'exit_status': 73}, 'ACCOUNTING_DISAGREEMENT'),
                                          ({'natural_waits': 0}, 'UNKNOWN'), ({'disposition': None}, 'UNKNOWN')])
def test_existing_execution_review(case, change, state):
    review = reviewed(case)
    review['execution'].update(change)
    case['review_sha256'] = fingerprint(review)
    result = replay(case)
    assert result['axes']['execution']['state'] == state
    assert result['axes']['output']['state'] == 'VERIFIED'
    assert result['axes']['scientific_gate']['state'] == 'PENDING'
    assert not result['child_eligible']


@pytest.mark.parametrize('key', ['ids', 'profile_sha256', 'manifest_sha256', 'qsub_time', 'observed_at'])
def test_unbound_review_cannot_override_history(case, key):
    review = reviewed(case)
    review[key] = T+50
    case['review_sha256'] = fingerprint(review)
    report = replay(case)
    assert report['release_eligible']
    assert report['axes']['execution']['state'] == 'UNKNOWN'
    assert report['axes']['output']['state'] == 'UNKNOWN'


@pytest.mark.parametrize('old,new,reason', [('failed       0', 'failed 1', 'SCHEDULER_FAILURE'),
                                            ('exit_status  0', 'exit_status 2', 'ACCOUNTING_DISAGREEMENT')])
def test_zero_process_exit_cannot_hide_scheduler_failure(case, old, new, reason):
    reviewed(case)
    q = acct(case)
    put(q, q['stdout'].replace(old, new))
    assert reason in replay(case)['axes']['execution']['reasons']


def test_history_rejects_reuse_after_unbound_recovery(case):
    unbound(case)
    live, _, last = case['observations']
    last['queries'][:-1] = deepcopy(live['queries'][:-1])
    for q in last['queries'][:-1]:
        put(q, q['stdout'].replace('a'*32, 'e'*32))
    blocked(case, 'LIVE_TERMINAL_CONFLICT')


def test_history_late_evidence_does_not_rewrite_earlier_delay(case):
    case['observations'].reverse()
    result = replay(case)
    assert [e['state'] for e in result['history']] == ['RUNNING', 'AWAITING_ACCOUNTING', 'TERMINAL']
    assert result['observation_count'] == 3
    assert result['release_eligible']


@pytest.mark.parametrize('change', ['different_scope', 'same_instant', 'contradictory_end'])
def test_repackaged_or_contradictory_observations(case, change):
    batch = deepcopy(case['observations'][-1])
    case['observations'].append(batch)
    if change != 'same_instant':
        batch['observed_at'] += 1
    if change == 'different_scope':
        batch['profile_sha256'] = 'f'*64
    else:
        q = batch['queries'][-1]
        put(q, q['stdout'].replace('exit_status  0', 'exit_status 1'))
    blocked(case, 'TERMINAL_CHANGED' if change == 'contradictory_end' else 'OBSERVATION_CONFLICT')


@pytest.mark.parametrize('change', ['query_limit', 'future_end', 'missing_newline', 'range', 'ar'])
def test_other_incomplete_or_unsupported_evidence(case, change):
    q = acct(case)
    if change == 'query_limit':
        case['observations'][-1]['queries'].extend([q]*4)
    elif change == 'future_end':
        put(q, q['stdout'].replace('00:52:46', '00:59:46'))
    elif change == 'missing_newline':
        put(q, q['stdout'].rstrip())
    elif change == 'range':
        put(q, q['stdout'].replace('slots        32', 'slots 1-32'))
    else:
        put(q, q['stdout'].replace('arid undefined', 'arid 123'))
    blocked(case)


def test_pe_task_failure_blocks_recorded_pass(case):
    reviewed(case)
    q = acct(case)
    task = q['stdout'].replace('exit_status  0', 'exit_status 1') + 'pe_taskid 1\n'
    put(q, q['stdout'] + task)
    result = replay(case)
    assert result['axes']['execution']['state'] == 'REJECTED'
    assert 'PE_TASK_FAILURE' in result['axes']['execution']['reasons']
    put(q, q['stdout'] + task.replace('exit_status 1', 'exit_status 2'))
    blocked(case, 'TASK_CONFLICT')


def test_no_science_promotion_from_recorded_pass(case):
    review = reviewed(case)
    review['scientific_gate'] = 'APPROVED'
    case['review_sha256'] = fingerprint(review)
    assert replay(case)['axes']['scientific_gate']['state'] == 'UNKNOWN'
    review['official_decision_id'] = 'synthetic-existing-record'
    case['review_sha256'] = fingerprint(review)
    result = replay(case)
    assert result['axes']['scientific_gate']['state'] == 'APPROVED'
    assert 'decision:synthetic-existing-record' in result['evidence_refs']
    assert not result['child_eligible'] and not result['dispatch_allowed']


def test_mismatching_review_hash_is_insufficient(case):
    reviewed(case)['output'] = 'INVALID'
    report = replay(case)
    assert report['axes']['execution']['state'] == report['axes']['output']['state'] == 'UNKNOWN'


def test_missing_time_does_not_use_clock(case):
    del case['as_of']
    report = blocked(case, 'TIME_UNKNOWN')
    assert report['as_of'] is None and report['observation_count'] == 0


@pytest.mark.parametrize('key', ['calculation_key', 'bundle_path', 'bundle_key', 'profile', 'request'])
def test_no_receipt_still_checks_intent_digest_and_request(case, key):
    unbound(case)
    intent = case['submission']['intent']
    if key == 'request':
        intent[key]['submission_profile']['revision'] = 8
    elif key == 'profile':
        intent[key]['revision'] = 2
    elif key == 'bundle_path':
        intent[key] += '/new'
    else:
        intent[key] = '0'*64
    blocked(case)


def test_known_id_cannot_bind_wrong_owner(case):
    q = acct(case)
    put(q, q['stdout'].replace('synthetic_owner', 'somebody_else'))
    blocked(case, 'WEAK_IDENTITY')


def test_binding_without_receipt_has_authoritative_submission_time(case):
    export = case['submission']
    del export['receipt']
    export['binding']['qsub_time'] = T
    assert replay(case)['release_eligible']
    export['binding']['qsub_time'] = T-1
    blocked(case, 'IDENTITY_CONFLICT')


def test_no_placeholder_id_for_claimed_spawn_failure(case):
    export = case['submission']
    receipt = export['receipt']
    receipt['stdout'] = ''
    receipt['result'].update(spawn_status='SPAWN_FAILED', returncode=None, parsed_job_id=None,
                             stdout=dict(size_bytes=0, sha256=sha256(b'')))
    receipt['sha256'] = fingerprint(receipt['result'])
    blocked(case, 'BINDING_CONFLICT')
    del export['binding']
    case['observations'] = []
    result = blocked(case)
    assert result['axes']['submission']['state'] == 'NOT_DISPATCHED'
    assert result['ids']['job_id'] is None


@pytest.mark.parametrize('state', ['finished', 'zombie'])
def test_retained_rows_never_release(case, state):
    case['as_of'] = T+13
    q = case['observations'][1]['queries'][0]
    put(q, '<job_info><queue_info/><job_info><job_list state="' + state + '">'
        '<JB_job_number>1001</JB_job_number><JB_owner>synthetic_owner</JB_owner>'
        '<state>z</state></job_list></job_info></job_info>')
    blocked(case, 'NO_ACCOUNTING_YET')


def test_accounting_can_follow_an_id_recovered_by_exact_name(case):
    unbound(case)
    acct(case)['args'][-1] = '1001'
    assert replay(case)['release_eligible']
    acct(case)['args'][-1] = '1002'
    blocked(case, 'QUERY_MISSING_OR_WRONG_SCOPE')


def test_independent_exit_not_inferred_from_accounting_failure(case):
    q = acct(case)
    put(q, q['stdout'].replace('failed       0', 'failed 1'))
    result = replay(case)
    assert 'SCHEDULER_FAILURE' in result['axes']['scheduler']['reasons']
    assert result['axes']['execution']['state'] == 'UNKNOWN'
    assert result['release_eligible']
