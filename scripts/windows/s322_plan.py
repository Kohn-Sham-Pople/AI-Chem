"""S5 P1 wire and local checks. No material outside the isolated synthetic question."""
import re
from ai_chem_agent import Stop, adapter, check, smoke_wire as wire
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_input.config import loads
from ai_chem_input.early_integration import contracts, protocol
from ai_chem_input.provenance import canonical, sha256
from s316_matrix import remember
from s321_policy import MODELS, OUTPUT

PROMPT = '두 스핀 계획을 정적으로 미리 보여 주세요.'
RULE = (' 첫 목록은 subject_ref=null, cursor=null, limit=10입니다.'
        ' 옵션 미지정은 []입니다. REVIEW에는 같은 subject_ref를 쓰고 template_ref, method_ref, spin_ref,'
        ' walltime_s, storage_bytes는 null입니다. 검토 의존성은 계산 순으로 VALIDATED를 사용하세요.')
NAMES = ('list_templates','propose_calculation','preview_workflow')
ESTIMATE = dict(jobs=2,slot_seconds=230400,storage_bytes=None)
SCOPE = dict(status='DRAFT_ONLY',mode='STATIC_DRAFT',estimate=ESTIMATE,spins=['FM','AFM1'],
             walltime_s=[3600,3600],states=['WAIT_INPUT','WAIT_INPUT','WAIT_PARENT'],
             registered=False,selected_request_id=None,ranked_candidates=[])


class Question(wire.Question):
    def __init__(self,model):
        check(model in MODELS and wire.STAGES['S5']==('P1',),'P1_ONLY')
        super().__init__('S5','P1',model,OUTPUT)
        check(self.case['tools']==NAMES,'P1_ORDER')

    def current(self):
        body = loads(super().current().create)
        check(body['input'][0]==dict(role='user',content=PROMPT),'P1_INPUT')
        body['instructions'] += RULE
        return wire.Candidate(wire.wire(body),wire.wire({k:body[k] for k in wire.COUNT_FIELDS}))


def template(raw,aliases):
    # Only fixture IDs. Actual requests are compared byte for byte with their own count.
    def replace(match):
        suffix = aliases.setdefault(match[1],('%032d'%(len(aliases)+1)).encode())
        return match[0][:-32]+suffix
    return sha256(re.sub(rb'(?:rs_|item_|SYNTHETIC_|provider_|snap_|policy_|ev_|draft_|sp_|s_|t_|m_|v_)([a-f0-9]{32})',
                         replace,raw))


def tools(turn):
    check(integer(turn,1,4),'TURN')
    return contracts.wire_tools(NAMES[turn-1:turn])


def proposal(row):
    nodes = [dict(node_id='n'+str(i),subject_ref=row['subject_ref'],stage='STATIC',
                  template_ref=row['template_ref'],method_ref=row['method_refs'][0],
                  spin_ref=spin,options=[],walltime_s=3600,storage_bytes=None)
             for i,spin in enumerate(row['spin_refs'],1)]
    nodes.append(dict(node_id='n3',subject_ref=row['subject_ref'],stage='REVIEW',options=[],
                      template_ref=None,method_ref=None,spin_ref=None,walltime_s=None,storage_bytes=None))
    return dict(nodes=nodes,edges=[dict(parent=x,child='n3',requires='VALIDATED') for x in ('n1','n2')])


def arguments(turn,prior):
    if turn==1:
        return dict(subject_ref=None,cursor=None,limit=10)
    if turn==2:
        return proposal(prior['items'][0])
    return dict(draft_ref=prior['draft_ref'])


def receipt(q,turn,args,prior,seen,context):
    event = q.audit.events[-1]
    result = q.conv.view()[1][-1][3]
    name = NAMES[turn-1]
    contracts.success(name,result)
    check(len(q.audit.events)==turn==event['sequence'] and result['tool']==name==event['tool']
          and result['source']=='SYNTHETIC' and result['guards']==contracts.guards()
          and event['result_digest']==digest(result) and event['arguments_digest']==digest(args)
          and event['snapshot_ref']==result['snapshot_ref'] and event['cost']==0,'TOOL_RECEIPT')
    scope = [event['session_ref'],event['snapshot_ref'],event['policy_ref']]
    check(result['policy_ref']==scope[2] and len(result['evidence'])==1,'TOOL_SCOPE')
    ev = result['evidence'][0]
    check(ev['kind']=='PLAN' and event['evidence_refs']==[ev['ref']],'EVIDENCE')
    d = result['data']
    if turn==1:
        check(result['status']=='OK' and d['complete'] is True and d['next_cursor'] is None
              and len(d['items'])==1,'CATALOG')
        row, = d['items']
        check(row['evidence_ref']==ev['ref'] and len(row['method_refs'])==1 and
              len(row['spin_refs'])==2 and row['allowed_options']==[] and row['stages']==['STATIC'],'CATALOG')
        remember(seen,*scope,ev['ref'],row['template_ref'],row['revision_ref'],row['subject_ref'],
                 *row['method_refs'],*row['spin_refs'])
        context['scope'] = scope
    else:
        check(scope==context['scope'] and result['status']=='DRAFT_ONLY' and d['registered'] is False
              and d['estimate']==ESTIMATE,'STATIC_SCOPE')
        if turn==2:
            check(d['nodes']==args['nodes'] and d['edges']==args['edges'],'DRAFT')
            remember(seen,ev['ref'],d['draft_ref'])
            context['evidence'] = ev['ref']
        else:
            check(ev['ref']==context['evidence'] and d['draft_ref']==prior['draft_ref']==args['draft_ref']
                  and d['mode']=='STATIC_DRAFT' and d['selected_request_id'] is None
                  and d['ranked_candidates']==[] and d['layers']==[['n1','n2'],['n3']]
                  and [i['node_id'] for i in d['checks']]==['n1','n2','n3']
                  and [i['state'] for i in d['checks']]==SCOPE['states'],'PREVIEW')
    return result


