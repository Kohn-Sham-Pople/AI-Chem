"""Real isolated Python inventory plus a synthetic one-shot qmaster transaction."""
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from test_direct_wait import history, wait
from test_field_diagnostic import diag, site, outcome, sample_output, summary


@pytest.fixture
def acquisition(history, wait, monkeypatch):
    import bootstrap_inventory as acq
    c = history
    root = acq.inventory_root(c.new)
    source = acq.source_root(c.new)
    source_files = {'ai_chem_input/submission/'+n+'.py':'c'*64 for n in ('field','handoff','boundary','sge','models')}
    monkeypatch.setattr(acq,'source_pins',lambda path:source_files if path == source else None)
    monkeypatch.setattr(acq,'WAIT_SOURCE_DIGEST',sha256(canonical(source_files)))
    review, sample, _ = wait.history(c.prior,c.p,c.seed,c.tokens)
    token = '8'*32
    m = acq.manifest(root,c.new,c.p,c.seed,sample,token,[],None)
    acq.prepare(root,m)
    acq.f.save(root/'reference.json',canonical(review))
    policy = acq.deployed(root,m,c.seed)
    inner = wait.v2.BoundedRunner._run
    def runner(self,spec,deadline=None):
        if spec.kind == 'qsub' and spec.argv[-1].endswith('/inventory.py'):
            assert acq.field.fence_path(c.p,acq.LEG).exists()
            c.calls.append(spec.argv)
            return outcome(b'39901\n')
        if spec.kind == 'qacct' and spec.argv[-1]=='39901':
            return outcome(summary('39901',c.owner,token,0))
        if spec.kind == 'qstat' and spec.argv[-2:] == ('-j','39901'):
            return outcome(code=1,stderr=b'Following jobs do not exist: 39901\n')
        return inner(self,spec,deadline)
    monkeypatch.setattr(wait.v2.BoundedRunner,'_run',runner)
    spec = acq.f.spec_for(c.p,policy,acq.LEG,token)
    return acq,c,m,sample,root,policy,spec


def report_for(acq,c,m,sample,root,policy,spec):
    job = '39901'
    from types import SimpleNamespace
    frame = SimpleNamespace(**vars(c))
    frame.root,frame.policy,frame.token = root,dict(policy,script_sha256=acq.COLLECTOR),m['token']
    r = loads(sample_output(acq.wait.v2,frame,job)['OBSERVER'].split(b'\t')[-1])['measurement']
    alloc = {k:r[k] for k in ('config','pe_hostfile','machines','spool','spool_chain','scratch')}
    cfg = [s for s in acq.f.decode(alloc['config']).decode().splitlines() if not s.startswith(('njob_args=','script_file='))]
    cfg += ['njob_args=4','script_file='+spec.argv[-5]]+['job_arg%d=%s'%(i,v) for i,v in enumerate(spec.argv[-4:],1)]
    alloc['config'] = acq.f.b64(('\n'.join(cfg)+'\n').encode())
    py,loader = m['python']['path'], m['node']['loader']['path']
    files,modules = {},{}
    def add(path, digest):
        files[path] = dict(path=path,sha256=digest,uid=m['uid'],gid=42,mode=stat.S_IFREG|0o644,
                           device=os.makedev(8,1),inode=len(files)+1,size=12)
    maps = b''
    for path in (py,loader,'/lib64/synthetic.so'):
        add(path,sample['file_hashes'].get(path,'a'*64))
        maps += ('1000-2000 r-xp 0 08:01 %d %s\n'%(files[path]['inode'],path)).encode()
    aliases = dict(zip(files,files))
    for name,digest in m['source_files'].items():
        path = str(Path(m['source_root'])/name)
        add(path,digest)
        modules[name[:-3].replace('/','.')] = dict(path=path,origin=path,cache=None)
    for name in ('json','hashlib','encodings','zoneinfo','dataclasses','socket','subprocess'):
        path = '/stdlib/'+name+'.py'
        add(path,'b'*64)
        add(path+'c','d'*64)
        modules[name] = dict(origin=path,path=path,cache=path+'c')
    return dict(version=1,host='node134',job=job,token=m['token'],uid=m['uid'],cwd=m['cwd'],
                source_root=m['source_root'],python=py,python_version='3.9.19 (synthetic)',flags=[1,1,1],
                manifest=sha256(canonical(m)),files=files,modules=modules,map_files=aliases,archived_files={},
                maps_b64=acq.f.b64(maps),allocation=alloc,node_probe=dict(mode=wait_mode(),
                searches={'rsh':'/tmp/'+job+'.1.all.q/rsh'},loader_dependencies={'shell':sample['resolved_libraries']}))


