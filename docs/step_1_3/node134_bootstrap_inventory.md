# Acquire the node134 bootstrap pins for Direct Wait v3

After the structured permission failure in Job 39663, use the [runtime permission recovery procedure](node134_permission_recovery.md).

For the deployed account with failed Job 39657, use the [versioned loader recovery procedure](node134_bootstrap_recovery.md). It resumes the existing v3 identity.

Use this procedure from the HPC master when v3 setup and its historical reference already exist and no reviewed node pin array is available. Only the **submit** command below dispatches a job. It requests one non-rerunnable, non-AR allocation of 32 slots in `mpi_32` on `all.q@node134`, limited to five minutes or the shorter configured wall time. Its only operand is the deployed Python with `-I -S -B` and a fixed inventory program. The PE may run its normal start/stop helpers. There is no MPI, Bash payload, VASP, or waitpid experiment in this allocation.

## 1. Restore the existing deployment

Use one Bash session in the AI-Chem checkout. Restore the actual master Python path, offline config, and previously recorded site digest from the successful v3 setup. The master uses its SQLite extension. The isolated node interpreter receives no active PYTHONPATH. Keep the evidence private.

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
: "${AI_CHEM_PY:?restore the deployed Python 3.9.19 absolute path}"
: "${SUBMIT_CONFIG:?restore the existing offline submission config path}"
: "${FIELD_SITE_SHA256:?restore the reviewed site.json SHA256}"
export AI_CHEM_PY SUBMIT_CONFIG FIELD_SITE_SHA256
export FIELD_ROOT="${FIELD_ROOT:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1}"
export FIELD_SITE="${FIELD_SITE:-$FIELD_ROOT/site.json}"
export PYTHONPATH="$REPO/src:$HOME/apps/phase1_pyext${PYTHONPATH:+:$PYTHONPATH}"
export WAIT_ROOT="$(dirname "$FIELD_ROOT")/handoff-node134-direct-wait-v3"
export BOOT_ROOT="$(dirname "$FIELD_ROOT")/handoff-node134-bootstrap-v1"
export NODE_SOURCE="$WAIT_ROOT/release/src"
bootstrap() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/bootstrap_inventory.py" "$@"; }
waitfield() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/direct_wait.py" "$@"; }
test -s "$WAIT_ROOT/token"
test -s "$WAIT_ROOT/reference.json"
test -s "$WAIT_ROOT/bundle/provenance/manifest.json"
"$AI_CHEM_PY" -B -c 'import sys,sqlite3; assert sys.version_info[:3]==(3,9,19) and sqlite3.sqlite_version=="3.46.1"'
if test ! -e "$WAIT_ROOT/release"; then
    mkdir "$WAIT_ROOT/release"
    git archive 2f3c746d5944bcadcb2695a0d313e21c4d4c0c27 src | tar -x -C "$WAIT_ROOT/release"
fi
test -s "$NODE_SOURCE/ai_chem_input/submission/handoff.py"
```

Compare the reported HEAD to the delivered revision and verify the provenance of the existing release. Setup requires the exact file names and content hashes from the baseline commit’s src tree. The collector compares every file again on the node before importing the release. A partial or unexplained release requires inspection. Keep the original reference, manifest, tokens, failed acceptance records and permanent fences in place.

## 2. Prepare and inspect the acquisition plan

For this deployment, supply the archived 39368 map capture. The helper accepts raw Linux proc maps or one absolute executable mapping path per line. Read the original evidence file. If a raw capture has a different format, an exact absolute-path transcription may be supplied; retain both and compare them during review. These names direct additional **node-side** reads. The acquired report distinguishes live mappings from archived paths whose bytes were measured in the new job. Never feed it master map paths or master hashes. An existing acquisition directory resumes from its manifest.

```bash
if test ! -e "$BOOT_ROOT"; then
    read -r -p 'Absolute path to the Job 39368 node134 Python maps or executable path list: ' maps39368
    test -s "$maps39368"
    sha256sum "$maps39368"
    bootstrap setup --maps-39368 "$maps39368"
