"""Simulated node134 filesystem and loader responses. No MPI or scheduler calls."""
import json
from pathlib import Path
import stat
import time
from types import SimpleNamespace

import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256


@pytest.fixture
def node(monkeypatch,tmp_path):
    monkeypatch.syspath_prepend(str(Path('tools/boundary').resolve()))
    import mpi_node_runtime as runtime

    site = runtime.site
    monkeypatch.setattr(site,'MPI_RPATH_OBJECTS',frozenset())
    libc = '/lib64/libc-2.12.so'
    libnsl = '/lib64/libnsl-2.12.so'
    mpi = site.MPI_LIB+'/libmpi.so.12.0.7'
    bash = '/bin/bash'
    witness = '/private/bin/mpi-witness'
    master_hash = '1'*64
    node_hashes = {bash:'2'*64,libc:'3'*64,libnsl:'4'*64,runtime.LOADER_PATH:'5'*64,
                   mpi:'6'*64,site.ORTERUN:site.SITE_HASH[site.ORTERUN]}
    aliases = {bash:bash,libc:libc,libnsl:libnsl,runtime.LOADER_PATH:runtime.LOADER_PATH,
               mpi:mpi,site.MPI:site.ORTERUN}
    def snapshot(operand):
        path = aliases[operand]
        component = dict(path=path,uid=0,gid=0,kind=stat.S_IFREG,mode=0o755,effective_writable=False,
                         device=9,inode=list(aliases).index(operand)+1)
        return dict(path=path,components=[component],sha256=node_hashes[path])
    master = {name:runtime.integrity.portable(snapshot(name)) for name in aliases}
    for record in master.values():
        if runtime.system_path(record['path']):
            record['sha256'] = master_hash
    pins = {row['path']:row['sha256'] for row in master.values()}
    dependencies = {'libc.so.6':libc,'libnsl.so.1':libnsl,'libmpi.so.12':mpi}
    admitted = {name:dict(path=path,sha256=pins[path]) for name,path in dependencies.items()}
    bash_pin = dict(path=bash,sha256=node_hashes[bash])
    loader_pin = dict(path=runtime.LOADER_PATH,sha256=node_hashes[runtime.LOADER_PATH])
    bash_closure = {'libc.so.6':dict(path=libc,sha256=node_hashes[libc])}
    cache_sha = '7'*64
    archive = tmp_path/runtime.ARCHIVE_RELATIVE
    archive.parent.mkdir(parents=True)
    policy = dict(shell=bash_pin,loader=loader_pin,dependencies={'shell':bash_closure},
                  bootstrap_files=[dict(path=runtime.CACHE,sha256=cache_sha)])
    archive.write_bytes(canonical(policy))
    monkeypatch.setattr(runtime,'HISTORY_SHA256',sha256(canonical(policy)))
    candidate = tmp_path/'review/candidate.json'
    release = dict(runtime_files=master,rank_map_pins=pins,component_closure=admitted,bash_closure=bash_closure,
                   closures={site.MPI:admitted},witness_closure=admitted,witness_elf={'needed':['libmpi.so.12']},
                   witness=dict(path=witness,sha256='8'*64),candidate=str(candidate),
                   runtime=dict(shell=bash_pin,loader=loader_pin),node_cache_sha256=cache_sha,
                   mca_inventory={'builtin':{'libmpi':admitted['libmpi.so.12']}})
    release['node_history'] = runtime.history_source(candidate)
    needed = {bash:['libc.so.6'],libc:[runtime.LOADER_ALIAS],libnsl:['libc.so.6'],
              runtime.LOADER_PATH:[],mpi:['libnsl.so.1'],site.ORTERUN:['libmpi.so.12']}
    monkeypatch.setattr(runtime.integrity,'snapshot',snapshot)
    monkeypatch.setattr(runtime.integrity,'verify_witness',lambda _:None)
    monkeypatch.setattr(runtime.integrity,'verify_components',lambda _:release['mca_inventory'])
    monkeypatch.setattr(runtime,'verify_loader_cache',lambda _:None)
    monkeypatch.setattr(runtime.boundary,'verify_pin',lambda pin:Path(pin['path']))
    monkeypatch.setattr(runtime.boundary,'protected_target',lambda path:
                        Path(runtime.LOADER_PATH) if str(path).endswith(runtime.LOADER_ALIAS) else tmp_path)
    monkeypatch.setattr(runtime,'sample_system_elf',lambda path,pin,names:
                        dict(needed=needed[path],identity={'type':3,'soname':None}))
    monkeypatch.setattr(runtime,'sample_fixed_elf',lambda operand,pin:needed[pin['path']])
    def scan(manifests,*,scope,on_error=None):
        approved = manifests['approved']
        listing = ''.join(f'{name} (libc6,x86-64) => {pin["path"]}\n' for name,pin in approved.items())
        cache = site.relevant_cache_entries(listing,approved)
        candidates = []
        for entry in cache:
            name = entry['name']
            path = entry['spelling']
            row = dict(path=path,uid=0,gid=0,mode=0o755,kind=stat.S_IFREG,effective_writable=False)
            candidates.append(dict(name=name,spelling=path,canonical=path,sources=['cache'],components=[row],
                                   status='PINNED',pin=approved[name]))
        directories = site.search_directories(scope)
        return dict(scope=scope,directories=directories,present=[],candidates=candidates,cache=cache,
                    cache_listing=listing,cache_listing_sha256=sha256(listing.encode()),
                    rtkaio=site.rtkaio_observation(directories,cache,candidates))
    monkeypatch.setattr(site,'search_inventory',scan)
    probes = []
    def probe(target,library_path,expected,deadline,report,search):
        probes.append(target)
        listing = ''.join(f'{name} => {pin["path"]} (0x1)\n' for name,pin in expected.items())
        listing += f'{runtime.LOADER_PATH} (0x2)\n'
        trace = ''.join(f'123: trying file={pin["path"]}\n' for pin in expected.values())
        report.update(argv=[runtime.LOADER_PATH,'--list',target],library_path=library_path,returncode=0,
                      stdout=listing,stderr=trace,selected={k:dict(operand=v['path'],**v) for k,v in expected.items()})
        runtime.verify_probe(report,expected,target,library_path,search)
        report['verified'] = True
    monkeypatch.setattr(runtime,'probe_loader',probe)
    scope = dict(job='40021',host='node134')
    return SimpleNamespace(runtime=runtime,release=release,scope=scope,probes=probes,
                           node_hashes=node_hashes,libc=libc,libnsl=libnsl,bash=bash,needed=needed)