def wait_mode():
    from ai_chem_input.submission.field import WAIT_MODE
    return WAIT_MODE


def test_bootstrap_transaction(acquisition):
    acq,c,m,sample,root,policy,spec = acquisition
    args = [c.prior,root,c.p,c.seed,c.tokens,c.token,policy,m]
    unchanged = {p:p.read_bytes() for p in c.new.rglob('*') if p.is_file()}
    with pytest.raises(InputError,match='FIELD_OPERATOR_CONFIRMATION'):
        acq.submit(*args,'wrong')
    acq.submit(*args,m['token'])
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        acq.submit(*args,m['token'])
    with pytest.raises(FileNotFoundError):
        acq.transition(c.new,c.p,c.next_token,m['reference_sha256'])
    assert spec.argv[-5:] == (m['python']['path'],'-I','-S','-B',str(root/'bundle/inventory.py'))
    assert 'h_rt=00:05:00' in spec.argv
    assert not any('BASH_ENV=' in arg for arg in spec.argv)
    report = report_for(*acquisition)
    (root/'logs'/(m['token']+'.out')).write_bytes(b'PE start\nNODE134_BOOTSTRAP_V1 '+canonical(report)+b'\nPE stop\n')
    acq.collect(root,c.p,policy,m,sample)
    path,pins,_ = acq.transition(c.new,c.p,c.next_token,m['reference_sha256'])
    assert pins == loads(path.read_bytes()) and any(p['path'].endswith('.pyc') for p in pins)
    excluded = (m['python']['path'],'/etc/ld.so.cache')
    assert all(pin['path'] not in excluded and not pin['path'].startswith(m['source_root']+'/') for pin in pins)
    release = [dict(path=str(Path(m['source_root'])/k),sha256=v) for k,v in m['source_files'].items()]
    approved = dict(c.next_policy,reference_review_sha256=m['reference_sha256'],source_root=m['source_root'],
                    bootstrap_files=pins+release+[dict(path='/etc/ld.so.cache',sha256=m['node']['cache_sha256'])])
    acq.check_wait_policy(c.new,c.p,c.next_token,approved)
    with pytest.raises(InputError,match='BOOTSTRAP_POLICY_PINS'):
        acq.check_wait_policy(c.new,c.p,c.next_token,dict(approved,bootstrap_files=[]))
    with pytest.raises(InputError,match='BOOTSTRAP_TRANSITION'):
        acq.transition(c.new,c.p,'7'*32,m['reference_sha256'])
    assert all(p.read_bytes() == raw for p,raw in {**c.immutable,**unchanged}.items())
    assert not acq.field.fence_path(c.p,acq.LEG).with_suffix('.terminal').exists()
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        acq.field.guard_live_admission(c.p)
    wait_args = (c.prior,c.new,c.p,c.seed,c.tokens)
    with pytest.raises(InputError,match='BOOTSTRAP_POLICY_PINS'):
        acq.wait.submit(*wait_args,dict(approved,bootstrap_files=[]),c.next_token,c.token,c.next_token)
    acq.wait.submit(*wait_args,approved,c.next_token,c.token,c.next_token)
    assert (c.new/(acq.field.WAIT_LEG+'.id')).read_bytes() == b'39700'
    assert all(p.read_bytes() == raw for p,raw in c.immutable.items())


@pytest.mark.parametrize('fault,code',[('master','BOOTSTRAP_IDENTITY'),('unmapped','BOOTSTRAP_MAPPING_CHANGED'),
    ('wrong_python','BOOTSTRAP_FILE_SET'),('missing_branch','BOOTSTRAP_VALIDATOR_MODULE'),
    ('unsafe_file','BOOTSTRAP_FILE'),('injected','BOOTSTRAP_FILE_SET'),('wrong_args','FIELD_SPOOL_IDENTITY')])
