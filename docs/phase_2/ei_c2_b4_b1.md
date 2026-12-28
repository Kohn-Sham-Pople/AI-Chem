# EI-C2-B4-B1 · S2 G4 운영 경로의 오프라인 인수

**범위는 운영 코드를 격리해 시험하는 단계까지다.** B4-A의 부속 계약은 PROPOSED, 기본은 STRICT, 현재 예산은 0이다. 계정과 가격 적용 여부는 UNKNOWN, 공급자 상한은 UNVERIFIED, 실제 전송은 차단, 계산 제출은 HOLD다. Windows 운영 승인, 위험 수용, 실계정 확인 및 유료 실행 기록을 만들지 않았다. [후속 검토 절차](ei_c2_b4_b1_review.md)는 이번 인수 명령과 분리했다.

## 계승과 무결성

부모는 [B4-A](ei_c2_b4_a.md) 2511e7e0192e7531d2d88a5f1fcc96932ca9f85c, 그 부모는 [B3-C.1](ei_c2_b3_c_1.md) 45a7bde09ed963610c913ec351476ebc013f8eab이다. B4-A 트리는 adb7bf261a6386f588fb6b7cdc3e6f4b5ba657f0이다. 소스는 Git의 실제 단일 부모, clean 상태, 지정 SHA를 확인한다. 후보 자신의 SHA를 소스에 넣지 않는다.

| 보호 대상 | SHA-256 |
|---|---|
| 원본 계약 JSON | `3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635` |
| [부속안 JSON](ei_c2_b4_a_policy.json) | `86505705dc1bb02ff2b0ef29a444a62247de87018de34c7e171e77a265917040` |
| [부속안 Markdown](ei_c2_b4_a_policy.md) | `efcc946e788871f1dc61fd09eaa115de62225653d0aa2a98e793a8dd4ee9cebe` |
| S1 | `1cecb60b5750206436d936ea8f7aaeb2be35fb51226ccc118b4aa1f1cc8cdbb4` |
| S2 | `266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e` |

계약 Git blob은 94fcd17b451f96b9dec17a6148bd6e4be548bf52이다. 세 파일은 .gitattributes의 LF를 유지한다. risk.policy는 Markdown 내부의 JSON 전체와 실제 파일을 대조한다. Python 코드 지문은 기존 방식으로 줄바꿈을 통일하여 계산한다. 기존 설치의 버전과 코드 지문은 그대로 사용한다.

사용자가 확인한 이전 환경은 Windows 11 Education 26300, PowerShell 5.1, Python 3.12.8, SQLite 3.45.3이다. B4-A의 두 창 인수, 384/384, 도구 432, 가상 요청 816, S2 4+4와 Terra 중단 결과를 계승한다. 과거 S1 349/349/408/349는 참고값이다. Cloud가 실제 Windows 원장 또는 해당 영수증을 열어 확인한 적은 없다.

## 코드 경로와 시험 경계

| 지점 | 기존 경로 | B4-B1 및 격리 시험 |
|---|---|---|
| 정책 | risk.assessment의 미발효 예시 | s2_actions.commands → operational_actions.managed → Desk.status가 현재 설치, 자료와 결정을 판독한다. 기존 예시는 risk.scope=B4_A_FIXTURES_ONLY로 구별한다. |
| 계정 | risk.Account.verify의 INDEPENDENT_FIXTURE | account.inspect가 필드와 독립 출처를 검증한다. 시험에서는 IsolatedIO가 별도의 ISOLATED 자료와 출처를 제공한다. WINDOWS 출처 목록은 비어 있다. |
| 승인 | risk.Session의 메모리 결정 | Desk.review_release → issue → read → run → confirm 및 verify_local, 실제 ACL 또는 POSIX 비공개 파일 검사, 배타 생성, 해시 연쇄, 원장·설치 검증을 사용한다. |
| 실행 | S2Grant의 STRICT 또는 RiskFixture와 Replica | ManagedGrant → s2.execute → Stage → Question → Journal.record → S2Channel.authorize/permit/send → IsolatedHTTP._exchange → transport._worker/_post → Stage.generation → RESULT → Question.accept → grade → s2.review |
| 외부 경계 | Windows SID, 두 실제 프로세스 영수증, 로컬 증거, 대화형 입력, 전용 TLS 자식 | 격리 전용 SID·시각·두 시험 실행 식별자, 테스트 계정 공급자, 콘솔과 메모리 연결을 사용한다. persistence.continuity와 SQLite는 실제 구현이다. 사설 pipe 프로세스 및 HTTPS 대신 MemoryPipe와 Connection이 동일한 worker 프레임과 POST를 받는다. TLS 협상, OS 콘솔 및 Windows ACL 실측은 별도다. |
| 응답 | 기존 Replica는 B4-A 회귀 전용 | Fixture로 G4 HTTP 응답 본문만 구성한다. count와 생성 본문, 경로, Authorization 구성, 응답 크기, 정산·평가는 운영 코드가 처리한다. 승인·검증 결과를 주입하지 않는다. |

