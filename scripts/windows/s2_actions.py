"""One Windows S2 installation. Strict and managed decisions use distinct entry points."""
import os
import subprocess
import sys
import time

from ai_chem_agent import Stop, check, count_only, persistence, risk, s2
from ai_chem_agent import operations, boundary_check, incident, settlement
from ai_chem_agent.operations import verify_local
from ai_chem_agent.readiness import observe_offline, publish
from ai_chem_agent.security import verify, write_new
from ai_chem_agent.smoke_policy import S2Grant, digest, scope
from ai_chem_agent.smoke_report import reconcile
from ai_chem_agent.smoke_secret import S2Channel
from ai_chem_agent.smoke_store import Journal
from ai_chem_agent.smoke_wire import Replica
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.config import loads
from smoke_actions import load_grant

WIN = os.name=='nt'
ROOT = 'AI-Chem-B3-C-1'
B4 = 'AI-Chem-B4-A'
B33_CODE = '36274c9ad3a36bbdbb0704df7178f5209d13cb4d42d03a99e8b45155299bbd27'
B33_TREE = '150450e63cdcad85a61fad69075f3f2eae808900'
B33_REPORT = 's2-d3deaf16c9dcfb7acc0119bc.json'
C1 = '45a7bde09ed963610c913ec351476ebc013f8eab'
BASE = 'd58e5f0d08de72a23d8676c6f7898421ae78714d'


B2_REPORT = 's2-8aebca55a441ed1ba3bb6014.json'


def prior_report(path,previous,examples,dry,live,normal,over,*,b3=False):
    verify(path.parent,directory=True,root=True)
    verify(path)
    check((b3 or path.name==B2_REPORT) and path.stat().st_size<=2**21,'PRIOR_CHANGED')
    raw = path.read_bytes()
    report = loads(raw)
    check(raw==canonical(report) and path.name=='s2-'+digest(report)[:24]+'.json'
          and report['installation_receipts']=='PASS' and report['live_dispatch']=='HOLD'
          and not report['budget_nusd'] and not report['approval_verified']
          and report['boundary']==examples and report['synthetic']==s2.review(dry)
          and report['live']==s2.review(live)
          and report['risk']['examples']=={'risk-offline':risk.summary(normal),
                                            'overspend-offline':risk.summary(over)}
          and report['personal']['decisions']==0 and report['personal']['evidence']['record']=='MISSING'
          and report['personal']['active'] is False,'PRIOR_CHANGED')
    if b3:
        check(report['plan']['release']==operations.B31_PARENT
              and report['plan']['matrix']==operations.S2_MATRIX
              and not report['residual']['decisions'] and not report['residual']['active']
              and report['residual']['evidence']['record']=='MISSING'
              and report['residual']['evidence']['policy_digest']==operations.b3.PIN
              and report['residual']['evidence']['policy_text']==operations.b3.TEXT,'PRIOR_CHANGED')
    return digest([previous,digest(report)])


