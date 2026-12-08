#!/bin/bash
# Master inspection and preparation only. Neither action dispatches a job.
set -euo pipefail
umask 077
case "${1:-}" in inspect|plan|recovery-plan) action="$1";; *) echo 'usage: bash tools/boundary/plan_direct_env.sh inspect|plan|recovery-plan' >&2; exit 2;; esac
test "$(git symbolic-ref HEAD)" = refs/heads/codex/step1-3-submission
git diff --quiet HEAD -- src tools/boundary
repo="$(pwd -P)"
py="${AI_CHEM_PY:-$HOME/apps/python39/bin/python3.9}"
export PYTHONPATH="$repo/src:$HOME/apps/phase1_pyext${PYTHONPATH:+:$PYTHONPATH}"
export FIELD_ROOT="${FIELD_ROOT:-$HOME/AI-Chem-runtime/evidence/step1-3-d/node-field/handoff-node134-v1}"
base="$(dirname "$FIELD_ROOT")"
wr="$base/handoff-node134-direct-wait-v3"
export FIELD_SITE="${FIELD_SITE:-$FIELD_ROOT/site.json}"
if test -z "${SUBMIT_CONFIG:-}"; then read -r -p 'Existing offline SUBMIT_CONFIG for 39676: ' SUBMIT_CONFIG; fi
export SUBMIT_CONFIG
if test -z "${FIELD_SITE_SHA256:-}"; then
    FIELD_SITE_SHA256="$("$py" -B -c 'import json,sys; print(json.load(open(sys.argv[1]))["site_sha256"])' "$wr/reference.json")"
fi
export FIELD_SITE_SHA256
if test "$action" = recovery-plan && test -z "${WAIT_COLLECTION:-}"; then
    WAIT_COLLECTION="$("$py" -B -c 'import json,sys; print(json.load(open(sys.argv[1]))["collection"])' "$base/handoff-node134-direct-env-v1/prior.json")"
fi
if test -z "${WAIT_COLLECTION:-}"; then
    shopt -s nullglob
    choices=( "$wr"/collection-*/report.json )
    if test "${#choices[@]}" = 1; then WAIT_COLLECTION="$(dirname "${choices[0]}")"
    else
        printf 'Saved report: %s\n' "${choices[@]}"
        read -r -p 'Existing 39676 collection directory (absolute path): ' WAIT_COLLECTION
    fi
fi
export WAIT_COLLECTION
diag() { "$py" -B "$repo/tools/boundary/direct_env.py" "$@"; }
if test "$action" = recovery-plan; then
    recovery() { "$py" -B "$repo/tools/boundary/wait_after_env.py" "$@"; }
    dest="$base/handoff-node134-direct-wait-after-39677"
    if test ! -e "$dest"; then recovery prepare; fi
    recovery plan
elif test "$action" = inspect; then
    for archive in "$base/job-39368" "$base/job-39676" "$wr/logs" "$WAIT_COLLECTION"; do
        if test -d "$archive"; then find "$archive" -type f -print; fi
    done
    args=(inspect)
    if test -n "${ENV39368:-}"; then args+=(--env39368 "$ENV39368"); fi
    if test -n "${ENV39676:-}${CFG39676:-}"; then
        args+=(--env39676 "${ENV39676:?original native entry environ}" --config39676 "${CFG39676:?matching raw spool config}")
    fi
    diag "${args[@]}"
else
    test -z "${ENV39676:-}${CFG39676:-}" || { echo 'Review the archived pair with inspect first.' >&2; exit 1; }
    dest="$base/handoff-node134-direct-env-v1"
    if test ! -e "$dest"; then diag prepare; fi
    diag plan
fi
