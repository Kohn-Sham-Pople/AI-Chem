# Job 40093 offline closure review

Use this procedure for the completed v9 Open-D pilot. Stop after the offline report. Keep the original release, payload, authorization, fence and collection directories in place. Do not repeat collection, reconciliation, the older review or inventory, or any calculation.

## What the reported result supports

The operator reports 62,772 seconds on node134 in all.q with mpi_32 and 32 slots. SGE recorded failed 0 and exit_status 0. The collector found MATCHING_SUCCESSFUL_TERMINATION for Bash, the launcher, 32 VASP ranks and traced children, with 67 natural zero waits and REAPED cleanup. No forced phase or supervisor failure was reported. The supervisor's own final OS exit remains NOT_INDEPENDENTLY_OBSERVED. These findings apply to this execution. Job 39682 remains an accounting disagreement.

The collector verified the outputs and SCF convergence with no scientific issues. Its acceptance stays HELD, reference_comparison UNRESOLVED and scientific_gate PENDING. Job 40058 remains execution REJECTED with verified offline outputs. Its forced cleanup and incomplete map coverage prevent promotion to an independently accepted reference.

Reported decimal observations with changes computed as 40093 minus 40058 are shown below. The two energy changes describe SCF convergence within each run.

| Observation | 40058 | 40093 | Difference |
|---|---:|---:|---:|
| DAV iterations | 27 | 27 | 0 |
| Final electronic iteration energy (eV) | −430.082895180 | −430.082895180 | 0 |
| dE (eV) | −0.50537E−06 | −0.50528E−06 | +9E−11 |
| d eps (eV) | −0.19247E−06 | −0.19247E−06 | 0 |
| Total magnetization (μB) | 8.0000 | 8.0000 | 0 |

The summary does not contain the atomic forces or all three normalized energy records for Job 40093. Use the local measurements for those comparisons. A matching total magnetization cannot establish the local spin arrangement.

## Run on the HPC master

Start at the repository root with RECOVERY_COMMIT set to the reviewed closure commit. Reuse SUBMIT_CONFIG, PILOT_CONFIG and PILOT_REQUEST from the original pilot. The wrapper accepts the existing DRAFT_CONFIG and SUBMIT_REQUEST aliases and the documented admission-reviewed config. If the original draft or request variable is missing it requires a unique match in the private runtime, excluding quarantine, output and staging. Stop on ambiguous paths. Use only the previously verified original files.

```bash
(
  set -eu
  umask 077
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  test -z "$(git status --porcelain)"
  expected=${RECOVERY_COMMIT:?missing closure commit SHA}
  git fetch origin codex/step1-3-submission
  test "$(git rev-parse FETCH_HEAD)" = "$expected"
  git merge --ff-only FETCH_HEAD
  test "$(git rev-parse HEAD)" = "$expected"
  bash tools/boundary/review_40093.sh
)
```

The wrapper sets AI_CHEM_PY to `$HOME/apps/python39/bin/python3.9` and PYTHONPATH to `$PWD/src:$HOME/apps/phase1_pyext`. It verifies the predecessor and scientific review hashes before and after replay. The tool takes the existing global Controller lock. Its only new evidence file is

```text
$HOME/AI-Chem-runtime/evidence/step1-3-d/open-d-pilot-after-40058/closure-40093-v1.json
```

Expect offline_replay VERIFIED and a report digest matching sha256sum. Keep this digest with the local acceptance records. An identical rerun verifies the existing file. A different report fails closed. On STOP preserve all files, including any existing report. Do not create a terminal marker, clear a reservation, select a favorable collection or change the scientific gates to resolve an inconsistency.

## Evidence checks

