# EI-C2-B2 · 합성 통신 시험과 실제 전송 경계

기준은 [B1](ei_c2_b1.md)의 `codex/phase2-early-ei-c2-b1` 커밋
`cdb42fdc183aaed543a427e8eff10cc23f712ae9`다. 작업 브랜치는 `codex/phase2-early-ei-c2-b2`다.
기준 트리는 `09277fe1445a085ab311f5c459a24f29981bbbc5`다.
B1의 Windows 검증은 임시 환경 기록이다. B2의 영속 설치나 실제 API 검증으로 승계하지 않는다.

**현재 실제 통신은 BLOCKED다.** 운영 한도는 USD 0이고 실제 승인과 검토된 요금 근거가 없다.
계정 크레딧의 과거 확인은 승인, 현재 잔액 또는 과금 상한의 근거가 아니다.
[EI-A](ei_a.md), [EI-B](ei_b.md), [C1](ei_c1.md), [C2-A](ei_c2_a.md)의
`LOCAL_OFF`, `SCRIPTED`, 오프라인 평가와 [M3](../step_1_4/m3_f_field_validation.md)는 그대로다.
실제 `API_SYNTHETIC` 진입점은 Windows 호스트의 명시적인 `SmokeRun` 한 단계로 한정한다.
일반 Python CLI와 B1 시험 transport에서는 계속 차단한다. HPC 패키지와 의존성은 변경하지 않는다.

## 1. Windows 11 설치와 비용 없는 검증

검토한 커밋을 전달받은 후 깨끗한 해당 저장소 루트에서 일반 사용자로 실행한다.
PowerShell 5.1 또는 7, Git for Windows 2.52.0, Python 3.12.8, SQLite 3.45.3이 대상이다.
출력된 HEAD를 인수한 SHA와 대조한다. 현재 Cloud 작업은 원격 Push를 하지 않는다.

```powershell
$ErrorActionPreference = 'Stop'
$head = git rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw 'HEAD' }
git show -s --format='%H %P %T' HEAD
if ((git branch --show-current) -ne 'codex/phase2-early-ei-c2-b2') { throw 'branch' }
if ((git rev-parse HEAD^) -ne 'cdb42fdc183aaed543a427e8eff10cc23f712ae9') { throw 'parent' }
if (git status --porcelain --untracked-files=all) { throw 'dirty' }
$c = 'src/ai_chem_input/early_integration/AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json'
git ls-files --eol -- $c
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $c).Hash -ne '3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635') { throw 'contract' }
$entry = (Resolve-Path .\scripts\windows\Invoke-AIChem.ps1).Path
$agent = @{ ExpectedCommit = $head; Json = $true }
& $entry @agent -Action EnvironmentCheck
if ($LASTEXITCODE) { throw 'environment' }
& $entry @agent -Action InitializePersistent -DownloadTzdata
if ($LASTEXITCODE) { throw 'setup' }
```

`-DownloadTzdata`는 처음에만 공개 PyPI의 SHA-256 고정 tzdata wheel을 내려받는다.
OpenAI 접속이 아니다. 이미 보유한 동일 wheel은 이 스위치 대신
`-Wheel .\tzdata-2025.2-py2.py3-none-any.whl`로 지정할 수 있다.
B1과 같은 `-PythonExecutable` 선택도 가능하다. 전역 pip, 환경변수, 실행 정책, ComfyUI는 건드리지 않는다.
`InitializePersistent`의 `installation` 값을 기록하고 PowerShell을 닫는다.

계약 하나만 `.gitattributes`에서 `text eol=lf`로 지정했다. `i/lf w/lf`인지 확인한다.
기존 CRLF checkout은 `CHECKOUT_LINE_ENDING_MISMATCH`, 그 외 내용 변경은 `CONTRACT_DIGEST_MISMATCH`로 거부한다.
변경된 파일은 보존하고 검토한 리비전을 새 디렉터리에 checkout한다. 전역 Git 옵션 변경이나 해시 예외 등록은 필요 없다.
평가 세트 `ko-eic1-1`은 버전과 문항의 canonical JSON을 검증한다.
`fe2d4846193a1adbdbd896ded168fc867e3ef280e11d10113b81a55bc6f0fa73`이 기준이다.
코드 식별자는 기존의 줄바꿈 정규화된 Python 소스를 쓰며 실제 리비전도 따로 고정한다.

