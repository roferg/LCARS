#!/usr/bin/env bash
# The Python suite imports lib/clock_harness.py and its lib/clock_safety.py guard.
exec python3 "$(dirname "${BASH_SOURCE[0]}")/lib/clock-harness.test.py" "$@"
