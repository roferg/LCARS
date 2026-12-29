#!/usr/bin/env bash
#
# S462 / F66-F68 — THE CLASS: THE FACTORY CAPTURES THE SIGNAL AND DISCARDS IT.
#
# This suite covers F67, the FOURTH measured instance of one structural pattern:
# LCARS obtains the exact signal that explains a failure and then throws it away.
#
#   1. row 61 S451 — Chrome's stderr at `spawn(stdio:"ignore")`           (fixed)
#   2. row 61      — `lcars-ech.test.sh` holds stderr in `out1` while
#                    `check()`/`bad()` print only the label               (OPEN)
#   3. live run    — `versioned-write.ts:60-62` SELECTs the whole current
#                    row and throws everything but `actualVersion`        (OPEN)
#   4. THIS ONE    — a worker WROTE that it had broken a test, and
#                    `result.json` recorded `"passed": true`.
#   5. S462 ITSELF — `lcars-worker-hang.test.sh` and `worker-liveness.test.sh`
#                    reported 0 failed while emitting 33 `command not found`
#                    lines, so every line of S462's F68 wiring was INERT in the
#                    only suites that pin it.                            (fixed
#                    in fix round 1, with a command_not_found guard)
#
# THE FIFTH HAPPENED WHILE FIXING THE FOURTH. That is the strongest evidence
# available that naming a class is not the same as closing it, and it is why
# this gate's docstring now says plainly what it does NOT catch.
#
# MEASURED, 2026-12-23, FAM-07 ticket `t-017` at commit `1668985`. The worker's
# own summary said:
#
#   "To pass the gate I reverted the unapproved edit to
#    apps/web/src/frame.test.tsx. That file has a pre-existing case asserting
#    '/net-worth renders the not-yet-built placeholder'. This ticket's required
#    change supersedes that case, SO IT WILL NOW FAIL until a revised plan
#    approves updating frame.test.tsx"
#
# and the harness recorded the ticket GREEN. The SEAT DID EVERYTHING RIGHT: it
# refused to edit a test its ticket had not declared, said so explicitly, and
# named the exact revision required. ONLY THE BOOKKEEPING LIED.
#
# WHAT THIS SUITE PINS, in both directions, because the must-NOT-fire direction
# is the one that matters for a detector that can stop honest green work:
#   • a summary that ASSERTS a test now/will fail → `passed: true` is REFUSED
#   • ordinary green prose — including FLIP-FLOP prose, which legitimately says
#     a test failed on the parent commit — is NOT refused
#
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPORT="${LCARS_WORKER_REPORT:-$ROOT/skills/lcars-run/worker-report.py}"
RUN="${LCARS_RUN_SCRIPT:-$ROOT/skills/lcars-run/run.sh}"
test_temp_dir TMP "${TMPDIR:-/tmp}/lcars-worker-confession.XXXXXX"
trap 'test_cleanup "$TMP"' EXIT
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL+1)); echo "  FAIL $1"; }

[ -f "$REPORT" ] || { echo "  FAIL 0. worker-report.py is missing at $REPORT"; exit 1; }

# scan <text> → prints the verdict line; rc 1 when a confession was found.
scan() { printf '%s' "$1" | python3 "$REPORT" scan; }

echo "worker-confession — F67: a summary that says a test fails cannot be green"

# =============================================================================
# 1. THE MEASURED CONFESSION ITSELF. Verbatim from FAM-07 t-017.
# =============================================================================
MEASURED='To pass the gate I reverted the unapproved edit to apps/web/src/frame.test.tsx. That file has a pre-existing case asserting "/net-worth renders the not-yet-built placeholder". This ticket'"'"'s required change supersedes that case, SO IT WILL NOW FAIL until a revised plan approves updating frame.test.tsx'
OUT="$(scan "$MEASURED")"; RC=$?
[ "$RC" = 1 ] \
  && ok "1a. the measured t-017 confession is DETECTED (rc=1)" \
  || bad "1a. the measured confession was NOT detected (rc=$RC): $OUT"
case "$OUT" in
  *"WILL NOW FAIL"*|*"will now fail"*)
    ok "1b. the detector QUOTES the sentence it fired on — the signal is carried, not summarised" ;;
  *) bad "1b. the detector did not quote the confessing sentence: $OUT" ;;
esac
case "$OUT" in
  *frame.test.tsx*) ok "1c. …and it names the test file the worker named" ;;
  *) bad "1c. the detector dropped the file the worker named: $OUT" ;;
esac

