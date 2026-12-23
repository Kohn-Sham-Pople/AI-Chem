"""Synthetic only. No site input, scheduler, MPI or VASP executable."""
from copy import deepcopy
import hashlib
from pathlib import Path
import stat
import time
import tracemalloc
from types import SimpleNamespace

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.paths import inspect
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import field
from ai_chem_input.submission.models import DispatchOutcome
from test_open_d_pilot import outputs, pilot
from test_pilot_review import case
from test_pilot_retry import interrupted, retry_args, write


def test_stream_large_late_fields_and_truncation(pilot,outputs):
    path = outputs.root/'vasprun.xml'
    start,rest = path.read_bytes().split(b'<scstep>')
    block = b'<r>'+b'1.0 '*16380+b'</r>'
    digest = hashlib.sha256()
    with path.open('wb') as out:
        def put(data):
            out.write(data)
            digest.update(data)
        put(start+b'<eigenvalues><array><set>')
        for i in range(4200):
            put(block)
        put(b'</set></array></eigenvalues><scstep>'+rest)
    size = path.stat().st_size
    assert size>256*1024**2
    tracemalloc.start()
    try:
        import pilot_xml
        data = pilot_xml.parse(path)
        assert tracemalloc.get_traced_memory()[1] < 12*1024**2
    finally:
        tracemalloc.stop()
    assert data['pin']==dict(size_bytes=size,sha256=digest.hexdigest())
    assert data['forces']==[['1','0','0'],['0','1','0']] and data['steps'][0]['e_fr_energy']=='-2'
    with path.open('r+b') as stream:
        stream.truncate(size-4)
    with pytest.raises(InputError,match='OPEN_D_XML_MALFORMED'):
        pilot_xml.parse(path)


@pytest.mark.parametrize('fault,code',[
    ('doctype','OPEN_D_XML_DOCTYPE'),('duplicate','PILOT_XML_DUPLICATE'),
    ('empty','PILOT_ENERGY'),('nonfinite','INCAR_NUMBER'),('root','OPEN_D_XML_ROOT'),
    ('depth','PILOT_XML_STRUCTURE'),('token','PILOT_XML_TOKEN'),('precision','PILOT_TOTAL_ENERGY')])
def test_stream_rejection(pilot,outputs,fault,code):
    path = outputs.root/'vasprun.xml'
    xml = path.read_text()
    if fault=='doctype':
        xml = '<!DOCTYPE modeling [<!ENTITY x "EXPAND">]>'+xml
    elif fault=='duplicate':
        xml = xml.replace('</modeling>','<calculation/></modeling>')
    elif fault=='empty':
        xml = xml.replace('<scstep>','<scstep/><scstep>')
    elif fault=='nonfinite':
        xml = xml.replace('>-2<','>NaN<',1)
    elif fault=='root':
        xml = xml.replace('modeling','bad')
    elif fault=='depth':
        xml = xml.replace('<modeling>','<modeling>'+'<a>'*50)
    elif fault=='token':
        xml = xml.replace('<modeling>','<modeling><!--'+'x'*500000+'-->')
    else:
        xml = xml.replace('>-2<','>-4<',1)
    path.write_text(xml)
    with pytest.raises(InputError,match=code):
        pilot.science.science_measurements(outputs.root,outputs.plan,None)


def test_reported_decimal_precision(pilot):
    import pilot_xml
    pilot_xml.consistent('PRINT','-430.082895180','-430.08289518','-.43008290E+03')
    with pytest.raises(InputError,match='PRINT'):
        pilot_xml.consistent('PRINT','-430.082895180','-430.08289519')
    with pytest.raises(InputError,match='PRINT'):
        pilot_xml.consistent('PRINT','1.10','1.11')


def test_stream_file_replacement(pilot,outputs,monkeypatch):
    import pilot_xml
    path = outputs.root/'vasprun.xml'
    original = pilot_xml.open_read
    def swap(path):
        f = original(path)
        path.rename(path.with_suffix('.moved'))
        path.write_text('<modeling/>')
        return f
    monkeypatch.setattr(pilot_xml,'open_read',swap)
    with pytest.raises(InputError,match='SOURCE_CHANGED'):
        pilot_xml.parse(path)


