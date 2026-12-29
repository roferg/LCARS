"""S458 — the report arrives on a timer, in one voice.

THE SHAPE OF THE FAULT. Cron renders the standup and queues it. Only an agent
can publish an artifact, because that is a tool inside a turn and not an
executable. And nothing ever told the agent the report was due. F14 measured the
result: 13 standups queued over ~20 hours and not one reached the captain, with
cron running correctly throughout.

That is a TRANSACTIONAL OUTBOX with its relay missing. The pattern's own rule is
that the component creating the obligation cannot discharge it, so a separate
relay polls the unsent rows, publishes them and marks them done. LCARS had the
outbox (the publish queue) and no relay, no lifecycle beyond present/absent, and
no monitoring at all.

This suite drives the four halves that close it:
  1. a DUE-FLAG the ECH sees, on the surface it reads for its next move,
     BEFORE it takes new work;
  2. an explicit LIFECYCLE on the obligation — unsent / sent / failed — each row
     carrying the run it belongs to;
  3. MONITORING, because an unsent row older than one cadence is itself an
     alarm, controlled in BOTH directions;
  4. publication that updates ONE artifact IN PLACE, per run.

plus the VOICE: the chat beat and the published page render the captain's "what
needs you" from the SAME computed facts in the SAME words.

EVERY PUBLISH HERE GOES THROUGH A STUB PUBLISHER. Nothing in this suite
publishes a real artifact, reaches a network, or records a URL by hand into a
place the product reads without going through the product's own verb.
"""
from datetime import datetime, timedelta, timezone
from html import escape
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest

from clock_harness import guard_clock_suite as setUpModule


SOURCE = Path(__file__).resolve().parents[2]
ECH = SOURCE / "skills/lcars-eeh/ech.sh"
STANDUP = SOURCE / "skills/lcars-standup/standup.sh"
PUBLISH = runpy.run_path(str(SOURCE / "skills/lcars-standup/publish.py"))
CLOCK = runpy.run_path(str(SOURCE / "skills/lcars-eeh/standup-clock.py"))
ALARMS = runpy.run_path(str(SOURCE / "skills/lcars-eeh/stalled-alarms.py"))
BEAT = runpy.run_path(str(SOURCE / "skills/lcars-eeh/progress-beat.py"))