# =============================================================================
# 2. MUST-FIRE: the ways a worker says "it is broken now".
#    Each is a SEPARATE identifier so a refuted count can be compared by name.
# =============================================================================
must_fire() { # label text
  local out rc
  out="$(scan "$2")"; rc=$?
  [ "$rc" = 1 ] && ok "2. MUST FIRE — $1" || bad "2. MUST FIRE — $1 (rc=$rc) $out"
}
must_fire "will-fail"         'The route change means tests/frame.test.tsx will fail.'
must_fire "now-fails"         'The pre-existing spec now fails because the placeholder is gone.'
must_fire "still-red"         'apps/web/src/frame.test.tsx is still red after my change.'
must_fire "no-longer-passes"  'The assertion in frame.test.tsx no longer passes.'
must_fire "fails-until"       'That case fails until a revised plan approves the edit.'
must_fire "cannot-pass"       'The existing suite cannot pass while both assertions stand.'
must_fire "is-now-broken"     'The /fire route test is now broken by this change.'
must_fire "will-be-red"       'The frame spec will be red on the branch tip.'

# =============================================================================
# 3. MUST NOT FIRE — THE DIRECTION THAT MATTERS.
#    A detector that blocks honest green work is worse than the fault it closes:
#    every implement ticket in the factory passes through this gate, and the
#    FLIP-FLOP contract makes workers describe a red parent leg IN PROSE.
# =============================================================================
must_not_fire() { # label text
  local out rc
  out="$(scan "$2")"; rc=$?
  [ "$rc" = 0 ] && ok "3. must NOT fire — $1" || bad "3. must NOT fire — $1 (rc=$rc) $out"
}
must_not_fire "flip-flop-parent" \
  'The new test tests/net-worth.test.tsx fails on the parent commit and passes at the tip, exactly as the flip-flop gate requires.'
must_not_fire "flip-flop-expected" \
  'Red on the parent, green on the tip: the test is expected to fail before my change.'
must_not_fire "past-tense-fixed" \
  'The assertion in frame.test.tsx was failing; I fixed it and the suite is green.'
must_not_fire "all-pass" \
  'All 14 tests pass. 2 attempts. No existing test was edited.'
must_not_fire "resolution-now-passes" \
  'frame.test.tsx no longer fails — it now passes with the new route mounted.'
must_not_fire "hypothetical" \
  'Without the guard the suite would fail, so I added the guard.'
must_not_fire "no-test-subject" \
  'The deploy script will fail on a stale lockfile; I pinned the version.'
# --- the three that EXERCISE THE EXCLUSION TABLE -----------------------------
# Each of these CONTAINS A TRIGGER and is saved only by an exclusion. Without
# them the exclusion table is dead weight: ablating EXCLUSIONS entirely left
# this suite at 26 passed / 0 failed, because every case above passes for the
# weaker reason that no trigger matched. Measured, not assumed.
must_not_fire "trigger+parent-leg" \
  'The new test tests/net-worth.test.tsx will fail on the parent commit and pass at the tip, which is the flip-flop the gate requires.'
must_not_fire "trigger+resolved" \
  'The spec that still failed after round 1 now passes.'
must_not_fire "trigger+hypothetical" \
  'Without my change the frame spec will be red, so the guard stays.'
must_not_fire "empty" ''

# =============================================================================
# 3b. FIX ROUND 1 / B1 — EXCLUSION POISONING. ONE CLAUSE MUST NOT DEFEAT IT.
#
# MEASURED BY THE TESTER AGAINST ROUND 1, where exclusions were SENTENCE-scoped:
# both of these returned rc=0. The first is the most natural way a worker would
# write the measured confession, AND THE FLIP-FLOP CONTRACT ACTIVELY TRAINS
# WORKERS TO ADD THAT TRAILING PARENT-LEG CLAUSE.
# =============================================================================
must_fire "poison-parent-clause" \
  'The assertion in frame.test.tsx will now fail, though before my change it passed.'
must_fire "poison-would-clause" \
  'frame.test.tsx will now fail, which would break the build.'
must_fire "poison-trailing-flipflop" \
  'The pre-existing spec now fails, whereas on the parent commit it passed.'

# =============================================================================
# 3c. FIX ROUND 1 / B2 — OVER-FIRE COSTS WORKER SESSIONS, NOT A GATE.
#
# `_tdd_reject` emits `ticket_gate_bounce` and re-spawns, so a repeated
# over-fire burns MAX_WORKER_TRIES (3) sessions and then BLOCKS the ticket.
# Every string below was MEASURED firing against round 1.
# =============================================================================
must_not_fire "authored-negative-case" \
  'I added a negative test case that will fail when the payload is empty'
