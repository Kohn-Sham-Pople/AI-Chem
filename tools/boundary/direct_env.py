"""One diagnostic-only native entry after the rejected node134 Direct Wait job."""
import argparse
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid

import bootstrap_inventory as boot
import direct_wait as wait
import field_rehearsal as f
from build_handoff_header import header
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import fsync_dir, read_small, safe_path
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import field
from ai_chem_input.submission.models import DispatchOutcome, checked
from ai_chem_input.submission.sge import command_digest

JOB = '39676'
TOKEN = '2fc1cedce3f542889c24d13874b60530'
FENCE = 'dbbb2f5c9e7ce9ec2bd4d6e17ce727217b8b0505b62c2359650f2131427c0569'
PINS = 'e2d21b26aaa0b72b45ee5aef5a37026314c51f6ac21950db9ce4b5476bda6896'
LEG = field.ENV_LEG
# Only these two Python files differ from the node's release-loader-v2.
PATCH = {'ai_chem_input/submission/boundary.py': '1e8eaee188b53362e16cf6ac0bdf6da05783ae258768a276cf3af713876a3d27',
         'ai_chem_input/submission/handoff.py': '7bcaa8b03b435bd83d5a78500947402ed00553e7a07dc378558fff8ed6a09422'}


def prior_failure(wr, p, policy, audit):
    fence = field.fence_path(p,field.WAIT_LEG)
    require(sha256(read_small(fence)) == FENCE and not os.path.lexists(fence.with_suffix('.terminal'))
            and read_small(wr/'token') == TOKEN.encode(), 'ENV_PRIOR_FENCE')
    job, _, _ = wait.v2.receipt(wr,p,policy,TOKEN,field.WAIT_LEG)
    require(job == JOB and audit.parent == wr and re.fullmatch('collection-[a-z0-9_]+',audit.name),
            'ENV_PRIOR_ID')
    measurement = read_small(wr/'logs'/(TOKEN+'.measurement'))
    result = loads(measurement)
    report = checked(loads(read_small(audit/'report.json')), 'field_wait_result')
    require(result.get('check') == 'REJECTED' and result.get('issue') == 'BOUNDARY_ENV_CHANGED'
            and result.get('dispatch_allowed') is False and result.get('scientific_gate') == 'PENDING'
            and read_small(audit/'measurement') == measurement
            and not os.path.lexists(audit/'exit.json') and not list((wr/'logs').glob(TOKEN+'.exit*')), 'ENV_PRIOR_MEASUREMENT')
    identity = dict(job=JOB,token=TOKEN,fence_sha256=FENCE,scheduler_identity='VERIFIED',
                    process_exit='VALIDATOR_REJECTED',payload='UNVERIFIED',scientific_gate='PENDING',
                    accounting_exit=0,accounting_failed=0)
    require(all(report.get(k) == v for k,v in identity.items()) and 'WAIT_VALIDATION_INCOMPLETE' in report['issues'],
            'ENV_PRIOR_REPORT')
    joined = wr/'logs'/(TOKEN+'.out')
    if os.path.lexists(joined) or os.path.lexists(audit/'joined.stdout'):
        raw = read_small(joined)
        require(raw == read_small(audit/'joined.stdout') and not any(line.startswith(b'FIELD_WAIT_V3')
                for line in raw.splitlines()), 'ENV_PRIOR_OBSERVER')
    acct = DispatchOutcome(**loads(read_small(audit/'qacct.json')),stdout=read_small(audit/'qacct.stdout'),
                           stderr=read_small(audit/'qacct.stderr'))
    info = wait.v2.accounting(acct,p,JOB,TOKEN)
    require((info.get('failed'),info.get('exit_status')) == ('0','0'), 'ENV_PRIOR_ACCOUNTING')
    return dict(job=job,fence_sha256=FENCE,measurement_sha256=sha256(measurement),
                collection=str(audit),report_sha256=sha256(read_small(audit/'report.json')),
                qacct_sha256=sha256(acct.stdout))


def successor(root, original, m, stage=None):
    old = Path(original['source_root'])
    source = root/'src'
    files = m['source_files']
    require(boot.source_pins(old) == files and sha256(canonical(files)) == boot.RECOVERY_SOURCE_DIGEST
            and PATCH.keys() <= files.keys(), 'ENV_SOURCE_BASE')
    expected = dict(files, **PATCH)
    tree = stage/'src' if stage else source
    if stage:
        tree.mkdir(mode=0o700)
        for name,digest in expected.items():
            target = tree/name
            target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            origin = (f.TOOLS.parents[1]/'src' if name in PATCH else old)/name
            raw = read_small(origin)
            require(sha256(raw) == digest, 'ENV_SOURCE_CHANGED')
            f.save(target,raw)
    require(boot.source_pins(tree) == expected, 'ENV_SOURCE_CHANGED')
    external = [pin for pin in original['bootstrap_files'] if old not in Path(pin['path']).parents]
    pins = [dict(path=str(source/name),sha256=digest) for name,digest in sorted(expected.items())]
    return checked(dict(original, source_root=str(source), bootstrap_files=pins+external,
                        log_dir=str(root/'logs')), 'field_wait_policy')


