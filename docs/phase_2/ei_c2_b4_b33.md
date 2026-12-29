# B4-B3.3 · Luna 비용 대조와 G4 재개

기본 STRICT, 제안 미발효, 공급자 상한 미검증, 운영 예산 0, 전송 HOLD.
[규범 문서](ei_c2_b4_b33_policy.md)와 [JSON](ei_c2_b4_b33_policy.json)은 각각
`dc7af4ebb4d890b43528e86d83bbd8b0f5133d43dbce9345b4eabcd53c2df265` 및
`8019f2dcf973f2d22af185fbdf2f1cc5193b44d4f4814e3ed372a89dd4a7a255`이다.
`resume.policy()`는 두 지문, Markdown 안의 JSON 바이트, 상속한 B3.1 정책과 S2 행렬을 대조한다.

## 사건과 금액을 읽는 방법

B3.1의 `s2-66f6e5442cda81c351fd5324.json`은 **실행 전** 보고서다. 해당 설치의 실제 원장에는
Luna count와 생성이 한 번씩 있다. `incident.replay`가 소모된 결정 6개, 입력 349, HTTP 200 두 건,
3469/4140 ms, 원 요청·응답 지문, 승인 시점 요율 및 마지막 INCOMPATIBLE 중단을 검증한다.
생성 SENDING부터 RESULT까지 같은 UTC 일자에 포함되어야 한다. 실제 생성 사용량, 본문,
최종 응답 상태와 실패 필드는 복원할 수 없다. B3.2의 `s2-32d45626b90ddc823f8cc3aa.json`과
`state/s2-incident.json`은 그 사건을 가리킨다. B3.2 신규 live 원장은 비어 있어야 한다.

이전 설치의 소스, 영수증, ACL, DB 식별자, 감사 체인과 보고서 일치를 확인한다.
이전 SQLite는 읽기 전용이고 보조 파일이나 잠금 충돌은 BUSY다. 원본과 새 대조 기록을 분리한다.
지문은 같은 파일을 재검토하는 용도다. 로컬 관리자나 같은 사용자 권한에 의한 원장 전체의
삭제·재작성, 화면 진위, 공급자 내부의 키 소유 관계를 독립적으로 검증할 수 없다.

명세의 비식별 예시에서 UTC 2026-12-28에 표준 단기 입력 349 × 100과 출력 144 × 500은
34,900 + 72,000 = 106,900 nUSD(USD 0.0001069)다. 캐시와 비텍스트 사용량은 모두 0이다.
조직 일별 CSV와 차이는 0이지만 키와 한 요청으로의 귀속은 미확인이다.
예약·미확정·노출로 반복 표시된 2,560,000 nUSD는 한 건이다. 차액 2,453,100 nUSD는
내부 보류 해제 후보이며 환급 근거가 없다. 수동 정산 후의 예시는 과거 미확정 1, 유효 미확정 0,
그 사건의 미확정 노출 0, 누적 원가 106,900이다. 카드 결제·크레딧 차감은 계속 미검증이다.
Luna 최초 평가는 계속 불가이며 새 실행의 모델별 원가와 평가 결과는 `s2.live.models`와
`s2.live.evaluation`에서 따로 확인한다. 신규 미정산은 `new_unresolved`로 구분한다.

## 공개 근거

2026-12-29 UTC에 아래 공개 문서를 조회했다. 2026-12-23~29 내보내기 중 28일 UTC 사건의
대조에 사용하며, 실제 계정 가격·청구서 또는 집계 완료를 증명하지 않는다.

