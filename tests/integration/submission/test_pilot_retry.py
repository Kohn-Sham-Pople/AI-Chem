"""Synthetic v7 interruption, immutable recovery, and isolated v8 dispatch tests."""
import os
from pathlib import Path
import signal
import time
from types import SimpleNamespace

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.paths import inspect
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import field
from ai_chem_input.submission.models import DispatchOutcome
from test_pilot_review import case


def write(path,value):
    path.write_bytes(canonical(value))


def fake_trace(c):
    node,site = c.pilot.node,c.pilot.site
    scope = dict(job='40052',token=c.r['token'],entry=list(node.spec_for(c.r).argv[-3:]),
                 config_sha256='a'*64,pe_sha256='b'*64,machines_sha256='c'*64)
    cwd = dict(metadata=c.r['cwd_metadata'],identity=[123,456])
    def proc(n):
        return dict(pid=n,start_ticks=50+n)
    def event(pid,exe,argv,role):
        return dict(proc(pid),exe=exe,argv=argv,library_path=[site.role_paths()[role]],
                    cwd=c.bundle.path,cwd_identity=cwd['identity'])
    events = [event(1,'/bin/bash',['/bin/bash','./run.sh'],'bash'),event(2,site.ORTERUN,
        [site.MPI,'-np','32','-machinefile','/tmp/40052.1.all.q/machines',site.VASP],'launcher')]
    events.extend(dict(event(3+i,site.VASP,[site.VASP],'witness'),mpi_rank=[str(i)],mpi_size=['32'])
                  for i in range(32))
    start = dict(node.plan_identity(c.r),allocation=scope,cwd=cwd,supervisor=proc(100))
    write(c.root/'pilot-start.json',start)
    sample = dict(events[1],maps='123-456 r-xp 0 08:01 1 '+site.ORTERUN+'\n')
    trace = dict(start,root=proc(1),execs=events,cleanup='FORCED',maps=[sample],waits=[],
                 forks=[dict(parent=proc(1 if i==2 else 2),child=proc(i)) for i in range(2,68)])
    write(c.root/'pilot.wait.json',trace)
    return trace


