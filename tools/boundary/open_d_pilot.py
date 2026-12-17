"""Master-only open_d production preparation and offline collection. No submit CLI."""
import argparse
import json
import os
from pathlib import Path
import sys
import subprocess
import time
import uuid
from types import SimpleNamespace

import field_diagnostic as diag
import field_rehearsal as f
import mpi_integrity as integrity
import mpi_node_runtime as runtime
import mpi_release as mpi
import mpi_supervisor as supervisor
import open_d_site as site
import open_d_termination as science
import pilot_node as node
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import fsync_dir, inspect, private_dir, read_small, safe_path
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import boundary, field, preflight
from ai_chem_input.submission.identity import derive_bundle_key, derive_calculation_key

ROOT = node.ROOT
LEG = field.PILOT_LEG
PREVIOUS = (mpi.LEG,mpi.RECOVERY_LEG,mpi.CWD_RECOVERY_LEG,mpi.RUNTIME_RECOVERY_LEG,
            mpi.SEARCH_RECOVERY_LEG,mpi.RANK_RECOVERY_LEG)


def immutable(path,value):
    raw = canonical(value)
    if not os.path.lexists(path):
        f.save(path,raw)
    require(read_small(path,node.LIMIT) == raw,'PILOT_CHANGED',str(path))
    return sha256(raw)


def case_review(summary,traces):
    require(summary['job'] == node.JOB and summary['token'] == node.TOKEN
            and summary['historical_39682'] == 'ACCOUNTING_DISAGREEMENT'
            and summary['supervisor_exit'] == 'NOT_INDEPENDENTLY_OBSERVED','PILOT_MPI_ID')
    for case,code,count in [('rank-failure',73,0),('signal',0,32)]:
        row = summary['results'][case]
        require(row['launcher_exit'] == row['bash_boundary_exit'] == code and
                row['term_deliveries'] == count and traces[case]['cleanup'] == 'REAPED','PILOT_MPI_CASE',case)
    require(sum(len(t['waits']) for t in traces.values()) == 134,'PILOT_MPI_WAITS')


def close_mpi(profile,audit,history):
    """Read archived v6 artifacts in place. Write all fresh queries in the pilot audit."""
    old = mpi.RANK_RECOVERY_ROOT
    release = loads(site.checked_bytes(old/'mpi-release.json',node.RELEASE))
    require(release['token'] == node.TOKEN and release['version'] == 6 and
            release['leg'] == mpi.RANK_RECOVERY_LEG and release['scratch_cwd'] == str(old)
            and release['candidate_sha256'] == site.CANDIDATE,'PILOT_MPI_RELEASE')
    integrity.mpi_only(release)
    for name,digest in release['python_pins'].items():
        if old in Path(name).parents:
            site.checked_bytes(name,digest)
    boundary.verify_pin(release['entry'],owners=(0,1078))
    integrity.verify_witness(release)
    for case,body in site.diagnostic_bodies(old/'bin/mpi-witness').items():
        site.checked_bytes(old/(case+'.bash'),sha256(body.encode()))
    fences = [field.fence_path(profile,leg) for leg in PREVIOUS]
    hashes = {path.name:inspect(path)['sha256'] for path in fences}
    args = SimpleNamespace(operation='plan-rank-recovery')
    for path,key in zip(fences,('prior','cwd','runtime','search','rank')):
        setattr(args,'confirm_'+key+'_fence',hashes[path.name])
    terminal,context = mpi.recovery_context(profile,args,history,audit)
    spec = mpi.spec_for(profile,release,recovery=context)
    scope = dict(job=node.JOB,entry=list(spec.argv[-3:]))
    site.bound_fence(release,node.TOKEN,scope)
    require(read_small(old/(release['leg']+'.id')) == node.JOB.encode(),'PILOT_MPI_JOB')
    fresh = private_dir(audit/'job-40051')
    summary = mpi.collect(profile,release,spec,audit=fresh)
    archived = sorted(path for path in old.glob('collection-*/summary.json') if read_small(path) == canonical(summary))
    require(archived,'PILOT_MPI_COLLECTION')
    archived_scheduler = {name+'.'+suffix:inspect(archived[0].parent/(name+'.'+suffix))['sha256']
                          for name in ('qacct','active','detail') for suffix in ('stdout','stderr','json')}
    scheduler = science.scheduler_record(archived[0].parent,dict(job=node.JOB,token=node.TOKEN,
        owner=profile['expected_owner']['name'],query_sha256=archived_scheduler))
    require(scheduler['terminal'] and scheduler['failed'] == scheduler['exit_status'] == 0,'PILOT_MPI_ACCOUNTING')
    traces = {case:loads(read_small(old/(case+'.wait.json'),node.LIMIT)) for case in summary['results']}
    case_review(summary,traces)
    result = loads(read_small(old/'mpi-result.json'))
    report = loads(read_small(old/'node-runtime.json',node.LIMIT))
    require(len(report['runtime_files']) == 73 and len(list((old/'rank-evidence').iterdir())) == 64,
            'PILOT_MPI_EVIDENCE')
    pins = {v['path']:v['sha256'] for v in report['runtime_files'].values()}
    hashes.update({field.fence_path(profile,leg).name:inspect(field.fence_path(profile,leg))['sha256']
                   for leg in ('script',field.DIAGNOSTIC_LEG,field.BOOTSTRAP_LEG,field.RECOVERY_LEG,
                               field.PERMISSION_LEG,field.WAIT_LEG,field.ENV_LEG,field.WAIT_RECOVERY_LEG)})
    closure = dict(version=1,job=node.JOB,token=node.TOKEN,release_sha256=node.RELEASE,
                   acceptance='ACCEPTED_MPI_REHEARSAL',scope='node134 mpi_32 32 fixed witness only',
                   archived_scheduler=archived_scheduler,summary=summary,collector_sha256=sha256(canonical(summary)),collection=str(archived[0]),
                   accounting_sha256=inspect(fresh/'qacct.stdout')['sha256'],fences=hashes,
                   jobs=sorted([*terminal,node.JOB]),history_sha256=sha256(canonical(terminal)),
                   result_sha256=sha256(canonical(result)),artifacts=result['evidence'],node_pins=pins,
                   **site.STRICT)
    immutable(ROOT/'accepted-40051.json',closure)
    return closure,release


