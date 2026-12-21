"""The heartbeat report and the walk-away notification, at their public seams."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from clock_harness import guard_clock_suite as setUpModule
import uuid


class Stalled(unittest.TestCase):
    def setUp(self):
        self.root = Path(os.environ.get("LCARS_ECH_STALLED_ARTIFACTS", ".test-artifacts")) / ("ech-stalled-" + uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.root)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.lcars = self.repo / ".git/lcars"
        self.lcars.mkdir(parents=True)
        (self.lcars / "config.json").write_text("{}")
        self.ap = {"drivers": {}}
        self.save()
        self.calls = self.root / "notifications.jsonl"
        self.notify = self.root / "notify"
        self.notify.write_text(
            "#!/usr/bin/env python3\nimport json, os, sys\n"
            "with open(os.environ['STALL_CALLS'], 'a') as f:\n"
            " f.write(json.dumps([os.environ.get('LCARS_CFG'), *sys.argv[1:]])+'\\n')\n")
        self.notify.chmod(0o755)
        self.clock = self.root / "bin"
        self.clock.mkdir()
        date = self.clock / "date"
        date.write_text("#!/bin/sh\nprintf '%s\\n' \"${STALL_NOW:-2000000000}\"\n")
        date.chmod(0o755)
        self.env = dict(os.environ, LCARS_ECH_CWD=str(self.repo),
                        LCARS_NOTIFY=str(self.notify), STALL_CALLS=str(self.calls),
                        LCARS_SELF_CMD="lcars-ech",
                        PATH=str(self.clock.resolve()) + os.pathsep + os.environ["PATH"])

    def save(self):
        (self.lcars / "autopilot.json").write_text(json.dumps(self.ap))

    def mission(self, name="m-one", stage="plan-review"):
        directory = self.lcars / "missions" / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "state.json").write_text(json.dumps({"id": name, "stage": stage}))
        self.ap["drivers"][name] = {"exitedAt": 1, "exitCode": 0}
        self.save()

    def report(self):
        result = subprocess.run(
            ["bash", os.environ.get("LCARS_ECH_SCRIPT", "skills/lcars-eeh/ech.sh"),
             "stalled"], env=self.env,
            stdin=subprocess.DEVNULL, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        baseline = os.environ.get("LCARS_ECH_STALLED_BASELINE")
        if baseline:
            old = subprocess.run(["bash", baseline, "stalled"], env=self.env,
                                 stdin=subprocess.DEVNULL, capture_output=True)
            self.assertEqual(result.returncode, old.returncode)
            self.assertEqual(result.stdout, old.stdout)
        return result

    def notifications(self):
        return [json.loads(line) for line in self.calls.read_text().splitlines()] \
            if self.calls.exists() else []

    def assert_selected_report(self, body, report, mission):
        lines = report.stdout.decode().splitlines()
        start = next(i for i, line in enumerate(lines) if f": {mission} " in line)
        selected = [lines[start]]
        for line in lines[start + 1:]:
            if not line.startswith("  "):
                break
            selected.append(line)
        self.assertIn("\n".join(selected), body)

    def test_one_stall_sends_one_decision_ready_existing_report(self):
        self.mission()
        result = self.report()
        self.assertEqual(result.stdout, (
            "STALLED: m-one (stage=plan-review, exit=0) — its driver ended and nobody picked it up.\n"
            "  → what clears it: `lcars-ech record drivers.m-one.pickedUpAt 2000000000` once you have picked it up; "
            "`lcars-ech next` names the step.\n"
            "1 mission(s) need attention — each line above names what clears it. "
            "Run `lcars-ech next` for the step.\n"
        ).encode())
        calls = self.notifications()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1:3], ["m-one", "stalled"])
        self.assert_selected_report(calls[0][3], result, "m-one")
        self.assertIn("m-one (stage=plan-review, exit=0)", calls[0][3])
        self.assertIn("what clears it: `lcars-ech record drivers.m-one.pickedUpAt", calls[0][3])
        self.assertTrue(calls[0][0].endswith(".git/lcars/config.json"))

    def test_identical_observation_does_not_repeat_the_ping(self):
        self.mission()
        first = self.report()
        self.env["STALL_NOW"] = "2000003600"
        second = self.report()
        self.assertNotEqual(first.stdout, second.stdout)
        self.assertEqual(len(self.notifications()), 1)

    def test_new_nonselected_stall_is_named_without_losing_urgent_cure(self):
        self.mission("a-urgent", stage="implement")
        state = self.lcars / "missions/a-urgent/state.json"
        state.write_text(json.dumps({
            "id": "a-urgent", "stage": "implement", "failedStage": "validate",
            "failedAt": "2026-12-09T16:36:00Z", "failedReason": "worker exited"}))
        self.report()
        self.mission("z-new")
        result = self.report()
        calls = self.notifications()
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[-1][3].startswith("2 mission(s) need attention"))
        self.assertIn("z-new", calls[-1][3])
        self.assertEqual(calls[-1][1], "a-urgent")
        self.assert_selected_report(calls[-1][3], result, "a-urgent")
        self.mission("z-another")
        self.report()
        self.assertIn("z-another", self.notifications()[-1][3])

    def test_irrelevant_exit_correction_dedupes_delivery_but_witness_and_day_ping(self):
        self.mission(stage="implement")
        state = self.lcars / "missions/m-one/state.json"
        failed = {"id": "m-one", "stage": "implement", "failedStage": "validate",
                  "failedAt": "2026-12-09T16:36:00Z", "failedReason": "worker exited"}
        state.write_text(json.dumps(failed))
        self.report()
        self.env["STALL_NOW"] = "2000003600"
        self.ap["drivers"]["m-one"]["exitCode"] = 7
        self.save()
        self.report()
        self.assertEqual(len(self.notifications()), 1)
        failed["failedAt"] = "2026-12-09T17:36:00Z"
        state.write_text(json.dumps(failed))
        self.report()
        self.assertEqual(len(self.notifications()), 2)
        self.assertIn("2026-12-09T17:36:00Z", self.notifications()[-1][3])
        self.env["STALL_NOW"] = "2000090000"
        self.report()
        self.assertEqual(len(self.notifications()), 3)

    def test_record_only_third_failure_escalates_with_a_cure_drive_accepts(self):
        self.mission(stage="implement")
        state = self.lcars / "missions/m-one/state.json"
        state.write_text(json.dumps({
            "id": "m-one", "stage": "implement", "failedStage": "validate",
            "failedAt": "2026-12-09T16:36:00Z", "failedReason": "worker exited"}))
        self.ap["drivers"]["m-one"]["failures"] = 2
        self.save()
        before = self.report()
        self.ap["drivers"]["m-one"]["failures"] = 3
        self.save()
        after = self.report()
        self.assertEqual(after.stdout, before.stdout)
        calls = self.notifications()
        self.assertEqual(len(calls), 2)
        self.assertIn("3", calls[-1][3])
        self.assertIn("RETRIES BLOCKED", calls[-1][3])
        self.assertIn("`lcars-ech status`", calls[-1][3])
        self.assertIn("`lcars-ech record drivers.m-one.failures ''`", calls[-1][3])
        self.assertNotIn("what clears it: `lcars-ech drive m-one`", calls[-1][3])
        self.report()
        self.assertEqual(len(self.notifications()), 2)

    def test_legacy_six_field_receipt_migrates_but_malformed_counter_is_explicit(self):
        self.mission()
        self.report()
        tracking = self.lcars / "autopilot/stalled-notifications.json"
        receipt = json.loads(tracking.read_text())["m-one"]
        legacy = {"signature": receipt["signature"][:6], "notifiedAt": receipt["notifiedAt"]}
        tracking.write_text(json.dumps({"m-one": legacy}))
        self.report()
        self.assertEqual(len(self.notifications()), 1)
        self.ap["drivers"]["m-one"]["failures"] = 3
        self.save()
        self.report()
        self.assertEqual(len(self.notifications()), 2)
        receipt = json.loads(tracking.read_text())
        receipt["m-one"]["signature"][-1] = None
        corrupt = json.dumps(receipt)
        tracking.write_text(corrupt)
        self.assertIn(b"stalled notification/state error:", self.report().stderr)
        self.assertEqual(tracking.read_text(), corrupt)
        self.assertEqual(len(self.notifications()), 3)

    def test_utf8_phone_bound_keeps_count_cure_and_dedupes_hidden_corrections(self):
        self.mission(stage="implement")
        state = self.lcars / "missions/m-one/state.json"
        failed = {"id": "m-one", "stage": "implement", "failedStage": "validate",
                  "failedAt": "2026-12-09T16:36:00Z",
                  "failedReason": "worker exited: " + "é" * 700 + "hidden-a" + "終" * 700}
        state.write_text(json.dumps(failed))
        lock = self.lcars / "missions/m-one/driver.lock"
        lock.mkdir()
        (lock / "pid").write_text("99999999")
        self.report()
        body = self.notifications()[-1][3]
        self.assertLessEqual(len(body.encode("utf-8")), 1024)
        self.assertTrue(body.startswith("1 mission(s) need attention"))
        self.assertIn("[truncated]", body)
        self.assertIn("what clears it: `lcars-ech drive m-one`", body)
        self.assertIn("record drivers.m-one.pickedUpAt` does NOT silence this line", body)
        self.assertNotIn("hidden-a", body)
        self.env["STALL_NOW"] = "2000003600"
        failed["failedReason"] = failed["failedReason"].replace("hidden-a", "hidden-b")
        state.write_text(json.dumps(failed))
        self.report()
        self.assertEqual(len(self.notifications()), 1)
        failed["failedReason"] = "NEW witness: " + failed["failedReason"]
        state.write_text(json.dumps(failed))
        self.report()
        self.assertEqual(len(self.notifications()), 2)
        self.assertIn("NEW witness", self.notifications()[-1][3])
        self.mission("z-new")
        self.report()
        self.assertIn("z-new", self.notifications()[-1][3])
        self.assertIn("`lcars-ech drive m-one`", self.notifications()[-1][3])
        self.assertLessEqual(len(self.notifications()[-1][3].encode("utf-8")), 1024)
        self.ap["drivers"]["m-one"]["failures"] = 3
        self.save()
        self.report()
        body = self.notifications()[-1][3]
        self.assertLessEqual(len(body.encode("utf-8")), 1024)
        self.assertIn("RETRIES BLOCKED", body)
        self.assertIn("`lcars-ech record drivers.m-one.failures ''`", body)

    def test_nonselected_witness_correction_and_failure_cap_are_visible(self):
        for name in ("a-urgent", "z-changed"):
            self.mission(name, stage="implement")
            state = self.lcars / "missions" / name / "state.json"
            state.write_text(json.dumps({
                "id": name, "stage": "implement", "failedStage": "validate",
                "failedAt": "2026-12-09T16:36:00Z", "failedReason": "worker exited"}))
        self.report()
        state = self.lcars / "missions/z-changed/state.json"
        failed = json.loads(state.read_text())
        for reason in ("proof gate refused", "missing dependency"):
            failed["failedReason"] = reason
            state.write_text(json.dumps(failed))
            self.report()
            body = self.notifications()[-1][3]
            self.assertIn(reason, body)
            self.assertIn("z-changed", body)
            self.assertIn("`lcars-ech drive a-urgent`", body)
        self.assertEqual(len(self.notifications()), 3)
        self.env["STALL_NOW"] = "2000003600"
        self.ap["drivers"]["z-changed"]["exitCode"] = 7
        self.save()
        self.report()
        self.assertEqual(len(self.notifications()), 3)
        self.ap["drivers"]["z-changed"]["failures"] = 3
        self.save()
        self.report()
        body = self.notifications()[-1][3]
        self.assertEqual(len(self.notifications()), 4)
        self.assertIn("RETRIES BLOCKED", body)
        self.assertIn("`lcars-ech record drivers.z-changed.failures ''`", body)
        self.assertIn("`lcars-ech drive a-urgent`", body)
        self.assertLessEqual(len(body.encode("utf-8")), 1024)

    def test_summary_prioritizes_failed_then_dead_lock_then_oldest_witness_and_id(self):
        self.env["STALL_NOW"] = "1796837760"
        self.mission("a-unclaimed", stage="plan-review")
        for number in range(9):
            self.mission(f"m-other-{number}")
        self.mission("z-failed", stage="implement")
        state = self.lcars / "missions/z-failed/state.json"
        state.write_text(json.dumps({
            "id": "z-failed", "stage": "implement", "failedStage": "validate",
            "failedAt": "2026-12-09T16:36:00Z", "failedReason": "worker exited"}))
        self.ap["drivers"]["z-failed"]["exitedAt"] = 1796834160
        self.save()
        failed_lock = self.lcars / "missions/z-failed/driver.lock"
        failed_lock.mkdir()
        (failed_lock / "pid").write_text("99999999")
        first = self.report()
        self.assertEqual(len(self.notifications()), 1)
        call = self.notifications()[-1]
        self.assertEqual(call[1], "z-failed")
        self.assertTrue(call[3].startswith("11 mission(s) need attention"), call[3])
        self.assert_selected_report(call[3], first, "z-failed")
        self.assertIn("its drive lock is still held by pid 99999999", call[3])
        self.assertIn("`lcars-ech drive z-failed`", call[3])
        self.assertIn("Since: 2026-12-09T16:36:00Z; elapsed: 3600s (60m)", call[3])
        self.assertNotIn("STALLED: a-unclaimed", call[3])
        self.assertLessEqual(len(call[3]), 1024)

        # A dead lock outranks an earlier, older unclaimed driver.
        self.env["STALL_NOW"] = "2000000000"
        state.write_text(json.dumps({"id": "z-failed", "stage": "done"}))
        for number in range(9):
            self.ap["drivers"][f"m-other-{number}"]["pickedUpAt"] = 2
        self.save()
        self.mission("y-interrupted")
        lock = self.lcars / "missions/y-interrupted/driver.lock"
        lock.mkdir()
        (lock / "pid").write_text("99999999")
        self.ap["drivers"].pop("y-interrupted")
        self.save()
        second = self.report()
        self.assertEqual(self.notifications()[-1][1], "y-interrupted")
        self.assert_selected_report(self.notifications()[-1][3], second, "y-interrupted")

        # At equal urgency, a known older epoch beats a newer one.
        (lock / "pid").unlink()
        lock.rmdir()
        self.mission("z-oldest")
        self.ap["drivers"]["a-unclaimed"]["exitedAt"] = 1999999900
        self.ap["drivers"]["z-oldest"]["exitedAt"] = 1999992800
        self.save()
        self.report()
        self.assertEqual(self.notifications()[-1][1], "z-oldest")
        self.mission("b-tied")
        self.ap["drivers"]["b-tied"]["exitedAt"] = 1999992800
        self.save()
        self.report()
        self.assertEqual(self.notifications()[-1][1], "b-tied")

    def test_epoch_age_is_visible_but_clock_changes_stay_quiet_and_cure_works(self):
        self.mission()
        self.ap["drivers"]["m-one"]["exitedAt"] = 1999996400
        self.save()
        first = self.report()
        body = self.notifications()[0][3]
        self.assertIn("Since: 1999996400; elapsed: 3600s (60m)", body)
        self.assert_selected_report(body, first, "m-one")
        self.env["STALL_NOW"] = "2000003600"
        self.report()
        self.assertEqual(len(self.notifications()), 1)
        self.env["STALL_NOW"] = "2000086400"
        self.report()
        self.assertEqual(len(self.notifications()), 2)
        self.assertIn("elapsed: 90000s (1500m)", self.notifications()[-1][3])
        cure = subprocess.run(
            ["bash", os.environ.get("LCARS_ECH_SCRIPT", "skills/lcars-eeh/ech.sh"),
             "record", "drivers.m-one.pickedUpAt", "2000086400"],
            env=self.env, stdin=subprocess.DEVNULL, capture_output=True)
        self.assertEqual(cure.returncode, 0, cure.stderr.decode())
        self.assertEqual(self.report().stdout, b"")
        self.assertEqual(len(self.notifications()), 2)

    def test_iso_failed_age_stage_and_unknown_witness_are_explicit(self):
        self.env["STALL_NOW"] = "1796837760"
        self.mission("z-failed", stage="implement")
        self.ap["drivers"].pop("z-failed")
        self.save()
        state = self.lcars / "missions/z-failed/state.json"
        failed = {"id": "z-failed", "stage": "implement", "failedStage": "validate",
                  "failedAt": "2026-12-09T16:36:00Z", "failedReason": "worker exited"}
        state.write_text(json.dumps(failed))
        first = self.report()
        body = self.notifications()[0][3]
        self.assertIn("Stage: implement", body)
        self.assertIn("Since: 2026-12-09T16:36:00Z; elapsed: 3600s (60m)", body)
        self.assert_selected_report(body, first, "z-failed")
        self.assertLessEqual(len(body), 1024)
        self.env["STALL_NOW"] = "1796841360"
        self.report()
        self.assertEqual(len(self.notifications()), 1)

        # A known witness wins an urgency tie even against an earlier unknown ID.
        self.mission("a-unknown")
        self.ap["drivers"].pop("a-unknown")
        self.save()
        unknown = self.lcars / "missions/a-unknown/state.json"
        unknown.write_text(json.dumps(dict(failed, id="a-unknown", failedAt="bad-time")))
        self.report()
        self.assertEqual(self.notifications()[-1][1], "z-failed")
        state.write_text(json.dumps({"id": "z-failed", "stage": "done"}))
        for value in ("", "bad-time", "2039-01-01T00:00:00Z"):
            with self.subTest(witness=value):
                unknown.write_text(json.dumps(dict(failed, id="a-unknown", failedAt=value)))
                result = self.report()
                body = self.notifications()[-1][3]
                self.assertEqual(self.notifications()[-1][1], "a-unknown")
                self.assertIn("elapsed: unknown", body)
                self.assertIn("Since: " + (value if value.startswith("2039") else "unknown"), body)
                self.assert_selected_report(body, result, "a-unknown")

    def test_batch_new_mission_and_recovery_only_alert_when_action_is_new(self):
        self.assertEqual(self.report().stdout, b"")
        self.assertEqual(self.notifications(), [])
        for number in range(11):
            self.mission(f"m-{number:02}")
        report = self.report()
        self.assertEqual(len(self.notifications()), 1)
        body = self.notifications()[0][3]
        self.assertTrue(body.startswith("11 mission(s) need attention"), body)
        self.assertLessEqual(len(body), 1024)
        self.assert_selected_report(body, report, "m-00")
        self.assertNotIn("STALLED: m-01", body)
        self.report()
        self.assertEqual(len(self.notifications()), 1)
        self.mission("m-new")
        self.report()
        self.assertEqual(len(self.notifications()), 2)
        self.assertTrue(self.notifications()[-1][3].startswith("12 mission(s) need attention"))
        self.ap["drivers"]["m-new"]["pickedUpAt"] = 2
        self.save()
        self.report()
        self.assertEqual(len(self.notifications()), 2)
        for driver in self.ap["drivers"].values():
            driver["pickedUpAt"] = 2
        self.save()
        self.assertEqual(self.report().stdout, b"")
        self.assertEqual(len(self.notifications()), 2)
        self.mission("m-new")
        self.report()
        self.assertEqual(len(self.notifications()), 3)

    def test_quiet_reping_waits_a_full_day_and_changed_stage_alerts_immediately(self):
        self.mission()
        self.report()
        self.env["STALL_NOW"] = "2000086399"
        self.report()
        self.assertEqual(len(self.notifications()), 1)
        self.env["STALL_NOW"] = "2000086400"
        self.report()
        self.assertEqual(len(self.notifications()), 2)
        self.report()
        self.assertEqual(len(self.notifications()), 2)
        self.mission(stage="implement")
        self.report()
        self.assertEqual(len(self.notifications()), 3)
        self.assertIn("stage=implement", self.notifications()[-1][3])

    def test_delegate_diagnostics_stay_in_log_without_expanding_mission_ping(self):
        self.mission()
        self.ap["delegates"] = {
            "d-one": {"unit": "M0", "tier": "implementor", "mission": "m-one",
                      "status": "active", "createdAt": 1999996400,
                      "lastBeatAt": 1999996400, "beats": [{"line": "checking proof"}]}}
        self.save()
        first = self.report()
        self.assertIn(b"no beat for 60m", first.stdout)
        self.assertEqual(len(self.notifications()), 1)
        self.assert_selected_report(self.notifications()[0][3], first, "m-one")
        self.assertNotIn("DELEGATE:", self.notifications()[0][3])
        self.env["STALL_NOW"] = "2000003600"
        second = self.report()
        self.assertIn(b"no beat for 120m", second.stdout)
        self.assertEqual(len(self.notifications()), 1)

    def test_bad_tracking_state_is_explicit_and_never_loses_the_report(self):
        self.mission()
        expected = self.report().stdout
        tracking = self.lcars / "autopilot/stalled-notifications.json"
        for expected_calls, invalid in enumerate(("[]", '{"m-one": {}}', "{broken"), start=2):
            tracking.write_text(invalid)
            result = self.report()
            self.assertEqual(result.stdout, expected)
            self.assertIn(b"stalled notification/state error:", result.stderr)
            self.assertNotIn(b"Traceback", result.stderr)
            self.assertEqual(len(self.notifications()), expected_calls)
            self.assertEqual(tracking.read_text(), invalid)

    def test_notify_failure_is_explicit_and_next_observation_retries(self):
        self.mission()
        original = self.notify.read_text()
        self.notify.write_text("#!/bin/sh\nexit 7\n")
        failed = self.report()
        self.assertIn(b"stalled notification/state error:", failed.stderr)
        self.assertEqual(self.notifications(), [])
        self.notify.write_text(original)
        success = self.report()
        self.assertEqual(success.stdout, failed.stdout)
        self.assertEqual(len(self.notifications()), 1)
        self.report()
        self.assertEqual(len(self.notifications()), 1)

    def test_state_io_failure_keeps_stdout_and_exit_zero(self):
        self.mission()
        expected = self.report().stdout
        directory = self.lcars / "autopilot"
        shutil.rmtree(directory)
        directory.write_text("not a directory")
        failed = self.report()
        self.assertEqual(failed.stdout, expected)
        self.assertIn(b"stalled notification/state error:", failed.stderr)
        self.assertEqual(len(self.notifications()), 2)

    def test_failed_attempt_changes_alert_but_healthy_delegate_only_does_not(self):
        self.ap["delegates"] = {
            "d-one": {"unit": "M0", "tier": "implementor", "mission": "m-one",
                      "status": "active", "createdAt": 1999996400}}
        self.save()
        self.report()
        self.assertEqual(self.notifications(), [])
        self.mission(stage="implement")
        state = self.lcars / "missions/m-one/state.json"
        failed = {"id": "m-one", "stage": "implement", "failedStage": "validate",
                  "failedAt": "2026-12-09T16:36:00Z", "failedReason": "worker exited"}
        state.write_text(json.dumps(failed))
        first = self.report()
        self.assertIn(b"FAILED AND IDLE: m-one", first.stdout)
        self.assertIn("2026-12-09T16:36:00Z", self.notifications()[0][3])
        self.assertIn("`lcars-ech drive m-one`", self.notifications()[0][3])
        self.report()
        self.assertEqual(len(self.notifications()), 1)
        failed["failedReason"] = "proof gate refused"
        state.write_text(json.dumps(failed))
        self.report()
        self.assertEqual(len(self.notifications()), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