@pytest.fixture
def interrupted(case,monkeypatch):
    import pilot_retry as retry
    c = case
    c.retry = retry
    p = c.pilot
    node = p.node
    c.new = c.root.with_name(retry.LEG)
    monkeypatch.setattr(retry,'ROOT',c.new)
    monkeypatch.setattr(p.site,'JOBS',())
    monkeypatch.setenv('PILOT_CONFIG',str(c.config))
    monkeypatch.setattr(p.f,'offline_profile',lambda:c.profile)
    monkeypatch.setattr(p,'original_inputs',lambda *a:(c.bundle,None))
    monkeypatch.setattr(p.site,'candidate',lambda path:c.plan)
    c.policy = dict(python=dict(path='/synthetic/python'),bootstrap_files=[])
    monkeypatch.setattr(p.mpi,'original',lambda profile:(dict(history={}),c.policy,None))
    monkeypatch.setattr(p,'verify_bootstrap',lambda *a:None)
    monkeypatch.setattr(p.boundary,'verify_pin',lambda *a,**kw:None)
    monkeypatch.setattr(p.boundary,'elf_interpreter',lambda *a,**kw:None)
    monkeypatch.setattr(p.runtime,'historical_pins',lambda *a:None)
    monkeypatch.setattr(p.runtime,'replay',lambda *a:dict(rank_map_pins={p.site.ORTERUN:'test'}))
    monkeypatch.setattr(p.integrity,'inventory',lambda *a,**kw:{})
    c.old = dict(witness=dict(path='/synthetic/witness'),compiler={},runtime={})
    monkeypatch.setattr(p,'close_mpi',lambda *a:(c.accepted,c.old))
    monkeypatch.setattr(p.mpi,'build',lambda *a,**kw:None)
    monkeypatch.setattr(p,'check_build',lambda *a:(
        dict(entry=dict(path=str(c.new/'bin/rehearsal-entry')),python_pins={}),{},{}))
    c.calculation = p.derive_calculation_key(c.bundle)
    c.plan.update(calculation_key=c.calculation,cwd=c.bundle.path)
    c.accepted.update(release_sha256=node.RELEASE,token=node.TOKEN,acceptance='ACCEPTED_MPI_REHEARSAL',
                      node_pins={'test':'pin'},fences={},jobs=['40051'])
    write(c.root/'accepted-40051.json',c.accepted)
    c.r.update(calculation_key=c.calculation,accepted_node_pins=c.accepted['node_pins'],
               acceptance_sha256=c.review.digest(c.accepted),ready_sha256=inspect(c.cwd/'READY.json')['sha256'])
    draft = {k:c.r[k] for k in ('token','calculation_key','manifest_sha256','acceptance_sha256','fence')}
    write(c.root/'intent.draft.json',draft)
    c.r['draft_sha256'] = c.review.digest(draft)
    write(c.root/'mpi-release.json',c.r)
    (c.root/'bin').mkdir()
    (c.root/'bin/mpi_release.h').write_bytes(p.mpi.header(c.root,'/synthetic/python',{},c.r['token'],pilot_cwd=c.bundle.path))
    identity = node.plan_identity(c.r)
    c.saved.update(identity)
    for k,v in [('RELEASE',identity['release_sha256']),('COMMAND',identity['command_digest']),
                ('PLAN',c.review.digest(c.saved))]:
        monkeypatch.setattr(c.review,k,v)
    monkeypatch.setattr(node,'PREVIOUS_RELEASE',c.review.RELEASE)
    c.report.update(identity,plan_sha256=c.review.PLAN,proposed_argv=list(node.spec_for(c.r).argv))
    write(c.audit/'pilot-plan.json',c.report)
    c.proposal.update(c.review.proposal(c.profile,c.plan,c.bundle,c.r,c.report,c.refs,c.refs))
    c.args.plan_sha256 = c.review.PLAN
    key = c.review.digest(c.proposal)
    write(c.auth/(key+'.json'),c.proposal)
    c.approve()
    c.fake.stdout = b'40052\n'
    c.dispatch()
    c.fake.write_jobs([])
    c.fake.calls.clear()
    c.fake.stdout = None
    c.fence = field.fence_path(c.profile,p.LEG)
    c.next_fence = field.fence_path(c.profile,retry.LEG)
    c.active = False
    def query(spec):
        if spec.kind == 'qacct':
            data = Path('tests/fixtures/sge_synthetic/oge_6_2u7_qacct_single.txt').read_text()
            data = data.replace('synthetic_owner',c.profile['expected_owner']['name']).replace('synthetic-node','node134')
            data = data.replace('1001','40052').replace('a'*32,c.review.TOKEN)
            return DispatchOutcome('PROCESS_STARTED',0,stdout=(data+'\narid undefined\nru_wallclock 3483s\ncpu 111627.970\n').encode())
        if '-xml' in spec.argv:
            if c.active:
                c.fake.manual = [dict(job_id='40052',owner=c.profile['expected_owner']['name'],
                    name='ac_'+c.review.TOKEN,slots=32)]
            return c.fake.query(spec)
        return DispatchOutcome('PROCESS_STARTED',1,stderr=b'Following jobs do not exist: 40052\n')
    monkeypatch.setattr(p.diag,'BoundedRunner',lambda profile:SimpleNamespace(query=query))
    write(c.root/'pilot-entered.json',dict(token=c.review.TOKEN,release_sha256=c.review.RELEASE))
    write(c.root/'pilot-failure.json',dict(kind='InputError',issue='MPI_TIMEOUT',**p.site.STRICT))
    c.trace = fake_trace(c)
    report = dict(runtime_files={'x':1},mca={},candidate_search={})
    write(c.root/'node-runtime.json',report)
    write(c.root/'pilot-after.json',dict(report,cwd=c.trace['cwd']))
    (c.root/'joined.log').write_text('synthetic\n')
    for name in ('WAVECAR','CHGCAR'):
        (c.cwd/name).touch()
    (c.cwd/'vasprun.xml').write_text('<incomplete>')
    (c.cwd/'OSZICAR').write_text('DAV:    1  x\nDAV:    2  x\n')
    (c.cwd/'OUTCAR').write_text('NELM = 60;\n LOOP: cpu time 99: real time 1500.9190\n LOOP: cpu time 99: real time 1625.3347\n')
    c.run = lambda op,**kw:retry.run(SimpleNamespace(operation=op,**kw))
    return c


