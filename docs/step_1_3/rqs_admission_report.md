# RQS evidence / Controller Admission separation report

This document records an earlier revision. For current site results and open gates, see [final HPC acceptance](final_hpc_acceptance.md).

Baseline: `db71e26309452eb5cf4223c3f954361435624f9b`.
Delivery branch: `codex/step1-3-submission`; no main changes.

## Behavior and migration

- Native OGE 6.2u7 RQS evidence v2 describes enabled, reviewed per-user
  cluster-wide hard running-slot cap 320, with pending_included=false.
- Controller policy conservative_all_active_v1 independently retains
  S_seen + S_unseen + S_requested <= 320 for all supported active states,
  including pending/held/error and unseen reservations. Admission records carry
  the policy ID and S_requested while retaining requested for existing readers.
- New dispatch requires both contracts. Legacy v1 evidence is rejected with
  RQS_MIGRATION_REQUIRED. There is no automatic conversion of approvals.
- Config/profile/DB schema versions stay 1. The new profile policy field is
  optional for reading immutable legacy profiles, required for new dispatch.
  Existing fenced identity recovery and no-resubmission behavior are preserved.
  Legacy unfenced pending intents remain blocked for explicit operational review.
- Public drafts keep live_enabled=false and incomplete evidence. No actual
  approval/evidence was generated or granted; synthetic fixtures are explicitly
  labeled as tests. No actual HPC Input/POTCAR was accessed, and no real
  qsub/VASP/MPI or Cron operation was performed.

## Verification

- Baseline before changes: **490 passed**, Python 3.12.14 (Cloud default).
- Final full suite: **591 passed, 0 failed, 0 skipped**, Python **3.9.19**,
  linked SQLite **3.46.0**, Cloud Linux. Step 1-2: 267; Step 1-3: 324.
- All original **490 test IDs** are still present and PASS; **101 new** cases:
  73 contract/accounting unit cases, 22 fake service/migration cases and six
  executions of the documented file-only revalidation command.
- Final run inherited conflicting synthetic SGE_ROOT/SGE_CELL values to verify
  test isolation. Real scheduler/process execution guards remain intact.
- Existing 24 unit/integration files are byte-identical to the baseline. No
  existing tests were removed or rewritten. Synthetic support was updated.
- service.py, store.py, sge.py, identity.py, reconcile.py, runner.py and receipts.py
  are byte-identical to the baseline. Dispatch Fence, CAS, command binding,
  token/identity recovery and duplicate submission prevention are unchanged.
- Schemas and drafts regenerate byte-identically in scratch storage;
  published/package contracts match. git diff --check passes.

Final suite command (AI_CHEM_PY names the isolated Python 3.9.19 interpreter):

```sh
SGE_ROOT=/SYNTHETIC/inherited_hpc_root SGE_CELL=synthetic_inherited_cell \
  PYTHONPATH=src:tests "$AI_CHEM_PY" -B tools/run_submission_acceptance.py
```

The committed [per-test evidence](evidence/cloud_synthetic.json),
[test log](evidence/cloud_synthetic.log) and
[acceptance matrix](acceptance_matrix.md) contain results and source digest.
S13-16 has 48 passing synthetic contract cases, while its actual local status
remains NOT_RUN. S13-15 and S13-17 actual local statuses also remain NOT_RUN.

## HPC revalidation and blockers

Follow [the migration and file-only procedure](rqs_admission_migration.md):

1. On CentOS 6.9 / Python 3.9.19 / linked SQLite 3.46.1, run
   tools/synthetic_smoke.py --require-target with -B and the full synthetic suite.
   The exact target combination was not available in Cloud.
2. Privately review native RQS scope, enabled rules, per-user expansion, effective
   first-match filters and exemptions/AR paths. Re-attest v2 only under local
   authorization. Public manuals and mocks do not verify the installed cluster.
3. Use a new explicit profile revision and new evidence pin. Keep live disabled;
   old live authorization does not cover the changed profile. Preserve original
   profiles/evidence/DB/receipts/fences for recovery. Unfenced legacy pending
   intents have no automatic migration/resubmission path.
4. Run the documented file-only RQS check and retained OGE pilot parser checks.
   Missing captures stay NOT_RUN. Revalidate effective -V/node127/defaults/JSV/
   Intel/MKL equivalence and durable local storage independently.
5. Actual bundle submission and Cron remain separately authorized operations.
   This change does not approve them or create actual acceptance evidence.

## Changed files

- `docs/step_1_3/acceptance_matrix.json`
- `docs/step_1_3/acceptance_matrix.md`
- `docs/step_1_3/evidence/cloud_synthetic.json`
- `docs/step_1_3/evidence/cloud_synthetic.log`
- `docs/step_1_3/implementation.md`
- `docs/step_1_3/known_limits.md`
- `docs/step_1_3/oge_6_2u7_fix_report.md`
- `docs/step_1_3/oge_6_2u7_parser_acceptance.md`
- `docs/step_1_3/rqs_admission_migration.md`
- `docs/step_1_3/rqs_admission_report.md`
- `docs/step_1_3/runbook.md`
- `schemas/submission_v1/config.json`
- `schemas/submission_v1/examples/config.draft.json`
- `schemas/submission_v1/examples/rqs.draft.json`
- `schemas/submission_v1/profile.json`
- `schemas/submission_v1/rqs.json`
- `src/ai_chem_input/submission/admission.py`
- `src/ai_chem_input/submission/preflight.py`
- `src/ai_chem_input/submission/schemas/config.json`
- `src/ai_chem_input/submission/schemas/profile.json`
- `src/ai_chem_input/submission/schemas/rqs.json`
- `tests/fixtures/sge_synthetic/rqs_running_v2.json`
- `tests/integration/submission/test_rqs_service.py`
- `tests/submission_support.py`
- `tests/unit/submission/test_rqs_admission.py`
- `tests/unit/submission/test_rqs_runbook.py`
- `tools/generate_submission_schemas.py`
- `tools/run_submission_acceptance.py`
