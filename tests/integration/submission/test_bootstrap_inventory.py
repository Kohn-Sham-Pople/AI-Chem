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
