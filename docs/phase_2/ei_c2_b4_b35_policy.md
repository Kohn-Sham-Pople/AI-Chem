# §7.2 S2 G4 전용 키 여력 예외안

STRICT 기본, 미발효. B3.4 자체는 격리 전용이다. 별도 B3.5 설치에서 같은 사건의 A 한 번만 허용하는 제안이다.
과거 Luna 미정산액 전체를 유지한다. 월 강제 한도와 동일 키의 월 전체 단독 사용을 현재 확인해야 한다.
현재 순가용액이 보이면 실측값과 같은 달 보류를 뺀 설정액 중 작은 값을 적용한다. 다른 소비나 불일치는 중단한다.
항목 자체가 미제공일 때만 순가용액 확인을 대체한다. 미표시, 추정 오차, 외부 집행 지연을 각각 수용해야 하며
다른 조건과 한도는 유지한다. 내부 여력은 실제 잔액이나 공급자 보장이 아니다. 선점 이후 취소해도 B는 열리지 않는다.
일회 발효, 개별 위험, 계정·가격, 예산, A 승인과 별도 전송 확인이 모두 필요하다. 관련 증빙과 승인 중 가장 빠른
만료, 철회, 실패 또는 종료로 권한이 끝난다. 과거 비용 확정은 독립 근거와 별도 수동 결정만 허용한다.

```json
{
  "id": "EI-7.2-S2-G4-carry-capacity-v1",
  "inherits": "aeb473a6aef8a37967cfd6dfb52ca453f40db4b79132950f6bb52343ef960efe",
  "inherits_text": "2adbc595e2b340dffe1818d49079c68a3fb328a96a780e6b6ccd46754f62bf61",
  "status": "PROPOSED",
  "active": false,
  "default": "STRICT",
  "provider_bound": "UNVERIFIED",
  "campaigns": 1,
  "case": "G4",
  "stage": "S2",
  "matrix": "266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e",
  "configured_nusd": 500000000,
  "approval_seconds": 900,
  "minimum_send_seconds": 31,
  "candidate_nusd": {
    "campaign": 5000000000,
    "stage": 500000000,
    "daily": 500000000,
    "request": 204800000,
    "models": [
      5000000,
      45000000,
      90000000,
      360000000
    ]
  },
  "risk_order": [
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
    "external_delay"
  ],
  "decisions": 6,
  "concurrent_unsettled": 1,
  "automatic_retry": false,
  "options": {
    "A": {
      "matrix": "db1d888608384a2f89f07b72bdb45e653da6225d86fd3adb42ca1d309ffa30b9",
      "models": [
        "gpt-6.1-terra",
        "gpt-6.2-sol",
        "gpt-6.3-astra"
      ],
      "max_http": 6,
      "reserve_nusd": 281600000,
      "paid_reevaluation": false
    }
  },
  "history": "FULL_LUNA_CAPACITY",
  "historical_unresolved": 1,
  "release_nusd": 0,
  "settlement": "SEPARATE_MANUAL_ONLY",
  "authorization": "SEPARATE_ONCE_PER_INCIDENT",
  "remaining": [
    "OBSERVED_NET",
    "NOT_DISPLAYED"
  ],
  "option": "A",
  "internal": "MONTHLY_CAP_MINUS_SAME_MONTH_HOLD",
  "expiry": "EARLIEST_EVIDENCE_OR_APPROVAL",
  "exclusive_month": true
}
```
