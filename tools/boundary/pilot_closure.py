"""Offline replay of the held Job 40093 collection. No dispatch or terminalization."""
import argparse
from decimal import Decimal, Inexact, localcontext
import json
import os
from pathlib import Path
import sys

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.incar import number
from ai_chem_input.paths import inspect, private_dir, read_small
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import field
import open_d_pilot as pilot
import pilot_node as node
import pilot_recovery as recovery
import pilot_retry as retry
import pilot_review as review
import pilot_xml

JOB = '40093'
REPORT = 'closure-40093-v1.json'
QUERIES = tuple(q+'.'+s for q in ('active','detail','qacct') for s in ('json','stdout','stderr'))


def compare(old,new):
    """Compare recorded decimals in POSCAR order. Never infer a pass threshold."""
    atoms = old['species']
    require(atoms and atoms==new['species'] and old['vasp_version']==new['vasp_version']
            and old['vasp_version'] in pilot_xml.VASP_VERSIONS,'CLOSURE_COMPARABILITY')
    for m in (old,new):
        require(m['scf_converged'] is True and m['incar_consistent'] is True and m['xml_complete'] is True
                and m['energies_eV'].keys()==pilot_xml.REQUIRED and len(m['magnetization'])==1
                and len(m['force_vectors_eV_per_A'])==len(atoms),'CLOSURE_SHAPE')
        require(all(number(v)==number(m['final_scf_eV'][k]) for k,v in m['energies_eV'].items()),
                'CLOSURE_ENERGY')
    with localcontext() as ctx:
        ctx.prec = 100
        ctx.traps[Inexact] = True
        def observation(a,b):
            delta = number(b)-number(a)
            return dict(job_40058=a,job_40093=b,delta=str(delta),equal=delta==0)
        energy = {k:observation(old['energies_eV'][k],new['energies_eV'][k]) for k in sorted(pilot_xml.REQUIRED)}
        scf = {k:observation(old[k],new[k]) for k in ('final_iteration_energy_eV','scf_delta_e','scf_delta_eps')}
        magnetic = observation(old['magnetization'][0],new['magnetization'][0])
        rows = []
        squares = []
        maximum = Decimal(0)
        for i,element in enumerate(atoms):
            a,b = (m['force_vectors_eV_per_A'][i] for m in (old,new))
            require(isinstance(a,list) and isinstance(b,list) and len(a)==len(b)==3,'CLOSURE_FORCE')
            delta = [number(y)-number(x) for x,y in zip(a,b)]
            maximum = max(maximum,*map(abs,delta))
            squares.append(sum(d*d for d in delta))
            rows.append(dict(atom=i+1,element=element,job_40058=a,job_40093=b,delta=list(map(str,delta))))
        total = sum(squares)
        ctx.traps[Inexact] = False
        ctx.prec = 34  # Only derived norms and RMS may round.
        forces = dict(equal=maximum==0,atom_count=len(atoms),changed_atoms=sum(d!=0 for d in squares),
                      max_abs_component=str(maximum),max_vector_norm=str(max(squares).sqrt()),
                      rms_component=str((total/(3*len(atoms))).sqrt()),by_atom=rows)
    return dict(direction='40093 minus 40058',energies_eV=energy,electronic_eV=scf,
                total_magnetization_muB=magnetic,forces_eV_per_A=forces,
                equality_scope='Printed decimal values only, same atom order',
                numerical_reproducibility='PROVISIONAL_COMPARISON_ONLY',tolerances=None,
                magnetic_branch='UNRESOLVED',independent_reference='NOT_ESTABLISHED')


def scheduler(audit,profile,r,pins):
    hashes = {k:pins[k]['sha256'] for k in QUERIES}
    ctx = dict(owner=profile['expected_owner']['name'],job=JOB,token=r['token'],query_sha256=hashes)
    record = pilot.science.scheduler_record(audit,ctx)
    require(record['terminal'] and record['failed']==record['exit_status']==0,'CLOSURE_ACCOUNTING')
    acct = pilot.diag.fields(pilot.science.pinned(audit/'qacct.stdout',hashes['qacct.stdout']))
    require(number(acct['ru_wallclock'].removesuffix('s'))==62772,'CLOSURE_WALLCLOCK')
    return dict(terminal=True,failed=record['failed'],exit_status=record['exit_status'])


