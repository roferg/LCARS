#!/usr/bin/env bash
#
# S474 — A COMMITTED TICKET THAT IS RE-DISPATCHED CAN NEVER PROVE ITSELF AGAIN.
# (skill source: skills/lcars-run/run.sh — the regression self-heal re-dispatch,
# `unland_ticket_commit`, and the proof parent `make_ticket_worktree` records.)
#
# WHAT WAS MEASURED (2026-12-27, a real capstone run). A ticket COMMITTED, its
# commit LANDED on the mission branch, the full-suite gate then attributed a
# regression to it, and the self-heal re-dispatched it. The re-dispatch path
# deletes the ticket's `.build-rc` / `.commit-sha` / `.commit-base` and dispatches
# a fresh worker — and NOTHING takes the ticket's commit off the mission branch.
# So:
#
#   * `make_ticket_worktree` cuts the fresh worker's worktree at the MISSION
#     BRANCH TIP and records `rev-parse HEAD` as `.commit-base`;
#   * that tip IS the ticket's own commit, so the ticket's PROOF PARENT becomes
#     THE TICKET'S OWN WORK;
#   * every gate that measures "what did this ticket change, and was it red
#     before?" is asked against a parent that already contains the answer.
#     The declared-edits guard sees the ticket's own test file already committed
#     at the parent; the flip-flop gate's parent leg runs the ticket's tests on a
#     tree that already passes them. Neither can be satisfied by any edit the
#     worker could make. The gate is unpassable forever.
#   * and the retry's diff is EMPTY — the work is already at the tip — so even a
#     gate that somehow passed would have nothing to commit.
#
# Correct values were written to those two files at 08:18 and the harness had
# reverted both by 08:30:42. The factory then retried the impossible gate
# THIRTEEN times. Workers reported `passed: true` while changing nothing, and one
# named the defect unprompted and refused to rig the test.
#
# THE CURE MEASURED HERE (and WHY, see the hand-back): `unland_ticket_commit` —
# when a ticket's commit records are cleared for a re-dispatch, its commit is
# also TAKEN OFF the mission branch, by reverting the recorded `.commit-base ..
# .commit-sha` RANGE in the same mutex-protected ephemeral landing worktree every
# other mission commit lands through. The work is not lost: the original commits
# stay reachable in history and the revert itself is recorded (event
# `selfheal_unlanded` + tickets/<id>/unlanded.jsonl). The fresh worker then cuts
# from a tip that does NOT contain its work, which is exactly the precondition
# `rebuild_ticket_on_tip` already enjoys (its commit failed to cherry-pick, so it
# was never on the branch) and the only precondition under which the per-ticket
# proof gates mean anything.
#
# PROOF SURFACE: REAL git repositories with REAL mission directories, driven
# through the REAL `run.sh implement-ticket` and the REAL unland hook. No fixture
# mock of git anywhere — this change inspects real repositories, so a fixture
# would miss what real repos have.
#
#   1. RED — reproduce the deadlock and assert it EXISTS.
#   2. GREEN — the same rig with the cure fired.
#   3. CONTROL — a ticket that never committed behaves EXACTLY as today.
#   4. CONTROL — a ticket owning MORE THAN ONE landed commit loses none of them
#      (the 2026-07-27 "multi-session ticket keeps every commit" invariant, from
#      both sides: the unland takes ALL of them off, the rebuild puts the
#      cumulative work back).
#   5. CONTROL — a commit that is NOT on the branch is left alone.
#   6. ABLATION — with the cure neutered, the deadlock returns.
#
# COST: zero tokens (stub worker via $LCARS_WORKER_BIN), a handful of real
# `node --test` runs. Fast scoped suite; safe to run directly.
#
# Usage: bash tests/redispatch-proof-parent.test.sh
#        python3 tests/lib/cage.py 600 bash tests/redispatch-proof-parent.test.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="${LCARS_RUN_SCRIPT:-$ROOT/skills/lcars-run/run.sh}"
test_temp_dir TMPROOT
trap 'test_cleanup "$TMPROOT"' EXIT

PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf '  \033[32mPASS\033[0m %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  \033[31mFAIL\033[0m %s\n' "$1"; }

git_q() { env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE git "$@"; }

NODE_CMD='if [ -d "$LCARS_TESTS_DIR" ]; then node --test "$LCARS_TESTS_DIR"/*.test.js; else node --test "$LCARS_TESTS_DIR"; fi'

# --- the stub worker ---------------------------------------------------------
# One behaviour keyword per line in $STUB_DIR/script; call N runs line N (the
# last line repeats). It writes into its CWD — the ticket's isolated worktree —
# and its result.json into $LCARS_WORK_OUT, exactly as a real worker does.
#
# `mul` is THE SELF-HEAL SHAPE: a re-dispatched ticket re-does ITS OWN ticket's
# work. That is what makes the ticket's own landed commit the fatal proof parent.
STUB="$TMPROOT/stub-worker.sh"
cat > "$STUB" <<'STUB_EOF'
#!/usr/bin/env bash
sd="${STUB_DIR:?}"
n="$(cat "$sd/n" 2>/dev/null || echo 0)"; n=$((n+1)); printf '%s' "$n" > "$sd/n"
printf '%s' "${2:-}" > "$sd/prompt-$n.txt"
printf '%s\n' "${LCARS_WORKER_ROLE:-}" >> "$sd/roles"
out="${LCARS_WORK_OUT:?}"
mode="$(sed -n "${n}p" "$sd/script")"; [ -n "$mode" ] || mode="$(tail -1 "$sd/script")"
result() { # newTests-json
  cat > "$out/result.json" <<JSON
{ "ticketId": "t-001", "passed": true, "attempts": 1, "summary": "stub $mode",
  "newTests": $1, "testEdits": [], "flipFlop": "expected" }
JSON
}
write_mul() {
  cat > src/calc.test.js <<'JS'
const { test } = require('node:test');
const assert = require('node:assert');
const { mul } = require('./calc.js');
test('mul multiplies', () => { assert.strictEqual(mul(2, 3), 6); });
JS
  printf 'exports.add = (a, b) => a + b;\nexports.mul = (a, b) => a * b;\n' > src/calc.js
}
write_sq() {
  cat > src/sq.test.js <<'JS'
const { test } = require('node:test');
const assert = require('node:assert');
const { sq } = require('./calc.js');
test('sq squares', () => { assert.strictEqual(sq(3), 9); });
JS
  printf 'exports.sq = (a) => a * a;\n' >> src/calc.js
}
case "$mode" in
  mul)     write_mul; result '["src/calc.test.js"]' ;;
  mul+sq)  write_mul; write_sq; result '["src/calc.test.js", "src/sq.test.js"]' ;;
  sq)      write_sq; result '["src/sq.test.js"]' ;;
  nothing) exit 0 ;;
esac
echo "stub ran: $mode"
exit 0
STUB_EOF
chmod +x "$STUB"

new_stub_dir() { # script-lines... → echoes STUB_DIR
  local sd; sd="$(mktemp -d "$TMPROOT/stub.XXXX")"
  : > "$sd/roles"; printf '%s\n' "$@" > "$sd/script"
  echo "$sd"
}

# --- the fixture: a REAL repo with a REAL mission at Implement ----------------
new_repo() { # → echoes repo dir
  local repo; repo="$(mktemp -d "$TMPROOT/repo.XXXX")"
  ( cd "$repo" && git_q init -q && git_q config user.email t@t && git_q config user.name t )
  # CONTEXT.md pre-seeds the durable context source so no context-pack worker
  # spawns and the stub's call numbering stays 1:1 with TDD sessions.
  printf '# ctx\n' > "$repo/CONTEXT.md"
  printf '{ "name": "fix", "private": true }\n' > "$repo/package.json"
  mkdir -p "$repo/src"
  printf 'exports.add = (a, b) => a + b;\n' > "$repo/src/calc.js"
  cat > "$repo/src/other.test.js" <<'JS'
const { test } = require('node:test');
const assert = require('node:assert');
const { add } = require('./calc.js');
test('add adds', () => { assert.strictEqual(add(2, 2), 4); });
JS
  ( cd "$repo" && git_q add -A && git_q commit -qm base && git_q branch lcars/m1 )
  mkdir -p "$repo/.git/lcars/missions/m1/tickets/t-001"
  # ONE FIELD PER LINE: anything else and lcars_state_set refuses to write, so a
  # park would never be recorded and "did it park?" could not be measured.
  cat > "$repo/.git/lcars/missions/m1/state.json" <<'JSON'
{
  "id": "m1",
  "type": "feature",
  "title": "t",
  "stage": "implement",
  "branch": "lcars/m1",
  "base": "main"
}
JSON
  cat > "$repo/.git/lcars/missions/m1/approved-plan.json" <<'JSON'
[
  {
    "id": "t-001",
    "title": "add mul",
    "description": "add a mul export",
    "acceptanceCriteria": ["mul(2,3) === 6"],
    "rationale": "r"
  }
]
JSON
  # waves.json is a BARE LIST (what Schedule writes) — the dict form crashes
  # defer-ticket.py's eligibility check on the park path.
  cat > "$repo/.git/lcars/missions/m1/waves.json" <<'JSON'
[
  {
    "wave": 1,
    "tickets": [
      {
        "id": "t-001",
        "issue": null
      }
    ]
  }
]
JSON
  echo "$repo"
}

MD() { echo "$1/.git/lcars/missions/m1"; }
TD() { echo "$1/.git/lcars/missions/m1/tickets/t-001"; }
EV() { echo "$1/.git/lcars/missions/m1/events.jsonl"; }
tip() { ( cd "$1" && git_q rev-parse lcars/m1 ); }
# Does a TREE carry the ticket's work? Ancestry is the WRONG question here: a
# revert deliberately leaves the reverted commit reachable (that is how nothing
# is lost), so "is the commit an ancestor" stays true on both sides of the cure.
# What the proof gates actually measure is the parent's TREE.
tree_has() { ( cd "$1" && git_q show "$2:src/calc.js" 2>/dev/null | grep -q "exports.$3" ); }
has_mul() { tree_has "$1" lcars/m1 mul; }
has_sq()  { tree_has "$1" lcars/m1 sq; }

