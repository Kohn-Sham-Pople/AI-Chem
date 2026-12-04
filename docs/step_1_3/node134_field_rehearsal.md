# node134 SGE handoff rehearsal

Run on the submission master as the same single research account. This is a pair of manually authorized, 32-slot batch jobs. Both run the repository's unchanged rehearsal script, which prints its state and deliberately exits **73**. A successful pair establishes what Bash saw in these two instrumented allocations. Scientific dispatch remains **PENDING**.

Use job 39368 for the ordinary-mode independent spool layout, single-host allocation, absent node preload and loader-cache reference. Keep its originals private and read-only. Jobs 39330/39331 already establish the PATH prefix difference and 39343 establishes the single-host MPI rank launch and agent selection. This procedure launches no MPI ranks. The master preload is outside the node134 policy.

For an existing token pair awaiting RQS/Dialect review, use the [admission evidence and resume procedure](node134_admission_evidence.md).

For the rejected ordinary-script Job 39612, preserve the original pair and use the [versioned diagnostic and recovery procedure](node134_script_diagnostic.md).

## Master setup

Use Bash, the deployed master Python 3.9.19 with its working SQLite extension, and the real offline Controller config with the authoritative state and lock roots. The original draft's null profile approval is supported. The independent RQS and Dialect evidence pins must verify. Observe local operator authorization for these two non-scientific jobs. Keep cron and all other account submission paths idle throughout the pair, including manual submissions from other sessions. The account's Controller and field tool share the admission lock. An armed field fence blocks new Controller live admission even before the job becomes visible in qstat. Successful collection writes its matching terminal receipt after checking qacct and the field capture. Unknown AR use, stale/incomplete inventory, restore/paused state, outstanding pilot limit, and a total above 320 all stop submission. Use only the existing approved profile paths, queue policy and site options.

From the updated repository root, in the same master shell throughout:

```bash
set -eu
set -o pipefail
umask 077
export REPO="$(pwd -P)"
: "${AI_CHEM_PY:?absolute path to the deployed master Python}"
: "${SUBMIT_CONFIG:?absolute path to the offline Controller config}"
export AI_CHEM_PY SUBMIT_CONFIG
export PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}"
prior="$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/job-39368"
export FIELD_ROOT="${prior%/*}/handoff-node134-v1"
field() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/field_rehearsal.py" "$@"; }
field setup
find "$prior" -type f -print
```

`setup` needs a **new** private shared directory. Once it exists, resume with the existing directory and tokens. Keep it outside the scientific bundle and its evidence, on a canonical path without symlinked or group/other-writable ancestors. It contains a separate bundle, an exact manifest for three fixed files, two random tokens and a private log directory. The scientific bundle and its manifest have no role in this rehearsal.

Select the original 39368 **master accounting**, raw execd **config**, and raw **pe_hostfile** from the listing. Read the approved values for the node cache, wrapper, Python and library search order from private records. The wrapper and Python hashes must refer to the actual files at the node. A shared release with verified identical files can supply these pins. The loader cache hash is for the bytes of node134's `/etc/ld.so.cache`. Enter the **numeric site spool UID**, distinct from the account UID. For the library path enter the exact ordered value expected inside the job under the explicit exports below. An empty answer means the variable must be absent. If the site injects a library directory, include it in this expected value. The commands preserve the scheduler's library environment.

```bash
read -r -p '39368 qacct raw absolute path: ' ACCT39368
read -r -p '39368 config raw absolute path: ' CFG39368
read -r -p '39368 pe_hostfile raw absolute path: ' PE39368
read -r -p 'Site execd spool UID: ' SPOOL_UID
read -r -p 'node134 loader-cache SHA256: ' CACHE_SHA
read -r -p 'node134 /opt/sge/mpi/rsh SHA256: ' RSH_SHA
read -r -p 'Reviewed node Python executable SHA256: ' PY_SHA
read -r -p 'Expected job LD_LIBRARY_PATH (empty for absent): ' JOB_LIBS
export FIELD_SITE="$FIELD_ROOT/site.json"
"$AI_CHEM_PY" -B - "$FIELD_SITE" "$ACCT39368" "$CFG39368" "$PE39368" \
    "$SPOOL_UID" "$CACHE_SHA" "$RSH_SHA" "$PY_SHA" "$JOB_LIBS" <<'PY'
import hashlib, json, sys
from pathlib import Path
out, acct, cfg, pe, uid, cache, rsh, pyhash, libs = sys.argv[1:]
def pin(name):
    p = Path(name).resolve(strict=True)
    return dict(path=str(p), sha256=hashlib.sha256(p.read_bytes()).hexdigest())
site = dict(accounting=pin(acct), config=pin(cfg), pe_hostfile=pin(pe), spool_uid=int(uid),
            cache_sha256=cache, wrapper_sha256=rsh,
            python=dict(path=str(Path(sys.executable).resolve(strict=True)), sha256=pyhash),
            library_path=libs.split(':') if libs else [])
with open(out,'x') as f:
    json.dump(site,f,indent=2)
PY
cat "$FIELD_SITE"
sha256sum "$FIELD_SITE"
read -r -p 'Reviewed site.json SHA256: ' FIELD_SITE_SHA256
export FIELD_SITE_SHA256
qstat -f -q 'all.q@node134'
```

