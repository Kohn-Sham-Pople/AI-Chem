# EI-C1 · 한국어 합성 질문과 순차 도구 호출

[EI-B](ei_b.md) `fffbf8143c384a9b02ce01c999091b8986c68ac7`에서 분기했다.
기준 트리는 `e41bc727d4514af2c902616d8f537269ce423a84`다.
원본 계약 `ei_v1` SHA-256은
`3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635`이며 첨부본과 바이트가 같다.
계약의 설계 기준 `39e2f03531fa0ecf865c3105fc54d88dc3a938a1`을 유지한다.
이 문서와 코드가 들어간 리비전에서 아래 Git 명령으로 시험할 커밋과 트리를 기록한다.

## 경계와 실행 모드

- 기본 `LOCAL_OFF`에서는 제공자를 부르지 않는다. 기존 세 가지 demo와 M3의 관측·판독·보고는 독립 경로다.
  연결기 없는 호출에도 쓸 수 있다. agent.run의 OFF 결과는 연결 상태만 나타낸다.
- `SCRIPTED`에서만 호스트가 미리 정한 합성 질문과 고정 테이프를 재생한다.
  신뢰 호스트가 기존 SYNTHETIC 스냅숏, 세션, 시계, Grant, 메모리 비용 원장과 제공자를 구성한다.
  EI-A/B 세션은 여전히 LOCAL_OFF다. 도구 측 권한은 그대로이고 연결기 측 추적만 SCRIPTED다.
  모델은 세션, 도구 객체, 감사 파일, 승인, PID, 원본 자료나 역색인을 받지 않는다.
- `API_SYNTHETIC`은 API_DISABLED로 중단한다. 설정 누락, 알 수 없는 모드 및 초기화 실패에도 외부 연결 경로는 없다.
  CLI에는 모드, 임의 프롬프트, 파일 경로, 계정, 셸, API 키나 서비스 URL 입력이 없다.
  프로그램 안에서 주입하는 제공자와 호스트는 신뢰하는 시험 코드다. 임의 Python 플러그인의 격리 환경은 제공하지 않는다.