run_ticket() { # repo stub-dir [env pairs...] → RC + OUT
  local repo="$1" sd="$2"; shift 2
  OUT="$( cd "$repo" && env STUB_DIR="$sd" LCARS_TEST_CMD="$NODE_CMD" \
          LCARS_GH_BIN=true LCARS_GIT_BIN=git \
          LCARS_WORKER_BIN="$STUB" LCARS_WORKER_CLI=claude "$@" \
          bash "$SCRIPT" implement-ticket --mission m1 --ticket t-001 2>&1 )"
  RC=$?
}

unland() { # repo [env pairs...] → UNRC + UNOUT; drives the REAL hook
  local repo="$1"; shift
  UNOUT="$( cd "$repo" && env LCARS_GH_BIN=true LCARS_GIT_BIN=git "$@" \
            bash "$SCRIPT" unland-ticket-test --mission m1 --ticket t-001 2>&1 )"
  UNRC=$?
}

# THE RE-DISPATCH, byte for byte as skills/lcars-run/run.sh performs it when the
# full-suite gate attributes a regression to a ticket that has already committed.
redispatch_clear() { # repo
  rm -f "$(TD "$1")/.build-rc" "$(TD "$1")/.commit-sha" "$(TD "$1")/.commit-base"
}

# =============================================================================
echo "== 1. RED — reproduce the deadlock on a real repo and assert it EXISTS =="
# =============================================================================
repo="$(new_repo)"; sd="$(new_stub_dir mul)"
run_ticket "$repo" "$sd"
[ "$RC" -eq 0 ] \
  && ok "1-pre. the first build went green" \
  || bad "1-pre. first build failed (rc=$RC): $(printf '%s' "$OUT" | tail -3)"
landed="$(cat "$(TD "$repo")/.commit-sha" 2>/dev/null)"
first_tip="$(tip "$repo")"
[ -n "$landed" ] && [ "$landed" = "$first_tip" ] \
  && ok "1-pre. the ticket's commit IS the mission branch tip ($landed)" \
  || bad "1-pre. landed=$landed tip=$first_tip"
has_mul "$repo" \
  && ok "1-pre. the ticket's work is on the mission branch" \
  || bad "1-pre. the ticket's work is NOT on the mission branch"

# TODAY'S RE-DISPATCH: clear the paperwork, leave the work.
redispatch_clear "$repo"
run_ticket "$repo" "$sd" LCARS_SELFHEAL_FEEDBACK="suite t-000 regressed: expected 4 got 5"

base_after="$(cat "$(TD "$repo")/.commit-base" 2>/dev/null)"
# THE DEADLOCK'S FINGERPRINT: the recorded proof parent is the ticket's own
# commit, so the parent against which the ticket must be RED already contains
# the ticket's work.
[ -n "$base_after" ] && [ "$base_after" = "$landed" ] \
  && ok "1a. RED: the recorded proof parent IS the ticket's own landed commit" \
  || bad "1a. proof parent $base_after (expected the ticket's own commit $landed)"
tree_has "$repo" "$base_after" mul \
  && ok "1b. RED: the proof parent's TREE already contains the work the ticket must prove red-then-green" \
  || bad "1b. the proof parent's tree does not contain the ticket's work"
# ...and the gate is therefore unpassable: no new commit, nothing landed,
# the cap burned, the mission parked.
[ -z "$(cat "$(TD "$repo")/.commit-sha" 2>/dev/null)" ] \
  && ok "1c. RED: the re-dispatch delivered NO commit" \
  || bad "1c. the re-dispatch recorded a commit"
[ "$(tip "$repo")" = "$first_tip" ] \
  && ok "1d. RED: the mission branch tip never moved" \
  || bad "1d. the tip moved to $(tip "$repo")"
[ "$(grep -c '"type":"ticket_gate_bounce"' "$(EV "$repo")")" -ge 3 ] \
  && ok "1e. RED: a gate bounced every session of the cap ($(grep -c '"type":"ticket_gate_bounce"' "$(EV "$repo")") bounces)" \
  || bad "1e. the gates did not bounce the re-dispatch repeatedly"
grep -q '"awaitingHuman": true' "$(MD "$repo")/state.json" \
  && ok "1f. RED: the mission parked awaiting-human with nothing proven" \
  || bad "1f. the mission did not park"

# =============================================================================
echo "== 2. GREEN — the cure fires and the re-dispatch can prove itself =="
# =============================================================================
repo2="$(new_repo)"; sd2="$(new_stub_dir mul)"
run_ticket "$repo2" "$sd2"
[ "$RC" -eq 0 ] \
  && ok "2-pre. the first build went green" \
  || bad "2-pre. first build failed (rc=$RC): $(printf '%s' "$OUT" | tail -3)"
landed2="$(cat "$(TD "$repo2")/.commit-sha" 2>/dev/null)"
pre_tip2="$(tip "$repo2")"

unland "$repo2"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK reverted' \
  && ok "2a. the unland hook reverted the ticket's landed commit" \
  || bad "2a. unland rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
! has_mul "$repo2" \
  && ok "2b. the ticket's work is NO LONGER at the mission branch tip" \
  || bad "2b. the work is still on the branch after the unland"
( cd "$repo2" && git_q merge-base --is-ancestor "$landed2" lcars/m1 ) \
  && ok "2c. the original commit is STILL REACHABLE in history (nothing lost)" \
  || bad "2c. the original commit fell out of the branch's history"
[ -s "$(TD "$repo2")/unlanded.jsonl" ] \
  && grep -q "$landed2" "$(TD "$repo2")/unlanded.jsonl" \
  && ok "2d. what was taken off is RECORDED, not left to be inferred" \
  || bad "2d. no unlanded.jsonl record naming $landed2"

redispatch_clear "$repo2"
run_ticket "$repo2" "$sd2" LCARS_SELFHEAL_FEEDBACK="suite t-000 regressed: expected 4 got 5"
[ "$RC" -eq 0 ] && ! grep -q '"type":"ticket_gate_bounce"' "$(EV "$repo2")" \
  && ok "2e. GREEN: the re-dispatched ticket proves itself with NO gate bounce" \
  || bad "2e. the re-dispatch bounced (rc=$RC, $(grep -c '"type":"ticket_gate_bounce"' "$(EV "$repo2")") bounce(s)): $(printf '%s' "$OUT" | tail -5)"
base2="$(cat "$(TD "$repo2")/.commit-base" 2>/dev/null)"
[ -n "$base2" ] && ! tree_has "$repo2" "$base2" mul \
  && ok "2f. GREEN: the proof parent's TREE no longer contains the ticket's own work" \
  || bad "2f. the proof parent $base2 still carries the ticket's work"
[ "$(grep -c '"type":"flip_flop_pass"' "$(EV "$repo2")")" -ge 2 ] \
  && ok "2g. GREEN: the flip-flop gate PASSED on the re-dispatch too" \
  || bad "2g. no second flip_flop_pass ($(grep -c '"type":"flip_flop_pass"' "$(EV "$repo2")"))"
[ -n "$(cat "$(TD "$repo2")/.commit-sha" 2>/dev/null)" ] && [ "$(tip "$repo2")" != "$pre_tip2" ] \
  && ok "2h. GREEN: a NEW commit was delivered and landed" \
  || bad "2h. nothing landed from the re-dispatch"
relanded2="$(cat "$(TD "$repo2")/.commit-sha" 2>/dev/null)"
has_mul "$repo2" && [ -n "$relanded2" ] && [ "$relanded2" != "$landed2" ] \
  && ok "2i. GREEN: the work is back on the branch, carried by a NEW commit" \
  || bad "2i. the work did not come back on a new commit (relanded=$relanded2 original=$landed2)"
! grep -q '"awaitingHuman": true' "$(MD "$repo2")/state.json" \
  && ok "2j. GREEN: the mission did NOT park" \
  || bad "2j. the mission parked anyway"

# =============================================================================
echo "== 3. CONTROL — a ticket that never committed behaves EXACTLY as today =="
# =============================================================================
repo3="$(new_repo)"; sd3="$(new_stub_dir mul)"
before3="$(tip "$repo3")"
unland "$repo3"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK none' \
  && ok "3a. with no recorded commit the unland is a NO-OP and says so" \
  || bad "3a. unland rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
[ "$(tip "$repo3")" = "$before3" ] \
  && ok "3b. the mission branch was not touched" \
  || bad "3b. the branch tip moved"
[ ! -e "$(TD "$repo3")/unlanded.jsonl" ] \
  && ok "3c. no unland record was written for a ticket that landed nothing" \
  || bad "3c. an unland record was invented"
run_ticket "$repo3" "$sd3"
[ "$RC" -eq 0 ] && [ "$(tip "$repo3")" != "$before3" ] && has_mul "$repo3" \
  && ok "3d. a first build after a no-op unland is unchanged — green and landed" \
  || bad "3d. first build changed (rc=$RC, tip=$(tip "$repo3"))"

# =============================================================================
echo "== 4. CONTROL — a ticket owning MORE THAN ONE landed commit loses none =="
# =============================================================================
# The 2026-07-27 fix ("stop a multi-session ticket losing every commit but its
# last") must hold from BOTH sides: the unland has to take ALL of the ticket's
# landed commits off, and the rebuild has to put ALL of its cumulative work back.
# Built with real git so the recorded range really is two commits.
repo4="$(new_repo)"
( cd "$repo4" && git_q worktree add -q "$TMPROOT/land4" lcars/m1 )
base4="$(tip "$repo4")"
( cd "$TMPROOT/land4" \
  && printf 'exports.add = (a, b) => a + b;\nexports.mul = (a, b) => a * b;\n' > src/calc.js \
  && git_q add -A && git_q commit -qm "session 1: mul" \
  && printf 'exports.sq = (a) => a * a;\n' >> src/calc.js \
  && git_q add -A && git_q commit -qm "session 2: sq" )
