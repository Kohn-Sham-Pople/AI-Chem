"""Operator-only node134 waitpid rehearsal. No action can authorize science."""
import argparse
import os
from pathlib import Path
import re
import shlex
import stat
import sys
import tempfile
import uuid

import field_diagnostic as v2
import field_rehearsal as f
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import read_small, safe_path, write_new
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import field
from ai_chem_input.submission.models import checked, DispatchOutcome

JOB = '39639'
LEG = field.WAIT_LEG


def history(prior, p, seed, tokens):
    old = prior.with_name('handoff-node134-script-diagnostic-v2')
    policy, token = v2.deployment(old, seed, tokens)
    first, first_digest, _ = v2.receipt(prior, p, seed, tokens['script'], 'script')
    job, digest, spec = v2.receipt(old, p, policy, token, v2.LEG)
    require((first, job) == ('39612', JOB), 'WAIT_PRIOR_ID')
    for leg in ('script', v2.LEG):
        require(not os.path.lexists(field.fence_path(p,leg).with_suffix('.terminal')), 'WAIT_PRIOR_ACCEPTANCE')
    require(loads(read_small(field.fence_path(p,v2.LEG)))['prior_fence_sha256'] == first_digest, 'FIELD_FENCE')
    audit = old/'collection-t4bm3lfs'
    index_raw = read_small(audit/'digests.json')
    index = loads(index_raw)
    names = {'result.json','qacct.stdout','qacct.stderr','qacct.json','joined.stdout'}
    require(index['fence_sha256'] == digest and set(index['files']) == names, 'WAIT_CAPTURE_INDEX')
    data = {k:read_small(audit/k,8*1024*1024) for k in names}
    require(all(sha256(v) == index['files'][k] for k,v in data.items())
            and data['joined.stdout'] == read_small(old/'logs'/(token+'.out')), 'WAIT_CAPTURE_CHANGED')
    outcome = DispatchOutcome(**loads(data['qacct.json']),stdout=data['qacct.stdout'],stderr=data['qacct.stderr'])
    result = v2.examine(old,p,policy,token,job,spec,outcome,data['joined.stdout'])
    require(result == loads(data['result.json']) and result['issues'] ==
            ['DIAG_HOOK_CONFLICT','DIAG_ACCOUNTING_EXIT_MISMATCH'] and result['allocation'] ==
            result['scheduler_identity'] == result['observer'] == 'VERIFIED' and result['observer_exit'] == 0
            and set(result['exec_environment'].values()) == set(result['shell_environment'].values()) == {'MATCH'}
            and result['startup_hook'] == 'EXECUTED' and result['startup_condition'] == 'NO_MATCH'
            and result['shell_exit'] == result['terminal_marker'] == 73 and result['accounting_exit'] ==
            result['accounting_failed'] == 0, 'WAIT_PRIOR_RESULT')
    issues = []
    rows = v2.records(data['joined.stdout'],job,token,policy['manifest_sha256'],issues)
    require(not issues, 'WAIT_CAPTURE_CHANGED')
    sample = loads(rows['OBSERVER'][0])['measurement']
    review = checked(dict(schema_version=3,kind='ordinary_script_exit_review',cluster_id=p['cluster_id'],
        cluster_epoch=p['cluster_epoch'],owner=p['expected_owner']['name'],site_sha256=os.environ['FIELD_SITE_SHA256'],
        host='node134',queue='all.q',pe='mpi_32',slots=32,scheduler='OGE 6.2u7',script_job=first,
        diagnostic_job=job,script_fence_sha256=first_digest,diagnostic_fence_sha256=digest,
        collection_index_sha256=sha256(index_raw),result_sha256=sha256(data['result.json']),
        joined_sha256=sha256(data['joined.stdout']),accounting_sha256=sha256(data['qacct.stdout']),
        startup_operand=None,startup_condition='NO_MATCH',payload_job_script='MATCH',shell_exit=73,
        accounting_exit=0,accounting_failed=0,independent_exit=None,acceptance='FAILED',scientific_gate='PENDING',
        finding='ordinary_script_shell_accounting_disagreement'), 'field_site_exit_review')
    return review, sample, token


