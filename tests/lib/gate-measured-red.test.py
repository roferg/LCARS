"""S468 — the gate accepts the correct answer.

WHAT THIS SUITE EXISTS FOR (F74, F82, F73). The flip-flop gate used to refuse a
PARENT leg whose runner reported `outcome: "error"`, full stop. `assertion_kind`
decides `failure` vs `error` by reading the ERROR'S TYPE, so a test that ran and
failed by THROWING is kinded `error` — and a run in which EVERY failing case
throws comes back `outcome: "error"` holding the right test, the right file, the
right line and the right reason. The gate had the whole verdict and answered
"ERROR — could not measure".

WHY THAT WAS A BLOCKER AND NOT A NUISANCE. The parent leg is FIXED CODE. A
worker can only change the tip, so a test file whose parent run throws could
never be corrected through the factory by any worker, ever.

EVERY CASE HERE DRIVES THE REAL GATE. `bash run.sh flip-flop-gate-test` against a
real git repo, with the real vitest this project ships, cutting real parent
scratch worktrees. Nothing is stubbed and no verdict is composed by hand: each
assertion reads the verdict the gate WROTE and the event it DELIVERED.

THE PROOF SURFACE, AND IT CANNOT BE ABSENT. The real-runner cases need a node
toolchain under TOOLS. If it is missing the suite does NOT skip quietly —
test_zzz_the_declared_proof_surface_must_have_been_exercised FAILS and names what
was not exercised. A suite that greens without exercising the thing it exists to
exercise is the defect wearing a green tick.

PROCESS DISCIPLINE. Every child this suite starts is a `subprocess.run` with a
timeout, so it is reaped before the call returns; nothing is started with
`start_new_session`, nothing is backgrounded, and no watcher polls for anything.
The gate's own scratch worktrees are pruned by the product on every verdict path
and `tearDown` re-checks that none survives.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path.cwd()
SKILLS = Path(os.environ.get("LCARS_S468_SKILLS", "skills"))
SCRATCH = Path(os.environ.get("LCARS_S468_SCRATCH", ".s468"))
# A cached toolchain may be pointed at with LCARS_S468_TOOLS; otherwise the
# suite installs one into SCRATCH/tools once.
TOOLS = Path(os.environ.get("LCARS_S468_TOOLS", str(SCRATCH / "tools")))
FIXTURES = Path("tests/fixtures/s468-live-flip-flop-records.json")

EXERCISED = set()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value)


def dump(path, value):
    write(path, json.dumps(value, indent=2) + "\n")


def run(args, cwd=Path("."), env=None, timeout=300):
    return subprocess.run(args, cwd=cwd, env=env, text=True,
                          capture_output=True, timeout=timeout)


class Gate(unittest.TestCase):
    """One fixture repo per case, driven through the real flip-flop gate."""

    maxDiff = None

    def setUp(self):
        if not (TOOLS / "node_modules/vitest/vitest.mjs").is_file():
            self.fail(
                "the declared proof surface is ABSENT: no vitest under "
                f"{TOOLS}/node_modules. This suite proves a REAL runner's "
                "located failure is accepted; it has nothing to prove without "
                "one. Point LCARS_S468_TOOLS at a populated toolchain.")
        self.tmp = tempfile.TemporaryDirectory(prefix="s468-", dir=SCRATCH)
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.env = dict(os.environ, CI="1", NO_COLOR="1",
                        LCARS_GH_BIN="true", LCARS_NOTIFY="true",
                        LCARS_OWNER_ENFORCE="0", LCARS_USAGE_CAPTURE="0",
                        PYTHONDONTWRITEBYTECODE="1")
        for key in ("LCARS_TEST_CMD", "LCARS_TESTS_DIR"):
            self.env.pop(key, None)
        self.env["TMPDIR"] = str((SCRATCH / "tmp").resolve())
        for name, file in (("STATE", "lcars-init/lcars-state.sh"),
                           ("COMMON", "lcars-init/lcars-common.sh"),
                           ("RENDER", "lcars-status/render.sh")):
            self.env[f"LCARS_{name}_LIB"] = os.path.relpath(SKILLS / file, self.repo)
        self.run = os.path.relpath(SKILLS / "lcars-run/run.sh", self.repo)
        self.git("init", "-q", "-b", "fixture")
        self.git("config", "user.name", "S468 gate test")
        self.git("config", "user.email", "s468@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", ".git/hooks")
        write(self.repo / ".gitignore", "node_modules\nbin\n")
        # A paid engine must never be reached from a gate run.
        for engine in ("claude", "copilot"):
            path = self.repo / "bin" / engine
            write(path, '#!/bin/sh\nprintf "%s\\n" "$*" >> .git/worker-calls\nexit 91\n')
            path.chmod(0o755)
        self.env["PATH"] = str((self.repo / "bin").resolve()) + ":" + self.env["PATH"]
        self.addCleanup(lambda: self.assertFalse(
            (self.repo / ".git/worker-calls").exists(), "a paid worker was spawned"))
        self.md = self.repo / ".git/lcars/missions/m-001"
        self.counter = (self.repo / ".git/s468-attempts").resolve()
        self.env["LCARS_S468_COUNTER"] = str(self.counter)
        # The product prunes its parent scratch worktrees on every verdict path.
        # Re-check it, because a leaked worktree is the failure this row punishes.
        self.addCleanup(self.assert_no_leaked_scratch)

    def assert_no_leaked_scratch(self):
        leaked = sorted(str(p) for p in
                        (self.md / "proof-worktrees").glob("*")) \
            if (self.md / "proof-worktrees").is_dir() else []
        self.assertEqual(leaked, [], "the gate leaked a parent scratch worktree")

    def git(self, *args):
        result = run(["git", *args], self.repo, self.env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def call(self, *args, check=True):
        result = run(list(args), self.repo, self.env)
        if check:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout + result.stderr

    # --- the fixture product -------------------------------------------------
    #
    # `month.cjs` is the product. On the PARENT it has no `describeMonth`, so the
    # ticket's test THROWS a TypeError from inside the test body — the F74 shape,
    # a test that was constructed, ran and failed, whose failure is not an
    # assertion. On the TIP `describeMonth` exists and the test passes.
    PARENT_PRODUCT = "module.exports = {};\n"
    TIP_PRODUCT = ("module.exports = { describeMonth: (iso) =>\n"
                   "  ({'2026-12': 'December'})[iso] };\n")
    TEST_THROWS = """import { test, expect } from 'vitest';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