START = int(datetime(2026, 12, 21, 6, 0, 0, tzinfo=timezone.utc).timestamp())
CADENCE_SECONDS = 1800  # "30 minutes" — the captain's own asked-for cadence
ONE = "https://claude.ai/public/artifacts/run-report-one"
TWO = "https://claude.ai/public/artifacts/run-report-two"


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Fixture(unittest.TestCase):
    """Shared equipment only — no tests of its own, so nothing runs three times."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="s458-outbox-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "repo"
        subprocess.run(["git", "init", "-qb", "main", str(self.repo)], check=True)
        self.data = self.repo / ".git/lcars"
        self.missions = self.data / "missions"
        self.missions.mkdir(parents=True)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.save(self.data / "config.json", {
            "standup": "artifact", "testCommand": "true", "engine": "claude",
            "workerBin": "claude", "numberOne": False})
        self.write_run()
        self.executable("deny-engine",
                        "#!/bin/sh\necho 'ENGINE INVOCATION FORBIDDEN' >&2\nexit 99\n")
        clean = {k: v for k, v in os.environ.items()
                 if not k.startswith(("LCARS_", "CLAUDE", "COPILOT_"))}
        self.env = dict(
            clean, HOME=str(self.root / "home"),
            PATH=f"{self.bin}:{os.environ['PATH']}",
            LCARS_ECH_CWD=str(self.repo), LCARS_SELF_CMD="lcars-ech",
            LCARS_WORKER_BIN=str(self.bin / "deny-engine"),
            LCARS_COPILOT_BIN=str(self.bin / "deny-engine"),
            LCARS_CLAUDE_BIN=str(self.bin / "deny-engine"),
            LCARS_LAUNCHAGENTS_DIR=str(self.root / "redirected-agents"),
            LCARS_NOTIFY="true", LCARS_VERSION_CHECK="0",
            LCARS_NOW=iso(START), PYTHONDONTWRITEBYTECODE="1")
        (self.root / "home").mkdir(exist_ok=True)

    # -- fixtures ---------------------------------------------------------

    @staticmethod
    def save(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n")

    def executable(self, name, body):
        path = self.bin / name
        path.write_text(body)
        path.chmod(0o755)
        return path

    def write_run(self, *, required=True, destination="artifact", ended=False,
                  missions=("m-core",)):
        order = {"id": "wo-s458", "schema": "lcars-work-order-v1",
                 "merge_policy": "wait", "ceiling_policy": "ask",
                 "fields": {"slice": "the report arrives on a timer",
                            "cadence": "30 minutes",
                            "chunks": [{"id": mid, "title": mid, "depends_on": []}
                                       for mid in missions],
                            "report": {"destination": destination,
                                       "required": required}}}
        if ended:
            order["endedAt"] = iso(START + 3600)
        self.save(self.data / "autopilot.json", {
            "startedAt": START, "cadence": "30 minutes", "engine": "claude",
            "scope": list(missions),
            "missions": {mid: {"id": mid} for mid in missions},
            "drivers": {}, "delegates": {}, "questions": {},
            "report": {"destination": destination, "required": required},
            "workOrder": order})
        # S475: AN ARTIFACT DESTINATION WITH NO REGISTERED DRAINER NOW
        # DOWNGRADES TO FILE AND QUEUES NOTHING. A queue nobody drains is the
        # twenty-hour silence these suites' own fault reports measured, so it
        # is no longer a configuration LCARS will carry. Every case here is
        # about an ATTENDED run's outbox — the half that still exists and still
        # works — so the run declares its drainer exactly as a live
        # orchestrator does with `lcars-ech publish-queue attend <who>`.
        self.save(self.data / "standups/drainer.json",
                  {"who": "suite-orchestrator", "scope": "run:" + str(START),
                   "registeredAt": iso(START),
                   # S475 fix round 1, D3: a registration is a LEASE and an
                   # expired one reads as NO drainer, so the working `file`
                   # fallback comes back. These cases are about an attended
                   # run's OUTBOX, not about the lease, so the suite's drainer
                   # holds a deliberately long one. The lease itself is
                   # measured in tests/lib/standup-drainer.test.py.
                   "leaseSeconds": 3600, "expiresAt": "2099-01-01T00:00:00Z"})

    def mission(self, mid, stage="implement", **extra):
        self.save(self.missions / mid / "state.json",
                  {"id": mid, "title": f"{mid} title", "type": "feature",
                   "stage": stage, "stageStartedAt": iso(START), "created": iso(START),
                   **extra})

    def snapshot(self, name, collected):
        """A rendered standup on disk — what cron leaves behind, nothing more."""
        directory = self.data / "standups" / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "index.html").write_text(f"<html><body>{name}</body></html>\n")
        self.save(directory / "standup.json", {"collectedAt": iso(collected)})
        return directory

    def queue_row(self, name, collected, *, scope=None, status="pending", **extra):
        """Queue it THROUGH THE PRODUCT'S OWN `enqueue`, never by hand-writing JSON."""
        directory = self.snapshot(name, collected)
        if scope is None:
            scope = "run:" + str(START)
        entry, _ = PUBLISH["enqueue"](self.data, "run", scope, directory, "artifact",
                                     "Claude artifact publisher is unavailable "
                                     "(LCARS_ARTIFACT_BIN is unset)")
        if entry["queuedAt"] != iso(collected) or status != "pending":
            # Age is the only thing a fixture may dictate: the monitor's whole
            # question is "how long has this been outstanding", and a row
            # queued a moment ago can never be older than a cadence.
            rows = PUBLISH["queue_entries"](self.data)
            for row in rows:
                if row["id"] == name:
                    row["queuedAt"] = iso(collected)
                    row["status"] = status
            PUBLISH["write_object"](self.data / "standups/publish-queue.json",
                                    {"entries": rows})
        return entry

    def stub_publisher(self):
        """The ONLY publisher this suite ever uses. Records its argv, returns a URL.

        The relay in production is a model's own artifact tool, which a test can
        neither call nor fake honestly. What CAN be proven is everything around
        it: that the publish path is driven, that it is driven once per run, and
        that the URL it returns is recorded against that run. So the publisher
        is a stub and the assertions are about the product's behaviour on either
        side of it.
        """
        calls = self.root / "publish-calls"
        binary = self.executable("artifact-stub", f"""#!/usr/bin/env python3
import json, sys
with open({str(calls)!r}, "a") as out:
    out.write(json.dumps(sys.argv[1:]) + "\\n")
print(json.dumps({{"id": "run-report-one", "url": {ONE!r}}}))
""")
        self.env["LCARS_ARTIFACT_BIN"] = str(binary)
        self.calls = calls
        return binary

    def published_calls(self):
        if not self.calls.exists():
            return []
        return [json.loads(row) for row in self.calls.read_text().splitlines() if row]

    def cli(self, *args, now=None):
        env = dict(self.env)
        if now is not None:
            env["LCARS_NOW"] = iso(now)
        return subprocess.run(["bash", str(ECH), *args], cwd=self.repo, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=120)

    def due(self, now=START):
        with_clock = dict(os.environ, LCARS_NOW=iso(now))
        saved = os.environ.copy()
        os.environ.update(with_clock)
        try:
            return CLOCK["due"](self.data)
        finally:
            os.environ.clear()
            os.environ.update(saved)

    def alarm_records(self, now):
        return ALARMS["alarms"](self.data, now, set(),
                                ["id", "mission", "blocked", "since", "lastLine"], "")

    def overdue(self, now):
        return CLOCK["overdue_rows"](self.data, now)

    def heartbeat(self, now):
        """The real `stalled`, whose own output carries the reporting line."""
        result = self.cli("stalled", now=now)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def report_questions(self):
        run = json.loads((self.data / "autopilot.json").read_text())
        return [q for q in (run.get("questions") or {}).values()
                if isinstance(q, dict)
                and ("publish-queue" in (q.get("command") or "")
                     or "standup" in (q.get("what") or "").lower())]


