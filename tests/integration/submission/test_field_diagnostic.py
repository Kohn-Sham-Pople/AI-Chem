"""Synthetic master and local Bash tests. No scheduler or scientific payload is executed."""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission.models import DispatchOutcome
from submission_support import make_case


@pytest.fixture
def diag(monkeypatch):
    monkeypatch.syspath_prepend(str(Path('tools/boundary').resolve()))
    import field_diagnostic
    return field_diagnostic


def outcome(stdout=b'', code=0, stderr=b''):
    return DispatchOutcome('PROCESS_STARTED', code, stdout=stdout, stderr=stderr)


def summary(job, owner, token, status):
    return (f'jobnumber {job}\njobname ac_{token}\nowner {owner}\nqname all.q\nhostname node134\n'
            f'granted_pe mpi_32\nslots 32\nfailed 0\nexit_status {status}\narid undefined\n').encode()


@pytest.fixture
def site(diag, tmp_path, monkeypatch):
    _, _, config, _ = make_case(tmp_path, live=False, job_path=['/bin'])
    p = config['profile']
    prior = tmp_path/'prior'
    diag.rehearsal.setup(prior)
    tokens = loads((prior/'tokens.json').read_bytes())
    python = Path(sys.executable).resolve()
    seed = dict(python=dict(path=str(python), sha256=sha256(python.read_bytes())),
                cell='default', cwd=str(prior/'bundle'), log_dir=str(prior/'logs'),
                manifest_sha256=sha256(canonical(diag.field.MANIFEST)),
                uid=p['expected_owner']['uid'], active_jobs='/execd/active_jobs',
                spool_uid=p['expected_owner']['uid']+1, job_path=['/bin'], library_path=[],
                cache_sha256='e'*64, executables={'rsh':dict(path='/opt/sge/mpi/rsh',sha256='d'*64)})
    root = tmp_path/'diag'
    diag.setup(root, seed)
    # The pytest tempdir lives below system /tmp. Retain file/digest verification.
    monkeypatch.setattr(diag.boundary, 'trusted_path', lambda path, owners: Path(path))
    policy, token = diag.deployment(root, seed, tokens)
    prior_token = tokens['script']
    spec = diag.rehearsal.spec_for(p, seed, 'script', prior_token)
    fence = diag.field.fence_path(p, 'script')
    fence.parent.mkdir(mode=0o700, exist_ok=True)
    monkeypatch.setenv('FIELD_SITE_SHA256', 'c'*64)
    fence.write_bytes(canonical(dict(root=str(prior), token=prior_token, argv=spec.argv,
             command_digest=diag.command_digest(spec), site_sha256='c'*64,
             rqs_sha256=p['scheduler_rqs_evidence']['sha256'], dialect_sha256=p['dialect_evidence']['sha256'])))
    (prior/'script.id').write_bytes(b'39612')
    (prior/'script.qsub.stdout').write_bytes(b'39612\n')
    (prior/'script.qsub.stderr').write_bytes(b'')
    (prior/'logs'/(prior_token+'.out')).write_bytes(b'/spool/39612\n0022\nunlimited\n')
    original = {f:f.read_bytes() for f in [fence, *prior.rglob('*')] if f.is_file()}
    c = SimpleNamespace(root=root, prior=prior, p=p, seed=seed, policy=policy, token=token, tokens=tokens,
                        owner=p['expected_owner']['name'], original=original, calls=[], exit_status=73,
                        listing=b'<job_info><queue_info/><job_info/></job_info>', crash=False,
                        missing=outcome(code=1, stderr=b'Following jobs do not exist: \n39612\n'))

    def run(self, spec, deadline=None):
        c.calls.append(spec.argv)
        if spec.kind == 'qsub':
            assert diag.field.fence_path(p, diag.LEG).exists()
            if c.crash:
                raise RuntimeError('simulated worker loss')
            return outcome(b'39650\n')
        if spec.kind == 'qacct':
            old = spec.argv[-1] == '39612'
            return outcome(summary(spec.argv[-1], c.owner, prior_token if old else token, 0 if old else c.exit_status))
        assert spec.kind == 'qstat'
        if '-xml' in spec.argv:
            return outcome(c.listing)
        if spec.argv[-1] == '39612':
            return c.missing
        return outcome(c.detail)
    monkeypatch.setattr(diag.BoundedRunner, '_run', run)
    return c


