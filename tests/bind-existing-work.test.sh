#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail
python3 "$(dirname "${BASH_SOURCE[0]}")/lib/bind-existing-work.test.py" "$@"