sha4="$( cd "$TMPROOT/land4" && git_q rev-parse HEAD )"
( cd "$repo4" && git_q worktree remove --force "$TMPROOT/land4" )
printf '%s\n' "$base4" > "$(TD "$repo4")/.commit-base"
printf '%s\n' "$sha4"  > "$(TD "$repo4")/.commit-sha"
range4="$( cd "$repo4" && git_q rev-list --count "$sha4" "^$base4" )"
[ "$range4" = 2 ] \
  && ok "4-pre. the ticket owns TWO landed commits" \
  || bad "4-pre. the ticket owns $range4 commit(s), wanted 2"
has_mul "$repo4" && has_sq "$repo4" \
  && ok "4-pre. both sessions' work is on the mission branch" \
  || bad "4-pre. the fixture's work is not all on the branch"
unland "$repo4"
[ "$UNRC" -eq 0 ] \
  && ok "4a. the unland succeeded on a multi-commit ticket" \
  || bad "4a. unland rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
! has_mul "$repo4" && ! has_sq "$repo4" \
  && ok "4b. EVERY one of the ticket's commits came off — not just its last" \
  || bad "4b. work from one of the sessions is still on the branch (mul=$(has_mul "$repo4" && echo yes || echo no) sq=$(has_sq "$repo4" && echo yes || echo no))"
( cd "$repo4" && git_q merge-base --is-ancestor "$sha4" lcars/m1 ) \
  && ok "4c. both commits are still reachable in history" \
  || bad "4c. the commits fell out of history"
# ...and a re-dispatch puts the CUMULATIVE work back, not just one session's.
sd4="$(new_stub_dir mul+sq)"
redispatch_clear "$repo4"
run_ticket "$repo4" "$sd4" LCARS_SELFHEAL_FEEDBACK="suite t-000 regressed"
relanded4="$(cat "$(TD "$repo4")/.commit-sha" 2>/dev/null)"
[ "$RC" -eq 0 ] && has_mul "$repo4" && has_sq "$repo4" \
  && [ -n "$relanded4" ] && [ "$relanded4" != "$sha4" ] \
  && ok "4d. the rebuild re-landed the ticket's CUMULATIVE work on a NEW commit" \
  || bad "4d. the rebuild lost work (rc=$RC, relanded=$relanded4): $(printf '%s' "$OUT" | tail -5)"

# =============================================================================
echo "== 5. CONTROL — a commit that is NOT on the mission branch is left alone =="
# =============================================================================
# This is `rebuild_ticket_on_tip`'s shape: the concurrent build's commit could
# not cherry-pick, so it is a detached object the branch never took. There is
# nothing to take off, and the unland must not invent a revert.
repo5="$(new_repo)"
base5="$(tip "$repo5")"
( cd "$repo5" && git_q worktree add -q --detach "$TMPROOT/det5" lcars/m1 )
( cd "$TMPROOT/det5" && printf 'exports.orphan = 1;\n' >> src/calc.js \
  && git_q add -A && git_q commit -qm "never landed" )
sha5="$( cd "$TMPROOT/det5" && git_q rev-parse HEAD )"
( cd "$repo5" && git_q worktree remove --force "$TMPROOT/det5" )
printf '%s\n' "$base5" > "$(TD "$repo5")/.commit-base"
printf '%s\n' "$sha5"  > "$(TD "$repo5")/.commit-sha"
unland "$repo5"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK absent' \
  && ok "5a. a commit the branch never took is reported ABSENT, not reverted" \
  || bad "5a. unland rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
[ "$(tip "$repo5")" = "$base5" ] \
  && ok "5b. the mission branch tip was not touched" \
  || bad "5b. the branch tip moved to $(tip "$repo5")"

# =============================================================================
echo "== 6. ABLATION — neuter the cure and the deadlock comes back =="
# =============================================================================
# LCARS_ABLATE_UNLAND=1 makes unland_ticket_commit return without taking the
# commit off, i.e. exactly the pre-cure behaviour. If this section does not go
# back to red, this suite is not measuring the cure.
repo6="$(new_repo)"; sd6="$(new_stub_dir mul)"
run_ticket "$repo6" "$sd6"
[ "$RC" -eq 0 ] \
  && ok "6-pre. the first build went green" \
  || bad "6-pre. first build failed (rc=$RC)"
landed6="$(cat "$(TD "$repo6")/.commit-sha" 2>/dev/null)"
tip6="$(tip "$repo6")"
unland "$repo6" LCARS_ABLATE_UNLAND=1
has_mul "$repo6" && [ "$(tip "$repo6")" = "$tip6" ] \
  && ok "6a. ablated: the work is still at the tip" \
  || bad "6a. the ablation did not neuter the unland"
redispatch_clear "$repo6"
run_ticket "$repo6" "$sd6" LCARS_SELFHEAL_FEEDBACK="suite t-000 regressed"
base6="$(cat "$(TD "$repo6")/.commit-base" 2>/dev/null)"
[ "$base6" = "$landed6" ] && tree_has "$repo6" "$base6" mul \
  && ok "6b. ablated: the proof parent is the ticket's own commit AGAIN" \
  || bad "6b. ablation did not restore the bad proof parent (base=$base6 landed=$landed6)"
# implement-ticket EXITS 0 on a park (it parks, it never dies), so the signal is
# "delivered nothing, bounced the cap, parked" — never the exit code.
[ -z "$(cat "$(TD "$repo6")/.commit-sha" 2>/dev/null)" ] \
  && [ "$(tip "$repo6")" = "$tip6" ] \
  && [ "$(grep -c '"type":"ticket_gate_bounce"' "$(EV "$repo6")")" -ge 3 ] \
  && grep -q '"awaitingHuman": true' "$(MD "$repo6")/state.json" \
  && ok "6c. ablated: the re-dispatch bounces the whole cap, delivers nothing, parks" \
  || bad "6c. ablation did not restore the deadlock (rc=$RC, tip=$(tip "$repo6"), bounces=$(grep -c '"type":"ticket_gate_bounce"' "$(EV "$repo6")"))"

# =============================================================================
echo "== 7. WIRING — the regression re-dispatch calls the cure before it clears =="
# =============================================================================
# ⚠ THIS CHECK IS STATIC, AND SAYS SO. Sections 1-6 drive the cure through real
# repositories, but they fire it the way the test hook does. The one thing they
# cannot reach is the self-heal loop's OWN call site, because
# tests/selfheal-rounds.test.sh — the only suite that drives `selfheal_loop` —
# is dark at ba4b5a55 (its tickets never deliver a .commit-sha, so 120 of its
# checks are vacuous). Until that rig is repaired, this reads the source: the
# re-dispatch must take the commit off BEFORE it deletes the records, because
# unland_ticket_commit reads those very files to learn what to take off.
WINDOW="$(awk '/Re-dispatch ONLY the regressing/,/rm -f .*\.commit-sha/' "$ROOT/skills/lcars-run/run.sh")"
printf '%s' "$WINDOW" | grep -q 'unland_ticket_commit "$branch" "$regressor"' \
  && ok "7a. the self-heal re-dispatch calls unland_ticket_commit" \
  || bad "7a. the re-dispatch does NOT call the cure"
W_CURE="$(printf '%s' "$WINDOW" | grep -n 'unland_ticket_commit "$branch" "$regressor"' | head -1 | cut -d: -f1)"
W_RM="$(printf '%s' "$WINDOW" | grep -n 'rm -f .*\.commit-sha' | head -1 | cut -d: -f1)"
if [ -n "$W_CURE" ] && [ -n "$W_RM" ] && [ "$W_CURE" -lt "$W_RM" ]; then
  ok "7b. it calls it BEFORE deleting the records it has to read (line $W_CURE before $W_RM)"
else
  bad "7b. the records are deleted before the cure can read them (cure=$W_CURE rm=$W_RM)"
fi

printf '%s' "$WINDOW" | grep -q 'selfheal_unland_failed' \
  && ok "7c. a refusal to un-land stops the round instead of dispatching into the dead gate" \
  || bad "7c. an un-land refusal is not handled at the call site"

# =============================================================================
echo "== 8. FIX ROUND 1 / D1 — a ticket that landed TWICE is never half-reverted =="
# =============================================================================
# MEASURED BY THE S474 TESTER. `_replay_ticket_commit_locked` rewrites
# `.commit-base` on EVERY successful landing, so the recorded range can only ever
# describe the MOST RECENT landing. A ticket that landed twice therefore records
# sha=run2 / base=run1, and reverting "the range" takes run 2 off and leaves run
# 1 — INCLUDING ITS TEST FILE — at the tip, under `UNLAND-OK reverted`. That
# restores the very deadlock S474 cures, with a success report over it.
# Built through REAL landings: two `implement-ticket` runs that each deliver
# genuinely new work, so both really land and the ledger really has two entries.
repo8="$(new_repo)"; sd8="$(new_stub_dir mul sq)"
run_ticket "$repo8" "$sd8"
[ "$RC" -eq 0 ] \
  && ok "8-pre. landing 1 went green" \
  || bad "8-pre. landing 1 failed (rc=$RC): $(printf '%s' "$OUT" | tail -3)"
first8="$(cat "$(TD "$repo8")/.commit-sha" 2>/dev/null)"
redispatch_clear "$repo8"
run_ticket "$repo8" "$sd8" LCARS_SELFHEAL_FEEDBACK="suite t-000 regressed"
second8="$(cat "$(TD "$repo8")/.commit-sha" 2>/dev/null)"
base8="$(cat "$(TD "$repo8")/.commit-base" 2>/dev/null)"
[ -n "$first8" ] && [ -n "$second8" ] && [ "$first8" != "$second8" ] \
  && ( cd "$repo8" && git_q merge-base --is-ancestor "$first8" lcars/m1 ) \
  && ok "8-pre. the ticket really landed TWICE ($first8 then $second8)" \
  || bad "8-pre. the two-landing state was not reached (first=$first8 second=$second8): $(printf '%s' "$OUT" | tail -3)"
