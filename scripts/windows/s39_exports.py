"""Optional local Sol-only aggregate cross-check. Never accounting authority."""
from pathlib import Path

from ai_chem_agent import Stop, check, evidence, personal, reconciliation as csvs
from ai_chem_agent.profiles import Usage
from ai_chem_agent.smoke_policy import digest
from s39_policy import SENT, SOL


def compare(prior,usage,cost):
    periods,u = csvs.days(usage,csvs.USAGE,SENT)
    billed,c = csvs.days(cost,csvs.COST,SENT)
    check(periods==billed,'PERIOD_MISMATCH')
    check(u['model']==SOL and u['service_tier']=='default' and u['batch']=='False','MODEL_FILTER')
    check(csvs.count(u['num_model_requests'])==1,'REQUEST_COUNT')
    check(not u['api_source'] and not c['api_source'],'SOURCE_FILTER')
    target = prior['target']
    check(personal.parse('project',u['project_id'])==target['project'] and
          personal.parse('organization',c['organization_id'])==target['organization'],'TARGET_FILTER')
    check(c['amount_currency'].lower()=='usd','CURRENCY')
    if c['amount_value'].startswith('-'):
        raise Stop('NEGATIVE_ADJUSTMENT')
    check(not any(c[k] for k in ('line_item','quantity','quantity_unit')),'EXTRA_CHARGE_REVIEW')
    for k in ('api_key_id','user_id','project_id'):
        check(not c[k] or c[k]==u[k],'BILLING_ID_CONFLICT')
    check(u['api_key_id'] and evidence.tracking(u['api_key_id'])==prior['tracking'],'KEY_UNVERIFIED')
    counts = {k:csvs.count(u[k]) for k in csvs.TOKENS}
    check(counts['input_tokens']==561,'INPUT_OBSERVATION')
    out,cached,w30,w12 = (counts[k] for k in ('output_tokens','input_cached_tokens',
                         'input_cache_write_30m_tokens','input_cache_write_12h_tokens'))
    check(0<out<=1024 and counts==dict(dict.fromkeys(csvs.TOKENS,0),
          input_tokens=561,output_tokens=out,input_text_tokens=561,output_text_tokens=out,
          input_cached_tokens=cached,input_cached_text_tokens=cached,input_cache_write_tokens=w30+w12,
          input_cache_write_30m_tokens=w30,input_cache_write_12h_tokens=w12,
          input_uncached_tokens=561-cached-w30-w12),'BREAKDOWN_REVIEW')
    amount = Usage(561,out,cached,write30=w30,write12=w12).cost(SOL)
    reported = csvs.money(c['amount_value'])
    return dict(status='ARITHMETIC_ONLY' if amount==reported else 'AMOUNT_REVIEW',
                calculated_nusd=amount,reported_nusd=reported,
                cost_key='MATCH' if c['api_key_id'] else 'UNVERIFIED',
                cost_project='MATCH' if c['project_id'] else 'UNVERIFIED',
                cache='TTL_REVIEW' if w12 else 'STANDARD')


def inspect(folder,prior):
    result = dict(incident=digest(prior['s3']),attribution='INSUFFICIENT',
                  status='NO_EXPORT',settlement='NOT_PERFORMED',hold=20480000)
    try:
        paths = csvs.discover(Path(folder))
        if paths:
            result.update(compare(prior,*(csvs.read(path) for path in paths)))
    except Stop as exc:
        code = str(exc)
        result['status'] = {'EMPTY_EVENT':'ABSENT_OR_DELAYED','OTHER_ACTIVITY':'MULTIPLE_OR_OTHER_DAY',
                            'CSV_WINDOW':'WINDOW_OR_DUPLICATE','SUB_NUSD_PRECISION':'ROUNDING_REVIEW',
                            'ROUNDED_USD':'ROUNDING_REVIEW'}.get(code,code)
    return result
