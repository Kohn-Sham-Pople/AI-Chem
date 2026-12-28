# EI-C2-B4-B2 개인 연구 계정 점검 및 S2 G4 오프라인 인수

**현재 유료 실행은 차단되어 있다.** 계정은 확인하지 않았고 운영 예산은 0이다. [개인용 부속 개정안](ei_c2_b4_b2_policy.md)과 [규범값](ei_c2_b4_b2_policy.json)은 PROPOSED다. 대시보드에서 보이는 사실은 출처를 표시하고 점검할 수 있다. 공급자의 실패 과금과 부가비용 적용 조건까지 확인할 수 있는 근거는 아직 없다. 실제 키가 어느 프로젝트에 속하는지도 현 단계에서는 독립적으로 확인할 수 없다.

## 계승과 적용 범위

- [B4-B1](ei_c2_b4_b1.md)의 HEAD는 `b8d71080ed717a046945ae937042196c2c0cc01d`, 부모는 `2511e7e0192e7531d2d88a5f1fcc96932ca9f85c`, 트리는 `f77a132a171bf38bc6aaaaac4849d32e2b2544e9`다. 새 릴리스는 이 HEAD의 단일 자식으로 고정한다.
- 이전 Windows 인수는 사용자가 확인한 PERSISTENCE_PASS, OFFLINE_FUNCTIONAL_PASS다. 384/384, 도구 432, 가상 요청 816, 누락·중복 0, 메모리 HTTP 4+4, 29,836,800 nUSD 정산과 Terra 중단을 계승한다. B3-A S1의 349/349/408/349는 그 당시의 실측 참고값이다. Cloud에서 실계정이나 해당 원장을 읽거나 복원하지 않았다.
- 원본 §7.1~7.3, 원본 JSON, [B4-A](ei_c2_b4_a_policy.md), 독립 확인 방식과 STRICT는 유지한다. `account.inspect`는 여전히 동일 출처 쌍과 키 지문을 요구한다. `account.REVIEWED_SOURCES`는 비어 있다. 개인용은 별도 정책 ID를 고르며 공통 발급·소모 파일을 쓴다. 계정 기록을 독립 Source로 등록하거나 S1 권한을 승격하거나 실패 시 다른 정책으로 재시도할 수 없다.
- 변경안은 **사용자가 관측한 한 전용 프로젝트의 계정 사실**을 OPERATOR_ATTESTED로 수용할 수 있게 한다. 기존 검토를 마친 무료 S1만 있거나 신규 미사용인 경우만 허용한다. 과거 S1 자체는 언제나 기존 설치에서 별도로 대조한다. 새 프로젝트에 이전 측정 이력을 복사하지 않는다. 전용성을 입증할 수 없는 Default 프로젝트에는 적용할 수 없다. 기존 방식만으로 신규 미사용 프로젝트를 동등하게 볼 수 없어 이 차이를 개정안에 명시했다.

## 무엇을 확인할 수 있나

`S2AccountCheck`는 질문 없이 현재 근거와 차단 사유를 표시한다. `S2AccountPreview`는 한글 대화 후 메모리에서만 판정한다. 둘 다 키, 운영 승인, 외부 조회, 설정 변경 및 일회 파일이 필요 없다. 각 질문에서 모름은 `?`, 취소는 `!`이다. 빈 입력은 취소이며 숨은 기본 동의가 없다. 아래 표의 영문 코드는 직접 확인한 경우에만 사용한다. 자료가 없거나 설정이 반영 중이면 모름으로 둔다.

