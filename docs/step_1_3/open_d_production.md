# CaCu(SeO3)2 production boundary candidate v1

**Historical procedure.** Job 40051 completed the MPI witness rehearsal. Use the [production pilot preparation](open_d_pilot.md) for the next step. Do not repeat these diagnostics.

**Disposition: PENDING.** Job 39682 demonstrated independent measurement of the immediate Bash child's normal exit on node134. The wait word was 18688, the child exit was 73, and SGE reported failed=0 and exit_status=0. The supervisor's final OS exit and the reason for the disagreement remain unknown. The original collection remains rejected. Recording this limited finding requires no accounting exception or additional approval artifact.

## Close the diagnostic review and inspect the actual launcher

Run from the updated checkout on the master, in the working Python 3.9.19 environment. The helper restores the Controller extension path. Supply absolute paths when prompted. FIELD_CONFIG is the offline config used for Job 39682. PILOT_CONFIG and PILOT_REQUEST identify the original scientific draft and request. These may refer to different profiles.

```bash
bash tools/boundary/prepare_open_d.sh diagnostic
bash tools/boundary/prepare_open_d.sh prepare
```

Each command prints a new private artifact path and its SHA256. Exit zero means the artifact was prepared. A STOP leaves only a partial file. The commands read archived scheduler output, verify the existing bundle locally and never contact SGE. The second command can also be run on its own. Keep both artifacts private. The candidate includes the complete local run.sh and INCAR settings.

The reader compares the complete archived `review-39682.mBGuBOwS/review.json` with a fresh replay of the field records. Scheduler log excerpts can rotate and are excluded from this equality check. The remaining fields, including both complete argv vectors, every changed environment key and key order, must match. The audit records the digest of the original review including its log section. Unknown values retain the replay's redaction. Inspect the full private values in the original observer captures when their semantics matter. This repository does not contain those captures or the production run.sh.

On HPC, inspect the complete fields before recording the disposition:

```bash
read -r -p 'Absolute path of candidate.json printed by prepare: ' CANDIDATE
export CANDIDATE
"${AI_CHEM_PY:-$HOME/apps/python39/bin/python3.9}" -B - "$CANDIDATE" <<'PY'
import json, sys
with open(sys.argv[1]) as stream:
    p = json.load(stream)
d = p['diagnostic']
for key in ('argv','environment','signals','fds','startup'):
    print(key, json.dumps(d[key], indent=2, sort_keys=True))
for n, line in enumerate(p['script']['source_lines'], 1):
    print('%4d  %s' % (n, line))
for key in ('recognized_launcher_lines','launcher_spellings','static_status','variable_mentions'):
    print(key, p['script'][key])
for key in ('cwd','identity','inputs','master_executables','production_wall_seconds','blockers','execution_review'):
    print(key, p[key])
PY
```

| Operator-confirmed diagnostic observation | Production consequence |
| --- | --- |
| Twelve exact matches, including shell, Bash closure, limits, umask, machinefile, PE hostfile and wrapper. Only the verified first TMPDIR component differs in PATH. | Keep the ordered PATH with its actual prefix, exact executable pins and node-side validation. Bash closure does not cover Open MPI MCA components or VASP. |
| Direct SHELL=/bin/csh and actual pinned /bin/bash. Other visible environment changes were specific to the job or diagnostic. | Keep both facts. Review shell operands, environment-variable consumers and startup directives in the actual script, MPI configuration and selected helpers. Privately resolve values withheld by the diagnostics. |
| FD 0 matched. FD 1/2 were write-only append to their respective joined files. FD 255 referred to each Bash script. | Per-job inode/offset differences and different script modes explain these diagnostic observations. At native entry check /dev/null, joined output object, write-only append mode, blocking behavior and inherited FDs. Bash opens script descriptors later. Verify redirects inside the production launcher separately. |
| Blocked and ignored masks matched. Sixteen caught dispositions differed. | Record the signal names and transitions from the local replay. Caught handlers can reset across exec; blocked and ignored signals have different inheritance rules. Observe launcher/rank state and cleanup at their own boundaries. |
| Diagnostic script bytes, cwd, startup hook and operand depended on their respective bundles and submission modes. | The original scientific script remains byte-pinned. Script-mode directives do not themselves configure an SGE direct binary submission. A path, interpreter or startup change with unexplained semantics remains open. |

## Production implementation and scope

The versioned candidate binds the original request, verified manifest, calculation key, generated file pins, unmodified source script hash, resolved scientific identity, config, fresh working directory, historical review and bootstrap. The working/output directory is the Controller's already prepared, inventory-checked bundle. Creating a separate empty directory and running the unchanged script there could change relative paths. Any stale output or extra file blocks preparation. Recheck freshness under the existing lock before a future one-use fence.

