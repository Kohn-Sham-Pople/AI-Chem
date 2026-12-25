"""Owner-wide admission from a captured inventory and per-batch budget arithmetic."""
import re

from ..errors import InputError, require
from ..monitoring.identity import fingerprint, instant
from ..monitoring.scheduler import inventory, responses
from ..submission import admission, sge
from ..submission.evidence import check_non_ar_rule
from ..submission.models import SchedulerSnapshot
from ..submission.reconcile import strong_candidate
from .models import DIMENSIONS, demand, exact, number


def synthetic_inventory(batch):
    require('observation_source' not in batch
            and batch.get('source') not in ('field_sge', 'observed_queue', 'archived_sge', 'synthetic_capture'),
            'OBSERVATION_ONLY')


def snapshot(batch, evidence, profile, as_of):
    synthetic_inventory(batch)
    owner = profile['expected_owner']['name']
    require(evidence['source'] == 'synthetic' and evidence['profile_sha256'] == fingerprint(profile)
            and evidence['coverage_reviewed'] is True and evidence['all_active_states'] is True
            and evidence['requested_upper_slots'] is True
            and evidence['hard_cap'] == profile['user_quota_slots'], 'POLICY_UNVERIFIED')
    check_non_ar_rule(evidence['rqs'].encode(), owner, evidence['queues'].encode(),
                      submission_queue=profile['queue'])
    return inventory_snapshot(batch, profile, as_of)


def inventory_snapshot(batch, profile, as_of):
    """Parse observations only. The synthetic approval gate remains in snapshot()."""
    owner = profile['expected_owner']['name']
    require(batch['complete'] is True, 'SNAPSHOT_INCOMPLETE')
    require(type(batch['scope']['revision']) is int and batch['scope'] == dict(
        cluster_id=profile['cluster_id'], cluster_epoch=profile['cluster_epoch'],
        owner=owner, revision=profile['revision']), 'SNAPSHOT_SCOPE')
    require(instant(batch['observed_at']) <= as_of, 'FUTURE_INVENTORY')
    records = responses(batch, profile)
    require(records, 'SNAPSHOT_INCOMPLETE')
    start = min(q['started_at'] for q in batch['queries'])
    require(0 <= as_of - start <= profile['snapshot_max_age_seconds'], 'SNAPSHOT_STALE')
    raw = records.get(('qstat', tuple(admission.inventory_args(owner))))
    require(raw, 'SNAPSHOT_INCOMPLETE')
    # The existing parser takes the maximum over PE rows. For this pilot a
    # contradictory allocation or requested range is not a usable snapshot.
    seen = {}
    for row in sge.xml_root(raw).iter('job_list'):
        key = row.findtext('JB_job_number')
        values = tuple(row.findtext(k) for k in ('slots', 'pe_range', 'requested_pe'))
        require(seen.setdefault(key, values) == values, 'PE_CONFLICT')
    jobs = inventory(records, profile, batch['defaults'])
    require(not records, 'UNEXPECTED_QUERY')
    for job in jobs:
        require(job['pe'] == profile['pe'] and job['qsub_time'] <= batch['observed_at'],
                'UNSUPPORTED_JOB')
        job['slots'] = max(job['slots'], job['displayed_slots'])
    return SchedulerSnapshot(profile['cluster_id'], profile['cluster_epoch'], owner, start, True, tuple(jobs))


def reservation_rows(snap, attempts, profile):
    """Only a full strong match may offset a reservation in check_admission."""
    reservations = []
    tokens = set()
    for item in attempts:
        row, state = item['row'], item['state']
        token, job_id = row['token'], item['job_id']
        tokens.add(token)
        matches = [j for j in snap.jobs if j['job_id'] == job_id or j.get('token') == token
                   or j['name'].startswith('ac_' + token[:12])]
        if matches:
            job = matches[0]
            require(len(matches) == 1 and state == 'SUBMITTED' and job['job_id'] == job_id
                    and item['qsub_time'] in (None, job['qsub_time'])
                    and strong_candidate(job, row, snap.captured_at)
                    and re.fullmatch(r'mpi_32\s+range:\s*32', job['pe_request']),
                    'RESERVATION_IDENTITY_CONFLICT')
        reservations.append(dict(intent_id=row['intent_id'], slots=profile['slots'], token=token,
                                 state=state, terminal_observed=state == 'COMPLETED'))
    for job in snap.jobs:
        if job.get('token') or re.fullmatch('ac_[a-f0-9]{32}', job['name']):
            require(job.get('token') in tokens, 'ORPHAN_CONTROLLER_TOKEN')
    return reservations


def resources(snap, attempts, profile, as_of, candidate_id=None):
    rows = reservation_rows(snap, attempts, profile)
    active = [r for r in rows if r['intent_id'] != candidate_id and not r['terminal_observed']
              and r['state'] != 'NOT_DISPATCHED']
    visible = {j.get('token') for j in snap.jobs}
    observed = sum(j['slots'] for j in snap.jobs)
    unseen = sum(r['slots'] for r in active if r['token'] not in visible)
    requested, cap = profile['slots'], profile['user_quota_slots']
    total = observed + unseen + requested
    reasons = []
    if len(active) >= profile['max_outstanding_controller_runs']:
        reasons.append('PILOT_LIMIT')
    if total > cap:
        reasons.append('QUOTA_EXCEEDED')
    # Keep the production arithmetic as the deciding cross-check, including
    # the explicit replay clock. Retain both independent reasons on rejection.
    try:
        result = admission.check_admission(snap, rows, profile, candidate_id, now=as_of)
    except InputError as exc:
        require(exc.code in reasons, 'ADMISSION_DISAGREEMENT')
    else:
        require(not reasons and result['S_seen'] == observed and result['S_unseen'] == unseen,
                'ADMISSION_DISAGREEMENT')
    return dict(S_seen=observed, S_unseen=unseen, S_requested=requested, total=total, cap=cap,
                active_controller=len(active), snapshot_at=snap.captured_at, reasons=reasons)


def batch_costs(entry, settled, bindings):
    """One charge per attempt. Completed attempts need an explicit settlement."""
    used, reserved = ({k: 0 for k in DIMENSIONS} for _ in range(2))
    expected = set()
    for nid, node in entry['nodes'].items():
        binding = bindings.get(nid)
        if not binding or binding['state'] in ('NOT_DISPATCHED', 'HISTORICAL_SUMMARY'):
            continue
        if binding['state'] == 'COMPLETED':
            run = binding['run_instance_id']
            expected.add(run)
            amount = settled[run]
            exact(amount, DIMENSIONS)
            require(number(amount['jobs']) == 1, 'SETTLEMENT_JOBS')
            for key in DIMENSIONS:
                used[key] += number(amount[key])
        else:
            for key, amount in demand(node).items():
                reserved[key] += amount
    exact(settled, expected)
    return used, reserved


def budget(node, limits, costs):
    used, reserved = costs
    details, reasons = {}, []
    for key, requested in demand(node).items():
        total = used[key] + reserved[key] + requested
        details[key] = dict(used=used[key], reserved=reserved[key], requested=requested,
                            total=total, limit=limits[key])
        if total > limits[key]:
            reasons.append('BUDGET_' + key.upper())
    return details, reasons