def kernel(p,name):
    rt = p.runtime
    path = p.site.MKL+name
    row = dict(path=path,device=1,inode=9,uid=0,gid=0,mode=0o755,kind=stat.S_IFREG,effective_writable=False)
    return dict(size_bytes=26377475,operand=path,canonical=path,components=[row],sha256=rt.AVX2_MASTER,
                elf=dict(needed=['libdl.so.2'],search=[],interpreters=[]),elf_identity=dict(type=3,soname=name))


def test_optional_inventory_and_node_replay(pilot,monkeypatch):
    rt = pilot.runtime
    names = [rt.AVX2,'libmkl_def.so','libmkl_avx.so','libmkl_vml_avx2.so','libmkl_vml_mc3.so']
    monkeypatch.setattr(Path,'iterdir',lambda path: iter(path/name for name in names+['libmkl_unreviewed.so']))
    shared = pilot.site.MKL+'libmkl_core.so'
    calls = []
    def check_shared(path,pin):
        assert path==shared and pin['sha256']=='a'*64
        calls.append(path)
        return dict(elf=dict(needed=['libdl.so.2']))
    monkeypatch.setattr(pilot.site,'pinned_dependency',check_shared)
    def search(closures,scope):
        rows = []
        for name,pin in closures['optional'].items():
            obj = kernel(pilot,name)
            rows.append(dict(name=name,spelling=pin['path'],sources=['directory'],status='PINNED',
                             canonical=pin['path'],pin=pin,components=pilot.site.portable_components(obj['components'])))
        directories = pilot.site.search_directories(scope)
        return dict(scope=scope,directories=directories,present=[pilot.site.MKL.rstrip('/')],cache=[],
                    candidates=rows,cache_listing='',cache_listing_sha256=sha256(b''),
                    rtkaio=pilot.site.rtkaio_observation(directories,[],rows))
    monkeypatch.setattr(pilot.site,'search_inventory',search)
    dl = '/lib64/libdl-2.12.so'
    libc = '/lib64/libc-2.12.so'
    node_hash = 'b887febac25c2ad51bf91b924c56ecb7373d3d6f2c8d8753dc9a64322762060d'
    master_hash = '73458495d508b86b0ef6cbabeb9c9a9576a4610dc1696d4181a1fbb3963fbefe'
    pins = {dl:'d'*64,libc:node_hash,shared:'a'*64}
    edges = {dl:['libc.so.6'],libc:[rt.LOADER_ALIAS],shared:['libdl.so.2']}
    view = dict(rank_map_pins=pins,component_closure={'libdl.so.2':dict(path=dl,sha256=pins[dl]),
                'libmkl_core.so':dict(path=shared,sha256=pins[shared])},
                runtime_files={},bash_closure={'libc.so.6':dict(path=libc,sha256=node_hash)},
                node_cache_sha256='c'*64,node_history={},predecessor_release='1'*64,predecessor_sha256='2'*64)
    listing = f'{rt.AVX2} (libc6,x86-64) => {pilot.site.MKL}{rt.AVX2}\n'
    retained = dict(host='node134',allocation=dict(job='40058'),needed_by_path=edges,system_elf={libc:{}},
                    runtime_files={libc:dict(path=libc,sha256=node_hash)},classes={libc:'historical_node'},
                    candidate_search=dict(cache_listing=listing),release_sha256=view['predecessor_release'])
    def snapshot(items,deadline):
        data = {n:kernel(pilot,n) for n in sorted(items)}
        data[names[1]]['elf']['needed'] = ['libmkl_core.so']
        return data
    monkeypatch.setattr(rt,'kernel_snapshot',snapshot)
    def propose():
        return rt.propose_kernels(view,retained,predecessor_sha256=view['predecessor_sha256'],report_sha256='3'*64)
    policy = propose()
    assert calls==[shared]
    assert policy['node_provenance']['libc']['sha256']==node_hash
    with monkeypatch.context() as changed:
        changed.setitem(retained['classes'],libc,'first_node_observation')
        with pytest.raises(InputError,match='PILOT_KERNEL_HISTORY'):
            propose()
    with monkeypatch.context() as changed:
        changed.setitem(retained['candidate_search'],'cache_listing',listing.replace(pilot.site.MKL,'/tmp/'))
        with pytest.raises(InputError,match='PILOT_KERNEL_ALIAS'):
            propose()
    with monkeypatch.context() as changed:
        def changed_snapshot(items,deadline):
            data = snapshot(items,deadline)
            data[rt.AVX2]['sha256']='0'*64
            return data
        changed.setattr(rt,'kernel_snapshot',changed_snapshot)
        with pytest.raises(InputError,match='PILOT_AVX2_CHANGED'):
            propose()
    assert policy['node_closures'][rt.AVX2]['libc.so.6']==dict(path=libc,sha256=node_hash)
    assert set(policy['files'])==set(names) and policy['excluded']==['libmkl_unreviewed.so']
    assert policy['node_cache'] and not policy['master_cache']
    view['late_policy'] = policy
    with pytest.raises(InputError,match='PILOT_KERNEL_ALIAS'):
        rt.node_kernels(view,edges,time.monotonic()+5)
    def node_search(closures,scope):
        data = search(closures,scope)
        data.update(cache_listing=listing,cache_listing_sha256=sha256(listing.encode()),
                    cache=pilot.site.relevant_cache_entries(listing,closures['optional']))
        for row in data['candidates']:
            if row['name']==rt.AVX2:
                row['sources'].insert(0,'cache')
        return data
    monkeypatch.setattr(pilot.site,'search_inventory',node_search)
    report = rt.node_kernels(view,edges,time.monotonic()+5)
    assert len(view['late_pins'])==len(names) and view['rank_map_pins'][libc]==node_hash
    for changed in (dict(view,rank_map_pins={**pins,libc:master_hash}),dict(view,node_cache_sha256='0'*64)):
        with pytest.raises(InputError,match='PILOT_KERNEL_NODE_CHANGED'):
            rt.node_kernels(changed,edges,time.monotonic()+5)
    with pytest.raises(InputError,match='PILOT_KERNEL_NODE_CHANGED'):
        rt.node_kernels(view,{**edges,dl:[]},time.monotonic()+5)
    with pytest.raises(InputError,match='MPI_NODE_NEEDED'):
        rt.node_kernels(view,{**edges,dl:['libunapproved.so.1']},time.monotonic()+5)
    monkeypatch.setattr(pilot.site,'pinned_dependency',lambda *a:dict(elf=dict(needed=[])))
    with pytest.raises(InputError,match='PILOT_KERNEL_DEPENDENCY'):
        propose()
    for fault in ('owner','hash','closure','alias','unknown','avx2','missing'):
        bad = deepcopy(report)
        target = bad['files'][names[1]]
        if fault=='owner':
            target['components'][0]['uid'] = 123
        if fault=='hash':
            target['sha256'] = '1'*64
        if fault=='closure':
            bad['closures'][rt.AVX2] = {}
        if fault=='alias':
            bad['search']['candidates'][0]['canonical'] = '/tmp/replacement'
        if fault=='unknown':
            bad['files']['libmkl_unreviewed.so'] = target
        if fault=='avx2':
            bad['files'][rt.AVX2]['sha256'] = '2'*64
        if fault=='missing':
            bad['search']['candidates'].pop()
        with pytest.raises(InputError):
            rt.verify_kernels(view,bad,edges)


