"""Deterministic, offline F1 assessment. No client, file lookup, wall clock or mutations."""
from copy import deepcopy
import re

from ..errors import require
from ..provenance import canonical
from ..queue.models import number
from ..queue.observations import pending
from ..queue.resources import inventory_snapshot, resources
from ..submission import sge
from . import scheduler
from .capture import (FIELD, INVALID, LIMIT, POLICY, REPLAY_POLICY, TOTAL, policy_check, profile_check,
                      raw_stream, scope, targets, validate_query)
from .identity import fingerprint, instant, submission
from .replay import replay

FAILURES = {'QUERY_FAILED','QUERY_TIMEOUT','QUERY_TRUNCATED','PERMISSION_DENIED',
            'AUTHENTICATION_FAILED','OBSERVATION_IO','BUDGET_EXHAUSTED'}


def integrity(c):
    require(number(c['schema_version']) == 1 and c['policy_version'] == POLICY
            and c['replay_version'] == REPLAY_POLICY and c['sequential'] is True, 'CAPTURE_SCHEMA')
    require(fingerprint({k:v for k,v in c.items() if k != 'observation_id'}) == c['observation_id'],
            'CAPTURE_INTEGRITY')
    p = c['profile']
    profile_check(p)
    policy_check(c['policy'])
    require(c['profile_sha256'] == fingerprint(p) and c['profile_id'] == p['id']
            and c['timezone'] == p['cluster_timezone'] and canonical(c['scope']) == canonical(scope(p)),
            'CAPTURE_SCOPE')
    instant(c['as_of'])
    selectors = targets(p, c['source'], c['requested_ids'], c['ledger'], instant(c['started_at']))
    queries = c['queries']
    require(isinstance(queries, list) and len(queries) <= p['max_queries'], 'QUERY_LIMIT')
    require(sum(validate_query(q, p) for q in queries) <= TOTAL+2*LIMIT, 'CAPTURE_LIMIT')
    require(all(re.fullmatch('[A-Z0-9_]+', code) for code in c['issues']), 'CAPTURE_ISSUES')
    return selectors


def query_reason(q):
    if q['timeout']:
        return 'QUERY_TIMEOUT'
    if q['truncated']:
        return 'QUERY_TRUNCATED'
    if not q['complete']:
        error = raw_stream(q, 'stderr').lower()
        if any(v in error for v in (b'permission denied', b'access denied', b'not permitted', b'not authorized')):
            return 'PERMISSION_DENIED'
        if any(v in error for v in (b'authentication', b'credentials', b'auth failed')):
            return 'AUTHENTICATION_FAILED'
        return 'QUERY_FAILED'
    return None


def v1_query(q):
    result = {k:q[k] for k in ('kind','args','started_at','finished_at','returncode','success','timeout',
                               'truncated','stdout_sha256','stderr_sha256')}
    for key in ('stdout','stderr'):
        result[key] = raw_stream(q, key).decode('utf-8')
    return result


def timed(c):
    previous = c['started_at']
    for q in c['queries']:
        start, finish = instant(q['started_at']), instant(q['finished_at'])
        require(previous <= start <= finish, 'QUERY_TIME')
        previous = finish
    require(previous <= instant(c['finished_at']), 'QUERY_TIME')
    require(c['finished_at'] <= c['as_of'], 'FUTURE_OBSERVATION')
    require(c['as_of']-c['started_at'] <= c['profile']['snapshot_max_age_seconds'], 'SNAPSHOT_STALE')


def signatures(raw, owner):
    jobs = sge.parse_qstat(raw, owner, require_full_inventory=True)
    labels = set()
    for n in sge.xml_root(raw).iter('job_list'):
        labels.add((n.get('state'), tuple(n.findtext(k) for k in
                    ('JB_job_number','JB_name','JB_owner','JB_submission_time','JAT_start_time',
                     'queue_name','state','slots','pe_range','requested_pe'))))
    return sorted(jobs, key=lambda j:j['job_id']), labels


