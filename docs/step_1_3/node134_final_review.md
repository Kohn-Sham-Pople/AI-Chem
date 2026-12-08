# Node134 execution boundary review after Job 39682

**Decision.** The non-scientific Bash payload ran on node134 in all.q / mpi_32 with 32 slots. The validator reported MEASURED and the observer and receipt identify Bash PID 303280 as the child of supervisor PID 303277. The wait word 18688 (0x4900) decodes to a normal exit of 73. SGE reported failed=0 and exit_status=0. The only collection issue is WAIT_ACCOUNTING_DISAGREEMENT. Terminal absence was confirmed by the operator. The existing gate rejects acceptance and scientific execution remains PENDING.

The operator subsequently completed this replay on HPC. The [production candidate review](open_d_production.md) records the field disposition and the next master commands.

## Offline comparison

The evidence pins supplied for this review are in `tools/boundary/review_39682.py`. Run the command below on the master to produce the field-level report from the private raw records. The checkout contains the observers and validators. It does not contain the private captures. Numeric signal changes, descriptor flags/targets and the complete list of changed environment keys must come from replay.

| Dimension | Evidence-supported interpretation |
| --- | --- |
| shell, flags, limits, umask | Exact matches at the Bash observation point. Resource limits and mask describe this diagnostic shell. |
| pe_hostfile, machines | Exact captured contents. Same single-host allocation shape. |
| wrapper, wrapper_sha256, cache_sha256, loader, resolved_libraries, file_hashes | Exact for the measured files, paths and Bash closure. The scientific MPI and VASP chain has additional dependencies. |
| argv, zero | Inspect the exact NUL-delimited vectors and Bash operands. The ordinary script is spooled by SGE. The direct entry explicitly runs Bash with ./run.sh. The different operand is expected diagnostic implementation; extra arguments or login-shell semantics require individual review. |
| cwd, script_sha256 | The two verified bundles have different working directories and contain deliberately different diagnostic scripts. This is expected diagnostic implementation. Relative paths in a scientific launcher need separate validation. |
| path | Compare ordered components including empty and duplicate entries. Attribute a difference to the allocation only if the first element on each side equals its own job TMPDIR and every subsequent element matches in order. The native observer measured the wrapper and target. Any other search difference remains unresolved. |
| environment | Classify each changed key from the two exec-time records. Check exact allocation values, bundle paths, startup exports and job script identity. If the records show a SHELL change from /bin/bash to /bin/csh, a consumer of that variable sees a material change, even though the measured launcher selects Bash explicitly. Preserve order and presence. Unknown values stay private and unresolved. |
| fds | Compare descriptor numbers, types, targets, device/inode identity within each job, fdinfo flags, offsets, and stdout/stderr aliasing. Different per-job log files are expected; a different access mode, append behavior or standard-stream routing is material. On this legacy kernel, an unset O_CLOEXEC bit in fdinfo cannot independently establish the descriptor's FD_CLOEXEC state. Ancestry of extra descriptors and differences without a demonstrated explanation remain unresolved. |
| signals | Decode SigBlk, SigIgn and SigCgt bit by bit. A changed blocked, caught or ignored signal is a material difference in shell state *at sampling*. The records cannot identify handler functions, asynchronous delivery, or dispositions later installed by MPI or VASP. |
| startup (additional observation) | Job 39639 recorded hook execution, NO_MATCH, and a payload-stage JOB_SCRIPT match. Its hook-stage operand was not recorded. Job 39682 saved the startup operand, JOB_SCRIPT presence/value and predicate before recording the explicit payload operand. Replay prints both stages and checks the direct predicate. The diagnostics use different hooks. Neither a later payload value nor a different hook proves the cause of an earlier NO_MATCH. |

The replay verifies the six hashes, fenced command, recovered policy and transition, job/token/manifest, allocation file hashes and native entry digest. It checks the receipt against the live evidence copy and the private collection, validates the observer PID/PPID and account identity, and recomputes all 20 digest pairs from the raw captures. The ordinary joined stream has a historical whole-file pin. For the direct joined stream, the collector pinned the per-dimension hashes and report. Replay checks those pins, cross-checks both joined copies and reports the whole-file digest computed today. Only the exact expected 12/8 split passes. For differences the JSON exposes the field values or redacted presence, per-field classification and exact dimension hashes. “Material” describes an observable change in execution semantics. It does not establish a changed scientific result.

