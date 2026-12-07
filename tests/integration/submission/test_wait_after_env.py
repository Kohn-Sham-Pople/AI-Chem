"""Fenced synthetic qmaster, accounting and private files. Never execute a job."""
import os
import sys

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from test_direct_wait import history, wait
from test_field_diagnostic import diag, site, summary, outcome


@pytest.fixture
def recovery(history,wait,monkeypatch):
    import wait_after_env as r
    c = history
    d = r.diagnostic
    env = c.new.with_name('handoff-node134-direct-env-v1')
    root = c.new.with_name('handoff-node134-direct-wait-after-39677')
    env.mkdir()
    (env/'logs').mkdir()
    (env/'build').mkdir()
    ref, sample, old = wait.history(c.prior,c.p,c.seed,c.tokens)
    prior = {'job':'39676','fence_sha256':d.FENCE}
    m = dict(token='3'*32,predecessor={'token':'1'*32},permission_failure={'token':'2'*32})
    fixed = {'SITE_'+str(i):str(i) for i in range(31)}
    fixed.update(SHELL='/bin/bash',SGE_O_WORKDIR=str(c.new/'bundle'),SGE_CWD_PATH=str(c.new/'bundle'))
    bash = dict(path='/bin/bash',sha256='b'*64)
    m.update(node={'shell':bash},source_files={})
    acquisition = d.boot.inventory_root(c.new,r.field.PERMISSION_LEG)
    acquisition.mkdir()
    r.f.save(acquisition/'verified.json',canonical({'synthetic':True}))
    r.f.save(r.field.fence_path(c.p,r.field.PERMISSION_LEG),canonical({'job':'39669'}))
    policy = dict(c.next_policy,fixed_environment=fixed,shell=bash,executables=dict(c.next_policy['executables'],shell=bash),
                  log_dir=str(env/'logs'),source_root=str(env/'src'),reference_review_sha256=sha256(canonical(ref)))
    mono = '4'*32
    for name,data in [('diagnostic-policy.json',canonical(policy)),('reference.json',canonical(ref)),
                      ('prior.json',canonical(prior)),('token',mono.encode()),('build/ai-chem-env-only',b'synthetic entry')]:
        r.f.save(env/name,data)
    r.f.save(env/'build.json',canonical(dict(policy_sha256=sha256(canonical(policy)),entry_sha256=sha256(b'synthetic entry'))))
    spec = r.f.spec_for(c.p,policy,d.LEG,mono)
    fence = r.field.fence_path(c.p,d.LEG)
    intent = dict(token=mono,root=str(env),argv=spec.argv,command_digest=r.command_digest(spec),
                  site_sha256=os.environ['FIELD_SITE_SHA256'],rqs_sha256=c.p['scheduler_rqs_evidence']['sha256'],
                  dialect_sha256=c.p['dialect_evidence']['sha256'],prior=prior,plan_sha256=r.command_digest(spec))
    r.f.save(fence,canonical(intent))
    monkeypatch.setattr(r,'FENCE',sha256(fence.read_bytes()))
    for suffix,data in [('.id',b'39677'),('.qsub.stdout',b'39677\n'),('.qsub.stderr',b'')]:
        r.f.save(env/(d.LEG+suffix),data)
    record = dict(job_id=r.JOB,token=mono,host='node134',entry_sha256=spec.argv[-5],policy_sha256=spec.argv[-3],
                  manifest_sha256=spec.argv[-1],check='REJECTED',issue='BOUNDARY_ENV_CHANGED',dispatch_allowed=False,
                  scientific_gate='PENDING',fixed_environment_diff=r.DIFF,allocation_sha256=['5'*64]*3)
    raw = canonical(record)
    r.f.save(env/'logs'/(mono+'.measurement'),raw)
    monkeypatch.setattr(r,'MEASUREMENT',sha256(raw))
    ids = {'39612':c.tokens['script'],'39639':old,'39657':'1'*32,'39663':'2'*32,'39669':'3'*32,'39676':d.TOKEN,'39677':mono}
    calls = []
    unavailable = set()
    def runner(self,cmd,deadline=None):
        calls.append((cmd.kind,cmd.argv))
        job = cmd.argv[-1]
        if cmd.kind == 'qacct':
            return outcome(code=1) if job in unavailable else outcome(summary(job,c.owner,ids[job],0))
        if cmd.kind == 'qsub':
            assert r.field.fence_path(c.p,r.LEG).exists()
            return outcome(b'40123\n')
        assert cmd.kind == 'qstat'
        return outcome(c.listing) if '-xml' in cmd.argv else outcome(code=1,stderr=('Following jobs do not exist: '+job+'\n').encode())
    monkeypatch.setattr(wait.v2.BoundedRunner,'_run',runner)
    d.collect(env,c.p,mono,r.JOB,r.FENCE,spec,fixed)
    next(env.glob('collection-*')).rename(env/r.AUDIT)
    monkeypatch.setattr(d,'verified_history',lambda *args:(ref,sample,old,c.next_policy,prior,m))
    monkeypatch.setattr(d,'successor',lambda *args:policy)
    monkeypatch.setenv('FIELD_ROOT',str(c.prior))
    monkeypatch.setattr(r.f,'load',lambda *args:(c.p,c.seed,c.tokens))
    def fake_build(stage,policy,*,wait_transition):
        (stage/'build').mkdir()
        r.f.save(stage/'build/ai-chem-handoff',b'synthetic wait entry')
        r.f.save(stage/'build.json',canonical(dict(entry_sha256=sha256(b'synthetic wait entry'),
                 policy_sha256=sha256(canonical(policy)),transition_sha256=wait_transition)))
    monkeypatch.setattr(d,'build',fake_build)
    def run(*args):
        monkeypatch.setattr(sys,'argv',['wait_after_env.py',*args])
        r.main()
    return r,c,root,env,policy,prior,mono,run,calls,unavailable


