"""Replay the pinned operator lineage before deriving any monthly evidence."""
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from ai_chem_agent import check, security, persistence, boundary_check
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s3_book as ledger
import s3_cli
import s320_cli as old
import s321_policy as p

public = old.archive.public
VERSIONS = (p.old.old.old,p.old.old,p.old)
RESULTS = (p.old.old.RESULT,p.old.RESULT,p.RESULT)
EVENTS = dict(reserve=14,attempt=14,response=14,count=7,cost=7,tool_entry=4,tool=4,grade=2,complete=2,hold=1)


def snapshot(book):
    # Unlike B319, B320 has no preparation directory.
    records = {}
    for folder in (book.root,book.log,book.anchor):
        ledger.checked_directory(folder)
        for file in folder.iterdir():
            if file==book.log:
                continue
            identity = persistence.identity(file)
            check(file.stat().st_size<=131072,'B320_SIZE')
            records[identity] = sha256(file.read_bytes())
    return digest(records)


def timing(root,report):
    paths = list(root.glob('timing-*.json'))
    check(len(paths)==1,'B320_TIMING')
    path = paths[0]
    security.verify(path)
    raw = path.read_bytes()
    value = loads(raw)
    check(raw==canonical(value) and path.name=='timing-'+digest(value)[:24]+'.json'
          and set(value)=={'report','elapsed_ns','metrics_ns'} and value['report']==digest(report)
          and type(value['elapsed_ns']) is int and value['elapsed_ns']>0
          and type(value['metrics_ns']) is dict and 'publication' in value['metrics_ns'],'B320_TIMING')
    return digest(value)


def review(report,rows):
    check(len(rows)==69 and Counter(r['kind'] for r in rows)==EVENTS
          and rows[-1]['kind']=='hold' and all(r['status']==200 for r in rows if r['kind']=='response')
          and report['tip']==digest(rows),'B320_EVENTS')
    check(report['version']=='B3.20' and report['lane']=='operator' and report['consumed']
          and not report['revoked'] and report['disposition']=='HOLD'
          and (report['http'],report['tools'])==(14,4)
          and (report['settled'],report['unresolved'],report['released_prior'])==(33130000,0,0)
          and (report['combined_paid'],report['combined_pending'],report['exposure'])==(p.PAID,p.PENDING,p.PRIOR)
          and report['external_bill']=='NOT_VERIFIED','B320_COST')
    sessions = report['sessions']
    check(tuple((x['model'],x['case']) for x in sessions)==p.old.ORDER and
          [x['settled'] for x in sessions]==[6512000,24944000,1674000,0],'B320_ORDER')
    for x in sessions[:2]:
        check(x['execution']=='COMPLETE' and x['evaluation']=='GRADED_PASS'
              and x['citation']=='VERIFIED' and x['grade_source']=='RECORDED' and x['late_local'] is False
              and x['http']==6 and x['arguments_verified']==x['evidence_verified']==2,'B320_S2')
    sol,astra = sessions[2:]
    stop,diag = report['stop'],sol['diagnostic']
    check(sol['execution']=='PARTIAL' and sol['evaluation']=='UNAVAILABLE' and sol['http']==2
          and sol['evidence_verified']==sol['arguments_verified']==0 and astra['execution']=='NOT_SENT'
          and astra['http']==0 and (stop['session'],stop['turn'],stop['reason'],stop['field'])==
          (3,1,'VIEW_VALUE','evaluation') and diag['comparison']=='WRONG' and diag['path']=='view'
          and diag['expected']==['string','OBSERVED_JOBS'] and diag['observed']==['string','CALCULATIONS'],
          'B320_VIEW')


