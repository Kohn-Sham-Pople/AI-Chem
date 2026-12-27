"""Process-local SCRIPTED cost simulation only. Units and rates have no cash value."""
from dataclasses import dataclass, field
from threading import Lock


class Block(Exception):
    """Internal fixed reason codes only."""

    @property
    def reason(self):
        known = ('ACCESS_CHANGED', 'ANSWER_BINDING', 'ANSWER_SCHEMA', 'AUDIT_UNAVAILABLE',
                 'CALL_ID', 'CALL_LIMIT', 'CLOCK', 'CONNECTOR', 'COST_LIMIT', 'DAILY_LIMIT',
                 'INPUT_LIMIT', 'NO_RESPONSE', 'OUTPUT_INVALID', 'PROFILE', 'PROTOCOL',
                 'RESPONSE_SIZE', 'SCHEMA', 'SINGLE_REQUIRED', 'TIMEOUT', 'TOOL_NOT_ALLOWED',
                 'TOOL_REJECTED', 'TRANSIENT', 'USAGE_UNKNOWN')
        return self.args[0] if self.args and type(self.args[0]) is str and self.args[0] in known else 'CONNECTOR'


@dataclass(frozen=True)
class Profile:
    model: str = 'scripted'
    version: str = '1'
    effort: str = 'medium'
    price_version: str = 'fixture-1'
    currency: str = 'TEST'
    unit: str = 'micro'
    input_rate: int = 1
    output_rate: int = 2
    input_limit: int = 65536
    output_limit: int = 4096
    total_limit: int = 1000000
    daily_limit: int = 1000000

    def check(self):
        if ((self.model, self.version, self.effort, self.price_version, self.currency, self.unit)
                != ('scripted', '1', 'medium', 'fixture-1', 'TEST', 'micro')
                or any(type(n) is not int or not 0 < n <= 2**53-1 for n in (
                    self.input_rate, self.output_rate, self.input_limit, self.output_limit,
                    self.daily_limit, self.total_limit)) or self.output_limit > 65536):
            raise Block('PROFILE')


@dataclass
class Question:
    cost: int = 0
    inputs: int = 0
    outputs: int = 0


@dataclass(frozen=True)
class Hold:
    maximum: int
    inputs: int
    outputs: int
    day: int
    key: object = field(default_factory=object)


class Ledger:
    """Share across simultaneous questions for one frozen evaluation profile."""
    def __init__(self, profile=Profile()):
        self._profile = profile
        self._lock = Lock()
        self._daily = {}
        self._pending = {}
        self.total = 0

    @property
    def profile(self):
        if type(self._profile) is not Profile:
            raise Block('PROFILE')
        self._profile.check()
        return self._profile

    def reserve(self, question, day, inputs):
        p = self.profile
        with self._lock:
            if type(inputs) is not int or not 0 < inputs <= p.input_limit:
                raise Block('INPUT_LIMIT')
            maximum = inputs*p.input_rate + p.output_limit*p.output_rate
            if self.total + maximum > p.total_limit:
                raise Block('COST_LIMIT')
            if self._daily.get(day, 0) + maximum > p.daily_limit:
                raise Block('DAILY_LIMIT')
            hold = Hold(maximum, inputs, p.output_limit, day)
            self._pending[hold] = question
            self._daily[day] = self._daily.get(day, 0) + maximum
            self.total += maximum
            question.cost += maximum
            return hold

    def settle(self, hold, usage):
        p = self._profile
        with self._lock:
            if (hold not in self._pending or type(usage) is not dict
                    or usage.keys() != {'input_tokens', 'output_tokens', 'total_tokens'}
                    or any(type(n) is not int for n in usage.values())):
                raise Block('USAGE_UNKNOWN')
            i, o = usage['input_tokens'], usage['output_tokens']
            if not (0 < i <= hold.inputs and 0 < o <= hold.outputs and i+o == usage['total_tokens']):
                raise Block('USAGE_UNKNOWN')
            cost = p.input_rate*i + p.output_rate*o
            q = self._pending.pop(hold)
            delta = cost - hold.maximum
            self.total += delta
            self._daily[hold.day] += delta
            q.cost += delta
            q.inputs += i
            q.outputs += o
            return cost
