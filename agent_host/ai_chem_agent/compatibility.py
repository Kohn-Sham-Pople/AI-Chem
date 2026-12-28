"""Closed diagnostics. Never derive a field path or message from provider text."""
from . import Stop, check

_MISSING = object()
_TYPES = {str:'STRING', dict:'OBJECT', list:'ARRAY', int:'INTEGER', float:'NUMBER',
          bool:'BOOLEAN', type(None):'NULL'}
_BILLING = {
    'SERVICE_TIER':'service_tier', 'HOSTED_USAGE':'tool_usage', 'TOOLS':'tools', 'TOOL_POLICY':'tool_choice',
    'MODALITIES':'modalities', 'RETENTION':'prompt_cache_retention',
    'CACHE_FORMAT':'prompt_cache_options', 'CACHE_KEYS':'prompt_cache_options',
    'CACHE_MODE':'prompt_cache_options.mode', 'CACHE_TTL':'prompt_cache_options.ttl',
    'CACHE_COMPARISON':'prompt_cache_options.comparison_response_id',
    'REASONING_FORMAT':'reasoning', 'REASONING_MODE':'reasoning.mode',
    'EXPERIMENTAL':'reasoning.experimental',
}
_EVALUATION = {
    'STORE':'store', 'BACKGROUND':'background', 'PARALLEL':'parallel_tool_calls',
    'PREVIOUS':'previous_response_id', 'REASONING_REQUIRED':'reasoning',
    'EFFORT':'reasoning.effort',
}


def validate(detail):
    check(type(detail) is dict and set(detail)=={'stage','reason','field','observed'}, 'DIAGNOSTIC')
    fields = {'BILLING':_BILLING, 'EVALUATION':_EVALUATION}
    check(type(detail['stage']) is str and type(detail['reason']) is str
          and detail['reason'] in fields.get(detail['stage'], {})
          and fields[detail['stage']][detail['reason']]==detail['field']
          and detail['observed'] in (*_TYPES.values(),'MISSING','OTHER'), 'DIAGNOSTIC')


class Incompatible(Stop):
    def __init__(self,code,container):
        super().__init__('INCOMPATIBLE')
        billing = code in _BILLING
        field = (_BILLING if billing else _EVALUATION)[code]
        value = container.get(field.split('.')[-1], _MISSING)
        self.detail = dict(stage='BILLING' if billing else 'EVALUATION',reason=code,field=field,
                           observed='MISSING' if value is _MISSING else _TYPES.get(type(value),'OTHER'))


def unused_tools(value):
    # Exact documented zero family structure. False, floats, sparse or novel
    # counters do not prove zero. No inference from a tool summary alone.
    def zeros(obj, names):
        return type(obj) is dict and obj.keys()==names and all(
            type(n) is int and n==0 for n in obj.values())

    if type(value) is not dict or value.keys()!={'image_gen','web_search'}:
        return False
    image = value['image_gen']
    if type(image) is not dict or not zeros(value['web_search'],{'num_requests'}):
        return False
    details = {'input_tokens_details','output_tokens_details'}
    amounts = {'input_tokens','output_tokens','total_tokens'}
    return (image.keys()==details|amounts and zeros({k:image[k] for k in amounts},amounts)
            and all(zeros(image[k],{'text_tokens','image_tokens'}) for k in details))


def billing(data, fixed):
    if data.get('service_tier')!='default':
        raise Incompatible('SERVICE_TIER',data)
    tools = data.get('tool_usage')
    if tools not in (None,{}) and not (fixed and unused_tools(tools)):
        raise Incompatible('HOSTED_USAGE',data)
    if fixed and data.get('tools',[])!=[]:
        raise Incompatible('TOOLS',data)
    if fixed and data.get('tool_choice','none')!='none':
        raise Incompatible('TOOL_POLICY',data)
    if data.get('modalities',['text'])!=['text']:
        raise Incompatible('MODALITIES',data)
    # 24h maximum retention is independent of the write TTL below.
    if data.get('prompt_cache_retention') not in (None,'30m','12h') and not (
            fixed and data['prompt_cache_retention']=='24h'):
        raise Incompatible('RETENTION',data)


def reasoning_flags(reason):
    if reason.get('mode','standard')!='standard':
        raise Incompatible('REASONING_MODE',reason)
    if reason.get('experimental') not in (None,{}):
        raise Incompatible('EXPERIMENTAL',reason)


def generation_terms(data):
    options = data.get('prompt_cache_options')
    if options is not None:
        if type(options) is not dict:
            raise Incompatible('CACHE_FORMAT',data)
        if options.keys()-{'mode','ttl','comparison_response_id'}:
            raise Incompatible('CACHE_KEYS',data)
        if options.get('mode','implicit')!='implicit':
            raise Incompatible('CACHE_MODE',options)
        if options.get('ttl','30m')!='30m':
            raise Incompatible('CACHE_TTL',options)
        if options.get('comparison_response_id') is not None:
            raise Incompatible('CACHE_COMPARISON',options)
    if data.get('prompt_cache_retention')=='12h':
        raise Incompatible('RETENTION',data)
    reason = data.get('reasoning')
    if reason is not None:
        if type(reason) is not dict:
            raise Incompatible('REASONING_FORMAT',data)
        reasoning_flags(reason)


def evaluation(data):
    for code in ('STORE','BACKGROUND','PARALLEL'):
        if data.get(_EVALUATION[code],False) is not False:
            raise Incompatible(code,data)
    if data.get('previous_response_id') is not None:
        raise Incompatible('PREVIOUS',data)
    reason = data.get('reasoning')
    if type(reason) is not dict:
        raise Incompatible('REASONING_REQUIRED',data)
    reasoning_flags(reason)
    if reason.get('effort')!='medium':
        raise Incompatible('EFFORT',reason)
