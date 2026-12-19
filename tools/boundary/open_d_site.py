"""Read-only, non-dispatching overlay for the pinned open_d production candidate."""
import argparse
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
import pwd
import re
import socket
import stat
import subprocess
import tempfile
import sys

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import inspect, open_read, read_small
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import boundary
from ai_chem_input.submission.field import spool_fields

MODE = 'node134_open_d_candidate_v1'
MPI = '/opt/mpi/intel-14.0.3/openmpi-1.10.7/bin/mpirun'
VASP = '/opt/vasp/vasp.5.4.4/bin/vasp_ncl'

CANDIDATE = '6c81571a507cebd797d3c3568175fbf0b70d5f624799bc7b7f19bfafb1b9dbc9'
SCRIPT = 'c9324f17ec9e1701a05722400812b741acc5f59e3139f807c75216b8b889aee0'
ORTERUN = str(Path(MPI).with_name('orterun'))
MPI_LIB = '/opt/mpi/intel-14.0.3/openmpi-1.10.7/lib'
MPI_RPATH_OBJECTS = frozenset(MPI_LIB+'/'+name for name in (
    'libmpi.so.12.0.7', 'libmpi_mpifh.so.12.0.1', 'libmpi_usempi_ignore_tkr.so.6.2.0',
    'libmpi_usempif08.so.11.1.1', 'libopen-rte.so.12.0.4'))
WITNESS_BINARY = 'f0151dc7cc921d6b0873aed1dcebdcb8fc66022a4b09591e4ec3652a5558a13f'
WITNESS_SOURCE = 'f53f7d4a926526d4dc0a4b8ea05f4ab3c52e9bd4576cfe29ae19386fd1aaa06f'
# System V dynamic records, GNU hash, symbol versions and relocation counts.
# Audit/filter records and unknown extensions receive no search authority.
DYNAMIC_TAGS = frozenset(range(31)) | {32,33,34,0x6ffffef5,0x6ffffff0,
                                      0x6ffffff9,0x6ffffffa,0x6ffffffb,0x6ffffffc,
                                      0x6ffffffd,0x6ffffffe,0x6fffffff}
# CentOS 6 system objects carry GNU Prelink metadata. DT_NEEDED and the
# observed loader selections still determine the verified dependency closure.
SYSTEM_PRELINK_TAGS = frozenset({
    0x6ffffdf5,  # DT_GNU_PRELINKED
    0x6ffffdf8,  # DT_CHECKSUM
})
BASH_PRELINK_TAGS = SYSTEM_PRELINK_TAGS | {
    0x6ffffdf6,  # DT_GNU_CONFLICTSZ
    0x6ffffdf7,  # DT_GNU_LIBLISTSZ
    0x6ffffef8,  # DT_GNU_CONFLICT
    0x6ffffef9,  # DT_GNU_LIBLIST
}
INTEL = '/opt/intel/composer_xe_2013_sp1.3.174/compiler/lib/intel64'
MKL = '/opt/intel/composer_xe_2013_sp1.3.174/mkl/lib/intel64/'
SITE_HASH = {ORTERUN:'6d486a0cdf9465a934fe9e97574b13682940aa3b13ba2ede88ba32404580548e',
             VASP:'707b575122551ce16a083056fd7615db9251ee6cafa81bd99a9e9cdc653dc535'}
INSTALLER_DIRS = (str(Path(VASP).parent.parent),str(Path(VASP).parent))
BODY = ('export COMPILE_LIB='+INTEL, 'export MKL_LIB='+MKL,
        'export LD_LIBRARY_PATH=$COMPILE_LIB:$MKL_LIB:$LD_LIBRARY_PATH',
        'cd $SGE_O_WORKDIR', MPI+' -np $NSLOTS -machinefile $TMPDIR/machines '+VASP)
JOBS = ('39612','39639','39657','39663','39669','39676','39677','39682')
MPI_ROOT = 'open-d-mpi-rehearsal-v1'
MPI_RECOVERY_ROOT = 'open-d-mpi-rehearsal-after-39913'
MPI_CWD_RECOVERY_ROOT = 'open-d-mpi-rehearsal-after-39918'
MPI_RUNTIME_RECOVERY_ROOT = 'open-d-mpi-rehearsal-after-40016'
MPI_RANK_RECOVERY_ROOT = 'open-d-mpi-rehearsal-after-40050'
MPI_SEARCH_RECOVERY_ROOT = 'open-d-mpi-rehearsal-after-40017'
STRICT = dict(dispatch_allowed=False,scientific_gate='PENDING')


def checked_bytes(path, digest):
    raw = read_small(path,8*1024*1024)
    require(sha256(raw) == digest,'OPEN_D_SITE_PIN',str(path))
    return raw


def reviewed_script(raw):
    from open_d_candidate import script_review
    result = script_review(raw)
    lines = result['source_lines']
    body = tuple(s.strip(' \t') for s in lines if s.strip(' \t') and not s.lstrip(' \t').startswith('#'))
    require(not lines[0].startswith('#!') and body == BODY and result['sha256'] == SCRIPT,'OPEN_D_SITE_SCRIPT')
    result.update(static_status='FINAL_SIMPLE_COMMAND_WITH_EXPLICIT_BASH',interpreter='/bin/bash',
                  cd_failure='unchecked; Bash can continue',runtime_invocation='UNOBSERVED')
    return result


def library_environment(initial):
    # A proposed single tail path already named by the script. No environment is mutated.
    effective = INTEL+':'+MKL+':'+(initial or '')
    require(initial == INTEL and '' not in effective.split(':'),'OPEN_D_LIBRARY_TAIL')
    return dict(validator='historical isolated environment',initial_bash=initial,
                post_script=effective,components=effective.split(':'),approved=False)


def role_paths(*, archived=False):
    """Literal values at exec. Open MPI supplied both prefixes on Job 40050."""
    launcher = library_environment(INTEL)['post_script']
    return dict(bash=INTEL,launcher=launcher,witness=launcher if archived else MPI_LIB+':'+MPI_LIB+':'+launcher)


def check_library_path(role,pid,actual):
    expected = role_paths()['witness' if role == 'vasp' else role]
    require(actual == [expected],'MPI_LIBRARY_ENVIRONMENT',
            json.dumps(dict(role=role,pid=pid,expected=[expected],actual=actual),sort_keys=True))


def check_cwd_predicates(code, predicates):
    failed = {name:dict(actual=actual,expected=expected)
              for name,(actual,expected) in predicates.items() if actual != expected}
    require(not failed,code,canonical(failed).decode('ascii'))


def cwd_metadata(cwd):
    """Portable directory properties. Device and inode belong to each host."""
    resolved = str(Path(cwd).resolve(strict=True))
    st = Path(cwd).lstat()
    mode = stat.S_IMODE(st.st_mode)
    check_cwd_predicates('OPEN_D_CWD_CHANGED',dict(
        canonical_path=(resolved,cwd),directory=(stat.S_ISDIR(st.st_mode),True),
        owner=(st.st_uid,os.geteuid()),group_other_write=(mode & 0o022,0),
        searchable=(os.access(cwd,os.X_OK),True)))
    return dict(path=cwd,uid=st.st_uid,gid=st.st_gid,mode=mode)


