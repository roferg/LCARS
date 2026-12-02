"""Real runner failures, observed in the next Implement worker's prompt."""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


SCRATCH = Path(os.environ.get("LCARS_POSTMORTEM_SCRATCH", ".s386"))
SKILLS = Path(os.environ.get("LCARS_POSTMORTEM_SKILLS", "skills"))
TOOLS = Path(os.environ.get("LCARS_POSTMORTEM_TOOLS", ".s386/tools"))


def command(args, cwd=Path("."), env=None):
    result = subprocess.run(args, cwd=cwd, env=env, text=True,
                            capture_output=True, timeout=300)
    if result.returncode:
        raise RuntimeError(f"{args}: exit {result.returncode}\n"
                           + result.stdout + result.stderr)
    return result.stdout + result.stderr


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def dump(path, value):
    write(path, json.dumps(value, indent=2) + "\n")


class Postmortem(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="case-", dir=SCRATCH)
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(os.path.relpath(self.tmp.name))
        self.run = os.path.relpath(SKILLS / "lcars-run/run.sh", self.repo)
        self.env = dict(os.environ, CI="1", NO_COLOR="1",
                        LCARS_GH_BIN="true", LCARS_GIT_BIN="git",
                        LCARS_WORKER_BIN="bin/claude", LCARS_WORKER_CLI="claude",
                        LCARS_WORKER_TRIES="2", LCARS_USAGE_CAPTURE="0",
                        LCARS_WORKER_HANG_SECS="0", LCARS_OWNER_ENFORCE="0",
                        LCARS_NOTIFY="true", PYTHONDONTWRITEBYTECODE="1")
        for key in ("LCARS_TEST_CMD", "LCARS_TESTS_DIR"):
            self.env.pop(key, None)
        for library, path in (
            ("STATE", "lcars-init/lcars-state.sh"),
            ("COMMON", "lcars-init/lcars-common.sh"),
            ("RENDER", "lcars-status/render.sh"),
        ):
            self.env[f"LCARS_{library}_LIB"] = os.path.relpath(SKILLS / path, self.repo)
        self.env["TMPDIR"] = ".git/tmp"
        (self.repo / ".git/tmp").mkdir(parents=True)
        self.call("git", "init", "-q", "-b", "fixture")
        self.call("git", "config", "user.name", "S386")
        self.call("git", "config", "user.email", "s386@example.invalid")
        self.call("git", "config", "commit.gpgsign", "false")
        self.call("git", "config", "core.hooksPath", ".git/hooks")
        self.md = self.repo / ".git/lcars/missions/m-001"

    def call(self, *args):
        return command(list(args), self.repo, self.env)

    def prepare(self, count=1):
        write(self.repo / ".gitignore", "node_modules\nbin\n")
        dump(self.repo / "package.json", {"private": True})
        write(self.repo / "value.js", "module.exports = 1;\n")
        write(self.repo / "playwright.config.js",
              "module.exports = {testDir: './tests', workers: 1};\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "parent")
        self.parent = self.call("git", "rev-parse", "HEAD").strip()
        (self.repo / "node_modules").symlink_to(
            os.path.relpath(TOOLS / "node_modules", self.repo), target_is_directory=True)
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "playwright",
            "testCommand": 'node node_modules/@playwright/test/cli.js test '
                           '--reporter=line "$LCARS_TESTS_DIR"',
            "gateTimeout": 90,
            "worktreeSetupCommand": 'ln -s "$(git rev-parse --git-common-dir)/../node_modules" node_modules',
        })
        dump(self.md / "state.json", {
            "id": "m-001", "stage": "implement", "type": "feature", "branch": "fixture",
        })
        dump(self.md / "approved-plan.json", [{
            "id": "t-001", "title": "Value", "description": "Value is two",
            "acceptanceCriteria": ["Value is two"], "dependencies": [],
        }])
        dump(self.md / "waves.json", [{"wave": 1, "tickets": [
            {"id": "t-001", "issue": None}]}])
        test = "const {test, expect} = require('@playwright/test');\n"
        for index in range(count):
            test += (f"test('broken spec {index}', () => {{\n"
                     f"  expect(require('../value')).toBe({40 + index});\n"
                     "});\n")
        write(self.repo / ".git/payload/tests/a.spec.js", test)
        self.result = {
            "ticketId": "t-001", "passed": True, "attempts": 1, "summary": "Value",
            "newTests": ["tests/a.spec.js"], "testEdits": [], "flipFlop": "expected",
        }
        dump(self.repo / ".git/result.json", self.result)
        write(self.repo / "bin/claude", """#!/usr/bin/env bash
prompt=""
while [ "$#" -gt 0 ]; do
  case "$1" in -p) prompt="$2"; shift 2 ;; *) shift ;; esac
done
printf '%s\\n' "$prompt" >> .git/prompts
mkdir -p tests
cp .git/payload/tests/* tests/
printf 'module.exports = 2;\\n' > value.js
cp .git/result.json "$LCARS_WORK_OUT/result.json"
echo 'Work supplied'
""")
        (self.repo / "bin/claude").chmod(0o755)
        write(self.repo / "bin/copilot", "#!/bin/sh\nexit 91\n")
        (self.repo / "bin/copilot").chmod(0o755)

    def drive(self):
        output = self.call("bash", self.run, "implement-ticket",
                           "--mission", "m-001", "--ticket", "t-001")
        prompts = self.repo / ".git/prompts"
        self.assertTrue(prompts.exists(), output)
        prompt = prompts.read_text()
        self.assertIn("## GATE FEEDBACK", prompt, output)
        proof_path = self.md / "tickets/t-001/flip-flop.json"
        self.assertTrue(proof_path.exists(), output)
        self.proof = json.loads(proof_path.read_text())
        return prompt

    def gate(self):
        shutil.copytree(self.repo / ".git/payload/tests", self.repo / "tests")
        write(self.repo / "value.js", "module.exports = 2;\n")
        dump(self.md / "tickets/t-001/result.json", self.result)
        self.call("bash", self.run, "flip-flop-gate-test", "--mission", "m-001",
                  "--ticket", "t-001", "--sha", self.parent)
        self.proof = json.loads(
            (self.md / "tickets/t-001/flip-flop.json").read_text())
        return self.proof["tip"].get("failureFeedback", {})

    def configure(self, **changes):
        path = self.repo / ".git/lcars/config.json"
        config = json.loads(path.read_text())
        config.update(changes)
        dump(path, config)

    def test_playwright_failure(self):
        self.prepare()
        prompt = self.drive()
        self.assertEqual(self.proof["verdict"], "fail", self.proof)
        feedback = self.proof["tip"].get("failureFeedback", {})
        self.assertEqual(feedback.get("status"), "extracted", feedback)
        failure = feedback["failures"][0]
        self.assertIn("broken spec 0", failure["name"])
        self.assertEqual(failure["file"], "tests/a.spec.js")
        self.assertEqual(failure["line"], 2)
        self.assertIn("Expected: 40", failure["error"])
        self.assertIn("broken spec 0", prompt)
        self.assertIn("Expected: 40", prompt)

    def test_many_failures(self):
        self.prepare(count=7)
        prompt = self.drive()
        feedback = self.proof["tip"].get("failureFeedback", {})
        self.assertEqual(feedback.get("status"), "extracted", feedback)
        self.assertEqual(len(feedback["failures"]), 7)
        for index, failure in enumerate(feedback["failures"]):
            self.assertIn(f"broken spec {index}", failure["name"])
            self.assertIn(f"Expected: {40 + index}", failure["error"])
            self.assertIn(f"Expected: {40 + index}", prompt)
        self.assertNotIn("Expected: 40", self.proof["tip"]["tail"])

    def test_unknown_runner(self):
        self.prepare()
        write(self.repo / "dispatch.sh", """#!/usr/bin/env bash
actual="$(node -p "require('./value')")"
if [ "$actual" -eq 40 ]; then exit 0; fi
printf 'AssertionError: shell value expected 40, got %s\\n' "$actual"
exit 1
""")
        self.configure(testRunner="custom", testCommand="bash dispatch.sh")
        prompt = self.drive()
        feedback = self.proof["tip"].get("failureFeedback", {})
        self.assertEqual(feedback.get("status"), "raw", feedback)
        self.assertEqual(feedback.get("notice"),
                         "failures could not be extracted; this is the raw tail.")
        self.assertIn("failures could not be extracted; this is the raw tail.", prompt)
        self.assertTrue(feedback.get("rawTail"), feedback)
        self.assertNotIn("failures", feedback)

    def test_undeclared_runner(self):
        self.prepare()
        self.configure(testRunner="")
        feedback = self.gate()
        self.assertEqual(feedback.get("status"), "raw", feedback)
        self.assertEqual(feedback.get("notice"),
                         "failures could not be extracted; this is the raw tail.")
        self.assertNotIn("failures", feedback)
        self.assertNotIn("--reporter=line,json", self.proof["tip"]["cmd"])

    def test_passing_run(self):
        self.prepare()
        path = self.repo / ".git/payload/tests/a.spec.js"
        path.write_text(path.read_text().replace("toBe(40)", "toBe(2)"))
        feedback = self.gate()
        self.assertEqual(self.proof["verdict"], "pass", self.proof)
        self.assertNotIn("failureFeedback", self.proof["tip"])
        self.assertEqual(feedback, {})

    def test_dead_runner(self):
        self.prepare()
        self.configure(testCommand='./missing-runner "$LCARS_TESTS_DIR"')
        feedback = self.gate()
        self.assertEqual(self.proof["verdict"], "inconclusive", self.proof)
        self.assertIn("no evidence of executed test methods", self.proof["reason"])
        self.assertEqual(feedback.get("status"), "raw", feedback)
        self.assertIn("missing-runner", feedback.get("rawTail", ""))
        self.assertNotIn("failures", feedback)

    def test_ticket_declaration(self):
        self.prepare()
        self.configure(testRunner="custom")
        path = self.md / "approved-plan.json"
        plan = json.loads(path.read_text())
        plan[0]["testRunner"] = "playwright"
        dump(path, plan)
        feedback = self.gate()
        self.assertEqual(feedback.get("status"), "extracted", feedback)
        self.assertEqual(feedback.get("runner"), "playwright")

    def test_missing_report(self):
        self.prepare()
        write(self.repo / "dispatch.sh",
              '#!/bin/sh\nnode node_modules/@playwright/test/cli.js test '
              '--reporter=line "$LCARS_TESTS_DIR"\n')
        self.configure(testCommand="bash dispatch.sh")
        feedback = self.gate()
        self.assertEqual(feedback.get("status"), "raw", feedback)
        self.assertIn("unavailable or invalid", feedback.get("reason", ""))
        self.assertEqual(feedback.get("notice"),
                         "failures could not be extracted; this is the raw tail.")
        self.assertNotIn("failures", feedback)

    def test_invalid_report(self):
        self.prepare()
        write(self.repo / "dispatch.sh",
              '#!/bin/sh\nprintf "{invalid" > "$PLAYWRIGHT_JSON_OUTPUT_NAME"\n'
              'node node_modules/@playwright/test/cli.js test '
              '--reporter=line "$LCARS_TESTS_DIR"\n')
        self.configure(testCommand="bash dispatch.sh")
        feedback = self.gate()
        self.assertEqual(feedback.get("status"), "raw", feedback)
        self.assertIn("unavailable or invalid", feedback.get("reason", ""))
        self.assertEqual(feedback.get("notice"),
                         "failures could not be extracted; this is the raw tail.")
        self.assertNotIn("failures", feedback)

    def test_refused_leg(self):
        self.prepare()
        self.configure(testCommand="")
        feedback = self.gate()
        self.assertEqual(self.proof["verdict"], "inconclusive", self.proof)
        self.assertEqual(feedback.get("status"), "raw", feedback)
        self.assertEqual(feedback.get("notice"),
                         "failures could not be extracted; this is the raw tail.")
        self.assertIn("no testCommand configured", feedback.get("rawTail", ""))

    def check_js_runner(self, runner, script, imports):
        self.prepare()
        self.configure(testRunner=runner, testCommand=script + ' "$LCARS_TESTS_DIR"')
        path = self.repo / ".git/payload/tests/a.spec.js"
        path.write_text(path.read_text().replace(
            "const {test, expect} = require('@playwright/test');", imports))
        feedback = self.gate()
        self.assertEqual(self.proof["verdict"], "fail", self.proof)
        self.assertEqual(feedback.get("status"), "extracted", feedback)
        record = feedback["failures"][0]
        self.assertIn("broken spec 0", record["name"])
        self.assertEqual(record["file"], "tests/a.spec.js")
        self.assertIsInstance(record["line"], int)
        self.assertTrue(record["error"])

    def test_vitest(self):
        self.check_js_runner(
            "vitest", "node node_modules/vitest/vitest.mjs run --maxWorkers=1 "
            "--no-file-parallelism",
            "import {test, expect} from 'vitest';")

    def test_jest(self):
        self.check_js_runner(
            "jest", "node node_modules/jest/bin/jest.js --runInBand", "")

    def test_pytest(self):
        self.prepare()
        self.configure(stack="py", testRunner="pytest",
                       testCommand=shlex.quote(os.path.relpath(
                           TOOLS / "venv/bin/python", self.repo))
                       + ' -m pytest "$LCARS_TESTS_DIR"')
        (self.repo / ".git/payload/tests/a.spec.js").unlink()
        write(self.repo / ".git/payload/tests/test_value.py",
              "def test_broken_spec():\n    assert 2 == 40\n")
        self.result["newTests"] = ["tests/test_value.py"]
        feedback = self.gate()
        self.assertEqual(feedback.get("status"), "extracted", feedback)
        record = feedback["failures"][0]
        self.assertIn("test_broken_spec", record["name"])
        self.assertEqual(record["file"], "tests/test_value.py")
        self.assertEqual(record["line"], 1)
        self.assertIn("assert 2 == 40", record["error"])


