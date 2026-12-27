"""Documented capabilities and integer nano-USD arithmetic for offline evaluation."""
from dataclasses import asdict, dataclass
from decimal import Decimal, ROUND_CEILING, localcontext

from ai_chem_input.provenance import canonical, sha256
from . import check

DOCS = 'https://developers.openai.com/api/docs/'
POLICY = 'ei-c2-b1-1'
PRICE_VERSION = 'standard-ref-2026-12-27'
SHORT = 272000
INPUT = 512000   # shared offline policy limits, not advertised API limits
OUTPUT = 4096
NANO = 10**9
# Rates in nUSD per token. Columns are ordinary, cached read, output, write 30m, write 12h.
_RATES = {
    'gpt-6-luna': ((100, 10, 500, 125, 250), (200, 20, 750, 250, 500)),
    'gpt-6.1-terra': ((1000, 50, 5000, 1250, 2500), (2000, 100, 7500, 2500, 5000)),
    'gpt-6.2-sol': ((2000, 100, 10000, 2500, 5000), (4000, 200, 15000, 5000, 10000)),
    'gpt-6.3-astra': ((8000, 400, 40000, 10000, 20000), (16000, 800, 60000, 20000, 40000)),
}
MODELS = tuple(_RATES)


def profile(model):
    check(model in MODELS, 'INCOMPATIBLE')
    alias = model.split('-')[-1]
    return dict(profile_id=alias+'-1', model_id=model, requested_model_version=model,
                resolved_model_version=None, reasoning_effort='medium',
                supported_efforts=None, endpoint_type='responses', function_calling='DOCUMENTED',
                structured_output='DOCUMENTED', input_token_limit=INPUT, output_token_limit=OUTPUT,
                service_tier='default', price_profile_id=PRICE_VERSION+'/'+alias, policy_version=POLICY,
                enabled=False, verified_capabilities=False, verification_source=DOCS+'models/'+model,
                verification_timestamp=None)


def prices(model):
    p = profile(model)
    a, b = _RATES[model]
    return dict(price_profile_id=p['price_profile_id'], version=PRICE_VERSION, source=DOCS+'pricing',
                model=model, service_tier='default', currency='USD', unit='nano', short_through=SHORT,
                reference_date='2026-12-27', valid_from=None, valid_until=None, verified=False,
                short=a, long=b)


def registry():
    return [dict(profile=profile(m), prices=prices(m)) for m in MODELS]


PIN = sha256(canonical(registry()))


def validate(p, rates):
    check(type(p) is dict and p.get('model_id') in MODELS, 'INCOMPATIBLE')
    m = p['model_id']
    check(canonical(p) == canonical(profile(m)), 'INCOMPATIBLE')
    check(canonical(rates) == canonical(prices(m)) and sha256(canonical(registry())) == PIN, 'PRICE')
    return m


def nano(usd):
    check(type(usd) is str, 'COST')
    value = Decimal(usd)
    check(value.is_finite() and 0 <= value <= 10**8 and len(value.as_tuple().digits) <= 27, 'COST')
    with localcontext() as ctx:
        ctx.prec = 40
        return int((value*NANO).to_integral_value(rounding=ROUND_CEILING))


@dataclass(frozen=True)
class Usage:
    inputs: int
    outputs: int
    cached: int = 0
    reasoning: int = 0
    write30: int = 0
    write12: int = 0

    def __post_init__(self):
        check(all(type(x) is int and 0 <= x <= 10**10 for x in asdict(self).values())
              and self.cached+self.write30+self.write12 <= self.inputs
              and self.reasoning <= self.outputs, 'USAGE_UNKNOWN')

    @classmethod
    def parse(cls, raw):
        check(type(raw) is dict and raw.keys() == {
            'input_tokens', 'output_tokens', 'input_tokens_details', 'output_tokens_details',
            'total_tokens'}, 'USAGE_UNKNOWN')
        i, o = raw['input_tokens_details'], raw['output_tokens_details']
        check(type(i) is dict and {'cached_tokens','cache_write_tokens'} <= i.keys()
              and not i.keys() - {'cached_tokens','cache_write_tokens','cache_write_tokens_details'}
              and type(o) is dict and o.keys() == {'reasoning_tokens'}, 'USAGE_UNKNOWN')
        details = i.get('cache_write_tokens_details', {'ttl_30m_tokens': 0, 'ttl_12h_tokens': 0})
        check(type(details) is dict and details.keys() == {'ttl_30m_tokens','ttl_12h_tokens'},
              'USAGE_UNKNOWN')
        u = cls(raw['input_tokens'], raw['output_tokens'], i['cached_tokens'], o['reasoning_tokens'],
                details['ttl_30m_tokens'], details['ttl_12h_tokens'])
        check(type(raw['total_tokens']) is int and u.inputs > 0
              and u.inputs+u.outputs == raw['total_tokens']
              and type(i['cache_write_tokens']) is int
              and u.write30+u.write12 == i['cache_write_tokens'], 'USAGE_UNKNOWN')
        return u

    def cost(self, model):
        validate(profile(model), prices(model))
        ordinary, cached, output, w30, w12 = _RATES[model][self.inputs > SHORT]
        return ((self.inputs-self.cached-self.write30-self.write12)*ordinary + self.cached*cached
                + self.outputs*output + self.write30*w30 + self.write12*w12)


def maximum(model, bound, output=OUTPUT):
    check(type(bound) is int and 0 < bound <= INPUT and type(output) is int and
          0 < output <= OUTPUT, 'TOKEN_LIMIT')
    # No cache discount. Worst documented write tier, including the context transition.
    return Usage(bound, output, write12=bound).cost(model)


def arithmetic():
    expected = (288000000, 2880000000, 5760000000, 23040000000)
    costs = [96*Usage(20000, 2000).cost(m) for m in MODELS]
    check(tuple(costs) == expected and sum(costs) == 31968000000, 'ARITHMETIC')
    return {k: format(Decimal(x)/NANO, '.3f') for k,x in zip((*MODELS, 'total'), costs+[sum(costs)])}


def scenarios():
    result = {}
    for half_units in (1, 2, 4, 6):
        usage = Usage(10000*half_units, 1000*half_units)
        values = {m:96*usage.cost(m) for m in MODELS}
        values['total'] = sum(values.values())
        result[str(Decimal(half_units)/2)] = {
            k:format(Decimal(n)/NANO, '.3f') for k,n in values.items()}
    check(result['1'] == arithmetic(), 'ARITHMETIC')
    return result
