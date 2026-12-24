#!/usr/bin/env bash
#
# S462 / F66 — A GREEN TICKET MEANS THE SUITE IS STILL GREEN
#
# THE GATE DID NOT DO WHAT ITS NAME SAID. `full_suite_gate` — now
# `ticket_suites_regression_gate`, because a name that overstates its guarantee
# is half the fault — re-runs, through `retest_ticket_suites`, ONLY each
# ticket's OWN recorded suites: the files named in that ticket's newTests /
# testEdits. IT NEVER RAN THE REPOSITORY'S SUITE.
#
# MEASURED, 2026-12-23, on the captain's live run. FAM-07 ticket `t-017` at
# commit `1668985` built the `/net-worth` screen and falsified a PRE-EXISTING
# assertion at `apps/web/src/frame.test.tsx:42` — an
# `it.each(['/net-worth','/scenarios','/fire'])` case asserting those routes
# still render "Coming in a later chunk". Verified red by hand in the ticket's
# own worktree. `frame.test.tsx` is declared as a proof test by NO ticket in
# that mission (all 24 result.json checked, zero hits), so no implement-stage
# gate ever re-ran it. The red would have reached Verify undetected.
#
# NOTE WHAT THE MEASURED TICKET DID *NOT* DO: it never touched frame.test.tsx.
# The worker REVERTED its edit to that file. So "diff the test files the commit
# touched" alone would have caught nothing — the catching half is "re-run the
# undeclared tests in the packages this ticket's source change touched".
#
# THIS SUITE IS THE REPRODUCTION, plus its controls BOTH WAYS:
#   • a ticket that breaks an undeclared test in a package it changed → RED
#   • a ticket that breaks nothing                                    → GREEN
#   • a test some OTHER ticket declared → not double-run here (its owner's leg
#     already runs it, and a failure there is attributed to that owner)
#   • a ticket with no recorded commit range → SKIPPED WITH A REASON, never a
#     silent pass
#
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="${LCARS_RUN_SCRIPT:-$ROOT/skills/lcars-run/run.sh}"
NODE_CMD='node --test $LCARS_TESTS_DIR'
test_temp_dir TMP "${TMPDIR:-/tmp}/lcars-collateral.XXXXXX"
trap 'test_cleanup "$TMP"' EXIT
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL+1)); echo "  FAIL $1"; }
skip(){ echo "  skip $1"; }

command -v node >/dev/null 2>&1 || { skip "node absent — the whole suite needs a real runner"; echo "collateral-regression: 0 passed, 0 failed"; exit 0; }
command -v shasum >/dev/null 2>&1 || { skip "shasum absent"; echo "collateral-regression: 0 passed, 0 failed"; exit 0; }

