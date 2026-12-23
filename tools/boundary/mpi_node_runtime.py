"""Acquire node134 runtime pins inside the MPI-only rehearsal allocation."""
from pathlib import Path
import re
import stat
import subprocess
import time

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import boundary

import mpi_integrity as integrity
import open_d_site as site


HISTORY_SHA256 = 'ac6d888d654b96b609cbf6ea535fd3955187413a62e8f1c1d970c06ac95aa242'
ARCHIVE_RELATIVE = 'node-field/handoff-node134-direct-wait-after-39677/recovery-policy.json'
SYSTEM_DIRS = ('/lib64', '/usr/lib64')
COLLECT_ERRORS = (InputError, OSError, KeyError, ValueError, subprocess.SubprocessError)
LOADER_ALIAS = 'ld-linux-x86-64.so.2'
LOADER_PATH = '/lib64/ld-2.12.so'
CACHE = '/etc/ld.so.cache'


def history_source(candidate):
    return dict(path=str(Path(candidate).parent.parent/ARCHIVE_RELATIVE),sha256=HISTORY_SHA256)


def historical_pins(release):
    source = history_source(release['candidate'])
    require(release['node_history'] == source,'MPI_NODE_HISTORY')
    policy = loads(site.checked_bytes(source['path'],source['sha256']))
    pins = {}
    for pin in [*policy['bootstrap_files'], policy['shell'], policy['loader'],
                *policy['dependencies']['shell'].values()]:
        path,digest = pin['path'],pin['sha256']
        require(Path(path).is_absolute() and '..' not in Path(path).parts
                and re.fullmatch('[0-9a-f]{64}',digest) and pins.setdefault(path,digest) == digest,
                'MPI_NODE_HISTORY_CONFLICT',path)
    require(policy['dependencies']['shell'] == release['bash_closure'] and
            policy['shell'] == release['runtime']['shell'] and policy['loader'] == release['runtime']['loader'] and
            policy['loader']['path'] == LOADER_PATH and pins[CACHE] == release['node_cache_sha256'],
            'MPI_NODE_HISTORY_BINDING')
    return pins


def system_path(path):
    path = Path(path)
    return '..' not in path.parts and (str(path) == '/bin/bash' or
            any(path != Path(root) and path.is_relative_to(root) for root in SYSTEM_DIRS))


def pin_for_observation(operand, master, actual, historical):
    path = actual['path']
    require(path == master['path'] and actual['components'][-1]['path'] == path,'MPI_NODE_CANONICAL',
            f'{operand} expected={master["path"]} observed={path}')
    if operand == site.VASP:
        site.numeric_owner(actual['components'],node=True)
        require(path == site.VASP and actual['sha256'] == site.SITE_HASH[path] == master['sha256']
                and actual['components'][-1]['mode'] == 0o755 and actual['components'][-1]['gid'] == 0
                and actual['components'][-1]['kind'] == stat.S_IFREG,'MPI_VASP_IDENTITY')
        return 'fixed_artifact'
    if not system_path(path):
        require(integrity.portable(actual) == master,'MPI_FIXED_RUNTIME_CHANGED',operand)
        if path in historical:
            require(actual['sha256'] == historical[path],'MPI_NODE_HISTORY_CONFLICT',path)
        return 'fixed_artifact'
    site.ownership(actual['components'],operand,None)
    require(actual['components'][-1]['kind'] == stat.S_IFREG,'MPI_NODE_SYSTEM_FILE',path)
    if path in historical:
        require(actual['sha256'] == historical[path],'MPI_NODE_HISTORICAL_CHANGED',
                f'{path} expected={historical[path]} observed={actual["sha256"]}')
        return 'historical_node'
    return 'first_node_observation'


