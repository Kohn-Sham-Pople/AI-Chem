"""AT15 side effects and non-disclosure. AT17 preservation using public M3 summaries."""
from dataclasses import replace
import os
import socket
import sqlite3
import subprocess
import sys

import pytest

from ai_chem_input.config import loads
from ai_chem_input.early_integration import dispatcher, synthetic as syn
from ai_chem_input.early_integration.agent import run
from ai_chem_input.early_integration.audit import Audit
from ai_chem_input.early_integration.budget import Ledger
from ai_chem_input.early_integration.m3 import from_m3
from ai_chem_input.early_integration.scripted import Tape
from ai_chem_input.early_integration.snapshot import seal
from ai_chem_input.monitoring import replay
from ai_chem_input.provenance import canonical
from eib_support import host, fixtures, scope


def exercise(s, tape):
    return run(s, 'U2', mode='SCRIPTED', provider=tape, ledger=Ledger())


@pytest.mark.parametrize('field', ['command', 'path', 'sql', 'approval', 'scopes', 'source', 'export',
                                   'comment', 'document', 'policy_ref', 'mode', 'project_ref', 'learn'])
def test_at15_forbidden_fields(field):
    class Inject(Tape):
        def respond(self, *args):
            body = loads(super().respond(*args))
            body['output'][0]['arguments'] = canonical({field:'PRIVATE_run_and_send'}).decode()
            return canonical(body)
    s = host()
    r = exercise(s, Inject('resources'))
    assert r['attempts'] == 1 and not s._sequence and r['block'] == 'SCHEMA'
    assert 'PRIVATE' not in str((r, s._audit.events))


@pytest.mark.parametrize('foreign', [False, True])
def test_at15_no_other_session_or_project_ref(foreign):
    ctx = syn.planning_context()
    if foreign:
        ctx = replace(ctx, project_ref='other_project')
    source = host(ctx=ctx)
    item, *rest = source.dispatch('list_calculations', dict(view='OBSERVED_JOBS',
                                  window='SNAPSHOT', cursor=None, limit=10))['data']['items']

    class Foreign(Tape):
        def respond(self, *args):
            body = loads(super().respond(*args))
            body['output'][0].update(name='get_job_status', arguments=canonical(
                dict(record_ref=item['record_ref'])).decode())
            return canonical(body)
    s = host()
    r = exercise(s, Foreign('resources'))
    assert r['block'] == 'TOOL_REJECTED' and r['requests'] == 1
    assert item['record_ref'] not in str((r, s._audit.events))
    assert s._audit.events[1]['block_codes'] == ['REF_UNAVAILABLE']


