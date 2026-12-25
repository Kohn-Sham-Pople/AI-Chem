# M3-B/C/D 합성 대기열 미리보기

기준은 `0d1ae18d145a33c0194112d99dd26264bf077c4b`의 [M3-A](m3_a_replay.md)다.
일반 사용자로 Python 3.9.19 표준 라이브러리만 사용한다. 운영 DB, 제출기, 계산 파일 또는 실제 승인과 연결하지 않는다.
한 주기의 결과는 메모리와 표준 출력에만 존재한다. 같은 입력을 두 번 평가해도 상태나 시도 횟수는 바뀌지 않는다.

## 바로 실행

저장소 루트에서 실행한다.

```bash
export PYTHONPATH="$PWD/src:$PWD/tests"
python -B -m ai_chem_input.queue preview --case tests/fixtures/queue/scene-5.json
```

종료 코드 0은 JSON 보고서 생성 완료를 의미한다. 입력을 읽을 수 없거나 지원하지 않는 최상위 형식은 2다.
한 묶음의 거절은 `registration`, 전체 보류는 `global_reasons`, 미선택은 `selected_request_id=null`과
`no_selection_reasons`에서 구분한다. CLI가 읽는 JSON은 최대 32 MiB이다.

## 여섯 장면과 그래프 두 장면

테스트 도우미만 새 임시 디렉터리에 합성 사례를 만든다. 그 뒤 각 CLI는 읽기만 한다.

```bash
(
  set -eu
  umask 077
  export PYTHONPATH="$PWD/src:$PWD/tests"
  demo=$(mktemp -d /tmp/ai-chem-m3-demo.XXXXXXXX)
  python -B -c 'from pathlib import Path; import sys; from queue_support import write_demo; write_demo(Path(sys.argv[1]))' "$demo"
  for name in scene-1 scene-2 scene-3 scene-4 scene-5 scene-6 graph-active graph-terminal
  do
    printf '%s\n' "$name"
    python -B -m ai_chem_input.queue preview --case "$demo/$name.json"
  done
)
```

| 장면 | 관측 슬롯 | 미관측 예약 | 신규 | 합계 | 미종결 Controller | 결과 |
|---|---:|---:|---:|---:|---:|---|
| 1 | 320 | 0 | 32 | 352 | 0 | QUOTA_EXCEEDED |
| 2 | 288 | 0 | 32 | 320 | 0 | req_independent |
| 3 | 256 | 32 | 32 | 320 | 1 | PILOT_LIMIT |
| 4 | 288 | 0 | 32 | 320 | 1 | PILOT_LIMIT |
| 5 | 256 | 0 | 32 | 288 | 0 | req_independent, child는 승인 대기 |
| 6 | 미상 | 미상 | 등록값 32 | 계산하지 않음 | 미상 | SNAPSHOT_INCOMPLETE |

graph-active의 독립 후보는 PILOT_LIMIT으로 보류된다. graph-terminal에서는 실행이 끝난
부모의 과학 판정이 PENDING이므로 waiting은 계속 대기한다. 두 합성 부모가 검증된 multi와
전달 파일이 정상인 sibling은 의존성을 통과한다. 우선순위가 높은 req_independent 한 건이
선택되므로 둘은 WAIT_ORDER다. broken의 손상 파일은 descendant까지 차단한다.
failed는 기각된 부모 때문에 차단되고 planned는 WAIT_INPUT이다.

graph-terminal의 multi 예산에는 정산된 실행 4건, 11,520 슬롯초, 500바이트가 있다.
미결 예약은 없다. 신규 수요 1건, 32 × 100초, 200바이트를 더하면 5/20건,
14,720/64,000 슬롯초, 700/4,000바이트다. 각 후보는 선택 전 동일한 기준 잔액과 대조한다.

## 입력 계약

[실행 가능한 JSON](../../tests/fixtures/queue/scene-5.json)과
[합성 자료 생성기](../../tests/queue_support.py)가 전체 예제다.
`schema_version=1`, `source=synthetic_queue`, `policy_version=m3-preview-v1`, `as_of`는 필수다.
시각은 Unix 초, 비용은 정수 단위로만 계산한다. 숫자 대신 bool을 받지 않는다.

