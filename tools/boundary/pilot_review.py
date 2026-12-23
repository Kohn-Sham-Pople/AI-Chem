"""Operator review of one already prepared node134 production command. Master only."""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import os
from pathlib import Path
import re
import sys

import open_d_site as site
import pilot_node as node
from ai_chem_input.config import loads
from ai_chem_input.errors import require, InputError
from ai_chem_input.paths import read_small, safe_path
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import preflight
from ai_chem_input.submission.models import checked
from ai_chem_input.submission.sge import command, job_path_value

TOKEN = node.PREVIOUS_TOKEN
RELEASE = node.PREVIOUS_RELEASE
PLAN = 'e6e01795b27f1e1b8c037f0acc13f3f1f8b5d6fa255b3cbdbe69842d5f6ca459'
COMMAND = '01b9597cf538c2bba35bfeb6229b2e2f3a9667bad5ce7b58e5298b317937bf5f'


def digest(value):
    return sha256(canonical(value))


def saved_plan(root, r):
    identity = node.plan_identity(r)
    require(identity['release_sha256'] == RELEASE and identity['command_digest'] == COMMAND
            and identity['token'] == TOKEN, 'PILOT_REVIEW_IDENTITY')
    for path in sorted(root.glob('plan-review-*/pilot-plan.json')):
        report = loads(read_small(path))
        if report.get('plan_sha256') != PLAN:
            continue
        review = dict(identity, reference_sha256=report['reference_sha256'], walltime=report['walltime'])
        spec = node.spec_for(r)
        require(digest(review) == PLAN and all(report[k] == v for k,v in identity.items())
                and report['proposed_argv'] == list(spec.argv) and report['cwd'] == spec.cwd
                and report['fence_state'] == 'UNARMED' and report['dispatch_allowed'] is False
                and report['plan_file'] == str(path) and report['reference_report'] == str(path.with_name('references.json')),
                'PILOT_PLAN_CHANGED')
        raw = read_small(report['reference_report'], node.LIMIT)
        require(sha256(raw) == review['reference_sha256'], 'PILOT_REFERENCE_CHANGED')
        return report, loads(raw)
    raise InputError('PILOT_PLAN_MISSING')


def resources(plan, r, report, references):
    wall = report['walltime']
    require(all(plan[k] is None for k in ('runtime_walltime','scheduler_walltime','production_wall_seconds'))
            and wall['registered_runtime'] is None and wall['registered_scheduler'] is None
            and wall['registered_match'] is False and wall['status'] == 'RESOURCE_REVIEW_REQUIRED'
            and wall['proposed_seconds'] == 3600 and r['walltime'] == '01:00:00'
            and wall['cleanup_margin_seconds'] == r['margin_seconds'] == node.MARGIN == 120
            and wall['preflight_inclusive_seconds'] == 3480, 'PILOT_DEADLINE')
    try:
        times = [Decimal(m['elapsed_seconds']) for ref in references for m in ref['matches']]
        require(all(t.is_finite() and t > 0 for t in times), 'PILOT_REFERENCE_TIME')
    except (InvalidOperation, TypeError, ValueError):
        raise InputError('PILOT_REFERENCE_TIME') from None
    # Reserve the entire preflight allowance even for a known reference.
    require(not times or max(times) + 225 < 3480, 'PILOT_INSUFFICIENT_WALLTIME')
    return dict(kind='bounded_experiment_v1', scheduler_seconds=3600, supervisor_seconds=3480,
                cleanup_seconds=120, preflight_max_seconds=225, sufficiency='UNVERIFIED',
                worst_reference_seconds=str(max(times)) if times else None,
                reported_queue_limits=dict(s_rt='312:00:00', h_rt='336:00:00', s_cpu='INFINITY', h_cpu='INFINITY'))


def proposed_profile(profile, plan, r):
    require(not profile['live_enabled'] and not profile['paused'] and not profile['paused_restore']
            and 'controlled_boundary' not in profile and profile['queue_pending_policy'] == 'single_job_pilot'
            and profile.get('advance_reservation_policy','disabled') == 'disabled'
            and not any(profile.get('site_options',{}).get(k) for k in ('account','project'))
            and profile['job_path'] == r['job_path'] and r['role_paths'] == site.role_paths()
            and profile['scheduler_rqs_evidence']['sha256'] == r['rqs_sha256']
            and profile['dialect_evidence']['sha256'] == r['dialect_sha256'], 'PILOT_LIVE_PROFILE')
    ref = plan['request']['submission_profile']
    # Only an in-memory template. Approval and both evidence pins are mandatory at dispatch.
    p = dict(profile, id=ref['id'], revision=ref['revision'], live_enabled=True,
             site_options=dict(account=None, project=None, walltime=r['walltime']),
             approval=None, effective_execution_evidence=None, live_authorization=None)
    preflight.check_profile_reference(plan['request'], p)
    return p


