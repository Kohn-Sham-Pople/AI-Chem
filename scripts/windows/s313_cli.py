"""Read-only B3.12a replay and separate B3.13 Windows acceptance."""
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
    ten,eleven,twelve = (local/('AI-Chem-B4-B3-%s-src'%i) for i in ('10','11','12a'))
    for path,commit in [(ten,'6dca870596a51fba063d9d9f46ca478f7bca92fe'),
                        (eleven,'e8b0a8d21a990ec007a293d46bb967c8fbd1912f'),
                        (twelve,'ae7556a27545e16e9c34273023c975896ebc9f37')]:
        git = ['git','--no-optional-locks','-c','core.fsmonitor=false','-C',str(path)]
        if (path.resolve()!=path or subprocess.check_output(git+['rev-parse','HEAD']).strip().decode()!=commit
                or subprocess.check_output(git+['status','--porcelain','--untracked-files=all'])):
            raise SystemExit('HISTORICAL_SOURCE')
    sys.path[:0] = list(map(str,[ten/'scripts/windows',ten/'agent_host',ten/'src',
                                 eleven/'scripts/windows',twelve/'scripts/windows',REPO/'scripts/windows']))

from ai_chem_agent import Stop, check, persistence, security
from ai_chem_agent.smoke_policy import digest
import campaign_offline
import s3_book
import s3_cli
import s39_incident
import s312_archive as archive
import s312_engine as engine
import s313_policy as p
import s313_replay as audit

ACTIONS = ('Audit','Verify','Export','Compare')


def publish(root,action,report,stable):
    check(action in ACTIONS,'ACTION')
    receipt = dict(version='B3.13',report=digest(report),release=report['release'],
                   installation=report['installation'],live_dispatch='HOLD')
    files = [(root/'receipt.json',receipt),(root/'sol-review.json',report)]
    names = [path.name for path,_ in files]
    def checked():
        stable()
        check(persistence.identity(root,True)==receipt['installation'],'AUDIT_INSTALLATION')
    checked()
    found = {f.name for f in root.iterdir()}
    check(found in (set(),{names[0]},set(names)),'AUDIT_FILES')
    for index,(path,value) in enumerate(files):
        if action==('Audit','Export')[index]:
            campaign_offline.publish(path,value,checked)
        if not index:
            s3_cli.verify_file(path,value)
    checked()
    final = {f.name for f in root.iterdir()}
    check(final==set(names) or (final=={names[0]} and action in ('Audit','Verify')
                                 and names[1] not in found),'AUDIT_FILES')
    for path,value in files:
        if path.name in final:
            s3_cli.verify_file(path,value)


def execute(action,head,tree,audit_pin):
    import agent
    import s2_actions
    check(os.name=='nt' and action in ACTIONS and all(re.fullmatch('[a-f0-9]{40}',v)
          for v in (head,tree)) and re.fullmatch('[a-f0-9]{64}',audit_pin),'ENTRY')
    local = Path(os.environ['LOCALAPPDATA'])
    root,history = local/p.ROOT,local/p.prior.ROOT
    source = local/(p.prior.ROOT+'-src')
    check(REPO==local/(p.ROOT+'-src') and Path(archive.__file__).resolve().parents[2]==source,
          'SOURCE_LOCATION')
    agent.confined(root)
    owner = s2_actions.operator()

    def sources():
        campaign_offline.source(REPO,head,p.PARENT,tree)
        campaign_offline.source(source,p.PARENT,p.prior.SOURCE_PARENT,p.TREE)
        campaign_offline.source(archive.parent.REPO,p.prior.PARENT,p.prior.old.PARENT,p.prior.TREE)
        check(owner==s2_actions.operator(),'OPERATOR_CHANGED')

    sources()
    prior,seals,unchanged = archive.historical(local,owner,audit_pin)
    release = archive.binding(history,'operator',p.PARENT,p.TREE,owner,prior,seals)
    verify = archive.acceptance(history,release,unchanged,False)
    book = engine.Independent(history,release,verify,s3_book.Clock())
    before = s39_incident.snapshot(book)

    def stable():
        sources()
        unchanged()
        p.policy()
        check(before==s39_incident.snapshot(book),'SOL_CHANGED')

    if not s3_book.exists(root):
        check(action=='Audit','MISSING_AUDIT')
        security.create_private(root)
    report = audit.review(book,root,dict(head=head,tree=tree))
    publish(root,action,report,stable)
    print(action,'B312A=SPENT ORIGINAL=HOLD HISTORICAL_HTTP=2 ORIGINAL_GRADE=UNAVAILABLE',
          'SYNTHETIC_HTTP=4 SYNTHETIC_TOOLS=1 SYNTHETIC_GRADE=GRADED_PASS',
          'PENDING_NUSD=125440000 EXPOSURE_NUSD=132122000 REAL_CALLS=0 LIVE_DISPATCH=HOLD',
          'SHA256='+digest(report))


if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except (Exception,KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc,Stop) else type(exc).__name__
        print(code if re.fullmatch('[A-Z0-9_]{1,64}',code) else 'LOCAL_CHECK')
        sys.exit(4)
