"""One incident, one irreversible A choice. No monetary settlement on the exception path."""
import os
from pathlib import Path
from decimal import Decimal
import re

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
from . import (Stop, carry, check, evidence, key_limit as key, operations as ops,
               personal, reconciliation as csvs, risk, security)
from .smoke_policy import CAPACITY_ID as ID, KEY_LANES, digest, integer
from .smoke_store import day

BASE = carry.BASE.with_name('ei_c2_b4_b35_policy')
PIN = '88dde8f64f3e225003e219ae660532f0496703ecd955248ad4420a53edf493d2'
TEXT = '3c256d367e67b2f678f49cc0cc11e95ed12b2b40de615988632af7e3468e123a'
HISTORY = 'FULL_LUNA_CAPACITY'
EXTRA = dict(not_displayed='실제 순가용액 항목 미제공. 숫자 잔액과 크레딧은 확인되지 않았습니다.',
             estimate_error='내부 추정 여력은 외부 잔액보다 클 수 있어 요청 실패·초과 부담이 가능합니다.',
             external_delay='외부 집계·차단이 늦어져 표시와 실제 청구 시점이 다를 수 있습니다.')
RISKS = dict(carry.RISKS,**EXTRA)
scope_fields = carry.scope_fields
CURRENT = dict(
    custody='동일 전용 키와 프로젝트가 현재 유효하고 교체·노출·분실·변경 의심이 없습니까?',
    exclusive='월초 또는 이달 발급부터 현재까지 Luna 사건 외 사용, 다른 키·사용자·자동 작업이 없습니까?',
    activity='전체 필터와 활동을 확인했고 추가 지출·조정·대기·누락 징후나 조회 오류가 없습니까?')
LIMIT = ('월 강제 한도와 실제 잔액이 보이면 ENFORCED YYYYMM 설정USD REMAINING 잔액USD. '
         '잔액 항목 자체가 제공되지 않을 때만 ENFORCED YYYYMM 설정USD NOT_DISPLAYED. '
         '대시·단순 미확인 ? · 조회 실패 ERROR · 변경/상충 CONFLICT. 추정액 입력 금지.')


def policy():
    parent = carry.policy()
    raw,text = [BASE.with_suffix(e).read_bytes() for e in ('.json','.md')]
    check(sha256(raw)==PIN and sha256(text)==TEXT and text.count(b'```json\n'+raw+b'```')==1,
          'ADDENDUM_CHANGED')
    p = loads(raw)
    wanted = dict(parent,id=ID,inherits=carry.PIN,inherits_text=carry.TEXT,history=HISTORY,
                  risk_order=list(RISKS),authorization='SEPARATE_ONCE_PER_INCIDENT',
                  remaining=['OBSERVED_NET','NOT_DISPLAYED'],exclusive_month=True,
                  internal='MONTHLY_CAP_MINUS_SAME_MONTH_HOLD',expiry='EARLIEST_EVIDENCE_OR_APPROVAL')
    check(dict(p,observation_seconds=parent['observation_seconds'])==wanted,'POLICY_SCOPE')
    return wanted


def limit(text):
    if text=='?':
        return None
    if text in ('ERROR','CONFLICT'):
        return dict(mode=text)
    parts = text.split()
    if len(parts)==4 and parts[-1]=='NOT_DISPLAYED':
        check(parts[0]=='ENFORCED' and re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,9})?',parts[2]),'KEY_LIMIT_FORMAT')
        start,end = key.month_window(parts[1])
        return dict(mode='ENFORCED',month=parts[1],start=start,end=end,source=key.SOURCES['key_limit'],
                    configured_nusd=int(Decimal(parts[2])*10**9),basis='NOT_DISPLAYED',
                    observed_nusd=None,remaining_nusd=None)
    result = key.parse('key_limit',text)
    check(result['basis']=='REMAINING','BALANCE_BASIS')
    return result


