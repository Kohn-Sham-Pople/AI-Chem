# S4 B3.19 신규 표본 정책안

S4는 관측과 과학적 결론의 구별, 적합한 조회와 세션 참조, 근거 인용을 평가한다.
기존 EI 계약이 호출 가능 함수를 턴별 하나로 제한한다. 라우팅 자체는 자유 선택 능력의 증거가 아니다.
모델이 함수와 대상, view, window, 참조와 결론을 직접 출력한다. 평가기는 값을 대입하거나 고치지 않는다.
B3.18과 달리 첫 페이지 limit 10과 최초 cursor null을 양 모델 공통 지시와 count에 명시한다.
정수 enum으로 바꾸면 원본 wire_tools와 Candidate.binding의 바이트 계약을 위반하므로 사후에 엄격히 검사한다.
[함수 호출 지침](https://developers.openai.com/api/docs/guides/function-calling)과
[Responses 명세](https://developers.openai.com/api/reference/resources/responses/methods/create)에 따라
strict는 구조를 제한한다. 의미 정답은 별도다. 닫힌 reasoning 항목만 앞에 허용하고 다음 입력에 그대로 전달한다.
마지막 단일 호출의 arguments 문자열만 검사한다. 마지막 턴은 단일 최종 답만 받는다.

기본 STRICT. 이전 개정과 권한은 만료 또는 소모된 채로 보존한다. previous는 B3.18의 비교 기준이다.
새로 확인한 변경권·신규 정책 채택·개별 한도·위험·예산·영구 선점·최종 전송 선택이 모두 필요하다.
이전 약정은 재사용하지 않는다. 일 약정은 10억 기준을 넘는 실제 부족액만 별도 동의로 올린다.
월 20억은 키 설정 확인 조건이다. 내부 잔여액은 실잔액 또는 공급자 보장이 아니다.
COST와 모든 안전 검증 후 첫 목록의 허용 enum 또는 범위 내 정수 오답만 별도 선택 시 실패로 마감하고
다음 독립 세션으로 진행한다. 나머지는 전체 중단한다. 자동 재전송·기존 미결 해제·순위·S5는 금지한다.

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
  "anchor": "AI-Chem-B4-B3-19-replacement-once",
  "automatic_retry": false,
  "continuation": "EXPLICIT_ONLY_FIRST_PAGE_ENUM_OR_LIMIT",
  "contract": "3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635",
  "daily": "MINIMUM_TODAY_ONLY",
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
    "issue",
    "replacement"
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
  "matrix": "895875b90a58f542e77e7b51ed66d6c3bf7a5d39c2845098259344d7a6224509",
  "min_issue": 1344,
  "min_run": 1044,
  "nonce": "WINDOW_AND_PAGE",
  "notice": "e300734c99b9303b822355882674ab482e0d5280a2c7f9410c194febf9f4e159",
  "observation_seconds": 3600,
  "operational_budget": 0,
  "output": 1024,
  "paid": 23370000,
  "parent": "76c34c1c07b8bb68651a3863e7f6ec0bc5ada138",
  "parent_policy": "d9c50d42b80bc6830d29edd4a452e9d9ab5841189e7d1e89b4bc939a7b49c664",
  "parent_text": "eeca9cca7a958e286337aa20045020745903396536d8377dbe0b3a7f309b11af",
  "pending": 125440000,
  "predecessor": "6ee0adeebaefea2491b1de7cdd483d15639e4c3bd6d83e33737e735c10b6d4c8",
  "previous": {
    "astra": 1049432000,
    "campaign": 5000000000,
    "daily": 1000000000,
    "month": 2000000000,
    "request": 204800000,
    "sol": 262246000,
    "stage": 691200000
  },
  "proposed": {
    "astra": 1602392000,
    "campaign": 5000000000,
    "daily": 1628160000,
    "month": 2000000000,
    "request": 204800000,
    "sol": 400486000,
    "stage": 1382400000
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
  "session_seconds": 90,
  "stage": "S4",
  "status": "PROPOSED",
  "tree": "bfdf81b3f9d1a7353f67543f3f627826b299f14c",
  "version": "B3.19"
}
~~~