def test_bad_node_capture(acquisition,fault,code):
    acq,c,m,sample,root,policy,spec = acquisition
    report = report_for(*acquisition)
    if fault == 'master': report['host'] = 'master'
    if fault == 'unmapped': report['files'][m['python']['path']]['inode'] += 1
    if fault == 'wrong_python': report['files'][m['python']['path']]['sha256'] = '1'*64
    if fault == 'missing_branch': report['modules']['ai_chem_input.submission.field']['path'] = m['python']['path']
    if fault == 'unsafe_file': report['files']['/lib64/synthetic.so']['mode'] |= 2
    if fault == 'injected': report['files']['/lib64/libxtables.so.12.2'] = {}
    if fault == 'wrong_args':
        r = report['allocation']
        r['config'] = acq.f.b64(acq.f.decode(r['config']).replace(b'job_arg1=-I',b'job_arg1=-s'))
    with pytest.raises(InputError) as exc:
        acq.candidate(report,m,'39901',sample)
        acq.f.verify_allocation(root,c.p,policy,m['token'],acq.LEG,'39901',spec,report['allocation'])
    assert exc.value.code == code or (fault == 'missing_branch' and exc.value.code=='BOOTSTRAP_FILE_SET')


def test_real_isolated_imports_and_mapped_file_hashes():
    # Only test filesystem ancestor ownership is modelled: Cloud uses mapped
    # root and pytest can run below /tmp. File and mapped inode reads are real.
    code = """
import os, sys
from pathlib import Path
source = Path('src').resolve()
sys.path[:0] = [str(source), str(Path('tools/boundary/bootstrap').resolve())]
import inventory
from ai_chem_input.submission import handoff,field
inventory.verify_owners = lambda path: None
maps = handoff.live_mappings()
modules, files = inventory.module_inventory(source,str(Path(sys.executable).resolve()),maps,[])
assert modules['ai_chem_input.submission.field']['path'].endswith('/field.py')
assert files[modules['json']['path']]['sha256']
assert all(files[str(Path(p).resolve())]['inode'] == i[2] for p,i in maps.items())
"""
    result = subprocess.run([sys.executable,'-I','-S','-B','-c',code],capture_output=True)
    assert result.returncode == 0, result.stderr

@pytest.mark.parametrize('output',[b'PE start\nPE stop', b'NODE134_BOOTSTRAP_V1 {}\nNODE134_BOOTSTRAP_V1 {}'])
def test_missing_or_duplicate_node_output(wait,output):
    import bootstrap_inventory as acq
    with pytest.raises(InputError,match='BOOTSTRAP_NODE_RECORD'):
        acq.node_record(output)

def test_reject_modified_deployed_release(acquisition, monkeypatch):
    acq,c,m,sample,root,policy,spec = acquisition
    monkeypatch.setattr(acq,'source_pins',lambda path:dict(m['source_files'],unexpected='a'*64))
    with pytest.raises(InputError,match='BOOTSTRAP_WAIT_RELEASE'):
        acq.manifest(root,c.new,c.p,c.seed,sample,m['token'],[],None)


