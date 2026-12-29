"""Local review only. Drafts have no settlement or authority semantics."""
import os
from pathlib import Path
import re

from ai_chem_input.errors import InputError
from ai_chem_input.provenance import canonical, sha256
from . import Stop, check, carry, operations as ops, reconciliation as csvs, security
from .smoke_policy import digest, integer

PARTS = ('key','activity','billing')
QUESTIONS = {
    'custody':'당시부터 지금까지 전용 키와 전용 프로젝트를 단독 사용·보관했고 교체·노출·표시명 재사용이 없습니까?',
    'filters':'조직 전체, 모든 프로젝트·API 소스·엔드포인트가 보이며 필터 누락이 없었습니까?',
    'unique':'전체 관측 기간의 유일한 과금 활동이 사건일 Luna 한 건이며 조직·키·모델·프로젝트 내역이 일치합니까?',
    'changes':'현재까지 타 사용·조정·누락·설정 변경의 징후가 없습니까?',
    'exclusive':'이번 달 전체 또는 이번 달 신규 발급부터 현재까지 해당 키는 이 사건 외 사용이 없고 현재 유효합니까?',
}
UNKNOWN = 'UNKNOWN'


def tracking(value):
    check(type(value) is str and 'sk-' not in value.lower()
          and re.fullmatch(r'key[-_][A-Za-z0-9][A-Za-z0-9_-]{6,123}',value),'PUBLIC_ID_FORMAT')
    return csvs.identifier('key_id',value)


def base_sources(row):
    return {k:row['sources'].get(k) for k in ('usage','cost')}


def independent(event,row,folder,now):
    results = dict.fromkeys(PARTS,UNKNOWN)
    pins = base_sources(row)
    if folder and row['arithmetic']=='MATCH':
        folder = Path(folder)
        try:
            security.verify(folder,directory=True,root=True)
        except (Stop,OSError):
            return dict.fromkeys(PARTS,'CONFLICT'),pins
        basis = None
        for part in PARTS:
            if not os.path.lexists(folder/(part+'.json')):
                continue
            try:
                record = csvs.worksheet(folder,part,pins)
                csvs.validate_part(event,dict(row),part,record,now,record.get('basis'))
                check(part!='billing' or record.get('basis') in
                      ('DIRECT_REQUEST','UNIQUE_ORGANIZATION'),'BASIS')
                if part=='activity':
                    basis = record['basis']
                if part=='billing' and basis:
                    check(record['basis']==basis,'COST_SCOPE')
                results[part] = 'SOURCE_REVIEWED'
            except (Stop,InputError,ValueError,TypeError,KeyError,OSError,RecursionError):
                results[part] = 'CONFLICT'
    return results,pins


def observations(public=None,**answers):
    check(set(answers)<=set(QUESTIONS)|{'window','limit'},'OBSERVATION')
    return dict({k:UNKNOWN for k in QUESTIONS},window=None,limit=None,
                tracking=tracking(public) if public is not None else None) | answers


def validate(values):
    check(set(values)==set(observations()) and
          all(values[k] in ('YES','NO',UNKNOWN) for k in QUESTIONS),'OBSERVATION')
    pin = values['tracking']
    check(pin is None or ops.account.pin(pin),'PUBLIC_ID_FORMAT')
    window = values['window']
    check(window is None or (type(window) is list and len(window)==2 and
          all(integer(t,1,2**40) for t in window) and window[0]<window[1]),'PERIOD')
    limit = values['limit']
    if limit is not None:
        month = limit['month']
        start,end = carry.key.month_window(month)
        amount = limit['remaining_nusd']
        check((amount is None or integer(amount,0,carry.key.CAP)) and digest(limit)==digest(dict(
              mode='ENFORCED',month=month,start=start,end=end,source=carry.key.SOURCES['key_limit'],
              basis='REMAINING' if amount is not None else 'LIMIT_ONLY',
              configured_nusd=carry.key.CAP,observed_nusd=amount,remaining_nusd=amount)),'KEY_HARD_LIMIT')