def node_cwd(cwd, metadata, baseline=None):
    try:
        actual = cwd_metadata(cwd)
        current = os.getcwd()
        path_stat = Path(cwd).lstat()
        current_stat = os.stat('.')
    except (OSError,RuntimeError) as exc:
        check_cwd_predicates('OPEN_D_CWD_CHANGED',{'cwd_lookup':(str(exc),cwd)})
    identity = [current_stat.st_dev,current_stat.st_ino]
    expected = baseline['identity'] if baseline is not None else identity
    check_cwd_predicates('OPEN_D_CWD_CHANGED',dict(
        process_cwd=(current,cwd),
        path_device=(path_stat.st_dev,current_stat.st_dev),
        path_inode=(path_stat.st_ino,current_stat.st_ino),
        local_device=(identity[0],expected[0]),local_inode=(identity[1],expected[1]),
        path_owner=(actual['uid'],metadata['uid']),path_group=(actual['gid'],metadata['gid']),
        path_mode=(actual['mode'],metadata['mode']),release_path=(actual['path'],metadata['path']),
        directory_mode=(stat.S_IMODE(current_stat.st_mode),actual['mode']),
        directory_uid=(current_stat.st_uid,actual['uid']),
        directory_gid=(current_stat.st_gid,actual['gid'])))
    return dict(metadata=actual,identity=identity)


def check_bash_entry(env, cwd, job, before_identity):
    """Check at the Bash handoff without importing settings into the validator."""
    check_cwd_predicates('OPEN_D_BASH_WORDS',dict(
        numeric_job=(bool(re.fullmatch('[1-9][0-9]*',job)),True),
        literal_cwd=(bool(re.fullmatch(r'/[A-Za-z0-9_./-]+',cwd)),True),
        sge_workdir=(env.get('SGE_O_WORKDIR'),cwd),slots=(env.get('NSLOTS'),'32'),
        tmpdir=(env.get('TMPDIR'),'/tmp/'+job+'.1.all.q')))
    check_cwd_predicates('OPEN_D_CWD_CHANGED',{'sge_cwd_path':(env.get('SGE_CWD_PATH',cwd),cwd)})
    if isinstance(before_identity,dict):
        node_cwd(cwd,before_identity['metadata'],before_identity)
    else:
        # Historical node review commands accept a local identity pair.
        node_cwd(cwd,cwd_metadata(cwd),dict(identity=before_identity))
    require(not any(k in env for k in ('IFS','CDPATH','BASH_ENV','ENV','SHELLOPTS','BASHOPTS',
            'POSIXLY_CORRECT','BASH_COMPAT','GLOBIGNORE')) and
            not any(k.startswith('BASH_FUNC_') or v.startswith('() {') or
                    (k.startswith('LD_') and k != 'LD_LIBRARY_PATH') for k,v in env.items()),
            'OPEN_D_BASH_STARTUP')
    return library_environment(env.get('LD_LIBRARY_PATH'))


def diagnostic_bodies(binary):
    require(re.fullmatch(r'/[A-Za-z0-9_./-]+',str(binary)) and '..' not in binary.parts,
            'OPEN_D_MPI_PROBE_PATH')
    return {case:'\n'.join((*BODY[:-1],BODY[-1][:-len(VASP)]+str(binary)+' '+case))+'\n'
            for case in ('rank-failure','signal')}


def chain(name):
    """Record each actual hop, including alias parents, without following the final name blindly."""
    current = Path('/')
    pending = list(Path(name).parts[1:])
    require(Path(name).is_absolute() and '..' not in pending,'OPEN_D_SITE_PATH')
    rows = []
    def record(path):
        st = path.lstat()
        row = dict(path=str(path),uid=st.st_uid,gid=st.st_gid,mode=stat.S_IMODE(st.st_mode),
                   device=st.st_dev,inode=st.st_ino,kind=stat.S_IFMT(st.st_mode))
        if stat.S_ISLNK(st.st_mode):
            row['link'] = os.readlink(path)
        else:
            row['effective_writable'] = os.access(path,os.W_OK,effective_ids=True)
        rows.append(row)
        return row
    record(current)
    hops = 0
    while pending:
        part = pending.pop(0)
        if part == '..':
            current = current.parent
            continue
        current /= part
        row = record(current)
        if 'link' in row:
            hops += 1
            require(hops <= 40,'OPEN_D_SITE_ALIAS')
            target = Path(row['link'])
            current = Path('/') if target.is_absolute() else current.parent
            pending[:0] = list(target.parts[1:] if target.is_absolute() else target.parts)
    return str(current),rows


def ownership(rows, operand, users_gid, *, installer_uid=521):
    for r in rows:
        installer = operand == VASP and r['path'] in INSTALLER_DIRS
        if installer:
            require(r['uid'] == installer_uid and r['gid'] == users_gid and r['kind'] == stat.S_IFDIR
                    and r['mode'] == 0o755,'OPEN_D_INSTALLER_SCOPE')
        else:
            require(r['uid'] == 0,'OPEN_D_SITE_OWNER',r['path'])
        if r['kind'] != stat.S_IFLNK:
            require(not r['effective_writable'],'OPEN_D_EFFECTIVE_WRITE',r['path'])
            require(r['kind'] in (stat.S_IFDIR,stat.S_IFREG) and not r['mode'] & 0o6022,
                    'OPEN_D_SITE_MODE',r['path'])


def numeric_owner(rows, *, node=False):
    observed = [r for r in rows if r['path'] in INSTALLER_DIRS]
    require([r['path'] for r in observed] == list(INSTALLER_DIRS),'OPEN_D_INSTALLER_SCOPE')
    uid = observed[0]['uid'] if node else 521
    require(not node or uid != os.geteuid(), 'OPEN_D_INSTALLER_SCOPE')
    ownership(rows,VASP,observed[0]['gid'],installer_uid=uid)
    return dict(uid=uid,gid=observed[0]['gid'],directories=list(INSTALLER_DIRS),
                risk='Directory owner can replace entries between integrity measurements',
                identity_authenticated=False)


@contextmanager
def operand_context(operand):
    try:
        yield
    except (InputError,OSError,ValueError,subprocess.SubprocessError) as exc:
        code = getattr(exc,'code','OPEN_D_ELF_INSPECTION')
        detail = getattr(exc,'field',str(exc))
        message = f'operand={operand} canonical={os.path.realpath(operand)} {detail}'
        raise InputError(code,message.strip(),getattr(exc,'exit_code',3)) from exc


def check_witness_target(target,digest):
    path = Path(target)
    root = Path.home()/'AI-Chem-runtime/evidence/step1-3-d'
    require(digest == WITNESS_BINARY and path.parent.parent in (root/MPI_ROOT,root/MPI_RECOVERY_ROOT,root/MPI_CWD_RECOVERY_ROOT,root/MPI_RUNTIME_RECOVERY_ROOT,root/MPI_SEARCH_RECOVERY_ROOT,root/MPI_RANK_RECOVERY_ROOT)
            and path.name == 'mpi-witness'
            and (path.parent.name == 'bin' or re.fullmatch(r'build-[a-z0-9_]{8}',path.parent.name)),
            'OPEN_D_WITNESS_SCOPE',str(path))


