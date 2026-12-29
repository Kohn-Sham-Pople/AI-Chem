"""Read-only, local daily exports. No transport, approval or billing side effects."""
import csv
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import io
import os
from pathlib import Path
import re
import stat

from ai_chem_input.config import loads
from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from . import Stop, check, personal, security
from .profiles import MODELS, Usage, SHORT
from .smoke_policy import digest, integer

TIME = 'start_time end_time start_time_iso end_time_iso'.split()
TOKENS = ('input_tokens output_tokens input_cached_tokens input_cache_write_tokens '
          'input_cache_write_30m_tokens input_cache_write_12h_tokens input_uncached_tokens '
          'input_text_tokens output_text_tokens input_cached_text_tokens input_audio_tokens '
          'input_cached_audio_tokens output_audio_tokens input_image_tokens input_cached_image_tokens '
          'output_image_tokens').split()
USAGE = TIME + 'project_id num_model_requests user_id api_key_id model batch service_tier'.split()+TOKENS+['api_source']
COST = TIME + ('amount_value amount_currency quantity quantity_unit line_item user_id api_key_id '
               'project_id organization_id project_name organization_name user_email api_source').split()
MAX_BYTES = 8*1024*1024
DAY = 86400


def local(path):
    check(path.is_absolute() and '..' not in path.parts,'LOCAL_PATH')
    if os.name=='nt':
        security.windows_location(path)
    check(path.resolve(strict=True)==path,'LOCAL_PATH')


def read(path):
    local(path)
    def identity(s):
        check(stat.S_ISREG(s.st_mode) and s.st_nlink==1 and 0<s.st_size<=MAX_BYTES,'EVIDENCE_FILE')
        return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns
    before = identity(path.lstat())
    with path.open('rb') as f:
        check(identity(os.fstat(f.fileno()))==before,'EVIDENCE_CHANGED')
        raw = f.read(MAX_BYTES+1)
        check(len(raw)==before[2] and identity(os.fstat(f.fileno()))==before,'EVIDENCE_CHANGED')
    check(identity(path.lstat())==before,'EVIDENCE_CHANGED')
    return raw


def discover(folder,usage=None,cost=None):
    if usage or cost:
        check(usage and cost,'EXPLICIT_PAIR_REQUIRED')
        return Path(usage),Path(cost)
    check(folder.is_absolute(),'LOCAL_PATH')
    if os.name=='nt':
        security.check_windows_path(folder)
        from .winacl import fixed_disk
        check(fixed_disk(folder.anchor),'LOCAL_DISK')
    if not os.path.lexists(folder):
        return None
    local(folder)
    names = list(folder.iterdir())
    pairs = [[p for p in names if p.name.lower().startswith(prefix) and p.suffix.lower()=='.csv']
             for prefix in ('completions_usage_','cost_')]
    check(all(len(paths)<=1 for paths in pairs),'MULTIPLE_EXPORTS')
    return tuple(paths[0] for paths in pairs) if all(pairs) else None


def count(s):
    check(re.fullmatch(r'(?:0|[1-9][0-9]{0,9})(?:\.0{1,12})?',s),'CSV_INTEGER')
    return int(s.partition('.')[0])


def money(s):
    check(not s.startswith('-'),'NEGATIVE_ADJUSTMENT')
    check(re.fullmatch(r'[0-9]{1,10}\.[0-9]{1,60}',s),'USD_FORMAT')
    with localcontext() as ctx:
        ctx.prec = 90
        value = Decimal(s)*10**9
        check(value==value.to_integral_value(),'SUB_NUSD_PRECISION')
        check(len(s.partition('.')[2])>=7,'ROUNDED_USD')
        return int(value)


def days(raw,columns,at):
    text = raw.decode('utf-8-sig')
    check('\x00' not in text,'CSV_FORMAT')
    reader = csv.reader(io.StringIO(text,newline=''),strict=True)
    keys = next(reader,[])
    check(len(keys)==len(columns) and set(keys)==set(columns),'CSV_HEADER')
    times = set()
    activity = []
    for row in reader:
        check(len(times)<366 and len(row)==len(keys) and
              all(len(v)<=512 and not re.search(r'[\x00-\x1f]',v) for v in row),'CSV_ROW')
        r = dict(zip(keys,row))
        check(all(re.fullmatch('[0-9]{10}',r[k]) for k in TIME[:2]),'CSV_EPOCH')
        start,end = int(r['start_time']),int(r['end_time'])
        check(start%DAY==0 and end==start+DAY and start not in times,'CSV_WINDOW')
        for k,t in zip(TIME[2:],(start,end)):
            iso = datetime.fromtimestamp(t,timezone.utc).isoformat()
            check(r[k] in (iso,iso.replace('+00:00','Z')) or
                  columns==COST and r[k]==iso[:-6],'CSV_ISO')
        times.add(start)
        if any(r[k] for k in columns[4:]):
            check(start<=at<end and not activity,'OTHER_ACTIVITY')
            activity.append(r)
    check(times and len(times)*DAY==max(times)-min(times)+DAY,'CSV_GAP')
    check(activity,'EMPTY_EVENT')
    return sorted(times),activity[0]


