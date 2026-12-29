# EI-C2-B4-B3.4 · Luna 비용 검토와 전액 보류

## 지금 확인할 수 있는 범위

이 릴리스는 오프라인 전용이다. 원계약 §7.2 및 B4-A의 STRICT가 기본이고 [부속안](ei_c2_b4_b34_policy.md)과 [규범 JSON](ei_c2_b4_b34_policy.json)은 PROPOSED, active=false다. 운영 예산 0, 잔여 위험 미수용, 공급자 상한 UNVERIFIED, 생성·API 승인 없음, 배포 HOLD다. 기존 Windows 실물과 아래 비식별 재현값을 구분한다.

1. B3.1의 사전 보고서와 실제 후속 2건, 기존 승인 소모와 원장 tip을 확인한다. Luna count 성공 349 토큰과 generation HTTP 200 후 INCOMPATIBLE이 대상이다. 최초 usage, 응답 본문과 완료 상태는 복원되지 않았다. 원인과 Luna 평가 성공은 미확인이다.
2. B3.2 사건과 B3.3 보고서·영수증·빈 live 이력을 다시 읽는다. B3.3 보고서 내보내기가 CSV 검토보다 먼저였으므로 CSV 지문은 검토 시 직접 계산한다. B3.4의 새 설치와 합성 원장은 별도다. 과거 DB는 읽기 전용으로 열고 잠금·보조 파일·내용 변경 시 멈춘다.
3. 사건 UTC 일자 [1798416000, 1798502400)에 기존 요율을 적용한다. 합성 재현에서 349 × 100 + 144 × 500 = 106,900 nUSD다. 비용 CSV와 차이 0, 요청 1건이어도 비용 내역에 키와 프로젝트가 없으므로 ARITHMETIC_MATCH_ONLY다. 기본 누락은 KEY_LINK, COST_SCOPE, FINALITY다. 끝자리, 표시명, USD 0.00011 및 항목별 반올림은 원자료를 대신할 수 없다.
4. 이전 미확정액 2,560,000 nUSD 한 건을 전액 유지한다. reserved, pending, exposure, unknown_exposure를 합산하지 않는다. 정산 0, 해제 0, evaluation=UNAVAILABLE, external_bill=NOT_VERIFIED다. 2,453,100은 별도 최종 정산이 가능할 때의 내부 해제 후보로만 표시한다.

## Windows 11 / Windows PowerShell 5.1 인수

게시 후 최종 보고의 **한 블록**을 사용한다. 아래는 동일 흐름을 원격 커밋과 트리로 대조하는 운영 예다. 독립적으로 받은 릴리스 지문이 있으면 최종 보고에 고정된 두 값과도 대조한다. 저장소가 아직 게시되지 않았거나 검사가 실패하면 그대로 중단한다. 이전 설치와 기존 CSV를 삭제하거나 변경하지 않는다.

```powershell
& {
  $ErrorActionPreference = 'Stop'
  $url = 'https://github.com/Kohn-Sham-Pople/AI-Chem.git'
  $branch = 'codex/phase2-early-ei-c2-b4-b3-4'
  $parent = 'b2055d9eab1b71883786bf8f4596d967c8a9d3b2'
  $src = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-4-src'
  $line = @(git ls-remote --exit-code $url "refs/heads/$branch")
  if ($LASTEXITCODE -or $line.Count -ne 1) { throw 'REMOTE' }
  $head = ($line[0] -split '\s+')[0]
  if ($head -cnotmatch '^[a-f0-9]{40}$') { throw 'HEAD' }
  if (!(Test-Path -LiteralPath $src)) {
    git clone -q --single-branch --branch $branch $url $src
    if ($LASTEXITCODE) { throw 'CLONE' }
  }
  function Confirm-LocalGit([string]$Expected,[string[]]$GitArgs) {
    $v = @(git --no-optional-locks -C $src @GitArgs)
    if ($LASTEXITCODE -or ($v -join ' ') -cne $Expected) { throw 'LOCAL_GIT' }
  }
  Confirm-LocalGit $url @('remote','get-url','origin')
  Confirm-LocalGit $branch @('branch','--show-current')
  $tree = git -C $src rev-parse "$head^{tree}"
  if ($LASTEXITCODE -or $tree -cnotmatch '^[a-f0-9]{40}$') { throw 'TREE' }
  Confirm-LocalGit "$head $parent $tree" @('show','-s','--format=%H %P %T','HEAD')
  Confirm-LocalGit '' @('status','--porcelain','--untracked-files=all')
  & "$PSHOME\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File (Join-Path $src 'scripts\windows\Invoke-B4B34Offline.ps1') -ExpectedCommit $head
  if ($LASTEXITCODE) { throw 'OFFLINE_STOP' }
}
```

