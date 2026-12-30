# EI-C2-B4-B3.7 · S2 종합 판정과 S3 진입 심사

## 변경 전 근거와 판정 범위

|근거|기존 동작|이번 오프라인 판정|
|---|---|---|
|src/ai_chem_input/early_integration의 계약 v1.0 및 contracts.py, ei_c2_b2.md 단계표·승인 범위|계약 지문 고정. S2 G4 다음 S3 U2. 모델·단계 순서 부분집합 표현 가능|계약에 S2 실패 또는 미정산 상태에서 전원 진행 의무, 선별 진행 허가, 자동 전환 근거가 없어 각각 UNKNOWN|
|smoke_policy.STAGES, Grant, S2Grant, smoke_store.History, smoke_report.reconcile|범용 범위와 전체 리허설 범위 구별. 유료 S2 경로는 S2로 고정. 체인·순서·비용 재생|기존 권한은 S3에 적용하지 않는다|
|B4-A 정책, B1 운영 분리, B2·B3·B3.1 개인 정책, B3.2 사고 보존, B3.3 정산, B3.4 잠정 A, B3.5 선점, B3.6 REMAINDER|위험·계정·키 예외는 해당 릴리스와 S2 범위. CSV 금액 일치는 정산 근거로 불충분|모든 기존 정책·원장 유지. 이 문서로 계약을 변경하거나 예외를 발효하지 않는다|
|scripts/windows/s2_actions.history와 capacity_book, persistence.marker·continuity, incident.replay, capacity.verified_run, remainder.audit|사고와 A 선점·소모 이력 및 설치 검증. Terra 오답 세부 enum 및 과거 안전 검사는 복구 불가|당시 시각으로 이력만 검증하고 승인 재사용·정산을 제공하지 않는다|
|s2.review, g4_review, History.verify_grade, remainder.summary, ExportS2Report|scope_complete와 all_correct는 Sol·Astra 두 모델. 과거 모델과 채점판이 다름|네 모델의 전송·채점·정산·외부 청구를 분리한다. 증거 PASS와 전체 PARTIAL, 실전 HOLD가 공존한다|

## B3.7 오프라인 판정 규칙

Windows 11, Windows PowerShell 5.1, 기존 B3.6 Python 3.12 격리 환경을 사용한다. 새 소스는 로컬 앱 데이터의 AI-Chem-B4-B3-7-src, 새 결과는 AI-Chem-B4-B3-7이다. 기존 소스·런타임·공유 사고 앵커·선택했던 원본 CSV를 제자리에 둔다. 이전 실행에서 별도 로컬 경로 변수를 썼다면 같은 세션 설정을 유지한다. 키, 캡처, 계정 입력, 재승인, 다운로드한 원장의 복사본은 요구하지 않는다.

1. 게시 보고의 PowerShell 블록을 한 번 실행한다. 원격 SHA와 로컬 소스·부모·트리를 대조한다. Invoke-B4B37Offline.ps1은 격리 Python 프로세스 두 개를 순서대로 실행한다. 15초마다 단계와 누적 초를 표시한다. 첫 프로세스 S2CampaignReview는 새 설치 파일 ID와 판정 지문만 review.json에 기록한다.
2. campaign_offline.replay는 이전 소스를 실행하지 않는다. 원래 SID·개인 ACL·파일 ID·DB INIT·지속성 영수증·이전 소스·계약·CSV 연결과 사고 앵커를 검사한다. Journal은 읽기 전용으로 열고 보조 파일이 있으면 중단한다. B3.6의 원래 tree와 코드 지문은 보관 이력 열람에만 사용한다. 현재 운영 진입점의 기존 부모 조건은 유지한다.
3. campaign_review.historical_run은 당시 발급·여섯 결정·관측 개정·두 모델별 선점·공통 소모·요율·예약·순서·채점 지문을 검증한다. 만료된 결정을 그 당시 시각에서 확인한다. 현재 권한을 만들지 않는다. 비용 정산과 외부 청구를 구분하고, 원문이 없는 Luna 실패 필드와 Terra 답을 재구성하지 않는다. Sol·Astra는 G4-clarification-v2의 아홉 검사와 응답 지문, 사용량, 원장 끝을 결속한다. 보관되지 않은 응답 원문 자체를 재채점할 수는 없다.
4. B3.6 reports/b2의 모든 s2-*.json에 대해 표준 직렬화, 파일명 digest, 이전 사건, 정책, 모의 레인, 설치 및 행렬을 확인한다. 최초 INIT 시점 빈 보고서와 최종 원장 재생 결과만 허용한다. 동일한 최종 관측은 한 번만 센다. 파일명 힌트나 수정 시각에 의존하지 않는다. 변경·누락·추가 요청이 있으면 검증 실패와 HOLD로 종료한다.
5. 두 번째 ExportS2CampaignReport 프로세스가 원장과 지문을 다시 대조한 뒤 S3Readiness를 포함해 실행한다. 전후 입력이 같을 때만 s2-campaign-b37.json을 같은 볼륨에서 덮어쓰기 없이 게시한다. offline-receipt.json이 있으면 재생 결과와 저장물 모두를 확인하고 기존 U2 성공 기록을 재사용한다. 같은 사용자가 모든 근거를 동시에 위조하는 경우나 최종 확인 이후의 변경까지 증명하지 않는다. 파일 충돌 시 덮어쓰지 않는다.
6. 실패 시 원래 파일을 보존한다. BUSY·ARCHIVE_CHANGED이면 쓰기 작업이 끝난 뒤 같은 블록을 실행한다. SOURCE_CHANGED·COMMIT은 체크아웃을, REPORT_*·TERMINAL_EXPORT_MISSING은 B3.6 공식 내보내기와 원장을, REPLAY_CHANGED·EXPORT_CONFLICT는 설치 ID와 두 실행 간 자료 변경을 읽기 전용으로 비교한다. 근거가 모호하면 중단한다. 설치 삭제·원장 초기화·재전송은 복구 수단이 아니다.