def history(root):
    """Read predecessor installations in place. Never import a prior authority."""
    check(root.name in (ROOT,B4,operations.ROOT,operations.RECOVERY_ROOT,operations.RESUME_ROOT,operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT),'VERSIONED_ROOT')
    a,c = root.with_name('AI-Chem-B3-A'),root.with_name('AI-Chem-B3-C')
    for old in (a,c):
        persistence.native_locations(old)
    s1 = count_only.prior_s1(a)
    ctx = scope(BASE)
    ctx.update(policy='ei-c2-b3-c-1',code='77bb6ca450f9682fc017d7d39ec5e9c44a3f324c0511b7dda0d080fa95df9554')
    check(digest(ctx)=='81fb3e179c2d8cde998b11112ba5fd72d26259494f9e45e0cf94d66027feacd1','PRIOR_RELEASE')
    marker = persistence.marker(c,ctx,('offline','live'),readonly=True)
    receipts = persistence.continuity(c,marker,'PersistenceStatus')
    check(receipts[0]=='PASS','PRIOR_RECEIPTS')
    dry,live = [reconcile(Journal(c/k,ctx,readonly=True)) for k in ('offline','live')]
    check(dry['full_replay'] and dry['disposition']=='COMPLETE' and not live['steps'],'PRIOR_INCOMPLETE')
    previous = digest([s1,marker,receipts,dry['audit_tip'],live['audit_tip']])
    if root.name==ROOT:
        return dict(s1=s1,release=BASE,evidence_digest=previous)
    old = root.with_name(ROOT)
    persistence.native_locations(old)
    seal = old/'state'/'s2-prior.json'
    verify(seal)
    check(seal.read_bytes()==canonical(previous),'PRIOR_CHANGED')
    ctx = scope(C1)
    ctx.update(policy='ei-c2-b3-c1-1',code='7947a2dcac935adefacddac8ba41cdc67e84239f8fb7a38c165332887311ce14')
    check(digest(ctx)=='83791da304d80d60b821a35881a5d43b3acb09c503e47658559859b453ea47d2','PRIOR_RELEASE')
    lanes = ('offline','live','s2-offline')
    marker = persistence.marker(old,ctx,lanes,readonly=True)
    receipts = persistence.continuity(old,marker,'PersistenceStatus')
    dry,live,fixture = [Journal(old/k,ctx,readonly=True) for k in lanes]
    report = s2.review(fixture)
    check(receipts[0]=='PASS' and reconcile(dry)['full_replay'] and not live.read().steps
          and not os.path.lexists(old/'state'/'s2-consumed')
          and report['disposition']=='COMPLETE' and report['totals']['settled_nusd']==29836800,
          'PRIOR_INCOMPLETE')
    previous = digest([previous,marker,receipts,dry.read().tip,live.read().tip,report['audit_tip']])
    if root.name==B4:
        return dict(s1=s1,release=C1,evidence_digest=previous)
    old = root.with_name(B4)
    persistence.native_locations(old)
    seal = old/'state'/'s2-prior.json'
    verify(seal)
    check(seal.read_bytes()==canonical(previous),'PRIOR_CHANGED')
    ctx = scope(operations.BASE)
    ctx.update(policy='ei-c2-b4-a-1',code='2b01a402f1b2f8ed7c0317c2dd536f740b68520b75529a084b6e3278a64d63fb')
    check(digest(ctx)=='7e391a115f185412b5632734c72a18e988c6fcae1893094b2c99a6ceca93b01a','PRIOR_RELEASE')
    lanes += risk.RISK_LANES
    marker = persistence.marker(old,ctx,lanes,readonly=True)
    receipts = persistence.continuity(old,marker,'PersistenceStatus')
    journals = [Journal(old/k,ctx,readonly=True) for k in lanes]
    dry,live,fixture,normal,over = journals
    a,b = risk.summary(normal),risk.summary(over)
    check(receipts[0]=='PASS' and reconcile(dry)['full_replay'] and not live.read().steps
          and not os.path.lexists(old/'state'/'s2-consumed')
          and s2.review(fixture)['disposition']=='COMPLETE' and a['disposition']=='COMPLETE'
          and a['totals']['settled_nusd']==29836800 and b['incident']=='OVER_LIMIT'
          and b['totals']['total_provider_requests']==4
          and b['totals']['incident_exposure_nusd']==30640000,'PRIOR_INCOMPLETE')
    previous = digest([previous,marker,receipts,[j.read().tip for j in journals]])
    old = root.with_name('AI-Chem-B4-B1')
    persistence.native_locations(old)
    seal = old/'state'/'s2-prior.json'
    verify(seal)
    check(seal.read_bytes()==canonical(previous),'PRIOR_CHANGED')
    ctx = scope(operations.PARENT)
    ctx.update(policy='ei-c2-b4-b1-1',code='b702af16498678cd28615ab808dc4d08ec79b4cb06bd135cbd1fc0f35afc8316')
    check(digest(ctx)=='0fd560f181a8ccf4d55abe969acc81021a856d764261b3cdc46d9a990866d099','PRIOR_RELEASE')
    lanes += operations.CHECK_LANES
    marker = persistence.marker(old,ctx,lanes,readonly=True)
    receipts = persistence.continuity(old,marker,'PersistenceStatus')
    journals = [Journal(old/k,ctx,readonly=True) for k in lanes]
    dry,live,fixture,normal,over,*examples = journals
    check(receipts[0]=='PASS' and reconcile(dry)['full_replay'] and not live.read().steps
          and not any(os.path.lexists(old/'state'/('s2-'+name)) for name in
                      ('issue','consumed','release','approval.json','decision-1','revoked'))
          and s2.review(fixture)['disposition']=='COMPLETE'
          and risk.summary(normal)['disposition']=='COMPLETE'
          and risk.summary(over)['incident']=='OVER_LIMIT','PRIOR_INCOMPLETE')
    for db in examples:
        check(operations.read_record(db.root/'check-seal')==boundary_check.summarize(db),
              'PRIOR_CHANGED')
    previous = digest([previous,marker,receipts,[j.read().tip for j in journals]])
    old = root.with_name('AI-Chem-B4-B2')
    persistence.native_locations(old)
    seal = old/'state'/'s2-prior.json'
    verify(seal)
    check(seal.read_bytes()==canonical(previous),'PRIOR_CHANGED')
    ctx = scope(operations.B3_PARENT)
    ctx.update(policy='ei-c2-b4-b2-1',code='0dc34abff52be7343f54c2595a3d9501d29ae3cc957c7985c706d225ff081ec1')
    check(digest(ctx)=='cf93f092edb6d3c7f18246dc37cce3b68c061414bbdc3b5b056f6df3d74284c5','PRIOR_RELEASE')
    lanes += operations.PERSONAL_LANES
    marker = persistence.marker(old,ctx,lanes,readonly=True)
    receipts = persistence.continuity(old,marker,'PersistenceStatus')
    journals = [Journal(old/k,ctx,readonly=True) for k in lanes]
    dry,live,fixture,normal,over,*examples = journals
    check(receipts[0]=='PASS' and reconcile(dry)['full_replay'] and not live.read().steps
          and not any(os.path.lexists(old/'state'/('s2-'+name)) for name in
                      ('issue','consumed','release','approval.json','decision-1','revoked','observation-1'))
          and s2.review(fixture)['disposition']=='COMPLETE'
          and risk.summary(normal)['disposition']=='COMPLETE'
          and risk.summary(over)['incident']=='OVER_LIMIT','PRIOR_INCOMPLETE')
    replay = {db.root.name:boundary_check.summarize(db) for db in examples}
    check(all(operations.read_record(db.root/'check-seal')==replay[db.root.name]
              for db in examples),'PRIOR_CHANGED')
    previous = digest([previous,marker,receipts,[j.read().tip for j in journals]])
    evidence = prior_report(old/'reports'/'b2'/B2_REPORT,previous,replay,fixture,live,normal,over)
    old = root.with_name('AI-Chem-B4-B3')
    persistence.native_locations(old)
    seal = old/'state'/'s2-prior.json'
    verify(seal)
    check(seal.read_bytes()==canonical(evidence),'PRIOR_CHANGED')
    ctx = scope(operations.B31_PARENT)
    ctx.update(policy='ei-c2-b4-b3-1',code='97f275a0adfecb3220ae06fc35b6567ff2d5628e96e3a404fbb507051e0a0c38')
    check(digest(ctx)=='709fe5d3dad3eb6d87887bc514c45e1cd052e955bd4e8c5b948fab3db2927dda','PRIOR_RELEASE')
    lanes += operations.RESIDUAL_LANES
    marker = persistence.marker(old,ctx,lanes,readonly=True)
    receipts = persistence.continuity(old,marker,'PersistenceStatus')
    journals = [Journal(old/k,ctx,readonly=True) for k in lanes]
    dry,live,fixture,normal,over,*examples = journals
    check(receipts[0]=='PASS' and reconcile(dry)['full_replay'] and not live.read().steps
          and not any(os.path.lexists(old/'state'/('s2-'+name)) for name in
                      ('issue','consumed','release','approval.json','decision-1','revoked','observation-1'))
          and s2.review(fixture)['disposition']=='COMPLETE'
          and risk.summary(normal)['disposition']=='COMPLETE'
          and risk.summary(over)['incident']=='OVER_LIMIT','PRIOR_INCOMPLETE')
    replay = {db.root.name:boundary_check.summarize(db) for db in examples}
    check(all(operations.read_record(db.root/'check-seal')==replay[db.root.name]
              for db in examples),'PRIOR_CHANGED')
    previous = digest([evidence,marker,receipts,[j.read().tip for j in journals]])
    reports = old/'reports'/'b2'
    verify(reports,directory=True,root=True)
    paths = sorted(reports.glob('s2-*.json'))
    check(len(paths)==1,'PRIOR_REPORT')
    evidence = prior_report(paths[0],previous,replay,fixture,live,normal,over,b3=True)
    if root.name not in (operations.RECOVERY_ROOT,operations.RESUME_ROOT,operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT):
        return dict(s1=s1,release=operations.B31_PARENT,report=paths[0].name,evidence_digest=evidence)
    try:
        lanes += operations.KEY_LANES
        event = {} if root.name in (operations.RESUME_ROOT,operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT) else None
        previous = recovery(root.with_name(operations.ROOT),s1,evidence,lanes,event=event)
        if event is None:
            return previous
        second = recovery(root.with_name(operations.RECOVERY_ROOT),s1,previous['evidence_digest'],
                        lanes,previous=previous,event=event)
        if root.name==operations.RESUME_ROOT:
            return second
        third = recovery(root.with_name(operations.RESUME_ROOT),s1,second['evidence_digest'],
                        lanes,previous=second,event=event)
        if root.name==operations.CARRY_ROOT:
            return third
        return recovery(root.with_name(operations.CARRY_ROOT),s1,third['evidence_digest'],
                        lanes,previous=third,event=event)
    except FileNotFoundError:
        raise Stop('PRIOR_FILE_MISSING') from None
    except (KeyError,TypeError,ValueError,IndexError,AttributeError):
        raise Stop('PRIOR_RECORD_FORMAT') from None


