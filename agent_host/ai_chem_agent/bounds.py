"""Offline pricing evidence. Only a future reviewed registry could supply a real bound."""
from dataclasses import asdict, dataclass

from ai_chem_input.provenance import sha256
from . import check
from .profiles import OUTPUT, INPUT, maximum, prices, profile, validate


@dataclass(frozen=True)
class Basis:
    mode: str
    request_sha256: str
    synthetic_byte_count: int
    estimated_input_tokens: object = None
    verified_input_tokens: object = None
    conservative_input_bound: object = None
    maximum_output_tokens: int = OUTPUT
    provider_overhead: object = None
    evidence_version: object = None


def describe(payload, estimate=None):
    # Include the complete serialized conversation and schemas. No encoding guess.
    check(type(payload) is bytes and payload, 'BOUND')
    check(estimate is None or type(estimate) is int and estimate > 0, 'ESTIMATE')
    return Basis('SYNTHETIC' if estimate is None else 'ESTIMATE_ONLY',
                 sha256(payload), len(payload), estimate)


@dataclass(frozen=True)
class Ceiling:
    model: str
    input_limit: int
    output_limit: int
    includes_all_billable_input: bool
    version: str


# No server limits or counting receipts approved for use.
VERIFIED_CEILINGS = ()


def verified_bound(payload, model):
    profile(model)
    matches = [c for c in VERIFIED_CEILINGS if c.model == model]
    check(len(matches) == 1, 'BOUND_UNVERIFIED')
    c, = matches
    check(c.includes_all_billable_input is True and c.version
          and type(c.input_limit) is int and 0 < c.input_limit <= INPUT
          and type(c.output_limit) is int and c.output_limit >= OUTPUT, 'BOUND_UNVERIFIED')
    return Basis('VERIFIED_BOUND', sha256(payload), len(payload),
                 conservative_input_bound=c.input_limit, provider_overhead='INCLUDED_IN_LIMIT',
                 evidence_version=c.version)


def reservation(model, basis):
    p, rate = profile(model), prices(model)
    validate(p, rate)
    # The B1 database accepts synthetic reservations exclusively.
    check(type(basis) is Basis and basis == Basis('SYNTHETIC', basis.request_sha256,
                                                  basis.synthetic_byte_count), 'SYNTHETIC_ONLY')
    return dict(basis=asdict(basis), profile=p, price=rate, calculation='synthetic-max-write12-v1',
                reserved_cost_nusd=maximum(model, basis.synthetic_byte_count))
