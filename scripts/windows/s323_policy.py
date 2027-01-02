"""Single, prospective, synthetic-data S5 exception. Amounts in integer nUSD."""
from dataclasses import asdict
from pathlib import Path
from ai_chem_agent import adapter, boundary_check, capacity, check, smoke_wire as wire
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s322_policy as old
from s322_policy import gate, base, OUTPUT, MODELS, TTL, PENDING, gaps, tranches
import s323_plan as plan

ROOT = 'AI-Chem-B4-B3-23'
ANCHOR = ROOT+'-once'
PARENT = '6656611e17d5f73b71a204cbc6d5d3b71ddf4074'
TREE = '330b4ef29f2804274fa74edaf19139cd8e00577d'
RESULT = '6debdf1a27984e314cf38ae890e9e286b9bf6745b7c80e6bda1e784fe608378a'
TIP = '88ebf74d65c671ce98ab7a4c21b7dd112c72027019b927cac74374ceb29f9877'
SEAL = 'a1b9801c6f252ddedee96a68744605ddae2bf1d6057cb5737958118b2f63a225'
SELECTED = '8c32f8370bb0d3a080fa4ffb5f73401b0c055c972fbabaefcb7e52fb50bc5d26'
DOC = Path(__file__).resolve().parents[2]/'docs/phase_2'
PIN = '5078fd7b5c787bda6e95842c6505f6b94aa4aae5ed747269a7054f98ceef5cbb'
TEXT = '6bb3d5001c25c996d8a5cb06bbdb64378d6bbecabde787c32200abc2c185c998'
MATRIX = '660d392298184d5120dfd2202fb3e40a13dcbf7407dc70751b23e6772120f504'
PAID = old.PAID+8850000
PRIOR = PAID+PENDING
INPUT = (2048,2560,3072,3584)
ORDER = tuple((m,'P1') for m in MODELS)
WIDTH = len(INPUT)*2
REQUESTS = len(ORDER)*WIDTH
SESSION = 300
MIN_RUN = SESSION*2+300
MIN_ISSUE = MIN_RUN+300
DEFAULT = dict(old.DEFAULT)
CLAUSES = dict(
    delegation='개인 계약·지출·한도·시간·일괄 심의 변경권 보유, 상위 별도 승인 의무나 금지 없음',
    progression='S2·S3 PARTIAL과 S4 혼합 선정 4/4만 인정. 과거 실행권 전부 소모, 미결 4건 125440000 유지',
    scope='S5 P1 Sol 대체 → Astra 최초 각 4턴 유료 1회. 최대 HTTP 16, 메모리 도구 6. 이전 단계 0, 재시도 0, 실제 제출 금지',
    activity='기존 내역 대조 완료. 단계 S2 생성 4 + S3 7 + S4 17 + 기존 S5 2 및 무료 count 외 활동·청구 지연·정정 없음',
    account='동일 전용 키 단독 사용. 월 강제액 반영·표시 제한·두 POST·두 모델 권한·자금·보관 조건 확인',
    net='순액 미제공만 UNKNOWN 허용. 표시된 경우 수정 필수. 오류·충돌·미확인은 취소',
    prices='표준 글로벌 USD/백만 입력·읽기·쓰기30m/12h·출력 Sol 2/0.1/2.5/5/10, Astra 8/0.4/10/20/40',
    risk='계수 무료, 지역·부가·도구 할증 없음 확인. 외부 상한·청구 미검증, 집행 지연·실제 초과 위험 수용',
    monthly='표시된 월 산식만 채택. 같은 키·UTC 월 완전 미전송만 PROVEN 허용. 원장 해제·차액 재사용 0',
    limits='표시된 일·모델·월 개정액과 S5 한도만 이번에 채택. 요청·캠페인 한도 유지',
    evaluation='역할별 비교만 허용. 정산·안전 검증된 첫 limit 단독 오답만 CONTINUE 가능. 복합·미상·위험·실패는 HOLD',
    prior='B3.22 Sol 부분 실행·Astra 미실행, 원인 미상. 양쪽 약정 전액 S5 누적. 재승인·재송신 없음',
    time='송신 창 300초씩, 요청 30초, 관측 3600초, 발급 최대 1800초. KST 자정·철회·변경 우선',
    budget='내부 예약 USD 0.486400. 입력 2048/2560/3072/3584 및 출력 1024씩. 기존 노출 포함 USD 0.717268',
    decision='A로 위 사실·예외·위험·비용을 함께 채택. RUN 직후 일회 선점. 이후 중단해도 재발급 금지')