# =============================================================================
# THE FIXTURE — the measured shape, reduced to its bones.
#
#   src/frame.js        the "frame": renders a placeholder for /net-worth
#   tests/frame.test.js PRE-EXISTING, asserts the placeholder. DECLARED BY NO
#                       TICKET — this is `apps/web/src/frame.test.tsx`.
#   tests/t-001.test.js the ticket's OWN declared proof test.
#
# t-001's commit changes src/frame.js to mount the real screen, which is exactly
# what makes frame.test.js red. Its own proof test stays green, so EVERY
# per-ticket gate passes and the old gate reported the mission shippable.
# =============================================================================
mkfix() { # dir  mode(breaks|clean|declared|norange)
  local d="$1" mode="$2" repo="$1/repo"
  mkdir -p "$repo/src" "$repo/tests" "$repo/.git/lcars/missions/m-001/tickets/t-001"
  ( cd "$repo" && git init -q && git config user.email t@t && git config user.name t )
  printf '{ "name": "fx", "private": true }\n' > "$repo/package.json"
  # A REAL mission branch: make_ticket_worktree REFUSES a branch-less mission
  # (S111 — "no branch and failed creation are both refusals, never in-tree
  # fallbacks"), so the gate cuts its verification worktree at this branch's tip,
  # exactly as it does on a live mission.
  ( cd "$repo" && git symbolic-ref HEAD refs/heads/mission )
  printf '{ "id":"m-001","type":"feature","title":"t","stage":"implement","branch":"mission" }\n' \
    > "$repo/.git/lcars/missions/m-001/state.json"
  # parse_waves_table is LINE-ORIENTED: one "wave" and one "id" PER LINE, exactly
  # as the Schedule stage emits it. Packed onto one line it parses to NO tickets,
  # the gate re-runs nothing, and every case below goes green for the wrong
  # reason -- measured, the first time this fixture was written.
  cat > "$repo/.git/lcars/missions/m-001/waves.json" <<'JSON'
{
  "waves": [
    { "wave": 1,
      "tickets": [
        { "id": "t-001", "issue": null }
      ] }
  ]
}
JSON
  # The frame, BEFORE the ticket: a placeholder for /net-worth.
  printf 'exports.render = (route) => "Coming in a later chunk";\n' > "$repo/src/frame.js"
  # The PRE-EXISTING, UNDECLARED test that asserts the placeholder.
  cat > "$repo/tests/frame.test.js" <<'JS'
const { test } = require("node:test");
const assert = require("node:assert");
const frame = require("../src/frame.js");
for (const route of ["/net-worth", "/scenarios", "/fire"]) {
  test(`${route} renders the not-yet-built placeholder`, () => {
    assert.strictEqual(frame.render(route), "Coming in a later chunk");
  });
}
JS
  # The ticket's OWN proof test — green before and after.
  cat > "$repo/tests/t-001.test.js" <<'JS'
const { test } = require("node:test");
const assert = require("node:assert");
test("t-001 own proof", () => { assert.ok(true); });
JS
  ( cd "$repo" && git add -A && git commit -qm base )
  local parent; parent="$( cd "$repo" && git rev-parse HEAD )"
  # --- the ticket's commit ---------------------------------------------------
  case "$mode" in
    breaks|declared)
      # Mount the real screen. The ticket's own test still passes; the
      # undeclared frame test is now FALSE.
      printf 'exports.render = (route) => route === "/net-worth" ? "Net worth" : "Coming in a later chunk";\n' \
        > "$repo/src/frame.js" ;;
    clean|norange)
      # A source change in the same package that breaks nothing.
      printf 'exports.render = (route) => "Coming in a later chunk";\nexports.version = 2;\n' \
        > "$repo/src/frame.js" ;;
  esac
  ( cd "$repo" && git add -A && git commit -qm t-001 )
  local commit; commit="$( cd "$repo" && git rev-parse HEAD )"
  local td="$repo/.git/lcars/missions/m-001/tickets/t-001"
  # The proof-time snapshot the gate re-runs from: t-001's OWN test only.
  printf '%s  tests/t-001.test.js\n' \
    "$(shasum -a 256 "$repo/tests/t-001.test.js" | awk '{print $1}')" > "$td/proof-tests.sha256"
  if [ "$mode" = declared ]; then
    # A SECOND ticket declares frame.test.js as its own proof. The collateral
    # leg must then leave it alone: that ticket's own leg already runs it.
    mkdir -p "$repo/.git/lcars/missions/m-001/tickets/t-002"
    printf '%s  tests/frame.test.js\n' \
      "$(shasum -a 256 "$repo/tests/frame.test.js" | awk '{print $1}')" \
      > "$repo/.git/lcars/missions/m-001/tickets/t-002/proof-tests.sha256"
    python3 - "$repo/.git/lcars/missions/m-001/waves.json" <<'PY'