def test_failed_collection_separate_namespaces(interrupted):
    c = interrupted
    report = c.pilot.run('collect',[])
    assert report['acceptance'] == 'REJECTED' and report['supervisor_failure'] == 'MPI_TIMEOUT'
    assert report['process']['status'] == 'UNRESOLVED' and report['scheduler']['exit_status'] == 0
    assert report['cleanup'] == dict(mode='FORCED',natural_waits=0,forced_phase=None)
    assert not c.fence.with_suffix('.terminal').exists()
    history, = c.root.glob('plan-review-*/historical/active.stdout')
    assert (history.parent.parent/'current-production/active.stdout').exists()
    with pytest.raises(FileExistsError):
        c.pilot.scheduler_checks(c.profile,c.r,history.parent.parent)


def test_successful_collection_still_requires_normal_contract(interrupted,monkeypatch):
    c = interrupted
    (c.root/'pilot-failure.json').unlink()
    t = c.trace
    t.update(cleanup='REAPED',maps=t['execs'],verified_maps={},
             waits=[dict(e,raw=0) for e in [t['root']]+[f['child'] for f in t['forks']]])
    write(c.root/'pilot.wait.json',t)
    result = loads((c.root/'pilot-start.json').read_bytes())
    result.update(evidence={name:inspect(c.root/name)['sha256'] for name in c.pilot.node.ARTIFACTS},outputs={})
    write(c.root/'pilot-result.json',result)
    monkeypatch.setattr(c.pilot.integrity,'verify_loaded',lambda *a,**kw:None)
    monkeypatch.setattr(c.pilot.science,'science_measurements',lambda *a:dict(outputs={}))
    report = c.pilot.run('collect',[])
    assert report['output_and_scf']=='VERIFIED' and report['process']['value']==0
    assert report['reference_comparison']=='UNRESOLVED' and report['scientific_gate']=='PENDING'


@pytest.mark.parametrize('fault',['active','missing','trace','runtime','approval','fence','script','partial','timing'])
def test_unreconciled_never_marks_or_retries(interrupted,fault):
    c = interrupted
    if fault == 'active':
        c.active = True
    if fault == 'missing':
        (c.root/'pilot-entered.json').unlink()
    if fault == 'trace':
        c.trace['execs'][-1]['mpi_rank'] = ['0']
        write(c.root/'pilot.wait.json',c.trace)
    if fault == 'runtime':
        write(c.root/'pilot-after.json',dict(runtime_files={},mca={},candidate_search={},cwd=c.trace['cwd']))
    if fault == 'approval':
        write(c.auth/'decision.json',{})
    if fault == 'fence':
        write(c.fence,dict(loads(c.fence.read_bytes()),command_digest='0'*64))
    if fault == 'script':
        (c.cwd/'run.sh').write_text('drift')
    if fault == 'partial':
        (c.cwd/'WAVECAR').write_bytes(b'changed')
    if fault == 'timing':
        (c.cwd/'OUTCAR').write_text('NELM=60\n')
    code = dict(active='DIAG_PRIOR_ACTIVE',missing='pilot-entered.json',trace='PILOT_RANK_SET',
                runtime='PILOT_POST',approval='PILOT_APPROVAL_CHANGED',fence='PILOT_FENCE',script='OPEN_D_SITE_PIN',
                partial='RETRY_RESTART_OR_OUTPUT',timing='RETRY_TIMING_EVIDENCE')
    error = {'missing':FileNotFoundError}.get(fault,InputError)
    with pytest.raises(error,match=code[fault]):
        c.run('reconcile')
    assert c.fence.is_file() and not c.fence.with_suffix('.terminal').exists()
    assert not c.next_fence.exists() and 'qsub' not in c.fake.calls


def retry_args(report):
    return {k:report[k] for k in ('token','plan_sha256','proposal_sha256')}


