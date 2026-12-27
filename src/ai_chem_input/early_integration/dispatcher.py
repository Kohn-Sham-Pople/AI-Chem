"""The only tool entry. The trusted host keeps the session, clock and access provider."""
from dataclasses import dataclass
from threading import Lock
from typing import Optional
from time import monotonic_ns
import os

from ..config import loads
from ..errors import InputError
from ..provenance import canonical
from . import contracts, drafts, queries
from .audit import Audit
from .session import Grant, Projection, SessionContext, Stop, alias, authorize
from .snapshot import Snapshot, timestamp

_HANDLERS = dict(list_calculations=queries.calculations, get_job_status=queries.status,
                 inspect_results=queries.results, get_available_resources=queries.resources,
                 list_templates=queries.templates)

ERRORS = {
    'DENIED': ('TOOL_NOT_ALLOWED', 'REF_UNAVAILABLE', 'SESSION_UNAVAILABLE', 'SCOPE_DENIED', 'CALL_LIMIT'),
    'INVALID': ('SCHEMA', 'DUPLICATE_NODE', 'DUPLICATE_OPTION', 'INVALID_EDGE', 'DUPLICATE_EDGE',
                'CYCLE', 'DUPLICATE_CALCULATION', 'REVIEW_INPUT', 'RESOURCE_RANGE'),
    'UNAVAILABLE': ('AUDIT_UNAVAILABLE', 'INTERNAL_ERROR', 'TIME_UNKNOWN'),
    'REVIEW_REQUIRED': ('OUTPUT_INVALID', 'SNAPSHOT_INVALID'),
}


def _failure(reason, trace):
    if type(reason) is not str or not any(reason in codes for codes in ERRORS.values()):
        reason = 'INTERNAL_ERROR'
    code = next(k for k, codes in ERRORS.items() if reason in codes)
    return contracts.error(dict(version=contracts.VERSION, status=code, reason=reason,
                                trace_ref=trace, guards=contracts.guards()))


# Used only if even the ordinary local error validator fails.
_EMERGENCY = canonical(_failure('INTERNAL_ERROR', 'trace_unavailable'))


def _checked_result(p, name, result, args, draft=None):
    contracts.success(name, result)
    if name in contracts.PLANS:
        if name == 'propose_calculation' and draft != drafts.build(p, args):
            raise Stop('OUTPUT_INVALID')
        if name == 'preview_workflow' and args['draft_ref'] != draft.ref:
            raise Stop('OUTPUT_INVALID')
        proposal = loads(draft.proposal)
        expected = draft.proposal if name == 'propose_calculation' else draft.preview
        if (result['status'] != 'DRAFT_ONLY' or result['reasons'] != ['DRAFT_ONLY']
                or result['unresolved'] != sorted({g['reason'] for g in proposal['gaps']})
                or result['freshness'] != 'NOT_APPLICABLE' or result['observed_at'] is not None
                or canonical(result['data']) != expected
                or result['evidence'] != [dict(ref=p.ref('ev', 'PLAN', draft.ref, None),
                                               kind='PLAN', observed_at=None)]):
            raise Stop('OUTPUT_INVALID')
    elif result['status'] == 'DRAFT_ONLY' or not set(result['reasons'] + result['unresolved']) <= queries.REASONS:
        raise Stop('OUTPUT_INVALID')
    if (result['source'] != 'SYNTHETIC'
            or result['as_of'] != p.ctx.as_of or result['guards'] != contracts.guards()
            or result['snapshot_ref'] != p.ref('snap', p.ctx.snapshot_ref)
            or result['policy_ref'] != p.ref('policy', p.ctx.policy_ref)
            or not p.evidence or result['evidence'] != list(p.evidence.values())
            or (draft is None and canonical(result) != p.projection_bytes)):
        raise Stop('OUTPUT_INVALID')
    return loads(canonical(result))


@dataclass(frozen=True)
class _Receipt:
    name: str
    arguments: bytes
    result: bytes
    grant: Grant
    deadline: int
    draft: Optional[str]


