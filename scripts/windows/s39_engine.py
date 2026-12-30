"""Astra-only paid path. Tool declarations, billing and execution have separate proofs."""
from dataclasses import asdict

from ai_chem_agent import Stop, adapter, check, compatibility
from ai_chem_agent.profiles import Usage
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.provenance import canonical
from s3_book import Book
import s3_engine as engine
import s3_policy as original
import s39_policy as p

MISSING = object()


class Followup(Book):
    policy = p
    order = tuple(x for x in engine.ORDER if x[0]==p.ASTRA)
    requests = len(order)


def describe(value):
    return dict(present=value is not MISSING,
                kind='MISSING' if value is MISSING else compatibility._TYPES.get(type(value),'OTHER'),
                count=len(value) if type(value) in (dict,list) else None)


def difference(path,want,seen):
    """Report the first differing safe subpath per top-level field. Never emit a wire key."""
    if type(want) is dict and type(seen) is dict:
        for k in want:
            problem = difference(path+'.'+k,want[k],seen.get(k,MISSING))
            if problem:
                return problem
        if len(seen)>len(want):
            return dict(field=path+'.<extra>',expected=describe(want),observed=describe(seen))
    elif type(want) is list and type(seen) is list and len(want)==len(seen)==1:
        return difference(path+'[0]',want[0],seen[0])
    elif seen is MISSING or type(want) is not type(seen) or canonical(want)!=canonical(seen):
        return dict(field=path,expected=describe(want),observed=describe(seen))
    return None


def echo(request,data,seq):
    check(seq in (1,3),'ORDER')
    result = dict(rule=p.RULE,seq=seq,turn=1 if seq==1 else 2,stage='echo',issues=[],applied=[])
    for field,reason in [('tools','TOOL_ECHO_TOOLS_MISMATCH'),('tool_choice','TOOL_ECHO_CHOICE_MISMATCH')]:
        expected = request[field]
        actual = data.get(field,MISSING)
        # Match an additional exact representation, never project the received object.
        if (seq==1 and field=='tools' and type(actual) is list and len(actual)==1
                and type(actual[0]) is dict and actual[0].get('defer_loading') is False):
            expected = [dict(expected[0],defer_loading=False)]
            result['applied'].append('EAGER_FALSE')
        issue = difference(field,expected,actual)
        if issue:
            result['issues'].append(dict(issue,reason=reason))
    return result


def billing(reply,data,model,ids):
    """Check the original declarations and output for possible non-text charges."""
    engine.remember(ids,reply.request_id)
    engine.remember(ids,data.get('id'))
    check(data.get('object')=='response','PROTOCOL')
    adapter.identify(model,data.get('model'))
    check(reply.status==200 and data.get('error') is None and
          data.get('status') in ('completed','incomplete','failed'),'UNKNOWN_BILLING')
    check(data.get('service_tier')=='default' and data.get('modalities',['text'])==['text']
          and data.get('background',False) is False,'TARIFF')
    check(data.get('prompt_cache_retention') in (None,'30m','24h'),'RETENTION')
    compatibility.generation_terms(data)
    usage = data.get('tool_usage')
    check(usage in (None,{}) or compatibility.unused_tools(usage),'HOSTED_USAGE')
    tools = data.get('tools',[])
    check(type(tools) is list and all(type(t) is dict and t.get('type')=='function' and
          not t.keys()-{'type','name','description','parameters','strict','defer_loading'} for t in tools),
          'TOOL_CHARGE_UNKNOWN')
    choice = data.get('tool_choice','none')
    check(choice in ('required','none','auto') or
          (type(choice) is dict and choice.get('type')=='function' and set(choice)=={'type','name'}),
          'TOOL_CHARGE_UNKNOWN')
    check(type(data.get('output')) is list,'OUTPUT_UNKNOWN')
    for item in data['output']:
        check(type(item) is dict and item.get('type') in ('message','function_call','reasoning'),
              'UNSUPPORTED_ITEM')
        engine.remember(ids,item.get('id'))
        if item['type']=='function_call':
            adapter._id(item.get('call_id'))
            check(item['call_id'] not in ids,'REPLAY')
    calls = [item['call_id'] for item in data['output'] if item['type']=='function_call']
    check(len(calls)==len(set(calls)) and not ids.intersection(calls),'REPLAY')


class Session(engine.Session):
    def generation(self,reply,data,request,model,receipt,seq):
        evidence = echo(request,data,seq)
        self.where('billing','usage',data.get('usage'))
        usage = None
        amount = 0
        try:
            usage = Usage.parse(data.get('usage'))
            amount = usage.cost(model)
            billing(reply,data,model,self.ids)
            check(amount<=original.RESERVE[model],'OVER_LIMIT')
            check(usage.inputs==receipt['verified_input_tokens'] and usage.outputs<=1024,'TOKEN_MISMATCH')
            check(not usage.write12,'CACHE_TTL')
        except Stop as exc:
            code = getattr(exc,'detail',{}).get('reason',str(exc))
            self.writer.add('reference',seq=seq,usage=asdict(usage) if usage else None,
                            reference_nusd=amount,echo=evidence,reason=code)
            raise
        self.writer.add('cost',seq=seq,usage=asdict(usage),amount=amount,echo=evidence,
                        identity=digest([reply.request_id,data['id']]))
        if evidence['issues']:
            issue = evidence['issues'][0]
            self.detail = dict(stage='echo',field=issue['field'],observed=issue['observed']['kind'])
            raise Stop(issue['reason'])
        self.where('structure','output',data.get('output'))
        compatibility.evaluation(data)
        item = adapter.normalize(data)
        self.writer.add('structure',seq=seq,accepted=True)
        return data,item


def reconcile(book):
    check(type(book) is Followup,'LANE')
    result = engine._replay(book)
    return dict(result,incident=book.prior['s3'],previous_unresolved_nusd=23040000,
                previous_settled_nusd=6682000,rule=p.RULE)


def run(book,confirm,memory=None):
    check(type(book) is Followup,'LANE')
    return engine._drive(book,confirm,memory,Session,(p.ASTRA,),reconcile)