def draft(book,b,row,values,at,previous=None):
    validate(values)
    check(row['arithmetic']=='MATCH' and integer(at,row['end'],book.now()),'CSV_PAIR')
    return dict(schema='LUNA_REVIEW_1',policy=carry.PIN,binding=book.binding(b),
                csv=base_sources(row),previous=previous,at=at,values=values,
                fields={k:dict(source='PUBLIC_CONSOLE' if k=='tracking' else 'OPERATOR_OBSERVATION',
                       observed=at,scope='CURRENT_MONTH' if k in ('exclusive','limit') else 'EVENT_UTC',
                       fingerprint=digest(v),status=UNKNOWN if v in (None,UNKNOWN) else
                       ('MATCH' if v==row['key_digest'] else 'CONFLICT') if k=='tracking' else 'REPORTED')
                       for k,v in values.items()})


def latest(book,b,row):
    if not os.path.lexists(book.review):
        return None
    check('end' in row and row['arithmetic']=='MATCH','REVIEW_CHANGED')
    security.verify(book.review,directory=True,root=True)
    last = None
    paths = sorted(book.review.iterdir())
    check(paths,'REVIEW_INCOMPLETE')
    for n,path in enumerate(paths,1):
        check(path.name==f'review-{n:05}.json','REVIEW_WITHDRAWN_OR_INCOMPLETE')
        record = ops.read_record(path)
        check(digest(record)==digest(draft(book,b,row,record['values'],record['at'],digest(last) if last else None))
              and (not last or record['at']>=last['at']),'REVIEW_CHANGED')
        last = record
    return last


def save_review(book,b,row,values,now):
    prior = latest(book,b,row)
    if prior and prior['values']==values and now<prior['at']+carry.policy()['observation_seconds']:
        return prior
    record = draft(book,b,row,values,now,digest(prior) if prior else None)
    count = len(list(book.review.iterdir())) if prior else 0
    token = 'SAVE '+digest(record)[:16]
    preview = assess(book,row,record)
    check(book.io.ask('검토만 저장 · 정산·선택·승인 없음. '+preview['level']+' · '+preview['reason']+
          '\n'+canonical({k:v['status'] for k,v in record['fields'].items()}).decode()+
          '\n'+token)==token,'CANCELLED')
    check(book.local()==b and book.evidence()==row and not os.path.lexists(book.state)
          and latest(book,b,row)==prior and book.now()>=now,'EVIDENCE_CHANGED')
    if not prior:
        security.create_private(book.review)
    ops.save(book.review/f'review-{count+1:05}.json',record)
    check(latest(book,b,row)==record,'REVIEW_CHANGED')
    return record


def support(book):
    return book.files.get('support') if book.files is not None else os.getenv('AICHEM_LOCAL_REVIEW')


def assess(book,row,record):
    return _assess(book,row,record,carry.policy())


