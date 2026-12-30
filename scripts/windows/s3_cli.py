"""Windows B3.8. Two offline actions and an explicit, separate operator lane."""
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if __name__=='__main__':
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and
            sys.flags.utf8_mode and os.name=='nt'):
        raise SystemExit('ISOLATION_REQUIRED')
    sys.path[:0] = [str(HERE),str(REPO/'agent_host'),str(REPO/'src')]

from ai_chem_input.provenance import canonical, sha256
from ai_chem_agent import (Stop, boundary_check, check, key_limit, operations as ops,
                           persistence, reconciliation, security, smoke_secret)
from ai_chem_agent.smoke_policy import digest,scope
import campaign_offline as old
import campaign_review as review
import s3_policy as p
import s3_engine as engine
from s3_book import Book, Clock, exists, revoke

OFFLINE = ('ArchiveCheck','MemoryAcceptance')
GUIDE = """선별 탐색만 가능 · 일반 실행 HOLD · 공급자 상한과 외부 청구 미검증
S3Preflight → S3Refresh → S3ReleaseReview → S3Practice → S3Issue → S3Run
→ S3Reconcile → ExportS3Report. 중단은 별도 창 S3Revoke. 자동 재시도 없음.
확인 사항은 기존 대상·권한, 이번 달 단독 사용 및 네 모델 활동 대조, 표준 가격, 한도 화면입니다.
관측은 최대 1시간, 승인은 최대 900초 또는 관측 만료·한국 날짜 경계까지입니다.
입력은 비표시, 대소문자 구별. 한 줄씩 한 번 붙여넣고 Enter, Ctrl+U 전체 삭제, Esc 취소.
연습에는 키 불필요. 실행 직전 공개 조직·프로젝트 ID, 키 표시명, 공개 Tracking ID를 대조하고 비밀키는 마지막 전용 창에만 입력.
S2 내부정산 6682000 + Luna 미결 2560000 = 9242000 nUSD. CSV 106900 참고만 유지.
같은 달 보수 차감 284160000, 월 키 한도 500000000. 신규 최대 204800000, 여유 11040000.
Sol → Astra 각각 count 0 → 생성 20480000 / 81920000 → 모의 도구 1 → 같은 단가로 2턴.
각 입력 2048, 추론 포함 출력 1024. 표준 USD/백만 입력·읽기·출력·쓰기 30분·12시간
Sol 2/0.1/10/2.5/5, Astra 8/0.4/40/10/20. count 무료 전제. 다른 조건이면 중단하세요.
선점 후 거절·오류·철회·만료도 영구 소모. 계정·사용·요율 변경 시 중단하고 즉시 철회하세요."""
PROMPTS = dict(p.DECISIONS,claim='지금 일회권을 되돌릴 수 없게 선점. 이후 중단해도 재발급 금지',
               review='대상·원장·가격·예약·행렬 검토 완료',practice='비밀키 없는 입력 연습',
               final='변경 없음, 남은 시간 확인. 지금 최대 8 HTTP로 유료 실행',
               revoke='이 일회권을 영구 철회. 이미 보낸 요청의 과금 가능성 유지')


def confirm(name,token):
    phrase = name.upper()+' '+token[:10]
    return smoke_secret.hidden(PROMPTS[name]+'\n동의 시 정확히 입력  '+phrase)==phrase


def interview(clock):
    at = clock.now()
    ask = smoke_secret.hidden
    answers = {k:ask(label+' · 직접 확인 시 YES, 미확인 ?') for k,label in p.FACTS.items()}
    org = ask('조직 Spend 미표시 NOT_VISIBLE, 명시적 무제한 NO_LIMIT, 미확인 ?')
    project = ask('프로젝트 Spend 미표시 NOT_VISIBLE, 미확인 ?')
    funds = ask('키 월 한도 예 ENFORCED 202612 0.50 REMAINING 0.4932111\n'
                '순액 항목 자체가 없을 때만 ENFORCED 202612 0.50 NOT_DISPLAYED. '
                '미확인 ?, 오류 ERROR, 상충 CONFLICT')
    return p.observation(at,answers,org,project,funds)


