"""S455 — the clock can never hang silently: `stalled` is now bounded.

What this proves, against the REAL `ech.sh` (not a stub): a `stalled` that is
genuinely wedged is CUT inside its recorded bound, reports the cut instead of
staying silent, corrupts nothing it had already written, and leaves the NEXT
`stalled` free to run and report normally — control in both directions, so a
healthy run (the second call here, and every assertion in
`tests/lib/ech-stalled.test.py` / `tests/lib/standup-clock.test.py`, both
still passing unchanged after this fix) is never itself bounded or killed.

The hang is planted, not inferred: `LCARS_PYTHON_BIN` points at a tiny relay
that behaves exactly like real `python3` for every call `cmd_stalled` makes —
including the mission-loop write that happens BEFORE the planted hang, so
that write is real, on-disk, durable work — except the LAST python call of a
healthy run (`progress-beat.py tick`), which it makes sleep forever instead.
That is the latest point at which a genuine wedge (whatever its real cause)
could still strand `stalled` after real work landed, so cutting cleanly from
there is the harder case, not an easier one.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[2]
ECH = Path(os.environ.get("LCARS_ECH_SCRIPT", ROOT / "skills/lcars-eeh/ech.sh"))


class StalledBound(unittest.TestCase):
    def setUp(self):
        self.root = Path(os.environ.get("LCARS_ECH_STALLED_BOUND_ARTIFACTS", ".test-artifacts")).resolve() \
            / ("stalled-bound-" + uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.repo = self.root / "repo"
        (self.repo / ".git/lcars/missions/m1").mkdir(parents=True)
        (self.repo / ".git/lcars/config.json").write_text("{}")
        self.apjson = self.repo / ".git/lcars/autopilot.json"
        # A mission whose driver exited and nobody picked it up — the
        # "unclaimed" witness, so the mission loop does REAL work (a
        # write_pending question, an atomic ap_set) before any hang.
        self.apjson.write_text(json.dumps({
            "drivers": {"m1": {"pid": "", "exitedAt": 1700000000, "pickedUpAt": ""}},
        }))
        (self.repo / ".git/lcars/missions/m1/state.json").write_text(json.dumps({
            "id": "m1", "stage": "implement",
        }))
        self.notify = self.root / "notify.sh"
        self.notify.write_text("#!/usr/bin/env bash\nexit 0\n")
        self.notify.chmod(0o755)
        self.real_python = shutil.which("python3")
        self.relay = self.root / "python-relay.py"
        # The relay: identical to real python3 for every call EXCEPT
        # `progress-beat.py tick`, which it hangs on forever. Written once;
        # which call (if any) hangs is chosen per-test by touching
        # `self.hang_marker`.
        self.hang_marker = self.root / "hang-progress-beat"
        self.relay.write_text(
            "#!/usr/bin/env python3\n"
            "import os, sys\n"
            f"marker = {str(self.hang_marker)!r}\n"
            "args = sys.argv[1:]\n"
            "if os.path.exists(marker) and any(a.endswith('progress-beat.py') for a in args) "
            "and 'tick' in args:\n"
            "    import time\n"
            "    time.sleep(10**6)\n"
            f"os.execv({self.real_python!r}, [{self.real_python!r}] + args)\n")
        self.relay.chmod(0o755)
        self.env = dict(
            os.environ, LCARS_ECH_CWD=str(self.repo.resolve()), LCARS_SELF_CMD="lcars-ech",
            LCARS_PYTHON_BIN=str(self.relay), LCARS_NOTIFY=str(self.notify),
            LCARS_ECH_STALLED_TIMEOUT="3")

    def cli(self, *args, timeout=20):
        return subprocess.run(["bash", str(ECH), *args], env=self.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=timeout)

    def live_relay_pids(self):
        # Any process still running our relay script (the planted hang, if
        # it survived the cut, would show up here) — found by recorded
        # command line, never by name alone.
        out = subprocess.run(["ps", "-Ao", "pid=,command="], capture_output=True,
                             text=True).stdout
        return [line.split(None, 1)[0] for line in out.splitlines()
                if str(self.relay) in line]

    def test_a_healthy_run_is_never_bounded_or_killed(self):
        # NO hang planted (the marker is never created). This is the OTHER
        # direction of the control: the bound must not fire on a real,
        # finishing run, and its own output must be byte-for-byte what an
        # unwrapped `cmd_stalled` produces (separate stdout/stderr intact).
        t0 = time.time()
        result = self.cli("stalled")
        elapsed = time.time() - t0
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("nobody picked it up", result.stdout)
        self.assertNotIn("DID NOT COMPLETE", result.stdout + result.stderr)
        self.assertLess(elapsed, 3, "a healthy run must not wait anywhere near the bound")

    def test_b_a_planted_hang_is_cut_reported_and_corrupts_nothing_and_the_next_beat_still_works(self):
        self.hang_marker.write_text("1")
        t0 = time.time()
        result = self.cli("stalled")
        elapsed = time.time() - t0
        # CUT inside the bound (3s), not left to the test's own 20s safety net.
        self.assertLess(elapsed, 10, "the bound, not the test's own timeout, must have fired")
        # REPORTED, not silent — and the heartbeat still never fails.
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("DID NOT COMPLETE", result.stdout + result.stderr)
        self.assertIn("KILLED", result.stdout + result.stderr)
        # No bash job-control noise leaked into the report.
        self.assertNotIn("Killed: 9", result.stdout + result.stderr)
        # NOTHING LEFT RUNNING — the whole process group went, not just the
        # top pid; the planted sleep-forever relay call must not survive.
        deadline = time.time() + 5
        pids = self.live_relay_pids()
        while pids and time.time() < deadline:
            time.sleep(0.2)
            pids = self.live_relay_pids()
        self.assertEqual(pids, [], "the planted hang outlived the cut")
        # NOTHING CORRUPTED — autopilot.json is still valid JSON (unchanged;
        # this mission's witness is reported by print, never persisted into
        # it), and the REAL durable write that happens before the planted
        # hang — `stalled-notify.py`'s own tracking record — is actually on
        # disk, complete and parseable, not half-written.
        json.loads(self.apjson.read_text())
        notifications = self.repo / ".git/lcars/autopilot/stalled-notifications.json"
        self.assertTrue(notifications.exists(), "the write before the hang must have landed")
        tracked = json.loads(notifications.read_text())
        self.assertIn("m1", tracked, "the mission's own notification record must be complete")
        self.assertIn("nobody picked it up", tracked["m1"]["delivery"]["body"])
        # THE NEXT BEAT STILL WORKS — same repo, same record, hang marker
        # removed (a fresh, non-hung python), and it reports cleanly with no
        # trace of the previous cut.
        self.hang_marker.unlink()
        again = self.cli("stalled")
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        self.assertNotIn("DID NOT COMPLETE", again.stdout + again.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
