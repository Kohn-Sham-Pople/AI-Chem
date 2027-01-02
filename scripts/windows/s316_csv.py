"""Keep the exact B3.15 comparison; never feed a newer export to its verifier."""
from pathlib import Path
import re

from ai_chem_agent import check, security
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import sha256
import s315_csv as csv

old,base = csv.old,csv.base


def candidates():
    folder = Path.home()/'Downloads'
    result = [{},{}]
    if folder.is_dir():
        for path in sorted(folder.iterdir()):
            for i,prefix in enumerate(csv.PREFIXES):
                m = re.fullmatch(prefix+r'(\d{4}-\d\d-\d\d)_(\d{4}-\d\d-\d\d).*\.csv',path.name,re.I)
                if m and m[1]<='2027-01-02'<=m[2]:
                    result[i].setdefault(sha256(base.read(path)),path)
    explicit = csv.explicit('SOL')
    if explicit:
        for i,path in enumerate(explicit):
            result[i][sha256(base.read(path))] = path
    return result


def archived(root,prior,files,state):
    audit = root/'audit.json'
    security.verify(audit)
    check(audit.stat().st_size<65536,'B315_SIZE')
    recorded = loads(audit.read_bytes())['comparison']
    pins = recorded['pins']
    original = [r[3] for r in state]
    check(original==prior['shift']['pins'] and len(pins) in (0,2)
          and len(set(original+pins))==4+len(pins),'B315_CSV')
    index = candidates()
    check(all(pin in index[i] for i,pin in enumerate(pins)),'SOL_PAIR_MISSING')
    pair = tuple(index[i][pin] for i,pin in enumerate(pins))
    saved = old.snapshot(pair)
    check([x[3] for x in saved]==pins,'SOL_PAIR_CHANGED')
    report = (csv.compare(prior,[r[-1] for r in state[2:]],[r[-1] for r in saved])
              if pair else dict(status='NO_NEW_EXPORT'))
    comparison = dict(report,pins=pins,original=original,released=0,attribution='UNVERIFIED',
                      external_bill='NOT_VERIFIED',current_observation_required=True)
    check(digest(recorded)==digest(comparison),'B315_COMPARISON')

    def stable():
        check(old.snapshot(files)==state and old.snapshot(pair)==saved,'ORIGINAL_CHANGED')
    return comparison,stable


def compare(prior,state,pair,events):
    usage,cost = [csv.calendar(x,k) for x,k in zip(pair,(base.USAGE,base.COST))]
    check(usage.keys()==cost.keys(),'CSV_PERIOD')
    reference = [csv.shift.shifted(x[-1],k) for x,k in zip(state[2:],(base.USAGE,base.COST))]
    active = {}
    for event in events:
        for turn in event['turns']:
            at = turn['at']//base.DAY*base.DAY
            check(at>=csv.DAY and at in usage,'DELTA_PERIOD')
            active.setdefault(at,{}).setdefault(event['model'],[]).append(turn)
    users = {r['user_id'] for r in reference[0][csv.shift.LAST]}
    count = total = 0
    for at,rows in usage.items():
        fees = cost[at]
        if at not in active:
            check(sorted(rows,key=digest)==sorted(reference[0].get(at,[]),key=digest),'USAGE_ADJUSTMENT')
            before = reference[1].get(at,[])
            check(len(fees)==len(before)<=1,'COST_ROWS')
            if fees:
                check(dict(fees[0],amount_value='')==dict(before[0],amount_value='') and
                      base.money(fees[0]['amount_value'])==base.money(before[0]['amount_value']),
                      'COST_ADJUSTMENT')
            continue
        check(len(fees)==1 and len(rows)==len(active[at]) and
              {r['model'] for r in rows}==set(active[at]),'DELTA_ROWS')
        amount = 0
        for row in rows:
            turns = active[at][row['model']]
            check({row['user_id']}==users and old.tokens(row,prior)==
                  (len(turns),sum(t['usage']['inputs'] for t in turns),sum(t['usage']['outputs'] for t in turns)),
                  'DELTA_SCOPE')
            amount += sum(t['amount'] for t in turns)
            count += len(turns)
        check(old.amount(fees[0],rows[0],prior)==amount,'DELTA_AMOUNT')
        total += amount
    check((count,total)==(4,15036000),'DELTA')
    return dict(status='ARITHMETIC_MATCH_ONLY',start=min(usage),end=max(usage)+base.DAY,
                overlap_days=len(usage.keys() & reference[0].keys()),requests=count,increase_nusd=total)


def optional(prior,state,events):
    excluded = prior['additional']['original']+prior['additional']['pins']
    def select():
        groups = [[path for pin,path in index.items() if pin not in excluded] for index in candidates()]
        if not any(groups):
            return ()
        check(all(len(g)==1 for g in groups),'NEW_PAIR_AMBIGUOUS')
        return tuple(g[0] for g in groups)
    pair = select()
    extra = old.snapshot(pair)
    check(None not in extra and all(r[3] not in excluded for r in extra),'CSV_CHANGED')
    report = (compare(prior,state,[r[-1] for r in extra],events) if pair
              else dict(status='NO_NEW_EXPORT'))

    def stable():
        check(select()==pair and old.snapshot(pair)==extra,'CSV_CHANGED')
    return dict(report,pins=[r[3] for r in extra],attribution='UNVERIFIED',released=0,
                external_bill='NOT_VERIFIED'),stable
