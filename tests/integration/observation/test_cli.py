import os
from pathlib import Path
import sys
import time

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.monitoring import field
from ai_chem_input.monitoring.__main__ import main
from ai_chem_input.monitoring.assessment import evaluate
from ai_chem_input.monitoring.capture import acquire, SYNTHETIC
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission import runner, service, reconcile, worker, store
from ai_chem_input.submission.models import DispatchOutcome
from f1_support import INV, EMPTY, profile, sample, scenario, T

PUBLIC = Path('tests/fixtures/observation')


@pytest.mark.parametrize('job,execution', [('39682','ACCOUNTING_DISAGREEMENT'),('40052','REJECTED'),
                                          ('40058','REJECTED'),('40093','PASS')])
def test_keep_dispositions(job,execution,capsys):
    assert main(['replay','--case','tests/fixtures/monitoring/'+job+'.json']) == 0
    r = loads(capsys.readouterr().out)
    axes = r['axes']
    assert axes['execution']['state'] == execution
    assert not any(r[k] for k in ('dispatch_allowed','child_eligible','reference_eligible','release_eligible'))
    if job in ('40058','40093'):
        assert axes['output']['state'] == 'VERIFIED' and axes['collector']['state'] == 'HELD'
        assert axes['scientific_gate']['state'] == 'PENDING'
    if job == '40093':
        assert axes['scf']['state'] == 'VERIFIED'
        assert axes['execution']['mapping_coverage'] == 'SNAPSHOTS_ONLY'
        assert axes['execution']['supervisor_exit'] == 'NOT_INDEPENDENTLY_OBSERVED'
    if job == '39682':
        assert axes['execution']['exit_status'] == 73 and axes['scheduler']['exit_status'] == 0
    if job == '40052':
        assert {'TIMEOUT','FORCED_CLEANUP'} <= set(axes['execution']['reasons'])


@pytest.mark.parametrize('args',[['capture','--config','dummy','--out','x'],
                                 ['capture','--field','--out','x','--config','dummy','--cmd','forbidden'],
                                 ['capture','--f','--config','dummy','--out','x'],['submit'],[]])
def test_no_implicit_field_mode(args,monkeypatch):
    def forbidden(*args):
        raise AssertionError('field')
    monkeypatch.setattr(field,'collect',forbidden)
    with pytest.raises(SystemExit) as error:
        main(args)
    assert error.value.code == 2


@pytest.mark.parametrize('change,rc', [('none',0), ('time',4), ('failure',3), ('tampered',2), ('diff',5)])
def test_cli_exit_codes_and_replay(tmp_path,capsys,change,rc):
    from f1_support import revise
    c = sample(*scenario())
    if change == 'time':
        c = revise(c,as_of=T+10)
    if change == 'failure':
        outcome = DispatchOutcome('PROCESS_STARTED',1,started_at=T,finished_at=T,stderr=b'private diagnostic')
        c = sample(profile(),{INV:outcome})
    report = evaluate(c)
    if change == 'tampered':
        c['as_of'] += 1
    if change == 'diff':
        report['linked']['intent_1001']['release_eligible'] = True
    first, second = tmp_path/'case.json', tmp_path/'report.json'
    first.write_bytes(canonical(c))
    second.write_bytes(canonical(report))
    assert main(['compare','--case',str(first),'--report',str(second)]) == rc
    out = capsys.readouterr().out
    assert 'private diagnostic' not in out and '/SYNTHETIC/' not in out
    if change == 'diff':
        assert loads(out)['differences'] == ['/linked/intent_1001/release_eligible']
    elif rc != 2:
        assert loads(out)['matched'] is True
        assert main(['replay','--case',str(first)]) == rc
        assert capsys.readouterr().out.encode() == canonical(report)+b'\n'
        assert main(['inspect','--case',str(first)]) == rc
        assert loads(capsys.readouterr().out)['queue']['selected_request_id'] is None


def test_finite_budget_and_failures():
    p = profile()
    calls = []
    def query(spec,deadline):
        calls.append(spec)
        return DispatchOutcome('PROCESS_STARTED',0,stdout=EMPTY,started_at=T,finished_at=T)
    c = acquire(p,SYNTHETIC,query,lambda:dict(user=None,cell=None),
                monotonic=iter([0,0,31]).__next__,clock=lambda:T)
    assert len(calls) == 1 and 'BUDGET_EXHAUSTED' in evaluate(c)['quality']
    def bad():
        raise PermissionError()
    r = evaluate(acquire(p,SYNTHETIC,query,bad,clock=lambda:T))
    assert r['exit_code'] == 3 and 'PERMISSION_DENIED' in r['quality'] and len(calls) == 1


