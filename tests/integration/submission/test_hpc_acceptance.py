"""Exercise both live gate passes with temporary records and a durable fake scheduler."""
import runpy
from pathlib import Path

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission.evidence import check_non_ar_rule
from ai_chem_input.submission.preflight import profile_authorization_hash, proof
from ai_chem_input.submission.sge import build_qsub, job_path_value
from ai_chem_input.submission.service import submit
from ai_chem_input.submission.store import SubmissionStore
from submission_support import FakeScheduler, make_case



def update_pin(pin, data):
    Path(pin['path']).write_bytes(data)
    pin['sha256'] = sha256(data)


def change_proof(profile, kind, change):
    pin = profile[kind]
    doc = loads(Path(pin['path']).read_bytes())
    change(doc)
    update_pin(pin, canonical(doc))


def save_synthetic(config, path):
    p = config['profile']
    change_proof(p, 'live_authorization', lambda doc: doc.update(profile_sha256=profile_authorization_hash(p)))
    path.write_bytes(canonical(config))


@pytest.mark.parametrize('line,ok', [
    ('limit users {*} to slots=320', True), ('limit name cap users alice to slots=320', True),
    ('limit users bob to slots=640\nlimit users {alice} to slots=320', True),
    ('limit users * to slots=320', False), ('limit users alice queues all.q to slots=320', False),
    ('limit users {*} to slots=640\nlimit users {*} to slots=320', False),
    ('limit users alice hosts {*} to slots=320', False), ('limit users bob to slots=320', False),
])
def test_s13_16_reviewed_native_non_ar_rule(line, ok):
    data = ('{\nname test\nenabled TRUE\n'+line+'\n}').encode()
    if ok:
        check_non_ar_rule(data,'alice')
    else:
        with pytest.raises(InputError, match='RQS_RULE_UNVERIFIED'):
            check_non_ar_rule(data,'alice')


@pytest.mark.parametrize('line,policy,expected', [
    ('ar_id: 45\n','explicit_only','EXTERNAL_AR_JOB'),
    ('advance_reservation: 45\n','verified_omission_means_non_ar','EXTERNAL_AR_JOB'),
    ('ar_id: ???\n','verified_omission_means_non_ar','AR_STATUS_UNKNOWN'),
    ('','explicit_only','AR_STATUS_UNKNOWN'),
    ('','verified_omission_means_non_ar',None),
])
def test_s13_11_ar_gate_on_final_observation(tmp_path,line,policy,expected):
    req,path,c,_ = make_case(tmp_path)
    p = c['profile']
    change_proof(p,'dialect_evidence',lambda doc: doc.update(ar_detail_policy=policy))
    save_synthetic(c,path)
    fake = FakeScheduler(p,tmp_path/'fake')
    def job_appears(stage):
        if stage == 'intent_files':
            fake.manual.append(dict(job_id='9002',name='outside_controller',owner=p['expected_owner']['name'],
                                    cwd='/SYNTHETIC/manual',pe='mpi_32',slots=32,state='hqw',token='c'*32,
                                    manifest='d'*64,qsub_time=1700000000,ar_line=line))
    result = submit(req,str(path),runner=fake,fault=job_appears)
    row = SubmissionStore(p).all_intents()[0]
    if expected:
        assert result['issue_codes'] == [expected]
        assert row['dispatch_fence'] == 0 and not fake.jobs()
    else:
        assert result['state'] == 'SUBMITTED' and len(fake.jobs()) == 1


@pytest.mark.parametrize('paths', [[],[''],['.'],['/x/../bin'],['relative/bin'],['/bin:'],['/a,b'],['/a=b'],['/$HOME'],['/bin -ar 1'],['/a\nb'],['//bin']])
def test_s13_15_literal_path_rejects_ambiguous_entries(paths):
    with pytest.raises(InputError):
        job_path_value({'job_path':paths})


def test_s13_15_job_path_bound_to_command_and_separate_from_client(tmp_path,monkeypatch):
    entries = ['/SYNTHETIC/intel/bin','/usr/bin','/bin']
    req,path,c,bundle = make_case(tmp_path,job_path=entries)
    p = c['profile']
    monkeypatch.setenv('PATH','/SYNTHETIC/unreviewed')
    command = build_qsub(p,bundle,req['expected_manifest_sha256'],'b'*32)
    assert command.argv[command.argv.index('-v')+1].split(',') == [
        'AI_CHEM_RUN_TOKEN='+'b'*32, 'AI_CHEM_MANIFEST_SHA256='+req['expected_manifest_sha256'],
        'PATH=' + ':'.join(entries)]
    assert dict(command.env)['PATH'] == p['sge_client_env']['PATH']
    assert '-V' not in command.argv and '-ar' not in command.argv
    fake = FakeScheduler(p,tmp_path/'fake')
    assert submit(req,str(path),runner=fake)['state'] == 'SUBMITTED'
    assert submit(req,str(path),runner=fake)['state'] == 'EXISTING'
    assert fake.calls.count('qsub') == 1


