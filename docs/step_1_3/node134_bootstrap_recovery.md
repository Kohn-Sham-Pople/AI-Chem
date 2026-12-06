# Node134 loader recovery after Job 39657

After the structured permission failure in Job 39663, use the [runtime permission recovery procedure](node134_permission_recovery.md).

Job 39657 reached the shell loader parser. Its joined traceback, missing inventory record, and zero scheduler exit coexist. Inventory acceptance **failed**. The supplied CentOS 6.9 master listing reproduces a parser defect: the kernel vDSO can have an arrow and an empty target. The node’s failing line was never recorded. The master’s libxtables preload belongs to the master capture.

The successor uses a separate acquisition directory, token, manifest, five-minute-or-shorter wall time and permanent account-wide fence. It uses the existing Direct Wait v3 token, reference, bundle and future wait fence. The v1 acquisition and original 2f3c746d source release stay at their original paths. The successor release lives in `release-loader-v2/src`. Its exact source contents and collector have separate compiled-in SHA256 expectations in the master helper.

## Restore the master session and stage the successor

Run these blocks in order in Bash from the AI-Chem checkout. Restore the same three real environment values used for the last field job. Keep other submission paths idle during admission/dispatch. Existing running jobs can continue.

```bash
set -eu
set -o pipefail
umask 077
test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
git diff --quiet HEAD -- src tools/boundary
git fetch origin refs/heads/codex/step1-3-submission
git merge --ff-only FETCH_HEAD
git rev-parse HEAD
export REPO="$(pwd -P)"
: "${AI_CHEM_PY:?restore absolute deployed Python 3.9.19 path}"
: "${SUBMIT_CONFIG:?restore the existing offline submission config}"
: "${FIELD_SITE_SHA256:?restore the reviewed site digest}"
export AI_CHEM_PY SUBMIT_CONFIG FIELD_SITE_SHA256
export FIELD_ROOT="${FIELD_ROOT:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1}"
export FIELD_SITE="${FIELD_SITE:-$FIELD_ROOT/site.json}"
export PYTHONPATH="$REPO/src:$HOME/apps/phase1_pyext${PYTHONPATH:+:$PYTHONPATH}"
export WAIT_ROOT="$(dirname "$FIELD_ROOT")/handoff-node134-direct-wait-v3"
OLD_BOOT="$(dirname "$FIELD_ROOT")/handoff-node134-bootstrap-v1"
export BOOT_ROOT="$(dirname "$FIELD_ROOT")/handoff-node134-bootstrap-v2"
export NODE_SOURCE="$WAIT_ROOT/release-loader-v2/src"
export FIELD_BOOTSTRAP_PINS="$BOOT_ROOT/bootstrap-pins.candidate.json"
export FIELD_POLICY="$WAIT_ROOT/policy.candidate.json"
export FIELD_ENTRY="$WAIT_ROOT/build/ai-chem-handoff"
recover() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/bootstrap_inventory.py" --recover-39657 "$@"; }
waitfield() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/direct_wait.py" "$@"; }
test "$(cat "$OLD_BOOT/bootstrap-node134-v1.id")" = 39657
test -s "$OLD_BOOT/collection-mtr9u6u2/qacct.stdout"
test -s "$WAIT_ROOT/token"
test -s "$WAIT_ROOT/reference.json"
"$AI_CHEM_PY" -B -c 'import sys,sqlite3; assert sys.version_info[:3]==(3,9,19) and sqlite3.sqlite_version=="3.46.1"'
if test ! -e "$WAIT_ROOT/release-loader-v2"; then
    mkdir "$WAIT_ROOT/release-loader-v2"
    git archive HEAD src | tar -x -C "$WAIT_ROOT/release-loader-v2"
fi
if test ! -e "$BOOT_ROOT"; then recover setup; fi
```

Check the reported HEAD against the delivered commit before proceeding. Setup replays Job 39639’s authenticated shell observation, checks its raw loader grammar against its dependency names, and reuses the pinned 39368 mapping input. It verifies the original source bytes, 39657 fence and dispatch receipt, joined traceback, and archived accounting and absence queries. A conflict or partial setup requires inspection. Keep both source directories and all prior evidence.

## Inspect, then dispatch once

Skip this block if the successor already has a dispatch fence. If its job ID is known, continue with collection. If dispatch is uncertain, preserve the fence and reconcile the original token; a second dispatch is blocked.

```bash
recover plan
```

Inspect the token, exact isolated interpreter, `-I -S -B`, successor inventory path, `-clear -b y -shell n` options, `all.q@node134`, `mpi_32 32`, hard time limit and private output. Only the next command that calls **submit** dispatches a job.

```bash
read -r -p 'Enter the displayed successor acquisition token: ' confirmation
recover submit --confirm-token "$confirmation"
cat "$BOOT_ROOT/bootstrap-node134-v2.id"
```

Under the Controller lock the helper checks the unchanged historical failure and freshly reconciles **39612, 39639 and 39657** by exact non-AR accounting identity, owner-wide active inventory and numeric job detail. It applies the existing reviewed admission checks and includes the new 32 slots in the 320-slot budget. The new fence is durable before qsub. The acquisition invokes the isolated collector and the pinned loader’s `--list` operation. It never launches the Bash payload, MPI or VASP.

## Collect and inspect

After the new allocation has terminal accounting, run this block. Delayed accounting permits another **collect**. The command prints a new private audit directory even if validation fails.

