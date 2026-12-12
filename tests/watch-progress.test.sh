#!/usr/bin/env bash
set -uo pipefail
exec python3 tests/lib/watch-progress.test.py "$@"
