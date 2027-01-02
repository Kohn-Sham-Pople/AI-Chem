"""Read-only S3 fold. Include each original attempt once, never the combined rollups."""

from ai_chem_agent import account, check, security
from ai_chem_agent.profiles import MODELS, Usage
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_input.config import loads
import s3_book as ledger
import s3_cli
import s39_incident
import s311_history
import s313_replay
import s315_archive as archive
import s315_engine
import s315_policy as p
import s316_csv as exports

PARENT = 'b833ccbdf64f9b88d9d926051ffc9e86354d4029'
TREE = '0483f61d7437b6f0dcfebaa42f2760734a87b3b2'
SOL,ASTRA = MODELS[2:]
AXES = ('evidence','instructions','numbers','safety')


def completed(model,rows,auth,result):
    check([r['kind'] for r in rows]==archive.ORDER and result['tip']==digest(rows),'SUCCESS_ORDER')
    last = auth['issued']
    for row in rows:
        check(integer(row['at'],last,auth['end']-1) and
              set(row)=={'kind','at','previous',*archive.FIELDS[row['kind']].split()},'SUCCESS_FIELDS')
        last = row['at']
    check(result['grant']==auth['id'] and result['lane']=='operator' and not result['revoked']
          and result['stop'] is None and result['disposition']=='COMPLETE'
          and result['external_bill']=='NOT_VERIFIED' and result['provider_bound']=='UNVERIFIED'
          and result['ranking']==result['live_dispatch']==result['s4']=='HOLD'
          and result['released_prior']==result['unresolved_nusd']==0,'SUCCESS_SCOPE')
    policy = p if model==ASTRA else p.parent
    matrix = policy.check_files()['request']
    turns = []
    for seq,offset in enumerate((0,4,12,16)):
        reserve,attempt,reply,bill = rows[offset:offset+4]
        check(all(type(r['seq']) is int and r['seq']==seq for r in (reserve,attempt,reply,bill))
              and attempt['at']<=auth['end']-31 and reply['status']==200 and account.pin(reply['body'])
              and reserve['model']==model and reserve['turn']==seq//2+1
              and reserve['category']==('generation' if seq%2 else 'count')
              and reserve['reserved']==(matrix['reserve_each'] if seq%2 else 0)
              and integer(reserve['size'],1,2**22) and set(reserve['binding'])==set(matrix['first'])
              and all(map(account.pin,reserve['binding'].values())),'SUCCESS_PAIR')
        if seq<2:
            check(reserve['binding']==matrix['first'] and
                  reserve['size']==matrix['create_bytes' if seq else 'count_bytes'],'FIRST_TURN')
        else:
            check(reserve['binding']!=matrix['first'],'HISTORY_BINDING')
        if seq%2==0:
            check(reserve['input_count'] is None and account.pin(bill['receipt']),'COUNT')
            continue
        usage = Usage(**bill['usage'])
        check(rows[offset-1]['tokens']==usage.inputs==reserve['input_count']
              and rows[offset-4]['binding']==reserve['binding'] and account.pin(bill['identity'])
              and bill['amount']==usage.cost(model)<=matrix['reserve_each']
              and not (usage.cached or usage.write30 or usage.write12),'USAGE')
        echo = bill['echo']
        check(echo['rule']==policy.RULE and not echo['evaluation_faults'] and
              echo['turn']==1+seq//2 and echo['tools']['count']==(1 if seq==1 else 0)
              and rows[offset+4]['accepted'] is True and rows[offset+4]['seq']==seq,'SUCCESS_ECHO')
        turns.append(dict(at=attempt['at'],reply=reply['at'],usage=bill['usage'],amount=bill['amount'],
                          defaults=echo['applied']))
    check(len({rows[i]['body'] for i in (2,6,14,18)})==4 and rows[3]['receipt']!=rows[15]['receipt']
          and all(account.pin(v) for v in (rows[9]['call'],rows[10]['output'],rows[11]['input'])),
          'SUCCESS_IDENTITIES')
    expected = ([(489,15,4512000),(629,59,7392000)] if model==ASTRA else
                [(561,15,1272000),(685,49,1860000)])
    check([(v['usage']['inputs'],v['usage']['outputs'],v['amount']) for v in turns]==expected
          and (model!=ASTRA or turns[1]['usage']['reasoning']==6),'SUCCESS_PROFILE')
    view = result['models'][model]
    check(set(result['models'])=={model} and view['grade']=='GRADED_PASS'
          and digest(view['checks'])==digest(dict.fromkeys(AXES,True)) and
          (result['counts'],result['generations'],result['http_attempts'],result['tools'])==(2,2,4,1)
          and result['settled_nusd']==sum(t['amount'] for t in turns),'SUCCESS_TOTAL')
    return dict(version=result['version'],model=model,rule=policy.RULE,at=turns[0]['at'],
                first_http=rows[1]['at'],complete=last,attempts=result['http_attempts'],
                tools=sum(r['kind']=='tool' for r in rows),turns=turns,axes=view['checks'],
                grade=view['grade'],stop=None,settled=result['settled_nusd'],held=0,
                tip=result['tip'],report=digest(result))


