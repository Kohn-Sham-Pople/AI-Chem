"""Fake-only dispatch, migration and identity regression coverage."""
import copy
import time
from pathlib import Path

import pytest

from submission_support import make_case,FakeScheduler
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical,sha256
from ai_chem_input.submission.preflight import build_submission_plan,profile_authorization_hash
from ai_chem_input.submission.receipts import intent_files,fence_file
from ai_chem_input.submission.sge import build_qsub
from ai_chem_input.submission.service import submit,reconcile
from ai_chem_input.submission.store import SubmissionStore


def repin(config,path,evidence):
    p=config['profile']; pin=p['scheduler_rqs_evidence']; evidence_path=Path(pin['path'])
    evidence_path.write_bytes(canonical(evidence)); pin['sha256']=sha256(evidence_path.read_bytes())
    # Synthetic authorizations only; isolates RQS/controller gates from a stale profile hash.
    auth=p['live_authorization']; auth_path=Path(auth['path']); value=loads(auth_path.read_bytes())
    value['profile_sha256']=profile_authorization_hash(p)
    auth_path.write_bytes(canonical(value)); auth['sha256']=sha256(auth_path.read_bytes())
    path.write_bytes(canonical(config))


def evidence(config):
    return loads(Path(config['profile']['scheduler_rqs_evidence']['path']).read_bytes())


def legacy(config):
    old=evidence(config)
    old={k:old[k] for k in ('schema_version','kind','cluster_id','cluster_epoch','owner','approval','hard_cap')}
    old.update(schema_version=1,pending_included=True)
    return old


def manual(p,slots,state='r',job_id='9001'):
    return dict(job_id=job_id,name='unrelated_manual_job',owner=p['expected_owner']['name'],
                cwd='/SYNTHETIC/unrelated',token='c'*32,manifest='d'*64,
                pe='other_pe',slots=slots,qsub_time=time.time(),state=state)


@pytest.mark.parametrize('state',['r','qw','hqw','Eqw'])
@pytest.mark.parametrize('slots,allowed',[(288,True),(289,False)])
def test_s13_11_running_only_rqs_does_not_exempt_pending_held_error(tmp_path,state,slots,allowed):
    req,path,c,_=make_case(tmp_path); fake=FakeScheduler(c['profile'],tmp_path/'fake')
    assert evidence(c)['pending_included'] is False
    fake.manual=[manual(c['profile'],slots,state)]
    response=submit(req,str(path),runner=fake)
    assert response['state']==('SUBMITTED' if allowed else 'ADMISSION_BLOCKED'),response
    assert fake.calls.count('qsub')==int(allowed)
    store=SubmissionStore(c['profile'])
    if allowed:
        con=store.connect()
        try: record=loads(con.execute('SELECT record_json FROM admission_records').fetchone()[0])
        finally: con.close()
        assert record['controller_admission_policy']=='conservative_all_active_v1'
        assert (record['S_seen'],record['S_unseen'],record['S_requested'])==(288,0,32)
        assert record['rqs_evidence_sha256']==c['profile']['scheduler_rqs_evidence']['sha256']
        # Redelivery retains the original job, token and one-way fence.
        assert submit(req,str(path),runner=fake)['state']=='EXISTING'
        assert fake.calls.count('qsub')==1
    else:
        assert response['issue_codes']==['QUOTA_EXCEEDED'] and not store.all_intents()
        assert not (Path(c['profile']['roots']['state'])/'submissions').exists()