def build(root, policy, *, wait_transition=None):
    build_dir = root/'build'
    build_dir.mkdir(mode=0o700)
    digest = sha256(canonical(policy))
    f.save(build_dir/'handoff_release.h',header(policy,digest).encode()+b'\n')
    static = Path.home()/'apps/glibc-static-2.12-1.209.el6/usr/lib64'
    require(static.is_dir(), 'ENV_STATIC_LIBRARIES')
    env = dict(os.environ, LIBRARY_PATH=str(static)+(':'+os.environ['LIBRARY_PATH'] if os.environ.get('LIBRARY_PATH') else ''))
    require(policy['mode'] == field.WAIT_MODE, 'ENV_BUILD_MODE')
    if wait_transition is None:
        entry, flags = build_dir/'ai-chem-env-only', ['-DFIELD_ENV_ONLY']
    else:
        require(re.fullmatch('[0-9a-f]{64}',wait_transition), 'WAIT_RECOVERY_BINDING')
        entry, flags = build_dir/'ai-chem-handoff', []
    subprocess.run(['cc','-std=c99','-Wall','-Wextra','-Werror',*flags,'-static',
                    '-L'+str(static),'-I'+str(build_dir),str(f.TOOLS/'handoff.c'),'-o',str(entry)],
                   check=True,env=env)
    f.b.elf_interpreter(entry,static=True)
    release = dict(policy_sha256=digest, entry_sha256=sha256(read_small(entry)))
    if wait_transition is not None:
        release['transition_sha256'] = wait_transition
    f.save(root/'build.json',canonical(release))


def archived_environment(path, job, cfg, policy):
    """For independently identified original execve /proc/PID/environ captures only."""
    raw = read_small(path)
    require(raw.endswith(b'\0') and not raw.endswith(b'\0\0'), 'ENV_ARCHIVE_FORMAT')
    env = f.observed_environment(dict(environment=f.b64(raw)))
    require(env.get('JOB_ID') == cfg['job_id'] == job and env.get('JOB_NAME') == cfg['job_name']
            and env.get('PE_HOSTFILE') == cfg['pe_hostfile'] and cfg['host'] == 'node134'
            and env.get('NSLOTS') == cfg['host_slots'] == '32' and env.get('PE') == cfg['pe'] == 'mpi_32'
            and env.get('QUEUE') == cfg['queue'] == 'all.q', 'ENV_ARCHIVE_ID')
    if job == JOB:
        require(env.get('AI_CHEM_RUN_TOKEN') == TOKEN and env.get('AI_CHEM_MANIFEST_SHA256') ==
                cfg['job_arg5'] == policy['manifest_sha256'] and env.get('TMPDIR') == '/tmp/'+JOB+'.1.all.q'
                and env.get('NHOSTS') == env.get('NQUEUES') == '1', 'ENV_ARCHIVE_ID')
        field.field_environment(env,policy,cfg['script_file'],TOKEN)
    return dict(job=job, environment_sha256=sha256(raw),
                diff=f.b.environment_difference(policy['fixed_environment'], f.fixed_environment(env)))


def reconcile_history(prior, root, p, seed, tokens, old, m):
    scope = wait.recovery(prior,root,p,seed,tokens,old)
    for job,name in [('39657',m['predecessor']['token']),('39663',m['permission_failure']['token']),
                     ('39669',m['token']),(JOB,TOKEN)]:
        scope['reconciliation_'+job] = boot.fresh_terminal(root,p,job,name)
    return scope


