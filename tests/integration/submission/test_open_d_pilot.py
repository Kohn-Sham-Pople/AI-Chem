"""Offline production policy fixtures. No MPI, scheduler, or scientific binaries."""
from pathlib import Path
import stat
import sys
import subprocess
from types import SimpleNamespace

import pytest

from ai_chem_input.errors import InputError
from ai_chem_input.incar import parse_incar
from ai_chem_input.paths import inspect
from ai_chem_input.provenance import canonical,sha256
from ai_chem_input.submission import field


@pytest.fixture
def pilot(monkeypatch):
    monkeypatch.syspath_prepend(str(Path('tools/boundary').resolve()))
    import open_d_pilot
    return open_d_pilot


def test_release_uses_separate_static_pilot_entry(pilot,tmp_path):
    src = tmp_path/'bin/src'
    files = pilot.mpi.sources()
    files['pilot_node.py'] = pilot.mpi.TOOLS/'pilot_node.py'
    for name,path in files.items():
        (src/name).parent.mkdir(parents=True,exist_ok=True)
        (src/name).write_bytes(path.read_bytes())
    subprocess.run([sys.executable,'-I','-S','-B','-c',
                    "import sys; sys.path.insert(0,sys.argv[1]); import pilot_node; assert 'sqlite3' not in sys.modules",
                    str(src)],check=True)
    header = pilot.mpi.header(tmp_path,sys.executable,{'/absent':'0'*64},pilot_cwd='/private/bundle')
    assert b'pilot_node.py' in header and b'job_cwd[] = "/private/bundle"' in header
    (tmp_path/'mpi_release.h').write_bytes(header)
    entry = tmp_path/'entry'
    subprocess.run(['cc','-static','-std=c99','-I'+str(tmp_path),str(pilot.mpi.TOOLS/'mpi_entry.c'),'-o',entry],check=True)
    assert pilot.boundary.elf_interpreter(entry,static=True) is None


def test_closure_and_fence_are_not_interchangeable(pilot,tmp_path):
    node = pilot.node
    summary = dict(job=node.JOB,token=node.TOKEN,historical_39682='ACCOUNTING_DISAGREEMENT',
                   supervisor_exit='NOT_INDEPENDENTLY_OBSERVED',
                   results={case:dict(launcher_exit=exit_code,bash_boundary_exit=exit_code,term_deliveries=count)
                            for case,exit_code,count in [('rank-failure',73,0),('signal',0,32)]})
    traces = {case:dict(cleanup='REAPED',waits=[0]*67) for case in summary['results']}
    pilot.case_review(summary,traces)
    path = tmp_path/'closure.json'
    digest = pilot.immutable(path,summary)
    assert digest == pilot.immutable(path,summary)
    with pytest.raises(InputError,match='PILOT_CHANGED'):
        pilot.immutable(path,dict(summary,job='40050'))
    assert sha256(path.read_bytes()) == digest
    traces['signal']['waits'].pop()
    with pytest.raises(InputError,match='PILOT_MPI_WAITS'):
        pilot.case_review(summary,traces)
    profile = dict(roots={'lock':str(tmp_path)})
    assert pilot.LEG in field.FIELD_LEGS and pilot.LEG not in pilot.PREVIOUS
    field.fence_path(profile,pilot.LEG).write_bytes(b'permanent')
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        field.guard_live_admission(profile)
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        pilot.prepare(profile,None,None,None,None,None,None,None)
    with pytest.raises(InputError,match='PILOT_OPERATION'):
        pilot.run('dispatch',[])


def test_pilot_argv(pilot):
    n = pilot.node
    r = dict(version=7,execution_scope='production',candidate_sha256=pilot.site.CANDIDATE,
             entry=dict(path=str(n.ROOT/'bin/rehearsal-entry')),leg=pilot.LEG,token='3'*32,
             evidence_root=str(n.ROOT),walltime='01:00:00',job_path=['/bin'],runtime=dict(cell='default'),
             client=dict(qsub_path='/sge/qsub',qsub_timeout_seconds=5,sge_client_env={}),
             scratch_cwd='/private/bundle',manifest_sha256='1'*64)
    spec = n.spec_for(r)
    assert spec.cwd == r['scratch_cwd'] and spec.argv[-2] == sha256(canonical(r))
    assert spec.argv[11:17] == ('-q','all.q@node134','-pe','mpi_32','32','-N')
    assert '-ar' not in spec.argv and 'h_rt=01:00:00' in spec.argv
    for change in (dict(token=n.TOKEN),dict(walltime='00:05:00'),dict(execution_scope='mpi-only')):
        with pytest.raises(InputError,match='PILOT_RELEASE'):
            n.spec_for(dict(r,**change))


