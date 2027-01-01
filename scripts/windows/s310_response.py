"""Offline first-turn inspection only. No dispatcher, authorization or ledger writes."""
from ai_chem_agent import Stop, adapter, check, compatibility
from ai_chem_agent.profiles import Usage
from ai_chem_input.config import loads
from ai_chem_input.early_integration import contracts
from ai_chem_input.provenance import canonical
from s39_engine import MISSING, describe
from s39_policy import ASTRA
from s3_policy import RESERVE, TOOL

RULE = 'U2-OFFLINE-2'
OPTIONS = {'async':'ASYNC','allowed_callers':'ALLOWED_CALLERS',
           'output_schema':'OUTPUT_SCHEMA','defer_loading':'DEFER_LOADING'}


def classify(value):
    if value is None:
        return 'NULL'
    if type(value) is bool:
        return 'TRUE' if value else 'FALSE'
    if type(value) is int and value==0:
        return 'INTEGER_ZERO'
    return 'OTHER'


def declarations(data):
    # Only paths from the immutable local schema can enter a report.
    wanted = contracts.wire_tools([TOOL])
    tools = data.get('tools',MISSING)
    eager = (type(tools) is list and len(tools)==1 and type(tools[0]) is dict
             and tools[0].get('defer_loading') is False)
    if eager:
        wanted = [dict(wanted[0],defer_loading=False)]
    issues = []
    labels = {}

    def compare(path,expected,seen):
        if type(expected) is list and type(seen) is list and len(seen)==len(expected)==1:
            compare(path+'[0]',expected[0],seen[0])
        elif type(expected) is dict and type(seen) is dict:
            for key,value in expected.items():
                compare(path+'.'+key,value,seen.get(key,MISSING))
            extras = [k for k in seen if k not in expected]
            for key in extras[:16]:
                label = OPTIONS.get(key) if path=='tools[0]' else None
                if label is None:
                    # Per-inspection ordinal only. Never hash a guessable private field name.
                    label = labels.setdefault(key,'LOCAL_%d'%(len(labels)+1))
                issues.append(dict(path=path+'.<extra>',total=len(extras),field=label,
                                   observed=describe(seen[key]),value_class=classify(seen[key])))
        elif type(seen) is not type(expected) or seen!=expected:
            issues.append(dict(path=path,expected=describe(expected),observed=describe(seen)))

    compare('tools',wanted,tools)
    return dict(issues=issues,eager_false=eager,match=not issues)


def output_issues(data):
    failures = []
    items = data.get('output')
    if type(items) is not list or not 1<=len(items)<=16:
        return ['OUTPUT_SHAPE']
    ids = set()
    for part in items:
        if type(part) is not dict or part.get('type') not in ('function_call','message','reasoning'):
            failures.append('OUTPUT_TYPE')
            continue
        for key in (('id','call_id') if part['type']=='function_call' else ('id',)):
            try:
                value = adapter._id(part.get(key))
                if value in ids or value==data.get('id'):
                    failures.append('DUPLICATE_CALL_ID' if key=='call_id' else 'DUPLICATE_ID')
                ids.add(value)
            except Stop:
                failures.append('INVALID_ID')
    try:
        item = adapter.normalize(data)
        if (item['type']!='function_call' or item['name']!=TOOL or items[-1]!=item
                or type(item['arguments']) is not str or loads(item['arguments'])!={}):
            failures.append('FUNCTION_CONTRACT')
    except Exception:
        failures.append('OUTPUT_STRUCTURE')
    return failures


def hosted_usage(value):
    if value is MISSING:
        return 'MISSING'
    if compatibility.unused_tools(value):
        return 'ZERO'
    if type(value) is dict:
        for group,key,code in [('web_search','num_requests','WEB_NONZERO'),
                               ('image_gen','total_tokens','IMAGE_NONZERO')]:
            counters = value.get(group)
            if type(counters) is dict and type(counters.get(key)) is int and counters[key]>0:
                return code
    return 'UNVERIFIED'


