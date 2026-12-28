"""Opt-in S2 G4 key scope. Operator observations never become provider evidence."""
from datetime import datetime, timezone
from decimal import Decimal
import re

from ai_chem_input.config import loads
from ai_chem_input.provenance import canonical, sha256
from . import check, personal, residual, risk
from .profiles import MODELS
from .smoke_policy import digest, integer

BASE = risk.BASE.with_name('ei_c2_b4_b31_policy')
PIN = '97e84e94b6ff76722d114fbb9de36c21316328090aa4749cc87b658e77c85bd0'
TEXT = '7eb1897e2185dc1f4d2e1ef4af9bc4cbdef5e0d07f8a55233a4ab3d17a1db65d'
ID = 'EI-7.2-S2-G4-key-v1'
CAP = 500000000
HIDDEN = 'NOT_VISIBLE'
SOURCES = dict(organization_limit='ORGANIZATION_LIMITS',project_limit='PROJECT_LIMITS',
               key_limit='API_KEYS_AND_USAGE')
SCOPE = 'SINGLE_ACTIVE_DEDICATED_KEY'
ACCESS = 'FOUR_RESTRICTED_RESPONSES_WRITE'
RISKS = {
    **residual.RISKS,
    'key_scope': '월 한도는 이 키에만 적용됩니다. 다른 키·프로젝트 전체 소비를 막지 못합니다. '
                 '월별 초기화, 교체 시 한도 미승계, 표시명만으로 키 귀속 확인 불가.',
    'key_delay': '한도 집행이 늦어져 소액 초과 가능. 월 USD 0.50과 내부 일회 예산은 별개이며 공급자 보장 상한은 미확인입니다.',
    'organization_limit': '조직 Spend 미표시. 한도·잔여액 미확인, 조직 차단 가능. 무제한으로 간주하지 않습니다.',
    'project_limit': '프로젝트 Spend 미표시. 한도·잔여액 미확인, 프로젝트 차단 가능. 무제한으로 간주하지 않습니다.',
}
WARNING = (RISKS['key_scope']+' '+RISKS['key_delay']+
           ' 외부 변경은 자동 감지할 수 없습니다. 두 POST의 실제 성공은 미확인입니다. '
           '동일 키·권한·한도·잔액·기간·이력이 그대로인 경우에만 진행하세요. 변경 시 즉시 철회하세요.')
QUESTIONS = {
    **personal.QUESTIONS,
    'history': 'Usage와 본인 기록에서 신규 미사용 전용 프로젝트이면 UNUSED_NEW_PROJECT, '
               '같은 프로젝트·키로 대조한 무료 S1만 사용했다면 ONLY_RECONCILED_FREE_S1',
    'project_scope': 'Default가 아닌 본인 단독 전용 프로젝트, 다른 사용자·작업 없음, 단일 활성 전용 키의 '
                     '귀속·보관 이력 대조, 교체 없음, 관측 기간 내 유효 확인 시 '+SCOPE,
    'access': '프로젝트 허용 모델 정확히 '+', '.join(MODELS)+' 및 키 Restricted, Responses Write 적용 확인 시 '
              +ACCESS+' (공통 UI 표시만 기록. 개별 경로 거부 시 중단. 두 POST 성공 미확인)',
    'organization_limit': '조직 Limits의 Spend가 보이지 않을 때만 NOT_VISIBLE. 보이면 '+personal.FORMAT,
    'project_limit': '프로젝트 Limits에서 Spend 미표시를 직접 확인할 때만 NOT_VISIBLE. 보이면 기존 경로 이용',
    'key_limit': '해당 키 월간 절대 한도 적용 확인 후 ENFORCED YYYYMM 설정USD REMAINING 잔여USD. '
                 '신규 미사용 프로젝트와 같은 키의 월 사용액 0까지 확인한 경우만 ENFORCED YYYYMM 설정USD ZERO_USAGE 0. '
                 '설정 입력만으로 추정 금지. Usage 반영 대기·차단·교체·한도 변경·소진 시 중단',
}


