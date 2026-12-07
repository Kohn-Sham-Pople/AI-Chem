# Resume node134 acquisition after Job 39663

For the accepted Job 39669 inventory and an existing candidate with the Job 39639 working directory, resume at [Direct Wait candidate correction](node134_candidate_correction.md).

Job 39663 reached Python module inventory after verifying the Bash loader closure. Its v2 collector rejected the writable Python cache directory. Zero scheduler exit status did not establish inventory success. This procedure replays the structured failure from `collection-kug8pz7e`, checks the repaired installations on the master, and permits one new measurement on node134. The new acquisition has its own v3 directory, token and permanent fence. It runs the exact v2 collector and retains the existing Direct Wait token, reference, payload and `release-loader-v2/src`. Its joined record markers still say V2.

## 1. Restore the master shell and run the read-only check

Start in the AI-Chem checkout using the master environment that passed the runtime smoke test. Keep its working runtime library paths. The commands restore the Controller Python extension path. The helper discovers the private OpenSSL prefix from the master Python's actual libssl and libcrypto mappings. Use the offline config from Job 39663. The shell restores the site digest from the existing v3 reference if it is unset. Historical receipt verification checks that reference against the original evidence.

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
export AI_CHEM_PY="${AI_CHEM_PY:-$HOME/apps/python39/bin/python3.9}"
export PYTHONPATH="$REPO/src:$HOME/apps/phase1_pyext${PYTHONPATH:+:$PYTHONPATH}"
export FIELD_ROOT="${FIELD_ROOT:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1}"
export FIELD_SITE="${FIELD_SITE:-$FIELD_ROOT/site.json}"
if test -z "${SUBMIT_CONFIG:-}"; then
    read -r -p 'Existing offline SUBMIT_CONFIG absolute path used for 39663: ' SUBMIT_CONFIG
fi
export SUBMIT_CONFIG
export WAIT_ROOT="$(dirname "$FIELD_ROOT")/handoff-node134-direct-wait-v3"
if test -z "${FIELD_SITE_SHA256:-}"; then
    FIELD_SITE_SHA256="$("$AI_CHEM_PY" -B -c 'import json,sys; print(json.load(open(sys.argv[1]))["site_sha256"])' "$WAIT_ROOT/reference.json")"