def node_view(release, observed, classes, historical):
    """Build the only executable map and dependency pins used after preflight."""
    files = release['runtime_files']
    require(files.keys() == observed.keys() == classes.keys(),'MPI_NODE_INVENTORY_SET')
    by_path = {}
    for operand,actual in observed.items():
        require(classes[operand] == pin_for_observation(operand,files[operand],actual,historical),
                'MPI_NODE_TRUST_CLASS',operand)
        pin = dict(path=actual['path'],sha256=actual['sha256'])
        require(by_path.setdefault(pin['path'],pin) == pin,'MPI_NODE_ALIAS_CONFLICT',operand)

    def rebind(pins):
        return {name:by_path[pin['path']] for name,pin in pins.items()}

    result = dict(release,runtime_files={k:integrity.portable(v) for k,v in observed.items()},
                  rank_map_pins={path:pin['sha256'] for path,pin in by_path.items()},
                  component_closure=rebind(release['component_closure']),
                  closures={role:rebind(pins) for role,pins in release['closures'].items()},
                  witness_closure=rebind(release['witness_closure']),bash_closure=rebind(release['bash_closure']))
    require(result['bash_closure'] == release['bash_closure'],'MPI_NODE_HISTORY_BINDING')
    if production(release):
        require(release['version'] in (7,8,9) and release['role_paths'] == site.role_paths()
                and release['accepted_node_pins'] and all(result['rank_map_pins'].get(k) == v
                for k,v in release['accepted_node_pins'].items()),'PILOT_NODE_PINS')
    if release.get('version') in (8,9):
        require(production(release) and sha256(canonical(result['rank_map_pins'])) ==
                release['predecessor_node_pins_sha256'],'PILOT_RETRY_NODE_PINS')
    if release.get('version') == 6:
        require(release['role_paths'] == site.role_paths(),'MPI_ROLE_POLICY')
        if release.get('prior_failure',{}).get('job') == '40050':
            require(sha256(canonical(result['rank_map_pins'])) == release['prior_failure']['node_pins_sha256'],
                    'MPI_PRIOR_NODE_PINS')
    integrity.verify_search_pins(result)
    return result


def verify_loader_cache(release):
    path,rows = site.chain(CACHE)
    site.ownership(rows,CACHE,None)
    require(path == CACHE and rows[-1]['kind'] == stat.S_IFREG,'MPI_NODE_PROTECTED_PATH',CACHE)
    boundary.verify_pin(dict(path=CACHE,sha256=release['node_cache_sha256']))


def sample_fixed_elf(operand, pin):
    if operand == site.VASP:
        obj = site.sample_elf(operand,node_ownership=True)
        require(obj['canonical'] == site.VASP and obj['sha256'] == pin['sha256'],'MPI_VASP_IDENTITY')
    else:
        obj = site.pinned_dependency(operand,pin)
    return obj['elf']['needed']


def sample_system_elf(path, pin, names):
    obj = site.sample_elf(path,identity=True)
    require(obj['canonical'] == path and obj['sha256'] == pin['sha256'],'MPI_NODE_SYSTEM_PIN',path)
    interpreters = obj['elf']['interpreters']
    require(interpreters == ['/lib64/'+LOADER_ALIAS] or (path != '/bin/bash' and interpreters == []),
            'MPI_NODE_ELF_TYPE',path)
    verify_system_identity(path,obj['elf_identity'],names)
    return dict(identity=obj['elf_identity'],needed=obj['elf']['needed'])


def verify_system_identity(path, identity, names):
    if path == '/bin/bash':
        require(identity['type'] in (2,3) and identity['soname'] is None,'MPI_NODE_ELF_TYPE',path)
    else:
        require(identity['type'] == 3,'MPI_NODE_ELF_TYPE',path)
        require(identity['soname'] is None or identity['soname'] in names,'MPI_NODE_SONAME',
                f'{path} expected={sorted(names)} observed={identity["soname"]}')


def closure(needed, edges, admitted):
    """Walk the node ELF graph under the name-to-canonical-path policy."""
    todo = list(needed)
    selected = {}
    while todo:
        name = todo.pop()
        if name == LOADER_ALIAS or name in selected:
            continue
        require(name in admitted and admitted[name]['path'] in edges,'MPI_NODE_NEEDED',name)
        selected[name] = admitted[name]
        todo.extend(edges[selected[name]['path']])
    return selected


