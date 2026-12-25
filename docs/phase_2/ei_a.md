# EI-A 합성 스냅숏 조회와 권한 검증

EI-A는 Python 3.9 표준 라이브러리로 동작하는 `LOCAL_OFF` 조회 계층이다. 입력은 패키지에
고정된 `SYNTHETIC` 자료뿐이다. 실제 계산, 운영 원장, 현장 관측, 모델, 외부 서비스와
연결하지 않는다. [M3 관측 판독](../step_1_4/m3_f_field_validation.md)과
[Queue 미리보기](../step_1_4/m3_bcd_preview.md)의 판단 경계를 합성 자료로 시험한다.
Phase 1의 승인, quota, durable intent, 영구 dispatch fence와 중복 방지 로직은 변경하지 않는다.

## 로컬 실행

저장소 루트에서 Python 3.9.19를 사용한다. 테스트에만 기존 pytest 환경이 필요하다.
시연 명령은 UTF-8 JSON 한 줄을 표준 출력으로 보낸다.

```bash
umask 077
export PYTHONPATH="$PWD/src:$PWD/tests"
export PYTHONDONTWRITEBYTECODE=1
python -B -m ai_chem_input.early_integration demo --scenario missing-ledger
python -B -m ai_chem_input.early_integration demo --scenario accounting-only
```

- `missing-ledger`는 사용자 전체 3건의 수요 96과 상한 320의 차액 224를 표시한다.
  프로젝트에 등록된 계산은 1건이다. 관측 경고 0건과 미평가 12건을 구별한다.
  요청량은 32이고 원장이 없으므로 `S_unseen`과 `total`은 null이다.
  추가 제출 가능 건수는 미확정이며 `HOLD`를 유지한다.
- `accounting-only`는 40093형 합성 회계와 별개의 과거 요약을 구분한다.
  회계상 종료와 두 종료 필드의 0만으로는 동일 실행을 확인할 수 없다.
  현재 실행은 `UNKNOWN`이다. 과거 요약의 실행 `PASS`, 출력·SCF `VERIFIED`,
  수집 `HELD`, 과학 판정 `PENDING`은 그 기록에만 속한다. 두 자료 모두 `PARTIAL`이며
  다음 동작은 `HOLD`다. 별도 40058형 과거 요약은 실행 `REJECTED`와 출력
  `VERIFIED`를 유지한다. 어느 요약으로도 수치 공개나 후속 계산을 승인할 수 없다.
- `records`의 `facts`, `observed_at`, `scope`, `freshness`, `reasons`와 `unresolved`를
  함께 읽는다. `E1`과 `E2`는 해당 보고서에서만 유효한 근거 표지다. 시연 시각
  `as_of=1800000000`은 고정 Unix 초다. 두 보고서 모두 `draft`와 `selected_request_id`가
  null이다. 종료 코드 0은 보고서 생성 성공이다. 입력 오류는 2, 접근 거절은 3,
  자료·감사·내부 오류 또는 검토 필요는 4다.

## 패키지와 계약

`src/ai_chem_input/early_integration/`에 동봉한
`AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json`은 `ei_v1`,
`DESIGN_ONLY` 원본이다. 기준 SHA는 `39e2f03531fa0ecf865c3105fc54d88dc3a938a1`,
파일 SHA-256은 `3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635`다.
`pyproject.toml`에 패키지 데이터로 등록한다. 계약 자체에는 실행 권한이 없다.

| 도구 | EI-A | 허용 범위 |
|---|---|---|
| `list_calculations` | 조회 | 허가된 등록 계산과 관측 기록을 구별한다. 필터 후 정렬하며 페이지당 1~25건이다. |
| `get_job_status` | 조회 | 제출, 스케줄러, 실행, 출력, SCF, 수집, 과학 판정 7개 축과 신원·회계를 분리한다. |
| `inspect_results` | 조회 | 공개 가능한 검증 수치와 단위·기준·프로토콜·근거를 조회한다. 근거가 부족하면 수치를 보류한다. |
| `get_available_resources` | 조회 | 별도 `owner_aggregate` 권한으로 사용자 전체 합계만 표시한다. |
| `list_templates` | 조회 | 고정된 대상·버전·방법·스핀·단계·옵션의 허용 행만 표시한다. 조합을 추정하지 않는다. |
| `propose_calculation` | 차단 | 계약 형식만 검사할 수 있다. 처리기가 없다. |
| `preview_workflow` | 차단 | 계약 형식만 검사할 수 있다. 초안 저장소가 없다. |