[ "$base8" = "$first8" ] \
  && ok "8-pre. the records name ONLY the last landing (base=run 1's commit)" \
  || bad "8-pre. base=$base8, expected run 1's commit $first8"
[ "$( cd "$repo8" && git_q rev-list --count "$second8" "^$base8" )" = 1 ] \
  && ok "8-pre. so the recorded range is ONE commit — it cannot span both landings" \
  || bad "8-pre. the recorded range is not one commit"
tip8="$(tip "$repo8")"
unland "$repo8"
[ "$UNRC" -ne 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-ERR' \
  && ok "8a. D1: the un-land REFUSES instead of reporting success over a half-revert" \
  || bad "8a. un-land rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
printf '%s' "$UNOUT" | grep -q "${first8:0:7}" \
  && ok "8b. D1: the refusal NAMES the earlier landed commit it will not guess about" \
  || bad "8b. the refusal does not name $first8: $(printf '%s' "$UNOUT" | tail -3)"
has_mul "$repo8" && has_sq "$repo8" && [ "$(tip "$repo8")" = "$tip8" ] \
  && ok "8c. D1: nothing was taken off and the branch tip never moved" \
  || bad "8c. the branch was changed by a refused un-land"
[ ! -e "$(TD "$repo8")/unlanded.jsonl" ] \
  && ok "8d. D1: no unlanded.jsonl record claims a revert that did not happen" \
  || bad "8d. a refused un-land still wrote a record: $(cat "$(TD "$repo8")/unlanded.jsonl")"

# =============================================================================
echo "== 9. FIX ROUND 1 / D1 GUARD — the NORMAL second self-heal round still works =="
# =============================================================================
# The D1 refusal must fire ONLY on work still standing at the tip. The ordinary
# self-heal shape lands, un-lands, re-lands and un-lands AGAIN — the ledger has
# two landings there too, but the first was already taken off, so refusing it
# would break the cure itself on round 2. This is the over-refusal guard.
repo9="$(new_repo)"; sd9="$(new_stub_dir mul)"
run_ticket "$repo9" "$sd9"
unland "$repo9"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK reverted' \
  && ok "9a. round 1 un-land succeeded" \
  || bad "9a. round 1 un-land rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
redispatch_clear "$repo9"
run_ticket "$repo9" "$sd9" LCARS_SELFHEAL_FEEDBACK="suite t-000 regressed"
[ "$RC" -eq 0 ] && has_mul "$repo9" \
  && ok "9b. the re-dispatch re-landed the ticket's work (ledger now has 2 landings)" \
  || bad "9b. the re-dispatch did not re-land (rc=$RC): $(printf '%s' "$OUT" | tail -3)"
unland "$repo9"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK reverted' \
  && ok "9c. round 2 un-land is NOT refused — the earlier landing was already off" \
  || bad "9c. the D1 check over-refuses the normal second round: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
! has_mul "$repo9" \
  && ok "9d. and round 2 really took the work off the tip" \
  || bad "9d. the work is still at the tip after round 2"

# =============================================================================
echo "== 10. FIX ROUND 1 / D3 — a repeated un-land is idempotent in its RECORD =="
# =============================================================================
# A revert leaves the original commit reachable, so `merge-base --is-ancestor`
# stays TRUE after a successful un-land: "already taken off" was indistinguishable
# from "landed". Asked twice (the crash / failed-`rm` window) the old code made a
# SECOND EMPTY revert commit and a second record line for the same commit.
repo10="$(new_repo)"; sd10="$(new_stub_dir mul)"
run_ticket "$repo10" "$sd10"
unland "$repo10"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK reverted' \
  && ok "10-pre. the first un-land reverted" \
  || bad "10-pre. first un-land rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
tip10="$(tip "$repo10")"
lines10="$(wc -l < "$(TD "$repo10")/unlanded.jsonl" | tr -d ' ')"
unland "$repo10"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -qE 'UNLAND-OK (absent|none)' \
  && ok "10a. D3: the second un-land reports it is already off, not a fresh revert" \
  || bad "10a. second un-land rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
[ "$(tip "$repo10")" = "$tip10" ] \
  && ok "10b. D3: no second (empty) revert commit was put on the mission branch" \
  || bad "10b. the tip moved to $(tip "$repo10") — an empty revert was committed"
[ "$(wc -l < "$(TD "$repo10")/unlanded.jsonl" | tr -d ' ')" = "$lines10" ] \
  && ok "10c. D3: no second record line claiming the same commit was reverted again" \
  || bad "10c. unlanded.jsonl grew from $lines10 to $(wc -l < "$(TD "$repo10")/unlanded.jsonl" | tr -d ' ') lines"
! has_mul "$repo10" \
  && ok "10d. D3: and the TREE is still correct (the work is off)" \
  || bad "10d. the work came back"
# 10e — the RECORD half on its own. An un-land that is already done must not need
# a landing worktree at all, so a repeat call still answers "already off" while
# something ELSE holds the mission branch. Without the recorded-un-land check the
# repeat call tries to cut the landing tree, cannot, and refuses — costing the
# self-heal a round over work that was already taken off.
( cd "$repo10" && git_q worktree add -q "$TMPROOT/hold10" lcars/m1 ) 2>/dev/null
unland "$repo10"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -qE 'UNLAND-OK (absent|none)' \
  && ok "10e. D3: an already-done un-land answers from its RECORD, with the branch held" \
  || bad "10e. a repeat un-land failed while the branch was held: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
( cd "$repo10" && git_q worktree remove --force "$TMPROOT/hold10" ) 2>/dev/null
# 10f — the TREE half on its own. The crash window where the revert commit landed
# but the record never got written: there is nothing to read, so the TREE has to
# decide, and an empty inverse must not become an empty revert commit.
rm -f "$(TD "$repo10")/unlanded.jsonl"
tip10f="$(tip "$repo10")"
unland "$repo10"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -qE 'UNLAND-OK (absent|none)' \
  && [ "$(tip "$repo10")" = "$tip10f" ] && [ ! -e "$(TD "$repo10")/unlanded.jsonl" ] \
  && ok "10f. D3: with the record LOST, the tree still says it is off — no empty revert" \
  || bad "10f. a lost record produced a fresh revert: rc=$UNRC tip moved=$([ "$(tip "$repo10")" = "$tip10f" ] && echo no || echo yes) out=$(printf '%s' "$UNOUT" | tail -3)"

# =============================================================================
echo "== 11. FIX ROUND 1 / D2 — orphaned sibling work is RECORDED, never silent =="
# =============================================================================
# t-001 lands src/core.js; t-002 then lands src/use.js importing it. Un-landing
# t-001 deletes core.js and leaves use.js importing a file that is gone: the next
# full-suite gate blames t-002, which did nothing wrong, and the mission branch is
# left not building. Refusing every such un-land would block legitimate ones — so
# the requirement is that it is recorded and VISIBLE, not that it is blocked.
repo11="$(new_repo)"
base11="$(tip "$repo11")"
( cd "$repo11" && git_q worktree add -q "$TMPROOT/land11" lcars/m1 )
( cd "$TMPROOT/land11" && printf 'exports.core = 1;\n' > src/core.js \
  && git_q add -A && git_q commit -qm "t-001: core" )
sha11="$( cd "$TMPROOT/land11" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land11" && printf 'const { core } = require("./core.js");\nexports.use = core;\n' > src/use.js \
  && git_q add -A && git_q commit -qm "t-002: use" )
( cd "$repo11" && git_q worktree remove --force "$TMPROOT/land11" )
printf '%s\n' "$base11" > "$(TD "$repo11")/.commit-base"
printf '%s\n' "$sha11"  > "$(TD "$repo11")/.commit-sha"
unland "$repo11"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK reverted' \
  && ok "11-pre. the un-land itself still goes through (legitimate ones are not blocked)" \
  || bad "11-pre. un-land rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
printf '%s' "$UNOUT" | grep -q 'UNLAND-WARN' \
  && printf '%s' "$UNOUT" | grep -q 'src/use.js' \
  && ok "11a. D2: the orphaned sibling file is named on the way out, not silently" \
  || bad "11a. no visible warning naming src/use.js: $(printf '%s' "$UNOUT" | tail -3)"
grep -q 'orphanRisk' "$(TD "$repo11")/unlanded.jsonl" \
  && grep -q 'src/use.js' "$(TD "$repo11")/unlanded.jsonl" \
  && ok "11b. D2: and it is RECORDED in unlanded.jsonl for the next reader" \
  || bad "11b. unlanded.jsonl has no orphanRisk record: $(cat "$(TD "$repo11")/unlanded.jsonl")"
( cd "$repo11" && git_q log -1 --format=%B lcars/m1 | grep -qi 'orphan' ) \
  && ok "11c. D2: the revert commit on the branch says so too" \
  || bad "11c. the revert commit message does not mention the orphan risk"
# ...and a revert that orphans NOTHING must stay quiet (no cry-wolf).
repo11b="$(new_repo)"; sd11b="$(new_stub_dir mul)"
run_ticket "$repo11b" "$sd11b"
unland "$repo11b"
# (the orphanRisk key is always recorded — a reader must be able to tell "nothing
# was orphaned" from "nobody looked" — so the control is that it is EMPTY.)
[ "$UNRC" -eq 0 ] && ! printf '%s' "$UNOUT" | grep -q 'UNLAND-WARN' \
  && grep -q '"orphanRisk":\[\]' "$(TD "$repo11b")/unlanded.jsonl" \
  && ok "11d. D2: an un-land that orphans nothing warns about nothing" \
  || bad "11d. a clean un-land cried wolf: $(printf '%s' "$UNOUT" | tail -3); record=$(cat "$(TD "$repo11b")/unlanded.jsonl")"

