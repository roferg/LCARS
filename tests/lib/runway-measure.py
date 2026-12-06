"""Measurement errors are not assertion failures; mutations run by default."""
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


SCRATCH = Path(".s397")
SKILLS = Path(os.environ.get("LCARS_MEASURE_SKILLS", "skills"))


def load_report():
    spec = importlib.util.spec_from_file_location(
        "measure_report", SKILLS / "lcars-run/failure-report.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Measure(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="measure-", dir=SCRATCH)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def call(self, *args):
        result = subprocess.run(args, cwd=self.root, env=self.env, text=True,
                                capture_output=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def dump(self, path, value):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value, indent=2))

    def prepare(self, runner="vitest"):
        shutil.copytree(SKILLS, self.root / "skills")
        self.env = dict(os.environ, TMPDIR=".s397/tmp", LCARS_GH_BIN="true",
                        LCARS_NOTIFY="true", LCARS_USAGE_CAPTURE="0",
                        LCARS_OWNER_ENFORCE="0", PYTHONDONTWRITEBYTECODE="1")
        for key in ("LCARS_TEST_CMD", "LCARS_TESTS_DIR", "LCARS_STATE_LIB",
                    "LCARS_COMMON_LIB", "LCARS_RENDER_LIB"):
            self.env.pop(key, None)
        (self.root / ".s397/tmp").mkdir(parents=True)
        self.call("git", "init", "-q", "-b", "fixture")
        self.call("git", "config", "user.name", "Measure")
        self.call("git", "config", "user.email", "measure@example.invalid")
        self.call("git", "config", "commit.gpgsign", "false")
        self.call("git", "config", "core.hooksPath", ".git/hooks")
        (self.root / ".gitignore").write_text("skills\nnode_modules\n.s397\n")
        self.dump("package.json", {"private": True})
        (self.root / "value.js").write_text("module.exports = 1;\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "parent")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        shutil.copytree(SCRATCH / "tools/node_modules", self.root / "node_modules",
                        copy_function=os.link, symlinks=True)
        self.md = ".git/lcars/missions/m-001"
        self.td = self.md + "/tickets/t-001"
        self.config = {
            "stack": "js", "testRunner": runner, "gateTimeout": 20,
            "testCommand": ('node node_modules/vitest/vitest.mjs run --maxWorkers=1 '
                            '--no-file-parallelism "$LCARS_TESTS_DIR"'),
            "worktreeSetupCommand": (
                'root=$(dirname "$(git rev-parse --git-common-dir)"); '
                'ln -s "$root/node_modules" node_modules'),
        }
        self.dump(".git/lcars/config.json", self.config)
        self.dump(self.md + "/state.json",
                  {"id": "m-001", "stage": "implement", "branch": "fixture"})
        self.dump(self.md + "/waves.json",
                  [{"wave": 1, "tickets": [{"id": "t-001", "issue": None}]}])
        self.dump(self.md + "/approved-plan.json", [{
            "id": "t-001", "testFiles": ["value.test.js"],
            "title": "Value", "description": "Value is two",
        }])
        self.result = {
            "ticketId": "t-001", "passed": True, "attempts": 1,
            "summary": "Value", "newTests": ["value.test.js"],
            "testEdits": [], "flipFlop": "expected",
        }
        self.dump(self.td + "/result.json", self.result)
        (self.root / "value.test.js").write_text(
            "import {test, expect} from 'vitest';\n"
            "test('value', () => expect(1).toBe(2));\n")

    def gate(self):
        self.dump(".git/lcars/config.json", self.config)
        output = self.call("bash", "skills/lcars-run/run.sh", "flip-flop-gate-test",
                           "--mission", "m-001", "--ticket", "t-001",
                           "--sha", self.parent)
        proof = json.loads((self.root / self.td / "flip-flop.json").read_text())
        return output, proof

    def test_structured_error_and_failure(self):
        report = self.root / "report.xml"
        report.write_text(
            '<testsuite><testcase name="setup"><error>fixture crashed</error>'
            '</testcase><testcase name="value"><failure>assert 1 == 2</failure>'
            '</testcase></testsuite>')
        feedback = load_report().feedback("pytest", str(report), ".", "", 1)
        self.assertEqual(feedback["outcome"], "failure", feedback)
        self.assertEqual([x["kind"] for x in feedback["failures"]],
                         ["error", "failure"])
        report.write_text(
            '<testsuite><testcase name="setup"><error>fixture crashed</error>'
            '</testcase></testsuite>')
        feedback = load_report().feedback("pytest", str(report), ".", "", 1)
        self.assertEqual(feedback["outcome"], "error", feedback)

    def test_honest_red(self):
        self.prepare()
        output, proof = self.gate()
        self.assertEqual(proof["outcome"], "failure", proof)
        self.assertEqual(proof["verdict"], "fail", proof)
        self.assertIn("failure", output.lower())

    def test_runner_never_started(self):
        self.prepare()
        self.config["testCommand"] = 'node missing-runner.js "$LCARS_TESTS_DIR"'
        output, proof = self.gate()
        self.assertEqual(proof["outcome"], "error", proof)
        self.assertIn("could not measure", output.lower())
        self.assertIn("cause is undetermined", proof["reason"])
        self.assertIn("missing-runner", proof["tip"]["tail"])
        self.assertNotIn("a file-process boot failure", proof["reason"])

    def test_zero_tests(self):
        self.prepare()
        (self.root / "value.test.js").write_text(
            "import {test} from 'vitest'; test.skip('not executed', () => {});\n")
        output, proof = self.gate()
        self.assertEqual(proof["outcome"], "error", proof)
        self.assertIn("could not measure", output.lower())
        self.assertIn("scope, package selection", proof["reason"])

    def test_append_hostile_readiness(self):
        self.prepare()
        self.config["testCommand"] = "case x in x) printf ran > .git/ran;; esac"
        for runner in ("vitest", "playwright", "jest", "pytest"):
            self.config["testRunner"] = runner
            self.dump(".git/lcars/config.json", self.config)
            output = self.call("bash", "-c",
                               'source skills/lcars-init/lcars-common.sh; '
                               'lcars_test_readiness_status .git/lcars/config.json; '
                               'printf "%s:%s\\n" "$LCARS_TESTREADY_STATUS" '
                               '"$LCARS_TESTREADY_BROKEN_WHY"')
            self.assertIn("broken:unparseable", output, runner)
        self.assertFalse((self.root / ".git/ran").exists())

    def test_inherited_runner_warning_even_when_absorbed(self):
        self.prepare(runner="playwright")
        # A package-local adapter absorbs foreign reporter flags. Its successful
        # loading must not suppress the declaration warning.
        (self.root / "reporter-plugin.cjs").write_text(
            "require('fs').writeFileSync('.git/plugin-loaded', 'yes');\n"
            "module.exports = args => args.slice(0, 1);\n")
        (self.root / "dispatch.cjs").write_text(
            "const args = require('./reporter-plugin.cjs')(process.argv.slice(2));\n"
            "const result = require('child_process').spawnSync(process.execPath,\n"
            " ['node_modules/vitest/vitest.mjs', 'run', '--maxWorkers=1',\n"
            " '--no-file-parallelism', ...args], {stdio: 'inherit'});\n"
            "process.exit(result.status);\n")
        self.config["testCommand"] = 'node dispatch.cjs "$LCARS_TESTS_DIR"'
        output, proof = self.gate()
        self.assertTrue((self.root / ".git/plugin-loaded").exists())
        self.assertIn("WARNING: TEST RUNNER MISMATCH", output)
        self.assertIn("inherits testRunner=playwright", output)
        self.assertIn("value.test.js declares vitest", output)
        self.assertEqual(proof["outcome"], "failure", proof)

    def test_cross_package_is_measurement_error(self):
        self.prepare()
        for package in ("a", "b"):
            directory = self.root / "packages" / package
            directory.mkdir(parents=True)
            (directory / "package.json").write_text('{"private":true}')
            (directory / "value.test.js").write_text(
                "import {test} from 'vitest'; test('value', () => {});\n")
        paths = ["packages/a/value.test.js", "packages/b/value.test.js"]
        self.result["newTests"] = paths
        self.dump(self.td + "/result.json", self.result)
        self.dump(self.md + "/approved-plan.json",
                  [{"id": "t-001", "testFiles": paths}])
        output, proof = self.gate()
        self.assertEqual(proof["outcome"], "error", proof)
        self.assertIn("cross-package test declaration", proof["reason"])
        self.assertIn("could not measure", output.lower())
        self.assertNotIn("the TIP leg collected ZERO tests", proof["reason"])

    def test_single_package_surface_drift_is_measurement_error(self):
        self.prepare()
        self.dump(self.md + "/approved-plan.json", [
            {"id": "t-001", "relevantFiles": ["value.js"],
             "testFiles": ["value.test.js"]},
            {"id": "t-002", "dependencies": ["t-001"],
             "relevantFiles": ["other.js"], "testFiles": ["other.test.js"]},
        ])
        self.call("bash", "skills/lcars-run/run.sh", "declare-rollout",
                  "--mission", "m-001", "--plan", self.md + "/approved-plan.json",
                  "--detail", "Roll out value two across two shards")
        outside = "extra.test.js"
        (self.root / outside).write_text(
            "import {test} from 'vitest'; test('extra', () => {});\n")
        self.result["newTests"].append(outside)
        self.dump(self.td + "/result.json", self.result)
        output, proof = self.gate()
        self.assertEqual(proof["outcome"], "error", proof)
        self.assertIn("declared surface", proof["reason"])
        self.assertIn(outside, proof["reason"])
        self.assertNotIn("cross-package", proof["reason"])
        self.assertIn("could not measure", output.lower())
        self.assertEqual(proof["tip"]["cmd"], "", proof)

    def test_inherited_runner_warning_without_absorber(self):
        self.prepare(runner="playwright")
        output, proof = self.gate()
        self.assertIn("WARNING: TEST RUNNER MISMATCH", output)
        self.assertEqual(proof["outcome"], "error", proof)

    def test_explicit_runner_overrides_default(self):
        self.prepare(runner="playwright")
        self.dump(self.md + "/approved-plan.json", [{
            "id": "t-001", "testFiles": ["value.test.js"], "testRunner": "vitest"}])
        output, proof = self.gate()
        self.assertNotIn("TEST RUNNER MISMATCH", output)
        self.assertEqual(proof["outcome"], "failure", proof)
        self.assertIn("--reporter=default", proof["tip"]["cmd"])

    def test_live_setup_error_is_not_failure(self):
        self.prepare()
        (self.root / "value.test.js").write_text(
            "import {test, expect, beforeAll} from 'vitest';\n"
            "beforeAll(() => { throw new Error('fixture crashed before assertion'); });\n"
            "test('value', () => expect(1).toBe(2));\n")
        output, proof = self.gate()
        self.assertEqual(proof["outcome"], "error", proof)
        feedback = proof["tip"]["failureFeedback"]
        self.assertEqual(feedback["outcome"], "error", feedback)
        self.assertIn("fixture crashed before assertion", json.dumps(feedback))

    def test_clean_pass_stays_pass(self):
        self.prepare()
        (self.root / "value.js").write_text("module.exports = 2;\n")
        (self.root / "value.test.js").write_text(
            "import {test, expect} from 'vitest';\n"
            "import value from './value.js';\n"
            "test('value', () => expect(value).toBe(2));\n")
        output, proof = self.gate()
        self.assertEqual(proof["outcome"], "pass", proof)
        self.assertEqual(proof["verdict"], "pass", proof)
        self.assertNotIn("failureFeedback", proof["tip"])
        parent = proof["parent"]["failureFeedback"]
        self.assertEqual(parent["outcome"], "failure", parent)
        self.assertIn("expected 1 to be 2", parent["failures"][0]["error"])

    def test_retry_is_not_clean_pass(self):
        self.prepare(runner="playwright")
        self.config["testCommand"] = (
            'node node_modules/@playwright/test/cli.js test "$LCARS_TESTS_DIR"')
        (self.root / "playwright.config.cjs").write_text(
            "module.exports = {testMatch: 'value.test.js', retries: 1, workers: 1};\n")
        (self.root / "value.test.js").write_text(
            "const {test, expect} = require('@playwright/test');\n"
            "test('retry history', ({}, info) => expect(info.retry).toBe(1));\n")
        output, proof = self.gate()
        self.assertEqual(proof["outcome"], "error", proof)
        feedback = proof["tip"]["failureFeedback"]
        self.assertEqual(feedback["outcome"], "flaky", feedback)
        self.assertEqual(feedback["reruns"], 1)
        self.assertIn("not a clean pass", output)

    def test_timeout_is_measurement_error(self):
        self.prepare()
        (self.root / "hang.cjs").write_text("setInterval(() => {}, 1000);\n")
        self.config.update(gateTimeout=1,
                           testCommand='node hang.cjs "$LCARS_TESTS_DIR"')
        output, proof = self.gate()
        self.assertEqual(proof["outcome"], "error", proof)
        self.assertIn("could not measure", output.lower())
        self.assertIn("timeout", proof["reason"].lower())

    def test_parent_retry_is_not_clean_pass(self):
        self.prepare(runner="playwright")
        self.config["testCommand"] = (
            'node node_modules/@playwright/test/cli.js test --retries=1 '
            '--workers=1 "$LCARS_TESTS_DIR"')
        (self.root / "value.js").write_text("module.exports = 2;\n")
        (self.root / "value.test.js").write_text(
            "const {test, expect} = require('@playwright/test');\n"
            "test('parent retry', ({}, info) => "
            "expect(require('./value') === 2 || info.retry === 1).toBe(true));\n")
        output, proof = self.gate()
        self.assertEqual(proof["outcome"], "error", proof)
        self.assertEqual(proof["parent"]["failureFeedback"]["outcome"], "flaky")
        self.assertIn("PARENT", proof["reason"])
        self.assertIn("rerun", output)

    def test_vitest_retry_is_not_clean_pass(self):
        self.prepare()
        (self.root / "value.test.js").write_text(
            "import {test, expect} from 'vitest';\n"
            "test('retry history', {retry: 1}, ({task}) => "
            "expect(task.result.retryCount).toBe(1));\n")
        output, proof = self.gate()
        self.assertEqual(proof["outcome"], "error", proof)
        feedback = proof["tip"]["failureFeedback"]
        self.assertEqual(feedback["outcome"], "flaky", feedback)
        self.assertEqual(feedback["reruns"], 1)
        self.assertIn("not a clean pass", output)

    def postcommit(self, setup):
        self.config["worktreeSetupCommand"] = setup
        self.dump(".git/lcars/config.json", self.config)
        file = self.root / "value.test.js"
        (self.root / self.td / "proof-tests.sha256").write_text(
            hashlib.sha256(file.read_bytes()).hexdigest() + "  value.test.js\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "implementation with ordinary assertion red")
        return self.call("bash", "skills/lcars-run/run.sh", "post-commit-gate-test",
                         "--mission", "m-001", "--ticket", "t-001")

    def test_committed_honest_red_not_missing_implementation(self):
        self.prepare()
        output = self.postcommit(
            'root=$(dirname "$(git rev-parse --git-common-dir)"); '
            'ln -s "$root/node_modules" node_modules')
        self.assertIn("PCRC=1", output)
        self.assertIn("FAILURE", output)
        self.assertIn("expected 1 to be 2", output)
        self.assertNotIn("implementation is NOT present", output)

    def test_committed_install_error(self):
        self.prepare()
        output = self.postcommit("printf 'install failed\\n'; exit 42")
        self.assertIn("PCRC=3", output)
        self.assertIn("ERROR", output)
        self.assertIn("could not measure", output.lower())
        self.assertIn("provision", output.lower())
        self.assertNotIn("implementation is NOT present", output)

    def test_committed_structured_error(self):
        self.prepare()
        (self.root / "value.test.js").write_text(
            "import {test, beforeAll} from 'vitest';\n"
            "beforeAll(() => { throw new Error('setup crashed'); });\n"
            "test('never asserted', () => {});\n")
        output = self.postcommit(
            'root=$(dirname "$(git rev-parse --git-common-dir)"); '
            'ln -s "$root/node_modules" node_modules')
        self.assertIn("PCRC=3", output)
        self.assertIn("ERROR", output)
        self.assertIn("setup crashed", output)

    def full_suite(self, setup_error):
        self.prepare()
        if setup_error:
            (self.root / "value.test.js").write_text(
                "import {test, beforeAll} from 'vitest';\n"
                "beforeAll(() => { throw new Error('setup crashed'); });\n"
                "test('never asserted', () => {});\n")
        self.postcommit(
            'root=$(dirname "$(git rev-parse --git-common-dir)"); '
            'ln -s "$root/node_modules" node_modules')
        return self.call("bash", "skills/lcars-run/run.sh", "full-suite-gate-test",
                         "--mission", "m-001")

    def test_full_suite_error_not_attributed_to_ticket(self):
        output = self.full_suite(True)
        self.assertIn("FSRC=1", output)
        self.assertIn("FSREG=\n", output)
        self.assertIn("could not measure", output)
        self.assertIn("setup crashed", output)

    def test_full_suite_honest_red_still_failure(self):
        output = self.full_suite(False)
        self.assertIn("FSRC=1", output)
        self.assertIn("FSREG=t-001", output)
        self.assertIn("FAILURE", output)
        self.assertNotIn("could not measure", output)


def mutations():
    global SKILLS
    driver = "lcars-run/run.sh"
    reporter = "lcars-run/failure-report.py"
    collapse = (driver, "inconclusive) outcome=error", "inconclusive) outcome=failure")
    structured = (reporter, '                           else "error")',
                  '                           else "failure")')
    controls = {
        "test_structured_error_and_failure": structured,
        "test_append_hostile_readiness": (
            "lcars-init/lcars-common.sh", 'bash -n -c "$adapted_tc"', 'bash -n -c "$tc"'),
        "test_committed_honest_red_not_missing_implementation": (
            driver, "This is a failing test result, not evidence that the implementation is absent;",
            "The implementation is NOT present;"),
        "test_committed_install_error": (
            driver, "POST-COMMIT GATE — ERROR: could not measure ticket $t;",
            "POST-COMMIT GATE — FAILURE: ticket $t;"),
        "test_cross_package_is_measurement_error": collapse,
        "test_honest_red": (driver, "fail) outcome=failure", "fail) outcome=error"),
        "test_inherited_runner_warning_even_when_absorbed": (
            reporter, "WARNING: TEST RUNNER MISMATCH", "runner configuration note"),
        "test_inherited_runner_warning_without_absorber": collapse,
        "test_explicit_runner_overrides_default": (
            reporter, 'if item.get("id") == ticket and "testRunner" in item:',
            'if False and item.get("id") == ticket and "testRunner" in item:'),
        "test_live_setup_error_is_not_failure": structured,
        "test_clean_pass_stays_pass": (
            driver, "fail) outcome=failure ;; esac",
            "fail) outcome=failure ;; pass) outcome=error ;; esac"),
        "test_committed_structured_error": structured,
        "test_retry_is_not_clean_pass": (reporter, "if count:", "if False:"),
        "test_timeout_is_measurement_error": collapse,
        "test_parent_retry_is_not_clean_pass": collapse,
        "test_vitest_retry_is_not_clean_pass": (reporter, "if count:", "if False:"),
        "test_full_suite_error_not_attributed_to_ticket": (
            driver, 'if [ -n "$RETEST_ERRORS" ]; then', 'if false; then'),
        "test_full_suite_honest_red_still_failure": (
            driver, 'if [ "$rc" = 6 ] || [ "$rc" = 7 ] || [ "$rc" = 8 ]; then',
            'if [ "$rc" -ne 0 ]; then'),
        "test_runner_never_started": collapse,
        "test_zero_tests": collapse,
    }
    original = SKILLS
    with tempfile.TemporaryDirectory(prefix="mutations-", dir=SCRATCH) as directory:
        tree = Path(directory) / "skills"
        shutil.copytree(original, tree)
        SKILLS = tree
        try:
            baseline = unittest.TestResult()
            unittest.defaultTestLoader.loadTestsFromTestCase(Measure).run(baseline)
            if not baseline.wasSuccessful():
                raise RuntimeError(f"copied-tree equipment failed: {baseline.errors} {baseline.failures}")
            print(f"PASS copied-tree controls={baseline.testsRun}", flush=True)
            for name, (file, old, new) in controls.items():
                path = tree / file
                source = path.read_text()
                if source.count(old) != 1:
                    raise RuntimeError(f"{name}: mutation target count {source.count(old)}")
                path.write_text(source.replace(old, new))
                tick = time.monotonic()
                result = unittest.TestResult()
                try:
                    Measure(name).run(result)
                finally:
                    path.write_text(source)
                if result.testsRun != 1 or len(result.failures) != 1 or result.errors:
                    raise RuntimeError(f"{name}: mutation survived or equipment failed: "
                                       f"{result.errors} {result.failures}")
                print(f"CAUGHT {name} ELAPSED {time.monotonic() - tick:.2f}s", flush=True)
        finally:
            SKILLS = original
    return len(controls)


def main():
    (SCRATCH / "tmp").mkdir(parents=True, exist_ok=True)
    tools = SCRATCH / "tools"
    tools.mkdir(exist_ok=True)
    (tools / "package.json").write_text(json.dumps({
        "private": True, "dependencies": {"vitest": "3.2.4", "@playwright/test": "1.56.1"}}))
    installed = subprocess.run(
        ["npm", "install", "--no-audit", "--no-fund", "--silent"],
        cwd=tools, text=True, capture_output=True, timeout=120)
    if installed.returncode:
        raise RuntimeError(installed.stdout + installed.stderr)
    suite = (unittest.defaultTestLoader.loadTestsFromNames(
        sys.argv[1:], module=sys.modules[__name__]) if sys.argv[1:]
        else unittest.defaultTestLoader.loadTestsFromTestCase(Measure))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        return 1
    count = mutations() if not sys.argv[1:] else 0
    print(f"PASS behavior={result.testsRun} mutations={count}; live=vitest,playwright; "
          "Jest, pytest, Go and Cargo NOT exercised live", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
