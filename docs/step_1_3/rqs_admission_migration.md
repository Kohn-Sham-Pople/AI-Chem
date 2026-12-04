# S13-16 RQS migration

The current RQS contract is version 3. It binds the owner, cluster and epoch to
an enabled per-user limit for **non-AR running slots** across queues and PEs.
The pinned rule listing must establish 320 slots. For a literal queue restriction,
pin the separate, complete qconf -sql stdout in source_records.queue_listing.
The named queue must exhaust the inventory. An earlier matching 160-slot rule
blocks the 320-slot claim for its owner. Unfiltered v3 proofs still work without
this optional pin. Native pending usage is false.
Separate Controller policy conservative_all_active_v1 checks all supported active
jobs plus unseen reservations and the 32-slot candidate. Known external AR jobs,
unknown resource use or incomplete visibility block new dispatch.

For migration from RQS v1/v2, leave original evidence files, profiles, requests,
DB, epochs, tokens and fences in place. Create a private new revision only for
future dispatch, with fresh exact evidence pins and live_enabled=false. Existing
unfenced pending intents with obsolete pins require review. Recover fenced intents
under their original config using show/reconcile, including dialect v1 if originally
pinned. Follow [the final acceptance checklist](final_hpc_acceptance.md) for fields,
scope, source records and the approved-only d-shell handoff.

## HPC revalidation without submission

On the approved local CentOS 6.9 / Python 3.9.19 / linked SQLite 3.46.1 runtime,
run the complete synthetic suite, including the preserved 635 test IDs:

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