def map_line(path,ino=9):
    return '100-200 r-xp 00000000 00:01 '+str(ino)+' '+path+'\n'


def test_optional_loaded_only_by_vasp(pilot):
    site = pilot.site
    optional = site.MKL+pilot.runtime.AVX2
    view = dict(version=9,execution_scope='production',rank_map_pins={site.VASP:'v',site.ORTERUN:'m'},
                late_pins={optional:'o'},late_closures={optional:{}},closures={site.VASP:{},site.MPI:{}})
    for exe,extra in [(site.VASP,''),(site.VASP,optional),(site.ORTERUN,optional),
                      (site.VASP,site.MKL+'libmkl_unknown.so')]:
        paths = [exe]+([extra] if extra else [])
        record = dict(exe=exe,maps=''.join(map_line(path) for path in paths))
        expected = {p:dict(identity=[0,1,9],sha256='v' if p==site.VASP else 'o') for p in paths}
        def replay():
            return pilot.integrity.verify_loaded([record],view,production=True,node_verified=expected)
        if exe==site.ORTERUN or extra.endswith('unknown.so'):
            with pytest.raises(InputError,match='MPI_UNKNOWN_MAPPING'):
                replay()
        else:
            assert replay()==expected


def sampler_case(p,monkeypatch):
    vasp = p.site.VASP
    dl = '/lib64/libdl.so'
    view = dict(version=9,rank_map_pins={vasp:'v',dl:'l'},late_pins={},
                closures={vasp:{'libdl.so':dict(path=dl)}},late_closures={})
    report = dict(runtime_files={k:dict(components=[dict(path=k,device=1,inode=9)])
                                 for k in view['rank_map_pins']},late_load=dict(files={}))
    trace = {}
    task = dict(pid=102,start_ticks=20)
    clock = [0]
    maps = [map_line(vasp)]
    monkeypatch.setattr(p.node,'time',SimpleNamespace(monotonic=lambda:clock[0]))
    monkeypatch.setattr(p.node.mpi_trace,'live_maps',lambda *args:maps[0].encode())
    def verify(raw,pins,cache):
        actual = p.integrity.mapped_files(raw)
        if actual.keys()-pins.keys():
            raise InputError('MPI_UNKNOWN_MAPPING',sorted(actual.keys()-pins.keys())[0])
        return {path:dict(identity=list(ident)) for path,ident in actual.items()}
    monkeypatch.setattr(p.integrity,'verify_maps',verify)
    sampler = p.node.RankSampler(trace,view,report,{})
    sampler.register(dict(task,mpi_rank=['0']))
    return sampler,clock,maps,{102:task},trace,dl


