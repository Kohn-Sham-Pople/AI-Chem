# §7.2 부속안 B4-B3.3 · 정산된 선행 S2 1건과 G4 재개

미발효 제안이다. B3.1의 전용 키 요건과 B3.2 사고 보존, B4-A의 기본 보류를 계승한다.
아래 사건에 한해 재개 금지와 신규 프로젝트·월 가용 전액 요건을 다음처럼 대체할 것을 제안한다.

* 소모된 B3.1의 유료 Luna 한 건은 원본을 보존한다. UTC 일별 비용의 산술 일치만으로 보류를 해제할 수 없다.
  당시 키의 귀속과 요청별 직접 귀속 또는 조직 전체의 유일 귀속, 지연·조정 없는 최종 비용을
  별도 자료로 확인하고 사용자가 별도로 정산해야 한다. 외부 결제 상태와 최초 평가 결과는 계속 미확인이다.
* 정산 후 동일 전용 키의 설정액 USD 0.50과 현재 순가용액을 각각 확인한다. 가용액은 선택한 G 전액
  이상이어야 한다. 선행 원가는 캠페인·단계·Luna와 같은 한국 날짜의 한도에서 한 번만 계상한다.
  월 전환은 내부 한도나 소모 기록을 복원하지 않는다.
* A는 미전송 모델만 평가한다. B는 Luna 추가 유료 평가에 명시적으로 동의해야 한다.
  두 선택지는 한 사건의 배타적 권한을 공유한다. 선택·관측·릴리스 검토 후 새 6개 결정과 위험별 동의,
  마지막 대상 확인 및 전송 직전 재검증이 필요하다. 회계 불명, 자료 변경, 만료, 철회, 오류 또는 한도 초과 시 중단한다.
  수동 정산 자체에는 실행 권한이 없다. 공급자 상한은 미확인이다. 나머지 §7.2 및 기존 정책을 유지한다.

```json
{
  "id": "EI-7.2-S2-G4-reconciled-v1",
  "inherits": "97e84e94b6ff76722d114fbb9de36c21316328090aa4749cc87b658e77c85bd0",
  "inherits_text": "7eb1897e2185dc1f4d2e1ef4af9bc4cbdef5e0d07f8a55233a4ab3d17a1db65d",
  "status": "PROPOSED",
  "active": false,
  "default": "STRICT",
  "provider_bound": "UNVERIFIED",
  "campaigns": 1,
  "case": "G4",
  "stage": "S2",
  "matrix": "266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e",
  "settlement": "MANUAL_ONLY",
  "basis": [
    "DIRECT_REQUEST",
    "UNIQUE_ORGANIZATION"
  ],
  "history": "RECONCILED_PAID_S2",
  "configured_nusd": 500000000,
  "remaining": "OBSERVED_NET_AT_LEAST_SELECTED_G",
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
    "project_limit"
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
    },
    "B": {
      "matrix": "3e66ddeb29b7a8043dba436eace499713393acdcc5ffbd4d27e96709062b3d3f",
      "models": [
        "gpt-6-luna",
        "gpt-6.1-terra",
        "gpt-6.2-sol",
        "gpt-6.3-astra"
      ],
      "max_http": 8,
      "reserve_nusd": 284160000,
      "paid_reevaluation": true
    }
  }
}
```
