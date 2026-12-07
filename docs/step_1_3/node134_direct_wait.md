# node134 direct-entry waitpid rehearsal

For the accepted Job 39669 inventory and an existing candidate with the Job 39639 working directory, resume at [Direct Wait candidate correction](node134_candidate_correction.md).

After the structured permission failure in Job 39663, use the [runtime permission recovery procedure](node134_permission_recovery.md).

For the deployed account with failed Job 39657, use the [versioned loader recovery procedure](node134_bootstrap_recovery.md). It resumes the existing v3 identity.

**Step 1-3-D is PENDING.** Run one fixed, non-scientific direct-entry job on node134. Its Bash script observes its own process and deliberately exits 73. This measures the missing boundary between the Bash process and its immediate parent. Job 39639 supplies the ordinary-script reference, so this procedure needs no further ordinary-script submission.

## What the historical jobs establish

| Evidence | Supported conclusion | Limit |
|---|---|---|
| 39612, ordinary script | Payload output was present, v1 observer count was zero, accounting reported failed 0 and exit 0. | V1 acceptance failed. No startup operand or independent exit receipt survived. |
| 39639, ordinary script, collection-t4bm3lfs | The explicit observer verified the actual payload shell, allocation, job identity, exec environment, descriptors, wrapper and loader measurements. The startup hook executed and recorded NO_MATCH. At payload entry JOB_SCRIPT matched the operand. | Startup-time $0 was never captured. The EXIT trap saw 73 and qacct recorded 0 after five seconds. The parent’s wait status remains unknown. |
| Bash 4.1.2(2) master reproduction | During startup the master reported /bin/bash for $0, then the script operand during payload execution. The v1 predicate can therefore miss the payload. | This explains the timing difference. The exact string in either historical node job remains unknown. |

The legacy Bash behavior is consistent with upstream change `6c84d09c19ece08acc22753083165dad5945e1d9`, “make $0 available to non-interactive shell startup files.” V3 retains both observations. The startup hook saves its PID, job identity, actual operand, JOB_SCRIPT presence and value, and its predicate decision in a shell-local array. Only the explicit payload observer emits the record. Collection checks its PID against both the startup marker and the native parent’s child PID, and checks its PPID against the native supervisor. A PE startup shell cannot supply that record. Explicit observation occurs inside the payload, after startup. V1 attempted a pre-first-command DEBUG trap.

The new reference.json replays the saved v2 collection against its hashes and both original fences. It records the ordinary-script accounting discrepancy for this cluster epoch, owner, OGE version, queue, node, PE and slot count. The original rejected result.json and both fences remain authoritative historical evidence. The site finding changes no production exit or approval rule.

If v3 setup is complete and the reviewed external Python pins are missing, resume at the [node134 bootstrap acquisition procedure](node134_bootstrap_inventory.md). It uses the existing token and reference and ends at the v3 plan.

## Setup on the HPC master

Use Bash in the AI-Chem checkout. Restore the same deployed master Python, offline config, original site pin and reviewed node bootstrap pin list. The latter is the private JSON array of external Python and runtime dependency pins described in the [node134 build procedure](node134_field_rehearsal.md). Use the previously successful CentOS 6.9 static compiler environment and matching glibc 2.12 library search paths. Keep the evidence directory private; it includes the job environment. Existing scientific jobs can continue. Keep other submission paths idle during admission and dispatch.

