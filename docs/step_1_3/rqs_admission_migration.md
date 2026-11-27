# S13-16: native RQS evidence and Controller Admission policy

Baseline: db71e26309452eb5cf4223c3f954361435624f9b, with 490 existing tests.
Cloud work uses synthetic fixtures only. No real RQS evidence, authorization,
private scheduler capture, Input/POTCAR or actual qsub/VASP execution is supplied
or approved here. Keep live_enabled=false throughout this revalidation.

## Two independent contracts

| Contract | Guaranteed/checked quantity | Pending, held and error requests |
|---|---|---|
| OGE 6.2u7 RQS evidence v2 | Reviewed enabled hard per-user cluster-wide running-slot allocation cap of 320 | Not included merely because submitted/queued; pending_included=false |
| AI Chem conservative_all_active_v1 | S_seen + S_unseen + S_requested <= 320 before Controller dispatch | Counted at requested upper slots, even without a running allocation |

RQS is enforced when the scheduler chooses jobs to run. A full running budget
can leave an accepted job queued; it is not a bound on submitted jobs or pending
requested slots. See Oracle's [resource quota overview](https://docs.oracle.com/cd/E19957-01/820-0698/gekta/index.html).
For a per-user rule, the consumer expansion matters: `users {*}` is per user;
`users *` aggregates all users. An illustrative rule is
`limit users {*} to slots=320`; it is not a command to install or modify a rule.
Enabled sets, first matching rules and effective filters need review on the
actual site. These public references explain semantics, not local acceptance.