def stable_inventory(c, selectors):
    """Compare two brackets but never describe the intervening sequence as atomic."""
    p = c['profile']
    queries = c['queries']
    require(queries and queries[0]['role'] == 'opening' and queries[-1]['role'] == 'closing',
            'SNAPSHOT_INCOMPLETE')
    timed(c)
    require(not c['issues'], 'SNAPSHOT_INCOMPLETE')
    owner = p['expected_owner']['name']
    first, last = (signatures(raw_stream(q, 'stdout'), owner) for q in (queries[0], queries[-1]))
    require(first == last, 'INVENTORY_CHANGED')
    keys = [(q['role'],q['selector']) for q in queries]
    require(len(keys) == len(set(keys)), 'DUPLICATE_QUERY')
    needed = {j['job_id'] for j in first[0]}
    require({key for k,key in keys if k == 'detail'} == needed
            and all(key in needed for k,key in keys if k == 'ar')
            and [key for k,key in keys if k == 'accounting'] == selectors, 'SNAPSHOT_INCOMPLETE')
    require(queries[0]['complete'] and queries[-1]['complete'], 'SNAPSHOT_INCOMPLETE')
    batch = dict(profile_sha256=c['profile_sha256'], scope=c['scope'], defaults=c['defaults'],
                 observation_source=c['source'], complete=True, observed_at=c['finished_at'],
                 queries=[v1_query(q) for q in queries if q['role'] not in ('accounting','closing')])
    snap = inventory_snapshot(batch, p, c['as_of'])
    return batch, snap


def to_replay_cases(c):
    """Convert a validated bracket to the original M3-A v1 timeline per intent."""
    selectors = integrity(c)
    batch, _ = stable_inventory(c, selectors)
    return timelines(c, batch)


def timelines(c, batch):
    accounts = {q['selector']:q for q in c['queries'] if q['role'] == 'accounting'}
    cases = []
    for old in (c['ledger'] or {}).get('cases', []):
        case = deepcopy(old)
        row, _, known, _ = submission(case)
        selector = known or 'ac_'+row['token']
        account = accounts[selector]
        if account['complete']:
            # The client must already have seen the end at the time it returned.
            scheduler.accounting(raw_stream(account,'stdout'), c['timezone'], account['finished_at'])
        q = v1_query(account)
        case['observations'].append(dict(batch, queries=batch['queries']+[q]))
        case['as_of'] = c['as_of']
        cases.append(case)
    return cases


def unbound_accounting(c, jobs, issues):
    """A historical ID is only a selector. Never synthesize an intent or a review."""
    result = {}
    for q in c['queries']:
        if q['role'] != 'accounting' or q['selector'] not in c['requested_ids']:
            continue
        key = q['selector']
        item = result[key] = dict(state='UNKNOWN', scope='ACCOUNTING_ONLY', identity_verified=False,
                                  release_eligible=False, execution='UNKNOWN', scientific_gate='UNKNOWN')
        if not q['complete']:
            continue
        try:
            master, end = scheduler.accounting(raw_stream(q,'stdout'), c['timezone'], q['finished_at'])
            if master is None:
                item['state'] = 'NO_ACCOUNTING_YET' if key in jobs else 'AWAITING_ACCOUNTING'
                continue
            require(master['job_id'] == key and master['owner'] == c['scope']['owner'], 'IDENTITY_CONFLICT')
            require(key not in jobs, 'LIVE_TERMINAL_CONFLICT')
            require(master['pe'] == c['profile']['pe'] and master['slots'] == c['profile']['slots'],
                    'SLOT_MISMATCH')
            item.update(state='TERMINAL', **{k:v for k,v in end.items() if k != 'hostname'})
        except INVALID as exc:
            code = getattr(exc,'code','ACCOUNTING_INVALID')
            item['reason'] = code
            issues.add(code)
    return result


