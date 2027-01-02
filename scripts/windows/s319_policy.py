"""New sample only. Keep the entire B318 commitment on the reservation ledger."""
from dataclasses import asdict
from pathlib import Path

from ai_chem_agent import adapter, boundary_check, check, smoke_wire as wire
from ai_chem_agent.smoke_policy import digest, integer, tariff
from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
import s316_matrix as m
import s318_policy as old
from s318_policy import (gate, base, INPUT, OUTPUT, MODELS, ORDER, KEY, TTL, MIN_ISSUE,
                         MIN_RUN, PENDING, TOTAL, allocations, gaps, tranches)

ROOT = 'AI-Chem-B4-B3-19'
ANCHOR = ROOT+'-replacement-once'
PARENT = '76c34c1c07b8bb68651a3863e7f6ec0bc5ada138'
TREE = 'bfdf81b3f9d1a7353f67543f3f627826b299f14c'
RESULT = '6ee0adeebaefea2491b1de7cdd483d15639e4c3bd6d83e33737e735c10b6d4c8'
DOC = Path(__file__).resolve().parents[2]/'docs/phase_2'
PIN = 'd592398ea8b69374de2d83e7c9713354bd3de1964fdc19015d5f11f5bfb74b7a'
TEXT = '8a37749fcba171b4bbf42e1a667bd0c69f792ba0d1a3fe704cfd724136d94ca5'
MATRIX = '895875b90a58f542e77e7b51ed66d6c3bf7a5d39c2845098259344d7a6224509'
PAID = old.PAID+1652000
PRIOR = PAID+PENDING
PAGE = ' 첫 목록 페이지의 실행 규약은 limit=10, cursor=null입니다.'
FACTS = dict(old.FACTS,
    attribution='S2 4건·S3 7건·S4 Sol 첫 유료 생성 1건 및 무료 count를 전용 키 이력과 대조함',
    since_export='기존 CSV 이후 위 기록 외 추가 사용·정정·지연·타 키 활동이 없음을 직접 확인함')
AMEND = dict(old.AMEND,
    scope='기존 유료 Sol S2 HOLD 보존. Sol S2 신규 표본 → Astra S2 → Sol R1 → Astra R1만 허용',
    daily='이번 KST 일에만 부족분만큼 증액',
    stage='S4 기존 약정 포함 1,382,400,000 nUSD',
    sol_cap='Sol 누계 400,486,000 nUSD',astra_cap='Astra 누계 1,602,392,000 nUSD',
    adopt='이번 관측·설치에서만 B3.19 정책 채택. 실행 승인과 별개')
DECISIONS = dict(old.DECISIONS,
    dual_exposure='기존 노출 148810000과 신규 약정 포함 840010000 nUSD 및 초과 위험 수용',
    replacement='기존 Sol S2 1652000 nUSD와 별도로 새 Sol S2 유료 표본 69120000 nUSD 허용')
CONTINUE = '정산과 모든 안전 검증 완료 시에만 허용 범위 안의 목록 오답을 실패로 채점하고 다음 독립 세션 진행'


def required(obs):
    return [*old.required(obs),'replacement']


def amendments(form):
    return [k for k in AMEND if k!='daily' or k in form['costs']['shortfalls']]


class Question(wire.Question):
    def current(self):
        body = loads(super().current().create)
        body['instructions'] += PAGE
        return wire.Candidate(wire.wire(body),wire.wire({k:body[k] for k in wire.COUNT_FIELDS}))


