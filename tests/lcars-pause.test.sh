#!/usr/bin/env bash
#
# Tests for `lcars pause` / `lcars resume` — user-initiated pause/resume
# (ADR-005, PRD §5.10). Skill source: skills/lcars-pause/pause.sh.
#
# `lcars pause <id>` halts a running Mission at a SAFE boundary: it sets
# paused=true in state.json and applies the existing lcars:paused label. The
# driver (run.sh) honours the flag at boundaries ONLY — between Stages
# (top of cmd_drive's loop) and between waves/tickets in Implement (top of
# cmd_implement's loop) — never a mid-step worker kill. `lcars resume <id>`
# clears the flag, removes the label, and re-enters the driver from the
# recorded stage. Both verbs are idempotent.
#
# Behaviours under test:
#   1. pause sets state.json.paused=true and applies lcars:paused via gh
#   2. the driver (cmd_drive), seeing paused=true, halts at the boundary and
#      does NOT spawn a stage subprocess / advance the stage
#   2b. the Implement loop (cmd_implement), seeing paused=true, halts at the
#      between-wave boundary and does NOT advance to verify or build tickets
#   3. resume clears the flag, removes the label, and drives from the stage
#   4. pause is idempotent (double-pause safe)
#   4b. resume is idempotent (resuming a non-paused mission is a clean no-op
#      that still drives)
#
# Dependencies are taken via env so we can stub them — tests stay OFFLINE and
# spend NO tokens:
#   LCARS_GH_BIN       - the `gh` binary (default: gh)
#   LCARS_RUN_SCRIPT   - run.sh, for resume's driver re-entry
#   LCARS_WORKER_BIN   - the cold-worker bin (stubbed; never invoked here)
#
# Usage: bash tests/lcars-pause.test.sh

source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

# qgrep: drain stdin FULLY before grepping. A piped `grep -q` short-circuits on
# the first match and SIGPIPEs the writer — under `set -o pipefail` that turns a
# successful match into a pipeline failure. Draining via `cat` first avoids it.
# qgrep reads stdin ONLY when no FILE operand was given. Draining stdin first
# is what keeps a piped `grep -q` from SIGPIPE-ing a still-writing producer and
# flipping a genuine match into a phantom failure under `set -o pipefail`. But
# draining when a FILE was passed reads INHERITED stdin: from a terminal that
# blocks forever, and with stdin closed it silently returns empty and the
# assertion passes by accident. So count the non-option operands ("--" ends the
# options; no call site uses -e/-f, which take an argument) and hand the file
# form straight to grep. Output and exit status match grep in both shapes.
qgrep() {
  local _qg_a _qg_in _qg_n=0 _qg_opt=1
  for _qg_a in "$@"; do
    if [ "$_qg_opt" = 1 ] && [ "$_qg_a" = "--" ]; then _qg_opt=0; continue; fi
    if [ "$_qg_opt" = 1 ] && [ "$_qg_a" != "${_qg_a#-}" ] && [ "$_qg_a" != "-" ]; then continue; fi
    _qg_n=$((_qg_n + 1))
  done
  if [ "$_qg_n" -ge 2 ]; then grep "$@"; return; fi
  _qg_in="$(cat)"; grep "$@" <<<"$_qg_in"
}

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT="${LCARS_PAUSE_SCRIPT:-$REPO_ROOT/skills/lcars-pause/pause.sh}"
RUN_SCRIPT="${LCARS_RUN_SCRIPT:-$REPO_ROOT/skills/lcars-run/run.sh}"

pass=0
fail=0
test_temp_dir TMPROOT
trap 'test_cleanup "$TMPROOT"' EXIT

ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

MID="lcars-20260601-001"
state_of()   { echo "$1/.git/lcars/missions/$MID/state.json"; }
events_of()  { echo "$1/.git/lcars/missions/$MID/events.jsonl"; }

# A fake `gh` that records every call to $GH_LOG and otherwise succeeds.
make_gh_stub() {
  cat >"$1" <<'EOF'
#!/usr/bin/env bash
echo "gh $*" >>"$GH_LOG"
exit 0
EOF
  chmod +x "$1"
}

# A worker stub that, if EVER invoked, records the call so a test can assert it
# was NOT spawned while paused. (cmd_drive shells `bash $SELF <action>`, which is
# run.sh re-entrant — that in turn would require_worker. We stub the worker bin
# so even an accidental advance is observable + offline.)
make_worker_stub() {
  cat >"$1" <<'EOF'
#!/usr/bin/env bash
echo "worker $*" >>"$WORKER_LOG"
exit 0
EOF
  chmod +x "$1"
}

