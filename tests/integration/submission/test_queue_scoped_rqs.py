"""Check native rule order and independent full-queue captures through the live gate."""
import os
from pathlib import Path
import pwd
import subprocess
import sys

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission.evidence import check_non_ar_rule
from ai_chem_input.submission.preflight import profile_authorization_hash
from ai_chem_input.submission.service import submit
from ai_chem_input.submission.store import SubmissionStore
from submission_support import FakeScheduler, make_case


FIXTURES = Path('tests/fixtures/sge_synthetic')
RULES = (FIXTURES / 'non_ar_queue_rules.txt').read_bytes()
QUEUES = (FIXTURES / 'qconf_sql.txt').read_bytes()


def test_s13_16_single_queue_cap_depends_on_first_applicable_rule():
    check_non_ar_rule(RULES, 'another_user', QUEUES)
    with pytest.raises(InputError, match='RQS_CAP_MISMATCH'):
        check_non_ar_rule(RULES, 'limited_user', QUEUES)


@pytest.mark.parametrize('listing', [
    None, b'', b'all.q\nother.q\n', b'other.q\n', b'all.q\nall.q\n',
    b'all.q\n\n', b'*\n', b'all.q@host\n', b'all.q other.q\n', b'all.q\nwarning: truncated\n',
    b'\xff\n',
])
def test_s13_16_queue_filter_cannot_establish_coverage_with_bad_inventory(listing):
    with pytest.raises(InputError):
        check_non_ar_rule(RULES, 'another_user', listing)


@pytest.mark.parametrize('selector', [b'{all.q}', b'*', b'all.*', b'all.q hosts h', b'all.q pes mpi_32'])
def test_s13_16_single_queue_inventory_does_not_relax_other_filters(selector):
    with pytest.raises(InputError):
        check_non_ar_rule(RULES.replace(b'queues all.q', b'queues '+selector), 'another_user', QUEUES)


def test_s13_16_independent_per_queue_budgets_do_not_prove_a_shared_320_cap():
    rules = RULES.replace(b'\n}', b'\n limit users {*} queues other.q to slots=320\n}')
    with pytest.raises(InputError, match='RQS_QUEUE_SCOPE_MISMATCH'):
        check_non_ar_rule(rules, 'another_user', b'all.q\nother.q\n')


def test_s13_16_inventory_must_include_the_registered_submission_queue():
    with pytest.raises(InputError, match='RQS_QUEUE_SCOPE_MISMATCH'):
        check_non_ar_rule(RULES.replace(b'all.q', b'other.q'), 'another_user', b'other.q\n',
                          submission_queue='all.q')


def write_pin(path, data):
    path.write_bytes(data)
    return dict(path=str(path), sha256=sha256(data))


@pytest.mark.parametrize('mode,blocked', [
    ('valid', None), ('missing_pin','RQS_RULE_UNVERIFIED'),
    ('second_queue','RQS_QUEUE_SCOPE_MISMATCH'), ('first_match_160','RQS_CAP_MISMATCH'),
    ('modified_after_pin','SOURCE_RECORD_CHANGED'), ('unavailable','SOURCE_RECORD_UNAVAILABLE'),
    ('changed_before_fence','SOURCE_RECORD_CHANGED'),
])
def test_s13_16_queue_scoped_rqs_source_records_gate_dispatch(tmp_path,mode,blocked):
    request, path, config, _ = make_case(tmp_path)
    profile = config['profile']
    owner = profile['expected_owner']['name']
    other = 'not_'+ owner
    rule_owner = owner if mode == 'first_match_160' else other
    rules = RULES.replace(b'limited_user', rule_owner.encode())
    proof_path = Path(profile['scheduler_rqs_evidence']['path'])
    doc = loads(proof_path.read_bytes())
    records = doc['source_records']
    records['rule_listing'] = write_pin(tmp_path/'rules.capture', rules)
    queue_path = tmp_path/'queues.capture'
    if mode != 'missing_pin':
        records['queue_listing'] = write_pin(queue_path, QUEUES + (b'other.q\n' if mode == 'second_queue' else b''))
    profile['scheduler_rqs_evidence'] = write_pin(proof_path,canonical(doc))
    # Bind the fake authorization to this synthetic profile, including both pins.
    auth_path = Path(profile['live_authorization']['path'])
    auth = loads(auth_path.read_bytes())
    auth['profile_sha256'] = profile_authorization_hash(profile)
    profile['live_authorization'] = write_pin(auth_path, canonical(auth))
    path.write_bytes(canonical(config))
    if mode == 'modified_after_pin':
        queue_path.write_bytes(QUEUES + b'other.q\n')
    if mode == 'unavailable':
        queue_path.unlink()

    def change_capture(stage):
        if stage == 'intent_files' and mode == 'changed_before_fence':
            queue_path.write_bytes(QUEUES + b'other.q\n')

    fake = FakeScheduler(profile, tmp_path/'fake')
    reply = submit(request, str(path), runner=fake, fault=change_capture)
    if blocked is None:
        assert reply['state'] == 'SUBMITTED'
        assert submit(request,str(path),runner=fake)['state'] == 'EXISTING'
        assert fake.calls.count('qsub') == 1
    else:
        assert reply['state'] == 'ADMISSION_BLOCKED' and reply['issue_codes'] == [blocked]
        assert not fake.jobs() and 'qsub' not in fake.calls
        rows = SubmissionStore(profile).all_intents()
        if mode == 'changed_before_fence':
            assert len(rows) == 1 and rows[0]['dispatch_fence'] == 0
        else:
            assert not rows and not fake.calls


@pytest.mark.parametrize('limited', [False, True])
def test_s13_16_offline_queue_checker_uses_actual_account(tmp_path,limited):
    owner = pwd.getpwuid(os.geteuid()).pw_name
    rules = RULES.replace(b'limited_user', (owner if limited else 'not_'+owner).encode())
    rule_path = tmp_path/'rules'; rule_path.write_bytes(rules)
    queue_path = tmp_path/'queues'; queue_path.write_bytes(QUEUES)
    result = subprocess.run([sys.executable, '-B', 'tools/check_rqs_coverage.py',
                             '--rule-listing',str(rule_path),'--queue-listing',str(queue_path)],
                            env=dict(os.environ,PYTHONPATH='src'),capture_output=True)
    report = loads(result.stdout)
    if limited:
        assert result.returncode == 4 and report['rqs_coverage'] == 'FAIL'
        assert 'non_ar_running_slot_cap' not in report
    else:
        assert result.returncode == 0 and report == dict(rqs_coverage='PASS', non_ar_running_slot_cap=320,
                                                         rule_listing_sha256=sha256(rules), queue_listing_sha256=sha256(QUEUES))
