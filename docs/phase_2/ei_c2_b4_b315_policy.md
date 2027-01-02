# EI-C2-B4-B3.15 · 독립 Astra U2 한 표본에 대한 제안

기본 STRICT. 이 문서와 아래 규범 JSON은 채택·지출 승인·발송 권한을 부여하지 않는다.

## 변경권과 최소 범위

- 원설계 AI_Chem_Phase_2_Early_Integration_v1.0.md의 운영자 고정 항목(88행)은 호출 예산을 운영자에게 둔다.
  §7.2는 상한 설정·선예약·대조와 미확정 보존을 요구한다. 마지막 우선순위 문단(389행)은 수치를 제안으로
  명시하고 변경 시 버전 상승과 계약·권한·회귀 재검증을 요구한다. 원본 JSON 도구 계약은 증액을 승인하지 않는다.
- docs/phase_2/ei_c2_b4_b38_policy.json의 ceilings_nusd.models[3] 및 B3.9 limits.models[3]은
  360000000이다. S2 내부정산 4952000과 두 개의 163840000 약정을 더한 332632000을 보존하고
  이번 163840000을 포함해 MODEL 결정으로 136472000만 증액한다.
- 같은 B3.8 ceilings_nusd.stage 및 B3.9 limits.stage는 500000000이다. B4-A의 단계 한도는 총액 안에 둔다.
  기존 S3 204800000 + 163840000 + 40960000 + 40960000에 이번 약정을 더해 STAGE 결정으로
  114400000만 증액한다. S2 포함 캠페인은 898560000이다. 다른 한도와 키 설정은 그대로 둔다.
- B3.14 정책의 적용 범위는 이미 끝났다. 이번 부속안은 개인 프로젝트 계약·두 상한 변경권과 지출권이 모두
  있는 소유자가 상위 제한과 충돌이 없을 때만 새로 채택할 수 있다. 어느 한 결정이라도 없으면 HOLD다.
  기존 권한·순위·다른 모델·다음 표본·S4에 효력이 없다.

## 독립 예외

B3.8 미결 제한과 B3.9 추가 평가 금지에 이번 한 건만 별도 제안한다. INCIDENTS로 네 미결 전액 유지,
EXCEPTION으로 §7.2와 B4-A의 공급자 최대액 미확인 보류에 이번 순차 내부 선예약 예외만 결정한다.
실제 청구 초과 가능성이 있다. 각 위험 동의·비용·실행 승인·최종 확인을 분리한다. 자동 해제와 재전송은 금지한다.
기존 7건 CSV 외 두 건은 B3.14 내부 기록으로만 입증된다. 추가 CSV가 없어도 최신 계정·키별 활동, 조정,
전용 사용, 표준 요율·무료 count 및 당월 순가용액을 직접 대조할 수 있으면 검토할 수 있다.
산술 일치나 미표시만으로는 부족하다. 외부 청구·귀속은 미검증으로 유지한다. 불명확·추가 사용·충돌은 HOLD다.

~~~json
{
  "id": "EI-S3-ASTRA-B3.15-v1",
  "parent": "d2a372a7643531df1d53c4cb7368add56d014ae0",
  "tree": "c58a59bc6d074100442b4f03fabfe2f2756d5233",
  "policy": "9e8e3e15d8f2378b983d28eb14293a956db1f19e6030ea754551cc43578ff1fb",
  "text": "c6be1bf20b5b3e4e78c80c6d1e59078e606856b5b00f4f0f9e9e2206062a18f7",
  "status": "PROPOSED",
  "active": false,
  "default": "STRICT",
  "operational_budget": 0,
  "provider_bound": "UNVERIFIED",
  "external_bill": "NOT_VERIFIED",
  "live_dispatch": "HOLD",
  "model": "gpt-6.3-astra",
  "rule": "U2-ASTRA-2",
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
  "proposal": {
    "model": 496472000,
    "stage": 614400000
  },
  "increments": {
    "LIMIT_MODEL": 136472000,
    "LIMIT_STAGE": 114400000
  },
  "previous_model": 332632000,
  "previous_stage": 450560000,
  "campaign": 898560000,
  "pending": 125440000,
  "settled": 9814000,
  "exposure": 135254000,
  "released": 0,
  "reserve": 163840000,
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
    "model",
    "stage",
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
  "notice": "85994ad193af15fb56097470c6c801df95ae701689d071d4c3b5b20a3fba51e1",
  "anchor": "AI-Chem-S3-Astra-U2-315-once-v1",
  "expiry": "FIRST_OF_OBSERVATION_900S_KST_DAY_REVOCATION_STOP_END"
}
~~~