def execution(bundle, p, r):
    spec = node.spec_for(r)
    require(command(p,'qsub',bundle.path,spec.argv[1:]) == spec and p['site_options']['walltime'] == r['walltime']
            and (p['queue'],p['pe'],p['slots'],p['user_quota_slots']) == ('all.q','mpi_32',32,320)
            and p['job_path'] == r['job_path'] and r['fixed_environment']['SHELL'] == '/bin/csh',
            'PILOT_COMMAND_PROFILE')
    manifest = loads(bundle.manifest_json)
    require(manifest['run_script']['mode'] == 'preserve_source' and manifest['run_script']['byte_identical'] is True
            and manifest['run_script']['source_sha256'] == site.SCRIPT,'PILOT_SCRIPT_POLICY')
    site.reviewed_script(site.checked_bytes(Path(bundle.path)/'run.sh',site.SCRIPT))
    analysis = preflight.analyze_script(bundle,p)
    require(not analysis['blockers'] and analysis['script_sha256'] == site.SCRIPT
            and ['-V'] in analysis['directives'] and '-V' not in spec.argv,'PILOT_SCRIPT_POLICY')
    # The standard command digest describes script mode. Bind the actual binary command instead.
    roles = site.role_paths()
    return dict(kind='direct_entry_v'+str(r['version']), script_sha256=site.SCRIPT, directives=analysis['directives'],
                changes=sorted(set(analysis['changes']) | {'binary_direct_entry','explicit_bash','node134_only',
                    'joined_output_destination','non_rerunnable','explicit_walltime','role_library_environments',
                    'explicit_token_manifest_cell','scheduler_defaults_cleared'}),
                argv=list(spec.argv), cwd=spec.cwd, command_digest=node.command_digest(spec),
                client_env_sha256=analysis['client_env_sha256'], job_path=job_path_value(p),
                entry_path='/tmp/$JOB_ID.1.all.q:'+job_path_value(p), entry_shell_variable='/bin/csh',
                fixed_environment_sha256=digest(r['fixed_environment']),
                library_paths=dict(bash=roles['bash'], launcher=roles['launcher'], vasp=roles['witness']),
                bash=['/bin/bash','./run.sh'], launcher=[site.MPI,'-np','32','-machinefile','$TMPDIR/machines',site.VASP],
                original_script_byte_identical=True, original_launcher_and_vasp_unchanged=True,
                invocation='-b y -shell n, static supervisor then explicit Bash',
                entry=r['entry'], job_name='ac_'+r['token'], joined_output=str(node.release_root(r)/'joined.log'),
                allocation='all.q@node134 mpi_32 32 non-AR', rerunnable=False, export_all=False,
                ordinary_equivalence='UNVERIFIED', history={
                    '39330/39331':'Full PATH differed by the job TMPDIR prefix. Validate the full ordered direct PATH.',
                    '39682':'Bash exit 73, accounting 0, supervisor exit unobserved. Require independent waits.',
                    '40051':'32-rank witness failure propagation and signal cleanup only. VASP execution unverified.'})


def proposal(profile, plan, bundle, r, report, refs, additional):
    p = proposed_profile(profile,plan,r)
    return dict(version=1, kind='open_d_single_pilot', identity=node.plan_identity(r), plan_sha256=PLAN,
                candidate_sha256=site.CANDIDATE, request_sha256=r['request_sha256'],
                controller_sha256=digest(profile), profile_template=p, profile_template_sha256=digest(p),
                effective_execution=execution(bundle,p,r), resource_policy=resources(plan,r,report,[refs,additional]),
                reference_sha256=report['reference_sha256'], additional_references=additional,
                reference_comparison='UNRESOLVED', tolerances=None, approval=None, **site.STRICT)