def certificates(version,origin,report,rows):
    """Input has already passed the corresponding release replay and exact digest checks."""
    prefix = {18:2,19:6,20:14}[version]
    check(len(report['sessions'])==4 and report['consumed'] is True
          and origin['version']==version and origin['result']==digest(report) and not report['revoked'] and not report['unresolved']
          and report['disposition']=='HOLD' and rows[-1]['kind']=='hold'
          and report['grant']==origin['grant'] and digest(rows)==origin['tip']==report['tip']
          and report['http']==prefix and report['reserved']==p.old.TOTAL,'S4_SPENT')
    for kind in ('reserve','attempt','response'):
        check([r['seq'] for r in rows if r['kind']==kind]==list(range(prefix)),'S4_PREFIX')
    result = []
    for i,(item,allocation) in enumerate(zip(report['sessions'],p.old.allocations())):
        check(item['model']==allocation['model'] and item['case']==allocation['case']
              and item['reserved']==sum(allocation['turns']),'S4_ALLOCATION')
        # All three old senders are serial, start at seq=0 and persist reserve then attempt
        # on both chains before the transport. An entire untouched suffix is required.
        empty = (i*6>=prefix and not any(r.get('seq',-1)>=i*6 for r in rows)
                 and item['execution']=='NOT_SENT' and item.get('send_state','NOT_SENT')=='NOT_SENT'
                 and item['http']==item['pending']==item['overrun']==item['settled']==0
                 and not any(item[k] for k in ('counts','usage','selected','count_us','generation_us',
                                                'evidence_verified','arguments_verified')))
        if empty:
            result.append(dict(origin=digest(origin),version=version,index=i,model=item['model'],
                               case=item['case'],status=item['execution'],allocated=item['reserved'],
                               month=p.month(origin['issued']),empty=True))
    return result


def allocations(local,prior):
    origins,proofs = [],[]
    for version,policy,expected in zip((18,19,20),VERSIONS,RESULTS):
        root,anchor = local/policy.ROOT,local/policy.ANCHOR
        log = root/'journal'
        path = root/('result-'+expected[:24]+'.json')
        security.verify(path)
        raw = path.read_bytes()
        check(sha256(raw)==expected,'S4_REPORT')
        report = loads(raw)
        check(raw==canonical(report) and report['lane']=='operator','S4_REPORT')
        grant = ledger.read(anchor/'started')
        check(grant==ledger.read(log/'started') and grant['id']==report['grant'],'S4_GRANT')
        rows = [ledger.read(f) for f in sorted(log.glob('e*'))]
        origin = dict(version=version,installation=persistence.identity(root,True),grant=grant['id'],
                      result=expected,tip=report['tip'],issued=grant['issued'],
                      matrix=policy.MATRIX,tracking=prior['tracking'])
        proofs.extend(certificates(version,origin,report,rows))
        origins.append(origin)
    return origins,proofs


def extend(prior,at,reference,end,incident,origins,proofs):
    return dict(prior,previous=[prior['previous'],prior['incident']],incident=incident,
                ledger=[*prior['ledger'],[at,p.old.TOTAL]],complete=end,
                reference=[*prior['reference'],*reference],origins=origins,certificates=proofs,
                models={m:prior['models'][m]+2*sum(p.tranches(m,p.INPUT)) for m in p.MODELS})


def archived_matrices():
    earlier,current = p.old.old,p.old
    for policy in (earlier,current):
        check(canonical(policy.check_files())==canonical(policy.specification()),'ARCHIVED_POLICY')
    sealed = loads(earlier.artifact('matrix.json',earlier.MATRIX))
    check(sealed['parent_matrix']==earlier.old.MATRIX and
          loads(current.artifact('matrix.json',current.MATRIX))==
          dict(sealed,version='B3.20',parent_matrix=earlier.MATRIX,sample=3),'ARCHIVED_MATRIX')


def replay_b319(local,owner,pin,clock):
    # B319's policy() sends all four synthetic sessions. Verify its immutable
    # inputs instead, then run its original installation, authority and row replay.
    archived_matrices()
    cli = old.old
    policy = old.p
    prior,activity,unchanged = cli.archive.historical(local,owner,pin,clock)
    root = local/policy.old.ROOT
    ctx = cli.engine.binding(root,prior,owner,policy.PARENT,policy.TREE,'operator')
    check(cli.ledger.read(root/'installation')==dict(head=policy.PARENT,tree=policy.TREE,audit=pin),
          'B319_INSTALLATION')
    guard,_ = cli.installation(root,ctx,unchanged,False,'Report')
    book = cli.engine.Campaign(root,ctx,guard,clock)
    book.activity = activity
    frozen = cli.archive.snapshot(book)
    current = old.archive.consumed(book)
    check(current['complete']<=clock.now(),'CLOCK_CHANGED')

    def stable():
        guard()
        policy.old.check_files()
        check(cli.archive.snapshot(book)==frozen and not book.revoked(),'B319_CHANGED')
    stable()
    return dict(current,archive=digest([prior['archive'],frozen])),stable