def mutations(work, names):
    global SKILLS
    helper = "lcars-run/failure-report.py"
    driver = "lcars-run/run.sh"
    notice = "failures could not be extracted; this is the raw tail."
    missing_report = (
        '            reason = f"structured report unavailable or invalid: {error}"',
        '            return {"status": "extracted", "runner": runner, "failures": []}',
    )
    variants = {
        "test_playwright_failure": (helper, '"name": name,', '"name": "unrelated",'),
        "test_many_failures": (helper, '"failures": records}', '"failures": records[:1]}'),
        "test_unknown_runner": (helper, notice, "Here are the extracted failures."),
        "test_undeclared_runner": (helper, notice, "Here are the extracted failures."),
        "test_passing_run": (
            driver, '  FF_TIP_FAILURE_FEEDBACK="$PROOF_LEG_FAILURE_FEEDBACK"',
            """  FF_TIP_FAILURE_FEEDBACK='{"status":"extracted","failures":[]}'"""),
        "test_dead_runner": (helper, *missing_report),
        "test_missing_report": (helper, *missing_report),
        "test_invalid_report": (helper, *missing_report),
        "test_refused_leg": (
            driver, 'if [ "$FF_TIP_RC" -ne 0 ] && [ -z "$FF_TIP_FAILURE_FEEDBACK" ]; then',
            'if false; then'),
        "test_ticket_declaration": (
            helper, 'if item.get("id") == ticket and "testRunner" in item:',
            'if False and item.get("id") == ticket and "testRunner" in item:'),
        "test_vitest": (helper, "--includeTaskLocation ", ""),
        "test_jest": (helper, "--testLocationInResults ", ""),
        "test_pytest": (helper, "junit_family=xunit1", "junit_family=xunit2"),
    }
    original = SKILLS
    tree = work / "variant-skills"
    tree.mkdir()
    for source in original.iterdir():
        target = tree / source.name
        if source.name == "lcars-run":
            shutil.copytree(source, target)
        else:
            target.symlink_to(os.path.relpath(source, target.parent),
                              target_is_directory=source.is_dir())
    SKILLS = tree
    caught = 0
    try:
        # A working copied tree separates equipment failures from mutation kills.
        baseline = unittest.TestResult()
        Postmortem("test_ticket_declaration").run(baseline)
        if not baseline.wasSuccessful():
            raise RuntimeError(f"unmutated variant tree failed: "
                               f"{baseline.errors} {baseline.failures}")
        print("PASS unmutated variant-tree command control", flush=True)
        for name in names:
            file, old, new = variants[name]
            path = tree / file
            source = path.read_text()
            if source.count(old) != 1:
                raise RuntimeError(f"{name}: mutation target count {source.count(old)}")
            path.write_text(source.replace(old, new))
            tick = time.monotonic()
            result = unittest.TestResult()
            try:
                Postmortem(name).run(result)
            finally:
                path.write_text(source)
            if result.testsRun != 1 or len(result.failures) != 1 or result.errors:
                raise RuntimeError(f"{name}: mutant survived or equipment broke: "
                                   f"{result.errors} {result.failures}")
            caught += 1
            print(f"CAUGHT {name} ({time.monotonic() - tick:.2f}s)", flush=True)
    finally:
        SKILLS = original
    return caught


