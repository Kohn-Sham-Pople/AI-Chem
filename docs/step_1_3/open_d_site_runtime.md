# node134 open_d_v1 runtime review and MPI rehearsal plan

**Operator stopping point: one unarmed draft.** This procedure applies to CaCu(SeO3)2, calculation `ac13_d_fm01`, stage `s01_e6`. The original candidate, scientific bundle, earlier releases, tokens, fences and collection decisions are inputs. Site runtime approval, installer authority and scientific execution are pending.

## Master procedure

Use the ordinary development checkout on the master and the Python environment used for Job 39682. Leave deployed validator releases in place. In that checkout:

```bash
(
  set -eu
  test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
  git diff --quiet HEAD -- src tools/boundary
  git fetch origin refs/heads/codex/step1-3-submission
  git merge --ff-only FETCH_HEAD
  git rev-parse HEAD
  export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
  bash tools/boundary/prepare_open_d_site.sh prepare
)
```

Use the existing **offline field Controller config from Job 39682** at the prompt, or set `SUBMIT_CONFIG` to its absolute path beforehand. The helper restores `$HOME/apps/phase1_pyext` on the master for SQLite. It leaves the master library environment intact. The operator may use `inspect` in place of `prepare` for an entirely scheduler-free inspection.

The helper checks the candidate SHA-256 before and after, reads the original script and manifest, and prints a new private review directory. Inspect its `site.json`. On successful preparation, `rehearsal.json` identifies the draft, its digest, the read-only scheduler audit and the token. Under the shared Controller lock, preparation checks the other field fences and reconciles Jobs 39612, 39639, 39657, 39663, 39669, 39676, 39677 and 39682 using owner-wide active XML, missing detail and matching non-AR accounting. It preserves the original accounting status. Rerunning preparation reuses the intent and token only when their contents still match. A consumed or ambiguous fence, missing accounting, changed master observation or changed historical identity stops preparation. Keep all partial evidence if a check stops. The new root is `$HOME/AI-Chem-runtime/evidence/step1-3-d/open-d-mpi-rehearsal-v1`. The only scripts staged there call the harmless rank witness. No job is queued.

Read-only commands for the master observations:

```bash
id
getent passwd 521
getent group users
m=/opt/mpi/intel-14.0.3/openmpi-1.10.7/bin/mpirun
v=/opt/vasp/vasp.5.4.4/bin/vasp_ncl
namei -l "$m" "$v"
for x in "$m" "$v"; do
    readlink -f "$x"
    sha256sum "$x"
    LC_ALL=C /usr/bin/readelf -W -l -d "$x"
done
if test "${LD_LIBRARY_PATH+x}" = x; then printf 'Master LD_LIBRARY_PATH=<%s>\n' "$LD_LIBRARY_PATH"; else echo 'Master LD_LIBRARY_PATH unset'; fi
```

### What the master report establishes

