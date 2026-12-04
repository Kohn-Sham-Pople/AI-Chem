"""Operator flow with synthetic scheduler responses. No child process is started."""
from datetime import datetime, timedelta, timezone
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
        if spec.argv[-1] == '*':
            if '-xml' in spec.argv:
                return DispatchOutcome('PROCESS_STARTED', 0, stdout=state.master_xml)
            return state.master_text
        if '-xml' in spec.argv and '-j' in spec.argv:
            return DispatchOutcome('PROCESS_STARTED', 0, stdout=state.probe_xml)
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



def test_qmaster_installed_element_wrapper_and_legacy_wrapper(monkeypatch):
    import xml.etree.ElementTree as ET
    monkeypatch.syspath_prepend(str(Path('tools/boundary').resolve()))
    from range_acquisition import job_rows, check_qmaster_inventory

    owner = {'name':'jsgy1013', 'uid':1078}
    old = qmaster_row('other', 10000123, '14', 'external-job')
    observed = old.replace(b'<qmaster_response>', b'<element>').replace(
        b'</qmaster_response>', b'</element>')
    rows = list(job_rows(ET.fromstring(observed)))
    assert len(rows) == 1 and rows[0].tag == 'element'
    assert check_qmaster_inventory(observed, owner, {'14':'other'}) == {}
    assert check_qmaster_inventory(old, owner, {'14':'other'}) == {}

def qmaster_row(owner, uid, job, name, ar='0'):
    return (f'<detailed_job_info><djob_info><qmaster_response><JB_job_number>{job}</JB_job_number>'
            f'<JB_owner>{owner}</JB_owner><JB_uid>{uid}</JB_uid><JB_job_name>{name}</JB_job_name>'
            f'<JB_ar>{ar}</JB_ar><JB_submission_time>1700000000</JB_submission_time>'
            '</qmaster_response></djob_info><messages/></detailed_job_info>').encode()


