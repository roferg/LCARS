#!/usr/bin/env bash
# The real ECH and generated safeguards must pass before a launch can count.
set -uo pipefail
bash --version | head -1
exec python3 tests/lib/watch-progress.test.py WatchProgress.test_shell_compatibility_rig_checks_hidden_bash4_and_real_ech
