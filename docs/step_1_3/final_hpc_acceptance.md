# Step 1-3 최종 HPC 판정

**PASS — 제출 인프라와 node134의 단일 d-shell v9 실행 범위.** [최종 판정표](acceptance_matrix.md)의 S13-01부터 S13-18까지 18개 항목이 모두 통과했다. 필수 미해결 항목은 0개이며 **추가 HPC 명령은 없다.** 이전 제출, 수집, 비교 또는 회귀 절차를 다시 수행하지 않는다.

| 판정 근거 | 확인 결과 |
|---|---|
| 대상 리비전 | `324cee647bc1f8a45711b1c5ea344ab992ace0a6` |
| S13-15 | 명시적으로 승인된 직접 실행 명령, 고정 환경, Bash와 MPI 실행 경로를 node134에서 확인했다. 일반 스크립트 모드와의 동등성은 미확인이다. |
| S13-16 | CentOS 6.9, glibc 2.12, Python 3.9.19, SQLite 3.46.1. [두 번의 분리 회귀](target_regression.md)에서 정적 링크 2개와 나머지 1,526개가 통과했다. 실제 경량 작업, 40051 MPI 검증, RQS·Dialect 및 320슬롯 승인 내역을 근거로 삼았다. |
| S13-17 | [Job 40093](job_40093_closure.md)의 승인된 입력 번들, 명령, 영구 펜스, 작업 ID, 종료 증거와 오프라인 검증 결과가 일치했다. |
| 실행 관찰 한계 | 자연 종료 67건, 강제 정리 없음. MKL AVX2 매핑은 관찰 시점에 확인했다. 감독 프로세스 자체의 최종 OS 종료값은 독립적으로 측정하지 않았다. |
| 과학적 판정 | 출력과 SCF는 VERIFIED. Job 40058 실행은 REJECTED. 독립 기준 계산의 적격성과 자기 상태는 미확정이며 최종 과학적 승인은 PENDING이다. |

최초 제출 사양에서 S13-17의 목적은 승인된 검증 번들의 실제 제출이다. 독립 기준 계산이나 과학적 최종 승인은 인프라 종료 요건에 포함되지 않는다. 과학적 판정, 수집기의 HELD 상태, 영구 펜스와 기존 단일 작업 제한을 유지한다. 이 판정으로 Cron, 일반 운영 제출, f-shell, 후속 단계를 활성화하지 않는다.

<details>
<summary>이전 리비전의 준비 절차와 당시 미해결 사항 보관본 — 완료된 v9 작업에 재적용하지 않음</summary>

운영자는 기존 네 경량 Pilot의 비공개 기록을 우선 사용한다. 이 절차는 사용자 계정에서
코드와 증거를 검증하는 단계와, 연구실 규정에 따라 실제 계산을 승인하고 제출하는 단계를 구분한다.
아래 표의 HPC 결과는 운영자가 확인한 기준 커밋 `cdb6c7a`의 결과다.

| 항목 | 현재 확인 결과 | 이번 리비전의 종료 조건 |
|---|---|---|
| 런타임·회귀 | CentOS 6.9 / Python 3.9.19 / SQLite 3.46.1, 635 PASS | 변경 리비전에서 전체 Synthetic Suite 통과 |
| 스케줄러·Dialect | OGE 6.2u7, all.q, mpi_32 32, Parser·Accounting PASS, 경량 Pilot 4개 정상 종료 | 기존 capture와 capability review의 핀·범위·동일 Job 확인 |
| Quota | 단일 all.q, 명시된 예외 계정 160 slots, 나머지 사용자별 320 slots | 현재 사용자에 적용되는 활성 non-AR running-slot 규칙 확인 |
| d-shell 입력 | Bundle VERIFIED, 원본 run.sh 및 Scientific Input 보존 | 기존 bundle, manifest, run.sh의 정확한 핀 재검증 |
| 실행 환경 | 비교 결과 PATH만 다름. LD_LIBRARY_PATH 일치, Intel/MKL 경로 접근·master ldd 통과 | 선택한 PATH 정책의 **실제 실행 환경** 일치 확인 |
| 운영 | Live Submission 비활성 | 로컬 검증 중 live_enabled=false. 실제 d 작업은 별도 승인 후 1건 |

