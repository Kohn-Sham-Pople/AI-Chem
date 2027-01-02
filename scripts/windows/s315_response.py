"""U2-ASTRA-2. Compare the unedited wire object and record only closed diagnostics."""
from dataclasses import asdict

from ai_chem_agent import Stop, adapter, check, compatibility, provider, transport
from ai_chem_agent.profiles import Usage
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
import s3_engine as base
import s311_cli
import s311_engine as compare
import s312_engine
from s313_sol import first_failure
import s315_policy as p


def declaration(request,data,seq):
    check(type(seq) is int and seq in (1,3) and request['model']==p.MODEL,'ASTRA_TURN')
    if seq==3:
        check(request['tools']==[] and request['tool_choice']=='none','TURN_TWO_REQUEST')
    else:
        check(sha256(base.wire(request))==p.check_files()['request']['first']['create'],'STATIC_MATRIX')
    echo = compare.declaration(request,data,seq,p.PIN)
    # Match this single additional representation only after comparing all fields.
    if (seq==1 and data.get('model')==p.MODEL and echo['choice_match']
            and echo['fields']['OUTPUT_SCHEMA']['kind']=='NULL' and
            [x['code'] for x in echo['issues']]==['UNSUPPORTED_OUTPUT_SCHEMA']):
        candidate = dict(request,tools=[dict(request['tools'][0],output_schema=None)])
        expanded = compare.declaration(candidate,data,seq,p.PIN)
        if not expanded['issues']:
            echo = expanded
            echo['fields']['OUTPUT_SCHEMA']['accepted_default'] = True
            echo['applied'].append('OUTPUT_SCHEMA')
    for item in echo['issues']:
        for key,label in compare.OPTIONS.items():
            if item['code']=='UNSUPPORTED_'+label:
                item['path']='tools[0].'+key
    echo.update(rule=p.RULE,hosted=compare.hosted(data.get('tool_usage',compare.MISSING)),
                output=compare.describe(data.get('output')),usage=compare.describe(data.get('usage')))
    return echo


def billing(reply,data,echo,count):
    faults = []
    if reply.status!=200:
        faults.append(provider.provider_error(reply.status,data.get('error')))
    faults.extend(x['code'] for x in echo['issues'])
    tests = [
        (echo['choice_match'],'CHOICE'),
        (echo['hosted']=='ZERO','HOSTED_'+echo['hosted']),
        (data.get('object')=='response' and data.get('error') is None,'RESPONSE'),
        (data.get('model')==p.MODEL,'MODEL'),
        (data.get('status') in ('completed','incomplete','failed'),'STATUS'),
        (data.get('service_tier')=='default' and data.get('background',False) is False,'TARIFF'),
        (data.get('modalities',['text'])==['text'],'MODALITY'),
        (data.get('prompt_cache_retention') in (None,'30m','24h'),'RETENTION')]
    faults.extend(label for ok,label in tests if not ok)
    try:
        compatibility.generation_terms(data)
    except compatibility.Incompatible as exc:
        faults.append(exc.detail['reason'])
    try:
        usage = Usage.parse(data.get('usage'))
    except Stop:
        faults.append('USAGE_INVALID' if 'usage' in data else 'USAGE_MISSING')
        return faults,None,0
    amount = usage.cost(p.MODEL)
    if amount>p.base.RESERVE[p.MODEL]:
        faults.append('OVER_LIMIT')
    if usage.inputs!=count or usage.outputs>1024:
        faults.append('COUNT_MISMATCH')
    if usage.write12:
        faults.append('WRITE_TTL')
    return faults,usage,amount


def diagnose(reply,data,request,seq,count,ids):
    echo = declaration(request,data,seq)
    faults,usage,amount = billing(reply,data,echo,count)
    grading = []
    try:
        compatibility.evaluation(data)
    except compatibility.Incompatible as exc:
        grading.append(exc.detail['reason'])
    items = data.get('output')
    item = None
    try:
        base.remember(ids,reply.request_id)
        base.remember(ids,data.get('id'))
        check(type(items) is list and 1<=len(items)<=16,'OUTPUT_SHAPE')
        for part in items:
            check(type(part) is dict and part.get('type') in ('message','function_call','reasoning'),
                  'OUTPUT_KIND')
            base.remember(ids,part.get('id'))
        item = adapter.normalize(data)
        if seq==1:
            check(item['type']=='function_call' and item['name']==p.base.TOOL and items[-1]==item,
                  'FUNCTION_CHOICE')
            check(item['call_id'] not in ids,'CALL_ID_REUSE')
            try:
                valid = type(item['arguments']) is str and loads(item['arguments'])=={}
            except (InputError,ValueError,RecursionError):
                valid = False
            check(valid,'FUNCTION_ARGUMENTS')
        else:
            check(item['type']=='message','TURN_TWO_TOOL')
    except Stop as exc:
        # A verified text-only refusal can still have well-defined usage.
        text = (type(items) is list and items and all(type(x) is dict and
                x.get('type') in ('message','reasoning') for x in items))
        if text and str(exc) in ('REFUSAL','INCOMPLETE','ANSWER_SCHEMA'):
            grading.append(str(exc))
        else:
            faults.append(str(exc))
    echo.update(billing_faults=faults,evaluation_faults=grading)
    if faults or grading:
        echo['first_failure'] = first_failure(echo,data,reply.status)
    return echo,usage,amount,item


class Session(s312_engine.Session):
    """Inherit the final authority check after each durable intent."""
    def generation(self,reply,data,request,model,receipt,seq):
        check(model==p.MODEL,'ASTRA_MODEL')
        self.where('billing','usage',data.get('usage'))
        echo,usage,amount,item = diagnose(reply,data,request,seq,receipt['verified_input_tokens'],self.ids)
        if echo['billing_faults']:
            self.detail = echo['first_failure']
            self.writer.add('reference',seq=seq,usage=asdict(usage) if usage else None,
                            reference_nusd=amount,echo=echo,reason=self.detail['code'])
            raise Stop(self.detail['code'])
        self.writer.add('cost',seq=seq,usage=asdict(usage),amount=amount,echo=echo,
                        identity=digest([reply.request_id,data['id']]))
        if echo['evaluation_faults']:
            self.detail = echo['first_failure']
            raise Stop(self.detail['code'])
        self.writer.add('structure',seq=seq,accepted=True)
        return data,item

    def post(self,*args,**kwargs):
        try:
            return super().post(*args,**kwargs)
        except Stop as exc:
            if self.detail['stage']=='response' and str(exc) in ('BAD_JSON','PROTOCOL','EMPTY','SIZE'):
                self.detail = dict(stage='response',field='body',observed='INVALID')
            self.detail = dict(self.detail,code=str(exc))
            raise


class Witness(s311_cli.Witness):
    """Synthetic Astra only. Never a source of credentials or historical observations."""
    def send(self,path,body,cancelled):
        check(loads(body)['model']==p.MODEL,'ASTRA_MODEL')
        reply = super().send(path,body,cancelled)
        if len(self.sent)!=2:
            return reply
        obj = loads(reply.raw)
        tool, = obj['tools']
        del tool['allowed_callers'],tool['defer_loading']
        tool['output_schema'] = None
        return transport.Reply(reply.status,canonical(obj),reply.request_id)
