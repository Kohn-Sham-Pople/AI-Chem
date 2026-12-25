"""Evaluate exported observations. All clocks and policy inputs come from the case."""
from ..config import identifier
from ..errors import InputError, require
from .identity import fingerprint, instant, job_number, submission
from .scheduler import observe

POLICY = 'm3-a-v1'
AXES = ('submission', 'scheduler', 'execution', 'output', 'scf', 'collector', 'scientific_gate')
INVALID = (InputError, KeyError, TypeError, ValueError, AttributeError, OverflowError, IndexError)
CONFLICT = {'IDENTITY_CONFLICT', 'BINDING_CONFLICT', 'DETAIL_CONFLICT', 'WEAK_IDENTITY',
            'MASTER_CONFLICT', 'TASK_CONFLICT', 'LIVE_TERMINAL_CONFLICT', 'LIVE_STATE_CONFLICT',
            'OBSERVATION_CONFLICT', 'TERMINAL_CHANGED'}


def axis(state, *reasons, **values):
    return dict(state=state, reasons=list(reasons), **values)


def missing(report, reason):
    for name in AXES:
        report['axes'].setdefault(name, axis('UNKNOWN', reason))


def findings(report, record):
    """Keep existing decisions distinct from observations. Never issue an approval."""
    axes = report['axes']
    allowed = {'output': ('VERIFIED', 'REJECTED', 'INVALID'),
               'scf': ('VERIFIED', 'NOT_CONVERGED', 'REJECTED'),
               'collector': ('HELD', 'ACCEPTED', 'REJECTED'),
               'scientific_gate': ('PENDING', 'REJECTED', 'APPROVED')}
    for key, states in allowed.items():
        value = record.get(key)
        if value in states:
            if value == 'APPROVED':
                if report['source'] == 'synthetic_summary' or not record.get('official_decision_id'):
                    axes[key] = axis('UNKNOWN', 'OFFICIAL_DECISION_MISSING')
                    continue
                report['evidence_refs'].append('decision:' + identifier(record['official_decision_id']))
            axes[key] = axis(value, 'RECORDED_' + key.upper() + '_' + value)
    process = record.get('execution')
    if not isinstance(process, dict):
        return
    scheduler = axes['scheduler']
    code = process.get('exit_status')
    require(code is None or (type(code) is int and 0 <= code <= 255), 'EXIT_INVALID')
    cleanup = process.get('cleanup')
    require(cleanup in (None, 'REAPED', 'FORCED'), 'CLEANUP_INVALID')
    details = dict(exit_status=code, cleanup=cleanup)
    if process.get('supervisor_exit') == 'NOT_INDEPENDENTLY_OBSERVED':
        details['supervisor_exit'] = 'NOT_INDEPENDENTLY_OBSERVED'
    for key, expected in (('runtime_integrity', 'OBSERVED_AT_SAMPLES'),
                          ('mapping_coverage', 'SNAPSHOTS_ONLY'),
                          ('scope', 'BASH_LAUNCHER_32_RANKS_AND_TRACED_CHILDREN')):
        if process.get(key) == expected:
            details[key] = expected
    if 'natural_waits' in process:
        count = process['natural_waits']
        require(type(count) is int and count >= 0, 'WAIT_COUNT_INVALID')
        details['natural_waits'] = count
    if 'waitpid_status' in process:
        require(type(process['waitpid_status']) is int and code is not None
                and process['waitpid_status'] == code << 8, 'WAIT_INVALID')
        details['waitpid_status'] = process['waitpid_status']
    issues = []
    if process.get('timeout') is True:
        issues.append('TIMEOUT')
    if cleanup == 'FORCED' or process.get('forced_phase') is not None:
        issues.append('FORCED_CLEANUP')
    if process.get('status') == 'SIGNALED':
        issues.append('SIGNALED')
    if process.get('supervisor_failure') is not None:
        issues.append('SUPERVISOR_FAILURE')
    if code:
        issues.append('NONZERO_EXIT')
    if scheduler.get('task_failure'):
        issues.append('PE_TASK_FAILURE')
    if scheduler.get('failed'):
        issues.append('SCHEDULER_FAILURE')
    if code is not None and scheduler.get('exit_status') not in (None, code):
        issues.append('ACCOUNTING_DISAGREEMENT')
    if process.get('disposition') == 'REJECTED':
        issues.append('RECORDED_REJECTION')
    if issues:
        state = 'REJECTED'
        if 'ACCOUNTING_DISAGREEMENT' in issues and 'RECORDED_REJECTION' not in issues:
            state = 'ACCOUNTING_DISAGREEMENT'
        axes['execution'] = axis(state, *issues, **details)
    elif (process.get('disposition') == 'PASS' and process.get('status') == 'EXITED'
          and code == 0 and cleanup == 'REAPED' and process.get('timeout') is False
          and process.get('forced_phase', False) is None and process.get('supervisor_failure', False) is None
          and details.get('natural_waits', 0) > 0 and scheduler['state'] == 'TERMINAL'
          and scheduler.get('failed') == scheduler.get('exit_status') == 0):
        axes['execution'] = axis('PASS', 'RECORDED_PASS_MATCHES_ACCOUNTING', **details)
    else:
        axes['execution'] = axis('UNKNOWN', 'EXECUTION_EVIDENCE_INCOMPLETE', **details)