def dynamic_tags(output, target, *, witness_digest=None):
    """Consume numeric GNU readelf tags under LC_ALL=C. Keep tag and component order."""
    header = re.findall(r'Dynamic section at offset .* contains (\d+) entries:',output)
    records = re.findall(r'^\s*(0x[0-9a-fA-F]+)\s+\([^\n]*?\)([^\n]*)$',output,re.M)
    require(len(header) == 1 and int(header[0]) == len(records) and records and
            int(records[-1][0],16) == 0,'OPEN_D_DYNAMIC_TABLE')
    allowed = DYNAMIC_TAGS
    if target == '/bin/bash':
        allowed |= BASH_PRELINK_TAGS
    elif Path(target).is_relative_to('/lib64') or Path(target).is_relative_to('/usr/lib64'):
        allowed |= SYSTEM_PRELINK_TAGS
    search,needed = [],[]
    require(sum(int(tag,16) == 0 for tag,_ in records) == 1,'OPEN_D_DYNAMIC_TABLE')
    for tag,description in records:
        tag = int(tag,16)
        require(tag not in (0x6ffffefa,0x6ffffefb,0x6ffffefc,0x7ffffffd,0x7fffffff),'OPEN_D_ELF_AUDIT_FILTER')
        require(tag in allowed,'OPEN_D_DYNAMIC_TAG',hex(tag))
        if tag in (1,15,29):
            match = re.fullmatch(r'[^\[\]]*\[([^\[\]]*)\]\s*',description)
            require(match,'OPEN_D_DYNAMIC_STRING')
            value = match[1]
            if tag == 1:
                require(re.fullmatch(r'[A-Za-z0-9_+.-]+',value) and value not in ('.','..'),'OPEN_D_NEEDED')
                needed.append(value)
            else:
                parts = value.split(':')
                require(parts == [MPI_LIB],'OPEN_D_ELF_SEARCH_DIRECTORY',repr(parts))
                search.append(dict(tag='RPATH' if tag == 15 else 'RUNPATH',components=parts))
    if witness_digest is not None:
        check_witness_target(target,witness_digest)
    rpath_only = target == ORTERUN or target in MPI_RPATH_OBJECTS
    expected = []
    scope = 'no object-local search tags'
    if rpath_only:
        expected = ['RPATH']
        scope = 'RPATH precedes LD_LIBRARY_PATH and may apply down the dependency chain'
    elif target == VASP or witness_digest is not None:
        expected = ['RPATH','RUNPATH']
        scope = 'RUNPATH supersedes RPATH; follows LD_LIBRARY_PATH for direct dependencies only'
    observed = [row['tag'] for row in search]
    require(sorted(observed) == expected,'OPEN_D_ELF_TAG_SET',
            f'target={target} expected={expected} observed={observed}')
    return dict(needed=needed,search=search,scope=scope)


def sample_elf(operand, *, witness_digest=None, node_ownership=False, identity=False):
    operand = str(operand)
    with operand_context(operand):
        target,rows = chain(operand)
        return _sample_elf(operand,target,rows,witness_digest,node_ownership,identity)


def _sample_elf(operand,target,rows,witness_digest,node_ownership,identity):
    require(rows[-1]['kind'] == stat.S_IFREG and not rows[-1]['mode'] & 0o6022,'OPEN_D_SITE_MODE')
    try:
        os.getxattr(target,'security.capability')
    except OSError as exc:
        if exc.errno not in (errno.ENODATA,errno.ENOTSUP):
            raise
    else:
        raise InputError('OPEN_D_PRIVILEGED_ELF')
    with open_read(target) as f:
        ident = f.read(20)
    require(ident.startswith(b'\x7fELF\x02\x01\x01') and ident[18:20] == b'\x3e\x00','OPEN_D_ELF_ARCH')
    before = inspect(target)
    if witness_digest is not None:
        check_witness_target(target,witness_digest)
        require(target == operand and rows[-1]['uid'] == os.geteuid() == 1078
                and rows[-1]['mode'] == 0o700 and before['sha256'] == witness_digest,
                'OPEN_D_WITNESS_PIN',before['sha256'])
        boundary.trusted_path(target,(0,1078))
    elif target in SITE_HASH or operand in (MPI,VASP):
        require(operand in (MPI,ORTERUN,VASP) and target == (VASP if operand == VASP else ORTERUN) and
                before['sha256'] == SITE_HASH[target] and rows[-1]['uid'] == rows[-1]['gid'] == 0 and
                rows[-1]['mode'] == 0o755,'OPEN_D_SITE_EXECUTABLE')
    tool = boundary.protected_target('/usr/bin/readelf')
    result = subprocess.run([str(tool),'-W','-l','-d',target],cwd='/',env={'LC_ALL':'C'},stdin=subprocess.DEVNULL,
                            capture_output=True,timeout=15)
    require(result.returncode == 0 and not result.stderr,'OPEN_D_READELF',
            f'rc={result.returncode} stderr={result.stderr[:512]!r}')
    output = result.stdout.decode('ascii')
    elf = dynamic_tags(output,target,witness_digest=witness_digest)
    elf['interpreters'] = re.findall(r'\[Requesting program interpreter: ([^\]]+)\]',output)
    if operand in (MPI,VASP) or witness_digest is not None:
        require(elf['interpreters'] == ['/lib64/ld-linux-x86-64.so.2'],'OPEN_D_INTERPRETER')
    require(chain(operand) == (target,rows) and inspect(target) == before,'OPEN_D_SITE_CHANGED')
    risk = None
    if operand == VASP:
        risk = numeric_owner(rows,node=node_ownership)
    elif witness_digest is None:
        ownership(rows,operand,None)
    record = dict(operand=operand,canonical=target,components=rows,sha256=before['sha256'],
                  elf=elf,third_party=risk)
    if identity:
        names = re.findall(r'^\s*0x0*e\s+\(SONAME\)\s+Library soname: \[([^\[\]]+)\]\s*$',
                           output,re.M)
        raw_count = len(re.findall(r'^\s*0x0*e\s+\(',output,re.M))
        require(raw_count == len(names) <= 1,'OPEN_D_ELF_SONAME',operand)
        record['elf_identity'] = dict(type=int.from_bytes(ident[16:18],'little'),soname=names[0] if names else None)
    return record


def candidate(path):
    plan = loads(checked_bytes(path,CANDIDATE))
    require(plan['mode'] == MODE and plan['identity']['stage_id'] == 's01_e6' and
            plan['identity']['calculation_id'] == 'ac13_d_fm01' and plan['script']['sha256'] == SCRIPT
            and plan['dispatch_allowed'] is False and plan['scientific_gate'] == 'PENDING','OPEN_D_SITE_SCOPE')
    return plan


def prior_runtime(path, plan):
    root = Path(path).parent.parent/'node-field/handoff-node134-direct-wait-after-39677'
    measurement = loads(checked_bytes(root/'collection-ptxctmfv/measurement',plan['diagnostic']['pins']['measurement']))
    require(measurement['job_id'] == '39682' and measurement['check'] == 'MEASURED','OPEN_D_PRIOR_RUNTIME')
    runtime = loads(checked_bytes(root/'recovery-policy.json',measurement['policy_sha256']))
    cache, = [p for p in runtime['bootstrap_files'] if p['path'] == '/etc/ld.so.cache']
    return dict(policy_sha256=measurement['policy_sha256'],job_path=runtime['job_path'],cache=cache)