def original_inputs(profile,plan,config_path,request_path,fresh):
    config = loads(site.checked_bytes(config_path,plan['config_sha256']))
    req = preflight.load_request(request_path)
    require(req == plan['request'] and not config['profile']['live_enabled'],'PILOT_REQUEST')
    preflight.check_profile_reference(req,config['profile'])
    bundle = preflight.verify_request_bundle(req,config)
    if fresh:
        preflight.reject_used(bundle)
    p = config['profile']
    require(all(p.get(k) == profile.get(k) for k in ('expected_owner','cluster_id','cluster_epoch','state_epoch',
            'slots','user_quota_slots','qsub_path','sge_client_env')) and
            all(p['roots'][k] == profile['roots'][k] for k in ('state','lock')) and
            p.get('job_path',profile['job_path']) == profile['job_path'] and
            p.get('advance_reservation_policy','disabled') == 'disabled' and
            not any(p.get('site_options',{}).get(k) for k in ('account','project')),'PILOT_CONTROLLER_SCOPE')
    require(bundle.path == plan['cwd'] and bundle.manifest_sha256 == plan['manifest_sha256'] and
            derive_calculation_key(bundle) == plan['calculation_key'] and plan['vasp'] == site.VASP and
            plan['launcher'] == site.MPI,'PILOT_BUNDLE')
    site.reviewed_script(read_small(Path(bundle.path)/'run.sh'))
    resolved = loads(bundle.resolved_json)
    species = [b['element'] for b in resolved['material']['species_blocks']]
    return bundle,species


def verify_bootstrap(pins,policy):
    """The archived policy authenticates node pins. Only the node can remeasure them."""
    historical = {pin['path']:pin['sha256'] for pin in policy['bootstrap_files']}
    historical[policy['python']['path']] = policy['python']['sha256']
    require(historical.items() <= pins.items(),'PILOT_BOOTSTRAP_CHANGED')
    scopes = dict(node=[],shared=[])
    for path,digest in sorted(pins.items()):
        if mpi.node_system_file(path):
            require(historical.get(path) == digest,'PILOT_NODE_PIN_UNKNOWN',path)
            scopes['node'].append(path)
        else:
            boundary.verify_pin(dict(path=path,sha256=digest),owners=(0,1078))
            scopes['shared'].append(path)
    return scopes


