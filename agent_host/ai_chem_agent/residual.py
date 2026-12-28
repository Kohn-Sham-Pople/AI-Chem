"""B4-B3. An explicit decision about uncertainty cannot change an observed fact."""
from ai_chem_input.config import loads
from ai_chem_input.provenance import sha256
from . import check, personal, risk
from .profiles import MODELS, SHORT, prices
from .smoke_policy import S2_MATRIX, digest

BASE = risk.BASE.with_name('ei_c2_b4_b3_policy')
PIN = '523f7cb44983baca5bf0a97e9398ef45ad8382aa3faab6ab3582afc148ee9b9d'
TEXT = 'de5733bd8650d3fa30f816fee5c03468967ca78d47ee42340a1d5aa55fd1e5bd'
ID = 'EI-7.2-S2-G4-personal-residual-v1'
RISKS = {
    'provider_bound': '청구 입력 상한 미검증. 새 count와 청구량이 다를 수 있고 월 한도 집행도 늦을 수 있습니다.',
    'cache': '공개 기본 30분의 실제 적용 미확인. 읽기 할인 없이 쓰기 1.25배 또는 2.5배 비용을 감안하세요.',
    'failure': '거부·실패·취소·중단·시간초과의 과금 범위 미확인. 응답이 없어도 과금될 수 있습니다.',
    'extras': '텍스트 외 추가 요금 배제 미확인. 토큰 사용량만으로 총 청구액을 정산하지 못할 수 있습니다.',
}
NOTICE = ('이미 전송한 요청은 내부 한도와 예약액을 초과할 수 있습니다. 초과·미확정 시 중단하고 '
          '노출을 유지한 채 사용 내역과 청구액을 대조하세요. 자동 재시도·해제 없음. '
          '거절은 ! 또는 빈 입력입니다. 이 항목만 수용하려면 마지막 줄을 입력하세요.')


def policy():
    b2 = personal.policy()
    raw = BASE.with_suffix('.json').read_bytes()
    doc = BASE.with_suffix('.md').read_bytes()
    check(sha256(raw)==PIN and sha256(doc)==TEXT and doc.count(b'```json\n'+raw+b'```')==1,
          'ADDENDUM_CHANGED')
    p = loads(raw)
    check(p['id']==ID and p['inherits']==personal.PIN and p['inherits_text']==personal.TEXT
          and p['individual_choices']==list(RISKS) and p['matrix']==S2_MATRIX
          and p['status']=='PROPOSED' and p['active'] is False and p['default']=='STRICT'
          and p['provider_bound']=='UNVERIFIED' and p['disproof']=='HOLD'
          and all(p[k]==b2[k] for k in ('stage','case','campaigns','approval_seconds')),
          'POLICY_SCOPE')
    return dict(b2,**p,candidate='PERSONAL_RESIDUAL_G4')


def pricing_check(p):
    """The approved wire has no selectable tier, region, tool, or long input."""
    caps = p['candidate_nusd']
    check(p['input']==8192<=SHORT and p['output']==1024 and p['tools']==0
          and p['region']=='GLOBAL' and p['tier']=='default','PRICE_SCOPE_UNVERIFIED')
    rows = {}
    for model,limit,expected in zip(MODELS,caps['models'],risk.ESTIMATE):
        normal,read,out,short,long = prices(model)['short']
        check(0<=read<=normal and 4*short==5*normal and 2*long==5*normal,'PRICE_CHANGED')
        costs = {k:8192*rate+1024*out for k,rate in
                 (('ordinary',normal),('write30m',short),('write12h',long))}
        check(max(costs.values())==expected<=min(limit,caps['request']),'BUDGET')
        rows[model] = costs
    check(len(rows)==4 and sum(risk.ESTIMATE)==p['scenario_s2_nusd']['G']
          <=min(caps['campaign'],caps['stage'],caps['daily']),'BUDGET')
    return rows


