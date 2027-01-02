"""Replay the pinned operator lineage before deriving any monthly evidence."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from ai_chem_agent import check, security, boundary_check
from ai_chem_agent.smoke_policy import digest
import s3_book as ledger
import s3_cli
import s321_cli as old
import s322_policy as p

public = old.archive.public
EVENTS = dict(reserve=12,attempt=12,response=12,count=6,cost=6,tool_entry=4,tool=4,grade=2,complete=2)


def review(report,rows,joint):
    check(len(rows)==60 and Counter(r['kind'] for r in rows)==EVENTS and rows[-1]['kind']=='complete'
          and all(r['status']==200 for r in rows if r['kind']=='response')
          and report['tip']==digest(rows),'B321_EVENTS')
    check(report['lane']=='operator' and report['consumed'] and not report['revoked']
          and report['disposition']=='COMPLETE' and report['stop'] is None
          and (report['http'],report['tools'])==(12,4)
          and (report['settled'],report['unresolved'],report['released_prior'])==(33336000,0,0)
          and (report['combined_paid'],report['combined_pending'],report['exposure'])==(p.PAID,p.PENDING,p.PRIOR)
          and report['external_bill']=='NOT_VERIFIED','B321_COST')
    for item in report['sessions']:
        check(item['execution']=='COMPLETE' and item['evaluation']=='GRADED_PASS'
              and item['citation']=='VERIFIED' and item['grade_source']=='RECORDED' and item['late_local'] is False
              and item['http']==6 and item['arguments_verified']==item['evidence_verified']==2,'B321_R1')
    check(joint['passed']==4 and joint['all_correct'] and joint['execution_complete']
          and (joint['selected_http'],joint['selected_tools'],joint['all_s4_http'],joint['all_s4_tools'])==(24,8,34,10)
          and [r['original_cost'] for r in joint['cells']]==[6512000,24944000,7304000,26032000],'S4_SELECTION')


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
        check(ledger.read(root/'installation')==manifest,'B321_INSTALLATION')
    guard,_ = old.install(root,ctx,stable,'Report',False)
    book = old.engine.Campaign(root,ctx,guard,clock)
    frozen = old.archive.snapshot(book)
    auth = book.authority()
    rows = book.rows(auth)
    report = old.session.reconcile(book)
    joint = old.combined(prior,report)
    check(auth['id']==report['grant'] and digest(rows)==p.TIP and digest(report)==p.RESULT,'B321_RESULT')
    check(digest(joint)==p.SELECTED,'B321_SELECTED')
    s3_cli.verify_file(root/('result-'+p.RESULT[:24]+'.json'),report)
    s3_cli.verify_file(root/('selected-'+p.SELECTED[:24]+'.json'),joint)
    stamp = old.archive.timing(root,report)
    review(report,rows,joint)
    attempts = [r['at'] for r in rows if r['kind']=='attempt' and r['seq']%2]
    charges = [r['amount'] for r in rows if r['kind']=='cost']
    check(len(attempts)==len(charges)==6 and rows[-1]['at']<=clock.now(),'B321_CLOCK')
    incident = dict(version='B3.21',spent=True,result=p.RESULT,tip=p.TIP,grant=auth['id'],timing=stamp,
                    selected=p.SELECTED,settled=report['settled'],http=12,tools=4,disposition='COMPLETE')
    current = extend(prior,auth['issued'],list(map(list,zip(attempts,charges))),rows[-1]['at'],incident)
    current.update(archive=digest([prior['archive'],frozen]),s4=joint)

    def verify():
        guard()
        p.old.check_files()
        check(old.archive.snapshot(book)==frozen and not book.revoked(),'B321_CHANGED')
    verify()
    return current,verify


def fixture(at):
    prior = old.archive.fixture(at)
    return extend(prior,at,[[at,7304000],[at,26032000]],at,
                  dict(spent=True,synthetic=True,grant=digest('memory')))


def simulate(root):
    import s322_book as books
    from s322_console import Console
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        private = Path(temp)/'private'
        security.create_private(private)
        path = private/p.ROOT
        security.create_private(path)
        at = p.old.old.old.old.old.previous.week.END+5400
        ctx = books.binding(path,fixture(at),'fixture','fixture','fixture','memory')
        book = books.Campaign(path,ctx,lambda:None,SimpleNamespace(now=lambda:at))
        result = Console(book,{}).simulate()
        check(result['disposition']=='COMPLETE' and result['http']==16 and result['tools']==6
              and not result['unresolved'] and all(s['evaluation']=='GRADED_PASS'
              for s in result['sessions']),'MEMORY_ONLY')