B34_CODE = '021097b16f2f9accb63cc721e6a823a19b4f4d3c840d99f55bcae7afdf6c34e3'
B34_TREE = '05e7071e451594c4ddebb36c3faa09bec96f2b7d'


def b34_context():
    ctx = scope(operations.B35_PARENT)
    ctx.update(policy='ei-c2-b4-b34-1',code=B34_CODE)
    check(digest(ctx)=='3cd869c7e69a8a842fbe2b95e2df1ef12ca7eac8b0eb3e96ac98d4649fc50a50','PRIOR_RELEASE')
    return ctx


def prior_code(source,successor=False,third=False,fourth=False,fifth=False):
    # Never import the predecessor. Git and the original cross-platform module digest must agree.
    cmd = ['git','--no-optional-locks','-c','core.fsmonitor=false','-C',str(source)]
    def git(*args):
        try:
            return subprocess.check_output(cmd+list(args),stderr=subprocess.DEVNULL,timeout=25)
        except (OSError,subprocess.SubprocessError):
            raise Stop('PRIOR_SOURCE') from None
    wanted = ([operations.B33_PARENT,operations.B32_PARENT,settlement.TREE] if successor else
              [operations.B32_PARENT,operations.B31_PARENT,incident.TREE])
    if third:
        wanted = [operations.B34_PARENT,operations.B33_PARENT,B33_TREE]
    if fourth:
        wanted = [operations.B35_PARENT,operations.B34_PARENT,B34_TREE]
    if fifth:
        from ai_chem_agent import remainder
        wanted = [operations.B36_PARENT,operations.B35_PARENT,remainder.B35_TREE]
    check(git('show','-s','--format=%H %P %T','HEAD').decode('ascii').split()==
          wanted
          and not git('status','--porcelain','--untracked-files=all'),'PRIOR_SOURCE')
    roots = (source/'agent_host'/'ai_chem_agent',source/'src'/'ai_chem_input'/'early_integration')
    check(digest([{p.name:sha256(p.read_text(encoding='utf8').encode())
                   for p in root.glob('*.py')} for root in roots])==(remainder.B35_CODE if fifth else B34_CODE if fourth else B33_CODE if third else settlement.CODE if successor else incident.CODE),'PRIOR_CODE')


