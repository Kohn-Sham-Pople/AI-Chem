"""Read-only master checks for the post-39663 acquisition. Prints no candidate pins."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys


def check(condition, detail):
    if not condition:
        raise ValueError('BOOTSTRAP_MASTER_PREFLIGHT: '+str(detail))


def checked_target(path):
    """Inspect alias owners and directory permissions, including intermediate hops."""
    path = Path(path)
    check(path.is_absolute(),path)
    target = Path('/')
    parts = list(path.parts[1:])
    links = 0
    while parts:
        component = parts.pop(0)
        if component == '..':
            target = target.parent
            continue
        target /= component
        st = target.lstat()
        check(st.st_uid in (0,os.getuid()),'unexpected owner: '+str(target))
        if stat.S_ISLNK(st.st_mode):
            links += 1
            check(links <= 40,target)
            link = Path(os.readlink(target))
            target = Path('/') if link.is_absolute() else target.parent
            parts = list(link.parts[1:] if link.is_absolute() else link.parts) + parts
        else:
            check(not st.st_mode & 0o022,'unsafe permissions: '+str(target))
    return target


def runtime_tree(root):
    """Walk every installed directory; scandir errors and dangling links propagate."""
    root = checked_target(root)
    check(root.is_dir() and root.stat().st_uid == os.getuid(),root)
    directories = [root]
    count = 0
    while directories:
        for entry in directories.pop().iterdir():
            st = entry.lstat()
            check(st.st_uid in (0,os.getuid()),'unexpected owner: '+str(entry))
            if stat.S_ISLNK(st.st_mode):
                dst = checked_target(entry)
                mode = dst.stat().st_mode
                check(stat.S_ISDIR(mode) or (stat.S_ISREG(mode) and not mode & 0o6000),entry)
                # Internal directory aliases are covered by the regular tree walk.
                # External site-owned targets have protected lookup components.
                check(not dst.is_dir() or dst == root or root in dst.parents or dst.stat().st_uid == 0,
                      'external private directory alias: '+str(entry))
            else:
                check(not st.st_mode & 0o022,'unsafe permissions: '+str(entry))
                if stat.S_ISDIR(st.st_mode):
                    directories.append(entry)
                else:
                    check(stat.S_ISREG(st.st_mode) and not st.st_mode & 0o6000,entry)
            count += 1
    return count


def static_tools(directory):
    directory = checked_target(directory)
    libc = checked_target(directory/'libc.a')
    check(libc.is_file() and os.access(libc,os.R_OK) and libc.stat().st_size > 0,libc)
    env = dict(os.environ, LC_ALL='C', LIBRARY_PATH=str(directory)+
               (os.pathsep+os.environ['LIBRARY_PATH'] if os.environ.get('LIBRARY_PATH') else ''))
    cc = shutil.which('cc')
    check(cc and shutil.which('readelf'),'cc/readelf unavailable')
    def query(flag):
        return subprocess.check_output([cc,'-static','-L'+str(directory),flag],env=env,timeout=10).decode().strip()
    for name in ('libc.a','libgcc.a','libgcc_eh.a','crt1.o','crti.o','crtbeginT.o','crtend.o','crtn.o'):
        path = Path(query('-print-file-name='+name))
        check(path.is_absolute() and path.is_file() and os.access(path,os.R_OK),name)
    for name in ('cc1','as','ld'):
        path = shutil.which(query('-print-prog-name='+name))
        check(path and os.access(path,os.X_OK),name)
    tools = Path(__file__).resolve().parent
    # Check the real handoff headers and SHA implementation without building an
    # object, generating a release header or writing a provisional executable.
    includes = [line for line in (tools/'handoff.c').read_text().splitlines()
                if line.startswith('#include <') and 'handoff_release.h' not in line]
    sample = '#define _GNU_SOURCE\n'+'\n'.join(includes)+'\n#include "sha256.h"\n'
    subprocess.run([cc,'-std=c99','-Werror','-pipe','-I',str(tools),'-fsyntax-only','-x','c','-'],
                   input=sample.encode(),env=env,check=True,timeout=15)
    return str(directory)


def isolated(m, collector, openssl):
    check(sys.version_info[:3] == (3,9,19) and sys.flags.isolated and sys.flags.no_site
          and sys.flags.dont_write_bytecode,'isolated Python 3.9.19 required')
    py = Path(sys.executable).resolve(strict=True)
    check(str(py) == m['python']['path'] and Path('/proc/self/exe').resolve(strict=True) == py,py)
    check(hashlib.sha256(collector.read_bytes()).hexdigest() == m['collector_sha256'],collector)
    sys.path.insert(0,str(collector.parent))
    import inventory
    check(Path(inventory.__file__) == collector and inventory.file_record(py)['sha256'] == m['python']['sha256'],py)
    python_root = Path(sys.base_prefix).resolve(strict=True)
    check(python_root == py.parent.parent,'unexpected Python prefix')
    sizes = {str(root):runtime_tree(root) for root in (python_root,openssl)}
    cache = python_root/'lib/python3.9/__pycache__'
    inventory.verify_owners(cache)
    check(cache.is_dir(),cache)
    source = Path(m['source_root'])
    check(inventory.source_pins(source) == m['source_files'],'source release changed')
    sys.path.insert(0,str(source))
    from ai_chem_input.submission import field, handoff
    field.verify_payload(dict(mode=field.WAIT_MODE,cwd=m['wait_bundle'],manifest_sha256=m['wait_manifest_sha256'],
                              script_sha256=field.WAIT_FILES['run.sh']))
    def private(path):
        return any(root in Path(path).parents for root in (python_root,openssl))
    maps = {p:identity for p,identity in handoff.live_mappings().items() if private(p)}
    archived = [p for p in m['supplemental'] if private(p) or
                (Path(p).is_file() and Path(p).stat().st_uid == os.getuid())]
    modules, records = inventory.module_inventory(source,str(py),maps,archived)
    return dict(scope='master_only',python=str(py),runtime_entries=sizes,modules=len(modules),
                inspected_files=len(records),cache_mode=oct(stat.S_IMODE(cache.stat().st_mode)))


def master_preflight(m):
    import _sqlite3
    import sqlite3
    import ssl
    from ai_chem_input.submission.handoff import live_mappings
    check(sqlite3.sqlite_version == '3.46.1' and ssl.OPENSSL_VERSION.split()[:2] == ['OpenSSL','1.1.1w'],
          'master SQLite/OpenSSL version')
    # Discover the actual private installation instead of assuming its directory
    # name. No system mapping or master digest enters the acquisition manifest.
    mapped = live_mappings()
    libs = {}
    for name in ('libssl.so.1.1','libcrypto.so.1.1'):
        paths = [checked_target(p) for p in mapped if Path(p).name == name]
        check(len(paths) == 1 and paths[0].parent.name in ('lib','lib64'),name)
        libs[name] = paths[0].parent.parent
    check(len(set(libs.values())) == 1,'inconsistent OpenSSL prefix')
    openssl = libs['libssl.so.1.1']
    py = Path(m['python']['path'])
    check(checked_target(py) == py == Path(sys.executable).resolve(strict=True)
          and hashlib.sha256(py.read_bytes()).hexdigest() == m['python']['sha256'],py)
    sqlite_extension = Path(_sqlite3.__file__)
    extension_root = Path.home()/'apps/phase1_pyext'
    sqlite_path = checked_target(sqlite_extension)
    check(extension_root in sqlite_extension.parents or py.parent.parent in sqlite_path.parents,
          'unexpected master SQLite extension: '+str(sqlite_path))
    extension_entries = runtime_tree(extension_root) if extension_root in sqlite_extension.parents else 0
    for path in mapped:
        if Path(path).stat().st_uid == os.getuid():
            checked_target(path)
    wr = Path(m['wait_bundle']).parent
    collector = wr.with_name('handoff-node134-bootstrap-v2')/'bundle/inventory.py'
    result = subprocess.run([str(py),'-I','-S','-B',str(Path(__file__).resolve()),str(collector),str(openssl)],
                            cwd='/',env={'LC_ALL':'C'},input=json.dumps(m).encode(),capture_output=True,timeout=300)
    check(result.returncode == 0,result.stderr.decode(errors='replace'))
    summary = json.loads(result.stdout)
    summary.update(controller_sqlite=str(sqlite_path),extension_entries=extension_entries)
    summary['static_dir'] = static_tools(Path.home()/'apps/glibc-static-2.12-1.209.el6/usr/lib64')
    return summary


if __name__ == '__main__':
    print(json.dumps(isolated(json.load(sys.stdin),Path(sys.argv[1]),Path(sys.argv[2]))))