def archived_collection(root,profile,r,trace,trace_hash,measures):
    paths = sorted(root.glob('plan-review-*/current-production/termination.json'))
    require(paths,'CLOSURE_COLLECTION_MISSING')
    identity = node.plan_identity(r)
    evidence = {}
    # Never pick the newest or most favorable of multiple completed collections.
    for path in paths:
        audit = path.parent
        pins = {k:inspect(audit/k) for k in (*QUERIES,'termination.json','scientific-measurements.json')}
        account = scheduler(audit,profile,r,pins)
        process = dict(status='EXITED',value=0,scope='Bash, launcher, 32 VASP ranks and traced children')
        expected = pilot.science.disposition(account,process)
        expected.update(job=JOB,identity=identity,cleanup=pilot.cleanup_summary(trace),supervisor_failure=None,
                        trace_sha256=trace_hash,output_and_scf='VERIFIED',supervisor_exit='NOT_INDEPENDENTLY_OBSERVED',
                        reference_comparison='UNRESOLVED',scientific_gate='PENDING')
        require(read_small(path)==canonical(expected),'CLOSURE_TERMINATION')
        require(read_small(audit/'scientific-measurements.json',node.LIMIT)==
                canonical(dict(identity,job=JOB,**measures)),'CLOSURE_MEASUREMENTS')
        require(all(inspect(audit/k)==v for k,v in pins.items()),'CLOSURE_COLLECTION_CHANGED')
        evidence[str(audit.relative_to(root))] = pins
    return expected,evidence


def check_release(profile,r,bundle,fence):
    root = recovery.ROOT
    identity = node.plan_identity(r)
    require(r['version']==9 and r['leg']==recovery.LEG and r['scratch_cwd']==bundle.path
            and r['manifest_sha256']==bundle.manifest_sha256 and r['bundle_key']==pilot.derive_bundle_key(bundle,profile)
            and r['request_sha256']==inspect(os.environ['PILOT_REQUEST'])['sha256']
            and r['predecessor_sha256']==recovery.SEALED_PREDECESSOR
            and r['scientific_review_sha256']==recovery.SEALED_REVIEW,'CLOSURE_RELEASE')
    require(read_small(root/(r['leg']+'.qsub.stdout')).strip()==JOB.encode()
            and not read_small(root/(r['leg']+'.qsub.stderr')).strip()
            and read_small(root/'pilot-entered.json')==canonical(dict(token=r['token'],
                release_sha256=identity['release_sha256'])),'CLOSURE_SUBMISSION')
    directory = root/'authorization-v1'
    key = fence['proposal_sha256']  # Already checked by trace_context / verify_fence.
    proposal = loads(pilot.site.checked_bytes(directory/(key+'.json'),key))
    live = review.authorized(directory,proposal)
    require(proposal['controller_sha256']==review.digest(profile) and review.digest(live)==fence['live_profile_sha256']
            and proposal['effective_execution']==review.execution(bundle,live,r)
            and proposal['reference_comparison']=='UNRESOLVED' and proposal['tolerances'] is None
            and fence['ar_detail_policy']==pilot.f.proof(profile,'dialect_evidence','dialect')['ar_detail_policy'],
            'CLOSURE_AUTHORIZATION')
    saved = loads(read_small(root/'retry-plan.json'))
    require(all(saved[k]==v for k,v in identity.items()) and saved['plan_sha256']==fence['approved_plan_sha256']
            and saved['reference_sha256']==proposal['reference_sha256']==fence['reference_sha256']
            and saved['proposed_argv']==fence['argv'] and saved['cwd']==bundle.path
            and saved['walltime']==r['resource_policy'],'CLOSURE_PLAN')
    # No re-build or comparison of node-only Python/system pins to master bytes.
    require(read_small(root/'bin/build.json')==canonical(dict(entry=r['entry'],python_pins=r['python_pins']))
            and inspect(root/'bin/rehearsal-entry')['sha256']==r['entry']['sha256'],'CLOSURE_BUILD')
    pilot.boundary.elf_interpreter(pilot.boundary.verify_pin(r['entry'],owners=(0,1078)),static=True)
    src = root/'bin/src'
    staged = {Path(k):v for k,v in r['python_pins'].items() if src in Path(k).parents}
    require(src/'pilot_node.py' in staged and all(inspect(k)['sha256']==v for k,v in staged.items()),
            'CLOSURE_SOURCE')