Part 1과 Part 2는 서로 다른 powershell.exe 프로세스다. 전자는 기존 로컬 wheel로 별도 AI-Chem-B4-B3-4를 초기화하고 384개 슬롯, 도구 432회, 가상 요청 816건, SmokeDryRun 56/52와 S2 경계를 확인한다. B3.3 A/B와 B3.4 정상·초과·미확인은 각각 독립된 임시 사건으로 재생한다. 후자는 설치·영수증·검증 지문을 다시 대조하고 내보내기 후 S2EvidenceCheck를 호출한다. 재실행은 기존 설치와 영수증을 확인하며 미완료 상태를 자동 초기화하지 않는다. 오류 시 종료 코드와 차단 사유만 확인하고 실제 자료를 공유하지 않는다.

기본 탐색 위치는 Downloads이며 기존 AICHEM_EXPORT_DIR 또는 AICHEM_USAGE_CSV와 AICHEM_COST_CSV 쌍도 지원한다. 여러 후보는 자동 선택하지 않는다. 원장이 사용 중이거나 원자료가 바뀌면 재전송하지 않는다. 검토 JSON과 별개로 오프라인 인수는 새 설치의 전용 검증 DB, 영수증, 보고서만 생성한다. 실물 API 호출은 없다.

## 선택적인 로컬 보조 도구

아래 블록은 새 소스와 설치, 과거 상태와 CSV를 읽는다. 기본 S2EvidencePrepare는 검토 초안을 미리 보여 주고 SAVE 문구에 동의할 때만 새 설치 아래 luna-review에 사용자 전용 ACL로 순차 저장한다. S2EvidenceCheck는 조회만 한다. B3.3 판정은 evidence.original에, 독립 세 축과 관측·부족 사유는 evidence.review에 있다. 원문을 콘솔에 덤프하지 않는다. 설치가 완료된 뒤 별도 콘솔에서 한 번에 하나만 실행한다.

```powershell
& {
  $ErrorActionPreference = 'Stop'
  $action = 'S2EvidencePrepare'
  $src = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-4-src'
  $rt = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-4'
  $head = git -C $src rev-parse HEAD
  if ($LASTEXITCODE -or $head -cnotmatch '^[a-f0-9]{40}$') { throw 'HEAD' }
  $raw = & (Join-Path $src 'scripts\windows\Invoke-AIChem.ps1') -Action $action -Lane offline -Runtime $rt -ExpectedCommit $head -Json
  $exitCode = $LASTEXITCODE
  if (!$raw) { throw 'EMPTY' }
  $r = ConvertFrom-Json -InputObject $raw
  if ($exitCode -or $r.error -or $r.active -ne $false -or $r.live_dispatch -ne 'HOLD') { throw 'HOLD' }
  $r.evidence.review | Select-Object level,full_id_match,custody,activity,finality,provisional_A,provisional_B,reason | Format-List
  Write-Host $r.evidence.next_action
}
```

- 공개 Tracking ID 전체를 전용 키 행에서 비표시 콘솔로만 대조한다. 비밀키 입력 금지. 취소는 !, 관측 미확인은 ?다. CSV 자체를 별도 확인 자료로 재입력하지 않는다. 원문 ID를 저장하지 않는다. 대조 성공 후에도 당시부터 키의 단독 사용·교체·노출 여부가 불명이면 KEY_CUSTODY_UNCERTAIN이다. 과거 노출 가능성이 남아 있으면 예를 선택하지 않는다.
- 모든 화면의 기간이 사건 UTC 하루 전체를 포함하고 상호 포함 관계와 기간 전체 유일성을 확인할 때만 공통 범위를 입력한다. 14자리 UTC 시작과 끝(제외)을 공백으로 구분한다. 필터·타 활동·누락·조정을 확인할 수 없으면 ?로 둔다. 불명 정보는 0이 아니다. 대시는 실제 월 순가용액이 아니다. 설정액만 확인한 경우 월과 설정액만 입력한다. 관측 갱신 UPDATE는 새 버전이며 KEEP은 유지, WITHDRAW는 철회다. 철회·원자료 변경·시계 역행·불완전 기록은 보류한다.
- 세 독립 원자료가 실제로 있는 경우에만 같은 블록의 action을 S2EvidenceTranscribe로 바꿀 수 있다. 기존 AICHEM_LOCAL_REVIEW로 지정한 별도 사용자 전용 디렉터리에서 key.source, activity.source, billing.source를 읽고 직접 대조한다. CSV, 검토 초안, 중복 자료, 기존 JSON 전사본은 독립 자료로 허용하지 않는다. 지문은 출처의 진위를 보장하지 않는다. 공급자의 명시적 최종 집계 시각과 FINAL_COST가 없으면 발행하지 않는다. 다운로드·관측 시각은 사용할 수 없다. TRANSCRIBE 확인 후 같은 위치에 key.json, activity.json, billing.json을 새로 저장하고 B3.3 검증기로 재검사한다. 부분 기록으로는 확정할 수 없다. 수동 정산은 선점 전 [기존 B3.3 절차](ei_c2_b4_b33.md)에서만 별도 결정한다.

