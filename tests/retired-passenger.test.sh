#!/usr/bin/env bash
#
# tests/retired-passenger.test.sh — a RETIRED passenger must not be fatal.
#
# MEASURED ON RUNWAY, 2026-12-17. C10 finished — 29 of 29 defects proven, round C
# 17 of 17 near-miss rows with both halves, suite one failure BETTER than origin,
# 13 of 14 merge conditions holding — and could not be approved.
#
# `lcars-ech retire` ARCHIVES a Mission directory to `archived-missions/<id>/` but
# LEAVES ITS ID IN THE PARENT'S `verifyPassengers`. resolve-logs' passenger loop
# reads only `$MISSIONS_DIR`, so the id resolves to nothing and the run does not
# refuse — it CRASHES: `sed: .../state.json: No such file or directory`, a Python
# FileNotFoundError, then "could not read passenger title". The parent can then
# never be approved, by any path, for ever.
#
# ⛔ THE GATE IS NOT THE BUG. "Every passenger is accounted for" is correct and
# stays. A retirement IS an accounting: `retire` already writes `retirement.json`
# carrying the recorded reason, and `retire --list` already enumerates them. This
# teaches the reader to see it. An archive WITHOUT a retirement.json is still fatal,
# and a live passenger that is not ready still fails exactly as before.
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RL="$REPO_ROOT/skills/lcars-resolve-logs/resolve-logs.sh"
pass=0; fail=0
test_temp_dir TMPROOT
ok(){ printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass+1)); }
bad(){ printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail+1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

mkrepo() {
  local r; r="$(mktemp -d "$TMPROOT/repo.XXXXXX")"
  git init -q -b main "$r"; git -C "$r" config user.email t@e.com; git -C "$r" config user.name T
  echo seed >"$r/README.md"; git -C "$r" add -A; git -C "$r" commit -qm seed
  local L="$r/.git/lcars"
  mkdir -p "$L/missions/parent" "$L/archived-missions"
  printf '{ "testCommand": "true", "engine": "copilot" }\n' >"$L/config.json"
  cat >"$L/missions/parent/state.json" <<JSON
{ "id":"parent","stage":"verify","type":"feature","title":"parent","branch":"main","issue":"1",
  "verifyPassengers":["bug-live","bug-gone"] }
JSON
  mkdir -p "$L/missions/bug-live"
  printf '{ "id":"bug-live","stage":"align","type":"bug","title":"a live passenger" }\n' >"$L/missions/bug-live/state.json"
  printf '%s' "$r"
}
archive_with_reason() { # repo id reason
  local L="$1/.git/lcars" id="$2"
  mkdir -p "$L/archived-missions/$id"
  printf '{ "id":"%s","stage":"align","type":"bug","title":"a retired passenger" }\n' "$id" \
    >"$L/archived-missions/$id/state.json"
  printf '{"reason":%s}\n' "$("$(command -v python3)" -c 'import json,sys;sys.stdout.write(json.dumps(sys.argv[1]))' "$3")" \
    >"$L/archived-missions/$id/retirement.json"
}
rl(){ local r="$1"; shift; (cd "$r" && bash "$RL" "$@" </dev/null 2>&1); }

printf '\n== retired/1. an archived passenger WITH a recorded reason is settled, not fatal ==\n'
R="$(mkrepo)"; archive_with_reason "$R" bug-gone "DELIVERED IN FULL BY sibling t-002, proven assertion-red"
out="$(rl "$R" check --parent parent)"; rc=$?
check "it does not crash on the missing mission directory" \
  "! printf '%s' \"\$out\" | grep -qiE 'No such file or directory|FileNotFoundError|could not read passenger title'"
check "the retired passenger is named" "printf '%s' \"\$out\" | grep -q 'bug-gone'"
check "and reported as retired, with its recorded reason visible" \
  "printf '%s' \"\$out\" | grep -qi 'retired' && printf '%s' \"\$out\" | grep -qi 'DELIVERED IN FULL'"

printf '\n== retired/2. CONTROLS — the gate keeps every bit of its meaning ==\n'
check "the LIVE passenger that is not ready still holds the gate shut" \
  "[ $rc -ne 0 ] && printf '%s' \"\$out\" | grep -q 'bug-live'"

R2="$(mkrepo)"
mkdir -p "$R2/.git/lcars/archived-missions/bug-gone"
printf '{ "id":"bug-gone","stage":"align","type":"bug","title":"archived with no reason" }\n' \
  >"$R2/.git/lcars/archived-missions/bug-gone/state.json"
out2="$(rl "$R2" check --parent parent)"; rc2=$?
check "an archive with NO retirement.json is still fatal — a disappearance is not a disposition" \
  "[ $rc2 -ne 0 ]"
check "and it says which passenger it could not account for" \
  "printf '%s' \"\$out2\" | grep -q 'bug-gone'"

R3="$(mkrepo)"
rm -rf "$R3/.git/lcars/missions/bug-live"
printf '{ "id":"parent","stage":"verify","type":"feature","title":"parent","branch":"main","issue":"1","verifyPassengers":["bug-gone"] }\n' \
  >"$R3/.git/lcars/missions/parent/state.json"
archive_with_reason "$R3" bug-gone "retired: superseded by its sibling, proven"
out3="$(rl "$R3" check --parent parent)"; rc3=$?
check "with EVERY passenger retired-with-reason the check passes" "[ $rc3 -eq 0 ]"

printf '\n== retired/3. the reader is taught, the writer is untouched ==\n'
check "resolve-logs now knows about the archive" \
  "grep -q 'archived-missions' '$RL'"
check "ridealong_ready still demands stage verify for a LIVE passenger" \
  "grep -q 'not verified: stage' '$RL'"
check "it still demands the fix commit on the parent branch" \
  "grep -q 'fix commit is not reachable on the parent branch' '$RL'"
check "resolve-logs.sh still parses" "bash -n '$RL'"

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