def policy():
    parent = residual.policy()
    raw = BASE.with_suffix('.json').read_bytes()
    doc = BASE.with_suffix('.md').read_bytes()
    check(sha256(raw)==PIN and sha256(doc)==TEXT and doc.count(b'```json\n'+raw+b'```')==1,
          'ADDENDUM_CHANGED')
    p = loads(raw)
    check(p['id']==ID and p['inherits']==residual.PIN and p['inherits_text']==residual.TEXT
          and p['active'] is False and p['project']==SCOPE and p['access']==ACCESS
          and p['risk_order']==list(RISKS) and p['project_limit']==HIDDEN
          and p['configured_nusd']==p['minimum_remaining_nusd']==CAP==parent['candidate_nusd']['stage']
          and all(p[k]==parent[k] for k in ('status','default','stage','case','campaigns','matrix',
                  'approval_seconds','provider_bound','minimum_remaining_nusd','withdrawal')), 'POLICY_SCOPE')
    return dict(parent,**p,candidate='KEY_G4')


def month_window(month):
    """Intersect all local calendar months. No assumption of UTC or KST rollover."""
    check(type(month) is str and re.fullmatch(r'20[0-9]{2}(?:0[1-9]|1[012])',month),'PERIOD')
    y,m = int(month[:4]),int(month[4:])
    start = datetime(y,m,1,tzinfo=timezone.utc)
    end = datetime(y+(m==12),m%12+1,1,tzinfo=timezone.utc)
    return int(start.timestamp())+12*3600,int(end.timestamp())-14*3600


def parse(field,text,*,observed=None):
    if text=='?':
        return None
    if field in ('organization_limit','project_limit') and text==HIDDEN:
        return dict(mode=HIDDEN,source=SOURCES[field],observed=observed)
    if field!='key_limit':
        return personal.parse(field,text)
    usd = r'[0-9]{1,6}(?:\.[0-9]{1,9})?'
    check(type(text) is str and re.fullmatch(
          fr'ENFORCED [0-9]{{6}} {usd} (?:REMAINING|ZERO_USAGE) {usd}',text),'KEY_LIMIT_FORMAT')
    mode,month,configured,basis,amount = text.split()
    start,end = month_window(month)
    cap,value = [int(Decimal(s)*10**9) for s in (configured,amount)]
    return dict(mode=mode,month=month,start=start,end=end,source=SOURCES[field],basis=basis,
                configured_nusd=cap,observed_nusd=value,
                remaining_nusd=value if basis=='REMAINING' else cap-value)


def hidden(k,value):
    return (k in ('organization_limit','project_limit') and type(value) is dict
            and value==parse(k,HIDDEN,observed=value.get('observed')))


def reason(k,values,at,end):
    v = values.get(k)
    if v is None:
        return 'UNKNOWN'
    if k=='project_scope':
        return None if v==SCOPE else 'EXCLUSIVE_ACTIVE_KEY_REQUIRED'
    if k=='access':
        return None if v==ACCESS else 'RESTRICTED_WRITE_REQUIRED'
    if k in ('project_limit','organization_limit'):
        if hidden(k,v):
            return None if integer(v['observed'],at,end-1) else 'PERIOD'
        if k=='project_limit':
            return 'PROJECT_SPEND_NOT_HIDDEN'
    if k!='key_limit':
        return personal.reason(k,v,at,end)
    if (type(v) is not dict or set(v)!={'mode','month','start','end','source','basis',
            'configured_nusd','observed_nusd','remaining_nusd'} or v['mode']!='ENFORCED'
            or v['source']!=SOURCES[k] or not integer(v['configured_nusd'],CAP,CAP)):
        return 'KEY_HARD_LIMIT'
    start,stop = month_window(v['month'])
    if (start,stop)!=(v['start'],v['end']) or not start<=at<end<=stop:
        return 'PERIOD'
    if not integer(v['remaining_nusd'],CAP,CAP):
        return 'REMAINING'
    if v['basis']=='ZERO_USAGE' and integer(v['observed_nusd'],0,0):
        if values['history'] is None:
            return 'NEED_UNUSED_HISTORY'
        if values['history']=='UNUSED_NEW_PROJECT':
            return None
    if v['basis']=='REMAINING' and integer(v['observed_nusd'],CAP,CAP):
        return None
    return 'BALANCE_BASIS'


