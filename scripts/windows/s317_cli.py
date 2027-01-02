"""B3.17 Windows entry. Automatic actions can only audit, verify and project."""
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
                           ('16','fd3a016ce6638ffbd103a8a5797825d040aa6275')]:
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
import s316_cli as previous
import s317_archive as archive
import s317_book as engine
import s317_session as session
import s317_policy as p

ACTIONS = previous.last.ACTIONS
GUIDE = ('Sol S4 S2 현재 합성 회계만. 이전 S2·S3 PARTIAL, 미결 125440000, 정산 21718000 유지. '
         '입력 2048/2560/3072 및 출력 각 1024, 69120000 전량 약정. 총 위험 216278000 nUSD. '
         '모델 90000000 → 193126000. R1·순위 금지. 미확인 또는 상위 금지 시 중단. '
         '비표시 한 줄씩 Enter, Ctrl+U 지우기, Esc 중단. CLAIM 선점부터 기회 영구 소모. '
         'Run 진입 시 취소해도 재사용 금지. 시작에 최소 186초 필요.')
STAGE = 'Source'


def observe(book):
    at = book.clock.now()
    panel = engine.Questions('Refresh',[*p.FACTS,'organization_limit','project_limit','funds_limit'],
                             min(at+3600,(p.gate.day(at)+1)*86400-9*3600))
    def yes(value):
        check(value=='YES','ACCOUNT_CHANGED')
        return value
    answers = {key:panel.ask(key,text+' · 직접 확인 YES, 미확인 ?',yes) for key,text in p.FACTS.items()}
    def limit(key,text):
        def validate(value):
            item = p.base.key.parse(key,value,observed=at)
            check(not p.base.key.reason(key,{key:item},at,at+3600) and item['mode']!='ALERT','ACCOUNT_LIMIT')
            return value
        return panel.ask(key,text,validate)
    org = limit('organization_limit','조직 Spend 미표시 NOT_VISIBLE, 명시적 무제한 NO_LIMIT, 미확인 ?')
    project = limit('project_limit','프로젝트 Spend 미표시 NOT_VISIBLE, 미확인 ?')
    def balance(value):
        obs = p.observation(at,answers,org,project,value)
        p.budget(book.prior,obs,book.clock.now())
        return dict(obs,activity=digest(book.activity))
    return panel.ask('funds_limit','ENFORCED YYYYMM 0.50 REMAINING 실제순액 또는 미표시만 ENFORCED YYYYMM '
                     '0.50 NOT_DISPLAYED. 미확인 ?, 오류 ERROR, 상충 CONFLICT',balance)


def preflight(book):
    book.check_install()
    now = book.clock.now()
    costs = p.projection(book.prior,now)
    blocks = list(costs['shortfalls'])
    decisions = ['OWNER_AUTHORITY','PARTIAL_AND_SPLIT_EXCEPTION','FOUR_HOLDS','PROVIDER_BOUND_EXCEPTION']
    state = dict(history='SPENT',s3='PARTIAL',case='S2',csv=book.activity['status'],
                 costs=costs,external_bill='NOT_VERIFIED',live_dispatch='HOLD',claim='UNCLAIMED',
                 adoption='PENDING',account='UNKNOWN',permission='NONE',run='HOLD')
    claimed = ledger.exists(book.anchor) or ledger.exists(book.log)
    steps = list(ACTIONS[1:7])
    if ledger.exists(book.prep):
        _,form = book.latest()
        try:
            book.validate(form,now)
            book.check_activity(form)
            state.update(account='OBSERVED',costs=form['costs'])
            steps = steps[{'refresh':1,'review':2,'practice':3}[form['kind']]:]
            if ledger.exists(book.decision_path(form)):
                book.permission(form,now)
                state.update(adoption='RECORDED')
                decisions = []
                blocks = [key for key in blocks if key!="model"]
                steps = ['Issue','Run']
        except Stop as exc:
            blocks.append(str(exc))
    if state['account']=='UNKNOWN':
        blocks.extend(['CURRENT_ACTIVITY','PRICE_REGION','KEY_BALANCE','ACCOUNT_LIMITS'])
    blocks.extend(decisions)
    if claimed:
        state['claim']='SPENT'
        steps = []
        if ledger.exists(book.stopped):
            blocks.append('REVOKED')
        elif ledger.exists(book.used):
            blocks.append('CONSUMED')
        elif not all(ledger.exists(folder/'grant') for folder in (book.anchor,book.log)):
            blocks.append('PARTIAL_CLAIM')
        else:
            try:
                grant = book.authority(True,book.requests)
                state.update(permission='CURRENT',run='FINAL_CHECKS_REQUIRED',expires=engine.expiry(grant['end']))
                steps = ['Run']
            except Stop as exc:
                blocks.append(str(exc))
    else:
        if engine.deadline(dict(obs=dict(expires=now+3600)),now)-now<186:
            blocks.append('TIME_SHORT')
        blocks.append('SEPARATE_RISK_BUDGET_AND_EXECUTION_APPROVAL')
    return dict(state,provider_bound='UNVERIFIED',r1='HOLD',ranking='HOLD',
                blockers=blocks+(['FINAL_CONFIRMATION'] if steps else []),pending=steps)


