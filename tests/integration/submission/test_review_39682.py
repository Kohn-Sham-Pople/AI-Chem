"""Private-archive replay with synthetic observations and test-only trust anchors."""
import os
from types import SimpleNamespace

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from test_direct_wait import history, wait
from test_field_diagnostic import diag, site, outcome, sample_output, summary


def test_replay_preserves_mismatch_and_rejects_changed_evidence(history,wait,monkeypatch):
    import review_39682 as rev
    c = history
    ref, ordinary, _ = wait.history(c.prior,c.p,c.seed,c.tokens)
    base = c.new.parent
    root = base/'handoff-node134-direct-wait-after-39677'
    root.mkdir()
    for name in ('build','logs','src'):
        (root/name).mkdir()
    monkeypatch.setenv('NODE_SOURCE',str(root/'src'))
    wait.f.save(root/'extra',canonical([{'path':'/synthetic/lib','sha256':'a'*64}]))
    monkeypatch.setenv('FIELD_BOOTSTRAP_PINS',str(root/'extra'))
    raw_ref = canonical(ref)
    policy = wait.f.candidate_policy(dict(c.next_policy,schema_version=1,host='node134',cluster_root='/opt/sge',
            preload=None,log_dir=str(root/'logs'),reference_review_sha256=sha256(raw_ref)),ordinary)
    token, manifest = '9'*32, policy['manifest_sha256']
    binding = canonical(dict(recovery_token=token,manifest_sha256=manifest,policy_sha256=sha256(canonical(policy)),
                             bootstrap={'job':'39669'},diagnostic={'job':'39677'}))
    build = dict(entry_sha256=sha256(b'synthetic entry'),policy_sha256=sha256(canonical(policy)))
    leg = rev.LEG
    for name,raw in [('token',token.encode()),('reference.json',raw_ref),('transition.json',binding),
                     ('build/ai-chem-handoff',b'synthetic entry'),('build.json',canonical(build)),
                     ('recovery-policy.json',canonical(policy)),(leg+'.id',b'39682'),
                     (leg+'.qsub.stdout',b'39682\n'),(leg+'.qsub.stderr',b'')]:
        wait.f.save(root/name,raw)
    spec = wait.f.spec_for(c.p,policy,leg,token)
    args = spec.argv[-5:]
    fence = canonical(dict(argv=spec.argv,token=token,root=str(root),command_digest=wait.v2.command_digest(spec),
            site_sha256=ref['site_sha256'],transition_sha256=sha256(binding),
            rqs_sha256=c.p['scheduler_rqs_evidence']['sha256'],dialect_sha256=c.p['dialect_evidence']['sha256']))
    wait.f.save(wait.field.fence_path(c.p,leg),fence)
    frame = SimpleNamespace(**vars(c))
    frame.root,frame.token,frame.policy = root,token,policy
    data = sample_output(wait.v2,frame,'39682')['OBSERVER']
    r = loads(data.split(b'\t')[-1])['measurement']
    cfg = [s for s in wait.f.decode(r['config']).decode().splitlines() if not s.startswith(('script_file=','njob_args='))]
    cfg.extend(['script_file='+spec.argv[-6],'njob_args=5'])
    cfg.extend('job_arg'+str(i)+'='+v for i,v in enumerate(args,1))
    r.update(config=wait.f.b64(('\n'.join(cfg)+'\n').encode()),argv=wait.f.b64(b'/bin/bash\0./run.sh\0'),
             zero='./run.sh',first_command='explicit_payload_v3',signals=['SigBlk: 0','SigIgn: 4000','SigCgt: 0'])
    env = wait.f.observed_environment(r)
    env.update(BASH_ENV=policy['cwd']+'/provenance/observe_field.sh',AI_CHEM_FIELD_PY=policy['python']['path'],
               JOB_SCRIPT=spec.argv[-6], PRIVATE_AUTH='never-publish-this-value')
    r['environment'] = wait.f.b64(b''.join(os.fsencode(k+'='+v)+b'\0' for k,v in env.items()))
    ident = dict(job='39682',token=token,entry_sha256=args[0],policy_sha256=args[2],manifest_sha256=manifest)
    alloc = [sha256(wait.f.decode(r[k])) for k in ('config','pe_hostfile','machines')]
    m = canonical(dict(mode=wait.field.WAIT_MODE,check='MEASURED',dispatch_allowed=False,scientific_gate='PENDING',
                  host='node134',job_id='39682',allocation_sha256=alloc,**ident))
    logs = root/'logs'
    wait.f.save(logs/(token+'.measurement'),m)
    wait.f.save(logs/(token+'.exit.json'),canonical(dict(ident,schema_version=3,rehearsal=wait.field.WAIT_MODE,
            kind='exited',wait_status=73<<8,value=73,supervisor_pid=303277,child_pid=303280,
            measurement_sha256=sha256(m),allocation_sha256=alloc)))
    sample = dict(job='39682',token=token,manifest=manifest,pid=303280,ppid=303277,operand='./run.sh',
        job_script_present='x',job_script=env['JOB_SCRIPT'],bash_version='4.1.2',measurement=r,
        startup=['303280','39682',token,manifest,'/bin/bash','x',env['JOB_SCRIPT'],'NO_MATCH'])
    wait.f.save(logs/(token+'.out'),b'FIELD_WAIT_V3 '+canonical(sample)+b'\n')
    monkeypatch.setattr(wait.v2.BoundedRunner,'_run',lambda *args:outcome(summary('39682',c.owner,token,0)))
    with pytest.raises(InputError,match='WAIT_COLLECTION_REJECTED'):
        wait.collect(root,c.p,policy,token,ordinary,leg=leg)
    next(root.glob('collection-*')).rename(root/rev.AUDIT)
    audit = root/rev.AUDIT
    monkeypatch.setattr(rev,'FENCE',sha256(fence))
    monkeypatch.setattr(rev,'PINS',{k:sha256((audit/k).read_bytes()) for k in rev.PINS})
    monkeypatch.setattr(wait.v2.BoundedRunner,'_run',lambda *args:pytest.fail('scheduler call'))
    snapshot = {p:p.read_bytes() for p in base.rglob('*') if p.is_file()}
    result = rev.replay(base,c.p)
    rows = result['dimensions']
    assert len(rows) == 20 and sum(row['equal'] for row in rows.values()) == 12
    assert rows['signals']['changes']['15']['direct']['disposition'] == 'ignored'
    assert rows['path']['classification'] == rev.ALLOC
    assert rows['environment']['changed_keys']['PRIVATE_AUTH']['classification'] == rev.UNKNOWN
    assert 'never-publish-this-value' not in str(result)
    assert result['ordinary_termination']['independent_exit'] is None and result['ordinary_termination']['shell_exit'] == 73
    assert result['direct_evidence'] == dict(measurement='MEASURED',payload='VERIFIED',issues=['WAIT_ACCOUNTING_DISAGREEMENT'])
    assert result['supervisor_final_os_exit'] is None and result['termination'] == 'ACCOUNTING_DISAGREEMENT'
    assert not result['dispatch_allowed'] and result['scientific_gate'] == 'PENDING'
    assert snapshot == {p:p.read_bytes() for p in base.rglob('*') if p.is_file()}
    (audit/'exit.json').write_bytes(b'{}')
    with pytest.raises(InputError,match='REVIEW_PIN_CHANGED'):
        rev.replay(base,c.p)