def dossier(path):
    p = candidate(path)
    raw = checked_bytes(Path(p['cwd'])/'run.sh',SCRIPT)
    require(raw == '\n'.join(p['script']['source_lines']).encode() and
            checked_bytes(Path(p['cwd'])/'provenance/manifest.json',p['manifest_sha256']),'OPEN_D_SITE_BUNDLE')
    diag = p['diagnostic']
    argv = diag['argv']
    require(argv['ordinary'] == ['bash','/opt/sge/default/spool/node134/job_scripts/39639',''] and
            argv['direct'] == ['/bin/bash','./run.sh',''] and diag['termination'] == 'ACCOUNTING_DISAGREEMENT',
            'OPEN_D_SITE_ARGV')
    objects = {}
    for name in (MPI,VASP):
        try:
            objects[name] = sample_elf(name)
        except (InputError,OSError,KeyError,ValueError,subprocess.TimeoutExpired) as exc:
            objects[name] = dict(issue=getattr(exc,'code',type(exc).__name__),detail=str(exc))
    directories = {}
    for name in (INTEL,MKL,MPI_LIB):
        target,rows = chain(name)
        ownership(rows,name,None)
        require(rows[-1]['kind'] == stat.S_IFDIR,'OPEN_D_LIBRARY_DIRECTORY')
        directories[name] = dict(canonical=target,components=rows)
    prior = prior_runtime(path,p)
    return dict(prior_runtime=prior,version=2,mode='open_d_site_review',candidate_sha256=CANDIDATE,source=reviewed_script(raw),
                diagnostic_argv=dict(vectors=argv,terminator='final empty item from NUL splitting',
                    login=False,disposition='same measured Bash; argv[0] spelling and script operand differ'),
                environment_changes=diag['environment'],signals=diag['signals'],fds=diag['fds'],
                accounting='ACCOUNTING_DISAGREEMENT',objects=objects,directories=directories,
                sampling_host=socket.gethostname(),scope='master_only',integrity_model='numeric_owner_v2',
                operator_uid=os.getuid(),master_ld_library_path=os.getenv('LD_LIBRARY_PATH'),
                proposed_libraries=library_environment(INTEL),
                proposed_profile=dict(queue='all.q@node134',pe='mpi_32',slots=32,initial_job_path=prior['job_path'],pilot_h_rt='01:00:00',approved=False),
                rehearsal=dict(max_allocations=1,non_scientific=True,h_rt='00:05:00',cleanup_reserve_seconds=60,
                    rank_source_sha256=inspect(Path(__file__).resolve().with_name('open_d_mpi_probe.c'))['sha256'],
                    fresh_fence_required=True,historical_reconciliation=list(JOBS),environment_key_disposition='operator reviewed job and diagnostic changes; SHELL remains material'),**STRICT)


def check_closure(stdout, objects, executable, loader):
    """Follow the actual selected objects. Require every DT_NEEDED edge and no orphan DSOs."""
    names,interp = boundary.loader_listing(stdout)
    require(interp and boundary.protected_target(interp) == Path(loader),'OPEN_D_SITE_LOADER')
    require(set(names) == set(objects),'OPEN_D_SITE_CLOSURE')
    todo = list(executable['elf']['needed'])
    visited = set()
    while todo:
        name = todo.pop()
        if name == 'ld-linux-x86-64.so.2' or name in visited:
            continue
        require(name in objects and objects[name]['operand'] == names[name],'OPEN_D_SITE_NEEDED',name)
        visited.add(name)
        todo.extend(objects[name]['elf']['needed'])
    require(visited == set(objects),'OPEN_D_SITE_ORPHAN')
    return names


def allocation(plan, token):
    env = os.environ
    job = env.get('JOB_ID','')
    r = plan['diagnostic']['runtime']
    require(socket.gethostname() == 'node134' and os.getuid() == os.geteuid() == r['uid'] == 1078 and
            re.fullmatch('[1-9][0-9]*',job) and job not in JOBS and re.fullmatch('[0-9a-f]{32}',token)
            and env.get('JOB_NAME') == 'ac_'+token and env.get('AI_CHEM_RUN_TOKEN') == token,
            'OPEN_D_NODE_SCOPE')
    tmp = Path('/tmp')/(job+'.1.all.q')
    spool = Path(r['active_jobs'])/(job+'.1')
    owner = (0,r['spool_uid'])
    require(r['spool_uid'] != 1078 and env.get('TMPDIR') == str(tmp) and all(env.get(k) == v for k,v in
            dict(QUEUE='all.q',PE='mpi_32',NSLOTS='32',NHOSTS='1',NQUEUES='1',SGE_TASK_ID='undefined',
                 PE_HOSTFILE=str(spool/'pe_hostfile')).items()),'OPEN_D_NODE_SCOPE')
    config = read_small(boundary.trusted_path(spool/'config',owner))
    pe = read_small(boundary.trusted_path(spool/'pe_hostfile',owner))
    fields = spool_fields(config)
    require(all(fields.get(k) == v for k,v in dict(job_id=job,ja_task_id='0',host='node134',queue='all.q',
            pe='mpi_32',pe_slots='32',host_slots='32',job_name='ac_'+token,job_owner=pwd.getpwuid(1078).pw_name,
            cwd=os.getcwd(),pe_hostfile=str(spool/'pe_hostfile')).items()),'OPEN_D_NODE_SPOOL')
    from ai_chem_input.paths import safe_path
    scratch = safe_path(tmp).stat()
    require(scratch.st_uid == 1078 and not scratch.st_mode & 0o022 and stat.S_ISDIR(scratch.st_mode),
            'OPEN_D_NODE_SCRATCH')
    machines = read_small(tmp/'machines')
    require(len(pe.splitlines()) == 1 and len(pe.split()) == 4 and pe.split()[:3] ==
            [b'node134',b'32',b'all.q@node134'] and machines.splitlines() == [b'node134']*32,'OPEN_D_NODE_ALLOCATION')
    count = fields.get('njob_args','')
    require(re.fullmatch(r'[1-9][0-9]?',count) and int(count) <= 16 and
            set(k for k in fields if k.startswith('job_arg')) == {'job_arg'+str(i) for i in range(1,int(count)+1)}
            and os.path.isabs(fields.get('script_file','')), 'OPEN_D_NODE_ENTRY')
    entry = [fields['script_file']]+[fields['job_arg'+str(i)] for i in range(1,int(count)+1)]
    return dict(job=job,token=token,config_sha256=sha256(config),pe_sha256=sha256(pe),
                machines_sha256=sha256(machines),entry=entry)


def rehearsal_argv(review):
    root = Path(review['scratch_cwd'])
    token = review['token']
    from ai_chem_input.submission.sge import job_path_value
    required = ['-clear','-terse','-b','y','-shell','n','-r','n','-cwd','-hard','-q','all.q@node134',
                '-pe','mpi_32','32','-N','ac_'+token,'-j','y','-o',str(root/'joined.log'),
                '-v','AI_CHEM_RUN_TOKEN='+token+',AI_CHEM_MANIFEST_SHA256='+review['draft_sha256']+
                ',PATH='+job_path_value(review)+',SGE_CELL='+review['runtime']['cell'],'-l','h_rt=00:05:00']
    entry = [str(root/'bin/rehearsal-entry'),sha256(canonical(review)),token]
    return [review['client']['qsub_path'],*required,*entry]


