# EI-C2-B4-B3.2 · Luna 사고 대조와 오프라인 인수

[직전 구현](ei_c2_b4_b31.md)과 [키 한도 정책 초안](ei_c2_b4_b31_policy.md)을 보존한다. 이 버전은 과거 노출을 대조하는 오프라인 릴리스다. 이전 운영자 안내의 유료 명령은 실행하지 않는다. STRICT, 공급자 상한 미검증, 예산 0, 승인 없음, LIVE_DISPATCH=HOLD를 유지한다.

## 사고와 재현의 범위

운영자가 확인한 Windows 결과는 아래와 같다. Cloud에서는 원본 응답이나 실물 DB를 읽지 않았다.

| Luna 순서 | HTTP | 시간 | 원장 판정 |
|---|---|---|---|
| count | REPLIED 200 | 3469 ms | 349 입력 토큰, SETTLED 0 |
| generation | REPLIED 200 | 4140 ms | INCOMPATIBLE, response_status·usage·actual_usage_cost 미기록 |

S2KeyRun 종료 4 이후 전송은 없었다. S2Reconcile 종료 0은 판독 성공이다. 원래 오류를 보존하고 파생 진단만 `LEGACY_INCOMPATIBLE_UNRESOLVED`로 표시한다. 예약·pending·unknown_exposure·exposure는 **같은 2,560,000 nUSD(USD 0.00256)**를 나타낸다. HOLD, USAGE_UNKNOWN, UNKNOWN_EXPOSURE, unresolved 1, settled 0, external_bill NOT_VERIFIED다. 합계의 0과 12월 22~28일 프로젝트 대시보드 개요의 0건·0토큰·USD 0.00은 미청구 증명이 아니다. 집계 범위와 반영 시차가 있다. 349는 별도 count 결과다. 생성 성공 여부, 응답 원문의 usage 유무, 단일 원인과 실제 청구액은 알 수 없다.

수정 전 고정 G4 합성 응답에 공식 예시와 같은 전부 0인 tool_usage 객체를 넣으면 `billing_identity`가 객체의 참값만 보고 INCOMPATIBLE로 중단했다. 수정 후 같은 시험은 4+4 완료다. 이는 가능한 원인 하나를 재현한 것이다. 다른 후보로 deprecated retention의 24h 등도 있다. 원문 지문에서 원문을 복원할 수 없다.

## B3.1의 도달 가능한 지점과 B3.2 진단

`smoke.Stage.exchange`는 전송 직후 HTTP, 요청 지문과 제한 내 응답 지문을 확보한다. `generation → adapter.decode`의 전송·길이·빈 본문·JSON·객체 오류, provider 오류, `billing_identity`의 두 ID 및 object 검사, `provider.identify`의 미승인 모델·스냅샷은 각각 별도 오류다. `profiles.profile`의 로컬 모델 미등록도 INCOMPATIBLE이지만 고정 S2 행렬, 사전 승인 및 같은 모델 count가 검증된 이 경로에서 임의 응답의 model이 그 인자가 되지 않는다. 다음은 정상 HTTP 200에서 **status와 usage 기록 전** 같은 오류로 합쳐졌던 모든 원격 필드 검사다.

| 검사 순서 및 필드 | 직전 버전 거절 조건 | 현행 세부 코드 및 처리 |
|---|---|---|
| service_tier | default 외 전부, 누락·null 포함 | SERVICE_TIER, 과금 보류 |
| tool_usage | 비어 있지 않은 값 | HOSTED_USAGE, 아래 고정 S2 예외 |
| modalities | 생략 또는 [text] 이외 | MODALITIES |
| prompt_cache_retention | 생략·null·30m·12h 외 | RETENTION, 고정 S2의 24h 최대 보관만 추가 |
| prompt_cache_options | 생략·null 이외의 비객체 | CACHE_FORMAT |
| 같은 객체의 키 | mode, ttl, comparison_response_id 외 | CACHE_KEYS, 낯선 이름 폐기 |
| .mode | 생략 또는 implicit 외 | CACHE_MODE |
| .ttl | 생략 또는 30m 외 | CACHE_TTL |
| .comparison_response_id | 생략·null 외 | CACHE_COMPARISON |
| reasoning | 생략·null 포함 비객체 | 잘못된 형식은 REASONING_FORMAT, 생략·null은 유효 usage 검증 뒤 REASONING_REQUIRED |
| reasoning.mode | 생략 또는 standard 외 | REASONING_MODE |
| reasoning.experimental | 참으로 평가되는 값 | EXPERIMENTAL, 누락·null·빈 객체 이외 차단 |
| prompt_cache_retention 재검사 | 12h | RETENTION, 과금 보류 유지 |

