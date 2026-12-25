from contextlib import closing
import json

import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.queue.simulation.controller import Controller, create
from ai_chem_input.queue.simulation.lab import text
from queue_support import NOW, attach, batch, edge, execution, node, queue_case, seal, validation


def eligible_child():
    a, b = node('parent'), node('child')
    case = queue_case(batch(a,b,edges=[edge(a,b,'CHGCAR')]))
    completed, _ = execution(a, jid='7001')
    attach(case, a, completed)
    case['validations']['parent'], files = validation(completed, 'CHGCAR')
    case['artifact_refs'] = list(files)
    return create(case, files)


def change(c, fault):
    path = c.lab.root/'world.json'
    case = json.loads(path.read_bytes())
    b = case['batches'][0]
    if fault == 'E11':
        c.server.configure(320)
    elif fault == 'E12':
        b['approval']['status'] = 'REVOKED'
    elif fault == 'consumed':
        case['control']['consumed_approvals'].append(b['approval']['approval_id'])
    elif fault == 'approval_revision':
        b['approval']['version'] += 1
    elif fault == 'batch_revision':
        b['revision'] += 1
        seal(b)
    elif fault == 'policy':
        case['policy_version'] = 'other'
    elif fault == 'epoch':
        case['profile']['cluster_epoch'] = 'other'
    elif fault == 'digest':
        b['nodes'][0]['bundle']['manifest']['generated_files']['KPOINTS']['sha256'] = '0'*64
    elif fault == 'E13':
        case['validations']['parent']['revoked'] = True
    elif fault in ('HELD','PENDING'):
        case['validations']['parent']['status'] = fault
    elif fault == 'E14':
        f, = (c.lab.root/'files').iterdir()
        f.write_bytes(b'x' * f.stat().st_size)
    elif fault == 'run':
        case['validations']['parent']['artifacts']['CHGCAR']['run_instance_id'] = 'other'
    elif fault == 'budget':
        b['budget']['jobs'] = 1
        seal(b)
    elif fault == 'stop':
        case['control']['paused'] = True
    elif fault in ('ar','incomplete'):
        c.server.configure(32, fault)
    else:
        raise AssertionError(fault)
    path.write_text(text(case))


@pytest.mark.parametrize('fault', ['E11','E12','E13','E14','HELD','PENDING','run','consumed','approval_revision',
                                   'batch_revision','policy','epoch','digest','budget','stop','ar','incomplete'])
@pytest.mark.parametrize('at', ['E01','E02'])
def test_latest_locked_recheck(fault, at, trace):
    root = eligible_child()
    c = Controller(root)
    c.server.configure(288)
    trace(root,'before')
    touched = []
    def alter(point):
        if point == at:
            change(c, fault)
            touched.append(trace(root,fault))
    result = c.inbox('req_child','first',NOW,hook=alter)
    assert len(touched) == 1
    assert result['global_reasons'] or result['selected_request_id'] is None
    if fault == 'E11' and at == 'E01':
        assert result['S_seen'] == 320 and result['blocked']['child'] == ['QUOTA_EXCEEDED']
    with closing(c.lab.connect()) as db:
        proposed = db.execute("SELECT detail FROM audit WHERE event='PROPOSED'").fetchone()
        assert json.loads(proposed[0])[-1] == 'req_child'
    for i in range(2):
        retry = Controller(root)
        final = retry.worker('worker',NOW+1) if not i else retry.inbox('req_child','inbox',NOW+2)
        record = trace(root, 'after', final)
        assert record['states'] == (['SUBMIT_PENDING'] if at == 'E02' else [])
        assert record['fences'] == [] and record['mock_submit_calls'] == record['mock_accepted_jobs'] == 0


@pytest.mark.parametrize('fault', ['failure','timeout','truncated','accounting','incomplete',''])
def test_E15_accounting_late_and_query_failure(fault, trace):
    root = create(queue_case(batch(node('a'),node('b'))))
    c = Controller(root)
    trace(root,'before')
    assert c.cycle('send',NOW)['scheduler_job_id'] == '90001'
    c.server.show('90001','absent',NOW+1)
    c.server.configure(288, fault)
    first = Controller(root).cycle('lost',NOW+1)
    if fault:
        assert first['global_reasons']
    else:
        assert first['S_unseen'] == 32 and 'PILOT_LIMIT' in first['blocked']['b']
    assert trace(root,'fault',first)['reservations'][0]['active']
    c.server.configure(288)
    for i in range(2,5):
        during = Controller(root).cycle('missing'+str(i),NOW+i)
        assert trace(root,'still_absent',during)['reservations'][0]['active']
    assert 'RECONCILE_LIMIT' in during['recovery_action']
    c.server.show('90001','terminal', NOW+5)
    c.server.configure(288,'incomplete')
    incomplete = Controller(root).cycle('partial', NOW+5)
    assert trace(root,'incomplete_terminal',incomplete)['reservations'][0]['active']
    c.server.configure(288)
    final = Controller(root).cycle('recover',NOW+6)
    end = trace(root,'after',final)
    assert end['mock_submit_calls'] == 1 and end['bindings'] == ['90001']
    assert not end['reservations'][0]['active'] and end['reservations'][0]['budget_reserved']
    assert final['blocked']['b'] == ['SETTLEMENT_UNKNOWN'] and final['S_unseen'] == 0