import json, sys
p = sys.argv[1]
d = json.load(open(p))
d["waves"][0]["tickets"].append({"id": "t-002", "issue": None})
json.dump(d, open(p, "w"), indent=2)
PY
    printf '%s' "$parent" > "$repo/.git/lcars/missions/m-001/tickets/t-002/.commit-base"
    printf '%s' "$commit" > "$repo/.git/lcars/missions/m-001/tickets/t-002/.commit-sha"
  fi
  # The recorded commit RANGE the collateral leg reads. `norange` withholds it
  # on purpose, to prove the leg skips with a reason rather than passing.
  if [ "$mode" != norange ]; then
    printf '%s' "$parent" > "$td/.commit-base"
    printf '%s' "$commit" > "$td/.commit-sha"
  fi
}

# A REAL SUB-PACKAGE fixture — `apps/web/package.json`, source and test
# CO-LOCATED under `apps/web/src/`, which is the measured FAM-07 shape and the
# only shape that exercises the `package` scope kind. Built separately from
# mkfix because the ranking proof needs decoys that are IN the package but have
# no link to the change.
mkpkgfix() { # dir
  local d="$1" repo="$1/repo"
  mkdir -p "$repo/apps/web/src" "$repo/apps/web/aaa" "$repo/.git/lcars/missions/m-001/tickets/t-001"
  ( cd "$repo" && git init -q && git config user.email t@t && git config user.name t )
  ( cd "$repo" && git symbolic-ref HEAD refs/heads/mission )
  printf '{ "name": "root", "private": true }\n' > "$repo/package.json"
  printf '{ "name": "web", "private": true }\n' > "$repo/apps/web/package.json"
  printf '{ "id":"m-001","type":"feature","title":"t","stage":"implement","branch":"mission" }\n' \
    > "$repo/.git/lcars/missions/m-001/state.json"
  cat > "$repo/.git/lcars/missions/m-001/waves.json" <<'JSON'
{
  "waves": [
    { "wave": 1,
      "tickets": [
        { "id": "t-001", "issue": null }
      ] }
  ]
}
JSON
  printf 'exports.render = (route) => "Coming in a later chunk";\n' > "$repo/apps/web/src/frame.js"
  cat > "$repo/apps/web/src/frame.test.js" <<'JS'
const { test } = require("node:test");
const assert = require("node:assert");
const frame = require("./frame.js");
test("/net-worth renders the not-yet-built placeholder", () => {
  assert.strictEqual(frame.render("/net-worth"), "Coming in a later chunk");
});
JS
  cat > "$repo/apps/web/src/own.test.js" <<'JS'
const { test } = require("node:test");
test("t-001 own proof", () => {});
JS
  # 45 DECOYS: inside the package, in a directory the commit does not touch, no
  # stem link, no text reference. Every one sorts ALPHABETICALLY BEFORE
  # `apps/web/src/frame.test.js`, so a round-1 alphabetical selection keeps only
  # these and never reaches the file that matters.
  local i=0
  while [ "$i" -lt 45 ]; do
    printf 'const { test } = require("node:test");\ntest("noise %s", () => {});\n' "$i" \
      > "$repo/apps/web/aaa/noise-$(printf '%02d' "$i").test.js"
    i=$((i + 1))
  done
  ( cd "$repo" && git add -A && git commit -qm base )
  local parent; parent="$( cd "$repo" && git rev-parse HEAD )"
  # The ticket's commit: mount the real screen, falsifying the UNDECLARED
  # co-located frame test. Its own declared test stays green.
  printf 'exports.render = (route) => route === "/net-worth" ? "Net worth" : "Coming in a later chunk";\n' \
    > "$repo/apps/web/src/frame.js"
  ( cd "$repo" && git add -A && git commit -qm t-001 )
  local commit; commit="$( cd "$repo" && git rev-parse HEAD )"
  local td="$repo/.git/lcars/missions/m-001/tickets/t-001"
  printf '%s  apps/web/src/own.test.js\n' \
    "$(shasum -a 256 "$repo/apps/web/src/own.test.js" | awk '{print $1}')" > "$td/proof-tests.sha256"
  printf '%s' "$parent" > "$td/.commit-base"
  printf '%s' "$commit" > "$td/.commit-sha"
}

