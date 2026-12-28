#!/usr/bin/env bash
# S476 — the orchestrator's own eyes count.
# Body + full proof-surface statement: tests/lib/orchestrator-observation.test.py
set -euo pipefail
exec python3 "$(dirname "${BASH_SOURCE[0]}")/lib/orchestrator-observation.test.py" "$@"