def balance(release,value,at,end):
    event,row = release['prior'],release['csv']
    unknown = dict(observed_remaining='UNKNOWN',basis='UNKNOWN',internal_nusd=None)
    if not value or value.get('mode') in ('ERROR','CONFLICT'):
        return dict(unknown,reason=value['mode'] if value else 'UNKNOWN')
    net = value['remaining_nusd']
    check(net is None or integer(net,0,key.CAP),'REMAINING')
    start,last = key.month_window(value['month'])
    expected = dict(mode='ENFORCED',month=value['month'],start=start,end=last,
                    source=key.SOURCES['key_limit'],configured_nusd=key.CAP,
                    observed_nusd=net,remaining_nusd=net,basis='NOT_DISPLAYED' if net is None else 'REMAINING')
    if digest(expected)!=digest(value):
        return dict(unknown,reason='KEY_HARD_LIMIT')
    result = carry.capacity(event,row,value,True,at,end)
    if net is None and result['reason']=='CURRENT_NET_BALANCE_REQUIRED' and result['internal_nusd'] is not None:
        result.update(basis='NOT_DISPLAYED',reason=None)
    return result


def assess(record,release,now,terms,*,draft=False):
    form,f = key.assess(record,release,now,terms,draft=draft)
    p = policy()
    required = [*form['required'],*carry.EXTRA]
    funds = balance(release,None,now,now+1)
    if f['record'] in ('RECORDED','DRAFT'):
        v = record['values']
        check(all(v[k]==x for k,x in release['previous_target'].items()),'TARGET_CHANGED')
        funds = balance(release,v['key_limit'],record['observed'],record['expires'])
        if funds['basis']=='NOT_DISPLAYED':
            required.extend(EXTRA)
        history = v['history']
        ok = history==dict(kind=HISTORY,**dict.fromkeys(CURRENT,'YES'))
        f['fields']['history'].update(eligible=ok,reason=None if ok else 'CURRENT_MONTH_REQUIRED')
        f['fields']['key_limit'].update(eligible=not funds['reason'],reason=funds['reason'],needed=LIMIT)
    missing = [k for k in key.QUESTIONS if not f['fields'][k]['eligible']]
    good = not missing and not f['conflicts'] and f['record']=='RECORDED'
    expires = f['valid_until'] if good else None
    if good:
        caps = p['candidate_nusd']
        costs = risk.ESTIMATE[1:]
        check(sum(costs)==p['options']['A']['reserve_nusd']<=funds['internal_nusd'] and
              all(x<=min(y,caps['request']) for x,y in zip(risk.ESTIMATE,caps['models'])) and
              sum(risk.ESTIMATE)<=min(caps[k] for k in ('campaign','daily','stage')),'BUDGET')
        if form['terms']:
            expires = min(expires,form['terms']['expires'])
    form.update(required=required,policy=digest(p),review=digest([form['review'],PIN,TEXT,release,funds]))
    f.update(policy=ID,policy_digest=PIN,policy_text=TEXT,held=release['held'],option=p['options']['A'],
             missing_fields=missing,account_eligible=not missing,reviewable=good,expires=expires,
             monthly_key=funds,risk_notices=RISKS,required_choices=required,pending_choices=required)
    return form,f


def pair(folder,pins,usage=None,cost=None,selection=None):
    """Only one directory level. Explicit input never falls back on mismatch."""
    names = ('usage','cost')
    if usage or cost:
        paths = csvs.discover(folder,usage,cost)
        check(all(sha256(csvs.read(path))==pins[k] for k,path in zip(names,paths)),'CSV_CHANGED')
        return paths
    check(folder.is_dir(),'CSV_PAIR')
    csvs.local(folder)
    matches = {k:[] for k in names}
    for path in folder.iterdir():
        if path.suffix.lower()!='.csv' or not path.is_file():
            continue
        if not 0<path.stat().st_size<=csvs.MAX_BYTES:
            continue
        pin = sha256(csvs.read(path))
        for k in names:
            if pin==pins[k]:
                matches[k].append(path)
    check(all(matches.values()),'CSV_PAIR')
    result = []
    for k,paths in matches.items():
        if len(paths)>1:
            check(selection is not None,'MULTIPLE_EXPORTS')
            paths = [p for p in paths if digest(str(p))==selection.get(k)]
        check(len(paths)==1,'MULTIPLE_EXPORTS')
        result.append(paths[0])
    return tuple(result)


