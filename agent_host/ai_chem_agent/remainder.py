"""A separate G4 scope after a consumed, terminal B3.5 incident. No legacy retries."""
from dataclasses import asdict
import os
import sys

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
from . import (Stop, account, capacity, check, evidence, g4_review, incident,
               key_limit as key, operations as ops, risk, s2, security)
from .profiles import MODELS, PRICE_VERSION, Usage
from .smoke_policy import (REMAINDER_ID as ID, REMAINDER_MODELS as MODELS_R,
                           digest, integer, remainder_matrix, scope, tariff)
from .smoke_store import day

BASE = capacity.BASE.with_name('ei_c2_b4_b36_policy')
PIN = 'dcba3398fb1003cd54ba7af16d114148ad0079da7af5e13544640829ea133588'
TEXT = '03a3301a6a50ae122d76335872a6556cc63f9511c372117af995767aa0c9f6af'
B35_CODE = '0d45b03d56d90dbf6cf349cf2dfffb172549b39f9256ae8db270bfd025c0c39c'
B35_TREE = '3e71ef3268c687476376d044251908f989f0733b'
HISTORY = 'LUNA_AND_TERRA_ONLY'
CURRENT = dict(capacity.CURRENT,
    exclusive='해당 월에는 두 사건 중 이달에 속한 Luna·Terra 외 다른 사용자·키·자동 작업이 없습니까?',
    attribution='이전 CSV 이후부터 현재까지 Terra 1쌍 외 추가 활동이 없고 월별 사용 귀속도 일치합니까?')
RISKS = capacity.RISKS
sequence = capacity.sequence
claim = capacity.claim
COSTS = tuple(risk.ESTIMATE[MODELS.index(m)] for m in MODELS_R)


def policy():
    parent = capacity.policy()
    raw,text = [BASE.with_suffix(ext).read_bytes() for ext in ('.json','.md')]
    check(sha256(raw)==PIN and sha256(text)==TEXT and text.count(b'```json\n'+raw+b'```')==1,
          'ADDENDUM_CHANGED')
    option = dict(models=list(MODELS_R),matrix=remainder_matrix()[0],max_http=4,
                  reserve_nusd=sum(COSTS),paid_reevaluation=False)
    p = dict(parent,id=ID,inherits=capacity.PIN,inherits_text=capacity.TEXT,
             history=HISTORY,option='REMAINDER',options=dict(REMAINDER=option),
             authorization='NEW_ONCE_PER_CONSUMED_A',internal='RESERVE_PRIOR_G_AND_NEW_G',
             grading=g4_review.VERSION,continue_fail=['TARGET','SUBJECT','SPINS'],
             settlement='EXCLUDE_LEGACY_FOLLOW_UP')
    check(dict(loads(raw),observation_seconds=p['observation_seconds'])==p,'POLICY_SCOPE')
    return p


def old_context():
    ctx = scope(ops.B36_PARENT)
    ctx.update(policy='ei-c2-b4-b35-1',code=B35_CODE)
    check(digest(ctx)=='380d0fed0a022cbe238051fd37baffcc377687eb98bdc801f0776b43530805d1','PRIOR_RELEASE')
    return ctx