def test_successor_plan_admission_and_isolation(recovery,capsys):
    r,c,root,env,original,prior,mono,run,calls,unavailable = recovery
    immutable = {p:p.read_bytes() for parent in (env,c.new) for p in parent.rglob('*') if p.is_file()}
    old_fence = r.field.fence_path(c.p,r.diagnostic.LEG)
    immutable[old_fence] = old_fence.read_bytes()
    run('prepare')
    with pytest.raises(InputError,match='WAIT_RECOVERY_ALREADY_PREPARED'):
        run('prepare')
    token = (root/'token').read_text()
    assert token not in {mono,r.diagnostic.TOKEN,*c.tokens.values(),c.token,'1'*32,'2'*32,'3'*32}
    corrected = loads((root/'recovery-policy.json').read_bytes())
    assert corrected == dict(original,log_dir=str(root/'logs'),
                             fixed_environment=dict(original['fixed_environment'],SHELL='/bin/csh'))
    assert corrected['shell'] == original['shell'] == corrected['executables']['shell']
    binding = loads((root/'transition.json').read_bytes())
    assert binding['recovery_token'] == token and binding['consumed_wait_token'] == r.diagnostic.TOKEN
    assert binding['diagnostic']['measurement_sha256'] == r.MEASUREMENT
    assert binding['bootstrap']['job'] == '39669' and binding['bootstrap']['external_count'] == 185
    calls.clear()
    run('plan')
    confirmation = capsys.readouterr().out.split('Recovery plan SHA256: ')[-1].strip()
    jobs = ['39612','39639','39657','39663','39669','39676','39677']
    assert [argv[-1] for k,argv in calls if k=='qacct'] == jobs and all(k!='qsub' for k,_ in calls)
    fence = r.field.fence_path(c.p,r.LEG)
    assert not fence.exists()
    with pytest.raises(InputError,match='FIELD_OPERATOR_CONFIRMATION'):
        run('submit','--confirm-plan',mono)
    for job in jobs[-2:]:
        unavailable.add(job)
        with pytest.raises(InputError,match='FIELD_ACCOUNTING_PENDING'):
            run('submit','--confirm-plan',confirmation)
        assert not fence.exists()
        unavailable.remove(job)
    calls.clear()
    run('submit','--confirm-plan',confirmation)
    assert [argv[-1] for k,argv in calls if k=='qacct'] == jobs
    argv, = [argv for k,argv in calls if k=='qsub']
    assert argv[-2:] == (token,corrected['manifest_sha256']) and argv[3:7] == ('-b','y','-shell','n')
    assert all(not v.startswith('SHELL=') for v in argv[argv.index('-v')+1].split(','))
    assert loads(fence.read_bytes())['admission']['S_requested'] == 32
    with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
        run('submit','--confirm-plan',confirmation)
    assert all(p.read_bytes()==data for p,data in {**immutable,**c.immutable}.items())


@pytest.mark.parametrize('fault,code', [('fence','WAIT_RECOVERY_DIAGNOSTIC_FENCE'),('measurement','WAIT_RECOVERY_MEASUREMENT'),
    ('extra_diff','WAIT_RECOVERY_OBSERVATION'),('result','WAIT_RECOVERY_COLLECTION'),('token','WAIT_RECOVERY_TOKEN'),
    ('policy','WAIT_RECOVERY_DEPLOYMENT')])
def test_reject_modified_transition(recovery,monkeypatch,fault,code):
    r,c,root,env,policy,prior,token,run,_,_ = recovery
    audit = env/r.AUDIT
    if fault == 'fence':
        r.field.fence_path(c.p,r.diagnostic.LEG).write_bytes(b'{}')
    elif fault == 'result':
        (audit/'result.json').write_bytes(b'{}')
    elif fault == 'measurement':
        (audit/'measurement').write_bytes(b'{}')
    elif fault == 'extra_diff':
        data = loads((audit/'measurement').read_bytes())
        data['fixed_environment_diff']['missing']['OTHER'] = None
        raw = canonical(data)
        for path in (audit/'measurement',env/'logs'/(token+'.measurement')): path.write_bytes(raw)
        monkeypatch.setattr(r,'MEASUREMENT',sha256(raw))
    else:
        run('prepare')
        if fault == 'token':
            (root/'token').write_text(r.diagnostic.TOKEN)
        else:
            path = root/'recovery-policy.json'
            changed = loads(path.read_bytes())
            changed['fixed_environment']['SITE_0'] = 'unreviewed'
            path.write_bytes(canonical(changed))
    with pytest.raises(InputError,match=code):
        run('plan' if root.exists() else 'prepare')
    assert not r.field.fence_path(c.p,r.LEG).exists()
