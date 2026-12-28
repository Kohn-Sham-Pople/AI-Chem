"""Closed provider vocabulary. Never log untrusted IDs, error messages or headers."""
from dataclasses import dataclass
import re

from . import Stop, check
from .profiles import MODELS, profile


@dataclass(frozen=True)
class Revision:
    requested: str
    snapshot: str
    version: str


# Only reviewed exact relationships belong here. No provider snapshot is verified yet.
REVISIONS = ()


def identify(model, reported):
    p = profile(model)
    check(type(reported) is str and re.fullmatch(r'[a-zA-Z0-9_.-]{1,128}', reported),
          'MODEL_INVALID')
    row = None
    if reported != model:
        check(reported not in MODELS, 'MODEL_MISMATCH')
        matches = [r for r in REVISIONS if r.snapshot == reported]
        if not matches:
            # Syntax only separates rejection reasons. Never authorizes a suffix.
            if re.fullmatch(re.escape(model)+r'-[A-Za-z0-9_.-]+', reported):
                raise Stop('MODEL_REVISION_UNVERIFIED')
            raise Stop('MODEL_MISMATCH')
        check(len(matches)==1 and matches[0].requested==model and matches[0].version,
              'MODEL_MISMATCH')
        row = matches[0]
    return dict(requested_model_id=model, provider_reported_model_id=reported,
                verified_snapshot_id=row.snapshot if row else None,
                model_family=model, profile_version=p['policy_version'],
                verified_mapping_version=row.version if row else None)


CODES = {
    'credit_balance_exhausted':'CREDIT_EXHAUSTED',
    'insufficient_quota':'QUOTA',
    'billing_hard_limit_reached':'BILLING_LIMIT',
    'api_key_spend_limit_exceeded':'BILLING_LIMIT',
    'invalid_api_key':'AUTH',
    'permission_denied':'AUTH_FORBIDDEN',
    'model_not_found':'MODEL_UNAVAILABLE',
    'model_not_supported':'MODEL_UNSUPPORTED',
    'unsupported_model':'MODEL_UNSUPPORTED',
    'tokens':'TOKEN_RATE_LIMIT',
    'tokens_per_minute':'TOKEN_RATE_LIMIT',
    'rate_limit_exceeded':'RATE_LIMIT',
    'requests':'RATE_LIMIT',
    'invalid_request_error':'BAD_REQUEST',
    'server_error':'PROVIDER',
    'service_unavailable':'SERVICE_UNAVAILABLE',
}
HTTP = {400:'BAD_REQUEST', 401:'AUTH', 403:'AUTH_FORBIDDEN', 404:'NOT_FOUND', 408:'TIMEOUT',
        429:'RATE_LIMIT', 500:'PROVIDER', 503:'SERVICE_UNAVAILABLE'}
HOLDS = frozenset(('AUTH','AUTH_FORBIDDEN','CREDIT_EXHAUSTED','QUOTA','BILLING_LIMIT',
                   'BUDGET','OVER_LIMIT'))
ERRORS = frozenset(CODES.values()) | frozenset(HTTP.values()) | {
    'HTTP','PROVIDER_UNKNOWN','MODEL_INVALID','MODEL_REVISION_UNVERIFIED',
    'CONNECTION','DISCONNECT','BAD_JSON','CAMPAIGN_HELD','MODEL_CHANGED'}


def provider_error(status, error):
    values = error if type(error) is dict else {}
    code, kind = values.get('code'), values.get('type')
    if 'credit_balance_exhausted' in (code,kind):
        return 'CREDIT_EXHAUSTED'
    if type(code) is str and CODES.get(code) in HOLDS:
        return CODES[code]
    if type(kind) is str and CODES.get(kind) in HOLDS:
        return CODES[kind]
    if status in (401, 403):
        return HTTP[status]
    if status == 429 and kind in ('tokens','tokens_per_minute'):
        return 'TOKEN_RATE_LIMIT'
    if type(code) is str and code in CODES:
        return CODES[code]
    if type(kind) is str and kind in CODES:
        return CODES[kind]
    if status == 200 or (status == 429 and (code or kind)):
        return 'PROVIDER_UNKNOWN'
    return HTTP.get(status, 'PROVIDER' if status >= 500 else 'HTTP')
