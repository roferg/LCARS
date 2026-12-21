#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/clock-sandbox.sh" || exit 1
set -uo pipefail
exec python3 tests/lib/stall-recovery.py "$@"
