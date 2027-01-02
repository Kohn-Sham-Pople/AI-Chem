# B3.17 제안 · Sol S4 현재 회계 관측 S2 한 세션

기본 STRICT, 운영 예산 0. 게시·설치·모의 통과는 발효나 지출 승인이 아니다.
소유자가 아래 변경권을 모두 보유하고 상위 금지 또는 전량 약정 의무가 없음을 직접 확인한 경우만 별도 채택할 수 있다.
권한이 불명확하면 Refresh에서 중단한다. 원본 또는 이전 릴리스의 판단을 변경하지 않는다.

|근거|허용, 금지 또는 미규정|이번 설치의 개별 결정|
|---|---|---|
|원설계 AI_Chem_Phase_2_Early_Integration_v1.0.md §3.3 및 389행|운영자가 예산을 고정한다. 실험적 수치는 버전 상승·권한·계약·회귀 재검증 대상이다. 상위 승인과 보호 조건 우선|owner로 개인 프로젝트 변경권과 지출권을 모두 확인한다. 소프트웨어가 소유권을 증명하지 않는다.|
|원설계 §7.2, B3-C 383~389행|별도 합성 프로필만 가능하다. 가격 불명, 최대 비용 미확인, 과금 불명은 기본 중단이다.|가격·활동 확인 필수. exception으로 공급자 최대액 미검증에 대한 내부 전액 예약 예외만 심사한다. 공급자 보장으로 승격하지 않는다.|
|B4-A 범위, B3.8 next_stage, B3.9 추가 평가 금지, B3.14와 B3.15의 s4=false, B3.16 authority=false|기존 권한으로 S4 금지. PARTIAL 및 과거 사고가 남은 채 진입하는 일반 권한 없음|partial 및 incidents로 S2·S3 PARTIAL과 네 미결 전액을 보존한 신규 탐색 한 건만 심의한다. 정산·권한 부활·재시도 금지.|
|ei_c2_b2.md 134행, ei_c2_b3_c.md 151행, smoke_policy.STAGES|독립 S2와 R1이 모두 필요하다. 분리 지출 및 축소 완료 인정은 미규정|split으로 독립 질문 단위만 허용한다. R1과 교차 검증 전 Sol 전체 완료 불가. 전량 약정 의무가 있으면 채택 금지.|
|B3.8 ceilings_nusd, B3.14의 단회 예외, B3.16 s316_gate.commitments|기존 Sol 90000000. 과거 증액은 종료, 약정은 유지|model로 이번 누계 193126000만 제안한다. 차이 103126000. 나머지 한도와 키 설정은 그대로다.|

가격·계정·새 활동·실제 자금과 보관 정책의 독립 확인은 예외 대상이 아니다.
추가 CSV가 없어도 기존 원본 지문과 현재 키별 전체 기록 대조가 필요하다.
미표시는 무제한 또는 잔액 증거가 아니다. 오류·미확인·상충·교체·집계 지연이면 중단한다.
표시 순액이 있으면 해당 월 관측과 일치하고 선예약 전액 이상이어야 한다.
미표시인 경우에만 독립 사용 확인과 미표시 위험 결정을 모두 요구한다.

채택, 잔여 위험 항목, 내부 예산, 일회 발급, 최종 전송은 각각 별도 결정이다.
입력 상한은 모의값을 사용한 중단 조건이다. 각 count를 실제 생성과 결속한다.
출력은 reasoning 포함 1024이며 입력 전체를 12시간 쓰기로 계산한다. 실제 표준 기본 TTL과 상충하면 중단한다.
미확인 비용은 보류한다. 예약 차액으로 후속 실행을 열지 않는다. R1·Astra·순위·S5·HPC에는 효력이 없다.

## 규범값

~~~json
{
  "active": false,
  "amend": [
    "owner",
    "partial",
    "split",
    "model",
    "incidents",
    "exception",
    "adopt"
  ],
  "anchor": "AI-Chem-S4-Sol-S2-317-once-v1",
  "case": "S2",
  "contract": "3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635",
  "decisions": [
    "luna",
    "provider_bound",
    "cache",
    "failure",
    "extras",
    "key_scope",
    "key_delay",
    "organization_limit",
    "project_limit",
    "finality",
    "adjustment",
    "hold_overrun",
    "dual_exposure",
    "not_displayed",
    "estimate_error",
    "external_delay",
    "truncation",
    "account",
    "price",
    "budget",
    "sol",
    "echo",
    "astra",
    "issue"
  ],
  "default": "STRICT",
  "defaults": [
    "output_schema=null",
    "allowed_callers=[direct]",
    "defer_loading=false"
  ],
  "external_bill": "NOT_VERIFIED",
  "grant_seconds": 900,
  "inputs": [
    2048,
    2560,
    3072
  ],
  "limits": {
    "campaign": 5000000000,
    "daily": 500000000,
    "models": [
      5000000,
      45000000,
      90000000,
      360000000
    ],
    "request": 204800000,
    "stage": 500000000
  },
  "live_dispatch": "HOLD",
  "matrix": "f8d176efc0643ae53e2c7b527d22ed43b894fb76654bc9a16a4ec610f07d772a",
  "model": "gpt-6.2-sol",
  "monthly_key": 500000000,
  "notice": "60b2ece6e7b8f5b7d363fb29b777d923c3df2c8431cc1d08f5bd5a86f626e199",
  "observation_seconds": 3600,
  "operational_budget": 0,
  "output": 1024,
  "paid": 21718000,
  "parent": "fd3a016ce6638ffbd103a8a5797825d040aa6275",
  "pending": 125440000,
  "policy": "879cc1d5ba8ece8a6e270bf4326c156dff742faa0419713aff2c0181049afaa4",
  "price": "standard-ref-2026-12-27",
  "proposed_model": 193126000,
  "provider_bound": "UNVERIFIED",
  "r1": false,
  "ranking": "HOLD",
  "rate": "b0d026611115c47c19059ed958d2318cf718300a0812e2641daa738491482e39",
  "released": 0,
  "request_seconds": 30,
  "reservations": [
    20480000,
    23040000,
    25600000
  ],
  "reserve": 69120000,
  "retry": false,
  "session_seconds": 90,
  "stage": "S4",
  "status": "PROPOSED",
  "text": "c257ab6f85cd1484cb6b442e2171a7530b1da51dfd14dd3474efaaa88a92b51f",
  "tree": "80e458f2bc882a35a678a9e41dc9f76c106434ee",
  "version": "B3.17"
}
~~~
