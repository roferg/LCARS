"""S464 — DONE MEANS SOMEBODY LOOKED.

THE FAULT, in the captain's own words: *"I asked it a simple question — have you
been validating and taking pictures and including that in the reports? And the
answer was no. Nothing, not the sub-ECHs or the main ECH, was actually opening
up the product and trying it to file bugs."*

THE GOLD BAR WAS NOT IGNORED — IT WAS UNENFORCED. His work order already said
`report.pictures: true`; his done-line already named observable behaviour.
Nothing in the factory read either one. So this suite does not test whether an
agent can be asked harder. It tests FILES.

THE ROW'S DEFINING RULE GOVERNS EVERY ASSERTION HERE, and it is from the
research, not from taste: among incomplete agent runs, 52.8% explicitly claimed
completion and a further 27.5% left the gap undisclosed. YOU CANNOT ASK AN
AGENT WHETHER IT CHECKED. Evidence is a file on disk with a checkable shape,
keyed to the thing it claims to prove — never a sentence saying it happened.
And the inverse: AN ABSENCE OF EVIDENCE IS A RED, NOT A PASS.

THE PROOF SURFACE IS A REAL DISPOSABLE PRODUCT WITH A REAL PLANTED DEFECT THAT
IS REACHABLE ONLY BY DRIVING IT. `notes.py` keeps notes in a file. Its `list`
drops the newest note — but only across a RESTART, because the bug is in the
reload path and not the add path. Every unit-level check of `add` passes. The
defect appears if, and only if, something adds a note, exits, starts again and
looks. That is the shape of the bug nobody was finding.

AND THE DRIVER IS REAL. `drive.py` runs the product as a subprocess, captures
its actual stdout, compares each step's `expect` against what it `observed`,
and writes a genuine PNG per declared viewport whose pixels are derived from
the bytes the product actually printed. It decides each clause's verdict from
its own observations. So a `pass` against the defective product cannot be
produced honestly — and the ablations below prove a DISHONEST one is refused by
shape anyway, which is the half that matters, because an honest driver is
exactly what cannot be assumed.

CONTROLS RUN BOTH WAYS AND THE SECOND MATTERS MOST (the session's own
instruction): a product that genuinely satisfies every clause must PASS WITH
ITS EVIDENCE PRESENT, and a chunk whose evidence is DELETED AFTER THE FACT must
go RED.

AND THE BAR IS NOT ZERO BUGS. The captain: *"I'm fine with there being bugs;
the goal is not zero bugs."* So `bugs` is asserted to be a CHEAP, FIRST-CLASS
outcome: it needs the same evidence a pass needs and no more, it does NOT
require the broken `file-bug` verb to have succeeded, and an unverified filing
is accepted WITH A NAMED WARNING rather than refused.

NO NETWORK, NO ENGINE, NO REAL CLOCK. Every engine binary is pinned at a stub
that exits 99 if anything reaches for it; `~/Library/LaunchAgents` is redirected
and the real clocks are snapshotted and re-compared at the end of the module.

===========================================================================
S473 — THE EXIT REQUIREMENT IS UNFORGETTABLE, AND THE METHOD IS THE ECH'S
===========================================================================

THE CAPTAIN'S RULING, 2026-12-26: *"All I want is: hey, you didn't forget to
measure that. That is an exit requirement… I'm scared about adding any level of
rigidity where it's like you need to measure this by pixels… just prove to me
that this works. If you can bring enough evidence to convince me that this
works, I believe you — IF I CAN LOOK AT IT."* He built a rule-enforcer called
Number One and it was a disaster. HIS FAULT IS OMISSION, NOT FABRICATION.

So twelve prescriptive refusals are gone and this suite now asserts the
OPPOSITE of what it used to for each one — a shot of other dimensions, a shot
at an undeclared viewport, a file whose header cannot be read and one picture
backing two clauses are all RECORDED AND SHOWN instead of refused (B1b, B2,
B3, B4, B11, F1, F2, H1, H2, K1-K4). THE MEASUREMENT IS KEPT AND STILL
PRINTED, because *"removing the grading must never become removing the
showing"*.

THE OBLIGATIONS ARE UNCHANGED AND ARE ASSERTED AS A BLOCK (K5, plus every A/B/
C/D/E/G/H test that was already here): a pass with no action recorded is
silence, a verdict with no artefact is refused, an absence of evidence is a
red, a failing clause records where the finding was routed.

AND THE MIXED RUN, WHICH HE RAISED HIMSELF (J1-J8): UI clauses and an API
clause under one work order with pictures on. The API clause reaches done on
its exercised action sequence alone; a UI clause with no declaration still
cannot; and `"this needs no picture"` is a RECORDED, VISIBLE DECISION — refused
when it leaves no receipt, and asserted to ARRIVE on the real verb readout and
on the HTML the captain reads later. TRUST WITH A RECEIPT, NOT A REFEREE.

===========================================================================
S481 — CHECKING THE WORK IS A REMINDER, NOT A GATE
===========================================================================

⛔ EVERY PARAGRAPH ABOVE DESCRIBES A GATE THAT NO LONGER EXISTS. It is kept as
the record of how this suite got here; what is TRUE NOW is only what follows.

THE CAPTAIN'S RULING, 2026-12-28: *"The issue wasn't that when it checked it
wasn't thoroughly checking it and finding bugs and filing them. IT FORGOT."* The
ECH drove an empty repo with no test system, pure logic and a live API before
`done-line.py` existed at all. A mandatory certification record cures the wrong
failure -- and it could not be satisfied unattended, because there is no recorder
verb, so an agent had to hand-author the record certifying its own work.

SO 78 TESTS WERE DELETED AND 8 WERE ADDED, and the deletions are the point. Gone
with the machinery they measured: the whole picture-obligation lifecycle (E), the
per-clause `visualSurface` declaration (J), the per-clause `owned` declaration
(L), the `owns-none` verdict and both routes (M, O), the clause->chunk mapping
(N), the `policy`/`reconcile` re-check (H4-H7), and the individual refusals for
a missing clause, a missing verdict, a missing or unread screenshot, a malformed
action sequence, a silent pass and a stale digest (A4-A6b, B1, B5-B10, B12, C2,
C4, C7, D9, F1, F6, G5, G6, K5).

WHAT `NotAGateAReminder` ASSERTS IS THE OPPOSITE OF WHAT THEY DID. An ABSENT or
PARTIAL record reaches done and merges and the report says NOBODY CHECKED; a
chunk with no visual surface needs no declaration, no reason and no route; a run
where somebody DID check is unchanged; an `observe` claiming an unreadable image
is STILL refused; and the reminder arrives at EVERY stage transition and on the
beat -- MEASURED BY DRIVING A MULTI-STAGE MISSION AND COUNTING DELIVERIES, never
by reading the source, because "the reminder exists in the code" was true on
2026-12-27 while the run forgot anyway. The cadence is ABLATED out of a
disposable copy of the real driver and the long run loses it.
"""
import contextlib
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib

import clock_safety


SOURCE = Path(__file__).resolve().parents[2]
ECH = SOURCE / "skills/lcars-eeh/ech.sh"
DL = runpy.run_path(str(SOURCE / "skills/lcars-eeh/done-line.py"))
PUBLISH = runpy.run_path(str(SOURCE / "skills/lcars-standup/publish.py"))
CLOCK = runpy.run_path(str(SOURCE / "skills/lcars-eeh/standup-clock.py"))

START = int(datetime(2026, 12, 25, 6, 0, 0, tzinfo=timezone.utc).timestamp())
CADENCE = "30 minutes"
CADENCE_SECONDS = 1800
VIEWPORTS = [{"name": "phone", "width": 390, "height": 844},
             {"name": "desktop", "width": 1280, "height": 800}]
DONE_LINE = ("Create a note and reload it offline. "
             "The list shows every note after a restart.")
MISSION = "m-notes"
BRANCH = "lcars/notes-001"

# S473 — THE SUITE'S OWN DECLARED PROOF SURFACE, AS A LEDGER AND NOT A BELIEF.
#
# ROW 63's RULE, PAID FOR BY S467: a suite that greens WITHOUT exercising the
# thing it was written to prove is worthless, and `OK (skipped=7)` is how that
# looks from the outside. So each proof-surface fact is RECORDED BY THE TEST
# THAT ESTABLISHED IT, and `ProofSurface` below refuses to be green unless all
# of them are on the ledger — NAMING the ones that are not.
PROOF_SURFACE = set()


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def setUpModule():
    # ~/Library/LaunchAgents is READ-ONLY here and the crontab is never written;
    # this brackets the module so the report can say REAL CLOCKS UNCHANGED from
    # a measurement and not from a belief.
    clock_safety.guard_real_clocks()


# ===========================================================================
# THE DISPOSABLE PRODUCT, AND THE DRIVER THAT ACTUALLY DRIVES IT
# ===========================================================================

NOTES_PRODUCT = '''#!/usr/bin/env python3
"""A disposable note keeper. The defect lives in `load`, not in `add`."""
import json, pathlib, sys

STORE = pathlib.Path(sys.argv[1])


def load():
    if not STORE.exists():
        return []
    rows = json.loads(STORE.read_text())
    %(SLICE)s
    return rows


def main(argv):
    verb = argv[0]
    if verb == "add":
        # `add` re-reads the RAW file, never `load`, which is why the defect is
        # invisible to everything except a restart that reloads and looks.
        rows = json.loads(STORE.read_text()) if STORE.exists() else []
        rows.append(argv[1])
        STORE.write_text(json.dumps(rows))
        print("added: %%s" %% argv[1])
        print("notes: %%d" %% len(rows))
        return 0
    if verb == "list":
        rows = load()
        print("notes: %%d" %% len(rows))
        for row in rows:
            print("- %%s" %% row)
        return 0
    print("unknown verb", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[2:]))
'''

# THE PLANTED DEFECT: an off-by-one in the RELOAD path that only bites with two
# or more notes. So:
#   one note,  add then list  -> correct, every time
#   two notes, add            -> correct ("notes: 2"); `add` reads the raw file
#   two notes, list           -> WRONG ("notes: 1"); a fresh process reloads
# Nothing short of adding a second note, exiting, starting again and LOOKING can
# see it — which is the exact shape of the bug nobody was finding.
DEFECT = "if len(rows) > 1: rows = rows[:-1]"
FIXED = "pass"


def png(width, height, seed):
    """A real PNG of exactly these pixel dimensions, keyed to the product's bytes.

    NOT A PLACEHOLDER. The gate reads the IHDR header, so a fixture that faked
    the bytes would be testing a different thing than the product does; and the
    pixels are derived from what the product actually printed, so two different
    observations cannot produce the same picture.
    """
    tint = zlib.crc32(seed.encode("utf-8")) & 0xFFFFFF
    row = bytes([0]) + bytes([(tint >> 16) & 0xFF, (tint >> 8) & 0xFF,
                              tint & 0xFF]) * width
    raw = row * height

    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


