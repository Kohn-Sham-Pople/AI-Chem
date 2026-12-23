"""Locked reconciliation of Job 40052 and one separately authorized v8 execution."""
import argparse
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

import field_rehearsal as field_ops
import mpi_integrity as integrity
import mpi_release as mpi
import open_d_pilot as pilot
import open_d_site as site
import pilot_node as node
import pilot_review as review
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import (fsync_dir, inspect, private_dir, read_small,
                                 under, write_new)
from ai_chem_input.prepare import verify_bundle
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import boundary, field, preflight
from ai_chem_input.submission.handoff import mapped_files
from ai_chem_input.submission.identity import derive_bundle_key, derive_calculation_key

JOB = '40052'
LEG = field.PILOT_RETRY_LEG
ROOT = node.ROOT.with_name(LEG)
digest = review.digest


def partial_outputs(cwd, joined):
    """Verify the timing basis against the interrupted calculation. Never parse it as a result."""
    pins = {}
    for path in sorted(cwd.iterdir()):
        if path.name != 'provenance':
            pins[path.name] = inspect(path)
    require(all(pins[name]['size_bytes'] == 0 for name in ('WAVECAR','CHGCAR'))
            and 'vasprun.xml' in pins,'RETRY_RESTART_OR_OUTPUT')
    def text(name):
        raw = read_small(cwd/name,256*1024*1024)
        require(sha256(raw) == pins[name]['sha256'],'RETRY_OUTPUT_CHANGED')
        return raw.decode('ascii','replace')
    out = text('OUTCAR')
    dav = re.findall(r'^\s*DAV:\s*(\d+)\s+',text('OSZICAR'),re.M)
    if not dav:
        dav = re.findall(r'^\s*DAV:\s*(\d+)\s+',read_small(joined,128*1024*1024).decode('ascii','replace'),re.M)
    loops = re.findall(r'^[ \t]*LOOP:[^\n]*?real time\s+([0-9]+(?:\.[0-9]+)?)\s*$',out,re.M)
    policy = node.retry_budget()
    parameters = {}
    for name,expected in dict(NELM=60,NIONS=80,NKPTS=60,NBANDS=336,ENCUT=450,
                              NPLWV=512000,NCORES_PER_BAND=8).items():
        values = re.findall(r'\b'+name+r'\s*=\s*([0-9]+(?:\.[0-9]*)?)\b',out)
        if values:
            require(all(Decimal(v) == expected for v in values),'RETRY_PARAMETER',name)
            parameters[name] = values[0]
    require(dav == ['1','2'] and list(map(Decimal,loops)) == list(map(Decimal,policy['observed_seconds']))
            and 'NELM' in parameters
            and 'General timing and accounting' not in out and 'aborting loop because EDIFF is reached' not in out,
            'RETRY_TIMING_EVIDENCE')
    require(max(map(Decimal,loops))*policy['nelm'] == Decimal(policy['extrapolated_seconds']),
            'RETRY_EXTRAPOLATION')
    return dict(files=pins,dav=dav,loop_real_seconds=loops,observed_parameters=parameters,
                scientific_result='INCOMPLETE')


