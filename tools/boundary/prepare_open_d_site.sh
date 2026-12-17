#!/bin/bash
# Master inspection or preparation only. Submission is deliberately excluded.
set -eu
umask 077
repo=$(pwd -P)
py=${AI_CHEM_PY:-$HOME/apps/python39/bin/python3.9}
export PYTHONPATH="$repo/src:$HOME/apps/phase1_pyext"
base="$HOME/AI-Chem-runtime/evidence/step1-3-d"
candidate="$base/open-d-review.B5Ge0zw1/candidate.json"
pin=6c81571a507cebd797d3c3568175fbf0b70d5f624799bc7b7f19bfafb1b9dbc9
check_candidate() { printf '%s  %s\n' "$pin" "$candidate" | sha256sum -c -; }
check_candidate
case "${1:-prepare}" in
    inspect)
        "$py" -B "$repo/tools/boundary/open_d_site.py" plan --candidate "$candidate"
        ;;
    prepare|plan|prepare-recovery|plan-recovery|prepare-cwd-recovery|plan-cwd-recovery|prepare-runtime-recovery|plan-runtime-recovery|prepare-search-recovery|plan-search-recovery|prepare-rank-recovery|plan-rank-recovery)
        SUBMIT_CONFIG=${SUBMIT_CONFIG:-${FIELD_CONFIG:-}}
        if test -z "$SUBMIT_CONFIG"; then
            read -r -p 'Absolute path of the offline Controller config used for Job 39682: ' SUBMIT_CONFIG
        fi
        case "$SUBMIT_CONFIG" in /*) ;; *) echo 'Absolute field config path required' >&2; exit 2 ;; esac
        export SUBMIT_CONFIG
        operation=${1:-prepare}
        if test "$#" -gt 0; then shift; fi
        "$py" -B "$repo/tools/boundary/mpi_release.py" "$operation" "$@"
        ;;
    *) echo 'usage: bash tools/boundary/prepare_open_d_site.sh [inspect|prepare|plan|prepare-recovery|plan-recovery|prepare-cwd-recovery|plan-cwd-recovery|prepare-runtime-recovery|plan-runtime-recovery|prepare-search-recovery|plan-search-recovery|prepare-rank-recovery|plan-rank-recovery]' >&2; exit 2 ;;
esac
check_candidate
