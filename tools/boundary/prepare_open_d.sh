#!/bin/bash
# Offline only. Publish a complete private artifact or retain its partial file.
set -eu
umask 077
repo=$(pwd -P)
py=${AI_CHEM_PY:-$HOME/apps/python39/bin/python3.9}
export PYTHONPATH="$repo/src:$HOME/apps/phase1_pyext${PYTHONPATH:+:$PYTHONPATH}"
base=${NODE_FIELD:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field}
review=${ARCHIVED_REVIEW:-$HOME/AI-Chem-runtime/evidence/step1-3-d/review-39682.mBGuBOwS/review.json}
if test -z "${FIELD_CONFIG:-}"; then read -r -p 'Absolute path of offline field config for Job 39682: ' FIELD_CONFIG; fi
args=(--node-field "$base" --field-config "$FIELD_CONFIG" --review "$review")
case "${1:-prepare}" in
  diagnostic) args+=(--diagnostic-only); artifact=diagnostic.json ;;
  prepare|header)
    if test -z "${PILOT_CONFIG:-}"; then read -r -p 'Absolute path of original offline d-shell submission config: ' PILOT_CONFIG; fi
    if test -z "${PILOT_REQUEST:-}"; then read -r -p 'Absolute path of original d-shell submission request: ' PILOT_REQUEST; fi
    args+=(--config "$PILOT_CONFIG" --request "$PILOT_REQUEST"); artifact=candidate.json
    if test "${1:-prepare}" = header; then
      args+=(--header-policy "${PRODUCTION_RUNTIME:?existing separate production node policy required}" --policy-sha256 "${PRODUCTION_RUNTIME_SHA:?reviewed policy digest required}" --candidate-sha256 "${CANDIDATE_SHA:?reviewed candidate digest required}")
      artifact=handoff_release.h
    fi ;;
  *) exit 2 ;;
esac
out=$(mktemp -d "$(dirname "$base")/open-d-review.XXXXXXXX")
printf 'Private directory: %s\n' "$out"
"$py" -B "$repo/tools/boundary/open_d_candidate.py" "${args[@]}" > "$out/partial"
mv -- "$out/partial" "$out/$artifact"
sha256sum "$out/$artifact"