@pytest.fixture
def recovery(acquisition,monkeypatch):
    acq,c,old,sample,previous,old_policy,_ = acquisition
    inner = acq.wait.v2.BoundedRunner._run
    token = 'a'*32
    recorded = []
    unavailable = set()
    def runner(self,spec,deadline=None):
        recorded.append((spec.kind,spec.argv))
        if spec.kind == 'qsub' and spec.argv[-1].endswith('/inventory.py'):
            successor = 'handoff-node134-bootstrap-v2' in spec.argv[-1]
            fence = acq.field.fence_path(c.p,acq.RECOVERY if successor else acq.LEG)
            assert fence.is_file()
            return outcome(b'39901\n' if successor else b'39657\n')
        if spec.kind == 'qacct' and spec.argv[-1] in unavailable:
            return outcome(code=1)
        if spec.kind == 'qacct' and spec.argv[-1] in ('39657','39901'):
            return outcome(summary(spec.argv[-1],c.owner,old['token'] if spec.argv[-1]=='39657' else token,0))
        if spec.kind == 'qstat' and spec.argv[-2:] == ('-j','39657'):
            return outcome(code=1,stderr=b'Following jobs do not exist: 39657\n')
        return inner(self,spec,deadline)
    monkeypatch.setattr(acq.wait.v2.BoundedRunner,'_run',runner)
    acq.submit(c.prior,previous,c.p,c.seed,c.tokens,c.token,old_policy,old,old['token'])
    (previous/'logs'/(old['token']+'.out')).write_bytes(
        b'Traceback (most recent call last):\n inventory.py field.validate_node\nparse_loader_list\nBOUNDARY_LOADER_OUTPUT\n')
    with pytest.raises(InputError,match='BOOTSTRAP_NODE_RECORD'):
        acq.collect(previous,c.p,old_policy,old,sample)
    audit, = previous.glob('collection-*')
    audit.rename(previous/acq.FAILED_AUDIT)
    # The historical collector did not copy the joined stream into the audit.
    (previous/acq.FAILED_AUDIT/'joined.stdout').unlink()
    historical = acq.failed_history(c.new,c.p)
    root = acq.inventory_root(c.new,acq.RECOVERY)
    newer = dict(old['source_files'])
    for name in newer:
        path = acq.source_root(c.new,acq.RECOVERY)/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(('# synthetic release: '+name).encode())
        newer[name] = sha256(path.read_bytes())
    monkeypatch.setattr(acq,'source_pins',lambda path: old['source_files'] if path == acq.source_root(c.new) else newer)
    monkeypatch.setattr(acq,'RECOVERY_SOURCE_DIGEST',sha256(canonical(newer)))
    m = acq.manifest(root,c.new,c.p,c.seed,sample,token,[],None,historical)
    acq.prepare(root,m)
    acq.f.save(root/'reference.json',(c.new/'reference.json').read_bytes())
    policy = acq.deployed(root,m,c.seed)
    args = (c.prior,root,c.p,c.seed,c.tokens,c.token,policy,m,token)
    spec = acq.f.spec_for(c.p,policy,acq.RECOVERY,token)
    record = report_for(acq,c,m,sample,root,policy,spec)
    record['version'] = 2
    node = m['node']
    raw = acq.f.decode(sample['loader_list']) + (node['loader']['path']+' (0x123)\n').encode()
    record['node_probe']['loader_probe'] = dict(argv=[node['loader']['path'],'--list',node['shell']['path']],
        returncode=0, stdout_b64=acq.f.b64(raw),stderr_b64='')
    return acq,c,previous,m,root,policy,args,record,sample,recorded,unavailable


def raw_loader_marker(m, capture):
    return b'NODE134_LOADER_V2 '+canonical(dict(job='39901',token=m['token'],host='node134',
             manifest=sha256(canonical(m)),loader_probe=capture))+b'\n'


def test_recovery_dispatch_and_wait_transition(recovery):
    acq,c,previous,m,root,policy,args,record,sample,recorded,unavailable = recovery
    kept = {p:p.read_bytes() for p in [*previous.rglob('*'),*c.new.rglob('*'),acq.field.fence_path(c.p,acq.LEG)]
            if p.is_file()}
    for job in ('39612','39639','39657'):
        unavailable.add(job)
        with pytest.raises(InputError,match='FIELD_ACCOUNTING_PENDING'):
            acq.submit(*args)
        assert not acq.field.fence_path(c.p,acq.RECOVERY).exists()
        unavailable.remove(job)
    recorded.clear()
    acq.submit(*args)
    assert [argv[-1] for kind,argv in recorded if kind=='qacct'] == ['39612','39639','39657']
    assert sum(kind=='qsub' for kind,argv in recorded) == 1
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        acq.submit(*args)
    (root/'logs'/(m['token']+'.out')).write_bytes(
        raw_loader_marker(m,record['node_probe']['loader_probe'])+b'NODE134_BOOTSTRAP_V2 '+canonical(record)+b'\n')
    acq.collect(root,c.p,policy,m,sample)
    _,pins,_ = acq.transition(c.new,c.p,c.next_token,m['reference_sha256'])
    def policy_for(source):
        return dict(c.next_policy,reference_review_sha256=m['reference_sha256'],source_root=str(source),
                    bootstrap_files=pins+[dict(path=str(source/k),sha256=v) for k,v in m['source_files'].items()]
                    +[dict(path='/etc/ld.so.cache',sha256=m['node']['cache_sha256'])])
    with pytest.raises(InputError,match='BOOTSTRAP_POLICY_PINS'):
        acq.check_wait_policy(c.new,c.p,c.next_token,policy_for(acq.source_root(c.new)))
    recorded.clear()
    acq.wait.submit(c.prior,c.new,c.p,c.seed,c.tokens,policy_for(Path(m['source_root'])),c.next_token,c.token,c.next_token)
    assert [argv[-1] for kind,argv in recorded if kind=='qacct'] == ['39612','39639','39657','39901']
    assert all(p.read_bytes()==v for p,v in kept.items())
    assert all(p.read_bytes()==v for p,v in c.immutable.items())
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        acq.field.guard_live_admission(c.p)


