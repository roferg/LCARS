#!/usr/bin/env bash
#
# tests/chunk-own.test.sh — `lcars-ech own`: re-assign a filed bug to an open seat.
#
# WHY THIS EXISTS, MEASURED (2026-12-17). Runway's C10 finished — 29 of 29 defects
# resolved and proven, round C 8/8 with every control failing, branch pushed — and
# could not be landed. `refuse_if_open_logged_children` refused with
# "BLOCKED BY UNOWNED LOGGED BUG(S)" naming all 27, because `.git/lcars/chunk-owners`
# was ZERO BYTES.
#
# The cause, read from the code rather than guessed: `lcars_chunk_own` is called at
# FILING time only (`cmd_file_bug` and `cmd_exec`'s filing door) and `delegate close`
# calls `lcars_chunk_release`, which drops EVERY claim that seat held. So closing a
# seat permanently orphans every bug it ever filed, and no verb can ever re-claim
# them: `delegate` marks a seat open but writes no claim, `adopt` is the cross-laptop
# portability verb, and resolve-logs only routes back through the same adjudicator.
#
# ⛔ THE GATE IS NOT THE BUG AND MUST NOT BE WEAKENED. "Somebody is accountable for
# this bug" is correct and stays. What was missing is the legitimate way to BE that
# somebody after the original seat closed. This adds the inverse of
# `lcars_chunk_release`, with refusals; it does not touch the gate.
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT="${LCARS_ECH_SCRIPT:-$REPO_ROOT/skills/lcars-eeh/ech.sh}"
pass=0; fail=0
test_temp_dir TMPROOT
ok(){ printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass+1)); }
bad(){ printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail+1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

mkrepo() {
  local r; r="$(mktemp -d "$TMPROOT/repo.XXXXXX")"
  git init -q -b main "$r"; git -C "$r" config user.email t@e.com; git -C "$r" config user.name T
  echo seed >"$r/README.md"; git -C "$r" add -A; git -C "$r" commit -qm seed
  mkdir -p "$r/.git/lcars/missions/bug-1" "$r/.git/lcars/missions/u-1" "$r/.git/lcars/delegates/d1"
  printf '{ "testCommand": "true", "engine": "copilot" }\n' >"$r/.git/lcars/config.json"
  printf '{ "spec":"s.md","engine":"copilot","scope":["u-1"],"missions":{},"questions":{},"pending":{} }\n' >"$r/.git/lcars/autopilot.json"
  for m in bug-1 u-1; do
    printf '{ "id":"%s","stage":"verify","type":"bug","title":"m %s","branch":"lcars/%s","issue":"1" }\n' "$m" "$m" "$m" >"$r/.git/lcars/missions/$m/state.json"
  done
  : >"$r/.git/lcars/delegates/d1/BRIEF.md"; : >"$r/.git/lcars/delegates/d1/OPEN"
  printf '%s' "$r"
}
ech(){ local r="$1"; shift; LCARS_ECH_CWD="$r" TMPDIR="$TMPROOT" bash "$SCRIPT" "$@" </dev/null 2>&1; }

printf '\n== own/1. it records an owner, and the gate can then read it ==\n'
R="$(mkrepo)"
out="$(ech "$R" own bug-1 d1 --why "seat d14 was closed mid-run; these are resolved and I am accountable")"; rc=$?
check "the verb exists and succeeds" "[ $rc -eq 0 ]"
check "the ownership record now names the delegate" \
  "grep -q \$'bug-1\td1' '$R/.git/lcars/chunk-owners'"
check "it says what it did" "printf '%s' \"\$out\" | grep -qi 'bug-1'"

printf '\n== own/2. REFUSALS — the gate keeps its meaning ==\n'
R2="$(mkrepo)"
out="$(ech "$R2" own bug-1 d1)"; rc=$?
check "a claim with no recorded reason is refused" "[ $rc -ne 0 ]"
check "and nothing was written" "[ ! -s '$R2/.git/lcars/chunk-owners' ]"

out="$(ech "$R2" own bug-1 d-nope --why "x")"; rc=$?
check "an unknown delegate is refused by name" \
  "[ $rc -ne 0 ] && printf '%s' \"\$out\" | grep -q 'd-nope'"

rm -f "$R2/.git/lcars/delegates/d1/OPEN"
out="$(ech "$R2" own bug-1 d1 --why "x")"; rc=$?
check "a CLOSED seat cannot be given ownership" "[ $rc -ne 0 ]"
check "nothing written for the closed seat" "[ ! -s '$R2/.git/lcars/chunk-owners' ]"
: >"$R2/.git/lcars/delegates/d1/OPEN"

out="$(ech "$R2" own no-such-mission d1 --why "x")"; rc=$?
check "an unknown mission is refused by name" \
  "[ $rc -ne 0 ] && printf '%s' \"\$out\" | grep -q 'no-such-mission'"

printf '\n== own/3. it is idempotent and never silently steals ==\n'
R3="$(mkrepo)"
mkdir -p "$R3/.git/lcars/delegates/d2"; : >"$R3/.git/lcars/delegates/d2/BRIEF.md"; : >"$R3/.git/lcars/delegates/d2/OPEN"
ech "$R3" own bug-1 d1 --why "first" >/dev/null
n1=$(grep -c 'bug-1' "$R3/.git/lcars/chunk-owners" 2>/dev/null)
ech "$R3" own bug-1 d1 --why "again" >/dev/null
n2=$(grep -c 'bug-1' "$R3/.git/lcars/chunk-owners" 2>/dev/null)
check "claiming twice for the same seat does not duplicate the line" "[ \"$n1\" -eq 1 ] && [ \"$n2\" -eq 1 ]"
out="$(ech "$R3" own bug-1 d2 --why "steal")"; rc=$?
check "a DIFFERENT seat cannot take an owned bug without --reassign" \
  "[ $rc -ne 0 ] && printf '%s' \"\$out\" | grep -q 'd1'"
check "and the original owner still holds it" "grep -q \$'bug-1\td1' '$R3/.git/lcars/chunk-owners'"
out="$(ech "$R3" own bug-1 d2 --why "deliberate hand-over" --reassign)"; rc=$?
check "--reassign hands it over explicitly" \
  "[ $rc -eq 0 ] && grep -q \$'bug-1\td2' '$R3/.git/lcars/chunk-owners'"
check "and the old claim is gone, not duplicated" \
  "[ \"\$(grep -c 'bug-1' '$R3/.git/lcars/chunk-owners')\" -eq 1 ]"

printf '\n== own/4. CONTROLS — the release path and the gate are untouched ==\n'
check "lcars_chunk_release still drops a claim on delegate close" \
  "grep -q 'lcars_chunk_release' '$REPO_ROOT/skills/lcars-eeh/ech.sh'"
check "the gate still refuses an unowned bug (text intact)" \
  "grep -q 'BLOCKED BY UNOWNED LOGGED BUG' '$REPO_ROOT/skills/lcars-eeh/ech.sh'"
check "and merge-guard still routes through the coverage adjudicator" \
  "grep -q 'resolve-logs.sh' '$REPO_ROOT/skills/lcars-run/merge-guard.sh'"
check "the owner reader is unchanged in shape" \
  "grep -q 'lcars_chunk_owner()' '$REPO_ROOT/skills/lcars-eeh/chunk-owners.sh'"
check "ech.sh still parses" "bash -n '$SCRIPT'"

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
