"""Dedicated B3.9 entry. Offline verbs cannot enter the operator path."""
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if __name__=='__main__':
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and
            sys.flags.utf8_mode and os.name=='nt'):
        raise SystemExit('ISOLATION_REQUIRED')
    sys.path[:0] = [str(HERE),str(REPO/'agent_host'),str(REPO/'src')]

from ai_chem_agent import Stop, check, operations as ops, persistence, security, smoke_secret
from ai_chem_agent.smoke_policy import digest, scope
import campaign_offline as archive
import campaign_review as review
import s3_cli as old
import s3_engine
import s3_policy as legacy
from s3_book import Book, Clock, exists, revoke
import s39_policy as p
import s39_acceptance as offline
import s39_incident as incident
import s39_exports
import s39_engine as engine

ACTIONS = ('AstraRefresh','AstraReview','AstraPractice','AstraIssue','AstraRun',
           'AstraReconcile','ExportAstraReport','AstraRevoke')
NOTICE = dict(old.PROMPTS,**p.DECISIONS)
NOTICE.update(final='변경 없음. 지금 Astra에만 최대 4 HTTP 유료 실행',
              practice='대상 형식 대조·비밀키 없는 문구 연습 완료')
GUIDE = """실전 HOLD · 오프라인 인수와 유료 승인 분리 · 공급자 상한과 외부 청구 미확인
AstraRefresh → AstraReview → AstraPractice → AstraIssue → AstraRun → AstraReconcile → ExportAstraReport
별도 창 AstraRevoke. 전용 대상, 이번 달 활동·표준 가격·한도 관측, 공개 대상 입력 연습 후 개별 결정.
선점은 AstraIssue의 CLAIM 동의 직후. 이후 취소·오류·만료·철회도 영구 소모. 재발급·재전송 없음.
관측 1시간, 승인 최대 900초 또는 관측 만료·한국 자정까지. 매 요청 31초 확보.
비표시 한 줄씩 Enter, Ctrl+U 삭제, Esc 취소. 실행 때도 공개 조직·프로젝트·키 표시명·Tracking ID 대조.
비밀키는 실행 최종 확인 후 전용 창에서만. 변경 시 중지·철회. 이미 보낸 요청의 비용은 남습니다.
과거 내부 6682000, Luna·Sol 보류 23040000. 약정 284160000 + 204800000은 전액 유지.
신규 Astra U2 2턴, 무료 count 두 번과 생성 두 번, 합성 도구 한 번. 각 2048 입력·추론 포함 1024 출력.
표준 USD/백만 입력 8, 읽기 0.4, 출력 40, 30분·12시간 쓰기 10·20. 회당 81920000 nUSD.
월 설정 500000000, 12월 합계 652800000 차단. 실제 청구와 별개. 사고 세부 원인은 미상."""


def confirm(name,token):
    phrase = name.upper()+' '+token[:10]
    return smoke_secret.hidden(NOTICE[name]+'\n동의 시 정확히 입력  '+phrase)==phrase


def operator(book,action):
    print(GUIDE)
    if action in ('AstraReconcile','ExportAstraReport'):
        result = engine.reconcile(book)
        if action=='ExportAstraReport':
            def stable():
                check(engine.reconcile(book)==result,'AUDIT_CHANGED')
            archive.publish(book.root/('astra-'+digest(result)[:24]+'.json'),result,stable)
            stable()
        print('실행 대조',result['disposition'],'중단',result['stop'],'신규 내부 정산',result['settled_nusd'],
              '신규 보류',result['unresolved_nusd'],'전체 노출',result['combined_nusd'],'nUSD · 실전 HOLD')
        return
    if action=='AstraRefresh':
        book.vacant()
        at = book.clock.now()
        ask = smoke_secret.hidden
        answers = {k:ask(label+' · 직접 확인 시 YES, 미확인 ?') for k,label in p.FACTS.items()}
        obs = p.observation(at,answers,ask('조직 Spend 미표시 NOT_VISIBLE, 명시 무제한 NO_LIMIT, 미확인 ?'),
            ask('프로젝트 Spend 미표시 NOT_VISIBLE, 미확인 ?'),
            ask('ENFORCED YYYYMM 0.50 REMAINING 순액 또는 항목 자체가 없을 때만 ENFORCED YYYYMM 0.50 NOT_DISPLAYED'))
        print(book.refresh(obs))
    else:
        _,row = book.latest()
        obs = row['obs']
        print('관측 잔여 초',obs['expires']-book.clock.now(),'월·순액 근거',obs['funds']['month'],
              obs['funds']['basis'],'한도',*(v['mode'] for v in obs['limits'].values()),row['costs'])
        print('대상 지문',*(v[:12] for v in book.prior['target'].values()),'검토 지문',book.identity[:12])
        print('선점 뒤 결정 순서',' → '.join(p.required(obs)))
        if action=='AstraReview':
            book.step('review',confirm)
        elif action=='AstraPractice':
            book.vacant()
            s3_engine.targets(book.prior)
            book.step('practice',confirm)
        elif action=='AstraIssue':
            print('승인 만료 시각 UTC epoch',book.issue(confirm)['end'])
        elif action=='AstraRun':
            print('승인 잔여 초',book.authority()['end']-book.clock.now(),'실행 진입 즉시 소모')
            result = engine.run(book,confirm)
            print('결과',result['disposition'],'실전 HOLD · 다음 AstraReconcile')
            check(result['disposition']=='COMPLETE','HOLD')
            return
        else:
            raise Stop('ORDER')
    print('다음 수동 단계',ACTIONS[ACTIONS.index(action)+1])


