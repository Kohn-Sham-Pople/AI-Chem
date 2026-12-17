# node134 user-space runtime integrity and MPI rehearsal release v6

**Historical procedure.** Job 40051 completed the MPI witness rehearsal. Use the [production pilot preparation](open_d_pilot.md) for the next step. Do not repeat these diagnostics.

**Stop at the unarmed plan.** This operation stages one non-scientific rehearsal for the existing open_d_v1 review of CaCu(SeO3)2, calculation `ac13_d_fm01`, stage `s01_e6`. Scientific dispatch remains PENDING.

## Recovering from Job 40050

Job 40050 passed the 73-operand node preflight. The three v5 probes recorded 3, 14 and 15 dependencies for Bash, launcher and witness respectively. The witness **probe** used the launcher path. The first witness **exec** showed two additional Open MPI prefixes. The v5 validator rejected that exec before continuing the stopped child. There were three execs, four forks, zero wait receipts, no rank files and forced cleanup. The scheduler reported 0/0. Acceptance stays REJECTED. MPI initialization, rank termination, complete rank cleanup, the signal case and the supervisor's OS exit remain unverified.

The v6 release checks the following literal LD_LIBRARY_PATH values. I is `/opt/intel/composer_xe_2013_sp1.3.174/compiler/lib/intel64`, M is `/opt/intel/composer_xe_2013_sp1.3.174/mkl/lib/intel64/` and O is `/opt/mpi/intel-14.0.3/openmpi-1.10.7/lib`.

| Role | Exact components |
| --- | --- |
| Bash | I |
| Launcher | I:M:I |
| Witness | O:O:I:M:I |

The duplicate prefixes are checked as observed. The supervisor never injects them. The v5 probe policy is confined to archived replay of Job 40050. The successor must reproduce the node's canonical runtime pins and pass its own rank-specific loader probe. Search candidates, actual selections, runtime maps, rank evidence and termination receipts remain independently required.

Run from the updated repository root on the master. Use the existing offline configuration. Review the five printed permanent fence hashes against the retained job records before confirming them in order. Stop on missing or inconsistent evidence. This procedure prepares a plan only.

```bash
(
  set -eu
  umask 077
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
  read -r -p 'Absolute path of offline Controller config from Job 40050: ' SUBMIT_CONFIG
  export SUBMIT_CONFIG
  mpi_lock=$(
    PYTHONPATH="$PWD/tools/boundary:$PWD/src:$HOME/apps/phase1_pyext" "$AI_CHEM_PY" -B -c '
import field_rehearsal
print(field_rehearsal.offline_profile()["roots"]["lock"])
'
  )
  sha256sum "$mpi_lock/node134-field-v1-open-d-mpi-v1.fence" \
            "$mpi_lock/node134-field-v1-open-d-mpi-after-39913.fence" \
            "$mpi_lock/node134-field-v1-open-d-mpi-after-39918.fence" \
            "$mpi_lock/node134-field-v1-open-d-mpi-after-40016.fence" \
            "$mpi_lock/node134-field-v1-open-d-mpi-after-40017.fence"
  read -r -p 'Job 39913 fence SHA-256: ' mpi_first_sha
  read -r -p 'Job 39918 fence SHA-256: ' mpi_cwd_sha
  read -r -p 'Job 40016 fence SHA-256: ' mpi_runtime_sha
  read -r -p 'Job 40017 fence SHA-256: ' mpi_search_sha
  read -r -p 'Job 40050 fence SHA-256 to authorize successor preparation: ' mpi_rank_sha
  bash tools/boundary/prepare_open_d_site.sh prepare-rank-recovery \
      --confirm-prior-fence "$mpi_first_sha" --confirm-cwd-fence "$mpi_cwd_sha" \
      --confirm-runtime-fence "$mpi_runtime_sha" --confirm-search-fence "$mpi_search_sha" \
      --confirm-rank-fence "$mpi_rank_sha"
)
```

