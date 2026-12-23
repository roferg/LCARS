#!/usr/bin/env bash
#
# tests/research-identity-order.test.sh — F48: the authority check runs the
# worker to completion and THEN rejects it for an identity it knew up front.
#
# (skill source: skills/lcars-run/run.sh cmd_research
#              + skills/lcars-eeh/work-order.sh/work-order.py anonymous())
#
# THE BUG, MEASURED LIVE (2026-12-21): `research` failed at a cost of $1.55 on
# "missing caller identity for recorded assistant context" — a fact available
# before the worker was ever spawned. `cmd_research`'s STEP 1 spawns the
# question-generator worker (billed) and only at STEP 2 shells out to
# `bash "$SELF" gate …`, which is the FIRST point that calls
# `lcars_ech_authorize gate "$MISSION_DIR"` — and that is exactly the check
# that decides whether the caller's identity is missing. By the time it runs,
# the money is already spent.
#
# THE FIX moves that same authorization call to the TOP of `cmd_research`,
# before STEP 1's spawn, so a caller with no identity under a recorded
# assistant context is refused before a single worker runs.
#
# Fast and scoped: one worker stub that only records whether it was ever
# invoked (ARGV_LOG). No real CLI, no tokens, no `tests/run.sh`.
#
# Usage: bash tests/research-identity-order.test.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HERE/.." && pwd)"
SCRIPT="$REPO_ROOT/skills/lcars-run/run.sh"
PY="${LCARS_PYTHON_BIN:-python3}"
test_temp_dir TMPROOT "${TMPDIR:-/tmp}/lcars-research-identity.XXXXXX"
trap "${KEEP_TMP:+:} test_cleanup \"\$TMPROOT\"" EXIT

pass=0; fail=0
check() { # <name> <shell-expr>
  if eval "$2" >/dev/null 2>&1; then
    pass=$((pass+1)); printf '  \033[32mPASS\033[0m %s\n' "$1"
  else
    fail=$((fail+1)); printf '  \033[31mFAIL\033[0m %s\n' "$1"
  fi
}

MID="m-order"

# A worker stub that records every invocation — its mere PRESENCE in the log
# is the bill — and writes an EMPTY questions.txt (0 open questions is a
# legitimate result) so the stage proceeds past STEP 1 to the STEP 2 `gate`
# call, which is where the identity check actually lives today. F48 is about
# whether the worker ran AT ALL before that check, not about whether it
# produced real questions.
make_worker() {
  cat >"$1" <<'EOF'
#!/usr/bin/env bash
printf 'INVOKED %s\n' "$*" >>"$ARGV_LOG"
: >"$LCARS_WORK_OUT/questions.txt"
exit 0
EOF
  chmod +x "$1"
}

# new_repo — a mission at stage align, under ECH governance: autopilot.json
# carries a "workOrder" key (so `anonymous()` sees a recorded assistant
# context) and ONE open delegate that owns m-order (so the EARLIER pickup
# check in `locate_mission` succeeds and execution actually reaches
# `cmd_research` — the F48 bug is about what happens AFTER pickup, not
# instead of it).
new_repo() {
  local repo; repo="$(mktemp -d "$TMPROOT/repo.XXXX")"
  ( cd "$repo" && git init -q -b main && git config user.email t@t \
      && git config user.name t && echo hello > README.md \
      && git add README.md && git commit -qm init \
      && git branch "lcars/$MID" ) >/dev/null 2>&1
  local m="$repo/.git/lcars/missions/$MID"
  mkdir -p "$m"
  printf '{ "testCommand": "true", "contextSource": "none" }\n' >"$repo/.git/lcars/config.json"
  printf '# Mission\n**Type:** feature\n**Goal:** ship it\n' >"$m/prd.md"
  cat >"$m/state.json" <<JSON
{ "id": "$MID", "type": "feature", "title": "t", "stage": "align",
  "branch": "lcars/$MID", "base": "main" }
JSON
  mkdir -p "$repo/.git/lcars/delegates/d1"
  printf 'Own %s.\n' "$MID" >"$repo/.git/lcars/delegates/d1/BRIEF.md"
  : >"$repo/.git/lcars/delegates/d1/OPEN"
  cat >"$repo/.git/lcars/autopilot.json" <<JSON
{ "workOrder": {"schema": "lcars-work-order-v1", "id": "wo1",
                 "merge_policy": "wait", "ceiling_policy": "ask"},
  "delegates": {"d1": {"unit": "$MID"}} }
JSON
  echo "$repo"
}

BIN="$TMPROOT/bin"; mkdir -p "$BIN"
make_worker "$BIN/worker"

run_research() { # repo
  local repo="$1"
  OUT="$( cd "$repo" && env ARGV_LOG="$repo.argv" \
      LCARS_WORKER_BIN="$BIN/worker" LCARS_WORKER_CLI=copilot \
      LCARS_GIT_BIN="$(command -v git)" LCARS_WORKER_HANG_SECS=0 \
      LCARS_WORKER_TRIES=1 \
      bash "$SCRIPT" research --mission "$MID" </dev/null 2>&1 )"
  RC=$?
}

printf '\n-- F48: identity is checked BEFORE a worker is spawned, not after --\n'
R1="$(new_repo)"
run_research "$R1"
check "research refuses (no caller identity under a recorded work order)" \
  "[ $RC -ne 0 ]"
check "…with the exact recorded refusal text" \
  "printf '%s' \"\$OUT\" | grep -qF 'missing caller identity for recorded assistant context'"
check "THE CONTROL: no worker was EVER invoked — nothing was billed" \
  "[ ! -s '$R1.argv' ]"

printf '\n-- standalone LCARS (no autopilot.json at all) is UNCHANGED: not an ECH job --\n'
R2="$(new_repo)"
rm -f "$R2/.git/lcars/autopilot.json"
run_research "$R2"
check "a standalone mission (no ECH work order) still reaches its worker" \
  "[ -s '$R2.argv' ]"

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
