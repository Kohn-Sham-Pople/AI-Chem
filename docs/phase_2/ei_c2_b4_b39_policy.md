# EI-C2-B4-B3.9 · 미전송 Astra U2 전용 부속 개정안

제안 상태다. 아래 JSON이 규범 전체다. 발효·위험별 결정과 별도 유료 승인이 없으면 STRICT를 유지한다.
원래 B3.8 승인과 미사용분을 영구 소모한 채 별도 Astra 한 건에만 §7.2의 상한 불명 보류 예외를 제안한다.
Luna·Sol 미결은 전액 유지한다. 공급자 보증이나 외부 청구 확인을 의미하지 않는다.
Sol 재시도, 추가 평가, 순위 및 다음 단계는 허용하지 않는다. 첫 선점 후 재발급은 없다.

~~~json
{
  "id": "EI-S3-ASTRA-B3.9-v1",
  "status": "PROPOSED",
  "active": false,
  "default": "STRICT",
  "operational_budget": 0,
  "provider_bound": "UNVERIFIED",
  "external_bill": "NOT_VERIFIED",
  "parent": "7e53fee76b9fbf2c32a3f2991d5e64535277c964",
  "parent_tree": "3dc31ee546c24795dffca8f15d1e8c059cc8e0e4",
  "policy": "6f446229de6027913d8d198c5da387db6758d9b12f4f448fb552adffa89fbc05",
  "text": "4c0ca9272da122e07c6d0b9df1b108690c47a789effc6a34010267c053e18c53",
  "model": "gpt-6.3-astra",
  "request": {
    "first": {
      "create": "06842e84996037c52200684bcad3554fd8eba3ce87d43da2ff2d62dfbb487588",
      "count": "5fe694ef4302f8bb74c55b8c196432d5466c4d47220cec1163a1a427d6fe9f33",
      "common": "9df64324f7629be1dfe6a19db1a978ae522ce15de4fe815638537a6e198a38d8"
    },
    "count_bytes": 3014,
    "create_bytes": 3154,
    "reserve_each": 81920000,
    "tariff": "d7955099b98262a85a64ad5f4a109cf70c996fca671011f55801cfb324d17411"
  },
  "dynamic": "same-session:prefix+exact-reasoning-and-call+canonical-receipt:call_id:v1",
  "price": "standard-ref-2026-12-27",
  "rule": "U2-ECHO-1",
  "equivalence": [
    "turn1.tools[0].defer_loading=false"
  ],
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
  "comparison": {
    "s2": 284160000,
    "sol_hold": 20480000,
    "old_commitment": 204800000,
    "new_astra": 163840000,
    "new_sol": 40960000,
    "hypothetical_both": 509440000,
    "both_over": 9440000,
    "hypothetical_astra": 468480000,
    "hypothetical_left": 31520000,
    "conservative": 652800000,
    "over": 152800000
  },
  "previous_exposure": 29722000,
  "previous_disposition": "HOLD",
  "retry": false,
  "next_stage": false,
  "max_http": 4,
  "max_tools": 1,
  "input_limit": 2048,
  "output_limit": 1024,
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
    "sol",
    "echo",
    "issue"
  ],
  "notice": "bf56cad80ca64c6b10f5770e8b8472724a2ee916af622269ff5cd58fcb16fe20"
}
~~~
