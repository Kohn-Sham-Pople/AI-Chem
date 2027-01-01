"""One new Sol U2 sample. Retain the original request builder, tool and grader."""
from dataclasses import asdict

from ai_chem_agent import Stop, adapter, check, compatibility, provider
from ai_chem_agent.profiles import Usage
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical
import s3_book
import s3_engine as base
import s3_policy as legacy
from s39_engine import MISSING, describe
from s310_response import OPTIONS, hosted_usage
import s311_policy as p


class Sample(s3_book.Book):
    policy = p
    order = tuple(row for row in base.ORDER if row[0]==p.SOL)
    requests = len(order)

    def check_install(self):
        super().check_install()
        check(self.memory==(self.prior['evidence']=='ISOLATED_HTTP'),'LANE')
        check(self.memory or self.prior['evidence']=='PROVIDER_USAGE','LANE')

    def permission(self):
        # A changed name, a cli switch or an existing S3 decision cannot amend B3.9.
        check(self.memory,p.check_files()['operator_authority'])

    def issue(self,confirm):
        self.permission()
        return super().issue(confirm)

    def authority(self,current=False,remaining=0):
        if current:
            self.permission()
        return super().authority(current,remaining)

    def consume(self):
        # Claim Run even if the clock, approval window or a later check fails.
        self.permission()
        auth = self.authority()
        s3_book.append(self.used,auth)
        s3_book.append(self.log/'started',auth)
        check(self.clock.now()>=auth['issued'],'CLOCK_CHANGED')
        check(auth==self.authority(True,self.requests),'GRANT_CHANGED')
        return auth


def candidate_pin(scope,name):
    return digest(['U2-local-field',scope,name])[:24]


def declaration(request,data,seq,scope):
    """Compare the whole received object. Derive paths only from the frozen request."""
    check(seq in (1,3),'TURN')
    issues,applied,known = [],[],{}
    actual = data.get('tools',MISSING)
    one = type(actual) is list and len(actual)==1 and type(actual[0]) is dict
    expected = request['tools']
    if seq==1:
        wanted = dict(expected[0])
        for k,label in OPTIONS.items():
            value = actual[0].get(k,MISSING) if one else MISSING
            allowed = ((k=='defer_loading' and value is False) or
                       (k=='allowed_callers' and value==['direct']))
            known[label] = dict(describe(value),accepted_default=allowed)
            if allowed:
                wanted[k] = value
                applied.append(label)
        expected = [wanted]

    def fail(code,path,value,**fields):
        if len(issues)<16:
            issues.append(dict(code=code,path=path,observed=describe(value),**fields))

    def compare(path,want,got):
        if type(got) is dict and type(want) is dict:
            for key,v in want.items():
                compare(path+'.'+key,v,got.get(key,MISSING))
            for key in got:
                if key not in want:
                    label = OPTIONS.get(key) if path=='tools[0]' else None
                    if label:
                        fail('UNSUPPORTED_'+label,path+'.<extra>',got[key])
                    else:
                        fail('UNKNOWN_FIELD',path+'.<extra>',got[key],candidate=candidate_pin(scope,key))
        elif type(got) is list and type(want) is list and len(got)==len(want):
            for i,v in enumerate(want):
                compare(path+'[%d]'%i,v,got[i])
        elif type(got) is not type(want) or canonical(want)!=canonical(got):
            fail('DECLARATION_CHANGED',path,got)

    compare('tools',expected,actual)
    choice = data.get('tool_choice',MISSING)
    return dict(rule=p.RULE,seq=seq,turn=seq//2+1,fields=known,applied=applied,
                tools=describe(actual),definition=describe(actual[0] if one else MISSING),
                mode=describe(choice),choice_match=choice==request['tool_choice'],issues=issues)


def hosted(value):
    status = hosted_usage(value)
    if type(value) is dict and set(value)=={'image_gen','web_search'}:
        # Accept the documented optional zero counters only, never sparse totals.
        def zero(group,keys):
            return type(group) is dict and group.keys()==keys and all(
                type(n) is int and n==0 for n in group.values())
        img = value['image_gen']
        if type(img) is dict and zero(value['web_search'],{'num_requests'}):
            extra = {'cached_tokens','cached_tokens_details','output_tokens_details'}
            if (img.keys()-extra=={'input_tokens','output_tokens','total_tokens','input_tokens_details'}
                    and all(type(img[k]) is int and img[k]==0 for k in
                            ('input_tokens','output_tokens','total_tokens'))
                    and all(zero(img[k],{'text_tokens','image_tokens'}) for k in
                            ('input_tokens_details','output_tokens_details') if k in img)
                    and ('cached_tokens' not in img or type(img['cached_tokens']) is int
                         and img['cached_tokens']==0)
                    and ('cached_tokens_details' not in img or
                         zero(img['cached_tokens_details'],{'cached_text_tokens','cached_image_tokens'}))):
                return 'ZERO'
    return status