`S2BoundaryCheck`는 별도 application_id와 INIT을 가진 boundary-check, boundary-over에만 기록한다. 외부 통신, 하위 프로세스 및 명령 실행 시 Python audit hook이 중단한다. 시험에서도 DNS, socket, HTTPSConnection, 실제 콘솔과 pipe, Replica.send에 독립 금지 검사를 둔다. 완료 후 두 원장의 감사 tip과 결과를 각각 봉인한다. 중간에 끊긴 시험을 다시 시작하지 않는다. 이 디렉터리의 시험 결정 및 실행 표식은 운영 state와 호환되지 않는다. 실제 포트는 Windows, 고정 루트와 live 원장, 정확한 LocalIO·Desk·ManagedGrant 조합만 허용한다. CLI에 공급자, 가짜 토큰, DB, 임의 URL 또는 우회 옵션이 없다.

## 판단과 승인

STRICT의 BOUND_UNVERIFIED는 계속 차단이다. 별도의 관리 위험 경로는 오직 요청별 최대 청구 입력량 보장이 미확인인 경우에 검토한다. 실제 모델, 가격 적용, 계정, 실패·기타 과금 중 하나라도 미확인이면 검토를 통과할 수 없다. 관리 위험 판정은 매번 독립적으로 시작한다. STRICT 실패를 이 경로의 호출 사유로 사용하지 않는다. 기존 COUNT_ONLY나 S2Run 승인 파일은 가져오지 않는다.

| 차단 사유 | 발생 함수와 해소 조건 | 확인 주체와 기한 | 부정 시험의 예 |
|---|---|---|---|
| OFFLINE_RELEASE | Desk.conditions, review_release. 독립적으로 검토한 commit과 tree 입력 및 설치·영수증 결합 기록 | 로컬 릴리스 검토자, 동일 설치·코드·이력에만 유효 | review_independent_and_receipt_bound, cross_installation |
| ACCOUNT_UNVERIFIED | account.inspect와 Desk.status. 신뢰 출처, 고정 대상, 잔여액·집행 조건, 결정 3 | 독립 자료 및 운영자, 계정 기한과 결정 기한 중 이른 때 | partial_provenance, monthly_limit |
| PRICE_SCOPE_UNVERIFIED | account.inspect와 Desk.status. 동일 출처 쌍 및 가격·지역·실패·부가요금·캐시 검토, 결정 3 | 계정별 과금 근거 및 운영자, 가격 기한 내 | invalid_scope_even_with_source, evidence_recheck |
| BOUND_UNVERIFIED | smoke_policy.generation_ceiling과 s2.inspect_bounds. STRICT에는 공급자 보장 및 검토된 과금 범위 필요 | 별도 검토된 보장 유효기간, 현재 없음 | defaults_and_untrusted_self_report |
| ADDENDUM_NOT_EFFECTIVE | risk.policy, Desk.read. 정책 ID와 두 원문 해시 확인 후 결정 1 | 운영자, 아래 1회 기간 | all_six_independent_and_irreversible[0] |
| RESIDUAL_RISK_NOT_ACCEPTED | Desk._decide. 이미 전송된 건의 초과 가능성과 집행 지연 수용, 결정 2 | 운영자, 동일 기간 | all_six_independent_and_irreversible[1] |
| NO_VERIFIED_BUDGET | Desk.read, check_managed, History.budget. 모든 후보를 결정 4로 승인하고 매 예약 때 재검사 | 운영자, 동일 기간 및 KST 일일 계산 | budget_exact_nano_and_one_over |
| APPROVAL_REQUIRED | Desk.issue 및 verify_local. S2 단일 캠페인 결정 5와 정확한 범위·지문 | 운영자, 동일 기간 | corrupt_or_foreign, wrong_ledger_no_live_binding |
| FINAL_CONFIRMATION_REQUIRED | Desk.run과 confirm. 마지막 별도 대화형 입력과 소모 표식, 결정 6 | 콘솔 운영자, 실행 직전 1회 | all_six_independent_and_irreversible[5], simultaneous_issue_and_consumption |