@pytest.mark.parametrize('fault,code',[('structured','BOOTSTRAP_NODE_FAILURE'),('mixed','BOOTSTRAP_NODE_RECORD'),
    ('wrong_job','BOOTSTRAP_FAILURE_IDENTITY'),('absent','BOOTSTRAP_NODE_RECORD'),('preload','BOUNDARY_LOADER_OUTPUT')])
def test_recovery_preserves_rejected_capture(recovery,fault,code):
    acq,c,previous,m,root,policy,args,record,sample,_,_ = recovery
    acq.submit(*args)
    capture = record['node_probe']['loader_probe']
    capture['stdout_b64'] = acq.f.b64(b'/lib64/libxtables.so.12.2 (0x11)\n'+acq.f.decode(capture['stdout_b64']))
    failure = dict(job='39901' if fault!='wrong_job' else '39657',token=m['token'],manifest=policy['manifest_sha256'],
                   host='node134',error='BOUNDARY_LOADER_OUTPUT',loader_probe=capture)
    fail = b'NODE134_BOOTSTRAP_FAILED_V2 '+canonical(failure)+b'\n'
    success = b'NODE134_BOOTSTRAP_V2 '+canonical(record)+b'\n'
    raw = {'mixed':fail+success,'absent':b'PE exit\n','preload':success}.get(fault,fail)
    raw = raw_loader_marker(m,capture) + raw
    (root/'logs'/(m['token']+'.out')).write_bytes(raw)
    with pytest.raises(InputError,match=code):
        acq.collect(root,c.p,policy,m,sample)
    audit, = root.glob('collection-*')
    assert (audit/'joined.stdout').read_bytes() == raw
    assert loads((audit/'loader.json').read_bytes())['loader_probe'] == capture
    if fault == 'structured':
        assert loads((audit/'node-failure.json').read_bytes()) == failure
    assert not (root/'verified.json').exists() and not (root/'bootstrap-pins.candidate.json').exists()


def test_recovery_rechecks_original_capture_before_fencing(recovery):
    acq,c,previous,m,root,policy,args,record,sample,_,_ = recovery
    saved = previous/acq.FAILED_AUDIT/'active.stdout'
    saved.write_bytes(saved.read_bytes()+b'\n')
    with pytest.raises(InputError,match='BOOTSTRAP_PREDECESSOR_CHANGED'):
        acq.submit(*args)
    assert not acq.field.fence_path(c.p,acq.RECOVERY).exists()


def test_successor_program_emits_failed_loader_evidence(wait,monkeypatch,capsys):
    from bootstrap import inventory
    from ai_chem_input.submission import field
    def fail(probe):
        field.shell_closure(Path('/lib64/ld-2.12.so'),Path('/bin/bash'),{'LC_ALL':'C'},{'lib.so':{}},probe)
    monkeypatch.setattr(inventory,'measure',fail)
    monkeypatch.setattr(field.b,'verify_pin',lambda p:Path('/lib64/lib.so'))
    monkeypatch.setattr(subprocess,'run',lambda argv,**kw:subprocess.CompletedProcess(argv,0,b'bad row\n',b''))
    monkeypatch.setenv('OBS_JOB_ID','39901')
    with pytest.raises(InputError,match='BOUNDARY_LOADER_OUTPUT'):
        inventory.main()
    marker, data = capsys.readouterr().out.split(' ',1)
    failure = loads(data)
    assert marker == 'NODE134_BOOTSTRAP_FAILED_V2' and failure['job'] == '39901'
    assert failure['error'] == 'BOUNDARY_LOADER_OUTPUT' and failure['loader_probe'] == dict(
        argv=['/lib64/ld-2.12.so','--list','/bin/bash'],returncode=0,stdout_b64='YmFkIHJvdwo=',stderr_b64='')


def test_shipped_collectors_match_both_immutable_pins(wait):
    import bootstrap_inventory as acq
    assert sha256((acq.f.TOOLS/'bootstrap/inventory_v1.py').read_bytes()) == acq.COLLECTOR
    assert sha256((acq.f.TOOLS/'bootstrap/inventory.py').read_bytes()) == acq.RECOVERY_COLLECTOR