The separate native build combines the candidate digest with a pinned `single_user_handoff_v1` node runtime policy. The header builder checks the candidate against node134, shell and launcher paths, resource settings and the historical runtime. It reuses the 185 reviewed external pins, cache and source pins; it checks the Job 39669 pin array against the digest in the Job 39682 transition. The two historical cwd variables can translate only from the historical bundle to the verified production bundle. Other fixed values must match exactly. The validator uses the original SGE environment for observation, and the native parent retains its original envp, cwd and I/O for Bash. Additional imports needed by the scientific branch, late-loaded components, and new job-specific SGE keys still need node evidence. Runtime checks must reject any unsupported environment; do not remove keys to obtain equality.

The parent verifies inherited streams before opening measurement files. The isolated validator checks allocation, spool, host, source, interpreter, manifest, payload and initial ELF resolution. The candidate main can only validate and stop. It contains no runtime release flag. Production supervision code is tested through a separate synthetic harness. It uses the pinned /bin/bash with ./run.sh, records PID and raw wait word, checks exec failure separately, and publishes once with fsync and a private partial file. The payload limit comes from the registered walltime and matching scheduler h_rt; missing or inconsistent limits block header creation. The 300-second validator bound is separate. A timeout or parent death can kill the immediate child. Neither establishes cleanup of MPI descendants.

The master inspects the absolute MPI and VASP operands, canonical file, ELF interpreter, direct DT_NEEDED and SHA256 without executing either program. For a bare mpirun, its first node-side PATH match must independently resolve to the reviewed orterun. If the script uses a shell variable, a function, setup fragment, pipeline or other unrecognized grammar, the candidate prints all numbered lines and leaves the control flow unresolved. An unconditional exit 0 after a failed simple launcher masks that failure. A trailing successful echo/date can supply the final Bash status. An exec replaces Bash only on success. Review redirection failures, traps and any helper scripts. If masking is present, obtain a separately bound launcher/rank termination observation or separately review a new launcher contract; preserve the original script and exclude a Bash-only receipt from scientific acceptance.

### Optional static build, after a production node policy and limits exist

The field recovery policy is ineligible. This build requires an independently pinned production runtime policy with the real bundle and complete node-specific library inventories. A private draft with missing pins can still produce the inspection report above. A validation-only build is optional; it cannot run the pilot.

```bash
(
  set -eu
  umask 077
  : "${CANDIDATE:?set the reviewed candidate.json path}"
  read -r -p 'SHA256 previously reviewed for candidate.json: ' CANDIDATE_SHA
  test "$(sha256sum "$CANDIDATE" | awk '{print $1}')" = "$CANDIDATE_SHA"
  read -r -p 'Absolute path of separate production runtime policy: ' PRODUCTION_RUNTIME
  read -r -p 'Reviewed SHA256 for that policy: ' PRODUCTION_RUNTIME_SHA
  export CANDIDATE_SHA PRODUCTION_RUNTIME PRODUCTION_RUNTIME_SHA
  bash tools/boundary/prepare_open_d.sh header
  read -r -p 'Absolute handoff_release.h path just printed: ' hdr
  dir=$(dirname "$hdr")
  test "$(basename "$hdr")" = handoff_release.h
  dest=$(mktemp -d "$dir/build.XXXXXXXX")
  static="$HOME/apps/glibc-static-2.12-1.209.el6/usr/lib64"
  cc -std=c99 -Wall -Wextra -Werror -static -L"$static" -I"$dir" \
    tools/boundary/handoff.c -o "$dest/open-d-validation-only"
  readelf -lW "$dest/open-d-validation-only" > "$dest/segments"
  if grep -E '^[[:space:]]*(INTERP|DYNAMIC)[[:space:]]' "$dest/segments"; then exit 1; fi
  sha256sum "$hdr" "$dest/open-d-validation-only"
)
```

## Termination policy

The production receipt has a separate mode and version. Bind job, token, manifest, candidate policy, entry, shell, script, measurement hash, allocation pins and measured child/parent PIDs. A historical diagnostic receipt is ineligible. The independent identity context must come from a reviewed fence, allocation, native measurement and independent PID/executable observation. Copying expected values out of the receipt itself provides no independent verification. Trust is limited to the existing single-account research model.

The offline reader `tools/boundary/open_d_termination.py` consumes an independently pinned context plus the private receipt and the existing active/detail/qacct archive format. The context contains mode, job, owner, token, candidate_sha256, entry_sha256, policy_sha256, manifest_sha256, shell_sha256, script_sha256, measurement_sha256, three ordered allocation_sha256 values (config, PE hostfile, machines), supervisor_pid, child_pid and query_sha256 for each archived stream/metadata file. Supply cwd to examine outputs. No production context exists today. For a future collected run the interface is:

```bash
PYTHONPATH="$PWD/src:$HOME/apps/phase1_pyext${PYTHONPATH:+:$PYTHONPATH}" \
  "${AI_CHEM_PY:-$HOME/apps/python39/bin/python3.9}" -B tools/boundary/open_d_termination.py \
  --context "${TERMINATION_CONTEXT:?}" --sha256 "${CONTEXT_SHA:?}" \
  --logs "${PRIVATE_RUN_LOGS:?}" --audit "${TERMINAL_QUERY_ARCHIVE:?}" --outputs "${SEALED_BUNDLE:?}"
```

