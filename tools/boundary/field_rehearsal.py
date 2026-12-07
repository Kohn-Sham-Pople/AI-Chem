"""Operator-only field pair. setup/plan/collect/compare never dispatch jobs."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import shlex
import stat
import sys
import time
import uuid

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import fsync_dir, guard_roots, inspect, private_dir, read_small, safe_path, write_new
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import boundary as b
from ai_chem_input.submission import field
from ai_chem_input.submission.admission import check_admission, snapshot, successful
from ai_chem_input.submission.handoff import mapped_files
from ai_chem_input.submission.models import checked, DispatchPermit
from ai_chem_input.submission.preflight import proof, validate_config_settings, verify_runtime_identity
from ai_chem_input.submission.runner import BoundedRunner
from ai_chem_input.submission.sge import build_qsub, command, command_digest, fields, parse_qsub, reservation_fields
from ai_chem_input.submission.store import SubmissionStore

TOOLS = Path(__file__).resolve().parent
WAIT_CORRECTED_POLICY = 'policy.cwd-corrected.json'


def save(path, data):
    write_new(path, data)
    fsync_dir(path.parent)


def setup(root):
    root.mkdir(mode=0o700)
    for path in (root/'bundle', root/'bundle/provenance', root/'logs'):
        path.mkdir(mode=0o700)
    for name, expected in field.FILES.items():
        source = TOOLS/('rehearsal.sh' if name == 'run.sh' else Path(name).name)
        raw = read_small(source)
        require(sha256(raw) == expected, 'FIELD_PAYLOAD')
        write_new(root/'bundle'/name, raw, executable=name == 'run.sh')
    save(root/'bundle/provenance/manifest.json', canonical(field.MANIFEST))
    save(root/'tokens.json', canonical({leg:uuid.uuid4().hex for leg in ('script','direct')}))


def spool_fields(raw):
    result = {}
    relevant = {'job_id','ja_task_id','job_name','job_owner','cwd','host','queue','pe',
                'host_slots','pe_slots','pe_hostfile','njob_args','script_file'}
    for line in raw.decode('ascii').splitlines():
        key, sep, value = line.partition('=')
        if key in relevant or key.startswith('job_arg'):
            require(sep and key not in result, 'FIELD_SPOOL')
            result[key] = value
    return result


def pinned_record(pin):
    raw = read_small(pin['path'])
    require(sha256(raw) == pin['sha256'], 'FIELD_REFERENCE_CHANGED')
    return raw


def reference(root, p):
    site = b.read_policy(os.environ['FIELD_SITE'], os.environ['FIELD_SITE_SHA256'], 'field_site')
    acct = fields(pinned_record(site['accounting']))
    owner = p['expected_owner']['name']
    require(all(acct.get(k) == v for k,v in dict(jobnumber='39368',hostname='node134',owner=owner,
            qname='all.q',granted_pe='mpi_32',slots='32',failed='0',exit_status='0').items()), 'FIELD_39368')
    cfg = spool_fields(pinned_record(site['config']))
    pe = Path(cfg['pe_hostfile'])
    require(pe.is_absolute() and pe.parts[-2:] == ('39368.1','pe_hostfile')
            and all(cfg.get(k) == v for k,v in dict(job_id='39368',host='node134',queue='all.q',pe='mpi_32',
                    job_owner=owner,pe_slots='32',host_slots='32',njob_args='0').items()), 'FIELD_39368')
    rows = pinned_record(site['pe_hostfile']).splitlines()
    require(len(rows) == 1 and len(rows[0].split()) == 4
            and rows[0].split()[:3] == [b'node134',b'32',b'all.q@node134'], 'FIELD_39368')
    return dict(mode=field.MODE, schema_version=1, host='node134', uid=p['expected_owner']['uid'],
                active_jobs=str(pe.parent.parent), spool_uid=site['spool_uid'], cwd=str(root/'bundle'),
                log_dir=str(root/'logs'), manifest_sha256=sha256(canonical(field.MANIFEST)),
                script_sha256=field.FILES['run.sh'], job_path=p['job_path'], python=site['python'],
                cache_sha256=site['cache_sha256'], cluster_root=p['sge_client_env']['SGE_ROOT'],
                cell=p['sge_client_env']['SGE_CELL'], library_path=site['library_path'], preload=None,
                executables={'rsh':dict(path='/opt/sge/mpi/rsh',sha256=site['wrapper_sha256'])})


def offline_profile():
    raw = loads(read_small(os.environ['SUBMIT_CONFIG']))
    config = checked(raw, 'draft_config' if raw['profile']['approval']['reviewer'] is None else 'config')
    p = config['profile']
    require(p.get('live_enabled') is False and not p['paused_restore'], 'FIELD_OFFLINE_ONLY')
    validate_config_settings(p)
    guard_roots(p['roots'])
    verify_runtime_identity(p)
    for kind in ('qstat', 'qacct', 'qsub'):
        require(b.protected_target(p[kind + '_path']).name == kind, 'FIELD_SGE_CLIENT')
    require(p.get('advance_reservation_policy', 'disabled') == 'disabled', 'AR_SUBMISSION_FORBIDDEN')
    return p


def load(root, direct):
    p = offline_profile()
    seed = reference(root, p)
    if direct:
        policy = b.read_policy(os.environ['FIELD_POLICY'], os.environ['FIELD_POLICY_SHA256'], 'field_policy')
        require(all(policy[k] == v for k,v in seed.items() if k != 'executables')
                and policy['executables']['rsh'] == seed['executables']['rsh'], 'FIELD_PAIR_SCOPE')
    else:
        policy = seed
    require(policy['cwd'] == str(root/'bundle') and policy['log_dir'] == str(root/'logs')
            and policy['uid'] == p['expected_owner']['uid'] == os.getuid()
            and policy['cluster_root'] == p['sge_client_env']['SGE_ROOT']
            and policy['cell'] == p['sge_client_env']['SGE_CELL']
            and policy['job_path'] == p['job_path'], 'FIELD_SCOPE')
    field.verify_payload(policy)
    require(b.verify_pin(policy['python'], owners=(0,os.getuid())) == Path(sys.executable).resolve(strict=True),
            'FIELD_PYTHON')
    require(re.fullmatch(r'/(?:[A-Za-z0-9_+.-]+/)*[A-Za-z0-9_+.-]+',str(root)), 'FIELD_ROOT')
    private_dir(policy['log_dir'])
    tokens = loads(read_small(root/'tokens.json'))
    require(set(tokens) == {'script','direct'} and len(set(tokens.values())) == 2
            and all(re.fullmatch('[0-9a-f]{32}', t) for t in tokens.values()), 'FIELD_TOKEN')
    return p, policy, tokens


def spec_for(p, policy, leg, token):
    profile = dict(p)
    profile.pop('controlled_boundary', None)
    if leg in ('direct', field.WAIT_LEG):
        entry = dict(path=os.environ['FIELD_ENTRY'], sha256=os.environ['FIELD_ENTRY_SHA256'])
        root = Path(policy['cwd']).parent
        corrected = leg == field.WAIT_LEG and Path(os.environ['FIELD_POLICY']) == root/WAIT_CORRECTED_POLICY
        build = 'build-cwd-corrected' if corrected else 'build'
        require(Path(entry['path']) == root/build/'ai-chem-handoff',
                'FIELD_ENTRY_PATH')
        b.elf_interpreter(b.verify_pin(entry, owners=(0,os.getuid())), static=True)
        profile['controlled_boundary'] = dict(entry=entry, mode='single_user_handoff_v1',
            policy=dict(path=os.environ['FIELD_POLICY'], sha256=os.environ['FIELD_POLICY_SHA256']))
    if leg in (field.ENV_LEG, field.WAIT_RECOVERY_LEG):
        if leg == field.ENV_LEG:
            name, policy_file, executable = 'handoff-node134-direct-env-v1','diagnostic-policy.json','ai-chem-env-only'
        else:
            name, policy_file, executable = 'handoff-node134-direct-wait-after-39677','recovery-policy.json','ai-chem-handoff'
        root = Path(policy['cwd']).parent.with_name(name)
        release = loads(read_small(root/'build.json'))
        path = root/policy_file
        entry = dict(path=str(root/'build'/executable), sha256=release['entry_sha256'])
        b.elf_interpreter(b.verify_pin(entry,owners=(0,os.getuid())), static=True)
        require(release['policy_sha256'] == sha256(read_small(path)), 'ENV_DIAGNOSTIC_BUILD')
        profile['controlled_boundary'] = dict(entry=entry, mode='single_user_handoff_v1',
            policy=dict(path=str(path),sha256=release['policy_sha256']))
    if leg in (*field.BOOTSTRAP_LEGS, field.ENV_LEG, field.WAIT_RECOVERY_LEG):
        site = dict(profile.get('site_options', {}))
        walltime = site.get('walltime')
        if walltime:
            hours, minutes, seconds = map(int, walltime.split(':'))
        if not walltime or not 0 < hours*3600 + minutes*60 + seconds <= 300:
            site['walltime'] = '00:05:00'
        profile['site_options'] = site
    spec = build_qsub(profile, policy['cwd'], policy['manifest_sha256'], token)
    args = list(spec.argv[1:])
    args[args.index('-q')+1] = 'all.q@node134'
    args[args.index('-o')+1] = str(Path(policy['log_dir'])/(token+'.out'))
    if leg in field.BOOTSTRAP_LEGS:
        require(args[:6] == ['-clear','-terse','-b','n','-S','/bin/bash'] and args[-1] == './run.sh',
                'BOOTSTRAP_COMMAND')
        args[2:6] = ['-b','y','-shell','n']
        args[-1:] = [policy['python']['path'],'-I','-S','-B',str(Path(policy['cwd'])/'inventory.py')]
        args[args.index('-v')+1] += ',SGE_CELL='+policy['cell']
        return command(p, 'qsub', policy['cwd'], args)
    extra = dict(SGE_CELL=policy['cell'], BASH_ENV=str(Path(policy['cwd'])/'provenance/observe_field.sh'),
                 AI_CHEM_FIELD_PY=policy['python']['path'])
    args[args.index('-v')+1] += ''.join(','+k+'='+v for k,v in extra.items())
    return command(p, 'qsub', policy['cwd'], args)


def submit(root, p, policy, tokens, leg, confirm):
    token = tokens[leg]
    require(confirm == token, 'FIELD_OPERATOR_CONFIRMATION')
    with global_lock(p['roots']['lock']):
        # The permanent pair of fences is shared by all field directories for this account.
        fence = field.fence_path(p, leg)
        require(not fence.exists(), 'FIELD_ALREADY_ARMED')
        if leg == 'direct':
            collect(root, p, reference(root, p), tokens, 'script', fresh=True)
        spec = spec_for(p, policy, leg, token)
        require(not (Path(policy['log_dir'])/(token+'.out')).exists(), 'FIELD_OUTPUT_EXISTS')
        dispatch_locked(root, p, leg, token, spec, {'site_sha256':os.environ['FIELD_SITE_SHA256']})


def dispatch_locked(root, p, leg, token, spec, scope):
    """Called under the Controller lock. All field qsub operations use the same gates."""
    fence = field.fence_path(p, leg)
    require(not os.path.lexists(fence), 'FIELD_ALREADY_ARMED')
    field.guard_live_admission(p)
    _admit_and_dispatch_locked(root, p, leg, token, spec, scope)


def _admit_and_dispatch_locked(root, p, leg, token, spec, scope):
    store = SubmissionStore(p)
    store.guard()
    require(p['queue_pending_policy'] == 'single_job_pilot', 'ADMISSION_POLICY_UNVERIFIED')
    proof(p, 'scheduler_rqs_evidence', 'rqs')
    ar = proof(p, 'dialect_evidence', 'dialect')['ar_detail_policy']
    runner = BoundedRunner(p)
    deadline = time.monotonic() + p['worker_budget_seconds']
    reservations = store.all_intents()
    observation = snapshot(p, runner, spec.cwd, deadline, ar)
    admission = check_admission(observation, reservations, p)
    for name, stdout, stderr in observation.raw:
        save(root/(leg+'-'+name+'-'+uuid.uuid4().hex+'.json'),
             canonical(dict(stdout=b64(stdout),stderr=b64(stderr))))
    scope = dict(scope, ar_detail_policy=ar, rqs_sha256=p['scheduler_rqs_evidence']['sha256'],
                 dialect_sha256=p['dialect_evidence']['sha256'])
    arm_and_dispatch(root, p, leg, token, spec, runner, deadline, admission, scope)


def arm_and_dispatch(root, p, leg, token, spec, runner, deadline, admission, scope):
    """Persist a one-use intent before the sole allowed call, under the caller's lock."""
    fence = field.fence_path(p, leg)
    require(0 <= time.time() - admission['snapshot_at'] <= p['snapshot_max_age_seconds'], 'SNAPSHOT_STALE')
    save(fence, canonical(dict(scope, token=token, argv=spec.argv, root=str(root), admission=admission,
                               command_digest=command_digest(spec))))
    require(0 <= time.time() - admission['snapshot_at'] <= p['snapshot_max_age_seconds'], 'SNAPSHOT_STALE')
    outcome = runner.dispatch(DispatchPermit(token, command_digest(spec)), spec, deadline)
    save(root/(leg+'.qsub.stdout'), outcome.stdout)
    save(root/(leg+'.qsub.stderr'), outcome.stderr)
    job = parse_qsub(outcome)
    require(job and not outcome.stderr.strip(), 'SUBMISSION_UNCERTAIN')
    save(root/(leg+'.id'), job.encode('ascii'))
    print(job)


