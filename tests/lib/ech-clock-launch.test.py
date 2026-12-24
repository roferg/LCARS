"""S424: the heartbeat and delegate CLI seams, with isolated clocks and engines."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import shlex
import signal
import shutil
import subprocess
import tempfile
import unittest

from clock_safety import agent_snapshot, assert_clocks_unchanged
from clock_harness import guard_clock_suite


ROOT = Path(__file__).resolve().parents[2]
ECH = Path(os.environ.get("LCARS_ECH_SCRIPT", ROOT / "skills/lcars-eeh/ech.sh"))
ENGINE_CALLS = []


def setUpModule():
    guard_clock_suite()


class ClockLaunch(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        print(f"PATH SHIM: invocations={len(ENGINE_CALLS)} "
              f"with --model={sum('--model' in row['argv'] for row in ENGINE_CALLS)}",
              flush=True)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lcars-s424-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "repo"
        subprocess.run(["git", "init", "-qb", "main", str(self.repo)], check=True)
        self.data = self.repo / ".git/lcars"
        self.data.mkdir()
        self.ap = self.data / "autopilot.json"
        self.write(self.data / "config.json",
                   {"testCommand": "true", "engine": "copilot", "numberOne": False})
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.agents = self.root / "redirected-agents"
        self.table = self.root / "crontab"
        self.table.write_text("# captain\n5 * * * * echo untouched\n")
        self.calls = self.root / "clock-calls"
        self.workers = self.root / "engine-calls"
        self.loaded = self.root / "loaded"
        self.executable("uname", "#!/bin/sh\nprintf '%s\\n' \"${TEST_OS:-Darwin}\"\n")
        self.executable("launchctl", """#!/usr/bin/env python3
import json, os, pathlib, sys
args = sys.argv[1:]
with open(os.environ['TEST_CLOCK_CALLS'], 'a') as out:
    out.write(json.dumps(['launchctl', *args]) + '\\n')
loaded = pathlib.Path(os.environ['TEST_LOADED'])
if os.environ.get('TEST_LAUNCH_UNAVAILABLE') == '1':
    print('launchctl unavailable (recording test shim)', file=sys.stderr)
    sys.exit(127)
if os.environ.get('TEST_LAUNCH_REFUSE') == '1':
    sys.exit(1)
if args[0] == 'bootstrap':
    loaded.write_text(args[2])
elif args[0] == 'print':
    if not loaded.exists(): sys.exit(1)
    print('state = waiting\\nruns = 1\\nlast exit code = 0')
elif args[0] == 'bootout':
    loaded.unlink(missing_ok=True)
else:
    sys.exit(97)
""")
        self.executable("crontab", """#!/usr/bin/env python3
import json, os, pathlib, sys, time
with open(os.environ['TEST_CLOCK_CALLS'], 'a') as out:
    out.write(json.dumps(['crontab', *sys.argv[1:]]) + '\\n')
table = pathlib.Path(os.environ['TEST_TABLE'])
if sys.argv[1:] == ['-l']:
    if os.environ.get('TEST_CRON_READ_HANG') == '1': time.sleep(60)
    sys.stdout.buffer.write(table.read_bytes())
elif sys.argv[1:] == ['-']:
    if os.environ.get('TEST_CRON_HANG') == '1': time.sleep(60)
    if os.environ.get('TEST_CRON_REFUSE') == '1': sys.exit(1)
    incoming = sys.stdin.buffer.read()
    # S460 fix round 1 (B1/B2/B4): the three ways `crontab`'s exit code lies
    # about what the table now holds. Each writes something OTHER than what the
    # caller asked for, or reports something other than what it wrote.
    if os.environ.get('TEST_CRON_TRUNCATE') == '1':
        table.write_bytes(b'')            # dropped everything, then said so
        sys.exit(1)
    if os.environ.get('TEST_CRON_DROP_OURS') == '1':
        table.write_bytes(b''.join(
            line for line in incoming.splitlines(keepends=True)
            if b'# LCARS-ECH' not in line))
        sys.exit(0)                       # silently dropped ours, reported fine
    table.write_bytes(incoming)
    sys.exit(int(os.environ.get('TEST_CRON_WRITE_THEN_EXIT', '0')))
else:
    sys.exit(97)
""")
        for engine in ("claude", "copilot"):
            self.executable(engine, """#!/usr/bin/env python3
import json, os, sys
with open(os.environ['TEST_ENGINE_CALLS'], 'a') as out:
    out.write(json.dumps({'engine': os.path.basename(sys.argv[0]),
                          'argv': sys.argv[1:], 'seat': os.environ.get('LCARS_ECH_AS')}) + '\\n')
