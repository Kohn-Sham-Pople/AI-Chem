"""Bind the two retained pairs first, then compare optional newer observations in UTC."""
import csv
import io
import os
from pathlib import Path
import re

from ai_chem_agent import Stop, check, security
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import sha256
import s314_week as shift

base,old = shift.base,shift.old
DAY = shift.END
PREFIXES = ('completions_usage_', 'cost_')


def explicit(prefix):
    pair = [os.getenv('AICHEM_'+prefix+'_'+k) for k in ('USAGE','COST')]
    if any(x is not None for x in pair):
        check(all(pair),'EXPLICIT_PAIR_REQUIRED')
        return tuple(Path(v) for v in pair)


def bind_original(root):
    # The receipt is a selector only. The historical validator must reconstruct it.
    path = root/'audit.json'
    security.verify(path)
    check(path.stat().st_size<65536,'AUDIT_SIZE')
    pins = loads(path.read_bytes())['comparison']['pins']
    check(len(pins)==len(set(pins))==4,'ORIGINAL_CSV')
    downloads = Path.home()/'Downloads'
    files = []
    for prefix,names in [('WEEK',old.NAMES),('SHIFT',shift.NAMES)]:
        pair = explicit(prefix)
        if not pair:
            pair = []
            for name in names:
                candidates = sorted(f for f in downloads.iterdir() if f.suffix.lower()=='.csv'
                                    and f.stem.casefold().startswith(Path(name).stem.casefold()))
                match = [f for f in candidates if sha256(base.read(f))==pins[len(files)+len(pair)]]
                check(match,'ORIGINAL_CSV')
                pair.append(downloads/name if downloads/name in match else match[0])
            # Process-private defaults. Never overwrite an explicit pair.
            for suffix,value in zip(('USAGE','COST'),pair):
                os.environ.setdefault('AICHEM_'+prefix+'_'+suffix,str(value))
        files.extend(pair)
    state = old.snapshot(files)
    check(None not in state and [x[3] for x in state]==pins,'ORIGINAL_CSV')
    return tuple(files),state


def new_files(pins):
    pair = explicit('SOL')
    if pair:
        return pair
    folder = Path.home()/'Downloads'
    found = [{},{}]
    if folder.exists():
        for path in sorted(folder.iterdir()):
            for i,prefix in enumerate(PREFIXES):
                match = re.fullmatch(prefix+r'(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d).*\.csv',path.name,re.I)
                if not match or not match[1]<='2027-01-02'<=match[2]:
                    continue
                pin = sha256(base.read(path))
                if pin not in pins:
                    found[i].setdefault(pin,path)
    if not any(found):
        return ()
    check(all(len(items)==1 for items in found),'SOL_PAIR_AMBIGUOUS')
    return tuple(next(iter(items.values())) for items in found)


def calendar(raw,keys):
    reader = csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
    header = next(reader,[])
    check(set(header)==set(keys) and len(header)==len(keys),'CSV_HEADER')
    days = {}
    for parts in reader:
        check(len(parts)==len(header) and len(days)<=366,'CSV_ROW')
        row = dict(zip(header,parts))
        check(re.fullmatch('[0-9]{10}',row['start_time']),'CSV_EPOCH')
        at = int(row['start_time'])
        active = any(row[k] for k in keys[4:])
        try:
            base.days(old.encode(keys,[row]),keys,at)
        except Stop as exc:
            if active or str(exc)!='EMPTY_EVENT':
                raise
        check(at not in days or (active and days[at]),'DUPLICATE_DATE')
        group = days.setdefault(at,[])
        if active:
            check(len(group)<2,'DUPLICATE_ROW')
            group.append(row)
    check(DAY in days and min(days)>=old.START and
          (max(days)-min(days))//base.DAY+1==len(days),'CSV_RANGE')
    return days


def compare(prior,original,pair):
    usage,cost = [calendar(x,k) for x,k in zip(pair,(base.USAGE,base.COST))]
    check(usage.keys()==cost.keys(),'CSV_PERIOD')
    reference = [shift.shifted(x,k) for x,k in zip(original,(base.USAGE,base.COST))]
    for group,prior_rows in zip((usage,cost),reference):
        for at,rows in group.items():
            if at==DAY:
                check(len(rows)==1,'SOL_ACTIVITY')
            elif group is cost and rows and prior_rows.get(at):
                check(len(rows)==1 and dict(rows[0],amount_value='')==dict(prior_rows[at][0],amount_value='')
                      and base.money(rows[0]['amount_value'])==base.money(prior_rows[at][0]['amount_value']),
                      'CSV_CORRECTION')
            else:
                check(sorted(rows,key=digest)==sorted(prior_rows.get(at,[]),key=digest),'CSV_CORRECTION')
    u,c = usage[DAY][0],cost[DAY][0]
    check(u['model']==old.SOL and old.tokens(u,prior)==(2,1246,64),'SOL_INCREMENT')
    check(all(u[k]==r[k] for r in reference[0][shift.LAST]
              for k in ('project_id','api_key_id','user_id')),'SOL_SCOPE')
    check(old.amount(c,u,prior)==prior['success']['settled']==3132000,'SOL_AMOUNT')
    return dict(status='ARITHMETIC_MATCH_ONLY',start=min(usage),end=max(usage)+base.DAY,
                utc=DAY,requests=2,inputs=1246,outputs=64,observed_nusd=3132000)


def inspect(prior,files,state):
    pins = [r[3] for r in state]
    check(pins==prior['shift']['pins'],'CSV_BINDING')
    pair = new_files(pins)
    extra = old.snapshot(pair)
    check(None not in extra and len(set(pins+[x[3] for x in extra]))==4+len(extra),'SOL_CSV')
    report = (compare(prior,[r[-1] for r in state[2:]],[r[-1] for r in extra])
              if pair else dict(status='NO_NEW_EXPORT'))
    def stable():
        check(new_files(pins)==pair and old.snapshot(pair)==extra and old.snapshot(files)==state,
              'CSV_CHANGED')
    stable()
    return dict(report,pins=[r[3] for r in extra],original=pins,released=0,attribution='UNVERIFIED',
                external_bill='NOT_VERIFIED',current_observation_required=True),stable