# Build an isolated git repo with a Mission at the `plan` stage (a between-Stages
# boundary the driver would normally advance from), issue #7.
new_repo_with_mission() { # [stage]
  local stage="${1:-plan}"
  local repo; repo="$(mktemp -d "$TMPROOT/repo.XXXX")"
  ( cd "$repo" && git init -q && git config user.email t@t && git config user.name t )
  local m="$repo/.git/lcars/missions/$MID"
  mkdir -p "$m"
  cat >"$m/state.json" <<EOF
{
  "id": "$MID",
  "type": "feature",
  "title": "Add gamification",
  "stage": "$stage",
  "created": "2026-06-01T10:00:00Z",
  "model": "claude-sonnet",
  "githubIssue": 7
}
EOF
  echo "$repo"
}

# ==========================================================================
echo "lcars pause / resume"

[ -f "$SCRIPT" ] || { echo "script under test not found at $SCRIPT"; exit 1; }

# --- Behaviour 1: pause sets paused=true + applies lcars:paused -------------
repo1="$(new_repo_with_mission)"; make_gh_stub "$repo1/gh"
export GH_LOG="$repo1/gh.log"; : >"$GH_LOG"
rc1=0
( cd "$repo1" && LCARS_GH_BIN="$repo1/gh" bash "$SCRIPT" pause "$MID" >out.txt 2>&1 ) || rc1=$?
s1="$(state_of "$repo1")"
check "1. pause exits 0" "[ '$rc1' -eq 0 ]"
check "1. sets paused=true in state.json" \
  "grep -q '\"paused\": *true' '$s1'"
check "1. applies the lcars:paused label via gh" \
  "qgrep -q 'add-label lcars:paused' '$repo1/gh.log'"
check "1. does NOT remove any label on pause" \
  "! qgrep -qi 'remove-label' '$repo1/gh.log'"
check "1. leaves the stage UNCHANGED (still plan)" \
  "grep -q '\"stage\": *\"plan\"' '$s1'"

# --- Behaviour 2: the driver, seeing paused, halts at the boundary ---------
# A paused Mission at `plan` must NOT advance: no stage subprocess, the stage
# unchanged, and a clear paused readout. We stub the worker bin so any
# accidental advance would be observable AND offline.
repo2="$(new_repo_with_mission)"; make_gh_stub "$repo2/gh"; make_worker_stub "$repo2/worker"
export GH_LOG="$repo2/gh.log"; : >"$GH_LOG"
export WORKER_LOG="$repo2/worker.log"; : >"$WORKER_LOG"
( cd "$repo2" && LCARS_GH_BIN="$repo2/gh" bash "$SCRIPT" pause "$MID" >/dev/null 2>&1 )
rc2=0
( cd "$repo2" && LCARS_GH_BIN="$repo2/gh" LCARS_GIT_BIN=git \
    LCARS_WORKER_BIN="$repo2/worker" \
    bash "$RUN_SCRIPT" drive --mission "$MID" >out2.txt 2>&1 ) || rc2=$?
s2="$(state_of "$repo2")"
check "2. driver on a paused mission exits 0 (clean stop)" "[ '$rc2' -eq 0 ]"
check "2. driver prints a paused readout" \
  "qgrep -qi 'paused' '$repo2/out2.txt'"
check "2. driver did NOT advance the stage (still plan)" \
  "grep -q '\"stage\": *\"plan\"' '$s2'"
check "2. driver spawned NO cold worker while paused" \
  "[ ! -s '$repo2/worker.log' ]"

# --- Behaviour 2b: the Implement loop halts at the between-wave boundary ----
# A paused Mission at `implement` must NOT advance to verify or build tickets.
# cmd_implement's loop must check paused at its top, before impl-status decides.
repo2b="$(new_repo_with_mission implement)"; make_gh_stub "$repo2b/gh"; make_worker_stub "$repo2b/worker"
export GH_LOG="$repo2b/gh.log"; : >"$GH_LOG"
export WORKER_LOG="$repo2b/worker.log"; : >"$WORKER_LOG"
( cd "$repo2b" && LCARS_GH_BIN="$repo2b/gh" bash "$SCRIPT" pause "$MID" >/dev/null 2>&1 )
rc2b=0
( cd "$repo2b" && LCARS_GH_BIN="$repo2b/gh" LCARS_GIT_BIN=git \
    LCARS_WORKER_BIN="$repo2b/worker" \
    bash "$RUN_SCRIPT" implement --mission "$MID" >out2b.txt 2>&1 ) || rc2b=$?
s2b="$(state_of "$repo2b")"
check "2b. implement on a paused mission exits 0 (clean stop)" "[ '$rc2b' -eq 0 ]"
check "2b. implement prints a paused readout" \
  "qgrep -qi 'paused' '$repo2b/out2b.txt'"
check "2b. implement did NOT advance to verify (still implement)" \
  "grep -q '\"stage\": *\"implement\"' '$s2b'"
check "2b. implement spawned NO cold worker while paused" \
  "[ ! -s '$repo2b/worker.log' ]"

