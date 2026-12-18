"""S394: public health and recovery controls, using owned local processes."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request


ROOT = Path.cwd()
SKILLS = Path(os.environ.get("LCARS_S394_SKILLS", str(ROOT / "skills")))
HEALTH = SKILLS / "lcars-run/mission-health.py"


class Recovery(unittest.TestCase):
    def setUp(self):
        Path(".s394/tmp").mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=".s394/tmp", prefix="health-")
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()
        self.mission = self.repo / ".git/lcars/missions/m-001"
        self.mission.mkdir(parents=True)
        self.write_state(stage="implement", awaitingHuman=False)
        self.env = dict(os.environ, LCARS_HEALTH_GRACE="2",
                        LCARS_RECOVERY_INTERVAL="0.03", LCARS_RECOVERY_BACKOFF="0.2",
                        LCARS_RECOVERY_BACKOFF_MAX="0.3")
        self.driver = self.repo / "driver.sh"
        self.driver.write_text(
            "#!/bin/sh\npython3 - <<'PY'\nimport json, time\n"
            "with open('attempts', 'a') as f: print(time.time(), file=f)\n"
            "with open('.git/lcars/missions/m-001/events.jsonl', 'a') as f:\n"
            " print(json.dumps({'type':'stage_start','ts':time.time()}), file=f)\n"
            "PY\nexit 1\n")
        self.notify = self.repo / "notify.sh"
        self.notify.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> notifications\n")
        self.notify.chmod(0o755)
        self.env["LCARS_NOTIFY"] = str(self.notify)
        self.processes = []
        self.addCleanup(self.stop_processes)

    def stop_processes(self):
        for process in reversed(self.processes):
            if process.poll() is None:
                try:
                    self.assertEqual(self.ppid(process.pid), os.getpid())
                    process.send_signal(signal.SIGSTOP)
                    self.kill_descendants(process.pid)
                    process.kill()
                except (ProcessLookupError, subprocess.CalledProcessError):
                    pass
            process.wait(timeout=5)
        (self.mission / "state.json").unlink(missing_ok=True)
        lock_path = self.mission / "recovery.lock"
        if lock_path.exists():
            with lock_path.open("a") as lock:
                def released():
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        return False
                    return True
                self.until(released)

    def supervise(self):
        process = subprocess.Popen([
            sys.executable, str(HEALTH), "supervise",
            "--mission-dir", str(self.mission), "--repo", str(self.repo),
            "--run-bin", str(self.driver),
        ], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.processes.append(process)
        return process

    def until(self, predicate, seconds=5):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.02)
        self.fail("condition not observed before deadline")

    def attempts(self):
        path = self.repo / "attempts"
        return len(path.read_text().splitlines()) if path.exists() else 0

    def write_state(self, **state):
        (self.mission / "state.json").write_text(json.dumps({
            "id": "m-001", **state,
        }, indent=2) + "\n")

    def health(self):
        return json.loads(subprocess.check_output([
            sys.executable, str(HEALTH), "health",
            "--mission-dir", str(self.mission),
        ], text=True))

    def test_dead_drive_is_stopped_not_working(self):
        drive = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.processes.append(drive)
        (self.mission / "drive.pid").write_text(f"{drive.pid}\n")
        self.assertEqual(self.ppid(drive.pid), os.getpid())
        drive.kill()
        drive.wait(timeout=5)
        self.assertEqual(self.health()["condition"], "stopped")

    def test_waiting_uses_state_not_stale_pending(self):
        (self.mission / "pending.json").write_text('{"question":"obsolete failure"}')
        self.assertEqual(self.health()["condition"], "stopped")
        self.write_state(stage="implement", awaitingHuman=True)
        answer = self.health()
        self.assertEqual(answer["condition"], "waiting-human")
        self.assertFalse(answer["canResume"])
        self.write_state(stage="verify", awaitingHuman=False)
        self.assertEqual(self.health()["condition"], "review")
        self.write_state(stage="done")
        self.assertEqual(self.health()["condition"], "complete")

    def test_live_driver_expires_without_progress(self):
        self.assertEqual(self.health()["condition"], "stopped")
        (self.mission / "drive.pid").write_text(f"{os.getpid()}\n2000-01-01T00:00:00Z\n")
        events = self.mission / "events.jsonl"
        events.write_text(json.dumps({"type": "stage_start", "ts": time.time()}) + "\n")
        self.assertEqual(self.health()["condition"], "working")
        events.write_text(json.dumps({"type": "stage_start", "ts": 1}) + "\n" +
                          json.dumps({"type": "heartbeat", "ts": time.time()}) + "\n")
        answer = self.health()
        self.assertEqual(answer["condition"], "unknown")
        self.assertFalse(answer["canResume"])

    def test_no_progress_backs_off_and_notifies_once(self):
        self.write_state(stage="implement", failedReason="worker exited", awaitingHuman=False)
        self.assertEqual(self.health()["condition"], "stopped")
        first = self.supervise()
        second = self.supervise()
        self.until(lambda: self.attempts() == 1)
        time.sleep(0.09)
        self.assertEqual(self.attempts(), 1)
        self.until(lambda: (self.repo / "notifications").exists())
        first.wait(timeout=5)
        second.wait(timeout=5)
        self.assertEqual(self.attempts(), 3)
        record = json.loads((self.mission / "recovery.json").read_text())
        self.assertTrue(record["notified"])
        attempts = list(map(float, (self.repo / "attempts").read_text().splitlines()))
        self.assertGreaterEqual(attempts[1] - attempts[0], 0.18)
        self.assertGreaterEqual(attempts[2] - attempts[1], 0.28)
        self.assertLessEqual(record["nextRetryAt"] - attempts[-1], 0.3)
        (self.mission / "pending.json").write_text('{"question":"stale retry error"}')
        self.supervise().wait(timeout=5)
        self.assertEqual(self.attempts(), 3)
        self.assertEqual(len((self.repo / "notifications").read_text().splitlines()), 1)

    def test_healthy_driver_is_never_disturbed(self):
        self.assertEqual(self.health()["condition"], "stopped")
        (self.mission / "drive.pid").write_text(f"{os.getpid()}\n")
        (self.mission / "events.jsonl").write_text(
            json.dumps({"type": "stage_start", "ts": time.time()}) + "\n")
        self.assertEqual(self.health()["condition"], "working")
        self.ordinary_verb()
        self.supervise()
        time.sleep(0.15)
        self.assertEqual(self.attempts(), 0)
        self.assertFalse((self.repo / "notifications").exists())
        os.kill(os.getpid(), 0)
        (self.mission / "stage.pid").write_text(f"999999999\n{os.getpid()}\n")
        (self.mission / "drive.pid").unlink()
        self.assertEqual(self.health()["condition"], "working")
        time.sleep(0.1)
        self.assertEqual(self.attempts(), 0)

    def test_human_waits_then_recorded_answer_is_automatically_consumed(self):
        self.write_state(stage="implement", awaitingHuman=True)
        (self.mission / "pending.json").write_text(
            json.dumps({"stage": "implement", "questions": ["Retry?"]}))
        self.driver.write_text(
            "#!/bin/sh\nprintf 'resumed\\n' >> attempts\n"
            "python3 -c 'import json; from pathlib import Path; "
            "p=Path(\".git/lcars/missions/m-001/state.json\"); "
            "s=json.loads(p.read_text()); s[\"stage\"]=\"done\"; "
            "p.write_text(json.dumps(s))'\n")
        self.assertEqual(self.health()["condition"], "waiting-human")
        self.ordinary_verb()
        process = self.supervise()
        time.sleep(0.15)
        self.assertEqual(self.attempts(), 0)
        # The real answer writer, with only its optional synchronous re-exec off.
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        result = subprocess.run([
            "bash", str(ROOT / "skills/lcars-respond/respond.sh"), "answer",
            "--mission", "m-001", "--answer", "Retry now.", "--no-change",
        ], cwd=self.repo, env=dict(self.env, LCARS_GH_BIN="false",
                                  LCARS_RESPOND_RESUME="0"),
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        process.wait(timeout=5)
        self.assertEqual(self.health()["condition"], "complete")
        self.assertEqual(self.attempts(), 1)
        self.assertTrue((self.mission / "answers.json").exists())

    def test_finished_review_is_not_relaunched(self):
        self.write_state(stage="verify")
        self.assertEqual(self.health()["condition"], "review")
        self.ordinary_verb()
        for _ in range(3):
            self.supervise().wait(timeout=5)
        self.assertEqual(self.attempts(), 0)
        self.assertFalse((self.repo / "notifications").exists())

    def test_status_surfaces_health_separately_from_stage(self):
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        result = subprocess.run(
            ["bash", str(SKILLS / "lcars-status/status.sh")],
            cwd=self.repo, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("implement", result.stdout)
        self.assertIn("health: stopped", result.stdout)
        self.assertIn("stalled / unsupervised", result.stdout)

    def ordinary_verb(self, verb="status"):
        if not (self.repo / ".git/HEAD").exists():
            subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        script = {"status": "lcars-status/status.sh",
                  "answer": "lcars-answer/answer.sh",
                  "lcars": "lcars/lcars.sh"}[verb]
        result = subprocess.run(
            ["bash", str(SKILLS / script)], cwd=self.repo,
            env=dict(self.env, LCARS_RUN_SCRIPT=str(self.driver),
                     LCARS_GH_BIN="false", LCARS_VERSION_CHECK="0"),
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_later_ordinary_verbs_share_persisted_retry_budget(self):
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        (self.mission / "events.jsonl").write_text(
            json.dumps({"type": "stage_start", "ts": 1}) + "\n")
        # Every verb is a new process; none may mint a fresh recovery budget.
        self.env.update(LCARS_RECOVERY_BACKOFF="0.5",
                        LCARS_RECOVERY_BACKOFF_MAX="0.7")
        self.ordinary_verb()
        self.until(lambda: self.attempts() == 1)
        for verb in ("answer", "status", "lcars") * 7:
            self.ordinary_verb(verb)
            time.sleep(0.1)
        self.assertEqual(self.attempts(), 3)
        record = json.loads((self.mission / "recovery.json").read_text())
        self.assertEqual(record["attempts"], 3)
        self.assertTrue(record["notified"])
        attempts = list(map(float, (self.repo / "attempts").read_text().splitlines()))
        self.assertGreaterEqual(attempts[1] - attempts[0], 0.45)
        self.assertGreaterEqual(attempts[2] - attempts[1], 0.65)
        self.assertEqual(len((self.repo / "notifications").read_text().splitlines()), 1)

    def test_unknown_live_owner_is_not_killed_and_notifies_once(self):
        (self.mission / "drive.pid").write_text(f"{os.getpid()}\n")
        self.assertEqual(self.health()["condition"], "unknown")
        self.supervise()
        self.until(lambda: (self.repo / "notifications").exists())
        time.sleep(0.12)
        self.assertEqual(self.attempts(), 0)
        self.assertEqual(len((self.repo / "notifications").read_text().splitlines()), 1)
        os.kill(os.getpid(), 0)

    def test_parent_stand_down_prevents_recovery(self):
        parent = self.mission.parent / "parent"
        parent.mkdir()
        (parent / "xo-stop").touch()
        self.write_state(stage="implement", parentMission="parent")
        self.assertEqual(self.health()["condition"], "paused")
        self.ordinary_verb()
        self.supervise().wait(timeout=5)
        self.assertEqual(self.attempts(), 0)

    def test_unreadable_state_escalates_once_without_hiring(self):
        (self.mission / "state.json").write_text("{broken")
        self.assertEqual(self.health()["condition"], "unknown")
        self.supervise()
        self.until(lambda: (self.repo / "notifications").exists())
        time.sleep(0.12)
        self.assertEqual(self.attempts(), 0)
        self.assertEqual(len((self.repo / "notifications").read_text().splitlines()), 1)

    def test_corrupt_retry_budget_escalates_instead_of_resetting(self):
        self.assertEqual(self.health()["condition"], "stopped")
        (self.mission / "recovery.json").write_text("{broken")
        self.supervise().wait(timeout=5)
        self.assertEqual(self.attempts(), 0)
        self.assertIn("retry budget is unknown",
                      (self.repo / "notifications").read_text())
        self.supervise().wait(timeout=5)
        self.assertEqual(len((self.repo / "notifications").read_text().splitlines()), 1)

    def test_daemon_recovers_abandoned_answer_but_read_only_never_drives(self):
        self.assertEqual(self.health()["condition"], "stopped")
        (self.mission / "answers.json").write_text('{"answers":[{"answer":"go"}]}')
        fresh = self.mission.parent / "m-new"
        fresh.mkdir()
        (fresh / "state.json").write_text('{"stage":"implement"}')
        self.driver.write_text(
            "#!/bin/sh\nprintf 'resumed\\n' >> attempts\n"
            "python3 -c 'import json; from pathlib import Path; "
            "p=Path(\".git/lcars/missions/m-001/state.json\"); "
            "s=json.loads(p.read_text()); s[\"stage\"]=\"done\"; "
            "p.write_text(json.dumps(s))'\n")
        shutil.copy2(HEALTH, self.repo / "mission-health.py")
        env = dict(self.env, PYTHONPATH=str(ROOT / "web"),
                   LCARS_RUN_SCRIPT=str(self.driver), LCARS_WORKER_BIN="true",
                   LCARS_VERSION_CHECK="0", LCARS_OWNER_WARM="0",
                   LCARS_REMOTE_OVERLAY="0", LCARS_GH_BIN="false",
                   LCARS_SERVE_NO_OPEN="1")
        for read_only in (True, False):
            route = self.repo / ".git/lcars/viewscreen.json"
            route.unlink(missing_ok=True)
            with (self.repo / "server.log").open("a") as log:
                server = subprocess.Popen(
                    [sys.executable, "-m", "lcars_serve", "--repo-root", str(self.repo),
                     "--port", "0", *(["--read-only"] if read_only else [])],
                    env=env, stdin=subprocess.DEVNULL,
                    stdout=log, stderr=subprocess.STDOUT)
            self.processes.append(server)
            self.until(lambda: route.exists() or server.poll() is not None)
            self.assertTrue(route.exists(), (self.repo / "server.log").read_text())
            url = json.loads(route.read_text())["url"]
            with urllib.request.urlopen(url, timeout=5) as response:
                self.assertEqual(response.status, 200)
            if read_only:
                with urllib.request.urlopen(url + "api/board", timeout=5) as response:
                    cards = json.load(response)["missions"]
                card = next(card for card in cards if card["id"] == "m-001")
                self.assertEqual(card["health"]["condition"], "stopped")
                self.assertIn("stalled / unsupervised", card["health"]["reason"])
                self.assertFalse(card["running"])
                payload = self.repo / "card.json"
                payload.write_text(json.dumps(card))
                rendered = subprocess.check_output([
                    "node", str(ROOT / "web/tests/board_card_harness.js"),
                    str(payload), "readonly"], text=True, timeout=10)
                self.assertIn("STALLED / UNSUPERVISED", rendered)
                time.sleep(0.15)
                self.assertEqual(self.attempts(), 0)
            else:
                self.until(lambda: self.attempts() == 1)
                self.until(lambda: self.health()["condition"] == "complete")
                time.sleep(0.1)
                self.assertEqual(self.attempts(), 1)
            self.assertEqual(self.ppid(server.pid), os.getpid())
            server.terminate()
            server.wait(timeout=5)

    def test_killed_real_drive_with_recorded_answer_resumes_to_verify(self):
        self.real_drive_recovery()

    def test_all_dead_later_status_recovers_real_drive_to_verify(self):
        self.real_drive_recovery(all_dead=True)

    def real_drive_recovery(self, all_dead=False):
        run = SKILLS / "lcars-run/run.sh"
        for args in (("init", "-q", "-b", "lcars/m-001"),
                     ("config", "user.name", "Fixture"),
                     ("config", "user.email", "fixture@example.invalid"),
                     ("config", "commit.gpgsign", "false")):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True)
        runner = self.repo / "check.py"
        runner.write_text(
            "from pathlib import Path\nimport time\n"
            "p=Path(__file__).parent/'runner-entered'\n"
            "if not p.exists():\n"
            " p.write_text('waiting in stage gate')\n"
            " while True: time.sleep(0.1)\n"
            "print('1 passed')\n")
        (self.repo / "CONTEXT.md").write_text("# Fixture\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "check.py", "CONTEXT.md"],
                       check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-qm", "fixture"],
                       check=True)
        self.write_state(stage="implement", awaitingHuman=False,
                         branch="lcars/m-001", parentMission="parent")
        (self.mission / "answers.json").write_text(json.dumps({
            "answers": [{"stage": "implement", "answer": "Retry the finished ticket."}],
        }))
        (self.mission / "pending.json").write_text('{"question":"obsolete"}')
        (self.mission / "waves.json").write_text(json.dumps([
            {"wave": 1, "tickets": [{"id": "t-001", "issue": None}]}], indent=2))
        ticket = self.mission / "tickets/t-001"
        ticket.mkdir(parents=True)
        (ticket / "result.json").write_text('{\n  "passed": true\n}\n')
        (ticket / "proof-tests.sha256").write_text(
            hashlib.sha256(runner.read_bytes()).hexdigest() + "  check.py\n")
        (self.repo / ".git/lcars/config.json").write_text(json.dumps({
            "testCommand": f"python3 {runner}",
        }, indent=2))
        env = dict(self.env, LCARS_GH_BIN="false", LCARS_WORKER_BIN="true",
                   LCARS_WORKER_CLI="claude", LCARS_OWNER_ENFORCE="0",
                   LCARS_VERSION_CHECK="0", LCARS_COMMENT_HEARTBEAT="0",
                   LCARS_HEALTH_GRACE="30", TMPDIR=str(self.repo))
        with (self.repo / "original-drive.log").open("w") as log:
            drive = subprocess.Popen(
                ["bash", str(run), "drive", "--mission", "m-001"],
                cwd=self.repo, env=env, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT)
        self.processes.append(drive)
        self.addCleanup(self.kill_descendants, drive.pid)
        self.until(lambda: (self.repo / "runner-entered").exists()
                   or drive.poll() is not None, seconds=20)
        self.assertTrue((self.repo / "runner-entered").exists(),
                        (self.repo / "original-drive.log").read_text())
        self.assertEqual(self.health()["condition"], "working")
        self.assertTrue((self.mission / "answers.json").exists())
        # Stop only this test's drive and the stage descendants it started.
        owner, stage = map(int, (self.mission / "stage.pid").read_text().splitlines())
        self.addCleanup(self.cleanup_stage, owner, stage)
        self.assertEqual(self.ppid(drive.pid), os.getpid())
        self.assertEqual(self.ppid(stage), owner)
        if all_dead:
            self.kill_descendants(drive.pid)
            drive.kill()
            drive.wait(timeout=5)
            self.assertEqual(self.health()["condition"], "stopped")
            self.driver = run
            self.env.update(env)
            self.assertIn("stalled / unsupervised", self.ordinary_verb())
        else:
            os.kill(stage, signal.SIGSTOP)
            os.kill(drive.pid, signal.SIGKILL)
            drive.wait(timeout=5)
            self.assertEqual(self.health()["condition"], "working")  # orphan stage is owned
            self.kill_descendants(stage)
            os.kill(stage, signal.SIGKILL)
        self.until(lambda: json.loads((self.mission / "state.json").read_text())
                   .get("stage") == "verify", seconds=25)
        self.until(lambda: '"type":"stage_done"' in
                   (self.mission / "events.jsonl").read_text())
        if all_dead:
            self.ordinary_verb()
        record = json.loads((self.mission / "recovery.json").read_text())
        self.assertEqual(record["attempts"], 1 if all_dead else 0)
        events = [json.loads(line) for line in
                  (self.mission / "events.jsonl").read_text().splitlines()]
        self.assertGreaterEqual(sum(e["type"] == "stage_start" for e in events), 2)
        self.assertTrue(any(e["type"] == "stage_done" for e in events))
        self.assertEqual(self.health()["condition"], "review")
        self.assertFalse((self.mission / "answers.json").exists())
        self.assertFalse((self.repo / "notifications").exists())
        self.until(lambda: not (self.mission / "drive.pid").exists())

    def ppid(self, pid):
        return int(subprocess.check_output(
            ["ps", "-p", str(pid), "-o", "ppid="], text=True).strip())

    def cleanup_stage(self, owner, stage):
        try:
            if self.ppid(stage) == owner:
                self.kill_descendants(stage)
                os.kill(stage, signal.SIGKILL)
        except (ProcessLookupError, subprocess.CalledProcessError):
            pass

    def kill_descendants(self, root):
        rows = subprocess.check_output(["ps", "-axo", "pid=,ppid="], text=True)
        children = {}
        for line in rows.splitlines():
            pid, parent = map(int, line.split())
            children.setdefault(parent, []).append(pid)
        def stop(parent):
            for pid in children.get(parent, []):
                stop(pid)
                try:
                    self.assertEqual(self.ppid(pid), parent)
                    os.kill(pid, signal.SIGKILL)
                except (ProcessLookupError, subprocess.CalledProcessError):
                    pass
        stop(root)


class MutationProof(unittest.TestCase):
    def tree(self):
        Path(".s394/tmp").mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=".s394/tmp", prefix="mutant-")
        self.addCleanup(tmp.cleanup)
        tree = Path(tmp.name).resolve() / "skills"
        tree.mkdir()
        for directory in (ROOT / "skills").iterdir():
            target = tree / directory.name
            if directory.name in {"lcars-run", "lcars-status", "lcars-answer", "lcars"}:
                target.mkdir()
                for source in directory.iterdir():
                    if source.name in {"run.sh", "mission-health.py", "status.sh",
                                       "answer.sh", "lcars.sh"}:
                        shutil.copy2(source, target / source.name)
                    else:
                        (target / source.name).symlink_to(source)
            else:
                target.symlink_to(directory, target_is_directory=directory.is_dir())
        return tree

    def probe(self, tree, selector):
        report = tree.parent / "results.json"
        result = subprocess.run(
            [sys.executable, str(ROOT / "tests/lib/stall-recovery.py"), selector, "-q"],
            env=dict(os.environ, LCARS_S394_SKILLS=str(tree),
                     LCARS_S394_RESULTS=str(report)),
            capture_output=True, text=True, timeout=70)
        self.assertTrue(report.exists(), result.stdout + result.stderr)
        evidence = json.loads(report.read_text())
        self.assertNotEqual(result.returncode, 0, "mutant survived\n" + result.stderr)
        self.assertFalse(evidence["errors"], result.stderr)
        return evidence

    def mutate(self, tree, name, before, after):
        path = tree / name
        source = path.read_text()
        self.assertEqual(source.count(before), 1, before)
        path.write_text(source.replace(before, after))

    def test_static_health_breaks_every_control(self):
        tree = self.tree()
        self.mutate(tree, "lcars-run/mission-health.py", "def health(mission):",
                    'def health(mission):\n'
                    '    return {"condition":"working","canResume":False,"reason":None}')
        evidence = self.probe(tree, "Recovery")
        expected = unittest.defaultTestLoader.getTestCaseNames(Recovery)
        self.assertEqual(sorted(evidence["failures"]), expected)
        print(f"static-health mutation: {len(expected)}/{len(expected)} controls failed")

    def test_policy_mutations(self):
        variants = [
            ("no automatic supervisor", "lcars-run/run.sh",
             'if [ "$STEP" != 1 ] && [ "${LCARS_RECOVERY_CHILD:-0}" != 1 ]; then',
             "if false; then", "test_killed_real_drive_with_recorded_answer_resumes_to_verify"),
            ("no back-off", "lcars-run/mission-health.py",
             'if time.time() >= record["nextRetryAt"]:', "if True:",
             "test_no_progress_backs_off_and_notifies_once"),
            ("no delay ceiling", "lcars-run/mission-health.py",
             'min(maximum, base * (2 ** record["attempts"]))',
             'base * (2 ** record["attempts"])',
             "test_no_progress_backs_off_and_notifies_once"),
            ("no retry cap", "lcars-run/mission-health.py",
             'if record["attempts"] >= 3:', 'if record["attempts"] >= 30:',
             "test_no_progress_backs_off_and_notifies_once"),
            ("starts buy more retries", "lcars-run/mission-health.py",
             "if kind in PROGRESS_EVENTS:", 'if kind in PROGRESS_EVENTS or kind == "stage_start":',
             "test_no_progress_backs_off_and_notifies_once"),
            ("no escalation", "lcars-run/mission-health.py",
             'if record.get("notified"):', "if True:",
             "test_no_progress_backs_off_and_notifies_once"),
            ("duplicate escalation", "lcars-run/mission-health.py",
             'if record.get("notified"):', "if False:",
             "test_no_progress_backs_off_and_notifies_once"),
            ("resume live drivers", "lcars-run/mission-health.py",
             '"canResume": condition == "stopped",',
             '"canResume": condition in {"stopped", "working"},',
             "test_healthy_driver_is_never_disturbed"),
            ("resume human gates", "lcars-run/mission-health.py",
             '"canResume": condition == "stopped",',
             '"canResume": condition in {"stopped", "waiting-human"},',
             "test_human_waits_then_recorded_answer_is_automatically_consumed"),
            ("relaunch Verify", "lcars-run/mission-health.py",
             'elif stage == "verify":\n        condition = "review"',
             'elif stage == "verify":\n        condition = "stopped"',
             "test_finished_review_is_not_relaunched"),
            ("health never expires", "lcars-run/mission-health.py",
             "time.time() - latest <= grace", "True",
             "test_live_driver_expires_without_progress"),
            ("stale pending controls health", "lcars-run/mission-health.py",
             'elif state.get("awaitingHuman") is True:',
             'elif state.get("awaitingHuman") is True or (mission / "pending.json").exists():',
             "test_waiting_uses_state_not_stale_pending"),
            ("ignore surviving stage", "lcars-run/mission-health.py",
             ', mission / "stage.pid"):', "):",
             "test_killed_real_drive_with_recorded_answer_resumes_to_verify"),
            ("no abandoned-mission scan", "lcars-run/mission-health.py",
             "def watch(missions, repo, run_bin, stop):",
             "def watch(missions, repo, run_bin, stop):\n    return",
             "test_daemon_recovers_abandoned_answer_but_read_only_never_drives"),
            ("corrupt budget resets retries", "lcars-run/mission-health.py",
             "except ValueError as error:\n        reason =",
             "except ValueError as error:\n        return {}\n        reason =",
             "test_corrupt_retry_budget_escalates_instead_of_resetting"),
            ("ordinary trigger bypasses persisted budget", "lcars-run/mission-health.py",
             "        supervise(mission, repo, run_bin, once=True)",
             '        (mission / "recovery.json").unlink(missing_ok=True)\n'
             "        supervise(mission, repo, run_bin, once=True)",
             "test_later_ordinary_verbs_share_persisted_retry_budget"),
        ]
        for name, path, before, after, control in variants:
            with self.subTest(mutation=name):
                tree = self.tree()
                self.mutate(tree, path, before, after)
                self.assertEqual(self.probe(tree, f"Recovery.{control}")["failures"],
                                 [control])
                print(f"mutation killed: {name}")


if __name__ == "__main__":
    program = unittest.main(exit=False)
    if report := os.environ.get("LCARS_S394_RESULTS"):
        Path(report).write_text(json.dumps({
            "failures": [test.id().rsplit(".", 1)[-1]
                         for test, _ in program.result.failures],
            "errors": [test.id().rsplit(".", 1)[-1]
                       for test, _ in program.result.errors],
        }))
    sys.exit(not program.result.wasSuccessful())