gate() { # dir [extra env assignments...]
  local d="$1"; shift
  ( cd "$d/repo" && env LCARS_GH_BIN=true LCARS_GIT_BIN=git LCARS_TEST_CMD="$NODE_CMD" \
      LCARS_FS_SIGNAL_OUT="$d/signal.txt" "$@" \
      bash "$SCRIPT" full-suite-gate-test --mission m-001 2>&1 )
}
fsrc() { printf '%s\n' "$1" | sed -n 's/^FSRC=//p' | tail -1; }

echo "collateral-regression — F66: the gate re-runs what the ticket could have broken"

# =============================================================================
# 1. THE MEASURED FAULT, REPRODUCED AND THEN CAUGHT.
# =============================================================================
mkfix "$TMP/breaks" breaks
# First, the ABLATION: with the collateral leg switched off, this is the gate as
# it shipped — every ticket's own suite green, mission "shippable", red test at
# the tip. If this does not go GREEN the fixture is not reproducing the fault
# and every assertion below is vacuous.
ABL="$(gate "$TMP/breaks" LCARS_COLLATERAL=0)"
if [ "$(fsrc "$ABL")" = 0 ]; then
  ok "1a. ABLATION — with the collateral leg OFF the gate is GREEN while tests/frame.test.js is RED at the tip (the measured fault, reproduced)"
else
  bad "1a. the fault did not reproduce (FSRC=$(fsrc "$ABL")); every assertion below is vacuous: $ABL"
fi
# Prove the ablation's premise independently: that file really is red.
( cd "$TMP/breaks/repo" && node --test tests/frame.test.js ) >/dev/null 2>&1 \
  && bad "1b. tests/frame.test.js is NOT red — the fixture does not reproduce the fault" \
  || ok "1b. …and tests/frame.test.js really is red there, measured directly"
# The ticket's own declared suite is green, which is why nothing caught it.
( cd "$TMP/breaks/repo" && node --test tests/t-001.test.js ) >/dev/null 2>&1 \
  && ok "1c. …while the ticket's OWN declared suite is green (so every per-ticket gate passed)" \
  || bad "1c. the ticket's own suite is red; that is a different fault"

OUT="$(gate "$TMP/breaks")"
[ "$(fsrc "$OUT")" = 1 ] \
  && ok "1d. WITH the collateral leg the gate goes RED" \
  || bad "1d. expected FSRC=1, got '$(fsrc "$OUT")': $OUT"
case "$OUT" in
  *tests/frame.test.js*) ok "1e. …and it NAMES the undeclared file that is red" ;;
  *) bad "1e. the detail does not name tests/frame.test.js: $OUT" ;;
esac
case "$OUT" in
  *"NO TICKET DECLARED"*) ok "1f. …and says the file is owned by no ticket's proof record" ;;
  *) bad "1f. the detail does not say the file was undeclared: $OUT" ;;
esac
# ATTRIBUTION DISCIPLINE: naming the ticket whose commit touched the package is
# not the same as proving it caused the break, and the gate must not claim it.
case "$OUT" in
  *"DOES NOT CLAIM THE NAMED TICKET BROKE THEM"*)
    ok "1g. …and it does NOT claim the named ticket caused it (S157's discipline, kept)" ;;
  *) bad "1g. the detail overclaims attribution: $OUT" ;;
esac
# A gate that is red for collateral must NOT hand self-heal a culprit it cannot
# verify — FSREG is the attribution channel and it stays empty.
FSREG="$(printf '%s\n' "$OUT" | sed -n 's/^FSREG=//p' | tail -1)"
[ -z "$FSREG" ] \
  && ok "1h. …and FULL_SUITE_REGRESSED stays EMPTY: no ticket is handed to self-heal on an unproven premise" \
  || bad "1h. a collateral failure was attributed to '$FSREG'"
