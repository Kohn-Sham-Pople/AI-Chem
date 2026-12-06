"""One ordinary-script diagnostic for the terminal, rejected v1 job 39612."""
import argparse
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile
import uuid

import field_rehearsal as rehearsal
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import private_dir, read_small, safe_path, write_new
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import boundary, field
from ai_chem_input.submission.admission import check_inventory_defaults, inventory_args, qstat_defaults, successful
from ai_chem_input.submission.models import checked
from ai_chem_input.submission.runner import BoundedRunner
from ai_chem_input.submission.sge import command, command_digest, fields, parse_qstat, reservation_fields

LEG = field.DIAGNOSTIC_LEG
PRIOR_JOB = '39612'
MODE = 'node134_script_diagnostic_v2'
SOURCE = Path(__file__).resolve().parent/'diagnostic_v2'
FILES = {
    'run.sh': 'aa30eb9bca3d00154a4df2899c6d941f5a778ae4711573c9c3396f1403f860f4',
    'provenance/observe_field.sh': '70adb0e1ca89773fed0e444d7921c6b5282dbdd2370e95e80f11f1df4f3fb908',
    'provenance/observer_v2.py': '8f8d4f5bbb949e623bc08e16bef5fcf25ed7e06741ca7462c7ce6eab049f16d3',
    'provenance/observe_field.py': field.FILES['provenance/observe_field.py'],
}
save = rehearsal.save


def manifest(seed):
    python_line = os.fsencode(seed['python']['path']) + b'\n'
    pins = dict(FILES, **{'provenance/python.path': sha256(python_line)})
    return checked(dict(schema_version=2, mode=MODE, files=pins, python=seed['python']),
                   'field_diagnostic_manifest')


def setup(root, seed):
    expected = manifest(seed)
    root.mkdir(mode=0o700)
    for directory in ('bundle', 'bundle/provenance', 'logs'):
        (root/directory).mkdir(mode=0o700)
    for name, digest in expected['files'].items():
        basename = Path(name).name
        if basename == 'python.path':
            raw = os.fsencode(seed['python']['path']) + b'\n'
        else:
            directory = SOURCE.parent if basename == 'observe_field.py' else SOURCE
            raw = read_small(directory/basename)
        require(sha256(raw) == digest, 'DIAG_SOURCE_CHANGED')
        write_new(root/'bundle'/name, raw, executable=name == 'run.sh')
    save(root/'bundle/provenance/manifest.json', canonical(expected))
    save(root/'token', uuid.uuid4().hex.encode('ascii'))


def deployment(root, seed, tokens):
    bundle = boundary.trusted_path(str(root/'bundle'), (0, os.getuid()))
    private_dir(root)
    private_dir(root/'logs')
    expected = manifest(seed)
    raw = read_small(bundle/'provenance/manifest.json')
    require(raw == canonical(expected) and {str(f.relative_to(bundle)) for f in bundle.rglob('*')}
            == set(expected['files']) | {'provenance', 'provenance/manifest.json'}, 'DIAG_MANIFEST')
    for name, digest in expected['files'].items():
        boundary.verify_pin(dict(path=str(bundle/name), sha256=digest), owners=(0, os.getuid()))
    token = read_small(root/'token').decode('ascii')
    require(re.fullmatch('[a-f0-9]{32}', token) and token not in tokens.values(), 'FIELD_TOKEN')
    return dict(seed, mode=MODE, cwd=str(bundle), log_dir=str(root/'logs'),
                script_sha256=FILES['run.sh'], manifest_sha256=sha256(raw)), token