def recovery(old,s1,evidence,lanes,*,previous=None,event=None):
    successor = previous is not None
    third = old.name==operations.RESUME_ROOT
    fourth = old.name==operations.CARRY_ROOT
    prior_code(old.with_name(old.name+'-src'),successor,third,fourth)
    persistence.native_locations(old)
    ctx = settlement.context() if successor else incident.context()
    name = settlement.REPORT if successor else incident.REPORT
    if third:
        ctx = scope(operations.B34_PARENT)
        ctx.update(policy='ei-c2-b4-b33-1',code=B33_CODE)
        check(digest(ctx)=='29520c19a604bbf2de1ba706bfca4c9fcf33427557a8596fe7d3b9e3bf59cd3b','PRIOR_RELEASE')
        name = B33_REPORT
    if fourth:
        ctx = b34_context()
        reports = old/'reports'/'b2'
        verify(reports,directory=True,root=True)
        paths = list(reports.glob('s2-*.json'))
        check(len(paths)==1,'B34_REPORT_COUNT')
        name = paths[0].name
    state = old/'state'
    verify(state,directory=True,root=True)
    for file,expected in ((old/'runtime.id',b'AI-Chem EI-C2-B1 private offline runtime\n'),
                          (state/'s2-prior.json',canonical(evidence))):
        verify(file)
        check(file.read_bytes()==expected,'PRIOR_CHANGED')
    marker = persistence.marker(old,ctx,lanes,readonly=True)
    receipts = persistence.continuity(old,marker,'PersistenceStatus')
    check(receipts[0]=='PASS','PRIOR_RECEIPTS')
    dry,live,fixture,normal,over,*examples = [Journal(old/k,ctx,readonly=True) for k in lanes]
    offline = reconcile(dry)
    synthetic = s2.review(fixture)
    risks = {j.root.name:risk.summary(j) for j in (normal,over)}
    check(offline['full_replay'] and synthetic['disposition']=='COMPLETE'
          and risks['risk-offline']['disposition']=='COMPLETE'
          and risks['overspend-offline']['incident']=='OVER_LIMIT','PRIOR_INCOMPLETE')
    results = {j.root.name:boundary_check.summarize(j) for j in examples}
    check(set(results)==set(boundary_check.LANES) and all(
        operations.read_record(j.root/'check-seal')==results[j.root.name] for j in examples),'PRIOR_BOUNDARY')
    path = old/'reports'/'b2'/name
    check(os.path.lexists(path),'PRIOR_REPORT_MISSING')
    verify(path.parent,directory=True,root=True)
    verify(path)
    check(path.stat().st_size<=2**21,'PRIOR_REPORT')
    raw = path.read_bytes()
    check('s2-'+sha256(raw)[:24]+'.json'==name,'PRIOR_REPORT_DIGEST')
    report = loads(raw)
    check(raw==canonical(report) and report['installation_receipts']=='PASS'
          and report['plan']['release']==ctx['commit']
          and report['plan']['matrix']==operations.S2_MATRIX
          and report['live_dispatch']=='HOLD' and not report['approval_verified']
          and not report['budget_nusd'] and report['key']['evidence']['record']=='MISSING'
          and report['key']['evidence']['policy_digest']==operations.key_limit.PIN
          and report['key']['evidence']['policy_text']==operations.key_limit.TEXT
          and report['boundary']==results and report['synthetic']==synthetic
          and report['risk']['examples']==risks,'PRIOR_REPORT')
    link = digest([evidence,receipts,offline['audit_tip'],synthetic['audit_tip'],risks,results])
    if successor:
        if third or fourth:
            check(report['resume_policy']==operations.resume.policy(),'PRIOR_REPORT')
        else:
            incident.attach(old,previous)
        check(not live.read().steps,'ADDITIONAL_REQUESTS')
        check(not os.path.lexists(state/'s2-revoked'),'REVOKED')
        check(not live.read().steps and report['live']==s2.review(live)
              and report['prior_incident']==previous['incident'] and 'PRIOR_UNRESOLVED' in report['blockers']
              and not any(path.name.startswith('s2-') and path.name not in
                          ('s2-incident.json','s2-prior.json') for path in state.iterdir()),
              'RECOVERY_LIVE_CHANGED')
        return dict(s1=s1,release=ctx['commit'],report=name,incident=previous['incident'],event=event,
                    evidence_digest=digest([link,marker,digest(report),event]))
    check(not os.path.lexists(state/'s2-revoked'),'REVOKED')
    binding = operations.Binding(incident.TREE,marker,operator(),link,())
    view = incident.replay(live,binding,state,report['live'],digest(report),details=event)
    return dict(s1=s1,release=operations.B32_PARENT,report=incident.REPORT,incident=view,
                evidence_digest=digest([evidence,view]))


def prior_snapshot(root):
    """Pin the inputs of history() for one key command, never across invocations.

    Replaying every historical campaign many times *inside* each 30 s HTTP
    deadline can exhaust it before handoff. Check the very same files for
    replacement, ACL changes, writes and sidecars on every subsequent gate.
    Recheck the archived S2 seals as data. Never load an old grant or credential.
    """
    from ai_chem_agent.smoke_store import APPS
    rows = []

    def pin(path):
        rows.append((persistence.identity(path),sha256(path.read_bytes())))

    extra = (operations.ROOT,operations.RECOVERY_ROOT) if root.name in (operations.RESUME_ROOT,operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT) else ()
    if root.name in (operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT):
        extra += (operations.RESUME_ROOT,)
    if root.name in (operations.CAPACITY_ROOT,operations.REMAINDER_ROOT):
        extra += (operations.CARRY_ROOT,)
    for name in ('AI-Chem-B3-A','AI-Chem-B3-C',ROOT,B4,'AI-Chem-B4-B1','AI-Chem-B4-B2','AI-Chem-B4-B3',*extra):
        old = root.with_name(name)
        persistence.native_locations(old)
        state = old/'state'
        rows.extend((persistence.identity(old,True),persistence.identity(state,True)))
        pin(old/'runtime.id')
        for file in ('b2.id','persistence-first.json','persistence-second.json'):
            pin(state/file)
        rows.append(sorted(p.name for p in state.iterdir() if p.name.startswith('s2-')))
        if name not in ('AI-Chem-B3-A','AI-Chem-B3-C'):
            pin(state/'s2-prior.json')
        if name in extra:
            prior_code(old.with_name(name+'-src'),name==operations.RECOVERY_ROOT,name==operations.RESUME_ROOT,name==operations.CARRY_ROOT)
            for path in sorted(state.glob('s2-*')):
                if path.name in ('s2-incident.json','s2-release','s2-issue','s2-consumed') or (
                        path.name.startswith(('s2-decision-','s2-observation-'))):
                    pin(path)
        lanes = loads((state/'b2.id').read_bytes())['databases']
        check(set(lanes)<=set(APPS),'PRIOR_CHANGED')
        for lane in sorted(lanes):
            folder = old/lane
            rows.append(persistence.identity(folder,True))
            db = folder/'b2-smoke.sqlite3'
            pin(db)
            check(not any(os.path.lexists(str(db)+s) for s in ('-journal','-wal','-shm')),'BUSY')
            if lane in boundary_check.LANES:
                pin(folder/'check-seal')
                if name in extra:
                    for path in sorted(folder.glob('s2-*')):
                        pin(path)
        if name in ('AI-Chem-B4-B2','AI-Chem-B4-B3',*extra):
            reports = old/'reports'/'b2'
            rows.append(persistence.identity(reports,True))
            for path in sorted(reports.glob('s2-*.json')):
                pin(path)
    return digest(rows)