def test_reject_master_preload_even_if_currently_mapped(recovery):
    acq,c,previous,m,root,policy,args,record,sample,_,_ = recovery
    path = '/lib64/synthetic.so'
    preload = acq.MASTER_PRELOAD
    f = record['files'].pop(path)
    record['files'][preload] = dict(f,path=preload)
    del record['map_files'][path]
    record['map_files'][preload] = preload
    raw = acq.f.decode(record['maps_b64']).replace(path.encode(),preload.encode())
    record['maps_b64'] = acq.f.b64(raw)
    with pytest.raises(InputError,match='BOOTSTRAP_MASTER_PRELOAD'):
        acq.candidate(record,m,'39901',sample)


@pytest.fixture
def permission_recovery(recovery,monkeypatch):
    acq,c,first,old,previous,old_policy,args,record,sample,_,unavailable = recovery
    inner = acq.wait.v2.BoundedRunner._run
    calls = []
    token = 'b'*32
    def runner(self,spec,deadline=None):
        calls.append((spec.kind,spec.argv))
        if spec.kind == 'qsub' and spec.argv[-1].endswith('/inventory.py'):
            if spec.cwd == old['cwd']:
                assert acq.field.fence_path(c.p,acq.RECOVERY).exists()
                return outcome(b'39663\n')
            assert acq.field.fence_path(c.p,acq.PERMISSION).exists()
            return outcome(b'39901\n')
        job = spec.argv[-1]
        if spec.kind == 'qacct' and job in ('39663','39901'):
            if job in unavailable:
                return outcome(code=1)
            return outcome(summary(job,c.owner,old['token'] if job=='39663' else token,0))
        if spec.kind == 'qstat' and spec.argv[-2:] == ('-j','39663'):
            return outcome(code=1,stderr=b'Following jobs do not exist: 39663\n')
        return inner(self,spec,deadline)
    monkeypatch.setattr(acq.wait.v2.BoundedRunner,'_run',runner)
    acq.submit(*args)
    probe = record['node_probe']['loader_probe']
    identity = dict(job='39663',token=old['token'],host='node134',manifest=old_policy['manifest_sha256'],loader_probe=probe)
    cache = Path(old['python']['path']).parent.parent/'lib/python3.9/__pycache__'
    failure = dict(identity,error='ValueError',detail='unsafe permissions: '+str(cache))
    raw = (b'NODE134_LOADER_V2 '+canonical(identity)+b'\nNODE134_BOOTSTRAP_FAILED_V2 '+canonical(failure)
           +b'\nTraceback (most recent call last):\n in module_inventory\n')
    (previous/'logs'/(old['token']+'.out')).write_bytes(raw)
    with pytest.raises(InputError,match='BOOTSTRAP_NODE_FAILURE'):
        acq.collect(previous,c.p,old_policy,old,sample)
    audit, = previous.glob('collection-*')
    audit.rename(previous/acq.PERMISSION_AUDIT)
    prior = acq.permission_history(c.new,c.p,old['predecessor'])
    root = acq.inventory_root(c.new,acq.PERMISSION)
    m = acq.manifest(root,c.new,c.p,c.seed,sample,token,old['supplemental'],old['archive_sha256'],old['predecessor'],prior)
    acq.prepare(root,m)
    acq.f.save(root/'reference.json',(c.new/'reference.json').read_bytes())
    policy = acq.deployed(root,m,c.seed)
    spec = acq.f.spec_for(c.p,policy,acq.PERMISSION,token)
    report = report_for(acq,c,m,sample,root,policy,spec)
    report['version'] = 2
    report['node_probe']['loader_probe'] = probe
    assert (root/'bundle/inventory.py').read_bytes() == (previous/'bundle/inventory.py').read_bytes()
    assert m['source_root'] == old['source_root'] and m['wait_token'] == c.next_token
    args = (c.prior,root,c.p,c.seed,c.tokens,c.token,policy,m,token)
    return acq,c,m,root,policy,args,report,sample,calls,unavailable


