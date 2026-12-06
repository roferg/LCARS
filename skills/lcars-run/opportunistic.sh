#!/usr/bin/env bash
# A single shared-policy tick, not another supervisor or service.
set -uo pipefail
[ "${LCARS_RECOVERY_CHILD:-0}" != 1 ] || exit 0
SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GIT_DIR="$(git rev-parse --absolute-git-dir 2>/dev/null)" || exit 0
REPO="$(git rev-parse --show-toplevel 2>/dev/null)" || exit 0
[ -d "$GIT_DIR/lcars/missions" ] || exit 0
exec python3 "$SKILL_DIR/mission-health.py" recover \
  --mission-dir "$GIT_DIR/lcars/missions" --repo "$REPO" \
  --run-bin "${LCARS_RUN_SCRIPT:-$SKILL_DIR/run.sh}"
