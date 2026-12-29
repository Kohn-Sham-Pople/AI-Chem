# §7.2 부속안 B4-B3.4 · Luna 전액 보류 심사

제안 상태이며 발효되지 않았다. 기본 STRICT 및 공급자 상한 검증은 유지한다.
개인용 S2/G4의 소모된 B3.1 단일 사건에 한정하며 운영 승인 및 전송은 닫혀 있다.

- B4-A의 선행 미확정 중단과 동시 미정산 1건 조항에 대한 유일한 예외다.
  응답까지 끝난 Luna 한 건을 별도 전액 보류한다. 신규 동시 미정산은 여전히 최대 한 건이다.
  신규 미확정·초과·조정·변경 시 즉시 중단하고 양쪽을 합산한다. 연쇄 이월과 S3 적용은 금지한다.
- B2·B3·B3.1의 미사용 요건과 B3.3의 선행 수동 정산 요건 대신 이 경로에서만
  사건 및 이전 소모 검증, CSV 정밀 일치, 공개 ID 전체 연결, 보관·배타적 사용과
  해당 UTC 일자를 포함하는 조직 전체 및 키·프로젝트·모델별 유일한 활동에 대한
  명시적 관측을 요구한다. 불명·충돌은 보류한다. 관측은 독립 증빙이나 최종성이 아니다.
- B3.3의 순가용액 의미와 수동 정산 후보 기준은 유지한다. 월 한도와 독립 관측 순가용액,
  내부 심사용 추정 여력을 분리한다. 추정만으로 실행할 수 없다. 동일 월 여력은 관측 순액과
  설정액에서 과거 보류액을 뺀 금액 중 작은 값이다. 관측 비용을 중복 차감하지 않는다.
- 과거 예약은 전체·S2·Luna 및 같은 KST 일에 한 번씩 차감한다. B는 Luna 한도 초과로
  금지한다. A의 배타적 선점 이후에는 사후 정산으로도 B나 재전송이 열리지 않는다.
  사후 정산은 별도 최종 근거와 결정으로 과거 보류 한 건만 대체한다. 신규 원장은 보존한다.
- 기존 6개 결정, 위험별 별도 선택, 권한·가격·시간·키 검증을 상속한다. 선점은 승인과 별개다.
  한 번의 선택·소모, 철회, 만료, 충돌 또는 중단으로 재개 권리는 종료한다. 자동 재시도는 없다.

규범값은 아래 JSON과 동일하다.

```json
{
  "id": "EI-7.2-S2-G4-carry-v1",
  "inherits": "8019f2dcf973f2d22af185fbdf2f1cc5193b44d4f4814e3ed372a89dd4a7a255",
  "inherits_text": "dc7af4ebb4d890b43528e86d83bbd8b0f5133d43dbce9345b4eabcd53c2df265",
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
    "dual_exposure"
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
  "history": "FULL_LUNA_HOLD",
  "historical_unresolved": 1,
  "release_nusd": 0,
  "settlement": "SEPARATE_MANUAL_ONLY",
  "authorization": "ISOLATED_ONLY",
  "remaining": "OBSERVED_NET_REQUIRED",
  "option": "A"
}
```
