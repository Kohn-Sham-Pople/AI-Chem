# 단일 사용자 d-shell 인계 리허설

`single_user_handoff_v1`에서 SGE의 직접 바이너리 진입점은 부모로 남고, 격리한 자식이 노드를 검증한다. 부모에는 실제 `execve("/bin/bash", {"/bin/bash", "./run.sh", NULL}, envp)`가 구현되어 있다. **이 릴리스에서 이 호출을 허용하는 script SHA256은 저장소의 비과학 리허설 파일 한 개뿐이다.** 이 파일은 상태를 출력하고 73으로 종료한다. VASP bundle은 검증이 끝나도 4로 중단된다. Controller는 이 모드에 계속 `BOUNDARY_HANDOFF_UNVERIFIED`를 적용한다. [진입점](../../tools/boundary/handoff.c) · [리허설 원본](../../tools/boundary/rehearsal.sh)

## 요청 범위와 파일 배치

비공개 초안 사본의 `profile.controlled_boundary`에 `mode="single_user_handoff_v1"`과 실제 entry 및 policy의 경로·SHA256 핀을 넣는다. mode가 없는 기존 프로필에는 종전 strict 정책과 `BOUNDARY_SYSTEM_PRELOAD`가 적용된다. 새 모드의 policy는 전용 스키마를 따른다. `live_enabled=false`로 preview한다. [스키마](../../schemas/submission_v1/handoff_policy.json)

- 한 호스트·UID·SGE 설치·execd spool·d-shell bundle·manifest·원본 script·명시적 PATH와 라이브러리 순서에 결부한다. 절대경로·파일 해시로 실제 Python, 실행 셸, PE wrapper와 인터프리터, MPI 실행 파일, 가능한 ssh와 ELF 의존성을 고정한다. `shell`과 `executables.shell`은 동일 핀이다. ssh가 실제로 없으면 실행 파일과 closure가 모두 null이어야 한다.
- 배포판은 별도의 전용 source root에 둔다. `bootstrap_files`에 source root 안의 **모든 파일**과 Python이 사용하는 stdlib·확장·네이티브 의존성을 포함한다. Python 실행 파일은 `python` 필드로 따로 고정한다. 릴리스에는 불필요한 bytecode·빌드 산출물을 넣지 않는다. 실제 Python 초기 검색 경로, ELF interpreter·RPATH/RUNPATH, 시스템 기본 경로와 hwcap 후보도 검토한다. 고정 목록의 완전성과 사이트 loader를 신뢰할 수 없으면 배포를 보류한다.
- 사용자 배포와 과학 입력·기준 핀·로그를 분리한다. `log_dir`는 bundle/source 밖에 미리 만든 계정 소유 0700 디렉터리다. 부모가 `<token>.measurement`를 0600으로 한 번만 생성한다. 원본 bundle을 리허설 파일로 교체하지 않는다. 따로 구성한 비과학 bundle만 리허설에 사용한다.
- 목표는 한 계정의 협력적 작업에서 변경을 검출하는 것이다. 같은 UID의 악성 프로세스가 실행 중 파일·프로세스를 변조하는 경우까지 보증하려면 계정 외부의 통제가 필요하다. scheduler spool 및 사이트 실행 파일·라이브러리의 소유권·쓰기 권한은 사용자 릴리스와 별도로 검사한다.

## preload의 채택 조건

master의 `/lib64/libxtables.so.12.2` 매핑과 보고된 SHA256 `31d5cae7d2371c8ca91627888472025e1bba6d8c189c712641dcf461b18d1eb2`는 **master 관측**이다. 코드에 기본 허용값으로 등록하지 않았다.