def test_node_ownership_is_numeric_and_host_local(pilot):
    s = pilot.site
    def component(path,kind,uid):
        return dict(uid=uid,gid=0,path=path,kind=kind,mode=0o755,effective_writable=False)
    rows = [component(p,stat.S_IFDIR,811) for p in s.INSTALLER_DIRS]+[component(s.VASP,stat.S_IFREG,0)]
    actual = dict(path=s.VASP,components=rows,sha256=s.SITE_HASH[s.VASP])
    master = dict(actual,components=[dict(row,uid=521) for row in rows])
    assert pilot.runtime.pin_for_observation(s.VASP,master,actual,{}) == 'fixed_artifact'
    with pytest.raises(InputError,match='MPI_VASP_IDENTITY'):
        pilot.runtime.pin_for_observation(s.VASP,master,dict(actual,sha256='a'*64),{})
    rows[0]['effective_writable'] = True
    with pytest.raises(InputError):
        pilot.runtime.pin_for_observation(s.VASP,master,actual,{})


@pytest.fixture
def trace(pilot):
    s = pilot.site
    scope = dict(job='41000')
    def proc(pid):
        return dict(pid=pid,start_ticks=100)
    def event(pid,exe,args,role):
        return dict(proc(pid),exe=exe,argv=args,library_path=[s.role_paths()[role]])
    events = [event(1,'/bin/bash',['/bin/bash','./run.sh'],'bash'),
              event(2,s.ORTERUN,[s.MPI,'-np','32','-machinefile','/tmp/41000.1.all.q/machines',s.VASP],'launcher')]
    events += [dict(event(i+3,s.VASP,[s.VASP],'witness'),mpi_size=['32'],mpi_rank=[str(i)]) for i in range(32)]
    return dict(root=proc(1),allocation=scope,execs=events,maps=list(events),cleanup='REAPED',
                forks=[dict(parent=proc(1 if i==2 else 2),child=proc(i)) for i in range(2,35)],
                waits=[dict(proc(i),raw=0) for i in range(1,35)])


@pytest.mark.parametrize('mutation',[
    lambda t:t['waits'].pop(),lambda t:t['waits'][0].update(raw=73<<8),
    lambda t:t['waits'][1].update(raw=15),lambda t:t['waits'][3].update(raw=256),
    lambda t:t['execs'][3].update(mpi_rank=['0']),lambda t:t['execs'][4].update(mpi_size=['31']),
    lambda t:t['execs'][4].update(library_path=['/tmp']),lambda t:t['maps'].pop(),
    lambda t:t.update(cleanup='FORCED'),lambda t:t['forks'][1].update(parent=t['root']),
    lambda t:t['execs'][3].update(exe='/tmp/helper')])
def test_rank_chain_and_wait_failures(pilot,trace,mutation):
    ranks,launcher = pilot.node.termination(trace,trace['allocation'])
    assert len(ranks)==32 and launcher['pid']==2
    mutation(trace)
    with pytest.raises(InputError):
        pilot.node.termination(trace,trace['allocation'])


