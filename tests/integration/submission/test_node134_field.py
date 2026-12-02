"""Regression for the script-accounting barrier before the node134 direct leg."""
import importlib.util
from pathlib import Path

import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.submission.models import DispatchOutcome


path = Path(__file__).resolve().parents[3] / 'tools/boundary/field_rehearsal.py'
spec = importlib.util.spec_from_file_location('field_operator', path)
operator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(operator)

TOKEN = 'a' * 32
SUMMARY = (b'jobnumber 101\njobname ac_' + TOKEN.encode() +
           b'\nhostname node134\nqname all.q\nowner alice\nslots 32\ngranted_pe mpi_32\n'
           b'failed 0\nexit_status 73\narid undefined\n')
PROFILE = dict(qstat_path='/example/qstat', qacct_path='/example/qacct', qsub_path='/example/qsub',
               sge_client_env={}, query_timeout_seconds=1, expected_owner={'name':'alice'})


@pytest.mark.parametrize('cached,stdout,code', [
    (False, SUMMARY, None),
    (False, SUMMARY.replace(b'exit_status 73', b'exit_status 0'), 'FIELD_ACCOUNTING'),
    (True, b'', 'FIELD_ACCOUNTING_PENDING'),
    (True, SUMMARY.replace(b'node134', b'node119'), 'FIELD_ACCOUNTING_CHANGED'),
])
def test_script_terminal_summary(tmp_path, monkeypatch, cached, stdout, code):
    cache = tmp_path / 'script.qacct'
    if cached:
        cache.write_bytes(SUMMARY)
    queries = []

    def query(self, command):
        queries.append(command.argv)
        return DispatchOutcome('PROCESS_STARTED', 0 if stdout else 1, stdout=stdout)

    monkeypatch.setattr(operator.BoundedRunner, 'query', query)
    if code is None:
        result = operator.terminal_accounting(tmp_path, PROFILE, TOKEN, 'script', '101', fresh=True)
        assert result['exit_status'] == '73'
    else:
        with pytest.raises(InputError) as exc:
            operator.terminal_accounting(tmp_path, PROFILE, TOKEN, 'script', '101', fresh=True)
        assert exc.value.code == code
    assert queries == [('/example/qacct', '-j', '101')]
    if cached or code is None:
        assert cache.read_bytes() == SUMMARY
    else:
        assert not cache.exists()


def test_missing_script_job_blocks_direct_before_fence(tmp_path, monkeypatch):
    lock = tmp_path / 'lock'
    lock.mkdir(mode=0o700)
    profile = {'roots': {'lock': str(lock)}}
    tokens = {'script': TOKEN, 'direct': 'b' * 32}
    monkeypatch.setattr(operator, 'reference', lambda root, p: {})
    with pytest.raises(FileNotFoundError) as exc:
        operator.submit(tmp_path, profile, {}, tokens, 'direct', tokens['direct'])
    assert exc.value.filename == str(tmp_path/'script.id') or exc.value.filename == 'script.id'
    assert not operator.field.fence_path(profile, 'direct').exists()

def test_unseen_field_job_blocks_controller_until_matching_terminal_receipt(tmp_path):
    p = {'roots': {'lock':str(tmp_path)}}
    fence = operator.field.fence_path(p, 'script')
    fence.write_bytes(b'field intent')
    for prior in (None, b'stale'):
        if prior is not None:
            fence.with_suffix('.terminal').write_bytes(prior)
        with pytest.raises(InputError) as exc:
            operator.field.guard_live_admission(p)
        assert exc.value.code == 'FIELD_REHEARSAL_IN_PROGRESS'
    fence.with_suffix('.terminal').write_bytes(operator.sha256(fence.read_bytes()).encode('ascii'))
    operator.field.guard_live_admission(p)
