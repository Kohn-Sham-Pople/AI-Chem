# 단일 노드 d-shell 실행 경계

이 리비전에서 사용할 수 있는 모드는 `single_node_d_hold_v1`이다. Controller는 이 모드를 선택한 프로필에서 실행 계획을 만들 수 있다. 작업 노드용 진입점은 SGE 할당과 실행 파일 탐색을 직접 검사하고 종료한다. 과학 실행으로 넘기는 경로는 닫혀 있다.

## 설정과 진입점

별도의 비공개 **초안 사본**에서만 `profile.controlled_boundary`를 추가한다. 이 객체는 `entry`와 `policy` 두 핀을 받는다. 각 핀은 실제 파일의 절대경로와 SHA256이다. `entry`는 정적 ELF 실행 파일이고, `policy`는 아래 스키마를 따르는 JSON 파일이다. 기존 요청과 초안, 격리된 Revision 2, 원본 bundle 및 승인 기록을 편집하지 않는다. 프로필 개정에 따라 필요하면 사본 요청의 프로필 참조도 맞춘다. 초안은 `live_enabled=false`와 null 승인 필드를 유지한다. [정책 스키마](../../schemas/submission_v1/boundary_policy.json)

정책에는 실제 커널 hostname 한 개, 작업 UID, SGE root/cell/arch, execd의 `active_jobs` 경로와 소유 UID, bundle 절대경로, manifest 및 원본과 동일한 script SHA256을 기록한다. 제출 프로필의 명시적 `job_path`와 정책의 순서를 일치시킨다. LD_LIBRARY_PATH의 전체 순서, 나머지 고정 환경값, 실행 파일별 정규 경로와 해시, loader 핀, 역할별 SONAME → 실제 파일 핀을 현장 자료에서 채운다. ssh/rsh의 null은 그 이름으로 선택 가능한 실행 파일이 없음을 검사한다. 알 수 없는 값을 추측해서 기입하면 안 된다.

검토 대상 명령 정책은 OGE 직접 바이너리 모드 `-b y -shell n`에서 시작한다. 시작 인수에 entry 해시, 정책 경로·해시, Controller token과 manifest 해시를 넣는다. 큐·PE·슬롯과 AR 금지 정책은 기존 Controller가 구성한다. 직접 바이너리 모드에서는 원본 script의 SGE 지시문을 읽지 않으므로 기존 실행 변경 분석과 site 옵션 검토가 계속 필요하다. 변경된 명령 정책에는 기존 명령용 Evidence를 전용할 수 없다. [명령 구성](../../src/ai_chem_input/submission/sge.py)

진입점을 빌드할 때 대상 노드와 호환되는 C 컴파일러·정적 libc와 검토된 절대경로가 필요하다. 아래 두 변수에는 심볼릭 링크가 없는 실제 설치 경로를 지정한다. 빌드 산출물은 개인 임시 디렉터리에 둔다.

```sh
build_dir=$(mktemp -d) || exit 1
cc -std=c99 -Wall -Wextra -Werror -static \
  "-DBOUNDARY_PYTHON=\"${BOUNDARY_PYTHON:?}\"" \
  "-DBOUNDARY_SOURCE=\"${BOUNDARY_SOURCE:?}\"" \
  tools/boundary/entry.c -o "$build_dir/ai-chem-boundary" &&
readelf -lW "$build_dir/ai-chem-boundary" &&
sha256sum "$build_dir/ai-chem-boundary"
```

`BOUNDARY_SOURCE`는 `ai_chem_input` 패키지가 들어 있는 디렉터리다. 실제 entry, 인터프리터, 표준 라이브러리와 확장 모듈, 검증기 코드와 스키마에는 작업 계정이 교체할 수 없는 검토된 배포본이 필요하다. 배포본 전체와 로드 경로의 보호는 현장에서 확인해야 한다. 개인 빌드 결과만으로는 이 조건이 성립하지 않는다. 진입점에는 PT_INTERP와 PT_DYNAMIC이 없어야 한다. 진입점은 잡 환경을 관측값으로 분리한 뒤 고정된 Python을 `-I -S -B`로 시작한다. 따라서 운영자의 `PYTHONPATH`에 의존하는 Python 확장은 이 진입점의 의존성을 충족하지 않는다. 사용자 권한에서 사용할 수 있는 보호된 배포가 없다면 해당 단계는 PENDING이다. [네이티브 진입점](../../tools/boundary/entry.c)

## 노드에서 수행하는 검사

1. 실제 UID, hostname, cwd와 token을 확인한다. 잡 환경을 작업 UID가 쓸 수 없는 execd의 `active_jobs/<job>.1/config` 및 `pe_hostfile`과 대조한다. 잡 ID·소유자·이름·비배열 task·실행 파일·다섯 인수, 단일 호스트 `all.q` / `mpi_32` 32슬롯이 일치해야 한다. 실제 spool을 읽을 수 없거나 형식이 다르면 중단한다.
2. `/tmp/<JOB_ID>.1.all.q`의 이름·소유권·모드, 그 안의 32줄 machines 파일과 할당 호스트를 확인한다. 검토된 고정 환경과 동적 잡 환경을 대조한 후 기존 bundle 검증기로 입력과 원본 script 핀을 확인한다.
3. 관측한 PATH 전체 바이트를 Base64와 SHA256으로 남긴다. 정확히 한 개의 실제 TMPDIR와 콜론, 리터럴 승인 PATH가 그 순서대로 있어야 한다. LD_LIBRARY_PATH도 전체를 비교한다. 관측 순서와 제안 순서에서 mpirun, orted, qrsh, ssh, rsh의 첫 실행 후보와 경로 철자를 각각 확인한다. 절대경로의 vasp_ncl도 검증한다. 두 rsh 경로의 최종 링크 대상이 같아도 첫 후보가 바뀌면 `BOUNDARY_LOOKUP_CHANGED`로 중단한다.
4. 앞의 검사들이 통과한 경우에만 독립적인 자식 프로세스에 명시적 PATH를 설정한다. 핀으로 고정한 glibc loader의 `--list`로 orterun(mpirun), qrsh, orted, vasp_ncl의 초기 ELF 의존성을 검사한다. 승인된 디렉터리에서 확인할 수 없는 SONAME, 다른 hwcap 후보, 지원하지 않는 RPATH/RUNPATH, 다른 loader·파일 해시·해석 결과는 차단한다. 실제 도구를 실행하지 않는다. 이 검사는 이후 MCA 플러그인의 dlopen이나 rank의 실제 로드 결과까지 관측하지 않는다. [작업 노드 검증기](../../src/ai_chem_input/submission/boundary.py)