def replay(profile):
    root = recovery.ROOT
    fence_path = field.fence_path(profile,recovery.LEG)
    require(root.is_dir() and private_dir(root)==root and not os.path.lexists(fence_path.with_suffix('.terminal')),
            'CLOSURE_SCOPE')
    names = (*node.ARTIFACTS,'pilot-result.json','pilot-entered.json','joined.log','mpi-release.json',
             'intent.draft.json','retry-plan.json','mkl-inventory.json','scientific-review.json','predecessor.json',
             *[recovery.LEG+s for s in ('.id','.qsub.stdout','.qsub.stderr')])
    pins = {name:inspect(root/name) for name in names}
    raw = read_small(fence_path)
    fence = loads(raw)
    r = loads(pilot.site.checked_bytes(root/'mpi-release.json',fence['release_sha256']))
    require(r['version']==9 and r['fence']==str(fence_path) and r['leg']==recovery.LEG,'CLOSURE_SCOPE')
    trace,start,scope,trace_hash = pilot.trace_context(r,JOB)
    plan = pilot.site.candidate(pilot.mpi.CANDIDATE)
    source,species = pilot.original_inputs(profile,plan,os.environ['PILOT_CONFIG'],os.environ['PILOT_REQUEST'],False)
    bundle = retry.fresh_bundle(profile,source,False,fresh=False,leg=recovery.LEG)
    check_release(profile,r,bundle,fence)
    prior = loads(read_small(root/'predecessor.json',node.LIMIT))
    recovery.seal(profile,prior,False)
    previous = loads(pilot.site.checked_bytes(retry.ROOT/'mpi-release.json',node.V8_RELEASE))
    require(previous['scratch_cwd']==prior['cwd']!=bundle.path and previous['token']!=r['token']
            and previous['calculation_key']==r['calculation_key'] and previous['manifest_sha256']==r['manifest_sha256'],
            'CLOSURE_INPUTS')
    node.inputs(previous,False)
    old = recovery.review_outputs(prior,plan,species,publish=False)
    node.inputs(r,False)
    result,view = pilot.verified_execution(r,trace,start,scope)
    risk = pilot.site.numeric_owner(view['runtime_files'][pilot.site.VASP]['components'],node=True)
    require(len(trace['waits'])==67 and 'observation_failure' not in trace
            and trace['integrity']==dict(integrity='OBSERVED_AT_SAMPLES',risk=risk,**pilot.site.STRICT)
            and node.key(start['supervisor']) not in {node.key(w) for w in trace['waits']},'CLOSURE_TRACE')
    runtime = dict(trace['integrity'],node_pins_sha256=review.digest(view['rank_map_pins']),
                   late_files_in_verified_maps=sorted(view['late_pins'].keys() & trace['verified_maps'].keys()),
                   coverage=trace['early']['coverage'],rank_count=len(trace['early']['ranks']))
    joined = read_small(root/'joined.log',128*1024*1024)
    measures = pilot.science.science_measurements(Path(bundle.path),dict(plan,cwd=bundle.path),species,joined)
    require(result['outputs']==measures['outputs'],'PILOT_OUTPUT_DRIFT')
    disposition,audits = archived_collection(root,profile,r,trace,trace_hash,measures)
    require(measures['iterations']==27 and measures['final_algorithm']=='DAV'
            and number(measures['final_iteration_energy_eV'])==Decimal('-430.082895180')
            and number(measures['scf_delta_e'])==Decimal('-0.50528E-06')
            and number(measures['scf_delta_eps'])==Decimal('-0.19247E-06')
            and list(map(number,measures['magnetization']))==[Decimal('8.0000')],'CLOSURE_JOB_OBSERVATIONS')
    comparison = compare(old['measurements'],measures)
    require(read_small(fence_path)==raw and all(inspect(root/k)==v for k,v in pins.items())
            and not os.path.lexists(root/'pilot-failure.json'),'CLOSURE_CHANGED')
    return dict(kind='open_d_offline_closure_v1',job=JOB,fence_sha256=sha256(raw),artifacts=pins,audits=audits,
                collector=disposition,allocation=scope,admission=fence['admission'],wallclock_seconds=62772,
                runtime_integrity=runtime,
                predecessor_job=recovery.JOB,predecessor_execution=old['execution_acceptance'],
                predecessor_output_validity=old['scientific_output_validity'],comparison=comparison,
                final_scientific_acceptance='PENDING',**pilot.site.STRICT)


def run():
    profile = pilot.f.offline_profile()
    with global_lock(profile['roots']['lock']):
        report = replay(profile)
        path = recovery.ROOT/REPORT
        digest = pilot.immutable(path,report)
        comparison = report['comparison']
        return dict(report=str(path),sha256=digest,job=JOB,offline_replay='VERIFIED',
                    runtime_integrity=report['runtime_integrity'],predecessor_execution=report['predecessor_execution'],
                    collector=report['collector'],comparison=dict(comparison,forces_eV_per_A={
                        k:v for k,v in comparison['forces_eV_per_A'].items() if k!='by_atom'}),**pilot.site.STRICT)


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        print(json.dumps(run(),sort_keys=True,indent=2))
    except (InputError,OSError,ArithmeticError,ValueError,KeyError,IndexError,TypeError,AttributeError) as exc:
        sys.exit('STOP '+str(exc))
