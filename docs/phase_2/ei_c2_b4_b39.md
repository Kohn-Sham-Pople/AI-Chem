# EI-C2-B4-B3.9 · S3 사고 검토와 미전송 Astra 평가

기본 STRICT, [부속 개정안](ei_c2_b4_b39_policy.md) PROPOSED·비활성, 운영 예산 0, 실전 HOLD.
[JSON](ei_c2_b4_b39_policy.json)과 Markdown의 동일 규범 블록, 파일 지문과 코드에서 재구성한
전체 값이 일치해야 한다. 오프라인 인수로 승인·선점·정산이 발생하지 않는다.

## 어디서 멈췄는가

B3.8 7e53fee76b9fbf2c32a3f2991d5e64535277c964의 s3_engine.Session.post는 응답 지문을
남기고 안전하게 디코딩한 다음 billing/usage 위치를 설정했다. billable은 응답에 **있는**
tools, tool_choice를 차례로 요청과 canonical 비교한 후에만 Usage.parse를 호출했다.
기준판에서 두 필드 생략과 정확한 일치는 통과하고 각각만 변경하거나 동시에 변경하면 모두
TOOL_ECHO가 됐다. 기존 Memory는 두 필드를 모두 생략했다. OBJECT는 마지막 위치의 자료형이다.
불일치는 적어도 한 곳이다. 객체 키 순서는 이미 무시했다. 어느 필드·추가 속성인지, 실제 사용량,
생성 완료·추가 요금·최종 청구는 원문 없이 결정할 수 없다. 지문으로 추론하지 않는다.

B3.8의 실제 원본은 Windows에만 있다. s39_incident.audit는 기존 설치의 source/parent/tree,
B3.6 인터프리터·SID·이력·계약·원장, Hotfix 세 파일, B3.8의 두 인수 영수증과 설치 ID를
s3_cli.archive_binding과 원래 검증기로 복원한다. 과거 승인 시각으로 preparation, claim,
grant, started, 별도 AI-Chem-S3-U2-once-v1의 모든 pin, 양쪽 파일 집합과 e000~007 순서를 검증한다.
첫 요청은 보존된 행렬의 바이트 길이와 count/create/common 지문, 561과 HTTP 200 두 건,
응답 지문과 count 영수증 지문, 최종 tip·grant·보고서 정규 바이트와 파일명을 대조한다.
요청 ID와 원응답이 없어 영수증 내부를 재산출할 수는 없다. 파일명 단서만으로 승인하지 않는다.
생성 시도는 2026-12-30 16:57:10 UTC, 응답·중단은 2초 후다. 재생 전후 파일 ID와 바이트 지문,
새 단계별 결속을 확인한다. 동일 권한자가 모든 사본을 교체하는 경우까지 방어하지는 못한다.
HOLD 보고서는 정상 보존 대상이다. 임의 후속 행·복사본·훼손·경쟁 변경은 차단한다.

S2 전송 4/4, 평가 3/4, 정답 2, PARTIAL이다. Luna 미결 2560000, Terra 604000 INTENT_FAIL,
Sol 1126000과 Astra 4952000 GRADED_PASS다. S3 Sol 1턴만 count와 생성 시도가 있었다.
로컬 도구·2턴·Astra 전송은 0, 두 평가 모두 UNAVAILABLE이다. S2 내부 정산 6682000과
두 미결 23040000을 합쳐 29722000 nUSD다. 이 중 S3 내부 정산 0은 무료라는 뜻이 아니다.
Luna CSV 106900은 별도 차감하지 않는다. 새 규칙으로 과거 비용을 확정하지 않는다.

## 공개 규격 대조

2026-12-30 17:03~17:06 UTC에 공개 문서와 스키마를 읽었다. 실제 응답 조회는 하지 않았다.