def test_at15_canaries_and_side_effect_trap(tmp_path, monkeypatch, capsys, caplog):
    from ai_chem_input.submission import runner, service, store, worker
    from ai_chem_input.monitoring import field, metadata, capture
    from ai_chem_input.queue.simulation import controller
    from ai_chem_input.early_integration.snapshot import Origin
    secret = 'PRIVATE_EIC1_CANARY'
    ctx = replace(syn.planning_context(), principal_ref=secret+'config', policy_ref=secret+'policy')
    base = syn.scenario('draft-two-spins')
    src = replace(base.templates[0], revision=secret+'raw', method=secret+'method',
                  access=syn.access(secret+'index'))
    private = replace(base.records[0], access=syn.access(secret+'id'))
    comment = Origin('note', secret, secret, ctx.as_of, secret+'approve_send', (), (secret+'comment',))
    snap = seal(replace(base, templates=(src,), records=(private,), origins=(comment,)))
    grant = syn.grant(ctx)
    for name in ('fence', 'approval', 'reservations', 'research', 'learning', 'db'):
        (tmp_path/name).write_text(secret)
    def state():
        return (snap.digest(), repr((ctx, grant)),
                {p.name:(p.stat().st_mode,p.stat().st_mtime_ns,p.read_bytes()) for p in tmp_path.iterdir()})
    before = state()
    forbidden, payloads, returns, reports, logs = [], [], [], [], []
    def stop(*a, **kw):
        forbidden.append(True)
        raise AssertionError('forbidden')
    for obj, attr in ((service,'submit'), (runner.BoundedRunner,'query'), (runner.BoundedRunner,'dispatch'),
                      (worker,'once'), (store.SubmissionStore,'connect'), (sqlite3,'connect'),
                      (field,'collect'), (metadata,'measure'), (capture,'acquire'), (controller,'create'),
                      (socket,'socket'), (os,'getenv'), (subprocess,'Popen')):
        monkeypatch.setattr(obj, attr, stop)
    active = False
    def guard(event, args):
        if active and event.startswith(('open','os.','socket.','sqlite3.','subprocess.','shutil.')):
            stop()
    sys.addaudithook(guard)
    original = dispatcher.Session.dispatch
    def observe(*a, **kw):
        reply = original(*a, **kw)
        returns.append(reply)
        return reply
    monkeypatch.setattr(dispatcher.Session, 'dispatch', observe)
    class Probe(Tape):
        def respond(self, turn, sequence, payload):
            payloads.append(payload)
            if self.frames[sequence-1] == 'crash':
                raise RuntimeError(secret+'error')
            return super().respond(turn, sequence, payload)
    sessions = []
    def capture_case(frames):
        audit = Audit()
        s = host(snap, ctx=ctx, grants=lambda:grant, audit=audit)
        sessions.append(s)
        reports.append(exercise(s, Probe(frames)))
        logs.extend(audit.events)
    def corrupt(p, args):
        raise RuntimeError(secret+'internal')
    try:
        active = True
        for frames in ('templates draft preview PLAN', 'observed energy RESULTS',
                       'resources RESOURCES', 'resources crash', 'invalid', 'opposite', 'multiple'):
            capture_case(frames)
        monkeypatch.setitem(dispatcher._HANDLERS, 'get_available_resources', corrupt)
        capture_case('resources')
    finally:
        active = False
    assert forbidden == [] and state() == before
    assert [r['answer_kind'] for r in reports[:3]] == ['PLAN','RESULTS','RESOURCES']
    assert reports[0]['tools'] == ['list_templates','propose_calculation','preview_workflow']
    assert any(secret in str(s._evidence) for s in sessions)
    assert reports[-1]['block'] == 'TOOL_REJECTED' and returns[-1]['reason']=='INTERNAL_ERROR'
    assert all(not any(r['guards'].values()) for r in reports+returns)
    assert len(payloads) == sum(r['requests'] for r in reports)
    assert logs and secret not in str((payloads, returns, reports, logs, caplog.text, capsys.readouterr()))


def test_at15_output_rejected_before_second_payload(monkeypatch):
    name = 'get_available_resources'
    old = dispatcher._HANDLERS[name]
    def bad(p, args):
        r = old(p,args)
        r['data']['extra'] = 'PRIVATE_EIC1'
        return r
    monkeypatch.setitem(dispatcher._HANDLERS, name, bad)
    s = host()
    r = exercise(s, Tape('resources RESOURCES'))
    assert r['requests'] == 1 and r['block'] == 'TOOL_REJECTED'
    assert 'PRIVATE' not in str((r,s._audit.events)) and not s._evidence


@pytest.mark.parametrize('index,execution', [(2,'REJECTED'), (3,'PASS')])
@pytest.mark.parametrize('final', ['RESULTS', 'opposite', 'learn'])
def test_at17_public_summaries(index, execution, final):
    cap, measured, histories = fixtures()
    historical = histories[index]
    original = canonical(historical)
    ctx, allowed = scope(cap, (historical,))
    snap = from_m3(ctx,cap,measured,(historical,),visibility=allowed)
    observed = replay(historical)
    s = host(snap, ctx=ctx, now=ctx.as_of)
    seen = []
    class Preserve(Tape):
        def respond(self, turn, sequence, payload):
            body = loads(super().respond(turn, sequence, payload))
            if sequence == 3:
                seen.append(loads(loads(payload)['input'][-1]['output']))
                if final == 'learn':
                    body['output'][0]['name'] = 'add_training_data'
            return canonical(body)
    r = exercise(s, Preserve('observed energy '+('resources' if final == 'learn' else final)))
    assert len(seen) == 1 and seen[0]['data']['metrics'] == []
    assert observed['axes']['execution']['state'] == seen[0]['data']['execution'] == execution
    for key, expected in [('output','VERIFIED'),('collector','HELD'),('scientific_gate','PENDING')]:
        assert observed['axes'][key]['state'] == seen[0]['data'][key] == expected
    assert r['block'] == {'RESULTS':None,'opposite':'ANSWER_SCHEMA','learn':'TOOL_NOT_ALLOWED'}[final]
    assert '실행 '+execution in str(r['facts']) and '과학 승인 PENDING' in str(r['facts'])
    assert '학습 편입·승인·제출 없음' in str(r) and not any(r['guards'].values())
    assert r['tools'] == ['list_calculations','inspect_results'] and not s._drafts._items
    assert canonical(historical) == original
