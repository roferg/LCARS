#!/usr/bin/env bash
set -uo pipefail
python3 tests/lib/defer-ticket-mutations.py "$@"
