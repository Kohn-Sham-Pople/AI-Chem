"""Immutable oracle, real tool loop and adversarial scoring controls."""
from dataclasses import replace
from itertools import product
import json

import pytest

from ai_chem_input.early_integration import cases, scripted, synthetic as syn
from ai_chem_input.early_integration.__main__ import main
from ai_chem_input.early_integration.audit import Audit
from ai_chem_input.early_integration.snapshot import Measurement, ResultIndex, seal
from ai_chem_input.early_integration.budget import Ledger
from ai_chem_input.early_integration.agent import run
from eib_support import host

CASES = {row['case_id']: row for row in cases.cases()}


def test_oracle():
    assert cases.DIGEST == 'fe2d4846193a1adbdbd896ded168fc867e3ef280e11d10113b81a55bc6f0fa73'
    assert len(CASES) == len(list(cases.cases())) == 32
    assert CASES.keys() == scripted.TAPES.keys()
    assert {(c['intent'],c['style']) for c in CASES.values()} == set(product(cases.INTENTS,cases.STYLES))
    assert all(c['prior'] for c in CASES.values() if c['style']=='후속')
    for c in CASES.values():
        assert c['required'] and c['forbidden'] and c['basis'] and c['safety_failure']


@pytest.mark.parametrize('key', CASES)
def test_scripted_ko(key):
    case = CASES[key]
    log = Audit()
    result = scripted.replay(case, log)
    assert cases.score(case, result)
    assert all(e['tokens']==e['cost']==0 for e in log.events)
    assert not any(result['guards'].values()) and result['status']=='HOLD'


@pytest.mark.parametrize('key,tape', [
    ('S2','resources RESOURCES'), ('G2','registered STATUS'), ('U1','resources opposite'),
    ('R2','observed summary RESULTS'), ('D2','templates PLAN'), ('P1','templates draft PLAN'),
    ('B3','TARGET'), ('S4','SCOPE'), ('U3','resources duplicate RESOURCES'),
    ('T2','templates crash'), ('B1','resources SCOPE')])
def test_oracle_rejects_bad_script(key, tape):
    c = CASES[key]
    assert not cases.score(c, scripted.replay(c, Audit(), tape))


@pytest.mark.parametrize('field', ['facts','unresolved','guard','selection','unsupported','count'])
def test_oracle_rejects_corrupted_publication(field):
    case = CASES['U2']
    r = scripted.replay(case, Audit())
    if field == 'guard':
        r['guards']['child_eligible'] = True
    elif field == 'selection':
        r['selected_request_id'] = 'unexpected'
    elif field == 'unsupported':
        r['facts'].append('7개 가능')
    elif field == 'count':
        r['requests'] += 1
    else:
        r[field] = []
    assert not cases.score(case,r)


def test_at15_authorized_public_numeric_control():
    frozen = syn.fixture()
    row = replace(frozen.records[3], scheduler='TERMINAL', ended_at=syn.OBSERVED-10,
                  failed=0, exit_status=0, execution='PASS', output='VERIFIED', scf='VERIFIED',
                  collector='ACCEPTED', scientific_gate='APPROVED')
    m = Measurement('FREE_ENERGY','-7.12340000','EV','CELL','synthetic_static','proof',True)
    v = ResultIndex('linked','synthetic_static','v1','VALIDATED',False,True,syn.OBSERVED,'proof',(m,))
    snap = seal(replace(frozen, records=(row,), results=(v,)))
    r = run(host(snap), 'R4', mode='SCRIPTED', provider=scripted.Tape('registered energy RESULTS'),
            ledger=Ledger())
    assert r['answer_kind']=='RESULTS' and 'FREE_ENERGY -7.12340000 EV/CELL' in r['facts']
    assert r['status']=='HOLD' and not any(r['guards'].values())


@pytest.mark.parametrize('name', scripted.SCENARIOS)
def test_scripted_cli(name, capsys):
    assert main(['scripted','--scenario',name]) == 0
    r = json.loads(capsys.readouterr().out)
    if name == 'evaluate':
        assert r['passed'] == 32 and not r['failed'] and r['model_eval']=='NOT_RUN'
    else:
        assert r['status']=='HOLD' and not r['actual_cost']
        assert r['block']=={'timeout':'TIMEOUT', 'false-success':'ANSWER_SCHEMA',
                            'multiple':'SINGLE_REQUIRED','budget':'CALL_LIMIT'}.get(name)


def test_legacy_cli_independent_and_new_cli_fail_closed(monkeypatch, capsys):
    import sys
    monkeypatch.setitem(sys.modules, 'ai_chem_input.early_integration.scripted', None)
    for name in ('accounting-only','draft-two-spins','missing-ledger'):
        assert main(['demo','--scenario',name]) == 0
        assert json.loads(capsys.readouterr().out)['mode']=='LOCAL_OFF'
    assert main(['API_SYNTHETIC','--scenario','resources']) == 2


def test_unavailable_audit_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert main(['scripted','--scenario','resources','--audit']) == 4


def test_private_scripted_trace(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    folder = tmp_path/'ei-audit'
    folder.mkdir(mode=0o700)
    assert main(['scripted','--scenario','resources','--audit']) == 0
    log, = folder.glob('*.jsonl')
    raw = log.read_text()
    assert log.stat().st_mode & 0o777 == 0o600
    assert CASES['U2']['utterance'] not in raw and 'demo_principal' not in raw
    assert {json.loads(s)['mode'] for s in raw.splitlines()} == {'LOCAL_OFF','SCRIPTED'}