### 별도 PowerShell 창에서 같은 저장소 루트로 돌아온 후

```powershell
$ErrorActionPreference = 'Stop'
$entry = (Resolve-Path .\scripts\windows\Invoke-AIChem.ps1).Path
$head = git rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw 'HEAD' }
$agent = @{ ExpectedCommit = $head; Json = $true }
foreach ($step in 'OfflineValidate','TokenCountPreview','SmokePlan','SmokeDryRun','LivePreflight','Readiness','SmokeStatus','CostReconcile','ExportSmokeReport') {
    $raw = & $entry @agent -Action $step
    if ($LASTEXITCODE) { throw $step }
    $r = ConvertFrom-Json -InputObject $raw
    if ($r.windows_persistence -ne 'PASS' -or !$r.same_installation_other_process) { throw 'persistence' }
    $raw
}
```

첫 창의 `installation`과 같고 두 번째 창에서 384건을 재개할 수 있어야 한다.
세 번째 창에서 `Readiness`, `SmokeStatus`를 반복하면 동일한 설치 ID, 슬롯 및 `audit_tip`을 확인할 수 있다.
임시 VM, TEMP나 사라지는 샌드박스의 결과는 상시 설치로 인수하지 않는다. PID 차이만으로 PC 재시작 후 존속이 보장되지는 않는다.
`LivePreflight`가 정상 종료해도 JSON의 `approval_state`, `blockers`, `smoke_readiness`를 확인한다.
현재 `APPROVAL_REQUIRED`와 `COUNT_TARIFF_UNVERIFIED`가 남아야 한다.

* 기본 위치는 `%LOCALAPPDATA%\AI-Chem`이다. 사용자 SID, DACL, 고정 디스크, 재분석 지점, 링크, venv 봉인을 확인한다.
  `venv`, `temp`, `offline`, `live`, `state`, `reports`, `audit`는 소스 폴더와 분리한다.
  비용과 감사 이벤트는 트랜잭션이 갈라지지 않도록 같은 전용 SQLite 파일의 `events`에 저장한다.
* 기존 B1 기록은 덮어쓰지 않는다. B2의 384건은 `offline\b2-campaign`, 결과는 `reports\b2`에 둔다.
  별도 `offline\b2-smoke.sqlite3`와 Windows 전용 `live\b2-smoke.sqlite3`는 application ID,
  코드 및 데이터 범위, 설치 ID가 다르다. `state\b2.id`와 두 원장을 함께 대조한다.
  `Test`, `Initialize`, `Validate`, `Readiness`도 유지한다. B1 전용 결과만 있으면 먼저 `InitializePersistent`를 사용한다.
* `SmokeDryRun`은 전용 합성 원장에서만 1회 실행한다. 완료 후에는 재검증만 한다. `SmokeStatus`는 상태,
  `CostReconcile`은 예약, 사용량, 시간, 비용 및 감사 대조를 제공한다. 둘 다 S6를 수행한다.
  `ExportSmokeReport`는 내용별 하위 폴더에 `smoke_plan.json`, `smoke_readiness.json`,
  `smoke_results.json`, `smoke_usage.csv`, `smoke_cost_summary.json`, `smoke_report.md`를 보존한다.
  기본은 offline이며 향후 실제 원장을 보려면 세 명령에 `-Lane live`를 붙인다.
* 계정 ID, 키, 원문 응답, 비공개 reasoning, 원본 입력과 개인 경로는 내보내지 않는다.
  OS 사용자 계정 침해, 동일 권한의 악성 프로세스나 전체 디렉터리 롤백을 방어한다고 주장하지 않는다.

## 2. 요청과 응답

