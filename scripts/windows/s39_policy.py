"""A separate, proposed exception for a never-sent Astra evaluation."""
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
from ai_chem_agent import check, profiles, risk
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_agent.smoke_store import day
import s3_policy as p

ROOT = 'AI-Chem-B4-B3-9'
ANCHOR = 'AI-Chem-S3-Astra-once-v1'
PARENT = '7e53fee76b9fbf2c32a3f2991d5e64535277c964'
TREE = '3dc31ee546c24795dffca8f15d1e8c059cc8e0e4'
BASE = p.BASE.with_name('ei_c2_b4_b39_policy')
PIN = '9ee64c07ae2106ec354a134295f7ac5204f3be5a48579b0d4c4b8d13028a87b6'
TEXT = 'b4c2c19ecf8582cd51176cd60cb088355afff3c02094de448781d677686a0f80'
RULE = 'U2-ECHO-1'
SOL,ASTRA = p.MODELS
TOTAL = 2*profiles.maximum(ASTRA,2048,1024)
SENT = 1798649830
PRIOR = 9242000+p.RESERVE[SOL]
FACTS = dict(p.FACTS,access='Astra 및 두 POST의 제한된 쓰기 권한 유지',
             attribution='S2 네 쌍·S3 Sol 한 쌍만 월별 대조, 무료 S1 외 추가 활동·조정 없음')
DECISIONS = dict(p.DECISIONS,
    enact='B3.9 부속안을 이번 한 건에 한해 발효',
    transition='미전송 Astra만 별도 평가. S3 소모 유지, Sol 재시도·순위·S4 금지',
    luna='Luna 2560000 nUSD 계속 보류. CSV 106900은 참고치만 유지',
    finality='Luna와 Sol의 최종 집계·외부 청구 미확인',
    dual_exposure='기존 두 미결과 새 미정산 한 건이 동시에 남을 수 있음',
    sol='Sol 미결 20480000 전액 보류, 구 약정 204800000 전체 유지, 청구 미확인',
    echo='사고 세부 필드 불명. 호환 실패·비용만 발생·평가 불가 가능성 수용',
    price='Astra 표준 요율 및 무료 count 전제 확인. 청구 상한 미검증',
    budget='두 생성에만 내부 예산 163840000 nUSD 승인',
    issue='이 설치·정책·사고·대상·기간의 Astra 후속 평가 일회 승인')
# The execution decision follows both incident-specific decisions.
DECISIONS['issue'] = DECISIONS.pop('issue')


def observation(at,answers,org,project,balance):
    check(answers==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    return p.observation(at,answers,org,project,balance)


def required(obs):
    previous = set(p.required(obs))
    return [k for k in DECISIONS if k in previous or k not in p.DECISIONS]


def comparisons():
    s2 = sum(risk.ESTIMATE)
    sol = profiles.maximum(SOL,2048,1024)
    hypothetical = s2+sol+TOTAL
    full = s2+p.TOTAL+TOTAL
    return dict(s2=s2,sol_hold=sol,old_commitment=p.TOTAL,new_astra=TOTAL,
                new_sol=2*sol,hypothetical_both=hypothetical+2*sol,
                both_over=hypothetical+2*sol-p.key.CAP,hypothetical_astra=hypothetical,
                hypothetical_left=p.key.CAP-hypothetical,conservative=full,over=full-p.key.CAP)


def specification():
    prior = p.policy()
    return dict(id='EI-S3-ASTRA-B3.9-v1',status='PROPOSED',active=False,default='STRICT',
                operational_budget=0,provider_bound='UNVERIFIED',external_bill='NOT_VERIFIED',
                parent=PARENT,parent_tree=TREE,policy=p.PIN,text=p.TEXT,model=ASTRA,
                request=prior['matrix'][ASTRA],dynamic=prior['dynamic'],price=prior['price'],
                rule=RULE,equivalence=['turn1.tools[0].defer_loading=false'],
                limits=prior['ceilings_nusd'],monthly_key=p.key.CAP,comparison=comparisons(),
                previous_exposure=PRIOR,previous_disposition='HOLD',retry=False,next_stage=False,
                max_http=4,max_tools=1,input_limit=2048,output_limit=1024,
                approval_seconds=900,observation_seconds=3600,minimum_send_seconds=31,
                decisions=list(DECISIONS),notice=digest([FACTS,DECISIONS]))


def check_files():
    raw,md = [BASE.with_suffix(ext).read_bytes() for ext in ('.json','.md')]
    check(sha256(raw)==PIN and sha256(md)==TEXT and md.count(b'~~~json\n'+raw+b'~~~')==1,
          'FOLLOWUP_POLICY')
    return loads(raw)


def policy():
    spec = check_files()
    check(canonical(spec)==canonical(specification()),'FOLLOWUP_SCOPE')
    return spec


def budget(prior,obs,now):
    start,net = p.window(obs,now)
    rows = prior['history']
    incident = prior['s3']
    check(incident['attempt']==SENT and incident['hold']==20480000 and
          incident['stop']=='TOOL_ECHO' and incident['http']==2 and incident['tools']==0 and
          SENT+2<=obs['at'] and len(rows)==4 and max(r['sent'] for r in rows)<=SENT and
          [r['model'] for r in rows]==list(profiles.MODELS) and
          tuple(r['debit'] for r in rows)==tuple(risk.ESTIMATE),'HISTORY_TIME')
    # The lost allowance already contains Sol's unresolved reservation.
    ledger = [(r['sent'],r['debit']) for r in rows]+[(SENT,p.TOTAL)]
    month = sum(n for at,n in ledger if at>=start-26*3600)
    daily = sum(n for at,n in ledger if day(at)==day(now))
    campaign = sum(n for _,n in ledger)+TOTAL
    caps = check_files()['limits']
    model = rows[3]['paid']+2*p.RESERVE[ASTRA]+TOTAL
    check(TOTAL==2*p.RESERVE[ASTRA] and p.RESERVE[ASTRA]<=caps['request'] and
          model<=caps['models'][3] and p.TOTAL+TOTAL<=caps['stage'] and
          campaign<=caps['campaign'] and daily+TOTAL<=caps['daily'] and
          month+TOTAL<=p.key.CAP,'BUDGET')
    if net is not None:
        check(integer(net,TOTAL,p.key.CAP),'REMAINING')
        # A usable month has no old traffic. Unexpected prior use needs review.
        check(not month and net==p.key.CAP,'BALANCE_CONFLICT')
    return dict(prior_month=month,prior_day=daily,previous_exposure=PRIOR,reserve=TOTAL,
                campaign_debit=campaign,model_debit=model,margin=p.key.CAP-month-TOTAL,net=net)