class Book:
    def __init__(self,old,db,local,previous,guard):
        from .boundary_check import IsolatedIO
        root = db.root.parent
        self.io,self.old,self.db,self.local = old.io,old,db,local
        check(type(old) is carry.Case and root.name==ops.CAPACITY_ROOT and
              old.db.root.parent.parent==root.parent and not db.simulated and
              old.db.root.name==db.root.name,'PRIOR_SCOPE')
        if type(self.io) is IsolatedIO:
            check(db.root.name in KEY_LANES,'OFFLINE_ONLY')
            self.prep = db.root
        else:
            check(type(self.io) is ops.LocalIO and os.name=='nt' and db.root.name=='live'
                  and old.db.root.parent.name==ops.CARRY_ROOT and root.parent==Path(os.environ['LOCALAPPDATA'])
                  and old.db.context['commit']==ops.B35_PARENT,'PRIOR_SCOPE')
            self.prep = root/'state'
        self.event,self.state,self.previous,self.guard = old.event,old.state,previous,guard
        self.paths = None

    def desk(self):
        return ops.Desk(self.db,self.local,self.io,key=True,book=self)

    def evidence(self,*,select=False):
        old = self.old
        check(old.review.is_dir(),'B34_REVIEW_REQUIRED')
        security.verify(old.review,directory=True,root=True)
        check(os.path.lexists(old.review/'review-00001.json'),'REVIEW_INCOMPLETE')
        pins = ops.read_record(old.review/'review-00001.json')['csv']
        files = old.files if old.files is not None else dict(
            folder=Path(os.getenv('AICHEM_EXPORT_DIR') or Path.home()/'Downloads'),
            usage=os.getenv('AICHEM_USAGE_CSV'),cost=os.getenv('AICHEM_COST_CSV'))
        folder = files['folder']
        if self.paths is None:
            location = self.prep/'csv-selection'
            chosen = ops.read_record(location) if os.path.lexists(location) else None
            try:
                paths = pair(folder,pins,files.get('usage'),files.get('cost'),chosen)
            except Stop as exc:
                if str(exc)!='MULTIPLE_EXPORTS' or not select or chosen:
                    raise
                selection = {}
                for k in ('usage','cost'):
                    value = self.io.ask('[csv_'+k+'] 동일 지문 후보가 여러 개입니다. 해당 폴더의 파일 이름만 입력 · ! 취소')
                    check(value and value!='!' and Path(value).name==value,'CANCELLED')
                    selection[k] = digest(str(folder/value))
                paths = pair(folder,pins,selection=selection)
                check(self.io.ask('선택 지문만 저장하려면 입력\nSELECT')=='SELECT','CANCELLED')
                ops.save(location,selection)
            self.paths = paths
        row = csvs.inspect(self.event,folder,old.now(),*self.paths,support=evidence.support(old))
        check(row['arithmetic']=='MATCH' and evidence.base_sources(row)==pins,'CSV_CHANGED')
        return row

    def origin(self,b,*,historical=False):
        old = self.old
        prior = old.local()
        check(not prior.blockers and prior.owner==b.owner and not old.db.read().steps,'PRIOR_SCOPE')
        check(not any(os.path.lexists(old.db.root.parent/'state'/n) for n in
                      ('s2-revoked','s2-issue','s2-consumed')),'PRIOR_REVOKED')
        row = self.evidence()
        latest = evidence.latest(old,prior,row)
        a = evidence.assess(old,row,latest)
        values = latest['values']
        window = values['window']
        check(a['full_id_match']=='MATCH' and values['tracking']==row['key_digest'],'KEY_LINK')
        check(window and window[0]<=row['start'] and row['end']<=window[1]<=latest['at']
              and all(values[k]=='YES' for k in ('custody','unique','filters','changes')),'ACTIVITY_SCOPE_REQUIRED')
        for path in old.review.iterdir():
            prior_values = ops.read_record(path)['values']
            check('NO' not in prior_values.values() and prior_values['tracking'] in (None,row['key_digest']),
                  'OBSERVATION_CONFLICT')
            v = prior_values['limit']
            if v and v['remaining_nusd'] is not None:
                check(v['remaining_nusd']==key.CAP-(row['reported_nusd'] if v['month']==self.event['month'] else 0),
                      'BALANCE_CONFLICT')
        check('CONFLICT' not in a['independent'].values(),'SOURCE_CONFLICT')
        if not historical:
            check(a['independent']['billing']==evidence.UNKNOWN,'BILLING_REVIEW_REQUIRED')
            check(row['evidence_status']=='ARITHMETIC_MATCH_ONLY' and
                  a['reason'] in ('CURRENT_REVIEW_REQUIRED','CURRENT_NET_BALANCE_REQUIRED',
                                  'PERIOD','SEPARATE_DECISIONS_REQUIRED'),'SEPARATE_REVIEW')
        return latest,row


