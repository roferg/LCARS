#!/usr/bin/env bash
# Bootstrap for suites that do not allocate through temp.sh.
if [ "${LCARS_CLOCK_SUITE_ACTIVE:-}" != 1 ]; then
  if [ "${BASH_SOURCE[1]:-$0}" != "$0" ]; then
    exec python3 "$(dirname "${BASH_SOURCE[0]}")/clock_harness.py" \
      bash -c 'source "$1" "${@:2}"' "$0" "${BASH_SOURCE[1]}" "$@"
  fi
  exec python3 "$(dirname "${BASH_SOURCE[0]}")/clock_harness.py" bash "$0" "$@"
fi
