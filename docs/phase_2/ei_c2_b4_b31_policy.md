# §7.2 개인 연구용 S2 G4 전용 키 부속안 B4-B3.1

제안 상태다. 기본 STRICT와 별도인 선택 경로이며 이전 승인은 승계하지 않는다.
B3 조건 중 전용 프로젝트의 지출 설정이 명시적으로 보이지 않을 때만 프로젝트 강제 한도 요건을 아래 요건으로 대체한다.
조직 한도는 B2 판정을 유지하되 명시적 미표시도 허용한다. 두 미표시는 각각 출처와 관측 시각을 갖는 미확인 상태다.
관측된 한도 중 가장 엄격한 조건을 적용하며, 기존 제한을 숨기거나 미표시를 무제한으로 해석할 수 없다.

단독 사용자, 전용 프로젝트, 활성 전용 키 하나, 지정한 네 모델과 Restricted Responses Write가 필요하다.
UI 표시는 두 POST의 성공이나 비밀키의 귀속을 입증하지 않는다.
해당 월의 키 강제 한도 USD 0.50과 가용액 USD 0.50을 각각 입증한다.
가용액은 직접 확인하거나, 신규 미사용 프로젝트에서 같은 키의 사용액 0까지 확인한 경우에만 차감 계산한다.
잔액·이력 모순, 차단, 키 교체, 설정 변경, 집행 여부 미확인, 기간 경계 불명은 보류한다.

2026-12-28 UTC 확인한 [프로젝트 안내](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform)의
월간 키 한도 절과 [Spend limits](https://developers.openai.com/api/docs/guides/spend-limits)의 강제 한도 절을 적용한다.
달력 월 단위로 초기화되며 해당 키에만 적용된다. 다른 키의 소비를 막지 못하며 교체 키에는 다시 확인이 필요하다.
반영 지연으로 소액 초과가 가능하며 차단 시 429가 발생할 수 있다. 초기화 시간대가 명시되지 않아
UTC−12부터 UTC+14까지 모두 동일한 월인 구간만 허용한다. 이는 보수적 내부 기준이다.
내부 일회 예산은 월이 바뀌어도 복원되지 않는다. 키 한도와 내부 예약 어느 쪽도 공급자 청구 상한의 보증이 아니다.

B3의 6개 결정을 유지한다. 결정 ②에서 미검증 상한, 근거 없는 cache·failure·extras 각각과
키 범위·지연, 미표시인 각 층을 개별 수용해야 한다. 반증은 수용할 수 없다.
내부 한도와 예약법은 B3 그대로다. 발급 후 900초, 관측 만료, 적용 기간 종료 중 가장 이른 시각까지
1회만 유효하다. 전송 직전에 동일 대상과 변경 없음을 확인한다. 철회·기한 경과·조건 변경·첫 오류에서 정지한다.
미확정 노출과 초과분을 보존하며 자동 재시도, 키 대체, S1 재전송, 후속 단계 사용은 금지한다.

```json
{
  "id": "EI-7.2-S2-G4-key-v1",
  "status": "PROPOSED",
  "active": false,
  "default": "STRICT",
  "inherits": "523f7cb44983baca5bf0a97e9398ef45ad8382aa3faab6ab3582afc148ee9b9d",
  "inherits_text": "de5733bd8650d3fa30f816fee5c03468967ca78d47ee42340a1d5aa55fd1e5bd",
  "stage": "S2",
  "case": "G4",
  "campaigns": 1,
  "matrix": "266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e",
  "approval_seconds": 900,
  "provider_bound": "UNVERIFIED",
  "project": "SINGLE_ACTIVE_DEDICATED_KEY",
  "project_limit": "NOT_VISIBLE",
  "organization_limit": "B2_OR_NOT_VISIBLE",
  "hidden_limit_verification": "UNKNOWN",
  "access": "FOUR_RESTRICTED_RESPONSES_WRITE",
  "key_mode": "ENFORCED",
  "month": "CALENDAR_INTERSECTION_UTC_MINUS_12_TO_PLUS_14",
  "configured_nusd": 500000000,
  "minimum_remaining_nusd": 500000000,
  "balance_basis": ["REMAINING", "ZERO_USAGE"],
  "risk_order": ["provider_bound", "cache", "failure", "extras", "key_scope", "key_delay", "organization_limit", "project_limit"],
  "withdrawal": "STOP_NO_RETRY",
  "changes": "HOLD",
  "termination": "ONE_USE_EXPIRY_WITHDRAWAL_OR_FIRST_ERROR",
  "sources_utc": "2026-12-28",
  "source_html_sha256": {
    "projects": "4da0d8fd6f8a26c240059203ef2fdde40bf81a3d5c03c793cb46c93a4f6a79d2",
    "spend_limits": "3b804cdd13906dedfdbb393a94f1883eca1134958ac9296209af50935a1ee248"
  }
}
```
