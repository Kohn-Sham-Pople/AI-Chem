"""Read-only B317 replay. Planned reservations and synthetic outcomes carry zero debit."""
import re

from ai_chem_agent import check, security
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
import s3_cli
import s317_cli as old
import s317_archive as archive
import s318_policy as p


def historical(local,owner,pin,clock):
    before = p.old
    before.policy()
    root = local/before.ROOT
    prior,stable = archive.historical(local,owner,pin,clock)
    activity = prior.pop('csv')
    ctx = old.engine.binding(root,prior,owner,p.PARENT,p.TREE,'operator')
    verify,stamp = old.install(root,ctx,stable,False)
    files = {'verified.json':dict(receipt=stamp,release=digest(ctx),authorization=False)}
    empty = dict(status='NO_NEW_EXPORT',pins=[],attribution='UNVERIFIED',released=0,
                 external_bill='NOT_VERIFIED')
    original = False
    for path in root.iterdir():
        if path.name in ('audit.json','receipt.json','verified.json'):
            continue
        check(re.fullmatch(r'review-[a-f0-9]{64}\.json',path.name),'B317_PARTIAL')
        security.verify(path)
        check(path.stat().st_size<=131072,'B317_SIZE')
        view = loads(path.read_bytes())
        at = archive.sampled(view['projection'],prior['ledger'],prior['complete'],clock.now())
        csv = view['activity']
        check(digest(csv) in (digest(empty),digest(activity)),'B317_CSV')
        original |= csv==empty
        expected = dict(receipt=stamp,activity=csv,projection=before.projection(prior,at),
                        alternatives=before.followup(prior,at))
        check(path.name=='review-'+digest(expected)+'.json','B317_REVIEW')
        files[path.name] = expected
    check(original,'B317_NO_EXPORT_REQUIRED')

    def guard():
        verify()
        before.check_files()
        check({f.name for f in root.iterdir()}==set(files)|{'receipt.json','audit.json'},'B317_CHANGED')
        for name,value in files.items():
            s3_cli.verify_file(root/name,value)
    guard()
    return dict(prior,archive=digest([prior['archive'],stamp,files]),csv=activity),guard


SYNTHETIC = dict(scope='MEMORY_ONLY',http=24,tools=8,sessions=4,grade='GRADED_PASS')


def simulate(root):
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from types import SimpleNamespace
    from ai_chem_agent import boundary_check
    import s318_book as books
    import s318_session as engine

    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        # The one-use memory anchor must also have a private parent on Windows.
        private = Path(temp)/'private'
        security.create_private(private)
        path = private/p.ROOT
        security.create_private(path)
        at = p.old.previous.week.END+1800
        ctx = books.binding(path,archive.fixture(),'fixture','fixture','fixture','memory')
        book = books.Campaign(path,ctx,lambda:None,SimpleNamespace(now=lambda:at))
        book.refresh(p.observation(at,dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE','NOT_VISIBLE',
                                   'ENFORCED 202701 2.00 NOT_DISPLAYED'))
        book.step('review',book.decide)
        book.step('practice',book.decide)
        book.adopt()
        book.issue()
        peer = engine.Witness()
        result = engine.run(book,peer)
        check(result==engine.reconcile(book) and result['disposition']=='COMPLETE'
              and result['tools']==8 and result['http']==len(peer.sent)==24
              and all(r['evaluation']=='GRADED_PASS' for r in result['sessions'])
              and not result['unresolved'],'S4_REHEARSAL')
        return SYNTHETIC
