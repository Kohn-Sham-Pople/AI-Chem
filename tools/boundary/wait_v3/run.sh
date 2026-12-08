#!/bin/bash
"$AI_CHEM_FIELD_PY" -I -S -B ./provenance/observe_wait.py "$$" "$0" "$-" "$(umask)" explicit_payload_v3 \
    "$PPID" "$BASH_VERSION" "${JOB_SCRIPT+x}" "${JOB_SCRIPT-}" "${__ac_start[@]}" || exit 74
exit 73