def test_early_sampling_and_bounded_trace(pilot,monkeypatch):
    sampler,clock,maps,active,trace,dl = sampler_case(pilot,monkeypatch)
    row = trace['early']['ranks']['0']
    sampler.tick(active)
    assert not row['samples']
    clock[0] = 1
    sampler.tick(active)
    assert row['changes'][0]['state']=='INCOMPLETE_STARTUP'
    maps[0] += map_line(dl)
    for _ in range(570):
        clock[0] += 301
        sampler.tick(active)
        sampler.tick(active)
    assert len(row['changes'])==2 and row['samples']==571 and len(canonical(trace))<1500
    assert row['changes'][-1]['state']=='STARTUP_CLOSURE_PRESENT'
    maps[0] += map_line('/opt/unknown')
    clock[0] += 301
    with pytest.raises(InputError,match='MPI_UNKNOWN_MAPPING'):
        sampler.tick(active)
    assert '/opt/unknown' in trace['early']['failure']['issue']


@pytest.mark.parametrize('fault',['gone','reuse','read','limit','identity'])
def test_early_sampling_fails_closed(pilot,monkeypatch,fault):
    sampler,clock,maps,active,trace,dl = sampler_case(pilot,monkeypatch)
    clock[0] = 1
    if fault=='gone':
        active.clear()
    if fault=='reuse':
        active[102]['start_ticks'] += 1
    if fault=='read':
        def gone(*args):
            raise FileNotFoundError()
        monkeypatch.setattr(pilot.node.mpi_trace,'live_maps',gone)
    if fault=='limit':
        sampler.size=4*1024*1024
    if fault=='identity':
        maps[0]=map_line(pilot.site.VASP,10)
    if fault=='read':
        with pytest.raises(FileNotFoundError):
            sampler.tick(active)
    else:
        with pytest.raises(InputError,match={'limit':'PILOT_SAMPLE_LIMIT','identity':'MPI_MAPPING_CHANGED'}.get(fault,'PILOT_SAMPLE_GONE')):
            sampler.tick(active)
    assert 'failure' in trace['early']


