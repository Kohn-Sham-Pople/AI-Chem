"""Check private Step 1-3 evidence offline. Print statuses only, issue no approvals."""
import argparse
import json

from ai_chem_input.config import load, loads
from ai_chem_input.errors import InputError, require
from ai_chem_input.submission.admission import CONTROLLER_ADMISSION_POLICY
from ai_chem_input.submission.preflight import build_submission_plan, load_config, proof, verify_runtime_identity
from ai_chem_input.submission.runner import validate_target_runtime


def inspect_acceptance(config_path, request_path):
    report = dict(dispatch_allowed=False, live_admission='NOT_CHECKED')
    errors = (InputError, OSError, ValueError, TypeError, KeyError)

    def check(name, operation):
        try:
            operation()
            report[name] = 'PASS'
        except errors as error:
            report[name] = getattr(error, 'code', 'LOCAL_RECORD_UNREADABLE')

    check('target_runtime', validate_target_runtime)
    try:
        config, config_hash = load_config(config_path)
        profile = config['profile']
        require(not profile['live_enabled'], 'LIVE_MUST_REMAIN_DISABLED', exit_code=4)
    except errors as error:
        report['config'] = getattr(error, 'code', 'CONFIG_UNREADABLE')
        return report, 4

    def check_policy():
        require(profile.get('controller_admission_policy') == CONTROLLER_ADMISSION_POLICY and
                profile['queue_pending_policy'] == 'single_job_pilot', 'ADMISSION_POLICY_UNVERIFIED', exit_code=4)

    check('owner_and_cluster', lambda: verify_runtime_identity(profile))
    check('controller_policy', check_policy)
    check('rqs', lambda: proof(profile, 'scheduler_rqs_evidence', 'rqs'))
    check('dialect', lambda: proof(profile, 'dialect_evidence', 'dialect'))

    def check_execution():
        plan = build_submission_plan(load(request_path), config_path)
        require(plan.config_sha256 == config_hash, 'CONFIG_CHANGED', exit_code=4)
        blockers = loads(plan.execution_json)['blockers']
        if blockers:
            raise InputError(blockers[0], exit_code=4)

    check('verified_bundle_and_execution', check_execution)
    passed = all(report[k] == 'PASS' for k in ('target_runtime','owner_and_cluster','controller_policy','rqs','dialect','verified_bundle_and_execution'))
    return report, 0 if passed else 4


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    parser.add_argument('--request', required=True)
    args = parser.parse_args()
    report, code = inspect_acceptance(args.config, args.request)
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(code)
