# Resume node134 at the admission evidence gate

Job 39368 and the field tokens can be reused. The three open decisions are the RQS review of coverage and the Dialect reviews of state selection and pending PE slot bounds. Each belongs to the site reviewer. The collector below runs only qstat commands and reads source files. Its only writes are a new private directory of observations and a report.

## What the existing records establish

| Existing source | Supported conclusion | Still needed for admission |
|---|---|---|
| RQS v3 `source_records.rule_listing` and `queue_listing` | The verified enabled non-AR running-slot rule covers the current owner and the independent unfiltered queue inventory consists solely of `all.q`. | A genuine review of that scope for `coverage_reviewed`. Reuse the passed source check. |
| Job 39292 in `~/AI-Chem-runtime/evidence/step1-3-d/dialect.b1MAmTNt`, including the Dialect draft’s pinned `detail` and `accounting` | Job identity, fixed 32-slot PE detail/accounting and the observed AR representations. Its qrstat/qrsub observations address CLI capabilities. | These records alone cannot establish inclusion of other states or the upper end of a non-degenerate PE range. |
| Retained owner-wide `PILOT_QSTAT_XML` or raw scheduler snapshots and their recorded command lines | Positive observations for the individual states actually present. A default-selector snapshot can document a visible job. An explicit-selector capture plus independently filtered views can document selection on the installed client. | For classes absent from the capture, review the installed 6.2u7 manual or version-matched implementation, its defaults and the raw local comparisons. An empty queue gives no empirical example of a held, suspended or error job. |
| A retained XML **pending** row and the corresponding raw `qstat -j JOB` from the same cluster, job incarnation and observation period | For a request such as `1-32`, the two records establish the displayed count and the independent requested upper bound. The checker compares ID, full name, owner, state, and the XML submission time and requested PE when present. | A fixed `range: 32` permits only the fixed-size conclusion. Running allocations and qacct report granted slots. |
| Jobs 39330/39331, 39343 and 39368 | The PATH comparison, MPI observation and node134 running allocation/spool respectively. | Their known results add no pending-range or selector proof. No repeat pilot is needed. |

The private filenames and state contents depend on the site archive. The collector inventories matching raw XML/detail files in each specified capture directory, prints their actual paths, job IDs, states and upper bounds, and identifies usable local pairs. Supply any previously identified pair outside those directories with `--pair XML DETAIL`. Select original scheduler captures only.

## Selector and slot semantics

The admission command is now `LC_ALL=C qstat -xml -s a -u OWNER` using the configured client and environment. The related public V62u5 man page describes the default as `prs`, `a` as `psr`, and `z` as recently finished. The source implements unrestricted pending selection when there are no fine-grained hold filters. Adding `h` to a compound selector can narrow pending selection. These facts guide the investigation; they do not establish the installed Oracle 6.2u7 client's behavior. The collector preserves the installed binary hash, help output, available local manual, both qstat defaults and the default, a, p, h, s and r owner views. An active job in the default or a filtered view that is missing from the explicit all-state view leaves the comparison inconclusive. Jobs can move between reads. [qstat(1)](https://github.com/gridengine/gridengine/blob/V62u5_TAG/doc/man/man1/qstat.1) · [Selection implementation](https://github.com/gridengine/gridengine/blob/V62u5_TAG/source/clients/common/sge_qstat.c)

