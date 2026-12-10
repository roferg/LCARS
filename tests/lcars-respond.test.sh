#!/usr/bin/env bash
#
# Tests for `lcars respond` — the async human gate (skill source:
# skills/lcars-respond/respond.sh).
#
# When a stage escalates (Research >20, Validate scope change, Plan Review's
# 3-round limit, Implement's 5-attempt cap) it parks the Mission behind an
# awaiting-human gate: awaitingHuman=true in state.json, the question(s) in
# pending.json, and the lcars:awaiting-human label on the issue. `lcars respond`
# is how the captain answers that gate, walk-away style — it surfaces the
# pending question, records the answer next to it, and clears the gate so a
# plain `lcars run <id>` resumes the SAME stage and consumes the answer.
#
# The mechanical half lives in respond.sh, split into three subcommands:
#   list                       — every awaiting-human mission + its questions
#   show   --mission <id>      — that mission's pending question(s)
#   answer --mission <id> --answer "<text>"
#                              — persist the answer, clear the gate, drop label
#
# Behaviours under test (from the build order), in order:
#   1. `lcars respond` (no id) lists all awaiting-human missions + questions
#   2. `lcars respond <id>` displays that mission's pending question(s)
#   3. captures + persists the human's answer next to the question
#   4. clears awaitingHuman in state.json (stage UNCHANGED)
#   5. removes lcars:awaiting-human via gh, tolerant when it isn't applied
#   7. after respond, `lcars run <id>` consumes the answer and does not re-ask
#
# (Behaviour 6 — the in-flight stage label on escalation — is owned by run.sh
# and lives in tests/lcars-run.test.sh.)
#
# Dependencies are taken via env so we can stub them:
#   LCARS_GH_BIN   - the `gh` binary (default: gh)
#   LCARS_NOW      - ISO stamp for the answer (default: now, UTC)
#
# Usage: bash tests/lcars-respond.test.sh

source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

# S180 — respond.sh now HANDS BACK TO THE DRIVER when it clears a gate (the
# captain had to type a second command for every answer he gave). This suite
# exercises respond.sh itself, not the pipeline, so it opts out: without this
# every `answer` here would launch a real `run.sh drive` in a fixture repo,
# mutating the state the assertions below read and — with a worker binary on the
# box — spending real money. The resume itself is covered, with a stubbed driver,
# in tests/settled-decisions.test.sh.
export LCARS_RESPOND_RESUME=0

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT="${LCARS_RESPOND_SCRIPT:-$REPO_ROOT/skills/lcars-respond/respond.sh}"
RUN_SCRIPT="${LCARS_RUN_SCRIPT:-$REPO_ROOT/skills/lcars-run/run.sh}"

pass=0
fail=0
test_temp_dir TMPROOT
trap 'test_cleanup "$TMPROOT"' EXIT

ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

MID="lcars-20260530-001"
state_of() { echo "$1/.git/lcars/missions/$MID/state.json"; }
pending_of() { echo "$1/.git/lcars/missions/$MID/pending.json"; }
answers_of() { echo "$1/.git/lcars/missions/$MID/answers.json"; }

# A fake `gh` that records every call to $GH_LOG and otherwise succeeds.
make_gh_stub() {
  cat >"$1" <<'EOF'
#!/usr/bin/env bash
echo "gh $*" >>"$GH_LOG"
exit 0
EOF
  chmod +x "$1"
}

# A fake `gh` that records calls but FAILS any issue edit — stands in for
# removing a label that isn't applied / a flaky gh. `lcars respond` must still
# succeed locally (tolerant).
make_gh_stub_failing() {
  cat >"$1" <<'EOF'
#!/usr/bin/env bash
echo "gh $*" >>"$GH_LOG"
case "$*" in
  *"issue edit"*) exit 1 ;;
esac
exit 0
EOF
  chmod +x "$1"
}

# Build an isolated git repo with a Mission paused behind the awaiting-human
# gate at the Validate stage: state.json carries awaitingHuman/pendingQuestion,
# pending.json holds two scope questions, issue #42.
new_repo_with_paused_mission() {
  local repo; repo="$(mktemp -d "$TMPROOT/repo.XXXX")"
  ( cd "$repo" && git init -q && git config user.email t@t && git config user.name t )
  local m="$repo/.git/lcars/missions/$MID"
  mkdir -p "$m"
  cat >"$m/state.json" <<'EOF'
{
  "id": "lcars-20260530-001",
  "type": "feature",
  "title": "Add gamification",
  "stage": "validate",
  "created": "2026-05-30T10:00:00Z",
  "model": "claude-sonnet",
  "githubIssue": 42,
  "awaitingHuman": true,
  "pendingQuestion": "Global or per-course leaderboard?"
}
EOF
  cat >"$m/pending.json" <<'EOF'
{
  "stage": "validate",
  "questions": [
    "Global or per-course leaderboard?",
    "Should XP decay when a learner is inactive?"
  ]
}
EOF
  echo "$repo"
}

# Add a SECOND, non-paused mission to a repo so `respond list` has to filter.
add_quiet_mission() { # repo
  local m="$1/.git/lcars/missions/lcars-20260530-002"
  mkdir -p "$m"
  cat >"$m/state.json" <<'EOF'
{
  "id": "lcars-20260530-002",
  "type": "bug",
  "title": "Fix the /about route",
  "stage": "plan",
  "created": "2026-05-30T11:00:00Z",
  "model": "claude-sonnet",
  "githubIssue": 43
}
EOF
}

# The Validator's synthesis, needed to drive the resume (validate-advance).
write_plan() { # file
  cat >"$1" <<'EOF'
# Validated Plan: Add gamification

## Synthesis
Per-course leaderboards, XP that does not decay — per the captain's answer.

## Decisions
- One leaderboard table keyed by course.

## Rationale
A per-course key matches the captain's scope answer and avoids a global-board
schema we would have to migrate away from later.
EOF
}

# ==========================================================================
echo "lcars respond"

[ -f "$SCRIPT" ] || { echo "script under test not found at $SCRIPT"; exit 1; }

# --- Behaviour 1: `respond` (no id) lists awaiting-human missions + questions
repo1="$(new_repo_with_paused_mission)"; make_gh_stub "$repo1/gh"
add_quiet_mission "$repo1"
export GH_LOG="$repo1/gh.log"; : >"$GH_LOG"
rc1=0
( cd "$repo1" && LCARS_GH_BIN="$repo1/gh" bash "$SCRIPT" list >out.txt 2>&1 ) || rc1=$?
check "1. respond list exits 0" "[ '$rc1' -eq 0 ]"
check "1. names the awaiting-human mission" \
  "grep -q '$MID' '$repo1/out.txt'"
check "1. surfaces the mission's pending question" \
  "grep -q 'per-course leaderboard' '$repo1/out.txt'"
check "1. surfaces every pending question, not just the first" \
  "grep -q 'XP decay' '$repo1/out.txt'"