def loader_specs(view, edges, roots):
    # Master inventory authorizes identities. The node graph determines which
    # of those identities are startup dependencies of each particular image.
    admitted = approved_dependencies(view)
    return {name:closure(needed,edges,admitted) for name,needed in roots.items()}


def approved_dependencies(view):
    admitted = dict(view['component_closure'])
    for name,pin in view['bash_closure'].items():
        require(name not in admitted or admitted[name]['path'] == pin['path'],'MPI_NODE_DEPENDENCY_ALIAS',name)
        admitted[name] = pin
    for operand,record in view['runtime_files'].items():
        name = Path(operand).name
        if re.fullmatch(r'libnss_[A-Za-z0-9_]+\.so\.2',name) and system_path(record['path']):
            pin = dict(path=record['path'],sha256=record['sha256'])
            require(admitted.setdefault(name,pin) == pin,'MPI_NODE_DEPENDENCY_ALIAS',name)
    return admitted


def identity_names(release,path):
    names = {Path(path).name}
    for name,pin in approved_dependencies(release).items():
        if pin['path'] == path:
            names.add(name)
    for operand,record in release['runtime_files'].items():
        if record['path'] == path:
            names.add(Path(operand).name)
    if path == LOADER_PATH:
        names.add(LOADER_ALIAS)
    return names


def review_search_scope(release, *, archived=False):
    # The site ELF policy verifies MPI_LIB on orterun, the witness and the
    # five reviewed MPI DSOs. Other permitted ELF files have no embedded path.
    return site.search_scope({name:library_path for name,(_,library_path) in targets(release,archived=archived).items()},
                             [site.MPI_LIB],archived=archived)


def verify_probe(probe, expected, target, library_path, search, *, archived=False):
    require(probe['argv'] == [LOADER_PATH,'--list',target] and probe['library_path'] == library_path and
            probe['returncode'] == 0,'MPI_NODE_LOADER_PROBE',target)
    names,loader = boundary.loader_listing(probe['stdout'].encode('ascii'))
    require(loader in (LOADER_PATH,'/lib64/'+LOADER_ALIAS) and
            names.keys() == expected.keys() == probe['selected'].keys(),'MPI_NODE_LOADER_SET',target)
    embedded = [] if target == '/bin/bash' else search['scope']['embedded']
    role = 'bash' if target == '/bin/bash' else 'launcher' if target == site.MPI else 'vasp' if target == site.VASP else 'witness'
    scope = site.search_scope({role:library_path},embedded,archived=archived)
    directories = set(site.search_directories(scope,archived=archived))
    cache = {entry['spelling'] for entry in search['cache']}
    candidates = {(row['name'],row['spelling']):row for row in search['candidates']}
    candidate_names = {Path(value).name for value in cache} | expected.keys()
    attempted = set()
    for line in probe['stderr'].splitlines():
        match = re.fullmatch(r'\s*[0-9]+:\s*(.*?)\s*',line)
        require(match,'MPI_NODE_LOADER_TRACE',line)
        message = match[1]
        if message.startswith('trying file='):
            path = Path(message.removeprefix('trying file='))
            require(path.is_absolute() and '..' not in path.parts and
                    (str(path.parent) in directories or str(path) in cache) and
                    path.name in candidate_names,
                    'MPI_NODE_LOADER_SEARCH',str(path))
            attempted.add(str(path))
        elif message.startswith('search path='):
            paths,separator,origin = message.removeprefix('search path=').partition('(')
            require(separator and origin.endswith(')') and
                    all(str(Path(path)) in directories for path in paths.strip().split(':') if path),
                    'MPI_NODE_LOADER_SEARCH',message)
        else:
            require(not message or message == 'search cache=/etc/ld.so.cache' or
                    re.fullmatch(r'find library=\S+ \[0\]; searching',message),
                    'MPI_NODE_LOADER_TRACE',message)
    for name,operand in names.items():
        candidate = candidates.get((name,str(Path(operand))))
        require(probe['selected'][name] == dict(operand=operand,**expected[name]) and
                candidate and candidate['status'] == 'PINNED' and candidate['pin'] == expected[name]
                and str(Path(operand)) in attempted,'MPI_NODE_LOADER_RESOLUTION',name)