@pytest.fixture
def outputs(tmp_path):
    root = tmp_path/'historical'
    root.mkdir()
    (root/'POSCAR').write_text('example\n1\n1 0 0\n0 1 0\n0 0 1\nCa Cu\n1 1\nDirect\n0 0 0\n0 0 0.5\n')
    (root/'INCAR').write_text('EDIFF=1E-06\nISPIN=2\nMAGMOM=0 1\nLDAU=T\nNSW=0\n')
    for name in ('run.sh','KPOINTS','POTCAR'):
        (root/name).write_bytes(b'synthetic placeholder')
    plan = dict(cwd='/unused',inputs={p.name:inspect(p) for p in root.iterdir()},
                protocol_incar=parse_incar((root/'INCAR').read_bytes()).tags,
                production_wall_seconds=3600,runtime_walltime='01:00:00',scheduler_walltime='01:00:00')
    (root/'OUTCAR').write_text('vasp.5.4.4\nNIONS = 2\nentropy T*S EENTRO = 0.00000000\n'
                              'free  energy TOTEN = -2 eV\nenergy without entropy = -2  energy(sigma->0) = -2\n'
                              'aborting loop because EDIFF is reached\nGeneral timing and accounting\nElapsed time (sec): 500\n')
    (root/'OSZICAR').write_text('DAV: 1 -2 -1E-8 1E-9 20\n1 F= -2 E0= -2 d E = 0 mag= 1\n')
    incar = ''.join(f'<i name="{k}">{v}</i>' for k,v in plan['protocol_incar'].items())
    (root/'vasprun.xml').write_text(f"""<modeling><generator><i name="version">5.4.4</i></generator>
<incar>{incar}</incar><parameters><i name="EDIFF">1e-6</i></parameters>
<atominfo><array name="atoms"><set><rc><c>Ca</c><c>1</c></rc><rc><c>Cu</c><c>2</c></rc></set></array></atominfo>
<calculation><scstep><energy><i name="eentropy">0.00000000</i><i name="e_fr_energy">-2</i><i name="e_0_energy">-2</i>
<i name="e_wo_entrp">-2</i></energy></scstep><energy><i name="e_fr_energy">-2</i><i name="e_0_energy">-2</i>
<i name="e_wo_entrp">-2</i></energy><varray name="forces"><v>1 0 0</v><v>0 1 0</v></varray></calculation></modeling>""")
    return SimpleNamespace(root=root,plan=plan)


@pytest.mark.parametrize('file,old,new',[
    ('OUTCAR','EDIFF is reached','limit reached'),('OUTCAR','vasp.5.4.4','vasp.6.2'),
    ('OUTCAR','NIONS','VERY BAD NEWS NIONS'),('OSZICAR','1E-9','1E-5'),
    ('OSZICAR','mag= 1','mag= NaN'),('vasprun.xml','</modeling>',''),
    ('vasprun.xml','Cu','Ca'),('vasprun.xml','0 1</i>','0 0</i>'),
    ('vasprun.xml','1 0 0','Inf 0 0'),('vasprun.xml','1e-6','1e-4'),
    ('vasprun.xml','-2','NaN'),('INCAR','LDAU=T','LDAU=F')])
def test_outputs_fail_closed(pilot,outputs,file,old,new):
    path = outputs.root/file
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old,new))
    with pytest.raises(InputError):
        pilot.science.science_measurements(outputs.root,outputs.plan,None)


def test_reference_preserves_files_and_leaves_tolerance_unset(pilot,outputs):
    before = {p:inspect(p) for p in outputs.root.iterdir()}
    refs = pilot.science.references([outputs.root],outputs.plan,None)
    assert len(refs['matches']) == 1 and refs['tolerances'] is None
    assert pilot.budget(outputs.plan,refs)['status']=='REVIEW_REQUIRED'
    assert all(inspect(p)==pin for p,pin in before.items())
    refs['matches'][0]['elapsed_seconds']='3500'
    assert pilot.budget(outputs.plan,refs)['status']=='INSUFFICIENT'
    refs['matches'].clear()
    assert pilot.budget(outputs.plan,refs)['status']=='UNRESOLVED'


