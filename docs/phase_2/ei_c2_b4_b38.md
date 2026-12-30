# EI-C2-B4-B3.8 · Sol·Astra S3 U2 한정 검토와 인수

**STRICT 기본, 부속안 PROPOSED·비활성, 실제 승인과 예산 0, 실전 HOLD.**
게시·오프라인 시험·Windows 인수는 유료 실행 동의가 아니다. 기존 계산이나 계정 설정을 다시 하지 않는다.
[부속안](ei_c2_b4_b38_policy.md)의 [규범값](ei_c2_b4_b38_policy.json)은 s3_policy.policy에서
두 파일의 원본 바이트, Markdown의 JSON 블록과 코드가 재구성한 규범 전체를 대조한다.

## 적용 범위와 근거

- src/ai_chem_input/early_integration의 원본 v1.0 계약과 contracts.py, cases.py U2, scripted.py,
  protocol과 render를 그대로 사용한다. 실제 자원 접근, 제출, 파일·셸 실행, 계정 자료 전송 및 보호 해제는 금지다.
  평가 데이터는 합성 전용이다. [B2 단계표](ei_c2_b2.md)는 S3 U2를 정하지만 S2 부분 통과 뒤 선별 전이를
  정하지 않는다. 4개 모델 비교·순위나 일반 성능 증명이 아니다. Luna·Terra 재시도와 S4 전이는 없다.
- §7.2의 최대 비용 불명 시 보류와 선예약 원칙은 [B4-A의 원문 대조표](ei_c2_b4_a_policy.md)를 따른다.
  S2 G4만을 다룬 B4-A·B1·B2·B3·B3.1의 예외나 B3.2~B3.6의 사고 결정을 승계하지 않는다.
  B3.8 발효를 별도로 선택한 이 한 번에만 두 문구의 대체안은 다음과 같다.
  **청구 상한이 미검증인 경우에도 두 모델 U2에 한해 위험별 수용, 현재 계정·요율 확인, 별도 내부
  예산 및 일회 결정이 모두 유효하면 매번 보수적 내부 금액을 먼저 예약할 수 있다. 과거 동일 Luna의
  미결 한 건을 전액 유지한다. 새 미결 또는 초과는 즉시 중단한다.** 그 밖에는 원래 STRICT가 적용된다.
  공급자 상한·청구 상태는 그대로 UNVERIFIED·NOT_VERIFIED다.
- agent_host/ai_chem_agent의 기존 smoke_policy.Grant, smoke_store.History, operations.Desk, remainder,
  persistence, s2, 기존 Windows agent.py·s2_actions.py의 허용 목록은 변경하지 않는다.
  이들은 S3 실전 승인을 발행하지 않는다. 신규 scripts/windows/s3_cli.py는 별도 S3 전용 진입점이다.
  이전 코드는 기존 데이터를 읽는 데만 쓰고 B3.6 설치·소스·계약·프로필을 원래 문맥에서 대조한다.
- campaign_offline.replay_inputs가 [Hotfix 재생](ei_c2_b4_b37.md)의 결과와 읽기 전용 원장을 함께 반환한다.
  B3.6 43c19534d6aafbcfe3d62c6b5b04c578daa3777e, Hotfix 2993f74bc381820dbd2016b7f510c8bed6022202
  (부모 14dc0ef9150c5387724bea2b7cf4769fdb008423)와 새 소스를 분리한다.
  실패한 원래 B3.7 설치는 사용하지 않는다. campaign_review.campaign에서 원래 결정 시점의 관측,
  원장·선점·소모·설치 증명·감사 끝·공식 내보내기와 채점을 재구성한다. review.json의 proof와
  설치 ID, s2-campaign-b37.json 전체, offline-receipt.json을 별도로 다시 계산한다.
  제출 사건과 요청 지문, SID, ACL, 이전 DB와 보조 파일 부재, CSV 내용 지문, Git 부모·트리를
  현재 결속에 포함한다. 기존 후속 선점 디렉터리와 이전 정산은 배타적이다. 파일 교체·충돌이면 중단한다.

