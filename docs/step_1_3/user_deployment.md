# 단일 사용자 HPC에서의 Level 2 배포 결정

**권고.** 입력 준비와 오프라인 검증은 기존 사용자 계정으로 진행할 수 있다. master에서만 SQLite 상태를 관리하고, 계산 노드에서는 같은 bundle 검증기를 DB 없이 사용한다. 과학 실행에는 별도의 단일 사용자 프로필과 실행 인계 구현이 필요하다. 현재 `single_node_d_hold_v1`은 root 보호 경로를 요구하며 성공적으로 측정해도 중단한다. **현장 배포 판정은 입력 검증 가능, 과학 인계 미구현, 파일럿 PENDING이다.** [입력 보존 계약](../ac13-preserve-source.md) · [기존 경계](controlled_boundary.md)

## 보장 범위와 현장 전제

| 대상 | 사용자 권한에서 가능한 보장 | 한계 및 중단 조건 |
|---|---|---|
| 과학 입력·배포 재현 | 원본은 읽기 전용으로 취급한다. 승인된 원본으로부터 독립된 bundle의 manifest, 입력, 원본/생성 run.sh 해시를 대조한다. 릴리스와 정책은 새 리비전으로 발행한다. | SHA256은 별도로 보존한 기준값 이후의 변경을 검출한다. 같은 UID가 기준값과 실제 파일을 함께 바꾸는 상황까지 보증하려면 외부 신뢰 기준이 필요하다. |
| 동시 작업·오조작 | 작업별 private cwd, 중복 없는 release 경로, 협력적 잠금, 단일 writer, 실행 직전 재검증으로 실수를 줄인다. | 소유자는 chmod·rename할 수 있고 같은 UID의 다른 작업은 잠금을 무시할 수 있다. 읽기 전용 비트, 열린 FD, 사용자 소유 서명 키만으로 후속 파일 열기나 프로세스 변조를 차단할 수 없다. |
| 운영 권한 | 계정과 그 UID에서 실행하는 코드, OS·SGE·설치된 시스템 런타임을 신뢰한다. registry와 DB는 master에 두고 검토한 프로필·기존 fence로만 제출한다. | 악의적인 동일 UID 프로세스에 대한 방어, 변조 불가능한 감사 또는 독립 승인 강제가 규정상 필요하다면, 코드·기준 핀·키·감사 기록을 계정 외부에 두고 실행/상태를 별도 principal 또는 OS 경계로 보호해야 한다. 사용자 권한에서 제공되는 그런 서비스가 없다면 그 보장에는 사이트 지원이 필요하다. |

Level 2의 입력 생성, 보존, 과학 설정 검증과 재현에 root 소유 배포가 필수인 것은 아니다. 더 강한 위협 모델은 별도 요구사항이다. 사용자 모드 선택은 제출 요청에서 지정할 수 없도록 하고, 운영자가 그 범위를 수용한 실제 프로필 리비전에만 결부한다. 기존 strict 모드가 실패할 때 사용자 모드로 자동 전환하지 않는다.

## 릴리스와 Python 구성