1. Verify the exact release and submission receipts, candidate, bundle, predecessor, staged source hashes, static entry, historical approval and single-job authorization, reviewed RQS and Dialect, command, admission arithmetic and permanent fence. Both jobs must have the same calculation and immutable input manifest with distinct job identities and working directories.
2. Replay every completed `plan-review-*/current-production/` archive. Require owner/token/job identity, node134, queue, PE, slots, non-AR accounting, absence in the recorded active and detail queries, wallclock, exit values and the exact held disposition. This checks historical observations only. No scheduler queries are issued.
3. Recheck process lineage, 32 distinct ranks, waits, cwd, runtime preflight and post-checks, node-specific pins, library graph, cache and search evidence, MKL policy, map samples and final images. The report lists optional files present in verified maps. Snapshots may miss transient mappings. No supervisor exit value is inferred.
4. Read the sealed 40058 review and recheck its output pins. Replay the scientific parser on retained 40093 outputs, including the joined log. Require agreement with the node result, exact scientific-measurements.json and the supplied final SCF observations. The reproduction uses the normalized final SCF energies. The legacy calculation-level entropy slot is never used for E0.
5. The report records hashes of the v9 artifacts and archived queries. Compare against independently retained digests where available. A first local digest records the files as found. Internal consistency cannot exclude earlier coordinated same-account edits. Keep private paths, measurements, traces and reports local.

## Interpret the comparison

- Read `comparison.energies_eV` for free energy, energy without entropy and zero-smearing energy and `electronic_eV` for the final electronic line and convergence changes. Inspect both decimal strings, signed delta and equality at printed precision.
- Read `total_magnetization_muB` for the scalar OSZICAR magnetization. A scientific claim about magnetic branch or site moments requires evidence specific to that claim.
- Read `forces_eV_per_A.by_atom` in one-based POSCAR order. Both XML species sequences must match the same pinned static structure. Compare all three Cartesian components for every atom, without fitting, sorting, rotation or sign changes. The summary gives changed atom count, maximum absolute component difference, maximum Euclidean atom difference and component RMS (square root of sum of squared differences divided by 3N). Equality uses exact decimal differences before rounding derived norms.
- Report observed differences even when small. Equal observations support provisional numerical agreement for those observables. The report supplies no pass threshold. EDIFF is an SCF stopping criterion. No tolerance may be fitted to this pair. An approved independent reference, compatible method and provenance, units, magnetic state and justified per-observable criteria remain necessary for a reference-based conclusion. Job 40093 may be retained as a candidate baseline and cannot independently validate itself.

## Closure checklist

- **Step 1-3-D execution evidence.** Retain a successful replay and digest. Record the scoped scheduler, traced-process, sampled-runtime and output findings, including the unobserved supervisor exit. This supports technical completion of the bounded v9 experiment. It grants no final scientific acceptance or permission for other jobs.
- **Step 1-3-D scientific decision.** Review the quantitative comparison. Check existing eligible independent reference records, including the original reference search scope. If none qualify, leave reference comparison unresolved. Preserve the distinction between a measured baseline and acceptance against a reference. Record a separate explicit scientific decision only with supporting evidence. No additional allocation is needed to establish the observations already made.
- **Step 1-3 overall.** Link the [acceptance matrix](acceptance_matrix.md) to target regression results for the reviewed revision and the retained local evidence for S13-15 (actual defaults, options and environment), S13-16 (target runtime, non-AR quota, Dialect, Controller admission and local pilot) and S13-17 (authorized verified-bundle submission and receipt). Record the exact v9 scope. The specialized field submission cannot establish ordinary script equivalence or exercise every generic CLI and state-store path. Retain separate synthetic and local evidence for identity recovery, immutable receipts, lock, ledger, epoch and restore behavior. Missing coverage stays open. The historical synthetic matrix is unchanged.
- **Operational boundary.** An offline replay leaves the permanent fence armed and the single-pilot interlock intact. A future operational transition would require its own locked terminal reconciliation and applicable authorization. It is outside this review. No Cron, next stage, generic submission or unrestricted dispatch is enabled.

If target regression evidence for this revision is missing, run the synthetic suite once from the same checkout. This does not repeat a field pilot.

```bash
PYTHONPATH="$PWD/src:$PWD/tests:$HOME/apps/phase1_pyext" \
  "$HOME/apps/python39/bin/python3.9" -B tools/synthetic_smoke.py --require-target
```
