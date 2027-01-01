"""Proposed local decision for one additional independent Sol sample."""
from pathlib import Path

from ai_chem_agent import check
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s311_policy as old

PARENT = 'e8b0a8d21a990ec007a293d46bb967c8fbd1912f'
TREE = '37b1258e7b91a7d00b2524acda623ae9dc667f49'
SOURCE_PARENT = '14ffdcc268c48f359940f099c09c5b509ae886b2'
ROOT = 'AI-Chem-B4-B3-12a'
ANCHOR = old.ANCHOR
BASE = Path(__file__).resolve().parents[2]/'docs/phase_2/ei_c2_b4_b312_policy'
PIN = '5ab9676efd718c75c960d6d5b78e40e6b1c9fbf72fb13ebf11fbfd78d290a3b9'
TEXT = '0c6ddd2dabfbef1b07d2324e3ae8e203392493bcbfcd2a58bf95c1d31023ea2e'
RULE, PRIOR, SOL = old.RULE, old.PRIOR, old.SOL
FACTS = dict(old.FACTS,
    since_export='Astra 요청 이후 현재까지 사용·조정 내역 및 전용 키 활동 확인. 추가 요청·조정·누락 없음',
    unchanged='전용 키 교체·권한 변경·동시 사용자 없음, 발송 중 변경 시 즉시 철회')
AMEND = dict(
    owner='개인 프로젝트의 계약 변경권과 지출 결정권을 모두 보유하고 상위 제한과 충돌 없음',
    scope='B3.9 추가 평가 금지를 이번 독립 gpt-6.2-sol U2 한 건에 한해 변경. 과거 소모·결과 유지',
    incidents='B3.8 미결 제한의 예외는 Luna·Sol·Astra 미결 104960000 nUSD 전액 유지 조건뿐',
    exception='§7.2 공급자 상한 미확인 보류에 이번 내부 선예약 예외만 도입. 초과 청구 가능',
    adopt='UTC 당일 자료는 잠정치이며 미결 전액 유지 및 최신 활동 확인 조건으로 B3.12a 부속안을 이번 설치·사건·관측에 한해 채택. 별도 위험·비용·실행 승인 전 전송 금지')
DECISIONS = {k:v for k,v in old.DECISIONS.items() if k not in ('enact','transition')}


def required(obs):
    return [k for k in old.required(obs) if k in DECISIONS]


def observation(at,answers,org,project,balance):
    check(answers==dict.fromkeys(FACTS,'YES'),'ACTIVITY_OR_ACCOUNT')
    row = old.observation(at,{k:answers[k] for k in old.FACTS},org,project,balance)
    return dict(row,facts=answers)


def projection(prior,now):
    if now>=old.DAYS[-1]+old.DAY:
        return old.projection(prior,now)
    if now<prior['astra']['reply']:
        return dict(status='HOLD',reason='HISTORY_TIME')
    month = old.datetime.fromtimestamp(now,old.timezone.utc).strftime('%Y%m')
    start,end = old.base.key.month_window(month)
    if not start<=now<now+3600<=end:
        return dict(status='HOLD',reason='MONTH_WINDOW')
    return dict(status='ACCOUNT_REVIEW_REQUIRED',period=month,
                snapshot='PROVISIONAL',**old.amounts(prior,now,start,None))


def budget(prior,obs,now):
    check(obs['facts']==dict.fromkeys(FACTS,'YES'),'ACTIVITY_OR_ACCOUNT')
    check(obs['at']>=prior['astra']['reply'],'HISTORY_TIME')
    if obs['at']>=old.DAYS[-1]+old.DAY:
        costs = old.budget(prior,dict(obs,facts={k:obs['facts'][k] for k in old.FACTS}),now)
    else:
        # Keep the original observation, month, cap and ledger checks.
        start,net = old.base.window(dict(obs,facts={k:obs['facts'][k] for k in old.base.FACTS}),now)
        costs = old.amounts(prior,now,start,net)
    check(costs['reserve']==old.TOTAL and costs['margin']>=0,'RESERVE')
    return costs


def specification():
    prev = old.policy()
    return dict(prev,id='EI-S3-SOL-B3.12a-v1',parent=PARENT,parent_tree=TREE,
                policy=old.PIN,text=old.TEXT,operator_authority='SEPARATE_LOCAL_ADOPTION_REQUIRED',
                amendments=['B3.9:one-additional-Sol-U2','B3.8:retain-three-full-holds',
                            '7.2:one-internal-reservation-exception'],
                claim='SHARED_SOL_SAMPLE_ONCE',expiry='FIRST_OF_OBSERVATION_GRANT_KST_DAY_STOP_COMPLETION',
                snapshot='AFTER_ASTRA_REPLY_WITH_CURRENT_ACTIVITY_CHECK',samples=1,release_nusd=0,ranking=False,carry_grants=False,
                adoption=list(AMEND),decisions=list(DECISIONS),notice=digest([FACTS,AMEND,DECISIONS]))


def check_files():
    raw,text = (BASE.with_suffix(ext).read_bytes() for ext in ('.json','.md'))
    check(sha256(raw)==PIN and sha256(text)==TEXT and text.count(b'~~~json\n'+raw+b'~~~')==1,
          'AMENDMENT_CHANGED')
    return loads(raw)


def policy():
    rule = check_files()
    check(canonical(rule)==canonical(specification()),'AMENDMENT_SCOPE')
    return rule
