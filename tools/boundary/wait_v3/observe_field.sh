# Bash 4.1 can still have the interpreter name in $0 here. Save it now.
# Arrays are shell-local. PE shells neither export these values nor emit records.
__ac_start=( "$$" "${JOB_ID-}" "${AI_CHEM_RUN_TOKEN-}" "${AI_CHEM_MANIFEST_SHA256-}"
             "$0" "${JOB_SCRIPT+x}" "${JOB_SCRIPT-}" NO_MATCH )
if [[ $0 == ./run.sh || ( -n ${JOB_SCRIPT:-} && $0 == "$JOB_SCRIPT" ) ]]; then
    __ac_start[7]=MATCH
fi
