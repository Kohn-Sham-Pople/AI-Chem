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
    rows = [dict(path=p,uid=521,gid=100,mode=0o755,kind=0o040000,effective_writable=False)
            for p in site.INSTALLER_DIRS]
    before = {site.VASP:dict(components=rows,sha256=site.SITE_HASH[site.VASP]),
              site.MPI:dict(sha256=site.SITE_HASH[site.ORTERUN])}
    review = dict(runtime_files={},integrity_model='numeric_owner_v2',candidate_sha256=site.CANDIDATE,
                  rank_map_pins=site.SITE_HASH,closures={k:{'lib':dict(path='/lib64/libc.so.6')} for k in before})
    ranks = [dict(pid=10+i,start_ticks=100,exe=site.VASP,rank=i,maps=site.VASP) for i in range(32)]
    launcher = dict(exe=site.ORTERUN,maps=site.ORTERUN)
    monkeypatch.setattr(mpi.integrity,'measure',lambda _:before)
    monkeypatch.setattr(mpi.integrity,'verify_maps',lambda raw,pins,seen:{raw.decode(),'/lib64/libc.so.6'})
    result = mpi.integrity.production_integrity(review,before,ranks,launcher)
    assert result['risk']['identity_authenticated'] is False and result['dispatch_allowed'] is False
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