def check_build(root,plan,policy,old,token):
    built = loads(read_small(root/'bin/build.json'))
    pins = built['python_pins']
    src = root/'bin/src'
    files = dict(mpi.sources(),**{'pilot_node.py':mpi.TOOLS/'pilot_node.py'})
    staged = {}
    for name,path in files.items():
        dest = src/name
        staged[str(dest)] = inspect(path)['sha256']
        require(staged[str(dest)] == inspect(dest)['sha256'] == pins[str(dest)],'PILOT_DEPLOYMENT',name)
    for item in src.rglob('*'):
        safe_path(item)
        require(item.is_dir() or str(item) in staged,'PILOT_DEPLOYMENT',str(item))
    python = old['runtime']['python']['path']
    require(policy['python'] == old['runtime']['python'],'PILOT_INTERPRETER')
    generated = mpi.header(root,python,pins,token,pilot_cwd=plan['cwd'])
    require(read_small(root/'bin/mpi_release.h') == generated,'PILOT_HEADER')
    scopes = verify_bootstrap(pins,policy)
    require(built['entry']['path'] == str(root/'bin/rehearsal-entry'),'PILOT_ENTRY')
    entry = boundary.verify_pin(built['entry'],owners=(0,1078))
    boundary.elf_interpreter(entry,static=True)
    expected = dict(mpi.python_pins(python,src,policy,production=True),**staged)
    require(pins.items() <= expected.items(),'PILOT_IMPORT_CHANGED')
    return built,expected,scopes


def require_unarmed(root,profile):
    require(not os.path.lexists(field.fence_path(profile,LEG)),'FIELD_ALREADY_ARMED')
    forbidden = ('joined.log','node-runtime.json',LEG+'.id')
    require(not any(p.name in forbidden or p.name.startswith(('pilot-',LEG+'.qsub.'))
                    for p in root.iterdir()),'PILOT_PRIOR_ATTEMPT')


def deployment(root,profile,plan,policy,old,token):
    # Called under the same global lock as draft reconciliation and admission.
    require_unarmed(root,profile)
    if not os.path.lexists(root/'bin'):
        require(not os.path.lexists(root/'mpi-release.json'),'PILOT_RELEASE_EXISTS')
        mpi.build(policy,old['runtime'],root,token,pilot_cwd=plan['cwd'])
    built,expected,scopes = check_build(root,plan,policy,old,token)
    if built['python_pins'] != expected:
        # Both probes may now see more imports than the original build. Compare
        # path/digest pairs, excluding staged sources from both external sets.
        legacy = mpi.python_pins(policy['python']['path'],root/'bin/src',policy)
        def external(pins):
            return {k:v for k,v in pins.items() if root/'bin/src' not in Path(k).parents}
        previous = external(built['python_pins'])
        production = external(expected)
        require(previous.items() <= legacy.items() <= production.items() and
                previous.items() < production.items() and not os.path.lexists(root/'mpi-release.json'),
                'PILOT_REBUILD_SCOPE')
        # Verify additions before moving the old build, then re-probe after rebuild.
        verify_bootstrap(production,policy)
        require_unarmed(root,profile)
        archive = root/'archive-before-pilot-imports'
        archive.mkdir(mode=0o700)
        (root/'bin').rename(archive/'bin')
        fsync_dir(archive)
        fsync_dir(root)
        mpi.build(policy,old['runtime'],root,token,pilot_cwd=plan['cwd'])
        built,rechecked,scopes = check_build(root,plan,policy,old,token)
        require(built['python_pins'] == rechecked == expected,'PILOT_IMPORT_CHANGED')
    return built,scopes