def rtkaio_selection(search,startup):
    selected = []
    for name,probe in sorted(startup.items()):
        row = probe.get('selected',{}).get('librt.so.1')
        if row and (site.is_rtkaio(row['operand']) or site.is_rtkaio(row['path'])):
            selected.append(name)
    status = 'SELECTED' if selected else 'NOT_SELECTED_IN_STARTUP'
    if not startup or any(not probe.get('verified') for probe in startup.values()):
        status = 'NOT_FULLY_PROBED' if not selected else 'SELECTED'
    return dict(scope=search['rtkaio']['scope'],status=status,selected_by=selected)


def probe_loader(target, library_path, expected, deadline, probe, search):
    argv = [LOADER_PATH,'--list',target]
    probe.update(argv=argv,library_path=library_path,selected={})
    remaining = deadline-time.monotonic()
    require(remaining > 0,'MPI_PREFLIGHT_TIME')
    try:
        process = subprocess.run(argv,env=dict(LC_ALL='C',LD_LIBRARY_PATH=library_path,LD_DEBUG='libs'),
                                 stdin=subprocess.DEVNULL,cwd='/',capture_output=True,timeout=min(10,remaining))
    except subprocess.TimeoutExpired as exc:
        probe.update(timed_out=True,stdout=exc.stdout.decode('ascii','replace') if exc.stdout else '',
                     stderr=exc.stderr.decode('ascii','replace') if exc.stderr else '')
        raise
    stdout = process.stdout.decode('ascii','replace')
    probe.update(returncode=process.returncode,stdout=stdout,stderr=process.stderr.decode('ascii','replace'))
    require(process.returncode == 0,'MPI_NODE_LOADER_PROBE',target)
    names,interp = boundary.loader_listing(process.stdout)
    require(interp and boundary.protected_target(interp) == Path(LOADER_PATH) and
            names.keys() == expected.keys(),'MPI_NODE_LOADER_SET',
            f'{target} missing={sorted(expected.keys()-names.keys())} unexpected={sorted(names.keys()-expected.keys())}')
    for name,operand in names.items():
        pin = expected[name]
        canonical_path,rows = site.chain(operand)
        site.ownership(rows,operand,None)
        require(canonical_path == pin['path'],'MPI_NODE_LOADER_RESOLUTION',f'{name} {operand} -> {canonical_path}')
        boundary.verify_pin(pin)
        probe['selected'][name] = dict(operand=operand,**pin)
    verify_probe(probe,expected,target,library_path,search)
    probe['verified'] = True


def production(release):
    return release.get('execution_scope') == 'production'


def loader_roots(release,edges):
    roots = dict(bash=edges['/bin/bash'],launcher=edges[site.ORTERUN])
    if production(release):
        roots['vasp'] = edges[site.VASP]
    else:
        roots['witness'] = release['witness_elf']['needed']
    return roots


def apply_specs(view,specs):
    view['closures'][site.MPI] = specs['launcher']
    if production(view):
        require(specs['vasp'] == view['closures'][site.VASP] and
                specs['vasp'].get('libmpi.so.12',{}).get('path') == site.MPI_LIB+'/libmpi.so.12.0.7',
                'PILOT_VASP_CLOSURE')
    else:
        view['witness_closure'] = specs['witness']
    return view


def targets(release, *, archived=False):
    paths = site.role_paths(archived=archived)
    if production(release):
        return dict(bash=('/bin/bash',paths['bash']),vasp=(site.VASP,paths['witness']),
                    launcher=(site.MPI,paths['launcher']))
    return dict(bash=('/bin/bash',paths['bash']),witness=(release['witness']['path'],paths['witness']),
                launcher=(site.MPI,paths['launcher']))


