# CaCu(SeO3)2 production recovery on node134

**Job 40093 completed and offline replay is VERIFIED.** See the [closure record](job_40093_closure.md) and [final acceptance matrix](acceptance_matrix.md). Stop here for this pilot. All preparation, approval, dispatch and replay instructions below are historical.

## Job 40058 and the v9 stopping point

SGE reported failed 0 and exit_status 0 after 61,901 s. The field observations include 27 DAV iterations, the EDIFF message and a final timing section at 61,893.381 s. The first VASP map examined at exit contained an unpinned AVX2 object. There were zero natural waits and 67 forced waits with raw status 9. Complete forced receipts cover the tracked tasks only. Normal termination, complete rank mapping coverage and the supervisor's final OS exit remain unestablished. Execution is REJECTED. Final scientific acceptance remains PENDING even if the offline output is valid.

Use ordinary account access from the existing checkout on the master. These commands use the original configs and data. No diagnostic allocation, VASP execution, live authorization or submission is part of the procedure. Stop on any error. Never edit a retained record, delete a fence, substitute a master system hash or retry a partial deployment.

### Resume D only after the verified Job 40058 scientific review

Reconciliation and offline output review are complete. Preserve the predecessor, terminal marker, permanent fence, scientific review and prior incompatibility reports. The inventory command verifies the sealed review and the retained files without running the scientific parser or publishing another review.

Run in Bash from the existing checkout with `RECOVERY_COMMIT` set to the published commit SHA. Reuse the absolute `SUBMIT_CONFIG` from Job 40051 and the original `PILOT_CONFIG` and `PILOT_REQUEST`. The block also recognizes the original preview variables. If unset, it uses the documented admission-reviewed field config and requires unique original filenames under the private runtime root. Stop if any path cannot be identified. The recovery tool verifies the draft digest and request against the pinned candidate. Never substitute a new profile or a quarantined copy.

```bash
(
  set -eu
  umask 077
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  test -z "$(git status --porcelain)"
  expected=${RECOVERY_COMMIT:?missing reviewed commit SHA}
  git fetch origin codex/step1-3-submission
  test "$(git rev-parse FETCH_HEAD)" = "$expected"
  git merge --ff-only FETCH_HEAD
  test "$(git rev-parse HEAD)" = "$expected"
  export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
  export PYTHONPATH="$PWD/src:$HOME/apps/phase1_pyext"
  runtime="$HOME/AI-Chem-runtime"
  ev="$runtime/evidence/step1-3-d"
  root="$ev/open-d-pilot-after-40058"
  original_path() {
    local path="$1"
    if test -z "$path"; then
      path=$(find "$runtime" -type d \( -iname '*quarantin*' -o -name output -o -name staging \) -prune -o \
        -type f -name "$2" -print) || return 1
    fi
    [[ "$path" = /* && "$path" != *$'\n'* && -f "$path" && -r "$path" && ! -L "$path" ]] || return 1
    printf '%s\n' "$path"
  }
  SUBMIT_CONFIG=${SUBMIT_CONFIG:-$ev/node-field/handoff-node134-v1/config.admission-reviewed.json}
  SUBMIT_CONFIG=$(original_path "$SUBMIT_CONFIG" config.admission-reviewed.json)
  PILOT_CONFIG=$(original_path "${PILOT_CONFIG:-${DRAFT_CONFIG:-}}" submission_d.identity-draft.json)
  PILOT_REQUEST=$(original_path "${PILOT_REQUEST:-${SUBMIT_REQUEST:-}}" request_d.bundle-draft.json)
  export SUBMIT_CONFIG PILOT_CONFIG PILOT_REQUEST
  tool=tools/boundary/pilot_recovery.py
  predecessor=e6930204042317257cf70ed0d8d63c4d764ece7249a67c70492f5ffc86f72a98
  review=8dbf2430359904114989bcaa9e9767ad0d4de3c6d63ec546f7284ba8cd169081
  verify_records() {
    printf '%s  %s\n' "$predecessor" "$root/predecessor.json" \
      "$review" "$root/scientific-review.json" | sha256sum -c -
  }
  verify_records
  "$AI_CHEM_PY" -B "$tool" inventory
  verify_records
  sha256sum "$root/mkl-inventory.json"
)
```

**Stop after inventory.** The command prints the inventory digest, candidate names and node provenance. Check that the digest matches the final sha256sum and that node measurement remains REQUIRED and approval PENDING. Preserve any existing inventory if a discrepancy stops the command.