# --- Behaviour 3: resume clears the flag, drops the label, and drives -------
# We stub the driver re-entry (LCARS_RUN_SCRIPT) so we can assert resume DELEGATES
# to `drive --mission <id>` after clearing the flag — offline, no real stages.
make_run_stub() {
  cat >"$1" <<'EOF'
#!/usr/bin/env bash
echo "run $*" >>"$RUN_LOG"
exit 0
EOF
  chmod +x "$1"
}
repo3="$(new_repo_with_mission)"; make_gh_stub "$repo3/gh"; make_run_stub "$repo3/run"
export GH_LOG="$repo3/gh.log"; : >"$GH_LOG"
export RUN_LOG="$repo3/run.log"; : >"$RUN_LOG"
( cd "$repo3" && LCARS_GH_BIN="$repo3/gh" bash "$SCRIPT" pause "$MID" >/dev/null 2>&1 )
: >"$repo3/gh.log"
rc3=0
( cd "$repo3" && LCARS_GH_BIN="$repo3/gh" LCARS_RUN_SCRIPT="$repo3/run" \
    bash "$SCRIPT" resume "$MID" >out3.txt 2>&1 ) || rc3=$?
s3="$(state_of "$repo3")"
check "3. resume exits 0" "[ '$rc3' -eq 0 ]"
check "3. clears the paused flag in state.json" \
  "! grep -q '\"paused\": *true' '$s3'"
check "3. removes the lcars:paused label via gh" \
  "qgrep -q 'remove-label lcars:paused' '$repo3/gh.log'"
check "3. re-enters the driver from the recorded stage (drive --mission)" \
  "qgrep -q 'drive --mission $MID' '$repo3/run.log'"

# --- Behaviour 4: pause is idempotent (double-pause safe) -------------------
repo4="$(new_repo_with_mission)"; make_gh_stub "$repo4/gh"
export GH_LOG="$repo4/gh.log"; : >"$GH_LOG"
( cd "$repo4" && LCARS_GH_BIN="$repo4/gh" bash "$SCRIPT" pause "$MID" >/dev/null 2>&1 )
rc4=0
( cd "$repo4" && LCARS_GH_BIN="$repo4/gh" bash "$SCRIPT" pause "$MID" >out4.txt 2>&1 ) || rc4=$?
s4="$(state_of "$repo4")"
check "4. double-pause exits 0 (idempotent)" "[ '$rc4' -eq 0 ]"
check "4. double-pause leaves exactly one paused=true field" \
  "[ \"\$(grep -c '\"paused\": *true' '$s4')\" -eq 1 ]"

# --- Behaviour 4b: resume is idempotent (resuming a non-paused is a no-op +drive)
repo4b="$(new_repo_with_mission)"; make_gh_stub "$repo4b/gh"; make_run_stub "$repo4b/run"
export GH_LOG="$repo4b/gh.log"; : >"$GH_LOG"
export RUN_LOG="$repo4b/run.log"; : >"$RUN_LOG"
rc4b=0
( cd "$repo4b" && LCARS_GH_BIN="$repo4b/gh" LCARS_RUN_SCRIPT="$repo4b/run" \
    bash "$SCRIPT" resume "$MID" >out4b.txt 2>&1 ) || rc4b=$?
s4b="$(state_of "$repo4b")"
check "4b. resuming a non-paused mission exits 0 (clean no-op)" "[ '$rc4b' -eq 0 ]"
check "4b. resuming a non-paused mission has no paused=true" \
  "! grep -q '\"paused\": *true' '$s4b'"
check "4b. resuming a non-paused mission still drives" \
  "qgrep -q 'drive --mission $MID' '$repo4b/run.log'"

# --- Guards -----------------------------------------------------------------
# pause of an unknown mission is rejected (touches nothing)
repoG="$(new_repo_with_mission)"; make_gh_stub "$repoG/gh"
export GH_LOG="$repoG/gh.log"; : >"$GH_LOG"
rcG=0
( cd "$repoG" && LCARS_GH_BIN="$repoG/gh" bash "$SCRIPT" pause "no-such" >out.txt 2>&1 ) || rcG=$?
check "guard. pause rejects an unknown mission id" "[ '$rcG' -ne 0 ]"

# resume of an unknown mission is rejected
rcGr=0
( cd "$repoG" && LCARS_GH_BIN="$repoG/gh" bash "$SCRIPT" resume "no-such" >out.txt 2>&1 ) || rcGr=$?
check "guard. resume rejects an unknown mission id" "[ '$rcGr' -ne 0 ]"