| 입력 | 의미 |
|---|---|
| profile | 기존 프로필의 클러스터·epoch·owner·시간대·관측 정책과 단일 파일럿 설정. 기존 config schema에서 자원 범위와 1건 제한을 확인한다. live_enabled는 false다. |
| policy_evidence | 프로필 해시, RQS 원문, 전체 큐 목록, hard_cap, coverage_reviewed, all_active_states, requested_upper_slots를 담는 명시적 합성 근거다. 기존 check_non_ar_rule을 통과해야 한다. |
| batches[] | batch_id, revision, policy_version, approval, budget, nodes, edges. 전체 계획을 검증한 뒤 한 번에 등록한다. 같은 ID와 같은 내용은 멱등이다. 서로 다른 묶음 사이의 직접 간선은 지원하지 않는다. |
| approval | 합성 승인자·ID·버전·상태, consumed, 허용 프로필과 해시, valid_from 이상 valid_until 미만의 기간, plan_sha256. plan_digest는 승인 객체를 제외한 그래프, 우선순위, 예산과 입력을 묶는다. |
| nodes[] | node_id, calculation_id, stage_id, configuration_hash, method_hash, structure_sha256, atom_order_sha256, priority, sequence, resources, input_state, request, bundle. 전역적으로 구별되는 노드 ID를 사용한다. |
| resources / budget | queue, pe, slots, walltime_seconds, storage_bytes 요구량과 묶음별 jobs, slot_seconds, storage_bytes 상한. 신규 요구량과 승인 메타데이터, 프로필이 일치해야 한다. |
| edges[] | parent_node_id, child_node_id, protocol, version, artifacts, compatibility. 구조·원자 순서·방법 해시가 대상과 맞아야 한다. |
| ledger | intent_id별 M3-A synthetic_sge 입력. 아직 무장하지 않은 기존 행은 state=SUBMIT_PENDING, dispatch_fence=0 및 기존 intent로 표현한다. 새 실행 ID를 만들지 않는다. |
| summaries | HISTORICAL_SUMMARY 노드별 M3-A synthetic_summary. 일반 제출 원장이나 현행 예약으로 복원하지 않는다. |
| control | paused와 paused_restore, ledger_complete, ledger_consistent, receipts_consistent, consumed_approvals. 모르는 공유 상태는 전역 보류한다. |
| inventory | M3-A 관측 묶음에 complete 및 scope(cluster_id, cluster_epoch, owner, revision)를 추가한다. qstat 전체 XML, 각 작업 상세와 필요한 AR 보조 응답을 원문 해시와 함께 넣는다. 최초 조회 시작을 신선도 기준으로 삼는다. |
| settled | batch_id별 완료 run_instance_id에 귀속되는 jobs, slot_seconds, storage_bytes. 완료 실행별 한 번만 정산한다. 미결 실행은 등록된 요청량을 예약한다. 누락·중복 정산은 해당 묶음을 보류한다. |
| validations | 부모 노드별 별도의 합성 VALIDATED 기록. source, 상태·철회 여부·유효기간, decision_id, 실행 ids, calculation_key, review_sha256, profile_sha256, 프로토콜·버전 및 파일 근거가 필요하다. |
| artifact_refs | CLI 전용 합성 파일 ID 목록. case와 같은 디렉터리의 synthetic-artifacts/&lt;ID&gt;.fixture만 읽는다. ID 128개, 각 64 KiB 이하이며 심볼릭 링크를 거부한다. Python 호출은 같은 ID를 키로 가진 bytes 사전을 받는다. |

READY 노드는 등록된 요청 스키마와 합성 manifest 및 resolved 메타데이터를 사용한다.
기존 계산 키, 번들 위치 키와 요청 다이제스트를 다시 계산한다. 경로는 /SYNTHETIC/ 하위의
메타데이터다. POTCAR는 합성 해시 필드에만 등장한다. 실제 원본의 확인이나 실운영 권한 인증을 수행하지 않는다.
준비 중인 자식과 공개 요약은 request와 bundle을 null로 둔다. 같은 계산을 새 이름과 위치로
재등록해도 계산 키가 겹친다. 다른 자기 배열은 실제 configuration_hash와 단계 입력 해시로 구분한다.

## 판단과 한계

- 기존 replay 결과와 영수증, fence, 바인딩을 먼저 대조한다. 미확정 제출과 공유 충돌이 있으면
  관측을 보고하고 후보를 고르지 않는다. 기존 의도에 대한 새 시도는 없다.
- 의존성은 모든 부모에 대해 별도 기록을 대조한다. M3-A의 child_eligible은 변경하지 않는다.
  검토 해시와 실행 ID를 묶으므로 단순한 as_of 변경에는 새 검증 기록이 필요 없다.
  전달 파일은 CHGCAR 또는 WAVECAR라는 종류, 부모 실행 ID, 크기, SHA256, 프로토콜, 버전과
  호환성 메타데이터를 검증한다. 합성 바이트로 파일의 물리적 적합성을 입증할 수는 없다.