def test_node_preflight_preserves_history_and_uses_first_observations(node,monkeypatch):
    report = dict(issues=[])
    runtime = node.runtime
    view = runtime.preflight(node.release,node.scope,time.monotonic()+20,report,lambda:None)
    assert node.release['runtime_files'][node.libc]['sha256'] != node.node_hashes[node.libc]
    assert report['classes'][node.bash] == report['classes'][node.libc] == 'historical_node'
    assert report['classes'][node.libnsl] == 'first_node_observation'
    assert report['classes'][runtime.site.MPI] == 'fixed_artifact'
    assert view['rank_map_pins'][node.libnsl] == node.node_hashes[node.libnsl]
    assert view['witness_closure']['libc.so.6']['sha256'] == node.node_hashes[node.libc]
    assert set(report['startup']['bash']['selected']) == {'libc.so.6'}
    assert set(report['potential_dependencies']) == {'libc.so.6','libmpi.so.12','libnsl.so.1'}
    assert len(node.probes) == 3
    offline = json.loads(canonical(report))
    monkeypatch.setattr(runtime.boundary,'protected_target',lambda path:pytest.fail('node path checked on master'))
    assert runtime.replay(node.release,offline,node.scope) == view
    raw = (f'100-200 r-xp 00000000 01:02 655 {view["witness"]["path"]}\n'
           f'200-300 r-xp 00000000 08:14 812 {node.libc}\n'
           f'300-400 r-xp 00000000 01:09 813 {node.libnsl}\n'
           f'400-500 r-xp 00000000 01:09 814 {view["witness_closure"]["libmpi.so.12"]["path"]}\n')
    observed = {line.split()[-1]:dict(identity=[int(line.split()[3].split(':')[0],16),
                                              int(line.split()[3].split(':')[1],16),int(line.split()[4])],
                                      sha256=view['rank_map_pins'].get(line.split()[-1],view['witness']['sha256']))
                for line in raw.splitlines()}
    runtime.integrity.verify_loaded([dict(exe=view['witness']['path'],maps=raw)],view,node_verified=observed)
    observed[node.libnsl]['sha256'] = node.release['rank_map_pins'][node.libnsl]
    with pytest.raises(InputError,match='MPI_MAPPING_REPLAY'):
        runtime.integrity.verify_loaded([dict(exe=view['witness']['path'],maps=raw)],view,node_verified=observed)


