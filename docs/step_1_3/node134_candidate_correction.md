# Correct the existing Direct Wait v3 candidate after Job 39669

After the Job 39676 rejection, resume with the [direct-entry environment diagnosis](node134_direct_env.md). The correction procedure below applies before the Direct Wait dispatch fence is armed.

Run this on the HPC master from the AI-Chem checkout, in the Python 3.9.19 environment used for Job 39669. Keep the working runtime library path. Have the existing offline submission config path available. The helper restores the Controller SQLite extension path, the existing v3 release and the static glibc library directory.

```bash
(
    set -eu
    test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
    git diff --quiet HEAD -- src tools/boundary
    git fetch origin refs/heads/codex/step1-3-submission
    git merge --ff-only FETCH_HEAD
    git rev-parse HEAD
    bash tools/boundary/plan_corrected_wait.sh
)
```

The helper requires acquisition ID 39669, 185 pins and pin-file SHA256 `e2d21b26aaa0b72b45ee5aef5a37026314c51f6ac21950db9ce4b5476bda6896`. Candidate reconstruction replays the accepted evidence and compares the source, external pins and cache with the deployed release. It reads the original Direct Wait reference, bundle and token in place.

**Candidate review.** Under the Controller lock, `direct_wait.py correct-candidate --original-sha256 DIGEST` checks the Direct Wait fence is absent and reproduces the exact bytes the previous generator would have written. It retains `policy.candidate.json`, saves its digest and the successor digest in `policy.cwd-correction.json`, then writes `policy.cwd-corrected.json` exclusively. A retry can finish an interrupted publication when the existing bytes match. A conflicting file or an armed fence requires investigation.

The operator sees the original path, the corrected working directory and every corrected fixed variable before the build. Both observed cwd variables must refer exactly to the historical bundle before translation. In the corrected file both must equal the v3 bundle. Compared with the original candidate only `fixed_environment.SGE_CWD_PATH` changes. Other fixed values keep their measured bytes. The generator scans them for prior rehearsal directories, spool and script paths, temporary directory, job IDs, tokens and manifest identity. Review any site-specific variables for further references to the old job, including aliases whose values cannot be identified as transient from the capture alone. Stop at the digest prompt if any value lacks a defensible meaning for the Direct Wait job. Node-side exact equality still applies.

**Build and plan.** Enter the reviewed corrected policy digest. The helper generates the header for that digest, links statically with `$HOME/apps/glibc-static-2.12-1.209.el6/usr/lib64`, shows `readelf -lW` and rejects INTERP or DYNAMIC segments. The corrected header and binary go in `build-cwd-corrected/`. An existing file there must match the fresh build byte-for-byte. Enter the verified entry digest. The final `direct_wait.py plan` must show `all.q@node134`, `mpi_32 32`, the corrected entry and policy paths and digests, and the original v3 token and manifest digest. Stop after the printed plan. Field execution and the independent waitpid/accounting comparison remain outstanding. Scientific execution is PENDING.
