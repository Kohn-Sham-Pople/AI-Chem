from contextlib import closing
import multiprocessing
import os
import sqlite3

import pytest

from ai_chem_input.config import loads
from ai_chem_input.queue.simulation.controller import Controller, create
from ai_chem_input.queue.simulation.lab import Lab, text
from ai_chem_input.queue.simulation.server import Server
from ai_chem_input.submission import receipts
from queue_support import batch, node, queue_case, NOW

CTX = multiprocessing.get_context('fork')


def single():
    return create(queue_case(batch(node('a'))))


def kill_at(root, event):
    def stop(point):
        if event == point:
            os._exit(87)
    Controller(root).cycle('first', NOW, hook=stop)


def crash(root, event):
    process = CTX.Process(target=kill_at, args=(root, event))
    process.start()
    process.join(10)
    assert process.exitcode == 87


@pytest.mark.parametrize('event', ['E01','E02','E03','E04','E05','E06','E07'])
def test_process_exit_and_reopen(event, trace):
    root = single()
    trace(root, 'before')
    crash(root, event)
    fault = trace(root, event)
    assert len(fault['states']) == int(event != 'E01')
    assert len(fault['fences']) == int(event >= 'E03')
    assert len(fault['receipts']) == int(event >= 'E06')
    assert fault['mock_submit_calls'] == fault['mock_accepted_jobs'] == int(event >= 'E04')
    assert ('90001' in fault['bindings']) == (event == 'E07')
    server = Server(Lab(root))
    if event in ('E01', 'E02'):
        server.configure(320)
        stop = Controller(root).worker('saturated', NOW+1)
        assert stop['global_reasons'] or stop['blocked']['a'] == ['QUOTA_EXCEEDED']
        assert trace(root, 'fresh_capacity_block', stop)['mock_submit_calls'] == 0
        server.configure(288)
    recovered = Controller(root).inbox('req_a', 'recover', NOW+2)
    end = trace(root, 'recover', recovered)
    assert end['mock_submit_calls'] == end['mock_accepted_jobs'] == int(event != 'E03')
    assert len(end['fences']) == len(end['reservations']) == 1
    assert end['reservations'][0]['active'] == end['reservations'][0]['budget_reserved'] == 1
    if event != 'E01':
        assert end['reservations'] == fault['reservations']
    if event == 'E03':
        assert end['bindings'] == [None] and end['states'] == ['SUBMISSION_UNCERTAIN']
        assert 'FENCED_REVIEW_REQUIRED' in recovered['recovery_action']
    else:
        assert end['bindings'] == end['server_jobs'] == ['90001']
    if event in ('E04','E05','E06'):
        assert recovered['recovered_bindings'] == 1
        assert ('RECOVER_RECEIPT' if event == 'E06' else 'RECOVER_BINDING') in recovered['recovery_action']
    if event == 'E07':
        with closing(Lab(root).connect()) as db:
            result = loads(db.execute("SELECT result FROM cycles WHERE cycle_id='first'").fetchone()[0])
        assert result['reconstructed_at'] == NOW+2 and result['scheduler_job_id'] == '90001'
    for i in range(3):
        result = Controller(root).worker('retry'+str(i), NOW+3+i)
        after = trace(root, 'restart', result)
        assert after['mock_submit_calls'] == end['mock_submit_calls'] and after['reservations'] == end['reservations']


def test_E06_conflicting_receipt_is_not_overwritten(trace):
    root = single()
    trace(root, 'before')
    crash(root, 'E06')
    receipt, = root.glob('state/submissions/*/dispatch_result.json')
    bad = loads(receipt.read_bytes())
    bad['parsed_job_id'] = '98765'
    receipt.write_text(text(bad))
    trace(root, 'altered')
    result = Controller(root).worker('review', NOW+1)
    assert result['global_reasons'] == ['RECEIPT_INVALID']
    assert trace(root, 'after', result)['bindings'] == [None]
    assert receipt.read_text() == text(bad)


def contest(root, start, release, output):
    def at_fence(point):
        if point == 'E03':
            start.set()
            assert release.wait(8)
    output.put(Controller(root).inbox('req_a','winner',NOW, hook=at_fence))


