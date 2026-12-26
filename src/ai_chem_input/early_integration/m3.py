"""Host-side offline adapter for in-memory M3 synthetic exports only."""
from ..errors import require
from ..monitoring import replay
from ..monitoring.assessment import compare, evaluate
from ..monitoring.identity import fingerprint
from ..queue import preview
from ..queue.observed import observation_case
from .contracts import BASE
from .snapshot import (AXES, ObservationView, Origin, Record, ScopeIndex, Snapshot,
                       SnapshotManifest, seal, timestamp)


def _second(value):
    if type(value) is float and value.is_integer():
        value = int(value)
    require(timestamp(value), 'EI_TIME')
    return value


def _record(access, scope, report):
    states = {axis: report['axes'][axis]['state'] for axis in AXES}
    scheduler = report['axes']['scheduler']
    end = scheduler.get('end_time')
    linked = scope == 'LINKED'
    return Record(access, scope, _second(report['observed_at']),
                  ended_at=_second(end) if end is not None else None,
                  identity_verified=linked, registered=linked, failed=scheduler.get('failed'),
                  exit_status=scheduler.get('exit_status'), **states)


def from_m3(ctx, capture, measured, summaries=(), *, visibility=frozenset(), subjects=(), templates=()):
    """Visibility is trusted (project, source, digest) membership, never a numeric job list."""
    summaries = tuple(summaries)
    require(type(visibility) is frozenset, 'EI_SCOPE')
    require(capture['source'] == measured['source'] == 'synthetic_capture'
            and all(s['source'] == 'synthetic_summary' for s in summaries), 'EI_SOURCE')
    require(_second(capture['as_of']) <= ctx.as_of and _second(capture['finished_at']) <= ctx.as_of,
            'EI_TIME')
    profile = capture['profile']
    require(profile['live_enabled'] is False and ctx.profile_sha256 == fingerprint(profile)
            and ctx.cluster_epoch == profile['cluster_epoch'] and ctx.timezone == capture['timezone']
            and ctx.snapshot_max_age_seconds == profile['snapshot_max_age_seconds'], 'EI_PROFILE')
    require(all(row.slots is None or (type(row.slots) is int and row.slots == profile['slots'])
                for row in templates), 'EI_PROFILE')
    ledger = capture['ledger'] or {}
    for case in ledger.get('cases', ()):
        require(case['source'] == 'synthetic_sge' and all(
            batch.get('observation_source', 'synthetic_capture') == 'synthetic_capture'
            and batch.get('source', 'synthetic_sge') == 'synthetic_sge'
            for batch in case['observations']), 'EI_SOURCE')
    report = evaluate(capture)
    check = compare(capture, measured)
    queue = preview(observation_case(capture))
    cost = report['resources']
    require(check['matched'] and check['measured_sha256'] == fingerprint(report)
            and queue['evidence_refs'] == [capture['observation_id'], fingerprint(report)]
            and queue['selected_request_id'] is None and queue['ranked_candidates'] == []
            and queue['live_dispatch_allowed'] is queue['child_eligible'] is False
            and queue['reservation_releases'] == 0 and queue['resource_breakdown'] == cost,
            'EI_REPLAY_CONFLICT')
    quality = tuple(report['quality'])
    complete = report['inventory'] == 'VERIFIED' and report['exit_code'] == 0 and not quality
    demands = tuple(report['jobs'][k]['slots'] for k in sorted(report['jobs'])) if complete else None
    if complete:
        require(cost and sum(demands) == cost['S_seen'] and profile['slots'] == cost['S_requested']
                and profile['user_quota_slots'] == cost['cap'], 'EI_RESOURCE_CONFLICT')
        if cost['S_unseen'] is not None:
            require(cost['total'] == sum(demands) + cost['S_unseen'] + cost['S_requested'],
                    'EI_RESOURCE_CONFLICT')
    flags = report['anomalies']
    holds = tuple(x for x in queue['global_reasons'] if x != 'LEDGER_NOT_PROVIDED')
    view = ObservationView(demands, profile['user_quota_slots'], profile['slots'],
                           cost['S_unseen'] if complete else None, len(flags['flags']),
                           len(flags['not_evaluated']), quality, holds, capture['ledger'] is not None)
    at = _second(capture['as_of'])
    origins = [Origin('synthetic_capture', capture['observation_id'], report['policy_version'],
                      at, 'owner', (ctx.profile_sha256, ctx.cluster_epoch), quality),
               Origin('synthetic_capture', fingerprint(report), report['policy_version'], at,
                      'measured', (capture['observation_id'],), tuple(queue['global_reasons'])),
               Origin('observed_queue', fingerprint(queue), queue['policy_version'], at,
                      'resources', tuple(queue['evidence_refs']), tuple(queue['global_reasons']))]
    records = []

    def accessible(source, digest):
        return (ctx.project_ref, source, digest) in visibility

    def access(key):
        return ScopeIndex(key, ctx.project_ref, ctx.expires_at)

    for case in ledger.get('cases', ()):
        intent = case['submission']['intent']
        digest = fingerprint(intent)
        if not accessible('synthetic_sge', digest):
            continue
        r = report['linked'].get(intent['intent_id'])
        if not r:
            continue
        ids = r['ids']
        key = 'attempt_' + digest
        exact = (complete and r['source'] == 'synthetic_sge' and r['profile_sha256'] == ctx.profile_sha256
                 and ids['run_instance_id'] == intent['run_instance_id']
                 and ids['intent_id'] == intent['intent_id'] and ids['job_id']
                 and r['axes']['submission']['state'] == 'SUBMITTED'
                 and set(r['axes']['scheduler']['reasons']) & {'EXACT_ACTIVE_JOB', 'EXACT_MASTER'})
        origins.append(Origin(r['source'], r['input_sha256'], r['policy_version'], at, key,
                              (digest, ids['run_instance_id'], ids['intent_id'], ids['job_id'] or ''),
                              tuple(r['axes']['scheduler']['reasons'])))
        if exact:
            records.append(_record(access(key), 'LINKED', r))
        else:
            records.append(Record(access(key), 'INVENTORY', _second(capture['started_at'])))

    for q in capture['queries']:
        jid = q['selector']
        if q['role'] != 'accounting' or jid not in report['accounting']:
            continue
        digest = fingerprint(q)
        if not accessible('ACCOUNTING_ONLY', digest):
            continue
        key = 'account_' + digest
        item = report['accounting'][jid]
        origins.append(Origin('ACCOUNTING_ONLY', digest, report['policy_version'], at, key,
                              (capture['observation_id'], jid), (item.get('reason', 'UNBOUND'),)))
        terminal = complete and item['state'] == 'TERMINAL'
        records.append(Record(access(key), 'ACCOUNTING_ONLY', _second(q['finished_at']),
                              scheduler=item['state'] if complete else 'UNKNOWN',
                              ended_at=_second(item['end_time']) if terminal else None,
                              failed=item['failed'] if terminal else None,
                              exit_status=item['exit_status'] if terminal else None))

    seen = {}
    for case in summaries:
        digest = fingerprint(case)
        if not accessible('synthetic_summary', digest):
            continue
        r = replay(case)
        require(r['ids']['job_id'] and r['observed_at'] is not None
                and case['summary_sha256'] == fingerprint(case['summary']), 'EI_SUMMARY')
        require(_second(r['as_of']) <= ctx.as_of, 'EI_TIME')
        identity = (case['summary']['reference'], r['ids']['job_id'], r['observed_at'])
        require(seen.setdefault(identity, case['summary_sha256']) == case['summary_sha256'],
                'EI_SUMMARY_CONFLICT')
        key = 'history_' + digest
        origins.append(Origin(r['source'], digest, r['policy_version'], _second(r['as_of']), key,
                              (case['summary_sha256'], r['ids']['job_id']), tuple(r['unresolved'])))
        records.append(_record(access(key), 'HISTORICAL_SUMMARY', r))

    times = [_second(capture['started_at'])]
    if ledger:
        times.append(_second(ledger['observed_at']))
    manifest = SnapshotManifest(1, 'SYNTHETIC', '', BASE, ctx.profile_sha256, ctx.cluster_epoch,
                                min(times), 'UNIX_SECONDS', complete, ctx.snapshot_ref)
    snapshot = seal(Snapshot(manifest, view, tuple(records), (), templates, subjects,
                             False, bool(templates), tuple(origins), records_complete=False))
    snapshot.check()
    ctx.check(snapshot)
    return snapshot
