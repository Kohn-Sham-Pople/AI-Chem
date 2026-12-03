"""Operator flow with synthetic scheduler responses. No child process is started."""
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission.models import DispatchOutcome
from submission_support import make_case


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path('tools/boundary').resolve()))
    import held_range_probe as probe

    _, _, config, _ = make_case(tmp_path, live=False)
    p = config['profile']
    proof_path = Path(p['dialect_evidence']['path'])
    dialect = loads(proof_path.read_bytes())
    capture = loads(Path(dialect['source_records']['admission_capture']['path']).read_bytes())
    archive = capture['pending_range']
    capture['pending_range'] = None
    original = tmp_path/'admission-original'
    original.mkdir()
    index = original/'admission_capture.json'
    index.write_bytes(canonical(capture))
    original.joinpath('review.json').write_bytes(canonical(dict(issues=['DIALECT_PENDING_RANGE_UNOBSERVED'], admission_capture={
        'path':str(index), 'sha256':sha256(index.read_bytes())})))
    root = tmp_path/'held-range-probe-v1'
    monkeypatch.setenv('RANGE_BASE', str(original))
    monkeypatch.setattr(probe.field_cli, 'offline_profile', lambda: p)
    monkeypatch.setattr(probe, 'deletion_client', lambda p: '/synthetic/qdel')
    calls = []
    empty = b'<job_info><queue_info/><job_info/></job_info>'
    state = SimpleNamespace(listing=empty, held=empty, detail=b'', deleted=False, missing_id='101', qsub_stdout=b'101\n')

    def run(self, spec, deadline=None):
        calls.append(spec.argv)
        if spec.kind == 'qsub':
            assert probe.field.fence_path(p,probe.LEG).exists()
            return DispatchOutcome('PROCESS_STARTED',0,stdout=state.qsub_stdout)
        assert spec.kind == 'qstat'
        if '-xml' in spec.argv:
            data = state.held if 'hu' in spec.argv else state.listing
        elif state.deleted:
            return DispatchOutcome('PROCESS_STARTED',1,stderr=(
                'Following jobs do not exist: \n'+state.missing_id+'\n').encode())
        else:
            data = state.detail
        return DispatchOutcome('PROCESS_STARTED',0,stdout=data)

    monkeypatch.setattr(probe.BoundedRunner, '_run', run)

    def cli(*args):
        monkeypatch.setattr(sys, 'argv', ['held_range_probe.py', *args])
        probe.main()

    cli('prepare')
    token = loads((root/'plan.json').read_bytes())['token']
    owner = p['expected_owner']['name']
    raw_xml = Path(archive['xml']['path']).read_bytes().replace(b'1001',b'101').replace(
        b'a'*32,token.encode()).replace(b'>qw<',b'>hqw<')
    raw_detail = (f'job_number: 101\njob_name: ac_{token}\nowner: {owner}\nsge_o_workdir: {root}\n'
                  f'env_list: AI_CHEM_RUN_TOKEN={token},AI_CHEM_MANIFEST_SHA256='
                  f'{sha256(canonical(probe.manifest(token)))}\nsubmission_time: 1700000000\n'
                  'parallel environment: mpi_32 range: 1-32\nar_id: 0\n').encode()
    return SimpleNamespace(cli=cli, p=p, probe=probe, proof_path=proof_path, dialect=dialect,
                           state=state, empty=empty, owner=owner, calls=calls, token=token, root=root,
                           original=original, index=index, archive=archive, raw_xml=raw_xml, raw_detail=raw_detail)


def test_one_held_range_and_verified_removal(case, monkeypatch):
    c = case
    c.cli('check')
    c.cli('submit','--confirm-token',c.token)
    qsub, = (args for args in c.calls if args[0] == c.p['qsub_path'])
    assert qsub[1:8] == ('-clear','-terse','-h','-b','y','-shell','n')
    assert qsub[qsub.index('-pe')+1:qsub.index('-pe')+3] == ('mpi_32','1-32')
    assert qsub[-1] == '/dev/null/ai-chem-held-range'
    fence = c.probe.field.fence_path(c.p,c.probe.LEG)
    assert loads(fence.read_bytes())['admission']['S_requested'] == 32
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        c.probe.field.guard_live_admission(c.p)
    c.state.listing = c.state.held = c.raw_xml
    c.state.detail = c.raw_detail
    before = c.index.read_bytes()
    c.cli('capture')
    review, = c.root.glob('range-review-*/review.json')
    result = loads(review.read_bytes())
    assert result['witness'] == dict(job_id='101', requested_range='1-32', charged_slots=32, state='hqw', xml_slots='1')
    assert result['approval_status'] == 'PENDING'
    assert c.index.read_bytes() == before

    deletes = []
    def qdel(argv, **kwargs):
        deletes.append(argv)
        return SimpleNamespace(returncode=0, stdout=f'{c.owner} has deleted job 101\n'.encode(), stderr=b'')
    monkeypatch.setattr(c.probe.subprocess,'run',qdel)
    with pytest.raises(InputError,match='FIELD_OPERATOR_CONFIRMATION'):
        c.cli('delete','--confirm-id','102')
    c.state.detail = c.raw_detail.replace(c.token.encode(),b'b'*32)
    with pytest.raises(InputError,match='FIELD_PROBE_IDENTITY'):
        c.cli('delete','--confirm-id','101')
    c.state.detail = c.raw_detail
    c.cli('delete','--confirm-id','101')
    with pytest.raises(InputError,match='FIELD_DELETE_ALREADY_ATTEMPTED'):
        c.cli('delete','--confirm-id','101')
    assert deletes == [['/synthetic/qdel','101']]
    with pytest.raises(InputError,match='FIELD_REMOVAL_UNCONFIRMED'):
        c.cli('finish')
    c.state.listing, c.state.deleted, c.state.missing_id = c.empty, True, '102'
    with pytest.raises(InputError,match='FIELD_REMOVAL_UNCONFIRMED'):
        c.cli('finish')
    assert not fence.with_suffix('.terminal').exists()
    c.state.missing_id = '101'
    c.cli('finish')
    c.probe.field.guard_live_admission(c.p)
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        c.cli('submit','--confirm-token',c.token)
    assert sum(argv[0] == c.p['qsub_path'] for argv in c.calls) == 1