Use the ordinary queue. A busy node can leave the job pending; an unavailable queue or unknown state is a stop. Never widen the host request. Keep `FIELD_ROOT` and both raw outputs private. The observer records the complete initial shell environment and scheduler paths.

## Submit the ordinary script once

```bash
field plan script
read -r -p 'Type the displayed SCRIPT token to submit that one job: ' token
field submit script --confirm-token "$token"
job=$(cat "$FIELD_ROOT/script.id")
qstat -j "$job" || printf '%s\n' 'Check terminal accounting below.'
```

The optional qstat may report that an already completed job has disappeared. Use the next commands **after** accounting arrives, in a separate shell block. `collect` is safe to repeat. Do not repeat `submit`.

```bash
field collect script
cat "$FIELD_ROOT/script.qacct"
```

`plan` prints the exact quoted qsub argv for the site, including any profile project, account or wall-time flags. **Dispatch through the explicit submit command** so the fresh all-active snapshot, durable fence and one-use permit cover that exact argv. Both legs use the profile's fixed SGE client environment. The ordinary command has this form, shown for inspection:

```text
qsub -clear -terse -b n -S /bin/bash -r n -cwd -hard -q all.q@node134 -pe mpi_32 32 -N ac_<script-token> -j y -o <logs>/<script-token>.out -v AI_CHEM_RUN_TOKEN=<script-token>,AI_CHEM_MANIFEST_SHA256=<manifest-sha>,PATH=<profile-path>,SGE_CELL=<profile-cell>,BASH_ENV=<bundle>/provenance/observe_field.sh,AI_CHEM_FIELD_PY=<pinned-python> [profile site options] ./run.sh
```

The helper sets the actual qsub cwd to the rehearsal bundle. Execd must report `njob_args=0`. The submitted bytes have no scheduler directives. Both legs use the same two observer exports. The pinned Bash startup hook arms a one-shot DEBUG trap, removes it at the first script builtin, and runs the absolute, isolated observer before that builtin proceeds. On a site where Bash ignores the hook, hides procfs, reads a script on stdin, or uses a different startup path, collection stops. An uninstrumented production shell has a different startup environment.

## Build the production-format entry for this pair

Deploy the **same reviewed revision** of the node Python source. Use a fresh source directory. Include the reviewed external bootstrap pins for the actual Python stdlib modules, extensions, interpreter dependencies and isolated validator imports on node134. Reuse the 39368 maps and the isolated-runtime inventory. Maps identify native files; imported Python source and the completeness of the bootstrap inventory need separate review. `FIELD_BOOTSTRAP_PINS` is a JSON array of canonical absolute `{"path": ..., "sha256": ...}` records outside the deployed source tree. Omit the Python executable and loader cache from that array; both are added separately. If missing, assemble the reviewed list from the deployed runtime inventory and node records before the direct leg. A master-only file with unknown node identity cannot fill a pin.

```bash
export NODE_SOURCE="$FIELD_ROOT/release/src"
mkdir -p "$FIELD_ROOT/release"
(cd "$REPO" && git archive HEAD src) | tar -x -C "$FIELD_ROOT/release"
: "${FIELD_BOOTSTRAP_PINS:?absolute path to the reviewed external node bootstrap pin list}"
export FIELD_BOOTSTRAP_PINS
field candidate
export FIELD_POLICY="$FIELD_ROOT/policy.candidate.json"
"$AI_CHEM_PY" -m json.tool "$FIELD_POLICY" | less
sha256sum "$FIELD_POLICY"
read -r -p 'Reviewed field policy SHA256: ' FIELD_POLICY_SHA256
export FIELD_POLICY_SHA256
export BUILD_DIR="$FIELD_ROOT/build"
mkdir "$BUILD_DIR"
"$AI_CHEM_PY" -B "$REPO/tools/boundary/build_handoff_header.py" \
    --policy "$FIELD_POLICY" --sha256 "$FIELD_POLICY_SHA256" > "$BUILD_DIR/handoff_release.h"
export FIELD_ENTRY="$BUILD_DIR/ai-chem-handoff"
cc -std=c99 -Wall -Wextra -Werror -static -I "$BUILD_DIR" \
    "$REPO/tools/boundary/handoff.c" -o "$FIELD_ENTRY"
readelf -lW "$FIELD_ENTRY"
sha256sum "$FIELD_ENTRY"
read -r -p 'Reviewed static entry SHA256: ' FIELD_ENTRY_SHA256
export FIELD_ENTRY_SHA256
```

Use the known matching CentOS 6.9 static toolchain/library search paths from the successful master build. The entry must have neither INTERP nor DYNAMIC. `plan direct` checks the ELF and both pins again. Inspect the candidate against the script capture: source tree, external inventory, exact shell and shell dependencies, PE wrapper and interpreter, loader, expected fixed environment, ordered PATH and library path. A site-proven direct-mode difference in a fixed variable needs explicit review and a separately retained new policy file/pin before building. Never add a wildcard. A candidate policy is a rehearsal input, never an approval record.

