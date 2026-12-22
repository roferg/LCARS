#!/usr/bin/env bash
# S445 F38: init must default scope from the work order's declared chunks,
# and an explicit --scope must still win.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec python3 "$ROOT/tests/lib/front-door-scope.test.py" "$@"
