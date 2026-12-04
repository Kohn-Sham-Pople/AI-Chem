"""AR observations, submission policy and identity on the guarded synthetic service."""
from dataclasses import replace
from pathlib import Path

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission.models import DispatchPermit
from ai_chem_input.submission.preflight import profile_authorization_hash
from ai_chem_input.submission.service import submit, reconcile
from ai_chem_input.submission.sge import build_qsub, command_digest, parse_accounting, parse_detail
from ai_chem_input.submission.store import SubmissionStore
from submission_support import make_case, FakeScheduler


FIXTURES = Path('tests/fixtures/sge_synthetic')
CAPABILITIES = dict(qrstat='available', qrstat_exit_code=0, visible_reservations=0, qrsub='available')


def pin_bytes(pin, data):
    Path(pin['path']).write_bytes(data)
    pin['sha256'] = sha256(data)


def synthetic_dialect(config, path, detail_marker, accounting_marker):
    profile = config['profile']
    pin = profile['dialect_evidence']
    dialect = loads(Path(pin['path']).read_bytes())
    dialect['ar_capabilities'] = CAPABILITIES
    for kind, fixture, marker in [('detail','oge_6_2u7_qstat_detail.txt',detail_marker),
                                  ('accounting','oge_6_2u7_qacct_single.txt',accounting_marker)]:
        capture = (FIXTURES/fixture).read_bytes().replace(b'synthetic_owner',profile['expected_owner']['name'].encode())
        pin_bytes(dialect['source_records'][kind],capture + marker)
    pin_bytes(pin,canonical(dialect))
    auth = profile['live_authorization']
    value = loads(Path(auth['path']).read_bytes())
    value['profile_sha256'] = profile_authorization_hash(profile)
    pin_bytes(auth,canonical(value))
    path.write_bytes(canonical(config))


@pytest.mark.parametrize('marker,status', [
    (b'', 'absent'), (b'arid undefined\n','non_ar'), (b'arid 0\n','non_ar'),
    (b'arid 42\n','ar'), (b'arid bad\n','unknown'), (b'arid undefined\nar_id 42\n','unknown'),
    (b'arid 42\nar_id 43\n','unknown'), (b'arid undefined\narid_other 42\n','unknown'),
])
def test_s13_10_retained_oge_ar_contract(marker,status):
    detail = (FIXTURES/'oge_6_2u7_qstat_detail.txt').read_bytes()
    assert parse_detail(detail,'Asia/Seoul')['ar_status'] == 'absent'
    summary = (FIXTURES/'oge_6_2u7_qacct_single.txt').read_bytes()
    record, = parse_accounting(summary+marker,'Asia/Seoul')
    assert record['ar_status'] == status and record['job_id'] == '1001'


@pytest.mark.parametrize('master_marker,task_marker,expected', [
    (b'arid undefined\n', b'arid 42\n', 'unknown'),
    (b'', b'arid undefined\n', 'absent'),
])
def test_s13_10_accounting_master_and_pe_task(master_marker,task_marker,expected):
    master = (FIXTURES/'oge_6_2u7_qacct_single.txt').read_bytes()
    record, = parse_accounting(master+master_marker+master+b'pe_taskid 1\n'+task_marker,'UTC')
    assert record['ar_status'] == expected


@pytest.mark.parametrize('detail,acct,issue', [
    (b'',b'arid undefined\n',None), (b'ar_id: 0\n',b'arid undefined\n',None),
    (b'',b'', 'AR_STATUS_UNKNOWN'), (b'ar_id: 42\n',b'arid undefined\n','AR_STATUS_UNKNOWN'),
    (b'ar_id: nonsense\n',b'arid undefined\n','AR_STATUS_UNKNOWN'),
    (b'',b'arid 42\n','DIALECT_AR_JOB'),
    (b'ar_id: 41\n',b'arid 42\n','AR_STATUS_UNKNOWN'),
])
def test_s13_16_capabilities_cannot_authorize_dialect_ar(tmp_path,detail,acct,issue):
    req,path,c,_ = make_case(tmp_path)
    synthetic_dialect(c,path,detail,acct)
    fake = FakeScheduler(c['profile'],tmp_path/'fake')
    reply = submit(req,str(path),runner=fake)
    if issue:
        assert reply['issue_codes'] == [issue]
        assert not fake.calls and not SubmissionStore(c['profile']).all_intents()
    else:
        assert reply['state'] == 'SUBMITTED'
        assert submit(req,str(path),runner=fake)['state'] == 'EXISTING'
        assert fake.calls.count('qsub') == 1


