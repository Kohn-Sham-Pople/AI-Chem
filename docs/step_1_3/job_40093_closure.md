# Job 40093 verified offline closure

**Controlled execution PASS. Offline replay VERIFIED.** The operator completed the v9 review at `324cee647bc1f8a45711b1c5ea344ab992ace0a6`. The [final matrix](acceptance_matrix.md) records the Step 1-3 decision. Preserve the release, payload, historical approvals, fence and collection directories. No more replay, inventory, reconciliation, computation or regression is required for this closure.

| Retained private evidence | Operator-confirmed SHA256 |
|---|---|
| `predecessor.json` | `e6930204042317257cf70ed0d8d63c4d764ece7249a67c70492f5ffc86f72a98` |
| `scientific-review.json` | `8dbf2430359904114989bcaa9e9767ad0d4de3c6d63ec546f7284ba8cd169081` |
| `closure-40093-v1.json` | `3fad89ef190640e5b026f0530e7056011167af88e5808973d34a7fb0bc0f5774` |

All three records remain under `$HOME/AI-Chem-runtime/evidence/step1-3-d/open-d-pilot-after-40058/`. Digests identify the private records. No private report was retrieved or independently rehashed in Cloud.

## What the reported result supports

The operator reports 62,772 seconds on node134 in all.q with mpi_32 and 32 slots. SGE recorded failed 0 and exit_status 0. The collector found MATCHING_SUCCESSFUL_TERMINATION for Bash, the launcher, 32 VASP ranks and traced children, with 67 natural zero waits and REAPED cleanup. No forced phase or supervisor failure was reported. The supervisor's own final OS exit remains NOT_INDEPENDENTLY_OBSERVED. These findings apply to this execution. Job 39682 remains an accounting disagreement.

Runtime integrity was OBSERVED_AT_SAMPLES with SNAPSHOTS_ONLY coverage. The replay verified the MKL AVX2 mapping for Job 40093. This observation cannot establish continuous mapping coverage or identify the historical AVX2 bytes on Job 40058.

The collector verified the outputs and SCF convergence with no scientific issues. Its acceptance stays HELD, reference_comparison UNRESOLVED and scientific_gate PENDING. Job 40058 remains execution REJECTED with verified offline outputs. Its forced cleanup and incomplete map coverage prevent promotion to an independently accepted reference.

Reported decimal observations with changes computed as 40093 minus 40058 are shown below. The two energy changes describe SCF convergence within each run.

| Observation | 40058 | 40093 | Difference |
|---|---:|---:|---:|
| DAV iterations | 27 | 27 | 0 |
| Final electronic iteration energy (eV) | −430.082895180 | −430.082895180 | 0 |
| dE (eV) | −0.50537E−06 | −0.50528E−06 | +9E−11 |
| d eps (eV) | −0.19247E−06 | −0.19247E−06 | 0 |
| Total magnetization (μB) | 8.0000 | 8.0000 | 0 |

The normalized free energy, energy without entropy and zero-smearing energy each printed **−430.08289518 eV** for both jobs. The final electronic iteration line above is a separate observation. The legacy XML entropy slot is excluded from physical E0.

| Force comparison in POSCAR order | Operator-confirmed value |
|---|---:|
| Atoms with at least one changed component | 17 / 80 |
| Maximum absolute component difference | 1E−8 eV/Å |
| Maximum Cartesian vector difference | 1.414213562373095E−8 eV/Å |
| RMS over 240 component differences | 2.958039891549808E−9 eV/Å |

The force arrays differ at printed precision. These measurements support provisional numerical agreement only. Equal total magnetization leaves the magnetic branch unresolved. No independent reference has been established. No tolerance or scientific pass follows from these differences.

## Preservation only

The completed replay used `tools/boundary/review_40093.sh`. The wrapper checked the predecessor and review on both sides of replay. The tool held the Controller lock and wrote its own immutable report. An optional file integrity check after copying or restoring evidence reads the existing report only.