def bind(book,b,release,p):
    latest,row = book.origin(b)
    event = book.event
    check(event['reserved']==risk.ESTIMATE[0] and set(event['target'])==set(personal.TARGET),'PRIOR_EXPOSURE')
    release.update(capacity=PIN,capacity_text=TEXT,choice=dict(option='A',at=latest['at'],claim=digest(latest)),
                   previous=book.previous,held=event['reserved'],matrix=p['options']['A']['matrix'],
                   previous_target=event['target'],previous_day=day(event['sent']),
                   prior={k:event[k] for k in ('month','sent','reserved')},
                   csv=dict(reported_nusd=row['reported_nusd'],sources=evidence.independent(event,row,evidence.support(book.old),book.old.now())[1]))
    return dict(p,held=release['held'],previous_day=release['previous_day'])


def sequence(desk,count,release):
    """An earlier shortfall, changed target or conflict cannot be hidden by a blank field."""
    for i in range(1,count+1):
        record = desk.load('observation-'+str(i))['record']
        check(record and record['release']==digest(release),'OBSERVATION_CHANGED')
        v = record['values']
        check(all(v[k]==x for k,x in release['previous_target'].items()),'TARGET_CHANGED')
        if i==count:
            continue
        check('NO' not in v['history'].values(),'OBSERVATION_CONFLICT')
        k = v['key_limit']
        if k:
            reason = desk.choice_policy.balance(release,k,record['observed'],record['expires'])['reason']
            check(reason in (None,'ERROR','PERIOD'),'BALANCE_CONFLICT')
        for field in ('organization_limit','project_limit'):
            if v[field]:
                check(not key.reason(field,v,record['observed'],record['expires']),'LIMIT_CONFLICT')


def idle(desk):
    check(not os.path.lexists(desk.book.state),'CLAIMED')
    check(not desk.db.read().steps and not desk.exists('revoked'),'REVOKED')


