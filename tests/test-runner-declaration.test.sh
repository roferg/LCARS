#!/usr/bin/env bash
set -euo pipefail
PYTHONDONTWRITEBYTECODE=1 python3 tests/lib/test-runner-declaration.py "$@"