def preflight(release,scope,deadline,report,check_paths):
    """Retain independently checkable discrepancies before any MPI exec."""
    issues = report['issues']
    def problem(check,exc):
        issues.append(dict(check=check,issue=str(exc),code=getattr(exc,'code',type(exc).__name__)))

    def check(label,operation,*args,**kwargs):
        try:
            require(time.monotonic() < deadline,'MPI_PREFLIGHT_TIME')
            return operation(*args,**kwargs)
        except COLLECT_ERRORS as exc:
            problem(label,exc)
            return None

    # The supervisor has already verified node134, the SGE spool and the fence.
    report.update(allocation=scope,host='node134',release_sha256=sha256(canonical(release)),
                  history=release['node_history'],runtime_files={},classes={},needed_by_path={},system_elf={},startup={},
                  candidate_search=None,mca=None,
                  first_observation_provenance='Protected files measured on this execution node in this allocation')
    observed,classes,edges = (report[key] for key in ('runtime_files','classes','needed_by_path'))
    historical = check('archive',historical_pins,release)
    check('MCA user paths',check_paths)
    if not production(release):
        check('witness',integrity.verify_witness,release)
    for pin in (release['runtime']['loader'],release['runtime']['shell']):
        check(pin['path'],boundary.verify_pin,pin)
    check(CACHE,verify_loader_cache,release)
    for path in ['/lib64/'+LOADER_ALIAS,*site.library_environment(site.INTEL)['components'],site.MPI_LIB]:
        def protected(operand):
            target = boundary.protected_target(operand)
            require(target == Path(LOADER_PATH) if operand.endswith('/'+LOADER_ALIAS) else target.is_dir(),
                    'MPI_NODE_PROTECTED_PATH',operand)
        check(path,protected,path)
    for operand,master in release['runtime_files'].items():
        record = check(operand,integrity.snapshot,operand,**({'node_ownership':True} if operand == site.VASP else {}))
        if record is None:
            continue
        observed[operand] = record
        if historical is not None:
            classification = check(operand,pin_for_observation,operand,master,record,historical)
            if classification is not None:
                classes[operand] = classification
        path = record['path']
        if system_path(path) and path not in edges:
            names = check(path,identity_names,release,path)
            sample = check(path,sample_system_elf,path,dict(path=path,sha256=record['sha256']),names) if names else None
            if sample is not None:
                report['system_elf'][path] = sample
                edges[path] = sample['needed']
        elif not system_path(path) and path not in edges and operand in classes:
            sample = check(path,sample_fixed_elf,operand,dict(path=path,sha256=record['sha256']))
            if sample is not None:
                edges[path] = sample
    view = check('node manifest',node_view,release,observed,classes,historical) if historical is not None else None
    # MCA containers are fixed artifacts and can be checked independently.
    report['mca'] = check('MCA inventory',integrity.verify_components,view if view is not None else release)
    admitted = check('dependency identities',approved_dependencies,view if view is not None else release)
    if admitted is not None:
        for path,needed in edges.items():
            check(path,closure,needed,edges,admitted)
        roots = check('roots',loader_roots,release,edges) or {}
        report['roots'] = roots
        specs = {name:check(name,closure,needed,edges,admitted) for name,needed in roots.items()}
    if admitted is not None:
        measured = {obj['path']:obj for obj in observed.values()}
        search_pins = {}
        for name,pin in admitted.items():
            actual = measured.get(pin['path'])
            if actual is not None:
                search_pins[name] = dict(path=pin['path'],sha256=actual['sha256'])
        scope_policy = review_search_scope(release)
        report['candidate_search'] = check('loader search',site.search_inventory,{'approved':search_pins},
                                           scope=scope_policy,on_error=problem)
    if view is not None and admitted is not None:
        report['potential_dependencies'] = admitted
        if specs.get('bash') is not None and specs['bash'] != view['bash_closure']:
            problem('bash',InputError('MPI_NODE_BASH_CLOSURE'))
        if not issues:
            for name,(target,library_path) in targets(release).items():
                probe = report['startup'][name] = {}
                check(name,probe_loader,target,library_path,specs[name],deadline,probe,report['candidate_search'])
    if report['candidate_search'] is not None:
        report['rtkaio_selection'] = rtkaio_selection(report['candidate_search'],report['startup'])
    if not report['startup'] and issues:
        report['loader_probes'] = 'BLOCKED_BY_PREFLIGHT_DISCREPANCIES'
    if not issues and release.get('version')==9:
        report['late_load'] = check('MKL optional inventory',node_kernels,view,edges,deadline)
    require(not issues and view is not None,'MPI_NODE_PREFLIGHT',str(len(issues)))
    return apply_specs(view,specs)


