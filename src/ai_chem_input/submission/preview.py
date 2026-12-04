"""Inspect an unapproved submission draft without creating a submission plan or intent."""
import time

from .models import checked
from .preflight import (check_profile_reference, execution_report, load_request, reject_used,
                        validate_config_settings, verify_request_bundle)
from ..config import load
from ..errors import InputError


def _read_draft(path):
    config = checked(load(path), 'draft_config')
    validate_config_settings(config['profile'])
    return config


def _inspect_bundle(request, config):
    deadline = time.monotonic() + config['profile']['worker_budget_seconds']
    bundle = verify_request_bundle(request, config, deadline)
    reject_used(bundle)
    return bundle


def preview(config_path, request_path):
    report = dict(schema_version=1, operation='preview', state='DRAFT_PREVIEW_INVALID',
                  approval_status='PENDING', dispatch_allowed=False, issues=[],
                  draft_schema='NOT_CHECKED', request_schema='NOT_CHECKED',
                  profile_reference='NOT_CHECKED', bundle_verification='NOT_CHECKED',
                  execution_analysis='NOT_CHECKED', execution_changes=None, execution_blockers=None)

    def check(stage, inspect, *args):
        try:
            value = inspect(*args)
        except (InputError, OSError, ValueError, KeyError, TypeError, RecursionError) as error:
            report[stage] = 'FAIL'
            report['issues'].append(dict(check=stage, code=getattr(error, 'code', 'INPUT_UNREADABLE'),
                                         field=getattr(error, 'field', None) or None))
            return None
        report[stage] = 'COMPLETE' if stage == 'execution_analysis' else 'PASS'
        return value

    config = check('draft_schema', _read_draft, config_path)
    request = check('request_schema', load_request, request_path)
    if config is None or request is None:
        return report, 2

    profile = config['profile']
    check('profile_reference', check_profile_reference, request, profile)
    if report['profile_reference'] == 'FAIL':
        return report, 2

    bundle = check('bundle_verification', _inspect_bundle, request, config)
    if bundle is None:
        return report, 3
    execution = check('execution_analysis', execution_report, bundle, profile)
    if execution is None:
        return report, 3

    report.update(state='DRAFT_PREVIEW_VALID', execution_changes=execution['changes'],
                  execution_blockers=execution['blockers'])
    return report, 0
