"""B3.23 Windows entry. Automatic actions can only audit, verify and project."""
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
                           ('18','76c34c1c07b8bb68651a3863e7f6ec0bc5ada138'),
                           ('19','7631d167c82b7d61321727756987a8c81901f9a9'),
                           ('20','c6f430118e6f9938003c9716c70d02c0b8a17131'),
                           ('21','156a60169b4a469281749b884b3c7c8a24a36ee4'),
                           ('22','6656611e17d5f73b71a204cbc6d5d3b71ddf4074')]:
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
import threading
import time
import s322_cli as old
import s323_policy as p
import s323_archive as archive
import s323_book as engine
import s323_session as session
import s323_console as console
from s320_metrics import Meter


def predecessor_pin(local):
    # Select the original audit via B322, then rederive its chain in historical().
    root = local/p.old.ROOT
    ledger.checked_directory(root)
    launch = ledger.read(root/'installation')
    pin = launch.get('audit')
    check(isinstance(pin,str) and re.fullmatch('[a-f0-9]{64}',pin)
          and launch==dict(head=p.PARENT,tree=p.TREE,audit=pin),'B322_INSTALLATION')
    return pin


def progress(meter,done):
    while not done.wait(15):
        if meter.stage in ('review','credential','final','finished'):
            continue
        left = max(0,int(meter.until-time.time())) if meter.until else '-'
        print(*meter.status,meter.stage,'경과',(time.monotonic_ns()-meter.start)//10**9,
              '초 · 남은 초',left,flush=True)


def publish(book,write):
    with book.meter.span('publication'):
        report = session.reconcile(book)
        path = book.root/('result-'+digest(report)[:24]+'.json')

        def stable():
            check(session.reconcile(book)==report,'AUDIT_CHANGED')
        if write:
            campaign_offline.publish(path,report,stable)
        s3_cli.verify_file(path,report)
        stable()
    return report


def summary(report):
    joint = report['s4']
    print('S4 혼합 선정',joint['passed'],'/4 · 기존 HTTP/도구',joint['selected_http'],joint['selected_tools'],
          '· 전체 시도',joint['all_s4_http'],joint['all_s4_tools'],'· 이전 단계 신규 0 · S2/S3 부분 완료')
    print('기존 S5 B3.22 소모 · Sol PARTIAL/UNAVAILABLE · Astra NOT_RUN · COMPOUND 원인 미상')
    print('신규 S5 통과',sum(r['evaluation']=='GRADED_PASS' for r in report['sessions']),'/2')
    print('S5 HTTP/도구',report['http'],report['tools'],'세션 정상 종료',report['terminated_normally'],
          '평가 종료',report['assessment_complete'],'선정 P1 통과',report['all_correct'])
    print('소모',report['consumed'],'원장',report['tip'],'보고서',digest(report))
    print('예약/누적 노출/월 총약정/월 판단 nUSD',report['reserved'],report['exposure'],
          report['budget']['values']['month'],report['budget']['monthly'])
    print('다음 검토 · 누적 평가 및 비용 결산. 순위·전체 EI 통과·HPC 진입 보류')
    for row in report['sessions']:
        print(row['model'],row['case'],row['execution'],row['send_state'],row['evaluation'],row.get('grade_source','-'),
              'HTTP',row['http'],'도구',row['evidence_verified'],'내부 정산/미결 nUSD',row['settled'],
              row['pending'],'세션 초',round(row.get('session_ns',0)/1e9,3),'HTTP 초',
              round(sum(row['count_us']+row['generation_us'])/1e6,3),
              '지연 기록',row.get('late_local',False),'미전송 사유',row.get('unsent','-'))
    if report['stop']:
        print('중단',report['stop'])
    print('합산 정산/미결 nUSD',report['combined_paid'],report['combined_pending'],
          '외부 청구 미검증 · 기존 일회권 소모 · 재전송 금지')
    if report['disposition']=='HOLD':
        print('기존 자료 보존 후 동일 명령으로 읽기 전용 대조만 가능')