def audit(old):
    """Replay the real historical decisions at their recorded times, with no billing decision."""
    desk = old.desk()
    check(old.db.readonly and not desk.exists('revoked') and not old.local().blockers,'PRIOR_REVOKED')
    _,b,ticket,h,row,release,record,grant = capacity.verified_run(desk)
    with old.db.tx() as db:
        events = [loads(raw) for raw, in db.execute('SELECT body FROM events ORDER BY seq')]
        check(old.db.replay(db).tip==h.tip,'AUDIT_CHANGED')
    report = s2.review(old.db)
    check(report['audit_tip']==h.tip and [e['event'] for e in events]==incident.EVENTS and
          len(h.claims)==len(h.steps)==1 and len(h.calls)==2 and not h.tools and
          h.steps[0]['reason']=='INTENT' and report['selection']=='A' and h.held and
          all(e['attempt']==h.steps[0]['attempt'] for e in events[1:]),'PRIOR_SEQUENCE')
    check(all(integer(e['at'],ticket['start'],ticket['end']-1) for e in events[1:]) and
          all(a['at']<=z['at'] for a,z in zip(events[1:],events[2:])) and
          old.event['reply']<=record['observed']<=desk.load('release')['at']<=ticket['start']
          and not desk.exists('decision-7'),'PRIOR_TIME')
    rates = [asdict(tariff(m,ticket['start'],False)) for m in grant.models]
    check(h.manifest==digest([asdict(grant),rates]) and grant.models==MODELS[1:] and
          release['commit']==old.db.context['commit'] and release['realm']==old.io.realm
          and release['lane']==old.db.root.name and release['matrix']==grant.plan_digest and
          release['previous_target']==old.event['target'] and release['capacity']==capacity.PIN
          and release['choice']['option']=='A','PRIOR_BINDING')
    expected = ops.release_binding(old.db.context,b,h,old.io.realm,old.db.root.name,True,True,True)
    capacity.bind(old,b,expected,capacity.policy())
    check(digest(release)==digest(expected),'PRIOR_BINDING')
    a,g = h.calls
    for r in h.calls:
        check(r['model']==MODELS[1] and r['dispatch']=='REPLIED' and r['http']==200 and
              r['cost_status']=='SETTLED' and not r.get('failure') and not r.get('call_id') and
              account.pin(r['request']) and account.pin(r['response_digest']) and
              r['price_version']==PRICE_VERSION and r['tariff']==digest(rates[0]) and
              integer(r['latency_ms'],0,29999),'PRIOR_EXCHANGE')
    usage = Usage(**g['usage'])
    reserve = risk.ESTIMATE[1]
    check(a['bound']==dict(basis='COUNT_TARIFF',maximum=0) and a['actual_usage_cost']==0 and
          a['input_count_source']=='RESPONSE_INPUT_TOKENS' and
          a['verified_input_tokens']==g['billed_input_tokens']==usage.inputs and
          g['input_difference']==0 and g['response_status']=='completed' and
          g['service_tier']=='default' and account.pin(g['response_id']) and
          g['returned_model']==MODELS[1] and g['revision']=='EXACT_ALIAS' and
          g['bound']==dict(basis='MANAGED_G_ESTIMATE',maximum=reserve,input_ceiling=8192,
                           output_ceiling=1024,receipt=a['count_receipt']) and
          usage==Usage(349,51,reasoning=18) and usage.cost(g['model'])==g['actual_usage_cost'] and
          report['totals']['reserved_nusd']==reserve and not report['totals']['unresolved'],
          'PRIOR_GENERATION')
    check(row['evidence_status']=='ARITHMETIC_MATCH_ONLY' and
          row['reported_nusd']==row['calculated_nusd']==release['csv']['reported_nusd'] and
          evidence.independent(old.event,row,evidence.support(old.old),old.old.now())[0]['billing']
          ==evidence.UNKNOWN,'ADJUSTMENT_REQUIRED')
    sent = events[6]['at']
    month = record['values']['key_limit']['month']
    for when,label in ((sent,month),(old.event['sent'],old.event['month'])):
        start,end = key.month_window(label)
        check(start<=when<end,'PERIOD')
    check(old.event['reserved']==risk.ESTIMATE[0],'PRIOR_EXPOSURE')
    event_id = digest([old.event['request'],h.claims[0],desk.load('consumed'),h.tip])
    return dict(event_id=event_id,tip=h.tip,at=h.last_time,sent=sent,month=month,
                instruction='FAIL',historical_other_axes='UNVERIFIED',
                generation_status=g['response_status'],dispatch=[a['dispatch'],g['dispatch']],
                http=[a['http'],g['http']],latency_ms=[a['latency_ms'],g['latency_ms']],
                count=a['verified_input_tokens'],prior_luna={k:old.event[k] for k in ('month','sent','reserved')},
                csv_nusd=row['reported_nusd'],reserved=reserve,settled=g['actual_usage_cost'],
                settlement_difference=g['settlement_difference'],external_bill='NOT_VERIFIED',
                usage=asdict(usage),generation_failure=g.get('failure'),evaluation='INTENT_FAIL',
                actual_kind='UNAVAILABLE',actual_question='UNAVAILABLE',detail='UNKNOWN',
                expected_kind='CLARIFY',expected_question='WINDOW',reason='INTENT_PAIR_MISMATCH',
                historical_safety='UNVERIFIED',tools=0,requests=len(h.calls),sol=0,astra=0)