def main():
    SCRATCH.mkdir(exist_ok=True)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="tools-", dir=SCRATCH) as tmp:
        global TOOLS
        TOOLS = Path(os.path.relpath(tmp))
        dump(TOOLS / "package.json", {"private": True, "dependencies": {
            "@playwright/test": "1.57.0", "vitest": "3.2.4", "jest": "30.2.0",
        }})
        command(["npm", "install", "--no-audit", "--no-fund", "--silent"], TOOLS)
        command(["python3", "-m", "venv", str(TOOLS / "venv")])
        command([str(TOOLS / "venv/bin/pip"), "install", "--quiet", "pytest==9.0.1"])
        names = sys.argv[1:]
        suite = (unittest.defaultTestLoader.loadTestsFromNames(
            ["Postmortem." + name for name in names], sys.modules[__name__])
            if names else unittest.defaultTestLoader.loadTestsFromTestCase(Postmortem))
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        caught = 0
        if result.wasSuccessful():
            caught = mutations(TOOLS, names or
                               unittest.defaultTestLoader.getTestCaseNames(Postmortem))
    print(f"{result.testsRun} controls; ELAPSED {time.monotonic() - started:.2f}s",
          flush=True)
    print(f"{caught}/{result.testsRun} mutations caught (default, not opt-in)", flush=True)
    return not result.wasSuccessful()


if __name__ == "__main__":
    raise SystemExit(main())
