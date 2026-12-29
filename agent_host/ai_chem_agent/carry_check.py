"""Independent temporary incidents using the same desk, wire, journal and reporting code."""
from pathlib import Path
from tempfile import TemporaryDirectory

from . import boundary_check as bench, carry, check, evidence, operations as ops, personal
from . import resume_check as fixture, resume, s2, Stop
from .security import create_private
from .smoke_policy import KEY_LANES, MODELS, digest
from .smoke_store import Journal


def sandbox(folder,ctx,tree,lane=0):
    root = folder/ops.RESUME_ROOT
    create_private(root)
    path = root/KEY_LANES[lane]
    create_private(path)
    db = Journal(path,ctx,create=True)
    b = ops.Binding(tree,digest('sandbox'),digest('isolated'),digest('receipts'),())
    peer = bench.IsolatedIO(db,b.installation,b.tree)
    peer.answers.update(history=carry.HISTORY,key_id=fixture.KEY,
                        key_limit='ENFORCED 202612 0.50 REMAINING 0.4998931')
    peer.plan = resume.resume_matrix(MODELS[1:])[1]
    fixture.pair(root)
    return carry.Case(db,lambda:b,peer,fixture.PRIOR,isolated_files=dict(folder=root))


def observe(book,**changes):
    values = evidence.observations(fixture.KEY,**dict.fromkeys(evidence.QUESTIONS,'YES'))
    values.update(window=[fixture.DATA-5*86400,fixture.DATA+86400],
                  limit=carry.key.parse('key_limit',book.io.answers['key_limit']))
    values.update(changes)
    return evidence.save_review(book,book.local(),book.evidence(),values,book.now())


def exercise(root,ctx,tree):
    result = []
    with bench.no_external_io():
        for i in range(3):
            with TemporaryDirectory(dir=root/'temp') as tmp:
                book = sandbox(Path(tmp),ctx,tree,i)
                check(evidence.report(book)['review']['reason']=='KEY_LINK','OFFLINE_ONLY')
                observe(book)
                book.claim('A')
                desk = ops.Desk(book.db,book.local,book.io,key=True,book=book)
                personal.interview(desk,store=True)
                desk.review_release()
                desk.issue()
                try:
                    desk.run()
                except Stop:
                    if not i:
                        raise
                actual = s2.review(book.db)
                check(actual['settlement']=='ISOLATED_HTTP' and not actual['actual_api_requests']
                      and actual['previous_exposure_nusd']==2560000 and not actual['previous_settled_nusd']
                      and [m for _,m in book.io.sent]==[m for m in MODELS[1:] for _ in range(2)][:(2 if i else 6)],
                      'OFFLINE_ONLY')
                if i==1:
                    check(actual['incident']=='OVER_LIMIT' and actual['totals']['incident_exposure_nusd']==30640000
                          and actual['requests'][-1]['settlement_difference']==5040000,'OVER_LIMIT')
                elif i==2:
                    check(actual['combined_unknown_nusd']==28160000 and actual['effective_unresolved']==2,
                          'EXPOSURE')
                else:
                    check(actual['disposition']=='COMPLETE' and actual['totals']['reserved_nusd']==281600000,
                          'RECONCILE')
                result.append(len(book.io.sent))
    return dict(requests=result,transport='MEMORY_ONLY',real_calls=0)