@pytest.fixture
def rejected(interrupted,monkeypatch):
    import pilot_recovery as recovery
    c = interrupted
    c.rec = recovery
    p = c.pilot
    node = p.node
    c.v9 = c.new.with_name(recovery.LEG)
    monkeypatch.setattr(recovery,'ROOT',c.v9)
    monkeypatch.setattr(c.review,'confirm',lambda *a,**kw:'synthetic test')
    paths = [p.site.ORTERUN,p.site.VASP]+[p.site.MKL+'libmkl_'+n+'.so' for n in ('intel_lp64','core','sequential')]
    monkeypatch.setattr(p.runtime,'replay',lambda *a:dict(rank_map_pins={k:'x' for k in paths}))
    monkeypatch.setattr(p,'verify_bootstrap',lambda *a:{})
    monkeypatch.setattr(p.mpi,'sources',lambda:{})
    def build(policy,runtime,root,token,*,pilot_cwd):
        src = root/'bin/src'
        src.mkdir(parents=True)
        (src/'pilot_node.py').write_text('# synthetic staged source')
        pins = {str(src/'pilot_node.py'):inspect(src/'pilot_node.py')['sha256']}
        write(root/'bin/build.json',dict(entry=dict(path=str(root/'bin/rehearsal-entry')),python_pins=pins))
        (root/'bin/mpi_release.h').write_bytes(p.mpi.header(root,'/synthetic/python',pins,token,pilot_cwd=pilot_cwd))
    def check(root,*args):
        result = loads((root/'bin/build.json').read_bytes())
        return result,result['python_pins'],{}
    monkeypatch.setattr(p.mpi,'build',build)
    monkeypatch.setattr(p,'check_build',check)
    c.run('reconcile')
    out = c.run('propose')
    args = retry_args(out)
    c.run('approve',**args)
    c.fake.stdout = b'40058\n'
    c.run('dispatch',**args)
    c.fake.stdout = None
    c.fake.write_jobs([])
    c.fake.calls.clear()
    r = loads((c.new/'mpi-release.json').read_bytes())
    for k,v in dict(V8_RELEASE=out['release_sha256'],V8_TOKEN=r['token'],V8_PROPOSAL=out['proposal_sha256']).items():
        monkeypatch.setattr(node,k,v)
    old_query = p.diag.BoundedRunner(c.profile).query
    def query(spec):
        if spec.argv[-1]!='40058':
            return old_query(spec)
        if spec.kind=='qacct':
            data = Path('tests/fixtures/sge_synthetic/oge_6_2u7_qacct_single.txt').read_text()
            data = data.replace('synthetic_owner',c.profile['expected_owner']['name']).replace('synthetic-node','node134')
            data = data.replace('1001','40058').replace('a'*32,r['token'])
            return DispatchOutcome('PROCESS_STARTED',0,stdout=(data+'\narid undefined\nru_wallclock 61901s\nmaxvmem 42.922G\n').encode())
        return DispatchOutcome('PROCESS_STARTED',1,stderr=b'Following jobs do not exist: 40058\n')
    monkeypatch.setattr(p.diag,'BoundedRunner',lambda _:SimpleNamespace(query=query))
    t = deepcopy(c.trace)
    t.update(node.plan_identity(r))
    t['cwd']['metadata'] = r['cwd_metadata']
    t['allocation'].update(job='40058',token=r['token'],entry=out['proposed_argv'][-3:])
    t['execs'][1]['argv'][4] = '/tmp/40058.1.all.q/machines'
    for event in t['execs']:
        event.update(cwd=r['scratch_cwd'])
        event['pid'] += 2457
    t['root'] = dict(pid=2458,start_ticks=51)
    for link in t['forks']:
        for item in link.values():
            item['pid'] += 2457
    t['maps'] = [dict(t['execs'][1],maps=map_line(paths[0])),
                 dict(t['execs'][8],maps=''.join(map_line(v) for v in paths[1:]+[p.site.MKL+p.runtime.AVX2]))]
    initial = [t['root']]+[x['child'] for x in t['forks']]
    t['forced_cleanup'] = dict(initial=initial,waits=[dict(x,raw=9) for x in initial],forks=[],remaining=[],complete=True)
    t['observation_failure'] = dict(issue=recovery.ISSUE,kind='InputError')
    write(c.new/'pilot-start.json',{k:t[k] for k in (*node.plan_identity(r),'supervisor','allocation','cwd')})
    write(c.new/'pilot-entered.json',dict(token=node.V8_TOKEN,release_sha256=node.V8_RELEASE))
    write(c.new/'pilot-failure.json',dict(t['observation_failure'],**p.site.STRICT))
    write(c.new/'pilot.wait.json',t)
    monkeypatch.setattr(node,'V8_TRACE',sha256(canonical(t)))
    report = dict(runtime_files={'x':1},mca={},candidate_search={})
    write(c.new/'node-runtime.json',report)
    write(c.new/'pilot-after.json',dict(report,cwd=t['cwd']))
    (c.new/'joined.log').write_text('synthetic\n')
    c.v8cwd = Path(out['cwd'])
    for name in ('OUTCAR','OSZICAR','vasprun.xml','CHGCAR'):
        (c.v8cwd/name).write_text('test data')
    (c.v8cwd/'WAVECAR').touch()
    recorded = c.run('collect')
    assert recorded['acceptance']=='HELD' and recorded['scheduler']['exit_status']==0
    c.fake.calls.clear()
    monkeypatch.setattr(p.science,'science_measurements',lambda path,*a:dict(
        final_algorithm='DAV',iterations=27,elapsed_seconds='61893.381',final_iteration_energy_eV='-430.082895180',
        scf_delta_e='-0.50537E-06',scf_delta_eps='-0.19247E-06',magnetization=['8.0000'],
        outputs={name:inspect(path/name) for name in ('OUTCAR','OSZICAR','vasprun.xml')}))
    monkeypatch.setattr(p.runtime,'propose_kernels',lambda view,report,**kw:dict(files={'synthetic':{}},excluded=[],node_provenance=kw))
    c.v9fence = field.fence_path(c.profile,recovery.LEG)
    c.recover = lambda op,**kw:recovery.run(SimpleNamespace(operation=op,**kw))
    return c