def stage(plan,profile,policy,accepted,old,draft):
    root = ROOT
    built,scopes = deployment(root,profile,plan,policy,old,draft['token'])
    immutable(root/'bootstrap-scope.json',dict(scopes,pins_sha256=sha256(canonical(built['python_pins']))))
    inv = integrity.inventory(Path(old['witness']['path']),policy,old['compiler'],production=True)
    require(inv['closures'][site.VASP].get('libmpi.so.12',{}).get('path') == site.MPI_LIB+'/libmpi.so.12.0.7',
            'PILOT_VASP_CLOSURE')
    require(inv['mca_inventory'] == old['mca_inventory'] and inv['closures'][site.MPI] == old['closures'][site.MPI]
            and all(inv['runtime_files'].get(k) == v for k,v in old['runtime_files'].items()),'PILOT_MPI_DRIFT')
    for key in ('node_history','bash_closure','runtime','job_path','fixed_environment',
                'node_cache_sha256','role_paths','client','integrity_model','historical_39682'):
        built[key] = old[key]
    release = dict(built,**inv,**draft,version=7,execution_scope='production',candidate=str(mpi.CANDIDATE),
                   draft_sha256=sha256(canonical(draft)),scratch_cwd=plan['cwd'],evidence_root=str(root),
                   cwd_metadata=site.cwd_metadata(plan['cwd']),accepted_node_pins=accepted['node_pins'],
                   walltime='01:00:00',margin_seconds=node.MARGIN,
                   rqs_sha256=profile['scheduler_rqs_evidence']['sha256'],
                   dialect_sha256=profile['dialect_evidence']['sha256'])
    runtime.historical_pins(release)
    node.inputs(release,True)
    node.spec_for(release)
    immutable(root/'mpi-release.json',release)
    return release


def budget(plan,refs):
    from decimal import Decimal
    seconds = 3600-node.MARGIN
    registered = plan['production_wall_seconds'] == 3600
    times = [Decimal(item['elapsed_seconds']) for item in refs['matches']]
    return dict(proposed_seconds=3600,registered_runtime=plan['runtime_walltime'],
                registered_scheduler=plan['scheduler_walltime'],registered_match=registered,
                cleanup_margin_seconds=node.MARGIN,preflight_inclusive_seconds=seconds,
                worst_reference_seconds=str(max(times)) if times else None,
                status='RESOURCE_REVIEW_REQUIRED' if not registered else
                'UNRESOLVED' if not times else 'INSUFFICIENT' if max(times)>=seconds else 'REVIEW_REQUIRED')


def prepare(profile,plan,bundle,refs,policy,accepted,old,audit):
    require_unarmed(ROOT,profile)
    store = f.SubmissionStore(profile)
    store.guard()
    lookup = SimpleNamespace(request_json=canonical(plan['request']),calculation_key=plan['calculation_key'],
                             bundle_key=derive_bundle_key(bundle,profile))
    require(not store.lookup(request_id=plan['request']['request_id']) and not store.find(lookup),'PILOT_DUPLICATE')
    f.proof(profile,'scheduler_rqs_evidence','rqs')
    ar = f.proof(profile,'dialect_evidence','dialect')['ar_detail_policy']
    require(profile['queue_pending_policy'] == 'single_job_pilot','PILOT_ADMISSION')
    path = ROOT/'intent.draft.json'
    token = loads(read_small(path))['token'] if os.path.lexists(path) else uuid.uuid4().hex
    require(token not in {loads(read_small(field.fence_path(profile,k)))['token'] for k in PREVIOUS},'PILOT_TOKEN')
    draft = dict(token=token,leg=LEG,fence=str(field.fence_path(profile,LEG)),
                 acceptance_sha256=sha256(canonical(accepted)),candidate_sha256=site.CANDIDATE,
                 calculation_key=plan['calculation_key'],bundle_key=lookup.bundle_key,
                 manifest_sha256=bundle.manifest_sha256,ready_sha256=inspect(Path(bundle.path)/'READY.json')['sha256'],
                 request_sha256=inspect(os.environ['PILOT_REQUEST'])['sha256'],**site.STRICT)
    immutable(path,draft)
    release = stage(plan,profile,policy,accepted,old,draft)
    spec = node.spec_for(release)
    observation = f.snapshot(profile,f.BoundedRunner(profile),spec.cwd,time.monotonic()+profile['worker_budget_seconds'],ar)
    admission = f.check_admission(observation,store.all_intents(),profile)
    identity = node.plan_identity(release)
    review = dict(identity,reference_sha256=sha256(canonical(refs)),walltime=budget(plan,refs))
    report = dict(review,plan_sha256=sha256(canonical(review)),fence_state='UNARMED',admission=admission,
                  plan_file=str(audit/'pilot-plan.json'),proposed_argv=spec.argv,cwd=spec.cwd,reference_status=refs['status'],
                  reference_report=str(audit/'references.json'),
                  historical_39682='ACCOUNTING_DISAGREEMENT',mpi_40051=accepted['acceptance'],
                  candidate_blockers=plan['execution_review']['blockers'],approval='PENDING',**site.STRICT)
    immutable(audit/'pilot-plan.json',report)
    return report


