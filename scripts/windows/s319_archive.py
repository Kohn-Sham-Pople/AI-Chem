"""Read-only predecessor replay and public routing candidates. Never recover a secret."""
import re

from ai_chem_agent import check, security, personal, evidence
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
import s3_book as ledger
import s3_cli
import s315_csv as csv
import s318_cli as old
import s319_policy as p


def extend(prior,start,at,complete,incident):
    return dict(prior,incident=incident,complete=complete,
                ledger=[*prior['ledger'],[start,p.TOTAL]],
                reference=[*prior['reference'],[at,1652000]],
                models={m:prior['models'][m]+2*sum(p.tranches(m,p.INPUT)) for m in p.MODELS})


def consumed(book):
    check(type(book) is old.engine.Campaign and not book.memory,'B318_REQUIRED')
    auth = book.authority()
    rows = book.rows(auth)
    report = old.session.reconcile(book)
    check(report['tip']==digest(rows) and report['grant']==auth['id'] and report['consumed']
          and not report['revoked'] and report['disposition']=='HOLD'
          and report['stop']==dict(field='tool',reason='TOOL_ARGUMENTS',session=1,turn=1)
          and [r['kind'] for r in rows]=='reserve attempt response count reserve attempt response cost hold'.split()
          and rows[2]['status']==rows[6]['status']==200 and rows[3]['tokens']==641
          and rows[7]['usage']['inputs']==641 and rows[7]['usage']['outputs']==37
          and 'output_schema' in rows[7]['defaults'] and report['http']==2 and report['tools']==0
          and report['settled']==1652000 and not report['unresolved']
          and all(s['execution']=='NOT_SENT' for s in report['sessions'][1:]),'B318_INCIDENT')
    first = p.wire.Question('S4','S2',p.MODELS[0],1024).build()
    check(len(first.create)==3493 and rows[0]['binding']==first.binding and
          digest(report)==p.RESULT,'B318_RESULT')
    s3_cli.verify_file(book.root/('result-'+p.RESULT[:24]+'.json'),report)
    return extend(book.prior,auth['issued'],rows[5]['at'],rows[-1]['at'],dict(
        version='B3.18',spent=True,result=p.RESULT,tip=report['tip'],grant=auth['id'],
        model=p.MODELS[0],case='S2',turn=1,inputs=641,outputs=37,settled=1652000,
        tools=0,http=2,unsent=3,disposition='HOLD',reason='TOOL_ARGUMENTS',detail='UNKNOWN'))


def snapshot(book):
    records = {}
    for folder in (book.root,book.prep,book.log,book.anchor):
        ledger.checked_directory(folder)
        for path in folder.iterdir():
            if path in (book.prep,book.log):
                continue
            security.verify(path)
            check(path.stat().st_size<=131072,'B318_SIZE')
            records[str(path.relative_to(book.root.parent))] = p.sha256(path.read_bytes())
    return digest(records)


def historical(local,owner,pin,clock):
    p.old.policy()
    prior,unchanged = old.archive.historical(local,owner,pin,clock)
    activity = prior.pop('csv')
    root = local/p.old.ROOT
    binding = old.engine.binding(root,prior,owner,p.PARENT,p.TREE,'operator')
    verify,stamp = old.install(root,binding,unchanged,False)
    seal = dict(receipt=stamp,release=digest(binding),authorization=False)
    s3_cli.verify_file(root/'verified.json',seal)
    book = old.engine.Campaign(root,binding,verify,clock)
    book.activity = activity
    frozen = snapshot(book)
    current = consumed(book)
    book.check_activity(book.latest()[1])
    check(current['complete']<=clock.now(),'CLOCK_CHANGED')
    found = False
    for path in root.glob('review-*.json'):
        view = loads(path.read_bytes())
        at = old.archive.archive.sampled(view['projection'],prior['ledger'],prior['complete'],clock.now())
        expected = dict(receipt=stamp,activity=activity,projection=p.old.projection(prior,at),
                        alternatives=p.old.followup(prior,at))
        check(path.name=='review-'+digest(expected)+'.json','B318_REVIEW')
        s3_cli.verify_file(path,expected)
        found = True
    check(found,'B318_REVIEW')

    def stable():
        verify()
        p.old.check_files()
        check(snapshot(book)==frozen,'B318_CHANGED')
    stable()
    return dict(current,archive=digest([prior['archive'],frozen])),activity,stable


PUBLIC = (*personal.TARGET,'tracking')


def match(prior,name,value):
    check(name in PUBLIC and type(value) is str and value not in ('','?'),'TARGET_REQUIRED')
    if name=='tracking':
        check(evidence.tracking(value)==prior['tracking'],'KEY_LINK')
    else:
        check(personal.parse(name,value)==prior['target'][name],'TARGET_CHANGED')


def resolve(prior,candidates):
    chosen = {}
    for name in PUBLIC:
        values = set(candidates.get(name,[]))
        for value in values:
            match(prior,name,value)
        if len(values)==1:
            chosen[name] = values.pop()
    return chosen


def public(prior):
    # Original, hash-bound UTC exports were selected by bind_original().
    # The COST format has no API key display label. Never infer it from a project name.
    candidates = {name:set() for name in PUBLIC}
    pair = csv.explicit('WEEK')
    check(pair,'ORIGINAL_CSV')
    for path,fields in zip(pair,(csv.base.USAGE,csv.base.COST)):
        for rows in csv.old.days(csv.base.read(path),fields).values():
            for row in rows:
                for key,name in [('project_id','project'),('api_key_id','tracking'),
                                 ('organization_id','organization')]:
                    if row.get(key):
                        candidates[name].add(row[key])
    return resolve(prior,candidates)


def simulate(root):
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from types import SimpleNamespace
    from ai_chem_agent import boundary_check
    import s319_book as books
    import s319_flow
    import s319_session

    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        private = Path(temp)/'private'
        security.create_private(private)
        path = private/p.ROOT
        security.create_private(path)
        at = p.old.old.previous.week.END+5400
        fixture = extend(old.archive.archive.fixture(),at,at,at,dict(spent=True,synthetic=True))
        ctx = books.binding(path,fixture,'fixture','fixture','fixture','memory')
        book = books.Campaign(path,ctx,lambda:None,SimpleNamespace(now=lambda:at))
        book.activity = {}
        flow = s319_flow.Flow(book,None,{})
        for stage in s319_flow.STEPS:
            check(book.memory and flow.stage==stage,'MEMORY')
            flow.rehearse()
            result = flow.advance()
        check(result==s319_session.reconcile(book) and result['disposition']=='COMPLETE'
              and result['tools']==8 and result['http']==24 and not result['unresolved'],'REHEARSAL')
        return dict(scope='MEMORY_ONLY',http=24,tools=8,sessions=4,grade='GRADED_PASS')
