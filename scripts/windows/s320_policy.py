"""One prospective console decision. No B3.19 grant or observation is reusable."""
from dataclasses import asdict
from pathlib import Path

from ai_chem_agent import check, capacity
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s319_policy as old
from s319_policy import (gate, base, INPUT, OUTPUT, MODELS, ORDER, TTL, PENDING, TOTAL,
                         allocations, gaps, tranches, Question)

ROOT = 'AI-Chem-B4-B3-20'
ANCHOR = ROOT+'-once'
PARENT = '7631d167c82b7d61321727756987a8c81901f9a9'
TREE = '6690a0b7b2aa53965266ff09bd08cf0a33e5f0e4'
RESULT = '8ef32eef0fed40415aee95f2f56753b231e14b9b1770e3c7304f986d3dbaaaa1'
TIP = '59fbc1869bcf54e7709a96926f12f1db0fb6e93372b210b6d0e9fef9d1260bbd'
DOC = Path(__file__).resolve().parents[2]/'docs/phase_2'
PIN = 'da388838cdeabfa602db80261681380111570afa66daff97bd9c723feba05a39'
TEXT = '9ab861ca9eccb1417712e0996af17fd912a17569abe4d55aac5ceb8daf20b705'
MATRIX = 'c219ab89c51ecf91ca617ed68b0e6ca7d25af3eaef12a7ee1b2c2e9804fe9e31'
PAID = old.PAID+6742000
PRIOR = PAID+PENDING
SESSION = 240
MIN_RUN = 4*SESSION+300
MIN_ISSUE = 4*SESSION+600
LABEL = 'AI-Chem-S2-Key'
SUMMARY = (
    'B3.20 단일안 · 개인 계약·한도·묶음 심의 변경권 보유, 상위 개별 동의 의무·기관 금지 없음',
    '이전 Sol S2 유료 2회 HOLD 보존. 세 번째 Sol S2 → Astra S2 → Sol R1 → Astra R1 신규 유료 표본',
    '기존 S2/S3 PARTIAL · 미결 4건 125440000 유지 · 기존 정산 30112000 · S5·순위 보류',
    'CSV 이후 S4 생성 4건 포함 S2 4 + S3 7 + S4 4 및 무료 계수 외 사용·정정·지연 없음',
    '동일 전용 키 단독 사용, 두 모델·두 POST 권한, 자금·보관 조건과 월 강제 한도 반영 직접 확인',
    '표준 글로벌 USD/백만 입력·읽기·쓰기30m/12h·출력 Sol 2/0.1/2.5/5/10, Astra 8/0.4/10/20/40',
    '계수 무료, 지역·부가·도구 할증 없음. 거절·중단·캐시·청구 지연·잔액 오차·실제 초과 위험 수용',
    '공급자 상한·외부 청구 미검증. 표시 순액 미제공 시 UNKNOWN, 전량 내부 약정으로만 심의',
    '한 번만 $0.691200 내부 예약. 24 HTTP·합성 도구 8회 이하, 재시도·차액 재사용 불가',
    '요청 30초, 세션 송신 240초, 관측 3600초, 발급 최대 1800초. 자정·변경·철회 우선',
    '승인 = 위 사실 진술과 표시된 정책·범위·증액·위험·예산 일괄 채택. 실행 입력 후 선점 즉시 영구 소모',
    '하나라도 불명·미동의·변경 시 취소. 기존 권한 불승계. 발송 후 철회해도 비용은 유지.')
DEFAULT = dict(org='NOT_VISIBLE',project='NOT_VISIBLE',balance='NOT_DISPLAYED',wrong='STOP')


def matrix():
    return dict(old.matrix(),version='B3.20',parent_matrix=old.MATRIX,sample=3)


def limits(proposed):
    previous = dict(old.limits(True),daily=1000000000)
    return (dict(previous,stage=2073600000,sol=538726000,astra=2155352000,daily=2319360000,
                 month=2500000000) if proposed else previous)


