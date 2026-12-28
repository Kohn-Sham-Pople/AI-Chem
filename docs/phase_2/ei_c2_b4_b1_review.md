# B4-B1 이후의 계정 검토 및 사고 대조

이 문서는 [오프라인 인수](ei_c2_b4_b1.md)와 별도다. B4-B2와 B4-B3는 아직 승인되지 않았다. 아래 명령은 Windows 인수 후의 로컬 조회만 수행한다. 운영 명령은 이름과 전제만 설명한다.

## 후속 B4-B2의 읽기 전용 사전 검토

같은 인수 소스와 설치를 보존한다. 다음은 기존 Git HEAD를 조회 명령에 고정하는 방법이다. 이 조회가 release 검토를 성립시키지 않는다.

```powershell
$ErrorActionPreference = 'Stop'
$src = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B1-src'
$entry = Join-Path $src 'scripts\windows\Invoke-AIChem.ps1'
$head = git --no-optional-locks -C $src rev-parse HEAD
if ($LASTEXITCODE -or !$head) { throw 'SOURCE' }
foreach ($name in @('S2History','S2Evidence','S2Preflight','S2Reconcile')) {
    $raw = & $entry -Action $name -ExpectedCommit $head -Lane offline -Json
    if ($LASTEXITCODE -or !$raw) { throw 'STOP' }
    $r = ConvertFrom-Json -InputObject $raw
    if ($r.action -ne $name -or $r.live_dispatch -ne 'HOLD') { throw 'SCOPE' }
    if ($name -eq 'S2History') { $r.prior.s1.counts }
    if ($name -eq 'S2Evidence') { $r.form | ConvertTo-Json -Depth 6 }
    if ($name -eq 'S2Preflight') { $r.s2.managed | ConvertTo-Json -Depth 6 }
    if ($name -eq 'S2Reconcile') { $r.s2.live.totals }
}
```

S2Evidence는 확인용 빈 양식에 로컬 installation과 journal 값만 채워 콘솔에 표시한다. 파일을 생성하지 않는다. 키, 시크릿, 실명, 이메일, 계정 ID 원문, 영수증 원문 또는 원장 파일을 채팅이나 Git에 제공하지 않는다. 계정·가격 자료 준비와 대조는 900초 시작 전 가능하다. 이 단계에서 실제 자료를 작성하거나 운영 승인을 발급하지 않는다.

### 필드와 독립 검증

향후 로컬 자료 경로는 신규 설치의 state/account-scope.json 한 곳이다. 기존 ACL 검사에 통과한 8192바이트 이하 JSON으로, account와 price 두 객체 외 필드는 거부한다. 아래 필드는 모두 필수다. 지문은 소문자 64자리 SHA-256, 시각은 UTC epoch 정수, 금액은 정수 nUSD다. 공개 가격표, 로컬 대조 가능 식별자, 독립 계정별 검증 자료를 구분한다.

| 객체와 필드 | 허용 형식과 근거 | 기한 및 거절 이유 |
|---|---|---|
| account.installation, journal | 설치 지문과 해당 live INIT의 32자리 원장 ID. marker와 원장을 직접 대조 | 경로, 파일 ID, 설치 또는 원장 변경 시 무효 |
| account.organization, project, statement | 동일 조직·프로젝트에 대한 비공개 지문과 독립 확인된 명세 지문 | 계정 자료 기한 내. 본인 진술, 다른 대상, 오래된 캡처는 부족 |
| account.credential_binding, project_scope | 별도 검증한 해당 프로젝트 전용 자격의 바이트 지문, EXCLUSIVE_PROJECT_KEY | 만료·회전·권한 변경 시 무효. 지문도 로컬 전용이며 공유 금지 |
| account.history | ONLY_RECONCILED_FREE_S1. 실제 이전 S1 대조 및 다른 설치에 미결·추가 지출이 없다는 근거 | 이전 원장 미확인, 동시 사용, 미확정 노출은 차단 |
| 두 객체의 observed, expires | 자료별 관측 시각과 만료 시각. 2026-12-28 UTC부터 관측 가능 | 미래 관측, 만료, 역행, 잔여 기간 부족 차단 |
| account.limits | organization, project, key별로 mode, start, end, remaining_nusd를 가진 객체 | 각 기간 시작 ≤ 관측, 각 종료 ≥ 계정 근거 만료. 기간·잔액 출처가 없으면 차단 |
| 각 mode 및 잔액 | ALERT, ENFORCED 또는 독립적으로 한도 없음이 확인된 NO_LIMIT. 마지막만 null, 나머지는 500000000 이상 | 프로젝트는 ENFORCED 필수. UNKNOWN과 한도 없음은 다르다. 집행도 지연될 수 있다 |
| price.project, terms | account와 동일한 프로젝트 지문 및 적용 약관 근거 지문 | 두 자료 중 이른 만료. 조직·지역·요금제 변경 시 무효 |
| price.region, tier, models, endpoints, matrix | GLOBAL, default, 정책 모델 순서의 배열, count와 생성의 정확한 HTTPS URL 배열, S2 행렬 지문 | 모델이나 endpoint 권한 미확인, 지역 할증 또는 대체 모델 차단 |
| price.price_version, rates, count, output | standard-ref-2026-12-27 및 tariff_evidence의 RATE_PIN, COUNT_PIN, OUTPUT_PIN | 요금 지문 변경 시 과거 계산만 보존. 실제 적용 기한·출처가 필요 |
| price.failure, extras, cache | SAME_TEXT_RATES_OR_FREE, NONE, DEFAULT_30M. 중단·실패 과금 및 도구 없는 텍스트 적용 근거 | 실패·부가 비용이나 캐시 조건 불명, 다른 쓰기 정책은 차단 |

