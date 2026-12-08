#!/bin/bash
# This is the ordinary SGE script operand. All records identify this shell.
diag_record() {
    builtin printf 'FIELD_D2\t%s\t%s\t%s\t%s\t%s' "$1" "$JOB_ID" "$AI_CHEM_RUN_TOKEN" "$AI_CHEM_MANIFEST_SHA256" "$$"
    shift
    builtin printf '\t%s' "$@"
    builtin printf '\n'
}
trap 'diag_status=$?; trap - EXIT; diag_record EXIT "$diag_status"; exit "$diag_status"' EXIT
IFS= read -r diag_python < ./provenance/python.path || exit 74
# Compare Bash variables here. /proc/PID/environ is a separate exec-time observation.
diag_value() {
    if [[ $1 != x ]]; then diag_state=ABSENT
    elif [[ $2 == "$3" ]]; then diag_state=MATCH
    else diag_state=DIFFERENT
    fi
}
diag_value "${BASH_ENV+x}" "${BASH_ENV-}" "$PWD/provenance/observe_field.sh"
diag_bash_env=$diag_state
diag_value "${JOB_SCRIPT+x}" "${JOB_SCRIPT-}" "$0"
diag_job_script=$diag_state
diag_value "${AI_CHEM_FIELD_PY+x}" "${AI_CHEM_FIELD_PY-}" "$diag_python"
diag_hook=UNOBSERVED
if [[ ${__ac_diag_hook[0]-} == "$$" ]]; then diag_hook=${__ac_diag_hook[1]}; fi
diag_record SHELL "$BASH_VERSION" "$-" "$PPID" "$0" "$UID" "$EUID" "${GROUPS[*]}" "$diag_bash_env" "$diag_job_script" "$diag_state" "$diag_hook"
"$diag_python" -I -S -B ./provenance/observer_v2.py "$$" "$0" "$-" "$(umask)" explicit_payload
diag_record OBSERVER_RC "$?"
/bin/sleep 5
diag_record DELAY_RC "$?"
diag_record TERMINAL 73
exit 73