Expect `fence_state=UNARMED`, a fresh token under `open-d-mpi-rehearsal-after-40050`, and all five previous rejections. Review `terminal_jobs["40050"]` for FIRST_EXEC_OBSERVED, FORCED and the hashes of node-runtime.json, rank-failure.wait.json, failure, accounting and fence. Check the v6 role_paths in mpi-release.json. The report uses the recorded trace and fresh terminal checks. Accounting and the empty rank directory do not prove complete cleanup. Resolve any outstanding process uncertainty before considering a separate submission decision. Never run the printed argv manually or clear a fence. Use `plan-rank-recovery` with the same arguments for read-only deployment revalidation and a new private audit. Stop here.

Job 40017 remains a pre-launch rejection with five recursive search issues. Its 73-record inventory, original release and fence remain bound to the history.

### Library search evidence

The inventory checks approved dependency names directly in the reviewed library paths, embedded search roots and default system directories. The glibc 2.12 x86-64 search model adds the finite `tls/x86_64`, `tls` and `x86_64` suffixes. Cache entries for approved names are inspected separately. A permission or ownership failure on a directory or file in scope blocks acceptance. Unrelated descendant trees are outside this inventory. The pinned loader's `--list` probes retain `LD_DEBUG=libs` traces, so an additional directory, out-of-scope attempt or unexpected selection blocks before witness launch. The post-execution inventory uses the same rule. Collection replays the node observations without scanning the master's library trees.

Review `candidate_search.rtkaio` and `rtkaio_selection` in the successor's node report. The nested rtkaio installation has no direct search route under the reviewed paths. An entry for that alternative under a relevant cache name or an in-scope alias makes it a candidate. The report retains its canonical target, protection and content hash when those measurements can be made safely. Cache-listed variants are treated conservatively as candidates when their eligibility is uncertain. An unapproved candidate blocks before the loader probes and its selection stays unmeasured. Otherwise the recorded startup probes show whether the alternative was selected. The previously pinned librt identity remains required, and sampled runtime maps still reject an unexpected executable image.

## Archived procedure for Job 40016

Job 40016 passed the historical node Bash pin, then failed the master-derived runtime inventory before MPI launch. The procedure verifies the archived release, fence, source, cwd receipt and rejection traceback. It requires fresh scheduler absence and exact non-AR accounting for Jobs 39913, 39918 and 40016. Scheduler exit 0 does not change their recorded acceptance. The three prior fences and releases stay in place.

The following records the earlier Job 40016 procedure. Use the Job 40050 recovery procedure above now.

```bash
(
  set -eu
  umask 077
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
  read -r -p 'Absolute path of offline Controller config from Job 40016: ' SUBMIT_CONFIG
  export SUBMIT_CONFIG
  mpi_lock=$(
    PYTHONPATH="$PWD/tools/boundary:$PWD/src:$HOME/apps/phase1_pyext" "$AI_CHEM_PY" -B -c '
import field_rehearsal
print(field_rehearsal.offline_profile()["roots"]["lock"])
'
  )
  sha256sum "$mpi_lock/node134-field-v1-open-d-mpi-v1.fence" \
            "$mpi_lock/node134-field-v1-open-d-mpi-after-39913.fence" \
            "$mpi_lock/node134-field-v1-open-d-mpi-after-39918.fence"
  read -r -p 'Job 39913 fence SHA-256: ' mpi_first_sha
  read -r -p 'Job 39918 fence SHA-256: ' mpi_cwd_sha
  read -r -p 'Job 40016 fence SHA-256 to authorize successor preparation: ' mpi_runtime_sha
  bash tools/boundary/prepare_open_d_site.sh prepare-runtime-recovery \
      --confirm-prior-fence "$mpi_first_sha" --confirm-cwd-fence "$mpi_cwd_sha" \
      --confirm-runtime-fence "$mpi_runtime_sha"
)
```

Stop at the unarmed plan under `open-d-mpi-rehearsal-after-40016`. It binds all three rejected predecessors and uses a new token and permanent fence. Preparation reuses the GCC witness, compiler evidence and MPI/MCA candidate inventory. It builds the successor static entry and checks fresh admission with the original Controller locks.

### Runtime evidence in the successor allocation

