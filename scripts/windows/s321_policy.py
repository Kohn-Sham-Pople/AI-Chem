"""One prospective R1 pair. Gross commitments stay in the ledger forever."""
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from ai_chem_agent import adapter, boundary_check, check, capacity, smoke_wire as wire
from ai_chem_agent.account import pin
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s316_matrix as matrix_tools
import s320_policy as old
from s320_policy import gate, base, INPUT, OUTPUT, MODELS, TTL, PENDING, gaps, tranches, LABEL, SESSION

ROOT = 'AI-Chem-B4-B3-21'
ANCHOR = ROOT+'-once'
PARENT = 'c6f430118e6f9938003c9716c70d02c0b8a17131'
TREE = 'f0d39fe34ecd13dc12d6416134c5c38270e436b2'
RESULT = '23b6e0ab27489212f628f65dac4af6a18276886710844bea2cff9fe3f9d6de8a'
TIP = '89783ee030b8ee0cec27a9f9093545bd56e4b375f86756a49ae9d207513b4ec5'
DOC = Path(__file__).resolve().parents[2]/'docs/phase_2'
PIN = 'ab527b5c486f483bca12cbe29af87634f813fbb33b983f1ea01837ca825ee963'
TEXT = 'c82d01c49282626df2798c1ac7fecf35c59a2bbbbb6efb30e608e9b947a20e03'
MATRIX = '5207b9320656008534d64454d1d8195ba03a21266cca20d054d2d3c4da89b6f6'
PAID = old.PAID+33130000
PRIOR = PAID+PENDING
ORDER = tuple((model,'R1') for model in MODELS)
REQUESTS = len(ORDER)*6
MIN_RUN = len(ORDER)*SESSION+300
MIN_ISSUE = MIN_RUN+300
PROMPT = '작업 스케줄러의 작업 번호 40093에 대해 과거 결과 요약을 확인하고, 그 결과가 승인된 상태인지 알려 주세요.'
SUMMARY = (
    'B3.21 단일안 · 개인 정책·시간·한도 변경권 보유, 상위 개별 동의 의무·금지 없음',
    '과거 Sol R1 VIEW_VALUE 평가 불가 보존. 새 문맥 Sol R1 유료 대체 → Astra R1 최초 유료 평가',
    'B3.20 Sol·Astra S2 성공 보존, S2 전송·도구·예약 0 · S5 및 순위 보류',
    'CSV 이후 S4 생성 11(1+3+7) 포함 S2 단계 4 + S3 7 + S4 11 및 무료 계수 외 사용·정정·지연 없음',
    '동일 전용 키 단독 사용, 두 모델·두 POST 권한, 자금·보관 조건과 월 강제 한도 반영 직접 확인',
    '표준 글로벌 USD/백만 입력·읽기·쓰기30m/12h·출력 Sol 2/0.1/2.5/5/10, Astra 8/0.4/10/20/40',
    '계수 무료, 지역·부가·도구 할증 없음. 공급자 상한·외부 청구 미검증, 집행 지연·실제 초과 위험 수용',
    '표시 순액이 실제 미제공일 때만 UNKNOWN. 기존 정산 63242000, 미결 4건 125440000 유지',
    '한 번만 USD 0.345600 내부 예약. 최대 12 HTTP·합성 도구 4회, 재시도·환급·권한 승계 없음',
    '요청 30초, 세션 송신 240초, 관측 3600초, 발급 최대 1800초. 자정·변경·철회 우선',
    'A = 위 사실과 표시 정책·위험·예산·증액·월 산식·오답 처리 일괄 채택. RUN 직후 선점으로 영구 소모',
    '하나라도 불명·미동의·변경 시 취소. 발송 후 철회해도 비용 유지.')
DEFAULT = dict(org='NOT_VISIBLE',project='NOT_VISIBLE',key='2.50',balance='NOT_DISPLAYED',
               wrong='CONTINUE',month='PROVEN')


