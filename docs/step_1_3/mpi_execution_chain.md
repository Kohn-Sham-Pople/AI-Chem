# d-shell MPI 실행 경로 검토

**작업 39343에서 node119의 32-rank MPI 실행과 직접 qrsh 에이전트 선택이 확인됐다. d-shell VASP Pilot은 PENDING이다.** 아래 값은 운영자가 보고한 HPC 결과다. 원본 초안의 `DRAFT_PREVIEW_VALID`와 bundle 검증 PASS는 입력 검사 결과이며, 같은 preview의 실행 차단 사유는 `EFFECTIVE_EXECUTION_UNVERIFIED`다.

## 현장 근거의 범위

| 항목 | 관찰 | 판정 범위 |
|---|---|---|
| 전체 PATH | 작업 39331의 후보 PATH는 `/tmp/39331.1.all.q:`와 작업 39330의 baseline PATH의 정확한 연결이다. 원본·생성 d-shell run.sh 해시는 일치한다. | 전체 PATH 바이트는 다르다. 39343에 39331의 TMPDIR·PATH 측정값을 대입할 수 없다. |
| PE 시작 | 39343은 `all.q / mpi_32 / 32 slots`로 node119에서 실행됐다. `startmpi.sh -catch_rsh`가 실행되어 `TMPDIR/rsh` 심볼릭 링크가 생성됐다. | 이 링크는 이름으로 `rsh`를 찾는 분기의 후보가 된다. 39343에서 wrapper 호출 여부는 확인되지 않았다. |
| MPI rank 실행 | machinefile 32항목, 실제 `/bin/hostname` 출력 32개 모두 `node119`. Accounting `failed=0`, `exit_status=0`. | 이 작업의 단일 호스트 32-rank 진단 실행 성공. |
| 에이전트 선택 | Open MPI 1.10.7이 PLM rsh를 선택했고 선택 경로는 `/opt/sge/bin/lx24-amd64/qrsh`, 옵션은 `-inherit -nostdin -V -verbose`였다. | 39343의 선택은 확인됐다. 이 항목을 다시 조사할 필요가 없다. |
| 실제 에이전트 호출 | 제공된 선택 메시지와 rank 출력에는 qrsh 자식의 실행 기록이나 새 daemon 수가 없다. | 호출 여부는 미확인이다. 모든 rank가 한 호스트에 있었다는 사실로 호출 횟수를 정할 수 없다. |
| VASP 과학 실행 | `mpirun → orterun`이고 조사한 orterun·vasp_ncl·SGE wrapper는 root:0755다. 39343의 rank 프로그램은 `/bin/hostname`이다. | VASP loader·MPI·라이브러리 동등성, 과학 계산의 성공 및 수렴은 입증되지 않았다. |

`all.q`의 tmpdir는 `/tmp`이고 prolog·epilog·starter_method는 NONE이다. 대상 바이너리가 root 소유여도 앞선 디렉터리의 이름이나 심볼릭 링크가 가리키는 대상은 달라질 수 있다.

설치된 wrapper는 호출된 뒤 PATH에서 TMPDIR를 제거해 재귀를 피하며 `qrsh -inherit`를 지원한다. 이 동작은 자신보다 먼저 수행된 `mpirun`·에이전트 탐색에 소급되지 않는다. `control_slaves=TRUE`, `job_is_first_task=FALSE`, `allocation_rule=32`는 현장의 PE 설정이다. 실제 daemon map이나 실행된 자식 프로세스는 별도의 관찰이다.

## Open MPI 1.10.7의 선택 순서

검토 기준은 upstream 태그 `v1.10.7`, 커밋 `5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c`이다. 아래는 이 코드의 동작이며 현장 바이너리의 실행 추적은 아니다.