The release carries the master inventory as candidate evidence. MPI, Intel, witness and private source pins remain exact. Historical protected system pins come directly from the digest-bound recovery policy. Previously unmeasured protected system files can receive a pin on node134 only at approved canonical identities. The supervisor checks numeric ownership, permissions, writability, ELF type and declared dependencies. These first observations record integrity for the allocation. They provide no independent authentication of installed packages.

The supervisor saves `node-runtime.json` before either rehearsal case. It records the job and host, fixed and historical matches, first observations, the potential dependency inventory and actual selections from the pinned node loader. Safe loader probing requires the candidate inventory and search-path checks to pass. Object, dependency and MCA discrepancies collected before that boundary appear together in the report. The preflight deadline reserves at least 90 seconds before the observation deadline. A failed or incomplete preflight ends the attempt before witness execution.

The same node pins govern exec validation, sampled executable maps, rank evidence and the before/after checks. Collection replays the recorded loader selections and node map evidence with the job-bound manifest. The old bootstrap validator and the existing scientific hold remain in force.

## Archived procedure for Job 39918

Job 39918 reached the MPI-only supervisor on node134 and failed in `check_bash_entry`. The archived `OPEN_D_CWD_CHANGED` combines several predicates. The available report does not identify which predicate failed. Recovery verifies both prior fences and releases, the pinned Job 39918 supervisor and validator, the traceback and absence of launch artifacts. It also requires fresh owner-wide absence, missing job detail and matching non-AR accounting. A terminal scheduler record with exit 0 leaves both rehearsals `REJECTED` and both witnesses `NOT_REACHED`. Both old fences stay armed.

The following records the earlier Job 39918 procedure. Use the Job 40016 recovery procedure above now.

```bash
(
  set -eu
  umask 077
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
  read -r -p 'Absolute path of offline Controller config from Job 39918: ' SUBMIT_CONFIG
  export SUBMIT_CONFIG
  mpi_lock=$(
    PYTHONPATH="$PWD/tools/boundary:$PWD/src:$HOME/apps/phase1_pyext" "$AI_CHEM_PY" -B -c '
import field_rehearsal
print(field_rehearsal.offline_profile()["roots"]["lock"])
'
  )
  sha256sum "$mpi_lock/node134-field-v1-open-d-mpi-v1.fence" \
            "$mpi_lock/node134-field-v1-open-d-mpi-after-39913.fence"
  read -r -p 'Job 39913 fence SHA-256: ' mpi_first_sha
  read -r -p 'Job 39918 fence SHA-256 to authorize successor preparation: ' mpi_cwd_sha
  bash tools/boundary/prepare_open_d_site.sh prepare-cwd-recovery \
      --confirm-prior-fence "$mpi_first_sha" --confirm-cwd-fence "$mpi_cwd_sha"
)
```

Stop at `fence_state=UNARMED`. The plan returns a new token in `open-d-mpi-rehearsal-after-39918` and reconciliation evidence below its audit directory. Review both `terminal_jobs` records and the fresh 320-slot admission. Preserve the predecessor roots and fences. The preparation copies the exact GCC witness from Job 39918 and checks the retained MPI-only library and MCA pins. It builds the successor static entry.

The release pins the canonical cwd path, UID, GID and mode. The existing manifest, fence, content and ownership checks continue to bind the deployment. The supervisor records device and inode on node134 at entry, verifies the named directory against the process cwd, checks tracee cwd at observation points and records the final identity. Rejection reports include actual and expected values for each failed predicate. The collector replays the recorded node identities and maps with the job-bound receipts and portable file pins. Device and inode values from the master's mounts are outside that comparison.

The CentOS 6.9 loader and SGE allocation checks still use the pinned node loader, cache and spool evidence. Job 39918 stopped before the loader probes and traced launch, so those later checks still require field verification. The reviewed Open MPI 1.10.7 source uses local cwd and exec checks in its ODLS launch path and defaults to aborting the job after a nonzero rank exit. The existing witness calls `MPI_Finalize` before returning. Its actual rank exit receipts and launcher failure propagation still need observation under the installed configuration.

## Archived procedure for Job 39913