def _assess(book,row,record,policy):
    now = book.now()
    axes,pins = independent(book.event,row,support(book),now)
    values = record['values'] if record else observations()
    at = record['at'] if record else now
    until = at+policy['observation_seconds']
    window = values['window']
    linked = axes['key']=='SOURCE_REVIEWED'
    public = values['tracking']
    mismatch = public is not None and public!=row.get('key_digest')
    full = 'MISMATCH' if mismatch else 'MATCH' if public or linked else 'NOT_CHECKED'
    observed = bool(window and window[0]<=row['start'] and row['end']<=window[1]<=at
                    and values['unique']==values['filters']=='YES')
    independent_activity = axes['activity']=='SOURCE_REVIEWED'
    custody = linked or values['custody']=='YES'
    balance = carry.capacity(book.event,row,values['limit'],values['exclusive']=='YES',at,until)
    reason = None
    if row['evidence_status'] not in ('ARITHMETIC_MATCH_ONLY','MANUAL_REVIEW_CANDIDATE'):
        reason = row['missing_evidence'][0]
    elif mismatch or 'CONFLICT' in axes.values():
        reason = 'ID_CONFLICT' if mismatch else 'SOURCE_CONFLICT'
    elif full!='MATCH':
        reason = 'KEY_LINK'
    elif values['custody']=='NO' or not custody:
        reason = 'KEY_CUSTODY_UNCERTAIN'
    elif 'NO' in values.values():
        reason = 'OBSERVATION_CONFLICT'
    elif row['evidence_status']=='MANUAL_REVIEW_CANDIDATE':
        reason = 'SEPARATE_MANUAL_REVIEW'
    elif not observed:
        reason = 'ACTIVITY_SCOPE_REQUIRED'
    elif values['changes']!='YES' or not at<=now<until:
        reason = 'CURRENT_REVIEW_REQUIRED'
    elif axes['billing']!=UNKNOWN:
        reason = 'BILLING_REVIEW_REQUIRED'
    else:
        reason = balance['reason']
    level = 'CARRY_REVIEW_CANDIDATE'
    if reason:
        level = ('MANUAL_REVIEW_CANDIDATE' if reason=='SEPARATE_MANUAL_REVIEW' else
                 'ARITHMETIC_MATCH_ONLY' if reason=='KEY_LINK' else
                 'ID_MATCH_ONLY' if reason in ('KEY_CUSTODY_UNCERTAIN','ACTIVITY_SCOPE_REQUIRED',
                 'CURRENT_REVIEW_REQUIRED','CURRENT_NET_BALANCE_REQUIRED','REMAINING','PERIOD')
                 else 'REVIEW_REQUIRED')
    if now>=until:
        balance.update(internal_nusd=None,reason='EXPIRED')
    details = {}
    for name,status,origin,reason_code in (
            ('arithmetic',row['arithmetic'],'CSV_PAIR','CSV_PAIR'),
            ('public_id',full,'KEY_SOURCE' if linked else 'PUBLIC_CONSOLE','KEY_LINK'),
            ('custody','SOURCE_REVIEWED' if linked else values['custody'],'KEY_SOURCE' if linked else 'OPERATOR','KEY_CUSTODY_UNCERTAIN'),
            ('organization','YES' if observed else UNKNOWN,'OPERATOR','ACTIVITY_SCOPE_REQUIRED'),
            ('attribution',row['cost_attribution'],'B33','COST_SCOPE'),
            ('finality',axes['billing'],'BILLING_SOURCE','FINALITY'),
            ('limit',balance['configured_nusd'],'OPERATOR','KEY_HARD_LIMIT'),
            ('remaining',balance['observed_remaining'],'OPERATOR',balance['reason']),
            ('exception',level,'B34',reason)):
        details[name] = dict(value=status,source=origin,missing=reason_code if status in
                             (None,UNKNOWN,'NO','NOT_CHECKED','MISMATCH','INSUFFICIENT','CONFLICT') or
                             name in ('remaining','exception') else None)
    if linked and values['custody']=='NO':
        details['custody'].update(value='CONFLICT',missing='KEY_CUSTODY_UNCERTAIN')
    return dict(details=details,level=level,reason=reason or 'SEPARATE_DECISIONS_REQUIRED',full_id_match=full,
                custody=details['custody']['value'],
                activity='SOURCE_REVIEWED' if independent_activity else 'OPERATOR_OBSERVATION' if observed else UNKNOWN,
                independent=axes,source_pins=pins,finality=axes['billing'],capacity=balance,
                budget_A=carry._budget(book.event,now,'A',policy),
                budget_B=carry._budget(book.event,now,'B',policy),
                fields=record['fields'] if record else {},until=until if record else None,
                provisional_A='REVIEW_ONLY' if not reason else 'BLOCKED',provisional_B='LUNA_MODEL_LIMIT')


def eligible(book,b):
    row = book.evidence()
    record = latest(book,b,row)
    policy = carry.policy()
    assessment = _assess(book,row,record,policy)
    check(record and assessment['level']=='CARRY_REVIEW_CANDIDATE',assessment['reason'])
    amounts = carry._budget(book.event,book.now(),'A',policy)
    check(not b.blockers and not book.db.simulated and book.io.realm=='ISOLATED'
          and not os.path.lexists(book.db.root.parent/'state'/'s2-revoked')
          and amounts['reserve_nusd']<=assessment['capacity']['internal_nusd']
          and not amounts['excess_nusd'] and amounts['after_nusd']>=0,'CARRY_SCOPE')
    return dict(binding=book.binding(b),choice='A',policy=carry.PIN,policy_text=carry.TEXT,
                csv=base_sources(row),observed=row['reported_nusd'],held=amounts['held_nusd'],
                proof=digest([row,record,assessment]),balance=record['values']['limit'],
                until=assessment['until'],matrix=policy['options']['A']['matrix'])