def closing(report,root):
    stop = report['stop'] or {}
    index = stop.get('session',next((i for i,r in enumerate(report['sessions'],1)
                                     if r.get('diagnostic')),2))
    row = report['sessions'][index-1]
    diag = row.get('diagnostic',{})
    turn = stop.get('turn',diag.get('turn',4))
    code = stop.get('reason',report['disposition'])
    paths = ','.join(c['path'] for c in diag.get('changes',[])) or '-'
    location = root/('result-'+digest(report)[:24]+'.json')
    print('모델',row['model'],'턴',turn,'도구',(*p.plan.NAMES,'PLAN')[turn-1],
          '상태',code,'진단',diag.get('code','-'),'경로',paths,'HTTP',report['http'],
          '소모',report['consumed'],'보고서',location,'다음', '보존·Report 대조만' if stop else '누적 평가·비용 검토',
          flush=True)


def install(root,binding,stable,action,create):
    receipt = dict(release=digest(binding),archive=binding['prior']['archive'],
                   predecessor=p.RESULT,version='B3.23',http_memory=16,tools=6,
                   authorization=False,live_dispatch='HOLD',operational_budget=0)
    audit,seal = root/'audit.json',root/'verified.json'
    marker = dict(audit=digest(receipt),installation=binding['installation'],authority=False)
    if create:
        check(action=='Audit' and {f.name for f in root.iterdir()}=={'installation'},'INSTALLATION')
        archive.simulate(root)
        campaign_offline.publish(audit,receipt,stable)

    def guard():
        stable()
        s3_cli.verify_file(audit,receipt)
        if action not in ('Audit','Verify') or ledger.exists(seal):
            s3_cli.verify_file(seal,marker)
    guard()
    if action=='Verify':
        campaign_offline.publish(seal,marker,guard)
        guard()
    return guard,digest(marker)