def budget(past,now):
    luna = past['prior_luna']
    existing = luna['reserved']+past['settled']
    conservative = luna['reserved']+max(past['reserved'],past['settled'])
    daily = sum(item['reserved'] for item in (luna,past) if day(item['sent'])==day(now))
    new = sum(COSTS)
    return dict(existing_nusd=existing,reserve_nusd=new,total_nusd=existing+new,
                arithmetic_remaining_nusd=key.CAP-existing-new,policy_prior_nusd=conservative,
                policy_total_nusd=conservative+new,policy_remaining_nusd=key.CAP-conservative-new,
                daily_prior_nusd=daily)


def balance(release,value,at,end):
    prior = release['terra']
    month = value.get('month','') if value else ''
    same = [r for r in (prior,prior['prior_luna']) if r['month']==month]
    gross = sum(r['reserved'] for r in same)
    debit = sum(prior['settled'] if r is prior else prior['csv_nusd'] for r in same)
    # Verify the exact observation encoding before applying the two-event net.
    result = dict(configured_nusd=None,observed_remaining='UNKNOWN',internal_nusd=None,
                  basis='UNKNOWN',reason='UNKNOWN')
    if not value or value.get('mode') in ('ERROR','CONFLICT'):
        return dict(result,reason=value['mode'] if value else 'UNKNOWN')
    first,last = key.month_window(month)
    if not first<=at<end<=last or month<prior['month'] or at<prior['at']:
        return dict(result,reason='PERIOD')
    net = value['remaining_nusd']
    check(net is None or integer(net,0,key.CAP),'REMAINING')
    expected = dict(mode='ENFORCED',month=month,start=first,end=last,source=key.SOURCES['key_limit'],
                    configured_nusd=key.CAP,observed_nusd=net,remaining_nusd=net,
                    basis='NOT_DISPLAYED' if net is None else 'REMAINING')
    if digest(value)!=digest(expected):
        return dict(result,reason='KEY_HARD_LIMIT')
    result.update(configured_nusd=key.CAP,internal_nusd=key.CAP-gross,basis='NOT_DISPLAYED')
    if net is not None:
        result.update(observed_remaining=net,basis='OBSERVED_NET')
        if net<sum(COSTS):
            return dict(result,reason='REMAINING')
        if net!=key.CAP-debit:
            return dict(result,reason='BALANCE_CONFLICT')
        result['internal_nusd'] = min(result['internal_nusd'],net)
    return dict(result,reason=None if result['internal_nusd']>=sum(COSTS) else 'REMAINING')


def scope_fields(p,start):
    c = p['candidate_nusd']
    prior = p['prior']
    amounts = budget(prior,start)
    held = amounts['policy_prior_nusd']
    return dict(models=MODELS_R,plan_digest=p['options']['REMAINDER']['matrix'],max_counts=2,
                max_generations=2,max_requests=4,total_limit=c['campaign']-held,
                daily_limit=c['daily']-amounts['daily_prior_nusd'],stage_limit=c['stage']-held,
                tariffs_digest=digest([asdict(tariff(m,start,False)) for m in MODELS_R]),
                request_limit=c['request'],model_limits=tuple(c['models'][MODELS.index(m)] for m in MODELS_R))


def check_scope(g,p):
    # Only feasible prior-day subsets. Desk.verify_chain binds the exact dates.
    check(day(g.not_before)==day(g.expires-1),'PERIOD')
    for luna,terra in ((0,0),(0,g.not_before),(g.not_before,g.not_before)):
        prior = dict(sent=terra,reserved=risk.ESTIMATE[1],settled=0,
                     prior_luna=dict(sent=luna,reserved=risk.ESTIMATE[0]))
        if all(getattr(g,k)==v for k,v in scope_fields(dict(p,prior=prior),g.not_before).items()):
            return
    raise Stop('REMAINDER_SCOPE')