def submit(diag, c):
    diag.submit(c.prior, c.root, c.p, c.seed, c.tokens, c.token)


def sample_output(diag, c, job='39650'):
    spool = Path(c.seed['active_jobs'])/(job+'.1')
    scratch = '/tmp/'+job+'.1.all.q'
    operand = '/spool/job_scripts/39650'
    env = dict(TMPDIR=scratch, PATH=scratch+':/bin', JOB_ID=job, JOB_NAME='ac_'+c.token,
               NSLOTS='32', PE='mpi_32', QUEUE='all.q', NHOSTS='1', NQUEUES='1',
               PE_HOSTFILE=str(spool/'pe_hostfile'), AI_CHEM_RUN_TOKEN=c.token,
               AI_CHEM_MANIFEST_SHA256=c.policy['manifest_sha256'])
    config = dict(job_id=job, ja_task_id='0', job_name='ac_'+c.token, job_owner=c.owner, cwd=c.policy['cwd'],
                  host='node134', queue='all.q', pe='mpi_32', pe_slots='32', host_slots='32',
                  pe_hostfile=env['PE_HOSTFILE'], njob_args='0', script_file=operand)
    directory = dict(mode=stat.S_IFDIR|0o755, uid=c.seed['spool_uid'])
    regular = dict(mode=stat.S_IFREG|0o600, uid=c.seed['spool_uid'])
    enc = diag.rehearsal.b64
    shell, loader = '/bin/bash', '/lib64/ld'
    output = str(c.root/'logs'/(c.token+'.out'))
    uid = c.policy['uid']
    r = dict(first_command='explicit_payload', flags='hB', zero=operand,
             config=enc(''.join(k+'='+v+'\n' for k,v in config.items()).encode()),
             spool={str(spool):directory, str(spool/'config'):regular, str(spool/'pe_hostfile'):regular},
             spool_chain={str(path):directory for path in (spool,*spool.parents)},
             scratch=dict(mode=stat.S_IFDIR|0o700, uid=uid), pe_hostfile=enc(b'node134 32 all.q@node134 none\n'),
             machines=enc(b'node134\n'*32), environment=enc(('\0'.join(k+'='+v for k,v in env.items())+'\0').encode()),
             cwd=c.policy['cwd'], host='node134', uid=uid, script_sha256=c.policy['script_sha256'],
             path=env['PATH'], tmpdir=scratch, wrapper='/opt/sge/mpi/rsh', wrapper_sha256='d'*64,
             preload_absent=True, cache_sha256='e'*64, argv=enc((shell+'\0'+operand+'\0').encode()),
             fds={k:dict(target='/dev/null' if k=='0' else output, device=1, inode=2, mode=0o100600, info='pos:\t0\nflags:\t01\n') for k in '012'},
             limits='Limit     Soft Limit     Hard Limit     Units\n', umask='0022',
             signals=['SigBlk: 0','SigIgn: 1','SigCgt: 2'], wrapper_shell=shell, loader_list=enc(
                 b'libc.so.6 => /lib64/libc.so.6 (0x1000)\n'),
             shell=shell, loader=loader, resolved_libraries={'libc.so.6':'/lib64/libc.so.6'}, shell_maps=enc(
                 b'1000-2000 r-xp 00 08:01 1 /bin/bash\n2000-3000 r-xp 00 08:01 2 /lib64/ld\n3000-4000 r-xp 00 08:01 3 /lib64/libc.so.6\n'),
             file_hashes={'/lib64/libc.so.6':'9'*64, shell:'f'*64, loader:'a'*64, c.policy['python']['path']:c.policy['python']['sha256']})
    sample = dict(measurement=r, credentials=dict(PPid=['9'], Uid=[str(uid)]*4, Gid=['1']*4))
    records = dict(SHELL=['4.1', 'hB', '9', operand, str(uid), str(uid), '1', 'ABSENT', 'ABSENT','ABSENT','UNOBSERVED'],
                   OBSERVER=[canonical(sample).decode()], OBSERVER_RC=['0'], DELAY_RC=['0'], TERMINAL=['73'], EXIT=['73'])
    return {name:'\t'.join(['FIELD_D2',name,job,c.token,c.policy['manifest_sha256'],'10',*args]).encode()+b'\n'
            for name,args in records.items()}


