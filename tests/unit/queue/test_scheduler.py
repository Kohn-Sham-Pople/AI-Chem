from copy import deepcopy

import pytest

from ai_chem_input.queue import preview
from ai_chem_input.queue.resources import resources, snapshot
from ai_chem_input.provenance import sha256
from queue_support import NOW, attach, batch, edge, execution, manual, node, profile, queue_case, scene, seal


def replace(q, old, new):
    assert old in q['stdout']
    q['stdout'] = q['stdout'].replace(old, new)
    q['stdout_sha256'] = sha256(q['stdout'].encode())


def hold(case):
    result = preview(case)
    assert result['global_reasons'] and result['selected_request_id'] is None
    assert result['resource_breakdown'] is None and not result['live_dispatch_allowed']
    return result


def test_ranking_ties_and_enumeration_order():
    case = queue_case(batch(node('b', 2, 2), node('c', 2, 1)),
                      batch(node('a', 2, 2), node('d', 1, 1), bid='other'), jobs=[manual(101)])
    result = preview(case)
    assert result['ranked_candidates'] == ['c', 'a', 'b', 'd']
    assert result['selected_request_id'] == 'req_c'
    assert all(result['decisions'][k]['state'] == 'WAIT_ORDER' for k in 'abd')
    case['batches'].reverse()
    case['inventory']['queries'].reverse()
    for b in case['batches']:
        b['nodes'].reverse()
    assert preview(case) == result


@pytest.mark.parametrize('field,change', [('status', 'REVOKED'), ('status', 'PENDING'), ('consumed', True),
                                          ('valid_until', NOW), ('valid_from', NOW+1), ('history', True)])
def test_approval_is_local_and_no_reuse(field, change):
    first = batch(node('a', 50))
    case = queue_case(first, batch(node('b'), bid='second'))
    if field == 'history':
        case['control']['consumed_approvals'].append(first['approval']['approval_id'])
    else:
        first['approval'][field] = change
    out = preview(case)
    assert out['selected_request_id'] == 'req_b'
    assert out['decisions']['a']['state'] == 'APPROVAL_HOLD'


@pytest.mark.parametrize('key,limit', [('jobs', 1), ('slot_seconds', 3200), ('storage_bytes', 200)])
@pytest.mark.parametrize('over', [0, 1])
def test_budget_boundary_next_independent_candidate(key, limit, over):
    first = batch(node('a', 50))
    first['budget'][key] = limit-over
    case = queue_case(seal(first), batch(node('b'), bid='second'))
    out = preview(case)
    assert out['selected_request_id'] == ('req_b' if over else 'req_a')
    assert out['budget_breakdown']['a'][key] == dict(used=0, reserved=0, requested=limit,
                                                    total=limit, limit=limit-over)
    if over:
        assert out['blocked']['a'] == ['BUDGET_'+key.upper()]


@pytest.mark.parametrize('mode', ['pending', 'absent', 'running'])
def test_settled_or_reserved_never_double_debit(mode):
    old = node('old')
    export, _ = execution(old, mode)
    case = queue_case(batch(old, node('next')))
    attach(case, old, export)
    out = preview(case)
    slots = out['budget_breakdown']['next']['slot_seconds']
    assert (slots['used'], slots['reserved']) == ((2880, 0) if mode == 'pending' else (0, 3200))
    assert out['budget_breakdown']['next']['jobs']['total'] == 2
    assert out['decisions']['old']['state'] == 'EXISTING'
    case['settled']['batch1']['run_1001'] = dict(jobs=1, slot_seconds=-1, storage_bytes=0)
    assert preview(case)['blocked']['next'] == ['SETTLEMENT_UNKNOWN']


@pytest.mark.parametrize('field', ['walltime_seconds', 'storage_bytes'])
@pytest.mark.parametrize('value', [0, -1, 2**64, True, '10'])
def test_bad_resource_input_is_never_ranked(field, value):
    n = node('a')
    n['resources'][field] = value
    result = preview(queue_case(batch(n)))
    assert not result['ranked_candidates'] and result['registration']['batch1'] == 'QUEUE_NUMBER'


@pytest.mark.parametrize('state', ['r', 'qw', 'hqw', 'Eqw'])
@pytest.mark.parametrize('extra', [0, 1])
def test_requested_upper_and_boundary(state, extra):
    j = manual(99, slots=1, state=state)
    j['range'] = '1-' + str(32+extra)
    case = queue_case(batch(node('a')), jobs=[manual(i) for i in range(1, 9)] + [j])
    result = preview(case)
    assert result['resource_breakdown']['S_seen'] == 288+extra
    assert result['selected_request_id'] == (None if extra else 'req_a')