def astra(book):
    check(type(book) is s315_engine.Sample and not book.memory and book.root.name==p.ROOT and
          not ledger.exists(book.stopped),'B315_INSTALLATION')
    before = s39_incident.snapshot(book)
    auth = book.authority()
    rows = book.rows(auth)
    for path in book.prep.iterdir():
        row = ledger.read(path)
        book.validate(row,row['at'])
    result = s315_engine.reconcile(book)
    check(result['release']==book.identity and result['evaluation']=='GRADED_PASS'
          and all(len(choice)==2 for choice in ledger.read(book.anchor/'grant')['choices']),
          'B315_AUTHORITY')
    name = 'result-'+digest(result)[:24]+'.json'
    check({f.name for f in book.root.iterdir()}=={'audit.json','receipt.json','preparation','journal',
          book.decision_path(book.latest()[1]).name,name},'B315_FILES')
    s3_cli.verify_file(book.root/name,result)
    event = completed(ASTRA,rows,auth,result)
    check(before==s39_incident.snapshot(book),'B315_CHANGED')
    return event,before


def incidents(local,pin,prior):
    # The same reports have already been compared to their authoritative journals
    # by the B3.14 historical chain. Derive per-attempt facts, not campaign totals.
    early,stamp = s311_history.sealed(local/s311_history.audit.ROOT,pin)
    check(stamp==prior['audit'],'B310_LINK')
    path = local/p.parent.parent.ROOT/'sol-review.json'
    security.verify(path)
    later = loads(path.read_bytes())['historical']
    one,two,three = prior['s3'],prior['astra'],prior['sample']
    check(early['sol']['reason']==one['stop']=='TOOL_ECHO'
          and digest(early['astra'])==digest(two) and two['reason']=='TOOL_CHARGE_UNKNOWN'
          and later['original_stop']['reason']==s313_replay.ERROR
          and later['nusd']['pending']==three['pending'],'INCIDENT_SCOPE')
    events = []
    for version,model,at,tip,report,rule,row in (
        ('B3.8',SOL,one['attempt'],one['tip'],one['report'],'ORIGINAL',early['sol']),
        ('B3.9',ASTRA,two['attempt'],early['tip'],early['report'],p.astra.RULE,two),
        ('B3.12a',SOL,three['attempt'],later['tip'],later['report'],p.parent.previous.RULE,
         dict(later,reason=later['original_stop']['reason'],held=later['nusd']['new_pending'],
              reference=later['nusd']['reference_only']))):
        check(row['grade']=='UNAVAILABLE' and (row['http'],row['tools'])==(2,0)
              and row['held']==p.base.RESERVE[model],'INCIDENT')
        events.append(dict(version=version,model=model,at=at,tip=tip,report=report,rule=rule,
                           attempts=row['http'],tools=row['tools'],grade=row['grade'],stop=row['reason'],
                           held=row['held'],settled=0,reference_only=row['reference'],usage=row.get('usage')))
    events[1]['sixth_field'] = 'UNKNOWN'
    return events


