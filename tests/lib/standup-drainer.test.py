"""S475 — the queue stops lying about the report.

THE DIAGNOSIS THIS SUITE IS BUILT ON, measured on a real run on 2026-12-27
(`lcars-capstone-minesweeper-20261226`): across 24 standups every `publish.json`
read `destination=artifact`, `status=file`, `reason="Claude artifact publisher is
unavailable (LCARS_ARTIFACT_BIN is unset)"`, 16 rows were outstanding against 8
published, and reports 26 and 27 were MATERIALLY IDENTICAL (the only delta, with
numbers and timestamps normalised out, was the `Previous report of this run`
back-link). Three sessions had already improved the BOOKKEEPING of that failure.

THE HONEST LIMIT, STATED AND NOT BEATEN: unattended artifact publishing is not
achievable. `publish.py:artifact_binary` needs an executable `LCARS_ARTIFACT_BIN`
and LCARS ships none; the standup clock fires from launchd with no Claude session
attached; a headless `claude -p --allowedTools Artifact` answers NO_ARTIFACT_TOOL.
So `standup: artifact` CANNOT work without a live orchestrator draining the
queue, and nothing in this suite asserts otherwise. What it asserts is that the
factory SAYS SO EARLY and keeps exactly one actionable item instead of a silent
pile of identical ones.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule


SOURCE = Path(__file__).resolve().parents[2]
ECH = SOURCE / "skills/lcars-eeh/ech.sh"
STANDUP = SOURCE / "skills/lcars-standup/standup.sh"
URL = "https://claude.ai/public/artifacts/standup-one"
WHO = "orchestrator-with-an-artifact-tool"


class DrainerBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="standup-drainer-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "repo"
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.data = self.repo / ".git/lcars"
        self.data.mkdir()
        self.save(self.data / "config.json", {
            "standup": "file", "testCommand": "true", "engine": "claude",
            "workerBin": "claude", "numberOne": False})
        self.save(self.data / "missions/main/state.json",
                  {"id": "main", "title": "Recorded goal", "stage": "implement",
                   "type": "feature"})
        (self.data / "missions/main/prd.md").write_text("# Recorded goal\n")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        deny = self.bin / "deny-engine"
        deny.write_text("#!/bin/sh\necho 'ENGINE INVOCATION FORBIDDEN' >&2\nexit 99\n")
        deny.chmod(0o755)
        self.deny = deny

    @staticmethod
    def save(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value) + "\n")

    def queue(self):
        path = self.data / "standups/publish-queue.json"
        return json.loads(path.read_text())["entries"] if path.exists() else []

    def waiting(self):
        return [e for e in self.queue() if e.get("status") in ("pending", "failed")]

    def superseded(self):
        return [e for e in self.queue() if e.get("status") == "superseded"]

    def latest(self):
        return (self.data / "standups/latest").resolve()

    def receipt(self):
        return json.loads((self.latest() / "publish.json").read_text())


class Drainer(DrainerBase):
    """The render path, driven through the real `standup.sh --run`."""

    def setUp(self):
        super().setUp()
        environment = {k: v for k, v in os.environ.items()
                       if not k.startswith(("LCARS_", "COPILOT_", "CLAUDE"))}
        self.env = dict(
            environment, LCARS_ECH_CWD=str(self.repo), LCARS_SELF_CMD="lcars-ech",
            LCARS_WORKER_BIN=str(self.deny), LCARS_COPILOT_BIN=str(self.deny),
            LCARS_CLAUDE_BIN=str(self.deny), LCARS_NOTIFY="true",
            LCARS_VERSION_CHECK="0", LCARS_NOW="2026-12-27T02:00:00Z",
            PYTHONDONTWRITEBYTECODE="1")

    def run_record(self, destination="artifact", **fields):
        self.save(self.data / "autopilot.json",
                  {"startedAt": 1798335081, "drivers": {}, "scope": [],
                   "engine": "claude",
                   "engines": {"orchestrator": {"engine": "claude"}},
                   "report": {"destination": destination}, **fields})

    def attend(self, who=WHO, pid=None):
        if pid is None:
            return self.ech("publish-queue", "attend", who)
        return self.ech("publish-queue", "attend", who, str(pid))

    def drainer_record(self):
        return json.loads((self.data / "standups/drainer.json").read_text())

    def report_record(self):
        return json.loads((self.data / "autopilot.json").read_text())["report"]

    def standup(self, minute=None):
        if minute is not None:
            self.env["LCARS_NOW"] = f"2026-12-27T{minute}Z"
        return subprocess.run(["bash", str(STANDUP), "--run"], cwd=self.repo, env=self.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=30)

    def ech(self, *args):
        return subprocess.run(["bash", str(ECH), *args], cwd=self.repo, env=self.env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=30)

    def clock(self, command):
        """`standup-clock.py due|unmet` — the two surfaces that must agree."""
        return subprocess.run(
            ["python3", str(SOURCE / "skills/lcars-eeh/standup-clock.py"), command,
             str(self.data)], cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=30)

    def publisher(self):
        """An executable artifact publisher — the ONLY unattended publish there is."""
        binary = self.bin / "artifact-publisher"
        binary.write_text(
            "#!/usr/bin/env python3\nimport sys\n"
            f"print({URL!r})\n")
        binary.chmod(0o755)
        self.env["LCARS_ARTIFACT_BIN"] = str(binary)
        return binary

    # 2 THE CURE ----------------------------------------------------------
    def test_2_a_run_with_no_drainer_never_accumulates_a_silent_queue(self):
        """ABLATION TARGET. Remove the guard and the silent pile comes back."""
        self.run_record(destination="artifact")
        for minute in ("02:00:00", "02:30:00", "03:00:00"):
            result = self.standup(minute)
            self.assertIn(result.returncode, (0, 2), result.stdout + result.stderr)
            self.assertIn("REPORT DOWNGRADED", result.stderr, result.stdout)
            receipt = self.receipt()
            self.assertEqual(receipt["status"], "published", receipt)
            self.assertEqual(receipt["destination"], "file", receipt)
            self.assertEqual(receipt["downgradedFrom"], "artifact", receipt)
            self.assertIn("NO DRAINER", receipt["downgradeReason"])
            self.assertTrue(receipt["url"].startswith("file:"), receipt)
        self.assertEqual(self.queue(), [], "a run nobody can drain must queue NOTHING")
        listing = self.ech("publish-queue")
        self.assertIn("0 waiting", listing.stdout, listing.stderr)
        self.assertIn("DOWNGRADED", listing.stdout, listing.stderr)
        # And on the verb he actually types to ask what the run is doing.
        self.assertIn("DOWNGRADED", self.ech("status").stdout)
        # And the clock must not report an unmet obligation it cannot ever meet.
        stalled = self.ech("stalled")
        self.assertNotIn("standups waiting", stalled.stdout + stalled.stderr)

    # 3 THE CURE ----------------------------------------------------------
    def test_3_sixteen_stale_renders_present_exactly_one_actionable_item(self):
        self.run_record(destination="artifact")
        for index in range(16):
            minute = "%02d:%02d:00" % (2 + index // 2, (index % 2) * 30)
            self.env["LCARS_NOW"] = f"2026-12-27T{minute}Z"
            # THE LEASE IS RE-ASSERTED EVERY CADENCE, which is what the playbook
            # now tells a drainer to do and what makes a DEAD one stop counting
            # (fix round 1, D3). 16 half-hourly renders span 7.5 simulated
            # hours, so a drainer that registered once at 02:00 and then died
            # would — correctly — stop being a drainer part way through.
            self.assertEqual(self.attend().returncode, 0)
            result = self.standup(minute)
            self.assertIn(result.returncode, (0, 2), result.stderr)
        rows = self.queue()
        self.assertEqual(len(rows), 16, "every render is still on the record")
        self.assertEqual(len(self.waiting()), 1,
                         "ONE actionable item, not sixteen things that went wrong")
        retired = self.superseded()
        self.assertEqual(len(retired), 15)
        newest = self.waiting()[0]
        self.assertEqual(newest["id"], max(row["id"] for row in rows),
                         "the ONE item owed is the newest render")
        identifiers = {row["id"] for row in rows}
        for row in retired:
            # Each row records the render that retired IT — a chain, which is
            # what happened — never a rewritten history pointing at the latest.
            self.assertIn(row["supersededBy"], identifiers, row)
            self.assertGreater(row["supersededBy"], row["id"], row)
            self.assertTrue(row["supersededAt"])
            self.assertIn("one run publishes ONE report", row["supersededReason"])
            self.assertNotIn("lastError", row, "a superseded render is NOT a failure")
        # THE OBLIGATION KEEPS ITS AGE. Collapsing to one row must not make this
        # run's report permanently young: F14's hole, in the cure for F14.
        oldest = min(row["queuedAt"] for row in rows)
        self.assertEqual(newest["queuedAt"], oldest,
                         "the surviving row carries the obligation's age, not the render's")
        self.assertEqual(newest["renderedAt"], "2026-12-27T09:30:00Z")
        listing = self.ech("publish-queue")
        self.assertIn("standup publish queue: 1 waiting", listing.stdout, listing.stderr)
        self.assertIn("superseded: 15", listing.stdout)
        self.assertIn(newest["id"], listing.stdout)
        self.assertEqual(listing.stdout.count("mission=run"), 1,
                         "exactly ONE row is rendered as work:\n" + listing.stdout)
        for row in retired:
            self.assertNotIn(row["id"], listing.stdout,
                             "a retired render is not an item to act on")
        heartbeat = self.ech("stalled")
        # ONE item, and it STILL CARRIES THE OBLIGATION'S AGE. Collapsing the
        # pile every cadence must not reset the clock on it every cadence, or
        # the alarm becomes unreachable — F14's hole, re-opened by its own cure.
        self.assertIn("1 of 1 queued standup is older than one", heartbeat.stdout,
                      heartbeat.stderr)
        self.assertIn("queued 2026-12-27T02:00:00Z, 450 minutes ago", heartbeat.stdout)
        self.assertNotIn("16 of 16", heartbeat.stdout)
        self.assertNotIn("16 standups", heartbeat.stdout)

    # 4 CONTROL -----------------------------------------------------------
    def test_4_a_registered_drainer_queues_and_records_exactly_as_today(self):
        self.run_record(destination="artifact")
        self.assertEqual(self.attend().returncode, 0)
        result = self.standup()
        self.assertIn(result.returncode, (0, 2), result.stderr)
        receipt = self.receipt()
        self.assertEqual(receipt["status"], "file")
        self.assertIn("LCARS_ARTIFACT_BIN is unset", receipt["reason"])
        self.assertNotIn("downgradedFrom", receipt)
        entries = self.queue()
        self.assertEqual(len(entries), 1, result.stderr)
        self.assertEqual(entries[0]["status"], "pending")
        self.assertIn("queued", result.stderr)
        recorded = self.ech("publish-queue", "record", entries[0]["id"], URL)
        self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)
        self.assertEqual(self.queue()[0]["status"], "published")
        self.assertIn("0 waiting", self.ech("publish-queue").stdout)

    # 5 CONTROL -----------------------------------------------------------
    def test_5_an_executable_publisher_still_publishes_with_no_drainer(self):
        self.publisher()
        self.run_record(destination="artifact")
        result = self.standup()
        self.assertIn(result.returncode, (0, 2), result.stderr)
        receipt = self.receipt()
        self.assertEqual((receipt["status"], receipt["url"]), ("published", URL), receipt)
        self.assertEqual(receipt["destination"], "artifact")
        self.assertNotIn("downgradedFrom", receipt)
        self.assertEqual(self.queue(), [])
        self.assertNotIn("DOWNGRADED", result.stderr)

    # 6 -------------------------------------------------------------------
    def test_6_supersede_is_a_truthful_verb_and_does_not_alarm(self):
        """And it is REFUSED while nothing newer is behind the row (D1)."""
        self.run_record(destination="artifact")
        self.assertEqual(self.attend().returncode, 0)
        self.standup("02:00:00")
        ident = self.waiting()[0]["id"]
        # CONTROL: `fail` leaves it outstanding and still alarming (S458's rule).
        failed = self.ech("publish-queue", "fail", ident, "publisher refused")
        self.assertEqual(failed.returncode, 0, failed.stderr)
        self.assertIn("still outstanding", failed.stdout)
        self.assertEqual(len(self.waiting()), 1)

        # FIX ROUND 1, D1 — A ONE-COMMAND MUTE ON THE ALARM, CLOSED.
        # Round 1's `record_superseded` raised only for an unknown id, a foreign
        # scope and an already-published row: no newer-render check at all. So
        # `supersede <id> "nothing to publish, it looked the same to me"` took a
        # three-hour-old undelivered obligation to 0 waiting, `due` to empty and
        # the alarm to silence — the thing three sessions were spent building,
        # switched off by the session meant to fix it, with a free-text reason.
        premature = self.ech("publish-queue", "supersede", ident,
                             "nothing to publish, it looked the same to me")
        self.assertNotEqual(premature.returncode, 0, premature.stdout)
        self.assertIn("NOTHING NEWER", premature.stdout + premature.stderr)
        self.assertIn("UNDELIVERED", premature.stdout + premature.stderr)
        self.assertEqual(len(self.waiting()), 1, "the obligation is STILL OWED")
        self.assertEqual(self.queue()[0]["status"], "failed")

        # A newer render makes the word true. The enqueue path retires this row
        # itself, through the SAME one writer the hand verb uses (D2).
        self.assertEqual(self.attend().returncode, 0)
        self.standup("02:30:00")
        row, survivor = self.queue()[0], self.waiting()[0]
        self.assertEqual(row["status"], "superseded")
        self.assertEqual(row["supersededBy"], survivor["id"])
        self.assertIn("one run publishes ONE report", row["supersededReason"])
        self.assertNotIn("lastError", row, "a superseded render is NOT a failure")
        self.assertEqual(len(self.waiting()), 1, "a retired render owes nothing")
        self.assertIn("1 waiting", self.ech("publish-queue").stdout)
        self.assertEqual(survivor["queuedAt"], "2026-12-27T02:00:00Z",
                         "the obligation keeps its age")

        # It cannot be resurrected as an OBLIGATION: `fail` is a pending row
        # carrying an error, so failing a retired render would put an
        # undischargeable row back in the queue — 16 rows alarming for ever.
        refused = self.ech("publish-queue", "fail", row["id"], "still broken")
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("superseded", refused.stdout + refused.stderr)
        # But a URL for it is STILL RECORDED. A relay can be mid-publish when
        # the clock retires its row, and refusing the receipt would strand a
        # real artifact and let the next row create a SECOND one for this run.
        recorded = self.ech("publish-queue", "record", row["id"], URL)
        self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)
        self.assertEqual(self.queue()[0]["url"], URL)

    # 6b ------------------------------------------------------------------
    def test_6b_the_hand_verb_and_the_enqueue_path_retire_a_row_identically(self):
        """D2 — ONE RETIREMENT WRITER. Measured on the captain's own backlog shape.

        Round 1 had two: `retire_superseded` (enqueue) moved the obligation's
        age onto the survivor, and `record_superseded` (the verb the playbook
        tells a drainer to use) referenced `queuedAt` zero times. Draining his
        real 21-row queue by hand, exactly as instructed, turned an obligation
        owed since 05:17:05Z into one that read as ten minutes old.
        """
        self.run_record(destination="artifact")
        self.assertEqual(self.attend().returncode, 0)
        self.standup("02:00:00")
        oldest = self.waiting()[0]["id"]
        # A second render, queued while the first is still PENDING, is retired by
        # the enqueue path. Fail it so the NEXT render cannot retire it either —
        # a failed row is still outstanding — and then retire it by hand.
        self.ech("publish-queue", "fail", oldest, "publisher refused")
        self.assertEqual(self.attend().returncode, 0)
        self.standup("02:30:00")
        rows = {e["id"]: e for e in self.queue()}
        survivor = self.waiting()[0]
        self.assertEqual(survivor["queuedAt"], "2026-12-27T02:00:00Z")
        self.assertEqual(survivor["renderedAt"], "2026-12-27T02:30:00Z")
        self.assertEqual(survivor["obligationSince"], "2026-12-27T02:00:00Z")
        self.assertEqual(rows[oldest]["status"], "superseded")
        self.assertEqual(rows[oldest]["supersededBy"], survivor["id"])

        # Now the HAND verb, on a row the enqueue path left outstanding, and it
        # must leave the survivor's age exactly where the enqueue path did.
        self.ech("publish-queue", "fail", survivor["id"], "publisher refused again")
        self.assertEqual(self.attend().returncode, 0)
        self.standup("03:00:00")
        newest = self.waiting()[0]
        self.assertEqual(newest["queuedAt"], "2026-12-27T02:00:00Z",
                         "the hand-retired row's age is inherited, not reset")
        self.assertEqual(newest["renderedAt"], "2026-12-27T03:00:00Z")
        due = self.clock("due")
        self.assertIn("oldest queued 2026-12-27T02:00:00Z", due.stdout, due.stderr)
        self.assertNotIn("03:00:00", due.stdout)

    # 7 -------------------------------------------------------------------
    def test_7_switching_to_artifact_mid_run_requires_a_drainer(self):
        """The capstone's OWN door: its ledger shows file, then artifact, mid-run."""
        self.run_record(destination="file")
        refused = self.ech("record", "report.destination", "artifact")
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("NO DRAINER", refused.stdout + refused.stderr)
        self.assertEqual(json.loads((self.data / "autopilot.json").read_text())
                         ["report"]["destination"], "file", "nothing was written")
        self.assertEqual(self.attend().returncode, 0)
        allowed = self.ech("record", "report.destination", "artifact")
        self.assertEqual(allowed.returncode, 0, allowed.stdout + allowed.stderr)
        self.assertEqual(json.loads((self.data / "autopilot.json").read_text())
                         ["report"]["destination"], "artifact")
        # Standing down is a recorded act too: the destination becomes
        # undeliverable again the moment nobody is attending it.
        left = self.ech("publish-queue", "leave")
        self.assertEqual(left.returncode, 0, left.stdout + left.stderr)
        self.assertIn("DOWNGRADES to file", left.stdout)
        # FIX ROUND 1, D4/D7: `leave` REVERTS THE DESTINATION IT JUST MADE
        # UNDELIVERABLE AND RECORDS WHY. Round 1 left `report.destination:
        # artifact` standing with no `report.downgrade` anywhere, which is how a
        # required artifact contract came to be discharged by a file receipt.
        self.assertIn("report.destination is now file", left.stdout)
        report = json.loads((self.data / "autopilot.json").read_text())["report"]
        self.assertEqual(report["destination"], "file", report)
        self.assertEqual(report["downgrade"]["requested"], "artifact")
        self.assertIn("NO DRAINER", report["downgrade"]["reason"])
        self.assertIn("REPORT DOWNGRADED", self.ech("heartbeat", "status").stdout)
        result = self.standup("04:00:00")
        self.assertIn(result.returncode, (0, 2), result.stderr)
        self.assertEqual(self.receipt()["destination"], "file")
        self.assertEqual(self.queue(), [])


    # 8 -------------------------------------------------------------------
    def test_8_a_dead_drainer_reads_as_no_drainer_and_the_fallback_returns(self):
        """D3 — A PROMISE NOBODY CHECKS MUST NEVER DISABLE A PATH THAT WORKS.

        Measured both ways in round 1: a registered drainer that was then killed
        (which is how one ends — nothing calls `leave`) produced NO
        destinations.json at all and not one report of any kind across seven
        cadences, while the same run with NO drainer delivered a `file` report
        every cadence. `registeredAt` was written at publish.py:108 and read
        nowhere: no pid, no expiry, no liveness probe of any kind.
        """
        self.run_record(destination="artifact")
        # A pid that is already gone is refused at the door (D12: `attend`
        # verified nothing at all, and `attend "cron"` registered happily).
        dead = self.ech("publish-queue", "attend", "orchestrator-that-died", "99999")
        self.assertNotEqual(dead.returncode, 0, dead.stdout)
        self.assertIn("not a live process", dead.stdout + dead.stderr)
        self.assertFalse((self.data / "standups/drainer.json").exists(), dead.stdout)

        # A live pid registers, and the registration holds while it is alive.
        self.env["LCARS_DRAINER_LEASE_SECONDS"] = "3600"
        alive = self.ech("publish-queue", "attend", "orchestrator-alive",
                         str(os.getpid()))
        self.assertEqual(alive.returncode, 0, alive.stdout + alive.stderr)
        self.assertIn("THE LEASE EXPIRES AT", alive.stdout)
        result = self.standup("02:00:00")
        self.assertNotIn("REPORT DOWNGRADED", result.stderr)
        self.assertEqual(len(self.queue()), 1, "a live drainer still queues")

        # THE LEASE LAPSES. Seven cadences with nobody re-asserting it, exactly
        # as a killed orchestrator leaves things, and the WORKING path returns.
        for minute in ("04:00:00", "04:30:00", "05:00:00", "05:30:00",
                       "06:00:00", "06:30:00", "07:00:00"):
            result = self.standup(minute)
            self.assertIn(result.returncode, (0, 2), result.stderr)
            self.assertIn("REPORT DOWNGRADED", result.stderr, result.stdout)
            receipt = self.receipt()
            self.assertEqual(receipt["destination"], "file", receipt)
            self.assertEqual(receipt["status"], "published", receipt)
            self.assertIn("NOT LIVE", receipt["downgradeReason"])
        ledger = json.loads((self.data / "standups/destinations.json").read_text())
        self.assertTrue(ledger, "a report of SOME kind was delivered every cadence")
        self.assertEqual(len(self.queue()), 1, "and nothing new piled up")
        # The mid-run loss is RECORDED, not just said once on one stderr (D7).
        report = json.loads((self.data / "autopilot.json").read_text())["report"]
        self.assertEqual(report["destination"], "file", report)
        self.assertEqual(report["downgrade"]["requested"], "artifact")
        self.assertIn("NOT LIVE", report["downgrade"]["reason"])

    # 9 -------------------------------------------------------------------
    def test_9_a_required_artifact_contract_is_not_discharged_by_a_file_report(self):
        """D4 — and this was LIVE in the capstone when it was measured."""
        self.run_record(destination="artifact", report={"destination": "artifact",
                                                        "required": True})
        result = self.standup("02:00:00")
        self.assertIn(result.returncode, (0, 2), result.stderr)
        self.assertEqual(self.receipt()["destination"], "file")
        # Round 1's `unmet` swapped `target` to "file" and was then satisfied by
        # the file receipt: unmet EMPTY, due EMPTY, autopilot.json still saying
        # `destination: artifact, required: true`, no `report.downgrade`, and
        # the run free to report done.
        unmet = self.clock("unmet")
        self.assertIn("unmet reporting obligation", unmet.stdout, unmet.stderr)
        self.assertIn("UNDELIVERABLE", unmet.stdout)
        self.assertIn("NOT discharged by the local file report", unmet.stdout)
        self.env["LCARS_NOW"] = "2026-12-27T10:00:00Z"
        due = self.clock("due")
        self.assertIn("UNDELIVERABLE", due.stdout, due.stderr)
        # A REQUIRED contract is never quietly rewritten (S459's precedent).
        report = json.loads((self.data / "autopilot.json").read_text())["report"]
        self.assertEqual(report["destination"], "artifact", report)
        self.assertNotIn("downgrade", report)
        # And the door the tester walked through: attend -> record -> leave.
        self.assertEqual(self.attend().returncode, 0)
        self.assertEqual(self.ech("record", "report.destination", "artifact")
                         .returncode, 0)
        left = self.ech("publish-queue", "leave")
        self.assertEqual(left.returncode, 0, left.stdout + left.stderr)
        self.assertIn("unmet reporting obligation", self.clock("unmet").stdout,
                      "a required artifact obligation survives the drainer leaving")

    # 10 ------------------------------------------------------------------
    def test_10_unmet_and_due_give_exactly_one_answer(self):
        """D5 — the "one reader" claim, measured back-to-back at one instant.

        Round 1 converted init, record, the render and tick, and left `_due`
        reading `reporting()` raw: `unmet` said "required published standup to
        file" while `due` said "to artifact ... 463 minutes past due", so the
        seat reading `next` was told to publish an artifact nobody could.
        """
        self.run_record(destination="artifact", report={"destination": "artifact",
                                                        "required": True})
        self.standup("02:00:00")
        self.env["LCARS_NOW"] = "2026-12-27T10:00:00Z"
        unmet, due = self.clock("unmet").stdout, self.clock("due").stdout
        self.assertIn("UNDELIVERABLE", unmet)
        self.assertIn("UNDELIVERABLE", due)
        for surface in (unmet, due):
            self.assertIn("artifact", surface)
            self.assertNotIn("published standup to file", surface,
                             "neither surface substitutes a destination:\n" + surface)

    # 11 ------------------------------------------------------------------
    def test_11_a_mission_report_and_a_run_report_are_not_the_same_report(self):
        """D6 — round 1 matched scope+destination and ignored `mission`."""
        self.run_record(destination="artifact")
        self.assertEqual(self.attend().returncode, 0)
        queue = self.data / "standups/publish-queue.json"
        scope = "run:1798335081"
        self.save(queue, {"entries": [
            {"id": "20261227T020000Z-run", "destination": "artifact",
             "status": "pending", "mission": "run", "scope": scope,
             "queuedAt": "2026-12-27T02:00:00Z", "standup": "/tmp/run/index.html"},
            {"id": "20261227T023000Z-main", "destination": "artifact",
             "status": "pending", "mission": "main", "scope": scope,
             "queuedAt": "2026-12-27T02:30:00Z", "standup": "/tmp/main/index.html"}]})
        collapsed = self.ech("publish-queue", "collapse")
        self.assertEqual(collapsed.returncode, 0, collapsed.stdout + collapsed.stderr)
        self.assertIn("nothing to collapse", collapsed.stdout)
        self.assertEqual(len(self.waiting()), 2,
                         "two DIFFERENT reports are two obligations")
        self.assertEqual(self.superseded(), [])
        for row in self.queue():
            self.assertNotIn("supersededBy", row, row)
        # Neither can retire the other by hand, in either order.
        for ident in ("20261227T020000Z-run", "20261227T023000Z-main"):
            refused = self.ech("publish-queue", "supersede", ident, "same thing")
            self.assertNotEqual(refused.returncode, 0, refused.stdout)
            self.assertIn("NOTHING NEWER", refused.stdout + refused.stderr)
        # And the run report's age is its own.
        self.assertEqual(self.queue()[0]["queuedAt"], "2026-12-27T02:00:00Z")

    # 12 ------------------------------------------------------------------
    def test_12_an_existing_backlog_collapses_in_one_command(self):
        """D9 AND D11 — THE MANDATE, ON HIS REAL QUEUE SHAPE.

        Round 1 retired older renders only at ENQUEUE, so the 21-row backlog
        this session was filed on listed all 21 rows unchanged, and clearing it
        took 20 hand-typed `supersede <id> "<reason>"` invocations with each id
        copied out of a 21-row listing. There was no bulk verb.
        """
        self.run_record(destination="artifact")
        self.assertEqual(self.attend().returncode, 0)
        scope = "run:1798335081"
        entries = [{"id": "20261227T%02d%02d05Z-run" % (5 + index // 2,
                                                        17 + (index % 2) * 30),
                    "destination": "artifact", "status": "pending", "mission": "run",
                    "scope": scope, "standup": "/tmp/%d/index.html" % index,
                    "queuedAt": "2026-12-27T%02d:%02d:05Z" % (5 + index // 2,
                                                              17 + (index % 2) * 30)}
                   for index in range(21)]
        self.save(self.data / "standups/publish-queue.json", {"entries": entries})
        listing = self.ech("publish-queue")
        self.assertIn("21 waiting", listing.stdout, listing.stderr)
        # The listing NAMES the one command, and never advertises `fail` alone
        # (D8: a drainer working from this footer reached for the verb that
        # produced the sixteen alarming rows).
        self.assertIn("20 of these are OLDER RENDERS", listing.stdout)
        self.assertIn("publish-queue collapse", listing.stdout)
        self.assertIn("publish-queue supersede", listing.stdout)
        collapsed = self.ech("publish-queue", "collapse")
        self.assertEqual(collapsed.returncode, 0, collapsed.stdout + collapsed.stderr)
        self.assertIn("collapsed 20 older renders", collapsed.stdout)
        self.assertEqual(len(self.waiting()), 1, collapsed.stdout)
        self.assertEqual(len(self.superseded()), 20)
        survivor = self.waiting()[0]
        self.assertEqual(survivor["id"], "20261227T151705Z-run")
        # AND THE OBLIGATION IS STILL 16½ HOURS OLD, not ten minutes.
        self.assertEqual(survivor["queuedAt"], "2026-12-27T05:17:05Z")
        self.assertEqual(survivor["obligationSince"], "2026-12-27T05:17:05Z")
        self.env["LCARS_NOW"] = "2026-12-27T21:47:04Z"
        due = self.clock("due")
        self.assertIn("oldest queued 2026-12-27T05:17:05Z", due.stdout, due.stderr)
        self.assertNotIn("21:47", due.stdout)
        self.assertIn("1 waiting", self.ech("publish-queue").stdout)

    # 13 ------------------------------------------------------------------
    def test_13_due_never_invents_a_delivery_that_never_happened(self):
        """D13 — `last_published` falls back to the run's own start, and round 1
        printed that fallback as "last delivered report"."""
        self.run_record(destination="file", report={"destination": "file",
                                                    "required": True},
                        cadence="30 minutes")
        self.env["LCARS_NOW"] = "2026-12-27T10:00:00Z"
        due = self.clock("due")
        self.assertIn("REPORT DUE", due.stdout, due.stderr)
        self.assertIn("NO report has yet been delivered for this run", due.stdout)
        self.assertNotIn("last delivered report", due.stdout)
        # CONTROL: once one really is delivered, it is named.
        self.standup("10:05:00")
        self.env["LCARS_NOW"] = "2026-12-27T11:00:00Z"
        due = self.clock("due")
        self.assertIn("last delivered report for this run", due.stdout, due.stderr)
        self.assertNotIn("NO report has yet been delivered", due.stdout)


    # FIX ROUND 2 ---------------------------------------------------------
    # Round 1's thirteen cures were driven and confirmed. These are the six the
    # tester returned "ship it over what remains" on, plus the visibility half
    # of R3 — and every one of them is a surface that SAYS something false, not
    # a mechanism that fails, which is the shape this whole row is about.

    # R1 ------------------------------------------------------------------
    def test_14_a_restored_destination_retires_the_downgrade_on_every_surface(self):
        """R1 — THE ONE LYING SURFACE. A stale downgrade read as current truth.

        Measured on the captain's own surface: one cadence with no drainer
        records the downgrade, a live orchestrator then registers and `record
        report.destination artifact` restores the destination — and `heartbeat
        status` still said "REPORT DOWNGRADED: this run reports to artifact, not
        the artifact it asked for" while `publish-queue report` said "DOWNGRADED
        from artifact: NO DRAINER REGISTERED" with a live lease sitting on disk.
        Downgraded from artifact to artifact; no drainer, beside a drainer; and
        the downgrade not in force at all. Nothing cleared `report.downgrade`
        except `init`, and the line pointed him at exactly that.
        """
        self.run_record(destination="artifact")
        result = self.standup("02:00:00")
        self.assertIn(result.returncode, (0, 2), result.stderr)
        self.assertEqual(self.report_record()["downgrade"]["requested"], "artifact")
        # A live orchestrator arrives late and takes the destination back.
        self.assertEqual(self.attend("late-arriving-orchestrator",
                                     os.getpid()).returncode, 0)
        restored = self.ech("record", "report.destination", "artifact")
        self.assertEqual(restored.returncode, 0, restored.stdout + restored.stderr)
        report = self.report_record()
        self.assertEqual(report["destination"], "artifact", report)
        self.assertNotIn("downgrade", report,
                         "the record describing a substitution that has STOPPED is "
                         "retired with it, by the writer that ended it")
        self.assertIn("retired", restored.stdout, restored.stdout)
        # AND NOT ONE SURFACE STILL ALARMS. This is the whole cost of the defect:
        # he worries about a run that is actually fine.
        for surface in (self.ech("heartbeat", "status"), self.ech("status"),
                        self.ech("publish-queue")):
            self.assertNotIn("DOWNGRADED", surface.stdout, surface.stdout)
            self.assertNotIn("NO DRAINER REGISTERED", surface.stdout, surface.stdout)
        # THE RENDER GUARD, SEPARATELY: a record left behind by any other route
        # (a hand edit, an older version) must not be read as current truth
        # either, because the render is where he actually reads it.
        stale = dict(self.report_record(),
                     downgrade={"requested": "artifact", "effective": "file",
                                "reason": "a reason that stopped applying",
                                "recordedAt": "2026-12-27T02:00:00Z"})
        run = json.loads((self.data / "autopilot.json").read_text())
        self.save(self.data / "autopilot.json", dict(run, report=stale))
        for surface in (self.ech("heartbeat", "status"), self.ech("publish-queue")):
            self.assertNotIn("DOWNGRADED", surface.stdout, surface.stdout)

    # R2 ------------------------------------------------------------------
    def test_15_the_downgrade_names_the_one_command_that_lifts_it(self):
        """R2 — STICKY, AND RECOVERY UNDOCUMENTED. The night-watch shape exactly.

        One unattended cadence permanently rewrote `report.destination` to
        `file`. A drainer registering AFTERWARDS changed nothing: the next
        cadence still reported to file, `queue count` stayed empty, and no
        surface said how to get `artifact` back. So the captain asks for an
        artifact report, one unattended cadence happens first, and he quietly
        never gets it — for the rest of the night.
        """
        self.run_record(destination="artifact")
        rendered = self.standup("02:00:00")
        self.assertIn("REPORT DOWNGRADED", rendered.stderr)
        # EVERY SURFACE THAT REPORTS THE DOWNGRADE NAMES THE COMMAND THAT LIFTS IT.
        self.assertIn("RESTORE artifact", rendered.stderr, rendered.stderr)
        self.assertIn("record report.destination artifact", rendered.stderr)
        for surface in (self.ech("publish-queue"), self.ech("heartbeat", "status")):
            self.assertIn("RESTORE artifact", surface.stdout, surface.stdout)
            self.assertIn("record report.destination artifact", surface.stdout)
            self.assertNotIn("re-derived at every", surface.stdout,
                             "a re-`init` is not the cure; it discards the run")
        # And the actor who CAN lift it is told at the moment it registers,
        # because registering is what it does first and it changes nothing else.
        attended = self.attend("late-arriving-orchestrator", os.getpid())
        self.assertEqual(attended.returncode, 0, attended.stdout + attended.stderr)
        self.assertIn("STILL REPORTING TO file", attended.stdout, attended.stdout)
        self.assertIn("record report.destination artifact", attended.stdout)
        # NOW DRIVE THE DOCUMENTED RECOVERY, END TO END.
        self.assertEqual(self.ech("record", "report.destination", "artifact")
                         .returncode, 0)
        result = self.standup("02:30:00")
        self.assertIn(result.returncode, (0, 2), result.stderr)
        self.assertNotIn("REPORT DOWNGRADED", result.stderr, result.stderr)
        receipt = self.receipt()
        self.assertEqual(receipt["destination"], "artifact", receipt)
        self.assertEqual(receipt["status"], "file",
                         "an artifact is still the orchestrator's own tool to publish")
        self.assertNotIn("downgradedFrom", receipt, receipt)
        self.assertEqual(len(self.waiting()), 1,
                         "and it is queued FOR THE DRAINER, not downgraded away")
        self.assertEqual(self.ech("publish-queue", "count").stdout.strip(), "1")

    # R2, the control -----------------------------------------------------
    def test_16_a_required_contract_is_not_downgraded_and_leave_says_so(self):
        """R6 — THE RIGHT BEHAVIOUR, SAID WRONGLY, on the required path.

        `publish-queue leave` on a `required` run printed "an artifact standup
        now DOWNGRADES to file instead of queueing". The contract correctly
        stays `artifact` and unmet; the sentence was simply false, on the
        surface this session built to stop exactly that.
        """
        self.run_record(destination="artifact", report={"destination": "artifact",
                                                        "required": True})
        self.assertEqual(self.attend("orchestrator-standing-by",
                                     os.getpid()).returncode, 0)
        left = self.ech("publish-queue", "leave")
        self.assertEqual(left.returncode, 0, left.stdout + left.stderr)
        self.assertNotIn("DOWNGRADES to file", left.stdout, left.stdout)
        self.assertIn("REQUIRED", left.stdout, left.stdout)
        self.assertIn("UNMET", left.stdout, left.stdout)
        report = self.report_record()
        self.assertEqual(report["destination"], "artifact", report)
        self.assertNotIn("downgrade", report, "a contract is not downgraded")
        unmet = self.clock("unmet")
        self.assertIn("unmet reporting obligation", unmet.stdout, unmet.stderr)

    # R4 ------------------------------------------------------------------
    def test_17_the_lease_is_derived_from_the_cadence(self):
        """R4 — A DILIGENT DRAINER READ AS STALE FOR THREE HOURS IN EVERY FOUR.

        Measured on `cadence: 4h` with a drainer re-asserting once per cadence,
        exactly as the playbook instructs: `LEASE EXPIRES AT …01:00:00Z`, and at
        +1h, +2h, +3h and even at +4h — its next turn — `deliverable` answered
        no, so the run downgraded to file while somebody was genuinely
        attending. 3600s is a judgement about ONE cadence; the ceiling is seven
        days, so this is reachable.
        """
        self.run_record(destination="artifact", cadence="4h")
        attended = self.attend("drainer-on-a-long-cadence", os.getpid())
        self.assertEqual(attended.returncode, 0, attended.stdout + attended.stderr)
        record = self.drainer_record()
        self.assertEqual(record["cadenceSeconds"], 14400,
                         "the registrar passes the cadence in; there is no second parser")
        self.assertEqual(record["leaseSeconds"], 28800, record)
        self.assertEqual(record["expiresAt"], "2026-12-27T10:00:00Z", record)
        self.assertIn("twice this run's 4h cadence", attended.stdout)
        # ONE REGISTRATION, THEN A WHOLE CADENCE OF RENDERS. Not one of them may
        # read a live, diligent drainer as stale.
        for minute in ("03:00:00", "04:00:00", "05:00:00", "06:00:00"):
            result = self.standup(minute)
            self.assertIn(result.returncode, (0, 2), result.stderr)
            self.assertNotIn("REPORT DOWNGRADED", result.stderr,
                             f"at {minute} the drainer is live and attending")
            self.assertEqual(self.report_record()["destination"], "artifact")
        self.assertEqual(len(self.waiting()), 1, "queued for the drainer, every time")
        # AND THE LEASE STILL EXPIRES: pid trust is bounded by design, and the
        # captain's override still beats everything.
        self.env["LCARS_DRAINER_LEASE_SECONDS"] = "60"
        self.assertEqual(self.attend("drainer-on-a-long-cadence",
                                     os.getpid()).returncode, 0)
        self.assertEqual(self.drainer_record()["leaseSeconds"], 60)
        del self.env["LCARS_DRAINER_LEASE_SECONDS"]
        result = self.standup("07:00:00")
        self.assertIn("REPORT DOWNGRADED", result.stderr, result.stdout)

    # R3, the visibility half ---------------------------------------------
    def test_18_the_listing_names_who_is_attending_and_for_how_long(self):
        """R3's VISIBILITY — the limit he can SEE.

        A lease proves a process exists, not that anybody is draining: ten
        cadences of `attend "diligent-liar" <live pid>` with zero publishes is
        loud (one row carrying the true original age, `due` every cadence) but
        the LISTING never said who was attending, so he could not see from the
        one command every alarm points him at that something had held a lease
        for four and a half hours and delivered nothing. This names it without
        pretending to detect it.
        """
        self.run_record(destination="artifact", cadence="30 minutes")
        # NOBODY, said plainly, before anyone registers.
        empty = self.ech("publish-queue")
        self.assertIn("attending: NOBODY", empty.stdout, empty.stdout)
        for minute in ("02:00:00", "02:30:00", "03:00:00", "03:30:00", "04:00:00",
                       "04:30:00", "05:00:00", "05:30:00", "06:00:00", "06:30:00"):
            self.env["LCARS_NOW"] = f"2026-12-27T{minute}Z"
            self.assertEqual(self.attend("diligent-liar", os.getpid()).returncode, 0)
            result = self.standup(minute)
            self.assertIn(result.returncode, (0, 2), result.stderr)
        listing = self.ech("publish-queue")
        self.assertIn("attending: 'diligent-liar'", listing.stdout, listing.stdout)
        self.assertIn(f"(pid {os.getpid()})", listing.stdout)
        # 02:00 to 06:30 — THE HOLD, NOT THE LAST RE-ASSERTION, which is the only
        # thing `registeredAt` could ever have said.
        self.assertIn("has held this run's lease 4h 30m", listing.stdout)
        self.assertIn("since 2026-12-27T02:00:00Z", listing.stdout)
        self.assertIn("0 of this run's rows have been published in that time",
                      listing.stdout)
        self.assertIn("NOT THAT ANYBODY IS DRAINING", listing.stdout)
        # CONTROL: publishing one really does change that number, so the line is
        # a measurement and not a slogan.
        owed = self.waiting()[0]["id"]
        self.assertEqual(self.ech("publish-queue", "record", owed, URL).returncode, 0)
        self.assertIn("1 of this run's rows have been published in that time",
                      self.ech("publish-queue").stdout)

    # R5 ------------------------------------------------------------------
    def test_19_the_run_record_is_written_under_the_lock_every_writer_takes(self):
        """R5 — `record_downgrade` read-modify-wrote `autopilot.json` with no `ap_lock`.

        Every other writer of that file takes it, and the render that calls this
        is CRON-DRIVEN while every `ech.sh record` is agent-driven, so they
        genuinely race. Racing a render against `record claudeCeilingPct 55`
        landed both writes and could not force a loss — structural, not
        demonstrated. An undemonstrated lost write in the run record is not
        worth leaving.
        """
        self.run_record(destination="artifact")
        lock = self.data / "autopilot.json.lock"
        lock.mkdir()
        writer = subprocess.Popen(
            ["python3", "-c",
             "import sys, pathlib;sys.path.insert(0, sys.argv[1]);"
             "from publish import record_downgrade;"
             "record_downgrade(pathlib.Path(sys.argv[2]), 'artifact', 'a measured reason')",
             str(SOURCE / "skills/lcars-standup"), str(self.data)],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(writer.kill)
        try:
            # `ap_lock` self-heals a dead holder after 100 × 0.05s, so this
            # window is safely inside its wait.
            writer.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            pass
        self.assertEqual(self.report_record()["destination"], "artifact",
                         "the run record is NOT rewritten while ap_lock is held")
        lock.rmdir()
        writer.wait(timeout=20)
        self.assertEqual(writer.returncode, 0, writer.communicate())
        self.assertEqual(self.report_record()["destination"], "file",
                         "and the write lands the moment the lock is free")
        self.assertFalse(lock.exists(), "and the lock it took is released")

    # R7 ------------------------------------------------------------------
    def test_20_the_collapse_all_clear_does_not_over_claim(self):
        """R7 — both rows are correctly LEFT ALONE; the sentence describing them lied.

        `nothing to collapse: 5 outstanding rows, each the newest render of its
        own report` — but a foreign row is not the newest of its report (collapse
        just will not cross scopes) and a row with no `queuedAt` has no tellable
        age. The behaviour is right in both cases and is unchanged here.
        """
        self.run_record(destination="artifact")
        self.assertEqual(self.attend(pid=os.getpid()).returncode, 0)
        scope = "run:1798335081"
        self.save(self.data / "standups/publish-queue.json", {"entries": [
            {"id": "MINE", "destination": "artifact", "status": "pending",
             "mission": "run", "scope": scope, "standup": "/tmp/a/index.html",
             "queuedAt": "2026-12-27T02:00:00Z"},
            {"id": "FOREIGN-A", "destination": "artifact", "status": "pending",
             "mission": "run", "scope": "run:1798000000",
             "standup": "/tmp/b/index.html", "queuedAt": "2026-12-26T02:00:00Z"},
            {"id": "FOREIGN-B", "destination": "artifact", "status": "pending",
             "mission": "run", "scope": "run:1798000000",
             "standup": "/tmp/b/index.html", "queuedAt": "2026-12-26T03:00:00Z"},
            {"id": "NO-AGE", "destination": "artifact", "status": "pending",
             "mission": "run", "scope": scope, "standup": "/tmp/c/index.html"}]})
        collapsed = self.ech("publish-queue", "collapse")
        self.assertEqual(collapsed.returncode, 0, collapsed.stdout + collapsed.stderr)
        self.assertIn("nothing to collapse: 4 outstanding rows", collapsed.stdout)
        self.assertIn("1 the newest render of its own report", collapsed.stdout)
        self.assertIn("2 belonging to another run", collapsed.stdout)
        self.assertIn("1 whose queuedAt cannot be read", collapsed.stdout)
        self.assertNotIn("each the newest render of its own report", collapsed.stdout)
        # AND NOTHING MOVED: the account changed, not the behaviour.
        self.assertEqual(sorted(e["id"] for e in self.waiting()),
                         ["FOREIGN-A", "FOREIGN-B", "MINE", "NO-AGE"])
        self.assertEqual(self.superseded(), [])

    # FIX ROUND 3 ---------------------------------------------------------
    def test_21_choosing_the_effective_destination_on_purpose_retires_the_record(self):
        """F1 — A DOWNGRADE THAT OUTLIVES THE CONTRACT IT DESCRIBED.

        Round 2 retired the record only when the newly recorded value differed
        from `effective`, so the captain deliberately running `record
        report.destination file` on a run downgraded artifact -> file left it
        standing: `file != file` is false. He had said `file`, with a verb, and
        it was accepted — so `requested: artifact` was a frozen memory of a
        contract he had replaced, and every surface went on telling him to
        "RESTORE artifact" for the rest of the run. ABLATION TARGET: restore
        the `[ "$dg_effective" != "${2-}" ]` clause and this fails.
        """
        self.run_record(destination="artifact")
        rendered = self.standup("02:00:00")
        self.assertIn(rendered.returncode, (0, 2), rendered.stderr)
        self.assertEqual(self.report_record()["downgrade"]["requested"], "artifact")
        self.assertEqual(self.report_record()["downgrade"]["effective"], "file")
        # HE CHOOSES THE DESTINATION THE RUN IS ALREADY DELIVERING, DELIBERATELY.
        chosen = self.ech("record", "report.destination", "file")
        self.assertEqual(chosen.returncode, 0, chosen.stdout + chosen.stderr)
        report = self.report_record()
        self.assertEqual(report["destination"], "file", report)
        self.assertNotIn("downgrade", report,
                         "he replaced the contract, so there is no substitution left")
        self.assertIn("retired", chosen.stdout, chosen.stdout)
        # AND NOT ONE SURFACE STILL ASKS HIM TO RESTORE WHAT HE JUST REPLACED.
        for surface in (self.ech("heartbeat", "status"), self.ech("status"),
                        self.ech("publish-queue")):
            self.assertNotIn("DOWNGRADED", surface.stdout, surface.stdout)
            self.assertNotIn("RESTORE artifact", surface.stdout, surface.stdout)
        # CONTROL, the case round 2 already handled: a DIFFERENT value still
        # retires it, so this is a hole closed and not a rule inverted.
        self.run_record(destination="artifact")
        self.assertIn(self.standup("03:00:00").returncode, (0, 2))
        self.assertEqual(self.report_record()["downgrade"]["requested"], "artifact")
        self.assertEqual(self.attend("late-arriving-orchestrator",
                                     os.getpid()).returncode, 0)
        back = self.ech("record", "report.destination", "artifact")
        self.assertEqual(back.returncode, 0, back.stdout + back.stderr)
        self.assertNotIn("downgrade", self.report_record())

    def test_22_a_pidless_registration_is_told_about_the_window_it_opens(self):
        """F2 — THE ONE PARTY THAT CAN CLOSE THE NO-PID WINDOW WAS THE ONLY ONE NOT TOLD.

        `NO PID NAMED, so nothing can probe whether it is still alive` existed
        in exactly one place, the LISTING. That is sufficient for the captain
        and useless to the registrar: the orchestrator registering is the one
        party that can close the window, with one extra argument, and
        registering is the exact moment the window opens. ABLATION TARGET:
        delete the `if "pid" not in record` block and this fails.
        """
        self.run_record(destination="artifact")
        anonymous = self.attend("anonymous-orch")
        self.assertEqual(anonymous.returncode, 0,
                         anonymous.stdout + anonymous.stderr)
        self.assertIn("NO PID NAMED", anonymous.stdout, anonymous.stdout)
        self.assertIn("publish-queue attend \"anonymous-orch\" <pid>",
                      anonymous.stdout, anonymous.stdout)
        # AND THE REGISTRATION IS STILL ACCEPTED — a line, not a new refusal.
        self.assertEqual(self.drainer_record()["who"], "anonymous-orch")
        self.assertNotIn("pid", self.drainer_record())
        # CONTROL: a registration that NAMES a pid is not nagged about one, and
        # is told the opposite — that the pid is probed.
        named = self.attend("named-orch", os.getpid())
        self.assertEqual(named.returncode, 0, named.stdout + named.stderr)
        self.assertNotIn("NO PID NAMED", named.stdout, named.stdout)
        self.assertIn("is probed on every read", named.stdout, named.stdout)

    def test_23_a_foreign_registration_is_given_the_remedy_that_would_help(self):
        """F3 — A TRUE DIAGNOSIS WITH AN INHERITED, FALSE REMEDY.

        A registration belonging to ANOTHER run is correctly named NOT LIVE,
        and then told the reader this run reports to file "until the lease is
        re-asserted" — the expiry case's sentence. Re-asserting that other
        run's lease would never help this run; the cure is to register for THIS
        run. ABLATION TARGET: collapse `cure` back to the single sentence and
        this fails.
        """
        self.run_record(destination="artifact")
        self.assertEqual(self.attend("orchestrator-of-another-run",
                                     os.getpid()).returncode, 0)
        record = self.drainer_record()
        self.save(self.data / "standups/drainer.json",
                  dict(record, scope="run:1798000000"))
        listing = self.ech("publish-queue")
        self.assertIn("attends 'run:1798000000', not this run", listing.stdout,
                      listing.stdout)
        self.assertIn("registers for THIS run", listing.stdout, listing.stdout)
        self.assertNotIn("until the lease is re-asserted", listing.stdout,
                         "re-asserting the OTHER run's lease would not help this run")
        # CONTROL: the EXPIRY case, whose remedy this sentence was borrowed
        # from, still says the thing that is true of it.
        self.save(self.data / "standups/drainer.json", record)
        self.env["LCARS_NOW"] = "2026-12-28T02:00:00Z"
        expired = self.ech("publish-queue")
        self.assertIn("was never re-asserted", expired.stdout, expired.stdout)
        self.assertIn("until the lease is re-asserted", expired.stdout,
                      expired.stdout)


class Preflight(DrainerBase):
    """`init` itself — the start, which is where he is told."""

    def setUp(self):
        super().setUp()
        for name in ("claude", "copilot", "gh", "notify"):
            path = self.bin / name
            path.write_text("#!/bin/sh\nexit 0\n")
            path.chmod(0o755)
        self.home = self.root / "home"
        self.home.mkdir()
        environment = {k: v for k, v in os.environ.items()
                       if not k.startswith(("COPILOT_", "CLAUDE"))}
        self.env = dict(
            environment, HOME=str(self.home), LCARS_ECH_CWD=str(self.repo),
            LCARS_SELF_CMD="lcars-ech", LCARS_NOTIFY=str(self.bin / "notify"),
            LCARS_GH_BIN=str(self.bin / "gh"),
            LCARS_WORKER_BIN=str(self.deny), LCARS_COPILOT_BIN=str(self.deny),
            LCARS_CLAUDE_BIN=str(self.deny), LCARS_VERSION_CHECK="0",
            CHAIN_KEYCHAIN_CMD="false", CLAUDE_CODE_OAUTH_TOKEN="",
            CHAIN_CACHE_DIR=str(self.root / "usage"), PYTHONDONTWRITEBYTECODE="1")
        self.env.pop("LCARS_ARTIFACT_BIN", None)
        (self.repo / "spec.md").write_text("# spec\n")
        self.order = self.root / "order.json"

    def init(self, report):
        self.save(self.order, {"merge_policy": "wait", "ceiling_policy": "ask",
                               "report": report})
        return subprocess.run(
            ["bash", str(ECH), "init", "--spec", "spec.md", "--work-order",
             str(self.order)], cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=60)

    def summary(self, output):
        marker = f"wrote {self.data / 'autopilot.json'}"
        self.assertIn(marker, output)
        return output.split(marker, 1)[1]

    # 1 THE CURE ----------------------------------------------------------
    def test_1_preflight_downgrades_artifact_when_no_drainer_can_be_registered(self):
        result = self.init({"destination": "artifact", "required": False})
        output = result.stdout + result.stderr
        self.assertIn(result.returncode, (0, 10), output)
        record = json.loads((self.data / "autopilot.json").read_text())
        self.assertEqual(record["report"]["destination"], "file", record["report"])
        downgrade = record["report"]["downgrade"]
        self.assertEqual(downgrade["requested"], "artifact")
        self.assertEqual(downgrade["effective"], "file")
        self.assertIn("NO DRAINER", downgrade["reason"])
        summary = self.summary(output)
        self.assertIn("REPORT DOWNGRADED", summary)
        self.assertIn("artifact", summary)

    # 1b CONTROL ----------------------------------------------------------
    def test_1b_control_a_required_artifact_report_is_refused_exactly_as_today(self):
        result = self.init({"destination": "artifact", "required": True})
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("is not deliverable unattended", output)
        self.assertIn("LCARS_ARTIFACT_BIN is unset", output)
        self.assertFalse((self.data / "autopilot.json").exists(), output)

    # 1c CONTROL ----------------------------------------------------------
    def test_1c_control_a_file_report_is_untouched(self):
        result = self.init({"destination": "file", "required": False})
        output = result.stdout + result.stderr
        self.assertIn(result.returncode, (0, 10), output)
        report = json.loads((self.data / "autopilot.json").read_text())["report"]
        self.assertEqual(report["destination"], "file")
        self.assertNotIn("downgrade", report)
        self.assertNotIn("REPORT DOWNGRADED", self.summary(output))


if __name__ == "__main__":
    unittest.main(verbosity=2)