1. 실제 대상 노드에서 `preload=null`은 설정 파일이 없거나 보호된 0바이트 파일일 때만 가능하다. 비어 있지 않으면 해당 노드에서 독립적으로 확보한 자료로 `preload` 객체 전체를 구성해야 한다. 사이트가 의도한 라이브러리인지, 검토 대상 셸·MPI·VASP에 적용되는 효과가 허용되는지도 확인해야 한다. 파일 이름과 해시만으로 이 판단을 내릴 수 없다.
2. `config`, `cache`, `maps`, `accounting`, `capture`는 따로 보관한 **원본 또는 추출 기록**의 경로와 SHA256이다. `library`는 실제 노드 파일의 핀이다. 지원하는 설정 문법은 정확히 하나의 정규 절대경로와 LF다. 추가 항목·별칭·주석 등 검토되지 않은 형태는 중단한다. `capture`는 실제 기록에서 추출한 JSON 객체로 `host, job_id, python_sha256, library_sha256, config_sha256, cache_sha256, maps_sha256, accounting_sha256`을 담는다. job ID는 문자열이다. qacct의 단일 정상 종료 summary가 호스트·작업 ID·소유자·all.q·mpi_32·32슬롯을 뒷받침해야 한다.
3. `maps`가 **그 작업의 같은 격리 Python 검증 프로세스**에서 나왔다는 출처를 보존한다. shell, cat 또는 master의 `/proc/self/maps`를 대신 보관하면 안 된다. 실제 validator와 같은 imports·bundle 검증을 거친 지점의 raw maps가 필요하다. 기록과 현재 실행 가능 매핑의 경로 집합, 장치번호·inode, 실제 파일 핀을 비교한다. preload, 실제 Python, ELF loader가 모두 포함돼야 한다. 다른 실행 파일 매핑이나 동일 경로의 교체는 중단한다. 사용자가 입력한 job ID만으로 원본 캡처의 출처가 보장되지는 않는다.
4. 정적 부모는 **동적 Python 시작 전** 대상 hostname, UID, 설정 원문·loader cache·preload 라이브러리 해시와 배포 파일 핀을 검사한다. 자식은 노드에서 실제 매핑을 대조한다. 과학 실행 환경의 LD_LIBRARY_PATH 및 원래 순서의 PATH로 수행한 역할별 loader `--list`에서도 고정된 preload가 정확히 한 번 해석되고 전체 초기 의존성이 맞아야 한다. 이 검사는 이미 신뢰하는 사이트 런타임을 대상으로 한다. 매핑 사후 검사는 미검토 네이티브 코드를 안전하게 시험하는 방법이 아니다. 후기 MCA dlopen과 실제 rank에서의 해석은 별도 현장 근거가 필요하다. [노드 검증기](../../src/ai_chem_input/submission/handoff.py)

## 노드와 부모가 검사하는 값

- 자식의 활성 환경은 `LC_ALL=C`와 `OBS_` 접두어로 전달한 관측값으로 구성된다. 고정된 Python을 `-I -S -B`로 시작한다. 자식은 execd의 config·PE hostfile, 커널 hostname·UID·cwd, job ID·token·manifest, 큐·PE·단일 호스트 32슬롯과 machines 32행을 대조한다. 기존 SQLite-free bundle 검증기가 원본 script와 입력을 검증한다.
- TMPDIR는 해당 job의 private scratch여야 하고 이 버전은 `machines`와 `rsh` 두 이름만 허용한다. 전체 PATH를 보존하고 검토한 기본 순서 앞에 실제 TMPDIR가 정확히 한 번 오는지 검사한다. 선행 `rsh`는 고정된 wrapper로 향하는 정확한 절대 symlink여야 한다. wrapper의 셔뱅·셸 핀과 다른 실행 이름의 첫 후보를 확인한다. 환경을 복원하거나 접두어를 지우지 않는다. preflight는 원래 SGE 지시문과 직접 바이너리 명령의 차이를 계속 분석한다.
- 자식은 stdin을 /dev/null로, 출력을 전용 로그로 연결한다. 검증 완료 상태와 전용 파이프에 기록한 token·정책·manifest·할당 파일 3개의 digest가 함께 필요하다. timeout(300초), 시그널, 다른 종료 코드, 누락/잘못된 응답은 모두 중단한다. 부모는 릴리스·preload·할당·wrapper 링크·의존성·bundle payload와 script를 다시 대조한다.
- 부모의 cwd·stdin/out/err·umask·rlimit·환경·시그널 disposition을 바꾸지 않고 같은 PID에서 셸로 인계한다. 직접 바이너리 모드는 원본 `#$` 지시문을 해석하지 않는다. 현재 모델은 배치 `/bin/bash ./run.sh`와 명시적 `-j y -o vasp.stdout`이다. 원래 shepherd가 spool 경로를 `$0`로 전달하거나 login shell, 다른 플래그·설정·리다이렉션을 사용했다면 동등성은 미확인이다.

