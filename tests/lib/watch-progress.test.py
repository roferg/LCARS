"""S407: recorded progress, not successful re-reading of a gate."""
import json
from collections import Counter
import os
from pathlib import Path
import subprocess
import signal
import re
import tempfile
import time
import unittest
from clock_harness import guard_clock_suite as setUpModule


class WatchProgress(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir="tests", prefix=".s407-")
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.root = self.repo / ".git/lcars"
        self.mission = self.root / "missions/m-001"
        self.mission.mkdir(parents=True)
        (self.root / "autopilot.json").write_text(json.dumps({
            "missions": {"C01": {"id": "m-001"}}, "drivers": {},
        }))
        self.state = {"id": "m-001", "stage": "research", "awaitingHuman": False}
        self.write_state()
        self.env = dict(os.environ)
        self.calls = self.repo / "notifications.jsonl"
        hook = self.repo / "notify.py"
        hook.write_text(
            "#!/usr/bin/env python3\nimport json,os,sys\n"
            "with open(os.environ['S407_CALLS'],'a') as f:\n"
            " print(json.dumps(sys.argv[1:]),file=f)\n")
        hook.chmod(0o755)
        self.env.update(LCARS_NOTIFY=str(hook), S407_CALLS=str(self.calls))

    def write_state(self, **changes):
        self.state.update(changes)
        (self.mission / "state.json").write_text(json.dumps(self.state))

    def instrument(self, command, interval=600):
        return subprocess.run([
            "python3", "skills/lcars-eeh/watch-progress.py", command,
            "--lcars-dir", str(self.root), "--interval", str(interval),
        ], env=self.env, capture_output=True, text=True, timeout=10)

    def watch(self, *args, timeout=10):
        process = subprocess.Popen(
            ["bash", "skills/lcars-eeh/ech.sh", "watch", *args],
            env=dict(self.env, LCARS_ECH_CWD=str(self.repo), LCARS_ECH_QUIET="1"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True)
        try:
            out, err = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            parent = subprocess.check_output(
                ["ps", "-p", str(process.pid), "-o", "ppid="], text=True).strip()
            self.assertEqual(int(parent), os.getpid())
            os.killpg(process.pid, signal.SIGTERM)
            process.communicate(timeout=5)
            raise
        return subprocess.CompletedProcess(process.args, process.returncode, out, err)

    def rows(self):
        return [json.loads(line) for line in
                (self.root / "autopilot/watch-cycles.jsonl").read_text().splitlines()]

    def test_cycle_records_no_change_and_names_stage_advance(self):
        first = self.instrument("begin")
        self.assertEqual(first.returncode, 0, first.stderr)
        unchanged = self.instrument("cycle")
        self.assertEqual(unchanged.returncode, 0, unchanged.stderr)
        self.assertFalse(self.rows()[-1]["progressed"])
        self.assertEqual(self.rows()[-1]["noProgressCycles"], 1)
        self.write_state(stage="validate")
        changed = self.instrument("cycle")
        self.assertEqual(changed.returncode, 0, changed.stderr)
        self.assertTrue(self.rows()[-1]["progressed"])
        self.assertIn("stage research -> validate", self.rows()[-1]["changes"])
        self.assertEqual(self.rows()[-1]["noProgressCycles"], 0)

    def test_plain_string_match_separates_no_change_from_advance(self):
        self.instrument("begin")
        unchanged = self.instrument("cycle")
        self.assertIn("no change: research none, cycle 1 of no progress", unchanged.stdout)
        self.assertNotIn("advanced:", unchanged.stdout)
        self.write_state(stage="validate")
        changed = self.instrument("cycle")
        self.assertIn("advanced: m-001 stage research -> validate", changed.stdout)
        self.assertNotIn("no change:", changed.stdout)

    def test_gate_ticket_and_commit_are_records_not_retry_activity(self):
        ticket = self.mission / "tickets/t-001"
        ticket.mkdir(parents=True)
        (ticket / "result.json").write_text('{"passed":false,"attempts":1}')
        self.instrument("begin")
        self.write_state(awaitingHuman=True, pendingQuestion="Fix proof gates")
        gate = self.instrument("cycle")
        self.assertIn("gate none -> awaiting-human: Fix proof gates", gate.stdout)
        (ticket / "result.json").write_text('{"passed":true,"attempts":2}')
        result = self.instrument("cycle")
        self.assertIn("ticket t-001", result.stdout)
        self.assertTrue(self.rows()[-1]["progressed"])
        (ticket / ".commit-sha").write_text("abc123\n")
        commit = self.instrument("cycle")
        self.assertIn("commit t-001 none -> abc123", commit.stdout)
        self.write_state(humanWaitStartedAt=123, failedAt=124)
        (ticket / "result.json").write_text('{"passed":true,"attempts":99}')
        unchanged = self.instrument("cycle")
        self.assertIn("no change:", unchanged.stdout)
        self.assertFalse(self.rows()[-1]["progressed"])

    def test_thirty_minutes_of_no_progress_notifies_phone_decision_once(self):
        self.instrument("begin")
        self.write_state(awaitingHuman=True, pendingQuestion="Fix ticket t-001 proof gate")
        self.instrument("cycle")  # The newly recorded gate is a change, not an advance forecast.
        for _ in range(2):
            self.assertEqual(self.instrument("cycle").returncode, 0)
            self.assertFalse(self.calls.exists())
        stalled = self.instrument("cycle")
        self.assertEqual(stalled.returncode, 10, stalled.stdout + stalled.stderr)
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ["m-001", "no-progress"])
        payload = calls[0][2]
        self.assertIn("30 minutes", payload)
        self.assertIn("Fix ticket t-001 proof gate", payload)
        self.assertIn("answer --mission m-001", payload)
        self.assertIn("No work was restarted", payload)
        self.assertLessEqual(len(payload.encode()), 1024)
        self.assertEqual(payload,
            "ESCALATED: no progress for 30 minutes: Mission m-001, stage research.\n"
            "Blocker: awaiting-human: Fix ticket t-001 proof gate.\n"
            'Clear it: lcars-ech exec lcars-respond/respond.sh answer --mission m-001 '
            '--answer "<decision>"\n'
            "No work was restarted or killed. Inspect the gate before retrying.")
        self.assertIn("ESCALATED", stalled.stdout)
        self.instrument("cycle")
        self.assertEqual(len(self.calls.read_text().splitlines()), 1)
        self.assertEqual(self.rows()[-1]["thresholdCycles"], 3)

    def test_parent_gate_uses_structured_child_and_current_decision(self):
        child = self.root / "missions/m-child"
        child.mkdir()
        state = {"id": "m-child", "stage": "validate", "parentMission": "m-001"}
        (child / "state.json").write_text(json.dumps(state))
        self.instrument("begin")
        state.update(awaitingHuman=True, pendingQuestion="Choose the current scope")
        (child / "state.json").write_text(json.dumps(state))
        (self.mission / "pending.json").write_text(json.dumps({
            "kind": "reverify-blocked", "blockedMission": "m-child",
            "questions": ["A wrapper without any old string-splitting markers"]}))
        self.write_state(awaitingHuman=True, pendingQuestion="OBSOLETE WRAPPER")
        self.instrument("cycle")
        for _ in range(3):
            self.instrument("cycle")
        payload = json.loads(self.calls.read_text().splitlines()[0])[2]
        self.assertIn("Choose the current scope", payload)
        self.assertNotIn("OBSOLETE WRAPPER", payload)
        self.assertIn("--mission m-child", payload)

    def test_child_no_longer_awaiting_human_refreshes_parent_not_old_question(self):
        child = self.root / "missions/m-child"
        child.mkdir()
        (child / "state.json").write_text(json.dumps({
            "id": "m-child", "stage": "verify", "parentMission": "m-001"}))
        self.instrument("begin")
        (self.mission / "pending.json").write_text(json.dumps({
            "kind": "reverify-blocked", "blockedMission": "m-child"}))
        self.write_state(awaitingHuman=True, pendingQuestion="Old implement question")
        self.instrument("cycle")
        for _ in range(3):
            self.instrument("cycle")
        payloads = [json.loads(line) for line in self.calls.read_text().splitlines()]
        payload = next(row[2] for row in payloads if row[0] == "m-001")
        self.assertIn("currently at verify", payload)
        self.assertIn("lcars-resolve-logs/resolve-logs.sh refresh --parent m-001", payload)
        self.assertNotIn("--mission m-child", payload)

    def test_real_long_titled_gate_delivers_decision_before_titles(self):
        fixture = Path("../../lcars-fixtures/ech-obligations/.git/lcars/missions")
        if not fixture.exists():
            self.skipTest("S407 integration needs the copied 50-Mission fixture")
        mid = "lcars-20261209-001-6a71"
        child = "lcars-20261209-003-6a71"
        parent_state = json.loads((fixture / mid / "state.json").read_text())
        decision = json.loads((fixture / child / "state.json").read_text())["pendingQuestion"]
        self.assertGreater(len(parent_state["title"]), 300)
        self.mission = self.root / "missions" / mid
        self.mission.mkdir()
        (self.root / "autopilot.json").write_text(json.dumps({
            "missions": {"C01": {"id": mid}}, "drivers": {},
        }))
        self.state = dict(parent_state, awaitingHuman=False)
        self.write_state()
        current_child = self.root / "missions" / child
        current_child.mkdir()
        child_state = json.loads((fixture / child / "state.json").read_text())
        (current_child / "state.json").write_text(json.dumps(
            dict(child_state, awaitingHuman=False)))
        self.assertEqual(self.instrument("begin").returncode, 0)
        (current_child / "state.json").write_bytes((fixture / child / "state.json").read_bytes())
        self.write_state(awaitingHuman=True)
        self.assertEqual(self.instrument("cycle").returncode, 0)
        for _ in range(3):
            result = self.instrument("cycle")
        self.assertEqual(result.returncode, 10, result.stdout + result.stderr)
        payload = json.loads(self.calls.read_text().splitlines()[0])[2]
        self.assertIn(decision, payload)
        self.assertIn(
            'Clear it: lcars-ech exec lcars-respond/respond.sh answer '
            '--mission lcars-20261209-003-6a71 --answer "<decision>"\n', payload)
        self.assertIn("Summarised: 1 finding(s).", payload)
        self.assertNotIn(parent_state["title"], payload)
        self.assertLessEqual(len(payload.encode()), 1024)

    def test_every_forbidden_mission_reports_cannot_act_at_start(self):
        self.write_state(awaitingHuman=True, pendingQuestion="Captain must change scope")
        start = self.instrument("begin")
        self.assertEqual(start.returncode, 10, start.stdout + start.stderr)
        self.assertIn("CANNOT ACT AT START", start.stdout)
        self.assertIn("NOT COVERAGE", start.stdout)
        self.assertIn("Captain must change scope", start.stdout)
        self.assertEqual(self.rows(), [])
        live = self.watch()
        self.assertEqual(live.returncode, 10, live.stdout + live.stderr)
        self.assertIn("CANNOT ACT AT START", live.stdout)
        self.assertNotIn("guard active", live.stdout)
        self.assertNotIn("WAKE:", live.stdout)

    def test_healthy_advancing_loop_is_never_escalated_or_relaunched(self):
        job = json.loads((self.root / "autopilot.json").read_text())
        job["drivers"] = {"m-001": {"pid": os.getpid()}}
        (self.root / "autopilot.json").write_text(json.dumps(job))
        forbidden_driver = self.repo / "never-drive.sh"
        forbidden_driver.write_text("#!/bin/sh\nexit 97\n")
        self.env["LCARS_RUN_SCRIPT"] = str(forbidden_driver)
        self.instrument("begin")
        ticket = self.mission / "tickets/t-001"
        ticket.mkdir(parents=True)
        for i in range(10):
            (ticket / ".commit-sha").write_text(f"recorded-tip-{i}\n")
            self.assertEqual(self.instrument("cycle").returncode, 0)
            self.assertTrue(self.rows()[-1]["progressed"])
            self.assertEqual(self.rows()[-1]["noProgressCycles"], 0)
        self.write_state(stage="done")
        for _ in range(5):
            self.assertEqual(self.instrument("cycle").returncode, 0)
        self.assertFalse(self.calls.exists())
        os.kill(os.getpid(), 0)
        self.assertEqual(json.loads((self.root / "autopilot.json").read_text())["drivers"],
                         job["drivers"])
        completed = self.watch()
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("COMPLETE NOW", completed.stdout)
        self.assertNotIn("already moving again", completed.stdout)

    def test_watch_launch_is_unverified_then_later_pid_probe_is_up_and_dead_is_down(self):
        self.env["LCARS_ECH_WATCH_INTERVAL"] = "0.1"
        launched = self.watch("start")
        self.addCleanup(lambda: self.watch("stop"))
        self.assertEqual(launched.returncode, 0, launched.stdout + launched.stderr)
        self.assertIn("LAUNCHED — NOT YET VERIFIED", launched.stdout)
        self.assertNotIn("running", launched.stdout)
        later = self.watch("status")
        self.assertIn("UP NOW", later.stdout)
        self.assertIn("recorded owning pid", later.stdout)
        stopped = self.watch("stop")
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        dead = self.watch("status")
        self.assertIn("DOWN — NOT RUNNING", dead.stdout)
        # A stale receipt from a process group that died must not buy green.
        job = json.loads((self.root / "autopilot.json").read_text())
        job["watch"] = {"pid": 999999999, "startedAt": 1}
        (self.root / "autopilot.json").write_text(json.dumps(job))
        self.assertIn("DOWN — NOT RUNNING", self.watch("status").stdout)
        group = subprocess.Popen([
            "bash", str(Path("skills/lcars-eeh/ech.sh").resolve()), "watch",
        ], env=dict(self.env, LCARS_ECH_CWD=str(self.repo)),
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)
        def reap_group():
            if group.poll() is None:
                parent = subprocess.check_output(
                    ["ps", "-p", str(group.pid), "-o", "ppid="], text=True).strip()
                self.assertEqual(int(parent), os.getpid())
                os.killpg(group.pid, signal.SIGTERM)
            group.wait(timeout=5)
        self.addCleanup(reap_group)
        job["watch"] = {"pid": group.pid}
        (self.root / "autopilot.json").write_text(json.dumps(job))
        time.sleep(0.15)
        self.assertIn("UP NOW", self.watch("status").stdout)
        reap_group()
        self.assertIn("DOWN — NOT RUNNING", self.watch("status").stdout)

    def test_generated_bash4_guard_fails_smoke_and_never_counts_as_running(self):
        guard = self.repo / "bad-guard.sh"
        guard.write_text("#!/usr/bin/env bash\nset -e\ndeclare -A seen\n")
        log = self.repo / "bad-guard.log"
        result = subprocess.run([
            "python3", "skills/lcars-eeh/helper.py", "start", "--log", str(log),
            "--", "bash", str(guard),
        ], capture_output=True, text=True, timeout=10)
        # Clean up the pre-fix launch if it issued a pid before the assertion.
        if result.stdout.strip().isdigit():
            pid = int(result.stdout.strip())
            status = subprocess.run(["ps", "-p", str(pid), "-o", "command="],
                                    capture_output=True, text=True).stdout
            if str(guard) in status:
                os.kill(pid, signal.SIGTERM)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NOT RUNNING", result.stderr)
        self.assertIn("smoke", result.stderr)
        self.assertIn("bash", result.stderr)
        self.assertFalse(result.stdout.strip().isdigit())

    def test_negative_control_276_lines_cannot_be_reproduced_by_fixed_logger(self):
        control = Path(__file__).parent.parent / "fixtures/s407-negative-control.log"
        lines = [line for line in control.read_text().splitlines() if "cycle " in line]
        self.assertEqual(len(lines), 276)
        self.assertIn("cycle 56", lines[-1])
        self.assertTrue(lines[0].startswith("2026-12-11 19:11:15"))
        self.assertTrue(lines[-1].startswith("2026-12-12 05:40:30"))
        payloads = [re.sub(r"^.*? cycle \d+\s*(?:\(load=\d+\)\s*)?", "", line)
                    if re.search(r"^\S+ \S+ cycle \d+", line)
                    else re.sub(r"cycle \d+", "cycle N", line[20:]) for line in lines]
        counts = Counter(payloads)
        self.assertEqual(len(counts), 13)
        self.assertEqual(sorted(counts.values(), reverse=True)[:2], [55, 54])
        parent = [line.split("parent: ", 1)[1] for line in lines if "parent: " in line]
        self.assertEqual(len(parent), 55)
        self.assertEqual(len(set(parent)), 1)
        parent_id = re.search(r"--mission ([a-zA-Z0-9_-]+)", parent[0]).group(1)
        ids = {parent_id}
        ids.update(re.findall(r"cycle \d+\s+(lcars-[a-zA-Z0-9_-]+) \(stage=", "\n".join(lines)))
        (self.root / "autopilot.json").write_text(json.dumps({
            "missions": {str(i): {"id": mid} for i, mid in enumerate(sorted(ids))},
            "drivers": {},
        }))
        for mid in ids:
            mission = self.root / "missions" / mid
            mission.mkdir(exist_ok=True)
            (mission / "state.json").write_text('{"stage":"research","awaitingHuman":false}')
        self.instrument("begin")
        cycles = {}
        for line in lines:
            match = re.match(r"^\S+ \S+ cycle (\d+)\s+(?:\(load=\d+\)\s*)?(.*)", line)
            if match:
                cycles.setdefault(int(match[1]), []).append(match[2].strip())
        output = []
        for cycle in cycles.values():
            for payload in cycle:
                if payload.startswith("parent: "):
                    mid, stage, question = parent_id, "plan-review", payload[8:]
                elif payload.startswith("batch: "):
                    ticket = self.root / "missions" / parent_id / "tickets/t-001"
                    ticket.mkdir(parents=True, exist_ok=True)
                    # Repeated batch prose/attempts are not a recorded ticket outcome.
                    (ticket / "result.json").write_text(json.dumps({
                        "passed": False, "summary": payload,
                    }))
                    continue
                else:
                    match = re.match(r"(\S+) \(stage=([^)]+)\): (.*)", payload)
                    self.assertIsNotNone(match, payload)
                    mid, stage, question = match.groups()
                (self.root / "missions" / mid / "state.json").write_text(json.dumps({
                    "stage": stage, "awaitingHuman": True, "pendingQuestion": question,
                }))
            result = self.instrument("cycle")
            output.append(result.stdout)
            if result.returncode:
                self.assertEqual(result.returncode, 10, result.stdout + result.stderr)
                break
        self.assertLessEqual(len(output), 4)  # one changed gate plus three unchanged cycles
        self.assertIn("ESCALATED", output[-1])
        self.assertTrue(self.calls.exists())
        self.assertTrue(any(row["status"] == "escalated" for row in self.rows()))
        self.assertLessEqual(len(self.rows()), 16)
        log = "".join(output)
        self.assertNotIn("\x07", log)
        self.assertGreaterEqual(log.count("no change:"), 3)
        self.assertNotRegex(log, r"cycle (?:[5-9]|[1-9][0-9]) of no progress")
        self.assertNotIn("already moving again", log)

    def test_shell_compatibility_rig_checks_hidden_bash4_and_real_ech(self):
        guard = self.repo / "hidden-bash4.sh"
        guard.write_text(
            '#!/usr/bin/env bash\n'
            'if [ "$1" = "--self-check" ]; then exit 0; fi\n'
            'if true; then declare -A seen; fi\n')
        hidden = subprocess.run([
            "python3", "skills/lcars-eeh/helper.py", "check", "--",
            "bash", str(guard),
        ], capture_output=True, text=True, timeout=10)
        self.assertNotEqual(hidden.returncode, 0, hidden.stdout + hidden.stderr)
        self.assertIn("bash 3.2 compatibility smoke failed", hidden.stderr)
        real = subprocess.run([
            "python3", "skills/lcars-eeh/helper.py", "check", "--",
            "bash", "skills/lcars-eeh/ech.sh", "watch",
        ], env=dict(self.env, LCARS_ECH_CWD=str(self.repo)),
            capture_output=True, text=True, timeout=10)
        self.assertEqual(real.returncode, 0, real.stdout + real.stderr)
        self.assertIn("foreground smoke PASSED; NOT RUNNING", real.stdout)

    def test_restart_preserves_evidence_and_does_not_buy_retries_or_false_stalls(self):
        self.instrument("begin")
        self.instrument("cycle")
        self.instrument("cycle")
        self.write_state(stage="validate")
        self.instrument("begin")
        changed = self.instrument("cycle")
        self.assertEqual(changed.returncode, 0, changed.stdout + changed.stderr)
        self.assertIn("advanced: m-001 stage research -> validate", changed.stdout)
        for _ in range(2):
            self.assertEqual(self.instrument("cycle").returncode, 0)
            self.instrument("begin")
        stalled = self.instrument("cycle")
        self.assertEqual(stalled.returncode, 10, stalled.stdout + stalled.stderr)
        self.assertTrue(self.calls.exists())

    def test_managed_start_refuses_coverage_before_launching_forbidden_scope(self):
        self.write_state(awaitingHuman=True, pendingQuestion="Captain scope decision")
        started = self.watch("start")
        self.addCleanup(lambda: self.watch("stop"))
        self.assertEqual(started.returncode, 10, started.stdout + started.stderr)
        self.assertIn("CANNOT ACT AT START", started.stdout)
        self.assertNotIn("LAUNCHED", started.stdout)
        self.assertFalse(json.loads((self.root / "autopilot.json").read_text()).get("watch"))

    def test_real_fifty_mission_copy_does_not_treat_dash_bookkeeping_as_mission(self):
        fixture = Path.cwd().parent.parent / "lcars-fixtures/ech-obligations/.git/lcars"
        if not fixture.exists():
            self.skipTest("S407 integration needs the copied 50-Mission fixture")
        self.assertEqual(len(list((fixture / "missions").glob("*/state.json"))), 50)
        result = subprocess.run([
            "python3", "skills/lcars-eeh/watch-progress.py", "check",
            "--lcars-dir", str(fixture), "--interval", "600",
        ], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("self-check passed", result.stdout)
        self.assertNotIn("not a Mission", result.stderr)

    def test_parent_alarm_names_the_recorded_child_answer_that_clears_it(self):
        self.instrument("begin")
        self.write_state(awaitingHuman=True, pendingQuestion=(
            'Child m-002 needs a scope decision; answer --mission m-002 --answer "<decision>"'))
        self.instrument("cycle")
        for _ in range(3):
            result = self.instrument("cycle")
        self.assertEqual(result.returncode, 10)
        payload = json.loads(self.calls.read_text().splitlines()[0])[2]
        self.assertIn("Mission m-001", payload)
        self.assertIn("answer --mission m-002", payload)
        self.assertNotIn("answer --mission m-001", payload)

    def test_restart_of_already_escalated_observer_is_never_silent(self):
        self.instrument("begin")
        for _ in range(3):
            result = self.instrument("cycle")
        self.assertEqual(result.returncode, 10)
        self.env["LCARS_ECH_WATCH_INTERVAL"] = "600"
        restart = self.watch("start")
        self.assertEqual(restart.returncode, 10)
        self.assertIn("ESCALATED", restart.stdout)
        self.assertIn("Blocker:", restart.stdout)
        self.assertIn("Clear it:", restart.stdout)
        self.assertEqual(len(self.calls.read_text().splitlines()), 1)

    def test_phone_controls_cannot_consume_the_clearing_command_budget(self):
        self.instrument("begin")
        self.write_state(awaitingHuman=True, pendingQuestion="Fix proof gate " + "\x07" * 400)
        self.instrument("cycle")
        for _ in range(3):
            result = self.instrument("cycle")
        self.assertEqual(result.returncode, 10)
        payload = json.loads(self.calls.read_text().splitlines()[0])[2]
        self.assertLessEqual(len(payload.encode()), 1024)
        self.assertIn("answer --mission m-001", payload)
        self.assertNotIn("\x07", payload)
        self.assertIn("Summarised: 1 finding(s).", payload)
        self.assertIn(
            'Clear it: lcars-ech exec lcars-respond/respond.sh answer --mission m-001 '
            '--answer "<decision>"\n', payload)


if __name__ == "__main__":
    unittest.main(verbosity=2)