def check_state(book):
    if not os.path.lexists(book.state):
        return 'UNCLAIMED'
    security.verify(book.state,directory=True,root=True)
    for name,status in [('adjustment-required','ADJUSTMENT_REQUIRED'),('s2-revoked','REVOKED'),
                        ('follow-up','FOLLOW_UP'),('s2-consumed','CONSUMED'),('s2-issue','ISSUED'),('choice','SELECTED'),
                        ('settlement','SETTLEMENT_PRESENT'),('carry','CARRY_CLAIMED')]:
        if os.path.lexists(book.state/name):
            return status
    return 'PARTIAL_CLAIM'


def report(book):
    b = book.local()
    row = book.evidence()
    state = check_state(book)
    record = latest(book,b,row)
    carry_claim = os.path.lexists(book.state/'carry')
    a = assess(book,row,record)
    reason = a['reason']
    if state!='UNCLAIMED' or b.blockers or book.db.read().steps:
        reason = state if state!='UNCLAIMED' else (b.blockers or ['ADDITIONAL_REQUESTS'])[0]
        a.update(provisional_A='BLOCKED',level='REVIEW_REQUIRED',reason=reason)
        a['details']['exception'].update(value=a['level'],missing=reason)
    check(book.local()==b and book.evidence()==row and latest(book,b,row)==record
          and state==check_state(book) and independent(book.event,row,support(book),book.now())==
          (a['independent'],a['source_pins']),'EVIDENCE_CHANGED')
    messages = dict(KEY_LINK='로컬 증빙 도구에서 전용 키의 공개 Tracking ID 전체 대조',
                    KEY_CUSTODY_UNCERTAIN='전용 키 교체·노출·보관 이력 확인 전 중단',
                    ACTIVITY_SCOPE_REQUIRED='조직 전체 활동의 기간과 가시성 확인',
                    CURRENT_NET_BALANCE_REQUIRED='현재 순가용액 근거가 없어 중단',
                    SEPARATE_DECISIONS_REQUIRED='잠정 심사 후보이며 운영 경로는 비활성',
                    SEPARATE_MANUAL_REVIEW='기존 별도 수동 정산 후보 검토')
    from . import s2
    t = s2.review(book.db)['totals']
    result = dict(original=row,review=a,claim=state,historical_unresolved=1,effective_unresolved=1,
                new_unresolved=t['unresolved'],new_exposure_nusd=t['exposure_nusd'],settled_nusd=0,exposure_nusd=book.event['reserved'],
                released_nusd=0,provisional_observed_nusd=row['reported_nusd'],evaluation_status='UNAVAILABLE',
                settlement_status='NOT_SETTLED' if state=='UNCLAIMED' or (
                    carry_claim and state in ('CARRY_CLAIMED','ISSUED','CONSUMED','REVOKED')) else 'REVIEW_REQUIRED',
                external_bill='NOT_VERIFIED',billing='NOT_VERIFIED',disposition='HOLD',new_real_api_calls=0,
                next_action=messages.get(reason,'검토 중단 · '+reason))

    if state=='ADJUSTMENT_REQUIRED':
        result['settlement_status'] = state
    if state=='FOLLOW_UP':
        try:
            final = book.final_view()
        except (Stop,OSError,KeyError,TypeError,InputError,ValueError):
            result.update(settlement_status='ADJUSTMENT_REQUIRED',next_action='추가 청구 또는 기록 불일치 검토')
        else:
            result.update(settled_nusd=final['replaced_nusd'],released_nusd=final['released_nusd'],
                          exposure_nusd=0,effective_unresolved=0,settlement_status='FOLLOW_UP_SETTLED',
                          next_action='기존 선택 소모 유지 · 재전송 불가')
    result['effective_unresolved'] += t['unresolved']
    result['combined_exposure_nusd'] = result['exposure_nusd']+t['exposure_nusd']
    return result