def setup(root, review):
    root.mkdir(mode=0o700)
    for name in ('bundle','bundle/provenance','logs','build'):
        (root/name).mkdir(mode=0o700)
    for name, digest in field.WAIT_FILES.items():
        directory = f.TOOLS if name.endswith('/observe_field.py') else f.TOOLS/'wait_v3'
        raw = read_small(directory/Path(name).name)
        require(sha256(raw) == digest, 'WAIT_SOURCE_CHANGED')
        write_new(root/'bundle'/name, raw, executable=name == 'run.sh')
    f.save(root/'bundle/provenance/manifest.json',canonical(field.WAIT_MANIFEST))
    f.save(root/'reference.json',canonical(review))
    f.save(root/'token',uuid.uuid4().hex.encode())


def recovery(prior, root, p, seed, tokens, previous_token):
    scope = v2.reconcile(prior,root,p,seed,tokens['script'])
    audit = Path(tempfile.mkdtemp(dir=root,prefix='reconcile-39639-'))
    raw = v2.query(p,audit,'qacct',['-j',JOB],'qacct')
    info = v2.accounting(raw,p,JOB,previous_token)
    require((info.get('failed'),info.get('exit_status')) == ('0','0'), 'WAIT_PRIOR_ACCOUNTING')
    v2.verify_absent(p,audit,JOB,previous_token)
    decision = canonical(dict(job=JOB,token=previous_token,terminal=True,acceptance='FAILED',
                              qacct_sha256=sha256(raw.stdout),reference_sha256=sha256(read_small(root/'reference.json'))))
    f.save(audit/'result.json',decision)
    return dict(scope,second_reconciliation=str(audit/'result.json'),second_sha256=sha256(decision))


def submit(prior, root, p, seed, tokens, policy, token, previous_token, confirmation):
    with global_lock(p['roots']['lock']):
        require(confirmation == token, 'FIELD_OPERATOR_CONFIRMATION')
        require(not os.path.lexists(field.fence_path(p,LEG)), 'FIELD_ALREADY_ARMED')
        acquired = any(os.path.lexists(field.fence_path(p,leg)) for leg in field.BOOTSTRAP_LEGS)
        if acquired:
            from bootstrap_inventory import check_wait_policy, fresh_terminal, acquisition_leg
            inventory = check_wait_policy(root,p,token,policy)
        for leg in field.FIELD_LEGS:
            if leg not in ('script',v2.LEG,*field.BOOTSTRAP_LEGS):
                field.guard_field_leg(p,leg)
        require(not list((root/'logs').iterdir()), 'WAIT_LOGS_EXIST')
        field.verify_payload(policy)
        spec = f.spec_for(p,policy,LEG,token)
        scope = recovery(prior,root,p,seed,tokens,previous_token)
        if acquired and inventory['version'] == 2:
            previous = inventory['predecessor']
            scope['reconciliation_39657'] = fresh_terminal(root,p,previous['job'],previous['token'])
            if 'permission_failure' in inventory:
                prior_failure = inventory['permission_failure']
                scope['reconciliation_39663'] = fresh_terminal(root,p,prior_failure['job'],prior_failure['token'])
            acquisition_root = Path(inventory['cwd']).parent
            job = read_small(acquisition_root/(acquisition_leg(inventory)+'.id')).decode('ascii')
            label = 'reconciliation_bootstrap_v3' if 'permission_failure' in inventory else 'reconciliation_bootstrap_v2'
            scope[label] = fresh_terminal(root,p,job,inventory['token'])
        f._admit_and_dispatch_locked(root,p,LEG,token,spec,scope)


def startup_record(sample, job, token, manifest):
    start = sample['startup']
    require(type(start) is list and len(start) == 8 and start[:4] ==
            [str(sample['pid']),job,token,manifest], 'WAIT_STARTUP_IDENTITY')
    zero, present, script, decision = start[4:]
    require(isinstance(zero,str) and zero and present in ('','x') and isinstance(script,str)
            and (present or not script), 'WAIT_STARTUP_RECORD')
    expected = zero == './run.sh' or bool(script and zero == script)
    require(decision == ('MATCH' if expected else 'NO_MATCH'), 'WAIT_STARTUP_PREDICATE')
    return dict(operand=zero,job_script=script if present else None,condition=decision)