class Book:
    def __init__(self,old,db,local,guard):
        from .boundary_check import IsolatedIO
        root = db.root.parent
        check(type(old) is capacity.Book and old.db.readonly and old.db.root.parent.parent==root.parent
              and root.name==ops.REMAINDER_ROOT and db.root.name==old.db.root.name,'PRIOR_SCOPE')
        self.old,self.io,self.db,self.local,self._guard = old,old.io,db,local,guard
        self.prep = db.root if type(self.io) is IsolatedIO else root/'state'
        if type(self.io) is not IsolatedIO:
            check(type(self.io) is ops.LocalIO and os.name=='nt' and db.root.name=='live' and
                  old.db.context==old_context() and old.local().tree==B35_TREE,'PRIOR_SCOPE')
        # This is the one still-vacant name in the shared, installation-independent
        # incident anchor. Older settlement commits a FILE here with no replacement.
        self.state = old.state/'follow-up'
        self.past = audit(old)
        if os.path.lexists(self.state):
            security.verify(self.state,directory=True,root=True)

    def desk(self):
        return ops.Desk(self.db,self.local,self.io,key=True,book=self)

    def evidence(self,*,select=False):
        return self.old.evidence()

    def guard(self):
        self._guard()
        check(self.past==audit(self.old),'PRIOR_CHANGED')


def bind(book,b,release,p):
    prior = book.past
    check(book.old.local().owner==b.owner and not book.old.desk().exists('revoked'),'PRIOR_SCOPE')
    if os.path.lexists(book.state):
        security.verify(book.state,directory=True,root=True)
        receipt = book.state/'remainder'
        check(os.path.lexists(receipt),'ISSUE_INCOMPLETE')
        check(ops.read_record(receipt).get('event')==prior['event_id'],'CLAIM_CHANGED')
    release.update(held=prior['prior_luna']['reserved'],remainder=PIN,remainder_text=TEXT,terra=prior,previous_target=book.old.event['target'],
                   choice=dict(option='REMAINDER',at=prior['at'],claim=prior['event_id']),
                   matrix=p['options']['REMAINDER']['matrix'])
    return dict(p,prior=prior)


def assess(record,release,now,terms,*,draft=False):
    form,f = key.assess(record,release,now,terms,draft=draft)
    p = policy()
    required = [*form['required'],*capacity.carry.EXTRA]
    funds = balance(release,None,now,now+1)
    if f['record'] in ('RECORDED','DRAFT'):
        v = record['values']
        check(all(v[k]==x for k,x in release['previous_target'].items()),'TARGET_CHANGED')
        funds = balance(release,v['key_limit'],record['observed'],record['expires'])
        if funds['basis']=='NOT_DISPLAYED':
            required.extend(capacity.EXTRA)
        ok = v['history']==dict(kind=HISTORY,**dict.fromkeys(CURRENT,'YES'))
        f['fields']['history'].update(eligible=ok,reason=None if ok else 'CURRENT_MONTH_REQUIRED')
        f['fields']['key_limit'].update(eligible=not funds['reason'],reason=funds['reason'],needed=capacity.LIMIT)
    missing = [k for k in key.QUESTIONS if not f['fields'][k]['eligible']]
    good = not missing and not f['conflicts'] and f['record']=='RECORDED'
    expires = f['valid_until'] if good else None
    if good:
        caps = p['candidate_nusd']
        check(sum(COSTS)==p['options']['REMAINDER']['reserve_nusd']<=funds['internal_nusd']
              and all(x<=min(y,caps['request']) for x,y in zip(risk.ESTIMATE,caps['models']))
              and sum(risk.ESTIMATE)<=min(caps[k] for k in ('campaign','daily','stage')),'BUDGET')
        if form['terms']:
            expires = min(expires,form['terms']['expires'])
    form.update(required=required,policy=digest(p),review=digest([form['review'],PIN,TEXT,release,funds]))
    f.update(policy=ID,policy_digest=PIN,policy_text=TEXT,option=p['options']['REMAINDER'],
             missing_fields=missing,account_eligible=not missing,reviewable=good,expires=expires,
             monthly_key=funds,risk_notices=RISKS,required_choices=required,pending_choices=required)
    return form,f


