"""Scoped successor of the key desk. No changes to the B3.1 observation contract."""
from dataclasses import asdict
import os

from ai_chem_input.config import loads
from ai_chem_input.provenance import sha256
from . import check, key_limit as key, personal, risk
from .profiles import MODELS
from .smoke_policy import RESUME_ID as ID, digest, integer, resume_matrix, _selection, s2_plan, tariff
from .smoke_store import day

BASE = risk.BASE.with_name('ei_c2_b4_b33_policy')
PIN = '8019f2dcf973f2d22af185fbdf2f1cc5193b44d4f4814e3ed372a89dd4a7a255'
TEXT = 'dc7af4ebb4d890b43528e86d83bbd8b0f5133d43dbce9345b4eabcd53c2df265'
RISKS = key.RISKS
HISTORY = 'RECONCILED_PAID_S2'
QUESTIONS = dict(key.QUESTIONS,
    history='기존 유료 Luna 한 건 정산 후 변경·추가 사용·미결 비용이 없을 때만 '+HISTORY,
    key_limit='현재 전용 키의 월 절대 한도 및 실제 순가용액을 확인 후 ENFORCED YYYYMM 0.50 REMAINING 잔여USD. '
              '설정액만 보이거나 집계 지연·키 변경·다른 활동이 있으면 중단')


def policy():
    parent = key.policy()
    raw,doc = (BASE.with_suffix(ext).read_bytes() for ext in ('.json','.md'))
    check(sha256(raw)==PIN and sha256(doc)==TEXT and doc.count(b'```json\n'+raw+b'```')==1,
          'ADDENDUM_CHANGED')
    p = loads(raw)
    check(p['id']==ID and p['inherits']==key.PIN and p['inherits_text']==key.TEXT
          and p['history']==HISTORY and p['active'] is False and p['risk_order']==list(RISKS)
          and all(p[k]==parent[k] for k in ('default','status','matrix','candidate_nusd','provider_bound',
                  'approval_seconds','minimum_send_seconds','configured_nusd')),'POLICY_SCOPE')
    plan = s2_plan()
    for choice,models in (('A',MODELS[1:]),('B',MODELS)):
        check(p['options'][choice]==dict(models=list(models),max_http=len(models)*2,
              reserve_nusd=sum(risk.ESTIMATE[-len(models):]),matrix=_selection(models,plan)[0],
              paid_reevaluation=choice=='B'),'RESUME_SCOPE')
    return dict(p,observation_seconds=parent['observation_seconds'])


def select(book):
    from .operations import save
    b = book.local()
    check(not b.blockers and not book.db.read().steps,'OFFLINE_RELEASE')
    entry = book.verify(b,lock=True)
    path = book.state/'choice'
    check(not os.path.lexists(path),'ALREADY_SELECTED')
    value = book.io.ask('정산 사건당 한 선택만 가능합니다. A는 미전송 Terra·Sol·Astra 6회, '
                        'B는 Luna 추가 유료 재평가 포함 8회. A 또는 B를 입력하세요.')
    check(value in ('A','B'),'SELECTION_REQUIRED')
    option = policy()['options'][value]
    choice = dict(option=value,scope=digest(option),settlement=digest(entry),policy=PIN)
    if value=='B':
        token = 'PAID LUNA AGAIN '+digest(choice)[:16]
        check(book.io.ask('최초 요청과 별개인 추가 유료 Luna 평가에 동의하는 경우에만 입력하세요.\n'
                          +token)==token,'REEVALUATION_DECLINED')
    check(book.local()==b and book.verify(b,lock=True)==entry,'EVIDENCE_CHANGED')
    save(path,dict(choice,reviewer=b.owner,at=book.now(),
                   decision='ADDITIONAL_PAID_LUNA' if value=='B' else 'UNSENT_ONLY'))


def bind(book,b,release,p):
    from .operations import read_record
    entry = book.verify(b,lock=True)
    check(not os.path.lexists(book.db.root.parent/'state'/'s2-revoked'),'REVOKED')
    choice = read_record(book.state/'choice')
    name = choice.get('option')
    check(name in ('A','B'),'SELECTION_REQUIRED')
    option = p['options'][name]
    at = choice.get('at')
    check(integer(at,entry['at'],book.now()) and choice==dict(option=name,scope=digest(option),
          settlement=digest(entry),policy=PIN,reviewer=b.owner,at=at,
          decision='ADDITIONAL_PAID_LUNA' if name=='B' else 'UNSENT_ONLY'),'SELECTION_CHANGED')
    release.update(resume=PIN,resume_text=TEXT,choice=choice,matrix=option['matrix'],
                   paid=entry['after']['settled_nusd'],previous_day=day(book.event['sent']),
                   previous_month=book.event['month'],previous_target=book.event['target'])
    return dict(p,selected=name,paid=release['paid'],previous_day=release['previous_day'])