class Driver:
    """Drives the real product and emits the per-clause record from what it saw.

    This is the rig's model of an agent LOOKING HONESTLY. It never decides a
    verdict from intent: each step states `expect` before it runs, records
    `observed` from the subprocess's real stdout, and a clause is `pass` only
    if every one of its steps matched. That is why the defective product cannot
    yield a green record here, and why the fixed one can.
    """

    def __init__(self, product, workdir, evidence, viewports):
        self.product = Path(product)
        self.workdir = Path(workdir)
        self.evidence = Path(evidence)
        self.viewports = viewports
        self.evidence.mkdir(parents=True, exist_ok=True)

    def run(self, *argv):
        store = self.workdir / "notes.json"
        done = subprocess.run(
            ["python3", str(self.product), str(store), *argv],
            capture_output=True, text=True, cwd=self.workdir)
        return (done.stdout or "") + (done.stderr or "")

    def clause(self, record, cid, steps):
        """Drive one clause's steps, shoot it, and write the verdict it earned."""
        row = next(r for r in record["clauses"] if r["id"] == cid)
        actions, ok = [], True
        for number, (argv, expect) in enumerate(steps, 1):
            observed = self.run(*argv).strip()
            matched = expect in observed
            ok = ok and matched
            actions.append({"clause": cid, "step": number,
                            "action": "notes.py " + " ".join(argv),
                            "expect": expect,
                            "observed": observed.replace("\n", " | ")})
        row["actions"] = actions
        row["verdict"] = "pass" if ok else "fail"
        seed = cid + "::" + "::".join(a["observed"] for a in actions)
        shots = []
        for view in self.viewports:
            name = self.evidence / f"{cid}-{view['name']}.png"
            name.write_bytes(png(view["width"], view["height"], seed))
            shots.append({"viewport": view["name"], "path": name.name,
                          "observation": f"{view['name']}: " + actions[-1]["observed"]})
        row["screenshots"] = shots
        return row