@pytest.mark.parametrize('issue', ['truncated', 'failed', 'timeout', 'code', 'owner', 'ar', 'array', 'no_detail',
                                   'query_limit', 'incomplete', 'hash', 'future', 'stale', 'epoch',
                                   'revision', 'cluster', 'profile', 'rqs', 'unreviewed', 'dialect',
                                   'unknown_pe', 'missing_ar', 'query_scope', 'unknown_defaults', 'partial'])
def test_inventory_fault_prevents_totals(issue):
    case = queue_case(batch(node('a')), jobs=[manual(101)])
    inv = case['inventory']
    q, d = inv['queries']
    if issue in ('truncated', 'timeout'):
        q[issue] = True
    elif issue == 'failed':
        d['success'] = False
    elif issue == 'code':
        q['returncode'] = 1
    elif issue == 'owner':
        replace(q, 'synthetic_owner', 'other')
    elif issue == 'ar':
        replace(d, 'ar_id: 0', 'ar_id: 321')
    elif issue == 'array':
        replace(q, '</job_list>', '<tasks>1-5</tasks></job_list>')
    elif issue == 'no_detail':
        inv['queries'].pop()
    elif issue == 'query_limit':
        inv['queries'].extend([d]*64)
    elif issue == 'incomplete':
        inv['complete'] = False
    elif issue == 'hash':
        d['stdout_sha256'] = '0'*64
    elif issue == 'future':
        inv['observed_at'] += 1
    elif issue == 'stale':
        q['started_at'] -= 5
    elif issue in ('epoch', 'revision', 'cluster'):
        inv['scope'][dict(epoch='cluster_epoch', cluster='cluster_id', revision='revision')[issue]] = 'wrong'
    elif issue == 'profile':
        inv['profile_sha256'] = '0'*64
    elif issue == 'rqs':
        case['policy_evidence']['queues'] += 'other.q\n'
    elif issue == 'unreviewed':
        case['policy_evidence']['coverage_reviewed'] = None
    elif issue == 'dialect':
        case['policy_evidence']['requested_upper_slots'] = False
    elif issue == 'unknown_pe':
        replace(d, 'mpi_32', 'other')
    elif issue == 'missing_ar':
        replace(d, 'ar_id: 0', '')
    elif issue == 'query_scope':
        q['args'][2] = 'r'
    elif issue == 'unknown_defaults':
        inv['defaults']['cell'] = '-q filtered'
    else:
        replace(q, '<job_info/>', '')
    hold(case)


@pytest.mark.parametrize('change', ['same', 'slots', 'state', 'name'])
def test_pe_duplicates(change):
    case = queue_case(batch(node('a')), jobs=[manual(101)])
    q = case['inventory']['queries'][0]
    raw = q['stdout']
    row = raw[raw.index('<job_list>'):raw.index('</queue_info>')]
    other = row
    if change == 'slots':
        other = row.replace('32', '16')
    if change == 'state':
        other = row.replace('>r<', '>qw<')
    if change == 'name':
        other = row.replace('external_', 'other_')
    replace(q, row, row+other)
    if change == 'same':
        assert preview(case)['resource_breakdown']['S_seen'] == 32
    else:
        hold(case)


@pytest.mark.parametrize('key', ['paused', 'paused_restore', 'ledger_complete', 'ledger_consistent',
                                 'receipts_consistent', 'consumed_approvals'])
def test_global_holds_preserve_observations(key):
    case = scene(5)
    case['control'][key] = None
    report = hold(case)
    assert report['observations']['ledger']['intent_1001']['release_eligible']
    assert report['decisions']['independent']['dependency'] is None


@pytest.mark.parametrize('change', ['cwd', 'token', 'job_id', 'timestamp', 'manifest', 'epoch', 'receipt',
                                    'uncertain', 'extra', 'untrusted_binding'])