def summary(case, report):
    """A public summary has no ledger, raw queries, release eligibility or trusted IDs."""
    require(not {'submission', 'observations', 'profile', 'review'}.intersection(case), 'MIXED_SOURCES')
    record = case['summary']
    require(fingerprint(record) == case['summary_sha256'], 'SUMMARY_INTEGRITY')
    require(instant(record['observed_at']) <= report['as_of'], 'FUTURE_EVIDENCE')
    report['observed_at'] = record['observed_at']
    report['ids']['job_id'] = job_number(record['job_id'])
    report['evidence_refs'].extend([identifier(record['reference']), 'summary:' + fingerprint(record)])
    report['reservation'] = 'NOT_APPLICABLE'
    axes = report['axes']
    axes['submission'] = axis('UNKNOWN', 'NO_LEDGER_SUMMARY_ONLY')
    sched = record.get('scheduler', {})
    if sched.get('state') == 'TERMINAL':
        values = {key: sched.get(key) for key in ('failed', 'exit_status')}
        require(all(v is None or (type(v) is int and 0 <= v <= 255) for v in values.values()),
                'SUMMARY_TERMINATION_INVALID')
        axes['scheduler'] = axis('TERMINAL', 'REPORTED_TERMINAL_ONLY', **values)
    else:
        axes['scheduler'] = axis('UNKNOWN', 'NO_SCHEDULER_RECORD')
    findings(report, record)


def timeline(case, report, row, state, known, bound_time):
    profile = case['profile']
    batches = {}
    for batch in case.get('observations', []):
        if 'observation_source' in batch:
            require((case['source'], batch['observation_source']) in
                    (('archived_sge','field_sge'), ('synthetic_sge','synthetic_capture')), 'MIXED_SOURCES')
        at = instant(batch['observed_at'])
        if at <= report['as_of']:
            require(fingerprint(batches.setdefault(at, batch)) == fingerprint(batch), 'OBSERVATION_CONFLICT')
    # Count each acquisition once, even if repackaged under another capture label.
    seen = {}
    end = None
    waiting_since = None
    attempts = 0
    scheduler = axis('UNKNOWN', 'NO_OBSERVATION')
    job = known
    reason = 'DURABLE_BINDING' if case['submission'].get('binding') else 'DURABLE_RECEIPT'
    if state == 'SUBMISSION_UNCERTAIN':
        reason = 'IDENTITY_NOT_OBSERVED'
    for at, batch in sorted(batches.items()):
        queries = batch.get('queries')
        require(isinstance(queries, list), 'OBSERVATION_INVALID')
        ref = fingerprint(sorted(fingerprint(q) for q in queries))
        scope = fingerprint([batch.get('defaults'), batch.get('profile_sha256')])
        if ref in seen:
            require(seen[ref] == scope, 'OBSERVATION_CONFLICT')
            continue
        seen[ref] = scope
        report['observed_at'] = at
        report['evidence_refs'].append('observation:' + fingerprint(batch))
        report['observation_count'] += 1
        event = dict(observed_at=at, evidence_ref=report['evidence_refs'][-1])
        report['history'].append(event)
        try:
            candidate, label, data = observe(batch, profile, row, known, bound_time, job)
        except INVALID as exc:
            code = getattr(exc, 'code', 'OBSERVATION_INVALID')
            event.update(state='UNKNOWN', reason=code)
            if code in CONFLICT:
                raise
            candidate, label, data = None, 'UNKNOWN', {}
            scheduler = axis(label, code)
        else:
            if end is not None and (label != 'TERMINAL' or end != data):
                raise InputError('TERMINAL_CHANGED')
            if label == 'TERMINAL':
                reasons = ['EXACT_MASTER']
                for key, issue in (('failed', 'SCHEDULER_FAILURE'), ('exit_status', 'NONZERO_ACCOUNTING'),
                                   ('task_failure', 'PE_TASK_FAILURE')):
                    if data[key]:
                        reasons.append(issue)
                scheduler = axis(label, *reasons, **data)
            else:
                scheduler = axis(label, 'EXACT_ACTIVE_JOB' if candidate else 'NO_ACCOUNTING_YET', **data)
        event.update(state=scheduler['state'], reason=scheduler['reasons'][0])
        if candidate:
            require(state != 'NOT_DISPATCHED', 'IDENTITY_CONFLICT')
            job, bound_time = candidate['job_id'], candidate['qsub_time']
            report['ids']['job_id'] = job
            state, reason = 'SUBMITTED', 'EXACT_SCHEDULER_IDENTITY'
            if label == 'TERMINAL':
                end = data
            waiting_since, attempts = None, 0
        else:
            if waiting_since is None:
                waiting_since = row['armed_at'] if state == 'SUBMISSION_UNCERTAIN' else at
            attempts += 1
    if not seen and state == 'SUBMISSION_UNCERTAIN':
        waiting_since = row['armed_at']
    if state != 'NOT_DISPATCHED' and waiting_since is not None and (
            report['as_of'] - waiting_since >= profile['reconcile_grace_seconds']
            or attempts >= profile['reconcile_max_observations']):
        scheduler['reasons'].append('RECONCILE_LIMIT')
        if state == 'SUBMISSION_UNCERTAIN':
            state, reason = 'REVIEW_REQUIRED', 'RECONCILE_LIMIT'
    axes = report['axes']
    axes['submission'] = axis(state, reason)
    axes['scheduler'] = scheduler
    if scheduler['state'] == 'TERMINAL':
        report['reservation'] = 'TERMINAL_EVIDENCE_ONLY'
        report['release_eligible'] = True
    elif state == 'NOT_DISPATCHED':
        report['reservation'] = 'NOT_APPLICABLE'
    return bound_time


