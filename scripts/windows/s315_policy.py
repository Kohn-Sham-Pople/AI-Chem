"""B3.15. Only the new Astra sample can propose two independent budget changes."""
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from ai_chem_agent import check, profiles, risk
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_agent.smoke_store import day
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s39_policy as astra
import s314_policy as parent
import s314_week as week

base = astra.p
ROOT = 'AI-Chem-B4-B3-15'
ANCHOR = 'AI-Chem-S3-Astra-U2-315-once-v1'
PARENT = 'd2a372a7643531df1d53c4cb7368add56d014ae0'
TREE = 'c58a59bc6d074100442b4f03fabfe2f2756d5233'
BASE = Path(__file__).resolve().parents[2]/'docs/phase_2/ei_c2_b4_b315_policy'
PIN = 'b549b86ae2f088320fb3ee766dd48a3ea41b053a1a02c7f4ab6b60599b1988b9'
TEXT = '294f936f678ba8105e3469b10077c06deedfa3dad53936ec9208893234ff599f'
MODEL, RULE = astra.ASTRA,'U2-ASTRA-2'
PRIOR, PENDING, PAID = 135254000,125440000,9814000
TOTAL = astra.TOTAL
CHANGES = dict(model=496472000,stage=614400000)
GAPS = dict(LIMIT_MODEL=136472000,LIMIT_STAGE=114400000)
FACTS = dict(parent.FACTS,
    access='Astra 및 두 POST의 제한된 쓰기 권한 확인',
    attribution='기존 7건과 별도 B3.14 Sol 2건, 무료 count 및 전체 활동·조정 직접 대조',
    month='당월 전체 사용·경계와 B3.14 반영 확인. 집계 지연 또는 누락 없음',
    since_export='마지막 Sol 이후 지금까지 추가 활동·조정 없음. 전용 계정·키 실측 확인')
AMEND = dict(
    owner=parent.AMEND['owner'],
    scope='이 설치와 관측의 신규 Astra U2 한 건만 허용. 기존 결과·소모 유지. 순위·S4 금지',
    model='Astra 누적 한도 360000000 → 496472000 nUSD. 이번 한 건에만 136472000 증액',
    stage='S3 단계 한도 500000000 → 614400000 nUSD. 이번 한 건에만 114400000 증액',
    incidents=parent.AMEND['incidents'],exception=parent.AMEND['exception'],
    adopt='이번 검토에 한해 B3.15 부속안 채택. 아직 비용·발송 승인 아님')
DECISIONS = dict(parent.DECISIONS,
    dual_exposure='노출 135254000과 새 약정 163840000 동시 위험 및 실제 초과 가능성 수용',
    sol='Sol 미결 두 건 각각 20480000, B3.14 정산 3132000 및 기존 S3 약정 450560000 유지',
    echo='이전 Astra 여섯째 키 미상. 신규 규칙 실패·미채점·비용 발생 가능성 수용',
    astra='기존 Astra 미결 81920000 전액 유지. 신규 독립 평가 한 건만 선택',
    price=astra.DECISIONS['price'],budget='Astra 두 생성에만 163840000 nUSD 내부 예산 승인',
    issue='이번 설치·관측·채택·대상에 한정된 Astra U2 일회 실행 승인')
required = parent.required


def specification():
    prev,src = parent.policy(),astra.policy()
    check(src['limits']==prev['limits'] and src['monthly_key']==prev['monthly_key']
          and src['request']['reserve_each']*2==TOTAL==163840000,'SOURCE_LIMITS')
    return dict(id='EI-S3-ASTRA-B3.15-v1',parent=PARENT,tree=TREE,policy=parent.PIN,text=parent.TEXT,
                status='PROPOSED',active=False,default='STRICT',operational_budget=0,
                provider_bound='UNVERIFIED',external_bill='NOT_VERIFIED',live_dispatch='HOLD',
                model=MODEL,rule=RULE,request=src['request'],dynamic=src['dynamic'],price=src['price'],
                limits=src['limits'],monthly_key=src['monthly_key'],proposal=CHANGES,increments=GAPS,
                previous_model=332632000,previous_stage=450560000,campaign=898560000,
                pending=PENDING,settled=PAID,exposure=PRIOR,released=0,reserve=TOTAL,
                samples=1,case='U2',http=4,local_tools=1,retry=False,ranking=False,s4=False,
                adoption=list(AMEND),decisions=list(DECISIONS),notice=digest([FACTS,AMEND,DECISIONS]),
                anchor=ANCHOR,expiry=prev['expiry'])


def check_files():
    raw,md = [BASE.with_suffix(ext).read_bytes() for ext in ('.json','.md')]
    check(sha256(raw)==PIN and sha256(md)==TEXT and md.count(b'~~~json\n'+raw+b'~~~')==1,
          'B315_POLICY_CHANGED')
    return loads(raw)