def test_identity_conflict_or_uncertainty_cannot_offset_reservation(change):
    case = scene(4)
    export = case['ledger']['intent_1001']
    detail = case['inventory']['queries'][-1]
    row = export['submission']['intent']
    if change == 'cwd':
        replace(detail, '/SYNTHETIC/', '/other/')
    elif change == 'token':
        replace(detail, 'TOKEN='+row['token'], 'TOKEN='+'e'*32)
    elif change == 'job_id':
        export['submission']['binding']['job_id'] = '9999'
    elif change == 'timestamp':
        replace(detail, str(NOW-100), str(NOW-99))
    elif change == 'manifest':
        replace(detail, row['manifest_sha256'], 'c'*64)
    elif change == 'epoch':
        export['profile']['cluster_epoch'] = 'old'
    elif change == 'receipt':
        export['submission']['receipt'] = {}
    elif change == 'uncertain':
        case = scene(3)
        del case['ledger']['intent_1001']['submission']['binding']
    elif change == 'extra':
        case['ledger']['other'] = deepcopy(export)
    else:
        export['submission']['fence']['request_digest'] = 'e'*64
    hold(case)


def test_pending_recovery_no_new_attempt():
    case = scene(3)
    intent = case['ledger']['intent_1001']['submission']['intent']
    case['ledger']['intent_1001'] = dict(state='SUBMIT_PENDING', intent=intent, dispatch_fence=0)
    result = preview(case)
    assert result['decisions']['parent']['state'] == 'RECOVERY_REQUIRED'
    assert result['resource_breakdown']['active_controller'] == 1
    assert result['selected_request_id'] is None


def test_self_exclusion_is_not_a_second_pilot_or_reservation():
    case = scene(3)
    row = case['ledger']['intent_1001']['submission']['intent']
    snap = snapshot(case['inventory'], case['policy_evidence'], profile(), NOW)
    result = resources(snap, [dict(row=row, state='SUBMITTED', job_id='1001')], profile(),
                       NOW, candidate_id=row['intent_id'])
    assert result['S_unseen'] == result['active_controller'] == 0


def test_ready_parent_cannot_override_missing_input():
    a, b = node('a'), node('b', state='WAIT_INPUT')
    case = queue_case(batch(a, b, edges=[edge(a, b)]))
    export = execution(a)[0]
    attach(case, a, export)
    from queue_support import validation
    case['validations']['a'] = validation(export)[0]
    assert preview(case)['decisions']['b']['state'] == 'WAIT_INPUT'


def test_prior_request_alias_is_not_selected_again():
    case = scene(5)
    related = case['batches'][1]
    related['nodes'][0]['request']['request_id'] = 'new_alias'
    seal(related)
    report = preview(case)
    assert report['blocked']['parent'] == ['DUPLICATE_REQUEST']
    assert report['selected_request_id'] == 'req_independent'


def test_rejected_or_not_dispatched_attempt_is_never_retried():
    from ai_chem_input.provenance import digest
    from queue_support import h
    case = scene(3)
    export = case['ledger']['intent_1001']
    attempt = export['submission']
    intent = attempt['intent']
    del attempt['binding']
    export['observations'] = []
    result = {k: intent[k] for k in ('schema_version', 'intent_id', 'run_instance_id', 'token',
              'cluster_id', 'cluster_epoch', 'owner', 'request_digest', 'manifest_sha256')}
    result.update(intent_sha256=h(intent), command_digest=h('cmd'), cwd_digest=digest('cwd-v1', intent['bundle_path']),
                  started_at=str(NOW-100), finished_at=str(NOW-99), spawn_status='SPAWN_FAILED',
                  returncode=None, signal=None, timed_out=False, output_overflow=False,
                  stdout=dict(size_bytes=0, sha256=sha256(b'')), stderr=dict(size_bytes=0, sha256=sha256(b'')),
                  parsed_job_id=None)
    attempt.update(command_digest=h('cmd'), receipt=dict(result=result, stdout='', stderr='', sha256=h(result)))
    report = preview(case)
    assert report['blocked']['parent'] == ['NOT_DISPATCHED']
    assert report['resource_breakdown']['active_controller'] == 0
    assert report['selected_request_id'] == 'req_independent'


def test_rejected_batch_preserves_independent_registration():
    bad = batch(node('bad', 20))
    del bad['budget']['storage_bytes']
    report = preview(queue_case(seal(bad), batch(node('other'), bid='other')))
    assert report['selected_request_id'] == 'req_other'
    assert report['registration']['batch1'] == 'QUEUE_FIELDS'


def test_shared_conflict_blocks_even_independent_node():
    duplicate = batch(node('dupe', stage='independent'), bid='duplicate')
    case = queue_case(batch(node('independent')), duplicate, batch(node('other'), bid='other'))
    assert hold(case)['global_reasons'] == ['IDENTITY_CONFLICT']
