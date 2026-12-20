"""S430: approved proof obligations through the public gate and review seams."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


ROOT = Path.cwd()
RUN = ROOT / "skills/lcars-run/run.sh"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def dump(path, value):
    write(path, json.dumps(value, indent=2) + "\n")


class ProofObligations(unittest.TestCase):
    def setUp(self):
        scratch = ROOT / ".s402"
        scratch.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="proof-obligations-", dir=scratch)
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.env = dict(os.environ, CI="1", LCARS_GH_BIN="true",
                        LCARS_NOTIFY="true", LCARS_OWNER_ENFORCE="0",
                        LCARS_USAGE_CAPTURE="0", PYTHONDONTWRITEBYTECODE="1",
                        LCARS_WORKER_BIN="copilot", LCARS_VERSION_CHECK="0")
        for key in ("LCARS_TEST_CMD", "LCARS_TESTS_DIR", "LCARS_WORKER_ROLE",
                    "LCARS_ECH_AS", "LCARS_ECH_CALLER"):
            self.env.pop(key, None)
        tools = self.repo / ".git/test-tools"
        self.env["PATH"] = str(tools) + ":" + self.env["PATH"]
        self.call("git", "init", "-q", "-b", "fixture")
        self.call("git", "config", "user.name", "S430")
        self.call("git", "config", "user.email", "s430@example.invalid")
        self.call("git", "config", "commit.gpgsign", "false")
        self.call("git", "config", "core.hooksPath", ".git/hooks")
        for name in ("claude", "copilot"):
            path = tools / name
            write(path, '#!/bin/sh\nprintf "%s\\n" "$*" >> .git/ai-calls\nexit 97\n')
            path.chmod(0o755)
        self.addCleanup(lambda: self.assertFalse((self.repo / ".git/ai-calls").exists()))
        dump(self.repo / "package.json", {"name": "proof-fixture", "private": True})
        write(self.repo / "value.js", "module.exports = 1;\n")
        self.test_path = "tests/value.test.js"
        self.test_source = (
            "const {test} = require('node:test');\n"
            "const assert = require('node:assert/strict');\n"
            "test('value is two', () => assert.equal(require('../value.js'), 2));\n")
        write(self.repo / self.test_path, self.test_source)
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "parent with failing approved proof")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        self.md = self.repo / ".git/lcars/missions/m-proof"
        self.td = self.md / "tickets/t-001"
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "node",
            "testCommand": 'node --test "$LCARS_TESTS_DIR"', "gateTimeout": 20})
        dump(self.md / "state.json", {
            "id": "m-proof", "stage": "implement", "branch": "fixture",
            "base": "fixture", "type": "bug", "title": "Value is two"})
        self.ticket = {
            "id": "t-001", "title": "Value is two", "description": "Value is two",
            "acceptanceCriteria": ["Value is two"], "dependencies": [],
            "estimatedReadLoc": 10, "estimatedTestLoc": 10, "estimatedNewLoc": 1,
            "rationale": "One behavior", "relevantFiles": ["value.js"],
            "testFiles": [self.test_path], "testRunner": "node",
        }
        self.plan()
        dump(self.td / "result.json", {
            "ticketId": "t-001", "passed": True, "attempts": 1, "summary": "Fixed value",
            "newTests": [], "testEdits": [], "flipFlop": "expected"})

    def run_command(self, *args):
        return subprocess.run(args, cwd=self.repo, env=self.env, text=True,
                              capture_output=True, timeout=90,
                              stdin=subprocess.DEVNULL)

    def call(self, *args):
        result = self.run_command(*args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def plan(self):
        for name in ("plan.json", "approved-plan.json"):
            dump(self.md / name, [self.ticket])

    def gate(self, command, marker):
        output = self.call("bash", str(RUN), command, "--mission", "m-proof",
                           "--ticket", "t-001", "--sha", self.parent)
        verdict = next(line for line in output.splitlines() if line.startswith(marker))
        return int(verdict.split("=", 1)[1]), output

    def test_unchanged_approved_proof_runs_red_on_parent_green_on_tip(self):
        write(self.repo / "value.js", "module.exports = 2;\n")
        for command, marker in (
                ("declared-edits-guard-test", "DERC="),
                ("proof-quality-floor-test", "QFRC="),
                ("flip-flop-gate-test", "FFRC=")):
            with self.subTest(gate=command):
                rc, output = self.gate(command, marker)
                self.assertEqual(rc, 0, output)
        self.assertEqual((self.repo / self.test_path).read_text(), self.test_source)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertEqual(proof["verdict"], "pass")
        self.assertEqual(proof["testFiles"], [self.test_path])
        self.assertEqual(proof["executed"]["tip"], "1")
        self.assertNotEqual(proof["parent"]["rc"], 0)

    def test_unchanged_approved_test_neither_edited_nor_executed_refuses(self):
        skipped = "tests/obligation.test.js"
        write(self.repo / skipped,
              "const {test} = require('node:test');\n"
              "test.skip('required obligation', () => { throw new Error('not run'); });\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "approved obligation that the runner skips")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        self.ticket["testFiles"].append(skipped)
        self.plan()
        write(self.repo / "value.js", "module.exports = 2;\n")
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertNotEqual(rc, 0, output)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertIn(skipped, proof["declaredRan"]["unaccounted"])
        self.assertEqual(proof["verdict"], "inconclusive")

    def unexecuted_obligation(self, source, reporter="spec", wrapped=False):
        skipped = "tests/obligation.test.js"
        write(self.repo / skipped, source)
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "approved skipped obligation")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        self.ticket["testFiles"].append(skipped)
        self.plan()
        command = f'node --test --test-reporter={reporter} "$LCARS_TESTS_DIR"'
        if wrapped:
            write(self.repo / ".git/run-tests.sh",
                  "#!/bin/sh\nunset NODE_OPTIONS\n" + command + "\n")
            command = "bash .git/run-tests.sh"
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "node",
            "testCommand": command,
            "gateTimeout": 20})
        self.env["FORCE_COLOR"] = "1"
        write(self.repo / "value.js", "module.exports = 2;\n")
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertNotEqual(rc, 0, output)
        self.assertIn(skipped, output)
        self.assertIn("declared but never executed", output)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertTrue(proof["declaredRan"]["checked"])
        self.assertIn(skipped, proof["declaredRan"]["unaccounted"])
        self.assertEqual(proof["verdict"], "inconclusive")

    def test_colored_runner_cannot_credit_a_skipped_approved_test_by_file_presence(self):
        self.unexecuted_obligation(
            "const {test} = require('node:test');\n"
            "test.skip('required obligation', () => { throw new Error('not run'); });\n")

    def test_imported_executing_tests_still_discharge_an_approved_file_with_a_skip(self):
        second = "tests/obligation.test.js"
        write(self.repo / "support.js",
              self.test_source.replace("../value.js", "./value.js"))
        write(self.repo / second,
            "const {test} = require('node:test');\n"
            "require('../support.js');\n"
            "test.skip('required obligation', () => { throw new Error('not run'); });\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "approved entrypoint imports executing tests")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        self.ticket["testFiles"].append(second)
        self.plan()
        write(self.repo / "value.js", "module.exports = 2;\n")
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertEqual(rc, 0, output)

    def test_unchanged_approved_files_with_an_unrelated_skip_still_pass(self):
        second = "tests/second.test.js"
        write(self.repo / second, self.test_source
              + "test.skip('unrelated pending case', () => {});\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "approved proof with a pending sibling case")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        self.ticket["testFiles"].append(second)
        self.plan()
        write(self.repo / "value.js", "module.exports = 2;\n")
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertEqual(rc, 0, output)

    def test_unchanged_approved_proof_still_passes_through_a_runner_wrapper(self):
        write(self.repo / "run-tests.sh", '#!/bin/sh\nnode --test "$LCARS_TESTS_DIR"\n')
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "repository test entrypoint")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "node",
            "testCommand": "bash run-tests.sh", "gateTimeout": 20})
        write(self.repo / "value.js", "module.exports = 2;\n")
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertEqual(rc, 0, output)

    def test_unobserved_parent_execution_cannot_discharge_approved_proof(self):
        write(self.repo / "run-tests.sh",
              '#!/bin/sh\n'
              'if [ "$(node -p "require(\'./value.js\')")" = 1 ]; then\n'
              '  exec node --test --test-reporter=dot "$LCARS_TESTS_DIR"\n'
              'fi\n'
              'exec node --test "$LCARS_TESTS_DIR"\n')
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "test entrypoint with opaque parent output")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "node",
            "testCommand": "bash run-tests.sh", "gateTimeout": 20})
        write(self.repo / "value.js", "module.exports = 2;\n")
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertNotEqual(rc, 0, output)
        self.assertIn("PARENT", output)
        self.assertIn(self.test_path, output)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertFalse(proof["executed"]["checked"])
        self.assertIn(self.test_path, proof["declaredRan"]["unaccounted"])

    def test_unchanged_approved_proof_still_passes_without_process_isolation(self):
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "node",
            "testCommand": 'node --test --test-isolation=none "$LCARS_TESTS_DIR"',
            "gateTimeout": 20})
        write(self.repo / "value.js", "module.exports = 2;\n")
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertEqual(rc, 0, output)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertEqual(proof["executed"]["tip"], "1")

    def test_unobserved_execution_cannot_be_discharged_by_exit_status_ablation(self):
        self.unexecuted_obligation(
            "const {test} = require('node:test');\n"
            "test.skip('required obligation', () => { throw new Error('not run'); });\n",
            reporter="dot", wrapped=True)

    def test_whole_file_skipped_by_runner_never_discharges_approved_proof(self):
        self.unexecuted_obligation(
            self.test_source.replace("value is two", "required obligation"),
            reporter="spec --test-skip-pattern='required obligation'")

    def test_describe_skip_never_discharges_approved_proof(self):
        self.unexecuted_obligation(
            "const {describe, test} = require('node:test');\n"
            "describe.skip('whole suite', () => {\n"
            "  test('required obligation', () => { throw new Error('not run'); });\n"
            "});\n")

    def test_runtime_skip_never_discharges_a_file_scoped_approved_obligation(self):
        write(self.repo / "tests/smoke.test.js",
              "const {test} = require('node:test');\n"
              "for (let i = 0; i < 3; i++) test('unrelated smoke ' + i, () => {});\n")
        self.unexecuted_obligation(
            "const {test} = require('node:test');\n"
            "test('required obligation', context => context.skip('not proof'));\n")

    def test_runtime_skip_never_discharges_proof_when_all_test_files_are_declared(self):
        self.unexecuted_obligation(
            "const {test} = require('node:test');\n"
            "test('required obligation', context => context.skip('not proof'));\n")

    def test_if_false_never_discharges_approved_proof(self):
        self.unexecuted_obligation(
            "const {test} = require('node:test');\n"
            "if (false) test('required obligation', () => { throw new Error('not run'); });\n")

    def test_early_return_never_discharges_approved_proof(self):
        self.unexecuted_obligation(
            "const {test} = require('node:test');\n"
            "return;\n"
            "test('required obligation', () => { throw new Error('not run'); });\n")

    def configure_vitest(self, flags=""):
        runner = os.environ.get("LCARS_TEST_VITEST")
        if not runner:
            self.skipTest("set LCARS_TEST_VITEST to a local vitest.mjs for real Vitest controls")
        runner = Path(runner).resolve()
        if not (self.repo / "node_modules").exists():
            (self.repo / "node_modules").symlink_to(runner.parent.parent, target_is_directory=True)
        write(self.repo / ".gitignore", "node_modules\n")
        self.ticket["testRunner"] = "vitest"
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "vitest",
            "testCommand": f'node {shlex.quote(str(runner))} run "$LCARS_TESTS_DIR" {flags}',
            "gateTimeout": 20})
        self.env["FORCE_COLOR"] = "1"

    def vitest_value_test(self):
        return ("import {test, expect} from 'vitest';\n"
                "import value from '../value.js';\n"
                "test('value is two', () => expect(value).toBe(2));\n")

    def test_real_vitest_skip_forms_never_discharge_approved_proof(self):
        skipped = "tests/obligation.test.js"
        body = "test('required obligation', () => { throw new Error('not run'); });"
        cases = {
            "test.skip": (body.replace("test(", "test.skip("), ""),
            "whole-file exclusion": (body, f"--exclude {skipped}"),
            "describe.skip": ("describe.skip('suite', () => { " + body + " });", ""),
            "if false": ("if (false) { " + body + " }", ""),
            "early return": ("describe('suite', () => { return; " + body + " });", ""),
        }
        for form, (source, flags) in cases.items():
            with self.subTest(form=form):
                self.configure_vitest(flags)
                write(self.repo / self.test_path, self.vitest_value_test())
                write(self.repo / skipped, "import {test, describe} from 'vitest';\n" + source + "\n")
                write(self.repo / "value.js", "module.exports = 1;\n")
                self.call("git", "add", ".")
                self.call("git", "commit", "-qm", "approved " + form + " obligation")
                self.parent = self.call("git", "rev-parse", "HEAD").strip()
                self.ticket["testFiles"] = [self.test_path, skipped]
                self.plan()
                write(self.repo / "value.js", "module.exports = 2;\n")
                rc, output = self.gate("flip-flop-gate-test", "FFRC=")
                self.assertNotEqual(rc, 0, output)
                proof = json.loads((self.td / "flip-flop.json").read_text())
                self.assertNotEqual(proof["verdict"], "pass")
                if form in ("test.skip", "whole-file exclusion", "describe.skip"):
                    self.assertIn("declared but never executed", output)
                    self.assertIn(skipped, proof["declaredRan"]["unaccounted"])

    def test_real_vitest_unchanged_approved_proof_still_passes(self):
        self.configure_vitest()
        source = self.vitest_value_test()
        write(self.repo / self.test_path, source)
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "approved unchanged Vitest regression")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        self.plan()
        write(self.repo / "value.js", "module.exports = 2;\n")
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertEqual(rc, 0, output)
        self.assertEqual((self.repo / self.test_path).read_text(), source)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertTrue(proof["executed"]["checked"])
        self.assertEqual(proof["executed"]["tip"], "1")
        self.assertNotEqual(proof["parent"]["rc"], 0)

    def test_unchanged_approved_inert_file_cannot_be_excluded_as_proof(self):
        (self.repo / self.test_path).unlink()
        self.test_path = "tests/test_value.py"
        inert = "tests/test_inert.py"
        write(self.repo / "value.py", "def value():\n    return 1\n")
        write(self.repo / self.test_path,
              "import unittest\nfrom value import value\n"
              "class Value(unittest.TestCase):\n"
              "    def test_value(self):\n        self.assertEqual(value(), 2)\n")
        write(self.repo / inert, '"""No test or callable proof lives here."""\n')
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "approved test and an inert unexecuted obligation")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        self.ticket.update(relevantFiles=["value.py"], testFiles=[self.test_path, inert])
        self.ticket.pop("testRunner")
        self.plan()
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "py",
            "testCommand": 'python3 -m unittest discover -s "$LCARS_TESTS_DIR" -p "test_*.py"',
            "gateTimeout": 20})
        write(self.repo / "value.py", "def value():\n    return 2\n")
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertNotEqual(rc, 0, output)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertIn(inert, proof["declaredRan"]["unaccounted"])

    def test_unapproved_test_edit_still_refuses(self):
        outside = "tests/unapproved.test.js"
        write(self.repo / outside, self.test_source)
        dump(self.td / "result.json", {
            "ticketId": "t-001", "passed": True, "attempts": 1, "summary": "Extra",
            "newTests": [outside], "testEdits": [], "flipFlop": "expected"})
        rc, output = self.gate("declared-edits-guard-test", "DERC=")
        self.assertEqual(rc, 1, output)
        self.assertIn("unapproved: " + outside, output)

    def test_editing_one_approved_test_does_not_require_editing_its_sibling(self):
        sibling = "tests/sibling.test.js"
        write(self.repo / sibling, self.test_source)
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "another approved assertion")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        self.ticket["testFiles"].append(sibling)
        self.plan()
        write(self.repo / "value.js", "module.exports = 2;\n")
        write(self.repo / self.test_path,
              self.test_source.replace("'value is two'", "'public value is two'"))
        dump(self.td / "result.json", {
            "ticketId": "t-001", "passed": True, "attempts": 1, "summary": "Fixed",
            "newTests": [], "testEdits": [
                {"path": self.test_path, "reason": "Clarify the assertion label"}],
            "flipFlop": "expected"})
        rc, output = self.gate("declared-edits-guard-test", "DERC=")
        self.assertEqual(rc, 0, output)
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertEqual(rc, 0, output)

    def test_plan_review_refuses_mixed_runners_naming_both_proof_files(self):
        vitest = "tests/unit.test.ts"
        playwright = "tests/browser.test.ts"
        write(self.repo / vitest,
              "import {test, expect} from 'vitest';\n"
              "test('value', () => expect(2).toBe(2));\n")
        write(self.repo / playwright,
              "import {test, expect} from '@playwright/test';\n"
              "test('page', async ({page}) => { await expect(page).toHaveTitle('Value'); });\n")
        self.ticket.update(testRunner="vitest", testFiles=[vitest, playwright])
        dump(self.md / "plan.json", [self.ticket])
        (self.md / "approved-plan.json").unlink()
        dump(self.md / "state.json", {
            "id": "m-proof", "stage": "plan-review", "branch": "fixture",
            "type": "bug", "planReviewRound": 3})
        dump(self.md / "verdict.json", {"passed": True, "issues": []})
        output = self.call("bash", str(RUN), "review-save", "--mission", "m-proof",
                           "--verdict", str(self.md / "verdict.json"))
        state = json.loads((self.md / "state.json").read_text())
        self.assertEqual(state["stage"], "plan", output)
        self.assertFalse((self.md / "approved-plan.json").exists(), output)
        for detail in (vitest, playwright, "vitest", "playwright"):
            self.assertIn(detail, output)

    def manifest_repair(self, approved=True, runner="node"):
        (self.repo / self.test_path).unlink()
        self.test_path = "tests/manifest.test.js"
        self.test_source = """const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const manifest =
