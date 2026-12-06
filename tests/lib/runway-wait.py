"""Public wait, work-order and probe controls; broken variants run by default."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SKILLS = Path(os.environ.get("LCARS_WAIT_SKILLS", "skills"))


class Wait(unittest.TestCase):
    def setUp(self):
        scratch = Path(".s400/tmp")
        scratch.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=scratch, prefix="wait-")
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        for name in ("lcars-init", "lcars-run", "lcars-respond",
                     "lcars-standup", "lcars-brief", "lcars-eeh"):
            shutil.copytree(SKILLS / name, self.repo / "skills" / name)
        (self.repo / "agents").mkdir()
        shutil.copyfile(Path(os.environ.get("LCARS_WAIT_AGENT", "agents/ech.md")),
                        self.repo / "agents/ech.md")
        if hasattr(self, "mutation"):
            path, old, new, count = self.mutation
            target = self.repo / path
            source = target.read_text()
            self.assertEqual(source.count(old), count, f"mutation anchor: {path}: {old}")
            target.write_text(source.replace(old, new))
        (self.repo / ".s400/tmp").mkdir(parents=True)
        self.env = dict(os.environ, TMPDIR=".s400/tmp", LCARS_GH_BIN="true",
                        LCARS_NOTIFY="true", LCARS_USAGE_CAPTURE="0",
                        LCARS_OWNER_ENFORCE="0", LCARS_RESPOND_RESUME="0",
                        PYTHONDONTWRITEBYTECODE="1")
        for key in ("LCARS_STATE_LIB", "LCARS_COMMON_LIB", "LCARS_RENDER_LIB"):
            self.env.pop(key, None)
        self.call("git", "init", "-q", "-b", "fixture")
        self.dump(".git/lcars/config.json", {"standup": "file"})
        self.dump(".git/lcars/missions/slow/state.json",
                  {"id": "slow", "stage": "validate", "awaitingHuman": False})
        (self.repo / "questions.txt").write_text("Which scope?\n")

    def call(self, *args, now=10000, code=0):
        result = subprocess.run(args, cwd=self.repo,
                                env=dict(self.env, LCARS_NOW=str(now), LCARS_WAIT_NOW=str(now)),
                                text=True, capture_output=True, timeout=20,
                                stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result

    def dump(self, path, value):
        file = self.repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(value, indent=2) + "\n")

    def park(self):
        self.call("bash", "skills/lcars-run/run.sh", "validate-pause",
                  "--mission", "slow", "--questions", "questions.txt")

    def snapshot(self, now, code=0):
        result = self.call("bash", "skills/lcars-standup/standup.sh",
                           "--mission", "slow", now=now, code=code)
        directory = self.repo / ".git/lcars/standups/latest"
        return json.loads((directory / "standup.json").read_text()), (
            directory / "index.html").read_text(), result

    def write_state(self, operation, *, now=10000, env=None, code=0):
        previous = self.env
        self.env = dict(previous, **(env or {}))
        try:
            return self.call(
                "bash", "-c", '. skills/lcars-init/lcars-state.sh; ' + operation,
                now=now, code=code)
        finally:
            self.env = previous

    def test_slow_orchestrator_surfaces_named_wait_and_forces_action(self):
        self.park()
        doc, page, result = self.snapshot(13600, code=2)
        reading = doc["rightNow"]["humanWaits"]["value"]
        self.assertEqual(reading["measuredMissions"], 1)
        self.assertEqual(reading["waitingMissions"], 1)
        row = reading["missions"][0]
        self.assertEqual(row["mission"], "slow")
        self.assertEqual(row["owner"], "ECH / captain")
        self.assertEqual(row["startedAt"], 10000)
        self.assertEqual(row["elapsedSeconds"], 3600)
        self.assertEqual(row["status"], "overdue")
        self.assertEqual(row["requiredAction"], "DELEGATE_OR_ESCALATE")
        self.assertIn("3600", page)
        self.assertIn("slow", page)
        self.assertIn("ECH / captain", page)
        self.assertIn("DELEGATE_OR_ESCALATE", result.stderr)
        if not hasattr(self, "mutation"):
            Path(".s400/wait-standup.json").write_text(json.dumps(doc, indent=2) + "\n")
            Path(".s400/wait-standup.html").write_text(page)
            print("WAIT measuredMissions=1 mission=slow owner=ECH/captain "
                  "elapsedSeconds=3600 thresholdSeconds=1800 action=DELEGATE_OR_ESCALATE",
                  flush=True)

    def test_short_normal_wait_does_not_alarm_and_boundary_does(self):
        self.park()
        doc, _, result = self.snapshot(11799)
        row = doc["rightNow"]["humanWaits"]["value"]["missions"][0]
        self.assertEqual(row["elapsedSeconds"], 1799)
        self.assertEqual(row["thresholdSeconds"], 1800)
        self.assertEqual(row["status"], "normal")
        self.assertEqual(row["requiredAction"], "none")
        self.assertNotIn("DELEGATE_OR_ESCALATE", result.stderr)
        if not hasattr(self, "mutation"):
            print("WAIT measuredMissions=1 mission=slow elapsedSeconds=1799 "
                  "thresholdSeconds=1800 action=none", flush=True)
        doc, _, _ = self.snapshot(11800, code=2)
        self.assertEqual(doc["rightNow"]["humanWaits"]["value"]["missions"][0]["status"],
                         "overdue")

    def test_repeat_does_not_reset_clock_answer_clears_and_new_gate_restarts(self):
        state = ".git/lcars/missions/slow/state.json"
        self.park()
        self.write_state(f"lcars_state_set {state} awaitingHuman true", now=11000)
        doc, _, _ = self.snapshot(11800, code=2)
        self.assertEqual(doc["rightNow"]["humanWaits"]["value"]["missions"][0]["elapsedSeconds"],
                         1800)
        self.call("bash", "skills/lcars-respond/respond.sh", "answer",
                  "--mission", "slow", "--answer", "Use measured scope", now=12000)
        doc, _, _ = self.snapshot(13000)
        self.assertEqual(doc["rightNow"]["humanWaits"]["value"]["waitingMissions"], 0)
        self.write_state(f"lcars_state_set {state} awaitingHuman true", now=13000)
        doc, _, _ = self.snapshot(13100)
        self.assertEqual(doc["rightNow"]["humanWaits"]["value"]["missions"][0]["elapsedSeconds"],
                         100)

    def test_landing_wait_is_measured_until_done(self):
        state = ".git/lcars/missions/slow/state.json"
        self.write_state(f"lcars_state_set_string {state} stage verify")
        doc, _, _ = self.snapshot(13600, code=2)
        row = doc["rightNow"]["humanWaits"]["value"]["missions"][0]
        self.assertEqual(row["reason"], "landing")
        self.assertEqual(row["elapsedSeconds"], 3600)
        self.write_state(f"lcars_state_set_string {state} stage done", now=13700)
        doc, _, _ = self.snapshot(20000)
        self.assertEqual(doc["rightNow"]["humanWaits"]["value"]["waitingMissions"], 0)

    def test_initial_prd_wait_uses_recorded_creation_not_first_observation(self):
        self.dump(".git/lcars/missions/slow/state.json",
                  {"id": "slow", "stage": "align", "prdPending": True,
                   "created": "1970-01-01T02:46:40Z"})
        doc, _, _ = self.snapshot(13600, code=2)
        row = doc["rightNow"]["humanWaits"]["value"]["missions"][0]
        self.assertEqual(row["startedAt"], 10000)
        self.assertEqual(row["elapsedSeconds"], 3600)

    def test_legacy_or_future_clock_is_unknown_not_a_fabricated_zero(self):
        for started in (None, 20000, True, "old"):
            self.dump(".git/lcars/missions/slow/state.json",
                      {"id": "slow", "stage": "validate", "awaitingHuman": True,
                       "humanWaitStartedAt": started})
            doc, page, result = self.snapshot(13600)
            row = doc["rightNow"]["humanWaits"]["value"]["missions"][0]
            self.assertIsNone(row["elapsedSeconds"])
            self.assertEqual(row["status"], "unknown")
            self.assertIn("unknown", page)
            self.assertIn("clock unknown", result.stderr)

    def test_child_wait_is_named_but_unrelated_mission_is_not_in_scope(self):
        self.dump(".git/lcars/missions/child/state.json",
                  {"parentMission": "slow", "stage": "verify", "humanWaitStartedAt": 10000})
        self.dump(".git/lcars/missions/unrelated/state.json",
                  {"stage": "verify", "humanWaitStartedAt": 10000})
        doc, _, result = self.snapshot(13600, code=2)
        reading = doc["rightNow"]["humanWaits"]["value"]
        self.assertEqual(reading["measuredMissions"], 2)
        self.assertEqual(reading["waitingMissions"], 1)
        self.assertEqual(reading["missions"][0]["mission"], "child")
        self.assertIn("child waiting on ECH / captain", result.stderr)

    def test_clock_is_recorded_on_awk_and_audited_writer_paths(self):
        state = ".git/lcars/missions/slow/state.json"
        for extra in ("", '_LCARS_OPERATOR_CONTROL="test"; '):
            self.dump(state, {"stage": "validate", "awaitingHuman": False})
            self.write_state(extra + f"lcars_state_set {state} awaitingHuman true",
                             env={"_LCARS_STATE_PY": "missing-python-for-wait-test"})
            actual = json.loads((self.repo / state).read_text())
            self.assertEqual(actual.get("humanWaitStartedAt"), 10000)

    def test_bad_clock_cannot_publish_an_unmeasured_gate(self):
        state = ".git/lcars/missions/slow/state.json"
        before = (self.repo / state).read_bytes()
        result = self.write_state(f"lcars_state_set {state} awaitingHuman true",
                                  now="invalid", code=1)
        self.assertIn("state left untouched", result.stderr)
        self.assertEqual((self.repo / state).read_bytes(), before)
        self.assertEqual(list((self.repo / state).parent.glob(".human-wait.*")), [])

    def test_generated_work_order_inherits_seats_probes_and_honest_limit(self):
        fields = {
            "spec": {"location": "product.md", "source": "product.md"},
            "slice": "Counted local instrument",
            "repo": {"mode": "existing", "name": "instrument", "path": "instrument"},
            "presence": "away", "working_hours": "none", "merge_policy": "wait",
            "cadence": "30 minutes",
            "engines": {"orchestrator": "copilot", "workers": "copilot"},
            "number_one": "off",
            "chunks": [{"id": "clock", "title": "Wait clock", "depends_on": [],
                        "source": "product.md#clock", "ui": False,
                        "ui_source": "product.md#clock"}],
            "test_budgets": [{"text": "Scoped tests <= 20 seconds.",
                              "source": "product.md#tests"}],
            "guards": [{"text": "Never bypass approval.", "source": "product.md#guards"}],
            "done_when": {"text": "Show a counted wait.", "source": "product.md#done"},
        }
        self.dump("fields.json", fields)
        prompt = self.call("bash", "skills/lcars-brief/brief.sh",
                           "assemble", "fields.json").stdout
        (self.repo / "work-order.txt").write_text(prompt)
        self.assertTrue((self.repo / "fields.work-order.json").is_file())
        self.call("bash", "skills/lcars-brief/brief.sh", "validate", "work-order.txt")
        for rule in ("Seats own chunks by default",
                     "Seats are explicitly exempt from the no-delegation rule",
                     "factory workers do not substitute for seats",
                     "Delegate landing to an authorized seat",
                     "30 minutes (1800 seconds)",
                     "Every probe must report examined, expected, and failed counts",
                     "lcars-eeh probe",
                     "Zero examined is EMPTY, never PASS",
                     "No control proves a live model obeys a written rule",
                     "64-minute"):
            self.assertIn(rule, prompt)
            (self.repo / "work-order.txt").write_text(prompt.replace(rule, "REMOVED"))
            self.call("bash", "skills/lcars-brief/brief.sh", "validate",
                      "work-order.txt", code=1)
        # A real generated work order, retained for the session readout.
        Path(".s400/generated-work-order.txt").write_text(prompt)

    def test_ech_contract_explicitly_carves_out_seats_and_names_limit(self):
        agent = (self.repo / "agents/ech.md").read_text()
        for rule in ("Seats own chunks by default",
                     "Seats are explicitly exempt from the no-delegation rule",
                     "factory workers do not substitute for seats",
                     "Delegate landing to an authorized seat",
                     "No control proves a live model obeys a written rule",
                     "64-minute"):
            self.assertIn(rule, agent)

    def probe(self, receipt, code):
        self.dump("receipt.json", receipt)
        return self.call("bash", "skills/lcars-eeh/eeh.sh",
                         "probe", "receipt.json", code=code)

    def test_empty_probe_is_not_a_pass_and_positive_probe_prints_counts(self):
        empty = self.probe({"examined": 0, "expected": 31, "failed": 0}, 2)
        self.assertIn("EMPTY examined=0 expected=31 failed=0", empty.stdout)
        self.assertNotIn("PASS", empty.stdout)
        passed = self.probe({"examined": 31, "expected": 31, "failed": 0}, 0)
        self.assertIn("PASS examined=31 expected=31 failed=0", passed.stdout)

    def test_missing_counts_partial_coverage_and_real_failures_cannot_pass(self):
        for receipt in ({}, {"examined": True, "expected": 1, "failed": 0},
                        {"examined": 1, "expected": 0, "failed": 0},
                        {"examined": 30, "expected": 31, "failed": 0},
                        {"examined": 31, "expected": 31, "failed": 1}):
            result = self.probe(receipt, 2)
            self.assertNotIn("PASS", result.stdout)
            self.assertIn("examined=", result.stdout)


class Mutations(unittest.TestCase):
    def test_default_broken_variants_are_killed_by_their_controls(self):
        state = "skills/lcars-init/lcars-state.sh"
        panel = "skills/lcars-standup/standup.py"
        probe = "skills/lcars-eeh/probe.py"
        controls = [
            ("no-start-clock", state,
             '_lcars_state_put "$tmp" humanWaitStartedAt raw "$stamp" || rc=1', ":",
             "test_slow_orchestrator_surfaces_named_wait_and_forces_action", 1),
            ("repeat-resets-clock", state, '[ "$before" != "$after" ]',
             '[ -n "$after" ] || [ "$before" != "$after" ]',
             "test_repeat_does_not_reset_clock_answer_clears_and_new_gate_restarts", 1),
            ("frozen-age", panel, "elapsed = now - started if known else None",
             "elapsed = 0 if known else None",
             "test_slow_orchestrator_surfaces_named_wait_and_forces_action", 1),
            ("late-boundary", panel, "elapsed >= HUMAN_WAIT_THRESHOLD_SECONDS",
             "elapsed > HUMAN_WAIT_THRESHOLD_SECONDS",
             "test_short_normal_wait_does_not_alarm_and_boundary_does", 1),
            ("cries-wolf", panel, "elapsed >= HUMAN_WAIT_THRESHOLD_SECONDS",
             "elapsed <= HUMAN_WAIT_THRESHOLD_SECONDS",
             "test_short_normal_wait_does_not_alarm_and_boundary_does", 1),
            ("alarm-exits-success", panel, "    if alerts:\n        sys.exit(2)",
             "    if alerts:\n        pass",
             "test_slow_orchestrator_surfaces_named_wait_and_forces_action", 1),
            ("unnamed-owner", panel, '"owner": "ECH / captain"', '"owner": "unknown"',
             "test_slow_orchestrator_surfaces_named_wait_and_forces_action", 1),
            ("landing-excluded", panel,
             'if not decision and value.get("stage") != "verify":', "if not decision:",
             "test_landing_wait_is_measured_until_done", 1),
            ("initial-wait-unmeasured", panel,
             'if started is None and value.get("prdPending") is True and recorded_string(value.get("created")):',
             "if False:",
             "test_initial_prd_wait_uses_recorded_creation_not_first_observation", 1),
            ("unknown-becomes-zero", panel,
             "elapsed = now - started if known else None",
             "elapsed = now - started if known else 0",
             "test_legacy_or_future_clock_is_unknown_not_a_fabricated_zero", 1),
            ("empty-is-pass", probe, '"EMPTY" if examined == 0 else',
             '"PASS" if examined == 0 else',
             "test_empty_probe_is_not_a_pass_and_positive_probe_prints_counts", 1),
            ("counts-not-printed", probe,
             'print(f"{outcome} examined={examined} expected={expected} failed={failed}")',
             'print(outcome)',
             "test_empty_probe_is_not_a_pass_and_positive_probe_prints_counts", 1),
            ("partial-is-pass", probe, "failed or examined != expected", "failed",
             "test_missing_counts_partial_coverage_and_real_failures_cannot_pass", 1),
            ("failures-ignored", probe, "failed or examined != expected", "examined != expected",
             "test_missing_counts_partial_coverage_and_real_failures_cannot_pass", 1),
            ("missing-counts-exit-success", probe,
             'print(f"lcars-eeh probe: {error}", file=sys.stderr)\n        return 2',
             'print(f"lcars-eeh probe: {error}", file=sys.stderr)\n        return 0',
             "test_missing_counts_partial_coverage_and_real_failures_cannot_pass", 1),
        ]
        for rule in ("Seats own chunks by default",
                     "Seats are explicitly exempt from the no-delegation rule",
                     "factory workers do not substitute for seats",
                     "Delegate landing to an authorized seat",
                     "No control proves a live model obeys a written rule",
                     "64-minute"):
            controls.append(("agent-loses-" + rule, "agents/ech.md", rule, "REMOVED",
                             "test_ech_contract_explicitly_carves_out_seats_and_names_limit", 1))
        for rule in ("Seats own chunks by default",
                     "Seats are explicitly exempt from the no-delegation rule",
                     "Every probe must report examined, expected, and failed counts",
                     "Zero examined is EMPTY, never PASS"):
            controls.append(("order-loses-" + rule, "skills/lcars-brief/brief.sh",
                             rule, "REMOVED",
                             "test_generated_work_order_inherits_seats_probes_and_honest_limit", 2))
        for name, file, old, new, method, count in controls:
            with self.subTest(mutation=name):
                case = Wait(method)
                case.mutation = (file, old, new, count)
                result = unittest.TestResult()
                case.run(result)
                self.assertEqual(result.errors, [], f"{name}: control crashed")
                self.assertEqual(len(result.failures), 1, f"{name}: mutation survived")
                self.assertNotIn("mutation anchor:", result.failures[0][1])
                print(f"MUTATION KILLED {name}", flush=True)
        print(f"MUTATIONS examined={len(controls)} killed={len(controls)} survived=0",
              flush=True)


if __name__ == "__main__":
    unittest.main()
