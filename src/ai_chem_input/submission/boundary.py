"""Single-node d-shell boundary. A successful measurement still stops before science."""
import base64
import errno
import json
import os
import pwd
from pathlib import Path
import re
import socket
import stat
import struct
import subprocess
import sys

from ..config import loads
from ..errors import InputError, require
from ..paths import inspect, open_read, read_small, safe_path
from ..provenance import sha256
from .models import checked
from .sge import job_path_value

_SYSTEM_PRELOAD_PATH = '/etc/ld.so.preload'


def trusted_path(path, owners=(0,)):
    """Pinned objects use canonical paths in a site-protected deployment."""
    path = safe_path(path)
    for part in (path, *path.parents):
        st = part.lstat()
        require(st.st_uid in owners and not st.st_mode & 0o022, 'BOUNDARY_WRITABLE_PATH')
    return path


def verify_pin(pin, *, owners=None):
    path = trusted_path(pin['path']) if owners is None else trusted_path(pin['path'], owners)
    require(not path.stat().st_mode & (stat.S_ISUID | stat.S_ISGID), 'BOUNDARY_PRIVILEGED_FILE')
    try:
        os.getxattr(path, 'security.capability')
    except OSError as error:
        if error.errno not in (errno.ENODATA, errno.ENOTSUP):
            raise
    else:
        raise InputError('BOUNDARY_PRIVILEGED_FILE')
    require(inspect(path)['sha256'] == pin['sha256'], 'BOUNDARY_PIN_CHANGED')
    return path


def elf_interpreter(path, *, static=False, needed=None):
    """Support only little-endian Linux x86-64 ELF; never execute the inspected file."""
    with open_read(path) as f:
        header = f.read(64)
        require(len(header) == 64 and header[:7] == b'\x7fELF\x02\x01\x01'
                and struct.unpack_from('<H', header, 18)[0] == 62, 'BOUNDARY_ELF')
        offset, = struct.unpack_from('<Q', header, 32)
        size, count = struct.unpack_from('<HH', header, 54)
        require(size == 56 and 0 < count <= 128, 'BOUNDARY_ELF')
        f.seek(offset)
        headers = [f.read(size) for _ in range(count)]
        require(all(len(h) == size for h in headers), 'BOUNDARY_ELF')
        if static:
            entry, = struct.unpack_from('<Q', header, 24)
            require(struct.unpack_from('<H', header, 16)[0] == 2 and os.access(path, os.X_OK)
                    and any(k == 1 and flags & 1 and addr <= entry < addr + length
                            for k, flags, _, addr, _, length, _, _ in
                            (struct.unpack('<IIQQQQQQ', h) for h in headers)), 'BOUNDARY_ENTRY_NOT_STATIC')
        loads = [(addr, off, length) for k, _, off, addr, _, length, _, _ in
                 (struct.unpack('<IIQQQQQQ', h) for h in headers) if k == 1]
        interpreter = None
        for h in headers:
            kind, = struct.unpack_from('<I', h)
            require(not (static and kind in (2, 3)), 'BOUNDARY_ENTRY_NOT_STATIC')
            if kind == 2 and not static:
                offset = struct.unpack_from('<Q', h, 8)[0]
                length = struct.unpack_from('<Q', h, 32)[0]
                require(0 < length <= 65536 and length % 16 == 0, 'BOUNDARY_ELF')
                f.seek(offset)
                table = f.read(length)
                require(len(table) == length, 'BOUNDARY_ELF')
                # No embedded search/audit/filter directives in objects measured
                # by this restricted loader probe. Never execute an ELF as ldd.
                names, address, strings_size = [], None, None
                for tag, value in struct.iter_unpack('<QQ', table):
                    if tag == 0:
                        break
                    if tag == 1:
                        names.append(value)
                    elif tag == 5:
                        address = value
                    elif tag == 10:
                        strings_size = value
                    require(tag not in (15, 29, 0x6ffffefa, 0x6ffffefb, 0x6ffffefc,
                                        0x7ffffffd, 0x7fffffff), 'BOUNDARY_ELF_SEARCH_POLICY')
                else:
                    raise InputError('BOUNDARY_ELF')
                if names:
                    require(address is not None and strings_size and strings_size <= 16*1024*1024,
                            'BOUNDARY_ELF')
                    segments = [off + address - addr for addr, off, length in loads
                                if addr <= address and address + strings_size <= addr + length]
                    require(len(segments) == 1, 'BOUNDARY_ELF')
                    f.seek(segments[0])
                    strings = f.read(strings_size)
                    for index in names:
                        end = strings.find(b'\0', index)
                        require(end >= 0 and re.fullmatch(rb'[A-Za-z0-9_+.-]+', strings[index:end])
                                and strings[index:end] not in (b'.', b'..'), 'BOUNDARY_ELF_NEEDED')
                        if needed is not None:
                            needed.add(strings[index:end].decode('ascii'))
            if kind == 3:
                length, = struct.unpack_from('<Q', h, 32)
                require(interpreter is None and 2 <= length <= 4096, 'BOUNDARY_ELF')
                f.seek(struct.unpack_from('<Q', h, 8)[0])
                raw = f.read(length)
                require(len(raw) == length and raw[-1:] == b'\0' and b'\0' not in raw[:-1], 'BOUNDARY_ELF')
                interpreter = raw[:-1].decode('ascii')
        return interpreter


