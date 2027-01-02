"""S4 current-accounting pilot only. References and proposed limits confer no authority."""
from dataclasses import asdict
from pathlib import Path

from ai_chem_agent import check, profiles
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s316_gate as gate
import s315_policy as previous

ROOT = 'AI-Chem-B4-B3-17'
ANCHOR = 'AI-Chem-S4-Sol-S2-317-once-v1'
PARENT = 'fd3a016ce6638ffbd103a8a5797825d040aa6275'
TREE = '80e458f2bc882a35a678a9e41dc9f76c106434ee'
DOC = Path(__file__).resolve().parents[2]/'docs/phase_2'
PIN = 'c17e2b41b0a81801d99dc71fc15ade6c4b07f6a6653bf1b7e4cce1f182c8a381'
TEXT = 'f0d1ec0eaa12e8bf27300d753da1e87d517850b0ef48623870f7f57e8660d509'
MATRIX = 'f8d176efc0643ae53e2c7b527d22ed43b894fb76654bc9a16a4ec610f07d772a'
MODEL = gate.SOL
INPUT = gate.COUNTS
OUTPUT = gate.OUTPUT
RESERVES = tuple(profiles.maximum(MODEL,n,OUTPUT) for n in INPUT)
TOTAL = sum(RESERVES)
CAP = 193126000
PENDING,PAID = 125440000,21718000
PRIOR = PENDING+PAID
base = previous.base
FACTS = dict(previous.FACTS,
    access='Sol과 두 POST에 대한 제한된 쓰기 권한, 계정 보존 설정 및 기관 정책 확인',
    attribution='S2 네 건과 S3 일곱 건의 생성, 무료 count, 해당 키별 사용량과 조정 직접 대조',
    month='당월 경계와 B3.15까지 반영 확인. 누락·집계 지연 없음',
    since_export='기존 CSV 이후 지금까지의 활동을 독립 확인. 추가 활동·다른 키·정정 없음',
    rights='개인 계약과 지출 변경권 보유. 상위 금지·미확인 또는 전체 선예약 의무 없음',
    funds='실제 자금과 여력 확인. 미표시라면 키 사용 전량과 보수적 내부 한도 독립 대조',
    terms='Sol 표준 글로벌 텍스트 USD/백만 입력 2, 읽기 0.1, 쓰기 2.5/5, 출력 10과 무료 count 직접 확인')
AMEND = dict(
    owner='개인 프로젝트 계약·한도·위험 정책 변경권과 지출권 보유, 상위 제한과 충돌 없음',
    partial='S2 및 S3 PARTIAL과 3건 평가 불가 유지. 이번 Sol 현재 상태 탐색만 예외',
    split='S4 전체 약정 대신 독립 S2 세션 한 건만 전량 선예약. R1·Astra·순위·다음 단계 금지',
    model='Sol 누적 90000000 → 193126000 nUSD (+103126000). 과거 증액 종료, 다른 한도 유지',
    incidents='미결 네 건 125440000 전액 유지. 정산·해제·재전송·기존 권한 재사용 금지',
    exception='§7.2 공급자 상한 미확인 보류에 이번 내부 최악요율 사전예약만 예외. 실제 초과 가능',
    adopt='이번 설치·검토에 B3.17만 채택. 아직 비용·실행 승인 아님')
DECISIONS = dict(previous.DECISIONS,
    dual_exposure='노출 147158000 및 선예약 69120000 동시 위험과 실제 초과 가능성 수용',
    sol='Sol 미결 두 건과 기존 약정 124006000 보존. S4 S2 한 건만 선택',
    astra='기존 Astra 미결 81920000과 모든 과거 약정 유지. Astra 재사용 금지',
    truncation='입력 각 2048/2560/3072, 출력 각 1024 추론 포함. 중간 중단 및 미채점 가능',
    echo='S4 두 합성 읽기 도구 선언 불일치 및 미채점·비용 위험 수용',
    price='Sol 표준 글로벌 요율, 무료 count 및 표시 조건 적용 확인. 최대 청구액 미확인',
    budget='세 생성 전액 69120000 nUSD 내부 예산만 승인. 사용 차액 재사용 금지',
    issue='이번 관측·설치의 Sol S4 S2 일회 승인. R1 권한 없음')
required = previous.required


def matrix():
    original = gate.artifacts()
    gate.plans(original)
    rows = [r for r in original['rows'] if r['model']==MODEL]
    check(len(rows)==6 and [r['case'] for r in rows]==['S2']*3+['R1']*3
          and tuple(r['reserved_nusd'] for r in rows)==RESERVES*2
          and [r['tool'] for r in rows]==['list_calculations','get_job_status',None,
                                         'list_calculations','inspect_results',None]
          and rows[1]['evidence_kind']=='ACCOUNTING_ONLY'
          and rows[1]['observations']['identity_verified'] is False,'S4_SCOPE')
    return dict(stage='S4',model=MODEL,parent_matrix=gate.MATRIX,case='S2',http=6,tools=2,
                dynamic='REBUILD_FROM_VERIFIED_OUTPUT',pilot=rows[:3],offline_only=rows[3:])


