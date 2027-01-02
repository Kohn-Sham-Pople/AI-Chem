# B3.22 개인 S5 P1 일회 심의 부속안

기본 STRICT, 미발효, 예산 0, 전송 HOLD. 설치, 게시, 합성 인수는 운영 동의가 아니다.
EI 원설계 §3.3, §7.2~3과 마지막 충돌 규칙의 버전별 실험 변경 범위에서만 심의한다.
상위 규정과 충돌하거나 변경·지출 권한이 불분명하면 중단한다. 필수 개별 동의를 대체할 수 없다.

- B2 S5의 P1만 두 모델에 적용한다. S2·S3 부분 완료, S4 혼합 선정 4/4, 미결 4건을 그대로 둔다.
  B3.21의 S5 보류와 B4-A의 공급자 상한 미확인 보류에는 이번 두 표본에 한해 예외가 필요하다.
  P1 결과를 등록·선정·순위·과학 승인이나 전 모델 통과로 승격하지 않는다.
- B3.8 한도로 복귀한 뒤 일·모델·월만 아래 한도 내에서 새로 심의한다. 일 기준은 최소 필요액 또는 기존 한도다.
  키 설정은 실제 확인한 2.50 또는 3.00만 적용한다. 총약정은 GROSS로 유지하며 PROVEN은 동일 월·키의
  입증된 완전 미전송분만 이번 월 판단에 한 번 제외한다. 기존 미결·약정·실행권·청구에는 변동이 없다.
- 기존 90초 및 만료된 S4 예외와 별개로 이번 송신 창은 세션당 300초다. 발급 시 최소 1200초,
  송신 시 남은 요청당 37.5초와 추가 300초를 확보한다. 관측 만료·KST 자정·철회가 우선이다.
- A는 아래 각 조항과 표시된 금액·계정·조건을 한 번에 직접 확인한 경우에만 허용한다.
  전용 키는 비표시로 한 번 받는다. RUN 직후 일회 선점하며 보류 후 재발급·재전송하지 않는다.
  CONTINUE에서도 정상 정산한 첫 페이지의 스키마 적합 단일 limit 오답만 실패로 기록하고 다음 모델로 넘어간다.
  순액 미제공은 실제 잔액 UNKNOWN이다. 미확인·변경·충돌은 취소한다.

