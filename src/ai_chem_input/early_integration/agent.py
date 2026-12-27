"""One synthetic question. The provider receives bytes, never a Session or host objects."""
from queue import Queue, Empty
from threading import Thread
from time import monotonic_ns

from ..provenance import canonical, sha256
from . import cases, contracts, protocol
from .budget import Block, Ledger, Question
from .render import render
from .session import Stop

SECOND = 10**9


def _exchange(provider, turn, sequence, payload, seconds):
    # No dispatcher lock is held while waiting. A late response has no consumer.
    queue = Queue(1)

    def receive():
        try:
            raw = provider.respond(turn, sequence, payload)
        except TimeoutError:
            queue.put(('TIMEOUT', None))
        except ConnectionError:
            queue.put(('TRANSIENT', None))
        except Exception:
            queue.put(('CONNECTOR', None))
        else:
            queue.put((None, raw))

    Thread(target=receive, daemon=True).start()
    try:
        error, raw = queue.get(timeout=seconds)
    except Empty:
        raise Block('TIMEOUT') from None
    if error or raw is None:
        raise Block(error or 'NO_RESPONSE')
    return raw


def _local(code=None):
    return dict(render([], block=code), block=code, mode='LOCAL_OFF', tools=[], filters=[], requests=0,
                attempts=0, synthetic_cost=0, usage_unknown=False, actual_cost=0)


def run(session, case_id, *, mode='LOCAL_OFF', provider: protocol.Provider = None,
        ledger=None, clock=monotonic_ns):
    """Trusted synthetic host interface. LOCAL_OFF demos remain separately callable."""
    if type(mode) is not str or mode not in ('LOCAL_OFF', 'SCRIPTED'):
        return _local('API_DISABLED' if type(mode) is str and mode == 'API_SYNTHETIC' else 'MODE')
    if mode == 'LOCAL_OFF':
        return _local()
    try:
        if type(case_id) is not str or provider is None or type(ledger) is not Ledger:
            return _local('CONFIG')
        loop = _Loop(session, cases.messages(case_id), provider, ledger, clock)
        return loop.process()
    except Exception:
        return _local('CONNECTOR')


class _Loop:
    def __init__(self, session, messages, provider, ledger, clock):
        self.session, self.messages, self.provider = session, messages, provider
        self.ledger, self.account, self.clock = ledger, Question(), clock
        self.turn, self.audit, self.meta = session.begin_question()
        self.requests = self.attempts = self.last = 0
        self.end = self.now() + 90*SECOND
        self.unknown = False
        self.tools, self.filters = [], []

    def now(self):
        value = self.clock()
        if type(value) is not int or value < self.last:
            raise Block('CLOCK')
        self.last = value
        return value

    def remaining(self, deadline):
        left = deadline - self.now()
        if left <= 0:
            raise Block('TIMEOUT')
        return left / SECOND

    def trace(self, status, reason=None):
        try:
            self.audit.agent(**self.meta, **self.event, status=status, attempts=self.attempts,
                             settled_inputs=self.account.inputs, settled_outputs=self.account.outputs,
                             synthetic_committed=self.account.cost,
                             latency_ns=self.last-self.start, block_codes=[reason] if reason else [])
        except Exception:
            raise Block('AUDIT_UNAVAILABLE') from None

    def step(self, number):
        self.start = self.last
        self.event = dict(trace_ref='trace_' + self.turn[5:] + '_' + str(number),
                          sequence=number, tool=None, arguments_digest=None, result_digest=None,
                          evidence_refs=[], price_version=None, currency=None, unit=None,
                          maximum=None, synthetic_usage=None, synthetic_cost=None, usage_unknown=False)
        self.start = self.now()
        self.remaining(self.end)
        profile = self.ledger.profile
        self.event.update(price_version=profile.price_version, currency=profile.currency, unit=profile.unit,
                          input_limit=profile.input_limit, output_limit=profile.output_limit,
                          total_limit=profile.total_limit, daily_limit=profile.daily_limit)
        allowed, rows = self.session.question_view(self.turn)
        payload = protocol.request(self.messages, allowed, rows, profile)
        self.trace('PREPARE')
        if (allowed, rows) != self.session.question_view(self.turn):
            raise Block('ACCESS_CHANGED')
        deadline = min(self.end, self.now() + 30*SECOND)
        self.remaining(deadline)
        # One ASCII wire byte per synthetic input token, never a real price estimate.
        hold = self.ledger.reserve(self.account, self.meta['as_of']//86400, len(payload))
        self.unknown = True
        self.event.update(maximum=hold.maximum, usage_unknown=True)
        self.requests += 1
        raw = _exchange(self.provider, self.turn, number, payload, self.remaining(deadline))
        self.remaining(deadline)
        body = protocol.unpack(raw, self.turn, number)
        if type(body.get('output')) is list:
            self.attempts += sum(type(i) is dict and i.get('type') == 'function_call'
                                 for i in body['output'])
        usage = body.get('usage')
        cost = self.ledger.settle(hold, usage)
        self.unknown = False
        self.event.update(synthetic_usage=usage, synthetic_cost=cost, usage_unknown=False)
        item = protocol.single(body)
        self.remaining(self.end)
        if (allowed, rows) != self.session.question_view(self.turn):
            raise Block('ACCESS_CHANGED')
        if item['type'] == 'message':
            answer = protocol.answer(item, rows)
            self.event.update(result_digest=sha256(canonical(answer)), evidence_refs=answer['evidence_refs'])
            return answer
        name, key, args = protocol.call(item, allowed)
        self.tools.append(name)
        self.filters.extend(args[k] for k in ('view', 'window', 'metric_group') if k in args)
        self.event.update(tool=name, arguments_digest=sha256(canonical(args)))
        self.remaining(self.end)
        reply = self.session.dispatch(name, args, call_id=key)
        if 'data' not in reply:
            contracts.error(reply)
            raise Block(reply['reason'] if reply['reason'] == 'AUDIT_UNAVAILABLE' else 'TOOL_REJECTED')
        contracts.success(name, reply)
        self.event.update(result_digest=sha256(canonical(reply)),
                          evidence_refs=[e['ref'] for e in reply['evidence']])
        return None

    def process(self):
        answer = reason = None
        for number in range(1, 8):
            try:
                answer = self.step(number)
                self.remaining(self.end)
                self.trace('ANSWER' if answer else 'TOOL')
                self.remaining(self.end)
                if answer:
                    break
            except Block as exc:
                reason = exc.reason
            except Stop:
                reason = 'ACCESS_CHANGED'
            except Exception:
                reason = 'CONNECTOR'
            if reason:
                if reason != 'AUDIT_UNAVAILABLE':
                    try:
                        self.trace('BLOCKED', reason)
                    except Block:
                        reason = 'AUDIT_UNAVAILABLE'
                break
        rows = []
        if reason != 'AUDIT_UNAVAILABLE':
            try:
                _, rows = self.session.question_view(self.turn)
                if not reason:
                    self.remaining(self.end)
            except Block:
                reason = 'TIMEOUT'
            except Exception:
                reason = 'ACCESS_CHANGED'
        report = render(rows, answer if not reason else None, reason)
        return dict(report, block=reason, mode='SCRIPTED', tools=self.tools, filters=self.filters,
                    requests=self.requests,
                    attempts=self.attempts, synthetic_cost=self.account.cost,
                    usage_unknown=self.unknown, actual_cost=0)