def replay_timeout(r,job):
    root = node.ROOT
    entered = loads(read_small(root/'pilot-entered.json'))
    failure = loads(read_small(root/'pilot-failure.json'))
    require(entered == dict(token=review.TOKEN,release_sha256=review.RELEASE)
            and failure == dict(kind='InputError',issue='MPI_TIMEOUT',**site.STRICT)
            and not os.path.lexists(root/'pilot-result.json'),'RETRY_FAILURE')
    trace,start,scope,trace_digest = pilot.trace_context(r,job)
    require(all(re.fullmatch('[0-9a-f]{64}',scope[k]) for k in ('config_sha256','pe_sha256','machines_sha256'))
            and len(start['cwd']['identity']) == 2 and all(type(n) is int and n >= 0 for n in start['cwd']['identity']),
            'RETRY_ALLOCATION')
    require(trace['cleanup'] == 'FORCED' and trace['waits'] == [] and 'forced_cleanup' not in trace
            and len(trace['forks']) == 66 and len(trace['maps']) == 1
            and all(type(start['supervisor'][k]) is int and start['supervisor'][k] > 0
                    for k in ('pid','start_ticks')),'RETRY_TIMEOUT_TRACE')
    tree = node.lineage(trace,scope)
    require(all(type(pid) is int and pid > 0 and type(ticks) is int and ticks > 0 for pid,ticks in tree)
            and node.key(start['supervisor']) not in tree,'RETRY_TRACE_IDENTITY')
    view = pilot.runtime_checks(r,trace,scope)
    sample = trace['maps'][0]
    mapped = mapped_files(sample['maps'].encode('ascii'))
    require(node.key(sample) == node.key(trace['execs'][1]) and sample['exe'] == site.ORTERUN
            and site.ORTERUN in mapped and mapped.keys() <= view['rank_map_pins'].keys(),
            'RETRY_LAUNCHER_SAMPLE')
    return dict(supervisor_failure=failure['issue'],trace_sha256=trace_digest,
                execs=len(trace['execs']),forks=len(trace['forks']),vasp_rank_ids=sorted(
                    int(e['mpi_rank'][0]) for e in trace['execs'][2:]),
                runtime='PREFLIGHT_REPLAYED_AND_POST_MATCHED',node_pins_sha256=digest(view['rank_map_pins']),
                map_samples=1,rank_map_coverage='INCOMPLETE',
                cleanup='FORCED',independent_cleanup='UNVERIFIED',waits=0,
                rank_termination='UNVERIFIED',supervisor_exit='NOT_INDEPENDENTLY_OBSERVED')


def check_authorization(profile,plan,bundle,r,report,refs,fence):
    directory = node.ROOT/'authorization-v1'
    key = fence['proposal_sha256']
    require(re.fullmatch('[0-9a-f]{64}',key),'RETRY_PREDECESSOR_PROPOSAL')
    raw = read_small(directory/(key+'.json'),node.LIMIT)
    proposal = loads(raw)
    require(sha256(raw) == key and raw == canonical(review.proposal(
        profile,plan,bundle,r,report,refs,proposal['additional_references'])),'RETRY_PREDECESSOR_PROPOSAL')
    live = review.authorized(directory,proposal)
    require(fence['approved_plan_sha256'] == review.PLAN and fence['live_profile_sha256'] == digest(live)
            and fence['live_authorization_sha256'] == live['live_authorization']['sha256']
            and fence['effective_execution_sha256'] == live['effective_execution_evidence']['sha256']
            and fence['resource_policy_sha256'] == digest(proposal['resource_policy']),
            'RETRY_PREDECESSOR_AUTHORIZATION')
    return proposal


def verify_previous(profile,plan,bundle,policy,r,audit):
    """Replay v7 using its pinned deployment, never the successor's source hashes."""
    root = node.ROOT
    report,refs = review.saved_plan(root,r)
    fence_path = field.fence_path(profile,field.PILOT_LEG)
    require(r['fence'] == str(fence_path) and r['request_sha256'] == inspect(os.environ['PILOT_REQUEST'])['sha256']
            and r['bundle_key'] == derive_bundle_key(bundle,profile),'RETRY_PREDECESSOR_IDENTITY')
    fence_raw = read_small(fence_path)
    fence = loads(fence_raw)
    node.inputs(r,False)
    pilot.verify_bootstrap(r['python_pins'],policy)
    boundary.elf_interpreter(boundary.verify_pin(r['entry'],owners=(0,1078)),static=True)
    require(read_small(root/'bin/mpi_release.h') == mpi.header(root,policy['python']['path'],
            r['python_pins'],r['token'],pilot_cwd=bundle.path),'RETRY_PREDECESSOR_HEADER')
    proposal = check_authorization(profile,plan,bundle,r,report,refs,fence)
    require(fence['ar_detail_policy'] == field_ops.proof(profile,'dialect_evidence','dialect')['ar_detail_policy'],
            'RETRY_PREDECESSOR_AR')
    job,acct,current = pilot.scheduler_checks(profile,r,audit)
    require(job == JOB and acct['failed'] == acct['exit_status'] == '0'
            and Decimal(acct['ru_wallclock'].removesuffix('s')) == 3483
            and Decimal(acct['cpu'].removesuffix('s')) == Decimal('111627.970'),'RETRY_ACCOUNTING')
    names = (*node.ARTIFACTS,'pilot-entered.json','pilot-failure.json','joined.log',
             *[field.PILOT_LEG+s for s in ('.id','.qsub.stdout','.qsub.stderr')])
    pins = {name:inspect(root/name) for name in names}
    observations = replay_timeout(r,job)
    partial = partial_outputs(Path(bundle.path),root/'joined.log')
    require(all(inspect(root/name) == pin for name,pin in pins.items()) and read_small(fence_path) == fence_raw,
            'RETRY_ARTIFACT_CHANGED')
    result = dict(version=1,job=job,token=r['token'],release_sha256=review.RELEASE,
                  draft_sha256=r['draft_sha256'],fence_sha256=sha256(fence_raw),
                  manifest_sha256=r['manifest_sha256'],proposal_sha256=digest(proposal),
                  plan_sha256=review.PLAN,command_digest=review.COMMAND,artifacts=pins,
                  accounting_sha256=inspect(current/'qacct.stdout')['sha256'],partial=partial,
                  scheduler=acct,terminal=True,acceptance='REJECTED',**observations,**site.STRICT)
    pilot.immutable(current/'rejected-40052.json',result)
    return result