def collect(profile,r,plan,species,audit):
    job = read_small(ROOT/(LEG+'.id')).decode()
    require(job.isdecimal() and read_small(ROOT/(LEG+'.qsub.stdout')).strip() == job.encode()
            and not read_small(ROOT/(LEG+'.qsub.stderr')).strip(),'PILOT_JOB')
    diag.verify_absent(profile,audit,job,r['token'])
    acct = diag.accounting(diag.query(profile,audit,'qacct',['-j',job],'qacct'),profile,job,r['token'])
    scheduler = dict(terminal=True,failed=int(acct['failed']),exit_status=int(acct['exit_status']))
    process = dict(status='UNRESOLVED')
    trace_digest = None
    issues = []
    try:
        raw = read_small(ROOT/'pilot.wait.json',node.LIMIT)
        trace_digest = sha256(raw)
        trace = loads(raw)
        scope = trace['allocation']
        node.verify_fence(r,scope)
        require(scope['job'] == job and all(trace[k] == v for k,v in node.plan_identity(r).items()),'PILOT_TRACE')
        start = loads(read_small(ROOT/'pilot-start.json'))
        require(start.keys() == node.plan_identity(r).keys() | {'supervisor','cwd','allocation'}
                and all(trace[k] == v for k,v in start.items()),'PILOT_TRACE')
        require(trace['cleanup'] == 'REAPED','PILOT_CLEANUP')
        root_wait = [w['raw'] for w in trace['waits'] if node.key(w) == node.key(trace['root'])]
        if len(root_wait) == 1 and type(root_wait[0]) is int and 0 < root_wait[0] <= 65535:
            word = root_wait[0]
            if os.WIFEXITED(word):
                process = dict(status='EXITED',value=os.WEXITSTATUS(word),scope='Bash boundary')
            elif os.WIFSIGNALED(word):
                process = dict(status='SIGNALED',value=os.WTERMSIG(word),scope='Bash boundary')
        node.termination(trace,scope)
        result = loads(read_small(ROOT/'pilot-result.json'))
        require(not os.path.lexists(ROOT/'pilot-failure.json') and
                all(result[k] == v for k,v in start.items()) and
                result['evidence'] == {name:inspect(ROOT/name)['sha256'] for name in node.ARTIFACTS},'PILOT_EVIDENCE')
        report = loads(read_small(ROOT/'node-runtime.json',node.LIMIT))
        view = runtime.replay(r,report,scope)
        after = loads(read_small(ROOT/'pilot-after.json',node.LIMIT))
        require(all(after[k] == report[k] for k in ('runtime_files','mca','candidate_search'))
                and after['cwd'] == trace['cwd'] and trace['cwd']['metadata'] == r['cwd_metadata'],'PILOT_POST')
        supervisor.verify_trace_cwd(trace['maps']+trace['execs'],trace['cwd'])
        integrity.verify_loaded(trace['maps'],view,production=True,node_verified=trace['verified_maps'])
        process = dict(status='EXITED',value=0,scope='Bash, launcher, 32 VASP ranks and traced children')
        node.inputs(r,False)
        measures = science.science_measurements(Path(plan['cwd']),plan,species)
        require(result['outputs'] == measures['outputs'],'PILOT_OUTPUT_DRIFT')
        science.reject_fatal(read_small(ROOT/'joined.log',128*1024*1024).decode('ascii','replace'))
        immutable(audit/'scientific-measurements.json',dict(node.plan_identity(r),job=job,**measures))
    except (InputError,OSError,ValueError,KeyError,IndexError,TypeError,AttributeError) as exc:
        code = getattr(exc,'code',type(exc).__name__)
        if process['status'] == 'EXITED' and process['value'] == 0:
            issues.append(code)
        else:
            process['issue'] = code
    disposition = science.disposition(scheduler,process,issues)
    disposition.update(job=job,trace_sha256=trace_digest,identity=node.plan_identity(r),supervisor_exit='NOT_INDEPENDENTLY_OBSERVED',
                       reference_comparison='PENDING',scientific_gate='PENDING')
    immutable(audit/'termination.json',disposition)
    return disposition