def receipt(root, p, policy, token, leg):
    fence = field.fence_path(p, leg)
    raw = read_small(fence)
    intent = loads(raw)
    spec = rehearsal.spec_for(p, policy, leg, token)
    require((intent['token'], intent['root'], intent['argv'], intent['command_digest'], intent['site_sha256'])
            == (token, str(root), list(spec.argv), command_digest(spec), os.environ['FIELD_SITE_SHA256']),
            'FIELD_FENCE')
    require(p['scheduler_rqs_evidence'] and p['dialect_evidence'] and
            intent['rqs_sha256'] == p['scheduler_rqs_evidence']['sha256'] and
            intent['dialect_sha256'] == p['dialect_evidence']['sha256'], 'DIAG_PROOF_CHANGED')
    job = read_small(root/(leg+'.id')).decode('ascii')
    require(re.fullmatch('[1-9][0-9]*', job) and read_small(root/(leg+'.qsub.stdout')).strip() == job.encode()
            and not read_small(root/(leg+'.qsub.stderr')).strip(), 'FIELD_JOB_ID')
    return job, sha256(raw), spec


def query(p, directory, kind, args, name):
    outcome = BoundedRunner(p).query(command(p, kind, directory, args))
    rehearsal.persist_query(directory, name, outcome)
    return outcome


def accounting(outcome, p, job, token):
    require(successful(outcome) and not outcome.stderr.strip(), 'FIELD_ACCOUNTING_PENDING')
    info = fields(outcome.stdout)
    identity = dict(jobnumber=job, jobname='ac_'+token, owner=p['expected_owner']['name'],
                    qname='all.q', hostname='node134', granted_pe='mpi_32', slots='32')
    require(all(info.get(k) == v for k, v in identity.items())
            and info.get('pe_taskid', 'NONE') in ('NONE', 'undefined')
            and info.get('taskid', 'undefined') == 'undefined'
            and reservation_fields(info, accounting=True)['ar_status'] == 'non_ar', 'FIELD_ACCOUNTING_IDENTITY')
    return info


def verify_listing(listing, job, token, owner):
    require(successful(listing) and not listing.stderr.strip() and all(
        row['job_id'] != job and row['name'] != 'ac_'+token
        for row in parse_qstat(listing.stdout, owner, require_full_inventory=True)), 'DIAG_PRIOR_ACTIVE')


def verify_missing_detail(detail, job):
    require(detail.spawn_status == 'PROCESS_STARTED' and detail.returncode == 1 and not detail.timed_out
            and not detail.output_overflow and not detail.stdout.strip() and
            re.fullmatch(rb'Following jobs do not exist:\s*'+job.encode('ascii'), detail.stderr.strip()), 'DIAG_PRIOR_UNCERTAIN')


def verify_absent(p, audit, job, token):
    check_inventory_defaults(qstat_defaults(p))
    owner = p['expected_owner']['name']
    verify_listing(query(p,audit,'qstat',inventory_args(owner),'active'),job,token,owner)
    verify_missing_detail(query(p,audit,'qstat',['-j',job],'detail'),job)


def reconcile(prior, root, p, seed, token):
    job, digest, _ = receipt(prior, p, seed, token, 'script')
    require(job == PRIOR_JOB and not os.path.lexists(field.fence_path(p, 'script').with_suffix('.terminal')),
            'DIAG_PRIOR_FENCE')
    log = read_small(prior/'logs'/(token+'.out'))
    require(log and not any(line.startswith(b'FIELD_V1 ') for line in log.splitlines()), 'DIAG_PRIOR_OUTPUT')
    audit = Path(tempfile.mkdtemp(dir=root, prefix='reconciliation-'))
    acct = query(p, audit, 'qacct', ['-j', job], 'qacct')
    info = accounting(acct, p, job, token)
    require((info.get('failed'), info.get('exit_status')) == ('0', '0'), 'DIAG_PRIOR_ACCOUNTING')
    verify_absent(p, audit, job, token)
    save(audit/'result.json', canonical(dict(job=job, token=token, terminal=True, acceptance='FAILED',
         expected_exit_status=73, accounting_exit_status=0, field_v1_count=0, prior_log_sha256=sha256(log),
         prior_fence_sha256=digest)))
    return dict(site_sha256=os.environ['FIELD_SITE_SHA256'], prior_fence_sha256=digest,
                reconciliation=str(audit/'result.json'), reconciliation_sha256=sha256(read_small(audit/'result.json')))