class Session:
    """Hand only the bound dispatch function to an untrusted JSON caller."""
    def __init__(self, context, snapshot, *, clock, grants, audit=None):
        if type(context) is not SessionContext or type(snapshot) is not Snapshot:
            raise Stop('SESSION_UNAVAILABLE')
        snapshot.check()
        context.check(snapshot)
        self._ctx, self._snapshot = context, snapshot
        self._digest = snapshot.manifest.source_digest
        self._clock, self._grants = clock, grants
        self._audit = Audit() if audit is None else audit
        self._secret = os.urandom(32)
        self._sequence = 0
        self._references = set()
        self._last_clock = context.as_of
        self._evidence = {}
        self._cursors = {}
        self._lock = Lock()
        self._drafts = drafts.DraftStore()
        self._closed = False
        self._calls = {}
        self._turn = None

    def close(self):
        with self._lock:
            self._closed = True
            self._calls.clear()
            self._references.clear()
            self._evidence.clear()
            self._cursors.clear()
            self._drafts = drafts.DraftStore()

    def invalidate(self, ref):
        with self._lock:
            self._drafts.invalidate(ref)

    def changes(self, before, after):
        """Host-only comparison of two explicit drafts. No implicit history disclosure."""
        with self._lock:
            if not self._ctx.planning:
                raise Stop('TOOL_NOT_ALLOWED')
            name = 'preview_workflow'
            grant, now = self._permit(name)
            p = Projection(self._ctx, self._snapshot, grant, now, self._secret,
                           self._references, self._cursors)
            for ref in (before, after):
                drafts.project(p, name, {'draft_ref': ref}, self._drafts)
            changes = self._drafts.changes(before, after)
            latest, end = self._permit(name)
            if latest != grant or any(t <= end for t in p.deadlines):
                raise Stop('REF_UNAVAILABLE')
            return changes

    def confirmed_subject(self, key):
        """Trusted UI only. Issue a pre-scoped unregistered subject after confirmation."""
        with self._lock:
            if not self._ctx.planning:
                raise Stop('TOOL_NOT_ALLOWED')
            grant, now = self._permit('propose_calculation')
            p = Projection(self._ctx, self._snapshot, grant, now, self._secret,
                           self._references, self._cursors)
            if key not in p.subjects or any(t.subject == key for t in self._snapshot.templates):
                raise Stop('REF_UNAVAILABLE')
            ref = p.ref('s', key)
            latest, end = self._permit('propose_calculation')
            if latest != grant or min(p.deadlines) <= end:
                raise Stop('REF_UNAVAILABLE')
            self._references.update(p.references)
            return ref

    def _access(self):
        if self._closed:
            raise Stop('SESSION_UNAVAILABLE')
        ctx = self._ctx
        grant, now = self._grants(), self._clock()
        if not timestamp(now) or now < self._last_clock:
            raise Stop('SESSION_UNAVAILABLE')
        self._last_clock = now
        try:
            if self._digest != self._snapshot.manifest.source_digest:
                raise Stop('SNAPSHOT_INVALID')
            self._snapshot.check()
            ctx.check(self._snapshot)
        except (ValueError, InputError, TypeError):
            raise Stop('SNAPSHOT_INVALID') from None
        return grant, now

    def _permit(self, name):
        grant, now = self._access()
        authorize(self._ctx, grant, now, name)
        return grant, now

    def begin_question(self):
        """Trusted host only. A question owns one fresh session and its entire budget."""
        with self._lock:
            if self._closed or self._turn or self._sequence or self._references:
                raise Stop('SESSION_UNAVAILABLE')
            self._turn = alias(self._secret, 'call')
            meta = dict(session_ref=alias(self._secret, 'session'),
                        policy_ref=alias(self._secret, 'policy', self._ctx.policy_ref),
                        snapshot_ref=alias(self._secret, 'snap', self._ctx.snapshot_ref),
                        as_of=self._ctx.as_of)
            return self._turn, self._audit, meta

    def _current(self, item, grant, now):
        authorize(self._ctx, grant, now, item.name)
        if grant != item.grant or now >= item.deadline:
            raise Stop('REF_UNAVAILABLE')
        if item.draft:
            self._drafts.fetch(item.draft)
        return loads(item.result)

    def question_view(self, turn):
        """Revalidate every receipt before retransmission or local display."""
        with self._lock:
            if not self._turn or turn != self._turn:
                raise Stop('SESSION_UNAVAILABLE')
            # One consistent grant and clock for the entire view.
            grant, now = self._access()
            offered = []
            for name in contracts.TOOLS:
                try:
                    authorize(self._ctx, grant, now, name)
                except Stop as exc:
                    if exc.args != ('SCOPE_DENIED',):
                        raise
                else:
                    offered.append(name)
            if not offered:
                raise Stop('SCOPE_DENIED')
            rows = [(key, item.name, item.arguments.decode('ascii'), self._current(item, grant, now))
                    for key, item in self._calls.items() if item is not None]
            return (offered if self._sequence < self._ctx.call_budget else []), rows

    def dispatch(self, tool_name, arguments, *, call_id=None):
        with self._lock:
            self._sequence += 1
            seq = self._sequence
            start = monotonic_ns()
            trace = alias(self._secret, 'trace', seq)
            args = result = projection = draft = None
            fresh = False
            reason = 'INTERNAL_ERROR'
            try:
                if call_id is not None or self._turn:
                    if not self._turn or type(call_id) is not str or call_id not in (
                            f'{self._turn}_{n}' for n in range(1, 7)):
                        raise Stop('REF_UNAVAILABLE')
                    fresh = call_id not in self._calls
                    if fresh:
                        if seq <= self._ctx.call_budget:
                            self._calls[call_id] = None  # never retry a failed ID
                        if call_id != f'{self._turn}_{seq}':
                            raise Stop('REF_UNAVAILABLE')
                if type(tool_name) is not str or (tool_name not in contracts.READS and
                        not (self._ctx.planning and tool_name in contracts.PLANS)):
                    raise Stop('TOOL_NOT_ALLOWED')
                try:
                    args = contracts.arguments(tool_name, arguments)
                except InputError:
                    raise Stop('SCHEMA') from None
                if seq > self._ctx.call_budget:
                    raise Stop('CALL_LIMIT')
                if self._turn and not fresh:
                    item = self._calls[call_id]
                    if not item or (item.name, item.arguments) != (tool_name, canonical(args)):
                        raise Stop('REF_UNAVAILABLE')
                    result = self._current(item, *self._access())
                else:
                    result, projection, draft, grant = self._invoke(tool_name, args)
            except Stop as exc:
                reason = exc.args[0] if exc.args else 'INTERNAL_ERROR'
            except Exception:
                reason = 'INTERNAL_ERROR'
            if result is None:
                try:
                    result = _failure(reason, trace)
                except Exception:
                    result = loads(_EMERGENCY)
            try:
                self._audit.record(trace=trace, session=alias(self._secret, 'session'),
                                   policy=alias(self._secret, 'policy', self._ctx.policy_ref),
                                   snapshot=alias(self._secret, 'snap', self._ctx.snapshot_ref),
                                   sequence=seq, name=tool_name, args=args, result=loads(canonical(result)),
                                   as_of=self._ctx.as_of, latency_ns=monotonic_ns()-start)
            except Exception:
                try:
                    return _failure('AUDIT_UNAVAILABLE', trace)
                except Exception:
                    return loads(_EMERGENCY)
            if projection is not None:
                if draft is not None:
                    self._drafts.publish(draft)
                self._references.update(projection.references)
                self._evidence.update(projection.index)
                self._cursors.update(projection.cursors)
                if fresh:
                    deadline = min(projection.deadlines | {self._ctx.expires_at})
                    self._calls[call_id] = _Receipt(tool_name, canonical(args), canonical(result),
                                                    grant, deadline, draft.ref if draft else None)
            return result

    def _invoke(self, tool_name, args):
        draft = None
        grant, now = self._permit(tool_name)
        projection = Projection(self._ctx, self._snapshot, grant, now, self._secret,
                                self._references, self._cursors)
        if tool_name in contracts.PLANS:
            draft = drafts.project(projection, tool_name, args, self._drafts)
            reply = drafts.response(projection, tool_name, draft)
        else:
            reply = _HANDLERS[tool_name](projection, args)
        try:
            checked = _checked_result(projection, tool_name, reply, args, draft)
        except Exception:
            raise Stop('OUTPUT_INVALID') from None
        # No cached permission across calls or during a slow projection.
        latest, end = self._permit(tool_name)
        if latest != grant or end < now or any(now < t <= end for t in projection.deadlines):
            raise Stop('REF_UNAVAILABLE')
        return checked, projection, draft, grant