def replay(release,report,scope, *, archived=False):
    if archived:
        require(release['version'] == 5 and scope['job'] == '40050','MPI_ARCHIVE_SCOPE')
    require(not report['issues'] and report['host'] == 'node134' and report['allocation'] == scope and
            report['release_sha256'] == sha256(canonical(release)) and
            report['history'] == release['node_history'],'MPI_NODE_PREFLIGHT_REPLAY')
    view = node_view(release,report['runtime_files'],report['classes'],historical_pins(release))
    require(report['mca'] == release['mca_inventory'] and report['candidate_search']
            and report['potential_dependencies'] == approved_dependencies(view),'MPI_NODE_PREFLIGHT_REPLAY')
    edges = report['needed_by_path']
    require(edges.keys() == view['rank_map_pins'].keys() and
            report['system_elf'].keys() == {path for path in edges if system_path(path)} and
            all(obj['needed'] == edges[path] for path,obj in report['system_elf'].items()),
            'MPI_NODE_PREFLIGHT_REPLAY')
    for path,obj in report['system_elf'].items():
        verify_system_identity(path,obj['identity'],identity_names(view,path))
    for needed in edges.values():
        closure(needed,edges,report['potential_dependencies'])
    if release.get('version')==9:
        verify_kernels(view,report['late_load'],edges)
    roots = loader_roots(release,edges)
    specs = loader_specs(view,edges,roots)
    require(specs['bash'] == view['bash_closure'] and roots == report['roots'],'MPI_NODE_PREFLIGHT_REPLAY')
    search = report['candidate_search']
    site.verify_search_inventory(search,approved_dependencies(view),review_search_scope(release,archived=archived),archived=archived)
    for name,(target,library_path) in targets(release,archived=archived).items():
        probe = report['startup'][name]
        require(probe.get('verified') is True,'MPI_NODE_LOADER_PROBE',name)
        verify_probe(probe,specs[name],target,library_path,search,archived=archived)
    require(report['rtkaio_selection'] == rtkaio_selection(search,report['startup']),'OPEN_D_SEARCH_REPLAY')
    return apply_specs(view,specs)


# Intel 64 computational and vector math dispatch families. This finite list
# selects candidates for operator review. It confers no map authority by itself.
KERNELS = {
    'libmkl_'+prefix+arch+'.so':dict(family=family,variant=arch)
    for prefix,family,variants in (
        ('','computational',('def','p4n','mc','mc2','mc3','avx','avx2','avx512','avx512_mic')),
        ('vml_','VML',('def','cmpt','p4n','mc','mc2','mc3','avx','avx2','avx512','avx512_mic')))
    for arch in variants
}
AVX2 = 'libmkl_avx2.so'
AVX2_MASTER = '9dd1bbf9f6ab53591531abff16b562ab4a558b0a5332d6c5bb1b86e2685846a1'


def kernel_scope():
    return site.search_scope({'vasp':site.role_paths()['witness']},[site.MPI_LIB])