Job 39913 completed in SGE with `failed=0` and `exit_status=0`. The supervisor reported `OPEN_D_INSTALLER_SCOPE` during the VASP path check. Recovery requires the original fence, release, pinned source, qsub receipts, start report, failure report and joined traceback. The master also checks fresh all-state absence, missing job detail and exact non-AR accounting for node134 and 32 slots. The pinned supervisor code performs the failed check before it starts the witness or creates rank evidence. A conflicting execution artifact stops reconciliation. The outcome is `REJECTED` with witness execution `NOT_REACHED` and supervisor OS exit `NOT_INDEPENDENTLY_OBSERVED`.

The following records the earlier procedure used before Job 39918. Use the successor procedure above now. The confirmation authorizes preparation against the displayed predecessor fence digest. The command stops at an unarmed plan.

```bash
(
  set -eu
  umask 077
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
  read -r -p 'Absolute path of the offline Controller config from Job 39913: ' SUBMIT_CONFIG
  export SUBMIT_CONFIG
  mpi_prior_fence=$(
    PYTHONPATH="$PWD/tools/boundary:$PWD/src:$HOME/apps/phase1_pyext" "$AI_CHEM_PY" -B -c '
import field_rehearsal
from ai_chem_input.submission import field
print(field.fence_path(field_rehearsal.offline_profile(), field.MPI_LEG))
'
  )
  sha256sum "$mpi_prior_fence"
  read -r -p 'Type the displayed Job 39913 fence SHA-256 to authorize recovery preparation: ' mpi_prior_sha
  bash tools/boundary/prepare_open_d_site.sh prepare-recovery --confirm-prior-fence "$mpi_prior_sha"
)
```

Review `terminal_jobs["39913"]` and the raw scheduler records in the returned audit directory. The recovery root is `$HOME/AI-Chem-runtime/evidence/step1-3-d/open-d-mpi-rehearsal-after-39913`. It keeps a separate draft, new token and permanent fence path ending in `node134-field-v1-open-d-mpi-after-39913.fence`. Leave the original fence armed and preserve its evidence and deployed source. Recovery copies the pinned GCC witness and compiler provenance, checks MPI and MCA inventory against the prior release, and builds only its new static entry. A repeated preparation with the same verified evidence reuses the successor draft and token. Stop if the evidence changes, the plan is blocked, or the recovery fence already exists.

The rehearsal now checks only the MPI executable, witness and their runtime dependencies. The scientific candidate and historical VASP review remain available. A later production review must pin VASP ownership measured on the execution node and verify it again against the node's live files. Scientific dispatch remains PENDING.

## Original master procedure before Job 39913

The following records the original preparation procedure. Use the recovery procedure above for Job 39913. Use the ordinary development checkout on the master. Run in Bash with the working Python 3.9.19. Start from a normal login environment. The tool supplies the witness compiler environment internally. Do not source Intel compiler setup or export GCC overrides for this procedure. At the prompt give the **existing offline Controller config from Job 39682**. Its reviewed RQS and Dialect evidence and original lock/state roots are required. Leave the deployed historical releases in place.

