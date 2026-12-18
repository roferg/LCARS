#!/usr/bin/env bash
# Fast, SCOPED test for run.sh's S96 actionable failure classification.
#
# S96 turns the generic "the Test Writer produced no usable tests" into ONE named
# root-cause category, and refactors the three red-gate detectors into a shared
# DATA TABLE (rg_signature) WITHOUT changing their JS/Python verdicts.
#
# This drives the REAL functions through inert `run.sh` test-hook subcommands:
#   • classify-impl-failure-test   → classify_impl_failure (runner on stdin;
#                                     worker/files via env)
#   • red-gate-env-detect-test     → red_gate_env_failure        (regression)
#   • red-gate-compile-detect-test → red_gate_compile_failure    (regression)
#   • red-gate-resolution-detect-test → red_gate_resolution_failure (regression)
#
# OFFLINE + FREE: both worker CLIs are PATH shims; no models or network.
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -u

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="${LCARS_RUN_SCRIPT:-$REPO_ROOT/skills/lcars-run/run.sh}"

PASS=0; FAIL=0
ok()   { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
bad()  { FAIL=$((FAIL+1)); printf '  FAIL %s\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1; }

# classify runner_out [files_written] [worker_out] -> echoes the category
classify() {
  local runner="$1" files="${2:-}" worker="${3:-}"
  printf '%s' "$runner" | ( cd "$REPO_ROOT" \
    && LCARS_CLASSIFY_FILES="$files" LCARS_CLASSIFY_WORKER_OUT="$worker" \
       bash "$SCRIPT" classify-impl-failure-test )
}
expect_cat() { # label  expected  actual
  if [ "$2" = "$3" ]; then ok "$1"; else bad "$1 (expected '$2', got '$3')"; fi
}

# detector hooks return rc 0 = matched, 1 = not
env_detect()     { printf '%s' "$1" | ( cd "$REPO_ROOT" && bash "$SCRIPT" red-gate-env-detect-test ); }
compile_detect() { printf '%s' "$1" | ( cd "$REPO_ROOT" && bash "$SCRIPT" red-gate-compile-detect-test ); }
reso_detect()    { printf '%s' "$1" | ( cd "$REPO_ROOT" && bash "$SCRIPT" red-gate-resolution-detect-test ); }

echo "S96 classify_impl_failure — categories + precedence"

# S407: the process status, not empty output, distinguishes a CLI crash.
classify_rc() {
  printf '%s' "${2:-}" | ( cd "$REPO_ROOT" \
    && LCARS_CLASSIFY_WORKER_RC="$1" LCARS_CLASSIFY_PHRASE="${3:-}" \
       bash "$SCRIPT" classify-impl-failure-test )
}
expect_cat "S407. SIGILL is a crash, not empty-worker-output" \
  "worker-signal-crash" "$(classify_rc 132)"
crash_phrase="$(classify_rc 132 "" 1)"
case "$crash_phrase" in
  *SIGILL*"not transient"*"retrying will reproduce it"*)
    case "$crash_phrase" in
      *"likely a transient CLI failure"*) bad "S407. crash message must not invite transient retry" ;;
      *) ok "S407. crash message names SIGILL and warns retry reproduces it" ;;
    esac ;;
  *) bad "S407. crash message names SIGILL, is not transient and warns about retry ($crash_phrase)" ;;
esac
expect_cat "S407. rc0 empty-output message remains byte-for-byte unchanged" \
  "empty worker output (the worker produced no file and no output — likely a transient CLI failure, not a code problem)" \
  "$(classify_rc 0 "" 1)"
for pair in "134 SIGABRT" "139 SIGSEGV" "137 SIGKILL"; do
  set -- $pair
  case "$(classify_rc "$1" "" 1)" in
    *"$2"*"not transient"*) ok "S407. raw CLI rc $1 names $2" ;;
    *) bad "S407. raw CLI rc $1 must name $2" ;;
  esac
done
for rc in 0 124 127 130 143; do
  expect_cat "S407. normal/timeout/provision/cancel rc $rc is not a signal crash" \
    empty-worker-output "$(classify_rc "$rc")"
done
for rc in "" not-a-number 0132 000139 999999999999999999999999999999 256; do
  expect_cat "unknown recorded status '$rc' is distinct from empty output" \
    unknown-worker-status "$(classify_rc "$rc")"
  case "$(classify_rc "$rc" "" 1)" in
    *"worker exit status unknown"*"inspect"*) ok "unknown status '$rc' has an actionable diagnosis" ;;
    *) bad "unknown status '$rc' must explain missing status, not transient output" ;;
  esac
done
expect_cat "invalid numeric status cannot leak diagnostics into the category" \
  unknown-worker-status "$(classify_rc 000139 2>&1)"
expect_cat "invalid numeric status cannot leak diagnostics into the phrase" \
  "worker exit status unknown (missing or nonnumeric adapter record; inspect worker status recording before retrying)" \
  "$(classify_rc 000139 "" 1 2>&1)"

# 1. resolution failure for a ticket-CREATED path (a stub was written) → missing-new-module
RUNNER_MISSING='Error: Failed to resolve import "../src/state/themeStore" from "themeStore.test.ts". Does the file exist?'
expect_cat "1. resolution failure for a ticket-created path → missing-new-module" \
  "missing-new-module" \
  "$(classify "$RUNNER_MISSING" "$(printf 'tests/themeStore.test.ts\nstubs/src/state/themeStore.ts\n')")"