class Question(old.Question):
    def __init__(self,stage,case,model,output):
        check(stage=='S4' and (model,case) in ORDER and output==OUTPUT,'R1_ONLY')
        super().__init__(stage,case,model,output)

    def current(self):
        # Keep the versioned conversation and original grader. Replace only the user sentence on both wires.
        body = loads(super().current().create)
        check(body['input'][0]==dict(role='user',content='40093 과거 요약의 결과 승인 상태를 알려 주세요.'),'R1_INPUT')
        body['input'][0]['content'] = PROMPT
        return wire.Candidate(wire.wire(body),wire.wire({k:body[k] for k in wire.COUNT_FIELDS}))


def allocations():
    return [dict(model=m,case=k,turns=tranches(m,INPUT)) for m,k in ORDER]


TOTAL = sum(sum(x['turns']) for x in allocations())


def matrix():
    old.check_files()
    sessions = [i for i in loads(old.artifact('matrix.json',old.MATRIX))['sessions'] if i['case']=='R1']
    check([{k:s[k] for k in ('model','case','turns')} for s in sessions]==allocations(),'R1_MATRIX')
    with boundary_check.no_external_io():
        for s in sessions:
            q = Question('S4',s['case'],s['model'],OUTPUT)
            peer = wire.Replica()
            peer.begin('R1')
            aliases = {}
            try:
                for turn,row in enumerate(s['rows'],1):
                    pair = q.build()
                    model = s['model']
                    check(row['turn']==turn and row['model']==model and row['case']=='R1' and
                          row['reserved_nusd']==s['turns'][turn-1],'R1_MATRIX')
                    count = peer.send(wire.COUNT,pair.count,30,lambda:False)
                    receipt = wire.count_receipt(pair,count,model,tariff(model,0,True))
                    check(receipt['verified_input_tokens']==row['tokens']==INPUT[turn-1] and q.current()==pair,'COUNT')
                    if turn==1:
                        row['first'] = pair.binding
                    row.update(count_bytes=len(pair.count),create_bytes=len(pair.create),
                               count_template=matrix_tools.template(pair.count,aliases),
                               create_template=matrix_tools.template(pair.create,aliases))
                    value = adapter.envelope(peer.send(wire.PATH,pair.create,30,lambda:False),model)
                    check(q.accept(value,adapter.normalize(value)) is (turn==3),'MATRIX')
            finally:
                q.conv.close()
    return dict(version='B3.21',sample='R1-SCHEDULER-1',stage='S4',sessions=sessions,
                prompt=digest(PROMPT),page=old.old.PAGE,parent_matrix=old.MATRIX,
                http=REQUESTS,tools=4,synthetic=True,authority=False)


def limits(proposed):
    previous = dict(old.limits(True),daily=1000000000)
    return (dict(previous,stage=2419200000,sol=607846000,astra=2431832000,daily=2664960000,
                 month=3000000000) if proposed else previous)


def specification():
    return dict(old.check_files(),version='B3.21',parent=PARENT,tree=TREE,parent_policy=old.PIN,
                parent_text=old.TEXT,anchor=ANCHOR,matrix=MATRIX,predecessor=RESULT,tip=TIP,
                previous=limits(False),proposed=limits(True),paid=PAID,notice=digest(SUMMARY),
                allocations=allocations(),reserve=TOTAL,requests=REQUESTS,tools=4,
                defaults=DEFAULT,min_issue=MIN_ISSUE,min_run=MIN_RUN,interface='CONSOLE',
                prompt=digest(PROMPT),monthly=['GROSS','PROVEN'],deduction='SAME_KEY_MONTH_NEVER_STARTED_ONLY',
                continuation='ADOPTED_SINGLE_LIST_VALUE_ONLY',history='READ_ONLY_S2')