## Submit the direct entry once

```bash
field plan direct
read -r -p 'Type the displayed DIRECT token to submit that one job: ' token
field submit direct --confirm-token "$token"
```

Under the shared lock, the direct leg queries qacct for the script job again, checks the live response against the retained terminal summary, verifies the script job’s field evidence, and takes its own fresh admission snapshot. Its exact rendered command uses:

```text
qsub -clear -terse -b y -shell n -r n -cwd -hard -q all.q@node134 -pe mpi_32 32 -N ac_<direct-token> -j y -o <logs>/<direct-token>.out -v AI_CHEM_RUN_TOKEN=<direct-token>,AI_CHEM_MANIFEST_SHA256=<manifest-sha>,PATH=<profile-path>,SGE_CELL=<profile-cell>,BASH_ENV=<bundle>/provenance/observe_field.sh,AI_CHEM_FIELD_PY=<pinned-python> [profile site options] <entry> <entry-sha> <policy> <policy-sha> <direct-token> <manifest-sha>
```

After accounting is available:

```bash
field collect direct
cat "$FIELD_ROOT/direct.qacct"
field compare | tee "$FIELD_ROOT/comparison.txt"
```

The active execd config disappears on cleanup. Each shell capture retains its bytes, pe_hostfile, machines, proc cmdline, environment and shell maps as base64. The direct native child also writes the private `logs/<token>.measurement`. The compare command rereads both fences and checks the direct allocation hashes against the receipt measurements. For example, inspect the five arguments directly:

```bash
"$AI_CHEM_PY" - "$FIELD_ROOT" <<'PY'
import base64,json,sys
from pathlib import Path
root = Path(sys.argv[1])
for leg,token in json.loads((root/'tokens.json').read_bytes()).items():
    lines = (root/'logs'/(token+'.out')).read_bytes().splitlines()
    raw, = [json.loads(s[9:]) for s in lines if s.startswith(b'FIELD_V1 ')]
    print(leg, base64.b64decode(raw['argv']).split(b'\0')[:-1])
    for s in base64.b64decode(raw['config']).splitlines():
        if s.startswith((b'script_file=',b'njob_args=',b'job_arg')):
            print(s.decode())
PY
```

## Decision and recovery

| Check | Acceptance criterion |
|---|---|
| Dispatch and identity | Two distinct positive qsub IDs, distinct tokens and two permanent per-account fences. Each matches its fresh admission record, independent spool and terminal accounting. Each accounting summary has the expected user, token-bearing name, node134, all.q, mpi_32, 32 slots, non-AR, failed=0 and **exit_status=73**. A zero script exit cannot pass. |
| Independent node allocation | Site-owned non-user-writable spool chain, same validated job/task identity, a single node134 PE row for 32 slots, 32 node134 machinefile lines, correctly owned job scratch, pinned wrapper, absent node preload and the 39368 node cache pin. |
| Command and payload | Script spool contains the fixed bytes, zero job args. Direct spool names the exact entry separately; args 1–5 are respectively entry digest, absolute policy path, policy digest, direct token and manifest digest. Child measurement reports MEASURED and the matching three live allocation hashes. The fixed script produced its expected stdout in both jobs. |
| Bash comparison | Review raw argv including argv[0], script operand and flags, Bash binary/maps, cwd, full PATH, stdout/stderr join, all descriptor targets, access flags, umask, all limits, signals and script exit. FD 0 must resolve to /dev/null; 1 and 2 must reach the same per-leg output file. Examine every extra descriptor (including Bash's script descriptor), unexpected flags or inherited I/O. Job IDs, token-specific output names and per-job TMPDIRs have independent identities. Preserve their original bytes. |
| Interpret differences | A spool-script operand versus `./run.sh` changes Bash argv and `$0`. Record the literal difference and its implications for positional arguments, relative lookup, startup and the original launcher. A different ordered PATH is reported even when each job has exactly its proven TMPDIR followed by the approved bytes. Any unexplained difference, missing measurement or unsupported mode leaves equivalence **PENDING**. A zero exit from `compare` means the required machine checks passed and a comparison is available for human review. |

On rejection inspect the saved qsub streams, job output, child measurement and qacct. Missing terminal accounting means wait and retry **collection only**. A timeout, malformed qsub response, crash after fencing, or a fence without an ID is **submission uncertain**. Use the fenced argv/name/token with read-only `qstat -u "$USER"`, `qstat -j JOB_ID` and `qacct -j JOB_ID` and retain the originals. Stop for reconciliation; never delete the fence, change the token or create another pair to retry. Production intent IDs and dispatch records are untouched. Store the private comparison alongside the referenced evidence; keep the original 39368 directory unchanged.

A successful rehearsal leaves the scientific hold in place. A d-shell pilot still requires review of the observed mode differences for the original launcher, its execution-node MPI/rank and library resolution, a separately implemented and reviewed science-capable one-use handoff, genuine Effective Execution and live authorization, and the ordinary Controller gates. The matched script digest in the native parent remains exclusively the non-scientific digest.
