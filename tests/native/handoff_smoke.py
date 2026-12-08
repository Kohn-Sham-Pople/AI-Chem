"""Explicit native build test. Run with the HPC compiler and static system libraries.

Only the synthetic validator and the shipped, digest-locked rehearsal run.
The link-time adapter models ownership in a temp tree / mapped Cloud root and
an absent site preload. The production binary does not use that adapter.
"""
import base64
import json
import hashlib
import os
from pathlib import Path
import resource
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile

from ai_chem_input.provenance import canonical
from ai_chem_input.submission.boundary import elf_interpreter

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT/'tools/boundary'


def pin(path):
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def check_file_digests(work, cc):
    checker = work/'check-digest'
    subprocess.run([*cc, '-I', str(TOOLS), str(ROOT/'tests/native/check_digest.c'),
                    '-o', str(checker)], check=True)
    sample = work/'digest-input'
    vectors = [
        (b'', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'),
        (b'abc', 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'),
        (b'abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq',
         '248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1'),
        (b'a'*1_000_000, 'cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0'),
    ]
    for data, expected in vectors:
        sample.write_bytes(data)
        subprocess.run([checker, sample, expected], check=True)

    # Exercise padding, compression blocks and the handoff's 32 KiB read loop.
    sizes = (1, 55, 56, 57, 63, 64, 65, 119, 120, 127, 128, 129,
             32767, 32768, 32769, 65536, 65537)
    for size in sizes:
        sample.write_bytes((bytes(range(256)) * (size//256 + 1))[:size])
        expected = hashlib.sha256(sample.read_bytes()).hexdigest()
        subprocess.run([checker, sample, expected], check=True)
    assert subprocess.run([checker, sample, '0'*64]).returncode == 1
    print(f'SHA-256 passed {len(vectors)} standard vectors and {len(sizes)} hashlib comparisons')


def check(work):
    logs = work/'reports'
    logs.mkdir(mode=0o700)
    cwd = work/'bundle'
    cwd.mkdir()
    source = work/'src'
    package = source/'ai_chem_input/submission'
    shutil.copytree(ROOT/'src/ai_chem_input', source/'ai_chem_input',
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    validator = package/'handoff.py'
    validator.rename(package/'handoff_protocol.py')
    validator.write_text("""import hashlib, os, signal, sys
from pathlib import Path
from . import handoff_protocol

def synthetic_validation(args, env, report):
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert all(key == 'LC_ALL' or key.startswith('OBS_') for key in os.environ)
    assert env['JOB_ID'] == '123' and os.read(0, 1) == b''
    fault = env['FAULT']
    files = [Path(p) for p in ('../123.1/config', '../123.1/pe_hostfile', '../scratch/machines')]
    report.update(token=args[-2], policy_sha256=args[-3], manifest_sha256=args[-1],
                  allocation_sha256=[hashlib.sha256(p.read_bytes()).hexdigest() for p in files])
    if fault == 'changed':
        with open('run.sh', 'ab') as f: f.write(b'# changed')
    if fault == 'changed_input':
        with open('sample', 'ab') as f: f.write(b'changed')
    if fault == 'changed_allocation':
        with files[2].open('ab') as f: f.write(b'changed')
    if fault == 'wrong_receipt':
        report['token'] = 'wrong'

def main():
    fault = os.environ['OBS_FAULT']
    if fault == 'signal':
        os.kill(os.getpid(), signal.SIGTERM)
    if fault == 'missing_receipt':
        return 42
    handoff_protocol.validate = synthetic_validation
    status = handoff_protocol.main()
    return 0 if fault == 'wrong_status' else status
""")
    spool = work/'123.1'
    spool.mkdir()
    (spool/'config').write_bytes(b'synthetic config')
    (spool/'pe_hostfile').write_bytes(b'synthetic allocation')
    tmp = work/'scratch'
    tmp.mkdir()
    (tmp/'rsh').symlink_to(Path('/bin/bash').resolve())
    original = (TOOLS/'rehearsal.sh').read_bytes()
    script, data = cwd/'run.sh', cwd/'sample'
    script.write_bytes(original)
    data.write_bytes(b'synthetic')
    manifest = cwd/'provenance/manifest.json'
    manifest.parent.mkdir()
    manifest.write_bytes(canonical(dict(payload_files={p.name:pin(p) for p in (script,data)})))
    binary = Path(sys.executable).resolve()
    shell = pin(Path('/bin/bash').resolve())
    policy = dict(python=pin(binary),bootstrap_files=[pin(p) for p in sorted(source.rglob('*')) if p.is_file()],shell=shell,uid=os.getuid(),
                  preload=None, host=socket.gethostname(), source_root=str(source),cwd=str(cwd),log_dir=str(logs),
                  script_sha256=pin(script)['sha256'], manifest_sha256=pin(manifest)['sha256'],
                  active_jobs=str(work), executables={'shell':shell, 'rsh':shell},loader=shell,dependencies={})
    config = work/'policy'
    config.write_bytes(canonical(policy))
    digest = pin(config)['sha256']
    header = runpy.run_path(str(TOOLS/'build_handoff_header.py'))['header']
    (work/'handoff_release.h').write_text(header(policy,digest))
    adapter = work/'site.c'
    adapter.write_text("""
#define _GNU_SOURCE
#include <errno.h>
#include <string.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/stat.h>
int __real_lstat(const char *, struct stat *);
int __wrap_lstat(const char *p, struct stat *s) {
    if (!strcmp(p,"/etc/ld.so.preload")) {
        if (!strcmp(getenv("FAULT"),"unsafe_preload")) { memset(s,0,sizeof(*s)); s->st_size=1; return 0; }
        errno = ENOENT; return -1;
    }
    int rc = __real_lstat(p,s);
    if (!rc) { const char *tmp = getenv("TMPDIR");
        s->st_uid = tmp && !strcmp(p,tmp) ? getuid() : 0; s->st_mode &= ~022; }
    return rc;
}
""")
    exe = work/'entry'
    cc = ['cc', '-std=c99', '-Wall', '-Wextra', '-Werror', '-static', '-I', str(work)]
    check_file_digests(work, cc)
    production = work/'production-entry'
    subprocess.run([*cc, str(TOOLS/'handoff.c'), '-o', str(production)], check=True)
    elf_interpreter(production, static=True)
    print('Production ELF passed static entry checks (no PT_INTERP or PT_DYNAMIC)')
    build = [*cc, str(TOOLS/'handoff.c'), str(adapter), '-Wl,--wrap=lstat', '-o', str(exe)]
    subprocess.run(build,check=True)
    elf_interpreter(exe, static=True)
    environment = dict(JOB_ID='123',PATH='/synthetic/job/tmp:/bin',TMPDIR=str(tmp),LC_ALL='C')
    def limits():
        os.umask(0o027)
        resource.setrlimit(resource.RLIMIT_NOFILE,(64,64))
    for i, fault in enumerate(('none','signal','wrong_status','missing_receipt','wrong_receipt','changed','changed_input','changed_allocation','unsafe_preload','science_hold')):
        (tmp/'machines').write_bytes(b'synthetic machines')
        script.write_bytes(original)
        data.write_bytes(b'synthetic')
        if fault == 'science_hold':
            script.write_bytes(b'#!/bin/bash\nexit 91\n')
            manifest.write_bytes(canonical(dict(payload_files={p.name:pin(p) for p in (script,data)})))
            policy.update(script_sha256=pin(script)['sha256'], manifest_sha256=pin(manifest)['sha256'])
            config.write_bytes(canonical(policy))
            digest = pin(config)['sha256']
            (work/'handoff_release.h').write_text(header(policy,digest))
            subprocess.run(build,check=True)
            elf_interpreter(exe, static=True)
        env = dict(environment, FAULT=fault)
        options = dict(cwd=cwd,env=env,input=b'original stdin',capture_output=True,preexec_fn=limits)
        argv = [str(exe),pin(exe)['sha256'],str(config),digest,format(i,'032x'),policy['manifest_sha256']]
        trial = subprocess.run(argv,**options)
        if fault == 'none':
            reference = subprocess.run(['/bin/bash','./run.sh'],**options)
            assert reference.returncode == trial.returncode == 73, (trial.stdout,trial.stderr)
            assert reference.stdout == trial.stdout and reference.stderr == trial.stderr
        else:
            assert trial.returncode == 4 and not trial.stdout, fault
        if fault == 'unsafe_preload':
            assert not (logs/(argv[4]+'.measurement')).exists()
        print(fault, trial.returncode)

    # Use the synthetic exit-91 script left by the science_hold fault. Both
    # the scientific candidate main and the test-only payload harness use the
    # same compiled pins. Only the standalone harness can enter the wait code.
    candidate_header = ('#define OPEN_D_CANDIDATE_V1 1\n'
                        'static const unsigned int production_wall_seconds = 3600;\n'
                        'static const char production_candidate_sha[] = "'+'b'*64+'";\n')
    candidate_header += ('static const struct { const char *spelling, *path, *sha; } production_operands[] = '
                         '{{"/bin/bash",'+json.dumps(shell['path'])+','+json.dumps(shell['sha256'])+'}};\n')
    (work/'handoff_release.h').write_text(candidate_header+header(policy,digest))
    subprocess.run([*cc,str(TOOLS/'handoff.c'),'-o',str(production)],check=True)
    elf_interpreter(production,static=True)
    subprocess.run(build,check=True)
    token = 'a'*32
    argv = [str(exe),pin(exe)['sha256'],str(config),digest,token,policy['manifest_sha256']]
    options = dict(cwd=cwd,env=dict(environment,FAULT='none'),capture_output=True,timeout=15)
    trial = subprocess.run(argv,**options)
    assert trial.returncode == 4 and b'OPEN_D_STDIO_UNVERIFIED' in trial.stderr
    with (cwd/'vasp.stdout').open('ab') as joined, open('/dev/null','rb') as input_fd:
        trial = subprocess.run(argv,cwd=cwd,env=options['env'],stdin=input_fd,
                               stdout=joined,stderr=joined,timeout=15)
    assert trial.returncode == 4 and b'OPEN_D_PRODUCTION_RELEASE_PENDING' in (cwd/'vasp.stdout').read_bytes()
    assert not (logs/(token+'.exit.json')).exists()
    harness = work/'handoff-test.c'
    harness.write_text('''#define main candidate_main
#include "handoff.c"
#undef main
int main(int argc, char **argv, char **envp) {
    if (argc != 7) return 2;
    char pins[3][65] = {{0}};
    for (int i=0; i<3; ++i) memset(pins[i],'c',64);
    return handoff(envp,argv,pins,argv[6]);
}
''')
    subprocess.run([*cc,'-I',str(TOOLS),str(harness),str(adapter),'-Wl,--wrap=lstat','-o',str(exe)],check=True)
    trial = subprocess.run(argv+[str(logs/(token+'.measurement'))],**options)
    receipt = json.loads((logs/(token+'.exit.json')).read_bytes())
    assert trial.returncode == receipt['value'] == 91 and receipt['wait_status'] == 91 << 8
    assert receipt['mode'] == 'node134_open_d_candidate_v1' and receipt['candidate_sha256'] == 'b'*64
    assert receipt['script_sha256'] == pin(script)['sha256'] and receipt['shell_sha256'] == shell['sha256']
    print('Static production candidate refused launch; isolated synthetic handoff measured Bash exit 91')

    # Same synthetic allocation/validator shim, this time compile the actual
    # wait-mode main and execute the fixed v3 payload and its real observer.
    from ai_chem_input.submission import boundary, field
    from unittest.mock import patch
    wait_cwd = work/'wait-bundle'
    (wait_cwd/'provenance').mkdir(parents=True)
    wrapper = work/'rsh'
    wrapper.write_bytes(b'#!/bin/sh\nexit 1\n')
    (tmp/'rsh').unlink()
    (tmp/'rsh').symlink_to(wrapper)
    for name in field.WAIT_FILES:
        source_dir = TOOLS if name.endswith('/observe_field.py') else TOOLS/'wait_v3'
        shutil.copyfile(source_dir/Path(name).name, wait_cwd/name)
    raw_manifest = canonical(field.WAIT_MANIFEST)
    (wait_cwd/'provenance/manifest.json').write_bytes(raw_manifest)
    cache = pin(Path('/etc/ld.so.cache'))
    policy.update(mode=field.WAIT_MODE,cwd=str(wait_cwd),script_sha256=field.WAIT_FILES['run.sh'],
                  cache_sha256=cache['sha256'],manifest_sha256=hashlib.sha256(raw_manifest).hexdigest())
    policy['bootstrap_files'].append(cache)
    policy['executables']['rsh'] = pin(wrapper)
    config.write_bytes(canonical(policy))
    digest = pin(config)['sha256']
    # Temp tree ownership is modelled by the same test-only linker adapter.
    with patch.object(boundary,'trusted_path', side_effect=lambda path,owners:Path(path)):
        (work/'handoff_release.h').write_text(header(policy,digest))
    subprocess.run([*cc,str(TOOLS/'handoff.c'),'-o',str(production)],check=True)
    elf_interpreter(production,static=True)
    subprocess.run(build,check=True)
    token = 'd'*32
    env = dict(environment, FAULT='none',SHELL='/bin/csh',AI_CHEM_FIELD_PY=str(binary),AI_CHEM_RUN_TOKEN=token,
               AI_CHEM_MANIFEST_SHA256=policy['manifest_sha256'],BASH_ENV=str(wait_cwd/'provenance/observe_field.sh'),
               PE_HOSTFILE=str(spool/'pe_hostfile'))
    if 'LD_LIBRARY_PATH' in os.environ:
        env['LD_LIBRARY_PATH'] = os.environ['LD_LIBRARY_PATH']
    argv = [str(exe),pin(exe)['sha256'],str(config),digest,token,policy['manifest_sha256']]
    trial = subprocess.run(argv,cwd=wait_cwd,env=env,capture_output=True,timeout=90)
    raw = (logs/(token+'.exit.json')).read_bytes()
    receipt = json.loads(raw)
    # The real sampler deliberately rejects the master's preload configuration.
    # Only native validation uses the synthetic lstat adapter above.
    expected = 74 if os.path.lexists('/etc/ld.so.preload') else 73
    assert trial.returncode == receipt['value'] == expected, (trial,receipt)
    if expected == 73:
        sample = json.loads(trial.stdout.split(b'FIELD_WAIT_V3 ')[1])
        observed = sample['measurement']
        assert b'SHELL=/bin/csh' in base64.b64decode(observed['environment']).split(b'\0')
        assert base64.b64decode(observed['argv']) == b'/bin/bash\0./run.sh\0'
        assert observed['shell'] == shell['path']
        assert receipt['child_pid'] == sample['pid'] and receipt['supervisor_pid'] == sample['ppid']
    else:
        assert b'unexpected shell or node preload' in trial.stderr and not trial.stdout
    assert receipt['measurement_sha256'] == pin(logs/(token+'.measurement'))['sha256']
    assert receipt['wait_status'] == expected << 8 and receipt['kind'] == 'exited'
    assert subprocess.run(argv,cwd=wait_cwd,env=env).returncode == 4
    assert (logs/(token+'.exit.json')).read_bytes() == raw
    subprocess.run([*cc,'-DFIELD_ENV_ONLY',str(TOOLS/'handoff.c'),'-o',str(production)],check=True)
    elf_interpreter(production,static=True)
    subprocess.run([build[0],'-DFIELD_ENV_ONLY',*build[1:]],check=True)
    diag_token = 'e'*32
    argv[1], argv[4] = pin(exe)['sha256'], diag_token
    trial = subprocess.run(argv,cwd=wait_cwd,env=dict(env,AI_CHEM_RUN_TOKEN=diag_token),capture_output=True,timeout=90)
    assert trial.returncode == 0 and not trial.stdout and not trial.stderr, trial
    assert json.loads((logs/(diag_token+'.measurement')).read_bytes())['check'] == 'MEASURED'
    assert not (logs/(diag_token+'.exit.json')).exists()
    print('Static environment-only entry stopped after validation without a payload')
    print('Static wait-v3 entry and one-use receipt passed; independent shell exit',expected)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder).resolve())
