"""Isolated child of the single-user native entry. No dispatch or scientific exec."""
import base64
import json
import os
from pathlib import Path
import pwd
import re
import socket
import subprocess
import sys

from . import boundary as b
from .sge import fields
from ..config import loads
from ..errors import InputError, require
from ..paths import read_small
from ..provenance import sha256

# Private waitpid protocol. Only this exact exit status means validation completed.
MEASURED = 42
_LOADER_CACHE = '/etc/ld.so.cache'


def record(pin):
    data = read_small(pin['path'])
    require(sha256(data) == pin['sha256'], 'HANDOFF_RECORD_CHANGED')
    return data


def mapped_files(raw):
    files = {}
    for line in raw.decode('ascii').splitlines():
        row = line.split(None, 5)
        require(len(row) >= 5 and re.fullmatch(r'[0-9a-f]+-[0-9a-f]+', row[0])
                and re.fullmatch(r'[r-][w-][x-][ps]', row[1]), 'HANDOFF_MAP_FORMAT')
        if 'x' not in row[1]:
            continue
        if len(row) == 6 and row[5] in ('[vdso]', '[vsyscall]'):
            continue
        require(len(row) == 6 and row[1][1] == '-' and row[5].startswith('/') and ' ' not in row[5],
                'HANDOFF_UNKNOWN_MAPPING')
        major, minor = row[3].split(':')
        identity = (int(major, 16), int(minor, 16), int(row[4]))
        require(identity[2] > 0 and files.setdefault(row[5], identity) == identity, 'HANDOFF_MAPPING_CHANGED')
    return files


def check_capture(policy):
    """Bind retained node measurements to independent scheduler accounting."""
    preload = policy['preload']
    capture = loads(record(preload['capture']))
    job = capture.get('job_id') if isinstance(capture, dict) else None
    require(isinstance(job, str) and re.fullmatch('[1-9][0-9]*', job), 'HANDOFF_CAPTURE')
    record(preload['cache'])
    expected = dict(cache_sha256=preload['cache']['sha256'], job_id=job, host=policy['host'], python_sha256=policy['python']['sha256'],
                    config_sha256=preload['config']['sha256'], maps_sha256=preload['maps']['sha256'],
                    library_sha256=preload['library']['sha256'], accounting_sha256=preload['accounting']['sha256'])
    require(capture == expected, 'HANDOFF_CAPTURE')
    chunks = [part for part in re.split(rb'(?m)^=+\s*$', record(preload['accounting'])) if part.strip()]
    require(len(chunks) == 1, 'HANDOFF_ACCOUNTING')
    info = fields(chunks[0])
    scope = dict(jobnumber=job, hostname=policy['host'], owner=pwd.getpwuid(policy['uid']).pw_name,
                 qname='all.q', granted_pe='mpi_32', slots='32', failed='0', exit_status='0')
    require(all(info.get(k) == v for k, v in scope.items())
            and info.get('taskid','undefined') == 'undefined'
            and info.get('pe_taskid','NONE') in ('NONE', 'undefined'), 'HANDOFF_ACCOUNTING')
    library = preload['library']['path']
    require(record(preload['config']) == os.fsencode(library) + b'\n', 'HANDOFF_PRELOAD_CONFIG')
    maps = mapped_files(record(preload['maps']))
    pins = {p['path'] for p in policy['bootstrap_files']} | {policy['python']['path'], library}
    require({library, policy['python']['path'], policy['loader']['path']} <= maps.keys() <= pins, 'HANDOFF_CAPTURE_MAPS')
    return maps


def live_mappings():
    # procfs reports zero stat size. Read the kernel's live mappings directly.
    return mapped_files(Path('/proc/self/maps').read_bytes())


def node_preload(policy):
    require(socket.gethostname() == policy['host'], 'HANDOFF_HOST')
    preload = policy['preload']
    config = b._SYSTEM_PRELOAD_PATH
    if preload is None:
        require(not os.path.lexists(config) or not read_small(b.trusted_path(config)),
                'BOUNDARY_SYSTEM_PRELOAD')
        return None
    expected = check_capture(policy)
    require(read_small(b.trusted_path(config)) == record(preload['config']), 'HANDOFF_PRELOAD_CONFIG')
    require(read_small(b.trusted_path(_LOADER_CACHE)) == record(preload['cache']), 'HANDOFF_LOADER_CACHE')
    library = b.verify_pin(preload['library'])
    current = live_mappings()
    require(current.keys() == expected.keys(), 'HANDOFF_LIVE_MAPS')
    for name, ident in current.items():
        st = Path(name).stat()
        require(ident == expected[name] == (os.major(st.st_dev), os.minor(st.st_dev), st.st_ino),
                'HANDOFF_MAPPING_CHANGED')
    return library


