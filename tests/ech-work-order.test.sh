#!/usr/bin/env bash
set -euo pipefail
BODY="$(dirname "${BASH_SOURCE[0]}")/lib/ech-work-order.test.py"
if [ "$#" -eq 0 ]; then
  python3 "$BODY"
  exec python3 "$(dirname "${BASH_SOURCE[0]}")/lib/ech-work-order-mutations.py"
fi
exec python3 "$BODY" "$@"