def seal(profile,result,create):
    """A terminal digest closes only the scheduler reservation, never the rejection."""
    fence = field.fence_path(profile,field.PILOT_LEG)
    marker = fence.with_suffix('.terminal')
    record = ROOT/'predecessor.json'
    require(result['job'] == JOB and result['terminal'] is True and result['acceptance'] == 'REJECTED'
            and result['supervisor_failure'] == 'MPI_TIMEOUT' and result['token'] == review.TOKEN and
            result['fence_sha256'] == sha256(read_small(fence)),'RETRY_PREDECESSOR')
    if create:
        require(not os.path.lexists(field.fence_path(profile,LEG)),'FIELD_ALREADY_ARMED')
        require(record.is_file() or not os.path.lexists(marker),'RETRY_ORPHAN_MARKER')
        pilot.immutable(record,result)
        if not os.path.lexists(marker):
            field_ops.save(marker,result['fence_sha256'].encode('ascii'))
    require(record.is_file() and read_small(record,node.LIMIT) == canonical(result),'RETRY_PREDECESSOR_CHANGED')
    field.guard_field_leg(profile,field.PILOT_LEG)


def fresh_bundle(profile,source,create,*,fresh=True,leg=LEG):
    """Materialize only the validated payload and provenance, never directory contents."""
    old = Path(source.path)
    dst = under(old.with_name(leg),[profile['roots']['output']])
    require(dst != old,'RETRY_BUNDLE_ALIAS')
    manifest = loads(source.manifest_json)
    require(manifest['restart'] is None and set(manifest['generated_files']) ==
            {'INCAR','KPOINTS','POSCAR','POTCAR','run.sh'},'RETRY_RESTART')
    if create:
        require(not os.path.lexists(dst),'RETRY_BUNDLE_EXISTS')
        verified = verify_bundle(old)
        require(verified['manifest_sha256'] == source.manifest_sha256,'RETRY_SOURCE')
        staging = Path(tempfile.mkdtemp(prefix='.'+leg+'-',dir=private_dir(dst.parent)))
        private_dir(staging/'provenance/source')
        resolved = loads(source.resolved_json)
        needed = sum(pin['size_bytes'] for pin in manifest['payload_files'].values())
        require(shutil.disk_usage(staging).free >= needed + resolved['profile']['preparation']['min_free_bytes'],
                'DISK_FULL')
        for name,pin in manifest['payload_files'].items():
            write_new(staging/name,source=old/name,expected=pin,executable=name=='run.sh')
        write_new(staging/'provenance/manifest.json',source.manifest_json)
        write_new(staging/'READY.json',read_small(old/'READY.json'))
        verify_bundle(staging)
        for path in (staging/'provenance/source',staging/'provenance',staging):
            fsync_dir(path)
        require(not os.path.lexists(dst),'RETRY_BUNDLE_EXISTS')
        staging.rename(dst)
        fsync_dir(dst.parent)
    require(dst.is_dir(),'RETRY_BUNDLE_MISSING')
    private_dir(dst)
    bundle = preflight.verify_prepared_bundle(str(dst),source.manifest_sha256,profile)
    require(bundle.manifest_json == source.manifest_json and bundle.resolved_json == source.resolved_json
            and derive_calculation_key(bundle) == derive_calculation_key(source)
            and derive_bundle_key(bundle,profile) != derive_bundle_key(source,profile),'RETRY_BUNDLE')
    require(not any((old/name).samefile(dst/name) for name in manifest['generated_files']),'RETRY_BUNDLE_ALIAS')
    if fresh:
        preflight.reject_used(bundle)
    return bundle