def b64(data):
    return base64.b64encode(data).decode('ascii')


def decode(data):
    return base64.b64decode(data, validate=True)


def persist_query(directory, name, result):
    save(directory/(name+'.stdout'), result.stdout)
    save(directory/(name+'.stderr'), result.stderr)
    save(directory/(name+'.json'), canonical(dict(spawn_status=result.spawn_status,
         returncode=result.returncode, timed_out=result.timed_out, output_overflow=result.output_overflow)))


def terminal_accounting(root, p, token, leg, job, *, fresh):
    acct = root/(leg+'.qacct')
    if fresh or not acct.exists():
        result = BoundedRunner(p).query(command(p, 'qacct', root, ['-j',job]))
        persist_query(root, leg+'-qacct-'+uuid.uuid4().hex, result)
        require(successful(result) and not result.stderr.strip(), 'FIELD_ACCOUNTING_PENDING')
        data = result.stdout
        if acct.exists():
            require(data == read_small(acct), 'FIELD_ACCOUNTING_CHANGED')
    else:
        data = read_small(acct)
    info = fields(data)  # Duplicate summary/task keys reject.
    expected = dict(jobnumber=job, jobname='ac_'+token, hostname='node134', qname='all.q',
                    owner=p['expected_owner']['name'], slots='32', granted_pe='mpi_32',
                    failed='0', exit_status='73')
    require(all(info.get(k) == v for k,v in expected.items())
            and info.get('pe_taskid','NONE') in ('NONE','undefined')
            and info.get('taskid','undefined') == 'undefined'
            and reservation_fields(info, accounting=True)['ar_status'] == 'non_ar', 'FIELD_ACCOUNTING')
    if not acct.exists():
        save(acct,data)
    return info