기본 기한은 발급 시작에서 최대 900초다. 계정과 가격 중 먼저 만료되는 시각을 넘길 수 없다. 만료 UTC epoch 및 KST를 표시한다. 각 화면에서 별도 거절이 가능하다. 결정을 저장할 때마다 직전 기록의 지문과 UTC 시각을 결합하고 판독 때 원문을 재계산한다. 단조시계, 벽시계, 이전 결정 및 원장 시각으로 역행을 점검한다. 전송 직전 30초 교환과 초 단위 반올림을 위해 31초 미만이면 중단한다. 영구 발급 점유와 최종 확인 전 생성하는 s2-consumed로 중복 발급·실행을 막는다. 거절, 철회, 중단, 만료, 완료 뒤 재개하지 않는다.

`strict_blockers`는 원래 STRICT, `managed.blockers`는 별도 심사, `blockers`는 합집합이다. `managed.implementation`, `release_eligible`, `evidence`, `user_authority`, `actual_result`와 `live`를 구분한다. 과거 결정 수를 재사용 권한으로 해석하지 않는다. INSTALLATION_RECEIPTS는 첫 창에서 남아야 하며 두 번째 영수증 대조 후 해소된다. Windows, venv, 384건, 전체 재생, 두 격리 원장, 이전 원장 또는 감사 검증이 불완전해도 차단한다.

## 요금 근거와 회계

2026-12-28 UTC 공개 문서 확인 결과다. 실제 계정 또는 API를 조회하지 않았다.