def read_exit(logs, identity, measurement):
    token = identity['token']
    names = {p.name for p in logs.glob(token+'.exit*')}
    require(names, 'WAIT_RECEIPT_MISSING')
    require(names == {token+'.exit.json'}, 'WAIT_RECEIPT_AMBIGUOUS')
    path = safe_path(logs/(token+'.exit.json'))
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_uid == os.getuid()
            and stat.S_IMODE(st.st_mode) == 0o600, 'WAIT_RECEIPT_FILE')
    raw = read_small(path,8192)
    receipt = checked(loads(raw),'field_wait_receipt')
    require(all(receipt[k] == v for k,v in identity.items()) and receipt['allocation_sha256'] ==
            measurement['allocation_sha256'], 'WAIT_RECEIPT_IDENTITY')
    word, value, kind = receipt['wait_status'], receipt['value'], receipt['kind']
    if kind == 'supervisor_failure':
        require(word == value == -1, 'WAIT_STATUS')
    else:
        require(receipt['child_pid'] > 0 and receipt['child_pid'] != receipt['supervisor_pid'] and word >= 0,
                'WAIT_STATUS')
        if kind == 'exited':
            require(os.WIFEXITED(word) and os.WEXITSTATUS(word) == value and word == value << 8,'WAIT_STATUS')
        else:
            require(os.WIFSIGNALED(word) and os.WTERMSIG(word) == value and 0 < value < 65 and word < 256,
                    'WAIT_STATUS')
    return receipt,raw


def compare_exit(receipt, account):
    if receipt['kind'] != 'exited' or account is None:
        return 'UNKNOWN'
    return 'AGREES' if receipt['value'] == account else 'MISMATCH'