def ledger(case, report):
    require('summary' not in case, 'MIXED_SOURCES')
    row, state, known, bound_time = submission(case)
    report['ids'].update(request_id=row['request']['request_id'], intent_id=row['intent_id'],
                         run_instance_id=row['run_instance_id'], job_id=known)
    report['profile_sha256'] = fingerprint(case['profile'])
    report['evidence_refs'].append('submission:' + fingerprint(case['submission']))
    bound_time = timeline(case, report, row, state, known, bound_time)
    review = case.get('review')
    if review is not None:
        require(report['release_eligible'] and case['review_sha256'] == fingerprint(review)
                and review['profile_sha256'] == report['profile_sha256']
                and review['ids'] == report['ids'] and review['qsub_time'] == bound_time
                and review['manifest_sha256'] == row['manifest_sha256']
                and report['axes']['scheduler']['end_time'] <= instant(review['observed_at']) <= report['as_of'],
                'REVIEW_UNBOUND')
        report['review_at'] = review['observed_at']
        report['evidence_refs'].append('review:' + fingerprint(review))
        findings(report, review)


def replay(case):
    """Common provenance and IDs apply to every axis. No report performs a transition."""
    require(isinstance(case, dict) and type(case.get('schema_version')) is int
            and case['schema_version'] == 1 and case.get('source') in
            ('synthetic_sge', 'archived_sge', 'synthetic_summary'), 'CASE_SCHEMA')
    report = dict(schema_version=1, policy_version=POLICY, source=case['source'],
                  input_sha256=fingerprint(case), as_of=None, observed_at=None, review_at=None,
                  profile_sha256=None, evidence_refs=[], observation_count=0, history=[],
                  ids=dict(request_id=None, intent_id=None, run_instance_id=None, job_id=None),
                  axes={}, reservation='HOLD', release_eligible=False, child_eligible=False,
                  dispatch_allowed=False, reference_eligible=False)
    try:
        report['as_of'] = instant(case.get('as_of'))
        if case['source'] == 'synthetic_summary':
            summary(case, report)
        else:
            ledger(case, report)
    except INVALID as exc:
        reason = getattr(exc, 'code', 'MISSING_OR_INVALID_EVIDENCE')
        if reason in CONFLICT:
            if report['history']:
                report['history'][-1].update(state='CONFLICT', reason=reason)
            status = 'IDENTITY_CONFLICT' if reason in ('IDENTITY_CONFLICT', 'BINDING_CONFLICT') else 'REVIEW_REQUIRED'
            report['axes']['submission'] = axis(status, reason)
            report['axes']['scheduler'] = axis('CONFLICT', reason)
        missing(report, reason)
    missing(report, 'NO_RECORDED_DECISION')
    report['unresolved'] = [key for key in AXES if report['axes'][key]['state'] in
                            ('UNKNOWN', 'SUBMISSION_UNCERTAIN', 'REVIEW_REQUIRED', 'IDENTITY_CONFLICT',
                             'AWAITING_ACCOUNTING', 'CONFLICT', 'ACCOUNTING_DISAGREEMENT', 'HELD', 'PENDING')]
    review_reasons = CONFLICT | {'RECONCILE_LIMIT', 'ACCOUNTING_DISAGREEMENT', 'RECEIPT_INVALID',
                                 'FENCE_UNVERIFIED', 'INTENT_DIGEST', 'REVIEW_UNBOUND'}
    report['review_required'] = any(reason in review_reasons for value in report['axes'].values()
                                    for reason in value['reasons'])
    return report
