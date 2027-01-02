"""P1 comparison only. Dispatch and render the unmodified call and dispatcher result."""
import re

from ai_chem_agent import Stop, adapter, check, smoke_wire as wire
from ai_chem_agent.account import pin
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_input.config import loads
from ai_chem_input.early_integration import contracts, drafts, protocol
from s316_matrix import remember
import s322_plan as old
from s322_plan import PROMPT, NAMES, SCOPE, ESTIMATE, arguments, tools, template, final

RULE = (' 첫 목록은 subject_ref=null, cursor=null, limit=10입니다. 시간은 초, 저장량은 바이트입니다.'
        ' 옵션 미지정은 []입니다. REVIEW에는 같은 subject_ref를 쓰고 template_ref, method_ref, spin_ref,'
        ' walltime_s, storage_bytes는 null입니다. 검토 의존성은 VALIDATED입니다.'
        ' node_id는 이 계획 안에서 고유한 n1~n99 중 선택하고 간선 양 끝은 그 ID를 정확히 참조하세요.'
        ' 노드 배열은 요청 순서를 지키며 간선 배열 순서는 무관합니다.')
ROLES = ('FM','AFM1','REVIEW')
LABELS = ('n1','n2','n3')
MAX_DIFF = 8


class Question(old.Question):
    def current(self):
        body = loads(wire.Question.current(self).create)
        clause = '노드 이름은 n1부터 순서대로 사용하세요. '
        check(body['input'][0]==dict(role='user',content=PROMPT)
              and body['instructions'].count(clause)==1,'P1_INPUT')
        body['instructions'] = body['instructions'].replace(clause,'')+RULE
        return wire.Candidate(wire.wire(body),wire.wire({k:body[k] for k in wire.COUNT_FIELDS}))

    def accept(self,data,item):
        if item['type']!='message':
            return super().accept(data,item)
        # The shared P1 tail assumes lexical node order. Keep the original
        # conversation, renderer and grader, then check spins in submitted order.
        c = self.conv
        check(len(c.waiting[1])==3,'TOOL_CHOICE')
        answer = c.accept(data)
        _,rows = c.view()
        wire.grade(self.case,rows,answer,wire.render(rows,answer))
        catalog,plan,view = rows
        submitted = contracts.arguments(plan[1],plan[2])
        check(comparison(2,catalog[3]['data'],submitted)==arguments(2,catalog[3]['data']),'PLAN')
        verify_results(submitted,plan[3],view[3])
        return True


def verify_results(args,proposal,preview=None):
    normalized,_,_,layers = drafts.normalize(args)
    for record in [proposal] if preview is None else [proposal,preview]:
        check(record['status']=='DRAFT_ONLY' and record['data']['registered'] is False
              and record['data']['estimate']==ESTIMATE,'STATIC_SCOPE')
    check(all(proposal['data'][k]==v for k,v in normalized.items()),'DRAFT')
    if preview is not None:
        view = preview['data']
        states = {n['node_id']:s for n,s in zip(args['nodes'],SCOPE['states'])}
        check(view['draft_ref']==proposal['data']['draft_ref'] and view['mode']=='STATIC_DRAFT'
              and view['selected_request_id'] is None and view['ranked_candidates']==[]
              and view['layers']==layers and len(view['checks'])==3
              and {x['node_id']:x['state'] for x in view['checks']}==states,'PREVIEW')


def receipt(q,turn,args,prior,seen,context):
    if turn==1:
        return old.receipt(q,turn,args,prior,seen,context)
    event = q.audit.events[-1]
    result = q.conv.view()[1][-1][3]
    name = NAMES[turn-1]
    contracts.success(name,result)
    check(len(q.audit.events)==turn==event['sequence'] and result['tool']==name==event['tool']
          and result['source']=='SYNTHETIC' and result['guards']==contracts.guards()
          and event['result_digest']==digest(result) and event['arguments_digest']==digest(args)
          and event['snapshot_ref']==result['snapshot_ref'] and event['cost']==0,'TOOL_RECEIPT')
    scope = [event['session_ref'],event['snapshot_ref'],event['policy_ref']]
    check(result['policy_ref']==scope[2] and scope==context['scope'] and len(result['evidence'])==1,'TOOL_SCOPE')
    ev = result['evidence'][0]
    check(ev['kind']=='PLAN' and event['evidence_refs']==[ev['ref']],'EVIDENCE')
    if turn==2:
        verify_results(args,result)
        remember(seen,ev['ref'],result['data']['draft_ref'])
        context.update(evidence=ev['ref'],args=args,proposal=result)
    else:
        check(ev['ref']==context['evidence'] and args['draft_ref']==prior['draft_ref'],'EVIDENCE')
        verify_results(context['args'],context['proposal'],result)
    return result