class Fixture(unittest.TestCase):
    """Shared equipment only — no tests of its own, so nothing runs three times."""

    maxDiff = None

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="s464-done-line-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "product"
        self.repo.mkdir()
        self.git("init", "-qb", "main")
        self.git("config", "user.email", "rig@example.invalid")
        self.git("config", "user.name", "S464 rig")
        (self.repo / "README.md").write_text("disposable\n")
        self.git("add", "README.md")
        self.git("commit", "-qm", "base")
        # THE MISSION'S BRANCH CARRIES A COMMIT MAIN DOES NOT HAVE, because that
        # is what "not landed" means and the rig must not model it by accident.
        # A branch with nothing unmerged on it genuinely IS landed —
        # `merge-base --is-ancestor` says so and it is right — so a fixture that
        # branched and never committed would have measured the merged channel
        # while believing it measured the other one.
        self.git("checkout", "-qb", BRANCH)
        (self.repo / "notes.py").write_text("the chunk's own work\n")
        self.git("add", "notes.py")
        self.git("commit", "-qm", "the chunk")
        self.git("checkout", "-q", "main")

        self.data = self.repo / ".git/lcars"
        self.missions = self.data / "missions"
        self.missions.mkdir(parents=True)
        self.save(self.data / "config.json",
                  {"standup": "file", "testCommand": "true", "engine": "claude",
                   "workerBin": "claude", "numberOne": False, "mainBranch": "main"})
        self.write_run()
        self.write_mission()

        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.deny = self.bin / "deny-engine"
        self.deny.write_text("#!/bin/sh\necho 'ENGINE INVOCATION FORBIDDEN' >&2\nexit 99\n")
        self.deny.chmod(0o755)
        # ONE checklist item, so the existing target/control machinery is
        # exercised for real without this suite having to fill in the product's
        # whole cli checklist. The done-line record is what is under test.
        self.checklist = self.root / "live-check"
        self.checklist.mkdir()
        (self.checklist / "cli.md").write_text(
            "# cli\n\n### 1. Run the product's own entrypoint\n\nOpen it and look.\n")
        (self.checklist / "README.md").write_text("two readers, one file\n")

        clean = {k: v for k, v in os.environ.items()
                 if not k.startswith(("LCARS_", "CLAUDE", "COPILOT_"))}
        self.home = self.root / "home"
        self.home.mkdir()
        self.env = dict(
            clean, HOME=str(self.home), PATH=f"{self.bin}:{os.environ['PATH']}",
            LCARS_ECH_CWD=str(self.repo), LCARS_SELF_CMD="lcars-ech",
            LCARS_WORKER_BIN=str(self.deny), LCARS_COPILOT_BIN=str(self.deny),
            LCARS_CLAUDE_BIN=str(self.deny),
            LCARS_LIVE_CHECK_DIR=str(self.checklist),
            LCARS_LAUNCHAGENTS_DIR=str(self.root / "redirected-agents"),
            LCARS_NOTIFY="true", LCARS_VERSION_CHECK="0",
            LCARS_NOW=iso(START), PYTHONDONTWRITEBYTECODE="1")

        self.evidence = self.missions / MISSION / "live-check"
        self.work = self.root / "drive"
        self.work.mkdir()
        # THE RIG'S OWN CLOCK, IN THIS PROCESS TOO. The module functions called
        # directly here stamp rows through S458's `publish.stamp`, which reads
        # LCARS_NOW — and the subprocesses already get it from self.env. Without
        # it the in-process rows would be stamped on the wall clock while every
        # assertion asked about a simulated one, their age would come out
        # negative and AN UNSATISFIED LOOK COULD NEVER AGE OUT. That is S458's
        # own fix-round-1 defect, and the rig would have hidden it.
        previous = os.environ.get("LCARS_NOW")
        os.environ["LCARS_NOW"] = iso(START)
        self.addCleanup(lambda: os.environ.__setitem__("LCARS_NOW", previous)
                        if previous is not None
                        else os.environ.pop("LCARS_NOW", None))

    # -- fixtures ---------------------------------------------------------

    def git(self, *argv):
        return subprocess.run(["git", "-C", str(self.repo), *argv],
                              capture_output=True, text=True, check=True)

    @staticmethod
    def save(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n")

    def read(self, relative):
        return json.loads((self.data / relative).read_text())

    def write_run(self, *, pictures=True, viewports=VIEWPORTS, done=DONE_LINE,
                  ended=False, clauses=None, cadence=CADENCE,
                  chunks=None, missions=None):
        # S479 — `chunks` and `missions` DEFAULT TO EXACTLY WHAT THIS FIXTURE
        # ALWAYS WROTE, so every test above is byte-identical. A multi-chunk run
        # overrides both: the chunk list is what `clause_owner` validates a
        # declared owner against, and the missions map is the recorded bridge
        # from a chunk id to the Mission filed for it.
        report = {"destination": "file", "required": True, "pictures": pictures}
        if viewports is not None:
            report["viewports"] = viewports
        done_when = {"text": done, "source": "product.md#acceptance"}
        if clauses is not None:
            done_when["clauses"] = clauses
        order = {"id": "wo-s464", "schema": "lcars-work-order-v1",
                 "merge_policy": "wait", "ceiling_policy": "ask",
                 "fields": {"slice": "done means somebody looked", "cadence": cadence,
                            "chunks": (chunks if chunks is not None else
                                       [{"id": "M0", "title": "notes",
                                         "depends_on": []}]),
                            "report": report, "done_when": done_when}}
        if ended:
            order["endedAt"] = iso(START + 3600)
        rows = missions if missions is not None else {"M0": {"id": MISSION}}
        self.save(self.data / "autopilot.json", {
            "startedAt": START, "cadence": cadence, "engine": "claude",
            "scope": list(rows), "missions": rows,
            "drivers": {}, "delegates": {}, "questions": {},
            "report": report, "workOrder": order})

    def write_mission(self, stage="verify", mid=MISSION, branch=BRANCH, **extra):
        self.save(self.missions / mid / "state.json",
                  {"id": mid, "title": "notes", "type": "feature", "stage": stage,
                   "branch": branch, "stageStartedAt": iso(START),
                   "created": iso(START), **extra})

    def product(self, defect=DEFECT):
        path = self.root / f"notes-{'broken' if defect != FIXED else 'fixed'}.py"
        path.write_text(NOTES_PRODUCT % {"SLICE": defect})
        return path

    def run_record(self):
        return self.read("autopilot.json")

    def prepare(self):
        return DL["prepare"](self.run_record(), MISSION, self.evidence, BRANCH, "verify")

    def verify(self, verdict, **kwargs):
        options = dict(repo=self.repo, missions=self.missions, branch=BRANCH,
                       stage="verify", main="main")
        options.update(kwargs)
        return DL["verify"](self.run_record(), MISSION, self.evidence, verdict,
                            **options)

    def record_on_disk(self):
        return json.loads((self.evidence / "done-line.json").read_text())

    def write_record(self, record):
        (self.evidence / "done-line.json").write_text(json.dumps(record, indent=2))

    def drive(self, defect=DEFECT, workdir=None):
        """Prepare, drive the real product, and leave a filled record on disk.

        EVERY CALL GETS A FRESH STORE. The product keeps its notes in a file, so
        a second drive against the same directory starts from two notes and the
        steps' `expect` values no longer describe the run — which silently turned
        a clean clause into a failing one and cost a debugging round.
        """
        self.runs = getattr(self, "runs", 0) + 1
        record = self.prepare()
        driver = Driver(self.product(defect),
                        workdir or (self.work / f"run{self.runs}"),
                        self.evidence, VIEWPORTS)
        driver.workdir.mkdir(parents=True, exist_ok=True)
        driver.clause(record, "d1", [(("add", "milk"), "added: milk"),
                                     (("list",), "- milk")])
        driver.clause(record, "d2", [(("add", "bread"), "notes: 2"),
                                     (("list",), "notes: 2")])
        self.write_record(record)
        return record

    def route(self, record, cid, channel, **extra):
        finding = self.evidence / f"{cid}-bug-prd.md"
        finding.write_text(f"# {cid} fails\n\nReload drops the newest note.\n")
        row = next(r for r in record["clauses"] if r["id"] == cid)
        row["routing"] = {"channel": channel, "evidence": finding.name, **extra}
        self.write_record(record)
        return record

    # -- the two command surfaces -----------------------------------------

    def cli(self, *argv, now=None, caller=None):
        env = dict(self.env)
        if now is not None:
            env["LCARS_NOW"] = iso(now)
        if caller:
            env["LCARS_ECH_AS"] = caller
        return subprocess.run(["bash", str(ECH), *[str(a) for a in argv]],
                              capture_output=True, text=True, env=env, cwd=self.repo)

    def plan_kinds(self, now=None):
        result = self.cli("next", "--all", now=now)
        kinds = []
        for line in result.stdout.splitlines():
            # `PLAN (in order):` numbers its rows: "  1. pictures-due — ...".
            stripped = re.sub(r"^\s*\d+\.\s*", "", line).strip()
            for kind in ("pictures-due", "report-due", "progress-beat", "verify-gate",
                         "answer-pending", "drive", "land", "wait"):
                if stripped.startswith(kind + " ") or stripped == kind:
                    kinds.append(kind)
                    break
        return kinds, result


# ===========================================================================
# A. THE DONE-LINE BECOMES ENUMERABLE
# ===========================================================================

class Enumerable(Fixture):
    """A1-A6. A blob cannot carry a verdict; each clause gets an id and a digest."""

    def test_A1_the_done_line_enumerates_into_identified_clauses(self):
        line = DL["done_line"](self.run_record())
        self.assertEqual([c["id"] for c in line["clauses"]], ["d1", "d2"])
        self.assertEqual(line["clauses"][0]["text"],
                         "Create a note and reload it offline.")
        self.assertEqual(line["clauses"][1]["text"],
                         "The list shows every note after a restart.")
        # The digest is the load-bearing half: it is what makes an edited clause
        # a red instead of a silently-still-green one.
        self.assertNotEqual(line["clauses"][0]["digest"], line["clauses"][1]["digest"])
        self.assertEqual(line["clauses"][0]["digest"],
                         DL["digest"]("Create a note and reload it offline."))

    def test_A2_a_captains_own_enumeration_keeps_his_own_ids(self):
        self.write_run(clauses=[{"id": "frame", "text": "the frame holds"},
                                {"id": "badge", "text": "the badge reads 3"}])
        line = DL["done_line"](self.run_record())
        self.assertEqual([c["id"] for c in line["clauses"]], ["frame", "badge"])

    def test_A3_an_absent_or_empty_done_line_refuses_by_name(self):
        for done in ("", "   "):
            with self.subTest(done=done):
                self.write_run(done=done)
                with self.assertRaises(DL["Refused"]) as caught:
                    DL["done_line"](self.run_record())
                self.assertIn("done_when.text", str(caught.exception))
        run = self.run_record()
        del run["workOrder"]["fields"]["done_when"]
        self.save(self.data / "autopilot.json", run)
        with self.assertRaises(DL["Refused"]) as caught:
            DL["done_line"](self.run_record())
        self.assertIn("no `done_when` object", str(caught.exception))






# ===========================================================================
# B. EVIDENCE CHECKABLE BY SHAPE — EVERY ARTEFACT CHECK, ABLATED
# ===========================================================================

class Shape(Fixture):
    """B1-B11. A verdict with no artefact is refused, by clause id."""

    def setUp(self):
        super().setUp()
        self.record = self.drive(FIXED)

    def shot(self, cid, viewport="phone"):
        row = next(r for r in self.record["clauses"] if r["id"] == cid)
        return next(s for s in row["screenshots"] if s["viewport"] == viewport)


    def test_B1b_S473_one_picture_at_one_viewport_satisfies_the_obligation(self):
        """THE OBLIGATION IS "SOMEBODY LOOKED", NOT "AT THESE PIXEL SIZES".

        S464 refused a pass unless every DECLARED viewport carried its own shot.
        That is the method, and the method is the ECH's: *"I'm scared about
        adding any level of rigidity where it's like you need to measure this by
        pixels… just prove to me that this works."* The declared viewports are
        still recorded and still printed; they no longer refuse.
        """
        row = next(r for r in self.record["clauses"] if r["id"] == "d1")
        row["screenshots"] = [s for s in row["screenshots"] if s["viewport"] != "desktop"]
        self.write_record(self.record)
        record, warnings = self.verify("pass")
        self.assertEqual(record["exercised"]["screenshots"], 3)
        self.assertEqual(warnings, [])

    def test_B2_S473_a_screenshot_of_other_dimensions_is_RECORDED_not_refused(self):
        """THE PIXEL GATE, REMOVED — AND THE MEASUREMENT KEPT AND SHOWN.

        *"Keep the measurement, keep printing it so the captain can see it,
        remove its power to refuse."* So the mismatch is still measured, still
        written to the record and still rendered; it just is not a verdict.
        """
        shot = self.shot("d1", "phone")
        (self.evidence / shot["path"]).write_bytes(png(1280, 800, "wrong viewport"))
        record, warnings = self.verify("pass")
        measured = next(s for s in record["clauses"][0]["screenshots"]
                        if s["viewport"] == "phone")["measured"]
        self.assertEqual((measured["width"], measured["height"]), (1280, 800))
        # THE RECORD SAYS SO OUT LOUD: the declared size is beside the measured
        # one, so a reader can see the disagreement the gate no longer judges.
        self.assertEqual(measured["declared"], "390x844")
        # S481 — `matchesDeclared` IS GONE AND THE TWO NUMBERS ARE NOT. The
        # verdict-shaped field was the last trace of the pixel gate: a reader
        # who can see `declared 390x844` beside `measured 1280x800` does not
        # need this module to score it for them, and a boolean named "matches"
        # is exactly how a measurement grows back into a grade.
        self.assertNotIn("matchesDeclared", measured)
        self.assertEqual(warnings, [])

    def test_B3_S473_the_measured_dimensions_are_recorded_and_never_graded(self):
        shot = self.shot("d1", "phone")
        path = self.evidence / shot["path"]
        # Retina, full-page and one-pixel-narrow: every one of them is now a
        # recorded measurement. The first three used to pass and the last used
        # to be refused; the difference was the prescription.
        for width, height in ((780, 1688), (390, 4000), (1170, 2532), (389, 844)):
            with self.subTest(size=(width, height)):
                path.write_bytes(png(width, height, "dpr"))
                record, _ = self.verify("pass")
                measured = next(s for s in record["clauses"][0]["screenshots"]
                                if s["viewport"] == "phone")["measured"]
                self.assertEqual((measured["width"], measured["height"]),
                                 (width, height))
                self.assertEqual(measured["declared"], "390x844")

    def test_B4_S473_a_file_whose_dimensions_cannot_be_read_is_recorded_not_refused(self):
        """A SCREEN RECORDING IS STILL EVIDENCE — THE FORM IS LEFT TO JUDGEMENT.

        The obligations that remain are the ones that matter: the file is
        named, it exists, it is not empty, and SOMEBODY SAID WHAT THEY SAW.
        Whether this module can parse its header is a measurement outcome, not
        a verdict — and a record with no `measured` block is precisely what
        `progress-beat.py:looked_lines` and `standup.py:clause_shot_lines`
        already say "dimensions not recorded" about.
        """
        shot = self.shot("d1", "phone")
        (self.evidence / shot["path"]).write_text("a screen recording, transcoded.\n")
        record, warnings = self.verify("pass")
        kept = next(s for s in record["clauses"][0]["screenshots"]
                    if s["viewport"] == "phone")
        self.assertNotIn("measured", kept)
        self.assertIn("not a PNG, JPEG, GIF or WEBP", kept["dimensions"])
        self.assertEqual(warnings, [])
        # FIX ROUND 1 — AND THE STORED SENTENCE IS NOT A FALSE ONE. This string
        # is kept ON THE RECORD, so it is read later, cold, by whoever reviews
        # the run. At HEAD it ended "a verdict backed by a file this module
        # cannot measure is a verdict backed by nothing" — which was true while
        # that was a refusal and became FALSE the moment this session started
        # recording the file instead. A wrong premise behind a right conclusion
        # is a defect this row has already corrected three times (S469's clock
        # guard, S471's growth claim, S472's protection claim); this is the
        # fourth and it is not being left.
        self.assertNotIn("backed by nothing", kept["dimensions"])
        self.assertIn("RECORDED AS UNMEASURED, not refused", kept["dimensions"])







    def test_B11_S473_a_screenshot_naming_an_undeclared_viewport_is_recorded(self):
        """A viewport nobody declared is a FACT ABOUT THE LOOK, not an offence.

        The ECH opened something the work order did not list. Refusing that
        told it how to look; recording it tells the captain what it did.
        """
        self.shot("d1", "phone")["viewport"] = "tablet"
        self.write_record(self.record)
        record, warnings = self.verify("pass")
        kept = next(s for s in record["clauses"][0]["screenshots"]
                    if s["viewport"] == "tablet")
        self.assertEqual((kept["measured"]["width"], kept["measured"]["height"]),
                         (390, 844))
        # Nothing was DECLARED under that name, and the record says that rather
        # than inventing a comparison.
        self.assertIsNone(kept["measured"]["declared"])
        self.assertEqual(warnings, [])



# ===========================================================================
# C. THE PLANTED DEFECT, END TO END, THROUGH THE REAL VERB
# ===========================================================================

class PlantedDefect(Fixture):
    """C1-C7. The chunk is refused until the defect is found, recorded and routed."""

    def test_C0_the_defect_is_reachable_ONLY_by_driving_the_product(self):
        """The rig's own premise, measured — not assumed."""
        broken = self.product(DEFECT)
        work = self.work / "premise"
        work.mkdir()
        driver = Driver(broken, work, self.evidence, VIEWPORTS)
        # The add path is correct, which is why every unit-level check passed.
        self.assertIn("notes: 1", driver.run("add", "milk"))
        self.assertIn("notes: 2", driver.run("add", "bread"))
        # Only a FRESH PROCESS that reloads and looks can see it.
        listing = driver.run("list")
        self.assertIn("notes: 1", listing)
        self.assertNotIn("- bread", listing)
        # And the same sequence against the fixed product is clean, so the
        # difference the suite measures is the defect and not the harness.
        fixed = Driver(self.product(FIXED), self.work / "premise-fixed",
                       self.evidence, VIEWPORTS)
        fixed.workdir.mkdir(parents=True)
        fixed.run("add", "milk")
        fixed.run("add", "bread")
        self.assertIn("- bread", fixed.run("list"))

    def test_C1_driving_the_defective_product_earns_a_failing_clause(self):
        record = self.drive(DEFECT)
        verdicts = {r["id"]: r["verdict"] for r in record["clauses"]}
        self.assertEqual(verdicts, {"d1": "pass", "d2": "fail"})
        failing = next(r for r in record["clauses"] if r["id"] == "d2")
        self.assertIn("notes: 1", failing["actions"][-1]["observed"])


    def test_C3_bugs_is_refused_until_the_finding_is_routed(self):
        record = self.drive(DEFECT)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs")
        self.assertIn("clause d2 routing", str(caught.exception))
        self.assertIn("a failing clause must record where the finding was routed",
                      str(caught.exception))
        # Routed down the channel its landed state dictates -> accepted.
        self.route(record, "d2", "logged-bug")
        accepted, warnings = self.verify("bugs")
        self.assertEqual(accepted["exercised"]["failing"], ["d2"])
        self.assertEqual(accepted["clauses"][1]["routing"]["channel"], "logged-bug")
        self.assertTrue(any("S469" in w for w in warnings), warnings)


    def test_C5_bugs_lands_through_the_real_verb_once_it_is_routed(self):
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.fill_checks()
        record = self.drive(DEFECT)
        self.route(record, "d2", "logged-bug")
        done = self.cli("live-check", "done", MISSION, "--verdict", "bugs")
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        self.assertEqual(self.run_record()["liveChecks"][MISSION]["verdict"], "bugs")
        self.assertEqual(
            self.run_record()["liveChecks"][MISSION]["doneLine"]["verdicts"],
            {"d1": "pass", "d2": "fail"})
        # S464 (4): IT SAYS WHAT IT EXERCISED.
        self.assertIn("EXERCISED: 2 done-line clause(s)", done.stdout)
        self.assertIn("drove d2.2 notes.py list", done.stdout)
        self.assertIn("routed logged-bug", done.stdout)
        # And the broken verb is named rather than discovered.
        self.assertIn("S469", done.stderr)

    # ---- the control that matters most ---------------------------------

    def test_C6_CONTROL_a_product_that_satisfies_every_clause_passes(self):
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.fill_checks()
        self.drive(FIXED)
        done = self.cli("live-check", "done", MISSION, "--verdict", "pass")
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        self.assertEqual(self.run_record()["liveChecks"][MISSION]["verdict"], "pass")
        exercised = self.run_record()["liveChecks"][MISSION]["doneLine"]
        self.assertEqual(exercised["verdicts"], {"d1": "pass", "d2": "pass"})
        self.assertEqual(exercised["screenshots"], 4)
        self.assertEqual(exercised["actions"], 4)
        self.assertEqual(exercised["viewports"],
                         ["phone 390x844", "desktop 1280x800"])
        self.assertEqual(exercised["viewportsSource"], "work order")
        self.assertEqual(done.stderr, "", done.stderr)
        # S481 — AND THE RUN SAYS NOTHING ABOUT NOBODY CHECKING, because
        # somebody did. The control runs BOTH ways: the banner must be absent
        # here exactly as loudly as it is present on an unchecked chunk.
        self.assertNotIn("NOBODY CHECKED", done.stdout)


    # ---- helpers for the end-to-end path ---------------------------------

    def fill_checks(self):
        """Satisfy the PRE-EXISTING target/control machinery, unchanged by S464."""
        path = self.evidence / "checks.json"
        rows = json.loads(path.read_text())
        for row in rows:
            for role in ("target", "control"):
                name = self.evidence / f"{row['id'].replace(':', '-')}-{role}.txt"
                name.write_text(f"{role} evidence for {row['id']}\n")
                row[role]["verdict"] = "pass" if role == "target" else "fail"
                row[role]["evidence"] = str(name)
                row[role]["observation"] = f"looked at the {role}"
            row["detector"] = "read the product's own stdout"
        path.write_text(json.dumps(rows, indent=2))

    def remove_worktrees(self):
        listed = subprocess.run(["git", "-C", str(self.repo), "worktree", "list",
                                 "--porcelain"], capture_output=True, text=True)
        for line in listed.stdout.splitlines():
            if line.startswith("worktree ") and line.split(" ", 1)[1] != str(self.repo):
                subprocess.run(["git", "-C", str(self.repo), "worktree", "remove",
                                "--force", line.split(" ", 1)[1]],
                               capture_output=True, text=True)


# ===========================================================================
# D. THE CAPTAIN'S ROUTING RULE — DECIDED BY THE LANDED STATE
# ===========================================================================

class Routing(Fixture):
    """D1-D8. The channel is decided by whether the work has landed, never by
    the agent's preference, and the decision is recorded with its evidence."""

    def land_the_branch(self):
        self.git("merge", "-q", BRANCH)

    def test_D1_not_merged_means_a_logged_bug_and_a_fresh_mission_is_refused(self):
        computed = DL["landed_state"](self.repo, BRANCH, "main", "verify")
        self.assertFalse(computed["landed"])
        self.assertEqual(computed["channel"], "logged-bug")
        record = self.drive(DEFECT)
        self.route(record, "d2", "bug-mission")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs")
        message = str(caught.exception)
        self.assertIn("you recorded 'bug-mission' and the landed state says "
                      "'logged-bug'", message)
        self.assertIn("NEVER BY THE AGENT'S PREFERENCE", message)

    def test_D2_merged_to_main_means_a_fresh_bug_mission_and_a_log_is_refused(self):
        self.land_the_branch()
        computed = DL["landed_state"](self.repo, BRANCH, "main", "done")
        self.assertTrue(computed["landed"])
        self.assertEqual(computed["channel"], "bug-mission")
        record = self.drive(DEFECT)
        self.route(record, "d2", "logged-bug")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs")
        self.assertIn("you recorded 'logged-bug' and the landed state says "
                      "'bug-mission'", str(caught.exception))
        self.route(record, "d2", "bug-mission")
        accepted, _ = self.verify("bugs")
        self.assertEqual(accepted["clauses"][1]["routing"]["channel"], "bug-mission")

    def test_D3_the_decision_is_recorded_with_the_evidence_that_produced_it(self):
        record = self.drive(DEFECT)
        self.route(record, "d2", "logged-bug")
        accepted, _ = self.verify("bugs")
        decided = accepted["clauses"][1]["routing"]["decidedBy"]
        self.assertIn("merge-base --is-ancestor", decided["command"])
        self.assertEqual(decided["exit"], 1)
        self.assertEqual((decided["branch"], decided["mainBranch"]), (BRANCH, "main"))
        self.assertEqual(decided["stage"], "verify")
        self.assertTrue(decided["branchHead"])
        self.assertIn("retested before anything lands", decided["rule"])
        self.assertTrue(Path(accepted["clauses"][1]["routing"]["evidence"]).is_file())

    def test_D4_a_logged_bug_not_linked_to_its_parent_is_refused(self):
        self.write_mission(stage="plan", mid="m-bug-1", branch=BRANCH,
                           parentMission="m-somebody-else")
        record = self.drive(DEFECT)
        self.route(record, "d2", "logged-bug", mission="m-bug-1")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs")
        self.assertIn("A LOGGED BUG THAT IS NOT LINKED TO ITS PARENT DOES NOT FOLD IN",
                      str(caught.exception))
        self.write_mission(stage="plan", mid="m-bug-1", branch=BRANCH,
                           parentMission=MISSION)
        accepted, warnings = self.verify("bugs")
        self.assertEqual(accepted["clauses"][1]["routing"]["filing"], "filed")
        self.assertEqual(warnings, [])

    def test_D5_a_routing_naming_a_mission_that_is_not_on_disk_is_refused(self):
        record = self.drive(DEFECT)
        self.route(record, "d2", "logged-bug", mission="m-never-filed")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs")
        message = str(caught.exception)
        self.assertIn("names Mission 'm-never-filed' and there is no", message)
        # The broken verb is named, so the reader does not re-file and
        # double-file the way 2026-12-23 did.
        self.assertIn("PRINTS 'no bug mission was filed' FOR BUGS IT DID FILE",
                      message)

    def test_D6_an_unverified_filing_is_accepted_and_warned_not_refused(self):
        """THE BAR IS NOT ZERO BUGS: finding one must stay cheap."""
        record = self.drive(DEFECT)
        self.route(record, "d2", "logged-bug", filing="unverified")
        accepted, warnings = self.verify("bugs")
        self.assertEqual(accepted["clauses"][1]["routing"]["filing"], "unverified")
        self.assertEqual(len(warnings), 1)
        self.assertIn("NO FILED MISSION IS ON DISK", warnings[0])
        self.assertIn("S469", warnings[0])
        # And a claim of `filed` with nothing to check IS refused — the warning
        # is for an honest gap, not for an unverifiable assertion.
        self.route(record, "d2", "logged-bug", filing="filed")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs")
        self.assertIn("nothing on disk to check", str(caught.exception))

    def test_D7_an_unknown_landed_state_is_a_red_not_a_default_channel(self):
        record = self.drive(DEFECT)
        self.route(record, "d2", "logged-bug")
        record["branch"] = None
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs", branch=None)
        self.assertIn("records no branch", str(caught.exception))
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs", branch="refs/heads/never-existed")
        self.assertIn("UNKNOWN", str(caught.exception))

    def test_D8_main_is_resolved_the_way_launch_resolves_it(self):
        self.assertEqual(DL["resolve_main"](self.repo), "main")
        config = self.read("config.json")
        del config["mainBranch"]
        self.save(self.data / "config.json", config)
        self.assertEqual(DL["resolve_main"](self.repo), "main")
        self.git("branch", "-m", "main", "master")
        self.assertEqual(DL["resolve_main"](self.repo), "master")
        self.git("branch", "-m", "master", "trunk")
        with self.assertRaises(DL["Refused"]) as caught:
            DL["resolve_main"](self.repo)
        self.assertIn("neither `main` nor `master` exists", str(caught.exception))
        config["mainBranch"] = "trunk"
        self.save(self.data / "config.json", config)
        self.assertEqual(DL["resolve_main"](self.repo), "trunk")




# ===========================================================================
# F. THE KEY THIS IS ALL BUILT ON, AND THE VIEWPORTS IT DECLARES
# ===========================================================================

class Viewports(Fixture):
    """F1-F5. `report.pictures` is one of the seventeen keys S463 rescued."""


    def test_F2_S473_a_malformed_viewport_no_longer_blocks_the_whole_run(self):
        """S464 refused `lcars-ech init` outright for a viewport it could not

        read. A DECLARED VIEWPORT IS A HINT NOW, not a precondition for a pass,
        so a hint this module cannot read is DROPPED FROM THE MEASUREMENT AND
        NAMED IN THE SOURCE — never a reason the factory will not start.
        """
        bad = [{"name": "phone", "width": 0, "height": 844},
               {"name": "", "width": 390, "height": 844},
               {"name": "phone", "width": "390", "height": 844}]
        for item in bad:
            with self.subTest(viewport=item):
                prepared = CLOCK["prepare"]({"fields": {
                    "cadence": CADENCE,
                    "report": {"destination": "file", "pictures": True,
                               "viewports": [item]}}}, {}, self.data, "claude")
                # Nothing readable was declared, so the DEFAULT is used — and
                # the source says, in words, that the declaration was unreadable.
                views = prepared["report"]["viewports"]
                source = prepared["report"]["viewportsSource"]
                if views == [{"name": "desktop", "width": 1280, "height": 800}]:
                    # Nothing readable was declared, so the DEFAULT is used --
                    # and the source says, in words, why.
                    self.assertIn("could not be read", source)
                else:
                    # A nameless viewport with real dimensions is still a
                    # dimension he can look at; it is kept under a positional
                    # name rather than thrown away.
                    self.assertEqual(views, [{"name": "viewport 1", "width": 390,
                                              "height": 844}])
                    self.assertEqual(source, "work order")
        # A readable entry beside an unreadable one keeps the readable one and
        # names the other, rather than throwing the whole declaration away.
        mixed = CLOCK["prepare"]({"fields": {
            "cadence": CADENCE,
            "report": {"destination": "file", "pictures": True,
                       "viewports": [{"name": "phone", "width": 390, "height": 844},
                                     {"name": "broken", "width": None,
                                      "height": 844}]}}}, {}, self.data, "claude")
        self.assertEqual(mixed["report"]["viewports"],
                         [{"name": "phone", "width": 390, "height": 844}])
        self.assertIn("broken", mixed["report"]["viewportsSource"])

    def test_F3_prepare_carries_the_declared_viewports_onto_the_run_record(self):
        prepared = CLOCK["prepare"](
            {"fields": {"cadence": CADENCE,
                        "report": {"destination": "file", "pictures": True,
                                   "viewports": VIEWPORTS}}},
            {}, self.data, "claude")
        self.assertEqual(prepared["report"]["viewports"], VIEWPORTS)
        self.assertEqual(prepared["report"]["viewportsSource"], "work order")

    def test_F4_the_work_orders_report_outranks_the_merged_config_copy(self):
        """S463's rescue is what keeps `report.pictures` alive across a merge —
        and this reads the WORK ORDER's copy, which no merge ever touches."""
        run = self.run_record()
        run["report"] = {"destination": "file", "required": True, "pictures": False}
        self.save(self.data / "autopilot.json", run)
        self.assertTrue(DL["pictures_required"](self.run_record()))
        keys = (SOURCE / "skills/lcars-init/lcars-common.sh").read_text()
        self.assertIn("report", keys.split("LCARS_CONFIG_OPTIONAL_KEYS=")[1]
                      .split('"')[1].split())

    def test_F5_a_non_boolean_pictures_flag_refuses_by_name(self):
        run = self.run_record()
        run["workOrder"]["fields"]["report"]["pictures"] = "yes"
        self.save(self.data / "autopilot.json", run)
        with self.assertRaises(DL["Refused"]) as caught:
            DL["pictures_required"](self.run_record())
        self.assertIn("must be a boolean", str(caught.exception))



# ===========================================================================
# G. FIX ROUND 1 — THE GATE IS A GATE ON `pass`
# ===========================================================================

class Cheap(Fixture):
    """G1-G7. Round 1 made finding a bug expensive and broke a real path.

    MEASURED, NOT ARGUED. Round 1 ran the full refusal on BOTH verdicts, and
    `tests/lcars-ech.test.sh` went from 909 passed / 343 failed to 905 / 348 —
    five new reds BY IDENTIFIER, all on one fixture whose work order is a bare
    permission record with no `done_when` at all:

        live-check done exits 0
        the verdict is RECORDED in autopilot.json, not inferred later
        the milestone's own row records it too
        it also lands in the decisions LEDGER
        a second done OVERWRITES the verdict

    Two faults, and they are different: an absent ANSWER is a red, an absent
    QUESTION is not. And a `bugs` verdict can never reach a merge, so the full
    refusal belongs on `pass`. These tests hold both halves so neither comes
    back.
    """

    def no_done_line(self):
        run = self.run_record()
        del run["workOrder"]["fields"]["done_when"]
        self.save(self.data / "autopilot.json", run)
        return run

    def test_G1_a_work_order_with_no_done_line_is_UNENFORCED_not_refused(self):
        self.no_done_line()
        with self.assertRaises(DL["NoDoneLine"]) as caught:
            DL["done_line"](self.run_record())
        message = str(caught.exception)
        self.assertIn("NO DONE-LINE IS ENFORCED ON THIS RUN", message)
        self.assertIn("lcars brief", message)
        # It is a SUBCLASS of Refused, so no caller silently treats it as fine;
        # it simply carries its own name and its own exit status.
        self.assertTrue(issubclass(DL["NoDoneLine"], DL["Refused"]))

    def test_G2_the_CLI_gives_an_unenforced_done_line_its_own_exit_status(self):
        self.no_done_line()
        for verb, args in (("prepare", [MISSION, str(self.evidence)]),
                           ("verify", [MISSION, str(self.evidence), "bugs",
                                       str(self.repo), str(self.missions)])):
            with self.subTest(verb=verb):
                done = subprocess.run(
                    ["python3", str(SOURCE / "skills/lcars-eeh/done-line.py"), verb,
                     str(self.data / "autopilot.json"), *args],
                    capture_output=True, text=True, env=dict(os.environ))
                self.assertEqual(done.returncode, 3, done.stderr)
                self.assertIn("UNENFORCED", done.stderr)
                self.assertIn("NO DONE-LINE IS ENFORCED ON THIS RUN", done.stderr)

    def test_G3_the_real_verb_RECORDS_a_verdict_on_a_run_with_no_done_line(self):
        """THE REGRESSION ROUND 1 CAUSED, held by this session's own suite."""
        self.no_done_line()
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.assertIn("DONE-LINE: ⚠ NOT ENFORCED ON THIS RUN", prepared.stdout)
        self.assertIn("lcars brief", prepared.stdout)
        self.fill_checks()
        done = self.cli("live-check", "done", MISSION, "--verdict", "bugs")
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        self.assertEqual(self.run_record()["liveChecks"][MISSION]["verdict"], "bugs")
        self.assertIn("NO DONE-LINE WAS ENFORCED", done.stdout)

    def test_G4_bugs_with_no_record_at_all_is_recorded_and_NAMED(self):
        record, warnings = self.verify("bugs")
        self.assertIsNone(record)
        self.assertEqual(len(warnings), 1)
        self.assertIn("NOBODY CHECKED THIS", warnings[0])
        # S481 — AND `pass` ON THE SAME ABSENCE IS NOW THE SAME ANSWER. It used
        # to be a hard red ("no per-clause record"), which is the refusal two
        # capstone runs died on. Both verdicts now RECORD the absence and name
        # it; neither stops a merge.
        record, warnings = self.verify("pass")
        self.assertIsNone(record)
        self.assertEqual(len(warnings), 1)
        self.assertIn("NOBODY CHECKED THIS", warnings[0])



    def test_G7_PASS_is_unchanged_by_the_fix(self):
        """The control: everything round 1 got right is still exactly as strict."""
        self.drive(FIXED)
        record, warnings = self.verify("pass")
        self.assertEqual(record["exercised"]["verdicts"], {"d1": "pass", "d2": "pass"})
        self.assertEqual(record["exercised"]["unverified"], [])
        self.assertEqual(warnings, [])
        # S481 — AND THE FOUR BREAKAGES ARE NOW RECORDED, NOT REFUSED. Each of
        # them used to raise by clause id, and that family of refusals is the
        # gate this session deletes: a seat that drove what it could and left a
        # gap could not record anything at all. The gap is still NAMED — which is
        # what the report carries — and the look still lands.
        for breakage, expected in (
                ("no-verdict", "clause d2 has NO VERDICT"),
                ("no-shot", None),
                ("no-actions", None),
                ("wrong-clause", "could not be read as data")):
            with self.subTest(breakage=breakage):
                record = self.drive(FIXED)
                row = next(r for r in record["clauses"] if r["id"] == "d2")
                if breakage == "no-verdict":
                    row["verdict"] = None
                elif breakage == "no-shot":
                    row["screenshots"] = []
                elif breakage == "no-actions":
                    row["actions"] = []
                else:
                    for action in row["actions"]:
                        action["clause"] = "d1"
                self.write_record(record)
                landed, warnings = self.verify("pass")
                self.assertEqual(landed["verdict"], "pass")
                if expected is not None:
                    self.assertTrue(any(expected in w for w in warnings), warnings)

    # ---- helpers, shared with PlantedDefect ------------------------------

    fill_checks = PlantedDefect.fill_checks
    remove_worktrees = PlantedDefect.remove_worktrees


# ===========================================================================
# H. FIX ROUND 1 — THE GATE IS A GATE, AND A PICTURE BELONGS TO ONE CLAUSE
# ===========================================================================
# Two defects, both measured on this session's own work by a fresh tester and
# both re-measured independently before a line was changed:
#
#   A  the gate was a MONITOR. A clean evidenced pass was recorded, all four
#      screenshots were deleted and nothing else was touched: `policy
#      --live-check pass` still answered ACTION: merge, the obligation stayed
#      `satisfied` and `next` printed no pictures-due line. `live-check done`
#      goes red when it is RE-RUN — nothing re-ran it.
#   B  a screenshot was not keyed to its clause. Keep clause d1's two pictures,
#      delete d2's, point d2's `screenshots` at d1's files and copy d1's
#      observation across: rc=0, d1=pass, d2=pass, `screenshots: 4` — with TWO
#      files on disk.
#
# EVERY TEST BELOW IS A GUARD, NOT A DEMONSTRATION: each one goes red if its
# fix is removed, and each carries its own MUST-NOT-FIRE direction, because a
# check that refuses the honest case too has not closed anything.

class FixRoundOne(Fixture):
    """H1-H5. Disjoint pictures, a readout that names them, a re-run gate."""

    fill_checks = PlantedDefect.fill_checks
    remove_worktrees = PlantedDefect.remove_worktrees

    def merge_order(self):
        """`merge_policy: merge`, so `policy` can reach a merge call at all.

        The fixture's own order says `wait`, which answers ACTION: wait from the
        permission block AFTER the table has already decided merge. A guard
        against "a merge is reachable" has to be able to see a real merge.
        """
        record = self.run_record()
        record["workOrder"]["merge_policy"] = "merge"
        self.save(self.data / "autopilot.json", record)

    # -- S473: the disjointness POLICING goes, the SHOWING stays -----------

    def test_H1_S473_one_picture_backing_two_clauses_is_SHOWN_not_policed(self):
        """`cite()` existed solely to catch a FORGER, and the forger is not the

        threat model: *"his fault is OMISSION, not FABRICATION."* So the reuse
        is no longer refused — it is RECORDED AND MADE VISIBLE, which is the
        half that actually answers *"have you been validating and taking
        pictures and including that in the reports"*: the record now says how
        many DISTINCT FILES back the shots, beside how many shots there are.
        """
        record = self.drive(FIXED)
        d1 = next(r for r in record["clauses"] if r["id"] == "d1")
        d2 = next(r for r in record["clauses"] if r["id"] == "d2")
        for view in VIEWPORTS:
            (self.evidence / f"d2-{view['name']}.png").unlink()
        d2["screenshots"] = [dict(shot) for shot in d1["screenshots"]]
        self.write_record(record)
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["exercised"]["screenshots"], 4)
        # FOUR SHOTS, TWO FILES, AND THE RECORD SAYS BOTH NUMBERS.
        self.assertEqual(len(accepted["exercised"]["files"]), 2)
        self.assertEqual(accepted["exercised"]["distinctFiles"], 2)
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            DL["exercised"](self.evidence / "done-line.json")
        printed = buffer.getvalue()
        self.assertIn("4 screenshot(s)", printed)
        self.assertIn("2 distinct file(s)", printed)

    def test_H2_the_resolved_real_path_is_what_the_record_names(self):
        """A symlink is still collapsed to the file the filesystem will open —

        the KEYING survives even though the policing does not, because a
        reader counting distinct evidence must not be fooled by a link.
        """
        record = self.drive(FIXED)
        for view in VIEWPORTS:
            target = self.evidence / f"d2-{view['name']}.png"
            target.unlink()
            target.symlink_to(self.evidence / f"d1-{view['name']}.png")
        self.write_record(record)
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["exercised"]["screenshots"], 4)
        self.assertEqual(accepted["exercised"]["distinctFiles"], 2)
        self.assertEqual(sorted(Path(p).name
                                for p in accepted["exercised"]["files"]),
                         ["d1-desktop.png", "d1-phone.png"])

    # -- DEFECT B2: the readout names the file ----------------------------

    def test_H3_the_exercised_readout_names_the_file_of_every_shot(self):
        """A readout that says four when one picture was shown four times IS the

        overclaiming this row exists to stop. The header's wording and counts
        are UNCHANGED (`test_C5` asserts that prefix); only the shot lines gain
        the filename.
        """
        self.drive(FIXED)
        self.verify("pass")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            DL["exercised"](self.evidence / "done-line.json")
        printed = buffer.getvalue()
        self.assertIn("EXERCISED: 2 done-line clause(s), 4 action(s), "
                      "4 screenshot(s)", printed)
        shots = [line for line in printed.splitlines() if "shot  " in line]
        self.assertEqual(len(shots), 4, printed)
        for name in ("d1-phone.png", "d1-desktop.png",
                     "d2-phone.png", "d2-desktop.png"):
            self.assertIn(name, printed)
        # Every shot line still carries what it carried before: the viewport,
        # the measured dimensions and the observation it was read for.
        for line in shots:
            self.assertRegex(line, r"shot  \S+\.png  \w+ \d+x\d+ png")
        # FOUR SCREENSHOTS MEANS FOUR FILES, and the readout proves it.
        named = {line.split("shot  ")[1].split("  ")[0] for line in shots}
        self.assertEqual(len(named), 4, printed)

    # -- DEFECT A: the evidence is re-measured at the merge call -----------





    def test_H8_MUST_NOT_FIRE_policy_still_merges_a_run_with_no_done_line(self):
        """The direction that matters: the re-check must not block every repo

        briefed before S464. `lcars-ech init --work-order` accepts a bare
        permission record, so a run with a work order and NO `done_when` is the
        common case on disk — and five identifiers in `lcars-ech.test.sh` went
        red on exactly that fixture the first time this file over-refused.
        """
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.merge_order()
        record = self.run_record()
        del record["workOrder"]["fields"]["done_when"]
        self.save(self.data / "autopilot.json", record)
        self.fill_checks()
        done = self.cli("live-check", "done", MISSION, "--verdict", "pass")
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        self.assertIn("NO DONE-LINE WAS ENFORCED", done.stdout)
        answered = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                            "--live-check", "pass")
        self.assertEqual(answered.returncode, 0, answered.stderr + answered.stdout)
        # THE ACTION STILL STANDS. S481 — the `policy` re-check that used to
        # print its own "NO DONE-LINE WAS ENFORCED" caveat here is deleted with
        # the gate it certified, so the naming now happens once, at the gate
        # above, where the record is actually written.
        self.assertIn("ACTION: merge", answered.stdout)
        self.assertNotIn("NO LONGER STANDS UP", answered.stderr)




