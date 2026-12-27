"""AT16. Fresh deterministic M3 runs independent of every scripted question."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from threading import Event

import pytest

from ai_chem_input.early_integration import report, contracts
from ai_chem_input.early_integration.agent import run
from ai_chem_input.early_integration.audit import Audit
from ai_chem_input.early_integration.budget import Ledger, Profile
from ai_chem_input.early_integration.m3 import from_m3
from ai_chem_input.early_integration.scripted import Tape
from ai_chem_input.monitoring import replay
from ai_chem_input.monitoring.assessment import evaluate
from ai_chem_input.provenance import canonical
from ai_chem_input.queue import preview
from ai_chem_input.queue.observed import observation_case
from eib_support import fixtures, scope, host
import queue_support


def cycle():
    cap, measured, hist = fixtures()
    inputs = canonical((cap, hist))
    ctx, visibility = scope(cap, hist)
    current = evaluate(cap)
    assert current == measured
    snap = from_m3(ctx, cap, current, hist, visibility=visibility)
    observed = preview(observation_case(cap))
    assert observed['selected_request_id'] is None and not observed['ranked_candidates']
    s = host(snap, ctx=ctx, now=ctx.as_of)
    page = s.dispatch('list_calculations', dict(view='CALCULATIONS', window='SNAPSHOT',
                                               cursor=None, limit=10))
    linked, = page['data']['items']
    tracked = s.dispatch('get_job_status', dict(record_ref=linked['record_ref']))['data']
    del tracked['record_ref']  # session-specific random alias, stable identity retained in origins
    assert tracked['identity_verified'] and tracked['scheduler'] == 'RUNNING'
    assert tracked['execution'] == 'UNKNOWN'
    resources = s.dispatch('get_available_resources', {})
    assert resources['reasons'] == ['PILOT_LIMIT'] and resources['data']['selected_request_id'] is None
    assert resources['status'] == 'HOLD' and resources['data']['total'] == 64
    scenes = [queue_support.scene(i) for i in (1, 2)]
    approvals = canonical(scenes)
    decisions = [preview(scene) for scene in scenes]
    assert [d['selected_request_id'] for d in decisions] == [None, 'req_independent']
    assert not any(d['live_dispatch_allowed'] for d in decisions)
    assert approvals == canonical(scenes) and inputs == canonical((cap,hist))
    return canonical(dict(view=asdict(snap), inventory=current, axes=[replay(h) for h in hist],
                          observed=observed, tracked=tracked, resources=resources['data'],
                          queue=decisions, local=[report.demo(name, Audit()) for name in (
                              'missing-ledger', 'accounting-only', 'draft-two-spins')]))


def question(audit):
    cap, measured, hist = fixtures()
    ctx, visibility = scope(cap, hist)
    snap = from_m3(ctx, cap, measured, hist, visibility=visibility)
    return host(snap, ctx=ctx, now=ctx.as_of, audit=audit)


class Broken(Audit):
    def agent(self, **event):
        if event['status'] == 'ANSWER':
            raise OSError('SECRET')
        super().agent(**event)


@pytest.mark.parametrize('case,frames,reason,n', [
    ('off', '', None, 0), ('normal','resources RESOURCES', None, 2),
    ('opposite','resources opposite','ANSWER_SCHEMA',2),
    ('timeout','resources timeout','TIMEOUT',2), ('format','invalid','SCHEMA',1),
    ('calls','resources '*7,'CALL_LIMIT',7), ('cost','resources','COST_LIMIT',0),
    ('connector','crash','CONNECTOR',1), ('response','absent','NO_RESPONSE',1),
    ('audit','resources RESOURCES','AUDIT_UNAVAILABLE',2)])
def test_at16_independent_cycle(case, frames, reason, n):
    baseline = cycle()
    audit = Broken() if case == 'audit' else Audit()
    ledger = Ledger(Profile(total_limit=1) if case == 'cost' else Profile())
    result = run(question(audit), 'U2', mode='LOCAL_OFF' if case=='off' else 'SCRIPTED',
                 provider=Tape(frames), ledger=ledger)
    assert result['requests'] == n and result['block'] == reason
    assert result['selected_request_id'] is None and result['guards'] == contracts.guards()
    assert result['answer_kind'] == ('RESOURCES' if case=='normal' else 'LOCAL_OFF')
    if case == 'audit':
        assert result['facts'] == ['확인할 수 없음'] and 'SECRET' not in str((result,audit.events))
    if case in ('normal','opposite','timeout','calls'):
        assert 'PILOT_LIMIT' in result['unresolved']
    assert result['status'] == 'HOLD' and cycle() == baseline


def test_at16_m3_runs_while_waiting():
    before = cycle()
    started, resume = Event(), Event()

    class Pause(Tape):
        def respond(self, *args):
            started.set()
            if not resume.wait(10):
                raise TimeoutError
            return super().respond(*args)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(run, question(Audit()), 'U2', mode='SCRIPTED',
                             provider=Pause('resources RESOURCES'), ledger=Ledger())
        try:
            assert started.wait(5)
            assert cycle() == before and not future.done()
        finally:
            resume.set()
        assert future.result(timeout=5)['answer_kind'] == 'RESOURCES'


@pytest.mark.parametrize('failure', ['first', 'tool', 'answer'])
def test_audit_failure_no_model_publication(failure):
    class Failed(Broken):
        def agent(self, **event):
            if failure == 'first':
                raise RuntimeError
            super().agent(**event)
        def record(self, **event):
            if failure == 'tool':
                raise RuntimeError
            super().record(**event)
    r = run(question(Failed()), 'U2', mode='SCRIPTED', provider=Tape('resources RESOURCES'), ledger=Ledger())
    assert r['block'] == 'AUDIT_UNAVAILABLE' and r['requests'] == ['first','tool','answer'].index(failure)
    assert r['facts'] == ['확인할 수 없음'] and not r['draft']