| 필드 | 최소 확인 근거 및 형식 | 출처와 적용 판정 |
|---|---|---|
| organization, project, key_label | Dashboard 설정의 조직 ID, 전용 프로젝트 ID, API Keys의 고유 표시명. 비밀키 금지 | 직접 확인. 내부에는 필드별 지문만 남는다. 키 귀속은 계속 UNKNOWN |
| project_scope | 프로젝트, 멤버, 키 사용과 다른 작업을 검토하여 EXCLUSIVE_PROJECT_KEY | 직접 확인. Default·공유·불명은 차단 |
| history | Usage와 본인 사용 기록을 대조하여 ONLY_RECONCILED_FREE_S1 또는 UNUSED_NEW_PROJECT | 사용자 진술과 기존 S1 원장 대조의 출처를 분리 |
| access | 프로젝트 Limits → Model usage 및 키 권한에서 네 모델과 두 POST를 확인하면 ALL_FOUR_AND_BOTH | 설정의 직접 확인. 후속 실제 접근 성공 보장은 없다 |
| organization_limit, project_limit, key_limit | 조직·프로젝트 각각의 Limits와 같은 기간의 지출, API Keys에서 해당 키 한도와 사용액 | 직접 확인. 프로젝트는 Enforce a hard limit 필수. 알림만 있으면 중단 |
| region, plan | 지역·청구 조건에서 GLOBAL 및 STANDARD_PUBLIC 확인. 별도 계약·지역 요금·FedRAMP가 있거나 불명확하면 중단 | 프로젝트 적용은 직접 확인. 공식 가격표 기준과 일치해야 한다 |
| models, matrix, tier, endpoints | 고정 release, 서비스 등급 default(Standard), medium, 출력 1024, 두 요청 본문과 wire 순서 | 코드와 지문으로 검증. 사용자가 임의로 답할 수 없다 |
| rates, count, output | 고정 가격표 버전, 무료 count, reasoning 포함 출력 | 공개 근거와 코드 대조로 INDEPENDENTLY_VERIFIED. 청구 상한과 계정별 적용은 별개 |
| cache | 명시적 TTL 없는 고정 본문과 기존 공식 기본 30분 근거, 해당 조건의 적용 범위 DEFAULT_30M | 일반 기본값과 대상별 적용을 구별. 12시간 쓰기 관측은 차단 |
| failure, extras | 실패·중단도 무료 또는 같은 텍스트 요율이라는 조건과 다른 가산 없음 | 독립 공급자 근거 필요. 명시적 자료가 없어 실제 UNKNOWN. 입력란과 기본 가정 없음 |

시간은 KST로 표시하고 내부에는 UTC epoch로 고정한다. 관측 시작 후 최대 한 시간과 각 기간 끝 중 가장 이른 시각까지 유효하다. 한도 입력은 `ENFORCED 202612010900 202701010900 0.50`처럼 집행 방식, 실제 기간 시작·종료(YYYYMMDDhhmm), 그 기간의 **남은** USD를 한 줄로 적는다. 예시 날짜는 실제 기간으로 대체한다. 조직의 알림은 ALERT로 구별한다. 조직·키에서 한도 없음이 명확할 때만 NO_LIMIT를 사용한다. 설정된 한도는 각각 잔여 0.50 USD 이상이어야 한다. 결제 가능 잔액이나 실제 키 한도를 과거 S1에서 추정하지 않는다. 한도 표시에 접근할 수 없거나 해당 기간의 지출을 대조할 수 없으면 UNKNOWN이다. 집행 지연으로 설정액을 넘을 수 있다. 공유 설정을 바꾸는 기능은 없다.

**판정 해석.** 각 fields 항목의 source는 출처, eligible은 제안상 허용 여부다. reason, needed, resolution은 차단 원인, 필요한 자료, 사용자 해소 가능 범위를 나타낸다. 현재 기록이 없으면 MISSING, 미리보기는 DRAFT, 저장 기록은 RECORDED, 만료는 EXPIRED, 범위 변경은 SCOPE_CHANGED다. 근거의 적격성, 세 번째 운영 결정 및 실제 실행 권한은 각각 별개다. `s2.strict`, `s2.managed`(독립 확인), `s2.personal`을 따로 읽는다. 전역 STRICT가 계속 차단되며 개인용 가정이 다른 경로를 열지 않는다.

## 운영 코드의 연결과 한계