| 공식 문서 | 수신 바이트 SHA-256 | 확인 범위 |
|---|---|---|
| [가격](https://developers.openai.com/api/docs/pricing) | `8971453f77d6b98be125f3a2c3d55813c42c1708be682152f29284e4d2037ec2` | Global Standard 텍스트 단가와 캐시 구분 |
| [토큰 계산](https://developers.openai.com/api/docs/guides/token-counting) | `0fec11d8990132e27b9a4a35bd90d3190d01941319a66fa4591b7a3e292f246c` | 전송 전 입력 count, 출력 제한에 reasoning 포함 |
| [API 참조](https://developers.openai.com/api/reference/) | `9545c5d1ed501c2761d2ba6a8c80d6fd3f1df3dc1bac2f106b455cd080b44227` | 인증과 조직·프로젝트 지정 조건 |
| [프로젝트](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform) | `e690f079c6ef02a55d3a00ddbbf6d56e6efd76355825d16645acb4648e5a4f09` | 알림, 집행 지연, 접근 범위. 이전 검토 대비 추출 텍스트의 상대 날짜만 변경 |

가격·토큰·참조 문서 지문은 B3-C.1과 같다. 기존 tariff_evidence의 count 0과 출력·단가 지문을 보존한다. 실제 적용 기한을 이 문서 확인만으로 연장하지 않는다. 과거 USD 91은 현재 잔액에 산입하지 않는다.

| 모델 | 일반 입력 / 캐시 읽기 / 출력 / 쓰기 30분 / 쓰기 12시간 (nUSD/토큰) | 내부 G 예약 USD | 모델 후보 한도 USD |
|---|---|---:|---:|
| gpt-6-luna | 100 / 10 / 500 / 125 / 250 | 0.002560 | 0.005 |
| gpt-6.1-terra | 1000 / 50 / 5000 / 1250 / 2500 | 0.025600 | 0.045 |
| gpt-6.2-sol | 2000 / 100 / 10000 / 2500 / 5000 | 0.051200 | 0.090 |
| gpt-6.3-astra | 8000 / 400 / 40000 / 10000 / 20000 | 0.204800 | 0.360 |

G는 모델마다 8192 × 12시간 쓰기 단가 + 1024 × 출력 단가로 잡은 **추정**이다. 실제 허용은 implicit 30분이다. 12시간 쓰기 관측은 중단 사유다. C/F/G/I/J의 S2 비교값은 USD 0.0608239 / 0.1477632 / 0.2841600 / 0.1704960 / 26.0227480이다. J는 장문 스트레스 가정이다. 전체 G 3.69408 USD도 추정값이다. 과거 계산의 재현과 새로운 가격 적용의 검증은 별도다.

전체 후보 USD 5.00에 S2 0.50이 포함된다. 일일 0.50, 요청당 0.2048, 모두 미승인이다. Astra도 요청당 204800000 nUSD까지만 예약 가능하다. S2 합계 284160000 nUSD, 차액 215840000 nUSD를 재시도에 쓰지 않는다. 모든 모델이 첫 count 전에 들어맞아야 한다. 각 SQLite BEGIN IMMEDIATE 안에서 전체·단계·KST 일일·모델 잔액과 요청 한도를 함께 확인한다. 한도와 같은 금액은 허용하고 1 nUSD 초과는 차단한다. 기존 실측은 대조된 무료 S1만 허용한다. 각 행은 정산액 또는 보류액 한 번만 반영한다. 보류 중에는 예약액과 관측액 중 큰 쪽을 잡고, 과금 불명·초과·미전송 예약을 따로 내보낸다. 전송 직전에는 방금 예약한 행을 제외한 나머지에 그 금액을 다시 한 번 대조한다.

순서는 G4 medium, service_tier=default, 모델당 새 count 1회 → 같은 canonical 및 wire 지문 확인 → 입력 한도 → 예약 → SENDING 영구 기록 → 생성 1회 → 사용량 정산 → 평가다. 단일 미결 생성만 가능하다. HTTPS POST는 api.openai.com의 /v1/responses/input_tokens 및 /v1/responses만 사용한다. 인증서와 호스트 검증, 최대 30초 교환, 응답 1 MiB, 질문 90초, 재시도·redirect·fallback 금지를 유지한다. reasoning은 출력에 이미 포함되어 있다. 실패한 응답도 귀속 가능한 유효 usage가 있으면 비용은 보전한다. 승인 철회 중인 응답 역시 대조하며 다음 요청은 금지한다. 임의 명령, 도구, 모델 변경이나 S3로 넘어가지 않는다. S1은 재전송하지 않는다. 향후 실제 S2 전부를 마친 경우에만 전체 잔여 계획이 48 count/48 generation이다.

성공 사례는 입력 2048, 출력 128 중 reasoning 32로 모델별 268800 / 2688000 / 5376000 / 21504000 nUSD, 총 29836800 nUSD를 정산한다. Terra의 관측 입력 30000 사례는 30640000 nUSD, 예약 초과 5040000 nUSD다. 네 번째 모의 HTTP에서 중지하고 Sol/Astra는 0건이다. 요청 직후 장애, timeout, 사용량 누락 및 RESULT 커밋 전 장애에서는 노출을 자동으로 해제하지 않는다. 일자·설치·승인 변경으로 재개할 수 없다.

## Windows PowerShell 5.1 인수

별도 배포 승인을 받아 동일 커밋이 원격에 존재하게 된 뒤 최종 보고의 두 블록을 사용한다. 기존 B3-A, B3-C, B3-C-1, B4-A의 -src 디렉터리와 런타임은 보존한다. 네 이전 소스와 원장·영수증의 검사를 통과해야 한다. 이전 설치를 복사하거나 업그레이드하지 않는다. 새 소스와 런타임은 각각 LOCALAPPDATA 아래 AI-Chem-B4-B1-src, AI-Chem-B4-B1이다. PowerShell 진입점은 Invoke-B4B1Offline.ps1이다.

1. Part 1은 기존 B3-A wheel로 격리 설치한다. 384건, SmokeDryRun 56/52, S2Rehearsal, S2BoundaryCheck, 차단 확인 및 첫 영수증을 검사한다. 닫기 안내를 확인한 뒤 이 창을 닫는다.
2. 새 창에서 Part 2를 실행한다. 같은 창이면 INDEPENDENT_RUN에서 멈춘다. 이때만 새 창에서 Part 2를 다시 실행한다. SQLite INIT, 감사 tip, 두 영수증, 과거 증거, 운영 승인·전송 0, 정책, 예산 및 차단 사유를 대조한다. 최종 확인 후에만 완료 문구가 나온다.
3. 비민감 요약은 신규 reports/b2/s2-*.json이다. 운영 관측은 live.requests, live.evaluation, live.models와 live.totals에서 확인한다. schema, 근거, 지시, 정답, 거절·불완전, 시간, 토큰, 비용 및 중지 원인을 분리한다. 평가하지 못한 항목은 UNVERIFIED다. 원문, 키, SID 및 개인 경로는 공유하지 않는다. G4 하나로 과학 모델 순위를 확정하지 않는다. 실패 시 원장과 기록을 그대로 보존하고 오류 코드만 공유한다.

## 회귀 범위

기존 적용 목록은 [EI-C2-A](ei_c2_a.md)와 [B4-A](ei_c2_b4_a.md)를 따른다. 명시적 제외는 제출 CLI를 호출하는 test_preview_inputs_still_fail_production_validation의 True/False 두 건이다. EI 외 기존 1605건은 제출 1232, simulation 115, Phase 1 입력·준비·장애 등 258건이다. 신규 시험은 tests/agent_host/test_b4_operations.py에 한정한다.

저장소 루트에서 실행별 사설 임시 디렉터리와 pytest 8.3.5가 준비된 각 인터프리터를 사용한다. JUnit의 classname과 매개변수 포함 name의 다중집합을 비교한다. 두 번째 환경의 통과 수를 첫 번째에 더하지 않는다.

```bash
set -eu
umask 077
export PYTHONPATH="$PWD/agent_host:$PWD/src:$PWD/tests"
export TMPDIR="$(mktemp -d)"
python3.9 -B -m pytest -q --junitxml="$TMPDIR/full.xml" \
  tests/unit/early_integration tests/integration/early_integration \
  tests/unit/monitoring tests/integration/monitoring tests/integration/observation \
  tests/unit/queue tests/integration/queue tests/unit/test_t01.py \
  tests/unit/test_validation_matrix.py::test_schema_and_runtime_identical \
  tests/unit/submission/test_contracts.py::test_json_loader_is_strict \
  tests/unit/submission/test_contracts.py::test_submit_request_schema_rejects_injection \
  tests/integration/submission/test_draft_preview.py \
  --deselect=tests/integration/submission/test_draft_preview.py::test_preview_inputs_still_fail_production_validation \
  tests/agent_host
export TMPDIR="$(mktemp -d)"
python3.12 -B -m pytest -q --junitxml="$TMPDIR/agent.xml" tests/agent_host
```

### Cloud 인수 결과

Linux, umask 077, 비공개 임시 디렉터리에서 실행했다. 전체 수집 3537개 중 위 적용 범위의 결과다.

| 실행 | PASS | 명시적 제외 | 실패·오류·skip | 시간 |
|---|---:|---:|---:|---:|
| Python 3.9.19 / SQLite 3.46.0 | 1930 | 2 | 0 | 521.60초 |
| Python 3.12.14 / SQLite 3.53.1, Agent 부분집합 | 856 | 0 | 0 | 351.56초 |

이전 JUnit 1837건과 Agent 763건이 각각 모두 보존됐다. 두 환경에서 추가된 동일한 93건을 한 번만 계산했다. 두 번째 환경만의 추가 ID는 없다. 신규 시험에서 동시 발급·실행, 900초 경계, 시간 역행, 전송 중 철회, 미확정 노출, 중복 응답, SQLite 커밋 장애, 가격·대상 불일치, HTTP 실패와 정산 분리, 도구 차단, 정상·초과 실행을 검증했다. 계약 3개 파일의 Git 바이트 및 core.autocrlf=true 필터 결과와 두 행렬 지문을 대조했다. Windows 5.1 스크립트 검사는 정적 검사다. B4-B1 Windows 실제 인수는 NOT_RUN이다.
