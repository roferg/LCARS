#!/usr/bin/env bash
set -euo pipefail
BODY="$(dirname "${BASH_SOURCE[0]}")/lib/ech-scope-gate.test.py"
exec python3 "$BODY" "$@"
