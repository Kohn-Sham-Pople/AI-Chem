"""Preserve rejected 40058, review sealed output offline, prepare one isolated v9."""
import argparse
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import field_rehearsal as field_ops
import mpi_node_runtime as runtime
import mpi_release as mpi
import open_d_pilot as pilot
import open_d_site as site
import pilot_node as node
import pilot_retry as retry
import pilot_review as review
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import inspect, private_dir, read_small, safe_path
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import boundary, field
from ai_chem_input.submission.handoff import mapped_files
from ai_chem_input.submission.identity import derive_bundle_key

JOB = '40058'
SEALED_PREDECESSOR = 'e6930204042317257cf70ed0d8d63c4d764ece7249a67c70492f5ffc86f72a98'
SEALED_REVIEW = '8dbf2430359904114989bcaa9e9767ad0d4de3c6d63ec546f7284ba8cd169081'
LEG = field.PILOT_RECOVERY_LEG
ROOT = node.ROOT.with_name(LEG)
ISSUE = 'MPI_UNKNOWN_MAPPING:'+site.MKL+runtime.AVX2
digest = review.digest


def frozen_build(r,policy):
    root = retry.ROOT
    pins = r['python_pins']
    src = root/'bin/src'
    scopes = pilot.verify_bootstrap(pins,policy)
    expected = {str(src/name) for name in [*mpi.sources(),'pilot_node.py']}
    actual = {str(p) for p in src.rglob('*') if not safe_path(p).is_dir()}
    require(expected==actual=={name for name in pins if src in Path(name).parents},'RECOVERY_DEPLOYMENT')
    for name in expected:
        site.checked_bytes(name,pins[name])
    require(read_small(root/'bin/build.json')==canonical(dict(entry=r['entry'],python_pins=pins)) and
            read_small(root/'bin/mpi_release.h')==mpi.header(root,policy['python']['path'],pins,r['token'],
                                                            pilot_cwd=r['scratch_cwd']) and
            read_small(root/'bootstrap-scope.json')==canonical(dict(scopes,pins_sha256=digest(pins))),
            'RECOVERY_BUILD')
    boundary.elf_interpreter(boundary.verify_pin(r['entry'],owners=(0,1078)),static=True)


def output_files(cwd):
    files = {p.name:inspect(p) for p in sorted(cwd.iterdir()) if p.name!='provenance'}
    require(all(files[name]['size_bytes']>0 for name in ('OSZICAR','OUTCAR','vasprun.xml','CHGCAR'))
            and files['WAVECAR']['size_bytes']==0,'RECOVERY_OUTPUTS')
    return files


def forced_trace(r):
    trace,start,scope,trace_hash = pilot.trace_context(r,JOB)
    require(trace_hash==node.V8_TRACE and trace['observation_failure']==dict(kind='InputError',issue=ISSUE)
            and trace['cleanup']=='FORCED' and trace['waits']==[],'RECOVERY_TRACE')
    tree = node.lineage(trace,scope)
    cleanup = pilot.cleanup_summary(trace)
    forced = trace['forced_cleanup']
    require(cleanup['forced_receipts']=='COMPLETE_FOR_TRACKED_TASKS' and
            len(forced['waits'])==len(tree)==67 and not forced['forks'] and
            all(w['raw']==9 for w in forced['waits']) and node.key(start['supervisor']) not in tree,
            'RECOVERY_FORCED_WAITS')
    view = pilot.runtime_checks(r,trace,scope)
    require(len(trace['maps'])==2 and digest(view['rank_map_pins'])==r['predecessor_node_pins_sha256'],
            'RECOVERY_MAP_SCOPE')
    for sample,(pid,exe,unknown) in zip(trace['maps'],(
            (2459,site.ORTERUN,set()),(2466,site.VASP,{site.MKL+runtime.AVX2}))):
        paths = mapped_files(sample['maps'].encode('ascii')).keys()
        require(sample['pid']==pid and node.key(sample) in tree and sample['exe']==exe and exe in paths
                and paths-view['rank_map_pins'].keys()==unknown,'RECOVERY_MAPPING')
        if exe==site.VASP:
            require({site.MKL+'libmkl_'+n+'.so' for n in ('core','intel_lp64','sequential')} <= paths,
                    'RECOVERY_MKL')
    return cleanup


