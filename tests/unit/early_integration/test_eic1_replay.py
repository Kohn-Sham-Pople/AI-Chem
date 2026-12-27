"""One-use and idempotency tests through the existing dispatcher lock."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from ai_chem_input.early_integration import dispatcher, drafts, synthetic as syn
from ai_chem_input.early_integration.agent import run
from ai_chem_input.early_integration.budget import Ledger
from ai_chem_input.early_integration.scripted import Tape, _plan
from ai_chem_input.early_integration.snapshot import seal
from eib_support import host, LIST, PLAN, PREVIEW

TOOL = 'list_templates'


def test_same_normalized_json_concurrent_draft_once(monkeypatch):
    s = host()
    turn, _, _ = s.begin_question()
    first = s.dispatch(TOOL, LIST, call_id=turn+'_1')
    args = _plan(first['data']['items'][0])
    first.clear()
    replay = s.dispatch(TOOL, ' { "subject_ref":null, "cursor":null, "limit":10 }', call_id=turn+'_1')
    assert replay['data']['items']
    original, calls = drafts.project, []

    def count(*a):
        calls.append(True)
        return original(*a)
    monkeypatch.setattr(drafts, 'project', count)
    with ThreadPoolExecutor(2) as pool:
        a, b = list(pool.map(lambda _: s.dispatch(PLAN, args, call_id=turn+'_3'), range(2)))
    assert a == b and 'data' in a and a is not b and calls == [True]
    assert len(s._drafts._items) == 1
    assert s.dispatch(TOOL, dict(LIST, limit=2), call_id=turn+'_1')['status'] == 'DENIED'
    assert s.dispatch('get_available_resources', {}, call_id=turn+'_1')['status'] == 'DENIED'
    assert s.dispatch(TOOL, LIST, call_id=turn+'_1')['reason'] == 'CALL_LIMIT'
    assert not s.question_view(turn)[0] and len(s.question_view(turn)[1]) == 2


@pytest.mark.parametrize('fault', ['close', 'grant', 'project', 'expiry', 'evidence', 'alias',
                                   'key', 'time', 'snapshot', 'draft', 'access_expiry'])
def test_replay_requires_current_authority(fault):
    ctx = syn.planning_context()
    clock, grant = ctx.as_of, syn.grant(ctx)
    base = syn.scenario('draft-two-spins')
    snap = seal(replace(base, subjects=(replace(base.subjects[0], expires_at=clock+2),)))
    s = host(snap, now=lambda: clock, grants=lambda: grant)
    turn, _, _ = s.begin_question()
    first = s.dispatch(TOOL, LIST, call_id=turn+'_1')
    args = _plan(first['data']['items'][0])
    made = s.dispatch(PLAN, args, call_id=turn+'_2')
    ref = made['data']['draft_ref']
    assert s.dispatch(PREVIEW, dict(draft_ref=ref), call_id=turn+'_3')['data']
    if fault == 'close':
        s.close()
    if fault == 'grant':
        grant = replace(grant, scopes=grant.scopes - {PLAN})
    if fault == 'project':
        grant = replace(grant, project_ref='different')
    if fault in ('alias', 'key', 'evidence'):
        revoked = dict(alias=ref, key='material', evidence=made['evidence'][0]['ref'])[fault]
        grant = replace(grant, revoked=frozenset({revoked}))
    if fault == 'expiry':
        clock = ctx.expires_at
    if fault == 'access_expiry':
        clock += 2
    if fault == 'time':
        clock -= 1
    if fault == 'snapshot':
        s._snapshot = base
    if fault == 'draft':
        s.invalidate(ref)
    assert 'data' not in s.dispatch(PLAN, args, call_id=turn+'_2')
    with pytest.raises(dispatcher.Stop):
        s.question_view(turn)


def test_fresh_id_and_failure_tombstone():
    s, other = host(), host()
    turn, _, _ = s.begin_question()
    other.begin_question()
    key = turn+'_1'
    assert s.dispatch(TOOL, {}, call_id=key)['reason'] == 'SCHEMA'
    assert 'data' not in s.dispatch(TOOL, LIST, call_id=key)
    assert 'data' not in other.dispatch(TOOL, LIST, call_id=key)
    assert 'data' not in s.dispatch(TOOL, LIST, call_id=turn+'_4')
    assert 'data' not in s.dispatch(TOOL, LIST, call_id=turn+'_4')
    assert 'data' not in s.dispatch(TOOL, LIST)
    assert not s.question_view(turn)[1]


def test_duplicate_history_does_not_publish_again(monkeypatch):
    s = host()
    name = 'get_available_resources'
    handle, calls = dispatcher._HANDLERS[name], []

    def once(*args):
        calls.append(True)
        return handle(*args)
    monkeypatch.setitem(dispatcher._HANDLERS, name, once)
    r = run(s, 'U2', mode='SCRIPTED', provider=Tape('resources duplicate RESOURCES'), ledger=Ledger())
    assert r['attempts'] == s._sequence == 2 and r['requests'] == 3 and calls == [True]
    assert r['tools'] == [name, name] and len(s._calls) == 1


@pytest.mark.parametrize('after', [1, 2])
def test_revoke_during_wait_never_releases_results(after):
    grant = syn.grant(syn.planning_context())
    s = host(grants=lambda: grant)

    class Revoke(Tape):
        def respond(self, turn, sequence, payload):
            nonlocal grant
            if sequence == after:
                grant = replace(grant, active=False)
            return super().respond(turn, sequence, payload)
    r = run(s, 'U2', mode='SCRIPTED', provider=Revoke('resources RESOURCES'), ledger=Ledger())
    assert r['block'] == 'ACCESS_CHANGED' and r['requests'] == after
    assert r['facts'] == ['확인할 수 없음'] and s._sequence == after-1