def operator():
    from ai_chem_agent.winacl import current
    return digest(current())


def prompt(g):
    check(sys.stdin.isatty() and sys.stderr.isatty(),'CONSOLE')
    text = 'RUN S2 '+g.fingerprint[:16]
    print(canonical(dict(models=g.models,expires=g.expires,plan=g.plan_digest,
                         request_nusd=g.request_limit,model_nusd=g.model_limits,
                         stage_nusd=g.stage_limit,daily_nusd=g.daily_limit,
                         campaign_nusd=g.total_limit,counts=4,generations=4)).decode(),
          file=sys.stderr,flush=True)
    print('Confirm exactly '+text,file=sys.stderr,flush=True)
    check(input()==text,'CANCELLED')


def commands(root,args,out,ctx,offline,unchanged):
    action = args.action
    active = action=='S2Run'
    check(root.name in (ROOT,B4,operations.ROOT,operations.RECOVERY_ROOT,operations.RESUME_ROOT,operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT) and args.expected==ctx['commit'] and not args.model and not args.stage
          and args.lane==('live' if active or action in operations.ACTIONS+operations.RESUME_ACTIONS else 'offline'),'EXPLICIT_SCOPE')
    installation = out['installation']
    dry = Journal(root/'s2-offline',ctx)
    prior = history(root) if WIN else None
    if prior:
        seal = root/'state'/'s2-prior.json'
        if root.name==operations.RECOVERY_ROOT:
            incident.attach(root,prior,create=(action=='S2Rehearsal' and not dry.read().steps
                                              and not os.path.lexists(seal)))
        if action=='S2Rehearsal' and not os.path.lexists(seal):
            check(not dry.read().steps,'PRIOR_MISSING')
            write_new(seal,canonical(prior['evidence_digest']))
        if os.path.lexists(seal) or active or dry.read().steps:
            verify(seal)
            check(seal.read_bytes()==canonical(prior['evidence_digest']),'PRIOR_CHANGED')
        out['prior_digest'] = prior['evidence_digest']
    if action=='S2Rehearsal' and not dry.read().steps:
        with observe_offline(dry.root,smoke=True):
            grant = s2.fixture(dry,installation,int(time.time()))
            s2.execute(dry,installation,grant,Replica())
    result = s2.review(dry)
    now = int(time.time())
    bounds,terms = s2.inspect_bounds(now)
    console = bool(sys.stdin and sys.stderr and sys.stdin.isatty() and sys.stderr.isatty())
    db = Journal(root/'live',ctx) if WIN else None
    actual = s2.review(db) if db else None
    reasons = []
    if not WIN:
        reasons.append('WINDOWS_REQUIRED')
    if not console:
        reasons.append('CONSOLE_REQUIRED')
    if out.get('offline_validation')!='PASS' or not out.get('venv'):
        reasons.append('VERIFIED_INSTALLATION_REQUIRED')
    if out.get('windows_persistence')!='PASS':
        reasons.append('INSTALLATION_RECEIPTS')
    if out.get('offline_validation')!='PASS' or not offline['full_replay']:
        reasons.append('OFFLINE_REQUIRED')
    if result['disposition']!='COMPLETE':
        reasons.append('REHEARSAL_REQUIRED')
    if any(b['status']!='VERIFIED_BOUND' for b in bounds.values()):
        reasons.append('BOUND_UNVERIFIED')
    if not terms:
        reasons.append('ACCOUNT_UNVERIFIED')
    fence = root/'state'/'s2-consumed'
    if os.path.lexists(fence) or (actual and actual['steps']):
        reasons.append('RUN_CONSUMED')
    if actual and actual['totals']['unresolved']:
        reasons.append('REVIEW_REQUIRED')
    receipts = digest([out.get('first_receipt'),out.get('second_receipt'),
                       offline['audit_tip'],result['audit_tip'],out.get('prior_digest')])
    path = root/'state'/'s2-approval.json'
    grant = None
    if root.name==ROOT and db and os.path.lexists(path):
        try:
            candidate = load_grant(path,S2Grant)
            verify_local(candidate,db,installation,operator(),receipts,now)
            grant = candidate
        except Stop as exc:
            reasons.append(str(exc))
        except (ValueError,TypeError,OSError):
            reasons.append('INVALID_APPROVAL')
    if not grant:
        reasons.extend(['APPROVAL_REQUIRED','NO_VERIFIED_BUDGET'])
    summary = dict(plan=s2.plan(ctx),bounds=bounds,synthetic=result,live=actual,
                   implementation='IMPLEMENTED',account='REVIEWED' if terms else 'UNVERIFIED',
                   console_available=console,credential='NOT_READ',blockers=sorted(set(reasons)),
                   approval_verified=bool(grant),readiness='BLOCKED' if reasons else 'READY_FOR_CONFIRMATION',
                   budget_nusd=grant.stage_limit if grant else 0,
                   installation_receipts=out.get('windows_persistence'),live_dispatch='HOLD')
    if root.name in (operations.RECOVERY_ROOT,operations.RESUME_ROOT,operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT) and prior:
        if root.name==operations.RECOVERY_ROOT:
            check(not actual['steps'] and not os.path.lexists(fence),'RECOVERY_LIVE_CHANGED')
        summary['prior_incident'] = prior['incident']
        if root.name in (operations.RESUME_ROOT,operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT):
            from ai_chem_agent import resume
            summary['resume_policy'] = resume.policy()
        reasons.append('PRIOR_UNRESOLVED')
        summary['blockers'] = sorted(set(reasons))
    if root.name in (B4,operations.ROOT,operations.RECOVERY_ROOT,operations.RESUME_ROOT,operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT):
        summary['risk'] = risk.assessment(summary['plan'])
        summary['risk']['examples'] = {}
        for lane in risk.RISK_LANES:
            sandbox = Journal(root/lane,ctx)
            if action=='S2Rehearsal':
                check(offline['full_replay'] and result['disposition']=='COMPLETE'
                      and not (actual and actual['steps']) and not os.path.lexists(fence),
                      'OFFLINE_REQUIRED')
                identity = operator() if WIN else digest('fixture')
                with observe_offline(sandbox.root,smoke=True):
                    risk.rehearse(sandbox,installation,identity,receipts)
            example = risk.summary(sandbox)
            summary['risk']['examples'][lane] = example
            if action=='S2Rehearsal' and lane==risk.RISK_LANES[0]:
                check(example['disposition']=='COMPLETE','REVIEW_REQUIRED')
        summary['strict_blockers'] = summary['blockers']
        summary['blockers'] = sorted(set(reasons+summary['risk']['missing']))
        summary['required_evidence'] = {code:'기존 미확정 비용 대조' if code=='PRIOR_UNRESOLVED'
                                        else risk.REMEDY[code] for code in summary['blockers']}
        summary['readiness'] = 'BLOCKED'
    out['s2'] = summary
    if root.name in (operations.ROOT,operations.RECOVERY_ROOT,operations.RESUME_ROOT,operations.CARRY_ROOT,operations.CAPACITY_ROOT,operations.REMAINDER_ROOT):
        from operational_actions import managed
        managed(root,args,out,ctx,offline,prior,unchanged,db,summary)
    if WIN and root.name==operations.CAPACITY_ROOT and action in ('S2Reconcile','ExportS2Report'):
        # Always retain the live audit, even after expiry or loss of dashboard exports.
        try:
            from ai_chem_agent import capacity
            book = capacity_book(root,args,unchanged,prior=prior)
            summary['capacity'] = capacity.report(book)
        except (Stop,OSError,ValueError,KeyError,TypeError):
            summary['capacity'] = dict(disposition='HOLD',adjustment_required=True,reason='REVIEW_REQUIRED')
    if WIN and root.name==operations.REMAINDER_ROOT and action in ('S2Reconcile','ExportS2Report'):
        from ai_chem_agent import remainder
        try:
            book = capacity_book(root,args,unchanged,prior=prior)
            summary['remainder'] = remainder.summary(book)
        except (Stop,OSError,ValueError,KeyError,TypeError) as exc:
            summary['remainder'] = remainder.blocked(str(exc) if isinstance(exc,Stop) else 'PRIOR_CHANGED')
        out['remainder'] = summary['remainder']
    if action=='ExportS2Report':
        name = 's2-'+digest(summary)[:24]+'.json'
        publish(root/'reports'/'b2',{name:canonical(summary)},True)
        out['export'] = name
    if not active:
        return
    check(root.name==ROOT and not reasons and grant and WIN and out['venv'] and args.host_pid,'PILOT_BLOCKED')
    token = canonical(dict(run=grant.fingerprint,installation=installation,tip=grant.initial_tip))

    def confirm():
        check(unchanged() and scope(ctx['commit'])==ctx,'SOURCE_CHANGED')
        verify(root/'audit',directory=True,root=True)
        persistence.native_locations(root)
        check(persistence.marker(root,ctx,('offline','live','s2-offline'))==installation,
              'INSTALLATION_CHANGED')
        check(persistence.continuity(root,installation,'PersistenceStatus')==
              ('PASS',out['first_receipt'],out['second_receipt']),'RECEIPT')
        check(Journal(root/'offline',ctx).read().tip==offline['audit_tip']
              and dry.read().tip==result['audit_tip'] and history(root)==prior,'AUDIT_CHANGED')
        verify(seal)
        check(seal.read_bytes()==canonical(prior['evidence_digest']),'PRIOR_CHANGED')
        current = load_grant(path,S2Grant)
        check(current.fingerprint==grant.fingerprint,'APPROVAL_CHANGED')
        verify_local(current,db,installation,operator(),receipts,int(time.time()))

    def armed():
        confirm()
        verify(fence)
        check(fence.read_bytes()==token,'REPLAY')

    confirm()
    prompt(grant)
    confirm()
    check(not db.read().steps,'RUN_CONSUMED')
    write_new(fence,token)
    armed()
    channel = S2Channel(grant,db,armed)
    out.update(api_synthetic='S2',actual_api_requests=None,actual_cost_usd=None,
               operational_budget_nusd=grant.stage_limit,live_api_approval=True,
               verified_live_bound='PER_REQUEST_ONLY')
    summary.update(readiness='BLOCKED',blockers=['RUN_CONSUMED'],credential='SESSION_ONLY')
    try:
        s2.execute(db,installation,grant,channel)
    finally:
        summary['live'] = s2.review(db)