## Why the accounting cause remains open

The native source calls waitpid on its own immediate Bash child. After a normal exit it writes and publishes the receipt and returns the child value. Receipt publication precedes the final return, and failures on that path can themselves affect the supervisor result. Nobody independently waited on PID 303277 in the supplied application evidence. Neither qacct nor a PE stop message reconstructs that final OS wait status. Job 39639 supplies a second shell/accounting disagreement with shell instrumentation, but lacks an independent process receipt.

Inspect the `scheduler_records` section of the replay. It attempts only locally accessible paths, including the configured execd job directory and its parent spool's messages. An operator may supply an archived job directory or additional plain-text messages. The config of a retained job directory must match the config digest from the validator before its trace, error, usage, exit_status and pid are read. A messages excerpt is a search hit requiring attribution. Match the job/task, host, command, parent/child PIDs, step, time and units before inferring a status transition. The shepherd's own completion-state file and the job usage exit field can describe different things. Distinguish a Unix packed wait word from a decoded exit code. Evidence of the shepherd reaping PID 303277, its reported job status, the execd usage/job report and the qmaster accounting row could localize the first disagreement. An accounting row alone cannot. Missing, rotated, inaccessible, changing or ambiguous logs leave the cause unresolved. Master-side absence says nothing about node-local retention. No new job is needed to reproduce the mismatch.

## Proposed site policy v1 (review only)

Scope the proposal to this OGE 6.2u7 installation/epoch, node134, all.q, mpi_32, a single 32-slot allocation, the reviewed supervisor and receipt format, and a named command and bundle. Keep three independent records: (1) scheduler identity, allocation, presence/terminal status, failed and exit_status, (2) independently measured process termination, (3) application-specific result validation. Retain raw bytes and both reported exit values. Conditions can coexist; for instance, scheduler failure plus an unusable receipt must retain both findings.

| State | Minimum condition and disposition |
| --- | --- |
| MATCHING_SUCCESSFUL_TERMINATION | Authenticated terminal allocation, failed=0, normal bound child exit 0 and accounting exit 0. Process-level success only. Science awaits validation. |
| MATCHING_UNSUCCESSFUL_TERMINATION | Authenticated terminal allocation, failed=0 and matching normal nonzero exits. Process unsuccessful. A diagnostic with intentional 73 can meet *its diagnostic expectation* while recording nonzero termination. |
| ACCOUNTING_DISAGREEMENT | Two comparable, bound numeric results differ. Preserve both. Hold acceptance in either direction. 39682 has independent 73 and accounting 0. |
| INDEPENDENT_RECEIPT_INVALID_OR_MISSING | Missing, partial, duplicate, malformed, stale, mismatched pin/PID or inconsistent wait word. No trusted child exit. No fallback to scheduler zero. |
| SCHEDULER_EXECUTION_FAILURE | Authenticated scheduler failed field is nonzero or execution/allocation failure is documented. Retain any process evidence and hold. |
| UNRESOLVED_TERMINATION | Incomplete/ambiguous identity, pending accounting, missing terminal proof, timeout, supervisor failure or statuses without a validated common interpretation. For WIFSIGNALED keep the signal and raw word and record unsuccessful child termination; do not equate a signal to an arbitrary 128+N scheduler value. |
| SCIENTIFIC_VALIDATION_FAILURE | Required outputs missing, truncated, stale, mismatched, unconverged where required, or outside the approved physical/numerical criteria. Failure even with two zeros. Missing scientific review stays PENDING. |

Receipt eligibility includes exact owner, one private complete publication, unique job/task, fenced token and argv, entry/policy/manifest hashes, measurement and allocation hashes, observed executable and process/parent identities. Verify executable/script pins and phase, decode waitpid, and distinguish normal exit, signal and supervisor failure. For MPI also establish the status link through the launcher and ranks. A receipt for Bash alone does not measure VASP.

