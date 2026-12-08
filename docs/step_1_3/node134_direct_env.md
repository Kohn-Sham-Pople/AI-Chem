# Diagnose the Job 39676 environment rejection

For the completed Job 39677 diagnostic, continue with the [Direct Wait recovery plan](node134_wait_after_39677.md).

Job 39676 reached the fixed environment comparison. At that point the validator had authenticated the static entry, policy, interpreter and bootstrap files and checked job identity, the five spool arguments, PE hostfile and machinefile. Scratch-wrapper and loader checks that follow the comparison did not run to completion. The historical validator recorded the observed PATH and a single rejection code. PATH is handled separately from the fixed dictionary. Zero scheduler exit status, a missing payload observer and an absent waitpid receipt do not supply the missing fixed values.

Job 39368's pinned spool record and the field report identify an ordinary script allocation with zero arguments. Job 39639 captured the initial environment of the ordinary job shell through its parent PID in procfs. Job 39669 used direct Python entry, checked an allocation and captured loader and import evidence. Its accepted collector does not serialize the complete entry environment. None of those facts identifies the differing Job 39676 keys. An execd spool environment file can precede shepherd changes. Shell output can follow them.

## Inspect before preparing an acquisition

Start in the master checkout and the deployed Python runtime shell. Keep the working library paths. Use the offline submission config and failed collection from Job 39676. The helper restores the SQLite extension path and reads the old entry and policy pins from the SHA256-verified fence. It can discover a unique historical collection or prompt for its directory.

```bash
bash tools/boundary/plan_direct_env.sh inspect
```

This lists local archive filenames and verifies the pinned Job 39368 config, hostfile and accounting, both Direct Wait candidates, correction record, old static entry, Job 39676 fence, rejection measurement and collection, and Job 39669 acceptance. Inspect names for a contemporaneous native process capture and a matching execd config. Keep raw files private. If present, pass only an original, complete NUL-delimited process-entry environment of known provenance. Use the actual absolute paths when prompted. For an available 39368 script environment, first run `read -r -p 'Original 39368 process environment: ' ENV39368; export ENV39368` and repeat inspection.

```bash
read -r -p 'Archived 39676 native entry /proc/PID/environ: ' ENV39676
read -r -p 'Matching raw 39676 spool config: ' CFG39676
ENV39676="$ENV39676" CFG39676="$CFG39676" bash tools/boundary/plan_direct_env.sh inspect
```

Use that block only if both files exist. Verify capture time, PID/executable, source and file hashes against the original archive record. The tool checks scheduler and fenced argv identity. A complete attributable entry environment can explain the old failure offline. A conflicting capture requires provenance review. An environment from the isolated validation child, a login shell, another job or an unidentified spool stage cannot establish the keys for 39676.

## Prepare one observation and stop at plan

Use this block only after archive review finds insufficient evidence. Run from the same checkout and runtime shell.

```bash
bash tools/boundary/plan_direct_env.sh plan
```

The helper publishes a separate private directory, source tree, policy, static executable, logs and random token. It preserves the historical cwd and fixed policy, including both cwd variables. It verifies the complete loader-v2 source digest, overlays two hash-pinned reporting files, checks the entire successor tree and retains every external pin and the separate loader-cache pin. The changes use built-in collections and the existing regular-expression module. The regression checks the import inventory, including conditional imports. The node must still verify all deployed pins. Master library hashes provide no replacement pins.

The dedicated static build compiles out the Bash handoff and waitpid payload path. It forwards the original native `envp` as `OBS_*` to the pinned isolated validator. At the exact equality check the validator records all missing, unexpected and changed fixed keys, counts, and identity-bound allocation hashes. Only reviewed path and scheduler fields with supported syntax disclose values. JSON null denotes a withheld value. A mismatch still raises `BOUNDARY_ENV_CHANGED`. Even an exact match cannot start a shell or create a payload receipt in this build.

Review the printed plan for a fresh token, the original v3 bundle cwd, `-b y -shell n`, `all.q@node134`, `mpi_32 32`, at most five minutes, `ai-chem-env-only`, the diagnostic policy, and the original manifest. The plan checks fresh 39676 accounting and absence and prints a digest of argv, cwd and scheduler client environment. Stop here. A separately invoked diagnostic submission requires that exact plan digest, fresh reconciliation under the shared lock, reviewed RQS/Dialect proofs, non-AR admission, the 320-slot ceiling, and the permanent diagnostic fence. A rejected or uncertain dispatch has no automatic retry.

A later collection preserves the measurement and independent scheduler accounting separately. A valid diagnostic diff describes the new job. Differences in identity, output directory, executable, policy path and bounded walltime limit retrospective inference about 39676. No diagnostic result updates the fixed policy or authorizes science.