@pytest.mark.parametrize('fault,issue', [
    (None, None), ('zero', 'DIAG_ACCOUNTING_EXIT_MISMATCH'), ('missing', 'DIAG_MISSING_TERMINAL'),
    ('duplicate', 'DIAG_RECORD_DUPLICATE'), ('foreign_job','DIAG_RECORD_INVALID'),
    ('foreign_token','DIAG_RECORD_INVALID'), ('malformed','DIAG_RECORD_INVALID'), ('truncated','DIAG_RECORD_TRUNCATED'),
    ('observer_failure','DIAG_OBSERVER_STATUS'), ('bad_spool','FIELD_SPOOL_IDENTITY')])
def test_diagnostic_collection(diag, site, fault, issue):
    c = site
    submit(diag,c)
    data = sample_output(diag,c)
    if fault == 'zero':
        c.exit_status = 0
    elif fault == 'missing':
        del data['TERMINAL']
    elif fault == 'duplicate':
        data['SHELL'] *= 2
    elif fault == 'foreign_job':
        data['EXIT'] = data['EXIT'].replace(b'39650', b'39651')
    elif fault == 'foreign_token':
        data['TERMINAL'] = data['TERMINAL'].replace(c.token.encode(), b'f'*32)
    elif fault == 'malformed':
        data['TERMINAL'] += b'FIELD_D2 broken\n'
    elif fault == 'truncated':
        data['EXIT'] = data['EXIT'].rstrip()
    elif fault == 'observer_failure':
        del data['OBSERVER']
        data['OBSERVER_RC'] = data['OBSERVER_RC'][:-2]+b'1\n'
    elif fault == 'bad_spool':
        parts = data['OBSERVER'].split(b'\t')
        sample = loads(parts[-1])
        r = sample['measurement']
        r['config'] = diag.rehearsal.b64(diag.rehearsal.decode(r['config']).replace(b'host_slots=32', b'host_slots=1'))
        data['OBSERVER'] = b'\t'.join(parts[:-1]+[canonical(sample)])+b'\n'
    (c.root/'logs'/(c.token+'.out')).write_bytes(b''.join(data.values()))
    if issue:
        with pytest.raises(InputError, match='DIAG_COLLECTION_REJECTED'):
            diag.collect(c.root,c.p,c.policy,c.token)
    else:
        diag.collect(c.root,c.p,c.policy,c.token)
    audit, = c.root.glob('collection-*')
    report = loads((audit/'result.json').read_bytes())
    assert (audit/'qacct.stdout').read_bytes() == summary('39650', c.owner, c.token, c.exit_status)
    assert report['accounting_exit'] == c.exit_status and report['scheduler_identity'] == 'VERIFIED'
    if issue:
        assert issue in report['issues']
    else:
        assert not report['issues'] and report['startup_hook'] == 'UNOBSERVED'
        assert report['allocation'] == report['observer'] == 'VERIFIED'
        assert report['shell_exit'] == report['terminal_marker'] == 73 and report['exit_comparison'] == 'AGREES'
    if fault == 'truncated':
        assert report['shell_exit'] is None and report['exit_comparison'] == 'UNKNOWN'
    if fault == 'zero':
        assert report['exit_comparison'] == 'MISMATCH'
    if fault == 'observer_failure':
        assert report['observer_exit'] == 1 and report['observer'] == 'FAILED'
    if fault == 'bad_spool':
        assert report['allocation'] == 'UNVERIFIED' and report['observer'] == 'VERIFIED'
    assert report['scientific_gate'] == 'PENDING'
    assert all(f.read_bytes() == raw for f,raw in c.original.items())
    assert not diag.field.fence_path(c.p,'script').with_suffix('.terminal').exists()
    assert {f for f in c.prior.rglob('*') if f.is_file()} <= c.original.keys()


