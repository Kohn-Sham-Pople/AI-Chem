"""Synthetic direct-entry evidence only."""
import ast
from pathlib import Path

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from test_direct_wait import history, wait
from test_field_diagnostic import diag, site, outcome, summary


def test_reconcile_rejected_wait_and_preserve_all_evidence(history, wait, monkeypatch):
    import direct_env as d
    c = history
    wait.submit(c.prior,c.new,c.p,c.seed,c.tokens,c.next_policy,c.next_token,c.token,c.next_token)
    job = (c.new/(wait.LEG+'.id')).read_text()
    fence = wait.field.fence_path(c.p,wait.LEG)
    for name,value in dict(JOB=job,TOKEN=c.next_token,FENCE=sha256(fence.read_bytes())).items():
        monkeypatch.setattr(d,name,value)
    logs = c.new/'logs'
    record = canonical(dict(check='REJECTED',issue='BOUNDARY_ENV_CHANGED',dispatch_allowed=False,scientific_gate='PENDING'))
    (logs/(c.next_token+'.measurement')).write_bytes(record)
    (logs/(c.next_token+'.out')).write_bytes(b'')
    missing = outcome(code=1,stderr=('Following jobs do not exist: '+job+'\n').encode())
    def runner(self,spec,deadline=None):
        if spec.kind == 'qacct':
            return outcome(summary(job,c.owner,c.next_token,0))
        assert spec.kind == 'qstat'
        return outcome(c.listing) if '-xml' in spec.argv else missing
    monkeypatch.setattr(wait.v2.BoundedRunner,'_run',runner)
    with pytest.raises(InputError,match='WAIT_COLLECTION_REJECTED'):
        wait.collect(c.new,c.p,c.next_policy,c.next_token,{})
    audit, = c.new.glob('collection-*')
    immutable = {p:p.read_bytes() for p in [*c.new.rglob('*'),fence] if p.is_file()}
    state = d.prior_failure(c.new,c.p,c.next_policy,audit)
    assert state['measurement_sha256'] == sha256(record)
    dest = c.new.with_name('env-acquisition')
    dest.mkdir()
    d.boot.fresh_terminal(dest,c.p,job,c.next_token)
    missing = outcome(code=1,stderr=b'timeout')
    with pytest.raises(InputError):
        d.boot.fresh_terminal(dest,c.p,job,c.next_token)
    assert all(p.read_bytes()==raw for p,raw in immutable.items())
    assert not d.field.fence_path(c.p,d.LEG).exists()
    (logs/(c.next_token+'.exit.json')).write_bytes(b'{}')
    with pytest.raises(InputError,match='ENV_PRIOR_MEASUREMENT'):
        d.prior_failure(c.new,c.p,c.next_policy,audit)


def test_overlay_changes_only_reviewed_code_without_new_imports(wait):
    import direct_env as d
    repo = d.f.TOOLS.parents[1]
    # Import fingerprints from c69e419's loader-v2 deployment. This also covers
    # imports inside functions and requires no Git history on the offline HPC.
    baseline = {
        'ai_chem_input/submission/boundary.py': '77557aaa9948d8041c49fa3f20baa04bf69186e4be4fc0363defdd89f84083f7',
        'ai_chem_input/submission/handoff.py': '63925b074de873362691ddbc484176157c4fc753a9455887d3bbf55abc9b01f2',
    }
    for name,digest in d.PATCH.items():
        raw = (repo/'src'/name).read_bytes()
        assert sha256(raw) == digest
        imports = sorted(ast.dump(node) for node in ast.walk(ast.parse(raw)) if isinstance(node,(ast.Import,ast.ImportFrom)))
        assert sha256(canonical(imports)) == baseline[name]


def test_archive_pair_rejects_identity_conflicts_and_hides_values(wait,tmp_path):
    import direct_env as d
    cfg = dict(job_id='39368',job_name='test',pe_hostfile='/spool/39368.1/pe_hostfile',host='node134',
               host_slots='32',pe='mpi_32',queue='all.q')
    path = tmp_path/'environ'
    path.write_bytes(b'JOB_ID=39368\0JOB_NAME=test\0PE_HOSTFILE=/spool/39368.1/pe_hostfile\0NSLOTS=32\0'
                     b'PE=mpi_32\0QUEUE=all.q\0PRIVATE=undisclosed\0')
    policy = dict(fixed_environment={'PRIVATE':'also-undisclosed'})
    out = d.archived_environment(path,'39368',cfg,policy)
    assert 'undisclosed' not in str(out) and set(out['diff']['changed']) == {'PRIVATE'}
    with pytest.raises(InputError,match='ENV_ARCHIVE_ID'):
        d.archived_environment(path,'39676',cfg,policy)