def specification():
    data = old.specification()
    for k in ('facts','amend','decisions'):
        del data[k]
    return dict(data,version='B3.20',parent=PARENT,tree=TREE,parent_policy=old.PIN,
                parent_text=old.TEXT,anchor=ANCHOR,matrix=MATRIX,predecessor=RESULT,tip=TIP,
                previous=limits(False),proposed=limits(True),paid=PAID,notice=digest(SUMMARY),
                nonce='INSTALLATION_AND_PROPOSAL',decisions=['BUNDLE','PAID_EXECUTION'],
                defaults=DEFAULT,session_seconds=SESSION,min_issue=MIN_ISSUE,min_run=MIN_RUN,
                network_seconds=30,post_receive='LOCAL_ONLY_AFTER_EXPIRY',interface='CONSOLE')


def artifact(name,pin):
    raw = (DOC/('ei_c2_b4_b320_'+name)).read_bytes()
    check(sha256(raw)==pin,'B320_DIGEST')
    return raw


def check_files():
    raw = artifact('policy.json',PIN)
    check(artifact('policy.md',TEXT).count(b'~~~json\n'+raw+b'~~~')==1,'B320_TEXT')
    artifact('matrix.json',MATRIX)
    return loads(raw)


def policy():
    rule = check_files()
    check(canonical(rule)==canonical(specification()) and
          canonical(loads(artifact('matrix.json',MATRIX)))==canonical(matrix()),'B320_POLICY')
    return rule


def projection(prior,now):
    period = gate.period(prior['ledger'],now)
    check(now>=prior['complete'] and period['campaign']==2280960000 and
          prior['models']==dict(zip(MODELS,(400486000,1602392000))) and
          [v for _,v in prior['ledger'][-2:]]==[TOTAL,TOTAL],'HISTORY')
    rule = check_files()
    values = old.old.accumulate(period,prior['models'],allocations())
    values['stage'] += 2*TOTAL
    proposed = dict(rule['proposed'])
    proposed['daily'] = min(proposed['daily'],max(rule['previous']['daily'],values['daily']))
    if values['month']<=rule['previous']['month']:
        proposed['month'] = rule['previous']['month']
    blocks = gaps(values,proposed)
    if not period['clear_window']:
        blocks['MONTH_WINDOW'] = None
    for model in MODELS:
        if digest(asdict(tariff(model,now,False)))!=rule['rates'][model]:
            blocks['PRICE_CHANGED'] = None
    start,_ = base.key.month_window(period['utc_month'])
    observed = sum(amount for at,amount in prior['reference'] if at>=start-26*3600)
    return dict(prior=period,values=values,shortfalls=gaps(values,rule['previous']),
                proposed=proposed,after_amendment=blocks,observed=observed,reserve=TOTAL,
                remaining_internal=proposed['month']-values['month'],combined_risk=PRIOR+TOTAL,released=0)


def offer(prior,at,fields):
    costs = projection(prior,at)
    return {**DEFAULT,'key':'2.50' if costs['proposed']['month']==2500000000 else '2.00',**fields}


def budget(prior,at,fields):
    costs = projection(prior,at)
    check(not costs['after_amendment'],'LIMIT_SCOPE')
    check(set(fields)==set(DEFAULT)|{'key'} and fields['wrong'] in ('STOP','CONTINUE')
          and fields['key'] in ('2.00','2.50'),'OFFER')
    check(fields['org'] in ('NO_LIMIT','NOT_VISIBLE') and fields['project']=='NOT_VISIBLE','ACCOUNT_LIMIT')
    for name,k in zip(base.personal.LIMITS[:2],('org','project')):
        value = base.key.parse(name,fields[k],observed=at)
        check(not base.key.reason(name,{name:value},at,at+3600) and
              value['mode']!='ALERT','ACCOUNT_LIMIT')
    month = costs['prior']['utc_month']
    funds = capacity.limit('ENFORCED '+month+' '+fields['key']+' '+fields['balance'])
    key,net = funds['configured_nusd'],funds['remaining_nusd']
    check(key>=costs['values']['month'],'LIMIT_MONTH')
    if net is not None:
        check(integer(net,TOTAL,key),'REMAINING')
        check(net==key-costs['observed'],'BALANCE_CONFLICT')
    return dict(costs,net=net,key=key,remaining_internal=key-costs['values']['month'])
