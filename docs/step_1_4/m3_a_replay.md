# M3-A 저장 관측 재생

기준 커밋은 `b4150038b5d0fd3806e42f9fcc5ae5e3f238bf56`이다.
[Step 1-3 인수 판정](../step_1_3/acceptance_matrix.md)은 PASS/CLOSED로 유지한다.
이 모듈은 한 번에 한 의도 또는 한 공개 요약을 읽는다. 예약, 승인, 제출 및 파일 생성 권한이 없다.

## 실행

저장소 루트에서 Python 3.9.19와 표준 라이브러리를 사용한다. 기존 SGE 파서로 한국 시각을
읽으려면 로컬에 Asia/Seoul 시간대 자료가 있어야 한다. 없으면 UNKNOWN으로 남는다.

```bash
export PYTHONPATH="$PWD/src"
python -B -m ai_chem_input.monitoring replay --case tests/fixtures/monitoring/delayed.json
for job in 39682 40052 40058 40093
do
  python -B -m ai_chem_input.monitoring replay --case "tests/fixtures/monitoring/$job.json"
done
```

출력은 stdout에 정렬된 JSON 한 줄이다. 종료 코드 0은 보고서를 생성했다는 뜻이다.
판정은 JSON에서 읽는다. 읽기 실패, 잘못된 JSON, 지원하지 않는 버전이나 출처는 코드 2로 끝난다.
인자 오류는 argparse가 처리한다. 정상 형식에서 근거가 부족한 축은 UNKNOWN과 사유를 남긴다.

[실행한 입력 5개](../../tests/fixtures/monitoring/)와 [CLI 전체 출력](../../tests/fixtures/monitoring_outputs.json)을 함께 보관한다.
전체 출력 파일은 파일명에서 확장자를 뺀 키로 각 JSON을 묶었다. 통합 시험이 각 결과를 다시 직렬화하고 실제 stdout과 대조한다.

## 입력 계약 v1

공통 키는 정수 `schema_version=1`, `source`, `as_of`이다. 시각은 유한한 음이 아닌 Unix 초다.
SGE 원문 시각은 등록 시간대와 기존 날짜 규칙을 적용한다. 시스템 현재 시각을 참조하지 않는다.
CLI는 심볼릭 링크를 거부하며 최대 32 MiB의 일반 파일을 읽는다. 별도 경로를 따라가서 데이터를 보완하지 않는다.
해시는 소문자 SHA256이다. JSON 해시는 기존 `provenance.canonical`의 정렬된 ASCII 바이트를 사용한다.
스트림 해시는 줄바꿈을 유지한 UTF-8 원문 바이트에 적용한다.

### 일반 제출 기록

`synthetic_sge`는 합성 사례, `archived_sge`는 사용자가 준비한 기존 기록의 로컬 내보내기다.
[delayed.json](../../tests/fixtures/monitoring/delayed.json)이 완전한 형식 예다.
출처 표기와 같은 파일 안의 해시는 자체 일관성 검사다. 자료의 진위나 수집자의 권한을 독립적으로 증명하지 않는다.
비공개 내보내기를 저장소에 추가하지 않는다.

| 필드 | 근거와 규칙 |
|---|---|
| `profile` | 기존 프로필에서 id, revision, cluster_id, cluster_epoch, state_epoch, expected_owner(name, uid), cluster_timezone, max_queries, reconcile_grace_seconds, reconcile_max_observations를 가져온다. intent.profile의 대응 값이 일치해야 한다. |
| `submission.intent` | 기존 intent.json 객체를 사용한다. request 스키마, 프로필, owner, intent_id, run_instance_id, token, manifest_sha256, bundle_path, calculation_key, bundle_key, request_digest를 대조한다. 기존 번들 경로와 요청 다이제스트 계산을 재사용한다. 원본 입력을 열거나 calculation_key를 새로 발급하지 않는다. |
| `submission.dispatch_fence`, `armed_at`, `fence` | 무장값 1, 기록된 무장 시각과 기존 fence 객체가 필요하다. intent_id, request_digest, state_epoch를 대조한다. |
| `submission.receipt` | 있으면 result에 dispatch_result.json, sha256에 그 다이제스트, stdout과 stderr에 원문을 둔다. submission.command_digest는 기존 attempt의 값이다. schema, 의도 해시, 소유자, 프로필 범위, 실행 ID, 명령·cwd·manifest, 시각, 각 스트림의 크기와 해시, terse Job ID를 검증한다. |
| `submission.binding` | 있으면 intent_id, cluster_id, cluster_epoch, owner, job_id, qsub_time을 대조한다. 영수증 기반 바인딩에서 armed_at을 복사한 값은 실제 제출 시각과 분리한다. 영수증 또는 바인딩이 누락되면 해당 근거는 사용하지 않는다. |
| `observations[]` | 각 관측에 observed_at, profile_sha256, defaults, queries가 필요하다. defaults의 cell과 user는 두 qstat 기본 설정 파일의 기록된 내용이다. 파일 부재를 확인한 경우만 null로 표현한다. 키 누락은 확인 실패다. |
| `queries[]` | kind, args, started_at, finished_at, success, returncode, timeout, truncated, stdout, stderr, stdout_sha256, stderr_sha256를 보존한다. 스트림별 8 MiB 한도, 반환값 0, 명시적 성공, 시간 초과와 잘림 없음, 공백 외 stderr 없음이 필요하다. |
| 선택적 `review`와 `review_sha256` | 정확한 종료 관측에 연결할 기존 검증 기록이다. report의 ids 네 항목, profile_sha256, manifest_sha256, qsub_time, observed_at을 대조한다. 종료 이전이나 as_of 이후 검토는 적용하지 않는다. |

