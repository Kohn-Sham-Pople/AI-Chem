"""B3.19 Windows entry. Automatic actions can only audit, verify and project."""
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
                           ('15','b833ccbdf64f9b88d9d926051ffc9e86354d4029'),
                           ('16','fd3a016ce6638ffbd103a8a5797825d040aa6275'),
                           ('17','a216fe7fa124e52e69a06ff11eab7f1f1fe4150b'),
                           ('18','76c34c1c07b8bb68651a3863e7f6ec0bc5ada138')]:
        path = local/('AI-Chem-B4-B3-%s-src'%version)
        git = ['git','--no-optional-locks','-c','core.fsmonitor=false','-C',str(path)]
        if (path.resolve()!=path or subprocess.check_output(git+['rev-parse','HEAD']).strip().decode()!=commit
                or subprocess.check_output(git+['status','--porcelain','--untracked-files=all'])):
            raise SystemExit('HISTORICAL_SOURCE')
        roots.append(path/'scripts/windows')
        if version=='10':
            roots.extend([path/'agent_host',path/'src'])
    sys.path[:0] = list(map(str,[*roots,REPO/'scripts/windows']))

from ai_chem_agent import Stop, check, security
from ai_chem_agent.smoke_policy import digest
import campaign_offline
import s3_book as ledger
import s3_cli
import s318_cli as old
import s319_policy as p
import s319_archive as archive
import s319_book as engine
import s319_session as session
import s319_ui as ui


def publish(book,write):
    report = session.reconcile(book)

    def stable():
        check(session.reconcile(book)==report,'AUDIT_CHANGED')
    path = book.root/('result-'+digest(report)[:24]+'.json')
    if write:
        campaign_offline.publish(path,report,stable)
    s3_cli.verify_file(path,report)
    stable()
    return report


def installation(root,binding,stable,create,action):
    expected = dict(scope='MEMORY_ONLY',http=24,tools=8,sessions=4,grade='GRADED_PASS')
    view = dict(release=digest(binding),archive=binding['prior']['archive'],policy=p.PIN,
                matrix=p.MATRIX,installation=binding['installation'],settled=p.PAID,
                unresolved=p.PENDING,exposure=p.PRIOR,released=0,incident=binding['prior']['incident'],
                synthetic=expected,real_calls=0,authorization=False,operational_budget=0,live_dispatch='HOLD')
    receipt = dict(report=digest(view),release=digest(binding),installation=binding['installation'])
    items = [(root/'audit.json',view),(root/'receipt.json',receipt)]
    if create:
        check(action=='Audit' and {f.name for f in root.iterdir()}=={'installation'} and
              not ledger.exists(root.parent/p.ANCHOR),'INSTALLATION_CONFLICT')
        check(archive.simulate(root)==expected,'REHEARSAL')
        for path,data in items:
            campaign_offline.publish(path,data,stable)
    marker = root/'verified.json'
    seal = dict(receipt=digest(receipt),release=digest(binding),authorization=False)

    def guard():
        stable()
        for path,data in items:
            s3_cli.verify_file(path,data)
        if action not in ('Audit','Verify') or ledger.exists(marker):
            s3_cli.verify_file(marker,seal)
    guard()
    if action=='Verify':
        campaign_offline.publish(marker,seal,guard)
        guard()
    return guard,digest(seal)


def execute(action,head,tree,pin):
    check(os.name=='nt' and action in ('Audit','Verify','Wizard','Report')
          and all(re.fullmatch('[a-f0-9]{40}',v) for v in (head,tree))
          and (pin=='local' and action=='Wizard' or re.fullmatch('[a-f0-9]{64}',pin)),'ENTRY')
    import agent
    import s2_actions
    local = Path(os.environ['LOCALAPPDATA'])
    root = local/p.ROOT
    agent.confined(root)
    check(REPO==local/(p.ROOT+'-src'),'SOURCE_LOCATION')
    launch = root/'installation'
    if action=='Wizard':
        ledger.checked_directory(root)
        pin = ledger.read(launch)['audit']
    manifest = dict(head=head,tree=tree,audit=pin)
    owner = s2_actions.operator()

    def sources():
        campaign_offline.source(REPO,head,p.PARENT,tree)
        check(old.REPO==local/(p.old.ROOT+'-src') and
              old.previous.REPO==local/(p.old.old.ROOT+'-src'),'HISTORICAL_SOURCE')
        campaign_offline.source(old.REPO,p.PARENT,p.old.PARENT,p.TREE)
        campaign_offline.source(old.previous.REPO,p.old.PARENT,p.old.old.PARENT,p.old.TREE)
        old.previous.previous.sources(local,p.old.old.PARENT,p.old.old.TREE)
        check(owner==s2_actions.operator(),'OPERATOR_CHANGED')

    def load():
        clock = ledger.Clock()
        sources()
        p.policy()
        prior,activity,unchanged = archive.historical(local,owner,pin,clock)
        public = archive.public(prior)

        def stable():
            sources()
            unchanged()
            p.check_files()
            check(ledger.read(launch)==manifest,'INSTALLATION_CHANGED')
        create = not ledger.exists(root)
        if create:
            check(action=='Audit' and not ledger.exists(local/p.ANCHOR),'MISSING_INSTALLATION')
            security.create_private(root)
            ledger.append(launch,manifest)
        ledger.checked_directory(root)
        binding = engine.binding(root,prior,owner,head,tree,'operator')
        guard,stamp = installation(root,binding,stable,create,action)
        book = engine.Campaign(root,binding,guard,clock)
        book.activity = activity
        return book,public,stamp

    def export(book):
        result = publish(book,True)
        independent = subprocess.check_output(
            [sys.executable,'-I','-S','-B','-X','utf8',__file__,'Report',head,tree,pin],
            stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=300)
        check(independent.decode('ascii').strip()==digest(result),'REPORT_CHANGED')
        return result

    if action=='Wizard':
        window = ui.Window(lambda:load()[:2],export)
        window.app.mainloop()
        return
    book,public,stamp = load()
    if action=='Report':
        print(digest(publish(book,False)))
    else:
        if action=='Audit':
            ui.offline_click(book,public)
        print(action,'B318=SPENT_HOLD NEW=MEMORY_ONLY REAL_CALLS=0',
              'PUBLIC_MATCH='+str(len(public)),'SHA256='+stamp)


if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except (Exception,KeyboardInterrupt) as exc:
        print(ui.failure(exc))
        sys.exit(4)
