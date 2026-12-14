"""Master-only release, admission and collection for the existing single MPI draft."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import field_rehearsal as f
import field_diagnostic as diag
import open_d_site as site
import mpi_integrity as integrity
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import inspect, read_small, private_dir, fsync_dir
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import boundary, field
from ai_chem_input.submission.sge import command, command_digest

SITE = '74cf5eff01c33a5682745afe24b1575b2a08050280e01bb9bfe8bf0fae04d9f3'
DRAFT = '181841d6628138e6e55b619e563f30fac46fcb856995d303565bdbe33ce711e8'
TOKEN = '367e645d9d1e4c94b00108bbab7fab7c'
WITNESS = site.WITNESS_SOURCE
TOOLS = Path(__file__).resolve().parent
BASE = Path.home()/'AI-Chem-runtime/evidence/step1-3-d'
ROOT = BASE/'open-d-mpi-rehearsal-v1'
CANDIDATE = BASE/'open-d-review.B5Ge0zw1/candidate.json'
LEG = field.MPI_LEG
SOURCES = ('open_d_site.py','mpi_supervisor.py','mpi_trace.py','mpi_integrity.py')
MODULES = ('__init__','config','errors','paths','provenance','submission/__init__','submission/boundary',
           'submission/field','submission/handoff','submission/models','submission/sge')


def original(profile):
    draft = loads(site.checked_bytes(ROOT/'intent.draft.json',DRAFT))
    paths = [p for p in BASE.glob('open-d-site-review.*/site.json') if inspect(p)['sha256'] == SITE]
    require(paths,'MPI_SITE_REVIEW_MISSING')
    saved = loads(site.checked_bytes(paths[0],SITE))
    scripts = site.diagnostic_bodies(ROOT/'bin/mpi-witness')
    require(draft['leg'] == LEG and draft['token'] == TOKEN and draft['candidate_sha256'] == site.CANDIDATE
            and draft['site_plan_sha256'] == sha256(canonical(saved)) and draft['dispatch_allowed'] is False
            and draft['fence'] == str(field.fence_path(profile,LEG)) and set(draft['history']) == set(site.JOBS)
            and draft['diagnostic_scripts'] == scripts and draft['rehearsal']['rank_source_sha256'] == WITNESS
            and saved['accounting'] == 'ACCOUNTING_DISAGREEMENT','MPI_DRAFT_BINDING')
    for case,body in scripts.items():
        site.checked_bytes(ROOT/(case+'.bash'),sha256(body.encode()))
    site.checked_bytes(TOOLS/'open_d_mpi_probe.c',WITNESS)
    plan = site.candidate(CANDIDATE)
    current = site.dossier(CANDIDATE)
    for name in (site.MPI,site.VASP):
        obj = current['objects'][name]
        require('issue' not in obj,'MPI_MASTER_ELF',obj.get('detail',name))
        old = saved['objects'][name]
        rows = [{k:v for k,v in r.items() if k != 'effective_writable'} for r in obj['components']]
        require(rows == old['components'] and obj['sha256'] == old['sha256'] and obj['elf'] == old['elf'],
                'MPI_MASTER_IDENTITY',name)
    runtime = plan['diagnostic']['runtime']
    prior = current['prior_runtime']
    policy = loads(site.checked_bytes(BASE/'node-field/handoff-node134-direct-wait-after-39677/recovery-policy.json',
                                      prior['policy_sha256']))
    require(runtime['fixed_environment_sha256'] == sha256(canonical(policy['fixed_environment']))
            and policy['fixed_environment']['SHELL'] == '/bin/csh' and
            all(policy['fixed_environment'][k] == runtime['cwd'] for k in runtime['cwd_keys']),'MPI_FIXED_ENVIRONMENT')
    require(profile['job_path'] == prior['job_path'] and runtime['uid'] == os.getuid() == 1078
            and profile['slots'] == 32 and profile['user_quota_slots'] == 320 and not profile['live_enabled']
            and profile.get('advance_reservation_policy','disabled') == 'disabled','MPI_PROFILE_SCOPE')
    return draft,policy,runtime


def sources():
    result = {name:TOOLS/name for name in SOURCES}
    for name in MODULES:
        relative = 'ai_chem_input/'+name+'.py'
        result[relative] = TOOLS.parents[1]/'src'/relative
    return result


def python_pins(python,stage,policy):
    # Exercise imports in the isolated interpreter. Only the private Python tree
    # and the new ctypes dependency may supplement the archived node pins.
    probe = """
import sys,os,json
sys.path.insert(0,sys.argv[1])
import mpi_supervisor
files = set()
for m in list(sys.modules.values()):
    for attr in ('__file__','__cached__'):
        name = getattr(m,attr,None)
        if name and os.path.isfile(name):
            files.add(os.path.realpath(name))
