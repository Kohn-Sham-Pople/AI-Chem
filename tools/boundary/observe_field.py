"""Sample the still-running job shell, not the observer. One JSON line on joined stdout."""
import base64
import hashlib
import json
import os
import re
from pathlib import Path
import socket
import subprocess
import sys


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def item(path):
    st = path.lstat()
    return dict(uid=st.st_uid, gid=st.st_gid, mode=st.st_mode, device=st.st_dev, inode=st.st_ino)


def raw(path):
    return base64.b64encode(path.read_bytes()).decode('ascii')


def main():
    pid, zero, flags, mask, command = sys.argv[1:]
    if int(pid) != os.getppid():
        raise ValueError('observer must be a child of the measured shell')
    proc = Path('/proc') / pid
    pe = Path(os.environ['PE_HOSTFILE'])
    tmp = Path(os.environ['TMPDIR'])
    spool = pe.parent
    fds = {}
    for fd in (proc/'fd').iterdir():
        st = fd.stat()
        fds[fd.name] = dict(target=os.readlink(fd), info=(proc/'fdinfo'/fd.name).read_text(),
                            mode=st.st_mode, device=st.st_dev, inode=st.st_ino)
    wrapper = tmp/'rsh'
    script = Path(zero)
    report = dict(host=socket.gethostname(), uid=os.getuid(), cwd=os.readlink(proc/'cwd'),
                  shell=os.readlink(proc/'exe'), argv=raw(proc/'cmdline'), zero=zero, flags=flags,
                  first_command=command, umask=mask, limits=(proc/'limits').read_text(), fds=fds,
                  environment=raw(proc/'environ'), path=os.environ['PATH'], tmpdir=str(tmp),
                  script_sha256=digest(script), shell_maps=raw(proc/'maps'),
                  signals=[s for s in (proc/'status').read_text().splitlines()
                           if s.startswith(('SigBlk:', 'SigIgn:', 'SigCgt:'))],
                  config=raw(spool/'config'), pe_hostfile=raw(pe), machines=raw(tmp/'machines'),
                  spool={str(p):item(p) for p in (spool, spool/'config', pe)},
                  spool_chain={str(p):item(p) for p in (spool,*spool.parents)},
                  scratch=item(tmp), wrapper=os.readlink(wrapper), wrapper_sha256=digest(wrapper),
                  preload_absent=False, cache_sha256=digest(Path('/etc/ld.so.cache')))
    try:
        os.lstat('/etc/ld.so.preload')
    except FileNotFoundError:
        report['preload_absent'] = True
    shell = Path(report['shell'])
    loader = Path('/lib64/ld-linux-x86-64.so.2').resolve(strict=True)
    if shell != Path('/bin/bash').resolve(strict=True) or not report['preload_absent']:
        raise ValueError('unexpected shell or node preload')
    loader_env = dict(LC_ALL='C', PATH=os.environ['PATH'])
    if 'LD_LIBRARY_PATH' in os.environ:
        loader_env['LD_LIBRARY_PATH'] = os.environ['LD_LIBRARY_PATH']
    probe = subprocess.run([str(loader), '--list', str(shell)], env=loader_env, cwd='/',
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=True)
    if probe.stderr:
        raise ValueError('unexpected loader diagnostics')
    libs = {}
    for line in probe.stdout.decode('ascii').splitlines():
        match = re.fullmatch(r'\s*([A-Za-z0-9_+.-]+) => (/\S+) \(0x[0-9a-fA-F]+\)\s*',line)
        if match:
            name,path = match.groups()
            if name in libs:
                raise ValueError('duplicate loader entry')
            libs[name] = str(Path(path).resolve(strict=True))
    targets = {shell, loader, Path('/bin/sh').resolve(strict=True), Path(sys.executable).resolve(strict=True)}
    for line in (proc/'maps').read_text().splitlines():
        row = line.split(None, 5)
        if 'x' in row[1] and len(row) == 6 and row[5].startswith('/'):
            targets.add(Path(row[5]))
    report.update(resolved_libraries=libs, loader_list=base64.b64encode(probe.stdout).decode('ascii'), loader=str(loader),
                  wrapper_shell=str(Path(wrapper.read_bytes().splitlines()[0][2:].decode('ascii')).resolve(strict=True)),
                  file_hashes={str(p):digest(p) for p in targets})
    print('FIELD_V1 ' + json.dumps(report, sort_keys=True))


if __name__ == '__main__':
    main()
