"""User-space observations shared by the MPI rehearsal and open_d production review."""
import os
from pathlib import Path
import re
import stat
import subprocess

from ai_chem_input.errors import require
from ai_chem_input.paths import inspect, open_read, read_small
from ai_chem_input.provenance import canonical
from ai_chem_input.submission import boundary
from ai_chem_input.submission.handoff import mapped_files
import open_d_site as site


MPICC = str(Path(site.MPI).with_name('mpicc'))
WITNESS_FLAGS = ('-std=c99','-O0','-Wall')


def compiler_environment():
    return dict(OMPI_CC='/usr/bin/gcc',LD_LIBRARY_PATH=site.INTEL,PATH='/usr/bin:/bin',LC_ALL='C')


def check_compiler(record,witness):
    argv = record['argv']
    expected = compiler_environment()
    with site.operand_context(witness):
        require(record['source_sha256'] == site.WITNESS_SOURCE and record['environment'] == expected
                and record['version'] == '4.4.7' and record['gcc']['path'] == expected['OMPI_CC']
                and record['wrapper']['path'] == MPICC and record['show'].split()[:1] == [expected['OMPI_CC']]
                and len(argv) == 7 and argv[:4] == [MPICC,*WITNESS_FLAGS] and argv[5] == '-o'
                and Path(argv[4]).name == 'open_d_mpi_probe.c','MPI_WITNESS_PROVENANCE')
        require(record['binary_sha256'] == site.WITNESS_BINARY,'MPI_WITNESS_DIGEST',
                f"expected={site.WITNESS_BINARY} observed={record['binary_sha256']}")
        site.check_witness_target(argv[6],record['binary_sha256'])
        original_root = witness.parent.parent.with_name(site.MPI_ROOT)
        origin = Path(argv[6]).parent.parent
        reused = witness.parent.parent.name in (site.MPI_RECOVERY_ROOT,site.MPI_CWD_RECOVERY_ROOT,site.MPI_RUNTIME_RECOVERY_ROOT,site.MPI_SEARCH_RECOVERY_ROOT,site.MPI_RANK_RECOVERY_ROOT) and origin == original_root
        require(Path(argv[6]).parent.name.startswith('build-') and
                (reused or (origin == witness.parent.parent and
                            (witness.parent.name == 'bin' or str(witness) == argv[6]))),
                'MPI_WITNESS_OUTPUT')


def verify_witness(review):
    pin = review['witness']
    witness = Path(pin['path'])
    provenance = review['compiler']
    check_compiler(provenance,witness)
    require(witness.parent.name == 'bin' and pin['sha256'] == provenance['binary_sha256']
            and read_small(witness.parent/'compiler.json') == canonical(provenance)
            and read_small(witness.parent/'compiler.txt') == provenance['show'].encode('ascii'),
            'MPI_WITNESS_PROVENANCE',str(witness))
    verify_search_pins(review)
    sample = site.sample_elf(witness,witness_digest=pin['sha256'])
    require(sample['elf'] == review['witness_elf'] and
            set(sample['elf']['needed']) - {'ld-linux-x86-64.so.2'} <= review['witness_closure'].keys(),
            'MPI_WITNESS_ELF',str(witness))


def verify_search_pins(review):
    # A SONAME alias, canonical file, loader selection and map must agree.
    files = review['runtime_files']
    maps = review['rank_map_pins']
    for target in site.MPI_RPATH_OBJECTS:
        obj = files.get(target)
        require(obj and obj['path'] == target and obj['sha256'] == maps.get(target)
                and obj.get('elf',{}).get('search') == [dict(tag='RPATH',components=[site.MPI_LIB])],
                'MPI_LIBRARY_PIN',target)
    for manifest in (files,review['component_closure'],review['witness_closure'],*review['closures'].values()):
        for name,pin in manifest.items():
            path = pin['path']
            require(maps.get(path) == pin['sha256'],'MPI_LIBRARY_PIN',f'operand={name} canonical={path}')
    require(review['witness_closure'].get('libmpi.so.12',{}).get('path') == site.MPI_LIB+'/libmpi.so.12.0.7',
            'MPI_WITNESS_LINK')