def collect(root, p, policy, token, ordinary, *, leg=LEG):
    require(leg in (LEG,field.WAIT_RECOVERY_LEG), 'WAIT_COLLECTION_SCOPE')
    job, fence_digest, spec = v2.receipt(root,p,policy,token,leg)
    previous = ('39612',JOB,'39657','39663','39669','39676','39677') if leg == field.WAIT_RECOVERY_LEG else ('39612',JOB)
    require(job not in previous, 'FIELD_JOB_ID_REUSED')
    audit = Path(tempfile.mkdtemp(dir=root,prefix='collection-'))
    print('Collection:',audit)
    outcome = v2.query(p,audit,'qacct',['-j',job],'qacct')
    issues = []
    report = dict(schema_version=3,job=job,token=token,fence_sha256=fence_digest,scheduler_identity='UNVERIFIED',
                  accounting_failed=None,accounting_exit=None,process_exit='UNMEASURED',value=None,
                  comparison='UNKNOWN',payload='UNVERIFIED',scientific_gate='PENDING',issues=issues)
    try:
        info = v2.accounting(outcome,p,job,token)
        report['scheduler_identity'] = 'VERIFIED'
        for key,target in [('failed','accounting_failed'),('exit_status','accounting_exit')]:
            require(re.fullmatch('[0-9]{1,3}',info.get(key,'')), 'FIELD_ACCOUNTING_STATUS')
            report[target] = int(info[key])
        if report['accounting_failed'] != 0:
            issues.append('WAIT_SCHEDULER_FAILURE')
    except InputError as error:
        issues.append(error.code)
    logs = root/'logs'
    receipt = None
    args = spec.argv[-5:]
    identity = dict(job=job,token=token,entry_sha256=args[0],policy_sha256=args[2],manifest_sha256=args[4])
    try:
        mraw = read_small(logs/(token+'.measurement'))
        f.save(audit/'measurement',mraw)
        measurement = loads(mraw)
        identity['measurement_sha256'] = sha256(mraw)
        require(isinstance(measurement,dict), 'WAIT_VALIDATION_INCOMPLETE')
        if measurement.get('check') == 'REJECTED':
            report['process_exit'] = 'VALIDATOR_REJECTED'
        require(all(measurement.get(k) == v for k,v in dict(job_id=job,token=token,mode=field.WAIT_MODE,
                policy_sha256=args[2],manifest_sha256=args[4],host='node134',scientific_gate='PENDING',
                dispatch_allowed=False,check='MEASURED').items()), 'WAIT_VALIDATION_INCOMPLETE')
        receipt, receipt_raw = read_exit(logs,identity,measurement)
        f.save(audit/'exit.json',receipt_raw)
        process = receipt['kind'].upper()
        if receipt['kind'] == 'exited':
            process = 'EXIT_ZERO' if receipt['value'] == 0 else 'EXIT_NONZERO'
        report.update(process_exit=process,value=receipt['value'],receipt_sha256=sha256(receipt_raw),
                      comparison=compare_exit(receipt,report['accounting_exit']))
        if receipt['kind'] != 'exited' or receipt['value'] != 73:
            issues.append('WAIT_UNEXPECTED_CHILD_STATUS')
        if report['comparison'] == 'MISMATCH':
            issues.append('WAIT_ACCOUNTING_DISAGREEMENT')
    except (InputError,OSError,KeyError,TypeError,ValueError) as error:
        issues.append(getattr(error,'code','WAIT_INCOMPLETE'))
    try:
        raw = read_small(logs/(token+'.out'))
        f.save(audit/'joined.stdout',raw)
        rows = [line for line in raw.splitlines(keepends=True) if line.startswith(b'FIELD_WAIT_V3')]
        require(len(rows) == 1 and rows[0].startswith(b'FIELD_WAIT_V3 ') and rows[0].endswith(b'\n'),
                'WAIT_OBSERVER_COUNT')
        sample = loads(rows[0][14:])
        require(receipt and (sample['job'],sample['token'],sample['manifest'],sample['pid'],sample['ppid']) ==
                (job,token,args[4],receipt['child_pid'],receipt['supervisor_pid']), 'WAIT_OBSERVER_IDENTITY')
        r = sample['measurement']
        require(sample['operand'] == r['zero'] == './run.sh' and r['first_command'] == 'explicit_payload_v3'
                and re.fullmatch(r'[0-9]+\.[0-9]+\S*',sample['bash_version']), 'WAIT_PAYLOAD')
        f.verify_allocation(root,p,policy,token,leg,job,spec,r)
        env = f.verify_observation(policy,token,leg,job,r)
        require((sample['job_script_present'],sample['job_script']) ==
                ('x' if 'JOB_SCRIPT' in env else '',env.get('JOB_SCRIPT','')), 'WAIT_PAYLOAD')
        v2.observer_metadata(r)
        stdio = r['fds']
        require(stdio['0']['target'] == '/dev/null' and all(stdio[k]['target'] == str(logs/(token+'.out'))
                for k in ('1','2')) and (stdio['1']['device'],stdio['1']['inode']) ==
                (stdio['2']['device'],stdio['2']['inode']), 'FIELD_STDIO_DIFFERENCE')
        # Preserve exact comparisons; job-specific values legitimately differ.
        dimensions = ('argv','zero','shell','flags','cwd','limits','signals','fds','umask','path',
                      'environment','pe_hostfile','machines','wrapper','wrapper_sha256','cache_sha256',
                      'loader','resolved_libraries','file_hashes','script_sha256')
        comparison = {k:dict(equal=ordinary[k] == r[k],ordinary_sha256=sha256(canonical(ordinary[k])),
                             direct_sha256=sha256(canonical(r[k]))) for k in dimensions}
        f.save(audit/'ordinary-comparison.json',canonical(dict(reference_sha256=policy['reference_review_sha256'],
                                                               dimensions=comparison)))
        report.update(payload='VERIFIED',startup=startup_record(sample,job,token,args[4]),
                      payload_operand=sample['operand'],payload_job_script=env.get('JOB_SCRIPT'))
    except (InputError,OSError,KeyError,TypeError,ValueError,AttributeError,IndexError) as error:
        issues.append(getattr(error,'code','WAIT_OBSERVER_INCOMPLETE'))
    checked(report,'field_wait_result')
    f.save(audit/'report.json',canonical(report))
    print(canonical(report).decode())
    require(not issues, 'WAIT_COLLECTION_REJECTED')


