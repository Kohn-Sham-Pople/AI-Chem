"""Check exported identity evidence without opening a store or following recorded paths."""
import math
import re
from types import SimpleNamespace

from ..config import identifier
from ..errors import require
from ..provenance import canonical, digest, sha256
from ..submission import sge
from ..submission.identity import derive_bundle_key, request_digest
from ..submission.models import DispatchOutcome, checked
from ..submission.reconcile import outcome_state


def instant(value):
    require(type(value) in (int, float) and math.isfinite(value) and value >= 0, 'TIME_UNKNOWN')
    return value


def job_number(value):
    require(isinstance(value, str) and re.fullmatch('[1-9][0-9]*', value), 'JOB_ID_INVALID')
    return value


def fingerprint(value):
    return sha256(canonical(value))


def receipt_state(export, row, as_of):
    """Replay dispatch_result.json and both streams, never treat a claimed ID as a receipt."""
    receipt = export['receipt']
    result = checked(receipt['result'], 'dispatch_result')
    require(fingerprint(result) == receipt['sha256']
            and all(result[key] == row[key] for key in
                    ('intent_id', 'run_instance_id', 'token', 'cluster_id', 'cluster_epoch',
                     'owner', 'request_digest', 'manifest_sha256'))
            and result['intent_sha256'] == fingerprint(export['intent'])
            and result['command_digest'] == export['command_digest']
            and result['cwd_digest'] == digest('cwd-v1', row['bundle_path']), 'RECEIPT_INVALID')
    start, end = float(result['started_at']), float(result['finished_at'])
    require(row['armed_at'] - 120 <= start <= end <= as_of, 'RECEIPT_TIME')
    streams = []
    for key in ('stdout', 'stderr'):
        raw = receipt[key].encode('utf-8')
        require(result[key] == dict(size_bytes=len(raw), sha256=sha256(raw)), 'RECEIPT_INVALID')
        streams.append(raw)
    outcome = DispatchOutcome(result['spawn_status'], result['returncode'], result['timed_out'],
                              result['output_overflow'], *streams)
    rc = result['returncode']
    require(result['signal'] == (-rc if rc is not None and rc < 0 else None)
            and sge.parse_qsub(outcome) == result['parsed_job_id'], 'RECEIPT_INVALID')
    if outcome.spawn_status == 'SPAWN_FAILED':
        require(rc is None and not outcome.stdout, 'RECEIPT_INVALID')
    return outcome_state(result), result['parsed_job_id']


def submission(case):
    profile = case['profile']
    for key in ('cluster_id', 'cluster_epoch', 'state_epoch', 'id'):
        identifier(profile[key])
    for key in ('revision', 'max_queries', 'reconcile_grace_seconds', 'reconcile_max_observations'):
        require(type(profile[key]) is int and profile[key] > 0, 'PROFILE_INVALID')
    owner = profile['expected_owner']
    identifier(owner['name'])
    require(type(owner['uid']) is int and owner['uid'] >= 0 and profile['max_queries'] <= 1000,
            'PROFILE_INVALID')
    sge.cluster_zone(profile['cluster_timezone'])
    export = case['submission']
    intent = export['intent']
    require(type(intent['schema_version']) is int and intent['schema_version'] == 1
            and all(canonical(intent['profile'][k]) == canonical(v) for k, v in profile.items())
            and all(intent[k] == profile[k] for k in ('cluster_id', 'cluster_epoch'))
            and intent['owner'] == owner['name'], 'INTENT_SCOPE')
    for key in ('intent_id', 'run_instance_id'):
        identifier(intent[key])
    request = checked(intent['request'], 'request')
    require(request['submission_profile'] == dict(id=profile['id'], revision=profile['revision'])
            and request['expected_manifest_sha256'] == intent['manifest_sha256']
            and re.fullmatch('[a-f0-9]{32}', intent['token']) and intent['bundle_path'].startswith('/')
            and re.fullmatch('[a-f0-9]{64}', intent['calculation_key']), 'INTENT_INVALID')
    # Recompute the ledger digests from the export. No bundle or research input is opened.
    view = SimpleNamespace(path=intent['bundle_path'], manifest_sha256=intent['manifest_sha256'])
    location = derive_bundle_key(view, intent['profile'])
    require(location == intent['bundle_key'] and intent['request_digest'] ==
            request_digest(view, intent['profile'], intent['calculation_key'], location), 'INTENT_DIGEST')
    require(export['fence'] == dict(intent_id=intent['intent_id'], request_digest=intent['request_digest'],
                                    state_epoch=profile['state_epoch'])
            and export['dispatch_fence'] == 1 and type(export['dispatch_fence']) is int,
            'FENCE_UNVERIFIED')
    row = dict(intent, record_json=canonical(intent), armed_at=instant(export['armed_at']))
    require(row['armed_at'] <= case['as_of'], 'FENCE_TIME')
    state, known = 'SUBMISSION_UNCERTAIN', None
    if export.get('receipt') is not None:
        state, known = receipt_state(export, row, case['as_of'])
    binding = export.get('binding')
    bound_time = None
    if binding is not None:
        require(all(binding[k] == row[k] for k in ('intent_id', 'cluster_id', 'cluster_epoch', 'owner'))
                and state != 'NOT_DISPATCHED' and known in (None, job_number(binding['job_id'])),
                'BINDING_CONFLICT')
        state, known = 'SUBMITTED', binding['job_id']
        # Store.transition uses armed_at as a placeholder for receipt-based bindings.
        if instant(binding['qsub_time']) != row['armed_at'] or not export.get('receipt'):
            bound_time = binding['qsub_time']
            require(row['armed_at'] - 120 <= bound_time <= case['as_of'], 'BINDING_CONFLICT')
    return row, state, known, bound_time