def test_scoped_successor_and_single_dispatch(interrupted,monkeypatch):
    c = interrupted
    before = {x:x.read_bytes() for d in (c.root,c.cwd) for x in d.rglob('*') if x.is_file()}
    receipt = c.run('reconcile')
    record = loads(Path(receipt['record']).read_bytes())
    assert record['waits']==0 and record['vasp_rank_ids']==list(range(32)) and record['cleanup']=='FORCED'
    assert record['independent_cleanup']=='UNVERIFIED' and record['acceptance']=='REJECTED'
    assert c.fence.with_suffix('.terminal').read_text() == sha256(c.fence.read_bytes())
    out = c.run('propose')
    assert out['token'] != c.r['token'] and out['predecessor_sha256'] == receipt['sha256']
    assert out['approval'] == 'PENDING' and out['fence_state']=='UNARMED' and not c.next_fence.exists()
    assert out['bundle_key'] != c.r['bundle_key'] and out['calculation_key'] == c.calculation
    assert out['walltime']['scheduler_seconds'] == 172800 and 'h_rt=48:00:00' in out['proposed_argv']
    assert out['walltime']['extrapolated_seconds'] == '97520.082'
    new = Path(out['cwd'])
    for name in ('INCAR','POSCAR','POTCAR','KPOINTS','run.sh'):
        assert (new/name).read_bytes() == (c.cwd/name).read_bytes() and not (new/name).samefile(c.cwd/name)
    assert not (new/'CHGCAR').exists() and not (new/'WAVECAR').exists()
    assert c.run('propose')['token'] == out['token']
    assert all(path.read_bytes() == raw for path,raw in before.items())
    monkeypatch.setattr(c.review,'confirm',lambda *a,**kw:'synthetic only')
    args = retry_args(out)
    with pytest.raises(FileNotFoundError):
        c.run('dispatch',**args)
    for key in args:
        with pytest.raises(InputError,match='RETRY_APPROVAL_SCOPE'):
            c.run('approve',**dict(args,**{key:'0'*len(args[key])}))
    assert not c.run('approve',**args)['submitted']
    assert 'qsub' not in c.fake.calls
    assert c.run('dispatch',**args)['job']=='1001'
    r = loads((c.new/'mpi-release.json').read_bytes())
    c.pilot.node.verify_fence(r,dict(job='1001',token=r['token'],entry=out['proposed_argv'][-3:]))
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        c.run('dispatch',**args)
    assert c.fake.calls.count('qsub')==1
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        field.guard_live_admission(c.profile)


@pytest.mark.parametrize('fault',['quota','duplicate','output','used','auth','marker'])
def test_retry_fails_closed(interrupted,monkeypatch,fault):
    c = interrupted
    c.run('reconcile')
    report = c.run('propose')
    monkeypatch.setattr(c.review,'confirm',lambda *a,**kw:'synthetic')
    args = retry_args(report)
    c.run('approve',**args)
    if fault in ('quota','duplicate'):
        c.fake.manual = [dict(job_id='2222',owner=c.profile['expected_owner']['name'],cwd='/other',name='other',
            token='7'*32,manifest=c.r['manifest_sha256'] if fault=='duplicate' else '0'*64,
            pe='mpi_32',slots=320 if fault=='quota' else 32,qsub_time=time.time())]
    if fault == 'output':
        (c.cwd/'vasprun.xml').write_text('changed')
    if fault == 'used':
        (Path(report['cwd'])/'CHGCAR').touch()
    if fault == 'auth':
        (c.new/'authorization-v1/decision.json').write_bytes((c.auth/'decision.json').read_bytes())
    if fault == 'marker':
        c.fence.with_suffix('.terminal').write_bytes(b'wrong')
    code = dict(quota='QUOTA_EXCEEDED',duplicate='PILOT_DUPLICATE',output='RETRY_PREDECESSOR_CHANGED',
                used='DIR_ALREADY_USED',auth='PILOT_APPROVAL_CHANGED',marker='FIELD_REHEARSAL_IN_PROGRESS')
    with pytest.raises(InputError,match=code[fault]):
        c.run('dispatch',**args)
    assert not c.next_fence.exists() and 'qsub' not in c.fake.calls


def test_retry_deadlines_only(case):
    node = case.pilot.node
    assert node.deadlines(case.r) == (3480,3570,225)
    r = dict(case.r,version=8,walltime='48:00:00',resource_policy=node.retry_budget())
    assert node.deadlines(r) == (172680,172770,225)
    for name in node.retry_budget():
        with pytest.raises(InputError,match='PILOT_RETRY_BUDGET'):
            node.deadlines(dict(r,resource_policy=dict(r['resource_policy'],**{name:0})))
    with pytest.raises(InputError,match='PILOT_RETRY_BUDGET'):
        node.deadlines(dict(r,walltime='01:00:00'))