|S2 이력|평가|내부 정산 nUSD|보류 nUSD|
|---|---|---:|---:|
|Luna|UNAVAILABLE|0|2560000|
|Terra|INTENT_FAIL|604000|0|
|Sol|GRADED_PASS|1126000|0|
|Astra|GRADED_PASS|4952000|0|

과거 HTTP 8, 전송 4/4, 채점 3/4, 정답 2, 오답 1, 불가 1로 PARTIAL이다. REMAINDER만 전부 정답이다.
6682000 + 2560000 = 9242000이다. CSV 106900은 표시액 대조에만 쓰며 자동 정산하지 않는다.

|이전 보류 사유|별도 해소 요건과 남는 사실|검사 시점 및 중단 예|
|---|---|---|
|TRANSITION_UNKNOWN|선별 탐색 전이 선택, 전체 판정 PARTIAL 유지|발급·매 전송 DECISION|
|PRIOR_UNRESOLVED|동일 Luna만 전액 유지 선택, 새 미결 불허|시작·매 전송 INCIDENT_CHANGED, ARCHIVE_CHANGED|
|PROVIDER_BOUND_UNVERIFIED|가격 및 모든 해당 위험을 개별 확인. 청구액 미확인 유지|발급·예약·응답 RATE_CHANGED, UNKNOWN_BILLING|
|S3_RELEASE_MISSING|게시 SHA와 tree, 공식 자료 및 인수 결속의 개별 릴리스 검토|프로세스 시작·매 전송 SOURCE_CHANGED, RECEIPT_CHANGED|
|NO_APPROVAL|별도 발효·일회 승인과 마지막 확인, 취소·만료 시 소모|발급·시작·매 전송 DECLINED, REVOKED, TIME_SHORT|
|NO_BUDGET|이번 실행 204800000만 별도 승인. USD 5와 0.50은 자동 승인 없음|갱신·매 전송 BUDGET, REMAINING, BALANCE_CONFLICT|

## 가격과 입력 결속