# =============================================================================
echo "== 12. FIX ROUND 1 / D4 — a refusal reads as English, not a Python traceback =="
# =============================================================================
# With a NON-worktree missions/<id>/landing/ directory in the way, the refusal is
# correct and the file is preserved — but the captain was shown a
# `CalledProcessError` repr ("Command '[...rev-parse, --show-toplevel]' returned
# non-zero exit status 128"). Surfacing fixed on THIS path only; worktree-owner.py
# is NOT refactored.
repo12="$(new_repo)"; sd12="$(new_stub_dir mul)"
run_ticket "$repo12" "$sd12"
tip12="$(tip "$repo12")"
mkdir -p "$(MD "$repo12")/landing"
printf 'the captain left this here\n' > "$(MD "$repo12")/landing/keepme.txt"
unland "$repo12"
[ "$UNRC" -ne 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-ERR' \
  && ok "12-pre. the un-land still REFUSES an unowned landing target" \
  || bad "12-pre. un-land rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
[ -f "$(MD "$repo12")/landing/keepme.txt" ] \
  && ok "12-pre. the unowned directory is preserved for inspection" \
  || bad "12-pre. the unowned directory was discarded"
! printf '%s' "$UNOUT" | grep -qiE 'returned non-zero exit status|CalledProcessError|Traceback|rev-parse' \
  && ok "12a. D4: no Python exception repr reaches the captain" \
  || bad "12a. a raw exception repr is still printed: $(printf '%s' "$UNOUT" | tail -3)"
printf '%s' "$UNOUT" | grep -q "$(MD "$repo12")/landing" \
  && ok "12b. D4: the refusal still names the path the captain has to clear" \
  || bad "12b. the refusal does not name the landing path"
[ "$(tip "$repo12")" = "$tip12" ] \
  && ok "12c. D4: and the refusal changed nothing on the mission branch" \
  || bad "12c. the branch tip moved on a refusal"

# =============================================================================
echo "== 13. FIX ROUND 2 / NEW-A — the D1 guard FAILS CLOSED on a ledger it cannot read =="
# =============================================================================
# MEASURED BY THE S474 TESTER, then verified at source. The WHOLE-LEDGER
# `rev-list` failed closed, but the PER-ENTRY one did not: its result was read
# through a here-string, which DISCARDS the command substitution's exit status,
# so an entry whose range could not be computed silently contributed nothing —
# and a malformed line was silently `continue`d. Either way the D1 check saw an
# empty "outside the range" list and the un-land reported `UNLAND-OK reverted`
# over a half-revert: D1's exact failure mode, restored through the guard built
# to prevent it. Reproduced the way the tester did — by CORRUPTING A REAL LEDGER
# ENTRY and by TRUNCATING A LINE on a rig that really landed twice, not by a mock.
# EACH PROBE GETS ITS OWN RIG. A corruption that the PRE-CURE code answers with a
# wrong `UNLAND-OK reverted` would mutate a shared rig and make the next probe
# measure the previous one's damage instead of its own cure — so the two-landing
# state is built once and then COPIED, and each copy is corrupted differently.
repo13="$(new_repo)"; sd13="$(new_stub_dir mul sq)"
run_ticket "$repo13" "$sd13"
first13="$(cat "$(TD "$repo13")/.commit-sha" 2>/dev/null)"
redispatch_clear "$repo13"
run_ticket "$repo13" "$sd13" LCARS_SELFHEAL_FEEDBACK="suite t-000 regressed"
second13="$(cat "$(TD "$repo13")/.commit-sha" 2>/dev/null)"
[ -n "$first13" ] && [ -n "$second13" ] && [ "$first13" != "$second13" ] \
  && [ "$(wc -l < "$(TD "$repo13")/landed.jsonl" | tr -d ' ')" = 2 ] \
  && ok "13-pre. a real two-landing rig with a real two-line landing ledger" \
  || bad "13-pre. the rig was not reached (first=$first13 second=$second13 ledger=$(cat "$(TD "$repo13")/landed.jsonl" 2>/dev/null))"
cp "$(TD "$repo13")/landed.jsonl" "$TMPROOT/ledger13.good"
clone_rig() { # → echoes a fresh copy of repo13 in exactly that two-landing state
  local c; c="$(mktemp -d "$TMPROOT/rig13.XXXX")"
  cp -R "$repo13/." "$c/" && ( cd "$c" && git_q worktree prune >/dev/null 2>&1 )
  echo "$c"
}
r13a="$(clone_rig)"; r13b="$(clone_rig)"; r13c="$(clone_rig)"; r13d="$(clone_rig)"
[ -s "$(TD "$r13a")/landed.jsonl" ] && has_mul "$r13a" \
  && ok "13-pre. the rig copies carry the same two-landing state" \
  || bad "13-pre. the rig copy is not usable"

# 13a — A PRUNED / GC'd / REWRITTEN BASE. The first entry's "base" is rewritten to
# a well-formed but NON-EXISTENT sha, exactly what a pruned base or a partial
# write leaves behind. The per-entry `rev-list` then fails.
tip13a="$(tip "$r13a")"
sed '1s/"base":"[0-9a-f]*"/"base":"0000000000000000000000000000000000000001"/' \
  "$TMPROOT/ledger13.good" > "$(TD "$r13a")/landed.jsonl"
grep -q '0000000000000000000000000000000000000001' "$(TD "$r13a")/landed.jsonl" \
  && ok "13a-pre. the first ledger entry now names a base this repo does not have" \
  || bad "13a-pre. the ledger was not corrupted: $(cat "$(TD "$r13a")/landed.jsonl")"
unland "$r13a"
[ "$UNRC" -ne 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-ERR' \
  && ok "13a. NEW-A: an unreadable ledger ENTRY refuses — it is not silently skipped" \
  || bad "13a. un-land rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
printf '%s' "$UNOUT" | grep -q '0000000000000000000000000000000000000001' \
  && ok "13a2. NEW-A: and the refusal NAMES what could not be read" \
  || bad "13a2. the refusal does not name the unreadable base: $(printf '%s' "$UNOUT" | tail -3)"
has_mul "$r13a" && [ "$(tip "$r13a")" = "$tip13a" ] && [ ! -e "$(TD "$r13a")/unlanded.jsonl" ] \
  && ok "13a3. NEW-A: nothing came off, the tip never moved, no record was written" \
  || bad "13a3. a refused un-land changed the branch (tip=$(tip "$r13a"))"

# 13b — A TRUNCATED EARLIER ENTRY (a crash mid-append, or a hand edit). Cut
# before the entry's "sha", so the field the guard has to read is simply absent.
tip13b="$(tip "$r13b")"
{ head -1 "$TMPROOT/ledger13.good" | sed 's/,"sha".*$//'; tail -1 "$TMPROOT/ledger13.good"; } > "$(TD "$r13b")/landed.jsonl"
! grep -q '"sha"' <(head -1 "$(TD "$r13b")/landed.jsonl") \
  && ok "13b-pre. the first ledger entry is truncated before its \"sha\"" \
  || bad "13b-pre. the truncation did not take: $(head -1 "$(TD "$r13b")/landed.jsonl")"
unland "$r13b"
[ "$UNRC" -ne 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-ERR' \
  && ok "13b. NEW-A: a truncated ledger line refuses instead of contributing nothing" \
  || bad "13b. un-land rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
has_mul "$r13b" && [ "$(tip "$r13b")" = "$tip13b" ] \
  && ok "13b2. NEW-A: and the branch was left alone" \
  || bad "13b2. the branch changed on a refusal"

# 13c — A TRUNCATED FINAL LINE, with no trailing newline: the crash-mid-append
# shape. `read` drops such a line entirely, so the guard never even sees it.
{ head -1 "$TMPROOT/ledger13.good"; printf '%s' "$(tail -1 "$TMPROOT/ledger13.good" | cut -c1-45)"; } > "$(TD "$r13c")/landed.jsonl"
unland "$r13c"
[ "$UNRC" -ne 0 ] && printf '%s' "$UNOUT" | grep -qi 'truncated or malformed' \
  && ok "13c. NEW-A: a truncated FINAL line is SEEN and named, not dropped by read" \
  || bad "13c. the truncated final line was not named: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"

# 13d — AND THE REAL CHECK IS STILL THERE. With the ledger restored intact the
# refusal is D1's own, naming the earlier commit — the new strictness did not
# swallow the check it guards, and did not turn into a blanket refusal.
cp "$TMPROOT/ledger13.good" "$(TD "$r13d")/landed.jsonl"
unland "$r13d"
[ "$UNRC" -ne 0 ] && printf '%s' "$UNOUT" | grep -q "${first13:0:7}" \
  && ! printf '%s' "$UNOUT" | grep -qi 'truncated or malformed' \
  && ok "13d. NEW-A: an INTACT ledger still refuses for D1's reason, naming the commit" \
  || bad "13d. the intact-ledger refusal changed shape: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"

# =============================================================================
echo "== 14. FIX ROUND 2 / NEW-B — 'already reverted' is decided from the TREE =="
# =============================================================================
# MEASURED BY THE S474 TESTER. Round 1 lands and is un-landed; the captain then
# performs the recovery THIS CODE'S OWN REVERT COMMIT MESSAGE RECOMMENDS and
# REVERTS THE REVERT, putting the work back on the branch. `_unland_already_reverted`
# asked whether the REVERT COMMIT was still an ancestor — which stays true
# forever, because reverting a commit does not unmake it — so it answered "already
# taken off" about work demonstrably back at the tip, the ledger scan excluded
# that landing, and the next un-land reported `UNLAND-OK reverted` over a tree
# STILL carrying the ticket's test file. D3's second half already decides from the
# tree one function over; this is the same standard, applied here.
repo14="$(new_repo)"; sd14="$(new_stub_dir mul sq)"
run_ticket "$repo14" "$sd14"
first14="$(cat "$(TD "$repo14")/.commit-sha" 2>/dev/null)"
unland "$repo14"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK reverted' && ! has_mul "$repo14" \
  && ok "14-pre. round 1 landed and was un-landed" \
  || bad "14-pre. round 1 un-land rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
# THE RECOVERY THE REVERT COMMIT MESSAGE RECOMMENDS, performed for real.
( cd "$repo14" && git_q worktree add -q "$TMPROOT/rr14" lcars/m1 )
( cd "$TMPROOT/rr14" && git_q revert --no-edit HEAD >/dev/null 2>&1 )
( cd "$repo14" && git_q worktree remove --force "$TMPROOT/rr14" )
has_mul "$repo14" && ( cd "$repo14" && git_q cat-file -e lcars/m1:src/calc.test.js 2>/dev/null ) \
  && ok "14-pre. reverting the revert put the work — and its TEST FILE — back on the branch" \
  || bad "14-pre. the revert-the-revert did not restore the work"
redispatch_clear "$repo14"
run_ticket "$repo14" "$sd14" LCARS_SELFHEAL_FEEDBACK="suite t-000 regressed"
second14="$(cat "$(TD "$repo14")/.commit-sha" 2>/dev/null)"
[ -n "$second14" ] && [ "$second14" != "$first14" ] \
  && ok "14-pre. the ticket landed again, so the ledger now has two landings" \
  || bad "14-pre. the second landing never happened (rc=$RC): $(printf '%s' "$OUT" | tail -3)"
tip14="$(tip "$repo14")"
lines14="$(wc -l < "$(TD "$repo14")/unlanded.jsonl" 2>/dev/null | tr -d ' ')"
unland "$repo14"
[ "$UNRC" -ne 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-ERR' \
  && ok "14a. NEW-B: the un-land REFUSES — the recorded revert's ancestry no longer excuses it" \
  || bad "14a. un-land rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
printf '%s' "$UNOUT" | grep -q 'src/calc.test.js' \
  && ok "14b. NEW-B: and it names the SURVIVING path — the test file that makes the parent fatal" \
  || bad "14b. the refusal does not name the surviving file: $(printf '%s' "$UNOUT" | tail -3)"
has_mul "$repo14" && ( cd "$repo14" && git_q cat-file -e lcars/m1:src/calc.test.js 2>/dev/null ) \
  && [ "$(tip "$repo14")" = "$tip14" ] \
  && ok "14c. NEW-B: the refusal changed nothing — no half-revert reached the branch" \
  || bad "14c. the branch changed on a refusal (tip=$(tip "$repo14"))"
[ "$(wc -l < "$(TD "$repo14")/unlanded.jsonl" 2>/dev/null | tr -d ' ')" = "$lines14" ] \
  && ok "14d. NEW-B: and no unlanded.jsonl line claims a revert that did not happen" \
  || bad "14d. the record grew from $lines14 to $(wc -l < "$(TD "$repo14")/unlanded.jsonl" | tr -d ' ')"
[ ! -e "$(MD "$repo14")/landing" ] \
  && ok "14d2. NEW-B: and the refusal left no landing worktree behind to block the next one" \
  || bad "14d2. a landing worktree survived the refusal at $(MD "$repo14")/landing"
# 14e/14f — NEW-D. The captain judges this factory on "did I have to worry about
# it running", and a park he cannot clear is the thing he measures. There is no
# operator un-land command (`unland-ticket-test` is a test hook), so the refusal
# has to carry the commands themselves — and they must never need his own
# checkout to hold the mission branch (S399 sovereignty).
printf '%s' "$UNOUT" | grep -q 'worktree add' \
  && printf '%s' "$UNOUT" | grep -q 'revert --no-edit' \
  && printf '%s' "$UNOUT" | grep -q "${first14}" \
  && ok "14e. NEW-D: the refusal carries a RUNNABLE remedy naming the exact commits" \
  || bad "14e. the refusal offers no runnable remedy: $(printf '%s' "$UNOUT" | tail -6)"
printf '%s' "$UNOUT" | grep -q 'never needs your own checkout to hold' \
  && ok "14f. NEW-D: and says plainly it does not need his checkout to hold the branch" \
  || bad "14f. the remedy does not state the sovereignty-safe property"

# =============================================================================
echo "== 15. FIX ROUND 2 / NEW-C — the orphan scan is precise at the root and sees aliases =="
# =============================================================================
# All three rigs measured by the S474 tester. Warning-grade throughout: this
# section asserts WHAT IS NAMED, never that an un-land is blocked. The cry-wolf
# control lives in 11d and must stay green.
# 15a/15b — A ROOT-LEVEL FILE MUST NOT BE GREPPED AS A BARE SUBSTRING. For
# `core.py` the stem collapses to `core`, and the old scan grepped the literal
# substring `core` tree-wide: a sibling reading "The scoreboard is unrelated to
# anything." and one reading "# a hardcore test fixture" were both WARNED about.
# The real bare-module import was caught only by that same accident, so it is now
# matched deliberately.
repo15="$(new_repo)"
base15="$(tip "$repo15")"
( cd "$repo15" && git_q worktree add -q "$TMPROOT/land15" lcars/m1 )
( cd "$TMPROOT/land15" && printf 'core = 1\n' > core.py \
  && git_q add -A && git_q commit -qm "t-001: core.py" )
sha15="$( cd "$TMPROOT/land15" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land15" \
  && printf 'The scoreboard is unrelated to anything.\n' > scoreboard.md \
  && printf '# a hardcore test fixture\n' > hardcore.md \
  && printf 'from core import thing\nprint(thing)\n' > uses_core.py \
  && git_q add -A && git_q commit -qm "t-002: siblings" )
( cd "$repo15" && git_q worktree remove --force "$TMPROOT/land15" )
printf '%s\n' "$base15" > "$(TD "$repo15")/.commit-base"
printf '%s\n' "$sha15"  > "$(TD "$repo15")/.commit-sha"
unland "$repo15"
[ "$UNRC" -eq 0 ] \
  && ! printf '%s' "$UNOUT" | grep -q 'scoreboard.md' \
  && ! printf '%s' "$UNOUT" | grep -q 'hardcore.md' \
  && ok "15a. NEW-C: a root-level stem is no longer a tree-wide substring — no scoreboard, no hardcore" \
  || bad "15a. the bare-stem substring still cries wolf: $(printf '%s' "$UNOUT" | tail -3)"
printf '%s' "$UNOUT" | grep -q 'UNLAND-WARN' && printf '%s' "$UNOUT" | grep -q 'uses_core.py' \
  && ok "15b. NEW-C: and the real bare-module import is named DELIBERATELY, not by accident" \
  || bad "15b. the bare Python import is no longer seen: $(printf '%s' "$UNOUT" | tail -3)"

# 15c — A LEGITIMATE SAME-STEM SIBLING IS NOT AN ORPHAN. t-001 lands
# `src/core.ts`; t-002 lands its OWN `lib/core.ts` plus `lib/use.ts` importing
# `"./core"`, which resolves to `lib/core.ts` and SURVIVES this revert.
repo15b="$(new_repo)"
base15b="$(tip "$repo15b")"
( cd "$repo15b" && git_q worktree add -q "$TMPROOT/land15b" lcars/m1 )
( cd "$TMPROOT/land15b" && printf 'export const core = 1;\n' > src/core.ts \
  && git_q add -A && git_q commit -qm "t-001: src/core.ts" )
sha15b="$( cd "$TMPROOT/land15b" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land15b" && mkdir -p lib \
  && printf 'export const core = 2;\n' > lib/core.ts \
  && printf 'import { core } from "./core";\nexport const use = core;\n' > lib/use.ts \
  && git_q add -A && git_q commit -qm "t-002: lib/core.ts + lib/use.ts" )
( cd "$repo15b" && git_q worktree remove --force "$TMPROOT/land15b" )
printf '%s\n' "$base15b" > "$(TD "$repo15b")/.commit-base"
printf '%s\n' "$sha15b"  > "$(TD "$repo15b")/.commit-sha"
unland "$repo15b"
[ "$UNRC" -eq 0 ] && ! printf '%s' "$UNOUT" | grep -q 'UNLAND-WARN' \
  && grep -q '"orphanRisk":\[\]' "$(TD "$repo15b")/unlanded.jsonl" \
  && ok "15c. NEW-C: a sibling whose './core' resolves to its OWN surviving core is not named" \
  || bad "15c. the same-stem sibling still false-fires: $(printf '%s' "$UNOUT" | tail -3); record=$(cat "$(TD "$repo15b")/unlanded.jsonl")"

# 15d — THE PATH-ALIAS FORM, the most common import style in a real front-end
# repo, was SILENTLY MISSED: `import {core} from "@/core"` matched none of the
# old patterns.
repo15c="$(new_repo)"
base15c="$(tip "$repo15c")"
( cd "$repo15c" && git_q worktree add -q "$TMPROOT/land15c" lcars/m1 )
( cd "$TMPROOT/land15c" && printf 'export const core = 1;\n' > src/core.ts \
  && git_q add -A && git_q commit -qm "t-001: src/core.ts" )
sha15c="$( cd "$TMPROOT/land15c" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land15c" && mkdir -p app \
  && printf 'import { core } from "@/core";\nexport const page = core;\n' > app/page.ts \
  && git_q add -A && git_q commit -qm "t-002: app/page.ts" )
( cd "$repo15c" && git_q worktree remove --force "$TMPROOT/land15c" )
printf '%s\n' "$base15c" > "$(TD "$repo15c")/.commit-base"
printf '%s\n' "$sha15c"  > "$(TD "$repo15c")/.commit-sha"
unland "$repo15c"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-WARN' \
  && printf '%s' "$UNOUT" | grep -q 'app/page.ts' \
  && ok "15d. NEW-C: the '@/' path-alias import is no longer missed in silence" \
  || bad "15d. the alias import is still invisible: $(printf '%s' "$UNOUT" | tail -3)"

# =============================================================================
echo "== 16. FIX ROUND 2 GUARD — the TREE-decided D1 check still does not over-refuse =="
# =============================================================================
# Round 2 moved D1's "did an earlier landing's work survive this revert?" from
# the LEDGER (which excluded any landing whose recorded revert commit was still
# an ancestor — the NEW-B hole) to the POST-REVERT TREE. That is a behaviour
# change on exactly the paths the round-1 tester proved were safe, so it is
# re-proved here on the two shapes most likely to break: THREE CONSECUTIVE
# self-heal rounds (two prior landings in the ledger, both legitimately off) and
# GROWING CUMULATIVE WORK (an earlier landing whose content is a strict SUBSET of
# the one being reverted, so a careless blob comparison would see it "survive").
# Section 9 already covers the plain second round; this carries it to a third.
repo16="$(new_repo)"; sd16="$(new_stub_dir mul mul+sq mul+sq)"
run_ticket "$repo16" "$sd16"
unland "$repo16"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK reverted' \
  && ok "16a. round 1 un-land succeeded" \
  || bad "16a. round 1 un-land rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
redispatch_clear "$repo16"
run_ticket "$repo16" "$sd16" LCARS_SELFHEAL_FEEDBACK="suite t-000 regressed"
[ "$RC" -eq 0 ] && has_mul "$repo16" && has_sq "$repo16" \
  && ok "16b. round 2 re-landed MORE work than round 1 did (cumulative growth)" \
  || bad "16b. round 2 did not re-land (rc=$RC): $(printf '%s' "$OUT" | tail -3)"
unland "$repo16"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK reverted' \
  && ! has_mul "$repo16" && ! has_sq "$repo16" \
  && ok "16c. round 2 un-land is NOT refused, and takes the cumulative work off" \
  || bad "16c. the tree-decided check over-refuses growing cumulative work: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
redispatch_clear "$repo16"
run_ticket "$repo16" "$sd16" LCARS_SELFHEAL_FEEDBACK="suite t-000 regressed again"
[ "$RC" -eq 0 ] && has_mul "$repo16" \
  && [ "$(wc -l < "$(TD "$repo16")/landed.jsonl" | tr -d ' ')" = 3 ] \
  && ok "16d. round 3 re-landed, and the ledger now records THREE landings" \
  || bad "16d. round 3 did not re-land (rc=$RC, ledger=$(wc -l < "$(TD "$repo16")/landed.jsonl" | tr -d ' ')): $(printf '%s' "$OUT" | tail -3)"
unland "$repo16"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK reverted' \
  && ! printf '%s' "$UNOUT" | grep -q 'more than once' \
  && ok "16e. round 3 un-land is NOT refused with TWO prior landings in the ledger" \
  || bad "16e. the third consecutive round is refused: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"
! has_mul "$repo16" && ! has_sq "$repo16" \
  && ok "16f. and round 3 really took the work off the tip" \
  || bad "16f. the work is still at the tip after round 3"


# =============================================================================
echo "== 17. FIX ROUND 3 / NEW-E — a BYTE-IDENTICAL SIBLING is not this ticket's survival =="
# =============================================================================
# MEASURED BY THE S474 TESTER, and the worst class in this codebase: a FALSE
# refusal whose printed remedy then DESTROYED the blameless sibling's committed
# file. t-001 landed `config.json`; it was un-landed; t-002 then landed its OWN
# `config.json` with BYTE-IDENTICAL content plus a file of its own; t-001
# re-landed. `_unland_survivors` compared blob-for-blob with NO authorship check,
# so t-002's identical bytes read as t-001's surviving work: a parked mission —
# and following the three remedy commands verbatim deleted t-002's `config.json`
# while t-002's records still said its commit was on the branch.
# Built by hand the way the tester built it (sections 15's style), because the
# shape needs a sibling ticket's landing BETWEEN two of this ticket's own.
# AUTHORSHIP COMES FROM THE BRANCH: every landed ticket commit carries the
# `lcars(<mission>) <ticket>: ` subject prefix commit_ticket writes, so the
# fixture commits carry the real prefixes and nothing is mocked.
repo17="$(new_repo)"
base17="$(tip "$repo17")"
( cd "$repo17" && git_q worktree add -q "$TMPROOT/land17" lcars/m1 )
( cd "$TMPROOT/land17" && printf 'export const one = 1;\n' > src/one.ts \
  && printf '{ "shared": true }\n' > config.json \
  && git_q add -A && git_q commit -qm "lcars(m1) t-001: land one.ts and config.json" )
a17="$( cd "$TMPROOT/land17" && git_q rev-parse HEAD )"
# The un-land of landing 1, written exactly as LCARS writes it.
( cd "$TMPROOT/land17" && git_q revert --no-edit --no-commit "$a17" >/dev/null 2>&1 \
  && git_q commit -qm "lcars: take ticket t-001's commit(s) off lcars/m1 for re-dispatch" )
# t-002 lands its OWN config.json with BYTE-IDENTICAL content, plus its own file.
( cd "$TMPROOT/land17" && git_q checkout "$a17" -- config.json \
  && printf 'export const sib = 2;\n' > src/sib.ts \
  && git_q add -A && git_q commit -qm "lcars(m1) t-002: land config.json and sib.ts" )
b17="$( cd "$TMPROOT/land17" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land17" && printf 'export const two = 2;\n' > src/two.ts \
  && git_q add -A && git_q commit -qm "lcars(m1) t-001: land two.ts" )
