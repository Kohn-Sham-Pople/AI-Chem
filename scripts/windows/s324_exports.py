"""Optional daily evidence. A matching aggregate is neither attribution nor settlement."""
import csv
from datetime import datetime, timezone
import io
import os
from pathlib import Path
import re

from ai_chem_agent import Stop, check, reconciliation as base
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.provenance import sha256
import s311_week as week

DAY = base.DAY


def discover(folder):
    paths = set()
    for source in {folder,Path(os.environ.get('AICHEM_EXPORT_DIR') or folder)}:
        if source.is_dir():
            paths.update(f for f in source.iterdir() if re.fullmatch(
                r'(completions_usage|cost)_\d{4}-\d\d-\d\d_\d{4}-\d\d-\d\d.*\.csv', f.name, re.I))
    for key in ('AICHEM_USAGE_CSV','AICHEM_COST_CSV'):
        if os.getenv(key):
            paths.add(Path(os.environ[key]))
    for prefix in ('WEEK','SHIFT','SOL'):
        for kind in ('USAGE','COST'):
            name = os.getenv('AICHEM_'+prefix+'_'+kind)
            if name:
                paths.add(Path(name))
    result = {}
    for path in sorted(paths):
        raw = base.read(path)
        result.setdefault(sha256(raw),raw)
    return result


def parse(raw):
    reader = csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
    header = next(reader,[])
    kind = 'cost' if 'amount_currency' in header else 'usage'
    keys = base.COST if kind=='cost' else base.USAGE
    check(len(header)==len(keys) and set(header)==set(keys),'CSV_HEADER')
    buckets = {}
    for i,line in enumerate(reader):
        check(i<4096 and len(line)==len(keys),'CSV_ROW')
        row = dict(zip(header,line))
        check(re.fullmatch('[0-9]{10}',row['start_time']),'CSV_EPOCH')
        at = int(row['start_time'])
        active = any(row[k] for k in keys[4:])
        try:
            base.days(week.encode(keys,[row]),keys,at)
        except Stop as error:
            if active or str(error)!='EMPTY_EVENT':
                raise
        check(at not in buckets or (active and buckets[at]),'EMPTY_CONFLICT')
        group = buckets.setdefault(at,[])
        if active:
            group.append(row)
    check(buckets and len(buckets)*DAY==max(buckets)-min(buckets)+DAY,'CSV_GAP')
    return kind,buckets


def date(at):
    return datetime.fromtimestamp(at,timezone.utc).date().isoformat()


def tokens(row,prior):
    # Preserve the weekly identity and tier checks, including for later cache-bearing turns.
    if not any(base.count(row[k]) for k in ('input_cached_tokens','input_cache_write_tokens')):
        return (*week.tokens(row,prior),0,0,0)
    check(row['model'] in week.MODELS and row['batch']=='False' and row['service_tier']=='default'
          and not row['api_source'] and week.personal.parse('project',row['project_id'])==prior['target']['project']
          and week.evidence.tracking(row['api_key_id'])==prior['tracking'],'CACHE_SCOPE')
    base.identifier('user',row['user_id'])
    v = {k:base.count(row[k]) for k in base.TOKENS}
    n = base.count(row['num_model_requests'])
    i,o,c,w = (v[k] for k in ('input_tokens','output_tokens','input_cached_tokens','input_cache_write_tokens'))
    a,b = v['input_cache_write_30m_tokens'],v['input_cache_write_12h_tokens']
    check(n and i and o and i>=c+w and w==a+b and i==v['input_text_tokens'] and o==v['output_text_tokens']
          and c==v['input_cached_text_tokens'] and v['input_uncached_tokens']==i-c-w
          and not any(v[k] for k in v if 'image' in k or 'audio' in k),'CACHE_BREAKDOWN')
    return n,i,o,c,a,b


def compare_day(usage,fees,prior,known,unknown):
    check(prior and usage and len(fees)==1,'SCOPE_UNVERIFIED')
    check(len({r['user_id'] for r in usage})==1 and
          len({r['model'] for r in usage})==len(usage),'MULTIPLE_ACTIVITIES')
    observed = {r['model']:tokens(r,prior) for r in usage}
    amount = week.amount(fees[0],usage[0],prior)
    expected = {}
    for m,t in known:
        u = t['usage']
        values = expected.setdefault(m,[0]*6)
        for i,n in enumerate((1,u['inputs'],u['outputs'],u.get('cached',0),u.get('write30',0),u.get('write12',0))):
            values[i] += n
    strict = all(fees[0][k] for k in ('project_id','api_key_id'))
    exact = observed=={m:tuple(v) for m,v in expected.items()}
    paid = sum(t['amount'] for _,t in known)
    delta = amount-paid if not unknown and exact else None
    status = ('ATTRIBUTION_INSUFFICIENT' if unknown or not exact else
              'DELTA' if delta else 'ARITHMETIC_MATCH_ONLY')
    return dict(status=status,observed=amount,known_paid=paid,delta=delta,
                usage_matches=exact,other_activity='UNKNOWN' if unknown or not exact else 'NONE_DETECTED',
                cost_scope='KEY' if strict else 'AGGREGATE',candidate='REVIEW_ONLY' if delta else None)


def compare(files,prior,items):
    targets = {}
    for r in items:
        for turn in r['turns']:
            targets.setdefault(turn['at']//DAY*DAY,([],[]))[0].append((r['model'],turn))
        if r['pending']:
            targets.setdefault(r['at']//DAY*DAY,([],[]))[1].append(r['session'])
    index,invalid,periods = {},[],[]
    for pin,raw in sorted(files.items()):
        check(sha256(raw)==pin,'CSV_CHANGED')
        try:
            kind,days = parse(raw)
        except (Stop,ValueError,csv.Error,OverflowError,OSError):
            invalid.append(pin)
            continue
        periods.append(dict(pin=pin,kind=kind,start=min(days),end_exclusive=max(days)+DAY))
        for at,group in days.items():
            index.setdefault((at,kind),{})[digest(sorted(group,key=digest))] = group
    out,missing = [],[]
    for at,(known,unknown) in sorted(targets.items()):
        pairs = [index.get((at,k),{}) for k in ('usage','cost')]
        if any(len(x)>1 for x in pairs):
            row = dict(status='CONFLICT')
        elif not all(pairs):
            missing.append(at)
            row = dict(status='MISSING_PAIR')
        else:
            try:
                row = compare_day(*(next(iter(x.values())) for x in pairs),prior,known,unknown)
            except (Stop,ValueError,ArithmeticError):
                row = dict(status='SCOPE_OR_ACTIVITY_UNVERIFIED')
        out.append(dict(row,utc=date(at)))
    coverage = ('MISSING' if not files else 'INVALID' if not index else
                'PERIOD_MISMATCH' if not any(at in targets for at,_ in index) else
                'PARTIAL' if missing else 'FULL_PERIOD')
    gaps = []
    for at in missing:
        if not gaps or at!=gaps[-1][1]:
            gaps.append([at,at])
        gaps[-1][1] += DAY
    hint = ', '.join(f'[{date(a)},{date(b)})' for a,b in gaps)
    return dict(coverage=coverage,files=periods,invalid=invalid,days=out,
                outside_days=len({at for at,_ in index}-set(targets)),
                conflicts=any(r['status']=='CONFLICT' for r in out),
                issued='UNKNOWN',finality='INSUFFICIENT',independent_final='NOT_VERIFIED',
                allocation='NONE',applied_adjustment=0,
                optional=('선택 UTC '+hint+' · 같은 조직/프로젝트/키, 모델별 Usage와 USD Cost, 새 이름') if gaps else None)