## 지금 실행할 수 있는 HPC 검증

저장소 루트에서 다음 두 검사를 실행한다. 두 번째는 임시 디렉터리에서 실제 정적 부모를 컴파일하고 무해한 셸 스크립트만 실행한다. 전용 합성 validator와 링크 시점 소유권/preload 대역을 사용한다. 이 결과는 현장 preload 승인의 근거가 될 수 없다.

```sh
PYTHONPATH="$PWD/src:$PWD/tests${PYTHONPATH:+:$PYTHONPATH}" \
  "${AI_CHEM_PY:?}" -B tools/synthetic_smoke.py --require-target

PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}" \
  "${AI_CHEM_PY:?}" -B tests/native/handoff_smoke.py
```

대상 노드와 호환되는 C99 컴파일러와 정적 libc와 컴파일러 기본 런타임이 필요하다. Linux x86-64 부모는 커널의 `SYS_clock_gettime(CLOCK_MONOTONIC, …)`으로 300초 제한을 검사하며 시계 조회가 실패하면 인계를 중단한다. 파일 해시는 musl 1.2.5에서 가져온 FIPS 180-4 SHA-256 구현으로 계산한다. 네이티브 검사는 표준 벡터, Python hashlib 비교, 정적 ELF 세그먼트 검사와 기존 인계 시나리오 10개를 수행한다. 아래는 검토한 정책으로 배포 후보를 빌드하는 명령이다. 알려지지 않은 정책의 해시를 즉석에서 기대값으로 삼지 않는다. `BUILD_DIR`는 새 전용 빌드 디렉터리다. 명령은 scheduler를 호출하지 않는다.

```sh
(
  set -eu
  umask 077
  mkdir "${BUILD_DIR:?}"
  PYTHONPATH="$PWD/src" "${AI_CHEM_PY:?}" -B tools/boundary/build_handoff_header.py \
    --policy "${HANDOFF_POLICY:?}" --sha256 "${HANDOFF_POLICY_SHA256:?}" \
    > "$BUILD_DIR/handoff_release.h"
  cc -std=c99 -Wall -Wextra -Werror -static \
    -I "$BUILD_DIR" tools/boundary/handoff.c \
    -o "$BUILD_DIR/ai-chem-handoff"
  readelf -lW "$BUILD_DIR/ai-chem-handoff"
  sha256sum "$BUILD_DIR/ai-chem-handoff"
)
```

entry에 PT_INTERP/PT_DYNAMIC이 없음을 확인하고 최종 배포 경로·해시를 초안 사본에 결부한다. 읽기 전용 preview에는 기존 SQLite 사용이 가능한 master Python을 사용한다.

```sh
PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}" "${AI_CHEM_PY:?}" -B \
  -m ai_chem_input.submission preview --config "${SUBMIT_CONFIG:?}" --request "${SUBMIT_REQUEST:?}"
```

### 실행 노드에서 부족한 preload 기록 확인

아래는 **이미 허용된 비과학 SGE 할당 안에서만** 사용할 읽기 전용 측정 예다. 먼저 사이트의 preload가 의도된 것인지와 해당 노드의 라이브러리 정체성을 확인한다. `CAPTURE_DIR`는 원본 자료와 분리된 새 절대경로이고, `NODE_SOURCE`와 `AI_CHEM_PY`는 검토한 배포판의 절대경로다. 같은 지점의 원본 자료가 있으면 재사용한다.

