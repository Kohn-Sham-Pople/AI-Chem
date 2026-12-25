# M3-E  격리 원장과 모의 제출 복원

기준은 M3-B/C/D `72e96892091614d6ea549125ca09eaab357464e7`이다.
[관측 재생](m3_a_replay.md)과 [읽기 전용 후보 평가](m3_bcd_preview.md)를 그대로 사용한다.
Step 1-3의 완료 판정이나 운영 schema에 변경이 없다. 이 단계의 인수 범위는 합성 환경이다.

## 재현

저장소 루트의 Bash에서 Python 3.9.19로 실행한다. 첫 명령은 기존 읽기 전용 미리보기이고 두 번째는
매번 새로운 임시 원장을 생성하는 시연이다. SQLite 경로, 실행 파일, 실제 프로필 경로 또는 장애 콜백을 CLI로 지정할 수 없다.

```bash
(
  set -eu
  umask 077
  export PYTHONPATH="$PWD/src"
  python -B -m ai_chem_input.queue preview --case tests/fixtures/queue/scene-5.json
  python -B -m ai_chem_input.queue simulate --case tests/fixtures/queue/m3-e.json
)
```

`simulate`는 정상 처리한 보류를 포함해 0을 반환한다. 잘못된 입력이나 복원 중 강제 보류는 2다.
합성 프로필, 정규화한 묶음과 모의 시각을 사용한다. 실제 접속 경로가 없으며 `M3E_ONLY`는
실행되지 않는 명령 자료다. 한 시연 안에서 Controller를 주기마다 다시 열고 서버와 두 DB를 유지한다.
CLI 종료 시 자체 임시 디렉터리만 삭제한다. 장애 시험은 별도 TMPDIR 아래에 DB와 기록을 남긴다.
프로세스 PID, 임시 경로와 무작위 admission 레코드 키는 출력에 넣지 않는다.

|주기|외부|관측|미관측|요청|종료 시 활성|선택|연결 Job ID|누적 호출/접수|판정|
|---|---:|---:|---:|---:|---:|---|---|---|---|
|c1|320|320|0|32|0|없음|없음|0/0|한도 초과|
|c2|288|288|0|32|1|req_parent|미확정|1/1|접수 후 응답 유실|
|c3|288|320|0|32|1|없음|90001|1/1|기존 ID 복원|
|c4|288|320|0|32|1|없음|90001|1/1|실행 중, pilot 한도|
|c5|288|288|32|32|1|없음|90001|1/1|회계 대기|
|c6|288|288|0|32|0|req_independent|90001|1/1|종료, 독립 후보 평가만 수행|

`S_requested`는 매번 **다음 32슬롯을 넣어 보는 인수 산식**이다. `new_calls`만 해당 주기의 추가 호출 수다.
관측·미관측은 인계 직전 값이고 활성 수와 예약은 처리 후 값이다. 관측 불가 시 모르는 수치는 0으로 추정하지 않는다.
c2 이후 fence는 계속 1이고 `intent_id`는 `e2a4936c279835b4f0021bbe610eeb4c`다.
c6의 ID는 종료된 부모의 ID다. 독립 후보의 `handoff=false`이며 자식은 `PARENT_UNVERIFIED`다.
과학적 판정은 항상 PENDING, 실운영 권한은 항상 false다.

## 원장과 인계 순서

* `Lab`은 생성한 전용 임시 디렉터리의 `controller.sqlite3`에만 Step 1-3 SQL과 모의 전용 schema를 설치한다.
  운영 Store의 시각과 신규 ID 생성만 메서드로 분리했다. 기본값은 기존 시스템 시계, UUID와 보안 토큰이다.
  합성 ID는 요청 다이제스트에 의존하므로 실제 인증 비밀로 사용할 수 없다.
* `batches`는 revision, 정책, 승인 ID, 계획 해시와 승인 범위를, `nodes`는 요청·계산·번들 키와 비용을,
  `edges`는 부모/자식과 전달 조건을 보존한다. Registry 등록과 snapshot 검증 후 하나의 BEGIN IMMEDIATE에서 기록한다.
  기존 묶음은 멱등이다. 등록 후 변경은 차단한다. `world.json`은 고정된 합성 입력과 최신 중지·철회 상태를 담는다.
  파일의 예상 해시와 승인 범위는 별도로 고정한다. 파일은 실험 내부의 fixture만 읽는다.
* 제출 권한은 기존 `submission_intents`에만 있다. `submission_attempts`, `submission_requests`,
  `scheduler_bindings`, `admission_records`, `submission_events`를 그대로 사용한다.
  `samples`는 `scheduler_observations`에 연결해 같은 관측을 중복 계산하지 않는다.
  `cycles`는 정책·입력 해시, 판단과 결과, `audit`은 등록·재생·검토·복원 기록을 보존한다.
* `reservations`는 의도와 노드를 조인하는 뷰다. 의도 생성과 동시에 예약이 생긴다.
  정확한 종료 근거가 생기면 자원을 해제한다. 예산은 종료 이후에도 실제 사용량을 명시적으로
  `settle`할 때까지 남고 그 묶음은 정산을 기다린다. `settlements` 기본키로 중복 차감을 막는다.
  명백한 시작 전 실패는 사용량이 없다. 빈 응답과 timeout은 이 경우에 포함되지 않는다.
* `server.sqlite3`는 독립된 로컬 모의 서버의 요청·접수 원장이다. 별도 트랜잭션으로 매 호출을 기록한다.
  같은 의도라도 재호출하면 실제로 카운터가 증가한다. 서버 대조 시험은 이 결함 탐지 능력을 확인하려고
  중복을 고의로 만든다. Controller 인수 측정에서는 해당 대조군을 제외한다. 지연 응답은 가상 시각으로 표현한다.
