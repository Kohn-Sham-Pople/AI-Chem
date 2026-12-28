# EI-C2-B4-B3 개인 연구용 S2 G4 검토와 Windows 오프라인 인수

**현재 운영 상태는 HOLD다.** [개정안](ei_c2_b4_b3_policy.md)과 [규범값](ei_c2_b4_b3_policy.json)은 PROPOSED다. STRICT 기본, 개인 예외 비활성, 계정 근거 없음, 위험 수용·실행 승인 없음, 운영 예산 0이다. 아래 지문은 원본 Git 바이트에 대한 SHA-256이다. 계약과 세 쌍의 정책 파일은 Windows에서도 LF로 고정한다. Python 소스 식별자는 줄바꿈을 통일해 계산한다.

| 대상 | 지문 |
|---|---|
| 원본 계약 | `3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635` (blob `94fcd17b451f96b9dec17a6148bd6e4be548bf52`) |
| [B4-A](ei_c2_b4_a_policy.md) JSON / MD | `86505705dc1bb02ff2b0ef29a444a62247de87018de34c7e171e77a265917040` / `efcc946e788871f1dc61fd09eaa115de62225653d0aa2a98e793a8dd4ee9cebe` |
| [B2](ei_c2_b4_b2_policy.md) JSON / MD | `c6c825d61374ab55bd34ebbacebf4a54c30fad82dfe97af89ccca29125ad290f` / `856b6074b3a181f14ea08f9dd02f7f167437b56de7ca473bc6240a127958c9e5` |
| B3 JSON / MD | `523f7cb44983baca5bf0a97e9398ef45ad8382aa3faab6ab3582afc148ee9b9d` / `de5733bd8650d3fa30f816fee5c03468967ca78d47ee42340a1d5aa55fd1e5bd` |
| S1 / S2 | `1cecb60b5750206436d936ea8f7aaeb2be35fb51226ccc118b4aa1f1cc8cdbb4` / `266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e` |

## 무엇을 확인했고 무엇이 남았는가

2026-12-28 UTC 공개 원문 조회. 각 응답 본문 지문은 개정안 JSON의 public_pages에 있다. 기존 요율 버전은 standard-ref-2026-12-27로 유지한다. 네 모델의 공개 USD 단가와 고정 G4 텍스트 요청을 대조했다. 특정 계정의 계약이나 청구서는 조회하지 않았다.

