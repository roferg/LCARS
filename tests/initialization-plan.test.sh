#!/usr/bin/env bash
# Add --mutations to build broken variants and prove each control can fail.
set -uo pipefail
python3 tests/lib/initialization-plan.py "$@"