class Outbox(Fixture):
    """2/3/4: the lifecycle, its monitoring, and one artifact in place."""

    def test_01_a_queued_row_is_unsent_and_carries_the_run_that_owns_it(self):
        entry = self.queue_row("20261221T060000Z", START)
        self.assertEqual(entry["status"], PUBLISH["PENDING"])
        self.assertEqual(entry["scope"], f"run:{START}")
        self.assertEqual([row["id"] for row in PUBLISH["waiting"](self.data)],
                         ["20261221T060000Z"])
        self.assertEqual([row["id"] for row in
                          PUBLISH["scoped"](self.data, f"run:{START}")],
                         ["20261221T060000Z"])

    def test_02_a_relay_that_could_not_publish_says_so_and_still_owes_it(self):
        self.queue_row("20261221T060000Z", START)
        failed = self.cli("publish-queue", "fail", "20261221T060000Z",
                          "artifact tool refused: page over the size limit")
        self.assertEqual(failed.returncode, 0, failed.stdout + failed.stderr)
        row = PUBLISH["queue_entries"](self.data)[0]
        self.assertEqual(row["status"], PUBLISH["FAILED"])
        self.assertEqual(row["attempts"], 1)
        self.assertIn("size limit", row["lastError"])
        # A FAILED ROW IS NOT A TOMBSTONE. If failing a row dropped it from the
        # outstanding set, one refusal would quietly discharge an obligation
        # nobody decided to drop — F14's disappearance, with a receipt.
        self.assertEqual([r["id"] for r in PUBLISH["waiting"](self.data)],
                         ["20261221T060000Z"])
        self.assertIn("still outstanding", failed.stdout)
        listed = self.cli("publish-queue")
        self.assertIn("1 waiting", listed.stdout)
        self.assertIn("status=failed", listed.stdout)
        self.assertIn("size limit", listed.stdout)

    def test_03_a_failed_row_can_still_be_published_and_then_cannot_fail(self):
        self.queue_row("20261221T060000Z", START)
        self.cli("publish-queue", "fail", "20261221T060000Z", "tool refused once")
        recorded = self.cli("publish-queue", "record", "20261221T060000Z", ONE)
        self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)
        row = PUBLISH["queue_entries"](self.data)[0]
        self.assertEqual(row["status"], PUBLISH["PUBLISHED"])
        self.assertEqual(row["url"], ONE)
        self.assertEqual(row["attempts"], 1, "the failure history survives the success")
        self.assertEqual(PUBLISH["waiting"](self.data), [])
        again = self.cli("publish-queue", "fail", "20261221T060000Z", "late refusal")
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("already published", again.stderr)

    def test_04_re_enqueueing_a_failed_row_never_resets_how_old_it_is(self):
        """Otherwise a row that keeps failing stays permanently young and never alarms."""
        self.queue_row("20261221T060000Z", START)
        self.cli("publish-queue", "fail", "20261221T060000Z", "tool refused")
        directory = self.data / "standups/20261221T060000Z"
        entry, outstanding = PUBLISH["enqueue"](self.data, "run", f"run:{START}",
                                                directory, "artifact", "unavailable again")
        self.assertEqual(entry["status"], PUBLISH["PENDING"])
        self.assertEqual(entry["queuedAt"], iso(START))
        self.assertEqual(entry["attempts"], 1, "its history is not erased either")
        self.assertEqual(outstanding, 1)

    def test_05_a_row_queued_before_its_run_could_be_read_is_still_attributed(self):
        """F15: a row no run owns outlives every run in the directory.

        `publish()` computes the scope only after it has read autopilot.json, so
        any fault raised before that line used to queue a row with `scope: null`
        — which `archive_previous_runs` skips for ever, because it archives
        `run:`-prefixed scopes.
        """
        (self.data / "autopilot.json").write_text("{ this is not JSON\n")
        directory = self.snapshot("20261221T060000Z", START)
        entry, _ = PUBLISH["enqueue"](self.data, "run", None, directory, "artifact",
                                      "autopilot.json unreadable")
        self.assertEqual(entry["scope"], "unscoped", "named, not null")
        self.write_run()
        self.assertEqual([row["scope"] for row in PUBLISH["queue_entries"](self.data)],
                         [PUBLISH["UNSCOPED"]], "named, and still in the queue")
        # What this run DOES with it is `test_F6`'s subject: it alarms on it (no
        # other run can) and a new run sweeps it rather than inheriting it.

    # -- 3. THE MONITORING, BOTH WAYS -------------------------------------

    def test_06_an_unsent_row_older_than_one_cadence_is_itself_an_alarm(self):
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        late = START + CADENCE_SECONDS + 600
        rows = self.overdue(late)
        self.assertEqual([entry["id"] for entry, _ in rows], ["20261221T060000Z"])
        self.assertEqual(rows[0][1], CADENCE_SECONDS + 600)
        beat = self.heartbeat(late)
        self.assertIn("UNSENT STANDUPS OVERDUE:", beat)
        # S475: the tick renders, and the new render SUPERSEDES this row — one
        # actionable item per run, because every render but the newest is
        # unpublishable the moment it is queued. What must survive the collapse
        # is the OBLIGATION'S AGE: the alarm still names 06:00, the moment this
        # run's report was first owed, not the minute of the newest render.
        self.assertIn("queued 2026-12-21T06:00:00Z", beat)
        self.assertIn("older than one 30 minutes cadence", beat)
        self.assertIn("Rendering a standup is not delivering one", beat)
        self.assertIn("publish-queue fail", beat)

    def test_07_CONTROL_a_run_publishing_on_time_raises_nothing(self):
        """The control that makes the alarm mean something."""
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        recorded = self.cli("publish-queue", "record", "20261221T060000Z", ONE)
        self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)
        self.assertEqual(self.due(START + CADENCE_SECONDS - 60), "",
                         "inside the cadence it owes nothing")
        late = START + CADENCE_SECONDS * 40  # twenty hours later
        self.assertEqual(self.overdue(late), [],
                         "nothing is unsent, so nothing can be late")
        # The heartbeat is asked LAST: a tick renders and queues the standup
        # the twenty hours have made due, which is correct behaviour and would
        # make any later reading of the queue say so.
        self.assertNotIn("UNSENT STANDUPS OVERDUE", self.heartbeat(late))

    def test_08_CONTROL_an_unsent_row_inside_one_cadence_raises_nothing_yet(self):
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        inside = START + CADENCE_SECONDS - 60
        self.assertEqual(self.overdue(inside), [])
        beat = self.heartbeat(inside)
        self.assertNotIn("UNSENT STANDUPS OVERDUE", beat)
        self.assertIn("PUBLISH QUEUE: 1 standup waiting", beat,
                      "queued and not yet late is still said, just not as an alarm")
        self.assertNotEqual(self.due(START + 60), "",
                            "it is DUE immediately — being due and being late differ")

    def test_09_the_overdue_line_names_the_oldest_row_and_counts_only_the_late(self):
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        self.queue_row("20261221T070000Z", START + CADENCE_SECONDS * 2)
        beat = self.heartbeat(START + CADENCE_SECONDS * 2 + 1860)
        # S475: the planted rows and the tick's own render are all renders of
        # ONE run, so they collapse to one item and the denominator can never
        # again exceed one for a single run — that collapse IS the cure (the
        # reader must be able to tell "one report is waiting" from "sixteen
        # things went wrong"). What this assertion still owns is unchanged:
        # the headline names a FIXED MOMENT, the oldest outstanding queuedAt,
        # never a duration that grows on every tick. `test_D8` holds the other
        # half — another run's rows never inflate the count.
        self.assertRegex(beat, r"UNSENT STANDUPS OVERDUE: 1 of 1 queued standup is older")
        self.assertIn("queued 2026-12-21T07:00:00Z", beat)
        self.assertNotIn("20261221T060000Z", beat,
                         "a retired render is not the item the reader must act on")

    def test_10_the_report_obligation_is_never_routed_to_the_captain(self):
        """It is the AGENT's to discharge, and only the agent's.

        `stalled-alarms.py`'s records become captain QUESTIONS. Filing an
        undelivered report there repeats, inside the fix, the category error
        the fix exists to correct — and it was measured doing real damage on
        the recorded 20-hour run: a run-wide question parks every milestone by
        design, so it silenced the driverless alarm on a second Mission for the
        rest of the run, and it would have stayed open for ever after the
        report was delivered.
        """
        self.mission("m-core")
        self.mission("m-ghost")
        self.write_run(missions=("m-core", "m-ghost"))
        late = START + CADENCE_SECONDS + 7200
        before = {record[1] for record in self.alarm_records(late)}
        self.queue_row("20261221T060000Z", START)
        after = {record[1] for record in self.alarm_records(late)}
        self.assertTrue(before, "the control must itself raise something")
        self.assertEqual(before, after,
                         "an unsent report changes no captain alarm, in either direction")
        self.assertIn("UNSENT STANDUPS OVERDUE", self.heartbeat(late))
        self.assertEqual(self.report_questions(), [],
                         "and no question was raised for it")

    def test_10b_an_overdue_report_never_silences_a_liveness_alarm(self):
        """REGRESSION GUARD, from the recorded 20-hour run.

        A frozen run must still say it is frozen while its reports are piling
        up unsent. The beat answers "am I alive"; the report answers "am I
        getting anywhere". They share a voice, never a definition.
        """
        self.mission("m-core")
        self.mission("m-ghost")
        self.write_run(missions=("m-core", "m-ghost"))
        self.queue_row("20261221T060000Z", START)
        late = START + CADENCE_SECONDS + 7200
        beat = self.heartbeat(late)
        self.assertIn("UNSENT STANDUPS OVERDUE", beat)
        run = json.loads((self.data / "autopilot.json").read_text())
        stranded = [q.get("what") for q in (run.get("questions") or {}).values()
                    if isinstance(q, dict) and "no live driver" in (q.get("what") or "")]
        self.assertEqual(len(stranded), 2, run.get("questions"))

    def test_11_a_finished_run_owes_nothing_and_alarms_about_nothing(self):
        self.mission("m-core", stage="done")
        self.queue_row("20261221T060000Z", START)
        self.write_run(ended=True)
        late = START + CADENCE_SECONDS * 10
        self.assertEqual(self.overdue(late), [])
        self.assertEqual(self.due(late), "")

    def test_12_reporting_off_is_not_an_unmet_obligation(self):
        self.mission("m-core")
        self.write_run(required=False, destination="off")
        self.save(self.data / "config.json", {"standup": "off", "testCommand": "true",
                                              "engine": "claude"})
        self.assertEqual(self.due(START + CADENCE_SECONDS * 10), "")
        self.assertEqual(self.overdue(START + CADENCE_SECONDS * 10), [])

    def test_13_an_unreadable_queue_is_reported_as_unknown_never_as_fine(self):
        (self.data / "standups").mkdir(parents=True, exist_ok=True)
        (self.data / "standups/publish-queue.json").write_text("{ not json\n")
        message = self.due(START + 60)
        self.assertIn("cannot be read", message)
        self.assertIn("UNKNOWN", message)

    # -- FIX ROUND 1: C-1, C-2, F6, F2, D8 ------------------------------

    def test_C1_a_hand_run_standup_stamps_collectedAt_on_the_runs_clock(self):
        """The due-flag's own instruction is "run `lcars standup --run`".

        Under `LCARS_NOW` alone that wrote `collectedAt` on the WALL clock, so
        `last_published` read a future time and the required-cadence branch —
        the one that fires when the queue is EMPTY, i.e. exactly when the relay
        is working — went permanently silent.
        """
        self.mission("m-core")
        self.write_run(destination="file")
        self.save(self.data / "config.json", {"standup": "file", "testCommand": "true",
                                              "engine": "claude", "numberOne": False})
        env = dict(self.env, LCARS_NOW=iso(START))
        env.pop("LCARS_WAIT_NOW", None)
        rendered = subprocess.run(["bash", str(STANDUP), "--run"], cwd=self.repo, env=env,
                                  stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, timeout=120)
        self.assertIn(rendered.returncode, (0, 2), rendered.stdout + rendered.stderr)
        latest = (self.data / "standups/latest").resolve()
        collected = json.loads((latest / "standup.json").read_text())["collectedAt"]
        self.assertTrue(collected.startswith("2026-12-21T06:00:00"), collected)
        self.assertEqual(CLOCK["last_published"](self.data, f"run:{START}"), START)
        self.assertEqual(self.due(START + 60), "", "fresh: nothing owed")
        self.assertIn("past due", self.due(START + CADENCE_SECONDS + 600),
                      "and the cadence branch still fires")

    def test_C2_a_bad_run_clock_is_refused_not_silently_replaced(self):
        """A wall-clock fallback re-opened the hole the rig had just found."""
        directory = self.snapshot("20261221T060000Z", START)
        for bad in ("garbage", "2026-12-21T06:00:00"):  # malformed, then naive
            with self.subTest(clock=bad):
                self.addCleanup(os.environ.pop, "LCARS_NOW", None)
                os.environ["LCARS_NOW"] = bad
                with self.assertRaises(ValueError) as refused:
                    PUBLISH["stamp"]()
                self.assertIn("not a usable time", str(refused.exception))
        os.environ.pop("LCARS_NOW", None)

    def test_F6_an_orphan_row_is_swept_and_alarmed_on_not_merely_renamed(self):
        """Round 1 named the orphan and left it silent in every alarm."""
        (self.data / "autopilot.json").write_text("{ not JSON\n")
        directory = self.snapshot("20261221T060000Z", START)
        os.environ["LCARS_NOW"] = iso(START)
        self.addCleanup(os.environ.pop, "LCARS_NOW", None)
        entry, _ = PUBLISH["enqueue"](self.data, "run", None, directory, "artifact",
                                      "autopilot.json unreadable")
        self.assertEqual(entry["scope"], PUBLISH["UNSCOPED"])
        self.write_run()
        os.environ.pop("LCARS_NOW", None)
        # it ALARMS while it exists ...
        late = START + CADENCE_SECONDS + 60
        self.assertEqual([e["id"] for e, _ in self.overdue(late)], ["20261221T060000Z"])
        self.assertIn("REPORT DUE", self.due(late))
        # ... and a new run SWEEPS it rather than inheriting it.
        archived, path = PUBLISH["archive_previous_runs"](self.data, f"run:{START + 1}")
        self.assertEqual(archived, 1)
        self.assertEqual(PUBLISH["queue_entries"](self.data), [])
        self.assertEqual(json.loads(path.read_text())["entries"][0]["id"],
                         "20261221T060000Z", "set aside intact")

    def test_F2_an_absurd_cadence_is_named_not_silent(self):
        """A typo must not mean "never due" for the life of the run."""
        for bad in ("0 minutes", "30 seconds", "-30 minutes", "99999999 hours",
                    "8 days"):
            with self.subTest(cadence=bad):
                with self.assertRaises(ValueError):
                    CLOCK["cadence_seconds"](bad)
        self.assertEqual(CLOCK["cadence_seconds"]("7 days"), 7 * 86400,
                         "the bound itself is accepted")
        self.mission("m-core")
        run = json.loads((self.data / "autopilot.json").read_text())
        run["cadence"] = "99999999 hours"
        self.save(self.data / "autopilot.json", run)
        message = self.due(START + CADENCE_SECONDS * 10)
        self.assertIn("cadence is unusable", message)
        plan = self.cli("next", now=START + CADENCE_SECONDS * 10)
        self.assertEqual(plan.returncode, 0, plan.stdout + plan.stderr)

    def test_D8_the_overdue_line_counts_only_this_runs_queue(self):
        """`N of M` described a queue the reader does not own."""
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        self.queue_row("20261220T060000Z", START - 86400, scope=f"run:{START - 86400}")
        beat = self.heartbeat(START + CADENCE_SECONDS + 60)
        # The tick itself renders and queues the standup this boundary made due,
        # so the denominator is "this run's own rows at that moment" — what it
        # must NOT be is the whole queue, which also holds the foreign row.
        rows = PUBLISH["queue_entries"](self.data)
        own = [r for r in rows if r["scope"] == f"run:{START}"]
        self.assertEqual(len(rows), len(own) + 1, "one foreign row is planted")
        # S475: the denominator counts this run's OUTSTANDING rows. Its own
        # superseded renders are not work, and the foreign row is not its work.
        owed = [r for r in own if r["status"] in PUBLISH["OUTSTANDING"]]
        self.assertRegex(beat, rf"UNSENT STANDUPS OVERDUE: 1 of {len(owed)} queued")
        self.assertNotIn(f"of {len(rows)} queued", beat,
                         "another run's row must not inflate the denominator")
        self.assertNotIn("20261220T060000Z", beat)

    # -- 4. ONE ARTIFACT, IN PLACE, PER RUN -------------------------------

    # -- FIX ROUND 1: B-1, the regression -------------------------------

    def corrupt(self, relative):
        path = self.data / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{ this is not JSON\n")
        return path

    def test_B1_no_corrupt_reporting_record_can_empty_the_plan(self):
        """A REPORTING OBLIGATION MUST NEVER TAKE DOWN THE SURFACE A SEAT READS.

        `build_plan` calls `standup-clock.py due` with `|| return $?`, so
        anything `due` raises empties `next`, `next --all`, `next --chunking`
        AND `status` — rc=1 with no stdout at all. Round 1 guarded the queue
        and the cadence and left five reads open, including
        `standups/destinations.json`, which is written by the relay path THIS
        SESSION ADDED. A seat whose only surface is `next` was left with
        nothing.
        """
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        self.cli("publish-queue", "record", "20261221T060000Z", ONE)
        snapshot = "standups/20261221T060000Z"
        # `config.json` is in the list because `due` reads it too, but its
        # expectation differs: it is ALSO the test-readiness source `build_plan`
        # itself reads, so a corrupt one legitimately turns the rest of the plan
        # into `foundation`. The claim under test is the same either way — the
        # plan still renders and still names a next move.
        for relative, names_the_work in (("standups/destinations.json", True),
                                         (f"{snapshot}/standup.json", True),
                                         (f"{snapshot}/publish.json", True),
                                         ("config.json", False)):
            with self.subTest(corrupt=relative):
                saved = (self.data / relative).read_text() \
                    if (self.data / relative).exists() else None
                self.corrupt(relative)
                try:
                    plan = self.cli("next", "--all", now=START + CADENCE_SECONDS + 60)
                    self.assertEqual(plan.returncode, 0,
                                     plan.stdout + plan.stderr)
                    self.assertTrue(plan.stdout.strip(), "stdout was EMPTY")
                    self.assertIn("NEXT: ", plan.stdout)
                    self.assertIn("PLAN (in order):", plan.stdout)
                    if names_the_work:
                        self.assertIn("m-core", plan.stdout,
                                      "the work must still be named")
                finally:
                    if saved is None:
                        (self.data / relative).unlink()
                    else:
                        (self.data / relative).write_text(saved)

    def test_B1d_a_corrupt_ledger_with_a_row_STILL_UNSENT_cannot_empty_the_plan(self):
        """The ledger read happens on the RELAY branch, which needs an unsent row.

        `test_B1`'s fixture records the row first, so `due` never reaches
        `run_destination` there and the subtest passed even with the guard
        removed. This is the path the coordinator measured: an unsent row makes
        the due-flag look up which report this run owns, and `destinations.json`
        — a file the relay path THIS SESSION ADDED is what writes — is read.
        """
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        self.corrupt("standups/destinations.json")
        plan = self.cli("next", "--all", now=START + CADENCE_SECONDS + 60)
        self.assertEqual(plan.returncode, 0, plan.stdout + plan.stderr)
        self.assertTrue(plan.stdout.strip(), "stdout was EMPTY")
        self.assertIn("UNKNOWN", plan.stdout)
        self.assertIn("m-core", plan.stdout, "the work must still be named")
        status = self.cli("status", now=START + CADENCE_SECONDS + 60)
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)

    def test_B1b_an_unreadable_run_stamp_says_UNKNOWN_rather_than_raising(self):
        self.mission("m-core")
        run = json.loads((self.data / "autopilot.json").read_text())
        run["startedAt"] = "not-a-timestamp"
        self.save(self.data / "autopilot.json", run)
        message = self.due(START + CADENCE_SECONDS + 60)
        self.assertIn("cannot be read", message)
        self.assertIn("UNKNOWN", message)
        self.assertIn("Everything else in this plan still stands", message)

    def test_B1c_the_remedy_the_alarm_names_survives_a_corrupt_ledger(self):
        """`publish-queue` is the command the overdue line tells the relay to run."""
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        self.corrupt("standups/destinations.json")
        listed = self.cli("publish-queue")
        self.assertEqual(listed.returncode, 0, listed.stdout + listed.stderr)
        self.assertIn("20261221T060000Z", listed.stdout, "the rows are what a relay needs")
        self.assertIn("WARNING", listed.stdout)
        # Recording stays a REFUSAL — the one-report invariant cannot be checked
        # — but a named, actionable one that points at the escape hatch.
        recorded = self.cli("publish-queue", "record", "20261221T060000Z", ONE)
        self.assertNotEqual(recorded.returncode, 0)
        self.assertIn("cannot be read", recorded.stderr)
        self.assertIn("publish-queue fail", recorded.stderr)
        failed = self.cli("publish-queue", "fail", "20261221T060000Z", "ledger unreadable")
        self.assertEqual(failed.returncode, 0, failed.stdout + failed.stderr)

    # -- FIX ROUND 1: A-1, another run's report -------------------------

    def test_A1_a_url_already_recorded_against_another_run_is_refused(self):
        """A relay reusing the URL it remembers from the PREVIOUS run satisfies
        the obligation for ever while the captain's report is another run's
        page. Round 1 only asked "does THIS run already have one"."""
        self.save(self.data / "standups/destinations.json",
                  {"run:999": {"artifact": {"id": TWO, "url": TWO, "snapshot": "old"}}})
        self.queue_row("20261221T060000Z", START)
        reused = self.cli("publish-queue", "record", "20261221T060000Z", TWO)
        self.assertNotEqual(reused.returncode, 0, reused.stdout)
        self.assertIn("run:999", reused.stderr)
        self.assertIn("ONE run", reused.stderr)
        ledger = json.loads((self.data / "standups/destinations.json").read_text())
        self.assertEqual(list(ledger), ["run:999"], "and nothing was written")
        self.assertEqual(PUBLISH["queue_entries"](self.data)[0]["status"],
                         PUBLISH["PENDING"], "the row is still owed")
        fresh = self.cli("publish-queue", "record", "20261221T060000Z", ONE)
        self.assertEqual(fresh.returncode, 0, fresh.stdout + fresh.stderr)

    def test_A1b_another_runs_row_is_not_this_relays_to_mark(self):
        self.queue_row("20261220T060000Z", START - 86400, scope=f"run:{START - 86400}")
        for verb, extra in (("record", ONE), ("fail", "publisher refused")):
            with self.subTest(verb=verb):
                result = self.cli("publish-queue", verb, "20261220T060000Z", extra)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(f"run:{START - 86400}", result.stderr)
                self.assertIn("not to this run", result.stderr)

    def test_14_a_second_artifact_for_the_same_run_is_refused_by_name(self):
        self.queue_row("20261221T060000Z", START)
        self.queue_row("20261221T063000Z", START + CADENCE_SECONDS)
        first = self.cli("publish-queue", "record", "20261221T060000Z", ONE)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        second = self.cli("publish-queue", "record", "20261221T063000Z", TWO)
        self.assertNotEqual(second.returncode, 0, second.stdout)
        self.assertIn(ONE, second.stderr)
        self.assertIn("updated in place", second.stderr)
        self.assertEqual(PUBLISH["queue_entries"](self.data)[1]["status"],
                         PUBLISH["PENDING"], "and the row is still owed")
        same = self.cli("publish-queue", "record", "20261221T063000Z", ONE)
        self.assertEqual(same.returncode, 0, same.stdout + same.stderr)
        self.assertEqual(PUBLISH["waiting"](self.data), [])

    def test_15_the_queue_listing_tells_the_relay_which_one_to_update(self):
        self.queue_row("20261221T060000Z", START)
        blank = self.cli("publish-queue")
        self.assertIn("no report published for this run yet", blank.stdout)
        self.cli("publish-queue", "record", "20261221T060000Z", ONE)
        self.queue_row("20261221T063000Z", START + CADENCE_SECONDS)
        listed = self.cli("publish-queue")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn(f"UPDATE IN PLACE {ONE}", listed.stdout)

    def test_16_another_runs_report_is_never_offered_as_this_runs_target(self):
        self.queue_row("20261221T050000Z", START - 3600, scope=f"run:{START - 3600}")
        self.cli("publish-queue", "record", "20261221T050000Z", TWO)
        self.queue_row("20261221T060000Z", START)
        listed = self.cli("publish-queue")
        self.assertNotIn(f"UPDATE IN PLACE {TWO}", listed.stdout)
        allowed = self.cli("publish-queue", "record", "20261221T060000Z", ONE)
        self.assertEqual(allowed.returncode, 0, allowed.stdout + allowed.stderr)

    def test_17_the_stub_publisher_drives_the_real_publish_path_once_per_run(self):
        """PROVEN WITH A STUB, NEVER BY HAND-PUBLISHING.

        The relay's own tool cannot be called from a test. What can be driven
        is the executable publish path the product uses when one IS reachable,
        and it must behave the same way the relay is told to: create one report
        for the run, then update that same one.
        """
        binary = self.stub_publisher()
        self.addCleanup(os.environ.pop, "LCARS_ARTIFACT_BIN", None)
        os.environ["LCARS_ARTIFACT_BIN"] = str(binary)
        for offset, name in ((0, "20261221T060000Z"),
                             (CADENCE_SECONDS, "20261221T063000Z")):
            directory = self.snapshot(name, START + offset)
            PUBLISH["publish"](self.data, "run", directory, "artifact")
            receipt = json.loads((directory / "publish.json").read_text())
            self.assertEqual(receipt["status"], "published", receipt)
            self.assertEqual(receipt["url"], ONE)
        calls = self.published_calls()
        self.assertEqual([call[0] for call in calls], ["create", "update"],
                         "one report per run, updated in place")
        self.assertEqual(calls[1][1], "run-report-one")
        ledger = json.loads((self.data / "standups/destinations.json").read_text())
        self.assertEqual(list(ledger), [f"run:{START}"])
        self.assertEqual(ledger[f"run:{START}"]["artifact"]["url"], ONE)

    def test_18_a_relay_publish_is_recorded_where_the_next_cadence_will_read_it(self):
        self.queue_row("20261221T060000Z", START)
        self.cli("publish-queue", "record", "20261221T060000Z", ONE)
        recorded = PUBLISH["run_destination"](self.data, f"run:{START}", "artifact")
        self.assertEqual(recorded["url"], ONE)
        self.assertEqual(recorded["snapshot"], "20261221T060000Z")
        status = self.cli("status")
        self.assertIn(ONE, status.stdout, status.stdout + status.stderr)

    def test_19_a_queued_row_is_stamped_on_the_runs_clock_not_the_wall_clock(self):
        """THE REGRESSION GUARD for the defect the capstone rig found.

        The monitor's whole question is "how long has this row been
        outstanding". With `queuedAt` on the wall clock and the heartbeat's
        `now` on the run's clock, that question had no answer: under any
        simulated clock every row was stamped in the future, its age came out
        negative, and an unsent row could NEVER age out. The alarm was
        unreachable by every replay — including the recorded 20-hour run the
        fault was measured on in the first place.
        """
        self.addCleanup(os.environ.pop, "LCARS_NOW", None)
        os.environ["LCARS_NOW"] = iso(START)
        directory = self.snapshot("20261221T060000Z", START)
        entry, _ = PUBLISH["enqueue"](self.data, "run", f"run:{START}", directory,
                                      "artifact", "publisher unavailable")
        self.assertEqual(entry["queuedAt"], iso(START),
                         "stamped where the run says it is, not where this box is")
        self.assertEqual(PUBLISH["entry_age"](entry, START + CADENCE_SECONDS),
                         CADENCE_SECONDS)
        self.assertEqual(len(self.overdue(START + CADENCE_SECONDS + 60)), 1)


