# EI-C2-B4-B3.13 · Sol U2 오프라인 선언 검사

U2-SOL-4는 고정된 첫 생성 요청의 단일 function 선언에 output_schema가 없고,
나머지 선언과 선택이 일치할 때만 응답의 명시적 null을 허용한다.
생략은 MISSING, 명시적 null은 NULL로 보존한다. 두 기존 기본값은 함께 허용한다.
공식 [Responses Create](https://developers.openai.com/api/reference/resources/responses/methods/create)의
Function.output_schema는 선택적 map 또는 null이며 함수가 문자열로 돌려주는 JSON의 스키마다.
이 요청에서는 빈 map도 요청하지 않았다. 이 규칙은 응답 tools의 선언 비교에만 적용한다.
요청, output의 function_call, 인수, 실제 도구 결과 및 사용량은 각각 기존 기준으로 검증한다.

U2-SOL-3의 거절과 실행권 소모는 영구 보존한다. 새 규칙에는 승인·재시도·실전 전송 기능이 없다.
참고액은 청구액으로 간주하지 않는다. 기존 원장의 보류와 내부 정산은 변경하지 않는다.

~~~json
{
  "id": "EI-S3-SOL-B3.13-v1",
  "parent": "ae7556a27545e16e9c34273023c975896ebc9f37",
  "parent_tree": "c754e8259e57d36b28cc6a0cc1ac45f9ec907d9e",
  "parent_policy": "5ab9676efd718c75c960d6d5b78e40e6b1c9fbf72fb13ebf11fbfd78d290a3b9",
  "parent_text": "0c6ddd2dabfbef1b07d2324e3ae8e203392493bcbfcd2a58bf95c1d31023ea2e",
  "original_rule": "U2-SOL-3",
  "rule": "U2-SOL-4",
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
  "model": "gpt-6.2-sol",
  "seq": 1,
  "equivalent": [
    "defer_loading=false",
    "allowed_callers=[direct]",
    "tools[0].output_schema=null if unrequested"
  ],
  "scope": "OFFLINE_ONLY",
  "default": "STRICT",
  "active": false,
  "retry": false,
  "prior_settled_nusd": 6682000,
  "prior_unresolved_nusd": 104960000,
  "new_unresolved_nusd": 20480000,
  "reference_only_nusd": 1272000,
  "provider_bound": "UNVERIFIED",
  "operational_budget": 0,
  "authorization": false,
  "ranking": "HOLD",
  "s4": "HOLD",
  "live_dispatch": "HOLD"
}
~~~
