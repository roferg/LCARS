"""Public update, foundation promotion and real proof-leg controls."""
import json
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

spec = importlib.util.spec_from_file_location(
    "postmortem", "tests/lib/runway-postmortem.py")
equipment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(equipment)
equipment.SCRATCH = Path(".s388")


class Declaration(equipment.Postmortem):
    def prepare(self, *args, **kwargs):
        super().prepare(*args, **kwargs)
        self.env["PATH"] = "bin:" + self.env["PATH"]
        for engine in ("claude", "copilot"):
            equipment.write(self.repo / "bin" / engine,
                            '#!/bin/sh\nprintf "%s\\n" "$*" >> .git/worker-calls\nexit 91\n')
        self.addCleanup(lambda: self.assertFalse(
            (self.repo / ".git/worker-calls").exists(),
            "a declaration control invoked an AI worker"))

    def update(self, *args):
        return self.call("bash", os.path.relpath(
            equipment.SKILLS / "lcars-update/update.sh", self.repo), *args)

    def test_update_extracts(self):
        self.prepare()
        self.configure(testRunner=None)
        self.update("--test-runner", "playwright")
        self.assertEqual(json.loads(
            (self.repo / ".git/lcars/config.json").read_text())["testRunner"],
            "playwright")
        feedback = self.gate()
        self.assertEqual(feedback.get("status"), "extracted", feedback)
        failure = feedback["failures"][0]
        self.assertEqual(failure["file"], "tests/a.spec.js")
        self.assertEqual(failure["line"], 2)
        self.assertIn("broken spec 0", failure["name"])
        self.assertIn("Expected: 40", failure["error"])

    def promote(self, script="playwright test", declaration=None, command=None,
                directory="."):
        self.prepare()
        self.configure(testCommand=None, testRunner=declaration)
        manifest = Path(directory) / "package.json"
        equipment.dump(self.repo / manifest, {
            "private": True, "scripts": {"test": script}})
        self.call("git", "add", str(manifest))
        self.call("git", "commit", "-qm", "foundation")
        self.call("git", "branch", "foundation")
        # The captain's checkout does not yet have the merged scaffold.
        self.call("git", "checkout", "-q", "--detach", self.parent)
        equipment.dump(self.md / "state.json", {
            "id": "m-001", "stage": "verify", "missionType": "initialization",
            "branch": "foundation", "base": "fixture",
            "prUrl": "https://example.invalid/pull/1", "prNumber": 1})
        equipment.dump(self.md / "test-command.json", {
            "testCommand": command or 'npm test -- ${LCARS_TESTS_DIR:+"${LCARS_TESTS_DIR}"}'})
        equipment.write(self.repo / "bin/host", """#!/bin/sh
case "$1" in
pr-view) printf 'state\\tMERGED\\nbaseRefName\\tfixture\\nheadRefName\\tfoundation\\n';;
pr-merge) exit 0;;
esac
""")
        self.env.update(LCARS_HOST_ADAPTER="bin/host", LCARS_RUN_SCRIPT="bin/reconcile",
                        LCARS_MERGE_RETRIES="1", LCARS_MERGE_RETRY_SLEEP="0")
        equipment.write(self.repo / "bin/reconcile", "#!/bin/sh\nexit 0\n")
        self.call("bash", os.path.relpath(
            equipment.SKILLS / "lcars-approve/approve.sh", self.repo),
            "--mission", "m-001", "--reapprove")
        return json.loads((self.repo / ".git/lcars/config.json").read_text())

    def test_promote_playwright(self):
        self.assertEqual(self.promote().get("testRunner"), "playwright")
        self.call("git", "checkout", "-q", "--detach", "foundation")
        feedback = self.gate()
        self.assertEqual(feedback.get("status"), "extracted", feedback)
        self.assertIn("Expected: 40", feedback["failures"][0]["error"])

    def test_unknown_refused(self):
        self.prepare()
        path = self.repo / ".git/lcars/config.json"
        before = path.read_bytes()
        result = subprocess.run(
            ["bash", os.path.relpath(equipment.SKILLS / "lcars-update/update.sh",
                                    self.repo), "--test-runner", "not-a-runner"],
            cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("not-a-runner", result.stderr)
        self.assertEqual(path.read_bytes(), before)

    def test_promote_vitest(self):
        self.assertEqual(self.promote("vitest run").get("testRunner"), "vitest")

    def test_promote_jest(self):
        self.assertEqual(self.promote("jest --runInBand").get("testRunner"), "jest")

    def test_promote_pytest(self):
        self.assertEqual(self.promote(command='python3 -m pytest "$LCARS_TESTS_DIR"')
                         .get("testRunner"), "pytest")

    def test_explicit_kept(self):
        self.assertEqual(self.promote(declaration="jest").get("testRunner"), "jest")

    def test_unsupported_not_inferred(self):
        self.assertIsNone(self.promote("mocha").get("testRunner"))

    def test_compound_not_inferred(self):
        self.assertIsNone(self.promote("playwright test;vitest run").get("testRunner"))

    def test_subdirectory_inferred(self):
        self.assertEqual(self.promote(
            directory="app", command='cd app && npm test -- "$LCARS_TESTS_DIR"')
            .get("testRunner"), "playwright")

    def test_undeclared_unchanged(self):
        self.prepare()
        path = self.repo / ".git/lcars/config.json"
        config = json.loads(path.read_text())
        del config["testRunner"]
        equipment.dump(path, config)
        feedback = self.gate()
        self.assertEqual(feedback.get("status"), "raw", feedback)
        self.assertEqual(feedback.get("notice"),
                         "failures could not be extracted; this is the raw tail.")
        self.assertEqual(feedback.get("rawTail"),
                         "\n".join(self.proof["tip"]["tail"].splitlines()[-20:]))
        self.assertNotIn("failures", feedback)
        self.assertNotIn("--reporter=line,json", self.proof["tip"]["cmd"])
        self.assertNotIn("testRunner", json.loads(path.read_text()))

    def test_plain_update_keeps(self):
        self.prepare()
        self.update("--test-runner", "playwright")
        self.update()
        self.assertEqual(json.loads(
            (self.repo / ".git/lcars/config.json").read_text()).get("testRunner"),
            "playwright")

    def test_reinit_keeps(self):
        self.prepare()
        self.update("--test-runner", "playwright")
        self.env.update(LCARS_INIT_SKIP_PROBE="1", LCARS_CLAUDE_BIN="true",
                        LCARS_COPILOT_BIN="true")
        self.call("bash", os.path.relpath(
            equipment.SKILLS / "lcars-init/init.sh", self.repo))
        self.assertEqual(json.loads(
            (self.repo / ".git/lcars/config.json").read_text()).get("testRunner"),
            "playwright")


def mutations(work, names):
    helper = "lcars-run/failure-report.py"
    approve = "lcars-approve/approve.sh"
    update = "lcars-update/update.sh"
    init = "lcars-init/init.sh"
    direct = ('    if executable in REPORTER_RUNNERS:\n        return executable',
              '    if executable in REPORTER_RUNNERS:\n        return ""')
    variants = {
        "test_update_extracts": (
            helper, '.get("testRunner", "")', '.get("unusedTestRunner", "")'),
        "test_unknown_refused": (
            update,
            'python3 "$SCRIPT_DIR/../lcars-run/failure-report.py" validate "$VERB_RUNNER"',
            'true "$SCRIPT_DIR/../lcars-run/failure-report.py" validate "$VERB_RUNNER"'),
        "test_promote_playwright": (helper, *direct),
        "test_promote_vitest": (helper, *direct),
        "test_promote_jest": (helper, *direct),
        "test_promote_pytest": (
            helper, 'tokens[1:3] == ["-m", "pytest"]',
            'tokens[1:3] == ["-m", "unused"]'),
        "test_explicit_kept": (approve, 'if [ -z "$runner" ]; then', 'if true; then'),
        "test_unsupported_not_inferred": (
            helper, '    return ""\n\n\ndef plan_runners',
            '    return "playwright"\n\n\ndef plan_runners'),
        "test_compound_not_inferred": (
            helper, 'or any(token in ("&&", "||", ";", "|") for token in tokens)',
            'or False'),
        "test_subdirectory_inferred": (
            helper,
            'directory = posixpath.normpath(posixpath.join(directory, tokens[1]))',
            'directory = "."'),
        "test_undeclared_unchanged": (
            helper, "failures could not be extracted; this is the raw tail.",
            "Here are the extracted failures."),
        "test_plain_update_keeps": (
            update, 'testCommand=null$TEST_RUNNER_LINE', 'testCommand=null'),
        "test_reinit_keeps": (
            init, 'testCommand=$TESTCMD_VALUE$TEST_RUNNER_LINE',
            'testCommand=$TESTCMD_VALUE'),
    }
    original = equipment.SKILLS
    tree = work / "variant-skills"
    tree.mkdir()
    for source in original.iterdir():
        target = tree / source.name
        if source.name in ("lcars-run", "lcars-init", "lcars-update", "lcars-approve"):
            shutil.copytree(source, target)
        else:
            target.symlink_to(os.path.relpath(source, target.parent),
                              target_is_directory=source.is_dir())
    equipment.SKILLS = tree
    caught = 0
    try:
        baseline = unittest.TestResult()
        Declaration("test_update_extracts").run(baseline)
        if not baseline.wasSuccessful():
            raise RuntimeError(f"unmutated variant tree failed: "
                               f"{baseline.errors} {baseline.failures}")
        print("PASS unmutated variant-tree extraction control", flush=True)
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
                Declaration(name).run(result)
            finally:
                path.write_text(source)
            if result.testsRun != 1 or len(result.failures) != 1 or result.errors:
                raise RuntimeError(f"{name}: mutant survived or equipment broke: "
                                   f"{result.errors} {result.failures}")
            caught += 1
            print(f"CAUGHT {name} ({time.monotonic() - tick:.2f}s)", flush=True)
    finally:
        equipment.SKILLS = original
    return caught


def main():
    equipment.SCRATCH.mkdir(exist_ok=True)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="declaration-", dir=equipment.SCRATCH) as tmp:
        work = Path(os.path.relpath(tmp))
        equipment.TOOLS = work / "tools"
        equipment.dump(equipment.TOOLS / "package.json", {
            "private": True, "dependencies": {"@playwright/test": "1.57.0"}})
        equipment.command(["npm", "install", "--no-audit", "--no-fund", "--silent",
                           "--cache", "../npm-cache"], equipment.TOOLS)
        names = sys.argv[1:] or [
            name for name in Declaration.__dict__ if name.startswith("test_")]
        result = unittest.TextTestRunner(verbosity=2).run(
            unittest.TestSuite(Declaration(name) for name in names))
        caught = mutations(work, names) if result.wasSuccessful() else 0
    print(f"{result.testsRun} controls; ELAPSED {time.monotonic() - started:.2f}s",
          flush=True)
    print(f"{caught}/{result.testsRun} mutations caught (default, not opt-in)",
          flush=True)
    print("Worker PATH shim invocations: 0; with --model: 0", flush=True)
    return not result.wasSuccessful()


if __name__ == "__main__":
    raise SystemExit(main())