The v2 MKL inventory binds the sealed predecessor to the v8 release, allocation, trace, node-runtime.json and post-run record. Replay verifies node134 observations, trust classes, the ELF graph, loader probes, search aliases, MCA records and node pin digest. The pinned Direct Wait recovery policy supplies the historical Bash closure. Check that the replayed `node_provenance.libc` identifies `/lib64/libc-2.12.so` with the reported node digest `b887febac25c2ad51bf91b924c56ecb7373d3d6f2c8d8753dc9a64322762060d` and that each corresponding operand in `libc_classes` is `historical_node`. The reported master digest `73458495d508b86b0ef6cbabeb9c9a9576a4610dc1696d4181a1fbb3963fbefe` belongs to a different host.

Inspect `node_closures` for the recursive dependencies of each proposed shared kernel. The master measures shared candidates and shared dependencies directly. System dependencies come from the replayed graph. The two hosts have separate cache entries, recorded as `master_cache` and `node_cache`. Node cache entries come from the retained full loader listing and require reviewed aliases. Future node preflight must freshly verify the loader cache, pin set, graph, shared files and alias resolutions before execution. Inventory does not establish which optional kernel bytes ran in Job 40058.

### Retained scientific evidence

The XML generator and the single OUTCAR header must agree on exactly `5.4.4` or `5.4.4.18Apr17-6-g9f103f2a35`. For Job 40058 expect the full extended identifier in `measurements.vasp_version`. The review also retains the XML generator text in `measurements.xml_generator` and the OUTCAR line in `measurements.outcar_header`. These are output identifiers. The existing execution evidence and binary pins remain separate.

In `scientific-review.json`, check `measurements.lasph.count` and the raw logical records. The two LASPH entries must agree with each other, the input and any effective or OUTCAR values. The original INCAR still forbids duplicate assignments. EMIN and EMAX use exact finite decimal equality. The original PREC setting and XML INCAR echo require full names from Low, Medium, High, Normal, Accurate and Single, with case differences allowed.

Inspect `measurements.prec` for the raw and normalized values. Job 40058 should show `Accurate` in `incar`, `accurate` in `xml_incar` and `accura` in both `xml_parameters` and `outcar`. Only the last two sources may use the exact legacy spelling `accura` for these supported VASP builds. All four must resolve to `Accurate` for this job. Missing, malformed or conflicting records block the review. Normal can produce the same FFT grid ratio, so grid dimensions supply no substitute evidence.

The observed Job 40058 OUTCAR record is

```text
 PREC   = accura    normal or accurate (medium, high low for compatibility)
```

Only the assignment supplies the PREC value. The reader accepts this description with horizontal spacing variations, the earlier `precision of the calculation` description, or a bare assignment. It checks the entire line and rejects unrecognized trailing text.

For this run expect `measurements.parallelization.npar_xml_incar` to be null and `npar_verification` to be `EFFECTIVE_RUNTIME`. A single source (OUTCAR or the bound joined log) must show 32 ranks, one k-point group of 32, and four band groups of eight. The band line may print either `one band on 8 cores, 4 groups` or `one band on NCORES_PER_BAND= 8 cores, 4 groups`. All available parallelization reports must agree, including XML parameters. Incomplete evidence blocks review. These observations do not change the forced termination finding.

**B.** Under the Controller lock the master checks the prior scheduler history, accepted 40051 witness and rejected 40052 timeout. It replays the deployed v8 bytes using the original release digest, verifies the draft, plan, proposal, decisions, single-use fence and receipt, checks both archived and fresh owner-wide absence, detail and non-AR accounting, then replays allocation, preflight, trace, forced waits, post-checks and failure. It verifies the archived collector's actual HELD disposition and preserves it. The new rejection record binds output hashes and sizes as a first local baseline for previously unpinned files. The v8 terminal marker contains the exact ASCII digest of the permanent fence. It closes the scheduler reservation only. The master adds records in the new v9 directory. Neither earlier calculation directory is repurposed.

**C.** Review reads the retained `$HOME/AI-Chem-runtime/output/ac13_d_fm01/open-d-pilot-after-40052` through its pinned v8 identity. No scheduler queries or successful process receipt are needed for this step. Inspect the immutable `scientific-review.json` and look for VERIFIED output validity, REJECTED execution and PENDING final acceptance. Check species, EDIFF, effective parameters, energy convention and echoes, forces, magnetization, hashes, elapsed time and 27 steps. A failure writes a private `output-review-*/incompatibility.json` for parser or scientific check errors. A hash or identity failure can stop earlier. Resolve the exact discrepancy using retained files before continuing. Never tune a reproducibility threshold against this run.

The VASP 5.4.4 reader hashes one descriptor in 64 KiB blocks, checks identity through EOF and discards unneeded projection and eigenvalue content during parsing. The 1 GiB storage bound accommodates about three times the observed XML size. Other bounds include 48 levels, 60 SCF steps for this NELM, 1 MiB of retained field text and metadata, restricted element and attribute vocabulary, and 256 KiB of unfinished XML token data between feeds. DTDs and external or declared entities are forbidden. For independent printouts of the same energy, the reported least decimal place, including any scientific exponent, defines a half-unit rounding interval. Different printouts must share an interval with positive width. This test does not compare different physical quantities or define a cross-run tolerance. EDIFF still applies to both final electronic changes. These files can at most provide a provisional comparison with limited provenance.

