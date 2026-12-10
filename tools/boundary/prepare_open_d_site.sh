#!/bin/bash
# Master-only review and private staging. Never execute a rank or arm a fence.
set -eu
umask 077
case "${1:-prepare}" in
    inspect|prepare) mode=${1:-prepare} ;;
    *) echo 'usage: bash tools/boundary/prepare_open_d_site.sh [inspect|prepare]' >&2; exit 2 ;;
esac
repo=$(pwd -P)
py=${AI_CHEM_PY:-$HOME/apps/python39/bin/python3.9}
export PYTHONPATH="$repo/src:$HOME/apps/phase1_pyext"
base="$HOME/AI-Chem-runtime/evidence/step1-3-d"
candidate="$base/open-d-review.B5Ge0zw1/candidate.json"
pin=6c81571a507cebd797d3c3568175fbf0b70d5f624799bc7b7f19bfafb1b9dbc9
check_candidate() { printf '%s  %s\n' "$pin" "$candidate" | sha256sum -c -; }
check_candidate
out=$(mktemp -d "$base/open-d-site-review.XXXXXXXX")
printf 'Private master review: %s\n' "$out"
"$py" -B "$repo/tools/boundary/open_d_site.py" plan --candidate "$candidate" > "$out/site.partial"
mv "$out/site.partial" "$out/site.json"
sha256sum "$out/site.json"
if test "$mode" = prepare; then
    SUBMIT_CONFIG=${SUBMIT_CONFIG:-${FIELD_CONFIG:-}}
    if test -z "$SUBMIT_CONFIG"; then
        read -r -p 'Absolute path of the offline Controller config used for Job 39682: ' SUBMIT_CONFIG
    fi
    case "$SUBMIT_CONFIG" in /*) ;; *) echo 'Absolute field config path required' >&2; exit 2 ;; esac
    export SUBMIT_CONFIG
    "$py" -B "$repo/tools/boundary/open_d_site.py" prepare-rehearsal --candidate "$candidate" > "$out/rehearsal.partial"
    mv "$out/rehearsal.partial" "$out/rehearsal.json"
    "$py" -B - "$out/site.json" "$out/rehearsal.json" <<'PY'
import json, os, sys
from pathlib import Path
from ai_chem_input.provenance import canonical, sha256
site, result = [json.loads(Path(p).read_bytes()) for p in sys.argv[1:]]
draft = Path(result['draft'])
raw = draft.read_bytes()
intent = json.loads(raw)
site_digest = sha256(canonical(site))
if (intent['site_plan_sha256'] != site_digest or site['installer_authorization'] != 'PENDING' or result['dispatch_allowed'] is not False or
        result['scientific_gate'] != 'PENDING' or result['fence_state'] != 'UNARMED' or
        sha256(raw) != result['draft_sha256'] or intent['token'] != result['token'] or
        os.path.lexists(intent['fence'])):
    sys.exit('STOP: draft, trust or fence state changed')
print('Rehearsal draft:', draft)
print('Absent fence:', intent['fence'])
print('Installer authority PENDING; scientific dispatch PENDING.')
PY
fi
check_candidate
