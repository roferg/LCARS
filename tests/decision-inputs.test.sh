#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -euo pipefail
test_temp_dir scratch
trap 'test_cleanup "$scratch"' EXIT
export S409_ARTIFACTS="${S409_ARTIFACTS:-$scratch}"
python3 "$(dirname "${BASH_SOURCE[0]}")/lib/decision-inputs.py" "$@"
