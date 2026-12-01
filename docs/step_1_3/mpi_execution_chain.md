# d-shell MPI 실행 경로 검토

**최종 Controller dry-run은 진행할 수 있다. d-shell Pilot의 Effective Execution v2 판정은 PENDING이다.** 작업 39330과 39331은 PATH 비교를 입증했다. 실제 MPI 에이전트의 선택이나 VASP 실행을 보여 주는 기록은 이번 검토에 제공되지 않았다.

## 현장 근거의 범위

| 구분 | 운영자가 확인한 사항 | 판정 |
|---|---|---|
| PATH 바이트 | 후보 PATH는 정확히 `/tmp/39331.1.all.q:`와 baseline PATH의 연결이다. 원본·생성 d-shell run.sh 해시가 일치한다. | 전체 PATH는 다르고 접두어 뒤 바이트는 동일하다. 전체 측정값을 보존한다. |
| 실행 파일 탐색 | `all.q`의 tmpdir는 `/tmp`이고 prolog·epilog·starter_method는 NONE이다. `mpi_32`의 `startmpi.sh -catch_rsh $pe_hostfile`은 작업 TMPDIR에 SGE wrapper를 가리키는 `rsh` 링크를 만든다. `mpirun`은 `orterun` 링크이고 조사한 orterun·vasp_ncl·wrapper의 소유자와 모드는 root:0755다. | 실제 설치에서 scratch가 실행 파일 탐색에 영향을 줄 수 있다. 대상 파일의 소유권만으로 먼저 발견되는 이름, 링크 교체 가능성, 실행 노드에서의 대상과 라이브러리를 확정할 수 없다. |
| 과학 실행 | 두 환경 probe가 종료됐고 원본 스크립트가 보존됐다. VASP는 실행하지 않았다. | launcher·rank·라이브러리의 실행 조건과 과학 결과에 대한 검증은 별도로 남는다. |

설치된 wrapper는 호출된 뒤 PATH에서 TMPDIR를 제거해 재귀를 피하며 `qrsh -inherit`를 지원한다. 이 동작은 자신보다 먼저 수행된 `mpirun`·에이전트 탐색에 소급되지 않는다. `control_slaves=TRUE`, `job_is_first_task=FALSE`, `allocation_rule=32`는 현장의 PE 설정이다. 실제 daemon map이나 실행된 자식 프로세스는 별도의 관찰이다.

## Open MPI 1.10.7의 선택 순서

검토 기준은 upstream 태그 `v1.10.7`, 커밋 `5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c`이다. 아래는 이 코드의 동작이며 현장 바이너리의 실행 추적은 아니다.

