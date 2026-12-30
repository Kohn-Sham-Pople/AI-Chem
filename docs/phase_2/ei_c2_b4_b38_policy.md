# EI-C2-B4-B3.8 · 선택적 S3 U2 부속안

제안 상태다. 기본 STRICT와 기존 결정을 유지한다. 아래 JSON이 규범 전체다.
부분 채점 후속 탐색과 Luna 전액 보류는 각각 별도 결정이 필요하다.
기존 미결을 해제하거나 새 미결을 예외로 허용하지 않는다. 실제 청구 상한은 미확인이다.
두 번째 턴은 같은 세션의 전체 첫 응답 항목과 유일한 모의 도구 결과로 구성한다.
자동 전환·재전송·다른 모델 및 후속 단계는 금지한다.

~~~json
{
  "id": "EI-S3-U2-B3.8-v1",
  "status": "PROPOSED",
  "active": false,
  "default": "STRICT",
  "provider_bound": "UNVERIFIED",
  "external_bill": "NOT_VERIFIED",
  "operational_budget": 0,
  "prior_policy": "dcba3398fb1003cd54ba7af16d114148ad0079da7af5e13544640829ea133588",
  "prior_text": "03a3301a6a50ae122d76335872a6556cc63f9511c372117af995767aa0c9f6af",
  "hotfix": "2993f74bc381820dbd2016b7f510c8bed6022202",
  "prior": "43c19534d6aafbcfe3d62c6b5b04c578daa3777e",
  "order": [
    "gpt-6.2-sol",
    "gpt-6.3-astra"
  ],
  "matrix": {
    "gpt-6.2-sol": {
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
    "gpt-6.3-astra": {
      "first": {
        "create": "06842e84996037c52200684bcad3554fd8eba3ce87d43da2ff2d62dfbb487588",
        "count": "5fe694ef4302f8bb74c55b8c196432d5466c4d47220cec1163a1a427d6fe9f33",
        "common": "9df64324f7629be1dfe6a19db1a978ae522ce15de4fe815638537a6e198a38d8"
      },
      "count_bytes": 3014,
      "create_bytes": 3154,
      "reserve_each": 81920000,
      "tariff": "d7955099b98262a85a64ad5f4a109cf70c996fca671011f55801cfb324d17411"
    }
  },
  "price": "standard-ref-2026-12-27",
  "review_utc": "2026-12-30",
  "turn_order": [
    "count",
    "generation",
    "synthetic:get_available_resources",
    "count",
    "generation",
    "grade"
  ],
  "dynamic": "same-session:prefix+exact-reasoning-and-call+canonical-receipt:call_id:v1",
  "input_limit": 2048,
  "output_limit": 1024,
  "max_http": 8,
  "max_tools": 2,
  "candidate_nusd": 204800000,
  "ceilings_nusd": {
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
  "prior_debit": 284160000,
  "exception": "ONLY_ORIGINAL_UNSETTLED_LUNA_FULL_HOLD",
  "retry": false,
  "next_stage": false,
  "approval_seconds": 900,
  "observation_seconds": 3600,
  "minimum_send_seconds": 31,
  "decisions": [
    "enact",
    "transition",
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
    "issue"
  ],
  "notice": "58b175194c3515ad9af4146e56d052b2d7cbe4f0c36ae8f330e98b22c89c2658"
}
~~~