def test_node_preflight_reports_independent_failures_and_skips_loader(node,monkeypatch):
    node.node_hashes[node.bash] = node.node_hashes[node.libc] = '1'*64
    node.needed[node.libnsl] = ['libunexpected.so.44']
    snapshot = node.runtime.integrity.snapshot
    def unsafe_snapshot(operand):
        rec = snapshot(operand)
        if operand == node.libnsl:
            rec['components'][-1]['mode'] = 0o777
        return rec
    monkeypatch.setattr(node.runtime.integrity,'snapshot',unsafe_snapshot)
    report = dict(issues=[])
    with pytest.raises(InputError,match='MPI_NODE_PREFLIGHT'):
        node.runtime.preflight(node.release,node.scope,time.monotonic()+20,report,lambda:None)
    assert {i['check'] for i in report['issues'] if i['code'] == 'MPI_NODE_HISTORICAL_CHANGED'} == {node.bash,node.libc}
    assert any(i['check'] == node.libnsl and i['code'] == 'OPEN_D_SITE_MODE' for i in report['issues'])
    assert any(i['code'] == 'MPI_NODE_NEEDED' and 'libunexpected.so.44' in i['issue'] for i in report['issues'])
    assert not node.probes and report['loader_probes'] == 'BLOCKED_BY_PREFLIGHT_DISCREPANCIES'


@pytest.mark.parametrize('fault,code',[('soname','MPI_NODE_SONAME'),('class','MPI_NODE_TRUST_CLASS'),
                                      ('hash','MPI_NODE_HISTORICAL_CHANGED'),('type','MPI_NODE_ELF_TYPE')])
def test_replay_system_graph_identity(node,fault,code):
    report = dict(issues=[])
    node.runtime.preflight(node.release,node.scope,time.monotonic()+20,report,lambda:None)
    if fault=='class':
        report['classes'][node.libc]='first_node_observation'
    elif fault=='hash':
        report['runtime_files'][node.libc]['sha256']=node.release['rank_map_pins'][node.libc]
    else:
        report['system_elf'][node.libc]['identity'][fault]=2 if fault=='type' else 'libunexpected.so'
    with pytest.raises(InputError,match=code):
        node.runtime.replay(node.release,report,node.scope)


def test_loader_probe_rejects_unapproved_dependency(node):
    report = dict(issues=[])
    node.runtime.preflight(node.release,node.scope,time.monotonic()+20,report,lambda:None)
    report['startup']['bash']['stdout'] = report['startup']['bash']['stdout'].replace('libc.so.6','libxxx.so.6')
    with pytest.raises(InputError,match='MPI_NODE_LOADER_SET'):
        node.runtime.replay(node.release,report,node.scope)


def test_loader_rejects_same_soname_from_outside_recorded_search(node):
    report = dict(issues=[])
    node.runtime.preflight(node.release,node.scope,time.monotonic()+20,report,lambda:None)
    probe = report['startup']['bash']
    probe['stderr'] = probe['stderr'].replace(node.libc,'/usr/lib64/Amanda/libc.so.6')
    with pytest.raises(InputError,match='MPI_NODE_LOADER_SEARCH'):
        node.runtime.replay(node.release,report,node.scope)
    probe['stderr'] = probe['stderr'].replace('/usr/lib64/Amanda/libc.so.6',node.libc)
    probe['stdout'] = probe['stdout'].replace(node.libc,'/lib64/rtkaio/libc.so.6')
    with pytest.raises(InputError,match='MPI_NODE_LOADER_RESOLUTION'):
        node.runtime.replay(node.release,report,node.scope)