* **Script and Bash.** Only the original byte digest `c9324f17ec9e1701a05722400812b741acc5f59e3139f807c75216b8b889aee0` and the exact five executable lines qualify. The native design invokes pinned Bash explicitly, so a shebang is unnecessary. With normal noninteractive Bash semantics, the final simple command supplies Bash's exit status. The unquoted `cd $SGE_O_WORKDIR` can fail and allow the script to continue. Require an already-open, private, stable cwd matching that absolute target by device and inode, a search/execute permission check, and a fresh verified bundle. The paths must contain no splitting or glob characters, `NSLOTS` must be the literal `32`, and `TMPDIR/machines` must belong to this allocation. Check these just before Bash and retain its actual cwd at launcher exec. The full fixed-environment check remains in force, including startup files, option/function injection, IFS, CDPATH, PATH and direct-entry SHELL. Set no Bash observation hook in the production environment.
* **Three environment boundaries.** Keep the historical isolated validator and its 185 external pins intact. After successful validation, a separately reviewed child-only Bash profile may set the initial `LD_LIBRARY_PATH` to `/opt/intel/composer_xe_2013_sp1.3.174/compiler/lib/intel64`. Verify Bash's interpreter and library closure under that initial setting **before** using it. The unchanged script then produces `/opt/intel/composer_xe_2013_sp1.3.174/compiler/lib/intel64:/opt/intel/composer_xe_2013_sp1.3.174/mkl/lib/intel64/:/opt/intel/composer_xe_2013_sp1.3.174/compiler/lib/intel64`. The repeated directory is intentional. An unset or empty initial value ends in a colon and adds cwd to library lookup. Preserve the actual environment/ordering at Bash, orterun and every measured rank. Keep these settings out of qsub, the master shell and the validator.
* **ELF and search.** The policy applies to the hash-bound canonical orterun and VASP binaries only. The sole permitted embedded directory is the absolute Open MPI 1.10.7 lib directory recorded in the report. Orterun has RPATH only, which precedes the environment search and can contribute to indirect dependency lookup. VASP has both tags. glibc uses its RUNPATH after the environment for its direct dependencies. An indirect dependency has its own search context. Preserve the observed tags and component order, actual recursive DT_NEEDED edges, loader and cache digests, search trace and selected canonical files. A master readelf result, a list of SONAMEs, or an identical PATH suffix cannot establish node resolution.
* **Ownership.** Master observations place UID 521 and group `users` on exactly `/opt/vasp/vasp.5.4.4` and its `bin` directory at mode 0755. The actual VASP executable and MPI executable are root:root 0755. The operator is UID 1078. NSS supplies a local identity only. A reviewer must identify a genuine site record covering that principal, those paths and that installer role, retain the record privately, pin its digest, and accept the ability of the directory owner to replace entries between checks. Recheck every alias, mode, owner, device, inode and executable digest on node134. Hashes cannot remove the replacement race. If authority, path stability or these trust assumptions cannot be supported, keep the hold. Modify no shared installation.
* **Earlier execution evidence.** The complete ordinary vector is `["bash","/opt/sge/default/spool/node134/job_scripts/39639",""]` and the direct vector is `["/bin/bash","./run.sh",""]`. The final empty string represents the terminating NUL in the capture. Both use the same measured Bash executable and neither requests a login shell. The spelling of argv[0], script operand and direct `SHELL=/bin/csh` remain visible. Remaining changed keys have the reviewed allocation/diagnostic explanations. FD 0 matched, FDs 1/2 were append-mode joined job logs, and FD 255 referenced the respective script. Sixteen caught dispositions differed at the Bash sample despite matching blocked and ignored masks. MPI helpers, launcher and rank disposition/FD behavior still need observation. Job 39682 remains **ACCOUNTING_DISAGREEMENT**: independently waited Bash exit 73, SGE failed=0 and exit_status=0. Its supervisor's final OS exit and the cause of the disagreement remain unobserved.
* **Finite profile proposal.** Use the literal job_path from the hash-bound Job 39682 policy (printed under `proposed_profile`), with separate measurement of the job's TMPDIR prefix. Proposed pilot walltime is 01:00:00. The rehearsal requests 00:05:00 including a 60-second cleanup reserve. Both need site/operator review, including whether collection fits the budget. Neither value updates the original null profile fields.

## Single allocation and outstanding evidence

The draft supports review and staging. A dispatch-capable rehearsal supervisor and integration with the authoritative Controller are **release prerequisites**. The current production native entry still stops before launch. The existing native wait receipt measures an immediate child. It cannot by itself observe a grandchild's status or contain detached MPI daemons.

1. **Prepare offline.** Reuse Job 39669's bootstrap, Job 39677's environment and Job 39343's existing 32-rank hostname evidence. Pin the actual site MPI compiler wrapper, build flags, non-scientific source and resulting witness binary before use. On the master, to compile only into a fresh private directory:

   ```bash
   (
     set -eu
     umask 077
     export LC_ALL=C
     build=$(mktemp -d "$HOME/AI-Chem-runtime/evidence/step1-3-d/open-d-witness-build.XXXXXXXX")
     mpi_cc=/opt/mpi/intel-14.0.3/openmpi-1.10.7/bin/mpicc
     "$mpi_cc" -show > "$build/compiler.txt"
     "$mpi_cc" -std=c99 -Wall -O0 tools/boundary/open_d_mpi_probe.c -o "$build/mpi-witness"
     sha256sum "$mpi_cc" tools/boundary/open_d_mpi_probe.c "$build/mpi-witness"
     /usr/bin/readelf -W -l -d "$build/mpi-witness"
     printf 'Private build: %s\n' "$build"
   )
   ```

   Review the wrapper's underlying compiler and all resolved inputs. Stage the verified bytes as `bin/mpi-witness` only during a separately reviewed release. The job cwd must be the new private rehearsal root with a fresh mode-0700 `rank-evidence` directory and no production inputs. Pin both diagnostic Bash bodies from the draft. Their last operand substitutes this fixed harmless binary and one literal subcase for VASP.