#### Static energy review for Job 40058

The [VASP 5.4.4 report](https://vasp.at/forum/viewtopic.php?p=19242) and [earlier field discussion](https://vasp.at/forum/viewtopic.php?t=337) describe the context-dependent calculation energy labels. Inspect `measurements.energy_interpretation`. The `VASP_544_STATIC_ZERO_ENTROPY` rule requires a converged static DAV calculation and explicit effective ISMEAR = -5, SIGMA = 0.2, PSTRESS = 0 and LUSE_VDW = F in XML parameters or OUTCAR. All available settings must agree. If `PILOT_ENERGY_METHOD_MISSING` lists a setting, stop and inspect the retained outputs. Never insert a missing setting into the evidence.

For the pinned Open-D calculation `ac13_d_fm01`, stage `s01_e6`, inspect `measurements.energy_interpretation.method.ivdw`.

- `OBSERVED` requires an explicit zero in XML parameters or OUTCAR.
- `DOCUMENTED_DEFAULT` applies only to the two supported 5.4.4 identifiers and only when IVDW is absent from the original INCAR, XML INCAR, XML parameters and OUTCAR. The reader verifies the INCAR digest and exact protocol tags. The [VASP IVDW documentation](https://vasp.at/wiki/IVDW) specifies zero by default and explains that legacy LVDW can enable dispersion. The [forum report](https://vasp.at/forum/viewtopic.php?t=18465) describes omitted XML echoes on 5.4.1. It does not prove which value ran on 5.4.4.
- For Job 40058 the reported output would give `value=0` and `source=DOCUMENTED_DEFAULT` if the pinned input and other checks pass. Check the reference, version and original INCAR digest in `basis`. Missing scalars in `raw.IVDW` remain null and missing parameter or OUTCAR records remain empty lists. The inferred value is never inserted into `effective_echoes`.
- Enabled IVDW, LVDW or LUSE_VDW and conflicting or malformed dispersion records block review. The reader checks recognized dispersion energies such as Edisp and EvdW across XML steps, the calculation, parameters and OUTCAR. Inspect `measurements.energy_interpretation.dispersion_energy_records` for the retained zero values. An empty list means no recognized energy record was found.

Use `measurements.energies_eV` for the physical free energy, energy without entropy and zero-smearing energy. The validator derives these from the final electronic step and checks the printed intervals against OUTCAR and OSZICAR. For this mapping all three must agree with the final DAV energy. The raw `xml_calculation_eV.e_wo_entrp` carries E0. The raw `xml_calculation_eV.e_0_energy` carries the entropy contribution, which must equal zero along with `final_scf_eV.eentropy` and OUTCAR EENTRO. Keep both original XML records. The alternative `XML_NAMED_FIELDS` rule checks normally labeled energies separately. Neither interpretation changes execution rejection or scientific acceptance.

**D.** The Intel 2013 SP1 interface, core and threading libraries can select separate CPU-specific computational or vector math objects after startup. A startup DT_NEEDED walk alone missed the AVX2 image observed in 40058. This is consistent with late dispatch. The snapshot does not identify the precise caller, selection time or every variant in use.

- Review every proposed record, including the explicit computational and VML variant names, applicable VASP role, canonical spelling, symlinks and aliases, search locations and cache, ownership, effective writability, mode, x86-64 ELF identity, digest and recursive dependencies. Inspect excluded names for any additional relevant dispatch family before proceeding. Unknown names confer no execution rights. A needed but unsupported variant requires a separate source review.
- The master AVX2 candidate must be root:root 0755, 26,377,475 bytes, SHA-256 `9dd1bbf9f6ab53591531abff16b562ab4a558b0a5332d6c5bb1b86e2685846a1`, with DT_NEEDED libdl.so.2. Its historical bytes on node134 remain unknown. The node must independently verify each proposed kernel and search alias before execution and repeat the same checks afterward. Existing node pins stay fixed, and system dependency closures use node measurements. Each optional kernel may remain unmapped. A mapped one is allowed only in a VASP image with matching identity, digest and required dependencies.
- Search for ambiguous aliases, noncanonical names, unreviewed paths and changed hashes. Any unexpected executable map or changed file stops acceptance. No change to LD_LIBRARY_PATH, CPU dispatch, MPI configuration or user installations is implied. Numeric owner checks and snapshots cannot eliminate same-UID, privileged replacement or between-sample risks.

### E. Prepare one unarmed v9 proposal only

Proceed only after inspecting the review and kernel report. Paste the inventory digest manually. This acknowledges the inventory used to construct a plan. It grants no live permission.

```bash
(
  set -eu
  umask 077
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  test -z "$(git status --porcelain)"
  read -r -p 'Reviewed recovery commit SHA: ' expected
  test "$(git rev-parse HEAD)" = "$expected"
  export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
  export PYTHONPATH="$PWD/src:$HOME/apps/phase1_pyext"
  read -r -p 'Job 40051 offline Controller config: ' SUBMIT_CONFIG
  read -r -p 'Original d-shell submission draft: ' PILOT_CONFIG
  read -r -p 'Original d-shell submission request: ' PILOT_REQUEST
  export SUBMIT_CONFIG PILOT_CONFIG PILOT_REQUEST
  root="$HOME/AI-Chem-runtime/evidence/step1-3-d/open-d-pilot-after-40058"
  read -r -p 'Reviewed mkl-inventory.json SHA256: ' inventory
  "$AI_CHEM_PY" -B tools/boundary/pilot_recovery.py propose --inventory-sha256 "$inventory"
  sha256sum "$root/mpi-release.json" "$root/retry-plan.json"
  set -- "$root"/authorization-v1/*.json
  test "$#" -eq 1
  sha256sum "$1"
  "$AI_CHEM_PY" -B -m json.tool "$1"
)
```

Expect a fresh token, separate bundle key, unchanged calculation key, immutable inputs and original provenance, no CHGCAR or WAVECAR, a new static entry and v9 release, new proposal, UNARMED fence, null approval, dispatch_allowed false and scientific gate PENDING. The master uses the existing private static library directory under `$HOME/apps/glibc-static-2.12-1.209.el6/usr/lib64`. The proposal binds the job history, SCF review and kernel inventory digests. The existing RQS, Dialect, non-AR, Controller duplicate protection and observed plus unseen plus 32 ≤ 320 checks remain mandatory at planning and any subsequent separately authorized dispatch. Other account submission paths must stay quiescent during dispatch. Permanent fencing remains one-use even after ambiguous responses.

**Stop here.** Do not execute the proposed argv. The 48-hour experiment remains unproven for a future run. It retains the 172,680-second supervisor budget including 225 seconds for preflight, 120-second reserve, 10-second forced cleanup and backup alarm at 172,770 seconds. The v9 observer checks PID and start ticks around each live map read. The first rank samples are due about 0.25, 5 and 60 seconds after exec, then every 300 seconds. Only one rank is sampled per poll. Startup dependencies must be present by the third observation. This establishes startup closure, never MPI or SCF initialization by itself. The observer caps per-read maps at 1 MiB, cumulative sampling work at 180 seconds, samples at 20,000, changes at 64 per rank and 4 MiB overall, and full map events at 32 MiB. Changes and gaps fail closed when they violate these checks. Snapshot intervals can miss transient loads. Early samples cannot replace complete exit-event coverage and natural waits.

### Short validation decision

A small separately identified static calculation on the same node, binary, MPI layout and threads could test natural exit, observer overhead and some kernel loads. Smaller matrices, fewer bands or fewer k-points can change MKL dispatch. Only a measured AVX2 mapping demonstrates that path. No independently validated small bundle or measured time bound for it has been provided. Do not shorten the original inputs or start an extra job by default. If such a bundle becomes available, use separate scientific validation, a separately authorized bounded allocation and its own evidence and fence. Require the exact rank map, signal, wait, accounting and cleanup contract. Success would apply only to that workload. The next available step here is review of the unarmed full-size plan.

## Historical v8 procedure after Job 40052

Run the following from the existing repository on the HPC master. This procedure stops at the unapproved v8 proposal. Do not repeat any MPI experiment or run the command shown inside the proposal. The v7 procedure below is historical.

### A. Update the checkout

```bash
(
  set -eu
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  test -z "$(git status --porcelain)"
  git fetch origin codex/step1-3-submission
  git merge --ff-only FETCH_HEAD
  git rev-parse HEAD
)
```

Check the printed commit against the reviewed release. Stop on divergence. Keep all existing HPC files, including the failed audit in `plan-review-0bgbbggw`.

### B–D. Reconcile, prepare and inspect

Use the same three absolute paths used by the v7 operator. Python, SQLite extensions and the static library directory are unchanged. The tools only need ordinary account access. A STOP leaves evidence in place. Do not remove a marker, repair a partial deployment by hand, or automatically retry.

```bash
(
  set -eu
  umask 077
  export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
  export PYTHONPATH="$PWD/src:$HOME/apps/phase1_pyext"
  read -r -p 'Job 40051 offline Controller config: ' SUBMIT_CONFIG
  read -r -p 'Original d-shell submission draft: ' PILOT_CONFIG
  read -r -p 'Original d-shell submission request: ' PILOT_REQUEST
  export SUBMIT_CONFIG PILOT_CONFIG PILOT_REQUEST
  retry="$HOME/AI-Chem-runtime/evidence/step1-3-d/open-d-pilot-after-40052"

  "$AI_CHEM_PY" -B tools/boundary/pilot_retry.py reconcile
  "$AI_CHEM_PY" -B -m json.tool "$retry/predecessor.json"

  "$AI_CHEM_PY" -B tools/boundary/pilot_retry.py propose
  "$AI_CHEM_PY" -B -m json.tool "$retry/retry-plan.json"
  set -- "$retry"/authorization-v1/*.json
  test "$#" -eq 1
  test -f "$1"
  sha256sum "$retry/mpi-release.json" "$retry/predecessor.json" "$1"
  "$AI_CHEM_PY" -B -m json.tool "$1"
)
```

Reconciliation uses fresh scheduler queries. Historical records go under a new private `historical/` directory and current job queries under `current-production/` for each collection. Job 40052's retained data is reread in place. The new root holds the reconciliation audits, predecessor digest record and successor artifacts. Existing audit files are never opened for writing.

The v7 terminal marker is created under the Controller lock after validating release, draft, authorization, permanent fence, receipt, terminal absence, non-AR accounting, node observations and incomplete output. Its bytes are the ASCII SHA-256 of the original fence. The fence remains permanent. A scheduler-terminal rejection closes the visibility gap only. A mismatched marker, partial output drift or evidence that has rotated out of accounting blocks progress. Earlier hashes authenticate already pinned objects. For previously unpinned files, the first reconciliation records a local integrity baseline after consistency checks. It cannot prove the files were never altered before that point.

### Review before stopping

- Require job 40052, terminal true, acceptance REJECTED, MPI_TIMEOUT and FORCED cleanup. The expected record has 34 execs, 66 forks, VASP ranks 0–31, zero waits and one launcher mapping sample. The rank executions do not establish rank completion, complete mapping coverage, cleanup receipts or the supervisor's final OS status. Accounting zero cannot certify success. Job 39682 remains ACCOUNTING_DISAGREEMENT. Job 40051 remains accepted for the witness contract only.
- Confirm the two DAV timing lines, NELM, partial hashes and empty restart files. Parameters are reported only when parsed from OUTCAR. A conflicting printed parameter blocks reconciliation. The time extrapolation is 1,625.3347 × 60 = 97,520.082 seconds, about 27.09 hours. Two iterations provide no upper bound on later SCF costs, convergence or finalization.
- Verify release version 8 and a new token. Confirm the new cwd is the original calculation directory's sibling `open-d-pilot-after-40052`. Input files are independently materialized from the original verified payload using exclusive, hash-checked copies and the original provenance. Both packages pass the bundle validator. The scientific calculation key, input hashes and preparation manifest stay identical. The location-based bundle key, run token, deployment and fence path are distinct. No WAVECAR, CHGCAR or partial output enters the fresh bundle.
- Compare the printed release, predecessor and proposal hashes with the plan fields and proposal filename. The plan digest covers the command and identity, predecessor digest, reference digest and resource policy. Verify `h_rt=48:00:00`, all.q@node134, mpi_32, 32 slots, explicit PATH and the unchanged role-specific libraries. Keep the original VASP binary, input parameters and parallelization.
- The scheduler budget is 172,800 seconds. The monotonic supervisor deadline is 172,680 seconds from supervisor start including up to 225 seconds of initial runtime preflight. A 120-second reserve includes a bounded ten-second cleanup attempt. The backup alarm fires at 172,770 seconds from supervisor start. SGE startup uses additional allocation time. The static entry checks the release bytes, token, cwd and pinned supervisor. It has no separate scheduler timeout. The isolated supervisor validates the v8 policy before launching anything.
- The proposal must say UNARMED, approval PENDING, scientific gate PENDING and dispatch_allowed false. The proposal itself has null approval. No live authorization or retry fence should exist. Stop here.

A later operator decision would have to bind this exact new plan, token, predecessor, proposal digest, execution profile and 172,800-second budget. The previous approval is unusable. Any later submission requires a separate interactive confirmation, fresh locked history and duplicate checks, RQS and Dialect proofs and a fresh non-AR snapshot with observed slots plus unseen reservations plus 32 at most 320. The new permanent fence precedes the only possible dispatch. Ambiguity never permits an automatic retry.

For v8, natural kernel waits and waits actually observed in the forced cleanup phase are separate. The trace retains the initial cleanup set, newly observed children, raw waits and remaining identities even when cleanup fails. Complete forced-phase receipts cover tracked tasks only. Forced cleanup always fails the normal acceptance contract. Normal collection still requires full lineage, mapping coverage, successful independent waits, runtime integrity before and after execution, unchanged inputs, output validation and SCF convergence. Numerical comparison and final scientific acceptance remain separate.

---

## Historical v7 preparation and review

The retained v7 pilot uses token `c5c7e197f76142f2a1c27d481cbd829d`. Keep the original draft, archived build, private bundle, accepted MPI record and all fences. Skip the older preparation and cache recovery instructions below. Do not execute printed qsub arguments directly.

Run from the updated branch on the HPC master. The prompts take the same three absolute paths used for the successful preparation. The commands query scheduler history under the Controller lock, write private audit files and a digest-named proposal, and leave the fence unarmed. They do not approve, compile, stage or submit.

```bash
(
  set -eu
  umask 077
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
  export PYTHONPATH="$PWD/src:$HOME/apps/phase1_pyext"
  read -r -p 'Job 40051 offline Controller config: ' SUBMIT_CONFIG
  read -r -p 'Original d-shell submission draft: ' PILOT_CONFIG
  read -r -p 'Original d-shell submission request: ' PILOT_REQUEST
  export SUBMIT_CONFIG PILOT_CONFIG PILOT_REQUEST
  "$AI_CHEM_PY" -B tools/boundary/open_d_pilot.py propose
)
```

To include other research directories append `--references "/absolute/research/path"` once per root to **propose**. Supplemental discovery reads files locally and excludes the actual pilot cwd. Use stable, narrow roots. Their results are rechecked during approval and dispatch. Changes stop the operation. The original three-directory scan under `$HOME/AI-Chem-templates` found no match. This says nothing about unsearched directories. A different proposal has a different digest and cannot silently replace an approved decision.

Read the printed plan and reference report. Inspect the proposal locally using the printed `proposal_file` path.

```bash
read -r -p 'Absolute proposal_file: ' PROPOSAL
sha256sum "$PROPOSAL"
"$HOME/apps/python39/bin/python3.9" -B -m json.tool "$PROPOSAL"
```

Check that the hash matches the printed proposal digest and filename. Expect null approval, `dispatch_allowed=false`, reference comparison UNRESOLVED and scientific gate PENDING. Review all of the following.

- The saved plan digest is `e6e01795b27f1e1b8c037f0acc13f3f1f8b5d6fa255b3cbdbe69842d5f6ca459`, release digest `1968dfb66a977c003ee8b00e69c8795d6bde1fd57b4eecb77e0dc2496d074015` and command digest `01b9597cf538c2bba35bfeb6229b2e2f3a9667bad5ce7b58e5298b317937bf5f`. The plan still includes the original resource review status. A separate decision covers the experimental budget.
- Inspect the proposed live profile template, script hash, parsed directives, ordered argv, client environment digest, job name and bundle cwd. The template cannot authorize dispatch. Its approval and two proof pins are empty. The operator decision and live authorization fill those fields in memory only. The general submission path continues to require its standard effective-execution proof.
- Direct entry clears defaults, omits unrestricted `-V`, restricts placement to all.q@node134 and uses non-rerunnable `-b y -shell n` with joined output in the private pilot root. Review the exact exports, including SGE_CELL. The verified job TMPDIR precedes the entire configured PATH. Preserve both MPI prefixes, repeated Intel paths and the MKL trailing slash in the role-specific library paths. SHELL=/bin/csh describes the entry environment. The supervisor invokes `/bin/bash ./run.sh` on the original bytes. The script's cd is unchecked, so cwd and SGE_O_WORKDIR must already agree. The original mpirun, machinefile, mpi_32 allocation, 32 slots and VASP executable remain fixed.
- Jobs 39330/39331 had unequal full PATHs. This review proposes the exact direct environment and makes no ordinary-environment equivalence claim. Job 40051 demonstrates the witness contract only. Job 39682's independently observed child exit 73 disagrees with accounting zero. Neither record establishes VASP success or the supervisor's final OS exit.
- The reported queue limits are 312 hours soft and 336 hours hard, with unlimited CPU limits. They cannot predict VASP runtime. The experimental 3,600-second scheduler budget allows 3,480 seconds from supervisor start including up to 225 seconds of preflight, leaving a 120-second reserve. Startup consumes scheduler time too. A known matching elapsed time at or above 3,255 seconds blocks this policy. Shorter times provide no guarantee. Both historical walltime registrations must remain null. Any different registration or deadline requires a new review.
- Missing references permit consideration of one execution experiment. They cannot establish numerical reproducibility. Keep scheduler status, independent waits, output and SCF checks, reference comparison and final scientific acceptance separate. A valid first result may become a candidate baseline for a future comparison. Never use it as its own independent reference. No tolerance is inferred.

**Stop here for this review.** No authorization or submission is requested.

## Historical v7 operator-only transitions

Only after a deliberate review, use the same environment variables in an interactive master terminal. The CLI form is `"$AI_CHEM_PY" -B tools/boundary/open_d_pilot.py OPERATION --plan-sha256 PLAN --token TOKEN --proposal-sha256 PROPOSAL_DIGEST`. Use the exact values above and the inspected proposal digest. Do not pipe confirmation or automate either step.

1. The operation `approve` requires typing the displayed execution, resource and one-pilot decision and providing a nonempty review note. This grants live authorization for this single proposal. It never submits. Private, exclusive files `authorization-v1/decision.json` and `authorization-v1/live-authorization.json` bind the current account, UTC decision time, proposal, execution and resource digests, and authorized profile. This records the operator's action under the single-user trust model. It cannot defend against a malicious same-UID process. An incomplete pair blocks dispatch. Preserve it for review.
2. Only a separate `dispatch` invocation with a second explicit confirmation can submit. It reloads the saved plan and checks the actual live profile, approved proposal, deployment, script and unused inputs. It verifies RQS and Dialect and takes a fresh all-active snapshot with unseen Controller reservations. The earlier 224/320 observation gives no current permission. Matching active token, name, cwd or manifest and conflicting Controller identities block submission. Keep other account submission paths quiescent during dispatch. The Controller lock cannot serialize external qsub clients.
3. After terminal absence and accounting, the operation `collect` takes no confirmation flags. It records `termination.json` in the new audit. Even matching termination and valid SCF output leave numerical comparison unresolved and scientific acceptance pending.

## MPI closure

The operator reports that Job 40051 passed the master collector on December 17, 2026. Its demonstrated scope is the fixed witness on node134, all.q, mpi_32, 32 slots. The 73-operand preflight, three loader probes, 64 rank files, 134 waits, propagated rank-0 failure through launcher and Bash (73), 32 targeted SIGTERMs with normal exit, and both reaped trees support that scope. The 7-second runtime provides no estimate for VASP. The supervisor's own OS exit remains NOT_INDEPENDENTLY_OBSERVED. Job 39682 remains ACCOUNTING_DISAGREEMENT.

The master verifies the fixed token `7ce73306d30b498b9144d9ce2946153b` and release SHA-256 `63433ed027016789c2f6064cf5f15f610c5b04a4b573d887938e50bcc297aa3d`. It verifies the deployed v6 pins, scripts, entry, predecessor history, admission fence, archived queries and summary, then replays the full collector against fresh absence and non-AR accounting. Query files are written under the new audit. No prior release is rebuilt. The resulting `accepted-40051.json` binds the collector, node pins, result and artifact hashes, terminal history and predecessor fences. Its digest enters the new draft and release. Missing, rotated or contradictory evidence blocks preparation.

## Historical recovery after the master cache rejection

Use the master procedure below with the same three original files and the same reference roots. The helper takes zero or more directory arguments under Bash 4.1 with nounset enabled. Omit directory arguments to use the original default source roots. Keep the existing pilot directory, draft, acceptance, plan-review directories, binaries and all fences.

The master verifies the historical pin list against the retained policy, measures the shared interpreter, private libraries, source and entry, checks static linkage and regenerates the exact header in memory. It imports the deployed pilot_node under -I -S -B, including the supervisor, and inventories source, existing bytecode, extensions and private executable mappings. System mappings newly loaded by the probe require existing node pins. The master's own startup preload is outside the node inventory. This checks import-time dependencies only. Node startup and post-execution checks retain the entire pin set.

Review `bootstrap-scope.json` alongside `mpi-release.json`. The node list contains the archived cache and system files under /lib, /lib64, /usr/lib and /usr/lib64. Their bytes are verified on the execution host. The master cache digest is never a replacement. In particular, the node cache remains `3dbdaf2ed08d3c36893ff3594b83d40899b37674bbe269bba3a3ebfd91a46f6f`. The accepted runtime replay uses recorded node observations. Master ELF candidate measurements remain distinct from historical node pins.

Under the Controller lock, an intact build covering the production imports is reused. Replacement requires every archived external path and digest in the current supervisor probe and every supervisor pair in the production probe. Both probes can gain dependencies such as Python 3.9’s `_bootlocale.py` and its bytecode. The production inventory must strictly expand the original and pass scope, ownership, permission and digest checks before archival. The rebuilt inventory must exactly match both the pre-archive and fresh production probes. Recovery is allowed only before any release publication, fence, qsub receipt, ID or execution evidence. In that case the old bin directory moves intact to `archive-before-pilot-imports/bin` and the new static entry retains the draft token and cwd. An inconsistent build or existing archive collision stops recovery. Never remove evidence to work around a STOP.

## Historical initial preparation only

Use the updated branch from the repository root in the ordinary HPC account. The three prompts are for the existing offline Controller config from 40051, the original scientific submission draft used to create candidate.json, and its original submission request. Keep files local. The helper sets the private Python and SQLite extension paths. The existing compiler and static library directory are used only to build the new static entry.

```bash
(
  set -eu
  umask 077
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
  unset SUBMIT_CONFIG PILOT_CONFIG PILOT_REQUEST
  bash tools/boundary/prepare_open_d_pilot.sh
)
```

By default the reference search uses the scientific config's registered source directories. To select different local research trees, append their absolute paths to the helper command on the first run. No external files are transferred. Directory traversal skips symlinks, stops after 10,000 directories and reports access issues. A candidate reference must have byte-matching INCAR, POSCAR, KPOINTS, POTCAR and run.sh plus complete outputs that pass the checks below. Matching inputs alone cannot establish the provenance of an old binary, allocation or method. Review those separately. A missing match only establishes that no eligible match was found in the searched scope.

Under `$HOME/AI-Chem-runtime/evidence/step1-3-d/open-d-pilot-v1` review the following.

- Check the printed `plan_file` and `reference_report`. Expect `ACCEPTED_MPI_REHEARSAL`, `UNARMED`, `dispatch_allowed=false`, and approval and science PENDING. No pilot job ID or joined log should exist.
- Verify the candidate SHA-256 `6c81571a507cebd797d3c3568175fbf0b70d5f624799bc7b7f19bfafb1b9dbc9`, calculation key, token, manifest and release hashes. The scientific bundle is the original, verified unused cwd. The release, log destination and trace files are outside it. No template or input is regenerated.
- Inspect `mpi-release.json` for version 7, production scope, fixed VASP SHA-256 `707b575122551ce16a083056fd7615db9251ee6cafa81bd99a9e9cdc653dc535`, recursive VASP closure including MPI and dynamically linked Intel libraries, accepted node pins, MCA inventory and role paths. The shared build retains the entry filename `bin/rehearsal-entry`. Its production header pins `pilot_node.py`, the original bundle cwd and the separate private release. No witness is executed.
- Verify the fresh admission sum including observed jobs and unseen Controller reservations plus 32 fits 320. The proposed command is non-AR, non-rerunnable, all.q@node134, mpi_32 32. The plan digest covers the deployment, command, immutable identity, walltime review and reference report digest. Admission is refreshed separately at the dispatch boundary.
- Review reference paths, input/output hashes, elapsed seconds, total and zero-smearing energies, force component maxima, magnetization and convergence. No numerical tolerance is proposed without a defensible error budget. Keep the comparison unresolved until the operator establishes comparable references and justifies units, energy convention, magnetic branch and comparison thresholds. EDIFF is a stopping criterion, not a cross-run energy tolerance.

The proposed h_rt is 01:00:00. The deadline for the process tree is 3,480 seconds from supervisor startup, including up to 225 seconds of preflight. The last 120 seconds reserve cleanup and evidence time, with a 10-second forced cleanup bound and an alarm 30 seconds before the nominal hour. Scheduler startup also consumes allocation time. Confirm the registered runtime and scheduler values agree, and allow headroom for preflight, tracing and startup over comparable elapsed timings. Missing registration, disagreement or insufficient time requires review. No registered settings are edited.

## Dispatch and collection safeguards

The global lock covers reconciliation, duplicate checks, release verification and fresh admission. The permanent `node134-field-v1-open-d-pilot-v1.fence` precedes the sole dispatch permit. All competing field and normal Controller paths recognize it. An ambiguous submission, missing ID, partial evidence or armed fence requires reconciliation. Never reset or automatically retry. The node also creates an exclusive entry record before preflight.

Inside that one allocation, validation checks the spool, allocation, environment, local cwd, PE files, wrapper, input hashes, historical pins and actual VASP ownership. Numeric third-party directory owners may differ across hosts. Their replacement and same-UID risks remain. The glibc loader checks Bash, launcher and VASP with the exact role paths including both Open MPI prefixes on ranks. Only the pinned original script, launcher and VASP execs are permitted. Unexpected helpers, dependencies or mappings stop the run. The original script is invoked as `/bin/bash ./run.sh`. PID/start time, exec argv, OMPI rank and world size, ancestry, executable mappings and raw waits establish the 32 ranks without witness files. Snapshots cannot rule out transient mappings. Timeout, incomplete waits, forced cleanup, signal termination or nonzero exit block acceptance.

Collection requires fresh terminal accounting and absence, a matching fence, independent waits, before/after integrity and unchanged outputs. The process result, scheduler result and scientific disposition remain separate. A failed supervisor can leave incomplete receipts even with scheduler exit zero. Inspect the private failure record and wait trace. Scientific review checks VASP 5.4.4, species order, INCAR echoes including magnetic configuration, one static calculation, explicit EDIFF convergence, final electronic changes below 1E-06, finite energies, forces and applicable magnetic data. Unsupported output layouts, oversized files or missing echoes require review. The current XML policy is described above. OUTCAR is limited to 256 MiB and OSZICAR to 32 MiB. The collector never declares scientific acceptance on its own.