def deployment(profile,plan,bundle,policy,old,prior,rejected,accepted,create,*,recovery=None):
    v9 = recovery is not None
    root,leg = (recovery['root'],field.PILOT_RECOVERY_LEG) if v9 else (ROOT,LEG)
    draft_path = root/'intent.draft.json'
    fence = field.fence_path(profile,leg)
    token = uuid.uuid4().hex if create else loads(read_small(draft_path))['token']
    require(re.fullmatch('[a-f0-9]{32}',token) and token != review.TOKEN and (not v9 or token != node.V8_TOKEN) and
            all(token != loads(read_small(fence.with_name(name)))['token'] for name in accepted['fences']),
            'RETRY_TOKEN')
    draft = dict(token=token,leg=leg,fence=str(fence),candidate_sha256=site.CANDIDATE,
                 acceptance_sha256=digest(accepted),predecessor_sha256=digest(rejected),
                 predecessor_release=node.V8_RELEASE if v9 else review.RELEASE,predecessor_node_pins_sha256=rejected['node_pins_sha256'],
                 calculation_key=derive_calculation_key(bundle),
                 bundle_key=derive_bundle_key(bundle,profile),manifest_sha256=bundle.manifest_sha256,
                 request_sha256=prior['request_sha256'],ready_sha256=inspect(Path(bundle.path)/'READY.json')['sha256'],
                 resource_policy=node.retry_budget(),**site.STRICT)
    if v9:
        draft.update(inventory_sha256=digest(recovery['policy']),scientific_review_sha256=digest(recovery['science']))
    require(draft['ready_sha256'] == prior['ready_sha256'] and accepted['node_pins'] == prior['accepted_node_pins']
            and draft['acceptance_sha256'] == prior['acceptance_sha256'],'RETRY_PROVENANCE')
    if create:
        field_ops.save(draft_path,canonical(draft))
        mpi.build(policy,old['runtime'],root,token,pilot_cwd=bundle.path)
    require(read_small(draft_path) == canonical(draft),'RETRY_DRAFT')
    built,pins,scopes = pilot.check_build(root,plan,policy,old,token)
    original = {name:pin for name,pin in prior['python_pins'].items()
                if node.release_root(prior)/'bin/src' not in Path(name).parents}
    require(set(built) == {'python_pins','entry'} and built['python_pins'] == pins and original.items() <= pins.items(),'RETRY_PINS')
    inventory = integrity.inventory(Path(old['witness']['path']),policy,old['compiler'],production=True)
    require(all(canonical(prior[k]) == canonical(v) for k,v in inventory.items()),'PILOT_RUNTIME_CHANGED')
    release = dict(prior,**built,**draft,version=9 if v9 else 8,scratch_cwd=bundle.path,evidence_root=str(root),
                   cwd_metadata=site.cwd_metadata(bundle.path),draft_sha256=digest(draft),
                   walltime='48:00:00',margin_seconds=node.MARGIN)
    if v9:
        release['late_policy'] = recovery['policy']
    node.spec_for(release)
    pilot.runtime.historical_pins(release)
    if create:
        pilot.immutable(root/'bootstrap-scope.json',dict(scopes,pins_sha256=digest(pins)))
        pilot.immutable(root/'mpi-release.json',release)
    require(read_small(root/'mpi-release.json',node.LIMIT) == canonical(release)
            and read_small(root/'bootstrap-scope.json') == canonical(dict(scopes,pins_sha256=digest(pins))),
            'RETRY_RELEASE')
    return release


