"""Local evidence form. Facts and their independent provenance are different inputs."""
from dataclasses import dataclass
import os
import re

from ai_chem_input.config import loads
from . import check, tariff_evidence as rates
from .profiles import MODELS, PRICE_VERSION
from .security import verify
from .smoke_policy import ENDPOINTS, S2_MATRIX, digest, integer

# No account-specific trust anchor has been established by the current contract.
# Only independent review can provision a source. Never load pins from the form.
REVIEWED_SOURCES = ()
MIN_TIME = 1798416000
ACCOUNT = ('installation','journal','organization','project','credential_binding',
           'statement','observed','expires','limits','history','project_scope')
PRICE = ('project','terms','observed','expires','region','tier','models','endpoints',
         'matrix','price_version','rates','count','output','failure','extras','cache')


def template():
    return dict(account={k:None for k in ACCOUNT}, price={k:None for k in PRICE})


def pin(value):
    return type(value) is str and re.fullmatch('[a-f0-9]{64}',value) is not None


@dataclass(frozen=True)
class Source:
    account: str
    price: str
    realm: str


def private_form(state):
    path = state/'account-scope.json'
    if not os.path.lexists(path):
        return template()
    verify(path)
    check(path.stat().st_size<=8192,'ACCOUNT_FORMAT')
    return loads(path.read_bytes())


def window(item,now):
    return (integer(item['observed'],MIN_TIME,now)
            and integer(item['expires'],now+1,2**40))


def limits_valid(limits,observed,expires):
    if type(limits) is not dict or set(limits)!={'organization','project','key'}:
        return False
    for item in limits.values():
        if type(item) is not dict or set(item)!={'mode','start','end','remaining_nusd'}:
            return False
        if not (item['mode'] in ('ALERT','ENFORCED','NO_LIMIT')
                and integer(item['start'],0,observed) and integer(item['end'],expires,2**40)
                and (item['remaining_nusd'] is None if item['mode']=='NO_LIMIT'
                     else integer(item['remaining_nusd'],500000000,10**15))):
            return False
    return limits['project']['mode']=='ENFORCED'


def inspect(form,sources,realm,installation,journal,now):
    check(type(form) is dict and set(form)=={'account','price'},'ACCOUNT_FORMAT')
    a,p = form['account'],form['price']
    check(type(a) is type(p) is dict and set(a)==set(ACCOUNT) and set(p)==set(PRICE),
          'ACCOUNT_FORMAT')
    trusted = [s for s in sources if type(s) is Source and s.realm==realm]
    account = (window(a,now) and a['installation']==installation and a['journal']==journal
               and all(pin(a[k]) for k in ('organization','project','credential_binding','statement'))
               and a['history']=='ONLY_RECONCILED_FREE_S1'
               and a['project_scope']=='EXCLUSIVE_PROJECT_KEY'
               and limits_valid(a['limits'],a['observed'],a['expires']))
    price = (window(p,now) and pin(p['project']) and p['project']==a['project'] and pin(p['terms'])
             and p['tier']=='default' and p['region']=='GLOBAL' and p['models']==list(MODELS)
             and p['endpoints']==list(ENDPOINTS) and p['matrix']==S2_MATRIX
             and p['price_version']==PRICE_VERSION and p['rates']==rates.RATE_PIN
             and all(rates.price_pin(m)==p['rates'] for m in MODELS)
             and p['count']==rates.COUNT_PIN and rates.count_fee_usd()==0
             and p['output']==rates.output_pin() and p['cache']=='DEFAULT_30M'
             and p['failure']=='SAME_TEXT_RATES_OR_FREE' and p['extras']=='NONE')
    account_known = account and any(s.account==digest(a) for s in trusted)
    price_known = price and any(s.price==digest(p) for s in trusted)
    if account_known and price_known:
        price_known = trusted.count(Source(digest(a),digest(p),realm))==1
    return dict(account='VERIFIED' if account_known else 'UNKNOWN',
                price='VERIFIED' if price_known else 'UNKNOWN',
                account_fields='COMPATIBLE' if account else 'MISSING_OR_INCOMPATIBLE',
                price_fields='COMPATIBLE' if price else 'MISSING_OR_INCOMPATIBLE',
                expires=min(a['expires'],p['expires']) if account_known and price_known else None)