# ===========================================================================
# K. S473 — THE METHOD IS THE ECH'S. WHAT USED TO REFUSE NOW RECORDS.
# ===========================================================================

class MethodIsTheEchs(Fixture):
    """K1-K5. The viewport declaration stops being a precondition for a pass."""

    def test_K1_a_record_carrying_no_declared_viewports_still_verifies(self):
        """`<path> records no declared viewports` was a PRECONDITION. A run that

        declared none now simply has none to show, and the look still counts.
        """
        record = self.drive(FIXED)
        record["viewports"] = []
        record["viewportsSource"] = "none declared"
        self.write_record(record)
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["exercised"]["screenshots"], 4)
        self.assertEqual(accepted["exercised"]["viewports"], [])

    def test_K2_viewports_edited_after_the_record_no_longer_refuse_the_look(self):
        """S464 refused when the work order's viewport NAMES changed under a

        prepared record. The done-line DIGEST still refuses when the QUESTION
        changed — that is an obligation and it stays — but renaming a viewport
        does not change the question.
        """
        self.drive(FIXED)
        self.write_run(viewports=[{"name": "handset", "width": 390, "height": 844},
                                  {"name": "desk", "width": 1280, "height": 800}])
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["exercised"]["screenshots"], 4)
        # S481 — THE DONE-LINE CHANGING IS STILL SAID, AND IT NO LONGER REFUSES.
        # The evidence genuinely answers the old question, and that is worth
        # telling a reader; what it is not worth is stopping a merge, which is
        # the family of refusals this session removes. Measured through the same
        # drive, with the same record, so only the answer moved.
        self.write_run(done="Create a note and reload it offline. "
                            "Something else entirely happens.")
        landed, warnings = self.verify("pass")
        self.assertEqual(landed["verdict"], "pass")
        self.assertTrue(
            any("a question nobody is asking any more" in w for w in warnings),
            warnings)

    def test_K3_the_declared_viewports_are_still_PRINTED_so_he_can_look(self):
        """*"Removing the grading must never become removing the showing."*"""
        self.drive(FIXED)
        self.verify("pass")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            DL["exercised"](self.evidence / "done-line.json")
        printed = buffer.getvalue()
        self.assertIn("viewports: phone 390x844, desktop 1280x800", printed)
        self.assertIn("390x844", printed)

    def test_K4_a_viewport_hint_that_cannot_be_read_is_named_not_refused(self):
        run = self.run_record()
        run["workOrder"]["fields"]["report"]["viewports"] = "desktop"
        self.save(self.data / "autopilot.json", run)
        views, source = DL["viewports"](self.run_record())
        self.assertEqual(views, [{"name": "desktop", "width": 1280, "height": 800}])
        self.assertIn("could not be read", source)



