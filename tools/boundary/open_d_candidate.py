"""Master-only production candidate preparation. Stdout only. Never dispatches."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

import review_39682 as review
from build_handoff_header import header
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.incar import parse_incar
from ai_chem_input.paths import inspect, read_small, safe_path
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import boundary
from ai_chem_input.submission.handoff import read_handoff_policy
from ai_chem_input.submission.identity import derive_calculation_key
from ai_chem_input.submission.models import checked
from ai_chem_input.submission.preflight import (check_profile_reference, execution_report, load_request,
                                                 reject_used, verify_request_bundle)

MODE = 'node134_open_d_candidate_v1'
MPI = '/opt/mpi/intel-14.0.3/openmpi-1.10.7/bin/mpirun'
VASP = '/opt/vasp/vasp.5.4.4/bin/vasp_ncl'


def diagnostic(base, config, archived):
    raw = read_small(archived, 8*1024*1024)
    saved = loads(raw)
    profile = loads(read_small(config))['profile']
    fresh = review.replay(base,profile)
    # Scheduler log retention can change since replay. Compare every other field.
    require(set(saved) == set(fresh) and all(saved[k] == v for k,v in fresh.items()
            if k != 'scheduler_records'), 'OPEN_D_REVIEW_CHANGED')
    dims = fresh['dimensions']
    require(dims['path']['classification'] == review.ALLOC and
            len(dims['signals']['changes']) == 16 and
            all(v['direct']['blocked'] == v['ordinary']['blocked'] and
                {v['direct']['disposition'],v['ordinary']['disposition']} == {'caught','default'}
                for v in dims['signals']['changes'].values()), 'OPEN_D_SIGNAL_OR_PATH_REVIEW')
    fence = loads(review.pinned(review.field.fence_path(profile,review.LEG),review.FENCE))
    binding = loads(review.pinned(base/'handoff-node134-direct-wait-after-39677/transition.json',fence['transition_sha256']))
    bootstrap = binding['bootstrap']
    require(bootstrap['job'] == '39669' and bootstrap['external_count'] == 185 and
            bootstrap['external_pins_sha256'] == 'e2d21b26aaa0b72b45ee5aef5a37026314c51f6ac21950db9ce4b5476bda6896',
            'OPEN_D_BOOTSTRAP')
    historical = loads(review.pinned(base/'handoff-node134-direct-wait-after-39677/recovery-policy.json',
                                     binding['policy_sha256']))
    pins = loads(review.pinned(base/'handoff-node134-bootstrap-v3/bootstrap-pins.candidate.json',
                               bootstrap['external_pins_sha256']))
    require(len(pins) == 185 and all(pin in historical['bootstrap_files'] for pin in pins),'OPEN_D_BOOTSTRAP')
    runtime = {key:historical[key] for key in ('python','source_root','shell','loader','active_jobs','spool_uid',
                                                'uid','cluster_root','cell','arch','cwd','library_path')}
    fixed = historical['fixed_environment']
    runtime['cwd_keys'] = [k for k in ('SGE_CWD_PATH','SGE_O_WORKDIR') if k in fixed]
    require(all(fixed[k] == historical['cwd'] for k in runtime['cwd_keys']), 'OPEN_D_ENVIRONMENT')
    runtime['fixed_environment_sha256'] = sha256(canonical(fixed))
    runtime['wrapper'] = historical['executables']['rsh']
    runtime['bootstrap_files_sha256'] = sha256(canonical(sorted(historical['bootstrap_files'],key=lambda p:p['path'])))
    return dict(runtime=runtime,job='39682',record_sha256=sha256(raw),pins=fresh['pins'],bootstrap=bootstrap,
                status='INDEPENDENT_BASH_EXIT_MEASURED',collection='REJECTED',
                termination=fresh['termination'],child=fresh['child'],scheduler=fresh['scheduler'],
                argv=dims['argv'],environment=dims['environment'],fds=dims['fds'],signals=dims['signals'],
                startup=fresh['startup'],process_scope='diagnostic Bash child',accounting_exception=False)


def script_review(raw, vasp=VASP):
    """Recognize only simple literal scripts; always retain all physical lines for private review."""
    lines = raw.decode('utf-8').split('\n')
    body = [(i,s.strip(' \t')) for i,s in enumerate(lines,1) if s.strip(' \t') and not s.lstrip(' \t').startswith('#')]
    # No general shell parsing or evaluation. Only these positive forms establish a static finding.
    slots = r'(?:"\$NSLOTS"|\$NSLOTS|"\$\{NSLOTS\}"|\$\{NSLOTS\}|32)'
    machines = r'(?:"\$\{TMPDIR\}/machines"|\$\{TMPDIR\}/machines|"\$TMPDIR/machines"|\$TMPDIR/machines)'
    launch = re.compile(r'(exec[ \t]+)?(?P<mpi>'+re.escape(MPI)+r'|mpirun)\s+-np\s+'+slots+r'[ \t]+-machinefile[ \t]+'+machines+
                        r'[ \t]+'+re.escape(vasp)+r'(?:[ \t]+>[ \t]*[A-Za-z0-9_.-]+)?')
    matches = [(n,s) for n,s in body if launch.fullmatch(s)]
    state = 'SHELL_CONTROL_FLOW_UNRESOLVED'
    if (len(matches) == 1 and lines[0] == '#!/bin/bash' and '\r' not in raw.decode('utf-8')
            and all(not line.rstrip().endswith('\\') for line in lines)):
        n,command = matches[0]
        # Only comments, blank lines and literal positive thread exports may precede this command.
        simple = all(re.fullmatch(r'export (?:MKL|OMP)_NUM_THREADS=[1-9][0-9]*',s) for i,s in body if i < n)
        tail = [s for i,s in body if i > n]
        if simple:
            if command.startswith('exec ') or command.startswith('exec\t'):
                state = 'EXEC_REPLACES_BASH_ON_SUCCESS'
            elif not tail:
                state = 'FINAL_SIMPLE_COMMAND'
            elif tail == ['exit 0']:
                state = 'LAUNCHER_FAILURE_MASKED_BY_EXIT_ZERO'
            elif tail == ['exit $?'] or tail == ['exit "$?"']:
                state = 'EXPLICIT_LAUNCHER_STATUS'
            elif tail and all(re.fullmatch(r'echo [A-Za-z0-9 _.-]+',s) or s == 'date' for s in tail):
                state = 'TRAILING_COMMAND_SUPPLIES_FINAL_STATUS'
    return dict(sha256=sha256(raw),source_lines=lines,recognized_launcher_lines=[n for n,_ in matches],
                launcher_spellings=[launch.fullmatch(s)['mpi'] for _,s in matches],
                static_status=state, runtime_invocation='UNOBSERVED',
                variable_mentions={key:[i for i,s in enumerate(lines,1) if key in s]
                                   for key in ('SHELL','JOB_SCRIPT','$0','${0}')},
                helper_variable_use='UNVERIFIED')


def master_executable(path):
    result = dict(spelling=path,scope='master_static_only')
    try:
        target = boundary.protected_target(path)
        require(os.access(target,os.X_OK),'OPEN_D_EXECUTABLE')
        pin = inspect(target)
        result.update(canonical_path=str(target),sha256=pin['sha256'])
        needed = set()
        loader = boundary.elf_interpreter(target,needed=needed)
        require(loader and inspect(target) == pin,'OPEN_D_ELF')
        result.update(interpreter=loader,needed=sorted(needed),status='INSPECTED')
    except (InputError,OSError,ValueError) as exc:
        result.update(status='UNVERIFIED',issue=getattr(exc,'code',type(exc).__name__))
    return result


def seconds(value):
    if not value or not re.fullmatch(r'[0-9]{1,4}:[0-5][0-9]:[0-5][0-9]',value):
        return None
    h,m,s = map(int,value.split(':'))
    return (3600*h+60*m+s) or None


def prepare(config_path, request_path):
    config_raw = read_small(config_path)
    config = loads(config_raw)
    profile = config['profile']
    checked(config,'draft_config' if profile['approval']['reviewer'] is None else 'config')
    require(profile.get('live_enabled') is False,'OPEN_D_OFFLINE_ONLY')
    request = load_request(request_path)
    check_profile_reference(request,profile)
    bundle = verify_request_bundle(request,config)
    reject_used(bundle)
    manifest = loads(bundle.manifest_json)
    site = loads(bundle.resolved_json)
    root = Path(bundle.path)
    vasp = site['profile']['vasp']['path']
    require(site['protocol']['recipe'] == 'open_d_v1' and site['material']['formula'] == 'CaCu(SeO3)2'
            and site['template']['shell_class'] == site['protocol']['shell_class'] == 'd'
            and manifest['identity']['stage_id'] == 's01_e6' and manifest['restart'] is None
            and Path(vasp).is_absolute() and Path(vasp).name == 'vasp_ncl' and site['profile']['vasp']['version'] == '5.4.4'
            and manifest['run_script']['mode'] == 'preserve_source' and manifest['run_script']['byte_identical'],
            'OPEN_D_SCOPE')
    raw = read_small(root/'run.sh')
    require(sha256(raw) == manifest['run_script']['source_sha256'], 'OPEN_D_SCRIPT')
    script = script_review(raw,vasp)
    wall = site['profile']['runtime']['walltime']
    scheduler_wall = profile.get('site_options',{}).get('walltime')
    timeout = seconds(wall) if wall == scheduler_wall else None
    tags = parse_incar(read_small(root/'INCAR')).tags
    return dict(mode=MODE,version=1,dispatch_allowed=False,scientific_gate='PENDING',
                config_sha256=sha256(config_raw),request=request,calculation_key=derive_calculation_key(bundle),
                identity=manifest['identity'],manifest_sha256=bundle.manifest_sha256,
                inputs=manifest['generated_files'],science_identity=manifest['science_identity'],
                cwd=bundle.path,fresh_directory_check='VERIFIED_AT_PREPARATION',
                host='node134',queue='all.q',pe='mpi_32',slots=32,quota=320,ar=False,
                shell='/bin/bash',entry_shell_environment='/bin/csh',launcher=MPI,vasp=vasp,
                launcher_basis='operator-reported installation; compare with source and actual ordered node lookup',
                job_path=profile.get('job_path'),script=script,
                execution_review=execution_report(bundle,profile),runtime_walltime=wall,
                scheduler_walltime=scheduler_wall,production_wall_seconds=timeout,
                master_executables={key:master_executable(path) for key,path in [('mpirun',MPI),('vasp_ncl',vasp)]},
                expected_outputs=['OUTCAR','OSZICAR','vasprun.xml'],
                protocol_incar=tags,required_criteria=['complete_well_formed_outputs','same_input_identity',
                'static_scf_converged_at_registered_EDIFF','finite_energy_forces_and_applicable_magnetism',
                'reviewed_reference_and_tolerances','all_ranks_terminal_no_survivors'],
                scientific_reference=None,scientific_tolerances=None,
                blockers=['PRODUCTION_RELEASE_PENDING','MPI_CHAIN_AND_RANK_CLEANUP_UNVERIFIED',
                          'OUTPUT_AND_SCIENTIFIC_REVIEW_PENDING']+([] if timeout else ['PRODUCTION_WALLTIME_UNREVIEWED']))


def build_header(plan, plan_sha, policy, policy_sha):
    require(plan['mode'] == MODE and plan['dispatch_allowed'] is False and plan['scientific_gate'] == 'PENDING'
            and policy['mode'] == 'single_user_handoff_v1' and policy['host'] == plan['host'] == 'node134'
            and policy['cwd'] == plan['cwd'] and policy['manifest_sha256'] == plan['manifest_sha256']
            and policy['script_sha256'] == plan['script']['sha256'] and policy['job_path'] == plan['job_path']
            and policy['fixed_environment'].get('SHELL') == '/bin/csh' and policy['preload'] is None
            and policy['shell']['path'] == os.path.realpath('/bin/bash')
            and all(policy['executables'][k]['path'] == os.path.realpath(plan[key])
                    for k,key in [('mpirun','launcher'),('vasp_ncl','vasp')]), 'OPEN_D_POLICY')
    baseline = plan['diagnostic']['runtime']
    require(all(policy[k] == v for k,v in baseline.items() if k not in ('bootstrap_files_sha256','fixed_environment_sha256','cwd_keys','cwd','wrapper')) and
            sha256(canonical(sorted(policy['bootstrap_files'],key=lambda p:p['path']))) ==
            baseline['bootstrap_files_sha256'], 'OPEN_D_RELEASE_CHANGED')
    require(policy['executables']['rsh'] == baseline['wrapper'], 'OPEN_D_WRAPPER_CHANGED')
    fixed = dict(policy['fixed_environment'])
    for key in baseline['cwd_keys']:
        require(fixed.get(key) == plan['cwd'],'OPEN_D_ENVIRONMENT')
        fixed[key] = baseline['cwd']
    require(sha256(canonical(fixed)) == baseline['fixed_environment_sha256'],'OPEN_D_ENVIRONMENT')
    limit = plan['production_wall_seconds']
    require(type(limit) is int and limit > 0 and limit == seconds(plan['runtime_walltime']) ==
            seconds(plan['scheduler_walltime']), 'OPEN_D_WALLTIME_UNREVIEWED')
    operands = []
    for role,key in [('mpirun','launcher'),('vasp_ncl','vasp')]:
        pin = policy['executables'][role]
        operands.append('    {'+', '.join(json.dumps(v) for v in (plan[key],pin['path'],pin['sha256']))+'},')
    native_operands = ('static const struct { const char *spelling, *path, *sha; } production_operands[] = {\n'
                       +'\n'.join(operands)+'\n};\n')
    return ('#define OPEN_D_CANDIDATE_V1 1\nstatic const unsigned int production_wall_seconds = '+str(limit)+
            ';\nstatic const char production_candidate_sha[] = '+json.dumps(plan_sha)+';\n'+native_operands+header(policy,policy_sha))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--field-config',required=True)
    parser.add_argument('--node-field',type=Path,required=True)
    parser.add_argument('--review',required=True)
    parser.add_argument('--diagnostic-only',action='store_true')
    parser.add_argument('--config')
    parser.add_argument('--request')
    parser.add_argument('--header-policy',help='Optional existing production node runtime policy')
    parser.add_argument('--policy-sha256')
    parser.add_argument('--candidate-sha256',help='digest of the existing reviewed candidate.json')
    args = parser.parse_args()
    require(bool(args.header_policy) == bool(args.policy_sha256) == bool(args.candidate_sha256),'OPEN_D_POLICY')
    finding = diagnostic(safe_path(args.node_field),args.field_config,args.review)
    if args.diagnostic_only:
        require(not (args.config or args.request or args.header_policy),'OPEN_D_ARGUMENTS')
        print(json.dumps(dict(version=1,scientific_gate='PENDING',dispatch_allowed=False,diagnostic=finding),
                         indent=2,sort_keys=True))
        return
    require(args.config and args.request,'OPEN_D_ARGUMENTS')
    plan = prepare(args.config,args.request)
    plan['diagnostic'] = finding
    encoded = json.dumps(plan,sort_keys=True,indent=2,allow_nan=False)+'\n'
    if args.header_policy:
        require(sha256(encoded.encode()) == args.candidate_sha256,'OPEN_D_CANDIDATE_CHANGED')
        policy = read_handoff_policy(args.header_policy,args.policy_sha256)
        print(build_header(plan,sha256(encoded.encode()),policy,args.policy_sha256))
    else:
        sys.stdout.write(encoded)


if __name__ == '__main__':
    try:
        main()
    except (InputError,OSError,ValueError,KeyError,TypeError,IndexError) as error:
        sys.exit('STOP '+str(error))