def archived_collection(profile,r,cleanup,accounting):
    records = {}
    for path in sorted(retry.ROOT.glob('plan-review-*/current-production/termination.json')):
        # v8 stopped before process acceptance. Preserve its actual HELD decision.
        queries = {q+'.'+s:inspect(path.parent/(q+'.'+s))['sha256']
                   for q in ('qacct','detail','active') for s in ('json','stdout','stderr')}
        scheduler = pilot.science.scheduler_record(path.parent,dict(job=JOB,token=node.V8_TOKEN,
            owner=profile['expected_owner']['name'],query_sha256=queries))
        require(queries['qacct.stdout']==accounting and scheduler['terminal'] and
                scheduler['failed']==scheduler['exit_status']==0,'RECOVERY_ARCHIVED_ACCOUNTING')
        disposition = pilot.science.disposition(dict(terminal=True,failed=0,exit_status=0),
                                                dict(status='UNRESOLVED',issue='PILOT_CLEANUP'))
        disposition.update(cleanup=cleanup,supervisor_failure=ISSUE,job=JOB,identity=node.plan_identity(r),
                           output_and_scf='UNRESOLVED',trace_sha256=node.V8_TRACE,
                           supervisor_exit='NOT_INDEPENDENTLY_OBSERVED',reference_comparison='UNRESOLVED',
                           scientific_gate='PENDING')
        require(read_small(path)==canonical(disposition),'RECOVERY_ARCHIVED_DISPOSITION')
        records[str(path)] = dict(sha256=digest(disposition),queries=queries)
    require(records,'RECOVERY_ARCHIVED_COLLECTION_MISSING')
    return records


def predecessor(profile,policy,plan,source,prior,v7,audit):
    root = retry.ROOT
    r = loads(site.checked_bytes(root/'mpi-release.json',node.V8_RELEASE))
    bundle = retry.fresh_bundle(profile,source,False,fresh=False)
    require(r['version']==8 and r['token']==node.V8_TOKEN and r['scratch_cwd']==bundle.path
            and r['bundle_key']==derive_bundle_key(bundle,profile) and r['manifest_sha256']==source.manifest_sha256
            and r['predecessor_sha256']==digest(v7) and r['request_sha256']==prior['request_sha256']
            and r['acceptance_sha256']==prior['acceptance_sha256'],'RECOVERY_V8')
    frozen_build(r,policy)
    node.inputs(r,False)
    saved,_ = review.saved_plan(node.ROOT,prior)
    report,proposal = retry.retry_review(profile,dict(plan,cwd=bundle.path),bundle,r,saved)
    directory = root/'authorization-v1'
    require(read_small(root/'retry-plan.json')==canonical(report) and digest(proposal)==node.V8_PROPOSAL
            and read_small(directory/(node.V8_PROPOSAL+'.json'))==canonical(proposal),'RECOVERY_PROPOSAL')
    live = review.authorized(directory,proposal)
    fence_path = field.fence_path(profile,retry.LEG)
    raw = read_small(fence_path)
    fence = loads(raw)
    require(r['fence']==str(fence_path) and fence['live_profile_sha256']==digest(live)
            and fence['proposal_sha256']==node.V8_PROPOSAL and fence['approved_plan_sha256']==report['plan_sha256']
            and fence['ar_detail_policy']==field_ops.proof(profile,'dialect_evidence','dialect')['ar_detail_policy'],
            'RECOVERY_FENCE')
    names = (*node.ARTIFACTS,'pilot-entered.json','pilot-failure.json','joined.log','mpi-release.json',
             'intent.draft.json','retry-plan.json','bootstrap-scope.json','bin/build.json','bin/mpi_release.h',
             *[retry.LEG+s for s in ('.id','.qsub.stdout','.qsub.stderr')])
    artifacts = {name:inspect(root/name) for name in names}
    require(loads(read_small(root/'pilot-entered.json'))==dict(token=node.V8_TOKEN,release_sha256=node.V8_RELEASE)
            and loads(read_small(root/'pilot-failure.json'))==dict(kind='InputError',issue=ISSUE,**site.STRICT)
            and not os.path.lexists(root/'pilot-result.json'),'RECOVERY_FAILURE')
    job,acct,current = pilot.scheduler_checks(profile,r,private_dir(audit/'job-40058'))
    require(job==JOB and acct['failed']==acct['exit_status']=='0'
            and Decimal(acct['ru_wallclock'].removesuffix('s'))==61901
            and acct['maxvmem']=='42.922G','RECOVERY_ACCOUNTING')
    accounting = inspect(current/'qacct.stdout')['sha256']
    cleanup = forced_trace(r)
    archived = archived_collection(profile,r,cleanup,accounting)
    files = output_files(Path(bundle.path))
    require(read_small(fence_path)==raw and all(inspect(root/name)==pin for name,pin in artifacts.items()),
            'RECOVERY_ARTIFACT_CHANGED')
    result = dict(job=JOB,version=1,token=node.V8_TOKEN,release_sha256=node.V8_RELEASE,
        proposal_sha256=node.V8_PROPOSAL,plan_sha256=report['plan_sha256'],trace_sha256=node.V8_TRACE,
        v7_fence_sha256=v7['fence_sha256'],fence_sha256=sha256(raw),accounting_sha256=accounting,
        archived=archived,scheduler=acct,terminal=True,scheduler_lifecycle='TERMINAL',
        acceptance='REJECTED',execution_acceptance='REJECTED',normal_termination='NOT_ESTABLISHED',
        supervisor_exit='NOT_INDEPENDENTLY_OBSERVED',supervisor_failure=ISSUE,cleanup='FORCED',
        waits=0,forced_receipts=cleanup['forced_receipts'],forced_waits=67,raw_status=9,
        historical_avx2_identity='UNVERIFIED',rank_mapping_coverage='INCOMPLETE',
        node_pins_sha256=r['predecessor_node_pins_sha256'],artifacts=artifacts,cwd=bundle.path,
        files=files,scientific_output_validity='UNREVIEWED',final_scientific_acceptance='PENDING',**site.STRICT)
    pilot.immutable(current/'rejected-40058.json',result)
    return r,result,saved