`contracts.py`는 파일 해시, 버전, 도구 순서, 모든 입출력 키워드와 예시 구성을 확인한다.
기존 `config.loads`와 `config.validate`의 스칼라 타입·범위·상수 검증을 재사용한다.
EI 문자열은 계약의 enum 또는 정규식 전체 일치로 제한한다. 지원하지 않는 조건,
중복 키, 추가 키, 누락된 필수 키, 타입 강제 변환, 정수 위치의 bool, 비유한 수,
잘못된 UTF-8, 64 KiB 초과, 컨테이너 깊이 16 초과는 거절한다.
`contracts.arguments`로 비활성 도구 형식을 시험해도 실행 권한은 생기지 않는다.

## 세션, 근거와 반환 순서

1. 신뢰된 로컬 호스트가 `session.py`의 `SessionContext`와 현재 `Grant` 공급자,
   신뢰 시계, `snapshot.py`의 동결 자료, 감사 대상을 고정한다. `synthetic.py`가
   합성 프로필, epoch, 관측 시각, 계정 집계, 등록 실행, 별도 회계·과거 요약,
   타 프로젝트 비공개 행과 카탈로그를 구성한다. `SnapshotManifest`의 기준 코드와
   내용 다이제스트를 확인한다. 자료나 정책을 바꾸려면 새 세션을 만든다.
2. 외부 입력은 `dispatcher.Session.dispatch(tool_name, arguments)`의 이름과 JSON으로
   한정한다. 신뢰 객체를 전달하지 않는다. 조회 허용 목록, 입력 스키마, 호출 한도,
   세션·권한·스냅숏·참조, 시각과 도메인을 검사한다. 실패와 반복 요청도 세션의
   최대 6회에 포함한다. 세션은 `as_of <= now < expires_at`에서만 유효하다.
   시계 역행, 철회, 범위 변경 또는 만료 시 결과를 공개하지 않는다.
3. `ScopeIndex`로 허용된 행부터 고른다. 세션에서 발급한 종류별 별칭만 해석한다.
   타 프로젝트, 미발급, 철회, 만료 및 존재하지 않는 참조에는 동일한 `REF_UNAVAILABLE`을
   반환한다. 커서는 세션, 도구, 필터, 페이지 크기와 정렬된 허용 대상에 묶인다.
   `complete`는 원본 범위의 완전성이고 `next_cursor`는 다음 페이지의 유무다.
   `EvidenceIndex`의 원본 버전·시각·내부 키 역매핑은 호스트에만 남는다.
4. `queries.py`는 조회 결과를 공개 필드로 조립한다. `ObservationView`와 개별 `Record`를
   분리한다. 필수 관측 중 가장 오래된 시각의 나이가 0~5초이면 합성 프로필에서
   `FRESH`다. 한도 초과·미래·미상은 각각 `STALE`, `FUTURE`, `UNKNOWN`이다.
   불완전하거나 현재성을 확인할 수 없는 자원 수요는 null이다. 정상적인 빈 목록만
   0건이다. `total`은 세 항이 확인될 때만 합산한다. 상한 이내이고 보류가 없어도
   `RESOURCE_WINDOW_ONLY`까지다. 전일 조회는 프로젝트 시간대 전일 00시 이상,
   당일 00시 미만이다. 시스템의 해당 시간대 자료가 없으면 전일 조회를 거절한다.
5. `ResultIndex`에서 강하게 연결된 정상 종료와 승인·수집·검증 축, 허용 프로토콜,
   `VALIDATED`, 미철회, 공개 권한과 측정 근거를 확인한다. 통과하는 합성 수치만
   원래 정밀도의 십진 문자열로 표시한다. 표현 한도를 넘으면 반올림하지 않고
   `REVIEW_REQUIRED`를 반환한다. 정상 수치용 가상 자료는 단위 시험에서만 만든다.
6. 성공 스키마, 공개 코드·근거·원래 투영값, 현재 권한과 시각을 재검사한다.
   오류는 고정 사유와 추적 별칭을 담은 공통 스키마를 거친다. 감사에 성공해야
   결과와 참조를 발급한다. 모든 반환의 `live_dispatch_allowed`, `child_eligible`,
   `reference_eligible`은 false, `reservation_releases`는 0이다.
   `report.py`와 `__main__.py`가 검증된 결과를 로컬 시연 보고서로 렌더링한다.

## 감사와 격리

`audit.py`는 기본적으로 메모리에만 기록한다. 선택적으로 운영자가 허용한 별도 로컬
작업 디렉터리에서 다음 명령을 실행한다. 위의 절대 `PYTHONPATH` 설정을 유지한다.

```bash
(
  set -eu
  umask 077
  private=$(mktemp -d)
  cd "$private"
  mkdir -m 700 ei-audit
  python -B -m ai_chem_input.early_integration demo --scenario missing-ledger --audit
  printf '%s\n' "$private/ei-audit"
)
```