def snapshot(operand, *, node_ownership=False):
    with site.operand_context(operand):
        return _snapshot(operand,node_ownership)


def _snapshot(operand,node_ownership):
    target, rows = site.chain(operand)
    require(rows[-1]['kind'] == stat.S_IFREG, 'MPI_RUNTIME_FILE')
    if operand == site.VASP:
        site.numeric_owner(rows,node=node_ownership)
        require(target == operand and rows[-1]['mode'] == 0o755 and rows[-1]['gid'] == 0,
                'MPI_VASP_IDENTITY')
    else:
        site.ownership(rows,operand,None)
    digest = inspect(target)['sha256']
    if operand in (site.MPI,site.VASP):
        require(target == (site.ORTERUN if operand == site.MPI else site.VASP) and
                site.SITE_HASH[target] == digest,'MPI_EXECUTABLE_CHANGED')
    require((target,rows) == site.chain(operand),'MPI_PATH_CHANGED')
    record = dict(path=target,components=rows,sha256=digest)
    if target in site.MPI_RPATH_OBJECTS:
        obj = site.sample_elf(operand)
        require(obj['canonical'] == target and obj['components'] == rows and obj['sha256'] == digest,
                'MPI_RUNTIME_CHANGED')
        record['elf'] = obj['elf']
    return record


def portable(record):
    return dict(record,components=site.portable_components(record['components']))


def measure(pins, *, node_ownership=False):
    records = {}
    for operand,pin in pins.items():
        record = snapshot(operand,node_ownership=True) if node_ownership else snapshot(operand)
        require(portable(record) == pin,'MPI_RUNTIME_CHANGED',
                f"operand={operand} canonical={record['path']} changed=" +
                ','.join(k for k,v in pin.items() if portable(record).get(k) != v))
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


def external_components():
    directory = Path(site.MPI_LIB)/'openmpi'
    # An installation built without external components may omit pkglibdir.
    parent, rows = site.chain(directory.parent)
    site.ownership(rows, str(directory.parent), None)
    require(parent == str(directory.parent) and rows[-1]['kind'] == stat.S_IFDIR,
            'MPI_COMPONENT_DIRECTORY', str(directory))
    try:
        directory.lstat()
    except FileNotFoundError:
        return None, []
    target, rows = site.chain(directory)
    site.ownership(rows, str(directory), None)
    require(target == str(directory) and rows[-1]['kind'] == stat.S_IFDIR,
            'MPI_COMPONENT_DIRECTORY', str(directory))
    entries = sorted(str(path) for path in directory.iterdir() if path.name.startswith('mca_'))
    require(all(re.fullmatch(r'mca_[A-Za-z0-9_]+\.so', Path(path).name) for path in entries),
            'MPI_COMPONENT_SET', repr(entries))
    return str(directory), entries


