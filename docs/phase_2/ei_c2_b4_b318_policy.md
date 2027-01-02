# B3.18 · S4 두 모델 전용 부속안

기본 STRICT, 미발효, 예산 0. 아래 모든 변경에 대한 개인 계약 및 지출 변경권이 있고
상위 의무와 충돌하지 않을 때만 Windows에서 직접 결정할 수 있다.
권한 부재·불명확·전 모델 일괄 실행 의무가 있으면 HOLD다.
코드, 과거 실험 또는 Git 게시가 변경권을 부여하지 않는다.

|근거|기존 판정 및 이번 결정|
|---|---|
|원설계 §3.3, §7.2, 389행 및 원본 도구 계약|실험 수치 변경은 버전·권한·회귀 재검증 대상이다. 도구 계약은 예산 권한을 주지 않는다. 외부 상한 미확인 시 기존 보류 유지. 이번 전량 내부 최악 요율 예약과 초과 위험만 별도 심의한다.|
|B4-A, B3.8, B3.14~17의 범위 제한|과거 S4 금지와 승인 소모를 보존한다. S2·S3 PARTIAL과 미결 4건 전액 유지 상태의 신규 두 모델 탐색 전이만 예외로 제안한다.|
|B2 134~138행, B3-C 151~152행, smoke_policy.STAGES|모델별 독립 S2와 R1이 필요하다. 두 모델 일괄 지출은 기존 규정상 자동 허용되지 않는다. 네 문항 전량만 채택할 수 있고 전체 네 모델 완료·순위·S5는 금지한다.|
|B3.8 ceilings_nusd, B3.16 commitments, B3.17 예외 종료|전용 키 월 USD 0.50 → 2.00 적용 직접 확인, 일 0.50 → 1.00, S4 0.50 → 0.6912, Sol 누적 0.09 → 0.262246, Astra 누적 0.36 → 1.049432를 개별 심의한다. 요청 0.2048 및 캠페인 5.00 유지.|
|B4-A 시행·만료, B4-B2, s3_book|기존 900초 권한은 승계하지 않는다. 이번 일괄 발급만 개시부터 최대 1800초로 명시적 개정이 필요하다. 관측 만료·KST 자정·철회·중단 중 이른 시점 우선. 요청 30초, 독립 질문 90초, 재시도 0회 유지.|

최소 변경 범위는 위 표의 개별 동의와 명시적인 잔여 위험·예산·발급·최종 전송이다.
하나라도 허용되지 않으면 예외 없이 중단한다. 채택만으로 선점하거나 전송하지 않는다.
공급자 상한, 실제 청구·귀속과 잔액은 별도다. 계정 변동, 상위 제한 충돌, 반영 지연,
가격·권한 미확인, 확정되지 않은 활동은 차단한다. 미표시는 순액 증거가 아니다.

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
  "amend": [
    "owner",
    "partial",
    "scope",
    "incidents",
    "exception",
    "month",
    "daily",
    "stage",
    "sol_cap",
    "astra_cap",
    "duration",
    "adopt"
  ],
  "anchor": "AI-Chem-S4-Sol-S2-317-once-v1",
  "contract": "3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635",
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
  "default": "STRICT",
  "external_bill": "NOT_VERIFIED",
  "facts": [
    "custody",
    "access",
    "exclusive",
    "attribution",
    "pricing",
    "month",
    "since_export",
    "unchanged",
    "rights",
    "funds",
    "terms",
    "extras"
  ],
  "grant_seconds": 1800,
  "inputs": [
    2048,
    2560,
    3072
  ],
  "live_dispatch": "HOLD",
  "matrix": "6350048c539aace771973b73a9b006aa5d730b51a3cee7fceee53de11a5ecd02",
  "min_issue": 1344,
  "min_run": 1044,
  "notice": "5e3c06c5aab170bd8c5ddb01a26c103d708911d22f3664213235723ca9ea4103",
  "observation_seconds": 3600,
  "operational_budget": 0,
  "output": 1024,
  "paid": 21718000,
  "parent": "a216fe7fa124e52e69a06ff11eab7f1f1fe4150b",
  "parent_policy": "c17e2b41b0a81801d99dc71fc15ade6c4b07f6a6653bf1b7e4cce1f182c8a381",
  "parent_text": "f0d1ec0eaa12e8bf27300d753da1e87d517850b0ef48623870f7f57e8660d509",
  "pending": 125440000,
  "previous": {
    "astra": 360000000,
    "campaign": 5000000000,
    "daily": 500000000,
    "month": 500000000,
    "request": 204800000,
    "sol": 90000000,
    "stage": 500000000
  },
  "proposed": {
    "astra": 1049432000,
    "campaign": 5000000000,
    "daily": 1000000000,
    "month": 2000000000,
    "request": 204800000,
    "sol": 262246000,
    "stage": 691200000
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
  "s5": "FORECAST_ONLY",
  "session_seconds": 90,
  "stage": "S4",
  "status": "PROPOSED",
  "tree": "3a0055da979e92a09dcbb1e1fd8ada2b05a0e302",
  "version": "B3.18"
}
~~~
