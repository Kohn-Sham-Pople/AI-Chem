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


# Public HTTP bodies retrieved 2026-12-27. Historical review only, no validity extension.
REVIEW = {
    'cache': dict(
        url='https://developers.openai.com/api/docs/guides/prompt-caching',
        sha256='b325ed2af36de530aee9879cbef033fe191d9f7357d2e1ac9579aab7d7307a3d',
        section='GPT-5.6 and later, cache lifetimes and Calculate input cost'),
    'count': dict(
        url='https://developers.openai.com/api/reference/resources/responses/subresources/input_tokens/methods/count',
        sha256='150c0c97c2ff0ec957d3459eb53c1f0f24f9f76f7c82f9319792373993c881ca',
        section='Count input tokens, request and response'),
    'create': dict(
        url='https://developers.openai.com/api/reference/resources/responses/methods/create',
        sha256='40af8a87b349d11eb4f5298b9d2f2779b52174c26105210a28d3c0ccc353bb70',
        section='Create a response, service_tier, truncation, max_output_tokens, ResponseUsage and tool_usage'),
    'gpt-6-luna': dict(
        url='https://developers.openai.com/api/docs/models/gpt-6-luna',
        sha256='c55160bf228f54ffc1cc2562e7f998428ad1007d5f0b3ff6f6b01c4c47b1b549',
        section='Context window, pricing and features'),
    'gpt-6.1-terra': dict(
        url='https://developers.openai.com/api/docs/models/gpt-6.1-terra',
        sha256='b54aaf68e1fe2d6dbc8f6f14f50719869794c2565a89466b2fb5ab06f9bc6861',
        section='Context window, pricing and features'),
    'gpt-6.2-sol': dict(
        url='https://developers.openai.com/api/docs/models/gpt-6.2-sol',
        sha256='8fe554e2f9a59d151ad4b305f7c469c134312df80e4bca55efc58aecf44a1073',
        section='Context window, pricing and features'),
    'gpt-6.3-astra': dict(
        url='https://developers.openai.com/api/docs/models/gpt-6.3-astra',
        sha256='384138ba1a48dbbe5f81b4570a27161a6c4c438c7b0739cad7c4824bee8ceca4',
        section='Context window, pricing and features'),
    'help': dict(
        url='https://help.openai.com/en/articles/4936856-understanding-and-counting-tokens',
        sha256='2a3773974ad19e5dfbce9bd464a82a96cae3928e5b30688c26c8d187fa89e012',
        section='Count a complete Responses input and Understand token pricing'),
    'models': dict(
        url='https://developers.openai.com/api/docs/models',
        sha256='4bc06104ff7a5cab86b8874a02521a17f1d6a0652e8cab7b3ea04243feb41d17',
        section='Model directory'),
    'pricing': dict(
        url='https://developers.openai.com/api/docs/pricing',
        sha256='8971453f77d6b98be125f3a2c3d55813c42c1708be682152f29284e4d2037ec2',
        section='Flagship models, Standard and regional pricing'),
    'reason': dict(
        url='https://developers.openai.com/api/docs/guides/reasoning',
        sha256='0fe5cf60aa8a3fc1654b059f548383abf52e36e24ff94e56bb13a776b236eec4',
        section='Managing costs and reasoning tokens'),
    'ref': dict(
        url='https://developers.openai.com/api/reference/',
        sha256='9545c5d1ed501c2761d2ba6a8c80d6fd3f1df3dc1bac2f106b455cd080b44227',
        section='API overview'),
    'tokens': dict(
        url='https://developers.openai.com/api/docs/guides/token-counting',
        sha256='0fec11d8990132e27b9a4a35bd90d3190d01941319a66fa4591b7a3e292f246c',
        section='Why use the token counting API, Tools and Understand output token counts'),
}
REVIEW_PIN = 'a1b721c68480e38ade137713489001db1858201f889667ec351062ce9d7cb093'