for line in open('/proc/self/maps'):
    name = line.split()[-1]
    if os.path.basename(name).startswith('libffi.so'):
        files.add(os.path.realpath(name))
print(json.dumps(sorted(files)))
"""
    output = subprocess.check_output([python,'-I','-S','-B','-c',probe,str(stage)],env={'LC_ALL':'C'},timeout=20)
    pins = {p['path']:p['sha256'] for p in [policy['python'],*policy['bootstrap_files']]}
    for name in loads(output):
        path = Path(name)
        if stage in path.parents:
            continue
        require(Path(python).parent.parent in path.parents or path.name.startswith('libffi.so'),'MPI_IMPORT_SCOPE',name)
        digest = inspect(boundary.trusted_path(path,(0,1078)))['sha256']
        require(pins.setdefault(name,digest) == digest,'MPI_IMPORT_CHANGED',name)
    return pins


def header(root,python,pins):
    source = root/'bin/src'
    values = dict(job_cwd=str(root),python=python,token=TOKEN,manifest=str(root/'mpi-release.json'),
                  supervisor=str(source/'mpi_supervisor.py'),source=str(source),
                  preload_path='',preload_digest='',cache_digest='',config_digest='')
    lines = ['static const uid_t job_uid = 1078;']
    lines.extend('static char '+name+'[] = '+json.dumps(value)+';' for name,value in values.items())
    lines.append('static const struct file_pin release[] = {')
    lines.extend('    {'+json.dumps(name)+','+json.dumps(digest)+'},' for name,digest in sorted(pins.items()))
    return ('\n'.join(lines)+'\n};\n').encode()


def compiler_identity(path):
    with site.operand_context(path):
        target = boundary.protected_target(path)
        return dict(path=str(path),canonical=str(target),sha256=inspect(target)['sha256'])


def compile_witness(stage):
    source = TOOLS/'open_d_mpi_probe.c'
    site.checked_bytes(source,WITNESS)
    witness = stage/'mpi-witness'
    env = integrity.compiler_environment()
    wrapper = compiler_identity(integrity.MPICC)
    gcc = compiler_identity(env['OMPI_CC'])
    version = subprocess.check_output([gcc['path'],'-dumpversion'],env=env,timeout=10).decode('ascii').strip()
    require(version == '4.4.7','MPI_GCC_VERSION',version)
    show = subprocess.check_output([wrapper['path'],'-show'],env=env,timeout=10)
    f.save(stage/'compiler.txt',show)
    require(show.split()[:1] == [os.fsencode(gcc['path'])],'MPI_WRAPPER_COMPILER',repr(show))
    argv = [wrapper['path'],*integrity.WITNESS_FLAGS,str(source),'-o',str(witness)]
    subprocess.run(argv,env=env,check=True,umask=0o077)
    site.checked_bytes(source,WITNESS)
    require(wrapper == compiler_identity(wrapper['path']) and gcc == compiler_identity(gcc['path']),
            'MPI_COMPILER_CHANGED')
    record = dict(wrapper=wrapper,gcc=gcc,version=version,show=show.decode('ascii'),argv=argv,
                  environment=env,source_sha256=WITNESS,binary_sha256=inspect(witness)['sha256'])
    f.save(stage/'compiler.json',canonical(record))
    integrity.check_compiler(record,witness)
    return record


def build(policy,runtime):
    stage = Path(tempfile.mkdtemp(dir=ROOT,prefix='build-'))
    src = private_dir(stage/'src')
    for name,path in sources().items():
        dest = src/name
        private_dir(dest.parent)
        f.save(dest,read_small(path))
    python = runtime['python']['path']
    boundary.verify_pin(runtime['python'],owners=(0,1078))
    pins = python_pins(python,src,policy)
    for name in sources():
        pins[str(ROOT/'bin/src'/name)] = inspect(src/name)['sha256']
    f.save(stage/'mpi_release.h',header(ROOT,python,pins))
    static = Path.home()/'apps/glibc-static-2.12-1.209.el6/usr/lib64'
    require(static.is_dir(),'MPI_STATIC_LIBRARIES')
    entry = stage/'rehearsal-entry'
    subprocess.run(['cc','-std=c99','-Wall','-Wextra','-Werror','-static','-L'+str(static),'-I'+str(stage),
                    str(TOOLS/'mpi_entry.c'),'-o',str(entry)],env=dict(os.environ,LIBRARY_PATH=str(static)),check=True)
    boundary.elf_interpreter(entry,static=True)
    witness = stage/'mpi-witness'
    with site.operand_context(witness):
        provenance = compile_witness(stage)
    def pin(path):
        return dict(path=str(ROOT/'bin'/path.name),sha256=inspect(path)['sha256'])
    result = dict(entry=pin(entry),witness=pin(witness),python_pins=pins,compiler=provenance,
                  **integrity.inventory(witness,policy,provenance))
    f.save(stage/'build.json',canonical(result))
    require(not os.path.lexists(ROOT/'bin'),'MPI_BUILD_EXISTS')
    stage.rename(ROOT/'bin')
    fsync_dir(ROOT)
    return result


def deployment(profile,policy,runtime,prepare):
    dest = ROOT/'mpi-release.json'
    if prepare and not os.path.lexists(ROOT/'bin'):
        build(policy,runtime)
    built = loads(read_small(ROOT/'bin/build.json',16*1024*1024))
    for name,path in sources().items():
        staged = ROOT/'bin/src'/name
        require(inspect(path)['sha256'] == inspect(staged)['sha256'] == built['python_pins'][str(staged)],
                'MPI_SOURCE_CHANGED')
    entry = boundary.verify_pin(built['entry'],owners=(0,1078))
    boundary.elf_interpreter(entry,static=True)
    with site.operand_context(built['witness']['path']):
        witness = boundary.verify_pin(built['witness'],owners=(0,1078))
    require(entry == ROOT/'bin/rehearsal-entry' and witness == ROOT/'bin/mpi-witness','MPI_BUILD_PATH')
    integrity.verify_witness(built)
    provenance = built['compiler']
    require(provenance['argv'][4] == str(TOOLS/'open_d_mpi_probe.c') and
            provenance['wrapper'] == compiler_identity(integrity.MPICC) and
            provenance['gcc'] == compiler_identity('/usr/bin/gcc'),'MPI_COMPILER_CHANGED')
    integrity.measure(built['runtime_files'])
    integrity.verify_components(built)
    st = ROOT.stat()
    client = {key:profile[key] for key in ('qsub_path','qsub_timeout_seconds','sge_client_env')}
    release = dict(built,client=client,version=2,integrity_model='numeric_owner_v2',candidate=str(CANDIDATE),candidate_sha256=site.CANDIDATE,
                   site_sha256=SITE,draft=str(ROOT/'intent.draft.json'),draft_sha256=DRAFT,token=TOKEN,
                   job_path=policy['job_path'],runtime=runtime,bash_closure=policy['dependencies']['shell'],
                   fixed_environment=policy['fixed_environment'],node_cache_sha256=policy['cache_sha256'],
                   cwd_identity=[st.st_dev,st.st_ino],scratch_cwd=str(ROOT),
                   rqs_sha256=profile['scheduler_rqs_evidence']['sha256'],dialect_sha256=profile['dialect_evidence']['sha256'],
                   historical_39682='ACCOUNTING_DISAGREEMENT',**site.STRICT)
    if prepare and not os.path.lexists(dest):
        f.save(dest,canonical(release))
    require(read_small(dest,16*1024*1024) == canonical(release),'MPI_RELEASE_CHANGED')
    return release


def spec_for(profile,release):
    require(profile.get('advance_reservation_policy','disabled') == 'disabled' and
            release['token'] == TOKEN and release['draft_sha256'] == DRAFT,'MPI_COMMAND_SCOPE')
    argv = site.rehearsal_argv(release)
    require(all(profile[k] == v for k,v in release['client'].items()) and release['scratch_cwd'] == str(ROOT),
            'MPI_CLIENT_CHANGED')
    return command(profile,'qsub',ROOT,argv[1:])


def collect(profile,release,spec):
    fence = loads(read_small(field.fence_path(profile,LEG)))
    digest = sha256(canonical(release))
    require(fence['token'] == TOKEN and fence['release_sha256'] == digest and
            fence['command_digest'] == command_digest(spec) and fence['argv'] == list(spec.argv),'MPI_COLLECTION_FENCE')
    job = read_small(ROOT/(LEG+'.id')).decode()
    require(job.isdecimal() and job not in site.JOBS and read_small(ROOT/(LEG+'.qsub.stdout')).strip() == job.encode(),
            'MPI_COLLECTION_ID')
    audit = Path(tempfile.mkdtemp(dir=ROOT,prefix='collection-'))
    diag.verify_absent(profile,audit,job,TOKEN)
    acct = diag.accounting(diag.query(profile,audit,'qacct',['-j',job],'qacct'),profile,job,TOKEN)
    result = loads(read_small(ROOT/'mpi-result.json'))
    require(result['release_sha256'] == digest and result['allocation']['job'] == job and
            result['token'] == TOKEN and result['measurement'] == 'MPI_REHEARSAL_OBSERVED','MPI_COLLECTION_SCOPE')
    from mpi_supervisor import ARTIFACTS, verify_map_coverage, verify_termination
    required = set(ARTIFACTS)
    require(set(result['evidence']) == required and not os.path.lexists(ROOT/'mpi-failure.json') and
            all(inspect(ROOT/name)['sha256'] == result['evidence'][name] for name in required) and
            result['evidence']['runtime.before'] == result['evidence']['runtime.after'] and
            result['evidence']['mca.before.json'] == result['evidence']['mca.after.json']
            == sha256(canonical(release['mca_inventory'])),'MPI_COLLECTION_EVIDENCE')
    start = loads(read_small(ROOT/'mpi-start.json'))
    require(start['token'] == TOKEN and start['job'] == job and start['release_sha256'] == digest
            and result['allocation']['entry'] == list(spec.argv[-3:]),'MPI_COLLECTION_SCOPE')
    rows = loads(read_small(ROOT/'rank-manifest.json'))
    for case in ('rank-failure','signal'):
        receipt = loads(read_small(ROOT/(case+'.wait.json'),32*1024*1024))
        require(receipt['release_sha256'] == digest and receipt['allocation'] == rows['allocation'] == result['allocation']
                and receipt['case'] == case and receipt['manifest'] == DRAFT,'MPI_RECEIPT_SCOPE')
        require(receipt['supervisor'] == start['supervisor'],'MPI_SUPERVISOR_CHANGED')
        verify_map_coverage(receipt)
        ranks = {}
        for i in range(32):
            path = ROOT/'rank-evidence'/('%s-%s-%02d'%(TOKEN,case,i))
            raw = site.checked_bytes(path,rows['cases'][case]['rank_sha256'][str(i)])
            ranks[i] = site.rank_snapshot(raw,case,i,result['allocation'],site.library_environment(site.INTEL)['post_script'])
        require(verify_termination(receipt,case,ranks,release['witness']['path'],release['runtime']['shell']['path'])
                == result['results'][case],'MPI_RECEIPT_REPLAY')
    report = dict(job=job,token=TOKEN,accounting=acct,results=result['results'],historical_39682='ACCOUNTING_DISAGREEMENT',
                  supervisor_exit='NOT_INDEPENDENTLY_OBSERVED',**site.STRICT)
    f.save(audit/'summary.json',canonical(report))
    require((acct['failed'],acct['exit_status']) == ('0','0'),'MPI_SCHEDULER_FAILURE')
    return report


def run(args):
    profile = f.offline_profile()
    with global_lock(profile['roots']['lock']):
        private_dir(ROOT)
        draft,policy,runtime = original(profile)
        if args.operation == 'collect':
            release = deployment(profile,policy,runtime,False)
            return collect(profile,release,spec_for(profile,release))
        history,audit = site.reconcile(profile,ROOT)
        require(history == draft['history'],'MPI_HISTORICAL_CHANGE')
        require(profile['queue_pending_policy'] == 'single_job_pilot','ADMISSION_POLICY_UNVERIFIED')
        require(not any(os.path.lexists(ROOT/p) for p in ('joined.log','mpi-start.json','rank-evidence',LEG+'.id',
                LEG+'.qsub.stdout',LEG+'.qsub.stderr','mpi-result.json','mpi-failure.json')),'MPI_PRIOR_ATTEMPT')
        f.proof(profile,'scheduler_rqs_evidence','rqs')
        ar = f.proof(profile,'dialect_evidence','dialect')['ar_detail_policy']
        release = deployment(profile,policy,runtime,args.operation == 'prepare')
        spec = spec_for(profile,release)
        digest = sha256(canonical(release))
        plan = dict(token=TOKEN,draft_sha256=DRAFT,release_sha256=digest,command_digest=command_digest(spec),
                    terminal_jobs=history,**site.STRICT)
        confirmation = sha256(canonical(plan))
        if args.operation == 'submit':
            require(args.confirm_token == TOKEN and args.confirm_plan == confirmation,'FIELD_OPERATOR_CONFIRMATION')
            scope = dict(release_sha256=digest,draft_sha256=DRAFT,terminal_jobs=history,plan_sha256=confirmation)
            f._admit_and_dispatch_locked(ROOT,profile,LEG,TOKEN,spec,scope)
            return dict(dispatched=True,**site.STRICT)
        runner = f.BoundedRunner(profile)
        store = f.SubmissionStore(profile)
        store.guard()
        observed = f.snapshot(profile,runner,spec.cwd,time.monotonic()+profile['worker_budget_seconds'],ar)
        admission = f.check_admission(observed,store.all_intents(),profile)
        report = dict(plan,plan_sha256=confirmation,admission=admission,fence_state='UNARMED',argv=spec.argv)
        f.save(audit/'mpi-plan.json',canonical(report))
        return dict(report,audit=str(audit))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=['prepare','plan','submit','collect'])
    parser.add_argument('--confirm-token')
    parser.add_argument('--confirm-plan')
    try:
        print(json.dumps(run(parser.parse_args()),indent=2,sort_keys=True))
    except (InputError,KeyError,OSError,ValueError,subprocess.SubprocessError) as exc:
        sys.exit('STOP '+str(exc))
