#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/clock-sandbox.sh" || exit 1
set -euo pipefail
mkdir -p .s399/tmp
export TMPDIR=.s399/tmp
export PYTHONDONTWRITEBYTECODE=1
python3 tests/lib/runway-hygiene.py "$@"
if [ "$#" -eq 0 ]; then
  python3 tests/lib/runway-hygiene-mutations.py
fi