# ===========================================================================
# S477 (L1-L10) — A MISSION ANSWERS FOR THE CLAUSES IT OWNS
# ===========================================================================
# MEASURED ON A LIVE RUN, 2026-12-27: IN A MULTI-CHUNK RUN NO INTERMEDIATE
# CHUNK COULD EVER RECORD A LIVE-CHECK PASS, and three independent agents hit
# it separately in one night. `done_line` reads ONE RUN-LEVEL FIELD — the whole
# product's `done_when` — and every chunk's gate is judged against all of it.
# The capstone's done-line is seven clauses of finished Minesweeper; the
# INITIALIZATION chunk delivers none of them and its own PRD forbids them, so
# `blocked` is the only truthful per-clause verdict for four of them, and
# `pass` over a blocked clause is refused. `bugs` was refused by the ECH,
# correctly — there are no bugs, and fabricated children block the parent from
# acceptance (2026-11-18, in `DELEGATION.md`). `policy` then refuses a merge on
# an empty verdict. THERE WAS NO HONEST ROUTE TO LAND.
#
# THE CURE IS `visualSurface`'s SHAPE: the Mission DECLARES which clauses are
# not its slice, with a receipt, and `pass` means EVERY CLAUSE IT OWNS PASSED.
# SO THE CONTROLS ARE THE WHOLE POINT, AND THEY RUN BOTH WAYS. A fix that lets
# a Mission disown a clause it really owns, silently, is FAR WORSE than the
# stall it cures, so: no reason is REFUSED (L2), an OWNED blocked clause still
# refuses a pass (L3), a disowned clause carrying `pass` or `fail` is REFUSED
# (L5), disowning everything is REFUSED (L8), a run with no disownership at all
# behaves EXACTLY AS BEFORE (L4), and the declaration is RE-MEASURED by the
# re-check that certifies the merge, not only by the component that wrote it
# (L7).