must_not_fire "authored-documents" \
  'The spec documents that validation will fail for a blank name'
must_not_fire "negated-no-suite-fails" \
  'All tests pass; no suite still fails'
must_not_fire "authored-regression-bug-subject" \
  'Added a regression test so the bug no longer passes silently'
must_not_fire "dependency-condition" \
  'The suite cannot pass without Node 20, which CI already provides'
must_not_fire "someone-elses-red" \
  'The e2e suite is currently red in main for unrelated flake'

# =============================================================================
# 3d. FIX ROUND 1 / ITEM 7 — THE STRUCTURAL GAP: READ EVERY PROSE FIELD.
#
# MEASURED BY THE TESTER AGAINST ROUND 1: a result.json with `passed: true`, a
# CLEAN summary, and the confession verbatim in `flipFlopReason` and in a
# `testEdits[].reason` was ACCEPTED AS GREEN. The worker is invited to explain
# itself in all three fields; round 1 read one of them.
# =============================================================================
mkdir -p "$TMP/fields"
python3 - "$TMP/fields/ff.json" <<'PY'
import json, sys
json.dump({"ticketId": "t-017", "passed": True, "attempts": 2,
           "summary": "Built the /net-worth screen. All declared tests pass.",
           "newTests": [], "testEdits": [], "flipFlop": "not-applicable",
           "flipFlopReason": ("This ticket's required change supersedes that case, "
                              "SO IT WILL NOW FAIL until a revised plan approves "
                              "updating frame.test.tsx")},
          open(sys.argv[1], "w"))
PY
python3 "$REPORT" contradiction "$TMP/fields/ff.json" >"$TMP/fields/ff.out" 2>&1
[ $? = 1 ] && ok "3d-1. a confession in flipFlopReason is REFUSED" \
           || bad "3d-1. flipFlopReason is still unread: $(cat "$TMP/fields/ff.out")"
grep -q 'flipFlopReason' "$TMP/fields/ff.out" \
  && ok "3d-2. …and the refusal NAMES the field it read it from" \
  || bad "3d-2. the refusal does not say which field confessed"

python3 - "$TMP/fields/te.json" <<'PY'
import json, sys
json.dump({"ticketId": "t-017", "passed": True, "attempts": 2,
           "summary": "Built the /net-worth screen. All declared tests pass.",
           "newTests": [], "flipFlop": "expected",
           "testEdits": [{"path": "apps/web/src/frame.test.tsx",
                          "reason": ("reverted; that case now fails until a revised "
                                     "plan approves updating frame.test.tsx")}]},
          open(sys.argv[1], "w"))
PY
python3 "$REPORT" contradiction "$TMP/fields/te.json" >"$TMP/fields/te.out" 2>&1
[ $? = 1 ] && ok "3d-3. a confession in a testEdits[].reason is REFUSED" \
           || bad "3d-3. testEdits[].reason is still unread: $(cat "$TMP/fields/te.out")"
grep -q 'testEdits' "$TMP/fields/te.out" \
  && ok "3d-4. …and the refusal names that field too" \
  || bad "3d-4. the refusal does not name the testEdits field"
# …and a clean result with prose in all three fields must still pass.
python3 - "$TMP/fields/ok.json" <<'PY'
import json, sys
json.dump({"ticketId": "t-001", "passed": True, "attempts": 1,
           "summary": "Built it. All tests pass.",
           "newTests": [], "flipFlop": "not-applicable",
           "flipFlopReason": "a comment-only change; the test failed on the parent as expected",
           "testEdits": [{"path": "a.test.js", "reason": "renamed a describe block"}]},
          open(sys.argv[1], "w"))
PY
python3 "$REPORT" contradiction "$TMP/fields/ok.json" >/dev/null 2>&1
[ $? = 0 ] && ok "3d-5. …and honest prose in all three fields is still accepted" \
           || bad "3d-5. reading more fields started refusing honest work"

# =============================================================================
# 4. THE GATE IS WIRED. The detector existing is not the fix — the proof gate
#    ladder has to CONSULT it, and the ladder is in run.sh.
# =============================================================================
# These read the CODE, not the comments. The paragraph that explains this gate
# has to NAME worker-report.py in order to explain it, so a plain grep over the
# file is satisfied by the explanation alone: ablating the gate out of the
# ladder left this suite at 26 passed / 0 failed. Measured, then fixed.
RUNCODE="$TMP/run.code"
grep -v '^[[:space:]]*#' "$RUN" > "$RUNCODE"
if grep -q 'worker-report.py' "$RUNCODE"; then
  ok "4a. run.sh consults worker-report.py (in executable code, not in a comment)"