`COMPATIBLE`은 형식 및 내용 대조 결과다. `VERIFIED`에는 두 객체의 canonical SHA-256 쌍을 동일한 대상에 연결한 독립 근거가 필요하다. account.inspect는 이 쌍을 설치, 원장 및 WINDOWS 구분과 대조한다. 하나만 일치하거나 두 출처를 섞을 수 없다. 현재 REVIEWED_SOURCES는 비어 있다. 테스트용 ISOLATED 출처, 파일에 쓴 신뢰 등급, CLI 플래그, 키 접두어, 공개 모델명 모두 운영 근거가 될 수 없다.

**실계정 검토의 한계**. 원 계약 §7.2 및 미발효 개정안에는 이 쌍을 독립적으로 인증하고 갱신·철회할 권한의 배포 방식이 없다. 공개 문서는 사용자의 현재 잔액, 모델별 접근권, 실제 실패 청구 조건, 추가 지출 부재 및 프로젝트 전용 키의 귀속을 확증하지 않는다. 별도로 지정된 검토 주체가 해당 결제 기간과 적용 조건을 뒷받침하는 공급자 측 자료, 키의 프로젝트 귀속과 권한, 기존 원장 연속성, 변경·철회 절차를 검토할 수 있어야 한다. 공식 자료로 입증할 수 없으면 UNKNOWN을 유지한다. 공급자 서명, 인증서나 별도 조회 API를 가정하지 않는다.

이 빌드로 B4-B2의 사전 검토는 가능하다. **실계정 근거를 신뢰하는 단계와 B4-B3 실전에는 추가 계약 결정 및 코드가 필요하다.** 검토 결과를 신뢰할 수 있게 전달하는 로컬 공급자를 합의하고, 실제 계정 자료나 키를 소스에 넣지 않은 채 별도 검토 릴리스로 통합해야 한다. 새 설치라면 이전 운영 원장의 미확정 노출이 없음을 다시 결합해야 한다. 현재 빌드는 설치·원장별 지문이 달라지면 이전 근거를 재사용할 수 없다. 자료를 직접 작성하거나 신뢰 목록을 현장에서 편집해서 해결하지 않는다.

API 참조상 다중 조직이나 legacy user key는 대상 지정 헤더가 필요할 수 있다. 이 경로는 추가 헤더로 대상을 임의 선택하지 않는다. 검토된 단일 프로젝트 전용 자격만 허용하고, 최종 확인 후 입력한 바이트의 SHA-256을 로컬에서 상수 시간 대조한다. 이 대조는 같은 자격인지 확인하는 기능이다. 공급자의 실제 라우팅, 폐기 또는 청구를 단독으로 증명할 수 없다.

## 향후 별도 승인 단계

1. 실제 발효 권한이 부여된 후에만 S2ReleaseReview를 고려한다. 검토자가 별도 검토본의 commit과 tree를 콘솔에 입력한다. Git의 깨끗한 단일 부모, 코드, 계약·정책, 행렬, 과거 원장, 설치와 두 영수증, SID 지문, 감사 기록이 변하면 다시 사용할 수 없다. B4-A는 오프라인 전용으로 남는다.
2. S2Evidence와 S2Preflight로 계정·가격의 독립 검증과 설치를 확인한다. 유일한 미확인 과금 근거가 요청별 최대 청구 입력량인지 판단한다. 하나라도 더 미확인이면 여기서 중단한다.
3. 별도 결정 시 S2Issue가 900초 이내에 부속안 발효, 초과 위험 수용, 계정·가격 검토, 예산, 네 모델 1회 권한을 각각 질문한다. 한국어 화면에서 항목별로 직접 판단한다. 입력을 자동화하지 않는다. 미완료 발급을 재개하거나 새 발급으로 대체하지 않는다.
4. 향후 B4-B3에 별도 실행 권한이 있을 때만 S2ManagedRun이 소모 표식을 만든 뒤 여섯째 전송 의사를 확인한다. 원장·승인 재판독 후 전용 비표시 콘솔에서만 키를 받는다. 실행 중 매 요청마다 대상과 권한을 다시 검증한다. 실제 키를 명령행, 환경변수, 스크립트, 로그나 보고서에 넣지 않는다.
5. 철회는 별도 로컬 콘솔의 S2Revoke로 한다. 기록 생성 후 신규 전송을 차단한다. 이미 발송 단계에 진입한 요청은 취소나 환불을 보장하지 않는다. S2Reconcile에서 비용과 응답 실패를 별도로 확인한다. ExportS2Report는 비민감 사본만 새 이름으로 저장한다. 권한이 없으면 운영 명령을 시험하지 않는다.

### 장애 시 보존과 대조

영구 issue, decision, consumed, revoked, 설치 marker, 두 실행 영수증, SQLite 및 보조 파일을 편집·삭제하지 않는다. 전송 의도 이후의 중단, 손상 응답, 시간 초과, usage 누락 및 정산 커밋 실패는 보류한다. settled, outstanding_reserved, unknown_exposure, incident_exposure의 각 nUSD와 모델·순서·감사 tip을 현지의 실제 청구 내역과 대조한다. 초과분을 깎거나 미확정을 0으로 처리하지 않는다. 문제가 있으면 재시도, 날짜 변경, 재설치 또는 잔액 이전 대신 HOLD를 유지한다. 자동 해제 명령은 없다.

이 검사는 기존 Windows 사용자와 로컬 설치를 신뢰하는 설계다. ACL, 파일 ID, 감사 연쇄와 배타 생성은 손상과 경쟁을 검출한다. 같은 사용자에 의한 모든 기록의 동시 위조·시계 조작·전체 디스크 복원이나 최종 검사 직후의 외부 변경까지 막는다고 주장하지 않는다. 권한과 실제 청구 범위가 불명확하면 중지한다.