def read_policy(path, expected, contract='boundary_policy'):
    raw = read_small(path)
    require(sha256(raw) == expected, 'BOUNDARY_POLICY_CHANGED')
    return checked(loads(raw), contract)


def check_plan(bundle, profile):
    spec = profile['controlled_boundary']
    single_user = spec.get('mode') == 'single_user_handoff_v1'
    policy = read_policy(spec['policy']['path'], spec['policy']['sha256'],
                         'handoff_policy' if single_user else 'boundary_policy')
    if single_user and policy['preload'] is not None:
        from .handoff import check_capture
        check_capture(policy)
    entry = verify_pin(spec['entry'], owners=(0, policy['uid'])) if single_user else verify_pin(spec['entry'])
    elf_interpreter(entry, static=True)
    check_scope(loads(bundle.resolved_json), policy)
    require(bundle.path == policy['cwd'] and bundle.manifest_sha256 == policy['manifest_sha256']
            and loads(bundle.manifest_json)['generated_files']['run.sh']['sha256'] == policy['script_sha256']
            and profile.get('job_path') == policy['job_path']
            and profile['expected_owner']['uid'] == policy['uid']
            and profile['sge_client_env']['SGE_ROOT'] == policy['cluster_root']
            and profile['sge_client_env']['SGE_CELL'] == policy['cell'], 'BOUNDARY_SCOPE')


def check_scope(resolved, policy):
    require(resolved['protocol']['shell_class'] == resolved['template']['shell_class'] == 'd'
            and resolved['profile']['run_script_mode'] == 'preserve_source'
            and resolved['profile']['vasp']['version'] == '5.4.4'
            and os.path.realpath(resolved['profile']['vasp']['path']) == policy['executables']['vasp_ncl']['path'], 'BOUNDARY_SCOPE')


def environment_difference(expected, observed):
    """Diff exact strings first. Disclosure rules only affect serialization."""
    def display(key, value):
        # Only these site fields have reviewed public semantics. Do not emit
        # hashes of passwords, bearer tokens or other unreviewed values.
        if key in ('SGE_O_WORKDIR', 'SGE_CWD_PATH', 'SGE_O_SHELL', 'SHELL') and re.fullmatch(
                r'/(?:[A-Za-z0-9_+.-]+/)*[A-Za-z0-9_+.-]*', value):
            return value
        if key in ('ENVIRONMENT', 'SGE_TASK_FIRST', 'SGE_TASK_LAST', 'SGE_TASK_STEPSIZE') and (
                value in ('BATCH', 'INTERACTIVE', 'undefined') or re.fullmatch('[0-9]{1,10}', value)):
            return value
        return None

    return dict(missing={k:display(k,expected[k]) for k in sorted(expected.keys()-observed.keys())},
                unexpected={k:display(k,observed[k]) for k in sorted(observed.keys()-expected.keys())},
                changed={k:dict(expected=display(k,expected[k]),observed=display(k,observed[k]))
                         for k in sorted(expected.keys() & observed.keys()) if expected[k] != observed[k]},
                expected_count=len(expected), observed_count=len(observed))