def seal(profile,result,create):
    # Caller holds global_lock. This marker closes the reservation only.
    path = field.fence_path(profile,retry.LEG)
    marker = path.with_suffix('.terminal')
    record = ROOT/'predecessor.json'
    require(result['job']==JOB and result['trace_sha256']==node.V8_TRACE and result['terminal'] is True
            and result['acceptance']=='REJECTED' and result['forced_receipts']=='COMPLETE_FOR_TRACKED_TASKS'
            and result['fence_sha256']==sha256(read_small(path)),'RECOVERY_PREDECESSOR')
    if create:
        require(not os.path.lexists(field.fence_path(profile,LEG)),'FIELD_ALREADY_ARMED')
        require(record.is_file() or not os.path.lexists(marker),'RECOVERY_ORPHAN_MARKER')
        pilot.immutable(record,result)
        if not os.path.lexists(marker):
            field_ops.save(marker,result['fence_sha256'].encode())
    require(read_small(record,node.LIMIT)==canonical(result),'RECOVERY_PREDECESSOR_CHANGED')
    field.guard_field_leg(profile,retry.LEG)


def review_outputs(result,plan,species,*,publish):
    require(digest(result)==SEALED_PREDECESSOR,'RECOVERY_PREDECESSOR_CHANGED')
    cwd = Path(result['cwd'])
    require(result['execution_acceptance']=='REJECTED' and output_files(cwd)==result['files'],'RECOVERY_OUTPUT_CHANGED')
    data = dict(job=JOB,predecessor_sha256=digest(result),execution_acceptance='REJECTED',
                final_scientific_acceptance='PENDING',normal_termination='NOT_ESTABLISHED',
                historical_avx2_identity='UNVERIFIED',files=result['files'],**site.STRICT)
    path = ROOT/'scientific-review.json'
    try:
        joined = read_small(retry.ROOT/'joined.log',128*1024*1024)
        require(sha256(joined)==result['artifacts']['joined.log']['sha256'],'RECOVERY_JOINED_CHANGED')
        if publish:
            measures = pilot.science.science_measurements(cwd,plan,species,joined)
        else:
            # Inventory and later policy checks consume only the sealed review.
            raw = read_small(path,node.LIMIT)
            require(sha256(raw)==SEALED_REVIEW,'RECOVERY_OUTPUT_REVIEW')
            measures = loads(raw)['measurements']
        require(measures['final_algorithm']=='DAV' and measures['iterations']==27 and Decimal(measures['elapsed_seconds'])==Decimal('61893.381')
                and Decimal(measures['final_iteration_energy_eV'])==Decimal('-430.082895180')
                and Decimal(measures['scf_delta_e'])==Decimal('-0.50537E-06')
                and Decimal(measures['scf_delta_eps'])==Decimal('-0.19247E-06')
                and list(map(Decimal,measures['magnetization']))==[Decimal('8.0000')],'RECOVERY_SCF_RECORD')
        require(all(pin==result['files'][name] for name,pin in measures['outputs'].items())
                and output_files(cwd)==result['files'],'RECOVERY_OUTPUT_CHANGED')
    except (InputError,OSError,ValueError,InvalidOperation,KeyError,TypeError) as exc:
        if not publish:
            raise
        directory = Path(tempfile.mkdtemp(prefix='output-review-',dir=ROOT))
        pilot.immutable(directory/'incompatibility.json',dict(data,scientific_output_validity='UNRESOLVED',
                        issue=str(exc),kind=type(exc).__name__))
        raise
    data.update(scientific_output_validity='VERIFIED',measurements=measures,
                use='Provisional comparison only. No independent scientific acceptance.')
    if publish:
        pilot.immutable(path,data)
    require(read_small(path,node.LIMIT)==canonical(data),'RECOVERY_OUTPUT_REVIEW')
    return data