1. **컴포넌트 선택.** PLM은 사용 가능한 컴포넌트 중 하나를 선택한다. `plm_rsh`의 query는 Grid Engine RAS와 독립적으로 동작한다. 현장에서 `plm_rsh`가 보였고 `ras_gridengine`이 관찰되지 않았다는 사실만으로 선택 결과를 정할 수 없다. [PLM 선택](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/base/plm_base_select.c#L42-L74) · [RAS query](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/ras/gridengine/ras_gridengine_component.c#L108-L124)
2. **직접 qrsh 경로.** `disable_qrsh=false`이고 launcher 프로세스의 `SGE_ROOT`, `ARC`, `PE_HOSTFILE`, `JOB_ID`가 모두 존재하면 `qrsh`를 탐색한다. 이 조건은 환경변수의 존재를 검사한다. 파일 내용이나 실행 권한의 운영 승인을 뜻하지 않는다. 탐색 실패 시 이 query는 오류로 돌아가며 같은 query 안에서 SSH로 재시도하지 않는다. 성공하면 rsh 컴포넌트가 선택 후보가 되고, 실제 선택된 경우 초기화에서 다시 탐색한 뒤 `-inherit -nostdin -V`를 추가한다. 여기서 `-V`는 원격 daemon용 qrsh 인수다. [query](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_component.c#L253-L314) · [초기화](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_module.c#L189-L234)
3. **실제 경로 탐색.** 소스는 이름 `qrsh`와 탐색 함수의 작업 디렉터리 인수 `$SGE_ROOT/bin/$ARC`를 건넨다. OPAL은 프로세스 PATH를 순서대로 사용한다. PATH의 리터럴 `.` 자리에 그 디렉터리를 대입하고, `.`이 없으면 맨 뒤에 추가한다. 따라서 TMPDIR 등 더 앞선 디렉터리의 실행 후보가 선택될 수 있다. 일반 agent 탐색에는 현재 작업 디렉터리가 같은 역할을 한다. [에이전트 검색](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_component.c#L328-L377) · [OPAL 탐색 순서](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/opal/util/path.c#L173-L219)
4. **일반 ssh/rsh 경로.** Grid Engine 및 별도의 LoadLeveler 분기에 진입하지 않으면 설정된 목록을 왼쪽부터 탐색한다. 보고된 `ssh : rsh`에서는 `ssh` 이름의 전체 탐색을 먼저 끝낸다. 뒤쪽 PATH에 있는 ssh가 발견되면 앞쪽 TMPDIR에 rsh가 있어도 ssh가 선택된다. ssh를 찾지 못해 rsh를 탐색하는 경우에 TMPDIR/rsh가 선택될 수 있다. 이것은 연결 실패 시 다음 프로토콜로 재시도하는 순서가 아니다. `force_rsh=false`도 선택 결과를 알려 주지 않는다. 해당 upstream 리비전에서는 이 변수를 등록하지만 이 선택 분기는 읽지 않는다. [MCA 등록](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_component.c#L116-L128) · [목록 탐색](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_component.c#L328-L377)
5. **실행 여부.** 실제 원격 daemon 기동 시 자식은 저장해 둔 agent 경로에 `execve`를 호출한다. 반면 계산된 map에서 새 daemon이 0개면 이 기동을 건너뛴다. 32슬롯 할당만으로 어느 쪽인지 단정할 수 없다. 원격 기동 경로에서는 원격 셸과 prefix 설정에 따른 `orted` 탐색까지 포함한다. 이어서 rank 실행 파일에 절대경로를 사용하면 그 파일 자체의 PATH 탐색은 생략되지만 동적 라이브러리 해석은 남는다. [agent 실행](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_module.c#L722-L774) · [새 daemon이 없는 경우](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_module.c#L1076-L1092) · [원격 orted](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/mca/plm/rsh/plm_rsh_module.c#L466-L490) · [rank 실행 파일 검사](https://github.com/open-mpi/ompi/blob/5e373bf1fdc02114aed5f3cb4da1137e99d9ad9c/orte/util/context_fns.c#L104-L146)

## 남은 증거와 승인 기준

- **사용한 경로 한 가지를 식별한다.** 동일 설치·d-shell 실행 조건에 연결된 기존 사용자 소유 기록에서 실제 host/daemon map과 launcher를 확인한다. 새 원격 daemon이 없었다면 이를 보여 주는 map/launch 기록으로 원격 agent 항목을 닫을 수 있다. 원격 기동이 있었다면 선택한 PLM과 실제 agent의 절대경로·argv·대상 호스트를 보여 주는 기록이 필요하다. `orterun → qrsh`와 `orterun → rsh wrapper → qrsh`는 상위 프로세스와 argv로 구분한다. 후보 목록 출력이나 로그에 agent 이름이 없다는 사실만으로 실행 여부를 판정하지 않는다.
- **선택된 경로의 동등성을 확인한다.** baseline과 candidate에 실제로 쓰이는 launcher, 해당하는 agent/wrapper와 원격 daemon, 의도한 vasp_ncl 및 그 MPI/동적 라이브러리의 경로와 내용 핀을 관련 실행 노드 범위에서 대조한다. 기존 핀과 동일 배포 근거를 재사용한다. 해당 실행 구간 전체에 걸쳐 작업 계정이 선행 PATH 항목이나 링크를 통해 다른 코드를 선택하게 할 수 없는지도 확인한다. 한 번의 정상 실행 기록은 이 지속 조건까지 입증하지 않는다.
- **현재 v2의 판정을 적용한다.** launcher 지점의 전체 PATH·LD_LIBRARY_PATH와 명시 전달한 진입 PATH를 원래 규칙대로 검사한다. 실제 agent가 같아도 보고된 PATH 차이는 남는다. 기존 정책으로 승인하려면 검토된 실행 경계에서 기존 측정 조건을 모두 충족해야 한다. 동적 차이를 허용하려면 실행 파일 탐색을 보호할 수 있는 별도 정책 설계·검증·승인이 선행되어야 한다. 기존 캡처를 바꾸거나 진단 결과를 승인 필드에 옮기지 않는다. [동적 TMPDIR 정책](dynamic_tmpdir_path.md)

위 기록이 없다면 실제 agent와 실행 동등성은 PENDING으로 둔다. 이미 확인한 PE·큐 설정, 버전 목록, run.sh 해시, PATH 접두어를 다시 수집할 필요는 없다. 과학적 수렴이나 결과 재현성은 향후 승인된 계산의 별도 판정 항목이다.

## 최종 dry-run

프로필 승인란이 null인 경우에는 원본 파일로 [초안 preview](draft_preview.md)를 실행한다. 아래 두 명령은 운영 Config 스키마를 충족하는 경우에 사용한다.

현장 저장소 루트에서 `live_enabled=false`인 비공개 프로필과 기존 요청을 사용한다. 두 명령은 독립적으로 실행한다. 첫 검사의 종료 코드 4는 미해결 항목을 뜻한다.

```sh
PYTHONPATH=src "${AI_CHEM_PY:?}" -B tools/check_submission_acceptance.py \
  --config "${SUBMIT_CONFIG:?}" --request "${SUBMIT_REQUEST:?}"

PYTHONPATH=src "${AI_CHEM_PY:?}" -B -m ai_chem_input.submission submit \
  --config "${SUBMIT_CONFIG:?}" --request "${SUBMIT_REQUEST:?}" --dry-run
```

`DRY_RUN_VALID`는 제출 계획을 구성했다는 의미다. `execution_blockers`와 `dispatch_allowed=false`를 함께 읽는다. 운영용 d-shell 1건은 과학 실행 게이트가 해소되고 기존 RQS·AR·admission·fence 조건 및 현장의 별도 Pilot 승인이 충족된 뒤에만 진행한다.

**회귀 결과.** 기준 커밋 `fd732ed4def1c312deb01ddf87e40600794c9b78`에서 운영자가 보고한 HPC 결과는 723/723 PASS다. 이번 Cloud 전체 합성 회귀도 723/723 PASS였다(Python 3.9.19, SQLite 3.46.0). 변경은 검토 문서와 기존 runbook의 링크에 한정했다. 현재 증거로 실행을 허용하는 판정 규칙은 추가하지 않았다.