def assess(record,release,now,terms,*,draft=False):
    p = policy()
    form,f = residual.assess(record,release,now,terms,draft=draft)
    values = record['values'] if record else {}
    fields = f['fields']
    required = [*form['required'],'key_scope','key_delay']
    current = f['record'] in ('RECORDED','DRAFT')
    for k,text in QUESTIONS.items():
        why = reason(k,values,f['observed'],f['valid_until']) if current else f['record']
        fields[k].update(eligible=not why,reason=why,needed=text)
        if k in SOURCES:
            invisible = hidden(k,values.get(k))
            seen = f['observed'] if values.get(k) is not None else None
            if invisible:
                seen = values[k]['observed']
                if current:
                    check(integer(seen,f['observed'],now),'CLOCK')
                required.append(k)
            fields[k].update(screen=SOURCES[k],verification=personal.UNKNOWN,
                             observed=seen if integer(seen,0,now) else None,
                             visibility=HIDDEN if invisible else 'REPORTED' if values.get(k) else 'UNKNOWN')
    missing = [k for k in QUESTIONS if not fields[k]['eligible']]
    account_ok = all(k in ('region','plan') for k in missing)
    ready = not (missing or f['conflicts']) and f['record']=='RECORDED'
    end = f['valid_until']
    if end and form['terms']:
        end = min(end,form['terms']['expires'])
    form.update(policy=digest(p),required=required,review=digest([PIN,TEXT,RISKS,WARNING,residual.NOTICE]))
    f.update(policy=ID,policy_digest=PIN,policy_text=TEXT,reviewable=ready,required_choices=required,
             pending_choices=required,missing_fields=missing,expires=end if ready else None,
             account_eligible=account_ok,account=personal.ATTESTED if account_ok else personal.UNKNOWN,
             risk_notices=RISKS,warning=WARNING,post_success='NOT_ESTABLISHED')
    if current and fields['organization_limit']['eligible']:
        f['organization_limit'] = values['organization_limit']
    if current and fields['key_limit']['eligible']:
        f['monthly_key'] = values['key_limit']
    return form,f


def check_history(desk,count,values):
    """A new entry or withdrawal cannot hide a previous target or a stricter limit."""
    for i in range(1,count+1):
        record = desk.load('observation-'+str(i))['record']
        if not record:
            continue
        prior = record['values']
        for k in (*personal.TARGET,*personal.LIMITS,'history'):
            old = prior[k]
            if old is None or old==values[k]:
                continue
            # Newly visible organizational evidence must itself pass the B2 rules.
            if hidden(k,old) and (k=='organization_limit' or hidden(k,values[k])):
                continue
            check(False,'LIMIT_OR_TARGET_CHANGED')


def collect(io,prior,release,now,window):
    values = {}
    observed = now
    if (prior and prior['release']==digest(release) and prior['price']==digest(personal.pricing(now))
            and prior['observed']<=now<prior['expires']):
        values = prior['values'].copy()
        change = io.ask('기존 관측의 유효기간은 늘어나지 않습니다. 변경된 항목명을 공백으로 구분하세요. '
                        '변경이 없으면 KEEP, 취소 !\n'+', '.join(QUESTIONS))
        if change!='KEEP':
            check(change.split() and set(change.split())<=set(QUESTIONS),'CANCELLED')
            for k in change.split():
                del values[k]
        now = prior['observed']
    for k,text in QUESTIONS.items():
        if values.get(k) is None:
            answer = io.ask(f'[{k}] {text}\n{window} · 비밀키 금지 · 모름 ? · 취소 !')
            check(answer and answer!='!','CANCELLED')
            values[k] = parse(k,answer,observed=observed)
    return now,values


def summary(f):
    return WARNING+'\n'+canonical(dict(monthly_key=f.get('monthly_key'),
        organization_limit=f.get('organization_limit'),valid_until=f['valid_until'],
        visibility={k:f['fields'][k]['visibility'] for k in SOURCES},
        missing=f['missing_fields'])).decode()
