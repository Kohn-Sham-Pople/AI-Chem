"""Bounded diagnostic vocabulary. Neither argument text nor identifiers enter a finding."""
import json
from math import isfinite

from ai_chem_agent import Stop, adapter, check
from ai_chem_input.early_integration import contracts
from ai_chem_input.provenance import canonical
from s316_matrix import expected

VERSION = 'S4-PAGE-1'
SAFE = ('LIMIT_VALUE','VIEW_VALUE','WINDOW_VALUE')
KINDS = ('message','function_call','reasoning','other')
ENUM = ('list_calculations','get_job_status','inspect_results','CALCULATIONS','OBSERVED_JOBS',
        'SNAPSHOT','ENDED_YESTERDAY','SUMMARY',*KINDS)
CODES = set('''OUTPUT_LENGTH ITEM_TYPE CALL_COUNT OUTPUT_POSITION EXTRA_OUTPUT FUNCTION_NAME
ARGUMENT_STRING REPLY_INCOMPLETE REPLY_REFUSAL REPLY_REASONING REPLY_ANSWER_SCHEMA REPLY_STRUCTURE
DUPLICATE_KEY NONFINITE ARGUMENT_SIZE ARGUMENT_JSON ARGUMENT_OBJECT MISSING_KEY EXTRA_KEY'''.split())
CODES.update(k+'_'+suffix for k in ('LIMIT','VIEW','WINDOW','CURSOR','RECORD_REF','METRIC_GROUP')
             for suffix in ('VALUE','TYPE'))
ABSENT = object()


def describe(value):
    kind = {int:'integer',float:'number',str:'string',dict:'object',list:'array',
            bool:'boolean',type(None):'null'}.get(type(value),'absent')
    public = ((kind=='integer' and 1<=value<=25) or (kind=='string' and value in ENUM))
    return [kind,value if public else None]


class Difference(Stop):
    def __init__(self,record):
        self.record = record
        super().__init__(record['code'])


def inspect(data,model,case,turn,record):
    output = data.get('output')
    items = output if type(output) is list else []
    order = [i.get('type') if type(i) is dict and i.get('type') in KINDS else 'other'
             for i in items]
    calls = order.count('function_call')

    def fail(code,path,want=ABSENT,actual=ABSENT,safe=False):
        raise Difference(dict(version=VERSION,model=model,case=case,turn=turn,
                              stage='tool' if turn<3 else 'grade',code=code,path=path,
                              expected=describe(want),observed=describe(actual),calls=calls,
                              order=order[:16],comparison='WRONG' if safe else 'BLOCK'))

    if not 1<=len(order)<=16:
        fail('OUTPUT_LENGTH','output',[],output)
    if 'other' in order:
        fail('ITEM_TYPE','output.type','function_call' if turn<3 else 'message','other')
    if calls>1 or (turn==3 and calls):
        fail('CALL_COUNT','output',int(turn<3),calls)
    wanted = 'function_call' if turn<3 else 'message'
    if wanted in order and order[-1]!=wanted:
        fail('OUTPUT_POSITION','output.last',wanted,order[-1])
    if order[-1]!=wanted:
        fail('ITEM_TYPE','output.type',wanted,order[-1])
    if any(k!='reasoning' for k in order[:-1]):
        fail('EXTRA_OUTPUT','output')
    if turn<3:
        tool,args = expected(case,turn,record)
        if items[-1].get('name')!=tool:
            fail('FUNCTION_NAME','name',tool,items[-1].get('name',ABSENT))
        raw = items[-1].get('arguments',ABSENT)
        if type(raw) is not str:
            fail('ARGUMENT_STRING','arguments','',raw)
    try:
        item = adapter.normalize(data)
    except Stop as exc:
        fail('REPLY_'+str(exc) if str(exc) in ('INCOMPLETE','REFUSAL','REASONING','ANSWER_SCHEMA')
             else 'REPLY_STRUCTURE','output')
    if turn==3:
        return item

    def unique(pairs):
        if len(pairs)!=len(dict(pairs)):
            fail('DUPLICATE_KEY','arguments')
        return dict(pairs)

    def number(token):
        value = float(token)
        if not isfinite(value):
            fail('NONFINITE','arguments')
        return value

    try:
        if len(raw.encode())>contracts.LIMIT:
            fail('ARGUMENT_SIZE','arguments')
        supplied = json.loads(raw,object_pairs_hook=unique,parse_constant=number,parse_float=number)
    except (ValueError,RecursionError,OverflowError):
        fail('ARGUMENT_JSON','arguments')
    if type(supplied) is not dict:
        fail('ARGUMENT_OBJECT','arguments',{},supplied)
    for key,value in args.items():
        if key not in supplied:
            fail('MISSING_KEY',key,value)
    if supplied.keys()!=args.keys():
        fail('EXTRA_KEY','arguments')
    wrong = []
    schema = contracts.wire_tools([tool])[0]['parameters']['properties']
    for key,value in args.items():
        seen = supplied[key]
        if type(seen)!=type(value):
            fail(key.upper()+'_TYPE',key,value,seen)
        if seen!=value or (key=='record_ref' and record is None):
            valid = ((key=='limit' and 1<=seen<=25) or
                     (key in ('view','window') and seen in schema[key]['enum']))
            if not valid:
                fail(key.upper()+'_VALUE',key,value,seen)
            wrong.append((key,value,seen))
    if wrong:
        key,value,seen = wrong[0]
        fail(key.upper()+'_VALUE',key,value,seen,True)
    check(canonical(supplied)==canonical(args),'ARGUMENTS_CHANGED')
    return item


def verify(row,model,case,turn):
    check(set(row)==set('version model case turn stage code path expected observed calls order comparison'.split())
          and (row['version'],row['model'],row['case'],row['turn'])==(VERSION,model,case,turn)
          and row['stage']==('tool' if turn<3 else 'grade')
          and row['path'] in ('output','output.last','output.type','name','arguments','limit','cursor',
                              'view','window','record_ref','metric_group')
          and type(row['calls']) is int and row['calls']>=0 and type(row['order']) is list
          and len(row['order'])<=16 and all(k in KINDS for k in row['order'])
          and row['code'] in CODES and row['comparison'] in ('BLOCK','WRONG'),'DIAGNOSTIC')
    for name in ('expected','observed'):
        kind,value = row[name]
        check(kind in ('integer','number','string','object','array','boolean','null','absent') and
              (value is None or describe(value)==row[name]),'DIAGNOSTIC')
    if row['comparison']=='WRONG':
        key = row['path']
        want = expected(case,1,None)[1].get(key)
        actual = row['observed'][1]
        check(turn==1 and row['calls']==1 and row['order'][-1]=='function_call'
              and all(k=='reasoning' for k in row['order'][:-1]) and row['code'] in SAFE
              and row['code']==key.upper()+'_VALUE' and row['expected']==describe(want)
              and actual!=want and (type(actual) is int and key=='limit' or
              key in ('view','window') and actual in ('CALCULATIONS' if key=='view' else 'ENDED_YESTERDAY',)),
              'DIAGNOSTIC')
