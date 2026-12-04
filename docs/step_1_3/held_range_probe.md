# One held mpi_32 range observation

Use this procedure on the submission master for the existing collection `admission-hm9j3nzx`. Job 39368 and the node134 script/direct tokens remain available for their original purpose.

The acquisition authority covers **one initially user-held, non-executable job**. It requires a genuine RQS v3 review, a separately authorized window with exclusive control of submissions, and fresh independent admission under the existing Controller lock. The pending Dialect draft supplies no authority. The original script/direct rehearsal still requires its reviewed Dialect proof.

## Complete interactive procedure

Read the review conditions below first. From the **existing repository root** on the HPC master, in the operator's Bash terminal with the deployed `AI_CHEM_PY`, inherited extension path and authoritative `SUBMIT_CONFIG`, paste this block. The driver pauses for genuine review and separate confirmations for submission and deletion. It prints the candidate evidence pin. Run it again to resume an acknowledged job or verify an accepted deletion. Keep the private evidence directory in place.

```bash
(
  set -eu
  test "$(git rev-parse --abbrev-ref HEAD)" = codex/step1-3-submission
  git pull --ff-only origin codex/step1-3-submission
  : "${AI_CHEM_PY:?deployed master Python}" "${SUBMIT_CONFIG:?existing offline config}"
  export AI_CHEM_PY SUBMIT_CONFIG
  bash tools/boundary/held_range_operator.sh
)
```

The individual commands below describe the same procedure and allow read-only checks or cleanup to be resumed separately. Choose one route for the existing probe token.

## Prepare the existing probe on the master

Use Bash in the existing checkout with the deployed master Python, its SQLite extension path and the authoritative **offline** Controller config. Keep the original cluster/epoch, owner, state and lock roots. Running VASP jobs can continue. Pause new submissions from all other account paths, including delayed and automated submitters, throughout observation and dispatch. The lock serializes cooperating Controllers. Another same-account session could issue raw qsub or release a user hold outside the tool. The diagnostic operand is intrinsically non-executable on Linux, and the tool provides no release operation. If exclusive use or complete visibility is uncertain, stop here.

```bash
test "$(git rev-parse --abbrev-ref HEAD)" = codex/step1-3-submission
git pull --ff-only origin codex/step1-3-submission
umask 077
export REPO="$(pwd -P)"
: "${AI_CHEM_PY:?deployed master Python}" "${SUBMIT_CONFIG:?existing offline config}"
export AI_CHEM_PY SUBMIT_CONFIG
export PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}"
export RANGE_BASE="$HOME/AI-Chem-runtime/evidence/step1-3-d/admission-hm9j3nzx"
probe_root="${RANGE_BASE%/*}/held-range-probe-v1"
probe() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/held_range_probe.py" "$@"; }
if [[ ! -e "$probe_root" ]]; then probe prepare; fi
probe plan
```

Reuse an existing plan exactly as found. A partial directory, spent fence or ambiguous receipt requires reconciliation. The separate probe token leaves the original node134 script/direct tokens in place. For this procedure use `bootstrap-check` and `bootstrap-submit`; the older `check` and `submit` operations still require a full reviewed Dialect.

## Request a real, one-use authorization

Obtain the independently reviewed RQS v3 file and SHA-256 from its reviewer. For a queue-restricted rule the proof must cover this owner and the independently captured complete queue list. The helper replays the approved proof and its pinned sources. Passing the source check on an unsigned RQS draft is insufficient. The RQS pin is supplied separately so the original config and registered profile stay byte-identical.

```bash
read -r -p 'Reviewed RQS v3 absolute path: ' rqs
read -r -p 'Reviewed RQS SHA-256: ' rqs_sha
request=$(mktemp "$probe_root/acquisition-request.XXXXXXXX")
probe bootstrap-request --rqs "$rqs" "$rqs_sha" > "$request" && cat "$request"
```

