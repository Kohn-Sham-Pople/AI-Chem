"""Synthetic evidence only. Bash and waitpid run locally; SGE responses are in memory."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from test_field_diagnostic import diag, site, outcome, sample_output, submit as submit_v2, summary


@pytest.fixture
def wait(diag):
    import direct_wait
    return direct_wait


@pytest.fixture(scope='module')
def native(tmp_path_factory):
    cc = shutil.which('cc')
    if not cc:
        pytest.skip('C compiler required for native waitpid tests')
    exe = tmp_path_factory.mktemp('native')/'sample'
    subprocess.run([cc,'-std=c99','-Wall','-Wextra','-Werror','-Itools/boundary',
                    'tests/native/wait_sample.c','-o',exe],check=True)
    return exe


@pytest.mark.parametrize('operand,kind,value', [('exit 0','exited',0), ('exit 73','exited',73),
    ('kill -TERM $$','signaled',15), ('noexec','supervisor_failure',-1)])
def test_native_wait_and_exclusive_publication(native,tmp_path,operand,kind,value):
    argv = [native,tmp_path,'token',operand]
    subprocess.run(argv,check=True)
    complete, = tmp_path.iterdir()
    assert complete.name == 'token.exit.json'
    text = complete.read_text()
    k, word, v = text.split()
    assert (k,int(v)) == (kind,value)
    if k == 'exited':
        assert os.WIFEXITED(int(word)) and os.WEXITSTATUS(int(word)) == value
    elif k == 'signaled':
        assert os.WIFSIGNALED(int(word)) and os.WTERMSIG(int(word)) == value
    assert subprocess.run(argv).returncode == 1 and complete.read_text() == text


def test_native_crash_and_atomic_race(native,tmp_path):
    assert subprocess.run([native,tmp_path,'lost','exit 9']).returncode == 9
    assert list(tmp_path.iterdir()) == []
    jobs = [subprocess.Popen([native,tmp_path,'race','exit 73']) for _ in range(4)]
    assert sorted(p.wait() for p in jobs) == [0,1,1,1]
    assert (tmp_path/'race.exit.json').read_text() == 'exited 18688 73'


@pytest.mark.parametrize('operand,decision',[('/bin/bash','NO_MATCH'),('/spool/123','MATCH')])
def test_startup_timing_replay(wait,operand,decision):
    # The CentOS 4.1.2 reproduction and modern behavior share one payload operand.
    sample = dict(pid=11,operand='/spool/123',startup=['11','123','t','m',operand,'x','/spool/123',decision])
    assert wait.startup_record(sample,'123','t','m')['condition'] == decision
    sample['startup'][0] = '12'
    with pytest.raises(InputError,match='WAIT_STARTUP_IDENTITY'):
        wait.startup_record(sample,'123','t','m')


@pytest.mark.parametrize('fault', ['none','pe_only','observer_failed'])
def test_local_bash_hook_and_payload(wait,tmp_path,fault):
    root = tmp_path/'direct'
    wait.setup(root,dict(synthetic=True))
    bundle = root/'bundle'
    backend = bundle/'provenance/observe_field.py'
    backend.write_text('import os, sys\ndef main():\n    assert os.getppid() == int(sys.argv[1])\n'
                       '    print(\'FIELD_V1 {"synthetic": true}\')\n' if fault != 'observer_failed'
                       else 'def main():\n    raise ValueError("node measurement failed")\n')
    env = dict(PATH='/bin:/usr/bin',BASH_ENV=str(bundle/'provenance/observe_field.sh'),
               JOB_ID='123',AI_CHEM_RUN_TOKEN='d'*32,AI_CHEM_MANIFEST_SHA256='a'*64,
               JOB_SCRIPT='./run.sh',AI_CHEM_FIELD_PY=str(Path(sys.executable).resolve()))
    if 'LD_LIBRARY_PATH' in os.environ:
        env['LD_LIBRARY_PATH'] = os.environ['LD_LIBRARY_PATH']
    argv = ['/bin/bash','-c',':'] if fault == 'pe_only' else ['/bin/bash','./run.sh']
    out = subprocess.run(argv,env=env,cwd=bundle,capture_output=True,timeout=10)
    if fault == 'none':
        assert out.returncode == 73 and not out.stderr
        sample = loads(out.stdout.split(b' ',1)[1])
        record = wait.startup_record(sample,'123','d'*32,'a'*64)
        assert record['job_script'] == sample['job_script'] == './run.sh'
        assert sample['operand'] == './run.sh' and sample['ppid'] == os.getpid()
    else:
        assert out.returncode == (0 if fault == 'pe_only' else 74)
        assert not out.stdout


@pytest.fixture
def history(wait,diag,site,monkeypatch):
    c = site
    old = c.prior.with_name('handoff-node134-script-diagnostic-v2')
    c.root.rename(old)
    c.root = old
    c.policy,c.token = diag.deployment(old,c.seed,c.tokens)
    inner = diag.BoundedRunner._run
    def run(self,spec,deadline=None):
        if spec.kind == 'qstat' and spec.argv[-2:] == ('-j','39639'):
            return c.second_detail
        result = inner(self,spec,deadline)
        if spec.kind == 'qsub':
            return outcome(b'39639\n')
        return result
    monkeypatch.setattr(diag.BoundedRunner,'_run',run)
    c.second_detail = outcome(code=1,stderr=b'Following jobs do not exist: 39639\n')
    c.exit_status = 0
    submit_v2(diag,c)
    data = sample_output(diag,c,'39639')
    shell = data['SHELL'].split(b'\t')
    shell[-4:] = [b'MATCH',b'MATCH',b'MATCH',b'NO_MATCH\n']
    data['SHELL'] = b'\t'.join(shell)
    parts = data['OBSERVER'].split(b'\t')
    sample = loads(parts[-1])
    r = sample['measurement']
    env = diag.rehearsal.decode(r['environment']) + (
        'JOB_SCRIPT='+r['zero']+'\0BASH_ENV='+c.policy['cwd']+'/provenance/observe_field.sh\0AI_CHEM_FIELD_PY='+
        c.policy['python']['path']+'\0ARC=lx24-amd64\0SGE_O_WORKDIR='+r['cwd']+'\0SGE_CWD_PATH='+r['cwd']+'\0').encode()
    r['environment'] = diag.rehearsal.b64(env)
    data['OBSERVER'] = b'\t'.join(parts[:-1]+[canonical(sample)])+b'\n'
    (old/'logs'/(c.token+'.out')).write_bytes(b''.join(data.values()))
    with pytest.raises(InputError,match='DIAG_COLLECTION_REJECTED'):
        diag.collect(old,c.p,c.policy,c.token)
    collection, = old.glob('collection-*')
    collection.rename(old/'collection-t4bm3lfs')
    review, _, previous = wait.history(c.prior,c.p,c.seed,c.tokens)
    assert review['startup_operand'] is None and review['independent_exit'] is None
    c.new = c.prior.with_name('handoff-node134-direct-wait-v3')
    wait.setup(c.new,review)
    c.next_token = (c.new/'token').read_text()
    c.next_policy = dict(c.seed,mode=wait.field.WAIT_MODE,cwd=str(c.new/'bundle'),log_dir=str(c.new/'logs'),
        script_sha256=wait.field.WAIT_FILES['run.sh'],manifest_sha256=sha256(canonical(wait.field.WAIT_MANIFEST)))
    entry = c.new/'build/ai-chem-handoff'
    entry.write_bytes(b'SYNTHETIC ENTRY NEVER EXECUTE')
    monkeypatch.setattr(wait.f.b,'elf_interpreter',lambda path,static: None)
    monkeypatch.setenv('FIELD_ENTRY',str(entry))
    monkeypatch.setenv('FIELD_ENTRY_SHA256',sha256(entry.read_bytes()))
    monkeypatch.setenv('FIELD_POLICY',str(c.new/'policy.candidate.json'))
    monkeypatch.setenv('FIELD_POLICY_SHA256','e'*64)
    def next_run(self,spec,deadline=None):
        if spec.kind == 'qsub':
            assert wait.field.fence_path(c.p,wait.LEG).exists()
            c.calls.append(spec.argv)
            return outcome(b'39700\n')
        return run(self,spec,deadline)
    monkeypatch.setattr(wait.v2.BoundedRunner,'_run',next_run)
    c.immutable = {f:f.read_bytes() for f in [*c.prior.rglob('*'),*old.rglob('*'),
                    wait.field.fence_path(c.p,'script'),wait.field.fence_path(c.p,diag.LEG)] if f.is_file()}
    return c


@pytest.mark.parametrize('fault,code', [('active','DIAG_PRIOR_ACTIVE'), ('first_unknown','DIAG_PRIOR_UNCERTAIN'),
                                        ('second_unknown','DIAG_PRIOR_UNCERTAIN'), ('none',None)])
def test_two_fence_recovery(wait,history,fault,code):
    c = history
    args = [c.prior,c.new,c.p,c.seed,c.tokens,c.next_policy,c.next_token,c.token,c.next_token]
    if fault == 'active':
        c.listing = (f'<job_info><queue_info><job_list state="running"><JB_job_number>39639</JB_job_number>'
            f'<JB_name>ac_{c.token}</JB_name><JB_owner>{c.owner}</JB_owner><state>r</state><slots>32</slots>'
            '</job_list></queue_info><job_info/></job_info>').encode()
    if fault == 'first_unknown':
        c.missing = outcome(code=1,stderr=b'timeout')
    if fault == 'second_unknown':
        c.second_detail = outcome(code=1,stderr=b'qmaster unavailable')
    fence = wait.field.fence_path(c.p,wait.LEG)
    if code:
        with pytest.raises(InputError,match=code):
            wait.submit(*args)
        assert not fence.exists()
    else:
        wait.submit(*args)
        with pytest.raises(InputError,match='FIELD_ALREADY_ARMED'):
            wait.submit(*args)
        intent = loads(fence.read_bytes())
        assert intent['admission']['S_requested'] == 32 and intent['argv'][-2:] == [c.next_token,c.next_policy['manifest_sha256']]
        assert intent['argv'][3:7] == ['-b','y','-shell','n']
    assert all(f.read_bytes() == content for f,content in c.immutable.items())
    with pytest.raises(InputError,match='FIELD_REHEARSAL_IN_PROGRESS'):
        wait.field.guard_live_admission(c.p)


@pytest.mark.parametrize('fault', ['missing','duplicate','malformed','stale','bad_status','wrong_measurement','partial'])
def test_unusable_receipts(wait,tmp_path,fault):
    token = '1'*32
    ident = dict(job='123',token=token,manifest_sha256='a'*64,entry_sha256='b'*64,policy_sha256='c'*64,
                 measurement_sha256='f'*64)
    m = dict(allocation_sha256=['e'*64]*3)
    record = dict(ident,**m,schema_version=3,rehearsal=wait.field.WAIT_MODE,kind='exited',wait_status=73<<8,
                  value=73,supervisor_pid=5,child_pid=6)
    path = tmp_path/(token+'.exit.json')
    if fault != 'missing':
        if fault == 'stale': record['job'] = '999'
        if fault == 'bad_status': record['value'] = 0
        if fault == 'wrong_measurement': record['measurement_sha256'] = '0'*64
        path.write_bytes(canonical(record) if fault != 'malformed' else b'{bad')
        path.chmod(0o600)
        if fault in ('duplicate','partial'):
            (tmp_path/(token+'.exit.'+fault)).write_bytes(path.read_bytes())
    with pytest.raises(InputError):
        wait.read_exit(tmp_path,ident,m)


@pytest.mark.parametrize('exit_code,acct,expected', [(73,0,'MISMATCH'),(0,73,'MISMATCH'),(73,73,'AGREES'),
                                                      (0,None,'UNKNOWN')])
def test_independent_agreement(wait,exit_code,acct,expected):
    assert wait.compare_exit(dict(kind='exited',value=exit_code),acct) == expected
    assert wait.compare_exit(dict(kind='signaled',value=15),acct) == 'UNKNOWN'


@pytest.mark.parametrize('child,acct,fault', [(73,0,None),(0,73,None),(73,73,None),(73,73,'missing'),
                                              (73,73,'foreign_pid'),(73,73,'marker'),(15,0,'signal'),
                                              (-1,0,'supervisor_failure'),(73,0,'invalid_measurement')])
def test_collect_keeps_independent_outcomes(wait,diag,history,monkeypatch,child,acct,fault):
    c = history
    wait.submit(c.prior,c.new,c.p,c.seed,c.tokens,c.next_policy,c.next_token,c.token,c.next_token)
    job = '39700'
    spec = wait.f.spec_for(c.p,c.next_policy,wait.LEG,c.next_token)
    args = spec.argv[-5:]
    ident = dict(job=job,token=c.next_token,entry_sha256=args[0],policy_sha256=args[2],manifest_sha256=args[4])
    frame = SimpleNamespace(**vars(c))
    frame.policy,frame.root,frame.token = c.next_policy,c.new,c.next_token
    raw = sample_output(diag,frame,job)['OBSERVER']
    r = loads(raw.split(b'\t')[-1])['measurement']
    ordinary = dict(r)
    config = wait.f.decode(r['config']).decode().splitlines()
    config = [s for s in config if not s.startswith(('njob_args=','script_file='))]
    config.extend(['njob_args=5','script_file='+spec.argv[-6]])
    config.extend('job_arg'+str(i)+'='+v for i,v in enumerate(args,1))
    r.update(first_command='explicit_payload_v3', argv=wait.f.b64(b'/bin/bash\0./run.sh\0'),
             config=wait.f.b64(('\n'.join(config)+'\n').encode()),zero='./run.sh')
    r['environment'] = wait.f.b64(wait.f.decode(r['environment']) +
        ('BASH_ENV='+frame.policy['cwd']+'/provenance/observe_field.sh\0AI_CHEM_FIELD_PY='+
         frame.policy['python']['path']+'\0JOB_SCRIPT='+spec.argv[-6]+'\0').encode())
    def pin(path):
        return dict(path=path,sha256=r['file_hashes'][path])
    frame.policy.update(shell=pin(r['shell']),loader=pin(r['loader']),reference_review_sha256='a'*64,
                        dependencies={'shell':{k:pin(v) for k,v in r['resolved_libraries'].items()}})
    m = dict(mode=wait.field.WAIT_MODE,check='MEASURED',dispatch_allowed=False,scientific_gate='PENDING',
             policy_sha256=args[2],manifest_sha256=args[4],job_id=job,host='node134',token=c.next_token,
             allocation_sha256=[sha256(wait.f.decode(r[k])) for k in ('config','pe_hostfile','machines')])
    logs = c.new/'logs'
    wait.f.save(logs/(c.next_token+'.measurement'),canonical(m))
    rec = dict(ident,schema_version=3,rehearsal=wait.field.WAIT_MODE,kind='exited',wait_status=child<<8,value=child,
               child_pid=22,supervisor_pid=11,measurement_sha256=sha256(canonical(m)),allocation_sha256=m['allocation_sha256'])
    if fault == 'signal':
        rec.update(kind='signaled',wait_status=15)
    elif fault == 'supervisor_failure':
        rec.update(kind='supervisor_failure',wait_status=-1,child_pid=0)
    elif fault == 'invalid_measurement':
        (logs/(c.next_token+'.measurement')).write_bytes(b'[]')
    if fault != 'missing':
        wait.f.save(logs/(c.next_token+'.exit.json'),canonical(rec))
    sample = dict(job=job,token=c.next_token,manifest=args[4],pid=22,ppid=11,bash_version='4.1.2(2)-release',
                  operand='./run.sh',job_script_present='x',job_script=spec.argv[-6],measurement=r,
                  startup=['22',job,c.next_token,args[4],'/bin/bash','x',spec.argv[-6],'NO_MATCH'])
    if fault == 'foreign_pid':
        sample['pid'] = 23
    if fault == 'marker':
        sample['startup'][0] = '23'
    wait.f.save(logs/(c.next_token+'.out'),b'FIELD_WAIT_V3 '+canonical(sample)+b'\n')
    raw_account = summary(job,c.owner,c.next_token,acct)
    monkeypatch.setattr(wait.v2.BoundedRunner,'_run',lambda *args:outcome(raw_account))
    if fault or acct != child or child != 73:
        with pytest.raises(InputError,match='WAIT_COLLECTION_REJECTED'):
            wait.collect(c.new,c.p,frame.policy,c.next_token,ordinary)
    else:
        wait.collect(c.new,c.p,frame.policy,c.next_token,ordinary)
    audit, = c.new.glob('collection-*')
    report = loads((audit/'report.json').read_bytes())
    assert report['scientific_gate'] == 'PENDING' and report['accounting_exit'] == acct
    assert report['accounting_failed'] == 0 and report['scheduler_identity'] == 'VERIFIED'
    assert (audit/'qacct.stdout').read_bytes() == raw_account
    if fault in ('missing','invalid_measurement'):
        assert report['process_exit'] == 'UNMEASURED' and report['comparison'] == 'UNKNOWN'
    elif fault in ('signal','supervisor_failure'):
        assert report['value'] == child and report['comparison'] == 'UNKNOWN'
        assert report['process_exit'] == ('SIGNALED' if fault == 'signal' else 'SUPERVISOR_FAILURE')
    else:
        assert report['value'] == child and report['process_exit'] == ('EXIT_ZERO' if child == 0 else 'EXIT_NONZERO')
        assert report['comparison'] == ('AGREES' if child == acct else 'MISMATCH')
    if fault and fault != 'signal':
        assert report['payload'] == 'UNVERIFIED'
    else:
        assert report['payload'] == 'VERIFIED'
        assert loads((audit/'ordinary-comparison.json').read_bytes())['dimensions']['argv']['equal'] is False

@pytest.mark.parametrize('fault', ['none','SGE_O_WORKDIR','SGE_CWD_PATH','alias_cwd','alias_spool',
                                   'alias_script','alias_job','alias_manifest','alias_tmp','alias_token'])
def test_wait_fixed_environment_review(wait,tmp_path,fault):
    prior = tmp_path/'handoff-node134-v1'
    root = prior.with_name('handoff-node134-direct-wait-v3')
    old = prior.with_name('handoff-node134-script-diagnostic-v2')/'bundle'
    sample = dict(cwd=str(old),zero='/spool/job_scripts/39639',tmpdir='/tmp/39639.1.all.q')
    env = dict(SGE_O_WORKDIR=str(old),SGE_CWD_PATH=str(old),LANG='C',SGE_O_HOME='/home/test',
               PE_HOSTFILE='/spool/active_jobs/39639.1/pe_hostfile',AI_CHEM_RUN_TOKEN='a'*32,
               AI_CHEM_MANIFEST_SHA256='b'*64)
    aliases = dict(alias_cwd='/bin:'+str(old)+'/bin',alias_script=sample['zero'],
                   alias_spool=env['PE_HOSTFILE'],alias_job='job=39639',
                   alias_manifest=env['AI_CHEM_MANIFEST_SHA256'],alias_tmp=sample['tmpdir'],
                   alias_token='ac_'+env['AI_CHEM_RUN_TOKEN'])
    if fault in wait.CWD_FIELDS:
        env[fault] = str(old)+'/../bundle'
    elif fault in aliases:
        env['EXTRA'] = aliases[fault]
    sample['environment'] = wait.f.b64(b''.join(os.fsencode(k+'='+v)+b'\0' for k,v in env.items()))
    if fault != 'none':
        code = 'WAIT_SUBMIT_CWD' if fault in wait.CWD_FIELDS else 'WAIT_STALE_FIXED_ENV'
        with pytest.raises(InputError,match=code):
            wait.wait_environment(prior,root,sample,{})
    else:
        assert wait.wait_environment(prior,root,sample,{}) == dict(
            SGE_O_WORKDIR=str(root/'bundle'),SGE_CWD_PATH=str(root/'bundle'),LANG='C',SGE_O_HOME='/home/test')