def kernel_record(name, obj):
    require(name in KERNELS,'PILOT_KERNEL_NAME',name)
    operand = site.MKL+name
    rows = obj['components']
    site.ownership(rows,operand,None)
    elf = obj['elf']
    require(obj['operand'] == obj['canonical'] == rows[-1]['path'] == operand and
            rows[-1]['kind'] == stat.S_IFREG and obj['elf_identity']['type'] == 3
            and obj['elf_identity']['soname'] in (None,name) and not elf['interpreters']
            and not elf['search'] and re.fullmatch('[0-9a-f]{64}',obj['sha256']),
            'PILOT_KERNEL_IDENTITY',operand)
    if name == AVX2:
        require(obj['sha256'] == AVX2_MASTER and rows[-1]['gid'] == 0 and rows[-1]['mode'] == 0o755
                and obj['size_bytes']==26377475 and elf['needed'] == ['libdl.so.2'],'PILOT_AVX2_CHANGED',operand)
    return dict(obj,components=site.portable_components(rows),role='vasp',architecture='ELF64-x86_64',
                applicability='optional CPU dispatch, selection unverified',**KERNELS[name])


def kernel_pins(files):
    return {name:dict(path=obj['canonical'],sha256=obj['sha256']) for name,obj in files.items()}


def kernel_search(files, search):
    rows = site.verify_search_inventory(search,kernel_pins(files),kernel_scope())
    aliases = []
    for name in files:
        require((name,site.MKL+name) in rows and rows[name,site.MKL+name]['status']=='PINNED',
                'PILOT_KERNEL_SEARCH',name)
    for (name,spelling),row in sorted(rows.items()):
        require(row['status']=='PINNED','PILOT_KERNEL_SEARCH',spelling)
        aliases.append(row)
    return aliases


def kernel_snapshot(names, deadline):
    measured = {}
    for name in sorted(names):
        require(time.monotonic() < deadline,'MPI_PREFLIGHT_TIME')
        obj = site.sample_elf(site.MKL+name,identity=True)
        obj['size_bytes'] = Path(obj['canonical']).stat().st_size
        kernel_record(name,obj)
        measured[name] = obj
    return measured


def propose_kernels(view, report, *, predecessor_sha256, report_sha256):
    """Combine live shared artifacts with the replayed Job 40058 node graph."""
    edges = report['needed_by_path']
    admitted = approved_dependencies(view)
    libc = view['bash_closure']['libc.so.6']
    libc_classes = {name:report['classes'][name] for name,obj in report['runtime_files'].items()
                    if obj['path']==libc['path']}
    require(set(libc_classes.values())=={'historical_node'} and libc == admitted['libc.so.6'] and libc['path']=='/lib64/libc-2.12.so'
            and libc['sha256']==view['rank_map_pins'][libc['path']]
            and libc['path'] in report['system_elf'] and report['host']=='node134'
            and report['allocation']['job']=='40058','PILOT_KERNEL_HISTORY')
    provenance = dict(job='40058',host=report['host'],predecessor_sha256=predecessor_sha256,
                      report_sha256=report_sha256,release_sha256=report['release_sha256'],
                      history=view['node_history'],libc=libc,libc_classes=libc_classes,
                      libc_elf=report['system_elf'][libc['path']],node_cache_sha256=view['node_cache_sha256'],
                      node_pins_sha256=sha256(canonical(view['rank_map_pins'])),
                      graph_sha256=sha256(canonical(edges)))
    found = sorted(p.name for p in Path(site.MKL).iterdir()
                   if p.name.startswith('libmkl') and '.so' in p.name)
    require(AVX2 in found,'PILOT_AVX2_MISSING')
    objects = kernel_snapshot(KERNELS.keys() & set(found),time.monotonic()+180)
    files = {k:kernel_record(k,v) for k,v in objects.items()}
    require(not {v['canonical'] for v in files.values()} & view['rank_map_pins'].keys(),
            'PILOT_KERNEL_STARTUP_OVERLAP')
    # Resolve only through replayed, admitted SONAMEs. Reopen shared objects
    # on the master, never the node's /lib64 or /usr/lib64 operands.
    dependencies = {k:closure(v['elf']['needed'],edges,admitted) for k,v in files.items()}
    checked = set()
    for manifest in dependencies.values():
        for pin in manifest.values():
            path = pin['path']
            require(view['rank_map_pins'][path]==pin['sha256'],'PILOT_KERNEL_DEPENDENCY',path)
            if not system_path(path) and path not in checked:
                obj = site.pinned_dependency(path,pin)
                require(obj['elf']['needed']==edges[path],'PILOT_KERNEL_DEPENDENCY',path)
                checked.add(path)
    search = site.search_inventory({'optional':kernel_pins(files)},scope=kernel_scope())
    aliases = kernel_search(files,search)
    # The v8 search captured the full ldconfig listing, even for names that
    # were not startup dependencies. A cache listing alone cannot admit a file.
    node_cache = site.relevant_cache_entries(report['candidate_search']['cache_listing'],files)
    reviewed = {(row['name'],row['spelling']) for row in aliases}
    require(all((row['name'],row['spelling']) in reviewed for row in node_cache),'PILOT_KERNEL_ALIAS')
    return dict(kind='vasp_mkl_optional_v2',scope='master proposal only',role='vasp',
                files=files,node_closures=dependencies,node_provenance=provenance,aliases=aliases,
                search_scope=search['scope'],master_cache=search['cache'],node_cache=node_cache,
                excluded=sorted(set(found)-files.keys()),
                prior_mapping_identity='UNVERIFIED',node_measurement='REQUIRED')