- 동일 PE 행은 한 번만 센다. 활성 상태와 요청 범위가 모순되거나 AR이 불명확하면 합산하지 않는다.
  외부 수요에는 대기, 보류와 오류가 포함된다. 원장과의 상계에는 기존 strong_candidate와
  별도의 ID·제출 시각 검증을 적용한다. check_admission에 명시적으로 as_of를 넘긴다.
- 배치 한도는 각각 확정 사용량 + 미결 예약 + 신규 요구량이다. 사용자의 non-AR 실행 상한과
  Controller의 보수적인 전체 슬롯 검사, 미종결 Controller 작업 제한, 호출당 선택 제한을 분리한다.
- 승인 우선순위 내림차순, 전역 등록 순번 오름차순, 노드 ID 오름차순이다.
  개별 예산 초과는 다음 독립 후보의 평가를 막지 않는다. 어떤 결정도 승인·소비·예약으로 기록하지 않는다.

## 출력과 후속 인터페이스

`from ai_chem_input.queue import preview` 후 `preview(case, artifacts)`를 호출한다.
Registry.register와 snapshot은 등록과 격리 복사, dependencies.evaluate는 부모별 근거,
resources.snapshot과 resources.resources는 자원 검사를 담당한다.

- cycle_id는 정책, as_of와 정렬된 입력 및 실제 제공된 파일 해시에서 결정된다.
  input_digest, profile_sha256, artifact_sha256, observed_at, evidence_refs와 observations를 함께 반환한다.
- ranked_candidates는 순서대로 정렬된 노드 ID다. decisions는 각 ID의 요청·계산 키, 기존 binding,
  순위, 부모별 근거, 입력, 승인, 예산, 자원, 사유와 재평가 조건이다. 검사를 건너뛴 값은 null이다.
- blocked와 global_reasons로 국소·전역 보류를 구분한다. resource_breakdown은 전체 관측을
  검증하지 못하면 null이다. budget_breakdown은 후보별 세 비용의 네 가지 항과 합계를 제공한다.
- selected_request_id는 0건 또는 1건이다. live_dispatch_allowed는 언제나 false다.
  M3-E가 재사용할 수 있는 것은 이 읽기 전용 인터페이스다. 저장소, 잠금, CAS, 원자적 인계,
  재시작 복원 및 실제 조회는 이 판정 범위에 없다.

## 검증 범위

AT01의 원자적 등록과 중복 거절, AT07의 예산과 슬롯 경계, AT09의 후보 변화,
AT10의 불완전 관측과 미관측 예약, AT11의 다중 부모와 독립 분기, AT14의 지연·실패 대응을
합성 사례로 검사한다. AT08은 미지원 입력, AT17은 공개 판정 보존 범위다. AT02, AT05,
AT12의 복원과 모의 인계, AT09의 실제 모의 인계, 실운영 조회는 실행하지 않는다.

테스트 도우미 queue_evidence는 pytest에서만 사용한다. 새 임시 디렉터리에 시험별 JSONL을 기록한다.
기대 assertion과 관측값, 코드 SHA, 환경, 입력과 프로필 해시, 관측 기준 시각, 시험 위치와
FakeScheduler 호출 수를 남긴다. 시각·프로필이 없는 순수 시험은 빈 목록으로 표시한다.
원문 입력을 받지 않는 시험은 시험 소스와 사례 ID를 해시한다. 비공개 운영 자료에는 사용하지 않는다.

```bash
(
  set -eu
  umask 077
  export PYTHONPATH="$PWD/src:$PWD/tests"
  M3_TEST_SHA=$(git rev-parse HEAD)
  export M3_TEST_SHA
  run_group() {
    TMPDIR=$(mktemp -d /tmp/ai-chem-m3-tests.XXXXXXXX)
    export TMPDIR
    printf '%s\n' "$TMPDIR/m3-tests.jsonl"
    python -B -m pytest -q --tb=short -p queue_evidence -o enable_assertion_pass_hook=true "$@"
  }
  run_group tests/unit/queue/test_registry.py
  run_group tests/unit/queue/test_dependencies.py
  run_group tests/unit/queue/test_scheduler.py
  run_group tests/integration/queue
  run_group tests/unit/monitoring tests/integration/monitoring
  run_group tests/unit/submission/test_contracts.py tests/unit/submission/test_oge62.py \
    tests/unit/submission/test_rqs_admission.py tests/integration/submission/test_service.py \
    tests/integration/submission/test_oge62_service.py tests/integration/submission/test_admission_inventory.py \
    tests/integration/submission/test_dialect_ar_policy.py
  run_group tests/integration/submission/test_rqs_service.py tests/integration/submission/test_queue_scoped_rqs.py
)
```