## 비식별 기준 사례

|모델|count / 생성|평가|내부 정산 nUSD|미확정 nUSD|
|---|---|---|---:|---:|
|Luna|349 / 응답 호환 실패|UNAVAILABLE|0|2560000|
|Terra|349 / 51 (추론 18 포함)|INTENT_FAIL|604000|0|
|Sol|408 / 31|GRADED_PASS|1126000|0|
|Astra|349 / 54|GRADED_PASS|4952000|0|

전체 8건 전송 종료, 3건 채점 가능, 2건 통과, 1건 오답, 1건 불가다. 전체 PARTIAL, 외부 청구 NOT_VERIFIED, 실전 HOLD다. Sol·Astra만 scope_complete와 all_correct가 참이고 6078000 nUSD다. 일·월 집계는 모델별 생성 SENDING 시각(KST), count 요금 0을 기준으로 한다. 캠페인 총액은 경계에서 초기화하지 않는다. 정산 6682000과 미확정 2560000의 합은 9242000이다. CSV 가정액 6788900은 정산액에 관측 106900을 한 번 더한 별도 시나리오다. 당시 보수적 차감 284160000과 S2 500000000 기준 차액 215840000은 환급이나 월 가용액, S3 예산이 아니다. 운영 코드가 이 예시 금액으로 검증을 대체하지 않는다.

## S3 결정 사항

두 안 모두 실전 허용 여부 UNKNOWN, 실행 자격 없음, 승인 및 예산 0이다. 한 문항으로 모델 순위나 일반 성능을 판단하지 않는다.

|가상 안|모의 HTTP / 도구|비교 한계와 필요한 결정|
|---|---|---|
|전 모델 U2|16 / 4|같은 대상 유지. Luna 미확정·평가 불가와 Terra 오답 상태에서 진행할 조건을 정해야 한다.|
|Sol·Astra만 U2|8 / 2|G4 통과 모델의 조건부 비교로 선택 편향이 생긴다. 모집단 변경, 부분집합 허용과 제외 사유를 별도로 정해야 한다.|

U2는 전체 모의 경로 한 번에서 후보 결과를 투영한다. 모델당 count와 생성 각 2회, get_available_resources 1회다. Stage와 Replica, Question, 원래 grade가 메모리 응답과 두 번째 요청 결속을 검사한다. 임시 오프라인 원장은 종료 시 제거한다. 관측 96, 상한 320, 차액 224이며 미관측 예약과 추가 가능 수량은 불명이다. G4 예외는 적용하지 않는다.

비용 검토에는 profiles.PRICE_VERSION의 2026-12-27 표준 참조표와 tariff_evidence의 기존 범위만 사용한다. 해당 요율·조건이 적용된다고 가정하면 각 턴별 count 요금 + 일반 입력 × 입력 단가 + 캐시 읽기 × 읽기 단가 + TTL별 쓰기 × 해당 단가 + 추론 포함 출력 × 출력 단가 + 추가 요금을 모델별로 합한다. 길이 구간과 두 번째 입력의 도구 결과·추론 문맥도 필요하다. 모의 토큰 수는 실측이 아니다. 실패 청구와 추가 비용, 과금 입력 상한, 실제 TTL 및 가격 적용 범위가 검증되지 않아 S3 보장 상한은 미확정이다.

먼저 단계 전이·대상·미정산 처리와 비용 정책을 결정해야 한다. 그 후에만 별도 S3 요청 행렬, 권한·예약·실패 중단 경계와 회귀시험을 설계할 수 있다. 이번 릴리스는 S3 운영 코드를 제공하지 않는다.

## 검증 범위

Cloud 시험은 기존 격리 B3.1 사고 및 B3.5·B3.6 원장을 합성하고 실제 재생·비용·채점 경로를 사용한다. Windows 실측 인수는 별도다. 집중 범위는 tests/agent_host/test_b4_campaign_review.py다. 전체 EI와 Agent는 B3.6 문서의 두 독립 수집 범위와 명시 제외를 유지하고 각각 기존 2493개와 1419개 ID에 새 파일의 ID만 추가한다. 별도 가상환경과 임시 경로, 캐시 비활성화 및 환경별 JUnit으로 확인한다.