```bash
set -eu
set -o pipefail
umask 077
test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
git fetch origin refs/heads/codex/step1-3-submission
git merge --ff-only FETCH_HEAD
git rev-parse HEAD
git diff --quiet HEAD -- src tools/boundary
export REPO="$(pwd -P)"
: "${AI_CHEM_PY:?restore the deployed master Python 3.9.19 absolute path}"
: "${SUBMIT_CONFIG:?restore the offline config used for Job 39639}"
: "${FIELD_SITE_SHA256:?restore the previously recorded site pin}"
: "${FIELD_BOOTSTRAP_PINS:?set the absolute path to the reviewed external node bootstrap pin list}"
export AI_CHEM_PY SUBMIT_CONFIG FIELD_SITE_SHA256 FIELD_BOOTSTRAP_PINS
export FIELD_ROOT="${FIELD_ROOT:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1}"
export FIELD_SITE="${FIELD_SITE:-$FIELD_ROOT/site.json}"
export PYTHONPATH="$REPO/src:$HOME/apps/phase1_pyext${PYTHONPATH:+:$PYTHONPATH}"
WAIT_ROOT="$(dirname "$FIELD_ROOT")/handoff-node134-direct-wait-v3"
export NODE_SOURCE="$WAIT_ROOT/release/src"
waitfield() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/direct_wait.py" "$@"; }
test "$(cat "$FIELD_ROOT/script.id")" = 39612
test "$(cat "$(dirname "$FIELD_ROOT")/handoff-node134-script-diagnostic-v2/script-diagnostic-v2.id")" = 39639
"$AI_CHEM_PY" -B -c 'import sqlite3,sys; assert sys.version_info[:3]==(3,9,19) and sqlite3.sqlite_version=="3.46.1"'
if test ! -e "$WAIT_ROOT"; then waitfield setup; fi
cat "$WAIT_ROOT/reference.json"
```

Compare HEAD with the delivered commit. For a fresh release, run the following in the same shell. On resume retain completed artifacts and restore the recorded policy and entry hashes. If setup or a build stopped partway, inspect its files before proceeding. Never regenerate a token or replace a fenced release.

```bash
export FIELD_POLICY="$WAIT_ROOT/policy.candidate.json"
export FIELD_ENTRY="$WAIT_ROOT/build/ai-chem-handoff"
if test ! -e "$WAIT_ROOT/release"; then
    mkdir "$WAIT_ROOT/release"
    git archive HEAD src | tar -x -C "$WAIT_ROOT/release"
fi
if test ! -e "$FIELD_POLICY"; then waitfield candidate; fi
"$AI_CHEM_PY" -m json.tool "$FIELD_POLICY" | less
sha256sum "$FIELD_POLICY"
read -r -p 'Reviewed v3 policy SHA256: ' FIELD_POLICY_SHA256
export FIELD_POLICY_SHA256
if test ! -e "$FIELD_ENTRY"; then
    (set -C; "$AI_CHEM_PY" -B "$REPO/tools/boundary/build_handoff_header.py" \
        --policy "$FIELD_POLICY" --sha256 "$FIELD_POLICY_SHA256" > "$WAIT_ROOT/build/handoff_release.h")
    cc -std=c99 -Wall -Wextra -Werror -static -I "$WAIT_ROOT/build" \
        "$REPO/tools/boundary/handoff.c" -o "$FIELD_ENTRY"
fi
readelf -lW "$FIELD_ENTRY"
sha256sum "$FIELD_ENTRY"
read -r -p 'Reviewed static native entry SHA256: ' FIELD_ENTRY_SHA256
export FIELD_ENTRY_SHA256
waitfield plan
```

Check the source tree, Python/bootstrap inventory, wrapper, loader/cache, shell and library pins against the real site records. Check the complete fixed environment and ordered PATH. For SGE_O_WORKDIR observed equal to the ordinary submission cwd, the candidate substitutes the exact new bundle cwd. Compare the actual ELF program headers and plan. The helper checks for a fully static executable, the canonical entry path and digest. The plan must show `-clear -terse -b y -shell n`, `-q all.q@node134 -pe mpi_32 32`, the new output path and token, the entry, and exactly five arguments (entry hash, policy path, policy hash, token, manifest hash).

## Dispatch and collection

Only the operator runs this block, once, after inspecting the plan.

```bash
read -r -p 'Type the displayed v3 token for this one direct-entry rehearsal: ' confirmed
waitfield submit --confirm-token "$confirmed"
cat "$WAIT_ROOT/direct-wait-v3.id"
```