c17="$( cd "$TMPROOT/land17" && git_q rev-parse HEAD )"
( cd "$repo17" && git_q worktree remove --force "$TMPROOT/land17" )
printf '%s\n' "$b17" > "$(TD "$repo17")/.commit-base"
printf '%s\n' "$c17" > "$(TD "$repo17")/.commit-sha"
{ printf '{"ticket":"t-001","branch":"lcars/m1","base":"%s","sha":"%s","at":"2026-12-27T00:00:00Z"}\n' "$base17" "$a17"
  printf '{"ticket":"t-001","branch":"lcars/m1","base":"%s","sha":"%s","at":"2026-12-27T00:01:00Z"}\n' "$b17" "$c17"
} > "$(TD "$repo17")/landed.jsonl"
cfgblob17="$( cd "$repo17" && git_q rev-parse "lcars/m1:config.json" )"
[ "$cfgblob17" = "$( cd "$repo17" && git_q rev-parse "$a17:config.json" )" ] \
  && [ "$( cd "$repo17" && git_q rev-list -1 lcars/m1 -- config.json )" = "$b17" ] \
  && ok "17-pre. config.json at the tip is BYTE-IDENTICAL to t-001's, and t-002 wrote it last" \
  || bad "17-pre. the byte-identical sibling rig was not built (blob=$cfgblob17 last=$( cd "$repo17" && git_q rev-list -1 lcars/m1 -- config.json ))"