def verified_history(prior, wr, p, seed, tokens):
    review, sample, old = wait.history(prior,p,seed,tokens)
    require(canonical(review) == read_small(wr/'reference.json'), 'WAIT_REFERENCE_CHANGED')
    raw = read_small(field.fence_path(p,field.WAIT_LEG))
    require(sha256(raw) == FENCE, 'ENV_PRIOR_FENCE')
    entry,entry_sha,path,policy_sha,token,manifest = loads(raw)['argv'][-6:]
    require(Path(entry) == wr/'build-cwd-corrected/ai-chem-handoff' and Path(path) == wr/f.WAIT_CORRECTED_POLICY
            and token == TOKEN, 'ENV_PRIOR_ID')
    os.environ.update(FIELD_ENTRY=entry,FIELD_ENTRY_SHA256=entry_sha,FIELD_POLICY=path,FIELD_POLICY_SHA256=policy_sha)
    policy = f.b.read_policy(path,policy_sha,'field_wait_policy')
    wait.verify_policy_path(wr,Path(path),policy,sample['cwd'],TOKEN)
    require(policy['reference_review_sha256'] == sha256(canonical(review)) and policy['manifest_sha256'] == manifest
            and policy['cwd'] == str(wr/'bundle') and policy['fixed_environment'] ==
            wait.wait_environment(prior,wr,sample,tokens), 'ENV_PRIOR_POLICY')
    field.verify_payload(policy)
    audit = safe_path(os.environ['WAIT_COLLECTION'])
    history = prior_failure(wr,p,policy,audit)
    m = boot.check_wait_policy(wr,p,TOKEN,policy)
    br = boot.inventory_root(wr,field.PERMISSION_LEG)
    pins_raw = read_small(br/'bootstrap-pins.candidate.json')
    require('permission_failure' in m and sha256(pins_raw) == PINS and len(loads(pins_raw)) == 185 and
            read_small(br/(field.PERMISSION_LEG+'.id')) == b'39669', 'ENV_BOOTSTRAP_ID')
    return review, sample, old, policy, history, m


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action',choices=('inspect','prepare','plan','submit','collect'))
    ap.add_argument('--env39368')
    ap.add_argument('--env39676')
    ap.add_argument('--config39676')
    ap.add_argument('--confirm-plan')
    args = ap.parse_args()
    prior = safe_path(os.environ['FIELD_ROOT'])
    wr = prior.with_name('handoff-node134-direct-wait-v3')
    root = wr.with_name('handoff-node134-direct-env-v1')
    require((prior/'logs').is_dir() and (prior.with_name('handoff-node134-script-diagnostic-v2')/'logs').is_dir(),
            'ENV_PRIOR_DEPLOYMENT')
    p, seed, tokens = f.load(prior,False)
    review, sample, old, policy, history, m = verified_history(prior,wr,p,seed,tokens)
    if args.action == 'inspect':
        site = loads(read_small(os.environ['FIELD_SITE']))
        cfg = f.spool_fields(f.pinned_record(site['config']))
        report = dict(prior_failure=history,script_39368={k:cfg[k] for k in ('job_id','script_file','njob_args','cwd')},
                      bootstrap_39669='direct Python inventory; no entry environment stored')
        if args.env39368:
            report['script_comparison_only'] = archived_environment(args.env39368,'39368',cfg,policy)
        require(bool(args.env39676) == bool(args.config39676),'ENV_ARCHIVE_PAIR')
        if args.env39676:
            entry,entry_sha,path,policy_sha,token,manifest = loads(read_small(field.fence_path(p,field.WAIT_LEG)))['argv'][-6:]
            config_raw = read_small(args.config39676)
            cfg = f.spool_fields(config_raw)
            require(cfg['script_file'] == entry and cfg['njob_args'] == '5' and cfg['cwd'] == policy['cwd']
                    and cfg['job_name'] == 'ac_'+TOKEN and cfg['job_owner'] == p['expected_owner']['name']
                    and {k:v for k,v in cfg.items() if k.startswith('job_arg')} ==
                    {'job_arg'+str(i):v for i,v in enumerate((entry_sha,path,policy_sha,TOKEN,manifest),1)},
                    'ENV_ARCHIVE_ID')
            comparison = archived_environment(args.env39676,JOB,cfg,policy)
            require(any(comparison['diff'][key] for key in ('missing','unexpected','changed')),
                    'ENV_ARCHIVE_CONTRADICTS_REJECTION')
            report['archived_direct_comparison'] = dict(comparison,config_sha256=sha256(config_raw))
        print(canonical(report).decode())
        return

    with global_lock(p['roots']['lock']):
        fence = field.fence_path(p,LEG)
        if args.action != 'collect':
            require(not os.path.lexists(fence),'FIELD_ALREADY_ARMED')
        if args.action == 'prepare':
            require(not os.path.lexists(root), 'ENV_ALREADY_PREPARED')
            stage = Path(tempfile.mkdtemp(dir=root.parent,prefix='.prepare-direct-env-'))
            try:
                (stage/'logs').mkdir(mode=0o700)
                diagnostic = successor(root,policy,m,stage)
                f.save(stage/'diagnostic-policy.json',canonical(diagnostic))
                build(stage,diagnostic)
                f.save(stage/'token',uuid.uuid4().hex.encode())
                f.save(stage/'prior.json',canonical(history))
                f.save(stage/'reference.json',canonical(review))
                stage.rename(root)
                fsync_dir(root.parent)
            finally:
                if stage.exists():
                    shutil.rmtree(stage)
            return
        require(canonical(history) == read_small(root/'prior.json') and canonical(review) == read_small(root/'reference.json'), 'ENV_PRIOR_CHANGED')
        diagnostic = successor(root,policy,m)
        require(read_small(root/'diagnostic-policy.json') == canonical(diagnostic), 'ENV_POLICY_CHANGED')
        new = read_small(root/'token').decode('ascii')
        require(re.fullmatch('[0-9a-f]{32}',new) and new not in (TOKEN,old,*tokens.values(),
                m['token'],m['permission_failure']['token'],m['predecessor']['token']), 'FIELD_TOKEN')
        spec = f.spec_for(p,diagnostic,LEG,new)
        if args.action == 'collect':
            job,fd,_ = wait.v2.receipt(root,p,diagnostic,new,LEG)
            require(job not in ('39612','39639','39657','39663','39669',JOB),'FIELD_JOB_ID_REUSED')
            collect(root,p,new,job,fd,spec,diagnostic['fixed_environment'])
            return
        accounted = {'script',field.DIAGNOSTIC_LEG,field.WAIT_LEG,*field.BOOTSTRAP_LEGS}
        for leg in field.FIELD_LEGS:
            if leg not in accounted:
                field.guard_field_leg(p,leg)
        require(not list((root/'logs').iterdir()), 'WAIT_LOGS_EXIST')
        confirmation = command_digest(spec)
        if args.action == 'plan':
            reconciliation = boot.fresh_terminal(root,p,JOB,TOKEN)
            print('Verified prior terminal accounting and absence:',reconciliation['directory'])
            print(shlex.join(spec.argv))
            print('Diagnostic plan SHA256:',confirmation)
            return
        require(args.confirm_plan == confirmation,'FIELD_OPERATOR_CONFIRMATION')
        scope = reconcile_history(prior,root,p,seed,tokens,old,m)
        f._admit_and_dispatch_locked(root,p,LEG,new,spec,dict(scope,prior=history,plan_sha256=confirmation))


