"""Real workspace membership and runner selection, including default mutations."""
import json
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


ROOT = Path.cwd()
SKILLS = Path(os.environ.get("LCARS_SCOPE_SKILLS", "skills"))
SCRATCH = Path(".s396")
TOOLS = SCRATCH / "tools"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value)


def dump(path, value):
    write(path, json.dumps(value, indent=2) + "\n")


def run(args, cwd=Path("."), env=None):
    return subprocess.run(args, cwd=cwd, env=env, text=True,
                          capture_output=True, timeout=90)


class Scope(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="scope-", dir=SCRATCH)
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
        self.call("git", "init", "-q", "-b", "fixture")
        self.call("git", "config", "user.name", "Scope test")
        self.call("git", "config", "user.email", "scope@example.invalid")
        self.call("git", "config", "commit.gpgsign", "false")
        self.call("git", "config", "core.hooksPath", ".git/hooks")
        write(self.repo / ".gitignore", ".s396\nnode_modules\nbin\n")
        for engine in ("claude", "copilot"):
            path = self.repo / "bin" / engine
            write(path, '#!/bin/sh\nprintf "%s\\n" "$*" >> .git/worker-calls\nexit 91\n')
            path.chmod(0o755)
        self.env["PATH"] = str((self.repo / "bin").resolve()) + ":" + self.env["PATH"]
        self.addCleanup(lambda: self.assertFalse(
            (self.repo / ".git/worker-calls").exists(), "unexpected paid worker"))
        self.md = self.repo / ".git/lcars/missions/m-001"
        self.env["LCARS_SCOPE_TRACE"] = str((self.repo / ".git/runner-scopes").resolve())

    def call(self, *args):
        result = run(list(args), self.repo, self.env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def prepare(self, workspace=True):
        dump(self.repo / "package.json", {"name": "root", "private": True,
                                         "packageManager": "pnpm@10.24.0"})
        if workspace:
            write(self.repo / "pnpm-workspace.yaml", "packages:\n  - packages/*\n")
        for name in (("a", "b") if workspace else ("",)):
            directory = f"packages/{name}/" if name else ""
            dump(self.repo / (directory + "package.json"), {
                "name": name or "root", "version": "1.0.0", "private": True,
                "dependencies": {"a": "workspace:*"} if name == "b" else {},
            })
            write(self.repo / (directory + "value.js"), "module.exports = 1;\n")
            write(self.repo / (directory + "vitest.config.mjs"),
                  "export default {test: {include: ['tests/*.test.js']}};\n")
            write(self.repo / (directory + "tests/unrelated.test.js"),
                  "throw new Error('unrelated file must not run');\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "parent")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        (self.repo / "node_modules").symlink_to(
            os.path.relpath(TOOLS / "node_modules", self.repo), target_is_directory=True)
        # This is the real F4 command: removing the package prefix is a no-op
        # for a sibling's absolute path. Vitest then exits green on no files.
        modules = "../../node_modules" if workspace else "node_modules"
        self.cmd = ('printf \'%s\\n\' "$LCARS_TESTS_DIR" >> "$LCARS_SCOPE_TRACE"; '
                    f'node {modules}/vitest/vitest.mjs run --maxWorkers=1 '
                    '--no-file-parallelism --passWithNoTests '
                    '"${LCARS_TESTS_DIR#"$PWD"/}"')
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "vitest", "testCommand": self.cmd,
            "gateTimeout": 30,
            "worktreeSetupCommand": 'ln -s "$(git rev-parse --git-common-dir)/../node_modules" node_modules',
        })
        dump(self.md / "state.json", {"id": "m-001", "stage": "plan",
                                      "branch": "fixture", "type": "feature"})
        self.plan = [{
            "id": "t-001", "title": "Value is two", "description": "Value is two",
            "acceptanceCriteria": ["Value is two"], "dependencies": [],
            "estimatedReadLoc": 10, "estimatedTestLoc": 10, "estimatedNewLoc": 1,
            "rationale": "One behavior", "testFiles": ["packages/a/tests/value.test.js"],
            "relevantFiles": ["packages/a/value.js"],
        }]
        self.result = {
            "ticketId": "t-001", "passed": True, "attempts": 1, "summary": "Value",
            "newTests": ["packages/a/tests/value.test.js"], "testEdits": [],
            "flipFlop": "expected",
        }

    def add_test(self, package="a", fixture=False):
        directory = f"packages/{package}/" if package else ""
        path = directory + "tests/value.test.js"
        source = ("import {test, expect} from 'vitest';\n"
                  "test('value is two', () => expect(require('../value.js')).toBe(2));\n")
        if fixture:
            # The outer suite feeds a test-named file to a DIFFERENT real runner.
            write(self.repo / (directory + "tests/fed.test.js"),
                  "const {test} = require('node:test');\n"
                  "const assert = require('node:assert/strict');\n"
                  "test('fed behavior', () => assert.equal(require('../value.js'), 2));\n")
            source = """import {test, expect} from 'vitest';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
test('fed runner passes', () => {
  const child = spawnSync(process.execPath,
    ['--test', fileURLToPath(new URL('./fed.test.js', import.meta.url))],
    {encoding: 'utf8'});
  expect(child.stdout).toContain('fed behavior');
  expect(child.status).toBe(0);
});
"""
        write(self.repo / path, source)
        write(self.repo / (directory + "value.js"), "module.exports = 2;\n")
        return path

    def plan_save(self, *flags):
        dump(self.repo / ".s396/plan.json", self.plan)
        return run(["bash", self.run, "plan-save", "--mission", "m-001",
                    "--plan", ".s396/plan.json", *flags],
                   self.repo, self.env)

    def approve_existing_plan(self):
        dump(self.md / "state.json", {
            "id": "m-001", "stage": "plan-review", "branch": "fixture",
            "type": "feature", "planReviewRound": 3,
        })
        dump(self.md / "plan.json", self.plan)
        dump(self.repo / ".s396/verdict.json", {"passed": True, "issues": []})
        return self.call("bash", self.run, "review-save", "--mission", "m-001",
                         "--verdict", ".s396/verdict.json")

    def test_review_approval_rechecks_legacy_ownership(self):
        self.prepare()
        del self.plan[0]["relevantFiles"]
        output = self.approve_existing_plan()
        state = json.loads((self.md / "state.json").read_text())
        self.assertEqual(state["stage"], "plan", output)
        self.assertFalse(state.get("awaitingHuman"), state)
        self.assertFalse((self.md / "approved-plan.json").exists())
        self.assertIn("ticket t-001", output)
        self.assertIn("declare non-empty relevantFiles", output)
        note = (self.md / ".plan-reject-note").read_text()
        self.assertIn("ticket t-001", note)
        self.assertIn("matching package-local testFiles", note)

    def test_review_package_local_plan_control(self):
        self.prepare()
        saved = self.plan_save()
        self.assertEqual(saved.returncode, 0, saved.stdout + saved.stderr)
        output = self.approve_existing_plan()
        state = json.loads((self.md / "state.json").read_text())
        self.assertEqual(state["stage"], "schedule", output)
        self.assertEqual(json.loads((self.md / "approved-plan.json").read_text()),
                         self.plan)

    def test_review_documentation_waiver_control(self):
        self.prepare()
        self.plan[0].update(
            title="Record the package decision", testFiles=[],
            relevantFiles=["docs/decision.md"], flipFlop="not-applicable",
            flipFlopReason="Documentation only; no executable behavior changes.")
        output = self.approve_existing_plan()
        state = json.loads((self.md / "state.json").read_text())
        self.assertEqual(state["stage"], "schedule", output)
        self.assertEqual(json.loads((self.md / "approved-plan.json").read_text()),
                         self.plan)
        self.assertFalse((self.md / ".plan-reject-note").exists())

    def gate(self):
        dump(self.md / "approved-plan.json", self.plan)
        dump(self.md / "tickets/t-001/result.json", self.result)
        out = self.call("bash", self.run, "flip-flop-gate-test", "--mission",
                        "m-001", "--ticket", "t-001", "--sha", self.parent)
        proof = json.loads((self.md / "tickets/t-001/flip-flop.json").read_text())
        return proof, out

    def committed_gate(self):
        dump(self.md / "approved-plan.json", self.plan)
        dump(self.md / "tickets/t-001/result.json", self.result)
        paths = self.result["newTests"] + [
            entry["path"] for entry in self.result["testEdits"]]
        write(self.md / "tickets/t-001/proof-tests.sha256", "".join(
            hashlib.sha256((self.repo / path).read_bytes()).hexdigest()
            + "  " + path + "\n" for path in paths))
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "committed proof fixture")
        return self.call("bash", self.run, "post-commit-gate-test",
                         "--mission", "m-001", "--ticket", "t-001")

    def shared_branch(self, uncovered=False):
        self.prepare()
        sibling = self.repo / ".git/lcars/missions/m-002"
        btest = self.add_test("b")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "sibling package b")
        sibling_tip = self.call("git", "rev-parse", "HEAD").strip()
        self.add_test()
        if uncovered:
            write(self.repo / "packages/b/value.js", "module.exports = 3;\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "ticket package a")
        own_tip = self.call("git", "rev-parse", "HEAD").strip()
        for mission, path, parent, tip in (
                (self.md, self.result["newTests"][0], sibling_tip, own_tip),
                (sibling, btest, self.parent, sibling_tip)):
            dump(mission / "state.json", {
                "id": mission.name, "stage": "implement", "branch": "fixture",
                "type": "bug"})
            plan = dict(self.plan[0], testFiles=[path],
                        relevantFiles=[path.split("/tests/")[0] + "/value.js"])
            dump(mission / "approved-plan.json", [plan])
            dump(mission / "waves.json", [{"wave": 1, "tickets": [{"id": "t-001"}]}])
            ticket = mission / "tickets/t-001"
            dump(ticket / "result.json", dict(self.result, newTests=[path]))
            dump(ticket / "flip-flop.json", {"parentSha": parent, "verdict": "pass"})
            write(ticket / ".commit-base", parent + "\n")
            write(ticket / ".commit-sha", tip + "\n")
            write(ticket / "proof-tests.sha256",
                  hashlib.sha256((self.repo / path).read_bytes()).hexdigest()
                  + "  " + path + "\n")
        return sibling

    def test_committed_shared_branch_uses_each_tickets_own_range(self):
        sibling = self.shared_branch()
        for mission in (self.md, sibling):
            with self.subTest(mission=mission.name):
                output = self.call("bash", self.run, "full-suite-gate-test",
                                   "--mission", mission.name)
                self.assertIn("FSRC=0\n", output)
                self.assertNotIn("proof scope refused", output)
                output = self.call("bash", self.run, "post-commit-gate-test",
                                   "--mission", mission.name, "--ticket", "t-001")
                self.assertIn("PCRC=0\n", output)

    def test_committed_uses_recorded_base_without_flip_flop_record(self):
        sibling = self.shared_branch()
        for mission in (self.md, sibling):
            (mission / "tickets/t-001/flip-flop.json").unlink()
            output = self.call("bash", self.run, "full-suite-gate-test",
                               "--mission", mission.name)
            self.assertIn("FSRC=0\n", output)

    def test_committed_historical_record_uses_own_commits_parent(self):
        sibling = self.shared_branch()
        ticket = sibling / "tickets/t-001"
        (ticket / "flip-flop.json").unlink()
        (ticket / ".commit-base").unlink()
        output = self.call("bash", self.run, "full-suite-gate-test",
                           "--mission", sibling.name)
        self.assertIn("FSRC=0\n", output)

    def test_committed_uncovered_package_is_still_refused(self):
        self.shared_branch(uncovered=True)
        output = self.call("bash", self.run, "full-suite-gate-test",
                           "--mission", self.md.name)
        self.assertIn("FSRC=1\n", output)
        self.assertIn("not covered by the approved tests: packages/b", output)

    def test_scope_refusal_parks_as_scope_with_the_actual_cure(self):
        self.shared_branch(uncovered=True)
        output = self.call("bash", self.run, "impl-advance",
                           "--mission", self.md.name)
        pending = json.loads((self.md / "pending.json").read_text())
        state = json.loads((self.md / "state.json").read_text())
        self.assertTrue(state["awaitingHuman"], output)
        self.assertEqual(pending["escalationType"], "scope", pending)
        self.assertIn("then answer this gate", pending["humanSummary"])
        for surface in (output, pending["humanSummary"], state["pendingQuestion"],
                        pending["technicalDetail"]):
            self.assertIn("scope", surface.lower())
            self.assertIn("packages/b", surface)
            self.assertIn("package-local tickets", surface)
            self.assertNotIn("TOOLCHAIN", surface)
            self.assertNotIn("lcars update", surface)
        ledger = json.loads((self.md / "selfheal-ledger.json").read_text())
        self.assertEqual(ledger["roundsSpent"], 0, ledger)
        self.assertEqual(ledger["dispatches"], 0, ledger)
        self.assertEqual(ledger["stopReason"], "scope-refusal", ledger)

    def test_real_missing_runner_still_parks_as_environment(self):
        self.shared_branch()
        config = self.repo / ".git/lcars/config.json"
        data = json.loads(config.read_text())
        data["testCommand"] = "lcars_missing_runner_s417"
        dump(config, data)
        output = self.call("bash", self.run, "impl-advance",
                           "--mission", self.md.name)
        pending = json.loads((self.md / "pending.json").read_text())
        self.assertEqual(pending["escalationType"], "environment", output)
        self.assertIn("TOOLCHAIN", pending["humanSummary"])
        self.assertNotIn("scope refusal", pending["humanSummary"])

    def test_cross_package(self):
        self.prepare()
        self.add_test()
        sibling = self.add_test("b")
        self.plan[0]["testFiles"].append(sibling)
        self.result["newTests"].append(sibling)
        # Negative control: the actual old invocation is exit 0 on NOTHING.
        old_env = dict(self.env, LCARS_TESTS_DIR=str((self.repo / sibling).resolve()))
        old = run(["bash", "-c", self.cmd], self.repo / "packages/a", old_env)
        self.assertEqual(old.returncode, 0, old.stdout + old.stderr)
        self.assertIn("No test files found", old.stdout + old.stderr)
        print("CONTROL old package-a command + package-b path: "
              "exit 0, No test files found", flush=True)
        admitted = self.plan_save()
        self.assertNotEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
        self.assertIn("cross-package", admitted.stdout + admitted.stderr)
        self.assertIn("b -> a", admitted.stdout + admitted.stderr)
        self.assertFalse((self.md / "approved-plan.json").exists())
        proof, out = self.gate()
        self.assertEqual(proof["verdict"], "inconclusive", proof)
        self.assertIn("cross-package", proof["reason"])
        self.assertNotEqual(proof["tip"]["rc"], 0, proof)
        self.assertIn("FFRC=2", out)

    def test_single_package(self):
        self.prepare()
        self.add_test()
        # A failing sibling in the same workspace must not enter this proof.
        # prepare() commits failing unrelated tests in BOTH packages.
        admitted = self.plan_save()
        self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
        proof, out = self.gate()
        self.assertEqual(proof["verdict"], "pass", proof)
        self.assertEqual(proof["testFiles"], self.result["newTests"])
        self.assertEqual(proof["executed"]["tip"], "1", proof)
        self.assertIn("FFRC=0", out)

    def test_plan_package_control(self):
        self.prepare()
        self.plan[0]["relevantFiles"] = [
            "packages/a/value.js", "docs/decision.md", "fixtures/sample.csv"]
        self.plan.append({
            **self.plan[0], "id": "t-002",
            "relevantFiles": ["packages/b/value.js"],
            "testFiles": ["packages/b/tests/value.test.js"],
        })
        # Planning checks each declared slice, not unrelated checkout changes.
        write(self.repo / "packages/b/value.js", "module.exports = 3;\n")
        admitted = self.plan_save()
        self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)

    def test_plan_null_legacy_test_scope_control(self):
        self.prepare(workspace=False)
        self.plan[0]["testFiles"] = None
        admitted = self.plan_save()
        self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)

    def test_plan_null_relevant_files_control(self):
        self.prepare()
        for value in (None, [], "packages/a/value.js", {"path": "packages/a/value.js"}):
            with self.subTest(relevantFiles=value):
                dump(self.md / "state.json", {"id": "m-001", "stage": "plan",
                                              "branch": "fixture", "type": "feature"})
                self.plan[0]["relevantFiles"] = value
                admitted = self.plan_save()
                output = admitted.stdout + admitted.stderr
                self.assertNotEqual(admitted.returncode, 0, output)
                self.assertIn("ticket t-001", output)
                self.assertIn("relevantFiles", output)
                self.assertIn("declare", output)
                self.assertFalse((self.md / "plan.json").exists())

    def test_plan_missing_relevant_files_refused(self):
        self.prepare()
        del self.plan[0]["relevantFiles"]
        admitted = self.plan_save()
        output = admitted.stdout + admitted.stderr
        self.assertNotEqual(admitted.returncode, 0, output)
        self.assertIn("ticket t-001", output)
        self.assertIn("declare non-empty relevantFiles", output)
        self.assertFalse((self.md / "plan.json").exists())

    def test_plan_explicit_test_only_scope_control(self):
        self.prepare()
        self.plan[0].update(
            title="Exercise the existing value API", estimatedNewLoc=0,
            relevantFiles=[])
        admitted = self.plan_save()
        self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)

    def test_plan_uncovered_implementation(self):
        self.prepare()
        for path, package in (("packages/b/value.js", "packages/b"),
                              ("scripts/build.ts", ".")):
            with self.subTest(path=path):
                dump(self.md / "state.json", {"id": "m-001", "stage": "plan",
                                              "branch": "fixture", "type": "feature"})
                self.plan[0]["relevantFiles"] = ["packages/a/value.js", path]
                admitted = self.plan_save()
                output = admitted.stdout + admitted.stderr
                self.assertNotEqual(admitted.returncode, 0, output)
                self.assertIn("ticket t-001", output)
                self.assertIn("not covered", output)
                self.assertIn(package, output)
                self.assertIn("package-local tickets", output)
                self.assertFalse((self.md / "plan.json").exists())

    def test_plan_spec_runner_control(self):
        self.prepare()
        self.plan[0]["testFiles"] = ["packages/a/tests/value.spec.js"]
        self.plan[0]["testRunner"] = "playwright"
        admitted = self.plan_save()
        self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)

    def test_plan_node_spec_runner(self):
        self.prepare()
        path = "packages/a/rounding.spec.cjs"
        write(self.repo / path,
              "const {test} = require('node:test');\n"
              "const assert = require('node:assert/strict');\n"
              "test('rounding', () => assert.equal(require('./value.js'), 2));\n")
        write(self.repo / "packages/a/value.js", "module.exports = 2;\n")
        dump(self.repo / ".git/lcars/config.json", {
            "testRunner": "node", "testCommand": 'node --test "$LCARS_TESTS_DIR"',
            "gateTimeout": 30,
        })
        self.plan[0]["testFiles"] = [path]
        self.result["newTests"] = [path]
        for runner in (None, "node", "node:test"):
            with self.subTest(runner=runner):
                dump(self.md / "state.json", {"id": "m-001", "stage": "plan",
                                              "branch": "fixture", "type": "feature"})
                if runner is None:
                    self.plan[0].pop("testRunner", None)
                else:
                    self.plan[0]["testRunner"] = runner
                admitted = self.plan_save()
                self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
                saved = json.loads((self.md / "plan.json").read_text())
                self.assertIn(saved[0]["testRunner"], ("node", "node:test"))
                self.plan[0]["testRunner"] = saved[0]["testRunner"]
                proof, output = self.gate()
                self.assertEqual(proof["verdict"], "pass", output)
                self.assertNotEqual(proof["parent"]["rc"], 0, proof)
                self.assertEqual(proof["tip"]["rc"], 0, proof)

    def test_plan_spec_runner_unknown(self):
        self.prepare()
        self.plan[0]["testFiles"] = ["packages/a/tests/value.spec.js"]
        admitted = self.plan_save()
        output = admitted.stdout + admitted.stderr
        self.assertNotEqual(admitted.returncode, 0, output)
        self.assertIn("ticket t-001", output)
        self.assertIn("value.spec.js", output)
        self.assertIn("testRunner", output)
        self.assertIn("infer", output)
        self.assertFalse((self.md / "plan.json").exists())
        cure = re.search(r"explicitly \(([^)]+)\)", output)
        self.assertIsNotNone(cure, output)
        for runner in cure.group(1).split(", "):
            with self.subTest(runner=runner):
                dump(self.md / "state.json", {"id": "m-001", "stage": "plan",
                                              "branch": "fixture", "type": "feature"})
                self.plan[0]["testRunner"] = runner
                admitted = self.plan_save()
                self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
                saved = json.loads((self.md / "plan.json").read_text())
                self.assertEqual(saved[0]["testRunner"], runner)

    def test_plan_unrelated_root_runner_is_not_spec_evidence(self):
        self.prepare(workspace=False)
        path = "rounding.spec.cjs"
        self.plan[0]["testFiles"] = [path]
        for origin in ("config", "manifest"):
            dump(self.repo / ".git/lcars/config.json", {
                "testCommand": "vitest run" if origin == "config" else "",
                "testRunner": "vitest",
            })
            dump(self.repo / "package.json", {
                "name": "root", "private": True,
                "scripts": {"test": "vitest run"} if origin == "manifest" else {},
            })
            for source, expected in (
                    ("const {test} = require('node:test');\n", "node"),
                    ("check('rounding', () => {});\n", None)):
                with self.subTest(origin=origin, expected=expected):
                    write(self.repo / path, source)
                    dump(self.md / "state.json", {"id": "m-001", "stage": "plan",
                                                  "branch": "fixture", "type": "feature"})
                    admitted = self.plan_save()
                    output = admitted.stdout + admitted.stderr
                    if expected is None:
                        self.assertNotEqual(admitted.returncode, 0, output)
                        self.assertIn("cannot infer testRunner", output)
                    else:
                        self.assertEqual(admitted.returncode, 0, output)
                        saved = json.loads((self.md / "plan.json").read_text())
                        self.assertEqual(saved[0]["testRunner"], expected)

    def test_plan_package_local_vitest_spec_control(self):
        self.prepare()
        path = "packages/a/rounding.spec.js"
        write(self.repo / path, "import {test, expect} from 'vitest';\n")
        self.plan[0]["testFiles"] = [path]
        admitted = self.plan_save()
        self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
        saved = json.loads((self.md / "plan.json").read_text())
        self.assertEqual(saved[0]["testRunner"], "vitest")

    def test_plan_spec_runner_inferred(self):
        self.prepare()
        path = "packages/a/tests/value.spec.js"
        write(self.repo / path, "import {test, expect} from '@playwright/test';\n")
        self.plan[0]["testFiles"] = [path]
        admitted = self.plan_save()
        self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
        saved = json.loads((self.md / "plan.json").read_text())
        self.assertEqual(saved[0]["testRunner"], "playwright")

    def test_plan_folded_lock_control(self):
        self.prepare()
        self.plan[0]["title"] = "Value is two with golden regression lock"
        self.plan[0]["acceptanceCriteria"].append(
            "The golden test keeps the existing value rendering guarded")
        admitted = self.plan_save("--final-attempt")
        self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)

    def test_plan_final_standalone_lock_refused(self):
        self.prepare()
        self.plan.append({
            **self.plan[0], "id": "t-002",
            "title": "Lock existing rendering with golden tests",
            "estimatedNewLoc": 0, "dependencies": ["t-001"],
        })
        admitted = self.plan_save("--final-attempt")
        output = admitted.stdout + admitted.stderr
        self.assertNotEqual(admitted.returncode, 0, output)
        self.assertIn("STANDALONE REGRESSION-LOCK", output)
        self.assertIn("FOLD IT", output)
        self.assertIn("t-002", output)
        self.assertIn("t-001", output)
        self.assertFalse((self.md / "plan.json").exists())

    def playwright_gate(self, expected=1, actual=1, skipped=False, broken=False):
        self.prepare()
        path = "packages/a/tests/value.spec.js"
        callback = "test.skip" if skipped else "test"
        write(self.repo / path,
              "const {test, expect} = require('@playwright/test');\n"
              + ("throw new Error('test setup failed');\n" if broken else "")
              + f"{callback}('value', () => expect(require('../value.js')).toBe({expected}));\n"
              + "test.skip('not executed', () => expect(false).toBe(true));\n")
        write(self.repo / "packages/a/value.js", f"module.exports = {actual};\n")
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "playwright",
            "testCommand": 'node ../../node_modules/@playwright/test/cli.js test '
                           '--workers=1 "$LCARS_TESTS_DIR"',
            "gateTimeout": 30,
            "worktreeSetupCommand": 'ln -s "$(git rev-parse --git-common-dir)/../node_modules" node_modules',
        })
        self.plan[0]["testFiles"] = self.result["newTests"] = [path]
        self.plan[0]["testRunner"] = "playwright"
        return self.gate()

    def test_parent_pass_truth(self):
        proof, out = self.playwright_gate()
        self.assertEqual(proof["verdict"], "fail", proof)
        self.assertIn("tests PASS on the PARENT", proof["reason"])
        self.assertNotIn("could not measure", proof["reason"])
        self.assertIn("FOLD", out)
        self.assertEqual(proof["parent"]["rc"], 0, proof)
        self.assertEqual(proof["executed"]["parent"], "1", proof)

    def test_playwright_parent_red_control(self):
        proof, out = self.playwright_gate(expected=2, actual=2)
        self.assertEqual(proof["verdict"], "pass", proof)
        self.assertEqual(proof["executed"]["parent"], "1", proof)
        self.assertEqual(proof["executed"]["tip"], "1", proof)
        self.assertIn("FFRC=0", out)

    def test_playwright_skipped_control(self):
        proof, _ = self.playwright_gate(skipped=True)
        self.assertEqual(proof["verdict"], "inconclusive", proof)
        self.assertNotIn("tests PASS on the PARENT", proof["reason"])
        self.assertEqual(proof["executed"]["tip"], "0", proof)

    def test_playwright_setup_error_control(self):
        proof, _ = self.playwright_gate(broken=True)
        self.assertEqual(proof["verdict"], "inconclusive", proof)
        self.assertNotIn("tests PASS on the PARENT", proof["reason"])
        self.assertIn("runner reported error", proof["reason"])

    def test_fixture_input(self):
        self.prepare()
        self.add_test(fixture=True)
        fixture = "packages/a/tests/fed.test.js"
        self.result["testEdits"] = [{
            "path": fixture, "reason": "Input read by the value test",
            "role": "fixture", "consumedBy": ["packages/a/tests/value.test.js"],
        }]
        dump(self.md / "tickets/t-001/result.json", self.result)
        validated = self.call("bash", self.run, "proof-validate-result-test",
                              "--result", ".git/lcars/missions/m-001/tickets/t-001/result.json",
                              "--ticket", "t-001")
        self.assertIn("PVRC=0", validated)
        declared = self.call("bash", self.run, "declared-edits-guard-test",
                             "--mission", "m-001", "--ticket", "t-001",
                             "--sha", self.parent)
        self.assertIn("DERC=0", declared)
        edits = json.loads((self.md / "tickets/t-001/test-edits.json").read_text())
        self.assertEqual(edits, self.result["testEdits"])
        proof, out = self.gate()
        self.assertEqual(proof["verdict"], "pass", proof)
        self.assertEqual(proof["testFiles"], self.result["newTests"])
        self.assertEqual(proof["executed"]["tip"], "1", proof)
        self.assertIn("- 0\n+ 1", proof["parent"]["tail"])
        self.assertNotIn("ENOENT", proof["parent"]["tail"])
        invocations = (self.repo / ".git/runner-scopes").read_text().splitlines()
        self.assertFalse(any(path.endswith("/fed.test.js") for path in invocations),
                         invocations)
        self.assertIn("FFRC=0", out)

    def test_no_workspace(self):
        self.prepare(workspace=False)
        self.result["newTests"] = [self.add_test(package="")]
        self.plan[0].pop("testFiles")
        admitted = self.plan_save()
        self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
        proof, out = self.gate()
        self.assertEqual(proof["verdict"], "pass", proof)
        self.assertEqual(proof["executed"]["tip"], "1", proof)
        self.assertIn("FFRC=0", out)

    def test_unknown_workspace(self):
        self.prepare()
        self.add_test()
        (self.repo / "pnpm-workspace.yaml").unlink()
        dump(self.repo / "nx.json", {})
        admitted = self.plan_save()
        self.assertNotEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
        self.assertIn("unrecognised workspace tool", admitted.stdout + admitted.stderr)
        proof, _ = self.gate()
        self.assertEqual(proof["verdict"], "inconclusive", proof)
        self.assertIn("unrecognised workspace tool", proof["reason"])
        self.assertNotEqual(proof["tip"]["rc"], 0, proof)
        self.assertEqual(proof["tip"]["cmd"], "", proof)

    def test_unavailable_graph(self):
        self.prepare()
        self.add_test()
        path = self.repo / "bin/pnpm"
        write(path, "#!/bin/sh\necho 'graph unavailable for this control' >&2\nexit 23\n")
        path.chmod(0o755)
        admitted = self.plan_save()
        self.assertNotEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
        self.assertIn("pnpm workspace graph failed", admitted.stdout + admitted.stderr)
        proof, _ = self.gate()
        self.assertEqual(proof["verdict"], "inconclusive", proof)
        self.assertIn("graph unavailable for this control", proof["reason"])
        self.assertEqual(proof["tip"]["cmd"], "", proof)

    def graph_plan(self):
        dump(self.repo / ".scope-plan.json", self.plan)
        script = os.path.relpath(SKILLS / "lcars-run/workspace-scope.py", self.repo)
        return run([sys.executable, script, "plan", ".", ".scope-plan.json"],
                   self.repo, self.env)

    def assert_graph_recovery(self, result, detail):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("proof scope refused", result.stderr)
        self.assertIn(detail, result.stderr)
        self.assertIn("Could not read the workspace graph", result.stderr)
        self.assertIn("PATH", result.stderr)
        self.assertIn("pnpm install", result.stderr)
        self.assertIn("retry", result.stderr)
        self.assertIn("pnpm --recursive list --depth -1 --json", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_graph_failure_diagnostics(self):
        self.prepare()
        path = self.repo / "bin/pnpm"
        for error in ("workspace metadata unreadable", ""):
            with self.subTest(stderr=error):
                write(path, "#!/bin/sh\nprintf '%s' '" + error + "' >&2\nexit 23\n")
                path.chmod(0o755)
                self.assert_graph_recovery(
                    self.graph_plan(), error or "no error output")

    def test_graph_missing_executable_diagnostics(self):
        self.prepare()
        self.env["PATH"] = "bin"
        self.assert_graph_recovery(self.graph_plan(), "No such file or directory")

    def test_graph_timeout_diagnostics(self):
        self.prepare()
        path = self.repo / "bin/pnpm"
        write(path, "#!/bin/sh\nexec sleep 25\n")
        path.chmod(0o755)
        self.assert_graph_recovery(self.graph_plan(), "timed out after 20 seconds")

    def test_plan_requires_scope(self):
        self.prepare()
        self.plan[0].pop("testFiles")
        admitted = self.plan_save()
        self.assertNotEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
        self.assertIn("require non-empty testFiles", admitted.stdout + admitted.stderr)

    def test_explicit_no_test_waiver(self):
        self.prepare()
        self.plan[0].update(testFiles=[], flipFlop="not-applicable",
                            flipFlopReason="Documentation only; no testable behavior")
        admitted = self.plan_save()
        self.assertEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
        self.result.update(newTests=[], flipFlop="not-applicable",
                           flipFlopReason=self.plan[0]["flipFlopReason"])
        proof, out = self.gate()
        self.assertEqual(proof["verdict"], "skipped", proof)
        self.assertIn("FFRC=0", out)

    def test_workspace_excludes_package(self):
        self.prepare()
        write(self.repo / "pnpm-workspace.yaml", "packages:\n  - packages/a\n")
        self.plan[0]["testFiles"] = ["packages/b/tests/value.test.js"]
        admitted = self.plan_save()
        self.assertNotEqual(admitted.returncode, 0, admitted.stdout + admitted.stderr)
        self.assertIn("outside the pnpm workspace graph", admitted.stdout + admitted.stderr)
        # A nearby package.json alone is not evidence of graph membership.
        self.add_test("b")
        self.result["newTests"] = self.plan[0]["testFiles"]
        proof, _ = self.gate()
        self.assertEqual(proof["verdict"], "inconclusive", proof)
        self.assertIn("outside the pnpm workspace graph", proof["reason"])

    def test_fixture_requires_consumer(self):
        self.prepare()
        self.result["testEdits"] = [{
            "path": "packages/a/tests/fed.test.js", "reason": "Input", "role": "fixture",
        }]
        dump(self.md / "tickets/t-001/result.json", self.result)
        output = self.call("bash", self.run, "proof-validate-result-test",
                           "--result", ".git/lcars/missions/m-001/tickets/t-001/result.json",
                           "--ticket", "t-001")
        self.assertIn("PVRC=1", output)
        self.assertIn("consumedBy", output)

    def test_fixture_alone_not_proof(self):
        self.prepare()
        fixture = "packages/a/tests/fed.test.js"
        write(self.repo / fixture, "assert(true);\n")
        self.result["testEdits"] = [{
            "path": fixture, "reason": "Input", "role": "fixture",
            "consumedBy": self.result["newTests"],
        }]
        dump(self.md / "tickets/t-001/result.json", self.result)
        output = self.call("bash", self.run, "proof-quality-floor-test",
                           "--mission", "m-001", "--ticket", "t-001",
                           "--sha", self.parent)
        self.assertIn("QFRC=1", output)

    def test_committed_cross_package(self):
        self.prepare()
        self.add_test()
        sibling = self.add_test("b")
        self.result["newTests"].append(sibling)
        output = self.committed_gate()
        self.assertNotIn("PCRC=0", output)
        self.assertIn("cross-package", output)

    # Captain's ruling 2026-12-13. Shared test data and decision notes the REPO
    # ROOT owns are not implementation and need no test that owns them — the root
    # has no runner, so they could NEVER be covered and any ticket touching one was
    # unbuildable however it was split. Seven tickets plus a Mission were stranded.
    # The third case is the whole point: this is NOT a blanket root exemption.
    def test_root_owned_notes_and_fixtures_need_no_test_owner(self):
        self.prepare()
        self.add_test()
        write(self.repo / "docs/adr/0010-decision.md", "# a decision record\n")
        write(self.repo / "fixtures/sample.csv", "date,amount\n2026-01-01,1\n")
        write(self.repo / "fixtures/MANIFEST", "sample.csv\n")
        output = self.committed_gate()
        self.assertNotIn("not covered", output)
        self.assertIn("PCRC=0", output)

    def test_root_owned_SOURCE_is_still_charged(self):
        self.prepare()
        self.add_test()
        write(self.repo / "scripts/build-everything.ts", "export const go = 1;\n")
        output = self.committed_gate()
        self.assertIn("not covered", output)

    def test_committed_single_package_surface_drift(self):
        self.prepare()
        self.plan[0]["relevantFiles"] = ["packages/a/value.js"]
        self.plan.append({
            **self.plan[0], "id": "t-002", "dependencies": ["t-001"],
            "relevantFiles": ["packages/b/value.js"],
            "testFiles": ["packages/b/tests/value.test.js"],
        })
        dump(self.md / "approved-plan.json", self.plan)
        self.call("bash", self.run, "declare-rollout", "--mission", "m-001",
                  "--plan", ".git/lcars/missions/m-001/approved-plan.json",
                  "--detail", "Roll out value two across packages a and b")
        self.add_test()
        outside = "packages/a/tests/extra.test.js"
        write(self.repo / outside, "import {test} from 'vitest'; test('extra', () => {});\n")
        self.result["newTests"].append(outside)
        output = self.committed_gate()
        self.assertIn("PCRC=6", output)
        self.assertIn("declared surface", output)
        self.assertIn(outside, output)
        self.assertNotIn("cross-package", output)
        self.assertFalse((self.repo / ".git/runner-scopes").exists())

    def test_edits_guard_diffs_the_given_parent(self):
        # The parent commit itself changed package b. The ticket only changes
        # package a and has not committed or reached flip-flop.
        self.prepare()
        write(self.repo / "packages/b/value.js", "module.exports = 3;\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "base changes package b")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        self.add_test()
        dump(self.md / "approved-plan.json", self.plan)
        dump(self.md / "tickets/t-001/result.json", self.result)
        output = self.call("bash", self.run, "declared-edits-guard-test",
                           "--mission", "m-001", "--ticket", "t-001",
                           "--sha", self.parent)
        self.assertIn("DERC=0", output)
        self.assertNotIn("not covered", output)

    def test_committed_fixture(self):
        self.prepare()
        self.add_test(fixture=True)
        fixture = "packages/a/tests/fed.test.js"
        self.result["testEdits"] = [{
            "path": fixture, "reason": "Input read by the value test",
            "role": "fixture", "consumedBy": self.result["newTests"],
        }]
        output = self.committed_gate()
        self.assertIn("PCRC=0", output)
        invocations = (self.repo / ".git/runner-scopes").read_text().splitlines()
        self.assertEqual(len(invocations), 1, invocations)
        self.assertTrue(invocations[0].endswith("/tests/value.test.js"), invocations)


def mutations():
    global SKILLS
    driver = "lcars-run/run.sh"
    graph = "lcars-run/workspace-scope.py"
    inputs = "lcars-run/proof-inputs.py"
    variants = [
        ("plan-admits-cross-package", "test_cross_package", driver,
         'plan "$REPO_ROOT" "$PLAN" "$MISSION_DIR" 2>>"$_verr" || _vrc=$?',
         'plan "$REPO_ROOT" "$PLAN" "$MISSION_DIR" 2>>"$_verr" || true'),
        ("leg-ignores-package-graph", "test_cross_package", driver,
         'if ! scope_error="$(printf', 'if scope_error="$(printf'),
        ("committed-graph-ignored", "test_committed_cross_package", driver,
         '"$ticket" "$parent" "$commit" 2>&1 || return 9',
         '"$ticket" "$parent" "$commit" 2>&1 || true'),
        ("edits-guard-drops-parent", "test_edits_guard_diffs_the_given_parent", driver,
         '"$SKILL_DIR/workspace-scope.py" edits "$wt" "$MISSION_DIR" "$t" "$parent"',
         '"$SKILL_DIR/workspace-scope.py" edits "$wt" "$MISSION_DIR" "$t"'),
        ("committed-fixture-becomes-leg", "test_committed_fixture", driver,
         '| proof_runnable_paths "$(ticket_dir "$1")/result.json"', '| cat'),
        ("refuse-valid-package", "test_single_package", graph,
         'if len(owners) > 1 and not rollout:', 'if len(owners) > 0 and not rollout:'),
        ("fixture-becomes-proof-leg", "test_fixture_input", inputs,
         'if path not in inputs:', 'if True:'),
        ("fixture-not-staged", "test_fixture_input", inputs,
         'shutil.copy2(tip / path, destination)', 'pass'),
        ("no-tool-refused", "test_no_workspace", graph,
         'if not workspace:\n        return None',
         'if not workspace:\n        raise Refusal("no tool")'),
        ("unknown-tool-silently-accepted", "test_unknown_workspace", graph,
         'if not pnpm:', 'if not pnpm:\n        return None\n    if False:'),
        ("missing-graph-silently-accepted", "test_unavailable_graph", graph,
         'if result.returncode:', 'if result.returncode:\n        return None\n    if False:'),
        ("plan-missing-scope-accepted", "test_plan_requires_scope", graph,
         'if graph is not None or paths is not None:', 'if paths is not None:'),
        ("honest-no-test-work-refused", "test_explicit_no_test_waiver", graph,
         'if waived:', 'if False:'),
        ("nonmember-accepted", "test_workspace_excludes_package", graph,
         'if missing:', 'if False:'),
        ("fixture-without-consumer", "test_fixture_requires_consumer", inputs,
         'raise ValueError(f"fixture {path}: consumedBy must name declared runnable tests")',
         'pass'),
        ("fixture-satisfies-quality-floor", "test_fixture_alone_not_proof", inputs,
         'if path not in inputs:', 'if True:'),
    ]
    original = SKILLS
    with tempfile.TemporaryDirectory(prefix="mutants-", dir=SCRATCH) as tmp:
        tree = Path(tmp) / "skills"
        tree.mkdir()
        for source in original.iterdir():
            target = tree / source.name
            if source.name == "lcars-run":
                shutil.copytree(source, target)
            else:
                target.symlink_to(os.path.relpath(source, target.parent),
                                  target_is_directory=source.is_dir())
        SKILLS = tree
        try:
            control = unittest.TestResult()
            Scope("test_single_package").run(control)
            if not control.wasSuccessful():
                raise RuntimeError(f"unmutated copied tree failed: {control.errors} {control.failures}")
            print("PASS unmutated copied-tree proof control", flush=True)
            for name, test, file, old, new in variants:
                path = tree / file
                source = path.read_text()
                if source.count(old) != 1:
                    raise RuntimeError(f"{name}: mutation target count {source.count(old)}")
                path.write_text(source.replace(old, new))
                tick = time.monotonic()
                result = unittest.TestResult()
                try:
                    Scope(test).run(result)
                finally:
                    path.write_text(source)
                if result.testsRun != 1 or len(result.failures) != 1 or result.errors:
                    raise RuntimeError(f"{name}: survived or equipment broke: "
                                       f"{result.errors} {result.failures}")
                print(f"CAUGHT {name} ELAPSED {time.monotonic() - tick:.2f}s", flush=True)
        finally:
            SKILLS = original
    return len(variants)


def main():
    (SCRATCH / "tmp").mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str((SCRATCH / "tmp").resolve())
    TOOLS.mkdir(exist_ok=True)
    dump(TOOLS / "package.json", {"private": True, "dependencies": {
        "vitest": "3.2.4", "pnpm": "10.24.0", "@playwright/test": "1.57.0"}})
    installed = run(["npm", "install", "--no-audit", "--no-fund", "--silent"], TOOLS)
    if installed.returncode:
        raise RuntimeError(installed.stdout + installed.stderr)
    os.environ["PATH"] = str((TOOLS / "node_modules/.bin").resolve()) + ":" + os.environ["PATH"]
    suite = (unittest.defaultTestLoader.loadTestsFromNames(
        sys.argv[1:], module=sys.modules[__name__]) if sys.argv[1:]
        else unittest.defaultTestLoader.loadTestsFromTestCase(Scope))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        return 1
    if sys.argv[1:]:
        return 0
    count = mutations()
    print(f"PASS {result.testsRun} behavior controls, {count} mutations, "
          "1 copied-tree control; workers=0, --model=0", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
