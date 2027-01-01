"""A proposed new sample, with no authority derived from either incident."""
from datetime import datetime, timezone
from pathlib import Path

from ai_chem_agent import check, profiles
from ai_chem_agent.smoke_policy import digest, integer
from ai_chem_agent.smoke_store import day
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.config import loads
import s3_policy as base
import s39_policy as previous
from s311_history import PARENT,TREE
from s311_week import DAYS, DAY, SOL, ASTRA

ROOT = 'AI-Chem-B4-B3-11'
ANCHOR = 'AI-Chem-S3-Sol-sample-once-v1'
BASE = Path(__file__).resolve().parents[2]/'docs/phase_2/ei_c2_b4_b311_policy'
PIN = '2d5863786846698cb676a69d91a2abbd98cd36138a515e7f631f28f4356679e2'
TEXT = 'a75c1a3097d16370562c256378eb2c4a862252eb4c5a40edcbc969a4c6fde452'
RULE = 'U2-SOL-3'
PRIOR = 111642000
PENDING = 104960000
TOTAL = 2*base.RESERVE[SOL]
FACTS = dict(base.FACTS,access='Sol과 두 POST의 제한된 쓰기 권한 확인',
             attribution='주간 생성 6건 및 이후 현재까지 전체 사용을 대조. 무료 count 외 추가 활동·조정·누락 없음',
             month='달력 경계 및 당월 실제 사용 대조. 첫날 Astra 활동을 누락하지 않음')
DECISIONS = dict(previous.DECISIONS,
    enact='B3.11 부속안의 명시적 선행 금지 조항 변경과 §7.2 예외를 이 표본 하나에만 발효',
    transition='기존 두 소모 유지. 별도 Sol U2 표본만 허용. 결과 대체·자동 재시도·순위·S4 금지',
    finality='세 사건의 귀속과 외부 청구 모두 미확인. 주간 관측은 별도 차감하지 않음',
    dual_exposure='세 미결과 새 노출이 함께 남을 수 있음',
    sol='Sol 미결 20480000, 기존 두 약정 368640000 유지',
    astra='Astra 미결 81920000 전액 유지. 여섯째 필드와 Sol 원인 미상',
    price='Sol 표준 요율과 무료 count 확인. 공급자 최대 청구액 미검증',
    budget='이번 두 생성만 내부 후보 40960000 nUSD 승인',
    issue='이번 대상·설치·기간의 Sol 신규 표본 1회 승인')
DECISIONS['issue'] = DECISIONS.pop('issue')


def comparisons():
    s2 = sum(base.risk.ESTIMATE)
    before = base.TOTAL+previous.TOTAL
    return dict(s2=s2,stage_prior=before,sol=TOTAL,stage=before+TOTAL,
                astra_only=before+previous.TOTAL,both=before+previous.TOTAL+TOTAL,
                campaign=s2+before+TOTAL,sol_model=1126000+2*TOTAL)


def specification():
    prev = previous.policy()
    return dict(id='EI-S3-SOL-B3.11-v1',status='PROPOSED',active=False,default='STRICT',
                parent=PARENT,parent_tree=TREE,policy=previous.PIN,text=previous.TEXT,
                operator_authority='HOLD_B39_NO_ADDITIONAL_EVALUATION',
                provider_bound='UNVERIFIED',external_bill='NOT_VERIFIED',operational_budget=0,
                model=SOL,request=base.check_files()['matrix'][SOL],dynamic=prev['dynamic'],
                rule=RULE,equivalent=['defer_loading=false','allowed_callers=[direct]'],
                price=prev['price'],limits=prev['limits'],monthly_key=base.key.CAP,
                prior_exposure=PRIOR,prior_pending=PENDING,comparison=comparisons(),
                retry=False,next_stage=False,approval_seconds=900,observation_seconds=3600,
                minimum_send_seconds=31,max_http=4,max_tools=1,input_limit=2048,output_limit=1024,
                decisions=list(DECISIONS),notice=digest([FACTS,DECISIONS]))


