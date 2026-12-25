"""A synthetic queue adapter. There is no operational config, runner or live switch."""
import shutil
import sqlite3
from contextlib import closing

from ...config import identifier, loads
from ...errors import InputError, require
from ...monitoring.identity import fingerprint
from ...paths import private_dir, read_small, write_new
from ...provenance import canonical
from ...submission import receipts
from ...submission.models import SubmissionPlan, VerifiedBundle
from ...submission.reconcile import outcome_state
from ..models import DIMENSIONS, POLICY, exact, number
from ..preview import preview, normalize, INVALID
from .lab import Lab, audit, text
from .recovery import recover
from .server import Server, RESPONSES, command

LIMIT = 32 * 1024 * 1024


def seed(case):
    pinned = {k: case[k] for k in ('profile', 'policy_version', 'policy_evidence',
                                   'ledger', 'settled', 'summaries', 'artifact_refs')}
    # The live status can revoke an existing proof. It cannot update the
    # expected hashes to match replacement bytes in the same recheck.
    pinned['validation_scope'] = {
        name: {k: v for k, v in proof.items() if k not in ('status', 'revoked')}
        for name, proof in case['validations'].items()}
    return fingerprint(pinned)


def create(case, artifacts=None):
    """Initialize only a private temporary simulation. Inventory comes from the mock server."""
    data = normalize(case)
    data.pop('inventory', None)
    data.setdefault('artifact_refs', [])
    lab = Lab.create(data['profile'])
    try:
        initialize(lab, data, artifacts)
    except BaseException:
        shutil.rmtree(lab.root)
        raise
    return lab.root


def initialize(lab, data, artifacts):
    lab.register(data['batches'])
    data['batches'] = lab.batches()
    write_new(lab.root/'world.json', canonical(data))
    files = private_dir(lab.root/'files')
    for name, value in (artifacts or {}).items():
        require(identifier(name) in data['artifact_refs'], 'ARTIFACT_REFS')
        write_new(files/(name+'.fixture'), value)
    with lab.transaction() as db:
        audit(db, data['as_of'], 'SEED', seed(data))
        active = sorted(k for k, v in data['validations'].items()
                        if v.get('status') == 'VALIDATED' and v.get('revoked') is False)
        audit(db, data['as_of'], 'ACTIVE_PROOFS', active)
    Server(lab, create=True)


def world(lab):
    data = normalize(loads(read_small(lab.root/'world.json', LIMIT)))
    with closing(lab.connect()) as db:
        require(text(seed(data)) == db.execute("SELECT detail FROM audit WHERE event='SEED'").fetchone()[0]
                and canonical(data['profile']) == canonical(lab.profile), 'SEED_CHANGED')
        require(canonical(data['batches']) == canonical(lab.batches()), 'REGISTRATION_CHANGED')
        active = loads(db.execute("SELECT detail FROM audit WHERE event='ACTIVE_PROOFS'").fetchone()[0])
        require(all(k in active or v.get('status') != 'VALIDATED' or v.get('revoked') is not False
                    for k, v in data['validations'].items()), 'NEW_VALIDATION')
        for bid, run, amount in db.execute('SELECT batch_id,run_instance_id,amount FROM settlements '
                                           'JOIN reservations USING(intent_id)'):
            data['settled'][bid][run] = loads(amount)
    data['as_of'] = lab.now
    for group in ('ledger', 'summaries'):
        for item in data[group].values():
            if item.get('state') != 'SUBMIT_PENDING':
                item['as_of'] = lab.now
    files = {ref: read_small(lab.root/'files'/(identifier(ref)+'.fixture'), 65536)
             for ref in data['artifact_refs']}
    return data, files


def plan_for(case, decision):
    n, = (n for b in case['batches'] for n in b['nodes'] if n['node_id'] == decision['node_id'])
    bundle = n['bundle']
    view = VerifiedBundle(bundle['path'], n['request']['expected_manifest_sha256'],
                          canonical(bundle['manifest']), canonical(bundle['resolved']))
    return SubmissionPlan(canonical(n['request']), b'{}', '', fingerprint(case['profile']), view,
                          decision['calculation_key'], decision['bundle_key'], decision['request_digest'],
                          canonical(dict(mock=True)))


def selection(report):
    return next((item for item in report['decisions'].values() if item['state'] == 'SELECTED'), None)


