"""One specified UTC week. Never edit, split on disk, or settle an export."""
import csv
from datetime import datetime, timezone
import io
import os
import re
import time

from ai_chem_agent import Stop, check, evidence, personal, reconciliation as base
from ai_chem_agent.profiles import MODELS, Usage
from ai_chem_input.provenance import sha256
import s310_exports

DAY = base.DAY
START = int(datetime(2026,12,26,tzinfo=timezone.utc).timestamp())
DAYS = tuple(range(START,START+7*DAY,DAY))
NAMES = ('completions_usage_2026-12-26_2027-01-01.csv','cost_2026-12-26_2027-01-01.csv')
LUNA,TERRA,SOL,ASTRA = MODELS


def paths(downloads,usage=None,cost=None):
    if usage is not None or cost is not None:
        return base.discover(downloads,usage,cost)
    return tuple(downloads/name for name in NAMES)


def encode(keys,rows):
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out,keys)
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode('utf-8')


def days(raw,keys):
    """Reuse all single-row UTC/format checks, with an independent group boundary."""
    check(0<len(raw)<=base.MAX_BYTES and b'\0' not in raw,'CSV_FORMAT')
    reader = csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
    header = next(reader,[])
    check(len(header)==len(keys) and set(header)==set(keys),'CSV_HEADER')
    result = {}
    for i,row in enumerate(reader):
        check(i<366 and len(row)==len(header),'CSV_ROW')
        r = dict(zip(header,row))
        check(re.fullmatch('[0-9]{10}',r['start_time']),'CSV_EPOCH')
        at = int(r['start_time'])
        # base.days validates dates and cells even for an empty-activity row.
        active = any(r[k] for k in keys[4:])
        try:
            base.days(encode(keys,[r]),keys,at)
        except Stop as exc:
            if active or str(exc)!='EMPTY_EVENT':
                raise
        check(at in DAYS,'WEEK_RANGE')
        if not active:
            check(not result.get(at),'EMPTY_WITH_ACTIVITY')
            check(at not in result,'DUPLICATE_EMPTY')
            result[at] = []
        else:
            check(at not in result or result[at],'EMPTY_WITH_ACTIVITY')
            result.setdefault(at,[]).append(r)
    check(sorted(result)==list(DAYS),'WEEK_GAP')
    return result


def tokens(row,prior):
    check(row['model'] in MODELS,'MODEL')
    check(row['batch']=='False','BATCH')
    check(row['service_tier']=='default','TIER')
    check(not row['api_source'],'USAGE_SOURCE')
    check(personal.parse('project',row['project_id'])==prior['target']['project'],'PROJECT')
    check(evidence.tracking(row['api_key_id'])==prior['tracking'],'KEY_SCOPE')
    base.identifier('user',row['user_id'])
    parts = {k:base.count(row[k]) for k in base.TOKENS}
    n = base.count(row['num_model_requests'])
    i,o = parts['input_tokens'],parts['output_tokens']
    check(n and i and o,'EMPTY_USAGE')
    check(not any(v for k,v in parts.items() if 'cache' in k and 'uncached' not in k),'CACHE')
    check(parts==dict(dict.fromkeys(base.TOKENS,0),input_tokens=i,input_text_tokens=i,
                      input_uncached_tokens=i,output_tokens=o,output_text_tokens=o),'TOKEN_BREAKDOWN')
    return n,i,o


def amount(row,usage,prior):
    check(personal.parse('organization',row['organization_id'])==prior['target']['organization'],
          'ORGANIZATION')
    for k in ('project_id','user_id','api_key_id'):
        check(not row[k] or row[k]==usage[k],'COST_ID_CONFLICT')
    check(row['amount_currency'].lower()=='usd','CURRENCY')
    check(not row['api_source'],'COST_SOURCE')
    check(not any(row[k] for k in ('line_item','quantity','quantity_unit')),'EXTRA_ITEM')
    check(row['organization_name'].strip() and not row['project_name'] and not row['user_email'],
          'COST_SCOPE')
    return base.money(row['amount_value'])