def test_fd_and_path_semantics(wait):
    import review_39682 as rev
    contexts = [dict(output='/old/log',tmp='/tmp/old'),dict(output='/new/log',tmp='/tmp/new')]
    def logs(target,inode):
        return {k:dict(target='/dev/null' if k=='0' else target, inode=inode if k!='0' else 3,
                    device=1,mode=0o100600,info='pos:\t17\nflags:\t01\n') for k in '012'}
    a,b = logs('/old/log',1),logs('/new/log',2)
    assert rev.descriptor_fields(a,b,contexts)['1']['classification'] == rev.ALLOC
    b['2']['info'] = 'pos:\t17\nflags:\t02001\n'
    b['2']['inode'] = 4
    fds = rev.descriptor_fields(a,b,contexts)
    assert fds['2']['direct']['append'] and fds['2']['classification'] == rev.MATERIAL
    assert fds['stdout_stderr_same_inode']['classification'] == rev.MATERIAL
    assert rev.path_review('/tmp/old::/bin','/tmp/new:/bin',contexts)['classification'] == rev.UNKNOWN


def test_spool_identity_and_message_limits(wait,tmp_path):
    import review_39682 as rev
    spool = tmp_path/'39682.1'
    spool.mkdir()
    (spool/'config').write_bytes(b'job_id=39682\n')
    (spool/'trace').write_text('wait child 303277\n')
    messages = tmp_path/'messages'
    messages.write_text('other job 1396821\n39682.1 shepherd stopped\n')
    report = rev.scheduler_records(spool,[messages],sha256((spool/'config').read_bytes()))
    assert report['job_files']['trace']['matching_lines'] == 1
    assert report['job_files']['usage']['status'] == 'FileNotFoundError'
    assert report['messages'][0]['excerpts'][0]['line'] == 2
    report = rev.scheduler_records(spool,[messages],'0'*64)
    assert report['job_files'] == {} and report['spool_identity'] == 'REVIEW_PIN_CHANGED'
