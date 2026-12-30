"""Versioned U2-only candidate. Historical replay cannot grant current authority."""
from dataclasses import asdict
from datetime import datetime

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
from ai_chem_agent import (account, capacity, check, key_limit as key, personal,
                           persistence, profiles, remainder, risk, security)
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_agent.smoke_store import day
from ai_chem_agent.smoke_wire import Question
import campaign_offline as old
import campaign_review as review

ROOT = 'AI-Chem-B4-B3-8'
ANCHOR = 'AI-Chem-S3-U2-once-v1'
HOTFIX = '2993f74bc381820dbd2016b7f510c8bed6022202'
TREE = '04089707b6a03118c6e2474733e58da42a4f9c58'
BASE = remainder.BASE.with_name('ei_c2_b4_b38_policy')
PIN = '6f446229de6027913d8d198c5da387db6758d9b12f4f448fb552adffa89fbc05'
TEXT = '4c0ca9272da122e07c6d0b9df1b108690c47a789effc6a34010267c053e18c53'
MODELS = profiles.MODELS[2:]
RESERVE = dict(zip(MODELS,(20480000,81920000)))
TOTAL = 2*sum(RESERVE.values())
TOOL = 'get_available_resources'
ACTIONS = ('S3Preflight','S3Refresh','S3ReleaseReview','S3Practice','S3Issue','S3Run',
           'S3Reconcile','ExportS3Report','S3Revoke')
FACTS = {
    'custody':'기존 조직·전용 프로젝트·유일한 전용 키와 소유권 동일, 권한 및 변경 반영 확인',
    'access':'Sol·Astra와 두 POST에 대한 제한된 쓰기 권한 확인',
    'exclusive':'이번 달 본인 단독 사용, 다른 키·사용자·자동 작업 없음',
    'attribution':'Usage·기존 CSV·기록에서 S2 네 쌍 모두 월별 대조, 무료 S1 외 추가 활동·조정 없음',
    'pricing':'표준 공개 글로벌 텍스트 요율, 별도 계약·지역 할증 없음, 무료 count와 표시 단가 일치',
}
DECISIONS = {
    'enact':'제안된 B3.8 부속 정책을 이 한 번에 한해 적용',
    'transition':'부분 채점 S2 통과자만 후속 탐색. 전 모델 비교·순위·재시도·S4 제외',
    'luna':'과거 Luna 한 건만 2560000 nUSD 전액 유지한 채 진행. CSV 106900은 별도 차감하지 않음',
    **remainder.RISKS,
    'truncation':'1024 출력에 추론 포함. 품질 저하 또는 두 번째 입력 초과로 도중 중단될 수 있음',
    'account':'계정·키·이력과 관측 시각, 미확인 항목 및 전용 범위 재확인',
    'price':'Sol·Astra에 표시된 가격과 과금 범위 적용 확인. 외부 청구액 미검증',
    'budget':'이번 4회 생성에 한해 내부 예산 204800000 nUSD 승인',
    'issue':'표시된 버전·설치·대상·기간의 S3 U2 일회 실행 승인',
}


def matrix():
    rows = {}
    for m in MODELS:
        q = Question('S3','U2',m,1024)
        try:
            pair = q.build()
            rows[m] = dict(first=pair.binding,count_bytes=len(pair.count),create_bytes=len(pair.create),
                           reserve_each=RESERVE[m],tariff=digest(asdict(tariff(m,1798588800,False))))
        finally:
            q.conv.close()
    return rows


def specification():
    previous = remainder.policy()
    return dict(id='EI-S3-U2-B3.8-v1',status='PROPOSED',active=False,default='STRICT',
                provider_bound='UNVERIFIED',external_bill='NOT_VERIFIED',operational_budget=0,
                prior_policy=remainder.PIN,prior_text=remainder.TEXT,hotfix=HOTFIX,prior=review.BASE,
                order=list(MODELS),matrix=matrix(),price=profiles.PRICE_VERSION,review_utc='2026-12-30',
                turn_order=['count','generation','synthetic:'+TOOL,'count','generation','grade'],
                dynamic='same-session:prefix+exact-reasoning-and-call+canonical-receipt:call_id:v1',
                input_limit=2048,output_limit=1024,max_http=8,max_tools=2,candidate_nusd=TOTAL,
                ceilings_nusd=previous['candidate_nusd'],monthly_key=key.CAP,prior_debit=sum(risk.ESTIMATE),
                exception='ONLY_ORIGINAL_UNSETTLED_LUNA_FULL_HOLD',retry=False,next_stage=False,
                approval_seconds=900,observation_seconds=3600,minimum_send_seconds=31,
                decisions=list(DECISIONS),notice=digest([FACTS,DECISIONS]))


def check_files():
    raw,md = [BASE.with_suffix(ext).read_bytes() for ext in ('.json','.md')]
    check(sha256(raw)==PIN and sha256(md)==TEXT and md.count(b'~~~json\n'+raw+b'~~~')==1,
          'ADDENDUM_CHANGED')
    return loads(raw)


def policy():
    p = check_files()
    check(canonical(p)==canonical(specification()),'POLICY_SCOPE')
    for m,k in zip(MODELS,(1,4)):
        for n in (2048,8192):
            amount = profiles.maximum(m,n,1024)
            check(amount==k*(5000*n+10000*1024) and (n!=2048 or amount==RESERVE[m]),'RATE')
    return p


