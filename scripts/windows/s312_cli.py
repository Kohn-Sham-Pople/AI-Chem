"""Separate Windows install. Acceptance cannot select a sender or issue authority."""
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
    ten,eleven = (local/('AI-Chem-B4-B3-%s-src'%i) for i in (10,11))
    for path,commit in [(ten,'6dca870596a51fba063d9d9f46ca478f7bca92fe'),
                        (eleven,'e8b0a8d21a990ec007a293d46bb967c8fbd1912f')]:
        git = ['git','--no-optional-locks','-c','core.fsmonitor=false','-C',str(path)]
        if (subprocess.check_output(git+['rev-parse','HEAD']).strip().decode()!=commit or
                subprocess.check_output(git+['status','--porcelain','--untracked-files=all'])):
            raise SystemExit('HISTORICAL_SOURCE')
    sys.path[:0] = list(map(str,[ten/'scripts/windows',ten/'agent_host',ten/'src',
                                 eleven/'scripts/windows',REPO/'scripts/windows']))

from ai_chem_agent import Stop, check, persistence, security, smoke_secret
from ai_chem_agent.smoke_policy import digest
import campaign_offline
import s3_book
import s3_engine
import s312_archive as archive
import s312_engine as engine
import s312_policy as p

ACTIONS = ('Preflight','Refresh','Review','Practice','Adopt','Issue','Run','Reconcile','Export')
GUIDE = ('B3.12 · gpt-6.2-sol U2 독립 표본 1회. 이전 두 실행권 소모 유지. '
         '기존 미결 104960000, 노출 111642000, 외부 청구·공급자 상한 미검증. '
         '두 생성 각 20480000 nUSD, 입력 2048, 추론 포함 출력 1024, 무료 count 2회 전제. '
         'USD/백만 입력 2, 읽기 0.1, 출력 10, 쓰기 30분 2.5, 12시간 5. '
         '계정·가격·활동 변경 시 중단 및 철회. 비표시 한 줄씩 Enter, Ctrl+U 삭제, Esc 취소. '
         'Issue 선점 즉시 영구 소모. Run 진입 후 취소해도 재전송 불가.')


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
    projection = p.projection(book.prior,now)
    state = dict(history='VERIFIED',week=book.prior['weekly'],technical='OFFLINE_VERIFIED',
                 authority='OWNER_DECISION_REQUIRED',adoption='PENDING',permission='NONE',
                 calendar=projection.get('reason','OPEN'),account='UNREVIEWED',balance='UNKNOWN',
                 prior_grants='SPENT',claim='UNCLAIMED',run='NOT_READY',live_dispatch='HOLD',
                 pending=['Refresh','Review','Practice','Adopt','Issue','Run'],projection=projection)
    claimed = s3_book.exists(book.anchor) or s3_book.exists(book.log)
    if claimed:
        state.update(claim='SPENT',pending=[],run='HOLD',authority='NO_NEW_GRANT',
                     adoption='CLOSED',account='NOT_REASSESSED')
        if s3_book.exists(book.stopped):
            return dict(state,permission='REVOKED')
        if s3_book.exists(book.used):
            return dict(state,permission='CONSUMED')
        if not all(s3_book.exists(d/'grant') for d in (book.log,book.anchor)):
            return dict(state,permission='INCOMPLETE')
    if s3_book.exists(book.prep):
        _,row = book.latest()
        try:
            book.validate(row,now)
            state.update(account='OBSERVED',balance=row['obs']['funds']['basis'],
                         costs=row['costs'],pending=state['pending'][
                             {'refresh':1,'review':2,'practice':3}[row['kind']]:])
            if s3_book.exists(book.decision_path(row)):
                book.permission(row,now)
                state.update(authority='OWNER_ATTESTED',adoption='RECORDED',
                             pending=[] if claimed else ['Issue','Run'])
            if claimed:
                auth = book.authority(True,book.requests)
                state.update(permission='CURRENT',run='FINAL_CHECKS_REQUIRED',
                             seconds=auth['end']-book.clock.now(),pending=['Run'])
        except Stop as exc:
            state.update(run='HOLD',reason=str(exc),permission='INVALID',
                         pending=[] if claimed else ['Refresh'])
    return state


