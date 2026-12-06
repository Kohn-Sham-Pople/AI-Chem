"""Operator-supplied master capture; all node variants below are synthetic."""
import base64
from pathlib import Path
import subprocess

import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.submission import boundary as b, field

MASTER = (Path(__file__).resolve().parents[2]/'fixtures/submission/glibc-2.12-master-bash.list').read_bytes()


def test_actual_master_requires_explicit_preload():
    with pytest.raises(InputError, match='BOUNDARY_LOADER_OUTPUT'):
        b.loader_listing(MASTER)
    deps, loader = b.loader_listing(MASTER, preload=Path('/lib64/libxtables.so.12.2'))
    assert deps == {name:'/lib64/'+name for name in ('libc.so.6','libdl.so.2','libtinfo.so.5')}
    assert loader == '/lib64/ld-2.12.so'


@pytest.mark.parametrize('row', [b'linux-vdso.so.1 =>  (0x1234)', b'linux-vdso.so.1 (0x1234)'])
def test_vdso_with_real_closure(row,tmp_path,monkeypatch):
    loader = tmp_path/'ld-2.12.so'
    target = tmp_path/'libexample.so.1.0'
    loader.touch()
    target.touch()
    alias = tmp_path/'libexample.so.1'
    alias.symlink_to(target)
    monkeypatch.setattr(b,'protected_target',lambda p:Path(p).resolve(strict=True))
    output = (row+b'\n'+('libexample.so.1 => %s (0x01)\n/lib64/ld-linux-x86-64.so.2 => %s (0x02)\n'
                           % (alias,loader)).encode())
    assert b.parse_loader_list(output,loader) == {'libexample.so.1':str(target)}


@pytest.mark.parametrize('raw', [b'libx.so =>  (0x12)', b'linux-vdso.so.1 =>  (bad)',
    b'linux-vdso.so.1 => /other (0x12)', b'linux-vdso.so.1 (0x1)\nlinux-vdso.so.1 =>  (0x2)',
    b'libx.so => not found', b'libx.so => relative (0x1)', b'libx => /a (0x1)\nlibx => /b (0x2)'])
def test_malformed_or_duplicate_is_closed(raw):
    with pytest.raises(InputError,match='BOUNDARY_LOADER_OUTPUT'):
        b.parse_loader_list(raw,Path('/lib64/ld-2.12.so'))


@pytest.mark.parametrize('fault,code', [('malformed','BOUNDARY_LOADER_OUTPUT'),('extra','BOUNDARY_LIBRARY_RESOLUTION'),
    ('missing','BOUNDARY_LIBRARY_RESOLUTION'),('stderr','BOUNDARY_LIBRARY_RESOLUTION'),
    ('returncode','BOUNDARY_LIBRARY_RESOLUTION'),('pin','BOUNDARY_PIN_CHANGED')])
def test_field_retains_loader_bytes_on_rejection(tmp_path,monkeypatch,fault,code):
    path = tmp_path/'libok.so'
    path.touch()
    row = ('libok.so => %s (0x12)\n'%path).encode()
    raw = {'extra':row+row.replace(b'libok.so =>',b'libextra.so =>'),
           'missing':b'linux-vdso.so.1 =>  (0x12)\n', 'malformed':b'bad =>  (0x12)\n'}.get(fault,row)
    err, rc = (b'loader warning\n' if fault=='stderr' else b''), int(fault=='returncode')
    argv = ['/lib64/ld-2.12.so','--list','/bin/bash']
    def run(args,**kwargs):
        assert args == argv
        return subprocess.CompletedProcess(args,rc,raw,err)
    published = []
    def pin(p):
        assert published and base64.b64decode(published[0]['stdout_b64']) == raw
        if fault == 'pin':
            raise InputError('BOUNDARY_PIN_CHANGED')
        return path
    monkeypatch.setattr(subprocess,'run',run)
    monkeypatch.setattr(b,'verify_pin',pin)
    report = {}
    with pytest.raises(InputError,match=code):
        field.shell_closure(Path(argv[0]),Path(argv[2]),{'LC_ALL':'C'},{'libok.so':{}},report,record_loader=published.append)
    capture = report['loader_probe']
    assert (capture['argv'],capture['returncode']) == (argv,rc)
    assert (base64.b64decode(capture['stdout_b64']),base64.b64decode(capture['stderr_b64'])) == (raw,err)
