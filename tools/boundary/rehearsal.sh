#!/bin/bash
printf '%s\n' "$0" "$PWD" "$JOB_ID" "$PATH" "$TMPDIR"
umask
ulimit -n
exit 73
