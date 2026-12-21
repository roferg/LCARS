#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/clock-sandbox.sh" || exit 1
# Add --mutations to build broken variants and prove each control can fail.
set -uo pipefail
python3 tests/lib/initialization-plan.py "$@"
