"""Replay B3.11 in its own release. Do not import authority from a receipt."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from ai_chem_agent import boundary_check, check, persistence, security
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.provenance import sha256
import campaign_offline
import s3_book
import s3_cli
import s311_cli as parent
import s312_engine as engine
import s312_policy as p

FILES = ('audit.json','audit-receipt.json','review.json','receipt.json')


def stamp(folder):
    return [[name,persistence.identity(folder/name),sha256((folder/name).read_bytes())]
            for name in FILES]


def inherited(folder,operator,audit,prior,unchanged,pair):
    weekly,pins,stable_week = parent.week.inspect(pair,prior)
    check(weekly['status']=='ARITHMETIC_ONLY',weekly.get('reason','WEEK_REQUIRED'))
    previous = dict(lane='operator',installation=persistence.identity(folder,True),
                    policy=p.old.PIN,text=p.old.TEXT,operator=operator,head=p.PARENT,tree=p.TREE,
                    prior=dict(prior,weekly=weekly['status']),week=digest(pins))
    # A prior unclaimed Review/Practice is historical input only. Never adopt it.
    prep = folder/'preparation'
    def preparations():
        if not s3_book.exists(prep):
            return []
        old = parent.engine.Sample(folder,previous,stable_week,s3_book.Clock())
        old.latest()
        records = []
        for path in sorted(prep.iterdir()):
            row = s3_book.read(path)
            old.validate(row,row['at'])
            records.append([persistence.identity(path),digest(row)])
        return records
    drafts = preparations()

    def check_parent():
        unchanged()
        stable_week()
        check(persistence.identity(folder,True)==previous['installation'],'OLD_INSTALLATION')
        check({path.name for path in folder.iterdir()}==set(FILES).union({'preparation'} if drafts else set())
              and preparations()==drafts,'B311_FILES')
    check_parent()
    before = stamp(folder)
    result = parent.receipt(folder,previous,audit,weekly,pins,stable_week,False)
    check(result['preflight']=='REVIEW_ONLY' and weekly['released']==0
          and weekly['unresolved']==104960000 and weekly['exposure']==111642000
          and weekly['reference']==5890900 and weekly['hypothetical']==99069100,'OLD_TOTALS')

    def stable():
        check_parent()
        check(stamp(folder)==before,'B311_CHANGED')
    stable()
    return previous['prior'],digest([before,drafts]),stable


def historical(local,operator,audit_pin):
    check(parent.REPO==local/(p.old.ROOT+'-src'),'B311_SOURCE')
    parent.luna()
    audit,prior,unchanged = parent.history.historical(local,audit_pin)
    pair = parent.week.paths(Path.home()/'Downloads',os.getenv('AICHEM_WEEK_USAGE'),
                             os.getenv('AICHEM_WEEK_COST'))
    return inherited(local/p.old.ROOT,operator,audit,prior,unchanged,pair)


def binding(root,lane,head,tree,operator,prior,seals):
    return dict(lane=lane,head=head,tree=tree,operator=operator,policy=p.PIN,text=p.TEXT,
                prior=prior,event=digest(prior),inherited=seals,
                installation=persistence.identity(root,True))


def simulate(root,fault):
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        path = Path(temp)/'private'
        security.create_private(path)
        test = binding(path,'memory','fixture','fixture','fixture',parent.fixture(),'fixture')
        book = engine.Independent(path,test,lambda:None,SimpleNamespace(now=lambda:1800000000))
        book.refresh(p.observation(book.clock.now(),dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE',
                                   'NOT_VISIBLE','ENFORCED 202701 0.50 REMAINING 0.495488'))
        book.step('review',book.decide)
        book.step('practice',book.decide)
        book.adopt()
        book.issue()
        peer = parent.Witness(fault)
        result = engine.run(book,peer)
        check(engine.reconcile(book)==result and len(peer.sent)==result['http_attempts'],'REPLAY')
        return [result[k] for k in ('http_attempts','tools','settled_nusd','combined_unresolved',
                                    'disposition')]


def acceptance(root,release,stable,create):
    ident = release['installation']
    expected = dict(release=digest(release),installation=ident,inherited=release['inherited'],
                    event=release['event'],scope='OFFLINE_ONLY',policy=p.PIN,text=p.TEXT,
                    success=[4,1,10752000,104960000,'COMPLETE'],missing=[2,0,0,125440000,'HOLD'],
                    real_calls=0,dispatch='HOLD',budget=0,authorization=False,settlement=False)
    seal = dict(release=digest(release),audit=digest(expected),installation=ident)
    files = [(root/'audit.json',expected),(root/'receipt.json',seal)]
    def verify():
        check(ident==persistence.identity(root,True),'INSTALLATION_CHANGED')
        for path,value in files:
            s3_cli.verify_file(path,value)
    if create and not all(s3_book.exists(path) for path,_ in files):
        check(not s3_book.exists(root.parent/p.ANCHOR) and not s3_book.exists(root/'journal')
              and not s3_book.exists(root/'preparation'),'PARTIAL_INSTALLATION')
        check(not s3_book.exists(files[1][0]),'PARTIAL_RECEIPT')
        for fault,name in [(None,'success'),('missing','missing')]:
            check(simulate(root,fault)==expected[name],'COMPATIBILITY')
        for path,value in files:
            campaign_offline.publish(path,value,stable)
    stable()
    verify()
    return verify
