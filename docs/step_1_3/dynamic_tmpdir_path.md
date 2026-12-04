# Effective Execution v2 · d-shell TMPDIR and PATH

**Scientific execution remains PENDING.** The operator reports successful baseline
(`-V`) and candidate (`-clear` with explicit `-v PATH`) jobs, identical original
and generated run.sh hashes, and an exact byte relationship at the probe: the
candidate PATH starts with one job-shaped directory followed by a colon and the
entire baseline PATH. VASP was not executed. This establishes the observed
difference; it does not identify the writer or the executable the d-shell would
select. Keep the private captures and their original hashes.

Job 39343 subsequently established 32 hostname ranks on node119 and selection of the direct qrsh agent. Actual agent invocation is still unknown. The full PATH measurements belong to jobs 39330/39331. The [d-shell MPI execution-chain review](mpi_execution_chain.md) records the decision rule and remaining pilot conditions.

## Origin of the prefix

The public Grid Engine 6.2u5 execution daemon obtains the scratch directory
from the queue, job ID and task ID. It copies the job environment and writes
`tmpdir + ":" + PATH` (or prefixes the default PATH), then sets `TMPDIR` to
the same directory. This happens before the job shell starts. The AI Chem
builder supplies literal PATH components in one `-v` argument and has no job
number at that point. The scheduler is therefore the leading explanation
for the candidate's prefix. [execd TMPDIR creation](https://github.com/gridengine/gridengine/blob/f92caaf5f17cb0b80c736b9887b2495ec9249d1e/source/daemons/execd/exec_job.c#L398-L419) · [PATH construction](https://github.com/gridengine/gridengine/blob/f92caaf5f17cb0b80c736b9887b2495ec9249d1e/source/daemons/execd/exec_job.c#L588-L611) · [TMPDIR assignment](https://github.com/gridengine/gridengine/blob/f92caaf5f17cb0b80c736b9887b2495ec9249d1e/source/daemons/execd/exec_job.c#L829)

That public code handles a supplied PATH regardless of how the client exported
it. It does not by itself explain a difference between the two final probes
or establish exactly what the installed 6.2u7 binary did. Compare existing
captures at the same boundary for each job: submitted PATH, environment
handed to the shell, and PATH immediately before the launcher. A prefix in
the environment handed to the shell places insertion upstream of shell
startup. A first difference after shell entry directs review to the actual
starter, shell invocation, `BASH_ENV`/login startup and sourced site files.
If the prefix is present before both shells but disappears in the baseline,
investigate the baseline reset. Attribute the specific component only when
its deployed code/configuration or an existing trace accounts for the
transition. File dates, a current login-shell PATH and a matching run.sh
hash cannot date that transition. Queue and PE configuration can be inspected
read-only with `qconf -sq all.q` and `qconf -sp mpi_32` if retained configuration
is missing; today's configuration alone cannot identify a historical writer.

## Policy and evidence needed to close it

1. **Bind the observation.** Reuse retained identity and capture pins for both
   jobs in the same cluster and at the same measurement point. Compare the
   candidate's independently observed TMPDIR, queue and job ID with its
   prefix. For this non-array case the allowed spelling for investigation is
   exactly `/tmp/<JOB_ID>.1.all.q`. Compare forward against the baseline bytes
   and its independent digest. Reordering, stripping, canonicalizing paths,
   allowing repeated prefixes or hashing only a chosen suffix loses evidence.
2. **Establish executable resolution.** Review the actual d-shell launch and
   its MPI helper/remote launch chain on the relevant execution nodes. Pin the
   resolved absolute targets (including wrappers/interpreters and symlinks),
   executable contents and linked libraries for the launcher and the intended
   VASP binary. Reuse the existing script and library checks within their
   measured host scope. The PE's machine file is data. A PE can also place
   executable wrappers such as `rsh` in scratch, which changes lookup even
   when the PATH suffix and `LD_LIBRARY_PATH` are identical.
   [Example MPI PE startup](https://github.com/gridengine/gridengine/blob/f92caaf5f17cb0b80c736b9887b2495ec9249d1e/source/dist/mpi/startmpi.sh#L130-L160)
3. **Prove the condition persists.** For a future exception the deployment must
   rule out unreviewed lookups for the entire interval on all relevant nodes.
   For example, a trusted launch boundary can restore the exact approved PATH
   before any PATH-dependent startup command, then pass that PATH to descendants.
   Alternatively, a verified immutable directory and parent chain must cover
   every relevant lookup, with all reachable executables pinned and reviewed.
   An owner-writable `0700` scratch directory, an empty listing, a one-time
   `command -v`, or master-node `ldd` alone cannot establish this property.
   If the job account can add or replace an executable during the interval,
   keep the exception pending.

Use the reported byte comparison and matching script hashes as existing
evidence. Seek only the missing transition, TMPDIR binding and resolution
guarantees. A missing pre-shell observation leaves attribution open. A
missing resolution guarantee blocks scientific execution even if attribution
is settled. No repeat pilot is needed to reproduce the known PATH difference.

The implemented policy recognizes the byte relation for investigation only.
Effective Execution v2 still compares both full PATH and LD_LIBRARY_PATH
digests at the launcher, the observed entry PATH against the explicit job
PATH, and the script, command, client environment and review pins. A durable
launch-boundary control or a verified immutable deployment would warrant its
own reviewed implementation and evidence before a dynamic prefix could clear
a gate. Preserve both full PATH digests in the current evidence. Do not place
a prefix-stripped digest in a measured field.

## File-only replay

From the repository root, set `AI_CHEM_PY` to the target Python executable.
For the optional comparison, provide absolute paths to retained NUL-delimited
`NAME=value` records from the **same phase**. Only `JOB_ID`, `QUEUE`,
`SGE_TASK_ID`, `PATH` and candidate `TMPDIR` are needed. This replay requires the recorded
`QUEUE=all.q` and non-array `SGE_TASK_ID=undefined` on both jobs. If creating
private extracts from another lossless capture format, preserve exact values,
record the source hashes and do not fill absent fields. Set the job IDs from
independent scheduler records and the digest from the baseline review. If
only the operator's comparison survives, retain it and leave the replay open.
Never collect an entire live environment just to supply this tool.

```sh
PYTHONPATH=src "${AI_CHEM_PY:?}" -B tools/check_tmpdir_path.py \
  --baseline-env0 "${BASELINE_ENV0:?}" --candidate-env0 "${CANDIDATE_ENV0:?}" \
  --baseline-job "${BASELINE_JOB:?}" --candidate-job "${CANDIDATE_JOB:?}" \
  --baseline-path-sha256 "${BASELINE_PATH_SHA256:?}"

PYTHONPATH=src:tests "${AI_CHEM_PY:?}" -B tools/synthetic_smoke.py --require-target

PYTHONPATH=src "${AI_CHEM_PY:?}" -B tools/check_submission_acceptance.py \
  --config "${SUBMIT_CONFIG:?}" --request "${SUBMIT_REQUEST:?}"
```

The comparison reads only the two capture files, never follows a path from
their contents, and prints no environment values. Exit 0 reports
`EXACT_SINGLE_JOB_TMPDIR_PREFIX` and the two capture hashes. Exit 4 reports
an unverified comparison. Both return `scientific_gate=PENDING` and
`dispatch_allowed=false`. The separate acceptance command checks the actual
profile's pinned evidence with live submission disabled.