현재 사용자 소유 0700인 기존 `ei-audit`에 매번 고유한 0600 JSONL 파일을 만든다.
각 경로 요소의 심볼릭 링크를 거절하고 쓰기와 동기화 실패 시 조회 결과를 차단한다.
호스트만 디렉터리를 선택한다. 성공, 보류, 거절, 비활성 호출, 오류의 추적·세션 별칭,
도구명 또는 `UNREGISTERED`, 순번, 버전, 기준 시각, 인자·결과 해시, 근거 별칭,
상태와 차단 코드, 지연과 비용 필드만 보존한다. 검증 전 거절된 인자는 해시도 null이다.
모델 정보는 null이고 토큰과 비용은 0이다. 질의·경로·환경·연구 원문과 예외 메시지는
기록하지 않는다. 세션 별칭과 지연은 매 실행 달라질 수 있다. 고정 입력의 CLI 보고서는
반복 가능하다. 감사는 동일 UID의 악의적인 변조를 막는 보안 저장소가 아니다.
신뢰된 호스트 프로세스 안에서 임의 Python 코드를 실행하는 공격자까지 격리하지 않는다.

## 재현 시험

위의 저장소 루트 환경에서 테스트용 임시 공간을 분리한다. 시연 및 시험에 운영 설정,
실제 데이터나 인증 정보가 필요하지 않다.

```bash
set -eu
export TMPDIR="$(mktemp -d)"
git rev-parse HEAD
sha256sum src/ai_chem_input/early_integration/*json
python -B -m pytest -q --collect-only | tail -1
python -B -m pytest -q --tb=short tests/unit/early_integration
python -B -m pytest -q --tb=short tests/integration/early_integration
python -B -m pytest -q --tb=short tests/unit/monitoring tests/integration/monitoring
python -B -m pytest -q --tb=short tests/integration/observation
python -B -m pytest -q --tb=short tests/unit/queue tests/integration/queue
python -B -m pytest -q --tb=short tests/unit/test_t01.py tests/unit/test_validation_matrix.py::test_schema_and_runtime_identical tests/unit/submission/test_contracts.py::test_json_loader_is_strict tests/unit/submission/test_contracts.py::test_submit_request_schema_rejects_injection
python -B -m pytest -q --tb=short tests/integration/submission/test_draft_preview.py -k 'not test_preview_inputs_still_fail_production_validation'
```

- `test_ei_contracts.py`는 정상 예시 7개와 거절 벡터 12개의 형식을 원본에서 읽는다.
  조회·미등록 관련 8건은 세션 추적 별칭을 제외한 런타임 오류와 대조한다.
  비활성 도구 관련 4건은 입력 형식 오류 2건과 형식상 유효한 2건을 구분한다.
  런타임은 4건 모두 `DENIED / TOOL_NOT_ALLOWED`다. 향후 초안의 순환·다른 초안 참조
  판단을 실행한 것으로 집계하지 않는다.
- `test_ei_access.py`와 `test_ei_domain.py`는 신뢰 정보 주입, 권한·시각 경계,
  참조·커서, 서로 다른 수치·관측 범위, 결과 공개와 카탈로그 제약을 검사한다.
- `test_ei_boundary.py`는 AT15 기초 시험이다. 초기화 후 감사 훅과 호출 차단기를 걸어
  조회 및 시연 중 네트워크, 파일 접근, SQLite, 프로세스, 현장 수집과 제출·모의
  동작을 감시한다. 가짜 보호 파일을 전후 대조하고 별도로 감사 파일 권한, 원문
  유출과 변조된 응답 차단을 확인한다. 모델 모듈을 사용할 수 없을 때도 같은 결과를
  내는지 대조한다. 합성 실행 경로에 대한 검사로 범위를 한정한다.
- 기존 회귀는 monitoring·assessment, observation, queue·preview, 설정·스키마 및
  읽기 전용 Draft Preview를 포함한다. `submit`으로 들어가는 두 매개변수 사례는
  제외한다. 전체 수집은 시험 목록 확인용이다. 제출이나 모의 제출이 포함된 저장소
  전체 실행은 EI-A에서 수행하지 않는다.

## 인계

EI-A에는 실제 M3 판독기 연결, 초안 작성, 의존성 판단, 모델 호출, 현장 검증이 없다.
별도 지시가 있을 때 EI-B에서 이 커밋을 기준으로 기존 판독 결과의 불변 어댑터,
기존 강한 실행 신원 연결, 세션별 정적 초안·카탈로그 조합과 의존성 검증, 두 배열 시연을
다룬다. EI-A만으로 `LOCAL_CONTRACT_PASS`, `SCRIPTED_PASS`, `MODEL_EVAL_PASS` 또는
현장 인수를 부여할 수 없다. 어떤 결과도 실행 승인이나 예약 해제를 발급하지 않는다.
