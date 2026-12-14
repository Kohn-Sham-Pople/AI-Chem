"""User-space observations shared by the MPI rehearsal and open_d production review."""
import os
from pathlib import Path
import re
import stat
import subprocess

from ai_chem_input.errors import require
from ai_chem_input.paths import inspect, open_read
from ai_chem_input.submission import boundary
from ai_chem_input.submission.handoff import mapped_files
import open_d_site as site


def snapshot(operand):
    target, rows = site.chain(operand)
    require(rows[-1]['kind'] == stat.S_IFREG, 'MPI_RUNTIME_FILE')
    if operand == site.VASP:
        site.numeric_owner(rows)
        require(target == operand and rows[-1]['mode'] == 0o755 and rows[-1]['gid'] == 0,
                'MPI_VASP_IDENTITY')
    else:
        site.ownership(rows,operand,None)
    digest = inspect(target)['sha256']
    if operand in (site.MPI,site.VASP):
        require(target == (site.ORTERUN if operand == site.MPI else site.VASP) and
                site.SITE_HASH[target] == digest,'MPI_EXECUTABLE_CHANGED')
    require((target,rows) == site.chain(operand),'MPI_PATH_CHANGED')
    return dict(path=target,components=rows,sha256=digest)


def portable(record):
    return dict(record,components=site.portable_components(record['components']))


def measure(pins):
    records = {}
    for operand,pin in pins.items():
        record = snapshot(operand)
        require(portable(record) == pin,'MPI_RUNTIME_CHANGED',operand)
        records[operand] = record
    return records


def verify_maps(raw, pins, verified):
    result = {}
    for name,identity in mapped_files(raw).items():
        require(name in pins,'MPI_UNKNOWN_MAPPING',name)
        st = Path(name).stat()
        require((os.major(st.st_dev),os.minor(st.st_dev),st.st_ino) == identity,'MPI_MAPPING_CHANGED',name)
        stamp = (identity,st.st_size,st.st_mtime_ns,st.st_ctime_ns)
        if verified.get(name) != stamp:
            require(inspect(name)['sha256'] == pins[name],'MPI_MAPPING_CHANGED',name)
            verified[name] = stamp
        result[name] = dict(identity=list(identity),sha256=pins[name])
    require(result,'MPI_EMPTY_MAPS')
    return result


def cache_candidates():
    command = [str(boundary.protected_target('/sbin/ldconfig')),'-p']
    result = subprocess.run(command,env={'LC_ALL':'C'},capture_output=True,timeout=10,check=True)
    require(not result.stderr,'MPI_CACHE')
    paths = {}
    for line in result.stdout.decode('ascii').splitlines():
        match = re.fullmatch(r'\s*(\S+)\s+\([^)]+\)\s+=>\s+(/\S+)',line)
        if match:
            paths.setdefault(match[1],[]).append(match[2])
    return paths


