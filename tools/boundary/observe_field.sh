# Both field legs use this pinned startup file. Unrelated PE shells do nothing.
if [[ $0 == ./run.sh || ( -n ${JOB_SCRIPT:-} && $0 == "$JOB_SCRIPT" ) ]]; then
    # At the first payload builtin Bash has opened the script descriptor.
    trap 'trap - DEBUG
          "$AI_CHEM_FIELD_PY" -I -S -B ./provenance/observe_field.py \
              "$$" "$0" "$-" "$(umask)" "$BASH_COMMAND" || exit 74' DEBUG
fi
