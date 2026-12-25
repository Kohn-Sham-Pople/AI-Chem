"""Shared validation for immutable queue exports."""
import re
from pathlib import Path

from ..config import identifier, loads, validate
from ..errors import require
from ..monitoring.identity import fingerprint
from ..submission import models
from ..submission.admission import CONTROLLER_ADMISSION_POLICY
from ..submission.sge import cluster_zone

POLICY = 'm3-preview-v1'
DIMENSIONS = ('jobs', 'slot_seconds', 'storage_bytes')
COMPAT = ('structure_sha256', 'atom_order_sha256', 'method_hash')
ARTIFACTS = ('CHGCAR', 'WAVECAR')
MAX_INT = 2**63 - 1


def number(n, minimum=0, maximum=MAX_INT):
    require(type(n) is int and minimum <= n <= maximum, 'QUEUE_NUMBER')
    return n


def pin(value):
    require(isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value), 'QUEUE_DIGEST')
    return value


def exact(obj, keys):
    require(isinstance(obj, dict) and set(obj) == set(keys), 'QUEUE_FIELDS')


def profile_ref(profile):
    return dict(id=profile['id'], revision=profile['revision'])


def check_profile(profile):
    # Validate a projection without loading any operational config or following pins.
    schema = loads((Path(models.__file__).parent / 'schemas/config.json').read_bytes())
    fields = schema['properties']['profile']['properties']
    for key in ('id', 'revision', 'cluster_id', 'cluster_epoch', 'state_epoch', 'expected_owner',
                'queue', 'pe', 'slots', 'user_quota_slots', 'snapshot_max_age_seconds',
                'max_outstanding_controller_runs', 'max_new_submissions', 'max_queries',
                'reconcile_grace_seconds', 'reconcile_max_observations'):
        validate(profile.get(key), fields[key])
    cluster_zone(profile['cluster_timezone'])
    require(profile.get('live_enabled') is False and profile.get('advance_reservation_policy') == 'disabled'
            and profile.get('queue_pending_policy') == 'single_job_pilot'
            and profile.get('controller_admission_policy') == CONTROLLER_ADMISSION_POLICY, 'QUEUE_POLICY')


def demand(node):
    r = node['resources']
    return dict(jobs=1, slot_seconds=number(r['walltime_seconds'], 1, MAX_INT // r['slots']) * r['slots'],
                storage_bytes=number(r['storage_bytes'], 1))


def plan_digest(batch):
    """Approval binds the graph and its priorities independent of enumeration order."""
    body = {k: v for k, v in batch.items() if k != 'approval'}
    return fingerprint(dict(body, nodes=sorted(body['nodes'], key=lambda n: n['node_id']),
                            edges=sorted((dict(e, artifacts=sorted(e['artifacts'])) for e in body['edges']),
                                         key=lambda e: (e['parent_node_id'], e['child_node_id']))))


def approval_scope(batch, profile):
    a = batch['approval']
    identifier(a['approver'])
    identifier(a['approval_id'])
    number(a['version'], 1)
    require(a['source'] == 'synthetic' and a['status'] in ('APPROVED', 'REVOKED', 'PENDING')
            and type(a['consumed']) is bool and number(a['valid_from']) < number(a['valid_until'])
            and a['profile_sha256'] == fingerprint(profile)
            and a['allowed_profiles'] == [profile_ref(profile)]
            and a['plan_sha256'] == plan_digest(batch), 'APPROVAL_SCOPE')