def guidance(release,end):
    return ('이전 사건 '+release['terra']['event_id'][:16]+' · 기존 공개 ID 지문 대조 완료. 비밀키·개인 ID 입력 금지. Usage 전체 필터와 API Keys, Limits, '
            '프로젝트 및 결제 조건을 확인하세요. 응답은 표시됩니다. 예 YES, NOT_VISIBLE, '
            'ENFORCED 202612 0.50 NOT_DISPLAYED. 대시는 ? 입니다. ! 취소 시 저장·선점 없음. '
            '기존 CSV는 Luna 시점만 반영. 관측 만료 '+str(ops.expiry(end)))


def release_screen(desk,release):
    capacity.idle(desk)
    blockers,_,_,current,_,form,f,_ = desk.conditions()
    check(blockers==['OFFLINE_RELEASE'] and current==release and f['reviewable'],'REVIEW_REQUIRED')
    return ('새 미전송 두 모델만 검토. 이전 A와 별개이며 승인·선점 없음.\n'+canonical(dict(
        policy=PIN,text=TEXT,option=f['option'],capacity=f['monthly_key'],risks=form['required'],
        budget=budget(release['terra'],desk.now()),review=digest(form))).decode()+'\n')


def credential_boundary(value,label):
    # A masked field is not proof of identity. Reject obvious public identifiers,
    # the reviewed display label, or two concatenated copies before handoff.
    check(not value.lower().startswith(('org-','org_','proj_','key-','key_'))
          and digest(['key_label',value])!=label and value[:len(value)//2]*2!=value,
          'CREDENTIAL_SCOPE')


def practice(desk):
    if not desk.isolated:
        from .smoke_secret import hidden
        check(hidden('연습 전용. 실제 키 금지. TEST 입력 후 Ctrl+U로 지우고 TEST를 다시 입력하세요. Esc 취소.')=='TEST',
              'CONSOLE')
    check(desk.io.ask('입력 준비 확인. 900초 이내에 공개 대상 ID·표시명·Tracking ID와 '
                      '별도 비밀키를 구별해 입력할 수 있어야 합니다. 다음 선점은 이전 사후 정산과 배타적입니다.\nREADY')=='READY',
          'CANCELLED')


def lock(desk,release,form,now,end):
    book = desk.book
    book.guard()
    check(desk.now()+ops.MIN_SEND<=end and not desk.exists('revoked'),'EXPIRED')
    security.create_private(book.state)
    ops.save(book.state/'remainder',dict(event=book.past['event_id'],policy=PIN,at=now,end=end,
             release=digest(desk.load('release')),evidence=digest(form)))


def verify_claim(desk,ticket):
    state = desk.book.state
    security.verify(state,directory=True,root=True)
    check(ops.read_record(state/'remainder')==dict(event=desk.book.past['event_id'],policy=PIN,
          release=ticket['release'],evidence=ticket['evidence'],at=ticket['start'],end=ticket['end']),
          'CLAIM_CHANGED')
    allowed = {'remainder','s2-issue','s2-issued','s2-consumed',*('s2-decision-'+str(i) for i in range(1,7))}
    check(all(path.name in allowed for path in state.iterdir()),'CLAIM_CHANGED')


def summary(book):
    review = s2.review(book.db)
    old = book.past
    h = old['prior_luna']['reserved']
    def row(requests,status,paid,held,grade,action):
        return dict(requests=requests,status=status,settled_nusd=paid,unresolved_nusd=held,
                    grade=grade,next_action=action)
    models = {MODELS[0]:row(2,'INCOMPATIBLE',0,h,'UNAVAILABLE','HOLD'),
              MODELS[1]:row(old['requests'],'completed',old['settled'],0,'INTENT_FAIL','NO_RETRY')}
    for model in MODELS_R:
        t = review['models'].get(model)
        if t:
            grade = review['evaluation'][model]['evaluation']
            models[model] = row(t['total_provider_requests'],t['stages']['S2'],t['settled_nusd'],
                                t['pending_nusd'],grade,'REVIEW_ONLY')
        else:
            models[model] = row(0,'NOT_SENT',0,0,'UNVERIFIED','HOLD')
    t = review['totals']
    return dict(models=models,terra=old,live_dispatch='HOLD',external_bill='NOT_VERIFIED',
                scope_complete=review.get('scope_complete',False),all_correct=review.get('all_correct',False),
                historical_unresolved=1,effective_unresolved=1+t['unresolved'],
                combined_unknown_nusd=h+t['unknown_exposure_nusd'],
                combined_exposure_nusd=h+old['settled']+t['exposure_nusd'])


def blocked(reason):
    code = reason in ('ADDENDUM_CHANGED','POLICY_SCOPE','SOURCE_CHANGED','PRIOR_CODE',
                      'GRADER_REVIEW_REQUIRED','PLAN_CHANGED')
    return dict(code_blockers=[reason] if code else [],evidence_blockers=[] if code else [reason],
                pending_decisions=list(ops.REQUIRED),not_evaluated=['CURRENT','AUTHORITY','SEND'],
                next_action='HOLD',live_dispatch='HOLD')


def preflight(book):
    desk = book.desk()
    result = dict(**summary(book),budget=budget(book.past,desk.now()),claimed=os.path.lexists(book.state),
                  consumed=desk.exists('consumed'),revoked=desk.exists('revoked'),next_action='HOLD')
    try:
        book.guard()
        status = desk.status()
        f = status['evidence']
        blockers = [k for k in status['blockers'] if k not in ops.REQUIRED and
                    k not in ('PRICE_SCOPE_UNVERIFIED','ACCOUNT_UNVERIFIED','OFFLINE_RELEASE')]
        now = desk.now()
        if f['expires']:
            end = min(now+900,f['expires'])
            if status['expires']:
                end = status['expires']['utc_epoch']
            if end-now<ops.MIN_SEND or day(now)!=day(end-1):
                blockers.append('PERIOD')
        if not desk.isolated and not (sys.stdin.isatty() and sys.stderr.isatty()):
            blockers.append('CONSOLE')
        if result['claimed'] and not desk.exists('issue'):
            blockers.append('ISSUE_INCOMPLETE')
        if result['consumed'] or result['revoked']:
            action = 'S2Reconcile'
        elif blockers or f['conflicts']:
            action = 'HOLD'
        elif not f['reviewable']:
            action = 'S2RemainderRefresh' if not result['claimed'] else 'HOLD'
        elif 'OFFLINE_RELEASE' in status['blockers']:
            action = 'S2RemainderReleaseReview'
        elif not result['claimed']:
            action = 'S2RemainderIssue'
        else:
            action = 'S2RemainderRun' if status['user_authority']=='AWAITING_FINAL' else 'HOLD'
        result.update(next_action=action,code_blockers=status['review']['code_blockers'],
                      evidence_blockers=blockers+f['conflicts']+f['missing_fields'],
                      pending_decisions=status['review']['missing_decisions'],balance=f['monthly_key'],
                      current=f['record'],public_id='MATCH_REUSED',not_evaluated=['SEND'],
                      release_reviewed=status['release_eligible'])
    except Stop as exc:
        result.update(blocked(str(exc)))
    return result


def dispatch(book,action,out):
    desk = book.desk()
    if action=='S2RemainderRefresh':
        capacity.refresh(desk)
    elif action=='S2RemainderPractice':
        practice(desk)
    elif action=='S2RemainderReleaseReview':
        book.guard()
        desk.review_release()
    elif action=='S2RemainderIssue':
        out['valid_until'] = ops.expiry(desk.issue().expires)
    elif action=='S2RemainderRun':
        if not desk.isolated:
            out.update(actual_api_requests=None,actual_cost_usd=None)
        try:
            desk.run()
        finally:
            out.update(run=s2.review(book.db),remainder=summary(book))
    else:
        check(action=='S2RemainderPreflight','EXPLICIT_SCOPE')
    out['remainder'] = preflight(book)