test('describeMonth names the month', () => {
  expect(require('../month.cjs').describeMonth('2026-12')).toBe('December');
});
"""
    # A GENUINE setup failure: the module is absent at the parent and the import
    # is static, so nothing is ever constructed. vitest reports it as a
    # report-level error, which `failures()` records as `suite setup` with NO
    # line — the true positive this gate must keep refusing.
    TEST_SETUP_FAILS = """import { test, expect } from 'vitest';
import { describeMonth } from '../added-by-this-ticket.mjs';
test('describeMonth names the month', () => {
  expect(describeMonth('2026-12')).toBe('December');
});
"""

    # The dead-runner rig. On the PARENT leg ONLY it swallows the runner's text
    # output and prints an env-failure phrase, which is the machine state F74 was
    # filed on: `proof_executed_count` has no number to read and
    # `red_gate_env_failure` matches, so the kinding says `env-failure` — while
    # the runner's own JSON report, written before the shell saw the exit code,
    # holds the located per-test verdict.
    RUNNER_WRAPPER = """#!/bin/sh
if [ "${PWD##*/}" = "t-001-parent" ]; then
  node node_modules/vitest/vitest.mjs run --maxWorkers=1 \
    --no-file-parallelism "$@" >/dev/null 2>&1
  rc=$?
  [ "$rc" -eq 0 ] || echo "ModuleNotFoundError: No module named 'runner'" >&2
  exit $rc
fi
exec node node_modules/vitest/vitest.mjs run --maxWorkers=1 \
  --no-file-parallelism "$@"
"""
    # The same thing on EVERY leg: no text output at all, so no leg has a
    # readable executed-test count and only the runner's own report carries the
    # verdict.
    QUIET_WRAPPER = """#!/bin/sh
node node_modules/vitest/vitest.mjs run --maxWorkers=1 \
  --no-file-parallelism "$@" >/dev/null 2>&1
