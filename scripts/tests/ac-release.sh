#!/usr/bin/env bash
# Git repositories, databases, executables and services below are all synthetic.
#   ac-release.sh [scripts | checks | sets]   every file, or one part of them: CI has a job for each
set -euo pipefail
tests=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
AC_RELEASE_TEST_BASH="${BASH:-bash}"
if command -v cygpath >/dev/null 2>&1; then AC_RELEASE_TEST_BASH=$(cygpath -w "$AC_RELEASE_TEST_BASH"); fi
export AC_RELEASE_TEST_BASH
export python="${AC_RELEASE_TEST_PYTHON:-python3}" tests
# One file for each core in CI, whose job may take ten minutes; elsewhere one at a time.
jobs=${AC_RELEASE_TEST_JOBS:-${CI:+$(nproc)}}
# The release scripts themselves, what a release checks, and the judged sets. In each the longest first.
scripts=(
  test_ac_release_judged.py test_ac_release_stopped.py test_ac_release.py test_ac_release_rows.py
  test_ac_release_edits.py test_ac_release_import.py test_ac_release_native.py test_ac_release_config.py
)
checks=(
  test_release_beside.py test_release_simple.py test_release_dungeons.py test_release_hangs.py
  test_release_strand.py test_release_shown.py test_release_strand_traces.py test_release_machine.py
  test_release_boot.py test_release_courses.py test_release_parts.py test_release_rows.py
  test_release_proof.py test_release_gate.py test_release_approvals.py test_release_steps.py
  test_release_maps.py test_release_running.py test_release_tables.py
)
sets=(
  test_release_sets.py
)
case "$#:${1:-}" in
  0:) files=("${sets[@]}" "${checks[@]}" "${scripts[@]}") ;;
  1:scripts) files=("${scripts[@]}") ;;
  1:checks) files=("${checks[@]}") ;;
  1:sets) files=("${sets[@]}") ;;
  *) echo "usage: ac-release.sh [scripts | checks | sets]" >&2; exit 2 ;;
esac
one() {  # what a file says in one piece, whatever runs beside it
  local said code=0
  said=$("$python" "$tests/$1" 2>&1) || code=$?
  printf '== %s: exit %s\n%s\n' "$1" "$code" "$said"
  return "$code"
}
export -f one
printf '%s\n' "${files[@]}" | xargs -P "${jobs:-1}" -I '{}' bash -c 'one {}'