@pytest.fixture
def acquisition(case, capsys):
    c = case
    rqs = c.p['scheduler_rqs_evidence']
    c.p.update(dialect_evidence=None, scheduler_rqs_evidence=None)
    capsys.readouterr()
    c.cli('bootstrap-request', '--rqs', rqs['path'], rqs['sha256'])
    request = loads(capsys.readouterr().out)
    assert request['review'] is None
    now = datetime.now(timezone.utc)
    request['review'] = dict(decision='authorize_one_held_range_probe', reviewer='synthetic-only',
                             basis='Synthetic window and reviewed inventory fixtures',
                             start_utc=(now - timedelta(minutes=1)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                             end_utc=(now + timedelta(minutes=5)).strftime('%Y-%m-%dT%H:%M:%SZ'))
    auth = c.root/'synthetic-authorization.json'
    auth.write_bytes(canonical(request))
    c.auth = auth
    c.auth_args = ['--authorization', str(auth), sha256(auth.read_bytes())]
    c.state.master_text = DispatchOutcome('PROCESS_STARTED', 1, stderr=b'Following jobs do not exist: \n*\n')
    c.state.probe_xml = qmaster_row(c.owner, c.p['expected_owner']['uid'], '101', 'ac_'+c.token)
    c.submit = lambda: c.cli('bootstrap-submit', '--confirm-token', c.token, *c.auth_args)
    return c


@pytest.mark.parametrize('other_jobs', [False, True])
def test_independently_authorized_acquisition(acquisition, monkeypatch, other_jobs):
    c = acquisition
    if other_jobs:
        c.state.master_text = DispatchOutcome('PROCESS_STARTED', 0, stdout=b'job_number: 14\nowner: another\n')
        c.state.master_xml = qmaster_row('another', 10000123, '14', 'unrelated-private-name')
    c.cli('bootstrap-check', *c.auth_args)
    assert c.probe.field.fence_path(c.p,c.probe.LEG).exists() is False
    c.submit()
    fence = loads(c.probe.field.fence_path(c.p,c.probe.LEG).read_bytes())
    assert fence['operation'] == c.probe.acquisition.MODE
    assert 'dialect_sha256' not in fence and c.p['dialect_evidence'] is None
    assert fence['admission']['S_seen'] == fence['admission']['S_unseen'] == 0
    assert fence['admission']['S_requested'] == 32
    records = Path(fence['inventory']['path']).read_bytes()
    assert sha256(records) == fence['inventory']['sha256'] and b'unrelated-private-name' not in records
    assert sum(call[-1] == '*' for call in c.calls) == (4 if other_jobs else 2)
    c.state.listing = c.state.held = c.raw_xml
    c.state.detail = c.raw_detail.replace(b'ar_id: 0\n', b'')
    c.cli('capture')
    review, = c.root.glob('range-review-*/review.json')
    assert loads(review.read_bytes())['approval_status'] == 'PENDING'
    supplemental = loads(review.read_bytes())['acquisition_records']
    assert supplemental['qmaster-detail.stdout']['sha256'] == sha256(c.state.probe_xml)
    assert supplemental['fence']['sha256'] == sha256(c.probe.field.fence_path(c.p,c.probe.LEG).read_bytes())
    monkeypatch.setattr(c.probe.subprocess,'run',lambda *args,**kw: SimpleNamespace(
        returncode=0,stdout=f'{c.owner} has deleted job 101'.encode(),stderr=b''))
    c.cli('delete', '--confirm-id', '101')
    c.state.deleted = True
    c.state.listing = c.empty
    c.cli('finish')
    with pytest.raises(InputError, match='FIELD_ALREADY_ARMED'):
        c.submit()
    # Completing and removing this probe still cannot authorize the original field path.
    c.p['scheduler_rqs_evidence'] = loads(c.auth.read_bytes())['scope']['rqs']
    with pytest.raises(InputError, match='DIALECT_UNVERIFIED'):
        c.probe.field_cli.dispatch_locked(
            c.root, c.p, 'script', c.token, c.probe.probe_command(c.p,c.root,c.token), {})
    # Replay the new index through the *ordinary* verifier with the existing
    # explicitly synthetic reviewer fixture. The operator's config remains pending.
    c.dialect['source_records']['admission_capture'] = loads(review.read_bytes())['source_records_admission_capture']
    reviewed = c.root/'synthetic-reviewed-dialect.json'
    reviewed.write_bytes(canonical(c.dialect))
    selected = dict(c.p, dialect_evidence=dict(path=str(reviewed), sha256=sha256(reviewed.read_bytes())))
    assert c.probe.proof(selected, 'dialect_evidence', 'dialect')['requested_upper_slots'] is True
    assert c.p['dialect_evidence'] is None
    assert sum(call[0] == c.p['qsub_path'] for call in c.calls) == 1


@pytest.mark.parametrize('fault,code', [
    ('owner-view','PROBE_INVENTORY_DRIFT'), ('hidden-uid','PROBE_QMASTER_IDENTITY'),
    ('wildcard-error','PROBE_INVENTORY_UNKNOWN'), ('drift','PROBE_INVENTORY_DRIFT'),
    ('controller','PROBE_CONTROLLER_RESERVATION'), ('other-fence','FIELD_REHEARSAL_IN_PROGRESS'),
    ('changed-scope','PROBE_AUTHORIZATION_SCOPE'), ('unsigned','PROBE_AUTHORIZATION'),
    ('expired','PROBE_AUTHORIZATION_WINDOW'), ('bad-rqs','EVIDENCE_CHANGED'),
    ('wrong-token','FIELD_OPERATOR_CONFIRMATION'), ('stale','SNAPSHOT_STALE'),
])
def test_bootstrap_fails_before_dispatch(acquisition, monkeypatch, fault, code):
    c = acquisition
    if fault == 'owner-view':
        c.state.listing = c.raw_xml
    elif fault in ('hidden-uid','drift'):
        c.state.master_text = DispatchOutcome('PROCESS_STARTED',0,stdout=b'job_number: 14\nowner: other\n')
        c.state.master_xml = qmaster_row('other', c.p['expected_owner']['uid'] if fault=='hidden-uid' else 10000123,
                                         '14' if fault=='hidden-uid' else '16', 'unseen')
    elif fault == 'wildcard-error':
        c.state.master_text = DispatchOutcome('PROCESS_STARTED',1,stderr=b'permission denied')
    elif fault == 'controller':
        monkeypatch.setattr(c.probe.acquisition.SubmissionStore,'all_intents',lambda self:[
            dict(terminal_observed=0, state='SUBMISSION_UNCERTAIN')])
    elif fault == 'other-fence':
        c.probe.field.fence_path(c.p,'script').write_bytes(b'outstanding')
    elif fault == 'wrong-token':
        c.submit = lambda: c.cli('bootstrap-submit','--confirm-token','wrong',*c.auth_args)
    elif fault == 'stale':
        import time
        monkeypatch.setattr(c.probe.acquisition,'check_admission',
            lambda snapshot, intents, p: c.probe.field_cli.check_admission(snapshot,intents,p,now=time.time()+3600))
    else:
        doc = loads(c.auth.read_bytes())
        if fault == 'changed-scope':
            doc['scope']['argv'][-1] = '/bin/true'
        elif fault == 'unsigned':
            doc['review'] = None
        elif fault == 'bad-rqs':
            doc['scope']['rqs']['sha256'] = '0'*64
        else:
            doc['review']['end_utc'] = '2001-01-01T00:00:00Z'
        c.auth.write_bytes(canonical(doc))
        c.auth_args[-1] = sha256(c.auth.read_bytes())
    with pytest.raises(InputError, match=code):
        c.submit()
    assert not c.probe.field.fence_path(c.p,c.probe.LEG).exists()
    assert not any(call[0] == c.p['qsub_path'] for call in c.calls)


@pytest.mark.parametrize('mistake', ['ar','missing','other-job','other-uid','contradiction'])
def test_bootstrap_explicit_ar_required_for_capture(acquisition, mistake):
    c = acquisition
    c.submit()
    c.state.listing = c.state.held = c.raw_xml
    c.state.detail = c.raw_detail
    if mistake == 'ar':
        c.state.probe_xml = c.state.probe_xml.replace(b'<JB_ar>0',b'<JB_ar>21')
    elif mistake == 'missing':
        c.state.probe_xml = c.state.probe_xml.replace(b'<JB_ar>0</JB_ar>',b'')
    elif mistake == 'other-uid':
        c.state.probe_xml = c.state.probe_xml.replace(b'<JB_uid>', b'<JB_uid>9')
    elif mistake == 'other-job':
        c.state.probe_xml = c.state.probe_xml.replace(b'>101<',b'>111<')
    else:
        c.state.detail = c.raw_detail.replace(b'ar_id: 0',b'ar_id: 21')
    with pytest.raises(InputError,match='FIELD_PROBE_AR_UNVERIFIED'):
        c.cli('capture')
    assert not list(c.root.glob('range-review-*'))


def test_bootstrap_lock_covers_inventory_through_dispatch(acquisition, monkeypatch):
    c = acquisition
    run = c.probe.BoundedRunner._run
    calls_under_lock = []

    def compete(self, spec, deadline=None):
        with pytest.raises(InputError, match='BUSY'):
            with c.probe.global_lock(c.p['roots']['lock']):
                pytest.fail('a simultaneous Controller operation acquired the lock')
        calls_under_lock.append(spec.kind)
        return run(self, spec, deadline)

    monkeypatch.setattr(c.probe.BoundedRunner, '_run', compete)
    with c.probe.global_lock(c.p['roots']['lock']):
        with pytest.raises(InputError, match='BUSY'):
            c.submit()
    assert not c.calls
    c.submit()
    assert calls_under_lock == ['qstat','qstat','qstat','qsub']


@pytest.mark.parametrize('fault', ['truncated', 'wrong-owner', 'owner-arrived', 'crash'])
def test_admission_drift_or_lost_response(acquisition, monkeypatch, fault):
    c = acquisition
    run = c.probe.BoundedRunner._run
    if fault == 'wrong-owner':
        c.state.master_text = DispatchOutcome('PROCESS_STARTED',0,stdout=b'job_number: 14\nowner: first\n')
        c.state.master_xml = qmaster_row('second', 10000123, '14', 'other')
    elif fault == 'truncated':
        c.state.listing = b'<job_info><job_info/></job_info>'

    def intercept(self, spec, deadline=None):
        if fault == 'owner-arrived' and spec.argv[-1] == '*':
            c.state.listing = c.raw_xml
        result = run(self, spec, deadline)
        if fault == 'crash' and spec.kind == 'qsub':
            raise OSError('simulated loss after acceptance')
        return result

    monkeypatch.setattr(c.probe.BoundedRunner, '_run', intercept)
    if fault == 'crash':
        with pytest.raises(OSError, match='simulated loss'):
            c.submit()
        with pytest.raises(InputError, match='FIELD_ALREADY_ARMED'):
            c.submit()
        with pytest.raises(InputError, match='FIELD_REHEARSAL_IN_PROGRESS'):
            c.probe.field.guard_live_admission(c.p)
        assert not (c.root/'held-range.id').exists()
        assert sum(call[0] == c.p['qsub_path'] for call in c.calls) == 1
    else:
        code = {'truncated':'PROBE_INVENTORY_UNKNOWN', 'wrong-owner':'PROBE_INVENTORY_DRIFT',
                'owner-arrived':'PROBE_INVENTORY_DRIFT'}[fault]
        with pytest.raises(InputError, match=code):
            c.submit()
        assert not c.probe.field.fence_path(c.p,c.probe.LEG).exists()
        assert all(call[0] != c.p['qsub_path'] for call in c.calls)


def busy_account(c, monkeypatch, *, running=8, pending=(), running_min=32, grant=32, fault=None):
    """Separate the scheduler's ordinary, -r, text detail and typed qmaster responses."""
    import xml.etree.ElementTree as ET

    listings = []
    objects = ET.Element('detailed_job_info')
    rows = ET.SubElement(objects,'djob_info')
    ET.SubElement(objects,'messages')
    detail = {}
    for i in range(running + len(pending)):
        jid = str(i+200)
        name = 'VASP_' + jid
        active = i < running
        state, high = ('r',32) if active else pending[i-running]
        low = running_min if active else 1
        word = str(high) if high == low else f'{low}-{high}'
        row = ET.fromstring(qmaster_row(c.owner,c.p['expected_owner']['uid'],jid,name))[0][0]
        ET.SubElement(row,'JB_pe').text = 'mpi_32'
        ET.SubElement(row,'JB_version').text = '1'
        ET.SubElement(row,'JB_type').text = '0'
        span = ET.SubElement(ET.SubElement(row,'JB_pe_range'),'ranges')
        for key, value in [('RN_min', low),('RN_max',high),('RN_step',1)]:
            ET.SubElement(span,key).text = str(value)
        if active:
            task = ET.SubElement(ET.SubElement(row,'JB_ja_tasks'),'ulong_sublist')
            ET.SubElement(task,'JAT_status').text = '128'
            ET.SubElement(task,'JAT_task_number').text = '1'
        rows.append(row)
        listing = ET.Element('job_list', state='running' if active else 'pending')
        for key,value in [('JB_job_number',jid),('JB_name',name),('JB_owner',c.owner),('state',state),
                          ('slots',str(grant) if active else '1')]:
            ET.SubElement(listing,key).text = value
        if active:
            ET.SubElement(listing,'queue_name').text = 'all.q@node134'
        listings.append((listing,active,word))
        detail[jid] = (f'job_number: {jid}\njob_name: {name}\nowner: {c.owner}\n'
                       f'uid: {c.p["expected_owner"]["uid"]}\nsubmission_time: 1700000000\n'
                       f'parallel environment: mpi_32 range: {word}\n').encode()
    def view(resources):
        doc = ET.fromstring(c.empty)
        for elem, active, word in listings:
            row = ET.fromstring(ET.tostring(elem))
            doc[0 if active else 1].append(row)
            if resources:
                ET.SubElement(row,'requested_pe',name='mpi_32').text = word
                if active:
                    ET.SubElement(row,'granted_pe',name='mpi_32').text = '31' if fault == 'grant' else str(grant)
        return ET.tostring(doc)
    c.state.listing = view(False)
    c.state.master_text = DispatchOutcome('PROCESS_STARTED',0,stdout=b'================\n'.join(detail.values()))
    c.state.master_xml = ET.tostring(objects)
    run = c.probe.BoundedRunner._run
    def scheduler(self, spec, deadline=None):
        if '-r' in spec.argv and spec.kind == 'qstat':
            c.calls.append(spec.argv)
            return DispatchOutcome('PROCESS_STARTED',0,stdout=view(True))
        if '-j' in spec.argv and spec.argv[-1] in detail:
            c.calls.append(spec.argv)
            if fault == 'no-ar':
                c.state.master_xml = c.state.master_xml.replace(b'<JB_ar>0</JB_ar>',b'')
            if fault == 'disappears':
                return DispatchOutcome('PROCESS_STARTED',1,stderr=b'job vanished')
            if fault == 'ar-change':
                c.state.master_xml = c.state.master_xml.replace(b'<JB_ar>0<',b'<JB_ar>8<')
            if fault == 'new-range':
                c.state.master_xml = c.state.master_xml.replace(b'<RN_min>32<',b'<RN_min>31<')
            if fault == 'array':
                c.state.master_xml = c.state.master_xml.replace(b'<JB_type>0<',b'<JB_type>128<')
            data = detail[spec.argv[-1]]
            if fault == 'wrong-range':
                data = data.replace(b'range: 32',b'range: 1-32')
            if fault == 'wrong-incarnation':
                data = data.replace(b'1700000000',b'1700000001')
            return DispatchOutcome('PROCESS_STARTED',0,stdout=data)
        return run(self,spec,deadline)
    monkeypatch.setattr(c.probe.BoundedRunner, '_run', scheduler)


@pytest.mark.parametrize('running,pending,expected', [
    (8, (), 256), (8, (('hqw',32),), 288), (7,(('qw',16),('Eqw',32)),272),
    (8, (('hqw',33),), None)])
def test_verified_nonempty_account(acquisition, monkeypatch, running, pending, expected):
    c = acquisition
    busy_account(c,monkeypatch,running=running,pending=pending)
    if expected is None:
        with pytest.raises(InputError, match='QUOTA_EXCEEDED'):
            c.submit()
        assert not c.probe.field.fence_path(c.p,c.probe.LEG).exists()
    else:
        c.submit()
        fence = loads(c.probe.field.fence_path(c.p,c.probe.LEG).read_bytes())
        accounting = fence['admission']
        assert (accounting['S_seen'], accounting['S_unseen'], accounting['S_requested'], accounting['cap']) == (
            expected, 0, 32, 320)
        submissions = [call for call in c.calls if call[0] == c.p['qsub_path']]
        assert len(submissions) == 1 and '-h' in submissions[0] and submissions[0][-1] == c.probe.OPERAND


@pytest.mark.parametrize('fault,code', [
    ('grant','PROBE_SLOT_MISMATCH'),('ar-change','FIELD_PROBE_AR_UNVERIFIED'),
    ('new-range','PROBE_INVENTORY_DRIFT'),('wrong-range','PROBE_PE_RANGE'),
    ('array','ARRAY_UNSUPPORTED'),('wrong-incarnation','PROBE_QMASTER_IDENTITY'),
    ('disappears','PROBE_INVENTORY_UNKNOWN'), ('no-ar','FIELD_PROBE_AR_UNVERIFIED')])
def test_unverified_owner_job_blocks_before_fence(acquisition, monkeypatch, fault, code):
    c = acquisition
    busy_account(c,monkeypatch,fault=fault)
    with pytest.raises(InputError,match=code):
        c.submit()
    assert not c.probe.field.fence_path(c.p,c.probe.LEG).exists()
    assert not any(call[0] == c.p['qsub_path'] for call in c.calls)


def test_nonempty_inventory_preserves_controller_pilot_limit(acquisition, monkeypatch):
    c = acquisition
    busy_account(c, monkeypatch)
    intent = dict(intent_id='outstanding', token='f'*32, slots=32, state='SUBMISSION_UNCERTAIN',
                  terminal_observed=0, cluster_id=c.p['cluster_id'], cluster_epoch=c.p['cluster_epoch'],
                  owner=c.owner)
    monkeypatch.setattr(c.probe.acquisition.SubmissionStore, 'all_intents', lambda self: [intent])
    with pytest.raises(InputError, match='PILOT_LIMIT'):
        c.submit()
    assert not c.probe.field.fence_path(c.p,c.probe.LEG).exists()


def test_nonempty_inventory_requires_fresh_authorization(acquisition):
    c = acquisition
    doc = loads(c.auth.read_bytes())
    doc['scope']['operation'] = c.probe.acquisition.LEGACY_MODE
    c.auth.write_bytes(canonical(doc))
    c.auth_args[-1] = sha256(c.auth.read_bytes())
    with pytest.raises(InputError, match='PROBE_AUTHORIZATION_SCOPE'):
        c.submit()
    assert not c.calls


def test_legacy_fence_still_recovers_without_another_submission(acquisition):
    c = acquisition
    c.submit()
    fence = c.probe.field.fence_path(c.p,c.probe.LEG)
    record = loads(fence.read_bytes())
    fence.write_bytes(canonical(dict(record, operation=c.probe.acquisition.LEGACY_MODE)))
    job, digest, ar_policy = c.probe.receipt(c.p,c.root,c.token)
    assert (job, digest, ar_policy) == ('101', sha256(fence.read_bytes()), c.probe.acquisition.AR_POLICY)
    with pytest.raises(InputError, match='FIELD_ALREADY_ARMED'):
        c.submit()
    assert sum(call[0] == c.p['qsub_path'] for call in c.calls) == 1


def test_running_range_charges_request_even_with_smaller_grant(acquisition, monkeypatch):
    c = acquisition
    busy_account(c, monkeypatch, running=1, running_min=8, grant=16)
    c.submit()
    fence = loads(c.probe.field.fence_path(c.p,c.probe.LEG).read_bytes())
    assert fence['admission']['S_seen'] == 32
    audit = loads(Path(fence['inventory']['path']).read_bytes())
    assert audit[-1]['owner_jobs']['200']['slots'] == 16
    assert audit[-1]['owner_jobs']['200']['requested'] == [8,32]