def verify_kernels(view, report, edges):
    policy = view['late_policy']
    files = policy['files']
    source = policy['node_provenance']
    require(source['host']==report['host']=='node134' and source['job']=='40058'
            and source['history']==view['node_history'] and source['libc']==view['bash_closure']['libc.so.6']
            and source['graph_sha256']==sha256(canonical(edges))
            and source['node_pins_sha256']==sha256(canonical(view['rank_map_pins']))
            and source['node_cache_sha256']==view['node_cache_sha256']
            and source['predecessor_sha256']==view['predecessor_sha256']
            and source['release_sha256']==view['predecessor_release'],'PILOT_KERNEL_NODE_CHANGED')
    require(policy['kind']=='vasp_mkl_optional_v2' and policy['role']=='vasp' and
            AVX2 in files and files.keys() <= KERNELS.keys() and report['host']=='node134'
            and report['files'].keys()==files.keys() and policy['search_scope']==kernel_scope(),
            'PILOT_KERNEL_SCOPE')
    for name,obj in report['files'].items():
        require(kernel_record(name,obj)==files[name] and obj['canonical'] not in view['rank_map_pins'],
                'PILOT_KERNEL_CHANGED',name)
    # Directory aliases are shared. Cache membership is specific to each host.
    cached = {(row['name'],row['spelling']) for row in policy['node_cache']}
    aliases = []
    for row in policy['aliases']:
        sources = ['directory'] if 'directory' in row['sources'] else []
        if (row['name'],row['spelling']) in cached:
            sources.insert(0,'cache')
        if sources:
            aliases.append(dict(row,sources=sources))
    require(kernel_search(files,report['search'])==aliases and
            report['search']['cache']==policy['node_cache'],'PILOT_KERNEL_ALIAS')
    expected = {k:closure(v['elf']['needed'],edges,approved_dependencies(view)) for k,v in files.items()}
    require(expected==report['closures']==policy['node_closures'],'PILOT_KERNEL_CLOSURE')
    view['late_pins'] = {v['canonical']:v['sha256'] for v in files.values()}
    view['late_closures'] = {files[k]['canonical']:pins for k,pins in expected.items()}


def node_kernels(view, edges, deadline):
    names = view['late_policy']['files'].keys()
    require(names <= KERNELS.keys() and AVX2 in names,'PILOT_KERNEL_SCOPE')
    measured = kernel_snapshot(names,deadline)
    search = site.search_inventory({'optional':kernel_pins(measured)},scope=kernel_scope())
    report = dict(host='node134',files=measured,search=search,closures={
        k:closure(v['elf']['needed'],edges,approved_dependencies(view)) for k,v in measured.items()})
    verify_kernels(view,report,edges)
    require(time.monotonic() < deadline,'MPI_PREFLIGHT_TIME')
    return report