# 2. resolution failure for a NON-created / typo'd path (no matching stub) → bad-import-path
RUNNER_TYPO='Error: Failed to resolve import "../src/uitls" from "utils.test.ts". Does the file exist?'
expect_cat "2. resolution failure for a typo/non-created path → bad-import-path" \
  "bad-import-path" \
  "$(classify "$RUNNER_TYPO" "$(printf 'tests/utils.test.ts\n')")"

# 3. a test file WAS written but no coherent red across attempts (green-on-nothing) → over-broad-slice
RUNNER_GREEN='rc=0 (the quarantined-tests run exited 0 = GREEN, which the red gate rejects)
RED GATE — the quarantined suite PASSED with no implementation (exit 0). A contract that is green before anything is built proves nothing; the tests must FAIL first.'
expect_cat "3. test written but no coherent red → over-broad-slice" \
  "over-broad-slice" \
  "$(classify "$RUNNER_GREEN" "$(printf 'tests/theme.test.ts\n')")"

# 4. empty stdout/err + NO files written → empty-worker-output
expect_cat "4. empty output + no files → empty-worker-output" \
  "empty-worker-output" \
  "$(classify "" "" "")"

# 4a. NOISY-FILELESS: worker PRINTED output but wrote NO test file and the runner
#     produced nothing → over-broad-slice, NOT empty-worker-output (S98: empty ≠ bad).
#     The worker produced output, so calling it "no file AND no output" is factually
#     wrong; some signal is present (worker noise) so it is a bad/over-broad attempt.
expect_cat "4a. worker printed output but wrote no file → over-broad-slice (not empty)" \
  "over-broad-slice" \
  "$(classify "" "" "I read the ticket and thought about a suite but wrote nothing")"

# 4b. runner emitted some unmatched non-assertion output + no files + no worker → over-broad-slice
#     (signal present, so NOT the truly-empty #1 case).
expect_cat "4b. runner noise, no files, no worker → over-broad-slice (not empty)" \
  "over-broad-slice" \
  "$(classify "$(printf 'some runner chatter that matches no red-gate signature\n')" "" "")"

# 5a. env / runner-startup signatures → env-failure
expect_cat "5a. 'vitest: not found' → env-failure" \
  "env-failure" \
  "$(classify "$(printf 'sh: vitest: command not found\n')" "$(printf 'tests/x.test.ts\n')")"
expect_cat "5b. 'cd: <dir>: No such file or directory' (node_modules) → env-failure" \
  "env-failure" \
  "$(classify "$(printf 'node_modules missing — run install first\n')" "$(printf 'tests/x.test.ts\n')")"

# 5c. a normal assertion exhaustion (genuine red) → genuine-red-exhausted
RUNNER_ASSERT='FAIL  src/theme.test.ts > applies dark by default
AssertionError: expected 3 to be 4
Tests: 1 failed, 2 passed'
expect_cat "5c. normal assertion exhaustion → genuine-red-exhausted" \
  "genuine-red-exhausted" \
  "$(classify "$RUNNER_ASSERT" "$(printf 'tests/theme.test.ts\n')")"

# Precedence: env beats resolution (an unprovisioned runner is NOT a code fault)
RUNNER_ENV_AND_RESO='sh: vitest: command not found
Cannot find module ../src/foo'
expect_cat "precedence: env before resolution" \
  "env-failure" \
  "$(classify "$RUNNER_ENV_AND_RESO" "$(printf 'tests/x.test.ts\nstubs/src/foo.ts\n')")"

# 7. (S131) HONEST TERMINAL CATEGORY for the declared-setup include/placement trap.
#    (Live 2026-07-09: a declared vitest config with include: tests/** vs a test
#    relocated co-located → zero collected on every attempt → exhaustion was
#    misclassified as over-broad-slice, pointing the captain at a scoping problem
#    that doesn't exist.) Trigger: a declared setup was APPLIED this mission
#    (marker threaded by the caller as the 4th input / $LCARS_CLASSIFY_SETUP_APPLIED)
#    AND the runner output carries the zero-collect signature.
classify_setup() { # runner_out [files_written] -> echoes the category (setup applied)
  local runner="$1" files="${2:-tests/x.test.js}"
  printf '%s' "$runner" | ( cd "$REPO_ROOT" \
    && LCARS_CLASSIFY_FILES="$files" LCARS_CLASSIFY_SETUP_APPLIED=1 \
       bash "$SCRIPT" classify-impl-failure-test )
}
RUNNER_ZERO='SELF-SMOKE — your suite collected ZERO tests
 RUN  v1.6.1 /w/t-001/example-game
filter:  src/controls-hint.test.js
include: tests/**/*.test.{js,mjs,ts}
No test files found, exiting with code 1'
expect_cat "7a. zero-collect + setup applied → test-infra-mismatch" \
  "test-infra-mismatch" \
  "$(classify_setup "$RUNNER_ZERO")"
expect_cat "7b. zero-collect WITHOUT setup → over-broad-slice (genuine no-coherent-red keeps its name)" \
  "over-broad-slice" \
  "$(classify "$RUNNER_ZERO" "tests/x.test.js")"
