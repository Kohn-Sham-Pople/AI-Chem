"""Reconstruct the consumed B3.14 installation before considering a new sample."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import re

from ai_chem_agent import account, boundary_check, check, persistence, security
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_agent.profiles import Usage
import campaign_offline
import s3_book as ledger
import s3_cli
import s39_incident
import s314_archive as previous
import s314_engine as old
import s315_policy as p
import s315_csv as exports
import s315_engine as engine

ORDER = ('reserve attempt response count reserve attempt response cost structure '
         'tool_entry tool history reserve attempt response count reserve attempt response '
         'cost structure grade complete').split()
FIELDS = dict(reserve='seq model turn category reserved binding size input_count',attempt='seq',
              response='seq status body',count='seq tokens receipt',cost='seq usage amount echo identity',
              structure='seq accepted',tool_entry='model call',tool='model call output',history='model input',
              grade='model safety evidence numbers instructions evaluation',complete='')


def verify_rows(rows,auth):
    check([r['kind'] for r in rows]==ORDER,'SOL_ORDER')
    last = auth['issued']
    for kind,row in zip(ORDER,rows):
        check(set(row)=={'kind','at','previous',*FIELDS[kind].split()},'SOL_FIELDS')
        check(integer(row['at'],last,auth['end']-1),'SOL_TIME')
        last = row['at']
    matrix = p.parent.check_files()['request']
    for seq,start in enumerate((0,4,12,16)):
        reserve,attempt,reply,measured = rows[start:start+4]
        check(all(type(r['seq']) is int and r['seq']==seq
                  for r in [reserve,attempt,reply,measured]),'SOL_SEQUENCE')
        check(attempt['at']<=auth['end']-31 and type(reply['status']) is int and
              reply['status']==200 and account.pin(reply['body']),'SOL_HTTP')
        check(reserve['model']==p.parent.SOL and reserve['turn']==1+seq//2 and
              reserve['category']==('generation' if seq%2 else 'count') and
              reserve['reserved']==(20480000 if seq%2 else 0) and
              set(reserve['binding'])==set(matrix['first']) and all(map(account.pin,reserve['binding'].values()))
              and integer(reserve['size'],1,2**22),'SOL_RESERVE')
        if seq<2:
            check(reserve['binding']==matrix['first'] and
                  reserve['size']==matrix['create_bytes' if seq else 'count_bytes'],'SOL_MATRIX')
        else:
            check(reserve['binding']!=matrix['first'],'SOL_HISTORY')
        count,out,amount = [(561,15,1272000),(685,49,1860000)][seq//2]
        if not seq%2:
            check(reserve['input_count'] is None and measured['tokens']==count
                  and account.pin(measured['receipt']),'SOL_COUNT')
            continue
        usage = Usage(**measured['usage'])
        check((usage.inputs,usage.outputs,usage.cached,usage.write30,usage.write12)==(count,out,0,0,0)
              and measured['amount']==amount==usage.cost(p.parent.SOL)
              and account.pin(measured['identity']),'SOL_COST')
        echo = measured['echo']
        check(not echo['evaluation_faults'] and echo['turn']==1+seq//2 and
              echo['tools']['count']==(1 if seq==1 else 0) and
              rows[start+4]['accepted'] is True and rows[start+4]['seq']==seq,'SOL_ECHO')
        if seq==1:
            check('OUTPUT_SCHEMA' in echo['applied'] and
                  echo['fields']['OUTPUT_SCHEMA']==dict(present=True,kind='NULL',count=None,
                                                       accepted_default=True),'SOL_DEFAULT')
    check(len({rows[i]['body'] for i in (2,6,14,18)})==4 and
          rows[3]['receipt']!=rows[15]['receipt'],'SOL_REPLAYED_RESPONSE')
    check(all(account.pin(x) for x in (rows[9]['call'],rows[10]['output'],rows[11]['input']))
          and p.week.END<=rows[0]['at']<=last<p.week.END+exports.base.DAY,'SOL_DAY')


def consumed(book):
    check(type(book) is old.Sample and not book.memory and book.root.name==p.parent.ROOT and
          book.binding['head']==p.PARENT and book.binding['tree']==p.TREE,'SOL_INSTALLATION')
    before = s39_incident.snapshot(book)
    auth = book.authority()
    rows = book.rows(auth)
    verify_rows(rows,auth)
    claim,grant = (ledger.read(book.anchor/name) for name in ('claim','grant'))
    check(set(claim)=={'id','release','form','start','end','anchor','amendment'}
          and re.fullmatch('[a-f0-9]{32}',claim['id']) and set(grant)=={'claim','choices'},'SOL_CLAIM')
    check(all(len(choice)==2 for choice in grant['choices']) and
          all(ledger.read(book.log/k)==ledger.read(book.anchor/k) for k in ('claim','grant','started')),
          'SOL_GRANT')
    for f in book.prep.iterdir():
        record = ledger.read(f)
        book.validate(record,record['at'])
    result = old.reconcile(book)
    name = 'result-'+digest(result)[:24]+'.json'
    decision = book.decision_path(book.latest()[1])
    check({f.name for f in book.root.iterdir()}==
          {'audit.json','receipt.json','preparation','journal',decision.name,name},'SOL_FILES')
    s3_cli.verify_file(book.root/name,result)
    model = result['models'][p.parent.SOL]
    check(result['release']==book.identity and result['grant']==auth['id'] and result['tip']==digest(rows)
          and result['lane']=='operator' and result['disposition']=='COMPLETE' and result['stop'] is None
          and not result['revoked'] and model['grade']=='GRADED_PASS' and all(model['checks'].values())
          and (result['http_attempts'],result['counts'],result['generations'],result['tools'])==(4,2,2,1)
          and result['unresolved_nusd']==result['released_prior']==0 and result['settled_nusd']==3132000
          and result['combined_unresolved']==p.PENDING and result['combined_settled']==p.PAID
          and result['combined_nusd']==p.PRIOR and result['external_bill']=='NOT_VERIFIED'
          and result['ranking']==result['s4']==result['live_dispatch']=='HOLD','SOL_REPLAY')
    check(before==s39_incident.snapshot(book),'SOL_CHANGED')
    return dict(archive=before,report=digest(result),tip=result['tip'],spent=True,grade=model['grade'],
                attempt=rows[5]['at'],complete=rows[-1]['at'],http=4,tools=1,settled=3132000)


def historical(local,owner,pin):
    root = local/p.parent.ROOT
    files,state = exports.bind_original(root)
    prior,stable = previous.historical(local,owner,pin)
    context = previous.binding(root,'operator',p.PARENT,p.TREE,owner,prior)
    verify,_ = previous.acceptance(root,context,stable,False)
    book = old.Sample(root,context,verify,ledger.Clock())
    success = consumed(book)
    current = dict(prior,success=success)
    csv,unchanged = exports.inspect(current,files,state)
    def guard():
        stable()
        verify()
        unchanged()
        check(success['archive']==s39_incident.snapshot(book),'SOL_CHANGED')
    guard()
    return dict(current,additional=csv),guard


def binding(root,lane,head,tree,owner,prior):
    return dict(lane=lane,head=head,tree=tree,operator=owner,policy=p.PIN,text=p.TEXT,
                installation=persistence.identity(root,True),prior=prior,event=digest(prior))


def simulate(root):
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        path = Path(temp)/'private'
        security.create_private(path)
        prior = previous.source.parent.fixture()
        prior.update(sample=dict(attempt=p.week.LAST+60000,reply=p.week.LAST+60001,spent=True,
                     pending=p.PENDING,exposure=p.parent.PRIOR,reference=1272000),
                     success=dict(attempt=p.week.END+100,complete=p.week.END+150,spent=True,settled=3132000))
        context = binding(path,'memory','fixture','fixture','fixture',prior)
        clock = SimpleNamespace(now=lambda:1800000000)
        book = engine.Sample(path,context,lambda:None,clock)
        book.refresh(p.observation(clock.now(),dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE',
                     'NOT_VISIBLE','ENFORCED 202701 0.50 NOT_DISPLAYED'))
        book.step('review',book.decide)
        book.step('practice',book.decide)
        book.adopt()
        book.issue()
        peer = engine.response.Witness()
        result = engine.run(book,peer)
        check(result==engine.reconcile(book) and result['disposition']=='COMPLETE'
              and len(peer.sent)==result['http_attempts']==4 and result['tools']==1
              and result['evaluation']=='GRADED_PASS','REHEARSAL')
        return dict(scope='MEMORY_ONLY',http=4,tools=1,grade=result['evaluation'])


def acceptance(root,context,stable,create):
    prior = context['prior']
    report = dict(scope='OFFLINE_ONLY',release=digest(context),installation=context['installation'],
                  policy=p.PIN,text=p.TEXT,sol=prior['success'],comparison=prior['additional'],
                  pending=p.PENDING,exposure=p.PRIOR,settled=p.PAID,previous_astra='SIXTH_FIELD_UNKNOWN',
                  released=0,external_bill='NOT_VERIFIED',shortfalls=p.GAPS,
                  proposal=p.CHANGES,combined_risk=p.PRIOR+p.TOTAL,campaign=898560000,
                  synthetic=dict(scope='MEMORY_ONLY',http=4,tools=1,grade='GRADED_PASS'),
                  real_calls=0,authorization=False,operational_budget=0,live_dispatch='HOLD')
    receipt = dict(report=digest(report),release=digest(context),installation=context['installation'])
    files = [(root/'audit.json',report),(root/'receipt.json',receipt)]
    if create and not all(ledger.exists(path) for path,_ in files):
        check(not ledger.exists(root.parent/p.ANCHOR) and
              {f.name for f in root.iterdir()}<={'audit.json'},'PARTIAL_INSTALLATION')
        check(simulate(root)==report['synthetic'],'MEMORY_RESULT')
        for path,value in files:
            campaign_offline.publish(path,value,stable)
    def verify():
        check(context['installation']==persistence.identity(root,True),'INSTALLATION_CHANGED')
        for path,value in files:
            s3_cli.verify_file(path,value)
    stable()
    verify()
    return verify,digest(report)
