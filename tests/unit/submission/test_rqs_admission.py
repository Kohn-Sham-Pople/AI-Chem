"""Separate native running-slot evidence from conservative controller accounting."""
from pathlib import Path

import pytest

from ai_chem_input.config import loads,validate
from ai_chem_input.errors import InputError
from ai_chem_input.submission.admission import check_admission
from ai_chem_input.submission.models import checked,SchedulerSnapshot
from ai_chem_input.submission.sge import ACTIVE,parse_qstat


def rqs():
    return loads(Path('tests/fixtures/sge_synthetic/rqs_running_v3.json').read_bytes())


def profile():
    return dict(cluster_id='synthetic_cluster',cluster_epoch='epoch1',
                expected_owner=dict(name='synthetic_owner'),snapshot_max_age_seconds=5,
                controller_admission_policy='conservative_all_active_v1',slots=32,
                user_quota_slots=320,max_outstanding_controller_runs=1)


def observed(state,slots):
    # Displayed slots alone would undercount this upper requested PE range.
    xml=('<job_info><job_info><job_list><JB_job_number>1</JB_job_number>'
         '<JB_name>external_job</JB_name><JB_owner>synthetic_owner</JB_owner>'
         '<state>{}</state><slots>1</slots><pe_range>1-{}</pe_range>'
         '</job_list></job_info></job_info>').format(state,slots).encode()
    return SchedulerSnapshot('synthetic_cluster','epoch1','synthetic_owner',100,True,
                             parse_qstat(xml,'synthetic_owner'))


def test_s13_16_rqs_running_only_evidence_is_valid():
    evidence=rqs()
    assert checked(evidence,'rqs') is evidence
    assert evidence['pending_included'] is False
    for path in (Path('schemas/submission_v1/rqs.json'),
                 Path('src/ai_chem_input/submission/schemas/rqs.json')):
        validate(evidence,loads(path.read_bytes()))


@pytest.mark.parametrize('field,value',[
    ('schema_version',1),('schema_version',3),('schema_version',True),
    ('pending_included',True),('pending_included',0),('pending_included',None),
    ('hard_cap',319),('hard_cap',321),('hard_cap','320'),
    ('usage_basis','running_and_pending_slots'),('usage_basis','job_count'),
    ('scope','per_queue'),('scope','all_users_aggregate'),
    ('resource','jobs'),('enforcement','soft'),('enabled',False),
    ('coverage_reviewed',False),('scheduler','SGE'),('scheduler_version','unknown'),
])
def test_s13_16_rqs_rejects_wrong_or_ambiguous_guarantees(field,value):
    evidence=rqs()
    if field=='schema_version' and value==3:
        # Changing only the version on a legacy approval cannot migrate it.
        evidence=loads(Path('tests/fixtures/sge_synthetic/rqs_running_v2.json').read_bytes())
    evidence[field]=value
    with pytest.raises(InputError): checked(evidence,'rqs')


@pytest.mark.parametrize('field',['pending_included','usage_basis','scope','coverage_reviewed','approval'])
def test_s13_16_rqs_requires_explicit_reviewed_scope(field):
    evidence=rqs(); evidence.pop(field)
    with pytest.raises(InputError): checked(evidence,'rqs')


def test_s13_16_rqs_cannot_carry_controller_policy_or_unknown_fields():
    evidence=rqs(); evidence['controller_admission_policy']='conservative_all_active_v1'
    with pytest.raises(InputError): checked(evidence,'rqs')


@pytest.mark.parametrize('state',sorted(ACTIVE))
@pytest.mark.parametrize('slots,allowed',[(288,True),(289,False)])
def test_s13_11_controller_counts_all_active_states_at_boundary(state,slots,allowed):
    snap=observed(state,slots)
    if allowed:
        decision=check_admission(snap,[],profile(),now=100)
        assert (decision['S_seen'],decision['S_unseen'],decision['S_requested'])==(288,0,32)
        assert decision['S_requested']==decision['requested']
        assert decision['controller_admission_policy']=='conservative_all_active_v1'
    else:
        with pytest.raises(InputError) as exc: check_admission(snap,[],profile(),now=100)
        assert exc.value.code=='QUOTA_EXCEEDED'


@pytest.mark.parametrize('state',['SUBMIT_PENDING','DISPATCH_ARMED','SUBMISSION_UNCERTAIN','SUBMITTED'])
@pytest.mark.parametrize('slots,allowed',[(256,True),(257,False)])
def test_s13_12_unseen_reservations_remain_in_controller_budget(state,slots,allowed):
    p=profile()
    # Isolate slot arithmetic; the production profile still fixes the pilot cap to one.
    p['max_outstanding_controller_runs']=2
    row=dict(intent_id='previous',state=state,token='a'*32,slots=32,terminal_observed=0)
    candidate=dict(intent_id='candidate',state='SUBMIT_PENDING',token='b'*32,slots=32,terminal_observed=0)
    if allowed:
        decision=check_admission(observed('hqw',slots),[row,candidate],p,'candidate',100)
        assert (decision['S_seen'],decision['S_unseen'],decision['S_requested'])==(256,32,32)
    else:
        with pytest.raises(InputError) as exc:
            check_admission(observed('Eqw',slots),[row,candidate],p,'candidate',100)
        assert exc.value.code=='QUOTA_EXCEEDED'


@pytest.mark.parametrize('policy',[None,'running_only','unknown'])
def test_s13_11_admission_requires_explicit_conservative_policy(policy):
    p=profile(); p['controller_admission_policy']=policy
    with pytest.raises(InputError) as exc: check_admission(observed('qw',1),[],p,now=100)
    assert exc.value.code=='ADMISSION_POLICY_UNVERIFIED'


def test_s13_16_public_drafts_are_unapproved_and_live_disabled():
    root=Path('schemas/submission_v1/examples')
    config=loads((root/'config.draft.json').read_bytes())
    assert config['profile']['live_enabled'] is False
    assert config['profile']['controller_admission_policy']=='conservative_all_active_v1'
    assert config['profile']['scheduler_rqs_evidence'] is None
    draft=loads((root/'rqs.draft.json').read_bytes())
    assert draft['schema_version']==3
    assert draft['approval']==dict(reviewer=None,approved_at=None,note=None)
    assert draft['pending_included'] is None and draft['coverage_reviewed'] is None
    with pytest.raises(InputError): checked(draft,'rqs')


@pytest.mark.parametrize('kind',['rqs','profile','config'])
def test_s13_16_published_and_packaged_contracts_match(kind):
    assert (Path('schemas/submission_v1')/(kind+'.json')).read_bytes()==(
        Path('src/ai_chem_input/submission/schemas')/(kind+'.json')).read_bytes()
