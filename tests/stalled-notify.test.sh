#!/usr/bin/env bash
set -uo pipefail
exec python3 tests/lib/stalled-notify.test.py "$@"
