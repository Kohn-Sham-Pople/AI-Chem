"""Master-only release, admission and collection for the existing single MPI draft."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid

import field_rehearsal as f
import field_diagnostic as diag
import open_d_site as site
import mpi_integrity as integrity
import mpi_node_runtime as node_runtime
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
ROOT = BASE/site.MPI_ROOT
RECOVERY_ROOT = BASE/site.MPI_RECOVERY_ROOT
RECOVERY_LEG = field.MPI_RECOVERY_LEG
CWD_RECOVERY_ROOT = BASE/site.MPI_CWD_RECOVERY_ROOT
CWD_RECOVERY_LEG = field.MPI_CWD_RECOVERY_LEG
CWD_JOB = '39918'
RUNTIME_JOB = '40016'
RANK_JOB = '40050'
RANK_RECOVERY_ROOT = BASE/site.MPI_RANK_RECOVERY_ROOT
RANK_RECOVERY_LEG = field.MPI_RANK_RECOVERY_LEG
RANK_PRIOR_SOURCE = {
    'mpi_supervisor.py':'e710a45923041c1ae5e0c92b9fd8d7894ee44043083ac0efff236aaa81699a38',
    'mpi_trace.py':'6e8d2db2fb36275de88886a5fc7d94627631a639d75ea04da9b05124fe1777fa',
    'mpi_node_runtime.py':'cb43b570d58df9f2bcea5e0ee22ae20339df95ce4010b399063707ac63c7dfb0',
    'open_d_site.py':'b24e5ecdcdb69cd039363d79bce2365f096bbc8eeddbfa4cbf6c87bfbdcf38ab',
    'mpi_integrity.py':'bf4987061d1dc4fc4859974aea01a85a710916a90bb3867248d0a734f33bea8c',
}
SEARCH_JOB = '40017'
SEARCH_RECOVERY_ROOT = BASE/site.MPI_SEARCH_RECOVERY_ROOT
SEARCH_RECOVERY_LEG = field.MPI_SEARCH_RECOVERY_LEG
SEARCH_PRIOR_SOURCE = {
    'mpi_supervisor.py':'c8c401a9933d6261c80ffc77b880c6da66a4e2a0c9b328eb444dcdaa7c88e1b9',
    'mpi_node_runtime.py':'34d768ef556d095216af5233d1b005cd422d3ea874f42bb83edb356283d855ae',
    'open_d_site.py':'52a30abdd83d1aa3229fccf3728596eef2a7eb52431d6773f38e6f17c2b610c8',
}
SEARCH_ISSUES = {
    '/usr/lib64/audit':'PermissionError',
    '/usr/lib64/perl5/vendor_perl/auto/Amanda':'BOUNDARY_WRITABLE_PATH',
    '/usr/lib64/perl5/vendor_perl/Amanda':'BOUNDARY_WRITABLE_PATH',
    '/usr/lib64/amanda':'BOUNDARY_WRITABLE_PATH',
    site.LEGACY_RTKAIO:'OPEN_D_SEARCH_ALTERNATIVE',
}
RUNTIME_RECOVERY_ROOT = BASE/site.MPI_RUNTIME_RECOVERY_ROOT
RUNTIME_RECOVERY_LEG = field.MPI_RUNTIME_RECOVERY_LEG
RUNTIME_PRIOR_SOURCE = {
    'mpi_supervisor.py':'ef13343ea67f02749fd87fbf0b36c3419e5ac42b997bc09f27f8e46d46291367',
    'mpi_integrity.py':'b14c670e7f66277d0c3aace057ca31a57ca6690a2c9d58ced28dcbef61f329ed',
}
CWD_PRIOR_SOURCE = {
    'mpi_supervisor.py':'83b08c157ee4b7fcf88bde7268288e2bd5ed3e72d61c17ea205aa4f03fc61f87',
    'open_d_site.py':'477d2e20a6854cea86f14df42bd92688945837f71f8726cc706303c3cac8a7ea',
}
JOB = '39913'
PRIOR_SOURCE = {
    'mpi_supervisor.py':'e0bf1ea0a6ba408f9dd22efbb1636c4d367ddc27a3792bd0ef97952c44279e41',
    'open_d_site.py':'0130075c6fd5495baac2aa2f1850b2230958c2b22da568a34b63dc3f2a7ecaaf',
}
CANDIDATE = BASE/'open-d-review.B5Ge0zw1/candidate.json'
LEG = field.MPI_LEG
SOURCES = ('open_d_site.py','mpi_supervisor.py','mpi_trace.py','mpi_integrity.py','mpi_node_runtime.py')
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
    obj = site.sample_elf(site.MPI)
    old = saved['objects'][site.MPI]
    rows = [{k:v for k,v in r.items() if k != 'effective_writable'} for r in obj['components']]
    require(rows == old['components'] and obj['sha256'] == old['sha256'] and obj['elf'] == old['elf'],
            'MPI_MASTER_IDENTITY',site.MPI)
    runtime = plan['diagnostic']['runtime']
    prior = site.prior_runtime(CANDIDATE,plan)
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


def node_system_file(path):
    return str(path) == '/etc/ld.so.cache' or any(
        Path(path).is_relative_to(root) for root in ('/lib64','/usr/lib64','/lib','/usr/lib'))


def python_pins(python,stage,policy,*,production=False):
    # Exercise imports in the isolated interpreter. Only the private Python tree
    # and the new ctypes dependency may supplement the archived node pins.
    probe = """