def collect(root, p, policy, tokens, leg, *, fresh=False):
    token = tokens[leg]
    job = read_small(root/(leg+'.id')).decode('ascii')
    require(re.fullmatch('[1-9][0-9]*', job), 'FIELD_JOB_ID')
    if leg == 'direct':
        require(job.encode('ascii') != read_small(root/'script.id'), 'FIELD_JOB_ID_REUSED')
    spec = spec_for(p, policy, leg, token)
    fence = loads(read_small(field.fence_path(p, leg)))
    require((fence['token'], fence['root'], fence['argv'], fence['command_digest'])
            == (token, str(root), list(spec.argv), command_digest(spec)), 'FIELD_FENCE')
    require(fence['site_sha256'] == os.environ['FIELD_SITE_SHA256'], 'FIELD_REFERENCE_CHANGED')
    terminal_accounting(root, p, token, leg, job, fresh=fresh)
    out = read_small(root/'logs'/(token+'.out'))
    lines = out.splitlines()
    hits = [line[9:] for line in lines if line.startswith(b'FIELD_V1 ')]
    require(len(hits) == 1, 'FIELD_OBSERVER_MISSING')
    r = loads(hits[0])
    verify_allocation(root, p, policy, token, leg, job, spec, r)
    verify_observation(policy, token, leg, job, r)
    tmp = '/tmp/'+job+'.1.all.q'
    require(os.fsencode(r['first_command']) == read_small(Path(policy['cwd'])/'run.sh').splitlines()[1],
            'FIELD_OBSERVATION_POINT')
    payload = [os.fsencode(x) for x in (r['zero'],r['cwd'],job,r['path'],tmp,r['umask'])]
    idx = lines.index(b'FIELD_V1 ' + hits[0])
    require(lines[idx+1:idx+7] == payload and len(lines) > idx+7
            and re.fullmatch(rb'[0-9]+|unlimited',lines[idx+7]), 'FIELD_SCRIPT_STDOUT')
    # A successful fresh collection closes the scheduler visibility gap for
    # other Controller clients using the shared lock root. Keep both markers.
    if fresh:
        fence_path = field.fence_path(p, leg)
        terminal = fence_path.with_suffix('.terminal')
        digest = sha256(read_small(fence_path)).encode('ascii')
        if not terminal.exists():
            save(terminal, digest)
        require(read_small(terminal) == digest, 'FIELD_FENCE')
    return r


