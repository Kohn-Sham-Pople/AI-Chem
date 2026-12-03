#!/bin/bash
# Interactive master-side entry for the one held-range acquisition.
set -eu
umask 077
if [[ ! -t 0 ]]; then
    echo 'Run interactively on the submission master.' >&2
    exit 1
fi
: "${AI_CHEM_PY:?deployed master Python}" "${SUBMIT_CONFIG:?existing offline config}"
export SUBMIT_CONFIG
repo=$(cd "$(dirname "$0")/../.." && pwd -P)
export PYTHONPATH="$repo/src${PYTHONPATH:+:$PYTHONPATH}"
export RANGE_BASE="$HOME/AI-Chem-runtime/evidence/step1-3-d/admission-hm9j3nzx"
root="${RANGE_BASE%/*}/held-range-probe-v1"
probe() { "$AI_CHEM_PY" -B "$repo/tools/boundary/held_range_probe.py" "$@"; }

if [[ ! -e "$root" ]]; then probe prepare; fi
if [[ -e "$root/delete.intent" ]]; then
    if [[ ! -e "$root/delete.accepted" ]]; then
        echo 'Deletion is uncertain. Retain the fence and reconcile the existing intent.' >&2
        exit 1
    fi
    probe finish
    exit 0
fi
if [[ ! -e "$root/held-range.id" ]]; then
    probe plan
    read -r -p 'Reviewed RQS v3 absolute path: ' rqs
    read -r -p 'Reviewer-supplied RQS SHA-256: ' rqs_sha
    request=$(mktemp "$root/acquisition-request.XXXXXXXX")
    probe bootstrap-request --rqs "$rqs" "$rqs_sha" > "$request"
    cat "$request"
    printf '\nGive this unsigned request to the authorized reviewer: %s\n' "$request"
    read -r -p 'Separate, genuinely reviewed acquisition JSON absolute path: ' auth
    read -r -p 'Authorization SHA-256 from the trusted review channel: ' auth_sha
    probe bootstrap-check --authorization "$auth" "$auth_sha"
    probe plan
    read -r -p 'Type the displayed probe token to submit exactly one held job: ' token
    probe bootstrap-submit --authorization "$auth" "$auth_sha" --confirm-token "$token"
fi

cat "$root/held-range.id"
echo ' is the acknowledged job ID.'
capture_rc=0
probe capture || capture_rc=$?
if [[ $capture_rc != 0 ]]; then
    echo 'Capture is pending. Cleanup is available for the same verified held job.' >&2
    echo 'To retry observation before deletion, interrupt here and rerun this procedure.' >&2
fi
read -r -p 'Re-enter the acknowledged numeric ID to delete while held: ' job
probe delete --confirm-id "$job"
probe finish
exit "$capture_rc"
