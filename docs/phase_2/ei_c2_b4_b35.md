# EI-C2-B4-B3.5 전용 키의 현재 순가용액 미표시

## 실행 경로와 인수 지점

| 단계와 함수 | 기존 차단 | B3.5 경계와 사용자 결정 | test_b4_capacity |
|---|---|---|---|
| Invoke-AIChem.ps1, agent.py main, smoke_actions, operational_actions | 명령과 설치·부모가 B34까지 | 전용 설치와 명령, 실제 콘솔, 별도 lane | windows |
| s2_actions.history, persistence, incident, evidence.latest, worksheet | 설치 교차, B34 보고서명과 CSV 경로 | 원래 설치에서 이력 검증, 최신 대조 계승 | history |
| carry.policy/claim, evidence.eligible, settlement.Book | 격리 전용, 현재 잔액 필수 | B34 유지, 신규 capacity 전용 관측과 공통 선점 | refresh, race |
| key_limit, personal, resume, capacity.assess, Desk | 기존 이력 분류와 순잔액 | 별도 유형, 유효기간과 새 위험 각각 선택 | balance, reject |
| operations.verify_local/check_managed, smoke_policy, smoke_store | 기존 정책·예산 분기 | A만 허용, 과거 노출 한 번 반영 | budget |
| Desk.run, smoke_secret.S2Channel, transport, s2.execute, smoke_wire | 대상 대조와 유료 경계 | 소모 후 최종 확인, 각 요청 전 재검사 | run, stop |
| s2.review, S2Reconcile, ExportS2Report | 과거 자료와 현재 자료 판독 | 만료 후 별도 비용 조회, 독립 자료로만 사후 정산 | recovery |

## 판정과 근거

[부속안](ei_c2_b4_b35_policy.md)의 규범 JSON과 별도 [JSON](ei_c2_b4_b35_policy.json)은 동일 바이트로 검사한다.
원계약 §7.2의 초기 예산 0, STRICT 기본, 계약·요율·행렬·도구 범위와 응답 검사는 유지한다. PROPOSED, active=false.
B3.3 확정 정산과 B3.4의 ISOLATED_ONLY는 그대로다. 새 경로는 현재 순가용액을 직접 확인할 수 없는 경우의
심사 근거만 바꾼다. 외부 최대 과금, 크레딧 잔액, 실제 키 잔액과 미확인 약관은 각각 미확인 상태로 남는다.
기존 Luna의 count 1건과 generation 1건은 이전 설치에서 읽는다. 사용량과 비용 대조에 성공해도 Luna 응답 원문,
평가, 4모델 비교, 최종 청구 확정은 복구되지 않는다. 기존 승인 소모도 복구되지 않는다.

2026-12-29 공개 문서 확인 범위