SUMMARY = tuple(CLAUSES.values())


def allocations():
    return [dict(model=m,case=k,turns=tranches(m,INPUT)) for m,k in ORDER]


TOTAL = sum(sum(s['turns']) for s in allocations())


def sample(model,revised):
    q = plan.Question(model) if revised else old.plan.Question(model)
    peer = wire.Replica()
    peer.begin('P1')
    rows,aliases,context,seen = [],{},{},set()
    prior = None
    try:
        for turn,tokens in enumerate(INPUT,1):
            pair = q.build()
            row = dict(turn=turn,tokens=tokens,count_bytes=len(pair.count),create_bytes=len(pair.create),
                       count_template=plan.template(pair.count,aliases),create_template=plan.template(pair.create,aliases))
            if turn==1:
                row['first'] = pair.binding
            rows.append(row)
            receipt = wire.count_receipt(pair,peer.send(wire.COUNT,pair.count,30,lambda:False),model,tariff(model,0,True))
            check(receipt['verified_input_tokens']==tokens and q.current()==pair,'COUNT')
            data = adapter.envelope(peer.send(wire.PATH,pair.create,30,lambda:False),model)
            item = plan.inspect(data,turn,prior)
            if turn==4:
                plan.final(q,item)
            check(q.accept(data,item) is (turn==4),'P1_MATRIX')
            if turn<4:
                result = plan.receipt(q,turn,plan.arguments(turn,prior),prior,seen,context)
                prior = result['data']
    finally:
        q.conv.close()
    return rows


def matrix():
    sessions = allocations()
    with boundary_check.no_external_io():
        for i,s in enumerate(sessions):
            original = sample(s['model'],False)
            check([r['create_bytes'] for r in original]==[n+2*i for n in (4068,6944,8815,9971)],'BASELINE')
            check(original==loads(old.artifact('matrix.json',old.MATRIX))['sessions'][i]['rows'],'BASELINE_MATRIX')
            s.update(original=original,rows=sample(s['model'],True))
    return dict(stage='S5',version='B3.23',case='P1',prompt=digest(plan.PROMPT),rule=plan.RULE,
                scope=plan.SCOPE,tools=list(plan.NAMES),sessions=sessions,synthetic=True,authority=False)


def limits(proposed):
    # Restore the B3.8 base from the pinned B3.16 gate. No expiring S4 exception rolls forward.
    previous = old.limits(False)
    return (dict(previous,stage=972800000,sol=802406000,astra=3210072000,daily=3637760000,month=3000000000)
            if proposed else previous)


def specification():
    previous = old.check_files()
    return dict(version='B3.23',parent=PARENT,tree=TREE,contract=previous['contract'],anchor=ANCHOR,
                parent_policy=old.PIN,parent_text=old.TEXT,parent_matrix=old.MATRIX,
                s4=previous['s4'],incident=[RESULT,TIP,SEAL,old.MATRIX,SELECTED],
                matrix=MATRIX,stage='S5',case='P1',rates=previous['rates'],
                previous=limits(False),proposed_maximum=limits(True),reserve=TOTAL,allocations=allocations(),
                defaults=DEFAULT,clauses=CLAUSES,requests=REQUESTS,tools=6,inputs=list(INPUT),output=OUTPUT,
                paid=PAID,pending=PENDING,released=0,session_seconds=SESSION,min_run=MIN_RUN,min_issue=MIN_ISSUE,
                ttl=TTL,observation=3600,network_seconds=30,continuation=['PAGE_LIMIT'],retry=False,
                default='STRICT',active=False,status='PROPOSED',operational_budget=0,live_dispatch='HOLD',
                external_bill='NOT_VERIFIED',provider_bound='UNVERIFIED',ranking='HOLD',next_stage=False)


def artifact(name,pin):
    raw = (DOC/('ei_c2_b4_b323_'+name)).read_bytes()
    check(sha256(raw)==pin,'B323_DIGEST')
    return raw


