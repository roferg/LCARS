#!/usr/bin/env bash
# Focused destructive-regression probes; run only in a disposable checkout.
# Exercises lib/temp.sh and lib/temp_guard.py at suite startup / shell EXIT.
set -uo pipefail
exec python3 "$(dirname "${BASH_SOURCE[0]}")/lib/temp-safety.test.py" "$@"