def test_permission_recovery_one_use_transition(permission_recovery,monkeypatch,capsys):
    acq,c,m,root,policy,args,record,sample,calls,unavailable = permission_recovery
    roots = [acq.inventory_root(c.new,leg) for leg in (acq.LEG,acq.RECOVERY)] + [c.new]
    immutable = {p:p.read_bytes() for base in roots for p in base.rglob('*') if p.is_file()}
    for leg in (acq.LEG,acq.RECOVERY):
        path = acq.field.fence_path(c.p,leg)
        immutable[path] = path.read_bytes()
    new_fence = acq.field.fence_path(c.p,acq.PERMISSION)
    calls.clear()
    def reject(m):
        raise ValueError('unsafe permissions: cache')
    monkeypatch.setattr(acq,'master_preflight',reject)
    with pytest.raises(ValueError,match='unsafe permissions'):
        acq.submit(*args)
    assert not calls and not new_fence.exists()
    monkeypatch.setattr(acq,'master_preflight',lambda m:dict(scope='master_only',modules=210))
    jobs = ['39612','39639','39657','39663']
    for job in jobs:
        unavailable.add(job)
        with pytest.raises(InputError,match='FIELD_ACCOUNTING_PENDING'):
            acq.submit(*args)
        assert not new_fence.exists() and all(kind!='qsub' for kind,argv in calls)
        unavailable.remove(job)
    calls.clear()
    acq.submit(*args)
    assert [argv[-1] for kind,argv in calls if kind=='qacct'] == jobs
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        acq.submit(*args)
    assert sum(kind=='qsub' for kind,argv in calls) == 1
    assert loads(new_fence.read_bytes())['master_preflight']['scope'] == 'master_only'
    (root/'logs'/(m['token']+'.out')).write_bytes(raw_loader_marker(m,record['node_probe']['loader_probe'])+
                                                 b'NODE134_BOOTSTRAP_V2 '+canonical(record)+b'\n')
    acq.collect(root,c.p,policy,m,sample)
    _,pins,_ = acq.transition(c.new,c.p,c.next_token,m['reference_sha256'])
    assert pins == acq.candidate(record,m,'39901',sample)
    # Drive the production candidate and plan commands with the fixture's
    # offline profile and non-executable entry. All pin/receipt checks run.
    seed = dict(c.seed,schema_version=1,host='node134',cluster_root='/opt/sge',preload=None)
    monkeypatch.setattr(acq.f,'load',lambda path,direct:(c.p,seed,c.tokens))
    monkeypatch.setenv('FIELD_ROOT',str(c.prior))
    monkeypatch.setenv('NODE_SOURCE',m['source_root'])
    pins_file = root/'bootstrap-pins.candidate.json'
    monkeypatch.setenv('FIELD_BOOTSTRAP_PINS',str(pins_file))
    monkeypatch.setenv('FIELD_BOOTSTRAP_PINS_SHA256','0'*64)
    monkeypatch.setattr(sys,'argv',['direct_wait.py','candidate'])
    with pytest.raises(InputError,match='BOOTSTRAP_REVIEW_PIN'):
        acq.wait.main()
    monkeypatch.setenv('FIELD_BOOTSTRAP_PINS_SHA256',sha256(pins_file.read_bytes()))
    acq.wait.main()
    policy_bytes = (c.new/'policy.candidate.json').read_bytes()
    generated = loads(policy_bytes)
    assert generated['source_root'] == m['source_root']
    acq.check_wait_policy(c.new,c.p,c.next_token,generated)
    monkeypatch.setenv('FIELD_POLICY_SHA256',sha256(policy_bytes))
    monkeypatch.setattr(sys,'argv',['direct_wait.py','plan'])
    acq.wait.main()
    assert 'Operator token: '+c.next_token in capsys.readouterr().out
    assert sum(kind=='qsub' for kind,argv in calls) == 1
    assert all(p.read_bytes()==v for p,v in {**immutable,**c.immutable}.items())
    assert not acq.field.fence_path(c.p,acq.field.WAIT_LEG).exists()
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        acq.field.guard_live_admission(c.p)


@pytest.mark.parametrize('file',['node-failure.json','loader.json','joined.stdout'])
def test_permission_history_detects_changed_archive(permission_recovery,file):
    acq,c,m,root,policy,args,record,sample,calls,_ = permission_recovery
    artifact = acq.inventory_root(c.new,acq.RECOVERY)/acq.PERMISSION_AUDIT/file
    artifact.write_bytes(artifact.read_bytes()+b' ')
    with pytest.raises(InputError,match='BOOTSTRAP_PRIOR_FAILURE'):
        acq.permission_history(c.new,c.p,m['predecessor'])
    assert not acq.field.fence_path(c.p,acq.PERMISSION).exists()