def allocation(env, policy, argv, *, field=False, report=None):
    entry, entry_sha, policy_path, policy_sha, token, manifest = argv
    job = env.get('JOB_ID', '')
    host = socket.gethostname()
    require(re.fullmatch(r'[1-9][0-9]*', job) and re.fullmatch(r'[0-9a-f]{32}', token)
            and host == policy['host'] and os.getuid() == os.geteuid() == policy['uid']
            and os.getcwd() == policy['cwd'] and manifest == policy['manifest_sha256'], 'BOUNDARY_IDENTITY')
    tmp = '/tmp/' + job + '.1.all.q'
    expected = dict(AI_CHEM_RUN_TOKEN=token, AI_CHEM_MANIFEST_SHA256=manifest, JOB_NAME='ac_'+token,
                    QUEUE='all.q', PE='mpi_32', NSLOTS='32', NHOSTS='1', NQUEUES='1',
                    SGE_TASK_ID='undefined', TMPDIR=tmp, SGE_ROOT=policy['cluster_root'],
                    SGE_CELL=policy['cell'], ARC=policy['arch'])
    require(all(env.get(k) == v for k, v in expected.items()), 'BOUNDARY_JOB_ENV')
    directory = safe_path(tmp)
    st = directory.stat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid == policy['uid'] and not st.st_mode & 0o022,
            'BOUNDARY_TMPDIR')
    require(policy['uid'] != policy['spool_uid'], 'BOUNDARY_SPOOL_OWNER')
    spool = Path(policy['active_jobs'])/(job+'.1')
    owners = (0, policy['spool_uid'])
    pe = trusted_path(spool/'pe_hostfile', owners)
    require(str(pe) == env['PE_HOSTFILE'], 'BOUNDARY_PE_HOSTFILE')
    required = dict(job_id=job, ja_task_id='0', job_name=expected['JOB_NAME'],
                    job_owner=pwd.getpwuid(policy['uid']).pw_name, cwd=policy['cwd'],
                    host=host, queue='all.q', pe='mpi_32', pe_slots='32', host_slots='32',
                    pe_hostfile=str(pe), script_file=entry, njob_args='5',
                    job_arg1=entry_sha, job_arg2=policy_path, job_arg3=policy_sha,
                    job_arg4=token, job_arg5=manifest)
    observed = {}
    config_bytes = read_small(trusted_path(spool/'config', owners))
    for line in config_bytes.decode('ascii').splitlines():
        key, sep, value = line.partition('=')
        if field and key.startswith('job_arg'):
            require(key in required, 'BOUNDARY_SPOOL_IDENTITY')
        if key in required:
            require(sep and key not in observed, 'BOUNDARY_SPOOL_IDENTITY')
            observed[key] = value
    require(observed == required, 'BOUNDARY_SPOOL_IDENTITY')
    pe_bytes = read_small(pe, 65536)
    rows = pe_bytes.decode('ascii').splitlines()
    require(len(rows) == 1 and len(rows[0].split()) == 4
            and rows[0].split()[:3] == [host, '32', 'all.q@'+host], 'BOUNDARY_ALLOCATION')
    machine_bytes = read_small(directory/'machines', 65536)
    require(machine_bytes.decode('ascii').splitlines() == [host]*32,
            'BOUNDARY_MACHINEFILE')
    dynamic = set(expected) | {'JOB_ID','PE_HOSTFILE','PATH','LD_LIBRARY_PATH'}
    for key, value in dict(TMP=tmp, REQUEST=expected['JOB_NAME'], REQNAME=expected['JOB_NAME'],
                           SGE_JOB_SPOOL_DIR=str(spool), HOSTNAME=host, PWD=policy['cwd']).items():
        if key in env:
            require(env[key] == value, 'BOUNDARY_JOB_ENV')
            dynamic.add(key)
    if field:
        from .field import field_environment
        dynamic.update(field_environment(env, policy, entry, token))
    fixed = {k:v for k,v in env.items() if k not in dynamic}
    allocation_pins = [sha256(data) for data in (config_bytes, pe_bytes, machine_bytes)]
    if report is not None:
        report.update(fixed_environment_diff=environment_difference(policy['fixed_environment'], fixed),
                      job_id=job, host=host, token=token, manifest_sha256=manifest,
                      policy_sha256=policy_sha, entry_sha256=entry_sha, allocation_sha256=allocation_pins)
    require(fixed == policy['fixed_environment'], 'BOUNDARY_ENV_CHANGED')
    require(not any(k.startswith(('LD_', 'BASH_FUNC_', 'OMPI_MCA_', 'OPAL_', 'ORTE_', 'PMIX_'))
                    or k in ('BASH_ENV','ENV','SHELLOPTS','BASHOPTS','GLIBC_TUNABLES')
                    for k in fixed), 'BOUNDARY_ENV_OVERRIDE')
    if field:
        from .field import verify_payload
        verify_payload(policy)
    else:
        verify_scientific_payload(policy, manifest)
    return allocation_pins


