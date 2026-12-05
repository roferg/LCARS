#!/usr/bin/env bash
set -euo pipefail
# Browser measurement equipment: lib/standup-browser.cjs
exec python3 "$(dirname "${BASH_SOURCE[0]}")/lib/standup.test.py" "$@"