def compare(prior,usage,cost):
    u,c = days(usage,base.USAGE),days(cost,base.COST)
    by_day,fees,users = {},{},set()
    for at in DAYS:
        group = by_day[at] = {}
        for row in u[at]:
            triple = tokens(row,prior)
            users.add(row['user_id'])
            check(row['model'] not in group,'DUPLICATE_GROUP')
            group[row['model']] = triple
        check(len(c[at])<=1,'DUPLICATE_COST')
        check(bool(group)==bool(c[at]),'COST_ACTIVITY')
        if group:
            fees[at] = amount(c[at][0],u[at][0],prior)
    check(len(users)==1,'MIXED_USER')
    check([set(by_day[d]) for d in DAYS]==[set(),set(),{LUNA},{TERRA},{SOL,ASTRA},set(),{ASTRA}],
          'WEEK_ACTIVITY')
    # Sealed G4 counts and usage, not a split of a multi-model daily bill by ratio.
    old = prior['g4']
    for model,index in zip(MODELS,(2,3,4,4)):
        at = DAYS[index]
        n,i,o = by_day[at][model]
        check(old[model]['day']==at,'G4_DAY')
        if model!=SOL:
            check((n,i,o)==(1,old[model]['inputs'],old[model]['outputs']),'G4_USAGE')
    at = DAYS[4]
    requests,inputs,outputs = by_day[at][SOL]
    i = inputs-old[SOL]['inputs']
    o = outputs-old[SOL]['outputs']
    residual = fees[at]-old[ASTRA]['amount']-old[SOL]['amount']
    check(prior['s3']['attempt']//DAY*DAY==at,'SOL_DAY')
    check(i>0 and o>0 and residual>0,'NONPOSITIVE_RESIDUAL')
    check(requests==2 and i==prior['sol_count'] and o<=1024,'AMBIGUOUS_RESIDUAL')
    check(Usage(i,o).cost(SOL)==2000*i+10000*o==residual,'RESIDUAL_AMOUNT')
    check((i,o,residual)==(561,15,1272000),'RESIDUAL_SCOPE')
    event = prior['astra']
    check(DAYS[6]<=event['attempt']<=event['reply']<DAYS[6]+DAY,'ASTRA_DAY')
    # Every row for the event day. The global checks above and below remain mandatory.
    independent = s310_exports.compare(event,prior,encode(base.USAGE,u[DAYS[6]]),
                                        encode(base.COST,c[DAYS[6]]))
    check(independent['status']=='ARITHMETIC_ONLY' and independent['delta_nusd']==0,'ASTRA_DELTA')
    daily = []
    for at,group in by_day.items():
        value = sum(Usage(i,o).cost(m) for m,(_,i,o) in group.items())
        check(value==fees.get(at,0),'DAY_AMOUNT')
        daily.append(dict(utc=datetime.fromtimestamp(at,timezone.utc).date().isoformat(),
                          groups=group,amount=value,identifiers={
                              k:'MATCH' if c[at][0][k+'_id'] else 'UNKNOWN'
                              for k in ('project','api_key','user')} if group else {}))
    totals = [sum(v[j] for group in by_day.values() for v in group.values()) for j in range(3)]
    total = sum(fees.values())
    check(totals==[6,2505,310] and total==12572900,'WEEK_TOTAL')
    cases = {}
    for model,kind,observed,held in [(LUNA,'ARITHMETIC_ONLY',fees[DAYS[2]],2560000),
            (SOL,'RESIDUAL_INFERENCE',residual,20480000),
            (ASTRA,'ARITHMETIC_ONLY',fees[DAYS[6]],81920000)]:
        cases[model] = dict(basis=kind,reference=observed,held=held,hypothetical=held-observed,
                            missing=['INDEPENDENT_ATTRIBUTION','FINALITY','USER_DECISION'])
    reference = sum(v['reference'] for v in cases.values())
    check(reference+6682000==total,'DOUBLE_COUNT')
    return dict(status='ARITHMETIC_ONLY',daily=daily,requests=totals[0],inputs=totals[1],
                outputs=totals[2],cached=0,free_counts_from_journals=6,total_nusd=total,
                sol=dict(inputs=i,outputs=o,requests=1),astra=independent,cases=cases,
                reference=reference,hypothetical=104960000-reference,released=0,
                unresolved=104960000,exposure=111642000,settlement='NOT_PERFORMED')


def snapshot(pair):
    result = []
    for path in pair:
        check(path.is_absolute() and '..' not in path.parts,'LOCAL_PATH')
        if not os.path.lexists(path):
            result.append(None)
            continue
        raw = base.read(path)
        stat = path.lstat()
        result.append((stat.st_dev,stat.st_ino,stat.st_mtime_ns,sha256(raw),raw))
    return result


def inspect(pair,prior):
    """Missing or invalid CSV cannot grant a capability or suppress the journal audit."""
    empty = dict(status='HOLD',settlement='NOT_PERFORMED',released=0)
    before = None
    try:
        before = snapshot(pair)
        if None in before:
            result = dict(empty,reason='WEEK_MISSING')
        else:
            check(time.time()>=prior['astra']['reply'],'EVENT_TIME')
            result = compare(prior,*(r[-1] for r in before))
        pins = [r[3] if r else None for r in before]
    except (Stop,OSError,ValueError,UnicodeError,csv.Error,OverflowError) as exc:
        reason = str(exc) if isinstance(exc,Stop) else 'WEEK_FORMAT_OR_ACCESS'
        if before is None:
            return dict(empty,reason=reason),[],lambda:None
        result,pins = dict(empty,reason=reason,identity='CONFLICT' if reason=='COST_ID_CONFLICT' else 'UNKNOWN'),[]

    def stable():
        check(before==snapshot(pair),'CSV_CHANGED')
    stable()
    return result,pins,stable