exit $?
"""

    def prepare(self, command=None):
        """A parent commit with the product MISSING the ticket's behaviour."""
        dump(self.repo / "package.json",
             {"name": "fixture", "version": "1.0.0", "private": True})
        write(self.repo / "month.cjs", self.PARENT_PRODUCT)
        write(self.repo / "runner.sh", self.RUNNER_WRAPPER)
        write(self.repo / "runner-quiet.sh", self.QUIET_WRAPPER)
        write(self.repo / "vitest.config.mjs",
              "export default {test: {include: ['tests/*.test.js']}};\n")
        self.git("add", ".")
        self.git("commit", "-qm", "parent")
        self.parent = self.git("rev-parse", "HEAD").strip()
        (self.repo / "node_modules").symlink_to(
            os.path.relpath((TOOLS / "node_modules").resolve(), self.repo),
            target_is_directory=True)
        self.cmd = command or (
            'node node_modules/vitest/vitest.mjs run --maxWorkers=1 '
            '--no-file-parallelism "${LCARS_TESTS_DIR#"$PWD"/}"')
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "vitest", "testCommand": self.cmd,
            "gateTimeout": 120,
            "worktreeSetupCommand":
                'ln -s "$(git rev-parse --git-common-dir)/../node_modules" node_modules',
        })
        dump(self.md / "state.json", {"id": "m-001", "stage": "implement",
                                      "branch": "fixture", "type": "feature"})
        self.plan = [{
            "id": "t-001", "title": "Name the month",
            "description": "describeMonth names the month",
            "acceptanceCriteria": ["describeMonth names the month"],
            "dependencies": [], "estimatedReadLoc": 10, "estimatedTestLoc": 10,
            "estimatedNewLoc": 2, "rationale": "One behaviour",
            "testFiles": ["tests/month.test.js"], "relevantFiles": ["month.cjs"],
            "testRunner": "vitest",
        }]
        self.result = {
            "ticketId": "t-001", "passed": True, "attempts": 1,
            "summary": "describeMonth", "newTests": ["tests/month.test.js"],
            "testEdits": [], "flipFlop": "expected",
        }

    def implement(self, test_source=None, product=None):
        write(self.repo / "tests/month.test.js", test_source or self.TEST_THROWS)
        write(self.repo / "month.cjs", product or self.TIP_PRODUCT)

    def gate(self):
        dump(self.md / "approved-plan.json", self.plan)
        dump(self.md / "tickets/t-001/result.json", self.result)
        out = self.call("bash", self.run, "flip-flop-gate-test", "--mission",
                        "m-001", "--ticket", "t-001", "--sha", self.parent,
                        check=False)
        proof = json.loads((self.md / "tickets/t-001/flip-flop.json").read_text())
        return proof, out

    def events(self):
        path = self.md / "events.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line]

    # === ACCEPT: the gate accepts the correct answer =========================

    def test_a_parent_red_whose_every_failure_throws_is_accepted(self):
        """F74/F82, THE SESSION. Every failing case throws, and the run is a
        complete, located verdict — so the red stands as proof of work."""
        self.prepare()
        self.implement()
        proof, out = self.gate()
        EXERCISED.add("accept")
        self.assertEqual(proof["verdict"], "pass", proof["reason"])
        self.assertNotIn("could not measure", proof["reason"])
        # The fact the acceptance rests on, read off the artifact the gate wrote.
        self.assertEqual(proof["parent"]["failureFeedback"]["outcome"], "error",
                         "the fixture no longer reproduces the F74 shape")
        self.assertGreaterEqual(proof["parent"]["measured"], 1, proof["parent"])
        self.assertEqual(proof["parent"]["failureFeedback"]["measured"],
                         proof["parent"]["measured"])
        self.assertIn("FFRC=0", out)

    def test_the_accepted_verdict_names_the_test_file_line_and_name(self):
        """The signal is DELIVERED, not merely composed: the located failure
        reaches the artifact, the terminal and the event stream."""
        self.prepare()
        self.implement()
        proof, out = self.gate()
        EXERCISED.add("accept")
        located = proof["parent"]["failureFeedback"]["failures"][0]
        self.assertEqual(located["file"], "tests/month.test.js", located)
        self.assertIsNotNone(located["line"], located)
        self.assertEqual(located["kind"], "error", located)
        # DELIVERY, not composition: the located identifier must ARRIVE at the
        # terminal (and so at `_tdd_reject`'s bounce prompt, which carries the
        # gate's output). It is deliberately NOT in `reason` — proof-gates B6d
        # pins that sentence at both ends — so the artifact carries the same
        # records in `failureFeedback` and the output carries the identifier.
        identifier = f"tests/month.test.js:{located['line']}"
        self.assertIn(identifier, out)
        self.assertIn(located["name"], out)
        self.assertIn("LOCATED", out)
        self.assertTrue(any(event["type"] == "flip_flop_pass"
                            for event in self.events()),
                        "no flip_flop_pass event was delivered")

    def test_the_dead_runner_rule_is_refuted_by_a_located_measurement(self):
        """F74's NAMED CAUSE. The parent's text output matches the dead-runner
        signature and its executed count is unreadable — the exact state that
        made `a dead runner is not a red` fire — while the runner's own report
        locates the failing test. A runner that located a test started."""
        self.prepare(command='bash runner.sh "${LCARS_TESTS_DIR#"$PWD"/}"')
        self.implement()
        proof, out = self.gate()
        EXERCISED.add("deadrunner")
        self.assertEqual(proof["parent"]["kind"], "measured-red", proof["parent"])
        self.assertEqual(proof["parent"]["kindSuperseded"], "env-failure",
                         "the superseded kinding was discarded instead of kept")
        self.assertGreaterEqual(proof["parent"]["measured"], 1, proof["parent"])
        self.assertNotIn("a dead runner is not a red", proof["reason"])
        self.assertTrue(any(event["type"] == "proof_parent_measured_red"
                            for event in self.events()),
                        "the supersession was computed and never delivered")
        # LEDGERED, AND PINNED HERE SO IT CANNOT LOOK LIKE A PASS. In this state
        # the parent's TEXT output carries no executed-test count by
        # construction — that is what makes the dead-runner signature match — so
        # S318's approved-proof accounting in `_ff_finish` refuses next, for its
        # own reason, although the parent's report names the declared file as
        # having run and failed. That is the SAME class one gate further on, and
        # S468 deliberately did not widen into it: relaxing the one guard that
        # stands between a ticket and a green on tests that never ran, on a
        # state no live record exhibits, is not a trade this session will make
        # on synthetic evidence. Measured on the live run: of 167
        # `flip_flop_inconclusive` events, 103 name the outcome refusal above and
        # exactly 2 name the dead-runner rule — both `exit 127`, a runner that
        # genuinely was not there and wrote no report at all, which stays refused
        # under this change (`measured == 0`). So the dead-runner rule never once
        # discarded a measurement in that run: this arm is hardening, and the
        # outcome refusal was the live blocker.
        self.assertEqual(proof["verdict"], "inconclusive", proof["reason"])
        self.assertIn("approved proof execution could not be verified",
                      proof["reason"])

    # === REFUSE: the controls, in the must-NOT-accept direction ==============

    def test_a_genuine_parent_setup_failure_is_still_refused(self):
        """The TRUE POSITIVE. The run was never constructed, so there is no test
        to locate and nothing was measured — `could not measure` is the truth."""
        self.prepare()
        self.implement(test_source=self.TEST_SETUP_FAILS)
        write(self.repo / "added-by-this-ticket.mjs",
              "export const describeMonth = (iso) => 'December';\n")
        proof, out = self.gate()
        EXERCISED.add("refuse")
        self.assertEqual(proof["verdict"], "inconclusive", proof["reason"])
        self.assertIn("could not measure", proof["reason"])
        self.assertIn("the PARENT runner reported error", proof["reason"])
        self.assertEqual(proof["parent"]["measured"], 0, proof["parent"])
        names = [failure["name"] for failure
                 in proof["parent"]["failureFeedback"]["failures"]]
        self.assertTrue(all(name in ("suite setup", "runner setup",
                                     "runner unhandled error")
                            for name in names), names)
        self.assertIn("Located failures found: 0", proof["reason"])

    def test_the_refusal_states_the_fact_it_rests_on(self):
        """A refusal that cannot say what it checked is a self-report."""
        self.prepare()
        self.implement(test_source=self.TEST_SETUP_FAILS)
        write(self.repo / "added-by-this-ticket.mjs",
              "export const describeMonth = (iso) => 'December';\n")
        proof, _ = self.gate()
        EXERCISED.add("refuse")
        self.assertIn("NONE of the extracted failure records locates a test",
                      proof["reason"])
        self.assertIn("parent leg attempts:", proof["reason"])

    def test_a_flaky_leg_is_refused_even_though_its_tests_ran(self):
        """`flaky` refuses UNCONDITIONALLY. A result that needed a rerun is not a
        clean verdict in either direction, however many tests it located."""
        self.prepare()
        write(self.repo / "vitest.config.mjs",
              "export default {test: {include: ['tests/*.test.js'], retry: 2}};\n")
        self.implement(test_source="""import { test, expect } from 'vitest';
import { readFileSync, writeFileSync } from 'node:fs';
const counter = process.env.LCARS_S468_COUNTER + '.flaky';
test('passes only on a rerun', () => {
  let n = 0;
  try { n = Number(readFileSync(counter, 'utf8')); } catch {}
  writeFileSync(counter, String(n + 1));
  if (n === 0) throw new Error('first attempt always throws');
  expect(1).toBe(1);
});
""")
        proof, _ = self.gate()
        EXERCISED.add("flaky")
        self.assertEqual(proof["verdict"], "inconclusive", proof["reason"])
        self.assertIn("flaky", proof["reason"])
        self.assertIn("could not measure", proof["reason"])

    def test_the_tip_leg_red_by_throwing_is_reported_as_red_not_unmeasurable(self):
        """The same discard on the TIP leg — 16 events on the live run. A tip
        whose tests throw is RED, and saying `could not measure` sends a product
        fault into environment self-heal, which can never cure it."""
        self.prepare()
        self.implement(product=self.PARENT_PRODUCT)
        proof, out = self.gate()
        EXERCISED.add("tipred")
        self.assertEqual(proof["verdict"], "fail", proof["reason"])
        self.assertIn("the TIP leg is RED", proof["reason"])
        self.assertNotIn("could not measure", proof["reason"])
        self.assertGreaterEqual(proof["tip"]["measured"], 1, proof["tip"])
        self.assertIn("tests/month.test.js:", proof["reason"])

    def test_a_tip_red_with_no_readable_count_is_red_when_its_runner_located_it(self):
        """A LOCATED failure is evidence of an executed test method, exactly as
        `has-failures` is. With the runner's text output swallowed there is no
        count to read and `has-failures` answers no (every case threw), so
        without the located check the gate says `supplied no evidence of
        executed test methods` while holding the test's own file and line."""
        self.prepare(command='bash runner-quiet.sh "${LCARS_TESTS_DIR#"$PWD"/}"')
        self.implement(product=self.PARENT_PRODUCT)
        proof, _ = self.gate()
        EXERCISED.add("tipred")
        self.assertEqual(proof["tip"]["measured"], 1, proof["tip"])
        self.assertEqual(proof["verdict"], "fail", proof["reason"])
        self.assertIn("the TIP leg is RED", proof["reason"])
        self.assertNotIn("supplied no evidence of executed test methods",
                         proof["reason"])

    # === F73: an ERROR is the one verdict worth re-measuring =================

    def _flapping_command(self):
        """Attempt 1 on the PARENT leg errors with no location; attempt 2 runs
        the real runner. The counter lives outside the scratch worktree, which
        is re-cut from the parent commit on every attempt."""
        return (
            'if [ "${PWD##*/}" = "t-001-parent" ]; then '
            'n=$(cat "$LCARS_S468_COUNTER" 2>/dev/null || echo 0); '
            'echo $((n+1)) > "$LCARS_S468_COUNTER"; '
            'if [ "$n" = 0 ]; then '
            'echo "Error: connect ECONNREFUSED 127.0.0.1:3000" >&2; exit 1; fi; '
            'fi; '
            'node node_modules/vitest/vitest.mjs run --maxWorkers=1 '
            '--no-file-parallelism "${LCARS_TESTS_DIR#"$PWD"/}"')

    def test_the_parent_leg_is_re_measured_once_when_it_errors_with_no_location(self):
        self.prepare(command=self._flapping_command())
        self.implement()
        proof, out = self.gate()
        EXERCISED.add("retry")
        self.assertEqual(proof["verdict"], "pass", proof["reason"])
        self.assertEqual(proof["parent"]["attempts"], 2, proof["parent"])
        self.assertIn("located no failing test", proof["parent"]["retryReason"])
        self.assertIn("firstAttemptFeedback", proof["parent"],
                      "the retried attempt's own evidence was discarded")
        self.assertEqual(self.counter.read_text().strip(), "2")
        self.assertTrue(any(event["type"] == "proof_parent_leg_retry"
                            for event in self.events()),
                        "the retry was taken and never announced")

    def test_a_second_error_stands_and_the_leg_is_not_re_measured_again(self):
        """The bound. Two attempts, never three, and the refusal says so.

        The GENUINE setup failure is the right fixture for this: it errors
        identically on every attempt, so a retry that was not bounded would run
        for ever and one that was never taken would leave `attempts` at 1."""
        self.prepare()
        self.implement(test_source=self.TEST_SETUP_FAILS)
        write(self.repo / "added-by-this-ticket.mjs",
              "export const describeMonth = (iso) => 'December';\n")
        proof, _ = self.gate()
        EXERCISED.add("retry")
        self.assertEqual(proof["verdict"], "inconclusive", proof["reason"])
        self.assertEqual(proof["parent"]["attempts"], 2, proof["parent"])
        self.assertEqual(proof["parent"]["measured"], 0, proof["parent"])
        self.assertIn("it was RE-MEASURED before this refusal", proof["reason"])
        self.assertEqual(
            [event["type"] for event in self.events()].count(
                "proof_parent_leg_retry"), 1,
            "the leg was re-measured more than once")

    def test_a_healthy_parent_red_is_run_exactly_once(self):
        """THE MUST-NOT-FIRE DIRECTION. An ordinary measured red must cost
        exactly one parent leg; a retry on a healthy gate is the defect."""
        self.prepare()
        self.implement()
        proof, _ = self.gate()
        EXERCISED.add("retry")
        self.assertEqual(proof["verdict"], "pass", proof["reason"])
        self.assertEqual(proof["parent"]["attempts"], 1, proof["parent"])
        self.assertEqual(proof["parent"]["retryReason"], "", proof["parent"])
        self.assertNotIn("firstAttemptFeedback", proof["parent"])
        self.assertFalse(any(event["type"] == "proof_parent_leg_retry"
                             for event in self.events()),
                         "a healthy gate re-measured a leg it did not need to")

    def test_a_parent_leg_that_exited_zero_is_not_re_measured(self):
        """FIX ROUND 1, FINDING 2a. `feedback()` at rc == 0 calls `reruns()` ->
        `validate_success()`, and ANY unreadable report RAISES there, so a leg
        that EXITED GREEN having run nothing came back `outcome: "error"` and
        satisfied the retry's trigger. MEASURED before the fix: attempts 2. A
        zero-exit leg has nothing load-dependent to re-sample, and F73's cause
        (unhandled rejections surfacing before assertions settle) always exits
        NONZERO — so this costs a second full parent leg for nothing."""
        self.prepare(command=(
            'if [ "${PWD##*/}" = "t-001-parent" ]; then exit 0; fi; '
            'node node_modules/vitest/vitest.mjs run --maxWorkers=1 '
            '--no-file-parallelism "${LCARS_TESTS_DIR#"$PWD"/}"'))
        self.implement()
        proof, _ = self.gate()
        EXERCISED.add("retry")
        self.assertEqual(proof["parent"]["rc"], 0, proof["parent"])
        self.assertEqual(proof["parent"]["measured"], 0, proof["parent"])
        self.assertEqual(
            proof["parent"]["attempts"], 1,
            "a parent leg that EXITED ZERO was re-measured: the retry's trigger "
            "set still includes rc 0, which costs a second full parent leg for a "
            "leg whose own exit code says it did not fail")
        self.assertEqual(proof["parent"]["retryReason"], "", proof["parent"])
        self.assertFalse(any(event["type"] == "proof_parent_leg_retry"
                             for event in self.events()),
                         "a zero-exit parent leg was announced as re-measured")

    def test_the_recorded_ran_fact_is_false_when_attempt_two_cannot_construct_a_run(self):
        """FIX ROUND 1, FINDING 2b — THE a9 GUARD, WHICH IS REACHABLE.

        The code used to carry a proof that the per-attempt `FF_PAR_RAN=false`
        reset was UNREACHABLE, on the grounds that rc 96/97 are decided entirely
        from the config, the workspace scope, the repo path and the declared
        relpaths. That proof is FALSE: `proof_scoped_leg_run` opens with
        `evidence="$(mktemp -d ...)" || { rc=96; ... }`, and a temp-dir failure
        is none of those four. Here attempt 1 errors with no location (so the
        retry fires) and makes TMPDIR unwritable, so attempt 2's mktemp fails and
        the leg returns rc 96 — the run was never CONSTRUCTED.

        WITHOUT the reset the artifact claims `parentLeg.ran: true` for a leg no
        runner was ever started for, and `parentLeg.ran` is read by
        tests/proof-gates.test.sh:163 and tests/gate-scope.test.sh:382."""
        tmp = (SCRATCH / "tmp-a9-control").resolve()
        tmp.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: tmp.chmod(0o755))
        self.env["TMPDIR"] = str(tmp)
        self.prepare(command=(
            'if [ "${PWD##*/}" = "t-001-parent" ]; then '
            'n=$(cat "$LCARS_S468_COUNTER" 2>/dev/null || echo 0); '
            'echo $((n+1)) > "$LCARS_S468_COUNTER"; '
            'if [ "$n" = 0 ]; then chmod 500 "$TMPDIR"; '
            'echo "Error: connect ECONNREFUSED 127.0.0.1:3000" >&2; exit 1; fi; '
            'fi; '
            'node node_modules/vitest/vitest.mjs run --maxWorkers=1 '
            '--no-file-parallelism "${LCARS_TESTS_DIR#"$PWD"/}"'))
        self.implement()
        proof, _ = self.gate()
        tmp.chmod(0o755)
        EXERCISED.add("retry")
        self.assertEqual(proof["parent"]["attempts"], 2, proof["parent"])
        self.assertEqual(proof["parent"]["rc"], 96,
                         "the fixture no longer reaches the un-constructable "
                         "attempt 2 this control exists for")
        self.assertFalse(
            proof["parentLeg"]["ran"],
            "parentLeg.ran claims the PARENT leg RAN, but attempt 2 returned rc "
            "96 — the run was never constructed and no runner ever started. The "
            "per-attempt `FF_PAR_RAN=false` reset is what keeps this recorded "
            "fact honest; it is a guard, not hygiene.")

    # === A PASS NEEDS A CHANGE TO PROVE (fix round 1, F82-b) =================

    # The attack fixture, in the suite as a permanent control. The ticket's test
    # has a `beforeEach` that depends on a GITIGNORED fixture, which is present in
    # the tip worktree and CANNOT be present in a parent scratch worktree cut from
    # the parent commit — and the product is BYTE-IDENTICAL on both legs.
    TEST_ENV_BEFOREEACH = """import { test, expect, beforeEach } from 'vitest';
import { existsSync } from 'node:fs';
beforeEach(() => {
  if (!existsSync('fixtures/seed.json')) throw new Error('seed fixture missing');
});
test('the month helper module loads', () => {
  expect(typeof require('../month.cjs')).toBe('object');
});
"""
    # The REPAIR path's fixture: the parent's OWN committed copy of the test
    # asserts behaviour the product does not have, so it reds AT the parent; the
    # ticket's edited copy asserts something true, so it greens at the tip. The
    # diff is TEST FILES ONLY, which is what makes the repair path available —
    # and therefore an EMPTY implementation diff is legitimate here.
    TEST_REPAIR_FIXED = """import { test, expect } from 'vitest';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
test('the month helper module loads', () => {
  expect(typeof require('../month.cjs')).toBe('object');
});
"""

    def test_an_environment_only_red_with_no_implementation_change_is_refused(self):
        """THE FAIL-OPEN THE FRESH TESTER FOUND, as a permanent control.

        vitest attributes a failed `beforeEach` to EACH TEST with that test's own
        name, file and declaration line, and the report is structurally identical
        to an in-body failure — so `located()` says `measured: 1` and the outcome
        rule accepts. MEASURED before the fix: verdict `pass` on a ticket whose
        product file is BYTE-IDENTICAL between the legs.

        The separating fact is not in the runner report at all: in `staged` mode
        the parent leg runs the TIP'S OWN COPY of the test, so the test bytes are
        identical on both legs, and an EMPTY implementation diff means the
        product was identical too. Two identical runs cannot differ because of
        the work."""
        self.prepare()
        gitignore = self.repo / ".gitignore"
        write(gitignore, gitignore.read_text() + "fixtures/\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "ignore fixtures")
        self.parent = self.git("rev-parse", "HEAD").strip()
        write(self.repo / "fixtures/seed.json", "{}\n")
        # THE WORKER IMPLEMENTED NOTHING: the product is the PARENT's product.
        self.implement(test_source=self.TEST_ENV_BEFOREEACH,
                       product=self.PARENT_PRODUCT)
        proof, out = self.gate()
        EXERCISED.add("envonly")
        # The fixture must still reproduce the shape, or this control is vacuous:
        # the parent IS red, its failure IS located, and the gate's own
        # discriminator therefore still says `measured: 1`.
        self.assertEqual(proof["tip"]["rc"], 0, proof["tip"])
        self.assertNotEqual(proof["parent"]["rc"], 0, proof["parent"])
        self.assertGreaterEqual(
            proof["parent"]["measured"], 1,
            "the fixture no longer produces a LOCATED parent failure, so it no "
            "longer tests the fail-open it was built for")
        self.assertEqual(proof["parentLeg"]["mode"], "staged",
                         proof["parentLeg"])
        self.assertEqual(proof["parentLeg"]["implementationChanged"], 0,
                         proof["parentLeg"])
        self.assertEqual(
            proof["verdict"], "fail",
            "THE GATE CERTIFIED A FLIP-FLOP WHOSE IMPLEMENTATION DIFF IS EMPTY. "
            "The parent and tip legs ran byte-identical tests against a "
            "byte-identical product; the only difference between them was the "
            "environment (a gitignored fixture a parent scratch worktree cannot "
            "have). That is not evidence of work. Verdict was: "
            + str(proof["verdict"]) + " — " + proof["reason"])
        self.assertIn("changed NO implementation file", proof["reason"])
        self.assertIn("FFRC=1", out)

    def test_a_located_parent_red_with_a_real_change_is_still_accepted(self):
        """THE MUST-NOT-BREAK DIRECTION, said as its own control: the ticket DID
        change its product, so the pass above must still be a pass and the
        artifact must record the change it rests on."""
        self.prepare()
        self.implement()
        proof, _ = self.gate()
        EXERCISED.add("envonly")
        self.assertEqual(proof["verdict"], "pass", proof["reason"])
        self.assertEqual(proof["parentLeg"]["mode"], "staged", proof["parentLeg"])
        self.assertGreaterEqual(proof["parentLeg"]["implementationChanged"], 1,
                                proof["parentLeg"])

    def test_a_test_only_repair_is_still_accepted_with_no_implementation_change(self):
        """THE STALL THIS FIX MUST NOT REINTRODUCE, and the reason the check is
        scoped to `staged` mode rather than applied to every pass.

        On the REPAIR path the parent leg runs the PARENT'S OWN committed copy of
        a pre-existing test, so the TEST is what differs between the legs and the
        implementation diff is legitimately EMPTY — `proof_repair_unavailable`
        withdraws the repair path precisely when a non-test path IS in the diff.
        MEASURED on the captain's live corpus (431 records, 278 accepted parent
        reds, each ticket's commit resolved by its own subject, 0 unresolved):
        17 accepted reds have an EMPTY implementation diff and EVERY ONE of them
        is `parent-own` or `mixed` mode; ZERO `staged`-mode accepted reds have
        one. A blanket 'a pass needs an implementation change' would stall all
        17."""
        self.prepare()
        # A PRE-EXISTING test, committed at the parent, that FAILS there.
        write(self.repo / "tests/month.test.js", self.TEST_THROWS)
        self.git("add", "-A")
        self.git("commit", "-qm", "pre-existing broken test")
        self.parent = self.git("rev-parse", "HEAD").strip()
        # The ticket repairs the TEST and touches NO implementation file.
        write(self.repo / "tests/month.test.js", self.TEST_REPAIR_FIXED)
        self.result = dict(self.result, newTests=[], testEdits=[{
            "path": "tests/month.test.js",
            "reason": "repairs the assertion the parent's own copy gets wrong"}])
        proof, _ = self.gate()
        EXERCISED.add("envonly")
        self.assertEqual(proof["parentLeg"]["mode"], "parent-own",
                         "the fixture no longer exercises the REPAIR path, so it "
                         "no longer guards the stall this check must not cause")
        self.assertEqual(proof["parentLeg"]["implementationChanged"], 0,
                         proof["parentLeg"])
        self.assertEqual(
            proof["verdict"], "pass",
            "AN HONEST TEST-ONLY REPAIR WAS REFUSED FOR HAVING NO IMPLEMENTATION "
            "CHANGE. The empty-diff check must be scoped to `staged` mode, where "
            "both legs run the SAME test bytes; on the repair path the parent "
            "runs its OWN copy and the test is what differs. 17 of the live "
            "corpus's accepted reds are this shape. Reason: " + proof["reason"])

    # === THE ARTIFACT ========================================================

    def test_the_record_carries_measured_on_both_legs_and_still_parses(self):
        self.prepare()
        self.implement()
        proof, _ = self.gate()
        EXERCISED.add("artifact")
        for leg in ("tip", "parent"):
            self.assertIn("measured", proof[leg], leg)
            self.assertIsInstance(proof[leg]["measured"], int, leg)
        self.assertIsInstance(proof["parent"]["attempts"], int)
        self.assertIn("kindSuperseded", proof["parent"])


class LiveRecords(unittest.TestCase):
    """The real records from the live run, replayed.

    THE DISCRIMINATOR AGAINST REAL BYTES. These are flip-flop.json records the
    captain's own long run wrote, with absolute paths and product-specific test
    names REDACTED (see the fixture's own `_note`) and every structural fact —
    status, outcome, kind, and the presence or absence of a resolved file and
    line — preserved exactly as recorded.
    """

    def setUp(self):
        if not FIXTURES.is_file():
            self.fail(f"the live-record fixture is ABSENT at {FIXTURES}; this "
                      "case proves the discriminator against real recorded "
                      "bytes and has nothing to prove without them")
        self.records = json.loads(FIXTURES.read_text())["records"]
        sys.path.insert(0, str((SKILLS / "lcars-run").resolve()))
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "s468_failure_report", SKILLS / "lcars-run/failure-report.py")
        self.failure_report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.failure_report)

    def test_the_accepted_live_record_is_a_measurement(self):
        record = self.records["accepted-parent-red"]
        feedback = record["parent"]["failureFeedback"]
        self.assertEqual(feedback["outcome"], "failure")
        self.assertEqual(record["verdict"], "pass")
        located = self.failure_report.located(feedback["failures"])
        self.assertTrue(located, feedback)
        EXERCISED.add("live")

    def test_the_refused_live_record_locates_nothing(self):
        record = self.records["refused-parent-setup-failure"]
        feedback = record["parent"]["failureFeedback"]
        self.assertEqual(feedback["outcome"], "error")
        self.assertEqual(record["verdict"], "inconclusive")
        self.assertEqual(self.failure_report.located(feedback["failures"]), [])
        EXERCISED.add("live")

    def test_a_mixed_live_record_is_measured_by_its_located_half(self):
        """The F73 signature as recorded: per-test failures WITH location beside
        unlocated `runner unhandled error` entries from the rerun reporter. The
        unlocated half must not erase the measured half."""
        record = self.records["mixed-located-and-unhandled"]
        feedback = record["parent"]["failureFeedback"]
        failures = feedback["failures"]
        self.assertTrue(any(f["name"] == "runner unhandled error"
                            for f in failures), failures)
        self.assertEqual(len(self.failure_report.located(failures)),
                         record["_expectedLocated"])
        EXERCISED.add("live")

    def test_an_error_outcome_with_a_location_is_the_class_the_gate_discarded(self):
        """F74 itself. Derived from `accepted-parent-red` by the ONE change that
        produces it — the failing cases THROW instead of asserting, so every
        `kind` is `error` and `assertion_kind` reports `outcome: "error"`. The
        located records are untouched, which is the whole point: this is the
        verdict the gate was holding when it said `could not measure`."""
        record = self.records["accepted-parent-red"]
        failures = [dict(failure, kind="error")
                    for failure in record["parent"]["failureFeedback"]["failures"]]
        self.assertTrue(self.failure_report.located(failures), failures)
        EXERCISED.add("live")