@pytest.mark.parametrize('crash', [False, True])
def test_restart_cannot_rearm_or_release_science(diag, site, crash):
    c = site
    c.crash = crash
    if crash:
        with pytest.raises(RuntimeError, match='simulated worker loss'):
            submit(diag,c)
        assert not (c.root/(diag.LEG+'.id')).exists()
    else:
        submit(diag,c)
    raw = diag.field.fence_path(c.p,diag.LEG).read_bytes()
    intent = loads(raw)
    assert intent['admission']['S_requested'] == 32 and intent['admission']['cap'] == 320
    assert loads(Path(intent['reconciliation']).read_bytes())['acceptance'] == 'FAILED'
    assert sha256(Path(intent['reconciliation']).read_bytes()) == intent['reconciliation_sha256']
    with pytest.raises(InputError, match='FIELD_ALREADY_ARMED'):
        submit(diag,c)
    with pytest.raises(InputError, match='FIELD_REHEARSAL_IN_PROGRESS'):
        diag.field.guard_live_admission(c.p)
    with pytest.raises(InputError, match='FIELD_REHEARSAL_IN_PROGRESS'):
        diag.field.guard_field_leg(c.p,diag.LEG)
    assert [list(argv) for argv in c.calls if argv[0] == c.p['qsub_path']] == [intent['argv']]
    assert diag.field.fence_path(c.p,diag.LEG).read_bytes() == raw


@pytest.mark.parametrize('fault,code', [
    ('active','DIAG_PRIOR_ACTIVE'), ('uncertain','DIAG_PRIOR_UNCERTAIN'), ('bad_id','FIELD_JOB_ID'),
    ('quota','QUOTA_EXCEEDED'), ('ar','EXTERNAL_AR_JOB'), ('confirm','FIELD_OPERATOR_CONFIRMATION'),
    ('wrong_fence','FIELD_FENCE'), ('other_fence','FIELD_REHEARSAL_IN_PROGRESS'),
    ('changed_bundle','BOUNDARY_PIN_CHANGED')])
def test_diagnostic_dispatch_rejection(diag, site, fault, code):
    c = site
    if fault in ('quota','ar','active'):
        job = '39612' if fault == 'active' else '101'
        slots = '289' if fault == 'quota' else '32'
        c.listing = (f'<job_info><queue_info><job_list state="running"><JB_job_number>{job}</JB_job_number>'
                     f'<JB_name>existing</JB_name><JB_owner>{c.owner}</JB_owner><state>r</state><slots>{slots}'
                     '</slots></job_list></queue_info><job_info/></job_info>').encode()
        ar = '7' if fault == 'ar' else '0'
        c.detail = (f'job_number: 101\njob_name: existing\nowner: {c.owner}\nsge_o_workdir: /example\n'
                    f'env_list: NONE\nsubmission_time: 1700000000\nparallel environment: mpi_32 range: {slots}\nar_id: {ar}\n').encode()
    elif fault == 'uncertain':
        c.missing = outcome(code=1, stderr=b'qmaster unavailable\n')
    elif fault == 'bad_id':
        (c.prior/'script.id').write_bytes(b'39612 1')
    elif fault == 'wrong_fence':
        c.tokens['script'] = 'a'*32
    elif fault == 'other_fence':
        diag.field.fence_path(c.p,'held-range').write_bytes(b'unresolved')
    elif fault == 'changed_bundle':
        (c.root/'bundle/run.sh').write_bytes(b'changed')
    with pytest.raises(InputError) as exc:
        diag.submit(c.prior, c.root, c.p, c.seed, c.tokens, 'unconfirmed' if fault == 'confirm' else c.token)
    assert exc.value.code == code
    assert not diag.field.fence_path(c.p,diag.LEG).exists()
    assert not any(argv[0] == c.p['qsub_path'] for argv in c.calls)


@pytest.mark.parametrize('mode,bash_env,hook', [
    ('absent','ABSENT','UNOBSERVED'), ('privileged','MATCH','UNOBSERVED'),
    ('spool','MATCH','NO_MATCH'), ('ordinary','MATCH','MATCH')])