check "1. omits the mission that is not awaiting a human" \
  "! grep -q 'lcars-20260530-002' '$repo1/out.txt'"

# empty state: no mission is awaiting a human → say so, exit 0
repo1b="$(mktemp -d "$TMPROOT/repo.XXXX")"
( cd "$repo1b" && git init -q && git config user.email t@t && git config user.name t )
add_quiet_mission "$repo1b"
rc1b=0
( cd "$repo1b" && bash "$SCRIPT" list >out.txt 2>&1 ) || rc1b=$?
check "1. empty state exits 0" "[ '$rc1b' -eq 0 ]"
check "1. empty state says nothing is awaiting" \
  "grep -qi 'no.*awaiting\\|nothing.*awaiting\\|no missions' '$repo1b/out.txt'"

# --- Behaviour 1 (in-flight stage): list shows the TRUE stage, not the pointer
# A Mission paused at the Research >20 gate keeps state.json.stage="align" (the
# resume pointer), but pending.json records stage="research" — the Stage the
# card is actually stuck in, matching the board label. `respond list` must show
# "research" so the CLI view agrees with the Kanban column.
repo1c="$(mktemp -d "$TMPROOT/repo.XXXX")"
( cd "$repo1c" && git init -q && git config user.email t@t && git config user.name t )
mR="$repo1c/.git/lcars/missions/lcars-20260530-009"; mkdir -p "$mR"
cat >"$mR/state.json" <<'EOF'
{
  "id": "lcars-20260530-009",
  "type": "feature",
  "title": "Gamification overhaul",
  "stage": "align",
  "created": "2026-05-30T10:00:00Z",
  "model": "claude-sonnet",
  "githubIssue": 9,
  "awaitingHuman": true,
  "pendingQuestion": "Research needs 21 questions — override or return-to-align?"
}
EOF
cat >"$mR/pending.json" <<'EOF'
{
  "stage": "research",
  "questions": [
    "Research needs 21 questions — override or return-to-align?"
  ]
}
EOF
rc1c=0
( cd "$repo1c" && bash "$SCRIPT" list >out.txt 2>&1 ) || rc1c=$?
check "1. research-gate list exits 0" "[ '$rc1c' -eq 0 ]"
check "1. list shows the in-flight stage (research) from pending.json" \
  "grep -qi 'stage: *research' '$repo1c/out.txt'"
check "1. list does not show the stale resume-pointer stage (align)" \
  "! grep -qi 'stage: *align' '$repo1c/out.txt'"

# --- Behaviour 2: `respond <id>` displays the pending question(s) -----------
repo2="$(new_repo_with_paused_mission)"; make_gh_stub "$repo2/gh"
export GH_LOG="$repo2/gh.log"; : >"$GH_LOG"
rc2=0
( cd "$repo2" && LCARS_GH_BIN="$repo2/gh" bash "$SCRIPT" show --mission "$MID" >out.txt 2>&1 ) || rc2=$?
check "2. respond show exits 0" "[ '$rc2' -eq 0 ]"
check "2. shows the first pending question" \
  "grep -q 'per-course leaderboard' '$repo2/out.txt'"
check "2. shows the second pending question" \
  "grep -q 'XP decay' '$repo2/out.txt'"

# --- Behaviours 3/4/5: answer persists, clears the gate, drops the label ----
repo3="$(new_repo_with_paused_mission)"; make_gh_stub "$repo3/gh"
export GH_LOG="$repo3/gh.log"; : >"$GH_LOG"
ANS="Per-course for now; XP does not decay."
rc3=0
( cd "$repo3" && LCARS_GH_BIN="$repo3/gh" LCARS_NOW="2026-06-02T12:00:00Z" \
    bash "$SCRIPT" answer --mission "$MID" --answer "$ANS" >out.txt 2>&1 ) || rc3=$?
s3="$(state_of "$repo3")"; a3="$(answers_of "$repo3")"
check "3. answer exits 0" "[ '$rc3' -eq 0 ]"
# 3. captures + persists the answer next to the question
check "3. writes answers.json"                 "[ -f '$a3' ]"
check "3. answers.json carries the captain's answer" \
  "grep -q 'Per-course for now' '$a3'"
check "3. answers.json keeps the question next to the answer" \
  "grep -q 'per-course leaderboard' '$a3'"
# 4. clears awaitingHuman, stage UNCHANGED
check "4. clears awaitingHuman in state.json" \
  "! grep -q '\"awaitingHuman\": *true' '$s3'"
check "4. clears pendingQuestion so the board stops flagging it" \
  "! grep -q '\"pendingQuestion\"' '$s3'"
check "4. leaves the stage UNCHANGED (still validate)" \
  "grep -q '\"stage\": *\"validate\"' '$s3'"
# 5. removes lcars:awaiting-human via gh
check "5. removes the lcars:awaiting-human label via gh" \
  "grep -q 'remove-label lcars:awaiting-human' '$repo3/gh.log'"
# S180: the hint must be a command that RUNS. `lcars` is not on PATH (install.sh
# links skills, and only the viewscreen gets a launcher), so the old
# `lcars run <id>` text was "command not found" to a captain who pasted it.
check "5. tells the captain the RUNNABLE command that resumes the stage" \
  "grep -q 'run.sh drive --mission' '$repo3/out.txt' && grep -qi 'validate' '$repo3/out.txt'"
check "5. …and never the form the CLI rejects" \
  "! grep -q 'lcars run ' '$repo3/out.txt'"

# 5 (tolerant): a gh that fails the edit must NOT fail respond or leave the gate
repo5="$(new_repo_with_paused_mission)"; make_gh_stub_failing "$repo5/gh"
export GH_LOG="$repo5/gh.log"; : >"$GH_LOG"
rc5=0
( cd "$repo5" && LCARS_GH_BIN="$repo5/gh" bash "$SCRIPT" answer \
    --mission "$MID" --answer "Per-course." >out.txt 2>&1 ) || rc5=$?
check "5. tolerant: respond still exits 0 when gh edit fails" "[ '$rc5' -eq 0 ]"
check "5. tolerant: the gate is still cleared locally" \
  "! grep -q '\"awaitingHuman\": *true' '$(state_of "$repo5")'"
check "5. tolerant: still wrote answers.json" "[ -f '$(answers_of "$repo5")' ]"
check "5. tolerant: did attempt the remove-label" \
  "grep -q 'remove-label lcars:awaiting-human' '$repo5/gh.log'"

# --- Behaviour 7: after respond, `lcars run` consumes the answer (no re-ask) -
# The resume is validate-advance (run.sh): it writes the plan and advances. It
# must consume the gate artifacts — pending.json AND the answer — so the stage
# does not re-ask, and clear awaitingHuman as it advances to Plan.
repo7="$(new_repo_with_paused_mission)"; make_gh_stub "$repo7/gh"
export GH_LOG="$repo7/gh.log"; : >"$GH_LOG"
( cd "$repo7" && LCARS_GH_BIN="$repo7/gh" bash "$SCRIPT" answer \
    --mission "$MID" --answer "Per-course." >outA.txt 2>&1 )