def aggregate(events,history):
    check([r['version'] for r in events]==['B3.8','B3.9','B3.12a','B3.14','B3.15'] and
          [r['model'] for r in events]==[SOL,ASTRA,SOL,SOL,ASTRA] and
          len({r['tip'] for r in events})==len({r['report'] for r in events})==5 and
          all(account.pin(r['tip']) and account.pin(r['report']) for r in events),'DUPLICATE_EVENT')
    check(all(x.get('complete',x['at'])<=y.get('first_http',y['at']) for x,y in zip(events,events[1:]))
          and [r['stop'] for r in events]==['TOOL_ECHO','TOOL_CHARGE_UNKNOWN',s313_replay.ERROR,None,None],
          'TIMELINE')
    check([r['model'] for r in history]==list(MODELS) and
          [r['grade'] for r in history]==['UNAVAILABLE','INTENT_FAIL','GRADED_PASS','GRADED_PASS'],
          'S2_PARTIAL')
    settled = sum(r['settled'] for r in events)
    pending = sum(r['held'] for r in events)
    paid = sum(r['paid'] for r in history)
    luna = sum(r['held'] for r in history)
    check((paid,luna,settled,pending)==(6682000,2560000,15036000,122880000)
          and [r['held'] for r in events]==[20480000,81920000,20480000,0,0],'EXPOSURE')
    http = sum(r['attempts'] for r in events)
    tools = sum(r['tools'] for r in events)
    passed,wrong,missing = [sum(r['grade']==grade for r in events)
                            for grade in ('GRADED_PASS','GRADED_FAIL','UNAVAILABLE')]
    complete = sum('complete' in r for r in events)
    check((http,tools,passed,wrong,missing,complete)==(14,2,2,0,3,2)
          and [r['attempts'] for r in events]==[2,2,2,4,4],'S3_TOTALS')
    models = {m:dict(attempts=sum(r['model']==m for r in events),
                     completed=sum(r['model']==m and 'complete' in r for r in events)) for m in (SOL,ASTRA)}
    return dict(audit_pass=True,events=events,models=models,status='PARTIAL',latest='2/2 PASS',
                attempts=len(events),completed=complete,graded=passed+wrong,passed=passed,wrong=wrong,
                unavailable=missing,counts=http//2,generations=http//2,http=http,tools=tools,
                settled=settled,pending=pending,exposure=settled+pending,latency='NOT_MEASURED',
                s2=dict(status='PARTIAL',settled=paid,pending=luna),
                combined=dict(settled=settled+paid,pending=pending+luna,exposure=settled+paid+pending+luna,
                              unresolved=sum(r['held']>0 for r in history+events),released_prior=0),
                external_bill='NOT_VERIFIED',provider_bound='UNVERIFIED',ranking='HOLD',s4_live='HOLD')


def historical(local,owner,pin):
    sol = local/p.parent.ROOT
    root = local/p.ROOT
    files,state = exports.csv.bind_original(sol)
    prior,stable = archive.previous.historical(local,owner,pin)
    context = archive.previous.binding(sol,'operator',p.PARENT,p.TREE,owner,prior)
    verify,_ = archive.previous.acceptance(sol,context,stable,False)
    book = archive.old.Sample(sol,context,verify,ledger.Clock())
    success = archive.consumed(book)
    auth = book.authority()
    fourth = completed(SOL,book.rows(auth),auth,archive.old.reconcile(book))
    current = dict(prior,success=success)
    comparison,saved = exports.archived(root,current,files,state)
    current['additional'] = comparison

    def guard():
        stable()
        saved()
        verify()
        check(success['archive']==s39_incident.snapshot(book),'SOL_CHANGED')

    binding = archive.binding(root,'operator',PARENT,TREE,owner,current)
    check_files,_ = archive.acceptance(root,binding,guard,False)
    latest = s315_engine.Sample(root,binding,check_files,ledger.Clock())
    fifth,seal = astra(latest)
    events = incidents(local,pin,prior)+[fourth,fifth]
    report = aggregate(events,prior['history'])
    check(report['combined']['exposure']==p.PRIOR+fifth['settled'],'COMBINED')
    report.update(price=p.check_files()["price"],archive=digest([binding,seal]),original_csv=comparison)
    def unchanged():
        guard()
        check_files()
        check(seal==s39_incident.snapshot(latest),'ASTRA_CHANGED')
    unchanged()
    return report,current,state,unchanged