expect_cat "7c. genuine assertion red + setup applied → genuine-red-exhausted (the flag alone never hijacks)" \
  "genuine-red-exhausted" \
  "$(classify_setup "$RUNNER_ASSERT")"
expect_cat "7d. hang marker + setup applied → suite-hang (hang precedence holds)" \
  "suite-hang" \
  "$(classify_setup 'SELF-SMOKE — your suite HUNG: the suite never settled within the hard timeout')"

echo
echo "S96 regression — the three detectors classify IDENTICALLY to today (byte-equivalent)"

# 6. env detector — real signatures still match; assertion diffs still DON'T (S83 fixtures)
env_detect 'sh: vitest: command not found' && ok "6. env: 'command not found' matches" \
  || bad "6. env: 'command not found' matches"
env_detect 'env: node: No such file or directory' && ok "6. env: missing interpreter matches" \
  || bad "6. env: missing interpreter matches"
env_detect 'node_modules missing — run install first' && ok "6. env: missing node_modules matches" \
  || bad "6. env: missing node_modules matches"
env_detect 'AssertionError: expected 3 to be 4' && bad "6. env: assertion diff must NOT match" \
  || ok "6. env: assertion diff must NOT match"
env_detect "AssertionError: expected 'ok' to equal 'command not found'" \
  && bad "6. env: quoted 'command not found' assertion must NOT match" \
  || ok "6. env: quoted 'command not found' assertion must NOT match"

# 6. compile/resolution detector — real vite/vitest resolution + syntax still match; assertions don't
compile_detect 'Error: Failed to load url ./utils.js (resolved id: ./utils.js). Does the file exist?' \
  && ok "6. compile: 'Failed to load url' matches" || bad "6. compile: 'Failed to load url' matches"
compile_detect 'SyntaxError: Unexpected token' && ok "6. compile: SyntaxError matches" \
  || bad "6. compile: SyntaxError matches"
compile_detect 'AssertionError: expected 5 to be 999' && bad "6. compile: assertion must NOT match" \
  || ok "6. compile: assertion must NOT match"
compile_detect 'TypeError: rectCenter is not a function' \
  && bad "6. compile: undefined-symbol fail-first must NOT match" \
  || ok "6. compile: undefined-symbol fail-first must NOT match"

# 6. resolution detector (newly exposed) — matches the module-resolution subset only
reso_detect 'Error: Failed to load url ./utils.js. Does the file exist?' \
  && ok "6. resolution: 'Failed to load url' matches" || bad "6. resolution: 'Failed to load url' matches"
reso_detect 'Rollup failed to resolve import "./x"' && ok "6. resolution: Rollup matches" \
  || bad "6. resolution: Rollup matches"
reso_detect 'SyntaxError: Unexpected token' && bad "6. resolution: pure SyntaxError must NOT match" \
  || ok "6. resolution: pure SyntaxError must NOT match"
reso_detect 'AssertionError: expected 5 to be 999' && bad "6. resolution: assertion must NOT match" \
  || ok "6. resolution: assertion must NOT match"

# 6. Python arm regression (ModuleNotFoundError = env; IndentationError = compile)
env_detect 'ModuleNotFoundError: No module named pytest' && ok "6. env: Python ModuleNotFoundError matches" \
  || bad "6. env: Python ModuleNotFoundError matches"
compile_detect 'IndentationError: unexpected indent' && ok "6. compile: Python IndentationError matches" \
  || bad "6. compile: Python IndentationError matches"

# ==========================================================================
# S192 — `make:` DIAGNOSTICS THAT MEAN THE RUNNER NEVER RAN
#
# THE DEFECT (ledgered by S193 as L2, INHERITED — byte-identical at HEAD —
# and adopted into S192 because it sits on the arm the capstone drives live).
# The greenfield python foundation seeds `make test` as the mission's
# testCommand. On ticket 2's PARENT commit the Makefile (or its target, or the
# venv the recipe execs) does not exist yet, so make prints its OWN diagnostic
# and exits non-zero. NOT ONE arm of the env pattern matched those, so
# proof_parent_red_kind fell through to `runner-red` — which the flip-flop gate
# reads as PROOF that a genuine test ran and failed. A parent commit with no
# runner manufactured a flip-flop that never happened.
#
# THE CRUX, and the reason every buffer below is CAPTURED from a real `make`
# run at test time rather than typed from memory: make prints the SAME
# recipe-failed line (`make: *** [test] Error 1`) whether its recipe could not
# be EXECUTED at all or whether it ran a real test runner that failed an
# assertion. Only make's own *runner-absent* lines discriminate, so those are
# what the env arm matches — never the exit-status line, never `Error 1`.
# MEASURED HERE: GNU Make 3.81 (macOS /usr/bin/make) reports a failed exec as
# `Error 1`; GNU Make 4.4.1 reports the same failure as `Error 127`. An
# exit-code rule would therefore be wrong on 3.81 in one direction and is
# unnecessary on 4.4.1 in the other.
#
# Offline and free: `make` is a local binary, each capture is a few
# milliseconds, and nothing here spawns a worker or touches the network.
# ==========================================================================
echo
echo "S192 — make's own runner-absent diagnostics are ENV failures (REAL make, captured here)"

MKROOT="$REPO_ROOT/.s407/classify-make-$$"
mkdir -p "$MKROOT"
trap 'test_cleanup "$MKROOT"' EXIT

