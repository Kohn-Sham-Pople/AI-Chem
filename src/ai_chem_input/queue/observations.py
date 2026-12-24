"""Read existing bindings. No synthetic intent is ever manufactured here."""
import re

from ..config import identifier
from ..errors import require
from ..monitoring.identity import fingerprint, submission
from ..provenance import canonical


def pending(export, profile):
    # Unarmed rows are not M3-A armed cases. Keep them in recovery and budget.
    require(set(export) == {'state', 'dispatch_fence', 'intent'} and export['dispatch_fence'] == 0
            and type(export['dispatch_fence']) is int, 'PENDING_INVALID')
    row = export['intent']
    require(row['profile'] == profile and row['owner'] == profile['expected_owner']['name']
            and all(row[k] == profile[k] for k in ('cluster_id', 'cluster_epoch'))
            and re.fullmatch('[0-9a-f]{32}', row['token']), 'PENDING_INVALID')
    return row, 'SUBMIT_PENDING', None, None, None


def armed(case, profile, as_of, report):
    require(case['source'] == 'synthetic_sge' and case['as_of'] == as_of
            and canonical(case['profile']) == canonical(profile), 'LEDGER_SCOPE')
    row, _, _, submitted = submission(case)
    require(canonical(row['profile']) == canonical(profile), 'LEDGER_SCOPE')
    axes = report['axes']
    state = axes['submission']['state']
    require(state == 'NOT_DISPATCHED' or
            (state == 'SUBMITTED' and axes['scheduler']['state'] not in ('CONFLICT', 'UNKNOWN')
             and 'RECONCILE_LIMIT' not in axes['scheduler']['reasons']), 'RECOVERY_REQUIRED')
    if report['release_eligible']:
        state = 'COMPLETED'
    return row, state, report['ids']['job_id'], submitted, report


def restore(registry, case, observations):
    """Join by exported keys across all batches, never by job number alone."""
    profile, as_of = case['profile'], case['as_of']
    claims, plans, reports, bindings, attempts = {}, {}, {}, {}, []
    for entry in registry.values():
        for nid, ids in entry['identities'].items():
            if ids:
                n = plans[nid] = entry['nodes'][nid]
                for key in (*ids.items(), ('label', n['calculation_id'], n['stage_id'])):
                    claims[key] = nid
    unique = set()
    ledger = case['ledger']
    require(isinstance(ledger, dict), 'LEDGER_UNKNOWN')
    for intent_id, export in sorted(ledger.items()):
        is_pending = export.get('state') == 'SUBMIT_PENDING'
        row, state, job, submitted, report = (pending(export, profile) if is_pending
                                             else armed(export, profile, as_of, observations['ledger'][intent_id]))
        require(identifier(row['intent_id']) == intent_id, 'LEDGER_CONFLICT')
        request = row['request']
        ids = dict(request_id=request['request_id'], calculation_key=row['calculation_key'],
                   bundle_key=row['bundle_key'], request_digest=row['request_digest'])
        label = ('label', request['calculation_id'], request['stage_id'])
        keys = {*ids.items(), label, ('token', row['token']), ('run', identifier(row['run_instance_id']))}
        if job is not None:
            keys.add(('job', job))
        require(not (keys & unique), 'LEDGER_CONFLICT')
        unique.update(keys)
        matched = {claims[k] for k in keys if k in claims}
        require(len(matched) <= 1 and (matched or not is_pending), 'LEDGER_CONFLICT')
        if matched:
            nid, = matched
            alias = plans[nid]['request']['request_id'] != ids['request_id']
            require(all(claims.get(k) == nid for k in ids.items() if k[0] != 'request_id')
                    and (alias or claims.get(label) == nid), 'LEDGER_IDENTITY_CONFLICT')
            if not alias:
                require(request == plans[nid]['request'] and row['bundle_path'] == plans[nid]['bundle']['path']
                        and row['manifest_sha256'] == request['expected_manifest_sha256'], 'LEDGER_IDENTITY_CONFLICT')
            bindings[nid] = dict(intent_id=intent_id, run_instance_id=row['run_instance_id'], alias=alias,
                                 job_id=job, state=state, qsub_time=submitted, evidence_ref=fingerprint(export))
            if report:
                reports[nid] = report
        attempts.append(dict(row=row, state=state, job_id=job, qsub_time=submitted))
    historical = {n['node_id'] for entry in registry.values() for n in entry['nodes'].values()
                  if n['input_state'] == 'HISTORICAL_SUMMARY'}
    require(set(case['summaries']) == historical, 'SUMMARY_SCOPE')
    for nid, summary in sorted(case['summaries'].items()):
        require(summary['source'] == 'synthetic_summary' and summary['as_of'] == as_of, 'SUMMARY_SCOPE')
        reports[nid] = observations['summaries'][nid]
        bindings[nid] = dict(state='HISTORICAL_SUMMARY', job_id=reports[nid]['ids']['job_id'],
                             intent_id=None, run_instance_id=None, evidence_ref=fingerprint(summary))
    return bindings, reports, attempts