class Ablation(unittest.TestCase):
    """The discriminator itself, exercised directly and in both directions."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "s468_failure_report_2", SKILLS / "lcars-run/failure-report.py")
        self.failure_report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.failure_report)

    def test_a_record_missing_any_one_of_the_three_is_not_a_measurement(self):
        complete = {"name": "a test", "file": "t/x.test.js", "line": 4,
                    "error": "Error: boom", "kind": "error"}
        self.assertEqual(len(self.failure_report.located([complete])), 1)
        for key in ("name", "file", "line"):
            self.assertEqual(
                self.failure_report.located([dict(complete, **{key: None})]), [],
                f"a record with no {key} was counted as a measurement")

    def test_the_gates_own_synthetic_records_are_never_measurements(self):
        for name in self.failure_report.SETUP_NAMES:
            record = {"name": name, "file": "t/x.test.js", "line": 4,
                      "error": "Error: boom", "kind": "error"}
            self.assertEqual(
                self.failure_report.located([record]), [],
                f"the synthetic record {name!r} was counted as a measurement")

    def test_measured_is_zero_for_a_raw_payload(self):
        payload = json.loads(subprocess.run(
            [sys.executable, str(SKILLS / "lcars-run/failure-report.py"), "raw", "1"],
            input="a raw tail\n", text=True, capture_output=True,
            timeout=60, check=True).stdout)
        self.assertEqual(payload["status"], "raw")
        self.assertNotIn("measured", payload)


class ProofSurface(unittest.TestCase):
    """A suite that greens without exercising its proof surface is worthless."""

    DECLARED = {
        "accept": "a parent red whose every failure throws is ACCEPTED",
        "refuse": "a genuine parent setup failure is still REFUSED",
        "deadrunner": "the dead-runner rule refuted by a located measurement",
        "tipred": "a throwing TIP leg reported as RED, not unmeasurable",
        "flaky": "a flaky leg refused unconditionally",
        "retry": "the bounded one-shot parent re-measurement, both directions",
        "envonly": ("an environment-only red with an EMPTY implementation diff "
                    "is REFUSED, a real change is still ACCEPTED, and a "
                    "test-only REPAIR is still ACCEPTED"),
        "artifact": "the record carries `measured` on both legs",
        "live": "the live flip-flop.json records replayed",
    }

    def test_zzz_the_declared_proof_surface_must_have_been_exercised(self):
        missing = sorted(set(self.DECLARED) - EXERCISED)
        self.assertEqual(
            missing, [],
            "THIS SUITE DID NOT EXERCISE WHAT IT EXISTS TO EXERCISE. Not "
            "exercised: " + "; ".join(self.DECLARED[key] for key in missing)
            + ". A green tick over an unexercised proof surface is the failure "
              "this row is about; treat it as a RED.")


def main():
    (SCRATCH / "tmp").mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str((SCRATCH / "tmp").resolve())
    if not (TOOLS / "node_modules/vitest/vitest.mjs").is_file():
        TOOLS.mkdir(parents=True, exist_ok=True)
        dump(TOOLS / "package.json",
             {"private": True, "dependencies": {"vitest": "3.2.4"}})
        installed = run(["npm", "install", "--no-audit", "--no-fund", "--silent"],
                        TOOLS, timeout=600)
        if installed.returncode:
            print("FATAL: the declared proof surface could not be provisioned — "
                  "this suite proves a REAL runner's located failure is accepted "
                  "and has nothing to prove without one:\n"
                  + installed.stdout + installed.stderr, file=sys.stderr)
            return 1
    classes = (Gate, LiveRecords, Ablation, ProofSurface)
    if sys.argv[1:]:
        suite = unittest.defaultTestLoader.loadTestsFromNames(
            sys.argv[1:], module=sys.modules[__name__])
    else:
        suite = unittest.TestSuite(
            unittest.defaultTestLoader.loadTestsFromTestCase(cls)
            for cls in classes)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if sys.argv[1:]:
        return 0 if result.wasSuccessful() else 1
    if not result.wasSuccessful():
        return 1
    print(f"PASS {result.testsRun} behaviour controls; workers=0, "
          f"proof surface exercised: {len(EXERCISED)}/{len(ProofSurface.DECLARED)}",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