check "7. answer left answers.json for the resuming stage" \
  "[ -f '$(answers_of "$repo7")' ]"
write_plan "$repo7/plan.md"
: >"$repo7/gh.log"
rc7=0
( cd "$repo7" && LCARS_GH_BIN="$repo7/gh" bash "$RUN_SCRIPT" validate-advance \
    --mission "$MID" --plan "$repo7/plan.md" >out7.txt 2>&1 ) || rc7=$?
check "7. lcars run resumes (validate-advance exits 0)" "[ '$rc7' -eq 0 ]"
check "7. resume advanced to plan"  "grep -q '\"stage\": *\"plan\"' '$(state_of "$repo7")'"
check "7. resume consumed pending.json" "[ ! -f '$(pending_of "$repo7")' ]"
check "7. resume consumed answers.json (no re-ask)" "[ ! -f '$(answers_of "$repo7")' ]"

# --- Guards -----------------------------------------------------------------
# answering an unknown mission is rejected
repoG="$(new_repo_with_paused_mission)"; make_gh_stub "$repoG/gh"
export GH_LOG="$repoG/gh.log"; : >"$GH_LOG"
rcG=0
( cd "$repoG" && LCARS_GH_BIN="$repoG/gh" bash "$SCRIPT" answer \
    --mission "no-such" --answer "x" >out.txt 2>&1 ) || rcG=$?
check "guard. rejects an unknown mission id" "[ '$rcG' -ne 0 ]"

# answering a mission that is NOT awaiting a human is rejected (nothing to answer)
repoGq="$(new_repo_with_paused_mission)"; make_gh_stub "$repoGq/gh"
add_quiet_mission "$repoGq"
export GH_LOG="$repoGq/gh.log"; : >"$GH_LOG"
rcGq=0
( cd "$repoGq" && LCARS_GH_BIN="$repoGq/gh" bash "$SCRIPT" answer \
    --mission "lcars-20260530-002" --answer "x" >out.txt 2>&1 ) || rcGq=$?
check "guard. refuses a mission that is not awaiting a human" "[ '$rcGq' -ne 0 ]"

# an empty answer is rejected — an answer must say something
repoGe="$(new_repo_with_paused_mission)"; make_gh_stub "$repoGe/gh"
export GH_LOG="$repoGe/gh.log"; : >"$GH_LOG"
rcGe=0
( cd "$repoGe" && LCARS_GH_BIN="$repoGe/gh" bash "$SCRIPT" answer \
    --mission "$MID" --answer "" >out.txt 2>&1 ) || rcGe=$?
check "guard. rejects an empty answer" "[ '$rcGe' -ne 0 ]"
check "guard. leaves the gate intact on an empty answer" \
  "grep -q '\"awaitingHuman\": *true' '$(state_of "$repoGe")'"

# --- Behaviour 8: accepting a re-verify gate folds children to Done (BUG-E) --
# Model A: when the captain accepts the consolidated re-verify gate raised by
# `lcars resolve-logs` on a PARENT, respond must fold the parent's verified child
# bug Missions to Done WITHOUT a per-bug PR — by invoking `resolve-logs complete
# --parent <id>` after clearing the gate. We point respond at the REAL
# resolve-logs script via $LCARS_RESOLVE_LOGS_SCRIPT and build a parent parked at
# the consolidated gate with two children at Verify.
RESOLVE_LOGS_SCRIPT="${LCARS_RESOLVE_LOGS_SCRIPT:-$REPO_ROOT/skills/lcars-resolve-logs/resolve-logs.sh}"