def test_diagnostic_spec_and_collection(history,wait,monkeypatch):
    import direct_env as d
    c = history
    root = c.new.with_name('handoff-node134-direct-env-v1')
    root.mkdir()
    for sub in ('build','logs'):
        (root/sub).mkdir()
    token, job = '9'*32,'40000'
    policy = dict(c.next_policy,log_dir=str(root/'logs'))
    raw = canonical(policy)
    (root/'diagnostic-policy.json').write_bytes(raw)
    entry = root/'build/ai-chem-env-only'
    entry.write_bytes(b'synthetic diagnostic')
    (root/'build.json').write_bytes(canonical(dict(policy_sha256=sha256(raw),entry_sha256=sha256(entry.read_bytes()))))
    spec = d.f.spec_for(c.p,policy,d.LEG,token)
    assert spec.cwd == c.next_policy['cwd']
    assert spec.argv[-6:] == (str(entry),sha256(entry.read_bytes()),str(root/'diagnostic-policy.json'),
                              sha256(raw),token,policy['manifest_sha256'])
    assert spec.argv[3:7] == ('-b','y','-shell','n') and 'h_rt=00:05:00' in spec.argv
    def runner(self, this, deadline=None):
        if this.kind == 'qacct':
            return outcome(summary(job,c.owner,token,0))
        assert this.kind == 'qstat'
        return outcome(c.listing) if '-xml' in this.argv else outcome(code=1,stderr=b'Following jobs do not exist: 40000\n')
    monkeypatch.setattr(wait.v2.BoundedRunner,'_run',runner)
    diff = dict(missing={'SCRIPT_ONLY':None},unexpected={'DIRECT_ONLY':None},changed={},expected_count=1,observed_count=1)
    record = dict(job_id=job,host='node134',token=token,entry_sha256=spec.argv[-5],policy_sha256=spec.argv[-3],
                  manifest_sha256=spec.argv[-1],scientific_gate='PENDING',dispatch_allowed=False,
                  fixed_environment_diff=diff,allocation_sha256=['e'*64]*3,check='REJECTED',issue='BOUNDARY_ENV_CHANGED')
    measurement = root/'logs'/(token+'.measurement')
    measurement.write_bytes(canonical(record))
    d.collect(root,c.p,token,job,'f'*64,spec,{'SCRIPT_ONLY':'hidden'})
    saved, = root.glob('collection-*/result.json')
    assert loads(saved.read_bytes())['fixed_environment_diff'] == diff
    diff['observed_count'] = 0
    measurement.write_bytes(canonical(record))
    with pytest.raises(InputError,match='ENV_DIAGNOSTIC_INCOMPLETE'):
        d.collect(root,c.p,token,job,'f'*64,spec,{'SCRIPT_ONLY':'hidden'})
    assert len(list(root.glob('collection-*/result.json'))) == 1
    assert all(p.read_bytes()==v for p,v in c.immutable.items())


def test_successor_reuses_external_pins_and_rejects_changed_source(wait,tmp_path,monkeypatch):
    import direct_env as d
    from bootstrap import inventory
    monkeypatch.setattr(inventory,'verify_owners',lambda target: None)  # synthetic tree below writable /tmp
    old = tmp_path/'original/src'
    for name in (*d.PATCH,'ai_chem_input/submission/field.py'):
        path = old/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(('old '+name).encode())
    files = inventory.source_pins(old)
    monkeypatch.setattr(d.boot,'RECOVERY_SOURCE_DIGEST',sha256(canonical(files)))
    monkeypatch.setattr(d,'checked',lambda policy,schema:policy)
    pins = [dict(path='/external/'+str(i),sha256='e'*64) for i in range(185)]
    original = dict(source_root=str(old),fixed_environment={'PRIVATE':'preserved'},log_dir='old',
                    bootstrap_files=pins+[dict(path=str(old/k),sha256=v) for k,v in files.items()])
    stage, root = tmp_path/'stage', tmp_path/'successor'
    stage.mkdir()
    policy = d.successor(root,original,dict(source_files=files),stage)
    stage.rename(root)
    assert policy == d.successor(root,original,dict(source_files=files))
    assert policy['fixed_environment'] == original['fixed_environment'] and policy['bootstrap_files'][-185:] == pins
    assert inventory.source_pins(root/'src') == dict(files,**d.PATCH)
    (root/'src/ai_chem_input/submission/handoff.py').write_bytes(b'changed')
    with pytest.raises(InputError,match='ENV_SOURCE_CHANGED'):
        d.successor(root,original,dict(source_files=files))
    assert inventory.source_pins(old) == files
