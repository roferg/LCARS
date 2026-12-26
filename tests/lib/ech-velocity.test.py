"""S467 — progress is measured, not claimed: the velocity detector, end to end.

WHAT THIS SUITE IS BUILT AGAINST, and why each surface is here rather than a
cheaper one:

1. THE REAL DELIVERY PATH, NEVER A COMPOSED SENTENCE. S465 paid a full tester
   cycle for a suite that called its text-builder directly and asserted the
   finding had been COMPOSED; the finding's only reader was unreachable in the
   exact scenario it was built for. So the headline test here drives the REAL
   `ech.sh stalled` and reads the rendered Tier 3 NEEDS YOU card and the notify
   push: velocity.py → stalled-alarms.py → write_pending → autopilot.json
   question → progress-beat's card. Composition is asserted nowhere.

2. THE S449 CAPSTONE RIG — the only long-horizon evidence this project owns, a
   recorded ~20-hour run that contains BOTH a healthy stretch (advances every
   15–40 minutes for the first three hours) and a real 17-hour quiet stretch
   after it. The session's declared proof surface is that recording, replayed:
   the detector must fire in the stall window and stay silent in the healthy
   one. `rewind_to` puts the board back to a moment inside the run using the
   rig's OWN recorded data, and says exactly what it changes and why.

3. CONTROLS BOTH WAYS, WITH THE MUST-NOT-FIRE HALF FIRST. *"A detector that
   cries wolf gets ignored, and an ignored detector is worse than none."* A
   single long ticket, a Research stage, a run entirely waiting on the captain,
   a run that has ended, and a chatty run's thirty quiet seconds must all
   produce ZERO questions — and each of those controls is proven able to fail by
   ablating the exact guard that holds it.

4. EVERY ABLATION IS ONE EDIT ON A COPY (`use_product`), and each names the
   identifier it reddens in its own docstring. A guard whose ablation reddens
   nothing is not a guard — S465 shipped sixteen of those and S466 one.

PROCESS LEDGER: this suite spawns NO long-lived children of its own. Every
subprocess it starts is a bounded `subprocess.run` (git, python, bash) that it
waits for, so the count it spawns and the count it reaps are equal by
construction, and `test_zzz_no_strays` asserts no worker, forge or real-clock
binary was reached at all.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule


SOURCE = Path(__file__).resolve().parents[2]
RIG = Path(os.environ.get(
    "LCARS_S449_RIG",
    Path.home() / "Projects/lcars-dev/s449-capstone-rig"))
START = 2000000000
RIG_START = 1797832800          # the S449 run's own startedAt, from its board
HOUR = 3600


class Velocity(unittest.TestCase):
    """One disposable LCARS run whose RECORD this suite writes by hand, exactly
    as `tests/lib/ech-progress-beat.test.py` and the S449 rig itself do."""

    def setUp(self):
        scratch = SOURCE / ".test-artifacts"
        scratch.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="s467-", dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.product = SOURCE
        self.repo = self.base / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", "."], cwd=self.repo,
                       check=True, capture_output=True, text=True, timeout=60)
        self.root = self.repo / ".git/lcars"
        (self.root / "missions").mkdir(parents=True)
        self.save("config.json", {"standup": "off", "engine": "copilot",
                                  "testCommand": "true", "numberOne": False})
        self.external = self.base / "external.log"
        self.notifications = self.base / "notify.log"
        self.bin = self.base / "bin"
        self.bin.mkdir()
        for name in ("claude", "copilot", "gh", "crontab", "launchctl"):
            shim = self.bin / name
            shim.write_text('#!/bin/sh\nprintf "%s\\n" "$0 $*" >> "$S467_EXTERNAL"\n'
                            'exit 99\n')
            shim.chmod(0o755)
        notify = self.bin / "notify"
        notify.write_text('#!/bin/sh\nprintf "%s\\t%s\\t%s\\n" "$1" "$2" "$3" '
                          '>> "$S467_NOTIFY"\n')
        notify.chmod(0o755)
        self.home = self.base / "home"
        self.home.mkdir()
        self.job = {
            "startedAt": START, "cadence": "10 minutes", "scope": [], "missions": {},
            "drivers": {}, "delegates": {}, "questions": {}, "pending": {},
            "report": {"destination": "off", "required": False},
            "workOrder": {"id": "wo-467", "schema": "lcars-work-order-v1",
                          "merge_policy": "wait", "ceiling_policy": "park",
                          "budget": {}, "fields": {"slice": "a notes app",
                                                   "chunks": []}},
        }
        self.addCleanup(self.assert_no_external_calls)
        self.persist()

    # --- the rig ------------------------------------------------------------
    def assert_no_external_calls(self):
        self.assertFalse(self.external.exists(),
                         "a worker, forge or real-clock binary was called: "
                         + (self.external.read_text() if self.external.exists() else ""))

    def save(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n")

    def persist(self):
        """⚠ IT MUST NOT CLOBBER WHAT THE PRODUCT WROTE, AND THE FIRST VERSION
        DID. This suite keeps an in-memory copy of `autopilot.json` and rewrites
        it whenever the fixture grows — but the REAL `ech.sh stalled` writes
        questions into that same file, so filing a Mission after a tick silently
        erased the question ledger the tick had just produced. Measured
        symptom: a Mission that already had a driverless alarm was raised a
        SECOND time on the next tick, which made the gate's dedupe look broken
        when it was the harness lying. Questions the product recorded are
        carried forward; the fixture's own always win for a key it set.
        """
        path = self.root / "autopilot.json"
        if path.is_file():
            on_disk = json.loads(path.read_text())
            carried = dict(on_disk.get("questions") or {})
            carried.update(self.job.get("questions") or {})
            self.job["questions"] = carried
            if not self.job.get("pending") and on_disk.get("pending"):
                self.job["pending"] = on_disk["pending"]
        self.save("autopilot.json", self.job)

    def mission(self, mid, stage="implement", chunk=None, **fields):
        """File a Mission and bind it to a scoped chunk, as `init` records it."""
        chunk = chunk or mid
        if chunk not in self.job["scope"]:
            self.job["scope"].append(chunk)
            self.job["workOrder"]["fields"]["chunks"].append(
                {"id": chunk, "title": f"Chunk {chunk}", "depends_on": [],
                 "source": "the captain's brief", "ui": False, "ui_source": "n/a"})
        self.job["missions"][chunk] = {"id": mid}
        state = {"id": mid, "title": f"Mission {mid}", "stage": stage,
                 "created": START, "stageStartedAt": START}
        state.update(fields)
        self.save(f"missions/{mid}/state.json", state)
        self.persist()

    def event(self, mid, at, kind, stage="implement", **fields):
        row = {"ts": at, "mission": mid, "stage": stage, "type": kind}
        row.update(fields)
        with (self.root / "missions" / mid / "events.jsonl").open("a") as stream:
            stream.write(json.dumps(row) + "\n")

    def advances(self, mid, times, kind="ticket_green", stage="implement"):
        for at in times:
            self.event(mid, at, kind, stage=stage)

    def question(self, qid, mission, what="Which schema?", raised=START, answered=None):
        row = {"id": qid, "mission": mission, "what": what, "why": "-",
               "command": "-", "rollback": "-", "raisedAt": raised}
        if answered is not None:
            row["answeredAt"] = answered
            row["answer"] = "ruled"
        self.job["questions"][qid] = row
        self.job["pending"] = dict(row) if answered is None else {}
        self.persist()

    def commit(self, at, name="file"):
        """A REAL commit at a recorded time — the one advance signal no prose can
        fake into existence."""
        path = self.repo / f"{name}.txt"
        path.write_text(str(at))
        stamp = f"{at} +0000"
        env = dict(os.environ, GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp,
                   GIT_AUTHOR_NAME="s467", GIT_AUTHOR_EMAIL="s467@example.invalid",
                   GIT_COMMITTER_NAME="s467", GIT_COMMITTER_EMAIL="s467@example.invalid")
        subprocess.run(["git", "add", path.name], cwd=self.repo, check=True,
                       capture_output=True, text=True, timeout=60, env=env)
        subprocess.run(["git", "commit", "-q", "-m", f"work at {at}"], cwd=self.repo,
                       check=True, capture_output=True, text=True, timeout=60, env=env)

    def git(self, *arguments):
        """A bounded git call on the fixture's OWN repository, waited for."""
        return subprocess.run(["git", *arguments], cwd=self.repo, check=True,
                              capture_output=True, text=True, timeout=60)

    def clear_the_beat(self, now):
        """`build_plan` leads with an unmet progress-beat obligation, so on a
        board that has one, `NEXT:` is the beat and nothing this test is about.
        A seat clears it with the real verbs; so does this."""
        beat = self.cli("progress-beat", now=now)
        for ident in sorted(set(re.findall(r"delivered ([a-z0-9\-]+)", beat.stdout))):
            self.cli("progress-beat", "delivered", ident, now=now + 1)

    def drivers_alive(self, *mids):
        """E1's OWN SCENARIO: the drivers are alive and nothing is advancing.

        The driverless lane skips a Mission whose worker is live and the run-wide
        "no workers alive" lane is suppressed while `live` is non-empty, so this
        is the board on which the velocity lane is the ONLY thing that can speak
        — the case `velocity.py` claims it uniquely covers. The pid is this test
        process's own, which is alive by construction and spawns nothing."""
        self.job["drivers"] = {mid: {"pid": os.getpid(), "startedAt": START}
                               for mid in mids}
        self.persist()

    # --- the product under test ---------------------------------------------
    def use_product(self, relative, find, replace):
        """Copy the product, make ONE edit, and point this test at the copy.

        A COPY, never the tree a suite is reading: editing a product file while
        anything is reading it produced a phantom syntax error in this row once
        already.
        """
        copy = self.base / "ablated"
        if not copy.exists():
            shutil.copytree(SOURCE / "skills", copy / "skills", symlinks=True)
        target = copy / relative
        text = target.read_text()
        self.assertIn(find, text, f"the ablation anchor is not in {relative}")
        target.write_text(text.replace(find, replace, 1))
        self.product = copy
        return copy

    def env(self, now=None):
        return dict(
            os.environ, HOME=str(self.home),
            PATH=f"{self.bin}:{os.environ['PATH']}",
            LCARS_ECH_CWD=str(self.repo), LCARS_SELF_CMD="lcars-ech",
            LCARS_NOTIFY=str(self.bin / "notify"),
            S467_EXTERNAL=str(self.external), S467_NOTIFY=str(self.notifications),
            LCARS_NOW=str(now if now is not None else START),
            LCARS_ECH_AS="", LCARS_ECH_CALLER="", LCARS_VERSION_CHECK="0",
            LCARS_GH_BIN=str(self.bin / "gh"),
            LCARS_WORKER_BIN=str(self.bin / "copilot"),
            LCARS_COPILOT_BIN=str(self.bin / "copilot"),
            LCARS_CLAUDE_BIN=str(self.bin / "claude"),
            LCARS_CRONTAB_BIN=str(self.bin / "crontab"),
            LCARS_LAUNCHCTL_BIN=str(self.bin / "launchctl"),
            LCARS_LAUNCHAGENTS_DIR=str(self.base / "agents"),
            LCARS_OWNER_ENFORCE="0", PYTHONDONTWRITEBYTECODE="1")

    def velocity(self, now, root=None, command="report", expect=0):
        result = subprocess.run(
            [sys.executable, str(self.product / "skills/lcars-eeh/velocity.py"),
             "--root", str(root or self.root), "--now", str(now), command],
            cwd=self.repo, env=self.env(now), capture_output=True, text=True, timeout=180)
        if expect is not None:
            self.assertEqual(result.returncode, expect, result.stdout + result.stderr)
        return result.stdout

    def cli(self, *args, now=None, expect=0):
        """THE REAL VERB, through the real shell entry point."""
        result = subprocess.run(
            ["bash", str(self.product / "skills/lcars-eeh/ech.sh"), *args],
            cwd=self.repo, env=self.env(now), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=180)
        if expect is not None:
            self.assertEqual(result.returncode, expect, result.stdout + result.stderr)
        return result

    # --- reading the answer --------------------------------------------------
    def section(self, report, heading):
        """The DATA rows under one heading. A data row is tab-separated; the
        prose a section prints carries no tab, which is what tells them apart
        (startable.py's suite measured that trap first)."""
        rows, inside = [], False
        for line in report.splitlines():
            if re.match(r"^[A-Z][A-Z ]+ \(\d+\)$", line):
                inside = line.startswith(heading + " (")
                continue
            if inside and line.startswith("  ") and "\t" in line:
                rows.append(line[2:])
        return rows

    def verdict(self, report):
        rows = self.section(report, "VERDICT")
        self.assertEqual(len(rows), 1, report)
        return rows[0].split("\t")[0]

    def measured(self, report, name):
        for row in self.section(report, "MEASURED"):
            if row.split("\t")[0] == name:
                return row.split("\t")[1:]
        self.fail(f"no MEASURED row named {name}:\n{report}")

    def explained(self, report, code):
        for row in self.section(report, "EXPLAINED"):
            if row.split("\t")[0] == code:
                return row.split("\t")[1:]
        self.fail(f"no EXPLAINED row named {code}:\n{report}")

    def questions(self):
        job = json.loads((self.root / "autopilot.json").read_text())
        return {qid: row for qid, row in (job.get("questions") or {}).items()
                if isinstance(row, dict)}

    def velocity_questions(self):
        return {qid: row for qid, row in self.questions().items()
                if str(row.get("what", "")).startswith("Progress has dropped:")}

    def card(self, result):
        """Whichever beat a tick printed, verbatim — the same extraction
        `ech-progress-beat.test.py` uses, so this suite reads the captain's card
        the way the suite that owns it does."""
        lines = result.stdout.splitlines()
        starts = [i for i, line in enumerate(lines)
                  if line.startswith("LCARS ·") or line.startswith("━━━ LCARS")]
        self.assertEqual(len(starts), 1, result.stdout + result.stderr)
        index = starts[0]
        if lines[index].startswith("LCARS ·"):
            return lines[index]
        end = index
        while end < len(lines) and set(lines[end]) != {"━"}:
            end += 1
        return "\n".join(lines[index:end + 1])

    # --- a healthy board, and a stalled one ----------------------------------
    def healthy_board(self):
        """Six advances, one every ten minutes — a rhythm, measured."""
        self.mission("m-core", stage="implement")
        self.advances("m-core", [START + 600 * n for n in range(1, 7)])
        return START + 600 * 6

    def late_mission(self, at):
        """A Mission filed AFTER a tick, old enough to be past the driverless
        grace on the NEXT one. The driverless lane raises its alarm once per
        Mission, so a Mission that already carries one cannot show whether a
        later run-wide question suppressed the lane — only a fresh one can."""
        self.mission("m-late", stage="implement", chunk="late",
                     created=at, stageStartedAt=at)

    def driverless_questions(self):
        return [row for row in self.questions().values()
                if "no live driver and no gate" in str(row.get("what"))]

    def stalled_board(self):
        """The same rhythm, then nothing for two hours, with a second Mission
        plainly still owed work so no human-gate explanation applies."""
        last = self.healthy_board()
        self.mission("m-wing", stage="implement", chunk="wing")
        return last

    # =======================================================================
    # THE MEASUREMENT ITSELF
    # =======================================================================
    def test_a_sustained_stop_against_the_runs_own_rhythm_is_a_drop(self):
        last = self.stalled_board()
        report = self.velocity(last + 3 * 600 + 1)
        self.assertEqual(self.verdict(report), "drop", report)
        self.assertIn("3x", " ".join(self.measured(report, "stopped")))

    def test_one_missed_advance_is_not_a_drop(self):
        """SUSTAINED means sustained. A detector that fired on one late advance
        would be the cry-wolf failure the session names."""
        last = self.stalled_board()
        report = self.velocity(last + 2 * 600)
        self.assertEqual(self.verdict(report), "steady", report)

    def test_a_chatty_runs_short_quiet_does_not_fire(self):
        """THE FLOOR, which can only ever make this quieter. A run advancing
        every thirty seconds is three of its own intervals quiet after ninety
        seconds; asking the captain about that would be noise."""
        self.mission("m-core", stage="implement")
        self.advances("m-core", [START + 30 * n for n in range(1, 7)])
        self.mission("m-wing", stage="implement", chunk="wing")
        report = self.velocity(START + 30 * 6 + 600)
        self.assertEqual(self.verdict(report), "steady", report)
        self.assertIn("floor 30m", " ".join(self.measured(report, "stopped")))

    def test_a_run_that_slowed_to_a_trickle_raises_a_gate(self):
        """ARM B. Twelve advances ten minutes apart, then six an hour apart: the
        run never stops, so arm A's silence stays at about one interval for ever,
        and only a window-against-window comparison can see it."""
        self.mission("m-core", stage="implement")
        fast = [START + 600 * n for n in range(1, 8)]
        slow = [fast[-1] + HOUR * n for n in range(1, 7)]
        self.advances("m-core", fast + slow)
        self.mission("m-wing", stage="implement", chunk="wing")
        report = self.velocity(slow[-1] + 600)
        self.assertEqual(self.verdict(report), "drop", report)
        self.assertEqual(self.measured(report, "stopped")[0], "steady", report)
        self.assertEqual(self.measured(report, "slowed")[0], "drop", report)

    def test_a_burst_filling_the_window_with_one_timestamp_still_measures(self):
        """⛔ A BLIND SPOT FOUND BY MEASURING, NOT BY THINKING. A scaling probe at
        200 Missions advancing in lockstep (40,000 recorded advances) left the
        last six all on ONE second, and the first version answered `unmeasured`
        for ever — the detector switching itself off on the widest, busiest
        wave."""
        self.mission("m-core", stage="implement")
        self.advances("m-core", [START + 600, START + 1200])
        self.advances("m-core", [START + 1800] * 8)
        self.mission("m-wing", stage="implement", chunk="wing")
        report = self.velocity(START + 1800 + 4 * HOUR)
        self.assertEqual(self.verdict(report), "drop", report)
        self.assertEqual(self.measured(report, "stopped")[0], "drop", report)

    def test_a_record_that_is_one_instant_is_unmeasured(self):
        """And the honest other half: a record with no interval anywhere in it
        cannot produce a rhythm, and says so instead of guessing one."""
        self.mission("m-core", stage="implement")
        self.advances("m-core", [START + 600] * 8)
        self.mission("m-wing", stage="implement", chunk="wing")
        report = self.velocity(START + 600 + 10 * HOUR)
        self.assertEqual(self.verdict(report), "unmeasured", report)
        self.assertIn("one timestamp", " ".join(self.measured(report, "stopped")))

    def test_a_short_record_is_unmeasured_and_says_so(self):
        """An absence of evidence is a red, not a pass — so a run too young to
        have a rhythm reports `unmeasured` BY NAME and never `steady`."""
        self.mission("m-core", stage="implement")
        self.advances("m-core", [START + 600])
        report = self.velocity(START + 10 * HOUR)
        self.assertEqual(self.verdict(report), "unmeasured", report)
        self.assertIn("a rhythm needs 3", " ".join(self.measured(report, "stopped")))
        self.assertEqual(self.measured(report, "slowed")[0], "unmeasured", report)

    def test_starts_are_not_advances(self):
        """An agent can start for ever. `stage_start`, `ticket_start` and
        `ticket_attempt` are recorded facts that nothing got anywhere, so a board
        carrying only those is a stall with a busy-looking log."""
        self.mission("m-core", stage="implement")
        self.advances("m-core", [START + 600 * n for n in range(1, 7)])
        self.mission("m-busy", stage="implement", chunk="busy")
        last = START + 600 * 6
        for n in range(1, 40):
            self.event("m-busy", last + 60 * n, "ticket_attempt")
        self.event("m-busy", last + 60, "stage_start")
        report = self.velocity(last + 3 * 600 + 1)
        self.assertEqual(self.verdict(report), "drop", report)
        self.assertEqual(self.measured(report, "advances")[0], "6", report)

    def test_the_advance_and_non_advance_lists_are_disjoint(self):
        """`NOT_ADVANCES` documents what is deliberately NOT counted and why. A
        list nothing ever reads is this row's own recurring shape, so it has a
        reader: the two closed lists must not contradict each other, and an event
        kind promoted into `ADVANCE_KINDS` without being struck from the other
        one fails here rather than quietly becoming progress."""
        import runpy
        module = runpy.run_path(
            str(SOURCE / "skills/lcars-eeh/velocity.py"), run_name="s467_probe")
        overlap = set(module["ADVANCE_KINDS"]) & set(module["NOT_ADVANCES"])
        self.assertEqual(overlap, set())
        for kind in ("stage_start", "ticket_start", "ticket_attempt"):
            self.assertIn(kind, module["NOT_ADVANCES"])

    def test_real_commits_count_as_advances(self):
        """The captain's own signal. Commits are read from the repository's git
        history, and a repository with none says why rather than reading zero."""
        self.mission("m-core", stage="implement")
        for n in range(1, 7):
            self.commit(START + 600 * n, name=f"f{n}")
        report = self.velocity(START + 600 * 6 + 60)
        self.assertEqual(self.measured(report, "commits")[0], "6", report)
        self.assertEqual(self.measured(report, "advances")[0], "6", report)
        self.assertEqual(self.verdict(report), "steady", report)

    def test_a_repository_with_no_commits_says_UNMEASURED_and_not_zero(self):
        """⛔ A MEASUREMENT THAT COULD NOT BE TAKEN, REPORTED AS ZERO (S467 fix
        round 1, F8). `git log --all` exits 0 with no output on a commit-less
        repository, so the reason was EMPTY and this row read `commits 0 — read
        from the repository's own history`: a successful measurement of zero,
        indistinguishable from a busy repository that committed nothing this
        window. The honest answer is the WORD, with the reason beside it."""
        self.mission("m-core", stage="implement")
        self.advances("m-core", [START + 600 * n for n in range(1, 7)])
        report = self.velocity(START + 600 * 7)
        self.assertEqual(self.measured(report, "commits")[0], "unmeasured", report)
        self.assertIn("not a measured zero",
                      " ".join(self.measured(report, "commits")), report)
        self.assertEqual(self.measured(report, "advances")[0], "6", report)
        # AND IT REACHES THE GATE, not only a report nobody reads.
        self.mission("m-wing", stage="implement", chunk="wing")
        self.cli("stalled", now=START + 600 * 6 + 5 * HOUR)
        why = list(self.velocity_questions().values())[0]["why"]
        self.assertIn("could NOT be measured", why)

    def test_a_capped_commit_read_is_reported_as_a_floor(self):
        """A bound on `git log` is required on a per-tick reader, but a TRUNCATED
        read is an incomplete measurement and must say so. The cap is shrunk here
        rather than making five thousand commits, which is the only part of this
        that a fixture cannot afford."""
        self.mission("m-core", stage="implement")
        for n in range(1, 7):
            self.commit(START + 600 * n, name=f"f{n}")
        self.use_product("skills/lcars-eeh/velocity.py", "COMMIT_CAP = 5000",
                         "COMMIT_CAP = 3")
        report = self.velocity(START + 600 * 6 + 60)
        self.assertIn("capped at 3 commits", " ".join(self.measured(report, "commits")))
        self.assertIn("FLOOR", " ".join(self.measured(report, "commits")))

    def test_a_claim_of_completion_is_not_an_advance(self):
        """⛔ THE SESSION'S OWN THESIS, AS AN ASSERTION. `state.json` is a CLAIM
        and `events.jsonl` is the RECORD (E3). A Mission that says it finished,
        with nothing in the record to show for it, moves no number here."""
        last = self.stalled_board()
        self.mission("m-claim", stage="done", chunk="claim",
                     completedAt=last + 3 * 600)
        report = self.velocity(last + 3 * 600 + 1)
        self.assertEqual(self.measured(report, "advances")[0], "6", report)
        self.assertEqual(self.verdict(report), "drop", report)

    def test_a_board_with_no_recorded_scope_still_measures_and_says_it_degraded(self):
        """⛔ A REGRESSION THIS WIRING CAUSED AND A SUITE CAUGHT, kept as its own
        control. `board.records()` raises on a board with no `scope` key at all,
        and `tests/lib/question-triage.test.py` drives `alarms()` against exactly
        such a board — so the unguarded version took down the whole alarm lane
        (delegate-blocked, awaiting-human mirror, driverless) on any legacy run.
        It degrades instead: the record is still measured, and the report and the
        gate both carry the reason."""
        last = self.stalled_board()
        del self.job["scope"]
        self.persist()
        report = self.velocity(last + 5 * HOUR)
        self.assertEqual(self.verdict(report), "drop", report)
        self.assertIn("could not be read", " ".join(self.measured(report, "board")))
        self.assertEqual(self.measured(report, "advances")[0], "6", report)

    def test_the_alarm_lane_survives_a_board_with_no_recorded_scope(self):
        """And the same fact through the REAL heartbeat, because the harm was
        never to this detector — it was to every other lane in the same call."""
        last = self.stalled_board()
        self.job["pending"] = {"mission": "-", "what": "A recorded question awaits.",
                               "why": "-", "command": "-", "rollback": "-"}
        del self.job["scope"]
        self.persist()
        # ⚠ rc IS 1 HERE AT HEAD TOO, AND THAT WAS MEASURED BEFORE BEING
        # ACCEPTED: on a board with no recorded `scope`, `progress-beat.py tick`
        # hard-errors ("lcars ech: progress beat: autopilot.json scope must be a
        # list of milestone strings") and `cmd_stalled` returns 1. Driving the
        # UNMODIFIED tree at 43f51e70 against this same fixture gives rc=1, the
        # same beat error, and the alarm still arriving — so it is an inherited
        # defect ledgered by S467, not this session's. What this test owns is
        # that the ALARM LANE still speaks.
        result = self.cli("stalled", now=last + 5 * HOUR, expect=None)
        self.assertIn("A recorded question awaits.", result.stdout + result.stderr)
        self.assertIn("Progress has dropped", result.stdout + result.stderr)

    def test_an_unreadable_event_line_is_reported_not_swallowed(self):
        last = self.stalled_board()
        with (self.root / "missions/m-core/events.jsonl").open("a") as stream:
            stream.write("{not json at all\n")
        report = self.velocity(last + 3 * 600 + 1)
        self.assertEqual(self.measured(report, "unreadable")[0], "1", report)

    # =======================================================================
    # MUST NOT FIRE — the half that matters most
    # =======================================================================
    def test_a_single_long_ticket_does_not_fire(self):
        """The row's own control. One stage in flight, no longer than the longest
        this run has recorded, is work genuinely happening — not a stall."""
        self.mission("m-core", stage="implement")
        self.event("m-core", START, "stage_start")
        self.advances("m-core", [START + 600 * n for n in range(1, 7)])
        self.event("m-core", START + 600 * 6, "stage_done")
        self.mission("m-long", stage="implement", chunk="long")
        self.event("m-long", START + 600 * 6, "stage_start")
        report = self.velocity(START + 600 * 6 + HOUR)
        self.assertEqual(self.verdict(report), "explained", report)
        self.assertEqual(self.explained(report, "stage-within-rhythm")[0],
                         "suppresses", report)

    def test_a_research_stage_does_not_fire(self):
        """The row names a Research stage specifically: it records no tickets at
        all, so a run that has reached one is quiet by nature."""
        self.mission("m-core", stage="research")
        self.event("m-core", START, "stage_start", stage="research")
        self.event("m-core", START + HOUR, "stage_done", stage="research")
        self.advances("m-core", [START + HOUR + 600 * n for n in range(1, 6)])
        self.mission("m-next", stage="research", chunk="next")
        self.event("m-next", START + HOUR + 600 * 5, "stage_start", stage="research")
        report = self.velocity(START + HOUR + 600 * 5 + 40 * 60)
        # ⚠ MEASURED: it is the EXPLANATION that holds this one, not the arm —
        # 40 minutes of quiet against a 10-minute rhythm is a drop by arm A, and
        # the in-flight research stage is what accounts for it. `explained` says
        # exactly that, where `steady` would have overstated the case.
        self.assertEqual(self.verdict(report), "explained", report)
        self.assertEqual(self.explained(report, "stage-within-rhythm")[0],
                         "suppresses", report)

    def test_a_stage_past_the_runs_own_longest_no_longer_explains_the_quiet(self):
        """And the other half of that control, because a suppressor with no
        ceiling is a permanent silence."""
        self.mission("m-core", stage="implement")
        self.event("m-core", START, "stage_start")
        self.advances("m-core", [START + 600 * n for n in range(1, 7)])
        self.event("m-core", START + 600 * 6, "stage_done")
        self.mission("m-long", stage="implement", chunk="long")
        self.event("m-long", START + 600 * 6, "stage_start")
        report = self.velocity(START + 600 * 6 + 2 * HOUR)
        self.assertEqual(self.verdict(report), "drop", report)
        self.assertIn("PAST", " ".join(self.explained(report, "stage-within-rhythm")))

    def test_a_run_entirely_waiting_on_the_captain_does_not_fire(self):
        """Quiet the disk explains. Every unfinished Mission is at `verify`,
        paused, gated or named by an open question — the Tier 3 card is already
        telling him, and a second question about the same quiet is noise."""
        last = self.healthy_board()
        self.save("missions/m-core/state.json",
                  {"id": "m-core", "title": "m-core", "stage": "verify",
                   "created": START, "stageStartedAt": last})
        self.mission("m-wing", stage="implement", chunk="wing")
        self.question("q1", "m-wing", what="Widen scope or park?", raised=last)
        report = self.velocity(last + 5 * HOUR)
        self.assertEqual(self.verdict(report), "explained", report)
        self.assertEqual(self.explained(report, "awaiting-human")[0], "suppresses", report)

    def test_one_mission_waiting_does_not_explain_a_whole_run_going_quiet(self):
        """⛔ MEASURED FROM THE S449 RIG, NOT GUESSED. Its `q4` is open from T+3h
        to T+20h, so the obvious rule — *a question is open, so quiet is
        legitimate* — would have silenced this detector across the entire stall
        it exists to catch."""
        last = self.stalled_board()
        self.question("q1", "m-wing", what="Widen scope or park?", raised=last)
        self.mission("m-third", stage="implement", chunk="third")
        report = self.velocity(last + 5 * HOUR)
        self.assertEqual(self.verdict(report), "drop", report)
        self.assertEqual(self.explained(report, "awaiting-human")[0],
                         "does not suppress", report)

    def test_an_answered_question_does_not_explain_the_quiet(self):
        """A ruling the captain already gave is not a reason the run is idle."""
        last = self.stalled_board()
        self.question("q1", "m-wing", what="Widen scope or park?", raised=last,
                      answered=last + 60)
        report = self.velocity(last + 5 * HOUR)
        self.assertEqual(self.verdict(report), "drop", report)

    def test_a_mission_parked_at_verify_under_merge_policy_merge_does_not_explain_quiet(self):
        """⛔ THE POLICY DECIDES, AND THE PRODUCT HAS EXACTLY TWO. Under `wait` a
        Mission at verify is the captain's to review and his MERGE ask is already
        on the card. Under `merge` the run merges ITSELF, so a Mission that sits
        at verify is work the run owes itself — nobody has been asked anything,
        and treating it as "waiting on the captain" would be a permanent silence
        on a real stall."""
        last = self.healthy_board()
        self.job["workOrder"]["merge_policy"] = "merge"
        self.persist()
        self.save("missions/m-core/state.json",
                  {"id": "m-core", "title": "m-core", "stage": "verify",
                   "created": START, "stageStartedAt": last})
        report = self.velocity(last + 5 * HOUR)
        self.assertEqual(self.verdict(report), "drop", report)
        self.assertEqual(self.explained(report, "awaiting-human")[0],
                         "does not suppress", report)

    def test_the_driverless_lane_suppresses_this_one_on_the_next_tick(self):
        """⚠ A MEASURED INTERACTION, PINNED SO IT CANNOT DRIFT UNNOTICED. The
        driverless lane raises a question per idle Mission; once every unfinished
        Mission carries one, `awaiting-human` suppresses this detector. He has
        been asked about each of them by name, so this lane speaks once and then
        defers — and the scenario it uniquely covers (drivers alive, nothing
        advancing) raises no driverless alarm at all, so nothing suppresses it
        there. Measured, not assumed: tick 1 raises q1/q2 driverless and q3 here;
        tick 2 reads `steady`."""
        last = self.stalled_board()
        self.cli("stalled", now=last + 5 * HOUR)
        self.assertEqual(len(self.velocity_questions()), 1, self.questions())
        self.assertEqual(len(self.driverless_questions()), 2, self.questions())
        report = self.velocity(last + 6 * HOUR)
        self.assertEqual(self.verdict(report), "explained", report)
        self.assertEqual(self.explained(report, "awaiting-human")[0], "suppresses", report)

    def test_a_finished_run_does_not_fire(self):
        last = self.stalled_board()
        self.job["workOrder"]["endedAt"] = last + 60
        self.persist()
        report = self.velocity(last + 10 * HOUR)
        self.assertEqual(self.verdict(report), "explained", report)
        self.assertEqual(self.explained(report, "run-ended")[0], "suppresses", report)

    def test_every_explanation_is_printed_even_when_it_does_not_suppress(self):
        """⛔ INSTANCE SEVEN OF THIS ROW'S CLASS WAS A FACT COMPUTED AND THEN
        DISCARDED, inside the file whose docstring quotes the rule. Every
        explanation this detector measures reaches the report."""
        last = self.stalled_board()
        report = self.velocity(last + 5 * HOUR)
        for code in ("run-ended", "awaiting-human", "stage-within-rhythm"):
            self.assertEqual(self.explained(report, code)[0], "does not suppress", report)

    # =======================================================================
    # ARRIVAL — the gate reaches the captain, through the real heartbeat
    # =======================================================================
    def test_a_drop_arrives_on_the_needs_you_card(self):
        """⛔ THE HEADLINE. Not that a sentence was composed — that it ARRIVED.
        One real `ech.sh stalled` tick: the detector runs inside
        `stalled_alarms`, `write_pending` records the question, and the Tier 3
        NEEDS YOU card printed by that same tick carries it."""
        last = self.stalled_board()
        result = self.cli("stalled", now=last + 5 * HOUR)
        raised = self.velocity_questions()
        self.assertEqual(len(raised), 1, json.dumps(self.questions(), indent=2))
        question = list(raised.values())[0]
        card = self.card(result)
        self.assertIn("NEEDS YOU", card, card)
        self.assertIn("Progress has dropped", card, card)
        self.assertIn("answered", card, card)
        self.assertNotIn("<question-id>", card, card)
        self.assertIn(question["id"], card, card)
        self.assertTrue(self.notifications.exists(),
                        "the one notify call site was never reached")
        self.assertIn("Progress has dropped", self.notifications.read_text())

    def test_the_gate_carries_its_measurement_and_a_reading_recommendation(self):
        """The gate must say what was measured and what to read — and must never
        ask for a faster rate, because this is a detector and not a target."""
        last = self.stalled_board()
        self.cli("stalled", now=last + 5 * HOUR)
        question = list(self.velocity_questions().values())[0]
        self.assertIn("MEASURED FROM THE REPOSITORY", question["why"])
        self.assertIn("advance(s) recorded", question["why"])
        # IT STAYS READABLE ON A PHONE, AND IT STILL NAMES EVERYTHING IT
        # MEASURED. The full per-Mission detail behind `stage-within-rhythm`
        # runs past 500 characters on the S449 rig alone, so the gate carries
        # every explanation's NAME plus the verb that prints each in full.
        for code in ("run-ended", "awaiting-human", "stage-within-rhythm"):
            self.assertIn(code + ": no", question["why"])
        self.assertIn("velocity` prints the measurement behind each", question["why"])
        self.assertLess(len(question["why"]), 700, question["why"])
        self.assertIn("startable", question["rec"])
        self.assertIn("never asks for a faster rate", question["rec"])
        self.assertIn("No work changed", question["rollback"])

    def test_the_gate_is_raised_once_across_repeated_ticks(self):
        """`write_pending` dedupes on (mission, what), so the headline carries the
        FIXED clock of the last advance. A text that moved with the clock would
        push the captain on every single tick."""
        last = self.stalled_board()
        first = self.cli("stalled", now=last + 5 * HOUR)
        self.cli("stalled", now=last + 6 * HOUR)
        self.cli("stalled", now=last + 7 * HOUR)
        self.assertEqual(len(self.velocity_questions()), 1,
                         json.dumps(self.questions(), indent=2))
        # ⚠ THE WHOLE TICK IS NOISIER THAN THIS LANE, AND THE FIRST VERSION OF
        # THIS ASSERTION DID NOT KNOW IT: the same board also raises a driverless
        # alarm per Mission, so tick 1 pushes three notifications. What this lane
        # owes is that IT pushes exactly one, ever.
        pushed = [line for line in self.notifications.read_text().splitlines()
                  if "Progress has dropped" in line]
        self.assertEqual(len(pushed), 1, self.notifications.read_text())
        self.assertIn("NEEDS YOU", self.card(first))

    def verify_board_under_merge_policy_merge(self):
        """One Mission at `verify` under `merge_policy: merge`: the driverless
        lane skips `verify`, and under `merge` the run merges itself so a Mission
        SITTING there is work the run owes itself and explains nothing. So the
        velocity gate is the ONLY question this board can produce, which is what
        makes it the right board for asking what one question does to `next`."""
        self.job["workOrder"]["merge_policy"] = "merge"
        self.persist()
        self.mission("m-core", stage="verify")
        self.advances("m-core", [START + 600 * n for n in range(1, 7)])
        return START + 600 * 6

    def test_a_measured_drop_does_not_park_the_run(self):
        """⛔ THE STALL DETECTOR CREATED THE STALL IT DETECTED (S467 fix round 1,
        F1). `ech.sh:run_wide_question_exists` treats ANY open `--mission -`
        question as a PREFLIGHT STOP and makes `next` print "NOTHING ELSE IS
        OFFERED" instead of "ALSO RUNNABLE". This gate is run-wide BY NATURE
        (`finding()` returns `mission: "-"`, because a progress measurement
        belongs to no milestone), so a MEASURED DROP converted `next` — the one
        surface a seat reads for its next move — into a halt for exactly as long
        as the captain was asleep, and the run could not clear it without him.
        Measured on identical boards with only this question differing: HEAD
        printed `NEXT: verify-gate m-core`; the gate turned that into
        `answer-pending` plus a stop, with the verify gate demoted to plan line
        two and the seat told not to drive past it. The way-out text was false as
        well: there is no preflight for a velocity drop."""
        last = self.verify_board_under_merge_policy_merge()
        self.cli("stalled", now=last + 5 * HOUR)
        self.assertEqual(len(self.velocity_questions()), 1,
                         json.dumps(self.questions(), indent=2))
        self.assertEqual(self.questions().keys(), self.velocity_questions().keys(),
                         "this board was chosen because the velocity gate is the only "
                         "question it can raise:\n" + json.dumps(self.questions(), indent=2))
        self.clear_the_beat(last + 5 * HOUR + 30)
        out = self.cli("next", "--all", now=last + 5 * HOUR + 60).stdout
        self.assertIn("NEXT: answer-pending", out, out)
        self.assertIn("ALSO RUNNABLE: verify-gate m-core", out,
                      "A MEASURED DROP PARKED THE RUN:\n" + out)
        self.assertNotIn("NOTHING ELSE IS OFFERED", out, out)
        self.assertNotIn("preflight", out, out)

    def test_a_genuine_run_wide_preflight_stop_still_parks_the_run(self):
        """⛔ THE CONTROL GOES BOTH WAYS, AND THIS IS THE OTHER WAY. The exclusion
        above is narrow by one predicate (`velocity.is_velocity_question`); every
        other run-wide question is still a preflight stop and must still park
        everything — including when it is open ALONGSIDE a velocity gate, which
        is the case a one-sided fix would get wrong."""
        last = self.verify_board_under_merge_policy_merge()
        self.cli("stalled", now=last + 5 * HOUR)
        self.assertEqual(len(self.velocity_questions()), 1, self.questions())
        self.question("qp", "-", what="PREFLIGHT: no git remote is configured.")
        self.clear_the_beat(last + 5 * HOUR + 30)
        out = self.cli("next", "--all", now=last + 5 * HOUR + 60).stdout
        self.assertIn("NOTHING ELSE IS OFFERED", out,
                      "a real preflight stop stopped parking the run:\n" + out)
        self.assertNotIn("ALSO RUNNABLE", out, out)

    def test_the_velocity_gate_does_not_double_ping_the_liveness_alarm(self):
        """⛔ THE DOUBLE-PING WAS REAL, ON TICK 1 (S467 fix round 1, F3).
        `blocking()`'s docstring claimed that keeping this question inside `gated`
        is what stops the run-wide "no workers alive and no gate set" alarm
        double-pinging him about the same quiet. It was FALSE on the first tick,
        because `gated` was computed BEFORE velocity appended to `result`:
        measured on this very board, HEAD raised 1 question and pushed 1 notify
        and the gate made it 2 and 2, same quiet, same tick, both run-wide.
        HOLOGRAM-COMMAND-MODE § 9 is an interrupt budget and this row has already
        reintroduced a double-ping once tonight."""
        last = self.verify_board_under_merge_policy_merge()
        result = self.cli("stalled", now=last + 5 * HOUR)
        self.assertEqual(len(self.questions()), 1,
                         "two questions about one quiet on one tick:\n"
                         + json.dumps(self.questions(), indent=2))
        pushes = self.notifications.read_text().strip().splitlines()
        self.assertEqual(len(pushes), 1, self.notifications.read_text())
        self.assertIn("Progress has dropped", pushes[0])
        self.assertIn("NEEDS YOU", self.card(result))

    def test_a_healthy_run_raises_nothing_at_all(self):
        """⛔ THE MUST-NOT-FIRE CONTROL, THROUGH THE REAL VERB. A healthy run must
        produce ZERO questions from this lane."""
        self.healthy_board()
        self.mission("m-wing", stage="implement", chunk="wing")
        self.cli("stalled", now=START + 600 * 7)
        self.assertEqual(self.velocity_questions(), {},
                         json.dumps(self.questions(), indent=2))

    def test_the_velocity_gate_does_not_blind_the_driverless_alarm(self):
        """⛔ MEASURED BEFORE THE GATE WAS WIRED, AND IT DECIDED THE DESIGN. The
        driverless lane suppresses itself when ANY run-wide question is open: on
        a one-Mission board it reported `no live driver and no gate` with no
        questions and NOTHING AT ALL with one open run-wide question. So a
        run-wide velocity gate would have blinded the stall detector for every
        Mission for the rest of the run — the session written to measure stalls
        hiding them. `stalled-alarms.blocking()` is what stops that, and this is
        its proof: the driverless question must still be raised on the tick AFTER
        the velocity gate is standing."""
        last = self.stalled_board()
        self.cli("stalled", now=last + 5 * HOUR)
        self.assertEqual(len(self.velocity_questions()), 1, self.questions())
        before = {row["id"] for row in self.driverless_questions()}
        self.late_mission(last + 5 * HOUR)
        self.cli("stalled", now=last + 6 * HOUR)
        fresh = [row for row in self.driverless_questions()
                 if row["id"] not in before]
        self.assertEqual([row["mission"] for row in fresh], ["m-late"],
                         "the standing velocity gate silenced the driverless alarm "
                         "for a Mission filed after it:\n"
                         + json.dumps(self.questions(), indent=2))

    def test_a_ruled_stall_is_not_re_raised(self):
        """Once he has answered it, it is his ruling — the same suppression the
        delegate-blocked lane uses."""
        last = self.stalled_board()
        self.cli("stalled", now=last + 5 * HOUR)
        qid = list(self.velocity_questions())[0]
        self.cli("answered", qid, "known; the long ticket is expected",
                 now=last + 5 * HOUR + 60)
        self.cli("stalled", now=last + 8 * HOUR)
        self.assertEqual(len(self.velocity_questions()), 1,
                         json.dumps(self.questions(), indent=2))

    def test_a_ruled_stall_re_raises_once_it_has_doubled(self):
        """⛔ MEASURED EVERY TICK, REPORTED ONCE — INSTANCE EIGHT, IN E1's EXACT
        SCENARIO (S467 fix round 1, F2). Drivers ALIVE, nothing advancing: the one
        case this file claims it uniquely covers. The captain answers the question
        once, WHICH THE GATE'S OWN `command` FIELD TELLS HIM TO DO, and `ruled()`
        plus arm A's frozen last-advance clock then kept it silent for ever.
        Replayed on this tree: `drop` at T+2h, +3h, +6h, +12h and +20h with the
        open-question set EMPTY at every one, and nothing else speaking — the
        driverless lane skipped because the drivers were live, the run-wide
        liveness lane suppressed because `live` was non-empty. Nineteen hours of a
        correctly measured drop with zero captain-facing output, inside the
        session written to stop exactly that.

        A ruling still holds for the stall AS RULED. What it no longer does is
        hold for a stall that has DOUBLED past the arm's own firing point."""
        last = self.stalled_board()
        self.drivers_alive("m-core", "m-wing")
        self.cli("stalled", now=last + 1 * HOUR)
        self.assertEqual(self.driverless_questions(), [],
                         "the drivers are live; this must be the velocity lane alone")
        first = list(self.velocity_questions())
        self.assertEqual(len(first), 1, json.dumps(self.questions(), indent=2))
        self.cli("answered", first[0], "noted", now=last + 1 * HOUR + 60)
        # SAME BAND, A LATER TICK: his ruling holds and he is not pushed again.
        self.cli("stalled", now=last + 1 * HOUR + 1800)
        self.assertEqual(len(self.velocity_questions()), 1,
                         "a ruled stall was re-raised inside the band he ruled on:\n"
                         + json.dumps(self.questions(), indent=2))
        # DOUBLED: a materially deeper fact, and he hears about it.
        self.cli("stalled", now=last + 2 * HOUR)
        self.assertEqual(len(self.velocity_questions()), 2,
                         "a ruling froze the detector on a stall that then doubled:\n"
                         + json.dumps(self.questions(), indent=2))
        pushed = [line for line in self.notifications.read_text().splitlines()
                  if "Progress has dropped" in line]
        self.assertEqual(len(pushed), 2, self.notifications.read_text())

    def test_an_unanswered_stall_never_piles_up_a_second_question(self):
        """⚠ THE OTHER SIDE OF THE ESCALATION, AND § 9's INTERRUPT BUDGET. A band
        is opened only for a ruling he has already made. While a question about
        THIS stall is still unanswered, nineteen hours of ticks add nothing — one
        voice, one card."""
        last = self.stalled_board()
        self.drivers_alive("m-core", "m-wing")
        for hours in (1, 2, 3, 6, 12, 20):
            self.cli("stalled", now=last + hours * HOUR)
        self.assertEqual(len(self.velocity_questions()), 1,
                         json.dumps(self.questions(), indent=2))
        pushed = [line for line in self.notifications.read_text().splitlines()
                  if "Progress has dropped" in line]
        self.assertEqual(len(pushed), 1, self.notifications.read_text())

    def test_two_stalls_a_day_apart_on_the_same_minute_are_two_questions(self):
        """⛔ `ruled()` COLLIDED ACROSS DAYS, AND IT WAS ONE CHARACTER (S467 fix
        round 1, F4). `clock_text` carried no date, so a stall whose last advance
        was 04:33 UTC — raised and RULED — silently suppressed the next stall
        whose last advance fell at 04:33 UTC exactly 24h later: byte-identical
        `what`, `ruled()` matched, `velocity` read `drop` and the open-question
        set was EMPTY. Last-advance times cluster on ten-minute and hourly
        cadences, so this is nowhere near one-in-1440, and this row's exit test is
        explicitly a long run."""
        last = self.stalled_board()
        self.drivers_alive("m-core", "m-wing")
        self.cli("stalled", now=last + 1 * HOUR)
        first = list(self.velocity_questions())[0]
        self.cli("answered", first, "noted", now=last + 1 * HOUR + 60)
        day = 24 * HOUR
        self.advances("m-core", [last + day - 600 * (6 - n) for n in range(1, 7)])
        self.cli("stalled", now=last + day + 1 * HOUR)
        raised = self.velocity_questions()
        self.assertEqual(len(raised), 2,
                         "a stall one day later, on the same wall-clock minute, was "
                         "silently ruled by yesterday's ruling:\n"
                         + json.dumps(self.questions(), indent=2))
        clocks = {row["what"].split("since ")[1].split(",")[0].split(".")[0]
                  for row in raised.values()}
        self.assertEqual(len(clocks), 2, clocks)

    def test_a_completion_claim_dated_after_now_does_not_explain_the_quiet(self):
        """⛔ THE SUPPRESSORS READ state.json's CLAIMS — THE FILE THIS MODULE
        REFUSES FOR ADVANCES (S467 fix round 1, F5). The justification for reading
        them at all is written out in `explanations()`; the direction that BIT is
        closed here. Measured on the UNREWOUND S449 rig at T+8h: four Missions
        claiming `completedAt` at T+20h narrowed `unfinished` to the two
        question-held ones, `everyone_held` went true and a real stall read
        `explained`. `recorded_advances` already refuses an event dated after
        `now`; a completion claim gets the same treatment, for the same reason."""
        last = self.stalled_board()
        self.question("q-core", "m-core")
        self.question("q-wing", "m-wing")
        held = self.velocity(last + 5 * HOUR)
        self.assertEqual(self.verdict(held), "explained", held)
        self.mission("m-ahead", stage="done", chunk="ahead",
                     completedAt=last + 50 * HOUR)
        report = self.velocity(last + 5 * HOUR)
        self.assertEqual(self.verdict(report), "drop", report)
        self.assertIn("dated AFTER the moment being measured",
                      " ".join(self.explained(report, "awaiting-human")), report)

    def test_a_completion_nothing_in_the_record_shows_for_is_named_as_a_claim(self):
        """⚠ AND WHAT IS STILL ONLY A CLAIM IS PRINTED AS ONE. A Mission counted
        finished on `stage: done` alone, with no `mission_done` or `merged` event
        in the record, is named on the report whether or not it suppressed
        anything — a fact this function measured and did not report would be
        instance eight of this row's class."""
        last = self.stalled_board()
        self.mission("m-claim", stage="done", chunk="claim", completedAt=last)
        detail = " ".join(self.explained(self.velocity(last + 5 * HOUR),
                                        "awaiting-human"))
        self.assertIn("counted finished on state.json's CLAIM alone", detail)
        self.assertIn("m-claim", detail)

    def test_a_knob_that_would_fire_on_a_healthy_run_is_refused(self):
        """⛔ THE KNOBS WERE A WEAPON (S467 fix round 1, F1). Measured:
        `LCARS_ECH_VELOCITY_SUSTAIN=0` raised `drop` on a perfectly healthy run
        with ZERO silence — and with F1's park, one environment variable stopped
        an entire run. The docstring's own asymmetry (a knob on a detector may
        only make it QUIETER) was written about `FLOOR` and never enforced on
        `SUSTAIN`. A ratio below one fires before a single expected advance has
        been missed, which is not a sustained drop by any reading of the word."""
        last = self.healthy_board()
        self.mission("m-wing", stage="implement", chunk="wing")
        env = self.env(last)
        env["LCARS_ECH_VELOCITY_SUSTAIN"] = "0"
        result = subprocess.run(
            [sys.executable, str(self.product / "skills/lcars-eeh/velocity.py"),
             "--root", str(self.root), "--now", str(last), "report"],
            cwd=self.repo, env=env, capture_output=True, text=True, timeout=180)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("must be at least 1", result.stderr)
        # QUIETER IS STILL HIS BUSINESS, and still works.
        env["LCARS_ECH_VELOCITY_SUSTAIN"] = "999999"
        quiet = subprocess.run(
            [sys.executable, str(self.product / "skills/lcars-eeh/velocity.py"),
             "--root", str(self.root), "--now", str(last + 20 * HOUR), "report"],
            cwd=self.repo, env=env, capture_output=True, text=True, timeout=180)
        self.assertEqual(quiet.returncode, 0, quiet.stderr)
        self.assertEqual(self.verdict(quiet.stdout), "steady", quiet.stdout)

    def test_the_detector_writes_nothing_anywhere(self):
        """A detector with a ledger is a target waiting to happen. There is
        nothing on disk for a later component to start optimising against."""
        last = self.stalled_board()

        def snapshot():
            return {str(path): (path.stat().st_size, path.stat().st_mtime_ns)
                    for path in sorted(self.repo.rglob("*")) if path.is_file()}

        before = snapshot()
        self.velocity(last + 5 * HOUR)
        self.velocity(last + 6 * HOUR, command="finding")
        self.assertEqual(before, snapshot())

    def test_the_verb_is_read_only_and_repeatable(self):
        """`lcars-ech velocity` is the human read. Two calls on an unchanged
        board at the same clock are identical, because nothing is carried."""
        last = self.stalled_board()
        first = self.cli("velocity", now=last + 5 * HOUR).stdout
        second = self.cli("velocity", now=last + 5 * HOUR).stdout
        self.assertEqual(first, second)
        self.assertEqual(self.verdict(first), "drop", first)
        self.assertEqual(self.velocity_questions(), {},
                         "the read-only verb raised a question")

    def test_steady_produces_no_finding_output_whatsoever(self):
        """THERE IS NO REWARD TO WIN. A steady run and a run with no history at
        all produce byte-identical nothing on the gate path, so no caller can
        ever be handed a rate to optimise."""
        self.healthy_board()
        self.mission("m-wing", stage="implement", chunk="wing")
        steady = self.velocity(START + 600 * 7, command="finding")
        self.assertEqual(steady, "")

    # =======================================================================
    # THE S449 CAPSTONE RIG — a recorded 20-hour run, replayed
    # =======================================================================
    def rig(self):
        if not (RIG / "repo/.git/lcars/autopilot.json").is_file():
            self.skipTest(f"the S449 capstone rig is not on disk at {RIG}")
        copy = self.base / "s449"
        shutil.copytree(RIG / "repo", copy)
        return copy / ".git/lcars"

    def rewind_to(self, root, now):
        """Put the rig's board back to a moment INSIDE its recorded run, using
        only the rig's own recorded data.

        ⚠ WHAT IT CHANGES AND WHY, so nobody has to guess what was faked. A
        Mission whose `completedAt` is later than `now` had not finished at
        `now`, so its claim goes back to the last stage the RECORD says it
        started by then and `completedAt` is dropped; a question raised after
        `now` had not been asked, and one answered after `now` was still open.
        Nothing else is touched.

        ⚠ AND IT DELIBERATELY DOES NOT TRUNCATE `events.jsonl`, unlike S466's
        rewind, because this detector already refuses to read an event dated
        after `now` (`recorded_advances`) — truncating as well would hide a
        failure of that filter rather than reproduce a window. The rig's events
        all fall before T+3h anyway.
        """
        job = json.loads((root / "autopilot.json").read_text())
        for qid, question in list((job.get("questions") or {}).items()):
            if (question.get("raisedAt") or 0) > now:
                del job["questions"][qid]
            elif question.get("answeredAt") and question["answeredAt"] > now:
                question.pop("answeredAt")
                question.pop("answer", None)
        still_open = sorted((q for q in job["questions"].values() if not q.get("answeredAt")),
                            key=lambda q: (q.get("raisedAt") or 0, q.get("id") or ""))
        job["pending"] = dict(still_open[0]) if still_open else {}
        (root / "autopilot.json").write_text(json.dumps(job, indent=2) + "\n")
        for path in sorted((root / "missions").glob("*/state.json")):
            state = json.loads(path.read_text())
            if (state.get("completedAt") or 0) <= now:
                continue
            state.pop("completedAt", None)
            stage = None
            events = path.with_name("events.jsonl")
            if events.is_file():
                for line in events.read_text().splitlines():
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if row.get("type") == "stage_start" and (row.get("ts") or 0) <= now:
                        stage = row.get("stage")
            if stage:
                state["stage"] = stage
            path.write_text(json.dumps(state, indent=2) + "\n")

    def test_s449_the_healthy_stretch_is_silent(self):
        """⛔ HALF ONE OF THE DECLARED PROOF SURFACE. The rig's first three hours
        record advances every 15–40 minutes. At three separate points inside that
        stretch the detector must say STEADY — and must say it from the
        measurement, not merely because something suppressed it."""
        for offset in (90 * 60, 150 * 60, 190 * 60):
            with self.subTest(offset=offset):
                root = self.rig()
                self.rewind_to(root, RIG_START + offset)
                report = self.velocity(RIG_START + offset, root=root)
                self.assertEqual(self.verdict(report), "steady", report)
                self.assertEqual(self.measured(report, "stopped")[0], "steady", report)
                shutil.rmtree(root.parent.parent)

    def test_s449_the_stall_window_raises_a_gate(self):
        """⛔ HALF TWO, AND THE HEADLINE. The rig records its last advance at
        T+2h20m and then nothing for seventeen hours while `m-wing`, `m-solo` and
        `m-delegate` sit at `implement`. The detector must fire inside that
        window and name what it measured."""
        root = self.rig()
        self.rewind_to(root, RIG_START + 8 * HOUR)
        report = self.velocity(RIG_START + 8 * HOUR, root=root)
        self.assertEqual(self.verdict(report), "drop", report)
        stopped = " ".join(self.measured(report, "stopped"))
        self.assertIn("08:20 UTC", stopped)
        self.assertIn("one every 20m over the last 6", stopped)
        self.assertEqual(self.explained(report, "awaiting-human")[0],
                         "does not suppress", report)

    def test_s449_the_gate_is_first_raised_an_hour_after_the_last_advance(self):
        """⛔ THE LATENCY, MEASURED RATHER THAN CLAIMED. A gate's worth depends on
        when it arrives, and an unmeasured "it fires promptly" would be a guess.
        Bisected on the rig: the first tick that fires is at T+3h20m, one hour
        after the last recorded advance at T+2h20m — which is the earliest arm A
        itself allows (three intervals of 20m), so nothing downstream of the
        detection rule adds delay."""
        for offset, expected in ((3 * HOUR + 15 * 60, "steady"),
                                 (3 * HOUR + 25 * 60, "drop")):
            with self.subTest(offset=offset):
                root = self.rig()
                self.rewind_to(root, RIG_START + offset)
                report = self.velocity(RIG_START + offset, root=root)
                self.assertEqual(self.verdict(report), expected, report)
                shutil.rmtree(root.parent.parent)

    def test_s449_the_recorded_end_state_is_explained_not_gated(self):
        """The rig's END state: every other Mission at `done`, `m-ghost` holding
        q5 and `m-longtitle-control` holding q6. Nothing is advancing and nothing
        should be asked — the quiet is fully explained by its own ledger.
        ⚠ AND IT IS ALSO WHERE THIS DETECTOR IS BLINDEST: those completions exist
        only as `completedAt`, so it cannot see them as advances at all."""
        root = self.rig()
        report = self.velocity(RIG_START + 20 * HOUR, root=root)
        self.assertEqual(self.verdict(report), "explained", report)
        self.assertEqual(self.explained(report, "awaiting-human")[0], "suppresses", report)

    def test_an_out_of_job_mission_no_longer_masks_a_stalled_run(self):
        """⛔ THE BLIND SPOT WAS MUCH WIDER THAN IT WAS DECLARED TO BE (S467 fix
        round 1, F6). It was declared as "an out-of-job MISSION masks a stalled
        run" and measured as: scope `[core]`, every in-job Mission idle, one
        foreign Mission advancing on the same disk — verdict `steady`, ZERO
        questions, nothing anywhere saying the run had stopped. A claim that
        NARROWS what this file will call progress cannot inflate throughput; a
        claim that widens it, can, and did. So the advances are read from the
        Missions the board BINDS to a chunk in scope — and the excluded ones are
        counted and printed rather than discarded."""
        last = self.stalled_board()
        outside = self.root / "missions/m-outside"
        outside.mkdir(parents=True)
        (outside / "state.json").write_text(json.dumps(
            {"id": "m-outside", "title": "outside", "stage": "implement"}) + "\n")
        for n in range(1, 40):
            self.event("m-outside", last + 600 * n, "ticket_green")
        report = self.velocity(last + 5 * HOUR)
        self.assertEqual(self.verdict(report), "drop", report)
        self.assertEqual(self.measured(report, "out-of-job")[0], "30", report)
        self.assertIn("m-outside", " ".join(self.measured(report, "out-of-job")), report)

    def test_the_commit_count_is_read_from_the_refs_this_run_records(self):
        """⛔ NINETEEN COMMITS ON AN UNRELATED BRANCH TURNED A FIVE-HOUR TOTAL
        STALL INTO `steady` (S467 fix round 1, F6), because `git log --all` sees
        every branch in the repository — another worktree, a sibling run, the
        captain's own hand-commits. There are three worktrees off one repository
        on this machine. The refs are now the ones the RUN records as its own,
        and — because the boundary must be MEASURED and not declared — the report
        names them."""
        self.mission("m-core", stage="implement", branch="lcars/m-core")
        for n in range(1, 4):
            self.commit(START + 600 * n, name=f"m{n}")
        self.git("checkout", "-q", "-b", "lcars/m-core")
        for n in range(4, 7):
            self.commit(START + 600 * n, name=f"b{n}")
        self.git("checkout", "-q", "-b", "someone-elses-work", "main")
        for n in range(1, 14):
            self.commit(START + 100 * n, name=f"x{n}")
        report = self.velocity(START + 600 * 6 + 60)
        row = " ".join(self.measured(report, "commits"))
        self.assertEqual(self.measured(report, "commits")[0], "6", report)
        self.assertIn("lcars/m-core", row)
        self.assertIn("main", row)
        self.assertNotIn("someone-elses-work", row)

    def test_a_board_with_no_config_file_still_measures(self):
        """⚠ ABSENT IS NOT CORRUPT (`work-order.py:318`, S444). Resolving the main
        branch reads `config.json`, and `read()` raises on a missing file — so a
        legacy or degraded board with no config would have hard-errored this
        detector on EVERY heartbeat tick. It falls back to the same local-branch
        order `done-line` uses instead, and the refs it read are on the report."""
        self.mission("m-core", stage="implement")
        for n in range(1, 7):
            self.commit(START + 600 * n, name=f"f{n}")
        (self.root / "config.json").unlink()
        report = self.velocity(START + 600 * 6 + 60)
        self.assertEqual(self.measured(report, "commits")[0], "6", report)
        self.assertIn("main", " ".join(self.measured(report, "commits")), report)

    def test_commits_this_run_cannot_claim_leave_the_count_UNMEASURED(self):
        """The other half of F6, and the safe direction for a guess: when the run
        names no ref that exists, the commit count is UNMEASURED rather than read
        off somebody else's branch. Unmeasured can only make this detector
        LOUDER, never quieter."""
        last = self.stalled_board()
        self.git("checkout", "-q", "-b", "someone-elses-work")
        for n in range(1, 20):
            self.commit(last + 900 * n, name=f"unrelated{n}")
        report = self.velocity(last + 5 * HOUR)
        self.assertEqual(self.verdict(report), "drop", report)
        self.assertEqual(self.measured(report, "commits")[0], "unmeasured", report)

    # =======================================================================
    # SETTINGS — a knob that lies is how a detector gets switched off quietly
    # =======================================================================
    def test_a_malformed_knob_is_refused_not_ignored(self):
        last = self.stalled_board()
        env = self.env(last + 5 * HOUR)
        env["LCARS_ECH_VELOCITY_SUSTAIN"] = "soon"
        result = subprocess.run(
            [sys.executable, str(self.product / "skills/lcars-eeh/velocity.py"),
             "--root", str(self.root), "--now", str(last + 5 * HOUR), "report"],
            cwd=self.repo, env=env, capture_output=True, text=True, timeout=180)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("LCARS_ECH_VELOCITY_SUSTAIN", result.stderr)

    def test_the_report_says_which_settings_were_overridden(self):
        last = self.stalled_board()
        env = self.env(last + 5 * HOUR)
        env["LCARS_ECH_VELOCITY_FLOOR"] = "86400"
        result = subprocess.run(
            [sys.executable, str(self.product / "skills/lcars-eeh/velocity.py"),
             "--root", str(self.root), "--now", str(last + 5 * HOUR), "report"],
            cwd=self.repo, env=env, capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.verdict(result.stdout), "steady", result.stdout)
        floor = [row for row in self.section(result.stdout, "SETTINGS")
                 if row.startswith("LCARS_ECH_VELOCITY_FLOOR")]
        self.assertEqual(len(floor), 1, result.stdout)
        self.assertEqual(floor[0].split("\t")[1], "set", floor[0])

    # =======================================================================
    # ABLATION — EVERY GUARD IS PROVEN ABLE TO FAIL
    # (named `zzz_` so they run last and never leave an ablated copy in play)
    # =======================================================================
    def test_zzz_ablating_arm_a_reddens_the_stall_control(self):
        """→ test_a_sustained_stop_against_the_runs_own_rhythm_is_a_drop"""
        last = self.stalled_board()
        self.assertEqual(self.verdict(self.velocity(last + 3 * 600 + 1)), "drop")
        self.use_product("skills/lcars-eeh/velocity.py",
                         "    if silence >= floor and ratio >= sustain:",
                         "    if False and silence >= floor and ratio >= sustain:")
        self.assertEqual(self.verdict(self.velocity(last + 3 * 600 + 1)), "steady",
                         "ABLATION DID NOT BITE — arm A cannot fail, so it proves nothing")

    def test_zzz_ablating_the_floor_reddens_the_chatty_run_control(self):
        """→ test_a_chatty_runs_short_quiet_does_not_fire"""
        self.mission("m-core", stage="implement")
        self.advances("m-core", [START + 30 * n for n in range(1, 7)])
        self.mission("m-wing", stage="implement", chunk="wing")
        self.use_product("skills/lcars-eeh/velocity.py",
                         "    if silence >= floor and ratio >= sustain:",
                         "    if silence >= 0 and ratio >= sustain:")
        self.assertEqual(self.verdict(self.velocity(START + 30 * 6 + 600)), "drop",
                         "ABLATION DID NOT BITE — the floor holds nothing")

    def test_zzz_ablating_arm_b_reddens_the_trickle_control(self):
        """→ test_a_run_that_slowed_to_a_trickle_raises_a_gate"""
        self.mission("m-core", stage="implement")
        fast = [START + 600 * n for n in range(1, 8)]
        slow = [fast[-1] + HOUR * n for n in range(1, 7)]
        self.advances("m-core", fast + slow)
        self.mission("m-wing", stage="implement", chunk="wing")
        self.use_product(
            "skills/lcars-eeh/velocity.py",
            "    state = VERDICT_DROP if ratio >= sustain else VERDICT_STEADY",
            "    state = VERDICT_STEADY")
        self.assertEqual(self.verdict(self.velocity(slow[-1] + 600)), "steady",
                         "ABLATION DID NOT BITE — arm B cannot fail")

    def test_zzz_ablating_the_human_gate_explanation_reddens_its_control(self):
        """→ test_a_run_entirely_waiting_on_the_captain_does_not_fire"""
        last = self.healthy_board()
        self.save("missions/m-core/state.json",
                  {"id": "m-core", "title": "m-core", "stage": "verify",
                   "created": START, "stageStartedAt": last})
        self.mission("m-wing", stage="implement", chunk="wing")
        self.question("q1", "m-wing", what="Widen scope or park?", raised=last)
        self.use_product(
            "skills/lcars-eeh/velocity.py",
            "    everyone_held = bool(unfinished) and len(held) == len(unfinished)",
            "    everyone_held = False")
        self.assertEqual(self.verdict(self.velocity(last + 5 * HOUR)), "drop",
                         "ABLATION DID NOT BITE — the human-gate explanation "
                         "suppresses nothing")

    def test_zzz_ablating_the_in_flight_explanation_reddens_the_long_ticket_control(self):
        """→ test_a_single_long_ticket_does_not_fire"""
        self.mission("m-core", stage="implement")
        self.event("m-core", START, "stage_start")
        self.advances("m-core", [START + 600 * n for n in range(1, 7)])
        self.event("m-core", START + 600 * 6, "stage_done")
        self.mission("m-long", stage="implement", chunk="long")
        self.event("m-long", START + 600 * 6, "stage_start")
        self.use_product(
            "skills/lcars-eeh/velocity.py",
            '    return {"code": "stage-within-rhythm", "suppresses": bool(within) and all(within),',
            '    return {"code": "stage-within-rhythm", "suppresses": False,')
        self.assertEqual(self.verdict(self.velocity(START + 600 * 6 + HOUR)), "drop",
                         "ABLATION DID NOT BITE — the in-flight explanation "
                         "suppresses nothing")

    def test_zzz_ablating_the_start_exclusion_reddens_the_starts_control(self):
        """→ test_starts_are_not_advances"""
        self.mission("m-core", stage="implement")
        self.advances("m-core", [START + 600 * n for n in range(1, 7)])
        self.mission("m-busy", stage="implement", chunk="busy")
        last = START + 600 * 6
        for n in range(1, 40):
            self.event("m-busy", last + 60 * n, "ticket_attempt")
        self.use_product(
            "skills/lcars-eeh/velocity.py",
            '    "merged": "work landed on the integration branch",',
            '    "merged": "work landed on the integration branch",\n'
            '    "ticket_attempt": "ABLATED",')
        report = self.velocity(last + 3 * 600 + 1)
        self.assertEqual(self.verdict(report), "steady",
                         "ABLATION DID NOT BITE — counting attempts changes nothing")

    def test_zzz_ablating_the_commit_source_reddens_the_commit_control(self):
        """→ test_real_commits_count_as_advances"""
        self.mission("m-core", stage="implement")
        for n in range(1, 7):
            self.commit(START + 600 * n, name=f"f{n}")
        self.use_product("skills/lcars-eeh/velocity.py",
                         "        if started <= at <= now:",
                         "        if False:")
        report = self.velocity(START + 600 * 6 + 60)
        self.assertEqual(self.measured(report, "commits")[0], "0",
                         "ABLATION DID NOT BITE — commits were never being read")

    def test_zzz_ablating_the_delivery_reddens_the_arrival_control(self):
        """⛔ THE DELIVERY ITSELF, PROVEN LOAD-BEARING.
        → test_a_drop_arrives_on_the_needs_you_card

        Remove the one `result.append` that carries the finding and the SAME
        detector still composes the same correct answer while nothing ever
        reaches the captain — which is exactly the defect S465 paid a tester
        cycle for, and the reason this suite asserts arrival and not
        composition."""
        last = self.stalled_board()
        self.use_product(
            "skills/lcars-eeh/stalled-alarms.py",
            "        result.append(velocity_record)",
            "        _ = (velocity_record)")
        self.assertEqual(self.verdict(self.velocity(last + 5 * HOUR)), "drop",
                         "the ablated copy cannot even measure; this proves nothing")
        self.cli("stalled", now=last + 5 * HOUR)
        self.assertEqual(self.velocity_questions(), {},
                         "ABLATION DID NOT BITE — the question arrived without the "
                         "line that carries it, so the arrival test proves nothing")

    def test_zzz_ablating_the_blocking_exclusion_blinds_the_driverless_alarm(self):
        """⛔ → test_the_velocity_gate_does_not_blind_the_driverless_alarm

        With `blocking()` treating the velocity gate as an ordinary human gate,
        the driverless alarm goes silent for every Mission for the rest of the
        run. That is the measured hazard, reproduced on demand."""
        last = self.stalled_board()
        self.use_product(
            "skills/lcars-eeh/stalled-alarms.py",
            '    return not VELOCITY["is_velocity_question"](question)',
            "    return True")
        self.cli("stalled", now=last + 5 * HOUR)
        self.assertEqual(len(self.velocity_questions()), 1, self.questions())
        before = {row["id"] for row in self.driverless_questions()}
        self.late_mission(last + 5 * HOUR)
        self.cli("stalled", now=last + 6 * HOUR)
        fresh = [row for row in self.driverless_questions()
                 if row["id"] not in before]
        self.assertEqual(fresh, [],
                         "ABLATION DID NOT BITE — the exclusion in `blocking()` is "
                         "not what keeps the driverless alarm alive")

    def test_zzz_ablating_the_merge_policy_coupling_reddens_the_verify_control(self):
        """→ test_a_mission_parked_at_verify_under_merge_policy_merge_does_not_explain_quiet"""
        last = self.healthy_board()
        self.job["workOrder"]["merge_policy"] = "merge"
        self.persist()
        self.save("missions/m-core/state.json",
                  {"id": "m-core", "title": "m-core", "stage": "verify",
                   "created": START, "stageStartedAt": last})
        self.use_product(
            "skills/lcars-eeh/velocity.py",
            '    held_stages = ("verify", "paused") if policy == "wait" else ("paused",)',
            '    held_stages = ("verify", "paused")')
        self.assertEqual(self.verdict(self.velocity(last + 5 * HOUR)), "explained",
                         "ABLATION DID NOT BITE — the merge_policy coupling decides "
                         "nothing")

    def test_zzz_ablating_the_degraded_board_fallback_reddens_its_control(self):
        """→ test_a_board_with_no_recorded_scope_still_measures_and_says_it_degraded"""
        last = self.stalled_board()
        del self.job["scope"]
        self.persist()
        self.use_product("skills/lcars-eeh/velocity.py",
                         "        return records(Path(root), job), \"\"",
                         "        return records(Path(root), job), \"\"\n"
                         "    except KeyboardInterrupt:")
        self.velocity(last + 5 * HOUR, expect=1)

    def test_zzz_ablating_the_window_widening_reddens_the_burst_control(self):
        """→ test_a_burst_filling_the_window_with_one_timestamp_still_measures"""
        self.mission("m-core", stage="implement")
        self.advances("m-core", [START + 600, START + 1200])
        self.advances("m-core", [START + 1800] * 8)
        self.mission("m-wing", stage="implement", chunk="wing")
        self.use_product(
            "skills/lcars-eeh/velocity.py",
            "        for size in range(WINDOW + 1, len(advances) + 1):",
            "        for size in range(WINDOW + 1, WINDOW + 1):")
        self.assertEqual(self.verdict(self.velocity(START + 1800 + 4 * HOUR)),
                         "unmeasured",
                         "ABLATION DID NOT BITE — the widening does nothing")

    # ---- S467 fix round 1: one ablation per finding, each naming what it reds --

    def test_zzz_ablating_the_run_wide_exclusion_parks_the_run(self):
        """⛔ → test_a_measured_drop_does_not_park_the_run

        Put the velocity gate back among the preflight stops and `next` goes
        straight back to "NOTHING ELSE IS OFFERED" — the detector creating the
        stall it detects, on demand."""
        last = self.verify_board_under_merge_policy_merge()
        self.use_product("skills/lcars-eeh/ech.sh",
                         "                  and not is_measurement(q)",
                         "                  and True")
        self.cli("stalled", now=last + 5 * HOUR)
        self.assertEqual(len(self.velocity_questions()), 1, self.questions())
        self.clear_the_beat(last + 5 * HOUR + 30)
        out = self.cli("next", "--all", now=last + 5 * HOUR + 60).stdout
        self.assertIn("NOTHING ELSE IS OFFERED", out,
                      "ABLATION DID NOT BITE — the exclusion in "
                      "`run_wide_question_exists` is not what keeps the run moving:\n"
                      + out)

    def test_zzz_ablating_the_knob_floor_fires_on_a_healthy_run(self):
        """⛔ → test_a_knob_that_would_fire_on_a_healthy_run_is_refused"""
        last = self.healthy_board()
        self.mission("m-wing", stage="implement", chunk="wing")
        self.use_product("skills/lcars-eeh/velocity.py",
                         "    if value < minimum:", "    if False:")
        env = self.env(last)
        env["LCARS_ECH_VELOCITY_SUSTAIN"] = "0"
        env["LCARS_ECH_VELOCITY_FLOOR"] = "0"
        result = subprocess.run(
            [sys.executable, str(self.product / "skills/lcars-eeh/velocity.py"),
             "--root", str(self.root), "--now", str(last), "report"],
            cwd=self.repo, env=env, capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.verdict(result.stdout), "drop",
                         "ABLATION DID NOT BITE — the minimum on SUSTAIN is not what "
                         "keeps a healthy run quiet:\n" + result.stdout)

    def test_zzz_ablating_the_escalation_band_freezes_a_ruled_stall(self):
        """⛔ → test_a_ruled_stall_re_raises_once_it_has_doubled"""
        last = self.stalled_board()
        self.drivers_alive("m-core", "m-wing")
        self.use_product("skills/lcars-eeh/velocity.py",
                         "    if trigger <= 0:", "    if True:")
        self.cli("stalled", now=last + 1 * HOUR)
        first = list(self.velocity_questions())
        self.assertEqual(len(first), 1, self.questions())
        self.cli("answered", first[0], "noted", now=last + 1 * HOUR + 60)
        self.cli("stalled", now=last + 2 * HOUR)
        self.cli("stalled", now=last + 20 * HOUR)
        self.assertEqual(len(self.velocity_questions()), 1,
                         "ABLATION DID NOT BITE — the band is not what re-raises a "
                         "ruled stall:\n" + json.dumps(self.questions(), indent=2))

    def test_zzz_ablating_the_gated_recompute_double_pings(self):
        """⛔ → test_the_velocity_gate_does_not_double_ping_the_liveness_alarm"""
        last = self.verify_board_under_merge_policy_merge()
        self.use_product(
            "skills/lcars-eeh/stalled-alarms.py",
            "    gated = questions or result or velocity_record is not None or any(",
            "    gated = questions or result or any(")
        self.cli("stalled", now=last + 5 * HOUR)
        self.assertEqual(len(self.questions()), 2,
                         "ABLATION DID NOT BITE — `gated` seeing the velocity record "
                         "is not what stops the double-ping:\n"
                         + json.dumps(self.questions(), indent=2))

    def test_zzz_ablating_the_date_in_the_clock_collides_across_days(self):
        """⛔ → test_two_stalls_a_day_apart_on_the_same_minute_are_two_questions"""
        last = self.stalled_board()
        self.drivers_alive("m-core", "m-wing")
        self.use_product("skills/lcars-eeh/velocity.py",
                         '.strftime("%Y-%m-%d %H:%M UTC")', '.strftime("%H:%M UTC")')
        self.cli("stalled", now=last + 1 * HOUR)
        first = list(self.velocity_questions())[0]
        self.cli("answered", first, "noted", now=last + 1 * HOUR + 60)
        day = 24 * HOUR
        self.advances("m-core", [last + day - 600 * (6 - n) for n in range(1, 7)])
        self.cli("stalled", now=last + day + 1 * HOUR)
        self.assertEqual(len(self.velocity_questions()), 1,
                         "ABLATION DID NOT BITE — the date is not what separates two "
                         "stalls a day apart:\n" + json.dumps(self.questions(), indent=2))

    def test_zzz_ablating_the_future_completion_guard_reddens_its_control(self):
        """⛔ → test_a_completion_claim_dated_after_now_does_not_explain_the_quiet"""
        last = self.stalled_board()
        self.question("q-core", "m-core")
        self.question("q-wing", "m-wing")
        self.mission("m-ahead", stage="done", chunk="ahead",
                     completedAt=last + 50 * HOUR)
        self.use_product("skills/lcars-eeh/velocity.py",
                         '        if stage == "done" and not future:',
                         '        if stage == "done":')
        report = self.velocity(last + 5 * HOUR)
        self.assertEqual(self.verdict(report), "explained",
                         "ABLATION DID NOT BITE — refusing a completion claim dated "
                         "after `now` decides nothing:\n" + report)

    def test_zzz_ablating_the_unevidenced_claim_disclosure_hides_it(self):
        """⛔ → test_a_completion_nothing_in_the_record_shows_for_is_named_as_a_claim"""
        last = self.stalled_board()
        self.mission("m-claim", stage="done", chunk="claim", completedAt=last)
        self.use_product("skills/lcars-eeh/velocity.py",
                         "    if unevidenced:", "    if False:")
        detail = " ".join(self.explained(self.velocity(last + 5 * HOUR),
                                        "awaiting-human"))
        self.assertNotIn("CLAIM alone", detail,
                         "ABLATION DID NOT BITE — something else prints the claim")

    def test_zzz_ablating_the_in_job_advance_filter_masks_the_stall_again(self):
        """⛔ → test_an_out_of_job_mission_no_longer_masks_a_stalled_run"""
        last = self.stalled_board()
        outside = self.root / "missions/m-outside"
        outside.mkdir(parents=True)
        (outside / "state.json").write_text(json.dumps(
            {"id": "m-outside", "title": "outside", "stage": "implement"}) + "\n")
        for n in range(1, 40):
            self.event("m-outside", last + 600 * n, "ticket_green")
        self.use_product("skills/lcars-eeh/velocity.py",
                         "        if in_job(record):\n            advances.extend(mine)",
                         "        if True:\n            advances.extend(mine)")
        report = self.velocity(last + 5 * HOUR)
        self.assertEqual(self.verdict(report), "steady",
                         "ABLATION DID NOT BITE — board membership is not what "
                         "excludes somebody else's throughput:\n" + report)

    def test_zzz_ablating_the_ref_narrowing_counts_a_foreign_branch(self):
        """⛔ → test_the_commit_count_is_read_from_the_refs_this_run_records"""
        self.mission("m-core", stage="implement", branch="lcars/m-core")
        for n in range(1, 4):
            self.commit(START + 600 * n, name=f"m{n}")
        self.git("checkout", "-q", "-b", "lcars/m-core")
        for n in range(4, 7):
            self.commit(START + 600 * n, name=f"b{n}")
        self.git("checkout", "-q", "-b", "someone-elses-work", "main")
        for n in range(1, 14):
            self.commit(START + 100 * n, name=f"x{n}")
        self.use_product("skills/lcars-eeh/velocity.py",
                         '"--format=%ct", *refs, "--")',
                         '"--format=%ct", "--all", "--")')
        report = self.velocity(START + 600 * 6 + 60)
        self.assertEqual(self.measured(report, "commits")[0], "19",
                         "ABLATION DID NOT BITE — the ref list is not what keeps "
                         "another branch's commits out:\n" + report)

    def test_zzz_ablating_the_unmeasured_commit_flag_reports_a_false_zero(self):
        """⛔ → test_a_repository_with_no_commits_says_UNMEASURED_and_not_zero"""
        self.mission("m-core", stage="implement")
        self.advances("m-core", [START + 600 * n for n in range(1, 7)])
        self.use_product("skills/lcars-eeh/velocity.py",
                         '"gitRefs": git_refs, "commitsMeasured": bool(git_refs),',
                         '"gitRefs": git_refs, "commitsMeasured": True,')
        report = self.velocity(START + 600 * 7)
        self.assertEqual(self.measured(report, "commits")[0], "0",
                         "ABLATION DID NOT BITE — the flag is not what tells a "
                         "measurement apart from a zero:\n" + report)

    def test_zzz_ablating_the_absent_config_guard_hard_errors_the_tick(self):
        """⛔ → test_a_board_with_no_config_file_still_measures"""
        self.mission("m-core", stage="implement")
        for n in range(1, 7):
            self.commit(START + 600 * n, name=f"f{n}")
        (self.root / "config.json").unlink()
        self.use_product(
            "skills/lcars-eeh/velocity.py",
            '    configured = read(path).get("mainBranch") if path.is_file() else None',
            '    configured = read(path).get("mainBranch")')
        self.velocity(START + 600 * 6 + 60, expect=1)

    def test_zzz_the_declared_proof_surface_must_have_been_exercised(self):
        """⛔ A SUITE THAT GREENS WITH ITS WHOLE PROOF SURFACE SKIPPED IS THIS
        ROW'S CENTRAL FAILURE IN MINIATURE (S467 fix round 1, F7).

        MEASURED: with HOME not the captain's, this suite reported
        `Ran 55 tests ... OK (skipped=7)` — both halves of the declared proof
        surface, the headline, the latency bisection and the END state all
        skipped, and it still said OK. An absence of evidence is a RED by this
        row's own rule, so the absence is now a FAILURE and not a quiet skip.
        It is deliberately the LAST thing this suite says, so the refusal is what
        a reader sees above the summary line rather than something buried in a
        skip list.

        ⚠ THIS GUARD CANNOT BE ABLATED THE WAY THE OTHERS CAN: it has no product
        line behind it, it IS the assertion. What stands in for an ablation is
        the measurement above — pointing `LCARS_S449_RIG` at a directory with no
        rig in it turns this suite from `OK (skipped=7)` into a named refusal."""
        if (RIG / "repo/.git/lcars/autopilot.json").is_file():
            return
        self.fail(
            "⛔ REFUSED: THE DECLARED PROOF SURFACE WAS NOT EXERCISED.\n"
            f"The S449 capstone rig is not on disk at {RIG}, so every one of\n"
            "  test_s449_the_healthy_stretch_is_silent          (half one)\n"
            "  test_s449_the_stall_window_raises_a_gate         (half two, the headline)\n"
            "  test_s449_the_gate_is_first_raised_an_hour_after_the_last_advance\n"
            "  test_s449_the_recorded_end_state_is_explained_not_gated\n"
            "SKIPPED. This suite's green says nothing about the only recorded\n"
            "long-horizon run this project owns. Supply the rig (it lives in\n"
            "lcars-dev, by the captain's 2026-09-25 ruling that rigs stay out of\n"
            "this repo) or point LCARS_S449_RIG at it, and run again.")

    def test_zzz_no_strays(self):
        """The process ledger, asserted rather than asserted-about: this suite
        spawns no long-lived children, and nothing it ran reached a worker, a
        forge or a real clock. `assert_no_external_calls` runs after every single
        test; this one states the obligation in one place."""
        self.healthy_board()
        self.cli("stalled", now=START + 600 * 7)
        self.assertFalse(self.external.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