1. 검토된 커밋에서 사용자 전용 새 릴리스 디렉터리를 만들고 staging에서 검증한 뒤 한 번만 발행한다. 배포 트리는 결과·로그·DB·공유 scratch와 분리한다. 부모 경로와 ACL을 포함해 다른 계정이 교체할 수 없는지 확인한다. 사이트가 제공한 신뢰 경로 외의 심볼릭 링크, 다른 릴리스로 바뀌는 `current` 링크, 디렉터리 밖의 미검토 의존성은 허용하지 않는다.
2. 릴리스 manifest에는 커밋 외에 인터프리터의 실제 경로·해시, 표준 라이브러리·lib-dynload·실제로 읽는 bytecode, 앱 코드·스키마·진입점, loader와 네이티브 의존성, 정책 및 bundle 핀을 넣는다. `-B`는 기존 bytecode를 읽을 수 있으므로 배포 목록에 없는 캐시도 배제한다. 승인된 기준 manifest는 작업 디렉터리 밖에 별도로 보존한다. 사용자 릴리스에 대한 이 검사와 scheduler의 독립적 job identity 검사는 별개다.
3. **계산 노드.** `boundary.allocation()`이 호출하는 `verify_bundle()`은 DB를 사용하지 않는다. 이번 변경으로 `prepare`가 상태 저장 모듈을 실제 materialize 시점에만 가져온다. 노드 검증기에는 `phase1_pyext`를 배포하거나 SQLite 상태를 복사할 필요가 없다. 사용자 소유 Python·표준 라이브러리의 핀과 실행 노드 ABI 호환성은 여전히 필요하다. [입력 검증기](../../src/ai_chem_input/prepare.py)
4. **master.** 먼저 기존 Python 3.9.19에서 실제로 사용하던 확장과 링크된 SQLite 3.46.1을 식별한다. 호환되는 경우 이 인터프리터를 재사용한다. 기본 설치 자체가 손상됐거나 미검토 경로 없이는 네이티브 의존성이 해석되지 않으면, 별도 사용자 prefix에 CPython 3.9.19와 SQLite 3.46.1을 함께 구성하고 동일한 방법으로 검증한다. 기존 Python prefix에 파일을 덮어쓰지 않는다. 확장을 이동하면 ELF의 `$ORIGIN` 기준도 이동하므로 배포할 최종 경로에서 라이브러리 핀을 확인한다. Python 3.9의 venv만 복제하면 기본 설치의 표준 라이브러리와 native loader 의존성이 남을 수 있다.

### master의 SQLite 확인

사이트에서 사용하는 Python과 확장 경로를 확인하는 읽기 전용 명령이다. 첫 호출은 현재 작동하는 환경에서 위치를 찾는 데만 쓴다. 두 번째 호출부터는 검토된 절대경로를 사용한다. `SQLITE_EXT_SHA256`은 별도로 보존한 릴리스 기준값이어야 한다.

```sh
"${AI_CHEM_PY:?}" -B -c 'import sys, _sqlite3, sqlite3; print(sys.executable, _sqlite3.__file__, sqlite3.sqlite_version)'
readelf -dW "${SQLITE_EXT:?}"
env -i LC_ALL=C "${AI_CHEM_PY:?}" -I -S -B "$PWD/tools/probe_isolated_sqlite.py" \
  --extension "${SQLITE_EXT:?}" --sha256 "${SQLITE_EXT_SHA256:?}"
```

이 프로브는 단일 확장 파일을 로드하기 **전**에 경로와 해시를 확인한다. `phase1_pyext`를 검색 경로에 추가하지 않는다. 표준 라이브러리의 `sqlite3`로 메모리 DB를 열어 실제 버전과 source ID를 읽는다. 성공은 해당 프로세스의 import 및 SQL 실행을 뜻한다. 확장 자체의 핀이나 SQLite 버전만으로 전이 라이브러리의 파일 정체성을 증명할 수 없다. 실행 전 `readelf`의 NEEDED·RPATH/RUNPATH, loader, preload와 라이브러리 설치를 확인하고, 검토된 동적 설치에서는 별도 프로세스의 실제 로드 경로·파일 해시(예: 동일한 프로브 환경의 loader trace)를 릴리스 핀과 대조한다. 정적 링크된 SQLite라면 그 빌드와 확장 해시를 검토한다. 미검토 native 모듈을 이 프로브로 시험 삼아 로드하지 않는다. [격리 SQLite 프로브](../../tools/probe_isolated_sqlite.py)