def inspect(reply,count):
    data = adapter.decode(reply)
    definition = declarations(data)
    choice = data.get('tool_choice',MISSING)
    mode = dict(match=choice=='required',observed=describe(choice))
    hosted = data.get('tool_usage',MISSING)
    tool_status = hosted_usage(hosted)
    output = output_issues(data)
    for item in data.get('output') if type(data.get('output')) is list else []:
        if type(item) is dict and (item.get('id')==reply.request_id or
                                  item.get('call_id')==reply.request_id):
            output.append('HTTP_ID_REUSE')
            break
    faults = []
    try:
        usage = Usage.parse(data.get('usage'))
    except Stop:
        usage = None
        faults.append('USAGE')
    if usage and (type(count) is not int or usage.inputs!=count or not 1<=count<=2048
                  or usage.outputs>1024):
        faults.append('TOKEN_SCOPE')
    if data.get('service_tier')!='default' or data.get('background',False) is not False:
        faults.append('RATE_SCOPE')
    if data.get('modalities',['text'])!=['text']:
        faults.append('MODALITY')
    if data.get('prompt_cache_retention') not in (None,'30m','24h') or (usage and usage.write12):
        faults.append('CACHE')
    try:
        compatibility.generation_terms(data)
    except Stop:
        faults.append('TERMS')
    try:
        adapter.identify(ASTRA,data.get('model'))
        check(adapter._id(reply.request_id)!=adapter._id(data.get('id')) and
              data.get('object')=='response','IDENTITY')
    except Stop:
        faults.append('IDENTITY')
    if reply.status!=200 or data.get('error') is not None or data.get('status')!='completed':
        faults.append('STATUS')
    if tool_status!='ZERO':
        faults.append('HOSTED_USAGE')
    if not definition['match']:
        faults.append('DECLARATION')
    if not mode['match']:
        faults.append('CHOICE')
    if output:
        faults.append('OUTPUT')
    amount = usage.cost(ASTRA) if usage else None
    if amount is not None and amount>RESERVE[ASTRA]:
        faults.append('OVER_LIMIT')
    cost_evidence = not faults
    try:
        compatibility.evaluation(data)
    except Stop:
        faults.append('EVALUATION_SETTINGS')
    return dict(rule=RULE,declaration=definition,choice=mode,hosted=tool_status,
                output=output,usage_valid=usage is not None,reference_nusd=amount,
                tariff='STANDARD_REFERENCE' if not set(faults).intersection(
                    {'IDENTITY','RATE_SCOPE','MODALITY','CACHE','TERMS'}) else 'UNVERIFIED',
                cost_evidence='CONSISTENT' if cost_evidence else 'INSUFFICIENT',
                evaluation='HOLD' if faults else 'STRUCTURE_ONLY',faults=faults,
                tool_calls=0,followup_http=0,settlement='NOT_PERFORMED',
                retained_nusd=max(RESERVE[ASTRA],amount or 0))


def self_check():
    from ai_chem_agent.transport import Reply
    image = dict(input_tokens=0,output_tokens=0,total_tokens=0,
                 input_tokens_details=dict(text_tokens=0,image_tokens=0),
                 output_tokens_details=dict(text_tokens=0,image_tokens=0))
    data = dict(object='response',id='fixture',status='completed',model=ASTRA,
                reasoning=dict(effort='medium'),service_tier='default',tool_choice='required',
                tools=contracts.wire_tools([TOOL]),
                tool_usage=dict(web_search=dict(num_requests=0),image_gen=image),
                usage=dict(input_tokens=489,output_tokens=15,total_tokens=504,
                           input_tokens_details=dict(cached_tokens=0,cache_write_tokens=0),
                           output_tokens_details=dict(reasoning_tokens=0)),
                output=[dict(type='function_call',name=TOOL,arguments='{}',id='item',call_id='call')])
    def probe():
        return inspect(Reply(200,canonical(data),'sample'),489)
    check(not probe()['faults'],'EXACT')
    tool = data['tools'][0]
    tool['defer_loading'] = False
    check(not probe()['faults'],'EAGER_FALSE')
    data['tools'] = [dict(contracts.wire_tools([TOOL])[0],fixture_extra=None)]
    data['tool_choice'] = 'none'
    result = probe()
    check(result['faults']==['DECLARATION','CHOICE'] and result['reference_nusd']==4512000 and
          result['retained_nusd']==81920000,'MULTIPLE_ISSUES')
    return dict(rule=RULE,exact=True,eager_false=True,combined_faults=result['faults'])