def dispatch(book,action):
    check(type(book) is engine.Independent and not book.memory and action in ACTIONS,'LANE')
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
        check(projection['status']=='ACCOUNT_REVIEW_REQUIRED',projection.get('reason','WINDOW'))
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


def revoke(root,anchor):
    # Also permit permanent withdrawal after adoption but before Issue.
    if not s3_book.exists(anchor):
        security.verify(root,directory=True,root=True)
        decisions = sorted(root.glob('adoption-*.json'))
        check(decisions,'NO_ADOPTION')
        release = s3_book.read(decisions[0])['release']
    else:
        s3_book.checked_directory(anchor)
        release = s3_book.read(anchor/'claim')['release']
    check(engine.confirm('revoke',release),'DECLINED')
    if not s3_book.exists(anchor):
        try:
            security.create_private(anchor)
        except FileExistsError:
            pass
    s3_book.revoke(anchor,release,s3_book.Clock())


def execute(action,head,tree,audit_pin):
    import agent
    import s2_actions
    check(os.name=='nt' and action in ('Audit','Verify','Revoke',*ACTIONS)
          and all(re.fullmatch('[a-f0-9]{40}',v) for v in (head,tree))
          and re.fullmatch('[a-f0-9]{64}',audit_pin),'ENTRY')
    local = Path(os.environ['LOCALAPPDATA'])
    root = local/p.ROOT
    check(REPO==local/(p.ROOT+'-src'),'SOURCE_LOCATION')
    agent.confined(root)
    campaign_offline.source(REPO,head,p.SOURCE_PARENT,tree)
    p.check_files()
    if action=='Revoke':
        # Emergency revocation does not require a still-valid account observation.
        anchor = local/p.ANCHOR
        revoke(root,anchor)
        print('REVOKED')
        return
    owner = s2_actions.operator()
    prior,seals,unchanged = archive.historical(local,owner,audit_pin)
    p.policy()
    def stable():
        unchanged()
        campaign_offline.source(REPO,head,p.SOURCE_PARENT,tree)
        campaign_offline.source(archive.parent.REPO,p.PARENT,p.old.PARENT,p.TREE)
        check(owner==s2_actions.operator(),'OPERATOR_CHANGED')
        p.check_files()
        p.old.check_files()
    stable()
    if not s3_book.exists(root):
        check(action=='Audit' and not s3_book.exists(local/p.ANCHOR),'MISSING_INSTALLATION')
        security.create_private(root)
    release = archive.binding(root,'operator',head,tree,owner,prior,seals)
    verify = archive.acceptance(root,release,stable,action=='Audit')
    if action in ('Audit','Verify'):
        print('B311=VERIFIED WEEK=ARITHMETIC_ONLY PENDING=104960000 EXPOSURE=111642000',
              'MEMORY=4/1 MISSING=2/0 SCOPE=OFFLINE_ONLY REAL_CALLS=0 LIVE_DISPATCH=HOLD')
        return
    def guard():
        verify()
        stable()
    book = engine.Independent(root,release,guard,s3_book.Clock())
    result = dispatch(book,action)
    if result is not None and 'disposition' in result:
        result = {k:result[k] for k in ('disposition','http_attempts','tools','settled_nusd',
                  'combined_unresolved','external_bill','stop','live_dispatch')}
    print(action,result if result is not None else 'RECORDED')


if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except (Exception,KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc,Stop) else type(exc).__name__
        print(code if re.fullmatch('[A-Za-z0-9_]{1,64}',code) else 'LOCAL_CHECK')
        sys.exit(4)
