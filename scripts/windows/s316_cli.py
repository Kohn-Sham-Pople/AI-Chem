"""B3.16 Windows offline export and independent verification. No operator actions."""
import os
from pathlib import Path
import re
import subprocess
import sys

REPO = Path(__file__).resolve().parents[2]
if __name__=='__main__':
    if not (os.name=='nt' and sys.flags.isolated and sys.flags.no_site and
            sys.flags.dont_write_bytecode and sys.flags.utf8_mode):
        raise SystemExit('ISOLATION_REQUIRED')
    local = Path(os.environ['LOCALAPPDATA'])
    roots = []
    for version,commit in [('10','6dca870596a51fba063d9d9f46ca478f7bca92fe'),
                           ('11','e8b0a8d21a990ec007a293d46bb967c8fbd1912f'),
                           ('12a','ae7556a27545e16e9c34273023c975896ebc9f37'),
                           ('13','e233c709feac8ea7cfe6482bc08b030d3ac01904'),
                           ('14','d2a372a7643531df1d53c4cb7368add56d014ae0'),
                           ('15','b833ccbdf64f9b88d9d926051ffc9e86354d4029')]:
        path = local/('AI-Chem-B4-B3-%s-src'%version)
        git = ['git','--no-optional-locks','-c','core.fsmonitor=false','-C',str(path)]
        if (path.resolve()!=path or subprocess.check_output(git+['rev-parse','HEAD']).strip().decode()!=commit
                or subprocess.check_output(git+['status','--porcelain','--untracked-files=all'])):
            raise SystemExit('HISTORICAL_SOURCE')
        roots.append(path/'scripts/windows')
        if version=='10':
            roots.extend([path/'agent_host',path/'src'])
    sys.path[:0] = list(map(str,[*roots,REPO/'scripts/windows']))

from ai_chem_agent import Stop, check, persistence, security
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
import campaign_offline
import s3_book as ledger
import s3_cli
import s315_cli as last
import s316_csv as exports
import s316_gate as gate
import s316_history as history
import s316_matrix as matrix

STAGE = 'Entry'


def sources(local,head,tree):
    p = last.p
    hist = p.parent
    previous = last.previous
    for repo,name,tip,parent,version in (
            (REPO,gate.ROOT,head,gate.PARENT,tree),
            (last.REPO,p.ROOT,gate.PARENT,p.PARENT,gate.TREE),
            (previous.REPO,hist.ROOT,p.PARENT,hist.PARENT,p.TREE),
            (previous.archive.s313_cli.REPO,hist.parent.ROOT,hist.PARENT,hist.parent.PARENT,hist.TREE),
            (previous.s312_cli.REPO,hist.previous.ROOT,hist.parent.PARENT,hist.previous.SOURCE_PARENT,hist.parent.TREE),
            (previous.archive.source.parent.REPO,hist.old.ROOT,hist.previous.PARENT,hist.old.PARENT,hist.previous.TREE)):
        check(repo==local/(name+'-src'),'HISTORICAL_SOURCE')
        campaign_offline.source(repo,tip,parent,version)


