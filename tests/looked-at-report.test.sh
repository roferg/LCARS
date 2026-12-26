#!/usr/bin/env bash
# S471 — the report says what was looked at.
# Body + full proof-surface statement: tests/lib/looked-at-report.test.py
set -euo pipefail
exec python3 "$(dirname "${BASH_SOURCE[0]}")/lib/looked-at-report.test.py" "$@"
