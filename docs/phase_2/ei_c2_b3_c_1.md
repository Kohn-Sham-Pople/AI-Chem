# EI-C2-B3-C.1 · S2 네 모델 실행 경로와 오프라인 인수

## 범위

기준은 [B3-C](ei_c2_b3_c.md) `d58e5f0d08de72a23d8676c6f7898421ae78714d`다.
B3-C.1은 G4 한 문항의 네 모델 순차 평가 경로를 제공한다. Cloud 인수 범위는 합성 실행이다.
운영 승인은 없고 예산은 0이며 실제 전송과 계산 제출은 차단된다. B4 결정은 별도로 남는다.

| 항목 | 근거와 한계 |
|---|---|
| 기존 계약 | SHA-256 `3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635`, Git blob `94fcd17b451f96b9dec17a6148bd6e4be548bf52` |
| 과거 실측 | [B3-A](ei_c2_b3_a.md) G4 S1 네 건의 사용자 보고. 순서대로 349, 349, 408, 349토큰, HTTP 200, COMPLETE, 생성·미확정 0건. Cloud는 원본 영수증을 보유하지 않는다. |
| 이전 시스템 | 사용자 보고로 Windows 11 Education 26300, PowerShell 5.1, Python 3.12.8, SQLite 3.45.3에서 B3-C 두 창 통과. C.1 실제 Windows 인수는 미실행이다. |
| S1 행렬 | `1cecb60b5750206436d936ea8f7aaeb2be35fb51226ccc118b4aa1f1cc8cdbb4` |
| S2 행렬 | `266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e` |

## S0부터 S6까지

S0는 로컬 점검이다. S1 네 건의 기존 측정값은 과거 관측으로 유지한다.
기존 질문의 입력만 같아도 S2의 생성 시도마다 새 count가 필요하다. S2의 계획은 아래와 같다.
각 행은 turn 1의 count와 generation 한 쌍이다. 다음 모델은 이전 모델의 비용이 확정되고
평가가 통과한 뒤에만 진행한다. 실패 시 중지하고 S6 로컬 대조만 한다.

| HTTP 순번 | 모델 | count 바이트 | generation 바이트 | 생성 wire SHA-256 앞 10자리 |
|---|---|---:|---:|---|
| 1, 2 | gpt-6-luna | 2549 | 2689 | b1a0094ad2 |
| 3, 4 | gpt-6.1-terra | 2552 | 2692 | e24589504c |
| 5, 6 | gpt-6.2-sol | 2550 | 2690 | 96adb0737e |
| 7, 8 | gpt-6.3-astra | 2552 | 2692 | 581501cad9 |

`smoke_wire.s2_matrix`가 기존 Question으로 두 본문을 만든다. `smoke_policy.s2_plan`이
순번·모델·case·stage·turn·종류·경로·크기·canonical SHA-256과 공통 및 wire digest를
결합해 검토값과 대조한다. 입력 8192는 로컬 제한이다. medium, Standard의 wire 값 default,
출력 1024, store=false, strict schema, 도구 없음, 병렬 도구 호출 없음, truncation disabled를 유지한다.
출력의 함수 호출을 실행하지 않는다. Count와 생성의 전체 계획은 56/52, 실제 S1 이후 52/52,
향후 실제 S2를 모두 마친 뒤 48/48이다. S3–S5의 운영 실행 권한은 없다.
기존 SmokeDryRun의 합성 56/52와 독립 S2 합성 4/4는 회귀 자료로만 사용한다.

## 비용 근거 변경 검토

2026-12-27 UTC에 공개 문서를 조회했다. 네 모델의 Global Standard 텍스트, 기본 30분 캐시,
유료 내장 도구와 추가 서비스 없음이 비교 가정이다. 수신 바이트의 SHA-256을 대조했다.

