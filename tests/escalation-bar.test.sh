#!/usr/bin/env bash
#
# tests/escalation-bar.test.sh — S418: the bar a delegate must clear BEFORE it
# may hand back BLOCKED, and the orchestrator's duty to bounce one that doesn't.
#
# WHY THIS SUITE EXISTS, MEASURED (2026-12-13). Five delegates on unit C10 of
# Runway Phase 1 handed back four times in four hours. The orchestrator answered
# all four, and the captain's own words were:
#
#   "if I'm getting bothered every 40 minutes that to me is like a failure point"
#
# Classified from the delegates' own hand-backs, NOT ONE gave up early: three of
# the four named a verb the product refuses to that actor by name, and the fourth
# was a defect in LCARS itself. **The bar was never written down anywhere.**
# `delegate-brief.md` told a delegate HOW to hand back and never WHEN it may, and
# ORCHESTRATION.md said nothing about bouncing an incomplete one.
#
# So this locks the bar into the two surfaces that actually reach the actors:
# the MINTED brief a delegate reads, and the loop doc the orchestrator reads.
#
# Fast by construction (one repo, one mint, no live legs). Run it directly:
#     bash tests/escalation-bar.test.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT="${LCARS_ECH_SCRIPT:-$REPO_ROOT/skills/lcars-eeh/ech.sh}"
ORCH="$REPO_ROOT/skills/lcars-eeh/ORCHESTRATION.md"
TMPL="$REPO_ROOT/skills/lcars-eeh/delegate-brief.md"
DELG="$REPO_ROOT/skills/lcars-eeh/DELEGATION.md"
ECHSH="$SCRIPT"

pass=0; fail=0
test_temp_dir TMPROOT
ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

repo="$(mktemp -d "$TMPROOT/repo.XXXXXX")" || exit 97
git init -q -b main "$repo"
git -C "$repo" config user.email t@example.com
git -C "$repo" config user.name Tester
echo seed >"$repo/README.md"; git -C "$repo" add -A; git -C "$repo" commit -qm seed
mkdir -p "$repo/.git/lcars/missions/u-418"
printf '{ "testCommand": "bash tests/run.sh", "engine": "copilot" }\n' >"$repo/.git/lcars/config.json"
cat >"$repo/.git/lcars/autopilot.json" <<JSON
{ "spec": "spec.md", "engine": "copilot", "scope": ["u-418"],
  "missions": {}, "questions": {}, "pending": {} }
JSON
cat >"$repo/.git/lcars/missions/u-418/state.json" <<JSON
{ "id": "u-418", "stage": "implement", "type": "feature",
  "title": "mission u-418", "branch": "lcars/u-418", "issue": "1" }
JSON
git -C "$repo" branch -q lcars/u-418 main 2>/dev/null || true
# A real prd.md with a CHECKABLE goal — `delegate` refuses a title-only brief
# (its D1 fix), and that refusal is correct, so the fixture must satisfy it.
cat >"$repo/.git/lcars/missions/u-418/prd.md" <<'PRD'
# u-418 — a fixture chunk

**Goal:** the escalation bar is present in every minted delegate brief.

## Acceptance Criteria

- A minted brief states when a delegate may hand back BLOCKED.
- A minted brief states the four facts required before such a hand-back.
PRD

ech() { LCARS_ECH_CWD="$repo" TMPDIR="$TMPROOT" bash "$SCRIPT" "$@" </dev/null; }
ech tier u-418 --tier T2 --why "needs one owner" >/dev/null 2>&1
ech delegate u-418 >/dev/null 2>&1
BRIEF="$(ls -d "$repo"/.git/lcars/delegates/*/BRIEF.md 2>/dev/null | head -1)"

printf '\n== S418/1. the MINTED brief carries the bar (a delegate never reads DELEGATION.md) ==\n'
check "a brief was minted at all (guards a vacuous suite)" "[ -n '$BRIEF' ] && [ -s '$BRIEF' ]"
check "it has a section on WHEN a block may be raised" \
  "grep -q 'WHEN YOU MAY RAISE IT' '$BRIEF'"
check "it names what the delegate GRINDS" \
  "grep -q 'THESE ARE YOURS. GRIND THEM' '$BRIEF'"
check "a red test is named as the delegate's own" \
  "grep -q 'a red test, however many times it goes red' '$BRIEF'"
