"""Cadence chat and alarms through the real, isolated ECH CLI."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule


SOURCE = Path(__file__).resolve().parents[2]
ECH = SOURCE / "skills/lcars-eeh/ech.sh"
START = 2000000000


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class ProgressBeat(unittest.TestCase):
    def setUp(self):
        scratch = SOURCE / ".test-artifacts"
        scratch.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="s426-", dir=scratch)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.data = self.repo / ".git/lcars"
        self.data.mkdir()
        self.save("config.json", {"standup": "off", "engine": "copilot",
                                  "testCommand": "true", "numberOne": False})
        self.ap = {"startedAt": START, "cadence": "10 minutes", "scope": [],
                   "missions": {}, "drivers": {}, "delegates": {},
                   "report": {"destination": "off", "required": False}}
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.calls = self.root / "notify.log"
        self.engines = self.root / "engine.log"
        for name in ("claude", "copilot", "gh", "crontab", "launchctl"):
            shim = self.bin / name
            shim.write_text("#!/bin/sh\nprintf '%s\\n' \"$0 $*\" >> \"$S426_EXTERNAL\"\nexit 99\n")
            shim.chmod(0o755)
        notify = self.bin / "notify"
        notify.write_text(
            "#!/bin/sh\nprintf '%s\\t%s\\t%s\\n' \"$1\" \"$2\" \"$3\" >> \"$S426_NOTIFY\"\n")
        notify.chmod(0o755)
        self.env = dict(
            os.environ, HOME=str(self.home), PATH=f"{self.bin}:{os.environ['PATH']}",
            LCARS_ECH_CWD=str(self.repo), LCARS_SELF_CMD="lcars-ech",
            LCARS_NOTIFY=str(notify), S426_NOTIFY=str(self.calls),
            S426_EXTERNAL=str(self.engines), LCARS_ECH_AS="", LCARS_ECH_CALLER="",
            LCARS_NOW=str(START + 600), LCARS_VERSION_CHECK="0",
            LCARS_INSTALL_PREFIX=str(SOURCE / ".install"),
            LCARS_RUN_BIN=str(SOURCE / ".install/claude-skills/lcars-run/run.sh"),
            LCARS_VERSION_STAMP=str(SOURCE / ".install/.version-stamp"),
            LCARS_GH_BIN=str(self.bin / "gh"),
            LCARS_WORKER_BIN=str(self.bin / "copilot"),
            LCARS_COPILOT_BIN=str(self.bin / "copilot"),
            LCARS_CLAUDE_BIN=str(self.bin / "claude"),
            LCARS_CRONTAB_BIN=str(self.bin / "crontab"),
            LCARS_LAUNCHCTL_BIN=str(self.bin / "launchctl"),
            LCARS_LAUNCHAGENTS_DIR=str(self.root / "agents"),
            LCARS_OWNER_ENFORCE="0", PYTHONDONTWRITEBYTECODE="1")
        self.addCleanup(self.assert_no_external_calls)
        self.persist()

    def assert_no_external_calls(self):
        self.assertFalse(self.engines.exists(), "A worker, forge or real-clock path was called")

    def save(self, name, value):
        path = self.data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n")

    def read(self, name):
        return json.loads((self.data / name).read_text())

    def persist(self):
        self.save("autopilot.json", self.ap)

    def mission(self, mid, stage, **fields):
        self.save(f"missions/{mid}/state.json",
                  {"id": mid, "stage": stage, "created": iso(START), **fields})
        self.ap["scope"].append(mid)
        self.ap["missions"][mid] = {"id": mid}
        self.persist()

    def cli(self, *args):
        return subprocess.run(
            ["bash", str(ECH), *args], cwd=self.repo, env=self.env,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)

    def tick(self, at=None):
        if at is not None:
            self.env["LCARS_NOW"] = str(at)
        result = self.cli("stalled")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def beat(self, result):
        lines = result.stdout.splitlines()
        starts = [i for i, line in enumerate(lines) if line.startswith("FINISHED:")]
        self.assertEqual(len(starts), 1, result.stdout + result.stderr)
        return "\n".join(lines[starts[0]:starts[0] + 5])

    def busy(self):
        self.mission("m-finished", "done", completedAt=START + 200)
        self.mission("m-running", "implement", stageStartedAt=iso(START + 300))
        self.mission("m-next", "research", created=iso(START + 550))
        self.ap["drivers"]["m-running"] = {"pid": os.getpid(), "startedAt": START + 300}
        self.ap["delegates"]["d1"] = {
            "mission": "m-running", "unit": "m-running", "status": "active",
            "createdAt": START + 300, "lastBeatAt": START + 599,
            "beats": [{"at": START + 599, "line": "Implementing the next ticket"}]}
        self.persist()

    def test_00_a_legacy_record_with_no_missions_key_does_not_crash_the_tick(self):
        # A legacy/degraded autopilot.json can predate the `missions` key
        # entirely (see work-order.py's `bind()`, which already tolerates a
        # legacy run with no `workOrder`). `scope` being present and empty is
        # the ordinary "nothing scoped yet" shape, not corruption, and the
        # `tick` the hourly clock runs (inside `cmd_stalled`) must survive it
        # instead of hard-erroring on every single heartbeat.
        del self.ap["missions"]
        self.persist()
        result = self.cli("stalled")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("missions must contain an object", result.stdout + result.stderr)

    def test_01_inflight_tick_emits_exactly_five_progress_fields(self):
        self.busy()
        text = self.beat(self.tick())
        self.assertEqual([line.split(": ", 1)[0] for line in text.splitlines()],
                         ["FINISHED", "RUNNING", "LEFT", "WAITING ON", "NEXT BEAT"])
        self.assertIn("m-finished", text.splitlines()[0])
        self.assertIn("m-running/implement/d1", text.splitlines()[1])
        self.assertIn("5m elapsed", text.splitlines()[1])
        self.assertIn("2", text.splitlines()[2])
        self.assertIn("m-next", text.splitlines()[2])
        self.assertEqual(text.splitlines()[3], "WAITING ON: nothing.")
        self.assertEqual(text.splitlines()[4], "NEXT BEAT: in 10 min.")
        self.assertFalse(self.calls.exists(), "A progress beat must not be a phone push")

    def test_02_unchanged_cadence_still_emits_and_explicitly_says_no_change(self):
        self.busy()
        self.ap["drivers"]["m-next"] = {"pid": os.getpid(), "startedAt": START + 550}
        self.persist()
        self.beat(self.tick())
        text = self.beat(self.tick(START + 1200))
        self.assertIn(f"no change since {iso(START + 600)}", text)
        self.assertEqual(text.splitlines()[-1], "NEXT BEAT: in 10 min.")
        early = self.tick(START + 1250)
        self.assertNotIn("FINISHED:", early.stdout, "A probe is not another cadence")
        self.assertFalse(self.calls.exists(), "An unchanged beat must not push")

    def test_03_fifty_missions_summarise_to_phone_bytes_without_cut_sentences(self):
        for number in range(50):
            mid = f"m-{number:02d}-a-long-but-complete-mission-name"
            stage = "done" if number < 25 else "implement"
            self.mission(mid, stage, completedAt=START + 200,
                         stageStartedAt=iso(START + 300))
            if stage != "done":
                self.ap["drivers"][mid] = {"pid": os.getpid(), "startedAt": START + 300}
        self.ap["questions"] = {
            "q1": {"id": "q1", "mission": "-", "raisedAt": START,
                   "what": "The captain's complete question contains " + "many words " * 200}}
        self.persist()
        text = self.beat(self.tick())
        self.assertLessEqual(len(text.encode("utf-8")), 1024, text)
        self.assertEqual(len(text.splitlines()), 5)
        self.assertTrue(all(line.endswith(".") for line in text.splitlines()), text)
        self.assertIn("summarised", text.lower())
        self.assertIn("25", text.splitlines()[0])
        self.assertIn("25", text.splitlines()[1])
        self.assertIn("LEFT: 25;", text)
        self.assertIn("1", text.splitlines()[3])
        self.assertNotIn("[truncated]", text)

    def test_04_blocked_delegate_gates_once_and_stops_reporting_after_ruling(self):
        self.busy()
        self.ap["drivers"]["m-next"] = {"pid": os.getpid(), "startedAt": START + 550}
        self.ap["delegates"]["d1"]["beats"][-1]["line"] = "BLOCKED: need the captain's ruling"
        self.persist()
        first = self.tick()
        self.assertIn("BLOCKED DELEGATE: d1", first.stdout)
        questions = self.read("autopilot.json").get("questions", {})
        self.assertEqual(len(questions), 1, first.stdout)
        qid, question = next(iter(questions.items()))
        self.assertEqual(question["mission"], "m-running")
        self.assertIn("BLOCKED", question["what"])
        self.assertIn("\tawaiting-human\t", self.calls.read_text())
        before = self.calls.read_bytes()
        self.tick(START + 1200)
        self.assertEqual(self.read("autopilot.json")["questions"], questions)
        self.assertEqual(self.calls.read_bytes(), before, "A duplicate gate must not notify")
        answer = self.cli("answered", qid, "Re-briefed; use the approved approach")
        self.assertEqual(answer.returncode, 0, answer.stdout + answer.stderr)
        ruled = self.tick(START + 1800)
        self.assertNotIn("BLOCKED DELEGATE: d1", ruled.stdout)
        self.assertEqual(len(self.read("autopilot.json")["questions"]), 1)
        self.assertEqual(self.calls.read_bytes(), before)

    def test_05_driverless_research_uses_its_stage_clock_and_default_grace(self):
        self.mission("m-research", "research", stageStartedAt=iso(START + 500))
        self.mission("m-busy", "implement")
        self.ap["drivers"]["m-busy"] = {"pid": os.getpid(), "startedAt": START}
        self.persist()
        self.tick(START + 1099)
        self.assertFalse(self.read("autopilot.json").get("questions"))
        self.assertFalse(self.calls.exists())
        after = self.tick(START + 1100)
        questions = self.read("autopilot.json").get("questions", {})
        self.assertEqual(len(questions), 1, after.stdout)
        question = next(iter(questions.values()))
        self.assertEqual(question["mission"], "m-research")
        self.assertIn("no live driver", question["what"])
        self.assertIn("research", question["what"])
        self.assertIn("600s", question["why"])
        self.assertIn("\tawaiting-human\t", self.calls.read_text())
        before = self.calls.read_bytes()
        self.tick(START + 1200)
        self.assertEqual(self.read("autopilot.json")["questions"], questions)
        self.assertEqual(self.calls.read_bytes(), before)

    def test_06_freshly_filed_control_has_no_gate_and_grace_is_configurable(self):
        self.mission("m-fresh", "research", created=iso(START + 590))
        self.tick(START + 600)
        self.tick(START + 700)
        self.assertFalse(self.read("autopilot.json").get("questions"),
                         "The known-good filing-to-pickup window must not alarm")
        self.assertFalse(self.calls.exists())
        self.env["LCARS_ECH_DRIVER_GRACE"] = "120"
        self.tick(START + 709)
        self.assertFalse(self.read("autopilot.json").get("questions"))
        self.tick(START + 710)
        question = next(iter(self.read("autopilot.json")["questions"].values()))
        self.assertIn("120s", question["why"])

    def test_07_no_workers_and_no_gate_distinguishes_a_dead_run_from_busy(self):
        self.mission("m-verify", "verify")
        self.ap["drivers"]["m-verify"] = {"pid": os.getpid(), "startedAt": START}
        self.persist()
        self.tick()
        self.assertFalse(self.read("autopilot.json").get("questions"))
        self.assertFalse(self.calls.exists())
        self.ap["drivers"]["m-verify"] = {"exitedAt": START + 650, "pickedUpAt": START + 650}
        self.persist()
        dead = self.tick(START + 1200)
        questions = self.read("autopilot.json").get("questions", {})
        self.assertEqual(len(questions), 1, dead.stdout)
        question = next(iter(questions.values()))
        self.assertEqual(question["mission"], "-")
        self.assertIn("No workers alive", question["what"])
        self.assertIn("\tawaiting-human\t", self.calls.read_text())
        before = self.calls.read_bytes()
        self.tick(START + 1800)
        self.assertEqual(len(self.read("autopilot.json")["questions"]), 1)
        self.assertEqual(self.calls.read_bytes(), before)

    def test_07_empty_active_run_without_workers_is_not_silently_healthy(self):
        result = self.tick()
        questions = self.read("autopilot.json").get("questions", {})
        self.assertEqual(len(questions), 1, result.stdout)
        self.assertIn("No workers alive", next(iter(questions.values()))["what"])

    def test_08_due_beat_is_unmet_until_explicit_chat_delivery_receipt(self):
        self.busy()
        self.ap["drivers"]["m-next"] = {"pid": os.getpid(), "startedAt": START + 550}
        self.persist()
        text = self.beat(self.tick())
        pending = self.cli("progress-beat")
        self.assertEqual(pending.returncode, 0, pending.stdout + pending.stderr)
        self.assertIn(text, pending.stdout)
        match = re.search(r"DUE CHAT BEAT \[([^]]+)\]", pending.stdout)
        self.assertIsNotNone(match, pending.stdout)
        bid = match[1]
        plan = self.cli("next", "--all")
        self.assertEqual(plan.returncode, 0, plan.stdout + plan.stderr)
        self.assertIn("unmet chat progress beat", plan.stdout)
        self.assertIn("progress-beat", plan.stdout)
        unknown = self.cli("progress-beat", "delivered", "not-a-beat")
        self.assertNotEqual(unknown.returncode, 0)
        self.assertIn(bid, self.cli("progress-beat").stdout)
        delivered = self.cli("progress-beat", "delivered", bid)
        self.assertEqual(delivered.returncode, 0, delivered.stdout + delivered.stderr)
        self.assertIn("DELIVERED CHAT BEAT", delivered.stdout)
        self.assertNotIn("DUE CHAT BEAT", self.cli("progress-beat").stdout)
        self.assertNotIn("unmet chat progress beat", self.cli("next", "--all").stdout)
        again = self.cli("progress-beat", "delivered", bid)
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertFalse(self.calls.exists(), "Chat delivery receipts are not phone pushes")

    def test_09_all_five_alarms_execute_on_measured_bash_32_without_associative_arrays(self):
        version = subprocess.check_output(
            ["bash", "-c", 'printf "%s" "$BASH_VERSION"'], text=True)
        if os.uname().sysname != "Darwin" and not version.startswith("3.2."):
            self.skipTest("A bash 3.2 executable is required for this measured compatibility proof")
        self.assertTrue(version.startswith("3.2."), version)
        fixture = json.loads((SOURCE / "tests/fixtures/s426-messy-state.json").read_text())
        self.ap = fixture["autopilot"]
        self.persist()
        for mid, state in fixture["states"].items():
            self.save(f"missions/{mid}/state.json", state)
        result = self.tick()
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("ALREADY OPEN [q1]", result.stdout)
        questions = self.read("autopilot.json").get("questions", {})
        self.assertEqual(len(questions), 4, result.stdout)
        whats = "\n".join(q["what"] for q in questions.values())
        for finding in ("BLOCKED", "next field", "awaiting the captain", "no live driver"):
            self.assertIn(finding, whats)
        for mid in fixture["states"]:
            self.assertEqual(sum(q["mission"] == mid for q in questions.values()), 1)
        self.ap = self.read("autopilot.json")
        self.ap.update(questions={}, pending={}, delegates={}, drivers={})
        self.persist()
        for mid in fixture["states"]:
            self.save(f"missions/{mid}/state.json", {"id": mid, "stage": "verify"})
        self.tick(START + 1200)
        questions = self.read("autopilot.json")["questions"]
        self.assertEqual(len(questions), 1)
        self.assertIn("No workers alive", next(iter(questions.values()))["what"])
        self.assertNotRegex(ECH.read_text(), r"\bdeclare\s+-[a-zA-Z]*A")
        print(f"BASH 3.2 ALARM PROOF: {version}; all five conditions observed", flush=True)

    def test_10_awaiting_human_mission_raises_once_even_with_a_live_driver(self):
        self.mission("m-gated", "validate", awaitingHuman=True,
                     pendingQuestion="May the scope include the extra field?")
        self.ap["drivers"]["m-gated"] = {"pid": os.getpid(), "startedAt": START}
        self.persist()
        result = self.tick()
        questions = self.read("autopilot.json").get("questions", {})
        self.assertEqual(len(questions), 1, result.stdout)
        question = next(iter(questions.values()))
        self.assertEqual(question["mission"], "m-gated")
        self.assertIn("extra field", question["what"])
        self.assertIn("\tawaiting-human\t", self.calls.read_text())
        before = self.calls.read_bytes()
        self.tick(START + 1200)
        self.assertEqual(self.read("autopilot.json")["questions"], questions)
        self.assertEqual(self.calls.read_bytes(), before)

    def test_11_recorded_pending_question_uses_the_same_gate_without_renotifying(self):
        self.mission("m-pending", "research")
        self.ap["pending"] = {
            "mission": "m-pending", "what": 'May we add "the extra field"?\nOnly after review.',
            "why": "A product decision is needed.", "command": "review",
            "rollback": "No work changed.", "raisedAt": START + 10}
        self.persist()
        first = self.tick()
        self.assertIn("ALREADY OPEN [q1]", first.stdout)
        questions = self.read("autopilot.json")["questions"]
        self.assertEqual(len(questions), 1)
        self.assertEqual(questions["q1"]["what"], self.ap["pending"]["what"])
        text = self.beat(first)
        self.assertIn("NEXT BEAT:", text.splitlines()[4])
        self.assertIn("extra field", text.splitlines()[3])
        before = (self.data / "autopilot.json").read_bytes()
        self.tick(START + 1200)
        self.assertEqual((self.data / "autopilot.json").read_bytes(), before,
                         "The duplicate write_pending call is a strict no-op")
        self.assertFalse(self.calls.exists(), "A recorded open question must not be re-notified")

    def test_12_feedback_leaves_a_timestamped_orphan_detectable_after_grace(self):
        self.mission("m-feedback", "verify", awaitingHuman=True,
                     pendingQuestion="Review the result")
        (self.data / "missions/m-feedback/prd.md").write_text("# A recorded Mission\n")
        self.save("missions/m-feedback/pending.json", {"question": "Review the result"})
        before = (self.data / "autopilot.json").read_bytes()
        self.env["LCARS_NOW"] = iso(START + 1000)
        feedback = subprocess.run(
            ["bash", str(SOURCE / "skills/lcars-feedback/feedback.sh"),
             "--mission", "m-feedback", "--feedback", "Correct the existing field."],
            cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=30)
        self.assertEqual(feedback.returncode, 0, feedback.stdout + feedback.stderr)
        state = self.read("missions/m-feedback/state.json")
        self.assertEqual(state["stage"], "research")
        self.assertEqual(state.get("stageStartedAt"), iso(START + 1000))
        self.assertFalse(state.get("awaitingHuman"))
        self.assertEqual((self.data / "autopilot.json").read_bytes(), before,
                         "Feedback must not become an autopilot writer")
        self.tick(START + 1299)
        self.assertFalse(self.read("autopilot.json").get("questions"))
        self.assertFalse(self.calls.exists())
        self.tick(START + 1600)
        question = next(iter(self.read("autopilot.json")["questions"].values()))
        self.assertEqual(question["mission"], "m-feedback")
        self.assertIn("no live driver", question["what"])

    def test_13_finished_reports_new_stage_and_delegate_completions_only(self):
        self.busy()
        self.ap["drivers"]["m-next"] = {"pid": os.getpid(), "startedAt": START + 550}
        self.persist()
        self.tick()
        state = self.read("missions/m-running/state.json")
        state.update(stage="done", completedAt=START + 1100)
        self.save("missions/m-running/state.json", state)
        self.ap["delegates"]["d1"]["status"] = "done"
        self.ap["drivers"].pop("m-running")
        self.persist()
        finished = self.beat(self.tick(START + 1200)).splitlines()[0]
        self.assertIn("m-running/implement", finished)
        self.assertIn("delegate d1", finished)
        self.assertNotIn("m-finished", finished)

    def test_14_eight_hours_speak_each_cadence_without_repeating_a_ruled_alarm(self):
        self.busy()
        self.ap["cadence"] = "2 hours"
        self.ap["drivers"]["m-next"] = {"pid": os.getpid(), "startedAt": START + 550}
        self.ap["delegates"]["d1"]["beats"][-1]["line"] = "BLOCKED: need a ruling"
        self.persist()
        for hour in (2, 4, 6, 8):
            result = self.tick(START + hour * 3600)
            self.beat(result)
            if hour == 2:
                qid = next(iter(self.read("autopilot.json")["questions"]))
                answer = self.cli("answered", qid, "Re-briefed; continue as approved")
                self.assertEqual(answer.returncode, 0, answer.stdout + answer.stderr)
            else:
                self.assertNotIn("BLOCKED DELEGATE: d1", result.stdout)
        self.assertIn("no change since", result.stdout)
        self.assertEqual(len(self.read("autopilot.json")["questions"]), 1)
        self.assertEqual(len(self.calls.read_text().splitlines()), 1)
        pending = self.cli("progress-beat")
        self.assertEqual(pending.stdout.count("DUE CHAT BEAT ["), 4)
        bids = re.findall(r"DUE CHAT BEAT \[([^]]+)\]", pending.stdout)
        delivered = self.cli("progress-beat", "delivered", bids[0])
        self.assertEqual(delivered.returncode, 0, delivered.stdout + delivered.stderr)
        self.assertEqual(self.cli("progress-beat").stdout.count("DUE CHAT BEAT ["), 3)

    def test_15_authority_refusal_does_not_silence_the_due_beat_or_grant_scope(self):
        self.mission("m-outside", "validate", awaitingHuman=True,
                     pendingQuestion="A question outside this job")
        self.ap.update(scope=[], missions={})
        self.persist()
        result = self.cli("stalled")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("outside this work order's scope", result.stderr)
        self.beat(result)
        self.assertFalse(self.read("autopilot.json").get("questions"),
                         "The alarm must not bypass the existing authority refusal")
        self.assertIn("DUE CHAT BEAT", self.cli("progress-beat").stdout)
        self.assertFalse(list((self.data / "autopilot").glob("stalled-alarms.*")))

    def test_15_other_alarm_still_reaches_the_captain_after_a_scope_refusal(self):
        self.mission("m-a-outside", "validate", awaitingHuman=True)
        self.mission("m-z-inside", "validate", awaitingHuman=True)
        self.ap["scope"].remove("m-a-outside")
        self.ap["missions"].pop("m-a-outside")
        self.persist()
        result = self.cli("stalled")
        self.assertNotEqual(result.returncode, 0)
        questions = self.read("autopilot.json").get("questions", {})
        self.assertEqual(len(questions), 1, result.stdout + result.stderr)
        self.assertEqual(next(iter(questions.values()))["mission"], "m-z-inside")
        self.beat(result)

    def test_17_next_beat_uses_human_relative_time_without_changing_its_due_time(self):
        self.mission("m-active", "verify")
        self.ap["drivers"]["m-active"] = {"pid": os.getpid(), "startedAt": START}
        for minutes, expected in ((4, "in 4 min"), (25, "in 25 min"),
                                  (70, "in 1 h 10 min")):
            with self.subTest(minutes=minutes):
                self.ap["cadence"] = f"{minutes} minutes"
                self.persist()
                text = self.beat(self.tick(START + minutes * 60))
                self.assertEqual(text.splitlines()[-1], f"NEXT BEAT: {expected}.")
                self.assertNotRegex(text.splitlines()[-1], r"\d{4}-\d\d-\d\dT")
                self.assertEqual(self.read("autopilot/progress-beat.json")["nextAt"],
                                 START + minutes * 120)

    def test_18_overdue_next_beat_is_plain_and_never_a_negative_duration(self):
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        current = {"missions": {}, "delegates": {}, "questions": {}, "live": []}
        for offset, expected in ((-1500, "overdue"), (-1, "overdue"), (0, "due now")):
            with self.subTest(offset=offset):
                text = compose(self.ap, current, {}, START + 600, START + 600 + offset)
                self.assertEqual(text.splitlines()[-1], f"NEXT BEAT: {expected}.")
                self.assertNotRegex(text.splitlines()[-1], r"-\d")

    def test_19_missions_without_titles_keep_their_ids_without_placeholders(self):
        for number, fields in enumerate(({}, {"title": None}, {"title": ""},
                                         {"title": " \n "})):
            self.mission(f"m-untitled-{number}", "verify", awaitingHuman=True, **fields)
        text = self.beat(self.tick())
        self.assertEqual(text.splitlines()[2], "LEFT: 4; next: m-untitled-0.")
        for number in range(4):
            self.assertIn(f"m-untitled-{number}: captain gate", text.splitlines()[3])
        for placeholder in ("None", "null", "unknown", "recorded item"):
            self.assertNotIn(placeholder, text)

    def test_20_next_mission_and_each_waiting_entry_show_the_recorded_title(self):
        self.mission("m-a-next", "research", created=iso(START + 550),
                     title="Restore Research driver pickup")
        self.mission("m-b-gated", "verify", awaitingHuman=True,
                     title="Review the progress beat")
        self.mission("m-c-question", "verify", title="Publish the hourly report")
        self.ap["questions"] = {
            "q1": {"id": "q1", "mission": "m-c-question", "raisedAt": START,
                   "what": "May we publish the report?"}}
        self.persist()
        text = self.beat(self.tick())
        self.assertIn("Restore Research driver pickup", text.splitlines()[2])
        entries = text.splitlines()[3].removeprefix("WAITING ON: ").split("; ")
        self.assertGreaterEqual(len(entries), 3, text)
        for entry in entries:
            title = ("Publish the hourly report" if entry.startswith("q1:")
                     else "Review the progress beat")
            self.assertIn(title, entry)

    def test_21_eighty_eight_titled_missions_summarise_without_cutting_any_field(self):
        for number in range(88):
            mid = f"lcars-20261207-{number:03d}-6a71"
            title = ("Restore Research pickup and keep the captain informed"
                     if number == 80 else f"Review Mission {number}: " + "complete work " * 80)
            stage = "done" if number < 80 else "verify"
            self.mission(mid, stage, title=title, completedAt=START + 200,
                         awaitingHuman=number in (82, 83, 84))
            if number == 81:
                self.ap["drivers"][mid] = {"pid": os.getpid(), "startedAt": START}
        self.persist()
        text = self.beat(self.tick())
        self.assertEqual(len(list((self.data / "missions").glob("*/state.json"))), 88)
        self.assertLessEqual(len(text.encode("utf-8")), 1024, text)
        self.assertEqual([line.split(": ", 1)[0] for line in text.splitlines()],
                         ["FINISHED", "RUNNING", "LEFT", "WAITING ON", "NEXT BEAT"])
        self.assertTrue(all(line.endswith(".") for line in text.splitlines()), text)
        self.assertIn("80 completions (summarised).", text)
        self.assertIn("LEFT: 8; next: Restore Research pickup and keep the captain informed.", text)
        self.assertIn("summarised", text.splitlines()[3])
        self.assertEqual(text.splitlines()[-1], "NEXT BEAT: in 10 min.")
        self.assertNotIn("[truncated]", text)
        self.assertNotIn("...", text)
        self.assertRegex(text.splitlines()[1],
                         r"first: Review Mission 81: (?:complete work )*complete(?: work)?\u2026\.$")
        self.assertNotIn("exceeds phone bound", text)
        print(f"88-MISSION PHONE BEAT ({len(text.encode('utf-8'))} bytes):\n{text}",
              flush=True)

    def test_22_summarised_single_counts_use_singular_nouns(self):
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        current = {
            "missions": {
                "m-running": {"stage": "verify", "title": "Restore Research pickup"},
                "m-done": {"stage": "done", "completedAt": START + 200}},
            "delegates": {}, "live": ["m-running"],
            "questions": {"q1": {"what": "May we proceed? " * 100}}}
        text = compose(self.ap, current, {}, START + 600, START + 1200)
        self.assertEqual(text.splitlines()[0], "FINISHED: 1 completion (summarised).")
        self.assertTrue(text.splitlines()[1].startswith("RUNNING: 1 Mission (summarised); "), text)
        self.assertEqual(text.splitlines()[2], "LEFT: 1; next: Restore Research pickup.")
        self.assertEqual(text.splitlines()[3],
                         "WAITING ON: 1 gate or captain question (summarised).")
        print(f"ONE-RUNNING-MISSION BEAT:\n{text}", flush=True)

    def test_23_summarised_multiple_counts_keep_plural_nouns(self):
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        current = {
            "missions": {
                **{f"m-running-{i}": {"stage": "verify"} for i in range(3)},
                **{f"m-done-{i}": {"stage": "done", "completedAt": START + 200}
                   for i in range(3)}},
            "delegates": {}, "live": [f"m-running-{i}" for i in range(3)],
            "questions": {f"q{i}": {"what": "May we proceed? " * 100} for i in range(3)}}
        text = compose(self.ap, current, {}, START + 600, START + 1200)
        self.assertEqual(text.splitlines()[0], "FINISHED: 3 completions (summarised).")
        self.assertTrue(text.splitlines()[1].startswith("RUNNING: 3 Missions (summarised); "), text)
        self.assertIn("LEFT: 3;", text)
        self.assertEqual(text.splitlines()[3],
                         "WAITING ON: 3 gates and captain questions (summarised).")

    def test_24_long_titles_keep_real_words_and_one_ellipsis_within_the_byte_bound(self):
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        title = "Restore caf\u00e9 Research pickup" + " pr\u00e9server" * 200
        current = {
            "missions": {"m-long": {"stage": "verify", "title": title}},
            "delegates": {}, "questions": {}, "live": ["m-long"]}
        text = compose(self.ap, current, {}, START + 600, START + 1200)
        for line, label in ((text.splitlines()[1], "first: "),
                            (text.splitlines()[2], "next: ")):
            with self.subTest(field=label):
                excerpt = line.split(label, 1)[1].removesuffix(".")
                self.assertRegex(excerpt, r"^Restore caf\u00e9 Research pickup(?: pr\u00e9server)+\u2026$")
                self.assertEqual(excerpt.count("\u2026"), 1)
                self.assertLessEqual(len(excerpt.encode("utf-8")), 180)
        self.assertNotIn("exceeds phone bound", text)
        self.assertNotIn("recorded item", text)

    def test_25_unusable_titles_fall_back_to_the_mission_id_in_the_summary(self):
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        for title in (None, "", " \n ", "x" * 1200):
            with self.subTest(title=repr(title)[:40]):
                current = {
                    "missions": {"m-untitled": {"stage": "verify", "title": title}},
                    "delegates": {}, "live": ["m-untitled"],
                    "questions": {"q1": {"what": "May we proceed? " * 100}}}
                text = compose(self.ap, current, {}, START + 600, START + 1200)
                self.assertIn("first: m-untitled", text.splitlines()[1])
                self.assertEqual(text.splitlines()[2], "LEFT: 1; next: m-untitled.")
                self.assertNotIn("exceeds phone bound", text)
                self.assertNotIn("recorded item", text)

    def test_16_answered_gate_does_not_hide_a_persisting_alarm_condition(self):
        for stage, fields, finding in (
                ("validate", {"awaitingHuman": True}, "awaiting the captain"),
                ("research", {}, "no live driver"),
                ("verify", {}, "No workers alive")):
            with self.subTest(condition=finding):
                self.ap.update(scope=[], missions={}, questions={}, pending={})
                self.mission("m-unpicked", stage, **fields)
                self.tick(START + 600)
                qid = next(iter(self.read("autopilot.json")["questions"]))
                answer = self.cli("answered", qid, "Acknowledged; pickup is still outstanding")
                self.assertEqual(answer.returncode, 0, answer.stdout + answer.stderr)
                before = self.calls.read_bytes()
                result = self.tick(START + 1200)
                questions = self.read("autopilot.json")["questions"]
                self.assertEqual(len(questions), 2, result.stdout)
                reopened = [q for q in questions.values() if not q.get("answeredAt")]
                self.assertEqual(len(reopened), 1)
                self.assertIn(finding, reopened[0]["what"])
                self.assertNotEqual(self.calls.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
