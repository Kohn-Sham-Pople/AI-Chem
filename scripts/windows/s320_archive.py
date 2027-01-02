"""Reconstruct both predecessor incidents. No execution right or grade is imported."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from ai_chem_agent import check, security, boundary_check
from ai_chem_agent.smoke_policy import digest
import s3_cli
import s319_cli as old
import s320_policy as p
import s320_book as books

OFFSETS = [0,4,10,10,14,18,25,25,33,33,33,37,42,42,46,50,56,56,64,64,64,69,74,74,78,82,89,89,97]
COST = [1684000,2320000,2738000]
COUNT_US = [6047000,4421999,4859000]
GEN_US = [7015999,5563000,6313000]


def extend(prior,start,attempts,end,incident):
    return dict(prior,previous=prior['incident'],incident=incident,complete=end,
                ledger=[*prior['ledger'],[start,p.TOTAL]],
                reference=[*prior['reference'],*map(list,zip(attempts,COST))],
                models={m:prior['models'][m]+2*sum(p.tranches(m,p.INPUT)) for m in p.MODELS})


def consumed(book):
    check(type(book) is old.engine.Campaign and not book.memory,'B319_REQUIRED')
    auth = book.authority()
    book.check_activity(book.latest()[1])
    rows = book.rows(auth)
    report = old.session.reconcile(book)
    check(report['grant']==auth['id'] and report['consumed'] and not report['revoked']
          and report['tip']==digest(rows)==p.TIP and digest(report)==p.RESULT,'B319_RESULT')
    s3_cli.verify_file(book.root/('result-'+p.RESULT[:24]+'.json'),report)
    sol = report['sessions'][0]
    check(report['disposition']=='HOLD' and report['http']==6 and report['tools']==2
          and report['stop']==dict(field='grade',reason='TIMEOUT',session=1,turn=3)
          and all(v['execution']=='NOT_SENT' for v in report['sessions'][1:])
          and sol['execution']=='PARTIAL' and sol['evaluation']=='UNAVAILABLE'
          and sol['selected']==['list_calculations','get_job_status']
          and sol['arguments_verified']==sol['evidence_verified']==2
          and sol['counts']==[657,950,1099] and [u['outputs'] for u in sol['usage']]==[37,42,54]
          and sol['count_us']==COUNT_US and sol['generation_us']==GEN_US
          and [r['at']-rows[0]['at'] for r in rows]==OFFSETS
          and [r['status'] for r in rows if r['kind']=='response']==[200]*6
          and [r['amount'] for r in rows if r['kind']=='cost']==COST
          and not any(r['kind']=='grade' for r in rows)
          and not report['unresolved'] and report['settled']==sum(COST),'B319_INCIDENT')
    attempts = [r['at'] for r in rows if r['kind']=='attempt' and r['seq']%2]
    return extend(book.prior,auth['issued'],attempts,rows[-1]['at'],dict(
        version='B3.19',spent=True,grant=auth['id'],result=p.RESULT,tip=p.TIP,grade='UNAVAILABLE',
        disposition='HOLD',reason='TIMEOUT',field='grade',http=6,tools=2,settled=sum(COST),
        unsent=3,http_us=sum(COUNT_US+GEN_US),offsets=OFFSETS))


def historical(local,owner,pin,clock):
    p.old.policy()
    prior,activity,unchanged = old.archive.historical(local,owner,pin,clock)
    root = local/p.old.ROOT
    ctx = old.engine.binding(root,prior,owner,p.PARENT,p.TREE,'operator')
    check(old.ledger.read(root/'installation')==dict(head=p.PARENT,tree=p.TREE,audit=pin),
          'B319_INSTALLATION')
    guard,_ = old.installation(root,ctx,unchanged,False,'Report')
    book = old.engine.Campaign(root,ctx,guard,clock)
    book.activity = activity
    frozen = old.archive.snapshot(book)
    current = consumed(book)
    check(current['complete']<=clock.now(),'CLOCK_CHANGED')

    def stable():
        guard()
        p.old.check_files()
        check(old.archive.snapshot(book)==frozen and not book.revoked(),'B319_CHANGED')
    stable()
    return dict(current,archive=digest([prior['archive'],frozen])),stable


def public(prior):
    data = old.archive.public(prior)
    try:
        old.archive.match(prior,'key_label',p.LABEL)
    except old.Stop:
        return data
    return dict(data,key_label=p.LABEL)


def simulate(root):
    from s320_console import Console
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        private = Path(temp)/'private'
        security.create_private(private)
        path = private/p.ROOT
        security.create_private(path)
        at = p.old.old.old.previous.week.END+5400
        first = old.archive.extend(old.archive.old.archive.archive.fixture(),at,at,at,dict(spent=True))
        fixture = extend(first,at,[at]*3,at,dict(spent=True,synthetic=True))
        ctx = books.binding(path,fixture,'fixture','fixture','fixture','memory')
        book = books.Campaign(path,ctx,lambda:None,SimpleNamespace(now=lambda:at))
        result = Console(book,{}).simulate()
        check(result['disposition']=='COMPLETE' and result['http']==24 and result['tools']==8
              and not result['unresolved'] and all(s['evaluation']=='GRADED_PASS'
              for s in result['sessions']),'MEMORY_ONLY')