def execute(action,head,tree):
    import agent
    from ai_chem_agent.readiness import zone_ready
    check(os.name=='nt' and all(re.fullmatch('[0-9a-f]{40}',x) for x in (head,tree))
          and action in (*offline.STEPS,'S3UsageCheck',*ACTIONS),'WINDOWS_REQUIRED')
    root = Path(os.environ['LOCALAPPDATA'])/p.ROOT
    check(REPO==root.with_name(p.ROOT+'-src'),'SOURCE_LOCATION')
    agent.confined(root)
    previous = root.with_name(ops.REMAINDER_ROOT)
    hot = root.with_name(archive.ROOT)
    history = root.with_name(legacy.ROOT)
    def sources():
        archive.source(REPO,head,p.PARENT,tree)
        archive.source(history.with_name(history.name+'-src'),p.PARENT,legacy.HOTFIX,p.TREE)
        archive.source(hot.with_name(hot.name+'-src'),legacy.HOTFIX,archive.PARENT,legacy.TREE)
        archive.source(previous.with_name(previous.name+'-src'),review.BASE,ops.B36_PARENT,review.TREE)
        return True
    if action=='AstraRevoke':
        archive.source(REPO,head,p.PARENT,tree)
        anchor = root.parent/p.ANCHOR
        security.verify(anchor,directory=True,root=True)
        token = ops.read_record(anchor/'claim')['release']
        check(confirm('revoke',token),'DECLINED')
        revoke(anchor,token,Clock())
        print('철회됨 · 원장 보존 · 재전송 금지')
        return
    sources()
    agent.contract_check(agent.CONTRACT)
    persistence.native_locations(previous)
    security.verify(previous,directory=True,root=True)
    agent.runtime(previous,False)
    check(agent.windows_setup(SimpleNamespace(action=action,child=True),previous) and zone_ready(),'RUNTIME')
    p.policy()
    security.verify(history,directory=True,root=True)
    legacy_binding,_,ready = old.archive_binding(history,p.PARENT,p.TREE,previous,hot,sources)
    book = Book(history,legacy_binding,ready,Clock())
    evidence = incident.audit(book)
    def guard():
        ready()
        check(incident.snapshot(book)==evidence['archive'],'INCIDENT_CHANGED')
    guard()
    if not exists(root):
        check(action==offline.STEPS[0],'OFFLINE_REQUIRED')
        security.create_private(root)
    binding = dict(lane='operator',installation=persistence.identity(root,True),
                   operator=legacy_binding['operator'],prior=dict(book.prior,s3=evidence),
                   source=scope(head),tree=tree,policy=p.PIN,text=p.TEXT)
    if action in offline.STEPS:
        offline.accept(root,binding,guard,action)
    elif action=='S3UsageCheck':
        result = s39_exports.inspect(root.with_name('AI-Chem-S3-Sol-exports'),binding['prior'])
        guard()
        print('선택 대조',result,'· 원장 변경 없음')
    else:
        operator(engine.Followup(root,binding,lambda:offline.verify(root,binding,guard),Clock()),action)


if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except (Exception,KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc,Stop) else type(exc).__name__
        print(code if re.fullmatch('[a-zA-Z0-9_]{1,64}',code) else 'LOCAL_CHECK')
        sys.exit(4)