```bash
(
  set -eu
  umask 077
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  git diff --quiet HEAD -- src tools/boundary
  git fetch origin refs/heads/codex/step1-3-submission
  git merge --ff-only FETCH_HEAD
  test "$(git rev-parse HEAD)" = "$(git rev-parse FETCH_HEAD)"
  git rev-parse HEAD
  export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
  export PYTHONPATH="$PWD/src:$HOME/apps/phase1_pyext"
  read -r -p 'Absolute path of offline field config from Job 39682: ' SUBMIT_CONFIG
  export SUBMIT_CONFIG
  bash tools/boundary/prepare_open_d_site.sh prepare
  root="$HOME/AI-Chem-runtime/evidence/step1-3-d/open-d-mpi-rehearsal-v1"
  printf '%s  %s\n' f0151dc7cc921d6b0873aed1dcebdcb8fc66022a4b09591e4ec3652a5558a13f "$root/bin/mpi-witness" | sha256sum -c -
  sha256sum "$root/intent.draft.json" "$root/mpi-release.json" "$root/bin/rehearsal-entry" "$root/bin/mpi-witness"
  "$AI_CHEM_PY" -B - "$root" <<'PY'
import json, os, sys
from pathlib import Path
root = Path(sys.argv[1])
intent = json.loads((root/'intent.draft.json').read_bytes())
release = json.loads((root/'mpi-release.json').read_bytes())
if (os.path.lexists(intent['fence']) or release['dispatch_allowed'] is not False
        or release['scientific_gate'] != 'PENDING'
        or release['token'] != intent['token'] or intent['token'] != '367e645d9d1e4c94b00108bbab7fab7c'):
    sys.exit('STOP identity, fence or scientific hold changed')
print(json.dumps(release['compiler'],indent=2,sort_keys=True))
print('Witness',release['witness_elf'])
print('MCA inventory',json.dumps(release['mca_inventory'],indent=2,sort_keys=True))
for path,obj in sorted(release['runtime_files'].items()):
    if path == obj['path'] and 'elf' in obj:
        print(path,obj['sha256'],obj['elf']['search'],obj['components'][-1])
print('UNARMED', intent['fence'])
print('Pinned runtime objects',len(release['runtime_files']))
print('Original token',intent['token'])
print('Job 39682',release['historical_39682'])
PY
)
```

The helper supports `inspect` for master-only static observations and `plan` to recheck an already staged release. `prepare` builds once, then performs a plan. It uses the existing static library directory `$HOME/apps/glibc-static-2.12-1.209.el6/usr/lib64`, the absolute site mpicc wrapper, and read-only qstat and qacct queries. It does not call qsub. The output includes the fresh budget, audit path, exact proposed argv, release hash and plan hash. Keep the audit and all private runtime paths local. A STOP requires investigation of that issue. Preserve partial builds, evidence, and any armed fence. Never execute the printed argv manually.

## Compiler and ELF review

Keep the earlier ICC failures, private `build-*` directories and `gcc-check.FWIiskMS/mpi-witness` intact. Preparation uses a fresh private staging directory and publishes `bin` once. An existing `bin` is revalidated in place. A stale or incompatible release must stop. Do not delete a directory, regenerate the draft or replace the binary to force a match.

Only compiler subprocesses get `OMPI_CC=/usr/bin/gcc`, `LD_LIBRARY_PATH=/opt/intel/composer_xe_2013_sp1.3.174/compiler/lib/intel64`, `LC_ALL=C` and `PATH=/usr/bin:/bin` as their build environment. The independent runtime library policy still applies. Review `bin/compiler.json` against the release's compiler record and `bin/compiler.txt` for the wrapper expansion. Expect GCC 4.4.7, the original absolute mpicc wrapper, the canonical executable paths and hashes, the exact compilation arguments, source SHA-256 `f53f7d4a926526d4dc0a4b8ea05f4ab3c52e9bd4576cfe29ae19386fd1aaa06f` and the verified binary digest above. The build argv retains its original staging path.

Check the five canonical records printed above under `/opt/mpi/intel-14.0.3/openmpi-1.10.7/lib`. Each must have a single RPATH to that directory and protected ownership. The master measures each SHA-256 during preparation. Review those values locally before relying on this release.

- `libmpi.so.12.0.7`
- `libmpi_mpifh.so.12.0.1`
- `libmpi_usempi_ignore_tkr.so.6.2.0`
- `libmpi_usempif08.so.11.1.1`
- `libopen-rte.so.12.0.4`

RPATH alone can precede the library environment and apply transitively. On the private witness both tags must be present. RUNPATH supersedes that object's RPATH and applies only to direct dependencies after the library environment. The master requires a unique canonical target and digest for each dependency. It does not simulate loader precedence by flattening the search path. A later node check uses the pinned glibc loader's actual selections, the recursive dependency graph, measured runtime maps and before/after file checks. The five master records do not establish that all five are loaded on a rank. Other ELF objects retain their prior search restrictions. The default bootstrap validator remains strict.