~~~json
{
  "active": false,
  "allocations": [
    {
      "case": "P1",
      "model": "gpt-6.2-sol",
      "turns": [
        20480000,
        23040000,
        25600000,
        28160000
      ]
    },
    {
      "case": "P1",
      "model": "gpt-6.3-astra",
      "turns": [
        81920000,
        92160000,
        102400000,
        112640000
      ]
    }
  ],
  "anchor": "AI-Chem-B4-B3-22-once",
  "case": "P1",
  "clauses": {
    "account": "\ub3d9\uc77c \uc804\uc6a9 \ud0a4 \ub2e8\ub3c5 \uc0ac\uc6a9. \uc6d4 \uac15\uc81c\uc561 \ubc18\uc601\u00b7\ud45c\uc2dc \uc81c\ud55c\u00b7\ub450 POST\u00b7\ub450 \ubaa8\ub378 \uad8c\ud55c\u00b7\uc790\uae08\u00b7\ubcf4\uad00 \uc870\uac74 \ud655\uc778",
    "activity": "\uae30\uc874 \ub0b4\uc5ed \ub300\uc870 \uc644\ub8cc. \ub2e8\uacc4 S2 \uc0dd\uc131 4 + S3 7 + S4 17 \ubc0f \ubb34\ub8cc count \uc678 \ud65c\ub3d9\u00b7\uccad\uad6c \uc9c0\uc5f0\u00b7\uc815\uc815 \uc5c6\uc74c",
    "budget": "\ub0b4\ubd80 \uc608\uc57d USD 0.486400. \uc785\ub825 2048/2560/3072/3584 \ubc0f \ucd9c\ub825 1024\uc529. \uae30\uc874 \ub178\ucd9c \ud3ec\ud568 USD 0.708418",
    "decision": "A\ub85c \uc704 \uc0ac\uc2e4\u00b7\uc608\uc678\u00b7\uc704\ud5d8\u00b7\ube44\uc6a9\uc744 \ud568\uaed8 \ucc44\ud0dd. RUN \uc9c1\ud6c4 \uc77c\ud68c \uc120\uc810. \uc774\ud6c4 \uc911\ub2e8\ud574\ub3c4 \uc7ac\ubc1c\uae09 \uae08\uc9c0",
    "delegation": "\uac1c\uc778 \uacc4\uc57d\u00b7\uc9c0\ucd9c\u00b7\ud55c\ub3c4\u00b7\uc2dc\uac04\u00b7\uc77c\uad04 \uc2ec\uc758 \ubcc0\uacbd\uad8c \ubcf4\uc720, \uc0c1\uc704 \ubcc4\ub3c4 \uc2b9\uc778 \uc758\ubb34\ub098 \uae08\uc9c0 \uc5c6\uc74c",
    "limits": "\ud45c\uc2dc\ub41c \uc77c\u00b7\ubaa8\ub378\u00b7\uc6d4 \uac1c\uc815\uc561\uacfc S5 \ud55c\ub3c4\ub9cc \uc774\ubc88\uc5d0 \ucc44\ud0dd. \uc694\uccad\u00b7\ucea0\ud398\uc778 \ud55c\ub3c4 \uc720\uc9c0",
    "monthly": "\ud45c\uc2dc\ub41c \uc6d4 \uc0b0\uc2dd\ub9cc \ucc44\ud0dd. \uac19\uc740 \ud0a4\u00b7UTC \uc6d4 \uc644\uc804 \ubbf8\uc804\uc1a1\ub9cc PROVEN \ud5c8\uc6a9. \uc6d0\uc7a5 \ud574\uc81c\u00b7\ucc28\uc561 \uc7ac\uc0ac\uc6a9 0",
    "net": "\uc21c\uc561 \ubbf8\uc81c\uacf5\ub9cc UNKNOWN \ud5c8\uc6a9. \ud45c\uc2dc\ub41c \uacbd\uc6b0 \uc218\uc815 \ud544\uc218. \uc624\ub958\u00b7\ucda9\ub3cc\u00b7\ubbf8\ud655\uc778\uc740 \ucde8\uc18c",
    "prices": "\ud45c\uc900 \uae00\ub85c\ubc8c USD/\ubc31\ub9cc \uc785\ub825\u00b7\uc77d\uae30\u00b7\uc4f0\uae3030m/12h\u00b7\ucd9c\ub825 Sol 2/0.1/2.5/5/10, Astra 8/0.4/10/20/40",
    "progression": "S2\u00b7S3 PARTIAL\uacfc S4 \ud63c\ud569 \uc120\uc815 4/4\ub9cc \uc778\uc815. \uacfc\uac70 \uc2e4\ud589\uad8c \uc804\ubd80 \uc18c\ubaa8, \ubbf8\uacb0 4\uac74 125440000 \uc720\uc9c0",
    "risk": "\uacc4\uc218 \ubb34\ub8cc, \uc9c0\uc5ed\u00b7\ubd80\uac00\u00b7\ub3c4\uad6c \ud560\uc99d \uc5c6\uc74c \ud655\uc778. \uc678\ubd80 \uc0c1\ud55c\u00b7\uccad\uad6c \ubbf8\uac80\uc99d, \uc9d1\ud589 \uc9c0\uc5f0\u00b7\uc2e4\uc81c \ucd08\uacfc \uc704\ud5d8 \uc218\uc6a9",
    "scope": "S5 P1 Sol \u2192 Astra \uac01 4\ud134 \uc720\ub8cc 1\ud68c. \ucd5c\ub300 HTTP 16, \uba54\ubaa8\ub9ac \ub3c4\uad6c 6. \uc774\uc804 \ub2e8\uacc4 0, \uc7ac\uc2dc\ub3c4 0, \uc2e4\uc81c \uc81c\ucd9c \uae08\uc9c0",
    "time": "\uc1a1\uc2e0 \ucc3d 300\ucd08\uc529, \uc694\uccad 30\ucd08, \uad00\uce21 3600\ucd08, \ubc1c\uae09 \ucd5c\ub300 1800\ucd08. KST \uc790\uc815\u00b7\ucca0\ud68c\u00b7\ubcc0\uacbd \uc6b0\uc120"
  },
  "continuation": [
    "PAGE_LIMIT"
  ],
  "contract": "3f4c05c55543484eb856512021b856570d87043d94d8ea2859c6f1ae345d8635",
  "default": "STRICT",
  "defaults": {
    "balance": "NOT_DISPLAYED",
    "key": "2.50",
    "month": "PROVEN",
    "org": "NOT_VISIBLE",
    "project": "NOT_VISIBLE",
    "wrong": "CONTINUE"
  },
  "external_bill": "NOT_VERIFIED",
  "inputs": [
    2048,
    2560,
    3072,
    3584
  ],
  "live_dispatch": "HOLD",
  "matrix": "68e0d39ed170f898bbad3ae91a97fda5c66e0a3ecc0678798567da336f4d6a0c",
  "min_issue": 1200,
  "min_run": 900,
  "network_seconds": 30,
  "next_stage": false,
  "observation": 3600,
  "operational_budget": 0,
  "output": 1024,
  "paid": 96578000,
  "parent": "156a60169b4a469281749b884b3c7c8a24a36ee4",
  "parent_matrix": "5207b9320656008534d64454d1d8195ba03a21266cca20d054d2d3c4da89b6f6",
  "parent_policy": "ab527b5c486f483bca12cbe29af87634f813fbb33b983f1ea01837ca825ee963",
  "parent_text": "c82d01c49282626df2798c1ac7fecf35c59a2bbbbb6efb30e608e9b947a20e03",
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
  "proposed_maximum": {
    "astra": 2820952000,
    "campaign": 5000000000,
    "daily": 3151360000,
    "month": 3000000000,
    "request": 204800000,
    "sol": 705126000,
    "stage": 500000000
  },
  "provider_bound": "UNVERIFIED",
  "ranking": "HOLD",
  "rates": {
    "gpt-6.2-sol": "b0d026611115c47c19059ed958d2318cf718300a0812e2641daa738491482e39",
    "gpt-6.3-astra": "d7955099b98262a85a64ad5f4a109cf70c996fca671011f55801cfb324d17411"
  },
  "released": 0,
  "requests": 16,
  "reserve": 486400000,
  "retry": false,
  "s4": [
    "23b6e0ab27489212f628f65dac4af6a18276886710844bea2cff9fe3f9d6de8a",
    "5136bc05a3f51397dbe10f2b9603f025e3e922874bb1c4b7a8e4e3aef00cd655",
    "8c32f8370bb0d3a080fa4ffb5f73401b0c055c972fbabaefcb7e52fb50bc5d26",
    "a63c21bbb8704d03b83c6d5db1f7156a3caea699c801735e2b55b47b702caa2b"
  ],
  "session_seconds": 300,
  "stage": "S5",
  "status": "PROPOSED",
  "tools": 6,
  "tree": "6b77f61ff9e0d5fd0474ef7966bd0ba40df07789",
  "ttl": 1800,
  "version": "B3.22"
}
~~~