def test_rank_loader_paths_and_archive_replay_are_distinct(node):
    runtime = node.runtime
    site = runtime.site
    report = dict(issues=[])
    view = runtime.preflight(node.release,node.scope,time.monotonic()+20,report,lambda:None)
    witness = report['startup']['witness']
    assert witness['library_path'] == ':'.join([site.MPI_LIB,site.MPI_LIB,site.INTEL,site.MKL,site.INTEL])
    assert report['candidate_search']['scope']['library_paths'] == site.role_paths()
    assert site.MPI_LIB in report['candidate_search']['directories']
    assert witness['selected']['libmpi.so.12']['path'] == site.MPI_LIB+'/libmpi.so.12.0.7'
    assert runtime.replay(node.release,report,node.scope) == view
    witness['selected']['libmpi.so.12']['sha256'] = '0'*64
    with pytest.raises(InputError,match='MPI_NODE_LOADER_RESOLUTION'):
        runtime.replay(node.release,report,node.scope)
    witness['selected']['libmpi.so.12']['sha256'] = view['witness_closure']['libmpi.so.12']['sha256']
    witness['library_path'] = site.role_paths()['launcher']
    with pytest.raises(InputError,match='MPI_NODE_LOADER_PROBE'):
        runtime.replay(node.release,report,node.scope)
    node.release['version'] = 5
    node.scope['job'] = '40050'
    report['release_sha256'] = sha256(canonical(node.release))
    report['candidate_search']['scope']['library_paths']['witness'] = witness['library_path']
    assert runtime.replay(node.release,report,node.scope,archived=True)['rank_map_pins'] == view['rank_map_pins']
    with pytest.raises(InputError,match='OPEN_D_SEARCH_REPLAY'):
        runtime.replay(node.release,report,node.scope)
    with pytest.raises(InputError,match='MPI_ARCHIVE_SCOPE'):
        runtime.replay(node.release,report,dict(job='40051'),archived=True)


def test_successor_requires_the_same_node_pins(node):
    runtime = node.runtime
    report = dict(issues=[])
    view = runtime.preflight(node.release,node.scope,time.monotonic()+20,report,lambda:None)
    node.release.update(version=6,role_paths=runtime.site.role_paths(),
                        prior_failure=dict(job='40050',node_pins_sha256=sha256(canonical(view['rank_map_pins']))))
    runtime.preflight(node.release,node.scope,time.monotonic()+20,dict(issues=[]),lambda:None)
    node.node_hashes[node.libnsl] = 'a'*64
    failed = dict(issues=[])
    with pytest.raises(InputError,match='MPI_NODE_PREFLIGHT'):
        runtime.preflight(node.release,node.scope,time.monotonic()+20,failed,lambda:None)
    assert 'MPI_PRIOR_NODE_PINS' in {issue['code'] for issue in failed['issues']}


def test_production_preflight_and_replay_use_actual_vasp_node(node,monkeypatch):
    n = node.runtime
    site = n.site
    r = node.release
    old = n.preflight(r,node.scope,time.monotonic()+20,dict(issues=[]),lambda:None)
    r.update(version=7,execution_scope='production',role_paths=site.role_paths(),
             accepted_node_pins=old['rank_map_pins'])
    def vasp(uid):
        rows = [dict(uid=uid,gid=100,kind=stat.S_IFDIR,mode=0o755,effective_writable=False,path=path)
                for path in site.INSTALLER_DIRS]
        rows.append(dict(uid=0,gid=0,kind=stat.S_IFREG,mode=0o755,effective_writable=False,path=site.VASP))
        return dict(path=site.VASP,components=rows,sha256=site.SITE_HASH[site.VASP])
    r['runtime_files'][site.VASP] = vasp(521)
    r['closures'][site.VASP] = dict(r['witness_closure'])
    snapshot = n.integrity.snapshot
    def measure(operand,*,node_ownership=False):
        if operand == site.VASP:
            assert node_ownership
            return vasp(822)
        return snapshot(operand)
    monkeypatch.setattr(n.integrity,'snapshot',measure)
    monkeypatch.setattr(n.integrity,'verify_witness',lambda _:pytest.fail('production ran witness check'))
    node.needed[site.VASP] = ['libmpi.so.12']
    report = dict(issues=[])
    view = n.preflight(r,node.scope,time.monotonic()+20,report,lambda:None)
    assert set(report['startup']) == {'bash','launcher','vasp'}
    assert report['startup']['vasp']['library_path'] == site.role_paths()['witness']
    assert view['runtime_files'][site.VASP]['components'][0]['uid'] == 822
    assert view['closures'][site.VASP]['libc.so.6']['sha256'] == node.node_hashes[node.libc]
    assert n.replay(r,report,node.scope) == view
    report['startup']['vasp']['library_path'] = site.role_paths()['launcher']
    with pytest.raises(InputError,match='MPI_NODE_LOADER_PROBE'):
        n.replay(r,report,node.scope)
