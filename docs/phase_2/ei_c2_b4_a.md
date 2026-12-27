# EI-C2-B4-A · S2 G4 비용 위험 검토와 오프라인 인수

**현재 결정은 STRICT 유지, 실제 요청 0건, 운영 예산 0, HOLD다.**
[부속 계약 전문](ei_c2_b4_a_policy.md)과 [규범값 JSON](ei_c2_b4_a_policy.json)은
PROPOSED다. 이미 전송된 요청의 실제 청구가 내부 한도를 초과할 수 있다.
개정안 작성이나 합성 승인 시험은 사용자의 위험 수용 의사를 나타내지 않는다.

## 계승 근거와 적용 경계

기준 커밋은 [B3-C.1](ei_c2_b3_c_1.md) `45a7bde09ed963610c913ec351476ebc013f8eab`이다.
[B3-A](ei_c2_b3_a.md) S1 실측 입력 349/349/408/349는 사용자가 보고한 과거 측정값이다.
Cloud에서는 실제 승인·원장·영수증을 읽거나 재구성하지 않았다.
[B3-C](ei_c2_b3_c.md)의 가격 분석과 C.1의 기존 S2를 계승한다.

사용자 확인 기준 Windows 11 Education 26300, PowerShell 5.1, Python 3.12.8, SQLite 3.45.3에서
C.1의 독립 창 두 개가 PERSISTENCE_PASS, OFFLINE_FUNCTIONAL_PASS를 기록했다. 당시 S2의
4 count, 4 generation, 29,836,800 nUSD, 미확정 0은 합성 정산이다. 새 설치와 승인으로 승계하지 않는다.

| 검토 항목 | 현행 STRICT | 개정 후보 S2_G4_MANAGED_RISK |
|---|---|---|
| 가격·계정·모델·과금 분류·정확한 입력 중 하나라도 불명 | 차단 | 차단 |
| 유일한 공백이 공급자의 요청별 최대 청구 입력량 보장 | BOUND_UNVERIFIED로 보류 | 향후 별도 발효·수용·확인·예산·실행 승인 및 직전 확인이 있어야만 심사 가능 |
| 예약 | 검토된 최대액과 적용 범위 필요 | 내부 G 추정액. 공급자 보장은 계속 UNVERIFIED |
| 미정산·취소·만료·불일치·추가 요금 | 후속 요청 중지 | 후속 요청 중지 |
| 오늘 실행 | 승인·상한·예산·계정 근거 없음 | 미발효. 합성 전용, 운영 검증기 및 채널 진입 차단 |

원 명세 AI_Chem_Phase_2_Early_Integration_v1.0.md의 SHA-256은
`caafb706c03c01c368d1d243525f154a5461d4f2b6f20e41d807c82145f1dbc4`다.
§3.2·3.3의 합성 전용 범위와 사용자 권한, §7.1의 모델·버전·비용 설정, §7.2의 외부 호출 기본 0,
§7.3의 최소 감사와 원문 비공개, §8 이후 평가·현장 인수 분리를 유지한다. 네 모델은 각각 독립된
G4 질문 하나를 처리하므로 한 질문에 HTTP 2회, 도구 호출 0회다. 공급자 API 사용 가능성이나
실제 한국어 성능은 미검증이다. 현행 §7.2의 두 조항은 개정 전까지 예외를 허용하지 않는다.

[원본 JSON](../../src/ai_chem_input/early_integration/AI_Chem_Phase_2_Early_Integration_Contracts_v1.0.json)은
ei_v1 DESIGN_ONLY, 프로젝트 하나·고정 스냅숏, 도구 7개, 성공·오류 로컬 스키마, 합성 예시 및
부정 벡터를 규정한다. 예시로 승인할 수 없으며 가격 예외를 발급하는 필드도 없다.
`contracts.guards()`의 제출·자식·참조 차단과 예약 해제 0을 유지한다. 기존 `generation_ceiling`,
`BillingProof`, `S2Terms`와 전송 직전 재검증은 운영에서 여전히 강제된다. 부속 계약만으로
이 검사를 대체할 수 없다. 추후 상충하는 조건이 발견되면 적용을 보류하고 충돌을 먼저 해결한다.

