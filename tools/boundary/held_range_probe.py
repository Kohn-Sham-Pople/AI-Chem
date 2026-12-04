"""One manually held mpi_32 request. Never release a job or dispatch from a collector."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time
import uuid

import field_rehearsal as field_cli
import range_acquisition as acquisition
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import fsync_dir, read_small, safe_path
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import boundary, field
from ai_chem_input.submission.admission import check_inventory_defaults, inventory_args, qstat_defaults, successful
from ai_chem_input.submission.evidence import (admission_record, check_admission_capture,
                                               inventory_witness, pending_range_witness)
from ai_chem_input.submission.preflight import proof
from ai_chem_input.submission.runner import BoundedRunner
from ai_chem_input.submission.sge import (build_qsub, client_env, combined_ar_fields, command, command_digest, parse_detail,
                                          parse_qstat)

LEG = 'held-range'
OPERAND = '/dev/null/ai-chem-held-range'  # ENOTDIR even if the site tries to exec it.
save = field_cli.save


def manifest(token):
    require(isinstance(token,str) and re.fullmatch('[0-9a-f]{32}',token), 'FIELD_TOKEN')
    return dict(operation=LEG, token=token, pe='mpi_32', requested_range='1-32',
                initial_user_hold=True, executable=OPERAND)


def probe_command(p, root, token):
    require(p['slots'] == 32 and p['user_quota_slots'] == 320, 'FIELD_RANGE_SCOPE')
    profile = dict(p)
    profile.pop('controlled_boundary', None)
    spec = build_qsub(profile, str(root), sha256(canonical(manifest(token))), token)
    args = list(spec.argv[1:])
    require(args[:6] == ['-clear','-terse','-b','n','-S','/bin/bash'] and args[-1] == './run.sh'
            and args[args.index('-pe')+1:args.index('-pe')+3] == ['mpi_32','32'], 'FIELD_COMMAND_CHANGED')
    args[:6] = ['-clear','-terse','-h','-b','y','-shell','n']
    args[args.index('-pe')+2] = '1-32'
    args[args.index('-q')+1] = 'all.q@node134'
    args[args.index('-o')+1] = '/dev/null'
    args[-1] = OPERAND
    return command(p,'qsub',root,args)


def base_capture(p, original):
    review = loads(read_small(original/'review.json'))
    require(review.get('issues') == ['DIALECT_PENDING_RANGE_UNOBSERVED'], 'FIELD_OTHER_EVIDENCE_GAPS')
    pin = review['admission_capture']
    require(pin['path'] == str(original/'admission_capture.json'), 'FIELD_REFERENCE_CHANGED')
    capture = loads(admission_record(pin))
    inventory_witness(capture,p)
    require(capture['pending_range'] is None, 'FIELD_RANGE_ALREADY_RECORDED')
    return capture, pin['sha256']


def attach(p, original, xml_path, detail_path, parent, *, acquisition_records=None):
    capture, base_sha = base_capture(p, original)
    pair = {}
    for role, path in [('xml',xml_path),('detail',detail_path)]:
        raw = read_small(path,8<<20)
        pair[role] = dict(path=str(path),sha256=sha256(raw))
    require(parse_detail(admission_record(pair['detail']), p['cluster_timezone'])['pe'] == 'mpi_32',
            'FIELD_PROBE_RANGE')
    capture['pending_range'] = pair
    raw = canonical(capture)
    result = check_admission_capture(raw,p)
    target = Path(tempfile.mkdtemp(prefix='range-review-',dir=parent))
    dest = target/'admission_capture.json'
    save(dest,raw)
    summary = dict(source_records_admission_capture=dict(path=str(dest),sha256=sha256(raw)),
                   original_capture_sha256=base_sha, witness=result, approval_status='PENDING')
    if acquisition_records is not None:
        summary['acquisition_records'] = acquisition_records
    save(target/'review.json',canonical(summary))
    print(json.dumps(summary, indent=2))


def receipt(p, root, token):
    fence_path = field.fence_path(p,LEG)
    raw = read_small(fence_path)
    fence = loads(raw)
    spec = probe_command(p,root,token)
    require(fence['token'] == token and fence['root'] == str(root) and fence['argv'] == list(spec.argv)
            and fence['command_digest'] == command_digest(spec), 'FIELD_FENCE')
    job = read_small(root/(LEG+'.id')).decode('ascii')
    require(re.fullmatch('[1-9][0-9]*',job) and read_small(root/(LEG+'.qsub.stdout')).strip()==job.encode(),
            'FIELD_JOB_ID')
    require(fence['cluster_id'] == p['cluster_id'] and fence['cluster_epoch'] == p['cluster_epoch']
            and fence['owner'] == p['expected_owner']['name'], 'FIELD_FENCE')
    ar_policy = fence['ar_detail_policy']
    acquisition_modes = (acquisition.MODE, acquisition.LEGACY_MODE)
    if fence.get('operation') in acquisition_modes or 'authorization' in fence:
        require(fence.get('operation') in acquisition_modes and ar_policy == acquisition.AR_POLICY
                and 'dialect_sha256' not in fence, 'FIELD_FENCE')
    else:
        require('dialect_sha256' in fence and ar_policy in ('explicit_only','verified_omission_means_non_ar'),
                'FIELD_FENCE')
    return job, sha256(raw), ar_policy


def observe(p, root, token, job, ar_policy=None):
    """Fresh all-state and user-hold views. Verify the single acknowledged job before qdel."""
    check_inventory_defaults(qstat_defaults(p))
    audit = Path(tempfile.mkdtemp(prefix='observation-', dir=root))
    owner = p['expected_owner']['name']
    runner = BoundedRunner(p)
    started = time.monotonic()
    records = []
    queries = [('all',inventory_args(owner)), ('user-hold',inventory_args(owner,'hu')), ('detail',['-j',job])]
    if ar_policy == acquisition.AR_POLICY:
        queries.append(('qmaster-detail', ['-xml','-j',job]))
    for label, args in queries:
        spec = command(p,'qstat',root,args)
        result = runner.query(spec)
        save(audit/(label+'.stdout'),result.stdout)
        save(audit/(label+'.stderr'),result.stderr)
        save(audit/(label+'.json'),canonical(dict(argv=spec.argv,returncode=result.returncode,
             timed_out=result.timed_out,overflow=result.output_overflow,started=result.started_at,ended=result.finished_at)))
        require(successful(result) and not result.stderr.strip(), 'FIELD_OBSERVATION_UNKNOWN')
        if label in ('all','user-hold'):
            jobs = parse_qstat(result.stdout,owner,require_full_inventory=True)
            match = [j for j in jobs if j['job_id']==job or j['name']=='ac_'+token]
            require(len(match)==1 and match[0]['job_id']==job and match[0]['name']=='ac_'+token
                    and match[0]['state']=='hqw', 'FIELD_USER_HOLD_UNVERIFIED')
            records.append(match[0])
        elif label == 'detail':
            d = parse_detail(result.stdout,p['cluster_timezone'])
            require((d['job_id'],d['name'],d['owner'],d['token'],d['manifest'],d['cwd'],d['pe']) ==
                    (job,'ac_'+token,owner,token,sha256(canonical(manifest(token))),str(root),'mpi_32'),
                    'FIELD_PROBE_IDENTITY')
            records.append(d)
        else:
            records.append(acquisition.explicit_ar(result.stdout, d, p['expected_owner']['uid']))
    if ar_policy is not None:
        status = combined_ar_fields(*records)['ar_status']
        require(status == 'non_ar' or (status == 'absent' and ar_policy == 'verified_omission_means_non_ar'),
                'FIELD_PROBE_AR_UNVERIFIED')
    require(time.monotonic() - started <= p['snapshot_max_age_seconds'], 'SNAPSHOT_STALE')
    return audit


def deletion_client(p):
    exe = Path(p['qstat_path']).with_name('qdel')
    target = boundary.protected_target(exe)
    require(target.name == 'qdel' and target.is_file() and os.access(target, os.X_OK), 'FIELD_SGE_CLIENT')
    return str(exe)


def delete(p, root, token, job):
    require(not os.path.lexists(root/'delete.intent'), 'FIELD_DELETE_ALREADY_ATTEMPTED')
    exe = deletion_client(p)
    audit = observe(p,root,token,job)
    save(root/'delete.intent',canonical(dict(job=job,token=token,observation=str(audit),argv=[str(exe),job])))
    out = subprocess.run([str(exe),job],cwd=root,env=client_env(p),stdin=subprocess.DEVNULL,
                         capture_output=True,timeout=p['qsub_timeout_seconds'])
    save(root/'delete.stdout',out.stdout)
    save(root/'delete.stderr',out.stderr)
    owner = p['expected_owner']['name']
    acknowledgements = {f'{owner} has deleted job {job}'.encode(),
                        f'{owner} has registered the job {job} for deletion'.encode()}
    require(out.returncode == 0 and not out.stderr.strip() and out.stdout.strip() in acknowledgements,
            'FIELD_DELETE_UNCERTAIN')
    save(root/'delete.accepted',job.encode('ascii'))


def finish(p, root, token, job, fence_digest):
    require(read_small(root/'delete.accepted') == job.encode('ascii'), 'FIELD_DELETE_UNCERTAIN')
    owner = p['expected_owner']['name']
    runner = BoundedRunner(p)
    check_inventory_defaults(qstat_defaults(p))
    listing = runner.query(command(p,'qstat',root,inventory_args(owner)))
    require(successful(listing) and not listing.stderr.strip() and
            all(j['job_id'] != job and j['name'] != 'ac_' + token
                for j in parse_qstat(listing.stdout,owner,require_full_inventory=True)),
            'FIELD_REMOVAL_UNCONFIRMED')
    detail = runner.query(command(p,'qstat',root,['-j',job]))
    require(detail.spawn_status=='PROCESS_STARTED' and detail.returncode==1 and not detail.timed_out
            and not detail.output_overflow and not detail.stdout.strip()
            and re.fullmatch(rb'Following jobs do not exist:\s*'+job.encode(),detail.stderr.strip()),
            'FIELD_REMOVAL_UNCONFIRMED')
    audit = Path(tempfile.mkdtemp(prefix='removal-',dir=root))
    save(audit/'all.xml',listing.stdout)
    save(audit/'detail.stdout',detail.stdout)
    save(audit/'detail.stderr',detail.stderr)
    terminal = field.fence_path(p,LEG).with_suffix('.terminal')
    if not terminal.exists():
        save(terminal,fence_digest.encode('ascii'))
    require(read_small(terminal) == fence_digest.encode('ascii'), 'FIELD_FENCE')
    print('Verified removal of held job', job)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['check','prepare','plan','submit','capture','delete','finish','attach',
                                          'bootstrap-request','bootstrap-check','bootstrap-submit'])
    parser.add_argument('--rqs', nargs=2, metavar=('REVIEWED_PATH','SHA256'))
    parser.add_argument('--authorization', nargs=2, metavar=('REVIEWED_PATH','SHA256'))
    parser.add_argument('--confirm-token')
    parser.add_argument('--confirm-id')
    parser.add_argument('--pair', nargs=2, type=Path, metavar=('XML','DETAIL'))
    args = parser.parse_args()
    p = field_cli.offline_profile()
    original = safe_path(os.environ['RANGE_BASE'])
    root = original.parent/'held-range-probe-v1'
    if args.action == 'check':
        _, digest = base_capture(p,original)
        print('Verified original inventory',digest)
        deletion_client(p)
        failures = []
        for key,kind in [('scheduler_rqs_evidence','rqs'),('dialect_evidence','dialect')]:
            try:
                proof(p,key,kind)
                print(kind,'verified')
            except (InputError,ValueError,OSError,KeyError) as error:
                failures.append(kind+' '+str(error))
        require(not failures,'PROBE_PREREQUISITES',' / '.join(failures))
        return
    if args.action == 'attach':
        require(args.pair is not None,'FIELD_RANGE_PAIR_REQUIRED')
        attach(p,original,*args.pair,original.parent)
        return
    if args.action == 'prepare':
        _, digest = base_capture(p,original)
        root.mkdir(mode=0o700)
        save(root/'plan.json',canonical(dict(token=uuid.uuid4().hex,original=str(original),base_sha256=digest)))
        fsync_dir(root.parent)
        return
    plan = loads(read_small(root/'plan.json'))
    token = plan['token']
    spec = probe_command(p,root,token)
    if args.action=='plan':
        print(shlex.join(spec.argv))
        print('Probe token',token)
        return
    if args.action.startswith('bootstrap-'):
        capture, digest = base_capture(p, original)
        require(plan['original'] == str(original) and plan['base_sha256'] == digest, 'FIELD_REFERENCE_CHANGED')
        deletion_client(p)
        if args.action == 'bootstrap-request':
            require(not os.path.lexists(field.fence_path(p, LEG)), 'FIELD_ALREADY_ARMED')
            require(args.rqs is not None, 'PROBE_REVIEWED_RQS_REQUIRED')
            rqs = dict(path=args.rqs[0], sha256=args.rqs[1])
            scope = acquisition.scope(p, capture, digest, spec, token, rqs)
            print(json.dumps(dict(scope=scope, review=None), indent=2))
            return
        require(args.authorization is not None, 'PROBE_AUTHORIZATION')
        submit = args.action == 'bootstrap-submit'
        require(not submit or args.confirm_token == token, 'FIELD_OPERATOR_CONFIRMATION')
        with global_lock(p['roots']['lock']):
            rqs, expires = acquisition.authorization(p, capture, digest, spec, token, *args.authorization)
            runner = BoundedRunner(p)
            deadline = time.monotonic() + min(p['worker_budget_seconds'], expires - time.time())
            audit = root/('bootstrap-inventory-' + uuid.uuid4().hex + '.json')
            accounting = acquisition.admission(p, root, capture, runner, deadline,
                                                (lambda raw: save(audit, raw)) if submit else None)
            if submit:
                require(time.time() < expires, 'PROBE_AUTHORIZATION_WINDOW')
                scope = dict(operation=acquisition.MODE, ar_detail_policy=acquisition.AR_POLICY,
                             authorization=dict(path=args.authorization[0], sha256=args.authorization[1]),
                             inventory=dict(path=str(audit), sha256=sha256(read_small(audit))),
                             owner=p['expected_owner']['name'], cluster_id=p['cluster_id'],
                             cluster_epoch=p['cluster_epoch'], base_sha256=digest, rqs_sha256=rqs['sha256'])
                field_cli.arm_and_dispatch(root, p, LEG, token, spec, runner, deadline, accounting, scope)
            else:
                print(json.dumps(accounting))
        return
    with global_lock(p['roots']['lock']):
        if args.action=='submit':
            require(args.confirm_token==token, 'FIELD_OPERATOR_CONFIRMATION')
            _, digest = base_capture(p,original)
            require(plan['original']==str(original) and plan['base_sha256']==digest,'FIELD_REFERENCE_CHANGED')
            deletion_client(p)
            scope = dict(base_sha256=digest, cluster_id=p['cluster_id'], cluster_epoch=p['cluster_epoch'],
                         owner=p['expected_owner']['name'])
            field_cli.dispatch_locked(root,p,LEG,token,spec,scope)
            return
        job, fence_digest, ar_policy = receipt(p,root,token)
        if args.action=='capture':
            require(plan['original']==str(original) and plan['base_sha256']==base_capture(p,original)[1],
                    'FIELD_REFERENCE_CHANGED')
            audit = observe(p,root,token,job,ar_policy)
            xml_path, detail_path = audit/'all.stdout',audit/'detail.stdout'
            witness = pending_range_witness(read_small(xml_path,8<<20),read_small(detail_path,8<<20),p)
            require(witness['requested_range']=='1-32' and witness['charged_slots']==32,'FIELD_PROBE_RANGE')
            records = None
            if ar_policy == acquisition.AR_POLICY:
                records = {'fence': dict(path=str(field.fence_path(p, LEG)), sha256=fence_digest)}
                for name in ('user-hold.stdout', 'qmaster-detail.stdout', 'all.json', 'detail.json',
                             'user-hold.json', 'qmaster-detail.json'):
                    path = audit/name
                    records[name] = dict(path=str(path), sha256=sha256(read_small(path, 8 << 20)))
            attach(p,original,xml_path,detail_path,root,acquisition_records=records)
        elif args.action=='delete':
            require(args.confirm_id==job, 'FIELD_OPERATOR_CONFIRMATION')
            delete(p,root,token,job)
        else:
            finish(p,root,token,job,fence_digest)


if __name__=='__main__':
    try:
        main()
    except (InputError,OSError,KeyError,ValueError,subprocess.TimeoutExpired) as e:
        sys.exit('STOP '+str(e))