@pytest.mark.parametrize('other', [False, True], ids=['E08','E09'])
def test_real_lock_competition(other, trace):
    root = create(queue_case(batch(node('a', 20),node('b'))))
    c = Controller(root)
    c.server.configure(288)
    trace(root, 'before')
    start, release, output = CTX.Event(), CTX.Event(), CTX.Queue()
    p = CTX.Process(target=contest, args=(root,start,release,output))
    p.start()
    try:
        assert start.wait(8)
        loser = c.inbox('req_b' if other else 'req_a','loser',NOW)
        assert loser['global_reasons'] == ['BUSY']
        assert trace(root, 'fence_under_contention', loser)['mock_submit_calls'] == 0
    finally:
        release.set()
        p.join(10)
    assert p.exitcode == 0
    assert output.get(timeout=1)['scheduler_job_id'] == '90001'
    final = Controller(root).inbox('req_b' if other else 'req_a', 'loser', NOW+1)
    assert final['S_seen'] == 320 and final['S_unseen'] == 0
    assert 'PILOT_LIMIT' in final['blocked']['b']
    assert final['budget']['b']['jobs']['reserved'] == 1
    assert trace(root, 'after', final)['mock_submit_calls'] == 1


def simultaneous_registration(root, barrier, output):
    from ai_chem_input.errors import InputError
    lab = Lab(root)
    barrier.wait(timeout=8)
    try:
        output.put(lab.register([batch(node('a'))]))
    except InputError as exc:
        output.put(exc.code)