def verify_scientific_payload(policy, manifest):
    from ..prepare import verify_bundle
    verified = verify_bundle(Path.cwd())
    require(verified['manifest_sha256'] == manifest
            and verified['manifest']['generated_files']['run.sh']['sha256'] == policy['script_sha256'],
            'BOUNDARY_BUNDLE')
    resolved = read_small(Path.cwd()/'provenance/resolved_config.json')
    require(sha256(resolved) == verified['manifest']['payload_files']['provenance/resolved_config.json']['sha256'],
            'BOUNDARY_BUNDLE')
    check_scope(loads(resolved), policy)


def lookup(name, directories):
    # Keep the actual order and the selected spelling (a symlinked wrapper may
    # inspect argv[0]). A same-content alias is not automatically equivalent.
    for directory in directories:
        candidate = Path(directory)/name
        try:
            mode = candidate.stat().st_mode
        except FileNotFoundError:
            require(not candidate.is_symlink(), 'BOUNDARY_DANGLING_NAME', name)
            continue
        require(stat.S_ISREG(mode), 'BOUNDARY_LOOKUP_AMBIGUOUS', name)
        runnable = os.access(candidate, os.X_OK)
        require(runnable == bool(mode & stat.S_IXUSR), 'BOUNDARY_LOOKUP_AMBIGUOUS', name)
        if runnable:
            return candidate
    return None


def compare_search(env, policy, searches, *, preserve_pe_wrapper=False):
    restored = job_path_value(policy)
    require(env['PATH'] == env['TMPDIR'] + ':' + restored, 'BOUNDARY_PATH_ORDER')
    require(env.get('LD_LIBRARY_PATH') == job_path_value({'job_path':policy['library_path']}),
            'BOUNDARY_LIBRARY_PATH')
    for directory in policy['job_path'] + policy['library_path']:
        require(trusted_path(directory).is_dir(), 'BOUNDARY_PATH_DIRECTORY')
    for name, pin in policy['executables'].items():
        if name in ('vasp_ncl', 'shell', 'wrapper_shell'):  # reviewed absolute operand in the original script
            require(os.access(verify_pin(pin), os.X_OK), 'BOUNDARY_EXECUTABLE')
            continue
        extra = []
        if name == 'qrsh':
            extra = [str(Path(policy['cluster_root'])/'bin'/policy['arch'])]
        elif name in ('ssh','rsh'):
            extra = [policy['cwd']]  # Open MPI 1.10.7 appends its working directory
        before = lookup(name, env['PATH'].split(':') + extra)
        after = lookup(name, policy['job_path'] + extra)
        searches[name] = dict(observed=None if before is None else str(before),
                              proposed=None if after is None else str(after))
        if preserve_pe_wrapper and name == 'rsh':
            wrapper = safe_path(env['TMPDIR'])/'rsh'
            require(pin and before == wrapper and wrapper.is_symlink()
                    and os.readlink(wrapper) == pin['path'] and os.access(verify_pin(pin), os.X_OK),
                    'HANDOFF_PE_WRAPPER')
            searches[name]['proposed'] = str(before)
            continue
        require(before == after, 'BOUNDARY_LOOKUP_CHANGED', name)
        if pin is None:
            require(after is None, 'BOUNDARY_UNEXPECTED_EXECUTABLE', name)
        else:
            require(after is not None and protected_target(after) == verify_pin(pin),
                    'BOUNDARY_EXECUTABLE', name)
        # This is a point-in-time observation, not a lifetime immutability proof.
    return env['PATH'] if preserve_pe_wrapper else restored