MISSING = object()
TYPES = ('str','int','bool','NoneType','list','dict','float','Decimal','missing','unknown')
KINDS = ('TYPE','VALUE','LENGTH','EXTRA','MISSING','LABEL','DUPLICATE','UNKNOWN_NODE','INVALID')
ENUMS = (*old.SAFE_ENUMS,*ROLES)


def describe(x):
    kind = 'missing' if x is MISSING else type(x).__name__
    return [kind if kind in TYPES else 'unknown',x if type(x) is str and x in ENUMS else None]


def change(path,kind,want,got,count=1):
    if path.endswith(('.parent','.child')):
        want = ROLES[LABELS.index(want)] if want in LABELS else want
        got = ROLES[LABELS.index(got)] if got in LABELS else got
    return dict(path=path,kind=kind,expected=describe(want),observed=describe(got),count=count)


def differences(want,got,path='arguments'):
    if got is MISSING or type(want)!=type(got):
        yield change(path,'MISSING' if got is MISSING else 'TYPE',want,got)
    elif type(want) is dict:
        extra = len(got.keys()-want.keys())
        if extra:
            yield change(path,'EXTRA',want,got,extra)
        for key,value in want.items():
            yield from differences(value,got.get(key,MISSING),path+'.'+key)
    elif type(want) is list:
        if len(want)!=len(got):
            yield change(path,'LENGTH',want,got,abs(len(want)-len(got)))
        for i,(a,b) in enumerate(zip(want,got)):
            yield from differences(a,b,path+'[%d]'%i)
    elif want!=got:
        yield change(path,'VALUE',want,got)


def project(actual,changes):
    """Translate by position on a copy, even for decomposing a rejected schema."""
    if type(actual) is not dict or type(actual.get('nodes')) is not list:
        return actual,0
    nodes,edges = actual['nodes'],actual.get('edges')
    result = dict(actual,nodes=list(nodes))
    roles = {}
    renamed = 0
    for i,node in enumerate(nodes[:3]):
        if type(node) is not dict or 'node_id' not in node:
            continue
        value = node['node_id']
        if type(value) is not str or not re.fullmatch('n[1-9][0-9]?',value):
            kind = 'LABEL'
        elif value in roles:
            kind = 'DUPLICATE'
        else:
            roles[value] = LABELS[i]
            renamed += int(value!=LABELS[i])
            kind = None
        if kind:
            changes.append(change('arguments.nodes[%d].node_id'%i,kind,LABELS[i],value))
        result['nodes'][i] = dict(node,node_id=LABELS[i])
    if type(edges) is list and len(edges)==2 and all(type(e) is dict for e in edges):
        translated = []
        for i,e in enumerate(edges):
            row = dict(e)
            for key in ('parent','child'):
                if key in e:
                    v = e[key]
                    row[key] = roles.get(v) if type(v) is str else None
                    if row[key] is None:
                        changes.append(change('arguments.edges[%d].%s'%(i,key),'UNKNOWN_NODE','',v))
            translated.append(row)
        result['edges'] = sorted(translated,key=lambda e:e.get('parent') or '')
    return result,renamed


def diagnostic(turn,code,changes=(),renamed=0):
    return dict(stage='evaluation',turn=turn,tool=(*NAMES,'PLAN')[turn-1],code=code,
                total=sum(c['count'] for c in changes),changes=list(changes[:MAX_DIFF]),
                truncated=len(changes)>MAX_DIFF,renamed=renamed)


class Difference(Stop):
    def __init__(self,record):
        self.record = record
        super().__init__(record['code'])


def comparison(turn,prior,actual,schema=False):
    expected = arguments(turn,prior)
    changes = []
    view,renamed = project(actual,changes) if turn==2 else (actual,0)
    changes.extend(differences(expected,view))
    if schema or changes:
        if schema:
            code = 'ARGUMENT_SCHEMA'
        elif len(changes)==1 and turn==1 and changes[0]['path']=='arguments.limit' and integer(actual['limit'],1,25):
            code = 'PAGE_LIMIT'
        else:
            code = 'PLAN_DIFFERENCES' if turn==2 else 'ARGUMENT_VALUE'
        raise Difference(diagnostic(turn,code,changes,renamed))
    return view


