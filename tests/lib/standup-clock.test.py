"""Reporting obligations at the ECH CLI, with no engines or remote publishers."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime
from urllib.parse import unquote, urlsplit

from clock_harness import guard_clock_suite


SOURCE = Path(__file__).resolve().parents[2]
ECH = SOURCE / "skills/lcars-eeh/ech.sh"


def setUpModule():
    guard_clock_suite()


class Clock(unittest.TestCase):
    def setUp(self):
        scratch = Path(os.environ.get("LCARS_S402_ARTIFACTS", ".test-artifacts"))
        scratch.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=scratch, prefix="clock-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "repo"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.data = self.repo / ".git/lcars"
        self.data.mkdir()
        (self.data / "config.json").write_text(json.dumps({
            "standup": "file", "testCommand": "true", "engine": "copilot",
            "workerBin": "copilot", "numberOne": False}))
        self.table = self.root / "table"
        self.table.write_bytes(b"# captain\nMAILTO=captain\n\n5 * * * * echo untouched\n\n")
        self.cron_calls = self.root / "cron-calls"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.agents = self.root / "redirected-agents"
        self.launch_calls = self.root / "launch-calls"
        uname = self.bin / "uname"
        uname.write_text("#!/bin/sh\nprintf '%s\\n' \"$CLOCK_OS\"\n")
        uname.chmod(0o755)
        launchctl = self.bin / "launchctl"
        launchctl.write_text("""#!/usr/bin/env python3
import json, os, pathlib, plistlib, sys
args = sys.argv[1:]
with open(os.environ['CLOCK_LAUNCH_CALLS'], 'a') as out:
    out.write(json.dumps(args) + '\\n')
if os.environ.get('CLOCK_LAUNCH_UNAVAILABLE') == '1':
    print('launchctl unavailable (recording test shim)', file=sys.stderr)
    sys.exit(127)
loaded = pathlib.Path(os.environ['CLOCK_LOADED'])
loaded.mkdir(exist_ok=True)
if args[0] == 'bootstrap':
    label = plistlib.loads(pathlib.Path(args[2]).read_bytes())['Label']
    state = loaded / label
    if state.exists(): sys.exit(1)
    state.write_text(args[2])
elif args[0] in ('print', 'bootout'):
    state = loaded / args[1].rsplit('/', 1)[-1]
    if not state.exists(): sys.exit(1)
    if args[0] == 'bootout': state.unlink()
    else: print('state = waiting')
else:
    sys.exit(97)
