#!/usr/bin/env bash
#
# A re-running gate is answerable: the recorded-answer matcher compares the
# gate's questions through a positional, timing-only normaliser, so an answer
# recorded against run N still matches run N+1. Body: lib/recorded-answer.test.py.
set -euo pipefail
exec python3 "$(dirname "${BASH_SOURCE[0]}")/lib/recorded-answer.test.py" "$@"