The output has `review: null`. Give this request, the original collector records and the site procedure to the person authorized by lab policy for this diagnostic. They must verify the following concrete conditions.

- The installed qstat manual or version-matched implementation establishes that the literal wildcard in `qstat -j '*'` selects qmaster job objects by job name regardless of running, pending, held, error or suspended state. The account can see **every one of its own jobs** by this route. Inspect the pinned installed client, manual, defaults and previously captured views. Verify that the resource view reports the PE request and actual granted slots, and that the direct qmaster detail exposes typed PE bounds, task status and AR ID. Empty example views alone cannot establish visibility.
- The site permits this bounded, read-only query of scheduler-visible jobs. Other users' detail may reach the client in memory. The audit retains command metadata and response hashes, plus this owner's verified identities, resource observations and charges. It discards raw wildcard details. If site privacy or access rules preclude the query, stop.
- The authoritative Controller roots are current, and this owner has an exclusive submission window. Issue a new authorization for `held_range_verified_inventory_v2` with the existing token. Earlier empty-account authorizations are scoped to their original operation; existing fences and deletion receipts remain valid for recovery. Queue, queue defaults, request files and site-side job verification/rewriting preserve the explicit non-AR command, initial user hold, binary operand and PE range. The submitted command starts with `-clear -terse -h -b y -shell n`, requests `-r n -hard -q all.q@node134 -pe mpi_32 1-32`, and its only operand is `/dev/null/ai-chem-held-range`. Linux cannot traverse the character device to execute a payload. An uncertain site policy blocks authorization.
- The named operator will retain the hold, perform the exact-ID deletion, then verify removal. No MPI or scientific launcher participates. The authorization expires within one hour and can authorize at most the existing, permanently fenced probe token.

If the review succeeds, the authorized person supplies a **separate** JSON file containing the request's exact `scope` and a `review` object with these five string fields:

| Field | Required value |
|---|---|
| `decision` | `authorize_one_held_range_probe` |
| `reviewer` | Actual authorized reviewer's identity |
| `basis` | Actual references and conclusions for the visibility, site rewrite, privacy and exclusive-window checks above |
| `start_utc`, `end_utc` | Actual authorized UTC window, formatted `YYYY-MM-DDTHH:MM:SSZ` |

Obtain the authorization digest through the lab's trusted review channel. A hash binds the reviewed bytes; reviewer authentication comes from that channel. The helper replays the reviewed scope including the profile, client, exact command, token, original inventory, cluster/epoch and RQS pin. There is no range-witness or Dialect-approval prerequisite.

## Check, then submit once

```bash
read -r -p 'Signed-off acquisition JSON absolute path: ' authorization
read -r -p 'Reviewer-supplied authorization SHA-256: ' authorization_sha
auth_args=(--authorization "$authorization" "$authorization_sha")
probe bootstrap-check "${auth_args[@]}"
```

Require exit zero and inspect the printed admission record. Eight verified running jobs requesting and consuming 32 slots each, with no outstanding reservation, give **256 seen + 0 unseen + 32 requested = 288/320**. The actual readings at dispatch decide admission.

Under the existing lock the helper brackets individual `qstat -j JOB_ID` reads with complete owner listings, XML resource listings (`qstat -xml -s a -u OWNER -r`) and the independent qmaster inventory. For each owner job it cross-checks ID, owner/UID, full name, submission time, PE and finite unit-step request against the typed qmaster record. It requires explicit qmaster `JB_ar=0`. Running jobs must have a single enrolled running task, a queue assignment, and a granted PE count matching the displayed allocation and within the requested range. Pending, held and error jobs must have no grant and are charged the upper bound even when the summary reports an urgency value. Running jobs also reserve their full request upper bound. Arrays, ambiguous rows, unknown states, changed job versions, inconsistent allocations, unavailable or stale observations stop the attempt.

