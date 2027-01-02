"""B3.14. Project the existing limits first. Only the adopted sample gets a new cap."""
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from ai_chem_agent import check, profiles
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_agent.smoke_store import day
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s313_policy as parent

previous = parent.prior
old = previous.old
base = old.base
ROOT = 'AI-Chem-B4-B3-14'
ANCHOR = 'AI-Chem-S3-Sol-U2-314-once-v1'
PARENT = 'e233c709feac8ea7cfe6482bc08b030d3ac01904'
TREE = 'f325caca4d67c32a7c683498101294bd04ec4106'
BASE = Path(__file__).resolve().parents[2]/'docs/phase_2/ei_c2_b4_b314_policy'
PIN = '9e8e3e15d8f2378b983d28eb14293a956db1f19e6030ea754551cc43578ff1fb'
TEXT = 'c6be1bf20b5b3e4e78c80c6d1e59078e606856b5b00f4f0f9e9e2206062a18f7'
SOL, RULE = previous.SOL,parent.RULE
PRIOR, PENDING, TOTAL = 132122000,125440000,40960000
CAP = 124006000
FACTS = dict(previous.FACTS,
    attribution='S2 및 S3 총 7건의 생성, 무료 count 및 전체 활동·조정 대조. 누락·추가 사용 없음',
    month='이번 달 사용·경계 및 Astra와 B3.12a Sol 요청 반영을 대조',
    since_export='B3.12a 이후 지금까지 전용 계정·키 최신 사용 내역 직접 확인. 추가 활동·정정 없음',
    rights='계약·비용 변경권 보유, 기관·계정·상위 정책과 충돌 없음',
    funds='표시 순잔액 또는 미표시 시 전체 사용량과 보수적 잔여액 직접 검증')
AMEND = dict(
    owner=previous.AMEND['owner'],
    scope='이 설치·관측에서만 독립 Sol U2 한 표본 허용. 기존 모든 소모 유지. 순위·재시도·S4 금지',
    ceiling='누적 Sol 한도만 90000000에서 124006000 nUSD로 34006000 증액. 다른 한도 유지',
    incidents='미결 네 건 125440000 전액 유지 조건으로만 신규 진행. 귀속·조정·최종 청구 미확인',
    exception='§7.2 상한 미확인 보류에 이번 순차 내부 선예약 예외만 도입. 초과 가능',
    adopt='B3.14 제안만 이번 검토에 한해 명시 채택. 아직 유료 실행 승인 아님')
DECISIONS = dict(previous.DECISIONS,
    finality='네 건의 귀속·최종 청구 미확인. CSV 산술 대조만으로 해제하지 않음',
    dual_exposure='기존 노출 132122000과 새 약정 40960000의 동시 위험 및 실제 초과 가능성 수용',
    sol='기존 Sol 미결 두 건 각각 20480000, 기존 S3 약정 409600000 전액 유지',
    echo='U2-SOL-4 합성 검증만 완료. 실물 실패·비용·미채점 위험 수용',
    budget='신규 Sol 한 표본 40960000 nUSD 내부 예산만 승인',
    issue='B3.14 설치·대상·관측·개정에 한해 Sol U2 일회 승인')
required = previous.required


def specification():
    prior = parent.policy()
    rule = previous.check_files()
    return dict(id='EI-S3-SOL-B3.14-v1',parent=PARENT,tree=TREE,policy=parent.PIN,text=parent.TEXT,
                status='PROPOSED',active=False,default='STRICT',operational_budget=0,
                provider_bound='UNVERIFIED',external_bill='NOT_VERIFIED',model=SOL,rule=RULE,
                request=prior['request'],price=rule['price'],limits=rule['limits'],
                monthly_key=rule['monthly_key'],model_proposal=CAP,increment=34006000,
                previous_model=83046000,stage=450560000,campaign=734720000,
                pending=PENDING,settled=6682000,exposure=PRIOR,released=0,reserve=TOTAL,
                samples=1,case='U2',http=4,local_tools=1,retry=False,ranking=False,s4=False,
                adoption=list(AMEND),decisions=list(DECISIONS),notice=digest([FACTS,AMEND,DECISIONS]),
                anchor=ANCHOR,expiry='FIRST_OF_OBSERVATION_900S_KST_DAY_REVOCATION_STOP_END')