def verify_allocation(root, p, policy, token, leg, job, spec, r):
    spool = Path(policy['active_jobs'])/(job+'.1')
    config = spool_fields(decode(r['config']))
    args = list(spec.argv[-5:]) if leg in ('direct', field.WAIT_LEG, field.WAIT_RECOVERY_LEG) else []
    if leg in field.BOOTSTRAP_LEGS:
        args = list(spec.argv[-4:])
    identity = dict(job_id=job, ja_task_id='0', job_name='ac_'+token, job_owner=p['expected_owner']['name'],
                    cwd=policy['cwd'], host='node134', queue='all.q', pe='mpi_32', host_slots='32',
                    pe_slots='32', pe_hostfile=str(spool/'pe_hostfile'), njob_args=str(len(args)))
    require(all(config.get(k) == v for k,v in identity.items())
            and {k:v for k,v in config.items() if k.startswith('job_arg')}
            == {'job_arg'+str(i):v for i,v in enumerate(args,1)}, 'FIELD_SPOOL_IDENTITY')
    if leg in ('direct', field.WAIT_LEG, field.WAIT_RECOVERY_LEG):
        require(config['script_file'] == spec.argv[-6] and r['zero'] == './run.sh'
                and decode(r['argv']) == b'/bin/bash\0./run.sh\0', 'FIELD_ENTRY')
        m = loads(read_small(root/'logs'/(token+'.measurement')))
        require((m['mode'],m['check'],m['token'],m['policy_sha256'],m['manifest_sha256'],
                 m['job_id'],m['host'],m['dispatch_allowed'],m['scientific_gate'])
                == (policy['mode'],'MEASURED',token,args[2],args[4],job,'node134',False,'PENDING')
                and m['allocation_sha256'] == [sha256(decode(r[k])) for k in ('config','pe_hostfile','machines')],
                'FIELD_MEASUREMENT')
    elif leg in field.BOOTSTRAP_LEGS:
        require(config['script_file'] == spec.argv[-5] == policy['python']['path'], 'BOOTSTRAP_ENTRY')
    else:
        require(config['script_file'] == r['zero'], 'FIELD_SCRIPT_FILE')
    require(set(r['spool']) == {str(spool),str(spool/'config'),str(spool/'pe_hostfile')}
            and set(r['spool_chain']) == {str(p) for p in (spool,*spool.parents)}
            and all(v['uid'] in (0,policy['spool_uid']) and stat.S_ISDIR(v['mode'])
                    and not v['mode'] & 0o022 for v in r['spool_chain'].values())
            and all(stat.S_ISREG(r['spool'][str(spool/f)]['mode']) for f in ('config','pe_hostfile'))
            and policy['spool_uid'] != policy['uid']
            and all(v['uid'] in (0,policy['spool_uid']) and not v['mode'] & 0o022 for v in r['spool'].values())
            and stat.S_ISDIR(r['scratch']['mode']) and r['scratch']['uid'] == policy['uid'] and not r['scratch']['mode'] & 0o022, 'FIELD_OWNERS')
    pe = decode(r['pe_hostfile']).splitlines()
    require(len(pe) == 1 and len(pe[0].split()) == 4 and pe[0].split()[:3] == [b'node134',b'32',b'all.q@node134']
            and decode(r['machines']).splitlines() == [b'node134']*32, 'FIELD_ALLOCATION')