@pytest.mark.parametrize('failure', ['unreviewed','capacity','confirmation','outstanding'])
def test_admission_rejection_preserves_unused_fence(case, failure, monkeypatch):
    c = case
    token = c.token
    if failure == 'unreviewed':
        del c.dialect['source_records']['admission_capture']
        c.proof_path.write_bytes(canonical(c.dialect))
        c.p['dialect_evidence']['sha256'] = sha256(c.proof_path.read_bytes())
        code = 'DIALECT_ADMISSION_CAPTURE_REQUIRED'
    elif failure == 'capacity':
        c.state.listing = c.raw_xml
        c.state.detail = c.raw_detail.replace(b'1-32',b'1-289')
        code = 'QUOTA_EXCEEDED'
    elif failure == 'outstanding':
        def reservations(self):
            return [dict(intent_id='reserved',state='SUBMISSION_UNCERTAIN',token='b'*32,slots=32)]
        monkeypatch.setattr(c.probe.field_cli.SubmissionStore, 'all_intents', reservations)
        code = 'PILOT_LIMIT'
    else:
        token = 'not-confirmed'
        code = 'FIELD_OPERATOR_CONFIRMATION'
    with pytest.raises(InputError,match=code):
        c.cli('submit','--confirm-token',token)
    assert not any(argv[0] == c.p['qsub_path'] for argv in c.calls)
    assert not c.probe.field.fence_path(c.p,c.probe.LEG).exists()


@pytest.mark.parametrize('fault,code', [('hold','FIELD_USER_HOLD_UNVERIFIED'),
    ('fixed','DIALECT_PENDING_RANGE_UNOBSERVED'),('ar','FIELD_PROBE_AR_UNVERIFIED')])
def test_inconclusive_pair_cannot_create_review(case, fault, code):
    c = case
    c.cli('submit','--confirm-token',c.token)
    c.state.listing = c.raw_xml
    c.state.held = c.empty if fault == 'hold' else c.raw_xml
    c.state.detail = c.raw_detail
    if fault == 'fixed':
        c.state.detail = c.raw_detail.replace(b'1-32',b'32')
    if fault == 'ar':
        c.state.detail = c.raw_detail.replace(b'ar_id: 0',b'ar_id: 99')
    with pytest.raises(InputError,match=code):
        c.cli('capture')
    assert not list(c.root.glob('range-review-*'))
    assert not c.probe.field.fence_path(c.p,c.probe.LEG).with_suffix('.terminal').exists()


def test_attach_archived_pair_without_dispatch_or_approval(case):
    c = case
    before = c.index.read_bytes()
    c.cli('attach','--pair',c.archive['xml']['path'],c.archive['detail']['path'])
    review, = c.original.parent.glob('range-review-*/review.json')
    summary = loads(review.read_bytes())
    assert summary['approval_status'] == 'PENDING'
    assert summary['original_capture_sha256'] == sha256(before)
    replacement = Path(summary['source_records_admission_capture']['path'])
    assert loads(replacement.read_bytes()) == dict(loads(before),pending_range=c.archive)
    assert c.index.read_bytes() == before
    assert c.calls == []


def test_ambiguous_qsub_receipt_holds_fence_without_retry(case):
    c = case
    c.state.qsub_stdout = b'unconfirmed submission'
    with pytest.raises(InputError,match='SUBMISSION_UNCERTAIN'):
        c.cli('submit','--confirm-token',c.token)
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        c.cli('submit','--confirm-token',c.token)
    assert not (c.root/'held-range.id').exists()
    assert sum(argv[0] == c.p['qsub_path'] for argv in c.calls) == 1
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        c.probe.field.guard_live_admission(c.p)


def test_wrong_delete_acknowledgement_cannot_close_fence(case, monkeypatch):
    c = case
    c.cli('submit','--confirm-token',c.token)
    c.state.listing = c.state.held = c.raw_xml
    c.state.detail = c.raw_detail
    monkeypatch.setattr(c.probe.subprocess, 'run', lambda *args, **kwargs:
                        SimpleNamespace(returncode=0, stdout=f'{c.owner} has deleted job 102'.encode(), stderr=b''))
    with pytest.raises(InputError,match='FIELD_DELETE_UNCERTAIN'):
        c.cli('delete','--confirm-id','101')
    assert not (c.root/'delete.accepted').exists()
    assert (c.root/'delete.intent').exists()
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        c.probe.field.guard_live_admission(c.p)