Under the shared Controller lock the helper requires fresh terminal accounting and unambiguous absence from active owner inventory and numeric job detail for **both** 39612 and 39639. It checks the other fences, Controller reservations, reviewed RQS and Dialect, non-AR status and the 320-slot budget including these 32 slots. It records the exact command and durable one-use fence before dispatch. Any uncertainty after fencing stops resubmission. Preserve all receipts and fences, including after a crash.

After terminal accounting is available, use the same shell and pins:

```bash
waitfield collect
```

Collection prints the private collection directory and report. A nonzero return can itself be the expected field finding. If `set -e` ended the session, restore the setup variables to inspect the files. Each collection saves raw qacct stdout, stderr and query status before classification. It retains available node measurement and joined stdout, the validated raw exit receipt, and an exact per-dimension comparison to 39639 when both samples are available. Use the original logs for any partial or malformed receipt. Delayed qacct permits another **collection only**.

| Field result | Interpretation |
|---|---|
| Verified scheduler identity, failed 0, parent EXIT_NONZERO 73, qacct 73, verified payload and no issues | The bounded experiment measured the intended nonzero exit and accounting agreed for this job. |
| Parent 73 with accounting 0, or parent 0 with accounting nonzero | The report preserves both values and records MISMATCH. A zero on either side cannot override disagreement. |
| Parent EXIT_ZERO | Bash exited normally with zero. This rehearsal required 73, so collection rejects the unexpected outcome. |
| SIGNALED | The parent reaped a child terminated by the recorded signal. Numeric accounting comparison is UNKNOWN. |
| SUPERVISOR_FAILURE, VALIDATOR_REJECTED, or UNMEASURED | Inspect the validator log, raw qacct and receipt files. Missing, partial, duplicate, stale or invalid receipts cannot establish an exit. |
| Infrastructure failed nonzero or unverified scheduler identity | Resolve the scheduler finding independently of any available child status. |

## Boundary and remaining acceptance requirements

The static entry still runs its isolated validation child and rechecks the allocation and pins. In the v3-only build it then forks Bash, preserving cwd, argv (`/bin/bash ./run.sh`), SGE environment vector, file descriptors, umask, resource limits and process group across the payload exec. A close-on-exec pipe reports exec failure. The entry retains its own PID and waits for the specific Bash child. Signal masks and exec disposition rules apply; a signal directed solely to the supervisor has different semantics from signaling the whole group. The immediate child requests SIGKILL on parent death. After roughly 60 seconds the supervisor kills and reaps the immediate child and reports measurement failure. Unexpected signal or supervisor failure returns 125 when publication succeeds; the receipt carries the independent classification. MPI was never launched by this experiment.

Receipt publication uses exclusive creation of a private partial file, file fsync, hard link to the final name without replacement, directory fsync, partial-file removal and a second directory fsync. The shared evidence filesystem must support those operations. The receipt binds the job, token, entry, manifest, policy, measurement, allocation digests, parent and child PIDs, raw wait word and decoded value. User-owned pins detect accidental changes under the single-account trust model. A malicious process with the same UID can tamper with user-owned evidence.

Remaining review work:

1. Verify the node134 direct-mode spool, five arguments, startup and payload observations, process identity and exit receipt against fresh terminal accounting.
2. Review the two raw payload-entry samples and ordinary-comparison.json. Account explicitly for the different operand, PID hierarchy, timing, cwd, full ordered PATH, descriptors, signals, limits and execution environment. Equality of job-specific suffixes provides no equivalence proof.
3. Establish the required launcher and library resolution at the actual d-shell and MPI boundaries, including any material agent invocation, signal delivery, descendant cleanup and exit propagation. Job 39343 already establishes a single-node 32-rank launch and agent selection. The wait rehearsal measures one Bash child only.
4. Independently review any proposed site-specific scientific acceptance contract and the remaining scientific execution and pilot gates. Both historical jobs retain failed acceptance. No result here produces a terminal acceptance receipt for v1/v2 or authorizes a VASP pilot.