def loader_listing(raw, *, preload=None):
    """Decode glibc records without consulting the machine replaying a capture."""
    paths = {}
    interpreter = None
    preload_seen = False
    vdso_seen = False
    for line in raw.decode('ascii').splitlines():
        # The x86-64 kernel vDSO has no filesystem target. glibc 2.12
        # can print an arrow and an empty target; modern glibc omits both.
        if re.fullmatch(r'[ \t]*linux-vdso\.so\.1(?: => )? \(0x[0-9a-fA-F]+\)[ \t]*', line):
            require(not vdso_seen, 'BOUNDARY_LOADER_OUTPUT')
            vdso_seen = True
            continue
        entry = re.fullmatch(r'\s*(?:(\S+) => )?(\S+) \(0x[0-9a-fA-F]+\)\s*', line)
        require(entry, 'BOUNDARY_LOADER_OUTPUT')
        name, path = entry.groups()
        if preload is not None and path == str(preload) and name in (None, str(preload), preload.name):
            require(not preload_seen, 'HANDOFF_PRELOAD_RESOLUTION')
            preload_seen = True
            continue
        require(name != 'linux-vdso.so.1', 'BOUNDARY_LOADER_OUTPUT')
        # glibc may print PT_INTERP by itself or as an absolute name => loader.
        if name is None or name == '/lib64/ld-linux-x86-64.so.2':
            require(interpreter is None and path.startswith('/'), 'BOUNDARY_LOADER_OUTPUT')
            interpreter = path
            continue
        require(re.fullmatch(r'[A-Za-z0-9_+.-]+', name) and path.startswith('/')
                and name not in paths, 'BOUNDARY_LOADER_OUTPUT')
        paths[name] = path
    require(preload is None or preload_seen, 'HANDOFF_PRELOAD_RESOLUTION')
    return paths, interpreter


def parse_loader_list(raw, loader, *, preload=None):
    paths, interpreter = loader_listing(raw, preload=preload)
    if interpreter is not None:
        require(protected_target(interpreter) == loader, 'BOUNDARY_LOADER_OUTPUT')
    return {name:str(Path(path).resolve(strict=True)) for name,path in paths.items()}


def protected_target(path):
    """Check every alias hop as well as the canonical target of a lookup."""
    path = Path(path)
    require(path.is_absolute(), 'BOUNDARY_PATH_DIRECTORY')
    current = Path('/')
    remaining = list(path.parts[1:])
    links = 0
    while remaining:
        name = remaining.pop(0)
        if name == '..':
            current = current.parent
            continue
        current /= name
        st = current.lstat()
        require(st.st_uid == 0, 'BOUNDARY_WRITABLE_PATH')
        if stat.S_ISLNK(st.st_mode):
            links += 1
            require(links <= 40, 'BOUNDARY_SYMLINK')
            target = Path(os.readlink(current))
            current = Path('/') if target.is_absolute() else current.parent
            remaining = list(target.parts[1:] if target.is_absolute() else target.parts) + remaining
        else:
            require(not st.st_mode & 0o022, 'BOUNDARY_WRITABLE_PATH')
    return current


def closed_search(directories, pins):
    """Prove all names resolve in explicit paths before using glibc --list.

    Unknown cache/default fallback and unreviewed hwcap variants stay pending.
    Inspect descendants conservatively, independent of the host glibc hwcap list.
    """
    remaining = set(pins)
    visited = set()
    for root in directories:
        if not remaining:
            break
        todo = [Path(root)]
        while todo:
            directory = protected_target(todo.pop())
            if directory in visited:
                continue
            visited.add(directory)
            require(len(visited) <= 1024, 'BOUNDARY_LIBRARY_LAYOUT')
            for entry in directory.iterdir():
                if entry.name in remaining:
                    require(str(protected_target(entry)) == pins[entry.name], 'BOUNDARY_LIBRARY_SHADOW')
                if entry.is_dir():
                    require(not entry.is_symlink(), 'BOUNDARY_LIBRARY_LAYOUT')
                    todo.append(entry)
        remaining = {name for name in remaining if not (Path(root)/name).is_file()}
    require(not remaining, 'BOUNDARY_LIBRARY_FALLBACK')