def local_evidence(root,args,out,unchanged):
    """Bypass mutable setup, Campaign and grant handling entirely, even for prepare."""
    from ai_chem_agent import carry, evidence, worksheet
    from operational_actions import release_tree
    ctx = scope(args.expected)
    lanes = ('offline','live','s2-offline',*risk.RISK_LANES,*boundary_check.LANES)
    policy = carry.policy()
    try:
        snapshot = prior_snapshot(root)
    except FileNotFoundError:
        raise Stop('PRIOR_FILE_MISSING') from None
    prior = history(root)
    check(snapshot==prior_snapshot(root),'PRIOR_CHANGED')
    installation = persistence.marker(root,ctx,lanes,readonly=True)
    tree = release_tree(args.expected)
    live = Journal(root/'live',ctx,readonly=True)
    seal = root/'state'/'s2-prior.json'

    def local():
        check(unchanged() and ctx==scope(args.expected),'SOURCE_CHANGED')
        verify(seal)
        check(seal.read_bytes()==canonical(prior['evidence_digest']) and prior_snapshot(root)==snapshot,
              'PRIOR_CHANGED')
        check(persistence.marker(root,ctx,lanes,readonly=True)==installation,'INSTALLATION_CHANGED')
        receipts = persistence.continuity(root,installation,'PersistenceStatus')
        check(receipts[0]=='PASS','PRIOR_RECEIPTS')
        tips = {}
        for lane in lanes:
            db = Journal(root/lane,ctx,readonly=True)
            tips[lane] = db.read().tip
            if lane in boundary_check.LANES:
                check(boundary_check.summarize(db)==operations.read_record(root/lane/'check-seal'),
                      'PRIOR_BOUNDARY')
        check(reconcile(Journal(root/'offline',ctx,readonly=True))['full_replay']
              and s2.review(Journal(root/'s2-offline',ctx,readonly=True))['disposition']=='COMPLETE',
              'OFFLINE_REQUIRED')
        check(not live.read().steps,'ADDITIONAL_REQUESTS')
        check(not os.path.lexists(root/'state'/'s2-revoked'),'REVOKED')
        check(not any(p.name!='s2-prior.json' for p in (root/'state').glob('s2-*')),'STATE_CHANGED')
        return operations.Binding(tree,installation,operator(),digest([receipts,tips]),())

    book = carry.Case(live,local,operations.LocalIO(),prior)
    if args.action not in ('S2EvidenceCheck','S2CSVReview'):
        check(args.host_pid and sys.stdin.isatty() and sys.stderr.isatty(),'CONSOLE')
        if args.action=='S2EvidencePrepare':
            worksheet.prepare(book)
        elif args.action=='S2EvidenceTranscribe':
            worksheet.transcribe(book)
        else:
            raise Stop('EXPLICIT_SCOPE')
    out.update(installation=installation,prior_digest=prior['evidence_digest'],evidence=evidence.report(book),
               policy=policy['status'],active=policy['active'])
    if args.action=='S2CSVReview':
        out['reconciliation'] = out['evidence']['original']


