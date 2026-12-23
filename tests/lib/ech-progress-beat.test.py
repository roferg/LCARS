"""S444: the three-tier progress beat, through the real, isolated ECH CLI.

Tier 1 is a one-line liveness tick ("LCARS · ... · nothing needed"). Tier 2
is a boxed full card ("━━━ LCARS ..."). Tier 3 is the same box marked
"⚑ NEEDS YOU". `beat()` below finds whichever one a tick actually printed and
returns it verbatim; `tier()` classifies it. The alarm/question machinery
underneath (BLOCKED DELEGATE, awaiting-human gates, write_pending dedupe,
notify calls) is untouched by S444 and most of its tests below call
`self.tick()`/`self.cli(...)` without ever touching `beat()` at all.
"""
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
        """Find whichever tier printed - a single "LCARS · ..." line (Tier 1)
        or a boxed card running from "━━━ LCARS" to its lone "━" footer line
        (Tier 2/3) - and return it verbatim. Exactly one beat per call, same
        invariant the old single-tier design held.
        """
        lines = result.stdout.splitlines()
        starts = [i for i, line in enumerate(lines)
                  if line.startswith("LCARS ·") or line.startswith("━━━ LCARS")]
        self.assertEqual(len(starts), 1, result.stdout + result.stderr)
        i = starts[0]
        if lines[i].startswith("LCARS ·"):
            return lines[i]
        j = i
        while j < len(lines) and set(lines[j]) != {"━"}:
            j += 1
        self.assertLess(j, len(lines), result.stdout + result.stderr)
        return "\n".join(lines[i:j + 1])

    def tier(self, text):
        if text.startswith("LCARS ·"):
            return 1
        return 3 if "NEEDS YOU" in text.splitlines()[0] else 2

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

    def test_01_inflight_tick_emits_a_full_card_with_portfolio_counts(self):
        self.busy()
        text = self.beat(self.tick())
        self.assertEqual(self.tier(text), 2, text)
        self.assertIn("YOU    Nothing needed.", text)
        self.assertIn("1 of 3 missions done", text)
        self.assertIn("1 running", text)
        self.assertIn("1 queued", text)
        self.assertIn("0 of 0 tickets green", text)
        self.assertIn("m-running", text)
        self.assertIn("implement", text)
        self.assertIn("NEXT UP", text)
        self.assertIn("m-next", text)
        self.assertIn("BLOCKED", text)
        self.assertIn("none", text)
        self.assertFalse(self.calls.exists(), "A progress beat must not be a phone push")

    def test_02_unchanged_cadence_drops_to_a_liveness_tick_with_no_replay(self):
        self.busy()
        self.ap["drivers"]["m-next"] = {"pid": os.getpid(), "startedAt": START + 550}
        self.persist()
        self.beat(self.tick())  # the first-ever tick is always a full card
        text = self.beat(self.tick(START + 1200))
        self.assertEqual(self.tier(text), 1, text)
        self.assertTrue(text.endswith("nothing needed"), text)
        early = self.tick(START + 1250)
        self.assertNotIn("LCARS ·", early.stdout, "A probe is not another cadence")
        self.assertNotIn("━━━ LCARS", early.stdout, "A probe is not another cadence")
        self.assertFalse(self.calls.exists(), "An unchanged beat must not push")

    def test_03_fifty_missions_and_a_long_question_render_a_clean_needs_you_card(self):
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
        self.assertEqual(self.tier(text), 3, text)
        self.assertIn("YOU   1 thing", text)
        self.assertIn("1 · RULING", text)
        self.assertIn("run-wide", text)
        self.assertIn("The captain's complete question contains", text)
        self.assertIn("REC", text)
        self.assertIn("No recommendation recorded", text)
        self.assertIn("RUN", text)
        self.assertIn("25 of 50 missions done", text)
        self.assertIn("25 running", text)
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
        self.assertEqual(self.tier(text), 3, text)
        self.assertIn("extra field", text)
        self.assertIn("REC", text)
        self.assertIn("RUN    review", text)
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

    def test_13_portfolio_counts_accumulate_without_re_announcing_old_completions(self):
        self.busy()
        self.ap["drivers"]["m-next"] = {"pid": os.getpid(), "startedAt": START + 550}
        self.persist()
        first = self.beat(self.tick())
        self.assertEqual(self.tier(first), 2, first)
        self.assertIn("1 of 3 missions done", first)
        state = self.read("missions/m-running/state.json")
        state.update(stage="done", completedAt=START + 1100)
        self.save("missions/m-running/state.json", state)
        self.ap["delegates"]["d1"]["status"] = "done"
        self.ap["drivers"].pop("m-running")
        self.persist()
        second = self.beat(self.tick(START + 1200))
        self.assertEqual(self.tier(second), 2, second)
        self.assertIn("2 of 3 missions done", second)
        third = self.tick(START + 1250)
        self.assertNotIn("LCARS ·", third.stdout, "nothing changed since the second beat")
        self.assertNotIn("━━━ LCARS", third.stdout)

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
        self.assertIn("Nothing changed since the last update", result.stdout)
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

    def test_17_the_tier1_clock_advances_by_cadence_with_no_rendered_countdown(self):
        # The old design rendered a literal "NEXT BEAT: in X" countdown; the
        # captain's three-tier design renders no such line on any tier (the
        # closest surviving content is Tier 2's ETA-based "Next: ... will, in
        # ~X", which is a GUESS about a business event, not a countdown to the
        # next scheduled beat). What still matters, and is still tested here,
        # is that the internal cadence clock (`nextAt`) advances correctly and
        # is never negative or left stale.
        self.mission("m-active", "verify")
        self.ap["drivers"]["m-active"] = {"pid": os.getpid(), "startedAt": START}
        for minutes in (4, 25, 70):
            with self.subTest(minutes=minutes):
                self.ap["cadence"] = f"{minutes} minutes"
                self.persist()
                text = self.beat(self.tick(START + minutes * 60))
                self.assertNotIn("NEXT BEAT", text)
                self.assertEqual(self.read("autopilot/progress-beat.json")["nextAt"],
                                 START + minutes * 120)

    def test_18_elapsed_text_is_never_negative_even_at_or_before_the_run_start(self):
        # The old `next_beat_time` function (and this test) guarded against a
        # rendered negative duration. That function is gone with the "NEXT
        # BEAT" line it served; `elapsed_text` is the new module's own
        # duration formatter and inherits the same guarantee.
        progress_beat = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))
        elapsed_text = progress_beat["elapsed_text"]
        for seconds, expected in ((-1500, "0m"), (-1, "0m"), (0, "0m"), (90, "1m")):
            with self.subTest(seconds=seconds):
                text = elapsed_text(seconds)
                self.assertEqual(text, expected)
                self.assertNotRegex(text, r"-\d")

    def test_19_missions_without_titles_keep_their_ids_without_placeholders(self):
        for number, fields in enumerate(({}, {"title": None}, {"title": ""},
                                         {"title": " \n "})):
            self.mission(f"m-untitled-{number}", "verify", awaitingHuman=True, **fields)
        text = self.beat(self.tick())
        self.assertEqual(self.tier(text), 3, text)
        for number in range(4):
            self.assertIn(f"m-untitled-{number}", text)
        for placeholder in ("None", "null", "unknown", "recorded item"):
            self.assertNotIn(placeholder, text)

    def test_20_next_up_and_needs_you_items_show_the_recorded_title(self):
        self.mission("m-a-next", "research", created=iso(START + 550),
                     title="Restore Research driver pickup")
        text = self.beat(self.tick())
        self.assertEqual(self.tier(text), 2, text)
        self.assertIn("Restore Research driver pickup", text)

        self.mission("m-b-gated", "verify", awaitingHuman=True,
                     title="Review the progress beat")
        self.mission("m-c-question", "verify", title="Publish the hourly report")
        self.ap["questions"] = {
            "q1": {"id": "q1", "mission": "m-c-question", "raisedAt": START,
                   "what": "May we publish the report?"}}
        self.persist()
        text = self.beat(self.tick(START + 1200))
        self.assertEqual(self.tier(text), 3, text)
        self.assertIn("Review the progress beat", text)
        self.assertIn("Publish the hourly report", text)

    def test_21_eighty_eight_titled_missions_render_a_needs_you_card_without_truncation(self):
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
        self.assertEqual(self.tier(text), 3, text)
        self.assertIn("80 of 88 missions done", text)
        self.assertIn("1 running", text)
        self.assertEqual(text.count("· RULING"), 3, text)
        for number in (82, 83, 84):
            self.assertIn(f"Review Mission {number}", text)
        self.assertNotIn("...", text)
        print(f"88-MISSION NEEDS-YOU CARD ({len(text.encode('utf-8'))} bytes):\n{text}",
              flush=True)

    def test_22_singular_counts_use_singular_nouns(self):
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap)
        current = {
            "missions": {"m-done": {"stage": "done"}},
            "questions": {"q1": {"what": "May we proceed?"}},
            "live": [], "tickets": {}, "verdicts": {}, "liveChecks": {},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        self.assertIn("YOU   1 thing", result["body"])
        self.assertNotIn("1 things", result["body"])

        run2 = dict(run, workOrder={"merge_policy": "wait"})
        current2 = {
            "missions": {"m-running": {"stage": "implement", "stageStartedAt": iso(START)}},
            "questions": {}, "live": ["m-running"], "tickets": {}, "verdicts": {},
            "liveChecks": {}, "brokenOwned": {}, "foreignStranded": {},
            "stageDurations": {"implement": [600, 1200]},
        }
        result2 = compose(run2, current2, {}, START + 600)
        self.assertEqual(result2["tier"], 2)
        self.assertIn("1 merge will", result2["body"])
        self.assertNotIn("1 merges", result2["body"])

    def test_23_plural_counts_keep_plural_nouns(self):
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap)
        current = {
            "missions": {}, "questions": {f"q{i}": {"what": "May we proceed?"} for i in range(3)},
            "live": [], "tickets": {}, "verdicts": {}, "liveChecks": {},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        self.assertIn("YOU   3 things", result["body"])

        run2 = dict(run, workOrder={"merge_policy": "wait"})
        current2 = {
            "missions": {
                "m-a": {"stage": "implement", "stageStartedAt": iso(START)},
                "m-b": {"stage": "implement", "stageStartedAt": iso(START)},
            },
            "questions": {}, "live": ["m-a", "m-b"], "tickets": {}, "verdicts": {},
            "liveChecks": {}, "brokenOwned": {}, "foreignStranded": {},
            "stageDurations": {"implement": [600, 1200]},
        }
        result2 = compose(run2, current2, {}, START + 600)
        self.assertEqual(result2["tier"], 2)
        self.assertIn("2 merges will", result2["body"])

    def test_24_long_titles_are_bounded_with_an_ellipsis_on_the_card(self):
        # S444 (original ruling, now reversed): the old design truncated an
        # over-long title to a 180-byte excerpt with one ellipsis (the
        # SMS-shaped phone-push bound). The captain's S444 redesign dropped
        # that bound entirely on the theory that a Tier 2/3 card is
        # chat-paste content, not an SMS, so nothing should ever be
        # silently cut.
        #
        # S452 (2026-12-22): the captain reversed THAT ruling after the
        # S449 capstone measured this exact title rendering at full length
        # inside this card's 60-char border, and a comma-joined "still
        # working" line hitting 284 characters on the same card - seven
        # wrapped lines on a phone. A title now gets a width budget and an
        # ellipsis ON THE CARD ONLY (`CARD_TITLE_MAX`/`card_title` in
        # progress-beat.py): this module never writes a Mission's own
        # record (state.json), and the themed standup report reads
        # `title` straight off state.json, never through this module - so
        # the full name the captain typed is never lost, only ever
        # shortened on the one surface that has to be read in four seconds
        # on a phone. The fixture `current` below stands in for that
        # record, and is asserted untouched.
        module = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))
        compose, card_title = module["compose"], module["card_title"]
        title = "Restore café Research pickup" + " préserver" * 200
        run = dict(self.ap, workOrder={"merge_policy": "merge"})
        current = {
            "missions": {"m-long": {"stage": "implement", "title": title,
                                    "stageStartedAt": iso(START)}},
            "questions": {}, "live": ["m-long"], "tickets": {}, "verdicts": {},
            "liveChecks": {}, "brokenOwned": {}, "foreignStranded": {},
            "stageDurations": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 2)
        self.assertNotIn(title, result["body"])
        bounded = card_title(title)
        self.assertLessEqual(len(bounded), 60, bounded)
        self.assertTrue(bounded.endswith("…"), bounded)
        self.assertIn(bounded, result["body"])
        # THE RECORD IS UNTOUCHED - this module has no write path to a
        # Mission's title; the fixture it read the title from still holds
        # it in full, the same guarantee state.json and the themed report
        # (which read title independently of this module) keep.
        self.assertEqual(current["missions"]["m-long"]["title"], title)

    def test_25_unusable_titles_fall_back_and_oversized_ones_are_bounded(self):
        # S452 (2026-12-22): a blank/whitespace-only title still falls back
        # to the mission id exactly as before (that half of the original
        # ruling did not change). A title that is merely VERY LONG
        # ("x" * 1200) used to render in full under the now-reversed S444
        # rule; it is now bounded by the same card-only width budget as
        # test_24, never crashing and never literally rendering "None" or
        # the old "recorded item" boilerplate.
        module = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))
        compose, card_title = module["compose"], module["card_title"]
        run = dict(self.ap, workOrder={"merge_policy": "merge"})
        for title in (None, "", " \n ", "x" * 1200):
            with self.subTest(title=repr(title)[:40]):
                current = {
                    "missions": {"m-untitled": {"stage": "implement", "title": title,
                                                "stageStartedAt": iso(START)}},
                    "questions": {}, "live": ["m-untitled"], "tickets": {}, "verdicts": {},
                    "liveChecks": {}, "brokenOwned": {}, "foreignStranded": {},
                    "stageDurations": {},
                }
                result = compose(run, current, {}, START + 600)
                self.assertEqual(result["tier"], 2)
                if title is None or not str(title).strip():
                    self.assertIn("m-untitled", result["body"])
                else:
                    bounded = card_title(title)
                    self.assertLessEqual(len(bounded), 60, bounded)
                    self.assertIn(bounded, result["body"])
                self.assertNotIn("recorded item", result["body"])
                self.assertNotIn("None", result["body"])

    def test_26_ruling_rec_is_derived_from_the_record_not_a_number_one_lookup(self):
        # The defect: with Number One off (no verdict recorded), a RULING
        # item's REC fell back to "Number One did not evaluate this question
        # (or is off)" — a non-answer that satisfies "REC is never blank"
        # while telling the captain nothing. The fix derives a real REC from
        # the recorded gate class instead. Two driverless missions at the
        # same stage, with no tickets recorded, must ALSO batch into one
        # item (requirement 2: same class + same remedy = one card entry).
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap)
        current = {
            "missions": {
                "m-fire-insights": {"stage": "align", "title": "FIRE insights"},
                "m-scenarios": {"stage": "align", "title": "Scenarios"},
            },
            "questions": {
                "q1": {"id": "q1", "mission": "m-fire-insights", "raisedAt": START,
                       "what": "Mission m-fire-insights at align has no live driver "
                               "and no gate (since 2000040870).",
                       "command": "lcars-ech next --all"},
                "q2": {"id": "q2", "mission": "m-scenarios", "raisedAt": START,
                       "what": "Mission m-scenarios at align has no live driver "
                               "and no gate (since 2000040870).",
                       "command": "lcars-ech next --all"},
            },
            "live": [], "tickets": {}, "verdicts": {}, "liveChecks": {},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        body = result["body"]
        self.assertNotIn("Number One", body, body)
        self.assertEqual(body.count("· RULING"), 1,
                         "same class + same remedy must render as ONE item: " + body)
        self.assertIn("FIRE insights", body)
        self.assertIn("Scenarios", body)
        self.assertIn("Re-drive it.", body)
        self.assertEqual(body.count("RUN    lcars-ech next --all"), 1, body)

    def test_27_ruling_rec_for_a_scope_park_question_uses_ticket_facts(self):
        # The captain's own worked example of a good REC ("Widen. The cause
        # is genuinely there, and parking costs a re-implementation") is
        # derived reasoning, not a Number One lookup. Here the record shows
        # a ticket already green for the blocked mission, so widening (not
        # parking) is the recommendation a derived REC can honestly make.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap)
        current = {
            "missions": {"m-net-worth": {"stage": "plan", "title": "Net worth screen"}},
            "questions": {
                "q1": {"id": "q1", "mission": "m-net-worth", "raisedAt": START,
                       "what": "Mission m-net-worth awaiting the captain at plan: "
                               "The fix sits in packages/db, outside the approved "
                               "plan. Widen its scope, or park it?",
                       "command": "lcars-ech exec lcars-respond/respond.sh show "
                                  "--mission m-net-worth"},
            },
            "live": [], "tickets": {"m-net-worth": {"green": 1, "total": 1, "wave": "1/1"}},
            "verdicts": {}, "liveChecks": {},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        body = result["body"]
        self.assertNotIn("Number One", body, body)
        self.assertIn("Widen.", body)
        self.assertIn("1/1", body)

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

    # -----------------------------------------------------------------
    # S444 fix round 2. D1/D2/D4/D5/D12(half) are one defect in five
    # costumes: there was no single computed truth about what needs the
    # captain. tier selection, the YOU count, the YOU text and the
    # footer each read a different thing. These tests pin each costume
    # down, plus D9 (Tier 3's missing engine footer).
    # -----------------------------------------------------------------

    def test_28_standing_needs_you_does_not_silence_tier1_liveness(self):
        # D1 - THE BLOCKER. A pending gate correctly stops REPEATING its
        # own Tier 3 card (de-dupe is correct) but must never silence the
        # Tier 1 liveness clock or the ~2h Tier 2 fallback. Ten hours, one
        # open question, sixty cadence boundaries: before the fix this
        # produced zero beats (the captain's own original complaint,
        # arrived at from the other side).
        self.mission("m-pending", "research")
        self.ap["pending"] = {
            "mission": "m-pending", "what": 'May we add "the extra field"?',
            "why": "A product decision is needed.", "command": "review",
            "rollback": "No work changed.", "raisedAt": START + 10}
        self.persist()
        first = self.beat(self.tick())
        self.assertEqual(self.tier(first), 3, first)
        beats_seen = []
        for tenminutes in range(1, 61):  # 60 cadence boundaries = 10h
            at = START + 600 + tenminutes * 600
            result = self.tick(at)
            text = result.stdout.strip()
            if text:
                beats_seen.append(text)
        self.assertGreater(
            len(beats_seen), 0,
            "60 liveness ticks over 10h with an open question produced zero "
            "beats - the run looks dead while it is alive (D1)")
        for text in beats_seen:
            self.assertNotIn("NEEDS YOU", text.splitlines()[0], text)
            self.assertNotIn("Nothing needed.\n", text + "\n", text)
            self.assertIn("pending", text, text)

    def test_29_you_headline_counts_things_not_batched_display_groups(self):
        # D2 - two distinct driverless missions batch into ONE display
        # card (same class + same remedy; test_26 covers that display
        # behaviour and must keep passing), but the YOU headline must
        # still say TWO things need him, never the display-group count.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap)
        current = {
            "missions": {
                "m-fire-insights": {"stage": "align", "title": "FIRE insights"},
                "m-scenarios": {"stage": "align", "title": "Scenarios"},
            },
            "questions": {
                "q1": {"id": "q1", "mission": "m-fire-insights", "raisedAt": START,
                       "what": "Mission m-fire-insights at align has no live driver "
                               "and no gate (since 2000040870).",
                       "command": "lcars-ech next --all"},
                "q2": {"id": "q2", "mission": "m-scenarios", "raisedAt": START,
                       "what": "Mission m-scenarios at align has no live driver "
                               "and no gate (since 2000040870).",
                       "command": "lcars-ech next --all"},
            },
            "live": [], "tickets": {}, "verdicts": {}, "liveChecks": {},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        body = result["body"]
        self.assertEqual(body.count("· RULING"), 1, "still one display card: " + body)
        self.assertIn("YOU   2 things", body, body)
        self.assertNotIn("YOU   1 thing", body, body)

    def test_30_footer_gate_count_never_a_separate_scan_from_you(self):
        # D4 - the footer's "gates open" count and the YOU line's merge
        # detection must read the SAME computed set. Under a policy where
        # a verify-stage mission raises no captain ask at all (no `wait`
        # merge policy), the footer must not claim a gate is open either -
        # the old code scanned `stage == verify` on its own, independent
        # of the policy gate the YOU line (and tier selection) actually
        # use, so the two could - and did - disagree on one card.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap, workOrder={"merge_policy": "merge"})
        current = {
            "missions": {"m-autoverify": {"stage": "verify", "title": "Auto-merge mission"}},
            "questions": {}, "live": [], "tickets": {}, "verdicts": {}, "liveChecks": {},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600, first=True)
        self.assertEqual(result["tier"], 2)
        body = result["body"]
        self.assertIn("YOU    Nothing needed.", body, body)
        self.assertIn("0 gates open", body, body)
        self.assertNotIn("1 gates open", body, body)

    def test_31_you_names_the_next_thing_instead_of_a_bare_constant(self):
        # D5 - "Nothing needed." must never be the WHOLE story when there
        # is a knowable next thing. Here: merge_policy wait, a mission
        # already at implement (a future merge), but with no recorded
        # stage-duration history yet - the ETA machinery honestly has
        # nothing to guess with, but the fix still NAMES the pending merge
        # rather than going silent about it.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap, workOrder={"merge_policy": "wait"})
        current = {
            "missions": {"m-building": {"stage": "implement", "stageStartedAt": iso(START)}},
            "questions": {}, "live": ["m-building"], "tickets": {}, "verdicts": {},
            "liveChecks": {}, "brokenOwned": {}, "foreignStranded": {},
            "stageDurations": {},  # no history yet - honest "no ETA" case
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 2)
        body = result["body"]
        self.assertIn("1 merge pending", body, body)
        self.assertNotIn("Nothing needed.\n", body, body)

    def test_32_broken_record_does_not_let_you_claim_nothing_needed(self):
        # D12 (the YOU half) - a mission whose state.json is unreadable is
        # correctly classified BROKEN (board.py's own call, not this
        # module's to second-guess), but that must not let this card's
        # YOU line claim nothing needs the captain while BLOCKED, two
        # lines down, names a broken record by id.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap)
        current = {
            "missions": {}, "questions": {}, "live": [], "tickets": {},
            "verdicts": {}, "liveChecks": {}, "stageDurations": {},
            "brokenOwned": {"m-corrupt": "unreadable or incomplete state.json"},
            "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600, first=True)
        self.assertEqual(result["tier"], 2)
        body = result["body"]
        self.assertIn("BROKEN", body, body)
        self.assertIn("1 broken record needs a look", body, body)
        self.assertNotIn("Nothing needed.\n", body, body)

    def test_33_broken_mission_does_not_contradict_next_up_on_the_same_card(self):
        # D12 (the count half) - a BROKEN mission still occupies a work
        # order scope slot, which keeps "queued" at 1 rather than silently
        # dropping to zero outstanding work (an earlier round's own fix,
        # locked in by ech-survey.test.py's
        # test_progress_beat_does_not_report_zero_work_when_an_owned_
        # mission_is_broken - "1 queued" must stay "1 queued"). What must
        # not happen is NEXT UP flatly contradicting that same count with
        # a bare "nothing queued" - it must explain the gap using the SAME
        # brokenOwned record BLOCKED already names.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap, scope=["m-corrupt"], missions={"m-corrupt": {"id": "m-corrupt"}})
        current = {
            "missions": {}, "questions": {}, "live": [], "tickets": {},
            "verdicts": {}, "liveChecks": {}, "stageDurations": {},
            "brokenOwned": {"m-corrupt": "unreadable or incomplete state.json"},
            "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600, first=True)
        body = result["body"]
        self.assertIn("1 queued", body, body)
        self.assertNotIn("  NEXT UP".ljust(2 + 10) + "nothing queued", body, body)
        self.assertIn("see BLOCKED", body, body)

    def test_34_tier3_always_ends_with_an_engine_footer(self):
        # D9 - "ENGINE on the footer always" is a binding rule. Tier 3
        # cards ended at the still-working line with no engine, no
        # gates-open, even with an engine recorded.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap, engine="copilot")
        current = {
            "missions": {}, "questions": {
                "q1": {"id": "q1", "mission": "-", "raisedAt": START, "what": "May we proceed?"}},
            "live": [], "tickets": {}, "verdicts": {}, "liveChecks": {},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        body = result["body"]
        self.assertIn("copilot", body, body)
        self.assertIn("gates open", body, body)

    def test_35_broken_mission_tickets_still_count_in_the_portfolio(self):
        # D12 (the count half, continued) - the real end-to-end path: a
        # corrupt state.json makes board.py classify a mission BROKEN, but
        # its ticket history (waves.json/events.jsonl) is a separate file,
        # untouched by the corruption, and recorded 4/4 green. That must
        # not silently vanish from the portfolio's ticket counts.
        self.mission("m-corrupt", "implement")
        self.save("missions/m-corrupt/state.json", {"id": "m-corrupt", "stage": "frobnicate"})
        self.save("missions/m-corrupt/waves.json",
                  [{"tickets": [{"id": "t1"}, {"id": "t2"}, {"id": "t3"}, {"id": "t4"}]}])
        events = "\n".join(json.dumps({"type": "ticket_green", "ticket": t})
                           for t in ("t1", "t2", "t3", "t4"))
        (self.data / "missions/m-corrupt/events.jsonl").write_text(events + "\n")
        self.mission("m-running", "implement", stageStartedAt=iso(START + 300))
        self.ap["drivers"]["m-running"] = {"pid": os.getpid(), "startedAt": START + 300}
        self.persist()
        text = self.beat(self.tick())
        self.assertEqual(self.tier(text), 2, text)
        self.assertIn("BROKEN", text)
        self.assertIn("4 of 4 tickets green", text, text)

    # -- S444 fix round 3 (D3): REC is derived for the gate classes the -----
    # product actually files through write_pending, not just the one
    # (driverless) class round 1/2 happened to cover. Each test below uses
    # the EXACT recorded wording a real write_pending call site produces
    # (ech.sh lines 5324, 6158, 6125), confirmed by a real-CLI run pasted in
    # the session report.

    def test_36_drive_failure_cap_rec_names_the_fix_before_a_blind_retry(self):
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap)
        current = {
            "missions": {"m-108": {"stage": "implement", "title": "Rate limiting on the public API"}},
            "questions": {
                "q1": {"id": "q1", "mission": "m-108", "raisedAt": START,
                       "what": "m-108 has failed 3 drives in a row (last exit 1) and "
                               "the ECH has stopped retrying it.",
                       "command": "LCARS_GATE_TIMEOUT=600 bash run.sh drive --mission m-108"}},
            "live": [], "tickets": {}, "verdicts": {}, "liveChecks": {},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        body = result["body"]
        self.assertNotIn("No recommendation recorded", body, body)
        self.assertNotIn("Number One", body, body)
        self.assertIn("last exit 1", body, body)
        self.assertIn("foreground", body, body)

    def test_37_merge_refused_rec_echoes_the_recorded_refusal_reason(self):
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap)
        current = {
            "missions": {"m-107": {"stage": "verify", "title": "Single sign-on"}},
            "questions": {
                "q1": {"id": "q1", "mission": "m-107", "raisedAt": START,
                       "what": 'LCARS refused to merge m-107 (approve exit 1): required '
                               'status check "e2e" is failing',
                       "command": "bash approve.sh --mission m-107"}},
            "live": [], "tickets": {}, "verdicts": {}, "liveChecks": {},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        body = result["body"]
        self.assertNotIn("No recommendation recorded", body, body)
        self.assertIn('required status check "e2e" is failing', body, body)
        self.assertIn("re-run approve", body, body)

    def test_38_logged_bug_blocks_land_rec_names_the_blocking_bugs(self):
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap)
        current = {
            "missions": {"m-109": {"stage": "verify", "title": "Nightly digest email"}},
            "questions": {
                "q1": {"id": "q1", "mission": "m-109", "raisedAt": START,
                       "what": "m-109 cannot be landed: its logged bug Mission(s) m-120 "
                               "are still open.",
                       "command": "bash resolve-logs.sh --parent m-109"}},
            "live": [], "tickets": {}, "verdicts": {}, "liveChecks": {},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        body = result["body"]
        self.assertNotIn("No recommendation recorded", body, body)
        self.assertIn("m-120", body, body)
        self.assertIn("re-verify and land again", body, body)

    def test_39_merge_rec_carries_a_cost_not_just_a_reason(self):
        # D3: "Merge it. All tickets are green and the live check passed;
        # nothing recorded blocks it." is a REASON with no COST. The binding
        # rule (restated by the derived RULING recs already in this module)
        # is reason AND cost.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap, workOrder={"merge_policy": "wait"})
        current = {
            "missions": {"m-ready": {"stage": "verify", "title": "Ready to ship"}},
            "questions": {}, "live": ["m-ready"],
            "tickets": {"m-ready": {"green": 3, "total": 3, "wave": "1/1"}},
            "verdicts": {}, "liveChecks": {"m-ready": True},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        body = result["body"]
        self.assertIn("Merge it.", body, body)
        reason_and_cost = body[body.index("Merge it."):]
        self.assertIn("costs", reason_and_cost.split("\n", 1)[0], reason_and_cost)

    def test_40_recorded_why_is_rendered_so_the_full_picture_claim_is_true(self):
        # D3: the no-rec boilerplate claimed "the question above is the full
        # picture" while the recorded --why text was never rendered anywhere
        # on the card - making the claim false whenever a why was recorded.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap)
        current = {
            "missions": {"m-odd": {"stage": "plan", "title": "An odd one"}},
            "questions": {
                "q1": {"id": "q1", "mission": "m-odd", "raisedAt": START,
                       "what": "Something unclassifiable needs a ruling.",
                       "why": "This specific recorded reason must reach the card.",
                       "command": "lcars-ech answered q1 \"<his answer>\""}},
            "live": [], "tickets": {}, "verdicts": {}, "liveChecks": {},
            "stageDurations": {}, "brokenOwned": {}, "foreignStranded": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        body = result["body"]
        self.assertIn("This specific recorded reason must reach the card.", body, body)
        self.assertNotIn("the question above is the full picture", body, body)

    def test_41_ask_rec_flag_is_recorded_and_preferred_over_a_derived_guess(self):
        # D3b: `ask` had no `--rec`, so a natural question with an obvious
        # answer was structurally guaranteed to render the non-REC
        # boilerplate even when the hologram DID have a view.
        self.mission("m-ship", "verify")
        asked = self.cli("ask", "Should we ship m-ship without the audit trail?",
                          "--mission", "m-ship",
                          "--why", "The audit trail job is still running.",
                          "--rec", "No. Wait for the audit trail; shipping without it "
                                   "is irreversible once live.")
        self.assertEqual(asked.returncode, 0, asked.stdout + asked.stderr)
        question = next(iter(self.read("autopilot.json")["questions"].values()))
        self.assertEqual(question["rec"],
                          "No. Wait for the audit trail; shipping without it is "
                          "irreversible once live.")
        text = self.beat(self.tick())
        self.assertEqual(self.tier(text), 3, text)
        self.assertIn("REC    No. Wait for the audit trail", text, text)
        self.assertNotIn("No recommendation recorded", text, text)

    def test_42_eta_says_overdue_instead_of_inventing_a_reassuring_near_zero_guess(self):
        # D7: 10h elapsed against a measured 2h median stage used to clamp to
        # 0 and render "~1m" - reading as "about to finish" when the stage is
        # actually 8h overdue.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap, workOrder={"merge_policy": "merge"})
        current = {
            "missions": {"m-late": {"stage": "implement", "title": "Late stage",
                                    "stageStartedAt": iso(START - 36000)}},
            "questions": {}, "live": ["m-late"], "tickets": {}, "verdicts": {},
            "liveChecks": {}, "brokenOwned": {}, "foreignStranded": {},
            "stageDurations": {"implement": [7200, 7200]},
        }
        result = compose(run, current, {}, START)
        self.assertEqual(result["tier"], 2)
        body = result["body"]
        self.assertIn("OVERDUE", body, body)
        self.assertNotIn("~1m", body, body)

    def test_43_paused_mission_is_not_still_working_and_not_counted_running(self):
        # D8: a mission with paused: true (what lcars-pause writes) was named
        # "Still working while you decide" and counted in "N running". A
        # paused mission is not working.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap, workOrder={"merge_policy": "wait"})
        current = {
            "missions": {
                "m-paused": {"stage": "implement", "title": "Paused one", "paused": True},
                "m-verify": {"stage": "verify", "title": "Needs a merge"},
            },
            "questions": {}, "live": ["m-paused", "m-verify"], "tickets": {}, "verdicts": {},
            "liveChecks": {}, "brokenOwned": {}, "foreignStranded": {},
            "stageDurations": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        body = result["body"]
        self.assertNotIn("Paused one", body, body)
        self.assertIn("1 running", body, body)
        self.assertNotIn("2 running", body, body)

    def test_44_still_working_line_caps_the_list_instead_of_an_unreadable_run_on(self):
        # D8: "Still working while you decide" comma-joined six full titles
        # (one of them 109 characters) into a 284-character line - seven
        # wrapped lines on a phone. The list itself must have a width budget
        # even though individual titles (test_24/25, locked) never truncate.
        compose = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["compose"]
        run = dict(self.ap, workOrder={"merge_policy": "wait"})
        missions = {"m-gate": {"stage": "verify", "title": "Needs a merge"}}
        live = ["m-gate"]
        for i in range(6):
            mid = f"m-busy-{i}"
            missions[mid] = {"stage": "implement", "title": f"Busy mission number {i}"}
            live.append(mid)
        current = {
            "missions": missions, "questions": {}, "live": live, "tickets": {},
            "verdicts": {}, "liveChecks": {}, "brokenOwned": {}, "foreignStranded": {},
            "stageDurations": {},
        }
        result = compose(run, current, {}, START + 600)
        self.assertEqual(result["tier"], 3)
        body = result["body"]
        still = next(line for line in body.splitlines() if line.startswith("  Still working"))
        self.assertLessEqual(len(still), 120, still)
        self.assertIn("more", still, still)

    def test_45_portfolio_total_never_reads_smaller_than_the_actual_roster(self):
        # S450 (captain-visible number #1, from the capstone): a bug
        # Mission filed mid-run is never added to the work order's
        # declared `scope` list (nothing in this codebase does that), so a
        # bare `len(scope)` denominator can read SMALLER than the roster
        # `done` is counting over - this exact card measured "6 of 5
        # missions done" while the HTML standup, whose own scope is every
        # mission DIRECTORY on disk, correctly said "6 of 7" at the same
        # instant. The denominator must never undercount the numerator's
        # own roster.
        counts = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))["portfolio_counts"]
        run = dict(self.ap, scope=["m-a", "m-b", "m-c", "m-d", "m-e"])
        missions = {f"m-{c}": {"stage": "done"} for c in "abcde"}
        missions["m-core-bug-x"] = {"stage": "done", "type": "bug"}
        missions["m-core-bug-y"] = {"stage": "implement", "type": "bug"}
        current = {"missions": missions, "live": ["m-core-bug-y"], "tickets": {}}
        result = counts(run, current)
        self.assertEqual(result["done"], 6)
        self.assertEqual(result["total"], 7, "declared scope (5) undercounts the real roster (7)")
        self.assertLessEqual(result["done"], result["total"],
                             "a portfolio card must never say more done than total")


if __name__ == "__main__":
    unittest.main()