## 사용자 권한으로 실행할 명령

승인 필드가 null인 원본 초안은 [승인 전 preview](draft_preview.md)로 검사한다. 아래 acceptance 검사와 submit dry-run은 운영 Config 스키마를 충족하는 파일에 사용한다.

리포지터리 루트에서 승인된 로컬 Python을 `AI_CHEM_PY`로 지정한다.
`SUBMIT_CONFIG`와 `SUBMIT_REQUEST`는 비공개 저장소의 새 프로필 리비전 및 기존 d bundle을 가리킨다.
이 단계는 실제 qsub·VASP를 호출하지 않는다.

```sh
git rev-parse HEAD
PYTHONPATH=src:tests "$AI_CHEM_PY" -B tools/synthetic_smoke.py --require-target
PYTHONPATH=src "$AI_CHEM_PY" -B tools/check_submission_acceptance.py \
  --config "$SUBMIT_CONFIG" --request "$SUBMIT_REQUEST"
PYTHONPATH=src "$AI_CHEM_PY" -B -m ai_chem_input.submission submit \
  --config "$SUBMIT_CONFIG" --request "$SUBMIT_REQUEST" --dry-run
```

두 번째 Python 명령은 파일만 읽고 런타임·두 quota 정책·Dialect·bundle 및 실행 증거의
검사 결과와 현재 계정·qmaster 일치 여부를 개별 출력한다. 종료 코드 4는 해당 항목을 보완해야 한다는 뜻이다. 모든 항목이
PASS여도 `dispatch_allowed=false`, `live_admission=NOT_CHECKED`다. 실제 제출 시점의
스냅샷과 운영 승인은 별도로 검사한다. Dry-run의 `execution_blockers`도 확인한다.
명령 인수, 경로, 사용자명, 입력 및 원시 출력은 HPC 비공개 영역에만 보관한다.

## 증거 완성

세 증거 모두 `schemas/submission_v1/examples/`의 미완성 draft에서 시작한다.
`source_records`의 각 역할에는 기존 비공개 파일의 절대경로와 정확한 바이트의 SHA-256을 넣는다.
일반 파일을 사용하고 심볼릭 링크를 거치지 않는다. 예를 들어 `sha256sum -- "$CAPTURE"`로
각 파일의 핀을 확인한다. 관찰 일시·소유자·클러스터/epoch·어느 Pilot/노드/명령인지와
무엇을 확인했는지는 원래 기록에 연결한다. 서로 다른 근거가 필요한 필드에 한 결과를 복사하지 않는다.
규칙, 경로, 스크립트, 실행 옵션 또는 근거가 바뀌면 영향을 받는 증거만 재검토한다.

**RQS v3.** 운영자는 규칙을 캡처한 클러스터·cell·epoch 및 관찰 시각을 기록하고,
동일한 SGE 환경에서 전체 큐 목록을 독립적으로 캡처한다. 기준은 클러스터의 모든 큐를 열거하는 `qconf -sql`의 전체 stdout이다. 두 파일 모두 필터링하거나
편집하지 않는다. 기존 캡처도 이 조건과 현재 구성이 확인되면 재사용할 수 있다.

`LC_ALL=C qconf -srqsl`에서 실제 set 이름을 확인해 `RQS_NAME`으로 지정한다.
`EVIDENCE_ROOT`는 Git 밖에서 이미 사용하는 비공개 저장 디렉터리의 절대경로다.
리포지터리 루트에서 다음 명령으로 새 디렉터리에 읽기 전용 조회 결과를 보존한다.
조회 오류나 stderr가 있으면 캡처를 폐기하고 해당 출력으로 증거를 등록하지 않는다.

```sh
(
  set -eu
  umask 077
  CAPTURE=$(mktemp -d "${EVIDENCE_ROOT:?}/rqs.XXXXXXXX")
  printf 'Capture directory: %s\n' "$CAPTURE"
  LC_ALL=C qconf -srqs "${RQS_NAME:?}" > "$CAPTURE/rules.txt" 2> "$CAPTURE/rules.err"
  LC_ALL=C qconf -sql > "$CAPTURE/queues.txt" 2> "$CAPTURE/queues.err"
  test ! -s "$CAPTURE/rules.err"
  test ! -s "$CAPTURE/queues.err"
  PYTHONPATH=src "${AI_CHEM_PY:?}" -B tools/check_rqs_coverage.py \
    --rule-listing "$CAPTURE/rules.txt" --queue-listing "$CAPTURE/queues.txt"
)
```