CANDIDATE = 'policy.candidate.json'
CORRECTION = 'policy.cwd-correction.json'
CWD_FIELDS = ('SGE_O_WORKDIR', 'SGE_CWD_PATH')


def wait_environment(prior, root, sample, tokens):
    """Derive fixed values from the verified ordinary-script payload observation."""
    old = prior.with_name('handoff-node134-script-diagnostic-v2')
    require(sample['cwd'] == str(old/'bundle'), 'WAIT_HISTORICAL_CWD')
    env = f.observed_environment(sample)
    fixed = f.fixed_environment(env)
    # Look for aliases of the archived per-job values, including inside path lists.
    markers = (str(old), str(prior), sample['tmpdir'], sample['zero'],
               str(Path(env['PE_HOSTFILE']).parent), env['AI_CHEM_MANIFEST_SHA256'],
               env['AI_CHEM_RUN_TOKEN'], *tokens.values())
    for key, value in fixed.items():
        if key in CWD_FIELDS:
            require(value == sample['cwd'], 'WAIT_SUBMIT_CWD', key)
            fixed[key] = str(root/'bundle')
        else:
            require(not any(marker in value for marker in markers)
                    and not re.search(r'(?<![0-9])(?:39612|39639)(?![0-9])',value),
                    'WAIT_STALE_FIXED_ENV', key)
    return fixed


def legacy_candidate(policy, historical_cwd):
    fixed = dict(policy['fixed_environment'])
    require(all(key in fixed for key in CWD_FIELDS), 'WAIT_CORRECTION_SCOPE')
    fixed['SGE_CWD_PATH'] = historical_cwd
    return canonical(dict(policy, fixed_environment=fixed))


def correction_record(policy, historical_cwd, token):
    return canonical(dict(original_sha256=sha256(legacy_candidate(policy,historical_cwd)),
                          corrected_sha256=sha256(canonical(policy)), token=token,
                          reference_sha256=policy['reference_review_sha256'],
                          changed_field='fixed_environment.SGE_CWD_PATH'))


def correct_candidate(root, p, policy, historical_cwd, token, original_digest):
    # The sole writer and dispatch share the Controller lock. Publish the digest
    # first so an interruption can resume only the identical correction.
    with global_lock(p['roots']['lock']):
        require(not os.path.lexists(field.fence_path(p,LEG)), 'FIELD_ALREADY_ARMED')
        raw = read_small(root/CANDIDATE)
        require(sha256(raw) == original_digest, 'WAIT_ORIGINAL_DIGEST')
        require(raw == legacy_candidate(policy,historical_cwd), 'WAIT_ORIGINAL_CANDIDATE')
        receipt = root/CORRECTION
        target = root/f.WAIT_CORRECTED_POLICY
        record = correction_record(policy,historical_cwd,token)
        if os.path.lexists(receipt):
            require(read_small(receipt) == record, 'WAIT_CORRECTION_RECORD')
        else:
            require(not os.path.lexists(target), 'WAIT_CORRECTION_ORPHAN')
            f.save(receipt,record)
        if os.path.lexists(target):
            require(read_small(target) == canonical(policy), 'WAIT_CORRECTION_CHANGED')
        else:
            f.save(target,canonical(policy))
        print(record.decode())