def diagnose(reply,data,request,seq,count,ids,scope):
    echo = declaration(request,data,seq,scope)
    costs,assessment = [],[]
    if echo['issues']:
        costs.append(echo['issues'][0]['code'])
    if not echo['choice_match']:
        costs.append('CHOICE')
    echo['hosted'] = hosted(data.get('tool_usage',MISSING))
    if echo['hosted']!='ZERO':
        costs.append('HOSTED_'+echo['hosted'])
    if reply.status!=200:
        costs.insert(0,provider.provider_error(reply.status,data.get('error')))
    if data.get('object')!='response' or data.get('error') is not None:
        costs.append('RESPONSE')
    if data.get('model')!=p.SOL:
        costs.append('MODEL')
    if data.get('status') not in ('completed','incomplete','failed'):
        costs.append('STATUS')
    if data.get('service_tier')!='default' or data.get('background',False) is not False:
        costs.append('TARIFF')
    if data.get('modalities',['text'])!=['text']:
        costs.append('MODALITY')
    if data.get('prompt_cache_retention') not in (None,'30m','24h'):
        costs.append('RETENTION')
    try:
        compatibility.generation_terms(data)
    except Stop as exc:
        costs.append(exc.detail['reason'])
    usage = None
    try:
        usage = Usage.parse(data.get('usage'))
    except Stop:
        costs.append('USAGE_MISSING' if 'usage' not in data else 'USAGE_INVALID')
    amount = usage.cost(p.SOL) if usage else 0
    if usage:
        if amount>legacy.RESERVE[p.SOL]:
            costs.append('OVER_LIMIT')
        if usage.inputs!=count or usage.outputs>1024:
            costs.append('COUNT_MISMATCH')
        if usage.write12:
            costs.append('WRITE_TTL')
    items = data.get('output')
    echo['output'] = describe(items)
    try:
        base.remember(ids,reply.request_id)
        base.remember(ids,data.get('id'))
        check(type(items) is list and 1<=len(items)<=16,'OUTPUT_SHAPE')
        for part in items:
            check(type(part) is dict and part.get('type') in ('function_call','message','reasoning'),
                  'OUTPUT_KIND')
            base.remember(ids,part.get('id'))
    except Stop as exc:
        costs.append(str(exc))
    try:
        compatibility.evaluation(data)
    except Stop as exc:
        assessment.append(exc.detail['reason'])
    item = None
    try:
        item = adapter.normalize(data)
    except Stop as exc:
        # A malformed tool or additional item cannot be priced as a valid local read.
        if type(items) is list and items and all(type(i) is dict and i.get('type') in
                ('reasoning','message') for i in items) and str(exc) in ('REFUSAL','INCOMPLETE','ANSWER_SCHEMA'):
            assessment.append(str(exc))
        else:
            costs.append('OUTPUT_'+str(exc))
    if item is not None:
        if seq==1:
            if item['type']!='function_call' or item.get('name')!=legacy.TOOL or items[-1]!=item:
                costs.append('FUNCTION_CHOICE')
            else:
                if item['call_id'] in ids:
                    costs.append('CALL_ID_REUSE')
                try:
                    valid = type(item['arguments']) is str and loads(item['arguments'])=={}
                except (ValueError,RecursionError,InputError):
                    valid = False
                if not valid:
                    costs.append('FUNCTION_ARGUMENTS')
        elif item['type']!='message':
            costs.append('TURN_TWO_TOOL')
    echo.update(billing_faults=costs,evaluation_faults=assessment,usage=describe(data.get('usage',MISSING)))
    return echo,usage,amount,item


class Session(base.Session):
    def post(self,*args,**kwargs):
        try:
            return super().post(*args,**kwargs)
        except TimeoutError:
            raise Stop('TIMEOUT') from None
        except (OSError,EOFError):
            raise Stop('RESPONSE_LOST') from None

    def generation(self,reply,data,request,model,receipt,seq):
        check(model==p.SOL,'MODEL')
        self.where('billing','usage',data.get('usage'))
        echo,usage,amount,item = diagnose(reply,data,request,seq,receipt['verified_input_tokens'],
                                          self.ids,self.writer.book.identity)
        if echo['billing_faults']:
            code = echo['billing_faults'][0]
            self.writer.add('reference',seq=seq,usage=asdict(usage) if usage else None,
                            reference_nusd=amount,echo=echo,reason=code)
            raise Stop(code)
        self.writer.add('cost',seq=seq,usage=asdict(usage),amount=amount,echo=echo,
                        identity=digest([reply.request_id,data['id']]))
        self.where('structure','output',data.get('output'))
        if echo['evaluation_faults']:
            raise Stop(echo['evaluation_faults'][0])
        self.writer.add('structure',seq=seq,accepted=True)
        return data,item


def reconcile(book):
    check(type(book) is Sample,'LANE')
    result = base._replay(book)
    rows = book.rows(book.authority())
    check(result['tip']==digest(rows),'AUDIT_CHANGED')
    for i,row in enumerate(rows):
        if row['kind']=='reserve' and row['turn']==1:
            check(row['binding']==p.check_files()['request']['first'],'AUDIT_MATRIX')
        if row['kind'] in ('cost','reference'):
            echo = row['echo']
            check(echo['rule']==p.RULE and echo['seq']==row['seq'],'AUDIT_ECHO')
            if row['kind']=='reference':
                check(echo['billing_faults'][0]==row['reason'],'AUDIT_REFERENCE')
            else:
                check(not echo['billing_faults'] and not echo['issues'] and echo['choice_match']
                      and echo['hosted']=='ZERO','AUDIT_BILLING')
                if echo['evaluation_faults']:
                    check(i+1==len(rows) or rows[i+1]['kind']=='hold','AUDIT_ASSESSMENT')
    return dict(result,version='B3.11',ranking='HOLD',s4='HOLD',previous_unresolved_nusd=p.PENDING,
                combined_unresolved=p.PENDING+result['unresolved_nusd'],previous_settled_nusd=6682000)


def run(book,confirm,memory=None):
    check(type(book) is Sample,'LANE')
    book.permission()
    return base._drive(book,confirm,memory,Session,(p.SOL,),reconcile)
