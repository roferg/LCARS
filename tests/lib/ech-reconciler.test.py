"""S465 — the supervisor ACTS instead of advising, and a healthy run is left alone.

THE PROOF SURFACE is the S449 rig's shape with the four conditions of the
session's brief PLANTED into a real, disposable LCARS run: an orphaned worker, a
seat silent past the limit, a Mission with no driver and no gate, and a parent
waiting on its own children. Each is asserted repaired, reclassified or
escalated.

⛔ AND THE CONTROL THAT MATTERS RUNS BOTH WAYS. A fully healthy run must produce
ZERO actions, and that control is PROVEN ABLE TO FAIL: `test_zzz_ablating_*`
removes the named guard from a COPY of the product and shows the must-not-fire
assertion go red, then proves the real product is still intact. The opposite
failure is on the record — a supervisor relaunching a seat every two minutes for
a Mission already at verify.

⛔ THE CENSUS IS A TEST, NOT A COMMENT. `s465-orphan-census.txt` measured 37
orphaned supervisors, every one with ppid 1 and its mission directory present,
the oldest of them the captain's LIVE run. `test_census_shaped_process_*` plants
that exact shape — a long-lived process reparented to init whose mission
directory still exists — and asserts the reconciler does not reap it, because
nothing RECORDED names it.

NO PROCESS IS EVER KILLED HERE BY NAME OR PATTERN. Every process this suite
starts is one it spawned itself, in its own session, whose pid it holds; teardown
signals those pids and nothing else.
"""
import fcntl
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
PRODUCT = Path(os.environ.get("LCARS_RECONCILER_PRODUCT", ROOT))