def memory(root,binding):
    """Deterministic time and private, disposable authority, never a live ticket."""
    with boundary_check.no_external_io(), TemporaryDirectory(dir=root) as temp:
        lane = Path(temp)/'memory'
        security.create_private(lane)
        fixed = SimpleNamespace(now=lambda:1802649600)  # 2027-02-15 UTC
        fixture = dict(binding,lane='memory',installation=persistence.identity(lane,True))
        book = Book(lane,fixture,lambda:None,fixed)
        def choose(name,token):
            return name in PROMPTS and len(token)==64
        obs = p.observation(fixed.now(),dict.fromkeys(p.FACTS,'YES'),'NOT_VISIBLE','NOT_VISIBLE',
                            'ENFORCED 202702 0.50 NOT_DISPLAYED')
        book.refresh(obs)
        book.step('review',choose)
        book.step('practice',choose)
        book.issue(choose)
        peer = engine.Memory()
        result = engine.run(book,choose,peer)
        check(result==engine.reconcile(Book(lane,fixture,lambda:None,fixed))
              and result['disposition']=='COMPLETE' and result['tools']==2
              and result['http_attempts']==len(peer.sent)==8 and result['unresolved_nusd']==0
              and result['settled_nusd']==53760000,'MEMORY_ACCEPTANCE')
        return dict(scope='MEMORY_ONLY',http=8,tools=2,settled_nusd=result['settled_nusd'],
                    real_calls=0,live_dispatch='HOLD',operational_budget=0,release=digest(binding))


def verify_file(path,value):
    security.verify(path)
    check(path.read_bytes()==canonical(value),'RECEIPT_CHANGED')


def offline(root,binding,action,guard):
    stamp = root/'verified-archive.json'
    proof = dict(release=digest(binding),prior=digest(binding['prior']),policy=p.PIN)
    if action=='ArchiveCheck':
        old.publish(stamp,proof,guard)
        guard()
        print('기존 설치·원장·Hotfix 세 파일 대조 PASS · S2 PARTIAL · Luna 미결 유지')
        return
    verify_file(stamp,proof)
    receipt = root/'offline.json'
    check(action=='MemoryAcceptance','OFFLINE_ONLY')
    result = memory(root,binding)
    guard()
    old.publish(receipt,result,guard)
    guard()
    print('S3 U2 오프라인 PASS · 독립 재생 PASS · 모의 HTTP 8, 도구 2 · 예약 204800000 nUSD')
    print('실전 HOLD · 승인 없음 · 예산 0 · 실제 호출 0 · 다음 단계 S3Preflight 별도 검토')


def report(book,result,export):
    if export:
        path = book.root/('s3-'+digest(result)[:24]+'.json')
        def stable():
            check(engine.reconcile(book)==result,'AUDIT_CHANGED')
        stable()
        old.publish(path,result,stable)
        stable()
    print('S2 PARTIAL · 이전 9242000 nUSD · S3',result['disposition'],'HTTP 시도',result['http_attempts'],
          '도구',result['tools'],'정산',result['settled_nusd'],'보류',result['unresolved_nusd'],
          '합산',result['combined_nusd'],'외부 미검증')
    for m,v in result['models'].items():
        print(m,'턴',len(v['turns']),v['grade'])
    if result['stop']:
        print('중단',result['stop']['reason'],'원본 보존 후 사용 내역 대조. 재전송 금지')
    check(result['disposition']=='COMPLETE','HOLD')


def operator(book,action):
    print(GUIDE)
    if action in ('S3Reconcile','ExportS3Report'):
        report(book,engine.reconcile(book),action=='ExportS3Report')
        return
    if action=='S3Preflight':
        book.vacant()
        print('이력·정책·모의 경로 PASS · 아직 미승인 · 다음 S3Refresh')
        return
    if action=='S3Refresh':
        book.vacant()
        print('기록 완료',book.refresh(interview(book.clock)))
    else:
        _,row = book.latest()
        obs = row['obs']
        print('관측 잔여 초',obs['expires']-book.clock.now(),'순액 근거',obs['funds']['basis'],
              '월 보수 여유',row['costs']['margin'],'실측 순액',row['costs']['net'])
        print('조직·프로젝트',*(obs['limits'][k]['mode'] for k in ('organization_limit','project_limit')),
              '키 월',obs['funds']['month'],'· 가격 2026-12-27 · 공급자 상한 미확인')
        print('대상 지문',*(v[:12] for v in book.prior['target'].values()),'검토 지문',book.identity[:12])
        if action=='S3ReleaseReview':
            book.step('review',confirm)
        elif action=='S3Practice':
            book.step('practice',confirm)
        elif action=='S3Issue':
            auth = book.issue(confirm)
            print('승인 잔여 초',auth['end']-book.clock.now())
        elif action=='S3Run':
            auth = book.authority()
            print('남은 초',auth['end']-book.clock.now(),'매 요청 31초 이상 확보. 실행 진입 즉시 소모.')
            report(book,engine.run(book,confirm),False)
            return
        else:
            raise Stop('ORDER')
    print('다음 수동 단계',p.ACTIONS[p.ACTIONS.index(action)+1])


