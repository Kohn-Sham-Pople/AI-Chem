"""One in-memory queue cycle. Inputs are caller-owned, outputs are advisory."""
from copy import deepcopy

from ..config import identifier
from ..errors import InputError, require
from ..monitoring import replay
from ..provenance import sha256
from ..monitoring.identity import fingerprint
from .models import POLICY, number
from .observations import restore
from .registry import Registry
from .resources import resources, snapshot, synthetic_inventory
from .scheduler import rank

INVALID = (InputError, AttributeError, TypeError, KeyError, ValueError, OverflowError, IndexError)


def normalize(case):
    data = deepcopy(case)
    require(isinstance(data, dict) and type(data.get('schema_version')) is int and data['schema_version'] == 1
            and data.get('source') == 'synthetic_queue' and data.get('policy_version') == POLICY,
            'QUEUE_SCHEMA')
    # Never drop an actual inventory when M3-E initializes its simulated world.
    if isinstance(data.get('inventory'), dict):
        synthetic_inventory(data['inventory'])
    # create() persists the seed before its first preview. Reject archived cases
    # and tagged batches here, even when embedded under a synthetic label.
    for group in ('ledger', 'summaries'):
        exports = data.get(group)
        if isinstance(exports, dict):
            synthetic_inventory(exports)
            for export in exports.values():
                if isinstance(export, dict):
                    synthetic_inventory(export)
                    for observation in export.get('observations', []):
                        synthetic_inventory(observation)
    number(data.get('as_of'))
    require(isinstance(data.get('batches'), list) and data['batches'], 'EMPTY_QUEUE')
    for batch in data['batches']:
        batch['nodes'].sort(key=lambda n: n['node_id'])
        batch['edges'].sort(key=lambda e: (e['parent_node_id'], e['child_node_id']))
        for edge in batch['edges']:
            edge['artifacts'].sort()
    data['batches'].sort(key=lambda b: (b['batch_id'], fingerprint(b)))
    if isinstance(data.get('inventory'), dict) and isinstance(data['inventory'].get('queries'), list):
        data['inventory']['queries'].sort(key=fingerprint)
    if 'artifact_refs' in data:
        require(isinstance(data['artifact_refs'], list), 'ARTIFACT_REFS')
        data['artifact_refs'] = sorted(set(identifier(ref) for ref in data['artifact_refs']))
    if isinstance(data.get('control'), dict) and isinstance(data['control'].get('consumed_approvals'), list):
        data['control']['consumed_approvals'].sort()
    return data


def controls(control):
    require(control['paused'] is False and control['paused_restore'] is False, 'PAUSED')
    require(control['ledger_complete'] is True and control['ledger_consistent'] is True
            and control['receipts_consistent'] is True, 'LEDGER_UNVERIFIED')
    consumed = control['consumed_approvals']
    require(isinstance(consumed, list) and all(identifier(v) for v in consumed), 'APPROVAL_USAGE_UNKNOWN')


def preview(case, artifacts=None):
    """Return a stable report, never an intent, permit, approval or reservation."""
    if isinstance(case, dict) and case.get('source') == 'observed_queue':
        from .observed import observed_preview
        return observed_preview(case, artifacts)
    try:
        data = normalize(case)
        profile = data['profile']
        registry = Registry(profile)
    except INVALID as exc:
        raise InputError(getattr(exc, 'code', 'QUEUE_SCHEMA')) from None
    as_of = data['as_of']
    artifacts = {} if artifacts is None else artifacts
    require(isinstance(artifacts, dict) and all(isinstance(v, bytes) and identifier(k)
                                               for k, v in artifacts.items()), 'ARTIFACT_INPUT')
    files = {k: sha256(v) for k, v in sorted(artifacts.items())}
    inputs = fingerprint(dict(case=data, artifact_sha256=files))
    observations = dict(ledger={}, summaries={})
    out = dict(schema_version=1, policy_version=POLICY, source=data['source'], as_of=as_of,
               cycle_id=fingerprint([POLICY, as_of, inputs]), input_digest=inputs,
               profile_sha256=fingerprint(profile), artifact_sha256=files, observed_at=None, observations=observations,
               selected_request_id=None, ranked_candidates=[], decisions={}, blocked={}, global_reasons=[],
               registration={}, resource_breakdown=None, budget_breakdown={},
               evidence_refs=[fingerprint(data.get(k)) for k in ('inventory', 'policy_evidence', 'control')],
               live_dispatch_allowed=False)
    reasons = out['global_reasons']
    bindings, reports = {}, {}
    for batch in data['batches']:
        bid = identifier(batch['batch_id'])
        try:
            registry.register(batch)
            out['registration'].setdefault(bid, 'REGISTERED')
        except InputError as exc:
            out['registration'][bid] = exc.code
            if exc.code in ('BATCH_CONFLICT', 'IDENTITY_CONFLICT', 'APPROVAL_CONFLICT'):
                reasons.append(exc.code)
    entries = registry.snapshot()
    try:
        for group in ('ledger', 'summaries'):
            require(isinstance(data[group], dict), 'LEDGER_UNKNOWN')
            for key, export in sorted(data[group].items()):
                identifier(key)
                if group == 'ledger' and export.get('state') == 'SUBMIT_PENDING':
                    continue
                observations[group][key] = replay(export)
        bindings, reports, attempts = restore(entries, data, observations)
        controls(data['control'])
        require(isinstance(data['validations'], dict), 'VALIDATIONS_UNKNOWN')
        snap = snapshot(data['inventory'], data['policy_evidence'], profile, as_of)
        out['observed_at'] = data['inventory']['observed_at']
        if not reasons:
            out['resource_breakdown'] = resources(snap, attempts, profile, as_of)
    except INVALID as exc:
        reasons.append(getattr(exc, 'code', 'SHARED_EVIDENCE_UNKNOWN'))
    out['global_reasons'] = sorted(set(reasons))
    rank(entries, data, bindings, reports, artifacts, out)
    if out['selected_request_id'] is None:
        out['no_selection_reasons'] = sorted(set(out['global_reasons'])
            | {reason for values in out['blocked'].values() for reason in values}
            | (set(out['registration'].values()) - {'REGISTERED'}))
    return out