검증기는 **첫 번째로 해당 사용자에게 적용되는 규칙**을 평가한다. 이번 현장 규칙에서
예외 계정은 160이 먼저 적용되어 `RQS_CAP_MISMATCH`(종료 코드 4)다. 다른 계정은
`users {*} queues all.q to slots=320`이 적용되고 전체 목록이 정확히 `all.q` 한 줄일 때
`rqs_coverage=PASS`(0)다. 다른 큐가 하나라도 있으면 이 규칙으로는 전체 320을 입증할 수 없다.
여러 큐에 각각 320을 부여하는 규칙도 사용자 합계 320으로 취급하지 않는다.
공유 사용자 한도, 큐 glob·host·PE·project 필터 또는 해석할 수 없는 선행 규칙은 보류한다.

PASS 출력의 `rule_listing_sha256`과 `queue_listing_sha256`는 검사한 두 원본의 해시다.
검토 권한자가 새 비공개 RQS v3 증거의 `source_records.rule_listing`에 `rules.txt`의
절대경로와 해시를, `source_records.queue_listing`에 `queues.txt`의 절대경로와 해시를
각각 `{"path": ..., "sha256": ...}` 형태로 등록한다. 이어서 해당 증거 자체의 해시와
경로를 새 프로필 리비전의 `scheduler_rqs_evidence`에 핀하고 위의
`check_submission_acceptance.py`로 확인한다. 기존 등록 리비전·승인 파일을 덮어쓰지 않는다.
큐 필터가 없는 기존 v3 규칙에서는 큐 목록 핀이 선택 사항이다. 사용하지 않을 때는
draft에서 `queue_listing` 키를 생략한다. 제출 전 검사는 핀된 바이트를
다시 읽으므로 클러스터 큐의 추가·삭제, rule/cell/epoch 변경이 있을 때는 새 캡처와
검토가 필요하다. 도구 자체는 승인 증거를 발급하지 않는다.

증거 범위는 `per_user_non_ar_cluster_wide`, `running_slots`, `pending_included=false`이다.
AR은 이 RQS의 적용 대상 밖이다. 운영자가 전체 클러스터에서 AR의 부재를 입증할 필요는 없다.
Controller는 고정 argv와 검토된 defaults/JSV 경로로 non-AR 작업만 제출한다.
두 번의 owner-wide 관찰에서 외부 AR는 차단하고 상태 불명·잘린 출력·모르는 자원량도 차단한다.
관찰된 non-AR pending/held/error를 포함해 `S_seen + S_unseen + S_requested <= 320`과
outstanding 1개를 모두 만족해야 한다. 예를 들어 Running 256 + Held 32 + 요청 32는 경계값이고,
Held가 33이면 차단한다. 외부 제출자는 마지막 snapshot 직후 AR 작업을 낼 수 있다.
따라서 이 결과를 모든 제출자·AR를 포함한 전역 원자적 한도 보증으로 해석할 수 없다.

**Dialect v2.** `source_records.detail`과 `accounting`은 기존 **동일 Pilot**의 qstat -j와
qacct 원문이다. `capability_review`에는 설치 버전, 승인된 절대 client 경로·qmaster aliases,
owner 전체 active-state 가시성(사용자 qstat 기본 필터 포함), 요청 슬롯 상한, 시간대·전체 이름,
-clear와 현장 출력 형식의 근거를 연결한다. 검증기가 owner, full token/name, manifest 형식,
job ID, PE/slots 및 제출 시각을 다시 대조한다. 기존 파서 확인 기록을 재사용한다.
[보존된 캡처 검증 명령](oge_6_2u7_parser_acceptance.md) · [동일 작업의 AR 판정과 PATH 재검증](dialect_v2_ar_policy.md)