def retry_review(profile,plan,bundle,r,prior):
    v9 = r['version']==9
    job = '40058' if v9 else JOB
    identity = node.plan_identity(r)
    policy = r['resource_policy']
    review_data = dict(identity,reference_sha256=prior['reference_sha256'],walltime=policy)
    plan_hash = digest(review_data)
    spec = node.spec_for(r)
    report = dict(review_data,plan_sha256=plan_hash,proposed_argv=list(spec.argv),cwd=bundle.path,
                  predecessor_job=job,predecessor_acceptance='REJECTED',mpi_40051='ACCEPTED_MPI_REHEARSAL',
                  historical_39682='ACCOUNTING_DISAGREEMENT',fence_state='UNARMED',approval='PENDING',**site.STRICT)
    p = review.proposed_profile(profile,plan,r)
    proposal = dict(version=1,kind='open_d_recovery_40058' if v9 else 'open_d_retry_40052',identity=identity,plan_sha256=plan_hash,
                    predecessor_sha256=r['predecessor_sha256'],predecessor_job=job,
                    predecessor_token=node.V8_TOKEN if v9 else review.TOKEN,predecessor_release=r['predecessor_release'],
                    candidate_sha256=site.CANDIDATE,request_sha256=r['request_sha256'],
                    controller_sha256=digest(profile),profile_template=p,profile_template_sha256=digest(p),
                    effective_execution=review.execution(bundle,p,r),resource_policy=policy,
                    rationale='Two observed DAV iterations only. Later iterations and convergence time are unknown.',
                    reference_sha256=prior['reference_sha256'],reference_comparison='UNRESOLVED',
                    tolerances=None,approval=None,**site.STRICT)
    if v9:
        proposal.update(rationale='40058 reached SCF in 61893.381 s. Normal termination and future adequacy remain unverified.',
                        mapping_scope='VASP only, optional reviewed kernels, bounded snapshots and required final maps')
    return report,proposal


def gate(args,profile,plan,bundle,r,report,proposal,note,audit):
    root,leg = node.release_root(r),r['leg']
    directory = private_dir(root/'authorization-v1')
    key = digest(proposal)
    path = directory/(key+'.json')
    plan_path = root/'retry-plan.json'
    pilot.available(profile,plan,bundle,root=root,leg=leg)
    node.inputs(r,True)
    field_ops.proof(profile,'scheduler_rqs_evidence','rqs')
    ar = field_ops.proof(profile,'dialect_evidence','dialect')['ar_detail_policy']
    if args.operation == 'propose':
        require(not any(os.path.lexists(directory/name) for name in ('decision.json','live-authorization.json')),
                'PILOT_APPROVAL_EXISTS')
        store = field_ops.SubmissionStore(profile)
        observation = field_ops.snapshot(profile,field_ops.BoundedRunner(profile),bundle.path,
                                         time.monotonic()+profile['worker_budget_seconds'],ar)
        field_ops.check_pilot_duplicates(observation,r['token'],bundle.path,r['manifest_sha256'])
        admission = field_ops.check_admission(observation,store.all_intents(),profile)
        pilot.immutable(audit/'retry-admission.json',admission)
        pilot.immutable(plan_path,report)
        pilot.immutable(path,proposal)
        return dict(plan_file=str(plan_path),proposal_file=str(path),proposal_sha256=key,
                    admission=admission,**report)
    require(args.plan_sha256 == report['plan_sha256'] and args.token == r['token']
            and args.proposal_sha256 == key and read_small(plan_path) == canonical(report)
            and read_small(path) == canonical(proposal),'RETRY_APPROVAL_SCOPE')
    if args.operation == 'approve':
        return review.approve(directory,proposal,note,field_ops.save)
    require(args.operation == 'dispatch','RETRY_OPERATION')
    live = review.authorized(directory,proposal)
    pilot.available(live,plan,bundle,root=root,leg=leg)
    require(live['live_enabled'] and not live['paused'] and not live['paused_restore']
            and review.execution(bundle,live,r) == proposal['effective_execution']
            and inspect(os.environ['PILOT_REQUEST'])['sha256'] == r['request_sha256']
            and preflight.verify_prepared_bundle(bundle.path,bundle.manifest_sha256,live) == bundle,
            'RETRY_LIVE_PROFILE')
    preflight.reject_used(bundle)
    node.inputs(r,True)
    scope = dict(node.plan_identity(r),reference_sha256=report['reference_sha256'],walltime=r['resource_policy'],
                 approved_plan_sha256=report['plan_sha256'],live_profile_sha256=digest(live),
                 live_authorization_sha256=live['live_authorization']['sha256'],
                 effective_execution_sha256=live['effective_execution_evidence']['sha256'],proposal_sha256=key)
    field_ops._admit_and_dispatch_locked(root,live,leg,r['token'],node.spec_for(r),scope)
    return dict(job=read_small(root/(leg+'.id')).decode(),fence_state='ARMED',**site.STRICT)