def confirm(operation, args, *, retry=False, recovery=False):
    if retry:
        require(re.fullmatch('[a-f0-9]{64}',args.plan_sha256 or '') and
                re.fullmatch('[a-f0-9]{32}',args.token or '') and args.token != TOKEN,'PILOT_CONFIRMATION')
    else:
        require(args.plan_sha256 == PLAN and args.token == TOKEN,'PILOT_CONFIRMATION')
    require(re.fullmatch('[a-f0-9]{64}',args.proposal_sha256 or ''),'PILOT_CONFIRMATION')
    require(sys.stdin.isatty() and sys.stdout.isatty(), 'PILOT_OPERATOR_TERMINAL')
    verb = 'APPROVE EXECUTION AND 3600s RESOURCE AND ONE LIVE PILOT' if operation == 'approve' else 'SUBMIT ONE VASP PILOT'
    if retry:
        verb = ('APPROVE ONE RETRY AFTER 40052 WITH 172800s BUDGET' if operation == 'approve'
                else 'SUBMIT ONE VASP RETRY AFTER 40052')
    if recovery:
        verb = verb.replace('40052','40058')
    phrase = verb+' '+args.proposal_sha256
    require(input('Type exactly "'+phrase+'" to continue\n') == phrase,'PILOT_CONFIRMATION')
    if operation == 'approve':
        note = input('Record your execution and budget review, including runtime uncertainty: ').strip()
        require(note,'PILOT_REVIEW_NOTE')
        return note


def records(directory, proposal, approval):
    """Chain the two decisions into the standard single-job live authorization."""
    p = proposal['profile_template']
    require(approval['reviewer'] == p['expected_owner']['name'] and approval['note'].strip(),'PILOT_OPERATOR')
    recovery = proposal['kind']=='open_d_recovery_40058'
    retry = recovery or proposal['kind'] == 'open_d_retry_40052'
    if recovery:
        identity = proposal['identity']
        require(proposal['predecessor_job']=='40058' and proposal['predecessor_token']==node.V8_TOKEN
                and proposal['predecessor_release']==node.V8_RELEASE and identity['token']!=node.V8_TOKEN
                and proposal['effective_execution']['kind']=='direct_entry_v9'
                and all(re.fullmatch('[a-f0-9]{64}',identity[k]) for k in
                        ('inventory_sha256','scientific_review_sha256'))
                and directory.parent==node.ROOT.with_name('open-d-pilot-after-40058'),'PILOT_V9_APPROVAL')
    if retry:
        require(proposal['resource_policy'] == node.retry_budget() and proposal['identity']['token'] != TOKEN
                and proposal['identity']['predecessor_sha256'] == proposal['predecessor_sha256'],
                'PILOT_RETRY_APPROVAL')
    kind = 'open_d_retry_40052_approval_v1' if retry else 'open_d_direct_approval_v1'
    if recovery:
        kind = 'open_d_recovery_40058_approval_v1'
    decision = dict(kind=kind, approval=approval, proposal_sha256=digest(proposal),
                    approved_execution_sha256=digest(proposal['effective_execution']),
                    approved_resource_sha256=digest(proposal['resource_policy']),
                    plan_sha256=proposal['plan_sha256'] if retry else PLAN, identity=proposal['identity'], profile_template_sha256=digest(p))
    pin = dict(path=str(directory/'decision.json'),sha256=digest(decision))
    live = dict(p,approval=approval,effective_execution_evidence=pin)
    auth = dict(schema_version=1, kind='live_authorization', mode='single_job_pilot',
                owner=approval['reviewer'], approval=approval, cluster_id=live['cluster_id'],
                cluster_epoch=live['cluster_epoch'], profile_sha256=preflight.profile_authorization_hash(live))
    checked(auth,'live_authorization')
    live['live_authorization'] = dict(path=str(directory/'live-authorization.json'),sha256=digest(auth))
    checked(live,'profile')
    return decision,auth,live


def approve(directory, proposal, note, save):
    require(note and note.strip(), 'PILOT_REVIEW_NOTE')
    approval = dict(reviewer=proposal['profile_template']['expected_owner']['name'],
                    approved_at=datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), note=note)
    decision,auth,live = records(directory,proposal,approval)
    require(not any(os.path.lexists(directory/name) for name in ('decision.json','live-authorization.json')),
            'PILOT_APPROVAL_EXISTS')
    save(directory/'decision.json',canonical(decision))
    save(directory/'live-authorization.json',canonical(auth))
    return dict(proposal_sha256=digest(proposal), live_profile_sha256=digest(live),
                live_authorization_sha256=digest(auth), submitted=False, **site.STRICT)


def authorized(directory, proposal):
    decision = loads(read_small(safe_path(directory/'decision.json')))
    require(isinstance(decision,dict) and isinstance(decision.get('approval'),dict),'PILOT_APPROVAL_CHANGED')
    expected,auth,p = records(directory,proposal,decision['approval'])
    require(read_small(directory/'decision.json') == canonical(expected)
            and read_small(directory/'live-authorization.json') == canonical(auth),'PILOT_APPROVAL_CHANGED')
    preflight.validate_config_settings(p)
    preflight.verify_live_authorization(p)
    return p