[ -s "$TMP/breaks/signal.txt" ] && grep -q 'frame.test.js' "$TMP/breaks/signal.txt" \
  && ok "1i. …and the captain's signal file carries it, not just stderr" \
  || bad "1i. the gate signal does not carry the collateral failure"

# =============================================================================
# 2. THE MUST-NOT-FIRE DIRECTION. A ticket that breaks nothing must still pass,
#    or this gate stops every honest mission in the factory.
# =============================================================================
mkfix "$TMP/clean" clean
OUT="$(gate "$TMP/clean")"
[ "$(fsrc "$OUT")" = 0 ] \
  && ok "2a. a ticket that breaks NOTHING still passes, with the collateral leg ON" \
  || bad "2a. a clean ticket was failed by the collateral leg (FSRC=$(fsrc "$OUT")): $OUT"
# …and it did real work: a green that ran nothing would prove nothing.
case "$OUT" in
  *"undeclared test file(s) selected by blast radius"*"NOT a whole-repository run"*)
    ok "2b. …and the green SAYS what it checked, how it chose, and that it is NOT a whole-repo run" ;;
  *) bad "2b. the green gate makes no statement about its own bound: $OUT" ;;
esac
case "$OUT" in
  *"plus 1 undeclared test file"*|*"plus 2 undeclared test file"*)
    ok "2c. …and names a non-zero count, so the leg demonstrably ran" ;;
  *) bad "2c. the green gate ran no collateral files, so 2a is vacuous: $OUT" ;;
esac

# =============================================================================
# 3. A TEST ANOTHER TICKET DECLARED IS NOT THIS LEG'S BUSINESS.
#    Its owner's leg already re-runs it, and a failure there is attributed to
#    that owner — which is the gate's existing, proven behaviour.
# =============================================================================
mkfix "$TMP/declared" declared
OUT="$(gate "$TMP/declared")"
[ "$(fsrc "$OUT")" = 1 ] \
  && ok "3a. the red is still caught when t-002 declares frame.test.js" \
  || bad "3a. expected FSRC=1, got '$(fsrc "$OUT")': $OUT"
FSREG="$(printf '%s\n' "$OUT" | sed -n 's/^FSREG=//p' | tail -1)"
[ "$FSREG" = t-002 ] \
  && ok "3b. …and it is attributed to t-002, its DECLARED OWNER, by the existing leg" \
  || bad "3b. expected FSREG=t-002 (the owner), got '$FSREG': $OUT"
case "$OUT" in
  *"COLLATERAL FAILURE"*) bad "3c. the collateral leg re-ran a file its owner already runs" ;;
  *) ok "3c. …and the collateral leg did NOT duplicate its owner's run" ;;
esac

# =============================================================================
# 4. NO RECORDED COMMIT RANGE → SKIPPED WITH A REASON, NEVER A SILENT PASS.
#    This is the honest-bound requirement: the leg cannot read what a ticket
#    changed without .commit-base / .commit-sha, and must SAY so.
# =============================================================================
mkfix "$TMP/norange" norange
OUT="$(gate "$TMP/norange")"
[ "$(fsrc "$OUT")" = 0 ] \
  && ok "4a. a ticket with no recorded commit range does not fail the gate" \
  || bad "4a. a missing commit range failed the gate (FSRC=$(fsrc "$OUT")): $OUT"
case "$OUT" in
  *"NOT CHECKED"*"no recorded commit range"*)
    ok "4b. …and the gate SAYS it could not check it, naming why" ;;
  *) bad "4b. the skip is SILENT — the exact failure mode this session exists to end: $OUT" ;;
esac