class Controller:
    def __init__(self, root):
        self.lab = Lab(root)
        self.server = Server(self.lab)

    def settle(self, key, amount):
        """Explicit synthetic usage, independent of the terminal reservation release."""
        exact(amount, DIMENSIONS)
        require(number(amount['jobs']) == 1, 'SETTLEMENT_JOBS')
        for value in amount.values():
            number(value)
        lab = self.lab
        with lab.locked():
            row = lab.lookup(intent_id=key)
            require(row and row['terminal_observed'], 'NOT_TERMINAL')
            with lab.transaction() as db:
                db.execute('INSERT OR IGNORE INTO settlements VALUES(?,?)', (key, text(amount)))
                require(db.execute('SELECT amount FROM settlements WHERE intent_id=?', (key,)).fetchone()[0]
                        == text(amount), 'SETTLEMENT_CONFLICT')
                audit(db, row['updated_at'], 'SETTLED', [key, amount])

    def _preview(self):
        lab = self.lab
        data, files = world(lab)
        captured = self.server.capture(lab.now)
        data['inventory'] = captured[0]
        pending, actions = recover(lab, self.server, captured, data)
        # Only this exact pending candidate may count as requested instead of
        # reserved. No other selection can proceed while it is outstanding.
        report = preview(data, files)
        chosen = selection(report)
        if pending:
            require(chosen and chosen['request_digest'] == pending['request_digest']
                    and chosen['request_id'] == loads(pending['record_json'])['request']['request_id'],
                    'PENDING_RECHECK_BLOCKED')
            actions.append('RESUME_PENDING')
        return report, plan_for(data, chosen) if chosen else None, actions

    def _result(self, cycle, report, actions):
        lab = self.lab
        rows = lab.all_intents()
        row = rows[-1] if rows else {}
        costs = lab.reservations()
        with closing(lab.connect()) as db:
            recovered = db.execute("SELECT count(DISTINCT intent_id) FROM submission_events WHERE "
                                   "reason='RECOVER_BINDING' OR (reason='DURABLE_RECEIPT' "
                                   "AND new_state='SUBMITTED')").fetchone()[0]
        usage = report['resource_breakdown'] or {}
        return dict(cycle_id=cycle, as_of=lab.now, selected_request_id=report['selected_request_id'],
                    input_digest=report['input_digest'], intent_id=row.get('intent_id'),
                    scheduler_job_id=row.get('job_id'), submission_state=row.get('state'),
                    dispatch_fence=bool(row.get('dispatch_fence')), recovered_bindings=recovered,
                    unresolved_submissions=sum(r['state'] not in ('SUBMITTED','NOT_DISPATCHED','SUBMIT_PENDING')
                                               for r in rows),
                    active_controller_jobs=max(usage.get('active_controller', 0), sum(r['active'] for r in costs)),
                    reservations=costs,
                    S_seen=usage.get('S_seen'), S_unseen=usage.get('S_unseen'),
                    S_requested=usage.get('S_requested'), budget=report['budget_breakdown'],
                    blocked=report['blocked'], global_reasons=report['global_reasons'],
                    recovery_action=list(dict.fromkeys(actions)), scientific_gate='PENDING',
                    live_dispatch_allowed=False, **self.server.metrics())

    def _record(self, cycle, report, key=None, result=None):
        lab = self.lab
        decision = text(dict(operation=self.operation, selected=report['selected_request_id'], blocked=report['blocked'],
                             resources=report['resource_breakdown'], budget=report['budget_breakdown'],
                             evidence=report['evidence_refs']))
        with lab.transaction() as db:
            db.execute('INSERT INTO cycles VALUES(?,?,?,?,?,?,?)', (cycle, lab.now, POLICY, report['input_digest'],
                                                                     decision, key, text(result) if result else None))
            audit(db, lab.now, 'CYCLE', [cycle, report['input_digest'], key])

    def _recover_cycles(self, report, actions):
        lab = self.lab
        with closing(lab.connect()) as db:
            interrupted = db.execute('SELECT * FROM cycles WHERE result IS NULL').fetchall()
        for prior in interrupted:
            row = lab.lookup(intent_id=prior['intent_id'])
            require(row is not None, 'ORPHAN_CYCLE')
            actions.append('RECONSTRUCT_CYCLE')
            result = self._result(prior['cycle_id'], report, actions)
            result.update(selected_request_id=loads(prior['decision'])['selected'],
                          input_digest=prior['input_digest'], as_of=prior['as_of'], reconstructed_at=lab.now)
            with lab.transaction() as db:
                db.execute('UPDATE cycles SET result=? WHERE cycle_id=? AND result IS NULL',
                           (text(result), prior['cycle_id']))
                audit(db, lab.now, 'RECONSTRUCT_CYCLE', [prior['cycle_id'], row['state']])

    def _cached(self, cycle):
        with closing(self.lab.connect()) as db:
            old = db.execute('SELECT * FROM cycles WHERE cycle_id=?', (cycle,)).fetchone()
            if old:
                require(old['as_of'] == self.lab.now and loads(old['decision'])['operation'] == self.operation,
                        'CYCLE_ID_CONFLICT')
                if old['result']:
                    return loads(old['result'])
            require(self.lab.now >= db.execute('SELECT max(at) FROM audit').fetchone()[0], 'CLOCK_ROLLBACK')

    def worker(self, cycle_id, now, **kwargs):
        return self.cycle(cycle_id, now, **kwargs)

    def inbox(self, request_id, cycle_id, now, **kwargs):
        return self.cycle(cycle_id, now, request_id=identifier(request_id), **kwargs)

    def cycle(self, cycle_id, now, *, mode='ok', handoff=True, request_id=None, hook=None):
        """An injected hook is test-only and cannot be supplied through JSON."""
        try:
            return self._cycle(identifier(cycle_id), number(now), mode, handoff, request_id, hook or (lambda _: None))
        except INVALID + (sqlite3.Error, OSError) as exc:
            reason = getattr(exc, 'code', 'STORAGE_FAILURE' if isinstance(exc, (sqlite3.Error, OSError))
                             else 'INVALID_EVIDENCE')
            # Keep the external failure visible even when the DB cannot be trusted.
            # Never repair a stale checkpoint, busy DB or broken storage on this path.
            if isinstance(exc, InputError) and reason != 'BUSY':
                try:
                    with self.lab.locked(), self.lab.transaction() as db:
                        audit(db, self.lab.now, 'HOLD_FOR_REVIEW', [cycle_id, reason])
                except INVALID + (sqlite3.Error, OSError):
                    pass
            return dict(cycle_id=cycle_id, global_reasons=[reason], recovery_action=['HOLD_FOR_REVIEW'],
                        selected_request_id=None, scientific_gate='PENDING', live_dispatch_allowed=False)

    def _cycle(self, cycle, now, mode, handoff, requested, hook):
        lab = self.lab
        lab.now = now
        self.operation = fingerprint([mode, handoff, requested])
        require(mode in RESPONSES and type(handoff) is bool, 'MOCK_MODE')
        with lab.locked():
            cached = self._cached(cycle)
            if cached:
                return cached
            initial, plan, actions = self._preview()
            self._recover_cycles(initial, actions)
            cached = self._cached(cycle)
            if cached:
                return cached
            if not handoff or not plan or (requested and requested != initial['selected_request_id']):
                if requested and requested != initial['selected_request_id']:
                    actions.append('INBOX_NOT_SELECTED')
                result = self._result(cycle, initial, actions)
                self._record(cycle, initial, result=result)
                return result
            with lab.transaction() as db:
                audit(db, now, 'PROPOSED', [cycle, initial['input_digest'], initial['selected_request_id']])
        hook('E01')
        with lab.locked():
            cached = self._cached(cycle)
            if cached:
                return cached
            current, latest, additional = self._preview()
            actions.extend(additional)
            self._recover_cycles(current, actions)
            cached = self._cached(cycle)
            if cached:
                return cached
            if latest != plan:
                result = self._result(cycle, current, actions + ['SELECTION_CHANGED'])
                self._record(cycle, current, result=result)
                return result
            row = lab.create_or_get_intent(latest)
            lab.checkpoint()
            key = row['intent_id']
            require(row['state'] == 'SUBMIT_PENDING' and not row['dispatch_fence']
                    and not row['job_id'], 'INTENT_NOT_PENDING')
            self._record(cycle, current, key)
            hook('E02')
            spec = command(row)
            argv, sha = receipts.intent_files(lab, row, spec)
            lab.guard()
            final, last_plan, _ = self._preview()
            require(last_plan == plan, 'FINAL_RECHECK_BLOCKED')
            admission = dict(final['resource_breakdown'], input_digest=final['input_digest'],
                             policy=POLICY, budget=selection(final)['budget'])
            permit = lab.arm_dispatch(key, row['version'], argv, sha, admission)
            lab.checkpoint()
            row = lab.lookup(intent_id=key)
            receipts.fence_file(lab, row)
            hook('E03')
            outcome = self.server.dispatch(permit, spec, row, now, mode, hook)
            hook('E05')
            receipt, sha = receipts.persist_outcome(lab, row, spec, outcome)
            hook('E06')
            state = outcome_state(receipt)
            lab.transition(row, state, 'QSUB_OUTCOME', receipt['parsed_job_id'], sha)
            lab.checkpoint()
            hook('E07')
            result = self._result(cycle, final, actions + [state])
            with lab.transaction() as db:
                db.execute('UPDATE cycles SET result=? WHERE cycle_id=?', (text(result), cycle))
                audit(db, now, 'FINISHED', [cycle, key, state])
            return result