mk_run() { # make-bin  case-name  makefile-content ('' = no Makefile) → REAL bytes
  local mkbin="$1" name="$2" content="$3" d="$MKROOT/$2"
  mkdir -p "$d"
  [ -n "$content" ] && printf '%s' "$content" > "$d/Makefile"
  ( cd "$d" && "$mkbin" test 2>&1 )
}

# One body of proofs, run against EVERY make on this box (`make` and, when
# installed, `gmake` — GNU 3.81 and 4.x phrase and quote these differently:
# 3.81 writes `No rule to make target \`test'` with a backtick, 4.x writes
# `'test'`, and 4.x adds `[Makefile:2: test]` where 3.81 writes `[test]`).
make_arm_proofs() { # make-bin  label
  local mkbin="$1" L="$2" cap

  cap="$(mk_run "$mkbin" "$L-norule" '')"
  env_detect "$cap" \
    && ok "M1 ($L). no Makefile at all → 'No rule to make target' is an env failure" \
    || bad "M1 ($L). runner-absent 'No rule to make target' NOT kinded env: $(printf '%s' "$cap" | tr '\n' '|')"

  cap="$(mk_run "$mkbin" "$L-notarget" "$(printf 'all:\n\t@echo hi\n')")"
  env_detect "$cap" \
    && ok "M2 ($L). Makefile present but NO test target → env failure" \
    || bad "M2 ($L). missing test target NOT kinded env: $(printf '%s' "$cap" | tr '\n' '|')"

  cap="$(mk_run "$mkbin" "$L-nointerp" "$(printf 'test:\n\t.venv/bin/python -m unittest discover\n')")"
  env_detect "$cap" \
    && ok "M3 ($L). recipe's interpreter is absent → env failure" \
    || bad "M3 ($L). absent interpreter NOT kinded env: $(printf '%s' "$cap" | tr '\n' '|')"

  cap="$(mk_run "$mkbin" "$L-nobin" "$(printf 'test:\n\tlcars-s192-no-such-runner\n')")"
  env_detect "$cap" \
    && ok "M4 ($L). recipe's binary is absent (make execs it directly) → env failure" \
    || bad "M4 ($L). absent binary NOT kinded env: $(printf '%s' "$cap" | tr '\n' '|')"

  cap="$(mk_run "$mkbin" "$L-shellcnf" "$(printf 'test:\n\tlcars-s192-no-such-runner && echo done\n')")"
  env_detect "$cap" \
    && ok "M5 ($L). recipe's binary absent via the SHELL (command not found) → env failure" \
    || bad "M5 ($L). shell command-not-found NOT kinded env: $(printf '%s' "$cap" | tr '\n' '|')"

  mkdir -p "$MKROOT/$L-submake/sub"
  printf 'all:\n\t@echo hi\n' > "$MKROOT/$L-submake/sub/Makefile"
  cap="$(mk_run "$mkbin" "$L-submake" "$(printf 'test:\n\t$(MAKE) -C sub test\n')")"
  env_detect "$cap" \
    && ok "M6 ($L). SUB-make prefix (make[1]:/gmake[1]:) → env failure" \
    || bad "M6 ($L). sub-make prefix NOT kinded env: $(printf '%s' "$cap" | tr '\n' '|')"

  # THE LOAD-BEARING NEGATIVE: make's recipe RAN a real test runner and that
  # runner failed an assertion. make still prints `*** [test] Error 1`. This is
  # a GENUINE red and the gate must keep reading it as proof.
  if have python3; then
    local d="$MKROOT/$L-genuine"
    mkdir -p "$d/tests"
    printf 'import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual(1 + 1, 3)\n' > "$d/tests/test_x.py"
    cap="$(mk_run "$mkbin" "$L-genuine" "$(printf 'test:\n\tpython3 -m unittest discover -s tests\n')")"
    if printf '%s' "$cap" | grep -q 'FAILED (failures=1)'; then
      if env_detect "$cap"; then
        bad "M7 ($L). A GENUINE RED WAS SWALLOWED AS AN ENV FAILURE: $(printf '%s' "$cap" | tr '\n' '|')"
      else ok "M7 ($L). recipe RAN a real runner that failed an assertion → NOT env (still a genuine red)"; fi
      expect_cat "M7b ($L). …and it classifies as a genuine assertion red" \
        "genuine-red-exhausted" "$(classify "$cap" "$(printf 'tests/test_x.py\n')")"
    else
      bad "M7 ($L). the captured buffer is not a real unittest failure — M7 proves nothing"
    fi
  else
    printf '  SKIP M7 (%s). python3 absent — the genuine-red-under-make negative did NOT run\n' "$L"
  fi
}

MK_BIN="$(command -v make 2>/dev/null || true)"
GMK_BIN="$(command -v gmake 2>/dev/null || true)"
if [ -n "$MK_BIN" ]; then make_arm_proofs "$MK_BIN" "make"
else printf '  SKIP make not installed — the S192 make-arm proofs did NOT run\n'; fi
if [ -n "$GMK_BIN" ]; then make_arm_proofs "$GMK_BIN" "gmake"
else printf '  SKIP gmake not installed — the gmake-prefix proofs did NOT run\n'; fi