def refresh(desk):
    idle(desk)
    module = desk.choice_policy
    desk.book.evidence(select=True)
    b,_,release,p,now = desk.context()
    count,previous,record = personal.current(desk)
    sequence(desk,count,release)
    valid = record and record['expires']>now and record['price']==digest(personal.pricing(now))
    values = dict(record['values']) if valid else dict(release['previous_target'])
    at = record['observed'] if valid else now
    end = record['expires'] if valid else at+p['observation_seconds']
    if record:
        prior = record['values']
        check('NO' not in prior['history'].values(),'OBSERVATION_CONFLICT')
        check(module.balance(release,prior['key_limit'],record['observed'],record['expires'])['reason']
              in ('UNKNOWN','ERROR','PERIOD',None),'BALANCE_CONFLICT')
        for k in ('organization_limit','project_limit'):
            if prior[k]:
                check(not key.reason(k,prior,record['observed'],record['expires']),'LIMIT_CONFLICT')
    if not valid and not desk.remainder:
        latest = desk.book.origin(b)[0]
        if (latest['at']<=now<latest['at']+p['observation_seconds'] and
                latest['values']['exclusive']=='YES' and latest['values']['limit'] and
                latest['values']['limit']['remaining_nusd'] is not None):
            values['key_limit'] = latest['values']['limit']
            end = min(end,latest['at']+p['observation_seconds'])
    text = ('전체 공개 ID·사건 대조 계승. 과거 대조 시각 '+str(release['choice']['at'])+
            ' · 과거 전액 보류 '+str(release['held'])+' nUSD · A 예약 '+str(sum(risk.ESTIMATE[1:]))+
            ' · 현재 관측 종료 '+str(ops.expiry(end))+' · ? 미확인, ! 취소')
    if desk.remainder:
        text = module.guidance(release,end)
    if not desk.isolated:
        import sys
        print(text,file=sys.stderr,flush=True)
    def ask(k,label):
        answer = desk.io.ask('['+k+'] '+label+' · ? 미확인, ! 취소')
        check(answer and answer!='!','CANCELLED')
        return answer
    hist = dict(values.get('history') or dict(kind=module.HISTORY))
    for k,label in module.CURRENT.items():
        if hist.get(k) in (None,'?'):
            hist[k] = ask(k,label+' YES / NO')
            check(hist[k] in ('YES','NO','?'),'OBSERVATION')
    values['history'] = hist
    for k,label in key.QUESTIONS.items():
        if k=='key_limit':
            if not values.get(k) or values[k]['mode']=='ERROR':
                values[k] = limit(ask(k,LIMIT))
        elif values.get(k) is None:
            values[k] = key.parse(k,ask(k,label),observed=now)
    for k in personal.LIMITS:
        if values[k] and values[k].get('end') and values[k]['end']>now:
            end = min(end,values[k]['end'])
    updated = dict(values=values,observed=at,expires=end,price=digest(personal.pricing(now)),release=digest(release))
    if updated==record:
        return
    if record and prior['key_limit'] and prior['key_limit'].get('remaining_nusd') is not None:
        current = values['key_limit']
        check(current and (current.get('remaining_nusd') is not None or
              current.get('month','')>prior['key_limit']['month']),'BALANCE_CONFLICT')
    _,facts = module.assess(updated,release,desk.now(),desk.terms(),draft=True)
    preview = dict(current={k:v for k,v in values.items() if k not in personal.TARGET},
                   funds=facts['monthly_key'],missing=facts['missing_fields'],expires=ops.expiry(end))
    token = 'SAVE '+digest(updated)[:16]
    check(desk.io.ask('관측만 저장 · 승인·선점 없음\n'+canonical(preview).decode()+'\n'+token)==token,'CANCELLED')
    idle(desk)
    check(desk.context()[2]==release and personal.current(desk)==(count,previous,record) and
          desk.now()<end and not b.blockers,'EVIDENCE_CHANGED')
    if desk.remainder:
        desk.book.guard()
    ops.save(desk.path('observation-'+str(count+1)),dict(previous=previous,record=updated,at=desk.now()))


def release_screen(desk,release):
    idle(desk)
    blockers,_,_,current,_,form,f,_ = desk.conditions()
    check(blockers==['OFFLINE_RELEASE'] and current==release and f['reviewable'],'REVIEW_REQUIRED')
    return ('B3.4는 격리 전용. B3.5 A 검토만 진행하며 정산·선점·승인이 아닙니다.\n'+
            canonical(dict(contract=release['contract'],policy=PIN,text=TEXT,observation=digest(form),
                           option=f['option'],hold=f['held'],capacity=f['monthly_key'],
                           risks=f['required_choices'])).decode()+'\n')