def check_libraries(policy, restored):
    loader = verify_pin(policy['loader'])
    require(not os.path.lexists(_SYSTEM_PRELOAD_PATH) or
            not read_small(trusted_path(_SYSTEM_PRELOAD_PATH)).strip(), 'BOUNDARY_SYSTEM_PRELOAD')
    return _measure_libraries(policy, restored, loader)


def _measure_libraries(policy, probe_path, loader, *, preload=None):
    measured = {}
    for role, closure in policy['dependencies'].items():
        if role == 'ssh' and policy['executables'][role] is None:
            require(closure is None, 'BOUNDARY_LIBRARY_RESOLUTION', role)
            continue
        require(closure, 'BOUNDARY_EMPTY_CLOSURE')
        target = verify_pin(policy['executables'][role])
        needed = set()
        if preload is not None:
            elf_interpreter(preload, needed=needed)
        interp = elf_interpreter(target, needed=needed)
        require(interp == '/lib64/ld-linux-x86-64.so.2' and protected_target(interp) == loader,
                'BOUNDARY_ELF_INTERPRETER')
        pins = {name:str(verify_pin(pin)) for name,pin in closure.items()}
        for dependency in set(pins.values()):
            elf_interpreter(dependency, needed=needed)
        # glibc itself may name its already-loaded interpreter as DT_NEEDED.
        require(needed - {Path(interp).name} <= pins.keys(), 'BOUNDARY_LIBRARY_MISSING')
        closed_search(policy['library_path'], pins)
        # Inspect trusted, reviewed site ELF files only; no ldd shell script.
        # Fresh environment; restored PATH is limited to this loader measurement.
        probe = subprocess.run([str(loader), '--list', str(target)], cwd='/', stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=10, check=False,
                               env=dict(LC_ALL='C', PATH=probe_path, LD_LIBRARY_PATH=':'.join(policy['library_path'])))
        require(probe.returncode == 0 and not probe.stderr, 'BOUNDARY_LIBRARY_RESOLUTION', role)
        observed = parse_loader_list(probe.stdout, loader, preload=preload)
        require(observed == pins, 'BOUNDARY_LIBRARY_RESOLUTION', role)
        measured[role] = observed
    return measured


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    env = {k[4:]:v for k,v in os.environ.items() if k.startswith('OBS_')}
    raw = os.fsencode(env['PATH']) if 'PATH' in env else None
    report = dict(mode='single_node_d_hold_v1', scientific_gate='PENDING', dispatch_allowed=False,
                  observed_PATH_b64=None if raw is None else base64.b64encode(raw).decode('ascii'),
                  observed_PATH_sha256=None if raw is None else sha256(raw), job_id=env.get('JOB_ID'),
                  host=socket.gethostname(), searches={}, agent_invocation='NOT_OBSERVED')
    try:
        require(len(args) == 6, 'BOUNDARY_ARGUMENTS')
        entry, entry_sha, path, policy_sha, token, manifest = args
        elf_interpreter(verify_pin(dict(path=entry,sha256=entry_sha)), static=True)
        policy = read_policy(path, policy_sha)
        report.update(policy_sha256=policy_sha, manifest_sha256=manifest, token=token)
        allocation(env, policy, args, report=report)
        restored = compare_search(env, policy, report['searches'])
        report['loader_probe_PATH_sha256'] = sha256(os.fsencode(restored))
        report['loader_dependencies'] = check_libraries(policy, restored)
        report.update(check='MEASURED', issue='BOUNDARY_HANDOFF_UNVERIFIED')
    except (InputError, OSError, ValueError, KeyError, OverflowError, RuntimeError, subprocess.TimeoutExpired) as error:
        report.update(check='REJECTED', issue=getattr(error, 'code', 'BOUNDARY_UNVERIFIED'))
        if isinstance(error, InputError) and error.field in ('mpirun', 'qrsh', 'rsh', 'ssh', 'orted', 'vasp_ncl'):
            report['failed_role'] = error.field
    print(json.dumps(report, sort_keys=True))
    return 4


if __name__ == '__main__':
    raise SystemExit(main())