def dispatch(book,action):
    check(type(book) is engine.Pilot and not book.memory and action in ACTIONS,'LANE')
    if action=='Preflight':
        return preflight(book)
    if action in ('Reconcile','Export'):
        report = session.reconcile(book)
        if action=='Export':
            def stable():
                check(session.reconcile(book)==report,'AUDIT_CHANGED')
            campaign_offline.publish(book.root/('result-'+digest(report)[:24]+'.json'),report,stable)
            stable()
        return report
    print(GUIDE,flush=True)
    if action=='Run':
        check(ledger.exists(book.anchor/'grant') and ledger.exists(book.log/'grant'),'ISSUE_REQUIRED')
        return session.run(book)
    book.vacant()
    if action=='Refresh':
        return book.refresh(observe(book))
    _,row = book.latest()
    book.validate(row,book.clock.now())
    book.check_activity(row)
    end = min(row['obs']['expires'],(p.gate.day(row['at'])+1)*86400-9*3600)
    print('대상 지문',*(v[:12] for v in book.prior['target'].values()),'관측 만료',engine.expiry(end),
          '비용 nUSD',row['costs'],'결정 순서',*p.AMEND,'claim',*p.required(row['obs']),'final')
    if action=='Review':
        book.panel = engine.Questions(action,['review'],end)
        return book.step('review',book.decide)
    if action=='Practice':
        check(row['kind']=='review','ORDER')
        book.panel = engine.Questions(action,(*session.base.personal.TARGET,'tracking','practice'),end)
        engine.targets(book.prior,book.panel)
        for name in (*p.AMEND,'claim',*p.required(row['obs']),'final'):
            print(name.upper(),'<실제 단계에서만 표시>',engine.NOTICE[name])
        return book.step('practice',book.decide)
    if action=='Adopt':
        book.panel = engine.Questions(action,p.AMEND,end)
        return book.adopt()
    check(action=='Issue','ORDER')
    grant = book.issue()
    return dict(permission='ISSUED',expires=engine.expiry(grant['end']),seconds=grant['end']-book.clock.now())


def revoke(root,anchor):
    if ledger.exists(anchor):
        ledger.checked_directory(anchor)
        release = ledger.read(anchor/'claim')['release']
    else:
        security.verify(root,directory=True,root=True)
        decisions = sorted(root.glob('adoption-*.json'))
        check(decisions,'NO_ADOPTION')
        release = ledger.read(decisions[0])['release']
    engine.Questions('Revoke',['revoke']).confirm('revoke',release)
    if not ledger.exists(anchor):
        try:
            security.create_private(anchor)
        except FileExistsError:
            pass
    ledger.revoke(anchor,release,ledger.Clock())


