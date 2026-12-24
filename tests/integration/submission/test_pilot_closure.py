"""Synthetic Job 40093 archives only. No real scheduler, MPI or VASP."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.paths import inspect
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission.models import DispatchOutcome
from test_open_d_pilot import pilot
from test_pilot_review import case
from test_pilot_retry import interrupted, retry_args, write
from test_pilot_recovery import rejected, map_line


def measurements():
    energies = dict.fromkeys(('e_0_energy','e_wo_entrp','e_fr_energy'),'-430.08289518')
    return dict(energies_eV=energies,final_scf_eV=energies.copy(),xml_calculation_eV={'e_0_energy':'0.00000000'},
                final_iteration_energy_eV='-430.082895180',species=['Ca','Cu'],vasp_version='5.4.4.18Apr17-6-g9f103f2a35',
                scf_converged=True,xml_complete=True,incar_consistent=True,scf_delta_e='-0.50537E-06',
                scf_delta_eps='-0.19247E-06',magnetization=['8.0000'],force_vectors_eV_per_A=[['1','0','0'],['0','0','0']])


def test_printed_values_and_quantitative_differences(pilot):
    import pilot_closure as c
    a = measurements()
    b = deepcopy(a)
    b['force_vectors_eV_per_A'][0][0]='1.00'
    b['force_vectors_eV_per_A'][1]=['-0.003','0.004','0']
    b.update(scf_delta_e='-0.50528E-06',magnetization=['7.9999'])
    data = c.compare(a,b)
    assert data['energies_eV']['e_0_energy']['job_40058']=='-430.08289518'
    assert all(row['equal'] for row in data['energies_eV'].values())
    assert Decimal(data['electronic_eV']['scf_delta_e']['delta'])==Decimal('9e-11')
    assert data['total_magnetization_muB']['delta']=='-0.0001'
    forces = data['forces_eV_per_A']
    assert not forces['equal'] and forces['changed_atoms']==1
    assert forces['by_atom'][1]['atom']==2 and forces['by_atom'][1]['element']=='Cu'
    assert forces['by_atom'][1]['delta']==['-0.003','0.004','0']
    assert Decimal(forces['max_vector_norm'])==Decimal('0.005')
    assert Decimal(forces['max_abs_component'])==Decimal('0.004')
    assert Decimal(forces['rms_component']).quantize(Decimal('1e-10'))==Decimal('0.0020412415')
    assert data['tolerances'] is None and data['independent_reference']=='NOT_ESTABLISHED'
    assert c.compare(a,a)['forces_eV_per_A']['equal']


@pytest.mark.parametrize('fault,code',[('atoms','CLOSURE_COMPARABILITY'),('missing','CLOSURE_SHAPE'),
    ('force','CLOSURE_FORCE'),('nan','INCAR_NUMBER'),('entropy','CLOSURE_ENERGY'),('moment','CLOSURE_SHAPE')])
def test_no_comparison_of_incompatible_observations(pilot,fault,code):
    import pilot_closure as c
    m = measurements()
    if fault=='atoms':
        m['species'].reverse()
    elif fault=='missing':
        m['force_vectors_eV_per_A'].pop()
    elif fault=='force':
        m['force_vectors_eV_per_A'][0].pop()
    elif fault=='nan':
        m['force_vectors_eV_per_A'][0][1]='NaN'
    elif fault=='entropy':
        m['energies_eV']['e_0_energy']='0'
    else:
        m['magnetization']=[]
    with pytest.raises(InputError,match=code):
        c.compare(measurements(),m)


@pytest.fixture
def completed(rejected,monkeypatch):
    import pilot_closure as closure
    c = rejected
    p,root = c.pilot,c.v9
    monkeypatch.setattr(c.rec,'SEALED_PREDECESSOR',c.recover('reconcile')['sha256'])
    old_measure = p.science.science_measurements
    def measure(cwd,*args):
        data = dict(old_measure(cwd),**measurements())
        if cwd!=c.v8cwd:
            data.update(scf_delta_e='-0.50528E-06')
        return data
    monkeypatch.setattr(p.science,'science_measurements',measure)
    monkeypatch.setattr(c.rec,'SEALED_REVIEW',c.recover('review')['sha256'])
    key = c.recover('inventory')['inventory_sha256']
    build = p.mpi.build
    def fake_build(*args,**kwargs):
        build(*args,**kwargs)
        entry = root/'bin/rehearsal-entry'
        entry.write_text('synthetic inert file')
        data = loads((root/'bin/build.json').read_bytes())
        data['entry']['sha256'] = inspect(entry)['sha256']
        write(root/'bin/build.json',data)
    monkeypatch.setattr(p.mpi,'build',fake_build)
    out = c.recover('propose',inventory_sha256=key)
    args = dict(retry_args(out),inventory_sha256=key)
    c.recover('approve',**args)
    c.fake.stdout = b'40093\n'
    c.recover('dispatch',**args)
    c.fake.write_jobs([])
    r = loads((root/'mpi-release.json').read_bytes())
    t = deepcopy(c.trace)
    t.update(p.node.plan_identity(r))
    t['cwd']['metadata'] = r['cwd_metadata']
    t['allocation'].update(job='40093',token=r['token'],entry=out['proposed_argv'][-3:])
    t['execs'][1]['argv'][4] = '/tmp/40093.1.all.q/machines'
    for event in t['execs']:
        event['cwd']=out['cwd']
    t.update(cleanup='REAPED',integrity=dict(integrity='OBSERVED_AT_SAMPLES',risk={},**p.site.STRICT),
             waits=[dict(e,raw=0) for e in [t['root']]+[f['child'] for f in t['forks']]],
             maps=[dict(e,phase='exit',maps=map_line(e['exe'])) for e in t['execs']])
    start = {k:t[k] for k in (*p.node.plan_identity(r),'supervisor','allocation','cwd')}
    write(root/'pilot-start.json',start)
    write(root/'pilot-entered.json',dict(token=r['token'],release_sha256=out['release_sha256']))
    vasp = p.site.VASP
    paths = {e['exe'] for e in t['execs']}
    t['verified_maps']={path:dict(identity=[0,1,9],sha256='x') for path in paths}
    report = dict(runtime_files={path:dict(components=[dict(path=path,device=1,inode=9)]) for path in paths},
                  mca={},candidate_search={},late_load=dict(files={}))
    t['early']=dict(coverage='SNAPSHOTS_ONLY',elapsed_sampling_ms=500,
        node_identities_sha256=c.review.digest(p.node.node_identities(report)),
        ranks={e['mpi_rank'][0]:dict(pid=e['pid'],start_ticks=e['start_ticks'],samples=1,last_ms=250,
          changes=[dict(paths=[vasp],sample=1,elapsed_ms=250,state='STARTUP_CLOSURE_PRESENT',maps_sha256='a'*64)])
          for e in t['execs'][2:]})
    write(root/'pilot.wait.json',t)
    write(root/'node-runtime.json',report)
    write(root/'pilot-after.json',dict(report,cwd=t['cwd']))
    (root/'joined.log').write_text('test')
    cwd = Path(out['cwd'])
    for name in ('vasprun.xml','OSZICAR','OUTCAR'):
        (cwd/name).write_text('test')
    result = dict(start,evidence={k:inspect(root/k)['sha256'] for k in p.node.ARTIFACTS},
                  outputs=measure(cwd)['outputs'],**p.site.STRICT)
    write(root/'pilot-result.json',result)
    view = dict(version=9,execution_scope='production',rank_map_pins=dict.fromkeys(paths,'x'),
                late_pins={},late_closures={},closures={vasp:{},p.site.MPI:{}},
                runtime={'shell':{'path':'/bin/bash'}},bash_closure={})
    view['runtime_files']=report['runtime_files']
    monkeypatch.setattr(p.site,'numeric_owner',lambda *a,**kw:{})
    monkeypatch.setattr(p.runtime,'replay',lambda *a:view)
    def query(spec):
        if spec.kind=='qacct':
            data = Path('tests/fixtures/sge_synthetic/oge_6_2u7_qacct_single.txt').read_text()
            data = data.replace('synthetic_owner',c.profile['expected_owner']['name']).replace('synthetic-node','node134')
            data = data.replace('1001','40093').replace('a'*32,r['token'])
            return DispatchOutcome('PROCESS_STARTED',0,stdout=(data+'\narid undefined\nru_wallclock 62772s\n').encode())
        if '-xml' in spec.argv:
            return c.fake.query(spec)
        return DispatchOutcome('PROCESS_STARTED',1,stderr=b'Following jobs do not exist: 40093\n')
    monkeypatch.setattr(p.diag,'BoundedRunner',lambda profile:SimpleNamespace(query=query))
    audit = root/'plan-review-synthetic'
    audit.mkdir()
    disposition = p.collect(c.profile,r,dict(c.plan,cwd=str(cwd)),None,audit)
    assert disposition['output_and_scf']=='VERIFIED',disposition
    c.collection = audit/'current-production'
    c.closure = closure
    c.fake.calls.clear()
    monkeypatch.setattr(p.diag,'BoundedRunner',lambda *a:pytest.fail('scheduler called'))
    return c


def test_offline_replay_is_idempotent_and_held(completed):
    c = completed
    before = {p:inspect(p) for p in [*c.v9.rglob('*'),c.v9fence,c.next_fence] if p.is_file()}
    result = c.closure.run()
    assert result==c.closure.run()
    report = loads(Path(result['report']).read_bytes())
    assert report['collector']['supervisor_exit']=='NOT_INDEPENDENTLY_OBSERVED'
    assert report['collector']['acceptance']=='HELD' and report['predecessor_execution']=='REJECTED'
    assert report['comparison']['forces_eV_per_A']['equal']
    assert report['collector']['cleanup']['natural_waits']==67
    assert report['scientific_gate']=='PENDING' and not report['dispatch_allowed']
    assert not c.v9fence.with_suffix('.terminal').exists() and not c.fake.calls
    target = Path(result['report'])
    target.write_bytes(b'changed')
    with pytest.raises(InputError,match='PILOT_CHANGED'):
        c.closure.run()
    assert target.read_bytes()==b'changed'
    assert all(inspect(p)==pin for p,pin in before.items())


@pytest.mark.parametrize('name,code',[
    ('qacct.stdout','CLOSURE_ACCOUNTING'),('termination.json','CLOSURE_TERMINATION'),
    ('scientific-measurements.json','CLOSURE_MEASUREMENTS'),('pilot.wait.json','PILOT_WAIT_STATUS'),
    ('pilot-after.json','PILOT_EVIDENCE'),('bin/src/pilot_node.py','CLOSURE_SOURCE'),
    ('node-runtime.json','PILOT_EVIDENCE'),('scientific-review.json','OPEN_D_SITE_PIN')])
def test_archive_drift_cannot_close(completed,name,code):
    c = completed
    path = c.collection/name if (c.collection/name).is_file() else c.v9/name
    if name=='qacct.stdout':
        path.write_bytes(path.read_bytes().replace(b'40093',b'40094'))
    elif name=='pilot.wait.json':
        trace = loads(path.read_bytes())
        trace['waits'][-1]['raw']=256
        write(path,trace)
    else:
        path.write_bytes(path.read_bytes()+b' ')
    with pytest.raises(InputError,match=code):
        c.closure.run()
    assert not (c.v9/c.closure.REPORT).exists() and not c.v9fence.with_suffix('.terminal').exists()