""")
        launchctl.chmod(0o755)
        cron = self.bin / "crontab"
        cron.write_text(
            "#!/usr/bin/env python3\nimport os, pathlib, sys\n"
            "p=pathlib.Path(os.environ['CLOCK_TABLE'])\n"
            "with open(os.environ['CLOCK_CRON_CALLS'], 'a') as f: f.write(repr(sys.argv[1:])+'\\n')\n"
            "if sys.argv[1:]==['-l']: sys.stdout.buffer.write(p.read_bytes())\n"
            "elif sys.argv[1:]==['-']: p.write_bytes(sys.stdin.buffer.read())\n"
            "else: sys.exit(97)\n")
        cron.chmod(0o755)
        notify = self.bin / "notify"
        notify.write_text(
            "#!/usr/bin/env python3\nimport os, json, sys\n"
            "with open(os.environ['CLOCK_NOTIFICATIONS'], 'a') as f: f.write(json.dumps(sys.argv[1:])+'\\n')\n")
        notify.chmod(0o755)
        deny = self.bin / "deny-engine"
        deny.write_text("#!/bin/sh\necho 'ENGINE INVOCATION FORBIDDEN' >&2\nexit 99\n")
        deny.chmod(0o755)
        gh = self.bin / "gh"
        gh.write_text("#!/bin/sh\n[ \"$1 $2\" = 'auth status' ] && exit 0\nprintf '[]\\n'\n")
        gh.chmod(0o755)
        self.notifications = self.root / "notifications"
        self.env = dict(
            os.environ, HOME=str(self.home), PATH=f"{self.bin}:{os.environ['PATH']}",
            LCARS_ECH_CWD=str(self.repo), LCARS_SELF_CMD="lcars-ech",
            LCARS_LAUNCHCTL_BIN=str(launchctl), LCARS_LAUNCHAGENTS_DIR=str(self.agents),
            CLOCK_LAUNCH_CALLS=str(self.launch_calls), CLOCK_LOADED=str(self.root / "loaded"),
            CLOCK_OS=os.uname().sysname, CLOCK_LAUNCH_UNAVAILABLE="0",
            LCARS_CRONTAB_BIN=str(cron), CLOCK_TABLE=str(self.table),
            CLOCK_CRON_CALLS=str(self.cron_calls), LCARS_NOTIFY=str(notify),
            CLOCK_NOTIFICATIONS=str(self.notifications), LCARS_GH_BIN=str(gh),
            LCARS_WORKER_BIN=str(deny), LCARS_COPILOT_BIN=str(deny),
            LCARS_CLAUDE_BIN=str(deny), COPILOT_ALLOW_ALL="true",
            LCARS_NOW="2026-12-12T00:00:00Z", PYTHONDONTWRITEBYTECODE="1")
        self.order = self.root / "order.json"
        self.order.write_text(json.dumps({"merge_policy": "wait"}))

    def cli(self, *args):
        return subprocess.run(
            ["bash", str(ECH), *args], cwd=self.repo, env=self.env,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)

    def install_line(self):
        with self.table.open("a") as out:
            out.write(f"17 * * * * true # LCARS-ECH {self.repo}\n")

    def run_record(self, **fields):
        record = {"startedAt": 1796940000, "drivers": {}, "scope": [],
                  "report": {"destination": "file"}, **fields}
        (self.data / "autopilot.json").write_text(json.dumps(record))

    def render(self, at):
        result = subprocess.run(
            ["bash", str(SOURCE / "skills/lcars-standup/standup.sh"), "--run"],
            cwd=self.repo, env=dict(self.env, LCARS_WAIT_NOW=str(
                datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp())),
            capture_output=True, text=True, timeout=15)
        self.assertIn(result.returncode, (0, 2), result.stdout + result.stderr)

    def snapshots(self):
        return sorted((p for p in (self.data / "standups").glob("*/standup.json")
                       if not p.parent.is_symlink()),
                      key=lambda p: p.parent.name) if (self.data / "standups").exists() else []

    def test_01_init_refuses_without_clock(self):
        result = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("heartbeat install", result.stdout + result.stderr)
        self.assertFalse((self.data / "autopilot.json").exists())

    def test_02_install_before_init_then_init_proceeds(self):
        remote = self.root / "remote"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "remote", "add",
                        "origin", str(remote)], check=True)
        installed = self.cli("heartbeat", "install")
        self.assertEqual(installed.returncode, 0, installed.stdout + installed.stderr)
        result = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads((self.data / "autopilot.json").read_text())["spec"],
                         "spec.md")

    def test_03_stalled_renders_at_125_minutes_but_not_45(self):
        self.run_record()
        self.render("2026-12-11T21:55:00Z")
        before = len(self.snapshots())
        result = self.cli("stalled")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.snapshots()), before + 1)
        self.env["LCARS_NOW"] = "2026-12-12T00:45:00Z"
        result = self.cli("stalled")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.snapshots()), before + 1)

    def test_04_overdue_is_named_in_output_and_notification_with_cure(self):
        self.run_record()
        self.render("2026-12-11T21:55:00Z")
        result = self.cli("stalled")
        self.assertIn("standup is 5 minutes overdue", result.stdout)
        self.assertIn("lcars standup --run", result.stdout)
        payload = self.notifications.read_text() if self.notifications.exists() else ""
        self.assertIn("standup is 5 minutes overdue", payload)
        self.assertIn("lcars standup --run", payload)

    def test_05_two_concurrent_heartbeats_render_once(self):
        self.run_record()
        self.render("2026-12-11T21:55:00Z")
        before = len(self.snapshots())
        processes = [subprocess.Popen(
            ["bash", str(ECH), "stalled"], cwd=self.repo, env=self.env,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            for _ in range(2)]
        for process in processes:
            stdout, stderr = process.communicate(timeout=30)
            self.assertEqual(process.returncode, 0, stdout + stderr)
        self.assertEqual(len(self.snapshots()), before + 1)

    def test_06_recorded_four_hours_and_default_two_hours(self):
        self.run_record(cadence="4 hours")
        self.render("2026-12-11T21:55:00Z")
        self.cli("stalled")
        self.assertEqual(len(self.snapshots()), 1)
        self.env["LCARS_NOW"] = "2026-12-12T02:00:00Z"
        self.cli("stalled")
        self.assertEqual(len(self.snapshots()), 2)

    def test_06_init_records_work_order_cadence_or_default(self):
        self.install_line()
        for fields, expected in (({"cadence": "4 hours"}, "4 hours"), ({}, "2 hours")):
            self.order.write_text(json.dumps({"merge_policy": "wait", **fields}))
            self.cli("init", "--force", "--spec", "spec.md", "--work-order", str(self.order))
            record = json.loads((self.data / "autopilot.json").read_text())
            self.assertEqual(record.get("cadence"), expected)

    def test_07_install_is_noop_twice_remove_preserves_untagged_bytes(self):
        # Force the portable fallback even on a Mac with launchctl installed.
        self.env["CLOCK_LAUNCH_UNAVAILABLE"] = "1"
        original = (b"# captain\r\nMAILTO=captain\n\n5 * * * * echo untouched\n"
                    + f"17 * * * * true # LCARS-ECH {self.repo}-sibling\n\n\n".encode())
        self.table.write_bytes(original)
        self.run_record()
        first = self.cli("heartbeat", "install")
        self.assertEqual(first.returncode, 0, first.stderr)
        installed = self.table.read_bytes()
        receipt = self.data / "autopilot/heartbeat-clock.json"
        recorded = receipt.read_bytes()
        self.assertEqual(json.loads(recorded)["backend"], "crontab")
        second = self.cli("heartbeat", "install")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self.table.read_bytes(), installed)
        self.assertEqual(receipt.read_bytes(), recorded)
        owned = [line for line in self.table.read_text().splitlines()
                 if line.endswith(f"# LCARS-ECH {self.repo}")]
        self.assertEqual(len(owned), 1)
        self.assertEqual(self.cron_calls.read_text().splitlines().count("['-']"), 1)
        removed = self.cli("heartbeat", "remove")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertEqual(self.table.read_bytes(), original)
        self.assertFalse(receipt.exists())

    def test_07_launchagent_install_is_noop_twice_remove_preserves_other_agent(self):
        self.env["CLOCK_OS"] = "Darwin"
        original = self.table.read_bytes()
        sibling = self.root / "other-repo"
        subprocess.run(["git", "init", "-q", str(sibling)], check=True)
        other = subprocess.run(
            ["bash", str(ECH), "heartbeat", "install"], cwd=sibling,
            env=dict(self.env, LCARS_ECH_CWD=str(sibling)), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=30)
        self.assertEqual(other.returncode, 0, other.stdout + other.stderr)
        sibling_agents = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                          for p in self.agents.glob("*.plist")}
        self.assertEqual(len(sibling_agents), 1)
        loaded = self.root / "loaded"
        sibling_loaded = {p.name: p.read_bytes() for p in loaded.iterdir()}
        first = self.cli("heartbeat", "install")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        installed = {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                     for p in self.agents.glob("*.plist")}
        self.assertEqual(len(installed), 2)
        receipt = self.data / "autopilot/heartbeat-clock.json"
        recorded = receipt.read_bytes()
        self.assertEqual(json.loads(recorded)["backend"], "launchagent")
        second = self.cli("heartbeat", "install")
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual({p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                          for p in self.agents.glob("*.plist")}, installed)
        self.assertEqual(receipt.read_bytes(), recorded)
        calls = [json.loads(row) for row in self.launch_calls.read_text().splitlines()]
        self.assertEqual(sum(call[0] == "bootstrap" for call in calls), 2)
        removed = self.cli("heartbeat", "remove")
        self.assertEqual(removed.returncode, 0, removed.stdout + removed.stderr)
        self.assertEqual({p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                          for p in self.agents.glob("*.plist")}, sibling_agents)
        self.assertEqual({p.name: p.read_bytes() for p in loaded.iterdir()}, sibling_loaded)
        self.assertFalse(receipt.exists())
        self.assertEqual(self.table.read_bytes(), original)
        self.assertFalse(self.cron_calls.exists())

    def test_08_thirty_minute_order_arms_same_line_and_renders_each_half_hour(self):
        self.assertEqual(self.cli("heartbeat", "install").returncode, 0)
        self.order.write_text(json.dumps({"merge_policy": "wait", "cadence": "30 minutes"}))
        self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        owned = [line for line in self.table.read_text().splitlines()
                 if line.endswith(f"# LCARS-ECH {self.repo}")]
        self.assertEqual(len(owned), 1)
        self.assertTrue(owned[0].startswith("17,47 * * * * "), owned)
        self.render("2026-12-12T00:00:00Z")
        for at, expected in (("00:29", 1), ("00:30", 2), ("01:00", 3)):
            self.env["LCARS_NOW"] = f"2026-12-12T{at}:00Z"
            result = self.cli("stalled")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(self.snapshots()), expected)

    def test_09_automatic_publish_updates_same_declared_file_target(self):
        self.run_record()
        self.render("2026-12-11T21:55:00Z")
        # A run's explicit destination, not a later repo preference, owns this job.
        config = json.loads((self.data / "config.json").read_text())
        config["standup"] = "off"
        (self.data / "config.json").write_text(json.dumps(config))
        urls = []
        pages = []
        for at in ("00:00", "02:00"):
            self.env["LCARS_NOW"] = f"2026-12-12T{at}:00Z"
            result = self.cli("stalled")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            receipt = self.data / "standups/latest/publish.json"
            self.assertTrue(receipt.is_file(), result.stdout + result.stderr)
            published = json.loads(receipt.read_text())
            self.assertEqual((published["destination"], published["status"]),
                             ("file", "published"))
            urls.append(published["url"])
            pages.append((self.data / "standups/latest/index.html").read_bytes())
        self.assertEqual(urls[0], urls[1])
        target = Path(unquote(urlsplit(urls[-1]).path))
        self.assertEqual(target.read_bytes(), pages[-1])
        self.assertNotEqual(pages[0], pages[1])
        ledger = json.loads((self.data / "standups/destinations.json").read_text())
        self.assertEqual(len(ledger), 1)
        self.assertEqual(set(next(iter(ledger.values()))), {"file"})

    def test_10_gist_and_required_pictures_refuse_before_run_opens(self):
        self.install_line()
        self.order.write_text(json.dumps({
            "merge_policy": "wait",
            "report": {"destination": "gist", "pictures": True, "required": True}}))
        before = self.table.read_bytes()
        result = self.cli("init", "--spec", "spec.md", "--work-order", str(self.order))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("gist", result.stderr.lower())
        self.assertIn("pictures", result.stderr.lower())
        self.assertFalse((self.data / "autopilot.json").exists())
        self.assertEqual(self.table.read_bytes(), before)
        self.assertFalse((self.data / "standups").exists())

    def test_11_done_waits_for_required_publication_then_ends_permission(self):
        order = {"id": "this-job", "schema": "lcars-work-order-v1", "merge_policy": "wait",
                 "fields": {"report": {"destination": "file", "required": True}}}
        self.run_record(scope=["M0"], missions={"M0": {"id": "m"}},
                        report={"destination": "file", "required": True}, workOrder=order)
        mission = self.data / "missions/m"
        mission.mkdir(parents=True)
        (mission / "state.json").write_text(json.dumps({"id": "m", "stage": "done"}))
        result = self.cli("next")
        self.assertNotIn("NEXT: done", result.stdout)
        self.assertIn("published standup", result.stdout + result.stderr)
        self.assertIn("lcars standup --run", result.stdout + result.stderr)
        self.assertNotIn("endedAt", json.loads(
            (self.data / "autopilot.json").read_text())["workOrder"])
        self.render("2026-12-12T00:00:00Z")
        result = self.cli("next")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("NEXT: done", result.stdout)
        self.assertIn("endedAt", json.loads(
            (self.data / "autopilot.json").read_text())["workOrder"])

    def test_failed_publication_is_loud_and_retry_does_not_render_again(self):
        self.run_record()
        self.render("2026-12-11T21:55:00Z")
        ledger = self.data / "standups/destinations.json"
        ledger.unlink()
        ledger.mkdir()
        before = len(self.snapshots())
        failed = self.cli("stalled")
        self.assertNotEqual(failed.returncode, 0, failed.stdout + failed.stderr)
        self.assertIn("published standup", failed.stdout + failed.stderr)
        ledger.rmdir()
        self.env["LCARS_NOW"] = "2026-12-12T00:01:00Z"
        retried = self.cli("stalled")
        self.assertEqual(retried.returncode, 0, retried.stdout + retried.stderr)
        self.assertEqual(len(self.snapshots()), before + 1)
        self.assertEqual(json.loads(
            (self.data / "standups/latest/publish.json").read_text())["status"],
            "published")

    def test_invalid_cadence_cannot_claim_clock_installation(self):
        self.run_record(cadence="whenever")
        original = self.table.read_bytes()
        result = self.cli("heartbeat", "install")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("cadence", result.stderr)
        self.assertEqual(self.table.read_bytes(), original)
        calls = self.cron_calls.read_text() if self.cron_calls.exists() else ""
        self.assertNotIn("['-']", calls)

    def test_12_twelve_hour_walkaway_renders_six_not_one_or_twelve(self):
        started = int(datetime.fromisoformat("2026-12-12T00:00:00+00:00").timestamp())
        self.run_record(startedAt=started)
        for hour in range(1, 13):
            self.env["LCARS_NOW"] = f"2026-12-12T{hour:02}:00:00Z"
            result = self.cli("stalled")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(len(self.snapshots()), hour // 2, result.stdout)
            print(f"WALKAWAY hour={hour:02} standups={len(self.snapshots())}", flush=True)
        self.assertEqual(len(self.snapshots()), 6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
