#!/usr/bin/env bash
set -euo pipefail
mkdir -p .s399/tmp
export TMPDIR=.s399/tmp
export PYTHONDONTWRITEBYTECODE=1
python3 tests/lib/runway-hygiene.py "$@"
if [ "$#" -eq 0 ]; then
  python3 tests/lib/runway-hygiene-mutations.py
fi
