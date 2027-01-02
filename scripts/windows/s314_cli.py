"""B3.14 Windows acceptance and separately selected owner actions."""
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
    ten,eleven,twelve,thirteen = (local/('AI-Chem-B4-B3-%s-src'%i) for i in ('10','11','12a','13'))
    for path,commit in [(ten,'6dca870596a51fba063d9d9f46ca478f7bca92fe'),
                        (eleven,'e8b0a8d21a990ec007a293d46bb967c8fbd1912f'),
                        (twelve,'ae7556a27545e16e9c34273023c975896ebc9f37'),
                        (thirteen,'e233c709feac8ea7cfe6482bc08b030d3ac01904')]:
        git = ['git','--no-optional-locks','-c','core.fsmonitor=false','-C',str(path)]
        if (path.resolve()!=path or subprocess.check_output(git+['rev-parse','HEAD']).strip().decode()!=commit
                or subprocess.check_output(git+['status','--porcelain','--untracked-files=all'])):
            raise SystemExit('HISTORICAL_SOURCE')
    sys.path[:0] = list(map(str,[ten/'scripts/windows',ten/'agent_host',ten/'src',
                                 eleven/'scripts/windows',twelve/'scripts/windows',thirteen/'scripts/windows',
                                 REPO/'scripts/windows']))

from ai_chem_agent import Stop, check, security, smoke_secret
from ai_chem_agent.smoke_policy import digest
import campaign_offline
import s3_book
import s3_engine
import s312_cli
import s314_archive as archive
import s314_engine as engine
import s314_policy as p

ACTIONS = ('Preflight','Refresh','Review','Practice','Adopt','Issue','Run','Reconcile','Export')
GUIDE = ('B3.14 · 독립 Sol U2 1회. 기존 소모 유지. 미결 125440000, 정산 6682000, 노출 132122000. '
         '약정 83046000 + 신규 40960000 = 124006000. 기존 모델 한도 90000000, 부족 34006000. '
         'S3 450560000, 캠페인 734720000. 노출+신규 173082000 nUSD. 외부 청구·공급자 상한 미검증. '
         '표준 글로벌 USD/백만 입력 2, 읽기 0.1, 출력 10, 쓰기 30분 2.5, 12시간 5. count 무료 전제. '
         '비표시 한 줄씩 Enter. Esc 취소. Issue 선점은 영구 소모. 철회 후 재개 금지.')


def observe(clock):
    at = clock.now()
    ask = smoke_secret.hidden
    facts = {k:ask(v+' · 직접 확인 YES, 미확인 ?') for k,v in p.FACTS.items()}
    return p.observation(at,facts,
        ask('조직 Spend 미표시 NOT_VISIBLE, 명시적 무제한 NO_LIMIT, 미확인 ?'),
        ask('프로젝트 Spend 미표시 NOT_VISIBLE, 미확인 ?'),
        ask('ENFORCED YYYYMM 0.50 REMAINING 실제순액 또는 미표시만 ENFORCED YYYYMM 0.50 '
            'NOT_DISPLAYED. 미확인 ?, 오류 ERROR, 상충 CONFLICT'))