쿼리의 args는 실행 파일을 뺀 원래 인자 배열이다. 다음 문자열은 **기록 식별용**이다.
어느 것도 실행하지 않는다.

- qstat의 `-xml -s a -u OWNER` 전체 응답에는 queue_info와 job_info가 모두 있어야 한다.
  각 활성 작업에 `-j JOB_ID` 상세가 필요하다. AR 표식이 없으면 `-xml -j JOB_ID`의
  소유자, UID, 작업명, 제출 시각과 JB_ar를 기존 qmaster 판독기로 검증한다.
- qacct의 `-o OWNER -j SELECTOR`에서 SELECTOR는 알려진 ID 또는 바인딩 전의 전체 토큰 작업명이다.
  이후 강한 식별로 복원한 ID도 대조 가능하다. 정상 빈 응답은 대기다. 실패 응답은 UNKNOWN이다.
- 각 master와 PE task에 기존 SGE 필드와 hostname, end_time, failed, exit_status가 필요하다.
  배열, task 단독, 불명확한 AR, 모순된 종료값·시각·호스트를 허용하지 않는다. master의
  `arid undefined`는 기존 OGE 해석을 따른다. 마지막 줄바꿈까지 보존한다.
  task의 실패는 master의 0으로 덮지 않는다. PE 중복은 한 번만 센다.
- 조회 실패를 작업 실패로 변환하지 않는다. XML, 상세, 회계 간 식별 충돌과 활성·종료 동시 관측은 검토 대상이다.
  고정 32슬롯의 상세 요청을 직접 검증한다. 입장 제어용 슬롯 상한으로 상충하는 상세값을 가리지 않는다.

기존 검토 객체의 선택 항목은 `execution`, `output`, `scf`, `collector`, `scientific_gate`다.
execution의 PASS 재현에는 기존 disposition PASS, status EXITED, exit_status 0, cleanup REAPED,
양수 natural_waits, timeout false, forced_phase와 supervisor_failure의 명시적 null,
일치하는 정상 회계가 필요하다. waitpid_status가 있으면 독립 종료값과 대조한다.
강제 종료·시간 초과·신호와 회계 불일치는 각각 별도 사유 코드로 남긴다.
output은 VERIFIED, INVALID 또는 REJECTED, scf는 VERIFIED, NOT_CONVERGED 또는 REJECTED,
collector는 ACCEPTED, HELD 또는 REJECTED, scientific_gate는 PENDING, REJECTED 또는
기존 official_decision_id가 있는 APPROVED를 읽는다. 이 값은 입력 기록의 인용이다.
모듈은 승인 발행이나 승인권자 검증을 수행하지 않는다.

### 공개 요약의 합성 재생

`synthetic_summary`에는 `summary`와 `summary_sha256`만 추가한다. summary에는 job_id,
reference, observed_at, scheduler 및 알려진 검토 항목을 담는다. 시각은 합성 시험용이다.
일반 제출 원장과 섞지 않으며 원본 HPC 재생을 주장하지 않는다. 확인되지 않은 request, intent,
run ID와 profile은 null이다. 기존 예약을 만들거나 해제하지 않는다.

| 공개 근거 | 재현 범위 |
|---|---|
| [39682](../step_1_3/node134_final_review.md) | Bash waitpid 18688, 종료 73, 회계 0의 불일치. supervisor 자체 종료는 독립 관측 없음 |
| [40052](../step_1_3/open_d_pilot.md) | 시간 초과, 강제 정리, 실행 REJECTED |
| [40058](../step_1_3/open_d_pilot.md) | 실행 REJECTED, 출력 VERIFIED, 기존 collector HELD. 독립 reference 자격 없음 |
| [40093](../step_1_3/job_40093_closure.md) | Bash, launcher, 32 ranks와 추적 자식의 실행 PASS, 67회 자연 종료, 출력·SCF VERIFIED, collector HELD, 과학 판정 PENDING. 매핑은 표본 관측이며 supervisor의 OS 종료는 독립 관측 없음 |