# --- the anchor is load-bearing: a QUOTED phrase mid-line must never fire ----
# S185 and S193 both shipped defects that came from unanchored matching, so the
# new forms are anchored on make's OWN line-start prefix exactly like the npm
# and shell forms. These attack strings are deliberately HAND-WRITTEN: they are
# not tool transcripts, they are what a test asserting ON make's error text
# looks like when it fails, and the gate must still call that a genuine red.
ATT1="AssertionError: expected 'ok' to equal \"make: *** No rule to make target 'test'.  Stop.\""
env_detect "$ATT1" \
  && bad "M8. an assertion QUOTING make's no-rule text mid-line matched the env arm" \
  || ok "M8. an assertion QUOTING make's no-rule text mid-line does NOT match"
ATT2="$(printf -- '-      expect(err).toBe("make: .venv/bin/python: No such file or directory")\n+      expect(err).toBe("ok")\n')"
env_detect "$ATT2" \
  && bad "M9. a DIFF quoting make's missing-interpreter line matched the env arm" \
  || ok "M9. a DIFF quoting make's missing-interpreter line does NOT match"
ATT3="$(printf 'No rule to make target %stest%s.  Stop.\n' "'" "'")"
env_detect "$ATT3" \
  && bad "M10. the bare phrase with NO make: prefix matched the env arm" \
  || ok "M10. the bare phrase with no make: prefix does NOT match (the prefix is the anchor)"
ATT4="$(printf 'FAIL: test_make_error (tests.test_msg.T)\nAssertionError: %smake: *** [test] Error 1%s != %sok%s\n' "'" "'" "'" "'")"
env_detect "$ATT4" \
  && bad "M11. an assertion quoting make's recipe-failed line matched the env arm" \
  || ok "M11. an assertion quoting make's recipe-failed line does NOT match"

# --- the exit-status line NEVER decides -------------------------------------
# `Error 1` is what BOTH a dead exec (3.81) and a genuine assertion red (every
# make) print, so it must not be matched on its own in either direction.
env_detect "$(printf 'make: *** [Makefile:2: test] Error 1\n')" \
  && bad "M12. make's bare 'Error 1' line was treated as an env failure" \
  || ok "M12. make's bare 'Error 1' line alone is NOT an env failure"
env_detect "$(printf 'make: *** [test] Error 2\n')" \
  && bad "M13. make's bare 'Error 2' line was treated as an env failure" \
  || ok "M13. make's bare 'Error 2' line alone is NOT an env failure"

echo
echo "S407 — real Implement invocation, retry and park (offline CLI shims)"
FIXTURE="$REPO_ROOT/.s407/classify-fixture-$$"
mkdir -p "$FIXTURE/bin" "$FIXTURE/scratch"
trap 'test_cleanup "$FIXTURE" "$MKROOT"' EXIT
cat >"$FIXTURE/bin/claude" <<'SH'
#!/usr/bin/env bash
model=""
for arg in "$@"; do [ "$arg" = "--model" ] && model="--model"; done
printf '%s %s\n' "${0##*/}" "$model" >>"$S407_CALLS"
exit "${S407_RC:-132}"
SH
cp "$FIXTURE/bin/claude" "$FIXTURE/bin/copilot"
chmod +x "$FIXTURE/bin/claude" "$FIXTURE/bin/copilot"
export PATH="$FIXTURE/bin:$PATH"
export TMPDIR="$FIXTURE/scratch"

