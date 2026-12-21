"""S425: run-owned reports, driven through init, heartbeat and standup CLIs."""
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote, urljoin, urlsplit
from urllib.request import urlopen

from clock_harness import guard_clock_suite


SOURCE = Path(__file__).resolve().parents[2]
ECH = SOURCE / "skills/lcars-eeh/ech.sh"
STANDUP = SOURCE / "skills/lcars-standup/standup.sh"
ENGINE_CALLS = []


def setUpModule():
    guard_clock_suite()


class RunReports(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        print(f"PATH SHIM: invocations={len(ENGINE_CALLS)} "
              f"with --model={sum('--model' in row for row in ENGINE_CALLS)}",
              flush=True)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lcars-s425-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "repo"
        subprocess.run(["git", "init", "-qb", "main", str(self.repo)], check=True)
        remote = self.root / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "remote", "add",
                        "origin", str(remote)], check=True)
        self.data = self.repo / ".git/lcars"
        self.save(self.data / "config.json", {
            "standup": "file", "testCommand": "true", "engine": "copilot",
            "workerBin": "copilot", "numberOne": False})
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.table = self.root / "crontab"
        self.table.write_text("# isolated test clock\n")
        self.workers = self.root / "engine-calls"
        for engine in ("claude", "copilot"):
            self.executable(engine, """#!/usr/bin/env python3
import json, os, sys
with open(os.environ['TEST_ENGINE_CALLS'], 'a') as out:
    out.write(json.dumps(sys.argv[1:]) + '\\n')
sys.exit(99)
""")
        self.executable("uname", "#!/bin/sh\nprintf 'Linux\\n'\n")
        self.executable("launchctl", "#!/bin/sh\nexit 97\n")
        self.executable("crontab", """#!/usr/bin/env python3
import os, pathlib, sys
table = pathlib.Path(os.environ['TEST_TABLE'])
if sys.argv[1:] == ['-l']: sys.stdout.buffer.write(table.read_bytes())
elif sys.argv[1:] == ['-']: table.write_bytes(sys.stdin.buffer.read())
else: sys.exit(97)
""")
        self.executable("gh", "#!/bin/sh\n[ \"$1 $2\" = 'auth status' ] && exit 0\nprintf '[]\\n'\n")
        clean = {k: v for k, v in os.environ.items()
                 if not k.startswith(("LCARS_", "CLAUDE", "COPILOT_"))}
        self.env = dict(
            clean, HOME=str(self.home), PATH=f"{self.bin}:{os.environ['PATH']}",
            LCARS_ECH_CWD=str(self.repo), LCARS_SELF_CMD="lcars-ech",
            LCARS_CRONTAB_BIN=str(self.bin / "crontab"),
            LCARS_LAUNCHCTL_BIN=str(self.bin / "launchctl"),
            LCARS_LAUNCHAGENTS_DIR=str(self.root / "redirected-agents"),
            LCARS_GH_BIN=str(self.bin / "gh"), LCARS_NOTIFY="true",
            LCARS_WORKER_BIN=str(self.bin / "copilot"),
            LCARS_COPILOT_BIN=str(self.bin / "copilot"),
            LCARS_CLAUDE_BIN=str(self.bin / "claude"),
            TEST_ENGINE_CALLS=str(self.workers), TEST_TABLE=str(self.table),
            LCARS_NOW="2026-12-19T00:00:00Z", LCARS_VERSION_CHECK="0",
            PYTHONDONTWRITEBYTECODE="1")
        self.order = self.root / "order.json"
        self.save(self.order, {"merge_policy": "wait", "ceiling_policy": "ask"})
        self.addCleanup(self.collect_workers)

    @staticmethod
    def save(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value) + "\n")

    def executable(self, name, body):
        path = self.bin / name
        path.write_text(body)
        path.chmod(0o755)
        return path

    def collect_workers(self):
        if self.workers.exists():
            ENGINE_CALLS.extend(json.loads(row) for row in self.workers.read_text().splitlines())

    def cli(self, *args):
        return subprocess.run(
            ["bash", str(ECH), *args], cwd=self.repo, env=self.env,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)

    def init(self, *args):
        return self.cli("init", "--spec", "spec.md", "--work-order", str(self.order), *args)

    def standup(self):
        result = subprocess.run(
            ["bash", str(STANDUP), "--run"], cwd=self.repo, env=self.env,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        self.assertIn(result.returncode, (0, 2), result.stdout + result.stderr)
        return (self.data / "standups/latest").resolve()

    def read(self, relative):
        return json.loads((self.data / relative).read_text())

    def publisher(self):
        binary = self.executable("artifact-test-adapter", """#!/usr/bin/env python3
import json, os, sys
with open(os.environ['TEST_PUBLISH_CALLS'], 'a') as out:
    out.write(json.dumps(sys.argv[1:]) + '\\n')
print('{"id":"test-report","url":"https://reports.example/test-report"}')
""")
        self.env["LCARS_ARTIFACT_BIN"] = str(binary)
        self.env["TEST_PUBLISH_CALLS"] = str(self.root / "publish-calls")
        return binary

    def seed_queue(self, scope=None):
        fixture = json.loads(
            (SOURCE / "tests/fixtures/s425-runway-publish-queue.json").read_text())
        self.assertEqual(len(fixture["entries"]), 35)
        self.assertEqual(sum(e["status"] == "pending" for e in fixture["entries"]), 32)
        entries = [e for e in fixture["entries"] if scope is None or e["scope"] == scope]
        for entry in entries:
            entry["standup"] = str(self.data / "standups" / entry["id"] / "index.html")
        self.save(self.data / "standups/publish-queue.json", {"entries": entries})
        return entries

    def test_01_successive_runs_own_distinct_targets_even_in_the_same_second(self):
        urls = []
        first_page = None
        for n in range(2):
            initialized = self.init("--force")
            self.assertEqual(initialized.returncode, 0,
                             initialized.stdout + initialized.stderr)
            self.assertNotIn("url", self.read("autopilot.json")["report"],
                             "the destination ledger, not an unused blank, owns URLs")
            snapshot = self.standup()
            self.assertIsNone(json.loads((snapshot / "standup.json").read_text())["previous"],
                              "a run's first report must not carry the previous run's history")
            receipt = json.loads((snapshot / "publish.json").read_text())
            self.assertEqual(receipt["status"], "published")
            urls.append(receipt["url"])
            if n == 0:
                first_page = Path(unquote(urlsplit(urls[0]).path)).read_bytes()
        self.assertNotEqual(urls[0], urls[1], "the second run must mint its own target")
        self.assertEqual(Path(unquote(urlsplit(urls[0]).path)).read_bytes(), first_page,
                         "the second run must not change the first run's report")
        destinations = self.read("standups/destinations.json")
        self.assertEqual(len(destinations), 2)
        self.assertEqual({saved["file"]["url"] for saved in destinations.values()}, set(urls))
        latest = self.standup()
        self.assertEqual(json.loads((latest / "publish.json").read_text())["url"], urls[1],
                         "snapshots within one run still update the same report")

    def assert_archived(self, entries, output):
        self.assertEqual(self.read("standups/publish-queue.json")["entries"], [])
        archives = list((self.data / "standups/publish-queue-archive").glob("*.json"))
        self.assertEqual(len(archives), 1)
        archived = json.loads(archives[0].read_text())
        self.assertEqual(archived["entries"], entries, "including every original reason")
        self.assertIn(f"archived {len(entries)}", output.lower())
        self.assertIn(str(archives[0]), output)
        listed = self.cli("publish-queue")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("0 waiting", listed.stdout)
        for entry in entries:
            self.assertNotIn(entry["id"], listed.stdout)

    def test_01_viewscreen_report_targets_are_also_run_owned(self):
        process = subprocess.Popen(
            [sys.executable, "-B", "-c",
             "import runpy, socket; socket.getfqdn = lambda name='': name or 'localhost'; "
             "runpy.run_module('lcars_serve', run_name='__main__')",
             "--repo-root", str(self.repo),
             "--port", "0", "--read-only"], cwd=self.repo,
            env=dict(self.env, PYTHONPATH=str(SOURCE / "web"), LCARS_SERVE_NO_OPEN="1",
                     LCARS_OWNER_WARM="0", LCARS_REMOTE_OVERLAY="0"),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True)
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stderr, selectors.EVENT_READ)
                self.assertTrue(selector.select(timeout=15), "daemon readiness announcement")
                announcement = process.stderr.readline()
            self.assertRegex(announcement, r"http://127\.0\.0\.1:\d+/")
            self.save(self.order, {
                "merge_policy": "wait", "ceiling_policy": "ask",
                "report": {"destination": "viewscreen", "required": True}})
            urls, pages = [], []
            for _ in range(2):
                initialized = self.init("--force")
                self.assertEqual(initialized.returncode, 0,
                                 initialized.stdout + initialized.stderr)
                self.standup()
                receipt = self.read("standups/latest/publish.json")
                self.assertEqual(receipt["status"], "published")
                urls.append(receipt["url"])
                with urlopen(urls[-1], timeout=5) as response:
                    pages.append(response.read())
            self.assertNotEqual(urls[0], urls[1])
            with urlopen(urls[0], timeout=5) as response:
                self.assertEqual(response.read(), pages[0])
            latest = self.standup()
            previous = json.loads((latest / "standup.json").read_text())["previousStandup"]["value"]
            with urlopen(urljoin(urls[1], previous), timeout=5) as response:
                self.assertEqual(response.read(), pages[1],
                                 "run targets must preserve relative snapshot links")
        finally:
            process.terminate()
            process.communicate(timeout=10)

    def test_02_force_init_archives_thirteen_entries_with_reasons(self):
        entries = self.seed_queue("run:1796581835")
        self.assertEqual(len(entries), 13)
        self.save(self.data / "autopilot.json", {
            "startedAt": 1796581835, "engine": "claude",
            "report": {"destination": "artifact", "required": False}})
        initialized = self.init("--force")
        self.assertEqual(initialized.returncode, 0, initialized.stdout + initialized.stderr)
        self.assert_archived(entries, initialized.stdout)

    def test_02_plain_init_archives_both_previous_scopes_from_the_copy(self):
        entries = self.seed_queue()
        initialized = self.init()
        self.assertEqual(initialized.returncode, 0, initialized.stdout + initialized.stderr)
        self.assert_archived(entries, initialized.stdout)

    def test_02_new_run_never_republishes_an_archived_runs_latest_snapshot(self):
        self.save(self.order, {
            "merge_policy": "wait", "ceiling_policy": "ask",
            "report": {"destination": "artifact", "required": False}})
        self.assertEqual(self.init("--engine", "claude").returncode, 0)
        self.env["LCARS_NOW"] = "2026-12-19T02:00:00Z"
        tick = self.cli("stalled")
        self.assertEqual(tick.returncode, 0, tick.stdout + tick.stderr)
        old_snapshot = (self.data / "standups/latest").resolve()
        old_receipt = (old_snapshot / "publish.json").read_bytes()
        self.publisher()
        restarted = self.init("--force", "--engine", "claude")
        self.assertEqual(restarted.returncode, 0, restarted.stdout + restarted.stderr)
        self.assertIn("archived 1", restarted.stdout)
        self.env["LCARS_NOW"] = "2026-12-19T02:01:00Z"
        tick = self.cli("stalled")
        self.assertEqual(tick.returncode, 0, tick.stdout + tick.stderr)
        self.assertFalse((self.root / "publish-calls").exists(),
                         "the new run must not publish the archived run's snapshot")
        self.assertEqual((old_snapshot / "publish.json").read_bytes(), old_receipt)
        self.assertEqual(self.read("standups/publish-queue.json")["entries"], [])
        self.env["LCARS_NOW"] = "2026-12-19T04:00:00Z"
        tick = self.cli("stalled")
        self.assertEqual(tick.returncode, 0, tick.stdout + tick.stderr)
        self.assertNotEqual((self.data / "standups/latest").resolve(), old_snapshot)
        self.assertEqual(len((self.root / "publish-calls").read_text().splitlines()), 1)

    def test_02_force_reset_can_replace_a_damaged_record_without_reusing_its_report(self):
        self.assertEqual(self.init().returncode, 0)
        first = self.standup()
        original = json.loads((first / "publish.json").read_text())["url"]
        (self.data / "autopilot.json").write_text("{damaged run record")
        reset = self.init("--force")
        self.assertEqual(reset.returncode, 0, reset.stdout + reset.stderr)
        self.assertIn("WARNING", reset.stderr)
        self.assertIn("previous run", reset.stderr)
        second = self.standup()
        current = json.loads((second / "publish.json").read_text())["url"]
        self.assertNotEqual(current, original)
        self.assertTrue(Path(unquote(urlsplit(original).path)).is_file())

    def test_03_required_artifact_refuses_at_init_with_reason_and_cure(self):
        self.save(self.order, {
            "merge_policy": "wait", "ceiling_policy": "ask",
            "report": {"destination": "artifact", "required": True}})
        for engine, reason in (("copilot", "Claude orchestrator"),
                               ("claude", "LCARS_ARTIFACT_BIN is unset")):
            with self.subTest(engine=engine):
                initialized = self.init("--engine", engine, "--force")
                self.assertNotEqual(initialized.returncode, 0, initialized.stdout)
                self.assertIn("artifact", initialized.stderr)
                self.assertIn(reason, initialized.stderr)
                self.assertIn("Cure:", initialized.stderr)
                self.assertIn("report.destination=file", initialized.stderr)
                self.assertFalse((self.data / "autopilot.json").exists())
                self.assertFalse((self.data / "standups").exists())
                self.assertEqual(self.table.read_text(), "# isolated test clock\n")

    def test_04_required_artifact_succeeds_when_its_existing_adapter_is_callable(self):
        self.save(self.order, {
            "merge_policy": "wait", "ceiling_policy": "ask",
            "report": {"destination": "artifact", "required": True}})
        binary = self.publisher()
        binary.chmod(0o644)
        for missing in (str(binary), str(self.root / "missing-adapter")):
            self.env["LCARS_ARTIFACT_BIN"] = missing
            refused = self.init("--engine", "claude")
            self.assertNotEqual(refused.returncode, 0, refused.stdout)
            self.assertIn("artifact", refused.stderr)
            self.assertIn("not executable", refused.stderr)
            self.assertIn("Cure:", refused.stderr)
        binary.chmod(0o755)
        self.env["LCARS_ARTIFACT_BIN"] = str(binary)
        initialized = self.init("--engine", "claude")
        self.assertEqual(initialized.returncode, 0, initialized.stdout + initialized.stderr)
        self.assertEqual(self.read("autopilot.json")["report"]["destination"], "artifact")
        self.assertFalse((self.root / "publish-calls").exists(),
                         "init checks callability without publishing a new artifact")

    def test_05_heartbeat_calls_reachable_publisher_and_records_url_without_queue(self):
        self.publisher()
        self.save(self.order, {
            "merge_policy": "wait", "ceiling_policy": "ask",
            "report": {"destination": "artifact", "required": True}})
        initialized = self.init("--engine", "claude")
        self.assertEqual(initialized.returncode, 0, initialized.stdout + initialized.stderr)
        self.env["LCARS_NOW"] = "2026-12-19T02:00:00Z"
        tick = self.cli("stalled")
        self.assertEqual(tick.returncode, 0, tick.stdout + tick.stderr)
        receipt = self.read("standups/latest/publish.json")
        self.assertEqual((receipt["status"], receipt["url"]),
                         ("published", "https://reports.example/test-report"))
        ledger = self.read("standups/destinations.json")
        self.assertEqual(ledger["run:1797638400"]["artifact"]["url"], receipt["url"])
        self.assertIn(receipt["url"], tick.stdout)
        self.assertFalse((self.data / "standups/publish-queue.json").exists())
        self.assertEqual(len((self.root / "publish-calls").read_text().splitlines()), 1)

    def test_05_reachable_publisher_drains_the_previously_queued_snapshot_on_tick(self):
        self.save(self.order, {
            "merge_policy": "wait", "ceiling_policy": "ask",
            "report": {"destination": "artifact", "required": False}})
        initialized = self.init("--engine", "claude")
        self.assertEqual(initialized.returncode, 0, initialized.stdout + initialized.stderr)
        self.env["LCARS_NOW"] = "2026-12-19T02:00:00Z"
        queued = self.cli("stalled")
        self.assertEqual(queued.returncode, 0, queued.stdout + queued.stderr)
        snapshot = (self.data / "standups/latest").resolve()
        self.assertEqual(len(self.read("standups/publish-queue.json")["entries"]), 1)
        self.publisher()
        self.env["LCARS_NOW"] = "2026-12-19T02:01:00Z"
        published = self.cli("stalled")
        self.assertEqual(published.returncode, 0, published.stdout + published.stderr)
        self.assertEqual((self.data / "standups/latest").resolve(), snapshot)
        receipt = self.read("standups/latest/publish.json")
        self.assertEqual(receipt["status"], "published")
        self.assertEqual(receipt["url"], "https://reports.example/test-report")
        entries = self.read("standups/publish-queue.json")["entries"]
        self.assertEqual([e["status"] for e in entries], ["published"])
        again = self.cli("stalled")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertEqual(len((self.root / "publish-calls").read_text().splitlines()), 1)

    def test_06_unreachable_heartbeat_queues_once_per_snapshot_not_per_tick(self):
        self.save(self.order, {
            "merge_policy": "wait", "ceiling_policy": "ask",
            "report": {"destination": "artifact", "required": False}})
        initialized = self.init("--engine", "claude")
        self.assertEqual(initialized.returncode, 0, initialized.stdout + initialized.stderr)
        for at, count in (("02:00", 1), ("02:01", 1), ("04:00", 2), ("04:01", 2)):
            self.env["LCARS_NOW"] = f"2026-12-19T{at}:00Z"
            tick = self.cli("stalled")
            self.assertEqual(tick.returncode, 0, tick.stdout + tick.stderr)
            entries = self.read("standups/publish-queue.json")["entries"]
            self.assertEqual(len(entries), count)
            self.assertEqual(len({entry["id"] for entry in entries}), count)
            self.assertTrue(all(entry["scope"] == "run:1797638400" for entry in entries))

    def test_07_retention_prunes_only_unprotected_snapshots_in_a_six_hundred_tree(self):
        seed = self.standup()
        template = json.loads((seed / "standup.json").read_text())
        standups = self.data / "standups"
        fixtures = []
        for n in range(600):
            name = (datetime(2026, 12, 1) + timedelta(minutes=n)).strftime(
                "%Y%m%dT%H%M%S.000000Z")
            directory = standups / name
            directory.mkdir()
            self.save(directory / "standup.json", template)
            (directory / "index.html").write_text(f"snapshot {n}")
            fixtures.append(directory)
        failed_render = standups / "19981231T235959.000000Z"
        self.save(failed_render / "standup.json", template)
        config = self.read("config.json")
        config["standupRetention"] = 7
        self.save(self.data / "config.json", config)
        entries = self.seed_queue("run:1796581835")[:2]
        for entry, n in zip(entries, (3, 23)):
            entry.update(id=fixtures[n].name, standup=str(fixtures[n] / "index.html"))
        published = dict(entries[0], id=fixtures[31].name,
                         standup=str(fixtures[31] / "index.html"), status="published")
        self.save(standups / "publish-queue.json", {"entries": [*entries, published]})
        archived = dict(entries[0], id=fixtures[45].name,
                        standup=str(fixtures[45] / "index.html"))
        self.save(standups / "publish-queue-archive/old-run.json", {"entries": [archived]})
        pinned = standups / "runs/old"
        pinned.parent.mkdir(exist_ok=True)
        pinned.symlink_to(Path("..") / fixtures[122].name)
        self.save(standups / "destinations.json", {
            "run:old-file": {"file": {"id": "old-file",
                "url": (fixtures[120] / "index.html").as_uri()}},
            "run:old-http": {"viewscreen": {"id": "old-http",
                "url": "http://localhost:1234/standup/" + fixtures[121].name + "/index.html"}},
            "run:old-pointer": {"file": {"id": "old-pointer",
                "url": (pinned / "index.html").as_uri()}},
        })
        untouched = [standups / "notes/keep.txt", standups / "README.txt",
                     standups / "19990101T000000.000000Z/incomplete.txt",
                     self.root / "outside/sentinel.txt"]
        for path in untouched:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("not a standup snapshot\n")
        (standups / "outside-link").symlink_to(self.root / "outside", target_is_directory=True)
        before_queue = (standups / "publish-queue.json").read_bytes()
        before_archive = (standups / "publish-queue-archive/old-run.json").read_bytes()
        latest = self.standup()
        expected = {p.name for p in fixtures[-5:]} | {
            seed.name, latest.name, *(fixtures[n].name for n in (3, 23, 45, 120, 121, 122))}
        actual = {p.name for p in standups.iterdir()
                  if not p.is_symlink() and (p / "standup.json").is_file()}
        self.assertEqual(actual, expected)
        self.assertFalse(fixtures[31].exists(), "published queue entries are not pending pins")
        self.assertFalse(failed_render.exists(), "failed renders must not accumulate forever")
        for path in untouched:
            self.assertEqual(path.read_text(), "not a standup snapshot\n")
        self.assertTrue((standups / "outside-link").is_symlink())
        self.assertEqual((standups / "publish-queue.json").read_bytes(), before_queue)
        self.assertEqual((standups / "publish-queue-archive/old-run.json").read_bytes(),
                         before_archive)

    def test_07_previous_snapshot_lookup_does_not_parse_the_entire_history(self):
        baseline = self.standup()
        for n in range(600):
            name = (datetime(2099, 1, 1) + timedelta(minutes=n)).strftime(
                "%Y%m%dT%H%M%S.000000Z")
            directory = self.data / "standups" / name
            directory.mkdir()
            (directory / "standup.json").write_text("{unrelated old snapshot is unreadable}")
            (directory / "index.html").write_text("unrelated history")
        latest = self.standup()
        document = json.loads((latest / "standup.json").read_text())
        self.assertEqual(document["previous"],
                         baseline.relative_to(self.data).as_posix() + "/standup.json")

    def test_08_publish_queue_lists_each_run_under_its_own_scope_heading(self):
        entries = self.seed_queue()
        listing = self.cli("publish-queue", "list")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertIn("32 waiting", listing.stdout)
        current_scope = None
        seen = {}
        for line in listing.stdout.splitlines():
            if line.startswith("  scope="):
                current_scope = line.split()[0].removeprefix("scope=")
                seen[current_scope] = []
            elif "\tmission=" in line:
                scope = next(part.removeprefix("scope=") for part in line.split("\t")
                             if part.startswith("scope="))
                self.assertEqual(current_scope, scope,
                                 "a row must never appear under a different run's heading")
                seen[current_scope].append(line.strip().split("\t")[0])
        self.assertEqual(set(seen), {"run:1796581835", "run:1797625695"})
        for scope, ids in seen.items():
            self.assertEqual(set(ids), {entry["id"] for entry in entries
                                       if entry["scope"] == scope
                                       and entry["status"] == "pending"})

    def test_09_status_shows_only_the_current_runs_recorded_report(self):
        urls = []
        for _ in range(2):
            initialized = self.init("--force")
            self.assertEqual(initialized.returncode, 0,
                             initialized.stdout + initialized.stderr)
            self.standup()
            urls.append(self.read("standups/latest/publish.json")["url"])
            scope = "run:" + str(self.read("autopilot.json")["startedAt"])
            status = self.cli("status")
            self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
            self.assertIn(f"scope={scope}", status.stdout)
            self.assertIn("destination=file", status.stdout)
            self.assertIn("published", status.stdout)
            self.assertIn(urls[-1], status.stdout)
            for older_url in urls[:-1]:
                self.assertNotIn(older_url, status.stdout)

        # Known-good control: old published reports do not publish the new run.
        self.assertEqual(self.init("--force").returncode, 0)
        scope = "run:" + str(self.read("autopilot.json")["startedAt"])
        status = self.cli("status")
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        self.assertIn(f"scope={scope}", status.stdout)
        self.assertIn("destination=file", status.stdout)
        self.assertIn("not published yet", status.stdout)
        for url in urls:
            self.assertNotIn(url, status.stdout)

    def test_10_empty_publish_queue_identifies_the_current_runs_report(self):
        urls = []
        for _ in range(2):
            initialized = self.init("--force")
            self.assertEqual(initialized.returncode, 0,
                             initialized.stdout + initialized.stderr)
            self.standup()
            urls.append(self.read("standups/latest/publish.json")["url"])
            scope = "run:" + str(self.read("autopilot.json")["startedAt"])
            listing = self.cli("publish-queue", "list")
            self.assertEqual(listing.returncode, 0, listing.stderr)
            self.assertIn("0 waiting", listing.stdout)
            self.assertIn(f"scope={scope}", listing.stdout)
            self.assertIn("destination=file", listing.stdout)
            self.assertIn("published", listing.stdout)
            self.assertIn(urls[-1], listing.stdout)
            for older_url in urls[:-1]:
                self.assertNotIn(older_url, listing.stdout)

        # Known-good control: an empty queue is not proof of publication.
        self.assertEqual(self.init("--force").returncode, 0)
        scope = "run:" + str(self.read("autopilot.json")["startedAt"])
        listing = self.cli("publish-queue", "list")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertIn("0 waiting", listing.stdout)
        self.assertIn(f"scope={scope}", listing.stdout)
        self.assertIn("destination=file", listing.stdout)
        self.assertIn("not published yet", listing.stdout)
        for url in urls:
            self.assertNotIn(url, listing.stdout)

    def test_clock_guard_can_be_redirected_without_reading_live_scheduler_state(self):
        import clock_safety
        environment = {
            "LCARS_CLOCK_GUARD_HOME": str(self.home),
            "LCARS_CLOCK_GUARD_CRONTAB_BIN": str(self.bin / "crontab"),
            "TEST_TABLE": str(self.table)}
        with patch.dict(os.environ, environment), \
                patch.object(clock_safety.pwd, "getpwuid",
                             side_effect=AssertionError("real home lookup forbidden")), \
                patch.object(clock_safety.shutil, "which",
                             side_effect=AssertionError("real scheduler lookup forbidden")):
            snapshot = clock_safety.real_clocks()
        self.assertEqual(snapshot["agents"], ("absent", {}))
        self.assertEqual(snapshot["crontab"], (0, b"# isolated test clock\n", b""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
