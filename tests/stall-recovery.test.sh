#!/usr/bin/env bash
set -uo pipefail
exec python3 tests/lib/stall-recovery.py "$@"