fi
export FIELD_SITE_SHA256
export BOOT_ROOT="$(dirname "$FIELD_ROOT")/handoff-node134-bootstrap-v3"
export NODE_SOURCE="$WAIT_ROOT/release-loader-v2/src"
export FIELD_BOOTSTRAP_PINS="$BOOT_ROOT/bootstrap-pins.candidate.json"
export FIELD_POLICY="$WAIT_ROOT/policy.candidate.json"
export FIELD_ENTRY="$WAIT_ROOT/build/ai-chem-handoff"
static_dir="$HOME/apps/glibc-static-2.12-1.209.el6/usr/lib64"
recover() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/bootstrap_inventory.py" --recover-39663 "$@"; }
waitfield() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/direct_wait.py" "$@"; }
recover preflight
```

Check the reported checkout SHA against the delivered commit. A successful preflight prints a JSON summary with `scope=master_only`, runtime roots and counts, cache mode and static library directory. It checks the active master SQLite extension and private mapped-file paths, traverses the private Python and OpenSSL installations, checks ownership, permissions and aliases, verifies the pinned interpreter and deployed release, and imports the validator in the pinned Python with `-I -S -B`. It exercises the deployed collector's file, module, bytecode and mapped-inode checks on locally available dependencies. It also checks compiler, assembler, linker, startup objects, archives, and syntax-checks the handoff headers. Final linking and ELF verification take place after policy creation. The preflight writes no pin list and performs no permission changes. The node makes its own measurements. A local failure leaves dispatch unavailable.

## 2. Inspect and submit the one-use acquisition

For a fresh attempt, run setup and inspect the plan. If the v3 acquisition already has a permanent fence, skip submission. A saved ID permits collection; an uncertain dispatch without an ID requires reconciliation with the existing token and fence.

```bash
if test ! -e "$BOOT_ROOT"; then recover setup; fi
recover plan
```

Confirm the new bootstrap token, the private v3 output path, the isolated Python and the fixed inventory operand. Expect a non-rerunnable direct job on `all.q@node134`, `mpi_32 32`, and a hard wall time of five minutes or less. Keep other submission paths coordinated during admission and dispatch. Existing scientific jobs can continue running. Only the operator executes this block.

```bash
read -r -p 'Enter the new bootstrap token from the inspected plan: ' confirmed
recover submit --confirm-token "$confirmed"
cat "$BOOT_ROOT/bootstrap-node134-v3.id"
```

The submit command repeats the local preflight under the authoritative lock. It requires fresh exact terminal accounting and absence from owner inventory and numeric job detail for **39612, 39639, 39657 and 39663**, verifies the reviewed RQS and Dialect evidence, applies non-AR and the 320-slot admission budget including these 32 slots, then arms its permanent fence before the single qsub call. All four historical identities and fences stay in place.

## 3. Collect node evidence and review the pins

Once terminal accounting is available, run this block. Delayed accounting permits collection again. A missing or rejected node record, changed history, unsafe path or uncertain dispatch calls for inspection of the saved evidence. Preserve the fence even if qacct reports zero.

```bash
recover collect
```

A successful collection reports the candidate SHA256. Examine the actual node record, executable mappings, archived-only paths, imported sources, cached bytecode and extension hashes. Compare ownership and permissions on the node, the interpreter and overlapping hashes from Job 39639, and the separate source and cache pins. The master-only libxtables observation supplies no node pin.

```bash
test -s "$BOOT_ROOT/verified.json"
audit="$("$AI_CHEM_PY" -B -c 'import json,sys; print(json.load(open(sys.argv[1]))["audit"])' "$BOOT_ROOT/verified.json")"
less <("$AI_CHEM_PY" -B -m json.tool "$BOOT_ROOT/$audit/node.json")
less <("$AI_CHEM_PY" -B -m json.tool "$FIELD_BOOTSTRAP_PINS")
sha256sum "$FIELD_BOOTSTRAP_PINS"
read -r -p 'Enter the SHA256 of the node pin array you reviewed: ' FIELD_BOOTSTRAP_PINS_SHA256
export FIELD_BOOTSTRAP_PINS_SHA256
test "$FIELD_BOOTSTRAP_PINS_SHA256" = "$(sha256sum "$FIELD_BOOTSTRAP_PINS" | cut -d' ' -f1)"
if test ! -e "$FIELD_POLICY"; then waitfield candidate; fi
less <("$AI_CHEM_PY" -B -m json.tool "$FIELD_POLICY")
sha256sum "$FIELD_POLICY"
read -r -p 'Enter the reviewed Direct Wait policy SHA256: ' FIELD_POLICY_SHA256
export FIELD_POLICY_SHA256
```

## 4. Build the static entry and stop at plan

For a resumed build use the previously reviewed entry digest for this same policy and build. Inspect incomplete or conflicting artifacts before proceeding.

```bash
header="$WAIT_ROOT/build/handoff_release.h"
header_for_policy() {
    "$AI_CHEM_PY" -B "$REPO/tools/boundary/build_handoff_header.py" --policy "$FIELD_POLICY" --sha256 "$FIELD_POLICY_SHA256"
}
if test ! -e "$header"; then (set -C; header_for_policy > "$header"); fi
header_for_policy | cmp - "$header"
if test ! -e "$FIELD_ENTRY"; then
    LIBRARY_PATH="$static_dir${LIBRARY_PATH:+:$LIBRARY_PATH}" cc -std=c99 -Wall -Wextra -Werror \
        -static -L"$static_dir" -I "$WAIT_ROOT/build" "$REPO/tools/boundary/handoff.c" -o "$FIELD_ENTRY"
else
    : "${FIELD_ENTRY_SHA256:?restore the reviewed digest for this existing entry and policy}"
    test "$FIELD_ENTRY_SHA256" = "$(sha256sum "$FIELD_ENTRY" | cut -d' ' -f1)"
fi
headers="$(readelf -lW "$FIELD_ENTRY")"
printf '%s\n' "$headers"
if printf '%s\n' "$headers" | grep -E '^[[:space:]]*(INTERP|DYNAMIC)[[:space:]]'; then exit 1; fi
sha256sum "$FIELD_ENTRY"
read -r -p 'Enter the verified static ELF SHA256: ' FIELD_ENTRY_SHA256
export FIELD_ENTRY_SHA256
waitfield plan
```

The plan must show the existing Direct Wait token, pinned static entry, policy and manifest. Stop here. Scientific execution stays PENDING. The existing independent waitpid receipt and accounting checks still apply to the Direct Wait workflow.
