"""Replay the original installations before admitting a new read-only baseline."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from ai_chem_agent import boundary_check, check, persistence, security
from ai_chem_agent.smoke_policy import digest
import campaign_offline
import s3_book
import s3_cli
import s39_incident
import s312_archive as source
import s312_engine
import s313_cli
import s313_replay
import s313_sol
import s314_engine as engine
import s314_policy as p
import s314_week


def historical(local,owner,pin):
    prior,seals,unchanged = source.historical(local,owner,pin)
    root = local/p.previous.ROOT
    binding = source.binding(root,'operator',p.parent.PARENT,p.parent.TREE,owner,prior,seals)
    verify = source.acceptance(root,binding,unchanged,False)
    old = s312_engine.Independent(root,binding,verify,s3_book.Clock())
    before = s39_incident.snapshot(old)
    folder = local/p.parent.ROOT
    report = s313_replay.review(old,folder,dict(head=p.PARENT,tree=p.TREE))
    s313_cli.publish(folder,'Compare',report,unchanged)
    stamps = [persistence.identity(folder/name) for name in ('receipt.json','sol-review.json')]
    rows = old.rows(old.authority())
    check(digest(rows)==report['historical']['tip'],'ORIGINAL_TIP')
    csv,stable_csv = s314_week.inspect(prior)
    check(csv['reference']==rows[7]['reference_nusd'],'SOL_REFERENCE')
    sample = dict(attempt=rows[5]['at'],reply=rows[6]['at'],spent=True,comparison=csv['status'],
                  **{k:report['historical']['nusd'][k] for k in ('pending','exposure','reference_only')})
    sample['reference'] = sample.pop('reference_only')
    def stable():
        unchanged()
        stable_csv()
        check(before==s39_incident.snapshot(old),'B312A_CHANGED')
        check(stamps==[persistence.identity(folder/name) for name in ('receipt.json','sol-review.json')],
              'B313_CHANGED')
        s313_cli.publish(folder,'Compare',report,lambda:None)
    stable()
    return dict(prior,sample=sample,shift=csv,original=digest([seals,stamps,digest(report)])),stable


def binding(root,lane,head,tree,owner,prior):
    return dict(lane=lane,head=head,tree=tree,operator=owner,policy=p.PIN,text=p.TEXT,
                installation=persistence.identity(root,True),prior=prior,event=digest(prior))


def simulate(root):
    # Independent synthetic history and clock. No authority survives this context.
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        path = Path(temp)/'private'
        security.create_private(path)
        prior = source.parent.fixture()
        at = p.old.DAYS[-1]+60000
        prior.update(sample=dict(attempt=at,reply=at+1,spent=True,pending=p.PENDING,
                     exposure=p.PRIOR,reference=1272000,comparison='ARITHMETIC_MATCH_ONLY'))
        context = binding(path,'memory','fixture','fixture','fixture',prior)
        clock = SimpleNamespace(now=lambda:1800000000)
        book = engine.Sample(path,context,lambda:None,clock)
        book.refresh(p.observation(clock.now(),dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE',
                     'NOT_VISIBLE','ENFORCED 202701 0.50 REMAINING 0.494216'))
        book.step('review',book.decide)
        book.step('practice',book.decide)
        book.adopt()
        book.issue()
        peer = s313_sol.Witness()
        result = engine.run(book,peer)
        check(result==engine.reconcile(book) and result['disposition']=='COMPLETE'
              and len(peer.sent)==result['http_attempts']==4 and result['tools']==1
              and result['models'][p.SOL]['grade']=='GRADED_PASS'
              and result['settled_nusd']==6648000,'REHEARSAL')
        return dict(scope='MEMORY_ONLY',http=4,tools=1,grade='GRADED_PASS',settled=6648000)


def acceptance(root,context,stable,create):
    old = context['prior']
    report = dict(scope='OFFLINE_ONLY',release=digest(context),installation=context['installation'],
                  policy=p.PIN,text=p.TEXT,original=old['original'],comparison=old['shift'],
                  previous='SPENT_HOLD_UNAVAILABLE',pending=p.PENDING,exposure=p.PRIOR,settled=6682000,
                  released=0,external_bill='NOT_VERIFIED',model='LIMIT_MODEL',shortage=34006000,
                  proposal=p.CAP,combined_risk=p.PRIOR+p.TOTAL,stage=450560000,campaign=734720000,
                  synthetic=dict(scope='MEMORY_ONLY',http=4,tools=1,grade='GRADED_PASS',settled=6648000),
                  real_calls=0,authorization=False,operational_budget=0,live_dispatch='HOLD')
    receipt = dict(report=digest(report),release=digest(context),installation=context['installation'])
    files = [(root/'audit.json',report),(root/'receipt.json',receipt)]
    if create and not all(s3_book.exists(path) for path,_ in files):
        check(not s3_book.exists(root.parent/p.ANCHOR) and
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