# =============================================================================
# 6. FIX ROUND 1 / C1 — THE CAP MUST NOT BE ABLE TO DROP THE RED FILE.
#
# MEASURED BY THE TESTER AGAINST ROUND 1: 45 clean extras plus one broken
# `tests/frame.test.js`, default cap — the first 40 ALPHABETICALLY were kept, the
# broken file sorted after them, was never run, and the verdict was FSRC=0 with
# an honest-looking `BOUND HIT`. Renaming it `aaa-broken.test.js` turned the
# same fixture red. A sample that can omit the file the session was built around
# is not a bound, it is a lottery.
#
# This case rebuilds exactly that: the red file is named so it sorts LAST, and
# the cap is squeezed to 2 so there is no room for luck.
# =============================================================================
mkpkgfix "$TMP/cap"
# ROUND-1 BEHAVIOUR, REPRODUCED: with the cap squeezed to 2 and 45 decoys that
# all sort alphabetically first, an alphabetical selection runs two decoys and
# never reaches `apps/web/src/frame.test.js`.
OUT="$(gate "$TMP/cap" LCARS_COLLATERAL_MAX=2 LCARS_COLLATERAL_TOTAL=2)"
[ "$(fsrc "$OUT")" = 1 ] \
  && ok "6a. at cap=2 with 45 alphabetically-earlier decoys the RED file is still run" \
  || bad "6a. the cap dropped the red file and the gate went GREEN (FSRC=$(fsrc "$OUT")) — a lottery, not a bound: $OUT"
case "$OUT" in
  *apps/web/src/frame.test.js*) ok "6b. …and it is the file the gate names" ;;
  *) bad "6b. the gate named something else: $OUT" ;;
esac
case "$OUT" in
  *"apps/web/src/frame.test.js|adjacent"*)
    ok "6c. …selected on the ADJACENT tier, and the tier is RECORDED so nobody re-derives it" ;;
  *"apps/web/src/frame.test.js|"*) ok "6c. …and the tier it was selected under is RECORDED" ;;
  *) bad "6c. the tier record is missing: $OUT" ;;
esac
case "$OUT" in
  *"BOUND HIT"*) ok "6d. …and the bound that was hit is stated, not implied" ;;
  *) bad "6d. 46 candidates at cap=2 reported no bound: $OUT" ;;
esac
# A decoy must NOT have crowded it out: at cap=2 only two files ran at all.
RAN="$(printf '%s' "$OUT" | sed -n 's/.*\([0-9]*\) collateral file(s) were run.*/\1/p' | tail -1)"
case "$OUT" in
  *"2 collateral file(s) were run"*) ok "6e. …and exactly 2 ran, so the cap really was in force" ;;
  *) bad "6e. the cap did not bound the run: $OUT" ;;
esac
# THE SAME FIXTURE WITH THE RANKING ABLATED is the other half of the proof, and
# it lives in the ablation script (A9), not here: this suite must stay honest
# about what IT measures.

# =============================================================================
# 7. FIX ROUND 1 / C2 — "THE PACKAGE" MUST NEVER SILENTLY MEAN "THE WHOLE REPO".
#
# MEASURED BY THE TESTER AGAINST ROUND 1: `package_of_relpath` returns "" when no
# `package.json` is found and the leg read that as the repo root, so a ticket
# touching ANY root-level file put the entire tree in scope — 572 test files in
# LCARS's own repo, the first 40 alphabetically being LCARS's own suites. That
# is S308/B1-ROOT, which this leg's own header cites as the thing it avoids.
# =============================================================================
mkfix "$TMP/rootscope" clean
# A ticket that changes ONLY a repository-root file, in a repo with 30 unrelated
# test files. ROOT-SCOPE MODE must refuse the alphabetical fill entirely.
#
# THE DECOYS MUST PRE-EXIST THE TICKET'S COMMIT RANGE. Committed WITH it they are
# test files the commit TOUCHED but never declared, which is tier `touched` and
# correctly in scope — the first version of this case did that and measured 30
# files, reading as the C2 disaster when it was the fixture.
i=0
while [ "$i" -lt 30 ]; do
  printf 'const { test } = require("node:test");\ntest("u %s", () => {});\n' "$i" \
    > "$TMP/rootscope/repo/tests/unrelated-$(printf '%02d' "$i").test.js"
  i=$((i + 1))