def capacity_book(root,args,unchanged,*,prior=None):
    """Reopen B34 in its original context. Never execute archived Python or migrate a DB."""
    from ai_chem_agent import carry, capacity
    from operational_actions import release_tree
    from ai_chem_agent import remainder
    successor = root.name==operations.REMAINDER_ROOT
    check(WIN and (successor or root.name==operations.CAPACITY_ROOT),'WINDOWS_REQUIRED')
    archive = root.with_name(operations.CAPACITY_ROOT)
    ctx = scope(args.expected)
    if args.action=='S2CampaignReview':
        # Historical, read-only composition only. No B3.7 operational release.
        check(successor and args.expected=='43c19534d6aafbcfe3d62c6b5b04c578daa3777e'
              and ctx['code']=='51d2581bccd6e38619902f9945938dee60a6bac4301605cb4ba6a7e24a83b76b',
              'PRIOR_CODE')
        tree = 'cc887acccdedc331fc22dd40982fc3ebe4af8253'
    else:
        tree = release_tree(args.expected)
    lanes = ('offline','live','s2-offline',*risk.RISK_LANES,*boundary_check.LANES)
    old = root.with_name(operations.CARRY_ROOT)
    def snapshot_inputs():
        history_pin = prior_snapshot(root)
        if not successor:
            return history_pin
        persistence.native_locations(archive)
        prior_code(archive.with_name(archive.name+'-src'),fifth=True)
        state = archive/'state'
        for directory in (archive,state,archive/'audit'):
            verify(directory,directory=True,root=True)
        paths = [archive/'runtime.id',state/'b2.id',state/'persistence-first.json',
                 state/'persistence-second.json',*sorted(state.glob('s2-*'))]
        if os.path.lexists(state/'csv-selection'):
            paths.append(state/'csv-selection')
        for lane in lanes:
            folder = archive/lane
            path = folder/'b2-smoke.sqlite3'
            check(not any(os.path.lexists(str(path)+s) for s in ('-journal','-wal','-shm')),'BUSY')
            paths.append(path)
            if lane in boundary_check.LANES:
                paths.append(folder/'check-seal')
        return digest([history_pin,[(persistence.identity(path),sha256(path.read_bytes())) for path in paths]])
    snapshot = snapshot_inputs()
    if prior is None:
        prior = history(root)
    check(prior['release']==operations.B35_PARENT,'PRIOR_SCOPE')
    # s2-prior.json in B34 seals B33, while the B35 seal covers B34.
    old_ctx = b34_context()
    previous = dict(prior,release=operations.B34_PARENT,report=B33_REPORT,
                    evidence_digest=loads((old/'state'/'s2-prior.json').read_bytes()))
    owner = operator()

    def installation(path,context,release):
        marker = persistence.marker(path,context,lanes,readonly=True)
        receipts = persistence.continuity(path,marker,'PersistenceStatus')
        check(receipts[0]=='PASS','PRIOR_RECEIPTS')
        dbs = {k:Journal(path/k,context,readonly=True) for k in lanes}
        tips = {k:j.read().tip for k,j in dbs.items()}
        if path==root or (successor and path==archive):
            # The new live tip changes after each reservation. The initial sentinel,
            # journal ID, authorization and every subsequent entry are replayed separately.
            tips['live'] = dbs['live'].read().sentinel
            check(reconcile(dbs['offline'])['full_replay'] and
                  s2.review(dbs['s2-offline'])['disposition']=='COMPLETE' and
                  risk.summary(dbs['risk-offline'])['disposition']=='COMPLETE' and
                  risk.summary(dbs['overspend-offline'])['incident']=='OVER_LIMIT','OFFLINE_REQUIRED')
            for lane in boundary_check.LANES:
                check(boundary_check.summarize(dbs[lane])==operations.read_record(path/lane/'check-seal'),
                      'PRIOR_BOUNDARY')
        return operations.Binding(release,marker,owner,digest([receipts,tips]),())

    def frozen():
        # Pin the immutable inputs of the full installation replay. The live body
        # alone is mutable; Desk and S2Channel recheck its journal and plan.
        files = [root/'runtime.id',root/'state'/'b2.id',root/'state'/'persistence-first.json',
                 root/'state'/'persistence-second.json']
        dirs = [root,root/'state',root/'audit']
        for lane in lanes:
            dirs.append(root/lane)
            db = root/lane/'b2-smoke.sqlite3'
            if lane!='live':
                check(not any(os.path.lexists(str(db)+s) for s in ('-journal','-wal','-shm')),'BUSY')
                files.append(db)
            if lane in boundary_check.LANES:
                files.append(root/lane/'check-seal')
        return digest([[persistence.identity(d,True) for d in dirs],
                       persistence.identity(root/'live'/'b2-smoke.sqlite3'),
                       [(persistence.identity(f),sha256(f.read_bytes())) for f in files]])

    initial = frozen()
    old_binding = installation(old,old_ctx,B34_TREE)
    current = installation(root,ctx,tree)
    io = operations.LocalIO()
    old_book = carry.Case(Journal(old/'live',old_ctx,readonly=True),lambda:old_binding,io,previous)
    seal = root/'state'/'s2-prior.json'
    live = Journal(root/'live',ctx,readonly=args.action!=('S2RemainderRun' if successor else 'S2CarryRun'))

    def local():
        verify(seal)
        check(seal.read_bytes()==canonical(prior['evidence_digest']) and operator()==owner,'PRIOR_CHANGED')
        return current

    def guard():
        check(unchanged() and scope(args.expected)==ctx,'SOURCE_CHANGED')
        persistence.native_locations(root)
        check(snapshot_inputs()==snapshot,'PRIOR_CHANGED')
        local()
        check(frozen()==initial,'INSTALLATION_CHANGED')

    guard()
    if successor:
        old_ctx = remainder.old_context()
        verify(archive/'state'/'s2-prior.json')
        check((archive/'state'/'s2-prior.json').read_bytes()==canonical(prior['evidence_digest'])
              and (archive/'runtime.id').read_bytes()==b'AI-Chem EI-C2-B1 private offline runtime\n',
              'PRIOR_CHANGED')
        binding = installation(archive,old_ctx,remainder.B35_TREE)
        prior_db = Journal(archive/'live',old_ctx,readonly=True)
        predecessor = capacity.Book(old_book,prior_db,lambda:binding,prior['evidence_digest'],guard)
        book = remainder.Book(predecessor,live,local,guard)
        guard()
        return book
    return capacity.Book(old_book,live,local,prior['evidence_digest'],guard)