## 보류액과 실행 경계

|경로|기존 원금|신규 최대 예약|합계 nUSD|판정|
|---|---:|---:|---:|---|
|잠정 A|2,560,000|281,600,000|284,160,000|미전송 3개 심사만|
|잠정 B|2,560,000|284,160,000|286,720,000|Luna 5,120,000으로 120,000 초과|
|독립 최종 정산 후 A 예시|106,900|281,600,000|281,706,900|기존 경로|
|독립 최종 정산 후 B 예시|106,900|284,160,000|284,266,900|기존 경로, 추가 동의 필요|

S2 내부 잔액은 잠정 A 전 497,440,000, 전량 예약 가정 후 215,840,000이다. 전체·S2·Luna 및 같은 한국 날짜에만 일일 비용으로 한 번씩 반영한다. 설정액 500,000,000과 독립 관측 499,893,100이 같은 월의 유일한 활동과 일치하면 내부 여력은 min(499893100, 497440000)이다. 배타적 사용을 확인한 경우에도 관측 순액이 없으면 내부 추정만 표시하고 CURRENT_NET_BALANCE_REQUIRED로 차단한다. 추정치를 관측값으로 입력하지 않는다.

공통 AI-Chem-Luna-settlement-v1의 배타적 선점만 두 경로를 닫는다. 초안·조회는 선점하지 않는다. 잠정 A 선점 뒤 B는 영구 차단한다. 정책·사건·이전 지문·설치·SID·영수증·원장·자료·선택·요청 행렬을 결합한다. 승인 6개 결정, 위험별 수용, 최대 900초 및 각 전송 전 31초, 소모 선기록과 직전 확인을 검사한다. 시간 경계, 권한 오류, 중단이나 소모 후 재시도는 허용하지 않는다. 로컬 관리자에 의한 모든 변경을 검출할 수는 없다.

격리 시험은 Desk와 실제 예산·원장·응답 검증기에 임시 사건 및 메모리 HTTP를 연결한다. Terra → Sol → Astra의 count와 generation 각 1회만 가능하다. 초과·미확정은 해당 요청에서 중단하고 과거 노출과 분리해 합산한다. 종료 후 최종 근거와 별도 결정이 있어야 추가 기록으로 과거 한 건을 대체할 수 있다. 신규 미확정액·선택·소모는 유지한다. 조정 또는 충돌은 ADJUSTMENT_REQUIRED다. B3.4 운영 선점·권한·전송·후속 정산은 연결하지 않았다. 별도 정책 발효와 운영 경로 검토, 사용자별 증빙과 각 결정이 모두 필요하다.

## 공개 문서와 한계

2026-12-29 조회. 사고 당시 원장에 결합된 요율로 대조한다. 현재 공개 표를 과거 청구서로 사용하지 않는다.

- [Usage와 비용](https://help.openai.com/en/articles/10478918-reviewing-api-usage-and-costs)에서 UTC 기간, 최근 표시 지연 및 필터·가시성 차이를 확인한다.
- [월별 내보내기](https://help.openai.com/en/articles/20001072-exporting-monthly-usage-details-from-the-api-usage-dashboard)는 서비스 기간과 조직 단위 비용을 구분한다. 특정 계정의 최종 집계 여부는 확인할 수 없다.
- [Spend limits](https://developers.openai.com/api/docs/guides/spend-limits)의 키·프로젝트·조직별 범위와 집행 지연을 고려한다. 키 한도는 최대 청구액 보장이 아니다.
- [가격](https://developers.openai.com/api/docs/pricing) 및 [캐시](https://developers.openai.com/api/docs/guides/prompt-caching)는 기존 가격·캐시 검증에만 적용한다. 계정별 보장과 무과금은 추론하지 않는다.
