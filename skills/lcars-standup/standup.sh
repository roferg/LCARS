#!/usr/bin/env bash
set -euo pipefail
exec "${LCARS_PYTHON_BIN:-python3}" -B "$(dirname "${BASH_SOURCE[0]}")/standup.py" "$@"
