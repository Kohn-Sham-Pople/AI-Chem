"""Offline-only checks. Child tracing exercises ordinary local binaries."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import boundary,field


@pytest.fixture
def mpi(monkeypatch):
    monkeypatch.syspath_prepend(str(Path('tools/boundary').resolve()))
    import mpi_release,mpi_supervisor,mpi_trace,mpi_integrity
    return SimpleNamespace(release=mpi_release,supervisor=mpi_supervisor,trace=mpi_trace,integrity=mpi_integrity)


def test_static_release_and_isolated_imports(mpi,tmp_path):
    r = mpi.release
    src = tmp_path/'bin/src'
    for name,path in r.sources().items():
        dest = src/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(path.read_bytes())
    code = "import sys; sys.path.insert(0,sys.argv[1]); import mpi_supervisor; assert 'sqlite3' not in sys.modules"
    subprocess.run([sys.executable,'-I','-S','-B','-c',code,str(src)],check=True)
    header = r.header(tmp_path,sys.executable,{'/invalid':'0'*64})
    (tmp_path/'mpi_release.h').write_bytes(header)
    binary = tmp_path/'rehearsal-entry'
    subprocess.run(['cc','-std=c99','-Wall','-Wextra','-Werror','-static','-I'+str(tmp_path),
                    str(r.TOOLS/'mpi_entry.c'),'-o',str(binary)],check=True)
    assert boundary.elf_interpreter(binary,static=True) is None
    assert subprocess.run([str(binary),'0'*64,r.TOKEN],cwd=tmp_path).returncode == 4


def test_trace_independent_exits_and_cleanup(mpi):
    report = {}
    mpi.trace.observe(['/bin/bash','-c','/bin/false; exit 73'],{},time.monotonic()+5,report,lambda _:None)
    assert [s['raw'] for s in report['waits']] == [256,18688]
    assert report['cleanup'] == 'REAPED'
    assert len(report['maps']) == 2 and len(report['forks']) == 1
    assert all(not Path('/proc',str(r['pid'])).exists() for r in report['waits'])


def test_trace_rejects_exec_and_reaps_only_its_child(mpi):
    unrelated = subprocess.Popen(['/bin/sleep','10'])
    report = {}
    def reject(event):
        raise InputError('TEST_EXEC_REJECTED')
    try:
        with pytest.raises(InputError,match='TEST_EXEC_REJECTED'):
            mpi.trace.observe(['/bin/sleep','10'],{},time.monotonic()+2,report,reject)
        assert report['cleanup'] == 'FORCED' and unrelated.poll() is None
        assert not Path('/proc',str(report['root']['pid'])).exists()
    finally:
        unrelated.terminate()
        unrelated.wait()


def test_trace_signal_wait_is_distinct_from_exit(mpi):
    report = {}
    mpi.trace.observe(['/bin/bash','-c','kill -TERM $$'],{},time.monotonic()+4,report,lambda _:None)
    assert os.WTERMSIG(report['waits'][0]['raw']) == signal.SIGTERM
    assert report['signals'][0]['signal'] == signal.SIGTERM


def fake_trace(case):
    def proc(pid):
        return dict(pid=pid,start_ticks=pid+10)
    rows = {i:proc(i+10) for i in range(32)}
    child = [proc(1),proc(2),*rows.values()]
    exits = [1,1,73]+[0]*31 if case == 'rank-failure' else [0]*34
    return dict(root=proc(1),cleanup='REAPED',
                forks=[dict(parent=proc(1),child=proc(2))]+[dict(parent=proc(2),child=r) for r in rows.values()],
                execs=[dict(a,exe=b) for a,b in zip(child,['bash', '/opt/mpi/intel-14.0.3/openmpi-1.10.7/bin/orterun']+['w']*32)],
                waits=[dict(a,raw=b<<8) for a,b in zip(child,exits)],
                signals=[] if case=='rank-failure' else [dict(r,signal=signal.SIGTERM) for r in rows.values()]),rows


@pytest.mark.parametrize('case',['rank-failure','signal'])
def test_wait_status_chain(mpi,case):
    trace,rows = fake_trace(case)
    result = mpi.supervisor.verify_termination(trace,case,rows,'w','bash')
    assert result['term_deliveries'] == (32 if case == 'signal' else 0)
    assert result['launcher_exit'] == result['bash_boundary_exit'] == (1 if case == 'rank-failure' else 0)


@pytest.mark.parametrize('fault,code',[('exit','MPI_PROPAGATION'),('rank','MPI_RANK_EXIT'),
    ('wait','MPI_RECEIPT_SET'),('cleanup','MPI_RECEIPT_SET'),('identity','MPI_PROCESS_SET'),
    ('lineage','MPI_LINEAGE'),('signal','MPI_SIGNAL_DELIVERY'),('signaled','MPI_EXIT_UNRESOLVED')])
def test_wait_disagreements_block(mpi,fault,code):
    case = 'signal' if fault == 'signal' else 'rank-failure'
    trace,rows = fake_trace(case)
    if fault == 'exit':
        trace['waits'][0]['raw'] = 0
    if fault == 'rank':
        trace['waits'][2]['raw'] = 0
    if fault == 'wait':
        trace['waits'].pop()
    if fault == 'cleanup':
        trace['cleanup'] = 'FORCED'
    if fault == 'identity':
        rows[0] = dict(pid=10,start_ticks=777)
    if fault == 'lineage':
        trace['forks'][2]['parent'] = trace['root']
    if fault == 'signal':
        trace['signals'].pop()
    if fault == 'signaled':
        trace['waits'][2]['raw'] = 15
    with pytest.raises(InputError,match=code):
        mpi.supervisor.verify_termination(trace,case,rows,'w','bash')


def test_fixed_command_no_ar_or_science(mpi,tmp_path,monkeypatch):
    r = mpi.release
    monkeypatch.setattr(r,'ROOT',tmp_path)
    profile = dict(qsub_path='/sge/qsub',qsub_timeout_seconds=3,sge_client_env={})
    release = dict(token=r.TOKEN,draft_sha256=r.DRAFT,job_path=['/bin'],runtime={'cell':'default'},
                   client=profile,scratch_cwd=str(tmp_path))
    spec = r.spec_for(profile,release)
    assert spec.argv[-3:] == (str(tmp_path/'bin/rehearsal-entry'),sha256(canonical(release)),r.TOKEN)
    assert spec.argv[spec.argv.index('-q')+1:][:4] == ('all.q@node134','-pe','mpi_32','32')
    assert '-ar' not in spec.argv and 'h_rt=00:05:00' in spec.argv and r.site.VASP not in spec.argv
    with pytest.raises(InputError,match='COMMAND_SCOPE'):
        r.spec_for(dict(profile,advance_reservation_policy='enabled'),release)
    with pytest.raises(InputError,match='COMMAND_SCOPE'):
        r.spec_for(profile,dict(release,token='a'*32))


def test_one_use_dispatch_ambiguity_blocks_competing_paths(mpi,tmp_path,monkeypatch):
    r = mpi.release
    monkeypatch.setattr(r,'ROOT',tmp_path)
    profile = dict(roots={'lock':str(tmp_path)},qsub_path='/sge/qsub',qsub_timeout_seconds=3,
                   snapshot_max_age_seconds=60,sge_client_env={})
    release = dict(token=r.TOKEN,draft_sha256=r.DRAFT,job_path=['/bin'],runtime={'cell':'default'},
                   client=profile,scratch_cwd=str(tmp_path))
    spec = r.spec_for(profile,release)
    calls = []
    def uncertain(permit,command,deadline):
        calls.append(command)
        raise TimeoutError()
    with pytest.raises(TimeoutError):
        r.f.arm_and_dispatch(tmp_path,profile,field.MPI_LEG,r.TOKEN,spec,SimpleNamespace(dispatch=uncertain),
                             time.monotonic()+5,dict(snapshot_at=time.time()),{})
    assert len(calls) == 1
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        field.guard_live_admission(profile)
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        r.site.reconcile(profile,tmp_path)


def test_post_measurement_rejects_replacement(mpi,monkeypatch):
    record = dict(path='/lib64/libx.so',components=[dict(mode=0o755,uid=0,device=9,inode=10)],sha256='a'*64)
    monkeypatch.setattr(mpi.integrity,'snapshot',lambda path:record)
    expected = {record['path']:mpi.integrity.portable(record)}
    before = mpi.integrity.measure(expected)
    record = dict(record,components=[dict(record['components'][0],inode=11)])
    assert mpi.integrity.measure(expected) != before
    record['sha256'] = 'b'*64
    with pytest.raises(InputError,match='MPI_RUNTIME_CHANGED'):
        mpi.integrity.measure(expected)


def test_master_to_node_fence_binding(mpi,tmp_path,monkeypatch):
    r = mpi.release
    root = tmp_path/'open-d-mpi-rehearsal-v1'
    root.mkdir()
    monkeypatch.setattr(r,'ROOT',root)
    p = dict(roots={'lock':str(tmp_path)},qsub_path='/sge/qsub',qsub_timeout_seconds=5,sge_client_env={})
    path = field.fence_path(p,field.MPI_LEG)
    history = {j:{'token':j} for j in r.site.JOBS}
    draft = dict(leg=field.MPI_LEG,token=r.TOKEN,fence=str(path),history=history,
                 candidate_sha256=r.site.CANDIDATE,**r.site.STRICT)
    draft_file = root/'intent.draft.json'
    draft_file.write_bytes(canonical(draft))
    monkeypatch.setattr(r,'DRAFT',sha256(canonical(draft)))
    release = dict(draft=str(draft_file),scratch_cwd=str(root),entry={'path':str(root/'bin/rehearsal-entry')},
                   token=r.TOKEN,draft_sha256=r.DRAFT,client=p,job_path=['/bin'],runtime={'cell':'default'},
                   rqs_sha256='1'*64,dialect_sha256='2'*64)
    spec = r.spec_for(p,release)
    fence = dict(token=r.TOKEN,root=str(root),draft_sha256=r.DRAFT,release_sha256=sha256(canonical(release)),
                 rqs_sha256='1'*64,dialect_sha256='2'*64,command_digest=r.command_digest(spec),argv=list(spec.argv),
                 terminal_jobs=history,admission=dict(permitted=True,cap=320,S_seen=256,S_unseen=32,S_requested=32))
    (root/(r.LEG+'.id')).write_text('40000')
    scope = dict(job='40000',entry=list(spec.argv[-3:]))
    monkeypatch.setattr(boundary,'verify_pin',lambda pin,owners:Path(pin['path']))
    path.write_bytes(canonical(fence))
    r.site.bound_fence(release,r.TOKEN,scope)
    for changes in (dict(command_digest='0'*64),dict(argv=[*spec.argv,'-ar','7']),dict(terminal_jobs={}),
                    dict(admission=dict(fence['admission'],S_unseen=33)),dict(dialect_sha256='3'*64)):
        path.write_bytes(canonical(dict(fence,**changes)))
        with pytest.raises(InputError,match='OPEN_D_'):
            r.site.bound_fence(release,r.TOKEN,scope)


def test_production_requires_all_rank_maps_and_stable_numeric_owner(mpi,monkeypatch):
    site = mpi.release.site
    rows = [dict(path=p,uid=523,gid=101,mode=0o755,kind=0o040000,effective_writable=False)
            for p in site.INSTALLER_DIRS]
    before = {site.VASP:dict(components=rows,sha256=site.SITE_HASH[site.VASP]),
              site.MPI:dict(sha256=site.SITE_HASH[site.ORTERUN])}
    review = dict(runtime_files={},integrity_model='numeric_owner_v2',candidate_sha256=site.CANDIDATE,
                  rank_map_pins=site.SITE_HASH,closures={k:{'lib':dict(path='/lib64/libc.so.6')} for k in before})
    ranks = [dict(pid=10+i,start_ticks=100,exe=site.VASP,rank=i,maps=site.VASP) for i in range(32)]
    launcher = dict(exe=site.ORTERUN,maps=site.ORTERUN)
    monkeypatch.setattr(mpi.integrity,'measure',lambda _,**kwargs:before)
    monkeypatch.setattr(mpi.integrity,'verify_maps',lambda raw,pins,seen:{raw.decode(),'/lib64/libc.so.6'})
    result = mpi.integrity.production_integrity(review,before,ranks,launcher)
    assert result['risk']['identity_authenticated'] is False and result['dispatch_allowed'] is False
    assert (result['risk']['uid'],result['risk']['gid']) == (523,101)
    with pytest.raises(InputError,match='MPI_PRODUCTION_SCOPE'):
        mpi.integrity.production_integrity(review,before,ranks[:-1],launcher)
    monkeypatch.setattr(mpi.integrity,'verify_maps',lambda raw,pins,seen:{raw.decode()})
    with pytest.raises(InputError,match='MPI_RUNTIME_CLOSURE'):
        mpi.integrity.production_integrity(review,before,ranks,launcher)


def test_real_map_binding_and_unexpected_objects(mpi,tmp_path):
    path = tmp_path/'mapped.so'
    path.write_bytes(b'local test')
    st = path.stat()
    raw = ('1000-2000 r-xp 0000 %x:%x %d %s\n'%
           (os.major(st.st_dev),os.minor(st.st_dev),st.st_ino,path)).encode()
    pins = {str(path):sha256(path.read_bytes())}
    verified = {}
    assert str(path) in mpi.integrity.verify_maps(raw,pins,verified)
    with pytest.raises(InputError,match='MPI_UNKNOWN_MAPPING'):
        mpi.integrity.verify_maps(raw,{},verified)
    path.write_bytes(b'changed')
    with pytest.raises(InputError,match='MPI_MAPPING_CHANGED'):
        mpi.integrity.verify_maps(raw,pins,verified)


def test_local_32_child_delivery_and_cleanup(mpi,tmp_path):
    # Exercise the kernel tracing path without an MPI runtime or scheduler.
    script = """