프로브의 import 상태는 다음 프로세스까지 이어지지 않는다. 실제 Controller 배포에는 두 방법이 있다. 권장 방법은 **검토된 사용자 prefix의 표준 `lib-dynload`에 정확한 확장을 포함**하고 앱 코드도 고정 경로에서 로드하는 것이다. 독립된 새 프로세스에서 아래 명령으로 버전과 경로를 재확인하고 실제 파일 핀도 대조한다. 기존 설치를 그대로 써야 하면 같은 단일 파일 로딩 절차를 검토된 Controller bootstrap에 넣고 **같은 프로세스**에서 CLI를 호출하도록 구현해야 한다. 임의의 확장 경로를 JobRequest에서 받지 않는다. `PYTHONPATH`, user site, `.pth` 또는 디렉터리 전체 추가에 의존하지 않는다.

```sh
env -i LC_ALL=C "${AI_CHEM_PY:?}" -I -S -B -c \
  'import sqlite3, _sqlite3; print(_sqlite3.__file__, sqlite3.sqlite_version)'
```

`env -i`와 `-I`는 시스템 preload를 제거하지 않는다. master의 비어 있지 않은 `/etc/ld.so.preload`는 이미 알려진 사실이다. master의 일반 Python 사용 가능성과 실행 노드용 loader 검사의 판정은 독립적이다. 실행 노드의 상태는 별도로 확인한다. 거기서도 preload가 비어 있지 않으면 현재 `BOUNDARY_SYSTEM_PRELOAD`가 차단한다. 파일을 변경하거나 테스트의 대체 경로를 운영에 적용하지 않는다.

## 제안하는 과학 인계와 필요한 구현

아래는 새 프로필의 설계다. 이 리비전에는 이를 사용해 과학 실행을 시작하는 경로가 없다.

1. **Controller에서 계획을 고정한다.** 새 모드와 증거 스키마를 명시적으로 버전 관리한다. 사용자 배포 릴리스·노드 범위·bundle·원본 run.sh·SGE 인수와 client env·셸 정책·job env에 핀을 결부한다. 기존 non-AR RQS와 Pending/Held/Error 포함 `S_seen + S_unseen + S_requested <= 320`, AR 금지·불명확 상태 차단, Dialect·실제 승인·dispatch fence를 같은 경로에서 계속 적용한다. 불확실한 qsub는 기존 identity recovery로만 조정하고 재제출하지 않는다.
2. **할당된 노드에서 확인한다.** 사용자 권한의 전용 진입점이 검증 자식을 격리된 환경에서 실행하고 원래 SGE 작업 환경은 부모가 보유한다. 검증기는 실제 UID·hostname·큐·PE·32슬롯·한 호스트·TMPDIR와 machinefile, job ID·token·manifest 및 command를 독립적인 execd 기록과 대조한다. spool을 읽을 수 없으면 동일 identity와 할당을 증명하는 검토된 read-only scheduler 인터페이스가 필요하다. 잡이 스스로 전달한 환경만으로 대체하지 않는다. 사용자 릴리스만 사용자 소유를 허용하고 execd의 독립성은 유지한다.
3. **원본 환경과 실행 순서를 보존한다.** 부모는 SGE가 준 전체 PATH 바이트, 실제 TMPDIR/rsh 링크의 경로·대상·해시, PE가 생성한 machines의 행과 순서를 보존한다. 원본 d-shell이 변경하는 Intel/MKL 변수와 런처 직전 LD_LIBRARY_PATH도 그 지점에서 비교한다. 격리된 Python 자식의 환경을 과학 프로세스에 전달하지 않는다. 예상치 못한 셸 시작 파일·환경변수·실행 후보·호스트는 중단한다. v2의 전체 해시 동등성을 만족하면 기존 조건을 그대로 쓴다. 만족하지 못하면, 새 증거 계약에 **양쪽 원본 전체 값**, 해당 잡의 정확한 접두어, 도달 가능한 모든 명령의 순서 있는 해석·실제 파일 핀, MPI 분기와 로더/MCA 근거가 필요하다. suffix 해시나 성공 상태 하나로 두 차단 코드를 해소할 수 없다.
4. **원본 script로 한 번만 인계한다.** 검증 자식의 실패·timeout·결과 누락, job/token/정책 불일치 또는 실행 직전 핀 변경은 모두 종료한다. 성공 조건에는 해당 작업의 실제 승인과 기존 과학 검증이 포함돼야 한다. 향후 부모는 최종 재검증 직후 검토한 절대 셸 경로로 `execve`하여 원본과 동일한 run.sh 바이트를 실행한다. 셸 모드·argv와 `$0`, cwd, stdin/out/err, umask, 자원 제한, 신호·종료 상태, SGE 스풀 script와 bundle 경로의 차이를 실제 shepherd 동작과 대조한다. 미검토 셸 래퍼, PATH 복원, MPI argv 재작성은 사용하지 않는다. `-b y -shell n`에서 해석하지 않는 원본 `#$` 지시문은 실제 qsub 계획과 비교해야 한다. 이 조건을 재현할 수 없는 직접 진입 방식은 채택하지 않는다.
5. **실행 중 신뢰 범위를 지킨다.** 출력만 별도 기록하고 원본 입력·증거를 다시 쓰지 않는다. 한 작업 동안 배포·bundle·TMPDIR를 다른 협력 프로세스가 갱신하지 않는다는 운영 조건이 필요하다. 동일 UID 공격까지 배제해야 한다면 실행 시점까지 마운트/코드/상태를 보호하는 별도 OS 통제가 필요하다. 사용자 소유 파일의 사전·사후 해시만으로 그 요구를 충족시킬 수 없다.