done
( cd "$TMP/rootscope/repo" && git add -A && git commit -qm decoys )
( cd "$TMP/rootscope/repo" && git rev-parse HEAD ) > "$TMP/rootscope/repo/.git/lcars/missions/m-001/tickets/t-001/.commit-base"
printf '# docs\n' > "$TMP/rootscope/repo/README.md"
( cd "$TMP/rootscope/repo" && git add -A && git commit -qm rootfile )
( cd "$TMP/rootscope/repo" && git rev-parse HEAD ) > "$TMP/rootscope/repo/.git/lcars/missions/m-001/tickets/t-001/.commit-sha"
OUT="$(gate "$TMP/rootscope")"
[ "$(fsrc "$OUT")" = 0 ] \
  && ok "7a. a root-level-only change does not fail the gate" \
  || bad "7a. a root-level change failed the gate: $OUT"
RAN="$(printf '%s' "$OUT" | sed -n 's/.*plus \([0-9]*\) undeclared test file(s).*/\1/p' | tail -1)"
if [ -n "$RAN" ] && [ "$RAN" -le 5 ]; then
  ok "7b. …and it ran $RAN file(s), not the 31 in the tree: the root is not an alphabetical fill"
else
  bad "7b. a root-level change pulled $RAN file(s) into scope — the C2 disaster is back: $OUT"
fi
case "$OUT" in
  *"ROOT-SCOPE MODE"*) ok "7c. …and the narrowing is SAID, not silent" ;;
  *) bad "7c. the root scope was used without saying so: $OUT" ;;
esac
# The repo-with-no-manifest-anywhere case: the scope is the changed file's own
# directory, which is narrower than a package, and that is said too.
mkfix "$TMP/nomanifest" clean
rm -f "$TMP/nomanifest/repo/package.json"
mkdir -p "$TMP/nomanifest/repo/lib"
printf 'module.exports = 1;\n' > "$TMP/nomanifest/repo/lib/thing.js"
( cd "$TMP/nomanifest/repo" && git add -A && git commit -qm nomanifest )
( cd "$TMP/nomanifest/repo" && git rev-parse HEAD~1 ) > "$TMP/nomanifest/repo/.git/lcars/missions/m-001/tickets/t-001/.commit-base"
( cd "$TMP/nomanifest/repo" && git rev-parse HEAD ) > "$TMP/nomanifest/repo/.git/lcars/missions/m-001/tickets/t-001/.commit-sha"
OUT="$(gate "$TMP/nomanifest")"
[ "$(fsrc "$OUT")" = 0 ] && ok "7d. a repo with NO package manifest anywhere still passes" \
                         || bad "7d. a manifest-less repo failed the gate: $OUT"
case "$OUT" in
  *"OWN DIRECTORY"*|*"ROOT-SCOPE MODE"*)
    ok "7e. …and the scope it fell back to is named in the record" ;;
  *) bad "7e. a manifest-less repo narrowed silently: $OUT" ;;
esac