@pytest.mark.parametrize('field', ['PATH_sha256','LD_LIBRARY_PATH_sha256','job_entry_PATH_sha256','command_policy_sha256'])
def test_s13_15_repinning_mismatched_capture_cannot_clear_gate(tmp_path,field):
    req,path,c,_ = make_case(tmp_path,job_path=['/usr/bin','/bin'])
    def mismatch(doc):
        pin = doc['source_records']['candidate_environment']
        capture = loads(Path(pin['path']).read_bytes())
        capture[field] = '0'*64
        update_pin(pin,canonical(capture))
    change_proof(c['profile'],'effective_execution_evidence',mismatch)
    save_synthetic(c,path)
    fake = FakeScheduler(c['profile'],tmp_path/'fake')
    result = submit(req,str(path),runner=fake)
    assert result['state'] == 'ADMISSION_BLOCKED' and not fake.calls
    assert not SubmissionStore(c['profile']).all_intents()


@pytest.mark.parametrize('kind,role', [('scheduler_rqs_evidence','rule_listing'),('dialect_evidence','detail'),('effective_execution_evidence','execution_review')])
def test_s13_16_missing_or_changed_underlying_record_blocks(tmp_path,kind,role):
    req,path,c,_ = make_case(tmp_path)
    document = loads(Path(c['profile'][kind]['path']).read_bytes())
    Path(document['source_records'][role]['path']).write_text('changed')
    fake = FakeScheduler(c['profile'],tmp_path/'fake')
    result = submit(req,str(path),runner=fake)
    assert result['issue_codes'] == ['SOURCE_RECORD_CHANGED'] and not fake.calls


def test_s13_16_legacy_dialect_only_usable_for_fenced_reconciliation(tmp_path):
    _,_,c,_ = make_case(tmp_path)
    p = c['profile']
    def legacy(doc):
        doc.update(schema_version=1)
        del doc['source_records'],doc['ar_detail_policy']
    change_proof(p,'dialect_evidence',legacy)
    assert proof(p,'dialect_evidence','dialect',for_reconciliation=True)['schema_version'] == 1
    with pytest.raises(InputError):
        proof(p,'dialect_evidence','dialect')


def test_s13_16_offline_acceptance_does_not_issue_authorization(tmp_path,monkeypatch):
    import sqlite3
    import subprocess
    from support import tree
    req,path,c,_ = make_case(tmp_path,live=False)
    c['profile']['live_authorization'] = None
    path.write_bytes(canonical(c))
    request_file = tmp_path/'private-request.json'
    request_file.write_bytes(canonical(req))
    check = runpy.run_path('tools/check_submission_acceptance.py')['inspect_acceptance']
    monkeypatch.setitem(check.__globals__,'validate_target_runtime',lambda: None)
    def forbidden(*args,**kwargs):
        pytest.fail('offline validation must not spawn or open a DB')
    monkeypatch.setattr(subprocess,'Popen',forbidden)
    monkeypatch.setattr(sqlite3,'connect',forbidden)
    before = tree(tmp_path)
    report,code = check(str(path),str(request_file))
    assert code == 0 and report['dispatch_allowed'] is False and report['live_admission'] == 'NOT_CHECKED'
    assert tree(tmp_path) == before


@pytest.mark.parametrize('directive', ['#$ -ar 5', '#$ -cwd -ar 5', '#$ -cwd -@ options'])
def test_s13_15_preserved_script_cannot_smuggle_ar_options(tmp_path,directive):
    from dataclasses import replace
    from ai_chem_input.submission.preflight import build_submission_plan, execution_report
    req,path,c,_ = make_case(tmp_path)
    plan = build_submission_plan(req,str(path))
    # Stand-in for another sealed script; never edit the verified bundle.
    probe = tmp_path/'directive'; probe.mkdir()
    (probe/'run.sh').write_text('#!/bin/sh\n'+directive+'\n')
    blockers = execution_report(replace(plan.bundle,path=str(probe)),c['profile'])['blockers']
    assert 'SCRIPT_DIRECTIVE_UNVERIFIED' in blockers


def test_s13_11_xml_ar_or_larger_allocation_cannot_hide_behind_pe_range():
    from ai_chem_input.submission.sge import parse_qstat
    xml = (b'<job_info><queue_info><job_list><JB_job_number>4</JB_job_number><JB_name>manual</JB_name>'
           b'<JB_owner>alice</JB_owner><state>r</state><slots>320</slots><pe_range>1-32</pe_range>'
           b'<JB_ar>53</JB_ar></job_list></queue_info></job_info>')
    row, = parse_qstat(xml,'alice')
    assert (row['ar_status'],row['slots']) == ('ar',320)