def bound_fence(review, token, scope):
    """Read the site Controller's durable intent. The review predates the fence."""
    root = Path(review['draft']).parent
    draft = loads(checked_bytes(root/'intent.draft.json',review['draft_sha256']))
    from ai_chem_input.submission import field
    leg = review.get('leg',field.MPI_LEG)
    roots = {field.MPI_LEG:MPI_ROOT,field.MPI_RECOVERY_LEG:MPI_RECOVERY_ROOT,
             field.MPI_CWD_RECOVERY_LEG:MPI_CWD_RECOVERY_ROOT,
             field.MPI_RUNTIME_RECOVERY_LEG:MPI_RUNTIME_RECOVERY_ROOT,
             field.MPI_SEARCH_RECOVERY_LEG:MPI_SEARCH_RECOVERY_ROOT,
             field.MPI_RANK_RECOVERY_LEG:MPI_RANK_RECOVERY_ROOT}
    predecessors = {field.MPI_LEG:{},field.MPI_RECOVERY_LEG:{'39913':field.MPI_LEG},
                    field.MPI_CWD_RECOVERY_LEG:{'39913':field.MPI_LEG,'39918':field.MPI_RECOVERY_LEG},
                    field.MPI_RUNTIME_RECOVERY_LEG:{'39913':field.MPI_LEG,'39918':field.MPI_RECOVERY_LEG,
                                                    '40016':field.MPI_CWD_RECOVERY_LEG},
                    field.MPI_SEARCH_RECOVERY_LEG:{'39913':field.MPI_LEG,'39918':field.MPI_RECOVERY_LEG,
                                                   '40016':field.MPI_CWD_RECOVERY_LEG,'40017':field.MPI_RUNTIME_RECOVERY_LEG}}
    predecessors[field.MPI_RANK_RECOVERY_LEG] = {**predecessors[field.MPI_SEARCH_RECOVERY_LEG],
                                                 '40050':field.MPI_SEARCH_RECOVERY_LEG}
    require(leg in roots and Path(review['draft']) == root/'intent.draft.json' and root.name == roots[leg] and
            draft['leg'] == leg and Path(draft['fence']).name == f'node134-field-v1-{leg}.fence' and
            draft['dispatch_allowed'] is False and draft['scientific_gate'] == 'PENDING' and
            draft['token'] == token and draft['candidate_sha256'] == CANDIDATE and
            set(draft['history']) == (set(JOBS) | predecessors[leg].keys()), 'OPEN_D_DRAFT_ID')
    if predecessors[leg]:
        prior_job = next(reversed(predecessors[leg]))
        require(review['execution_scope'] == 'mpi-only' and review['prior_failure'] == draft['history'][prior_job]
                and scope['job'] not in predecessors[leg],'OPEN_D_RECOVERY_BINDING')
        for job,prior_leg in predecessors[leg].items():
            previous = Path(draft['fence']).with_name(f'node134-field-v1-{prior_leg}.fence')
            checked_bytes(previous,draft['history'][job]['fence_sha256'])
    fence = loads(read_small(draft['fence']))
    require(fence['token'] == token and fence['root'] == str(root) and
            fence['draft_sha256'] == review['draft_sha256'] and
            fence['release_sha256'] == sha256(canonical(review)) and
            read_small(root/(draft['leg']+'.id')) == scope['job'].encode() and
            fence['rqs_sha256'] == review['rqs_sha256'] and fence['dialect_sha256'] == review['dialect_sha256']
            and fence['terminal_jobs'] == draft['history'],
            'OPEN_D_ACQUISITION_FENCE')
    check_fence_admission(fence)
    from ai_chem_input.submission.sge import command, command_digest
    argv = rehearsal_argv(review)
    spec = command(review['client'],'qsub',root,argv[1:])
    require(fence['argv'] == argv and argv[-3:] == scope['entry'] and
            fence['command_digest'] == command_digest(spec),'OPEN_D_ACQUISITION_COMMAND')
    require(scope['entry'][0] == str(root/'bin'/'rehearsal-entry') and
            boundary.verify_pin(review['entry'],owners=(0,1078)) == Path(scope['entry'][0]),
            'OPEN_D_ACQUISITION_ENTRY')


def check_fence_admission(fence):
    a = fence['admission']
    require(a['permitted'] is True and a['cap'] == 320 and a['S_requested'] == 32 and
            all(type(a[k]) is int and a[k] >= 0 for k in ('S_seen','S_unseen'))
            and a['S_seen']+a['S_unseen']+32 <= 320,'OPEN_D_ADMISSION')


def portable_components(rows):
    # Master and execution nodes can mount identical bytes on different devices.
    return [{k:v for k,v in row.items() if k not in ('device','inode')} for row in rows]


def execution_roles(review):
    scope = review.get('execution_scope')
    require(scope in (None,'mpi-only','production'),'OPEN_D_PROBE_SCOPE')
    return (MPI,) if scope == 'mpi-only' else (MPI,VASP)


def node_executable(operand, review):
    if operand == VASP and review.get('execution_scope') == 'production':
        return sample_elf(operand,node_ownership=True)
    return sample_elf(operand)


def node_prerequisites(plan, review, token, *, defer_runtime=False):
    scope = allocation(plan,token)
    bound_fence(review,token,scope)
    require(review['candidate_sha256'] == CANDIDATE and review['runtime'] == plan['diagnostic']['runtime']
            and review['integrity_model'] == 'numeric_owner_v2','OPEN_D_INTEGRITY_MODEL')
    require(review['token'] == token and review['scratch_cwd'] == os.getcwd() == str(Path(review['draft']).parent) != plan['cwd'] and
            not os.path.lexists('/etc/ld.so.preload') and os.confstr('CS_GNU_LIBC_VERSION') == 'glibc 2.12',
            'OPEN_D_NODE_LOADER_ENV')
    historical = plan['diagnostic']['runtime']
    cache = dict(path='/etc/ld.so.cache',sha256=review['node_cache_sha256'])
    libs = library_environment(INTEL)
    if defer_runtime:
        require(review.get('version') == 6 and review['execution_scope'] == 'mpi-only','OPEN_D_PROBE_SCOPE')
        return scope,historical['loader']['path'],cache,libs
    loader = str(boundary.verify_pin(historical['loader']))
    boundary.verify_pin(cache)
    require(str(boundary.protected_target('/lib64/ld-linux-x86-64.so.2')) == loader and Path(loader).name == 'ld-2.12.so','OPEN_D_NODE_LOADER')
    for directory in libs['components']+[MPI_LIB]:
        require(boundary.protected_target(directory).is_dir(),'OPEN_D_NODE_DIRECTORY')
    for role in execution_roles(review):
        obj = node_executable(role,review)
        require(portable_components(obj['components']) == review['components'][role],
                'OPEN_D_PATH_IDENTITY_CHANGED',role)
    return scope,loader,cache,libs


def pinned_dependency(operand, pin):
    obj = sample_elf(operand)
    require(dict(path=obj['canonical'],sha256=obj['sha256']) == pin,'OPEN_D_NODE_LIBRARY_PINS',
            f"operand={operand} canonical={obj['canonical']} sha256={obj['sha256']} expected={pin}")
    return obj


def loader_objects(stdout,role,manifest,elf,loader):
    names,_ = boundary.loader_listing(stdout)
    require(names.keys() == manifest.keys(),'OPEN_D_NODE_LIBRARY_PINS',
            f"operand={role} differing names={sorted(names.keys() ^ manifest.keys())}")
    objects = {name:pinned_dependency(path,manifest[name]) for name,path in names.items()}
    check_closure(stdout,objects,elf,loader)
    return objects