@pytest.mark.parametrize('entry', ['request_ar','request_options','profile_options','enabled','site_options'])
def test_s13_11_untrusted_ar_fields_reject_before_submission(tmp_path,entry):
    req,path,c,_ = make_case(tmp_path)
    p = c['profile']
    if entry=='request_ar': req['ar_id']=42
    elif entry=='request_options': req['scheduler_options']=['-ar','42']
    elif entry=='profile_options': p['extra_args']=['-@','file']
    elif entry=='enabled': p['advance_reservation_policy']='enabled'
    else: p['site_options']=dict(project=None,account=None,walltime=None,ar_id=42)
    path.write_bytes(canonical(c))
    fake=FakeScheduler(p,tmp_path/'fake')
    reply=submit(req,str(path),runner=fake)
    assert reply['state']=='INVALID_REQUEST' and not fake.calls


@pytest.mark.parametrize('directive',[b'#$ -ar 42',b'#$ -cwd -ar 42',b'#$ -@ opts',b'#$ -C ALT'])
def test_s13_15_sealed_script_ar_rejected_before_fence(tmp_path,directive):
    req,path,c,_ = make_case(tmp_path,extra_directive=directive)
    fake=FakeScheduler(c['profile'],tmp_path/'fake')
    reply=submit(req,str(path),runner=fake)
    assert reply['state']=='ADMISSION_BLOCKED' and not fake.calls
    assert not SubmissionStore(c['profile']).all_intents()


@pytest.mark.parametrize('option',['-ar','-ar=42','-@','-C','-jsv'])
def test_s13_13_bound_permit_cannot_override_disabled_ar(tmp_path,option):
    req,_,c,bundle=make_case(tmp_path)
    fake=FakeScheduler(c['profile'],tmp_path/'fake')
    spec=build_qsub(c['profile'],bundle,req['expected_manifest_sha256'],'a'*32)
    spec=replace(spec,argv=spec.argv[:-1]+(option,'42',spec.argv[-1]))
    permit=DispatchPermit('synthetic',command_digest=command_digest(spec))
    with pytest.raises(InputError,match='AR_SUBMISSION_FORBIDDEN'):
        fake.dispatch(permit,spec)
    assert not fake.calls


def test_s13_05_uncertain_controller_job_conflicting_ar_never_resubmits(tmp_path):
    req,path,c,_=make_case(tmp_path)
    fake=FakeScheduler(c['profile'],tmp_path/'fake')
    fake.timeout=True
    first=submit(req,str(path),runner=fake)
    assert first['state']=='SUBMISSION_UNCERTAIN'
    jobs=fake.jobs()
    jobs[0]['ar_line']='ar_id: 42\n'
    fake.write_jobs(jobs)
    recovered=reconcile(first['intent_id'],str(path),runner=fake)
    assert recovered['state']=='REVIEW_REQUIRED'
    assert submit(req,str(path),runner=fake)['intent_id']==first['intent_id']
    assert fake.calls.count('qsub')==1


def test_s13_16_historic_unmarked_pilot_is_identity_only(tmp_path):
    from ai_chem_input.submission.preflight import proof
    _,path,c,_=make_case(tmp_path)
    synthetic_dialect(c,path,b'',b'')
    p=c['profile']
    assert proof(p,'dialect_evidence','dialect',for_reconciliation=True)['schema_version']==2
    with pytest.raises(InputError,match='AR_STATUS_UNKNOWN'):
        proof(p,'dialect_evidence','dialect')
