"""B2.1 release evidence. The pins below cover normalized facts, not remote page contents."""
from decimal import Decimal

from ai_chem_input.provenance import canonical, sha256
from . import check
from .profiles import MODELS, SHORT, prices

DATE = '2026-12-27'
VERSION = 'standard-2026-12-27.1'
# SHA-256 of public HTTP response bodies observed on the review date.
SOURCE = {
    'pricing': ('https://developers.openai.com/api/docs/pricing',
                '8971453f77d6b98be125f3a2c3d55813c42c1708be682152f29284e4d2037ec2'),
    'count': ('https://help.openai.com/en/articles/4936856-understanding-and-counting-tokens',
              'd6e38d6ad6fce37defead8a28b4eec28897bb1c410855767cf944e428d4f6e17'),
    'tokens': ('https://developers.openai.com/api/docs/guides/token-counting',
               '0fec11d8990132e27b9a4a35bd90d3190d01941319a66fa4591b7a3e292f246c'),
}


def record(source, **facts):
    url, raw_hash = SOURCE[source]
    return dict(source=url,source_sha256=raw_hash,version=VERSION,reviewed=DATE,
                status='VERIFIED',**facts)


def rates(model):
    # The existing registry uses nUSD/token, in a different order from the pricing table.
    p = prices(model)
    def convert(band):
        i,c,o,w30,w12 = p[band]
        return [format(Decimal(n).scaleb(-3),'f') for n in (i,o,c,w30,w12)]
    return record('pricing',model=model,tier='Standard',service_tier='default',currency='USD',
                  unit='1000000 tokens',short_through=SHORT,includes_cache=True,
                  columns=['input','output','cached','write30m','write12h'],
                  short=convert('short'),long=convert('long'))


CARDS = {model:rates(model) for model in MODELS}
COUNT = record('count',method='POST',path='/v1/responses/input_tokens',fee_usd='0')
OUTPUT = record('tokens',parameter='max_output_tokens',includes_reasoning=True)
RATE_PIN = 'b77724280b4f560c946e901b07f0cdf6991b8fcab03c5b6a2357f1c6f5c6787c'
COUNT_PIN = 'f54de4f4b3bd583d408bd04487bbf9ba6fb11f71af3eaf9a12051a20a39a79ba'
OUTPUT_PIN = '097f1b791237cce1b03c03bfaed08c9ce1ab189b897e7a936bc18166cfb31e22'


def verified(data, pin, error):
    check(data and sha256(canonical(data))==pin,error)
    return pin


def price_pin(model, tier='default'):
    check(model in MODELS and tier=='default','INCOMPATIBLE')
    verified(CARDS,RATE_PIN,'PRICE_EVIDENCE')
    check(CARDS.get(model)==rates(model),'PRICE_EVIDENCE')
    return RATE_PIN


def count_fee_usd():
    verified(COUNT,COUNT_PIN,'COUNT_TARIFF_UNVERIFIED')
    return Decimal(COUNT['fee_usd'])


def output_pin():
    return verified(OUTPUT,OUTPUT_PIN,'OUTPUT_BOUND_UNVERIFIED')
