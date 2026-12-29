"""Public standup, configuration and daemon controls, including default mutations."""
import json
import ast
import base64
import pty
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule
import re
import selectors
import sys
from urllib.error import HTTPError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(os.environ.get("LCARS_PUBLISH_SOURCE", ROOT))


class Publish(unittest.TestCase):
    def setUp(self):
        scratch = Path(os.environ.get("TMPDIR", ROOT / ".s393/tmp"))
        scratch.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=scratch, prefix="publish-")
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.data = self.repo / ".git/lcars"
        self.data.mkdir()
        self.config = self.data / "config.json"
        self.save(self.config, {"lcarsVersion": "2026.12.4", "workerBin": "copilot",
                                "model": "gpt-5.3-codex", "custom": {"keep": True}})
        self.save(self.data / "missions/main/state.json",
                  {"id": "main", "title": "Recorded goal", "stage": "implement",
                   "type": "feature"})
        (self.data / "missions/main/prd.md").write_text("# Recorded goal\n")
        self.calls = self.repo / "calls.jsonl"
        gh = self.repo / "gh"
        gh.write_text("""#!/usr/bin/env python3
import json, os, sys
with open(os.environ["PUBLISH_CALLS"], "a") as out:
    out.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1:3] == ["label", "list"]: print("[]")
elif sys.argv[1:3] == ["gist", "create"]:
    if os.environ.get("PUBLISH_OLD_GH") == "1" and "--private" in sys.argv:
        print("unknown flag: --private", file=sys.stderr)
        sys.exit(1)
    assert "--private" in sys.argv or os.environ.get("PUBLISH_OLD_GH") == "1"
    files = {os.path.basename(p): {"content": open(p).read()}
             for p in sys.argv[3:] if os.path.isfile(p)}
    with open(os.environ["PUBLISH_REMOTE"], "w") as out: json.dump(files, out)
    print("https://gist.github.com/captain/abcdef123456")
elif sys.argv[1:3] == ["api", "gists/abcdef123456"]:
    if "PATCH" in sys.argv:
        payload = json.load(open(sys.argv[sys.argv.index("--input") + 1]))
        files = json.load(open(os.environ["PUBLISH_REMOTE"]))
        files.update(payload["files"])
        with open(os.environ["PUBLISH_REMOTE"], "w") as out: json.dump(files, out)
    print(json.dumps({"public": os.environ.get("PUBLISH_PUBLIC") == "1"}))
elif sys.argv[1] in ("create", "update"):
    print('{"id": "artifact-one", "url": "https://artifacts.example/one"}')
elif sys.argv[1:] == ["--version"]: print("engine test")
""")
        gh.chmod(0o755)
        self.env = dict(os.environ, LCARS_GH_BIN=str(gh), LCARS_COPILOT_BIN=str(gh),
                        LCARS_CLAUDE_BIN=str(gh), LCARS_INIT_SKIP_PROBE="1",
                        LCARS_VERSION_CHECK="0", PUBLISH_CALLS=str(self.calls),
                        PUBLISH_REMOTE=str(self.repo / "remote.json"),
                        PYTHONDONTWRITEBYTECODE="1")

    @staticmethod
    def save(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value) + "\n")

    def cli(self, skill, *args):
        script = {"standup": "standup.sh", "update": "update.sh", "init": "init.sh"}[skill]
        return subprocess.run(
            ["bash", str(SOURCE / "skills" / ("lcars-" + skill) / script), *args],
            cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL,
            text=True, capture_output=True, timeout=60)

    def configure(self, destination):
        config = json.loads(self.config.read_text())
        config["standup"] = destination
        self.save(self.config, config)

    def artifact_stub(self, stdout="https://reports.example/run-438", status=0, stderr=""):
        publisher = self.repo / "artifact-stub"
        publisher.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, pathlib, sys\n"
            "page = pathlib.Path(sys.argv[-1])\n"
            "root = pathlib.Path(os.environ['PUBLISH_CALLS']).parent\n"
            "(root / 'publisher-args.json').write_text(json.dumps(sys.argv[1:]))\n"
            "(root / 'publisher-received.html').write_bytes(page.read_bytes())\n"
            f"print({stdout!r})\n"
            f"print({stderr!r}, file=sys.stderr)\n"
            f"sys.exit({status})\n")
        publisher.chmod(0o755)
        self.env["LCARS_ARTIFACT_BIN"] = str(publisher)
        self.configure("artifact")
        self.save(self.data / "autopilot.json",
                  {"startedAt": 438, "engine": "claude",
                   "report": {"destination": "artifact"}})
        # S475: an artifact destination with NO registered drainer now
        # downgrades to file and queues nothing — a queue nobody drains is not
        # a report. These cases are about an ATTENDED run's publish path, so
        # the run declares its drainer exactly as a live orchestrator does with
        # `lcars-ech publish-queue attend <who>`.
        self.save(self.data / "standups/drainer.json",
                  {"who": "suite-orchestrator", "scope": "run:438",
                   "registeredAt": "2026-12-12T00:00:00Z",
                   # S475 fix round 1, D3: a registration is a LEASE and an
                   # expired one reads as NO drainer, so the working `file`
                   # fallback comes back. These cases are about an attended
                   # run's OUTBOX, not about the lease, so the suite's drainer
                   # holds a deliberately long one. The lease itself is
                   # measured in tests/lib/standup-drainer.test.py.
                   "leaseSeconds": 3600, "expiresAt": "2099-01-01T00:00:00Z"})

    def test_artifact_url_stdout_is_recorded_against_the_run(self):
        self.artifact_stub()
        result = self.cli("standup", "--run")
        self.assertEqual(result.returncode, 0, result.stderr)
        received = self.repo / "publisher-received.html"
        self.assertTrue(received.is_file(), "publisher must actually be reached")
        url = "https://reports.example/run-438"
        latest = (self.data / "standups/latest").resolve()
        receipt = json.loads((latest / "publish.json").read_text())
        self.assertEqual((receipt["status"], receipt.get("url")), ("published", url))
        ledger = json.loads((self.data / "standups/destinations.json").read_text())
        self.assertIn("artifact", ledger.get("run:438", {}), "success requires a recorded URL")
        self.assertEqual(ledger["run:438"]["artifact"]["url"], url)
        self.assertIn(url, result.stdout)
        report = subprocess.run(
            ["python3", str(SOURCE / "skills/lcars-standup/publish.py"), "report", str(self.data)],
            env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn("published; URL=" + url, report.stdout)

    def test_artifact_receives_the_runs_own_report_bytes(self):
        self.artifact_stub()
        result = self.cli("standup", "--run")
        self.assertEqual(result.returncode, 0, result.stderr)
        received = self.repo / "publisher-received.html"
        self.assertTrue(received.is_file(), "publisher must actually be reached")
        latest = (self.data / "standups/latest").resolve()
        self.assertIn(b"Recorded goal", received.read_bytes())
        self.assertEqual(received.read_bytes(), (latest / "index.html").read_bytes())
        args = json.loads((self.repo / "publisher-args.json").read_text())
        self.assertEqual(args, ["create", str((latest / "index.html")
                                             .relative_to(self.repo.resolve()))])

    def test_artifact_without_publisher_keeps_the_existing_queue_message(self):
        self.artifact_stub()
        del self.env["LCARS_ARTIFACT_BIN"]
        result = self.cli("standup", "--run")
        self.assertEqual(result.returncode, 0, result.stderr)
        latest = (self.data / "standups/latest").resolve()
        receipt = json.loads((latest / "publish.json").read_text())
        reason = "Claude artifact publisher is unavailable (LCARS_ARTIFACT_BIN is unset)"
        self.assertEqual(receipt["status"], "file")
        self.assertEqual(receipt["reason"], reason)
        self.assertNotIn("url", receipt)
        entries = json.loads((self.data / "standups/publish-queue.json").read_text())["entries"]
        self.assertEqual([(e["id"], e["status"], e["scope"], e["reason"]) for e in entries],
                         [(latest.name, "pending", "run:438", reason)])
        self.assertIn(f"lcars standup: {reason}; kept file ", result.stderr)
        self.assertFalse((self.repo / "publisher-received.html").exists())

    def assert_artifact_failure_is_queued(self, result, reason):
        self.assertEqual(result.returncode, 0, result.stderr)
        received = self.repo / "publisher-received.html"
        self.assertTrue(received.is_file(), "publisher must be reached before testing failure")
        latest = (self.data / "standups/latest").resolve()
        self.assertEqual(received.read_bytes(), (latest / "index.html").read_bytes())
        receipt = json.loads((latest / "publish.json").read_text())
        self.assertEqual(receipt["status"], "file", result.stderr)
        self.assertIn(reason, receipt["reason"])
        self.assertIn(reason, result.stderr)
        self.assertNotIn("url", receipt)
        queue = self.data / "standups/publish-queue.json"
        self.assertTrue(queue.is_file(), "failed publisher must leave a pending queue entry")
        entries = json.loads(queue.read_text())["entries"]
        entry = next(e for e in entries if e["id"] == latest.name)
        self.assertEqual(entry["status"], "pending")
        self.assertEqual(receipt["queued"], entry["id"])
        self.assertNotIn("url", entry)
        ledger = self.data / "standups/destinations.json"
        self.assertFalse(ledger.exists(), "failed publisher must never record a destination")
        report = subprocess.run(
            ["python3", str(SOURCE / "skills/lcars-standup/publish.py"), "report", str(self.data)],
            env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn("not published yet (no recorded URL)", report.stdout)

    def test_artifact_nonzero_even_with_url_stdout_stays_queued(self):
        self.artifact_stub(status=17, stderr="stub upload rejected")
        result = self.cli("standup", "--run")
        self.assert_artifact_failure_is_queued(result, "stub upload rejected")

    def test_artifact_empty_or_invalid_stdout_stays_queued(self):
        for output in ("", "not-a-url", "https:///missing-host", "https://",
                       "https://reports.example:bad-port/one", "https://[broken/one",
                       "https://reports.example/one\nhttps://reports.example/two",
                       '{"id":"one","url":""}',
                       '{"id":"one","url":"https:///missing-host"}',
                       '{"id":"one","url":"not-a-url"}', "{broken-json"):
            with self.subTest(output=output):
                self.setUp()
                self.artifact_stub(stdout=output)
                result = self.cli("standup", "--run")
                self.assert_artifact_failure_is_queued(result, "artifact publisher")

    def test_update_validates_and_changes_only_destination(self):
        before = json.loads(self.config.read_text())
        for destination in ("off", "file", "gist", "artifact", "viewscreen"):
            result = self.cli("update", "--standup", destination)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(self.config.read_text()),
                             dict(before, standup=destination))
        self.assertFalse(self.calls.exists(), "targeted writer must not call gh")
        for args in (("--standup",), ("--standup", "--engine", "claude"),
                     ("--standup", "invalid"), ("--standup=",),
                     ("--standup", "file", "--model", "other"),
                     ("--model", "other", "--standup=gist"),
                     ("--standup=file", "--probe-tests"),
                     ("--standup", "off", "--standup", "gist")):
            with self.subTest(args=args):
                original = self.config.read_bytes()
                result = self.cli("update", *args)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("--standup", result.stderr)
                self.assertEqual(self.config.read_bytes(), original)
        result = self.cli("update", "--standup=file")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_init_records_once_and_plain_update_preserves_destination(self):
        result = self.cli("init", "--standup", "gist")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.config.read_text()).get("standup"), "gist")
        for skill in ("init", "update"):
            result = self.cli(skill)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(self.config.read_text()).get("standup"), "gist")
        result = self.cli("init", "--standup", "off")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.config.read_text()).get("standup"), "gist")
        config = json.loads(self.config.read_text())
        del config["standup"]
        self.save(self.config, config)
        result = self.cli("init")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.config.read_text()).get("standup"), "file")

    def test_init_asks_once_in_a_terminal_and_not_on_rerun(self):
        for first in (True, False):
            master, slave = pty.openpty()
            try:
                process = subprocess.Popen(
                    ["bash", str(SOURCE / "skills/lcars-init/init.sh")],
                    cwd=self.repo, env=self.env, stdin=slave, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, text=True)
                os.close(slave)
                slave = None
                os.write(master, b"artifact\n")
                stdout, stderr = process.communicate(timeout=60)
                self.assertEqual(process.returncode, 0, stdout + stderr)
                if first:
                    self.assertIn("Standup destination", stderr)
                else:
                    self.assertNotIn("Standup destination", stderr)
                self.assertEqual(json.loads(self.config.read_text()).get("standup"), "artifact")
            finally:
                if slave is not None:
                    os.close(slave)
                os.close(master)

    def test_off_refuses_without_writing_even_on_direct_ech_call(self):
        self.configure("off")
        before = {str(p.relative_to(self.data)): p.read_bytes()
                  for p in self.data.rglob("*") if p.is_file()}
        result = self.cli("standup", "--mission", "main")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("off", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(before, {str(p.relative_to(self.data)): p.read_bytes()
                                 for p in self.data.rglob("*") if p.is_file()})
        self.assertFalse((self.data / "standups").exists())
        self.assertFalse(self.calls.exists())

    def test_unconfigured_writes_file_and_same_record_is_engine_independent(self):
        result = self.cli("standup", "--mission", "main")
        self.assertEqual(result.returncode, 0, result.stderr)
        latest = (self.data / "standups/latest").resolve()
        self.assertTrue((latest / "index.html").is_file())
        self.config.unlink()
        result = self.cli("standup", "--mission", "main")
        self.assertEqual(result.returncode, 0, result.stderr)
        latest = (self.data / "standups/latest").resolve()
        document = latest / "standup.json"
        outputs = []
        for engine in ("claude", "copilot"):
            self.save(self.data / "autopilot.json",
                      {"engine": engine, "engines": {"orchestrator": {"engine": engine}}})
            self.env["LCARS_WORKER_BIN"] = engine
            result = self.cli("standup", "--render", str(document))
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs.append((latest / "index.html").read_bytes())
        self.assertEqual(*outputs)
        self.assertFalse(self.calls.exists())

    def test_artifact_on_copilot_publishes_when_a_publisher_is_available(self):
        self.artifact_stub()
        self.save(self.data / "autopilot.json",
                  {"startedAt": 438, "engine": "claude",
                   "engines": {"orchestrator": {"engine": "copilot"}},
                   "report": {"destination": "artifact"}})
        result = self.cli("standup", "--run")
        self.assertEqual(result.returncode, 0, result.stderr)
        receipt = json.loads((self.data / "standups/latest/publish.json").read_text())
        self.assertEqual(receipt["status"], "published", result.stderr)
        self.assertEqual(receipt["url"], "https://reports.example/run-438")
        self.assertTrue((self.repo / "publisher-received.html").is_file())

    def test_gist_is_private_and_updated_not_recreated_over_three_standups(self):
        self.configure("gist")
        self.save(self.data / "autopilot.json", {"startedAt": 123, "engine": "copilot"})
        mission = self.data / "missions/main"
        (mission / "picture.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
        (mission / "events.jsonl").write_text("\n".join(json.dumps({
            "type": "shipped", "ts": 1796083200 + n,
            "pictures": [{"path": "picture.svg", "alt": "Recorded picture",
                          "caption": "Recorded picture", "width": 10, "height": 10}]
            if n == 20 else [],
        }) for n in range(21)) + "\n")
        snapshots = []
        for n in range(3):
            (self.data / "missions/main/prd.md").write_text(f"# Revision {n}\n")
            result = self.cli("standup", "--mission", "main")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("https://gist.github.com/captain/abcdef123456", result.stdout,
                          result.stderr)
            directory = (self.data / "standups/latest").resolve()
            snapshots.append(directory.name)
            report = json.loads((directory / "publish.json").read_text())
            self.assertEqual(report["status"], "published")
            self.assertEqual(report["url"], "https://gist.github.com/captain/abcdef123456")
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        creates = [c for c in calls if c[:2] == ["gist", "create"]]
        self.assertEqual(len(creates), 1, "one destination per run, not one per snapshot")
        self.assertIn("--private", creates[0])
        patches = [c for c in calls if "PATCH" in c]
        self.assertEqual(len(patches), 2)
        remote = json.loads((self.repo / "remote.json").read_text())
        self.assertIn("Revision 2", remote["index.html"]["content"])
        for name in snapshots:
            self.assertIn(name + "-index.html", remote, "preserve previous snapshot links")
        self.assertIn(snapshots[1] + "-index.html", remote["index.html"]["content"])
        self.assertNotIn("../", remote["index.html"]["content"])
        self.assertIn("data:image/svg+xml;base64,", remote["index.html"]["content"])
        self.assertIn(snapshots[-1] + "-feed-2.html", remote["index.html"]["content"])
        self.assertIn(snapshots[-1] + "-feed-2.html", remote)
        self.assertIn("data:image/svg+xml;base64,", (directory / "index.html").read_text())

    def test_file_embeds_real_screenshots_within_image_budget(self):
        self.configure("file")
        mission = self.data / "missions/main"
        screens = mission / "screens"
        screens.mkdir()
        assets = sorted((ROOT / "docs/assets").glob("*.png"))
        self.assertGreaterEqual(len(assets), 15)
        payloads = {}
        pictures = []
        for asset in assets[:15]:
            data = asset.read_bytes()
            payloads[asset.name] = data
            (screens / asset.name).write_bytes(data)
            pictures.append({
                "path": "screens/" + asset.name, "alt": asset.stem,
                "caption": asset.stem,
                "width": int.from_bytes(data[16:20], "big"),
                "height": int.from_bytes(data[20:24], "big"),
            })
        for count in (4, 15):
            with self.subTest(pictures=count):
                (mission / "events.jsonl").write_text(json.dumps({
                    "type": "screen_changed", "ts": 1796083200,
                    "title": "Recorded LCARS screens", "pictures": pictures[:count],
                }) + "\n")
                result = self.cli("standup", "--mission", "main")
                self.assertEqual(result.returncode, 0, result.stderr)
                page = self.data / "standups/latest/index.html"
                html = page.read_text()
                images = re.findall(r'src="(data:image/png;base64,[^"]+)"', html)
                embedded_bytes = sum(len(image) for image in images)
                self.assertLessEqual(embedded_bytes, 4 * 1024 * 1024)
                self.assertLess(page.stat().st_size, 4 * 1024 * 1024 + 80000)
                if count == 4:
                    self.assertEqual(len(images), count)
                else:
                    self.assertGreater(len(images), 0)
                    self.assertLess(len(images), count)
                    self.assertIn(f"{count - len(images)} omitted", html)
                    self.assertIn("embedded-image budget", html)
                for image in images:
                    self.assertIn(base64.b64decode(image.split(",", 1)[1]),
                                  list(payloads.values()))
                print(f"LOCAL PAGE {count} real screenshots: "
                      f"source={sum(len(payloads[p.name]) for p in assets[:count])} bytes; "
                      f"embedded={len(images)}; data-uri={embedded_bytes} bytes; "
                      f"index.html={page.stat().st_size} bytes", flush=True)
        self.assertFalse(self.calls.exists(), "local destination must not publish remotely")

    def test_secret_default_compatibility_is_verified_and_public_gist_is_refused(self):
        self.configure("gist")
        self.env["PUBLISH_OLD_GH"] = "1"
        result = self.cli("standup", "--mission", "main")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("secret-by-default", result.stderr)
        report = self.data / "standups/latest/publish.json"
        self.assertEqual(json.loads(report.read_text())["status"], "published")
        self.env["PUBLISH_PUBLIC"] = "1"
        result = self.cli("standup", "--mission", "main")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("not private", result.stderr)
        self.assertEqual(json.loads(report.read_text())["status"], "file")
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertFalse(any("PATCH" in call for call in calls))

    def test_gist_includes_previously_file_only_history_when_enabled(self):
        result = self.cli("standup", "--mission", "main")
        self.assertEqual(result.returncode, 0, result.stderr)
        first = (self.data / "standups/latest").resolve().name
        self.configure("gist")
        result = self.cli("standup", "--mission", "main")
        self.assertEqual(result.returncode, 0, result.stderr)
        remote = json.loads((self.repo / "remote.json").read_text())
        self.assertTrue(first + "-index.html" in remote,
                        "previous-standup link must not lead to an unpublished page")

    def test_ech_run_destination_is_shared_across_missions(self):
        self.configure("gist")
        self.save(self.data / "autopilot.json", {"startedAt": 393, "engine": "copilot"})
        shutil.copytree(self.data / "missions/main", self.data / "missions/other")
        for mission in ("main", "other", "main"):
            result = self.cli("standup", "--mission", mission)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("https://gist.github.com/captain/abcdef123456", result.stdout)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertEqual(sum(call[:2] == ["gist", "create"] for call in calls), 1)

    def test_artifact_adapter_reuses_identity_and_missing_adapter_degrades(self):
        self.configure("artifact")
        self.save(self.data / "autopilot.json",
                  {"startedAt": 123, "engine": "copilot",
                   "engines": {"orchestrator": {"engine": "claude"}}})
        self.env["LCARS_ARTIFACT_BIN"] = self.env["LCARS_GH_BIN"]
        for _ in range(3):
            result = self.cli("standup", "--mission", "main")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("https://artifacts.example/one", result.stdout)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertEqual([c[0] for c in calls], ["create", "update", "update"])
        self.assertEqual([c[1] for c in calls[1:]], ["artifact-one", "artifact-one"])
        del self.env["LCARS_ARTIFACT_BIN"]
        result = self.cli("standup", "--mission", "main")
        self.assertEqual(result.returncode, 0, result.stderr)
        # S475: "degrades" is now SAID, at the top, in one sentence — and it no
        # longer queues a row nobody is registered to drain.
        self.assertIn("REPORT DOWNGRADED to file", result.stderr)
        self.assertIn("file", result.stderr)
        self.assertTrue((self.data / "standups/latest/index.html").is_file())

    def test_publish_failure_is_explicit_and_never_discards_render(self):
        for target in ("gist", "artifact"):
            self.configure(target)
            self.save(self.data / "autopilot.json", {"engine": "claude"})
            self.env["LCARS_GH_BIN"] = str(self.repo / "missing-gh")
            self.env["LCARS_ARTIFACT_BIN"] = str(self.repo / "missing-artifact")
            result = self.cli("standup", "--mission", "main")
            self.assertEqual(result.returncode, 0, result.stderr)
            directory = (self.data / "standups/latest").resolve()
            self.assertTrue((directory / "index.html").is_file())
            receipt = json.loads((directory / "publish.json").read_text())
            if target == "gist":
                self.assertIn("kept file", result.stderr)
                self.assertEqual(receipt["status"], "file")
            else:
                # S475: an artifact publisher that is NOT EXECUTABLE, with no
                # registered drainer, cannot deliver — so the run reports to
                # file and SAYS WHICH BINARY, instead of queueing a row nobody
                # can discharge. The render is still never discarded, which is
                # this case's actual subject.
                self.assertIn("REPORT DOWNGRADED to file", result.stderr)
                self.assertIn("is not executable or not on PATH", result.stderr)
                self.assertEqual(receipt["status"], "published")
                self.assertEqual(receipt["destination"], "file")
                self.assertEqual(receipt["downgradedFrom"], "artifact")

    def test_viewscreen_reuses_daemon_and_serves_latest_assets_and_archives(self):
        self.configure("viewscreen")
        env = dict(self.env, PYTHONPATH=str(SOURCE / "web"), LCARS_SERVE_NO_OPEN="1")
        process = subprocess.Popen(
            [sys.executable, "-m", "lcars_serve", "--repo-root", str(self.repo),
             "--port", "0", "--read-only"], cwd=self.repo, env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True)
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stderr, selectors.EVENT_READ)
                self.assertTrue(selector.select(timeout=15), "daemon did not announce readiness")
                announcement = process.stderr.readline()
            match = re.search(r"http://127\.0\.0\.1:\d+/", announcement)
            self.assertIsNotNone(match, announcement)
            base = match.group()
            urls = []
            for n in range(3):
                (self.data / "missions/main/prd.md").write_text(f"# Served revision {n}\n")
                result = self.cli("standup", "--mission", "main")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(base + "standup/latest/index.html", result.stdout)
                latest = (self.data / "standups/latest").resolve()
                urls.append(json.loads((latest / "publish.json").read_text())["url"])
                with urlopen(urls[-1], timeout=5) as response:
                    self.assertEqual(response.read(), (latest / "index.html").read_bytes())
                    self.assertIn("no-store", response.headers["Cache-Control"])
                if n == 0:
                    first = latest.name
                    (latest / "img").mkdir()
                    (latest / "img/picture.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
                    (latest / "feed-2.html").write_text("<p>Frozen archive</p>")
            self.assertEqual(len(set(urls)), 1)
            for path, expected in ((first + "/img/picture.svg", b"<svg"),
                                   (first + "/feed-2.html", b"Frozen archive")):
                with urlopen(base + "standup/" + path, timeout=5) as response:
                    self.assertIn(expected, response.read())
            for path in ("../config.json", "latest/standup.json", "%2e%2e/config.json"):
                with self.assertRaises(HTTPError) as error:
                    urlopen(base + "standup/" + path, timeout=5)
                self.assertEqual(error.exception.code, 404)
                error.exception.close()
            (self.data / "standups/escape").symlink_to(self.repo)
            with self.assertRaises(HTTPError) as error:
                urlopen(base + "standup/escape/calls.jsonl", timeout=5)
            error.exception.close()
            self.assertIsNone(process.poll(), "publisher must reuse, not replace the daemon")
        finally:
            process.terminate()
            process.communicate(timeout=10)

    def test_viewscreen_without_daemon_keeps_file_and_starts_nothing(self):
        self.configure("viewscreen")
        result = self.cli("standup", "--mission", "main")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("existing viewscreen", result.stderr)
        self.assertIn("kept file", result.stderr)
        self.assertTrue((self.data / "standups/latest/index.html").is_file())
        self.assertFalse((self.data / "viewscreen.json").exists())

    def test_viewscreen_resolves_linked_worktree_state(self):
        subprocess.run(["git", "-c", "user.name=LCARS", "-c",
                        "user.email=lcars@example.invalid", "commit", "-q",
                        "--allow-empty", "-m", "Synthetic fixture"],
                       cwd=self.repo, check=True, capture_output=True)
        linked = self.repo / "linked"
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(linked)],
                       cwd=self.repo, check=True, capture_output=True)
        git = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=linked,
                             check=True, capture_output=True, text=True).stdout.strip()
        original = self.data
        self.repo = linked
        self.data = Path(git) / "lcars"
        shutil.copytree(original, self.data)
        self.config = self.data / "config.json"
        self.test_viewscreen_reuses_daemon_and_serves_latest_assets_and_archives()

    def test_standup_path_has_no_scheduling(self):
        directory = SOURCE / "skills/lcars-standup"
        for path in directory.glob("*.py"):
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    names = [alias.name for alias in node.names]
                    names.append(getattr(node, "module", "") or "")
                    self.assertFalse(set(names) & {"sched", "threading", "asyncio"},
                                     "standup must not import a scheduler")
                if isinstance(node, ast.Call):
                    name = getattr(node.func, "attr", getattr(node.func, "id", ""))
                    self.assertNotIn(name, ("sleep", "Timer", "call_later", "enter"),
                                     "standup must not schedule itself")
            self.assertNotRegex(path.read_text(), r"\b(?:crontab|launchctl)\b")
        shell = (directory / "standup.sh").read_text()
        self.assertNotRegex(shell, r"\b(?:sleep|while|crontab|launchctl)\b")


