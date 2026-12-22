#!/usr/bin/env bash
#
# tests/suite-watch.test.sh — S454: nothing ships unwatched.
#
# THE PROBLEM. The S453 survey measured all 261 top-level tests/*.test.sh
# suites for real and found only 10 of them run in CI
# (.github/workflows/ci.yml). The other 251 are watched only by whoever
# thinks to run them by hand — which is how Row 60 shipped with one broken
# suite nobody noticed, and how S453 found three more plus three that no
# longer start at all.
#
# "Gate all 261" IS NOT THE ANSWER. tests/harness.test.sh and the Python
# `unittest discover web/tests` run are excluded from CI ON PURPOSE
# (documented inherited failures / ~20-minute cost); seven suites exceed the
# 300s cage bound without being stuck (SURVEY.md); two more need a real
# dotnet/ruby toolchain the fast-suites runner does not provision. Excluding
# a suite for a STATED, CHECKABLE reason is a correct answer. Excluding it
# for no recorded reason — or because nobody got to it — is the fault this
# suite exists to catch.
#
# THE RULE THIS SUITE ENFORCES: every tests/*.test.sh suite is either
#   (a) CI-GATED — a real `run:` cage.py step against it in ci.yml, or
#   (b) REGISTERED — a row in tests/fixtures/suite-watch-register.json
#       naming why it is not, with a checkable fact (a count, a wall-clock
#       number, a log line) rather than an adjective.
# A suite that is NEITHER is refused. A suite that is BOTH is also refused —
# a register row for something CI already runs is a stale or lying claim.
#
# The predicate lives in tests/lib/suite_watch.py (so a human or a future
# suite can run it standalone); this file is PASS/FAIL English over it.
#
# THE CONTROL (why this file can be trusted, S441's lesson one level up: a
# guard nobody runs, or that cannot fail, is decoration). Section 1 checks
# the real repo. Section 2 builds THROWAWAY fixture trees and proves the
# SAME predicate goes both ways: covered (green), a planted suite with
# neither a gate nor a register row (red), the register EMPTIED outright
# (red), and a register row for an already-gated suite (red, the lying-row
# case) — then restores full coverage and proves it goes green again, so
# "refuses everything" cannot pass for a working gate.
#
#   bash tests/suite-watch.test.sh
#
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$REPO_ROOT/tests/lib/suite_watch.py"

