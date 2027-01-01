"""Optional local aggregate comparisons. No request-level attribution or writes."""
import csv

from ai_chem_agent import Stop, check, evidence, personal, reconciliation as csvs
from ai_chem_agent.profiles import Usage
from s39_policy import ASTRA


def compare(event,prior,activity,cost):
    at = event['attempt']
    check(at//csvs.DAY==event['reply']//csvs.DAY,'DAY_BOUNDARY')
    days,u = csvs.days(activity,csvs.USAGE,at)
    window,c = csvs.days(cost,csvs.COST,at)
    check(days==window,'PERIOD')
    check(u['model']==ASTRA and u['service_tier']=='default' and u['batch']=='False','MODEL_TIER')
    check(csvs.count(u['num_model_requests'])==1,'AGGREGATE')
    check(not u['api_source'] and not c['api_source'],'SOURCE_SCOPE')
    check(personal.parse('project',u['project_id'])==prior['target']['project'] and
          personal.parse('organization',c['organization_id'])==prior['target']['organization'],'TARGET')
    check(u['api_key_id'] and evidence.tracking(u['api_key_id'])==prior['tracking'],'KEY_SCOPE')
    for k in ('api_key_id','user_id','project_id'):
        check(not c[k] or c[k]==u[k],'COST_ID_CONFLICT')
    check(c['amount_currency'].lower()=='usd','CURRENCY')
    check(not any(c[k] for k in ('quantity','quantity_unit','line_item')),'EXTRA_ITEM')
    usage = Usage(**event['usage'])
    tokens = dict.fromkeys(csvs.TOKENS,0)
    tokens.update(input_tokens=usage.inputs,output_tokens=usage.outputs,
                  input_text_tokens=usage.inputs,output_text_tokens=usage.outputs,
                  input_cached_tokens=usage.cached,input_cached_text_tokens=usage.cached,
                  input_cache_write_tokens=usage.write30+usage.write12,
                  input_cache_write_30m_tokens=usage.write30,input_cache_write_12h_tokens=usage.write12,
                  input_uncached_tokens=usage.inputs-usage.cached-usage.write30-usage.write12)
    check({k:csvs.count(u[k]) for k in tokens}==tokens,'TOKEN_BREAKDOWN')
    amount = csvs.money(c['amount_value'])
    check(usage.cost(ASTRA)==event['reference'],'RATE')
    return dict(status='ARITHMETIC_ONLY' if amount==event['reference'] else 'AMOUNT_DIFFERENCE',
                cost_project='MATCH' if c['project_id'] else 'UNKNOWN',
                cost_key='MATCH' if c['api_key_id'] else 'UNKNOWN',
                source='UNSPECIFIED',delta_nusd=amount-event['reference'])


def optional(folder,event,prior):
    result = dict(status='NO_EXPORT',attribution='UNVERIFIED',settlement='NOT_PERFORMED')
    try:
        pair = csvs.discover(folder)
        if pair:
            values = [csvs.read(path) for path in pair]
            comparison = compare(event,prior,*values)
            check(pair==csvs.discover(folder) and values==[csvs.read(path) for path in pair],
                  'CSV_CHANGED')
            result.update(comparison)
        elif folder.exists() and any(folder.iterdir()):
            result['status'] = 'PAIR_INCOMPLETE'
    except Stop as exc:
        result['status'] = str(exc)
    except (OSError,UnicodeError,csv.Error):
        result['status'] = 'CSV_UNREADABLE'
    return result