def matrix():
    # Rebuild both bodies through the real conversation, with per-session random aliases.
    data = old.matrix()
    with boundary_check.no_external_io():
        for item in data['sessions']:
            case,model = item['case'],item['model']
            q = Question('S4',case,model,OUTPUT)
            peer = wire.Replica()
            peer.begin(case)
            aliases = {}
            try:
                for turn,row in enumerate(item['rows'],1):
                    pair = q.build()
                    count = peer.send(wire.COUNT,pair.count,30,lambda:False)
                    receipt = wire.count_receipt(pair,count,model,tariff(model,0,True))
                    check(receipt['verified_input_tokens']==row['tokens'] and q.current()==pair,'COUNT')
                    if turn==1:
                        row['first'] = pair.binding
                    row.update(count_bytes=len(pair.count),create_bytes=len(pair.create),
                               count_template=m.template(pair.count,aliases),
                               create_template=m.template(pair.create,aliases))
                    reply = peer.send(wire.PATH,pair.create,30,lambda:False)
                    value = adapter.envelope(reply,model)
                    check(q.accept(value,adapter.normalize(value)) is (turn==3),'MATRIX')
            finally:
                q.conv.close()
    return dict(data,version='B3.19',page=PAGE,parent_matrix=old.MATRIX)


def specification():
    return dict(old.specification(),version='B3.19',parent=PARENT,tree=TREE,parent_policy=old.PIN,
                parent_text=old.TEXT,anchor=ANCHOR,matrix=MATRIX,predecessor=RESULT,
                s5='HOLD',previous=limits(False),proposed=limits(True),paid=PAID,
                decisions=list(DECISIONS),notice=digest([FACTS,AMEND,DECISIONS,CONTINUE]),
                continuation='EXPLICIT_ONLY_FIRST_PAGE_ENUM_OR_LIMIT',daily='MINIMUM_TODAY_ONLY',
                nonce='WINDOW_AND_PAGE',automatic_retry=False)


def limits(proposed):
    previous = old.limits(True)
    return (dict(previous,stage=1382400000,sol=400486000,astra=1602392000,daily=1628160000)
            if proposed else previous)


def projection(prior,now):
    period = gate.period(prior['ledger'],now)
    check(now>=prior['complete'] and period['campaign']==1589760000 and
          prior['models']==dict(zip(MODELS,(262246000,1049432000))) and
          prior['ledger'][-1][1]==TOTAL,'HISTORY')
    rule = check_files()
    values = old.accumulate(period,prior['models'],allocations())
    values['stage'] += TOTAL
    proposed = dict(rule['proposed'])
    proposed['daily'] = min(proposed['daily'],max(rule['previous']['daily'],values['daily']))
    blocks = gaps(values,proposed)
    if not period['clear_window']:
        blocks['MONTH_WINDOW'] = None
    for model in MODELS:
        if digest(asdict(tariff(model,now,False)))!=rule['rates'][model]:
            blocks['PRICE_CHANGED'] = None
    start,_ = base.key.month_window(period['utc_month'])
    observed = sum(amount for at,amount in prior['reference'] if at>=start-26*3600)
    return dict(prior=period,values=values,shortfalls=gaps(values,rule['previous']),
                proposed=proposed,after_amendment=blocks,observed=observed,reserve=TOTAL,
                remaining_internal=KEY-values['month'],combined_risk=PRIOR+TOTAL,released=0)


def artifact(name,pin):
    raw = (DOC/('ei_c2_b4_b319_'+name)).read_bytes()
    check(sha256(raw)==pin,'B319_DIGEST')
    return raw


def check_files():
    raw = artifact('policy.json',PIN)
    check(artifact('policy.md',TEXT).count(b'~~~json\n'+raw+b'~~~')==1,'B319_TEXT')
    artifact('matrix.json',MATRIX)
    return loads(raw)


def policy():
    rule = check_files()
    check(canonical(rule)==canonical(specification()) and
          canonical(loads(artifact('matrix.json',MATRIX)))==canonical(matrix()),'B319_POLICY')
    return rule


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
    check(not costs['after_amendment'] and costs['values']['stage']==2*TOTAL,'LIMIT_SCOPE')
    available = costs['remaining_internal']+TOTAL
    if net is not None:
        check(integer(net,TOTAL,KEY),'REMAINING')
        check(net==KEY-costs['observed'],'BALANCE_CONFLICT')
        available = min(available,net)
    check(available>=TOTAL,'LIMIT_MONTH')
    return dict(costs,net=net,available=available,margin=available-TOTAL)