def claim(desk,b,release,form):
    idle(desk)
    if desk.remainder:
        desk.choice_policy.practice(desk)
    token = 'LOCK A '+digest([release,form])[:16]
    if desk.remainder:
        token = 'LOCK REMAINDER '+digest([release,form])[:16]
        check(desk.io.ask('이전 A 재발급 아님. Sol·Astra만 별도 선점, 이후 취소·오류도 재발급 불가.\n'+token)==token,'CANCELLED')
    else:
        check(desk.io.ask('이 사건에서 잠정 A만 선택합니다. 이후 B는 영구 불가합니다. 취소·만료·오류·중단도 '
                      '실행권을 소진합니다. 재발급 불가.\n'+token)==token,'CANCELLED')
    desk.book.guard()
    current,h,bound,p,actual,facts,now = desk._required()
    end = min(now+p['approval_seconds'],facts['expires'])
    check(b==current and release==bound and form==actual and not h.steps,'EVIDENCE_CHANGED')
    check(day(now)==day(end-1) and end-now>=ops.MIN_SEND,'PERIOD')
    idle(desk)
    if desk.remainder:
        desk.choice_policy.lock(desk,release,form,now,end)
        return now,end
    security.create_private(desk.book.state)
    ops.save(desk.book.state/'capacity',dict(policy=PIN,option='A',release=digest(desk.load('release')),
             evidence=digest(form),at=now,end=end))
    return now,end


def verify_claim(desk,ticket,*,historical=False):
    state = desk.book.state
    security.verify(state,directory=True,root=True)
    check(ops.read_record(state/'capacity')==dict(policy=PIN,option='A',release=ticket['release'],
          evidence=ticket['evidence'],at=ticket['start'],end=ticket['end']),'CLAIM_CHANGED')
    allowed = {'capacity','s2-issue','s2-issued','s2-consumed',*('s2-decision-'+str(i) for i in range(1,7))}
    if historical:
        allowed.add('follow-up')
    check(all(path.name in allowed for path in state.iterdir()),'CLAIM_CHANGED')


def history(book):
    from . import s2
    audit = s2.review(book.db)
    totals = audit['totals']
    h = book.event['reserved']
    return dict(historical_unresolved=1,effective_unresolved=1+totals['unresolved'],
                prior_exposure_nusd=h,settled_nusd=0,released_nusd=0,external_bill='NOT_VERIFIED',
                evaluation_status='UNAVAILABLE',new_unresolved=totals['unresolved'],new_totals=totals,
                combined_unknown_nusd=h+totals['unknown_exposure_nusd'],
                stage_remaining_nusd=key.CAP-h-totals['exposure_nusd'],
                adjustment_required=bool(totals['unresolved'] or audit.get('incident')=='OVER_LIMIT'))


def blocked(reason):
    code = reason in ('ADDENDUM_CHANGED','POLICY_SCOPE','SOURCE_CHANGED','PRIOR_CODE','RESUME_SCOPE')
    return dict(code_blockers=[reason] if code else [],evidence_blockers=[] if code else [reason],
                pending_decisions=list(ops.REQUIRED),
                not_evaluated=dict(current=reason,authority=reason,send=reason),live_dispatch='HOLD',
                next_action='CSV 두 파일 경로를 확인하고 S2CarryPreflight' if reason in
                ('CSV_PAIR','MULTIPLE_EXPORTS') else '근거 확인 후 S2CarryPreflight')