def dispatch_reviewed(profile,plan,bundle,report,live_config,approved_plan,confirmed_token):
    """Internal final gate only. Caller must hold the lock through fresh reconciliation."""
    r = loads(read_small(ROOT/'mpi-release.json',node.LIMIT))
    identity = node.plan_identity(r)
    review = dict(identity,reference_sha256=report['reference_sha256'],walltime=report['walltime'])
    require(confirmed_token == r['token'] and approved_plan == report['plan_sha256'] == sha256(canonical(review))
            and report['walltime']['registered_match'] and report['walltime']['status'] != 'INSUFFICIENT'
            and not os.path.lexists(field.fence_path(profile,LEG)), 'PILOT_APPROVAL')
    live = preflight.build_submission_plan(plan['request'],live_config)
    p = loads(live.config_json)['profile']
    require(live.bundle == bundle and p['live_enabled'] and not p['paused'] and not p['paused_restore']
            and p['site_options']['walltime'] == r['walltime']
            and not any(p['site_options'].get(k) for k in ('project','account'))
            and p.get('advance_reservation_policy','disabled') == 'disabled'
            and all(p[k] == profile[k] for k in ('roots','expected_owner','cluster_id','cluster_epoch','state_epoch',
                'qsub_path','qstat_path','qacct_path','sge_client_env','job_path','slots','user_quota_slots',
                'scheduler_rqs_evidence','dialect_evidence','max_outstanding_controller_runs')),
            'PILOT_LIVE_PROFILE')
    preflight.verify_live_proofs(live,p)
    # The generic proof alone describes the standard qsub command. The retained
    # execution review must also cover this exact direct-entry plan.
    effective = f.proof(p,'effective_execution_evidence','effective_execution')
    reviewed = loads(site.checked_bytes(effective['source_records']['execution_review']['path'],
                                        effective['evidence_digest']))
    require(reviewed['pilot_plan_sha256'] == approved_plan and reviewed['command_digest'] == identity['command_digest'],
            'PILOT_REVIEW_SCOPE')
    preflight.refresh(live)
    node.inputs(r,True)
    require(inspect(os.environ['PILOT_REQUEST'])['sha256'] == r['request_sha256'],'PILOT_REQUEST')
    scope = dict(review,approved_plan_sha256=approved_plan,live_profile_sha256=live.config_sha256,
                 live_authorization_sha256=p['live_authorization']['sha256'],
                 effective_execution_sha256=p['effective_execution_evidence']['sha256'])
    # O_EXCL fence and single-use permit. Any ambiguous outcome leaves the fence armed.
    f._admit_and_dispatch_locked(ROOT,p,LEG,r['token'],node.spec_for(r),scope)


def run(operation,roots,*,authorization=None):
    require(operation in ('prepare','collect','dispatch') and
            (operation == 'dispatch') == (authorization is not None),'PILOT_OPERATION')
    profile = f.offline_profile()
    collecting = operation == 'collect'
    with global_lock(profile['roots']['lock']):
        private_dir(ROOT)
        history,audit = site.reconcile(profile,ROOT,recovery=True,cwd_recovery=True,runtime_recovery=True,
                                       search_recovery=True,rank_recovery=True,pilot=True,collect=collecting)
        draft,policy,_ = mpi.original(profile)
        require(history == draft['history'],'MPI_HISTORICAL_CHANGE')
        accepted,old = close_mpi(profile,audit,history)
        plan = site.candidate(mpi.CANDIDATE)
        bundle,species = original_inputs(profile,plan,os.environ['PILOT_CONFIG'],os.environ['PILOT_REQUEST'],not collecting)
        if collecting:
            r = loads(read_small(ROOT/'mpi-release.json',node.LIMIT))
            return collect(profile,r,plan,species,audit)
        source_roots = loads(read_small(os.environ['PILOT_CONFIG']))['profile']['roots']['source']
        refs = science.references(roots or [Path(p) for p in source_roots],plan,species)
        immutable(audit/'references.json',refs)
        report = prepare(profile,plan,bundle,refs,policy,accepted,old,audit)
        if operation == 'dispatch':
            return dispatch_reviewed(profile,plan,bundle,report,**authorization)
        return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=['prepare','collect'])
    parser.add_argument('--references',type=Path,action='append')
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.operation,args.references),sort_keys=True,indent=2))
    except (InputError,OSError,KeyError,ValueError,TypeError,subprocess.SubprocessError) as exc:
        sys.exit('STOP '+str(exc))