def test_forced_cleanup_records_actual_kernel_wait(case):
    trace = {}
    with pytest.raises(InputError,match='MPI_TIMEOUT'):
        case.pilot.node.mpi_trace.observe(['/bin/sleep','5'],{},time.monotonic()+0.15,trace,
                                         lambda event:None,retain_cleanup=True)
    assert trace['cleanup']=='FORCED' and not trace['waits']
    forced = trace['forced_cleanup']
    assert forced['complete'] and not forced['remaining']
    row, = forced['waits']
    assert row['pid']==trace['root']['pid'] and os.WTERMSIG(row['raw']) == signal.SIGKILL
    summary = case.pilot.cleanup_summary(trace)
    assert summary['forced_receipts'] == 'COMPLETE_FOR_TRACKED_TASKS'
    assert summary['observation_failure']['issue'] == 'MPI_TIMEOUT'
    forced['waits'].clear()
    assert case.pilot.cleanup_summary(trace)['forced_receipts'] == 'INCOMPLETE'
    with pytest.raises(InputError,match='PILOT_CLEANUP'):
        case.pilot.node.termination(dict(trace,cleanup='REAPED'),{})


def test_failed_cleanup_retains_original_timeout_and_missing_tasks(case,monkeypatch):
    trace = {}
    observer = case.pilot.node.mpi_trace
    monkeypatch.setattr(observer,'child',lambda *a:os.getpid())
    def fail(active,limit,**kw):
        raise InputError('MPI_CLEANUP_UNVERIFIED')
    monkeypatch.setattr(observer,'terminate_owned',fail)
    with pytest.raises(InputError,match='MPI_CLEANUP_UNVERIFIED'):
        observer.observe([],{},0,trace,lambda _:None,retain_cleanup=True)
    assert trace['cleanup']=='FORCED_INCOMPLETE'
    assert trace['observation_failure']['issue']=='MPI_TIMEOUT'
    assert trace['forced_cleanup']['remaining']==[trace['root']]
    assert trace['forced_cleanup']['waits']==[]
    assert case.pilot.cleanup_summary(trace)['forced_receipts']=='INCOMPLETE'


def test_successor_requires_prior_reconciliation(interrupted):
    c = interrupted
    with pytest.raises(InputError,match='RETRY_PREDECESSOR_CHANGED'):
        c.run('propose')
    assert not (c.new/'intent.draft.json').exists()
    assert not (c.cwd.with_name(c.retry.LEG)).exists()


def test_changed_parameters_block_reconciliation(interrupted):
    c = interrupted
    with (c.cwd/'OUTCAR').open('a') as out:
        out.write(' NKPTS = 60 NBANDS = 336 NIONS = 80 NPLWV = 512000 ENCUT = 450 eV NCORES_PER_BAND = 4\n')
    with pytest.raises(InputError,match='RETRY_PARAMETER:NCORES_PER_BAND'):
        c.run('reconcile')
    assert not c.fence.with_suffix('.terminal').exists()


def test_v8_additionally_pins_node134_preflight_inventory(case,monkeypatch):
    runtime = case.pilot.runtime
    path = '/lib64/synthetic.so'
    record = dict(path=path,sha256='1'*64,components=[])
    observed = {path:record}
    classes = {path:'first_node_observation'}
    pins = {path:record['sha256']}
    release = dict(case.r,runtime_files=observed,component_closure={},closures={},witness_closure={},
                   bash_closure={},accepted_node_pins=pins,predecessor_node_pins_sha256=sha256(canonical(pins)),
                   version=8)
    monkeypatch.setattr(runtime,'pin_for_observation',lambda *args:'first_node_observation')
    monkeypatch.setattr(runtime.integrity,'verify_search_pins',lambda *args:None)
    assert runtime.node_view(release,observed,classes,{})['rank_map_pins']==pins
    release['predecessor_node_pins_sha256'] = '0'*64
    with pytest.raises(InputError,match='PILOT_RETRY_NODE_PINS'):
        runtime.node_view(release,observed,classes,{})