""")
        self.executable("gh", "#!/bin/sh\nexit 0\n")
        self.executable("notify", "#!/bin/sh\nexit 0\n")
        self.env = dict(
            os.environ, HOME=str(self.home), PATH=f"{self.bin}:{os.environ['PATH']}",
            LCARS_ECH_CWD=str(self.repo), LCARS_CRONTAB_BIN=str(self.bin / "crontab"),
            LCARS_LAUNCHCTL_BIN=str(self.bin / "launchctl"),
            LCARS_LAUNCHAGENTS_DIR=str(self.agents), LCARS_GH_BIN=str(self.bin / "gh"),
            LCARS_NOTIFY=str(self.bin / "notify"), TEST_TABLE=str(self.table),
            TEST_CLOCK_CALLS=str(self.calls), TEST_ENGINE_CALLS=str(self.workers),
            TEST_LOADED=str(self.loaded), LCARS_ECH_CRONTAB_TIMEOUT="1",
            CHAIN_KEYCHAIN_CMD="false", CLAUDE_CODE_OAUTH_TOKEN="",
            CHAIN_CACHE_DIR=str(self.root / "usage"),
            PYTHONDONTWRITEBYTECODE="1")
        self.order = self.root / "order.json"
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask"})
        self.addCleanup(self.collect_workers)

    def collect_workers(self):
        if self.workers.exists():
            ENGINE_CALLS.extend(json.loads(row) for row in self.workers.read_text().splitlines())

    @staticmethod
    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def executable(self, name, body):
        path = self.bin / name
        path.write_text(body)
        path.chmod(0o755)
        return path

    def cli(self, *args):
        return subprocess.run(["bash", str(ECH), *args], env=self.env, cwd=self.repo,
                              stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=30)

    def assert_ok(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def clock_calls(self):
        return [json.loads(row) for row in self.calls.read_text().splitlines()] \
            if self.calls.exists() else []

    def summary(self, output):
        """Only what `init` printed from `wrote <record>` on — HIS summary.

        FIX ROUND 1, A-2: a tester deleted the whole downgrade block from the
        summary and all seven S460 cases stayed GREEN, because `install`'s own
        ⚠ line is on the same captured stream and `assertIn` could not tell the
        two apart. Every summary assertion now runs against this slice.
        """
        marker = f"wrote {self.ap}"
        self.assertIn(marker, output)
        return output.split(marker, 1)[1]

    def run_record(self, **fields):
        self.write(self.ap, {"engine": "copilot", "cadence": "1 hour", "drivers": {},
                             "questions": {}, "pending": {}, "scope": [],
                             "push": {"mode": "local-only"}, **fields})

    def cron_line(self, minutes):
        with self.table.open("a") as out:
            out.write(f"{minutes} * * * * true # LCARS-ECH {self.repo}\n")

    def install_with_deadline(self):
        process = subprocess.Popen(
            ["bash", str(ECH), "heartbeat", "install"], env=self.env, cwd=self.repo,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, start_new_session=True)
        try:
            stdout, stderr = process.communicate(timeout=6)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            stdout, stderr = process.communicate()
            self.fail(f"heartbeat install exceeded 6s:\n{stdout}{stderr}")
        return subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr)

    def test_clean_install_init_opens_run_without_human_clock_exports(self):
        prefix = self.root / "install"
        self.env["LCARS_INSTALL_PREFIX"] = str(prefix)
        self.env["PATH"] = str(prefix / "bin") + os.pathsep + self.env["PATH"]
        for name in ("LCARS_CLOCK_SUITE_ACTIVE", "LCARS_ALLOW_REAL_CLOCK_INSTALL",
                     "LCARS_LAUNCHAGENTS_DIR", "LCARS_BIN_DEST", "LCARS_SKILLS_DEST",
                     "LCARS_AGENTS_DEST", "LCARS_COPILOT_PLUGINS_DIR",
                     "LCARS_COPILOT_CONFIG"):
            self.env.pop(name, None)
        self.executable("launchctl", (self.bin / "launchctl").read_text().replace(
            "args = sys.argv[1:]",
            "assert 'LCARS_ALLOW_REAL_CLOCK_INSTALL' not in os.environ\n"
            "assert 'LCARS_CLOCK_SUITE_ACTIVE' not in os.environ\n"
            "args = sys.argv[1:]"))
        installed = subprocess.run(
            ["bash", str(ROOT / "install.sh")], env=self.env, cwd=self.repo,
            capture_output=True, text=True, timeout=30)
        self.assert_ok(installed)
        self.env["PATH"] = str(prefix / "bin") + os.pathsep + self.env["PATH"]
        result = subprocess.run(
            ["lcars-ech", "init", "--spec", "captains-spec",
             "--work-order", str(self.order)], env=self.env, cwd=self.repo,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        output = result.stdout + result.stderr
        print("CLEAN INSTALL TRANSCRIPT:\n$ cd " + shlex.quote(str(self.repo))
              + "\n$ " + shlex.join(installed.args) + "\n"
              + installed.stdout + installed.stderr + f"[exit {installed.returncode}]\n"
              + "$ " + shlex.join(result.args) + "\n"
              + output + f"[exit {result.returncode}]\n", flush=True)
        self.assertEqual(result.returncode, 10, output)
        self.assertTrue(self.ap.is_file(), output)
        self.assertTrue(json.loads(self.ap.read_text()).get("workOrder", {}).get("id"), output)
        self.assertIn("Waiting for one yes", output)
        self.assertTrue(any(row[:2] == ["launchctl", "bootstrap"]
                            for row in self.clock_calls()), output)
        self.assertTrue(self.loaded.is_file(), output)
        self.assertEqual(len(list((self.home / "Library/LaunchAgents").glob("*.plist"))), 1)
        self.assertNotIn("LCARS_ALLOW_REAL_CLOCK_INSTALL", output)
        self.assertNotIn("LCARS_ALLOW_REAL_CLOCK_INSTALL", installed.stdout + installed.stderr)
        self.assertNotIn("export LCARS_", installed.stdout + installed.stderr + output)

    def test_marked_harness_refuses_default_user_launchagent(self):
        self.env.pop("LCARS_LAUNCHAGENTS_DIR", None)
        self.env.pop("LCARS_ALLOW_REAL_CLOCK_INSTALL", None)
        path = self.home / "Library/LaunchAgents"
        direct = subprocess.run(
            ["python3", str(ECH.parent / "heartbeat-clock.py"), "install",
             str(self.repo), str(ECH), str(self.data), str(self.ap), ""],
            env=self.env, cwd=self.repo, capture_output=True, text=True, timeout=10)
        self.assertEqual(direct.returncode, 12, direct.stdout + direct.stderr)
        self.assertIn("LCARS_LAUNCHAGENTS_DIR", direct.stderr)
        self.assertIn("LCARS_LAUNCHCTL_BIN", direct.stderr)
        self.assertIn(str(path), direct.stderr)
        result = self.cli("heartbeat", "install")
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("LCARS_LAUNCHAGENTS_DIR", output)
        self.assertIn(str(path), output)
        self.assertFalse(path.exists(), output)
        self.assertFalse(self.loaded.exists(), output)
        self.assertNotIn(["crontab", "-"], self.clock_calls())

    def test_sourced_and_executed_suites_keep_clock_marker_in_subprocesses(self):
        fixture = self.root / "elsewhere" / "relocated.test.sh"
        fixture.parent.mkdir()
        env = dict(self.env)
        env.pop("LCARS_CLOCK_SUITE_ACTIVE", None)
        env.pop("LCARS_LAUNCHAGENTS_DIR", None)
        for bootstrap in ("temp.sh", "clock-sandbox.sh"):
            for invocation in ("execute", "source", "dot"):
                for system in ("Darwin", "Linux"):
                    with self.subTest(bootstrap=bootstrap, invocation=invocation,
                                      system=system):
                        fixture.write_text(
                            f'source {shlex.quote(str(ROOT / "tests/lib" / bootstrap))}'
                            ' || exit 1\n'
                            'test "$1" = captain || exit 29\n'
                            'unset LCARS_LAUNCHAGENTS_DIR\n'
                            f'export LCARS_LAUNCHCTL_BIN={shlex.quote(str(self.bin / "launchctl"))}\n'
                            'export LCARS_CRONTAB_BIN=crontab\n'
                            'bash -c \'bash "$1" heartbeat install\' bash "$2"\n')
                        command = ["bash", str(fixture), "captain", str(ECH)]
                        if invocation != "execute":
                            operator = "source" if invocation == "source" else "."
                            command = ["bash", "-c", operator + ' "$1" "${@:2}"',
                                       "bash", str(fixture), "captain", str(ECH)]
                        original = self.table.read_bytes()
                        result = subprocess.run(
                            command, env=dict(env, TEST_OS=system), cwd=self.repo,
                            capture_output=True, text=True, timeout=30)
                        output = result.stdout + result.stderr
                        agents = self.home / "Library/LaunchAgents"
                        wrote_agent = agents.exists()
                        loaded_agent = self.loaded.exists()
                        table = self.table.read_bytes()
                        if wrote_agent:
                            shutil.rmtree(agents)
                        self.loaded.unlink(missing_ok=True)
                        self.table.write_bytes(original)
                        self.assertNotEqual(result.returncode, 0, output)
                        self.assertIn("refusing test-harness", output)
                        self.assertFalse(wrote_agent, output)
                        self.assertFalse(loaded_agent, output)
                        self.assertEqual(table, original, output)

    def test_real_crontab_init_needs_no_human_clock_exports(self):
        self.env.update(TEST_OS="Linux", LCARS_CRONTAB_BIN="crontab")
        for name in ("LCARS_CLOCK_SUITE_ACTIVE", "LCARS_ALLOW_REAL_CLOCK_INSTALL"):
            self.env.pop(name, None)
        self.executable("crontab", (self.bin / "crontab").read_text().replace(
            "with open(os.environ['TEST_CLOCK_CALLS'], 'a') as out:",
            "assert 'LCARS_ALLOW_REAL_CLOCK_INSTALL' not in os.environ\n"
            "with open(os.environ['TEST_CLOCK_CALLS'], 'a') as out:"))
        original = self.table.read_bytes()
        result = self.cli("init", "--spec", "captains-spec",
                          "--work-order", str(self.order))
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 10, output)
        self.assertTrue(self.ap.is_file(), output)
        self.assertIn("Waiting for one yes", output)
        self.assertIn(["crontab", "-"], self.clock_calls())
        self.assertIn("# LCARS-ECH", self.table.read_text())
        self.assertNotIn("LCARS_ALLOW_REAL_CLOCK_INSTALL", output)
        self.assert_ok(self.cli("heartbeat", "remove"))
        self.assertEqual(self.table.read_bytes(), original)

    def test_marked_harness_init_refuses_default_user_launchagent(self):
        self.env.pop("LCARS_LAUNCHAGENTS_DIR", None)
        self.env.pop("LCARS_ALLOW_REAL_CLOCK_INSTALL", None)
        result = self.cli("init", "--spec", "captains-spec",
                          "--work-order", str(self.order))
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("LCARS_LAUNCHAGENTS_DIR", output)
        self.assertIn("LCARS_LAUNCHCTL_BIN", output)
        self.assertIn(str(self.home / "Library/LaunchAgents"), output)
        self.assertFalse((self.home / "Library/LaunchAgents").exists(), output)
        self.assertFalse(self.ap.exists(), output)
        self.assertNotIn(["crontab", "-"], self.clock_calls())

    def test_test_marker_cannot_be_overridden_by_legacy_agent_permit(self):
        self.env.pop("LCARS_LAUNCHAGENTS_DIR", None)
        self.env["LCARS_ALLOW_REAL_CLOCK_INSTALL"] = "1"
        result = self.cli("heartbeat", "install")
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn(str(self.home / "Library/LaunchAgents"), output)
        self.assertIn("LCARS_LAUNCHAGENTS_DIR", output)
        self.assertFalse((self.home / "Library/LaunchAgents").exists())
        self.assertFalse(self.loaded.exists())

    def test_marked_harness_refuses_default_crontab_install_and_init(self):
        self.env.update(TEST_OS="Linux", LCARS_CRONTAB_BIN="crontab")
        self.env.pop("LCARS_ALLOW_REAL_CLOCK_INSTALL", None)
        original = self.table.read_bytes()
        for args in (("heartbeat", "install"),
                     ("init", "--spec", "captains-spec", "--work-order", str(self.order))):
            with self.subTest(args=args):
                result = self.cli(*args)
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                self.assertIn(str(self.bin / "crontab"), output)
                self.assertIn("LCARS_CRONTAB_BIN", output)
                self.assertNotIn(["crontab", "-"], self.clock_calls())
                self.assertEqual(self.table.read_bytes(), original)
                self.assertFalse(self.ap.exists())

    def test_test_marker_cannot_be_overridden_by_legacy_crontab_permit(self):
        self.env.update(TEST_OS="Linux", LCARS_CRONTAB_BIN="crontab",
                        LCARS_ALLOW_REAL_CLOCK_INSTALL="1")
        original = self.table.read_bytes()
        result = self.cli("heartbeat", "install")
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn(str(self.bin / "crontab"), output)
        self.assertIn("LCARS_CRONTAB_BIN", output)
        self.assertNotIn(["crontab", "-"], self.clock_calls())
        self.assertEqual(self.table.read_bytes(), original)

    def test_marked_harness_refuses_removal_and_names_path_and_remedy(self):
        self.env.pop("LCARS_LAUNCHAGENTS_DIR", None)
        self.env["LCARS_ALLOW_REAL_CLOCK_INSTALL"] = "1"
        for system in ("Darwin", "Linux"):
            with self.subTest(system=system):
                self.env.update(TEST_OS=system, LCARS_CRONTAB_BIN="crontab")
                self.env.pop("LCARS_CLOCK_SUITE_ACTIVE", None)
                original = self.table.read_bytes()
                self.assert_ok(self.cli("heartbeat", "install"))
                installed = self.table.read_bytes()
                self.env["LCARS_CLOCK_SUITE_ACTIVE"] = "1"
                before = self.clock_calls()
                result = self.cli("heartbeat", "remove")
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                if system == "Darwin":
                    self.assertTrue(self.loaded.is_file(), output)
                    self.assertIn(str(self.home / "Library/LaunchAgents"), output)
                    self.assertIn("LCARS_LAUNCHAGENTS_DIR", output)
                    self.assertIn("LCARS_LAUNCHCTL_BIN", output)
                    self.assertEqual(sum(row[1] == "bootout" for row in self.clock_calls()),
                                     sum(row[1] == "bootout" for row in before))
                else:
                    self.assertIn(["crontab", "-"], before)
                    self.assertIn(str(self.bin / "crontab"), output)
                    self.assertIn("LCARS_CRONTAB_BIN", output)
                    self.assertEqual(self.table.read_bytes(), installed)
                    self.assertEqual(self.clock_calls().count(["crontab", "-"]),
                                     before.count(["crontab", "-"]))
                self.env.pop("LCARS_CLOCK_SUITE_ACTIVE", None)
                self.assert_ok(self.cli("heartbeat", "remove"))
                self.assertEqual(self.table.read_bytes(), original)

    def test_marked_harness_refuses_system_crontab_and_symlink(self):
        binary = shutil.which("crontab", path=os.defpath)
        if not binary:
            self.skipTest("no system crontab executable")
        alias = self.root / "system-crontab-alias"
        alias.symlink_to(binary)
        self.env.pop("LCARS_ALLOW_REAL_CLOCK_INSTALL", None)
        for path in (binary, str(alias)):
            with self.subTest(path=path):
                result = subprocess.run(
                    ["python3", str(ECH.parent / "heartbeat-clock.py"),
                     "permit-crontab", path], env=self.env, text=True,
                    capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 12, result.stdout + result.stderr)
                self.assertIn(path, result.stderr)
                self.assertIn("LCARS_CRONTAB_BIN", result.stderr)
        self.assertEqual(self.clock_calls(), [])

    def test_marked_harness_refuses_user_directory_and_symlink(self):
        user_agents = self.home / "Library/LaunchAgents"
        self.home.joinpath("Library").mkdir()
        alias = self.root / "agent-alias"
        alias.symlink_to(user_agents)
        self.env.pop("LCARS_ALLOW_REAL_CLOCK_INSTALL", None)
        for directory in (user_agents, alias, alias / "nested"):
            with self.subTest(directory=directory):
                self.env["LCARS_LAUNCHAGENTS_DIR"] = str(directory)
                result = self.cli("heartbeat", "install")
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                self.assertIn(str(directory), output)
                self.assertIn("LCARS_LAUNCHAGENTS_DIR", output)
                self.assertFalse(user_agents.exists())
                self.assertFalse(self.loaded.exists())

    def test_marked_harness_cannot_load_sandboxed_plist_with_default_launchctl(self):
        self.env.pop("LCARS_LAUNCHCTL_BIN", None)
        self.env.pop("LCARS_ALLOW_REAL_CLOCK_INSTALL", None)
        result = self.cli("heartbeat", "install")
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("LCARS_LAUNCHCTL_BIN", output)
        self.assertFalse(self.loaded.exists())
        self.assertFalse(list(self.agents.glob("*.plist")))
        self.assertNotIn(["crontab", "-"], self.clock_calls())
        self.env.pop("LCARS_CLOCK_SUITE_ACTIVE", None)
        self.assert_ok(self.cli("heartbeat", "install"))
        self.assertTrue(self.loaded.exists())
        self.assert_ok(self.cli("heartbeat", "remove"))

    def test_install_with_launchagent_never_reads_hanging_crontab(self):
        self.executable("crontab", """#!/bin/sh