`ar_detail_policy=explicit_only`에서는 XML/상세의 지원되는 AR ID 0이 non-AR를 나타낸다.
양수·불명확한 값은 차단하며, 필드가 모두 누락돼도 차단한다. 실시간 제출용 XML에는
running/queued를 담는 queue_info와 job_info가 각각 한 번씩 있어야 한다. 일부 목록의
부재를 0건으로 계산하지 않는다. 설치된 클라이언트의
완전한 상세 출력에서 AR가 지원되는 필드명으로 표시되고 ID가 non-AR일 때만 생략된다는 근거(로컬 매뉴얼/구현 및 캡처)가
있을 때만 `verified_omission_means_non_ar`를 선택한다. non-AR Pilot 하나의 필드 누락은
그 근거가 될 수 없다. 명확한 사용량·AR 상태를 읽을 수 없는 개별 작업은 조회 당시 blocker다.

**Effective Execution v2.** 작업별 TMPDIR가 PATH 앞에 붙은 경우에는 [원인 조사 및 기존 캡처 재검증 절차](dynamic_tmpdir_path.md)를 따른다. d 전용 새 프로필에 `job_path`를 순서가 있는 절대 디렉터리
배열로 등록할 수 있다. 원본 job의 **진입 시점**과 run.sh의 PATH 추가/재배열을 구분한다.
승인된 검색 순서, 디렉터리 소유권·쓰기 권한, 실제 mpirun 및 프로그램 해석 경로를 확인한다.
Controller가 동일한 단일 `-v` 인수에 두 identity 값과 `PATH=dir1:dir2:...`를 보낸다.
SGE client의 PATH와 별개이며 임의 env map, shell 확장 또는 `-V`를 추가하지 않는다.
빈 항목·상대 경로·점 경로·쉼표 등 해석이 모호한 값은 거부한다.
기존 script/manifest와 새 command-policy/client-env 핀은 [Runbook 3절의 읽기 전용 명령](runbook.md)으로 산출한다.

1. 보존된 기존 baseline과 후보의 **같은 실행 지점**(초기화 후 launcher 직전) 관찰에서
   `PATH_sha256`, `LD_LIBRARY_PATH_sha256`를 각각 추출해 두 JSON 파일로 보관한다.
   해시는 변수 값의 바이트에 대한 SHA-256이며 추가 개행·정렬·정규화가 없다.
   이미 측정한 digest도 측정 방법과 원본이 확인되면 재사용한다. unset과 빈 값은 구분하며,
   이번 d 환경처럼 LD_LIBRARY_PATH가 설정된 경우에만 이 비교를 사용한다.
2. `source_records.baseline_environment`와 `candidate_environment`에 각 파일을 핀한다.
   후보 JSON에는 실제 검토한 정책과의 대응을 보여주는 `command_policy_sha256`도 넣는다.
   PATH를 명시 전송할 때는 후보의 **job 진입 시점에 관찰한** `job_entry_PATH_sha256`도
   필요하다. 승인할 새 설정에서 계산한 예상 해시를 관찰값으로 기록하지 않는다.
   기존 probe의 cwd·script 치환과 실제 옵션·PATH 전달 방식이 후보 정책을 뒷받침하는지
   문서화한다. 일치하지 않는 예전 probe에 새 정책 해시를 붙여 승인할 수 없다.
3. `source_records.execution_review`는 위 두 기록의 관찰 위치·원래 캡처 핀, effective
   argv/defaults/JSV 및 non-AR, 실제 명령 경로, Intel/MKL 접근, library/ABI 및 노드 범위
   검토를 포함한 기존 또는 보완한 비공개 보고서다. `evidence_digest`는 이 파일의 해시다.
   master ldd 통과 사실은 master 근거로 기록한다. 실행 노드에 관한 판단은 해당 노드 관찰이나
   검증된 동일 배포 근거에 한정한다. d 검토를 f의 node127 변경 승인에 전용하지 않는다.
4. 검증기가 두 최종 환경 해시, 명시 전송한 진입 PATH, 검토 보고서 해시와 script/명령/
   client-env 핀을 대조한다. `approved_changes`는 산출한 변경 목록과 정확히 일치해야 하며
   명시적 PATH에는 `job_path_exported`가 포함된다. **현재 보고된 PATH 불일치는 미해결**이다.
   기존 네 Pilot 중 이 정책을 입증하는 기록이 있으면 그것으로 종결한다. 없으면 PATH 근거만
   OPEN으로 둔다. 추가 관찰이 꼭 필요할 때만 실제 권한 범위에서 그 한 항목을 검증한다.