Admission rejects qstat defaults that can narrow the inventory, including queue/PE/resource filters. The XML parser distinguishes explicitly retained rows in the job section from active rows and rejects contradictory or unknown classifications. A deleting job still counts. A retained row never marks a Controller intent terminal. Pending XML `slots` can be an urgency value; the client source computes it with `sge_job_slot_request`. For each active job admission requires a matching detail and charges the largest supported XML count, XML PE upper bound and detail PE upper bound. Positive integers and finite `N-M` are supported. Malformed, open-ended, list and stepped requests stop admission. An unknown or missing PE detail also stops admission. [XML row categories](https://github.com/gridengine/gridengine/blob/V62u5_TAG/source/clients/qstat/qstat_xml.c) · [Urgency calculation](https://github.com/gridengine/gridengine/blob/V62u5_TAG/source/libs/sched/sge_urgency.c)

## One collection on the master

From the updated repository root in the existing operator shell:

```bash
set -eu
umask 077
export REPO="$(pwd -P)"
export PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}"
ev="$HOME/AI-Chem-runtime/evidence/step1-3-d"
args=(--config "${SUBMIT_CONFIG:?existing offline config}" --output-parent "$ev"
      --prior-dir "$ev/dialect.b1MAmTNt")
if [[ -n ${PILOT_QSTAT_XML:-} && -n ${PILOT_DETAIL:-} ]]; then
    args+=(--pair "$PILOT_QSTAT_XML" "$PILOT_DETAIL")
fi
if [[ -n ${QSTAT_STATE_REFERENCE:-} ]]; then
    args+=(--state-reference "$QSTAT_STATE_REFERENCE")
fi
if "${AI_CHEM_PY:?deployed master Python}" -B tools/collect_admission_evidence.py "${args[@]}"; then
    echo "Collection complete. Review the reported observations."
else
    echo "Collection exited $?; keep the rehearsal pending and inspect the report or diagnostic."
fi
```

Additional known pilot directories can be included with repeated `--prior-dir` in the same invocation. The default reference search is `$SGE_ROOT/man/man1/qstat.1[.gz]`; use `QSTAT_STATE_REFERENCE` for the installed manual elsewhere or a matching site implementation. The printed directory contains `review.json`, the exact commands, raw outputs, exit status, clocks and pins. Exit 4 reports unresolved or unusable observations; exit 0 makes the material available for review. If no naturally pending ranged request or retained pair exists, `requested_upper_slots` remains null. A later read-only observation or a retained pair with provenance can close that gap. Keep every capture directory.

## Review and resume the existing pair

1. Keep the original drafts and source records. For RQS, the reviewer records the actual decision about the verified non-AR scope in a separate versioned evidence file. For Dialect, review the installed selector semantics for the classes listed in `classes_requiring_document_review`, inspect default options and compare the recorded XML/detailed request. Preserve the existing identity and AR records and capability review provenance. Add the printed `admission_capture` pin to the reviewed Dialect v2 document under `source_records.admission_capture`. Its contents are replayed before new admission. A matching manual attachment still requires interpretation by the reviewer. If either conclusion lacks support, leave the corresponding draft null and stop before submission.
2. Use the existing offline field config with the genuinely reviewed RQS and Dialect proof pins, or an authorized private config revision if the profile is already registered. Keep the existing state/lock roots, cluster/epoch, owner, field site pin and tokens. Historical v2 proofs remain available for fenced identity recovery. The original profile’s scientific approval can remain pending.
   If the offline config still points to draft proofs, run this block after the reviewer supplies both reviewed files. It verifies both proofs before writing a fresh config copy. Use the authorized profile revision for the existing store.

```bash
export FIELD_ROOT="${FIELD_ROOT:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1}"
read -r -p 'Reviewed RQS proof absolute path: ' rqs
read -r -p 'Reviewed Dialect proof absolute path: ' dialect
new_config="$FIELD_ROOT/config.admission-reviewed.json"
"$AI_CHEM_PY" -B - "$SUBMIT_CONFIG" "$rqs" "$dialect" "$new_config" <<'PY'
import sys
from pathlib import Path
from ai_chem_input.config import load
from ai_chem_input.paths import read_small, write_new
from ai_chem_input.provenance import canonical, sha256
from ai_chem_input.submission.preflight import proof
source, rqs, dialect, output = sys.argv[1:]
c = load(source)
p = c['profile']
if p.get('live_enabled') is not False:
    sys.exit('Offline field config required')
for field, kind, name in [('scheduler_rqs_evidence','rqs',rqs),('dialect_evidence','dialect',dialect)]:
    path = Path(name).resolve(strict=True)
    p[field] = dict(path=str(path), sha256=sha256(read_small(path)))
    proof(p,field,kind)
write_new(output,canonical(c))
PY
export SUBMIT_CONFIG="$new_config"
```

3. In the same master shell, resume from the existing field directory. The following commands check **both** evidence gates and print the planned command without dispatching.

```bash
export FIELD_ROOT="${FIELD_ROOT:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1}"
export FIELD_SITE="${FIELD_SITE:-$FIELD_ROOT/site.json}"
: "${FIELD_SITE_SHA256:?restore the previously reviewed site.json digest}"
test -s "$FIELD_ROOT/tokens.json" && test -s "$FIELD_SITE" || exit 1
"$AI_CHEM_PY" -B - "$SUBMIT_CONFIG" <<'PY'
import sys
from ai_chem_input.errors import InputError
from ai_chem_input.config import load
from ai_chem_input.submission.preflight import proof
p = load(sys.argv[1])['profile']
if p.get('live_enabled') is not False:
    sys.exit('Offline field config required')
errors = []
for field,kind in [('scheduler_rqs_evidence','rqs'),('dialect_evidence','dialect')]:
    try:
        proof(p,field,kind)
        print(kind,'verified')
    except (InputError, ValueError, OSError, KeyError) as exc:
        errors.append(kind+' '+str(exc))
if errors:
    sys.exit('\n'.join(errors))
PY
field() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/field_rehearsal.py" "$@"; }
field plan script
```

After both gates pass and the operator authorizes the non-scientific job, use `read -r -p 'Displayed SCRIPT token: ' token` followed by `field submit script --confirm-token "$token"`. After accounting arrives use `field collect script`. Continue at **Build the production-format entry for this pair** in the [field runbook](node134_field_rehearsal.md). Use the original tokens throughout. If a fence already exists, use the runbook’s reconciliation procedure. The scientific handoff remains PENDING.

For the completed `admission-hm9j3nzx` collection with the single issue `DIALECT_PENDING_RANGE_UNOBSERVED`, use the [one-held-job range procedure](held_range_probe.md). It reuses the six captured inventory views. The bootstrap operation requires reviewed RQS evidence and a separate, time-limited authorization for verified owner-wide slot accounting and exclusive control of submissions. Script and direct submissions require the full reviewed Dialect proof.
