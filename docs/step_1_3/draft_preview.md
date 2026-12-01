# 승인 전 Submission Config 검사

원본 `submission_d.identity-draft.json`의 승인 정보가 비어 있을 때는 `preview`를 사용한다. 입력은 원본 초안과 그 초안의 프로필 ID·revision을 참조하는 기존 요청이다. 검토자·시각·메모를 채우거나 새 revision을 만들 필요가 없다. 격리된 파일은 입력으로 지정하지 않는다.

리포지터리 루트에서 `AI_CHEM_PY`를 현장 Python 실행 파일로, `DRAFT_CONFIG`와 `SUBMIT_REQUEST`를 각각 원본 초안과 원본 요청의 절대경로로 지정한다.

```sh
PYTHONPATH=src "${AI_CHEM_PY:?}" -B -m ai_chem_input.submission preview \
  --config "${DRAFT_CONFIG:?}" --request "${SUBMIT_REQUEST:?}"
```

초안 전용 스키마는 `profile.approval`의 `reviewer`, `approved_at`, `note`가 모두 존재하고 값이 `null`이며 `profile.live_enabled`가 명시적으로 `false`일 때만 허용한다. 다른 프로필 필드와 요청에는 기존 검증을 적용한다. 명령은 파일을 읽고 결과 JSON 하나를 표준 출력에 쓴다. SQLite, 잠금, 제출 상태, 스케줄러 및 계산 실행기는 사용하지 않는다.

| 출력 필드 | 의미 |
|---|---|
| `schema_version`, `operation`, `state` | 버전 1, `preview`, `DRAFT_PREVIEW_VALID` 또는 `DRAFT_PREVIEW_INVALID` |
| `draft_schema`, `request_schema` | 두 입력을 독립적으로 검사한다. 초안 검사에는 명시적 PATH·SGE 포트 검증도 포함한다. |
| `profile_reference` | 요청에 지정된 프로필 ID와 revision을 초안과 대조한다. 실행 계정·클러스터의 실시간 상태는 검사 범위 밖이다. |
| `bundle_verification` | 요청이 가리키는 bundle의 경로, manifest 핀, 내용, stage, roots와 기존 실행 산출물 유무를 검사한다. |
| `execution_analysis` | `COMPLETE`, `FAIL`, `NOT_CHECKED` 중 하나다. 완료된 분석에도 blocker가 있을 수 있다. |
| `execution_changes`, `execution_blockers` | 분석이 완료되면 기존 제출 코드가 계산한 문자열 배열이다. 분석하지 못하면 두 값은 `null`이다. |
| `approval_status`, `dispatch_allowed` | 모든 preview 결과에서 각각 `PENDING`과 `false`다. |
| `issues` | 각 검사 실패의 `check`, `code`, `field`를 담은 배열이다. 필드를 특정할 수 없으면 `field`는 `null`이다. |

네 입력·참조·bundle 검사 상태는 `PASS`, `FAIL`, `NOT_CHECKED`로 표시한다. 앞 단계가 실패하면 의존하는 단계는 `NOT_CHECKED`다. [초안 입력 스키마](../../schemas/submission_v1/draft_config.json) · [출력 스키마](../../schemas/submission_v1/preview_result.json)

| 종료 코드 | 해석 |
|---|---|
| 0 | `DRAFT_PREVIEW_VALID`. 구조·참조·bundle 검사를 통과했고 실행 변경 분석을 완료했다. `execution_blockers`는 별도로 읽는다. |
| 2 | 입력 파일 또는 스키마 오류, live 활성화, 프로필 참조 불일치. 잘못된 명령 인수도 기존 CLI 사용 오류로 2를 반환한다. |
| 3 | bundle을 확인하지 못했거나 실행 변경 분석 자체를 완료할 수 없다. |

예를 들어 유효한 원본 bundle에 유효 실행 증거 핀이 없으면 분석 결과에 `EFFECTIVE_EXECUTION_UNVERIFIED`가 남는다. 핀된 측정에서 PATH 차이가 검출되면 `EXECUTION_ENV_MISMATCH`가 남는다. 빈 blocker 배열도 프로필 승인이나 라이브 제출 자격을 부여하지 않는다. 기존 운영용 `submit`, `submit --dry-run`과 acceptance 검사는 계속 운영 Config 스키마를 요구한다. RQS·Dialect·실시간 admission·dispatch fence는 preview 판정에 포함되지 않는다. d-shell의 PATH와 MPI 실행 체인 판정은 별도 근거가 필요하다. [MPI 실행 체인 검토](mpi_execution_chain.md)