1. **Scheduler.** Bind qacct to the owner, token, job, node, PE, 32 slots and non-AR identity. Record failed and exit_status. Check terminal absence independently in the active inventory and detail result. Missing observations remain unresolved.
2. **Process.** Report normal exit, signal, supervisor failure, missing, interrupted/ambiguous publication, or invalid receipt. Compare numeric normal exit in both directions. Any nonzero independent exit is unsuccessful. Any disagreement holds acceptance. Matching zeros establish only process termination at the measured Bash boundary. A signal carries its raw wait word; no guessed SGE signal encoding is used.
3. **Science.** Check run-bound OUTCAR, OSZICAR and vasprun.xml only after all writers terminate. The reader records sizes/digests and missing, empty or changing files. It checks the complete vasprun.xml stream for well-formed XML with a modeling root. A stale or unverifiable output context leaves science pending and retains the scheduler and process records. Nonempty files alone leave science PENDING. Malformed XML, incomplete SCF, stale files or failed scientific criteria reject acceptance. No automatic scientific pass or accounting exception exists.

## One consolidated MPI rehearsal, only if archive review leaves gaps

Start with Job 39343 (node119, 32 local hostname ranks, selected absolute qrsh). Inspect existing job-scoped node134 process records and installed helper/configuration sources first. If a specific question remains, propose **one** separately reviewed non-scientific allocation on all.q@node134, mpi_32 32, under the existing non-AR admission, lock, 320-slot cap and one-use fence. Keep an independent walltime and cleanup margin. The plan below requires an allowlisted non-scientific rank binary, private scratch and no scientific bundle or VASP operand. No submission command is provided at this stage.

- Before launch, record allocation and machinefile, exact PATH, absolute and first-resolved mpirun/orterun/helper paths, their ownership and hashes, initial loader closure, configured MCA components/parameters, SHELL, operand, signal masks and descriptors. Inventory VASP ELF and approved library pins by read-only inspection. Record whether the installed wrapper/helpers actually consult SHELL, JOB_SCRIPT or script operands.
- Inside this same allocation, exercise the actual registered MPI argv and machinefile shape with the harmless rank binary substituted only in a **diagnostic copy**. Observe launcher PID+start time, argv, ancestry and rank identities/maps (including MCA/DSOs), selected agent and actual daemon/agent execs if any. A controlled rank fails with a predeclared nonzero exit. Measure rank, launcher and Bash statuses separately. Cross-check the process inventory has returned to the allocation baseline before another subcase.
- Use one short signal subcase in that allocation if needed. Record term delivery and dispositions at supervisor, Bash, launcher and ranks; deliberately keep a harmless rank alive until signaled. Bound the check for **all job-owned** descendants/daemons terminating, including children outside the immediate process group. Record stream routing and output completion. Use SGE job membership plus PID/start-time identity; a username-wide process kill is unsafe on this active account. If membership or cleanup cannot be verified, stop at planning. A rehearsal cannot measure VASP-only runtime loads, convergence or output validity.
- Record positive or negative results as observed. A discrepancy, surviving rank, unknown helper, incomplete receipt or ambiguous allocation keeps the gate closed. No repeat of the bootstrap, Bash exit or hostname-count jobs is warranted.

## Pilot release checklist

1. Bind the verified open_d_v1 s01_e6 material and fresh directory in candidate.json. Match source and generated run.sh, all generated input hashes, material/structure/spin and method identities. Keep POTCAR on site.
2. Resolve the actual launcher line, effective PATH/LD_LIBRARY_PATH, helper dependence, address space of all required runtime components and production SGE dynamic keys. Validate the conditional scientific Python import closure against the existing bootstrap pins. A newly reached dependency needs its own reviewed node pin. No master-only substitute is valid.
3. Establish failure propagation, signal delivery, job-scoped cleanup and durable receipts through launcher/ranks. Decide a reviewed production walltime with deadline/cleanup margin. Keep the historical exit disagreement visible.
4. Predeclare static electronic convergence at the registered EDIFF=1E-06 with the intended structure, method and spin configuration. Check VASP's parameter echo, expected atom/species order, completed electronic cycle, absence of fatal diagnostics, finite energy/forces and applicable magnetic quantities. Bind complete OUTCAR, OSZICAR and well-formed vasprun.xml to this calculation and capture after all writers close. Enter the designated scientific reference, units and numeric tolerances before pilot approval. Values unavailable here remain null. An expected charge/restart output depends on the original reviewed inputs.
5. Review the production-only release and Effective Execution evidence, node134 queue binding, profile and single-pilot authorization. Enforce existing RQS, Dialect, AR, 320 slots, reservations, identity and one-use dispatch fence. The current Controller's general all.q target needs a reviewed node-specific binding for this release. The current native candidate always stops before launch, even with a passing validator. Any future executable release requires explicit review and a fresh identity.

The site-specific overlay uses the verified production candidate and releases the existing single non-scientific rehearsal draft for planning on node134. See [node134 site runtime and MPI rehearsal](open_d_site_runtime.md).