[Responses create](https://developers.openai.com/api/reference/resources/responses/methods/create),
[입력 수 계산](https://developers.openai.com/api/docs/guides/token-counting),
[count 규격](https://developers.openai.com/api/reference/resources/responses/subresources/input_tokens/methods/count)을 적용했다.
`smoke_wire.Question`은 고정된 문항과 현재 세션에서 재검증한 합성 영수증만 사용한다.
자유 질문, 경로, 외부 파일, 기존 계정·연구·제출 데이터, 모델 지정 URL은 받지 않는다.

1. `POST https://api.openai.com/v1/responses/input_tokens`에는 `model`, `input`, `instructions`,
   `tools`, `tool_choice`, `parallel_tool_calls`, `reasoning`, `text`, `truncation`만 보낸다.
   `object=response.input_tokens`와 양의 정수 `input_tokens`를 검증한다. 응답에 모델 필드가 없을 때
   모델을 관측한 것으로 간주하지 않는다. `TokenCountPreview`에는 본문 대신 digest와 바이트 수만 나온다.
2. 생성에는 `POST https://api.openai.com/v1/responses`를 쓴다.
   `max_output_tokens`, `service_tier=default`(Standard), `store=false`, `background=false`,
   `stream=false`, `include=["reasoning.encrypted_content"]`는 생성 전용이다.
   두 요청의 직렬화 바이트, 모델, count 응답과 가격 근거를 연결하고 도구 결과가 추가되면 다시 계산한다.
   전송 직전 세션 권한·도구 근거·후보 바이트·승인·원장 상태를 다시 확인한다.
3. [함수 호출](https://developers.openai.com/api/docs/guides/function-calling)과
   [구조화 출력](https://developers.openai.com/api/docs/guides/structured-outputs)은 `strict=true`를 사용한다.
   병렬 함수, 내장 도구 및 재시도를 금지하고 필요한 다음 도구 하나만 제공한다. 마지막 요청은 답변 전용이다.
   `call_id`와 로컬 호출 ID는 구별한다. 상태 재검증 후 기존 `Session.dispatch`만 호출한다.
   사용자에게 표시할 사실은 모델 자유 서술 대신 검증한 로컬 반환값에서 구성한다.
4. [Reasoning](https://developers.openai.com/api/docs/guides/reasoning)은 medium으로 고정한다.
   암호화 항목과 함수·결과 연결은 해당 질문에서만 되돌린다. reasoning 원문은 감사·보고에 넣지 않는다.
   refusal, incomplete, 알 수 없는 항목, 서로 다른 모델 또는 티어, 사용량 누락, 재사용 ID, 복수 함수는 중단한다.
   `store=false`로도 [제공자 보존 정책](https://developers.openai.com/api/docs/guides/your-data)에 따른
   오용 모니터링 기록 등이 남을 수 있다.
5. 고정 호스트와 두 경로에만 인증서 검증이 켜진 HTTPSConnection을 사용한다.
   리디렉션, 자동 모델 대체, SDK 재시도, 디버그 출력은 없다. 본문과 응답은 각각 1 MiB, 도구는 64 KiB,
   질문당 도구 6회, 생성 7회, 외부 요청당 30초, 질문 전체 90초다. count도 시간과 횟수에 포함한다.
   취소·시간 초과 시 격리된 자식 프로세스를 종료·회수하고 늦은 결과는 버린다. 과금 취소는 보장하지 않는다.

## 3. 합성 결과와 비용

S0는 Git과 실행 환경, ACL, 원장, 가격·승인, 합성 자료 및 범위를 구분하여 점검한다.
아래 수치는 한 모델 기준이다. 실제 서버 결과는 전부 NOT_RUN이다.

|단계|자료와 검증|count|생성|도구|
|---|---|---:|---:|---:|
|S0|로컬 사전 검사|0|0|0|
|S1|G4의 count 전용 요청|1|0|0|
|S2|G4, 함수 없는 구조화 답변|1|1|0|
|S3|U2, 96/320, 차액 224, 미관측 예약 불명, 추가 수량 미확정|2|2|1|
|S4|S2와 R1 두 독립 세션, 현재 TERMINAL/UNKNOWN과 과거 PASS/HELD/PENDING 대조|6|6|4|
|S5|P1, FM과 AFM1 각 32슬롯 3,600초, 합계 230,400 슬롯초, 64 슬롯시간, 저장량 불명|4|4|3|
|S6|로컬 대조와 내보내기|0|0|0|

S5의 REVIEW는 WAIT_PARENT이고 계산 두 건은 WAIT_INPUT이다. DRAFT_ONLY 및 STATIC_DRAFT를 유지한다.
제출, 예약 해제 및 기준값 승격은 0건이다. 40058은 REJECTED, 40093은 과학 승인 PENDING을 유지한다.

[가격표](https://developers.openai.com/api/docs/pricing)의 Standard 참고표 `standard-ref-2026-12-27`을 사용한다.
모델별로 합성 생성 입력 33,280개와 출력 1,664개를 사용했다. 출력 중 reasoning 416개를 중복 과금하지 않는다.
독립 S1 count의 합성 입력은 2,048개다. 아래 단위는 USD다. 합성 count 비용은 시험에서만 0이다.

|모델 순서|합성 예약 합계|합성 usage 정산|예시 생성 상한|
|---|---:|---:|---:|
|[Luna](https://developers.openai.com/api/docs/models/gpt-6-luna)|0.014976|0.004160|0.033280|
|[Terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra)|0.149760|0.041600|0.332800|
|[Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol)|0.299520|0.083200|0.665600|
|[Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra)|1.198080|0.332800|2.662400|
|합계|1.662336|0.461760|3.694080|

예시는 생성 한 번에 입력 8,192개, 출력 1,024개, 모델별 최대 106,496/13,312개다.
모든 입력을 가장 비싼 12시간 쓰기 단가로 잡고 출력 전량을 예약한다. 캐시 적중 할인은 가정하지 않는다.
272,000개를 넘으면 캐시 포함 전체 요청에 Long 요율을 적용한다. 정산은 nUSD 정수로
일반 입력, 캐시 읽기, 30분·12시간 쓰기와 전체 출력을 구분한다. 임의 캐시 설정을 요청하지 않는다.

**USD 2 예시**에서 Luna 한 모델부터 권장한다. 처음 세 모델의 생성 상한은 1.03168이고 count 42회가 별도다.
네 모델 모두는 같은 한도에서 3.69408에 count 56회 비용을 더해야 한다.
각 모델의 count 고정 단가를 C라 하면 모델별로 14C가 추가된다. 단가를 확인하지 못하면 유료 한도는 산정 불가다.
4,096/512로 줄이면 생성 상한 1.84704지만 입력 초과나 불완전 답변으로 중단될 수 있다. 자동 예산 증액은 없다.
[크레딧](https://developers.openai.com/api/docs/guides/chatgpt-api-credits) 차감과 usage 추산 및 실제 청구는 별도다.

## 4. 향후 유료 전송 조건과 중단 절차

**현재 실행하지 않는다.** `VERIFIED_BOUND`는 수동 플래그로 켤 수 없다.
공식 count는 해당 요청의 모델 입력 수를 알려준다. count 호출 자체의 단가와 실제 과금 전 범위의 추가분을 보장하는 근거는 확인되지 않았다.
따라서 `smoke_policy.REVIEWED_TARIFFS`는 비어 있다. 첫 count 전에 적용 가능한 모델별 고정 비용,
생성의 추가 과금 입력 상한, 가격표·기간·모델 조합을 독립적으로 검토하여 근거 digest와 함께 릴리스에 고정해야 한다.
고정 단가가 0인 경우에도 근거가 필요하다. 운영자 승인 파일로 이 검사를 대체할 수 없다.
가격·모델 검토 후 코드를 바꾸면 기존 설치 ID나 승인 자료를 새 리비전에 자동 승계하지 않는다.

* 코드가 준비되면 `TECHNICALLY_READY`, `READY_FOR_APPROVAL`을 구분한다.
  사용자가 별도로 지정한 실제 범위는 전용 비공개 `state\smoke-approval.json`에만 둔다.
  키는 넣지 않는다. `smoke_policy.Grant` 필드만 허용한다. `approval_id`는 32자리 소문자 hex,
  `campaign=smoke-b2`, `operation=SMOKE` 또는 S2 전용 `IDENTIFY`, `mode=API_SYNTHETIC`,
  `scope_digest`는 해당 설치의 commit·코드·계약·문항·요금·정책·endpoint·medium·합성 전용 조건에 연결된다.
  `models`, `stages`는 표 순서의 부분집합, `model_limits`는 모델별 nUSD 배열이다.
  `not_before`, `expires`는 Unix 초, `duration`은 전체 초다.
  `total_limit`, `daily_limit`, `request_limit`은 nUSD, `max_requests`, `max_counts`,
  `max_generations`, `input_limit`, `output_limit`은 각각 양의 정수 한도다. count 전용은 생성 0도 가능하다.
  승인 생성 CLI는 없다. 만료는 `EXPIRED`이며 모델이 이 파일에 접근할 수 없다.
* `APPROVED_FOR_SMOKE`에서 한 번에 승인 순서상의 한 모델, 한 단계만 사용자가 명시한다.
  모델·단계·합성 범위·가격표·기관 외부 endpoint·최대 횟수·금액·저장 범위를 확인하고 화면 문구를 입력한다.
  [키 안전 지침](https://help.openai.com/en/articles/5112595-best-practices-for-api-key-safety)에 따라
  본인 전용 PC의 비표시 콘솔 입력을 사용한다. 키는 해당 단계 동안만 메모리와 전용 자식 stdin 파이프에 전달한다.
  Esc로 취소한다. 명령행, 채팅, 환경변수, 파일, 로그에 입력하지 않는다. Python 문자열 완전 소거는 보장하지 않는다.
* 요청 별칭과 정확히 같거나 검토된 `provider.REVISIONS`의 정확한 대응만 허용한다.
  최초 `IDENTIFY`는 S2 한 번, 도구 0개, 메타데이터와 비용만 검사한다. 미확인 날짜 리비전은 격리하고
  기타 미확인 문자열은 digest만 남긴다. 응답으로 매핑을 자동 등록하지 않는다.
* 아래는 **후속 검토·실제 승인 후에만** 첫 모델의 S1을 실행하는 형식이다. 현재 Cloud에서 실행하지 않는다.

```powershell
& $entry @agent -Action SmokeRun -Lane live -Model gpt-6-luna -Stage S1
& $entry @agent -Action SmokeStatus -Lane live
& $entry @agent -Action CostReconcile -Lane live
& $entry @agent -Action ExportSmokeReport -Lane live
```

단계별로 중단하고 확인한다. SQLite `BEGIN IMMEDIATE`로 캠페인 단일 시도, KST 일일 한도와 승인 한도,
선예약, 전송 직전 기록, 응답과 정산을 직렬화한다. 원장에 기록된 최대 비용과 실제 사용량,
입력 차이 및 응답 ID digest를 대조한다. 승인·가격 변경, 타 세션 ID 충돌, 입력 차이, 미확정 과금,
401/403/429/5xx, 크레딧 소진, 잠금·손상은 후속 진행을 멈춘다. 예약 후 미전송은 RESERVED,
전송 여부나 과금 불명은 USAGE_UNKNOWN으로 보수적으로 유지한다. 미완료 시도도 재사용하지 않는다.
재시작하면 결과 조회와 S6 대조부터 한다. 파일 삭제, 원장 교체, 자동 정산·재전송을 하지 않는다.
내부 정산에는 외부 청구 대조가 포함되지 않는다. 사용자가 제공자 사용 기록과 별도로 대조해야 한다.
이 구현은 설치당 하나의 고정된 운영 캠페인만 다룬다. 완료·중단 캠페인을 초기화하거나 새 승인으로 덮지 않는다.

## 5. 회귀와 인수 한계

[C2-A 안전 범위](ei_c2_a.md#linux-개발-환경의-오프라인-재현)에서 기존 고유 시험 1,247건과
신규 106건을 구분한다. 운영 검증 매개변수 2건을 계속 제외한다. 별도 Python 3.12의 Agent 시험은 중복 가산하지 않는다.
회귀에는 독립 checkout 두 가지, 키 공급 중단과 격리 프로세스의 가짜 HTTPS, 실제 통신 차단 감시,
동시 실행과 중단 지점별 재시작, 두 원장 혼용 거절, 세션 충돌, S0–S6 및 384건 재현이 있다.
기존 슬롯은 독립 384개, 모델별 96개, 도구 432회, 가상 요청 816회다. 별도 smoke 56+52회와 합치지 않는다.
Cloud의 Linux 공통 경로 통과로 Windows 네이티브 ACL, PowerShell, 현장 PC 영속성, 실제 인증,
서버 티어·모델·strict schema·usage·토큰 계산 호환성이나 모델 품질을 인수하지 않는다.

EI-C2-C 전에 네이티브 설치 재개와 독립 프로세스 검증, 가격과 상한 검토, 실제 합성 통신 범위 승인,
모델별 서버 호환성, 미확정 비용 해소, 정식 평가용 새 승인·한도·원장이 필요하다.
`APPROVED_FOR_EVALUATION`은 이 단계에서 발급하거나 사용하지 않는다. 연구 계산 권한과는 독립이다.
AT15–17의 로컬 판정, 권한·필드 제한, 독립 M3 주기, `LIVE_DISPATCH=HOLD`를 유지한다.