@pytest.mark.parametrize('mode', ['timeout_before_accept','timeout','lost'])
def test_E15_unbound_grace(mode, trace):
    root = create(queue_case(batch(node('a'))))
    c = Controller(root)
    trace(root,'before')
    first = c.cycle('send',NOW,mode=mode)
    assert first['submission_state'] == 'SUBMISSION_UNCERTAIN'
    if mode != 'timeout_before_accept':
        c.server.show('90001','absent',NOW+1)
    for i in (59,60):
        result = Controller(root).cycle('wait'+str(i),NOW+i)
        evidence = trace(root,'grace',result)
        assert result['submission_state'] == ('REVIEW_REQUIRED' if i == 60 else 'SUBMISSION_UNCERTAIN')
        assert result['unresolved_submissions'] == 1 and evidence['reservations'][0]['active']
        assert evidence['mock_submit_calls'] == 1 and evidence['mock_accepted_jobs'] == int(mode != 'timeout_before_accept')
    if mode != 'timeout_before_accept':
        c.server.show('90001','terminal',NOW+61)
        after = Controller(root).cycle('late',NOW+61)
        assert after['scheduler_job_id'] == '90001' and after['active_controller_jobs'] == 0
        assert trace(root,'late',after)['mock_submit_calls'] == 1


@pytest.mark.parametrize('visibility,mode', [('weak','lost'), ('reused','ok'),('conflict','lost'),
                                              ('bad_accounting','ok'),('reused','lost')])
def test_E16_no_weak_adoption_or_conflict_overwrite(visibility,mode,trace):
    root = create(queue_case(batch(node('a'),node('b'))))
    c = Controller(root)
    trace(root,'before')
    c.cycle('send',NOW,mode=mode)
    c.server.show('90001',visibility,NOW+1)
    for i in (1,2):
        x = Controller(root).cycle('observe'+str(i),NOW+i)
        evidence = trace(root,visibility,x)
        assert evidence['bindings'] == [None if mode == 'lost' else '90001']
        assert evidence['mock_submit_calls'] == 1 and evidence['reservations'][0]['active']
        assert x['global_reasons']
    if visibility != 'reused' or mode != 'lost':
        c.server.show('90001','running', NOW+3)
        x = Controller(root).cycle('retry',NOW+3)
        assert x['global_reasons'] and trace(root,'after',x)['reservations'][0]['active']


def test_duplicate_identical_pe_rows_count_once():
    root = create(queue_case(batch(node('a'),node('b'))))
    c = Controller(root)
    c.cycle('send',NOW,mode='lost')
    c.server.show('90001','duplicate',NOW+1)
    x = Controller(root).cycle('check',NOW+1)
    assert x['S_seen'] == 32 and x['S_unseen'] == 0 and x['mock_submit_calls'] == 1


@pytest.mark.parametrize('field', ['jobs','slot_seconds','storage_bytes'])
@pytest.mark.parametrize('over', [0,1])
def test_settlement_boundaries_and_idempotence(field, over):
    b = batch(node('a'),node('b'))
    b['budget'] = dict(jobs=2, slot_seconds=6400, storage_bytes=400)
    b['budget'][field] -= over
    root = create(queue_case(seal(b)))
    c = Controller(root)
    first = c.cycle('send',NOW,mode='delayed')
    key = first['intent_id']
    assert Controller(root).cycle('send',NOW,mode='delayed') == first
    cost = dict(jobs=1,slot_seconds=3200,storage_bytes=200)
    with pytest.raises(InputError, match='NOT_TERMINAL'):
        c.settle(key,cost)
    c.server.show('90001','terminal',NOW+1)
    assert c.cycle('observe',NOW+1)['active_controller_jobs'] == 0
    for i in range(2):
        Controller(root).settle(key,cost)
    with pytest.raises(InputError, match='SETTLEMENT_CONFLICT'):
        c.settle(key,dict(cost,storage_bytes=201))
    decision = Controller(root).cycle('next',NOW+2)
    assert decision['budget']['b'][field]['used'] == cost[field]
    assert decision['budget']['b'][field]['reserved'] == 0
    assert decision['mock_submit_calls'] == 2-over
    assert decision['active_controller_jobs'] == 1-over
    if over:
        assert decision['blocked']['b'] == ['BUDGET_'+field.upper()]