* 공통 flock 안에서 epoch·프로필·schema·DB 체크포인트·fence·영수증·서버 이력을 대조하고 M3-A로 관측을 재생한다.
  서버 감사 자료는 모순 탐지용이다. 영수증이나 강한 스케줄러 관측으로만 바인딩한다.
  처음에는 토큰으로 조회한 경우 이전 관측에 복구된 ID를 소급 적용하지 않는다.
* 첫 선택 뒤 잠금을 풀고 재획득한다. M3-D로 최신 상태를 다시 평가하고 의도를 생성하거나 기존 미무장
  의도를 재사용한다. 해당 의도만 요청분으로 한 번 계상한다. 영속 명령을 만든 후 다시 최신 조건을 검사한다.
  요청·계산·번들·클러스터·epoch, 기존 연결과 fence, 묶음 및 승인 버전·기간·철회·사용 상태,
  부모와 전달 파일, 정책·중지 조건, RQS/Dialect 합성 근거, non-AR 전 사용자 관측, 작업 수·슬롯초·저장량,
  320슬롯과 활성 1건을 모두 확인한다. 모의 worker와 inbox도 동일 함수로 들어온다.
* 기존 CAS로 SUBMIT_PENDING에서 DISPATCH_ARMED로 전이하고 DB 커밋 후 외부 fence를 영속화한다.
  둘 사이의 장애도 재호출을 허용하지 않는다. 새로 반환된 permit만 한 번 소비한다.
  응답 스트림과 영수증을 보존한 뒤 SUBMITTED, SUBMISSION_UNCERTAIN 또는 NOT_DISPATCHED와 바인딩을 기록한다.
  마지막으로 cycle 결과를 확정한다. 같은 cycle의 같은 요청은 저장된 결과만 읽는다.
  불완전한 주기는 원래 판단을 보존하고 재구성 시점을 명시한다. 불일치·조회 실패·유예 만료는 재제출 근거가 아니다.
* 체크포인트는 DB 바깥의 프로필과 파일 해시다. SQLite 커밋과 체크포인트 교체 사이 중단은 검토가 필요하다.
  동일 UID가 실험 디렉터리 전체와 독립 서버 기록까지 함께 변조하거나 되돌리는 공격을 막는 장치는 아니다.
  검증한 보장은 **의도별 최대 한 번 호출**이다. 무장 직후 중단되면 접수 0건일 수 있다.

## 회귀와 근거 위치

저장소 루트에서 pytest 8.3.5가 있는 Python 3.9.19로 실행한다. 세 그룹은 서로 겹치지 않는다.
추가 Step 1-3 시험의 runner는 시험용 로컬 Python 스크립트만 실행한다. 실제 SGE 실행 파일을 사용하지 않는다.

```bash
(
  set -eu
  umask 077
  export PYTHONPATH="$PWD/src:$PWD/tests"
  M3_TEST_SHA=$(git rev-parse HEAD)
  export M3_TEST_SHA
  run_group() {
    TMPDIR=$(mktemp -d /tmp/ai-chem-m3e.XXXXXXXX)
    export TMPDIR
    printf '%s\n' "$TMPDIR/m3-tests.jsonl"
    python -B -m pytest -q --tb=short -p queue_evidence -o enable_assertion_pass_hook=true "$@"
  }
  run_group tests/integration/simulation
  run_group tests/unit/queue tests/integration/queue tests/unit/monitoring tests/integration/monitoring \
    tests/unit/submission/test_{contracts,oge62,rqs_admission}.py \
    tests/integration/submission/test_{service,oge62_service,admission_inventory,dialect_ar_policy,rqs_service,queue_scoped_rqs}.py
  run_group tests/integration/submission/test_{safety,runner,hpc_acceptance}.py
)
```

`m3-tests.jsonl`에 SHA, 환경, 입력·프로필 해시, 재생 시각, 예상값과 실측 assertion을 남긴다.
첫 그룹의 `pytest-of-*/pytest-*/test_*/recovery.jsonl`은 E01~E18의 전후·복원 상태,
독립 서버 호출·접수·Job ID, DB 연결, 영구 fence, 영수증, 예약 및 사유를 기록한다.
시험용 요약 사례는 기존 현장 판정의 합성 재생이다. 현장 원본의 재검증이나 신규 승인이 아니다.

|시험|확인할 경계|근거|
|---|---|---|
|AT01, AT02, AT05, AT12|E01~E10, E18. 프로세스 종료·재시작, 두 Controller, 같은 의도와 다른 후보, DB 복원|test_restarts.py, test_lab.py|
|AT07, AT09, AT10|E11, E15, E17. 한도와 1단위 초과, 관측 누락, 저장 실패, 6주기|test_guards.py, test_demo.py, test_restarts.py|
|AT11, AT14|E12~E16. 철회·파일 교체·부모 변경, 회계 지연·조회 오류·약한 ID|test_guards.py|
|AT17|39682 회계 불일치, 40052와 40058 실행 거절, 40093 실행 PASS 및 과학 승인 대기|test_guards.py, 기존 M3-A~D 요약 사례|

운영 DB나 실제 클라이언트를 선택하는 연결부는 없다. 향후 M3-F에는 관측 원문, 시각, 범위, 완전성,
다이제스트를 기존 replay와 preview 형식으로 전달해야 한다. 현장 조회 제한과 정확한 대상 환경 검증은 별도다.
미리보기 결과, 모의 승인, 합성 ID, 실험 원장이나 모의 permit을 운영 권한으로 옮기면 안 된다.