class DueFlag(Fixture):
    """1. The ECH is TOLD, on the surface it reads for its next move."""

    def test_20_the_report_is_due_before_the_ech_takes_new_work(self):
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        plan = self.cli("next", "--all", now=START + 60)
        self.assertEqual(plan.returncode, 0, plan.stdout + plan.stderr)
        lines = [line for line in plan.stdout.splitlines() if line.startswith("NEXT: ")]
        self.assertEqual(lines[:1], ["NEXT: report-due"], plan.stdout)
        self.assertIn("REPORT DUE", plan.stdout)
        self.assertIn("Only you can publish it", plan.stdout)
        # AND THE WORK IT PREEMPTS IS STILL NAMED, directly beneath it: a
        # due-flag that hid the next piece of work would trade one blind spot
        # for another.
        self.assertIn("m-core", plan.stdout)
        self.assertIn("drive", plan.stdout)
        self.assertRegex(plan.stdout, r"PLAYBOOK: ## 8\. Waiting")

    def test_21_CONTROL_clearing_it_hands_the_work_straight_back(self):
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        recorded = self.cli("publish-queue", "record", "20261221T060000Z", ONE)
        self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)
        plan = self.cli("next", now=START + 60)
        self.assertEqual(plan.returncode, 0, plan.stdout + plan.stderr)
        self.assertNotIn("NEXT: report-due", plan.stdout)
        self.assertNotIn("REPORT DUE", plan.stdout)
        self.assertIn("NEXT: drive m-core", plan.stdout)

    def test_22_it_is_due_on_every_cadence_boundary_not_only_the_first(self):
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        self.cli("publish-queue", "record", "20261221T060000Z", ONE)
        self.assertEqual(self.due(START + 60), "")
        # A rendered-but-unsent standup at the next boundary is due again.
        self.queue_row("20261221T063000Z", START + CADENCE_SECONDS)
        self.assertIn("REPORT DUE", self.due(START + CADENCE_SECONDS + 10))

    def test_23_a_required_report_is_due_at_the_boundary_with_nothing_queued(self):
        """Cron may not have run. The obligation is the captain's clock, not cron's."""
        self.mission("m-core")
        self.assertEqual(self.due(START + 60), "", "not due inside the first cadence")
        message = self.due(START + CADENCE_SECONDS + 600)
        self.assertIn("REPORT DUE", message)
        self.assertIn("required published standup to artifact is unmet", message)
        self.assertIn("30 minutes report", message)
        self.assertIn("10 minutes past due", message)
        self.assertIn("lcars standup --run", message)

    def test_24_the_due_flag_is_the_report_alone_and_never_the_liveness_beat(self):
        """The beat answers "am I alive"; this answers "am I getting anywhere".

        `unmet()` concatenates both because its caller wants every unmet
        obligation at the end of a run. `build_plan` prints the beat on its own
        line already, so a due-flag that carried the beat into it would make one
        line claim both — the conflation row 61 spent S450 undoing.
        """
        self.mission("m-core")
        self.queue_row("20261221T060000Z", START)
        self.save(self.data / "autopilot/progress-beat.json",
                  {"beats": [{"id": "b1", "scope": f"run:{START}", "deliveredAt": None,
                              "body": "a card the ECH has not pasted yet"}]})
        flag = self.due(START + CADENCE_SECONDS + 60)
        beat = BEAT["unmet"](self.data)
        self.assertTrue(beat, "the control must itself have something to say")
        self.assertNotIn(beat.splitlines()[0], flag)
        combined = CLOCK["unmet"](self.data)
        self.assertIn(beat.splitlines()[0], combined,
                      "`unmet` still reports both, for the end-of-run caller")

    def test_25_a_scoped_queue_means_a_new_run_does_not_inherit_the_old_due_flag(self):
        """F15, as the captain met it: `init --force` handed this run 13 standups."""
        self.mission("m-core")
        for n in range(13):
            self.queue_row(f"20261220T{n:02d}0000Z", START - 86400 + n * CADENCE_SECONDS,
                           scope=f"run:{START - 86400}")
        # S475: F15's thirteen rows ARE the same thirteen renders of one run,
        # so they collapse to the one that is still publishable — which is
        # exactly the complaint ("sixteen things went wrong" vs "one report is
        # waiting"). The obligation is unchanged: one row, carrying the oldest
        # queuedAt, still owed by the run that queued it.
        self.assertEqual(len(PUBLISH["waiting"](self.data)), 1)
        self.assertEqual(len(PUBLISH["queue_entries"](self.data)), 13,
                         "every render is still on the record")
        self.assertEqual(self.due(START + 60), "",
                         "the previous run's unsent rows are not this run's obligation")
        self.queue_row("20261221T060000Z", START)
        self.assertIn("1 for this run", self.due(START + 60))


