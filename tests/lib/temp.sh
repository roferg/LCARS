#!/usr/bin/env bash
# Shared suite allocation and cleanup; source before creating fixtures.
_TEST_TEMP_LIB="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)" || return 1
case "${BASH_SOURCE[1]:-$0}" in
  *.test.sh)
    if [ "${LCARS_CLOCK_SUITE_ACTIVE:-}" != 1 ]; then
      if [ "${BASH_SOURCE[1]:-$0}" != "$0" ]; then
        exec python3 "$_TEST_TEMP_LIB/clock_harness.py" \
          bash -c 'source "$1" "${@:2}"' "$0" "${BASH_SOURCE[1]}" "$@"
      fi
      exec python3 "$_TEST_TEMP_LIB/clock_harness.py" bash "$0" "$@"
    fi
    ;;
esac
_TEST_TEMP_DIRS=()

test_temp_dir() {
  local _test_name="$1" _test_dir
  shift
  if { [ "${TMPDIR+x}" ] && [ ! -d "$TMPDIR" ]; } ||
     ! _test_dir="$(mktemp -d "$@")" || [ -z "$_test_dir" ] || [ ! -d "$_test_dir" ]; then
    printf 'test temp directory creation failed; check TMPDIR (%s)\n' "${TMPDIR:-unset}" >&2
    exit 1
  fi
  _test_dir="$(cd "$_test_dir" && pwd -P)" || exit 1
  _TEST_TEMP_DIRS+=("$_test_dir")
  printf -v "$_test_name" '%s' "$_test_dir"
}

test_temp_file() {
  local _test_name="$1" _test_file
  shift
  if { [ "${TMPDIR+x}" ] && [ ! -d "$TMPDIR" ]; } ||
     ! _test_file="$(mktemp "$@")" || [ -z "$_test_file" ] || [ ! -f "$_test_file" ]; then
    printf 'test temp file creation failed; check TMPDIR (%s)\n' "${TMPDIR:-unset}" >&2
    exit 1
  fi
  _test_file="$(cd "$(dirname "$_test_file")" && pwd -P)/${_test_file##*/}" || exit 1
  printf -v "$_test_name" '%s' "$_test_file"
}

test_cleanup() {
  local _test_target _test_owned _test_known _test_status=0
  for _test_target in "$@"; do
    _test_owned=strict
    for _test_known in ${_TEST_TEMP_DIRS[@]+"${_TEST_TEMP_DIRS[@]}"}; do
      if [ "$_test_target" = "$_test_known" ]; then _test_owned=owned; break; fi
    done
    python3 "$_TEST_TEMP_LIB/temp_guard.py" "$_test_owned" "$_test_target" || _test_status=1
  done
  return "$_test_status"
}
