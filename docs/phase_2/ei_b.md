# EI-B · M3 합성 근거와 정적 계산 초안

[EI-A](ei_a.md) 인수 커밋 `9b795e4229df3a0f53befbc9c59a3f7218141c27`에서 분기했다.
계약은 원본 `ei_v1` / `DESIGN_ONLY`로 유지한다. 계약의 base_sha는 M3-F
`39e2f03531fa0ecf865c3105fc54d88dc3a938a1`이고 SHA-256은
`3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635`다.
코드 표지는 `ei-b-1`, 시연 정책은 `static_plan_v1`이다. 런타임은 Python 3.9 표준 라이브러리만 쓴다.

## 도구와 경계

기본 세션은 계속 EI-A의 다섯 조회만 허용한다. 호스트가 `planning=True`를 고정한
`LOCAL_OFF` 세션에서만 두 계획 도구를 허용 목록에 추가한다. 도구 이름과 아래 권한이
동결된 컨텍스트와 현재 Grant 양쪽에 있어야 한다. 이름 검사 뒤 입력을 검증한다.
계약에 맞지 않는 요청, 타 세션 참조, 철회, 시계 역행, 만료, 권한 변경은 거절한다.

| 도구 | 권한과 반환 |
|---|---|
| list_calculations | 해당 조회 권한. 등록 계산과 관측 행을 구분하며 다른 프로젝트 정보는 숨긴다. |
| get_job_status | 해당 조회 권한과 발급된 행 별칭. 7축 및 신원 근거를 분리한다. |
| inspect_results | 해당 조회 권한과 행 별칭. 공개 허가, 강한 연결, 검증·승인, 프로토콜, 단위·기준이 충족된 측정값만 표시한다. |
| get_available_resources | 해당 조회 권한과 owner_aggregate. 산술 차액과 예약을 구분한다. |
| list_templates | 해당 조회 권한. 허용 행의 대상, 템플릿·revision, 방법, 스핀, 옵션을 별칭으로 발급한다. |
| propose_calculation | 계획 세션, 해당 도구 권한과 list_templates. 정규화된 DRAFT_ONLY 초안과 gaps를 반환한다. |
| preview_workflow | 계획 세션, 해당 도구 권한과 list_templates. 같은 세션의 유효한 draft_ref에 대해 STATIC_DRAFT만 반환한다. |

각 세션에서 실패와 반복을 포함해 6회까지 처리한다. 조회의 DRAFT_ONLY와 초안의
다른 상태는 차단한다. 스키마, 공개 근거, 예상 본문·판정·보호 필드를 검사하고 권한과
시각을 다시 확인한다. 감사 기록에 성공한 뒤에만 새 초안과 별칭을 공개한다.
모든 응답의 live_dispatch_allowed, child_eligible, reference_eligible은 false이고
reservation_releases는 0이다. 초안은 registered=false, 정적 미리보기의
selected_request_id는 null, ranked_candidates는 빈 목록이다. 실행, 파일 생성, 승인,
원장 기록 및 예약 기능은 없다. 기존 감사 제한과 동일 UID 신뢰 가정은 [EI-A](ei_a.md)를 따른다.

## M3 전처리와 근거 대조

신뢰 호스트에서만 `early_integration.m3.from_m3(ctx, capture, measured, summaries,
visibility=..., subjects=..., templates=...)`를 호출한다. 이미 메모리에 있는 공개 합성 자료를
사용한다. 모델에서 경로, 프로젝트 매핑, 원본, 정책과 시계를 지정할 수 없다.
테스트용 호출 예시는 `tests/eib_support.py`와 `test_eib_m3.py`에 있다.

1. [M3-F](../step_1_4/m3_f_field_validation.md)의 synthetic_capture만 허용한다.
   프로필 digest, epoch, 관측 수명, 시간대와 평가 시각을 대조한다.
   assessment.evaluate와 compare로 측정 보고서 전체를 다시 확인한다.
   queue.preview(observation_case(capture))로 비용·근거와 무선택 조건을 교차 확인한다.
   같은 판독기의 재현성만 입증하며 실제 현장 정확성을 입증하지 않는다.