def test_locked_v8_rejection_and_scoped_successor(rejected,monkeypatch):
    c = rejected
    before = {x:inspect(x) for root in (c.root,c.new,c.cwd,c.v8cwd) for x in root.rglob('*') if x.is_file()}
    fences = {x:inspect(x) for x in (c.fence,c.next_fence)}
    report = c.recover('reconcile')
    predecessor = Path(report['record'])
    sealed = predecessor.read_bytes()
    assert sha256(sealed)==report['sha256']
    monkeypatch.setattr(c.rec,'SEALED_PREDECESSOR',report['sha256'])
    assert report['forced_receipts']=='COMPLETE_FOR_TRACKED_TASKS'
    assert report['execution_acceptance']=='REJECTED' and report['normal_termination']=='NOT_ESTABLISHED'
    assert c.next_fence.with_suffix('.terminal').read_text()==fences[c.next_fence]['sha256']
    assert not (c.new/'pilot-result.json').exists()
    with pytest.raises(FileNotFoundError):
        c.recover('inventory')
    c.fake.calls.clear()
    science = c.recover('review')
    assert science['scientific_output_validity']=='VERIFIED' and science['execution_acceptance']=='REJECTED'
    assert science['final_scientific_acceptance']=='PENDING'
    monkeypatch.setattr(c.rec,'SEALED_REVIEW',science['sha256'])
    monkeypatch.setattr(c.pilot.science,'science_measurements',lambda *a:pytest.fail('review regenerated'))
    review_path = Path(science['report'])
    before[review_path] = inspect(review_path)
    key = c.recover('inventory')['inventory_sha256']
    assert predecessor.read_bytes()==sealed and science['predecessor_sha256']==sha256(sealed)
    assert not c.fake.calls
    with pytest.raises(InputError,match='RECOVERY_KERNEL_REVIEW'):
        c.recover('propose',inventory_sha256='0'*64)
    out = c.recover('propose',inventory_sha256=key)
    assert out['predecessor_job']=='40058' and out['token'] not in (c.review.TOKEN,c.pilot.node.V8_TOKEN)
    assert out['scientific_review_sha256']==science['sha256'] and out['inventory_sha256']==key
    assert out['walltime']['scheduler_seconds']==172800 and out['approval']=='PENDING'
    assert not c.v9fence.exists() and 'qsub' not in c.fake.calls
    cwd = Path(out['cwd'])
    for name in ('INCAR','POSCAR','KPOINTS','POTCAR','run.sh'):
        assert inspect(cwd/name)==inspect(c.v8cwd/name)==inspect(c.cwd/name)
        assert not (cwd/name).samefile(c.v8cwd/name)
    assert not (cwd/'WAVECAR').exists() and not (cwd/'CHGCAR').exists()
    args = dict(retry_args(out),inventory_sha256=key)
    for k in ('proposal_sha256','token','plan_sha256'):
        with pytest.raises(InputError,match='RETRY_APPROVAL_SCOPE'):
            c.recover('approve',**dict(args,**{k:'0'*len(args[k])}))
    with pytest.raises(FileNotFoundError):
        c.recover('dispatch',**args)
    assert not c.recover('approve',**args)['submitted']
    for duplicate in (True,False):
        c.fake.manual = [dict(job_id='2000',name='other',owner=c.profile['expected_owner']['name'],
            cwd='/other',token='1'*32,manifest=c.r['manifest_sha256'] if duplicate else '0'*64,
            slots=32 if duplicate else 320,pe='mpi_32',qsub_time=time.time())]
        with pytest.raises(InputError,match='PILOT_DUPLICATE' if duplicate else 'QUOTA_EXCEEDED'):
            c.recover('dispatch',**args)
        assert not c.v9fence.exists()
    c.fake.manual = []
    assert c.recover('dispatch',**args)['job']=='1001'
    r = loads((c.v9/'mpi-release.json').read_bytes())
    c.pilot.node.verify_fence(r,dict(job='1001',token=r['token'],entry=out['proposed_argv'][-3:]))
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        c.recover('dispatch',**args)
    assert c.fake.calls.count('qsub')==1
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        field.guard_live_admission(c.profile)
    assert all(inspect(x)==pin for x,pin in {**before,**fences}.items())