// manifest:start
["beta.json", "alpha.json"]
// manifest:end
;
const scan = () => fs.readdirSync(path.join(__dirname, '../data')).sort();
test('manifest names the scanned files', () => assert.deepEqual(scan(), [...manifest].sort()));
"""
        if runner == "vitest":
            self.configure_vitest()
            self.test_source = self.test_source.replace(
                "const {test} = require('node:test');", "import {test} from 'vitest';")
        write(self.repo / self.test_path, self.test_source)
        write(self.repo / "data/alpha.json", "{}\n")
        write(self.repo / "data/beta.json", "{}\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "self-contained scanning manifest assertion")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        self.ticket.update(relevantFiles=[self.test_path], testFiles=[self.test_path])
        declaration = {"path": self.test_path, "startMarker": "// manifest:start",
                       "endMarker": "// manifest:end"}
        if approved:
            self.ticket["dataRepair"] = declaration
        self.plan()
        write(self.repo / self.test_path, self.test_source.replace(
            '["beta.json", "alpha.json"]', '["alpha.json", "beta.json"]'))
        dump(self.td / "result.json", {
            "ticketId": "t-001", "passed": True, "attempts": 1,
            "summary": "Canonicalize the declared manifest data without changing its scan",
            "newTests": [], "testEdits": [
                {"path": self.test_path, "reason": "Canonical manifest order"}],
            "flipFlop": "expected", "dataRepair": declaration})

    def test_approved_data_repair_proves_green_assertion_with_scan_unchanged(self):
        self.manifest_repair()
        for gate, marker in (("declared-edits-guard-test", "DERC="),
                             ("proof-quality-floor-test", "QFRC="),
                             ("flip-flop-gate-test", "FFRC=")):
            rc, output = self.gate(gate, marker)
            self.assertEqual(rc, 0, output)
        self.assertNotIn("red-on-parent is not proven", output)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertEqual(proof["verdict"], "pass")
        self.assertEqual(proof["proofKind"], "data-repair")
        self.assertEqual(proof["parent"]["rc"], 0)
        self.assertIn("scan unchanged", proof["reason"])

    def test_real_vitest_plan_approved_data_repair_still_passes(self):
        self.manifest_repair(runner="vitest")
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertEqual(rc, 0, output)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertEqual(proof["proofKind"], "data-repair")
        self.assertEqual(proof["parent"]["rc"], 0)
        self.assertEqual(proof["executed"]["tip"], "1")

    def test_data_repair_that_changes_the_scan_is_refused(self):
        self.manifest_repair()
        file = self.repo / self.test_path
        write(file, file.read_text().replace(".readdirSync(", ".readdirSync /* changed scan */ ("))
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertEqual(rc, 1, output)
        self.assertIn("scan changed", output)

    def test_worker_result_cannot_award_itself_data_repair(self):
        self.manifest_repair(approved=False)
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertEqual(rc, 1, output)
        self.assertIn("dataRepair (data-repair)", output)
        self.assertIn("approved-plan.json", output)
        self.assertIn("plan-approved", output)
        self.assertNotIn("could not measure", output)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertEqual(proof["proofKind"], "flip-flop")
        self.assertIn("a worker result cannot grant it", proof["reason"])
        self.assertFalse(proof["parentLeg"]["ran"])

    def test_data_repair_region_cannot_contain_executable_scan_changes(self):
        self.manifest_repair()
        file = self.repo / self.test_path
        write(file, file.read_text().replace(
            '["alpha.json", "beta.json"]',
            '(process.env.CI ? ["alpha.json", "beta.json"] : [])'))
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertEqual(rc, 1, output)
        self.assertIn("data repair refused", output)

    def test_parent_green_unchanged_proof_is_failure_not_could_not_measure(self):
        write(self.repo / "value.js", "module.exports = 2;\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "approved proof already green")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        write(self.repo / "value.js", "module.exports = 2; // no behavior change\n")
        rc, output = self.gate("flip-flop-gate-test", "FFRC=")
        self.assertEqual(rc, 1, output)
        self.assertIn("PASS on the PARENT commit", output)
        self.assertNotIn("could not measure", output)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertEqual(proof["outcome"], "failure")

    def worker(self, tamper=False, new_test=False):
        self.call("git", "branch", "lcars/m-proof")
        dump(self.md / "state.json", {
            "id": "m-proof", "stage": "implement", "branch": "lcars/m-proof",
            "base": "fixture", "type": "bug", "title": "Value is two"})
        dump(self.md / "waves.json", [
            {"wave": 1, "tickets": [{"id": "t-001", "issue": None}]}])
        adapter = self.repo / ".git/test-adapter.sh"
        write(adapter, """#!/usr/bin/env bash
