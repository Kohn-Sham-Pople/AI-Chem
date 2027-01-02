"""Fixed S4 order. Forecasts never generate a permit, grant or charge."""
from dataclasses import asdict
from pathlib import Path

from ai_chem_agent import check, profiles, boundary_check, adapter, compatibility, smoke_wire
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s317_policy as old
from s317_policy import base, gate, INPUT, OUTPUT, PENDING, PAID, PRIOR, required, gaps

ROOT = 'AI-Chem-B4-B3-18'
ANCHOR = old.ANCHOR  # B317 calls CREATE_NEW on this exact directory.
PARENT = 'a216fe7fa124e52e69a06ff11eab7f1f1fe4150b'
TREE = '3a0055da979e92a09dcbb1e1fd8ada2b05a0e302'
DOC = Path(__file__).resolve().parents[2]/'docs/phase_2'
PIN = 'd9c50d42b80bc6830d29edd4a452e9d9ab5841189e7d1e89b4bc939a7b49c664'
TEXT = 'eeca9cca7a958e286337aa20045020745903396536d8377dbe0b3a7f309b11af'
MATRIX = '6350048c539aace771973b73a9b006aa5d730b51a3cee7fceee53de11a5ecd02'
MODELS = (gate.SOL,gate.ASTRA)
ORDER = tuple((m,k) for k in ('S2','R1') for m in MODELS)
KEY = 2000000000
TTL = 1800
MIN_ISSUE = 24*31+600
MIN_RUN = 24*31+300
FACTS = dict(old.FACTS,
    rights='개인 계약·시간·한도·지출 변경권 보유. 두 모델 일괄 허용, 상위 금지·미확인 없음',
    access='Sol·Astra 모두와 두 POST 제한 쓰기 권한, 계정 보관 및 기관 정책 확인',
    month='월 경계와 전체 이력 확인. 활성 전용 키 USD 2.00 강제 한도 적용 완료, 반영 지연 없음',
    terms='표준 글로벌 USD/백만 입력·읽기·쓰기30m/12h·출력 Sol 2/0.1/2.5/5/10, Astra 8/0.4/10/20/40, 무료 count 확인',
    extras='지역·도구·할증·이외 추가 과금 없음, 거절·중단 요금 조건 확인')
AMEND = dict(
    owner=FACTS['rights'],
    partial='S2·S3 PARTIAL 및 평가 불가 세 건 유지. S4 두 모델만 진입',
    scope='Sol S2, Astra S2, Sol R1, Astra R1 순서만 일괄. B3.17과 배타. 순위·S5 금지',
    incidents=old.AMEND['incidents'],exception=old.AMEND['exception'],
    month='전용 키 월 0.50 → 2.00 적용을 직접 확인. 한도 집행 지연과 초과 가능',
    daily='KST 일 500000000 → 1000000000 nUSD',
    stage='S4 500000000 → 691200000 nUSD',
    sol_cap='Sol 누계 90000000 → 262246000 nUSD',
    astra_cap='Astra 누계 360000000 → 1049432000 nUSD',
    duration='이번 일회 캠페인 발급 후 900 → 최대 1800초. 관측·자정 우선. 자동 연장 없음',
    adopt='이번 설치와 관측에만 B3.18 채택. 아직 실행 승인 아님')
DECISIONS = dict(old.DECISIONS,
    key_delay='월 2달러 한도·잔액·예산은 별도. 집행 지연과 청구 초과 가능',
    dual_exposure='기존 147158000과 예약 691200000 합계 838358000 nUSD 및 초과 위험 수용',
    sol='기존 미결 유지. Sol 두 문항 각 69120000',
    astra='기존 미결 유지. Astra 두 문항 각 276480000',
    price=FACTS['terms'], budget='총 691200000 nUSD 전량 고정 약정. 차액 전용·해제 금지',
    issue='S4 네 세션 일괄 일회 승인. 중단하면 잔여 전송 불가. S5 제외')


def tranches(model,inputs):
    return [profiles.maximum(model,n,OUTPUT) for n in inputs]


