"""Fixed node134 read-only inventory. Output is one identity-bound JSON record."""
import os
import sys

# Match the native validator's import-time environment. The initial Python is
# only a trampoline. No repo modules or inherited PYTHONPATH in either process.
if __name__ == '__main__' and len(sys.argv) == 1:
    clean = {'OBS_' + key: value for key, value in os.environ.items()}
    clean['LC_ALL'] = 'C'
    os.execve(sys.executable, [sys.executable, '-I', '-S', '-B', __file__, 'measure'], clean)

import base64
import errno
import hashlib
import importlib.util
import json
from pathlib import Path
import pwd
import re
import signal
import socket
import stat


def check(test, message):
    if not test:
        raise ValueError(message)


def metadata(path):
    st = path.lstat()
    return dict(uid=st.st_uid, gid=st.st_gid, mode=st.st_mode, device=st.st_dev, inode=st.st_ino)


def stamp(st):
    return st.st_dev, st.st_ino, st.st_mode, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def verify_owners(target):
    for part in (target, *target.parents):
        st = part.lstat()
        check(st.st_uid in (0, os.getuid()) and not st.st_mode & 0o022, 'unsafe permissions: '+str(part))


def file_record(path):
    path = Path(path)
    check(path.is_absolute(), 'relative module or mapping')
    target = path.resolve(strict=True)
    verify_owners(target)
    info = metadata(target)
    check(stat.S_ISREG(info['mode']) and not info['mode'] & 0o6000, 'unsafe file: '+str(target))
    try:
        os.getxattr(target, 'security.capability')
    except OSError as exc:
        if exc.errno not in (errno.ENODATA, errno.ENOTSUP):
            raise
    else:
        raise ValueError('privileged file: '+str(target))
    with os.fdopen(os.open(target, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        before = os.fstat(stream.fileno())
        check((before.st_dev, before.st_ino) == (info['device'], info['inode'])
              and before.st_size <= 256*1024*1024, 'changed or oversized file')
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            digest.update(chunk)
        check(stamp(before) == stamp(os.fstat(stream.fileno())) == stamp(path.stat()), 'file changed')
    return dict(info, path=str(target), sha256=digest.hexdigest(), size=before.st_size)


def source_pins(source):
    pins = {}
    for path in sorted(source.rglob('*')):
        check(not path.is_symlink(), 'linked release path')
        if not path.is_dir():
            pins[str(path.relative_to(source))] = file_record(path)['sha256']
    check('ai_chem_input/submission/handoff.py' in pins, 'missing handoff source')
    return pins


def module_inventory(source, interpreter, maps, supplemental):
    records, modules = {}, {}
    def add(path):
        target = str(Path(path).resolve(strict=True))
        if target not in records:
            records[target] = file_record(path)
        return target

    for name, module in sorted(sys.modules.copy().items()):
        if module is None or name == '__main__':
            continue
        spec = getattr(module, '__spec__', None)
        origin = getattr(spec, 'origin', None)
        if name in ('pyexpat.errors','pyexpat.model','typing.io','typing.re') and origin is None:
            parent, attr = name.split('.')
            check(module is getattr(sys.modules[parent],attr), 'unexpected generated submodule')
            modules[name] = dict(origin='generated',parent=parent)
            continue
        if origin in ('built-in', 'frozen'):
            modules[name] = dict(origin=origin)
            continue
        check(isinstance(origin, str) and Path(origin).is_absolute(), 'unsupported module origin: '+name)
        path = add(origin)
        cache = getattr(module, '__cached__', None)
        record = dict(origin=origin, path=path, cache=None)
        if cache and os.path.lexists(cache):
            record['cache'] = add(cache)
        # Sourceless imports can expose only a .pyc origin.
        if path.endswith('.pyc'):
            try:
                original = importlib.util.source_from_cache(path)
            except ValueError:
                original = path[:-1]
            if os.path.isfile(original):
                record['source'] = add(original)
        modules[name] = record
    for path, ident in maps.items():
        r = records[add(path)]
        check((os.major(r['device']), os.minor(r['device']), r['inode']) == ident, 'mapped inode changed: '+path)
    for path in supplemental:
        target = add(path)
        with open(target, 'rb') as lib:
            check(lib.read(4) == b'\x7fELF', 'non-ELF archived path')
    add(interpreter)
    for name in ('handoff', 'field', 'models', 'boundary', 'sge'):
        key = 'ai_chem_input.submission.'+name
        check(Path(modules[key]['path']) == source/'ai_chem_input/submission'/(name+'.py'), 'wrong release module')
    return modules, records


def encoded(path):
    raw = path.read_bytes()
    check(len(raw) <= 1024*1024, 'oversized allocation file')
    return base64.b64encode(raw).decode('ascii')


def measure(probe):
    signal.alarm(180)
    check(sys.version_info[:3] == (3,9,19) and sys.flags.isolated and sys.flags.no_site and
          sys.flags.dont_write_bytecode and sys.argv[1:] == ['measure'], 'wrong Python execution mode')
    env = {k[4:]:v for k,v in os.environ.items() if k.startswith('OBS_')}
    manifest = Path('manifest.json').read_bytes()
    digest = hashlib.sha256(manifest).hexdigest()
    check(digest == env['AI_CHEM_MANIFEST_SHA256'], 'manifest changed')
    policy = json.loads(manifest)
    job, token = env['JOB_ID'], env['AI_CHEM_RUN_TOKEN']
    check(re.fullmatch('[1-9][0-9]*',job) and re.fullmatch('[a-f0-9]{32}',token)
          and env['JOB_NAME'] == 'ac_'+token and token == policy['token'], 'job identity')
    cwd = Path.cwd()
    spool = Path(policy['active_jobs'])/(job+'.1')
    scratch = Path('/tmp')/(job+'.1.all.q')
    check(cwd == Path(policy['cwd']) and (cwd/'inventory.py') == Path(__file__) and
          file_record(__file__)['sha256'] == policy['collector_sha256'] and
          socket.gethostname() == 'node134' and os.getuid() == os.geteuid() == policy['uid']
          and pwd.getpwuid(os.getuid()).pw_name == policy['owner'], 'node scope')
    check(all(env.get(k) == v for k,v in dict(NSLOTS='32',PE='mpi_32',QUEUE='all.q',NHOSTS='1',
          NQUEUES='1',TMPDIR=str(scratch),PE_HOSTFILE=str(spool/'pe_hostfile')).items()), 'allocation scope')
    py = Path(sys.executable).resolve(strict=True)
    check(py == Path('/proc/self/exe').resolve(strict=True) and str(py) == policy['python']['path']
          and file_record(py)['sha256'] == policy['python']['sha256'], 'node interpreter')
    check(not os.path.lexists('/etc/ld.so.preload'), 'unexpected node preload')
    source = Path(policy['source_root'])
    check(source_pins(source) == policy['source_files'], 'release changed')
    sys.path.insert(0, str(source))
    from ai_chem_input.submission import handoff, field
    # Exercise the conditional field branch (read_handoff_policy -> models,
    # allocation -> field), schema reader, real NSS and shell loader probe.
    # No scientific verifier, SQLite, qsub or validator success receipt.
    field.verify_payload(dict(mode=field.WAIT_MODE, cwd=policy['wait_bundle'],
        manifest_sha256=policy['wait_manifest_sha256'], script_sha256=field.WAIT_FILES['run.sh']))
    from ai_chem_input.config import loads, validate
    schema = loads((source/'ai_chem_input/submission/schemas/field_wait_policy.json').read_bytes())
    validate(policy['python'], schema['properties']['python'])
    node = dict(policy['node'], mode=field.WAIT_MODE, bootstrap_files=[
        dict(path='/etc/ld.so.cache',sha256=policy['node']['cache_sha256'])])
    def record_loader(capture):
        raw = dict(job=job,token=token,manifest=digest,host='node134',loader_probe=capture)
        print('NODE134_LOADER_V2 ' + json.dumps(raw,sort_keys=True), flush=True)
    field.validate_node(env, node, probe, record_loader=record_loader)
    alloc = dict(config=encoded(spool/'config'), pe_hostfile=encoded(spool/'pe_hostfile'),
                 machines=encoded(scratch/'machines'), scratch=metadata(scratch),
                 spool={str(p):metadata(p) for p in (spool,spool/'config',spool/'pe_hostfile')},
                 spool_chain={str(p):metadata(p) for p in (spool,*spool.parents)})
    maps_raw = Path('/proc/self/maps').read_bytes()
    maps = handoff.mapped_files(maps_raw)
    modules, files = module_inventory(source, py, maps, policy['supplemental'])
    check(handoff.live_mappings() == maps, 'executable mappings changed during inventory')
    report = dict(version=2,host=socket.gethostname(), uid=os.getuid(), job=job, token=token,
        manifest=digest, cwd=str(cwd), source_root=str(source), python=str(py), python_version=sys.version,
        flags=[sys.flags.isolated,sys.flags.no_site,sys.flags.dont_write_bytecode],
        maps_b64=base64.b64encode(maps_raw).decode('ascii'), modules=modules, files=files,
        map_files={p:str(Path(p).resolve(strict=True)) for p in maps},
        archived_files={p:str(Path(p).resolve(strict=True)) for p in policy['supplemental']},
        allocation=alloc, node_probe=probe)
    print("NODE134_BOOTSTRAP_V2 " + json.dumps(report,sort_keys=True))


def main():
    probe = {}
    try:
        measure(probe)
    except Exception as exc:
        failure = dict(job=os.environ.get('OBS_JOB_ID'), token=os.environ.get('OBS_AI_CHEM_RUN_TOKEN'),
                       manifest=os.environ.get('OBS_AI_CHEM_MANIFEST_SHA256'), host=socket.gethostname(),
                       error=getattr(exc,'code',type(exc).__name__), detail=str(exc),
                       loader_probe=probe.get('loader_probe'))
        print('NODE134_BOOTSTRAP_FAILED_V2 ' + json.dumps(failure,sort_keys=True), flush=True)
        raise


if __name__ == '__main__':
    main()