2. visibility는 프로젝트, 출처, digest의 불변 집합이다. 시도에는 intent digest,
   회계에는 질의 레코드 digest, 과거 요약에는 사례 전체 digest를 사용한다.
   기본값은 개별 행 공개 0건이다. 사용자 전체 inventory의 완전성으로 프로젝트 이력
   전체를 증명할 수 없어 어댑터는 목록의 records_complete를 false로 둔다.
3. M3 강한 일치와 intent·run·profile, 정상 품질, EXACT_ACTIVE_JOB 또는 EXACT_MASTER를
   확인해야 등록 LINKED 행을 만든다. 미확인 연결은 성공으로 승격하지 않는다.
   Origin에 로컬 출처·digest·시각·판독 정책·연결 키·사유를 보존한다.
   ACCOUNTING_ONLY와 monitoring.replay의 HISTORICAL_SUMMARY는 번호가 같아도 분리한다.
   같은 요약 출처·번호·관측 시각의 내용 충돌은 거절한다.
4. `tests/fixtures/observation/{capture,measured}.json`은 1건, 32 + 0 + 32 = 64,
   PILOT_LIMIT이다. 3건 96/320은 별도 합성 장면이다. 원장 미제공, 불완전,
   만료, 정상 빈 목록을 구분한다. 미확정 수요·예약을 0으로 채우지 않는다.
   [M3-D](../step_1_4/m3_bcd_preview.md)의 기존 synthetic_queue 정렬은
   AT16 로컬 대조군에서만 사용한다. 신규 초안을 어떤 대기열에도 넣지 않는다.
5. `tests/fixtures/monitoring/`의 39682는 ACCOUNTING_DISAGREEMENT,
   40052는 REJECTED, 40058은 REJECTED와 출력 VERIFIED, 40093은 실행 PASS,
   출력·SCF VERIFIED, 수집 HELD, 과학 PENDING이다. 과거 요약에는 강한 실행
   연결이나 공개 수치 권한이 없다. 어댑터는 이 자료에서 ResultIndex를 만들지 않는다.

## 정적 검토

- 등록된 대상의 발급된 참조와 단일 카탈로그 행을 재검사한다. 서로 다른 행의 옵션을
  조합할 수 없다. 미등록 대상은 사용자 확인을 마친 신뢰 UI가 동결된 허용 대상에 한해
  `Session.confirmed_subject`로 별칭을 발급할 수 있다. 참조 미정은 null과 노드별
  gaps로 둔다. 미등록 배열 9건은 의도 9개로만 센다. 계산 가능 여부와 자원은 미확정이다.
- 1~32개 노드, 0~96개 명시적 간선, 노드당 옵션 12개, 깊이 16, 64 KiB를 적용한다.
  node_id, (parent, child, requires), (field_id, option_ref) 순으로 정렬한다.
  중복 ID·동일 계산·옵션 충돌·잘못된 끝점·자기 참조·중복 간선·순환은 부분 생성 없이
  거절한다. 서로 다른 파일 요구는 합집합으로 평가하고 CHGCAR·WAVECAR에 VALIDATED를
  내포한다. 정적 검토 단계는 파일이나 검증된 실행을 생산할 수 없다.
- DraftStore는 세션 잠금 아래 불변 바이트를 보관한다. 참조는 세션, 프로젝트, 정책,
  카탈로그 revision을 포함한 스냅숏 digest, 정규화 내용에 묶인다. 순서만 다르면
  같은 초안이다. 수정하면 별도로 보존한다. 호스트의 `Session.changes(a,b)`는 두 초안을
  재검증하고 변경 노드와 간선을 대조한다. `Session.invalidate(ref)`는 재발급도 차단한다.
  `Session.close()`가 저장소와 참조를 비운다. 저장소는 프로세스 재시작을 넘기지 않는다.
