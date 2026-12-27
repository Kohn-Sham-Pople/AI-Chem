# EI-C2-B3-A · S1 입력 토큰 계산 전용 릴리스

기준은 [B2.1](ei_c2_b2_1.md)의 `fc5b38b829bc4b97712479e8e3416ae9387adc29`다.
B3-A는 오프라인 구현과 검증까지만 포함한다. 외부 요청은 보내지 않았다. 별도 인수와 배포 이후에도
기본값은 승인 없음, 운영 예산 USD 0, 계산 제출 HOLD다. B3-B는 아직 시작하지 않았다.

## 무엇이 달라졌는가

[B2](ei_c2_b2.md)의 일반 `SmokeRun`은 모든 유료 경로의 비용 상한과 일반 전송 권한을 요구했다.
B2.1에서 무료 계산 근거와 `COUNT_ONLY` 정책을 분리했지만 `LIVE_OPERATIONS`가 비어 있었고,
일반 승인 판독기와 전송 진입점만 존재했다. 그 목록에 일반 권한을 추가하지 않았다.
S1 전용 `CountGrant`가 기존 `Grant`의 검증을 거친 뒤 더 좁은 모델·요청·설치 범위까지 검사한다.
일반 `SmokeRun`과 GENERATION은 계속 차단된다.

* `CountOnlyPlan`은 본문을 재구성해 고정값과 대조한다. `CountOnlyStatus`는 설치, 사전 조건,
  승인 상태와 이미 측정한 건수를 보여준다. 두 명령 모두 인증정보를 읽지 않는다.
* Windows에서만 `CountOnlyApprove`와 `CountOnlyRun`을 별도로 수행할 수 있다.
  각각 명시적 SHA, live 원장 선택, 대화형 콘솔, 사용자 확인 문구가 필요하다.
  스크립트에서 임의의 모델·단계·인터프리터로 실제 호출을 지정할 수 없다.
* `count_only.execute`가 승인된 순서대로 기존 `Stage`와 `Journal`을 사용한다.
  `WindowsChannel`이 전송 직전 승인 및 정책, 저장소, 설치 marker, 영수증, 오프라인 원장,
  대상 모델과 예약된 요청 바이트를 다시 확인한다. 일반 Agent와 HPC가 이 권한을 사용하지 않는다.
* `count_only.capability`는 구현 범위다. `count_only.approval`은 전용 승인 유무,
  `count_only.readiness`는 실행 전 조건, `count_only.observed`와 `measured`는 결과다.
  `READY_FOR_CONFIRMATION`에서도 사용자 확인과 콘솔 인증이 필요하다. 일반 `approval_state`와
  `LIVE_API_APPROVAL`은 생성 및 범용 실행에 계속 적용된다.

## 공개 API 계약과 외부 전송 자료