printf '0\\n' >"$4/.worker.rc"
[ "$LCARS_WORKER_ROLE" = implement-tdd ] || exit 0
export S430_OUT="$4"
python3 - <<'PY'
import json, os
from pathlib import Path
Path("value.js").write_text("module.exports = 2;\\n")
new = []
if os.environ["S430_NEW_TEST"]:
    new = [os.environ["S430_NEW_TEST"]]
    Path(new[0]).write_text(os.environ["S430_TEST_SOURCE"])
if os.environ["S430_TAMPER"] == "plan":
    mission = Path(os.environ["S430_MISSION"])
    plan = json.loads((mission / "approved-plan.json").read_text())
    new = ["tests/self-approved.test.js"]
    plan[0]["testFiles"] += new
    (mission / "approved-plan.json").write_text(json.dumps(plan, indent=2) + "\\n")
    Path(new[0]).write_text(os.environ["S430_TEST_SOURCE"])
if os.environ["S430_TAMPER"] == "receipt":
    mission = Path(os.environ["S430_MISSION"])
    receipt = mission.parent.parent / "proof-scope-corrections" / mission.name / "t-001.json"
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text('{"worker": "self-approved"}\\n')
result = {"ticketId": "t-001", "passed": True, "attempts": 1, "summary": "Fixed value",
          "newTests": new, "testEdits": [], "flipFlop": "expected"}
