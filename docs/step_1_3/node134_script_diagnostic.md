# Job 39612 recovery and node134 script diagnostic v2

**Step 1-3-D is PENDING.** Job 39612 ran the v1 ordinary-script leg. Its output contained the payload prints and zero `FIELD_V1` records. Its accounting reported `failed=0`, `exit_status=0` and `ru_wallclock=0`; v1 required exit 73. The execd spool for that job is gone. The 4,989 matching accounting records (198 on node134) all reported zero. They have no independent shell exit measurements from which to infer how OGE handled nonzero status.

This procedure submits **one non-scientific ordinary script** with a new identity. It reuses the reviewed RQS, Dialect and Job 39368 site pins. It needs the v1 script fence, successful qsub response, numeric ID, original logs and original bundle. Keep other submission paths idle during reconciliation and dispatch. Existing research jobs can continue running. Use the account and repository deployment from the v1 run.

For the completed diagnostic Job 39639, reuse its final collection in the [direct-entry waitpid rehearsal](node134_direct_wait.md).

## Setup and plan on the master

Run from the AI-Chem checkout in Bash. Restore `AI_CHEM_PY`, `SUBMIT_CONFIG` and the previously recorded `FIELD_SITE_SHA256` from the v1 session. Use the same deployed Python and inherited extension path. Keep these evidence directories private because the shell sample contains its initial environment.

```bash
set -eu
set -o pipefail
umask 077
test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
test -z "$(git status --porcelain)"
git fetch origin refs/heads/codex/step1-3-submission
git merge --ff-only FETCH_HEAD
git rev-parse HEAD
export REPO="$(pwd -P)"
: "${AI_CHEM_PY:?set the absolute path to the deployed Python 3.9.19}"
: "${SUBMIT_CONFIG:?set the same offline config used for job 39612}"
: "${FIELD_SITE_SHA256:?restore the recorded v1 site pin}"
export AI_CHEM_PY SUBMIT_CONFIG FIELD_SITE_SHA256
export FIELD_ROOT="${FIELD_ROOT:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1}"
export FIELD_SITE="${FIELD_SITE:-$FIELD_ROOT/site.json}"
export PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}"
DIAG_ROOT="$(dirname "$FIELD_ROOT")/handoff-node134-script-diagnostic-v2"
diag() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/field_diagnostic.py" "$@"; }
test "$(cat "$FIELD_ROOT/script.id")" = 39612
if test ! -e "$DIAG_ROOT"; then diag setup; fi
diag plan
```

Verify the printed revision against the delivered commit. The printed argv must request `-clear -terse -b n -S /bin/bash`, `-r n`, `-q all.q@node134 -pe mpi_32 32`, an `ac_` name with the **new** token, the v2 bundle's hook and pinned Python, and the sole operand `./run.sh`. Review the exact output path and manifest. A partial setup, changed pin, uncertain prior job or existing diagnostic fence is a stop. Preserve all files.

## Submit once, only on the operator's decision

Use the same shell. Submit through the helper to bind the confirmed token to the fenced command. Running the printed qsub command separately would omit the Controller transaction.

```bash
read -r -p 'Type the displayed diagnostic token for one node134 job: ' confirmed_token
diag submit --confirm-token "$confirmed_token"
cat "$DIAG_ROOT/script-diagnostic-v2.id"
```

Under the authoritative Controller lock, the helper checks the original fence, qsub receipt, script token, site pin, approved proof pins and absence of a successful v1 receipt. It captures fresh `qacct -j 39612`, the complete owner inventory via `qstat -xml -s a -u OWNER` and the numeric `qstat -j 39612` response. It requires the exact non-AR, single-summary accounting identity and the reported zero exit, absence of the old ID and name from active inventory, and an unambiguous missing-job reply. It records **terminal, failed acceptance** in a new `reconciliation-*/result.json`.

The only exception to the ordinary field gate is this reconciled original script fence. Other field fences, Controller store integrity and outstanding intents, reviewed RQS and Dialect proofs, non-AR rules and fresh admission still apply. The upper-slot budget includes seen jobs, unseen reservations and 32 requested slots, with a cap of 320. The helper persists the new fence and command digest before consuming the one-use permit. A process loss, ambiguous qsub response or missing ID after fencing leaves the fence armed. Stop for read-only reconciliation in that case. Recreating a directory cannot rearm the account-wide fence.

## Collect after terminal accounting becomes visible