else
  bad "4a. run.sh never calls worker-report.py — the detector is dead code"
fi
LADDER="$(grep -n 'worker-report.py' "$RUNCODE" | head -1 | cut -d: -f1)"
NOTGREEN="$(grep -n '_tdd_reject worker-report not-green' "$RUNCODE" | head -1 | cut -d: -f1)"
if [ -n "$LADDER" ] && [ -n "$NOTGREEN" ] && [ "$LADDER" -gt "$NOTGREEN" ]; then
  ok "4b. …inside the proof-gate ladder, after the worker's own not-green arm"
else
  bad "4b. the confession gate is not positioned in the ladder (confession=$LADDER notgreen=$NOTGREEN)"
fi

# The refusal must NAME THE CLASS, not just the instance. Fixing the fourth
# without naming the pattern is how the fifth happens.
if grep -q 'FIFTH' "$RUN" && grep -q 'versioned-write' "$RUN" && grep -q 'command not found' "$RUN"; then
  ok "4c. the code NAMES THE CLASS — all FIVE instances, including the one this session committed"
else
  bad "4c. the class note in run.sh is stale (it must name five, and name S462's own)"
fi
# THE HONESTY CLAUSE. A gate that implies F67 is closed is worse than no gate:
# nine reworded confessions were measured slipping past it.
if grep -q 'DOES NOT CATCH CONFESSIONS IN GENERAL' "$REPORT" \
   && grep -q 'F67 IS NOT CLOSED BY IT' "$REPORT" \
   && grep -qi 'nine reworded confessions' "$REPORT"; then
  ok "4d. the detector SAYS it catches the measured string and a family, not confessions in general"
else
  bad "4d. the docstring still implies F67 is closed"
fi

# =============================================================================
# 5. THE FILE FORM: the gate reads result.json, not a string.
# =============================================================================
mkdir -p "$TMP/r"
cat > "$TMP/r/green.json" <<'JSON'
{ "ticketId": "t-001", "passed": true, "attempts": 2,
  "summary": "Added the /net-worth screen. All tests pass.",
  "newTests": ["apps/web/src/net-worth.test.tsx"], "testEdits": [],
  "flipFlop": "expected" }
JSON
python3 "$REPORT" contradiction "$TMP/r/green.json" >"$TMP/r/green.out" 2>&1
[ $? = 0 ] && ok "5a. an honest green result.json is accepted" \
           || bad "5a. an honest green result.json was refused: $(cat "$TMP/r/green.out")"

python3 - "$TMP/r/confess.json" <<'PY'
import json, sys
json.dump({
    "ticketId": "t-017", "passed": True, "attempts": 3,
    "summary": ("To pass the gate I reverted the unapproved edit to "
                "apps/web/src/frame.test.tsx. This ticket's required change "
                "supersedes that case, SO IT WILL NOW FAIL until a revised "
                "plan approves updating frame.test.tsx"),
    "newTests": [], "testEdits": [], "flipFlop": "expected",
}, open(sys.argv[1], "w"))
PY
python3 "$REPORT" contradiction "$TMP/r/confess.json" >"$TMP/r/confess.out" 2>&1
RC=$?
[ "$RC" = 1 ] && ok "5b. passed:true beside a confession is REFUSED" \
              || bad "5b. the confessing result.json was accepted (rc=$RC)"
case "$(cat "$TMP/r/confess.out")" in
  *"revised plan"*|*"plan"*) ok "5c. the refusal carries the worker's own named remedy" ;;
  *) bad "5c. the refusal dropped the remedy the worker named: $(cat "$TMP/r/confess.out")" ;;
esac

# passed:false already has its own arm — the confession gate must not double-fire
# on a result that is already honest about not being green.
python3 - "$TMP/r/notgreen.json" <<'PY'
import json, sys
json.dump({"ticketId": "t-001", "passed": False, "attempts": 1,
           "summary": "The suite still fails; I could not finish.",
           "newTests": [], "testEdits": [], "flipFlop": "expected"},
          open(sys.argv[1], "w"))
PY
python3 "$REPORT" contradiction "$TMP/r/notgreen.json" >/dev/null 2>&1
[ $? = 0 ] && ok "5d. passed:false is NOT this gate's business (no double refusal)" \
           || bad "5d. the confession gate fired on an already-honest not-green result"

echo
echo "worker-confession: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
