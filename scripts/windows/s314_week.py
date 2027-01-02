"""Read-only overlap of the two UTC exports. No attribution or settlement."""
import csv
import io
import os
from pathlib import Path

from ai_chem_agent import check
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.provenance import sha256
import s311_week as old

base = old.base
NAMES = tuple(name.replace('12-26_2027-01-01','12-27_2027-01-02') for name in old.NAMES)
LAST = old.DAYS[-1]
END = LAST+old.DAY


def paths(downloads,names,prefix):
    usage,cost = [os.getenv(prefix+k) for k in ('USAGE','COST')]
    if usage is not None or cost is not None:
        check(usage and cost,'EXPLICIT_PAIR_REQUIRED')
        return base.discover(downloads,usage,cost)
    pair = tuple(downloads/name for name in names)
    for path in pair:
        variants = [f for f in downloads.iterdir() if f.suffix.lower()=='.csv'
                    and f.stem.casefold().startswith(path.stem.casefold())]
        check(path in variants,'CSV_MISSING')
        if len(variants)>1:
            check(len({sha256(base.read(f)) for f in variants})==1,'MULTIPLE_EXPORTS')
    return pair


def shifted(raw,keys):
    check(0<len(raw)<=base.MAX_BYTES and b'\0' not in raw,'CSV_FORMAT')
    reader = csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
    header = next(reader,[])
    check(len(header)==len(keys) and set(header)==set(keys),'CSV_HEADER')
    rows = []
    for parts in reader:
        check(len(parts)==len(header) and len(rows)<10,'CSV_ROW')
        rows.append(dict(zip(header,parts)))
    edge = [r for r in rows if r['start_time']==str(END)]
    check(len(edge)==1 and not any(edge[0][k] for k in keys[4:]),'OPEN_DAY_ACTIVITY')
    # Same validators as the previous week, with a different set of expected dates.
    by_day = {}
    for r in rows:
        check(r['start_time'].isascii() and r['start_time'].isdigit()
              and len(r['start_time'])==10,'CSV_EPOCH')
        at = int(r['start_time'])
        active = any(r[k] for k in keys[4:])
        try:
            base.days(old.encode(keys,[r]),keys,at)
        except old.Stop as exc:
            if active or str(exc)!='EMPTY_EVENT':
                raise
        check(at not in by_day or (active and by_day[at]),'DUPLICATE_DAY')
        group = by_day.setdefault(at,[])
        if active:
            group.append(r)
    check(sorted(by_day)==[*old.DAYS[1:],END],'CSV_DAYS')
    return by_day


def compare(prior,previous,current):
    original = old.compare(prior,*previous)
    before,fees = [old.days(raw,keys) for raw,keys in zip(previous,(base.USAGE,base.COST))]
    after,bills = [shifted(raw,keys) for raw,keys in zip(current,(base.USAGE,base.COST))]
    check(not before[old.START] and not fees[old.START],'DROPPED_ACTIVITY')
    added = [r for r in after[LAST] if r['model']==old.SOL]
    check(len(added)==1 and old.tokens(added[0],prior)==(1,561,15),'SOL_INCREMENT')
    check(all(added[0][k]==r[k] for group in before.values() for r in group
              for k in ('project_id','api_key_id','user_id')),'USAGE_SCOPE')
    for at in old.DAYS[1:]:
        rows = [r for r in after[at] if r is not added[0]]
        check(sorted(rows,key=digest)==sorted(before[at],key=digest),'USAGE_CORRECTION')
        check(len(fees[at])==len(bills[at]),'COST_ROWS')
        if fees[at]:
            old_row,new_row = fees[at][0],bills[at][0]
            check(dict(new_row,amount_value=old_row['amount_value'])==old_row,'COST_SCOPE')
            check(not any(new_row[k] for k in ('project_id','api_key_id','line_item')),'COST_BINDING')
            amount = old.amount(new_row,after[at][0],prior)
            check(amount==base.money(old_row['amount_value'])+(1272000 if at==LAST else 0),
                  'COST_CORRECTION')
    requests = sum(base.count(r['num_model_requests']) for group in after.values() for r in group)
    total = sum(base.money(r['amount_value']) for group in bills.values() for r in group)
    check(requests==7 and total==13844900 and original['total_nusd']==12572900
          and base.money(fees[LAST][0]['amount_value'])==4512000
          and base.money(bills[LAST][0]['amount_value'])==5784000,'CSV_TOTAL')
    return dict(status='ARITHMETIC_MATCH_ONLY',utc_overlap=[old.DAYS[1],END],
                open_day='NOT_FINAL',requests=[6,requests],http_delta=2,usage_rows=[8,9],
                sol=dict(inputs=561,outputs=15,cached=0),identifiers='USAGE_MATCH_ONLY',
                daily_nusd=[4512000,5784000],total_nusd=[original['total_nusd'],total],
                reference=total-original['total_nusd'],attribution='UNVERIFIED',
                adjustments='UNVERIFIED',external_bill='NOT_VERIFIED',released=0)


def inspect(prior):
    downloads = Path.home()/'Downloads'
    def read():
        files = (*paths(downloads,old.NAMES,'AICHEM_WEEK_'),*paths(downloads,NAMES,'AICHEM_SHIFT_'))
        check(len(set(files))==4,'CSV_ALIAS')
        data = old.snapshot(files)
        check(None not in data,'CSV_MISSING')
        return files,data
    files,data = read()
    report = compare(prior,[r[-1] for r in data[:2]],[r[-1] for r in data[2:]])
    def stable():
        check(read()==(files,data),'CSV_CHANGED')
    stable()
    return dict(report,pins=[r[3] for r in data]),stable
