# B3.21 새 R1 두 표본 일회 부속안

기본 STRICT, 미발효, 예산 0, 전송 HOLD. 명시적 채택 전에는 기존 월 총약정이 적용된다.

- EI 원설계 §3.3, §7.2~3과 마지막 충돌 규칙은 버전을 구분한 실험과 권한·회귀 재검증을 요구한다.
  계약 JSON의 도구·자료·인용 규범은 그대로다. 새 R1은 식별자 종류를 명확히 한 별도 질문이다.
  원문 표본 대체나 기존 네 모델 전체 완료로 인정하지 않는다.
- B4-A, B2, B3.1의 독립 승인 및 공급자 상한 미확인 기본 보류를 승계한다.
  이번 한 번만 개인 변경권자가 권한·가격·여력·전용 키·범위·시간·위험을 명시적으로 일괄 심의할 수 있을 때 A로 새 정책을 채택한다.
  의무적인 별도 결정, 기관 금지 또는 변경권 불명이면 취소한다. 키와 RUN은 서로 별개이고 세 번째 입력 후에만 선점한다.
- B3.17의 공유 선점, B3.18 두 모델 전량, B3.19 대체, B3.20 세 번째 표본의 선점 영구 소모 및 약정 재사용·해제 금지를 유지한다.
  지난 개정의 단계·모델·일 한도는 자동 연장하지 않는다. 새 판단을 위한 비교 기준과 신규 최대 제안은 아래와 같다.
  기존 요청·캠페인 한도 유지, 실제 KST 일 필요액만 증액하며 UTC 월을 제외한 모든 약정은 총액을 적용한다.
- GROSS는 기존 총액이다. PROVEN은 독립된 이번 월 위험 심사에 한해 같은 키와 원 약정 월의 완전 미전송 표본만 제외한다.
  기존 영수증·설치·승인·소모·양쪽 전체 기록·종결·행렬·배정과 송신 전 기록 순서가 확인되어야 한다.
  미입증 몫과 전송한 표본은 전액 유지한다. 부속안이 허용되지 않으면 GROSS 또는 중단이다. 원장 해제·환불·이월은 없다.
- 키 설정과 순가용액은 구분한다. 순액 미제공은 전용 키 이력 및 단독 사용·자금 직접 확인 시에만 UNKNOWN으로 허용한다.
  실제 초과 위험과 청구 지연을 수용할 수 없으면 중단한다. USD 3은 선택 대안이다.
- CONTINUE 채택 시에만 정산·안전 확인된 단일 허용 목록 값 오답을 실패로 기록하고 다음 독립 표본으로 넘어간다.
  STOP은 즉시 보류한다. 재전송과 재발급은 없다. S5·순위는 보류한다.
- B3.20의 송신 창 240초와 요청 30초를 새로 심의한다. 2세션 발급 최소 1080초, 송신 전 잔여 요청 수 × 40초 + 300초,
  최대 1800초, 관측 3600초와 KST 자정·철회 우선이다. 기한 뒤에는 수신 자료의 로컬 보존만 허용한다.

~~~json
{
  "active": false,
  "allocations": [
    {
      "case": "R1",
      "model": "gpt-6.2-sol",
      "turns": [
        20480000,
        23040000,
        25600000
      ]
    },
    {
      "case": "R1",
      "model": "gpt-6.3-astra",
      "turns": [
        81920000,
        92160000,
        102400000
      ]
    }
  ],
  "anchor": "AI-Chem-B4-B3-21-once",
  "automatic_retry": false,
  "continuation": "ADOPTED_SINGLE_LIST_VALUE_ONLY",
  "contract": "3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635",
  "daily": "MINIMUM_TODAY_ONLY",
  "decisions": [
    "BUNDLE",
    "PAID_EXECUTION"
  ],
  "deduction": "SAME_KEY_MONTH_NEVER_STARTED_ONLY",
  "default": "STRICT",
  "defaults": {
    "balance": "NOT_DISPLAYED",
    "key": "2.50",
    "month": "PROVEN",
    "org": "NOT_VISIBLE",
    "project": "NOT_VISIBLE",
    "wrong": "CONTINUE"
  },
  "external_bill": "NOT_VERIFIED",
  "grant_seconds": 1800,
  "history": "READ_ONLY_S2",
  "inputs": [
    2048,
    2560,
    3072
  ],
  "interface": "CONSOLE",
  "live_dispatch": "HOLD",
  "matrix": "5207b9320656008534d64454d1d8195ba03a21266cca20d054d2d3c4da89b6f6",
  "min_issue": 1080,
  "min_run": 780,
  "monthly": [
    "GROSS",
    "PROVEN"
  ],
  "network_seconds": 30,
  "nonce": "INSTALLATION_AND_PROPOSAL",
  "notice": "ac851e29a90501ae66ba218fa6de9816b9641f73ffbaade653f6cf1321a46d23",
  "observation_seconds": 3600,
  "operational_budget": 0,
  "output": 1024,
  "paid": 63242000,
  "parent": "c6f430118e6f9938003c9716c70d02c0b8a17131",
  "parent_policy": "da388838cdeabfa602db80261681380111570afa66daff97bd9c723feba05a39",
  "parent_text": "9ab861ca9eccb1417712e0996af17fd912a17569abe4d55aac5ceb8daf20b705",
  "pending": 125440000,
  "post_receive": "LOCAL_ONLY_AFTER_EXPIRY",
  "predecessor": "23b6e0ab27489212f628f65dac4af6a18276886710844bea2cff9fe3f9d6de8a",
  "previous": {
    "astra": 2155352000,
    "campaign": 5000000000,
    "daily": 1000000000,
    "month": 2500000000,
    "request": 204800000,
    "sol": 538726000,
    "stage": 2073600000
  },
  "prompt": "5523cab9fa2f22cd133fe0f14562a70c4ce0c86a50bd97731e7d8551f157c9a1",
  "proposed": {
    "astra": 2431832000,
    "campaign": 5000000000,
    "daily": 2664960000,
    "month": 3000000000,
    "request": 204800000,
    "sol": 607846000,
    "stage": 2419200000
  },
  "provider_bound": "UNVERIFIED",
  "ranking": "HOLD",
  "rates": {
    "gpt-6.2-sol": "b0d026611115c47c19059ed958d2318cf718300a0812e2641daa738491482e39",
    "gpt-6.3-astra": "d7955099b98262a85a64ad5f4a109cf70c996fca671011f55801cfb324d17411"
  },
  "released": 0,
  "request_seconds": 30,
  "requests": 12,
  "reserve": 345600000,
  "retry": false,
  "s5": "HOLD",
  "session_seconds": 240,
  "stage": "S4",
  "status": "PROPOSED",
  "tip": "89783ee030b8ee0cec27a9f9093545bd56e4b375f86756a49ae9d207513b4ec5",
  "tools": 4,
  "tree": "f0d39fe34ecd13dc12d6416134c5c38270e436b2",
  "version": "B3.21"
}
~~~