def submit(prior, root, p, seed, tokens, confirm):
    with global_lock(p['roots']['lock']):
        policy, token = deployment(root, seed, tokens)
        require(confirm == token, 'FIELD_OPERATOR_CONFIRMATION')
        require(not os.path.lexists(field.fence_path(p, LEG)), 'FIELD_ALREADY_ARMED')
        for leg in field.FIELD_LEGS:
            if leg != 'script':
                field.guard_field_leg(p, leg)
        require(not os.path.lexists(root/'logs'/(token+'.out')), 'FIELD_OUTPUT_EXISTS')
        scope = reconcile(prior, root, p, seed, tokens['script'])
        spec = rehearsal.spec_for(p, policy, LEG, token)
        rehearsal._admit_and_dispatch_locked(root, p, LEG, token, spec, scope)


RECORDS = {'SHELL': 11, 'OBSERVER': 1, 'OBSERVER_RC': 1, 'DELAY_RC': 1, 'TERMINAL': 1, 'EXIT': 1}
STATES = ('MATCH', 'ABSENT', 'DIFFERENT')


def records(data, job, token, digest, issues):
    found = {}
    invalid = set()
    order = []
    pids = set()
    lines = data.split(b'\n')
    tail = lines.pop()
    if tail.startswith(b'FIELD_D2'):
        issues.append('DIAG_RECORD_TRUNCATED')
        header = tail.split(b'\t', 2)
        if len(header) >= 2:
            invalid.add(os.fsdecode(header[1]))
    for line in lines:
        if not line.startswith(b'FIELD_D2'):
            continue
        parts = os.fsdecode(line).split('\t')
        name = parts[1] if len(parts) >= 2 else ''
        if (parts[0] != 'FIELD_D2' or name not in RECORDS or len(parts) != 6 + RECORDS[name]
                or parts[2:5] != [job, token, digest] or not re.fullmatch('[1-9][0-9]*', parts[5])):
            issues.append('DIAG_RECORD_INVALID')
            invalid.add(name)
            continue
        pids.add(parts[5])
        if name in found:
            issues.append('DIAG_RECORD_DUPLICATE')
            invalid.add(name)
        found[name] = parts[6:]
        order.append(name)
    if len(pids) > 1 or list(dict.fromkeys(order)) != [name for name in RECORDS if name in found]:
        issues.append('DIAG_RECORD_SEQUENCE')
        return {}
    for name in invalid:
        found.pop(name, None)
    for name in RECORDS:
        if name not in found:
            issues.append('DIAG_MISSING_'+name)
    return found


def observer_metadata(r):
    # Validate the ancillary measurements retained for independent review.
    require(isinstance(r['limits'], str) and r['limits'].startswith('Limit')
            and re.fullmatch('[0-7]{3,4}', r['umask'])
            and len(r['signals']) == 3 and {line.split(':')[0] for line in r['signals']}
            == {'SigBlk','SigIgn','SigCgt'} and all(re.fullmatch(r'Sig(Blk|Ign|Cgt):\s*[0-9a-fA-F]+', line)
                                                   for line in r['signals']), 'DIAG_SHELL_METADATA')
    require(r['resolved_libraries'] and rehearsal.decode(r['loader_list']).strip()
            and all(re.fullmatch('[0-9a-f]{64}', digest) for digest in r['file_hashes'].values())
            and set(r['resolved_libraries'].values()) | {r['shell'],r['loader'],r['wrapper_shell']}
            <= r['file_hashes'].keys(), 'DIAG_LOADER_METADATA')
    for number, fd in r['fds'].items():
        require(re.fullmatch('[0-9]+', number) and isinstance(fd['target'], str)
                and re.search(r'(?m)^flags:\s*[0-7]+$', fd['info'])
                and all(type(fd[k]) is int and fd[k] >= 0 for k in ('mode','device','inode')), 'DIAG_FD_METADATA')