def policy():
    rule = check_files()
    check(canonical(rule)==canonical(specification()),'B315_SCOPE')
    return rule


def observation(at,answers,org,project,balance):
    check(answers==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    obs = base.observation(at,{k:answers[k] for k in base.FACTS},org,project,balance)
    return dict(obs,facts=answers)


def limits():
    rule = check_files()
    c = rule['limits']
    return dict(request=c['request'],model=c['models'][3],stage=c['stage'],
                campaign=c['campaign'],daily=c['daily'],month=rule['monthly_key'])


def commitments(prior,now):
    rows = prior['history']
    first,event,last,sol = (prior[k] for k in ('s3','astra','sample','success'))
    check([r['model'] for r in rows]==list(profiles.MODELS) and
          tuple(r['debit'] for r in rows)==tuple(risk.ESTIMATE) and
          [r['paid'] for r in rows]==[0,604000,1126000,4952000] and
          max(r['sent'] for r in rows)<=first['attempt']==astra.SENT and
          week.LAST<=event['attempt']<=event['reply']<=last['attempt']<=last['reply']<week.END
          <=sol['attempt']<=sol['complete']<week.END+week.old.DAY and sol['complete']<=now,
          'HISTORY_TIME')
    check(first['spent'] is last['spent'] is sol['spent'] is True and
          event['reference']==4512000 and last['reference']==1272000 and
          sol['settled']==3132000 and PAID==sum(r['paid'] for r in rows)+sol['settled'] and
          2560000+first['hold']+event['held']+20480000==last['pending']==PENDING and
          last['exposure']+sol['settled']==PENDING+PAID==PRIOR,'HISTORY_AMOUNTS')
    # Third column is for comparing a displayed net only. Never debit it again.
    previous = [(r['sent'],r['debit'],r['paid'] or 106900) for r in rows]
    stages = [(first['attempt'],base.TOTAL,1272000),(event['attempt'],astra.TOTAL,event['reference']),
              (last['attempt'],parent.TOTAL,last['reference']),(sol['attempt'],parent.TOTAL,sol['settled'])]
    return previous,stages


def projection(prior,now):
    rule = check_files()
    previous,stages = commitments(prior,now)
    period = datetime.fromtimestamp(now,timezone.utc).strftime('%Y%m')
    start,end = base.key.month_window(period)
    ledger = previous+stages
    month = [r for r in ledger if r[0]>=start-26*3600]
    monthly = sum(r[1] for r in month)
    daily = sum(r[1] for r in ledger if day(r[0])==day(now))
    model = previous[3][2]+2*base.RESERVE[MODEL]+stages[1][1]
    stage = sum(r[1] for r in stages)
    values = dict(request=profiles.maximum(MODEL,2048,1024),model=model+TOTAL,stage=stage+TOTAL,
                  campaign=sum(r[1] for r in ledger)+TOTAL,month=monthly+TOTAL,daily=daily+TOTAL)
    check(model==rule['previous_model'] and stage==rule['previous_stage'] and
          values['campaign']==rule['campaign'] and 2*values['request']==TOTAL,'PRIOR_COMMITMENTS')
    caps = limits()
    holds = parent.deficits(values,caps)
    if not start<=now<now+3600<=end:
        holds['MONTH_WINDOW'] = None
    if digest(asdict(tariff(MODEL,now,False)))!=rule['request']['tariff']:
        holds['RATE_CHANGED'] = None
    return dict(period=period,values=values,limits=caps,shortfalls=holds,proposal=CHANGES,
                previous_model=model,previous_stage=stage,prior_month=monthly,prior_day=daily,
                observed=sum(r[2] for r in month),reserve=TOTAL,pending=PENDING,settled=PAID,
                exposure=PRIOR,combined_risk=PRIOR+TOTAL,released=0)


def budget(prior,obs,now):
    check(obs['facts']==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    _,net = base.window(dict(obs,facts={k:obs['facts'][k] for k in base.FACTS}),now)
    costs = projection(prior,obs['at'])
    for key in costs['shortfalls']:
        check(key in GAPS,key)
    check(costs['shortfalls']==GAPS,'LIMIT_SCOPE')
    if net is not None:
        check(integer(net,TOTAL,base.key.CAP),'REMAINING')
        check(net==base.key.CAP-costs['observed'],'BALANCE_CONFLICT')
    available = base.key.CAP-costs['prior_month']
    if net is not None:
        available = min(available,net)
    check(available>=TOTAL,'LIMIT_MONTH')
    return dict(costs,net=net,available=available,margin=available-TOTAL)