def historical(local,owner,pin,clock):
    prior,unchanged = replay_b319(local,owner,pin,clock)
    root = local/p.old.ROOT
    ctx = old.engine.binding(root,prior,owner,p.PARENT,p.TREE,'operator')
    manifest = dict(head=p.PARENT,tree=p.TREE,audit=pin)

    def stable():
        unchanged()
        check(ledger.read(root/'installation')==manifest,'B320_INSTALLATION')
    guard,_ = old.install(root,ctx,stable,'Report',False)
    book = old.engine.Campaign(root,ctx,guard,clock)
    frozen = snapshot(book)
    auth = book.authority()
    check(ledger.read(book.anchor/'claim')['form']['fields']['wrong']=='STOP','B320_DECISION')
    rows = book.rows(auth)
    report = old.session.reconcile(book)
    check(auth['id']==report['grant'] and digest(rows)==p.TIP and digest(report)==p.RESULT,'B320_RESULT')
    s3_cli.verify_file(root/('result-'+p.RESULT[:24]+'.json'),report)
    stamp = timing(root,report)
    review(report,rows)
    origins,proofs = allocations(local,prior)
    attempts = [r['at'] for r in rows if r['kind']=='attempt' and r['seq']%2]
    charges = [r['amount'] for r in rows if r['kind']=='cost']
    incident = dict(version='B3.20',spent=True,result=p.RESULT,tip=p.TIP,grant=auth['id'],timing=stamp,
                    reason='VIEW_VALUE',diagnostic='WRONG',grade='UNAVAILABLE',settled=report['settled'],
                    http=14,tools=4,disposition='HOLD')
    current = extend(prior,auth['issued'],list(map(list,zip(attempts,charges))),rows[-1]['at'],
                     incident,origins,proofs)
    check(current['complete']<=clock.now(),'CLOCK_CHANGED')
    check(len(attempts)==len(charges)==7 and
          [o['issued'] for o in origins]==[at for at,_ in current['ledger'][-3:]] and
          len({o['installation'] for o in origins})==len({o['grant'] for o in origins})==3,
          'ORIGIN_CHAIN')
    current.update(archive=digest([prior['archive'],frozen]),s2=report['sessions'][:2])

    def verify():
        guard()
        p.old.check_files()
        check(snapshot(book)==frozen and not book.revoked(),'B320_CHANGED')
    verify()
    return current,verify


def fixture(at):
    """Invented, memory-only certificates cannot pass the operator lineage replay."""
    seed = old.archive.old.archive.old.archive.archive.fixture()
    first = old.archive.old.archive.extend(seed,at,at,at,dict(spent=True,synthetic=True))
    second = old.archive.extend(first,at,[at]*3,at,dict(spent=True,synthetic=True))
    tracking = digest('fixture')
    origins,proofs = [],[]
    for index,policy in enumerate(VERSIONS):
        source = dict(version=index+18,installation=digest(['fixture',index]),grant=digest(['grant',index]),
                      matrix=policy.MATRIX,tip=digest(['tip',index]),result=digest(['test',index]),
                      issued=at,tracking=tracking)
        origins.append(source)
        for i,(model,case) in enumerate(policy.ORDER):
            if i>(2 if index==2 else 0):
                proofs.append(dict(version=index+18,index=i,model=model,case=case,status='NOT_SENT',
                                   origin=digest(source),allocated=sum(p.tranches(model,p.INPUT)),
                                   month=p.month(at),empty=True))
    data = extend(second,at,[[at,v] for v in (6512000,24944000,1674000)],at,
                  dict(spent=True,synthetic=True,grant=origins[-1]['grant'],result=origins[-1]['result']),
                  origins,proofs)
    data.update(tracking=tracking,archive=digest(origins),s2=[
        dict(model=m,case='S2',execution='COMPLETE',evaluation='GRADED_PASS',http=6,
             evidence_verified=2,arguments_verified=2,citation='VERIFIED',grade_source='RECORDED',
             settled=v,pending=0,late_local=False) for m,v in zip(p.MODELS,(6512000,24944000))])
    return data


def simulate(root):
    import s321_book as books
    from s321_console import Console
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        private = Path(temp)/'private'
        security.create_private(private)
        path = private/p.ROOT
        security.create_private(path)
        at = p.old.old.old.old.previous.week.END+5400
        ctx = books.binding(path,fixture(at),'fixture','fixture','fixture','memory')
        book = books.Campaign(path,ctx,lambda:None,SimpleNamespace(now=lambda:at))
        result = Console(book,{}).simulate()
        check(result['disposition']=='COMPLETE' and result['http']==12 and result['tools']==4
              and not result['unresolved'] and all(s['evaluation']=='GRADED_PASS'
              for s in result['sessions']),'MEMORY_ONLY')