@pytest.mark.parametrize('fault,code',[
    ('trace','RECOVERY_TRACE'),('archived','RECOVERY_ARCHIVED_DISPOSITION'),
    ('source','OPEN_D_SITE_PIN'),('failure','RECOVERY_FAILURE'),('post','PILOT_POST'),
    ('wait','RECOVERY_FORCED_WAITS'),('fence','RECOVERY_FENCE')])
def test_inconsistent_v8_evidence_never_seals(rejected,monkeypatch,fault,code):
    c = rejected
    if fault in ('trace','wait'):
        path = c.new/'pilot.wait.json'
        t = loads(path.read_bytes())
        t['forced_cleanup']['waits'][0]['raw'] = 0
        write(path,t)
        if fault=='wait':
            monkeypatch.setattr(c.pilot.node,'V8_TRACE',inspect(path)['sha256'])
    if fault=='archived':
        write(next(c.new.glob('plan-review-*/current-production/termination.json')),{})
    if fault=='failure':
        write(c.new/'pilot-failure.json',{})
    if fault=='post':
        path = c.new/'pilot-after.json'
        write(path,dict(loads(path.read_bytes()),mca={'drift':True}))
    if fault=='source':
        (c.new/'bin/src/pilot_node.py').write_text('replacement')
    if fault=='fence':
        write(c.next_fence,dict(loads(c.next_fence.read_bytes()),proposal_sha256='0'*64))
    with pytest.raises(InputError,match=code):
        c.recover('reconcile')
    assert not c.next_fence.with_suffix('.terminal').exists() and not c.v9fence.exists()


@pytest.mark.parametrize('name', ['node-runtime.json','pilot-after.json','pilot-start.json','scientific-review.json'])
def test_inventory_rejects_altered_sealed_records(rejected,monkeypatch,name):
    c = rejected
    monkeypatch.setattr(c.rec,'SEALED_PREDECESSOR',c.recover('reconcile')['sha256'])
    monkeypatch.setattr(c.rec,'SEALED_REVIEW',c.recover('review')['sha256'])
    path = (c.v9 if name=='scientific-review.json' else c.new)/name
    path.write_bytes(path.read_bytes()+b' ')
    monkeypatch.setattr(c.pilot.runtime,'replay',lambda *a:pytest.fail('replayed modified evidence'))
    with pytest.raises(InputError,match='RECOVERY_OUTPUT_REVIEW' if name=='scientific-review.json' else 'SOURCE_CHANGED'):
        c.recover('inventory')
    assert not (c.v9/'mkl-inventory.json').exists() and not c.v9fence.exists()
    assert not list(c.v9.glob('output-review-*'))