def verify_observation(policy, token, leg, job, r):
    env = observed_environment(r)
    tmp = '/tmp/'+job+'.1.all.q'
    spool = Path(policy['active_jobs'])/(job+'.1')
    required_env = dict(JOB_ID=job, JOB_NAME='ac_'+token, NSLOTS='32', PE='mpi_32', QUEUE='all.q',
                        NHOSTS='1', NQUEUES='1', TMPDIR=tmp, PE_HOSTFILE=str(spool/'pe_hostfile'),
                        AI_CHEM_RUN_TOKEN=token, AI_CHEM_MANIFEST_SHA256=policy['manifest_sha256'],
                        BASH_ENV=policy['cwd']+'/provenance/observe_field.sh', AI_CHEM_FIELD_PY=policy['python']['path'])
    if leg == field.DIAGNOSTIC_LEG:
        # Observe site filtering of these variables independently in this diagnostic.
        del required_env['BASH_ENV'], required_env['AI_CHEM_FIELD_PY']
    require(all(env.get(k) == v for k,v in required_env.items())
            and r['cwd'] == policy['cwd'] and r['host'] == 'node134' and r['uid'] == policy['uid']
            and r['script_sha256'] == policy['script_sha256']
            and r['path'] == env['PATH'] == tmp+':'+':'.join(policy['job_path']) and r['tmpdir'] == tmp
            and env.get('LD_LIBRARY_PATH') == (':'.join(policy['library_path']) or None)
            and r['wrapper'] == policy['executables']['rsh']['path'] == '/opt/sge/mpi/rsh'
            and r['wrapper_sha256'] == policy['executables']['rsh']['sha256']
            and r['preload_absent'] is True and r['cache_sha256'] == policy['cache_sha256'], 'FIELD_SCOPE')
    argv = decode(r['argv']).split(b'\0')
    require(argv[-1:] == [b''] and os.fsencode(r['zero']) in argv[:-1]
            and all(str(fd) in r['fds'] for fd in range(3))
            and r['file_hashes'][policy['python']['path']] == policy['python']['sha256'], 'FIELD_SHELL')
    require(r['file_hashes'].get(r['shell']) and r['file_hashes'].get(r['loader'])
            and set(r['resolved_libraries'].values()) | {r['shell'],r['loader']}
            == set(mapped_files(decode(r['shell_maps']))), 'FIELD_SHELL_MAPS')
    if leg in ('direct', field.WAIT_LEG, field.WAIT_RECOVERY_LEG):
        pins = [policy['shell'], policy['loader'], *policy['dependencies']['shell'].values()]
        require(r['shell'] == policy['shell']['path'] and set(mapped_files(decode(r['shell_maps']))) ==
                {pin['path'] for pin in pins} and all(r['file_hashes'][pin['path']] == pin['sha256'] for pin in pins),
                'FIELD_SHELL_MAPS')
    return env