```sh
(
  set -eu
  umask 077
  mkdir "${CAPTURE_DIR:?}"
  hostname > "$CAPTURE_DIR/host"
  printf '%s\n' "${JOB_ID:?}" > "$CAPTURE_DIR/job-id"
  if test -s /etc/ld.so.preload; then
    cp /etc/ld.so.preload "$CAPTURE_DIR/preload.raw"
    cp /etc/ld.so.cache "$CAPTURE_DIR/cache.raw"
    env -i LC_ALL=C "${AI_CHEM_PY:?}" -I -S -B - "${NODE_SOURCE:?}" "${VERIFIED_BUNDLE:?}" \
      > "$CAPTURE_DIR/python.maps" <<'PYTHON'
import os, pwd, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from ai_chem_input.submission import handoff
from ai_chem_input.prepare import verify_bundle
pwd.getpwuid(os.getuid())
verify_bundle(Path(sys.argv[2]))
sys.stdout.buffer.write(Path('/proc/self/maps').read_bytes())
PYTHON
  fi
)
```

매핑 집합이 실제 validator와 다르면 검사는 중단된다. 호스트·job ID·해당 captures·종료 후 qacct를 연결해 보관한다. 원문 해시는 `sha256sum`, 매핑의 파일 정체성은 해당 노드의 실제 파일과 장치번호·inode로 확인한다. master 파일의 복사본으로 누락된 값을 채우지 않는다.

## 한 건의 d-shell Pilot까지

1. **기존 기록 재사용.** 39330/39331은 전체 PATH 차이, 39343은 node119 단일 노드 hostname 32개와 PLM의 절대 qrsh 선택을 입증한다. 해당 노드의 daemon map에서 원격 기동 생략 또는 실제 호출 경로·argv를 확인한다. 같은 hostname Pilot의 반복은 필요하지 않다.
2. **노드 부족분만 수집.** 기존 원본 자료부터 확인한다. 없을 때만 이미 허용된 비과학 할당에서 계정 권한으로 위 preload·매핑 기록을 확보한다. 작업의 hostname·ID와 함께 설정/캐시 원문 및 파일 해시를 보관하고 종료 후 master에서 `LC_ALL=C qacct -j "${CAPTURE_JOB_ID:?}"`로 원본 accounting을 연결한다. node119 관측을 all.q 전체에 확대하지 않는다. execd config 또는 PE hostfile의 독립 기록을 읽을 수 없으면 중단한다.
3. **인계 동등성 확인.** 같은 셸·옵션·cwd에서 원래 스크립트 모드와 직접 진입 리허설의 argv/\$0, stdin/out/err, umask, 제한, 시그널·종료 상태, PE wrapper·machinefile, launcher 직전 Intel/MKL 환경과 실제 MPI/rank 라이브러리 경로를 대조한다. 서로 다른 할당의 job ID·TMPDIR와 원본 PATH를 원문으로 보존한다. 원본 run.sh는 수정하지 않는다.
4. **과학 인계 승격은 별도 변경이다.** 리허설 핀을 현장 VASP 해시로 치환하면 안 된다. 현장 검증과 실제 검토를 마친 뒤에만 새로운 Effective Execution 증거를 현재 command·릴리스·호스트·bundle에 결부하고, 특정 job/token에 대한 1회 승인을 부모도 검증하는 경로를 추가할 수 있다. 기존 RQS·Dialect·AR 금지·320슬롯 admission·identity recovery·dispatch fence를 모두 통과하는 Controller에서만 한 건을 진행한다. 이 리비전에서는 실제 파일럿이 PENDING이다.

Job 39368의 node134 기록을 사용하는 실제 두 작업 비교 절차는 [node134 field rehearsal](node134_field_rehearsal.md)에 있다. 독립적인 비과학 manifest와 전용 정책을 사용하며, 첫 작업의 accounting과 spool 증거 확인 후 운영자가 두 번째 작업을 개별 제출한다.