def allocations():
    return [dict(model=m,case=k,turns=tranches(m,INPUT)) for m,k in ORDER]


TOTAL = sum(sum(r['turns']) for r in allocations())


def matrix():
    parent = old.policy()
    original = gate.artifacts()
    sessions = []
    for item in allocations():
        rows = [r for r in original['rows'] if (r['model'],r['case'])==(item['model'],item['case'])]
        check([r['reserved_nusd'] for r in rows]==item['turns'] and
              tuple(r['tokens'] for r in rows)==INPUT and
              all(r['output_limit']==OUTPUT for r in rows),'MATRIX')
        sessions.append(dict(item,rows=rows))
    return dict(stage='S4',sessions=sessions,parent_matrix=parent['matrix'],http=24,tools=8,
                synthetic=True,authority=False)


def specification():
    original = gate.specification()
    return dict(version='B3.18',parent=PARENT,tree=TREE,parent_policy=old.PIN,parent_text=old.TEXT,
                contract=original['contract'],anchor=ANCHOR,matrix=MATRIX,default='STRICT',
                active=False,status='PROPOSED',operational_budget=0,provider_bound='UNVERIFIED',
                external_bill='NOT_VERIFIED',live_dispatch='HOLD',ranking='HOLD',retry=False,
                stage='S4',allocations=allocations(),reserve=TOTAL,inputs=list(INPUT),output=OUTPUT,
                s5='FORECAST_ONLY',rates={m:original['tariffs'][m] for m in MODELS},
                previous=limits(False),proposed=limits(True),paid=PAID,pending=PENDING,released=0,
                facts=list(FACTS),amend=list(AMEND),decisions=list(DECISIONS),
                notice=digest([FACTS,AMEND,DECISIONS]),observation_seconds=3600,grant_seconds=TTL,
                min_issue=MIN_ISSUE,min_run=MIN_RUN,request_seconds=30,session_seconds=90)


def artifact(name,pin):
    raw = (DOC/('ei_c2_b4_b318_'+name)).read_bytes()
    check(sha256(raw)==pin,'B318_DIGEST')
    return raw


def check_files():
    raw = artifact('policy.json',PIN)
    check(artifact('policy.md',TEXT).count(b'~~~json\n'+raw+b'~~~')==1,'B318_TEXT')
    artifact('matrix.json',MATRIX)
    return loads(raw)


def policy():
    rule = check_files()
    check(canonical(rule)==canonical(specification()) and
          canonical(loads(artifact('matrix.json',MATRIX)))==canonical(matrix()),'B318_POLICY')
    return rule


def limits(proposed):
    data = old.check_files()
    caps = data['limits']
    previous = dict(request=caps['request'],stage=caps['stage'],daily=caps['daily'],
                    campaign=caps['campaign'],month=data['monthly_key'],
                    sol=caps['models'][2],astra=caps['models'][3])
    if not proposed:
        return previous
    return dict(previous,stage=691200000,daily=1000000000,month=KEY,sol=262246000,astra=1049432000)


def accumulate(period,models,items):
    charges = {m:sum(sum(i['turns']) for i in items if i['model']==m) for m in MODELS}
    total = sum(charges.values())
    return dict(stage=total,request=max(max(i['turns']) for i in items),
                sol=models[gate.SOL]+charges[gate.SOL],astra=models[gate.ASTRA]+charges[gate.ASTRA],
                **{k:period[k]+total for k in ('campaign','daily','month')})