class OneVoice(Fixture):
    """The chat message and the published report cannot disagree."""

    def current(self):
        run = json.loads((self.data / "autopilot.json").read_text())
        return run, BEAT["snapshot"](self.data, run, set())

    def test_30_the_page_carries_the_beats_own_needs_you_entries_verbatim(self):
        self.mission("m-core", stage="verify")
        self.save(self.data / "missions/m-core/waves.json",
                  {"waves": [{"tickets": [{"id": "m-core-t1"}]}]})
        run, current = self.current()
        items = BEAT["needs_you_items"](run, current)
        self.assertTrue(items, "the control must itself have something to carry")
        collector = runpy.run_path(str(SOURCE / "skills/lcars-standup/standup.py"))
        carried = collector["needs_you"](self.data, run)
        self.assertEqual([(i["kind"], i["mission"], i["headline"], i["rec"], i["run"])
                          for i in items],
                         [(c["kind"], c["mission"], c["headline"], c["rec"], c["run"])
                          for c in carried],
                         "not a second rendering — the identical strings")

    def test_31_the_rendered_page_prints_those_same_strings(self):
        self.mission("m-core", stage="verify")
        self.save(self.data / "missions/m-core/waves.json",
                  {"waves": [{"tickets": [{"id": "m-core-t1"}]}]})
        run, current = self.current()
        headlines = [item["headline"] for item in BEAT["needs_you_items"](run, current)]
        self.assertTrue(headlines)
        rendered = subprocess.run(["bash", str(STANDUP), "--run"], cwd=self.repo,
                                  env=self.env, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=120)
        self.assertIn(rendered.returncode, (0, 2), rendered.stdout + rendered.stderr)
        latest = (self.data / "standups/latest").resolve()
        document = json.loads((latest / "standup.json").read_text())
        entries = document["rightNow"]["needsYou"]["value"]["entries"]
        self.assertEqual([entry["headline"] for entry in entries], headlines)
        # FIX ROUND 1, E-1: a 40-character slice appearing SOMEWHERE in the HTML
        # is what let the page throw the label away and render the items as
        # `Recorded reading: Items 1 · Entries · …`. Assert the caption and the
        # card's structure, and assert each headline WHOLE and inside the card.
        page = (latest / "index.html").read_text()
        self.assertIn("Needs the captain", page)
        self.assertIn('id="needs-you"', page)
        self.assertRegex(page, r'data-needs-you="\d+"')
        self.assertIn("NEEDS YOU", page)
        self.assertIn(f"{len(headlines)} thing{'s' if len(headlines) != 1 else ''} "
                      "pending your answer", page)
        card = page.split('id="needs-you"', 1)[1].split("</div>", 1)[0]
        for item in BEAT["needs_you_items"](run, current):
            self.assertIn(escape(item["headline"]), card)
            self.assertIn(escape(item["kind"]), card)
            if item.get("rec"):
                self.assertIn(escape(item["rec"]), card)
            if item.get("run"):
                self.assertIn(escape(item["run"]), card)
        self.assertNotIn("Recorded reading", card)

    def test_33_an_empty_needs_you_says_so_rather_than_rendering_nothing(self):
        self.mission("m-core")  # at implement: nothing is waiting on the captain
        run, current = self.current()
        self.assertEqual(BEAT["needs_you_items"](run, current), [])
        rendered = subprocess.run(["bash", str(STANDUP), "--run"], cwd=self.repo,
                                  env=self.env, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=120)
        self.assertIn(rendered.returncode, (0, 2), rendered.stdout + rendered.stderr)
        page = ((self.data / "standups/latest").resolve() / "index.html").read_text()
        self.assertIn("Needs the captain", page)
        self.assertIn('data-needs-you="0"', page)
        self.assertIn("Nothing needed", page)

    def test_32_an_uncomputable_needs_you_is_absent_never_an_empty_claim(self):
        """An empty list on the page is the claim "nothing needs you"."""
        collector = runpy.run_path(str(SOURCE / "skills/lcars-standup/standup.py"))
        broken = self.root / "no-such-run"
        broken.mkdir()
        self.assertIsNone(collector["needs_you"](broken, {"startedAt": START}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
