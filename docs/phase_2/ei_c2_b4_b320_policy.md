# B3.20 S4 단일 표본 부속안

기본 STRICT, 미발효, 예산 0. 과거 개정은 모두 해당 사건에 한정한다.
개인 계약의 변경권자가 아래 조건 모두를 직접 확인하고 일괄 심의할 수 있을 때만 선택한다.
기관 규칙 등 상위 조건이 개별 결정을 강제하거나 권한이 불분명하면 이 경로는 HOLD다.

|근거|이번 한 번에만 제안하는 변경과 보존 조건|
|---|---|
|원설계 §3.3, 389행, 도구 계약|버전과 회귀 근거를 구분한다. 도구 계약은 승인권을 주지 않는다. 합성 읽기와 모델별 독립 문맥을 유지한다.|
|§7.2, B4-A, B2, B3.1|S2 전용 독립 결정을 승계하지 않는다. 공급자 최대액 미확인 시 기본 보류다. 이번 신규 S4에 한해서만 아래 표시한 위험과 최신 계정 진술·예산을 하나의 명시적 개정 결정으로 채택한다. 가격·적용 범위·자금 미확인은 예외가 아니다.|
|B3.8과 B3.16~19|전체 모델 의무가 없는 경우만 두 모델 네 표본을 심의한다. 과거 한도 개정은 자동 연장하지 않는다. 아래 previous는 비교 기준이며 이번 요청에서 일·모델·단계 필요액과 키 설정을 다시 확인한다. 월 여력이 있으면 기존 USD 2 유지 가능하다.|
|B3.19 개별 체크·관측|승인 한 번은 화면에 제시한 사실·수정값과 정책 전체에 대한 단일 진술이다. 독립 관측 여러 건으로 기록하지 않는다. 미표시 순액만 전용 키 이력·단독 사용·자금 직접 확인 조건으로 UNKNOWN 허용한다. STOP 기본, 수정 시에만 CONTINUE 허용. 정산 및 안전 검증을 마친 첫 목록의 범위 내 오답만 실패로 닫고 계속할 수 있다.|
|별도 전송 결정|비표시 키 입력은 승인이 아니다. 실행 입력 직후에만 선점·발급·소모한다. 새 표본 솔 S2는 세 번째 유료 시도다. 전송 실패·종료 후에도 권한 부활은 없다.|
|시간·철회|이번 발급만 최대 1800초, 관측 3600초, KST 자정·철회 우선이다. 90초 대신 세션 송신 240초, 네트워크 요청 30초다. 만료 후 수신 자료의 로컬 보존만 허용한다.|

~~~json
{
  "active": false,
  "allocations": [
    {
      "case": "S2",
      "model": "gpt-6.2-sol",
      "turns": [
        20480000,
        23040000,
        25600000
      ]
    },
    {
      "case": "S2",
      "model": "gpt-6.3-astra",
      "turns": [
        81920000,
        92160000,
        102400000
      ]
    },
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
  "anchor": "AI-Chem-B4-B3-20-once",
  "automatic_retry": false,
  "continuation": "EXPLICIT_ONLY_FIRST_PAGE_ENUM_OR_LIMIT",
  "contract": "3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635",
  "daily": "MINIMUM_TODAY_ONLY",
  "decisions": [
    "BUNDLE",
    "PAID_EXECUTION"
  ],
  "default": "STRICT",
  "defaults": {
    "balance": "NOT_DISPLAYED",
    "org": "NOT_VISIBLE",
    "project": "NOT_VISIBLE",
    "wrong": "STOP"
  },
  "external_bill": "NOT_VERIFIED",
  "grant_seconds": 1800,
  "inputs": [
    2048,
    2560,
    3072
  ],
  "interface": "CONSOLE",
  "live_dispatch": "HOLD",
  "matrix": "c219ab89c51ecf91ca617ed68b0e6ca7d25af3eaef12a7ee1b2c2e9804fe9e31",
  "min_issue": 1560,
  "min_run": 1260,
  "network_seconds": 30,
  "nonce": "INSTALLATION_AND_PROPOSAL",
  "notice": "4121a5be4f5e11333575028a9e6d240d6f50da221cd4dba24046cd9321a126c9",
  "observation_seconds": 3600,
  "operational_budget": 0,
  "output": 1024,
  "paid": 30112000,
  "parent": "7631d167c82b7d61321727756987a8c81901f9a9",
  "parent_policy": "d592398ea8b69374de2d83e7c9713354bd3de1964fdc19015d5f11f5bfb74b7a",
  "parent_text": "8a37749fcba171b4bbf42e1a667bd0c69f792ba0d1a3fe704cfd724136d94ca5",
  "pending": 125440000,
  "post_receive": "LOCAL_ONLY_AFTER_EXPIRY",
  "predecessor": "8ef32eef0fed40415aee95f2f56753b231e14b9b1770e3c7304f986d3dbaaaa1",
  "previous": {
    "astra": 1602392000,
    "campaign": 5000000000,
    "daily": 1000000000,
    "month": 2000000000,
    "request": 204800000,
    "sol": 400486000,
    "stage": 1382400000
  },
  "proposed": {
    "astra": 2155352000,
    "campaign": 5000000000,
    "daily": 2319360000,
    "month": 2500000000,
    "request": 204800000,
    "sol": 538726000,
    "stage": 2073600000
  },
  "provider_bound": "UNVERIFIED",
  "ranking": "HOLD",
  "rates": {
    "gpt-6.2-sol": "b0d026611115c47c19059ed958d2318cf718300a0812e2641daa738491482e39",
    "gpt-6.3-astra": "d7955099b98262a85a64ad5f4a109cf70c996fca671011f55801cfb324d17411"
  },
  "released": 0,
  "request_seconds": 30,
  "reserve": 691200000,
  "retry": false,
  "s5": "HOLD",
  "session_seconds": 240,
  "stage": "S4",
  "status": "PROPOSED",
  "tip": "59fbc1869bcf54e7709a96926f12f1db0fb6e93372b210b6d0e9fef9d1260bbd",
  "tree": "6690a0b7b2aa53965266ff09bd08cf0a33e5f0e4",
  "version": "B3.20"
}
~~~