@pytest.mark.parametrize('change,code',[
    ('legacy','RQS_MIGRATION_REQUIRED'),('pending_true','RQS_EVIDENCE_INVALID'),
    ('wrong_scope','EVIDENCE_SCOPE'),('wrong_epoch','EVIDENCE_SCOPE'),
    ('wrong_owner','EVIDENCE_SCOPE'),('wrong_cap','RQS_EVIDENCE_INVALID'),
    ('missing_policy','ADMISSION_POLICY_UNVERIFIED'),('hash_changed','EVIDENCE_CHANGED'),
])
def test_s13_16_invalid_or_legacy_rqs_blocks_before_intent_and_queries(tmp_path,change,code):
    req,path,c,_=make_case(tmp_path); doc=evidence(c)
    if change=='legacy': doc=legacy(c)
    elif change=='pending_true': doc['pending_included']=True
    elif change=='wrong_scope': doc['cluster_id']='different_cluster'
    elif change=='wrong_epoch': doc['cluster_epoch']='different_epoch'
    elif change=='wrong_owner': doc['owner']='different_owner'
    elif change=='wrong_cap': doc['hard_cap']=640
    elif change=='missing_policy': c['profile'].pop('controller_admission_policy')
    repin(c,path,doc)
    if change=='hash_changed': Path(c['profile']['scheduler_rqs_evidence']['path']).write_bytes(canonical(doc)+b' ')
    fake=FakeScheduler(c['profile'],tmp_path/'fake'); response=submit(req,str(path),runner=fake)
    assert response['state']=='ADMISSION_BLOCKED' and response['issue_codes']==[code],response
    assert not fake.calls and not fake.jobs() and not SubmissionStore(c['profile']).all_intents()
    assert not (Path(c['profile']['roots']['state'])/'submissions').exists()


def test_s13_11_new_held_job_in_final_snapshot_blocks_before_fence(tmp_path):
    req,path,c,_=make_case(tmp_path); fake=FakeScheduler(c['profile'],tmp_path/'fake')
    fake.manual=[manual(c['profile'],288)]
    def changed(stage):
        if stage=='intent_files': fake.manual.append(manual(c['profile'],32,'hqw','9002'))
    response=submit(req,str(path),runner=fake,fault=changed)
    assert response['issue_codes']==['QUOTA_EXCEEDED'] and not fake.jobs()
    store=SubmissionStore(c['profile']); row=store.all_intents()[0]
    assert row['dispatch_fence']==0 and row['state']=='SUBMIT_PENDING'
    assert store.attempt(row['intent_id']) is None and fake.calls.count('qsub')==0


def test_s13_12_unseen_pending_still_obeys_single_job_pilot_limit(tmp_path):
    req,path,c,_=make_case(tmp_path); plan=build_submission_plan(req,str(path))
    store=SubmissionStore(c['profile']); row=store.create_or_get_intent(plan)
    from ai_chem_input.submission.admission import check_admission
    from ai_chem_input.submission.models import SchedulerSnapshot
    from ai_chem_input.errors import InputError
    p=c['profile']; now=time.time()
    snap=SchedulerSnapshot(p['cluster_id'],p['cluster_epoch'],p['expected_owner']['name'],now,True,())
    with pytest.raises(InputError) as exc: check_admission(snap,[row],p,now=now)
    assert exc.value.code=='PILOT_LIMIT'


