"""Master-only open_d preparation, bounded operator release and collection."""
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
import pilot_review as review_policy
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


def require_unarmed(root,profile,leg=LEG):
    require(not os.path.lexists(field.fence_path(profile,leg)),'FIELD_ALREADY_ARMED')
    forbidden = ('joined.log','node-runtime.json',leg+'.id')
    require(not any(p.name in forbidden or p.name.startswith(('pilot-',leg+'.qsub.'))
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


def available(profile,plan,bundle,*,root=None,leg=LEG):
    require_unarmed(root or ROOT,profile,leg)
    store = f.SubmissionStore(profile)
    store.guard()
    lookup = SimpleNamespace(request_json=canonical(plan['request']),calculation_key=plan['calculation_key'],
                             bundle_key=derive_bundle_key(bundle,profile))
    require(not store.lookup(request_id=plan['request']['request_id']) and not store.find(lookup),'PILOT_DUPLICATE')
    return store,lookup.bundle_key


def prepare(profile,plan,bundle,refs,policy,accepted,old,audit):
    store,bundle_key = available(profile,plan,bundle)
    f.proof(profile,'scheduler_rqs_evidence','rqs')
    ar = f.proof(profile,'dialect_evidence','dialect')['ar_detail_policy']
    require(profile['queue_pending_policy'] == 'single_job_pilot','PILOT_ADMISSION')
    path = ROOT/'intent.draft.json'
    token = loads(read_small(path))['token'] if os.path.lexists(path) else uuid.uuid4().hex
    require(token not in {loads(read_small(field.fence_path(profile,k)))['token'] for k in PREVIOUS},'PILOT_TOKEN')
    draft = dict(token=token,leg=LEG,fence=str(field.fence_path(profile,LEG)),
                 acceptance_sha256=sha256(canonical(accepted)),candidate_sha256=site.CANDIDATE,
                 calculation_key=plan['calculation_key'],bundle_key=bundle_key,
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


def scheduler_checks(profile,r,audit):
    root,leg = node.release_root(r),r['leg']
    audit = private_dir(audit/'current-production')
    job = read_small(root/(leg+'.id')).decode()
    require(job.isdecimal() and read_small(root/(leg+'.qsub.stdout')).strip() == job.encode()
            and not read_small(root/(leg+'.qsub.stderr')).strip(),'PILOT_JOB')
    diag.verify_absent(profile,audit,job,r['token'])
    acct = diag.accounting(diag.query(profile,audit,'qacct',['-j',job],'qacct'),profile,job,r['token'])
    return job,acct,audit


def trace_context(r,job):
    root = node.release_root(r)
    raw = read_small(root/'pilot.wait.json',node.LIMIT)
    trace_digest = sha256(raw)
    trace = loads(raw)
    scope = trace['allocation']
    node.verify_fence(r,scope)
    require(scope['job'] == job and all(trace[k] == v for k,v in node.plan_identity(r).items()),'PILOT_TRACE')
    start = loads(read_small(root/'pilot-start.json'))
    require(start.keys() == node.plan_identity(r).keys() | {'supervisor','cwd','allocation'}
            and all(trace[k] == v for k,v in start.items()),'PILOT_TRACE')
    return trace,start,scope,trace_digest


def runtime_checks(r,trace,scope,*,report=None):
    root = node.release_root(r)
    if report is None:
        report = loads(read_small(root/'node-runtime.json',node.LIMIT))
    view = runtime.replay(r,report,scope)
    after = loads(read_small(root/'pilot-after.json',node.LIMIT))
    require(all(after[k] == report[k] for k in ('runtime_files','mca','candidate_search'))
            and after['cwd'] == trace['cwd'] and trace['cwd']['metadata'] == r['cwd_metadata'],'PILOT_POST')
    if r['version']==9:
        require(after['late_load']==report['late_load'],'PILOT_KERNEL_CHANGED')
        node.verify_samples(trace,view,report)
    supervisor.verify_trace_cwd(trace['maps']+trace['execs'],trace['cwd'])
    return view


def cleanup_summary(trace):
    """Keep forced-phase waits separate, even when all known tasks were reaped."""
    forced = trace.get('forced_cleanup')
    summary = dict(mode=trace['cleanup'],natural_waits=len(trace['waits']),forced_phase=forced)
    if forced is None:
        return summary
    summary['observation_failure'] = trace.get('observation_failure')
    expected = [node.key(trace['root'])]+[node.key(f['child']) for f in trace['forks']]
    natural = [node.key(w) for w in trace['waits']]
    initial = [node.key(w) for w in forced['initial']]
    tasks = initial+[node.key(f['child']) for f in forced['forks']]
    final = [node.key(w) for w in forced['waits']]
    remaining = [node.key(w) for w in forced['remaining']]
    complete = (trace['cleanup'] == 'FORCED' and forced['complete'] is True and not remaining
                and len(expected) == len(set(expected)) == len(natural)+len(initial)
                and set(expected) == set(natural+initial)
                and len(tasks) == len(set(tasks)) == len(final) and set(tasks) == set(final)
                and all(type(w['raw']) is int and 0 <= w['raw'] <= 65535 and
                        (os.WIFEXITED(w['raw']) or os.WIFSIGNALED(w['raw']))
                        for w in trace['waits']+forced['waits']))
    summary['forced_receipts'] = 'COMPLETE_FOR_TRACKED_TASKS' if complete else 'INCOMPLETE'
    return summary


def verified_execution(r,trace,start,scope):
    """Shared by live collection and offline replay. Never query the scheduler here."""
    root = node.release_root(r)
    node.termination(trace,scope)
    result = loads(read_small(root/'pilot-result.json'))
    require(not os.path.lexists(root/'pilot-failure.json') and
            all(result[k] == v for k,v in start.items()) and
            result['evidence'] == {name:inspect(root/name)['sha256'] for name in node.ARTIFACTS},'PILOT_EVIDENCE')
    view = runtime_checks(r,trace,scope)
    integrity.verify_loaded(trace['maps'],view,production=True,node_verified=trace['verified_maps'])
    return result,view


def collect(profile,r,plan,species,audit):
    root = node.release_root(r)
    job,acct,audit = scheduler_checks(profile,r,audit)
    scheduler = dict(terminal=True,failed=int(acct['failed']),exit_status=int(acct['exit_status']))
    process = dict(status='UNRESOLVED')
    trace_digest = None
    issues = []
    cleanup = None
    failure = None
    try:
        trace,start,scope,trace_digest = trace_context(r,job)
        cleanup = cleanup_summary(trace)
        if os.path.lexists(root/'pilot-failure.json'):
            failure = loads(read_small(root/'pilot-failure.json'))['issue']
        require(trace['cleanup'] == 'REAPED','PILOT_CLEANUP')
        root_wait = [w['raw'] for w in trace['waits'] if node.key(w) == node.key(trace['root'])]
        if len(root_wait) == 1 and type(root_wait[0]) is int and 0 < root_wait[0] <= 65535:
            word = root_wait[0]
            if os.WIFEXITED(word):
                process = dict(status='EXITED',value=os.WEXITSTATUS(word),scope='Bash boundary')
            elif os.WIFSIGNALED(word):
                process = dict(status='SIGNALED',value=os.WTERMSIG(word),scope='Bash boundary')
        result,_ = verified_execution(r,trace,start,scope)
        process = dict(status='EXITED',value=0,scope='Bash, launcher, 32 VASP ranks and traced children')
        node.inputs(r,False)
        joined = read_small(root/'joined.log',128*1024*1024)
        measures = science.science_measurements(Path(plan['cwd']),plan,species,joined)
        require(result['outputs'] == measures['outputs'],'PILOT_OUTPUT_DRIFT')
        immutable(audit/'scientific-measurements.json',dict(node.plan_identity(r),job=job,**measures))
    except (InputError,OSError,ValueError,KeyError,IndexError,TypeError,AttributeError) as exc:
        code = getattr(exc,'code',type(exc).__name__)
        if process['status'] == 'EXITED' and process['value'] == 0:
            issues.append(code)
        else:
            process['issue'] = code
    disposition = science.disposition(scheduler,process,issues)
    disposition.update(cleanup=cleanup,supervisor_failure=failure)
    if failure == 'MPI_TIMEOUT' or (cleanup and (cleanup.get('observation_failure') or {}).get('issue') == 'MPI_TIMEOUT'):
        disposition['findings'].append('MPI_TIMEOUT')
        disposition['acceptance'] = 'REJECTED'
    disposition['output_and_scf'] = ('FAILED' if issues else 'VERIFIED' if
        process['status'] == 'EXITED' and process['value'] == 0 else 'UNRESOLVED')
    disposition.update(job=job,trace_sha256=trace_digest,identity=node.plan_identity(r),supervisor_exit='NOT_INDEPENDENTLY_OBSERVED',
                       reference_comparison='UNRESOLVED',scientific_gate='PENDING')
    immutable(audit/'termination.json',disposition)
    return disposition


def retained_release(profile,plan,bundle,policy,accepted,old):
    """Revalidate the published artifacts without staging or replacing anything."""
    available(profile,plan,bundle)
    r = loads(site.checked_bytes(ROOT/'mpi-release.json',review_policy.RELEASE))
    report,refs = review_policy.saved_plan(ROOT,r)
    require(r['acceptance_sha256'] == sha256(canonical(accepted)) and
            r['fence'] == str(field.fence_path(profile,LEG)) and
            r['bundle_key'] == derive_bundle_key(bundle,profile) and
            r['request_sha256'] == inspect(os.environ['PILOT_REQUEST'])['sha256'] and
            r['cwd_metadata'] == site.cwd_metadata(bundle.path) and
            report['walltime'] == budget(plan,refs),'PILOT_RETAINED_IDENTITY')
    site.checked_bytes(ROOT/'intent.draft.json',r['draft_sha256'])
    node.inputs(r,True)
    built,expected,scopes = check_build(ROOT,plan,policy,old,r['token'])
    require(expected == r['python_pins'] and all(r[k] == v for k,v in built.items()) and
            read_small(ROOT/'bootstrap-scope.json') == canonical(dict(scopes,pins_sha256=sha256(canonical(expected)))),
            'PILOT_DEPLOYMENT')
    inv = integrity.inventory(Path(old['witness']['path']),policy,old['compiler'],production=True)
    require(all(canonical(r[k]) == canonical(v) for k,v in inv.items()),'PILOT_RUNTIME_CHANGED')
    f.proof(profile,'scheduler_rqs_evidence','rqs')
    f.proof(profile,'dialect_evidence','dialect')
    return r,report,refs


def dispatch_reviewed(profile,plan,bundle,report,proposal,approved_plan,confirmed_token):
    """Locked final gate for the single pinned release. Never stage or generate approval."""
    require(isinstance(proposal,dict) and approved_plan == review_policy.PLAN and
            confirmed_token == review_policy.TOKEN,'PILOT_APPROVAL')
    r = loads(site.checked_bytes(ROOT/'mpi-release.json',review_policy.RELEASE))
    saved,refs = review_policy.saved_plan(ROOT,r)
    require(saved == report and proposal == review_policy.proposal(
            profile,plan,bundle,r,saved,refs,proposal['additional_references']),'PILOT_REVIEW_SCOPE')
    p = review_policy.authorized(ROOT/'authorization-v1',proposal)
    available(p,plan,bundle)
    require(p['live_enabled'] and not p['paused'] and not p['paused_restore']
            and review_policy.execution(bundle,p,r) == proposal['effective_execution'],'PILOT_LIVE_PROFILE')
    preflight.check_profile_reference(plan['request'],p)
    fresh = preflight.verify_prepared_bundle(bundle.path,bundle.manifest_sha256,p)
    require(fresh == bundle and inspect(os.environ['PILOT_REQUEST'])['sha256'] == r['request_sha256'],
            'PILOT_REQUEST')
    preflight.reject_used(fresh)
    node.inputs(r,True)
    scope = dict(node.plan_identity(r),reference_sha256=report['reference_sha256'],walltime=report['walltime'],
                 approved_plan_sha256=approved_plan,live_profile_sha256=review_policy.digest(p),
                 live_authorization_sha256=p['live_authorization']['sha256'],
                 effective_execution_sha256=p['effective_execution_evidence']['sha256'],
                 resource_policy_sha256=review_policy.digest(proposal['resource_policy']),
                 proposal_sha256=review_policy.digest(proposal))
    f._admit_and_dispatch_locked(ROOT,p,LEG,r['token'],node.spec_for(r),scope)
    return dict(job=read_small(ROOT/(LEG+'.id')).decode(),fence_state='ARMED',**site.STRICT)


def operator_step(operation,args,profile,plan,bundle,species,policy,accepted,old,note):
    r,report,refs = retained_release(profile,plan,bundle,policy,accepted,old)
    directory = private_dir(ROOT/'authorization-v1')
    if operation == 'propose':
        roots = args.references or []
    else:
        raw = read_small(directory/(args.proposal_sha256+'.json'),node.LIMIT)
        require(sha256(raw) == args.proposal_sha256,'PILOT_PROPOSAL_CHANGED')
        saved = loads(raw)
        roots = saved['additional_references']['roots']
    additional = science.references(roots,plan,species)
    proposal = review_policy.proposal(profile,plan,bundle,r,report,refs,additional)
    digest = review_policy.digest(proposal)
    if operation == 'propose':
        path = directory/(digest+'.json')
        require(len(canonical(proposal)) <= node.LIMIT,'PILOT_PROPOSAL_LIMIT')
        immutable(path,proposal)
        return dict(proposal_file=str(path),proposal_sha256=digest,plan_file=report['plan_file'],
                    reference_file=report['reference_report'],approval='PENDING',**site.STRICT)
    require(args.proposal_sha256 == digest and saved == proposal,'PILOT_PROPOSAL_CHANGED')
    if operation == 'approve':
        return review_policy.approve(directory,proposal,note,f.save)
    return dispatch_reviewed(profile,plan,bundle,report,proposal,args.plan_sha256,args.token)


def run(operation,roots,*,args=None):
    require(operation in ('prepare','collect','propose','approve','dispatch') and
            (operation in ('prepare','collect') or args is not None) and
            (not roots or operation in ('prepare','propose')),'PILOT_OPERATION')
    note = None
    if operation in ('approve','dispatch'):
        # Never hold the Controller lock while waiting for interactive input.
        note = review_policy.confirm(operation,args)
    profile = f.offline_profile()
    collecting = operation == 'collect'
    with global_lock(profile['roots']['lock']):
        private_dir(ROOT)
        history,audit = site.reconcile(profile,ROOT,recovery=True,cwd_recovery=True,runtime_recovery=True,
                                       search_recovery=True,rank_recovery=True,pilot=True,collect=collecting)
        draft,policy,_ = mpi.original(profile)
        require(history == draft['history'],'MPI_HISTORICAL_CHANGE')
        if operation != 'prepare':
            published = loads(site.checked_bytes(ROOT/'mpi-release.json',review_policy.RELEASE))
            site.checked_bytes(ROOT/'accepted-40051.json',published['acceptance_sha256'])
        accepted,old = close_mpi(profile,audit,history)
        plan = site.candidate(mpi.CANDIDATE)
        bundle,species = original_inputs(profile,plan,os.environ['PILOT_CONFIG'],os.environ['PILOT_REQUEST'],not collecting)
        if collecting:
            r = loads(read_small(ROOT/'mpi-release.json',node.LIMIT))
            return collect(profile,r,plan,species,audit)
        if operation in ('propose','approve','dispatch'):
            return operator_step(operation,args,profile,plan,bundle,species,policy,accepted,old,note)
        source_roots = loads(read_small(os.environ['PILOT_CONFIG']))['profile']['roots']['source']
        refs = science.references(roots or [Path(p) for p in source_roots],plan,species)
        immutable(audit/'references.json',refs)
        return prepare(profile,plan,bundle,refs,policy,accepted,old,audit)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('operation',choices=['prepare','collect','propose','approve','dispatch'])
    parser.add_argument('--references',type=Path,action='append')
    parser.add_argument('--plan-sha256')
    parser.add_argument('--token')
    parser.add_argument('--proposal-sha256')
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.operation,args.references,args=args),sort_keys=True,indent=2))
    except (InputError,OSError,KeyError,ValueError,TypeError,EOFError,subprocess.SubprocessError) as exc:
        sys.exit('STOP '+str(exc))