def candidate(root, p, seed, tokens):
    r = collect(root,p,seed,tokens,'script')
    policy = candidate_policy(seed, r)
    checked(policy, 'field_policy')
    save(root/'policy.candidate.json',canonical(policy))
    print(root/'policy.candidate.json')


def observed_environment(r):
    env = {}
    for record in decode(r['environment']).rstrip(b'\0').split(b'\0'):
        key, value = os.fsdecode(record).split('=',1)
        require(key not in env, 'FIELD_ENV')
        env[key] = value
    return env


def fixed_environment(env):
    dynamic = ('AI_CHEM_RUN_TOKEN AI_CHEM_MANIFEST_SHA256 JOB_NAME QUEUE PE NSLOTS NHOSTS NQUEUES '
               'SGE_TASK_ID TMPDIR SGE_ROOT SGE_CELL ARC JOB_ID PE_HOSTFILE PATH LD_LIBRARY_PATH TMP '
               'REQUEST REQNAME SGE_JOB_SPOOL_DIR HOSTNAME PWD BASH_ENV AI_CHEM_FIELD_PY JOB_SCRIPT '
               'SGE_STDOUT_PATH SGE_STDERR_PATH').split()
    return {k:v for k,v in env.items() if k not in dynamic}


def candidate_policy(seed, r):
    def pin(path):
        return dict(path=path,sha256=r['file_hashes'][path])
    env = observed_environment(r)
    # Resolve aliases on the node during capture, never using the master's libraries.
    closure = r['resolved_libraries']
    roles = dict(seed['executables'],shell=pin(r['shell']),wrapper_shell=pin(r['wrapper_shell']))
    source = safe_path(os.environ['NODE_SOURCE'])
    require(source.is_dir(), 'FIELD_RELEASE')
    release = [dict(path=str(path),sha256=inspect(path)['sha256'])
               for path in sorted(source.rglob('*')) if path.is_file()]
    # Reviewed, canonical node Python stdlib/extensions and dependencies outside source_root.
    extra = loads(read_small(os.environ['FIELD_BOOTSTRAP_PINS']))
    require(isinstance(extra,list) and extra, 'FIELD_BOOTSTRAP')
    policy = dict(seed, arch=env['ARC'], source_root=str(source), shell=roles['shell'],executables=roles,
                  loader=pin(r['loader']),dependencies={'shell':{k:pin(v) for k,v in closure.items()}},
                  fixed_environment=fixed_environment(env),
                  bootstrap_files=release+extra+[dict(path='/etc/ld.so.cache',sha256=seed['cache_sha256'])])
    return policy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('setup','plan','submit','collect','candidate','compare'))
    parser.add_argument('leg', nargs='?', choices=('script','direct'))
    parser.add_argument('--confirm-token')
    args = parser.parse_args()
    root = safe_path(os.environ['FIELD_ROOT'])
    if args.action == 'setup':
        setup(root)
        return
    p, policy, tokens = load(root, args.leg == 'direct' or args.action == 'compare')
    if args.action == 'candidate':
        candidate(root,p,policy,tokens)
        return
    if args.action == 'compare':
        a = collect(root,p,reference(root,p),tokens,'script')
        c = collect(root,p,policy,tokens,'direct')
        for key in ('argv','zero','shell','flags','cwd','path','fds','umask','limits','signals',
                    'spool','pe_hostfile','machines','tmpdir','wrapper','wrapper_sha256'):
            left,right = a[key],c[key]
            if key == 'argv':
                left,right = (os.fsdecode(decode(v)).split('\0')[:-1] for v in (left,right))
            print(json.dumps(dict(field=key,equal=left==right,script=left,direct=right),sort_keys=True))
        same = ('host','uid','shell','flags','cwd','umask','limits','signals','pe_hostfile','machines',
                'wrapper','wrapper_sha256','cache_sha256','resolved_libraries','file_hashes')
        require(all(a[k] == c[k] for k in same), 'FIELD_EXECUTION_DIFFERENCE')
        for leg, r in [('script',a),('direct',c)]:
            stdio = r['fds']
            require(stdio['0']['target'] == '/dev/null' and
                    all(stdio[k]['target'] == str(root/'logs'/(tokens[leg]+'.out')) for k in ('1','2'))
                    and (stdio['1']['device'],stdio['1']['inode']) == (stdio['2']['device'],stdio['2']['inode']),
                    'FIELD_STDIO_DIFFERENCE')
        print('Pair measured. Review argv, $0, FD flags and job-specific differences. Scientific gate PENDING.')
        return
    require(args.leg is not None, 'FIELD_LEG')
    if args.action == 'plan':
        print(shlex.join(spec_for(p, policy, args.leg, tokens[args.leg]).argv))
        print('Operator token:',tokens[args.leg])
    elif args.action == 'submit':
        submit(root,p,policy,tokens,args.leg,args.confirm_token)
    else:
        with global_lock(p['roots']['lock']):
            collect(root,p,policy,tokens,args.leg, fresh=True)
        print('Accounting and field identity verified:',args.leg)


if __name__ == '__main__':
    try:
        main()
    except (InputError, OSError, ValueError, KeyError) as e:
        sys.exit('STOP '+str(e))