unland "$repo17"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK reverted' \
  && ok "17a. NEW-E: the byte-identical sibling no longer raises a FALSE refusal" \
  || bad "17a. still a false refusal: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -4)"
( cd "$repo17" && git_q cat-file -e lcars/m1:config.json 2>/dev/null ) \
  && [ "$( cd "$repo17" && git_q rev-parse lcars/m1:config.json )" = "$cfgblob17" ] \
  && ( cd "$repo17" && git_q cat-file -e lcars/m1:src/sib.ts 2>/dev/null ) \
  && ok "17b. NEW-E: and t-002's config.json and sib.ts are untouched at the tip" \
  || bad "17b. the un-land damaged the sibling's work"
! ( cd "$repo17" && git_q cat-file -e lcars/m1:src/two.ts 2>/dev/null ) \
  && ok "17c. NEW-E: the range really came off (two.ts is gone), so this is not a no-op pass" \
  || bad "17c. the un-land did not take the range off"

# 17d/17e/17f — AND THE REMEDY MUST NOT BE ABLE TO DESTROY A SIBLING EITHER. The
# authorship test stops the byte-identical sibling RAISING a refusal, but one
# candidate commit can carry BOTH a genuinely surviving path of its own AND a path
# another ticket now owns. Three landings: landing 1 wrote the shared config
# (un-landed, then re-written byte-identically by t-002), landing 2 wrote the
# ticket's own TEST FILE (never un-landed, so it really does survive), landing 3
# is the recorded range. The refusal is RIGHT here — and the commands it prints
# are then executed VERBATIM and the sibling's file must still be there.
repo17b="$(new_repo)"
base17b="$(tip "$repo17b")"
( cd "$repo17b" && git_q worktree add -q "$TMPROOT/land17b" lcars/m1 )
( cd "$TMPROOT/land17b" && printf 'export const one = 1;\n' > src/one.ts \
  && printf '{ "shared": true }\n' > config.json \
  && git_q add -A && git_q commit -qm "lcars(m1) t-001: land one.ts and config.json" )
a1_17b="$( cd "$TMPROOT/land17b" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land17b" && git_q revert --no-edit --no-commit "$a1_17b" >/dev/null 2>&1 \
  && git_q commit -qm "lcars: take ticket t-001's commit(s) off lcars/m1 for re-dispatch" )
( cd "$TMPROOT/land17b" && git_q checkout "$a1_17b" -- config.json \
  && printf 'export const sib = 2;\n' > src/sib.ts \
  && git_q add -A && git_q commit -qm "lcars(m1) t-002: land config.json and sib.ts" )
b17b="$( cd "$TMPROOT/land17b" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land17b" && printf 'test("own", () => {});\n' > src/own.test.js \
  && printf 'export const two = 2;\n' > src/two.ts \
  && git_q add -A && git_q commit -qm "lcars(m1) t-001: land own.test.js and two.ts" )
a2_17b="$( cd "$TMPROOT/land17b" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land17b" && printf 'export const three = 3;\n' > src/three.ts \
  && git_q add -A && git_q commit -qm "lcars(m1) t-001: land three.ts" )
