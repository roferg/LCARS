"""The standup publish queue: a driver hands an artifact publish to the orchestrator.

An orchestrator's artifact capability is a tool it calls inside its own turn, not
an executable a driver can block on. So a driver that cannot reach a publisher
keeps the file, queues it, and moves on; the orchestrator lists the queue,
publishes with its own tool, and records the URL back.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from clock_harness import guard_clock_suite as setUpModule


SOURCE = Path(__file__).resolve().parents[2]
ECH = SOURCE / "skills/lcars-eeh/ech.sh"
STANDUP = SOURCE / "skills/lcars-standup/standup.sh"
CLOCK = SOURCE / "skills/lcars-eeh/standup-clock.py"
VIEWSCREEN = SOURCE / "skills/lcars-viewscreen/viewscreen.sh"
URL = "https://claude.ai/public/artifacts/standup-one"


class PublishQueue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="publish-queue-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "repo"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.data = self.repo / ".git/lcars"
        self.data.mkdir()
        self.save(self.data / "config.json", {
            "standup": "file", "testCommand": "true", "engine": "claude",
            "workerBin": "claude", "numberOne": False})
        self.save(self.data / "missions/main/state.json",
                  {"id": "main", "title": "Recorded goal", "stage": "implement",
                   "type": "feature"})
        (self.data / "missions/main/prd.md").write_text("# Recorded goal\n")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.calls = self.root / "outward-calls.jsonl"
        # Every outward host — gh (gist) and any artifact binary — records the
        # call and then hangs, so reaching one is both visible and slow.
        outward = self.bin / "outward"
        outward.write_text(
            "#!/usr/bin/env python3\nimport json, os, sys, time\n"
            "open(os.environ['QUEUE_CALLS'], 'a').write(json.dumps(sys.argv) + '\\n')\n"
            "time.sleep(30)\n")
        outward.chmod(0o755)
        deny = self.bin / "deny-engine"
        deny.write_text("#!/bin/sh\necho 'ENGINE INVOCATION FORBIDDEN' >&2\nexit 99\n")
        deny.chmod(0o755)
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("LCARS_", "COPILOT_", "CLAUDE"))}
        self.env = dict(
            env, LCARS_ECH_CWD=str(self.repo), LCARS_SELF_CMD="lcars-ech",
            LCARS_GH_BIN=str(outward), QUEUE_CALLS=str(self.calls),
            LCARS_WORKER_BIN=str(deny), LCARS_COPILOT_BIN=str(deny),
            LCARS_CLAUDE_BIN=str(deny), LCARS_NOTIFY="true",
            LCARS_VERSION_CHECK="0", LCARS_NOW="2026-12-12T00:00:00Z",
            PYTHONDONTWRITEBYTECODE="1")
        self.outward = outward

    @staticmethod
    def save(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value) + "\n")

    def run_record(self, orchestrator="claude", destination="artifact", **fields):
        record = {"startedAt": 1796940000, "drivers": {}, "scope": [],
                  "engine": orchestrator,
                  "engines": {"orchestrator": {"engine": orchestrator}},
                  "report": {"destination": destination}, **fields}
        self.save(self.data / "autopilot.json", record)
        # S475: AN ARTIFACT DESTINATION WITH NO REGISTERED DRAINER NOW
        # DOWNGRADES TO FILE AND QUEUES NOTHING. A queue nobody drains is the
        # twenty-hour silence these suites' own fault reports measured, so it
        # is no longer a configuration LCARS will carry. Every case here is
        # about an ATTENDED run's outbox — the half that still exists and still
        # works — so the run declares its drainer exactly as a live
        # orchestrator does with `lcars-ech publish-queue attend <who>`.
        self.save(self.data / "standups/drainer.json",
                  {"who": "suite-orchestrator",
                   "scope": "run:" + str(record["startedAt"]),
                   "registeredAt": "2026-12-12T00:00:00Z",
                   # S475 fix round 1, D3: a registration is a LEASE and an
                   # expired one reads as NO drainer, so the working `file`
                   # fallback comes back. These cases are about an attended
                   # run's OUTBOX, not about the lease, so the suite's drainer
                   # holds a deliberately long one. The lease itself is
                   # measured in tests/lib/standup-drainer.test.py.
                   "leaseSeconds": 3600, "expiresAt": "2099-01-01T00:00:00Z"})

    def standup(self):
        return subprocess.run(["bash", str(STANDUP), "--run"], cwd=self.repo, env=self.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=20)

    def ech(self, *args):
        return subprocess.run(["bash", str(ECH), *args], cwd=self.repo, env=self.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=30)

    def queue(self):
        path = self.data / "standups/publish-queue.json"
        return json.loads(path.read_text())["entries"] if path.exists() else []

    def latest(self):
        return (self.data / "standups/latest").resolve()

    def outward_calls(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    # 1 -------------------------------------------------------------------
    def test_1_unavailable_artifact_keeps_file_and_records_pending_entry(self):
        self.run_record()
        result = self.standup()
        self.assertIn(result.returncode, (0, 2), result.stderr)
        page = self.latest() / "index.html"
        self.assertTrue(page.is_file(), result.stderr)
        receipt = json.loads((self.latest() / "publish.json").read_text())
        self.assertEqual(receipt["status"], "file")
        self.assertIn("unavailable", receipt["reason"])
        self.assertIn("kept file", result.stderr)
        entries = self.queue()
        self.assertEqual(len(entries), 1, result.stderr)
        entry = entries[0]
        self.assertEqual(entry["status"], "pending")
        self.assertEqual(Path(entry["standup"]).resolve(), page)
        self.assertEqual(entry["scope"], "run:1796940000")
        self.assertEqual(entry["mission"], "run")
        self.assertTrue(entry["queuedAt"])
        self.assertEqual(receipt.get("queued"), entry["id"])
        self.assertIn(entry["id"], result.stderr)
        self.assertIn("waiting", result.stderr)

    # 2 -------------------------------------------------------------------
    def test_2_status_and_heartbeat_say_how_many_are_waiting(self):
        self.run_record()
        before = self.ech("status")
        self.assertNotIn("publish queue", before.stdout + before.stderr,
                         "no queue yet: the frozen status board must not change")
        for _ in range(2):
            self.standup()
        # S475 — TWO RENDERS OF ONE RUN ARE ONE WAITING REPORT. Both are still
        # on the record; only the newest can ever be published, because a run
        # updates ONE artifact in place (S458 (4)). Before this, the surfaces
        # counted every render, and a thirty-minute cadence turned one
        # undelivered report into sixteen things that looked like faults.
        self.assertEqual(len(self.queue()), 2, "every render is still on the record")
        waiting = [e for e in self.queue() if e["status"] in ("pending", "failed")]
        retired = [e for e in self.queue() if e["status"] == "superseded"]
        self.assertEqual(len(waiting), 1)
        self.assertEqual(len(retired), 1)
        status = self.ech("status")
        self.assertIn("standup publish queue: 1 waiting", status.stdout, status.stderr)
        self.assertIn("lcars-ech publish-queue", status.stdout)
        heartbeat = self.ech("stalled")
        self.assertIn("1 standup waiting", heartbeat.stdout, heartbeat.stderr)
        self.assertIn("lcars-ech publish-queue", heartbeat.stdout)
        listing = self.ech("publish-queue")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertIn(waiting[0]["id"], listing.stdout)
        self.assertIn(waiting[0]["standup"], listing.stdout)
        self.assertNotIn(retired[0]["id"], listing.stdout,
                         "a retired render is accounted for, not listed as work")
        self.assertIn("superseded: 1 older render", listing.stdout)

    # 3 -------------------------------------------------------------------
    def test_3_recording_a_url_marks_the_entry_published(self):
        self.run_record(report={"destination": "artifact", "required": True})
        self.standup()
        unmet = subprocess.run(["python3", str(CLOCK), "unmet", str(self.data)],
                               capture_output=True, text=True, env=self.env)
        self.assertIn("unmet reporting obligation", unmet.stdout)
        ident = self.queue()[0]["id"]
        result = self.ech("publish-queue", "record", ident, URL)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        entry = self.queue()[0]
        self.assertEqual((entry["status"], entry["url"]), ("published", URL))
        self.assertTrue(entry["publishedAt"])
        receipt = json.loads((self.latest() / "publish.json").read_text())
        self.assertEqual((receipt["status"], receipt["url"]), ("published", URL))
        self.assertIn("0 waiting", self.ech("status").stdout)
        unmet = subprocess.run(["python3", str(CLOCK), "unmet", str(self.data)],
                               capture_output=True, text=True, env=self.env)
        self.assertEqual(unmet.stdout.strip(), "", unmet.stderr)
        for bad in ("not-a-url", "ftp://example/x"):
            refused = self.ech("publish-queue", "record", ident, bad)
            self.assertNotEqual(refused.returncode, 0)
        refused = self.ech("publish-queue", "record", "no-such-entry", URL)
        self.assertNotEqual(refused.returncode, 0)

    # 4 CONTROL -----------------------------------------------------------
    def test_4_draining_twice_publishes_once(self):
        self.run_record()
        self.standup()
        # The heartbeat revisits the same unpublished standup: still one entry.
        self.env["LCARS_NOW"] = "2026-12-12T00:01:00Z"
        self.ech("stalled")
        self.ech("stalled")
        self.assertEqual(len(self.queue()), 1)
        ident = self.queue()[0]["id"]
        first = self.ech("publish-queue", "record", ident, URL)
        self.assertEqual(first.returncode, 0, first.stderr)
        recorded = self.queue()
        second = self.ech("publish-queue", "record", ident, URL)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("already published", second.stdout + second.stderr)
        self.assertEqual(self.queue(), recorded, "a second drain is a no-op")
        other = self.ech("publish-queue", "record", ident, URL + "-again")
        self.assertNotEqual(other.returncode, 0, "a second URL means a second publish")
        self.assertEqual(self.queue(), recorded)
        listing = self.ech("publish-queue")
        self.assertNotIn(ident, listing.stdout, "a published standup is not listed again")
        self.ech("stalled")
        self.assertEqual(self.queue(), recorded, "heartbeat must not re-queue it")
        receipt = json.loads((self.latest() / "publish.json").read_text())
        self.assertEqual(receipt["status"], "published")

    # 5 CONTROL -----------------------------------------------------------
    def test_5_the_driver_never_blocks(self):
        self.run_record(destination="file")
        started = time.monotonic()
        self.assertIn(self.standup().returncode, (0, 2))
        baseline = time.monotonic() - started
        self.run_record()
        started = time.monotonic()
        result = self.standup()
        queued = time.monotonic() - started
        self.assertIn(result.returncode, (0, 2), result.stderr)
        self.assertEqual(len(self.queue()), 1)
        self.assertLess(queued, baseline + 3.0, f"file {baseline:.2f}s, queued {queued:.2f}s")
        # A heartbeat with entries still pending completes, and does not fail.
        self.env["LCARS_NOW"] = "2026-12-12T00:01:00Z"
        started = time.monotonic()
        heartbeat = self.ech("stalled")
        self.assertEqual(heartbeat.returncode, 0, heartbeat.stdout + heartbeat.stderr)
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual(self.queue()[0]["status"], "pending")
        print(f"TIMING file={baseline:.2f}s queued={queued:.2f}s", flush=True)

    # 6 CONTROL -----------------------------------------------------------
    def test_6_copilot_run_queues_and_reaches_no_outward_host(self):
        self.run_record(orchestrator="copilot")
        result = self.standup()
        self.assertIn(result.returncode, (0, 2), result.stderr)
        self.assertEqual(self.outward_calls(), [])
        self.assertEqual([e["status"] for e in self.queue()], ["pending"])
        self.assertIn("LCARS_ARTIFACT_BIN is unset", result.stderr)
        # With no explicit destination, nothing is outward: gist is never a default.
        (self.data / "standups/publish-queue.json").unlink()
        record = json.loads((self.data / "autopilot.json").read_text())
        del record["report"]
        self.save(self.data / "autopilot.json", record)
        config = json.loads((self.data / "config.json").read_text())
        del config["standup"]
        self.save(self.data / "config.json", config)
        result = self.standup()
        self.assertIn(result.returncode, (0, 2), result.stderr)
        self.assertEqual(json.loads((self.latest() / "publish.json").read_text())
                         ["destination"], "file")
        self.assertEqual(self.outward_calls(), [])
        self.assertEqual(self.queue(), [])

    # 7 CONTROL -----------------------------------------------------------
    def test_7_viewscreen_is_still_refused_inside_claude_and_copilot(self):
        python = self.bin / "python-spy"
        spied = self.root / "python-calls"
        python.write_text(f"#!/bin/sh\necho \"$@\" >> '{spied}'\nexit 0\n")
        python.chmod(0o755)
        for session in ({"CLAUDECODE": "1"}, {"COPILOT_RUN_APP": "1"},
                        {"COPILOT_CLI_BINARY_VERSION": "1.0.0"}):
            with self.subTest(session=session):
                result = subprocess.run(
                    ["bash", str(VIEWSCREEN)], cwd=self.repo,
                    env=dict(self.env, LCARS_PYTHON_BIN=str(python), **session),
                    stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
                self.assertIn("NOT started", result.stdout)
                self.assertFalse(spied.exists(), "no daemon may be launched")

    # 8 -------------------------------------------------------------------
    def test_8_unreachable_destination_keeps_file_and_says_why(self):
        missing = str(self.root / "missing-publisher")
        for target, variable in (("artifact", "LCARS_ARTIFACT_BIN"), ("gist", "LCARS_GH_BIN")):
            with self.subTest(target=target):
                self.run_record(destination=target)
                self.env[variable] = missing
                before = self.queue()
                result = self.standup()
                self.assertIn(result.returncode, (0, 2), result.stderr)
                page = self.latest() / "index.html"
                self.assertTrue(page.is_file())
                self.assertIn(f"; kept file {page.relative_to(self.repo)}\n", result.stderr)
                receipt = json.loads((self.latest() / "publish.json").read_text())
                self.assertEqual((receipt["destination"], receipt["status"]), (target, "file"))
                self.assertIn("missing-publisher", receipt["reason"])
                self.assertIn("missing-publisher", result.stderr)
                if target == "artifact":
                    self.assertEqual([e["status"] for e in self.queue()], ["pending"])
                    self.assertNotIn("url", self.queue()[0])
                else:
                    self.assertEqual(self.queue(), before, "gist failures do not use the artifact queue")

    # 9 -------------------------------------------------------------------
    def test_9_a_held_queue_lock_never_blocks_the_driver_and_loses_nothing(self):
        self.run_record()
        lock = self.data / "standups/.publish-queue.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        holder = subprocess.Popen(
            ["python3", "-c",
             "import fcntl, sys, time\n"
             "f = open(sys.argv[1], 'a'); fcntl.flock(f, fcntl.LOCK_EX)\n"
             "print('held', flush=True); time.sleep(120)\n", str(lock)],
            stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        # Several samples, each against a hard bound: the tester killed a hang at 8s.
        samples = []
        for _ in range(5):
            started = time.monotonic()
            result = self.standup()
            samples.append(time.monotonic() - started)
            self.assertIn(result.returncode, (0, 2), result.stderr)
            self.assertTrue((self.latest() / "index.html").is_file())
            receipt = json.loads((self.latest() / "publish.json").read_text())
            self.assertEqual(receipt["status"], "file")
            self.assertNotIn("queued", receipt)
            self.assertIn("publish queue busy", receipt["queueError"])
            self.assertIn("NOT queued yet", result.stderr, "losing it must not be silent")
        print("TIMING held-lock standup --run: "
              + " ".join(f"{s:.2f}s" for s in samples), flush=True)
        self.assertLess(max(samples), 5.0, samples)
        self.assertEqual(self.queue(), [])
        # Released: the clock's next tick re-queues the deferred standup, once.
        holder.kill()
        holder.wait()
        self.env["LCARS_NOW"] = "2026-12-12T00:01:00Z"
        self.ech("stalled")
        self.ech("stalled")
        entries = self.queue()
        self.assertEqual([e["id"] for e in entries], [self.latest().name])
        self.assertEqual(json.loads((self.latest() / "publish.json").read_text())
                         .get("queued"), self.latest().name)

    # 10 ------------------------------------------------------------------
    def test_10_a_corrupt_queue_is_named_on_a_full_board(self):
        self.run_record(questions={"q-1": {
            "id": "q-1", "mission": "main", "what": "Which colour is the hull?",
            "raisedAt": 1796940001}})
        self.standup()
        control = self.ech("status")
        self.assertIn("standup publish queue: 1 waiting", control.stdout, control.stderr)
        self.assertIn("Which colour is the hull?", control.stdout)
        self.assertNotIn("unreadable", control.stdout)
        (self.data / "standups/publish-queue.json").write_text("{not json")
        status = self.ech("status")
        self.assertEqual(status.returncode, control.returncode, status.stderr)
        self.assertIn("publish queue unreadable", status.stdout)
        self.assertIn("publish-queue.json", status.stdout)
        self.assertIn("Which colour is the hull?", status.stdout,
                      "the open questions must still render")
        self.assertNotIn("waiting", status.stdout.split("publish queue unreadable")[1]
                         .splitlines()[0])
        self.assertEqual(len(status.stdout.splitlines()), len(control.stdout.splitlines()),
                         "the corrupt board is the full board, one line swapped")

    # A corrupt queue is a WARNING on the side, never the answer to the question asked.
    # "Cannot read the queue" is ONE condition, whatever its cause, so every test of it
    # runs over every shape: one shape of a many-shape fault is false confidence.
    SHAPES = ("invalid-json", "null", "binary", "empty", "wrong-shape", "directory",
              "mode-000")

    def queue_path(self):
        return self.data / "standups/publish-queue.json"

    def break_queue(self, shape):
        path = self.queue_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            path.unlink()
        if shape == "directory":
            path.mkdir()
        elif shape == "mode-000":
            path.write_text('{"entries": []}\n')
            path.chmod(0)
        else:
            path.write_bytes({"invalid-json": b"{not json", "null": b"null",
                              "binary": b"\xff\xfe\x00\x81garbage", "empty": b"",
                              "wrong-shape": b'{"entries": "nope"}'}[shape])
        # The shape must really be unreadable to this process, or the test proves nothing.
        try:
            entries = json.loads(path.read_text())["entries"]
            readable = isinstance(entries, list) and all(isinstance(e, dict) for e in entries)
        except Exception:
            readable = False
        self.assertFalse(readable, f"{shape} queue is readable; the test would prove nothing")
        return self.fingerprint()

    def fingerprint(self):
        path = self.queue_path()
        try:
            body = path.read_bytes()
        except OSError:
            body = None
        return path.is_dir(), path.stat().st_mode, body

    def corrupt_queue(self):
        self.break_queue("invalid-json")

    def working_publisher(self):
        publisher = self.bin / "artifact-ok"
        publisher.write_text(
            "#!/bin/sh\necho '{\"id\": \"art-1\", \"url\": \"" + URL + "\"}'\n")
        publisher.chmod(0o755)
        self.env["LCARS_ARTIFACT_BIN"] = str(publisher)

    def unmet(self):
        return subprocess.run(["python3", str(CLOCK), "unmet", str(self.data)],
                              capture_output=True, text=True, env=self.env, timeout=20)

    # 11 ------------------------------------------------------------------
    def test_11_a_corrupt_queue_never_blocks_a_working_publisher(self):
        for shape in self.SHAPES:
            with self.subTest(shape=shape):
                self.setUp()
                self.run_record()
                self.working_publisher()
                control = self.standup()
                self.assertIn(control.returncode, (0, 2), control.stderr)
                receipt = json.loads((self.latest() / "publish.json").read_text())
                self.assertEqual((receipt["status"], receipt["url"]), ("published", URL))
                self.assertNotIn("unreadable", control.stderr)
                before = self.break_queue(shape)
                self.env["LCARS_NOW"] = "2026-12-12T00:01:00Z"
                result = self.standup()
                self.assertIn(result.returncode, (0, 2), result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                receipt = json.loads((self.latest() / "publish.json").read_text())
                self.assertEqual((receipt["status"], receipt["url"]), ("published", URL),
                                 "a broken side-file must not stop a publish that succeeds")
                self.assertIn(URL, result.stdout)
                self.assertIn("publish queue unreadable", result.stderr,
                              "the warning rides alongside")
                self.assertIn("publish-queue.json", receipt["queueWarning"])
                self.assertNotIn("kept file", result.stderr)
                # The heartbeat reads the same queue: a warning beside it, never a crash.
                self.env["LCARS_NOW"] = "2026-12-12T00:02:00Z"
                heartbeat = self.ech("stalled")
                self.assertEqual(heartbeat.returncode, 0, heartbeat.stdout + heartbeat.stderr)
                self.assertNotIn("Traceback", heartbeat.stdout + heartbeat.stderr)
                self.assertIn("publish queue unreadable", heartbeat.stderr)
                self.assertEqual(self.fingerprint(), before, "the queue is never rewritten")

    # 12 ------------------------------------------------------------------
    def test_12_a_run_that_never_needs_the_queue_is_unaffected_by_it(self):
        for shape in self.SHAPES:
            with self.subTest(shape=shape):
                self.setUp()
                self.run_record(destination="file",
                                report={"destination": "file", "required": True})
                self.assertIn(self.standup().returncode, (0, 2))
                self.env["LCARS_NOW"] = "2026-12-12T00:01:00Z"
                outcomes = {}
                for state in ("valid", shape):
                    if state == "valid":
                        self.queue_path().parent.mkdir(parents=True, exist_ok=True)
                        self.queue_path().write_text('{"entries": []}\n')
                    else:
                        self.break_queue(shape)
                    heartbeat = self.ech("stalled")
                    unmet = self.unmet()
                    outcomes[state] = heartbeat
                    self.assertEqual(heartbeat.returncode, 0,
                                     heartbeat.stdout + heartbeat.stderr)
                    self.assertNotIn("Traceback", heartbeat.stdout + heartbeat.stderr)
                    self.assertNotIn("reporting obligation", heartbeat.stderr)
                    self.assertEqual((unmet.returncode, unmet.stdout), (0, ""), unmet.stderr)
                self.assertEqual(outcomes[shape].stdout, outcomes["valid"].stdout,
                                 "the heartbeat's report is unchanged by a side-file "
                                 "it never used")
                self.assertNotIn("unreadable", outcomes["valid"].stderr)
                self.assertIn("publish queue unreadable", outcomes[shape].stderr)

    # 13 ------------------------------------------------------------------
    def test_13_a_failed_publish_names_its_real_reason_before_the_queue_fault(self):
        real = "LCARS_ARTIFACT_BIN is unset"

        def clean(result, receipt):
            """The control's claim: queued, and no queue fault named anywhere."""
            return (bool(receipt.get("queued")) and "queueError" not in receipt
                    and "queueWarning" not in receipt
                    and "unreadable" not in result.stderr
                    and "could not queue" not in result.stderr)

        for shape in self.SHAPES:
            with self.subTest(shape=shape):
                self.setUp()
                self.run_record(report={"destination": "artifact", "required": True})
                # Clean control: same run, same missing publisher, a healthy queue.
                control = self.standup()
                self.assertIn(control.returncode, (0, 2), control.stderr)
                first = json.loads((self.latest() / "publish.json").read_text())
                self.assertEqual(first["status"], "file")
                self.assertIn(real, first["reason"])
                self.assertIn(real, control.stderr)
                self.assertTrue(clean(control, first), control.stderr)
                self.assertEqual([e["id"] for e in self.queue()], [first["queued"]])
                control_unmet = self.unmet()
                self.assertEqual(control_unmet.returncode, 0, control_unmet.stderr)
                self.assertIn("unmet reporting obligation", control_unmet.stdout)
                self.assertNotIn("unreadable", control_unmet.stdout)

                before = self.break_queue(shape)
                self.env["LCARS_NOW"] = "2026-12-12T00:01:00Z"
                result = self.standup()
                self.assertIn(result.returncode, (0, 2), result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                receipt = json.loads((self.latest() / "publish.json").read_text())
                # The control's check discriminates: it fails on this run.
                self.assertFalse(clean(result, receipt),
                                 "the control check cannot tell a broken queue apart")
                self.assertEqual(receipt["status"], "file")
                self.assertIn(real, receipt["reason"],
                              "the caller is told why it did not publish")
                self.assertNotIn("publish-queue.json", receipt["reason"])
                self.assertNotIn("queued", receipt)
                fault = receipt["queueError"]
                self.assertIn("publish-queue.json", fault)
                self.assertIn(real, result.stderr)
                self.assertIn(fault, result.stderr)
                self.assertLess(result.stderr.index(real), result.stderr.index(fault),
                                "the queue fault is secondary")
                self.assertEqual(self.fingerprint(), before,
                                 "a corrupt queue is never silently overwritten")
                # The heartbeat headline is the same real reason, the queue fault beside it.
                self.env["LCARS_NOW"] = "2026-12-12T00:02:00Z"
                heartbeat = self.ech("stalled")
                self.assertNotIn("Traceback", heartbeat.stdout + heartbeat.stderr)
                self.assertIn(real, heartbeat.stdout + heartbeat.stderr)
                # The done-gate reads the queue for the control's queued receipt.
                unmet = self.unmet()
                self.assertEqual(unmet.returncode, 0, unmet.stderr)
                self.assertNotIn("Traceback", unmet.stderr)
                self.assertIn("unmet reporting obligation", unmet.stdout)
                self.assertIn("publish queue unreadable", unmet.stdout)
                self.assertEqual(self.fingerprint(), before)

if __name__ == "__main__":
    unittest.main(verbosity=2)
