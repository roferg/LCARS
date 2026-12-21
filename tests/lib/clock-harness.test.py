"""Write-point isolation and negative controls for every clock-capable suite."""
import ast
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from clock_harness import guard_clock_suite


ROOT = Path(__file__).resolve().parents[2]
HARNESS = Path(os.environ.get("LCARS_TEST_CLOCK_HARNESS",
                              ROOT / "tests/lib/clock_harness.py"))


def setUpModule():
    guard_clock_suite()


def clock_suites(root):
    files = [p for p in (root / "tests").rglob("*")
             if p.suffix in (".sh", ".py")]
    sources = {p: p.read_text() for p in files}
    capable = {p for p, text in sources.items()
               if re.search(r"lcars-eeh|lcars-ech|ech\.sh|eeh\.sh|lcars-init|heartbeat-clock",
                            text)}
    while True:
        parents = {p for p, text in sources.items()
                   if any(child.name in text for child in capable if child != p)}
        expanded = capable | parents
        if expanded == capable:
            return {p for p in capable if ".test." in p.name}
        capable = expanded


def python_guarded(path):
    tree = ast.parse(path.read_text())
    imports = [alias for node in tree.body
               if isinstance(node, ast.ImportFrom) and node.module == "clock_harness"
               for alias in node.names if alias.name == "guard_clock_suite"]
    if any(alias.asname == "setUpModule" for alias in imports):
        return True
    names = {alias.asname or alias.name for alias in imports}
    return any(isinstance(node, ast.FunctionDef) and node.name == "setUpModule"
               and any(isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
                       and child.func.id in names for child in ast.walk(node))
               for node in tree.body)


def unguarded_suites(root):
    missing = []
    for path in sorted(clock_suites(root)):
        text = path.read_text()
        if path.suffix == ".sh":
            guarded = bool(re.search(
                r'^(?:source|\.)[ \t]+[^\n]+/lib/(?:temp|clock-sandbox)\.sh"',
                text, re.MULTILINE))
            if not guarded:
                targets = re.findall(r'lib/([\w.-]+\.test\.py)', text)
                guarded = bool(targets) and all(
                    python_guarded(root / "tests/lib" / name) for name in targets)
        else:
            guarded = python_guarded(path)
        if not guarded:
            missing.append(str(path.relative_to(root)))
    return missing