@pytest.mark.parametrize('failure',[False,True])
def test_capture_handler_private_files_only(tmp_path,monkeypatch,capsys,failure):
    """CLI wiring with a stub query method and no installed client or scheduler invocation."""
    p = profile()
    p.update(qsub_path='/SYNTHETIC/unusable',roots={k:([str(tmp_path/k)] if k in ('protected','source') else str(tmp_path/k))
                    for k in ('source','protected','output','registry','lock','state')})
    out = tmp_path/'capture'
    sentinel = tmp_path/'keep'
    sentinel.write_bytes(b'untouched')
    monkeypatch.setattr(field,'check',lambda _:dict(profile=p))
    monkeypatch.setattr(field,'defaults',lambda _:dict(user=None,cell=None))
    calls = []
    def fake(self,spec,deadline):
        calls.append(spec.argv)
        assert spec.kind == 'qstat' and spec.argv[1:] == INV
        return DispatchOutcome('PROCESS_STARTED',int(failure),stdout=EMPTY,started_at=time.time(),
                               finished_at=time.time())
    monkeypatch.setattr(runner.BoundedRunner,'query',fake)
    forbidden, active = [], False
    def stop(*args,**kwargs):
        forbidden.append('operation')
        raise AssertionError('forbidden')
    for obj,name in ((runner.BoundedRunner,'_run'), (runner.BoundedRunner,'dispatch'),(worker,'once'),
                     (service,'submit'),(reconcile,'reconcile_submission'),(store.SubmissionStore,'connect')):
        monkeypatch.setattr(obj,name,stop)
    def audit(event,args):
        if not active:
            return
        if event.startswith(('sqlite3.', 'subprocess.', 'socket.', 'os.exec', 'os.spawn', 'os.system',
                             'os.fork','os.posix_spawn','os.unlink','os.rename','os.remove','os.chmod')):
            stop()
        if event == 'open':
            path, _, flags = args
            if isinstance(path,int):
                path = os.readlink("/proc/self/fd/"+str(path))
            if str(path).endswith(('.sqlite3','.sqlite','.db','POTCAR')):
                stop()
            if flags & (os.O_CREAT|os.O_WRONLY|os.O_TRUNC|os.O_RDWR|os.O_APPEND) and Path(path).parent != out:
                stop()
        if event == 'os.mkdir' and Path(args[0]) != out:
            stop()
    sys.addaudithook(audit)
    args = ['capture','--field','--config','synthetic','--out',str(out)]
    try:
        active = True
        expected = 3 if failure else 0
        assert main(args) == expected
        result = capsys.readouterr().out
        assert len(calls) == (1 if failure else 2)
        for op in ('replay','inspect','compare'):
            options = ['--report',str(out/'measured.json')] if op == 'compare' else []
            assert main([op,'--case',str(out/'capture.json')]+options) == expected
            if op == 'replay':
                assert capsys.readouterr().out == result
        assert main(args) == 2
    finally:
        active = False
    assert len(calls) == (1 if failure else 2) and not forbidden and sentinel.read_bytes() == b'untouched'
    assert not out.stat().st_mode & 0o077
    hashes = loads((out/'digests.json').read_bytes())
    assert set(hashes) == {'measured.json','capture.json'}
    for path in out.iterdir():
        assert not path.stat().st_mode & 0o077
        if path.name in hashes:
            assert sha256(path.read_bytes()) == hashes[path.name]


def test_field_offline_config_reuse(tmp_path,monkeypatch,capsys):
    from submission_support import make_case
    monkeypatch.delenv('SGE_ROOT',raising=False)
    monkeypatch.delenv('SGE_CELL',raising=False)
    monkeypatch.setattr(field.admission,'user_qstat_defaults_path',lambda:tmp_path/'defaults')
    _, path, config, _ = make_case(tmp_path,live=False)
    monkeypatch.setattr(field,'protected_target',lambda x:x)
    monkeypatch.setattr(field.runner,'validate_target_runtime',lambda:None)
    assert main(['check','--config',str(path)]) == 0
    assert not loads(capsys.readouterr().out)['live_dispatch_allowed']
    p = config['profile']
    p['live_enabled'] = True
    path.write_bytes(canonical(config))
    assert main(['check','--config',str(path)]) == 2
    p['live_enabled'] = False
    p['qstat_path'] = p['qsub_path']
    path.write_bytes(canonical(config))
    assert main(['check','--config',str(path)]) == 2
    p['qstat_path'] = str(Path(p['qsub_path']).with_name('qstat'))
    p['cluster_epoch'] = 'different'
    path.write_bytes(canonical(config))
    assert main(['check','--config',str(path)]) == 2


def test_public_fixture():
    cap = loads((PUBLIC/'capture.json').read_bytes())
    assert sample(*scenario()) == cap
    measured = loads((PUBLIC/'measured.json').read_bytes())
    assert evaluate(cap) == measured
    assert not measured['live_dispatch_allowed'] and cap['source'] == SYNTHETIC


@pytest.mark.parametrize('root',['state','registry','lock','protected','source','output'])
def test_no_evidence_write_in_operational_roots(root,tmp_path):
    roots = {name:str(tmp_path/name) for name in ('state','registry','lock','output','source','protected')}
    dest = Path(roots[root])/'new'
    roots['source'],roots['protected'] = [roots['source']], [roots['protected']]
    with pytest.raises(InputError,match='OUTPUT_SCOPE'):
        field.output_directory(dest,dict(roots=roots))
    assert not dest.parent.exists()
