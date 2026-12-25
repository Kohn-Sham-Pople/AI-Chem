#!/bin/bash
# Run from the reviewed checkout on the master. No scheduler or launch commands.
set -eu
umask 077
test "$#" -eq 0
export AI_CHEM_PY="$HOME/apps/python39/bin/python3.9"
export PYTHONPATH="$PWD/src:$HOME/apps/phase1_pyext"
runtime="$HOME/AI-Chem-runtime"
ev="$runtime/evidence/step1-3-d"
root="$ev/open-d-pilot-after-40058"
original_path() {
  local path="$1"
  if test -z "$path"; then
    path=$(find "$runtime" -type d \( -iname '*quarantin*' -o -name output -o -name staging \) -prune -o \
      -type f -name "$2" -print) || return 1
  fi
  [[ "$path" = /* && "$path" != *$'\n'* && -f "$path" && -r "$path" && ! -L "$path" ]] || return 1
  printf '%s\n' "$path"
}
SUBMIT_CONFIG=${SUBMIT_CONFIG:-$ev/node-field/handoff-node134-v1/config.admission-reviewed.json}
SUBMIT_CONFIG=$(original_path "$SUBMIT_CONFIG" config.admission-reviewed.json)
PILOT_CONFIG=$(original_path "${PILOT_CONFIG:-${DRAFT_CONFIG:-}}" submission_d.identity-draft.json)
PILOT_REQUEST=$(original_path "${PILOT_REQUEST:-${SUBMIT_REQUEST:-}}" request_d.bundle-draft.json)
export SUBMIT_CONFIG PILOT_CONFIG PILOT_REQUEST
predecessor=e6930204042317257cf70ed0d8d63c4d764ece7249a67c70492f5ffc86f72a98
review=8dbf2430359904114989bcaa9e9767ad0d4de3c6d63ec546f7284ba8cd169081
verify_records() {
  printf '%s  %s\n' "$predecessor" "$root/predecessor.json" \
    "$review" "$root/scientific-review.json" | sha256sum -c -
}
verify_records
"$AI_CHEM_PY" -B tools/boundary/pilot_closure.py
verify_records
sha256sum "$root/closure-40093-v1.json"
