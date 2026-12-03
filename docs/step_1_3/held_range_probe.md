# One held mpi_32 range observation

Use this procedure on the submission master for the existing collection `admission-hm9j3nzx`. Job 39368 and the node134 script/direct tokens remain available for their original purpose.

**Check whether a submission is possible first.** Every new field qsub, including one placed on user hold at creation, requires in-scope, reviewed RQS and Dialect proofs. The current Dialect validator replays a pending variable-range witness. A draft with only fixed-size evidence cannot authorize the job that would provide its first such witness. If that is the only proof available, stop at the read-only check. The option for an authentic archived pair below can close the review without submitting a job. If neither source exists, the rehearsal remains blocked.

## Check on the master

Use Bash in the updated branch checkout and the existing operator shell with the deployed master Python, its SQLite extension path, and the authoritative offline Controller config. Use the same state and lock roots, cluster epoch and owner as the existing rehearsal. Keep other account submitters and cron idle for the probe, and use the updated fence-aware code for all Controller processes.

```bash
umask 077
export REPO="$(pwd -P)"
: "${AI_CHEM_PY:?deployed master Python}" "${SUBMIT_CONFIG:?existing offline field config}"
export AI_CHEM_PY SUBMIT_CONFIG
export PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}"
export RANGE_BASE="$HOME/AI-Chem-runtime/evidence/step1-3-d/admission-hm9j3nzx"
probe() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/held_range_probe.py" "$@"; }
probe check
```

Exit zero means the helper verified the original capture, cleanup client and both prerequisite proof files. Admission is performed again at dispatch. A `STOP` or nonzero exit requires resolving the reported condition. To use an independently archived pending pair on this cluster and epoch, verify its collection provenance and run the following with the original raw files. This only reads records and writes a new review candidate. Continue at **Attach and resume** if successful.

```bash
read -r -p 'Archived owner qstat XML absolute path: ' xml
read -r -p 'Matching pending qstat -j output absolute path: ' detail
probe attach --pair "$xml" "$detail"
```

## Submit once, only following a successful check and operator authorization

The probe uses a separate token and an exclusive fence in the existing Controller lock root. `prepare` creates a new private sibling directory. If that plan already exists, use `probe plan` to inspect it. Never recreate the directory or remove a fence to retry.

```bash
probe check && probe prepare && probe plan
```

Inspect the printed complete argv. It includes `-clear -terse -h -b y -shell n`, `-r n`, `-q all.q@node134`, `-pe mpi_32 1-32`, and the job's full token name. Its sole binary operand is `/dev/null/ai-chem-held-range`. Linux cannot traverse the character device as a directory. No executable payload is provided. If the installed scheduler rejects the operand, retain that result. Keep the hold in place throughout.

Enter the one displayed probe token when ready. Only the following helper command submits. Running the printed qsub command separately would escape the Controller lock.

```bash
read -r -p 'Type the HELD RANGE token to submit once: ' probe_token
probe submit --confirm-token "$probe_token"
```

Under the shared lock this checks store integrity, pause state, existing field fences, both evidence gates, AR status and the outstanding-pilot limit. It takes a fresh all-state owner inventory with per-job detail and includes nonterminal Controller reservations. The fence records `S_seen + S_unseen + 32 <= 320` and the exact command before dispatch. A held job is charged the full upper bound. A lost response, ambiguous receipt or already-armed fence requires identity reconciliation by the operator. Keep all files, the hold and the fence. Never infer an ID from its order in a job list or resubmit an uncertain job.

## Capture, then remove the identified job while held

A successful submission prints the numeric ID and saves its receipt under `held-range-probe-v1`. Read the matching listing, user-hold view and detail while the job is still held.

```bash
probe_root="${RANGE_BASE%/*}/held-range-probe-v1"
cat "$probe_root/held-range.id" && echo
probe capture
```

The helper stores the raw stdout, stderr, timestamps, return statuses and argv for the configured client's `qstat -xml -s a -u OWNER`, `qstat -xml -s hu -u OWNER` and `qstat -j JOB_ID`. Both XML views must identify the acknowledged job in `hqw`. Detail must match its full name, owner, token, manifest, working directory and PE. The capture checks non-AR status and replays `pending_range_witness()` against the all-state XML and detail. Require the printed ID, literal range `1-32` and `charged_slots=32`; XML may show an urgency count. If visibility is delayed, repeat only the observation of the same held job. A capture failure leaves scientific and rehearsal acceptance pending.

Perform cleanup separately even if the witness failed. Re-enter the numeric ID from the acknowledged receipt. The helper repeats the hold and identity checks under lock immediately before issuing one plain `qdel JOB_ID`. The new deletion intent and the original fence remain on disk.

```bash
read -r -p 'Re-enter the acknowledged numeric held job ID for deletion: ' probe_id
probe delete --confirm-id "$probe_id"
```

After the exact-ID deletion acknowledgement, verify disappearance. This command only queries the scheduler and records the result locally.

```bash
probe finish
```

Completion requires absence of the ID and token name in the full owner inventory and the client's explicit C-locale “Following jobs do not exist” response for exactly that ID. The terminal receipt binds the verified removal to the original fence digest. If removal is still pending, run only `probe finish` again. A different, missing or ambiguous acknowledgement, changed identity, or a lost client response requires manual investigation with the original frozen records. Leave the fence in place. Accounting may never appear for a job deleted on initial hold.

## Attach and resume

1. Keep the printed `range-review-*/review.json`, its sibling `admission_capture.json`, the raw pair with its command provenance, and the entire original collector directory. The new index references the original pinned inventory, manual and client information and adds the independently pinned XML/detail pair. The original index and every existing token stay in place. For an actual probe, complete `probe finish` before resuming.
2. Give the reviewer the original and new indexes, the capture provenance, and the numeric range/identity result. In a **new** reviewed Dialect v2 file, set `source_records.admission_capture` to the exact `{path, sha256}` printed under `source_records_admission_capture`. Preserve the identity and AR source pins. Record genuine review of the selector coverage and upper-bound evidence with the actual decision and provenance. The helper's `PENDING` report supplies no approval. The independent RQS coverage review is also required.
3. From **Review and resume the existing pair**, use the exact config-pinning and proof-replay commands with those reviewed files, the authorized profile revision and the existing Controller roots. Restore `FIELD_ROOT`, `FIELD_SITE` and its original reviewed SHA. Continue using the existing `tokens.json`. [Admission review and resume](node134_admission_evidence.md#review-and-resume-the-existing-pair)
4. Run `field plan script` and follow the operator confirmation and `field collect script` commands there. Only successful script capture and verified rehearsal accounting (including expected script exit 73) permit the direct leg. Continue at **Build the production-format entry for this pair** using the original direct token, then `field plan direct`, operator-confirmed submission, `field collect direct` and `field compare`. If either fence already exists, reconcile that leg in place. Scientific execution remains PENDING. [Script and direct rehearsal commands](node134_field_rehearsal.md)