class Rig(unittest.TestCase):
    """One disposable LCARS run, planted condition by condition."""

    product = None          # set per-test by use_product(); defaults to PRODUCT

    def setUp(self):
        self.product = PRODUCT
        self.temp = tempfile.TemporaryDirectory(prefix="s465-", dir=ROOT / "tests")
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.repo,
                       capture_output=True, text=True, timeout=30)
        self.root = self.repo / ".git/lcars"
        (self.root / "missions").mkdir(parents=True)
        (self.root / "config.json").write_text("{}\n")
        self.job = {
            "startedAt": time.time(), "scope": ["C01"],
            "workOrder": {"id": "wo-465", "merge_policy": "wait",
                          "ceiling_policy": "park", "budget": {},
                          "reporting_cadence": "hourly"},
            "missions": {"C01": {"id": "m-main"}}, "drivers": {}, "delegates": {},
        }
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
                        # THE REPO FILTER IS EXERCISED EXPLICITLY, so the
                        # default (the captain's live factory) is replaced here
                        # by a path this suite owns. `test_protected_repo_*`
                        # puts the real default back and proves it refuses.
                        LCARS_RECONCILER_PROTECTED_REPOS=str(self.repo / "nowhere"),
                        LCARS_RUN_BIN=str(PRODUCT / "skills/lcars-run/run.sh"))
        self.mission("m-main", stage="implement")
        self.save_job()
        self.spawned = []
        self.addCleanup(self.stop_spawned)

    # --- the rig ------------------------------------------------------------
    def use_product(self, product):
        """Point this test at an ABLATED COPY of the product instead."""
        self.product = Path(product)
        self.env["LCARS_RUN_BIN"] = str(self.product / "skills/lcars-run/run.sh")

    def mission(self, mid, stage="implement", **fields):
        directory = self.root / "missions" / mid
        directory.mkdir(parents=True, exist_ok=True)
        state = {"id": mid, "title": f"Mission {mid}", "stage": stage,
                 "awaitingHuman": False}
        state.update(fields)
        self.write_state(mid, state)
        return directory

    def write_state(self, mid, state):
        # THE ONE-FIELD-PER-LINE SHAPE LCARS WRITES. `indent=2` produces `{`
        # alone on the first line and `}` alone on the last, which is the shape
        # gate `lcars-init/lcars-state.sh` checks before it will edit a field.
        (self.root / "missions" / mid / "state.json").write_text(
            json.dumps(state, indent=2) + "\n")

    def state(self, mid):
        return json.loads((self.root / "missions" / mid / "state.json").read_text())

    def save_job(self):
        (self.root / "autopilot.json").write_text(json.dumps(self.job, indent=2) + "\n")

    def seat(self, did="d1", mission="m-main", last_beat=None, status="minted",
             engine="copilot", model="pinned-model", beat_limit=None, open_seat=True):
        directory = self.root / "delegates" / did
        directory.mkdir(parents=True, exist_ok=True)
        if open_seat:
            (directory / "OPEN").touch()
        (directory / "BRIEF.md").write_text("Drive only the assigned Mission.\n")
        record = {"id": did, "mission": mission, "unit": "C01", "status": status,
                  "engine": engine, "model": model,
                  "briefRel": f"delegates/{did}/BRIEF.md",
                  "createdAt": int(time.time())}
        if last_beat is not None:
            record["lastBeatAt"] = int(last_beat)
        if beat_limit is not None:
            record["beatLimit"] = int(beat_limit)
        self.job["delegates"][did] = record
        self.save_job()
        self.engine_calls = self.repo / "engine-calls.jsonl"
        shim = self.repo / engine
        shim.write_text(
            "#!/usr/bin/env python3\nimport json,os,sys\n"
            f"with open({str(self.engine_calls)!r},'a') as f:\n"
            " f.write(json.dumps({'argv':sys.argv[1:],"
            "'seat':os.environ.get('LCARS_ECH_AS'),"
            "'model':os.environ.get('LCARS_WORKER_MODEL')})+'\\n')\n")
        shim.chmod(0o755)
        self.env[f"LCARS_{engine.upper()}_BIN"] = str(shim)
        return directory

    def age_mission(self, mid, seconds):
        """Make the MISSION's own advance old. Never a process clock."""
        when = time.time() - seconds
        directory = self.root / "missions" / mid
        for path in [directory / "state.json", directory / "events.jsonl",
                     directory / "pending.json"]:
            if path.exists():
                os.utime(path, (when, when))
        for path in list(directory.glob("tickets/*/result.json")) + \
                list(directory.glob("tickets/*/.commit-sha")):
            os.utime(path, (when, when))

    def spawn_sleeper(self):
        """A real, disposable process in ITS OWN SESSION. We hold its pid."""
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],
                                 stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
        self.spawned.append(child)
        for _ in range(100):
            if self.ps(child.pid):
                break
            time.sleep(0.02)
        return child

    def stop_spawned(self):
        # BY PID, ONLY EVER BY PID, and only pids this suite itself started.
        for child in reversed(self.spawned):
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except (OSError, ProcessLookupError):
                    pass
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass

    def wait_dead(self, child, limit=8.0):
        """⚠ `ps -p` LISTS A ZOMBIE. The first version of this suite asserted on
        `ps` output and reported a reaped worker as still running: the group was
        TERMed and the child became a zombie because this process had not
        collected it. Liveness is the Popen's own exit status."""
        try:
            child.wait(timeout=limit)
            return True
        except subprocess.TimeoutExpired:
            return False

    def alive(self, child):
        return child.poll() is None

    def ps(self, pid):
        out = subprocess.run(["ps", "-o", "pid=,pgid=,lstart=", "-p", str(int(pid))],
                             capture_output=True, text=True, timeout=20)
        return (out.stdout or "").strip()

    def identity(self, pid):
        """⚠ THE PRODUCT'S OWN IDENTITY STRING, not one this suite invents.

        `_live_seat_veto` compares against `ech-supervisor.py process_identity`,
        which is `ps -o lstart= -o command=`. The first version of this helper
        wrote `pid pgid lstart` instead, the comparison never matched, and the
        duplicate-hire guard silently did not fire in its own test.
        """
        code = ("import runpy;"
                f"s=runpy.run_path({str(self.product / 'skills/lcars-eeh/ech-supervisor.py')!r});"
                f"print(s['process_identity']({int(pid)}))")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                             text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return out.stdout.strip()

    def record_owner(self, directory, pid):
        (directory / "supervisor-process.json").write_text(json.dumps({
            "pid": pid, "identity": self.identity(pid),
            "engine": "copilot", "model": "pinned-model",
            "workOrderId": "wo-465"}, indent=2) + "\n")

    def wait_for_engine(self, limit=10.0):
        deadline = time.time() + limit
        while time.time() < deadline:
            if self.engine_calls.exists() and self.engine_calls.read_text().strip():
                return [json.loads(line) for line
                        in self.engine_calls.read_text().splitlines()]
            time.sleep(0.05)
        self.fail("the relaunched seat never invoked its recorded engine")

    def register_worker(self, mid, pgid, reader_pid):
        """EXACTLY where `run.sh` registers one.

        `run_worker_hang_guarded` calls the reaper with
        `LCARS_WORKER_REGISTRY="$MISSION_DIR/.workers"`, and that directory is
        what `worker_reaper_sweep` sweeps. The first version of this helper
        invented `missions/<id>/workers/w-<pgid>/` and the reconciler reaped
        NOTHING — `records_under()` walks one level, so the planted orphan was
        never found. The rig now matches the producer.
        """
        mission = self.root / "missions" / mid
        outdir = mission / ".workers" / f"out-{pgid}"
        outdir.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            [sys.executable, str(self.product / "skills/lcars-run/worker-reaper.py"),
             "register", str(outdir), str(pgid), str(reader_pid), str(self.repo)],
            capture_output=True, text=True, timeout=30,
            env=dict(self.env, LCARS_WORKER_REGISTRY=str(mission / ".workers")))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((mission / ".workers" / f"{pgid}.json").is_file(),
                        "the registry index run.sh relies on was not written")
        return outdir

    # --- the product under test ---------------------------------------------
    def reconcile(self, *extra, idle="0.5", beat="0.5", expect=0, env=None):
        result = subprocess.run(
            [sys.executable, str(self.product / "skills/lcars-eeh/ech-reconciler.py"),
             "--root", str(self.root), "--idle-seconds", str(idle),
             "--beat-seconds", str(beat), *map(str, extra)],
            cwd=self.repo, capture_output=True, text=True, timeout=180,
            env=dict(env or self.env))
        if expect is not None:
            self.assertEqual(result.returncode, expect,
                             result.stdout + result.stderr)
        return result

    def decisions(self):
        path = self.root / "decisions.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] \
            if path.exists() else []

    def actions(self):
        """Every ATTEMPT the reconciler lane recorded, as (action, target)."""
        return [(row.get("action"), row.get("delegate") or row.get("mission"))
                for row in self.decisions()
                if row.get("what") == "ech-recovery" and row.get("lane") == "reconcile"]

    def results(self, action):
        return [row for row in self.decisions()
                if row.get("what") == "ech-recovery-result"
                and row.get("action") == action]

    # =======================================================================
    # ⛔ THE MUST-NOT-FIRE ASSERTION, AND WHY IT IS NOT `actions() == []`
    # =======================================================================
    # `actions()` counts ledger rows with `what == "ech-recovery"`. A rung-3
    # ESCALATION is written as `what == "ech-reconcile-finding"`, so
    # `assertEqual(self.actions(), [])` COULD NOT TELL "left entirely alone"
    # from "escalated to the captain" — and every must-not-fire test that
    # asserted only that was blind to the whole escalate rung. Measured on the
    # real product: a gated Mission, a paused Mission and a done Mission all
    # give `actions() == []`; a bare idle Mission gives `actions() == []` AND
    # one finding. Same assertion, opposite outcomes. SIXTEEN named guards were
    # unprovable for that one reason — ablating them reddened nothing.
    #
    # So a must-not-fire claim is now asserted over ALL THREE RUNGS: the actions
    # taken, the findings raised (ledgered AND published), and the pings sent.
    def findings(self):
        """Every rung-3 FINDING the reconcile lane recorded, as (subject, why)."""
        return [(row.get("subject"), row.get("why")) for row in self.decisions()
                if row.get("what") == "ech-reconcile-finding"]

    def published(self):
        """The findings view the captain's message is built from."""
        try:
            return json.loads(
                (self.root / "ech-reconcile-findings.json").read_text())["findings"]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def pings(self):
        return (self.notifications.read_text().splitlines()
                if self.notifications.exists() else [])

    def _detail(self, result):
        if result is None:
            return ""
        return "\n" + result.stdout + result.stderr + json.dumps(
            self.decisions(), indent=2)

    def assert_left_alone(self, why, result=None):
        """NOTHING AT ALL: no repair, no escalation, no ping."""
        detail = self._detail(result)
        self.assertEqual(self.actions(), [], f"{why}: an ACTION was taken{detail}")
        self.assertEqual(self.findings(), [], f"{why}: a FINDING was raised{detail}")
        self.assertEqual(self.published(), [], f"{why}: a finding was PUBLISHED{detail}")
        self.assertEqual(self.pings(), [], f"{why}: the captain was PINGED{detail}")

    def assert_only_reported(self, why, must_say, result=None):
        """REPORTED, NEVER REPAIRED — and the report must be the NAMED refusal.

        The other half of the must-not-fire shape: some boards are correctly
        left alone WITH a sentence about them (a silent seat whose Mission is
        finished, say). Asserting the sentence's wording is what makes removing
        the guard visible, because an ablated guard either acts or reports
        something else.
        """
        detail = self._detail(result)
        self.assertEqual(self.actions(), [], f"{why}: an ACTION was taken{detail}")
        self.assertEqual(self.pings(), [], f"{why}: the captain was PINGED{detail}")
        said = " | ".join(text for _subject, text in self.findings())
        self.assertIn(must_say, said, f"{why}: the named refusal is not what was "
                                      f"reported{detail}")

    # =======================================================================
    # CONDITION 1 — AN ORPHANED WORKER
    # =======================================================================
    def test_orphaned_worker_is_reaped_on_a_tick_not_on_a_readers_exit(self):
        """S462's reaper fires when a READER exits. S465 fires it every tick."""
        worker = self.spawn_sleeper()
        gone = self.spawn_sleeper()
        gone_pid = gone.pid
        os.killpg(gone_pid, signal.SIGKILL)
        gone.wait(timeout=10)
        self.assertEqual(self.ps(gone_pid), "", "the reader must really be gone")
        self.register_worker("m-main", worker.pid, gone_pid)
        self.age_mission("m-main", 120)

        self.reconcile()
        self.assertIn(("reap-orphaned-worker", None), self.actions())
        self.assertTrue(self.wait_dead(worker),
                        "the orphaned worker group was not reaped")
        self.assertTrue(self.results("reap-orphaned-worker"))

    def test_a_worker_whose_reader_is_alive_is_never_reaped(self):
        """THE VETO THAT MATTERS, carried straight through from S462."""
        worker = self.spawn_sleeper()
        reader = self.spawn_sleeper()
        self.register_worker("m-main", worker.pid, reader.pid)
        self.age_mission("m-main", 120)

        self.reconcile()
        self.assertNotIn("reap-orphaned-worker", [a for a, _ in self.actions()])
        self.assertTrue(self.alive(worker), "a worker with a LIVE reader was killed")
        self.assertTrue(self.alive(reader))

    def test_census_shaped_process_with_no_record_is_never_a_candidate(self):
        """⛔ THE MEASURED CONTROL — s465-orphan-census.txt, pid 85740.

        A long-lived process reparented to init whose mission directory still
        exists. Age, parentage and a present directory were ALL disqualified as
        liveness tests, and the proof is that nothing here reaps it: no record
        names it, so it is not the reconciler's business at all.
        """
        stranger = self.spawn_sleeper()
        self.mission("m-census", stage="implement", parentMission="m-main")
        self.age_mission("m-census", 86400 * 7)       # older than the census's oldest
        self.age_mission("m-main", 86400 * 7)
        self.assertTrue((self.root / "missions/m-census").is_dir())

        self.reconcile()
        self.assertTrue(self.alive(stranger),
                        "a process nothing RECORDED was signalled")
        self.assertNotIn("reap-orphaned-worker", [a for a, _ in self.actions()])

    def test_no_rule_in_the_reconciler_reads_age_parentage_or_a_name(self):
        """Grep the shipped file. The census retired all three."""
        source = (self.product / "skills/lcars-eeh/ech-reconciler.py").read_text()
        body = source.split('"""', 2)[-1]        # everything after the docstring
        for forbidden in ("pgrep", "pkill", "killall", "ppid", "etime",
                          "-axo", "killpg", "SIGKILL", "SIGTERM"):
            self.assertNotIn(forbidden, body,
                             f"{forbidden!r} appears in the reconciler's own code")

    # =======================================================================
    # CONDITION 2 — A SEAT SILENT PAST THE LIMIT
    # =======================================================================
    def test_seat_silent_past_its_own_recorded_limit_is_restarted_once(self):
        self.seat(last_beat=time.time() - 600, beat_limit=60)
        self.age_mission("m-main", 600)

        self.reconcile()
        self.assertIn(("restart-seat", "d1"), self.actions())
        receipt = json.loads(
            (self.root / "delegates/d1/supervisor-process.json").read_text())
        self.assertEqual(receipt["model"], "pinned-model")
        calls = self.wait_for_engine()
        self.assertEqual([c["seat"] for c in calls], ["d1"])
        self.assertEqual(calls[0]["model"], "pinned-model")

        # THE LADDER: one durable attempt per cause per target. A second tick
        # re-derives the same difference and REFUSES to hire again.
        before = len(self.actions())
        self.reconcile()
        self.assertEqual(len(self.actions()), before,
                         "the reconciler hired twice for one cause")

    def test_a_seat_with_a_live_recorded_owner_is_not_re_hired(self):
        """_live_seat_veto — the duplicate-hire guard."""
        directory = self.seat(last_beat=time.time() - 600, beat_limit=60)
        owner = self.spawn_sleeper()
        self.record_owner(directory, owner.pid)
        self.age_mission("m-main", 600)

        self.reconcile()
        self.assertNotIn("restart-seat", [a for a, _ in self.actions()])
        self.assertFalse(self.engine_calls.exists(),
                         "a duplicate seat was hired over a live recorded owner")

    def test_a_silent_seat_on_a_driverless_mission_is_put_back_to_work(self):
        """⛔ THE SANCTIONED REPAIR, and the first design was WRONG.

        The first attempt ran `ech.sh drive` for a driverless Mission and the
        product refused it BY NAME: "THE FIRST HOLOGRAM NEVER BUILDS: C01 has no
        open driving sub-ECH." `work-order.py pickup()` grants a build only to an
        OPEN driving seat that owns the chunk, so the main ECH — the only actor
        allowed to reconcile — can never be the driver. Putting the SEAT back to
        work is the repair, and that refusal is recorded here so the next reader
        does not try the verb again.
        """
        self.seat(last_beat=time.time() - 3600, beat_limit=60)
        self.age_mission("m-main", 3600)
        self.assertIsNone(self.driver_of("m-main"))
        result = self.reconcile()
        self.assertIn(("restart-seat", "d1"), self.actions(),
                      result.stdout + result.stderr)
        calls = self.wait_for_engine()
        self.assertEqual([c["seat"] for c in calls], ["d1"])
        self.assertEqual(calls[0]["model"], "pinned-model")

    def test_a_seat_with_no_timestamp_at_all_is_not_called_silent(self):
        """An absence of evidence is not a verdict you may act on.

        A seat with neither a beat nor a mint cannot be timed, so it is NOT
        called silent and nothing is hired for it — the opposite of treating an
        unreadable record as the worst case.
        """
        self.seat()
        self.job["delegates"]["d1"].pop("createdAt", None)
        self.save_job()
        self.age_mission("m-main", 3600)
        result = self.reconcile()
        self.assert_left_alone("a seat that cannot be timed was called silent", result)

    # =======================================================================
    # CONDITION 3 — A MISSION WITH NO DRIVER AND NO GATE
    # =======================================================================
    def test_a_beating_seat_on_a_driverless_mission_is_work_in_progress(self):
        """⛔ A MEASURED DELETION, not a feature.

        This rung first carried a second cause — "an open seat on a Mission with
        no driver" — and its test was 50% flaky, reporting ZERO actions. The
        reason: `advance_at()` counts a seat's `lastBeatAt` as the Mission
        advancing, BECAUSE IT IS. A Mission whose seat is beating is never idle,
        so the cause could essentially never fire, and the cure was to delete it
        rather than reach for a fourth patch. What is asserted here is the
        behaviour that remains and is right: a beating seat on a driverless
        Mission is work in progress and NOTHING touches it.
        """
        self.seat(last_beat=time.time(), beat_limit=1800)
        self.age_mission("m-main", 3600)        # the FILES are old; the beat is not
        self.assertIsNone(self.driver_of("m-main"))
        result = self.reconcile()
        self.assert_left_alone("a beating seat is work in progress", result)
        self.assertIn("ZERO actions", result.stdout)

    def test_driverless_mission_with_no_seat_at_all_is_escalated_not_forced(self):
        """Condition 3's other half: repaired, reclassified OR ESCALATED.

        ⛔ AND IT ESCALATES THROUGH THE OBSERVER'S ONE VOICE, NOT A SECOND PING.
        Raising its own escalation turned two identifiers in
        tests/ech-supervisor.test.sh red at 2 != 1 — the reconciler's "idle and
        unstaffed" and the observer's "no progress" are the same fault on the
        same threshold. The finding is published where the observer's existing
        escalation reads it, so the captain gets ONE message that now names the
        Mission instead of a generic stall.
        """
        self.age_mission("m-main", 3600)
        self.reconcile()
        self.assertEqual(self.actions(), [], "the ladder forced a verb it may not force")
        rows = [r for r in self.decisions() if r.get("what") == "ech-reconcile-finding"]
        self.assertTrue(rows, json.dumps(self.decisions(), indent=2))
        self.assertIn("THE FIRST HOLOGRAM NEVER BUILDS", rows[-1]["why"])
        self.assertIn("m-main", rows[-1]["why"])
        self.assertFalse(self.notifications.exists(),
                         "the reconciler raised a SECOND ping for one stalled run")

    def test_the_finding_reaches_the_captain_in_the_observers_own_sentence(self):
        """F18's inverse: not a log nobody opens — the message he does open."""
        self.age_mission("m-main", 3600)
        self.reconcile()
        published = json.loads((self.root / "ech-reconcile-findings.json").read_text())
        self.assertTrue(published["findings"])
        said = self.findings_text()
        self.assertIn("Reconciler findings:", said)
        self.assertIn("m-main", said)
        self.assertLessEqual(len(said), 400)

    def test_the_findings_reach_the_captain_while_the_top_ech_still_beats(self):
        """⛔ F-T5 — F18 REPRODUCED INSIDE THE FIX FOR F18, driven END TO END.

        `ech-reconcile-findings.json` had ONE consumer: `recover()`'s fallback
        sentence, reached only from `observe()`, which RETURNS EARLY unless the
        top ECH is quiet or the board digest has been unchanged past the
        progress limit. So in E1's own scenario — the top ECH still reporting
        progress while the machine was quieter than it believed — the "Captain
        required" findings were written to a file nothing opened, and every rig
        run that published findings sent ZERO notifications.

        THE BOARD IS DELIBERATELY KEPT MOVING. A second Mission advances while
        m-main stays stale, which is what makes `observe()` structurally unable
        to speak — the top ECH is beating (not quiet) and the board digest keeps
        changing (not looping), so it returns early every single iteration. A
        board that merely sits still is the OTHER case, the one the observer
        does own, and asserting delivery on that would prove nothing except that
        the two halves race. The old suite's test for this called
        `findings_text()` directly and asserted the sentence was COMPOSED; this
        asserts it was DELIVERED, on the board that needs it.
        """
        self.age_mission("m-main", 7200)
        supervisor = self.supervise(quiet="900", progress="600", interval="0.1")
        self.addCleanup(self.stop_supervisor, supervisor)
        self.wait_for_reconcile()
        self.advance_another_mission()
        said = self.wait_for_notification()
        self.assertIn("m-main", said)
        self.assertIn("Captain required", said)
        self.assertIn("still reporting progress", said)
        rows = [json.loads(line) for line
                in self.notifications.read_text().splitlines()]
        self.assertEqual(len(rows), 1, "one unrepairable finding, more than one ping")
        escalations = [r for r in self.decisions() if r.get("what") == "ech-escalation"]
        self.assertEqual(len(escalations), 1, json.dumps(escalations, indent=2))

    def test_an_unchanged_finding_is_not_a_new_ping_every_tick(self):
        """The delivery is bounded BY CAUSE, not by a timer: the same
        unrepairable condition surviving many ticks is still ONE message."""
        self.age_mission("m-main", 7200)
        supervisor = self.supervise(quiet="900", progress="600", interval="0.1")
        self.addCleanup(self.stop_supervisor, supervisor)
        self.wait_for_reconcile()
        self.advance_another_mission()
        self.wait_for_notification()
        self.advance_another_mission("verify")
        time.sleep(2.5)
        self.assertEqual(len(self.notifications.read_text().splitlines()), 1,
                         self.notifications.read_text())

    def advance_another_mission(self, stage="implement"):
        """Move a DIFFERENT Mission, so the board digest changes.

        E1's shape: the run really is progressing — just not where it matters.
        `observe()` therefore has no stall to report, and the reconciler's
        findings are the only account of the Mission that is stuck.
        """
        self.mission("m-moving", stage=stage, parentMission="m-main")
        driver = self.spawn_sleeper()
        (self.root / "missions/m-moving/drive.pid").write_text(f"{driver.pid}\n")
        return driver

    def supervise(self, quiet="900", progress="600", interval="0.1"):
        """The DAEMON, which is the only thing that arms the reconciler."""
        log = (self.repo / "supervisor.log").open("w+")
        self.addCleanup(log.close)
        process = subprocess.Popen(
            ["bash", str(self.product / "skills/lcars-eeh/ech.sh"), "supervise",
             "--interval", interval, "--quiet-seconds", quiet,
             "--progress-seconds", progress],
            cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT)
        return process

    def stop_supervisor(self, process):
        # BY PID, and only the pid this suite itself started.
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)

    def wait_for_reconcile(self, limit=30.0):
        """Block until the daemon has actually reconciled and published."""
        journal = self.root / "ech-supervisor.json"
        deadline = time.time() + limit
        while time.time() < deadline:
            try:
                if "reconciledAt" in json.loads(journal.read_text()) and self.published():
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.05)
        self.fail("the daemon never reconciled: "
                  + (self.repo / "supervisor.log").read_text())

    def wait_for_notification(self, limit=30.0):
        deadline = time.time() + limit
        while time.time() < deadline:
            if self.notifications.exists() and self.notifications.read_text().strip():
                return " ".join(json.loads(
                    self.notifications.read_text().splitlines()[0]))
            time.sleep(0.05)
        self.fail("the published findings never reached the captain: "
                  + (self.repo / "supervisor.log").read_text())

    def test_a_truncated_findings_sentence_says_what_it_dropped(self):
        """⛔ F-T3 — TRUNCATION IS ALLOWED, SILENCE ABOUT IT IS NOT.

        Measured on a five-finding board, the captain's one sentence named
        m-alive and half of m-gone and SILENTLY DROPPED m-main, m-unreg and
        m-zombie — three Missions it had just said he was required for, deleted
        by a string slice. The budget is unchanged; what changed is that the
        sentence now counts and NAMES what it left out.
        """
        stranded = [f"m-s{index}" for index in range(1, 6)]
        for mid in stranded:
            self.mission(mid, stage="implement", parentMission="m-main")
            self.age_mission(mid, 3600)
        self.age_mission("m-main", 3600)
        self.reconcile()
        published = json.loads((self.root / "ech-reconcile-findings.json").read_text())
        self.assertEqual(len(published["findings"]), 6, published["findings"])
        self.assertEqual(sorted(published["subjects"]), sorted(stranded + ["m-main"]))
        said = self.findings_text()
        self.assertLessEqual(len(said), 400)
        self.assertIn("NOT SHOWN", said)
        for mid in stranded:
            self.assertIn(mid, said,
                          f"{mid} was dropped from the captain's sentence SILENTLY: " + said)

    def test_a_refused_repair_still_publishes_this_ticks_findings(self):
        """NOT AN EARLY RETURN. A refusal used to return before `findings()`,
        leaving the view holding the PREVIOUS tick's answer — a stale finding
        outliving its cause, the decaying state this design refuses to keep."""
        directory = self.seat(last_beat=time.time() - 3600, beat_limit=60)
        self.env.pop("LCARS_COPILOT_BIN", None)          # the engine is gone
        self.job["delegates"]["d1"]["engine"] = "copilot"
        self.save_job()
        self.age_mission("m-main", 3600)
        result = self.reconcile(env=dict(self.env, LCARS_COPILOT_BIN="s465-no-such-cli"))
        refused = [r for r in self.decisions()
                   if r.get("what") == "ech-recovery-result"
                   and "refused" in str(r.get("observed", {}))]
        self.assertTrue(refused, result.stdout + result.stderr)
        self.assertTrue((self.root / "ech-reconcile-findings.json").is_file(),
                        "a refused repair skipped publishing this tick's findings")

    def test_a_tick_with_nothing_to_say_erases_the_published_findings(self):
        """OVERWRITTEN, NEVER APPENDED — a stale finding cannot outlive its cause."""
        self.age_mission("m-main", 3600)
        self.reconcile()
        self.assertTrue(json.loads(
            (self.root / "ech-reconcile-findings.json").read_text())["findings"])
        self.seat(last_beat=time.time(), beat_limit=1800)   # the Mission is now staffed
        self.reconcile()
        self.assertEqual(json.loads(
            (self.root / "ech-reconcile-findings.json").read_text())["findings"], [])
        self.assertEqual(self.findings_text(), "")

    def findings_text(self):
        code = ("import runpy;"
                f"r=runpy.run_path({str(self.product / 'skills/lcars-eeh/ech-reconciler.py')!r});"
                f"print(r['findings_text']({str(self.root)!r}))")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                             text=True, timeout=60, env=self.env)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return out.stdout.strip()

    def driver_of(self, mid):
        code = ("import runpy,pathlib;"
                f"h=runpy.run_path({str(self.product / 'skills/lcars-run/mission-health.py')!r});"
                f"print(h['driver_pid'](pathlib.Path({str(self.root / 'missions' / mid)!r})))")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                             text=True, timeout=30)
        value = (out.stdout or "").strip()
        return None if value == "None" else int(value)

    def test_a_mission_that_already_has_a_driver_is_left_alone(self):
        """_driver_present_veto — and this is the must-NOT-fire guard."""
        driver = self.spawn_sleeper()
        (self.root / "missions/m-main/drive.pid").write_text(f"{driver.pid}\n")
        self.age_mission("m-main", 600)

        result = self.reconcile()
        self.assert_left_alone("work with hands already on it was touched", result)

    def test_a_gated_mission_is_never_driven(self):
        self.write_state("m-main", {"id": "m-main", "title": "Mission m-main",
                                    "stage": "implement", "awaitingHuman": True,
                                    "pendingQuestion": "Which way?"})
        self.age_mission("m-main", 600)
        result = self.reconcile()
        self.assert_left_alone("a Mission behind a gate was not left to its gate", result)

    def test_a_paused_mission_is_never_driven(self):
        self.write_state("m-main", {"id": "m-main", "title": "Mission m-main",
                                    "stage": "implement", "awaitingHuman": False,
                                    "paused": True})
        self.age_mission("m-main", 600)
        result = self.reconcile()
        self.assert_left_alone("a deliberate stop was treated as a stall", result)

    def test_a_mission_inside_the_idle_limit_is_left_alone(self):
        """_idle_veto — recorded advance, re-derived, against a declared bound."""
        self.age_mission("m-main", 0)
        result = self.reconcile(idle="900")
        self.assert_left_alone("a Mission inside the idle limit was acted on", result)

    # =======================================================================
    # CONDITION 4 — A PARENT WAITING ON CHILDREN (F81)
    # =======================================================================
    def plant_waiting_parent(self, child_stage="plan"):
        self.write_state("m-main", {
            "id": "m-main", "title": "Mission m-main", "stage": "verify",
            "awaitingHuman": True,
            "pendingQuestion": "Re-evaluate the logged bugs before accepting m-main."})
        (self.root / "missions/m-main/pending.json").write_text(json.dumps({
            "stage": "verify", "kind": "reverify-blocked",
            "questions": ["Re-evaluate the logged bugs before accepting m-main."],
        }, indent=2) + "\n")
        self.mission("m-bug1", stage=child_stage, parentMission="m-main", type="bug")
        self.age_mission("m-main", 600)
        self.age_mission("m-bug1", 600)

    def test_parent_waiting_on_passengers_becomes_a_waiting_state_not_a_question(self):
        """⛔ F81. A wait was indistinguishable from a question; three answers,
        three re-raises, and nothing a human could say advanced it."""
        self.plant_waiting_parent()
        self.reconcile()
        self.assertIn(("reclassify-waiting", "m-main"), self.actions())
        state = self.state("m-main")
        self.assertNotIn("awaitingHuman", state)
        self.assertNotIn("pendingQuestion", state)
        self.assertEqual(state["waitingOn"], ["m-bug1"])
        self.assertIsInstance(state["waitingSince"], int)
        # ⛔ F-T2 — THE QUESTION FILE GOES WITH THE QUESTION, AND BOTH HALVES OF
        # F81 AGREE ON THAT. This used to write a `pending.json` with
        # `kind: "waiting"` while the producer half wrote none; worse,
        # `stalled-alarms.py` keys "gated" on `awaitingHuman OR
        # pending.json.exists()`, so a leftover SUPPRESSES the "no workers alive
        # and no gate set" alarm this row exists to fire.
        self.assertFalse((self.root / "missions/m-main/pending.json").exists(),
                         "the stale question file survived the reclassification")

    def test_the_board_shows_a_wait_as_a_wait_and_names_its_passengers(self):
        self.plant_waiting_parent()
        self.reconcile()
        gate = self.board()["m-main"]["gate"]
        self.assertTrue(gate.startswith("waiting:"), gate)
        self.assertIn("m-bug1", gate)
        self.assertNotIn("awaiting-human", gate)

    def test_a_passenger_with_its_own_question_keeps_the_parents_gate_up(self):
        """The narrowness is the point: THAT gate is answerable, through the child."""
        self.plant_waiting_parent()
        self.write_state("m-bug1", {"id": "m-bug1", "title": "Mission m-bug1",
                                    "stage": "plan", "parentMission": "m-main",
                                    "type": "bug", "awaitingHuman": True,
                                    "pendingQuestion": "Which schema?"})
        self.age_mission("m-bug1", 600)
        self.reconcile()
        self.assertNotIn("reclassify-waiting", [a for a, _ in self.actions()])
        self.assertIs(self.state("m-main")["awaitingHuman"], True)

    # === S465 FIX ROUND 1, FINDING 1c — A STOPPED PASSENGER IS NOT A WAIT ====
    def assert_parent_still_asks(self, why):
        """The parent's gate stayed a QUESTION a human can reach and answer."""
        self.assertNotIn("reclassify-waiting", [a for a, _ in self.actions()], why)
        self.assertIs(self.state("m-main").get("awaitingHuman"), True, why)
        self.assertTrue((self.root / "missions/m-main/pending.json").is_file(), why)
        self.assertTrue(self.board()["m-main"]["gate"].startswith("awaiting-human:"), why)

    def test_a_paused_passenger_keeps_the_parents_gate_up(self):
        """⛔ MEASURED DEADLOCK. A paused child left the parent showing
        `waiting: m-bug1 have not reached Verify`, the child showing `paused`,
        and the run publishing ZERO findings and ZERO notifications: the child
        spared by `_gate_veto` as a deliberate stop, the parent by its own new
        wait, and nothing anywhere asking. `lcars pause` and lcars-xo both write
        this state on a child. Nothing advances it but a human, so the parent's
        gate is answerable and must stay up."""
        self.plant_waiting_parent()
        self.write_state("m-bug1", {"id": "m-bug1", "title": "Mission m-bug1",
                                    "stage": "plan", "parentMission": "m-main",
                                    "type": "bug", "awaitingHuman": False,
                                    "paused": True})
        self.age_mission("m-bug1", 600)
        self.reconcile()
        self.assert_parent_still_asks("a PAUSED passenger was treated as a pure wait")

    def test_an_xo_stopped_passenger_keeps_the_parents_gate_up(self):
        """The other spelling of the same deliberate stop (lcars-xo's marker)."""
        self.plant_waiting_parent()
        (self.root / "missions/m-bug1/xo-stop").write_text("stopped by the XO\n")
        self.age_mission("m-bug1", 600)
        self.reconcile()
        self.assert_parent_still_asks("an XO-STOPPED passenger was treated as a wait")

    def test_a_failed_passenger_keeps_the_parents_gate_up(self):
        """`drive_mark_stage_failed()` records failedStage/failedAt/failedReason
        and DELIBERATELY sets no `awaitingHuman` ("a Mission is at implement,
        FAILED, never at failed"). A failed passenger does not resume itself."""
        self.plant_waiting_parent()
        self.write_state("m-bug1", {"id": "m-bug1", "title": "Mission m-bug1",
                                    "stage": "implement", "parentMission": "m-main",
                                    "type": "bug", "awaitingHuman": False,
                                    "failedStage": "implement",
                                    "failedReason": "the tip tests failed"})
        self.age_mission("m-bug1", 600)
        self.reconcile()
        self.assert_parent_still_asks("a FAILED passenger was treated as a pure wait")

    def test_the_producer_also_refuses_to_call_a_stopped_passenger_a_wait(self):
        """THE PRODUCER HALF OF 1c, driving the shipped shell function itself.

        ⚠ AND IT USES THE SHIPPED `json_raw`, not a friendlier stand-in. The
        first version of this harness defined `json_raw` as
        `lcars_state_get_raw`, which reads quoted strings; the shipped one is a
        sed for UNQUOTED scalars and returns empty for every string field. A
        `failedStage` guard written with `json_raw` would have passed here and
        done nothing in production.
        """
        for fields, label in (
                ({"paused": True}, "paused"),
                ({"failedStage": "implement",
                  "failedReason": "the tip tests failed"}, "failed")):
            with self.subTest(stopped=label):
                self.plant_waiting_parent()
                self.write_state("m-bug1", dict(
                    {"id": "m-bug1", "title": "Mission m-bug1", "stage": "plan",
                     "parentMission": "m-main", "type": "bug",
                     "awaitingHuman": False}, **fields))
                result = self.drive_wait_decision()
                self.assertIn("ANSWERABLE", result.stdout,
                              f"a {label} passenger was called a pure wait: "
                              + result.stdout + result.stderr)
                self.assertIs(self.state("m-main")["awaitingHuman"], True)

    def test_the_producer_removes_the_stale_question_file_on_an_already_gated_parent(self):
        """⛔ F-T2, AND THE REAL F81 LOOP IS THE SECOND ITERATION.

        The parent has already been gated once, so `pending.json` is on disk with
        `kind: reverify-blocked` and the question text intact. `record_parent_wait`
        unset the two state fields and left the file, and
        `stalled-alarms.py:143,167` treat `awaitingHuman OR
        pending.json.exists()` as GATED — so the residue suppressed the "no
        workers alive and no gate set" alarm this row exists to fire.
        """
        self.plant_waiting_parent()          # plants pending.json: reverify-blocked
        pending = self.root / "missions/m-main/pending.json"
        self.assertIn("reverify-blocked", pending.read_text())
        result = self.drive_wait_decision()
        self.assertIn("WAIT", result.stdout, result.stdout + result.stderr)
        self.assertFalse(pending.exists(),
                         "the stale question file survived the recorded wait, so the "
                         "stalled alarm is still suppressed")
        state = self.state("m-main")
        self.assertEqual(state["waitingOn"], ["m-bug1"])
        self.assertNotIn("awaitingHuman", state)
        self.assertNotIn("pendingQuestion", state)

    def drive_wait_decision(self, child="m-bug1", stage="plan"):
        """Run the SHIPPED parent_wait_is_answerable/record_parent_wait verbatim."""
        state_path = self.root / "missions/m-main/state.json"
        script = f"""set -eu
PARENT_STATE={str(state_path)!r}
PARENT_DIR={str(self.root / 'missions/m-main')!r}
PARENT_ID=m-main
PARENT_TITLE='Mission m-main'
PARENT_ISSUE=
GH_BIN=s465-no-gh
MISSIONS_DIR={str(self.root / 'missions')!r}
. {str(self.product / 'skills/lcars-init/lcars-state.sh')!r}
. {str(self.product / 'skills/lcars-init/lcars-common.sh')!r}
{self.extract_line('json_raw')}
{self.extract('parent_wait_is_answerable')}
{self.extract('record_parent_wait')}
UNDRIVEN="$(printf '%s\\t%s\\n' {child!r} {stage!r})"
if parent_wait_is_answerable "$UNDRIVEN"; then echo ANSWERABLE; else
  echo WAIT; record_parent_wait "$UNDRIVEN"; fi
"""
        result = subprocess.run(["bash", "-c", script], capture_output=True,
                                text=True, timeout=60, cwd=self.repo)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_a_finished_wait_is_cleared_so_the_board_stops_showing_a_stall(self):
        self.plant_waiting_parent()
        self.reconcile()
        self.assertEqual(self.state("m-main")["waitingOn"], ["m-bug1"])
        self.write_state("m-bug1", {"id": "m-bug1", "title": "Mission m-bug1",
                                    "stage": "verify", "parentMission": "m-main",
                                    "type": "bug", "awaitingHuman": False})
        self.age_mission("m-bug1", 600)
        self.reconcile()
        self.assertIn(("clear-finished-wait", "m-main"), self.actions())
        self.assertNotIn("waitingOn", self.state("m-main"))

    def test_the_producer_records_a_wait_instead_of_re_raising_the_question(self):
        """THE PRODUCER HALF OF F81 — resolve-logs.sh, not the reconciler.

        `reraise_incomplete_gate` is the function that re-raised the identical
        gate after every answer. It now records the wait, and this drives the
        real shell function rather than asserting about its source.
        """
        self.plant_waiting_parent()
        result = self.drive_wait_decision()
        self.assertIn("WAIT", result.stdout)
        state = self.state("m-main")
        self.assertEqual(state["waitingOn"], ["m-bug1"])
        self.assertNotIn("awaitingHuman", state)
        self.assertNotIn("pendingQuestion", state)

    def extract(self, name):
        """Lift ONE shell function out of the shipped resolve-logs.sh verbatim."""
        source = (self.product / "skills/lcars-resolve-logs/resolve-logs.sh").read_text()
        match = re.search(rf"^{name}\(\) \{{.*?^\}}$", source, re.M | re.S)
        self.assertIsNotNone(match, f"{name}() is not in the shipped resolve-logs.sh")
        return match.group(0)

    def extract_line(self, name):
        """Lift a ONE-LINE shell function (json_raw) out of resolve-logs.sh."""
        source = (self.product / "skills/lcars-resolve-logs/resolve-logs.sh").read_text()
        match = re.search(rf"^{name}\(\) \{{.*\}}$", source, re.M)
        self.assertIsNotNone(match, f"{name}() is not in the shipped resolve-logs.sh")
        return match.group(0)

    def board(self):
        code = ("import json,runpy,sys;"
                f"w=runpy.run_path({str(self.product / 'skills/lcars-eeh/watch-progress.py')!r});"
                f"print(json.dumps(w['snapshot'](__import__('pathlib').Path({str(self.root)!r}))))")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True,
                             text=True, timeout=60, cwd=self.repo, env=self.env)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return json.loads(out.stdout)

    # =======================================================================
    # THE CONTROL THAT MATTERS — A HEALTHY RUN PRODUCES ZERO ACTIONS
    # =======================================================================
    def healthy_run(self, receipt=False, aged=600):
        """Every condition's OPPOSITE, all at once, on one board.

        The FILES are deliberately aged while the seat's beat is fresh, because
        `advance_at()` takes the MAX over the Mission's own advance signals and a
        beat is one of them — a board that is only "healthy" because nothing has
        had time to go stale proves nothing.
        """
        driver = self.spawn_sleeper()
        (self.root / "missions/m-main/drive.pid").write_text(f"{driver.pid}\n")
        reader = self.spawn_sleeper()
        worker = self.spawn_sleeper()
        self.register_worker("m-main", worker.pid, reader.pid)
        directory = self.seat(last_beat=time.time(), beat_limit=1800)
        live = {"driver": driver, "worker": worker, "reader": reader}
        if receipt:
            owner = self.spawn_sleeper()
            self.record_owner(directory, owner.pid)
            live["owner"] = owner
        self.mission("m-child", stage="verify", parentMission="m-main", type="bug")
        self.age_mission("m-main", aged)
        self.age_mission("m-child", aged)
        return live

    def driver_is_the_only_guard(self):
        """A board where `_driver_present_veto` is the LAST GUARD STANDING.

        Deliberately constructed: the seat is silent (so it IS a candidate), the
        Mission's files are old and no beat refreshes them (so `_idle_veto`
        passes), there is no recorded seat owner (so `_live_seat_veto` passes),
        and nothing is gated. The live driver is then the only reason to leave it
        alone — which is what makes ablating that one guard a real measurement
        rather than a gesture.
        """
        driver = self.spawn_sleeper()
        (self.root / "missions/m-main/drive.pid").write_text(f"{driver.pid}\n")
        self.seat(last_beat=time.time() - 3600, beat_limit=60)
        self.age_mission("m-main", 3600)
        return driver

    def test_a_fully_healthy_run_produces_zero_actions(self):
        """⛔ THE MUST-NOT-FIRE CONTROL. Proven able to fail below."""
        live = self.healthy_run()
        result = self.reconcile()
        self.assert_left_alone("a fully healthy run was interfered with", result)
        self.assertIn("ZERO actions", result.stdout)
        for name, child in live.items():
            self.assertTrue(self.alive(child), f"the {name} was signalled")

    def test_work_with_hands_already_on_it_is_left_alone(self):
        """The must-not-fire guard, on the board where it is the ONLY guard."""
        driver = self.driver_is_the_only_guard()
        result = self.reconcile()
        self.assert_only_reported("a second pair of hands was hired for moving work",
                                  "already has a live driver", result)
        self.assertTrue(self.alive(driver), "the live driver was signalled")
        self.assertFalse(self.engine_calls.exists(),
                         "a second pair of hands was hired for moving work")

    def test_a_healthy_run_is_still_zero_actions_after_many_ticks(self):
        """STATELESS BETWEEN TICKS: re-deriving does not accumulate a verdict."""
        self.healthy_run()
        for _ in range(3):
            result = self.reconcile()
        self.assert_left_alone("re-deriving accumulated a verdict", result)

    def test_the_kill_switch_turns_every_decision_into_a_dry_run(self):
        worker = self.spawn_sleeper()
        gone = self.spawn_sleeper()
        gone_pid = gone.pid
        os.killpg(gone_pid, signal.SIGKILL)
        gone.wait(timeout=10)
        self.register_worker("m-main", worker.pid, gone_pid)
        self.age_mission("m-main", 600)
        result = self.reconcile(env=dict(self.env, LCARS_RECONCILER_DISABLE="1"))
        self.assertIn("DRY RUN", result.stdout)
        self.assertTrue(self.alive(worker), "the kill switch did not stop the reap")

    def test_protected_repo_refuses_the_whole_tick_before_deriving_anything(self):
        """⛔ THE HARD FILTER. Not a heuristic, and it refuses FIRST."""
        worker = self.spawn_sleeper()
        gone = self.spawn_sleeper()
        gone_pid = gone.pid
        os.killpg(gone_pid, signal.SIGKILL)
        gone.wait(timeout=10)
        self.register_worker("m-main", worker.pid, gone_pid)
        self.age_mission("m-main", 600)
        result = self.reconcile(
            env=dict(self.env, LCARS_RECONCILER_PROTECTED_REPOS=str(self.repo)))
        self.assertIn("REFUSED", result.stdout)
        self.assertEqual(self.actions(), [])
        self.assertTrue(self.alive(worker),
                        "the protected-repo filter did not stop the reap")

    def test_the_shipped_default_protected_repo_is_the_captains_live_factory(self):
        source = (self.product / "skills/lcars-eeh/ech-reconciler.py").read_text()
        self.assertIn('PROTECTED_REPOS = ("~/Projects/runway",)', source)

    # === S465 FIX ROUND 1, F-T1 — THE DEFAULT, EXERCISED AND NOT GREPPED =====
    def fake_runway(self):
        """Make "~/Projects/runway" RESOLVE ONTO THIS SUITE'S OWN REPO.

        ⛔ THE CAPTAIN'S REAL ~/Projects/runway IS NEVER READ, WRITTEN, WALKED
        OR SIGNALLED. HOME is pointed at a directory this test creates and
        `Projects/runway` inside it is a symlink to the disposable fixture, so
        `Path("~/Projects/runway").expanduser().resolve()` lands on the fixture.
        """
        home = self.repo / "fakehome"
        (home / "Projects").mkdir(parents=True, exist_ok=True)
        link = home / "Projects/runway"
        if not link.exists():
            link.symlink_to(self.repo)
        return home

    def plant_reapable_orphan(self):
        worker = self.spawn_sleeper()
        gone = self.spawn_sleeper()
        gone_pid = gone.pid
        os.killpg(gone_pid, signal.SIGKILL)
        gone.wait(timeout=10)
        self.assertEqual(self.ps(gone_pid), "", "the reader must really be gone")
        self.register_worker("m-main", worker.pid, gone_pid)
        self.age_mission("m-main", 600)
        return worker

    def test_the_shipped_default_refuses_the_tick_with_no_env_var_at_all(self):
        """The default is a BEHAVIOUR, not a string in the source.

        Every other test in this suite SETS LCARS_RECONCILER_PROTECTED_REPOS, so
        before this one the shipped default was never exercised at all — the only
        check of it grepped the file for its own literal.
        """
        home = self.fake_runway()
        worker = self.plant_reapable_orphan()
        env = dict(self.env, HOME=str(home))
        env.pop("LCARS_RECONCILER_PROTECTED_REPOS", None)
        result = self.reconcile(env=env)
        self.assertIn("REFUSED", result.stdout, result.stdout + result.stderr)
        self.assertEqual(self.actions(), [])
        self.assertTrue(self.alive(worker),
                        "the SHIPPED DEFAULT did not stop the reap")

    def test_no_value_of_the_env_var_can_unprotect_the_shipped_default(self):
        """⛔ F-T1, MEASURED BOTH WAYS. `""`, `"   "` and `":"` each produced an
        EMPTY protected list, and setting the variable to any other repository
        replaced the default outright — so adding one protected repo silently
        unprotected the captain's live factory. The variable now ADDS."""
        home = self.fake_runway()
        for value in ("", "   ", os.pathsep, str(self.repo / "somewhere-else"),
                      os.pathsep.join(["", str(self.repo / "elsewhere")])):
            with self.subTest(value=value):
                worker = self.plant_reapable_orphan()
                result = self.reconcile(env=dict(
                    self.env, HOME=str(home),
                    LCARS_RECONCILER_PROTECTED_REPOS=value))
                self.assertIn("REFUSED", result.stdout,
                              f"LCARS_RECONCILER_PROTECTED_REPOS={value!r} unprotected "
                              "the shipped default\n" + result.stdout + result.stderr)
                self.assertTrue(self.alive(worker),
                                f"a worker was reaped in the protected repo with "
                                f"LCARS_RECONCILER_PROTECTED_REPOS={value!r}")

    def test_the_default_control_can_fail_when_the_repo_is_not_protected(self):
        """THE MUST-FIRE SIDE. Without the fake HOME the same board reaps, so the
        REFUSED above is the protected default and not an unrelated refusal."""
        home = self.repo / "fakehome-empty"
        home.mkdir()
        worker = self.plant_reapable_orphan()
        env = dict(self.env, HOME=str(home))
        env.pop("LCARS_RECONCILER_PROTECTED_REPOS", None)
        result = self.reconcile(env=env)
        self.assertNotIn("REFUSED", result.stdout, result.stdout + result.stderr)
        self.assertIn("reap-orphaned-worker", [a for a, _ in self.actions()])
        self.assertTrue(self.wait_dead(worker))

    def test_a_delegate_may_not_reconcile(self):
        result = self.reconcile(expect=2, env=dict(self.env, LCARS_ECH_AS="d1"))
        self.assertIn("delegates report upward", result.stderr)

    def test_the_reconciler_shares_the_s416_ladder_rather_than_growing_a_second(self):
        """One `what`, so one durable-attempt bound governs BOTH lanes."""
        self.plant_waiting_parent()
        self.reconcile()
        rows = [r for r in self.decisions() if r.get("lane") == "reconcile"]
        self.assertTrue(rows)
        acting = [r for r in rows if r.get("action") != "escalate-via-observer"]
        self.assertTrue(acting)
        self.assertEqual({r["what"] for r in acting},
                         {"ech-recovery", "ech-recovery-result"},
                         "the reconcile lane grew an attempt `what` of its own, so the "
                         "one durable-attempt bound no longer governs it")
        # A FINDING IS NOT AN ATTEMPT, and must not be counted as one — otherwise
        # `attempt_limit()` would treat "we could not repair this" as "we already
        # tried", and the one durable attempt would be spent before it was made.
        self.assertEqual({r["what"] for r in rows if r.get("action") == "escalate-via-observer"},
                         {"ech-reconcile-finding"})

    def test_at_most_one_acting_repair_per_tick(self):
        """A tick never fans out; convergence happens ACROSS ticks."""
        worker = self.spawn_sleeper()
        gone = self.spawn_sleeper()
        gone_pid = gone.pid
        os.killpg(gone_pid, signal.SIGKILL)
        gone.wait(timeout=10)
        self.register_worker("m-main", worker.pid, gone_pid)
        self.seat(last_beat=time.time() - 600, beat_limit=60)
        self.age_mission("m-main", 600)
        self.reconcile()
        acting = [a for a, _ in self.actions() if a != "reclassify-waiting"]
        self.assertEqual(len(acting), 1, acting)

    def test_the_supervisor_daemon_arms_the_reconciler_itself(self):
        """⛔ E1: a supervisor that needs an AGENT to re-arm it is not one."""
        supervisor = (self.product / "skills/lcars-eeh/ech-supervisor.py").read_text()
        self.assertIn("reconcile_tick(root, args, journal, children, quiet)", supervisor)
        self.assertIn("ech-reconciler.py", supervisor)

    # =======================================================================
    # ⛔ THE GUARDS THAT HAD NO CONTROL AT ALL
    # =======================================================================
    # An ablation sweep (one guard neutered at a time, whole suite run) found
    # SIXTEEN named guards whose removal reddened NOTHING. The root cause was
    # one blind assertion (see assert_left_alone above); these are the boards
    # that assertion had nobody to be made on. Each one is a shape the product
    # already handles and nothing exercised.
    def silent_seat_board(self, stage="implement", **seat_fields):
        """A seat past its own beat limit on a Mission nothing else is doing."""
        self.seat(last_beat=time.time() - 3600, beat_limit=60, **seat_fields)
        self.write_state("m-main", {"id": "m-main", "title": "Mission m-main",
                                    "stage": stage, "awaitingHuman": False})
        self.age_mission("m-main", 3600)

    def test_a_silent_seat_on_a_finished_mission_is_left_to_be_finished(self):
        """_terminal_veto. Ablated, the ONE durable ladder attempt is spent on
        finished work: the seat is taken as a restart candidate, `recovery_state`
        then refuses it ("Mission not affirmatively ungated") and THE CAPTAIN IS
        PINGED for a Mission that is done."""
        self.silent_seat_board(stage="done")
        result = self.reconcile()
        self.assert_only_reported("a silent seat on FINISHED work was restarted",
                                  "is at done", result)

    def test_a_done_or_closed_seat_is_never_called_silent(self):
        """_seat_silent's own first guard. A seat that has finished or whose
        OPEN marker is gone is not a candidate however long it has been quiet —
        its silence is the expected end of its work, not a stall."""
        self.silent_seat_board(status="done")
        result = self.reconcile()
        self.assertEqual(self.actions(), [],
                         "a FINISHED seat was re-hired" + self._detail(result))
        self.assertEqual(self.pings(), [])

    def test_an_ended_work_order_refuses_the_tick(self):
        """The permission, not a threshold. When the work order has ended the
        reconciler has no authority at all — not even to reap a proven orphan."""
        worker = self.plant_reapable_orphan()
        self.job["workOrder"]["endedAt"] = "2026-12-25T00:00:00Z"
        self.save_job()
        result = self.reconcile()
        self.assertIn("permission expired", result.stdout)
        self.assert_left_alone("an ENDED work order still acted", result)
        self.assertTrue(self.alive(worker), "a worker was reaped without permission")

    def test_a_mission_at_a_non_drivable_stage_is_not_escalated_as_driverless(self):
        """The DRIVABLE filter on rung 3. `align` is not a stage the ladder may
        speak about as "live with no driver": the board's own verbs own it."""
        self.mission("m-align", stage="align", parentMission="m-main")
        self.age_mission("m-align", 3600)
        self.age_mission("m-main", 3600)
        result = self.reconcile()
        self.assertNotIn("m-align", [subject for subject, _why in self.findings()],
                         "a Mission at a NON-DRIVABLE stage was escalated as "
                         "driverless" + self._detail(result))
        self.assertEqual(self.actions(), [])

    def test_a_reclassification_is_one_durable_attempt_per_cause(self):
        """attempt_limit on the RECLASSIFY loop, which had no control of its own.

        The gate is re-planted exactly as it was, so the cause digest is
        identical. The ladder must spend ONE attempt on it and then REPORT the
        bound instead of reclassifying again every tick for ever.
        """
        self.plant_waiting_parent()
        self.reconcile(idle="0.1")
        self.assertIn(("reclassify-waiting", "m-main"), self.actions())
        before = len(self.actions())
        self.plant_waiting_parent()          # the identical gate, back up
        time.sleep(0.4)
        result = self.reconcile(idle="0.1")
        self.assertEqual(len(self.actions()), before,
                         "the one durable attempt was spent twice on one cause"
                         + self._detail(result))
        self.assertIn("Recovery bound reached",
                      " | ".join(why for _subject, why in self.findings()),
                      "the spent bound was not REPORTED either" + self._detail(result))
        self.assertEqual(self.pings(), [])

    def test_a_parent_that_is_not_asking_is_not_reclassified(self):
        """F81's precondition. A parent that raised NO question has nothing to
        turn into a wait, whatever its pending file still says."""
        self.plant_waiting_parent()
        self.write_state("m-main", {"id": "m-main", "title": "Mission m-main",
                                    "stage": "verify", "awaitingHuman": False})
        self.age_mission("m-main", 600)
        result = self.reconcile()
        self.assertEqual([a for a, _ in self.actions()], [],
                         "a parent that is not asking was reclassified"
                         + self._detail(result))

    def test_a_scope_or_cap_escalation_is_never_reclassified_as_a_wait(self):
        """⛔⛔ THE MOST DANGEROUS OF THE SIXTEEN — REVERIFY_KINDS.

        The code says "A `scope`, `cap` or any other escalation is a real
        question and is never touched", and that sentence was entirely unproven:
        ablating the restriction reclassified a parent carrying a genuine
        captain `scope` escalation AND one carrying a `cap` escalation to
        `waiting`, removing `awaitingHuman` — the reconciler SILENCING a question
        only the captain can answer, which is the exact inverse of F81 and far
        worse than the stall it was written to clear.
        """
        for kind in ("scope", "cap", "ceiling", "answer"):
            with self.subTest(kind=kind):
                self.plant_waiting_parent()
                (self.root / "missions/m-main/pending.json").write_text(json.dumps({
                    "stage": "verify", "kind": kind,
                    "escalationType": kind,
                    "questions": [f"A {kind} ruling only the captain can give."],
                }, indent=2) + "\n")
                self.age_mission("m-main", 600)
                result = self.reconcile()
                self.assertNotIn("reclassify-waiting", [a for a, _ in self.actions()],
                                 f"a {kind} escalation was SILENCED into a wait"
                                 + self._detail(result))
                self.assertIs(self.state("m-main")["awaitingHuman"], True)
                self.assertEqual(json.loads(
                    (self.root / "missions/m-main/pending.json").read_text())["kind"],
                    kind)

    def test_a_parent_whose_passenger_reached_verify_keeps_its_gate(self):
        """The verify/UNKNOWN/BROKEN skip inside `waiting_on`. A passenger that
        has reached Verify is not something to wait for — it is the thing the
        parent's reverify gate is ABOUT, and that gate is answerable."""
        self.plant_waiting_parent(child_stage="verify")
        result = self.reconcile()
        self.assertNotIn("reclassify-waiting", [a for a, _ in self.actions()],
                         "a parent whose passenger reached Verify was silenced"
                         + self._detail(result))
        self.assertIs(self.state("m-main")["awaitingHuman"], True)

    def test_a_wait_with_a_passenger_still_moving_is_not_cleared(self):
        """`wait_is_over`'s own guard, the other direction of F81. Clearing a
        wait whose passenger is still at plan would put the parent back on the
        board as ungated, driverless work and start the loop again."""
        self.write_state("m-main", {"id": "m-main", "title": "Mission m-main",
                                    "stage": "verify", "waitingOn": ["m-bug1"],
                                    "waitingSince": int(time.time()) - 600})
        self.mission("m-bug1", stage="plan", parentMission="m-main", type="bug")
        self.age_mission("m-main", 600)
        self.age_mission("m-bug1", 600)
        result = self.reconcile()
        self.assertNotIn("clear-finished-wait", [a for a, _ in self.actions()],
                         "a wait was cleared while its passenger was still moving"
                         + self._detail(result))
        self.assertEqual(self.state("m-main")["waitingOn"], ["m-bug1"])

    def test_only_one_reconciler_may_own_a_root(self):
        """The per-root flock. Two overlapping ticks would each see the other's
        half-applied repair as a difference and act on it again."""
        self.age_mission("m-main", 3600)
        with (self.root / "ech-reconciler.lock").open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = self.reconcile(expect=1)
        self.assertIn("another reconciler already owns this root", result.stderr)
        self.assert_left_alone("a second reconciler ran on an owned root", result)

    # =======================================================================
    # ABLATION — THE CONTROLS ARE PROVEN ABLE TO FAIL
    # (named `zzz_` so they run last and never leave an ablated copy in play)
    # =======================================================================
    def ablate(self, relative, find, replace):
        """Copy the product, make ONE edit, and point this test at the copy."""
        copy = self.repo / "ablated"
        shutil.copytree(self.product / "skills", copy / "skills", symlinks=True)
        target = copy / relative
        text = target.read_text()
        self.assertIn(find, text, f"the ablation anchor is not in {relative}")
        target.write_text(text.replace(find, replace, 1))
        self.use_product(copy)
        return copy

    def test_zzz_ablating_the_driver_veto_turns_the_must_not_fire_control_red(self):
        """⛔ THE CONTROL IS PROVEN ABLE TO FAIL.

        `_driver_present_veto` is the guard that spares work with hands already
        on it. On the real product this board produces ZERO actions; with the
        veto neutered the SAME board hires a second pair of hands — which is the
        failure on the record, a supervisor relaunching work every two minutes
        for a Mission that was already moving. Green first, then red, in one
        test, so neither half can be a coincidence.
        """
        self.driver_is_the_only_guard()
        intact = self.reconcile()
        self.assertEqual(self.actions(), [], intact.stdout + intact.stderr)

        self.ablate("skills/lcars-eeh/ech-reconciler.py",
                    '    if row["driverPid"] is not None:\n',
                    '    if False:\n')
        ablated = self.reconcile(expect=None)
        self.assertNotEqual(
            self.actions(), [],
            "ABLATION DID NOT BITE — the must-not-fire control cannot fail, so it "
            "proves nothing.\n" + ablated.stdout + ablated.stderr)
        self.assertIn("restart-seat", [a for a, _ in self.actions()])

    def test_zzz_ablating_the_live_reader_veto_turns_the_reap_control_red(self):
        """The reap's own must-not-fire guard, ablated in worker-reaper.py."""
        self.ablate("skills/lcars-run/worker-reaper.py",
                    'return "leave", (f"THE READER IS ALIVE',
                    'return "reap", (f"ABLATED: THE READER IS ALIVE')
        worker = self.spawn_sleeper()
        reader = self.spawn_sleeper()
        self.register_worker("m-main", worker.pid, reader.pid)
        self.age_mission("m-main", 600)
        self.reconcile(expect=None)
        self.assertIn("reap-orphaned-worker", [a for a, _ in self.actions()],
                      "ABLATION DID NOT BITE — the live-reader veto cannot fail")

    def test_zzz_ablating_the_f81_narrowness_turns_the_answerable_control_red(self):
        """Remove the "a child with its own question is answerable" clause and
        the reconciler silences a gate a human really can clear."""
        self.ablate("skills/lcars-eeh/ech-reconciler.py",
                    '        if child["state"].get("awaitingHuman") is True:\n'
                    '            return None       # a real question lives below; '
                    'the gate is answerable\n',
                    '        if False:\n            return None\n')
        self.plant_waiting_parent()
        self.write_state("m-bug1", {"id": "m-bug1", "title": "Mission m-bug1",
                                    "stage": "plan", "parentMission": "m-main",
                                    "type": "bug", "awaitingHuman": True,
                                    "pendingQuestion": "Which schema?"})
        self.age_mission("m-bug1", 600)
        self.reconcile(expect=None)
        self.assertIn("reclassify-waiting", [a for a, _ in self.actions()],
                      "ABLATION DID NOT BITE — F81's narrowness cannot fail")

    def test_zzz_ablating_the_reverify_kinds_restriction_turns_its_control_red(self):
        """⛔ THE MOST DANGEROUS GUARD, PROVEN ABLE TO FAIL.

        Remove the reverify-kinds restriction and the reconciler reclassifies a
        genuine captain `scope` escalation to `waiting` and strips
        `awaitingHuman` — it silences the one question only he can answer.
        """
        self.ablate("skills/lcars-eeh/ech-reconciler.py",
                    '    if str((row["pending"] or {}).get("kind") or "") '
                    'not in REVERIFY_KINDS:\n        return None\n',
                    '    if False:\n        return None\n')
        self.plant_waiting_parent()
        (self.root / "missions/m-main/pending.json").write_text(json.dumps({
            "stage": "verify", "kind": "scope", "escalationType": "scope",
            "questions": ["May I widen the scope to the adapter?"]}, indent=2) + "\n")
        self.age_mission("m-main", 600)
        self.reconcile(expect=None)
        self.assertIn("reclassify-waiting", [a for a, _ in self.actions()],
                      "ABLATION DID NOT BITE — the reverify-kinds restriction cannot "
                      "fail, so the sentence that a scope escalation is never touched "
                      "proves nothing")
        self.assertNotIn("awaitingHuman", self.state("m-main"))

    def test_zzz_ablating_the_protected_repo_filter_turns_its_control_red(self):
        self.ablate("skills/lcars-eeh/ech-reconciler.py",
                    "    for protected in protected_repos():\n",
                    "    for protected in []:\n")
        worker = self.spawn_sleeper()
        gone = self.spawn_sleeper()
        gone_pid = gone.pid
        os.killpg(gone_pid, signal.SIGKILL)
        gone.wait(timeout=10)
        self.register_worker("m-main", worker.pid, gone_pid)
        self.age_mission("m-main", 600)
        result = self.reconcile(
            expect=None,
            env=dict(self.env, LCARS_RECONCILER_PROTECTED_REPOS=str(self.repo)))
        self.assertNotIn("REFUSED", result.stdout,
                         "ABLATION DID NOT BITE — the repo filter cannot fail")
        self.assertIn("reap-orphaned-worker", [a for a, _ in self.actions()])


if __name__ == "__main__":
    unittest.main(verbosity=2)