def test_s13_16_legacy_fence_recovery_survives_without_migrating_approval(tmp_path):
    req,path,c,bundle=make_case(tmp_path); new_doc=evidence(c)
    dialect_pin=c['profile']['dialect_evidence']
    old_dialect=loads(Path(dialect_pin['path']).read_bytes())
    del old_dialect['source_records'],old_dialect['ar_detail_policy']
    old_dialect['schema_version']=1
    Path(dialect_pin['path']).write_bytes(canonical(old_dialect))
    dialect_pin['sha256']=sha256(canonical(old_dialect))
    c['profile'].pop('controller_admission_policy'); repin(c,path,legacy(c))
    # Reconstruct a previously armed v1 intent without calling the new live gates.
    p=c['profile']; store=SubmissionStore(p); plan=build_submission_plan(req,str(path))
    row=store.create_or_get_intent(plan)
    spec=build_qsub(p,str(bundle),req['expected_manifest_sha256'],row['token'])
    command_json,command_hash=intent_files(store,row,spec)
    permit=store.arm_dispatch(row['intent_id'],row['version'],command_json,command_hash,{})
    row=store.lookup(intent_id=row['intent_id']); fence_file(store,row)
    fake=FakeScheduler(p,tmp_path/'fake'); fake.dispatch(permit,spec)
    before_record=row['record_json']; before_proof=Path(p['scheduler_rqs_evidence']['path']).read_bytes()
    assert submit(req,str(path),runner=fake)['state']=='SUBMISSION_UNCERTAIN'
    assert reconcile(row['intent_id'],str(path),runner=fake)['state']=='SUBMITTED'
    assert submit(req,str(path),runner=fake)['state']=='EXISTING'
    recovered=store.lookup(intent_id=row['intent_id'])
    assert recovered['dispatch_fence']==1 and recovered['token']==row['token']
    assert recovered['record_json']==before_record
    assert Path(p['scheduler_rqs_evidence']['path']).read_bytes()==before_proof
    # A revised profile cannot allocate another run of the same physical/science identity.
    revised=copy.deepcopy(c); revised['profile']['revision']+=1
    revised['profile']['controller_admission_policy']='conservative_all_active_v1'
    revised['profile']['scheduler_rqs_evidence']['path']=str(tmp_path/'new_rqs.json')
    revised['profile']['live_authorization']['path']=str(tmp_path/'new_auth.json')
    Path(revised['profile']['live_authorization']['path']).write_bytes(Path(p['live_authorization']['path']).read_bytes())
    new_path=tmp_path/'new_config.json'; repin(revised,new_path,new_doc)
    new_req=dict(req,request_id='new_delivery',submission_profile=dict(id=p['id'],revision=2))
    assert submit(new_req,str(new_path),runner=fake)['state']=='IDENTITY_CONFLICT'
    assert len(store.all_intents())==1 and fake.calls.count('qsub')==1


def test_s13_16_new_contract_never_enables_live_by_itself(tmp_path):
    req,path,c,_=make_case(tmp_path,live=False); fake=FakeScheduler(c['profile'],tmp_path/'fake')
    assert submit(req,str(path),runner=fake)['issue_codes']==['LIVE_DISABLED']
    assert not fake.calls and not SubmissionStore(c['profile']).all_intents()


def test_s13_16_legacy_unfenced_pending_cannot_resume_or_change_profile(tmp_path):
    req,path,c,_=make_case(tmp_path)
    c['profile'].pop('controller_admission_policy'); repin(c,path,legacy(c))
    store=SubmissionStore(c['profile']); row=store.create_or_get_intent(build_submission_plan(req,str(path)))
    fake=FakeScheduler(c['profile'],tmp_path/'fake')
    assert submit(req,str(path),runner=fake)['issue_codes']==['RQS_MIGRATION_REQUIRED']
    # An in-place edit at the same revision remains a conflict, not a migration.
    c['profile']['controller_admission_policy']='conservative_all_active_v1'; path.write_bytes(canonical(c))
    response=submit(req,str(path),runner=fake)
    assert response['state']=='IDENTITY_CONFLICT'
    after=store.lookup(intent_id=row['intent_id'])
    assert after['record_json']==row['record_json'] and after['token']==row['token']
    assert after['dispatch_fence']==0 and store.attempt(row['intent_id']) is None
    assert len(store.all_intents())==1 and not fake.calls


def test_s13_16_migrated_profile_does_not_reuse_old_live_authorization(tmp_path):
    req,path,c,_=make_case(tmp_path); new_doc=evidence(c)
    c['profile'].pop('controller_admission_policy'); repin(c,path,legacy(c))
    auth=c['profile']['live_authorization']; old_auth=Path(auth['path']).read_bytes()
    c['profile']['controller_admission_policy']='conservative_all_active_v1'
    c['profile']['revision']=2; req['submission_profile']['revision']=2
    repin(c,path,new_doc)
    Path(auth['path']).write_bytes(old_auth); auth['sha256']=sha256(old_auth)
    path.write_bytes(canonical(c))
    fake=FakeScheduler(c['profile'],tmp_path/'fake'); response=submit(req,str(path),runner=fake)
    assert response['issue_codes']==['LIVE_AUTHORIZATION_UNVERIFIED'],response
    assert not fake.calls and not SubmissionStore(c['profile']).all_intents()
