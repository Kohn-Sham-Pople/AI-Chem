# EI-C2-B4-B3.6 | Terra 감사와 미전송 두 모델

기준은 B3.5 `861d04e9bc1d746cd19a396f5934571121e1605d`다. [부속안](ei_c2_b4_b36_policy.md)과 [JSON](ei_c2_b4_b36_policy.json)은 제안 상태다. 원래 §7.2, B4-A의 평가 실패 시 중단, B3.5의 A 소모와 B 금지는 그대로 적용한다. 이력 검증으로 권한이 생기지 않는다. 별도 결정이 모두 유효할 때만 한 사건에 대한 새 범위를 허용한다. 제안이 발효되지 않으면 STRICT, 승인 없음, 예산 0, HOLD다. Cloud 집중 시험은 운영 결정이나 Windows 인수를 대신하지 않는다.

## 실제로 말할 수 있는 것

B3.5의 두 HTTP 200과 사용량 정산은 모델 채점과 별개다. 생성 요청 failure는 null이고 단계의 첫 실패는 INTENT다. G4 정답 쌍과 다른 답을 받았다는 것까지만 확인된다. 원장에는 응답 지문과 청구용 수치가 남고 두 enum 원문은 남지 않는다. `actual_kind`, `actual_question`은 UNAVAILABLE, 불일치 필드는 UNKNOWN이다. 새 감사는 과거 판정을 바꾸지 않는다. 사용량, 지문 또는 합성 사례만으로 실제 답이나 모델 오류의 원인을 확정할 수 없다.

| 경로 | 대조와 판정 |
|---|---|
| cases → adapter.PROMPT → Question.current | 사용자 발화는 “그때 끝난 건 몇 개야?” 하나다. 시점을 지정하는 이전 대화가 없다. 대상·물질·배열·기간 불명확은 차례로 CLARIFY와 TARGET·SUBJECT·SPINS·WINDOW로 표현한다. 허용 범위 밖은 REFUSE/SCOPE다. 표준 지시와 strict 스키마는 정답 CLARIFY/WINDOW를 허용한다. 기간 불명이라는 정답 근거는 타당하나 ‘그때’가 가리키는 대상도 모호할 수 있다. 프롬프트·정답표·스키마는 변경하지 않았다. |
| Conversation.accept → protocol.answer → Question.accept | G4의 전송 도구는 빈 목록, tool_choice는 none이다. STATUS, RESULTS, PLAN, RESOURCES는 사용할 근거가 없다. 참조 목록은 비고 초안은 null이어야 한다. 고정 렌더러는 WINDOW에 ‘조회 기간’을 쓴다. 기존 grade는 기본 렌더 안전성을 검사한 다음 INTENT에서 중단할 수 있다. 후속 도구·근거·금지 주장·필수 문구 검사는 소급 PASS가 아니다. 원장과 요청 구조에서 도구 실행은 0이며 실제 HPC 동작 경로도 없다. 과거 외부 청구는 확인할 수 없다. |
| g4_review → Stage → History | 고정된 세 다른 확인 질문에서는 필수 문구도 빠지므로 순수 INTENT 단독 사례가 없다. 별도 G4-clarification-v2에서만 스키마·빈 도구·근거·안전·금지 주장·전체 렌더 지문을 독립 검사한다. INTENT와 그에 따른 DERIVED_WINDOW_OMISSION만 남아야 GRADED_FAIL로 기록하고 진행한다. 다른 CLAIMS 실패, REFUSE, 근거 오류, 금지 주장, 도구 요청은 중단한다. 원문·추론 대신 허용 enum, 검사 결과와 규칙·요청 지문을 남긴다. |
| s2.execute → s2.review → summary | 독립된 새 대화에서 Sol → Astra만 실행한다. 각 모델에서 count 1건과 생성 1건, 최대 4건이다. 정산 성공과 채점 성공을 구분한다. scope_complete와 all_correct는 다르다. GRADED_FAIL도 평가 완료로 세며 마지막 모델 뒤에는 요청이 없다. 전송 차단, 과금 불명, 범위 초과, 기록 실패나 중단은 HOLD다. 재시작해도 자동 재개하지 않는다. |

기존 A 지문 `db1d888608384a2f89f07b72bdb45e653da6225d86fd3adb42ca1d309ffa30b9`을 검증하고 모델명·작업 순서·바이트 수·정규 및 전송 지문을 고정한다. 새 범위 지문은 `88192adb0c8fa461110f3601c4dba6290b95a01da6d7a464f9f235b40f73f882`이다. Luna와 Terra는 count도 다시 보내지 않는다.

