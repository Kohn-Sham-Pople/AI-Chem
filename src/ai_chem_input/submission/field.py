"""Closed payload and node checks for the two instrumented, non-scientific field legs."""
import base64
import os
from pathlib import Path
import subprocess

from . import boundary as b
from .sge import job_path_value
from ..config import loads
from ..errors import require
from ..paths import read_small
from ..provenance import sha256

MODE = 'node134_rehearsal_v1'
FILES = {
    'run.sh': 'e9c275951b7db44c6050ed4a1d0ddb49235ea1cb8af1a37211901f3f2d23cae5',
    'provenance/observe_field.sh': 'a0bb255f0cac13c4f915f185f09b941ce55179d27f9ff6811443aaf0169676d3',
    'provenance/observe_field.py': '980541b8ab5fbc07faaefde955cecb1d0a132598b2e38c933d78d6b93fdb2ecd',
}
MANIFEST = dict(mode=MODE, payload_files={k: dict(sha256=v) for k, v in FILES.items()})


def fence_path(profile, leg):
    return Path(profile['roots']['lock']) / ('node134-field-v1-' + leg + '.fence')


DIAGNOSTIC_LEG = 'script-diagnostic-v2'
WAIT_LEG = 'direct-wait-v3'
WAIT_MODE = 'node134_direct_wait_v3'
WAIT_FILES = {
    'run.sh': '28a0da2463b6da0a4861411f4e94e7b36903cbce7b481d7f22a70db6ce264a23',
    'provenance/observe_field.sh': '3c4a5c687f5996c2f7ef47919ceedad826a18d64cfc92704b80eee2823058cf9',
    'provenance/observe_wait.py': '08b0db4819043f658e138784a7168dcfb61042124a1fc888667546214f0d2ba8',
    'provenance/observe_field.py': FILES['provenance/observe_field.py'],
}
WAIT_MANIFEST = dict(mode=WAIT_MODE, schema_version=3, payload_files={k:dict(sha256=v) for k,v in WAIT_FILES.items()})
BOOTSTRAP_LEG = 'bootstrap-node134-v1'
RECOVERY_LEG = 'bootstrap-node134-v2'
PERMISSION_LEG = 'bootstrap-node134-v3'
BOOTSTRAP_LEGS = (BOOTSTRAP_LEG, RECOVERY_LEG, PERMISSION_LEG)
ENV_LEG = 'direct-env-v1'
WAIT_RECOVERY_LEG = 'direct-wait-after-39677'
MPI_LEG = 'open-d-mpi-v1'
MPI_RECOVERY_LEG = 'open-d-mpi-after-39913'
MPI_CWD_RECOVERY_LEG = 'open-d-mpi-after-39918'
MPI_RUNTIME_RECOVERY_LEG = 'open-d-mpi-after-40016'
MPI_SEARCH_RECOVERY_LEG = 'open-d-mpi-after-40017'
MPI_RANK_RECOVERY_LEG = 'open-d-mpi-after-40050'
PILOT_LEG = 'open-d-pilot-v1'
PILOT_RETRY_LEG = 'open-d-pilot-after-40052'
PILOT_RECOVERY_LEG = 'open-d-pilot-after-40058'
FIELD_LEGS = (PILOT_RECOVERY_LEG, PILOT_RETRY_LEG, PILOT_LEG, MPI_LEG, MPI_RECOVERY_LEG, MPI_CWD_RECOVERY_LEG, MPI_RUNTIME_RECOVERY_LEG, MPI_SEARCH_RECOVERY_LEG, MPI_RANK_RECOVERY_LEG, WAIT_RECOVERY_LEG, ENV_LEG, 'script', 'direct', 'held-range', DIAGNOSTIC_LEG, WAIT_LEG, *BOOTSTRAP_LEGS)


def guard_live_admission(profile):
    """Also cover a manual field submission still invisible to qstat."""
    for leg in FIELD_LEGS:
        guard_field_leg(profile, leg)


def guard_field_leg(profile, leg):
    fence = fence_path(profile, leg)
    if os.path.lexists(fence):
        terminal = fence.with_suffix('.terminal')
        require(terminal.is_file() and read_small(terminal) == sha256(read_small(fence)).encode('ascii'),
                'FIELD_REHEARSAL_IN_PROGRESS', exit_code=4)


def verify_payload(policy):
    cwd = b.trusted_path(policy['cwd'], (0, os.getuid()))
    raw = read_small(cwd/'provenance/manifest.json')
    files, manifest = (WAIT_FILES, WAIT_MANIFEST) if policy['mode'] == WAIT_MODE else (FILES, MANIFEST)
    require(policy['mode'] == manifest['mode'] and policy['script_sha256'] == files['run.sh']
            and sha256(raw) == policy['manifest_sha256'] and loads(raw) == manifest
            and {str(p.relative_to(cwd)) for p in cwd.rglob('*')}
            == set(files) | {'provenance', 'provenance/manifest.json'}, 'FIELD_PAYLOAD')
    for name, digest in files.items():
        b.verify_pin(dict(path=str(cwd/name), sha256=digest), owners=(0, os.getuid()))