printf 'TOUCHED\\n' >> "$TEST_CLOCK_CALLS"
exec sleep 60
""")
        original = self.table.read_bytes()
        installed = self.install_with_deadline()
        self.assert_ok(installed)
        self.assertIn("heartbeat installed (per-user LaunchAgent)", installed.stdout)
        self.assertEqual(len(list(self.agents.glob("*.plist"))), 1)
        receipt = json.loads((self.data / "autopilot/heartbeat-clock.json").read_text())
        self.assertEqual(receipt["backend"], "launchagent")
        self.assertEqual(self.table.read_bytes(), original)
        self.assertNotIn("TOUCHED", self.calls.read_text())
        self.assertTrue(any(call[:2] == ["launchctl", "bootstrap"]
                            for call in self.clock_calls()))

    def test_install_immediate_crontab_control_still_succeeds(self):
        self.env["TEST_OS"] = "Linux"
        installed = self.install_with_deadline()
        self.assert_ok(installed)
        self.assertIn("heartbeat installed (one crontab line", installed.stdout)
        self.assertIn(f"# LCARS-ECH {self.repo}", self.table.read_text())
        receipt = json.loads((self.data / "autopilot/heartbeat-clock.json").read_text())
        self.assertEqual(receipt["backend"], "crontab")

    def test_install_without_launchagent_reports_crontab_read_timeout(self):
        self.env.update(TEST_LAUNCH_UNAVAILABLE="1", TEST_CRON_READ_HANG="1",
                        TEST_CRON_HANG="1")
        original = self.table.read_bytes()
        installed = self.install_with_deadline()
        output = installed.stdout + installed.stderr
        self.assertNotEqual(installed.returncode, 0, output)
        self.assertIn("crontab", output)
        self.assertIn("timed out", output)
        self.assertIn("1s", output)
        self.assertIn("-l", output)
        self.assertEqual(self.table.read_bytes(), original)
        self.assertNotIn(["crontab", "-"], self.clock_calls())
        self.assertFalse(list(self.agents.glob("*.plist")))
        self.assertFalse((self.data / "autopilot/heartbeat-clock.json").exists())

    def test_real_clock_guard_detects_stray_entries_and_crontab_bytes(self):
        agents = self.root / "sandbox-LaunchAgents"
        cron = (0, b"# captain\r\n\n", b"")
        before = {"agents": agent_snapshot(agents), "crontab": cron}
        assert_clocks_unchanged(before, before)
        agents.mkdir()
        with self.assertRaisesRegex(AssertionError, "absent -> directory"):
            assert_clocks_unchanged(
                before, {"agents": agent_snapshot(agents), "crontab": cron})
        baseline = {"agents": agent_snapshot(agents), "crontab": cron}
        (agents / "com.lcars.stray.plist").write_bytes(b"stray clock")
        stray = {"agents": agent_snapshot(agents), "crontab": cron}
        with self.assertRaisesRegex(AssertionError, r"appeared: com\.lcars\.stray\.plist"):
            assert_clocks_unchanged(baseline, stray)
        with self.assertRaisesRegex(AssertionError, "real crontab -l changed"):
            assert_clocks_unchanged(
                before, {**before, "crontab": (0, b"# captain\n\n", b"")})
        print("CLOCK GUARD CONTROL: caught empty directory, stray plist and changed cron bytes",
              flush=True)

    def test_macos_launchagent_uses_redirected_directory_and_removes_own_clock(self):
        original = self.table.read_bytes()
        installed = self.cli("heartbeat", "install")
        self.assert_ok(installed)
        plists = list(self.agents.glob("*.plist"))
        self.assertEqual(len(plists), 1, installed.stdout + installed.stderr)
        agent = plistlib.loads(plists[0].read_bytes())
        self.assertEqual(agent["WorkingDirectory"], str(self.repo))
        self.assertIn("stalled", agent["ProgramArguments"])
        self.assertEqual(agent["StartCalendarInterval"], [{"Minute": 17}])
        self.assertEqual(self.table.read_bytes(), original)
        self.assertNotIn(["crontab", "-"], self.clock_calls())
        status = self.cli("heartbeat", "status")
        self.assert_ok(status)
        self.assertIn("LaunchAgent", status.stdout)
        self.assertIn("UP", status.stdout)
        self.assert_ok(self.cli("heartbeat", "remove"))
        self.assertFalse(plists[0].exists())
        self.assertIn("not installed", self.cli("heartbeat", "status").stdout)
        self.assertEqual(self.table.read_bytes(), original)

    def test_existing_faster_cron_is_sufficient_and_writes_nothing(self):
        self.env["TEST_OS"] = "Linux"
        self.run_record(cadence="1 hour",
                        pending={"what": "captain-only scope decision", "mission": "M0"})
        self.cron_line("17,47")
        original = self.table.read_bytes()
        record = self.ap.read_bytes()
        installed = self.cli("heartbeat", "install")
        self.assert_ok(installed)
        self.assertIn("SUFFICIENT", installed.stdout)
        self.assertEqual(self.table.read_bytes(), original)
        self.assertEqual(self.ap.read_bytes(), record)
        self.assertFalse(self.agents.exists())
        self.assertNotIn(["crontab", "-"], self.clock_calls())
        self.assertFalse((self.data / "autopilot/heartbeat-clock.json").exists())

    def test_insufficient_cron_names_its_missing_slots_and_is_rearmed(self):
        # CONTRACT CHANGED IN S460, DELIBERATELY. This case used to assert that
        # an INSUFFICIENT clock REFUSES and writes nothing — and that refusal is
        # F1: `init` exited 11 and opened no run at all because one minute slot
        # was absent from a table it could not rewrite. The diagnosis is kept
        # (it still names the missing slot); the verdict is now "re-arm it", and
        # only a re-arm the table REFUSES produces a named downgrade. Both of
        # those are pinned by the S460 cases below.
        self.env["TEST_OS"] = "Linux"
        self.run_record(cadence="30 minutes")
        self.cron_line("17")
        installed = self.cli("heartbeat", "install")
        output = installed.stdout + installed.stderr
        self.assert_ok(installed)
        self.assertIn("INSUFFICIENT", output)
        self.assertRegex(output, r"missing.*47")
        self.assertIn("re-arming", output)
        self.assertIn(["crontab", "-"], self.clock_calls())
        table = self.table.read_text()
        self.assertIn("17,47 * * * *", table)
        self.assertIn("5 * * * * echo untouched", table)
        self.assertEqual(sum(f"# LCARS-ECH {self.repo}" in line
                             for line in table.splitlines()), 1)
        self.assertNotIn("CADENCE DOWNGRADED", output)

    def test_installer_records_clock_cadence_and_reuses_launchagent_without_write(self):
        self.run_record(cadence="30 minutes")
        self.assert_ok(self.cli("heartbeat", "install"))
        receipt = self.data / "autopilot/heartbeat-clock.json"
        self.assertTrue(receipt.is_file())
        recorded = json.loads(receipt.read_text())
        self.assertEqual(recorded["backend"], "launchagent")
        self.assertEqual(recorded["intervalSeconds"], 1800)
        original = {p.name: p.read_bytes() for p in self.agents.glob("*")}
        metadata = receipt.read_bytes()
        self.run_record(cadence="1 hour")
        installed = self.cli("heartbeat", "install")
        self.assert_ok(installed)
        self.assertIn("SUFFICIENT", installed.stdout)
        self.assertEqual({p.name: p.read_bytes() for p in self.agents.glob("*")}, original)
        self.assertEqual(receipt.read_bytes(), metadata)
        self.assertEqual(sum(call[:2] == ["launchctl", "bootstrap"]
                             for call in self.clock_calls()), 1)

    def test_non_macos_records_crontab_cadence(self):
        self.env["TEST_OS"] = "Linux"
        self.run_record(cadence="30 minutes")
        installed = self.cli("heartbeat", "install")
        self.assert_ok(installed)
        receipt = self.data / "autopilot/heartbeat-clock.json"
        self.assertTrue(receipt.is_file())
        self.assertEqual(json.loads(receipt.read_text())["intervalSeconds"], 1800)
        self.assertEqual(json.loads(receipt.read_text())["backend"], "crontab")
        self.assertFalse(any(call[0] == "launchctl" for call in self.clock_calls()))
        self.assertIn("17,47 * * * *", self.table.read_text())
        self.assert_ok(self.cli("heartbeat", "install"))
        self.assertEqual(self.clock_calls().count(["crontab", "-"]), 1)
        self.assert_ok(self.cli("heartbeat", "remove"))
        self.assertFalse(receipt.exists())

    def test_missing_launchctl_falls_back_without_leaving_a_phantom_launchagent(self):
        self.env["TEST_LAUNCH_UNAVAILABLE"] = "1"
        installed = self.cli("heartbeat", "install")
        self.assert_ok(installed)
        self.assertFalse(list(self.agents.glob("*.plist")))
        receipt = json.loads((self.data / "autopilot/heartbeat-clock.json").read_text())
        self.assertEqual(receipt["backend"], "crontab")
        self.assertIn("launchctl unavailable", installed.stderr)
        status = self.cli("heartbeat", "status")
        self.assert_ok(status)
        self.assertIn("installed", status.stdout)
        self.assertNotIn("LaunchAgent", status.stdout)
        self.assert_ok(self.cli("heartbeat", "remove"))
        self.assertNotIn(f"# LCARS-ECH {self.repo}", self.table.read_text())

    def test_init_with_faster_clock_never_attempts_hanging_crontab_write(self):
        self.env["TEST_OS"] = "Linux"
        self.cron_line("17,47")
        self.env["TEST_CRON_HANG"] = "1"
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask",
                                "cadence": "1 hour"})
        remote = self.root / "remote"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "remote", "add",
                        "origin", str(remote)], check=True)
        original = self.table.read_bytes()
        opened = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        self.assert_ok(opened)
        self.assertIn("SUFFICIENT", opened.stdout)
        self.assertEqual(json.loads(self.ap.read_text())["spec"], "spec.md")
        self.assertEqual(self.table.read_bytes(), original)
        self.assertNotIn(["crontab", "-"], self.clock_calls())

    def test_init_with_launchagent_never_even_reads_hanging_crontab(self):
        self.run_record(cadence="30 minutes")
        self.assert_ok(self.cli("heartbeat", "install"))
        self.executable("crontab", "#!/bin/sh\nprintf 'TOUCHED\\n' >> \"$TEST_CLOCK_CALLS\"\nexec sleep 60\n")
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask",
                                "cadence": "1 hour"})
        opened = self.cli("init", "--force", "--spec", "spec.md",
                          "--work-order", str(self.order))
        # The unchanged preflight can stop a no-remote repo, but only after the
        # run has opened; it must never try the blocked crontab.
        self.assertIn(opened.returncode, (0, 10), opened.stdout + opened.stderr)
        self.assertIn("SUFFICIENT", opened.stdout)
        self.assertEqual(json.loads(self.ap.read_text())["spec"], "spec.md")
        self.assertNotIn("TOUCHED", self.calls.read_text())

    def refuse_clocks(self):
        self.env.update(TEST_LAUNCH_REFUSE="1", TEST_CRON_REFUSE="1")

    def test_failed_force_init_names_run_record_and_does_not_overwrite_it(self):
        self.run_record(spec="captain-original.md",
                        pending={"what": "captain-only scope decision", "mission": "M0"})
        original = self.ap.read_bytes()
        self.refuse_clocks()
        opened = self.cli("init", "--force", "--spec", "replacement.md",
                          "--work-order", str(self.order))
        self.assertNotEqual(opened.returncode, 0)
        self.assertIn(str(self.ap), opened.stdout + opened.stderr)
        self.assertIn("NOT overwritten", opened.stdout + opened.stderr)
        self.assertEqual(self.ap.read_bytes(), original)
        self.assertTrue(any(call[:2] == ["launchctl", "bootstrap"]
                            for call in self.clock_calls()))
        self.assertIn(["crontab", "-"], self.clock_calls())

    def test_fresh_init_failed_clocks_defers_fallback_without_require_state(self):
        self.refuse_clocks()
        opened = self.cli("init", "--spec", "replacement.md",
                          "--work-order", str(self.order))
        output = opened.stdout + opened.stderr
        self.assertNotEqual(opened.returncode, 0)
        self.assertIn(str(self.ap), output)
        self.assertIn("NOT overwritten", output)
        self.assertIn("fallback deferred", output.lower())
        self.assertNotIn("no autopilot.json", output)
        self.assertFalse(self.ap.exists())
        self.assertIn(["crontab", "-"], self.clock_calls())

    def test_fallback_does_not_claim_unrelated_recorded_pid_is_a_live_guard(self):
        unrelated = subprocess.Popen(["sleep", "60"], stdin=subprocess.DEVNULL)
        self.addCleanup(lambda: (unrelated.terminate(), unrelated.wait(timeout=5)))
        self.run_record(scope=["M0"], missions={"M0": {"id": "m0"}},
                        watch={"pid": unrelated.pid})
        self.write(self.data / "missions/m0/state.json", {"stage": "done"})
        self.refuse_clocks()
        installed = self.cli("heartbeat", "install")
        output = installed.stdout + installed.stderr
        self.assertNotEqual(installed.returncode, 0)
        self.assertNotIn("FALLBACK: timerless watcher active", output)
        self.assertIn("fallback did not hold", output.lower())
        self.assertIsNone(unrelated.poll())

    def test_fallback_claims_active_only_when_watch_status_measures_a_live_guard(self):
        self.run_record()
        self.refuse_clocks()
        self.addCleanup(lambda: self.cli("watch", "stop"))
        installed = self.cli("heartbeat", "install")
        self.assertEqual(installed.returncode, 11, installed.stdout + installed.stderr)
        self.assertIn("FALLBACK: timerless watcher active", installed.stdout)
        status = self.cli("watch", "status")
        self.assert_ok(status)
        self.assertIn("UP NOW", status.stdout)

    # ======================================================================
    # S460 — THE CLOCK HE ASKED FOR IS THE CLOCK HE GETS, OR HE IS TOLD.
    #
    # F1, MEASURED ON THE CAPTAIN'S OWN BOX: he asked for a 30-minute standup,
    # his crontab held ONE line for the repo — `17 * * * *` — and he got hourly
    # reports with nothing said. 30 minutes resolves to slots 17,47; the
    # installed line was 17; the rewrite was attempted, `crontab -` BLOCKED on
    # macOS Full Disk Access for /var/at/tabs, it was killed at the bound, and
    # `init` aborted with exit 11. The only cure anyone found was to downgrade
    # the cadence by hand so the slot already matched.
    #
    # So these four cases pin the whole contract at the ONE surface the captain
    # touches (`init`), not at a helper: a clock that fires AT LEAST AS OFTEN as
    # the cadence needs is accepted untouched; a slower one earns a rewrite
    # ATTEMPT; and a rewrite that is refused or blocked earns a NAMED downgrade
    # and an OPEN RUN, never a silent cadence change and never a claimed-but-dead
    # timerless fallback — there is a clock, it just fires slower.
    # ======================================================================

    def test_slower_cron_whose_rewrite_blocks_names_a_downgrade_and_opens_the_run(self):
        self.env["TEST_OS"] = "Linux"
        self.cron_line("17")               # the captain's own installed line
        self.env["TEST_CRON_HANG"] = "1"   # and his own blocked write
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask",
                                "cadence": "30 minutes"})
        original = self.table.read_bytes()
        opened = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        output = opened.stdout + opened.stderr
        keep, shown = ("CADENCE DOWNGRADED", "cadence:", "WHY:", "WHAT WAS NOT DONE",
                       "WHAT IT MEANS", "TO GET THE CADENCE", "recorded at cadenceDowngrade",
                       "did NOT complete", "A CLOCK IS ALREADY INSTALLED"), []
        for line in output.splitlines():
            if any(mark in line for mark in keep):
                shown.append(line)
        print("DOWNGRADE TRANSCRIPT (what the captain reads):\n"
              + "\n".join(shown) + f"\n[exit {opened.returncode}]", flush=True)
        # The run OPENS. (10 is preflight's recorded question on a repo with no
        # remote; it is raised after the record is written, and is not the clock.)
        self.assertIn(opened.returncode, (0, 10), output)
        self.assertTrue(self.ap.is_file(), output)
        # The rewrite was ATTEMPTED, killed at the bound, and wrote nothing.
        self.assertIn(["crontab", "-"], self.clock_calls())
        self.assertEqual(self.table.read_bytes(), original)
        # And the downgrade is NAMED, in the captain's own init summary — asserted
        # INSIDE the summary slice, and by the recorded reader's own wording, so
        # `install`'s earlier line cannot stand in for it (A-2).
        summary = self.summary(output)
        self.assertIn("cadence:      1 hour", summary)
        self.assertIn("⚠ CADENCE DOWNGRADED:", summary)
        self.assertIn("not the 30 minutes it asked for", summary)
        self.assertIn("Recorded at cadenceDowngrade", summary)
        self.assertIn("re-derived at every", summary)
        self.assertIn("CADENCE DOWNGRADED", output)
        self.assertIn("30 minutes", output)
        self.assertIn("1 hour", output)
        # The hand-off file is retired once the record carries the fact (item 8).
        self.assertFalse((self.data / "autopilot/clock-downgrade.json").exists(), output)
        record = json.loads(self.ap.read_text())
        self.assertEqual(record["cadence"], "1 hour")
        self.assertEqual(record["cadenceDowngrade"]["requested"], "30 minutes")
        self.assertEqual(record["cadenceDowngrade"]["effective"], "1 hour")
        self.assertEqual(record["cadenceDowngrade"]["backend"], "crontab")
        # A clock that fires slower is still a clock: no timerless fallback is
        # claimed, and none is started, so nothing can claim a dead guard.
        self.assertNotIn("FALLBACK: timerless watcher", output)
        self.assertFalse(json.loads(self.ap.read_text()).get("watch", {}).get("pid"))

    def test_faster_cron_is_accepted_at_init_with_no_rewrite_and_no_downgrade(self):
        self.env["TEST_OS"] = "Linux"
        self.cron_line("*/5")              # fires MORE often than 30 minutes needs
        self.env["TEST_CRON_HANG"] = "1"   # any write at all would hang the run
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask",
                                "cadence": "30 minutes"})
        original = self.table.read_bytes()
        opened = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        output = opened.stdout + opened.stderr
        self.assertIn(opened.returncode, (0, 10), output)
        self.assertIn("SUFFICIENT", output)
        self.assertNotIn("CADENCE DOWNGRADED", output)
        self.assertNotIn(["crontab", "-"], self.clock_calls())
        self.assertEqual(self.table.read_bytes(), original)
        record = json.loads(self.ap.read_text())
        self.assertEqual(record["cadence"], "30 minutes")
        self.assertNotIn("cadenceDowngrade", record)
        summary = self.summary(output)
        self.assertIn("cadence:      30 minutes", summary)
        self.assertNotIn("CADENCE DOWNGRADED", summary)

    def test_slower_cron_is_rearmed_when_the_table_accepts_the_write(self):
        self.env["TEST_OS"] = "Linux"
        self.cron_line("17")
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask",
                                "cadence": "30 minutes"})
        opened = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        output = opened.stdout + opened.stderr
        self.assertIn(opened.returncode, (0, 10), output)
        self.assertIn(["crontab", "-"], self.clock_calls())
        table = self.table.read_text()
        self.assertIn("17,47 * * * *", table)
        self.assertNotIn("CADENCE DOWNGRADED", output)
        self.assertEqual(json.loads(self.ap.read_text())["cadence"], "30 minutes")
        # The captain's unrelated entry survives, and we leave exactly one of ours.
        self.assertIn("5 * * * * echo untouched", table)
        self.assertEqual(sum(f"# LCARS-ECH {self.repo}" in line
                             for line in table.splitlines()), 1)

    def test_the_downgrade_is_restated_on_the_next_force_init(self):
        # F55: the hand-rolled cadence downgrade did not survive the next
        # `--force`, and nothing warned. A downgrade is re-derived from the
        # clock that is actually installed, every time, and said out loud.
        self.env["TEST_OS"] = "Linux"
        self.cron_line("17")
        self.env["TEST_CRON_HANG"] = "1"
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask",
                                "cadence": "30 minutes"})
        first = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        self.assertIn(first.returncode, (0, 10), first.stdout + first.stderr)
        self.assertIn("CADENCE DOWNGRADED", first.stdout + first.stderr)
        again = self.cli("init", "--force", "--spec", "spec.md",
                         "--work-order", str(self.order))
        output = again.stdout + again.stderr
        self.assertIn(again.returncode, (0, 10), output)
        self.assertIn("⚠ CADENCE DOWNGRADED:", self.summary(output))
        self.assertIn("not the 30 minutes it asked for", self.summary(output))
        record = json.loads(self.ap.read_text())
        self.assertEqual(record["cadence"], "1 hour")
        self.assertEqual(record["cadenceDowngrade"]["requested"], "30 minutes")

    def agent_for_this_repo(self, body):
        """An installed LaunchAgent for this repo, loaded, as launchctl sees it."""
        label = "com.lcars.ech." + hashlib.sha256(
            str(self.repo).encode()).hexdigest()[:24]
        self.agents.mkdir(parents=True, exist_ok=True)
        agent = self.agents / (label + ".plist")
        agent.write_bytes(plistlib.dumps({"Label": label, **body}))
        self.loaded.write_text(str(agent))
        return agent

    def test_slower_launchagent_is_downgraded_and_never_unloaded_to_chase_a_clock(self):
        # macOS is the captain's own backend, and a LaunchAgent is re-armed by
        # unloading it first — a reload that then failed would leave the run with
        # NO clock. So this one downgrades WITHOUT a rewrite, and says so.
        self.run_record(cadence="30 minutes")
        agent = self.agent_for_this_repo(
            {"WorkingDirectory": str(self.repo),
             "ProgramArguments": ["/bin/bash", str(ECH), "stalled"],
             "StartCalendarInterval": [{"Minute": 17}]})
        before, loaded = agent.read_bytes(), self.loaded.read_text()
        calls = len(self.clock_calls())
        installed = self.cli("heartbeat", "install")
        output = installed.stdout + installed.stderr
        self.assert_ok(installed)
        self.assertIn("CADENCE DOWNGRADED", output)
        self.assertIn("30 minutes", output)
        self.assertIn("1 hour", output)
        self.assertEqual(agent.read_bytes(), before, output)
        self.assertEqual(self.loaded.read_text(), loaded, output)
        self.assertNotIn(["crontab", "-"], self.clock_calls())
        self.assertFalse(any(row[:2] in (["launchctl", "bootstrap"],
                                         ["launchctl", "bootout"])
                             for row in self.clock_calls()[calls:]), output)

    def test_a_clock_slower_than_the_cadence_ceiling_refuses_instead_of_downgrading(self):
        # The downgrade is only honest while the clock can still deliver a
        # usable cadence. S458 fixed 7 days as the ceiling; a clock slower than
        # that cannot be downgraded TO, so this refuses and writes nothing.
        self.run_record(cadence="30 minutes")
        agent = self.agent_for_this_repo(
            {"WorkingDirectory": str(self.repo),
             "ProgramArguments": ["/bin/bash", str(ECH), "stalled"],
             "StartInterval": 8 * 86400})
        before = agent.read_bytes()
        installed = self.cli("heartbeat", "install")
        output = installed.stdout + installed.stderr
        self.assertNotEqual(installed.returncode, 0, output)
        self.assertIn("INSUFFICIENT", output)
        self.assertIn("7 days", output)
        self.assertNotIn("CADENCE DOWNGRADED", output)
        self.assertEqual(agent.read_bytes(), before)
        self.assertNotIn(["crontab", "-"], self.clock_calls())

    # ======================================================================
    # FIX ROUND 1 — THE RE-ARM MEASURES THE TABLE INSTEAD OF ASSERTING IT.
    # A tester found `hb_rearm` claiming outcomes from `crontab`'s exit code.
    # Three shims, three lies, and the worst of them left the repo with NO
    # CLOCK while telling the captain his was untouched and still firing.
    # ======================================================================

    def test_a_rearm_that_wipes_the_line_says_there_is_no_clock_and_opens_no_run(self):
        self.env["TEST_OS"] = "Linux"
        self.cron_line("17")
        self.env["TEST_CRON_TRUNCATE"] = "1"     # drops everything, exits 1
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask",
                                "cadence": "30 minutes"})
        opened = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        output = opened.stdout + opened.stderr
        self.assertNotEqual(opened.returncode, 0, output)
        # It MEASURED the table and said the true thing.
        self.assertIn("NO CLOCK LINE AT ALL", output)
        self.assertIn("NOTHING WILL FIRE", output)
        self.assertIn("17,47 * * * *", output)   # the line it should hold
        # And none of round 1's false comfort.
        self.assertNotIn("CADENCE DOWNGRADED", output)
        self.assertNotIn("still firing", output)
        self.assertNotIn("heartbeat re-armed", output)
        # No run opened on a clock that does not exist.
        self.assertFalse(self.ap.exists(), output)
        self.assertFalse((self.data / "autopilot/heartbeat-clock.json").exists(), output)

    def test_a_rearm_whose_write_silently_drops_our_line_is_not_claimed_as_armed(self):
        self.env["TEST_OS"] = "Linux"
        self.cron_line("17")
        self.env["TEST_CRON_DROP_OURS"] = "1"    # exits 0, line gone
        self.run_record(cadence="30 minutes")
        installed = self.cli("heartbeat", "install")
        output = installed.stdout + installed.stderr
        self.assertNotEqual(installed.returncode, 0, output)
        self.assertIn("NO CLOCK LINE AT ALL", output)
        self.assertNotIn("heartbeat re-armed", output)
        self.assertNotIn("CADENCE DOWNGRADED", output)
        # No receipt may be fingerprinted from a line that is not in the table.
        self.assertFalse((self.data / "autopilot/heartbeat-clock.json").exists(), output)
        self.assertNotIn("# LCARS-ECH", self.table.read_text())

    def test_a_rearm_that_writes_correctly_but_exits_nonzero_reports_the_table(self):
        # B4: the benign direction is still a measured falsehood. The faster
        # line IS installed; round 1 said "nothing was written" and recorded the
        # slower cadence.
        self.env["TEST_OS"] = "Linux"
        self.cron_line("17")
        self.env["TEST_CRON_WRITE_THEN_EXIT"] = "3"
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask",
                                "cadence": "30 minutes"})
        opened = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        output = opened.stdout + opened.stderr
        self.assertIn(opened.returncode, (0, 10), output)
        self.assertIn("17,47 * * * *", self.table.read_text())
        self.assertIn("exited 3, but the table READS BACK", output)
        self.assertIn("heartbeat re-armed", output)
        self.assertNotIn("CADENCE DOWNGRADED", output)
        record = json.loads(self.ap.read_text())
        self.assertEqual(record["cadence"], "30 minutes")
        self.assertNotIn("cadenceDowngrade", record)
        receipt = json.loads((self.data / "autopilot/heartbeat-clock.json").read_text())
        self.assertEqual(receipt["intervalSeconds"], 1800)

    def test_heartbeat_status_reports_the_recorded_downgrade(self):
        # A-3: `cadenceDowngrade` had exactly one reader, `init`'s summary,
        # printed once on a terminal he has closed. `heartbeat status` is the
        # verb anyone types to ask what the clock is doing.
        self.env["TEST_OS"] = "Linux"
        self.cron_line("17")
        self.env["TEST_CRON_HANG"] = "1"
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask",
                                "cadence": "30 minutes"})
        opened = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        self.assertIn(opened.returncode, (0, 10), opened.stdout + opened.stderr)
        status = self.cli("heartbeat", "status")
        output = status.stdout + status.stderr
        self.assert_ok(status)
        self.assertIn("heartbeat: installed", output)
        self.assertIn("⚠ CADENCE DOWNGRADED:", output)
        self.assertIn("not the 30 minutes it asked for", output)
        self.assertIn("every 60 minutes", output)
        self.assertIn("cadenceDowngrade", output)

    def test_recording_a_cadence_the_clock_cannot_keep_is_never_silent(self):
        # F-b: the mirror of F1. `record cadence` wrote a cadence that
        # contradicted the recorded downgrade and said nothing, leaving the run
        # claiming a cadence its clock cannot keep until the next init.
        self.env["TEST_OS"] = "Linux"
        self.cron_line("17")
        self.env["TEST_CRON_HANG"] = "1"
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask",
                                "cadence": "30 minutes"})
        opened = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        self.assertIn(opened.returncode, (0, 10), opened.stdout + opened.stderr)
        back = self.cli("record", "cadence", "30 minutes")
        output = back.stdout + back.stderr
        self.assert_ok(back)
        self.assertIn("CANNOT KEEP 30 minutes", output)
        self.assertIn("every 60 minutes", output)
        self.assertIn("does NOT", output)
        record = json.loads(self.ap.read_text())
        self.assertEqual(record["cadence"], "30 minutes")
        self.assertEqual(record["cadenceDowngrade"]["effective"], "1 hour")
        # The other direction RETIRES it: a cadence the clock can keep leaves no
        # contradiction behind.
        agreed = self.cli("record", "cadence", "2 hours")
        agreed_out = agreed.stdout + agreed.stderr
        self.assert_ok(agreed)
        self.assertIn("is retired", agreed_out)
        record = json.loads(self.ap.read_text())
        self.assertEqual(record["cadence"], "2 hours")
        self.assertNotIn("cadenceDowngrade", record)
        self.assertNotIn("CADENCE DOWNGRADED", self.cli("heartbeat", "status").stdout)

    def test_an_interval_that_is_not_whole_minutes_is_printed_exactly(self):
        # Item 8: integer division printed "60 minutes" for a 3601s clock, and
        # would have printed "1 minutes" for a 61s one.
        self.run_record(cadence="30 minutes")
        self.agent_for_this_repo(
            {"WorkingDirectory": str(self.repo),
             "ProgramArguments": ["/bin/bash", str(ECH), "stalled"],
             "StartInterval": 3601})
        installed = self.cli("heartbeat", "install")
        output = installed.stdout + installed.stderr
        self.assert_ok(installed)
        self.assertIn("fires every 3601s", output)
        self.assertNotIn("every 60 minutes", output)
        self.assertIn("61 minutes", output)      # the honest downgraded cadence

    def test_watch_start_refuses_to_claim_a_launch_it_cannot_measure(self):
        # F3: `install`'s timerless fallback reported "LAUNCHED — NOT YET
        # VERIFIED (owning pid NNNNN)" and a `watch status` moments later said
        # "DOWN — NOT RUNNING; recorded owning pid NNNNN is not a live guard."
        # Row 61 taught the FALLBACK to probe before claiming; the launch itself
        # still claimed. `ps` answering for nothing is the measurable shape of
        # "the pid I just recorded is not a live guard".
        self.run_record()
        probe = self.bin / "ps"
        self.addCleanup(lambda: self.cli("watch", "stop"))
        self.addCleanup(probe.unlink)
        self.executable("ps", "#!/bin/sh\nexit 0\n")
        self.env["LCARS_ECH_WATCH_PROBE_SECONDS"] = "1"
        started = self.cli("watch", "start")
        output = started.stdout + started.stderr
        self.assertNotEqual(started.returncode, 0, output)
        self.assertNotIn("LAUNCHED", output)
        print("F3 TRANSCRIPT (what the captain reads):\n" + output, flush=True)
        self.assertIn("COULD NOT CONFIRM THE LAUNCH", output)
        # FIX ROUND 1, C: it says what it MEASURED and names both readings. A
        # tester produced round 1's "is not a live guard" sentence with the
        # guard alive the whole time and only `ps` swapped — exactly this shim.
        self.assertIn("MEASURED:", output)
        self.assertIn("(bound 1s", output)
        self.assertIn("either the guard", output)
        self.assertIn("this probe cannot see it", output)
        self.assertNotIn("is not a live guard", output)
        self.assertNotIn("did not hold", output)
        self.assertTrue(json.loads(self.ap.read_text())["watch"]["pid"], output)
        self.assertTrue((self.data / "autopilot/watch.log").is_file(), output)

    def delegate_record(self, engine, model):
        self.run_record(
            units={"M0": {"tier": "T1", "tierWhy": "one owner"}},
            missions={"M0": {"id": "m0"}},
            engines={"delegate": {"engine": engine, "model": model}})
        self.write(self.data / "missions/m0/state.json",
                   {"id": "m0", "stage": "plan", "title": "saved note",
                    "branch": "lcars/m0"})
        (self.data / "missions/m0/prd.md").write_text(
            "# Saved note\n\n**Goal:** A saved note survives reopening the app.\n")

    def launch_delegate(self, engine, model):
        self.delegate_record(engine, model)
        minted = self.cli("delegate", "M0")
        self.assert_ok(minted)
        record = json.loads(self.ap.read_text())["delegates"]["d1"]
        lines = [line.strip() for line in minted.stdout.splitlines()
                 if line.strip().startswith("LCARS_ECH_AS=")]
        self.assertEqual(len(lines), 1, minted.stdout)
        result = subprocess.run(["bash", "-c", lines[0]], cwd=self.repo, env=self.env,
                                stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, timeout=10)
        self.assert_ok(result)
        calls = [json.loads(row) for row in self.workers.read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        call = calls[0]
        self.assertEqual(call["engine"], record["engine"])
        self.assertEqual(call["seat"], "d1")
        argv = call["argv"]
        self.assertEqual(argv[argv.index("--model") + 1], record["model"])
        self.assertEqual(record["model"], model)
        self.assertEqual(argv[0], "-p")
        self.assertEqual(argv[1], Path(record["briefPath"]).read_text().rstrip("\n"))
        directories = [argv[i + 1] for i, flag in enumerate(argv) if flag == "--add-dir"]
        self.assertIn(str(ROOT), directories)
        return argv

    def test_copilot_delegate_launch_line_runs_recorded_model_with_trust_and_skills(self):
        argv = self.launch_delegate("copilot", "claude-opus-5.5")
        self.assertIn("--allow-all-tools", argv)
        self.assertIn("--trust-folder", argv)

    def test_claude_delegate_launch_line_uses_native_scoped_flags(self):
        argv = self.launch_delegate("claude", "opus")
        self.assertIn("--add-dir", argv)
        self.assertNotIn("--allow-all-tools", argv)
        self.assertNotIn("--trust-folder", argv)
        self.assertNotIn("--allow-all-paths", argv)

    def test_invalid_engine_model_pair_refuses_before_minting_any_artifact(self):
        for engine, model in (("copilot", "opus"), ("claude", "claude-opus-5.5"),
                              ("claude", "gpt-6.1-sol"), ("copilot", "not-a-model")):
            with self.subTest(engine=engine, model=model):
                self.delegate_record(engine, model)
                original = self.ap.read_bytes()
                minted = self.cli("delegate", "M0")
                output = minted.stdout + minted.stderr
                self.assertNotEqual(minted.returncode, 0, output)
                self.assertIn("REFUSING to mint", output)
                self.assertIn(model, output)
                self.assertIn(engine, output)
                self.assertNotIn("MINTED:", output)
                self.assertEqual(self.ap.read_bytes(), original)
                self.assertFalse((self.data / "delegates/d1/BRIEF.md").exists())

    def test_engine_substitution_cannot_make_an_invalid_recorded_model_pair_valid(self):
        self.delegate_record("copilot", "sonnet")
        self.env["LCARS_COPILOT_BIN"] = str(self.root / "missing-copilot")
        original = self.ap.read_bytes()
        minted = self.cli("delegate", "M0")
        self.assertNotEqual(minted.returncode, 0, minted.stdout + minted.stderr)
        self.assertIn("REFUSING to mint", minted.stdout + minted.stderr)
        self.assertIn("copilot", minted.stdout + minted.stderr)
        self.assertIn("sonnet", minted.stdout + minted.stderr)
        self.assertEqual(self.ap.read_bytes(), original)
        self.assertFalse((self.data / "delegates/d1/BRIEF.md").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