```bash
recover collect
```

For either outcome, inspect the **printed** collection, in the same shell. If a nonzero result ended the shell under `set -e`, restore the variables and functions above. Keep the original unmodified joined output in the successor’s logs.

```bash
read -r -p 'Absolute successor collection directory printed by recover collect: ' AUDIT
"$AI_CHEM_PY" -B - "$AUDIT" "$BOOT_ROOT" <<'PY'
import base64, json, sys
from pathlib import Path
audit, root = map(Path,sys.argv[1:])
assert audit.parent == root and audit.name.startswith('collection-')
for name in ('node-failure.json','node.json','loader.json'):
    path = audit/name
    if path.is_file():
        record = json.loads(path.read_bytes())
        capture = record['node_probe']['loader_probe'] if name == 'node.json' else record.get('loader_probe')
        print(name, 'job', record['job'], 'issue', record.get('error'), flush=True)
        if capture:
            print('argv', capture['argv'], 'returncode', capture['returncode'], flush=True)
            for key in ('stdout_b64','stderr_b64'):
                print(key,flush=True)
                if capture[key] is not None:
                    sys.stdout.buffer.write(base64.b64decode(capture[key],validate=True))
                    sys.stdout.buffer.flush()
        break
else:
    print('No complete node record. Inspect joined.stdout and the original scheduler log.')
PY
```

`BOOTSTRAP_NODE_FAILURE` denotes a job-, host-, token- and manifest-matched failure. `BOOTSTRAP_NODE_RECORD` denotes missing, malformed or ambiguous framing. A traceback before the Python handler starts, a hard kill, or a truncated stream can leave no structured record. The collector flushes a separate loader record before parsing or checking dependency pins. The collection saves that record as loader.json and retains the joined bytes after terminal identity and absence checks, including when a final inventory record is missing. A loader spawn failure or timeout can have an unknown return code or partial output. Zero qacct status alone never publishes pins. Stop after any rejection; there is no retry allocation in this procedure.

**Review before policy creation.** Compare the raw listing, stderr and argv against 39639’s node evidence, the manifest’s shell/loader/library pins, and the real PE allocation. The parser handles only the named x86-64 vDSO forms, named dependencies with absolute targets, and the actual interpreter entry. The acquisition separately checks the canonical ELF interpreter, protected cache, absent system preload, library pins and exact closure on node134. Ordinary dependencies must use the same lookup paths seen in 39639. The release uses Python 3.9.19 rather than the system Python. Its Linux map parser still rejects unrecognized executable mappings, and the node-side compiler and system Bash configuration are untouched. Review Python source, cache, native extensions, executable mappings and archived-only paths as described in [the pin review procedure](node134_bootstrap_inventory.md#3-review-the-candidate). The master’s capture cannot justify any extra node pin.

## Resume the existing v3 candidate, static build and plan

Run only after successful collection and review. Inspect the two JSONs and compare the printed digests before entering them. A pre-existing file from an interrupted build requires inspection. The procedure uses exclusive creation or comparison for generated inputs.

```bash
test -s "$BOOT_ROOT/verified.json"
less <("$AI_CHEM_PY" -B -m json.tool "$FIELD_BOOTSTRAP_PINS")
sha256sum "$FIELD_BOOTSTRAP_PINS"
read -r -p 'Enter the reviewed successor pin array SHA256: ' FIELD_BOOTSTRAP_PINS_SHA256
export FIELD_BOOTSTRAP_PINS_SHA256
if test ! -e "$FIELD_POLICY"; then waitfield candidate; fi
less <("$AI_CHEM_PY" -B -m json.tool "$FIELD_POLICY")
sha256sum "$FIELD_POLICY"
read -r -p 'Enter the reviewed v3 policy SHA256: ' FIELD_POLICY_SHA256
export FIELD_POLICY_SHA256
static_dir="$HOME/apps/glibc-static-2.12-1.209.el6/usr/lib64"
test -r "$static_dir/libc.a"
header="$WAIT_ROOT/build/handoff_release.h"
header_for_policy() {
    "$AI_CHEM_PY" -B "$REPO/tools/boundary/build_handoff_header.py" --policy "$FIELD_POLICY" --sha256 "$FIELD_POLICY_SHA256"
}
if test ! -e "$header"; then (set -C; header_for_policy > "$header"); fi
header_for_policy | cmp - "$header"
if test ! -e "$FIELD_ENTRY"; then
    LIBRARY_PATH="$static_dir${LIBRARY_PATH:+:$LIBRARY_PATH}" cc -std=c99 -Wall -Wextra -Werror \
        -static -L"$static_dir" -I "$WAIT_ROOT/build" "$REPO/tools/boundary/handoff.c" -o "$FIELD_ENTRY"
fi
headers="$(readelf -lW "$FIELD_ENTRY")"
printf '%s\n' "$headers"
if printf '%s\n' "$headers" | grep -E '^[[:space:]]*(INTERP|DYNAMIC)[[:space:]]'; then exit 1; fi
sha256sum "$FIELD_ENTRY"
read -r -p 'Enter the reviewed static entry SHA256: ' FIELD_ENTRY_SHA256
export FIELD_ENTRY_SHA256
waitfield plan
```

Stop at plan. A later Direct Wait dispatch needs its own confirmation, fresh admission, reconciliation of all three historical jobs and the completed successor, and its own unused fence. Both acquisition fences and the failed historical acceptances remain in place. Scientific execution stays PENDING.
