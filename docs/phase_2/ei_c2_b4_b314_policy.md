# EI-C2-B4-B3.14 · 독립 Sol U2 한 표본의 부속 개정안

PROPOSED. 게시·검증·연습만으로 효력이 발생하지 않는다. 아래 JSON은 고정 규범값이다.

## 근거와 우선순위

원설계 AI_Chem_Phase_2_Early_Integration_v1.0.md의 세션 운영자 고정 항목에는 호출 예산이 포함된다.
§7.2는 프로필별 상한 및 정수 단위, 요청 전 예약, 대조와 미확정 보존을 요구한다.
마지막 우선순위 문단은 수치 한도를 제안으로 두고 실험적 변경에 버전 상승과 계약·권한·회귀 재시험을 요구한다.
v1.0 JSON의 도구 계약에는 예산 증액 권한이 없다. 수치 90000000은 B3.8 ceilings_nusd.models[2]에서
B3.11·12a limits.models[2]로 상속된 내부 제안이다. B3.12a 개정안 서두 및 owner 결정과 같은 방식으로
정책 변경권과 비용 결정권을 모두 가진 개인 프로젝트 소유자만 새 부속안을 채택할 수 있다.
과거 채택의 효력은 종료됐다. 계정 일치만으로 변경권이 입증되지 않는다. 권한 미확인·상위 제한과 충돌 시
HOLD. 우선 상위 제한과 변경권을 확인하고 현재 활동·조정 및 잔액을 독립 대조해야 한다.

## 이번 채택에서만 변경할 조항

1. B3.9 추가 표본 금지 및 B3.12a의 한 건 제한에 대하여 별도 설치·관측과 새 공통 선점 하나만 허용한다.
   S2 Sol 내부정산 1126000과 기존 Sol 두 약정 각 40960000을 보존한다.
   기존 여력 6954000에 부족분 34006000만 더하여 모델 상한을 124006000으로 한정한다.
   다른 모델·요청·단계·캠페인·일·월·키 상한은 불변이다.
2. B3.8의 미결 제한 및 B3.12a 2항의 세 사건 예외에 B3.12a Sol 한 건만 추가한다.
   2560000 + 20480000 + 81920000 + 20480000 전액을 유지한다. 차액은 참고값이며 청구 확정·해제·재차감하지 않는다.
   추가 활동·조정·귀속 충돌이나 새 미결은 진행을 차단한다. 지난 실행의 판정·소모를 변경하지 않는다.
3. §7.2와 B4-A의 공급자 상한 미확인 보류 및 B3.12a 3항에 대해 이번 한 표본만 내부 전액 순차 예약 예외를 제안한다.
   각 요청 전 예약하고 외부 상한 미검증과 초과 가능성을 유지한다. 기존 노출과 신규 약정 합은 173082000 nUSD다.
   가격·지역·무료 count·계정·키·한도와 당월 단독 사용 확인, 개별 위험 수용, 비용·실행 승인 및 직전 동의를 별도로 요구한다.
   유효기간은 관측 만료, 한국 자정, 선점 후 900초, 철회, 중단, 종료 중 가장 이른 때까지다.

나머지 STRICT와 원계약을 보존한다. B3.13 합성 성적을 제외하며 재시도·재발급·승인 양도·순위·S4를 허용하지 않는다.

~~~json
{
  "id": "EI-S3-SOL-B3.14-v1",
  "parent": "e233c709feac8ea7cfe6482bc08b030d3ac01904",
  "tree": "f325caca4d67c32a7c683498101294bd04ec4106",
  "policy": "3da0156ab4c4af0d295291c31a6fe713e6eae147b32244236b4aa1b5847d9c26",
  "text": "f6d4c04f732c67160cf9bfcfa2b88e246183e593b6585a919af9a0e156c5ca6d",
  "status": "PROPOSED",
  "active": false,
  "default": "STRICT",
  "operational_budget": 0,
  "provider_bound": "UNVERIFIED",
  "external_bill": "NOT_VERIFIED",
  "model": "gpt-6.2-sol",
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
  "model_proposal": 124006000,
  "increment": 34006000,
  "previous_model": 83046000,
  "stage": 450560000,
  "campaign": 734720000,
  "pending": 125440000,
  "settled": 6682000,
  "exposure": 132122000,
  "released": 0,
  "reserve": 40960000,
  "samples": 1,
  "case": "U2",
  "http": 4,
  "local_tools": 1,
  "retry": false,
  "ranking": false,
  "s4": false,
  "adoption": [
    "owner",
    "scope",
    "ceiling",
    "incidents",
    "exception",
    "adopt"
  ],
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
  "notice": "58d3e995dad6ea1d9b74bc2230b40eca3409491500a0931d4a34099b996d2876",
  "anchor": "AI-Chem-S3-Sol-U2-314-once-v1",
  "expiry": "FIRST_OF_OBSERVATION_900S_KST_DAY_REVOCATION_STOP_END"
}
~~~
