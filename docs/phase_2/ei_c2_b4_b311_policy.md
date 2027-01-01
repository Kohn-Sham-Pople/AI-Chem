# EI-C2-B4-B3.11 · Sol U2 추가 표본 부속 개정안

**PROPOSED · 미발효**. 아래 JSON 전체가 규범값이다. 게시, 인수, 검토, 연습은 발효·위험 수용·실행 승인이 아니다.

B3.9 부속안의 “Sol 재시도, 추가 평가, 순위 및 다음 단계는 허용하지 않는다” 중 추가 평가 금지를
**명시적으로 개정**하고 §7.2의 상한 미입증 보류 및 미결 중단에 세 사건 전액 보류 예외를
별도로 채택해야만 새 권한을 검토할 수 있다. 현재 릴리스는 이 변경에 대한 운영 권한이 없다.
실물 Issue와 Run은 선점·키 입력 전에 차단한다. STRICT 및 두 과거 소모를 유지한다.

개정 범위는 같은 전용 대상에서 독립 표본 하나를 첫 count부터 시작하는 경우로 한정한다.
이전 세션 속행, 실패 대체, 여분 재사용, 추가 모델, 자동 재시도, 순위 및 S4는 계속 금지한다.
월간·일간·모델·단계·총 약정과 관측 잔액 중 엄격한 조건을 적용한다. 약정 한도는 청구 보증이 아니다.
현재 증거 확인, 별도 발효, 위험별 동의, 계정과 가격 확인, 예산, 일회 실행과 전송 직전 확인이
필요하다. 선점 이후 중단·취소·만료·철회·오류로 기회가 복원되지 않는다. 집계액으로 잔액을 늘리지 않는다.

~~~json
{
  "id": "EI-S3-SOL-B3.11-v1",
  "status": "PROPOSED",
  "active": false,
  "default": "STRICT",
  "parent": "6dca870596a51fba063d9d9f46ca478f7bca92fe",
  "parent_tree": "256b0e800481828306d93b7b8a9e3015b7eb4f3d",
  "policy": "9ee64c07ae2106ec354a134295f7ac5204f3be5a48579b0d4c4b8d13028a87b6",
  "text": "b4c2c19ecf8582cd51176cd60cb088355afff3c02094de448781d677686a0f80",
  "operator_authority": "HOLD_B39_NO_ADDITIONAL_EVALUATION",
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
    "astra",
    "issue"
  ],
  "notice": "cae02455b3bb7e5d9e13bbe19b12d871c1b0399c1f0eec3635a92cc12a1f671d"
}
~~~