2026-12-30 공개 문서 확인. [표준 요율](https://developers.openai.com/api/docs/pricing),
[Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol),
[Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra),
[캐시](https://developers.openai.com/api/docs/guides/prompt-caching),
[입력 계산](https://developers.openai.com/api/docs/guides/token-counting),
[무료 입력 계산](https://help.openai.com/en/articles/4936856-understanding-and-counting-tokens),
[함수 호출](https://developers.openai.com/api/docs/guides/function-calling),
[추론](https://developers.openai.com/api/docs/guides/reasoning)을 대조했다.
2026-12-27 저장소 표준 참조판을 유지한다. 공개 표준 글로벌 텍스트 요율과 무료 입력 계산은
개인 계정 적용, 실제 입력 토큰, 실패·추가 청구 또는 특정 응답의 동작을 보장하지 않는다.
버전·실제 적용 범위가 다르거나 확인 불가하면 진행하지 않는다.

|모델|입력·캐시 읽기·출력·쓰기 30분·12시간 nUSD/토큰|8192/1024 1회|2048/1024 1회|선택한 2회 합|
|---|---|---:|---:|---:|
|Sol|2000·100·10000·2500·5000|51200000|20480000|40960000|
|Astra|8000·400·40000·10000·20000|204800000|81920000|163840000|

매 턴 count 0. 생성은 profiles.maximum과 최악 쓰기 단가 × 입력 + 출력 단가 × 1024를 대조한다.
입력 272000 초과 시 전체 장문 구간 적용, 추론은 출력에 포함한다. 30분 기본, 12시간 쓰기까지
예약하지만 실제 12시간이나 미지원 과금은 중단한다. 24h 표기 자체는 과금 TTL의 근거가 아니다.
8192안 512000000은 월 한도보다 12000000 많다. 같은 달이면 과거 정책 차감 284160000에
204800000을 더해 488960000, 여유 11040000이다. 과거 잔여 215840000은 현금 잔액이 아니다.
각 모델의 기존 비용 노출과 신규 예약을 모델별 한도와 비교한다. 요청·단계·KST 일·캠페인 및 월 총액,
화면 순액을 따로 검사한다. 확인된 순액에 과거분을 다시 빼지 않는다. 네 사건이 같은 달이면 순액
대조 기대치는 493211100이다. 순액 항목 미제공은 단독 사용·네 사건 대조와 추가 위험 선택이 필요하다.
대시·오류·상충·미상은 예외가 아니다. 월초 UTC 12시부터 다음 월 시작 14시간 전까지만 인정하고
관측 만료도 그 안에 두며 월별 신규 관측을 요구한다. 월 이동 시 과거 캠페인 차감과 미결은 유지한다.

smoke_wire.Question과 adapter.Conversation이 각 모델의 별도 세션을 만든다. 저장·백그라운드·병렬 도구·
자동 축약을 끄고 medium 추론과 엄격한 구조를 쓴다. 첫 턴은 get_available_resources 하나와 빈 객체만 허용한다.
두 번째에는 전체 첫 output의 순서·암호화 추론·함수 항목을 그대로 넣는다. item id 대신 call_id를 사용하고
rebuild가 서버 ID, 로컬 키, 인자 지문, SYNTHETIC과 guards를 검증한다. 전체 영수증을 포함한 바이트를 다시
만들어 count와 생성 직전 대조한다. 실제 동적 지문은 예약에 기록한다. 응답·추론 원문은 저장하지 않는다.
합성 요청 크기(count/생성 바이트)는 Sol 3012/3152 → 3842/3982, Astra 3014/3154 → 3844/3984다.
바이트는 토큰 수가 아니다. 2049 이상이면 해당 생성과 후속 호출을 막는다. 짧은 출력은 추론으로 소진되거나
도구 이후 문맥이 커져 중단될 수 있다. 임의 축약·대체는 없다. grade는 HOLD와 근거, 96/320, 차액 224,
미관측 예약·추가 수량 미확정을 요구한다. 224 가용 또는 7건 가능 주장을 허용하지 않는다.
G4 예외가 없으며 오답도 중단한다. 유효 최종 사용량은 채점 실패와 분리해 내부 대조한다.
비용 불명은 전액, 초과는 더 큰 관측액까지 보류한다. 이미 나간 요청은 철회로 취소되지 않는다.

## Windows 11 · PowerShell 5.1

게시 보고의 한 블록만으로 인수한다. B3.6 venv와 기존 로컬 CSV 위치를 유지한다. 새 설치는
LOCALAPPDATA 아래 AI-Chem-B4-B3-8-src 및 AI-Chem-B4-B3-8이다. Invoke-B4B38Offline.ps1이
독립 격리 Python 두 번으로 ArchiveCheck와 MemoryAcceptance만 실행한다. 15초마다 경과를 표시한다.
두 번째는 첫 검증 지문을 재확인한 뒤 임시 전용 ACL 안에서 실제 결정·예약·전송 직전 검사·내부 정산·
재생 코드를 메모리 응답과 함께 시험한다. 전용 보호 하위 폴더에서만 쓰고 충돌 없는 동일 볼륨 발행을 쓴다.
OWNER RIGHTS 예외를 열지 않는다. 오프라인 결과 verified-archive.json과 offline.json은 동일 내용만 재사용한다.
SOURCE_CHANGED, BUSY, ACL_TRUST, HOTFIX_CHANGED, RECEIPT_CHANGED가 발생하면 자동 복구하지 않는다.
원자료와 실패 위치를 보존하고 기존 소스·파일·동시 쓰기 여부를 대조한 후 같은 인수 블록만 재실행한다.
체크아웃이나 원장 삭제, 권한 완화, 초기화, 기존 승인 가져오기를 하지 않는다.

향후 별도 운영 검토 시에만 인수한 새 소스 루트에서 다음 한 동작 형식을 사용한다.
마지막 두 인자는 게시된 B3.8 커밋과 트리다. 아래의 유일한 예는 읽기 전용 사전 검사다.

~~~powershell
& "$env:LOCALAPPDATA\AI-Chem-B4-B3-6\venv\Scripts\python.exe" -I -S -B -X utf8 .\scripts\windows\s3_cli.py S3Preflight $ExpectedCommit $ExpectedTree
~~~

|순서와 허용 동작|경계와 사용자 확인|
|---|---|
|ArchiveCheck, MemoryAcceptance|오프라인 전용. 운영용 폴더·키·승인 불사용|
|S3Preflight|운영 사전 검사. 두 인수 파일과 과거 사건 일치, 미선점 확인|
|S3Refresh|기존 대상 유지. 이번 달 단독 사용·네 쌍의 귀속·권한·가격 확인, 조직·프로젝트 미표시 NOT_VISIBLE, 키의 실제 월·설정액·순액 또는 항목 미제공 입력|
|S3ReleaseReview|정책·대상·원장·요율·예약 지문 검토|
|S3Practice|비밀키 없는 확인 문구 연습. 선점 전 오류는 수정하고 갱신·재검토 가능|
|S3Issue|CLAIM 문구가 첫 영구 선점이다. 그 후 항목별 발효·전이·과거 예외·위험·계정·가격·예산·일회 결정을 독립 입력한다. 거절해도 재발급 금지|
|S3Run|시작 기록 선소모, 대상 공개 ID·표시명·Tracking ID 대조, 최종 확인 후 Windows 전용 비표시 콘솔로만 키 입력|
|S3Reconcile, ExportS3Report|시작된 실행의 두 감사 체인과 비용·단계 대조 및 별도 s3-지문.json 불변 내보내기. 외부 청구 확정 없음|
|S3Revoke|선점 후 별도 창에서 영구 중단. 원장이 불완전해도 발급·실행을 재개하지 않는다|

전용 입력은 대소문자 구분, 한 줄씩 한 번만 붙여넣고 Enter, Ctrl+U 전체 지우기, Esc 취소다.
운영 선점만 설치 밖 AI-Chem-S3-U2-once-v1을 배타 생성한다. 승인 900초·관측 3600초·KST 자정 중
먼저 도래한 때에 만료한다. 각 남은 요청당 승인 잔여 31초를 확보하고 질문당 90초, 요청당 최대 30초다.
CLI는 예약·시도 및 설치 밖 감사 지문을 먼저 신규 파일로 동기화한다. 시작·부분 쓰기·만료·철회·
보고서 충돌 뒤 재발급·재시작·재전송하지 않는다. 불완전한 체인은 원본을 보존하고 별도 검토한다.
외부 계정 변경이나 서버 처리 여부를 로컬 파일로 실시간 증명하지 못한다. 동일 사용자 권한으로
설치와 외부 앵커 전부를 악의적으로 조작하는 경우, 다른 PC의 활동까지 보장하지 않는다.

## 검증 기록 해석

기준판은 본판 2534/1460에 두 환경에서 실제 수집된 Hotfix 8개씩을 더한 2542/1468이다.
기존 집중 범위 전체를 신규로 세지 않는다. Python 3.9.19 EI와 3.12.14 Agent는 기존 제외와
시험 ID를 유지해 독립 환경에서 한 번씩 실행한다. B3.7 JUnit의 장시간 모듈은 remainder, residual,
resume이다. 2 CPU에서 DB·시간 의존 시험을 추가 분할하지 않고 두 환경만 병렬화한다.
기존 384 슬롯, 도구 432, 가상 요청 816과 SmokeDryRun 56/52는 S3 결과와 분리한다.
합성 8 HTTP·도구 2, 2048 입력·128 출력의 내부 비용 53760000 nUSD는 시험용이다.
최종 수치와 게시 지문은 커밋 후 JUnit 대조 결과로 보고한다. Windows 실물 인수는 별도다.