The [Grid Engine resource quota manual](https://gridengine.sourceforge.io/SGE/htmlman/htmlman5/sge_resource_quota.html)
also documents the Advance Reservation exclusion. The coverage_reviewed=true
attestation requires checking every submission path available to this owner,
including external/manual jobs, queue/host/PE/project filters, exclusions and AR.
Do not certify per_user_cluster_wide coverage if an owner can bypass the cap;
unresolved exemptions remain blockers. The Controller's fixed argv cannot request
AR, but this alone does not establish coverage for unrelated submitters.

Running slots describe scheduler allocation, not a new filter for XML state `r`.
The Controller never attempts to compute native RQS consumption from job states.
Its existing parser retains every supported active state, including transferring,
suspended, deleting and rerun states as well as qw/hqw/Eqw. Unknown states,
incomplete snapshots/resources, unsupported arrays and stale observations block.
S_seen covers all queues/jobs for the owner at requested upper slots; S_unseen
retains unobserved nonterminal controller reservations. Strong observed token
deduplication and candidate exclusion keep the candidate charge exactly once.
Admission records expose S_requested and retain the historical requested alias.

For example, 256 running slots plus 32 pending slots plus a 32-slot candidate
passes the Controller's 320 boundary. With 288 running plus 32 pending, that
candidate is blocked, although native RQS can accept queued work and keep running
allocations within 320. External submissions can race the Controller snapshot;
the Controller cannot guarantee a cluster-wide pending/requested-slot hard cap.
Native RQS, fresh snapshots and the single outstanding pilot limit all remain
necessary. The 32-slot request and one-way Dispatch Fence are unchanged.

## Schema and migration

The catalog stays under schemas/submission_v1 because config/profile/request and
the submission DB still use version 1. Only the independent rqs.json evidence
document advances to version 2; its packaged copy is identical. The v2 fields are:

- schema_version=2, kind=rqs, scheduler=OGE, scheduler_version=6.2u7;
- resource=slots, scope=per_user_cluster_wide, enforcement=hard;
- usage_basis=running_slots, hard_cap=320, pending_included=false;
- enabled=true and coverage_reviewed=true, backed by actual private review;
- exact cluster_id, cluster_epoch, owner and explicit reviewer/time/note.

Extra fields, missing/unknown values, other caps/scopes and pending_included=true
are rejected. Integrity pins and cluster/epoch/owner checks remain mandatory.
The separate profile field controller_admission_policy has the single allowed
value conservative_all_active_v1. It is optional only for loading old immutable
profiles during recovery; new dispatch and slot admission require it explicitly.
queue_pending_policy=single_job_pilot, max_outstanding_controller_runs=1 and
max_new_submissions=1 remain mandatory. The policy is not an RQS capability.

Migration deliberately requires re-attestation, not an automatic boolean flip:

1. Keep the controller disabled and operationally paused. Preserve existing DB,
   receipts, independent fence ledger, profiles, evidence bytes and hashes. Do
   not change cluster_epoch/state_epoch or delete identities to escape blockers.
2. Inspect existing private read-only RQS configuration/usage captures and the
   installed OGE 6.2u7 manual. If fresh read-only inventory is needed, an operator
   can use the locally approved qconf -srqsl/-srqs and qquota clients. Do not modify
   RQS, create ARs, or submit a load test. Review actual rule coverage as above.
   Retained pilot results alone do not establish this cap or pending coverage.
3. Use examples/rqs.draft.json as a **new incomplete draft** in private storage.
   It contains null review/confirmation fields and cannot validate. Do not copy
   the old approval or change its version/boolean in place. A local authorized
   reviewer must independently establish and attest the corrected native facts.
   This task does not grant that approval and creates no actual evidence.
4. Register a new explicit profile revision, with the new exact RQS path/hash
   and controller_admission_policy. Keep live_enabled=false; live_authorization
   must be null until separately authorized. An old authorization hash does not
   authorize the revised profile. Reuse other pins only if their exact scope and
   reviewed inputs still match. Never mutate a registered ID/revision.
5. Legacy v1 RQS evidence yields RQS_MIGRATION_REQUIRED before new intent creation,
   scheduler queries or a fence. Existing fenced/uncertain intents can still be
   reconciled with their original profile and identity; reconciliation does not
   reapprove evidence or issue a new qsub. Operational pause/live flags may remain
   disabled for reconciliation. Preserve old files for that recovery path.
6. An unfenced legacy pending intent cannot resume under obsolete evidence. A new
   revision cannot silently replace its pinned profile or allocate a duplicate
   run of the same physical/scientific identity. Leave it blocked for explicit
   operational review; no fence reset, token regeneration, DB surgery or automatic
   resubmission is implemented by this migration.

No SQL migration is needed: profile and admission records are JSON in existing
tables, with unchanged schema_meta/uniqueness/CAS rules. Historical admission
records remain readable and are not rewritten to claim the new policy.

## HPC revalidation without submission

On the approved local CentOS 6.9 / Python 3.9.19 / linked SQLite 3.46.1 runtime,
run the complete synthetic suite, including the preserved 490 test IDs:

```sh
PYTHONPATH=src:tests "$AI_CHEM_PY" -B tools/synthetic_smoke.py --require-target
```

Use the existing [OGE parser checks](oge_6_2u7_parser_acceptance.md) on retained
private pilot captures. Missing captures remain NOT_RUN; do not repeat a pilot.
After the separately reviewed migration, this file-only command verifies the
pinned RQS contract and policy selection. It reads only config/evidence, invokes
no scheduler/subprocess, opens no DB, creates no lock/receipt, and prints no private
paths/owners/raw configuration. PASS means the provided attestation validates;
it neither observes current RQS configuration nor grants approval.

```sh
PYTHONPATH=src "$AI_CHEM_PY" -B - "$SUBMIT_CONFIG" <<'PY'
import json, sys
from ai_chem_input.errors import InputError, require
from ai_chem_input.submission.preflight import load_config, proof
from ai_chem_input.submission.admission import CONTROLLER_ADMISSION_POLICY
report = dict(rqs_evidence_validation='FAIL', controller_admission='NOT_CHECKED',
              live_enabled=None, dispatch_allowed=False)
try:
    config, _ = load_config(sys.argv[1])
    p = config['profile']
    report['live_enabled'] = p['live_enabled']
    require(p['live_enabled'] is False, 'LIVE_MUST_REMAIN_DISABLED', exit_code=4)
    proof(p, 'scheduler_rqs_evidence', 'rqs')
    require(p.get('controller_admission_policy') == CONTROLLER_ADMISSION_POLICY,
            'ADMISSION_POLICY_UNVERIFIED', exit_code=4)
    report['rqs_evidence_validation'] = 'PASS'
except (InputError, OSError, ValueError, KeyError, TypeError) as exc:
    report['issue_code'] = getattr(exc, 'code', 'LOCAL_EVIDENCE_UNREADABLE')
print(json.dumps(report, sort_keys=True))
raise SystemExit(0 if report['rqs_evidence_validation'] == 'PASS' else 4)
PY
```

Finally confirm unchanged single-job limits, durable master-local state/lock
storage, exact identity/fence recovery, and effective -clear/-V/node127/defaults/
JSV/Intel/MKL evidence. S13-15/16/17 actual environment/pilot acceptance remains
NOT_RUN in Cloud, regardless of synthetic PASS. Actual bundle submission and
Cron activation retain their separate authorization gates; this procedure leaves
live_enabled=false and supplies neither.