Stop after the unarmed plan. Preserve the reported operand, canonical target and validation error if any check fails. Do not repeat bootstrap, environment or Bash diagnostics.

## Evidence-bound transition

| Retained artifact | SHA-256 or identity |
| --- | --- |
| `open-d-review.B5Ge0zw1/candidate.json` | `6c81571a507cebd797d3c3568175fbf0b70d5f624799bc7b7f19bfafb1b9dbc9` |
| Original private site.json under `open-d-site-review.*` | `74cf5eff01c33a5682745afe24b1575b2a08050280e01bb9bfe8bf0fae04d9f3` |
| Original `intent.draft.json` | `181841d6628138e6e55b619e563f30fac46fcb856995d303565bdbe33ce711e8` |
| One token | `367e645d9d1e4c94b00108bbab7fab7c` |
| One fence under the Controller lock root | `node134-field-v1-open-d-mpi-v1.fence` |

The immutable successor **release** references the same draft, scripts, token and fence. Its canonical hash binds the new static entry, original witness source via the draft, witness binary, private source tree, isolated imports, account runtime, fixed environment, client, library paths and hashes. The archived site JSON retains its earlier conclusions. The software independently rechecks the historical master path identities and hashes. Old draft generation has been retired.

The shared Controller lock covers preparation and any future dispatch. Jobs 39612, 39639, 39657, 39663, 39669, 39676, 39677 and 39682 must reconcile against all-state owner XML, missing job detail, the original fences and exact non-AR accounting. The field guard also checks other outstanding field operations. Missing or rotated records stop preparation. The MPI fence is registered with the Controller's competing paths. Every later attempt requires matching token and plan digests, revalidation of the deployment and RQS/Dialect proofs, and fresh admission including pending, held, error and unseen Controller reservations. The requested 32 slots must fit within 320. The job is direct binary, non-AR, non-rerunnable, all.q@node134 with mpi_32 and five minutes total. The permanent fence precedes the one-use permit. Ambiguous submission consumes the opportunity. There is no automatic retry or automatic clearance of historical fences.

## User-space integrity model

No administrative operation, external installer confirmation, NSS lookup for UID 521 or change to shared paths is required. Numeric UID 521 is an observation on exactly `/opt/vasp/vasp.5.4.4` and `/opt/vasp/vasp.5.4.4/bin`, both 0755 with their recorded numeric GID. The VASP binary must be root:root 0755 with SHA-256 `707b575122551ce16a083056fd7615db9251ee6cafa81bd99a9e9cdc653dc535`. The canonical orterun hash is `6d486a0cdf9465a934fe9e97574b13682940aa3b13ba2ede88ba32404580548e`. Other shared components retain the root-owned, non-group/world-writable rules. Check effective write access as UID 1078. Record every alias hop and check canonical content, permissions and ownership. Compare device/inode identities within each machine. Keep user-owned state, code and evidence private and protect them with existing immutable writes and hashes.

The directory owner can replace entries between checks. Pre/post checks and mapped device/inode/hash checks can expose changes, but transient replacements and malicious same-UID tampering remain possible. Successful measurements support reproducibility within this single-account model. They confer no installer identity or system-wide trust.

The launcher retains its literal RPATH. The VASP binary has both RPATH and RUNPATH, with RUNPATH controlling its direct lookups after the library environment. The only reviewed embedded directory is `/opt/mpi/intel-14.0.3/openmpi-1.10.7/lib`. The separate site reader rejects ambiguous, missing and unreviewed alternatives. It checks recursive dependencies and pins discovered MCA components and dependencies. The actual node loader, cache, hwcap search tree and node-resolved libraries are measured separately. Master libxtables is excluded. Additional isolated Python and libffi candidates must match on the node. The pinned loader's `--list` inspects the VASP ELF without entering the VASP program.

For an empty external MCA inventory, preparation requires defined component object symbols in each of the pinned `libmpi`, `libopen-rte` and `libopen-pal` libraries. The release records the symbols, canonical library paths and SHA-256 digests. It also records whether the protected system component directory exists and the exact external component set. Review the `mca_inventory` record printed by the master procedure. The supervisor compares this inventory before and after the rehearsal and preserves both measurements. Defined symbols establish that components are built into the libraries. Selection remains a runtime question, and the existing checks on user overrides and loaded objects still apply.