(Path(os.environ["S430_OUT"]) / "result.json").write_text(json.dumps(result, indent=2) + "\\n")
PY
""")
        self.env.update(LCARS_WORKER_ADAPTER=str(adapter), LCARS_WORKER_TRIES="1",
                        LCARS_XO_ENFORCE="0", LCARS_WORKER_HANG_SECS="0",
                        S430_MISSION=str(self.md),
                        S430_TAMPER="plan" if tamper is True else str(tamper),
                        S430_NEW_TEST=self.test_path if new_test else "",
                        S430_TEST_SOURCE=self.test_source)

    def assert_worker_fenced(self, tamper, path):
        self.worker(tamper=tamper)
        result = self.run_command("bash", str(RUN), "implement-ticket",
                                  "--mission", "m-proof", "--ticket", "t-001")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(
            "WORKER FENCE BREACH — a worker cannot edit approved-plan.json or "
            "proof-scope-corrections to approve its own work. The Stage is stopped "
            "and NOTHING has been repaired. Inspect the Mission before re-running; "
            "only the captain or main may use recorded correct-ticket.",
            result.stdout + result.stderr)
        events = [json.loads(line) for line in (self.md / "events.jsonl").read_text().splitlines()]
        breaches = [event for event in events if event["type"] == "worker_fence_breach"]
        self.assertTrue(breaches, result.stdout + result.stderr)
        self.assertIn(path, str(breaches))
        self.assertFalse((self.td / ".commit-sha").exists())

    def test_worker_still_cannot_edit_approved_plan_to_award_itself_proof(self):
        self.assert_worker_fenced("plan", "approved-plan.json")

    def test_worker_still_cannot_edit_a_proof_scope_correction_receipt(self):
        self.assert_worker_fenced("receipt", "proof-scope-corrections")

    def test_ordinary_ticket_with_a_new_test_is_delivered_by_real_driver(self):
        self.test_path = "tests/added.test.js"
        self.ticket["testFiles"] = [self.test_path]
        self.plan()
        self.worker(new_test=True)
        output = self.call("bash", str(RUN), "implement-ticket",
                           "--mission", "m-proof", "--ticket", "t-001")
        result = json.loads((self.td / "result.json").read_text())
        self.assertTrue(result["passed"], output)
        self.assertEqual(result["newTests"], [self.test_path])
        sha = (self.td / ".commit-sha").read_text().strip()
        self.call("git", "merge-base", "--is-ancestor", sha, "lcars/m-proof")
        self.assertEqual(self.call("git", "show", f"lcars/m-proof:{self.test_path}"),
                         self.test_source)
        proof = json.loads((self.td / "flip-flop.json").read_text())
        self.assertEqual(proof["verdict"], "pass")
        self.assertNotEqual(proof["parent"]["rc"], 0)

    def test_real_driver_cannot_land_a_code_only_fix_with_a_skipped_obligation(self):
        skipped = "tests/obligation.test.js"
        write(self.repo / skipped,
              "const {test} = require('node:test');\n"
              "test.skip('required obligation', () => { throw new Error('not run'); });\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "approved skipped obligation")
        self.ticket["testFiles"].append(skipped)
        self.plan()
        self.worker()
        result = self.run_command("bash", str(RUN), "implement-ticket",
                                  "--mission", "m-proof", "--ticket", "t-001")
        output = result.stdout + result.stderr
        self.assertIn("IMPLEMENT: ticket flagged", output)
        self.assertIn("declared but never executed", output)
        self.assertIn(skipped, output)
        self.assertFalse((self.td / ".commit-sha").exists())
        self.assertFalse((self.td / "result.json").exists())
        self.assertIn("awaiting-human", output)
        self.assertEqual(self.call("git", "show", "lcars/m-proof:value.js"),
                         "module.exports = 1;\n")

    def test_unchanged_approved_proof_is_snapshotted_and_delivered_by_real_driver(self):
        self.worker()
        output = self.call("bash", str(RUN), "implement-ticket",
                           "--mission", "m-proof", "--ticket", "t-001")
        result = json.loads((self.td / "result.json").read_text())
        self.assertTrue(result["passed"], output)
        self.assertIn(self.test_path, (self.td / "proof-tests.sha256").read_text())
        sha = (self.td / ".commit-sha").read_text().strip()
        self.call("git", "merge-base", "--is-ancestor", sha, "lcars/m-proof")
        delivered_test = self.call("git", "show", f"lcars/m-proof:{self.test_path}")
        self.assertEqual(delivered_test, self.test_source)
        self.assertEqual((self.repo / "value.js").read_text(), "module.exports = 1;\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
