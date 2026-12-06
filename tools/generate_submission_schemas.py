"""Additive submission-only schemas. Does not regenerate Step 1-2 contracts."""
from copy import deepcopy
import json
from pathlib import Path
S={'type':'string','minLength':1}; B={'type':'boolean'}; I={'type':'integer','minimum':1}
ID=dict(S,pattern=r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'); H=dict(S,pattern=r'^[0-9a-f]{64}$'); P=dict(S,pattern=r'^/[^\r\n]*$')
def obj(**p): return dict(type='object',properties=p,required=list(p),additionalProperties=False)
def arr(s,n=0): return dict(type='array',items=s,minItems=n,maxItems=1000)
def enum(*v): return dict(S,enum=list(v))
def null(s): return {'anyOf':[s,{'type':'null'}]}
def mapping(s): return dict(type='object',additionalProperties=s)
ref=obj(id=ID,revision=I); pin=obj(path=P,sha256=H)
approval=obj(reviewer=ID,approved_at=S,note=S)
roots=obj(source=arr(P,1),protected=arr(P,1),output=P,registry=P,state=P,lock=P)
request=obj(schema_version={'const':1},request_id=ID,calculation_id=ID,stage_id=ID,bundle_ref=ID,expected_manifest_sha256=H,submission_profile=ref)
env=obj(SGE_ROOT=P,SGE_CELL=ID,PATH=P,HOME=P)
# Ports are explicit optional typed values; no general environment/extra-args map.
for name in ('SGE_QMASTER_PORT','SGE_EXECD_PORT'): env['properties'][name]=dict(S,pattern=r'^[0-9]{1,5}$')
profile=obj(schema_version={'const':1},id=ID,revision=I,approval=approval,cluster_id=ID,cluster_epoch=ID,state_epoch=H,
 expected_owner=obj(uid={'type':'integer','minimum':0},name=ID),qmaster_aliases=arr(dict(S,pattern=r'^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$'),1),cluster_timezone=enum('UTC','Asia/Seoul'),
 qsub_path=P,qstat_path=P,qacct_path=P,dialect={'const':'sge_xml_v1'},sge_client_env=env,
 queue={'const':'all.q'},pe={'const':'mpi_32'},slots={'const':32},user_quota_slots={'const':320},
 scheduler_rqs_evidence=null(pin),dialect_evidence=null(pin),effective_execution_evidence=null(pin),live_authorization=null(pin),
 queue_pending_policy=enum('single_job_pilot','unknown'),max_outstanding_controller_runs={'const':1},live_enabled=B,
 snapshot_max_age_seconds={'type':'integer','minimum':1,'maximum':5},qsub_timeout_seconds={'type':'integer','minimum':1,'maximum':15},query_timeout_seconds={'type':'integer','minimum':1,'maximum':5},
 reconcile_grace_seconds=I,reconcile_max_observations=I,worker_budget_seconds={'type':'integer','minimum':20,'maximum':300},max_new_submissions={'const':1},max_queries={'type':'integer','minimum':1,'maximum':1000},paused=B,paused_restore=B,roots=roots)
# Only the job's ordered PATH may be exported from a reviewed profile.
path_component=dict(S,pattern=r'^/(?:[A-Za-z0-9_+.-]+/)*[A-Za-z0-9_+.-]+$')
profile['properties']['job_path']=dict(type='array',items=path_component,minItems=1,maxItems=64)
profile['properties']['site_options']=obj(project=null(ID),account=null(ID),walltime=null(dict(S,pattern=r'^[0-9]{1,4}:[0-5][0-9]:[0-5][0-9]$')))
# Optional only so immutable legacy profiles remain readable for recovery.
# New dispatch requires this exact controller policy in live_gates/admission.
profile['properties']['controller_admission_policy']={'const':'conservative_all_active_v1'}
profile['properties']['live_enabled']['default']=False
profile['required'].remove('live_enabled')  # Loader default is false, never true.
# Missing in historical profiles; do not normalize or change their identity.
profile['properties']['advance_reservation_policy']={'const':'disabled','default':'disabled'}
# Opt-in node boundary. Changing either pin changes the submission profile.
boundary_pin = obj(path=path_component, sha256=H)
profile['properties']['controlled_boundary'] = obj(entry=boundary_pin, policy=boundary_pin)
boundary_policy = obj(
    schema_version={'const':1}, mode={'const':'single_node_d_hold_v1'}, host=ID, uid=I,
    cluster_root=path_component, cell=ID, arch=ID, active_jobs=path_component,
    spool_uid={'type':'integer','minimum':0}, cwd=path_component, manifest_sha256=H,
    script_sha256=H, job_path=arr(path_component,1), library_path=arr(path_component,1),
    fixed_environment=mapping({'type':'string'}), executables=obj(mpirun=boundary_pin, qrsh=boundary_pin,
        ssh=null(boundary_pin), rsh=null(boundary_pin), orted=boundary_pin, vasp_ncl=boundary_pin),
    loader=boundary_pin, dependencies=obj(mpirun=mapping(boundary_pin), vasp_ncl=mapping(boundary_pin),
                                          orted=mapping(boundary_pin), qrsh=mapping(boundary_pin)))
# Omitted mode retains the original strict direct-entry contract.
profile['properties']['controlled_boundary']['properties']['mode'] = {'const':'single_user_handoff_v1'}
handoff_policy = deepcopy(boundary_policy)
handoff_fields = handoff_policy['properties']
handoff_fields['mode'] = {'const':'single_user_handoff_v1'}
handoff_fields.update(python=boundary_pin, source_root=path_component, log_dir=path_component, shell=boundary_pin,
    bootstrap_files=arr(boundary_pin,1), preload=null(obj(library=boundary_pin, config=boundary_pin, cache=boundary_pin,
    maps=boundary_pin, accounting=boundary_pin, capture=boundary_pin)))
for role in ('shell', 'wrapper_shell'):
    handoff_fields['executables']['properties'][role] = boundary_pin
    handoff_fields['executables']['required'].append(role)
    handoff_fields['dependencies']['properties'][role] = mapping(boundary_pin)
    handoff_fields['dependencies']['required'].append(role)
handoff_fields['dependencies']['properties']['ssh'] = null(mapping(boundary_pin))
handoff_fields['dependencies']['required'].append('ssh')
handoff_policy['required'] = list(handoff_fields)
# A field measurement cannot be referenced by either Controller policy contract.
field_policy = deepcopy(handoff_policy)
ff = field_policy['properties']
ff.update(mode={'const':'node134_rehearsal_v1'}, host={'const':'node134'}, preload={'type':'null'},
          script_sha256={'const':'e9c275951b7db44c6050ed4a1d0ddb49235ea1cb8af1a37211901f3f2d23cae5'},
          cache_sha256=H, library_path=arr(path_component),
          executables=obj(shell=boundary_pin, rsh=boundary_pin, wrapper_shell=boundary_pin),
          dependencies=obj(shell=mapping(boundary_pin)))
field_policy['required'] = list(ff)
field_site = obj(python=boundary_pin, library_path=arr(path_component), spool_uid={'type':'integer','minimum':0},
                 cache_sha256=H, wrapper_sha256=H, accounting=boundary_pin, config=boundary_pin,
                 pe_hostfile=boundary_pin)
config=obj(schema_version={'const':1},profile=profile,bundle_refs=mapping(P))
# Preview accepts only an explicitly offline profile awaiting its entire review.
draft_config = deepcopy(config)
draft_profile = draft_config['properties']['profile']
draft_profile['properties']['approval'] = obj(**{k: {'type': 'null'} for k in approval['properties']})
draft_profile['properties']['live_enabled'] = {'const': False}
draft_profile['required'].append('live_enabled')

preview_check = enum('PASS', 'FAIL', 'NOT_CHECKED')
preview_result = obj(
    schema_version={'const': 1}, operation={'const': 'preview'},
    state=enum('DRAFT_PREVIEW_VALID', 'DRAFT_PREVIEW_INVALID'),
    approval_status={'const': 'PENDING'}, dispatch_allowed={'const': False},
    draft_schema=preview_check, request_schema=preview_check, profile_reference=preview_check,
    bundle_verification=preview_check, execution_analysis=enum('COMPLETE', 'FAIL', 'NOT_CHECKED'),
    execution_changes=null(arr(ID)), execution_blockers=null(arr(ID)),
    issues=arr(obj(check=enum('draft_schema', 'request_schema', 'profile_reference',
                              'bundle_verification', 'execution_analysis'), code=ID, field=null(S))))
proof_base=dict(schema_version={'const':1},cluster_id=ID,cluster_epoch=ID,owner=ID,approval=approval)
# RQS evidence has its own version, independent of config/profile/DB v1.
# Native OGE quotas constrain scheduler running-slot allocation, not qsub intake.
rqs=obj(**dict(proof_base,schema_version={'const':3},kind={'const':'rqs'},
 scheduler={'const':'OGE'},scheduler_version={'const':'6.2u7'},resource={'const':'slots'},
 source_records=obj(rule_listing=pin),scope={'const':'per_user_non_ar_cluster_wide'},enforcement={'const':'hard'},
 usage_basis={'const':'running_slots'},hard_cap={'const':320},pending_included={'const':False},
 enabled={'const':True},coverage_reviewed={'const':True}))
# Unfiltered rules need no queue inventory. Validation requires this separate
# pin when the rule derives cluster-wide coverage from a literal queue selector.
rqs['properties']['source_records']['properties']['queue_listing']=pin
dialect=obj(**dict(proof_base,schema_version={'const':2},source_records=obj(detail=pin,accounting=pin,capability_review=pin),
 ar_detail_policy=enum('explicit_only','verified_omission_means_non_ar'),kind={'const':'dialect'},dialect={'const':'sge_xml_v1'},client_version=S,job_name_max_length={'type':'integer','minimum':35,'maximum':1024},all_active_states={'const':True},requested_upper_slots={'const':True},full_name_accounting={'const':True},cli_clear_supported={'const':True},client_paths_sha256=H,qmaster_aliases=arr(dict(S,pattern=r'^[A-Za-z0-9][A-Za-z0-9.-]{0,252}$'),1)))
# Historical contract for querying already fenced jobs under their pinned profile.
dialect_v1=dict(dialect,properties=dict(dialect['properties']))
dialect_v1['properties']['schema_version']={'const':1}
for key in ('source_records','ar_detail_policy'):
    del dialect_v1['properties'][key]
dialect_v1['required']=list(dialect_v1['properties'])
# Required for new admission proofs. Historical v2 pins remain usable for
# reconciliation and null-capability drafts retain their original records.
dialect['properties']['source_records']['properties']['admission_capture'] = pin
# Optional reviewer observations, independent of submission authorization.
dialect['properties']['ar_capabilities']=null(obj(
 qrstat=enum('available','unavailable','unknown'),qrstat_exit_code=null(dict(type='integer')),
 visible_reservations=null(dict(type='integer',minimum=0)),
 qrsub=enum('available','unavailable','unknown')))
effective=obj(**dict(proof_base,schema_version={'const':2},source_records=obj(baseline_environment=pin,candidate_environment=pin,execution_review=pin),
 effective_non_ar={'const':True},kind={'const':'effective_execution'},script_sha256=H,command_policy_sha256=H,client_env_sha256=H,
 defaults_reviewed={'const':True},local_precedence_pilot={'const':True},runtime_environment_equivalent={'const':True},approved_changes=arr(enum('job_path_exported','export_all_removed','node_selection_removed','queue_overridden','name_overridden','shell_overridden','cwd_overridden','rerun_overridden','stdout_overridden','join_overridden')),evidence_digest=H))
authorization=obj(**dict(proof_base,kind={'const':'live_authorization'},mode={'const':'single_job_pilot'},profile_sha256=H))
result=obj(schema_version={'const':1},operation=S,request_id=null(ID),calculation_id=null(ID),calculation_key=null(H),stage_id=null(ID),intent_id=null(ID),run_instance_id=null(S),state=S,committed=B,dispatched_this_call=B,dispatch_allowed=B,scheduler_job_id=null(dict(S,pattern=r'^[1-9][0-9]*$')),live_admission=S,issue_codes=arr(ID),review_required=B)
result['properties']['planned_argv']=arr(S); result['properties']['execution_blockers']=arr(ID); result['properties']['execution_changes']=arr(ID)
stream=obj(size_bytes={'type':'integer','minimum':0,'maximum':1048576},sha256=H)
receipt=obj(schema_version={'const':1},intent_id=ID,run_instance_id=S,token=dict(S,pattern=r'^[0-9a-f]{32}$'),cluster_id=ID,cluster_epoch=ID,owner=ID,request_digest=H,intent_sha256=H,command_digest=H,cwd_digest=H,manifest_sha256=H,
 started_at=dict(S,pattern=r'^[0-9]+(?:\.[0-9]+)?$'),finished_at=dict(S,pattern=r'^[0-9]+(?:\.[0-9]+)?$'),spawn_status=enum('SPAWN_FAILED','PROCESS_STARTED','SPAWN_UNKNOWN'),returncode=null({'type':'integer'}),signal=null(I),timed_out=B,output_overflow=B,stdout=stream,stderr=stream,parsed_job_id=null(dict(S,pattern=r'^[1-9][0-9]*$')))
catalog=dict(field_site=field_site,field_policy=field_policy,handoff_policy=handoff_policy,boundary_policy=boundary_policy,draft_config=draft_config,preview_result=preview_result,dispatch_result=receipt,request=request,profile=profile,config=config,rqs=rqs,dialect=dialect,dialect_recovery_v1=dialect_v1,effective_execution=effective,live_authorization=authorization,result=result)
diagnostic_files = ('run.sh', 'provenance/observe_field.sh', 'provenance/observe_field.py',
                    'provenance/observer_v2.py', 'provenance/python.path')
diag_header = dict(schema_version={'const':2}, mode={'const':'node134_script_diagnostic_v2'})
catalog['field_diagnostic_manifest'] = obj(**diag_header, files=obj(**dict.fromkeys(diagnostic_files, H)),
                                           python=boundary_pin)
diag_env = obj(**dict.fromkeys(('BASH_ENV', 'JOB_SCRIPT', 'AI_CHEM_FIELD_PY'),
                               enum('ABSENT', 'MATCH', 'DIFFERENT')))
observed_env = {'anyOf':[diag_env, obj()]}
verified = enum('VERIFIED', 'UNVERIFIED')
status_code = null({'type':'integer','minimum':0,'maximum':255})
catalog['field_diagnostic_result'] = obj(**diag_header, job=dict(S,pattern=r'^[1-9][0-9]*$'),
    token=dict(S,pattern=r'^[0-9a-f]{32}$'), manifest_sha256=H, scheduler_identity=verified,
    allocation=verified, observer=enum('VERIFIED','UNVERIFIED','FAILED'), observer_exit=status_code,
    shell_environment=observed_env, exec_environment=observed_env,
    startup_hook=enum('UNKNOWN','UNOBSERVED','EXECUTED'), startup_condition=enum('UNKNOWN','MATCH','NO_MATCH'),
    terminal_marker=status_code, shell_exit=status_code, accounting_exit=status_code, accounting_failed=status_code,
    exit_comparison=enum('UNKNOWN','MISMATCH','AGREES'), scientific_gate={'const':'PENDING'}, issues=arr(ID))
wait_mode = {'const':'node134_direct_wait_v3'}
wait_policy = deepcopy(field_policy)
wait_policy['properties'].update(mode=wait_mode, script_sha256={'const':'28a0da2463b6da0a4861411f4e94e7b36903cbce7b481d7f22a70db6ce264a23'},
                                reference_review_sha256=H)
wait_policy['required'].append('reference_review_sha256')
catalog['field_wait_policy'] = wait_policy
wait_identity = dict(schema_version={'const':3},rehearsal=wait_mode,job=dict(S,pattern=r'^[1-9][0-9]*$'),
                     token=dict(S,pattern=r'^[0-9a-f]{32}$'),manifest_sha256=H,policy_sha256=H,entry_sha256=H)
catalog['field_wait_receipt'] = obj(**wait_identity,measurement_sha256=H,allocation_sha256=dict(arr(H,3),maxItems=3),
    supervisor_pid=I,child_pid={'type':'integer','minimum':0},kind=enum('exited','signaled','supervisor_failure'),
    wait_status={'type':'integer','minimum':-1,'maximum':65535},value={'type':'integer','minimum':-1,'maximum':255})
catalog['field_site_exit_review'] = obj(schema_version={'const':3},kind={'const':'ordinary_script_exit_review'},
    cluster_id=ID,cluster_epoch=ID,owner=S,site_sha256=H,host={'const':'node134'},queue={'const':'all.q'},
    pe={'const':'mpi_32'},slots={'const':32},scheduler={'const':'OGE 6.2u7'},script_job={'const':'39612'},
    diagnostic_job={'const':'39639'},script_fence_sha256=H,diagnostic_fence_sha256=H,
    collection_index_sha256=H,result_sha256=H,joined_sha256=H,accounting_sha256=H,
    startup_operand={'type':'null'},startup_condition={'const':'NO_MATCH'},payload_job_script={'const':'MATCH'},
    shell_exit={'const':73},accounting_exit={'const':0},accounting_failed={'const':0},
    independent_exit={'type':'null'},acceptance={'const':'FAILED'},scientific_gate={'const':'PENDING'},
    finding={'const':'ordinary_script_shell_accounting_disagreement'})
wait_result = obj(schema_version={'const':3},job=wait_identity['job'],token=wait_identity['token'],fence_sha256=H,
    scheduler_identity=verified,accounting_failed=null({'type':'integer','minimum':0}),
    accounting_exit=null({'type':'integer','minimum':0}),process_exit=enum('UNMEASURED','VALIDATOR_REJECTED',
    'EXIT_ZERO','EXIT_NONZERO','SIGNALED','SUPERVISOR_FAILURE'),value=null({'type':'integer','minimum':-1,'maximum':255}),
    comparison=enum('UNKNOWN','AGREES','MISMATCH'),payload=verified,scientific_gate={'const':'PENDING'},issues=arr(ID))
wait_result['properties'].update(receipt_sha256=H,payload_operand=S,payload_job_script=null({'type':'string'}),
    startup=obj(operand=S,job_script=null({'type':'string'}),condition=enum('MATCH','NO_MATCH')))
catalog['field_wait_result'] = wait_result
for folder in (Path('schemas/submission_v1'),Path('src/ai_chem_input/submission/schemas')):
 folder.mkdir(parents=True,exist_ok=True)
 for name,value in catalog.items():
  (folder/(name+'.json')).write_text(json.dumps(dict(value,**{'$schema':'https://json-schema.org/draft/2020-12/schema'}),indent=2)+'\n')