a3_17b="$( cd "$TMPROOT/land17b" && git_q rev-parse HEAD )"
( cd "$repo17b" && git_q worktree remove --force "$TMPROOT/land17b" )
printf '%s\n' "$a2_17b" > "$(TD "$repo17b")/.commit-base"
printf '%s\n' "$a3_17b" > "$(TD "$repo17b")/.commit-sha"
{ printf '{"ticket":"t-001","branch":"lcars/m1","base":"%s","sha":"%s","at":"2026-12-27T00:00:00Z"}\n' "$base17b" "$a1_17b"
  printf '{"ticket":"t-001","branch":"lcars/m1","base":"%s","sha":"%s","at":"2026-12-27T00:01:00Z"}\n' "$b17b" "$a2_17b"
  printf '{"ticket":"t-001","branch":"lcars/m1","base":"%s","sha":"%s","at":"2026-12-27T00:02:00Z"}\n' "$a2_17b" "$a3_17b"
} > "$(TD "$repo17b")/landed.jsonl"
cfgblob17b="$( cd "$repo17b" && git_q rev-parse "lcars/m1:config.json" )"
unland "$repo17b"
[ "$UNRC" -ne 0 ] && printf '%s' "$UNOUT" | grep -q 'src/own.test.js' \
  && ! printf '%s' "$UNOUT" | grep -q "$a1_17b (still at config.json)" \
  && ok "17d. NEW-E: the refusal is still RAISED for the ticket's own surviving test file" \
  || bad "17d. the authorship test swallowed a real survivor: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -4)"
printf '%s' "$UNOUT" | grep -q 'checkout HEAD -- config.json' \
  && printf '%s' "$UNOUT" | grep -q 'NOT OPTIONAL' \
  && ok "17e. NEW-E: and the printed remedy RESTORES the path another ticket owns" \
  || bad "17e. the remedy does not protect the sibling's file: $(printf '%s' "$UNOUT" | tail -8)"
# FOLLOW IT VERBATIM. Every `git -C ...` line of the remedy, in order, as printed.
printf '%s' "$UNOUT" | sed -n 's/^  \(git -C .*\)$/\1/p' > "$TMPROOT/remedy17b.sh"
[ "$(wc -l < "$TMPROOT/remedy17b.sh" | tr -d ' ')" -ge 4 ] \
  && ok "17e2. the remedy was extracted as runnable command lines" \
  || bad "17e2. no remedy commands could be extracted: $(printf '%s' "$UNOUT" | tail -8)"
( cd "$repo17b" && env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE \
    bash "$TMPROOT/remedy17b.sh" ) >"$TMPROOT/remedy17b.log" 2>&1
remrc17b=$?
( cd "$repo17b" && git_q cat-file -e lcars/m1:config.json 2>/dev/null ) \
  && [ "$( cd "$repo17b" && git_q rev-parse lcars/m1:config.json )" = "$cfgblob17b" ] \
  && ( cd "$repo17b" && git_q cat-file -e lcars/m1:src/sib.ts 2>/dev/null ) \
  && ok "17f. NEW-E: following the remedy VERBATIM left t-002's config.json and sib.ts intact" \
  || bad "17f. the remedy DESTROYED the sibling's work (rc=$remrc17b): $(tail -5 "$TMPROOT/remedy17b.log")"
! ( cd "$repo17b" && git_q cat-file -e lcars/m1:src/own.test.js 2>/dev/null ) \
  && ok "17g. NEW-E: and it still did its job — the ticket's own test file came off" \
  || bad "17g. the protected remedy no longer clears the ticket's own work"
unland "$repo17b"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK' \
  && ok "17h. NEW-E: and the follow-up un-land then succeeds — the park is cleared" \
  || bad "17h. the mission is still parked after the remedy: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"

# =============================================================================
echo "== 18. FIX ROUND 3 / NEW-F — a landing whose whole contribution was a DELETION =="
# =============================================================================
# MEASURED BY THE S474 TESTER. t-001's first landing ONLY deleted a file; it
# landed a second time adding one. `_unland_survivors` consulted only paths the
# candidate WROTE, so a deletion had no blob to match and the landing was
# INVISIBLE: `UNLAND-OK reverted` over a tree in which landing 1's deletion was
# still in force, and the fresh worktree then showed the file already absent at
# the ticket's own proof parent — so a re-dispatched worker told to delete it has
# an EMPTY DIFF. Narrower than D1 (no test file, so the flip-flop parent leg is
# not poisoned) but the same silent-false-heal class.
repo18="$(new_repo)"
( cd "$repo18" && git_q worktree add -q "$TMPROOT/land18" lcars/m1 )
( cd "$TMPROOT/land18" && printf '# readme\n' > README.md \
  && git_q add -A && git_q commit -qm "chore: add README.md" )
base18="$( cd "$TMPROOT/land18" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land18" && git_q rm -q README.md \
  && git_q commit -qm "lcars(m1) t-001: remove README.md" )
d18="$( cd "$TMPROOT/land18" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land18" && printf 'export const n = 1;\n' > src/new.ts \
  && git_q add -A && git_q commit -qm "lcars(m1) t-001: add new.ts" )
e18="$( cd "$TMPROOT/land18" && git_q rev-parse HEAD )"
( cd "$repo18" && git_q worktree remove --force "$TMPROOT/land18" )
printf '%s\n' "$d18" > "$(TD "$repo18")/.commit-base"
printf '%s\n' "$e18" > "$(TD "$repo18")/.commit-sha"
{ printf '{"ticket":"t-001","branch":"lcars/m1","base":"%s","sha":"%s","at":"2026-12-27T00:00:00Z"}\n' "$base18" "$d18"
  printf '{"ticket":"t-001","branch":"lcars/m1","base":"%s","sha":"%s","at":"2026-12-27T00:01:00Z"}\n' "$d18" "$e18"
} > "$(TD "$repo18")/landed.jsonl"
tip18="$(tip "$repo18")"
! ( cd "$repo18" && git_q cat-file -e lcars/m1:README.md 2>/dev/null ) \
  && [ "$(wc -l < "$(TD "$repo18")/landed.jsonl" | tr -d ' ')" = 2 ] \
  && ok "18-pre. landing 1's whole contribution was a deletion, and the ledger has two landings" \
  || bad "18-pre. the deletion-only rig was not built"
unland "$repo18"
[ "$UNRC" -ne 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-ERR' \
  && printf '%s' "$UNOUT" | grep -q 'README.md (still deleted)' \
  && ok "18a. NEW-F: the deletion-only landing is SEEN and refused, naming it as still deleted" \
  || bad "18a. the deletion is still invisible: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -4)"
[ "$(tip "$repo18")" = "$tip18" ] && [ ! -e "$(TD "$repo18")/unlanded.jsonl" ] \
  && ok "18b. NEW-F: and the refusal changed nothing — no half-revert, no record" \
  || bad "18b. a refused un-land changed the branch (tip=$(tip "$repo18"))"
# THE REMEDY CLEARS IT. Run exactly what it printed; the deletion must come back.
printf '%s' "$UNOUT" | sed -n 's/^  \(git -C .*\)$/\1/p' > "$TMPROOT/remedy18.sh"
( cd "$repo18" && env -u GIT_DIR -u GIT_WORK_TREE -u GIT_INDEX_FILE \
    bash "$TMPROOT/remedy18.sh" ) >"$TMPROOT/remedy18.log" 2>&1
( cd "$repo18" && git_q cat-file -e lcars/m1:README.md 2>/dev/null ) \
  && ok "18c. NEW-F: following the printed remedy restores the deleted file" \
  || bad "18c. the remedy did not undo the deletion: $(tail -5 "$TMPROOT/remedy18.log")"
unland "$repo18"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK' \
  && ok "18d. NEW-F: and the follow-up un-land then succeeds — the park is clearable" \
  || bad "18d. still parked after the remedy: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -3)"

# 18e — THE CONTROL THE DELETION CHECK COULD BREAK. The ordinary self-heal shape
# for a ticket whose work INCLUDES a deletion: landing 1 deletes the file, the
# un-land puts it back, landing 2 deletes it again. The range revert restores it,
# so landing 1's deletion is NOT in force and the un-land must NOT be refused.
# Without this control the NEW-F cure would turn every re-landed deletion into a
# permanent park.
repo18b="$(new_repo)"
( cd "$repo18b" && git_q worktree add -q "$TMPROOT/land18b" lcars/m1 )
( cd "$TMPROOT/land18b" && printf '# readme\n' > README.md \
  && git_q add -A && git_q commit -qm "chore: add README.md" )
base18b="$( cd "$TMPROOT/land18b" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land18b" && git_q rm -q README.md \
  && git_q commit -qm "lcars(m1) t-001: remove README.md" )
d18b="$( cd "$TMPROOT/land18b" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land18b" && git_q revert --no-edit --no-commit "$d18b" >/dev/null 2>&1 \
  && git_q commit -qm "lcars: take ticket t-001's commit(s) off lcars/m1 for re-dispatch" )
r18b="$( cd "$TMPROOT/land18b" && git_q rev-parse HEAD )"
( cd "$TMPROOT/land18b" && git_q rm -q README.md \
  && git_q commit -qm "lcars(m1) t-001: remove README.md again" )
e18b="$( cd "$TMPROOT/land18b" && git_q rev-parse HEAD )"
( cd "$repo18b" && git_q worktree remove --force "$TMPROOT/land18b" )
printf '%s\n' "$r18b" > "$(TD "$repo18b")/.commit-base"
printf '%s\n' "$e18b" > "$(TD "$repo18b")/.commit-sha"
{ printf '{"ticket":"t-001","branch":"lcars/m1","base":"%s","sha":"%s","at":"2026-12-27T00:00:00Z"}\n' "$base18b" "$d18b"
  printf '{"ticket":"t-001","branch":"lcars/m1","base":"%s","sha":"%s","at":"2026-12-27T00:01:00Z"}\n' "$r18b" "$e18b"
} > "$(TD "$repo18b")/landed.jsonl"
unland "$repo18b"
[ "$UNRC" -eq 0 ] && printf '%s' "$UNOUT" | grep -q 'UNLAND-OK reverted' \
  && ( cd "$repo18b" && git_q cat-file -e lcars/m1:README.md 2>/dev/null ) \
  && ok "18e. NEW-F control: a RE-LANDED deletion is not refused, and the file comes back" \
  || bad "18e. the deletion check over-refuses the ordinary re-land: rc=$UNRC out=$(printf '%s' "$UNOUT" | tail -4)"

# =============================================================================
printf '\n%s passed, %s failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
