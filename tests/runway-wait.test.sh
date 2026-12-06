#!/usr/bin/env bash
set -euo pipefail
exec python3 -B tests/lib/runway-wait.py "$@"
