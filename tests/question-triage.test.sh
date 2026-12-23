#!/usr/bin/env bash
set -euo pipefail
BODY="$(dirname "${BASH_SOURCE[0]}")/lib/question-triage.test.py"
exec python3 "$BODY" "$@"