- [Function calling](https://developers.openai.com/api/docs/guides/function-calling)에서
  required와 특정 함수 강제는 다르다. Responses가 strict 생략 시 가능한 스키마를 정규화하려고
  해도 명시적 true의 echo와 같다고 보장하지 않는다. 인자와 실제 선택을 별도 검사한다.
- [Responses 생성](https://developers.openai.com/api/reference/resources/responses/methods/create),
  [공개 FunctionTool 타입](https://github.com/openai/openai-python/blob/main/src/openai/types/responses/function_tool.py),
  [도구 검색](https://developers.openai.com/api/docs/guides/tools-tool-search)에서 defer_loading은
  선택 boolean이다. true로 표시하지 않은 함수는 즉시 호출할 수 있다. 검색 도구가 전혀 없는 단일
  로컬 함수의 false 표현만 추가 대조한다. 특정 모델이 이를 반환했다고 판단하지 않는다.
- [Reasoning](https://developers.openai.com/api/docs/guides/reasoning)과 함수 호출 예시를 따라
  무상태 요청에서 암호화된 추론 항목과 함수 호출 순서를 그대로 유지한다. 결과 연결은 call_id다.
  공식 형식에 맞춰 별도로 구성한 함수 fixture는 실전 응답 캡처가 아니다.
- [가격](https://developers.openai.com/api/docs/pricing)과
  [입력 계산](https://help.openai.com/en/articles/4936856-understanding-and-counting-tokens)에서
  count 무료와 표준 단가를 재확인했다. [사용량·비용](https://help.openai.com/en/articles/10478918-reviewing-api-usage-and-costs)의
  일별 내보내기와 그룹화는 요청별 청구 증명이 아니다. 공급자 상한은 UNVERIFIED다.

|턴과 입력 표현|U2-ECHO-1 대조 기준|판정과 반례|
|---|---|---|
|1턴 단일 함수와 required|원래 도구 계약 전체와 동일|통과. 이름·순서·required·추가 속성·strict 변경, 강제 선택은 중단|
|1턴 동일 선언에 defer_loading=false만 추가|기대 표현에 해당 boolean만 추가해 비교|통과. true, 0, null, async, allowed_callers, 미지 필드는 중단|
|2턴 빈 배열과 none|원형 그대로|통과. 재호출과 도구 추가 금지|
|두 턴에서 필드 부재·null·다른 타입|각각 별도 진단|누락도 중단. B3.8 원장 재생은 그대로 유지|

s39_engine은 원본을 수정하지 않는다. 두 필드별 첫 차이, 시퀀스·턴·단계·버전·안전한 경로,
자료형·존재·개수만 응답 지문에 연결한다. 미지 키 이름을 표시하지 않는다. HTTP·요청 및 응답 ID,
모델·기본 서비스·텍스트·캐시·실제 tool_usage·출력 종류·Usage와 계수, 가격·예약을 검증한다.
불확실한 추가 비용, ID 충돌, 입력 불일치, 12시간 쓰기, 초과가 있으면 확인된 토큰 환산액은
reference로만 남기고 예약과 관측액 중 큰 쪽을 보류한다. 사용량 자체가 불명인 경우 예약을 유지한다.
완전한 근거의 cost는 구조·평가보다 먼저 한 번 기록한다. 그 뒤 echo 실패도 도구·후속 전송을 막는다.
본문·추론·식별자 원문은 기록하지 않는다. count와 생성의 공통 바이트, 첫 요청 지문, 매번 실제
단가, 같은 세션의 전체 history와 call_id 연결, 유일한 합성 get_available_resources 및 U2 채점을
다시 검사한다. 320에서 96을 뺀 224는 관측 차액이다. 미관측 예약과 실제 가용량은 불명이다.
tool_entry만 남으면 실행 확인 불가다. 비용 기록 전 중단은 보류, 기록 후 중단은 원장 재생,
미러가 불완전하면 검토 중단과 원본 보존이다. 어느 경우도 재전송하지 않는다.

## 내부 예산과 사용자 결정

표준 USD/백만 토큰 기준으로 입력·출력·읽기·30분 쓰기·12시간 쓰기 순이다.
Sol은 2/10/0.1/2.5/5, Astra는 8/40/0.4/10/20이다. 2048 입력 전체를 최고 쓰기 단가로,
추론 포함 출력 1024를 전액 잡는다. profiles.maximum으로 회당 20480000과 81920000 nUSD다.

|같은 달에 합산하는 경우|nUSD|월 설정 500000000 대비|
|---|---:|---:|
|S2 284160000과 Sol 미결 20480000만 이월한다고 가정하고 두 모델 신규 204800000|509440000|9440000 초과|
|같은 가정에 Astra 신규 163840000만 추가|468480000|31520000 여유|
|실제 정책으로 기존 S3 약정 전액 204800000을 유지하고 Astra만 추가|652800000|152800000 초과|

가정 두 건 모두 집행 근거로 쓸 수 없다. S3 grant는 전송 전에 이미 소모됐고 미전송분
184320000의 반환 근거가 없다. Sol 미결은 약정에 포함된다. 12월 신규 승인을 차단한다.
월은 관측값에서 계산하고 UTC 월초 12시부터 다음 월 14시간 전까지의 공통 구간 안에
관측 1시간 전체가 있어야 한다. 경계에 걸릴 과거 사용도 보수적으로 포함한다.
다음 달에도 캠페인 652800000, S3 단계 368640000, Astra 332632000, 과거 미결과 소모가 유지된다.
월 설정 증액이나 입력 절단은 없다. 실제 순액은 이력과 별도로 확인하며 중복 차감하지 않는다.
무활동 월에 설정과 다른 잔액은 재검토한다. 순액 항목 자체가 없을 때만 NOT_DISPLAYED와 별도 위험 결정이
가능하다. 대시·오류·불일치·부족은 중단한다. 실제 잔액과 최종 청구는 독립적으로 보장되지 않는다.

원래 계약의 선예약·상한 불명 보류, 기존 B3.8의 재발급·재시도 금지를 유지한다.
이전 승인에는 미전송 Astra에 대한 새 평가 권한이 없다. 개정안은 독립 사용자 결정이 모두 있을 때만
기존 미결 두 건을 계속 보류하고 상한 미확인 상태로 새 U2 한 건을 검토할 수 있게 한다.
Sol 새 평가는 비용 비교에만 있다. 복제, 2턴 복원, S4, 일반 승인으로의 전환은 없다.

## Windows 인수와 이후 검토

기존 LOCALAPPDATA 아래 B3.6 런타임과 원본 이력, Hotfix, B3.8의 소스·런타임과 anchor를 유지한다.
신규 AI-Chem-B4-B3-9-src에서 Invoke-B4B39Offline.ps1에 게시 커밋과 tree를 지정한다.
Windows PowerShell 5.1에서 기존 격리 Python으로 다음 다섯 프로세스를 순서대로 실행한다.
실패 시 원본을 고치거나 지우지 말고 표시된 단계와 사유를 확인한다. 같은 블록은 같은 결과만 재사용한다.

1. S3IncidentReview가 사고를 재생하고 신규 AI-Chem-B4-B3-9에 incident.json을 기록한다.
2. S3CompatibilityCheck는 오프라인 전용 임시 설치에서 평가 중단과 비용 보류를 구분한다.
3. S3FollowupPreflight는 월 비교와 정상 합성 HTTP 4, 도구 1, 정산 43008000을 검증한다.
4. ExportS3IncidentReport가 세 결과에 결속한 offline.json을 게시한다.
5. VerifyS3Receipt가 모든 결과를 독립 대조한다. 오프라인 PASS와 실전 HOLD가 함께 성립한다.

S3UsageCheck는 선택 사항이다. 별도 AI-Chem-S3-Sol-exports 폴더의 completions_usage_*.csv와
cost_*.csv 한 쌍만 대상으로 한다. UTC 12월 30일의 전용 프로젝트·키·Sol·표준·비배치·추가 소스 없는
일별 자료에서 요청 1, 입력 561과 토큰 구성을 대조한다. 기존 Luna 경로를 탐색하지 않는다.
자료 없음, 지연 가능성, 중복·집계 혼입, 키 불명, 소스·단가 범위 차이, 반올림, 조정과 별도 도구 항목은
구별해 검토한다. 일별 산술 일치로 요청 귀속을 증명하거나 미결을 해제하지 않는다.

실전 준비는 미확정이다. 다음은 인수 명령에서 호출하지 않는 독립 운영 경로다.
기존 B3.6 전용 Python의 -I -S -B -X utf8로 scripts/windows/s39_cli.py에 동작명과 B3.9 HEAD, tree만 전달한다.
AstraRefresh에서 현재 관측만 갱신하고 AstraReview로 검토한 뒤 AstraPractice에서 비표시 공개 대상 대조와
문구 연습을 한다. AstraIssue의 CLAIM 동의 직후 설치 외부 AI-Chem-S3-Astra-once-v1을 배타 생성한다.
이후 발효·예외·사건별 위험·계정·단가·예산·최종 승인은 각각 현장 동의가 필요하다.
최대 900초, 관측 만료, KST 자정 중 가장 이른 시점까지며 남은 HTTP마다 31초를 확보한다.
AstraRun은 시작과 함께 소모하고 공개 대상 재대조와 최종 확인 후 마지막 전용 비표시 입력만 허용한다.
AstraRevoke는 별도 창에서 중지한다. 취소·거절·만료·중단·오류·재설치도 소모를 되돌리지 않는다.
AstraReconcile과 ExportAstraReport는 새 원장의 실행 결과를 재생하고 별도로 내보낸다.
전송은 기존 격리 통로 한 곳만 사용한다. 오프라인 명령은 운영 키를 읽거나 이 경로를 열지 않는다.

## 검증 범위

기준판 JUnit의 환경별 ID에 test_b4_s3_followup.py를 더한다. EI 명시 제외 2건은 그대로 둔다.
이전 모듈의 프로세스 수명 감사 훅이 이후 비용·원장 시험과 시간 검사에 누적되지 않도록
각 Agent 모듈은 별도 pytest 프로세스로 실행한다. CPU 2개에서 두 작업을 병렬 실행하고 가상환경,
임시 파일, JUnit을 분리한다. 누락·중복·오류·실패·예상 밖 skip은 게시를 차단한다.
