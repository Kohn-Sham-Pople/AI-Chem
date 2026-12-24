# Step 1-3 target regression record

**Complete.** The operator confirmed exact target true for revision `324cee647bc1f8a45711b1c5ea344ab992ace0a6` on CentOS 6.9, glibc 2.12, Python 3.9.19 and linked SQLite 3.46.1. Both pytest processes used umask 077, the existing phase1_test_deps installation and fresh private temporary directories.

| Process | Compiler library search | Passed | Deselected | Duration |
|---|---|---:|---:|---:|
| Static native entry checks | Private glibc-static directory via LIBRARY_PATH | 2 | 1,526 | 3.30 s |
| Remaining tests | LIBRARY_PATH unset | 1,526 | 2 | 241.81 s |

The two invocations covered **1,528 distinct tests**, with no final errors or failures. Each deselected group ran in the other process. The times are separate pytest durations. The earlier Cloud result of 1,528 passed in 84.68 s is a separate synthetic run and contributes no additional target cases.

## Reproduction only

No repeat is required for closure. This recipe reproduces the partition at the reviewed revision. It is not a transcript of the earlier shell session. Use the existing checkout and original dependency location. If the private test modules are elsewhere, set PHASE1_TEST_DEPS to that existing directory. Do not install libraries or change shared paths.

The two static compiler tests are
- [test_static_release_and_isolated_imports](../../tests/integration/submission/test_mpi_release.py)
- [test_release_uses_separate_static_pilot_entry](../../tests/integration/submission/test_open_d_pilot.py)

The positive selector and its logical complement were checked by collection only against all 1,528 test IDs. Execute both groups from the same unchanged tree. The wrapper checks the target before testing, keeps the static library search inside one subprocess, avoids pytest cache writes and preserves separate logs. The bound on this evidence is the reviewed revision and test set.

```bash
(
  set -eu
  umask 077
  test "$(git rev-parse HEAD)" = 324cee647bc1f8a45711b1c5ea344ab992ace0a6
  test -z "$(git status --porcelain)"
  py="$HOME/apps/python39/bin/python3.9"
  deps=${PHASE1_TEST_DEPS:-$HOME/apps/phase1_test_deps}
  static="$HOME/apps/glibc-static-2.12-1.209.el6/usr/lib64"
  test -x "$py"
  test -d "$deps"
  test -r "$static/libc.a"
  export PYTHONPATH="$PWD/src:$PWD/tests:$HOME/apps/phase1_pyext:$deps"
  unset LIBRARY_PATH PYTEST_ADDOPTS
  "$py" -B - <<'PY'
import os, sqlite3, sys
from pathlib import Path
actual = (sys.version_info[:3], sqlite3.sqlite_version, os.confstr("CS_GNU_LIBC_VERSION"))
ok = actual == ((3, 9, 19), "3.46.1", "glibc 2.12") and "6.9" in Path("/etc/centos-release").read_text()
print("exact_target", ok, actual)
if not ok:
    raise SystemExit(2)
PY
  logs=$(mktemp -d "$HOME/AI-Chem-runtime/evidence/step1-3-d/regression.XXXXXXXX")
  printf 'Private results in %s\n' "$logs"
  git rev-parse HEAD > "$logs/commit"
  pick='test_static_release_and_isolated_imports or test_release_uses_separate_static_pilot_entry'
  run_group() (
    label=$1
    selector=$2
    export TMPDIR="$logs/$label.tmp"
    mkdir -m 700 "$TMPDIR"
    export TEMP="$TMPDIR" TMP="$TMPDIR"
    if test "$label" = static; then
      export LIBRARY_PATH="$static"
    else
      unset LIBRARY_PATH
    fi
    rc=0
    "$py" -B -m pytest -q -p no:cacheprovider tests -k "$selector" > "$logs/$label.log" 2>&1 || rc=$?
    tail -n 5 "$logs/$label.log"
    return "$rc"
  )
  run_group static "$pick"
  run_group remaining "not ($pick)"
  sha256sum "$logs/commit" "$logs/static.log" "$logs/remaining.log"
)
```

For this revision require both exit codes zero and the counts in the table. Check for skipped tests or selection changes before claiming full coverage on a different revision. A private test directory and compiler search setting have no effect on the scientific runtime policy.