class ClockHarness(unittest.TestCase):
    def test_all_clock_capable_suites_use_shared_isolation(self):
        missing = unguarded_suites(ROOT)
        self.assertEqual(missing, [], "clock-capable suites lack shared isolation")

    def test_audit_catches_new_indirect_installers_and_inert_guard_imports(self):
        with tempfile.TemporaryDirectory(prefix="clock-inventory-") as directory:
            root = Path(directory)
            tests = root / "tests"
            tests.mkdir()
            (tests / "driver.sh").write_text("lcars-ech init --spec spec.md\n")
            suite = tests / "forgotten.test.sh"
            suite.write_text('source "$(dirname "$0")/driver.sh"\n')
            self.assertEqual(unguarded_suites(root), ["tests/forgotten.test.sh"])
            suite.write_text(
                'source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh"\n'
                'source "$(dirname "$0")/driver.sh"\n')
            self.assertEqual(unguarded_suites(root), [])
            python = tests / "forgotten.test.py"
            python.write_text(
                "from clock_harness import guard_clock_suite\n"
                "# lcars-ech init --spec spec.md\n")
            self.assertEqual(unguarded_suites(root), ["tests/forgotten.test.py"])
            python.write_text(python.read_text().replace(
                "import guard_clock_suite", "import guard_clock_suite as setUpModule"))
            self.assertEqual(unguarded_suites(root), [])

    def test_shared_shell_bootstrap_sandboxes_forgotten_clock_variables(self):
        with tempfile.TemporaryDirectory(prefix="clock-bootstrap-") as directory:
            script = Path(directory) / "forgotten.test.sh"
            script.write_text(
                f'source "{ROOT}/tests/lib/temp.sh" || exit 1\n'
                'test -n "$LCARS_LAUNCHAGENTS_DIR" || exit 21\n'
                'test -x "$LCARS_CRONTAB_BIN" || exit 22\n'
                'test -x "$LCARS_LAUNCHCTL_BIN" || exit 23\n'
                'test "${LCARS_ALLOW_REAL_CLOCK_INSTALL:-}" != 1 || exit 24\n'
                'test -n "$LCARS_INSTALL_PREFIX" || exit 25\n'
                'test "$LCARS_CLOCK_SUITE_ACTIVE" = 1 || exit 26\n'
                'printf "SANDBOX READY\\n"\n')
            env = dict(os.environ, LCARS_ALLOW_REAL_CLOCK_INSTALL="1",
                       LCARS_INSTALL_PREFIX="")
            for name in ("LCARS_LAUNCHAGENTS_DIR", "LCARS_CRONTAB_BIN",
                         "LCARS_LAUNCHCTL_BIN", "LCARS_CLOCK_SUITE_ACTIVE"):
                env.pop(name, None)
            result = subprocess.run(["bash", str(script)], env=env, text=True,
                                    capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("SANDBOX READY", result.stdout)
            self.assertIn("CLOCKS UNCHANGED:", result.stdout)

    def test_guard_reports_stray_agent(self):
        with tempfile.TemporaryDirectory(prefix="clock-control-") as directory:
            home = Path(directory)
            agents = home / "Library/LaunchAgents"
            agents.mkdir(parents=True)
            cron = home / "crontab"
            cron.write_text("#!/bin/sh\nexit 0\n")
            cron.chmod(0o755)
            env = dict(os.environ, LCARS_CLOCK_GUARD_HOME=str(home),
                       LCARS_CLOCK_GUARD_CRONTAB_BIN=str(cron))
            code = ("from pathlib import Path; import os; "
                    "p = Path(os.environ['LCARS_CLOCK_GUARD_HOME']) / "
                    "'Library/LaunchAgents/com.lcars.stray.plist'; "
                    "p.write_text('planted clock')")
            result = subprocess.run(
                ["python3", str(HARNESS), "python3", "-c", code], env=env,
                capture_output=True, text=True, timeout=20)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("REAL CLOCKS CHANGED", result.stdout + result.stderr)
            self.assertIn("LaunchAgents appeared: com.lcars.stray.plist",
                          result.stdout + result.stderr)
            self.assertEqual((agents / "com.lcars.stray.plist").read_text(),
                             "planted clock")
            print("STRAY AGENT CONTROL: planted file reached snapshot; "
                  "guard reported LaunchAgents appeared: com.lcars.stray.plist",
                  flush=True)

    def test_guard_reports_stray_crontab(self):
        with tempfile.TemporaryDirectory(prefix="cron-control-") as directory:
            home = Path(directory)
            table = home / "table"
            table.write_text("# captain\n")
            cron = home / "crontab"
            cron.write_text('#!/bin/sh\ncat "$(dirname "$0")/table"\n')
            cron.chmod(0o755)
            env = dict(os.environ, HOME=str(home), LCARS_CLOCK_GUARD_HOME=str(home),
                       LCARS_CLOCK_GUARD_CRONTAB_BIN=str(cron))
            code = ("from pathlib import Path; import os; "
                    "(Path(os.environ['HOME']) / 'table').write_text("
                    "'# captain\\n* * * * * planted-clock\\n')")
            result = subprocess.run(
                ["python3", str(HARNESS), "python3", "-c", code], env=env,
                capture_output=True, text=True, timeout=20)
            output = result.stdout + result.stderr
            self.assertNotEqual(result.returncode, 0, output)
            self.assertIn("real crontab -l changed", output)
            self.assertIn("crontab appeared: b'* * * * * planted-clock'", output)
            self.assertIn("planted-clock", table.read_text())
            print("STRAY CRONTAB CONTROL: planted row reached snapshot; "
                  "guard reported changed crontab bytes", flush=True)

    def test_stray_agent_control_fails_when_guard_is_removed(self):
        with tempfile.TemporaryDirectory(prefix="clock-mutant-") as directory:
            mutant = Path(directory) / "clock_harness.py"
            source = HARNESS.read_text()
            needle = "    guard_real_clocks()\n    try:\n"
            self.assertEqual(source.count(needle), 1)
            mutant.write_text(source.replace(needle, "    try:\n"))
            env = dict(os.environ, LCARS_TEST_CLOCK_HARNESS=str(mutant),
                       PYTHONPATH=str(ROOT / "tests/lib"))
            for name in ("test_guard_reports_stray_agent", "test_guard_reports_stray_crontab"):
                with self.subTest(control=name):
                    result = subprocess.run(
                        ["python3", str(Path(__file__).resolve()), "ClockHarness." + name],
                        env=env, capture_output=True, text=True, timeout=30)
                    output = result.stdout + result.stderr
                    self.assertEqual(result.returncode, 1, output)
                    self.assertIn("AssertionError: 0 == 0", output)
                    self.assertIn("FAILED (failures=1)", output)
                    print("CLOCK GUARD MUTATION: removing the snapshot guard makes "
                          + name + " FAIL (child incorrectly exits 0)\n"
                          + "\n".join("MUTANT | " + line for line in output.splitlines()),
                          flush=True)

    def test_wrapper_preserves_suite_stdin_and_failure_status(self):
        result = subprocess.run(
            ["python3", str(HARNESS), "bash", "-c",
             'read -r value; [ "$value" = captain ] || exit 23; exit 7'],
            input="captain\n", capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        self.assertIn("CLOCKS UNCHANGED:", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
