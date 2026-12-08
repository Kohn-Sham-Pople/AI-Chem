# A shell-local array cannot be inherited from a PE startup shell.
__ac_diag_hook=( "$$" NO_MATCH )
if [[ $0 == ./run.sh || ( -n ${JOB_SCRIPT:-} && $0 == "$JOB_SCRIPT" ) ]]; then
    __ac_diag_hook[1]=MATCH
fi
