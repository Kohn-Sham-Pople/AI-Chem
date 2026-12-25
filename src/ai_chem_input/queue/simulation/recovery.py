"""Replay evidence, never convert a mock server audit row into a binding."""
from contextlib import closing
from dataclasses import asdict

from ...config import loads
from ...errors import require
from ...monitoring import replay
from ...monitoring.identity import fingerprint
from ...paths import read_small, safe_path
from ...provenance import canonical
from ...submission.receipts import read_outcome
from ...submission.reconcile import outcome_state
from ..resources import snapshot
from .lab import audit, text
from .server import command


def cross_check(lab, rows, calls):
    """Independent negative checks also catch rollback of the DB *and* its checkpoint."""
    armed = {r['intent_id']: r for r in rows if r['dispatch_fence']}
    fences = safe_path(lab.ledger)
    names = {p.name for p in fences.iterdir()} if fences.exists() else set()
    require(names == {key+'.json' for key in armed}, 'FENCE_DIVERGENCE')
    root = safe_path(lab.state/'submissions')
    if root.exists():
        for directory in root.iterdir():
            safe_path(directory)
            require(directory.name in {r['intent_id'] for r in rows}, 'ORPHAN_EVIDENCE')
            if directory.name not in armed:
                require(all(p.name in ('argv.json', 'intent.json') for p in directory.iterdir()),
                        'UNARMED_RECEIPT')
    by_intent = {}
    for call in calls:
        key = call['intent_id']
        require(key in armed and key not in by_intent and call['identity_json'] == armed[key]['record_json']
                and call['submitted'] == armed[key]['armed_at'], 'SERVER_DIVERGENCE')
        by_intent[key] = call
    return by_intent


def export_submission(lab, row, call):
    key = row['intent_id']
    attempt = lab.attempt(key)
    root = lab.state/'submissions'/key
    fence = loads(read_small(lab.ledger/(key+'.json')))
    require(attempt and fence == dict(intent_id=key, request_digest=row['request_digest'],
                                      state_epoch=lab.profile['state_epoch'])
            and read_small(root/'intent.json') == row['record_json'].encode()
            and read_small(root/'argv.json') == attempt['command_json'].encode() == canonical(asdict(command(row))),
            'DISPATCH_EVIDENCE')
    export = dict(intent=loads(row['record_json']), dispatch_fence=1, armed_at=row['armed_at'],
                  fence=fence, command_digest=attempt['command_digest'])
    receipt = read_outcome(lab, row)
    job = row['job_id']
    if receipt:
        value, sha = receipt
        require(call and (not value['parsed_job_id'] or value['parsed_job_id'] == call['job_id'])
                and (value['spawn_status'] == 'SPAWN_FAILED') == (call['mode'] == 'before_accept'),
                'RECEIPT_CONFLICT')
        export['receipt'] = dict(result=value, sha256=sha, stdout=read_small(root/'qsub.stdout').decode(),
                                 stderr=read_small(root/'qsub.stderr').decode())
    else:
        require(not attempt['receipt_sha256'] and not any((root/name).exists() for name in
                ('qsub.stdout', 'qsub.stderr')), 'RECEIPT_INCOMPLETE')
    if job:
        require(call and job == call['job_id'], 'BINDING_CONFLICT')
        # A recovered timeline starts with a token query. Do not retrospectively
        # assert knowledge of a job ID before that first observation.
        if receipt and value['parsed_job_id']:
            with closing(lab.connect()) as db:
                export['binding'] = dict(db.execute('SELECT * FROM scheduler_bindings WHERE intent_id=?',
                                                    (key,)).fetchone())
    return export, attempt


def history(lab, key, batch):
    ref = fingerprint([key, batch])
    with lab.transaction() as db:
        db.execute('INSERT OR IGNORE INTO scheduler_observations VALUES(?,?,?,?,?,?)',
                   (ref, key, batch['observed_at'], 'mock', 'RAW', fingerprint(batch)))
        db.execute('INSERT OR IGNORE INTO samples VALUES(?,?)', (ref, text(batch)))
        return [loads(r[0]) for r in db.execute(
            'SELECT raw FROM samples JOIN scheduler_observations ON digest=observation_id '
            'WHERE intent_id=? ORDER BY captured_at, digest', (key,))]


def recover(lab, server, captured, case):
    """Called with global lock. No permit can be reconstructed by this function."""
    rows = lab.all_intents()
    calls = cross_check(lab, rows, captured[1])
    actions, pending = [], None
    for row in rows:
        key = row['intent_id']
        require(key not in case['ledger'], 'LEDGER_CONFLICT')
        if not row['dispatch_fence']:
            require(pending is None and row['state'] == 'SUBMIT_PENDING' and not row['job_id']
                    and not lab.attempt(key), 'PENDING_INVALID')
            pending = row
            continue
        call = calls.get(key)
        export, attempt = export_submission(lab, row, call)
        receipt = export.get('receipt')
        parsed = receipt['result']['parsed_job_id'] if receipt else None
        # Use the original receipt selector throughout the evidence timeline.
        # Recovery can learn an ID between two locked reads of the same tick.
        # Changing the query alone would look like a conflicting observation.
        # M3-A still checks each subsequent candidate against the recovered ID.
        batch = server.observe(captured, row, parsed)
        require(batch['complete'] is True, 'SNAPSHOT_INCOMPLETE')
        data = dict(schema_version=1, source='synthetic_sge', profile=lab.profile, as_of=lab.now,
                    submission=export, observations=history(lab, key, batch))
        case['ledger'][key] = data
        report = replay(data)
        sub, sched = (report['axes'][k] for k in ('submission', 'scheduler'))
        job = report['ids']['job_id']
        state = sub['state']
        if job:
            require(call and call['job_id'] == job, 'SERVER_DIVERGENCE')
        require(not row['job_id'] or job == row['job_id'], 'BINDING_CONFLICT')
        require(state != 'UNKNOWN', sub['reasons'][0])
        terminal = report['release_eligible']
        if terminal:
            # M3-A proves identity + accounting. Also require the complete M3-D inventory.
            snapshot(captured[0], case['policy_evidence'], lab.profile, lab.now)
        if receipt and not attempt['receipt_sha256']:
            value = receipt['result']
            row = lab.transition(row, outcome_state(value), 'DURABLE_RECEIPT', parsed, receipt['sha256'])
            lab.checkpoint()
            actions.append('RECOVER_RECEIPT')
        adopted = job and not row['job_id'] and state == 'SUBMITTED'
        released = terminal and not row['terminal_observed']
        if adopted or released or state != row['state']:
            action = ('RECOVER_BINDING' if adopted else 'TERMINAL' if released else state)
            lab.transition(row, state, action, job if adopted else None, fingerprint(report), terminal)
            lab.checkpoint()
            actions.append(action)
        if sched['state'] in ('UNKNOWN', 'CONFLICT', 'AWAITING_ACCOUNTING') or report['review_required']:
            actions.extend(sched['reasons'])
        if state in ('SUBMISSION_UNCERTAIN', 'IDENTITY_CONFLICT', 'REVIEW_REQUIRED'):
            actions.append('FENCED_REVIEW_REQUIRED')
        with lab.transaction() as db:
            audit(db, lab.now, 'REPLAY', dict(intent_id=key, evidence=fingerprint(report),
                                              submission=sub, scheduler=sched, release_eligible=terminal))
    return pending, actions