def test_parallel_registration():
    from queue_support import profile
    lab = Lab.create(profile())
    output, barrier = CTX.Queue(), CTX.Barrier(2)
    procs = [CTX.Process(target=simultaneous_registration, args=(lab.root,barrier,output)) for _ in range(2)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(10)
        assert p.exitcode == 0
    results = [output.get(timeout=1) for _ in procs]
    assert results.count('REGISTERED') == 1 and set(results) <= {'BUSY','EXISTING','REGISTERED'}
    assert lab.register([batch(node('a'))]) == 'EXISTING'
    assert lab.batches() == [batch(node('a'))]


@pytest.mark.parametrize('restore', ['db','checkpoint','server','epoch'])
def test_E10_stale_controller(restore, trace):
    root = single()
    c = Controller(root)
    trace(root, 'before')
    lab = c.lab
    old, anchor = lab.path.read_bytes(), lab.anchor.read_bytes()
    assert c.cycle('send',NOW)['mock_accepted_jobs'] == 1
    sent = trace(root, 'sent')
    lab.path.write_bytes(old)
    if restore in ('checkpoint','server'):
        lab.anchor.write_bytes(anchor)
    if restore == 'server':
        lab.ledger.rename(root/'external_fences')
        lab.state.rename(root/'external_receipts')
    if restore == 'epoch':
        with closing(lab.connect()) as db, db:
            db.execute("UPDATE submission_schema_meta SET state_epoch='old'")
    trace(root, 'stale')
    result = Controller(root).cycle('repeat',NOW+1)
    assert result['global_reasons'] == [dict(db='STALE_CONTROLLER_DB', checkpoint='FENCE_DIVERGENCE',
                                           server='SERVER_DIVERGENCE', epoch='STORE_EPOCH_MISMATCH')[restore]]
    assert trace(root, 'after', result)['server_jobs'] == sent['server_jobs'] == ['90001']
    assert len(list(root.rglob('dispatch_result.json'))) == 1


@pytest.mark.parametrize('fault', ['busy','pre_commit','receipt','partial','bind','checkpoint'])
def test_E17_storage_failures(fault, monkeypatch, trace):
    root = single()
    c = Controller(root)
    lab = c.lab
    trace(root, 'before')
    def fail(*args, **kwargs):
        raise sqlite3.OperationalError('write failed')
    with closing(lab.connect()) as blocker, monkeypatch.context() as m:
        if fault == 'busy':
            blocker.execute('BEGIN IMMEDIATE')
        elif fault == 'pre_commit':
            m.setattr(lab,'arm_dispatch',fail)
        elif fault == 'receipt':
            m.setattr(receipts,'persist_outcome',fail)
        elif fault == 'partial':
            publish = receipts.publish
            def partial(path,data):
                if path.name == 'dispatch_result.json':
                    raise OSError('full')
                return publish(path,data)
            m.setattr(receipts,'publish', partial)
        elif fault == 'bind':
            m.setattr(lab,'transition',fail)
        def sabotage(point):
            if fault == 'checkpoint' and point == 'E02':
                m.setattr(lab, 'checkpoint',fail)
        result = c.cycle('attempt', NOW, hook=sabotage)
        assert result['global_reasons'] == ['STORAGE_FAILURE']
    during = trace(root, fault, result)
    assert during['mock_submit_calls'] == int(fault in ('bind','receipt','partial'))
    assert len(during['receipts']) == int(fault == 'bind')
    after = Controller(root).cycle('next', NOW+1)
    end = trace(root,'after',after)
    if fault in ('partial','checkpoint'):
        assert after['global_reasons'] == ['RECEIPT_INCOMPLETE' if fault == 'partial' else 'STALE_CONTROLLER_DB']
        assert end['mock_submit_calls'] == during['mock_submit_calls']
    else:
        assert end['bindings'] == ['90001'] and end['mock_submit_calls'] == 1
    if during['fences']:
        assert end['fences'] == during['fences']


def test_E18_repeat_observation_and_cycle(trace):
    root = single()
    trace(root,'before')
    crash(root,'E03')
    trace(root,'interrupted')
    result = Controller(root).cycle('replay', NOW+1)
    for i in range(4):
        assert Controller(root).cycle('replay',NOW+1) == result
        x = Controller(root).cycle('again'+str(i),NOW+1)
        r = trace(root,'repeat',x)
        assert r['mock_submit_calls'] == 0 and r['samples'] == 1
        assert r['states'] == ['SUBMISSION_UNCERTAIN'] and r['reservations'][0]['active']
        assert r['reservations'][0]['slot_seconds'] == 3200 and r['reservations'][0]['storage_bytes'] == 200


def test_E05_weak_record_never_supplies_a_binding(trace):
    root = single()
    trace(root,'before')
    crash(root,'E05')
    Server(Lab(root)).show('90001','weak',NOW+1)
    trace(root,'weak')
    result = Controller(root).cycle('recover',NOW+1)
    assert 'WEAK_IDENTITY' in result['recovery_action']
    evidence = trace(root,'after',result)
    assert evidence['bindings'] == [None] and evidence['mock_submit_calls'] == 1


def test_E09_two_distinct_previews_cannot_spend_last_slots(trace):
    root = create(queue_case(batch(node('a',20)),batch(node('b'),bid='second')))
    c = Controller(root)
    c.server.configure(288)
    trace(root,'before')
    # Worker A holds only a preview. Another controller gets a fresh
    # eligible B, commits, and exits before A retakes the lock.
    def compete(point):
        if point != 'E01':
            return
        path = root/'world.json'
        raw = path.read_bytes()
        data = loads(raw)
        data['control']['consumed_approvals'] = ['sim_batch1']
        path.write_text(text(data))
        p = CTX.Process(target=send_second, args=(root,))
        p.start()
        p.join(10)
        assert p.exitcode == 0
        assert trace(root,'winner')['bindings'] == ['90001']
        path.write_bytes(raw)
    final = c.inbox('req_a','first',NOW,hook=compete)
    assert 'PILOT_LIMIT' in final['blocked']['a'] and 'QUOTA_EXCEEDED' in final['blocked']['a']
    assert final['S_seen'] == 320 and 'SELECTION_CHANGED' in final['recovery_action']
    assert trace(root,'after',final)['mock_submit_calls'] == 1


def send_second(root):
    result = Controller(root).inbox('req_b','second',NOW)
    assert result['selected_request_id'] == 'req_b' and result['mock_submit_calls'] == 1


def test_E02_expired_approval_cannot_resume(trace):
    root = single()
    trace(root,'before')
    crash(root,'E02')
    trace(root,'pending')
    result = Controller(root).worker('expired',NOW+100)
    assert result['global_reasons'] == ['PENDING_RECHECK_BLOCKED']
    end = trace(root,'after',result)
    assert not end['fences'] and end['mock_submit_calls'] == 0 and end['reservations'][0]['active']


def test_E03_db_commit_without_file_is_not_retryable(monkeypatch, trace):
    root = single()
    trace(root,'before')
    def fail(*args):
        raise OSError('no directory sync')
    with monkeypatch.context() as m:
        m.setattr(receipts,'fence_file', fail)
        initial = Controller(root).cycle('send',NOW)
    assert trace(root,'after_cas',initial)['states'] == ['DISPATCH_ARMED']
    rejected = Controller(root).cycle('repeat',NOW+1)
    assert rejected['global_reasons'] == ['FENCE_DIVERGENCE']
    assert trace(root,'after',rejected)['mock_submit_calls'] == 0