1. 향후 전용 확인 기록은 Windows 일반 사용자 전용 ACL을 확인한 B4-B2의 state에 한해 저장한다. `S2AccountRecord`는 직접 점검과 별도 RECORD 문구를 거친다. 읽기 전용 미리보기를 선행할 필요가 없다. 부분 입력은 저장되지 않는다. `S2AccountWithdraw`는 이전 기록을 덮지 않고 철회를 추가한다. 관측·철회는 이전 지문과 관측 시각, 만료, 요율, release, 설치, SID, 원장과 인수 영수증에 연결한다. 승인 파일, 소모 표식, 예산, 900초 타이머를 만들지 않는다.
2. `Desk.conditions`는 릴리스 검토 기록을 검사하고 `personal.assess`로 출처와 적격성을 계산한다. 개인용 `REVIEWED_TERMS`에는 현재 운영 근거가 없다. 별도 보충 근거의 출처 지문, 대상, 유효기간, 과금 조건, 가격 버전 및 행렬이 일치해야 한다. 계정 진술에서 이 근거를 생성하지 않는다. 잘못된 영역·만료·중복·충돌은 차단한다. 독립 출처의 계정과 단가를 하나의 쌍으로 등록해야 하던 조건은 개인용에 적용하지 않는다.
3. 향후 별도 검토 릴리스와 필수 근거가 있는 경우에만 기존 Desk가 효력, 잔여 위험, 계정·가격, 예산, 일회 권한, 전송 직전 확인을 순서대로 개별 처리한다. 개인용 정책명과 해당 위험을 명시한다. 최초 발급부터 900초와 증거 만료 중 이른 때까지 유효하며 잔여 31초 미만은 전송할 수 없다. 공통 선점 이후 취소·충돌·프로세스 손실도 재실행하지 않는다. 철회 후 이미 보낸 건의 비용은 대조한다.
4. `issue → read → verify_local → run → confirm` 및 S2Channel의 `authorize → permit → send`에서 바인딩을 다시 검사한다. 실제 전송 직전에만 대상 ID와 표시명을 한 번 대조한다. 키는 여섯 결정 이후 기존 비표시 콘솔에서만 받는다. 원문 ID는 세션 내에서 조직·프로젝트 지정 헤더에만 사용한다. 지문·표시명 대조와 같은 세션 내 키 변경 감지로 공급자 측 귀속을 증명할 수 없다. 로컬 기록 변경은 검출하지만 원격 설정 변경을 자동 탐지하지 못한다. 변경·동시 사용 시 즉시 중단하고 철회해야 한다. 같은 사용자 권한으로 모든 기록을 위조하거나 전체 디렉터리를 되돌리는 공격을 방어한다는 보장은 없다.
5. 고정 G4만 허용한다. 모델별 S2 신규 count 1회 후 생성 1회, HTTP 최대 8회, 질문당 90초, 요청당 30초, 동시 미정산 1건, 선예약과 영구 전송 의도 기록, usage 정산을 유지한다. count도 최초 검사 전에는 보내지 않는다. 연구 입력, 계산 제출, S1 재전송, 다른 도구·모델, 자동 재시도, S3는 허용하지 않는다.

| 순서 | 추정 선예약 USD | 모델별 후보 USD |
|---|---:|---:|
| gpt-6-luna | 0.002560 | 0.005 |
| gpt-6.1-terra | 0.025600 | 0.045 |
| gpt-6.2-sol | 0.051200 | 0.090 |
| gpt-6.3-astra | 0.204800 | 0.360 |

전체 후보 USD 5 안에 S2 0.50이 포함된다. 일일 0.50, 요청당 0.2048 및 모델별 잔여액 중 가장 작은 한도를 적용한다. 입력 허용량 8192와 출력 1024 기준으로 12시간 쓰기 단가까지 가정한 내부 G 추정 합계는 USD 0.28416이다. 차액 0.21584의 재사용은 금지한다. 어느 금액도 승인되거나 공급자가 보장한 상한이 아니다.

## 근거의 범위

2026-12-28 UTC에 다음 네 공개 문서에서 필요한 부분만 대조했다. 기존 가격표와 행렬 지문은 그대로다. URL은 출처를 설명하며 계정 조회 경로로 사용하지 않는다.