The original script remains byte-identical, with digest `c9324f17ec9e1701a05722400812b741acc5f59e3139f807c75216b8b889aee0`. Pinned non-login Bash interprets its five executable lines. Unchecked `cd` may continue on failure. Verify the private initial cwd identity, literal unquoted expansions and actual exec cwd. The final simple command ordinarily supplies Bash status. Direct `SHELL=/bin/csh` remains visible. The ordinary Bash basename/spooled operand and direct absolute Bash/relative operand differ. The earlier STDIO, FD 255 and sixteen caught-signal differences still apply only at their sampling points.

The static entry preserves SGE variables as inert observations and starts pinned Python with `-I -S -B`. Validate the full environment, PE hostfile, 32 machinefile entries, TMPDIR/rsh, job identity, spool arguments, job-specific PATH prefix and historical literal job_path. The validated Bash child alone starts with LD_LIBRARY_PATH equal to `/opt/intel/composer_xe_2013_sp1.3.174/compiler/lib/intel64`. Post-script order is that Intel directory, `/opt/intel/composer_xe_2013_sp1.3.174/mkl/lib/intel64/`, and the same Intel directory again. The repeated component avoids empty-tail cwd lookup. A production walltime of 01:00:00 is still a proposal.

## What a later operator-authorized rehearsal measures

The two witness cases are sequential in one allocation. Only pinned Bash, orterun and the fixed witness execs are supported. A helper or remote launcher exec outside this scope stops the rehearsal before its user code proceeds. No pre-existing process is attached. Linux child tracing must be available to the ordinary account. A denied tracing operation blocks the result. A timeout, unavailable native library, path drift or an incomplete trace also blocks the result.

1. The supervisor follows child fork, vfork, clone, exec and exit events, recording PID/start times, ancestry, descriptor and signal samples, loaded object maps and raw kernel wait statuses. It follows local descendants across process group changes. The only allowed rank operand is the private witness. The rank-failure case expects rank 0 to exit 73 and the other 31 to exit zero. The launcher must return nonzero and Bash must propagate its actual status. A same-PID tail exec has one kernel wait record.
2. In the signal case the observer checks the 32 witness records and caught TERM masks and sends SIGTERM individually to those live traced identities. All must record receipt and exit zero. This tests targeted delivery. Scheduler-originated signals, launcher forwarding and VASP signal behavior remain separate questions.
3. The observer reaps the tracked tree before proceeding. On failure it targets only still-owned identities and requires cleanup, with a bounded forced-cleanup path. Forced cleanup precludes acceptance. Linux 2.6.32 lacks tracer-exit kill guarantees. A supervisor crash, external daemon or incomplete membership evidence leaves cleanup unresolved. Never use user-wide or process-name kills. The operator must reconcile an uncertain allocation before any subsequent activity.
4. The 225-second observation deadline and 230-second alarm reserve time within the five-minute job. Files include `mpi-start.json`, before/after integrity records, raw loader evidence, both wait records, 64 exclusive rank files, rank manifest and a digest-bound result or failure. The Controller collector requires terminal absence and non-AR accounting, checks artifact digests and replays the status chain. An SGE exit of zero cannot repair a missing or bad independent result. Job 39682 remains **ACCOUNTING_DISAGREEMENT** with Bash 73 and SGE zero. The supervisor's own OS exit remains independently unmeasured.

## Production boundary

The runtime module shares numeric ownership, file snapshots, measured object verification and the `production_integrity` postcheck for a subsequent VASP release. This postcheck requires the actual launcher and all 32 distinct VASP rank images, the approved initial closures, actual mapped files and stable pre/post state. The rehearsal cannot produce that evidence. Mapping samples can miss transient loads. A future production release must bind those observations to the scientific job and cover VASP-only dependencies, termination, output integrity and scientific criteria. The existing native scientific hold, immutable inputs and [pilot checklist](open_d_production.md) remain in force. The current operator procedure ends before submission.