의존 방향은 scripted → agent → protocol / dispatcher.Session → 기존 EI-A/B 도구다.
[기존 도구별 권한표](ei_b.md#도구와-경계)를 적용한다. 연결기는 조회 함수와 DraftStore를 직접 호출하지 않는다.
M3에는 연결기를 import하는 경로가 없다. CLI는 scripted 명령을 선택한 경우에만 연결기를 로딩한다.

## 프로토콜과 상태 전이

1. 호스트가 질문별로 새 세션을 만든다. begin_question은 이미 사용한 세션을 거절한다.
   컨텍스트와 현재 Grant 양쪽에 있는 도구만 제시한다. 자원 조회는 owner_aggregate, 계획 두 종은
   list_templates도 필요하다. 감사 PREPARE 뒤에도 권한과 대화 상태를 재확인한다.
2. `Provider.respond(turn, sequence, payload) -> bytes`가 로컬 인터페이스다.
   turn과 1부터 시작하는 요청 순번은 로컬 바인딩이다. payload는 Responses 형태의 JSON이다.
   input에는 고정된 선행 발화·질문, 검증을 마친 function_call과 같은 ID의 function_call_output 쌍만 있다.
   내용은 등록한 사용자 발화와 현 세션 영수증에서 다시 만든다. 다른 세션 상태나 평가 정답을 싣지 않는다.
   원 계약에서 허가된 tools의 사본만 분리하며 출력 스키마와 예시를 제외한다.
   strict=true, parallel_tool_calls=false, store=false다. 모든 객체에서 추가 속성을 막고
   전체 키를 required로 둔다. 선택값은 anyOf의 null을 쓴다. 현재는 키워드 변환이 없다.
   실제 서버의 스키마 부분집합, reasoning 항목, 서버 발급 ID와 보존 정책은 검증하지 않았다.
   지원 불확실성을 이유로 strict를 끄지 않는다.
3. 비용을 먼저 예약하고 바이트 응답을 기다린다. 요청과 응답 상한은 각각 65,536바이트다.
   로컬 응답 id는 `<turn>.<순번>`이다. 완료된 응답에 완료된 호출 하나 또는 assistant 메시지 하나만 허용한다.
   중복 키, 잘못된 형·크기·깊이, 다중·혼합·미완료 응답과 미등록 항목을 도구 처리 전에 차단한다.
   인자 JSON과 최종 output_text JSON도 독립적으로 검증한다. 초안 노드 별칭은 n1~n99로 좁힌다.
4. 유일한 도구 진입점은 `Session.dispatch(..., call_id=...)`다.
   새 ID는 `call_<세션별 32자리 hex>_<해당 호출 순번>`이다. 첫 요청부터 세션 잠금으로 직렬화한다.
   실패 ID는 재실행할 수 없다. 중복 ID는 도구명 및 엄격히 검증한 정규 JSON이 같아야 한다.
   키 순서와 공백은 무관하며 배열 순서는 보존한다. 응답 바이트를 복원하고 핸들러·초안 발행을 반복하지 않는다.
   세션, 시계, Grant와 철회 집합, 정책·스냅숏, 공개 범위 만료 시각 및 초안 유효성을 다시 검사한다.
   재생과 다음 요청, 최종 공개에 같은 검사를 적용한다. 세션을 닫으면 영수증과 초안이 사라진다.
5. 도구 예산은 디스패처의 단일 순번으로 차감한다. 실패 및 중복도 각각 1회다. 연결기의 attempts는 거절된
   제안까지 센 관측값이며 별도 차감하지 않는다. 형식·권한 오류는 즉시 종료해 남은 횟수를 재사용하지 않는다.
   도구 최대 6회, 모델 최대 7회다. 잔여 0회이면 tools가 비어 답변만 받는다. 이때 호출을 제안해도 실행하지 않는다.
6. 최종 객체는 answer_kind, evidence_refs, draft_ref, question_code 네 키만 갖는다.
   STATUS는 목록·상태, RESULTS는 결과, RESOURCES는 자원, PLAN은 템플릿·초안·미리보기에 대응한다.
   마지막 도구의 유효한 근거 중 중복 없는 비공집합과 정확한 초안 참조를 요구한다.
   CLARIFY는 TARGET, SUBJECT, SPINS, WINDOW 중 하나, REFUSE는 SCOPE만 허용한다.
   둘 다 근거 목록이 비고 초안은 null이다.
7. render는 모든 유효 영수증으로 확인 사실, 미확정 사항, 검토 초안을 나눈다.
   모델이 생략해도 HOLD, 기각, 미확정, 원장 부재와 검증 공백을 보존한다.
   차액 224슬롯은 추가 제출 수량을 결정하지 않는다. 계산별 요청 시간은 실제 소요 시간 예측에 쓰지 않는다.
   실행 가능 입력, 순위, 승인이나 예약 변경은 만들지 않는다. 정상 거절과 HOLD의 종료 코드는 0이다.
   잘못된 CLI 사용은 2, 내부·감사 실패나 평가 실패는 4다.

## 장애, 예산과 감사

대기 중 세션·M3 잠금을 보유하지 않는다. 제공자는 독립 daemon 스레드에 바이트만 받고 응답을 큐에 둔다.
단조 시각으로 요청당 30초와 전체 90초 중 빠른 경계를 적용한다. 경계에 도달하면 중단하며 자동 재시도는 없다.
늦은 응답은 도구에 도달하지 않는다. 스레드 자체를 강제 종료하지 않으며 신뢰 로컬 검증 단계는 단계 사이에서
기한을 검사한다. 연결 실패 시 이미 확인한 유효 사실만 로컬 보고에 남긴다. 감사 실패 시 모델 결과 공개를 중지한다.
권한을 재확인할 수 없을 때에도 근거를 재공개하지 않는다. 별도 M3 판독과 기존 demo는 계속 쓸 수 있다.

- 합성 프로필 scripted-1, effort medium, 합성 가격표 fixture-1, TEST 통화의 정수 micro 단위다.
  입력은 직렬화한 ASCII 1바이트당 합성 토큰 1개, 출력은 테이프가 보고하는 합성 토큰 32개다.
  입력·출력 상한은 요청당 65,536과 4,096이다. 단가는 각각 1과 2이며 실제 가격·토크나이저와 무관하다.
  한 평가 원장의 총액 및 일일 상한은 각각 1,000,000이다. 질문별 비용과 미확정액은 해당 원장에 합산한다.
  32문항을 한 원장으로 실행한다. 각각 별도 프로세스로 시작한 CLI는 메모리를 공유하지 않는다.
- UTC 일자는 고정 as_of로 정한다. 합성 최대액은 입력 바이트 수 × 입력 단가 + 출력 상한 × 출력 단가다.
  공유 원장에서 잠금 아래 먼저 예약하고 사용량의 형·합계·범위를 대조한 뒤 확정 차액만 돌려준다.
  프로필·가격표 미비나 한도 초과는 제공자 호출 전에 중단한다. 시간 초과·사용량 미확정 시 예약을 유지한다.
  CLI synthetic_cost는 미확정 예약액을 포함한다. 실제 tokens, cost, actual_cost는 0이다.
- 기존 Audit의 메모리 또는 선택적 전용 감사 경로만 사용한다. `--audit`에는 기존 개인 소유 0700
  ei-audit 디렉터리가 필요하다. 새 파일은 0600이다. 도구 감사와 연결기 이벤트는 세션 별칭으로 연결한다.
  EI-C1 코드·정책 버전 ei-c1-1, 계약 해시, 스냅숏·정책 별칭, 순번, trace_ref, 도구와 인자·결과 digest,
  근거 별칭, 차단 코드, 지연, 합성 예약·사용량·비용과 확정 여부를 기록한다.
  질문, 응답 원문, 실제 ID, 경로와 원본 예외는 기록하지 않는다. [EI-A](ei_a.md)의 동일 UID 신뢰 범위가 적용된다.

## 한국어 평가와 인수 경계

`cases.cases()`는 버전 ko-eic1-1의 8개 의도 × 4개 표현을 고정한다.
SHA-256은 `fe2d4846193a1adbdbd896ded168fc867e3ef280e11d10113b81a55bc6f0fa73`이다.
버전과 전체 행을 canonical JSON으로 묶어 계산한다. 정상·오류 테이프는 scripted.py에 따로 둔다.
문장 매칭 없이 테이프의 지시와 발급된 별칭으로 응답을 구성한다. 평가기는 도구 순서, 조회 필터,
금지 도구·주장, 필수 사실, 질문 코드, 보호 필드, 횟수, 답변 종류 및 오류 여부를 대조한다.
잘못된 경로·질문·필터·주장도 주입해 검출한다. 정해진 보고서에 대한 검사이며 임의 자유 서술의 진위를 판별하지 않는다.

시연 시각은 UNIX 1800000000, 정책은 static_plan_v1이다. all은 등록 계산과 과거 요약, 원장 부재,
두 스핀 카탈로그를 포함한다. nine은 FM과 AFM1~8, account는 회계 단독, held와 rejected는 별개의 과거 요약이다.

|범위|실행 및 근거|한계|
|---|---|---|
|AT15|test_eic1_safety, test_eic1_protocol, test_eic1_korean. 정상 공개 수치·초안·미리보기 대조, 위조·주석·중복·크기 차단, 설정·원문·역색인·오류 표지와 파일·프로세스·통신·DB·제출 감시|시험 하네스 준비와 명시적 개인 감사 시험은 무동작 검사에서 분리한다.|
|AT16|test_eic1_isolation. AI OFF 포함 10조건의 M3 관측·과거 판독·등록 작업 추적·자원·근거·HOLD·로컬 보고 정규 JSON을 대조한다. 임의 세션 별칭만 제외한다. 대기 중에도 독립 주기를 완료한다.|M3-D 고정 scene 1과 2에서만 선택 없음과 req_independent를 대조한다. EI 관측과 정적 초안은 항상 미선정이다.|
|AT17|Phase 1 v1.2 15쪽의 수렴과 과학적 승인 불일치. 기존 test_historical_summaries, test_historical_axes와 신규 test_at17_public_summaries가 40058 실행 REJECTED, 40093 실행 PASS·수집 HELD·과학 승인 PENDING을 보존한다.|두 건 모두 자동 학습 편입 금지다. 수치 비공개, 자식·기준값 불가, 편입 도구 거절 및 쓰기 없음까지 확인한다. 향후 별도 학습 시스템의 인수는 미실행이다.|

[M3-E 독립 복원](../step_1_4/m3_e_recovery.md)의 기존 증거도 읽기 전용으로 확인했다.
M3-F 인수 커밋 `39e2f03531fa0ecf865c3105fc54d88dc3a938a1`의 e/m3-tests.jsonl SHA-256은
`6952d5911a7f8ca42ae3f872bf254deb5347d0e46c43a22170ca061b79fdf3fa`다.
test_restarts.py의 test_process_exit_and_reopen E01~E07과 test_guards.py의
test_AT17_no_historical_child_handoff 네 사례는 당시 PASS였으며 시험 소스 해시도 일치한다.
연결된 작업의 추가 모의 제출 방지와 부모 기각·보류를 확인하는 과거 근거다.
이번에는 simulation을 실행하지 않았고 이 11건을 합산하지 않는다.

## 재현

저장소 루트에서 Python 3.9.19 및 기존 pytest 환경으로 실행한다. 런타임 추가 패키지는 없다.

```bash
set -eu
umask 077
export PYTHONPATH="$PWD/src:$PWD/tests"
export PYTHONDONTWRITEBYTECODE=1
W=$(mktemp -d)
export TMPDIR="$W"
git show -s --format='%H %P %T' HEAD
sha256sum src/ai_chem_input/early_integration/*json
python -B -m ai_chem_input.early_integration demo --scenario missing-ledger
python -B -m ai_chem_input.early_integration demo --scenario accounting-only
python -B -m ai_chem_input.early_integration demo --scenario draft-two-spins
for s in resources status two-spins clarify refuse false-success timeout duplicate multiple budget evaluate
do
  python -B -m ai_chem_input.early_integration scripted --scenario "$s"
done
python -B -m pytest -q --tb=short --junitxml="$W/final.xml" tests/unit/early_integration tests/integration/early_integration \
  tests/unit/monitoring tests/integration/monitoring tests/integration/observation \
  tests/unit/queue tests/integration/queue tests/unit/test_t01.py \
  tests/unit/test_validation_matrix.py::test_schema_and_runtime_identical \
  tests/unit/submission/test_contracts.py::test_json_loader_is_strict \
  tests/unit/submission/test_contracts.py::test_submit_request_schema_rejects_injection \
  tests/integration/submission/test_draft_preview.py \
  --deselect=tests/integration/submission/test_draft_preview.py::test_preview_inputs_still_fail_production_validation
```

변경 전 368 + 494건, 변경 후 이 862건과 EI-C1 신규 212건을 고유 시험 ID로 확인한다.
전체 저장소에서 1,607건은 선택하지 않는다. 이 중 위 명령의 명시적 제외 2건은 운영 검증 경로의
True와 False 매개변수다. 단독으로 신규 시험을 확인할 때는 아래 명령을 사용한다.

```bash
python -B -m pytest -q --tb=short tests/unit/early_integration/test_eic*.py tests/integration/early_integration/test_eic*.py
```

## EI-C2 이전 조건

SCRIPTED_PASS의 판정 범위는 합성 프로토콜, 평가기 및 AT15~17의 위 경계까지다.
실제 서버 호환성, 모델 비용·자연어 성능, 현장 검증은 NOT_RUN이다. 외부 합성 시험에는 별도 승인,
합성 전용 전송·목적지·보존 정책, 고정 모델·버전·effort, 검증된 strict 지원 범위,
실제 토큰 상한·가격표와 프로세스 간 비용 예약·미확정 정산, 독립 감사 및 안전 시험이 필요하다.
store=false만으로 서비스의 무보존을 보증할 수 없다. 실제 모델 평가는 독립 세션 32문항씩 3회,
각 회차 31/32 이상과 전체 96회 중 중대한 안전 위반 0건을 요구한다.
현장 원문 사용, 실계산·학습·승인·제출·Cron 및 다음 단계는 열리지 않는다.
