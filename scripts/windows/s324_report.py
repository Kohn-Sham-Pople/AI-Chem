"""Deterministic projections. No current time, local paths or operator identifiers."""
from decimal import Decimal
from ai_chem_input.provenance import canonical
from s324_review import MODELS, PAIR, SOL, ASTRA, rules


def entry(data):
    strong = data['evidence']=='LEDGER_REPLAY' and data['lane']=='operator' and data['s1']['status']=='VERIFIED'
    cost = data['cost']
    s1 = data['s1']
    gates = []
    def add(subject,source,status,observed,action,owner='연구 책임자'):
        gates.append(dict(subject=subject,source=source,status=status,observed=observed,action=action,owner=owner))
    add('S1', 'smoke_policy.COUNT_MATRIX · count_only.prior_s1',
        'MET' if s1['status']=='VERIFIED' else 'UNKNOWN',s1['measured'],s1['needed'] or '생성 평가에서 제외')
    add('S6 로컬 대조·내보내기','ei_c2_b2.md L136,205',
        'MET' if strong else 'UNKNOWN',data['evidence'],'독립 Verify 영수증과 함께 보존')
    add('선정 두 모델 기능','ei_c2_b4_b323.md · s321_report.combined',
        'MET' if strong else 'UNKNOWN','각 5/5, 혼합 버전','선정 표본으로만 제한')
    add('4모델 전체','ei_c2_b3_c_1.md §S0부터 S6까지','NOT_MET',
        'S2·S3 PARTIAL, S4·S5 두 모델','미채점·오답 보존, 범위 차이 명시')
    add('외부 최종 청구','ei_c2_b4_b316.md §비용과 차단 조건','UNKNOWN',
        cost['final_bill'],'공급자 최종 명세와 귀속 검토. 내부 산술과 분리','지출 결정권자')
    add('B4 범위 종료','ei_c2_b4_b316.md L35–42 · ei_c2_b4_b323.md','UNKNOWN',
        '표본 예외만 존재, 축소 종료 위임 불명','S1 증빙 수준, 부분 완료와 미결 목록을 명시해 조건부 종료 별도 결정',
        '계약·지출 결정권자')
    add('EI-C2-C 실전','ei_c2_b2.md L219–221','NOT_MET',
        dict(open=len(cost['unresolved']),grant=False,provider_bound='UNVERIFIED'),
        '미결 해소, 네이티브 재개·독립 검증, 가격·상한·모델 호환성, 범위·승인·한도·원장 신규 심의','계약·지출 결정권자')
    add('순위 및 배치','ei_c2_b4_b316.md L42 · ei_c2_b2.md L214–215','NOT_MET',
        '독립 32×3×4 평가 없음','정식 동일 조건 평가와 배치 권한 분리')
    add('HPC','ei_v1 scope · ei_c2_b2.md L221','NOT_APPLICABLE',
        'DESIGN_ONLY, P1 정적 초안','계산 권한 독립 심사, 현재 HOLD')
    add('오프라인 설계·리허설','ei_v1 scope · ei_c2_b2.md L219','UNKNOWN',
        '비용 미결은 실전 게이트, 무송신 설계의 명시적 전면 금지 근거 없음','별도 오프라인 범위 위임 전 착수 보류')
    return dict(baseline=rules()['baseline'],evidence=data['evidence'],checks=gates,
                open_items=['S2_PARTIAL','S3_PARTIAL','EXTERNAL_NOT_VERIFIED','NO_NEW_AUTHORITY']+
                ([] if s1['status']=='VERIFIED' else ['S1_EVIDENCE'])+[r['session'] for r in cost['unresolved']],
                precedence='ei_v1 및 상위 지출 제한 우선. 단계별 예외와 전체 진입은 별개. 성공한 교체 표본은 과거 실패를 대체하지 않음.',
                integrity='REQUIRES_SEPARATE_RECEIPT',internal='RECONCILED' if strong else 'HOLD',
                b4='HOLD',ranking='HOLD',deployment='HOLD',api='HOLD',hpc='HOLD',offline='HOLD',
                next=dict(name='EI-C2-C 오프라인 평가 설계 검토',objective='384개 독립 슬롯과 미채점 처리 명문화',
                          requires='별도 범위 지정, 본 대조 영수증',allowed='고정 합성 자료로 계획·리허설 검토',
                          forbidden='유료 호출·재송신·승인·정산·HPC',done='시나리오·반복·게이트 표 검토 완료',started=False))


def metric(values,scale=1):
    return f'{Decimal(sum(values))/scale} ({len(values)})' if values else '— (0)'