def kernel_inventory(r,result):
    """Authenticate the retained v8 runtime before using any node dependency."""
    require(digest(result)==SEALED_PREDECESSOR and result['job']==JOB and r['version']==8
            and result['release_sha256']==digest(r)==node.V8_RELEASE and r['token']==node.V8_TOKEN
            and node.release_root(r)==retry.ROOT,'RECOVERY_V8')
    pins = result['artifacts']
    names = (*node.ARTIFACTS,'mpi-release.json')
    for name in names:
        inspect(retry.ROOT/name,expected=pins[name])
    trace,_,scope,trace_hash = pilot.trace_context(r,JOB)
    require(trace_hash==result['trace_sha256']==node.V8_TRACE,'RECOVERY_TRACE')
    raw = read_small(retry.ROOT/'node-runtime.json',node.LIMIT)
    require(sha256(raw)==pins['node-runtime.json']['sha256'],'RECOVERY_NODE_RUNTIME')
    report = loads(raw)
    view = pilot.runtime_checks(r,trace,scope,report=report)
    require(digest(view['rank_map_pins'])==result['node_pins_sha256']==r['predecessor_node_pins_sha256'],
            'RECOVERY_MAP_SCOPE')
    for name in names:
        inspect(retry.ROOT/name,expected=pins[name])
    return runtime.propose_kernels(view,report,predecessor_sha256=SEALED_PREDECESSOR,
                                   report_sha256=sha256(raw))


def offline(profile,source,plan,species,operation):
    """No scheduler calls, process success, executable launch or dispatch permits."""
    result = loads(read_small(ROOT/'predecessor.json',node.LIMIT))
    seal(profile,result,False)
    r = loads(site.checked_bytes(retry.ROOT/'mpi-release.json',node.V8_RELEASE))
    bundle = retry.fresh_bundle(profile,source,False,fresh=False)
    require(result['cwd']==bundle.path==r['scratch_cwd'] and r['token']==node.V8_TOKEN
            and result['release_sha256']==node.V8_RELEASE and
            inspect(retry.ROOT/'pilot.wait.json')['sha256']==node.V8_TRACE,'RECOVERY_V8')
    node.inputs(r,False)
    data = review_outputs(result,plan,species,publish=operation=='review')
    if operation=='review':
        return dict(data,report=str(ROOT/'scientific-review.json'),sha256=digest(data))
    policy = kernel_inventory(r,result)
    path = ROOT/'mkl-inventory.json'
    pilot.immutable(path,policy)
    return dict(inventory_file=str(path),inventory_sha256=digest(policy),candidates=sorted(policy['files']),
                excluded=policy['excluded'],node_provenance=policy['node_provenance'],
                node_measurement='REQUIRED',approval='PENDING',**site.STRICT)