new_crash_repo() {
  local repo="$FIXTURE/$1"
  mkdir -p "$repo"
  mkdir -p "$repo/product"
  cp -R "$REPO_ROOT/skills" "$repo/product/skills"
  cp -R "$REPO_ROOT/lib" "$repo/product/lib"
  cp "$REPO_ROOT/VERSION" "$repo/product/VERSION"
  git init -q "$repo"
  printf 'base\n' >"$repo/base.txt"
  printf 'Offline process-status fixture.\n' >"$repo/CONTEXT.md"
  ( cd "$repo" && git add base.txt CONTEXT.md \
    && git -c user.name=Fixture -c user.email=fixture@example.invalid commit -qm fixture \
    && git checkout -qb lcars/m1 )
  mkdir -p "$repo/.git/lcars/missions/m1/tickets/t-001"
  printf '{"testCommand":"true"}\n' >"$repo/.git/lcars/config.json"
  printf '{\n  "id": "m1",\n  "title": "crash fixture",\n  "stage": "implement",\n  "branch": "lcars/m1",\n  "workerBin": "copilot"\n}\n' \
    >"$repo/.git/lcars/missions/m1/state.json"
  printf '[{"id":"t-001","title":"test crash","description":"test crash","acceptanceCriteria":["worker completes"],"rationale":"fixture","relevantFiles":["base.txt"],"testFiles":["base.test"]}]\n' \
    >"$repo/.git/lcars/missions/m1/approved-plan.json"
  printf '[\n  {\n    "wave": 1,\n    "tickets": [\n      {"id":"t-001","issue":null}\n    ]\n  }\n]\n' \
    >"$repo/.git/lcars/missions/m1/waves.json"
  printf '%s' "$repo"
}
drive_crash_ticket() {
  local repo="$1"; shift
  ( cd "$repo" && env LCARS_GH_BIN=true LCARS_WORKER_BIN=copilot \
    LCARS_TEST_CMD=true LCARS_WORKER_HANG_SECS=0 LCARS_USAGE_CAPTURE=0 \
    S407_CALLS="$repo/.git/calls.log" "$@" \
    bash "$SCRIPT" implement-ticket --mission m1 --ticket t-001 ) >"$repo/.git/drive.log" 2>&1
  DRIVE_RC=$?
  cat "$repo/.git/drive.log"
}
call_count() { [ ! -f "$1/.git/calls.log" ] && printf 0 || wc -l <"$1/.git/calls.log" | tr -d ' '; }
assert_crash_parked() {
  local repo="$1" label="$2"
  if [ "$DRIVE_RC" -eq 0 ] \
    && grep -q 'Ticket t-001 parked awaiting-human: worker engine copilot crashed on SIGILL' "$repo/.git/drive.log" \
    && python3 - "$repo/.git/lcars/missions/m1" <<'PY'
import json, pathlib, sys
mission = pathlib.Path(sys.argv[1])
state = json.loads((mission / "state.json").read_text())
events = [json.loads(line) for line in (mission / "events.jsonl").read_text().splitlines()]
flag = [event for event in events if event["type"] == "ticket_flagged"][-1]
assert state["awaitingHuman"] is True
assert flag["data"]["sessions"] == 0
assert flag["data"]["ticket"] == "t-001"
PY
  then ok "$label"; else bad "$label"; fi
}
drive_crash_stage() {
  local repo="$1"; shift
  ( cd "$repo" && env LCARS_GH_BIN=true LCARS_WORKER_BIN=copilot \
    LCARS_TEST_CMD=true LCARS_WORKER_HANG_SECS=0 LCARS_USAGE_CAPTURE=0 \
    LCARS_NOTIFY=true LCARS_VERSION_CHECK=0 S407_CALLS="$repo/.git/calls.log" "$@" \
    bash product/skills/lcars-run/run.sh implement --mission m1 ) >"$repo/.git/stage.log" 2>&1
  STAGE_RC=$?
  cat "$repo/.git/stage.log"
}
answer_crash_ticket() {
  local repo="$1"; shift
  local answer_flags=(--no-change)
  [ -z "${S407_CHANGED:-}" ] || answer_flags=(--changed "$S407_CHANGED")
  ( cd "$repo" && env LCARS_GH_BIN=true LCARS_WORKER_BIN=copilot \
    LCARS_TEST_CMD=true LCARS_WORKER_HANG_SECS=0 LCARS_USAGE_CAPTURE=0 \
    LCARS_NOTIFY=true LCARS_VERSION_CHECK=0 S407_CALLS="$repo/.git/calls.log" "$@" \
    bash product/skills/lcars-respond/respond.sh answer --mission m1 \
      --answer "Retry after inspecting the engine" "${answer_flags[@]}" ) >"$repo/.git/answer.log" 2>&1
  ANSWER_RC=$?
  cat "$repo/.git/answer.log"
}

repo="$(new_crash_repo bounded)"
drive_crash_ticket "$repo"
expect_cat "S407. one SIGILL gets a retry, the second parks without a third hire" 2 "$(call_count "$repo")"
expect_cat "S407. crash cap parks successfully, never Stage-stops" 0 "$DRIVE_RC"
md="$repo/.git/lcars/missions/m1"
if grep -q '"awaitingHuman": *true' "$md/state.json" \
  && grep -q '"type": *"ticket_flagged"' "$md/events.jsonl"; then
  ok "S407. identical crashes use existing awaiting-human ticket_flagged path"
else bad "S407. identical crashes must use existing awaiting-human ticket_flagged path"; fi
STATUS_OUT="$( cd "$repo" && LCARS_VERSION_CHECK=0 LCARS_GH_BIN=true \
  bash "$REPO_ROOT/skills/lcars-status/status.sh" )"
printf '%s\n' "$STATUS_OUT"
case "$STATUS_OUT" in
  *"engine copilot crashed on SIGILL"*"2 identical crashes"*"not a code failure"*)
    ok "S407. status names engine, signal and persisted crash count" ;;
  *) bad "S407. status must distinguish engine crash from failed proof gates" ;;
esac
DRIVER_OUT="$( cd "$repo" && LCARS_VERSION_CHECK=0 LCARS_GH_BIN=true LCARS_NOTIFY=true \
  S407_CALLS="$repo/.git/calls.log" bash "$SCRIPT" drive --mission m1 )"
printf '%s\n' "$DRIVER_OUT"
case "$DRIVER_OUT" in
  *"parked awaiting-human: worker engine copilot crashed on SIGILL"*"2 identical crashes"*)
    case "$DRIVER_OUT" in
      *"was rejected by the proof gates"*) bad "S407. driver falsely blames proof gates for crash" ;;
      *) ok "S407. driver reports crash/count and parking, not a proof failure" ;;
    esac ;;
  *) bad "S407. driver must report crash/count and parking" ;;
esac
expect_cat "S407. status and driver do not spawn workers at the crash gate" 2 "$(call_count "$repo")"
drive_crash_ticket "$repo"
expect_cat "S407. redrive of capped signature hires no more workers" 2 "$(call_count "$repo")"
assert_crash_parked "$repo" "S407. capped redrive actually PARKED with zero sessions"
# Even navigation/context generation must not hire a worker for a capped ticket.
( cd "$repo" && git rm -q CONTEXT.md \
  && git -c user.name=Fixture -c user.email=fixture@example.invalid commit -qm "fixture without context" )
