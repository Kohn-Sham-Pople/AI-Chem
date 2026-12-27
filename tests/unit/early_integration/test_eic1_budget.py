"""Synthetic cost accounting and time isolation. No waits for real deadlines."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from ai_chem_input.early_integration.agent import run, SECOND
from ai_chem_input.early_integration.audit import Audit
from ai_chem_input.early_integration.budget import Block, Ledger, Profile, Question
from ai_chem_input.early_integration.scripted import Tape
from eib_support import host


@pytest.mark.parametrize('changes,reason', [
    (dict(price_version=''), 'PROFILE'), (dict(currency='USD'), 'PROFILE'),
    (dict(output_rate=None), 'PROFILE'), (dict(input_rate=False), 'PROFILE'),
    (dict(output_limit=0), 'PROFILE'), (dict(version=''), 'PROFILE'),
    (dict(model='other'), 'PROFILE'), (dict(unit=''), 'PROFILE'),
    (dict(input_limit=100), 'INPUT_LIMIT'), (dict(daily_limit=100), 'DAILY_LIMIT'),
    (dict(total_limit=100), 'COST_LIMIT')])
def test_preflight(changes, reason):
    ledger = Ledger(replace(Profile(), **changes))
    log = Audit()
    result = run(host(audit=log), 'U1', mode='SCRIPTED', provider=Tape('resources'), ledger=ledger)
    assert result['block'] == reason and result['requests'] == ledger.total == 0
    assert log.events[-1]['block_codes'] == [reason]


def test_reservation_before_concurrent_requests_and_settlement():
    ledger = Ledger(Profile(output_limit=10, daily_limit=30, total_limit=60))

    def reserve(_):
        try:
            return ledger.reserve(Question(), 1, 10)
        except Block as exc:
            assert str(exc) == 'DAILY_LIMIT'
    with ThreadPoolExecutor(2) as pool:
        winners = list(filter(None, pool.map(reserve, range(2))))
    one, = winners
    assert ledger.total == one.maximum == 30
    with pytest.raises(Block):
        ledger.settle(one, dict(input_tokens=11, output_tokens=1, total_tokens=12))
    assert ledger.total == 30
    usage = dict(input_tokens=4, output_tokens=1, total_tokens=5)
    assert ledger.settle(one, usage) == ledger.total == 6
    with pytest.raises(Block):
        ledger.settle(one, usage)
    ledger.reserve(Question(), 1, 4)
    ledger.reserve(Question(), 2, 10)
    assert ledger.total == 60
    with pytest.raises(Block, match='COST_LIMIT'):
        ledger.reserve(Question(), 3, 1)


@pytest.mark.parametrize('frame', ['timeout', 'absent', 'crash', 'unmetered', 'oversize'])
def test_no_refund_for_unknown_usage(frame):
    ledger = Ledger(Profile(daily_limit=20000))
    log = Audit()

    def send():
        return run(host(audit=log), 'U1', mode='SCRIPTED', provider=Tape(frame), ledger=ledger)
    r = send()
    trace = log.events[-1]
    assert trace['usage_unknown'] and r['usage_unknown'] and trace['synthetic_cost'] is None
    assert r['synthetic_cost'] == trace['maximum'] == ledger.total > 10000
    assert send()['block'] == 'DAILY_LIMIT' and ledger.total == trace['maximum']
    assert not r['actual_cost']


@pytest.mark.parametrize('delays,reason,count', [
    ([30*SECOND], 'TIMEOUT', 0),
    ([30*SECOND-1, 1], None, 1),
    ([25*SECOND]*3 + [15*SECOND], 'TIMEOUT', 3),
    ([25*SECOND]*3 + [15*SECOND-1], None, 3),
    ([-1], 'CLOCK', 0)])
def test_injected_deadlines(delays, reason, count):
    now = 1

    class Advance(Tape):
        def respond(self, turn, sequence, payload):
            nonlocal now
            now += delays[sequence-1]
            return super().respond(turn, sequence, payload)
    s = host()
    r = run(s, 'U2', mode='SCRIPTED', provider=Advance('resources '*(len(delays)-1)+'RESOURCES'),
            ledger=Ledger(), clock=lambda: now)
    assert r['block'] == reason and r['requests'] == len(delays) and s._sequence == count
    assert r['usage_unknown'] == bool(reason)


def test_missing_price_and_excessive_output():
    for profile, reason, sent in [(None, 'PROFILE', 0), (Profile(output_limit=31), 'USAGE_UNKNOWN', 1)]:
        r = run(host(), 'U2', mode='SCRIPTED', provider=Tape('resources'), ledger=Ledger(profile))
        assert r['requests'] == sent and r['block'] == reason and not r['tools']
