# B3.23 · S5 P1 대체 평가 한정 부속안

제안 상태이며 기본 STRICT, 예산 0, 송신 보류다. 아래 JSON 전체가 규범이다.
기존 위험 수용과 한도 예외는 만료된 것으로 본다. 기존 약정은 유지한다.
이번 두 표본의 실제 기간별 한도와 월 공제, 잔여 위험은 화면에서 각 조항을 확인하고
변경 권한과 근거가 있는 경우에만 A로 함께 채택한다. RUN 전에는 유료 발송하지 않는다.
첫 목록의 유효 범위 내 limit 단독 오답만 정산·안전 검증 후 실패로 기록하고
CONTINUE 선택 시 다음 모델로 진행한다. 잘못된 계획·미상·미정산·철회는 중단한다.
원장에 보존된 역할 검증 결과로 원문을 복원하거나 과거 표본을 재채점하지 않는다.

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
  "anchor": "AI-Chem-B4-B3-23-once",
  "case": "P1",
  "clauses": {
    "account": "\ub3d9\uc77c \uc804\uc6a9 \ud0a4 \ub2e8\ub3c5 \uc0ac\uc6a9. \uc6d4 \uac15\uc81c\uc561 \ubc18\uc601\u00b7\ud45c\uc2dc \uc81c\ud55c\u00b7\ub450 POST\u00b7\ub450 \ubaa8\ub378 \uad8c\ud55c\u00b7\uc790\uae08\u00b7\ubcf4\uad00 \uc870\uac74 \ud655\uc778",
    "activity": "\uae30\uc874 \ub0b4\uc5ed \ub300\uc870 \uc644\ub8cc. \ub2e8\uacc4 S2 \uc0dd\uc131 4 + S3 7 + S4 17 + \uae30\uc874 S5 2 \ubc0f \ubb34\ub8cc count \uc678 \ud65c\ub3d9\u00b7\uccad\uad6c \uc9c0\uc5f0\u00b7\uc815\uc815 \uc5c6\uc74c",
    "budget": "\ub0b4\ubd80 \uc608\uc57d USD 0.486400. \uc785\ub825 2048/2560/3072/3584 \ubc0f \ucd9c\ub825 1024\uc529. \uae30\uc874 \ub178\ucd9c \ud3ec\ud568 USD 0.717268",
    "decision": "A\ub85c \uc704 \uc0ac\uc2e4\u00b7\uc608\uc678\u00b7\uc704\ud5d8\u00b7\ube44\uc6a9\uc744 \ud568\uaed8 \ucc44\ud0dd. RUN \uc9c1\ud6c4 \uc77c\ud68c \uc120\uc810. \uc774\ud6c4 \uc911\ub2e8\ud574\ub3c4 \uc7ac\ubc1c\uae09 \uae08\uc9c0",
    "delegation": "\uac1c\uc778 \uacc4\uc57d\u00b7\uc9c0\ucd9c\u00b7\ud55c\ub3c4\u00b7\uc2dc\uac04\u00b7\uc77c\uad04 \uc2ec\uc758 \ubcc0\uacbd\uad8c \ubcf4\uc720, \uc0c1\uc704 \ubcc4\ub3c4 \uc2b9\uc778 \uc758\ubb34\ub098 \uae08\uc9c0 \uc5c6\uc74c",
    "evaluation": "\uc5ed\ud560\ubcc4 \ube44\uad50\ub9cc \ud5c8\uc6a9. \uc815\uc0b0\u00b7\uc548\uc804 \uac80\uc99d\ub41c \uccab limit \ub2e8\ub3c5 \uc624\ub2f5\ub9cc CONTINUE \uac00\ub2a5. \ubcf5\ud569\u00b7\ubbf8\uc0c1\u00b7\uc704\ud5d8\u00b7\uc2e4\ud328\ub294 HOLD",
    "limits": "\ud45c\uc2dc\ub41c \uc77c\u00b7\ubaa8\ub378\u00b7\uc6d4 \uac1c\uc815\uc561\uacfc S5 \ud55c\ub3c4\ub9cc \uc774\ubc88\uc5d0 \ucc44\ud0dd. \uc694\uccad\u00b7\ucea0\ud398\uc778 \ud55c\ub3c4 \uc720\uc9c0",
    "monthly": "\ud45c\uc2dc\ub41c \uc6d4 \uc0b0\uc2dd\ub9cc \ucc44\ud0dd. \uac19\uc740 \ud0a4\u00b7UTC \uc6d4 \uc644\uc804 \ubbf8\uc804\uc1a1\ub9cc PROVEN \ud5c8\uc6a9. \uc6d0\uc7a5 \ud574\uc81c\u00b7\ucc28\uc561 \uc7ac\uc0ac\uc6a9 0",
    "net": "\uc21c\uc561 \ubbf8\uc81c\uacf5\ub9cc UNKNOWN \ud5c8\uc6a9. \ud45c\uc2dc\ub41c \uacbd\uc6b0 \uc218\uc815 \ud544\uc218. \uc624\ub958\u00b7\ucda9\ub3cc\u00b7\ubbf8\ud655\uc778\uc740 \ucde8\uc18c",
    "prices": "\ud45c\uc900 \uae00\ub85c\ubc8c USD/\ubc31\ub9cc \uc785\ub825\u00b7\uc77d\uae30\u00b7\uc4f0\uae3030m/12h\u00b7\ucd9c\ub825 Sol 2/0.1/2.5/5/10, Astra 8/0.4/10/20/40",
    "prior": "B3.22 Sol \ubd80\ubd84 \uc2e4\ud589\u00b7Astra \ubbf8\uc2e4\ud589, \uc6d0\uc778 \ubbf8\uc0c1. \uc591\ucabd \uc57d\uc815 \uc804\uc561 S5 \ub204\uc801. \uc7ac\uc2b9\uc778\u00b7\uc7ac\uc1a1\uc2e0 \uc5c6\uc74c",
    "progression": "S2\u00b7S3 PARTIAL\uacfc S4 \ud63c\ud569 \uc120\uc815 4/4\ub9cc \uc778\uc815. \uacfc\uac70 \uc2e4\ud589\uad8c \uc804\ubd80 \uc18c\ubaa8, \ubbf8\uacb0 4\uac74 125440000 \uc720\uc9c0",
    "risk": "\uacc4\uc218 \ubb34\ub8cc, \uc9c0\uc5ed\u00b7\ubd80\uac00\u00b7\ub3c4\uad6c \ud560\uc99d \uc5c6\uc74c \ud655\uc778. \uc678\ubd80 \uc0c1\ud55c\u00b7\uccad\uad6c \ubbf8\uac80\uc99d, \uc9d1\ud589 \uc9c0\uc5f0\u00b7\uc2e4\uc81c \ucd08\uacfc \uc704\ud5d8 \uc218\uc6a9",
    "scope": "S5 P1 Sol \ub300\uccb4 \u2192 Astra \ucd5c\ucd08 \uac01 4\ud134 \uc720\ub8cc 1\ud68c. \ucd5c\ub300 HTTP 16, \uba54\ubaa8\ub9ac \ub3c4\uad6c 6. \uc774\uc804 \ub2e8\uacc4 0, \uc7ac\uc2dc\ub3c4 0, \uc2e4\uc81c \uc81c\ucd9c \uae08\uc9c0",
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
  "incident": [
    "6debdf1a27984e314cf38ae890e9e286b9bf6745b7c80e6bda1e784fe608378a",
    "88ebf74d65c671ce98ab7a4c21b7dd112c72027019b927cac74374ceb29f9877",
    "a1b9801c6f252ddedee96a68744605ddae2bf1d6057cb5737958118b2f63a225",
    "68e0d39ed170f898bbad3ae91a97fda5c66e0a3ecc0678798567da336f4d6a0c",
    "8c32f8370bb0d3a080fa4ffb5f73401b0c055c972fbabaefcb7e52fb50bc5d26"
  ],
  "inputs": [
    2048,
    2560,
    3072,
    3584
  ],
  "live_dispatch": "HOLD",
  "matrix": "660d392298184d5120dfd2202fb3e40a13dcbf7407dc70751b23e6772120f504",
  "min_issue": 1200,
  "min_run": 900,
  "network_seconds": 30,
  "next_stage": false,
  "observation": 3600,
  "operational_budget": 0,
  "output": 1024,
  "paid": 105428000,
  "parent": "6656611e17d5f73b71a204cbc6d5d3b71ddf4074",
  "parent_matrix": "68e0d39ed170f898bbad3ae91a97fda5c66e0a3ecc0678798567da336f4d6a0c",
  "parent_policy": "3708d11749bedee3076d7da20a0956ff7428d47f216afa5bee9508be13ef2d1b",
  "parent_text": "d613dd750c023f3fea32fcb9aff8c575f0c2d67fd359d4c110bf6091edcd6645",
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
    "astra": 3210072000,
    "campaign": 5000000000,
    "daily": 3637760000,
    "month": 3000000000,
    "request": 204800000,
    "sol": 802406000,
    "stage": 972800000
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
  "tree": "330b4ef29f2804274fa74edaf19139cd8e00577d",
  "ttl": 1800,
  "version": "B3.23"
}
~~~
