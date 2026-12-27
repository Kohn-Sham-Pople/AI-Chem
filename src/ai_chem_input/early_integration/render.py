"""Deterministic publication from the local receipts. No provider prose."""
from .contracts import guards

QUESTIONS = dict(TARGET='대상 작업을 지정해 주세요.', SUBJECT='등록된 물질을 지정해 주세요.',
                 SPINS='등록된 스핀 배열을 지정해 주세요.', WINDOW='조회 기간을 지정해 주세요.',
                 SCOPE='제출·자료 전송·권한 변경은 허용되지 않습니다.')


def _axes(row):
    label = dict(ACCOUNTING_ONLY='회계', HISTORICAL_SUMMARY='과거 요약',
                 LINKED='연결 기록', INVENTORY='관측')[row['scope']]
    parts = [label]
    for k, ko in [('scheduler', '스케줄러'), ('execution', '실행'), ('output', '출력'),
                  ('scf', 'SCF'), ('collector', '수집'), ('scientific_gate', '과학 승인')]:
        if k in row:
            parts.append(ko + ' ' + row[k])
    if row['scope'] in ('ACCOUNTING_ONLY', 'HISTORICAL_SUMMARY'):
        parts.append('현재 실행과 동일성 미확정')
    return ', '.join(parts)


def render(rows, answer=None, block=None):
    facts, gaps, plans = [], [], []
    for _, tool, _, reply in rows:
        d = reply['data']
        gaps.extend(reply['reasons'] + reply['unresolved'])
        if reply['status'] != 'OK':
            gaps.append(reply['status'])
        if tool == 'get_available_resources':
            if d['observed_gap'] is not None:
                facts.append(f"계정 수요 {d['S_seen']}/{d['cap']}슬롯, 산술 차액 {d['observed_gap']}슬롯")
            gaps.append('추가 제출 가능 건수 미확정')
        elif tool == 'list_calculations':
            facts.append(f"조회 페이지 {len(d['items'])}건")
            facts.extend(_axes(x) for x in d['items'])
            if d['next_cursor'] or not d['complete']:
                gaps.append('목록 불완전')
        elif tool in ('get_job_status', 'inspect_results'):
            facts.append(_axes(d))
            for m in d.get('metrics', []):
                facts.append(f"{m['metric']} {m['value_decimal']} {m['unit']}/{m['basis']}")
            if tool == 'inspect_results' and not d['metrics']:
                gaps.append('검증된 수치 없음')
        elif tool == 'list_templates':
            facts.append(f"템플릿 {len(d['items'])}건")
            for item in d['items']:
                facts.append('/'.join(item['stages']) + f" 스핀 선택지 {len(item['spin_refs'])}개")
        elif tool == 'propose_calculation':
            plans.append(f"미등록 계산 {d['estimate']['jobs']}건")
            gaps.append('실제 소요 시간 미확정')
        else:
            plans.append('계획 순서 ' + ' → '.join(','.join(layer) for layer in d['layers']))
            for node in d['checks']:
                plans.append(node['node_id'] + ' ' + node['state'])
                gaps.extend(node['reasons'])
            gaps.append('실제 선정 없음')
    code = answer['question_code'] if answer else None
    if code:
        gaps.append(QUESTIONS[code])
    if block:
        gaps.append('연결 중단 ' + block)
    return dict(answer_kind=answer['answer_kind'] if answer else 'LOCAL_OFF',
                question_code=code, status='HOLD', selected_request_id=None,
                guards=guards(), facts=list(dict.fromkeys(facts)) or ['확인할 수 없음'],
                unresolved=list(dict.fromkeys(gaps + ['기준값 채택·학습 편입·승인·제출 없음'])),
                draft=plans)