def retained(folder,report,event,scope):
    """Compare all three actual B3.7 seals against independent B3.6 reconstruction."""
    check(folder.name==old.ROOT and report['commit']==HOTFIX and report['tree']==TREE and
          report['evidence_scope']==scope and scope in ('ISOLATED_HTTP','PROVIDER_USAGE'),'ARCHIVE_SCOPE')
    seal = dict(proof=digest(report),installation=persistence.identity(folder,True))
    full = dict(report,s3=review.readiness(report,review.trace_contract()))
    files = {'review.json':seal,old.REPORT:full,'offline-receipt.json':dict(seal,export=digest(full))}
    check({p.name for p in folder.iterdir()}==set(files),'HOTFIX_FILES')
    pins = []
    for name,value in files.items():
        path = folder/name
        pins.append([persistence.identity(path),digest(value)])
        check(path.read_bytes()==canonical(value),'HOTFIX_CHANGED')
    check(report['effective_unresolved']==1 and report['overall_grade']=='PARTIAL'
          and report['requests']==8 and report['external_bill']=='NOT_VERIFIED'
          and report['csv_observation_nusd']==106900 and report['settled_nusd']==6682000
          and report['unresolved_nusd']==2560000 and report['exposure_nusd']==9242000
          and report['remainder']['all_correct'] and len(report['models'])==4,'S2_CHANGED')
    history = []
    for i,m in enumerate(profiles.MODELS):
        row = report['models'][m]
        paid = (0,604000,1126000,4952000)[i]
        held = 0 if i else 2560000
        grade = ('UNAVAILABLE','INTENT_FAIL','GRADED_PASS','GRADED_PASS')[i]
        check((row['grade'],row['settled_nusd'],row['unresolved_nusd'],row['policy_debit_nusd'])
              ==(grade,paid,held,risk.ESTIMATE[i]) and row['http']==[200,200],'S2_CHANGED')
        history.append(dict(model=m,sent=int(datetime.fromisoformat(row['generation_kst']).timestamp()),
                            paid=paid,held=held,debit=risk.ESTIMATE[i],grade=grade))
    check(event['reserved']==2560000 and event['inputs']==report['models'][profiles.MODELS[0]]['count_tokens']
          and event['sent']==history[0]['sent'] and account.pin(event['request'])
          and set(event['target'])==set(personal.TARGET) and all(map(account.pin,event['target'].values())),
          'INCIDENT_CHANGED')
    return dict(archive=report['archive'],receipts=digest(pins),proof=report['proof'],incident=digest(event),
                target=event['target'],history=history,evidence=scope)


def observation(at,values,org,project,balance):
    check(values==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    check(balance not in ('?','-','ERROR','CONFLICT',''),'BALANCE_UNKNOWN' if balance in ('?','-','')
          else 'BALANCE_'+balance)
    return dict(at=at,expires=at+3600,facts=values,
                limits={name:key.parse(name,value,observed=at)
                        for name,value in zip(personal.LIMITS,(org,project))},
                funds=capacity.limit(balance))


def window(obs,now):
    at,end = obs['at'],obs['expires']
    check(at<=now<end==at+3600 and day(at)==day(now),'OBSERVATION_EXPIRED')
    check(obs['facts']==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    limits = obs['limits']
    for name in personal.LIMITS[:2]:
        check(not key.reason(name,limits,at,end) and limits[name]['mode']!='ALERT','ACCOUNT_LIMIT')
    funds = obs['funds']
    month,net = funds['month'],funds['remaining_nusd']
    start,last = key.month_window(month)
    check(start<=at<end<=last,'MONTH_WINDOW')
    expected = dict(mode='ENFORCED',month=month,start=start,end=last,source=key.SOURCES['key_limit'],
                    configured_nusd=key.CAP,observed_nusd=net,remaining_nusd=net,
                    basis='NOT_DISPLAYED' if net is None else 'REMAINING')
    check(digest(expected)==digest(funds),'KEY_HARD_LIMIT')
    return start,net


def budget(prior,obs,now):
    start,net = window(obs,now)
    at = obs['at']
    rows = prior['history']
    check(len(rows)==4 and max(r['sent'] for r in rows)<=at,'HISTORY_TIME')
    # Charge even a prior ambiguous rollover to this month if any timezone can place it here.
    same = [r for r in rows if r['sent']>=start-26*3600]
    gross = sum(r['debit'] for r in same)
    daily = sum(r['debit'] for r in rows if day(r['sent'])==day(now))
    caps = check_files()['ceilings_nusd']
    check(sum(r['debit'] for r in rows)==284160000 and
          all(v<=caps['request'] and 2*v+rows[i]['paid']<=caps['models'][i]
              for i,v in enumerate(RESERVE.values(),2)) and TOTAL<=caps['stage']
          and daily+TOTAL<=caps['daily'] and 284160000+TOTAL<=caps['campaign']
          and gross+TOTAL<=key.CAP,'BUDGET')
    if net is not None:
        check(integer(net,TOTAL,key.CAP),'REMAINING')
        check(net==key.CAP-sum(r['paid'] or 106900 for r in same),'BALANCE_CONFLICT')
    return dict(prior_month=gross,prior_day=daily,previous_exposure=9242000,reserve=TOTAL,
                campaign_debit=284160000+TOTAL,margin=key.CAP-gross-TOTAL,net=net)


def required(obs):
    omit = {k for k,v in obs['limits'].items() if not key.hidden(k,v)}
    if obs['funds']['basis']=='REMAINING':
        omit.update(capacity.EXTRA)
    return [k for k in DECISIONS if k not in omit]