# ⚠ THE FIELD NAME IS READ WITH A FALLBACK **ON PURPOSE**, and it is the only
# place in this suite that does. Ablated against the real pre-cure tree the
# constant does not exist yet, and `DL["NOT_OWNED_REASON"]` would red every one
# of these with a KeyError in the RIG — which proves only that the rig is new.
# With the fallback, the ablation reds with THE DEFECT ITSELF: "you asked to
# record PASS and the per-clause record does not say pass: d4 = blocked; ...",
# which is the refusal measured on the live run of 2026-12-27.
NOT_OWNED_REASON = DL.get("NOT_OWNED_REASON", "notOwnedReason")
NO_SURFACE_REASON = DL.get("NO_SURFACE_REASON", "noVisualSurfaceReason")
# S478 — READ WITH A FALLBACK FOR EXACTLY THE SAME REASON. Against the pre-cure
# tree the token does not exist, and `DL["OWNS_NONE"]` would red the new cases
# with a KeyError in the RIG instead of with THE DEFECT: "verdict must be pass
# or bugs; got 'owns-none'" from the gate, and "'owns-none' is not a verdict"
# from the real verb — the refusals measured on the night of 2026-12-27.
OWNS_NONE = DL.get("OWNS_NONE", "owns-none")




# ===========================================================================
# S479 (N1-N11) — A DONE-LINE CLAUSE DECLARES THE CHUNK THAT OWNS IT
# ===========================================================================
# MEASURED ON THE LIVE CAPSTONE, 2026-12-27, AND THE FAULT IS THE
# ORCHESTRATOR'S OWN SETUP ERROR. `done_when` was ONE PROSE BLOB enumerated to
# d1-d7, every clause describing finished-product UI behaviour; the work order
# separately declared five chunks with per-chunk spec sources; AND NOTHING TIED
# A CLAUSE TO A CHUNK. So every Mission reaching verify was judged against all
# seven. The `board` chunk is an engine-only slice with no UI — it honestly
# owns none of d1-d6, and d7 needs all six rules to exist — so its ECH disowned
# all seven with receipts naming the real owner of each, and `owns-none`
# CORRECTLY REFUSED.
#
# ⚠ AND THE REFUSAL IS RIGHT AND IS NOT WEAKENED HERE (N3). *"A product chunk
# that owns none of the done-line has not found a gap in the gate — it has a
# done-line nobody mapped to its slice."* The cure is that a MAPPED chunk now
# OWNS SOMETHING, never that the refusal goes away.
#
# ⚠⚠ THE COST WAS NOT THE STALL. A seat recorded d7 as OWNED AND PASSED with a
# prose note saying it covered R1 only. The ECH corrected it to disowned,
# because A RECORDED PASS ASSERTS THE WHOLE CLAUSE AND A PROSE CAVEAT DOES NOT
# NARROW A MACHINE-READABLE PASS — the report would have rendered d7 PASSED
# while R2-R6 had no tests at all. Then it had to clear the stale `pass` out of
# `liveChecks`, because `policy` would have merged on the overclaim. CLAUSE
# OWNERSHIP BEING UNDECLARED IS WHAT PUSHED A SEAT INTO CLAIMING A CLAUSE IT
# COULD NOT PROVE, and that is the defect N1 reproduces.
#
# SO THE CONTROLS ARE AGAIN THE WHOLE POINT, AND THE FENCES ARE NAMED:
#   N2   an UNMAPPED done-line is BYTE-IDENTICAL to what it was before
#   N3   a product chunk that STILL owns nothing is STILL refused `owns-none`
#   N4   a clause mapped to THIS chunk is OWNED and must be PROVEN
#   N5   a seat disowning a clause it DOES own still needs a reason
#   N6   the mapping can NEVER turn an owned clause into a disowned one
#   N7   an owner naming a chunk the work order does not declare is REFUSED
#   N8   a Mission this run's record cannot place owns EVERYTHING, as today
#   N9   the brief TELLS the seat which clauses the work order gave it
#   N10  the real verbs, end to end, from `live-check` to a `policy` merge call
#   N11  the re-check that certifies the merge agrees with the gate