def capacity_action(root,args,out,unchanged):
    from ai_chem_agent import capacity
    if root.name==operations.REMAINDER_ROOT:
        # Backward-compatible *inspection* only, never a B35 refresh on this installation.
        check(args.action=='S2CarryPreflight','POLICY_INACTIVE')
        book = capacity_book(root,args,unchanged)
        out.update(installation=book.local().installation,prior_digest=book.old.previous,
                   capacity=dict(terra=book.past,claimed=True,consumed=True,live_dispatch='HOLD',
                                 next_action='S2RemainderPreflight'))
        return
    if args.action=='S2CarryRevoke':
        operations.revoke(root/'state')
        out['capacity'] = dict(revoked=True,next_action='S2Reconcile')
        return
    book = capacity_book(root,args,unchanged)
    out.update(installation=book.local().installation,prior_digest=book.previous,
               policy=capacity.policy()['status'],active=False)
    capacity.dispatch(book,args.action,out)


def remainder_action(root,args,out,unchanged):
    from ai_chem_agent import remainder
    if args.action=='S2RemainderRevoke':
        operations.revoke(root/'state')
        out['remainder'] = dict(revoked=True,next_action='S2Reconcile')
        return
    try:
        book = capacity_book(root,args,unchanged)
        out.update(installation=book.local().installation,prior_digest=book.old.previous,
                   policy=remainder.policy()['status'],active=False)
        remainder.dispatch(book,args.action,out)
    except (Stop,OSError,TypeError,ValueError,KeyError,IndexError) as exc:
        out.setdefault('remainder',remainder.blocked(str(exc) if isinstance(exc,Stop) else 'PRIOR_CHANGED'))
        raise