def node_evidence(plan, review, captures, token):
    scope,loader,cache,libs = node_prerequisites(plan,review,token)
    require(captures['allocation'] == scope and captures['cache_sha256'] == cache['sha256'],
            'OPEN_D_CAPTURE_SCOPE')
    require(sha256(canonical(search_inventory(review['closures']))) == captures['inventory_sha256'],
            'OPEN_D_SEARCH_LAYOUT_CHANGED')
    require(set(captures['probes']) == set(review['closures']) == set(execution_roles(review)),'OPEN_D_PROBE_SCOPE')
    result = {}
    for role in execution_roles(review):
        elf = node_executable(role,review)
        capture = captures['probes'][role]
        require(capture['argv'] == [loader,'--list',role] and capture['cwd'] == os.getcwd() and
                capture['returncode'] == 0 and capture['env'] ==
                dict(LC_ALL='C',LD_DEBUG='libs',LD_LIBRARY_PATH=libs['post_script']),
                'OPEN_D_NODE_PROBE')
        folder = Path(capture['stdout']).parent
        stem = Path(role).name
        require(folder.parent == Path(review['scratch_cwd']) and folder.name.startswith('elf-capture-') and
                capture['stdout'] == str(folder/(stem+'.stdout')) and capture['stderr'] == str(folder/(stem+'.stderr'))
                and read_small(folder/'captures.json') == canonical(captures) and
                read_small(folder/(stem+'.result')) == canonical(capture), 'OPEN_D_CAPTURE_SCOPE')
        stdout = checked_bytes(capture['stdout'],capture['stdout_sha256'])
        trace = checked_bytes(capture['stderr'],capture['stderr_sha256']).decode('ascii')
        require('find library=' in trace and 'trying file=' in trace,'OPEN_D_LOADER_TRACE')
        objects = loader_objects(stdout,role,review['closures'][role],elf,loader)
        result[role] = dict(executable=elf,closure=objects,loader_stdout_sha256=sha256(stdout),
                            search_trace_sha256=capture['stderr_sha256'],
                            search_attempts=re.findall(r'trying file=([^\n]+)',trace))
    return dict(captures_path=str(folder/'captures.json'),allocation=scope,phase='post_script_initial_ELF_only',objects=result,loader=plan['diagnostic']['runtime']['loader'],
                cache=cache,mca_runtime='UNVERIFIED',vasp_late_loads='UNVERIFIED',**STRICT)


# glibc 2.12 x86-64 uses TLS and AT_PLATFORM combinations. The loader's
# LD_DEBUG trace is checked separately for vendor-specific search extensions.
LEGACY_HWCAP_SUFFIXES = ('tls/x86_64','tls','x86_64','')
LEGACY_RTKAIO = '/lib64/rtkaio/librt.so.1'
SYSTEM_SEARCH_DIRS = ('/lib64','/usr/lib64')


def search_scope(library_paths=None, embedded=None, *, archived=False):
    policy = role_paths(archived=archived)
    if library_paths is None:
        library_paths = {'launcher':policy['launcher']}
    if embedded is None:
        embedded = [MPI_LIB]
    require(set(embedded) <= {MPI_LIB},'OPEN_D_ELF_SEARCH_DIRECTORY')
    for role,value in library_paths.items():
        require(value == policy.get('witness' if role == 'vasp' else role) and isinstance(value,str),'OPEN_D_LIBRARY_TAIL',role)
    return dict(library_paths=dict(library_paths),embedded=sorted(set(embedded)),defaults=list(SYSTEM_SEARCH_DIRS),
                hwcap=list(LEGACY_HWCAP_SUFFIXES))


def search_directories(scope, *, archived=False):
    require(scope == search_scope(scope['library_paths'],scope['embedded'],archived=archived),'OPEN_D_SEARCH_SCOPE')
    roots = {str(Path(path)) for value in scope['library_paths'].values() for path in value.split(':')}
    roots.update(scope['embedded'])
    roots.update(scope['defaults'])
    return sorted(str(Path(root)/suffix) for root in roots for suffix in scope['hwcap'])


def relevant_cache_entries(listing, names):
    entries = []
    for line in listing.splitlines():
        words = line.split()
        if words and words[0] in names:
            match = re.fullmatch(r'\s*(\S+)\s+\(([^)]+)\)\s+=>\s+(/\S+)',line)
            require(match and '..' not in Path(match[3]).parts,'OPEN_D_CACHE_INVENTORY',line)
            entries.append(dict(name=match[1],abi=match[2],spelling=match[3]))
    return entries


def is_rtkaio(path):
    return Path(path).parent == Path(LEGACY_RTKAIO).parent


def rtkaio_observation(directories, cache, rows):
    sources = set()
    if str(Path(LEGACY_RTKAIO).parent) in directories:
        sources.add('directory')
    if any(entry['name'] == 'librt.so.1' and is_rtkaio(entry['spelling']) for entry in cache):
        sources.add('cache')
    evidence = [row for row in rows if row['name'] == 'librt.so.1' and
                (is_rtkaio(row['spelling']) or is_rtkaio(row['canonical']))]
    for row in evidence:
        sources.update(row['sources'])
    return dict(path=LEGACY_RTKAIO,scope='CANDIDATE' if sources else 'EXCLUDED',sources=sorted(sources),
                selection='NOT_PROBED',candidates=evidence)


def search_inventory(closures, *, scope=None, on_error=None):
    """Check direct candidates in loader search directories and cache entries."""
    scope = search_scope() if scope is None else scope
    directories = search_directories(scope)
    expected = {}
    for manifest in closures.values():
        for name,pin in manifest.items():
            require(re.fullmatch(r'[A-Za-z0-9_+.-]+',name) and name not in ('.','..'),'OPEN_D_NEEDED')
            expected.setdefault(name,[]).append(pin)
    rows = {}

    def check(spelling, callback, *args):
        try:
            return callback(*args)
        except (InputError,OSError,ValueError) as exc:
            if on_error is None:
                raise
            on_error(str(spelling),exc)

    def verify_candidate(name, spelling, source):
        key = name,str(spelling)
        if key in rows:
            rows[key]['sources'] = sorted(set(rows[key]['sources']) | {source})
            return
        canonical_path,components = chain(spelling)
        row = dict(name=name,spelling=str(spelling),sources=[source],canonical=canonical_path,
                   components=portable_components(components),status='UNVERIFIED')
        rows[key] = row
        ownership(components,str(spelling),None)
        require(components[-1]['kind'] == stat.S_IFREG,'OPEN_D_SEARCH_ALTERNATIVE',str(spelling))
        with open_read(canonical_path) as stream:
            ident = stream.read(20)
        if ident.startswith(b'\x7fELF\x01'):
            row['status'] = 'EXCLUDED_ELF32'
            return
        require(ident.startswith(b'\x7fELF\x02\x01') and ident[18:20] == b'\x3e\x00',
                'OPEN_D_SEARCH_ALTERNATIVE',str(spelling))
        row['pin'] = pin = dict(path=canonical_path,sha256=inspect(canonical_path)['sha256'])
        row['status'] = 'PINNED' if pin in expected[name] else 'UNAPPROVED'
        require(chain(spelling) == (canonical_path,components),'OPEN_D_SEARCH_CHANGED',str(spelling))
        require(row['status'] == 'PINNED','OPEN_D_SEARCH_ALTERNATIVE',str(spelling))

    present = []
    for directory in directories:
        operand = Path(directory)
        try:
            operand.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            if on_error is None:
                raise
            on_error(directory,exc)
            continue
        def protected_dir():
            target,components = chain(operand)
            ownership(components,directory,None)
            require(Path(target).is_dir(),'OPEN_D_SEARCH_DIRECTORY',directory)
            return True

        if check(directory,protected_dir):
            present.append(directory)
            for name in sorted(expected):
                spelling = operand/name
                try:
                    spelling.lstat()
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    if on_error is None:
                        raise
                    on_error(str(spelling),exc)
                    continue
                check(spelling,verify_candidate,name,spelling,'directory')

    cmd = [str(boundary.protected_target('/sbin/ldconfig')),'-p','-C','/etc/ld.so.cache']
    result = subprocess.run(cmd,env={'LC_ALL':'C'},cwd='/',capture_output=True,timeout=10)
    require(result.returncode == 0 and not result.stderr,'OPEN_D_CACHE_INVENTORY')
    listing = result.stdout.decode('utf-8','surrogateescape')
    cache = relevant_cache_entries(listing,expected)
    for entry in cache:
        check(entry['spelling'],verify_candidate,entry['name'],Path(entry['spelling']),'cache')
    candidates = [rows[key] for key in sorted(rows)]
    return dict(scope=scope,directories=directories,present=present,candidates=candidates,cache=cache,
                cache_listing_sha256=sha256(result.stdout),cache_listing=listing,
                rtkaio=rtkaio_observation(directories,cache,candidates))