def field_environment(env, policy, entry, token):
    output = str(Path(policy['log_dir'])/(token + '.out'))
    expected = dict(BASH_ENV=str(Path(policy['cwd'])/'provenance/observe_field.sh'),
                    AI_CHEM_FIELD_PY=policy['python']['path'])
    require(all(env.get(k) == v for k, v in expected.items()), 'FIELD_OBSERVER')
    for key, allowed in dict(JOB_SCRIPT=[entry], SGE_STDOUT_PATH=[output],
                             SGE_STDERR_PATH=[output, str(Path(policy['cwd']) /
                             ('ac_' + token + '.e' + env['JOB_ID']))]).items():
        if key in env:
            require(env[key] in allowed, 'FIELD_SGE_ENV', key)
            expected[key] = env[key]
    return expected


def validate_node(env, policy, report, *, record_loader=None):
    require(not os.path.lexists('/etc/ld.so.preload'), 'BOUNDARY_SYSTEM_PRELOAD')
    cache = dict(path='/etc/ld.so.cache', sha256=policy['cache_sha256'])
    require(cache in policy['bootstrap_files'], 'FIELD_CACHE')
    b.verify_pin(cache)
    require(env['PATH'] == env['TMPDIR'] + ':' + job_path_value(policy)
            and env.get('LD_LIBRARY_PATH') == (':'.join(policy['library_path']) or None),
            'BOUNDARY_PATH_ORDER')
    rsh = Path(env['TMPDIR'])/'rsh'
    pin = policy['executables']['rsh']
    require(pin['path'] == '/opt/sge/mpi/rsh' and os.readlink(rsh) == pin['path']
            and os.access(b.verify_pin(pin), os.X_OK), 'HANDOFF_PE_WRAPPER')
    # This payload uses Bash builtins and one absolute observer interpreter.
    # Measure the actual Bash closure with the node cache and ordered library path.
    loader = b.verify_pin(policy['loader'])
    shell = b.verify_pin(policy['shell'])
    require(b.protected_target(b.elf_interpreter(shell)) == loader, 'BOUNDARY_ELF_INTERPRETER')
    for directory in policy['library_path']:
        require(b.protected_target(directory).is_dir(), 'BOUNDARY_PATH_DIRECTORY')
    loader_env = dict(LC_ALL='C', PATH=env['PATH'])
    if policy['library_path']:
        loader_env['LD_LIBRARY_PATH'] = env['LD_LIBRARY_PATH']
    closure = shell_closure(loader, shell, loader_env, policy['dependencies']['shell'], report, record_loader=record_loader)
    report.update(mode=policy.get('mode', MODE), searches={'rsh':str(rsh)}, loader_dependencies={'shell':closure})


def shell_closure(loader, shell, loader_env, pins, report, *, record_loader=None):
    argv = [str(loader), '--list', str(shell)]
    evidence = report['loader_probe'] = dict(argv=argv, returncode=None, stdout_b64=None, stderr_b64=None)
    try:
        probe = subprocess.run(argv, env=loader_env, cwd='/', stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=10)
    except subprocess.TimeoutExpired as exc:
        evidence.update(timed_out=True, stdout_b64=_encoded(exc.stdout), stderr_b64=_encoded(exc.stderr))
        raise
    else:
        evidence.update(returncode=probe.returncode, stdout_b64=_encoded(probe.stdout), stderr_b64=_encoded(probe.stderr))
    finally:
        if record_loader is not None:
            record_loader(evidence)
    closure = {k:str(b.verify_pin(p)) for k,p in pins.items()}
    require(probe.returncode == 0 and not probe.stderr and closure
            and b.parse_loader_list(probe.stdout, loader) == closure, 'BOUNDARY_LIBRARY_RESOLUTION')
    return closure


def _encoded(raw):
    return base64.b64encode(raw).decode('ascii') if raw is not None else None


def spool_fields(raw):
    result = {}
    relevant = {'job_id','ja_task_id','job_name','job_owner','cwd','host','queue','pe',
                'host_slots','pe_slots','pe_hostfile','njob_args','script_file'}
    for line in raw.decode('ascii').splitlines():
        key, sep, value = line.partition('=')
        if key in relevant or key.startswith('job_arg'):
            require(sep and key not in result, 'FIELD_SPOOL')
            result[key] = value
    return result
