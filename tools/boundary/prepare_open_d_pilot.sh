#!/bin/bash
# Master-only. No scheduler dispatch operation is exposed.
set -eu
umask 077
repo=$(pwd -P)
py=${AI_CHEM_PY:-$HOME/apps/python39/bin/python3.9}
export PYTHONPATH="$repo/src:$HOME/apps/phase1_pyext"
if test -z "${SUBMIT_CONFIG:-}"; then
    read -r -p 'Absolute path of Job 40051 offline Controller config: ' SUBMIT_CONFIG
fi
if test -z "${PILOT_CONFIG:-}"; then
    read -r -p 'Absolute path of the original d-shell submission draft: ' PILOT_CONFIG
fi
if test -z "${PILOT_REQUEST:-}"; then
    read -r -p 'Absolute path of the original d-shell submission request: ' PILOT_REQUEST
fi
export SUBMIT_CONFIG PILOT_CONFIG PILOT_REQUEST
for path in "$SUBMIT_CONFIG" "$PILOT_CONFIG" "$PILOT_REQUEST"; do
    case "$path" in /*) test -f "$path" ;; *) echo 'Absolute path required' >&2; exit 2 ;; esac
done
if test "$#" -eq 0; then
    exec "$py" -B "$repo/tools/boundary/open_d_pilot.py" prepare
fi
args=()
for root in "$@"; do args+=(--references "$root"); done
"$py" -B "$repo/tools/boundary/open_d_pilot.py" prepare "${args[@]}"