def execute(action,head,tree,meter):
    check(os.name=='nt' and action in ('Audit','Verify','Start','Check','Report') and
          all(re.fullmatch('[a-f0-9]{40}',v) for v in (head,tree)),'ENTRY')
    import agent
    import s2_actions
    local = Path(os.environ['LOCALAPPDATA'])
    root = local/p.ROOT
    agent.confined(root)
    check(REPO==local/(p.ROOT+'-src'),'SOURCE_LOCATION')
    launch = root/'installation'
    pin = predecessor_pin(local)
    manifest = dict(head=head,tree=tree,audit=pin)
    owner = s2_actions.operator()

    def sources():
        campaign_offline.source(REPO,head,p.PARENT,tree)
        for module,rule in ((old,p),(old.old,p.old),(old.old.old,p.old.old),(old.old.old.old,p.old.old.old),
                           (old.old.old.old.old,p.old.old.old.old),
                           (old.old.old.old.old.previous,p.old.old.old.old.old)):
            check(module.REPO==local/(rule.old.ROOT+'-src'),'HISTORICAL_SOURCE')
            campaign_offline.source(module.REPO,rule.PARENT,rule.old.PARENT,rule.TREE)
        old.old.old.old.old.previous.previous.sources(
            local,p.old.old.old.old.old.old.PARENT,p.old.old.old.old.old.old.TREE)
        check(owner==s2_actions.operator(),'OPERATOR_CHANGED')

    meter.stage = 'source'
    sources()
    p.policy()
    meter.stage = 'B322_history'
    with meter.span('history'):
        prior,unchanged = archive.historical(local,owner,pin,ledger.Clock())

    def stable():
        with meter.span('source'):
            sources()
        with meter.span('snapshot'):
            unchanged()
            check(ledger.read(launch)==manifest,'INSTALLATION_CHANGED')

    meter.stage = 'installation'
    create = not ledger.exists(root)
    if create:
        check(action=='Audit' and not ledger.exists(local/p.ANCHOR),'MISSING_INSTALLATION')
        security.create_private(root)
        ledger.append(launch,manifest)
    ledger.checked_directory(root)
    binding = engine.binding(root,prior,owner,head,tree,'operator')
    guard,stamp = install(root,binding,stable,action,create)
    with meter.span('audit'):
        book = engine.Campaign(root,binding,guard,ledger.Clock(),meter=meter)
    if action=='Report':
        print(digest(publish(book,False)))
        return
    if action in ('Audit','Verify'):
        costs = p.projection(prior,book.clock.now())
        before = time.monotonic_ns()
        book.check_install()
        ns = time.monotonic_ns()-before
        print(action,'B322=HOLD_SPENT S4=SELECTED_4_OF_4 MEMORY_ONLY=16 REAL_CALLS=0',
              'GUARD_BUDGET='+('REVIEW' if ns*19>=60*10**9 else 'WITHIN_ESTIMATE'),
              'CHECK_MS='+str(ns//1000000),'SESSION_CHECK_MS='+str(11*ns//1000000),'MONTH_GROSS_NUSD='+str(costs['values']['month']),
              'CANDIDATE_NUSD='+str(costs['eligible']),
              'KEEP_2_50_IF_ADOPTED='+str(costs['remaining_internal']+costs['eligible']>=0),
              'SHA256='+stamp)
        return

    console.interactive()
    if action=='Start' and not ledger.exists(book.anchor):
        try:
            panel = console.Console(book,archive.public(prior))
            with meter.span('console'):
                panel.run()
        except (Exception,KeyboardInterrupt) as error:
            if not ledger.exists(book.anchor):
                raise
            print('선점 후 중단',safe(error),'· 재전송 없음')
    meter.stage = 'export'
    try:
        report = publish(book,action=='Start')
        other = subprocess.check_output(
            [sys.executable,'-I','-S','-B','-X','utf8',__file__,'Report',head,tree],
            stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=600)
        check(other.decode('ascii').strip()==digest(report),'REPORT_CHANGED')
    except Exception as exc:
        print('보고서 확인 중단 · 전송 여부 추정 금지 · 기존 자료 보존',safe(exc))
        raise Stop(safe(exc)) from None
    # Publication itself cannot be included in the bytes whose verification it measures.
    # Keep first-run timings separate from immutable results and replay disposition.
    if book.active is not None:
        profile = dict(report=digest(report),metrics_ns=meter.report(),
                       elapsed_ns=time.monotonic_ns()-meter.start)
        campaign_offline.publish(root/('timing-'+digest(profile)[:24]+'.json'),profile,guard)
    meter.stage = 'finished'
    summary(report)
    print('독립 대조 완료',digest(report),'발행 ns',meter.report()['publication'][1])
    closing(report,root)
    if report['disposition']=='HOLD':
        return 4


def safe(exc):
    if isinstance(exc,KeyboardInterrupt):
        return 'CANCELLED'
    if isinstance(exc,FileNotFoundError):
        name = Path(exc.filename or '').name
        allowed = {'installation','audit.json','verified.json','receipt.json','claim','grant','started','final'}
        if re.fullmatch('result-[a-f0-9]{24}.json',name):
            return 'MISSING_RESULT'
        if re.fullmatch('e[0-9]{3}',name):
            return 'MISSING_JOURNAL'
        if name.lower().endswith('.csv'):
            return 'MISSING_CSV'
        return 'MISSING_'+(name.split('.')[0].upper() if name in allowed else 'ARCHIVE')
    return str(exc) if isinstance(exc,Stop) and re.fullmatch('[A-Z0-9_]{1,64}',str(exc)) else 'LOCAL_CHECK'


if __name__=='__main__':
    meter = Meter()
    done = threading.Event()
    if sys.argv[1:2]in (['Start'],['Check']):
        threading.Thread(target=progress,args=(meter,done),daemon=True).start()
    try:
        sys.exit(execute(*sys.argv[1:],meter=meter) or 0)
    except (Exception,KeyboardInterrupt) as exc:
        if sys.argv[1:2]in (['Start'],['Check']):
            print('오류 · 기존 설치, CSV, 원장과 선점 기록 보존. 누락 파일·지문·한도 확인 후 대조하세요.')
        if sys.argv[1:2] in (['Start'],['Check']):
            print('단계',meter.stage)
            print('모델',meter.status[0],'턴',meter.status[2],'도구 - 오류',safe(exc),
                  '경로 - HTTP 미확인 소모 미확인 보고서',local/p.ROOT,'다음 기록 보존·단계 확인')
        else:
            print(safe(exc))
        sys.exit(4)
    finally:
        done.set()
