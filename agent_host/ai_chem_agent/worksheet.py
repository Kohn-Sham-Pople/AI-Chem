"""Explicit local assistance. No credentials, billing decision or dispatch port."""
from datetime import datetime, timezone
import os
from pathlib import Path
import re

from ai_chem_input.provenance import canonical, sha256
from . import check, evidence as ev, key_limit, personal, reconciliation as csvs, security
from .smoke_policy import digest

PUBLIC = 'Tracking ID 열의 공개 ID만 입력. Secret Key 또는 sk- 값 금지. 취소 !'


def ask(io,message):
    value = io.ask(message+' · 미확인 ? · 취소 !')
    check(value and value!='!','CANCELLED')
    return value


def hidden(message):
    from .smoke_secret import hidden as read
    value = read(message)
    if os.name=='nt':
        # A pasted second line must never become an echoed answer to the next prompt.
        import msvcrt
        if msvcrt.kbhit():
            while msvcrt.kbhit():
                msvcrt.getwch()
            check(False,'PRIVATE_INPUT')
    check(value and value!='!','CANCELLED')
    check('sk-' not in value.lower() and value.isprintable(),'PRIVATE_INPUT')
    return value


def timestamp(value):
    check(re.fullmatch('[0-9]{14}',value),'UTC_FORMAT')
    return int(datetime.strptime(value,'%Y%m%d%H%M%S').replace(tzinfo=timezone.utc).timestamp())


def prepare(book):
    b = book.local()
    check(not b.blockers and not book.db.read().steps and not os.path.lexists(book.state),'CLAIMED')
    row = book.evidence()
    check(row['evidence_status']=='ARITHMETIC_MATCH_ONLY','CSV_PAIR')
    prior = ev.latest(book,b,row)
    axes,pins = ev.independent(book.event,row,ev.support(book),book.now())
    check('CONFLICT' not in axes.values(),'SOURCE_CONFLICT')
    values = ev.observations()
    if prior:
        values.update(prior['values'])
    at = book.now()
    if not values['tracking'] and axes['key']==ev.UNKNOWN:
        values['tracking'] = ev.tracking(hidden(PUBLIC))
    check(not values['tracking'] or values['tracking']==row['key_digest'],'ID_CONFLICT')
    if prior:
        action = ask(book.io,'기존 관측 유지 KEEP, 현재 상태 갱신 UPDATE, 검토 철회 WITHDRAW')
        if action=='KEEP':
            return
        if action=='WITHDRAW':
            check(book.io.ask('철회 후 중단합니다. 확인 시 WITHDRAW')=='WITHDRAW','CANCELLED')
            security.write_new(book.review/'withdrawn',canonical(dict(at=at,previous=digest(prior))))
            return
        check(action=='UPDATE','CANCELLED')
        check('NO' not in values.values(),'OBSERVATION_CONFLICT')
    for name,text in ev.QUESTIONS.items():
        if name=='custody' and axes['key']=='SOURCE_REVIEWED':
            continue
        # A new observation of current custody and activity must not renew an
        # old balance or imply a second independent source.
        if name in ('unique','filters') and values[name]=='YES' and values['window']:
            continue
        answer = ask(book.io,text+' 예 Y / 아니오 N')
        check(answer in ('Y','N','?'),'OBSERVATION')
        values[name] = {'Y':'YES','N':'NO','?':ev.UNKNOWN}[answer]
        if answer!='Y':
            break
        if name=='filters' and not values['window']:
            period = ask(book.io,'모든 화면의 관측 기간이 서로 포함되고 각 기간 전체에 이 한 건뿐일 때 공통 UTC 범위 시작과 끝(제외) 각각 YYYYMMDDhhmmss')
            if period=='?':
                break
            values['window'] = [timestamp(v) for v in period.split()]
    values['limit'] = None
    if values['exclusive']=='YES' and values['changes']=='YES' and 'NO' not in values.values():
        text = ask(book.io,'현재 강제 월 한도 확인 시 YYYYMM 0.50. 독립 순가용액도 확인한 경우에만 뒤에 REMAINING 금액USD 추가. 대시·반올림·계산값 금지')
        if text!='?':
            if len(text.split())==2:
                value = key_limit.parse('key_limit','ENFORCED '+text+' REMAINING 0')
                value.update(basis='LIMIT_ONLY',observed_nusd=None,remaining_nusd=None)
            else:
                value = key_limit.parse('key_limit','ENFORCED '+text)
            values['limit'] = value
    check(ev.independent(book.event,row,ev.support(book),book.now())==(axes,pins),'SOURCE_CHANGED')
    return ev.save_review(book,b,row,values,at)