**Exception decision:** none enabled or approved. A possible later exception could acknowledge *this identified non-scientific exit-73 diagnostic* as demonstrating child-exit capture despite unreliable accounting. It would still record ACCOUNTING_DISAGREEMENT and could never turn a nonzero payload into scientific success. Any such decision needs a separate, versioned, explicitly operator-approved artifact binding the job, host, epoch, binaries, policy, fences, evidence digests, exact allowed purpose and expiry/revocation conditions. A production exception would require new production evidence and independent review. This proposal has no consumer in the dispatch path.

## CaCu(SeO3)2 single d-shell pilot decision

1. **Scientific identity.** Reconfirm the immutable d-shell bundle, original run.sh, structure, pseudopotential provenance and approved open_d_v1 inputs against the existing local pins. Verify the requested cell, SOC/noncollinear settings and numerical criteria against the reviewed protocol. Keep licensed inputs on site. Pin an isolated work directory and expected output manifest for this calculation ID.
2. **Production launcher.** The implemented native entry is digest-restricted to the rehearsal. A reviewed production handoff and Effective Execution evidence must cover the unchanged VASP script, cwd, explicit interpreter and environment. Resolve any relevant descriptor, signal, startup and ordered search-path differences from this replay. Account for the diagnostic's 60-second **immediate child** wait bound and its parent-death behavior; they do not establish production timeouts or process-group cleanup.
3. **MPI and termination.** Reuse Job 39343's 32 local hostname ranks and agent selection. Verify node134-specific executable, loader, MCA/plugin and library resolution for the actual mpirun/orterun, required helpers and vasp_ncl. Agent selection does not prove invocation. Trace how the unchanged script returns mpirun's status, including any trailing commands, pipelines or redirections. Require evidence for rank failure, launcher failure, termination by signal, cleanup of surviving ranks and interrupted receipts. If existing records cannot settle a specific gap, document exactly which behavior needs testing before proposing any bounded non-scientific test.
4. **Output and physics.** Before any pilot, define required fresh VASP outputs and end-of-run/convergence criteria for this calculation type. Bind files to this run, protect against stale restart/output files, and snapshot sizes and hashes after writers terminate. Verify the complete intended calculation, usable OUTCAR/vasprun.xml where expected, parameter echo, atom/species order, rank completion, finite energies, forces/stress and magnetic quantities as applicable. Compare with the approved reference/tolerances. A partial file, footer alone or zero return is insufficient.
5. **Operator decision.** Close the relevant runtime, accounting-policy and scientific validation blockers; obtain genuine profile, Effective Execution and single-pilot authorization. Keep the existing RQS/Dialect, non-AR, 320-slot admission (including reservations), lock, identity, idempotency and one-use fence. Existing historical fences remain intact; any future successor needs its own evidence-bound transition.
6. **Proposed pilot sequence, only after approval.** Dry-run the exact one-job profile; review host, PE, 32 slots, immutable bundle, walltime and output destination. Use one fresh identity under admission, no cron/retries. Reconcile scheduler lifecycle, bound launcher/rank termination and output integrity independently, then have the designated scientific reviewer apply the predeclared criteria. Hold on any unresolved layer. Today's disposition is PENDING.

## Master commands

From the pinned AI-Chem checkout in the working master Python 3.9.19 environment, run:

```bash
bash tools/boundary/review_39682.sh
```

The helper restores the Controller extension path, prompts for the existing config if needed, and prints the absolute path to the private review.json. It only publishes that name after successful replay. A STOP leaves a partial file in the new review directory. Open the printed path with `less`. Inspect `dimensions.signals`, `dimensions.fds`, `dimensions.environment`, `startup` and `scheduler_records`. Keep the report private; it contains paths and may include scheduler log excerpts.

If an already accessible archive contains a node134 job spool or additional plaintext execd/qmaster records, rerun **only the offline reader** with the applicable options. For example, for both sources:

```bash
read -r -p 'Existing archived node134 job directory for 39682.1: ' job_spool
read -r -p 'Existing readable plain-text scheduler messages path: ' messages
bash tools/boundary/review_39682.sh --node-spool "$job_spool" --messages "$messages"
```

Omit unavailable options; repeat `--messages` for another known record. The helper does not contact node134, execute qacct, arm a fence or update an approval. An excerpt alone never promotes the machine-readable accounting cause from UNRESOLVED; a reviewer must attribute the chain before recording a separate finding.
