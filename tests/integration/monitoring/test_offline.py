"""Exercise the actual CLI handler with synthetic files only."""
import os
import sys
from pathlib import Path

import pytest

from ai_chem_input.config import loads
from ai_chem_input.monitoring import replay
from ai_chem_input.monitoring.__main__ import main
from ai_chem_input.provenance import canonical
from ai_chem_input.submission import reconcile, service, worker

ROOT = Path('tests/fixtures/monitoring')


@pytest.mark.parametrize('job,execution,output,scf,collector,gate', [
    ('39682', 'ACCOUNTING_DISAGREEMENT', 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', 'UNKNOWN'),
    ('40052', 'REJECTED', 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', 'UNKNOWN'),
    ('40058', 'REJECTED', 'VERIFIED', 'UNKNOWN', 'HELD', 'PENDING'),
    ('40093', 'PASS', 'VERIFIED', 'VERIFIED', 'HELD', 'PENDING'),
])
def test_historical_summaries(job, execution, output, scf, collector, gate, capsys):
    path = ROOT / (job + '.json')
    assert main(['replay', '--case', str(path)]) == 0
    report = loads(capsys.readouterr().out)
    assert report['source'] == 'synthetic_summary'
    assert report['ids'] == dict(job_id=job, request_id=None, intent_id=None, run_instance_id=None)
    assert not any(report[key] for key in ('dispatch_allowed', 'reference_eligible',
                                          'child_eligible', 'release_eligible'))
    assert report['reservation'] == 'NOT_APPLICABLE'
    axes = report['axes']
    assert {k: v['state'] for k, v in axes.items()} == dict(
        submission='UNKNOWN', scheduler='TERMINAL', execution=execution, output=output,
        scf=scf, collector=collector, scientific_gate=gate)
    assert all(a['reasons'] for a in axes.values())
    if job == '39682':
        assert axes['execution']['waitpid_status'] == 18688
        assert axes['execution']['exit_status'] == 73 and axes['scheduler']['exit_status'] == 0
    elif job == '40052':
        assert {'TIMEOUT', 'FORCED_CLEANUP'} <= set(axes['execution']['reasons'])
    elif job == '40093':
        assert axes['execution']['supervisor_exit'] == 'NOT_INDEPENDENTLY_OBSERVED'
        assert axes['execution']['natural_waits'] == 67
        assert axes['execution']['mapping_coverage'] == 'SNAPSHOTS_ONLY'
        assert axes['execution']['runtime_integrity'] == 'OBSERVED_AT_SAMPLES'


@pytest.mark.parametrize('key,value', [('summary_sha256', '0'*64), ('submission', {}), ('as_of', 1)])
def test_no_unbound_summary(key, value):
    case = loads((ROOT / '40093.json').read_bytes())
    case[key] = value
    assert replay(case)['axes']['execution']['state'] == 'UNKNOWN'


@pytest.mark.parametrize('data', [b'{}', b'{', b'{"a":1,"a":2}', b'{"a":NaN}'])
def test_invalid_envelope_returns_two_without_echo(tmp_path, capsys, data):
    path = tmp_path / 'private.json'
    path.write_bytes(data)
    assert main(['replay', '--case', str(path)]) == 2
    assert list(loads(capsys.readouterr().out)) == ['error']


def test_read_only_cli_and_module(tmp_path, monkeypatch, capsys):
    for name in ('approval', 'fence', 'original', 'operational.sqlite3'):
        (tmp_path / name).write_bytes(b'sentinel')
    samples = list(sorted(ROOT.glob('*.json')))
    corrupt = tmp_path / 'incomplete.json'
    case = loads((ROOT / 'delayed.json').read_bytes())
    case['observations'][-1]['queries'][0]['truncated'] = True
    corrupt.write_bytes(canonical(case))
    samples.append(corrupt)

    def snapshot():
        return {p: (p.read_bytes(), p.stat().st_mtime_ns, p.stat().st_mode)
                for folder in (ROOT, tmp_path) for p in folder.iterdir()}

    before = snapshot()
    calls = []

    def forbidden(*args, **kwargs):
        calls.append('live function')
        raise AssertionError('forbidden function')

    for module, name in [(worker, 'once'), (service, 'submit'), (service, 'reconcile'),
                         (reconcile, 'reconcile_submission'), (service, 'reconcile_submission')]:
        monkeypatch.setattr(module, name, forbidden)
    active = False

    def audit(event, args):
        if not active:
            return
        if event == 'open':
            path, mode, flags = args
            if (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
                    or str(path).endswith(('.db', '.sqlite', '.sqlite3'))):
                forbidden()
        if event.startswith(('subprocess.', 'socket.', 'sqlite3.', 'os.exec', 'os.spawn',
                             'os.posix_spawn', 'os.fork', 'os.system', 'os.remove', 'os.rename',
                             'os.mkdir', 'os.rmdir', 'os.chmod', 'os.chown', 'os.link',
                             'os.symlink', 'os.truncate', 'os.utime')):
            forbidden()

    sys.addaudithook(audit)
    try:
        for path in samples:
            case = loads(path.read_bytes())
            saved = canonical(case)
            active = True
            result = replay(case)
            for _ in range(2):
                assert main(['replay', '--case', str(path)]) == 0
            active = False
            emitted = capsys.readouterr().out
            assert emitted == (canonical(result).decode() + '\n') * 2
            assert 'a'*32 not in emitted and '/SYNTHETIC' not in emitted
            assert canonical(case) == saved
    finally:
        active = False
    assert not calls and snapshot() == before


@pytest.mark.parametrize('path', sorted(ROOT.glob('*.json')), ids=lambda path: path.stem)
def test_full_public_output_contract(path, capsys):
    expected = loads((ROOT.parent / 'monitoring_outputs.json').read_bytes())[path.stem]
    assert main(['replay', '--case', str(path)]) == 0
    assert capsys.readouterr().out.encode() == canonical(expected) + b'\n'
