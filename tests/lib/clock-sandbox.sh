#!/usr/bin/env bash
# Bootstrap for suites that do not allocate through temp.sh.
if [ "${LCARS_CLOCK_SUITE_ACTIVE:-}" != 1 ]; then
  exec python3 "$(dirname "${BASH_SOURCE[0]}")/clock_harness.py" bash "$0" "$@"
fi