def verify_policy_path(root, path, policy, historical_cwd, token):
    if path == root/f.WAIT_CORRECTED_POLICY:
        require(read_small(root/CORRECTION) == correction_record(policy,historical_cwd,token)
                and read_small(root/CANDIDATE) == legacy_candidate(policy,historical_cwd)
                and read_small(path) == canonical(policy), 'WAIT_CORRECTION_CHANGED')
    else:
        require(path == root/CANDIDATE and not os.path.lexists(root/CORRECTION)
                and not os.path.lexists(root/f.WAIT_CORRECTED_POLICY), 'FIELD_PAIR_SCOPE')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action',choices=('setup','candidate','correct-candidate','plan','submit','collect'))
    ap.add_argument('--confirm-token')
    ap.add_argument('--original-sha256',help='digest of the existing candidate for correct-candidate')
    args = ap.parse_args()
    require((args.action == 'correct-candidate') == (args.original_sha256 is not None), 'WAIT_ORIGINAL_DIGEST')
    prior = safe_path(os.environ['FIELD_ROOT'])
    root = safe_path(prior.with_name('handoff-node134-direct-wait-v3'))
    require(prior != root, 'FIELD_ROOT')
    p, seed, tokens = f.load(prior,False)
    review, sample, old_token = history(prior,p,seed,tokens)
    if args.action == 'setup':
        setup(root,review)
        return
    require(read_small(root/'reference.json') == canonical(review), 'WAIT_REFERENCE_CHANGED')
    token = read_small(root/'token').decode('ascii')
    require(re.fullmatch('[0-9a-f]{32}',token) and token not in (*tokens.values(),old_token), 'FIELD_TOKEN')
    base = dict(seed,mode=field.WAIT_MODE,cwd=str(root/'bundle'),log_dir=str(root/'logs'),
                script_sha256=field.WAIT_FILES['run.sh'],manifest_sha256=sha256(canonical(field.WAIT_MANIFEST)),
                reference_review_sha256=sha256(canonical(review)))
    field.verify_payload(base)
    if args.action != 'collect':
        fixed = wait_environment(prior,root,sample,tokens)
    if args.action in ('candidate','correct-candidate'):
        acquired = any(os.path.lexists(field.fence_path(p,leg)) for leg in field.BOOTSTRAP_LEGS)
        if args.action == 'correct-candidate':
            require(os.path.lexists(field.fence_path(p,field.PERMISSION_LEG)), 'BOOTSTRAP_TRANSITION')
        if acquired:
            from bootstrap_inventory import transition
            pins_path, _, _ = transition(root,p,token,base['reference_review_sha256'])
            require(Path(os.environ['FIELD_BOOTSTRAP_PINS']) == pins_path and
                    os.environ.get('FIELD_BOOTSTRAP_PINS_SHA256') == sha256(read_small(pins_path)),
                    'BOOTSTRAP_REVIEW_PIN')
        policy = f.candidate_policy(base,sample)
        if acquired:
            from bootstrap_inventory import check_wait_policy
            check_wait_policy(root,p,token,policy)
        policy['fixed_environment'] = fixed
        checked(policy,'field_wait_policy')
        if args.action == 'correct-candidate':
            correct_candidate(root,p,policy,sample['cwd'],token,args.original_sha256)
        else:
            f.save(root/CANDIDATE,canonical(policy))
        return
    path = Path(os.environ['FIELD_POLICY'])
    require(path in (root/CANDIDATE,root/f.WAIT_CORRECTED_POLICY), 'FIELD_PAIR_SCOPE')
    policy = f.b.read_policy(str(path),os.environ['FIELD_POLICY_SHA256'],'field_wait_policy')
    if path == root/f.WAIT_CORRECTED_POLICY:
        require(os.path.lexists(field.fence_path(p,field.PERMISSION_LEG)), 'BOOTSTRAP_TRANSITION')
    verify_policy_path(root,path,policy,sample['cwd'],token)
    if args.action != 'collect':
        require(policy['fixed_environment'] == fixed, 'WAIT_FIXED_ENV_CHANGED')
    require(all(policy[k] == v for k,v in base.items() if k != 'executables') and
            policy['executables']['rsh'] == base['executables']['rsh'], 'FIELD_PAIR_SCOPE')
    if args.action == 'plan':
        if any(os.path.lexists(field.fence_path(p,leg)) for leg in field.BOOTSTRAP_LEGS):
            from bootstrap_inventory import check_wait_policy
            check_wait_policy(root,p,token,policy)
        require(not os.path.lexists(field.fence_path(p,LEG)), 'FIELD_ALREADY_ARMED')
        print(shlex.join(f.spec_for(p,policy,LEG,token).argv))
        print('Operator token:',token)
    elif args.action == 'submit':
        submit(prior,root,p,seed,tokens,policy,token,old_token,args.confirm_token)
    else:
        collect(root,p,policy,token,sample)


if __name__ == '__main__':
    try:
        main()
    except (InputError,OSError,ValueError,KeyError,TypeError) as error:
        sys.exit('STOP '+str(error))