| 공식 자료 | 근거로 쓰는 내용 | 이 자료로 판단할 수 없는 사항 |
|---|---|---|
| [프로젝트 관리](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform) | Default의 상속, 프로젝트별 키, 모델 설정, 조직·프로젝트 월 지출과 알림, 제공되는 경우 키의 별도 월 한도, 강제 집행 지연 | 개인의 실제 한도, 전용성, 키별 사용량 표시 여부와 정확한 잔여액 |
| [가격](https://developers.openai.com/api/docs/pricing) | Global Standard, 캐시 읽기·쓰기, 지역·FedRAMP 추가 요금 | 해당 계정의 별도 조건과 실패·중단 요청 전체에 대한 청구 보장 |
| [토큰 계산](https://developers.openai.com/api/docs/guides/token-counting) | 요청 본문과 입력량, 출력 예산과 reasoning의 관계 | count와 청구 입력량 간의 보장 상한 |
| [인증 및 조직·프로젝트 지정](https://developers.openai.com/api/reference/) | 조직 및 프로젝트 ID의 위치, 복수 조직·레거시 키에서의 요청 헤더, 키 변경 전파 최대 15분 | 로컬 키의 실제 귀속과 새 요청의 성공 여부 |

공식 문서의 기본 캐시와 단가 근거는 [B3-C](ei_c2_b3_c.md) 및 [B3-C.1](ei_c2_b3_c_1.md)의 고정 자료를 재사용한다. `personal.pricing`은 가격, 모델, 정확한 행렬, 단가표 버전 및 검토 자료를 대조한다. 특정 프로젝트의 조건은 해당 문서와 단순 사용자 진술만으로 완결되지 않는다. 전용 프로젝트와 실제 키 사용 조건은 별도다. 지정 헤더가 프로젝트 전용 키에서 실제로 어떻게 적용될지 이번 오프라인 실행으로 확인하지 않았다.

## 아홉 차단 사유

각 단계의 최초 차단은 다르다. 운영 `Desk._required`는 설치·영수증과 `OFFLINE_RELEASE`부터 차단한다. 기존 `account.inspect`의 독립 출처 쌍은 비어 있다. 개인용에서 대시보드로 채울 수 있는 정보를 모두 입력하더라도 `personal.assess`의 `failure`·`extras`·`cache` 조건에 맞는 검토된 보충 자료가 없어 `Desk.conditions`가 `PRICE_SCOPE_UNVERIFIED`를 반환한다. 이 경우 아직 첫 count도 전송하지 않는다.

| 조건 | 실제 | 격리 시험 | 해소 주체와 근거 |
|---|---|---|---|
| OFFLINE_RELEASE | 운영 릴리스 없음 | 격리된 별도 설치와 릴리스 검토 | 사용자, 게시 후 새 Windows 인수 및 커밋·트리 별도 검토 |
| ACCOUNT_UNVERIFIED | 계정 미확인 | 전용 신규 프로젝트 입력과 이력 분리 | 사용자, 유효한 직접 확인 기록 및 결정 3 |
| PRICE_SCOPE_UNVERIFIED | 공개 단가만 확인 | 가상의 보충 조건을 명시한 경우만 충족 | 공급자 근거와 대상·요율·기간의 별도 검토 및 결정 3 |
| BOUND_UNVERIFIED | 보장 상한 없음 | 그대로 유지, STRICT 차단 | 공급자의 검증 가능한 상한 또는 별도 개정안상 예외 선택. 예외도 상한을 입증하지 않음 |
| ADDENDUM_NOT_EFFECTIVE | 제안 | 결정 1 모의 | 사용자, 별도 발효 결정 |
| RESIDUAL_RISK_NOT_ACCEPTED | 미수용 | 결정 2 모의 | 사용자, 초과·오인·시차·키 귀속 불확실성 수용 |
| NO_VERIFIED_BUDGET | USD 0 | 결정 4 모의 | 사용자, 정확한 총액·단계·일일·요청·모델 한도 승인 |
| APPROVAL_REQUIRED | 미발급 | 결정 5 모의 | 사용자, 한 실행 한정 권한 |
| FINAL_CONFIRMATION_REQUIRED | 미확인 | 결정 6 모의 | 사용자, 같은 대상 확인과 만료 전 전송 직전 결정 |

**실전 판정은 보류한다.** 단가 조사나 전송기 추가로 이 차이를 해소할 수 없다. 최소 변경은 적용 대상을 명시한 공급자 자료를 실제로 확보하고 별도 검토 릴리스에서 해당 근거를 지문과 기간에 연결하는 것이다. 검토 근거가 계속 없다면 현재 요건을 유지하고 중단한다. 근거 없는 사항까지 예외로 돌리려면 별도 계약 변경과 검증이 필요하다. 개인 진술을 공급자 증거로 등록할 수 없다. 운영 자격 심사와 코드 변경 없이 B4-B3로 넘어갈 수 없다.

## Windows 11 일반 PowerShell 5.1 인수

기존 인수 환경의 Python 3.12.8 이상 3.12 계열과 기존 B3-A의 tzdata wheel을 쓴다. 별도 게시 후 최종 보고에서 제공하는 고정 SHA를 사용한다. 새 소스는 LOCALAPPDATA 아래 AI-Chem-B4-B2-src, 새 설치는 AI-Chem-B4-B2다. B3-A, B3-C, B3-C-1, B4-A, B4-B1의 소스와 설치를 그대로 둔다. 이전 원장은 SQLite 읽기 전용으로 열어 설치·영수증·이전 지문·감사 이력과 대조한다. 이전 승인을 가져오지 않는다.

1. 첫 창에서 게시된 단일 브랜치를 새 위치에 복제하고 SHA와 clean 상태를 대조한 후 `scripts/windows/Invoke-B4B2Offline.ps1 -Part 1 -ExpectedCommit $head`를 실행한다. 기존 사설 wheel로 초기화, 384건, SmokeDryRun, S2Rehearsal, S2BoundaryCheck, S2Preflight, 첫 영수증 및 종료 코드까지 확인한다. 계정이나 승인 입력은 없다.
2. 첫 창을 닫고 **새 창**에서 같은 SHA로 Part 2만 실행한다. 같은 창이면 INDEPENDENT_RUN으로 중단되며 원장 삭제 없이 새 창에서 Part 2만 실행한다. 두 영수증, 이전 설치 지문, 다섯 격리 원장의 감사 tip, 정산·초과·미확정, 실제 원장 0건, 계정 진단과 비활성 상태를 대조한다. 최종 비교 후 완료 문구와 반환 코드 0을 모두 확인한다.
3. 실패 시 설치와 원장을 유지한다. 공유할 때는 오류 코드와 비민감 요약만 사용한다. 계정 ID·키·원장·승인·영수증·개인 경로를 공유하지 않는다. 별도로 점검하려면 아래에서 `$head`에 인수한 전체 SHA를 지정한 상태로 실행한다.

```powershell
$src = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B2-src'
Set-Location -LiteralPath $src
$entry = Join-Path $src 'scripts\windows\Invoke-AIChem.ps1'
$raw = & $entry -Action S2AccountCheck -ExpectedCommit $head -Lane offline -Json
if ($LASTEXITCODE -ne 0) { throw 'Account check stopped' }
$review = ($raw | ConvertFrom-Json).account_check
$review | Select-Object record,account,price,key_attribution,eligible
$review.fields.PSObject.Properties | ForEach-Object {
    [pscustomobject]@{Field=$_.Name; Source=$_.Value.source; Eligible=$_.Value.eligible; Reason=$_.Value.reason; Need=$_.Value.needed}
} | Format-List
```

향후 비저장 대화를 원할 때만 같은 진입점의 동작을 `S2AccountPreview`로 바꾸고 결과의 `observation`을 읽는다. 실제 계정 확인은 이번 인수에 필요 없다. 지금 결정할 사항은 별도 게시 및 두 창 인수 진행 여부뿐이다. 계정 변경, 위험 수용, 비용 승인과 실제 전송은 보류한다.

## 회귀와 감사

[기준 릴리스의 적용 회귀 명령](ei_c2_b4_b1.md#회귀-범위)을 그대로 사용한다. 새 파일의 단독 실행은 동일한 환경과 별도 사설 임시 디렉터리에서 `python -B -m pytest -q tests/agent_host/test_b4_personal.py`로 수행한다. 저장소의 실제 또는 모의 제출 시험은 실행하지 않는다. 공식 가격표·계약과 두 정책의 바이트 지문은 `personal.policy()`와 `personal.pricing(now)`에서 검증한다. Git의 원본 계약 blob은 `94fcd17b451f96b9dec17a6148bd6e4be548bf52`다.

| 검사 대상 | SHA-256 |
|---|---|
| 원본 계약 | `3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635` |
| 기존 B4-A JSON | `86505705dc1bb02ff2b0ef29a444a62247de87018de34c7e171e77a265917040` |
| 기존 B4-A Markdown | `efcc946e788871f1dc61fd09eaa115de62225653d0aa2a98e793a8dd4ee9cebe` |
| S1 | `1cecb60b5750206436d936ea8f7aaeb2be35fb51226ccc118b4aa1f1cc8cdbb4` |
| S2 | `266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e` |
| 개인용 JSON | `c6c825d61374ab55bd34ebbacebf4a54c30fad82dfe97af89ccca29125ad290f` |
| 개인용 Markdown | `856b6074b3a181f14ea08f9dd02f7f167437b56de7ca473bc6240a127958c9e5` |

### Cloud 결과와 집계 방법

Linux, pytest 8.3.5, umask 077, 각 실행에 별도 임시 디렉터리를 사용했다. 시험 수는 JUnit classname과 매개변수를 포함한 name의 다중집합으로 대조했다.

| 환경 | 기존 ID 통과 | 개인용 최종 파일 통과 | 최종 적용 ID 통과 | 기존 누락 |
|---|---:|---:|---:|---:|
| Python 3.9.19, SQLite 3.46.0 | 1930 | 56 | 1986 | 0 |
| Python 3.12.14, SQLite 3.53.1, Agent 부분집합 | 856 | 56 | 912 | 0 |

처음 수집한 회귀에는 신규 시험 51건이 있었다. 두 환경 모두 그중 RESTART 한 건만 실패했다. KeyboardInterrupt를 사용자 취소로 처리하는 정상 동작을 시험이 잘못 예상했다. 운영 구현을 유지하고 취소와 비정상 중단을 구분한 뒤 정책 파일 변조, 현재 Desk 대조, 허가 직후 철회도 추가했다. 두 환경에서 수정한 파일 전체 56건을 각각 재실행했다. 위 표는 최초 실행에서 변경 없는 기존 파일 결과와 최종 신규 파일의 합집합이다. 최종 실패·오류·skip은 0이다. Agent 결과는 더하지 않는다.

최종 수집 3593개에서 명시적 제외 2건은 제출 CLI를 호출하는 `test_preview_inputs_still_fail_production_validation`의 두 경우다. 기존 EI 적용 범위 밖 1605건은 제출 1232, simulation 115, 기타 Phase 1 입력·준비·장애 등 258건이며 제외 ID도 이전과 동일하다.

격리 시험은 외부 콘솔·시계·공급자 보충 조건과 HTTPS 상대만 대체한다. 가상 공급자 근거는 ISOLATED 전용이다. 실제 점검, 결정, 예약, 전송 허가, 직렬화, 조직·프로젝트 헤더 구성, 응답 해석, 원장과 재시작 대조를 실행했다. 정상은 count 4, 생성 4, 정산 29,836,800 nUSD, 미확정 0건이다. Terra는 예약 25,600,000 대비 30,640,000 관측, 초과 5,040,000 보존, 메모리 HTTP 4회에서 정지해 Sol·Astra 전송이 없었다. 사용량 누락 시 2,560,000 nUSD가 UNKNOWN_EXPOSURE로 유지됐다. 실제 호출과 비용은 0이다. Windows 기본 줄바꿈 필터와 스크립트 정적 검사는 수행했으며 B4-B2의 Windows 실기 인수는 NOT_RUN이다.
