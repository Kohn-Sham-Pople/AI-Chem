"""B3.15, Windows only. Audit and Preflight cannot issue a grant."""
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
                           ('14','d2a372a7643531df1d53c4cb7368add56d014ae0')]:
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
import s314_cli as previous
import s315_archive as archive
import s315_engine as engine
import s315_policy as p

ACTIONS = previous.ACTIONS
GUIDE = ('Astra 신규 U2 한 표본. 기존 소모·미결 125440000, 정산 9814000, 노출 135254000 유지. '
         '신규 163840000, 위험 합계 299094000 nUSD. 공급자 상한·최종 청구 미확인. '
         '모델 360000000 → 496472000 (+136472000), S3 500000000 → 614400000 (+114400000). '
         '표준 글로벌 USD/백만 입력 8, 읽기 0.4, 출력 40, 쓰기 30분 10, 12시간 20. count 무료 전제. '
         '비표시 한 줄씩 Enter, Ctrl+U 지우기, Esc 중단. CLAIM 선점 후 영구 소모. 재시도 금지.')


def observe(book):
    at = book.clock.now()
    panel = engine.Questions('Refresh',[*p.FACTS,'organization_limit','project_limit','funds_limit'],
                             min(at+3600,(engine.day(at)+1)*86400-9*3600))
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
        return obs
    return panel.ask('funds_limit','ENFORCED YYYYMM 0.50 REMAINING 실제순액 또는 미표시만 ENFORCED YYYYMM '
                     '0.50 NOT_DISPLAYED. 미확인 ?, 오류 ERROR, 상충 CONFLICT',balance)


def preflight(book):
    book.check_install()
    now = book.clock.now()
    costs = p.projection(book.prior,now)
    blocks = list(costs['shortfalls'])
    decisions = ['OWNER_AUTHORITY','SINGLE_SAMPLE_SCOPE','FOUR_HOLDS','PROVIDER_BOUND_EXCEPTION']
    state = dict(history='SPENT',sol='GRADED_PASS',astra='UNAVAILABLE',csv=book.prior['additional']['status'],
                 costs=costs,external_bill='NOT_VERIFIED',live_dispatch='HOLD',claim='UNCLAIMED',
                 adoption='PENDING',account='UNKNOWN',permission='NONE',run='HOLD')
    claimed = ledger.exists(book.anchor) or ledger.exists(book.log)
    steps = list(ACTIONS[1:7])
    if ledger.exists(book.prep):
        _,form = book.latest()
        try:
            book.validate(form,now)
            state.update(account='OBSERVED',costs=form['costs'])
            steps = steps[{'refresh':1,'review':2,'practice':3}[form['kind']]:]
            if ledger.exists(book.decision_path(form)):
                book.permission(form,now)
                state.update(adoption='RECORDED')
                decisions = []
                blocks = [key for key in blocks if key not in p.GAPS]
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
        if engine.deadline(dict(obs=dict(expires=now+3600)),now)-now<124:
            blocks.append('TIME_SHORT')
        blocks.append('SEPARATE_RISK_BUDGET_AND_EXECUTION_APPROVAL')
    return dict(state,blockers=blocks+(['FINAL_CONFIRMATION'] if steps else []),pending=steps)


def dispatch(book,action):
    check(type(book) is engine.Sample and not book.memory and action in ACTIONS,'LANE')
    if action=='Preflight':
        return preflight(book)
    if action in ('Reconcile','Export'):
        report = engine.reconcile(book)
        if action=='Export':
            def stable():
                check(engine.reconcile(book)==report,'AUDIT_CHANGED')
            campaign_offline.publish(book.root/('result-'+digest(report)[:24]+'.json'),report,stable)
            stable()
        return report
    print(GUIDE,flush=True)
    if action=='Run':
        check(ledger.exists(book.anchor/'grant') and ledger.exists(book.log/'grant'),'ISSUE_REQUIRED')
        return engine.run(book)
    book.vacant()
    if action=='Refresh':
        return book.refresh(observe(book))
    _,row = book.latest()
    book.validate(row,book.clock.now())
    end = min(row['obs']['expires'],(engine.day(row['at'])+1)*86400-9*3600)
    print('대상 지문',*(v[:12] for v in book.prior['target'].values()),'관측 만료',engine.expiry(end),
          '비용 nUSD',row['costs'],'결정 순서',*p.AMEND,'claim',*p.required(row['obs']),'final')
    if action=='Review':
        book.panel = engine.Questions(action,['review'],end)
        return book.step('review',book.decide)
    if action=='Practice':
        check(row['kind']=='review','ORDER')
        book.panel = engine.Questions(action,(*engine.base.personal.TARGET,'tracking','practice'),end)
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


def execute(action,head,tree,pin):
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
    hist = p.parent
    def sources():
        for repo,name,tip,parent,version in (
            (REPO,p.ROOT,head,p.PARENT,tree),
            (previous.REPO,hist.ROOT,p.PARENT,hist.PARENT,p.TREE),
            (previous.archive.s313_cli.REPO,hist.parent.ROOT,hist.PARENT,hist.parent.PARENT,hist.TREE),
            (previous.s312_cli.REPO,hist.previous.ROOT,hist.parent.PARENT,hist.previous.SOURCE_PARENT,hist.parent.TREE),
            (previous.archive.source.parent.REPO,hist.old.ROOT,hist.previous.PARENT,hist.old.PARENT,hist.previous.TREE)):
            check(repo==local/(name+'-src'),'HISTORICAL_SOURCE')
            campaign_offline.source(repo,tip,parent,version)
        check(owner==s2_actions.operator(),'OPERATOR_CHANGED')
    sources()
    p.policy()
    prior,unchanged = archive.historical(local,owner,pin)
    def stable():
        sources()
        unchanged()
        p.check_files()
    if not ledger.exists(root):
        check(action=='Audit' and not ledger.exists(local/p.ANCHOR),'MISSING_INSTALLATION')
        security.create_private(root)
    context = archive.binding(root,'operator',head,tree,owner,prior)
    verify,stamp = archive.acceptance(root,context,stable,action=='Audit')
    if action in ('Audit','Verify'):
        print(action,'SOL=GRADED_PASS CSV='+prior['additional']['status'],'PENDING=125440000 EXPOSURE=135254000',
              'MEMORY=4/1 LIVE_DISPATCH=HOLD REAL_CALLS=0 SHA256='+stamp)
        return
    def guard():
        verify()
        stable()
    book = engine.Sample(root,context,guard,ledger.Clock())
    result = dispatch(book,action)
    if result is not None and 'disposition' in result:
        result = {k:result[k] for k in ('disposition','http_attempts','tools','evaluation','settled_nusd',
                  'combined_unresolved','combined_nusd','external_bill','stop','live_dispatch')}
    if action=='Preflight':
        print(action,result,'SHA256='+stamp)
    else:
        print(action,result if result is not None else 'RECORDED')


if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except (Exception,KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc,Stop) else type(exc).__name__
        print(code if re.fullmatch('[a-zA-Z0-9_]{1,64}',code) else 'LOCAL_CHECK')
        sys.exit(4)