new_repo_with_reverify_gate() { # -> repo path; parent MID with 2 verified kids
  local repo; repo="$(mktemp -d "$TMPROOT/repo.XXXX")"
  ( cd "$repo" && git init -q && git config user.email t@t && git config user.name t )
  local m="$repo/.git/lcars/missions/$MID"; mkdir -p "$m"
  cat >"$m/state.json" <<'EOF'
{
  "id": "lcars-20260530-001",
  "type": "feature",
  "title": "Add gamification",
  "stage": "verify",
  "created": "2026-05-30T10:00:00Z",
  "model": "claude-sonnet",
  "githubIssue": 42,
  "branch": "lcars/lcars-20260530-001",
  "base": "main",
  "awaitingHuman": true,
  "pendingQuestion": "2 logged bugs resolved and waiting on their Verify gates — ready for you to re-verify."
}
EOF
  cat >"$m/pending.json" <<'EOF'
{
  "stage": "verify",
  "questions": [
    "2 logged bugs resolved and waiting on their Verify gates — ready for you to re-verify."
  ]
}
EOF
  local seq d
  for seq in 002 003; do
    d="$repo/.git/lcars/missions/lcars-20260530-$seq"; mkdir -p "$d"
    cat >"$d/state.json" <<EOF
{
  "id": "lcars-20260530-$seq",
  "type": "bug",
  "title": "Logged bug $seq",
  "stage": "verify",
  "githubIssue": $((50 + 10#$seq)),
  "parentMission": "$MID",
  "parentIssue": 42,
  "branch": "lcars/lcars-20260530-001",
  "base": "main"
}
EOF
  done
  echo "$repo"
}

repo8="$(new_repo_with_reverify_gate)"; make_gh_stub "$repo8/gh"
export GH_LOG="$repo8/gh.log"; : >"$GH_LOG"
rc8=0
(
  cd "$repo8"
  LCARS_GH_BIN="$repo8/gh" LCARS_GIT_BIN="$(command -v git)" \
  LCARS_RESOLVE_LOGS_SCRIPT="$RESOLVE_LOGS_SCRIPT" \
    bash "$SCRIPT" answer --mission "$MID" --answer "Looks good, ship it." >out8.txt 2>&1
) || rc8=$?
check "8. accepting the re-verify gate exits 0" "[ '$rc8' -eq 0 ]"
check "8. the parent's gate is cleared (awaitingHuman gone)" \
  "! grep -q '\"awaitingHuman\": *true' '$repo8/.git/lcars/missions/$MID/state.json'"
check "8. child 002 is folded to Done" \
  "grep -q '\"stage\": *\"done\"' '$repo8/.git/lcars/missions/lcars-20260530-002/state.json'"
check "8. child 003 is folded to Done" \
  "grep -q '\"stage\": *\"done\"' '$repo8/.git/lcars/missions/lcars-20260530-003/state.json'"
check "8. children are relabelled lcars:done" \
  "[ \"\$(grep -c 'add-label.*lcars:done' '$repo8/gh.log')\" -ge 2 ]"
check "8. NO per-bug PR is opened for any child" \
  "! grep -q 'pr create' '$repo8/gh.log'"
check "8. children's commits target the PARENT branch (folded onto parent)" \
  "grep -q '\"branch\": *\"lcars/lcars-20260530-001\"' '$repo8/.git/lcars/missions/lcars-20260530-002/state.json'"
check "8. no child is left orphaned at Verify after acceptance" \
  "! grep -q '\"stage\": *\"verify\"' '$repo8/.git/lcars/missions/lcars-20260530-002/state.json' && ! grep -q '\"stage\": *\"verify\"' '$repo8/.git/lcars/missions/lcars-20260530-003/state.json'"

# --- Behaviour 8a2 (S204): NUMBER ONE'S accept folds exactly as the captain's --
# The first officer accepts a re-verify gate through this same verb, attributed.
# Nothing about the fold may be keyed on WHO answered: the children fold, the
# attribution lands on the ledger, and `kind: reverify` on the gate (which is
# what routed Number One here in the first place) changes nothing on this side.
repo8a2="$(new_repo_with_reverify_gate)"; make_gh_stub "$repo8a2/gh"
export GH_LOG="$repo8a2/gh.log"; : >"$GH_LOG"
# The gate as resolve-logs now writes it, marker and all.
cat >"$repo8a2/.git/lcars/missions/$MID/pending.json" <<'EOF'
{
  "stage": "verify",
  "kind": "reverify",
  "questions": [
    "2 logged bugs resolved on this branch — ready for your single re-verify."
  ]
}
EOF
rc8a2=0
(
  cd "$repo8a2"
  LCARS_GH_BIN="$repo8a2/gh" LCARS_GIT_BIN="$(command -v git)"   LCARS_ANSWERED_BY=number-one   LCARS_RESOLVE_LOGS_SCRIPT="$RESOLVE_LOGS_SCRIPT"     bash "$SCRIPT" answer --mission "$MID"       --answer "Accepted. I re-checked each logged fix and every one holds." >out8a2.txt 2>&1
) || rc8a2=$?
check "8a2. an attributed accept exits 0" "[ '$rc8a2' -eq 0 ]"
check "8a2. both children fold to Done"   "grep -q '\"stage\": *\"done\"' '$repo8a2/.git/lcars/missions/lcars-20260530-002/state.json' && grep -q '\"stage\": *\"done\"' '$repo8a2/.git/lcars/missions/lcars-20260530-003/state.json'"
check "8a2. the ledger records WHO accepted"   "python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d[\"answers\"][-1][\"answeredBy\"]==\"number-one\", d' '$repo8a2/.git/lcars/missions/$MID/answers.json'"
check "8a2. still NO per-bug PR is opened" "! grep -q 'pr create' '$repo8a2/gh.log'"
# THE GATE IS THE STATE OVERLAY, NOT THE FILE. `respond.sh` clears
# `awaitingHuman` / `pendingQuestion` and the label; `pending.json` is left on
# disk by every accept path in LCARS (the bulk fold does not remove it either),
# and every reader gates on the overlay. So this asserts what the product
# actually guarantees rather than a file lifetime nothing owns.
check "8a2. the awaiting-human overlay is cleared" \
  "! grep -q '\"awaitingHuman\": *true' '$repo8a2/.git/lcars/missions/$MID/state.json'"

# --- Behaviour 8b: a plain escalation answer does NOT fold anything ----------
# Answering an ordinary escalation (a Mission with no verified linked children)
# must be unaffected by the completion hook — it stays a clean no-op.
repo8b="$(new_repo_with_paused_mission)"; make_gh_stub "$repo8b/gh"
export GH_LOG="$repo8b/gh.log"; : >"$GH_LOG"
rc8b=0
(
  cd "$repo8b"
  LCARS_GH_BIN="$repo8b/gh" LCARS_GIT_BIN="$(command -v git)" \
  LCARS_RESOLVE_LOGS_SCRIPT="$RESOLVE_LOGS_SCRIPT" \
    bash "$SCRIPT" answer --mission "$MID" --answer "Per-course." >out8b.txt 2>&1
) || rc8b=$?
check "8b. a plain escalation answer still exits 0 with the hook present" "[ '$rc8b' -eq 0 ]"
check "8b. no PR is opened on a plain escalation answer" \
  "! grep -q 'pr create' '$repo8b/gh.log'"
check "8b. …and it claims NO fold (nothing was folded — say nothing)" \
  "! grep -qi 'folded' '$repo8b/out8b.txt'"

# --- Behaviour 8c (S165): the fold's best-effort ⚠ notes REACH the captain ----
# `lcars respond` is the PRIMARY fold surface — the consolidated re-verify gate's
# own text tells the captain to accept it with `lcars answer respond --mission
# <parent> --answer …`, and `lcars answer` + the viewscreen's respond endpoint
# both route here. The S165 close is strictly best-effort: when the forge refuses
# `issue-close` the fold still succeeds and resolve-logs prints
#   ⚠ folded <bid> but could not close its issue #<n> — close it by hand.
# respond ran that fold with BOTH streams sent to /dev/null, so the captain was
# told nothing at all: two children went Done, two issues stayed OPEN on the
# forge, and not one word surfaced. approve.sh got exactly this fix; this is the
# same cure on the surface the gate actually points at.
#
# host-adapter stub (same shape as tests/lcars-resolve-logs.test.sh): records
# every op; $HOST_RC forces a forge failure.
make_host_stub() {
  cat >"$1" <<'EOF'
#!/usr/bin/env bash
echo "host $*" >>"$HOST_LOG"
exit "${HOST_RC:-0}"
EOF
  chmod +x "$1"
}

repo8c="$(new_repo_with_reverify_gate)"
make_gh_stub "$repo8c/gh"; make_host_stub "$repo8c/host"
export GH_LOG="$repo8c/gh.log"; : >"$GH_LOG"
export HOST_LOG="$repo8c/host.log"; : >"$HOST_LOG"
rc8c=0
(
  cd "$repo8c"
  LCARS_GH_BIN="$repo8c/gh" LCARS_GIT_BIN="$(command -v git)" \
  LCARS_RESOLVE_LOGS_SCRIPT="$RESOLVE_LOGS_SCRIPT" \
  LCARS_HOST_ADAPTER="$repo8c/host" HOST_RC=1 LCARS_NOTIFY_NO_DESKTOP=1 \
    bash "$SCRIPT" answer --mission "$MID" --answer "Looks good, ship it." >out8c.txt 2>&1
) || rc8c=$?
check "8c. a failed child close is non-fatal — respond still exits 0" \
  "[ '$rc8c' -eq 0 ]"
check "8c. both children are still folded to Done despite the failed closes" \
  "grep -q '\"stage\": *\"done\"' '$repo8c/.git/lcars/missions/lcars-20260530-002/state.json' && grep -q '\"stage\": *\"done\"' '$repo8c/.git/lcars/missions/lcars-20260530-003/state.json'"
check "8c. the close WAS attempted through the host adapter" \
  "grep -q 'host issue-close 52' '$repo8c/host.log'"
check "8c. the captain is TOLD child 002's issue #52 is still open" \
  "grep -q 'could not close its issue #52' '$repo8c/out8c.txt'"
check "8c. …and about child 003's issue #53 too (every failure, not just one)" \
  "grep -q 'could not close its issue #53' '$repo8c/out8c.txt'"
check "8c. the note tells them what to do about it" \
  "grep -q 'close it by hand' '$repo8c/out8c.txt'"

# --- Behaviour 8d (S165): the SUCCESS readout is honest too ------------------
# With the closes landing there must be NO warning — and the readout must say a
# fold happened, naming how many bugs rode the parent's PR to Done. Silence on
# success is the other half of the same defect: the captain was told nothing
# either way.
repo8d="$(new_repo_with_reverify_gate)"
make_gh_stub "$repo8d/gh"; make_host_stub "$repo8d/host"
export GH_LOG="$repo8d/gh.log"; : >"$GH_LOG"
export HOST_LOG="$repo8d/host.log"; : >"$HOST_LOG"
rc8d=0
(
  cd "$repo8d"
  LCARS_GH_BIN="$repo8d/gh" LCARS_GIT_BIN="$(command -v git)" \
  LCARS_RESOLVE_LOGS_SCRIPT="$RESOLVE_LOGS_SCRIPT" \
  LCARS_HOST_ADAPTER="$repo8d/host" HOST_RC=0 LCARS_NOTIFY_NO_DESKTOP=1 \
    bash "$SCRIPT" answer --mission "$MID" --answer "Looks good, ship it." >out8d.txt 2>&1
) || rc8d=$?
check "8d. accepting with the closes landing exits 0" "[ '$rc8d' -eq 0 ]"
check "8d. both children's issues are closed" \
  "grep -q 'host issue-close 52' '$repo8d/host.log' && grep -q 'host issue-close 53' '$repo8d/host.log'"
check "8d. NO close warning is shown when nothing failed" \
  "! grep -qi 'could not close' '$repo8d/out8d.txt'"
check "8d. the readout tells the captain the logged bugs were folded" \
  "grep -qi 'folded 2 logged bugs' '$repo8d/out8d.txt'"
check "8d. the ordinary respond readout is still intact" \
  "grep -q 'RESPOND: answered $MID' '$repo8d/out8d.txt'"

# --- Behaviour 8e/8f/8g (S165 fix round 2): a REFUSED fold is not silent -----
#
# The loudest case was the silent one. When a child's fix is NOT on the parent
# branch, fold_one_child REFUSES it (the 2026-07-28 premise check) and
# cmd_complete prints a refusal on stderr and exits 1 BEFORE its `Folded N …`
# line. Round 1 filtered the fold's output for the `⚠` glyph and a `^Folded`
# line — the bulk refusal carries NEITHER, so accepting a batch where one bug's
# fix had vanished produced a respond readout with ZERO bytes on stderr and not
# a word about the refusal or about the siblings that DID fold. Meanwhile
# `lcars approve` says both. Two doors into the same fold disagreeing about the
# loudest case is the green-board/no-code class.
#
# A REAL git repo here (not the empty init the other fixtures use): the premise
# check resolves the parent branch ref and reads its commit subjects, so a
# branchless fixture passes the check vacuously and proves nothing.
new_repo_with_partial_batch() { # <partial|allbad> -> repo path
  local mode="$1" repo seq d
  repo="$(mktemp -d "$TMPROOT/repoPB.XXXX")"
  (
    cd "$repo" && git init -q && git config user.email t@t && git config user.name t \
      && git commit -q --allow-empty -m init \
      && git checkout -q -b "lcars/$MID" \
      && git commit -q --allow-empty -m "lcars($MID) t-001: parent work"
    if [ "$mode" = partial ]; then
      git commit -q --allow-empty -m "lcars(lcars-20260530-002) t-001: bug 002 fix"
      git commit -q --allow-empty -m "lcars(lcars-20260530-003) t-001: bug 003 fix"
    fi
    # NEVER a commit for 004 — its fix is not on the parent branch. That is the case.
  )
  local m="$repo/.git/lcars/missions/$MID"; mkdir -p "$m"
  cat >"$m/state.json" <<EOF
{
  "id": "$MID",
  "type": "feature",
  "title": "Add gamification",
  "stage": "verify",
  "githubIssue": 42,
  "branch": "lcars/$MID",
  "base": "main",
  "awaitingHuman": true,
  "pendingQuestion": "Logged bugs resolved and waiting on their Verify gates — ready for you to re-verify."
}
EOF
  printf '{ "stage": "verify", "questions": ["re-verify"] }\n' >"$m/pending.json"
  local seqs="004"
  [ "$mode" = partial ] && seqs="002 003 004"
  for seq in $seqs; do
    d="$repo/.git/lcars/missions/lcars-20260530-$seq"
    mkdir -p "$d/tickets/t-001"
    # a RECORDED commit — without it child_recorded_a_commit is false and the
    # premise check never runs, so the refusal never happens.
    echo "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" >"$d/tickets/t-001/.commit-sha"
    cat >"$d/state.json" <<EOF
{
  "id": "lcars-20260530-$seq",
  "type": "bug",
  "title": "Logged bug $seq",
  "stage": "verify",
  "githubIssue": $((50 + 10#$seq)),
  "parentMission": "$MID",
  "parentIssue": 42,
  "branch": "lcars/$MID",
  "base": "lcars/$MID"
}
EOF
  done
  echo "$repo"
}

# 8e. THE PARTIAL BATCH: two bugs whose fixes are on the branch, one whose fix is
# not. Both halves must reach the captain — what folded AND what was refused.
repo8e="$(new_repo_with_partial_batch partial)"
make_gh_stub "$repo8e/gh"; make_host_stub "$repo8e/host"
export GH_LOG="$repo8e/gh.log"; : >"$GH_LOG"
export HOST_LOG="$repo8e/host.log"; : >"$HOST_LOG"
rc8e=0
(
  cd "$repo8e"
  LCARS_GH_BIN="$repo8e/gh" LCARS_GIT_BIN="$(command -v git)" \
  LCARS_RESOLVE_LOGS_SCRIPT="$RESOLVE_LOGS_SCRIPT" \
  LCARS_HOST_ADAPTER="$repo8e/host" HOST_RC=0 LCARS_NOTIFY_NO_DESKTOP=1 \
    bash "$SCRIPT" answer --mission "$MID" --answer "Looks good, ship it." \
      >out8e.stdout 2>out8e.stderr
) || rc8e=$?
cat "$repo8e/out8e.stdout" "$repo8e/out8e.stderr" >"$repo8e/out8e.txt"
check "8e. a refused fold is still non-fatal — respond exits 0" "[ '$rc8e' -eq 0 ]"
check "8e. the two real fixes ARE folded to done" \
  "grep -q '\"stage\": *\"done\"' '$repo8e/.git/lcars/missions/lcars-20260530-002/state.json' && grep -q '\"stage\": *\"done\"' '$repo8e/.git/lcars/missions/lcars-20260530-003/state.json'"
check "8e. the bug whose fix is NOT on the branch stays at verify (no false Done)" \
  "grep -q '\"stage\": *\"verify\"' '$repo8e/.git/lcars/missions/lcars-20260530-004/state.json'"
check "8e. the refused child's issue is NEVER closed" \
  "! grep -q 'issue-close 54' '$repo8e/host.log'"
check "8e. THE CAPTAIN IS TOLD a bug was REFUSED" \
  "grep -qi 'refused' '$repo8e/out8e.txt'"
check "8e. …naming the refused bug" \
  "grep -q 'lcars-20260530-004' '$repo8e/out8e.txt'"
check "8e. …and why — its fix is not on the parent branch" \
  "grep -qi 'NOT on the parent branch' '$repo8e/out8e.txt'"
check "8e. THE OTHER HALF: the captain also learns the siblings folded" \
  "grep -qi '2 sibling' '$repo8e/out8e.txt'"
check "8e. the refusal rides STDERR (a warning), never the stdout readout" \
  "grep -qi 'refused' '$repo8e/out8e.stderr' && ! grep -qi 'refused' '$repo8e/out8e.stdout'"
check "8e. the ordinary respond readout is still intact" \
  "grep -q 'RESPOND: answered $MID' '$repo8e/out8e.txt'"

# 8e2. BOTH kinds of bad news at once: a sibling folds but its issue-close FAILS
# (a ⚠ note) while another bug is REFUSED (a non-zero fold). The two captures are
# different mechanisms — neither may swallow the other.
repo8e2="$(new_repo_with_partial_batch partial)"
make_gh_stub "$repo8e2/gh"; make_host_stub "$repo8e2/host"
export GH_LOG="$repo8e2/gh.log"; : >"$GH_LOG"
export HOST_LOG="$repo8e2/host.log"; : >"$HOST_LOG"
rc8e2=0
(
  cd "$repo8e2"
  LCARS_GH_BIN="$repo8e2/gh" LCARS_GIT_BIN="$(command -v git)" \
  LCARS_RESOLVE_LOGS_SCRIPT="$RESOLVE_LOGS_SCRIPT" \
  LCARS_HOST_ADAPTER="$repo8e2/host" HOST_RC=1 LCARS_NOTIFY_NO_DESKTOP=1 \
    bash "$SCRIPT" answer --mission "$MID" --answer "Ship it." >out8e2.txt 2>&1
) || rc8e2=$?
check "8e2. a failed close AND a refusal together are still non-fatal" \
  "[ '$rc8e2' -eq 0 ]"
check "8e2. the failed-close ⚠ note survives alongside the refusal" \
  "grep -q 'could not close its issue #52' '$repo8e2/out8e2.txt'"
check "8e2. …and the refusal survives alongside the ⚠ note" \
  "grep -qi 'NOT on the parent branch' '$repo8e2/out8e2.txt' && grep -q 'lcars-20260530-004' '$repo8e2/out8e2.txt'"

# 8f. FULLY REFUSED: the only bug's fix is not on the branch. Nothing folds, and
# the captain must still hear about it.
repo8f="$(new_repo_with_partial_batch allbad)"
make_gh_stub "$repo8f/gh"; make_host_stub "$repo8f/host"
export GH_LOG="$repo8f/gh.log"; : >"$GH_LOG"
export HOST_LOG="$repo8f/host.log"; : >"$HOST_LOG"
rc8f=0
(
  cd "$repo8f"
  LCARS_GH_BIN="$repo8f/gh" LCARS_GIT_BIN="$(command -v git)" \
  LCARS_RESOLVE_LOGS_SCRIPT="$RESOLVE_LOGS_SCRIPT" \
  LCARS_HOST_ADAPTER="$repo8f/host" HOST_RC=0 LCARS_NOTIFY_NO_DESKTOP=1 \
    bash "$SCRIPT" answer --mission "$MID" --answer "Ship it." >out8f.txt 2>&1
) || rc8f=$?
check "8f. a fully-refused fold is still non-fatal — respond exits 0" "[ '$rc8f' -eq 0 ]"
check "8f. nothing is folded — the bug stays at verify" \
  "grep -q '\"stage\": *\"verify\"' '$repo8f/.git/lcars/missions/lcars-20260530-004/state.json'"
check "8f. the captain is told it was REFUSED, naming the bug" \
  "grep -qi 'refused' '$repo8f/out8f.txt' && grep -q 'lcars-20260530-004' '$repo8f/out8f.txt'"
check "8f. …and it claims NO fold happened" \
  "! grep -qi 'Folded 1 logged bug into' '$repo8f/out8f.txt'"

# 8g. ANTI-LYING: a fold that is a clean NO-OP (every linked bug already done)
# must still say NOTHING about folding — no invented summary, no stray warning.
repo8g="$(new_repo_with_reverify_gate)"
make_gh_stub "$repo8g/gh"; make_host_stub "$repo8g/host"
export GH_LOG="$repo8g/gh.log"; : >"$GH_LOG"
export HOST_LOG="$repo8g/host.log"; : >"$HOST_LOG"
for seq in 002 003; do
  s8g="$repo8g/.git/lcars/missions/lcars-20260530-$seq/state.json"
  sed 's/"stage": "verify"/"stage": "done"/' "$s8g" >"$s8g.t" && mv "$s8g.t" "$s8g"
done
rc8g=0
(
  cd "$repo8g"
  LCARS_GH_BIN="$repo8g/gh" LCARS_GIT_BIN="$(command -v git)" \
  LCARS_RESOLVE_LOGS_SCRIPT="$RESOLVE_LOGS_SCRIPT" \
  LCARS_HOST_ADAPTER="$repo8g/host" HOST_RC=0 LCARS_NOTIFY_NO_DESKTOP=1 \
    bash "$SCRIPT" answer --mission "$MID" --answer "Ship it." >out8g.txt 2>&1
) || rc8g=$?
check "8g. a clean no-op fold exits 0" "[ '$rc8g' -eq 0 ]"
check "8g. …and claims NO fold (nothing was folded — say nothing)" \
  "! grep -qi 'folded' '$repo8g/out8g.txt'"
check "8g. …and raises no warning of any kind" \
  "! grep -q '⚠' '$repo8g/out8g.txt' && ! grep -qi 'refused' '$repo8g/out8g.txt'"

# --- Behaviour 9 (BUG-043/055): answering a RECONCILE design gate is SPECIFIC --
# A reconcile design gate is marked with a dedicated marker file
# (reconcile-design-question.txt). When respond answers a mission whose pending
# gate is that reconcile design gate, in ADDITION to the generic answers.json it
# must: (a) write the captain's answer to a DEDICATED store the reconcile resume
# reads (reconcile-answer.txt), (b) RESET the reconcile round budget
# (reconcileRound deleted) and clear the escalated reconcileStatus, and
# (c) clear the marker. A NON-reconcile gate must be unchanged (no dedicated
# store, no round reset).
reconcile_marker_of() { echo "$1/.git/lcars/missions/$MID/reconcile-design-question.txt"; }
reconcile_answer_of() { echo "$1/.git/lcars/missions/$MID/reconcile-answer.txt"; }

# Build a Mission parked at the Verify reconcile design gate: the marker is set,
# state carries reconcileRound + reconcileStatus=escalated, awaitingHuman, and a
# pending design question.
new_repo_with_reconcile_design_gate() {
  local repo; repo="$(mktemp -d "$TMPROOT/repo.XXXX")"
  ( cd "$repo" && git init -q && git config user.email t@t && git config user.name t )
  local m="$repo/.git/lcars/missions/$MID"; mkdir -p "$m"
  cat >"$m/state.json" <<'EOF'
{
  "id": "lcars-20260530-001",
  "type": "feature",
  "title": "Add gamification",
  "stage": "verify",
  "created": "2026-05-30T10:00:00Z",
  "model": "claude-sonnet",
  "githubIssue": 42,
  "branch": "lcars/lcars-20260530-001",
  "base": "main",
  "reconcileRound": 2,
  "reconcileStatus": "escalated",
  "awaitingHuman": true,
  "pendingQuestion": "Two readouts overlap top-right — which should the player see?"
}
EOF
  cat >"$m/pending.json" <<'EOF'
{
  "stage": "verify",
  "questions": [
    "Two readouts overlap top-right — which should the player see?"
  ]
}
EOF
  # the marker that tells respond this is a RECONCILE design gate
  printf 'Two readouts overlap top-right — which should the player see?\n' \
    >"$m/reconcile-design-question.txt"
  echo "$repo"
}

repo9="$(new_repo_with_reconcile_design_gate)"; make_gh_stub "$repo9/gh"
export GH_LOG="$repo9/gh.log"; : >"$GH_LOG"
RANS="Move the best-score readout to the top-left and keep the badge top-right."
rc9=0
( cd "$repo9" && LCARS_GH_BIN="$repo9/gh" bash "$SCRIPT" answer \
    --mission "$MID" --answer "$RANS" >out9.txt 2>&1 ) || rc9=$?
s9="$(state_of "$repo9")"
check "9. answering a reconcile design gate exits 0" "[ '$rc9' -eq 0 ]"
check "9. writes the DEDICATED reconcile answer store" \
  "[ -f '$(reconcile_answer_of "$repo9")' ]"
check "9. the dedicated reconcile answer carries the captain's answer verbatim" \
  "grep -q 'top-left' '$(reconcile_answer_of "$repo9")'"
check "9. RESETS the reconcile round budget (reconcileRound deleted)" \
  "! grep -q '\"reconcileRound\"' '$s9'"
check "9. clears the escalated reconcileStatus" \
  "! grep -q '\"reconcileStatus\": *\"escalated\"' '$s9'"
check "9. clears the reconcile-design marker file" \
  "[ ! -f '$(reconcile_marker_of "$repo9")' ]"
check "9. still clears the generic awaiting-human gate" \
  "! grep -q '\"awaitingHuman\": *true' '$s9'"
check "9. still writes the generic answers.json (unchanged behaviour)" \
  "[ -f '$(answers_of "$repo9")' ]"

# --- Behaviour 9b: a NON-reconcile gate answer is UNCHANGED -----------------
# Answering an ordinary escalation (no reconcile-design marker) must NOT create a
# dedicated reconcile answer store and must NOT touch a reconcile round budget.
repo9b="$(new_repo_with_paused_mission)"; make_gh_stub "$repo9b/gh"
export GH_LOG="$repo9b/gh.log"; : >"$GH_LOG"
rc9b=0
( cd "$repo9b" && LCARS_GH_BIN="$repo9b/gh" bash "$SCRIPT" answer \
    --mission "$MID" --answer "Per-course." >out9b.txt 2>&1 ) || rc9b=$?
check "9b. a non-reconcile gate answer exits 0" "[ '$rc9b' -eq 0 ]"
check "9b. a non-reconcile gate writes NO dedicated reconcile answer store" \
  "[ ! -f '$(reconcile_answer_of "$repo9b")' ]"
check "9b. a non-reconcile gate still writes the generic answers.json" \
  "[ -f '$(answers_of "$repo9b")' ]"


# ==========================================================================
# Behaviour 10 (S202) — `answeredBy`, the ATTRIBUTION on a recorded answer.
#
# WHY IT EXISTS. Number One answers a gate through THIS verb — the same one the
# captain uses, because "Number One may only do what a human could do in LCARS,
# through the same verbs". That makes the ledger ambiguous unless the entry says
# who wrote it, and the captain must always be able to see which answers were
# his and which his first officer took on his behalf.
#
# WHY IT IS ADDITIVE AND ABSENT-NOT-NULL. Every answer already on disk was the
# captain's, and every reader of answers.json predates this field. A captain's
# own answer therefore carries NO `answeredBy` key at all — not `null`, not
# `"human"` — so the file he wrote yesterday and the file he writes today are
# the same shape, and only an answer that really was delegated says so.
# ==========================================================================
echo
echo "10. answeredBy — attribution on a delegated answer (session 202)"

# The captain's own answer: the field is ABSENT.
repo10="$(new_repo_with_paused_mission)"; make_gh_stub "$repo10/gh"
( cd "$repo10" && LCARS_GH_BIN="$repo10/gh" LCARS_NOW="2026-09-11T12:00:00Z" \
    bash "$SCRIPT" answer --mission "$MID" --answer "Per-course." >/dev/null 2>&1 )
a10="$(answers_of "$repo10")"
check "10a. a captain's answer carries NO answeredBy key at all" \
  "! grep -q 'answeredBy' '$a10'"
check "10b. …and answers.json is still valid JSON with its ledger intact" \
  "python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert len(d[\"answers\"])==1; assert \"answeredBy\" not in d[\"answers\"][0]' '$a10'"

# A DELEGATED answer: LCARS_ANSWERED_BY names who took it.
repo10b="$(new_repo_with_paused_mission)"; make_gh_stub "$repo10b/gh"
( cd "$repo10b" && LCARS_GH_BIN="$repo10b/gh" LCARS_NOW="2026-09-11T12:00:00Z" \
    LCARS_ANSWERED_BY=number-one \
    bash "$SCRIPT" answer --mission "$MID" --answer "Per-course." >/dev/null 2>&1 )
a10b="$(answers_of "$repo10b")"
check "10c. LCARS_ANSWERED_BY lands on the ledger entry" \
  "python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d[\"answers\"][-1][\"answeredBy\"]==\"number-one\"' '$a10b'"
check "10d. …and the answer itself is recorded exactly as before" \
  "grep -q 'Per-course' '$a10b'"
check "10e. …and it changes NOTHING else — the gate still clears" \
  "! grep -q '\"awaitingHuman\": *true' '$(state_of "$repo10b")'"

# A ledger with BOTH kinds. Number One answered above; re-raise the gate (the
# way a later stage would) and let the CAPTAIN answer the next one. The first
# entry keeps its attribution, the second has none — and the newest one is what
# the legacy top-level slot mirrors, exactly as before.
# Re-raised the way the pipeline's own writers do it — a line put back at the
# TOP of the file. (The fixture state.json is deliberately line-shaped, not
# strict JSON, so a json round-trip here would rewrite the file under the test.)
st10b="$(state_of "$repo10b")"
awk 'NR==1{print; print "  \"awaitingHuman\": true,"; next} {print}' "$st10b" \
  >"$st10b.tmp" && mv "$st10b.tmp" "$st10b"
( cd "$repo10b" && LCARS_GH_BIN="$repo10b/gh" \
    bash "$SCRIPT" answer --mission "$MID" --answer "And again." >/dev/null 2>&1 ) || true
check "10f. a mixed ledger keeps each entry's own attribution" \
  "python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); xs=d[\"answers\"]; assert len(xs)==2, xs; assert xs[0][\"answeredBy\"]==\"number-one\"; assert \"answeredBy\" not in xs[1], xs' '$a10b'"
check "10g. …and the legacy top-level slot still mirrors the NEWEST answer" \
  "python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d[\"answer\"]==\"And again.\"' '$a10b'"

# ==========================================================================
# 11 (S204 fix round 1, D1). THE ENGAGED LOCK EXEMPTS NUMBER ONE'S OWN CALL,
#     AND NOTHING ELSE.
#
# `xo.sh` answers a gate through THIS verb. While it does so the mission's
# recorded `numberOne.status` is `engaged`, which is exactly what the engaged
# lock refuses — so before this fix the first officer was refused by the lock
# built to protect its work, and it could never answer anything.
#
# The exemption is a marker that NAMES the mission: $LCARS_XO_INTERNAL. Three
# rows, and the middle one is the whole point of the lock.
# ==========================================================================
echo
echo "11. the engaged lock vs Number One's own hand"

engage_mission() { # <repo>
  local st; st="$(state_of "$1")"
  python3 - "$st" <<'EOF'
import json, sys
p = sys.argv[1]
d = json.load(open(p))
out = {}
for k, v in d.items():
    out[k] = v
    if k == "stage":
        out["numberOne"] = {"status": "engaged", "engine": "copilot"}
lines = ["{"]
keys = list(out)
for i, k in enumerate(keys):
    comma = "," if i < len(keys) - 1 else ""
    lines.append('  %s: %s%s' % (json.dumps(k), json.dumps(out[k]), comma))
lines.append("}")
open(p, "w").write("\n".join(lines) + "\n")
EOF
}

# The refusal sentence, byte for byte, as `lcars_xo_lock_reason` composes it.
XO_REFUSAL="Number One is engaged on this mission on your behalf — stand it down (lcars xo off $MID) to act yourself"

# 11a. CONTROL — a mission Number One is NOT on answers normally. Without this
# row the two refusals below could both be passing for the wrong reason.
repo11a="$(new_repo_with_paused_mission)"; make_gh_stub "$repo11a/gh"
rc11a=0
( cd "$repo11a" && LCARS_GH_BIN="$repo11a/gh"     bash "$SCRIPT" answer --mission "$MID" --answer "Per-course." >o11a.txt 2>&1 ) || rc11a=$?
check "11a. CONTROL: not engaged ⇒ the captain's answer lands"   "[ '$rc11a' -eq 0 ] && ! grep -q 'Number One is engaged' '$repo11a/o11a.txt'"

# 11b. THE CAPTAIN'S OWN HAND IS STILL REFUSED — the lock is not weakened.
repo11b="$(new_repo_with_paused_mission)"; make_gh_stub "$repo11b/gh"; engage_mission "$repo11b"
rc11b=0
( cd "$repo11b" && LCARS_GH_BIN="$repo11b/gh"     bash "$SCRIPT" answer --mission "$MID" --answer "Per-course." >o11b.txt 2>&1 ) || rc11b=$?
check "11b. engaged ⇒ the CAPTAIN's own answer is refused" "[ '$rc11b' -ne 0 ]"
check "11b. …with the same sentence, byte for byte"   "grep -Fqx \"lcars respond: \$XO_REFUSAL\" '$repo11b/o11b.txt'"
check "11b. …and nothing was recorded" "[ ! -f '$(answers_of "$repo11b")' ]"

# 11c. NUMBER ONE'S OWN CALL, marker naming THIS mission ⇒ it lands.
repo11c="$(new_repo_with_paused_mission)"; make_gh_stub "$repo11c/gh"; engage_mission "$repo11c"
rc11c=0
( cd "$repo11c" && LCARS_GH_BIN="$repo11c/gh" LCARS_XO_INTERNAL="$MID"     bash "$SCRIPT" answer --mission "$MID" --answer "Per-course." >o11c.txt 2>&1 ) || rc11c=$?
check "11c. engaged + the marker naming THIS mission ⇒ Number One's answer lands"   "[ '$rc11c' -eq 0 ] && ! grep -q 'Number One is engaged' '$repo11c/o11c.txt'"
check "11c. …and it really recorded the answer"   "grep -q 'Per-course.' '$(answers_of "$repo11c")'"

# 11d. A MARKER NAMING A DIFFERENT MISSION EXEMPTS NOTHING. This is what makes
# the marker narrower than a boolean: Number One holding mission A never buys a
# free pass on mission B.
repo11d="$(new_repo_with_paused_mission)"; make_gh_stub "$repo11d/gh"; engage_mission "$repo11d"
rc11d=0
( cd "$repo11d" && LCARS_GH_BIN="$repo11d/gh" LCARS_XO_INTERNAL="lcars-20260530-999"     bash "$SCRIPT" answer --mission "$MID" --answer "Per-course." >o11d.txt 2>&1 ) || rc11d=$?
check "11d. a marker naming ANOTHER mission does NOT exempt this one"   "[ '$rc11d' -ne 0 ] && grep -q 'Number One is engaged' '$repo11d/o11d.txt'"

# 11e. An EMPTY marker is not a wildcard.
repo11e="$(new_repo_with_paused_mission)"; make_gh_stub "$repo11e/gh"; engage_mission "$repo11e"
rc11e=0
( cd "$repo11e" && LCARS_GH_BIN="$repo11e/gh" LCARS_XO_INTERNAL=""     bash "$SCRIPT" answer --mission "$MID" --answer "Per-course." >o11e.txt 2>&1 ) || rc11e=$?
check "11e. an EMPTY marker is not a wildcard"   "[ '$rc11e' -ne 0 ] && grep -q 'Number One is engaged' '$repo11e/o11e.txt'"

# ==========================================================================
echo
printf 'lcars respond: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
