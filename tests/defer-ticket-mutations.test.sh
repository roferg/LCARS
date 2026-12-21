#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/clock-sandbox.sh" || exit 1
set -uo pipefail
python3 tests/lib/defer-ticket-mutations.py "$@"