Every nonterminal Controller reservation is charged independently of job names. The existing one-outstanding-pilot limit can therefore block the diagnostic even when the slot arithmetic fits. For eight owner jobs the nonempty path makes 15 bounded qstat queries. Both the query budget and the profile's existing snapshot-age limit must permit that sequence. A pre-fence failure can be rechecked in the same authorized window once the condition clears. Leave the scientific jobs running.


After a successful check, inspect `probe plan` again. Enter the token yourself. This is the only submission command in this procedure:

```bash
read -r -p 'Type the displayed HELD RANGE token to submit once: ' probe_token
probe bootstrap-submit "${auth_args[@]}" --confirm-token "$probe_token"
```

Submission repeats authorization and inventory under lock, records the fresh admission and arms the same permanent held-range fence before qsub. The earlier check cannot be replayed as a permit. Any ambiguous result after arming leaves the fence spent. Preserve the receipt and investigate by exact identity. A site rejection of the non-executable operand likewise gives no authority for a replacement job.

## Capture, then remove the identified job while held

A successful submission prints the numeric ID and saves its receipt under `held-range-probe-v1`. Read the matching listing, user-hold view and detail while the job is still held.

```bash
probe_root="${RANGE_BASE%/*}/held-range-probe-v1"
cat "$probe_root/held-range.id" && echo
probe capture
```

The helper stores the raw stdout, stderr, timestamps, return statuses and argv for the configured client's `qstat -xml -s a -u OWNER`, `qstat -xml -s hu -u OWNER` and `qstat -j JOB_ID`. Both XML views must identify the acknowledged job in `hqw`. Detail must match its full name, owner, token, manifest, working directory and PE. For a bootstrap receipt, capture also issues `qstat -xml -j JOB_ID` and requires the matching qmaster job number, full name, owner, submission time and explicit `JB_ar=0`. Ordinary text detail may omit AR. A missing, conflicting or nonzero qmaster AR value blocks the evidence. Cleanup can still remove a positively identified held probe after a failed evidence check. The capture checks non-AR status and replays `pending_range_witness()` against the all-state XML and detail. Require the printed ID, literal range `1-32` and `charged_slots=32`; XML may show an urgency count. If visibility is delayed, repeat only the observation of the same held job. A capture failure leaves scientific and rehearsal acceptance pending.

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

1. Keep the printed `range-review-*/review.json`, its sibling `admission_capture.json`, the raw pair with its command provenance, and the entire original collector directory. The new index references the original pinned inventory, manual and client information and adds the independently pinned XML/detail pair. The original index and every existing token stay in place. For a bootstrap capture the report also pins the one-use fence, user-hold view, explicit-AR qmaster object and command metadata in `acquisition_records`. Complete `probe finish` before resuming.
2. Give the reviewer the original and new indexes, the capture provenance, and the numeric range/identity result. In a **new** reviewed Dialect v2 file, set `source_records.admission_capture` to the exact `{path, sha256}` printed under `source_records_admission_capture`. Preserve the identity and AR source pins. Record genuine review of the selector coverage and upper-bound evidence with the actual decision and provenance. The helper's `PENDING` report supplies no approval. The independent RQS coverage review is also required.
3. From **Review and resume the existing pair**, use the exact config-pinning and proof-replay commands with those reviewed files, the authorized profile revision and the existing Controller roots. Restore `FIELD_ROOT`, `FIELD_SITE` and its original reviewed SHA. Continue using the existing `tokens.json`. [Admission review and resume](node134_admission_evidence.md#review-and-resume-the-existing-pair)
4. Run `field plan script` and follow the operator confirmation and `field collect script` commands there. Only successful script capture and verified rehearsal accounting (including expected script exit 73) permit the direct leg. Continue at **Build the production-format entry for this pair** using the original direct token, then `field plan direct`, operator-confirmed submission, `field collect direct` and `field compare`. If either fence already exists, reconcile that leg in place. Scientific execution remains PENDING. [Script and direct rehearsal commands](node134_field_rehearsal.md)