# S479 — READ WITH A FALLBACK FOR THE REASON `NOT_OWNED_REASON` IS. Against the
# real pre-cure tree these helpers do not exist, and `DL["seed_clause"]` would
# red the new cases with a KeyError in the RIG — proving only that the rig is
# new. With the fallback the ablation reds with THE DEFECT ITSELF: the board
# Mission owns all seven clauses, so its pass is refused by
# "you asked to record PASS and the per-clause record does not say pass".
MISSION_CHUNK = DL.get("mission_chunk", lambda run, mission: None)





# ===========================================================================
# S479 (2) (O1-O9) — THE SECOND `owns-none` ROUTE: NO VISUAL SURFACE, NO CLAUSE
# ===========================================================================
# ⛔ THE FENCE S478 CUT IN THE WRONG PLACE, RE-CUT — AND THE RE-CUT IS WHAT IS
# UNDER TEST, NOT A SOFTENING.
#
# The mapping above unblocks `grid`, `chord` and `settings`. IT DOES NOT UNBLOCK
# `board` OR `reveal`, AND `reveal` IS NEXT IN THE CHAIN. Every one of the
# captain's `done_when` clauses d1-d6 is a person clicking and seeing, and d7 is
# the meta-clause over all six rules — so under ANY HONEST MAPPING every clause
# lands on a chunk with a visual surface and the two engine chunks own ZERO,
# forever. Mapping d1 onto `board` to get it moving would be THE OVERCLAIM
# CORRECTED THE SAME NIGHT on d7, where a seat recorded a pass over a clause it
# had proven one sixth of.
#
# THE HONEST FENCE: `owns-none` must never be a route a chunk WITH A VISUAL
# SURFACE may take. WHAT THE ROUTE LETS A CHUNK SKIP IS THE PICTURE, and the
# captain's own spec § 4 says of R1/R2, verbatim: *"R1 and R2 must be proven
# headless, with no screenshot at all — they have no visual surface and the
# done-line should say so rather than photograph one."* A chunk with no picture
# to take has nothing to skip; ITS PROOF IS THE HEADLESS SUITE, WHICH IT STILL
# OWES IN FULL.
#
# SO THE CONTROLS ARE AGAIN WHERE THE WORK IS:
#   O2  a ui:TRUE chunk with zero mapped clauses -> STILL REFUSED, and the
#       message is asserted BYTE-FOR-BYTE against the one S478 wrote
#   O3  a chunk WITH mapped clauses whose SEAT disowns them -> STILL REFUSED.
#       (b) is a PLANNING FACT off the work order, never a seat's declaration,
#       so this route is UNREACHABLE BY DISOWNING
#   O4  the `missionType: initialization` route is UNCHANGED, receipt included
#   O5  `ui: false` asserted ANYWHERE a seat can write it — the Mission's own
#       state.json, the run record's top level, config.json, a chunk list
#       outside the work order — leaves the route SHUT
#   O6  an UNMAPPED done-line leaves it shut too, which is the third condition
#       the addendum did not name and this route is unsafe without
#   O7  `ui` that is not a bool (absent, `"false"`, null) leaves it shut
HEADLESS_CHUNK = DL.get("headless_unmapped_chunk", lambda run, m, line: None)




# ===========================================================================
# S481 — CHECKING THE WORK IS A REMINDER, NOT A GATE
# ===========================================================================
# THE CAPTAIN'S RULING, 2026-12-28, after he read the overnight readout:
# *"I want to take the two sessions that were meant to make sure that it checked
# things and make it so it is literally just don't forget that you have to check
# things and file bugs. A human does work, a human checks that work the best way
# they can — spin up the product, hit the API endpoint, somehow spin up a
# service — they check their work, file bugs where needed, and that's it."*
#
# THE ECH WAS ALWAYS GOOD AT CHECKING. `done-line.py` did not exist before
# 2026-12-25; the farming game and the runway application were driven — an empty
# repo with no test system, pure logic, a live API — with none of this
# machinery. WHAT IT DID WAS FORGET, SEVENTEEN HOURS IN. A mandatory
# certification record cures the wrong failure, and it cannot be satisfied
# unattended: there is no recorder verb, so an agent must hand-author the record
# certifying its own work, which Claude's oversight layer correctly refuses.
#
# SO THESE ASSERT THE OPPOSITE OF THE GATE. A chunk whose done-line record is
# ABSENT or PARTIAL reaches done and merges, and the report says plainly that
# NOBODY CHECKED IT. A chunk with no visual surface needs NO declaration, no
# reason field and no route. And the reminder is a CADENCE — re-delivered at
# every stage transition and on the beat, because the failure was context rot
# and a sentence stated once at the start is exactly what gets lost.
# ===========================================================================

class NotAGateAReminder(Fixture):
    """P1-P8. The refusal goes, the reminder arrives on a cadence."""

    merge_order = FixRoundOne.merge_order
    remove_worktrees = PlantedDefect.remove_worktrees

    # The stages a long run passes through, in the order `lcars-run` advances
    # them. The cadence is MEASURED BY DRIVING THEM, never by reading the
    # source: a reminder that only a grep can find is a reminder that was not
    # delivered.
    STAGES = ("align", "plan", "implement", "verify")

    def reminders(self, text):
        """How many times the check-your-work reminder was DELIVERED in `text`."""
        return len([line for line in text.splitlines()
                    if "CHECK YOUR WORK" in line.upper()])

    # -- P1-P3. THE REFUSAL GOES --------------------------------------------

    def test_P1_an_ABSENT_record_reaches_done_and_the_report_says_NOBODY_CHECKED(self):
        """⚠ RED AT `ech.sh:8382` AND AT `ech.sh:8314` BEFORE THE CURE.

        No `live-check` was prepared, so there is no `checks.json` and no
        per-clause record at all — the shape BOTH capstone runs died in. The
        verdict is recorded, the merge call is reachable, and the surfaces say
        plainly that nobody checked rather than passing it off as green.
        """
        self.merge_order()
        done = self.cli("live-check", "done", MISSION, "--verdict", "pass")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        both = done.stdout + done.stderr
        self.assertIn("NOBODY CHECKED", both.upper())
        self.assertEqual(
            self.read("autopilot.json")["liveChecks"][MISSION]["verdict"], "pass")
        landed = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                          "--live-check", "pass")
        self.assertEqual(landed.returncode, 0, landed.stdout + landed.stderr)
        self.assertIn("ACTION: merge", landed.stdout)
        PROOF_SURFACE.add("a chunk whose done-line record is ABSENT reaches done "
                          "and merges, and the report says nobody checked")

    def test_P2_a_PARTIAL_record_reaches_done_and_merges(self):
        """Half the clauses driven, half left with no verdict at all.

        The old gate refused this by clause id ("A MISSING CLAUSE IS A RED") and
        a seat that had genuinely driven what it could was stuck. What is left
        is the RECORD of which clauses nobody reached.
        """
        self.merge_order()
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        record = self.prepare()
        driver = Driver(self.product(FIXED), self.work / "partial",
                        self.evidence, VIEWPORTS)
        driver.workdir.mkdir(parents=True, exist_ok=True)
        driver.clause(record, "d1", [(("add", "milk"), "added: milk"),
                                     (("list",), "- milk")])
        self.write_record(record)
        done = self.cli("live-check", "done", MISSION, "--verdict", "pass")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("d2", done.stdout + done.stderr)
        on_disk = self.record_on_disk()
        self.assertEqual(on_disk["verdict"], "pass")
        self.assertEqual(on_disk["exercised"]["unverified"], ["d2"])
        landed = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                          "--live-check", "pass")
        self.assertEqual(landed.returncode, 0, landed.stdout + landed.stderr)
        self.assertIn("ACTION: merge", landed.stdout)
        PROOF_SURFACE.add("a chunk whose done-line record is PARTIAL reaches done "
                          "and merges, with the clauses nobody reached NAMED")

    def test_P3_policy_merges_with_NO_live_check_recorded_and_SAYS_SO(self):
        """`policy`'s own refusal, the other half of the gate.

        It refused while `liveChecks.<m>.verdict` was empty, which is what made
        a missing record a merge-stopper. It now answers, and it says what was
        not checked instead of implying it was.
        """
        self.merge_order()
        landed = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                          "--live-check", "pass")
        self.assertEqual(landed.returncode, 0, landed.stdout + landed.stderr)
        self.assertIn("ACTION: merge", landed.stdout)
        self.assertIn("NOBODY CHECKED", (landed.stdout + landed.stderr).upper())
        PROOF_SURFACE.add("`policy` no longer refuses a merge while no live check "
                          "is recorded — it answers, and it says nobody checked")

    def test_P4_a_chunk_with_NO_visual_surface_needs_NO_declaration(self):
        """⚠ THE WHOLE POINT OF THE DELETION, AND THE WORDING IS LOAD-BEARING.

        `report.pictures` is TRUE, the clauses are driven, and NOTHING on the
        record declares a visual surface, a reason or a route. Before the cure
        this was refused ("A VERDICT WITH NO ARTEFACT IS REFUSED") unless the
        seat wrote `visualSurface: false` with a receipt. A chunk with nothing
        to look at owes no declaration of any kind.
        """
        record = self.prepare()
        driver = Driver(self.product(FIXED), self.work / "headless",
                        self.evidence, [])
        driver.workdir.mkdir(parents=True, exist_ok=True)
        driver.clause(record, "d1", [(("add", "milk"), "added: milk"),
                                     (("list",), "- milk")])
        driver.clause(record, "d2", [(("add", "bread"), "notes: 2"),
                                     (("list",), "notes: 2")])
        for row in record["clauses"]:
            self.assertEqual(row["screenshots"], [])
            row.pop("visualSurface", None)
            row.pop(NO_SURFACE_REASON, None)
            row.pop("owned", None)
            row.pop(NOT_OWNED_REASON, None)
        self.write_record(record)
        accepted, warnings = self.verify("pass")
        self.assertEqual(accepted["verdict"], "pass")
        self.assertEqual(accepted["exercised"]["screenshots"], 0)
        self.assertEqual(accepted["exercised"]["verdicts"], {"d1": "pass", "d2": "pass"})
        PROOF_SURFACE.add("a chunk with NO visual surface needs no declaration, no "
                          "reason field and no route — with nothing refusing, "
                          "nothing needs an exemption")

    # -- P5-P6. THE CONTROLS, GREEN ON BOTH SIDES ---------------------------

    def test_P5_CONTROL_a_run_where_somebody_DID_check_is_unchanged(self):
        """The observation and the evidence survive intact.

        A session that removed the refusal AND the record would have removed the
        captain's ability to go back and look, which is the one thing he said he
        cannot delegate.
        """
        self.drive(FIXED)
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        summary = accepted["exercised"]
        self.assertEqual(summary["verdicts"], {"d1": "pass", "d2": "pass"})
        self.assertEqual(summary["actions"], 4)
        self.assertEqual(summary["screenshots"], 4)
        self.assertEqual(summary["distinctFiles"], 4)
        self.assertEqual(len(summary["steps"]), 4)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            DL["exercised"](self.evidence / "done-line.json")
        printed = out.getvalue()
        self.assertIn("2 done-line clause(s)", printed)
        self.assertIn("4 screenshot(s)", printed)
        PROOF_SURFACE.add("a run where somebody DID check renders exactly as it "
                          "does today, with its observation and evidence intact")

    def test_P6_CONTROL_an_observe_claiming_an_unreadable_image_is_STILL_refused(self):
        """Recording a FALSEHOOD is a different act from omitting a record.

        Only the first stays refused. This is the one refusal the session keeps,
        and it keeps it because the claim is checkable.
        """
        fake = self.evidence / "not-a-picture.png"
        fake.parent.mkdir(parents=True, exist_ok=True)
        fake.write_text("this is not an image\n")
        with self.assertRaises(DL["Refused"]):
            DL["observe"](self.data, {
                "opened": "python3 notes.py list",
                "screenshots": [{"path": str(fake), "observation": "the list"}]})
        PROOF_SURFACE.add("an `observe` record claiming a screenshot that is not a "
                          "readable image is STILL refused")

    # -- P7-P8. THE CADENCE, MEASURED AND ABLATED ---------------------------

    def test_P7_the_reminder_arrives_at_EVERY_stage_transition_and_on_the_beat(self):
        """⚠ MEASURED BY DRIVING A MULTI-STAGE MISSION AND COUNTING DELIVERIES.

        Never by reading the source. The failure was context rot at hour
        seventeen, so what matters is not that the words exist somewhere — it is
        that they arrive again at every point a long run passes through.
        """
        delivered = []
        for stage in self.STAGES:
            self.write_mission(stage=stage)
            result = self.cli("next")
            delivered.append(self.reminders(result.stdout + result.stderr))
        self.assertEqual(
            delivered, [1] * len(self.STAGES),
            "the reminder must arrive at EVERY stage transition, not once: "
            f"{dict(zip(self.STAGES, delivered))}")
        beat = self.cli("progress-beat", "pending")
        self.assertGreaterEqual(
            self.reminders(beat.stdout + beat.stderr), 1,
            "the reminder must also ride the beat — that is the other surface a "
            "long run keeps passing through")
        # AND IT IS NEVER PHRASED AS AN OBLIGATION TO TAKE PICTURES. That
        # wording is the trap this session exists to undo.
        everything = ""
        for stage in self.STAGES:
            self.write_mission(stage=stage)
            everything += self.cli("next").stdout
        self.assertNotIn("have to take pictures", everything.lower())
        self.assertNotIn("must take a picture", everything.lower())
        PROOF_SURFACE.add("a long run receives the reminder at EVERY stage "
                          "transition and on the beat, measured by driving the "
                          "stages and counting deliveries")

    def test_P8_ABLATION_strip_the_cadence_and_a_long_run_LOSES_IT(self):
        """If the run keeps the reminder with the cadence removed, the cadence

        is not what is holding the line. The ablation edits a COPY of the real
        driver — the delivery call and nothing else — and re-drives the same
        stages against it.
        """
        ablated = self.root / "ablated"
        shutil.copytree(SOURCE / "skills", ablated / "skills")
        target = ablated / "skills/lcars-eeh/ech.sh"
        body = target.read_text()
        self.assertIn("check_your_work_say", body,
                      "the ablation must have something to remove")
        target.write_text("\n".join(
            line for line in body.splitlines()
            if not re.match(r"\s*check_your_work_say\s*$", line)) + "\n")
        delivered = []
        for stage in self.STAGES:
            self.write_mission(stage=stage)
            result = subprocess.run(["bash", str(target), "next"],
                                    capture_output=True, text=True,
                                    env=self.env, cwd=self.repo)
            delivered.append(self.reminders(result.stdout + result.stderr))
        self.assertEqual(delivered, [0] * len(self.STAGES),
                         "with the cadence removed the long run must lose the "
                         "reminder the way the 2026-12-27 run did")
        PROOF_SURFACE.add("ABLATION: with the reminder cadence removed, a long "
                          "run loses it the way the 2026-12-27 run did")