def test_definite_failure_does_not_retry():
    root = create(queue_case(batch(node('a'))))
    result = Controller(root).cycle('send',NOW,mode='before_accept')
    assert result['mock_accepted_jobs'] == 0 and result['submission_state'] == 'NOT_DISPATCHED'
    again = Controller(root).cycle('retry',NOW+1)
    assert again['mock_submit_calls'] == 1 and again['active_controller_jobs'] == 0
    assert again['reservations'][0]['budget_reserved'] == 0


def test_inbox_does_not_override_policy_or_reuse_cycle_as_authority():
    c = Controller(create(queue_case(batch(node('a',50),node('b')))))
    assert c.inbox('req_b','pick',NOW)['mock_submit_calls'] == 0
    assert c.inbox('req_a','pick',NOW)['global_reasons'] == ['CYCLE_ID_CONFLICT']
    assert c.server.records() == []


def test_file_and_digest_replaced_together():
    c = Controller(eligible_child())
    def tamper(point):
        if point == 'E01':
            from ai_chem_input.provenance import sha256
            change(c,'E14')
            path = c.lab.root/'world.json'
            case = json.loads(path.read_bytes())
            f, = (c.lab.root/'files').iterdir()
            case['validations']['parent']['artifacts']['CHGCAR']['sha256'] = sha256(f.read_bytes())
            path.write_text(text(case))
    assert c.worker('tamper',NOW,hook=tamper)['global_reasons'] == ['SEED_CHANGED']
    assert c.server.records() == []


def test_child_positive_control_and_repeat_request():
    root = eligible_child()
    result = Controller(root).inbox('req_child','first',NOW)
    assert result['selected_request_id'] == 'req_child' and result['mock_submit_calls'] == 1
    again = Controller(root).inbox('req_child','again',NOW+1)
    assert again['scheduler_job_id'] == '90001' and again['mock_submit_calls'] == 1


@pytest.mark.parametrize('job,reason', [('39682','PARENT_EXECUTION_REJECTED'), ('40052','PARENT_EXECUTION_REJECTED'),
                                        ('40058','PARENT_EXECUTION_REJECTED'), ('40093','PARENT_HELD_OR_PENDING')])
def test_AT17_no_historical_child_handoff(job,reason):
    from pathlib import Path
    a,b = node('history',state='HISTORICAL_SUMMARY'), node('child',priority=100)
    case = queue_case(batch(a,b,node('sibling'),edges=[edge(a,b)]))
    case['summaries']['history'] = json.loads(Path('tests/fixtures/monitoring',job+'.json').read_bytes())
    c = Controller(create(case))
    result = c.worker('history', NOW)
    assert result['blocked']['child'] == [reason]
    assert result['selected_request_id'] == 'req_sibling'
    assert result['mock_submit_calls'] == 1 and result['scientific_gate'] == 'PENDING'
    assert json.loads(c.server.records()[0]['identity_json'])['request']['request_id'] == 'req_sibling'


def test_seeded_running_attempt_holds_pilot_and_unseen_slots():
    a = node('running')
    case = queue_case(batch(a,node('fresh')))
    attach(case, a, execution(a,'absent',jid='7001')[0])
    c = Controller(create(case))
    c.server.configure(288)
    result = c.cycle('restore',NOW)
    assert result['active_controller_jobs'] == 1 and result['S_unseen'] == 32
    assert result['mock_submit_calls'] == 0 and 'PILOT_LIMIT' in result['blocked']['fresh']


def test_lost_response_first_seen_terminal_allows_other_batch_same_tick(trace):
    root = create(queue_case(batch(node('first',50)), batch(node('second'),bid='second')))
    c = Controller(root)
    trace(root,'before')
    assert c.cycle('send',NOW,mode='lost')['submission_state'] == 'SUBMISSION_UNCERTAIN'
    trace(root,'lost')
    c.server.show('90001','terminal',NOW+1)
    result = Controller(root).worker('recover',NOW+1)
    assert result['selected_request_id'] == 'req_second' and result['recovered_bindings'] == 1
    assert result['active_controller_jobs'] == 1 and result['scheduler_job_id'] == '90002'
    after = trace(root,'after',result)
    assert after['bindings'] == ['90001','90002'] and after['samples'] == 1
    assert after['mock_submit_calls'] == after['mock_accepted_jobs'] == 2


def test_profile_marker_is_reread_immediately_before_cas():
    root = create(queue_case(batch(node('one'))))
    c = Controller(root)
    def replace(point):
        if point == 'E02':
            marker = root/'lab.json'
            data = json.loads(marker.read_bytes())
            data['profile']['cluster_epoch'] = 'different'
            marker.write_text(text(data))
    assert c.worker('verify',NOW,hook=replace)['global_reasons'] == ['LAB_PROFILE_CHANGED']
    assert c.server.records() == [] and not c.lab.all_intents()[0]['dispatch_fence']
