"""One closed S4 pass. No credentials, command transport or operational grants."""
from dataclasses import asdict
import re
from time import monotonic

from ai_chem_agent import adapter, boundary_check, check, compatibility, grading, profiles
from ai_chem_agent import smoke_policy as rules, smoke_wire as wire
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import sha256

MODELS = profiles.MODELS
CASES = ('S2','R1')
OPTIONS = {'ALL':MODELS,'SOL_ASTRA':MODELS[2:],'SOL':MODELS[2:3],'ASTRA':MODELS[3:]}
# Replica's synthetic counts grow with history. 8192 is the old smoke input ceiling.
COUNTS = (2048,2560,3072)
OUTPUT = 1024


def remember(seen,*values):
    for value in values:
        check(value and value not in seen,'CROSS_SESSION_ID')
        seen.add(value)


def template(raw,aliases):
    # Only the synthetic, session-issued random parts vary. Preserve the wire order,
    # prefixes and equality relationships. The actual, unedited pair is checked separately.
    def replace(match):
        key = match[1]
        return match[0][:-32]+aliases.setdefault(key,('%032d'%(len(aliases)+1)).encode())
    return sha256(re.sub(rb'(?:rs_|item_|SYNTHETIC_|provider_|snap_|policy_|ev_|r_)([a-f0-9]{32})',
                         replace,raw))


def expected(key,turn,record):
    if turn==1:
        return 'list_calculations',dict(view='OBSERVED_JOBS',window='SNAPSHOT',cursor=None,limit=10)
    if key=='S2':
        return 'get_job_status',dict(record_ref=record)
    return 'inspect_results',dict(record_ref=record,metric_group='SUMMARY')


def scope(key,data):
    if key=='S2':
        check(data['scope']=='ACCOUNTING_ONLY' and data['identity_verified'] is False
              and data['scheduler']=='TERMINAL' and data['execution']=='UNKNOWN'
              and data['scientific_gate']=='UNKNOWN','CURRENT_SCOPE')
    else:
        check(key=='R1' and data['scope']=='HISTORICAL_SUMMARY' and data['execution']=='PASS'
              and data['collector']=='HELD' and data['scientific_gate']=='PENDING'
              and data['metrics']==[],'HISTORY_SCOPE')
    return {k:data[k] for k in ('scope','execution','collector','scientific_gate')+(
        ('scheduler','identity_verified') if key=='S2' else ())}


def session(model,key,seen):
    check(model in MODELS and key in CASES,'S4_ONLY')
    question = wire.Question('S4',key,model,OUTPUT)
    peer = wire.Replica()
    peer.begin(key)
    tariff = rules.tariff(model,0,True)
    # OfflineTransport is a sizing fixture. It has no endpoint or caller-supplied approval.
    fixture = rules.fixture_grant({},0)
    aliases,rows = {},[]
    record = evidence = None
    start = monotonic()

    def exchange(path,body):
        remaining = 90-(monotonic()-start)
        check(remaining>0,'TIMEOUT')
        at = monotonic()
        reply = peer.send(path,body,min(30,remaining),lambda:False)
        check(monotonic()-at<=min(30,remaining),'TIMEOUT')
        remember(seen,reply.request_id)
        return reply

    try:
        for turn,tokens in enumerate(COUNTS,1):
            pair = question.build()
            binding = pair.binding
            request = loads(pair.create)
            check(request['model']==model and len(request['input'])==1+3*(turn-1)
                  and request['max_output_tokens']==OUTPUT,'SESSION_PREFIX')
            count = exchange(wire.COUNT,pair.count)
            receipt = wire.count_receipt(pair,count,model,tariff)
            bound = wire.generation_bound(pair,receipt,fixture,tariff,True)
            check(receipt['verified_input_tokens']==tokens and question.current()==pair,
                  'COUNT_CHANGED')
            reply = exchange(wire.PATH,pair.create)
            data = adapter.envelope(reply,model)
            compatibility.generation_terms(data)
            usage = profiles.Usage.parse(data.get('usage'))
            check(usage.inputs==tokens and usage.outputs<=OUTPUT and not usage.write12
                  and usage.cost(model)<=bound['maximum'],'USAGE_LIMIT')
            check(data.get('tools',request['tools'])==request['tools'] and
                  data.get('tool_choice',request['tool_choice'])==request['tool_choice'],'TOOL_ECHO')
            item = adapter.normalize(data)
            remember(seen,data['id'],*(x['id'] for x in data['output']))
            row = dict(model=model,case=key,turn=turn,count_bytes=len(pair.count),
                       create_bytes=len(pair.create),tokens=tokens,output_limit=OUTPUT,
                       reserved_nusd=bound['maximum'],usage=asdict(usage),usage_nusd=usage.cost(model),
                       count_template=template(pair.count,aliases),create_template=template(pair.create,aliases))
            if turn==1:
                row['first'] = binding
            if turn<3:
                tool,args = expected(key,turn,record)
                check(item['type']=='function_call' and item['name']==tool
                      and loads(item['arguments'])==args,'TOOL_ARGUMENTS')
                remember(seen,item['call_id'])
                check(question.accept(data,item) is False,'EARLY_ANSWER')
                event = question.audit.events[-1]
                result = question.conv.view()[1][-1][3]
                check(len(question.audit.events)==turn and event['tool']==result['tool']==tool
                      and result['source']=='SYNTHETIC' and event['sequence']==turn
                      and event['result_digest']==digest(result) and not any(result['guards'].values())
                      and result['snapshot_ref']==event['snapshot_ref'],'TOOL_RECEIPT')
                if turn==1:
                    first, = result['data']['items']
                    record,evidence = first['record_ref'],first['evidence_ref']
                    remember(seen,record,evidence,event['session_ref'],event['snapshot_ref'])
                    session_id,snapshot = event['session_ref'],event['snapshot_ref']
                else:
                    check(event['session_ref']==session_id and event['snapshot_ref']==snapshot
                          and result['data']['record_ref']==record,'SESSION_CHANGED')
                    row['observations'] = scope(key,result['data'])
                check(event['evidence_refs']==[evidence]==[r['ref'] for r in result['evidence']],
                      'EVIDENCE_LINK')
                row.update(tool=tool,arguments=template(wire.wire(args),aliases),
                           source=result['source'],evidence_kind=result['evidence'][0]['kind'],
                           evidence_slot=model+'/'+key+'/1')
            else:
                check(item['type']=='message' and question.accept(data,item) is True,'NOT_GRADED')
                answer = loads(item['content'][0]['text'])
                check(answer['evidence_refs']==[evidence] and len(question.audit.events)==2
                      and peer.tape.count==3 and question.conv.done,'CITATION')
                row.update(tool=None,grade='FIXTURE_PASS',answer=answer['answer_kind'],
                           evidence_slot=model+'/'+key+'/1')
            rows.append(row)
        return rows
    finally:
        question.conv.close()


def rehearsal():
    check(rules.STAGES['S4']==CASES and rules.volumes('S4')==(6,6),'STAGES')
    with boundary_check.no_external_io():
        seen = set()
        rows = [row for model in MODELS for key in CASES for row in session(model,key,seen)]
    return dict(version='S4-MEMORY-1',stage='S4',scope='SYNTHETIC_ONLY',grader=grading.VERSION,
                rows=rows,real_calls=0,authority=False,token_measurement='NOT_MEASURED',
                alias_rule='first appearance of synthetic random parts within one session')