def check_files():
    raw,md = [BASE.with_suffix(ext).read_bytes() for ext in ('.json','.md')]
    check(sha256(raw)==PIN and sha256(md)==TEXT and md.count(b'~~~json\n'+raw+b'~~~')==1,
          'B314_POLICY_CHANGED')
    return loads(raw)


def policy():
    rule = check_files()
    check(canonical(rule)==canonical(specification()),'B314_SCOPE')
    return rule


def observation(at,answers,org,project,balance):
    check(answers==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    obs = base.observation(at,{k:answers[k] for k in base.FACTS},org,project,balance)
    return dict(obs,facts=answers)


def limits():
    rule = check_files()
    c = rule['limits']
    return dict(request=c['request'],model=c['models'][2],stage=c['stage'],
                campaign=c['campaign'],daily=c['daily'],month=rule['monthly_key'])


def deficits(values,caps):
    check(set(caps)==set(limits()) and all(integer(values[k],0,10**13)
          and integer(v,0,10**13) for k,v in caps.items()),'LIMIT_SCOPE')
    return {'LIMIT_'+k.upper():values[k]-v for k,v in caps.items() if values[k]>v}


def projection(prior,now):
    rule = check_files()
    sample = prior['sample']
    at = sample['attempt']
    end_of_csv = old.DAYS[-1]+old.DAY
    check(old.DAYS[-1]<=at<=sample['reply']<end_of_csv<=now and
          prior['astra']['reply']<=at and sample['spent'] is True and
          sample['pending']==PENDING and sample['exposure']==PRIOR and
          sample['reference']==1272000 and sample['comparison']=='ARITHMETIC_MATCH_ONLY',
          'B312A_HISTORY')
    period = datetime.fromtimestamp(now,timezone.utc).strftime('%Y%m')
    start,end = base.key.month_window(period)
    # This vintage stops immediately before B3.12a. Its proposed TOTAL now
    # represents a historical commitment. Count that timestamp once in both windows.
    before = old.amounts(prior,now,start,None)
    same_month = at>=start-26*3600
    monthly = before['prior_month']+(TOTAL if same_month else 0)
    observed = before['observed']+(sample['reference'] if same_month else 0)
    daily = before['prior_day']+(TOTAL if day(at)==day(now) else 0)
    values = dict(request=profiles.maximum(SOL,2048,1024),model=before['model']+TOTAL,
                  campaign=before['campaign']+TOTAL,stage=before['stage']+TOTAL,
                  month=monthly+TOTAL,daily=daily+TOTAL)
    check((before['model'],values['model'],values['stage'],values['campaign'],2*values['request'])
          ==(83046000,CAP,450560000,734720000,TOTAL),'PRIOR_COMMITMENTS')
    caps = limits()
    holds = deficits(values,caps)
    if not start<=now<now+3600<=end:
        holds['MONTH_WINDOW'] = None
    if digest(asdict(tariff(SOL,now,False)))!=rule['request']['tariff']:
        holds['RATE_CHANGED'] = None
    return dict(period=period,values=values,limits=caps,shortfalls=holds,proposal=CAP,
                model_remaining=caps['model']-before['model'],previous_model=before['model'],
                prior_month=monthly,prior_day=daily,observed=observed,reserve=TOTAL,
                pending=PENDING,settled=6682000,exposure=PRIOR,combined_risk=PRIOR+TOTAL,
                reference_only=1272000,released=0)


def budget(prior,obs,now):
    check(obs['facts']==dict.fromkeys(FACTS,'YES'),'ACCOUNT_CHANGED')
    _,net = base.window(dict(obs,facts={k:obs['facts'][k] for k in base.FACTS}),now)
    costs = projection(prior,obs['at'])
    for key in costs['shortfalls']:
        check(key=='LIMIT_MODEL',key)
    check(costs['shortfalls']=={'LIMIT_MODEL':34006000},'LIMIT_SCOPE')
    if net is not None:
        check(integer(net,TOTAL,base.key.CAP),'REMAINING')
        check(net==base.key.CAP-costs['observed'],'BALANCE_CONFLICT')
    available = base.key.CAP-costs['prior_month']
    if net is not None:
        available = min(available,net)
    check(available>=TOTAL,'LIMIT_MONTH')
    return dict(costs,net=net,available=available,margin=available-TOTAL)