Python 검사기는 한 줄의 JSON으로 `check=REJECTED` 또는 `check=MEASURED`를 출력한다. 두 경우 모두 `scientific_gate=PENDING`, `dispatch_allowed=false`, 종료 코드 4다. `searches`에는 중단 전까지 비교한 경로가 들어간다. 라이브러리 확인을 끝낸 경우 역할별 결과도 들어간다. Python이 시작되기 전 실패하면 JSON이 없을 수 있으므로 해당 작업은 미검증으로 처리한다. 계획된 SGE 출력은 비공개 정책 파일과 같은 디렉터리의 `boundary-measurement.<token>.log`다. 정책 파일은 bundle 밖에 둔다. 출력은 원본 로그로 보관하고 기존 잡 Evidence에 덮어쓰지 않는다. 임의의 셸에서 모듈을 직접 실행한 출력은 출처를 증명하지 못한다.

## HPC에서 지금 가능한 재검증

저장소 루트에서 대상 Python과 선택한 비공개 초안·요청 경로를 사용한다. 첫 명령은 이전 확장 모듈 경로를 보존하고 대상 OS·Python·SQLite와 전체 합성 회귀를 확인한다. 두 번째 명령은 읽기 전용이다.

```sh
PYTHONPATH="$PWD/src:$PWD/tests${PYTHONPATH:+:$PYTHONPATH}" \
  "${AI_CHEM_PY:?}" -B tools/synthetic_smoke.py --require-target

PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}" \
  "${AI_CHEM_PY:?}" -B -m ai_chem_input.submission preview \
  --config "${SUBMIT_CONFIG:?}" --request "${SUBMIT_REQUEST:?}"
```

실제 프로필에 옵트인한 경우 preview에서 `execution_blockers`를 확인한다. 기본 차단 사유는 `BOUNDARY_HANDOFF_UNVERIFIED`이며 기존 미검증 항목도 남는다. 계획의 argv 또는 영(0) 토큰을 수동으로 제출하지 않는다.

## d-shell 1건까지 남은 조건

- **기존 기록부터 재사용한다.** 39330/39331에서 전체 PATH가 달랐고 39343은 node119에서 hostname 32개와 절대 qrsh 선택을 확인했다. `-catch_rsh`가 만든 TMPDIR/rsh는 이 검사가 중단될 구체적인 이유다. 현재 자료에 qrsh 실제 호출 여부는 기록되어 있지 않다. 같은 hostname 실험을 반복할 필요는 없다.
- **분기를 하나로 좁힌다.** 해당 설치와 단일 노드 토폴로지에서 기존 daemon map이 새 daemon 0개를 보이는지 확인한다. 실제로 agent를 호출하는 경로라면 부모·자식 경로, argv, 대상과 로드 파일을 확인한다. 이 근거로 rsh fallback의 도달 불가능성을 입증하거나, 사용되는 wrapper와 탐색 순서를 실행 시 강제하는 방식을 확보해야 한다. 이 버전은 이름이 바뀌면 무조건 중단한다.
- **경계의 수명을 실행까지 연장한다.** 현장 OGE의 직접 바이너리 진입, 읽기 가능한 보호된 spool, 보호된 코드 배포를 확인한다. 원본 run.sh·shell·helpers·machinefile과 사용되는 라이브러리/MCA 구성은 검증 후 launcher 또는 rank가 열 때까지 동일해야 한다. 작업 계정이 다시 쓸 수 있는 파일·디렉터리에 대한 순간 측정만으로는 이 조건을 충족할 수 없다. 읽기 전용 스냅샷이나 동등한 강제 수단을 해당 실행 단계에서 검증하고, 실제 도달하는 역할별 로드 경로를 baseline과 연결해야 한다. 현재 구현에는 이 인계 단계가 없다.
- **현장 확인이 더 필요할 때** 기존 기록에 없는 항목만, 별도 허용된 비과학 진단에서 측정한다. 실제 할당에서 native entry로 시작한 기록, execd/accounting identity, 원본 stdout과 배포 핀을 연결해 보존한다. 종료 코드 4는 의도된 중단이다. 사용자 권한으로 확인할 수 없는 전제는 미해결로 기록한다.
- **파일럿 판정.** 위 조건을 강제하는 인계 구현과 실패 테스트가 갖춰진 이후, 범위를 고정한 Effective Execution 검토와 현장의 실제 1건 승인이 필요하다. 기존 RQS·Dialect·AR·320슬롯 admission·identity·dispatch fence를 모두 통과한 Controller 경로만 사용한다. 이번 릴리스에서 과학 PATH 복원과 d-shell 제출은 PENDING이다.

사용자 소유 Python만 제공되는 환경의 배포 판단, SQLite 격리 확인 명령 및 별도 과학 인계 설계는 [단일 사용자 배포 결정](user_deployment.md)에 정리했다.
