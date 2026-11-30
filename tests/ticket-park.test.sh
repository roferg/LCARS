#!/usr/bin/env bash
# Default run includes broken-variant controls; no opt-in mutation flag.
set -euo pipefail
PYTHONDONTWRITEBYTECODE=1 python3 tests/lib/ticket-park.py "$@"
