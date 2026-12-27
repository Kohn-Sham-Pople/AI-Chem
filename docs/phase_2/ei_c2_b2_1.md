# EI-C2-B2.1 오프라인 비용 검증과 Windows 영속성

[기준 B2](ei_c2_b2.md)의 커밋 `db1e84f05777b8a2d99c61bf442b682301903290` 위에서 진행했다.
브랜치는 `codex/phase2-early-ei-c2-b2-1`이다. 이번 인수 범위는 오프라인 구현이다.
실제 요청 0건, 운영 예산 USD 0, 승인 FALSE, dispatch HOLD를 유지한다. 계정 잔액은 확인하지 않는다.
이 문서의 절차로 B2의 Windows 인수 절차를 대체한다. 기존 원장과 보고서는 그대로 보존한다.

## 근거와 적용 범위

2026-12-27에 공개 문서를 검토했다. 버전은 `standard-2026-12-27.1`이다.
[공식 가격표](https://developers.openai.com/api/docs/pricing)의 Standard 처리 기준으로 40개 값을 대조했다.
단위는 USD / 100만 토큰이다. 캐시 적중분을 포함한 요청 입력 전체가 272,000개 이하면 Short,
272,001개부터는 요청 전체에 Long 요율을 적용한다. 표에서 각 칸은 Short / Long 순서다.

| 모델 | 입력 | 출력 | 캐시 읽기 | 쓰기 30분 | 쓰기 12시간 | 가정 비용 USD |
|---|---:|---:|---:|---:|---:|---:|
| gpt-6-luna | 0.10 / 0.20 | 0.50 / 0.75 | 0.01 / 0.02 | 0.125 / 0.25 | 0.25 / 0.50 | 0.03328 |
| gpt-6.1-terra | 1 / 2 | 5 / 7.50 | 0.05 / 0.10 | 1.25 / 2.50 | 2.50 / 5 | 0.33280 |
| gpt-6.2-sol | 2 / 4 | 10 / 15 | 0.10 / 0.20 | 2.50 / 5 | 5 / 10 | 0.66560 |
| gpt-6.3-astra | 8 / 16 | 40 / 60 | 0.40 / 0.80 | 10 / 20 | 20 / 40 | 2.66240 |

가정 비용은 모델마다 `13 × (8192 × Short 쓰기12h + 1024 × Short 출력) / 1000000`에
무료 카운트 14회를 더한 값이다. 네 모델 합계 USD 3.69408은 입력량 가정에 따른 예시다.
USD 5는 향후 검토 후보일 뿐이다. 어느 값도 청구 상한이나 승인액으로 사용하지 않는다.

* [토큰 계산 도움말](https://help.openai.com/en/articles/4936856-understanding-and-counting-tokens)은
  `POST /v1/responses/input_tokens`가 무료임을 명시한다. 확인된 요금은 `Decimal("0")`이다.
  생성 호출에는 별도로 요금이 적용된다.
* [토큰 계산 가이드](https://developers.openai.com/api/docs/guides/token-counting)는 입력 서식과
  도구 정의를 포함한 계산, 보이지 않는 출력까지 포함하는 `max_output_tokens`를 설명한다.
  reasoning을 포함한 출력 총량에 한 번만 과금한다. 입력 계산 결과 자체로 추가 과금 가능성이 사라지지는 않는다.
* [Luna](https://developers.openai.com/api/docs/models/gpt-6-luna),
  [Terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra),
  [Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol),
  [Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra)의 문서상 문맥 창은
  1,050,000개, 최대 출력은 128,000개다. 별도 최대 입력 922,000개 표기는 Sol과 Astra에서 확인했다.
  이 숫자는 모델의 처리 한도를 나타낸다. 요청에 적용되는 전체 청구 입력량 보증은 확인하지 못했다.

`agent_host/ai_chem_agent/tariff_evidence.py`에서 자료별 URL, 공개 HTML 응답 본문 SHA-256,
검토일과 사실의 버전을 관리한다. 당시 수신한 문서 바이트와 정규화한 자료 묶음은 구분한다.
원문은 동적으로 바뀔 수 있고 저장소에 복사하지 않는다. 네트워크 없이 재검증할 수 있는 대상은
`sha256(canonical(CARDS))`, `sha256(canonical(COUNT))`, `sha256(canonical(OUTPUT))` 세 값이다.

| 구분 | 수신 본문 SHA-256 | 정규화한 근거 SHA-256 |
|---|---|---|
| Standard 단가 | `8971453f77d6b98be125f3a2c3d55813c42c1708be682152f29284e4d2037ec2` | `b77724280b4f560c946e901b07f0cdf6991b8fcab03c5b6a2357f1c6f5c6787c` |
| 계산 요금 | `d6e38d6ad6fce37defead8a28b4eec28897bb1c410855767cf944e428d4f6e17` | `f54de4f4b3bd583d408bd04487bbf9ba6fb11f71af3eaf9a12051a20a39a79ba` |
| 출력 한도 | `0fec11d8990132e27b9a4a35bd90d3190d01941319a66fa4591b7a3e292f246c` | `097f1b791237cce1b03c03bfaed08c9ce1ab189b897e7a936bc18166cfb31e22` |

## 요청과 비용 검증

1. 기존 `Tariff`가 계산 요금과 생성 입력 추가량을 함께 요구하던 문제를 분리했다. S0는 로컬 점검,
   S1은 G4 입력 계산만 수행한다. `COUNT_ONLY`는 S1만, 모든 금액과 생성 한도는 0이어야 한다.
   `GENERATION`은 S2–S5의 계산·생성 쌍을 별도 범위로 다룬다. `IDENTIFY`는 기존 S2 한정이며
   S6는 로컬 대조다. `SMOKE` 전체 범위는 합성 전용이다. `LIVE_OPERATIONS`는 비어 있다.
   실제 전송은 권한 검증, 원장, 전송 채널에서 차단한다. 무료 호출도 승인 없이 허용하지 않는다.
2. [입력 토큰 계산 스키마](https://developers.openai.com/api/reference/resources/responses/subresources/input_tokens/methods/count)에 따라
   `smoke_wire.Candidate.binding`은 model, input(대화와 도구 결과 포함), instructions, tools와
   스키마, tool_choice, parallel_tool_calls, reasoning, text와 출력 스키마, truncation을 비교한다.
   공통 JSON과 양쪽 전송 바이트를 각각 해시한다. 생성 전용 `max_output_tokens`, include, store,
   stream, background, service_tier는 생성 본문에서 별도 검증하고 계산에는 전달하지 않는다.
   외부 대화 포인터, 유료 기능 추가, 임의 tier, 변경된 도구 정의와 이전 영수증 재사용은 거부한다.
   요청 동등성 PASS는 로컬 직렬화와 연결 검증 범위다. 실제 서버 호환성은 NOT_RUN이다.
3. 계산 결과는 요청 허용량과 대조한다. 생성 비용에는 검토된 절대 청구 상한이 따로 필요하다.
   공식 청구 보증, 추가량 상한, 조건별 최대 청구량 중 어느 것도 현재 확보하지 못했다.
   임의 overhead, 문맥 창, grant의 입력 제한이나 확률적 할인으로 대체하지 않는다.
   `REVIEWED_TARIFFS`에는 승인된 청구 상한이 없다. 생성 상한 UNVERIFIED, 운영 예약 BLOCKED다.
4. 합성 검증에서는 요청 전체의 구간을 선택한 뒤 입력별 가장 높은 쓰기 요율과 최대 출력량을 적용한다.
   정산은 일반 입력, 캐시 읽기, 두 쓰기 구간을 서로 중복 없이 나눈다. 정수 nano-USD로 기록하고
   USD 환산은 Decimal 올림을 사용한다. 사용량 불일치, 초과, 누락 또는 응답 손실 시 보류한다.
   SQLite `BEGIN IMMEDIATE` 안에서 승인 범위, 영수증, 요청, 모델별·일별·전체 잔액을 재검증한다.
   전송 전 예약하며 동일 정산 재전달은 한 번만 반영한다. 불일치 재전달, 미확정 예약, 중단 뒤
   자동 재실행을 허용하지 않는다. 합성 원장 금액은 운영 예산에 반영하지 않는다.

## Windows에서 무엇을 검증하는가

이전 B2의 Windows 11 / Python 3.12.8 / SQLite 3.45.3 임시 실행은 384개 결과, 도구 432회,
가상 작업 816회, 누락 0건과 SmokeDryRun COMPLETE를 확인했다. 기능 검증만 승계한다.
이번 Cloud에서는 Windows 호스트와 DACL, 프로세스 생성 시각, 독립 실행을 실측하지 않았다.

* 실제 로컬 앱 데이터 폴더, 고정 디스크, SID와 DACL, 경로 구성요소와 해석 결과를 대조한다.
  TEMP/TMP 하위, tmp·temp·sandbox 구성요소, `#!sandbox.{GUID}`, 재분석 지점·정션·링크,
  임시 작업 폴더와 임시 인터프리터를 영속 근거에서 제외한다. `template` 등 일반 이름은 허용한다.
* `runtime.id`, 루트와 state 및 SQLite 파일 식별자, 원장별 설치 ID, 무작위 INIT sentinel의
  기대 digest, 코드·계약·데이터 범위를 `state\b2.id`와 대조한다. 스키마, application ID,
  user_version, quick_check와 이벤트 해시 체인도 검사한다. 이전 형식의 DB를 자동 변환하지 않는다.
* 영속성은 `PERSISTENCE_NOT_RUN`에서 시작한다. 384개 검증과 전체 합성 smoke 완료 후
  `OFFLINE_FUNCTIONAL_PASS`와 별개로 첫 실행은 `PERSISTENCE_PENDING`을 남긴다.
  새 PowerShell이 첫 에이전트보다 나중에 시작됐는지 Win32 생성 시각과 새 nonce로 검사한다.
  `state\persistence-first.json`을 참조하는 `state\persistence-second.json`까지 확인해야
  `PERSISTENCE_PASS`다. 재오픈, PID 변경만으로 승격하지 않는다. 손상이나 임시 경로는
  `PERSISTENCE_BLOCKED`로 처리한다. 실패 시 파일을 지우거나 재생성하지 않는다.
  이 방식은 두 실행 간 존속을 검증한다. 재부팅 내구성이나 동일 사용자에 의한 전체 스냅샷 교체까지 보장하지 않는다.

## Windows 인수 명령

Windows 11 일반 사용자, Git for Windows, PowerShell 5.1 또는 7과 Python 3.12.8 이상 3.12.x를 사용한다.
검토된 로컬 커밋을 전달받은 뒤 **저장소 루트**에서 실행한다. 이 작업은 브랜치를 원격에 게시하지 않는다.
실제 PC의 고정 디스크와 일반 사용자 프로필을 사용한다. 실행 정책을 해제하거나 샌드박스 제약을 우회하지 않는다.
한 단계라도 실패하면 다음 단계로 진행하지 않는다.

### 1. 저장소와 환경 확인 (두 창에서 공통)

표시되는 HEAD를 인수 보고서의 SHA와 대조한다. 두 번째 창에서도 이 블록을 새로 실행한다.

```powershell
$ErrorActionPreference = 'Stop'
$head = git rev-parse HEAD
if ($LASTEXITCODE -or $head -notmatch '^[0-9a-f]{40}$') { throw 'HEAD' }
if ((git branch --show-current) -ne 'codex/phase2-early-ei-c2-b2-1') { throw 'branch' }
if ((git show -s --format='%P' HEAD) -ne 'db1e84f05777b8a2d99c61bf442b682301903290') { throw 'parent' }
$dirty = git status --porcelain --untracked-files=all
if ($LASTEXITCODE -or $dirty) { throw 'dirty' }
git show -s --format='%H %P %T' HEAD
$c = 'src/ai_chem_input/early_integration/AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json'
if ((Get-FileHash -LiteralPath $c -Algorithm SHA256).Hash -ne '3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635') { throw 'contract' }
$entry = (Resolve-Path .\scripts\windows\Invoke-AIChem.ps1).Path
$root = Join-Path $env:LOCALAPPDATA 'AI-Chem-B2-1'
$opts = @{Runtime=$root; ExpectedCommit=$head; Json=$true; Lane='offline'}
function Invoke-ChemOfflineCheck([string]$Step, [hashtable]$Setup = @{}) {
    $raw = & $entry @opts -Action $Step @Setup
    if ($LASTEXITCODE) { throw $Step }
    $r = ConvertFrom-Json -InputObject $raw
    if ($r.commit -ne $head -or $r.live_dispatch -ne 'HOLD' -or $r.live_api_approval -ne $false -or
        $r.actual_api_requests -ne 0 -or $r.operational_budget_nusd -ne 0 -or $r.actual_cost_usd -ne 0) { throw 'guard' }
    return $r
}
$envCheck = Invoke-ChemOfflineCheck EnvironmentCheck
$envCheck | Select-Object commit,platform,git,python,sqlite,acl_api,runtime_exists
```

### 2. 첫 창에서 오프라인 설치

기존 B2 폴더와 분리한다. 이미 있는 wheel을 재사용하며 설치 시 원본 SHA-256을 검증한다.
기존 wheel이 없을 때만 공개 PyPI에서 고정 wheel을 받는 선택지를 아래에 별도로 표시했다.
네트워크가 금지된 환경에서는 기존 wheel만 사용한다. 두 선택지 중 하나만 실행한다.

```powershell
if ($envCheck.runtime_exists) { throw 'preserve existing runtime' }
$wheel = Join-Path $env:LOCALAPPDATA 'AI-Chem\tzdata-2025.2-py2.py3-none-any.whl'
if (!(Test-Path -LiteralPath $wheel -PathType Leaf)) { throw 'local wheel unavailable' }
$init = Invoke-ChemOfflineCheck InitializePersistent @{Wheel=$wheel}
$init | Select-Object installation,venv,tzdata,zoneinfo
```

로컬 wheel이 없고 최초 공개 패키지 다운로드가 허용된 경우에만 위 설치 블록 대신 실행한다.

```powershell
if ($envCheck.runtime_exists) { throw 'preserve existing runtime' }
$init = Invoke-ChemOfflineCheck InitializePersistent @{DownloadTzdata=$true}
$init | Select-Object installation,venv,tzdata,zoneinfo
```

### 3. 첫 창에서 오프라인 기능 검증

```powershell
$v = Invoke-ChemOfflineCheck OfflineValidate
$counters = $v.campaign
if ($v.offline_validation -ne 'PASS' -or $counters.fixture_pass -ne 384 -or $counters.slots -ne 384 -or
    $counters.tool_calls -ne 432 -or $counters.virtual_requests -ne 816 -or $counters.missing -ne 0 -or
    $counters.duplicates -ne 0) { throw 'campaign' }
$preview = Invoke-ChemOfflineCheck TokenCountPreview
$plan = Invoke-ChemOfflineCheck SmokePlan
if ($plan.plan.example.count_requests -ne 56 -or $plan.plan.example.generation_requests -ne 52 -or
    $plan.plan.generation_cost_bound -ne 'UNVERIFIED') { throw 'plan' }
$dry = Invoke-ChemOfflineCheck SmokeDryRun
if ($dry.offline_functional -ne 'OFFLINE_FUNCTIONAL_PASS' -or $dry.smoke.disposition -ne 'COMPLETE' -or
    $dry.smoke.totals.token_count_requests -ne 56 -or $dry.smoke.totals.generation_requests -ne 52 -or
    $dry.smoke.totals.unresolved -ne 0 -or $dry.persistence_status -ne 'PERSISTENCE_NOT_RUN') { throw 'dry run' }
$counters | Select-Object slots,tool_calls,virtual_requests,missing,duplicates
```

### 4. 첫 번째 영속 실행

```powershell
$first = Invoke-ChemOfflineCheck PersistenceStart
if ($first.installation -ne $init.installation -or !$first.first_receipt -or
    $first.persistence_status -ne 'PERSISTENCE_PENDING') { throw 'first receipt' }
$first | Select-Object commit,installation,first_receipt,persistence_status | Format-List
```

출력된 설치 ID와 첫 영수증 digest를 로컬에서 대조할 수 있게 보관하고 **첫 PowerShell을 닫는다**.
이미 열려 있던 터미널 탭 대신 새 PowerShell 프로세스를 시작한다.

### 5. 독립된 두 번째 실행

같은 저장소에서 **1번만 다시 실행**한다. 2–4번을 반복하지 않는다.
아래 조회에서 설치 ID와 첫 digest가 앞서 기록한 값과 같은지 확인한다.

```powershell
$before = Invoke-ChemOfflineCheck PersistenceStatus
if ($before.persistence_status -ne 'PERSISTENCE_PENDING' -or !$before.first_receipt) { throw 'prior receipt' }
$before | Select-Object commit,installation,first_receipt | Format-List
```

일치할 때만 다음 명령을 한 번 실행한다.

```powershell
$second = Invoke-ChemOfflineCheck PersistenceVerify
if ($second.persistence_status -ne 'PERSISTENCE_PASS' -or !$second.second_receipt -or
    $second.installation -ne $before.installation -or $second.first_receipt -ne $before.first_receipt) { throw 'second receipt' }
```

### 6. 영수증과 원장 검증

```powershell
foreach ($step in 'PersistenceStatus','Readiness','CostReconcile','ExportSmokeReport') {
    $r = Invoke-ChemOfflineCheck $step
    if ($r.persistence_status -ne 'PERSISTENCE_PASS' -or $r.installation -ne $second.installation -or
        $r.first_receipt -ne $second.first_receipt -or $r.second_receipt -ne $second.second_receipt) { throw 'continuity' }
    if ($step -eq 'CostReconcile') { $cost = $r.smoke }
}
if ($cost.disposition -ne 'COMPLETE' -or $cost.totals.unresolved -ne 0 -or
    $cost.audit_tip -ne $r.smoke.audit_tip -or $r.approval_state -ne 'BLOCKED') { throw 'review' }
```

### 7. 안전한 보고

```powershell
$r | Select-Object commit,python,sqlite,offline_functional,persistence_status,approval_state,actual_api_requests,actual_cost_usd,operational_budget_nusd,live_dispatch
$r.campaign | Select-Object slots,tool_calls,virtual_requests,missing,duplicates
$r.smoke_readiness | Select-Object TARIFF_EVIDENCE,COUNT_FEE_EVIDENCE,REQUEST_EQUIVALENCE,BILLABLE_INPUT_BOUND,OUTPUT_BOUND,GENERATION_COST_BOUND,BUDGET_RESERVATION
$cost.totals | Select-Object token_count_requests,generation_requests,unresolved
```

보고는 7번의 요약만 공유한다. 실제 경로, 원장, 승인 자료, 원문, 영수증과 설치 ID는 공유하지 않는다.
중단 후에는 1번과 `PersistenceStatus`로 상태를 확인한다. 이미 생성된 영수증을 덮어쓰지 않는다.

## Cloud 회귀 결과와 남은 조건

[EI-C2-A의 안전 회귀 범위](ei_c2_a.md)를 사용했다. 새 테스트는 같은 `tests/agent_host`에서 수집했다.
가상 요청은 메모리 전송과 결정적인 합성 입력만 쓴다. 공개 문서 대조와 테스트 실행은 분리했다.

| Linux 시험 | 결과 | 범위 |
|---|---:|---|
| Python 3.12.14 신규 집중 | 93 통과 | 요금·요청·비용 52, 경로·영속성 41 |
| Python 3.9.19 / SQLite 3.46.0 적용 회귀 | 1,446 통과, 2 deselected | 186.26초, pytest 8.3.5 |
| Python 3.12.14 / SQLite 3.53.1 Agent | 372 통과 | 138.09초, 위 회귀와 중복 |

이전 JUnit의 1,353개 ID는 모두 유지됐다. 신규 93개를 더해 총 1,446개다.
실패, 오류, skip은 각각 0건이다. 기존 안전 선택 범위 밖의 1,605건은 미실행이며
`test_preview_inputs_still_fail_production_validation` 매개변수 두 건은 운영 제출 검증을
호출하는 경로라 이전처럼 명시적으로 제외했다. Windows 실제 실행은 별도 검증 대상이다.
B2의 정확한 계약 바이트 SHA-256은 위 1번과 같으며 Git blob은
`94fcd17b451f96b9dec17a6148bd6e4be548bf52`다. 평가 데이터 `ko-eic1-1`의 SHA-256은
`fe2d4846193a1adbdbd896ded168fc867e3ef280e11d10113b81a55bc6f0fa73`다.
평가 입력과 순서, medium, 도구, 출력 형식, 점수, 중단 규칙, 모델 격리와 기존 제출 차단을 유지했다.
별도 설치 의존성은 추가하지 않았다.

실제 평가 재검토 전에 다음 조건을 각각 확인한다.

1. 실제 Windows에서 두 독립 실행의 영속성, ACL, 재생, 미정산 0건을 확인한다.
2. 해당 시점의 요금 유효성과 모델·계정·서버 지원을 확인한다. 무료 계산에도 외부 전송 범위와
   만료 시각, 요청 한도를 갖춘 별도 명시적 권한과 이를 허용하는 릴리스가 필요하다.
3. 생성에는 별도의 청구 상한과 유료 옵션 적용 범위, 출력 상한, 모델별·일별·전체 운영 예산과
   생성 권한을 확인해야 한다. 불확실한 시도는 정산 전까지 보류하며 자동 재시도하지 않는다.
4. 이 릴리스에서는 위 조건을 자동 승인하지 않는다. 합성 통과는 실제 모델 평가, HPC 제출 또는
   운영 권한으로 전환되지 않는다.