# ===========================================================================
# S481 FIX ROUND 1 (D5) — A STALE GREEN IS A DIFFERENT THING FROM NO RECORD
# ===========================================================================
# `policy`'s re-check of a recorded pass was deleted in this session and named
# in NEITHER the charter NOR the session filing, so it was never authorised.
# MEASURED, with an honest evidenced pass staged in both trees and its
# screenshots then deleted and nothing else touched: HEAD answered rc=1 "THE
# RECORDED PASS FOR m-mine NO LONGER STANDS UP"; the working tree answered rc=0
# and said nothing at all.
#
# ⚠ AND THE RESTORATION IS A STATEMENT, NEVER A REFUSAL. The captain's ruling
# was about not blocking an ABSENT record; it was never about believing a
# CONTRADICTED one. A recorded pass whose evidence has since vanished is a
# STALE GREEN — the merge call says so, names what is gone, and still answers.
# That is this session's own shape: visibility instead of refusal.


class StaleGreen(Fixture):
    """The recorded pass whose files went away between the gate and the merge."""

    fill_checks = PlantedDefect.fill_checks
    remove_worktrees = PlantedDefect.remove_worktrees
    merge_order = FixRoundOne.merge_order

    def staged_pass(self):
        """An honest, fully evidenced pass, recorded through the REAL verb."""
        self.merge_order()
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.fill_checks()
        self.drive(FIXED)
        done = self.cli("live-check", "done", MISSION, "--verdict", "pass")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(
            self.read("autopilot.json")["liveChecks"][MISSION]["verdict"], "pass")
        return done

    def answer(self):
        return self.cli("policy", "--mission", MISSION, "--verdict", "high",
                        "--live-check", "pass")

    def cited_shots(self):
        return sorted({Path(shot["path"]).name
                       for clause in self.record_on_disk()["clauses"]
                       for shot in clause.get("screenshots") or []
                       if shot.get("path")})

    def test_D5_an_evidenced_pass_answers_in_SILENCE(self):
        """THE MUST-NOT-FIRE HALF, AND IT RUNS FIRST. A merge call that says a
        pass no longer stands up while every file it cites is on disk is the
        false alarm that teaches a reader to skip the real one."""
        self.staged_pass()
        clean = self.answer()
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        self.assertIn("ACTION: merge", clean.stdout)
        self.assertNotIn("NO LONGER STANDS UP",
                         (clean.stdout + clean.stderr).upper(),
                         "the merge call cried stale over evidence on disk")

    def test_D5_a_pass_whose_evidence_has_GONE_is_said_at_the_merge_call(self):
        """THE A/B, AND NOTHING CHANGES BUT THE FILES. The record still says
        `pass`, every count on it is unchanged, and the pictures it cites are
        no longer there — which is a record of a PAST check, not a check."""
        self.staged_pass()
        shots = self.cited_shots()
        self.assertTrue(shots, "the staged pass must cite pictures to delete")
        for name in shots:
            (self.evidence / name).unlink()
        stale = self.answer()
        both = stale.stdout + stale.stderr
        # ⚠ IT STILL ANSWERS. A `die` here would be the gate growing back in the
        # one place every merge goes through, which is what this session removed.
        self.assertEqual(stale.returncode, 0, both)
        self.assertIn("ACTION: merge", stale.stdout,
                      "the merge call must still ANSWER — this is a statement")
        self.assertIn("NO LONGER STANDS UP", both.upper(),
                      "the merge call went silent over a contradicted pass")
        for name in shots:
            self.assertIn(name, both, f"the statement does not name {name}")
        PROOF_SURFACE.add("a recorded pass whose evidence has gone is STATED at "
                          "the merge call, by name, and the action still stands")

    def test_D5_the_statement_survives_a_run_with_no_done_line_at_all(self):
        """A work order that states no done-line has nothing to re-check, and
        refusing those runs is exactly what earned this file its first fix
        round. It says so and the action stands."""
        self.staged_pass()
        run = self.read("autopilot.json")
        del run["workOrder"]["fields"]["done_when"]
        self.save(self.data / "autopilot.json", run)
        answered = self.answer()
        self.assertEqual(answered.returncode, 0,
                         answered.stdout + answered.stderr)
        self.assertIn("ACTION: merge", answered.stdout)

class ProofSurface(unittest.TestCase):
    """THE SUITE CANNOT GO GREEN WITHOUT EXERCISING WHAT IT CLAIMS TO PROVE.

    S467 reported `OK (skipped=7)` and nobody read the word `skipped`; row 63's
    answer is that an absent proof surface is a FAILURE THAT NAMES ITSELF, not
    a quiet pass. These are the four facts S473's session doc declares as its
    proof surface, and each is added to the ledger BY THE TEST THAT ESTABLISHED
    IT — so deleting, renaming or skipping any of them reddens this.
    """

    REQUIRED = {
        # S481 — S473's and S477-S479's own five-and-eleven are gone with the
        # per-clause declarations they named. Each of them was "the way OUT of a
        # refusal is recorded and visible"; with nothing refusing there is no way
        # out to record. The ledger must not keep demanding a surface the session
        # deliberately removed — a proof-surface entry nothing can exercise is the
        # same false green it exists to catch, pointing the other way.
        # S481 — the refusal goes, the reminder arrives on a cadence.
        "a chunk whose done-line record is ABSENT reaches done and merges, and "
        "the report says nobody checked",
        "a chunk whose done-line record is PARTIAL reaches done and merges, "
        "with the clauses nobody reached NAMED",
        "`policy` no longer refuses a merge while no live check is recorded — "
        "it answers, and it says nobody checked",
        "a chunk with NO visual surface needs no declaration, no reason field "
        "and no route — with nothing refusing, nothing needs an exemption",
        "a run where somebody DID check renders exactly as it does today, with "
        "its observation and evidence intact",
        "an `observe` record claiming a screenshot that is not a readable image "
        "is STILL refused",
        "a long run receives the reminder at EVERY stage transition and on the "
        "beat, measured by driving the stages and counting deliveries",
        "ABLATION: with the reminder cadence removed, a long run loses it the "
        "way the 2026-12-27 run did",
    }

    def test_zzz_the_declared_proof_surface_was_exercised(self):
        missing = sorted(self.REQUIRED - PROOF_SURFACE)
        self.assertEqual(
            missing, [],
            "THIS SUITE WENT GREEN WITHOUT EXERCISING ITS OWN DECLARED PROOF "
            "SURFACE. NOT EXERCISED: " + "; ".join(missing))


if __name__ == "__main__":
    unittest.main(verbosity=2)
