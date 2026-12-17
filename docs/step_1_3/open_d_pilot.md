# First CaCu(SeO3)2 production pilot on node134

**Stop at preparation.** The command below performs read-only SGE queries. It writes private evidence and a static release, leaves the permanent pilot fence unarmed and provides no submission command. Keep the original bundle, every old release, collection, intent, fence and token in place. Never run the proposed argv by hand.

## MPI closure

The operator reports that Job 40051 passed the master collector on December 17, 2026. Its demonstrated scope is the fixed witness on node134, all.q, mpi_32, 32 slots. The 73-operand preflight, three loader probes, 64 rank files, 134 waits, propagated rank-0 failure through launcher and Bash (73), 32 targeted SIGTERMs with normal exit, and both reaped trees support that scope. The 7-second runtime provides no estimate for VASP. The supervisor's own OS exit remains NOT_INDEPENDENTLY_OBSERVED. Job 39682 remains ACCOUNTING_DISAGREEMENT.

The master verifies the fixed token `7ce73306d30b498b9144d9ce2946153b` and release SHA-256 `63433ed027016789c2f6064cf5f15f610c5b04a4b573d887938e50bcc297aa3d`. It verifies the deployed v6 pins, scripts, entry, predecessor history, admission fence, archived queries and summary, then replays the full collector against fresh absence and non-AR accounting. Query files are written under the new audit. No prior release is rebuilt. The resulting `accepted-40051.json` binds the collector, node pins, result and artifact hashes, terminal history and predecessor fences. Its digest enters the new draft and release. Missing, rotated or contradictory evidence blocks preparation.

## Resume after the master cache rejection

Use the master procedure below with the same three original files and the same reference roots. The helper takes zero or more directory arguments under Bash 4.1 with nounset enabled. Omit directory arguments to use the original default source roots. Keep the existing pilot directory, draft, acceptance, plan-review directories, binaries and all fences.

The master verifies the historical pin list against the retained policy, measures the shared interpreter, private libraries, source and entry, checks static linkage and regenerates the exact header in memory. It imports the deployed pilot_node under -I -S -B, including the supervisor, and inventories source, existing bytecode, extensions and private executable mappings. System mappings newly loaded by the probe require existing node pins. The master's own startup preload is outside the node inventory. This checks import-time dependencies only. Node startup and post-execution checks retain the entire pin set.

Review `bootstrap-scope.json` alongside `mpi-release.json`. The node list contains the archived cache and system files under /lib, /lib64, /usr/lib and /usr/lib64. Their bytes are verified on the execution host. The master cache digest is never a replacement. In particular, the node cache remains `3dbdaf2ed08d3c36893ff3594b83d40899b37674bbe269bba3a3ebfd91a46f6f`. The accepted runtime replay uses recorded node observations. Master ELF candidate measurements remain distinct from historical node pins.

Under the Controller lock, an intact build covering the production imports is reused. Replacement requires every archived external path and digest in the current supervisor probe and every supervisor pair in the production probe. Both probes can gain dependencies such as Python 3.9’s `_bootlocale.py` and its bytecode. The production inventory must strictly expand the original and pass scope, ownership, permission and digest checks before archival. The rebuilt inventory must exactly match both the pre-archive and fresh production probes. Recovery is allowed only before any release publication, fence, qsub receipt, ID or execution evidence. In that case the old bin directory moves intact to `archive-before-pilot-imports/bin` and the new static entry retains the draft token and cwd. An inconsistent build or existing archive collision stops recovery. Never remove evidence to work around a STOP.

## Master procedure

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

## Before any later release

A plan is no authorization. The internal Controller transition requires genuine approved live configuration, matching original bundle and request, RQS and Dialect proofs, live authorization, effective-execution evidence including the exact pilot plan and command digests in the execution review, and explicit token and plan confirmation. The ordinary effective-execution checks still apply. An unresolved historical PATH difference cannot be certified by a successful witness. The CLI deliberately exposes only prepare and collect. No approvals are written. Any future release decision must address the printed blockers, reference suitability and walltime.

The global lock covers reconciliation, duplicate checks, staging and fresh admission. The permanent `node134-field-v1-open-d-pilot-v1.fence` precedes the sole dispatch permit. All competing field and normal Controller paths recognize it. An ambiguous submission, missing ID, partial evidence or armed fence requires reconciliation. Never reset or automatically retry. The node also creates an exclusive entry record before preflight.

Inside that one allocation, validation checks the spool, allocation, environment, local cwd, PE files, wrapper, input hashes, historical pins and actual VASP ownership. Numeric third-party directory owners may differ across hosts. Their replacement and same-UID risks remain. The glibc loader checks Bash, launcher and VASP with the exact role paths including both Open MPI prefixes on ranks. Only the pinned original script, launcher and VASP execs are permitted. Unexpected helpers, dependencies or mappings stop the run. The original script is invoked as `/bin/bash ./run.sh`. PID/start time, exec argv, OMPI rank and world size, ancestry, executable mappings and raw waits establish the 32 ranks without witness files. Snapshots cannot rule out transient mappings. Timeout, incomplete waits, forced cleanup, signal termination or nonzero exit block acceptance.

Collection requires fresh terminal accounting and absence, a matching fence, independent waits, before/after integrity and unchanged outputs. The process result, scheduler result and scientific disposition remain separate. A failed supervisor can leave incomplete receipts even with scheduler exit zero. Inspect the private failure record and wait trace. Scientific review checks VASP 5.4.4, species order, INCAR echoes including magnetic configuration, one static calculation, explicit EDIFF convergence, final electronic changes below 1E-06, finite energies, forces and applicable magnetic data. Unsupported output layouts, oversized files or missing echoes require review. The XML and OUTCAR analysis limits are 256 MiB each and OSZICAR is limited to 32 MiB. The collector never declares scientific acceptance on its own.