def read_handoff_policy(path, digest):
    from .field import MODE, WAIT_MODE
    from .models import checked
    data = read_small(path)
    require(sha256(data) == digest, 'BOUNDARY_POLICY_CHANGED')
    policy = loads(data)
    if isinstance(policy, dict) and policy.get('mode') == WAIT_MODE:
        return checked(policy, 'field_wait_policy')
    return checked(policy, 'field_policy' if isinstance(policy, dict) and policy.get('mode') == MODE
                   else 'handoff_policy')


def validate(args, env, report):
    require(len(args) == 6, 'BOUNDARY_ARGUMENTS')
    entry, entry_sha, path, policy_sha, token, manifest = args
    from . import field
    policy = read_handoff_policy(path, policy_sha)
    rehearsal = policy['mode'] in (field.MODE, field.WAIT_MODE)
    owners = (0, os.getuid())
    b.elf_interpreter(b.verify_pin(dict(path=entry, sha256=entry_sha), owners=owners), static=True)
    require(Path(sys.executable).resolve(strict=True) == b.verify_pin(policy['python'], owners=owners)
            and policy['executables']['shell'] == policy['shell']
            and b.protected_target('/bin/bash') == b.verify_pin(policy['shell']), 'HANDOFF_RELEASE')
    for pin in policy['bootstrap_files']:
        b.verify_pin(pin, owners=owners)
    allocation_pins = b.allocation(env, policy, args, field=rehearsal, report=report)
    require(not any(v.startswith('() {') for v in env.values()), 'BOUNDARY_ENV_OVERRIDE')
    scratch = b.safe_path(env['TMPDIR'])
    require({p.name for p in scratch.iterdir()} == {'rsh','machines'}, 'HANDOFF_SCRATCH')
    wrapper = b.verify_pin(policy['executables']['rsh'])
    first_line = read_small(wrapper).split(b'\n', 1)[0]
    require(first_line in (b'#!/bin/sh', b'#!/bin/bash')
            and b.protected_target(first_line[2:].decode('ascii')) == b.verify_pin(policy['executables']['wrapper_shell']),
            'HANDOFF_WRAPPER_SHELL')
    preload = node_preload(policy)
    if rehearsal:
        field.validate_node(env, policy, report)
    else:
        observed = b.compare_search(env, policy, report['searches'], preserve_pe_wrapper=True)
        report['loader_dependencies'] = b._measure_libraries(policy, observed, b.verify_pin(policy['loader']),
                                                            preload=preload)
    report.update(allocation_sha256=allocation_pins, job_id=env['JOB_ID'], host=policy['host'], token=token, manifest_sha256=manifest,
                  policy_sha256=policy_sha, preload_sha256=policy['preload']['library']['sha256'] if preload else None)


def main():
    env = {k[4:]: v for k, v in os.environ.items() if k.startswith('OBS_')}
    raw = os.fsencode(env['PATH']) if 'PATH' in env else None
    report = dict(mode='single_user_handoff_v1', scientific_gate='PENDING', dispatch_allowed=False,
                  observed_PATH_b64=base64.b64encode(raw).decode('ascii') if raw is not None else None,
                  searches={}, agent_invocation='NOT_OBSERVED')
    try:
        os.set_inheritable(3, False)
        validate(sys.argv[1:], env, report)
    except (InputError, OSError, ValueError, KeyError, RuntimeError, OverflowError, subprocess.TimeoutExpired) as error:
        report.update(check='REJECTED', issue=getattr(error, 'code', 'HANDOFF_UNVERIFIED'))
        status = 4
    else:
        report.update(check='MEASURED', issue='BOUNDARY_HANDOFF_UNVERIFIED')
        status = MEASURED
    print(json.dumps(report, sort_keys=True), flush=True)
    if status == MEASURED:
        receipt = ('{token} {policy_sha256} {manifest_sha256} '.format(**report)
                   + ' '.join(report['allocation_sha256']) + '\n').encode('ascii')
        if os.write(3, receipt) != len(receipt):
            return 4
    return status