def execute(action,head,tree):
    import agent
    from ai_chem_agent.readiness import zone_ready
    check(os.name=='nt' and all(re.fullmatch('[0-9a-f]{40}',x) for x in (head,tree))
          and action in (*OFFLINE,*p.ACTIONS),'WINDOWS_REQUIRED')
    root = Path(os.environ['LOCALAPPDATA'])/p.ROOT
    check(REPO==root.with_name(p.ROOT+'-src'),'SOURCE_LOCATION')
    agent.confined(root)
    previous = root.with_name(ops.REMAINDER_ROOT)
    hot = root.with_name(old.ROOT)
    def sources():
        old.source(REPO,head,p.HOTFIX,tree)
        old.source(hot.with_name(old.ROOT+'-src'),p.HOTFIX,old.PARENT,p.TREE)
        old.source(previous.with_name(previous.name+'-src'),review.BASE,ops.B36_PARENT,review.TREE)
        return True
    sources()
    agent.contract_check(agent.CONTRACT)
    persistence.native_locations(previous)
    security.verify(previous,directory=True,root=True)
    agent.runtime(previous,False)
    check(agent.windows_setup(SimpleNamespace(action=action,child=True),previous) and zone_ready(),'RUNTIME')
    if not exists(root):
        check(action=='ArchiveCheck','OFFLINE_REQUIRED')
        security.create_private(root)
    if action=='S3Revoke':
        persistence.identity(root,True)
        # No expensive historical replay, account validity or unexpired grant needed to stop.
        anchor = root.parent/p.ANCHOR
        security.verify(anchor,directory=True,root=True)
        claim = ops.read_record(anchor/'claim')
        check(confirm('revoke',claim['release']),'DECLINED')
        revoke(anchor,claim['release'],Clock())
        print('철회됨 · 기존 요청 보존 · 재전송 금지')
        return
    binding,guard,ready = archive_binding(root,head,tree,previous,hot,sources)
    if action in OFFLINE:
        offline(root,binding,action,guard)
        return
    operator(Book(root,binding,ready,Clock()),action)


def archive_binding(root,head,tree,previous,hot,sources):
    """Reconstruct the B3.8 context without issuing, exporting or running."""
    import s2_actions
    installation = persistence.identity(root,True)
    policy = p.policy()
    start = old.snapshot(previous)
    report37,book36 = old.replay_inputs(previous,sources)
    report37.update(commit=p.HOTFIX,tree=p.TREE,archive=start)
    def history():
        return p.retained(hot,report37,book36.old.event,'PROVIDER_USAGE')
    prior = history()
    tracking = book36.evidence()['key_digest']
    prior = dict(prior,tracking=tracking)
    def csv_pins():
        return digest([sha256(reconciliation.read(path)) for path in book36.old.paths])
    pins = csv_pins()
    binding = dict(lane='operator',installation=installation,operator=s2_actions.operator(),prior=prior,
                   source=scope(head),tree=tree,policy=p.PIN,text=p.TEXT,matrix=digest(policy['matrix']),csv=pins)
    def guard():
        check(sources() and old.snapshot(previous)==start and dict(history(),tracking=tracking)==prior and csv_pins()==pins
              and s2_actions.operator()==binding['operator'],'ARCHIVE_CHANGED')
    guard()
    def ready():
        guard()
        verify_file(root/'verified-archive.json',dict(release=digest(binding),prior=digest(prior),policy=p.PIN))
        verify_file(root/'offline.json',dict(scope='MEMORY_ONLY',http=8,tools=2,settled_nusd=53760000,
                    real_calls=0,live_dispatch='HOLD',operational_budget=0,release=digest(binding)))
    return binding,guard,ready


if __name__=='__main__':
    try:
        execute(*sys.argv[1:])
    except (Exception,KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc,Stop) else type(exc).__name__
        print(code if re.fullmatch('[a-zA-Z0-9_]{1,64}',code) else 'LOCAL_CHECK')
        sys.exit(4)