상위 오류 INCOMPATIBLE을 유지한다. `RESULT.diagnostic`와 S2 보고의 동일 필드에는 BILLING 또는 EVALUATION, 고정 reason과 field, MISSING·NULL·자료형 범주 observed만 남긴다. 저장과 재판독 모두 닫힌 목록으로 검사한다. 기존에 보존한 상태·지문 외에 응답, 출력, 헤더, 임의 이름·값, ID나 사용자 경로를 진단에 넣지 않는다. RESULT 커밋 전 프로세스 손실 시에는 SENDING의 미확정 상태만 남을 수 있다.

뒤이은 status 기록, 유료 가능 output 종류 차단, `Usage.parse`, `Usage.cost`, count 차이·캐시·상한 검사와 `envelope` 재검사, normalize, G4 채점은 다른 단계다. store, background, parallel_tool_calls, previous_response_id, medium 노력 불일치는 EVALUATION 단계의 STORE, BACKGROUND, PARALLEL, PREVIOUS, EFFORT다. 평가에 필요한 reasoning 생략·null도 통과시키지 않는다. 청구 귀속과 고정 요율·등급·도구·캐시 조건, 최종 status, 상세 토큰 합계, count 일치 및 한도가 검증되면 평가가 실패해도 사용량과 내부 계산액을 남긴다. 평가 실패는 항상 후속 요청을 멈춘다. 공급자 청구는 별도다. 가격 충돌이나 손상·누락 usage는 미확정으로 남기며 예약과 관측 초과는 더 큰 값으로 한 번만 잡는다. 12시간 쓰기 수량까지 실제로 계측되고 요율이 검증된 경우의 기존 CACHE_POLICY 중단 및 초과 처리는 유지한다.

### 공개 근거 검토일 2026-12-28