def identifier(name,value):
    check(re.fullmatch('[A-Za-z0-9_-]{3,128}',value) and not value.lower().startswith('sk-'),'CSV_ID')
    return digest([name,value])


def compare(event,usage,cost):
    at = event['sent']
    first,last = at//DAY*DAY,(at//DAY+1)*DAY
    check(first<=at<=event['reply']<last,'EVENT_DAY_AMBIGUOUS')
    periods,u = days(usage,USAGE,at)
    billed,c = days(cost,COST,at)
    check(periods==billed,'PERIOD_MISMATCH')
    check(c['amount_currency'].lower()=='usd' and c['organization_name'].strip()
          and not any(c[k] for k in ('quantity','quantity_unit','line_item','api_source',
                                     'user_email','project_name')),'COST_SCOPE')
    reported = money(c['amount_value'])
    check(count(u['num_model_requests'])==1 and u['batch']=='False' and not u['api_source']
          and u['model']==MODELS[0] and u['service_tier']=='default','USAGE_SCOPE')
    check(personal.parse('organization',c['organization_id'])==event['target']['organization'],
          'ORGANIZATION_MISMATCH')
    check(personal.parse('project',u['project_id'])==event['target']['project'],'PROJECT_MISMATCH')
    key = identifier('key_id',u['api_key_id'])
    identifier('user',u['user_id'])
    for name in ('project_id','user_id','api_key_id'):
        check(not c[name] or c[name]==u[name],'BILLING_ID_CONFLICT')
    counts = {k:count(u[k]) for k in TOKENS}
    i,o = counts['input_tokens'],counts['output_tokens']
    check(0<i==event['inputs']<=SHORT and 0<o<=1024,'TOKEN_SCOPE')
    check(counts==dict(dict.fromkeys(TOKENS,0),input_tokens=i,input_uncached_tokens=i,
                       input_text_tokens=i,output_tokens=o,output_text_tokens=o),'TOKEN_BREAKDOWN')
    model = u['model']
    input_cost = Usage(i,0).cost(model)
    calculated = Usage(i,o).cost(model)
    check(input_cost==100*i and calculated==input_cost+500*o,'HISTORICAL_PRICE')
    return dict(sources=dict(usage=sha256(usage),cost=sha256(cost)),start=first,end=last,
                key_digest=key,model=model,inputs=i,outputs=o,matched_requests=1,
                input_nusd=input_cost,output_nusd=calculated-input_cost,
                calculated_nusd=calculated,reported_nusd=reported,delta_nusd=reported-calculated,
                arithmetic='MATCH' if calculated==reported else 'MISMATCH',
                usage_attribution='PROJECT_MODEL_DAY',key_binding='KEY_BINDING_UNVERIFIED',
                cost_attribution='INSUFFICIENT',billing='NOT_VERIFIED',
                release_candidate_nusd=event['reserved']-calculated if reported==calculated else None,
                missing_evidence=['KEY_LINK','COST_SCOPE','FINALITY'])


def corroborate(event,row,folder,now):
    """Transcriptions are human review evidence, never a provider signature.

    Each local source is independently pinned. A request id is matched to the
    HTTP receipt, not to an id invented for a dashboard export.
    """
    security.verify(folder,directory=True,root=True)
    sources = row['sources']
    basis = None
    for part in ('key','activity','billing'):
        path = folder/(part+'.json')
        if not os.path.lexists(path):
            return
        record = worksheet(folder,part,sources)
        validate_part(event,row,part,record,now,basis)
        if part=='activity':
            basis = record['basis']


