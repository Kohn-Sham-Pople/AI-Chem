"""Proposed local decision for one additional independent Sol sample."""
from pathlib import Path

from ai_chem_agent import check
from ai_chem_agent.smoke_policy import digest
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s311_policy as old

PARENT = 'e8b0a8d21a990ec007a293d46bb967c8fbd1912f'
TREE = '37b1258e7b91a7d00b2524acda623ae9dc667f49'
ROOT = 'AI-Chem-B4-B3-12'
ANCHOR = old.ANCHOR
BASE = Path(__file__).resolve().parents[2]/'docs/phase_2/ei_c2_b4_b312_policy'
PIN = '3804fcc39484a2e564cc2705e2f53d073e627f8759f5742c175c5256887629b2'
TEXT = 'c6887ba6106dc9bedc224a34963ab32e946f300a2bd4ac274643d1e0bfd2dd12'
RULE, PRIOR, SOL = old.RULE, old.PRIOR, old.SOL
FACTS = dict(old.FACTS,
    since_export='주간 종료부터 지금까지 전체 사용·조정 내역 조회 성공, 추가 활동·누락·변경 없음',
    unchanged='전용 키 교체·권한 변경·동시 사용자 없음, 발송 중 변경 시 즉시 철회')
AMEND = dict(
    owner='개인 프로젝트의 계약 변경권과 지출 결정권을 모두 보유하고 상위 제한과 충돌 없음',
    scope='B3.9 추가 평가 금지를 이번 독립 gpt-6.2-sol U2 한 건에 한해 변경. 과거 소모·결과 유지',
    incidents='B3.8 미결 제한의 예외는 Luna·Sol·Astra 미결 104960000 nUSD 전액 유지 조건뿐',
    exception='§7.2 공급자 상한 미확인 보류에 이번 내부 선예약 예외만 도입. 초과 청구 가능',
    adopt='B3.12 부속안을 이번 설치·사건·관측에 한해 채택. 별도 위험·비용·실행 승인 전 전송 금지')
DECISIONS = {k:v for k,v in old.DECISIONS.items() if k not in ('enact','transition')}


def required(obs):
    return [k for k in old.required(obs) if k in DECISIONS]


def observation(at,answers,org,project,balance):
    check(answers==dict.fromkeys(FACTS,'YES'),'ACTIVITY_OR_ACCOUNT')
    row = old.observation(at,{k:answers[k] for k in old.FACTS},org,project,balance)
    return dict(row,facts=answers)


def budget(prior,obs,now):
    check(obs['facts']==dict.fromkeys(FACTS,'YES'),'ACTIVITY_OR_ACCOUNT')
    costs = old.budget(prior,dict(obs,facts={k:obs['facts'][k] for k in old.FACTS}),now)
    check(costs['reserve']==old.TOTAL and costs['margin']>=0,'RESERVE')
    return costs


def specification():
    prev = old.policy()
    return dict(prev,id='EI-S3-SOL-B3.12-v1',parent=PARENT,parent_tree=TREE,
                policy=old.PIN,text=old.TEXT,operator_authority='SEPARATE_LOCAL_ADOPTION_REQUIRED',
                amendments=['B3.9:one-additional-Sol-U2','B3.8:retain-three-full-holds',
                            '7.2:one-internal-reservation-exception'],
                claim='SHARED_SOL_SAMPLE_ONCE',expiry='FIRST_OF_OBSERVATION_GRANT_KST_DAY_STOP_COMPLETION',
                samples=1,release_nusd=0,ranking=False,carry_grants=False,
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