def test_real_bash_measures_actual_payload_shell(diag, tmp_path, mode, bash_env, hook):
    py = Path(sys.executable).resolve()
    root = tmp_path/'real-bash'
    diag.setup(root, dict(python=dict(path=str(py),sha256=sha256(py.read_bytes()))))
    cwd = root/'bundle'
    env = dict(PATH='/usr/bin:/bin', JOB_ID='39650', AI_CHEM_RUN_TOKEN='a'*32, AI_CHEM_MANIFEST_SHA256='b'*64)
    if 'LD_LIBRARY_PATH' in os.environ:
        env['LD_LIBRARY_PATH'] = os.environ['LD_LIBRARY_PATH']
    if mode != 'absent':
        env['BASH_ENV'] = str(cwd/'provenance/observe_field.sh')
    operand = './run.sh'
    if mode == 'spool':
        operand = str(tmp_path/'39650')
        shutil.copyfile(cwd/'run.sh', operand)
    # Stand in only for the node-specific procfs/SGE sampler; the versioned adapter,
    # isolated Python invocation, real Bash and complete five-second EXIT path run.
    (cwd/'provenance/observe_field.py').write_text(
        'import json, os, sys\n'
        'def main():\n'
        '    assert os.getppid() == int(sys.argv[1])\n'
        '    print("FIELD_V1 " + json.dumps(dict(pid=os.getppid(), point=sys.argv[-1])))\n')
    if mode in ('ordinary','spool'):
        # Cross-check the unchanged v2 hook against $0 at startup on this Bash.
        with (cwd/'provenance/observe_field.sh').open('a') as f:
            f.write('builtin printf "%s" "$0" > ./startup-operand\n')
    cmd = ['/bin/bash']+(['-p'] if mode == 'privileged' else [])+[operand]
    result = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, timeout=20)
    assert (result.returncode, result.stderr) == (73,b'')
    problems = []
    rows = diag.records(result.stdout, '39650','a'*32,'b'*64,problems)
    if mode in ('ordinary','spool'):
        hook = 'MATCH' if (cwd/'startup-operand').read_text() == './run.sh' else 'NO_MATCH'
    assert not problems and rows['SHELL'][7:] == [bash_env,'ABSENT','ABSENT',hook]
    assert rows['OBSERVER_RC'] == rows['DELAY_RC'] == ['0'] and rows['TERMINAL'] == rows['EXIT'] == ['73']
    sample = loads(rows['OBSERVER'][0])
    shell_record = result.stdout.splitlines()[0].split(b'\t')
    assert sample['measurement'] == dict(pid=int(shell_record[5]), point='explicit_payload')
    assert sample['credentials']['PPid'] == [str(os.getpid())]


@pytest.mark.parametrize('fault,code', [('locked','BUSY'), ('unseen','PILOT_LIMIT'),
                                        ('missing_proof','DIAG_PROOF_CHANGED')])
def test_recovery_keeps_shared_controller_gates(diag, site, monkeypatch, fault, code):
    c = site
    if fault == 'missing_proof':
        c.p['dialect_evidence'] = None
    elif fault == 'unseen':
        monkeypatch.setattr(diag.rehearsal.SubmissionStore, 'all_intents',
            lambda self:[dict(intent_id='reserved', state='SUBMISSION_UNCERTAIN', token='f'*32, slots=32)])
    with pytest.raises(InputError) as exc:
        if fault == 'locked':
            with diag.global_lock(c.p['roots']['lock']):
                submit(diag,c)
        else:
            submit(diag,c)
    assert exc.value.code == code
    assert not diag.field.fence_path(c.p,diag.LEG).exists()
    assert all(argv[0] != c.p['qsub_path'] for argv in c.calls)


def test_operator_plan_uses_new_identity_and_stops_after_fencing(diag, site, monkeypatch, capsys):
    c = site
    root = c.prior.with_name('handoff-node134-script-diagnostic-v2')
    monkeypatch.setenv('FIELD_ROOT', str(c.prior))
    monkeypatch.setattr(diag.rehearsal, 'load', lambda prior, direct:(c.p,c.seed,c.tokens))
    def cli(*args):
        monkeypatch.setattr(sys, 'argv', ['field_diagnostic.py', *args])
        diag.main()
    cli('setup')
    token = (root/'token').read_text()
    cli('plan')
    printed = capsys.readouterr().out
    assert str(root/'bundle/provenance/observe_field.sh') in printed and printed.endswith('Operator token: '+token+'\n')
    assert not c.calls
    cli('submit','--confirm-token',token)
    with pytest.raises(InputError, match='FIELD_ALREADY_ARMED'):
        cli('plan')
    assert all(f.read_bytes() == raw for f,raw in c.original.items())
