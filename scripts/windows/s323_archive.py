"""Replay the pinned operator lineage before deriving any monthly evidence."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from ai_chem_agent import check, security, boundary_check
from ai_chem_agent.smoke_policy import digest
import s3_book as ledger
import s3_cli
import s322_cli as old
import s323_policy as p

public = old.archive.public
EVENTS = dict(reserve=4,attempt=4,response=4,count=2,cost=2,tool_entry=1,tool=1,hold=1)


def review(report,rows,joint):
    # Called only after replay through the frozen B3.22 journal verifier.
    check(len(rows)==19 and Counter(r['kind'] for r in rows)==EVENTS
          and digest(rows)==report['tip']==p.TIP and digest(rows[-1])==p.SEAL
          and all(r['status']==200 for r in rows if r['kind']=='response')
          and [r['tokens'] for r in rows if r['kind']=='count']==[737,1499]
          and [r['amount'] for r in rows if r['kind']=='cost']==[1744000,7106000]
          and rows[8]['tool']=='list_templates' and rows[9]['kind']=='tool'
          and rows[17]['kind']=='cost' and rows[17]['proof'] is None,'B322_EVENTS')
    last = rows[-1]
    check(last['kind']=='hold' and last['reason']=='COMPOUND' and last['field']=='evaluation'
          and last['diagnostic']==dict(code='COMPOUND',path='arguments',expected=['dict',None],
                                       observed=['dict',None]),'B322_HOLD')
    check(report['lane']=='operator' and report['consumed'] and not report['revoked']
          and report['version']=='B3.22' and report['matrix']==p.old.MATRIX
          and report['disposition']=='HOLD' and (report['http'],report['tools'])==(4,1)
          and (report['settled'],report['unresolved'],report['released_prior'])==(8850000,0,0)
          and (report['combined_paid'],report['combined_pending'],report['exposure'])==(p.PAID,p.PENDING,p.PRIOR)
          and report['external_bill']=='NOT_VERIFIED','B322_COST')
    sol,astra = report['sessions']
    check((sol['execution'],sol['evaluation'],sol['http'],sol['evidence_verified'])==
          ('PARTIAL','UNAVAILABLE',4,1) and
          (astra['execution'],astra['evaluation'],astra['http'])==('NOT_RUN','NOT_RUN',0),'B322_SESSION')
    check(report['s4']==joint and digest(joint)==p.SELECTED,'B321_SELECTED')


def extend(prior,at,reference,end,incident):
    return dict(prior,previous=[*prior['previous'],prior['incident']],incident=incident,
                ledger=[*prior['ledger'],[at,p.old.TOTAL]],complete=end,
                reference=[*prior['reference'],*reference],
                models={m:prior['models'][m]+sum(p.old.tranches(m,p.old.INPUT)) for m in p.MODELS})


def historical(local,owner,pin,clock):
    prior,unchanged = old.archive.historical(local,owner,pin,clock)
    root = local/p.old.ROOT
    ctx = old.engine.binding(root,prior,owner,p.PARENT,p.TREE,'operator')
    manifest = dict(head=p.PARENT,tree=p.TREE,audit=pin)

    def stable():
        unchanged()
        check(ledger.read(root/'installation')==manifest,'B322_INSTALLATION')
    guard,_ = old.install(root,ctx,stable,'Report',False)
    book = old.engine.Campaign(root,ctx,guard,clock)
    frozen = old.old.archive.snapshot(book)
    auth = book.authority()
    rows = book.rows(auth)
    report = old.session.reconcile(book)
    joint = prior['s4']
    check(auth['id']==report['grant'] and digest(rows)==p.TIP and digest(report)==p.RESULT,'B322_RESULT')
    s3_cli.verify_file(root/('result-'+p.RESULT[:24]+'.json'),report)
    stamp = old.old.archive.timing(root,report)
    review(report,rows,joint)
    attempts = [r['at'] for r in rows if r['kind']=='attempt' and r['seq']%2]
    charges = [r['amount'] for r in rows if r['kind']=='cost']
    check(len(attempts)==len(charges)==2 and rows[-1]['at']<=clock.now(),'B322_CLOCK')
    incident = dict(version='B3.22',seal=p.SEAL,reason='COMPOUND',cause='UNKNOWN',spent=True,result=p.RESULT,tip=p.TIP,grant=auth['id'],timing=stamp,
                    selected=p.SELECTED,settled=report['settled'],http=4,tools=1,disposition='HOLD')
    current = extend(prior,auth['issued'],list(map(list,zip(attempts,charges))),rows[-1]['at'],incident)
    current.update(archive=digest([prior['archive'],frozen]),s4=joint)

    def verify():
        guard()
        p.old.check_files()
        check(old.old.archive.snapshot(book)==frozen and not book.revoked(),'B322_CHANGED')
    verify()
    return current,verify


def fixture(at):
    prior = old.archive.fixture(at)
    return extend(prior,at,[[at,1744000],[at,7106000]],at,
                  dict(spent=True,synthetic=True,grant=digest('memory')))


def simulate(root):
    import s323_book as books
    from s323_console import Console
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        private = Path(temp)/'private'
        security.create_private(private)
        path = private/p.ROOT
        security.create_private(path)
        at = p.old.old.old.old.old.old.previous.week.END+5400
        ctx = books.binding(path,fixture(at),'fixture','fixture','fixture','memory')
        book = books.Campaign(path,ctx,lambda:None,SimpleNamespace(now=lambda:at))
        result = Console(book,{}).simulate()
        check(result['disposition']=='COMPLETE' and result['http']==16 and result['tools']==6
              and not result['unresolved'] and all(s['evaluation']=='GRADED_PASS'
              for s in result['sessions']),'MEMORY_ONLY')