def linked(c, batch, snap, issues):
    """Return a read-only reservation projection, never a mutation request."""
    p, ledger = c['profile'], c['ledger']
    reports = {}
    cost = dict(S_seen=sum(j['slots'] for j in snap.jobs), S_unseen=None, S_requested=p['slots'],
                cap=p['user_quota_slots'], reasons=['LEDGER_NOT_PROVIDED'])
    if ledger is None:
        return reports, cost
    attempts = []
    for case in timelines(c, batch):
        row, _, _, bound = submission(case)
        r = replay(case)
        key = row['intent_id']
        reports[key] = r
        sub, sched = r['axes']['submission'], r['axes']['scheduler']
        if sched['state'] in ('UNKNOWN','CONFLICT'):
            issues.update(sched['reasons'])
        if sub['state'] not in ('SUBMITTED','NOT_DISPATCHED'):
            issues.update(sub['reasons'])
        if 'RECONCILE_LIMIT' in sched['reasons']:
            issues.add('RECONCILE_LIMIT')
        attempts.append(dict(row=row, state='COMPLETED' if r['release_eligible'] else sub['state'],
                             job_id=r['ids']['job_id'], qsub_time=bound))
    for item in ledger['pending']:
        row = pending(item, p)[0]
        attempts.append(dict(row=row, state='SUBMIT_PENDING', job_id=None, qsub_time=None))
    if not ledger['complete'] or c['as_of'] - ledger['observed_at'] > p['snapshot_max_age_seconds']:
        cost['reasons'] = ['LEDGER_INCOMPLETE_OR_STALE']
        issues.update(cost['reasons'])
    elif not issues:
        try:
            cost = resources(snap, attempts, p, c['as_of'])
        except INVALID as exc:
            cost['reasons'] = [getattr(exc,'code','RESERVATIONS_UNKNOWN')]
            issues.update(cost['reasons'])
    else:
        cost['reasons'] = ['RESERVATIONS_UNKNOWN']
    return reports, cost


def evaluate(c):
    from .metadata import anomalies
    selectors = integrity(c)
    issues = set(c['issues'])
    checks = []
    for q in c['queries']:
        reason = query_reason(q)
        if reason:
            issues.add(reason)
        checks.append(dict(role=q['role'], state=reason or 'RESPONSE_COMPLETE',
                           command_sha256=q['command_sha256'], stdout_sha256=q['stdout_sha256'],
                           stderr_sha256=q['stderr_sha256'], started_at=q['started_at'], finished_at=q['finished_at']))
    jobs, reports, cost, snap = {}, {}, None, None
    try:
        batch, snap = stable_inventory(c, selectors)
        for j in snap.jobs:
            upper = sge.upper_slots(j['pe_request'].split('range:')[-1].strip())
            jobs[j['job_id']] = dict(requested_upper=upper, state=scheduler.live_state(j['state']), slots=j['slots'],
                                     displayed_slots=j['displayed_slots'], ar_status=j['ar_status'])
        reports, cost = linked(c, batch, snap, issues)
    except INVALID as exc:
        issues.add(getattr(exc,'code','UNSUPPORTED_OBSERVATION'))
    account = unbound_accounting(c, jobs, issues)
    if snap is None:
        for item in account.values():
            item.update(state='UNKNOWN', reason='INVENTORY_UNVERIFIED')
    flags = anomalies(c, jobs, reports, account, issues)
    for report in reports.values():
        if c['source'] == FIELD:
            report['axes']['scheduler'].pop('hostname', None)
        # Replaying a prior decision cannot give the observer authority.
        if issues:
            report.update(release_eligible=False, reservation='HOLD')
    if issues and cost is not None:
        cost.update(S_unseen=None, total=None, reasons=sorted(issues))
    status = 3 if issues & FAILURES else 4 if issues else 0
    return dict(schema_version=1, observation_id=c['observation_id'], source=c['source'], policy_version=POLICY,
                profile_sha256=c['profile_sha256'], as_of=c['as_of'], sequential=True, queries=checks,
                quality=sorted(issues), inventory='UNKNOWN' if snap is None else 'VERIFIED',
                jobs=jobs, accounting=account, linked=reports, resources=cost, anomalies=flags,
                exit_code=status, live_dispatch_allowed=False, child_eligible=False, reference_eligible=False,
                reservation_releases=0, scientific_gate='PENDING')


def compare(capture, measured):
    current = evaluate(capture)
    differences = []
    def walk(before, after, path):
        if isinstance(before, dict) and isinstance(after, dict):
            for key in sorted(set(before) | set(after)):
                # Do not echo untrusted extra keys or values to the report.
                name = key if key in after else '<extra>'
                if key not in before or key not in after:
                    differences.append(path+'/'+name)
                else:
                    walk(before[key], after[key], path+'/'+name)
        elif canonical(before) != canonical(after):
            differences.append(path)
    walk(measured, current, '')
    return dict(schema_version=1, observation_id=capture['observation_id'], policy_version=POLICY,
                as_of=capture['as_of'], matched=not differences, differences=differences,
                scope='SAME_PARSER_DETERMINISM', measured_sha256=fingerprint(measured),
                replay_sha256=fingerprint(current), quality=current['quality'],
                exit_code=5 if differences else current['exit_code'], live_dispatch_allowed=False)