def projection(prior,now):
    period = gate.period(prior['ledger'],now)
    check(now>=prior['complete'] and period['campaign']==898560000 and
          prior['models'][gate.SOL]==gate.p.parent.CAP and
          prior['models'][gate.ASTRA]==gate.p.CHANGES['model'],'HISTORY')
    rule = check_files()
    values = accumulate(period,prior['models'],allocations())
    proposed = rule['proposed']
    blocks = gaps(values,proposed)
    if not period['clear_window']:
        blocks['MONTH_WINDOW'] = None
    for m in MODELS:
        if digest(asdict(tariff(m,now,False)))!=rule['rates'][m]:
            blocks['PRICE_CHANGED'] = None
    start,_ = base.key.month_window(period['utc_month'])
    observed = sum(amount for at,amount in prior['reference'] if at>=start-26*3600)
    return dict(prior=period,values=values,shortfalls=gaps(values,rule['previous']),
                proposed=proposed,after_amendment=blocks,observed=observed,reserve=TOTAL,
                unchanged_daily_empty_day_gap=gate.difference(TOTAL,rule['previous']['daily']),
                remaining_internal=KEY-values['month'],combined_risk=PRIOR+TOTAL,released=0)


def forecast():
    """P1 uses only an in-process tape. No transport or campaign object can be supplied."""
    plans = []
    with boundary_check.no_external_io():
        for m in MODELS:
            q = smoke_wire.Question('S5','P1',m,OUTPUT)
            peer = smoke_wire.Replica()
            peer.begin('P1')
            counts = []
            try:
                for turn in range(4):
                    pair = q.build()
                    reply = peer.send(smoke_wire.COUNT,pair.count,30,lambda:False)
                    receipt = smoke_wire.count_receipt(pair,reply,m,tariff(m,0,True))
                    counts.append(receipt['verified_input_tokens'])
                    check(pair==q.current(),'P1_COUNT')
                    data = adapter.envelope(peer.send(smoke_wire.PATH,pair.create,30,lambda:False),m)
                    compatibility.generation_terms(data)
                    check(q.accept(data,adapter.normalize(data)) is (turn==3),'P1')
                check(counts==[2048,2560,3072,3584] and len(q.audit.events)==3,'P1_MATRIX')
                plans.append(dict(model=m,inputs=counts,turns=tranches(m,counts)))
            finally:
                q.conv.close()
    return plans


def followup(prior,now):
    s4 = projection(prior,now)['values']
    plans = forecast()
    combined = accumulate(s4,dict(zip(MODELS,(s4['sol'],s4['astra']))),plans)
    return dict(s5='DRAFT_ONLY',mode='STATIC_DRAFT',authority=False,reserved=0,plans=plans,
                same_day=combined,other_day=combined['stage'],month_margin=KEY-combined['month'],
                same_day_gap=gate.difference(combined['daily'],limits(True)['daily']))


def observation(at,answers,org,project,balance):
    check(answers==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    obs = base.observation(at,{k:answers[k] for k in base.FACTS},org,project,balance)
    return dict(obs,facts=answers)


def budget(prior,obs,now):
    at,end = obs['at'],obs['expires']
    check(at<=now<end==at+3600 and gate.day(at)==gate.day(now),'OBSERVATION_EXPIRED')
    check(obs['facts']==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    for name in base.personal.LIMITS[:2]:
        check(not base.key.reason(name,obs['limits'],at,end) and
              obs['limits'][name]['mode']!='ALERT','ACCOUNT_LIMIT')
    funds = obs['funds']
    month,net = funds['month'],funds['remaining_nusd']
    start,last = base.key.month_window(month)
    check(start<=at<end<=last,'MONTH_WINDOW')
    expected = dict(mode='ENFORCED',month=month,start=start,end=last,source=base.key.SOURCES['key_limit'],
                    configured_nusd=KEY,observed_nusd=net,remaining_nusd=net,
                    basis='NOT_DISPLAYED' if net is None else 'REMAINING')
    check(digest(expected)==digest(funds),'KEY_2_REQUIRED')
    costs = projection(prior,at)
    check(not costs['after_amendment'] and costs['values']['stage']==TOTAL,'LIMIT_SCOPE')
    available = costs['remaining_internal']+TOTAL
    if net is not None:
        check(integer(net,TOTAL,KEY),'REMAINING')
        check(net==KEY-costs['observed'],'BALANCE_CONFLICT')
        available = min(available,net)
    check(available>=TOTAL,'LIMIT_MONTH')
    return dict(costs,net=net,available=available,margin=available-TOTAL)