def collect(desk,prior,release,now,window):
    # Reuse only identity fingerprints from the authenticated decision chain.
    questions = QUESTIONS
    if 'carry' in release:
        from .carry import HISTORY as hold
        questions = dict(QUESTIONS,history='과거 Luna 한 건 전액 보류 및 그 외 활동 없음 확인 시 '+hold)
    values = dict(release['previous_target'])
    if (prior and prior['observed']<=now<prior['expires'] and prior['release']==digest(release)
            and prior['price']==digest(personal.pricing(now))):
        values.update(prior['values'])
        now = prior['observed']
        change = desk.io.ask('기존 관측 유효기간 유지. KEEP 또는 변경된 필드명\n'+', '.join(QUESTIONS))
        if change!='KEEP':
            check(change.split() and set(change.split())<=set(QUESTIONS),'CANCELLED')
            for field in set(change.split()):
                del values[field]
    for k,text in questions.items():
        if values.get(k) is None:
            answer = desk.io.ask(f'[{k}] {text}\n{window} · 비밀키 금지 · 취소 !')
            check(answer and answer!='!','CANCELLED')
            values[k] = key.parse(k,answer,observed=now)
    if prior and prior['values']['organization_limit'] and not key.hidden(
            'organization_limit',prior['values']['organization_limit']):
        check(values['organization_limit']==prior['values']['organization_limit'],'LIMIT_OR_TARGET_CHANGED')
    return now,values


def balance(value,release,start,end,required):
    if not isinstance(value,dict) or value.get('basis')!='REMAINING':
        return 'CURRENT_NET_BALANCE_REQUIRED'
    month = value.get('month')
    first,last = key.month_window(month)
    if not first<=start<end<=last or month<release['previous_month']:
        return 'PERIOD'
    limit = key.CAP-(release['paid'] if month==release['previous_month'] else 0)
    amount = value.get('remaining_nusd')
    if not integer(amount,required,limit):
        return 'REMAINING'
    expected = dict(mode='ENFORCED',month=month,start=first,end=last,source=key.SOURCES['key_limit'],
                    basis='REMAINING',configured_nusd=key.CAP,observed_nusd=amount,remaining_nusd=amount)
    if digest(value)!=digest(expected):
        return 'KEY_HARD_LIMIT'
    return None


def assess(record,release,now,terms,*,draft=False):
    form,f = key.assess(record,release,now,terms,draft=draft)
    p = policy()
    option = p['options'][release['choice']['option']]
    fields = f['fields']
    current = f['record'] in ('DRAFT','RECORDED')
    if current:
        values = record['values']
        check(all(values[k]==release['previous_target'][k] for k in personal.TARGET),'TARGET_CHANGED')
        reasons = dict(history=None if values['history']==HISTORY else 'PAID_HISTORY_REQUIRED',
                       key_limit=balance(values['key_limit'],release,f['observed'],f['valid_until'],
                                         option['reserve_nusd']))
        for name,reason in reasons.items():
            fields[name].update(eligible=not reason,reason=reason,needed=QUESTIONS[name])
        f['monthly_key'] = values['key_limit'] if not reasons['key_limit'] else None
    missing = [k for k in QUESTIONS if not fields[k]['eligible']]
    ok = current and all(k in ('region','plan') for k in missing)
    ready = f['record']=='RECORDED' and not missing and not f['conflicts']
    expires = f['valid_until']
    if expires and form['terms']:
        expires = min(expires,form['terms']['expires'])
    form.update(policy=digest(p),review=digest([form['review'],PIN,TEXT,release['choice']]))
    f.update(policy=ID,policy_digest=PIN,policy_text=TEXT,option=option,paid=release['paid'],
             missing_fields=missing,account_eligible=ok,account=personal.ATTESTED if ok else personal.UNKNOWN,
             reviewable=ready,expires=expires if ready else None)
    return form,f


def limits(models,paid,same_day):
    b = policy()['candidate_nusd']
    check(integer(paid,1,risk.ESTIMATE[0]),'PRIOR_COST')
    return dict(total_limit=b['campaign']-paid,stage_limit=b['stage']-paid,
                daily_limit=b['daily']-(paid if same_day else 0),request_limit=b['request'],
                model_limits=tuple(b['models'][MODELS.index(m)]-(paid if m==MODELS[0] else 0) for m in models))


def scope_fields(p,start):
    option = p['options'][p['selected']]
    models = tuple(option['models'])
    return dict(models=models,plan_digest=option['matrix'],max_counts=len(models),
                max_generations=len(models),max_requests=option['max_http'],
                tariffs_digest=digest([asdict(tariff(m,start,False)) for m in models]),
                **limits(models,p['paid'],p['previous_day']==day(start)))