def component_symbols(pin):
    path = pin['path']
    with site.operand_context(path):
        boundary.verify_pin(pin)
        tool = boundary.protected_target('/usr/bin/readelf')
        # -Ws works with the legacy binutils and includes local definitions
        # when the library still has a regular symbol table.
        result = subprocess.run([str(tool), '-Ws', path], env={'LC_ALL': 'C'}, cwd='/',
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
        require(result.returncode == 0 and not result.stderr, 'MPI_COMPONENT_SYMBOLS')
        symbols = set()
        for line in result.stdout.decode('ascii').splitlines():
            fields = line.split()
            if (len(fields) < 8 or not re.fullmatch(r'[0-9]+:', fields[0])
                    or fields[3] != 'OBJECT' or not fields[6].isdigit()
                    or not fields[2].isdigit() or int(fields[2]) == 0):
                continue
            name = fields[7].split('@', 1)[0]
            if re.fullmatch(r'mca_(?!base_)[A-Za-z0-9]+_[A-Za-z0-9_]+_component', name):
                symbols.add(name)
        boundary.verify_pin(pin)
    return sorted(symbols)


def component_inventory(directory, external, closure):
    builtin = {}
    for library in ('libmpi', 'libopen-rte', 'libopen-pal'):
        candidates = {pin['path']: pin for name, pin in closure.items()
                      if re.fullmatch(re.escape(library) + r'\.so\.[0-9]+', name)
                      and Path(pin['path']).parent == Path(site.MPI_LIB)}
        require(len(candidates) <= 1, 'MPI_COMPONENT_LIBRARY', library)
        if candidates:
            pin = next(iter(candidates.values()))
            builtin[library] = dict(pin, symbols=component_symbols(pin))
        if not external:
            require(builtin.get(library, {}).get('symbols'), 'MPI_COMPONENTS_MISSING', library)
    return dict(directory=directory, external=external, builtin=builtin)


def verify_components(review):
    directory, paths = external_components()
    expected = review['mca_inventory']
    require(directory == expected['directory'] and set(paths) == expected['external'].keys(),
            'MPI_COMPONENT_SET', repr(paths))
    external = {}
    for path in paths:
        record = review['runtime_files'][path]
        pin = dict(path=record['path'], sha256=record['sha256'])
        boundary.verify_pin(pin)
        external[path] = pin
    actual = component_inventory(directory, external, review['component_closure'])
    require(actual == expected, 'MPI_COMPONENT_EVIDENCE_CHANGED')
    return actual


def inventory(witness, runtime, provenance, *, production=False):
    """Propose unique master candidates. Actual loader choices must agree on the node."""
    cache = cache_candidates()
    records = {}
    edges = {}
    def add(name):
        require(production or name != site.VASP,'MPI_EXECUTION_SCOPE',name)
        if name not in records:
            rec = snapshot(name,node_ownership=True) if name == site.VASP else snapshot(name)
            records[name] = portable(rec)
            if rec['path'] not in edges:
                if 'elf' in rec:
                    edges[rec['path']] = rec['elf']['needed']
                else:
                    obj = site.sample_elf(name,node_ownership=True) if name == site.VASP else site.sample_elf(name)
                    require(obj['canonical'] == rec['path'] and obj['sha256'] == rec['sha256'],
                            'MPI_RUNTIME_CHANGED',name)
                    edges[rec['path']] = obj['elf']['needed']
        return records[name]
    def resolve(soname):
        paths = [str(Path(d)/soname) for d in (site.MPI_LIB,site.INTEL,site.MKL,'/lib64','/usr/lib64')]
        found = set()
        for name in dict.fromkeys(paths+cache.get(soname,[])):
            if not os.path.lexists(name):
                continue
            with site.operand_context(name), open_read(boundary.protected_target(name)) as stream:
                if stream.read(5) == b'\x7fELF\x01':
                    continue
            obj = add(name)
            found.add((obj['path'],obj['sha256']))
        require(len(found) == 1,'MPI_DEPENDENCY_AMBIGUOUS',f'operand={soname} canonical={sorted(found)}')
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
    closures = {site.MPI:closure(edges[add(site.MPI)['path']])}
    check_compiler(provenance,witness)
    witness_elf = site.sample_elf(witness,witness_digest=provenance['binary_sha256'])['elf']
    witness_closure = closure(witness_elf['needed'])
    require(witness_closure.get('libmpi.so.12',{}).get('path') == site.MPI_LIB+'/libmpi.so.12.0.7',
            'MPI_WITNESS_LINK',str(witness))
    if production:
        closures[site.VASP] = closure(edges[add(site.VASP)['path']])
    for target in sorted(site.MPI_RPATH_OBJECTS):
        require(add(target)['path'] == target,'MPI_LIBRARY_CANONICAL',target)
        closure(edges[target])
    directory, plugins = external_components()
    external = {}
    for path in plugins:
        record = add(path)
        closure(edges[record['path']])
        external[path] = dict(path=record['path'], sha256=record['sha256'])
    mca_inventory = component_inventory(directory, external, resolved)
    for name in ('/bin/bash','/lib64/ld-linux-x86-64.so.2'):
        add(name)
    for pin in runtime['dependencies']['shell'].values():
        add(pin['path'])
    for path in Path('/lib64').glob('libnss_*.so.2'):
        closure(edges[add(str(path))['path']])
    pins = {rec['path']:rec['sha256'] for rec in records.values()}
    require(site.VASP not in (rec['path'] for rec in witness_closure.values()),'MPI_WITNESS_LINK')
    result = dict(runtime_files=records,closures=closures,witness_elf=witness_elf,witness_closure=witness_closure,
                  component_closure=resolved,rank_map_pins=pins,mca_inventory=mca_inventory,
                  components={name:records[name]['components'] for name in closures})
    verify_search_pins(result)
    return result


def mpi_only(review):
    require(review['execution_scope'] == 'mpi-only' and
            review['closures'].keys() == {site.MPI} and review['components'].keys() == {site.MPI}
            and site.VASP not in review['runtime_files'] and site.VASP not in review['rank_map_pins']
            and all(record['path'] != site.VASP for record in review['runtime_files'].values()),
            'MPI_EXECUTION_SCOPE')


def mapping_pins(review,production=False):
    pins = dict(review['rank_map_pins'])
    if not production:
        pins.pop(site.VASP,None)
        pins[review['witness']['path']] = review['witness']['sha256']
    return pins


def image_pins(review,exe,production):
    pins = mapping_pins(review,production)
    if production and exe == site.VASP and review.get('version') == 9:
        require(not pins.keys() & review['late_pins'].keys(),'PILOT_KERNEL_STARTUP_OVERLAP')
        pins.update(review['late_pins'])
    return pins


def verify_loaded(result,review,production=False,*,node_verified=None):
    """Check the observed executable and its selected startup DSOs, plus every late executable map."""
    verified = {}
    by_path = {}
    for event in result:
        expected = image_pins(review,event['exe'],production)
        raw = event['maps'].encode('ascii')
        if node_verified is None:
            actual = verify_maps(raw,expected,verified)
        else:
            # Offline replay compares only retained observations from the
            # execution node. The master's device/inode numbers are unrelated.
            actual = {}
            for name,identity in mapped_files(raw).items():
                require(name in expected,'MPI_UNKNOWN_MAPPING',name)
                actual[name] = dict(identity=list(identity),sha256=expected[name])
        if not production or review.get("execution_scope") == "production":
            for name,pin in actual.items():
                require(by_path.setdefault(name,pin) == pin,'MPI_MAPPING_CHANGED',name)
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
        if production and review.get('version')==9:
            for path in actual.keys() & review['late_pins'].keys():
                for pin in review['late_closures'][path].values():
                    require(pin['path'] in actual,'PILOT_KERNEL_CLOSURE',path)
        missing = sorted(pin['path'] for pin in closure.values() if pin['path'] not in actual)
        require(not missing,'MPI_RUNTIME_CLOSURE',f'operand={executable} missing={missing}')
    if node_verified is not None:
        require(by_path == node_verified,'MPI_MAPPING_REPLAY')
    return by_path


def production_integrity(review,before,rank_images,launcher):
    """Node-side postcheck for a subsequent production release. No launch or success authority."""
    require(review['integrity_model'] == 'numeric_owner_v2' and review['candidate_sha256'] == site.CANDIDATE
            and {site.MPI,site.VASP} <= set(before) and launcher['exe'] == site.ORTERUN and
            len(rank_images) == 32 and {row['rank'] for row in rank_images} == set(range(32))
            and len({row['pid'] for row in rank_images}) == 32 and
            all(row['exe'] == site.VASP and row['start_ticks'] > 0 for row in rank_images),
            'MPI_PRODUCTION_SCOPE')
    require(before == measure(review['runtime_files'],node_ownership=True),'MPI_RUNTIME_CHANGED')
    for role,target in ((site.MPI,site.ORTERUN),(site.VASP,site.VASP)):
        require(before[role]['sha256'] == review['rank_map_pins'][target] == site.SITE_HASH[target]
                and review['closures'][role],'MPI_PRODUCTION_PINS')
    verify_loaded([launcher,*rank_images],review,production=True)
    return dict(integrity='OBSERVED_AT_SAMPLES',risk=site.numeric_owner(before[site.VASP]['components'],node=True),**site.STRICT)