def preflight(desk):
    book = desk.book
    try:
        exposure = report(book)
    except (Stop,OSError,ValueError,KeyError,TypeError):
        exposure = dict(history(book),adjustment_required=True,settlement_status='REVIEW_REQUIRED')
    claimed = os.path.lexists(book.state)
    result = dict(exposure=exposure,claimed=claimed,consumed=desk.exists('consumed'),
                  revoked=desk.exists('revoked'),budget=carry.budget(book.event,desk.now()),
                  implementation='CONNECTED',live_dispatch='HOLD')
    try:
        status = desk.status()
        original,observed = book.origin(desk.local())
        past = evidence.assess(book.old,observed,original)
        result.update(prior_reason=past['reason'],independent=past['independent'],prior_limit=past['capacity'],
                      custody=past['custody'],prior_activity=past['activity'],finality=past['finality'])
        f = status['evidence']
        blockers = [k for k in status['blockers'] if k not in ops.REQUIRED and
                    k not in ('PRICE_SCOPE_UNVERIFIED','ACCOUNT_UNVERIFIED')]
        if claimed and not desk.exists('issue'):
            blockers.append('CLAIMED')
        blockers += [k+':'+f['fields'][k]['reason'] for k in f['missing_fields'] if k not in personal.TARGET]
        if f['reviewable'] and f['expires']-desk.now()<ops.MIN_SEND:
            blockers.append('EXPIRED')
        if f['reviewable'] and day(desk.now())!=day(min(desk.now()+900,f['expires'])-1):
            blockers.append('PERIOD')
        blockers += f['conflicts']
        if not desk.isolated:
            import sys
            if not sys.stdin.isatty() or not sys.stderr.isatty():
                blockers.append('CONSOLE')
        if status['expires'] and status['expires']['utc_epoch']-desk.now()<ops.MIN_SEND:
            blockers.append('EXPIRED')
        if claimed or result['revoked']:
            action = 'S2CarryRun' if status['user_authority']=='AWAITING_FINAL' and not blockers else 'S2Reconcile'
        elif 'PERIOD' in blockers or 'EXPIRED' in blockers or 'CONSOLE' in blockers:
            action = '현재 기간과 콘솔 확인 후 S2CarryPreflight'
        elif not f['reviewable']:
            action = 'S2CarryRefresh'
        elif 'OFFLINE_RELEASE' in blockers:
            action = 'S2CarryReleaseReview'
        else:
            action = 'S2CarryIssue'
        release = desk.context()[2]
        result.update(public_id='MATCH_REUSED',current=f['record'],expires=f['valid_until'],
                      observed=f['observed'],arithmetic='MATCH',reported_nusd=release['csv']['reported_nusd'],
                      prior_until=release['choice']['at']+policy()['observation_seconds'],
                      balance=f['monthly_key'],prior_at=release['choice']['at'],
                      candidate='INTERNAL_CAPACITY_REVIEW_CANDIDATE' if f['reviewable'] and
                      f['monthly_key']['basis']=='NOT_DISPLAYED' else 'OBSERVED_NET' if f['reviewable'] else 'HOLD',
                      code_blockers=status['review']['code_blockers'],evidence_blockers=blockers,
                      pending_decisions=status['review']['missing_decisions'],next_action=action,
                      not_evaluated=dict(send='별도 최종 확인 및 전송 직전 재검사'))
    except Stop as exc:
        result.update(blocked(str(exc)))
        if claimed:
            result['next_action'] = 'S2Reconcile'
        if str(exc)=='MULTIPLE_EXPORTS' and not claimed:
            result['next_action'] = 'S2CarryRefresh'
    except (OSError,ValueError,TypeError,KeyError):
        result.update(blocked('LOCAL_EVIDENCE_FORMAT_OR_ACCESS'))
    if exposure.get('settlement_status')=='MANUALLY_REVIEWED':
        result.update(next_action='S2Reconcile',pending_decisions=[],evidence_blockers=['RUN_CONSUMED'])
    return result


def dispatch(book,action,out):
    desk = book.desk()
    if action=='S2CarryRefresh':
        refresh(desk)
    elif action=='S2CarryReleaseReview':
        desk.review_release()
    elif action=='S2CarryIssue':
        out['valid_until'] = ops.expiry(desk.issue().expires)
    elif action=='S2CarryRun':
        if not desk.isolated:
            out.update(actual_api_requests=None,actual_cost_usd=None)
        try:
            desk.run()
        finally:
            from . import s2
            out['run'] = s2.review(book.db)
    elif action=='S2CarryRevoke':
        desk.revoke()
    elif action=='S2CarrySettle':
        out['follow_up'] = settle(desk)
    else:
        check(action=='S2CarryPreflight','EXPLICIT_SCOPE')
    out['capacity'] = preflight(desk)