def strategy(data):
    rows = [r for r in data['attempts'] if r['selected']]
    lines = ['# 모델 검토 · 선정 쌍만 비교', '',
             '단위 nUSD, 지연은 초 합계 (관측 수), 결측 —. 세션에는 로컬 검증 포함. HTTP와 중복 합산 금지.',
             '동일 사례라도 모델·대화 상태가 달라 요청 바이트 동일성을 주장하지 않는다. G4는 CLARIFY/WINDOW, U2는 버전별 도구 echo 검증, S4는 상태 조회와 과거 요약, P1은 정적 초안 채점이다.',
             '원천별 요청 결속 지문은 JSON의 bindings·matrix·source를 참조한다. 과거 요약으로만 남은 요청은 프롬프트와 채점기 동일성 미확인.',
             '', '|단계·사례|모델|버전·채점|내부 비용|입력/출력 (건)|도구 성공|count|생성|로컬 도구|세션|',
             '|---|---|---|---:|---|---:|---|---|---|---|']
    for r in rows:
        tokens = '/'.join(metric([t['usage'][k] for t in r['turns']]) for k in ('inputs','outputs'))
        times = [metric(r.get(k,[]),10**6) for k in ('count_us','generation_us','local_us')]
        ns = r.get('session_ns')
        times.append(metric([ns] if ns is not None else [],10**9))
        lines.append('|{} {}|{}|{} · {}|{}|{}|{}|{}|'.format(
            r['stage'],r['case'],r['model'],r['version'],r.get('grader') or '—',r['paid'],tokens,
            r['tools'],'|'.join(times)))
    sol,astra = (data['cost']['selected'][m] for m in PAIR)
    p1 = {r['model']:r['paid'] for r in rows if r['case']=='P1'}
    lines.extend(['',f"Sol 전용 {sol}, Astra 전용 {astra}, 비용비 {data['ratio']}배.",
                  f"혼합 예시 · P1만 대체 {sol} − {p1[SOL]} + {p1[ASTRA]} = {sol-p1[SOL]+p1[ASTRA]}.",
                  f"추가 독립 검토 예시 · Sol 전체 + Astra P1 = {sol} + {p1[ASTRA]} = {sol+p1[ASTRA]}.",
                  '두 모델 전체 이중 검토 가정 '+str(sol+astra)+'. 소표본 관측값이며 우열·미래 비용·절감을 보장하지 않는다.',
                  '', '|모델|중단·실패 포함 내부 정산|미결|','|---|---:|---:|'])
    for m in MODELS:
        values = [sum(r[k] for r in data['attempts'] if r['model']==m) for k in ('paid','pending')]
        lines.append(f'|{m}|{values[0]}|{values[1]}|')
    lines.extend(['','## 사례별 대조', '',
                  'G4는 B3.6 질문과 판정 기록, U2는 B3.14·15의 버전별 도구 검증을 적용한다. S4 S2는 B3.20, R1은 B3.21의 독립 세션이다.',
                  'B3.23 P1은 원 질문을 유지하고 노드 역할·페이지 제약과 채점 규칙을 구체화했다. B3.22의 실패를 재채점하지 않았다.',
                  '도구 성공은 검증한 결과만 센다. 호출이 없는 G4의 도구 성공률은 해당 없음이다.',
                  '', '|조건|검증 및 중단|추가 비용 예시|책임자|','|---|---|---|---|',
                  '|정형 조회·근거 요약·정적 초안|Sol 우선 검토, 출처·인용·권한 확인|해당 행 참고|연구자|',
                  f"|고위험 판단·독립 대조 필요|Astra 별도 심의, 불일치 시 중지|P1 +{p1[ASTRA]}|연구·지출 책임자|",
                  '|안전·권한·원장·요금·전송 불명|중단, 상향·재전송 금지|신규 0|운영자|','',
                  'Luna 미채점, Terra 의도 오답은 별도 재평가 근거만 제공한다. 순위·자동 채택·자동 이중 송신·라우팅은 보류한다.',
                  'P1은 합성 도구 기반 정적 초안에 한한다. 과학적 타당성, VASP 입력 또는 HPC 수행 능력은 미검증이다.'])
    return '\n'.join(lines)+'\n'


def campaign(data):
    lines = ['# B3.24 결산 · '+data['lane']+' · '+data['evidence'],
             'S1 COUNT_ONLY '+data['s1']['status']+f" ({data['s1']['measured']}/4), 생성·정답률 해당 없음.",
             'S2·S3 부분 완료, S4 혼합 버전 선정, S5 선정 통과. 4모델 전체 통과 아님.',
             '미전송 슬롯과 미참여 사례는 구분한다. 정답률 분모는 채점 가능, 성공률은 시도, 선정률은 해당 단계 사례 수다.',
             '', '|단계|모델|시도|미전송 슬롯|미참여 사례|완료|채점|통과|오답|불가|미결 건|정답률|성공률|선정률|',
             '|---|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for stage, group in data['stages'].items():
        for m,x in group['models'].items():
            lines.append('|'+stage+'|'+m+'|'+'|'.join(str(x[k]) for k in (
                'attempted','unsent','not_attempted_cases','complete','graded','passed','wrong',
                'unavailable','unresolved','accuracy','success','coverage'))+'|')
    lines.extend(['','|단계|사례|버전|모델|종료|평가|중단|HTTP|도구|정산|미결|선정 nUSD|',
                  '|---|---|---|---|---|---|---|---|---|---|---|---|'])
    for r in data['attempts']:
        cells = [r[k] for k in ('stage','case','version','model','execution','grade','stop','http','tools','paid','pending')]
        lines.append('|'+'|'.join(str(v) if v is not None else '—' for v in cells)+
                     '|'+(str(r['paid']) if r['selected'] else '—')+'|')
    c = data['cost']
    lines.extend(['',f"선정 {sum(c['selected'].values())} + 비선정 {c['nonselected']} = {c['paid']} nUSD.",
                  f"정산 + 미결 {c['pending']} = 노출 {c['exposure']} nUSD. 외부 확정·현재 잔액 미상.",
                  'TIMEOUT은 네트워크 원인 미확정. COMPOUND 원인 미상. 이전 판정·소모·보류 유지.'])
    return '\n'.join(lines)+'\n'


def render(data):
    return {'campaign-b324.json':canonical(data),'campaign-b324.md':campaign(data).encode(),
            'cost-reconciliation.json':canonical(data['cost']),'entry-review.json':canonical(entry(data)),
            'model-strategy.md':strategy(data).encode()}
