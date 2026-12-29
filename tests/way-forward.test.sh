#!/usr/bin/env bash
# S469 — a stuck mission has a way forward, and the verbs tell the truth.
# Body + full proof-surface statement: tests/lib/way-forward.test.py
set -euo pipefail
exec python3 "$(dirname "${BASH_SOURCE[0]}")/lib/way-forward.test.py" "$@"