Use the same shell, or restore the setup variables and function above. Collection makes one read-only scheduler query per invocation. Each invocation writes a new private collection. It is safe to **repeat collection only** if accounting was delayed.

```bash
diag collect
```

The command prints its collection directory and JSON report. Exit 0 means the diagnostic measurements were collected and the two exit observations agree at 73. An absent startup hook can itself be a valid diagnostic finding. A rejected collection exits nonzero. In **either** case inspect the directory printed by the helper. To list all attempts, including after a nonzero exit in a shell using `set -e`, use a separate block from the checkout:

```bash
diag_root="$(dirname "${FIELD_ROOT:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1}")/handoff-node134-script-diagnostic-v2"
for attempt in "$diag_root"/collection-*; do
    test -d "$attempt" || continue
    printf '\n%s\n' "$attempt"
    cat "$attempt/qacct.stdout" "$attempt/qacct.stderr"
    if test -f "$attempt/result.json"; then
        "$AI_CHEM_PY" -m json.tool "$attempt/result.json"
    fi
done
```

`qacct.stdout`, `qacct.stderr` and the query status are saved before semantic checks. `joined.stdout` retains the captured payload stream. `digests.json` binds the collected files to the dispatch fence. If collection was interrupted, a later collection appends another directory. Raw missing/foreign/duplicate records, observer errors, unexpected spool, host, owner, allocation, wrapper, PATH, loader or descriptors require review. A shell marker cannot establish scheduler identity.

## Interpret the diagnostic

| Observation | Interpretation and decision |
|---|---|
| `exec_environment.BASH_ENV=ABSENT` and `shell_environment.BASH_ENV=ABSENT` | Both the initial environment sample and the payload report absence. The responsible filtering stage remains unknown. |
| `BASH_ENV=MATCH` in the payload and `startup_hook=UNOBSERVED` | The expected variable was visible. The pinned hook left no shell-local marker in this process. Inspect Bash flags, IDs and the initial environment. |
| `startup_hook=EXECUTED`, `startup_condition=NO_MATCH` | The hook ran in this PID. Its v1-style condition failed. Compare the recorded script operand with `JOB_SCRIPT` and the spool config. |
| `startup_hook=EXECUTED`, `startup_condition=MATCH` | The versioned startup hook reached its matching branch. This establishes the predicate outcome for this job. |
| Variable `DIFFERENT`, or exec and shell observations differ | Inspect both observations. Each comparison uses its own measurement time. `JOB_SCRIPT` is compared to the actual operand. |
| `observer=VERIFIED`, `observer_exit=0` | The payload explicitly invoked the observer as a child of the same Bash PID, after payload entry. Review allocation, descriptor, loader and environment checks independently. V1 sampled at its first-command DEBUG trap. |
| `observer=FAILED`, missing observer record, or unverified allocation | Retain the stream, observer return status, task identity and accounting. Resolve the individual issue before drawing an execution conclusion. |
| Terminal marker 73, EXIT trap 73, qacct 73, `failed=0`, empty issue list | Exit propagation agrees for this instrumented ordinary-script job. The direct handoff and scientific equivalence still need independent evidence. |
| Terminal marker or EXIT evidence 73, identity-verified qacct 0 | `DIAG_ACCOUNTING_EXIT_MISMATCH`. Preserve the raw response and payload records. Propagation between script, shepherd/PE and accounting remains unresolved. |
| Missing terminal or EXIT record, unverified qacct identity, duplicate or malformed records | The diagnostic is incomplete or inconsistent. The report includes independent dimensions that could still be established. |

The bundle includes a separate canonical manifest covering the fixed script, startup hook, observer adapter, unchanged v1 procfs sampler and a site-bound interpreter path. The interpreter is verified against the existing site pin. The hook sets a process-local Bash array; the payload reads it and the three variables without repairing the inherited environment. The observer uses isolated Python to sample its parent, including argv, credentials, descriptors, spool files, library mappings and complete initial environment. The payload separately reports observer status, waits five seconds, writes a terminal marker and preserves the actual status in an EXIT trap.

All records assume the existing single-user deployment trust model. Content pins support change detection; same-UID control of the account can alter user-owned code or evidence. This experiment neither reproduces the lost 39612 spool nor tests VASP. Every outcome leaves the v1 fence and scientific hold in place. The next decision is independent review of the observed discrepancy. There is no v1 success receipt, direct-leg transition or pilot authorization from this procedure.