| 근거 | 적용 범위 |
|---|---|
| [사용량 및 비용](https://help.openai.com/en/articles/10478918-reviewing-api-usage-and-costs) | UTC, 지연 가능성, 활동과 비용 구분, 모든 프로젝트 선택 후에도 남을 수 있는 필터 |
| [가격](https://developers.openai.com/api/docs/pricing) | Standard 글로벌 단기 입력 272,000 이하, Luna USD/백만 토큰 입력 0.10 및 출력 0.50. 원장에 고정된 2026-12-27 요율과 대조 |
| [캐시](https://developers.openai.com/api/docs/guides/prompt-caching) | 기본 30분 쓰기 1.25배, 12시간 2.5배. 이 대조에서는 쓰기·읽기 모두 0을 명시적으로 요구 |
| [월간 한도](https://developers.openai.com/api/docs/guides/spend-limits) | 키 단위 설정, 월 경계, 집행 지연 가능. 설정액, 순가용액과 요청별 청구 상한은 서로 다름 |

## Windows PowerShell 5.1 오프라인 인수

별도 게시 후 최종 보고의 커밋과 대조한다. 기존 소스와 설치는 그대로 둔다.
아래 블록 하나로 두 PowerShell 프로세스가 차례로 실행된다. 기존 B3-A의 확인된 tzdata wheel을
사용한다. 새 소스 디렉터리가 있으면 다시 받거나 초기화하지 않고 검사한다.

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $branch = 'codex/phase2-early-ei-c2-b4-b3-3'
    $src = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-3-src'
    if (!(Test-Path -LiteralPath $src)) {
        git clone --single-branch --branch $branch https://github.com/Kohn-Sham-Pople/AI-Chem.git $src
        if ($LASTEXITCODE) { throw 'Clone' }
    }
    $head = git -C $src rev-parse HEAD
    if ($LASTEXITCODE -or $head -cnotmatch '^[0-9a-f]{40}$') { throw 'HEAD' }
    & "$PSHOME\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File (Join-Path $src 'scripts\windows\Invoke-B4B33Offline.ps1') -ExpectedCommit $head
    if ($LASTEXITCODE) { throw 'Offline verification' }
}
```

Part 1은 384개 질문, 도구 432개, 가상 요청 816개, dry count 56개와 생성 52개, 기존 메모리
경계, A/B 별도 임시 설치와 첫 영수증을 검사한다. Part 2는 다른 프로세스의 영수증, 과거 연결,
비용·평가 보고와 실제 CSV 후보를 검사한다. `verification=PASS`와 `disposition=HOLD`는 양립한다.
원본 삭제나 재시도 없이 실패 코드를 확인한다. 이전 승인이나 회계 처리로 인수 시험을 통과시키지 않는다.

기본 폴더는 사용자 Downloads다. 다른 로컬 고정 디스크 폴더는 현재 창의
`$env:AICHEM_EXPORT_DIR`로 지정한다. `completions_usage_*.csv`와 `cost_*.csv`가 각각
하나일 때만 자동 선택한다. 중복 시 `$env:AICHEM_USAGE_CSV`, `$env:AICHEM_COST_CSV`를
각각 절대 경로로 지정한다. 두 변수를 함께 지정해야 한다. 리디렉션·동기화 경로와 링크는 차단한다.
파일이 없으면 NO_EVIDENCE다. CSV 원문이나 경로를 보고서에 싣지 않는다.
인수 후에는 다음 읽기 전용 대조만 별도로 실행할 수 있다.

```powershell
$src = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-3-src'
$head = git -C $src rev-parse HEAD
if ($LASTEXITCODE) { throw 'HEAD' }
$raw = & (Join-Path $src 'scripts\windows\Invoke-AIChem.ps1') -Action S2CSVReview -Lane offline -ExpectedCommit $head -Json
if ($LASTEXITCODE) { throw (ConvertFrom-Json -InputObject $raw).error }
(ConvertFrom-Json -InputObject $raw).reconciliation | Format-List
```

## 추가 자료가 필요할 때

원본 두 CSV를 유지한다. `missing_evidence`의 앞 항목부터 확인한다. 자료가 없으면 추정하지 않는다.

1. **KEY_LINK**. 보관 중인 API Keys 관리 내역, 요청 당시 전용 키 보관·사용 기록에서 동일한
   조직·프로젝트·공개 키 ID와 당시 표시명의 대응 및 실제 사용 키를 확인한다. 표시명만 같거나
   키가 바뀌었거나 비밀키가 노출됐을 가능성이 있으면 중단한다. 비밀키는 근거 파일에 넣지 않는다.
2. **COST_SCOPE**. 요청별 기록이 있다면 실제 HTTP 요청 ID와 프로젝트·키·모델·토큰을 대조한다.
   집계만 가능하면 Analytics의 조직 보기에서 All projects를 선택하고 나머지 필터를 모두 해제한
   해당 UTC 하루의 전체 API 활동과 그룹별 상세에서 다른 과금 활동이 없음을 확인한다.
   필터 범위나 기타 엔드포인트가 확인되지 않으면 유일 귀속이 불가능하다.
3. **FINALITY**. 동일 범위의 비용 상세와 확정 자료에서 비용 단위, 최종 집계 시각, 기타 청구와
   조정이 없음을 확인한다. 최근 활동 지연, 계정별 다른 단가, 반올림 표시, 청구서 월 합계만으로는 부족하다.
   조직·요청별 상세나 확정 여부를 열람할 수 없는 환경에서는 HOLD가 정상이다.

### 로컬 전사 형식

아래는 사용자가 독립 자료를 대조할 때만 만드는 **로컬 검토 양식**이다. 공급자가 이 열을
제공한다고 가정하지 않는다. 기존 CSV와 다른 원자료 3개와 각각의 전사본이 필요하다.
비밀키·개인 결제 정보는 제외한다. 별도의 개인 전용 디렉터리(소유자 본인, 보호된 ACL,
본인·SYSTEM·Administrators 외 접근 금지)를 `AICHEM_LOCAL_REVIEW`에 지정한다.
파일명은 `key.source`, `activity.source`, `billing.source` 및 각 이름의 `.json` 전사본이다.
원본을 편집하지 않는다. 파일별 SHA-256은 `Get-FileHash -Algorithm SHA256`의 소문자 값이다.
원문은 로컬에만 두고, 저장하는 정산 기록에는 지문만 남긴다. 프로그램은 지문·필드·범위·산술을
검증한다. 원자료 판독과 공급자 출처 확인은 사용자가 맡는다. 임의 파일에 확인 문구만 넣지 않는다.

* 세 JSON은 UTF-8 단일 객체다. 공통 필드는 `sha256`, UTC 해당 일의 정수 epoch `start`, `end`
  (끝 제외), `organization_id`다. 숫자는 정수다. 아래의 명시 필드 외에는 허용하지 않는다.
* key는 `project_id`, `api_key_id`, `key_label`, `binding=REQUEST_KEY_CUSTODY_VERIFIED`를 추가한다.
* activity는 `project_id`, `api_key_id`, `model`, `requests`, `inputs`, `outputs`, `tier`,
  `input_rate`, `output_rate`(토큰당 nUSD), `cache=NONE`, `other_billable_items`, `basis`, `filter`를 추가한다.
  직접 귀속은 `DIRECT_REQUEST`, `REQUEST` 및 `request_id`가 필요하다.
  조직 유일 귀속은 `UNIQUE_ORGANIZATION`, `ALL_PROJECTS_ALL_ENDPOINTS`다.
* billing은 동일 `basis`, `finalized`(집계 완료 UTC epoch), `currency=usd`, `amount_nusd`,
  `adjustments_nusd`, `other_charges_nusd`, `status=FINAL_COST`를 추가한다.
  직접 귀속이면 동일 `request_id`, `project_id`, `api_key_id`도 필요하다.
* 공개 식별자는 메모리에서 기존 방식으로 정규화한다. 개인 경로와 원본은 저장소에 넣지 않는다.
  한 자료가 바뀌면 기존 정산으로 새 승인을 받을 수 없다. 원본과 수정본을 보존한 채 조정을 별도 검토한다.

## 인수 이후 별도 결정의 순서

아래 동작은 인수 블록에 없다. 각각 검토된 소스의 `Invoke-AIChem.ps1`에서 `-Action`으로
한 번씩 명시해야 한다. 운영 명령은 `-Lane live`와 고정 `-ExpectedCommit`, 대화형 콘솔이 필요하다.

| 동작 | 효과 |
|---|---|
| S2ManualSettle | 후보와 전후 금액을 확인하고 별도 문구 입력 후 새 전용 감사 디렉터리 `AI-Chem-Luna-settlement-v1`에 한 번만 기록 |
| S2ResumeSelect | 사건 공통 선택 A 또는 B를 영구 고정. B에는 추가 유료 Luna 재평가 동의 필요 |
| S2ResumeRecord | 정산된 유료 이력 `RECONCILED_PAID_S2`, 전용 키 보안, 현행 요율·권한·잔액 관측. 유효한 정적 지문 재사용 |
| S2ResumeReleaseReview | 검토한 새 커밋과 트리의 결합 확인 |
| S2ResumeIssue | 1~5번 결정과 개별 위험 선택. 발급 시작부터 최대 900초, 만료·중단 시 재사용 금지 |
| S2ResumeRun | 공통 권한 선소모, 대상과 공개 키 ID 대조, 6번 결정과 비표시 비밀키 입력 후 전송. 각 전송 전 최소 31초 필요 |
| S2Revoke | 전송 중지. 이미 발생한 비용의 처리는 유지 |

월 설정은 USD 0.50으로 고정한다. 가용액은 해당 키의 실제 관측값을 `ENFORCED YYYYMM 0.50 REMAINING 잔여USD`로 기록한다.
표시된 한도만으로 추측하거나 다른 사용·청구 지연을 무시할 수 없다. 같은 달 다른 사용이 없고 전액 반영된 예시는
USD 0.4998931이다. 그 순액에서 선행 원가를 다시 빼지 않는다. 월 경계가 불분명한 시간대에는 진행하지 않는다.
일일 내부 한도는 한국 날짜 기준이다. USD 전체 5, S2와 일일 각각 0.50, 요청 0.2048, 모델별
0.005/0.045/0.090/0.360은 모두 미승인 후보 한도다. A의 신규 예약은 281,600,000 nUSD,
B는 284,160,000 nUSD이며 B의 선행 포함 누계는 284,266,900 nUSD, Luna 누계는 2,666,900 nUSD다.
한 번에 미정산 생성 최대 한 건, 거절·시간초과·초과·호환성 오류·미확정 시 이후 요청은 중단한다.
월 변경이나 재설치로 두 번째 권한이 생기지 않는다. 중단된 기록과 불완전한 감사 디렉터리는 초기화하지 않는다.