def test_s13_16_dialect_rejects_unrelated_retained_accounting(tmp_path):
    req,path,c,_ = make_case(tmp_path)
    def swap(doc):
        pin = doc['source_records']['accounting']
        update_pin(pin,Path(pin['path']).read_bytes().replace(b'1001',b'1002'))
    change_proof(c['profile'],'dialect_evidence',swap)
    save_synthetic(c,path)
    fake = FakeScheduler(c['profile'],tmp_path/'fake')
    assert submit(req,str(path),runner=fake)['issue_codes'] == ['DIALECT_CAPTURE_MISMATCH']
    assert not fake.calls


@pytest.mark.parametrize('groups', ['<queue_info/>','<job_info/>','<queue_info/><queue_info/>'])
def test_s13_11_missing_inventory_section_does_not_mean_zero_jobs(groups):
    from ai_chem_input.submission.sge import parse_qstat
    with pytest.raises(InputError,match='SNAPSHOT_INCOMPLETE'):
        parse_qstat(('<job_info>'+groups+'</job_info>').encode(),'alice',require_full_inventory=True)


def test_s13_16_unmodified_rqs_v2_cannot_authorize_dispatch(tmp_path):
    req,path,c,_ = make_case(tmp_path)
    update_pin(c['profile']['scheduler_rqs_evidence'],Path('tests/fixtures/sge_synthetic/rqs_running_v2.json').read_bytes())
    save_synthetic(c,path)
    fake = FakeScheduler(c['profile'],tmp_path/'fake')
    assert submit(req,str(path),runner=fake)['issue_codes'] == ['RQS_MIGRATION_REQUIRED']
    assert not fake.calls


@pytest.mark.parametrize('field,expected', [
    ('PATH_sha256', 'EXECUTION_ENV_MISMATCH'),
    ('job_entry_PATH_sha256', 'JOB_PATH_EXPORT_UNVERIFIED'),
])
def test_s13_15_job_tmpdir_comparison_cannot_release_dispatch(tmp_path, field, expected):
    req, path, config, _ = make_case(tmp_path, job_path=['/usr/bin', '/bin'])
    profile = config['profile']

    def add_capture(document):
        pin = document['source_records']['candidate_environment']
        capture = loads(Path(pin['path']).read_bytes())
        capture[field] = sha256(b'/tmp/102.1.all.q:/usr/bin:/bin')
        capture['path_comparison'] = 'EXACT_SINGLE_JOB_TMPDIR_PREFIX'
        update_pin(pin, canonical(capture))

    change_proof(profile, 'effective_execution_evidence', add_capture)
    save_synthetic(config, path)
    fake = FakeScheduler(profile, tmp_path/'fake')
    reply = submit(req, str(path), runner=fake)
    assert reply['state'] == 'ADMISSION_BLOCKED' and expected in reply['issue_codes']
    assert not fake.calls and not SubmissionStore(profile).all_intents()


@pytest.mark.parametrize('shadow', ['executable', 'symlink'])
def test_s13_15_writable_scratch_can_shadow_a_launcher(tmp_path, shadow):
    import shutil

    baseline = tmp_path/'reviewed-bin'
    scratch = tmp_path/'tmp'/'102.1.all.q'
    baseline.mkdir()
    scratch.mkdir(mode=0o700, parents=True)
    approved = baseline/'mpirun'
    approved.touch(mode=0o700)
    alternate = scratch/'mpirun'
    if shadow == 'executable':
        alternate.touch(mode=0o700)
    else:
        target = tmp_path/'other'
        target.touch(mode=0o700)
        alternate.symlink_to(target)
    observed = str(scratch) + ':' + str(baseline)
    assert shutil.which('mpirun', path=str(baseline)) == str(approved)
    assert shutil.which('mpirun', path=observed) == str(alternate)

    req, path, config, _ = make_case(tmp_path, job_path=[str(baseline)])
    profile = config['profile']

    def record_path(document):
        pin = document['source_records']['candidate_environment']
        capture = loads(Path(pin['path']).read_bytes())
        capture['PATH_sha256'] = sha256(observed.encode())
        update_pin(pin, canonical(capture))

    change_proof(profile, 'effective_execution_evidence', record_path)
    save_synthetic(config, path)
    fake = FakeScheduler(profile, tmp_path/'fake')
    reply = submit(req, str(path), runner=fake)
    assert reply['state'] == 'ADMISSION_BLOCKED' and 'EXECUTION_ENV_MISMATCH' in reply['issue_codes']
    assert not fake.calls and not SubmissionStore(profile).all_intents()