def install(root,binding,stable,create):
    view = dict(release=digest(binding),archive=binding['prior']['archive'],policy=p.PIN,
                matrix=p.MATRIX,installation=binding['installation'],settled=p.PAID,
                unresolved=p.PENDING,exposure=p.PRIOR,released=0,history='PARTIAL',
                synthetic=dict(scope='MEMORY_ONLY',pilot_http=6,pilot_tools=2,grade='GRADED_PASS',
                               r1='OFFLINE_ONLY',r1_http=6,r1_tools=2),
                real_calls=0,authorization=False,operational_budget=0,live_dispatch='HOLD')
    receipt = dict(report=digest(view),release=digest(binding),installation=binding['installation'])
    items = [(root/'audit.json',view),(root/'receipt.json',receipt)]
    if create:
        check(not any(root.iterdir()) and not ledger.exists(root.parent/p.ANCHOR),'INSTALLATION_CONFLICT')
        check(archive.simulate(root)==view['synthetic'],'REHEARSAL')
        for path,data in items:
            campaign_offline.publish(path,data,stable)

    def verify():
        stable()
        for path,data in items:
            s3_cli.verify_file(path,data)
    verify()
    return verify,digest(receipt)


def execute(action,head,tree,pin):
    global STAGE
    import agent
    import s2_actions
    check(os.name=='nt' and action in ('Audit','Verify','Revoke',*ACTIONS)
          and all(re.fullmatch('[a-f0-9]{40}',v) for v in (head,tree))
          and re.fullmatch('[a-f0-9]{64}',pin),'ENTRY')
    local = Path(os.environ['LOCALAPPDATA'])
    root = local/p.ROOT
    agent.confined(root)
    check(REPO==local/(p.ROOT+'-src'),'SOURCE_LOCATION')
    campaign_offline.source(REPO,head,p.PARENT,tree)
    if action=='Revoke':
        revoke(root,local/p.ANCHOR)
        print('REVOKED')
        return
    owner = s2_actions.operator()
    clock = ledger.Clock()

    def sources():
        campaign_offline.source(REPO,head,p.PARENT,tree)
        previous.sources(local,p.PARENT,p.TREE)
        check(owner==s2_actions.operator(),'OPERATOR_CHANGED')
    sources()
    p.policy()
    STAGE = 'B316History'
    prior,unchanged = archive.historical(local,owner,pin,clock)
    activity = prior.pop('csv')

    def stable():
        sources()
        unchanged()
        p.check_files()

    STAGE = 'Installation'
    new = not ledger.exists(root)
    if new:
        check(action=='Audit' and not ledger.exists(local/p.ANCHOR),'MISSING_INSTALLATION')
        security.create_private(root)
    ctx = engine.binding(root,prior,owner,head,tree,'operator')
    guard,stamp = install(root,ctx,stable,new)
    book = engine.Pilot(root,ctx,guard,clock)
    book.activity = activity
    marker = root/'verified.json'
    seal = dict(receipt=stamp,release=book.identity,authorization=False)
    if action not in ('Audit','Verify'):
        s3_cli.verify_file(marker,seal)
    STAGE = action
    if action in ('Audit','Verify','Preflight'):
        # Keep the time bucket and optional export outside the immutable installation.
        state = dispatch(book,'Preflight')
        at = clock.now()
        current = dict(receipt=stamp,activity=activity,projection=p.projection(prior,at),
                       alternatives=p.followup(prior,at))
        file = root/('review-'+digest(current)+'.json')
        if action=='Audit':
            campaign_offline.publish(file,current,guard)
        if action!='Preflight':
            s3_cli.verify_file(file,current)
        guard()
        check(current['projection']==p.projection(prior,clock.now()),'WINDOW_CHANGED')
        if action=='Verify':
            campaign_offline.publish(marker,seal,guard)
        print(action,'S3=PARTIAL MEMORY=6/2 R1=OFFLINE_ONLY REAL_CALLS=0',
              state,'SHA256='+digest(current))
        return
    s3_cli.verify_file(marker,seal)
    def checked():
        guard()
        s3_cli.verify_file(marker,seal)
    book.guard = checked
    result = dispatch(book,action)
    if result is not None and 'disposition' in result:
        result = {k:v for k,v in result.items() if k not in ('release','grant','tip')}
    print(action,result if result is not None else 'RECORDED')


if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except (Exception,KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc,Stop) else type(exc).__name__
        print(STAGE+'_'+(code if re.fullmatch('[A-Z0-9_]{1,64}',code) else 'LOCAL_CHECK'))
        sys.exit(4)