def test_offline_parser_issue_blocks_proposal(rejected,monkeypatch):
    c = rejected
    monkeypatch.setattr(c.rec,'SEALED_PREDECESSOR',c.recover('reconcile')['sha256'])
    def failed(*args):
        raise InputError('PILOT_SCF')
    monkeypatch.setattr(c.pilot.science,'science_measurements',failed)
    with pytest.raises(InputError,match='PILOT_SCF'):
        c.recover('review')
    error = loads(next(c.v9.glob('output-review-*/incompatibility.json')).read_bytes())
    assert error['scientific_output_validity']=='UNRESOLVED'
    assert not (c.v9/'scientific-review.json').exists()
    (c.v8cwd/'CHGCAR').write_text('changed')
    with pytest.raises(InputError,match='RECOVERY_OUTPUT_CHANGED'):
        c.recover('review')
    assert not (c.v9/'intent.draft.json').exists()


def test_early_samples_cannot_replace_exit_maps(pilot,monkeypatch):
    node,site = pilot.node,pilot.site
    paths = ['/bin/bash',site.ORTERUN,site.VASP]
    report = dict(runtime_files={p:dict(components=[dict(path=p,device=1,inode=9)]) for p in paths},
                  late_load=dict(files={}))
    view = dict(version=9,closures={site.VASP:{}},rank_map_pins={p:'x' for p in paths},late_pins={})
    events = [dict(pid=i+1,start_ticks=10+i,exe=exe,mpi_rank=[str(i-2)])
              for i,exe in enumerate(paths[:2]+[site.VASP]*32)]
    trace = dict(execs=events,maps=[dict(e,phase='exit',maps=map_line(e['exe'])) for e in events])
    sampler = node.RankSampler(trace,view,report,{})
    for event in events[2:]:
        sampler.register(event)
    monkeypatch.setattr(node.mpi_trace,'live_maps',lambda *a:map_line(site.VASP).encode())
    monkeypatch.setattr(pilot.integrity,'verify_maps',lambda *a:{site.VASP:dict(identity=[0,1,9])})
    monkeypatch.setattr(node,'time',SimpleNamespace(monotonic=lambda:sampler.started+1))
    for _ in range(32):
        sampler.tick({e['pid']:e for e in events})
    node.verify_samples(trace,view,report)
    trace['maps'][2]['phase']='launch'
    with pytest.raises(InputError,match='MPI_RUNTIME_MAP_COVERAGE'):
        node.verify_samples(trace,view,report)
    trace['maps'][2]['phase']='exit'
    trace['early']['ranks']['0']['changes'][0]['paths'].append('/unknown')
    with pytest.raises(InputError,match='PILOT_SAMPLE_REPLAY'):
        node.verify_samples(trace,view,report)


def test_vasp_544_oszicar_with_27_steps_and_late_projections(pilot,outputs):
    from test_pilot_vasp544 import add_40058_scf
    add_40058_scf(outputs)
    path = outputs.root/'vasprun.xml'
    result = pilot.science.science_measurements(outputs.root,outputs.plan,None)
    assert result['iterations']==27 and result['magnetization']==['8.0000'] and result['xml_complete']
    assert result['scf_converged'] and result['outputs']['vasprun.xml']==inspect(path)


def test_sealed_predecessor_drift_blocks_offline_review(rejected,monkeypatch):
    c = rejected
    report = c.recover('reconcile')
    monkeypatch.setattr(c.rec,'SEALED_PREDECESSOR',report['sha256'])
    path = Path(report['record'])
    write(path,dict(loads(path.read_bytes()),forced_waits=66))
    for op in ('review','inventory'):
        with pytest.raises(InputError,match='RECOVERY_PREDECESSOR_CHANGED'):
            c.recover(op)
    assert not (c.v9/'scientific-review.json').exists()
    assert not (c.v9/'mkl-inventory.json').exists()