def verify_search_inventory(inventory, admitted, scope, *, archived=False):
    """Replay the recorded node search namespace without probing master paths."""
    directories = search_directories(scope,archived=archived)
    require(inventory['scope'] == scope and inventory['directories'] == directories
            and set(inventory['present']) <= set(directories) and
            inventory['cache_listing_sha256'] == sha256(inventory['cache_listing'].encode('utf-8','surrogateescape')),
            'OPEN_D_SEARCH_REPLAY')
    cache = relevant_cache_entries(inventory['cache_listing'],admitted)
    require(inventory['cache'] == cache,'OPEN_D_CACHE_INVENTORY')
    cache_pairs = {(entry['name'],entry['spelling']) for entry in cache}
    rows = {}
    for row in inventory['candidates']:
        name,spelling = key = row['name'],row['spelling']
        expected = []
        if str(Path(spelling).parent) in inventory['present'] and Path(spelling).name == name:
            expected.append('directory')
        if key in cache_pairs:
            expected.append('cache')
        require(key not in rows and name in admitted and row['sources'] == sorted(expected) and expected,
                'OPEN_D_SEARCH_REPLAY',spelling)
        ownership(row['components'],spelling,None)
        require(row['components'][-1]['path'] == row['canonical'] and row['components'][-1]['kind'] == stat.S_IFREG,
                'OPEN_D_SEARCH_REPLAY',spelling)
        require(row['status'] == 'EXCLUDED_ELF32' or
                (row['status'] == 'PINNED' and row['pin'] == admitted[name] and row['canonical'] == row['pin']['path']),
                'OPEN_D_SEARCH_ALTERNATIVE',spelling)
        rows[key] = row
    require(cache_pairs <= rows.keys() and inventory['rtkaio'] ==
            rtkaio_observation(directories,cache,inventory['candidates']),'OPEN_D_SEARCH_REPLAY')
    return rows


def acquire(plan, review, token):
    """Only the fixed historical loader may run. No subprocess receives the outer environment."""
    scope,loader,cache,libs = node_prerequisites(plan,review,token)
    dest = Path(tempfile.mkdtemp(prefix='elf-capture-',dir=os.getcwd()))
    print('Raw loader evidence: '+str(dest),file=sys.stderr,flush=True)
    captures = dict(allocation=scope,cache_sha256=cache['sha256'],probes={})
    # Before loading, check reviewed objects and their DT_NEEDED graph. The
    # operator must separately review the active cache and possible alternatives.
    require(set(review['closures']) == set(execution_roles(review)),'OPEN_D_PROBE_SCOPE')
    for role in execution_roles(review):
        executable = node_executable(role,review)
        manifest = review['closures'][role]
        require(isinstance(manifest,dict) and manifest,'OPEN_D_NODE_LIBRARY_PINS')
        available = set(manifest) | {'ld-linux-x86-64.so.2'}
        require(set(executable['elf']['needed']) <= available,'OPEN_D_NODE_NEEDED')
        for pin in manifest.values():
            with operand_context(pin['path']):
                path = boundary.verify_pin(pin)
            obj = pinned_dependency(str(path),pin)
            require(set(obj['elf']['needed']) <= available,'OPEN_D_NODE_NEEDED',str(path))
    candidates = search_inventory(review['closures'])
    (dest/'search-inventory.json').write_bytes(canonical(candidates))
    for role in execution_roles(review):
        argv = [loader,'--list',role]
        env = dict(LC_ALL='C',LD_DEBUG='libs',LD_LIBRARY_PATH=libs['post_script'])
        record = dict(argv=argv,env=env,cwd=os.getcwd(),returncode=None)
        captures['probes'][role] = record
        stem = dest/Path(role).name
        (stem.with_suffix('.command')).write_bytes(canonical(record))
        with stem.with_suffix('.stdout').open('xb') as out, stem.with_suffix('.stderr').open('xb') as err:
            completed = subprocess.run(argv,env=env,cwd=os.getcwd(),stdin=subprocess.DEVNULL,
                                       stdout=out,stderr=err,timeout=15)
        record['returncode'] = completed.returncode
        for key in ('stdout','stderr'):
            path = stem.with_suffix('.'+key)
            record[key] = str(path)
            record[key+'_sha256'] = inspect(path)['sha256']
        (stem.with_suffix('.result')).write_bytes(canonical(record))
        require(completed.returncode == 0,'OPEN_D_LOADER_FAILED')
    captures['inventory_sha256'] = sha256(canonical(candidates))
    (dest/'captures.json').write_bytes(canonical(captures))
    return node_evidence(plan,review,captures,token)


def rank_snapshot(raw, case, rank, scope):
    from ai_chem_input.submission.handoff import mapped_files
    lines = raw.decode('ascii').splitlines()
    first = (r'rank=(\d+) size=32 host=node134 job=(\d+) token=([0-9a-f]{32}) '
             r'pid=([1-9]\d*) ppid=([1-9]\d*) pgid=([1-9]\d*) case=(rank-failure|signal)')
    match = re.fullmatch(first,lines[0] if lines else '')
    require(match and (match[1],match[2],match[3],match[7]) == (str(rank),scope['job'],scope['token'],case),
            'OPEN_D_RANK_IDENTITY')
    check_library_path('witness',int(match[4]),[v.removeprefix('library_path=') for v in lines if v.startswith('library_path=')])
    require(lines[1].startswith('library_path='),'OPEN_D_RANK_IDENTITY')
    procstat = [v[5:] for v in lines if v.startswith('stat ')]
    require(len(procstat) == 1 and procstat[0].startswith(match[4]+' (mpi-witness) '),'OPEN_D_RANK_PID')
    fields = procstat[0].rsplit(') ',1)[1].split()
    require(len(fields) >= 20 and fields[1:3] == [match[5],match[6]] and fields[19].isdigit()
            and int(fields[19]) > 0,'OPEN_D_RANK_PID')
    for label in ['SigBlk:', 'SigIgn:', 'SigCgt:']:
        require(sum(v.startswith('status '+label) for v in lines) == 1,'OPEN_D_RANK_SIGNALS')
    for fd in range(3):
        require(sum(v.startswith('fd%d '%fd) for v in lines) == 1 and
                sum(v.startswith('fdinfo%d flags:'%fd) for v in lines) == 1,'OPEN_D_RANK_FDS')
    # The program's return intention is evidence of control flow, never a wait receipt.
    expected = ('finalized received=15 planned_exit=0' if case == 'signal' else
                'finalized received=0 planned_exit='+('73' if rank == 0 else '0'))
    require(lines[-1] == expected,'OPEN_D_RANK_INCOMPLETE')
    maps = mapped_files(('\n'.join(v[4:] for v in lines if v.startswith('map '))+'\n').encode('ascii'))
    require(maps,'OPEN_D_RANK_MAPS')
    return dict(pid=int(match[4]),start_ticks=int(fields[19]),maps=maps)