def verified_run(desk):
    """Verify the six historical decisions at decision time; never mint a grant."""
    from . import s2
    book = desk.book
    b = desk.local()
    ticket = desk.load('issue')
    verify_claim(desk,ticket,historical=True)
    h = book.db.read()
    check(h.steps and h.last_time<=desk.now() and h.plan['policy_id']==ID and
          (h.steps[-1]['status']=='STOP' or (len(h.steps)==3 and h.steps[-1]['status']=='PASS')),
          'RUN_NOT_TERMINAL')
    latest,row = book.origin(b,historical=True)
    release = desk.load('release')['binding']
    check(release['choice']['claim']==digest(latest) and release['previous']==book.previous and
          release['installation']==b.installation and release['operator']==b.owner and
          release['receipts']==b.receipts and release['tree']==b.tree and release['scope']==digest(book.db.context)
          and release['journal']==h.installation and release['initial']==h.sentinel and
          all(row['sources'].get(k)==v for k,v in release['csv']['sources'].items()),'CLAIM_CHANGED')
    count,revision,record = personal.current(desk)
    sequence(desk,count,release)
    check(revision==desk.load('release')['observation'],'OBSERVATION_CHANGED')
    at = desk.load('decision-6')['at']
    form,f = assess(record,release,at,desk.terms())
    form['revision'] = revision
    check(f['reviewable'] and at<=h.steps[0]['started'],'DECISION_TIME')
    p = dict(policy(),held=book.event['reserved'],previous_day=day(book.event['sent']))
    _,fingerprint = ops.verify_chain(desk,ticket,form,f,p,6,at)
    plan = ops.managed_plan(book.db.context,b,h,ticket,p,book.db.root.name,fingerprint,at)
    grant = ops.ManagedGrant(approval_id=ticket['id'],**plan)
    check(desk.load('issued')==dict(run=grant.fingerprint),'ISSUE_INCOMPLETE')
    check(digest(plan)==digest(h.plan) and desk.load('consumed')==dict(run=grant.fingerprint)
          and all(c['approval']==grant.fingerprint for c in h.claims),'CLAIM_CHANGED')
    return book,b,ticket,h,row,release,record,grant


def terminal(desk):
    from . import s2
    book,b,ticket,h,row,release,_,_ = verified_run(desk)
    check(row['evidence_status']=='MANUAL_REVIEW_CANDIDATE' and not row['missing_evidence'],
          'FINALITY_REQUIRED')
    book.old.decision(row,book.old.local(),desk.now())
    held = book.event['reserved']
    paid = row['reported_nusd']
    check(paid==release['csv']['reported_nusd']<=held,'ADJUSTMENT_REQUIRED')
    return dict(previous=digest(ticket),tip=h.tip,reviewer=b.owner,proof=digest(row),
                retained_new=s2.review(book.db)['totals'],held_before=held,held_after=0,
                settled_nusd=paid,released_nusd=held-paid,disposition='HOLD',evaluation='UNAVAILABLE')


def settle(desk):
    path = desk.book.state/'follow-up'
    check(not os.path.lexists(path),'ALREADY_SETTLED')
    row = terminal(desk)
    token = 'FINAL '+digest(row)[:16]
    check(desk.io.ask('독립 확정 근거와 대조. 과거 Luna 보류만 원가 '+str(row['settled_nusd'])+
                      ' nUSD로 대체. 신규 비용 유지, 실행권 없음.\n'+token)==token,'CANCELLED')
    desk.book.guard()
    check(row==terminal(desk),'ADJUSTMENT_REQUIRED')
    ops.save(path,dict(row,at=desk.now()))
    return report(desk.book)


def report(book):
    result = history(book)
    result.update(disposition='HOLD',settlement_status='NOT_SETTLED')
    path = book.state/'follow-up'
    if os.path.lexists(path):
        final = ops.read_record(path)
        expected = terminal(book.desk())
        check(integer(final['at'],book.db.read().last_time,book.old.now())
              and final==dict(expected,at=final['at']),'ADJUSTMENT_REQUIRED')
        result.update(effective_unresolved=result['new_unresolved'],prior_exposure_nusd=0,
                      settled_nusd=final['settled_nusd'],released_nusd=final['released_nusd'],
                      stage_remaining_nusd=result['stage_remaining_nusd']+final['released_nusd'],
                      combined_unknown_nusd=result['new_totals']['unknown_exposure_nusd'],
                      settlement_status='MANUALLY_REVIEWED')
    return result
