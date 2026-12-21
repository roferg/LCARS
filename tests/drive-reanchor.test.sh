#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/clock-sandbox.sh" || exit 1
# S348: real drive boundary with local git and fake workers.
# Fixture and comparison worktree writes stay under tests/drives/s349/.
set -uo pipefail
exec python3 tests/lib/drive-reanchor.py "$@"
