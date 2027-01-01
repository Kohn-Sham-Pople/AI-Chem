당일 자료는 잠정 집계다. Astra 응답 이후 현재까지 전용 키 활동과 조정 내역을 확인한 경우에만 심사한다. 미결 금액과 기존 약정은 전액 유지한다.

# B3.12a · 단일 Sol U2 표본에 한한 개인 프로젝트 부속 개정안

PROPOSED · 비활성. 아래 JSON은 고정 규범값이다. 게시·설치·연습·과거 동의는 채택이 아니다.
개인 프로젝트의 정책 변경권 및 비용 결정권을 모두 보유한 당사자만 직접 결정한다.
OS 계정 일치는 법적 권한을 증명하지 않는다. 권한 불명, 다른 제한과의 충돌은 중단한다.

1. B3.9의 추가 평가 금지 중 같은 전용 대상에서 gpt-6.2-sol U2를 첫 count부터 새로
   수행하는 독립 표본 하나만 허용할 수 있다. 기존 Sol 및 Astra 소모·결과는 영구 보존한다.
   속행, 재시도, 대체, 타 모델, 순위, S4, 실제 계산 제출은 금지한다.
2. B3.8의 Luna 외 미결 차단에 기존 Sol과 Astra만 추가한다. 세 건 전액 104960000 nUSD를
   유지한다. CSV로 정산하거나 한도를 늘리지 않는다. 새 미결·초과·변경은 즉시 중단한다.
3. §7.2와 B4-A의 상한 미입증 보류 및 동시 요청 예약 규칙 중 이 표본에만 순차 내부 예약을
   별도로 선택할 수 있다. 공급자 청구 상한 미검증을 유지하며 나머지 가격 조건은 확인해야 한다.
   요청 전 전액 예약, 개별 위험 수용, 계정·가격·예산·일회 승인과 최종 확인을 모두 요구한다.
   B3.11의 차단 경로는 그대로 둔다. 다른 범위의 STRICT와 원계약 전체를 유지한다.

채택은 해당 검토·관측·설치·사용자·사건에만 적용한다. 새 관측 시 다시 결정한다.
선점 시 기회가 소모된다. 관측 만료, 선점 후 최대 900초, KST 자정, 중단·철회·종료 중
가장 이른 때에 효력이 끝난다. 복구·양도·소급 변경·자동 재전송은 허용하지 않는다.

~~~json
{
  "id": "EI-S3-SOL-B3.12a-v1",
  "status": "PROPOSED",
  "active": false,
  "default": "STRICT",
  "parent": "e8b0a8d21a990ec007a293d46bb967c8fbd1912f",
  "parent_tree": "37b1258e7b91a7d00b2524acda623ae9dc667f49",
  "policy": "2d5863786846698cb676a69d91a2abbd98cd36138a515e7f631f28f4356679e2",
  "text": "a75c1a3097d16370562c256378eb2c4a862252eb4c5a40edcbc969a4c6fde452",
  "operator_authority": "SEPARATE_LOCAL_ADOPTION_REQUIRED",
  "provider_bound": "UNVERIFIED",
  "external_bill": "NOT_VERIFIED",
  "operational_budget": 0,
  "model": "gpt-6.2-sol",
  "request": {
    "first": {
      "create": "bb71023beb47557ca58638f3cea310639dc067564fa882b62bfcb96718872544",
      "count": "5cac4f54474c0fc9a85beb729e5ddb95072c03a58abdb9ff7111d0db854614af",
      "common": "334b378f324d17d57613bac76f6742bd39eca9f99d7aa7302446e30cc5918cd9"
    },
    "count_bytes": 3012,
    "create_bytes": 3152,
    "reserve_each": 20480000,
    "tariff": "b0d026611115c47c19059ed958d2318cf718300a0812e2641daa738491482e39"
  },
  "dynamic": "same-session:prefix+exact-reasoning-and-call+canonical-receipt:call_id:v1",
  "rule": "U2-SOL-3",
  "equivalent": [
    "defer_loading=false",
    "allowed_callers=[direct]"
  ],
  "price": "standard-ref-2026-12-27",
  "limits": {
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
  "monthly_key": 500000000,
  "prior_exposure": 111642000,
  "prior_pending": 104960000,
  "comparison": {
    "s2": 284160000,
    "stage_prior": 368640000,
    "sol": 40960000,
    "stage": 409600000,
    "astra_only": 532480000,
    "both": 573440000,
    "campaign": 693760000,
    "sol_model": 83046000
  },
  "retry": false,
  "next_stage": false,
  "approval_seconds": 900,
  "observation_seconds": 3600,
  "minimum_send_seconds": 31,
  "max_http": 4,
  "max_tools": 1,
  "input_limit": 2048,
  "output_limit": 1024,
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
  "notice": "a61245441fa2f1fa7931cff6e4763acc7d2638b60f2505849b8d2539f6062efc",
  "amendments": [
    "B3.9:one-additional-Sol-U2",
    "B3.8:retain-three-full-holds",
    "7.2:one-internal-reservation-exception"
  ],
  "claim": "SHARED_SOL_SAMPLE_ONCE",
  "expiry": "FIRST_OF_OBSERVATION_GRANT_KST_DAY_STOP_COMPLETION",
  "snapshot": "AFTER_ASTRA_REPLY_WITH_CURRENT_ACTIVITY_CHECK",
  "samples": 1,
  "release_nusd": 0,
  "ranking": false,
  "carry_grants": false,
  "adoption": [
    "owner",
    "scope",
    "incidents",
    "exception",
    "adopt"
  ]
}
~~~