import sys,os,json
sys.path.insert(0,sys.argv[1])
entry = sys.argv[2]
def images():
    paths = set()
    with open('/proc/self/maps') as stream:
        for line in stream:
            row = line.rstrip().split(None,5)
            if len(row) == 6 and 'x' in row[1] and row[5].startswith('/'):
                paths.add(os.path.realpath(row[5]))
    return paths
initial = images()
module = __import__(entry)
if os.path.realpath(module.__file__) != os.path.join(sys.argv[1],entry+'.py'):
    raise RuntimeError('wrong staged supervisor')
files = set()
for m in list(sys.modules.values()):
    for attr in ('__file__','__cached__'):
        name = getattr(m,attr,None)
        if name and os.path.isfile(name):
            files.add(os.path.realpath(name))
for name in images():
    # Do not import the master's startup preload into node policy. Newly mapped
    # system libraries must already have independent node evidence.
    system = name.startswith(('/lib64/','/usr/lib64/','/lib/','/usr/lib/'))
    if os.path.basename(name).startswith('libffi.so') or (
            entry == 'pilot_node' and (not system or name not in initial)):
        files.add(name)
print(json.dumps(sorted(files)))
"""
    output = subprocess.check_output([python,'-I','-S','-B','-c',probe,str(stage),
                                      'pilot_node' if production else 'mpi_supervisor'],env={'LC_ALL':'C'},timeout=20)
    pins = {}
    for item in [policy['python'],*policy['bootstrap_files']]:
        require(pins.setdefault(item['path'],item['sha256']) == item['sha256'],'MPI_IMPORT_CHANGED',item['path'])
    for name in loads(output):
        path = Path(name)
        if stage in path.parents:
            continue
        if node_system_file(path):
            require(name in pins,'MPI_IMPORT_SYSTEM_UNVERIFIED',name)
            continue
        require(name in pins or Path(python).parent.parent in path.parents or
                (path.name.startswith('libffi.so') and Path.home()/'apps/libffi' in path.parents),
                'MPI_IMPORT_SCOPE',name)
        digest = inspect(boundary.trusted_path(path,(0,1078)))['sha256']
        require(pins.setdefault(name,digest) == digest,'MPI_IMPORT_CHANGED',name)
    return pins


def header(root,python,pins,token=TOKEN,*,pilot_cwd=None):
    source = root/'bin/src'
    values = dict(job_cwd=str(pilot_cwd or root),python=python,token=token,manifest=str(root/'mpi-release.json'),
                  supervisor=str(source/('pilot_node.py' if pilot_cwd else 'mpi_supervisor.py')),source=str(source),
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


def verify_reused_runtime(build_record,prior):
    for key in ('compiler','witness_elf','witness_closure','mca_inventory'):
        require(build_record[key] == prior[key], 'MPI_RECOVERY_RUNTIME_CHANGED', key)
    require(build_record['witness']['sha256'] == prior['witness']['sha256'] and
            build_record['closures'][site.MPI] == prior['closures'][site.MPI], 'MPI_RECOVERY_RUNTIME_CHANGED')
    for key in ('runtime_files','component_closure','rank_map_pins'):
        require(all(prior[key].get(name) == pin for name,pin in build_record[key].items()),
                'MPI_RECOVERY_RUNTIME_CHANGED', key)


def build(policy,runtime,root,token,prior=None,*,pilot_cwd=None):
    stage = Path(tempfile.mkdtemp(dir=root,prefix='build-'))
    src = private_dir(stage/'src')
    files = sources()
    if pilot_cwd:
        files['pilot_node.py'] = TOOLS/'pilot_node.py'
    for name,path in files.items():
        dest = src/name
        private_dir(dest.parent)
        f.save(dest,read_small(path))
    python = runtime['python']['path']
    boundary.verify_pin(runtime['python'],owners=(0,1078))
    pins = python_pins(python,src,policy,production=True) if pilot_cwd else python_pins(python,src,policy)
    for name in files:
        pins[str(root/'bin/src'/name)] = inspect(src/name)['sha256']
    f.save(stage/'mpi_release.h',header(root,python,pins,token,pilot_cwd=pilot_cwd))
    static = Path.home()/'apps/glibc-static-2.12-1.209.el6/usr/lib64'
    require(static.is_dir(),'MPI_STATIC_LIBRARIES')
    entry = stage/'rehearsal-entry'
    subprocess.run(['cc','-std=c99','-Wall','-Wextra','-Werror','-static','-L'+str(static),'-I'+str(stage),
                    str(TOOLS/'mpi_entry.c'),'-o',str(entry)],env=dict(os.environ,LIBRARY_PATH=str(static)),check=True)
    boundary.elf_interpreter(entry,static=True)
    if pilot_cwd:
        result = dict(entry=dict(path=str(root/'bin/rehearsal-entry'),sha256=inspect(entry)['sha256']),
                      python_pins=pins)
        f.save(stage/'build.json',canonical(result))
        require(not os.path.lexists(root/'bin'),'MPI_BUILD_EXISTS')
        stage.rename(root/'bin')
        fsync_dir(root)
        return
    witness = stage/'mpi-witness'
    if prior is None:
        with site.operand_context(witness):
            provenance = compile_witness(stage)
    else:
        provenance = prior['compiler']
        source = boundary.verify_pin(prior['witness'],owners=(0,1078))
        previous_root = {CWD_RECOVERY_ROOT:RECOVERY_ROOT,RUNTIME_RECOVERY_ROOT:CWD_RECOVERY_ROOT,
                         SEARCH_RECOVERY_ROOT:RUNTIME_RECOVERY_ROOT,RANK_RECOVERY_ROOT:SEARCH_RECOVERY_ROOT}.get(root,ROOT)
        require(source == previous_root/'bin/mpi-witness',
                'MPI_RECOVERY_WITNESS')
        fingerprint = inspect(source)
        require(fingerprint['sha256'] == prior['witness']['sha256'],'MPI_RECOVERY_WITNESS')
        f.write_new(witness,source=source,expected=fingerprint,executable=True)
        fsync_dir(stage)
        f.save(stage/'compiler.json',canonical(provenance))
        f.save(stage/'compiler.txt',provenance['show'].encode('ascii'))
    def pin(path):
        return dict(path=str(root/'bin'/path.name),sha256=inspect(path)['sha256'])
    result = dict(entry=pin(entry),witness=pin(witness),python_pins=pins,compiler=provenance,
                  **integrity.inventory(witness,policy,provenance))
    if prior is not None:
        verify_reused_runtime(result,prior)
    f.save(stage/'build.json',canonical(result))
    require(not os.path.lexists(root/'bin'),'MPI_BUILD_EXISTS')
    stage.rename(root/'bin')
    fsync_dir(root)
    return result


def deployment(profile,policy,runtime,prepare,*,recovery=None,collecting=False):
    root = recovery.get('root',RECOVERY_ROOT) if recovery else ROOT
    leg = recovery.get('leg',RECOVERY_LEG) if recovery else LEG
    token = recovery['token'] if recovery else TOKEN
    draft_sha = recovery['draft_sha256'] if recovery else DRAFT
    prior = recovery['release'] if recovery else None
    dest = root/'mpi-release.json'
    if prepare and not os.path.lexists(root/'bin'):
        build(policy,runtime,root,token,prior)
    built = loads(read_small(root/'bin/build.json',16*1024*1024))
    for name,path in sources().items():
        staged = root/'bin/src'/name
        require(inspect(path)['sha256'] == inspect(staged)['sha256'] == built['python_pins'][str(staged)],
                'MPI_SOURCE_CHANGED')
    entry = boundary.verify_pin(built['entry'],owners=(0,1078))
    boundary.elf_interpreter(entry,static=True)
    with site.operand_context(built['witness']['path']):
        witness = boundary.verify_pin(built['witness'],owners=(0,1078))
    require(entry == root/'bin/rehearsal-entry' and witness == root/'bin/mpi-witness','MPI_BUILD_PATH')
    integrity.mpi_only(dict(built,execution_scope='mpi-only'))
    if recovery:
        verify_reused_runtime(built,prior)
    integrity.verify_witness(built)
    if not collecting:
        provenance = built['compiler']
        require((recovery or provenance['argv'][4] == str(TOOLS/'open_d_mpi_probe.c')) and
                provenance['wrapper'] == compiler_identity(integrity.MPICC) and
                provenance['gcc'] == compiler_identity('/usr/bin/gcc'),'MPI_COMPILER_CHANGED')
        integrity.measure(built['runtime_files'])
        integrity.verify_components(built)
    cwd = site.cwd_metadata(str(root))
    client = {key:profile[key] for key in ('qsub_path','qsub_timeout_seconds','sge_client_env')}
    release = dict(built,client=client,version=6,role_paths=site.role_paths(),node_history=node_runtime.history_source(CANDIDATE),integrity_model='numeric_owner_v2',candidate=str(CANDIDATE),candidate_sha256=site.CANDIDATE,
                   site_sha256=SITE,draft=str(root/'intent.draft.json'),draft_sha256=draft_sha,token=token,
                   leg=leg,execution_scope='mpi-only',
                   job_path=policy['job_path'],runtime=runtime,bash_closure=policy['dependencies']['shell'],
                   fixed_environment=policy['fixed_environment'],node_cache_sha256=policy['cache_sha256'],
                   cwd_metadata=cwd,scratch_cwd=str(root),
                   rqs_sha256=profile['scheduler_rqs_evidence']['sha256'],dialect_sha256=profile['dialect_evidence']['sha256'],
                   historical_39682='ACCOUNTING_DISAGREEMENT',**site.STRICT)
    node_runtime.historical_pins(release)
    if recovery:
        release['prior_failure'] = recovery['failure']
    if prepare and not os.path.lexists(dest):
        f.save(dest,canonical(release))
    require(read_small(dest,16*1024*1024) == canonical(release),'MPI_RELEASE_CHANGED')
    return release


def spec_for(profile,release,*,recovery=None):
    root = recovery.get('root',RECOVERY_ROOT) if recovery else ROOT
    token = recovery['token'] if recovery else TOKEN
    draft_sha = recovery['draft_sha256'] if recovery else DRAFT
    require(profile.get('advance_reservation_policy','disabled') == 'disabled' and
            release['token'] == token and release['draft_sha256'] == draft_sha,'MPI_COMMAND_SCOPE')
    argv = site.rehearsal_argv(release)
    require(all(profile[k] == v for k,v in release['client'].items()) and release['scratch_cwd'] == str(root),
            'MPI_CLIENT_CHANGED')
    return command(profile,'qsub',root,argv[1:])


def collect(profile,release,spec,*,audit=None):
    root = Path(release['scratch_cwd'])
    token = release['token']
    draft_sha = release['draft_sha256']
    leg = release.get('leg',LEG)
    fence = loads(read_small(field.fence_path(profile,leg)))
    digest = sha256(canonical(release))
    require(fence['token'] == token and fence['release_sha256'] == digest and
            fence['command_digest'] == command_digest(spec) and fence['argv'] == list(spec.argv),'MPI_COLLECTION_FENCE')
    prior_job = {RECOVERY_LEG:JOB,CWD_RECOVERY_LEG:CWD_JOB,RUNTIME_RECOVERY_LEG:RUNTIME_JOB,SEARCH_RECOVERY_LEG:SEARCH_JOB,RANK_RECOVERY_LEG:RANK_JOB}.get(leg)
    if prior_job:
        require(fence['terminal_jobs'][prior_job] == release['prior_failure'],'MPI_COLLECTION_FENCE')
    job = read_small(root/(leg+'.id')).decode()
    require(job.isdecimal() and job not in (*site.JOBS,JOB,CWD_JOB,RUNTIME_JOB,SEARCH_JOB,RANK_JOB)
            and read_small(root/(leg+'.qsub.stdout')).strip() == job.encode()
            and not read_small(root/(leg+'.qsub.stderr')).strip(),'MPI_COLLECTION_ID')
    if audit is None:
        audit = Path(tempfile.mkdtemp(dir=root,prefix='collection-'))
    diag.verify_absent(profile,audit,job,token)
    acct = diag.accounting(diag.query(profile,audit,'qacct',['-j',job],'qacct'),profile,job,token)
    result = loads(read_small(root/'mpi-result.json'))
    require(result['release_sha256'] == digest and result['allocation']['job'] == job and
            result['token'] == token and result['measurement'] == 'MPI_REHEARSAL_OBSERVED','MPI_COLLECTION_SCOPE')
    from mpi_supervisor import ARTIFACTS, check_exec, verify_map_coverage, verify_termination, verify_trace_cwd
    required = set(ARTIFACTS)
    require(set(result['evidence']) == required and not os.path.lexists(root/'mpi-failure.json') and
            all(inspect(root/name)['sha256'] == result['evidence'][name] for name in required) and
            result['evidence']['runtime.before'] == result['evidence']['runtime.after'] and
            result['evidence']['mca.before.json'] == result['evidence']['mca.after.json']
            == sha256(canonical(release['mca_inventory'])),'MPI_COLLECTION_EVIDENCE')
    start = loads(read_small(root/'mpi-start.json'))
    require(start['token'] == token and start['job'] == job and start['release_sha256'] == digest
            and result['allocation']['entry'] == list(spec.argv[-3:]),'MPI_COLLECTION_SCOPE')
    node_report = loads(read_small(root/'node-runtime.json',32*1024*1024))
    effective = node_runtime.replay(release,node_report,result['allocation'])
    require(sha256(canonical(node_report['runtime_files'])) == result['evidence']['runtime.before'] and
            sha256(canonical(node_report['candidate_search'])) == result['evidence']['search.after.json'],
            'MPI_NODE_PREFLIGHT_REPLAY')
    rows = loads(read_small(root/'rank-manifest.json'))
    node_cwd = loads(read_small(root/'cwd.before.json'))
    identity = node_cwd['identity']
    require(node_cwd == rows['node_cwd'] == loads(read_small(root/'cwd.after.json'))
            and node_cwd['metadata'] == release['cwd_metadata'] and node_cwd['metadata']['path'] == str(root)
            and len(identity) == 2 and all(type(value) is int and value >= 0 for value in identity)
            and identity[1] > 0, 'MPI_CWD_REPLAY')
    rank_maps = {}
    for case in ('rank-failure','signal'):
        receipt = loads(read_small(root/(case+'.wait.json'),32*1024*1024))
        require(receipt['release_sha256'] == digest and receipt['allocation'] == rows['allocation'] == result['allocation']
                and receipt['case'] == case and receipt['manifest'] == draft_sha,'MPI_RECEIPT_SCOPE')
        require(receipt['supervisor'] == start['supervisor'],'MPI_SUPERVISOR_CHANGED')
        for event in receipt['execs']:
            check_exec(event,release,case,'/tmp/'+job+'.1.all.q')
        site.check_library_path('bash',receipt['root']['pid'],
                                [rows['cases'][case]['initial_environment'].get('LD_LIBRARY_PATH')])
        verify_map_coverage(receipt)
        verify_trace_cwd([*receipt['execs'],*receipt['maps']],node_cwd)
        integrity.verify_loaded(receipt['maps'],effective,node_verified=receipt['verified_maps'])
        ranks = {}
        for i in range(32):
            path = root/'rank-evidence'/('%s-%s-%02d'%(token,case,i))
            raw = site.checked_bytes(path,rows['cases'][case]['rank_sha256'][str(i)])
            ranks[i] = site.rank_snapshot(raw,case,i,result['allocation'])
            for name,identity in ranks[i]['maps'].items():
                require(rank_maps.setdefault(name,list(identity)) == list(identity),'MPI_RANK_MAP_REPLAY',name)
        require(verify_termination(receipt,case,ranks,release['witness']['path'],release['runtime']['shell']['path'])
                == result['results'][case],'MPI_RECEIPT_REPLAY')
    require(rank_maps == result['rank_maps'] and
            rank_maps.keys() <= {release['witness']['path'],*effective['rank_map_pins']},'MPI_RANK_MAP_REPLAY')
    report = dict(job=job,token=token,accounting=acct,results=result['results'],historical_39682='ACCOUNTING_DISAGREEMENT',
                  supervisor_exit='NOT_INDEPENDENTLY_OBSERVED',**site.STRICT)
    f.save(audit/'summary.json',canonical(report))
    require((acct['failed'],acct['exit_status']) == ('0','0'),'MPI_SCHEDULER_FAILURE')
    return report


def rejected_rank_exec(root,release,start,spec,cwd):
    """Replay Job 40050 without inferring MPI_Init, rank exits or clean termination."""
    from mpi_supervisor import check_exec, verify_trace_cwd
    raw = read_small(root/'node-runtime.json',32*1024*1024)
    report = loads(raw)
    scope = report['allocation']
    require(scope['job'] == RANK_JOB and scope['token'] == start['token'] and
            scope['entry'] == list(spec.argv[-3:]) and len(report['runtime_files']) == 73 and
            report['candidate_search']['rtkaio']['scope'] == 'EXCLUDED' and
            {role:len(probe['selected']) for role,probe in report['startup'].items()} ==
            dict(bash=3,launcher=14,witness=15),'MPI_PRIOR_RANK_PREFLIGHT')
    view = node_runtime.replay(release,report,scope,archived=True)
    wait_raw = read_small(root/'rank-failure.wait.json',32*1024*1024)
    trace = loads(wait_raw)
    events = trace['execs']
    require(trace['release_sha256'] == start['release_sha256'] and trace['allocation'] == scope and
            trace['manifest'] == release['draft_sha256'] and trace['case'] == 'rank-failure' and
            trace['supervisor'] == start['supervisor'] and trace['cleanup'] == 'FORCED' and
            trace['waits'] == [] and len(trace['forks']) == 4 and
            [event['exe'] for event in events] == ['/bin/bash',site.ORTERUN,release['witness']['path']],
            'MPI_PRIOR_RANK_TRACE')
    verify_trace_cwd(events,cwd)
    def key(row):
        return row['pid'],row['start_ticks']
    tree = {key(trace['root'])}
    for fork in trace['forks']:
        require(key(fork['parent']) in tree and key(fork['child']) not in tree,'MPI_PRIOR_RANK_TREE')
        tree.add(key(fork['child']))
    require(key(events[0]) == key(trace['root']) and all(key(event) in tree for event in events),
            'MPI_PRIOR_RANK_TREE')
    for event in events:
        check_exec(event,release,'rank-failure','/tmp/'+RANK_JOB+'.1.all.q')
    ranks = root/'rank-evidence'
    require(ranks.is_dir() and not ranks.is_symlink() and not any(ranks.iterdir()),'MPI_PRIOR_RANK_FILES')
    return dict(node_runtime_sha256=sha256(raw),rank_failure_wait_sha256=sha256(wait_raw),
                node_pins_sha256=sha256(canonical(view['rank_map_pins'])),
                bash_exec='OBSERVED',launcher_exec='OBSERVED',mpi_witness='FIRST_EXEC_OBSERVED',
                mpi_initialization='UNVERIFIED',rank_termination='UNVERIFIED',signal_case='UNVERIFIED',
                cleanup='FORCED',rank_cleanup='UNVERIFIED',wait_receipts=0,exec_count=3,fork_count=4)


def reconcile_rejected(profile,audit,expected_fence,history,*,cwd_failure=False,runtime_failure=False,
                       search_failure=False,rank_failure=False):
    """Reconcile a retained rejection, including the first witness exec in Job 40050."""
    if rank_failure:
        root,leg,job = SEARCH_RECOVERY_ROOT,SEARCH_RECOVERY_LEG,RANK_JOB
        earlier_job,sources = SEARCH_JOB,RANK_PRIOR_SOURCE
    elif search_failure:
        root,leg,job = RUNTIME_RECOVERY_ROOT,RUNTIME_RECOVERY_LEG,SEARCH_JOB
        earlier_job,sources = RUNTIME_JOB,SEARCH_PRIOR_SOURCE
    elif runtime_failure:
        root,leg,job = CWD_RECOVERY_ROOT,CWD_RECOVERY_LEG,RUNTIME_JOB
        earlier_job,sources = CWD_JOB,RUNTIME_PRIOR_SOURCE
    elif cwd_failure:
        root,leg,job = RECOVERY_ROOT,RECOVERY_LEG,CWD_JOB
        earlier_job,sources = JOB,CWD_PRIOR_SOURCE
    else:
        root,leg,job = ROOT,LEG,JOB
        earlier_job,sources = None,PRIOR_SOURCE
    fence_path = field.fence_path(profile,leg)
    fence = loads(site.checked_bytes(fence_path,expected_fence))
    release_path = root/'mpi-release.json'
    release = loads(site.checked_bytes(release_path,fence['release_sha256']))
    token,draft_sha = TOKEN,DRAFT
    if earlier_job:
        draft_sha = fence['draft_sha256']
        draft = loads(site.checked_bytes(root/'intent.draft.json',draft_sha))
        token = draft['token']
        require(re.fullmatch('[0-9a-f]{32}',token) and token != TOKEN and
                draft == dict(leg=leg,token=token,fence=str(fence_path),history=history,
                              candidate_sha256=site.CANDIDATE,**site.STRICT) and
                release['leg'] == leg and release['execution_scope'] == 'mpi-only' and
                release['draft'] == str(root/'intent.draft.json') and release['prior_failure'] == history[earlier_job],
                'MPI_PRIOR_DRAFT')
        spec = spec_for(profile,release,recovery=dict(token=token,draft_sha256=draft_sha,root=root))
    else:
        spec = spec_for(profile,release)
    require(sha256(canonical(release)) == fence['release_sha256'] and fence['root'] == str(root) and
            fence['token'] == token and fence['draft_sha256'] == draft_sha and fence['terminal_jobs'] == history and
            fence['argv'] == list(spec.argv) and fence['command_digest'] == command_digest(spec) and
            fence['rqs_sha256'] == release['rqs_sha256'] and fence['dialect_sha256'] == release['dialect_sha256'] and
            release['entry']['path'] == str(root/'bin/rehearsal-entry') and
            release['candidate_sha256'] == site.CANDIDATE and
            all(release.get(k) == v for k,v in site.STRICT.items()), 'MPI_PRIOR_FENCE')
    site.check_fence_admission(fence)
    require(read_small(root/(leg+'.id')) == job.encode() and
            read_small(root/(leg+'.qsub.stdout')).strip() == job.encode() and
            not read_small(root/(leg+'.qsub.stderr')).strip(), 'MPI_PRIOR_JOB_ID')
    # Bind the rejection to the control flow deployed for this specific job.
    pins = release['python_pins']
    for name,digest in sources.items():
        path = root/'bin/src'/name
        require(pins[str(path)] == digest,'MPI_PRIOR_CONTROL_FLOW',name)
        site.checked_bytes(path,digest)
    start_raw = read_small(root/'mpi-start.json')
    failure_raw = read_small(root/'mpi-failure.json')
    joined = read_small(root/'joined.log')
    start = loads(start_raw)
    failure = loads(failure_raw)
    require(start['job'] == job and start['token'] == token and start['release_sha256'] == fence['release_sha256']
            and all(type(start['supervisor'].get(k)) is int and start['supervisor'][k] > 0
                    for k in ('pid','start_ticks')), 'MPI_PRIOR_START')
    issue = failure['issue']
    if rank_failure:
        expected_issue = issue == 'MPI_LIBRARY_ENVIRONMENT' and b'in validate_exec' in joined and b'in observe' in joined
    elif search_failure:
        expected_issue = (issue == 'MPI_NODE_PREFLIGHT:5' and b'in preflight' in joined and b'in supervise' in joined)
    elif runtime_failure:
        expected_issue = (issue == 'MPI_RUNTIME_CHANGED:operand=/bin/bash canonical=/bin/bash changed=sha256'
                          and b'in measure' in joined and b'in supervise' in joined)
    elif cwd_failure:
        expected_issue = issue == 'OPEN_D_CWD_CHANGED' and b'in check_bash_entry' in joined and b'in fixed_environment' in joined
    else:
        expected_issue = isinstance(issue,str) and re.fullmatch(
            r'OPEN_D_INSTALLER_SCOPE:operand=' + re.escape(site.VASP) + r' canonical=/[^\n]+',issue
        ) and b'in node_prerequisites' in joined
    require(expected_issue and failure == dict(issue=issue,kind='InputError',**site.STRICT)
            and ('ai_chem_input.errors.InputError: '+issue).encode() in joined.splitlines(), 'MPI_PRIOR_FAILURE')
    unreached = ('rank-evidence','rank-manifest.json','mpi-result.json','runtime.before','runtime.after',
                 'rank-failure.wait.json','signal.wait.json','initial-elf.json','search.after.json')
    if rank_failure:
        unreached = ('rank-manifest.json','mpi-result.json','signal.wait.json','initial-elf.json')
    require(not any(os.path.lexists(root/name) for name in unreached)
            and not any(root.glob('elf-capture-*')), 'MPI_PRIOR_LAUNCH_EVIDENCE')
    diag.verify_absent(profile,audit,job,token)
    outcome = diag.query(profile,audit,'qacct',['-j',job],'qacct')
    accounting = diag.accounting(outcome,profile,job,token)
    require((accounting['failed'],accounting['exit_status']) == ('0','0'),'MPI_PRIOR_ACCOUNTING')
    report = dict(job=job,token=token,terminal=True,acceptance='REJECTED',
                  supervisor_exit='NOT_INDEPENDENTLY_OBSERVED',issue=issue,
                  failed=accounting['failed'],exit_status=accounting['exit_status'],
                  fence_sha256=expected_fence,release_sha256=fence['release_sha256'],
                  joined_sha256=sha256(joined),start_sha256=sha256(start_raw),
                  failure_sha256=sha256(failure_raw),accounting_sha256=sha256(outcome.stdout))
    if not rank_failure:
        report['mpi_witness'] = 'NOT_REACHED'
    if runtime_failure or search_failure or rank_failure:
        raw_cwd = read_small(root/'cwd.before.json')
        cwd = loads(raw_cwd)
        require(release['version'] == (5 if rank_failure else 4 if search_failure else 3) and cwd['metadata'] == release['cwd_metadata']
                and len(cwd['identity']) == 2 and all(type(n) is int and n >= 0 for n in cwd['identity'])
                and cwd['identity'][1] > 0,'MPI_PRIOR_CWD')
        report['cwd_before_sha256'] = sha256(raw_cwd)
    if rank_failure:
        report.update(rejected_rank_exec(root,release,start,spec,cwd))
    if search_failure:
        raw_report = read_small(root/'node-runtime.json',32*1024*1024)
        preflight = loads(raw_report)
        issue_rows = preflight['issues']
        scope = preflight['allocation']
        require(preflight['release_sha256'] == fence['release_sha256'] and preflight['host'] == 'node134'
                and scope['job'] == job and scope['token'] == token and scope['entry'] == list(spec.argv[-3:])
                and preflight['loader_probes'] == 'BLOCKED_BY_PREFLIGHT_DISCREPANCIES' and preflight['startup'] == {}
                and len(issue_rows) == len(SEARCH_ISSUES)
                and {row['check']:row['code'] for row in issue_rows} == SEARCH_ISSUES
                and len(preflight['runtime_files']) == 73 and
                preflight['runtime_files'].keys() == release['runtime_files'].keys(),
                'MPI_PRIOR_SEARCH_EVIDENCE')
        report['node_runtime_sha256'] = sha256(raw_report)
    f.save(audit/f'rejected-{job}.json',canonical(report))
    return report,release


def recovery_context(profile,args,history,audit):
    after_rank_failure = args.operation.endswith('-rank-recovery')
    after_search_failure = after_rank_failure or args.operation.endswith('-search-recovery')
    after_runtime_failure = after_search_failure or args.operation.endswith('-runtime-recovery')
    after_cwd_failure = after_runtime_failure or args.operation.endswith('-cwd-recovery')
    if after_rank_failure:
        root,leg = RANK_RECOVERY_ROOT,RANK_RECOVERY_LEG
    elif after_search_failure:
        root,leg = SEARCH_RECOVERY_ROOT,SEARCH_RECOVERY_LEG
    elif after_runtime_failure:
        root,leg = RUNTIME_RECOVERY_ROOT,RUNTIME_RECOVERY_LEG
    elif after_cwd_failure:
        root,leg = CWD_RECOVERY_ROOT,CWD_RECOVERY_LEG
    else:
        root,leg = RECOVERY_ROOT,RECOVERY_LEG
    confirmations = ['confirm_prior_fence']
    if after_cwd_failure:
        confirmations.append('confirm_cwd_fence')
    if after_runtime_failure:
        confirmations.append('confirm_runtime_fence')
    if after_search_failure:
        confirmations.append('confirm_search_fence')
    if after_rank_failure:
        confirmations.append('confirm_rank_fence')
    digests = [getattr(args,name,None) for name in confirmations]
    require(all(digest and re.fullmatch('[0-9a-f]{64}',digest) for digest in digests),'MPI_RECOVERY_AUTHORIZATION')
    failure,prior = reconcile_rejected(profile,private_dir(audit/'job-39913'),digests[0],history)
    terminal = {**history, JOB:failure}
    if after_cwd_failure:
        failure,prior = reconcile_rejected(profile,private_dir(audit/'job-39918'),digests[1],terminal,cwd_failure=True)
        terminal[CWD_JOB] = failure
    if after_runtime_failure:
        failure,prior = reconcile_rejected(profile,private_dir(audit/'job-40016'),digests[2],terminal,runtime_failure=True)
        terminal[RUNTIME_JOB] = failure
    if after_search_failure:
        failure,prior = reconcile_rejected(profile,private_dir(audit/'job-40017'),digests[3],terminal,search_failure=True)
        terminal[SEARCH_JOB] = failure
    if after_rank_failure:
        failure,prior = reconcile_rejected(profile,private_dir(audit/'job-40050'),digests[4],terminal,rank_failure=True)
        terminal[RANK_JOB] = failure
        # Reuse the measured master candidates and fixed artifacts in the
        # predecessor release. The successor must still verify its own node.
    path = root/'intent.draft.json'
    create = args.operation.startswith('prepare-')
    if create and not os.path.lexists(path):
        f.save(path,canonical(dict(leg=leg,token=uuid.uuid4().hex,
                                   fence=str(field.fence_path(profile,leg)),history=terminal,
                                   candidate_sha256=site.CANDIDATE,**site.STRICT)))
    data = read_small(path)
    draft = loads(data)
    token = draft['token']
    require(re.fullmatch('[0-9a-f]{32}',token) and token not in {record['token'] for record in terminal.values()} and
            draft == dict(leg=leg,token=token,fence=str(field.fence_path(profile,leg)),
                          history=terminal,candidate_sha256=site.CANDIDATE,**site.STRICT),
            'MPI_RECOVERY_DRAFT_CHANGED')
    for case,body in site.diagnostic_bodies(root/'bin/mpi-witness').items():
        script = root/(case+'.bash')
        if create and not os.path.lexists(script):
            f.save(script,body.encode())
        site.checked_bytes(script,sha256(body.encode()))
    return terminal,dict(token=token,draft_sha256=sha256(data),failure=failure,release=prior,root=root,leg=leg)


def prepare_or_dispatch(args,profile,root,leg,token,draft_sha,history,audit,release,spec,ar):
    digest = sha256(canonical(release))
    plan = dict(token=token,draft_sha256=draft_sha,release_sha256=digest,command_digest=command_digest(spec),
                terminal_jobs=history,**site.STRICT)
    confirmation = sha256(canonical(plan))
    if args.operation.startswith('submit'):
        require(args.confirm_token == token and args.confirm_plan == confirmation,'FIELD_OPERATOR_CONFIRMATION')
        scope = dict(release_sha256=digest,draft_sha256=draft_sha,terminal_jobs=history,plan_sha256=confirmation)
        f._admit_and_dispatch_locked(root,profile,leg,token,spec,scope)
        return dict(dispatched=True,**site.STRICT)
    runner = f.BoundedRunner(profile)
    store = f.SubmissionStore(profile)
    store.guard()
    observed = f.snapshot(profile,runner,spec.cwd,time.monotonic()+profile['worker_budget_seconds'],ar)
    admission = f.check_admission(observed,store.all_intents(),profile)
    report = dict(plan,plan_sha256=confirmation,admission=admission,fence_state='UNARMED',argv=spec.argv)
    f.save(audit/'mpi-plan.json',canonical(report))
    return dict(report,audit=str(audit))


def run(args):
    profile = f.offline_profile()
    recovery = args.operation.endswith('-recovery')
    cwd_recovery = args.operation.endswith('-cwd-recovery')
    runtime_recovery = args.operation.endswith('-runtime-recovery')
    search_recovery = args.operation.endswith('-search-recovery')
    rank_recovery = args.operation.endswith('-rank-recovery')
    if rank_recovery:
        root,leg = RANK_RECOVERY_ROOT,RANK_RECOVERY_LEG
    elif search_recovery:
        root,leg = SEARCH_RECOVERY_ROOT,SEARCH_RECOVERY_LEG
    elif runtime_recovery:
        root,leg = RUNTIME_RECOVERY_ROOT,RUNTIME_RECOVERY_LEG
    elif cwd_recovery:
        root,leg = CWD_RECOVERY_ROOT,CWD_RECOVERY_LEG
    elif recovery:
        root,leg = RECOVERY_ROOT,RECOVERY_LEG
    else:
        root,leg = ROOT,LEG
    with global_lock(profile['roots']['lock']):
        private_dir(root)
        draft,policy,runtime = original(profile)
        if args.operation == 'collect':
            release = deployment(profile,policy,runtime,False,collecting=True)
            return collect(profile,release,spec_for(profile,release))
        collecting = args.operation.startswith('collect')
        if search_recovery or rank_recovery:
            history,audit = site.reconcile(profile,root,recovery=True,collect=collecting,cwd_recovery=True,
                                           runtime_recovery=True,search_recovery=True,rank_recovery=rank_recovery)
        elif runtime_recovery:
            history,audit = site.reconcile(profile,root,recovery=True,collect=collecting,cwd_recovery=True,
                                           runtime_recovery=True)
        elif cwd_recovery:
            history,audit = site.reconcile(profile,root,recovery=True,collect=collecting,cwd_recovery=True)
        elif recovery:
            history,audit = site.reconcile(profile,root,recovery=True,collect=collecting)
        else:
            history,audit = site.reconcile(profile,root)
        require(history == draft['history'],'MPI_HISTORICAL_CHANGE')
        require(profile['queue_pending_policy'] == 'single_job_pilot','ADMISSION_POLICY_UNVERIFIED')
        require(collecting or not any(os.path.lexists(root/p) for p in ('joined.log','mpi-start.json','rank-evidence',leg+'.id',
                leg+'.qsub.stdout',leg+'.qsub.stderr','mpi-result.json','mpi-failure.json')),'MPI_PRIOR_ATTEMPT')
        f.proof(profile,'scheduler_rqs_evidence','rqs')
        ar = f.proof(profile,'dialect_evidence','dialect')['ar_detail_policy']
        if recovery:
            history,context = recovery_context(profile,args,history,audit)
            if collecting:
                release = deployment(profile,policy,runtime,False,recovery=context,collecting=True)
            else:
                release = deployment(profile,policy,runtime,args.operation.startswith('prepare-'),recovery=context)
            spec = spec_for(profile,release,recovery=context)
            if collecting:
                return collect(profile,release,spec)
            token,draft_sha = context['token'],context['draft_sha256']
        else:
            release = deployment(profile,policy,runtime,args.operation == 'prepare')
            spec = spec_for(profile,release)
            token,draft_sha = TOKEN,DRAFT
        return prepare_or_dispatch(args,profile,root,leg,token,draft_sha,history,audit,release,spec,ar)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=['prepare','plan','submit','collect','prepare-recovery','plan-recovery','submit-recovery','collect-recovery',
                                             'prepare-cwd-recovery','plan-cwd-recovery','submit-cwd-recovery','collect-cwd-recovery',
                                             'prepare-runtime-recovery','plan-runtime-recovery',
                                             'submit-runtime-recovery','collect-runtime-recovery',
                                             'prepare-search-recovery','plan-search-recovery',
                                             'submit-search-recovery','collect-search-recovery',
                                             'prepare-rank-recovery','plan-rank-recovery',
                                             'submit-rank-recovery','collect-rank-recovery'])
    parser.add_argument('--confirm-prior-fence')
    parser.add_argument('--confirm-cwd-fence')
    parser.add_argument('--confirm-runtime-fence')
    parser.add_argument('--confirm-search-fence')
    parser.add_argument('--confirm-rank-fence')
    parser.add_argument('--confirm-token')
    parser.add_argument('--confirm-plan')
    try:
        print(json.dumps(run(parser.parse_args()),indent=2,sort_keys=True))
    except (InputError,KeyError,OSError,ValueError,subprocess.SubprocessError) as exc:
        sys.exit('STOP '+str(exc))