| 근거 | SHA-256 | 적용 범위 |
|---|---|---|
| [가격](https://developers.openai.com/api/docs/pricing) | `8971453f77d6b98be125f3a2c3d55813c42c1708be682152f29284e4d2037ec2` | B3-C와 동일 |
| [토큰 계산](https://developers.openai.com/api/docs/guides/token-counting) | `0fec11d8990132e27b9a4a35bd90d3190d01941319a66fa4591b7a3e292f246c` | B3-C와 동일. 모델이 받을 입력을 센다. |
| [API 참조](https://developers.openai.com/api/reference/) | `9545c5d1ed501c2761d2ba6a8c80d6fd3f1df3dc1bac2f106b455cd080b44227` | B3-C와 동일 |
| [프로젝트 관리](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform) | `70b16e229fcb1034bb16673de4c1fb1ecb3b22cfe80dd2e467dcbca146fb7e82` | 월별 지출 한도, 알림, 집행 지연 확인 |

프로젝트와 조직의 월 한도는 각각 설정한다. 알림만으로 전송이 중지되지 않는다.
Enforce a hard limit도 집행 시차에 소폭 초과할 수 있다. 키별 월 한도도 별도이며
적용 지연이 가능하다. 각 설정은 프로젝트 내부의 nano-USD 원장과 독립적이다.
계정의 설정·가격 특약·모델 접근권·처리 지역은 조회하지 않았다. 공개 문서의 검토일 이후
유효 기간은 가정하지 않는다. 운영 근거에는 별도의 시작·만료와 가격·모델·요청 범위가 필요하다.

기존 [B2.1](ei_c2_b2_1.md) 단가와 B3-C의 출력 규칙은 유지한다. 출력 1024에 reasoning이
포함된다. 출력이 충분한지, 동일 count가 청구 입력의 상한인지, 실패·중단·부가 비용까지
보장되는지는 여전히 미확인이다. 정책은 네 모델을 독립적으로 검증한다. 현재 모두
BOUND_UNVERIFIED이고, 네 모델 중 한 모델만 미확인이어도 배치 전체를 보류한다.

## 수치 재현

`s2.plan`은 기존 `generation_review.report`의 모델별 13건을 한 요청으로 환산하고
기존 단계 합계 및 전체 금액과 대조한다. 아래 단위는 USD다. 모든 행은 ESTIMATED다.

| 가정 | Luna | Terra | Sol | Astra | S2 4건 | 전체 52건 |
|---|---:|---:|---:|---:|---:|---:|
| C | 0.0005469 | 0.005469 | 0.011056 | 0.043752 | 0.0608239 | 0.7907107 |
| F | 0.0013312 | 0.013312 | 0.026624 | 0.106496 | 0.1477632 | 1.9209216 |
| G | 0.00256 | 0.0256 | 0.0512 | 0.2048 | 0.2841600 | 3.6940800 |
| I | 0.001536 | 0.01536 | 0.03072 | 0.12288 | 0.1704960 | 2.2164480 |
| J | 0.263268 | 2.63268 | 4.62536 | 18.50144 | 26.0227480 | 338.2957240 |

출력은 모두 1024다. C는 기존 S1 실측 입력 반복, F는 8192 일반 입력, G는 8192 전량
12시간 쓰기, I는 8192 전량 30분 쓰기다. J는 Luna·Terra에 context 1,050,000,
Sol·Astra에 명시된 최대 입력 922,000을 대입한 30분 쓰기 스트레스 분석이다.
입력 272,000 초과로 J에만 Long을 적용한다. J의 입력을 전송하도록 설정하지 않았다.

| S2 | 일반 입력 기준 | 출력 | 쓰기 추가분 |
|---|---:|---:|---:|
| C | 0.0039919 | 0.056832 | 0 |
| F | 0.0909312 | 0.056832 | 0 |
| G | 0.0909312 | 0.056832 | 0.1363968 |
| I | 0.0909312 | 0.056832 | 0.0227328 |
| J | 20.75 | 0.085248 | 5.1875 |

일반 입력 기준액에는 쓰기와의 차액만 더한다. 모델별 세부 내역은 JSON의
`plan.scenarios.<조건>.models.<모델>`에 정수 nano-USD로 제공한다.
비교값에는 할인과 미확인 서비스료를 가정하지 않았다. I에서 Astra가 약 72.07%다.
J는 예상 청구액이나 공식 상한을 나타내지 않는다.

### 정책 결정

| 정책 | USD 5 전체 후보의 추정 적합성 | 지출 보장 | 지금 실행 |
|---|---|---|---|
| 현행 §7.2 엄격 정책 | C/F/G/I는 52건 적합, J는 S2도 초과 | 네 모델 공식 상한 미확보 | 0건. 상한·계정·운영 승인·S2 예산 필요 |
| 잔여 위험 수용 제안 | 동일한 가정, I의 전체 잔액 USD 2.783552 | 초과 가능, 공식 보장 없음 | 0건. 계약 변경 및 사용자 결정 전에는 사용 금지 |

USD 5는 전체 미승인 후보이며 S2 배정액은 미정이다. 과거 USD 91은 현재 예산과 무관하다.
I의 누적 비용은 모델 순서대로 0.001536, 0.016896, 0.047616, 0.170496이다.
J에서 5달러를 한 모델에만 가정하면 S2 Luna·Terra·Sol은 각각 1건, Astra는 0건이다.
순서대로라면 처음 두 건의 합은 2.895948이고 세 번째까지 7.521308이다.
실제 실행에서 모델을 임의로 제외하거나 더 저렴한 모델로 대체하지 않는다.

**미승인 문서상 제안**. Phase 2 Early Integration v1.0 §7.2 표의 ‘토큰·금액’ 행
“가격표 버전이 없거나 다음 요청의 최대 비용을 계산하지 못하면 호출 보류”와 이어지는
“동시 요청은 예상 최대액을 먼저 예약하고 실제 과금 사용량을 대조한다”의 적용 조건을
수정해야 한다. 예외를 논의한다면 G4 S2에만 한정하고 최대 동시 요청 1건, 입력 8192,
출력 1024, G의 모델별 추정액 및 단계 합계 0.28416을 예시 내부 중단선으로 둔다.
사용자가 별도 한도를 결정해야 하며 미확정·비용 초과·추가 과금·단가 불일치 시 즉시 중지한다.
이미 전송한 요청의 초과 청구 및 외부 한도 지연 위험이 남는다. 이 제안은 원본 계약을
변경하지 않으며 운영 옵션이나 승인 유형으로 구현하지 않았다.

## 명령별 경계

기존 Windows `Invoke-AIChem.ps1` → 격리된 `agent.py` → `smoke_actions.commands` →
`s2_actions.commands` 순서다. 기존 일반 SmokeRun, CountOnlyApprove, CountOnlyRun은
B3-C.1에서 차단한다. `LIVE_OPERATIONS`는 비어 있다. 기존 CountGrant는 이전 버전의
S1 범위에만 해당하며 S2 전송기를 만들 수 없다.

| 명령 | 효과 |
|---|---|
| S2History | 두 선행 설치의 원래 marker·DB와 영수증을 읽기 전용으로 재검증한다. S1은 B3-A에서만 확인한다. |
| S2Plan | 위 행렬, 비용, 승인과 무관한 전체 후보 예산을 출력한다. |
| S2Preflight | 설치 영수증·모의 실행·원장 미결·모델별 근거·계정·예산·승인·콘솔 가능성을 구분한다. 키를 읽지 않는다. |
| S2Rehearsal | 별도 s2-offline 원장에서만 Replica를 호출한다. 첫 실행만 허용하고 기존 원장이 있으면 재생 결과를 반환한다. |
| S2Run | 미래용 Windows 전용 진입점이다. 명시적 live 선택, 검토한 SHA, 콘솔, 아래 모든 근거가 필요하다. 현 릴리스에서는 승인과 상한 부재로 전송 불가다. |
| S2Reconcile | 현재 로컬 원장을 다시 읽는다. 유효기간이 지난 승인으로 재개하지 않는다. |
| ExportS2Report | 검증한 결과와 계획을 비민감 JSON으로 저장한다. 같은 내용은 같은 파일을 재검증한다. |

### 전송 전 검증

1. 새 설치에는 별도 s2-offline DB, 기존 회귀용 offline DB 및 Windows 전용 live DB가 있다.
   각 DB의 application ID, INIT, 파일 식별자와 설치 위치를 marker에 결합한다.
   이전 설치의 S1, 합성 원장, 영수증, 승인 권한을 이전하지 않는다.
2. 사용자별 ACL로 보호되는 state의 전용 `s2-approval.json`만 엄격한 S2Grant로 판독한다.
   발급 기능은 없다. 승인 ID가 1회 실행 ID이며 릴리스·코드·계약·운영자 SID digest·설치·원장 ID와
   최초 audit tip·두 영수증·과거 기록 및 합성 실행 digest·행렬·모델 순서·두 endpoint·tier·
   가격 및 계정 근거·유효 기간·요청 8건(count 4, 생성 4)·모든 금액 한도에 결합된다.
   파일 소유자나 운영자 확인만으로 청구량 보증을 등록할 수 없다.
3. `Grant.verify`는 S2Grant만 전용 검증으로 보낸다. 네 모델의 `BillingProof` 및
   `S2Terms`는 소스에서 검토된 범위와 기간에만 유효하다. 두 운영 등록 목록은 비어 있다.
   필요 근거는 동일 요청의 청구 입력 상한, 미수신·실패와 부대 비용까지의 적용 범위 및
   실제 계정에 대한 Standard 단가 유효성이다. 키를 조회하여 계정을 자동 판정하지 않는다.
4. 네 모델의 최대 비용을 산출해 요청별·모델별·단계별·일일·캠페인별 금액과 먼저 비교한다.
   하나라도 부족하면 무료 count도 보내지 않는다. 한 번의 실행에 할당한 전용 잔액을 가정한다.
   다른 프로그램의 계정 지출이나 조직 전체의 예약을 통제하지 않는다.
5. 사용자 승인과 대화형 실행 확인을 분리한다. 승인 재검증 후 전용 소모 기록
   `state/s2-consumed`를 한 번만 생성한다. 그 뒤 장애가 발생해도 자동 해제하지 않는다.
   설치·영수증·Git·원장·승인·유효시각 및 전송 직전 정확한 본문을 다시 확인한다.
   같은 사용자 권한의 고의적 전체 파일 복원이나 변조를 막는 외부 증명은 제공하지 않는다.

### 순차 처리와 S6

`s2.execute`는 빈 원장에서만 시작한다. 기존 Stage가 CLAIM, RESERVE, SENDING, RESULT와
PASS 또는 STOP을 저장한다. SQLite BEGIN IMMEDIATE 안에서 순번, 계획, 중복, 금액,
KST 일자, 승인 및 시각을 확인한다. HTTP 중에는 DB 트랜잭션을 잡지 않는다.
전송 전 각 한도에 대해 정산액 + 미결 예약 + 별도 미확정 노출 + 신규 예약액을 검사한다.
동일 비용은 한 범주에만 포함한다. 날짜가 바뀌어도 총액과 미확정 노출을 유지한다.

* S2Channel은 전용 승인·확인 이후 Windows 비표시 콘솔을 사용한다. 고정 HTTPS POST
  api.openai.com의 /v1/responses/input_tokens와 /v1/responses만 허용한다.
  검증된 TLS, 격리된 워커, 응답 최대 1 MiB, 요청 30초와 질문 90초 제한을 사용한다.
  redirect, 재시도, 임의 endpoint와 모델 대체는 없다.
* 새 count의 요청·응답 digest와 측정량, 모델, 가격 및 양쪽 wire에 결합된 영수증을 재계산한다.
  동일 시도의 직전 정산된 count와 일치해야 생성 예약이 가능하다.
* usage의 입력과 읽기·쓰기, 출력과 reasoning의 포함 관계를 검사한다.
  응답 완료와 문항 채점은 독립적이다. 귀속 가능한 거절·incomplete·구조 오류도 과금할 수 있다.
  `usage_scope=OBSERVED_ONLY`이며 미수신·손상·usage 누락 시 실제 금액은 미확정이다.
  예약과 관측액 중 큰 금액을 보전하며 초과 관측액과 차이를 남긴다.
* 중단 시 보고서와 원장만 대조한다. 결과 불명은 UNKNOWN_EXPOSURE, 초과는 OVER_LIMIT이다.
  완료한 모델이 있더라도 다음 모델부터 재시작하지 않는다. 단계 사이 프로세스 손실도 HOLD다.
  실제 사고는 제공자 청구 기록과 대조해야 한다. 재전송이나 파일 삭제로 복구하지 않는다.
* 합성 완료 기준은 각 모델 2048 입력, 128 출력(32 reasoning 포함), 도구 0이다.
  정산은 순서대로 268800, 2688000, 5376000, 21504000 nUSD다.
  총예약 113664000 nUSD, 최종 29836800 nUSD, 미결·미확정·중복·누락 0건이다.
  테스트 데이터의 비용이며 실제 청구 또는 과학적 성능 측정은 없다.

## Windows 11 · PowerShell 5.1

**별도 검토와 게시 완료 후에만** 일반 사용자 권한으로 아래 두 창을 사용한다.
이 로컬 커밋은 게시하지 않았다. 프롬프트에는 검토된 C.1 커밋 SHA만 입력한다.
B3-A와 B3-C의 기존 프로그램을 종료한다. 이전 소스 및 설치를 보존한다.
새 위치는 %LOCALAPPDATA% 아래 AI-Chem-B3-C-1-src 및 AI-Chem-B3-C-1이다.
과거 DB의 sidecar가 남아 있거나 검사에 실패하면 중단하고 원본을 보존한다.
기존 B3-A의 해시 고정 tzdata wheel을 재사용한다. 패키지 설치 권한이나 키는 요구하지 않는다.

### 첫 창

기존 소스·설치 및 S1 검증, 새 설치, 384 평가, 기존 합성 회귀, 별도 합성 S2와 비용 검증 후
첫 영수증을 기록한다. 이전 기록의 digest는 C.1에만 저장한다. 완료 메시지 후 창을 닫는다.

```powershell
$ErrorActionPreference = 'Stop'
$head = Read-Host 'Reviewed B3-C.1 commit (40 hex digits)'
$src = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-C-1-src'
$branch = 'codex/phase2-early-ei-c2-b3-c-1'
$url = 'https://github.com/Kohn-Sham-Pople/AI-Chem.git'
if ($head -notmatch '^[a-f0-9]{40}$') { throw 'SHA' }
if (!(Test-Path -LiteralPath $src)) {
    git clone --single-branch --no-tags --branch $branch $url $src
    if ($LASTEXITCODE) { throw 'Release unavailable' }
}
if ((git -C $src rev-parse HEAD) -ne $head) { throw 'Commit mismatch' }
$dirty = git -C $src status --porcelain --untracked-files=all
if ($LASTEXITCODE -or $dirty) { throw 'Source changed' }
& (Join-Path $src 'scripts\windows\Invoke-B3C1Offline.ps1') -Part 1 -ExpectedCommit $head
```

### 새 독립 창

```powershell
$ErrorActionPreference = 'Stop'
$head = Read-Host 'Reviewed B3-C.1 commit (40 hex digits)'
$src = Join-Path $env:LOCALAPPDATA 'AI-Chem-B3-C-1-src'
if ($head -notmatch '^[a-f0-9]{40}$' -or (git -C $src rev-parse HEAD) -ne $head) {
    throw 'Commit mismatch'
}
$dirty = git -C $src status --porcelain --untracked-files=all
if ($LASTEXITCODE -or $dirty) { throw 'Source changed' }
& (Join-Path $src 'scripts\windows\Invoke-B3C1Offline.ps1') -Part 2 -ExpectedCommit $head
```

설치와 두 번째 영수증, 이전 기록 불변, S2 원장과 차단 사유를 확인한다.
예상 결과는 PERSISTENCE_PASS, 합성 COMPLETE, 운영 BLOCKED, HOLD, 실제 요청과 비용 0이다.
출력된 JSON은 신규 설치의 `reports\b2\s2-<digest 앞 24자>.json`이다. 원문·헤더·키·실제
승인 파일을 내보내지 않는다. Cloud에서는 이 Windows 인수를 수행하지 않았다.

## 다음 결정

오프라인 인수 후 사용자가 결정할 사항은 공식 근거를 확보할 때까지 유지할 엄격 정책,
또는 정식 계약 개정을 검토할지 여부다. 후속 검토에서 계정별 적용 근거와 가격 유효 기간,
전용 예산과 각 한도, 별도 승인의 발급·검증 방법을 확정해야 한다. 이 릴리스에는 운영 등록이나
예외 선택 기능이 없다. 인수 성공 자체로 B4, 모델 평가, HPC 또는 연구 입력 사용을 허용하지 않는다.

## Cloud 회귀 기록

Linux, pytest 8.3.5, umask 077, 각 실행별 새 임시 디렉터리를 사용했다.
[기존 EI 적용 범위](ei_c2_a.md)를 유지했다.

| 묶음 | 결과 | 소요 시간 |
|---|---:|---:|
| 신규 S2 집중 시험 | 100 통과 | 72.90초 |
| Python 3.9.19, SQLite 3.46.0 적용 회귀 | 1759 통과, 2 제외 | 270.78초 |
| Python 3.12.14, SQLite 3.53.1 Agent | 685 통과 | 206.92초 |

JUnit 시험 ID로 B3-C 1659개 보존과 신규 100개를 확인했다. 실패·오류·누락·skip은 없다.
3.12 결과와 집중 시험은 적용 회귀에 포함되므로 합산하지 않는다. 기존 범위 밖 1605개는
실행하지 않았고, 운영 제출 검증으로 이어지는 test_preview_inputs_still_fail_production_validation
매개변수 2개를 기존과 같이 명시적으로 제외했다.

신규 시험은 G4 고정, 입력·도구·지시·단가·승인 변조, 한도 경계, 두 프로세스 경합, KST 날짜
변경, 예약 전후 및 정산 중 프로세스 손실, 두 번째 모델 오류, HTTP 오류·잘림·redirect·연결 실패,
usage 누락, ID 중복, 과금 초과, 거절·미완료·구조 오류, 설치 및 영수증 연속성을 다룬다.
가상의 유효 근거를 쓰는 시험은 먼저 전송 경계를 대역으로 교체하고, 빈 운영 등록 목록이
같은 자료를 거부하는지 확인한다. 원격 실행이나 실제 승인은 없다.

초기 경합 시험에서 진행 중인 요청의 차단 사유를 CAMPAIGN_HELD로 바로잡았다. 이후 기존
SQLite 경합 시험에서 다른 커밋이 삭제한 rollback journal을 검사하던 중 FileNotFoundError가
발생했다. 쓰기 잠금 획득 전 사라진 -journal만 다루고 잠금 직후 경로를 재검증한다.
읽기 전용 원장, 교체된 파일, 권한 오류, WAL과 SHM은 예외에 포함하지 않는다.