# =============================================================================
# 8. FIX ROUND 1 / C3 — AN ENVIRONMENT FAULT IS NOT A RED TIP.
#
# MEASURED BY THE TESTER AGAINST ROUND 1: an undeclared test failing only on a
# MISSING MODULE produced "RED at the branch tip", FSRC=1 and
# FSPICK=t-001|unresolved-last-built — a reconcile worker dispatched to fix a
# TOOLCHAIN. The collateral verdict returned BEFORE both environment classifiers,
# so FULL_SUITE_ENV_FAULT was never set and self_heal's guard never fired. That
# is #93, reintroduced through a new door.
# =============================================================================
mkfix "$TMP/envfault" clean
# An undeclared test in scope that cannot RUN: it requires a module that is not
# there. Same stem as the changed file, so it is tier `stem` and in scope.
cat > "$TMP/envfault/repo/tests/frame.test.js" <<'JS'
require("a-module-that-does-not-exist");
const { test } = require("node:test");
test("never reached", () => {});
JS
( cd "$TMP/envfault/repo" && git add -A && git commit -qm envfault )
# The commit range must cover the SOURCE change only, so the unrunnable test is
# in scope by STEM, not by having been touched.
( cd "$TMP/envfault/repo" && git rev-parse HEAD ) > "$TMP/envfault/repo/.git/lcars/missions/m-001/tickets/t-001/.commit-sha"
OUT="$(gate "$TMP/envfault")"
case "$OUT" in
  *"RED at the branch tip"*)
    bad "8a. a MISSING MODULE is still reported as a red tip — #93 is still open through the collateral leg: $OUT" ;;
  *"COULD NOT BE RUN"*)
    ok "8a. a test that cannot RUN is diagnosed as such, not as a red tip" ;;
  *) bad "8a. neither verdict was emitted (FSRC=$(fsrc "$OUT")): $OUT" ;;
esac
case "$OUT" in
  *"NO TICKET IS AT FAULT"*) ok "8b. …and it says no ticket is at fault" ;;
  *) bad "8b. the env diagnosis does not clear the tickets: $OUT" ;;
esac
case "$OUT" in
  *worktreeSetupCommand*) ok "8c. …and names the cure that can actually work" ;;
  *) bad "8c. the env diagnosis names no cure: $OUT" ;;
esac
# THE WHOLE POINT: no worker may be dispatched. An empty FULL_SUITE_REGRESSED is
# NOT enough — selfheal_regressor falls back to `unresolved-last-built` and names
# the last ticket anyway. Only FULL_SUITE_ENV_FAULT stops it, and the gate's own
# test hook does not print that, so this asserts the behaviour that depends on
# it: the event the gate emits is the env one, not a regression.
EVENTS="$TMP/envfault/repo/.git/lcars/missions/m-001/events.jsonl"
if [ -f "$EVENTS" ] && grep -q 'ticket_env_unprovisioned' "$EVENTS"; then
  ok "8d. …and it emits ticket_env_unprovisioned, which is what self-heal's guard reads"
else
  bad "8d. no ticket_env_unprovisioned event — self_heal_full_suite's guard will not fire"
fi
if [ -f "$EVENTS" ] && grep -q 'ticket_collateral_regression' "$EVENTS"; then
  bad "8e. it ALSO emitted a collateral regression — a toolchain fault recorded as a code fault"
else
  ok "8e. …and it did NOT emit a collateral regression for a toolchain fault"
fi

# =============================================================================
# 5. THE NAME. A name that overstates its guarantee is half the fault.
# =============================================================================
grep -q '^ticket_suites_regression_gate() {' "$SCRIPT" \
  && ok "5a. the gate is named ticket_suites_regression_gate" \
  || bad "5a. the gate still carries a name that claims a whole-repo run"
grep -q '^full_suite_gate() {' "$SCRIPT" \
  && bad "5b. full_suite_gate still exists — the overstated name was kept alongside" \
  || ok "5b. …and the overstated name is gone, not aliased"
# 5c/5d read what the gate PRINTS. Comment lines are stripped first: the rename
# is EXPLAINED in a comment, which necessarily quotes the old string, and a check
# that cannot tell an explanation from a claim would forbid explaining it.
CODE="$(grep -v '^[[:space:]]*#' "$SCRIPT")"
case "$CODE" in
  *"FULL-SUITE GATE"*) bad "5c. the gate still PRINTS 'FULL-SUITE GATE' to a human" ;;
  *) ok "5c. …and nothing it prints claims a full-suite run" ;;
esac
case "$CODE" in
  *"full-suite regression —"*) bad "5d. the captain's park headline still says 'full-suite regression'" ;;
  *) ok "5d. …nor does the headline the captain reads on a park" ;;
esac

echo
echo "collateral-regression: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