2026-12-27 검토 자료는 [토큰 계산 가이드](https://developers.openai.com/api/docs/guides/token-counting),
[API 개요](https://developers.openai.com/api/reference/),
[요청·응답 명세](https://developers.openai.com/api/reference/resources/responses/subresources/input_tokens/methods/count),
[오류 코드](https://developers.openai.com/api/docs/guides/error-codes),
[공식 가격표](https://developers.openai.com/api/docs/pricing),
[무료 계산 정책](https://help.openai.com/en/articles/4936856-understanding-and-counting-tokens)이다.
공식 가격표에서 네 모델 식별자를, 계산 명세에서 `reasoning.effort`의 `medium` 값을 확인했다. 네 모델에 대한 개별 계정 권한,
배포 시점의 옵션 조합 및 서버 동작은 실측하지 않았다.

`POST https://api.openai.com/v1/responses/input_tokens` 한 경로만 사용한다.
Bearer는 헤더에만 들어간다. 실제 S1 JSON은 다음 아홉 필드만 갖는다.

| 필드 | 내용 |
|---|---|
| model | 아래 표의 한 모델 |
| input | user 메시지 한 건, “그때 끝난 건 몇 개야?” |
| instructions | 합성 관측 조회, 정적 초안, 모호한 질문과 응답 형식에 대한 기존 고정 한국어 지침 |
| tools, tool_choice, parallel_tool_calls | 빈 배열, none, false |
| reasoning | effort를 medium으로 명시 |
| text | 기존 strict JSON Schema `ei_answer`와 필드·형식·열거값 |
| truncation | disabled. 문서에서 deprecated로 표시되지만 아직 지원되는 값이다. |

G4는 조회 기간이 모호한 합성 문항이다. 직전 대화, 스냅숏 원문, 도구 결과, 파일, 개인 경로,
환경변수, 사용자명, 호스트명, 연구 결과, 설치·승인 ID를 보내지 않는다. 도구 정의가 필요한
다른 단계는 S1에 포함되지 않는다. 생성용 `max_output_tokens`, `include`, `store`, `stream`,
`background`, `service_tier`도 보내지 않는다. 제공자의 데이터 보관 정책은 별도로 적용된다.

| 순번 | 모델 | 문항 | 계산 | 생성 | 본문 바이트 | wire SHA-256 앞 12자리 |
|---|---|---|---:|---:|---:|---|
| 1 | gpt-6-luna | G4 | 1 | 0 | 2549 | 1aca0f47b606 |
| 2 | gpt-6.1-terra | G4 | 1 | 0 | 2552 | f1568232e6f7 |
| 3 | gpt-6.2-sol | G4 | 1 | 0 | 2550 | 000a3dbdf1d1 |
| 4 | gpt-6.3-astra | G4 | 1 | 0 | 2552 | a96253774b37 |

`CountOnlyPlan`에 전체 SHA-256이 나온다. 네 행에 모델, 단계, 문항, 바이트 수, 공통 canonical
digest와 기존 count/create 직렬화 digest를 결합한 값은
`1cecb60b5750206436d936ea8f7aaeb2be35fb51226ccc118b4aa1f1cc8cdbb4`다.
S0과 S6는 로컬 작업이다. 전체 SmokePlan은 계산 56회와 생성 52회다. S1의 네 건을 제외한
계산 52회는 S2·S3·S4·S5에 각각 4·8·24·16건이며 이 릴리스에서는 전송할 수 없다.

응답은 HTTP 200, 유효하고 중복되지 않는 `x-request-id`, 정확히
`{"object":"response.input_tokens","input_tokens":11}` 형태의 JSON을 요구한다. 11은 예시다.
공식 응답에는 모델 식별자가 없다. 모델과 문항은 승인된 요청 및 전송 기록으로 연결하며
응답에서 모델을 확인했다고 보고하지 않는다. B2의 선택적 model 허용을 실제 S1에는 적용하지 않는다.
비어 있지 않은 G4의 계산값은 기존 로컬 입력 제한 1–8192의 정수로 한정한다.
0, bool, 실수, 음수, 중복 키, 생성 응답, 누락, 비정상 JSON, 잘린 응답은 측정값으로 사용할 수 없다.

## 승인, 자격 증명, 네트워크

일반 승인 파일로 S1을 열 수 없다. 전용 `state\count-only.json`은 명시적 승인 명령과
확인 문구를 거쳐 비공개 루트에 한 번만 생성한다. 유효 기간은 로컬 정책으로 900초다.
실행 ID, 커밋, 코드·계약·평가·요금 근거 digest, S1 행렬, 정확한 endpoint,
설치와 원장 ID, 네 모델, 4회, 생성 0회, 모든 금액 0을 대조한다.
별도 확인 전에는 승인하지 않는다. 합성 fixture는 캠페인·모드·식별자·원장이 달라 실제 권한으로 사용할 수 없다.

실행 시에만 별도 확인 후 Windows 콘솔에서 키를 비표시로 한 번 입력한다.
PowerShell 명령줄, 환경변수, 채팅창, 저장소, 영수증, 보고서에 키를 넣지 않는다.
처리 중 메모리와 격리된 작업 프로세스의 비공개 파이프를 사용한다. 종료 시 참조를 해제한다.
일반 사용자 계정 자체의 침해, 강제 메모리 덤프나 악성 로컬 프로세스에 대한 보호는 보장하지 않는다.
HTTPS 인증서와 호스트명을 검증하며 프록시 자동 탐색, 리디렉션 추종, 자동 재시도, 모델 대체,
생성 fallback을 사용하지 않는다. /v1/responses, chat, models, files, batches에는 접근할 수 없다.
기존 요청·응답 본문 한도는 각 1 MiB, 단일 통신은 최대 30초, 문항 전체는 90초다.

## 기록, 비용, 중단

1. Windows 전용 `live\b2-smoke.sqlite3`에 기존 SQLite 트랜잭션과 감사 체인을 유지한다.
   CLAIM → RESERVE → SENDING → RESULT → PASS를 구분한다. 전송 전에 0원 예약과 횟수를 확인한다.
   테스트 원장과 실제 측정 원장은 application ID, 경로 및 승인 범위가 다르다.
2. `CountOnlyReconcile`은 실행 및 승인 digest, 모델, 문항, 단계, 시도 ID와 번호, 시각, 요청
   digest, HTTP 상태, 요청 ID와 응답의 digest, 측정 수, 수수료와 결과를 대조한다.
   `ExportCountReport`는 `reports\b2\count-s1-<digest prefix>.json`에 요약을 저장한다.
   동일 결과는 재검증만 한다. 원문 및 오류 메시지는 저장하지 않는다.
3. 400은 잘못된 요청, 401은 인증, 403은 권한, 404는 미발견으로 구분한다.
   error.code 또는 error.type에 따라 지원하지 않는 모델이나 접근 불가능한 모델을 구분한다.
   429는 요청·토큰 한도 또는 할당량, 5xx는 서버 오류로 다룬다. 시간 초과, 연결 실패,
   연결 단절 및 기타 불확실한 완료는 성공으로 처리하지 않는다. 오류 이후 다른 모델로 넘어가지 않는다.
4. HOLD나 미확정 시 원장을 그대로 보존하고 대조·내보내기만 한다. 완료된 요청은 재전송하지 않는다.
   모델 사이에서 중단된 PARTIAL 상태는 같은 유효 승인 안에서만 명시적으로 다음 미시도 모델부터
   계속할 수 있다. 진행 중인 시도가 남았거나 승인 만료·손상·증거 불일치가 있으면 중단한다.
   무단 초기화나 승인 파일 교체, 영수증 삭제로 재개하지 않는다.
5. 공식 계산 요금은 USD 0이다. USD 3.69408은 가정값이고 USD 5는 미승인 후보액이다.
   생성 청구 상한 UNVERIFIED, 생성 BLOCKED, 운영 한도 USD 0을 유지한다. 계산 결과는
   생성 청구 상한이나 운영 예산 승인의 근거가 되지 않는다.

## Windows 업그레이드와 인수 기록

사용자가 인수한 B2.1-W 기록은 Windows 11 Education 빌드 26300, PowerShell 5.1.26100.10248,
Python 3.12.8, SQLite 3.45.3, Git 2.52.0.windows.1이다. 이전 버전은 384개 전부 통과,
도구 432회, 가상 작업 816회, 누락 0건, 합성 계산 56회, 합성 생성 52회, 영속성 및 원장 연속성 PASS다.
B3-A의 Cloud 결과와 구분한다.

기존 `%LOCALAPPDATA%\AI-Chem-B2-1-src`와 `%LOCALAPPDATA%\AI-Chem-B2-1`은 보존한다.
이전 marker에 커밋과 코드 digest가 결합돼 있으므로 원장이나 영수증을 새 버전으로 복사하지 않는다.
B2.1의 고정 tzdata wheel만 해시 검증 후 재사용한다. B3-A는 전용 소스와 별도 루트, 새 SQLite,
새 marker와 독립된 두 PowerShell 실행이 필요하다. 잘못된 루트는 설치를 시작하기 전에 차단한다.

## PART A · 키 없이 실행하는 Windows 11 / PowerShell 5.1 절차

이 단계의 커밋은 로컬에만 있다. 승인된 별도 전달이나 원격 게시 후에만 사용한다.
일반 사용자로 실행한다. 실행 정책을 변경하거나 임시 환경에서 설치하지 않는다.
오류 시 중단한다. 아래 명령은 기존 B2.1 설치가 정상인 사용자를 대상으로 한다.

### A1. 첫 창에서 기존 설치 확인 및 소스 준비

```powershell
$ErrorActionPreference = 'Stop'
$old = Join-Path $env:LOCALAPPDATA 'AI-Chem-B2-1'
$oldSrc = Join-Path $env:LOCALAPPDATA 'AI-Chem-B2-1-src'
$base = 'fc5b38b829bc4b97712479e8e3416ae9387adc29'
if ((git -C $oldSrc rev-parse HEAD) -ne $base) { throw 'old HEAD' }
$oldDirty = git -C $oldSrc status --porcelain --untracked-files=all
if ($LASTEXITCODE -or $oldDirty) { throw 'old source' }
$before = & (Join-Path $oldSrc 'scripts\windows\Invoke-AIChem.ps1') -Action PersistenceStatus -Runtime $old -ExpectedCommit $base -Json
if ($LASTEXITCODE) { throw 'old installation' }
$previous = ConvertFrom-Json -InputObject $before
if ($previous.persistence_status -ne 'PERSISTENCE_PASS' -or !$previous.second_receipt) { throw 'old receipts' }

$src = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-A-src'
$url = 'https://github.com/Kohn-Sham-Pople/AI-Chem.git'
$branch = 'codex/phase2-early-ei-c2-b3-a'
if (!(Test-Path -LiteralPath $src)) {
    git clone --single-branch --no-tags --branch $branch $url $src
    if ($LASTEXITCODE) { throw 'release not available' }
}
```

### A2. 공통 준비 (각 새 창에서 한 번)

인수 보고서의 B3-A HEAD 40자만 입력한다. API 인증정보를 입력하지 않는다.

```powershell
$ErrorActionPreference = 'Stop'
$head = Read-Host 'Reviewed B3-A Git SHA (40 hex digits)'
if ($head -notmatch '^[a-f0-9]{40}$') { throw 'expected SHA' }
$src = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-A-src'
$root = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-A'
Set-Location -LiteralPath $src
if ((git remote get-url origin) -ne 'https://github.com/Kohn-Sham-Pople/AI-Chem.git' -or
    (git branch --show-current) -ne 'codex/phase2-early-ei-c2-b3-a' -or
    (git rev-parse HEAD) -ne $head -or
    (git show -s --format='%P' HEAD) -ne 'fc5b38b829bc4b97712479e8e3416ae9387adc29') { throw 'identity' }
$dirty = git status --porcelain --untracked-files=all
if ($LASTEXITCODE -or $dirty) { throw 'source' }
$c = 'src/ai_chem_input/early_integration/AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json'
if ((Get-FileHash -LiteralPath $c -Algorithm SHA256).Hash -ne '3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635') { throw 'contract' }
$entry = Join-Path $src 'scripts\windows\Invoke-AIChem.ps1'
$opts = @{ Runtime=$root; ExpectedCommit=$head; Json=$true }
function Invoke-ChemB3Local([string]$Step, [hashtable]$Setup=@{}) {
    $raw = & $entry @opts -Action $Step -Lane offline @Setup
    if ($LASTEXITCODE) { throw $Step }
    $result = ConvertFrom-Json -InputObject $raw
    if ($result.commit -ne $head -or $result.actual_api_requests -ne 0 -or
        $result.actual_cost_usd -ne 0 -or $result.live_dispatch -ne 'HOLD' -or
        $result.live_api_approval -ne $false -or $result.operational_budget_nusd -ne 0) { throw 'guard' }
    return $result
}
$envCheck = Invoke-ChemB3Local EnvironmentCheck
$envCheck | Select-Object platform,python,sqlite,git,acl_api,runtime_exists
```

### A3. 첫 창에서 설치, 전체 오프라인 재생 및 첫 영수증

기존 B3-A 루트가 있으면 재초기화하지 않는다. 이전 wheel을 찾지 못하면 중단하고
기존 B2.1 설치를 확인한다. 전역 설치나 새 패키지는 필요 없다.

```powershell
if (!$envCheck.runtime_exists) {
    $wheel = Join-Path $env:LOCALAPPDATA 'AI-Chem-B2-1\tzdata-2025.2-py2.py3-none-any.whl'
    $init = Invoke-ChemB3Local InitializePersistent @{Wheel=$wheel}
    if (!$init.venv -or !$init.tzdata -or !$init.zoneinfo) { throw 'setup' }
}
$v = Invoke-ChemB3Local OfflineValidate
$m = $v.campaign
if ($v.offline_validation -ne 'PASS' -or $m.slots -ne 384 -or $m.fixture_pass -ne 384 -or
    $m.tool_calls -ne 432 -or $m.virtual_requests -ne 816 -or $m.missing -ne 0 -or $m.duplicates -ne 0) { throw 'campaign' }
$preview = Invoke-ChemB3Local TokenCountPreview
$plan = Invoke-ChemB3Local SmokePlan
$dry = Invoke-ChemB3Local SmokeDryRun
if ($plan.plan.example.count_requests -ne 56 -or $plan.plan.example.generation_requests -ne 52 -or
    $dry.smoke.disposition -ne 'COMPLETE' -or !$dry.smoke.full_replay -or
    $dry.smoke.totals.unresolved -ne 0 -or $dry.smoke.totals.token_count_requests -ne 56 -or
    $dry.smoke.totals.generation_requests -ne 52) { throw 'dry run' }
$p = Invoke-ChemB3Local CountOnlyPlan
if ($p.count_plan.requests.Count -ne 4 -or $p.count_plan.generations -ne 0 -or
    $p.count_plan.matrix -ne '1cecb60b5750206436d936ea8f7aaeb2be35fb51226ccc118b4aa1f1cc8cdbb4') { throw 'S1' }
$p.count_plan.requests | Select-Object model,case,stage,bytes
if ($dry.persistence_status -eq 'PERSISTENCE_NOT_RUN') {
    $first = Invoke-ChemB3Local PersistenceStart
} else {
    $first = Invoke-ChemB3Local PersistenceStatus
}
if ($first.installation -ne $v.installation -or !$first.first_receipt -or
    $first.persistence_status -notin @('PERSISTENCE_PENDING','PERSISTENCE_PASS')) { throw 'first' }
$first | Select-Object commit,installation,first_receipt,persistence_status | Format-List
```

첫 설치 ID와 영수증 digest는 로컬에서만 대조한다. 첫 창을 완전히 닫고 새 PowerShell을 열어
**A2만 다시 실행**한다. 새 창은 첫 실행의 에이전트보다 늦게 시작돼야 한다.

### A4. 두 번째 창에서 연속성, 상태, 승인 전제 확인

```powershell
$prior = Invoke-ChemB3Local PersistenceStatus
$prior | Select-Object installation,first_receipt,persistence_status | Format-List
if ($prior.persistence_status -eq 'PERSISTENCE_PENDING') {
    $verified = Invoke-ChemB3Local PersistenceVerify
} else {
    $verified = $prior
}
if (!$verified.second_receipt -or $verified.persistence_status -ne 'PERSISTENCE_PASS' -or
    $verified.first_receipt -ne $prior.first_receipt -or $verified.installation -ne $prior.installation) { throw 'continuity' }
foreach ($name in 'PersistenceStatus','Readiness','CostReconcile','ExportSmokeReport','CountOnlyPlan','CountOnlyStatus') {
    $r = Invoke-ChemB3Local $name
    if ($r.installation -ne $prior.installation -or $r.first_receipt -ne $prior.first_receipt -or
        $r.second_receipt -ne $verified.second_receipt -or $r.persistence_status -ne 'PERSISTENCE_PASS') { throw 'receipts' }
    if ($name -eq 'CostReconcile' -and ($r.smoke.disposition -ne 'COMPLETE' -or $r.smoke.totals.unresolved -ne 0)) { throw 'ledger' }
}
$r.count_only | Select-Object capability,approval,readiness,credential,interactive_console,observed,blockers
$r.smoke_readiness | Select-Object COUNT_FEE_EVIDENCE,COUNT_ONLY_READINESS,GENERATION_COST_BOUND,GENERATION_READINESS
$r | Select-Object commit,offline_functional,persistence_status,actual_api_requests,actual_cost_usd,operational_budget_nusd,live_dispatch
if (($r.count_only.blockers -join ',') -ne 'APPROVAL_REQUIRED' -or $r.count_only.approval -ne 'MISSING' -or $r.count_only.observed -ne 'NOT_RUN' -or
    $r.count_only.readiness -ne 'BLOCKED' -or $r.smoke_readiness.GENERATION_READINESS -ne 'BLOCKED') { throw 'review prior authority' }
```

예상 결과는 승인 없음, APPROVAL_REQUIRED, 미실행이다. **B3-A 인수는 여기서 중단한다.**

## PART B · 향후 B3-B에서만 사용할 절차

**이번 단계에서 실행 금지.** 실제 외부 전송을 별도로 승인하고 계정 권한과 당시 무료 정책,
처리 데이터 및 기관 규정을 확인한 후에만 사용한다. 승인 전에는 키를 준비하거나 입력하지 않는다.
일반 Windows 콘솔에서 A2로 검토한 SHA와 설치를 확인한다. 자동화·리디렉션·녹화 중인 콘솔을 사용하지 않는다.

### B1. 사용자 승인 (통신·키 입력 없음)

```powershell
$status = Invoke-ChemB3Local CountOnlyStatus
$status.count_only | Select-Object capability,approval,readiness,credential,interactive_console,observed,blockers
if ($status.persistence_status -ne 'PERSISTENCE_PASS' -or !$status.count_only.interactive_console -or
    $status.count_only.approval -ne 'MISSING' -or $status.count_only.observed -ne 'NOT_RUN' -or
    ($status.count_only.blockers -join ',') -ne 'APPROVAL_REQUIRED') { throw 'prerequisites' }
$scope = Invoke-ChemB3Local CountOnlyPlan
$scope.count_plan | ConvertTo-Json -Depth 8
$raw = & $entry @opts -Action CountOnlyApprove -Lane live
if ($LASTEXITCODE) { throw 'approval stopped' }
$approved = ConvertFrom-Json -InputObject $raw
$approved.count_only | Select-Object approval,expires,readiness
```

첫 문구는 `APPROVE COUNT_ONLY S1`으로 시작한다. 화면에 표시된 전체 문구와 범위를 직접 확인한다.
이미 발급된 승인에는 B1을 반복하지 않는다.

### B2. 승인된 S1 실행

별도 실행 확인 문구는 `RUN COUNT_ONLY S1`으로 시작한다. 요청 수를 대조한 뒤 입력한다.
이후 전용 키 프롬프트에서만 비표시 입력한다. Esc로 중단하면 원장 상태를 먼저 확인한다.

```powershell
$status = Invoke-ChemB3Local CountOnlyStatus
if ($status.count_only.approval -ne 'VALID' -or $status.count_only.readiness -ne 'READY_FOR_CONFIRMATION' -or
    $status.count_only.observed -notin @('NOT_RUN','PARTIAL') -or !$status.count_only.interactive_console) { throw 'not ready' }
$raw = & $entry @opts -Action CountOnlyRun -Lane live
if ($LASTEXITCODE) { throw 'STOP. Reconcile without retry.' }
$run = ConvertFrom-Json -InputObject $raw
$run.count_only | Select-Object observed,measured
```

### B3. 성공 또는 중단 이후 로컬 대조만 수행

새 창이면 A2부터 실행한다. B1·B2를 자동 반복하지 않는다.

```powershell
$check = Invoke-ChemB3Local CountOnlyReconcile
$export = Invoke-ChemB3Local ExportCountReport
if ($check.count_report.audit_tip -ne $export.count_report.audit_tip) { throw 'audit changed' }
$check.count_report | Select-Object source,disposition,measured,unresolved,generation_requests,budget_nusd,live_dispatch
$check.count_report.observations | Select-Object model,case,stage,http,input_tokens,disposition,failure
$export | Select-Object export
```

성공 조건은 네 모델 순서 일치, MEASURED 네 건, COMPLETE, 미확정 0, 생성 0, 예산 0,
HOLD 유지다. 원장·승인 파일·전체 영수증·로컬 경로는 공개하지 않는다. 모델 접근 권한이나
다음 유료 실행의 승인으로 확대하지 않는다.

## Cloud 검증 결과와 남은 조건

| 범위 | 결과 | 시간 |
|---|---|---:|
| 신규 COUNT_ONLY 및 Windows 통합 시험 | 90 + 20 = 110 통과 | 29.40초 |
| Python 3.9.19 / SQLite 3.46.0, 적용 회귀 | 1,556 통과, 2 deselected | 176.45초 |
| Python 3.12.14 / SQLite 3.53.1, Agent 전체 | 482 통과 | 131.44초 |

Linux, pytest 8.3.5에서 검증했다. [기존 적용 회귀 명령](ei_c2_a.md)을 유지했다.
JUnit 시험 ID 대조에서 B2.1의 1,446건 모두 유지, 신규 110건, 실패·오류·skip 0건이다.
Agent 482건과 신규 110건은 전체 적용 결과에 포함된다. 기존 EI 선택 범위 밖 1,605건은 미실행이다.
운영 제출 검증으로 이어지는 `test_preview_inputs_still_fail_production_validation`의
두 매개변수는 기존과 동일하게 제외했다. 신규 의존성은 없다.

`test_b3_count.py`와 `test_b3_windows.py`에서 합성 승인과 가짜 전송을 사용했다.
S1 네 모델의 실행, 격리된 작업 프로세스, 결과 검증, SQLite 재개·대조와 보고서 내보내기까지
확인했다. 키와 콘솔, Windows 전용 조건은 시험용 대역을 사용했다. 기존 전체 SmokeDryRun의
56회 계산과 52회 생성도 합성이다. 실제 외부 API 요청과 비용, HPC 접근은 모두 0이다.

B3-A의 실제 Windows 설치, ACL과 영속성 인수는 미실행이다. 게시·전달 이후 PART A가 필요하다.
실제 S1은 전용 승인 부재로 차단돼 있다. 콘솔 자격 증명, 네 모델에 대한 계정 권한, 응답과
요청 ID의 실제 형태, 실제 토큰 수는 확인하지 않았다. 무료 정책 변경 시 실행을 중단하고
근거를 다시 검토한다. 이 릴리스에 생성 비용 상한 검증이나 유료 실행 승인은 포함되지 않는다.