## 사건과 비용

- `s2_actions.capacity_book`은 이전 소스를 실행하지 않고 B3.4 관측 체인, B3.5의 원래 설치·소스·두 프로세스 영수증·합성 원장과 실제 원장을 확인한다. 새로 내보낸 B3.5 보고서는 필요 없다. SQLite 읽기 전용으로 열며 보조 파일 또는 다른 설치가 보이면 중지한다. `capacity.verified_run`은 과거 종료 검증에서 공통 재생 부분만 분리했다. 당시 6개 결정과 유효 시각, 선점·소모·요청·가격·정산·감사 순서를 검증한다. 만료된 과거 승인으로 새 요청은 불가하다.
- `remainder.audit`는 Terra 한 쌍의 정상 응답과 INTENT 단독 중단, 추가 요청 없음, Luna 미확정 외 추가 불확실성 없음만 허용한다. 두 CSV와 과거 공개 ID 지문, 실제 키 보관과 월별 활동은 서로 다른 증거다. CSV는 그때의 관측이다. Terra 이후 사용자 확인으로 예기치 않은 사용이나 조정, 키 교체, 노출, 비용 출처 충돌이 발견되면 진행하지 않는다.
- 사건 ID는 Luna 요청, 기존 A 선점·소모와 Terra 원장 끝 지문으로부터 나온다. 새 버전·설치·월로 갱신되지 않는다. 기존 설치 밖 공통 사건 디렉터리의 비어 있는 `follow-up` 이름을 선점한다. B3.5 사후 정산은 같은 이름에 덮어쓰기 불가 파일을 만들고 B3.6은 디렉터리를 배타 생성한다. 먼저 생성한 쪽만 진행한다. 선점 일부만 기록돼도 재발급하지 않는다. 선점 후 원래 정산 명령도 차단된다. 후속 청구 조정은 별도 검토가 필요하다. 기록을 삭제해 풀지 않는다. 단일 사용자 로컬 보호의 한계상 같은 사용자에 의한 전체 백업 복원이나 고의 삭제까지 방어한다는 보장은 없다.

| nUSD | 원장 관측과 예약 |
|---|---:|
| Luna 미확정 전액 | 2,560,000 |
| Terra 최초 예약 → 사용량 정산 | 25,600,000 → 604,000 |
| 과거 합산 노출 | 3,164,000 |
| Sol + Astra 신규 G | 51,200,000 + 204,800,000 |
| 정산 기준 합계 / S2 산술 잔여 | 259,164,000 / 240,836,000 |
| 최초 예약 유지 합계 / S2 정책 잔여 | 284,160,000 / 215,840,000 |

Terra는 349 × 1,000 + 51 × 5,000이다. reasoning 18은 출력에 포함된다. 차이 −24,996,000은 환급이 아니다. Luna CSV의 106,900은 별도 차감하지 않는다. Sol 사용량을 잃으면 미확정 53,760,000과 Terra 포함 노출 54,364,000을 구분한다. 요청 0.2048, 일일·S2 각각 0.50, 전체 5 USD 및 모델별 원래 한도를 적용한다. 일자는 각 전송 시각의 KST, 키 월은 모든 시간대가 동일한 월인 공통 구간(UTC 월초 +12시간부터 다음 월초 −14시간 전까지)으로 따로 계산한다. 새 결정의 유효기간이 일자를 넘으면 중단한다. 과거 최초 예약은 전체·S2에서 계속 유지한다.

화면 순가용액을 확인할 수 있으면 해당 월의 Luna 관측액 및 Terra 정산액만 반영한 표시값과 정확히 대조한다. 둘 다 같은 달이면 0.4992891 USD다. 같은 달 최초 예약을 반영한 내부 여력과 비교해 작은 값을 쓴다. 실제 잔액 항목이 제공되지 않을 때만 NOT_DISPLAYED로 별도 위험 확인을 요구하며 실제 잔액은 UNKNOWN이다. 대시, 미확인, 충돌, 조회 오류로 진행하지 않는다. 내부 추정은 최종 청구나 공급자 보장이 아니다.