pass=0; fail=0
ok()  { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad() { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }

# run_watch <repo-dir> -> sets WATCH_JSON, WATCH_EXIT
run_watch() {
  WATCH_JSON="$(python3 "$PY" "$1" 2>/tmp/suite-watch-stderr.$$)"
  WATCH_EXIT=$?
  rm -f "/tmp/suite-watch-stderr.$$"
}

jget() { # <field> -> reads WATCH_JSON
  python3 - "$1" <<PY
import json, sys
d = json.loads('''$WATCH_JSON''')
v = d[sys.argv[1]]
print(json.dumps(v))
PY
}

echo "suite-watch — every tests/*.test.sh suite is CI-gated or registered with a reason"

# --- section 1: the real repo -----------------------------------------------
echo
echo "-- section 1: the real repo's suites are all accounted for --"

run_watch "$REPO_ROOT"
if [ "$WATCH_EXIT" -eq 0 ]; then
  ok "1. suite_watch.py exits 0 against the real repo"
else
  bad "1. suite_watch.py exits $WATCH_EXIT against the real repo — uncovered/overlap: $(jget uncovered) / $(jget overlap)"
fi

total="$(jget total)"
if [ "$total" -gt 0 ]; then
  ok "1. found suites under tests/*.test.sh ($total)"
else
  bad "1. found zero suites — the glob is broken, this suite proves nothing"
fi

uncovered_n="$(jget uncovered | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')"
if [ "$uncovered_n" -eq 0 ]; then
  ok "1. zero suites are neither CI-gated nor registered"
else
  bad "1. $uncovered_n suite(s) are neither CI-gated nor registered: $(jget uncovered)"
fi

overlap_n="$(jget overlap | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')"
if [ "$overlap_n" -eq 0 ]; then
  ok "1. zero suites are both CI-gated AND registered (no stale/lying rows)"
else
  bad "1. $overlap_n suite(s) are both gated and registered: $(jget overlap)"
fi

stale_n="$(jget stale_register | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')"
if [ "$stale_n" -eq 0 ]; then
  ok "1. zero register rows name a suite file that does not exist"
else
  bad "1. $stale_n register row(s) name a suite that no longer exists: $(jget stale_register)"
fi

# register itself must be valid JSON with an object 'entries' — checked by
# suite_watch.py raising on load; confirm here it did not swallow a parse
# error by also reading it directly.
if python3 -c "
import json
d = json.load(open('$REPO_ROOT/tests/fixtures/suite-watch-register.json'))
assert isinstance(d.get('entries'), dict)
" 2>/dev/null; then
  ok "1. tests/fixtures/suite-watch-register.json parses as an object of entries"
else
  bad "1. tests/fixtures/suite-watch-register.json failed to parse"
fi

# --- section 2: the control --------------------------------------------------
echo
echo "-- section 2: the predicate can be proven wrong both ways --"

test_temp_dir CTRL
trap 'test_cleanup "$CTRL"' EXIT

mkdir -p "$CTRL/tests/fixtures" "$CTRL/.github/workflows"

write_suite() { printf '#!/usr/bin/env bash\ntrue\n' >"$CTRL/tests/$1.test.sh"; }
write_ci() { # <gated-name...>
  {
    echo "name: CI"
    echo "jobs:"
    echo "  fast-suites:"
    echo "    steps:"
    echo "      # a comment MENTIONING a suite name must not count as gating it:"
    echo "      # tests/mentioned-only.test.sh is excluded by design."
    for n in "$@"; do
      echo "      - name: tests/$n.test.sh"
      echo "        run: python3 tests/lib/cage.py 300 bash tests/$n.test.sh < /dev/null"
    done
  } >"$CTRL/.github/workflows/ci.yml"
}
write_register() { # <name:reason...>
  python3 - "$@" <<'PY' >"$CTRL/tests/fixtures/suite-watch-register.json"
import json, sys
entries = {}
for pair in sys.argv[1:]:
    name, _, reason = pair.partition(':')
    entries[name] = {"reason_code": "test", "detail": reason or "control fixture row"}
json.dump({"meta": {"purpose": "control fixture"}, "entries": entries}, sys.stdout)
PY
}

write_suite mentioned-only  # proves a bare comment mention is not a gate
write_suite a
write_suite b
write_suite c

# 2a. full coverage: a gated; b, c, mentioned-only registered (NOT a — it is
# already gated, and a register row for an already-gated suite is exactly
# the lying-row case 2d exercises on purpose).
write_ci a
write_register "b:control row" "c:control row" "mentioned-only:control row"
run_watch "$CTRL"
if [ "$WATCH_EXIT" -eq 0 ]; then
  ok "2a. fully covered throwaway tree is GREEN (predicate is not decoration-red-only)"
else
  bad "2a. fully covered throwaway tree should be green, got exit $WATCH_EXIT: $WATCH_JSON"
fi
mo_gated="$(jget gated | python3 -c "import json,sys; print('mentioned-only' in json.load(sys.stdin))")"
if [ "$mo_gated" = False ]; then
  ok "2a. a bare ci.yml COMMENT naming a suite is not read as gating it"
else
  bad "2a. a comment mention was misread as a real gate"
fi

# 2b. plant a brand-new suite, neither gated nor registered.
write_suite d
run_watch "$CTRL"
d_uncovered="$(jget uncovered | python3 -c "import json,sys; print('d' in json.load(sys.stdin))")"
if [ "$WATCH_EXIT" -ne 0 ] && [ "$d_uncovered" = True ]; then
  ok "2b. RED for a planted suite ('d') with no gate and no register row"
else
  bad "2b. planted unregistered suite 'd' did not turn the predicate red: exit=$WATCH_EXIT $WATCH_JSON"
fi

# 2c. the register is EMPTIED outright (the captain's named failure mode).
write_register  # no args -> empty entries
run_watch "$CTRL"
uncovered_now="$(jget uncovered)"
uncovered_is_bcdm="$(printf '%s' "$uncovered_now" | python3 -c 'import json,sys; v=json.load(sys.stdin); print(set(v) == {"b","c","d","mentioned-only"})')"
if [ "$WATCH_EXIT" -ne 0 ] && [ "$uncovered_is_bcdm" = True ]; then
  ok "2c. RED when the register is emptied — every previously-registered suite (b, c, d, mentioned-only) is now uncovered"
else
  bad "2c. emptying the register did not turn the predicate red as expected: exit=$WATCH_EXIT uncovered=$uncovered_now"
fi

# 2d. a register row for a suite CI ALREADY gates — a lying/stale row.
write_register "a:already gated, this row lies" "b:control row" "c:control row" "d:control row" "mentioned-only:control row"
run_watch "$CTRL"
a_overlap="$(jget overlap | python3 -c "import json,sys; print('a' in json.load(sys.stdin))")"
if [ "$WATCH_EXIT" -ne 0 ] && [ "$a_overlap" = True ]; then
  ok "2d. RED when a register row claims a suite ('a') that CI already gates"
else
  bad "2d. a gated+registered suite did not turn the predicate red: exit=$WATCH_EXIT $WATCH_JSON"
fi

# 2e. restore full coverage — proves 2b/2c/2d were not a broken comparison
# that can never pass (a check that always fails is as worthless as one
# that never does). 'a' stays OUT of the register — it is gated, not excused.
write_register "b:control row" "c:control row" "d:control row" "mentioned-only:control row"
run_watch "$CTRL"
if [ "$WATCH_EXIT" -eq 0 ]; then
  ok "2e. restoring full coverage over 'a, b, c, d, mentioned-only' is GREEN again"
else
  bad "2e. restored coverage should be green, got exit $WATCH_EXIT: $WATCH_JSON"
fi

echo
echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
