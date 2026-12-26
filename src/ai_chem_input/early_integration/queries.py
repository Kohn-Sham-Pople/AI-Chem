"""Five projections over an already frozen synthetic view. No workflow actions."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..provenance import canonical
from .contracts import VERSION, guards
from .session import Stop
from .snapshot import AXES, timestamp

METRICS = {
    'FREE_ENERGY': ('ENERGY', 'EV', ('CELL', 'FORMULA_UNIT')),
    'ZERO_SMEARING_ENERGY': ('ENERGY', 'EV', ('CELL', 'FORMULA_UNIT')),
    'TOTAL_MAGNETIZATION': ('MAGNETISM', 'MU_B', ('CELL', 'FORMULA_UNIT')),
    'SCF_ITERATIONS': ('SCF', 'COUNT', ('CALCULATION',)),
}
# Local protocol vocabulary only. EI-A never issues a validation decision.
PROTOCOLS = {('synthetic_static', 'v1')}
REASONS = frozenset({
    'TIME_UNKNOWN', 'FUTURE', 'STALE', 'PARTIAL_COVERAGE', 'PROJECT_BINDING_UNKNOWN',
    'END_TIME_UNKNOWN', 'ACCOUNTING_ONLY', 'HISTORICAL_SUMMARY', 'IDENTITY_UNVERIFIED',
    'RESULT_NOT_VALIDATED', 'METRIC_UNAVAILABLE', 'CATALOG_INCOMPLETE', 'INVENTORY_UNKNOWN',
    'LEDGER_NOT_PROVIDED', 'RESERVATION_UNKNOWN', 'QUOTA_EXCEEDED', 'PILOT_LIMIT',
    'CONTROLLER_HOLD', 'QUOTA_UNKNOWN', 'REQUEST_UNKNOWN', 'OBSERVATION_INCOMPLETE',
    'LEDGER_INCOMPLETE_OR_STALE', 'DECISION_PENDING', 'EXECUTION_REJECTED', 'OBSERVATION_CONFLICT', 'STATUS_UNKNOWN',
})


def freshness(p, times):
    limit = p.ctx.snapshot_max_age_seconds
    if any(t is not None and t > p.ctx.as_of for t in times):
        return 'FUTURE'
    if (not times or None in times or limit is None or p.ctx.timezone not in ('Asia/Seoul', 'UTC')
            or p.snapshot.manifest.clock_basis != 'UNIX_SECONDS'):
        return 'UNKNOWN'
    return 'STALE' if p.ctx.as_of - min(times) > limit else 'FRESH'


def response(p, tool, data, reasons=(), unresolved=(), *, hold=False, static=False):
    times = [v['observed_at'] for v in p.evidence.values()]
    state = 'NOT_APPLICABLE' if static else freshness(p, times)
    reasons = list(reasons)
    if state in ('STALE', 'FUTURE', 'UNKNOWN'):
        reasons.append('TIME_UNKNOWN' if state == 'UNKNOWN' else state)
        hold = hold or state == 'FUTURE'
    status = 'HOLD' if hold else 'PARTIAL' if reasons or unresolved else 'OK'
    result = dict(version=VERSION, tool=tool, status=status, source='SYNTHETIC',
                snapshot_ref=p.ref('snap', p.ctx.snapshot_ref), as_of=p.ctx.as_of,
                observed_at=min(times) if times and None not in times else None,
                freshness=state, policy_ref=p.ref('policy', p.ctx.policy_ref),
                reasons=sorted(set(reasons)), unresolved=sorted(set(unresolved)),
                evidence=list(p.evidence.values()), guards=guards(), data=data)
    p.projection_bytes = canonical(result)
    return result


def resources(p, args):
    m, view = p.snapshot.manifest, p.snapshot.observation
    p.cite('INVENTORY', 'owner', m.observed_at)
    current = freshness(p, [m.observed_at]) == 'FRESH'
    reasons, missing = [], []
    for n in (view.cap, view.unseen, view.requested, view.flags, view.not_evaluated):
        if n is not None and (type(n) is not int or n < 0):
            raise Stop('OUTPUT_INVALID')
    if view.demands is not None and any(type(n) is not int or n <= 0 for n in view.demands):
        raise Stop('OUTPUT_INVALID')
    valid = m.completeness and not view.quality and view.demands is not None
    known = valid and current
    seen = sum(view.demands) if known else None
    unseen = view.unseen if known else None
    if not valid:
        reasons.append('OBSERVATION_INCOMPLETE')
    if not known:
        missing.append('INVENTORY_UNKNOWN')
    if view.unseen is None and not view.ledger_present:
        reasons.append('LEDGER_NOT_PROVIDED')
    if unseen is None:
        missing.append('RESERVATION_UNKNOWN')
    if view.requested in (None, 0):
        missing.append('REQUEST_UNKNOWN')
    if view.cap is None:
        missing.append('QUOTA_UNKNOWN')
    for code in view.holds:
        reasons.append(code if code in ('PILOT_LIMIT', 'OBSERVATION_CONFLICT', 'LEDGER_INCOMPLETE_OR_STALE',
                                        'QUOTA_EXCEEDED') else 'CONTROLLER_HOLD')
    gap = view.cap - seen if seen is not None and view.cap is not None else None
    total = None if None in (seen, unseen, view.requested) else seen + unseen + view.requested
    if total is not None and view.cap is not None and total > view.cap:
        reasons.append('QUOTA_EXCEEDED')
    hold = bool(reasons or missing)
    data = dict(inventory='VERIFIED' if known else 'UNKNOWN',
                active_jobs=len(view.demands) if known else None, cap=view.cap,
                S_seen=seen, S_unseen=unseen, S_requested=view.requested, observed_gap=gap, total=total,
                eligibility='HOLD' if hold else 'RESOURCE_WINDOW_ONLY', flags=view.flags,
                not_evaluated=view.not_evaluated, selected_request_id=None)
    return response(p, 'get_available_resources', data, reasons, missing, hold=hold)


def axes(r):
    values = {}
    for key, allowed in AXES.items():
        value = getattr(r, key)
        values[key] = value if value in allowed else 'UNKNOWN'
    if r.scope in ('ACCOUNTING_ONLY', 'INVENTORY') or (r.scope == 'LINKED' and not r.identity_verified):
        for key in AXES:
            if key != 'scheduler':
                values[key] = 'UNKNOWN'
    return values


def previous_day(ctx):
    if ctx.timezone not in ('UTC', 'Asia/Seoul'):
        raise Stop('TIME_UNKNOWN')
    try:
        zone = timezone.utc if ctx.timezone == 'UTC' else ZoneInfo(ctx.timezone)
        today = datetime.fromtimestamp(ctx.as_of, zone).replace(hour=0, minute=0, second=0, microsecond=0)
        return (today-timedelta(days=1)).timestamp(), today.timestamp()
    except (ZoneInfoNotFoundError, OverflowError, ValueError, OSError):
        raise Stop('TIME_UNKNOWN') from None


def calculations(p, args):
    registered = args['view'] == 'CALCULATIONS'
    yesterday = args['window'] == 'ENDED_YESTERDAY'
    m = p.snapshot.manifest
    complete = m.completeness and p.snapshot.records_complete and not p.snapshot.observation.quality
    missing = []
    if yesterday:
        if m.clock_basis != 'UNIX_SECONDS':
            raise Stop('TIME_UNKNOWN')
        start, end = previous_day(p.ctx)
        complete = complete and p.snapshot.history_complete
    rows = {}
    for key, r in p.records.items():
        if registered != r.registered:
            continue
        if yesterday:
            if (r.ended_at is None or r.scheduler != 'TERMINAL'
                    or r.observed_at > p.ctx.as_of):
                if (r.ended_at is not None or r.scheduler not in AXES['scheduler']
                        or r.scheduler in ('TERMINAL', 'UNKNOWN', 'AWAITING_ACCOUNTING', 'CONFLICT')):
                    complete = False
                    missing.append('END_TIME_UNKNOWN')
                continue
            if not start <= r.ended_at < end:
                continue
        if not r.identity_verified:
            complete = False
            missing.append('PROJECT_BINDING_UNKNOWN')
        rows[key] = r
    selected, cursor = p.page('list_calculations', args, rows)
    items = []
    for r in selected:
        a = axes(r)
        items.append(dict(record_ref=p.ref('r', r.access.key), scope=r.scope, ended_at=r.ended_at,
                          evidence_ref=p.cite(r.scope, r.access.key, r.observed_at),
                          **{k:a[k] for k in ('scheduler', 'execution', 'scientific_gate')}))
    if not items:
        p.cite('INVENTORY', 'project', m.observed_at)
    return response(p, 'list_calculations', dict(items=items, next_cursor=cursor, complete=complete),
                    [] if complete else ['PARTIAL_COVERAGE'], missing)


def record(p, args):
    records = p.records
    key = p.resolve('r', args['record_ref'], records)
    r = records[key]
    p.ref('r', key)
    p.cite(r.scope, key, r.observed_at)
    return r


def status(p, args):
    r = record(p, args)
    a = axes(r)
    data = dict(record_ref=args['record_ref'], scope=r.scope, identity_verified=r.identity_verified,
                **a, failed=r.failed, exit_status=r.exit_status, coverage=[r.scope])
    reasons, missing = [], []
    if not r.identity_verified:
        missing.append('IDENTITY_UNVERIFIED')
    if r.scope in ('ACCOUNTING_ONLY', 'HISTORICAL_SUMMARY'):
        reasons.append(r.scope)
    if a['execution'] == 'REJECTED':
        reasons.append('EXECUTION_REJECTED')
    if a['collector'] == 'HELD' or a['scientific_gate'] == 'PENDING':
        reasons.append('DECISION_PENDING')
    if a['scheduler'] == 'UNKNOWN':
        missing.append('STATUS_UNKNOWN')
    return response(p, 'get_job_status', data, reasons, missing)


def results(p, args):
    r = record(p, args)
    a = axes(r)
    data = dict(record_ref=args['record_ref'], scope=r.scope, metrics=[],
                **{k:a[k] for k in ('execution', 'output', 'scf', 'collector', 'scientific_gate')})
    decision = next((v for v in p.snapshot.results if v.record == r.access.key), None)
    eligible = (r.identity_verified and r.scope == 'LINKED' and r.scheduler == 'TERMINAL'
                and r.submission == 'SUBMITTED' and p.snapshot.manifest.clock_basis == 'UNIX_SECONDS'
                and not p.snapshot.observation.quality
                and r.failed == r.exit_status == 0 and type(r.failed) is type(r.exit_status) is int
                and a['execution'] == 'PASS' and a['output'] == a['scf'] == 'VERIFIED'
                and a['collector'] == 'ACCEPTED' and a['scientific_gate'] == 'APPROVED'
                and decision and decision.public is True and decision.revoked is False
                and decision.decision == 'VALIDATED' and (decision.protocol, decision.version) in PROTOCOLS
                and type(decision.evidence_key) is str and decision.evidence_key
                and timestamp(decision.observed_at)
                and r.ended_at is not None and r.ended_at <= decision.observed_at <= p.ctx.as_of
                and r.observed_at <= p.ctx.as_of)
    if not eligible:
        return response(p, 'inspect_results', data, ['RESULT_NOT_VALIDATED'],
                        [] if r.identity_verified else ['IDENTITY_UNVERIFIED'], hold=True)
    group = args['metric_group']
    missing = False
    seen = set()
    for item in decision.metrics:
        spec = METRICS.get(item.metric)
        if spec and group not in ('SUMMARY', spec[0]):
            continue
        if not (spec and item.public is True and item.unit == spec[1] and item.basis in spec[2]
                and item.protocol == decision.protocol and item.evidence_key == decision.evidence_key):
            missing = True
            continue
        if (item.metric, item.basis) in seen or (item.metric == 'SCF_ITERATIONS' and
                not (type(item.value_decimal) is str and item.value_decimal.isascii()
                     and item.value_decimal.isdecimal() and not item.value_decimal.startswith('0'))):
            raise Stop('OUTPUT_INVALID')
        seen.add((item.metric, item.basis))
        ev = p.cite('VALIDATION', (decision.record, decision.evidence_key), decision.observed_at)
        data['metrics'].append(dict(metric=item.metric, value_decimal=item.value_decimal, unit=item.unit,
                                    basis=item.basis, protocol_ref=p.ref('protocol', item.protocol, decision.version),
                                    evidence_ref=ev))
    if not data['metrics'] or missing:
        return response(p, 'inspect_results', data, ['METRIC_UNAVAILABLE'], hold=not data['metrics'])
    return response(p, 'inspect_results', data)


def templates(p, args):
    subject = args['subject_ref']
    subjects = p.subjects
    key = p.resolve('s', subject, subjects) if subject else None
    rows = {}
    complete = p.snapshot.catalog_complete
    for r in p.snapshot.templates:
        if not (p.visible(r.access) and r.subject in subjects and key in (None, r.subject)):
            continue
        if (not all(type(v) is str and v for v in (r.subject, r.revision, r.method, *r.spins))
                or not all(len(pair) == 2 and all(type(v) is str and v for v in pair)
                           for pair in r.options)):
            complete = False
            continue
        rows[r.access.key] = r
    page, cursor = p.page('list_templates', args, rows)
    items = []
    for row in page:
        if row.stage not in ('RELAX', 'STATIC', 'DOS', 'REVIEW'):
            raise Stop('OUTPUT_INVALID')
        items.append(dict(subject_ref=p.ref('s', row.subject), template_ref=p.ref('t', row.access.key),
                          revision_ref=p.ref('v', row.access.key, row.revision),
                          method_refs=[p.ref('m', row.method)], spin_refs=[p.ref('sp', s) for s in row.spins],
                          stages=[row.stage], allowed_options=[dict(field_id=p.ref('f', k), option_ref=p.ref('o', v))
                                                              for k,v in row.options],
                          evidence_ref=p.cite('PLAN', row.access.key, None)))
    complete = complete and bool(rows)
    if not items:
        p.cite('PLAN', 'catalog', None)
    return response(p, 'list_templates', dict(items=items, next_cursor=cursor, complete=complete),
                    [] if complete else ['CATALOG_INCOMPLETE'], static=True)
