"""Stall alarms survive malformed records and unavailable deduplication state."""
import json
import fcntl
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule


class Notifications(unittest.TestCase):
    def setUp(self):
        Path(".test-artifacts").mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=".test-artifacts", prefix="stalled-notify-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.calls = self.root / "calls.jsonl"
        self.notify = self.root / "notify"
        self.notify.write_text(
            "#!/usr/bin/env python3\nimport json, os, sys\n"
            "with open(os.environ['STALL_CALLS'], 'a') as f:\n"
            " f.write(json.dumps(sys.argv[1:]) + '\\n')\n")
        self.notify.chmod(0o755)
        self.env = dict(os.environ, STALL_CALLS=str(self.calls))
        self.state = self.root / "stalled-notifications.json"

    def record(self, name):
        return [name, "implement", "", "1", "1", "", "0", "3", "",
                f"STALLED: {name}", "0", f"pick up {name}", ""]

    def run_notifier(self, *records, report=None):
        return subprocess.run(
            ["python3", "skills/lcars-eeh/stalled-notify.py", str(self.state),
             str(self.notify), "config.json", "2000000000",
             *(field for record in records for field in record)],
            input=report if report is not None else
            "\n".join(f"STALLED: {record[0]}" for record in records),
            env=self.env, capture_output=True, text=True, timeout=5)

    def notifications(self):
        return [json.loads(line) for line in self.calls.read_text().splitlines()] \
            if self.calls.exists() else []

    def captured_records(self):
        argv = json.loads(Path("tests/fixtures/s401-notifier-argv.json").read_text())
        self.assertEqual(len(argv), 70)
        return [argv[i:i + 13] for i in range(5, len(argv), 13)]

    def captured_report(self, records):
        return ("2 mission(s) need attention — each line above names what clears it. "
                "Run `lcars-ech next` for the step.\n"
                + "\n".join(record[9] for record in records if record[0].startswith("tier:"))
                + "\n3 tier contradiction(s) need attention.")

    def test_real_scale_overflow_fires_remembers_all_identities_and_notifies_once(self):
        records = self.captured_records()
        report = self.captured_report(records)
        self.assertGreater(len((report + "\n" + records[1][9]).encode("utf-8")), 1024)
        first = self.run_notifier(*records, report=report)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(len(self.notifications()), 1)
        self.assertTrue(self.state.exists(), first.stderr)
        tracking = json.loads(self.state.read_text())
        self.assertEqual(set(tracking), {record[0] for record in records})
        for record in records:
            self.assertEqual(tracking[record[0]]["signature"],
                             record[1:7] + [record[10]])
        second = self.run_notifier(*records, report=report)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(len(self.notifications()), 1)
        self.assertNotIn("notification/state error", first.stderr + second.stderr)

    def test_real_scale_phone_summary_is_bounded_even_when_tracking_is_broken(self):
        records = self.captured_records()
        for broken_state in (False, True):
            with self.subTest(broken_state=broken_state):
                if broken_state:
                    self.state.write_text("{broken")
                result = self.run_notifier(*records, report=self.captured_report(records))
                self.assertEqual(result.returncode, 0, result.stderr)
                payload = self.notifications()[-1][2]
                self.assertLessEqual(len(payload.encode("utf-8")), 1024)
                self.assertIn("Summarised: 5 finding(s)", payload)
                self.assertIn("`lcars-ech stalled`", payload)
                self.assertNotIn("[truncated]", payload)
                if broken_state:
                    self.assertIn("notification/state error", result.stderr)
                    self.assertEqual(self.state.read_text(), "{broken")
                else:
                    self.assertIn("`lcars-ech drive lcars-20261207-023-6a71`", payload)

    def test_short_trailing_record_does_not_silence_alarm(self):
        result = self.run_notifier(self.record("m-good"), ["tier:C07", "delegation", "T1"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("tier:C07", result.stderr)
        self.assertIn("unparseable", result.stderr)
        self.assertIn("STALLED: m-good", self.notifications()[0][2])

    def test_malformed_middle_record_names_error_and_keeps_all_good_findings(self):
        broken = self.record("m-broken")
        broken[7] = "not-a-priority"
        result = self.run_notifier(self.record("m-first"), broken, self.record("m-last"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("unparseable", result.stderr)
        self.assertIn("m-broken", result.stderr)
        payload = "\n".join(call[2] for call in self.notifications())
        self.assertIn("STALLED: m-first", payload)
        self.assertIn("STALLED: m-last", payload)

    def test_tracking_failures_still_fire_without_overwriting_bad_state(self):
        for reason in ("invalid-json", "invalid-shape", "parent-file", "locked", "write-failure"):
            with self.subTest(reason=reason):
                directory = self.root / reason
                directory.mkdir()
                self.state = directory / "state.json"
                lock = None
                if reason == "invalid-json":
                    self.state.write_text("{broken")
                elif reason == "invalid-shape":
                    self.state.write_text('{"m-good": {}}')
                elif reason == "parent-file":
                    self.state = directory / "file/state.json"
                    self.state.parent.write_text("not a directory")
                elif reason == "locked":
                    lock = self.state.with_suffix(".lock").open("a")
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                else:
                    self.state.with_suffix(".new").mkdir()
                before = len(self.notifications())
                try:
                    result = self.run_notifier(self.record("m-good"))
                finally:
                    if lock:
                        lock.close()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("stalled notification/state error:", result.stderr)
                self.assertEqual(len(self.notifications()), before + 1)
                self.assertIn("STALLED: m-good", self.notifications()[-1][2])
                if reason == "invalid-json":
                    self.assertEqual(self.state.read_text(), "{broken")
                elif reason == "invalid-shape":
                    self.assertEqual(self.state.read_text(), '{"m-good": {}}')

    def test_only_malformed_record_still_fires_raw_finding(self):
        result = self.run_notifier(["tier:C07", "delegation", "T1"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("unparseable", result.stderr)
        self.assertIn("tier:C07", self.notifications()[0][2])

    def test_real_stalled_produces_complete_contradictions_and_dedupes(self):
        repo = self.root / "repo"
        lcars = repo / ".git/lcars"
        lcars.mkdir(parents=True)
        (lcars / "config.json").write_text("{}")
        (lcars / "autopilot.json").write_text(json.dumps({
            "scope": ["C07", "C08"],
            "units": {
                "C07": {"tier": "T1", "tierAt": 1, "tierWhy": "implementation"},
                "C08": {"tier": "T2", "tierAt": 2, "tierWhy": "research"}},
        }))
        environment = dict(self.env, LCARS_ECH_CWD=str(repo),
                           LCARS_NOTIFY=str(self.notify), LCARS_SELF_CMD="lcars-ech")
        for _ in range(2):
            result = subprocess.run(
                ["bash", "skills/lcars-eeh/ech.sh", "stalled"],
                env=environment, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("unparseable", result.stderr)
            self.assertNotIn("notification/state error", result.stderr)
            lines = [line for line in result.stdout.splitlines() if "CONTRADICTION:" in line]
            self.assertEqual(len(lines), 2)
            for line in lines:
                self.assertIn(line, self.notifications()[0][2])
        self.assertEqual(len(self.notifications()), 1)
        tracking = json.loads((lcars / "autopilot/stalled-notifications.json").read_text())
        self.assertEqual(set(tracking), {"tier:C07", "tier:C08"})
        self.assertTrue(all(value["signature"][-1] == "0" for value in tracking.values()))

    def test_delivery_start_failure_is_not_reported_as_success_or_remembered(self):
        self.notify.unlink()
        result = self.run_notifier(self.record("m-good"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("notification/state error", result.stderr)
        self.assertFalse(self.state.exists())

    def test_tracking_failure_fallback_keeps_findings_not_just_the_count(self):
        self.state.write_text("{broken")
        result = self.run_notifier(
            self.record("m-first"), self.record("m-last"),
            report="2 mission(s) need attention")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = self.notifications()[0][2]
        self.assertIn("2 mission(s) need attention", payload)
        self.assertIn("STALLED: m-first", payload)
        self.assertIn("STALLED: m-last", payload)


if __name__ == "__main__":
    unittest.main()