def rank_evidence(plan, review, captures, token, *, node_map_pins=None):
    if node_map_pins is None:
        scope,_,_,libs = node_prerequisites(plan,review,token)
    else:
        scope,_,_,libs = node_prerequisites(plan,review,token,defer_runtime=True)
    require(captures['allocation'] == scope and set(captures['cases']) == {'rank-failure','signal'},
            'OPEN_D_CAPTURE_SCOPE')
    cwd = Path(review['scratch_cwd'])
    binary = cwd/'bin'/'mpi-witness'
    pin = review['witness']
    require(boundary.verify_pin(pin,owners=(0,1078)) == binary,'OPEN_D_WITNESS_PIN')
    scripts = diagnostic_bodies(binary)
    all_maps = {}
    outcomes = {}
    for case,body in scripts.items():
        context = captures['cases'][case]
        raw_script = checked_bytes(cwd/(case+'.bash'),sha256(body.encode()))
        require(raw_script and context['argv'] == ['/bin/bash','./'+case+'.bash'] and
                context['initial_environment'].get('JOB_ID') == scope['job'] and
                context['initial_environment'].get('AI_CHEM_RUN_TOKEN') == token,'OPEN_D_BASH_CONTEXT')
        local_cwd = captures['node_cwd'] if 'cwd_metadata' in review else review['cwd_identity']
        if 'cwd_metadata' in review:
            require(local_cwd['metadata'] == review['cwd_metadata'],'OPEN_D_CWD_CHANGED')
        check_bash_entry(context['initial_environment'],str(cwd),scope['job'],local_cwd)
        rows = {}
        require(set(context['rank_sha256']) == {str(i) for i in range(32)},'OPEN_D_RANK_COUNT')
        for i in range(32):
            path = cwd/'rank-evidence'/('%s-%s-%02d'%(token,case,i))
            raw = checked_bytes(path,context['rank_sha256'][str(i)])
            row = rank_snapshot(raw,case,i,scope)
            mapped = row.pop('maps')
            require(str(binary) in mapped and MPI_LIB+'/libmpi.so.12.0.7' in mapped,
                    'OPEN_D_RANK_EXECUTABLE')
            for name,identity in mapped.items():
                require(all_maps.setdefault(name,identity) == identity,'OPEN_D_RANK_MAP_CHANGED')
            rows[i] = row
        require(len({v['pid'] for v in rows.values()}) == 32,'OPEN_D_RANK_PID')
        outcomes[case] = rows
    if node_map_pins is None:
        node_map_pins = review['rank_map_pins']
    require(str(binary) in all_maps and VASP not in all_maps and set(all_maps)-{str(binary)} <= set(node_map_pins),
            'OPEN_D_RANK_MAP_SET')
    for name,(major,minor,inode) in all_maps.items():
        if name != str(binary):
            target = boundary.verify_pin(dict(path=name,sha256=node_map_pins[name]))
            require(str(target) == name,'OPEN_D_RANK_MAP_CHANGED')
        st = Path(name).stat()
        require((os.major(st.st_dev),os.minor(st.st_dev),st.st_ino) == (major,minor,inode),
                'OPEN_D_RANK_MAP_CHANGED')
    return dict(allocation=scope,cases=outcomes,rank_executable_maps=all_maps,launcher_maps='SEPARATE_EVIDENCE_REQUIRED',
                independent_termination='SEPARATE_WAIT_RECEIPTS_REQUIRED',**STRICT)


def reconcile(profile,root,*,recovery=False,collect=False,cwd_recovery=False,runtime_recovery=False,search_recovery=False,rank_recovery=False,pilot=False,retry=False,after_40058=False):
    """Caller holds the shared lock. A terminal scheduler job retains its acceptance decision."""
    from ai_chem_input.paths import private_dir
    from ai_chem_input.submission import field
    import field_diagnostic as diag
    active_leg = field.MPI_LEG
    prior_mpi_legs = set()
    for enabled,leg in ((recovery,field.MPI_RECOVERY_LEG),(cwd_recovery,field.MPI_CWD_RECOVERY_LEG),
                        (runtime_recovery,field.MPI_RUNTIME_RECOVERY_LEG),(search_recovery,field.MPI_SEARCH_RECOVERY_LEG),
                        (rank_recovery,field.MPI_RANK_RECOVERY_LEG),
                        (pilot,field.PILOT_LEG),(retry,field.PILOT_RETRY_LEG),(after_40058,field.PILOT_RECOVERY_LEG)):
        if enabled:
            prior_mpi_legs.add(active_leg)
            active_leg = leg
    armed = os.path.lexists(field.fence_path(profile,active_leg))
    require(armed if collect else not armed,'FIELD_COLLECTION_FENCE' if collect else 'FIELD_ALREADY_ARMED')
    legs = ('script',field.DIAGNOSTIC_LEG,field.BOOTSTRAP_LEG,field.RECOVERY_LEG,field.PERMISSION_LEG,
            field.WAIT_LEG,field.ENV_LEG,field.WAIT_RECOVERY_LEG)
    for other in field.FIELD_LEGS:
        if other not in legs and other not in prior_mpi_legs and not (collect and other == active_leg):
            field.guard_field_leg(profile,other)
    private_dir(root)
    audit = Path(tempfile.mkdtemp(prefix='plan-review-',dir=root))
    history_dir = private_dir(audit/'historical') if pilot else audit
    diag.check_inventory_defaults(diag.qstat_defaults(profile))
    owner = profile['expected_owner']['name']
    listing = diag.query(profile,history_dir,'qstat',['-xml','-s','a','-u',owner],'active')
    history = {}
    for job,prior_leg in zip(JOBS,legs):
        old_fence = read_small(field.fence_path(profile,prior_leg))
        intent = loads(old_fence)
        previous = Path(intent['root'])
        token = intent['token']
        require(read_small(previous/(prior_leg+'.id')).decode() == job and
                read_small(previous/(prior_leg+'.qsub.stdout')).strip() == job.encode(),'OPEN_D_HISTORICAL_ID')
        diag.verify_listing(listing,job,token,owner)
        detail = diag.query(profile,history_dir,'qstat',['-j',job],'detail-'+job)
        diag.verify_missing_detail(detail,job)
        acct = diag.query(profile,history_dir,'qacct',['-j',job],'qacct-'+job)
        account = diag.accounting(acct,profile,job,token)
        require(re.fullmatch(r'[0-9]{1,3}',account['failed']) and re.fullmatch(r'[0-9]{1,3}',account['exit_status']),
                'FIELD_ACCOUNTING_STATUS')
        history[job] = dict(token=token,fence_sha256=sha256(old_fence),failed=account['failed'],
                            exit_status=account['exit_status'],accounting_sha256=sha256(acct.stdout))
    return history,audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=('plan','node-verify','node-ranks'))
    parser.add_argument('--candidate',required=True)
    for key in ('release','release-sha256','captures','captures-sha256','token'):
        parser.add_argument('--'+key)
    args = parser.parse_args()
    if args.operation == 'plan':
        report = dossier(args.candidate)
    else:
        require(all((args.release,args.release_sha256,args.token)),
                'OPEN_D_NODE_REVIEW_REQUIRED')
        plan = candidate(args.candidate)
        review = loads(checked_bytes(args.release,args.release_sha256))
        prior = prior_runtime(args.candidate,plan)
        require(prior['job_path'] == review['job_path'] and prior['cache']['sha256'] == review['node_cache_sha256'],
                'OPEN_D_HISTORICAL_CACHE')
        require(args.captures and args.captures_sha256,'OPEN_D_CAPTURE_SCOPE')
        verify = rank_evidence if args.operation == 'node-ranks' else node_evidence
        report = verify(plan,review,loads(checked_bytes(args.captures,args.captures_sha256)),args.token)
    print(json.dumps(report,sort_keys=True,indent=2))


if __name__ == '__main__':
    try:
        main()
    except (InputError,OSError,ValueError,KeyError,TypeError,subprocess.TimeoutExpired) as e:
        sys.exit('STOP '+str(e))