2. **Require a real Controller dispatch boundary.** Register the new fence with all competing submission paths. Under the authoritative lock, reconcile the historical identities again, validate RQS and Dialect evidence, non-AR status, available reservations and `S_seen + S_unseen + 32 <= 320`. Bind one separately confirmed token to one exact direct-entry argv, cwd, runtime, immutable draft and permanent fence. Use only all.q@node134, mpi_32, 32 slots, one host, no rerun. Require a separately verified job-membership and cleanup mechanism before dispatch. The shared UID alone cannot identify this job's processes. A missing, armed or uncertain dispatch record after an attempted launch requires reconciliation. No automatic retry. A planning token is not authorization.
3. **Measure on the node.** Bind the actual job ID, PE hostfile, machinefile, kernel process identities and protected SGE config including direct binary and all arguments. Verify source, loader, config/cache, absence of node preload, initial library directories, reviewed component chains and expected recursive DSO pins. Reuse the bootstrap validator's environment only for its original purpose. The site reader checks glibc 2.12, protected library candidates (including alternate/hwcap directories and cache entries), and the actual pinned loader's `--list` with `LD_DEBUG=libs` under the explicit post-script library environment. It stores raw argv, code, stdout, stderr, file hashes and search layout. This mode lists dependencies without calling VASP's main. Keep every positive and negative capture. An unknown directory, shadow file, changed pin, or incomplete trace stops execution. Record any differences between the master and node; actual node evidence is required.
4. **Observe one failure and one signal subcase in that same allocation**, sequentially, only with sufficient time for cleanup. Explicit Bash runs the staged script. Bind supervisor, Bash, actual orterun exec, helper/daemon and rank identities by job, token, manifest, PID and start time. Capture command lines, exec transitions, timestamps, cwd, relevant full environments, descriptors, signal masks/handlers and executable maps. Inventory/pin actual launcher and daemon MCA/plugin maps and helper execs independently of the rank samples; a selected qrsh pathname does not establish invocation. Preserve transient or unloaded component evidence where observable. The failure witness has rank 0 return 73 after MPI_Finalize, other ranks return zero. Record independently observed rank/launcher/Bash exits or signals and raw wait words. If Bash replaces itself with orterun, prove the same-PID exec transition and identify the process to which each wait refers.
5. **Exercise job-scoped termination.** Prepare a supervisor with verified exclusive job containment, per-process identity and a bounded reaper. Each signal-subcase rank installs its own TERM handler, waits up to 20 seconds, and reports receipt or timeout. Deliver the reviewed graceful signal through the intended launcher/supervisor boundary after the ranks are ready, recording intended and actual recipients. Never infer propagation from a rank's planned return or from a supervisor timeout. Stop new work by 240 seconds, leave the final 60 seconds for job-scoped cleanup, and verify all ranks, orterun, local/qrsh helpers and daemons are gone, including any process outside the immediate process group. Reconcile descendants by start time and SGE membership before signaling. If membership, receipt collection or cleanup cannot be verified, leave the plan unsubmitted.
6. **Collect and review.** Retain private in-job measurements and hash them before teardown. Independently bind receipt(s) and allocation to the one-use fence, then capture owner-wide terminal absence and matching qacct. Evaluate job lifecycle, each subprocess and scientific validation separately. One qacct entry describes the allocation, not both subcases. Nonzero rank/launcher exit, signal termination, missing evidence, unexpected cleanup or accounting disagreement remain visible. The diagnostic can demonstrate propagation of expected failure; it cannot authorize a scientific run.

### Evidence interfaces for the future supervisor

The `open_d_site.py` node operations are measurement consumers/probes and have no dispatch operation. Run them only through a reviewed deployment on the active allocation. All three require `--candidate`, `--authority`, `--authority-sha256` and `--token`. The private, externally reviewed authority record binds the draft and command digests, job_path, RQS and Dialect references, source/entry identity, approved scratch cwd, canonical path-component digests, node cache pin, and per-operand closures. A closure maps each SONAME to its expected canonical path and SHA-256. A proposed master pin must be remeasured on node134. The installer section binds UID 521, principal, group name/GID, the two directories, executable hash, reviewer, scope and accepted replacement risk. `installer_evidence` points to a retained site record by absolute path and SHA-256. An operator must authenticate its provenance and meaning separately; software only checks binding and content integrity. No approval template is emitted.

| Operation | Input and evidence boundary |
| --- | --- |
| `node-acquire` | Requires an independently issued fence and scheduler identity. Saves private per-role raw loader results and the `captures.json` manifest, then evaluates the initial ELF closure. |
| `node-verify` | Additionally takes `--captures` and `--captures-sha256`. Rechecks both roles against the original capture directory, the live allocation, actual files and reviewed hashes. |
| `node-ranks` | Takes the same capture arguments for a separate supervisor-pinned rank manifest. It contains `allocation` and both `cases`; each case supplies Bash argv, initial environment, and 32 `rank_sha256` entries keyed by decimal rank. The authority binds cwd identity, witness and rank map pins. The reader checks PID/start times, effective library environment, executable mappings and return intentions. Independent kernel wait receipts and launcher/helper maps remain separate evidence. |

### Pilot decision

Before a one-job pilot, review the new production child environment, node-specific loader results, installer trust, helper/agent selection and observed executions, plugin identities, actual status propagation, signal handling, full cleanup and output integrity. Initial ELF closure and a harmless rank witness cannot establish VASP-only late loads. Declare how those will be observed and constrained on the first separately authorized pilot; any dependency required as a precondition stays a blocker until verified. The production entry and node-targeted Controller path need an explicitly reviewed executable release. Pin immutable inputs and a fresh private output directory, predeclare the scientific reference, units and tolerances, then apply the existing OUTCAR/OSZICAR/vasprun.xml completion and convergence checks. Retain the accounting-disagreement rule. A successful process exit alone cannot establish a scientific result. See the [production termination and pilot checklist](open_d_production.md).