def check_files():
    raw,md = (BASE.with_suffix(e).read_bytes() for e in ('.json','.md'))
    check(sha256(raw)==PIN and sha256(md)==TEXT and md.count(b'~~~json\n'+raw+b'~~~')==1,
          'SOL_POLICY_CHANGED')
    return loads(raw)


def policy():
    rule = check_files()
    check(canonical(rule)==canonical(specification()),'SOL_POLICY_SCOPE')
    return rule


def observation(at,answers,org,project,balance):
    check(answers==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    obs = base.observation(at,{k:answers[k] for k in base.FACTS},org,project,balance)
    return dict(obs,facts=answers)


def required(obs):
    required_old = set(previous.required(obs))
    return [k for k in DECISIONS if k not in previous.DECISIONS or k in required_old]


def ceilings(caps,monthly,values):
    for k in ('request','stage','campaign','daily','model','month'):
        limit = monthly if k=='month' else caps['models'][2] if k=='model' else caps[k]
        check(integer(values[k],0,limit),'LIMIT_'+k.upper())


def budget(prior,obs,now):
    check(obs['facts']==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    start,net = base.window(dict(obs,facts={k:'YES' for k in base.FACTS}),now)
    check(obs['at']>=DAYS[-1]+DAY,'OPEN_UTC_DAY')
    return amounts(prior,now,start,net)


def projection(prior,now):
    # No fact declarations or balance inference during unattended acceptance.
    month = datetime.fromtimestamp(now,timezone.utc).strftime('%Y%m')
    start,end = base.key.month_window(month)
    if now<DAYS[-1]+DAY or not start<=now<now+3600<=end:
        return dict(status='HOLD',reason='OPEN_UTC_DAY' if now<DAYS[-1]+DAY else 'MONTH_WINDOW')
    return dict(status='ACCOUNT_REVIEW_REQUIRED',period=month,**amounts(prior,now,start,None))


def amounts(prior,now,start,net):
    check(prior['weekly']=='ARITHMETIC_ONLY','WEEK_REQUIRED')
    rows,incident,event = prior['history'],prior['s3'],prior['astra']
    check([r['model'] for r in rows]==list(profiles.MODELS)
          and tuple(r['debit'] for r in rows)==tuple(base.risk.ESTIMATE)
          and rows[2]['paid']==1126000 and max(r['sent'] for r in rows)<=incident['attempt']
          and incident['attempt']==previous.SENT and incident['spent'] is True
          and incident['hold']==20480000 and event['held']==81920000
          and event['reference']==4512000 and DAYS[-1]<=event['attempt']<=event['reply']<DAYS[-1]+DAY
          and event['reply']<=now,'INCIDENT_SCOPE')
    # Count each full historical commitment once. Cash observations only constrain the net.
    ledger = [(r['sent'],r['debit'],r['paid'] or 106900) for r in rows]
    ledger += [(incident['attempt'],base.TOTAL,1272000),(event['attempt'],previous.TOTAL,event['reference'])]
    month = sum(n for at,n,_ in ledger if at>=start-26*3600)
    observed = sum(v for at,_,v in ledger if at>=start-26*3600)
    daily = sum(n for at,n,_ in ledger if day(at)==day(now))
    rule = check_files()
    values = dict(request=profiles.maximum(SOL,2048,1024),stage=base.TOTAL+previous.TOTAL+TOTAL,
                  model=rows[2]['paid']+2*TOTAL,campaign=sum(n for _,n,_ in ledger)+TOTAL,
                  daily=daily+TOTAL,month=month+TOTAL)
    ceilings(rule['limits'],rule['monthly_key'],values)
    if net is not None:
        check(integer(net,TOTAL,base.key.CAP),'REMAINING')
        check(net==base.key.CAP-observed,'BALANCE_CONFLICT')
    available = min(base.key.CAP-month,net if net is not None else base.key.CAP)
    return dict(values,prior_month=month,prior_day=daily,observed=observed,net=net,
                reserve=TOTAL,margin=available-TOTAL,previous_exposure=PRIOR)