def source_pins(folder,row,review):
    security.verify(folder,directory=True,root=True)
    check(folder!=review and review not in folder.parents,'SOURCE_SCOPE')
    used = set(row['sources'].values())
    if review.exists():
        security.verify(review,directory=True,root=True)
        for p in review.iterdir():
            security.verify(p)
            used.add(sha256(csvs.read(p)))
    pins = {}
    for name in ev.PARTS:
        path = folder/(name+'.source')
        security.verify(path)
        raw = csvs.read(path)
        pin = sha256(raw)
        check(raw.strip() and pin not in used and not raw.lstrip().startswith((b'{',b'[')),
              'INDEPENDENT_SOURCE')
        used.add(pin)
        pins[name] = pin
    return pins


def enter(io,part):
    """All facts transcribed from the indicated original. No expected values are injected."""
    def field(name):
        answer = ask(io,part+'.source에서 '+name+' 직접 확인 후 입력')
        check(answer!='?','SOURCE_INCOMPLETE')
        return answer

    def number(name):
        value = field(name+' (정수)')
        check(re.fullmatch('[0-9]{1,16}',value),'NUMBER')
        return int(value)

    def identity(k):
        return personal.parse(k,hidden(part+'.source · '+k+' · 비밀키 금지 · 취소 !'))

    rec = dict(start=timestamp(field('UTC 시작 YYYYMMDDhhmmss')),
               end=timestamp(field('UTC 끝(제외) YYYYMMDDhhmmss')),organization=identity('organization'))
    if part!='key':
        rec['basis'] = field('귀속 DIRECT_REQUEST 또는 UNIQUE_ORGANIZATION')
        if rec['basis']=='DIRECT_REQUEST':
            rec['request'] = sha256(hidden('공개 요청 ID · 비밀키 금지 · 취소 !').encode())
    if part!='billing' or rec['basis']=='DIRECT_REQUEST':
        rec.update(project=identity('project'),key=ev.tracking(hidden(part+'.source · '+PUBLIC)))
    if part=='key':
        rec.update(label=identity('key_label'),binding=field('요청 키 보관 이력 입증 시 REQUEST_KEY_CUSTODY_VERIFIED'))
    elif part=='activity':
        rec.update(model=field('모델'),requests=number('요청 수'),inputs=number('입력 토큰'),
                   outputs=number('출력 토큰'),tier=field('서비스 등급'),input_rate=number('입력 nUSD/token'),
                   output_rate=number('출력 nUSD/token'),cache=field('캐시 없음은 NONE'),
                   filter=field('REQUEST 또는 ALL_PROJECTS_ALL_ENDPOINTS'),other_billable_items=number('다른 과금 건수'))
    else:
        rec.update(finalized=timestamp(field('공급자 명시 최종 집계 UTC YYYYMMDDhhmmss (다운로드·조회 시각 금지)')),
                   status=field('공급자 최종액 명시 시 FINAL_COST'),currency=field('통화 소문자'),
                   amount_nusd=csvs.money(field('정밀 USD 금액')),adjustments_nusd=number('조정 nUSD'),
                   other_charges_nusd=number('기타 요금 nUSD'))
    return rec


def transcribe(book):
    b = book.local()
    check(not b.blockers and not book.db.read().steps and not os.path.lexists(book.state),'CLAIMED')
    folder = ev.support(book)
    check(folder,'LOCAL_REVIEW_REQUIRED')
    folder = Path(folder)
    row = book.evidence()
    check(row['evidence_status']=='ARITHMETIC_MATCH_ONLY','CSV_PAIR')
    draft = ev.latest(book,b,row)
    if draft:
        check('NO' not in draft['values'].values() and
              draft['values']['tracking'] in (None,row['key_digest']),'OBSERVATION_CONFLICT')
    pins = source_pins(folder,row,book.review)
    pending = {}
    basis = None
    for part in ev.PARTS:
        path = folder/(part+'.json')
        check(not os.path.lexists(path),'EXISTING_TRANSCRIPT')
        data = enter(book.io,part)
        check('sha256' not in data,'SOURCE_DIGEST')
        data['sha256'] = pins[part]
        csvs.validate_part(book.event,dict(row),part,data,book.now(),basis)
        if part=='activity':
            basis = data['basis']
        pending[path] = canonical(data)
    check(book.io.ask('세 독립 원자료의 기간·키·과금 범위·최종 집계와 직접 대조한 전사본만 저장. '
                      '지문은 진위를 입증하지 않습니다. 정산 아님. 저장 시 TRANSCRIBE')=='TRANSCRIBE','CANCELLED')
    check(book.local()==b and book.evidence()==row and ev.latest(book,b,row)==draft
          and not os.path.lexists(book.state) and source_pins(folder,row,book.review)==pins,'EVIDENCE_CHANGED')
    for path,raw in pending.items():
        security.write_new(path,raw)
    result = book.evidence()
    check(result['evidence_status']=='MANUAL_REVIEW_CANDIDATE' and
          all(result['sources'][k]==v for k,v in pins.items()),'SOURCE_CHANGED')
    return result
