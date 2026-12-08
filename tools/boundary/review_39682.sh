#!/bin/bash
# No scheduler commands. Only derived output in a fresh private directory.
set -euo pipefail
umask 077
repo="$(pwd -P)"
py="${AI_CHEM_PY:-$HOME/apps/python39/bin/python3.9}"
export PYTHONPATH="$repo/src:$HOME/apps/phase1_pyext${PYTHONPATH:+:$PYTHONPATH}"
if test -z "${SUBMIT_CONFIG:-}"; then read -r -p 'Existing offline SUBMIT_CONFIG used for 39682: ' SUBMIT_CONFIG; fi
base="$(dirname "${FIELD_ROOT:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1}")"
out="$(mktemp -d "$(dirname "$base")/review-39682.XXXXXXXX")"
printf 'Private review directory: %s\n' "$out"
"$py" -B "$repo/tools/boundary/review_39682.py" --config "$SUBMIT_CONFIG" --node-field "$base" "$@" > "$out/review.partial"
mv -- "$out/review.partial" "$out/review.json"
printf 'Verified review: %s/review.json\n' "$out"