1. **컴포넌트 선택.** PLM은 사용 가능한 컴포넌트 중 하나를 선택한다. `plm_rsh`의 query는 Grid Engine RAS와 독립적으로 동작한다. 현장에서 `plm_rsh`가 보였고 `ras_gridengine`이 관찰되지 않았다는 사실만으로 선택 결과를 정할 수 없다. [PLM 선택](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/base/plm_base_select.c#L42-L74) · [RAS query](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/ras/gridengine/ras_gridengine_component.c#L108-L124)
2. **직접 qrsh 경로.** `disable_qrsh=false`이고 launcher 프로세스의 `SGE_ROOT`, `ARC`, `PE_HOSTFILE`, `JOB_ID`가 모두 존재하면 `qrsh`를 탐색한다. 이 조건은 환경변수의 존재를 검사한다. 파일 내용이나 실행 권한의 운영 승인을 뜻하지 않는다. 탐색 실패 시 이 query는 오류로 돌아가며 같은 query 안에서 SSH로 재시도하지 않는다. 성공하면 rsh 컴포넌트가 선택 후보가 되고, 실제 선택된 경우 초기화에서 다시 탐색한 뒤 `-inherit -nostdin -V`를 추가한다. 여기서 `-V`는 원격 daemon용 qrsh 인수다. [query](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_component.c#L253-L314) · [초기화](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_module.c#L189-L234)
3. **실제 경로 탐색.** 소스는 이름 `qrsh`와 탐색 함수의 작업 디렉터리 인수 `$SGE_ROOT/bin/$ARC`를 건넨다. OPAL은 프로세스 PATH를 순서대로 사용한다. PATH의 리터럴 `.` 자리에 그 디렉터리를 대입하고, `.`이 없으면 맨 뒤에 추가한다. 따라서 TMPDIR 등 더 앞선 디렉터리의 실행 후보가 선택될 수 있다. 일반 agent 탐색에는 현재 작업 디렉터리가 같은 역할을 한다. [에이전트 검색](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_component.c#L328-L377) · [OPAL 탐색 순서](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/opal/util/path.c#L173-L219)
4. **일반 ssh/rsh 경로.** Grid Engine 및 별도의 LoadLeveler 분기에 진입하지 않으면 설정된 목록을 왼쪽부터 탐색한다. 보고된 `ssh : rsh`에서는 `ssh` 이름의 전체 탐색을 먼저 끝낸다. 뒤쪽 PATH에 있는 ssh가 발견되면 앞쪽 TMPDIR에 rsh가 있어도 ssh가 선택된다. ssh를 찾지 못해 rsh를 탐색하는 경우에 TMPDIR/rsh가 선택될 수 있다. 이것은 연결 실패 시 다음 프로토콜로 재시도하는 순서가 아니다. `force_rsh=false`도 선택 결과를 알려 주지 않는다. 해당 upstream 리비전에서는 이 변수를 등록하지만 이 선택 분기는 읽지 않는다. [MCA 등록](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_component.c#L116-L128) · [목록 탐색](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_component.c#L328-L377)
5. **실행 여부.** 실제 원격 daemon 기동 시 자식은 저장해 둔 agent 경로에 `execve`를 호출한다. 반면 계산된 map에서 새 daemon이 0개면 이 기동을 건너뛴다. 32슬롯 할당만으로 어느 쪽인지 단정할 수 없다. 원격 기동 경로에서는 원격 셸과 prefix 설정에 따른 `orted` 탐색까지 포함한다. 이어서 rank 실행 파일에 절대경로를 사용하면 그 파일 자체의 PATH 탐색은 생략되지만 동적 라이브러리 해석은 남는다. [agent 실행](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_module.c#L722-L774) · [새 daemon이 없는 경우](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_module.c#L1076-L1092) · [원격 orted](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_module.c#L466-L490) · [rank 실행 파일 검사](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/util/context_fns.c#L104-L146)

## 동적 TMPDIR의 판정 규칙

현재 v2는 launcher 직전의 **전체** PATH와 LD_LIBRARY_PATH 해시가 각각 baseline과 일치해야 한다. 명시적 `job_path`를 쓰면 job 진입 시점의 PATH도 프로필 값과 대조한다. 진단 도구는 같은 측정 지점에서 독립적으로 확인된 job ID·queue·task·TMPDIR와 baseline 핀을 사용해 `candidate == observed_TMPDIR + ":" + baseline`을 바이트 단위로 검사한다. 정확히 일치해도 결과는 접두어의 설명에 한정한다. 실행 증거에는 두 원본 전체 해시와 순서를 유지한다. [현행 검증 코드](../../src/ai_chem_input/submission/evidence.py) · [진단의 입력과 출력](dynamic_tmpdir_path.md)

**향후 예외의 허용 범위**는 고정된 bundle·script·command policy·MPI 배포와 근거가 확보된 노드 및 토폴로지로 제한한다. 다음 조건을 **모두** 충족하고 실제 실행 시 그 범위를 강제할 수 있을 때만 별도 정책으로 검토한다.

1. 위의 단일 TMPDIR 관계와 출처를 검증한다. 누락·중복·추가 디렉터리, 순서 변경 또는 작업 간 캡처 혼용은 차단한다.
2. 원래 순서 그대로 첫 실행 후보를 비교한다. 셸이 찾는 launcher부터 선택된 helper, 실제 사용하는 daemon, rank 바이너리와 로더·라이브러리까지 승인된 경로·내용과 일치해야 한다. 명시된 절대경로와 PATH로 찾은 이름을 구별하고, symlink는 대상과 부모 경로까지 포함한다.
3. 그 조건이 최초 탐색부터 마지막 관련 자식 실행까지 유지됨을 입증한다. 예를 들어 선행 디렉터리·이름·링크를 작업 계정이 바꾸지 못하는 배포 통제가 있어야 한다. 동등하게, 검토된 실행 경계가 최초 PATH 의존 탐색 전부터 모든 관련 실행 경로를 고정할 수 있다. 관측 PATH 해시를 바꾸거나 사후에 접두어를 삭제하는 방법은 허용하지 않는다.
4. `all.q`에서 다음 배정 노드가 달라지거나 실행 전에 위 통제를 보장할 수 없으면 차단한다. 범위 이탈·불명확한 분기·증거 변경도 PENDING이다. node119 한 번의 결과로 전체 큐에 예외를 설정할 수 없다.

현재 자료로 종결할 수 있는 가장 좁은 항목은 **39343의 단일 노드 hostname 진단과 에이전트 선택**이다. 이후 작업에 대한 실행 승인은 부여하지 않는다. 따라서 v2의 승인 스키마·검증기·제출 경로를 변경할 근거가 없다.

## 단일 d-shell Pilot 전 최소 체크리스트

- [ ] **먼저 기존 기록으로 정책 경로를 결정한다.** 현재 v2를 사용하려면 같은 d-shell 실행 정책의 진입·launcher 측정값이 현행 비교를 통과해야 한다. 39330/39331의 불일치는 그 기록에 그대로 남긴다. 동적 접두어가 계속 필요한 경우에는 위 예외 조건을 실행 시 강제할 수 있는지부터 확인한다. 작업 계정이 선행 이름을 교체할 수 있고 이를 막을 통제도 없으면 여기서 중단한다.
- [ ] **해당 범위의 실행 체인만 보완한다.** 기존 39343 기록을 d-shell 후보의 설치·옵션·배정 범위와 연결하고 실제 `vasp_ncl` 및 launcher의 노드별 경로·내용·동적 라이브러리 핀을 baseline과 대조한다. 원격 기동 생략을 근거로 helper 검토를 제외하려면 해당 범위의 daemon map에 새 원격 daemon이 0개임이 나타나야 한다. 호출을 근거로 삼는 경우에는 기존 부모/자식 실행 기록에서 qrsh 경로·argv·대상을 확인한다. 두 종류의 증거를 모두 요구하지 않는다. 어느 쪽도 입증할 수 없으면 해당 분기는 미확인으로 둔다.
- [ ] **근거가 갖춰진 후에만 Pilot을 검토한다.** 원본 핀, 실행 정책과 노드 범위, 유효 실행 검토를 묶어 실제 권한자가 검토한다. 동적 예외가 필요하면 별도로 구현·회귀 검증한 후에만 사용할 수 있다. 기존 RQS·Dialect·AR·admission·dispatch fence 조건과 별도 1건 승인이 충족되어야 한다. hostname probe를 반복하거나 판정을 얻기 위해 먼저 VASP를 실행할 필요는 없다.

## 최종 dry-run

프로필 승인란이 null인 경우에는 원본 파일로 [초안 preview](draft_preview.md)를 실행한다. 아래 두 명령은 운영 Config 스키마를 충족하는 경우에 사용한다.

현장 저장소 루트에서 `live_enabled=false`인 비공개 프로필과 기존 요청을 사용한다. 두 명령은 독립적으로 실행한다. 첫 검사의 종료 코드 4는 미해결 항목을 뜻한다.

```sh
PYTHONPATH="${PWD}/src${PYTHONPATH:+:${PYTHONPATH}}" "${AI_CHEM_PY:?}" -B tools/check_submission_acceptance.py \
  --config "${SUBMIT_CONFIG:?}" --request "${SUBMIT_REQUEST:?}"

PYTHONPATH="${PWD}/src${PYTHONPATH:+:${PYTHONPATH}}" "${AI_CHEM_PY:?}" -B -m ai_chem_input.submission submit \
  --config "${SUBMIT_CONFIG:?}" --request "${SUBMIT_REQUEST:?}" --dry-run
```

`DRY_RUN_VALID`는 제출 계획을 구성했다는 의미다. `execution_blockers`와 `dispatch_allowed=false`를 함께 읽는다. 운영용 d-shell 1건은 과학 실행 게이트가 해소되고 기존 RQS·AR·admission·fence 조건 및 현장의 별도 Pilot 승인이 충족된 뒤에만 진행한다.

**회귀 결과.** 운영자가 기준 커밋 `96192b19119f4f322d0e6a86a63874778b3a667c`에서 확인한 HPC 전체 합성 회귀는 744/744 PASS다. 이번 문서 변경 후 Cloud 전체 회귀도 744/744 PASS였다(Python 3.9.19, SQLite 3.46.0). 기존 회귀는 정확히 하나의 TMPDIR 접두어가 확인돼도 제출 게이트가 차단되는 경우와, 쓰기 가능한 scratch의 실행 파일·링크가 launcher를 가리는 경우를 포함한다. [회귀 테스트](../../tests/integration/submission/test_hpc_acceptance.py)

## 단일 노드 경계 구현 후속

직접 바이너리 진입과 노드 측 탐색 검사가 추가됐다. 39343의 관측 범위와 현재 과학 실행 판정은 그대로다. 새 옵트인 모드의 정지 조건과 인계에 필요한 증거는 [실행 경계 운영 절차](controlled_boundary.md)에 정리했다.