def collect(root,p,token,job,fence,spec,expected):
    audit = Path(tempfile.mkdtemp(dir=root,prefix='collection-'))
    accounting = wait.v2.query(p,audit,'qacct',['-j',job],'qacct')
    info = wait.v2.accounting(accounting,p,job,token)
    wait.v2.verify_absent(p,audit,job,token)
    raw = read_small(root/'logs'/(token+'.measurement'))
    f.save(audit/'measurement',raw)
    record = loads(raw)
    require(all(record.get(k) == v for k,v in dict(job_id=job,host='node134',token=token,
            entry_sha256=spec.argv[-5],policy_sha256=spec.argv[-3],manifest_sha256=spec.argv[-1],
            scientific_gate='PENDING',dispatch_allowed=False).items()), 'ENV_MEASUREMENT_ID')
    diff = record['fixed_environment_diff']
    missing, unexpected, changed = (set(diff[k]) for k in ('missing','unexpected','changed'))
    require(missing <= expected.keys() and changed <= expected.keys() and missing.isdisjoint(changed)
            and unexpected.isdisjoint(expected) and diff['expected_count'] == len(expected)
            and diff['observed_count'] == len(expected)-len(missing)+len(unexpected)
            and all(set(pair) == {'expected','observed'} for pair in diff['changed'].values())
            and len(record['allocation_sha256']) == 3 and all(re.fullmatch('[a-f0-9]{64}',v)
            for v in record['allocation_sha256']), 'ENV_DIAGNOSTIC_INCOMPLETE')
    differences = bool(missing or unexpected or changed)
    require((record['check'],record['issue']) == (('REJECTED','BOUNDARY_ENV_CHANGED') if differences else
            ('MEASURED','BOUNDARY_HANDOFF_UNVERIFIED')), 'ENV_DIAGNOSTIC_INCOMPLETE')
    f.save(audit/'result.json',canonical(dict(job=job,fence_sha256=fence,measurement_sha256=sha256(raw),
            validator_check=record['check'],validator_issue=record['issue'],dispatch_allowed=False,
            accounting_failed=info.get('failed'),accounting_exit=info.get('exit_status'),
            fixed_environment_diff=diff, scientific_gate='PENDING')))
    print(audit/'result.json')


if __name__ == '__main__':
    try:
        main()
    except (InputError,OSError,ValueError,KeyError,TypeError,subprocess.CalledProcessError) as error:
        sys.exit('STOP '+str(error))