drive_crash_ticket "$repo"
expect_cat "S407. capped redrive cannot spawn a context-pack worker either" 2 "$(call_count "$repo")"
assert_crash_parked "$repo" "S407. context-free capped redrive actually PARKED with zero sessions"
drive_crash_stage "$repo"
expect_cat "S407 R2. capped stage skips context hire and parks successfully" 0 "$STAGE_RC"
expect_cat "S407 R2. capped stage without CONTEXT hires nothing" 2 "$(call_count "$repo")"
answer_crash_ticket "$repo"
expect_cat "S407 R2. unchanged-engine answer auto-drive parks successfully" 0 "$ANSWER_RC"
expect_cat "S407 R2. unchanged-engine answer cannot hire stage context" 2 "$(call_count "$repo")"
answer_crash_ticket "$repo"
expect_cat "S407 R2. second unchanged-engine answer cannot renew context spend" 2 "$(call_count "$repo")"
# Earlier no-runner/greenfield walls must not obscure a known capped engine.
printf '{}\n' >"$repo/.git/lcars/config.json"
drive_crash_stage "$repo" LCARS_TEST_CMD=
expect_cat "S407 R2. capped stage with no runner retains engine-crash diagnosis" yes \
  "$(grep -q 'parked awaiting-human: worker engine copilot crashed on SIGILL' "$repo/.git/stage.log" && echo yes || echo no)"
drive_crash_ticket "$repo" LCARS_TEST_CMD=
expect_cat "S407 R2. capped direct ticket with no runner retains engine-crash diagnosis" yes \
  "$(grep -q 'parked awaiting-human: worker engine copilot crashed on SIGILL' "$repo/.git/drive.log" && echo yes || echo no)"

repo="$(new_crash_repo context-runnable)"
( cd "$repo" && git rm -q CONTEXT.md \
  && git -c user.name=Fixture -c user.email=fixture@example.invalid commit -qm "fixture without context" )
drive_crash_stage "$repo" LCARS_WORKER_TRIES=1
expect_cat "S407 R2. uncapped stage still attempts normal context setup" yes \
  "$(grep -q 'context source unresolved' "$repo/.git/stage.log" && [ "$(call_count "$repo")" -gt 0 ] && echo yes || echo no)"

repo="$(new_crash_repo across)"
drive_crash_ticket "$repo" LCARS_WORKER_TRIES=1
expect_cat "S407. first drive spends one crash session" 1 "$(call_count "$repo")"
drive_crash_ticket "$repo" LCARS_WORKER_TRIES=1
expect_cat "S407. single crash still gets its retry on the next drive" 2 "$(call_count "$repo")"
drive_crash_ticket "$repo" LCARS_WORKER_TRIES=1
expect_cat "S407. crash signature survives across drives and blocks a third hire" 2 "$(call_count "$repo")"
drive_crash_ticket "$repo" LCARS_WORKER_BIN=claude LCARS_WORKER_TRIES=1
expect_cat "S407. changing the injected engine allows its own first attempt" 3 "$(call_count "$repo")"
drive_crash_ticket "$repo" LCARS_WORKER_TRIES=1
expect_cat "S407. switching back cannot reset the original engine's cap" 3 "$(call_count "$repo")"

repo="$(new_crash_repo repaired)"
drive_crash_ticket "$repo"
S407_CHANGED="Inspected the binary; executable contents unchanged." answer_crash_ticket "$repo"
expect_cat "S407 R2. a claimed repair with unchanged binary cannot reset its cap" 2 "$(call_count "$repo")"
cp "$FIXTURE/bin/copilot" "$FIXTURE/bin/copilot-original"
sed 's/S407_RC:-132/S407_RC:-0/' "$FIXTURE/bin/copilot-original" >"$FIXTURE/bin/copilot"
S407_CHANGED="Replaced executable contents in place; raw default exit is now zero." \
  answer_crash_ticket "$repo" LCARS_WORKER_TRIES=1 LCARS_EMPTY_WORKER_TRIES=1
expect_cat "S407 R2. actual same-path binary repair permits one fresh bounded attempt" 3 "$(call_count "$repo")"
expect_cat "S407 R2. repaired rc0 worker reaches normal empty-output policy, not old SIGILL cap" yes \
  "$(grep -q 'empty-worker-output' "$repo/.git/lcars/missions/m1/events.jsonl" \
    && grep -q 'produced no output 1 times' "$repo/.git/answer.log" && echo yes || echo no)"
# The repaired generation gets a separate bounded signal allowance, not a reset
# of the old generation. Restoring either executable must restore its own cap.
drive_crash_ticket "$repo" S407_RC=139 LCARS_WORKER_TRIES=1
drive_crash_ticket "$repo" S407_RC=139 LCARS_WORKER_TRIES=1
expect_cat "S407 R2. repaired generation gets two bounded SIGSEGV attempts" 5 "$(call_count "$repo")"
cp "$FIXTURE/bin/copilot" "$FIXTURE/bin/copilot-repaired"
cp "$FIXTURE/bin/copilot-original" "$FIXTURE/bin/copilot"
answer_crash_ticket "$repo"
expect_cat "S407 R2. restoring original executable preserves its historical SIGILL cap" 5 "$(call_count "$repo")"
cp "$FIXTURE/bin/copilot-repaired" "$FIXTURE/bin/copilot"
answer_crash_ticket "$repo"
expect_cat "S407 R2. restoring repaired executable preserves its historical SIGSEGV cap" 5 "$(call_count "$repo")"
cp "$FIXTURE/bin/copilot-original" "$FIXTURE/bin/copilot"