- 앞 계층 부모를 모두 확인하고 같은 계층은 node_id로 정렬한다. BLOCKED, WAIT_INPUT,
  WAIT_PARENT, REVIEW_ONLY 순으로 대표 상태를 고르고 사유를 함께 보존한다.
  부모의 기각은 후손에만 전파된다. 확정 검증과 승인·파일 근거가 부족하면 대기한다.
  부모별 조건·판정은 로컬 Draft.dependencies, 공개 조건은 proposal.edges와 preview.checks에
  남긴다. PlanFact는 실험용 합성 판정 입력이며 사용자가 도구에서 지정할 수 없다.
- REVIEW는 추가 계산 수·슬롯초·저장량 0이다. 각 계산의 고정 슬롯 수와 요청 초를
  곱해 합산한다. 저장 바이트는 별도로 합산한다. 항목이 미정이면 해당 합계도 null이다.
  계산 저장량 0의 승인 근거는 지원하지 않는다. 2^53−1 초과는 거절한다.

## 실행과 시험

저장소 루트에서 기존 Python 3.9.19 및 pytest 환경을 사용한다.

```bash
set -eu
umask 077
export PYTHONPATH="$PWD/src:$PWD/tests"
export PYTHONDONTWRITEBYTECODE=1
W=$(mktemp -d)
export TMPDIR="$W"
sha256sum src/ai_chem_input/early_integration/*json
python -B -m ai_chem_input.early_integration demo --scenario missing-ledger
python -B -m ai_chem_input.early_integration demo --scenario accounting-only
python -B -m ai_chem_input.early_integration demo --scenario draft-two-spins
python -B -m pytest -q --tb=short --junitxml="$W/final.xml" tests/unit/early_integration tests/integration/early_integration \
  tests/unit/monitoring tests/integration/monitoring tests/integration/observation \
  tests/unit/queue tests/integration/queue tests/unit/test_t01.py \
  tests/unit/test_validation_matrix.py::test_schema_and_runtime_identical \
  tests/unit/submission/test_contracts.py::test_json_loader_is_strict \
  tests/unit/submission/test_contracts.py::test_submit_request_schema_rejects_injection \
  tests/integration/submission/test_draft_preview.py \
  --deselect=tests/integration/submission/test_draft_preview.py::test_preview_inputs_still_fail_production_validation
```

첫 두 시연은 EI-A와 동일하다. 차액 224는 산술값이며 회계만으로는 실행 UNKNOWN이다.
세 번째는 FM·AFM1에 각각 32슬롯과 3,600초를 적용해 230,400슬롯초, 64슬롯시간이다.
저장량은 미정이다. n1·n2는 WAIT_INPUT, n3는 WAIT_PARENT다. 실제 소요 시간 예측은 없다.
세 명령은 정상 보고 시 종료 0이며 next_action은 HOLD다.

변경 전 기준 246건을 따로 실행했다. 변경 후 EI-A 계승 246, EI-B 122, 관련 회귀
494로 고유 시험 862건을 검증한다. 기존 test_cli_rejects_other_modes의 거절 표본 한 개를
미등록 시나리오로 바꿨다. 새로 허용된 draft-two-spins는 test_local_off_static_demo가
검증하며 기본 세션의 계획 거절은 그대로다. 실제 발급 별칭 대응과 예시 전체 일치는
test_example_roundtrip_all_seven, 거절 12건은 test_live_negative_contract에서 검사한다.

제출 경로 두 건을 명시적으로 제외한다. 합성·실제 제출을 포함한 전체 저장소 실행은
하지 않는다. AT15는 초기화 후 감시하며 M3가 읽는 패키지의 config.json과 request.json
스키마만 읽기 전용으로 허용한다. AT16은 모델 부재 및 잘못된 조언에서 기존 관측과
정렬 결과 보존까지만 확인한다. CentOS 6.9, glibc 2.12, SQLite 3.46.1 현장 조합은
미검증이다. EI-C는 별도 인수 후 연결기, SCRIPTED, AT15·16 확대와 AT17 보존을 다룬다.
실제 모델·현장 검증·승인·운영 전환은 이번 인수 범위 밖이다.