def test_vasp_preparation_replays_existing_pins_and_preserves_draft(pilot,tmp_path,monkeypatch):
    root = tmp_path/'pilot'
    root.mkdir()
    monkeypatch.setattr(pilot,'ROOT',root)
    monkeypatch.setattr(pilot.node,'ROOT',root)
    s = pilot.site
    c = tmp_path/'bundle'
    c.mkdir()
    profile = dict(roots={'lock':str(tmp_path)},cluster_id='test',cluster_epoch='1',
                   scheduler_rqs_evidence=dict(sha256='a'*64),dialect_evidence=dict(sha256='b'*64),
                   queue_pending_policy='single_job_pilot',worker_budget_seconds=1)
    plan = dict(request=dict(request_id='req'),calculation_key='k',cwd=str(c),production_wall_seconds=None,
                runtime_walltime='01:00:00',scheduler_walltime=None,execution_review={'blockers':['PENDING']})
    bundle = SimpleNamespace(path=str(c),manifest_sha256='1'*64)
    (c/'READY.json').write_text('test')
    monkeypatch.setenv('PILOT_REQUEST',str(c/'READY.json'))
    for leg in pilot.PREVIOUS:
        field.fence_path(profile,leg).write_bytes(canonical(dict(token='old')))
    store = SimpleNamespace(guard=lambda:None,lookup=lambda **kw:None,find=lambda plan:None,all_intents=lambda:[])
    monkeypatch.setattr(pilot.f,'SubmissionStore',lambda p:store)
    monkeypatch.setattr(pilot.f,'proof',lambda *a:dict(ar_detail_policy='explicit_only'))
    monkeypatch.setattr(pilot.f,'BoundedRunner',lambda p:None)
    monkeypatch.setattr(pilot.f,'snapshot',lambda *a:None)
    monkeypatch.setattr(pilot.f,'check_admission',lambda *a:dict(permitted=True))
    monkeypatch.setattr(pilot.f,'_admit_and_dispatch_locked',lambda *a:pytest.fail('prepare dispatched'))
    old = dict(runtime=dict(python=dict(path='/bin/python'),cell='default'),job_path=['/bin'],node_history={},
               role_paths=s.role_paths(),witness=dict(path='/private/bin/mpi-witness'),compiler={},runtime_files={},
               mca_inventory={},closures={s.MPI:{}},fixed_environment={},bash_closure={},node_cache_sha256='0'*64,
               client=dict(qsub_path='/qsub',qsub_timeout_seconds=2,sge_client_env={}),
               integrity_model='numeric_owner_v2',historical_39682='ACCOUNTING_DISAGREEMENT')
    def build(policy,runtime,path,token,pilot_cwd):
        assert str(c)==pilot_cwd
        dest = root/'bin/src'
        files = dict(pilot.mpi.sources(),**{'pilot_node.py':pilot.mpi.TOOLS/'pilot_node.py'})
        pins = {'/bin/python':'a'*64}
        for name,source in files.items():
            (dest/name).parent.mkdir(parents=True,exist_ok=True)
            (dest/name).write_bytes(source.read_bytes())
            pins[str(dest/name)] = inspect(dest/name)['sha256']
        (root/'bin/mpi_release.h').write_bytes(pilot.mpi.header(root,'/bin/python',pins,token,pilot_cwd=str(c)))
        (root/'bin/build.json').write_bytes(canonical(dict(python_pins=pins,entry=dict(path=str(root/'bin/rehearsal-entry')))))
    monkeypatch.setattr(pilot.mpi,'build',build)
    monkeypatch.setattr(pilot.mpi,'python_pins',lambda *a,**kw:{'/bin/python':'a'*64})
    policy = dict(python=dict(path='/bin/python',sha256='a'*64),bootstrap_files=[])
    old['runtime']['python'] = policy['python']
    monkeypatch.setattr(pilot.boundary,'verify_pin',lambda *a,**kw:None)
    monkeypatch.setattr(pilot.boundary,'elf_interpreter',lambda *a,**kw:None)
    monkeypatch.setattr(pilot.runtime,'historical_pins',lambda *a:None)
    monkeypatch.setattr(pilot.node,'inputs',lambda *a:None)
    inv = dict(runtime_files={},mca_inventory={},closures={s.MPI:{},s.VASP:{'libmpi.so.12':dict(path=s.MPI_LIB+'/libmpi.so.12.0.7')}})
    monkeypatch.setattr(pilot.integrity,'inventory',lambda *a,**kw:inv)
    reports = []
    for step in ('first','second'):
        audit = root/step
        audit.mkdir()
        reports.append(pilot.prepare(profile,plan,bundle,dict(matches=[],status='UNRESOLVED'),policy,
                                     dict(node_pins={'/bin/bash':'test'},acceptance='ACCEPTED_MPI_REHEARSAL'),old,audit))
    first,second = reports
    assert first['plan_sha256'] == second['plan_sha256'] and first['token'] == second['token']
    assert first['walltime']['status'] == 'RESOURCE_REVIEW_REQUIRED'
    assert first['approval'] == first['scientific_gate'] == 'PENDING' and not first['dispatch_allowed']
    assert not field.fence_path(profile,pilot.LEG).exists()
    with pytest.raises(InputError,match='PILOT_APPROVAL'):
        pilot.dispatch_reviewed(profile,plan,bundle,first,'/absent',first['plan_sha256'],first['token'])
    store.find = lambda _:dict(job_id='existing')
    with pytest.raises(InputError,match='PILOT_DUPLICATE'):
        pilot.prepare(profile,plan,bundle,{},None,None,None,None)


