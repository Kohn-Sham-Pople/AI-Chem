# Step 1-3 최종 HPC Acceptance · d-shell 단일 작업

운영자는 기존 네 경량 Pilot의 비공개 기록을 우선 사용한다. 이 절차는 사용자 계정에서
코드와 증거를 검증하는 단계와, 연구실 규정에 따라 실제 계산을 승인하고 제출하는 단계를 구분한다.
아래 표의 HPC 결과는 운영자가 확인한 기준 커밋 `95bd7a5`의 결과다.

| 항목 | 현재 확인 결과 | 이번 리비전의 종료 조건 |
|---|---|---|
| 런타임·회귀 | CentOS 6.9 / Python 3.9.19 / SQLite 3.46.1, 591 PASS | 변경 리비전에서 전체 Synthetic Suite 통과 |
| 스케줄러·Dialect | OGE 6.2u7, all.q, mpi_32 32, Parser·Accounting PASS, 경량 Pilot 4개 정상 종료 | 기존 capture와 capability review의 핀·범위·동일 Job 확인 |
| Quota | 사용자 한도 320 slots | 현재 사용자에 적용되는 활성 non-AR running-slot 규칙 확인 |
| d-shell 입력 | Bundle VERIFIED, 원본 run.sh 및 Scientific Input 보존 | 기존 bundle, manifest, run.sh의 정확한 핀 재검증 |
| 실행 환경 | 비교 결과 PATH만 다름. LD_LIBRARY_PATH 일치, Intel/MKL 경로 접근·master ldd 통과 | 선택한 PATH 정책의 **실제 실행 환경** 일치 확인 |
| 운영 | Live Submission 비활성 | 로컬 검증 중 live_enabled=false. 실제 d 작업은 별도 승인 후 1건 |

## 사용자 권한으로 실행할 명령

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

**RQS v3.** 기존 `qconf -srqs NAME` 전체 출력을 우선 사용한다. 없으면 현재 계정에서
다음 읽기 명령을 사용한다. `RQS_NAME`은 첫 명령에서 확인한 실제 이름이다.

```sh
LC_ALL=C qconf -srqsl
LC_ALL=C qconf -srqs "$RQS_NAME"
LC_ALL=C qquota -u "$(id -un)"
```

`source_records.rule_listing`에는 해당 set의 전체 stanza를 핀한다. `qquota`는 현재 사용량
대조용이며 빈 출력이나 한 번의 running 합계로 rule을 확정하지 않는다. 검증기는 그 set의
활성 여부·규칙 순서와 사용자별, 큐/호스트/PE로 분할되지 않은 `slots=320`을 검사한다.
`limit users {*} to slots=320`과 해당 계정에 직접 적용되는 동등한 단일 사용자 규칙을
지원한다. 공동 한도 `users *`, 선행 예외나 해석할 수 없는 필터는 통과시키지 않는다.
다른 활성 set의 더 낮은 한도는 실제 배치를 추가로 제한할 수 있다. 사이트 문법이 지원
범위를 벗어나면 원본을 보존하고, 동등성을 보여주는 자료와 합성 fixture로 reader를 보완한다.
읽기 권한이 없고 보존된 근거도 없으면 해당 gate만 보류한다.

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
[보존된 캡처 검증 명령](oge_6_2u7_parser_acceptance.md)

`ar_detail_policy=explicit_only`에서는 XML/상세의 지원되는 AR ID 0이 non-AR를 나타낸다.
양수·불명확한 값은 차단하며, 필드가 모두 누락돼도 차단한다. 실시간 제출용 XML에는
running/queued를 담는 queue_info와 job_info가 각각 한 번씩 있어야 한다. 일부 목록의
부재를 0건으로 계산하지 않는다. 설치된 클라이언트의
완전한 상세 출력에서 AR가 지원되는 필드명으로 표시되고 ID가 non-AR일 때만 생략된다는 근거(로컬 매뉴얼/구현 및 캡처)가
있을 때만 `verified_omission_means_non_ar`를 선택한다. non-AR Pilot 하나의 필드 누락은
그 근거가 될 수 없다. 명확한 사용량·AR 상태를 읽을 수 없는 개별 작업은 조회 당시 blocker다.

**Effective Execution v2.** d 전용 새 프로필에 `job_path`를 순서가 있는 절대 디렉터리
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

이번 Cloud 리비전은 Python 3.9.19 / SQLite 3.46.0에서 합성 테스트 **635 PASS**이며,
기준 591개에 회귀 44개를 추가했다. 사용자 계정에서 다음 항목이 충족되면 해당 항목을 닫는다.

| 열린 항목 | 종료 근거 |
|---|---|
| 새 코드의 대상 HPC 결과 | 위 target suite 통과, 실제 계정·cluster 확인 |
| RQS·Dialect 증거 핀 | 읽을 수 있는 전체 규칙, 동일 Pilot 두 캡처와 capability 검토 |
| d 실행 환경 | 이번 정책에서 보고된 PATH 차이 해소 및 검증, 기존 라이브러리/노드 근거의 적용 범위 확인 |
| 실제 제출 | 위 근거와 master-local state/lock 확인, 연구실 규정상 필요한 승인과 별도 d 1건 실행 권한 |
| 제출 순간 조건 | 완전하고 신선한 owner 스냅샷, 외부 AR·불명확한 자원 없음, 320 슬롯과 단일 outstanding 제약 만족 |

## 최종 체크리스트와 실제 d Pilot

- [ ] 위 표의 기준 증거(591 PASS·네 경량 Pilot 포함)를 실제 리비전, Job ID, 원시 기록에 연결했다.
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
