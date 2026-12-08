"""One fenced Direct Wait rehearsal using the verified Job 39677 observation."""
import argparse
import os
from pathlib import Path
import re
import shlex
import sys
from subprocess import CalledProcessError
import tempfile
import uuid

import direct_env as diagnostic
import direct_wait as wait
import field_rehearsal as f
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.paths import fsync_dir, read_small, safe_path
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.state import global_lock
from ai_chem_input.submission import field
from ai_chem_input.submission.sge import command_digest

LEG = field.WAIT_RECOVERY_LEG
JOB = '39677'
AUDIT = 'collection-q7dkde0g'
FENCE = 'dabc64e289febac150f78d627b4550bd9253e9a170c01e7a9ad61976d2d312c8'
MEASUREMENT = '8a3bce03f759177366757f4eaf54c3c80741d132ec886ecc2cf383b21aec13ff'
DIFF = dict(expected_count=34,observed_count=34,missing={},unexpected={},
            changed={'SHELL':dict(expected='/bin/bash',observed='/bin/csh')})


def verified_diagnostic(root, p, policy, prior):
    token = read_small(root/'token').decode('ascii')
    fence = field.fence_path(p,field.ENV_LEG)
    intent = read_small(fence)
    require(sha256(intent) == FENCE and not os.path.lexists(fence.with_suffix('.terminal')),
            'WAIT_RECOVERY_DIAGNOSTIC_FENCE')
    job, digest, spec = wait.v2.receipt(root,p,policy,token,field.ENV_LEG)
    require(job == JOB and digest == FENCE and loads(intent)['prior'] == prior and
            loads(intent)['plan_sha256'] == command_digest(spec), 'WAIT_RECOVERY_DIAGNOSTIC_ID')
    audit = root/AUDIT
    queries = diagnostic.boot.archived_terminal(audit,p,job,token)
    raw = read_small(audit/'measurement')
    require(sha256(raw) == MEASUREMENT and raw == read_small(root/'logs'/(token+'.measurement'))
            and not list((root/'logs').glob(token+'.exit*')), 'WAIT_RECOVERY_MEASUREMENT')
    record = loads(raw)
    expected = dict(job_id=job,host='node134',token=token,entry_sha256=spec.argv[-5],
                    policy_sha256=spec.argv[-3],manifest_sha256=spec.argv[-1],check='REJECTED',
                    issue='BOUNDARY_ENV_CHANGED',scientific_gate='PENDING',dispatch_allowed=False,
                    fixed_environment_diff=DIFF)
    require(all(record.get(k) == v for k,v in expected.items()) and len(record['allocation_sha256']) == 3
            and all(re.fullmatch('[0-9a-f]{64}',v) for v in record['allocation_sha256']), 'WAIT_RECOVERY_OBSERVATION')
    result = read_small(audit/'result.json')
    require(result == canonical(dict(job=job,fence_sha256=FENCE,measurement_sha256=MEASUREMENT,
            validator_check='REJECTED',validator_issue='BOUNDARY_ENV_CHANGED',dispatch_allowed=False,
            accounting_failed='0',accounting_exit='0',fixed_environment_diff=DIFF,scientific_gate='PENDING')),
            'WAIT_RECOVERY_COLLECTION')
    return dict(job=job,token=token,fence_sha256=FENCE,measurement_sha256=MEASUREMENT,
                policy_sha256=spec.argv[-3],entry_sha256=spec.argv[-5],audit=AUDIT,
                result_sha256=sha256(result),queries=queries)


def recovery_policy(policy, root, bash_pin):
    # policy is reconstructed from the fenced original and the verified diagnostic overlay.
    fixed = policy['fixed_environment']
    require(len(fixed) == DIFF['expected_count'] and fixed['SHELL'] == '/bin/bash' and
            policy['mode'] == field.WAIT_MODE and policy['shell'] == policy['executables']['shell'] == bash_pin,
            'WAIT_RECOVERY_BASE')
    return dict(policy,log_dir=str(root/'logs'),fixed_environment=dict(fixed,SHELL='/bin/csh'))


