# Step 1-3-d · OGE Dialect v2의 AR 판정

## 제출 정책

제출 프로필의 선택 필드 `advance_reservation_policy`가 허용하는 값은
`disabled`뿐이다. 필드가 없는 기존 프로필에도 같은 정책을 적용한다.
로딩 시 필드를 추가하지 않으므로 기존 프로필의 해시와 제출 식별자를 보존한다.
등록된 프로필에 필드를 명시하거나 증거 핀을 바꾸려면 새 리비전을 사용한다.

요청·프로필 스키마가 임의의 스케줄러 옵션을 거부한다. Controller는 고정 argv를
생성하며, 봉인된 run.sh의 모든 SGE 지시문을 검토한다. 직접 지정한 `-ar`,
옵션 파일(`-@`), 지시문 접두어 변경(`-C`), 사용자 JSV(`-jsv`)는 허용하지
않는다. 명령과 결합된 dispatch permit을 소비하기 직전에도 이 옵션들을 검사한다.
현장 defaults와 서버 측 JSV의 동작은 기존 Effective Execution 검토 범위에 속한다.

## 보존된 Pilot 판정

먼저 detail과 accounting의 작업 번호, 전체 이름, owner, 제출 시각, PE와 슬롯이
일치하는지 확인한다. Dialect 증거에는 기존 token·manifest 검증도 적용한다.

| 동일 작업에 대한 관찰 | Dialect 증거 판정 |
|---|---|
| detail에 AR 필드가 없고 accounting에 `arid undefined` | detail은 `absent`를 유지한다. Accounting은 `non_ar`이며 이 작업의 non-AR 근거로 인정한다. |
| 지원하는 ID가 0이고 다른 출처도 일치하거나 필드를 생략함 | `non_ar` |
| 단일 양수 예약 ID가 일관되게 관찰됨 | AR 사용. 새 제출을 차단한다. |
| 한 출처는 AR, 다른 출처는 non-AR, 양수 ID가 서로 다름, 또는 값이 해석 불가 | `unknown`. 새 제출을 차단한다. |
| 두 출처 모두 필드 생략 | `absent`. 새 제출의 Dialect 증거로 사용할 수 없다. 기존 fence가 있는 작업의 identity 복구에만 사용할 수 있다. |

`parse_accounting()`은 기존 결과 레코드에 `ar_status`를 추가한다. 상세·XML·accounting 파서는 양수 ID가 확인된 경우에만 `ar_id` 문자열을 함께 반환해 출처 간 ID를 대조한다. PE task 행만으로
master의 누락된 non-AR 상태를 확정할 수 없다. timeout 뒤에는 같은 intent를
재조사한다. 양수 AR ID 또는 상충하는 관찰이 있는 후보는 수동 검토 대상으로 남는다.

실시간 admission은 관찰 대상 사용자의 XML·detail을 별도로 검사한다. 과거 작업의
`arid undefined`는 현재 대기 중인 다른 작업의 상태를 증명하지 않는다. 두 필드가
모두 누락된 경우에는 이전부터 지원하는, 독립적으로 검증된
`verified_omission_means_non_ar` 정책이 필요하다. Pending/Held/Error를 포함하는
320슬롯 gate와 Dispatch Fence는 계속 각 제출에 적용된다.

## 기능 관찰 기록

Dialect v2의 선택 필드 `ar_capabilities`에는 `qrstat`·`qrsub`의 가용성,
`qrstat_exit_code`, `visible_reservations`를 기록할 수 있다. 기존
`source_records.capability_review`에는 실제 관찰 시점과 근거를 연결한다. CLI
가용성은 `available`, `unavailable`, `unknown` 중 하나다. 조회하지 않은
종료 코드나 확인할 수 없는 예약 수에는 `null`을 사용한다. 빈 조회 결과의 범위는
해당 시점에 해당 계정에서 보인 예약이다. 이 필드는 AR 권한이나 생략 규칙의 승인에
사용되지 않는다.

## HPC에서 기존 파일로 재검증

리포지터리 루트에서 `AI_CHEM_PY`를 현장 Python 3.9.19 실행 파일로,
`SUBMIT_CONFIG`와 `SUBMIT_REQUEST`를 해당 비공개 프로필과 d-shell 요청으로 지정한다.
Dialect 핀은 같은 Pilot의 원본 detail/accounting을 가리켜야 한다.

```sh
git rev-parse HEAD
PYTHONPATH=src:tests "${AI_CHEM_PY:?}" -B tools/synthetic_smoke.py --require-target
PYTHONPATH=src "${AI_CHEM_PY:?}" -B tools/check_submission_acceptance.py \
  --config "${SUBMIT_CONFIG:?}" --request "${SUBMIT_REQUEST:?}"
```

두 번째 Python 명령은 `live_enabled=false`에서 원본 핀을 다시 읽고 항목별 결과를
출력한다. `dialect=PASS`는 보존된 작업의 판정이다. PATH 검증에는 같은 d-shell
스크립트와 실행 정책에 대한 독립적인 baseline·candidate 기록을 사용한다. 두 기록의
`PATH_sha256`와 `LD_LIBRARY_PATH_sha256`를 각각 대조하고, 명시적 `job_path`
전달을 사용한 경우 candidate의 `job_entry_PATH_sha256`도 확인한다.
`verified_bundle_and_execution=PASS`에는 스크립트·명령 정책·클라이언트 환경의 핀과
실행 검토도 필요하다. 근거가 부족하면 해당 항목을 보류한다. 기존 측정으로 이 조건을
충족하면 추가 Pilot이 필요 없다. 명령의 출력은 운영 승인이나 실시간 admission을
발급하지 않으며 `dispatch_allowed=false`를 유지한다.

## Cloud 회귀 결과

Python 3.9.19 / SQLite 3.46.0에서 전체 696개가 통과했다. 부모 커밋
`21c8f7e`의 663개 테스트 ID가 모두 포함되며 신규 회귀는 33개다. 신규 사례는
non-AR 정상 제출, 명시적 요청과 간접 옵션의 제출 전 차단, 출처 간 ID 충돌,
PE accounting, 관찰 누락, timeout 이후 동일 intent 복구를 다룬다.
CentOS 6.9 / SQLite 3.46.1에서의 이 리비전 결과는 위 HPC 명령으로 확인한다.