# --- S207 fix round 1 (D2): A REFUSED WRITE IS NOT A PAUSE ------------------
# THE TESTER'S EXACT CASE. state.json is valid JSON but COMPACT — not the
# one-field-per-line object LCARS writes. The writer refuses it (correctly, and
# loudly, on stderr) and leaves the file byte-identical. Before this fix pause.sh
# then printed "PAUSE: paused lcars-…" and "⏸ Mission will stop at the next safe
# boundary" and exited 0, for a mission that was still running: the loudest
# possible warning, said to a caller that could not hear it, in front of a
# success line the captain could.
repoR="$(new_repo_with_mission)"; make_gh_stub "$repoR/gh"
export GH_LOG="$repoR/gh.log"; : >"$GH_LOG"
sR="$(state_of "$repoR")"
# Compact it — same fields, same values, one line. A control first: this file
# really is valid JSON, so nothing below passes because the fixture is broken.
python3 -c 'import json,sys; p=sys.argv[1]; d=json.load(open(p)); open(p,"w").write(json.dumps(d))' "$sR"
check "D2. the fixture is VALID json (a control)" \
  "python3 -c 'import json,sys; json.load(open(sys.argv[1]))' '$sR'"
check "D2. …and is NOT the one-field-per-line shape (a control)" \
  "[ \"\$(wc -l <'$sR' | tr -d ' ')\" -le 1 ]"
cpR="$(cat "$sR")"
rcR=0
( cd "$repoR" && LCARS_GH_BIN="$repoR/gh" bash "$SCRIPT" pause "$MID" >outR.txt 2>&1 ) || rcR=$?
check "D2. \`lcars pause\` on a refused state.json EXITS NON-ZERO" "[ '$rcR' -ne 0 ]"
check "D2. it does NOT print 'PAUSE: paused'" \
  "! qgrep -q 'PAUSE: paused' '$repoR/outR.txt'"
check "D2. it does NOT promise the Mission will stop" \
  "! qgrep -q 'will stop at the next safe boundary' '$repoR/outR.txt'"
check "D2. it says plainly that the write was REFUSED" \
  "qgrep -q 'REFUSED' '$repoR/outR.txt'"
check "D2. …and why, naming the shape it needs" \
  "qgrep -q 'one-field-per-line' '$repoR/outR.txt'"
check "D2. the state.json is left BYTE-IDENTICAL" \
  "[ \"\$(cat '$sR')\" = \"\$cpR\" ]"
check "D2. the mission is NOT paused" "! qgrep -q 'paused' '$sR'"
check "D2. and the lcars:paused label was never applied" \
  "! qgrep -q 'lcars:paused' '$repoR/gh.log'"

# THE CONTROL FOR THE CONTROL: the same verb, same fixture shape, on a WELL-FORMED
# state.json, still pauses and still exits 0. Without this the block above would
# pass just as happily if `lcars pause` were broken outright.
repoRok="$(new_repo_with_mission)"; make_gh_stub "$repoRok/gh"
export GH_LOG="$repoRok/gh.log"; : >"$GH_LOG"
sRok="$(state_of "$repoRok")"
rcRok=0
( cd "$repoRok" && LCARS_GH_BIN="$repoRok/gh" bash "$SCRIPT" pause "$MID" >outRok.txt 2>&1 ) || rcRok=$?
check "D2. control: a well-formed state.json still pauses, exit 0" \
  "[ '$rcRok' -eq 0 ] && qgrep -q 'PAUSE: paused' '$repoRok/outRok.txt'"
check "D2. control: …and really sets paused=true" \
  "qgrep -q '\"paused\": *true' '$sRok'"

# `lcars resume` is the same lie the other way round: a refused unset leaves the
# mission paused, so it must not announce a resume — and must not exec the driver.
repoRr="$(new_repo_with_mission)"; make_gh_stub "$repoRr/gh"; make_run_stub "$repoRr/run"
export GH_LOG="$repoRr/gh.log"; : >"$GH_LOG"
export RUN_LOG="$repoRr/run.log"; : >"$RUN_LOG"
sRr="$(state_of "$repoRr")"
python3 - "$sRr" <<'PYEOF'
import json,sys
p=sys.argv[1]; d=json.load(open(p)); d["paused"]=True
open(p,"w").write(json.dumps(d))
PYEOF
rcRr=0
( cd "$repoRr" && LCARS_GH_BIN="$repoRr/gh" LCARS_RUN_SCRIPT="$repoRr/run" \
    bash "$SCRIPT" resume "$MID" >outRr.txt 2>&1 ) || rcRr=$?
check "D2. \`lcars resume\` on a refused state.json EXITS NON-ZERO" "[ '$rcRr' -ne 0 ]"
check "D2. it does NOT print 'RESUME:'" "! qgrep -q 'RESUME:' '$repoRr/outRr.txt'"
check "D2. and it never re-enters the driver on a still-paused mission" \
  "! qgrep -q 'drive --mission' '$repoRr/run.log'"

# ==========================================================================
echo
printf 'lcars pause / resume: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