실제 검토 권한을 가진 사람이 근거를 확인한 후에만 reviewer·실제 UTC 검토 시각·note와
확인된 필드를 채운다. 검증기는 자료의 무결성과 비교를 확인한다. 자료의 출처·현장
유효기간·승인자의 권한은 운영자가 확인한다. 별도 승인 규정이 있으면 담당 승인만 PENDING으로
남기고 개발·합성 회귀·파일 검증은 진행할 수 있다. 증거 JSON 자체의 해시를 새 프로필에
핀한다. 예전 승인자, TRUE 값, authorization hash를 복사해 이관하지 않는다.

## 남은 Blocker

기준 커밋 `96192b1`의 HPC 회귀는 **744/744 PASS**, 원본 초안은 `DRAFT_PREVIEW_VALID`, bundle은 PASS다. 현재 확인된 초안의 실행 blocker는 `EFFECTIVE_EXECUTION_UNVERIFIED`다. 작업 39343의 MPI 결과와 Pilot에 남은 조건은 [실행 체인 판정 및 최소 체크리스트](mpi_execution_chain.md)에 정리했다.

| 열린 항목 | 종료 근거 |
|---|---|
| RQS·Dialect 증거 핀 | 읽을 수 있는 전체 규칙과 큐 목록, 동일 Pilot 두 캡처와 capability 검토 |
| d 실행 환경 | 이번 정책에서 보고된 PATH 차이 해소 및 검증, 기존 라이브러리/노드 근거의 적용 범위 확인 |
| 실제 제출 | 위 근거와 master-local state/lock 확인, 연구실 규정상 필요한 승인과 별도 d 1건 실행 권한 |
| 제출 순간 조건 | 완전하고 신선한 owner 스냅샷, 외부 AR·불명확한 자원 없음, 320 슬롯과 단일 outstanding 제약 만족 |

## 최종 체크리스트와 실제 d Pilot

- [ ] 위 표의 기준 증거(635 PASS·네 경량 Pilot 포함)를 실제 리비전, Job ID, 원시 기록에 연결했다.
- [ ] 대상 HPC에서 새 리비전 회귀 통과. RQS v3·Dialect v2의 읽기 전용 검증 통과.
- [ ] d bundle과 보존된 원본 핀 일치. Effective Execution v2의 실제 PATH 비교 및 non-AR 검토 통과.
- [ ] 동일 master-local DB/lock/ledger·epoch 및 복구 상태 확인. 기존 intent·fence·receipt 확인.
      불확실한 제출은 같은 intent로 복구한다. DB·profile revision·token 초기화는 금지한다.
- [ ] 승인 전 Live 비활성. 사이트 규정과 사용자 지시에 해당하는 **실제 d 작업 1건** 승인을
      받았고 프로필 해시와 증거 핀·실제 bundle·queue/PE/slots·owner를 대조했다.
- [ ] 실제 Pilot의 제출 결과와 종료 후 scheduler identity/Accounting을 기록했다.
      job ID 부여, scheduler 종료, 과학적 수렴 여부는 각각 기록한다.

**승인 후에만 운영자가 사용할 명령**. 위 조건을 통과한 전용 live 설정이 있을 때,
검증한 같은 요청 파일로 한 번만 실행한다. 현재 검증 절차에서는 이 블록을 실행하지 않는다.

```sh
PYTHONPATH=src "$AI_CHEM_PY" -B -m ai_chem_input.submission submit \
  --config "$APPROVED_D_PILOT_CONFIG" --request "$SUBMIT_REQUEST"
PYTHONPATH=src "$AI_CHEM_PY" -B -m ai_chem_input.submission show \
  --config "$APPROVED_D_PILOT_CONFIG" --request-id "$SUBMIT_REQUEST_ID"
```

Timeout·uncertain·충돌이면 새 qsub 없이 기존 intent를 조회하고
`python -B -m ai_chem_input.submission reconcile --config "$APPROVED_D_PILOT_CONFIG" --intent-id "$SUBMIT_INTENT_ID"`
로 복구한다(`PYTHONPATH=src`, 같은 승인된 Python). weak/multiple identity는 수동 검토한다.
이 절차는 Cron이나 후속 stage를 활성화하지 않는다.

</details>