def inspect(data,turn,prior):
    item = adapter.normalize(data)
    check(all(x['type']=='reasoning' for x in data['output'][:-1]),'OUTPUT_POSITION')
    if turn==4:
        check(item['type']=='message','ANSWER_ONLY')
        return item
    check(item['type']=='function_call' and item==data['output'][-1] and item['name']==NAMES[turn-1],'TOOL_ORDER')
    raw = item['arguments']
    check(type(raw) is str,'ARGUMENT_STRING')
    try:
        actual = contracts.arguments(item['name'],raw)
    except contracts.InputError:
        # Descriptive parse only, never accepted as a tool input.
        try:
            if len(raw.encode())<=contracts.LIMIT:
                comparison(turn,prior,loads(raw),schema=True)
        except (ValueError,TypeError,RecursionError,OverflowError,contracts.InputError):
            pass
        raise Difference(diagnostic(turn,'ARGUMENT_SCHEMA',[change('arguments','INVALID',{},raw)])) from None
    comparison(turn,prior,actual)
    return item


def binding(turn,prior,item):
    args = contracts.arguments(item['name'],item['arguments'])
    view = comparison(turn,prior,args)
    proof = dict(source=digest(args),comparison=digest(view),call=digest(item['call_id']))
    if turn==2:
        labels = [n['node_id'] for n in args['nodes']]
        proof.update(roles={role:digest(label) for role,label in zip(ROLES,labels)},
                     parents=[ROLES[labels.index(e['parent'])] for e in args['edges']],
                     child='REVIEW',requires='VALIDATED')
    return args,proof


def verify_binding(turn,proof):
    keys = {'source','comparison','call'}
    check(type(proof) is dict and all(pin(proof.get(k)) for k in keys),'ARGUMENT_BINDING')
    if turn==2:
        check({'roles','parents','child','requires'}<=set(proof),'ROLE_BINDING')
        keys.update(('roles','parents','child','requires'))
        values = proof['roles']
        check(type(values) is dict and set(values)==set(ROLES) and len(set(values.values()))==3
              and set(values.values())<={digest('n'+str(i)) for i in range(1,100)}
              and sorted(proof['parents'])==['AFM1','FM'] and len(proof['parents'])==2
              and proof['child']=='REVIEW' and proof['requires']=='VALIDATED','ROLE_BINDING')
    else:
        check(proof['source']==proof['comparison'],'ARGUMENT_BINDING')
    check(set(proof)==keys,'ARGUMENT_BINDING')


def verify_diagnostic(d,turn):
    paths = ('',r'arguments(?:[.](?:subject_ref|cursor|limit))?',
             r'arguments(?:[.](?:nodes(?:\[[012]\](?:[.](?:node_id|subject_ref|stage|template_ref|method_ref|'
             r'spin_ref|options|walltime_s|storage_bytes))?)?|edges(?:\[[01]\](?:[.](?:parent|child|requires))?)?))?',
             r'arguments(?:[.]draft_ref)?','arguments')
    check(type(d) is dict and d.keys()==diagnostic(turn,'UNKNOWN').keys() and integer(d['turn'],turn,turn)
          and d['stage']=='evaluation' and d['tool']==(*NAMES,'PLAN')[turn-1]
          and d['code'] in ('UNKNOWN','ARGUMENT_SCHEMA','ARGUMENT_VALUE','PLAN_DIFFERENCES','PAGE_LIMIT')
          and integer(d['renamed'],0,3) and type(d['changes']) is list and len(d['changes'])<=MAX_DIFF,'DIAGNOSTIC')
    for c in d['changes']:
        check(type(c) is dict and set(c)=={'path','kind','count','expected','observed'} and re.fullmatch(paths[turn],c['path'])
              and c['kind'] in KINDS and integer(c['count'],1,contracts.LIMIT),'DIAGNOSTIC')
        for k in ('expected','observed'):
            check(type(c[k]) is list and len(c[k])==2,'DIAGNOSTIC')
            t,v = c[k]
            check(t in TYPES and (v is None or (t=='str' and v in ENUMS)),'DIAGNOSTIC')
    shown = sum(c['count'] for c in d['changes'])
    check(integer(d['total'],shown,contracts.LIMIT*2) and d['truncated'] is (d['total']>shown)
          and (not d['truncated'] or len(d['changes'])==MAX_DIFF),'DIAGNOSTIC')
    if d['code']=='PAGE_LIMIT':
        check(turn==1 and d==diagnostic(1,'PAGE_LIMIT',[change('arguments.limit','VALUE',10,1)]),'DIAGNOSTIC')
