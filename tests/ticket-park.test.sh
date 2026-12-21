#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/clock-sandbox.sh" || exit 1
# Default run includes broken-variant controls; no opt-in mutation flag.
set -euo pipefail
PYTHONDONTWRITEBYTECODE=1 python3 tests/lib/ticket-park.py "$@"