def test_bootstrap_scope_checks_fixed_bytes_and_defers_node_measurements(pilot,monkeypatch):
    cache = '/etc/ld.so.cache'
    system = {cache:'3dbdaf2ed08d3c36893ff3594b83d40899b37674bbe269bba3a3ebfd91a46f6f',
              '/lib64/ld-2.12.so':'a'*64,'/usr/lib64/libz.so.1':'b'*64}
    fixed = {'/private/python':'c'*64,'/private/openssl/libcrypto.so':'d'*64,'/private/src/pilot_node.py':'e'*64}
    policy = dict(python=dict(path='/private/python',sha256='c'*64),
                  bootstrap_files=[dict(path=k,sha256=v) for k,v in system.items()])
    pins = dict(system,**fixed)
    master = dict(fixed,**{k:'0'*64 for k in system})
    master[cache]='1ea2b4618840e4e3991d86e92d131e0f7e41c21e4bb01fd8b08dc1b153df7270'
    checked = []
    def verify(pin,owners):
        checked.append(pin['path'])
        if master[pin['path']] != pin['sha256']:
            raise InputError('BOUNDARY_PIN_CHANGED')
    monkeypatch.setattr(pilot.boundary,'verify_pin',verify)
    scopes = pilot.verify_bootstrap(pins,policy)
    assert scopes['node'] == sorted(system) and checked == sorted(fixed)
    for name in system:
        changed = dict(pins,**{name:master[name]})
        with pytest.raises(InputError,match='PILOT_BOOTSTRAP_CHANGED'):
            pilot.verify_bootstrap(changed,policy)
        # Same verification call used by the isolated supervisor after execution.
        with pytest.raises(InputError,match='BOUNDARY_PIN_CHANGED'):
            pilot.boundary.verify_pin(dict(path=name,sha256=pins[name]),owners=(0,1078))
    master['/private/openssl/libcrypto.so'] = 'f'*64
    with pytest.raises(InputError,match='BOUNDARY_PIN_CHANGED'):
        pilot.verify_bootstrap(pins,policy)


def test_production_import_includes_pilot_only_dependency(pilot,monkeypatch,tmp_path):
    src = tmp_path/'src'
    src.mkdir()
    (src/'pilot_node.py').write_text("import sys,os\nassert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode\n"
                                     "sys.path.insert(0,os.path.dirname(os.path.dirname(__file__)))\nimport extra_private\n")
    (src/'mpi_supervisor.py').write_text('pass\n')
    extra = tmp_path/'extra_private.py'
    extra.write_text('value = 1\n')
    # Exercise the real isolated probe with a temporary installation prefix.
    python = tmp_path/'bin/python'
    python.parent.mkdir()
    python.symlink_to(sys.executable)
    policy = dict(python=dict(path=str(python),sha256='a'*64),bootstrap_files=[])
    original = subprocess.check_output
    def isolate(argv,**kw):
        import json
        result = json.loads(original(argv,**kw))
        # The test runner's stdlib and mappings are outside this synthetic prefix.
        return canonical([p for p in result if str(tmp_path) in p])
    monkeypatch.setattr(subprocess,'check_output',isolate)
    monkeypatch.setattr(pilot.boundary,'trusted_path',lambda path,owners:path)
    assert str(extra) not in pilot.mpi.python_pins(str(python),src,policy)
    assert pilot.mpi.python_pins(str(python),src,policy,production=True)[str(extra)] == inspect(extra)['sha256']


