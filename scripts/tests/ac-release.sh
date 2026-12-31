#!/usr/bin/env bash
# Git repositories, databases, executables and services below are all synthetic.
set -euo pipefail
scripts=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
AC_RELEASE_TEST_BASH="${BASH:-bash}"
if command -v cygpath >/dev/null 2>&1; then AC_RELEASE_TEST_BASH=$(cygpath -w "$AC_RELEASE_TEST_BASH"); fi
export AC_RELEASE_TEST_BASH
python="${AC_RELEASE_TEST_PYTHON:-python3}"
"$python" "$scripts/tests/test_ac_release.py"
"$python" "$scripts/tests/test_release_approvals.py"
"$python" "$scripts/tests/test_release_shown.py"
"$python" "$scripts/tests/test_release_strand.py"
"$python" "$scripts/tests/test_release_strand_traces.py"
"$python" "$scripts/tests/test_release_sets.py"
"$python" "$scripts/tests/test_release_courses.py"
"$python" "$scripts/tests/test_release_beside.py"
"$python" "$scripts/tests/test_release_gate.py"
"$python" "$scripts/tests/test_release_machine.py"
"$python" "$scripts/tests/test_release_steps.py"
"$python" "$scripts/tests/test_release_rows.py"
"$python" "$scripts/tests/test_release_running.py"
"$python" "$scripts/tests/test_release_boot.py"
"$python" "$scripts/tests/test_ac_release_native.py"
"$python" "$scripts/tests/test_ac_release_import.py"
"$python" "$scripts/tests/test_ac_release_edits.py"
"$python" "$scripts/tests/test_ac_release_config.py"
exec "$python" "$scripts/tests/test_ac_release_judged.py"