def transition(token, previous_tokens, evidence, policy, prior, bootstrap):
    require(re.fullmatch('[a-f0-9]{32}',token) and token not in previous_tokens and
            token not in (diagnostic.TOKEN,evidence['token']), 'WAIT_RECOVERY_TOKEN')
    return canonical(dict(recovery_token=token, consumed_wait_token=diagnostic.TOKEN,prior_failure=prior,
                          diagnostic=evidence,bootstrap=bootstrap,
                          reference_sha256=policy['reference_review_sha256'],manifest_sha256=policy['manifest_sha256'],
                          policy_sha256=sha256(canonical(policy)),leg=LEG,scientific_gate='PENDING'))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('action',choices=('prepare','plan','submit','collect'))
    ap.add_argument('--confirm-plan')
    args = ap.parse_args()
    prior = safe_path(os.environ['FIELD_ROOT'])
    wr = prior.with_name('handoff-node134-direct-wait-v3')
    env_root = wr.with_name('handoff-node134-direct-env-v1')
    root = wr.with_name('handoff-node134-direct-wait-after-39677')
    require((prior/'logs').is_dir() and (prior.with_name('handoff-node134-script-diagnostic-v2')/'logs').is_dir(),
            'ENV_PRIOR_DEPLOYMENT')
    p, seed, tokens = f.load(prior,False)
    with global_lock(p['roots']['lock']):
        if args.action != 'collect':
            require(not os.path.lexists(field.fence_path(p,LEG)), 'FIELD_ALREADY_ARMED')
        review, sample, old, original, history, m = diagnostic.verified_history(prior,wr,p,seed,tokens)
        reference = canonical(review)
        require(read_small(env_root/'reference.json') == reference and
                read_small(env_root/'prior.json') == canonical(history), 'ENV_PRIOR_CHANGED')
        observed_policy = diagnostic.successor(env_root,original,m)
        require(read_small(env_root/'diagnostic-policy.json') == canonical(observed_policy), 'ENV_POLICY_CHANGED')
        evidence = verified_diagnostic(env_root,p,observed_policy,history)
        policy = recovery_policy(observed_policy,root,m['node']['shell'])
        acquisition = diagnostic.boot.inventory_root(wr,field.PERMISSION_LEG)
        bootstrap = dict(job='39669',token=m['token'],external_count=185,external_pins_sha256=diagnostic.PINS,
                         fence_sha256=sha256(read_small(field.fence_path(p,field.PERMISSION_LEG))),
                         verified_sha256=sha256(read_small(acquisition/'verified.json')),
                         successor_source_sha256=sha256(canonical(dict(m['source_files'],**diagnostic.PATCH))))
        field.verify_payload(policy)
        previous_tokens = (*tokens.values(),old,m['token'],m['predecessor']['token'],m['permission_failure']['token'])
        preparing = args.action == 'prepare'
        token = uuid.uuid4().hex if preparing else read_small(root/'token').decode('ascii')
        binding = transition(token,previous_tokens,evidence,policy,history,bootstrap)
        if preparing:
            require(not os.path.lexists(root), 'WAIT_RECOVERY_ALREADY_PREPARED')
            # Publish all artifacts together. The compiler sees the final paths in the header.
            with tempfile.TemporaryDirectory(dir=root.parent,prefix='.prepare-wait-recovery-') as scratch:
                stage = Path(scratch)/'release'
                stage.mkdir(mode=0o700)
                (stage/'logs').mkdir(mode=0o700)
                for name,data in [('recovery-policy.json',canonical(policy)),('transition.json',binding),
                                  ('reference.json',reference),('token',token.encode())]:
                    f.save(stage/name,data)
                diagnostic.build(stage,policy,wait_transition=sha256(binding))
                stage.rename(root)
                fsync_dir(root.parent)
            return
        require(read_small(root/'reference.json') == reference and read_small(root/'transition.json') == binding
                and loads(read_small(root/'build.json'))['transition_sha256'] == sha256(binding)
                and read_small(root/'recovery-policy.json') == canonical(policy), 'WAIT_RECOVERY_DEPLOYMENT')
        spec = f.spec_for(p,policy,LEG,token)
        confirmation = sha256(canonical(dict(command_sha256=command_digest(spec),transition_sha256=sha256(binding))))
        if args.action == 'collect':
            intent = loads(read_small(field.fence_path(p,LEG)))
            require(intent['transition_sha256'] == sha256(binding) and intent['plan_sha256'] == confirmation,
                    'WAIT_RECOVERY_FENCE')
            wait.collect(root,p,policy,token,sample,leg=LEG)
            return
        historical = {'script',field.DIAGNOSTIC_LEG,field.WAIT_LEG,field.ENV_LEG,*field.BOOTSTRAP_LEGS}
        for leg in field.FIELD_LEGS:
            if leg not in historical:
                field.guard_field_leg(p,leg)
        require(not list((root/'logs').iterdir()), 'WAIT_LOGS_EXIST')
        if args.action == 'submit':
            require(args.confirm_plan == confirmation, 'FIELD_OPERATOR_CONFIRMATION')
        scope = diagnostic.reconcile_history(prior,root,p,seed,tokens,old,m)
        scope['reconciliation_39677'] = diagnostic.boot.fresh_terminal(root,p,JOB,evidence['token'])
        if args.action == 'plan':
            print('Verified Job 39677 SHELL=/bin/csh. Pinned Bash payload:',policy['shell'])
            print('Verified terminal jobs: 39612 39639 39657 39663 39669 39676 39677')
            print(shlex.join(spec.argv))
            print('Recovery plan SHA256:',confirmation)
            return
        f._admit_and_dispatch_locked(root,p,LEG,token,spec,
            dict(scope,transition_sha256=sha256(binding),plan_sha256=confirmation))


if __name__ == '__main__':
    try:
        main()
    except (InputError,OSError,ValueError,KeyError,TypeError,CalledProcessError) as error:
        sys.exit('STOP '+str(error))