@pytest.mark.parametrize('blocked',[None,'fence','id','pilot-entered.json','joined.log','mpi-release.json'])
def test_unarmed_import_recovery_only(pilot,monkeypatch,tmp_path,blocked):
    profile = dict(roots={'lock':str(tmp_path)})
    token = 'a'*32
    (tmp_path/'bin').mkdir()
    (tmp_path/'bin/build.json').write_bytes(b'old')
    draft = tmp_path/'intent.draft.json'
    draft.write_bytes(canonical(dict(token=token)))
    if blocked:
        path = field.fence_path(profile,pilot.LEG) if blocked=='fence' else tmp_path/(
            pilot.LEG+'.id' if blocked=='id' else blocked)
        path.write_bytes(b'preserve')
    legacy = {'/private/python':'b'*64}
    complete = dict(legacy,extra='c'*64)
    def check(root,plan,policy,old,t):
        assert t==token
        return dict(python_pins=legacy if (root/'bin/build.json').read_bytes()==b'old' else complete),complete,{}
    monkeypatch.setattr(pilot,'check_build',check)
    monkeypatch.setattr(pilot.mpi,'python_pins',lambda *a:legacy)
    monkeypatch.setattr(pilot.boundary,'verify_pin',lambda pin,owners:None)
    def build(policy,runtime,root,t,pilot_cwd):
        assert t==token
        (root/'bin').mkdir()
        (root/'bin/build.json').write_bytes(b'new')
    monkeypatch.setattr(pilot.mpi,'build',build)
    def deploy():
        return pilot.deployment(tmp_path,profile,dict(cwd='/bundle'),
                                dict(python=dict(path='/private/python',sha256='b'*64),bootstrap_files=[]),
                                dict(runtime={}),token)
    if blocked:
        with pytest.raises(InputError):
            deploy()
        assert path.read_bytes()==b'preserve' and (tmp_path/'bin/build.json').read_bytes()==b'old'
    else:
        assert deploy()==deploy()
        assert (tmp_path/'archive-before-pilot-imports/bin/build.json').read_bytes()==b'old'
        assert (tmp_path/'bin/build.json').read_bytes()==b'new'
    assert draft.read_bytes()==canonical(dict(token=token))


@pytest.mark.parametrize('roots',[[],['/one path'],['/one path','/two']])
def test_bash41_prepare_arguments(tmp_path,roots):
    import os
    helper = Path('tools/boundary/prepare_open_d_pilot.sh')
    stub = tmp_path/'python'
    stub.write_text('#!/bin/bash\nprintf "%s\\n" "$@"\n')
    stub.chmod(0o700)
    env = dict(os.environ,AI_CHEM_PY=str(stub),BASH_COMPAT='4.1',
               SUBMIT_CONFIG=str(stub),PILOT_CONFIG=str(stub),PILOT_REQUEST=str(stub))
    argv = subprocess.check_output(['bash',str(helper),*roots],env=env,text=True).splitlines()
    assert argv[2:] == ['prepare',*[arg for root in roots for arg in ('--references',root)]]


def test_execution_node_rejects_drifted_cache_and_library(pilot,monkeypatch,tmp_path):
    n = pilot.runtime
    cache = tmp_path/'ld.so.cache'
    cache.write_bytes(b'node134')
    monkeypatch.setattr(n,'CACHE',str(cache))
    monkeypatch.setattr(n.site,'chain',lambda path:(path,[dict(kind=stat.S_IFREG,path=path,
                            uid=0,gid=0,mode=0o644,effective_writable=False)]))
    monkeypatch.setattr(n.boundary,'trusted_path',lambda path,owners=(0,):Path(path))
    release = dict(node_cache_sha256=inspect(cache)['sha256'])
    n.verify_loader_cache(release)
    cache.write_bytes(b'master')
    with pytest.raises(InputError,match='BOUNDARY_PIN_CHANGED'):
        n.verify_loader_cache(release)
    lib = '/lib64/libc-2.12.so'
    actual = dict(path=lib,sha256='a'*64,components=[dict(kind=stat.S_IFREG,path=lib,uid=0,gid=0,
                                                      mode=0o755,effective_writable=False)])
    with pytest.raises(InputError,match='MPI_NODE_HISTORICAL_CHANGED'):
        n.pin_for_observation(lib,actual,actual,{lib:'b'*64})


@pytest.mark.parametrize('fault,error',[
    (None,None),('removed','PILOT_IMPORT_CHANGED'),('changed','PILOT_IMPORT_CHANGED'),
    ('legacy_removed','PILOT_REBUILD_SCOPE'),('legacy_changed','PILOT_REBUILD_SCOPE'),
    ('legacy_extra','PILOT_REBUILD_SCOPE'),('unsafe','BOUNDARY_WRITABLE_PATH'),
    ('unknown_system','PILOT_NODE_PIN_UNKNOWN'),('fence','FIELD_ALREADY_ARMED'),
    ('published','PILOT_REBUILD_SCOPE'),('incomplete_rebuild','PILOT_IMPORT_CHANGED')])