def test_correct_existing_wait_candidate(permission_recovery,monkeypatch,capsys):
    acq,c,m,boot,policy,args,record,sample,calls,_ = permission_recovery
    w = acq.wait
    monkeypatch.setattr(acq,'master_preflight',lambda m: dict(scope='master_only'))
    acq.submit(*args)
    (boot/'logs'/(m['token']+'.out')).write_bytes(raw_loader_marker(m,record['node_probe']['loader_probe'])+
                                                  b'NODE134_BOOTSTRAP_V2 '+canonical(record)+b'\n')
    acq.collect(boot,c.p,policy,m,sample)
    immutable = {p:p.read_bytes() for base in (boot,c.new) for p in base.rglob('*') if p.is_file()}
    for leg in ('script',w.v2.LEG,*acq.field.BOOTSTRAP_LEGS):
        fence = acq.field.fence_path(c.p,leg)
        immutable[fence] = fence.read_bytes()
    seed = dict(c.seed,schema_version=1,host='node134',cluster_root='/opt/sge',preload=None)
    monkeypatch.setattr(acq.f,'load',lambda path,direct:(c.p,seed,c.tokens))
    pins_file = boot/'bootstrap-pins.candidate.json'
    for key,value in dict(FIELD_ROOT=c.prior,NODE_SOURCE=m['source_root'],FIELD_BOOTSTRAP_PINS=pins_file,
                          FIELD_BOOTSTRAP_PINS_SHA256=sha256(pins_file.read_bytes())).items():
        monkeypatch.setenv(key,str(value))
    def run(*argv):
        monkeypatch.setattr(sys,'argv',['direct_wait.py',*argv])
        w.main()
    calls.clear()
    run('candidate')
    original = c.new/w.CANDIDATE
    expected = original.read_bytes()
    policy = loads(expected)
    assert policy['fixed_environment']['SGE_O_WORKDIR'] == policy['fixed_environment']['SGE_CWD_PATH'] == policy['cwd']
    # Install the bytes produced by the old generator in this synthetic fixture.
    policy['fixed_environment']['SGE_CWD_PATH'] = c.policy['cwd']
    original.write_bytes(canonical(policy))
    digest = sha256(original.read_bytes())
    target = c.new/w.f.WAIT_CORRECTED_POLICY
    receipt = c.new/w.CORRECTION
    fence = acq.field.fence_path(c.p,w.LEG)
    def correct(pin=digest):
        run('correct-candidate','--original-sha256',pin)
    monkeypatch.setenv('FIELD_POLICY_SHA256',digest)
    with pytest.raises(InputError,match='WAIT_FIXED_ENV_CHANGED'):
        run('plan')
    with pytest.raises(InputError,match='WAIT_ORIGINAL_DIGEST'):
        correct('0'*64)
    fence.write_bytes(b'existing dispatch')
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        correct()
    assert fence.read_bytes() == b'existing dispatch'
    fence.unlink()
    unrelated = canonical(dict(policy,arch='different'))
    original.write_bytes(unrelated)
    with pytest.raises(InputError,match='WAIT_ORIGINAL_CANDIDATE'):
        correct(sha256(unrelated))
    original.write_bytes(canonical(policy))
    immutable[original] = original.read_bytes()
    assert not target.exists() and not receipt.exists()
    save = acq.f.save
    def interrupt(path,data):
        if path == target:
            raise OSError('interrupted before corrected file')
        save(path,data)
    with monkeypatch.context() as patch:
        patch.setattr(acq.f,'save',interrupt)
        with pytest.raises(OSError,match='interrupted'):
            correct()
    archived = receipt.read_bytes()
    assert loads(archived)['original_sha256'] == digest and not target.exists()
    correct()
    correct()
    assert receipt.read_bytes() == archived and target.read_bytes() == expected
    with pytest.raises(InputError,match='FIELD_PAIR_SCOPE'):
        run('plan')
    entry = c.new/'build-cwd-corrected/ai-chem-handoff'
    entry.parent.mkdir()
    entry.write_bytes((c.new/'build/ai-chem-handoff').read_bytes())
    monkeypatch.setenv('FIELD_POLICY',str(target))
    monkeypatch.setenv('FIELD_POLICY_SHA256',sha256(expected))
    with pytest.raises(InputError,match='FIELD_ENTRY_PATH'):
        run('plan')
    monkeypatch.setenv('FIELD_ENTRY',str(entry))
    run('plan')
    plan = capsys.readouterr().out
    assert str(entry) in plan and str(target) in plan and 'Operator token: '+c.next_token in plan
    assert not calls and not fence.exists()
    assert all(p.read_bytes()==v for p,v in {**immutable,**c.immutable}.items())
    receipt.write_bytes(b'{}')
    with pytest.raises(InputError,match='WAIT_CORRECTION_CHANGED'):
        run('plan')
