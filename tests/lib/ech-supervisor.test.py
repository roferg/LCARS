"""The independent ECH supervisor, exercised unattended through the shipped CLI."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from clock_harness import guard_clock_suite as setUpModule


ROOT = Path(__file__).resolve().parents[2]
PRODUCT = Path(os.environ.get("LCARS_SUPERVISOR_PRODUCT", ROOT))


class Supervisor(unittest.TestCase):
    def setUp(self):
        proof_repo = os.environ.get("LCARS_SUPERVISOR_FIXTURE_REPO")
        if proof_repo:
            self.repo = Path(proof_repo).resolve()
            self.repo.mkdir()
            self.addCleanup(shutil.rmtree, self.repo)
        else:
            self.temp = tempfile.TemporaryDirectory(prefix="s416-", dir=ROOT / "tests")
            self.addCleanup(self.temp.cleanup)
            self.repo = Path(self.temp.name)
        self.call(["git", "init", "-q", "-b", "main"])
        self.root = self.repo / ".git/lcars"
        self.mission = self.root / "missions/m-416"
        self.mission.mkdir(parents=True)
        self.job = {
            "startedAt": time.time(), "scope": ["C01"],
            "workOrder": {"id": "wo-416", "merge_policy": "wait",
                          "ceiling_policy": "park", "budget": {},
                          "reporting_cadence": "hourly"},
            "missions": {"C01": {"id": "m-416"}}, "drivers": {},
            "delegates": {},
        }
        self.save_job()
        self.state = {"id": "m-416", "title": "Supervisor proof",
                      "stage": "research", "awaitingHuman": False}
        self.save_state()
        (self.root / "config.json").write_text("{}\n")
        self.notifications = self.repo / "notifications.jsonl"
        self.hook = self.repo / "notify"
        self.hook.write_text(
            "#!/usr/bin/env python3\nimport json,sys\n"
            f"with open({str(self.notifications)!r},'a') as f:\n"
            " f.write(json.dumps(sys.argv[1:])+'\\n')\n")
        self.hook.chmod(0o755)
        self.env = dict(os.environ, LCARS_ECH_CWD=str(self.repo),
                        LCARS_NOTIFY=str(self.hook), LCARS_ECH_AS="",
                        LCARS_ECH_CALLER="", LCARS_VERSION_CHECK="0",
                        PYTHONDONTWRITEBYTECODE="1",
                        LCARS_RUN_BIN=str(PRODUCT / "skills/lcars-run/run.sh"))
        self.processes = []
        self.addCleanup(self.stop)

    def call(self, args, **kwargs):
        return subprocess.run(args, cwd=self.repo, capture_output=True,
                              text=True, timeout=15, **kwargs)

    def ech(self, *args):
        return self.call(["bash", str(PRODUCT / "skills/lcars-eeh/ech.sh"),
                          *map(str, args)], env=self.env)

    def save_job(self):
        (self.root / "autopilot.json").write_text(json.dumps(self.job))

    def save_state(self):
        (self.mission / "state.json").write_text(json.dumps(self.state))

    def start(self, quiet="0.2", progress="0.3", interval="0.05"):
        self.log = (self.repo / "supervisor.log").open("w+")
        self.addCleanup(self.log.close)
        process = subprocess.Popen(
            ["bash", str(PRODUCT / "skills/lcars-eeh/ech.sh"), "supervise",
             "--interval", interval, "--quiet-seconds", quiet,
             "--progress-seconds", progress],
            cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL,
            stdout=self.log, stderr=subprocess.STDOUT)
        self.processes.append(process)
        return process

    def stop(self):
        for process in reversed(self.processes):
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=10)

    def records(self):
        path = self.root / "decisions.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def seat(self, model="correct-model"):
        directory = self.root / "delegates/d1"
        directory.mkdir(parents=True)
        (directory / "OPEN").touch()
        (directory / "BRIEF.md").write_text("Drive only the assigned Mission. Never waive a gate.\n")
        self.job["delegates"]["d1"] = {
            "id": "d1", "mission": "m-416", "unit": "C01", "status": "minted",
            "engine": "copilot", "model": model,
            "briefRel": "delegates/d1/BRIEF.md",
        }
        self.save_job()
        self.engine_calls = self.repo / "engine-calls.jsonl"
        self.engine = self.repo / "copilot"
        self.engine.write_text(
            "#!/usr/bin/env python3\nimport json,os,sys\n"
            f"with open({str(self.engine_calls)!r},'a') as f:\n"
            " f.write(json.dumps({'argv':sys.argv[1:],'seat':os.environ.get('LCARS_ECH_AS')})+'\\n')\n")
        self.engine.chmod(0o755)
        self.env["LCARS_COPILOT_BIN"] = str(self.engine)
        return directory

    def missing_cause(self, *target):
        executable = self.repo / "reporter"
        result = self.ech("supervise", "blocked", *target, "--executable", executable)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return executable

    def repair(self, executable):
        executable.write_text("#!/bin/sh\nexit 0\n")
        executable.chmod(0o755)

    def install(self):
        prefix = self.repo / "installed"
        result = self.call(["bash", str(PRODUCT / "install.sh")],
                           env=dict(self.env, LCARS_INSTALL_PREFIX=str(prefix),
                                    LCARS_COPILOT_BIN="s416-no-cli",
                                    PATH=str(prefix / "bin") + os.pathsep + self.env["PATH"]))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return prefix

    def docs(self, prefix, name, *args):
        result = self.call(["bash", str(prefix / "claude-skills/lcars-eeh/eeh.sh"),
                            "docs", *args, name], env=self.env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_installed_agent_and_indexes_resolve_to_recovery_ladder(self):
        prefix = self.install()
        agent = (prefix / "claude-agents/ech.md").read_text()
        self.assertIn("lcars-eeh docs ech-supervise", agent)
        ladder = self.docs(prefix, "ech-supervise")
        self.assertIn("wrong engine", ladder.lower())
        self.assertIn("supervise blocked", ladder)
        for name in ("delegation", "orchestration"):
            document = self.docs(prefix, name)
            self.assertIn("lcars-eeh docs ech-supervise", document)
        headings = [line for line in ladder.splitlines() if line.startswith("## ")]
        table = self.ech("playbook")
        self.assertEqual(table.returncode, 0, table.stderr)
        rows = dict(line.split("\t", 1) for line in table.stdout.splitlines())
        self.assertIn("supervise", rows)
        self.assertIn(rows["supervise"], headings)
        whole = self.docs(prefix, "ech")
        for heading in rows.values():
            self.assertIn(heading, whole.splitlines())
            part = self.docs(prefix, heading, "--part-of").strip()
            self.assertIn(heading, self.docs(prefix, part).splitlines())
        for name in set(re.findall(r"lcars-eeh docs ([a-z-]+)", agent)):
            self.assertTrue(self.docs(prefix, name).strip())

    def test_cold_drive_automatically_starts_responsive_supervision(self):
        prefix = self.install()
        self.seat()
        (self.mission / "prd.md").write_text("# Supervisor proof\n")
        run = self.repo / "run"
        run.write_text("#!/bin/sh\nexit 0\n")
        run.chmod(0o755)
        self.env.update(LCARS_ECH_AS="d1", LCARS_RUN_BIN=str(run))
        self.addCleanup(lambda: self.call(
            ["bash", str(prefix / "claude-skills/lcars-eeh/ech.sh"), "supervise", "stop"],
            env=dict(self.env, LCARS_ECH_AS="", LCARS_ECH_CALLER="")))
        self.assertFalse((self.root / "ech-supervisor-owner.json").exists())
        result = self.call(
            ["bash", str(prefix / "claude-skills/lcars-eeh/ech.sh"), "drive", "m-416"],
            env=self.env)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        time.sleep(0.8)
        status = self.call(
            ["bash", str(prefix / "claude-skills/lcars-eeh/ech.sh"), "supervise", "status"],
            env=dict(self.env, LCARS_ECH_AS="", LCARS_ECH_CALLER=""))
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        self.assertIn("UP NOW", status.stdout)
        journal = json.loads((self.root / "ech-supervisor.json").read_text())
        checked = journal["checkedAt"]
        time.sleep(5.2)
        self.assertGreater(json.loads((self.root / "ech-supervisor.json").read_text())["checkedAt"],
                           checked)

    def test_repaired_seat_restarts_once_unattended_and_keeps_verdict(self):
        self.seat()
        executable = self.missing_cause("--delegate", "d1")
        result = self.mission / "tickets/t-1/result.json"
        result.parent.mkdir(parents=True)
        result.write_text('{"passed":false}\n')
        before = result.read_bytes()
        self.start()
        self.repair(executable)
        time.sleep(1.5)
        recoveries = [row for row in self.records() if row["what"] == "ech-recovery"]
        self.assertEqual(len(recoveries), 1, (self.repo / "supervisor.log").read_text())
        self.assertEqual(recoveries[0]["rung"], 1)
        self.assertEqual(result.read_bytes(), before)
        self.assertTrue(self.engine_calls.exists(), (self.repo / "supervisor.log").read_text())
        calls = [json.loads(line) for line in self.engine_calls.read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["seat"], "d1")
        self.assertIn("correct-model", calls[0]["argv"])
        self.assertTrue(any(row["what"] == "ech-escalation" and "bound" in row["why"]
                            for row in self.records()))

    def test_wrong_model_is_relaunched_correctly_unattended(self):
        self.seat()
        with self.engine.open("a") as stream:
            stream.write("import time\nif 'wrong-model' in sys.argv: time.sleep(20)\n")
        wrong = subprocess.Popen([str(self.engine), "--model", "wrong-model"],
                                 cwd=self.repo, env=self.env, start_new_session=True)
        self.processes.append(wrong)
        time.sleep(0.1)
        registered = self.ech("supervise", "register", "--delegate", "d1",
                              "--pid", wrong.pid, "--engine", "copilot")
        self.assertEqual(registered.returncode, 0, registered.stdout + registered.stderr)
        self.start()
        time.sleep(1.7)
        self.assertIsNotNone(wrong.poll(), (self.repo / "supervisor.log").read_text())
        recoveries = [row for row in self.records() if row["what"] == "ech-recovery"]
        self.assertEqual(len(recoveries), 1)
        self.assertEqual(recoveries[0]["rung"], 2)
        calls = [json.loads(line) for line in self.engine_calls.read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        self.assertIn("correct-model", calls[-1]["argv"])
        self.assertEqual(calls[-1]["seat"], "d1")

    def test_substituted_engine_is_not_treated_as_captains_recorded_placement(self):
        self.seat()
        self.job["delegates"]["d1"].update(engineRecorded="claude", engineSubstituted=True)
        self.save_job()
        executable = self.missing_cause("--delegate", "d1")
        self.start()
        self.repair(executable)
        time.sleep(1.3)
        self.assertFalse(self.engine_calls.exists(), (self.repo / "supervisor.log").read_text())
        self.assertFalse(any(row["what"] == "ech-recovery" for row in self.records()))
        escalations = [row for row in self.records() if row["what"] == "ech-escalation"]
        self.assertEqual(len(escalations), 1)
        self.assertIn("substitut", escalations[0]["why"])

    def park(self):
        self.state.update(stage="implement", awaitingHuman=True)
        self.save_state()
        (self.mission / "work-order.json").write_text(json.dumps(self.job["workOrder"]))
        (self.mission / "pending.json").write_text(json.dumps(
            {"stage": "implement", "escalationType": "cap", "questions": ["Reporter missing"]}))
        ticket = self.mission / "tickets/t-park"
        ticket.mkdir(parents=True)
        executable = self.repo / "reporter"
        (ticket / "ceiling.json").write_text(json.dumps({
            "policy": "park", "ticket": "t-park", "attempt": 3,
            "owner": "main", "workOrderId": "wo-416", "reason": "Reporter unavailable",
            "recoveryCause": {"kind": "missing-executable", "executable": str(executable)},
        }))
        (ticket / "result.json").write_text('{"passed":false}\n')
        return ticket, executable

    def test_repaired_park_uses_release_ticket_and_never_marks_green(self):
        ticket, executable = self.park()
        before = (ticket / "result.json").read_bytes()
        registered = self.ech("supervise", "blocked", "--mission", "m-416",
                              "--ticket", "t-park", "--executable", executable)
        self.assertEqual(registered.returncode, 0, registered.stdout + registered.stderr)
        self.start()
        self.repair(executable)
        time.sleep(2)
        self.assertFalse((ticket / "ceiling.json").exists(),
                         (self.repo / "supervisor.log").read_text())
        self.assertEqual((ticket / "result.json").read_bytes(), before)
        self.assertFalse((self.mission / "pending.json").exists())
        releases = json.loads((self.mission / "decisions.json").read_text())["decisions"]
        self.assertEqual([row["policy"] for row in releases], ["release"])
        self.assertTrue(any(row.get("rung") == 3 and row["what"] == "ech-recovery"
                            for row in self.records()))

    def test_prd_gate_refuses_repaired_park_and_preserves_artifacts(self):
        ticket, executable = self.park()
        self.state.update(awaitingHuman=False, prdPending=True)
        self.save_state()
        (self.mission / "approved-plan.json").write_text('[{"id":"t-park"}]\n')
        registered = self.ech("supervise", "blocked", "--mission", "m-416",
                              "--ticket", "t-park", "--executable", executable)
        self.assertEqual(registered.returncode, 0, registered.stdout + registered.stderr)
        protected = [ticket / "ceiling.json", ticket / "result.json",
                     self.mission / "state.json", self.mission / "pending.json",
                     self.mission / "approved-plan.json"]
        before = {path: path.read_bytes() for path in protected}
        self.start()
        self.repair(executable)
        time.sleep(1.3)
        self.assertEqual({path: path.read_bytes() for path in protected}, before)
        rows = self.records()
        self.assertFalse(any(row["what"] == "ech-recovery" for row in rows))
        escalations = [row for row in rows if row["what"] == "ech-escalation"]
        self.assertEqual(len(escalations), 1)
        self.assertEqual(escalations[0]["observed"]["missions"]["m-416"]["gate"],
                         "PRD required")

    def test_unknown_stage_refuses_repaired_seat(self):
        self.seat()
        executable = self.missing_cause("--delegate", "d1")
        self.state["stage"] = "unrecognized-stage"
        self.save_state()
        self.start()
        self.repair(executable)
        time.sleep(1.3)
        self.assertFalse(self.engine_calls.exists())
        self.assertFalse(any(row["what"] == "ech-recovery" for row in self.records()))
        self.assertTrue(any(row["what"] == "ech-escalation" for row in self.records()))

    def test_done_only_mission_reports_completion_without_recovery(self):
        self.state["stage"] = "done"
        self.save_state()
        self.start()
        time.sleep(1.2)
        escalations = [row for row in self.records() if row["what"] == "ech-escalation"]
        self.assertEqual(len(escalations), 1)
        self.assertIn("complete", escalations[0]["why"].lower())
        self.assertFalse(any(row["what"] == "ech-recovery" for row in self.records()))
        self.assertEqual(len(self.notifications.read_text().splitlines()), 1)

    def test_looping_top_beats_are_not_forward_progress(self):
        beat = self.ech("beat", "main", "rechecking the same gate")
        self.assertEqual(beat.returncode, 0, beat.stdout + beat.stderr)
        self.start(quiet="10", progress="0.3")
        time.sleep(1.2)
        rows = [row for row in self.records() if row["what"] == "ech-escalation"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["observed"]["detection"], "no-progress")

    def test_genuine_failure_is_not_released_or_rewritten(self):
        ticket, executable = self.park()
        park = json.loads((ticket / "ceiling.json").read_text())
        park.pop("recoveryCause")
        park["reason"] = "The new checkout test genuinely fails"
        (ticket / "ceiling.json").write_text(json.dumps(park))
        (ticket / "gate-signal.txt").write_text("flip-flop: tip tests failed\n")
        (self.mission / "approved-plan.json").write_text('[{"id":"t-park"}]\n')
        protected = [ticket / "ceiling.json", ticket / "result.json",
                     ticket / "gate-signal.txt", self.mission / "state.json",
                     self.mission / "approved-plan.json", self.mission / "pending.json"]
        before = {path: path.read_bytes() for path in protected}
        refused = self.ech("supervise", "blocked", "--mission", "m-416",
                           "--ticket", "t-park", "--executable", executable)
        self.assertNotEqual(refused.returncode, 0)
        self.start()
        self.repair(executable)
        time.sleep(1.3)
        self.assertEqual({path: path.read_bytes() for path in protected}, before)
        rows = self.records()
        self.assertEqual(len([row for row in rows if row["what"] == "ech-escalation"]), 1)
        self.assertFalse(any(row["what"] == "ech-recovery" for row in rows))
        self.assertEqual(len(self.notifications.read_text().splitlines()), 1)

    def test_live_repaired_seat_is_not_duplicated(self):
        self.seat()
        with self.engine.open("a") as stream:
            stream.write("import time\ntime.sleep(20)\n")
        live = subprocess.Popen([str(self.engine), "--model", "correct-model"],
                                cwd=self.repo, env=self.env, start_new_session=True)
        self.processes.append(live)
        time.sleep(0.1)
        self.assertEqual(self.ech("supervise", "register", "--delegate", "d1",
                                 "--pid", live.pid, "--engine", "copilot").returncode, 0)
        executable = self.missing_cause("--delegate", "d1")
        self.start()
        self.repair(executable)
        time.sleep(1.3)
        self.assertEqual(len(self.engine_calls.read_text().splitlines()), 1,
                         (self.repo / "supervisor.log").read_text())
        self.assertIsNone(live.poll())
        self.assertTrue(any(row["what"] == "ech-escalation" for row in self.records()))

    def test_status_without_a_supervisor_reports_down_and_fails(self):
        status = self.ech("supervise", "status")
        self.assertEqual(status.stdout,
                         "supervise: DOWN / NOT RESPONSIVE (recorded pid none)\n")
        self.assertEqual(status.stderr, "")
        self.assertNotEqual(status.returncode, 0)

    def test_status_with_a_live_but_unresponsive_supervisor_fails(self):
        process = self.start(quiet="10", progress="10")
        time.sleep(0.8)
        os.kill(process.pid, signal.SIGSTOP)
        try:
            journal_path = self.root / "ech-supervisor.json"
            journal = json.loads(journal_path.read_text())
            journal["checkedAt"] = 0
            journal_path.write_text(json.dumps(journal))
            status = self.ech("supervise", "status")
            self.assertEqual(status.stdout,
                             "supervise: DOWN / NOT RESPONSIVE "
                             f"(recorded pid {process.pid})\n")
            self.assertEqual(status.stderr, "")
            self.assertNotEqual(status.returncode, 0)
        finally:
            os.kill(process.pid, signal.SIGCONT)

    def test_managed_supervisor_is_responsive_and_stop_reaps_it(self):
        launched = self.ech("supervise", "start", "--interval", "0.05",
                            "--quiet-seconds", "0.2", "--progress-seconds", "0.3")
        self.addCleanup(lambda: self.ech("supervise", "stop"))
        self.assertEqual(launched.returncode, 0, launched.stdout + launched.stderr)
        time.sleep(0.8)
        pid = json.loads((self.root / "ech-supervisor-owner.json").read_text())["pid"]
        status = self.ech("supervise", "status")
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        self.assertEqual(status.stdout, f"supervise: UP NOW (recorded pid {pid})\n")
        self.assertEqual(status.stderr, "")
        (self.mission / "state.json").write_text('{"stage":')
        stopped = self.ech("supervise", "stop")
        self.assertEqual(stopped.returncode, 0, stopped.stdout + stopped.stderr)
        status = self.ech("supervise", "status")
        self.assertEqual(status.stdout.splitlines()[0],
                         f"supervise: DOWN / NOT RESPONSIVE (recorded pid {pid})")
        self.assertIn("m-416: BROKEN: unreadable or incomplete state.json", status.stdout)
        self.assertEqual(status.stderr, "")
        self.assertNotEqual(status.returncode, 0)

    def test_recovery_ledger_is_visible_on_board_and_standup(self):
        self.seat()
        executable = self.missing_cause("--delegate", "d1")
        self.repair(executable)
        self.start()
        time.sleep(1.7)
        self.stop()
        board = self.call(
            [sys.executable, "-c",
             "import json,sys; from lcars_serve.local_adapter import LocalAdapter; "
             "print(json.dumps(LocalAdapter(sys.argv[1],read_only=True).mission('m-416')))",
             str(self.repo)], env=dict(self.env, PYTHONPATH=str(PRODUCT / "web")))
        self.assertEqual(board.returncode, 0, board.stderr)
        activity = json.loads(board.stdout)["activity"]
        rows = [row for row in activity if row["type"] == "ech-recovery"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["data"]["rung"], 1)
        self.assertIn("executable", rows[0]["text"])
        standup = self.call(
            [sys.executable, str(PRODUCT / "skills/lcars-standup/standup.py"), "--run"],
            env=self.env)
        self.assertEqual(standup.returncode, 0, standup.stdout + standup.stderr)
        document = json.loads((self.root / "standups/latest/standup.json").read_text())
        decisions = [row for row in document["decisions"]
                     if row["record"].get("what") == "ech-recovery"]
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions[0]["record"]["rung"], 1)
        self.assertEqual(decisions[0]["sources"][0]["path"], "decisions.jsonl")
        html = (self.root / "standups/latest/index.html").read_text()
        self.assertIn("ech-recovery", html)

    def test_completed_or_verify_mission_never_rehires_a_seat(self):
        self.seat()
        executable = self.missing_cause("--delegate", "d1")
        self.state["stage"] = "verify"
        self.save_state()
        self.start()
        self.repair(executable)
        time.sleep(1.2)
        self.assertFalse(self.engine_calls.exists())
        self.assertFalse(any(row["what"] == "ech-recovery" for row in self.records()))
        self.assertTrue(any(row["what"] == "ech-escalation" for row in self.records()))

    def test_other_gate_survives_even_when_park_cause_is_repaired(self):
        ticket, executable = self.park()
        registered = self.ech("supervise", "blocked", "--mission", "m-416",
                              "--ticket", "t-park", "--executable", executable)
        self.assertEqual(registered.returncode, 0, registered.stdout + registered.stderr)
        (self.mission / "pending.json").write_text(
            '{"stage":"implement","escalationType":"scope","questions":["Change scope?"]}\n')
        before = (self.mission / "pending.json").read_bytes()
        self.start()
        self.repair(executable)
        time.sleep(1.2)
        self.assertTrue((ticket / "ceiling.json").exists())
        self.assertEqual((self.mission / "pending.json").read_bytes(), before)
        self.assertTrue(json.loads((self.mission / "state.json").read_text())["awaitingHuman"])

    def test_lcars_observation_bug_escalates_once_without_patching_it(self):
        self.start(quiet="10", progress="10")
        # ⚠ DECLARED TEST EDIT — S465 FIX ROUND 1. `time.sleep(0.2)` WAS A RACE
        # AGAINST PROCESS STARTUP, and it raced a SECOND failure mode into this
        # identifier that has nothing to do with what it asserts: `main()` calls
        # `snapshot(root)` in its preamble, BEFORE the loop, so a corrupt record
        # written while the daemon is still starting kills it outright with
        # "supervise: NOT MONITORING" and the test reports 0 != 1. Measured at
        # load 17: HEAD and this session's tree BOTH fail 0 != 1, three runs
        # each, so at that load the check could not tell them apart at all.
        # Waiting for the owner receipt — written immediately before the loop —
        # is what "while supervision is running" always meant. NO ASSERTION
        # BELOW IS CHANGED, and the escalation race this identifier exists to
        # catch is still live either way round: whichever half sees the corrupt
        # record first, the captain must get ONE message.
        self.wait_for_file(self.root / "ech-supervisor-owner.json")
        result = self.mission / "tickets/t-1/result.json"
        result.parent.mkdir(parents=True)
        result.write_text('{"passed":')
        time.sleep(1)
        self.assertEqual(result.read_text(), '{"passed":')
        escalations = [row for row in self.records() if row["what"] == "ech-escalation"]
        self.assertEqual(len(escalations), 1)
        self.assertIn("LCARS observation bug", escalations[0]["why"])
        self.assertEqual(len(self.notifications.read_text().splitlines()), 1)

    # === S465 / F-T7 — ONE FAULT, ONE PING, WHICHEVER HALF SEES IT FIRST ====
    def plant_reconciler_only_crash(self):
        """A fault the RECONCILER hits and the observer cannot.

        `snapshot()` only READS, so a reconciler-only crash has to live in a
        WRITE. This plants F81's own reclassification (a parent at verify
        awaiting an answer whose only straggler is merely un-driven) over a
        state.json in the ONE-LINE shape `lcars-init/lcars-state.sh` refuses to
        edit, so `reclassify_waiting()` raises the shipped refusal out of
        `tick()` — deterministically, with no race to lose.
        """
        self.state = {"id": "m-416", "title": "Supervisor proof", "stage": "verify",
                      "awaitingHuman": True,
                      "pendingQuestion": "Re-evaluate the logged bugs before accepting."}
        self.save_state()
        (self.mission / "pending.json").write_text(json.dumps(
            {"stage": "verify", "kind": "reverify-blocked",
             "questions": ["Re-evaluate the logged bugs before accepting."]}))
        child = self.root / "missions/m-bug1"
        child.mkdir(parents=True)
        (child / "state.json").write_text(json.dumps(
            {"id": "m-bug1", "title": "Logged bug", "stage": "plan",
             "parentMission": "m-416", "type": "bug", "awaitingHuman": False}))

    def wait_for_file(self, path, limit=30.0):
        """Block until the daemon has written `path`. Never a bare sleep."""
        deadline = time.time() + limit
        while time.time() < deadline:
            if path.exists():
                return
            time.sleep(0.02)
        self.fail(f"the supervisor never wrote {path.name}: "
                  + (self.repo / "supervisor.log").read_text())

    def wait_for_journal(self, key, limit=15.0):
        path = self.root / "ech-supervisor.json"
        deadline = time.time() + limit
        while time.time() < deadline:
            try:
                if key in json.loads(path.read_text()):
                    return json.loads(path.read_text())
            except (OSError, ValueError):
                pass
            time.sleep(0.02)
        self.fail(f"the supervisor journal never recorded {key!r}")

    def test_a_reconciler_crash_is_held_for_the_observers_one_voice(self):
        """⛔ F-T7, THE REGRESSION THIS SESSION CLAIMED CURED AND HAD NOT.

        ONE corrupt result.json produced TWO pings in 11 of 12 runs:
        "LCARS reconciler bug; no repair performed: …" and then
        "LCARS observation bug; no recovery permitted: …" — the same fault
        measured twice, because `observe()` read the board before the corruption
        landed and the reconciler re-derived it after, so the journal was still
        empty and the reconciler's own exception was judged `quiet`.

        This drives that exact ORDER deterministically: the reconciler crashes
        FIRST on a fault only it can hit, and the observer's fault appears
        afterwards. The captain must get ONE escalation and ONE notification, and
        it must be the OBSERVER'S, because the observer is the voice.
        """
        self.plant_reconciler_only_crash()
        self.start(quiet="10", progress="10", interval="1")
        self.wait_for_journal("reconciledAt")
        self.assertTrue(any(row.get("action") == "reclassify-waiting"
                            for row in self.records()),
                        "the planted reconciler crash never happened")
        result = self.mission / "tickets/t-1/result.json"
        result.parent.mkdir(parents=True)
        result.write_text('{"passed":')
        time.sleep(4)
        escalations = [row for row in self.records() if row["what"] == "ech-escalation"]
        self.assertEqual(len(escalations), 1, json.dumps(escalations, indent=2))
        self.assertIn("LCARS observation bug", escalations[0]["why"])
        self.assertEqual(len(self.notifications.read_text().splitlines()), 1)

    def test_a_reconciler_only_crash_is_still_reported_once(self):
        """THE OTHER DIRECTION OF THE HOLD, so it is a hold and not a silence.

        A crash the observer never sees must still reach the captain — once,
        one iteration later. Holding it forever would have traded a double ping
        for a silent reconciler, which is the fault this row is about.
        """
        self.plant_reconciler_only_crash()
        self.start(quiet="10", progress="10", interval="0.2")
        deadline = time.time() + 20
        while time.time() < deadline:
            rows = [row for row in self.records() if row["what"] == "ech-escalation"]
            if rows:
                break
            time.sleep(0.05)
        else:
            self.fail("a reconciler-only crash was never reported at all")
        time.sleep(1.5)
        escalations = [row for row in self.records() if row["what"] == "ech-escalation"]
        self.assertEqual(len(escalations), 1, json.dumps(escalations, indent=2))
        self.assertIn("LCARS reconciler bug", escalations[0]["why"])
        self.assertFalse(escalations[0]["observed"]["observerSpoke"])
        self.assertEqual(len(self.notifications.read_text().splitlines()), 1)

    def test_broken_scoped_reference_is_visible_without_stopping_supervision(self):
        process = self.start(quiet="10", progress="10")
        time.sleep(0.3)
        archive = self.root / "archived-missions/m-416"
        archive.parent.mkdir()
        self.mission.rename(archive)
        (archive / "retirement.json").write_text('{"reason":"Fixture retirement"}')
        (archive / "retirement.json").unlink()
        before = (archive / "state.json").read_bytes()
        time.sleep(0.3)
        status = self.ech("supervise", "status")
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        self.assertIn("UP NOW", status.stdout)
        self.assertIn("m-416: BROKEN: archived with no retirement.json", status.stdout)
        journal = self.root / "ech-supervisor.json"
        checked = json.loads(journal.read_text())["checkedAt"]
        result = self.ech("record", "repairNote", "Rebind this Mission")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        time.sleep(0.2)
        self.assertGreater(json.loads(journal.read_text())["checkedAt"], checked)
        self.assertIsNone(process.poll())
        self.assertFalse(any(row["what"] == "ech-recovery" for row in self.records()))
        self.assertEqual((archive / "state.json").read_bytes(), before)

    def test_delegate_cannot_reach_the_new_recovery_path(self):
        self.seat()
        self.env["LCARS_ECH_AS"] = "d1"
        refused = self.ech("supervise", "start")
        self.assertNotEqual(refused.returncode, 0, refused.stdout + refused.stderr)
        self.assertFalse((self.root / "ech-supervisor-owner.json").exists())

    def test_spent_cause_does_not_starve_another_repaired_seat(self):
        directory = self.seat()
        shutil.copytree(directory, directory.with_name("d2"))
        self.job["delegates"]["d2"] = dict(self.job["delegates"]["d1"], id="d2")
        self.save_job()
        executable = self.missing_cause("--delegate", "d1")
        self.missing_cause("--delegate", "d2")
        self.start()
        self.repair(executable)
        time.sleep(2)
        calls = [json.loads(line) for line in self.engine_calls.read_text().splitlines()]
        self.assertEqual(sorted(row["seat"] for row in calls), ["d1", "d2"],
                         (self.repo / "supervisor.log").read_text())

    def test_live_mission_driver_prevents_recovery_hire(self):
        self.seat()
        executable = self.missing_cause("--delegate", "d1")
        driver = subprocess.Popen(["sleep", "20"])
        self.processes.append(driver)
        lock = self.mission / "driver.lock"
        lock.mkdir()
        (lock / "pid").write_text(str(driver.pid))
        self.start()
        self.repair(executable)
        time.sleep(1.2)
        self.assertFalse(self.engine_calls.exists(), (self.repo / "supervisor.log").read_text())
        self.assertFalse(any(row["what"] == "ech-recovery" for row in self.records()))
        self.assertIsNone(driver.poll())

    def test_attempt_bound_and_escalation_survive_supervisor_restart(self):
        self.seat()
        executable = self.missing_cause("--delegate", "d1")
        self.repair(executable)
        self.start()
        time.sleep(1.2)
        self.stop()
        self.start()
        time.sleep(1)
        self.assertEqual(len(self.engine_calls.read_text().splitlines()), 1)
        self.assertEqual(len([row for row in self.records()
                              if row["what"] == "ech-recovery"]), 1)
        self.assertEqual(len(self.notifications.read_text().splitlines()), 1)

    def test_new_recovery_bug_is_not_hidden_by_an_earlier_escalation(self):
        directory = self.seat()
        executable = self.missing_cause("--delegate", "d1")
        self.repair(executable)
        self.start()
        time.sleep(1.2)
        (directory / "recovery-cause.json").write_text('{"kind":')
        time.sleep(1)
        escalations = [row for row in self.records() if row["what"] == "ech-escalation"]
        self.assertEqual(len(escalations), 2)
        self.assertEqual(len(self.notifications.read_text().splitlines()), 2)
        self.assertEqual(len(self.engine_calls.read_text().splitlines()), 1)

    def test_unwritable_audit_trail_fails_closed_and_notifies_instead_of_dying_quietly(self):
        process = self.start()
        (self.root / "decisions.jsonl").write_text('{"broken":')
        time.sleep(1)
        self.assertIsNotNone(process.poll())
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual((self.root / "decisions.jsonl").read_text(), '{"broken":')
        self.assertEqual(len(self.notifications.read_text().splitlines()), 1)
        self.assertIn("NOT MONITORING", self.notifications.read_text())

    def test_quiet_top_ech_escalates_once_without_another_command(self):
        process = self.start()
        time.sleep(1.3)  # Walk away: no cycle/function/CLI calls during observation.
        self.assertIsNone(process.poll(), (self.repo / "supervisor.log").read_text())
        escalations = [row for row in self.records() if row["what"] == "ech-escalation"]
        self.assertEqual(len(escalations), 1, (self.repo / "supervisor.log").read_text())
        self.assertEqual(escalations[0]["observed"]["detection"], "quiet")
        self.assertEqual(len(self.notifications.read_text().splitlines()), 1)
        self.assertEqual(json.loads((self.mission / "state.json").read_text()), self.state)


if __name__ == "__main__":
    unittest.main(verbosity=2)
