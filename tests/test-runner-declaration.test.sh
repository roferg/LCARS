#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/clock-sandbox.sh" || exit 1
set -euo pipefail
PYTHONDONTWRITEBYTECODE=1 python3 tests/lib/test-runner-declaration.py "$@"