check "attempt count is explicitly NOT a reason to escalate" \
  "grep -q 'Attempt count is not a reason to escalate' '$BRIEF'"
check "it names the ONLY things that go up" "grep -q 'ONLY THESE GO UP' '$BRIEF'"
check "nineteen attempts is cited as the precedent" "grep -q 'nineteen attempts' '$BRIEF'"

printf '\n== S418/2. all FOUR facts are demanded before a BLOCKED beat ==\n'
check "fact 1 — what you tried"    "grep -q 'what you tried' '$BRIEF'"
check "fact 2 — what you observed" "grep -q 'what you observed' '$BRIEF'"
check "fact 3 — why the NEXT attempt fails the same way" \
  "grep -q 'why the next attempt fails the same way' '$BRIEF'"
check "fact 4 — the ONE thing you need, NAMED" \
  "grep -q 'the ONE thing you need' '$BRIEF'"
check "an incomplete beat is called a question, not a hand-back" \
  "grep -q 'it is a' '$BRIEF' && grep -q 'send it straight back' '$BRIEF'"
check "the WHEN is stated BEFORE the HOW (reading order)" \
  "awk '/WHEN YOU MAY RAISE IT/{w=NR} /RAISING IT . THIS IS THE CHANNEL|RAISING IT/{if(!h)h=NR} END{exit !(w && h && w<h)}' '$BRIEF'"

printf '\n== S418/3. DELEGATION.md is the SINGLE SOURCE of the rule ==\n'
check "the bar lives in the exit-door section, not a new parallel one" \
  "grep -q 'THE BAR THAT PRESSURE IMPLIES' '$DELG'"
check "it sits INSIDE 'THE EXIT DOOR, NAMED', above the next heading" \
  "awk '/THE EXIT DOOR, NAMED/{i=1} i&&/THE BAR THAT PRESSURE IMPLIES/{f=1} /EVERY SEAT A DELEGATE OPENS/{exit} END{exit !f}' '$DELG'"
check "it says the existing clause was a parenthetical that never bound" \
  "grep -q 'It was a PARENTHETICAL' '$DELG'"
check "it records that NOT ONE delegate gave up early" \
  "grep -q 'NOT ONE gave up early' '$DELG'"

printf '\n== S418/4. the ORCHESTRATOR is told to bounce an incomplete hand-back ==\n'
check "ORCHESTRATION.md carries the bounce rule" \
  "grep -q 'An incomplete hand-back is bounced' '$ORCH'"
check "it says SENT BACK, naming the missing fact" \
  "grep -q 'SENT BACK to that delegate with the missing fact named' '$ORCH'"
check "it states the two exceptions (refused verb / LCARS defect)" \
  "grep -q 'refuses that actor by name' '$ORCH'"
check "it forbids widening a seat reach to dodge the rule" \
  "grep -q 'never to hand one seat an exception' '$ORCH'"
check "it names interventions-per-chunk as the measure of the round" \
  "grep -q 'interventions per chunk' '$ORCH'"

printf '\n== S418/5. CONTROLS — added to, never rewritten ==\n'
check "the exit door still hands over ONE runnable beat command" \
  "grep -q 'BLOCKED: <what you are stuck on' '$BRIEF'"
check "the original pressure clause SURVIVES in DELEGATION.md" \
  "grep -q 'escalates every stumble is worth nothing over T0' '$DELG'"
check "the brief still states the goal section"   "grep -q '## 1. The goal' '$BRIEF'"
check "the brief still states the boundaries"     "grep -q 'The boundaries' '$BRIEF'"
check "the brief still ends with Sign-off"        "grep -q 'Sign-off' '$BRIEF'"
check "the template begin/end markers survive"    \
  "grep -q 'template:begin' '$TMPL' && grep -q 'template:end' '$TMPL'"
check "the generator still parses as shell"       "bash -n '$ECHSH'"
check "the grind list appears ONCE in the brief, not duplicated" \
  "[ \"\$(grep -c 'THESE ARE YOURS. GRIND THEM' '$BRIEF')\" -eq 1 ]"
check "the bar did NOT leak into the static template (one source only)" \
  "! grep -q 'THESE ARE YOURS. GRIND THEM' '$TMPL'"

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