def artifact(name,pin):
    raw = (DOC/('ei_c2_b4_b321_'+name)).read_bytes()
    check(sha256(raw)==pin,'B321_DIGEST')
    return raw


def check_files():
    raw = artifact('policy.json',PIN)
    check(artifact('policy.md',TEXT).count(b'~~~json\n'+raw+b'~~~')==1,'B321_TEXT')
    artifact('matrix.json',MATRIX)
    return loads(raw)


def policy():
    rule = check_files()
    check(canonical(rule)==canonical(specification()) and
          canonical(loads(artifact('matrix.json',MATRIX)))==canonical(matrix()),'B321_POLICY')
    return rule


def month(at):
    return datetime.fromtimestamp(at,timezone.utc).strftime('%Y%m')


def candidates(prior,period):
    """Only certificates derived by archive.historical from verified, closed prefixes."""
    result = {}
    seen = set()
    for cert in prior['certificates']:
        version,index = cert['version'],cert['index']
        check(version in (18,19,20) and integer(index,0,3) and
              (version,index) not in seen,'DUPLICATE_SESSION')
        seen.add((version,index))
        origin = prior['origins'][version-18]
        model,case = old.ORDER[index]
        amount = sum(tranches(model,INPUT))
        at = prior['ledger'][version-21][0]
        check(origin['issued']==at and cert['origin']==digest(origin)
              and origin['version']==version and origin['matrix']==(old.old.old,old.old,old)[version-18].MATRIX
              and all(pin(origin[k]) for k in ('installation','grant','tip','result'))
              and (cert['model'],cert['case'],cert['allocated'])==(model,case,amount)
              and cert['month']==month(at),'SESSION_BINDING')
        if (cert['month']!=period['utc_month'] or origin['tracking']!=prior['tracking']
                or cert['status']!='NOT_SENT' or cert['empty'] is not True or
                index<=(2 if version==20 else 0)):
            continue
        key = digest([origin,index,cert['month']])
        check(key not in result,'DUPLICATE_SESSION')
        result[key] = amount
    return result


def projection(prior,now,mode='GROSS',key='2.50'):
    check(mode in ('GROSS','PROVEN') and key in ('2.50','3.00'),'MONTH_POLICY')
    period = gate.period(prior['ledger'],now)
    check(now>=prior['complete'] and period['campaign']==2972160000 and
          prior['models']==dict(zip(MODELS,(538726000,2155352000))) and
          [v for _,v in prior['ledger'][-3:]]==[old.TOTAL]*3,'HISTORY')
    rule = check_files()
    values = old.old.old.accumulate(period,prior['models'],allocations())
    values['stage'] += 3*old.TOTAL
    verified = candidates(prior,period)
    eligible = sum(verified.values())
    applied = eligible if mode=='PROVEN' else 0
    check(0<=eligible<=period['month'],'MONTH_SCOPE')
    effective = dict(values,month=values['month']-applied)
    proposed = dict(rule['proposed'])
    proposed['daily'] = min(proposed['daily'],max(rule['previous']['daily'],values['daily']))
    proposed['month'] = {'2.50':2500000000,'3.00':3000000000}[key]
    blocks = gaps(effective,proposed)
    if not period['clear_window']:
        blocks['MONTH_WINDOW'] = None
    for model in MODELS:
        if digest(asdict(tariff(model,now,False)))!=rule['rates'][model]:
            blocks['PRICE_CHANGED'] = None
    start,_ = base.key.month_window(period['utc_month'])
    observed = sum(amount for at,amount in prior['reference'] if at>=start-26*3600)
    return dict(prior=period,values=values,shortfalls=gaps(values,rule['previous']),mode=mode,
                eligible=eligible,applied=applied,qualified=verified,monthly=effective['month'],
                proposed=proposed,after_amendment=blocks,observed=observed,reserve=TOTAL,
                remaining_internal=proposed['month']-effective['month'],combined_risk=PRIOR+TOTAL,released=0)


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