def publish(root,action,release,report,prior,expected,comparison,clock,guard):
    global STAGE
    STAGE = 'Rehearsal'
    check(action in ('Export','Verify'),'OFFLINE_ONLY')
    new = not ledger.exists(root)
    if new:
        check(action=='Export','INSTALLATION_MISSING')
        observed = matrix.rehearsal()
        check(digest(observed)==digest(expected),'MATRIX_CHANGED')
        guard()
        security.create_private(root)
    identity = persistence.identity(root,True)
    actual = dict(release=release,installation=identity,s3=digest(report),
                  matrix=gate.MATRIX,policy=gate.PIN,text=gate.TEXT)
    # This baseline is anchored to the last completed attempt, never to today's clock.
    last_at = report['events'][-1]['complete']
    baseline = gate.project(report,prior,expected,last_at)
    files = {'s3-audit.json':report,'s4-rehearsal.json':expected,'s4-entry.json':baseline}
    receipt = dict(actual,entry=digest(baseline),rehearsal=digest(expected),authorization=False,
                   live_dispatch='HOLD',operational_budget=0)
    files['receipt.json'] = receipt

    def stable():
        guard()
        check(persistence.identity(root,True)==identity,'INSTALLATION_CHANGED')

    STAGE = 'EntryReview'
    now = clock.now()
    current = gate.project(report,prior,expected,now)
    view = dict(receipt=digest(receipt),csv=comparison,projection=current)
    name = 'review-'+digest(view)+'.json'
    found = {x.name for x in root.iterdir()}
    if not new:
        check(set(files)<found,'INCOMPLETE_INSTALLATION')
        for key,body in files.items():
            s3_cli.verify_file(root/key,body)
        # Older projections are append-only snapshots. Never use them as current evidence.
        for key in found-set(files):
            check(re.fullmatch(r'review-[a-f0-9]{64}\.json',key),'UNKNOWN_ARTIFACT')
            path = root/key
            security.verify(path)
            check(path.stat().st_size<=131072,'REVIEW_SIZE')
            past = loads(path.read_bytes())
            check(key=='review-'+digest(past)+'.json' and past['receipt']==digest(receipt)
                  and past['projection']['prior']['kst_day']<=current['prior']['kst_day']
                  and past['projection']['live_eligible'] is False,'REVIEW_CHANGED')
            s3_cli.verify_file(path,past)
    else:
        check(not found,'INSTALLATION_CONFLICT')
    STAGE = action
    files[name] = view
    if action=='Export':
        for filename,body in files.items():
            if filename not in found:
                campaign_offline.publish(root/filename,body,stable)
    stable()
    check({x.name for x in root.iterdir()}==found.union(files),'REVIEW_CONFLICT')
    for filename,body in files.items():
        s3_cli.verify_file(root/filename,body)
    check(current==gate.project(report,prior,expected,clock.now()),'WINDOW_CHANGED')
    return view


def execute(action,head,tree,pin):
    global STAGE
    import agent
    import s2_actions
    check(os.name=='nt' and action in ('Export','Verify')
          and all(re.fullmatch('[a-f0-9]{40}',v) for v in (head,tree))
          and re.fullmatch('[a-f0-9]{64}',pin),'OFFLINE_ONLY')
    STAGE = 'Source'
    local = Path(os.environ['LOCALAPPDATA'])
    root = local/gate.ROOT
    agent.confined(root)
    owner = s2_actions.operator()
    sources(local,head,tree)
    expected = gate.artifacts()
    STAGE = 'History'
    report,prior,state,unchanged = history.historical(local,owner,pin)
    STAGE = 'CSV'
    comparison,csv_guard = exports.optional(prior,state,report['events'][-2:])

    def guard():
        sources(local,head,tree)
        check(owner==s2_actions.operator(),'OPERATOR_CHANGED')
        unchanged()
        csv_guard()

    release = digest([owner,head,tree,pin,gate.PIN,gate.MATRIX])
    view = publish(root,action,release,report,prior,expected,comparison,ledger.Clock(),guard)
    print(action,'S3='+report['status'],'ATTEMPTS='+str(report['attempts']),
          'EXPOSURE='+str(report['combined']['exposure']),'CSV='+comparison['status'],
          'S4_MEMORY=48/16 S4_LIVE=HOLD REAL_CALLS=0 RECEIPT='+view['receipt'],'SHA256='+digest(view))


if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except (Exception,KeyboardInterrupt) as exc:
        reason = str(exc) if isinstance(exc,Stop) else type(exc).__name__
        print(STAGE+'_'+(reason if re.fullmatch('[A-Z0-9_]{1,64}',reason) else 'LOCAL_CHECK'))
        sys.exit(4)