```bash
(
  set -eu
  cd "$HOME/AI-Chem-runtime/evidence/step1-3-d/open-d-pilot-after-40058"
  printf '%s  %s\n' 3fad89ef190640e5b026f0530e7056011167af88e5808973d34a7fb0bc0f5774 closure-40093-v1.json | sha256sum -c -
)
```

On a mismatch preserve all copies for investigation. Do not regenerate reports or change a fence to resolve a hash mismatch.

## Checks performed by the verified replay

1. The tool checked the exact release and submission receipts, candidate, bundle, predecessor, staged source hashes, static entry, historical approval and single-job authorization, reviewed RQS and Dialect, command, admission arithmetic and permanent fence. Both jobs must have the same calculation and immutable input manifest with distinct job identities and working directories.
2. It replayed every completed `plan-review-*/current-production/` archive, requiring owner/token/job identity, node134, queue, PE, slots, non-AR accounting, absence in the recorded active and detail queries, wallclock, exit values and the exact held disposition. This checks historical observations only. No scheduler queries are issued.
3. It rechecked process lineage, 32 distinct ranks, waits, cwd, runtime preflight and post-checks, node-specific pins, library graph, cache and search evidence, MKL policy, map samples and final images. The report lists optional files present in verified maps. Snapshots may miss transient mappings. No supervisor exit value is inferred.
4. It read the sealed 40058 review, rechecked its output pins and replayed the scientific parser on retained 40093 outputs, including the joined log. It required agreement with the node result, exact scientific-measurements.json and the supplied final SCF observations. The reproduction uses the normalized final SCF energies. The legacy calculation-level entropy slot is never used for E0.
5. The report records hashes of the v9 artifacts and archived queries. Compare against independently retained digests where available. A first local digest records the files as found. Internal consistency cannot exclude earlier coordinated same-account edits. Keep private paths, measurements, traces and reports local.

## Interpret the comparison

- Read `comparison.energies_eV` for free energy, energy without entropy and zero-smearing energy and `electronic_eV` for the final electronic line and convergence changes. Inspect both decimal strings, signed delta and equality at printed precision.
- Read `total_magnetization_muB` for the scalar OSZICAR magnetization. A scientific claim about magnetic branch or site moments requires evidence specific to that claim.
- Read `forces_eV_per_A.by_atom` in one-based POSCAR order. Both XML species sequences must match the same pinned static structure. Compare all three Cartesian components for every atom, without fitting, sorting, rotation or sign changes. The summary gives changed atom count, maximum absolute component difference, maximum Euclidean atom difference and component RMS (square root of sum of squared differences divided by 3N). Equality uses exact decimal differences before rounding derived norms.
- Report observed differences even when small. Equal observations support provisional numerical agreement for those observables. The report supplies no pass threshold. EDIFF is an SCF stopping criterion. No tolerance may be fitted to this pair. An approved independent reference, compatible method and provenance, units, magnetic state and justified per-observable criteria remain necessary for a reference-based conclusion. Job 40093 may be retained as a candidate baseline and cannot independently validate itself.

## Closure decision

- **Step 1-3-D execution.** The confirmed replay and digest complete the controlled production execution check. The collector stays HELD. Its scope excludes independent observation of supervisor exit.
- **Step 1-3 infrastructure.** All 18 [criteria](acceptance_matrix.md) pass for the defined submission scope, including the [partitioned target regression](target_regression.md). There is no outstanding mandatory command.
- **Scientific review.** Job 40058 remains rejected. Job 40093 may serve as a candidate baseline for future work. A later reference-based claim requires independently eligible comparison evidence, scientifically justified criteria and assessment of the relevant magnetic state. Final scientific acceptance remains PENDING.
- **Operation.** The single-pilot interlock and permanent fence remain intact. No terminal marker, reservation release, new authorization, downstream run, Cron or broader dispatch is part of this decision.