| 불변 항목 | 검증값 |
|---|---|
| v1.0 SHA-256 | `3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635` |
| Git blob | `94fcd17b451f96b9dec17a6148bd6e4be548bf52` |
| S1 | `1cecb60b5750206436d936ea8f7aaeb2be35fb51226ccc118b4aa1f1cc8cdbb4` |
| S2 | `266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e` |
| 부속 계약 JSON SHA-256 | `86505705dc1bb02ff2b0ef29a444a62247de87018de34c7e171e77a265917040` |
| 개정안 전문 SHA-256 | `efcc946e788871f1dc61fd09eaa115de62225653d0aa2a98e793a8dd4ee9cebe` |

## 모델별 내부 예약과 한도 제안

금액은 USD, 원장은 정수 nUSD다. G는 로컬 입력 8192 전부를 12시간 쓰기 단가로 계산하고
reasoning 포함 출력 1024를 전부 쓴다고 가정한다. 실제 본문에 12시간 옵션을 추가하지 않는다.
검토한 Global Standard 단가, 추가 기능·별도 과금·지역 가산 없음이 전제다.
외부 보존·지역 처리·조직 계약·실패 비용이 불명확하면 추정으로 보완하지 않는다.

| 순서 | 모델 | 내부 G 예약 | 모델 한도 제안 | 합성 usage 정산 nUSD |
|---|---|---:|---:|---:|
| 1 | gpt-6-luna | 0.002560 | 0.005 | 268800 |
| 2 | gpt-6.1-terra | 0.025600 | 0.045 | 2688000 |
| 3 | gpt-6.2-sol | 0.051200 | 0.090 | 5376000 |
| 4 | gpt-6.3-astra | 0.204800 | 0.360 | 21504000 |
| 합계 | 한 모델당 한 쌍 | 0.284160 | 0.500 | 29836800 |

모델 한도는 G의 상대 비중에 따라 0.50을 0.005 단위로 배분한 제안이다. 요청 한도 0.2048은
가장 큰 G 추정액, KST 일일 한도 0.50은 한 단계만 수용하는 제안이다. 총 5.00에 S2의 0.50이
포함된다. 미사용 추정 차액 0.21584는 재시도 권한이 아니다. **승인액은 모두 0**이다.
과거 크레딧은 제외한다. 전체 계획 count 56, 생성 52에서 과거 S1 4/0과 향후 S2 4/4를
차감하면 48/48이다. 합성 실행은 실계획을 차감하지 않는다.

| 기존 계산기 | S2 USD | 의미 |
|---|---:|---|
| C | 0.0608239 | 과거 count 반복 가정 |
| F | 0.1477632 | 전량 일반 입력 |
| G | 0.2841600 | 검토한 쓰기 단가 중 높은 쪽, 전체 52건 3.69408 |
| I | 0.1704960 | 전량 30분 쓰기 |
| J | 26.0227480 | 모델 문맥·최대 입력과 장문 요율 스트레스 사례 |

`generation_review.report → s2.plan → risk.assessment`가 단계·전체·모델 금액을 대조한다.
정산은 기존 Usage로 읽기·일반·쓰기 입력을 분리하고 reasoning은 출력에 한 번만 포함한다.

## 계정 검토 양식과 위험