def test_pilot_bootlocale_expansion(pilot,tmp_path,monkeypatch,fault,error):
    root = tmp_path
    profile = dict(roots={'lock':str(root)})
    token = 'c'*32
    python = '/private/apps/python39/bin/python3.9'
    lib = '/private/apps/python39/lib/python3.9/'
    cache = '/etc/ld.so.cache'
    policy = dict(python=dict(path=python,sha256='a'*64),
                  bootstrap_files=[dict(path=cache,sha256='b'*64)])
    original = {python:'a'*64,cache:'b'*64}
    original.update({lib+str(i)+'.py':'c'*64 for i in range(285)})
    additions = {lib+'_bootlocale.py':'d'*64,lib+'__pycache__/_bootlocale.cpython-39.pyc':'e'*64}
    complete = dict(original,**additions)
    assert (len(original),len(complete)) == (287,289)
    legacy,production = complete.copy(),complete.copy()
    key = lib+'0.py'
    if fault == 'removed':
        del production[key]
    if fault == 'changed':
        production[key] = 'f'*64
    if fault == 'legacy_removed':
        del legacy[key]
    if fault == 'legacy_changed':
        legacy[key] = 'f'*64
    if fault == 'legacy_extra':
        legacy[lib+'other.py'] = 'f'*64
    if fault == 'unknown_system':
        production['/lib64/new.so'] = 'f'*64
    if fault == 'published':
        (root/'mpi-release.json').write_bytes(b'published')
    if fault == 'fence':
        field.fence_path(profile,pilot.LEG).write_bytes(b'armed')
    monkeypatch.setattr(pilot.mpi,'sources',lambda:{})
    monkeypatch.setattr(pilot.mpi,'python_pins',lambda *a,**kw:production if kw else legacy)
    checked = []
    def verify(pin,owners):
        assert pin['path'] != cache and owners == (0,1078)
        checked.append(pin['path'])
        if fault == 'unsafe' and pin['path'] in additions:
            raise InputError('BOUNDARY_WRITABLE_PATH')
        return Path(pin['path'])
    monkeypatch.setattr(pilot.boundary,'verify_pin',verify)
    monkeypatch.setattr(pilot.boundary,'elf_interpreter',lambda path,static:None)
    def write_build(pins):
        staged = root/'bin/src/pilot_node.py'
        staged.parent.mkdir(parents=True)
        staged.write_bytes((pilot.mpi.TOOLS/staged.name).read_bytes())
        pins = dict(pins,**{str(staged):inspect(staged)['sha256']})
        entry = dict(path=str(root/'bin/rehearsal-entry'),sha256='1'*64)
        (root/'bin/build.json').write_bytes(canonical(dict(python_pins=pins,entry=entry)))
        (root/'bin/mpi_release.h').write_bytes(pilot.mpi.header(root,python,pins,token,pilot_cwd='/bundle'))
    write_build(original)
    before = (root/'bin/build.json').read_bytes()
    def build(policy,runtime,path,t,pilot_cwd):
        assert t == token and path == root and pilot_cwd == '/bundle'
        assert additions.keys() <= set(checked)
        write_build(original if fault == 'incomplete_rebuild' else complete)
    monkeypatch.setattr(pilot.mpi,'build',build)
    def recover():
        return pilot.deployment(root,profile,dict(cwd='/bundle'),policy,
                                dict(runtime=dict(python=policy['python'])),token)
    archive = root/'archive-before-pilot-imports/bin/build.json'
    if error:
        with pytest.raises(InputError,match=error):
            recover()
        if fault != 'incomplete_rebuild':
            assert not archive.parent.parent.exists() and (root/'bin/build.json').read_bytes() == before
            return
    else:
        built,scopes = recover()
        assert scopes['node'] == [cache]
        assert {k:v for k,v in built['python_pins'].items() if root/'bin/src' not in Path(k).parents} == complete
        assert recover() == (built,scopes)
    assert archive.read_bytes() == before