## 출력 계약과 후속 소비

Python 인터페이스는 `from ai_chem_input.monitoring import replay` 후 `report = replay(case)`다.
반환값은 새 dict이며 보고서 전체에 공통으로 적용되는 근거를 최상위에 둔다.

- `schema_version`, `policy_version=m3-a-v1`, `source`, `input_sha256`, `profile_sha256`,
  `ids`(request_id, intent_id, run_instance_id, job_id), `as_of`, `observed_at`, `review_at`,
  `evidence_refs`가 일곱 축에 공통으로 연결된다. 원문, 실행 토큰과 개인 경로는 출력하지 않는다.
- `axes`의 submission, scheduler, execution, output, scf, collector, scientific_gate에는 각각 state와
  reasons가 있다. `unresolved`는 미확정 축 목록이고 `review_required`는 충돌·한도 등 검토 경보다.
  경보가 없어도 UNKNOWN을 성공으로 사용할 수 없다.
- `history`는 as_of까지 관측별 시각, 근거 해시, 상태와 사유를 시간순으로 제공한다.
  동일 조회 묶음은 시각 라벨을 바꿔도 한 번만 센다. 시작·종료 시각이 다른 새 조회는 별도 관측이다.
  `observation_count`는 누적 고유 횟수다. 식별 전에는 무장 시각부터, 식별 후에는 연속 미관측 첫 시점부터
  유예를 계산한다. 연속 미확정 횟수나 시간 한도에 도달하면 RECONCILE_LIMIT를 남긴다.
- `reservation`은 HOLD, TERMINAL_EVIDENCE_ONLY 또는 NOT_APPLICABLE이다.
  `release_eligible`은 일반 원장에서 정확한 종료 근거가 있는지 표시한다. 비정상 종료도 종료일 수 있다.
  실제 상태 변경은 없다. `child_eligible`, `reference_eligible`, `dispatch_allowed`는 항상 false이다.

delayed 사례의 as_of를 1794153166, 1794153175, 1794153186으로 바꾸어 메모리에서 평가하면
RUNNING → AWAITING_ACCOUNTING → TERMINAL 순이다. 마지막에도 execution은 UNKNOWN이다.

M3-B는 ids와 입력·프로필 해시로 연결하고 M3-C는 각 축과 미확정 근거를 따로 읽을 수 있다.
M3-D는 관측 범위와 시각, 예약 상태를 참고할 수 있다. 이 보고서는 신선한 자원 스냅숏이나 입장 허가를 제공하지 않는다.
대기열, 부모 판정, 후보 선택과 실제 전환은 이번 범위에서 구현하지 않았다.

## 회귀 실행

저장소 루트에서 pytest가 설치된 Python 3.9.19로 실행한다. 실운영 파일이 필요 없다.

```bash
(
  set -eu
  umask 077
  export PYTHONPATH="$PWD/src:$PWD/tests"
  TMPDIR=$(mktemp -d /tmp/ai-chem-m3a.XXXXXXXX)
  export TMPDIR
  python -B -m pytest -q --tb=short tests/unit/monitoring tests/integration/monitoring
  python -B -m pytest -q --tb=short \
    tests/unit/submission/test_contracts.py tests/unit/submission/test_oge62.py \
    tests/unit/submission/test_rqs_admission.py tests/integration/submission/test_service.py \
    tests/integration/submission/test_oge62_service.py tests/integration/submission/test_admission_inventory.py \
    tests/integration/submission/test_dialect_ar_policy.py
)
```

Cloud의 Debian 13, glibc 2.41, Python 3.9.19, SQLite 3.46.0, pytest 8.3.5에서
신규 133건과 관련 기존 합성 회귀 323건이 통과했다. 두 묶음 모두 실패와 건너뜀은 0건이다.
신규 재생 경로에서 감사 훅은 프로세스·소켓·SQLite 연결·파일 쓰기 이벤트를 차단하고
입력과 승인·fence 대역 파일의 내용, 모드와 수정 시각을 대조했다. 기존 회귀는 별도의 임시 합성 DB와
FakeScheduler를 사용한다. 실제 CentOS 대상, 비공개 HPC 자료, 실제 명령 및 전체 과거 회귀는 실행하지 않았다.