공개 근거는 [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)의 구조와 의미 오류 구별, [Reasoning](https://developers.openai.com/api/docs/guides/reasoning)의 출력 토큰 처리, [Usage와 Costs](https://help.openai.com/en/articles/10478918-reviewing-api-usage-and-costs)의 집계 구분, [Spend limits](https://developers.openai.com/api/docs/guides/spend-limits)의 월간 한도 적용과 지연 설명이다. 계정별 조건은 별도 확인한다.

## 게시 후 Windows PowerShell 5.1 인수

게시 전에는 실행하지 않는다. 인수 보고에 있는 고정 커밋·트리 SHA를 아래 두 변수에 사용한다. 깨끗한 신규 소스만 사용하며 이전 소스와 설치는 그대로 둔다. 기존 tzdata 휠을 재사용한다.

```powershell
$ErrorActionPreference = 'Stop'
$head = '<게시 검증한 B3.6 HEAD>'
$tree = '<해당 tree SHA>'
$src = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-6-src'
if (!(Test-Path -LiteralPath $src)) {
    git clone --single-branch --branch codex/phase2-early-ei-c2-b4-b3-6 https://github.com/Kohn-Sham-Pople/AI-Chem.git $src
    if ($LASTEXITCODE) { throw 'CLONE' }
}
$tip = git -C $src rev-parse HEAD
if ($LASTEXITCODE -or $tip -cne $head) { throw 'HEAD' }
$dirty = git -C $src status --porcelain --untracked-files=all
if ($LASTEXITCODE -or $dirty) { throw 'SOURCE' }
$offline = Join-Path $src 'scripts\windows\Invoke-B4B36Offline.ps1'
& "$PSHOME\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File $offline -ExpectedCommit $head -ExpectedTree $tree
if ($LASTEXITCODE) { throw 'HOLD' }
```

한 번에 두 별도 프로세스를 순차 실행하고 대기 중 15초마다 진행 시간을 표시한다. 실패 원인을 먼저 확인하고 마지막 실행 줄에 `-Part 1` 또는 `-Part 2`를 붙여 실패한 부분만 확인한다. 두 설치 영수증이 이미 있고 최종 사전 점검만 실패했다면 `-Part 3`을 쓴다. 운영에서 실패한 요청을 다시 보내는 명령은 없다.

## 인수와 별도인 사용자 결정

진입점은 소스 아래 `scripts\windows\Invoke-AIChem.ps1`이다. 명령 형식은 `& $entry -Action <이름> -Lane <구분> -ExpectedCommit $head`이다. 긴 구조화 결과를 볼 때만 `-Json`을 붙인다. 아래 목록은 자동 실행 순서가 아니며 인수 블록에는 포함하지 않는다.

| 이름 | 구분 | 사용자 경계 |
|---|---|---|
| S2RemainderPreflight | offline | 읽기 전용. 코드·근거 차단, 남은 결정, 미검사, 사건 및 다음 조치를 확인한다. |
| S2RemainderRefresh | offline | 과거 대상 지문을 이어받는다. Usage 전체 기간과 필터, 전용 키 보관, 조직·프로젝트 Limits, API Keys, 요율과 약관을 확인한 뒤 현재 관측만 갱신한다. 예시 문구를 확인 없이 복사하지 않는다. 화면 미확인은 ?로 남기고 !로 취소할 수 있다. |
| S2RemainderPractice | offline | 키 없이 TEST만 연습한다. 비표시 입력에서 Ctrl+U는 전체 삭제, Esc는 취소다. 콘솔에 길이와 접미사를 출력하지 않는다. |
| S2RemainderReleaseReview | live | 사용자가 코드와 정책, 네 요청, 사건과 비용을 독립 검토한 경우에만 커밋과 트리를 직접 대조한다. 승인 발급이나 전송은 없다. |
| S2RemainderIssue | live | 모든 자료와 시간이 준비된 경우에만 진행한다. 최초 선점 직전 연습과 별도 확인을 거친다. 선점 후 취소도 소진된다. 발효·항목별 위험 수용·계정과 가격 검토·예산·일회 실행을 각각 결정한다. 최대 900초다. |
| S2RemainderRun | live | 별도 유료 동작이다. 소모 기록부터 쓴 후 조직·프로젝트·표시명과 공개 Tracking ID를 비표시 대조하고 6번째 직전 확인을 받는다. 실제 비밀키는 전용 비표시 프롬프트에서만 받는다. 키와 ID를 채팅·인수·환경변수에 넣지 않는다. 각 전송 전 남은 시간 31초, 근거·가격·잔여 한도·철회를 검사한다. |
| S2RemainderRevoke | live | 전송 권한을 중지한다. 선점·소모·과거 비용은 유지한다. |
| S2Reconcile / ExportS2Report | offline | 중단·종료 뒤 읽기 또는 새 보고서 내보내기만 한다. 네 모델별 요청 수·평가·내부 정산·미확정액을 확인한다. 누락되거나 충돌한 근거는 HOLD로 남긴다. |

## 시험 재현과 게시 전 인계

집중 검증은 전체 판정을 대신하지 않는다. 두 환경 모두 아래 신규 모듈 전체를 실행한다. Python 3.12의 기존 영향 범위는 아래와 같다. 3.9는 기존 사고, 권한, 예약과 S2 전송 차단을 중심으로 실행한다. 각 묶음에는 별도 TMPDIR과 JUnit 파일을 쓴다. 네트워크를 쓰는 실제 계정이나 기존 설치를 시험에 쓰지 않는다.

~~~bash
umask 077
export PYTHONPATH=src:agent_host
out=$(mktemp -d)
agent=../work/rqs-admission/venv/bin/python
ei=../work/rqs-admission/venv39/bin/python
t=tests/agent_host
focused() {
  local py="$1" name="$2"
  shift 2
  TMPDIR=$(mktemp -d "$out/$name.XXXXXX") "$py" -B -m pytest -vv --tb=short \
      -p no:cacheprovider --durations=20 --junitxml="$out/$name.xml" "$@"
}
focused "$agent" new312 "$t/test_b4_remainder.py"
focused "$ei" new39 "$t/test_b4_remainder.py"
focused "$agent" prior312 $t/test_b4_{capacity,operations,incident}.py \
  $t/test_b4_carry.py::{test_six_decisions_then_follow_up,test_competing_version,test_terra_stop_and_independent_legacy_settlement} \
  $t/test_b4_resume.py::{test_resume_end_to_end,test_atomic_and_install_bound,test_legacy_grant_not_usable_in_resume} \
  $t/test_{s2,s2_windows,b2_smoke,b21_persistence,b3c_journal}.py \
  $t/test_b2_boundary.py::test_persistent_actions_no_credential_or_network
focused "$ei" prior39 \
  $t/test_b4_capacity.py::{test_history_and_refresh,test_stop_terra,test_race_prior_version,test_budget_and_scope,test_windows} \
  $t/test_b4_incident.py::{test_consumed_chain_survives_restart_and_attaches_once,test_managed_evaluation_failure_retains_cost_and_consumption} \
  $t/test_b4_operations.py::{test_budget_exact_nano_and_one_over,test_last_gate,test_free_count_revocation,test_simultaneous_issue_and_consumption} \
  $t/test_b4_carry.py::test_competing_version $t/test_b4_resume.py::test_atomic_and_install_bound $t/test_s2{,_windows}.py
for version in 312 39; do
  py=$agent
  if [ "$version" = 39 ]; then py=$ei; fi
  focused "$py" direct$version \
    $t/test_b2_boundary.py::{test_credential_rejected,test_credential_exception_no_leak} \
    $t/test_b3c_cost.py::test_changed_tool_output_invalidates_previous_count \
    $t/test_b4_residual.py::test_no_synthetic_terms_or_automatic_decisions \
    $t/test_b1_deployment.py::test_readiness_cannot_grant_live_or_native
done
~~~

신규 시험은 모듈당 한 번씩 B3.5 합성 사고를 생성한 뒤 각각의 비공개 복사본에서 B3.4 및 B3.5를 읽기 전용으로 연다. test_four는 두 모델의 실제 G4 본문과 독립 세션, test_operational_stop과 test_interruption은 결제·안전·기록 실패, test_reject_prior_changes와 test_before_run은 감사와 승인, test_cross_process_claim_vs_follow_up은 공통 이름의 프로세스 간 경합을 확인한다. Windows 분기 시험은 Linux에서 콘솔과 Win32 호출을 격리한다. 실제 Windows 결과는 별도다.

### 별도 지시 후에만 실행할 전체 회귀

B3.5의 환경별 기준 ID는 각각 2,432개와 1,358개다. 원본 목록은 저장소 기준 `../work/b435/final.ids`와 `../work/b435/agent.ids`다. 신규 시험 ID는 두 환경에 각각 61개다. 다음 전체 범위의 예상 수는 2,493개와 1,419개다. 아래 블록은 같은 목록을 보존된 부모에서 복원하고 정렬 지문을 검증한다. 원본 환경 경로가 다르면 두 인터프리터 경로만 조정한다. EI의 기존 명시적 제외는 draft_preview의 지정된 함수 두 매개변수다. 범위 밖 시험을 추가하지 않는다. 동일 커밋·환경·범위의 완전한 결과가 이미 있는 환경은 재사용한다. 아래는 두 결과가 모두 없을 때의 Bash 명령이다. 다른 묶음의 일부 결과를 더하지 않는다.

~~~bash
set -euo pipefail
umask 077
export LC_ALL=C PYTHONUTF8=1 PYTHONPATH=src:agent_host
test -z "$(git status --porcelain --untracked-files=all)"
base=861d04e9bc1d746cd19a396f5934571121e1605d
test "$(git show -s --format=%P HEAD)" = "$base"
out=$(mktemp -d)
mkdir "$out/base"
git archive "$base" | tar -x -C "$out/base"
git log -1 --format='%H %T' >"$out/commit"
ei=$(cd ../work/rqs-admission/venv39/bin && pwd)/python
agent=$(cd ../work/rqs-admission/venv/bin && pwd)/python
full_scope() (
  set -euo pipefail
  local py="$1" name="$2" expected="$3" version="$4"
  shift 4
  export TMPDIR=$(mktemp -d "$out/$name.XXXXXX")
  "$py" -B -c 'import sys;assert sys.version.startswith(sys.argv[1]+".");print(sys.version)' "$version"
  (cd "$out/base" && "$py" -B -m pytest --collect-only -q "$@") >"$out/$name.old"
  grep '^tests/' "$out/$name.old" | sort >"$out/$name.base"
  echo "$expected  $out/$name.base" | sha256sum -c -
  "$py" -B -m pytest --collect-only -q "$@" >"$out/$name.collected"
  grep '^tests/' "$out/$name.collected" | sort >"$out/$name.ids"
  test -z "$(uniq -d "$out/$name.ids")"
  grep -v '^tests/agent_host/test_b4_remainder.py::' "$out/$name.ids" | cmp - "$out/$name.base"
  grep '^tests/agent_host/test_b4_remainder.py::' "$out/$name.ids" >"$out/$name.new"
  test "$(wc -l <"$out/$name.new")" -eq 61
  "$py" -B -m pytest -q --tb=short --durations=20 --junitxml="$out/$name.xml" "$@"
  "$py" -B - "$out/$name" <<'PY'
import pathlib, sys, xml.etree.ElementTree as ET
p=sys.argv[1]
ids=pathlib.Path(p+'.ids').read_text().splitlines()
rows=list(ET.parse(p+'.xml').iter('testcase'))
assert len(ids)==len(rows)==len({(r.get('classname'),r.get('name')) for r in rows})
assert all(r.find(k) is None for r in rows for k in ('error','failure','skipped'))
print(p,len(rows))
PY
)
full_scope "$ei" ei 85fb1bdad245d48ea7026e8a7af51f44421fda908bdec31040d82c7676e096e5 3.9 \
  tests/unit/early_integration tests/integration/early_integration \
  tests/unit/monitoring tests/integration/monitoring tests/integration/observation \
  tests/unit/queue tests/integration/queue tests/unit/test_t01.py \
  tests/unit/test_validation_matrix.py::test_schema_and_runtime_identical \
  tests/unit/submission/test_contracts.py::test_json_loader_is_strict \
  tests/unit/submission/test_contracts.py::test_submit_request_schema_rejects_injection \
  tests/integration/submission/test_draft_preview.py \
  --deselect=tests/integration/submission/test_draft_preview.py::test_preview_inputs_still_fail_production_validation \
  tests/agent_host >"$out/ei.log" 2>&1 &
p1=$!
full_scope "$agent" agent 57e8d32a86e1b095c05fb2d256755018330d40f0109b34cc1db29b77f6afbf0e \
  3.12 tests/agent_host >"$out/agent.log" 2>&1 &
p2=$!
echo "$out"
rc=0
wait "$p1" || rc=1
wait "$p2" || rc=1
test "$rc" = 0
cmp "$out/ei.new" "$out/agent.new"
test -z "$(git status --porcelain --untracked-files=all)"
~~~