def run(args):
    reconcile = args.operation == 'reconcile'
    collect = args.operation == 'collect'
    note = None
    if args.operation in ('approve','dispatch'):
        note = review.confirm(args.operation,args,retry=True)
    profile = field_ops.offline_profile()
    with global_lock(profile['roots']['lock']):
        private_dir(ROOT)
        require(not os.path.lexists(field.fence_path(profile,LEG).with_suffix('.terminal')),
                'RETRY_UNEXPECTED_MARKER')
        history,audit = site.reconcile(profile,ROOT,recovery=True,cwd_recovery=True,runtime_recovery=True,
            search_recovery=True,rank_recovery=True,pilot=True,retry=not reconcile,collect=reconcile or collect)
        original,policy,_ = mpi.original(profile)
        require(original['history'] == history,'MPI_HISTORICAL_CHANGE')
        prior = loads(site.checked_bytes(node.ROOT/'mpi-release.json',review.RELEASE))
        site.checked_bytes(node.ROOT/'accepted-40051.json',prior['acceptance_sha256'])
        accepted,old = pilot.close_mpi(profile,audit,history)
        plan = site.candidate(mpi.CANDIDATE)
        source,species = pilot.original_inputs(profile,plan,os.environ['PILOT_CONFIG'],os.environ['PILOT_REQUEST'],False)
        rejected = verify_previous(profile,plan,source,policy,prior,private_dir(audit/'job-40052'))
        seal(profile,rejected,reconcile)
        if reconcile:
            return dict(record=str(ROOT/'predecessor.json'),sha256=digest(rejected),audit=str(audit),
                        job=JOB,terminal=True,acceptance='REJECTED',issue='MPI_TIMEOUT',**site.STRICT)
        create = args.operation == 'propose' and not os.path.lexists(ROOT/'intent.draft.json')
        if not collect:
            pilot.available(profile,plan,source,root=ROOT,leg=LEG)
        if create:
            require(not any(os.path.lexists(ROOT/name) for name in
                    ('bin','mpi-release.json','retry-plan.json','authorization-v1','bootstrap-scope.json')),
                    'RETRY_PRIOR_DEPLOYMENT')
        bundle = fresh_bundle(profile,source,create,fresh=not collect)
        retry_plan = dict(plan,cwd=bundle.path)
        r = deployment(profile,retry_plan,bundle,policy,old,prior,rejected,accepted,create)
        saved,_ = review.saved_plan(node.ROOT,prior)
        report,proposal = retry_review(profile,retry_plan,bundle,r,saved)
        if collect:
            directory = ROOT/'authorization-v1'
            require(read_small(ROOT/'retry-plan.json') == canonical(report)
                    and read_small(directory/(digest(proposal)+'.json')) == canonical(proposal),'RETRY_APPROVAL_SCOPE')
            live = review.authorized(directory,proposal)
            fence = loads(read_small(field.fence_path(profile,LEG)))
            require(fence['live_profile_sha256'] == digest(live) and fence['proposal_sha256'] == digest(proposal),
                    'RETRY_APPROVAL_SCOPE')
            return pilot.collect(profile,r,retry_plan,species,audit)
        return gate(args,profile,retry_plan,bundle,r,report,proposal,note,audit)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('operation',choices=['reconcile','propose','approve','dispatch','collect'])
    parser.add_argument('--plan-sha256')
    parser.add_argument('--token')
    parser.add_argument('--proposal-sha256')
    args = parser.parse_args()
    try:
        print(json.dumps(run(args),sort_keys=True,indent=2))
    except (InputError,OSError,KeyError,IndexError,ValueError,TypeError,EOFError,
            InvalidOperation,subprocess.SubprocessError) as exc:
        sys.exit('STOP '+str(exc))