def assess(record,release,now,terms,*,draft=False):
    p = policy()
    form,f = personal.assess(record,release,now,terms,draft=draft)
    fields = f['fields']
    # B2 filters unsupported rows. Here a filtered row must never become an
    # eligible absence. None in a current scoped statement means no assertion.
    row = form['terms']
    invalid = type(terms) is not tuple or (bool(terms) and (len(terms)!=1 or row is None))
    conflicts = []
    unknown = []
    for key in RISKS:
        if key=='provider_bound':
            continue
        field = fields[key]
        if invalid or (row and row[key] is not None and not field['eligible']):
            conflicts.append(key)
            field.update(eligible=False,reason='INVALID_TERMS' if invalid else 'TERMS_CONFLICT')
        elif not field['eligible']:
            field.update(source=personal.UNKNOWN,reason='NO_PROVIDER_SCOPE',
                         resolution='INDIVIDUAL_CHOICE_ONLY')
            unknown.append(key)
    required = ['provider_bound',*unknown]
    missing = [k for k in personal.QUESTIONS if not fields[k]['eligible']]
    ready = not (missing or conflicts) and f['record']=='RECORDED'
    expiry = min(f['valid_until'],row['expires'] if row else f['valid_until']) if ready else None
    # Bind the actual statements (including absent ones), target, exact risk list,
    # limits, sensitivity and provenance, not a caller-provided authorization flag.
    sensitivity = pricing_check(p)
    form.update(required=required,policy=digest(p),sensitivity=sensitivity,
                review=digest([PIN,TEXT,RISKS,NOTICE]),target=personal.target(record['values']) if record else None)
    f.update(policy=ID,policy_digest=PIN,policy_text=TEXT,policy_status=p['status'],
             reviewable=ready,eligible=False,policy_handled=[],required_choices=required,
             pending_choices=required,unknown=unknown,conflicts=conflicts,missing_fields=missing,
             sensitivity_nusd=sensitivity,scenario_s2_nusd=p['scenario_s2_nusd'],
             target_digest=form['target'],expires=expiry,provider_bound='UNVERIFIED',
             price_eligible=f['price_eligible'] and not conflicts,
             price='CONFLICT' if conflicts else f['price'],risk_notices=RISKS,
             price_policy_permitted=False,warning=personal.WARNING+' '+risk.WARNING)
    return form,f


def choices(required,previous,*,policy_id=ID,risks=RISKS):
    """Bind each affirmative answer to the evidence ticket and previous answer."""
    rows = []
    for k in required:
        marker = digest([policy_id,previous,k,risks[k],NOTICE])
        rows.append(dict(item=k,answer='ACCEPT',binding=marker))
        previous = marker
    return rows


def ask(io,required,previous,*,policy_id=ID,risks=RISKS):
    rows = choices(required,previous,policy_id=policy_id,risks=risks)
    for row in rows:
        k = row['item']
        token = 'ACCEPT '+k+' '+row['binding'][:16]
        check(io.ask(f'위험 [{k}] {risks[k]}\n{NOTICE}\n{token}')==token,'CANCELLED')
    return rows


def explain(facts,done,blockers):
    """Read-only rendering after replay of the individual acceptance chain."""
    handled = facts['required_choices'] if done>=2 else []
    usable = done>=3 and facts['reviewable'] and 'RUN_CONSUMED' not in blockers
    facts.update(policy_handled=handled,pending_choices=[] if handled else facts['required_choices'],
                 price_policy_permitted=done>=3,eligible=usable)
    unresolved = sorted(set(blockers) & {'EVIDENCE_INVALID','APPROVAL_CHANGED','RISK_CHOICES',
                                             'ISSUE_INCOMPLETE_OR_INVALID','POLICY_SCOPE'})
    return dict(unknown=facts['unknown'],conflicts=facts['conflicts'],
                missing_fields=facts['missing_fields'],handled=handled,
                eligible_to_review=facts['reviewable'],pending_choices=facts['pending_choices'],
                missing_decisions=list(risk.DECISIONS[done:]),blocking_reasons=sorted(set(blockers)),
                provider_bound='UNVERIFIED',code_blockers=unresolved,operator_only_if_visible=not unresolved and not facts['conflicts'])