def examine(root, p, policy, token, job, spec, outcome, output):
    issues = []
    report = dict(schema_version=2, mode=MODE, job=job, token=token, manifest_sha256=policy['manifest_sha256'],
                  scheduler_identity='UNVERIFIED', allocation='UNVERIFIED', observer='UNVERIFIED',
                  observer_exit=None, shell_environment={}, exec_environment={}, startup_hook='UNKNOWN', startup_condition='UNKNOWN',
                  terminal_marker=None, shell_exit=None, accounting_exit=None, accounting_failed=None,
                  exit_comparison='UNKNOWN', scientific_gate='PENDING', issues=issues)
    try:
        info = accounting(outcome, p, job, token)
        report['scheduler_identity'] = 'VERIFIED'
        require(all(re.fullmatch('0|[1-9][0-9]{0,2}', info.get(key, '')) and int(info[key]) <= 255
                    for key in ('exit_status', 'failed')),
                'FIELD_ACCOUNTING_STATUS')
        report.update(accounting_exit=int(info['exit_status']), accounting_failed=int(info['failed']))
        if report['accounting_failed'] != 0:
            issues.append('FIELD_ACCOUNTING_FAILED')
    except InputError as error:
        issues.append(error.code)
    found = records(output, job, token, policy['manifest_sha256'], issues)
    shell = found.get('SHELL')
    if shell:
        version, flags, ppid, operand, uid, euid, groups, bash_env, job_script, python, hook = shell
        if not (re.fullmatch(r'[0-9]+\.[0-9]+[^\s]*', version) and re.fullmatch('[A-Za-z]*', flags)
                and re.fullmatch('[1-9][0-9]*', ppid) and operand and uid == euid == str(policy['uid'])
                and re.fullmatch('[0-9]+( [0-9]+)*', groups) and all(v in STATES for v in (bash_env, job_script, python))
                and hook in ('MATCH', 'NO_MATCH', 'UNOBSERVED')):
            issues.append('DIAG_SHELL')
            shell = None
        else:
            if hook != 'UNOBSERVED' and ((hook == 'MATCH') != (operand == './run.sh' or job_script == 'MATCH')):
                issues.append('DIAG_HOOK_CONFLICT')
            report.update(shell_environment=dict(BASH_ENV=bash_env, JOB_SCRIPT=job_script, AI_CHEM_FIELD_PY=python),
                          startup_hook='UNOBSERVED' if hook == 'UNOBSERVED' else 'EXECUTED',
                          startup_condition='UNKNOWN' if hook == 'UNOBSERVED' else hook)
    observer_status = found.get('OBSERVER_RC', [''])[0]
    if re.fullmatch('0|[1-9][0-9]{0,2}', observer_status) and int(observer_status) <= 255:
        report['observer_exit'] = int(observer_status)
        if report['observer_exit']:
            report['observer'] = 'FAILED'
    if report['observer_exit'] != 0:
        issues.append('DIAG_OBSERVER_STATUS')
    if found.get('DELAY_RC') != ['0']:
        issues.append('DIAG_DELAY')
    for name, key in [('TERMINAL', 'terminal_marker'), ('EXIT', 'shell_exit')]:
        value = found.get(name, [''])[0]
        if re.fullmatch('0|[1-9][0-9]{0,2}', value) and int(value) <= 255:
            report[key] = int(value)
        if report[key] != 73:
            issues.append('DIAG_'+name+'_STATUS')
    if 'OBSERVER' in found:
        try:
            sample = loads(found['OBSERVER'][0])
            r = sample['measurement']
            require(r['first_command'] == 'explicit_payload', 'DIAG_TIMING')
            try:
                rehearsal.verify_allocation(root, p, policy, token, LEG, job, spec, r)
                report['allocation'] = 'VERIFIED'
            except InputError as error:
                issues.append(error.code)
            creds = sample['credentials']
            require(shell and creds['PPid'] == [ppid] and creds['Uid'] == [uid]*4
                    and len(creds['Gid']) == 4 and all(re.fullmatch('[0-9]+', g) for g in creds['Gid'])
                    and r['zero'] == operand and r['flags'] == flags, 'DIAG_SHELL_IDENTITY')
            if found.get('OBSERVER_RC') == ['0']:
                report['observer'] = 'VERIFIED'
            observer_metadata(r)
            env = rehearsal.verify_observation(policy, token, LEG, job, r)
            stdio = r['fds']
            require(stdio['0']['target'] == '/dev/null' and all(stdio[k]['target'] ==
                    str(root/'logs'/(token+'.out')) for k in ('1','2')) and
                    (stdio['1']['device'],stdio['1']['inode']) == (stdio['2']['device'],stdio['2']['inode']),
                    'FIELD_STDIO_DIFFERENCE')
            expected = dict(JOB_SCRIPT=operand, AI_CHEM_FIELD_PY=policy['python']['path'],
                            BASH_ENV=policy['cwd']+'/provenance/observe_field.sh')
            report['exec_environment'] = {k: ('ABSENT' if k not in env else 'MATCH' if env[k] == v else 'DIFFERENT')
                                          for k, v in expected.items()}
        except InputError as error:
            issues.append(error.code)
        except (TypeError, ValueError, KeyError, IndexError, AttributeError, OSError):
            issues.append('DIAG_OBSERVER_INVALID')
    if report['accounting_exit'] is not None and (report['terminal_marker'] == 73 or report['shell_exit'] == 73):
        if report['accounting_exit'] != 73:
            report['exit_comparison'] = 'MISMATCH'
            issues.append('DIAG_ACCOUNTING_EXIT_MISMATCH')
        elif report['shell_exit'] == report['terminal_marker'] == 73:
            report['exit_comparison'] = 'AGREES'
    report['issues'] = list(dict.fromkeys(issues))
    return checked(report, 'field_diagnostic_result')


