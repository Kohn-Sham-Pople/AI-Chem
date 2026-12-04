"""File-only comparison of synthetic OGE environment captures."""
import json
import runpy
import subprocess

import pytest

from ai_chem_input.provenance import sha256


main = runpy.run_path('tools/check_tmpdir_path.py')['main']
BASE = b'/SYNTHETIC/intel/bin:/usr/bin:/bin'
TMP = b'/tmp/102.1.all.q'


def env0(job, path, tmpdir):
    fields = [b'JOB_ID=' + job, b'QUEUE=all.q', b'SGE_TASK_ID=undefined', b'PATH=' + path,
              b'SYNTHETIC_PRIVATE=a=b\nsecond line']
    if tmpdir is not None:
        fields.append(b'TMPDIR=' + tmpdir)
    return b'\0'.join(fields) + b'\0'


def replay(root, baseline, candidate, capsys, digest=None, candidate_job='102'):
    files = [root/'baseline.env0', root/'candidate.env0']
    for file, raw in zip(files, (baseline, candidate)):
        file.write_bytes(raw)
    code = main(['--baseline-env0', str(files[0]), '--candidate-env0', str(files[1]),
                 '--baseline-job', '101', '--candidate-job', candidate_job,
                 '--baseline-path-sha256', digest or sha256(BASE)])
    result = json.loads(capsys.readouterr().out)
    assert result['scientific_gate'] == 'PENDING' and result['dispatch_allowed'] is False
    assert all(value not in str(result) for value in ('SYNTHETIC', str(root), '/tmp/102'))
    assert [p.read_bytes() for p in files] == [baseline, candidate]
    return code, result


def test_s13_15_compare_prefixed_path_without_execution(tmp_path, capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('file-only comparison must not start a process')
    monkeypatch.setattr(subprocess, 'Popen', forbidden)
    baseline = env0(b'101', BASE, b'/tmp/101.1.all.q')
    candidate = env0(b'102', TMP + b':' + BASE, TMP)
    code, report = replay(tmp_path, baseline, candidate, capsys)
    assert code == 0 and report['path_comparison'] == 'EXACT_SINGLE_JOB_TMPDIR_PREFIX'
    assert report['candidate_capture_sha256'] == sha256(candidate)
    assert report['baseline_capture_sha256'] == sha256(baseline)


@pytest.mark.parametrize('prefix,tail,tmpdir', [
    (b'/opt/other', BASE, TMP), (b'/tmp/other', BASE, b'/tmp/other'),
    (TMP, BASE, None), (TMP, BASE, b'/tmp/101.1.all.q'),
    (TMP, b'/usr/bin:/SYNTHETIC/intel/bin:/bin', TMP), (TMP, BASE+b':', TMP),
    (TMP, TMP+b':'+BASE, TMP), (b'./tmp/102.1.all.q', BASE, TMP),
    (TMP+b'/', BASE, TMP), (TMP, BASE+b'\n', TMP),
])
def test_s13_15_reject_nonliteral_or_unverified_prefix(tmp_path, capsys, prefix, tail, tmpdir):
    code, report = replay(tmp_path, env0(b'101', BASE, None), env0(b'102', prefix+b':'+tail, tmpdir), capsys)
    assert code == 4 and report['path_comparison'] == 'UNVERIFIED'


@pytest.mark.parametrize('baseline', [b'/tmp:/bin', TMP+b':/bin', b'.:/bin', b'/:/bin', b'/bin::/usr/bin'])
def test_s13_15_scratch_and_unsafe_baselines(tmp_path, capsys, baseline):
    code, _ = replay(tmp_path, env0(b'101', baseline, None), env0(b'102', TMP+b':'+baseline, TMP),
                     capsys, sha256(baseline))
    assert code == 4


@pytest.mark.parametrize('old,new', [
    (b'JOB_ID=102', b'JOB_ID=103'), (b'QUEUE=all.q', b'QUEUE=other.q'),
    (b'SGE_TASK_ID=undefined', b'SGE_TASK_ID=1'),
    (b'TMPDIR=', b'TMPDIR=/other\0TMPDIR='), (b'PATH=', b'PATH=/bin\0PATH='),
    (b'second line\0', b'second line'),
])
def test_s13_15_ambiguous_capture_rejected(tmp_path, capsys, old, new):
    candidate = env0(b'102', TMP+b':'+BASE, TMP).replace(old, new)
    code, _ = replay(tmp_path, env0(b'101', BASE, None), candidate, capsys)
    assert code == 4


def test_s13_15_baseline_digest_from_independent_record(tmp_path, capsys):
    code, report = replay(tmp_path, env0(b'101', BASE, None), env0(b'102', TMP+b':'+BASE, TMP),
                          capsys, sha256(b'/SYNTHETIC/different'))
    assert code == 4 and report['issue_code'] == 'BASELINE_PATH_PIN_MISMATCH'