fi
bootstrap plan
```

Inspect the printed command for the exact interpreter, `-I -S -B`, inventory script path, `-b y -shell n`, queue, PE, 32 slots, hard wall time, token and private output. Submit only once, with competing submission paths coordinated for the admission/dispatch window; existing jobs may keep running. The helper checks both historical jobs with fresh accounting and owner-wide inventory, verifies RQS and Dialect evidence, counts seen and outstanding reservations under the shared Controller lock, and arms the account-wide fence before invoking qsub. The evidence-acquisition token is distinct from the v3 token.

```bash
read -r -p 'Enter the bootstrap token from the inspected plan: ' confirmed
bootstrap submit --confirm-token "$confirmed"
cat "$BOOT_ROOT/bootstrap-node134-v1.id"
```

After terminal accounting is available, run the following command. If the fence already exists, skip plan/submit and go directly to collection when the saved ID is present. An uncertain dispatch or missing ID requires reconciliation against the original token and fence. Never delete a fence or rerun submit to recover.

```bash
bootstrap collect
```

Collection requires the exact job identity, terminal non-AR accounting with failed and exit status both zero, absence from the active inventory and numeric detail, independent execd config with four arguments, protected spool, single-node PE hostfile, machines file, and exactly one complete matching node record. Joined PE messages remain in the raw output. Delayed accounting permits collection again. A rejected node observation, including a change to preload or loader resolution, keeps the transition closed.

## 3. Review the candidate

```bash
export FIELD_BOOTSTRAP_PINS="$BOOT_ROOT/bootstrap-pins.candidate.json"
"$AI_CHEM_PY" -B - "$BOOT_ROOT" <<'PY'
import hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
def load(p):
    return json.loads(p.read_bytes())
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
v = load(root/'verified.json')
audit = root/v['audit']
m = load(root/'bundle/manifest.json')
p = root/'bootstrap-pins.candidate.json'
r = load(audit/'node.json')
assert digest(p) == v['pins_sha256'] and digest(audit/'node.json') == v['node_sha256']
assert digest(root/'logs'/(m['token']+'.out')) == v['joined_sha256']
print('Audit', audit, 'job', v['job'], 'owner', m['owner'], 'node', r['host'])
print('Python', r['python_version'], r['python'], r['files'][r['python']]['sha256'], 'flags', r['flags'])
print('Job 39368 mapping input digest', m['archive_sha256'])
actual = set(r['map_files'].values())
historical = set(r['archived_files'].values())
print('Mapped now', len(actual), 'archived executable paths (canonical)', len(historical))
for k in sorted(actual | historical):
    print('mapped' if k in actual else 'archive-only', '39368' if k in historical else 'new', k, r['files'][k]['sha256'])
for name, mod in sorted(r['modules'].items()):
    print('module', name, mod)
for item in load(p):
    rec = r['files'][item['path']]
    assert item['sha256'] == rec['sha256']
    print('pin', item['sha256'], rec['uid'], rec['gid'], oct(rec['mode']), item['path'])
print('Candidate SHA256', digest(p))
PY
```

Review the following before using the digest:

- Compare the archived input digest and paths with the original 39368 evidence (42 executable mappings were reported). Explain changes to the actual mapped set. Check `node.json` and the archived qacct, active and detail queries. The manifest records the expected owner and separately pinned interpreter. The raw map, device and inode tie each currently mapped file to the descriptor whose bytes were hashed.
- Compare overlapping hashes with 39639. Review the shell dependency closure, loader, cache, PE wrapper, node preload absence and the current canonical file ownership and modes. The runtime PATH and library order are checked against the existing site policy. The Python executable, release tree and loader cache are pinned separately from the external array.
- Examine file-backed modules, native extensions, source, any existing import-cache files, and aliases. Built-ins and frozen modules derive from the interpreter. Generated typing/pyexpat submodules identify their parent. Review master import **names** as coverage hints. The master-only libxtables mapping supplies no node pin.
- The acquisition exercises the deployed handoff import, conditional field/schema imports, account lookup through NSS and the real node shell loader probe. The measuring program adds some imports. A single run cannot cover every lazy import, alternate NSS backend, future `dlopen`, changed bytecode, changed symlink or site update. File hashes describe the files read at capture; they do not authenticate execution against malicious same-UID or privileged code. If a relevant dependency, alias, permission or provenance remains unexplained, retain PENDING and preserve the capture. The snapshot grants no scientific approval.

## 4. Create the v3 candidate, build and plan

In the same shell, enter the digest you just reviewed. The transition checks the acquisition fence, audit, source, candidate pins, original reference and specific wait token. Candidate policy creation adds the source release and loader cache; the interpreter is a separate pin. The static builder embeds the resulting reviewed policy digest.

```bash
read -r -p 'Enter the reviewed external pin array SHA256: ' FIELD_BOOTSTRAP_PINS_SHA256
export FIELD_BOOTSTRAP_PINS_SHA256
export FIELD_POLICY="$WAIT_ROOT/policy.candidate.json"
export FIELD_ENTRY="$WAIT_ROOT/build/ai-chem-handoff"
if test ! -e "$FIELD_POLICY"; then waitfield candidate; fi
"$AI_CHEM_PY" -B -m json.tool "$FIELD_POLICY" | less
sha256sum "$FIELD_POLICY"
read -r -p 'Enter the reviewed v3 policy SHA256: ' FIELD_POLICY_SHA256
export FIELD_POLICY_SHA256
static_dir="$HOME/apps/glibc-static-2.12-1.209.el6/usr/lib64"
test -r "$static_dir/libc.a"
if test ! -e "$FIELD_ENTRY"; then
    header="$WAIT_ROOT/build/handoff_release.h"
    if test ! -e "$header"; then
        (set -C; "$AI_CHEM_PY" -B "$REPO/tools/boundary/build_handoff_header.py" \
            --policy "$FIELD_POLICY" --sha256 "$FIELD_POLICY_SHA256" > "$header")
    fi
    "$AI_CHEM_PY" -B "$REPO/tools/boundary/build_handoff_header.py" \
        --policy "$FIELD_POLICY" --sha256 "$FIELD_POLICY_SHA256" | cmp - "$header"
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

Inspect the direct wait plan for the existing v3 token, manifest and five native arguments. Stop at plan. That later, separately confirmed job has its own fresh admission and one-use fence. Acquisition does not establish Bash exit propagation, MPI or VASP equivalence, or scientific pilot readiness.