공개 문서 재대조에서 [가격](https://developers.openai.com/api/docs/pricing)과
[입력 계산](https://developers.openai.com/api/docs/guides/token-counting)은 C.1과 원문 해시가 같다.
[프로젝트 관리](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform)의
수신 HTML 해시는 `66bcaebf8607af9f3fdfae4179a6a889521e4cba4f5a6c34cb01dc82bac5adc2`로 달라졌으나
같은 방식으로 추출한 텍스트는 동일했다. 알림은 전송을 차단하지 않는다. 조직과 프로젝트의
월별 제한은 별개이며 집행 설정 후에도 반영 시차가 있다. 키별 한도는 지원하는 경우만 검토한다.
외부 최소 설정액이나 지연 없는 집행을 가정하지 않는다.

다음은 향후 로컬 전용 양식이다. 초기값은 모두 UNKNOWN이며 Git·채팅에 실계정 정보나 화면을 제출하지 않는다.

| 항목 | 확인 내용 |
|---|---|
| 범위·근거 수준 | 익명 계정 범위 digest, 대상 조직·프로젝트·키 범위 일치, UNKNOWN / USER_CONFIRMED / INDEPENDENTLY_VERIFIED 구별. 증거 출처·digest, 관측·시작·만료 시각 |
| 실제 이용 조건 | 네 모델과 버전 접근권, medium, Standard, 처리 지역·가산·특약, 가격표 버전과 적용 기간, 무료 count, 실패·추가 과금 분류 |
| 조직 / 프로젝트 / 키 각각 | 미지원·알림·강제 설정 여부, 금액·단위, 적용 대상·기간·재설정 시간대, 남은 금액과 확인 시각·출처, 지연과 공유 지출 |
| 로컬 정책 | 원장·설치·SID digest, 기간, 선행 정산과 미확정액, 단계·모델·요청·일일·전체 한도, 철회 여부 |

사용자 확인을 독립 근거로 승격하지 않는다. 합성 예시만 별도 INDEPENDENT_FIXTURE를 사용한다.
조직 알림, 프로젝트 강제 설정, 키 한도 미지원, 지연 위험 명시의 고정 시험 조건이다.
공유 프로젝트 한도를 낮추면 타 작업도 멈출 수 있다. 전용 프로젝트를 선택할 수 있으나 이 릴리스는
어떤 설정도 바꾸지 않는다. 외부 통제는 이미 전송한 요청의 초과 과금을 제거하지 않는다.

## 절차 및 복구

1. S2History는 기존 설치 세 곳의 marker·영수증과 SQLite를 읽기 전용으로 대조한다.
   B3-A의 S1, B3-C의 전체 재생, C.1의 이전 기록 봉인과 합성 S2 및 비어 있는 운영 원장을 검사한다.
   원본 sidecar·불일치가 있으면 보존하고 중단한다.
2. S2Preflight는 strict_blockers와 risk.missing, 사유별 required_evidence를 구분한다.
   기존 ACCOUNT_UNVERIFIED, APPROVAL_REQUIRED, BOUND_UNVERIFIED, NO_VERIFIED_BUDGET과
   신규 미발효·위험 미수용·가격 적용 미검증·최종 확인 부재·오프라인 릴리스 차단을 유지한다.
   B4-A S2Run은 운영 승인 파일과 키를 읽거나 전송하기 전에 거부한다.
3. S2Rehearsal만 독립 원장의 기존 C.1 합성 재생과 두 B4-A 합성 사례를 실행한다.
   `risk.Session.screen → issue → read → consume`은 발효, 위험 수용, 계정·요금, 예산,
   일회 실행, 직전 확인을 각각 처리한다. 응답 없음·취소·누락·불일치는 거부한다.
   합성 응답은 메모리 안에서만 모의한다. 개별 발급 바이트와 scope를 대조하고, 원장에는 결정 digest를 남긴다.
   릴리스·commit·원본 및 개정안·요금·범위·행렬·설치·운영자·원장·실행별 nonce와 기간이 바뀌면 무효다.
   이는 로컬 동작 시험이며 외부 신원 증명이나 사용자 서명이 아니다.
4. 모델마다 같은 G4로 새 count와 생성을 묶는다. `s2.execute`와 `Stage`는 검증된 쌍만 Replica로 보낸다.
   HTTPS POST 후보는 api.openai.com의 /v1/responses/input_tokens와 /v1/responses뿐이다.
   TLS·1 MiB·30초/질문 90초, redirect 차단 및 자동 재시도 0을 유지한다. S1 재전송·도구 실행은 없다.
5. Journal은 BEGIN IMMEDIATE에서 순서·횟수·직전 count·입력·가격을 대조한다. 각 한도에서
   선행 및 현재 정산액 + 미결 예약 + 미확정·사고 노출 + 신규 예약 ≤ 한도를 적용한다.
   요청은 한 범주에만 속한다. RESERVE는 전송 전 의도이며 SENDING은 전송 가능성이 생긴 시점이다.
   승인 직후 네 건 전액을, 이후 각 모델 전송 전에 유효성과 잔액을 재검증한다.
   날짜 경계를 넘은 예약은 보내지 않는다. 신규 설치에 이전 권한이나 잔액을 복사하지 않는다.
6. 중단하려면 합성 세션은 `revoke()`, 실행 중에는 Ctrl+C로 후속 처리를 멈춘다.
   정산 불명은 UNKNOWN_EXPOSURE, 초과는 OVER_LIMIT으로 보존한다. Terra 시험은
   25,600,000 예약 대비 30,640,000 관측, 차액 5,040,000 nUSD다. 총 HTTP는 4회에서 멈춘다.
   이 합성 사고는 정상 예시와 별개 원장에 남는다. 실패한 답안도 귀속 가능한 사용량은 정산한다.
7. 재시작하면 S2Reconcile과 ExportS2Report로 먼저 대조한다. 중단된 CLAIM은 재개하지 않는다.
   원장·영수증 삭제, 날짜 변경, 설치 교체, 새 승인으로 우회하지 않는다. 실제 사고라면 청구 내역과
   문제 요청을 별도 대조할 때까지 차단한다. 로컬 파일 전부를 같은 권한으로 되돌리는 공격이나
   다른 PC에서의 지출을 이 원장만으로 탐지할 수는 없다.

## Windows 11 인수

별도 전달·게시 후 Windows PowerShell 5.1 일반 사용자 창을 사용한다. 이전 설치를 사용하는
프로그램을 종료하고 기존 소스 및 런타임을 보존한다. 신규 위치는 %LOCALAPPDATA% 아래
AI-Chem-B4-A-src와 AI-Chem-B4-A이다. 이전 B3-A tzdata wheel을 해시 확인 후 사용한다.
소스의 HEAD·부모·origin·브랜치·계약·clean 상태를 확인하고 아래 스크립트를 검토된
커밋과 함께 호출한다. 인수 보고서에 SHA를 포함한 두 명령 블록이 있다.

- 첫 창에서 `scripts/windows/Invoke-B4AOffline.ps1 -Part 1 -ExpectedCommit <SHA>`를 사용한다.
  기존 이력 검증, 필요 시 초기 설치, 384 평가, 56/52 SmokeDryRun, S2 합성 정상·초과,
  STRICT 차단 및 첫 영수증을 검사한다. 이전 설치가 있으면 확인 후 재사용한다.
- 첫 창을 완전히 닫고 새 창에서 같은 스크립트의 `-Part 2`를 실행한다.
  INDEPENDENT_RUN이면 새 창에서 Part 2만 다시 실행한다. 실패를 초기화로 해결하지 않는다.
  두 영수증, 설치, 네 종류의 감사 tip과 이전 이력, 합성 정산액을 대조한다.
  최종 PERSISTENCE_PASS와 OFFLINE_FUNCTIONAL_PASS를 확인한다. 결과 JSON은 신규 설치
  `reports/b2/s2-<digest 앞 24자>.json`에 보관한다. 원문, 승인 바이트, 식별자, 키를 내보내지 않는다.

### 이후 사용자 결정 항목

STRICT를 유지할지, 위 두 문구의 예외를 별도 발효하고 지연·초과 위험을 수용할지,
어떤 계정 범위와 유효한 단가·외부 한도 근거를 사용할지, 다섯 한도를 얼마로 설정할지,
특정 릴리스의 1회 캠페인을 허용할지 각각 판단해야 한다. 직전 확인은 따로 남는다.
현재는 어떤 결정도 실행하지 않으며 B4-B, 후속 단계, HPC와 계산 제출을 열지 않는다.

## 변경 파일과 검증 위치

| 파일 | 역할 |
|---|---|
| .gitattributes | 두 정책 파일의 LF 고정 |
| docs/phase_2/ei_c2_b4_a_policy.md | §7.2 원문 대조 및 개정 문구 |
| docs/phase_2/ei_c2_b4_a_policy.json | 미발효 정책과 수치·종료 조건 |
| docs/phase_2/ei_c2_b4_a.md | 본 판단표, 계정 양식, 인수와 복구 |
| agent_host/ai_chem_agent/risk.py | 정책 대조, 계정·비용 검토, 합성 승인 발급·판독·철회, 정상·초과 사례 |
| smoke_policy.py | 릴리스 버전, 합성 전용 타입과 G 예약 기준 |
| smoke_wire.py | count 결합 후 예약 기준 적용 |
| smoke_store.py | 전용 SQLite 식별자, 선행 지출과 한도 재검증 |
| smoke_report.py | 선행 정산 포함 잔액 |
| s2.py | 전용 세션 검증과 단일 소모 |
| smoke.py | 모델별 실행과 전송 직전 세션 검사 |
| readiness.py | 전용 원장 이외 부작용 차단 |
| persistence.py | 신규 영속 위치 허용 |
| scripts/windows/agent.py | 기준 SHA와 Windows 설치 경로 전환 |
| Invoke-AIChem.ps1 | 새 전용 루트 진입 |
| smoke_actions.py | 설치 marker에 신규 원장 결합, 운영 승인 판독 제외 |
| s2_actions.py | 세 이전 설치 대조, 차단 근거와 JSON 내보내기 |
| Invoke-B4AOffline.ps1 | 두 창 검증과 최종 확인 |
| tests/agent_host/test_b4_risk.py | 승인·비용·장애·전송 차단·Windows 경로 회귀 |

신규 패키지나 외부 서비스 의존성은 없다. [기존 적용 회귀 명령](ei_c2_a.md)과 동일한 범위다.
전체 수집 3,444건에서 제외한 1,605건은 기존 EI 범위 외 제출 1,232건, simulation 115건,
Phase 1 입력·준비·장애 등 258건이다. 별도로
`test_preview_inputs_still_fail_production_validation[True/False]`는 submit CLI를 호출하여
기존 두 매개변수 제외를 유지한다. 테스트 ID 비교는 classname과 매개변수를 포함한 name 쌍으로 한다.

### Cloud 회귀 결과

Linux, pytest 8.3.5, umask 077, 실행별 비공개 임시 디렉터리에서 확인했다.

| 환경 | 통과 | 제외 | 시간 |
|---|---:|---:|---:|
| Python 3.9.19 / SQLite 3.46.0, EI 적용 범위 | 1837 | 2 | 360.87초 |
| Python 3.12.14 / SQLite 3.53.1, Agent | 763 | 0 | 244.37초 |

기존 JUnit 1759건 누락 0, 신규 78건, 실패·오류·skip 0이다. Agent 763건은 적용 범위의 부분집합이다.
합성 정상 4/4와 Terra 초과 2/2, 시간 초과·손상 시 노출 보전, 동시 사용 차단,
원장 재개 금지, 미승인 차단, 내보내기와 재대조를 확인했다. core.autocrlf=true 체크아웃에서
계약·부속 계약 두 파일의 바이트를 대조했다. B4-A Windows 실제 인수와 실계정 검증은 NOT_RUN이다.