def collect(root, p, policy, token):
    job, digest, spec = receipt(root, p, policy, token, LEG)
    require(job != PRIOR_JOB, 'FIELD_JOB_ID_REUSED')
    audit = Path(tempfile.mkdtemp(dir=root, prefix='collection-'))
    print('Collection:', audit)
    outcome = query(p, audit, 'qacct', ['-j', job], 'qacct')
    try:
        output = read_small(root/'logs'/(token+'.out'))
    except FileNotFoundError:
        output = b''
    save(audit/'joined.stdout', output)
    report = examine(root, p, policy, token, job, spec, outcome, output)
    save(audit/'result.json', canonical(report))
    save(audit/'digests.json', canonical(dict(fence_sha256=digest,
         files={f.name:sha256(read_small(f, 8*1024*1024)) for f in audit.iterdir() if f.is_file()})))
    print(canonical(report).decode())
    require(not report['issues'], 'DIAG_COLLECTION_REJECTED')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('setup', 'plan', 'submit', 'collect'))
    parser.add_argument('--confirm-token')
    args = parser.parse_args()
    prior = safe_path(os.environ['FIELD_ROOT'])
    root = safe_path(prior.with_name('handoff-node134-script-diagnostic-v2'))
    require(prior != root, 'FIELD_ROOT')
    require((prior/'logs').is_dir(), 'DIAG_PRIOR_OUTPUT')
    p, seed, tokens = rehearsal.load(prior, False)
    if args.action == 'setup':
        setup(root, seed)
        print(root)
        return
    if args.action == 'submit':
        submit(prior, root, p, seed, tokens, args.confirm_token)
        return
    policy, token = deployment(root, seed, tokens)
    if args.action == 'plan':
        require(not os.path.lexists(field.fence_path(p, LEG)), 'FIELD_ALREADY_ARMED')
        print(shlex.join(rehearsal.spec_for(p, policy, LEG, token).argv))
        print('Operator token:', token)
    else:
        collect(root, p, policy, token)


if __name__ == '__main__':
    try:
        main()
    except (InputError, OSError, ValueError, KeyError) as error:
        sys.exit('STOP '+str(error))