def run(args):
    op = args.operation
    note = review.confirm(op,args,retry=True,recovery=True) if op in ('approve','dispatch') else None
    profile = field_ops.offline_profile()
    with global_lock(profile['roots']['lock']):
        private_dir(ROOT)
        collect = op=='collect'
        reconcile = op=='reconcile'
        fence = field.fence_path(profile,LEG)
        require(not os.path.lexists(fence.with_suffix('.terminal')),'RECOVERY_UNEXPECTED_MARKER')
        if not collect:
            pilot.require_unarmed(ROOT,profile,LEG)
        plan = site.candidate(mpi.CANDIDATE)
        source,species = pilot.original_inputs(profile,plan,os.environ['PILOT_CONFIG'],os.environ['PILOT_REQUEST'],False)
        if op in ('review','inventory'):
            return offline(profile,source,plan,species,op)
        history,audit = site.reconcile(profile,ROOT,recovery=True,cwd_recovery=True,runtime_recovery=True,
            search_recovery=True,rank_recovery=True,pilot=True,retry=True,after_40058=not reconcile,
            collect=reconcile or collect)
        original,policy,_ = mpi.original(profile)
        require(original['history']==history,'MPI_HISTORICAL_CHANGE')
        prior = loads(site.checked_bytes(node.ROOT/'mpi-release.json',review.RELEASE))
        site.checked_bytes(node.ROOT/'accepted-40051.json',prior['acceptance_sha256'])
        accepted,old = pilot.close_mpi(profile,audit,history)
        v7 = retry.verify_previous(profile,plan,source,policy,prior,private_dir(audit/'job-40052'))
        retry.seal(profile,v7,False)
        previous,result,saved = predecessor(profile,policy,plan,source,prior,v7,audit)
        seal(profile,result,reconcile)
        if reconcile:
            return dict(job=JOB,record=str(ROOT/'predecessor.json'),sha256=digest(result),
                        scheduler_lifecycle='TERMINAL',execution_acceptance='REJECTED',
                        forced_receipts=result['forced_receipts'],normal_termination='NOT_ESTABLISHED',**site.STRICT)
        science = review_outputs(result,plan,species,publish=False)
        inventory = loads(read_small(ROOT/'mkl-inventory.json',node.LIMIT))
        if not collect:
            require(args.inventory_sha256==digest(inventory) and kernel_inventory(previous,result)==inventory,
                    'RECOVERY_KERNEL_REVIEW')
            pilot.available(profile,plan,source,root=ROOT,leg=LEG)
        create = op=='propose' and not os.path.lexists(ROOT/'intent.draft.json')
        if create:
            require(not any(os.path.lexists(ROOT/name) for name in
                    ('bin','mpi-release.json','retry-plan.json','authorization-v1','bootstrap-scope.json')),
                    'RETRY_PRIOR_DEPLOYMENT')
        bundle = retry.fresh_bundle(profile,source,create,leg=LEG,fresh=not collect)
        successor = dict(plan,cwd=bundle.path)
        r = retry.deployment(profile,successor,bundle,policy,old,previous,result,accepted,create,
                             recovery=dict(root=ROOT,policy=inventory,science=science))
        report,proposal = retry.retry_review(profile,successor,bundle,r,saved)
        if collect:
            directory = ROOT/'authorization-v1'
            require(read_small(ROOT/'retry-plan.json')==canonical(report)
                    and read_small(directory/(digest(proposal)+'.json'))==canonical(proposal),'RETRY_APPROVAL_SCOPE')
            live = review.authorized(directory,proposal)
            armed = loads(read_small(fence))
            require(armed['live_profile_sha256']==digest(live) and armed['proposal_sha256']==digest(proposal),
                    'RETRY_APPROVAL_SCOPE')
            return pilot.collect(profile,r,successor,species,audit)
        return retry.gate(args,profile,successor,bundle,r,report,proposal,note,audit)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('operation',choices=['reconcile','review','inventory','propose','approve','dispatch','collect'])
    for flag in ('inventory-sha256','plan-sha256','token','proposal-sha256'):
        parser.add_argument('--'+flag)
    try:
        print(json.dumps(run(parser.parse_args()),sort_keys=True,indent=2))
    except (InputError,OSError,KeyError,IndexError,ValueError,TypeError,EOFError,
            InvalidOperation,subprocess.SubprocessError) as exc:
        sys.exit('STOP '+str(exc))
