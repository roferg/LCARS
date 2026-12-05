#!/usr/bin/env bash
set -euo pipefail
BODY="$(dirname "${BASH_SOURCE[0]}")/lib/lcars-brief.test.py"
if [ "$#" -eq 0 ]; then
  python3 "$BODY"
  exec python3 "$BODY" --mutations
fi
exec python3 "$BODY" "$@"