- [Spend limits](https://developers.openai.com/api/docs/guides/spend-limits)에서 강제 한도 도달 후 요청 차단과 집행 시차를 확인했다. 알림 한도는 사용할 수 없다.
- [Reviewing API usage and costs](https://help.openai.com/en/articles/10478918-reviewing-api-usage-and-costs)의 UTC 기간, 필터와 집계 지연을 반영했다. 대시는 0 또는 항목 미제공의 증거로 쓰지 않는다.
- [Monthly usage details](https://help.openai.com/en/articles/20001072-exporting-monthly-usage-details-from-the-api-usage-dashboard)의 활동 내역과 비용 내역은 월간 대조의 서로 다른 자료다. 비용 행의 키와 프로젝트 공란을 산술 일치로 보충할 수 없다.
- [Pricing](https://developers.openai.com/api/docs/pricing)과 [Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching)의 Standard 가격과 30분·12시간 캐시 쓰기 구분을 기존 가격표와 대조했다. 개별 계약·실제 모델 권한·실패 청구·집행 시각은 공개 문서로 확정할 수 없다. 기존 가격 지문과 당시 원장은 보존한다. 가격이나 약관이 달라지면 거절하고 철회한다.

같은 달 단독 사용 예에서 금액 단위는 nUSD다. 키 강제 한도 K 500000000, Luna 보류 H 2560000, 같은 사건의 CSV 관측 C 106900.
기존 미정산 1건과 정산·해제 0을 유지한다. 실측 시 K−C와 다르면 보류한다. 일치하면 min(실측, K−H)를 적용한다.
미제공은 관측 잔액 UNKNOWN으로 표시하고 K−H = 497440000을 내부 심사에만 쓴다.
A는 Terra 25600000, Sol 51200000, Astra 204800000을 순서대로 예약한다. 합계 281600000,
H 포함 284160000, S2 내부 잔여 215840000이다. B의 Luna 누계 5120000은 모델 한도를 120000 초과한다.
각 모델 한도와 요청별·캠페인·일일·S2 한도를 따로 적용한다. H는 전체와 S2 및 Luna에는 항상, 일일에는 KST 같은 날,
키에는 같은 월만 반영한다. 키 한도는 S2와 같고 단독 사용이 필수라서 S2 잔여가 키 내부 여력을 넘지 않는다.
다른 조직 한도는 기존 보수적 검사를 통과해야 한다. 어떤 금액도 외부 결제 보장값으로 사용하지 않는다.

## Windows PowerShell 5.1 오프라인 인수

별도 게시 후 아래 세 값을 최종 보고와 대조한다. 기존 설치 옆에만 설치하며 변경된 원격·불결한 소스는 중단한다.
두 자식 프로세스가 순차 실행되고 부모가 15초마다 경과 시간을 출력한다. 단계와 종료 상태는 호스트 출력,
JSON은 명령 결과로 분리한다. 인수 중 승인, 키 입력, 공통 선점, 정산이나 유료 실행은 없다.

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $branch = 'codex/phase2-early-ei-c2-b4-b3-5'
    $url = 'https://github.com/Kohn-Sham-Pople/AI-Chem.git'
    $parent = '486c795bcdb9b8d6a0c8df55bb872223542aedee'
    $dir = Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-5-src'
    $remote = git ls-remote --exit-code $url "refs/heads/$branch"
    if ($LASTEXITCODE -or !$remote) { throw 'Remote' }
    $head = ($remote -split '\s+')[0]
    if (!(Test-Path -LiteralPath $dir)) {
        git clone --single-branch --branch $branch $url $dir
        if ($LASTEXITCODE) { throw 'Clone' }
    }
    $meta = git -C $dir show -s --format='%H %P %T' HEAD
    if ($LASTEXITCODE -or !$meta.StartsWith("$head $parent ")) { throw 'Commit' }
    $tree = git -C $dir write-tree
    if ($LASTEXITCODE -or $meta -cne "$head $parent $tree") { throw 'Tree' }
    $dirty = git -C $dir status --porcelain --untracked-files=all
    if ($LASTEXITCODE -or $dirty) { throw 'Source' }
    Write-Host $meta
    & "$PSHOME\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File (Join-Path $dir 'scripts\windows\Invoke-B4B35Offline.ps1') -ExpectedCommit $head
    if ($LASTEXITCODE) { throw 'Acceptance' }
}
```

별도 게시 전에 위 명령을 실행하지 않는다. 최종 보고의 SHA를 고정한 인수 블록을 우선 사용한다.
오프라인 통과와 실물 근거 충족은 별도다. 실행은 항상 HOLD로 시작한다. 기존 B3.4 보고서 당시 CSV_PAIR는 당시 관측으로
보존한다. 최신 검토 체인과 CSV 쌍은 새로 읽는다. 명시한 두 환경 변수 AICHEM_USAGE_CSV와 AICHEM_COST_CSV가 우선이며,
그 외에는 AICHEM_EXPORT_DIR 또는 사용자의 Downloads 바로 아래만 확인한다. 삭제된 경우 같은 두 파일을 그 폴더에 복원한다.
동일 지문 중복은 명시 경로나 갱신 시 비표시 이름 선택으로만 처리한다. 경로나 원문은 결과에 싣지 않는다.
CSV_PAIR만 남으면 전체 인수를 반복할 필요 없이 아래 읽기 전용 명령만 다시 실행한다.

```powershell
Set-Location -LiteralPath (Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-5-src')
$head = git rev-parse HEAD
$entry = '.\scripts\windows\Invoke-AIChem.ps1'
& $entry -Action S2CarryPreflight -ExpectedCommit $head -Lane offline
```

## 인수와 분리된 향후 사용자 절차

각 명령은 별개다. 자동으로 이어 실행하지 않는다. 새 창에서는 위 세 변수와 위치를 다시 설정하고 게시 SHA를 확인한다.
이 문서는 실제 위험 수용이나 실행 지시를 발급하지 않는다.

1. `& $entry -Action S2CarryRefresh -ExpectedCommit $head -Lane offline`에서 만료된 현재 관측과 누락된 항목만 입력한다. 과거 공개 ID 대조와 UTC 사건은 재사용한다. 변경·교체·노출 의심, 필터 누락 또는 대기 중 사용이 있으면 중단한다. 모름은 `?`, 취소는 `!`이다. 현재 키의 월 강제 한도를 확인하고 실제 순잔액이 제공되지 않는 경우에만 `ENFORCED YYYYMM 0.50 NOT_DISPLAYED`를 사용한다. 숫자가 표시되면 `ENFORCED YYYYMM 0.50 REMAINING 실제숫자`를 입력한다. 로딩·권한 오류는 ERROR, 모순은 CONFLICT다. 집행 구간은 UTC−12와 UTC+14 달력의 교집합이다. 내부 계산액을 입력하지 않는다. 미리보기와 저장을 확인해도 실행권은 없다.
2. `& $entry -Action S2CarryReleaseReview -ExpectedCommit $head -Lane live`에서 검토한 커밋과 트리, 계약, 정책, 비용, 불확실성을 확인한다. 이 시점까지 A와 확정 정산 중 어느 쪽도 선점하지 않는다.
3. `& $entry -Action S2CarryIssue -ExpectedCommit $head -Lane live`는 별도 결정이다. 공통 디렉터리 생성 순간 A만 가능하고 B는 영구 폐쇄된다. 충돌하면 중지한다. 발효, 위험별 수용, 계정·가격, 후보 예산, A 승인 순으로 각각 결정한다. 후보 전체 USD 5와 그 안의 S2 USD 0.50을 포함한다. 유효시간은 최대 900초와 모든 근거 만료 중 이른 시점이며 KST 일자 변경 구간은 피한다.
4. `& $entry -Action S2CarryRun -ExpectedCommit $head -Lane live`는 별도의 유료 실행 경계다. 공통 소모 기록 후 조직·프로젝트·표시명과 공개 ID를 비표시로 대조한다. 최종 확인과 필요한 조건을 모두 통과한 뒤에만 전용 비밀키 프롬프트가 나온다. 환경 변수, 명령 인수, 공개 ID 칸에는 키를 넣지 않는다. 매 요청마다 남은 시간 31초와 원장, 기간, 근거, 철회 및 남은 예약을 재검사한다. G4만 모델당 count와 generation 한 번씩, 최대 6 HTTP다.
5. 철회는 `& $entry -Action S2CarryRevoke -ExpectedCommit $head -Lane live`다. 전송한 요청을 취소하지는 못한다. 선점 후 결정 거절·만료·중단·부분 파일이 있어도 재발급하지 않는다. 예약 뒤 중단은 미확정 노출로 보존한다. SENDING부터 응답 기록 전까지는 전송 가능 상태로 간주한다. usage가 검증되면 평가 실패와 별개로 반영한다. 오류·초과·미확정·평가 실패는 후속 요청을 중지한다. 어떤 경우도 자동 재시도하지 않는다.
6. 중단·만료 뒤 `& $entry -Action S2Reconcile -ExpectedCommit $head -Lane offline`으로 판독한다. `& $entry -Action ExportS2Report -ExpectedCommit $head -Lane offline`은 진단 보고서만 별도 게시한다. prior_incident, live, capacity에서 이전 비용·신규 요청·평가·노출을 나눠 본다. 외부 청구는 미확인이다.
7. 독립 근거가 새로 완비되면 B3.3의 세 출처와 검토 파일을 AICHEM_LOCAL_REVIEW에서 대조한다. A 선점 전에는 기존 B3.3 별도 정산을 심사한다. A 종료 후에만 `& $entry -Action S2CarrySettle -ExpectedCommit $head -Lane live`에서 과거 결정을 당시 시점으로 재검증하고 별도 명시적 결정으로 H만 대체할 수 있다. 신규 원장·선택·소모·평가 상태는 유지한다. 조정, 근거 충돌, 종료 미확인은 HOLD다. 기존 설치·원장·선점 디렉터리를 지우거나 초기화하지 않는다.

## 오프라인 검증 범위

test_b4_capacity의 windows_dispatch_run_and_recovery에서 설치 경계를 합성 설치로 대체하고 실제 명령 처리,
두 순가용액 분기, 운영 결정·저널·요청 생성·워커·사용량·평가 및 만료 후 독립 정산 판독을 연결했다.
각 정상 경로는 메모리 HTTP 6건, Luna 0건이다. test_stop_terra는 초과와 usage 누락 각각 2건에서 멈추며
전자는 초과 5040000, 후자는 총 미확정 28160000을 유지한다. test_race_prior_version은 B3.3과 같은 디렉터리로
경합한다. test_reject_each_choice와 test_reject_before_secret은 거절·불완전 승인에서 전송 0을 검사한다.
Cloud에서 Windows Git 설치 이력과 SID·ACL, 네이티브 비표시 콘솔, 실제 대시보드와 공급자 응답은 검증되지 않았다.
SOURCE_INTEGRITY와 서명 없는 로컬 지문은 동일 계정이 모든 기록을 함께 교체하는 행위까지 방어하지 못한다.
