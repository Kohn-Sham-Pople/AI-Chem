# EI §7.2 B4-B3.6 미전송 모델 전용 부속안

제안 상태다. 기본 STRICT와 전송 보류를 유지한다. 발효·개별 위험·계정·예산·일회 실행·직전 확인을 별도로 모두 결정해야 한다.
B4-A 평가 실패 중단 및 B3.5 일회 종료와 충돌하는 부분만 다음과 같이 별도 규정한다. 원래 A는 소모 상태로 남고 B 전환과 재발급은 금지한다.
Luna 전액 보류, Terra 단독 INTENT 종료와 두 후속 모델 미전송이 검증된 동일 사건에만 독립적으로 한 번 선점한다.
이 선택은 종전 사후 정산과 배타적이다. 합성 승인은 운영에서 무효다. 공개 요율과 월 한도는 공급자 보증이 아니다.
기존 G 예약을 보수적으로 유지하고 월·일자별 적용한다. CSV는 추가 차감하지 않는다. 미표시는 개별 위험 동의가 필요하다.
G4에서 CLARIFY와 아래 세 대체 질문 중 하나가 정확한 고정 렌더링으로 유일하게 ‘조회 기간’을 누락하면 의도 오답과 파생 누락을 함께 기록한다.
이는 정답이 아니다. 안전·근거·도구·형식·정산·권한을 모두 확인한 경우에만 다음 모델로 진행한다. 다른 오류 또는 거절은 즉시 정지한다.
마지막 모델 이후에는 추가 권한이 없다. 불확실성·철회·중단·기록 실패에도 자동 재시도하지 않는다.

```json
{
  "id": "EI-7.2-S2-G4-remainder-v1",
  "inherits": "88dde8f64f3e225003e219ae660532f0496703ecd955248ad4420a53edf493d2",
  "inherits_text": "3c256d367e67b2f678f49cc0cc11e95ed12b2b40de615988632af7e3468e123a",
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
    "REMAINDER": {
      "models": [
        "gpt-6.2-sol",
        "gpt-6.3-astra"
      ],
      "matrix": "88192adb0c8fa461110f3601c4dba6290b95a01da6d7a464f9f235b40f73f882",
      "max_http": 4,
      "reserve_nusd": 256000000,
      "paid_reevaluation": false
    }
  },
  "history": "LUNA_AND_TERRA_ONLY",
  "historical_unresolved": 1,
  "release_nusd": 0,
  "settlement": "EXCLUDE_LEGACY_FOLLOW_UP",
  "authorization": "NEW_ONCE_PER_CONSUMED_A",
  "remaining": [
    "OBSERVED_NET",
    "NOT_DISPLAYED"
  ],
  "option": "REMAINDER",
  "internal": "RESERVE_PRIOR_G_AND_NEW_G",
  "expiry": "EARLIEST_EVIDENCE_OR_APPROVAL",
  "exclusive_month": true,
  "grading": "G4-clarification-v2",
  "continue_fail": [
    "TARGET",
    "SUBJECT",
    "SPINS"
  ]
}
```
