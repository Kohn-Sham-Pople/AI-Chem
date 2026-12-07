#!/bin/bash
# Master only. Inspect the Job 39669 pins, correct the candidate, build and print the plan.
set -euo pipefail
umask 077
export REPO="$(pwd -P)"
test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
git diff --quiet HEAD -- src tools/boundary
export AI_CHEM_PY="${AI_CHEM_PY:-$HOME/apps/python39/bin/python3.9}"
export PYTHONPATH="$REPO/src:$HOME/apps/phase1_pyext${PYTHONPATH:+:$PYTHONPATH}"
export FIELD_ROOT="${FIELD_ROOT:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1}"
export FIELD_SITE="${FIELD_SITE:-$FIELD_ROOT/site.json}"
if test -z "${SUBMIT_CONFIG:-}"; then
    read -r -p 'Absolute path of the existing offline SUBMIT_CONFIG used for Job 39669: ' SUBMIT_CONFIG
fi
export SUBMIT_CONFIG
WAIT_ROOT="$(dirname "$FIELD_ROOT")/handoff-node134-direct-wait-v3"
boot="$(dirname "$FIELD_ROOT")/handoff-node134-bootstrap-v3"
if test -z "${FIELD_SITE_SHA256:-}"; then
    FIELD_SITE_SHA256="$("$AI_CHEM_PY" -B -c 'import json,sys; print(json.load(open(sys.argv[1]))["site_sha256"])' "$WAIT_ROOT/reference.json")"
fi
export FIELD_SITE_SHA256
export NODE_SOURCE="$WAIT_ROOT/release-loader-v2/src"
export FIELD_BOOTSTRAP_PINS="$boot/bootstrap-pins.candidate.json"
export FIELD_BOOTSTRAP_PINS_SHA256=e2d21b26aaa0b72b45ee5aef5a37026314c51f6ac21950db9ce4b5476bda6896
digest() { sha256sum -- "$1" | cut -d' ' -f1; }
waitfield() { "$AI_CHEM_PY" -B "$REPO/tools/boundary/direct_wait.py" "$@"; }
test "$(cat "$boot/bootstrap-node134-v3.id")" = 39669
test "$(digest "$FIELD_BOOTSTRAP_PINS")" = "$FIELD_BOOTSTRAP_PINS_SHA256"
test "$("$AI_CHEM_PY" -B -c 'import json,sys; print(len(json.load(open(sys.argv[1]))))' "$FIELD_BOOTSTRAP_PINS")" = 185

original="$WAIT_ROOT/policy.candidate.json"
export FIELD_POLICY="$WAIT_ROOT/policy.cwd-corrected.json"
original_sha="$(digest "$original")"
waitfield correct-candidate --original-sha256 "$original_sha"
"$AI_CHEM_PY" -B - "$original" "$FIELD_POLICY" <<'PY'
import json, sys
with open(sys.argv[1]) as f:
    old = json.load(f)
with open(sys.argv[2]) as f:
    new = json.load(f)
env = new['fixed_environment']
print("Original SGE_CWD_PATH =", repr(old['fixed_environment']['SGE_CWD_PATH']))
print("Corrected cwd =", repr(new['cwd']))
print(json.dumps(env, sort_keys=True, indent=2))
old['fixed_environment']['SGE_CWD_PATH'] = new['cwd']
if old != new or env['SGE_O_WORKDIR'] != new['cwd']:
    sys.exit('STOP unexpected candidate differences')
PY
sha256sum -- "$original" "$FIELD_POLICY"
read -r -p 'After reviewing every fixed variable, enter the corrected policy SHA256: ' FIELD_POLICY_SHA256
export FIELD_POLICY_SHA256
test "$FIELD_POLICY_SHA256" = "$(digest "$FIELD_POLICY")"

build="$WAIT_ROOT/build-cwd-corrected"
export FIELD_ENTRY="$build/ai-chem-handoff"
static_dir="$HOME/apps/glibc-static-2.12-1.209.el6/usr/lib64"
test ! -L "$build"
if test ! -d "$build"; then mkdir -m 700 -- "$build"; fi
stage="$(mktemp -d "$build/.compile.XXXXXXXX")"
trap 'rm -f -- "$stage/handoff_release.h" "$stage/ai-chem-handoff"; rmdir -- "$stage"' EXIT
"$AI_CHEM_PY" -B "$REPO/tools/boundary/build_handoff_header.py" \
    --policy "$FIELD_POLICY" --sha256 "$FIELD_POLICY_SHA256" > "$stage/handoff_release.h"
LIBRARY_PATH="$static_dir${LIBRARY_PATH:+:$LIBRARY_PATH}" cc -std=c99 -Wall -Wextra -Werror \
    -static -L"$static_dir" -I "$stage" "$REPO/tools/boundary/handoff.c" -o "$stage/ai-chem-handoff"
headers="$(LC_ALL=C readelf -lW "$stage/ai-chem-handoff")"
printf '%s\n' "$headers"
if grep -Eq '^[[:space:]]*(INTERP|DYNAMIC)[[:space:]]' <<<"$headers"; then
    echo 'STOP unexpected dynamic ELF segment' >&2
    exit 1
fi
# Exclusively publish each file. An earlier interrupted build can resume on identical bytes.
for name in handoff_release.h ai-chem-handoff; do
    test ! -L "$build/$name"
    if test ! -e "$build/$name"; then ln -T -- "$stage/$name" "$build/$name"; fi
    test -f "$build/$name"
    cmp -- "$stage/$name" "$build/$name"
done
sha256sum -- "$FIELD_ENTRY"
read -r -p 'Enter the verified static entry SHA256: ' FIELD_ENTRY_SHA256
export FIELD_ENTRY_SHA256
test "$FIELD_ENTRY_SHA256" = "$(digest "$FIELD_ENTRY")"
waitfield plan
