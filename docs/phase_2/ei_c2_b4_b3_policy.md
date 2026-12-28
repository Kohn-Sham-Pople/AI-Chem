# EI §7.2 개인 S2 G4 잔여 위험 개정안 B4-B3

제안 상태(PROPOSED), 기본 비활성. STRICT가 기본이며 독립 검증 경로와 B2 개인 경로는 그대로 유지한다.
아래 JSON 전문이 규범값이다. 이 문서와 JSON, 상속 문서 쌍 및 기존 계약 원본의 해시를 검증한다.

B4-A의 §7.2 최대 비용 미확인 예외와 B2 개인 관측 규칙을 함께 선택하는 이 경로에서만,
공급자 보증 부재로 남은 cache, failure, extras의 B2 필수 입증 조건을 항목별 수용으로 대체할 수 있다.
결정 ②에서 공급자 상한 위험은 반드시 별도로 선택한다. 미확인 사실은 UNKNOWN, 상한은 UNVERIFIED로 남는다.
반증·다른 조건·근거 손상·기간 이탈은 수용할 수 없다. G는 표준 단기 공개 요율 중 할인 없는 최대 쓰기 비용을
고정 요청에 적용한 내부 예약이다. 실제 과금 상한을 보장하지 않는다.

기존 11개 관측, 강제 프로젝트 한도, 가격·계정 대조, 여섯 결정, 고정 입력과 모델 순서,
1시간 이내 관측, 잔여 시간 31초 이상, 모든 내부 한도와 원장 검증을 유지한다.
동일 설치의 전용 프로젝트에서 S2 G4 한 번에 한한다. S1과 다른 단계에 효력이 없다.
발급 시작 후 최대 900초, 관측·한도·근거 만료 중 빠른 시각까지다. 거절·철회·변경·초과·노출 미확정 시
후속 전송을 중단한다. 재시도, 자동 해제, 승인 재사용은 금지한다. 전송된 비용은 철회로 취소되지 않는다.

```json
{
  "id": "EI-7.2-S2-G4-personal-residual-v1",
  "status": "PROPOSED",
  "active": false,
  "default": "STRICT",
  "inherits": "c6c825d61374ab55bd34ebbacebf4a54c30fad82dfe97af89ccca29125ad290f",
  "inherits_text": "856b6074b3a181f14ea08f9dd02f7f167437b56de7ca473bc6240a127958c9e5",
  "matrix": "266dba99803e9621e8040a76ba95799cc7dc0f849e834ba906f1186bedb57b3e",
  "stage": "S2",
  "case": "G4",
  "campaigns": 1,
  "approval_seconds": 900,
  "provider_bound": "UNVERIFIED",
  "replaces": "B2_REQUIRED_PROVIDER_TERMS_FOR_ABSENCE_ONLY",
  "individual_choices": ["provider_bound", "cache", "failure", "extras"],
  "disproof": "HOLD",
  "withdrawal": "STOP_NO_RETRY",
  "reservation": "MAX_SHORT_STANDARD_NO_DISCOUNT",
  "scenario_s2_nusd": {"C": 60823900, "F": 147763200, "G": 284160000, "I": 170496000, "J": 26022748000},
  "review_date_utc": "2026-12-28",
  "public_pages": {
    "pricing": "573ea3ecadba5aab7a73c5cb2c931d8c9474685fe7ae76e978cf410ce03ffe9e",
    "cache": "23bfe36ea2b0b383473c2366137c5576e84e3e5742186a62e64d42369d8e93b1",
    "tokens": "5dd88ef7f3fbebc4234b7d58b207392257515fef5e5ede92a7f34390aad2902e",
    "reference": "0131d191d421715fbead52a4b910a619d13d211a75171d0b6ba4959801e94097",
    "projects": "0927e4ab43391c874bb4307aa9c9595508aac035f3b69c30cef7ea2fe155a1f8"
  }
}
```