def preflight(book):
    book.check_install()
    now = book.clock.now()
    costs = p.projection(book.prior,now)
    blocks = list(costs['shortfalls'])
    decisions = ['OWNER_AUTHORITY','SINGLE_SAMPLE_SCOPE','FOUR_HOLDS','PROVIDER_BOUND_EXCEPTION']
    state = dict(history='SPENT',csv=book.prior['shift']['status'],costs=costs,
                 external_bill='NOT_VERIFIED',live_dispatch='HOLD',claim='UNCLAIMED',
                 adoption='PENDING',account='UNKNOWN',permission='NONE',run='HOLD')
    claimed = s3_book.exists(book.anchor) or s3_book.exists(book.log)
    steps = list(ACTIONS[1:7])
    if claimed:
        state['claim'] = 'SPENT'
    if s3_book.exists(book.prep):
        _,form = book.latest()
        try:
            book.validate(form,now)
            state.update(account='OBSERVED',costs=form['costs'])
            steps = steps[{'refresh':1,'review':2,'practice':3}[form['kind']]:]
            if s3_book.exists(book.decision_path(form)):
                book.permission(form,now)
                state.update(adoption='RECORDED')
                decisions = []
                blocks = []
                steps = ['Issue','Run']
        except Stop as exc:
            blocks.append(str(exc))
    if state['account']=='UNKNOWN':
        blocks.extend(['CURRENT_ACTIVITY','PRICE_REGION','KEY_BALANCE','ACCOUNT_LIMITS'])
    blocks.extend(decisions)
    if claimed:
        steps = []
        if s3_book.exists(book.stopped):
            blocks.append('REVOKED')
        elif s3_book.exists(book.used):
            blocks.append('CONSUMED')
        elif not all(s3_book.exists(folder/'grant') for folder in (book.anchor,book.log)):
            blocks.append('PARTIAL_CLAIM')
        else:
            try:
                book.authority(True,book.requests)
                state.update(permission='CURRENT',run='FINAL_CHECKS_REQUIRED')
                steps = ['Run']
            except Stop as exc:
                blocks.append(str(exc))
    else:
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
    print(GUIDE)
    if action=='Run':
        check(s3_book.exists(book.anchor/'grant') and s3_book.exists(book.log/'grant'),'ISSUE_REQUIRED')
        return engine.run(book)
    book.vacant()
    if action=='Refresh':
        projection = p.projection(book.prior,book.clock.now())
        print('기존 한도와 부족액',projection)
        return book.refresh(observe(book.clock))
    _,row = book.latest()
    book.validate(row,book.clock.now())
    print('대상 지문',*(v[:12] for v in book.prior['target'].values()),'관측 만료',row['obs']['expires'],
          '비용 nUSD',row['costs'],'결정 순서',*p.AMEND,'claim',*p.required(row['obs']),'final')
    if action=='Review':
        return book.step('review',book.decide)
    if action=='Practice':
        check(row['kind']=='review','ORDER')
        s3_engine.targets(book.prior)
        print('연습용 형식만 표시. 실제 결정마다 다른 문구가 표시됩니다. 비밀키 입력 금지.')
        for name in (*p.AMEND,'claim',*p.required(row['obs']),'final'):
            print(name.upper(),'<화면의 10자리 지문>',engine.NOTICE[name])
        return book.step('practice',book.decide)
    if action=='Adopt':
        return book.adopt()
    check(action=='Issue','ORDER')
    grant = book.issue()
    return dict(permission='ISSUED',seconds=grant['end']-book.clock.now())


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
        s312_cli.revoke(root,local/p.ANCHOR)
        print('REVOKED')
        return
    owner = s2_actions.operator()
    def sources():
        for repo,name,tip,parent,version in (
            (REPO,p.ROOT,head,p.PARENT,tree),
            (archive.s313_cli.REPO,p.parent.ROOT,p.PARENT,p.parent.PARENT,p.TREE),
            (s312_cli.REPO,p.previous.ROOT,p.parent.PARENT,p.previous.SOURCE_PARENT,p.parent.TREE),
            (archive.source.parent.REPO,p.old.ROOT,p.previous.PARENT,p.old.PARENT,p.previous.TREE)):
            check(repo==local/(name+'-src'),'HISTORICAL_SOURCE')
            campaign_offline.source(repo,tip,parent,version)
        check(owner==s2_actions.operator(),'OPERATOR_CHANGED')
    sources()
    prior,unchanged = archive.historical(local,owner,pin)
    p.policy()
    def stable():
        sources()
        unchanged()
        p.check_files()
    if not s3_book.exists(root):
        check(action=='Audit' and not s3_book.exists(local/p.ANCHOR),'MISSING_INSTALLATION')
        security.create_private(root)
    context = archive.binding(root,'operator',head,tree,owner,prior)
    verify,stamp = archive.acceptance(root,context,stable,action=='Audit')
    if action in ('Audit','Verify'):
        print(action,'CSV=ARITHMETIC_MATCH_ONLY PENDING=125440000 EXPOSURE=132122000',
              'MEMORY=4/1 LIVE_DISPATCH=HOLD REAL_CALLS=0 SHA256='+stamp)
        return
    def guard():
        verify()
        stable()
    book = engine.Sample(root,context,guard,s3_book.Clock())
    result = dispatch(book,action)
    if result is not None and 'disposition' in result:
        result = {k:result[k] for k in ('disposition','http_attempts','tools','settled_nusd',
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