| 공식 출처와 확인 절 | 적용한 사실 | 미확인 범위 |
|---|---|---|
| [Pricing](https://developers.openai.com/api/docs/pricing) · Standard, Prompt caching, Tools, Regional processing | 아래 네 모델, 글로벌 Standard, 입력 272,000 이하 Short. 지역 처리 10% 가산 조건, 별도 등급·도구 단가가 있어 기본값 외 범위를 거절한다. | 개별 계약과 청구에 다른 항목이 전혀 없다는 보장 |
| [Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching) · GPT-5.6 and later, Cache lifetime, Calculate input cost | 지원 모델에서 기본 활성, 최소 1,024토큰. 옵션 생략 시 기본 30분, 쓰기 1.25배, 12시간은 2.5배. 읽기·쓰기 수를 일반 입력에서 빼므로 같은 토큰을 중복 과금하지 않는다. | 네 실제 요청의 캐시 적중·쓰기 수량과 해당 계정의 조건 적용 |
| [Token counting](https://developers.openai.com/api/docs/guides/token-counting) · Responses input_tokens.count 및 max_output_tokens | 모델·공통 입력을 동일하게 구성한다. 출력 한도는 생성에만 적용하고 비가시 추론 토큰도 포함한다. 무료 count는 기존 [별도 검토 근거](https://help.openai.com/en/articles/4936856-understanding-and-counting-tokens)의 고정 지문을 유지한다. | count와 청구 입력의 일치 또는 총요금 상한 |
| [API Reference](https://developers.openai.com/api/reference/) · Authentication, Debugging requests | 조직과 프로젝트 지정 헤더, 요청 ID를 통한 추적. 고정 Responses 텍스트와 input_tokens 경로만 사용한다. | 거부·실패·취소·중단·시간초과의 일괄 무료 처리 또는 동일 요율 보장 |
| [Projects](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform) · Project limits, Set a monthly hard limit on an API key, View usage and billing | 월 예산 알림과 Enforce a hard limit의 차이, 선택 가능한 키 한도, 설정 권한과 집행 지연 가능성 | 본인 설정·잔여액·실제 키 귀속·즉시 강제 차단 |

### 단가와 민감도

단위는 토큰당 nUSD다. 단기와 장기 각 열은 일반 입력 / 읽기 / 출력 / 30분 쓰기 / 12시간 쓰기 순이다. 각 예약과 한도는 USD다.

| 모델 | Short | Long | G 예약 | 모델 후보 |
|---|---|---|---:|---:|
| gpt-6-luna | 100 / 10 / 500 / 125 / 250 | 200 / 20 / 750 / 250 / 500 | 0.002560 | 0.005 |
| gpt-6.1-terra | 1000 / 50 / 5000 / 1250 / 2500 | 2000 / 100 / 7500 / 2500 / 5000 | 0.025600 | 0.045 |
| gpt-6.2-sol | 2000 / 100 / 10000 / 2500 / 5000 | 4000 / 200 / 15000 / 5000 / 10000 | 0.051200 | 0.090 |
| gpt-6.3-astra | 8000 / 400 / 40000 / 10000 / 20000 | 16000 / 800 / 60000 / 20000 / 40000 | 0.204800 | 0.360 |

입력은 일반·읽기·30분 쓰기·12시간 쓰기 네 그룹으로 한 번씩 계산하고 출력 비용을 더한다. 아래 추정에는 할인과 추가 요금을 계상하지 않았다. 캠페인은 모델별 생성 13회를 가정한 비교용 외삽이다. 실패 비용이 0이라는 결론은 도출하지 않는다.

| 경우 | 입력 가정, 출력 1024 | S2 USD | 캠페인 USD |
|---|---|---:|---:|
| C | S1 참고값 349/349/408/349, 일반 | 0.0608239 | 0.7907107 |
| F | 8192, 일반 | 0.1477632 | 1.9209216 |
| G | 8192, 전부 12시간 쓰기 | 0.2841600 | 3.6940800 |
| I | 8192, 전부 30분 쓰기 | 0.1704960 | 2.2164480 |
| J | 1050000/1050000/922000/922000, 장기 30분 쓰기 | 26.022748 | 338.295724 |

고정 행렬은 위 순서로 모델별 새 count 한 번 직후 생성 한 번이다. 모델 ID, 두 본문 바이트와 공통 필드, default 등급, medium, 도구 없음, tool_choice=none, store=false, 스트리밍 없음, 잘라내기 비활성, 출력 1024를 검증한다. 캐시 옵션을 주입하지 않는다. S1 참고값은 새 count를 대신할 수 없다. 8192 초과 count는 생성 전에 거절한다. 이 입력 구간에서는 F/I/G 중 G가 가장 크므로 실제로는 30분 기본 요청에도 G로 예약한다. 12시간 적용이 관측되면 정책 이탈로 중단한다. J는 입력 제한 밖의 스트레스 사례이며 해당 비용이면 승인할 수 없다. count가 실제 청구 입력 전체를 제한한다는 보장이 없으므로 G도 공급자 상한이 아니다.

후보 한도는 캠페인 5.00, S2와 일일 각각 0.50, 요청 0.2048 USD다. 개별 요율, 적용 지역, 플랜, 도구, 한도 중 하나라도 다르면 중단한다. 실제 정산은 관측 usage 기반 계산액으로 제한되며 외부 확정 청구는 NOT_VERIFIED다.

## 진입점과 차단 지점

기존 STRICT는 §7.2와 generation_ceiling의 BOUND_UNVERIFIED를 유지한다. 독립 account.inspect에는 등록된 출처 쌍이 없다. B2 personal.assess는 개인 관측 11개가 일치해도 REVIEWED_TERMS가 비면 price_eligible과 eligible이 거짓이다. Desk.conditions는 PRICE_SCOPE_UNVERIFIED로 멈춘다. 등록부 둘 다 비운다.

새 S2Residual 전용 경로에서 residual.assess는 B2의 관측·요율·기간을 재판독한다. 검토 가능한 부재만 별도로 분류한다. 출처·대상·시점·범위 오류, 중복 자료나 명시적 반증은 예외 대상에서 제외한다. 확인되지 않은 cache, failure, extras는 각각 UNKNOWN으로, provider_bound는 UNVERIFIED로 유지한다. price_eligible은 검증 근거의 충족 여부다. reviewable은 저장된 자료로 결정을 시작할 자격이다. price_policy_permitted는 개별 선택과 계정·가격 검토를 마친 경우에만 참이다. eligible은 이 경로의 근거 처리 결과이며 단독으로 전송 권한이 되지 않는다.

실전에서는 우선 Windows 설치 검증과 독립 실행 영수증, 오프라인 인수 이력이 필요하다. 이후 Desk.issue의 첫 Desk._required는 출시 검토가 없으면 OFFLINE_RELEASE, 관측이 없으면 ACCOUNT_UNVERIFIED로 막힌다. 현재 11개 필드의 사실 여부는 모른다. 이 사실들을 실제 확인할 수 있고 반증이 없을 때에만 별도 사용자 절차로 다음 단계에 도달할 수 있다. 새 공급자 등록이나 추가 코드가 필수인 항목은 발견되지 않았다. Windows에서 실전 도달을 검증한 것은 아니다.

### Windows PowerShell 5.1 오프라인 인수 전용

B2 사용자 보고는 PERSISTENCE_PASS, OFFLINE_FUNCTIONAL_PASS, 384/384, s2-8aebca55a441ed1ba3bb6014.json이다. Cloud가 Windows 영수증을 보증하지 않는다. B2 커밋 `08285bf535c7a7b49deb7afcffdae7744b9d9920`과 tree `482467d3b549293ca52212165fbf6a43ededc8be`를 기준으로 한다. 기존 B3-A부터 B4-B2까지의 소스·전용 설치·wheel·영수증을 그대로 둔다. B2의 이전 이력 봉인, 양쪽 영수증, 보고서 이름의 내용 지문, 비활성 실전 원장, 합성 원장과 경계 봉인을 읽기 전용으로 대조한다. 이전 승인을 가져오지 않는다.

별도 게시 후 검토된 새 SHA를 사용한다. Windows 11, 로컬 전용 경로, Python 3.12.8 이상 3.12 계열이 필요하다. 새 브랜치 전체 이력을 LOCALAPPDATA 아래 AI-Chem-B4-B3-src에 준비한다. 런타임은 AI-Chem-B4-B3에만 만든다. 두 창 모두 새 SHA를 독립 입력한다. 실행 위치는 새 소스다.

1. 첫 창에서 `& .\scripts\windows\Invoke-B4B3Offline.ps1 -Part 1 -ExpectedCommit $head`를 실행한다. 계약·이력과 설치를 확인하고 384개 평가, 도구 432회, 가상 816회, 누락·중복 0, SmokeDryRun 56/52, S2 및 기존·신규 메모리 경계를 검사하고 첫 영수증을 만든다. 종료 코드 0과 창 닫기 안내를 확인한다.
2. 첫 창을 닫고 새 PowerShell 프로세스에서 같은 소스로 이동해 `& .\scripts\windows\Invoke-B4B3Offline.ps1 -Part 2 -ExpectedCommit $head`를 실행한다. INDEPENDENT_RUN이면 창을 닫고 새 창에서 Part 2만 실행한다. 다른 오류에는 모든 기록을 보존하고 중단한다.
3. Part 2는 독립 실행, 정산, 감사, 미승인 상태, S2AccountCheck와 S2ResidualCheck, 새 보고서와 이력 재대조를 확인한다. 기대 결과는 `PERSISTENCE_PASS OFFLINE_FUNCTIONAL_PASS`와 `Offline acceptance complete. Memory HTTP only. Live dispatch HOLD.`다. 별도 보고서의 s2.residual.review에서 unknown, conflicts, missing_fields, handled, pending_choices, missing_decisions, blocking_reasons, code_blockers를 구별한다. 최상위 strict_blockers는 개인 경로의 결정을 대신하지 않는다.

### 향후 사용자 전용 절차와 제한

다음은 오프라인 인수에 포함되지 않는다. 이번 작업에는 계정 확인, 위험 수용, 유료 실행 권한이 없다. 실제 계정 ID·키·청구 자료는 채팅이나 저장소에 올리지 않는다. 별도 검토된 고정 릴리스에서만 Invoke-AIChem.ps1의 명시적 Action과 ExpectedCommit을 사용한다.

| 화면 | 필드와 판정 |
|---|---|
| 조직 설정, 프로젝트 설정, API Keys | organization, project, key_label. 원문 ID와 고유 표시명은 로컬에서만 입력하고 지문으로 대조한다. 비밀키 입력 금지 |
| 프로젝트 멤버, 키, Usage, 본인 기록 | project_scope는 EXCLUSIVE_PROJECT_KEY. Default·공유·다른 사용자·확인 불가능한 이력은 차단한다. history는 UNUSED_NEW_PROJECT 또는 ONLY_RECONCILED_FREE_S1만 허용한다. 전용성이 없으면 별도 신규 전용 프로젝트가 필요하다 |
| 모델 설정과 키 권한 | access는 위 모델 넷과 count 및 생성 POST가 모두 허용된 경우 ALL_FOUR_AND_BOTH |
| 프로젝트 지역, 계약, 요금표 | region은 GLOBAL, plan은 STANDARD_PUBLIC. 실제 단가가 다르거나 지역·플랜·가산 조건을 확인할 수 없으면 중단한다 |
| 조직 Limits, 프로젝트 Limits, API Keys와 해당 기간 Usage | organization_limit, project_limit, key_limit 각각 KST 시작·종료와 USD 잔여액을 대조한다. 예시 형식은 ENFORCED YYYYMMDDhhmm YYYYMMDDhhmm USD다. 프로젝트는 강제 한도 필수다. 조직·키만 확인된 NO_LIMIT 또는 기간·잔여액을 갖춘 ALERT도 가능하다. 설정한 한도는 각각 잔여 0.50 이상이어야 한다. 월 한도 집행이 늦을 수 있다 |

- offline의 S2ResidualCheck는 저장 상태를 읽는다. S2ResidualPreview는 무저장으로 대상 지문과 미확인 목록을 표시한다. 모름은 ?, 취소는 !다. S2ResidualRecord는 다시 대화하고 별도 확인 후 관측만 누적한다. 관측은 최대 1시간, 한도 기간 종료가 더 이르면 그때까지다. S2ResidualWithdraw는 철회를 누적한다.
- 전용 live 명령 S2ResidualReleaseReview에서 별도 검토한 커밋·tree를 확인한다. S2ResidualIssue에서 ① 개정안 발효 ② 상한과 미확인 항목별 수용 ③ 계정·단가 검토 ④ 예산·세부 한도 ⑤ 일회 승인을 각각 결정한다. ②는 각 항목에 해당하는 별도 문구만 받는다. 기본 동의·일괄 동의는 없다. 미동의 또는 서명 대상 변경 시 중단한다. 동의 기록은 로컬 해시 연결이며 공급자의 전자서명이 아니다.
- 별도 S2ResidualRun에서 공통 일회 파일을 먼저 선점하고 대상 세 항목을 다시 입력한 뒤 ⑥ 전송 직전 확인을 받는다. 이때만 비표시 키 콘솔에 도달할 수 있다. 유효시간은 발급 절차 시작부터 최대 900초, 관측·근거·한도 만료가 우선이고 전송 전 잔여 31초가 필요하다. 표시명과 세션 내 키 동일성은 실제 공급자 측 귀속을 입증하지 않는다.
- issue → read → verify_local → run → confirm 및 authorize → permit → send에서 릴리스·tree·정책·행렬·가격·설치·SID·영수증·원장·계정·표시명·기간·한도·선택 항목을 재검증한다. 실전 실행권은 공통 선점 파일로 한 번만 소모한다. 동시 생성 미정산 1건, 최대 HTTP 8건, 자동 재시도 0건이다. 외부 설정 변경이나 다른 사용을 로컬 코드가 자동 감지하지 못하므로 즉시 중단하고 S2Revoke로 철회한다.
- SQLite 쓰기 트랜잭션에서 누적 노출과 모든 한도를 대조하고 정수 nUSD를 예약한다. SENDING 이후 미확정이면 노출을 보존한다. 재시작 시 offline S2Reconcile로 원장을 재판독하고 ExportS2Report로 대조한다. usage 불명·손상·시간초과·정산 장애 시 자동 해제하지 않는다. 초과 관측액 전액을 보존한다. 중단·철회 후 재발급이나 재전송을 하지 않으며 이미 보낸 요청은 별도 청구 대조가 필요하다. 같은 사용자 권한으로 전체 설치를 되돌리거나 위조하는 공격에 대한 보장은 없다.

## 검증 범위

공급자 조건이 빈 상태의 새 경계 세 개는 운영 Desk, 승인 재판독, 전송 프로토콜, 예약 및 정산 코드를 사용한다. 콘솔·시계와 네트워크 상대는 격리한다. 기존 B2 가정 근거를 복사하지 않는다. 정상 4+4는 284160000 nUSD 예약, 29836800 정산, 미확정 0이다. Terra 25600000 대비 30640000이면 초과 5040000을 보존하고 네 번째 요청에서 멈춘다. usage 누락 시 2560000을 유지한다. 출력의 실제 요청 수는 0이다.

Linux 기준 pytest 8.3.5, umask 077, 환경별 독립 임시 디렉터리, 바이트코드 및 pytest 캐시 비활성으로 검증한다. 기존 Python 3.9 EI 1986개와 Python 3.12 Agent 912개의 매개변수별 ID를 유지하고 신규 81개를 양쪽에 추가했다. Agent는 EI의 부분집합이다. 기존 범위 밖 1605개와 제출 CLI의 test_preview_inputs_still_fail_production_validation 두 매개변수는 제외한다. 커밋 기준 최종 결과는 두 단일 실행의 JUnit으로 별도 보고한다.
