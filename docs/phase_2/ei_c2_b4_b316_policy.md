# B3.16 · S3 이력 감사 및 S4 독립 오프라인 심사 규범

이 버전은 증액안이나 지출 권한이 아니다. S3 시도 다섯 건과 S2 미결을 한 번씩만 집계한다.
S4는 계정·전송·발급 인터페이스가 없다. 계획과 통과는 메모리 전송기의 합성 사례에만 적용한다.
두 질문마다 별도 세션을 만들고 도구·인자·영수증·근거와 마지막 답을 대조한다.
두 번째 턴부터 가변 별칭의 동일성 관계만 치환하여 템플릿을 고정한다. 원래 호출 쌍은 매 턴 재검사한다.
표준 가격 지문과 12시간 전량 쓰기 가정은 민감도 분석용이다. 30분 설정 변경이나 결제 보장을 뜻하지 않는다.
기존 단계 한도와 후보 예산은 비교에만 사용한다. 아래 JSON과 별도 행렬의 SHA-256이 모두 일치해야 한다.

~~~json
{
  "version": "B3.16",
  "parent": "b833ccbdf64f9b88d9d926051ffc9e86354d4029",
  "tree": "0483f61d7437b6f0dcfebaa42f2760734a87b3b2",
  "policy": "b549b86ae2f088320fb3ee766dd48a3ea41b053a1a02c7f4ab6b60599b1988b9",
  "text": "294f936f678ba8105e3469b10077c06deedfa3dad53936ec9208893234ff599f",
  "stage": "S4",
  "mode": "MEMORY_ONLY",
  "authority": false,
  "adoptable": false,
  "contract": "3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635",
  "matrix": "987ec4a2ea70102a126f32f53786f4cfaae19a34338f11d2c05c4a683ebb4c7c",
  "cases": [
    "S2",
    "R1"
  ],
  "options": {
    "ALL": [
      "gpt-6-luna",
      "gpt-6.1-terra",
      "gpt-6.2-sol",
      "gpt-6.3-astra"
    ],
    "SOL_ASTRA": [
      "gpt-6.2-sol",
      "gpt-6.3-astra"
    ],
    "SOL": [
      "gpt-6.2-sol"
    ],
    "ASTRA": [
      "gpt-6.3-astra"
    ]
  },
  "counts": [
    2048,
    2560,
    3072
  ],
  "output": 1024,
  "baseline": 2048,
  "smoke_input_limit": 8192,
  "price": "standard-ref-2026-12-27",
  "tariffs": {
    "gpt-6-luna": "c75d8ce25d7056733164c2e5b60086f63aa04085c0281f18556d2eae05bc8e7c",
    "gpt-6.1-terra": "4000ec0d6ac50102fa05ddb5dd4f034b307bf80280680f62490872bfc151d9ba",
    "gpt-6.2-sol": "b0d026611115c47c19059ed958d2318cf718300a0812e2641daa738491482e39",
    "gpt-6.3-astra": "d7955099b98262a85a64ad5f4a109cf70c996fca671011f55801cfb324d17411"
  },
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
  "blockers": [
    "S2_PARTIAL",
    "S3_PARTIAL",
    "FOUR_UNRESOLVED",
    "NO_S4_TRANSITION",
    "PRIOR_GRANTS_SPENT",
    "NO_S4_RELEASE",
    "NO_S4_APPROVAL",
    "NO_S4_BUDGET",
    "PROVIDER_BOUND_UNVERIFIED",
    "CURRENT_RATES_AND_COUNT_UNVERIFIED",
    "TOKEN_COUNTS_UNMEASURED",
    "ACCOUNT_AND_KEY_UNKNOWN",
    "RECENT_ACTIVITY_UNKNOWN",
    "BALANCE_AND_ADJUSTMENTS_UNKNOWN",
    "EXTERNAL_BILL_NOT_VERIFIED"
  ],
  "default": "STRICT",
  "provider_bound": "UNVERIFIED",
  "operational_budget": 0,
  "live_dispatch": "HOLD",
  "ranking": "HOLD",
  "s4_live": "HOLD",
  "released_prior": 0,
  "retry": false
}
~~~