def specification():
    old = gate.specification()
    check(RESERVES==(20480000,23040000,25600000) and INPUT==(2048,2560,3072)
          and OUTPUT==1024 and old['limits']['models'][2]==90000000
          and previous.parent.CAP+TOTAL==CAP,'PLAN')
    return dict(version='B3.17',parent=PARENT,tree=TREE,policy=gate.PIN,text=gate.TEXT,
                contract=old['contract'],matrix=MATRIX,anchor=ANCHOR,default='STRICT',
                status='PROPOSED',active=False,operational_budget=0,provider_bound='UNVERIFIED',
                external_bill='NOT_VERIFIED',live_dispatch='HOLD',ranking='HOLD',retry=False,
                model=MODEL,stage='S4',case='S2',r1=False,price=old['price'],rate=old['tariffs'][MODEL],
                limits=old['limits'],monthly_key=old['monthly_key'],proposed_model=CAP,
                inputs=list(INPUT),output=OUTPUT,reservations=list(RESERVES),reserve=TOTAL,
                pending=PENDING,paid=PAID,released=0,amend=list(AMEND),decisions=list(DECISIONS),
                notice=digest([FACTS,AMEND,DECISIONS]),observation_seconds=3600,grant_seconds=900,
                request_seconds=30,session_seconds=90,defaults=['output_schema=null',
                'allowed_callers=[direct]','defer_loading=false'])


def artifact(name,pin):
    raw = (DOC/('ei_c2_b4_b317_'+name)).read_bytes()
    check(sha256(raw)==pin,'B317_DIGEST')
    return raw


def check_files():
    raw = artifact('policy.json',PIN)
    check(artifact('policy.md',TEXT).count(b'~~~json\n'+raw+b'~~~')==1,'B317_TEXT')
    artifact('matrix.json',MATRIX)
    return loads(raw)


def policy():
    rule = check_files()
    check(canonical(rule)==canonical(specification()) and
          canonical(loads(artifact('matrix.json',MATRIX)))==canonical(matrix()),'B317_POLICY')
    return rule


def limits():
    old = check_files()
    return {**{k:old['limits'][k] for k in ('request','stage','daily','campaign')},
            'month':old['monthly_key'],'model':old['limits']['models'][2]}


def gaps(values,caps):
    check(values.keys()==caps.keys(),'LIMIT_KEYS')
    return {k:gap for k,v in values.items() if (gap := gate.difference(v,caps[k]))}


def projection(prior,now):
    check(now>=prior['complete'],'CLOCK_REVERSED')
    period = gate.period(prior['ledger'],now)
    caps = limits()
    model = prior['models'][MODEL]
    check(model==previous.parent.CAP and period['campaign']==898560000,'HISTORY')
    values = dict(request=max(RESERVES),model=model+TOTAL,stage=TOTAL,
                  **{k:period[k]+TOTAL for k in ('campaign','daily','month')})
    reasons = gaps(values,caps)
    if not period['clear_window']:
        reasons['MONTH_WINDOW'] = None
    if digest(asdict(tariff(MODEL,now,False)))!=check_files()['rate']:
        reasons['PRICE_CHANGED'] = None
    # Reference observations check a displayed net only. Do not post them to the ledger.
    start,_ = base.key.month_window(period['utc_month'])
    seen = sum(amount for at,amount in prior['reference'] if at>=start-26*3600)
    return dict(values=values,limits=caps,prior=period,shortfalls=reasons,observed=seen,
                reserve=TOTAL,remaining_internal=caps['month']-values['month'],
                proposed_model=CAP,combined_risk=PRIOR+TOTAL,released=0)


def followup(prior,now):
    first = projection(prior,now)
    v = first['values']
    caps = first['limits']
    result = {}
    # Hypothetical empty next month. Never discount the S2 pilot reservation.
    for label,amount in [('R1',TOTAL),('Astra',sum(profiles.maximum(gate.ASTRA,n,OUTPUT)
                                                   for n in INPUT)*2)]:
        other = label=='Astra'
        ceilings = dict(caps,model=check_files()['limits']['models'][3]) if other else caps
        for term in ('same_day','later_day','fresh_month'):
            values = dict(stage=TOTAL+amount,campaign=v['campaign']+amount,
                          daily=amount+(v['daily'] if term=='same_day' else 0),
                          month=amount+(v['month'] if term!='fresh_month' else 0),
                          model=amount+(prior['models'][gate.ASTRA] if other else v['model']),
                          request=profiles.maximum(gate.ASTRA,max(INPUT),OUTPUT) if other else max(RESERVES))
            result[label+'_'+term] = dict(values=values,shortfalls=gaps(values,ceilings),live=False)
    result['full_sol'] = result['R1_same_day']
    return result


def observation(at,answers,org,project,balance):
    check(answers==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    obs = base.observation(at,{k:answers[k] for k in base.FACTS},org,project,balance)
    return dict(obs,facts=answers)


def budget(prior,obs,now):
    check(obs['facts']==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    _,net = base.window(dict(obs,facts={k:obs['facts'][k] for k in base.FACTS}),now)
    costs = projection(prior,obs['at'])
    check(costs['shortfalls']=={'model':103126000},'LIMIT_SCOPE')
    available = base.key.CAP-costs['prior']['month']
    if net is not None:
        check(integer(net,TOTAL,base.key.CAP),'REMAINING')
        check(net==base.key.CAP-costs['observed'],'BALANCE_CONFLICT')
        available = min(available,net)
    check(available>=TOTAL,'LIMIT_MONTH')
    return dict(costs,net=net,available=available,margin=available-TOTAL)