SAFE_ENUMS = ('STATIC','REVIEW','VALIDATED','CHGCAR','WAVECAR','PLAN','STATUS','REFUSE','CLARIFY')


def verify_diagnostic(diag,turn):
    # Reconstruct the permitted field paths, without using untrusted keys.
    paths = ('arguments',r'arguments[.](?:subject_ref|cursor|limit)',
             r'arguments[.](?:nodes|edges|nodes\[[012]\][.](?:node_id|subject_ref|stage|template_ref|method_ref|'
             r'spin_ref|options|walltime_s|storage_bytes)|edges\[[01]\][.](?:parent|child|requires))',
             r'arguments[.]draft_ref')
    check(turn in (1,2,3) and type(diag) is dict and set(diag)=={'code','path','expected','observed'}
          and diag['code'] in ('COMPOUND','PAGE_LIMIT','ARGUMENT_VALUE','ARGUMENT_SCHEMA')
          and (diag['path']=='arguments' or re.fullmatch(paths[turn],diag['path'])),'DIAGNOSTIC')
    for name in ('expected','observed'):
        attr = diag[name]
        check(type(attr) is list and len(attr)==2 and attr[0] in ('str','int','NoneType','list','dict')
              and (attr[1] is None or (attr[0]=='str' and attr[1] in SAFE_ENUMS)),'DIAGNOSTIC')


class Difference(Stop):
    def __init__(self,code,path,actual,expected=None):
        # No server-supplied paths, identifiers, numbers or strings in the journal.
        def describe(x):
            return [type(x).__name__,x if type(x) is str and x in SAFE_ENUMS else None]
        self.record = dict(code=code,path=path,expected=describe(expected),observed=describe(actual))
        super().__init__(code)


def differences(want,got,path):
    if type(want)!=type(got):
        yield path,want,got
    elif type(want) is dict and want.keys()==got.keys():
        for k in want:
            yield from differences(want[k],got[k],path+'.'+k)
    elif type(want) is list and len(want)==len(got):
        for i,(a,b) in enumerate(zip(want,got)):
            yield from differences(a,b,path+'[%d]'%i)
    elif want!=got:
        yield path,want,got


def inspect(data,turn,prior):
    output = data['output']
    item = adapter.normalize(data)
    if any(x['type']!='reasoning' for x in output[:-1]):
        raise Stop('OUTPUT_POSITION')
    if turn==4:
        check(item['type']=='message','ANSWER_ONLY')
        return item
    check(item['type']=='function_call' and item==output[-1] and item['name']==NAMES[turn-1],'TOOL_ORDER')
    check(type(item['arguments']) is str,'ARGUMENT_STRING')
    expected = arguments(turn,prior)
    try:
        actual = contracts.arguments(item['name'],item['arguments'])
    except (contracts.InputError,ValueError,TypeError,RecursionError,OverflowError):
        raise Difference('ARGUMENT_SCHEMA','arguments',item['arguments'],expected) from None
    delta = list(differences(expected,actual,'arguments'))
    if len(delta)>1:
        raise Difference('COMPOUND','arguments',actual,expected)
    if delta:
        path,want,got = delta[0]
        code = 'PAGE_LIMIT' if turn==1 and path=='arguments.limit' and integer(got,1,25) else 'ARGUMENT_VALUE'
        raise Difference(code,path,got,want)
    return item


def final(q,item):
    try:
        value = protocol.answer(item,q.conv.waiting[1])
    except protocol.Block as error:
        raise Stop(error.reason) from None
    last = q.conv.waiting[1][-1][3]
    check(value['answer_kind']=='PLAN' and value['question_code'] is None
          and value['draft_ref']==last['data']['draft_ref']
          and value['evidence_refs']==[last['evidence'][0]['ref']],'FINAL_CITATION')
    return dict(kind='PLAN',evidence=digest(value['evidence_refs'][0]),draft=digest(value['draft_ref']),scope=SCOPE)