cat >"$FIXTURE/bin/unknown-status-adapter" <<'SH'
#!/usr/bin/env bash
mkdir -p "$4"
printf 'adapter\n' >>"$S407_CALLS"
case "$S407_STATUS_MODE" in
  missing) ;;
  empty) : >"$4/.worker.rc" ;;
  invalid) printf 'not-a-number\n' >"$4/.worker.rc" ;;
esac
exit 0
SH
chmod +x "$FIXTURE/bin/unknown-status-adapter"
for mode in missing empty invalid; do
  repo="$(new_crash_repo "status-$mode")"
  drive_crash_ticket "$repo" LCARS_WORKER_ADAPTER="$FIXTURE/bin/unknown-status-adapter" \
    S407_STATUS_MODE="$mode"
  md="$repo/.git/lcars/missions/m1"
  if [ "$DRIVE_RC" -ne 0 ] \
    && grep -q '"category": *"unknown-worker-status"' "$md/events.jsonl" \
    && grep -q 'worker exit status unknown' "$repo/.git/drive.log" \
    && ! grep -q 'likely a transient CLI failure' "$repo/.git/drive.log" \
    && [ ! -f "$md/tickets/t-001/worker-crashes.json" ]; then
    ok "$mode worker status stops distinctly, without fabricating a crash or transient"
  else bad "$mode worker status must not be called transient"; fi
done

repo="$(new_crash_repo invalid-count)"
md="$repo/.git/lcars/missions/m1"
python3 - "$FIXTURE/bin/copilot" "$md/tickets/t-001/worker-crashes.json" <<'PY'
import hashlib, json, pathlib, sys
identity = hashlib.sha256(pathlib.Path(sys.argv[1]).read_bytes()).hexdigest()
pathlib.Path(sys.argv[2]).write_text(json.dumps([
    {"engine": "copilot", "identity": identity, "signal": "SIGILL", "count": -100}
]))
PY
drive_crash_ticket "$repo"
expect_cat "damaged count cannot renew crash allowance" 0 "$(call_count "$repo")"
assert_crash_parked "$repo" "damaged count conservatively PARKED before hiring"
drive_crash_ticket "$repo"
expect_cat "damaged count redrive hires no workers" 0 "$(call_count "$repo")"
assert_crash_parked "$repo" "damaged count redrive remains PARKED"

if python3 - "$SCRIPT" "$FIXTURE" <<'PY'
import json, pathlib, subprocess, sys
source = pathlib.Path(sys.argv[1]).read_text()
root = pathlib.Path(sys.argv[2])
helper = root / "ledger-helper.sh"
helper.write_text(source[source.index("impl_crash_signature()"):
                         source.index("\nclassify_impl_failure()")]
                  + '\nimpl_crash_signature "$@"\n')
failed = 0
for name, data in (
    ("object", {}), ("null", None),
    *((str(count), [{"engine": "copilot", "identity": "fixture",
                     "signal": "SIGILL", "count": count}])
      for count in (-100, -1, "two", "2", True, 1.5, None)),
    ("missing-count", [{"engine": "copilot", "identity": "fixture", "signal": "SIGILL"}]),
):
    path = root / "ledger.json"
    path.write_text(json.dumps(data))
    result = subprocess.run(["bash", str(helper), str(path), "copilot", "fixture", "SIGILL"],
                            capture_output=True, text=True)
    print("LEDGER %s EXIT %s OUTPUT %r" % (name, result.returncode, result.stdout))
    if result.returncode == 0:
        failed += 1
sys.exit(bool(failed))
PY
then ok "invalid ledger counts/schema are rejected by persistence helper"
else bad "invalid ledger counts/schema must be rejected by persistence helper"; fi

repo="$(new_crash_repo normal)"
drive_crash_ticket "$repo" S407_RC=0 LCARS_WORKER_TRIES=1
if ! grep -q 'worker-signal-crash' "$repo/.git/drive.log" \
  && [ ! -f "$repo/.git/lcars/missions/m1/tickets/t-001/worker-crashes.json" ]; then
  ok "S407. real rc0 empty worker retains the legacy non-crash policy"
else bad "S407. real rc0 empty worker was treated as a crash"; fi
if grep -q '"category": *"empty-worker-output"' "$repo/.git/lcars/missions/m1/events.jsonl" \
  && grep -Fq 'empty worker output (the worker produced no file and no output — likely a transient CLI failure, not a code problem)' \
    "$repo/.git/lcars/missions/m1/events.jsonl"; then
  ok "S407. real rc0 empty worker reports the unchanged empty-output category/message"
else bad "S407. real rc0 empty worker must report the unchanged empty-output category/message"; fi
printf 'S407 ZERO-SPEND: '
cat "$FIXTURE"/*/.git/calls.log | awk '
  {n++; engines[$1]++; if ($0 ~ /--model/) {m++; models[$1]++}}
  END {
    printf "invocations=%d --model=%d (both CLIs faked on PATH)\n", n, m
    printf "  claude invocations=%d --model=%d; copilot invocations=%d --model=%d\n",
      engines["claude"], models["claude"], engines["copilot"], models["copilot"]
  }'

echo
printf 'impl-failure-classify: %d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