- [Responses API](https://developers.openai.com/api/reference/responses) · [Create 응답 스키마와 예시](https://developers.openai.com/api/reference/resources/responses/methods/create). tool_usage는 기본 모델과 별도이며 미사용 계열에도 0이 올 수 있고 일부 사용량이 누락될 수도 있다. 생략·null·빈 객체의 기존 처리를 유지하고 거짓으로 평가되는 비정상 형식은 거절한다. 새 예외는 고정된 S2 G4 요청에만 적용한다. tools 빈 배열, tool_choice none인 요청 행렬 및 응답의 모순 없는 도구 설정(TOOLS, TOOL_POLICY), output 종류 검사를 유지한다. 예시의 image_gen 입력·출력·합계 및 두 세부 text/image 집계와 web_search.num_requests 모두 정확한 정수 0일 때만 해당 구조를 허용한다. 부분 집계·추가 필드·bool은 거절한다. 다른 허용 가능한 공급자 변형도 미검토 상태에서는 멈춘다.
- [Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching). 고정 요청에 별도 옵션이 없으면 implicit, 기본 TTL 30m이다. 24h 최대 보관과 최소 쓰기 TTL은 독립이다. 고정 GPT-6 계열 S2의 최대 보관 표기만 추가하고 12h TTL, 명시적 비교 대상, 비기본 모드나 미검토 키를 허용하지 않는다. 24h 보관으로 12h 쓰기 비용을 가정하지 않는다.
- [가격표](https://developers.openai.com/api/docs/pricing). 기존 표준 단가와 정수 nUSD 연산을 유지한다. Luna 단기 입력·캐시 읽기·출력·30분 쓰기·12시간 쓰기 단가는 토큰당 각각 100·10·500·125·250 nUSD다. 도구 집계 0이나 가격표만으로 계정 청구액과 공급자 상한을 확정할 수 없다.
- [Usage와 Costs](https://help.openai.com/en/articles/10478918-reviewing-api-usage-and-costs). UTC 기간 및 조직·프로젝트 선택을 구별한다. 외부 자료는 이번 실행에서 조회하지 않는다.

## Windows PowerShell 5.1 오프라인 인수

별도 전달·게시가 승인된 뒤에만 새 전체 이력 소스를 `%LOCALAPPDATA%\AI-Chem-B4-B3-2-src`에 준비한다. 원격 게시 자체는 이번 작업에 포함되지 않는다. 최종 보고 SHA와 소스 HEAD를 독립 대조한다. 기존 Python 3.12와 B3-A의 검증된 로컬 휠을 재사용한다. 각 블록은 서로 다른 새 창에서 실행한다. 기존 설치, 정책, 계정, 키, 관측이나 승인 상태를 재설정하지 않는다.

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-2-src')
$head = git rev-parse HEAD
if ($LASTEXITCODE -or $head -cnotmatch '^[0-9a-f]{40}$') { throw 'HEAD' }
& .\scripts\windows\Invoke-B4B32Offline.ps1 -Part 1 -ExpectedCommit $head
if ($LASTEXITCODE) { throw 'STOP' }
```

첫 창에서 종료 0, 검증 PASS와 창 닫기 안내를 확인하고 닫는다. 두 번째 창에서 아래를 실행한다.

```powershell
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Join-Path $env:LOCALAPPDATA 'AI-Chem-B4-B3-2-src')
$head = git rev-parse HEAD
if ($LASTEXITCODE -or $head -cnotmatch '^[0-9a-f]{40}$') { throw 'HEAD' }
& .\scripts\windows\Invoke-B4B32Offline.ps1 -Part 2 -ExpectedCommit $head
if ($LASTEXITCODE) { throw 'STOP' }
```

1. 새 런타임 `AI-Chem-B4-B3-2` 생성 전 S2History로 이전 설치를 확인한다. B3까지의 빈 실전 원장 조건을 유지한다. B3.1은 커밋·부모·트리·모듈 지문, 설치 마커와 영수증 둘, 이전 연결, 합성 원장과 경계 봉인을 확인한다. 사고 전 `s2-66f6e5442cda81c351fd5324.json`의 정규 바이트와 파일명 지문(앞 24자리), 빈 live의 최초 INIT 지문을 검증한다. 현재 live는 그 INIT에 연결된 CLAIM, 두 RESERVE/SENDING/RESULT, STOP이어야 한다. 실제 사용 당시의 결정 6개, 계정 관측, 소모 지문, 요청·요율·예약·원장 체인을 대조한다. 만료된 권한을 재발급하거나 이전 설치 코드를 실행하지 않는다. 로컬 지문은 원격 증명이 아니다.
2. 과거 DB는 mode=ro 및 query_only로 읽는다. 보조 파일이 있으면 BUSY로 멈춘다. 원본을 옮기거나 WAL을 지우지 않는다. 새 설치의 `state/s2-incident.json`은 첫 합성 S2 인수 시 한 번만 생성하고 이후 원장 대조 때 바이트 일치를 요구한다. `s2.prior_incident`와 새 설치의 빈 `s2.live`를 구분한다. 이전 사고가 별도 장부 증가분으로 중복 산입되지 않는다. 링크 누락이나 불일치도 전송을 열지 않는다.
3. 384/384, 도구 432, 가상 816, 드라이런 56/52와 격리 G4 4+4, Terra 초과 중단, 누락 usage 보류를 확인한다. 둘째 창에서 PERSISTENCE_PASS 및 OFFLINE_FUNCTIONAL_PASS와 함께 `exit=0 part=2 verification=PASS detail=LEGACY_INCOMPATIBLE_UNRESOLVED disposition=HOLD unresolved=1 exposure_nUSD=2560000 new_real_api_calls=0`이 나와야 한다. 종료 4나 검증 실패 시 해당 코드에서 중단하고 모든 자료를 보존한다. INDEPENDENT_RUN은 별도 프로세스 조건을 뜻한다. 원래 사고의 종료 4와 구분한다.
4. 기존 3.9 EI 2,153개와 3.12 Agent 1,079개에 같은 신규 ID를 추가한다. 범위 외 1,605개와 명시적 제외 2개를 유지한다. Cloud에서는 Windows ACL과 실물 이관 결과를 판정하지 않는다.

## 향후 별도 수동 대조

청구 확정 이후 신뢰할 수 있는 사용량·비용 내역에서 해당 조직·프로젝트·전용 키, 실제 UTC 구간과 월 경계, 모델·등급·엔드포인트, 요청 지문 또는 단일 요청으로 입증되는 귀속, 캐시·생성·도구·실패 과금, 단위와 반올림 정밀도를 대조한다. 지연 집계, 다른 활동 혼입, 불명확한 0, 귀속 불가나 상충 시 HOLD를 유지한다. 충족 시에도 원본과 지문을 보존하고 별도 정산 후보, 근거 지문, 검토자 결정과 시각, 기존·변경 노출 및 감사를 추가 기록해야 한다. 이번 버전에는 확정이나 해제 기능이 없다.

Luna 재실행은 원 요청의 종결과 중복 위험 해소, 호환성 재검증, 최신 한도·잔여액 확인 및 새 독립 승인이 필요하다. 미전송 세 모델은 이전 미확정 건 해소와 전체 노출 재검토, 별도 범위·행렬·예약 및 신규 승인 후에만 검토할 수 있다. 어느 쪽도 기승인, 자동 재개, 우회 키나 재시도를 허용하지 않는다.