## d-shell 파일럿 전에 남은 현장 확인

- **먼저 기존 자료를 이용한다.** 39330/39331은 전체 PATH 차이를, 39343은 node119의 32개 hostname rank와 절대 qrsh 선택을 보여 준다. 39343의 daemon map에서 새 daemon 0개임을 확인하거나 실제 agent의 부모·자식·argv·대상을 확인한다. agent가 선택됐다는 사실만으로 실제 호출을 기록하지 않는다. 기존 hostname 실험을 반복할 이유는 없다.
- **단일 노드 범위를 입증한다.** 배정된 노드의 보호된 SGE identity에 대한 읽기 권한, 비어 있는 시스템 preload라는 현재 전제, 실제 mpirun/orterun·wrapper·필요한 orted/qrsh·vasp_ncl 및 ELF/후기 로드 플러그인 해석을 확인한다. master 측 ldd나 다른 노드의 관측으로 대체하지 않는다. 현재 사용자 권한으로 얻을 수 없는 기록 또는 강제 수단은 해당 보장의 구체적인 blocker로 남긴다.
- **빠진 근거에 한해** 별도 허용된 비과학 진단으로 원본 셸 진입과 MPI 분기를 비교한다. 검토된 인계 구현, 그 command에 결부된 Effective Execution 근거, 실권한자의 1건 승인, 기존 제출 게이트가 모두 준비된 때에만 단일 d-shell 파일럿을 검토한다. 입력 자동화와 오프라인 preview는 이 절차와 독립적으로 사용할 수 있다.

## 이번 리비전에서 확인한 범위

HPC의 803/803은 기준 커밋의 운영자 확인 결과다. Cloud 전체 합성 회귀는 804/804였다(Python 3.9.19, SQLite 3.46.0). 추가한 한 건은 격리된 새 Python에서 두 SQLite 모듈의 import를 금지하고 합성 bundle의 실제 manifest 검증을 완료한다. 별도의 Cloud 사용자 디렉터리에서 CPython 3.9.19용 확장과 SQLite 3.46.1 공유 라이브러리를 빌드해 단일 파일 import, 두 파일의 실제 메모리 매핑, 같은 프로세스의 Controller CLI import, 잘못된 해시 거부를 확인했다. 이 실험은 CentOS 6.9 현장 배포나 과학 실행에 대한 승인 기록이 아니다.

후속 리비전은 단일 사용자 정적 부모와 격리 자식 사이의 검증 결과 전달, 재검증 및 비과학 셸 인계를 구현했다. 노드별 preload 자료, 빌드 명령과 남은 과학 실행 조건은 [단일 사용자 인계 리허설](single_user_handoff.md)에 정리했다.