def check_files():
    raw = artifact('policy.json',PIN)
    check(artifact('policy.md',TEXT).count(b'~~~json\n'+raw+b'~~~')==1,'B323_TEXT')
    artifact('matrix.json',MATRIX)
    return loads(raw)


def policy():
    rule = check_files()
    check(canonical(rule)==canonical(specification()) and
          canonical(loads(artifact('matrix.json',MATRIX)))==canonical(matrix()),'B323_POLICY')
    return rule


def projection(prior,now,mode='GROSS',key='2.50'):
    check(mode in ('GROSS','PROVEN') and key in ('2.50','3.00'),'MONTH_POLICY')
    period = gate.period(prior['ledger'],now)
    check(now>=prior['complete'] and period['campaign']==3804160000 and
          prior['models']==dict(zip(MODELS,(705126000,2820952000))) and
          [v for _,v in prior['ledger'][-5:]]==[old.old.old.TOTAL]*3+[old.old.TOTAL,old.TOTAL],'HISTORY')
    # Only the original three S4 bundles qualify. Keep both subsequent commitments.
    verified = old.old.candidates(dict(prior,ledger=prior['ledger'][:-2]),period)
    eligible = sum(verified.values())
    applied = eligible if mode=='PROVEN' else 0
    check(0<=eligible<=period['month'],'MONTH_SCOPE')
    rule = check_files()
    values = old.old.old.old.old.accumulate(period,prior['models'],allocations())
    values['stage'] += old.TOTAL
    effective = dict(values,month=values['month']-applied)
    caps = rule['previous']
    proposed = dict(rule['proposed_maximum'])
    proposed['daily'] = min(proposed['daily'],max(caps['daily'],values['daily']))
    proposed['month'] = {'2.50':2500000000,'3.00':3000000000}[key]
    blocks = gaps(effective,proposed)
    if not period['clear_window']:
        blocks['MONTH_WINDOW'] = None
    for model in MODELS:
        if digest(asdict(tariff(model,now,False)))!=rule['rates'][model]:
            blocks['PRICE_CHANGED'] = None
    start,_ = base.key.month_window(period['utc_month'])
    observed = sum(amount for at,amount in prior['reference'] if at>=start-26*3600)
    added = dict(request=values['request'],stage=TOTAL,daily=TOTAL,month=TOTAL,campaign=TOTAL,
                 **{label:sum(item['turns']) for label,item in zip(('sol','astra'),allocations())})
    table = {k: [caps[k],values[k]-added[k],added[k],max(0,effective[k]-caps[k]),
                 proposed[k],proposed[k]-effective[k]] for k in caps}
    return dict(prior=period,values=values,mode=mode,table=table,eligible=eligible,applied=applied,
                qualified=verified,monthly=effective['month'],proposed=proposed,after_amendment=blocks,
                observed=observed,reserve=TOTAL,remaining_internal=proposed['month']-effective['month'],
                combined_risk=PRIOR+TOTAL,released=0)


def budget(prior,at,fields):
    check(set(fields)==set(DEFAULT) and fields['wrong'] in ('STOP','CONTINUE'),'OFFER')
    costs = projection(prior,at,fields['month'],fields['key'])
    check(not costs['after_amendment'],'LIMIT_SCOPE')
    check(fields['org'] in ('NO_LIMIT','NOT_VISIBLE') and fields['project']=='NOT_VISIBLE','ACCOUNT_LIMIT')
    for name,k in zip(base.personal.LIMITS[:2],('org','project')):
        value = base.key.parse(name,fields[k],observed=at)
        check(not base.key.reason(name,{name:value},at,at+3600) and
              value['mode']!='ALERT','ACCOUNT_LIMIT')
    month = costs['prior']['utc_month']
    funds = capacity.limit('ENFORCED '+month+' '+fields['key']+' '+fields['balance'])
    key,net = funds['configured_nusd'],funds['remaining_nusd']
    check(key>=costs['monthly'],'LIMIT_MONTH')
    if net is not None:
        check(integer(net,TOTAL,key),'REMAINING')
        check(net==key-costs['observed'],'BALANCE_CONFLICT')
    return dict(costs,net=net,key=key,remaining_internal=key-costs['monthly'])