def inventory(witness, runtime):
    """Propose unique master candidates. Actual loader choices must agree on the node."""
    cache = cache_candidates()
    records = {}
    edges = {}
    def add(name):
        if name not in records:
            rec = snapshot(name)
            records[name] = portable(rec)
            if rec['path'] not in edges:
                obj = site.sample_elf(name)
                require(obj['sha256'] == rec['sha256'],'MPI_RUNTIME_CHANGED')
                edges[rec['path']] = obj['elf']['needed']
        return records[name]
    def resolve(soname):
        paths = [str(Path(d)/soname) for d in (site.MPI_LIB,site.INTEL,site.MKL,'/lib64','/usr/lib64')]
        found = set()
        for name in dict.fromkeys(paths+cache.get(soname,[])):
            if not os.path.lexists(name):
                continue
            with open_read(boundary.protected_target(name)) as stream:
                if stream.read(5) == b'\x7fELF\x01':
                    continue
            obj = add(name)
            found.add((obj['path'],obj['sha256']))
        require(len(found) == 1,'MPI_DEPENDENCY_AMBIGUOUS',soname)
        path,digest = found.pop()
        return dict(path=path,sha256=digest)
    resolved = {}
    def closure(names):
        todo = list(names)
        selected = {}
        while todo:
            name = todo.pop()
            if name == 'ld-linux-x86-64.so.2' or name in selected:
                continue
            if name not in resolved:
                resolved[name] = resolve(name)
            selected[name] = resolved[name]
            todo.extend(edges[selected[name]['path']])
        return selected
    closures = {}
    for role in (site.MPI,site.VASP):
        closures[role] = closure(edges[add(role)['path']])
    # Read program headers without invoking the private MPI witness.
    needed = set()
    require(boundary.elf_interpreter(witness,needed=needed) == '/lib64/ld-linux-x86-64.so.2',
            'MPI_WITNESS_LOADER')
    witness_closure = closure(needed)
    require(any(k.startswith('libmpi.so') for k in witness_closure),'MPI_WITNESS_LINK')
    plugins = sorted((Path(site.MPI_LIB)/'openmpi').glob('mca_*.so'))
    require(plugins,'MPI_COMPONENTS_MISSING')
    for path in plugins:
        closure(edges[add(str(path))['path']])
    for name in ('/bin/bash','/lib64/ld-linux-x86-64.so.2'):
        add(name)
    for pin in runtime['dependencies']['shell'].values():
        add(pin['path'])
    for path in Path('/lib64').glob('libnss_*.so.2'):
        closure(edges[add(str(path))['path']])
    pins = {rec['path']:rec['sha256'] for rec in records.values()}
    require(site.VASP not in (rec['path'] for rec in witness_closure.values()),'MPI_WITNESS_LINK')
    return dict(runtime_files=records,closures=closures,witness_closure=witness_closure,
                component_closure=resolved,rank_map_pins=pins,
                components={name:records[name]['components'] for name in closures})


def verify_loaded(result,review,production=False):
    """Check the observed executable and its selected startup DSOs, plus every late executable map."""
    expected = dict(review['rank_map_pins'])
    if not production:
        expected.pop(site.VASP)
        expected[review['witness']['path']] = review['witness']['sha256']
    verified = {}
    for event in result:
        actual = verify_maps(event['maps'].encode('ascii'),expected,verified)
        executable = event['exe']
        require(executable in actual,'MPI_MISSING_EXECUTABLE')
        if executable == site.ORTERUN:
            closure = review['closures'][site.MPI]
        elif executable == site.VASP and production:
            closure = review['closures'][site.VASP]
        elif not production and executable == review['witness']['path']:
            closure = review['witness_closure']
        elif executable == review['runtime']['shell']['path']:
            closure = review['bash_closure']
        else:
            require(False,'MPI_UNEXPECTED_EXEC')
        require(all(pin['path'] in actual for pin in closure.values()),'MPI_RUNTIME_CLOSURE')


def production_integrity(review,before,rank_images,launcher):
    """Node-side postcheck for a subsequent production release. No launch or success authority."""
    require(review['integrity_model'] == 'numeric_owner_v2' and review['candidate_sha256'] == site.CANDIDATE
            and {site.MPI,site.VASP} <= set(before) and launcher['exe'] == site.ORTERUN and
            len(rank_images) == 32 and {row['rank'] for row in rank_images} == set(range(32))
            and len({row['pid'] for row in rank_images}) == 32 and
            all(row['exe'] == site.VASP and row['start_ticks'] > 0 for row in rank_images),
            'MPI_PRODUCTION_SCOPE')
    require(before == measure(review['runtime_files']),'MPI_RUNTIME_CHANGED')
    for role,target in ((site.MPI,site.ORTERUN),(site.VASP,site.VASP)):
        require(before[role]['sha256'] == review['rank_map_pins'][target] == site.SITE_HASH[target]
                and review['closures'][role],'MPI_PRODUCTION_PINS')
    verify_loaded([launcher,*rank_images],review,production=True)
    return dict(integrity='OBSERVED_AT_SAMPLES',risk=site.numeric_owner(before[site.VASP]['components']),**site.STRICT)