class Mutations(unittest.TestCase):
    def test_controls_reject_default_mutations(self):
        variants = [
            ("off-ignored", "skills/lcars-standup/publish.py",
             'if value == "off":', 'if False:',
             "test_off_refuses_without_writing_even_on_direct_ech_call"),
            ("missing-config-disables-render", "skills/lcars-standup/publish.py",
             '.get("standup", "file")', '.get("standup", "off")',
             "test_unconfigured_writes_file_and_same_record_is_engine_independent"),
            ("engine-dependent-render", "skills/lcars-standup/standup.py",
             'template = (HERE / "template.html").read_text()',
             'template = (HERE / "template.html").read_text() + os.environ.get("LCARS_WORKER_BIN", "")',
             "test_unconfigured_writes_file_and_same_record_is_engine_independent"),
            ("copilot-artifact-gate-restored", "skills/lcars-standup/publish.py",
             'binary = os.environ.get("LCARS_ARTIFACT_BIN")',
             'binary = os.environ.get("LCARS_ARTIFACT_BIN")\n'
             '    if run.get("engines", {}).get("orchestrator", {}).get("engine") == "copilot":\n'
             '        raise Unavailable("artifact requires Claude")',
             "test_artifact_on_copilot_publishes_when_a_publisher_is_available"),
            ("artifact-wrong-report-bytes", "skills/lcars-standup/publish.py",
             'output = command(binary, *args, directory / "index.html")',
             'output = command(binary, *args, directory / "standup.json")',
             "test_artifact_receives_the_runs_own_report_bytes"),
            ("artifact-unconfigured-publishes", "skills/lcars-standup/publish.py",
             'raise Unavailable("Claude artifact publisher is unavailable (LCARS_ARTIFACT_BIN is unset)")',
             'return os.environ["LCARS_GH_BIN"]',
             "test_artifact_without_publisher_keeps_the_existing_queue_message"),
            ("artifact-failure-not-queued", "skills/lcars-standup/publish.py",
             'if isinstance(error, Unavailable) or target == "artifact":',
             'if isinstance(error, Unavailable):',
             "test_artifact_nonzero_even_with_url_stdout_stays_queued"),
            ("artifact-empty-url-published", "skills/lcars-standup/publish.py",
             'saved[target] = {**result, "snapshot": directory.name}',
             'result["url"] = ""\n        saved[target] = {**result, "snapshot": directory.name}',
             "test_artifact_url_stdout_is_recorded_against_the_run"),
            ("artifact-success-not-recorded", "skills/lcars-standup/publish.py",
             'saved[target] = {**result, "snapshot": directory.name}',
             'pass',
             "test_artifact_url_stdout_is_recorded_against_the_run"),
            ("artifact-malformed-url-published", "skills/lcars-standup/publish.py",
             'or not parsed.hostname:', ':',
             "test_artifact_empty_or_invalid_stdout_stays_queued"),
            ("gist-recreated", "skills/lcars-standup/publish.py",
             'result = gist(directory, previous)', 'result = gist(directory, None)',
             "test_gist_is_private_and_updated_not_recreated_over_three_standups"),
            ("gist-not-private", "skills/lcars-standup/publish.py",
             '"create", "--private", *paths', '"create", "--public", *paths',
             "test_gist_is_private_and_updated_not_recreated_over_three_standups"),
            ("gist-update-is-noop", "skills/lcars-standup/publish.py",
             'command(binary, "api", f"gists/{identity}", "--method", "PATCH", "--input", payload)',
             'pass',
             "test_gist_is_private_and_updated_not_recreated_over_three_standups"),
            ("embedded-pictures-missing", "skills/lcars-standup/standup.py",
             'src=embedded,',
             'src="data:application/octet-stream;base64,AA==",',
             "test_gist_is_private_and_updated_not_recreated_over_three_standups"),
            ("gist-archive-missing", "skills/lcars-standup/publish.py",
             'for page in snapshot.glob("*.html"):', 'for page in [snapshot / "index.html"]:',
             "test_gist_is_private_and_updated_not_recreated_over_three_standups"),
            ("gist-link-not-rewritten", "skills/lcars-standup/publish.py",
             'reference = path.parent.name + "-" + path.name', 'reference = original',
             "test_gist_is_private_and_updated_not_recreated_over_three_standups"),
            ("gist-unpublished-history-missing", "skills/lcars-standup/publish.py",
             'snapshots.append(older)', 'pass',
             "test_gist_includes_previously_file_only_history_when_enabled"),
            ("gist-one-per-mission-in-ech-run", "skills/lcars-standup/publish.py",
             'scope = "run:" + str(run["startedAt"]) if "startedAt" in run else "mission:" + mission',
             'scope = "mission:" + mission',
             "test_ech_run_destination_is_shared_across_missions"),
            ("gist-privacy-not-checked-before-update", "skills/lcars-standup/publish.py",
             'if not isinstance(privacy, dict) or privacy.get("public") is not False:', 'if False:',
             "test_secret_default_compatibility_is_verified_and_public_gist_is_refused"),
            ("old-gh-fails", "skills/lcars-standup/publish.py",
             'if "unknown flag: --private" not in str(error):', 'if True:',
             "test_secret_default_compatibility_is_verified_and_public_gist_is_refused"),
            ("artifact-recreated", "skills/lcars-standup/publish.py",
             'result = artifact(root, run, directory, previous)',
             'result = artifact(root, run, directory, None)',
             "test_artifact_adapter_reuses_identity_and_missing_adapter_degrades"),
            ("publish-error-hidden", "skills/lcars-standup/publish.py",
             'print(f"lcars standup: {error}; kept file {directory / \'index.html\'}", file=sys.stderr)',
             'pass',
             "test_publish_failure_is_explicit_and_never_discards_render"),
            ("standup-sleeps", "skills/lcars-standup/standup.py",
             'def main():', 'def main():\n    __import__("time").sleep(0)',
             "test_standup_path_has_no_scheduling"),
            ("standup-adds-timer", "skills/lcars-standup/publish.py",
             'import base64', 'import base64\nimport threading',
             "test_standup_path_has_no_scheduling"),
            ("standup-adds-cron", "skills/lcars-standup/standup.sh",
             'set -euo pipefail', 'set -euo pipefail\ncrontab -l',
             "test_standup_path_has_no_scheduling"),
            ("update-writes-wrong-value", "skills/lcars-update/update.sh",
             '"$CONFIG" standup "$VERB_STANDUP"', '"$CONFIG" standup "file"',
             "test_update_validates_and_changes_only_destination"),
            ("update-combined-options-accepted", "skills/lcars-update/update.sh",
             '[ "$VERB_NON_STANDUP_GIVEN" -eq 0 ] && [ "$VERB_STANDUP_GIVEN" -eq 1 ]',
             '[ "$VERB_STANDUP_GIVEN" -ge 1 ]',
             "test_update_validates_and_changes_only_destination"),
            ("update-discards-destination", "skills/lcars-update/update.sh",
             'numberOne={\\"enabled\\": false}$VERSION_LINE$STANDUP_LINE',
             'numberOne={\\"enabled\\": false}$VERSION_LINE',
             "test_init_records_once_and_plain_update_preserves_destination"),
            ("init-discards-destination", "skills/lcars-init/init.sh",
             'standup=\\"$STANDUP\\"', '',
             "test_init_records_once_and_plain_update_preserves_destination"),
            ("init-never-asks", "skills/lcars-init/init.sh",
             '[ "$DRY_RUN" -eq 0 ] && [ -t 0 ]', '[ "$DRY_RUN" -eq 99 ] && [ -t 0 ]',
             "test_init_asks_once_in_a_terminal_and_not_on_rerun"),
            ("init-reasks", "skills/lcars-init/init.sh",
             'if ! lcars_config_has_key "$CONFIG" standup; then', 'if true; then',
             "test_init_asks_once_in_a_terminal_and_not_on_rerun"),
            ("viewscreen-route-missing", "web/lcars_serve/server.py",
             'if path.startswith("/standup/"):', 'if path.startswith("/no-standup/"):',
             "test_viewscreen_reuses_daemon_and_serves_latest_assets_and_archives"),
            ("viewscreen-ignores-linked-gitdir", "web/lcars_serve/server.py",
             'git = git.parent / marker[len("gitdir: "):]', 'git = Path(repo) / ".missing-git"',
             "test_viewscreen_resolves_linked_worktree_state"),
            ("viewscreen-cached", "web/lcars_serve/server.py",
             'self.send_header("Cache-Control", "no-store, must-revalidate")',
             'self.send_header("Cache-Control", "max-age=3600")',
             "test_viewscreen_reuses_daemon_and_serves_latest_assets_and_archives"),
            ("viewscreen-not-registered", "web/lcars_serve/__main__.py",
             'os.replace(temporary, record)', 'temporary.unlink()',
             "test_viewscreen_reuses_daemon_and_serves_latest_assets_and_archives"),
            ("viewscreen-pretends-online", "skills/lcars-standup/publish.py",
             'raise ValueError("no existing viewscreen daemon recorded; start lcars viewscreen in a terminal")',
             'return {"id": "fake", "url": "http://127.0.0.1:8765/standup/latest/index.html"}',
             "test_viewscreen_without_daemon_keeps_file_and_starts_nothing"),
        ]
        scratch = Path(os.environ.get("TMPDIR", ROOT / ".s393/tmp"))
        with tempfile.TemporaryDirectory(dir=scratch, prefix="publish-mutations-") as temporary:
            for name, file, old, new, control in variants:
                with self.subTest(mutation=name):
                    source = (ROOT / file).read_text()
                    self.assertIn(old, source, name)
                    mutant = Path(temporary) / name
                    (mutant / "skills").mkdir(parents=True)
                    changed_skill = Path(file).parts[1] if file.startswith("skills/") else None
                    for directory in (ROOT / "skills").iterdir():
                        target = mutant / "skills" / directory.name
                        if directory.name == changed_skill:
                            shutil.copytree(directory, target, ignore=shutil.ignore_patterns("__pycache__"))
                        else:
                            target.symlink_to(directory, target_is_directory=True)
                    if file.startswith("web/"):
                        shutil.copytree(ROOT / "web", mutant / "web",
                                        ignore=shutil.ignore_patterns("__pycache__"))
                    else:
                        (mutant / "web").symlink_to(ROOT / "web", target_is_directory=True)
                    (mutant / "VERSION").symlink_to(ROOT / "VERSION")
                    (mutant / file).write_text(source.replace(old, new))
                    result = subprocess.run(
                        [sys.executable, str(Path(__file__)), "Publish." + control],
                        env=dict(os.environ, LCARS_PUBLISH_SOURCE=str(mutant)),
                        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=90)
                    self.assertNotEqual(result.returncode, 0, "mutation survived: " + name)
                    self.assertIn("AssertionError", result.stdout + result.stderr,
                                  "mutation crashed rather than failing its control: " + name)
                    print("PUBLISH MUTATION KILLED " + name + " -> " + control, flush=True)
        print(f"{len(variants)} publish mutations killed by default.", flush=True)


if __name__ == "__main__":
    unittest.main()
