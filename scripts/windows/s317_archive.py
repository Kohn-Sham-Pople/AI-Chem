"""Rebuild B3.16 in the original clock buckets. Never call its publishing action."""
import re

from ai_chem_agent import check, persistence, security
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_input.config import loads
import s3_cli
import s316_cli as old
import s316_gate as gate
import s317_policy as p


def sampled(view,ledger,start,now):
    # A B3.16 review records a day and window class, not an exact timestamp.
    # Enumerate all possible changes of class inside that KST day.
    day = view['prior']['kst_day']
    check(integer(day,gate.day(start),gate.day(now)),'REVIEW_DAY')
    midnight = day*86400-9*3600
    left,right = gate.key_limit.month_window(view['prior']['utc_month'])
    for at in (max(midnight,start),midnight+9*3600,left,right-3600+1):
        if (start<=at<=now and gate.day(at)==day and
                digest(gate.period(ledger,at))==digest(view['prior'])):
            return at
    check(False,'REVIEW_PERIOD')


def replay(root,owner,pin,report,prior,comparison,now):
    matrix = gate.artifacts()
    identity = persistence.identity(root,True)
    release = digest([owner,p.PARENT,p.TREE,pin,gate.PIN,gate.MATRIX])
    last = report['events'][-1]['complete']
    baseline = gate.project(report,prior,matrix,last)
    receipt = dict(release=release,installation=identity,s3=digest(report),matrix=gate.MATRIX,
                   policy=gate.PIN,text=gate.TEXT,entry=digest(baseline),rehearsal=digest(matrix),
                   authorization=False,live_dispatch='HOLD',operational_budget=0)
    files = {'receipt.json':receipt,'s3-audit.json':report,'s4-rehearsal.json':matrix,
             's4-entry.json':baseline}
    ledger,models = gate.commitments(report,prior)
    empty = dict(status='NO_NEW_EXPORT',pins=[],attribution='UNVERIFIED',released=0,
                 external_bill='NOT_VERIFIED')
    original = False
    for path in root.iterdir():
        if path.name in files:
            continue
        check(re.fullmatch(r'review-[a-f0-9]{64}\.json',path.name),'B316_FILES')
        security.verify(path)
        check(path.stat().st_size<=131072,'B316_SIZE')
        view = loads(path.read_bytes())
        at = sampled(view['projection'],ledger,last,now)
        evidence = view['csv']
        check(digest(evidence) in (digest(empty),digest(comparison)),'B316_CSV')
        original |= evidence==empty
        expected = dict(receipt=digest(receipt),csv=evidence,
                        projection=gate.project(report,prior,matrix,at))
        check(path.name=='review-'+digest(expected)+'.json','B316_REVIEW')
        files[path.name] = expected
    check(original,'B316_ORIGINAL_REVIEW')

    def stable():
        check(identity==persistence.identity(root,True) and
              {f.name for f in root.iterdir()}==set(files),'B316_CHANGED')
        for name,value in files.items():
            s3_cli.verify_file(root/name,value)
    stable()
    previous,stages = p.previous.commitments(prior,last)
    reference = [[at,value] for at,_,value in previous+stages]
    reference.append([report['events'][-1]['at'],report['events'][-1]['settled']])
    check([r[0] for r in reference]==[t for t,_ in ledger] and
          report['combined']==dict(settled=p.PAID,pending=p.PENDING,exposure=p.PRIOR,
                                   unresolved=4,released_prior=0) and report['status']=='PARTIAL'
          and report['s2']['status']=='PARTIAL' and report['latest']=='2/2 PASS','HISTORY')
    return dict(archive=digest(files),target=prior['target'],tracking=prior['tracking'],
                ledger=[list(r) for r in ledger],models=models,reference=reference,complete=last,
                evidence=prior['evidence'],csv=comparison),stable


def historical(local,owner,pin,clock):
    report,prior,state,original = old.history.historical(local,owner,pin)
    comparison,csv_guard = old.exports.optional(prior,state,report['events'][-2:])
    current,verify = replay(local/gate.ROOT,owner,pin,report,prior,comparison,clock.now())

    def stable():
        original()
        verify()
        csv_guard()
    stable()
    return current,stable


def fixture():
    at = p.previous.week.END
    rows = [*p.gate.risk.ESTIMATE,204800000,163840000,40960000,40960000,163840000]
    stamps = [at-4*86400]*5+[at-50000,at-26400,at+100,at+200]
    observed = [106900,604000,1126000,4952000,1272000,4512000,1272000,3132000,11904000]
    return dict(evidence='ISOLATED_HTTP',complete=at+201,ledger=list(zip(stamps,rows)),
                reference=list(zip(stamps,observed)),models={p.MODEL:124006000,gate.ASTRA:496472000})


def simulate(root):
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from types import SimpleNamespace
    from ai_chem_agent import boundary_check
    import s317_book as books
    import s317_session as engine

    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        # The one-use memory anchor must also have a private parent on Windows.
        private = Path(temp)/'private'
        security.create_private(private)
        path = private/p.ROOT
        security.create_private(path)
        at = p.previous.week.END+1800
        ctx = books.binding(path,fixture(),'fixture','fixture','fixture','memory')
        book = books.Pilot(path,ctx,lambda:None,SimpleNamespace(now=lambda:at))
        book.refresh(p.observation(at,dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE','NOT_VISIBLE',
                                   'ENFORCED 202701 0.50 NOT_DISPLAYED'))
        book.step('review',book.decide)
        book.step('practice',book.decide)
        book.adopt()
        book.issue()
        peer = engine.Witness()
        result = engine.run(book,peer)
        check(result==engine.reconcile(book) and result['disposition']=='COMPLETE'
              and result['tools']==2 and result['http']==len(peer.sent)==6
              and result['evaluation']=='GRADED_PASS' and result['s4']=='PARTIAL'
              and not result['unresolved'],'PILOT_REHEARSAL')
        # R1 never receives a book, console, budget, credential or transport.
        r1 = old.matrix.session(p.MODEL,'R1',peer.identities)
        check(digest(r1)==digest(p.matrix()['offline_only']),'R1_MATRIX')
        return dict(scope='MEMORY_ONLY',pilot_http=6,pilot_tools=2,grade='GRADED_PASS',
                    r1='OFFLINE_ONLY',r1_http=6,r1_tools=2)