import os,signal,sys,time
children = []
for index in range(32):
    pid = os.fork()
    if pid == 0:
        signal.signal(signal.SIGTERM,lambda *_:os._exit(0))
        open(sys.argv[1]+'/'+str(os.getpid()),'x').close()
        time.sleep(8)
        os._exit(99)
    children.append(pid)
statuses = [os.waitpid(pid,0)[1] for pid in children]
sys.exit(1 if any(statuses) else 0)
"""
    def ready(trace,active):
        pids = [int(path.name) for path in tmp_path.iterdir()]
        return pids if len(pids) == 32 else None
    report = {}
    mpi.trace.observe([sys.executable,'-I','-S','-B','-c',script,str(tmp_path)],{},time.monotonic()+10,
                      report,lambda event:None,ready)
    assert len(report['waits']) == 33 and all(row['raw'] == 0 for row in report['waits'])
    assert report['cleanup'] == 'REAPED'
    assert {item['pid'] for item in report['signals'] if item['signal'] == signal.SIGTERM} == {
        int(path.name) for path in tmp_path.iterdir()}


def test_readonly_loader_cache_discovery(mpi,monkeypatch):
    monkeypatch.setattr(boundary,'protected_target',Path)
    def cache(argv,**kwargs):
        assert argv == ['/sbin/ldconfig','-p'] and kwargs['env'] == {'LC_ALL':'C'}
        return SimpleNamespace(stderr=b'',stdout=b'1 libs found in cache\n liba.so (libc6,x86-64) => /lib64/liba.so\n')
    monkeypatch.setattr(subprocess,'run',cache)
    assert mpi.integrity.cache_candidates() == {'liba.so':['/lib64/liba.so']}


def test_shared_token_plan_and_dispatch_recheck(mpi,tmp_path,monkeypatch):
    r = mpi.release
    monkeypatch.setattr(r,'ROOT',tmp_path)
    p = dict(roots={'lock':str(tmp_path/'lock')},qsub_path='/sge/qsub',qsub_timeout_seconds=5,sge_client_env={},
             queue_pending_policy='single_job_pilot',worker_budget_seconds=30)
    history = {job:dict(exit_status='0') for job in r.site.JOBS}
    release = dict(scratch_cwd=str(tmp_path),token=r.TOKEN,draft_sha256=r.DRAFT,client=p,
                   job_path=['/bin'],runtime={'cell':'default'})
    monkeypatch.setattr(r.f,'offline_profile',lambda:p)
    monkeypatch.setattr(r,'original',lambda profile:(dict(history=history),{},{}))
    monkeypatch.setattr(r,'deployment',lambda *a:release)
    def reconcile(profile,root):
        audit = root/('review-'+str(len(list(root.iterdir()))))
        audit.mkdir()
        return history,audit
    monkeypatch.setattr(r.site,'reconcile',reconcile)
    proofs = []
    def proof(profile,key,kind):
        proofs.append(kind)
        return {'ar_detail_policy':'test'}
    monkeypatch.setattr(r.f,'proof',proof)
    monkeypatch.setattr(r.f,'SubmissionStore',lambda profile:SimpleNamespace(guard=lambda:None,all_intents=lambda:[]))
    monkeypatch.setattr(r.f,'BoundedRunner',lambda _:None)
    monkeypatch.setattr(r.f,'snapshot',lambda *a:object())
    monkeypatch.setattr(r.f,'check_admission',lambda *a:dict(permitted=True))
    calls = []
    monkeypatch.setattr(r.f,'_admit_and_dispatch_locked',lambda *a:calls.append(a))
    prepared = r.run(SimpleNamespace(operation='prepare'))
    assert prepared['draft_sha256'] == '181841d6628138e6e55b619e563f30fac46fcb856995d303565bdbe33ce711e8'
    assert r.TOKEN == '367e645d9d1e4c94b00108bbab7fab7c'
    assert field.fence_path(p,r.LEG).name == 'node134-field-v1-open-d-mpi-v1.fence'
    assert prepared['fence_state'] == 'UNARMED' and prepared['token'] == r.TOKEN
    assert prepared['dispatch_allowed'] is False and not calls
    assert not field.fence_path(p,r.LEG).exists()
    args = SimpleNamespace(operation='submit',confirm_token=r.TOKEN,confirm_plan='wrong')
    with pytest.raises(InputError,match='OPERATOR_CONFIRMATION'):
        r.run(args)
    assert not calls
    args.confirm_plan = prepared['plan_sha256']
    r.run(args)
    assert proofs == ['rqs','dialect']*3 and len(calls) == 1
    assert calls[0][2:4] == (r.LEG,r.TOKEN) and calls[0][-1]['terminal_jobs'] == history


def test_signal_timeout_cleans_up_traced_tasks(mpi):
    report = {}
    with pytest.raises(InputError,match='MPI_TIMEOUT'):
        mpi.trace.observe(['/bin/sleep','20'],{},time.monotonic()+0.15,report,lambda _:None)
    assert report['cleanup'] == 'FORCED'
    assert not Path('/proc',str(report['root']['pid'])).exists()


def test_shared_pid_exec_requires_map_for_each_rank(mpi):
    trace,rows = fake_trace('rank-failure')
    trace['execs'][0].update(trace['forks'][0]['child'])
    trace['maps'] = trace['execs'][1:]
    mpi.supervisor.verify_map_coverage(trace)
    trace['maps'].pop()
    with pytest.raises(InputError,match='MPI_RUNTIME_MAP_COVERAGE'):
        mpi.supervisor.verify_map_coverage(trace)


def test_gcc_wrapper_environment_and_provenance(mpi,tmp_path,monkeypatch):
    r = mpi.release
    integrity = mpi.integrity
    monkeypatch.setenv('HOME',str(tmp_path))
    monkeypatch.setenv('OMPI_CC','icc')
    monkeypatch.setenv('LD_LIBRARY_PATH','/not-for-compilation')
    stage = tmp_path/'AI-Chem-runtime/evidence/step1-3-d/open-d-mpi-rehearsal-v1/build-abcdefgh'
    stage.mkdir(parents=True)
    witness = stage/'mpi-witness'
    payload = b'synthetic witness'
    monkeypatch.setattr(r.site,'WITNESS_BINARY',sha256(payload))
    monkeypatch.setattr(r,'compiler_identity',lambda path:dict(path=path,canonical=path,sha256='b'*64))
    expected = dict(LC_ALL='C',PATH='/usr/bin:/bin',OMPI_CC='/usr/bin/gcc',
                    LD_LIBRARY_PATH='/opt/intel/composer_xe_2013_sp1.3.174/compiler/lib/intel64')
    calls = []
    def query(argv,env,timeout):
        assert env == expected
        calls.append(argv)
        return b'4.4.7\n' if argv[-1]=='-dumpversion' else b'/usr/bin/gcc -lmpi\n'
    def compile_only(argv,env,check,umask):
        assert check and umask == 0o077 and env == expected
        calls.append(argv)
        witness.write_bytes(payload)
    monkeypatch.setattr(subprocess,'check_output',query)
    monkeypatch.setattr(subprocess,'run',compile_only)
    env = dict(os.environ)
    record = r.compile_witness(stage)
    assert dict(os.environ) == env
    assert record['environment'] == expected and record['binary_sha256'] == sha256(payload)
    assert record['source_sha256'] == sha256((r.TOOLS/'open_d_mpi_probe.c').read_bytes())
    assert (stage/'compiler.json').read_bytes() == canonical(record)
    assert calls == [['/usr/bin/gcc','-dumpversion'],[integrity.MPICC,'-show'],
                     [integrity.MPICC,'-std=c99','-O0','-Wall',str(r.TOOLS/'open_d_mpi_probe.c'),'-o',str(witness)]]
    assert calls[2] == record['argv']
    for key,value in [('environment',dict(expected,OMPI_CC='icc')),('show','icc -lmpi'),
                      ('argv',[]),('source_sha256','a'*64),('binary_sha256','f'*64)]:
        with pytest.raises(InputError,match='MPI_WITNESS_'):
            integrity.check_compiler(dict(record,**{key:value}),witness)
    stage.rename(stage.parent/'bin')
    published = stage.parent/'bin/mpi-witness'
    integrity.check_compiler(record,published)
    (published.parent/'compiler.txt').write_bytes(b'icc')
    with pytest.raises(InputError,match='MPI_WITNESS_PROVENANCE'):
        integrity.verify_witness(dict(compiler=record,witness=dict(path=str(published),sha256=sha256(payload))))


@pytest.mark.parametrize('external', [False, True], ids=['builtin-only', 'external-dso'])
def test_mpi_recursive_site_inventory_and_node_loader(mpi,tmp_path,monkeypatch,external):
    """Real readelf over tiny local fixtures. No MPI installation or execution."""
    import struct
    site = mpi.release.site
    integrity = mpi.integrity
    lib = tmp_path/'lib'
    lib.mkdir()
    monkeypatch.setenv('HOME',str(tmp_path))
    monkeypatch.setattr(site,'MPI_RPATH_OBJECTS',frozenset(str(lib/Path(k).name) for k in site.MPI_RPATH_OBJECTS))
    monkeypatch.setattr(site,'MPI_LIB',str(lib))
    leaf,core = 'libopen-rte.so.12','libmpi.so.12'
    root = tmp_path/'AI-Chem-runtime/evidence/step1-3-d/open-d-mpi-rehearsal-v1'
    witness = root/'bin/mpi-witness'
    witness.parent.mkdir(parents=True)
    def build(path,*flags,component=None,search=True):
        source = 'void _start(void){}'
        if component:
            source += ' int ' + component + ' = 1;'
        subprocess.run(['cc','-x','c','-','-x','none','-nostdlib','-Wl,--no-as-needed',
                        *(['-Wl,-rpath,'+str(lib)] if search else []),*flags,'-o',str(path)],check=True,input=source.encode())
    pal = 'libopen-pal.so.13'
    if not external:
        build(lib/pal,'-shared','-Wl,-soname,'+pal,component='mca_memory_linux_component',search=False)
    for target in sorted(site.MPI_RPATH_OBJECTS,reverse=True):
        name = Path(target).name
        soname = name.rsplit('.',2)[0]
        deps = [str(lib/leaf)] if soname == core else []
        if not external and soname == leaf:
            deps.append(str(lib/pal))
        component = None if external else {core:'mca_btl_self_component',leaf:'mca_plm_rsh_component'}.get(soname)
        build(target,'-shared','-Wl,--disable-new-dtags,-soname,'+soname,*deps,component=component)
        (lib/soname).symlink_to(name)
    plugins = lib/'openmpi'
    plugins.mkdir()
    if external:
        (plugins/'mca_example.so').symlink_to(lib/leaf)
    build(witness,'-Wl,--enable-new-dtags',str(lib/core))
    # Newer ld emits only RUNPATH. Give the fixture both tags on those hosts.
    data = bytearray(witness.read_bytes())
    offset, = struct.unpack_from('<Q',data,32)
    size,count = struct.unpack_from('<HH',data,54)
    ph = next(offset+i*size for i in range(count) if struct.unpack_from('<I',data,offset+i*size)[0] == 2)
    start,_,_,length = struct.unpack_from('<QQQQ',data,ph+8)
    tags = {struct.unpack_from('<Q',data,i)[0]:i for i in range(start,start+length,16)}
    if 15 not in tags:
        struct.pack_into('<Q',data,tags[21],15)
        data[tags[21]+8:tags[21]+16] = data[tags[29]+8:tags[29]+16]
    witness.write_bytes(data)
    witness.chmod(0o700)
    with pytest.raises(InputError,match='BOUNDARY_ELF_SEARCH_POLICY'):
        boundary.elf_interpreter(witness)
    digest = sha256(data)
    monkeypatch.setattr(site,'WITNESS_BINARY',digest)
    monkeypatch.setattr(boundary,'trusted_path',lambda path,owners=None:Path(path))
    monkeypatch.setattr(boundary,'protected_target',lambda path:Path(path).resolve(strict=True))
    monkeypatch.setattr(os,'geteuid',lambda:1078)
    chain = site.chain
    def fixture_chain(path):
        target,rows = chain(path)
        for row in rows:
            row['uid'] = 1078 if target == str(witness) else 0
            if 'effective_writable' in row:
                row['effective_writable'] = False
                row['mode'] &= ~0o022  # model protected parents for the temporary test tree
        return target,rows
    monkeypatch.setattr(site,'chain',fixture_chain)
    provenance = dict(source_sha256=site.WITNESS_SOURCE,binary_sha256=digest,
                      environment=integrity.compiler_environment(),version='4.4.7',show='/usr/bin/gcc -lmpi',
                      gcc=dict(path='/usr/bin/gcc'),wrapper=dict(path=integrity.MPICC),
                      argv=[integrity.MPICC,*integrity.WITNESS_FLAGS,str(mpi.release.TOOLS/'open_d_mpi_probe.c'),
                            '-o',str(root/'build-abcdefgh/mpi-witness')])
    (witness.parent/'compiler.json').write_bytes(canonical(provenance))
    (witness.parent/'compiler.txt').write_text(provenance['show'])
    monkeypatch.setattr(integrity,'cache_candidates',lambda:{})
    snapshot = integrity.snapshot
    sample = site.sample_elf
    def fixture_snapshot(path):
        if lib in Path(path).parents:
            return snapshot(path)
        return dict(path=site.ORTERUN if path == site.MPI else path,sha256='a'*64,components=[])
    def fixture_elf(path,**kwargs):
        if tmp_path in Path(path).parents:
            return sample(path,**kwargs)
        return dict(canonical=fixture_snapshot(path)['path'],sha256='a'*64,elf=dict(needed=[]))
    monkeypatch.setattr(integrity,'snapshot',fixture_snapshot)
    monkeypatch.setattr(site,'sample_elf',fixture_elf)
    review = integrity.inventory(witness,dict(dependencies=dict(shell={})),provenance)
    review.update(compiler=provenance,witness=dict(path=str(witness),sha256=digest))
    integrity.verify_witness(review)
    integrity.mpi_only(dict(review,execution_scope='mpi-only'))
    assert review['closures'].keys() == {site.MPI}
    assert site.VASP not in review['runtime_files'] and site.VASP not in review['rank_map_pins']
    assert review['witness_elf']['interpreters'] == ['/lib64/ld-linux-x86-64.so.2']
    assert review['witness_elf']['needed'] == [core]
    needed = (core,leaf) if external else (core,leaf,pal)
    assert set(review['witness_closure']) == set(needed)
    evidence = integrity.verify_components(review)
    assert evidence == review['mca_inventory']
    if external:
        assert set(evidence['external']) == {str(plugins/'mca_example.so')}
        assert all(not pin['symbols'] for pin in evidence['builtin'].values())
    else:
        assert not evidence['external']
        assert {k: v['symbols'] for k,v in evidence['builtin'].items()} == {
            'libmpi':['mca_btl_self_component'],
            'libopen-rte':['mca_plm_rsh_component'],
            'libopen-pal':['mca_memory_linux_component'],
        }
        for record in evidence['builtin'].values():
            assert record['sha256'] == sha256(Path(record['path']).read_bytes())
        before = integrity.component_symbols
        with monkeypatch.context() as patch:
            patch.setattr(integrity,'component_symbols',lambda pin: [] if pin['path'] == str(lib/pal) else before(pin))
            with pytest.raises(InputError,match='MPI_COMPONENTS_MISSING:libopen-pal'):
                integrity.verify_components(review)
    added = plugins/'mca_unexpected.so'
    added.symlink_to(lib/leaf)
    with pytest.raises(InputError,match='MPI_COMPONENT_SET'):
        integrity.verify_components(review)
    added.unlink()
    assert integrity.verify_components(review) == evidence
    assert site.MPI_RPATH_OBJECTS <= review['runtime_files'].keys()
    pins = review['runtime_files']
    integrity.measure(pins)
    loader = '/lib64/ld-linux-x86-64.so.2'
    listing = (''.join(f'{name} => {lib/name} (0x01)\n' for name in needed)+loader+' (0x02)\n').encode()
    def replay():
        return site.loader_objects(listing,str(witness),review['witness_closure'],dict(elf=review['witness_elf']),
                                   str(Path(loader).resolve()))
    assert replay()[core]['elf']['needed'] == [leaf]
    canonical_leaf = (lib/leaf).resolve()
    review['rank_map_pins'][str(canonical_leaf)] = '0'*64
    with pytest.raises(InputError,match='MPI_LIBRARY_PIN'):
        integrity.verify_search_pins(review)
    with canonical_leaf.open('ab') as stream:
        stream.write(b'drift')
    with pytest.raises(InputError,match='MPI_RUNTIME_CHANGED.*canonical=.*libopen-rte.*sha256'):
        integrity.measure(pins)
    with pytest.raises(InputError,match='OPEN_D_NODE_LIBRARY_PINS.*canonical=.*libopen-rte'):
        replay()
    witness.write_bytes(data+b'drift')
    with pytest.raises(InputError,match='OPEN_D_WITNESS_PIN.*operand=.*mpi-witness'):
        sample(witness,witness_digest=digest)


@pytest.fixture
def rejected_mpi_job(mpi,tmp_path,monkeypatch):
    r = mpi.release
    root = tmp_path/r.site.MPI_ROOT
    recovery = tmp_path/r.site.MPI_RECOVERY_ROOT
    recovery.mkdir()
    (root/'bin/src').mkdir(parents=True)
    monkeypatch.setattr(r,'ROOT',root)
    monkeypatch.setattr(r,'RECOVERY_ROOT',recovery)
    sources = {name:b'# synthetic pinned historical source\n' for name in r.PRIOR_SOURCE}
    monkeypatch.setattr(r,'PRIOR_SOURCE',{name:sha256(data) for name,data in sources.items()})
    for name,data in sources.items():
        (root/'bin/src'/name).write_bytes(data)
    profile = dict(roots={'lock':str(tmp_path)},qsub_path='/sge/qsub',qsub_timeout_seconds=5,
                   sge_client_env={},expected_owner={'name':'operator'})
    history = {job:dict(token=job) for job in r.site.JOBS}
    release = dict(token=r.TOKEN,draft_sha256=r.DRAFT,client=profile,scratch_cwd=str(root),
                   job_path=['/bin'],runtime={'cell':'default'},candidate_sha256=r.site.CANDIDATE,
                   entry={'path':str(root/'bin/rehearsal-entry')},rqs_sha256='1'*64,dialect_sha256='2'*64,
                   python_pins={str(root/'bin/src'/name):digest for name,digest in r.PRIOR_SOURCE.items()},
                   **r.site.STRICT)
    release_digest = sha256(canonical(release))
    spec = r.spec_for(profile,release)
    fence = dict(token=r.TOKEN,draft_sha256=r.DRAFT,root=str(root),terminal_jobs=history,
                 argv=list(spec.argv),command_digest=r.command_digest(spec),release_sha256=release_digest,
                 rqs_sha256='1'*64,dialect_sha256='2'*64,
                 admission=dict(cap=320,S_requested=32,S_seen=256,S_unseen=32,permitted=True))
    fence_path = field.fence_path(profile,r.LEG)
    fence_path.write_bytes(canonical(fence))
    issue = f'OPEN_D_INSTALLER_SCOPE:operand={r.site.VASP} canonical={r.site.VASP}'
    files = {'mpi-release.json':canonical(release),'mpi-start.json':canonical(dict(job=r.JOB,token=r.TOKEN,
                 release_sha256=release_digest,supervisor=dict(pid=42,start_ticks=3))),
             'mpi-failure.json':canonical(dict(issue=issue,kind='InputError',**r.site.STRICT)),
             'joined.log':f'  File "open_d_site.py", line 458, in node_prerequisites\nai_chem_input.errors.InputError: {issue}\n'.encode(),
             r.LEG+'.id':r.JOB.encode(),r.LEG+'.qsub.stdout':r.JOB.encode()+b'\n',r.LEG+'.qsub.stderr':b''}
    for name,data in files.items():
        (root/name).write_bytes(data)
    accounting = dict(jobnumber=r.JOB,jobname='ac_'+r.TOKEN,owner='operator',qname='all.q',
                      hostname='node134',granted_pe='mpi_32',slots='32',arid='undefined',failed='0',exit_status='0')
    calls = []
    def verify_absent(p,a,j,t):
        # The historical reconciliation already wrote active.stdout in the
        # parent audit. Query persistence must use a separate directory.
        assert a.name == 'job-39913'
        r.f.save(a/'active.stdout',b'no matching job')
        calls.append((j,t))
    monkeypatch.setattr(r.diag,'verify_absent',verify_absent)
    def query(p,a,kind,args,name):
        assert (kind,args,name) == ('qacct',['-j',r.JOB],'qacct')
        return SimpleNamespace(stdout=''.join(f'{k} {v}\n' for k,v in accounting.items()).encode(),
                               stderr=b'',spawn_status='PROCESS_STARTED',returncode=0,
                               timed_out=False,output_overflow=False)
    monkeypatch.setattr(r.diag,'query',query)
    return SimpleNamespace(r=r,root=root,recovery=recovery,profile=profile,history=history,files=files,
                           fence=fence_path,accounting=accounting,calls=calls,digest=sha256(canonical(fence)))


def test_rejected_mpi_recovery_pins_history_and_is_repeatable(rejected_mpi_job):
    job = rejected_mpi_job
    r = job.r
    args = SimpleNamespace(operation='prepare-recovery',confirm_prior_fence=job.digest)
    contexts = []
    for name in ('first','second'):
        audit = job.recovery/name
        audit.mkdir()
        terminal, context = r.recovery_context(job.profile,args,job.history,audit)
        assert terminal[r.JOB] == context['failure']
        assert context['failure']['terminal'] is True and context['failure']['acceptance'] == 'REJECTED'
        assert context['failure']['mpi_witness'] == 'NOT_REACHED'
        assert context['failure']['supervisor_exit'] == 'NOT_INDEPENDENTLY_OBSERVED'
        assert context['failure']['exit_status'] == '0'
        contexts.append(context)
    assert contexts[0] == contexts[1] and contexts[0]['token'] != r.TOKEN
    assert job.calls == [(r.JOB,r.TOKEN)]*2
    assert sha256(job.fence.read_bytes()) == job.digest
    assert not job.fence.with_suffix('.terminal').exists()
    assert all((job.root/name).read_bytes() == data for name,data in job.files.items())
    recovery_fence = field.fence_path(job.profile,r.RECOVERY_LEG)
    assert recovery_fence != job.fence and not recovery_fence.exists()
    # Even when competing paths could pass the historical-fence guard, an
    # armed recovery fence independently blocks their admission.
    job.fence.with_suffix('.terminal').write_text(job.digest)
    recovery_fence.write_bytes(b'armed')
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        field.guard_live_admission(job.profile)
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        r.site.reconcile(job.profile,job.recovery,recovery=True)
    assert recovery_fence.read_bytes() == b'armed'


@pytest.mark.parametrize('alteration,code',[
    ('rank-evidence','MPI_PRIOR_LAUNCH_EVIDENCE'),('failure','MPI_PRIOR_FAILURE'),
    ('accounting-owner','FIELD_ACCOUNTING_IDENTITY'),('fence','OPEN_D_SITE_PIN'),
    ('archived-source','OPEN_D_SITE_PIN'),('identity','MPI_PRIOR_JOB_ID'),
])
def test_recovery_rejects_changed_predecessor(rejected_mpi_job,alteration,code):
    job = rejected_mpi_job
    r = job.r
    if alteration == 'rank-evidence':
        (job.root/'rank-evidence').mkdir()
    elif alteration == 'failure':
        (job.root/'joined.log').write_bytes(b'scheduler exit 0 only\n')
    elif alteration == 'accounting-owner':
        job.accounting['owner'] = 'other'
    elif alteration == 'fence':
        job.fence.write_bytes(b'changed')
    elif alteration == 'archived-source':
        (job.root/'bin/src/open_d_site.py').write_bytes(b'changed')
    else:
        (job.root/(r.LEG+'.id')).write_text('39914')
    with pytest.raises(InputError,match=code):
        r.recovery_context(job.profile,SimpleNamespace(operation='prepare-recovery',confirm_prior_fence=job.digest),
                           job.history,job.recovery)
    assert not (job.recovery/'intent.draft.json').exists()
    assert not field.fence_path(job.profile,r.RECOVERY_LEG).exists()


def test_recovery_plan_reconciles_and_requires_new_operator_confirmation(rejected_mpi_job,monkeypatch):
    job = rejected_mpi_job
    r = job.r
    job.recovery.chmod(0o700)
    profile = dict(job.profile,queue_pending_policy='single_job_pilot',worker_budget_seconds=30)
    monkeypatch.setattr(r.f,'offline_profile',lambda:profile)
    monkeypatch.setattr(r,'original',lambda _: (dict(history=job.history),{},{}))
    def historical(p,root,*,recovery,collect):
        assert recovery and not collect
        audit = root/('audit-'+str(len(list(root.iterdir()))))
        audit.mkdir()
        return job.history,audit
    monkeypatch.setattr(r.site,'reconcile',historical)
    def deployment(p,policy,runtime,prepare,*,recovery):
        return dict(client=p,scratch_cwd=str(job.recovery),token=recovery['token'],
                    draft_sha256=recovery['draft_sha256'],job_path=['/bin'],runtime={'cell':'default'})
    monkeypatch.setattr(r,'deployment',deployment)
    monkeypatch.setattr(r.f,'proof',lambda *a:{'ar_detail_policy':'fixture'})
    monkeypatch.setattr(r.f,'SubmissionStore',lambda _:SimpleNamespace(guard=lambda:None,all_intents=lambda:[]))
    monkeypatch.setattr(r.f,'BoundedRunner',lambda _:None)
    monkeypatch.setattr(r.f,'snapshot',lambda *a:object())
    monkeypatch.setattr(r.f,'check_admission',lambda *a:dict(permitted=True,cap=320,S_requested=32))
    dispatches = []
    monkeypatch.setattr(r.f,'_admit_and_dispatch_locked',lambda *a:dispatches.append(a))
    plan = r.run(SimpleNamespace(operation='prepare-recovery',confirm_prior_fence=job.digest))
    assert plan['fence_state'] == 'UNARMED' and not dispatches
    assert plan['terminal_jobs'][r.JOB]['acceptance'] == 'REJECTED'
    args = SimpleNamespace(operation='submit-recovery',confirm_prior_fence=job.digest,
                           confirm_token=r.TOKEN,confirm_plan=plan['plan_sha256'])
    with pytest.raises(InputError,match='FIELD_OPERATOR_CONFIRMATION'):
        r.run(args)
    args.confirm_token = plan['token']
    r.run(args)
    assert len(dispatches) == 1
    assert dispatches[0][2:4] == (r.RECOVERY_LEG,plan['token'])
    assert dispatches[0][-1]['terminal_jobs'] == plan['terminal_jobs']


def test_recovery_build_copies_the_verified_witness_without_recompiling(mpi,tmp_path,monkeypatch):
    r = mpi.release
    original = tmp_path/r.site.MPI_ROOT
    recovery = tmp_path/r.site.MPI_RECOVERY_ROOT
    (original/'bin').mkdir(parents=True)
    recovery.mkdir()
    (tmp_path/'apps/glibc-static-2.12-1.209.el6/usr/lib64').mkdir(parents=True)
    monkeypatch.setenv('HOME',str(tmp_path))
    monkeypatch.setattr(r,'ROOT',original)
    monkeypatch.setattr(r,'sources',lambda:{})
    monkeypatch.setattr(r,'python_pins',lambda *a:{})
    monkeypatch.setattr(boundary,'verify_pin',lambda pin,**kw:Path(pin['path']))
    monkeypatch.setattr(boundary,'elf_interpreter',lambda *a,**kw:None)
    witness = original/'bin/mpi-witness'
    witness.write_bytes(b'original pinned witness')
    prior = dict(witness=dict(path=str(witness),sha256=sha256(witness.read_bytes())),
                 compiler=dict(show='/usr/bin/gcc -lmpi'),runtime_files={},component_closure={},
                 rank_map_pins={},witness_elf={},witness_closure={},mca_inventory={},
                 closures={r.site.MPI:{},r.site.VASP:{}})
    monkeypatch.setattr(r,'compile_witness',lambda *a:pytest.fail('recompiled the witness'))
    def inventory(path,policy,compiler):
        assert path.read_bytes() == witness.read_bytes() and compiler == prior['compiler']
        return dict({k:prior[k] for k in ('runtime_files','component_closure','rank_map_pins','witness_elf',
                                        'witness_closure','mca_inventory')},closures={r.site.MPI:{}})
    monkeypatch.setattr(r.integrity,'inventory',inventory)
    def native_build(argv,**kwargs):
        assert argv[0] == 'cc' and argv[-1].endswith('/rehearsal-entry') and '-static' in argv
        Path(argv[-1]).write_bytes(b'synthetic static entry')
    monkeypatch.setattr(subprocess,'run',native_build)
    built = r.build({},dict(python={'path':'/usr/bin/python3'}),recovery,'f'*32,prior)
    assert (recovery/'bin/mpi-witness').read_bytes() == witness.read_bytes()
    assert built['witness']['sha256'] == prior['witness']['sha256']
    assert (recovery/'bin/compiler.json').read_bytes() == canonical(prior['compiler'])
    assert b'"' + b'f'*32 + b'"' in (recovery/'bin/mpi_release.h').read_bytes()
    assert built['closures'].keys() == {r.site.MPI}


def test_offline_map_replay_uses_node_measurements_without_stat(mpi,monkeypatch):
    witness = '/node-only/bin/mpi-witness'
    libc = '/node-only/lib/libc.so.6'
    raw = (f'100-200 r-xp 00000000 1f:aa 655 {witness}\n'
           f'200-300 r-xp 00000000 08:14 812 {libc}\n')
    review = dict(rank_map_pins={libc:'b'*64},witness={'path':witness,'sha256':'a'*64},
                  witness_closure={'libc.so.6':{'path':libc,'sha256':'b'*64}})
    evidence = {witness:dict(identity=[31,170,655],sha256='a'*64),
                libc:dict(identity=[8,20,812],sha256='b'*64)}
    monkeypatch.setattr(mpi.integrity,'verify_maps',lambda *a:pytest.fail('used master stat'))
    events = [dict(maps=raw,exe=witness)]
    assert mpi.integrity.verify_loaded(events,review,node_verified=evidence) == evidence
    with pytest.raises(InputError,match='MPI_MAPPING_REPLAY'):
        mpi.integrity.verify_loaded(events,review,node_verified={**evidence,libc:dict(identity=[8,20,1],sha256='b'*64)})


def test_traced_cwd_rejects_a_replaced_directory_at_same_path(mpi):
    baseline = dict(metadata={'path':'/job'},identity=[10,11])
    mpi.supervisor.verify_trace_cwd([dict(cwd='/job',cwd_identity=[10,11])],baseline)
    with pytest.raises(InputError,match='OPEN_D_CWD_CHANGED:.*tracee_identity'):
        mpi.supervisor.verify_trace_cwd([dict(cwd='/job',cwd_identity=[11,11])],baseline)


def test_successor_binds_both_rejections_and_keeps_both_fences(rejected_mpi_job,monkeypatch,tmp_path):
    prior = rejected_mpi_job
    r = prior.r
    review = tmp_path/'prior-review'
    review.mkdir()
    first,_ = r.reconcile_rejected(prior.profile,r.private_dir(review/'job-39913'),prior.digest,prior.history)
    root = prior.recovery
    next_root = tmp_path/r.site.MPI_CWD_RECOVERY_ROOT
    next_root.mkdir()
    monkeypatch.setattr(r,'CWD_RECOVERY_ROOT',next_root)
    (root/'bin/src').mkdir(parents=True)
    old_source = b'# fixture for deployed OPEN_D_CWD_CHANGED path\n'
    old_sources = {name:sha256(old_source) for name in r.CWD_PRIOR_SOURCE}
    monkeypatch.setattr(r,'CWD_PRIOR_SOURCE',old_sources)
    for name in old_sources:
        (root/'bin/src'/name).write_bytes(old_source)
    history = {**prior.history,r.JOB:first}
    old_token = 'a'*32
    fence_path = field.fence_path(prior.profile,r.RECOVERY_LEG)
    draft = dict(leg=r.RECOVERY_LEG,token=old_token,fence=str(fence_path),history=history,
                 candidate_sha256=r.site.CANDIDATE,**r.site.STRICT)
    (root/'intent.draft.json').write_bytes(canonical(draft))
    draft_sha = sha256(canonical(draft))
    release = dict(token=old_token,draft_sha256=draft_sha,client=prior.profile,scratch_cwd=str(root),
                   job_path=['/bin'],runtime={'cell':'default'},candidate_sha256=r.site.CANDIDATE,
                   entry={'path':str(root/'bin/rehearsal-entry')},rqs_sha256='1'*64,dialect_sha256='2'*64,
                   python_pins={str(root/'bin/src'/name):digest for name,digest in old_sources.items()},
                   draft=str(root/'intent.draft.json'),leg=r.RECOVERY_LEG,execution_scope='mpi-only',
                   prior_failure=first,cwd_identity=[17,18],**r.site.STRICT)
    release_sha = sha256(canonical(release))
    spec = r.spec_for(prior.profile,release,recovery=dict(token=old_token,draft_sha256=draft_sha))
    fence = dict(token=old_token,draft_sha256=draft_sha,root=str(root),terminal_jobs=history,
                 argv=list(spec.argv),command_digest=r.command_digest(spec),release_sha256=release_sha,
                 rqs_sha256='1'*64,dialect_sha256='2'*64,
                 admission=dict(cap=320,S_requested=32,S_seen=256,S_unseen=32,permitted=True))
    fence_path.write_bytes(canonical(fence))
    issue = 'OPEN_D_CWD_CHANGED'
    files = {'mpi-release.json':canonical(release),'mpi-start.json':canonical(dict(job=r.CWD_JOB,token=old_token,
                 release_sha256=release_sha,supervisor=dict(pid=42,start_ticks=3))),
             'mpi-failure.json':canonical(dict(issue=issue,kind='InputError',**r.site.STRICT)),
             'joined.log':b'in fixed_environment\nin check_bash_entry\nai_chem_input.errors.InputError: OPEN_D_CWD_CHANGED\n',
             r.RECOVERY_LEG+'.id':r.CWD_JOB.encode(),r.RECOVERY_LEG+'.qsub.stdout':r.CWD_JOB.encode()+b'\n',
             r.RECOVERY_LEG+'.qsub.stderr':b''}
    for name,data in files.items():
        (root/name).write_bytes(data)
    earlier_query = r.diag.query
    def query(p,a,kind,args,name):
        if args[-1] == r.JOB:
            return earlier_query(p,a,kind,args,name)
        assert args == ['-j',r.CWD_JOB]
        acct = dict(prior.accounting,jobnumber=r.CWD_JOB,jobname='ac_'+old_token)
        return SimpleNamespace(stdout=''.join(f'{k} {v}\n' for k,v in acct.items()).encode(),
                               stderr=b'',spawn_status='PROCESS_STARTED',returncode=0,
                               timed_out=False,output_overflow=False)
    monkeypatch.setattr(r.diag,'query',query)
    monkeypatch.setattr(r.diag,'verify_absent',lambda p,a,j,t:prior.calls.append((j,t)))
    digest = sha256(canonical(fence))
    args = SimpleNamespace(operation='prepare-cwd-recovery',confirm_prior_fence=prior.digest,confirm_cwd_fence=digest)
    audit = next_root/'review'
    audit.mkdir()
    terminal,context = r.recovery_context(prior.profile,args,prior.history,audit)
    assert context['token'] not in (r.TOKEN,old_token)
    assert context['release'] == release and terminal[r.JOB] == first
    assert terminal[r.CWD_JOB]['acceptance'] == 'REJECTED'
    assert terminal[r.CWD_JOB]['mpi_witness'] == 'NOT_REACHED'
    assert prior.calls[-2:] == [(r.JOB,r.TOKEN),(r.CWD_JOB,old_token)]
    assert sha256(prior.fence.read_bytes()) == prior.digest and sha256(fence_path.read_bytes()) == digest
    assert all((root/name).read_bytes() == data for name,data in files.items())
    assert not any(f.with_suffix('.terminal').exists() for f in (prior.fence,fence_path))
    new_fence = field.fence_path(prior.profile,r.CWD_RECOVERY_LEG)
    assert not new_fence.exists()
    new_fence.write_text('armed')
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        r.site.reconcile(prior.profile,next_root,recovery=True,cwd_recovery=True)


@pytest.mark.parametrize('search_failure',[False,True],ids=['40016','40017'])
def test_rejected_preflight_reconciles_and_preserves_original(mpi,tmp_path,monkeypatch,search_failure):
    r = mpi.release
    root = tmp_path/(r.site.MPI_RUNTIME_RECOVERY_ROOT if search_failure else r.site.MPI_CWD_RECOVERY_ROOT)
    (root/'bin/src').mkdir(parents=True)
    monkeypatch.setattr(r,'RUNTIME_RECOVERY_ROOT' if search_failure else 'CWD_RECOVERY_ROOT',root)
    old_source = b'# pinned historical preflight control flow\n'
    variable = 'SEARCH_PRIOR_SOURCE' if search_failure else 'RUNTIME_PRIOR_SOURCE'
    sources = {name:sha256(old_source) for name in getattr(r,variable)}
    monkeypatch.setattr(r,variable,sources)
    for name in sources:
        (root/'bin/src'/name).write_bytes(old_source)

    profile = dict(roots={'lock':str(tmp_path)},qsub_path='/sge/qsub',qsub_timeout_seconds=5,sge_client_env={},
                   expected_owner={'name':'operator'})
    history = {r.JOB:dict(token=r.TOKEN,acceptance='REJECTED'),r.CWD_JOB:dict(token='b'*32,acceptance='REJECTED')}
    token = 'c'*32
    if search_failure:
        history[r.RUNTIME_JOB] = dict(token='e'*32,acceptance='REJECTED')
    earlier = r.RUNTIME_JOB if search_failure else r.CWD_JOB
    job = r.SEARCH_JOB if search_failure else r.RUNTIME_JOB
    leg = r.RUNTIME_RECOVERY_LEG if search_failure else r.CWD_RECOVERY_LEG
    fence_path = field.fence_path(profile,leg)
    draft = dict(leg=leg,token=token,fence=str(fence_path),history=history,candidate_sha256=r.site.CANDIDATE,
                 **r.site.STRICT)
    (root/'intent.draft.json').write_bytes(canonical(draft))
    draft_sha = sha256(canonical(draft))
    cwd = dict(path=str(root),uid=1078,gid=100,mode=0o700)
    release = dict(version=4 if search_failure else 3,token=token,draft_sha256=draft_sha,client=profile,scratch_cwd=str(root),
                   job_path=['/bin'],runtime={'cell':'default'},candidate_sha256=r.site.CANDIDATE,
                   entry={'path':str(root/'bin/rehearsal-entry')},rqs_sha256='1'*64,dialect_sha256='2'*64,
                   python_pins={str(root/'bin/src'/name):digest for name,digest in sources.items()},
                   draft=str(root/'intent.draft.json'),leg=leg,execution_scope='mpi-only',
                   prior_failure=history[earlier],cwd_metadata=cwd,**r.site.STRICT)
    if search_failure:
        release['runtime_files'] = {f'operand{i}':{} for i in range(73)}
    release_sha = sha256(canonical(release))
    spec = r.spec_for(profile,release,recovery=dict(token=token,draft_sha256=draft_sha,root=root))
    fence = dict(token=token,draft_sha256=draft_sha,root=str(root),terminal_jobs=history,argv=list(spec.argv),
                 command_digest=r.command_digest(spec),release_sha256=release_sha,rqs_sha256='1'*64,
                 dialect_sha256='2'*64,admission=dict(cap=320,S_requested=32,S_seen=256,S_unseen=32,permitted=True))
    fence_path.write_bytes(canonical(fence))
    issue = ('MPI_NODE_PREFLIGHT:5' if search_failure else
             'MPI_RUNTIME_CHANGED:operand=/bin/bash canonical=/bin/bash changed=sha256')
    function = 'preflight' if search_failure else 'measure'
    paths = {'mpi-release.json':canonical(release),
             'mpi-start.json':canonical(dict(job=job,token=token,release_sha256=release_sha,
                                            supervisor=dict(pid=42,start_ticks=3))),
             'mpi-failure.json':canonical(dict(issue=issue,kind='InputError',**r.site.STRICT)),
             'cwd.before.json':canonical(dict(metadata=cwd,identity=[71,82])),
             'joined.log':f'in supervise\nin {function}\nai_chem_input.errors.InputError: {issue}\n'.encode(),
             leg+'.id':job.encode(),leg+'.qsub.stdout':job.encode()+b'\n',leg+'.qsub.stderr':b''}
    if search_failure:
        retained = dict(release_sha256=release_sha,host='node134',
                        allocation=dict(job=job,token=token,entry=list(spec.argv[-3:])),
                        loader_probes='BLOCKED_BY_PREFLIGHT_DISCREPANCIES',startup={},
                        issues=[dict(check=path,code=code) for path,code in r.SEARCH_ISSUES.items()],
                        runtime_files=release['runtime_files'])
        paths['node-runtime.json'] = canonical(retained)
    for name,data in paths.items():
        (root/name).write_bytes(data)
    calls = []
    monkeypatch.setattr(r.diag,'verify_absent',lambda p,a,job,t:calls.append((job,t)))
    monkeypatch.setattr(r.diag,'query',lambda p,a,k,args,n:SimpleNamespace(stdout=b'accounting fixture'))
    monkeypatch.setattr(r.diag,'accounting',lambda *a:dict(failed='0',exit_status='0'))
    audit = tmp_path/'audit'
    audit.mkdir()
    result,retained = r.reconcile_rejected(profile,audit,sha256(canonical(fence)),history,runtime_failure=not search_failure,search_failure=search_failure)
    assert retained == release and calls == [(job,token)]
    assert result['mpi_witness'] == 'NOT_REACHED' and result['acceptance'] == 'REJECTED'
    assert result['cwd_before_sha256'] == sha256(paths['cwd.before.json'])
    if search_failure:
        assert result['node_runtime_sha256'] == sha256(paths['node-runtime.json'])
    assert all((root/name).read_bytes() == data for name,data in paths.items())
    assert fence_path.read_bytes() == canonical(fence) and not fence_path.with_suffix('.terminal').exists()
    (root/'rank-evidence').mkdir()
    with pytest.raises(InputError,match='MPI_PRIOR_LAUNCH_EVIDENCE'):
        r.reconcile_rejected(profile,audit,sha256(canonical(fence)),history,runtime_failure=not search_failure,search_failure=search_failure)
    new_leg = r.SEARCH_RECOVERY_LEG if search_failure else r.RUNTIME_RECOVERY_LEG
    new_fence = field.fence_path(profile,new_leg)
    assert new_leg in field.FIELD_LEGS and not new_fence.exists()
    new_fence.write_text('armed')
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        r.site.reconcile(profile,tmp_path/'successor',recovery=True,cwd_recovery=True,runtime_recovery=True,search_recovery=search_failure)


def test_tracer_keeps_and_rejects_an_unapproved_map_at_the_sample(mpi):
    record = {}
    def reject(event):
        assert event['maps']
        raise InputError('FIXTURE_UNKNOWN_MAP')
    with pytest.raises(InputError,match='FIXTURE_UNKNOWN_MAP'):
        mpi.trace.observe(['/bin/true'],{},time.monotonic()+5,record,lambda _:None,validate_maps=reject)
    assert len(record['maps']) == 1 and record['cleanup'] == 'FORCED'
    assert not Path('/proc',str(record['root']['pid'])).exists()


def rank_execs(site,root):
    witness = str(root/'bin/mpi-witness')
    case = 'rank-failure'
    i = '/opt/intel/composer_xe_2013_sp1.3.174/compiler/lib/intel64'
    m = '/opt/intel/composer_xe_2013_sp1.3.174/mkl/lib/intel64/'
    o = '/opt/mpi/intel-14.0.3/openmpi-1.10.7/lib'
    return [dict(pid=pid,start_ticks=10,exe=exe,argv=argv,cwd=str(root),cwd_identity=[71,82],library_path=[ld])
            for pid,exe,argv,ld in (
                (101,'/bin/bash',['/bin/bash','./rank-failure.bash'],i),
                (102,site.ORTERUN,[site.MPI,'-np','32','-machinefile','/tmp/40050.1.all.q/machines',witness,case],
                 ':'.join([i,m,i])),
                (103,witness,[witness,case],':'.join([o,o,i,m,i])))]


@pytest.mark.parametrize('index,role',enumerate(('bash','launcher','witness')))
def test_exec_and_replay_exact_library_environment(mpi,tmp_path,index,role,monkeypatch):
    import json
    site = mpi.release.site
    supervisor = mpi.supervisor
    event = rank_execs(site,tmp_path)[index]
    tmp = '/tmp/40050.1.all.q'
    monkeypatch.setenv('TMPDIR',tmp)
    monkeypatch.setattr(site,'node_cwd',lambda *args:None)
    monkeypatch.setattr(supervisor,'inspect',lambda exe:dict(sha256='a'*64))
    release = dict(runtime=dict(shell=dict(path='/bin/bash')),scratch_cwd=str(tmp_path),cwd_metadata={},
                   witness=dict(path=str(tmp_path/'bin/mpi-witness'),sha256='a'*64),rank_map_pins={event['exe']:'a'*64})
    cwd = dict(metadata=dict(path=str(tmp_path)),identity=[71,82])
    supervisor.validate_exec(event,release,'rank-failure',cwd)
    expected, = event['library_path']
    assert site.role_paths()[role] == expected
    assert site.search_scope({role:expected})['library_paths'][role] == expected
    for bad in ['/tmp:'+expected,expected+':',expected.replace('intel64/','intel64'),
                ':'.join(sorted(set(expected.split(':')))),site.role_paths()['launcher']]:
        if bad == expected:
            continue
        with pytest.raises(InputError,match='MPI_LIBRARY_ENVIRONMENT') as exc:
            supervisor.check_exec(dict(event,library_path=[bad]),release,'rank-failure',tmp)
        assert json.loads(exc.value.field) == dict(pid=event['pid'],role=role,expected=[expected],actual=[bad])
        with pytest.raises(InputError,match='OPEN_D_LIBRARY_TAIL'):
            site.search_scope({role:bad})
    with pytest.raises(InputError,match='MPI_LIBRARY_ENVIRONMENT'):
        supervisor.validate_exec(dict(event,library_path=[expected,expected]),release,'rank-failure',cwd)


def test_40050_first_witness_rejection_replay(mpi,tmp_path,monkeypatch):
    r = mpi.release
    root = tmp_path
    (root/'rank-evidence').mkdir()
    scope = dict(job='40050',token='a'*32,entry=['entry','digest','token'])
    release = dict(runtime=dict(shell=dict(path='/bin/bash')),witness=dict(path=str(root/'bin/mpi-witness')),
                   draft_sha256='d'*64)
    start = dict(token=scope['token'],release_sha256='e'*64,supervisor=dict(pid=80,start_ticks=2))
    spec = SimpleNamespace(argv=scope['entry'])
    cwd = dict(metadata=dict(path=str(root)),identity=[71,82])
    node = dict(allocation=scope,runtime_files=list(range(73)),candidate_search=dict(rtkaio=dict(scope='EXCLUDED')),
                startup={role:dict(selected=list(range(n))) for role,n in dict(bash=3,launcher=14,witness=15).items()})
    (root/'node-runtime.json').write_bytes(canonical(node))
    def replay(old,report,allocation,*,archived):
        assert archived and old == release and report == node and scope == allocation
        return dict(rank_map_pins={})
    monkeypatch.setattr(r.node_runtime,'replay',replay)
    def pid(n):
        return dict(pid=n,start_ticks=10)
    trace = dict(release_sha256=start['release_sha256'],supervisor=start['supervisor'],allocation=scope,
                 manifest=release['draft_sha256'],case='rank-failure',cleanup='FORCED',waits=[],root=pid(101),
                 forks=[dict(parent=pid(i-1),child=pid(i)) for i in range(102,106)],execs=rank_execs(r.site,root))
    path = root/'rank-failure.wait.json'
    path.write_bytes(canonical(trace))
    result = r.rejected_rank_exec(root,release,start,spec,cwd)
    assert result['mpi_witness'] == 'FIRST_EXEC_OBSERVED' and result['cleanup'] == 'FORCED'
    assert result['rank_cleanup'] == result['mpi_initialization'] == result['rank_termination'] == 'UNVERIFIED'
    assert result['rank_failure_wait_sha256'] == sha256(path.read_bytes())
    assert result['node_runtime_sha256'] == sha256(canonical(node))
    path.write_bytes(canonical(dict(trace,cleanup='REAPED')))
    with pytest.raises(InputError,match='MPI_PRIOR_RANK_TRACE'):
        r.rejected_rank_exec(root,release,start,spec,cwd)
    trace['execs'][2]['library_path'] = trace['execs'][1]['library_path']
    path.write_bytes(canonical(trace))
    with pytest.raises(InputError,match='MPI_LIBRARY_ENVIRONMENT'):
        r.rejected_rank_exec(root,release,start,spec,cwd)
    profile = dict(roots={'lock':str(root)})
    assert r.RANK_RECOVERY_LEG in field.FIELD_LEGS
    field.fence_path(profile,r.RANK_RECOVERY_LEG).write_bytes(b'armed')
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        r.site.reconcile(profile,root,recovery=True,cwd_recovery=True,runtime_recovery=True,
                         search_recovery=True,rank_recovery=True)


def test_collector_replays_witness_exec_before_accepting_rank_files(mpi,tmp_path,monkeypatch):
    r = mpi.release
    job,token,leg = '41000','1'*32,r.RANK_RECOVERY_LEG
    profile = dict(roots={'lock':str(tmp_path)})
    spec = SimpleNamespace(argv=['entry','digest',token])
    scope = dict(job=job,token=token,entry=spec.argv)
    start = dict(job=job,token=token,supervisor=dict(pid=10,start_ticks=12))
    cwd = dict(metadata=dict(path=str(tmp_path)),identity=[71,82])
    release = dict(scratch_cwd=str(tmp_path),token=token,leg=leg,draft_sha256='2'*64,mca_inventory={},
                   cwd_metadata=cwd['metadata'],runtime=dict(shell=dict(path='/bin/bash')),
                   witness=dict(path=str(tmp_path/'bin/mpi-witness')),prior_failure=dict(job=r.RANK_JOB))
    start['release_sha256'] = digest = sha256(canonical(release))
    monkeypatch.setattr(r,'command_digest',lambda spec:'command')
    fence = dict(token=token,release_sha256=digest,command_digest='command',argv=spec.argv,
                 terminal_jobs={r.RANK_JOB:release['prior_failure']})
    field.fence_path(profile,leg).write_bytes(canonical(fence))
    for suffix,raw in [('.id',job),('.qsub.stdout',job),('.qsub.stderr','')]:
        (tmp_path/(leg+suffix)).write_text(raw)
    monkeypatch.setattr(r.diag,'verify_absent',lambda *a:None)
    monkeypatch.setattr(r.diag,'query',lambda *a:None)
    monkeypatch.setattr(r.diag,'accounting',lambda *a:dict(failed='0',exit_status='0'))
    monkeypatch.setattr(r.node_runtime,'replay',lambda *a:release)
    events = rank_execs(r.site,tmp_path)
    events[1]['argv'][4] = '/tmp/'+job+'.1.all.q/machines'
    receipt = dict(release_sha256=digest,allocation=scope,case='rank-failure',manifest=release['draft_sha256'],
                   supervisor=start['supervisor'],root=events[0],execs=events)
    case = dict(initial_environment=dict(LD_LIBRARY_PATH=r.site.INTEL))
    artifacts = {'cwd.before.json':cwd,'cwd.after.json':cwd,'mpi-start.json':start,
                 'node-runtime.json':dict(runtime_files={},candidate_search={}),
                 'rank-manifest.json':dict(allocation=scope,node_cwd=cwd,cases={'rank-failure':case}),
                 'rank-failure.wait.json':receipt}
    def replay():
        hashes = {}
        for name in mpi.supervisor.ARTIFACTS:
            raw = canonical(artifacts.get(name,{}))
            (tmp_path/name).write_bytes(raw)
            hashes[name] = sha256(raw)
        result = dict(release_sha256=digest,allocation=scope,token=token,evidence=hashes,
                      measurement='MPI_REHEARSAL_OBSERVED')
        (tmp_path/'mpi-result.json').write_bytes(canonical(result))
        r.collect(profile,release,spec)
    # A three-exec trace with correct paths still lacks the 32 ranks.
    with pytest.raises(InputError,match='MPI_RUNTIME_MAP_COVERAGE'):
        replay()
    events[2]['library_path'] = events[1]['library_path']
    with pytest.raises(InputError,match='MPI_LIBRARY_ENVIRONMENT'):
        replay()