def worksheet(folder,part,sources):
    path = folder/(part+".json")
    security.verify(path)
    raw = read(path)
    security.verify(folder/(part+'.source'))
    source = read(folder/(part+'.source'))
    check(sha256(source) not in sources.values() and source.strip() and source!=raw,'INDEPENDENT_SOURCE')
    record = loads(raw)
    check(type(record) is dict and record.get('sha256')==sha256(source),'SOURCE_DIGEST')
    # The optional review worksheet may refer to local public IDs directly.
    # Replace them in memory before matching. Never include those IDs in a report.
    for field,k in (('organization_id','organization'),('project_id','project'),
                    ('key_label','label'),('api_key_id','key'),('request_id','request')):
        if field in record:
            value = record.pop(field)
            check(k not in record and type(value) is str and value and 'sk-' not in value.lower(),
                  'SUPPORT_ID')
            if k=='request':
                record[k] = sha256(value.encode())
            elif k=='key':
                record[k] = identifier('key_id',value)
            else:
                record[k] = personal.parse('key_label' if k=='label' else k,value)
    sources[part] = sha256(source)
    sources[part+'_review'] = sha256(raw)
    return record


def validate_part(event,row,part,record,now,basis=None):
    expected = dict(start=row['start'],end=row['end'])
    base = dict(expected,sha256=record["sha256"],organization=event['target']['organization'])
    if part=='key':
        base.update(project=event['target']['project'],label=event['target']['key_label'],
                    key=row['key_digest'],binding='REQUEST_KEY_CUSTODY_VERIFIED')
        check(canonical(record)==canonical(base),'KEY_LINK')
        row.update(key_binding='MANUALLY_LINKED',missing_evidence=['COST_SCOPE','FINALITY'])
    elif part=='activity':
        basis = record.get('basis')
        check(basis in ('DIRECT_REQUEST','UNIQUE_ORGANIZATION'),'COST_SCOPE')
        base.update(basis=basis,project=event['target']['project'],key=row['key_digest'],
                    model=row['model'],requests=1,inputs=row['inputs'],outputs=row['outputs'],
                    tier='default',input_rate=100,output_rate=500,cache='NONE',
                    filter='REQUEST' if basis=='DIRECT_REQUEST' else 'ALL_PROJECTS_ALL_ENDPOINTS',
                    other_billable_items=0)
        if basis=='DIRECT_REQUEST':
            check(event['request']!=sha256(b''),'REQUEST_UNAVAILABLE')
            base.update(request=event['request'])
        check(canonical(record)==canonical(base),'COST_SCOPE')
        row.update(missing_evidence=['FINALITY'])
    else:
        final = record.get('finalized')
        check(integer(final,row['end'],now),'FINALITY')
        base.update(basis=basis,finalized=final,currency='usd',amount_nusd=row['reported_nusd'],
                    adjustments_nusd=0,other_charges_nusd=0,status='FINAL_COST')
        if basis=='DIRECT_REQUEST':
            base.update(request=event['request'],key=row['key_digest'],project=event['target']['project'])
        check(canonical(record)==canonical(base),'FINAL_COST')
        row.update(cost_attribution=basis,billing='REVIEWABLE_COST',missing_evidence=[])


def inspect(event,folder,now,usage=None,cost=None,support=None):
    result = dict(evidence_status='NO_EVIDENCE',matched_requests=0,calculated_nusd=None,
                  reported_nusd=None,delta_nusd=None,key_binding='KEY_BINDING_UNVERIFIED',
                  arithmetic='UNKNOWN',cost_attribution='INSUFFICIENT',billing='NOT_VERIFIED',
                  usage_attribution='UNKNOWN',missing_evidence=['CSV_PAIR'],sources={})
    try:
        pair = discover(folder,usage,cost)
        if pair:
            result.update(compare(event,*map(read,pair)))
            check(now>=result['end'],'DAY_INCOMPLETE')
            check(result['delta_nusd']==0,'AMOUNT_MISMATCH')
            check(result['release_candidate_nusd']>=0,'OVER_LIMIT')
            result['evidence_status'] = 'ARITHMETIC_MATCH_ONLY'
            if support:
                corroborate(event,result,Path(support),now)
            if not result['missing_evidence']:
                result['evidence_status'] = 'MANUAL_REVIEW_CANDIDATE'
    except Stop as exc:
        result.update(evidence_status='HOLD',missing_evidence=[str(exc)])
    except (InputError,UnicodeError,csv.Error,ValueError,OverflowError,TypeError,OSError,RecursionError):
        result.update(evidence_status='HOLD',missing_evidence=['LOCAL_EVIDENCE_FORMAT_OR_ACCESS'])
    return result
