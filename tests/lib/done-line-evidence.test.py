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

    def test_A4_a_missing_clause_is_a_red_and_is_named(self):
        record = self.drive(FIXED)
        record["clauses"] = [r for r in record["clauses"] if r["id"] != "d2"]
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        message = str(caught.exception)
        self.assertIn("no verdict for d2", message)
        self.assertIn("A MISSING CLAUSE IS A RED, NEVER A PASS", message)
        self.assertIn("The list shows every note after a restart.", message)
        # FIX ROUND 1: on `bugs` the same gap is NAMED rather than refused, and
        # the clause is carried out as UNVERIFIED — `bugs` cannot reach a merge,
        # and refusing it would have made finding a bug expensive.
        record = self.drive(DEFECT)
        record["clauses"] = [r for r in record["clauses"] if r["id"] != "d1"]
        self.route(record, "d2", "logged-bug")
        accepted, warnings = self.verify("bugs")
        self.assertEqual(accepted["exercised"]["unverified"], ["d1"])
        self.assertTrue(any("no verdict for d1" in w for w in warnings), warnings)

    def test_A5_a_clause_with_no_verdict_is_refused_by_its_own_id(self):
        record = self.drive(FIXED)
        next(r for r in record["clauses"] if r["id"] == "d2")["verdict"] = None
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("clause d2 has NO VERDICT", str(caught.exception))
        self.assertIn("an absence of evidence is a RED, not a pass",
                      str(caught.exception))

    def test_A6_a_done_line_edited_after_the_look_is_a_red(self):
        self.drive(FIXED)
        self.verify("pass")                       # green while the question stands
        self.write_run(done=DONE_LINE + " And it survives a reinstall.")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("DIFFERENT done-line", str(caught.exception))

    def test_A6b_no_prepared_record_at_all_is_a_red_not_a_pass(self):
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("no per-clause record", str(caught.exception))
        self.assertIn("An absence of evidence is a RED", str(caught.exception))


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

    def test_B1_a_verdict_with_no_screenshot_is_refused(self):
        next(r for r in self.record["clauses"] if r["id"] == "d2")["screenshots"] = []
        self.write_record(self.record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        message = str(caught.exception)
        self.assertIn("clause d2 is recorded PASS with no evidence anybody looked",
                      message)
        self.assertIn("A VERDICT WITH NO ARTEFACT IS REFUSED", message)
        # S473 — AND THE WAY OUT IS NAMED, because an obligation with no way to
        # discharge it honestly is the rigidity this session removes.
        self.assertIn("visualSurface", message)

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
        self.assertIs(measured["matchesDeclared"], False)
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

    def test_B5_an_empty_or_absent_screenshot_file_is_refused(self):
        shot = self.shot("d1", "phone")
        path = self.evidence / shot["path"]
        path.write_bytes(b"")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("is empty", str(caught.exception))
        path.unlink()
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("is not a file", str(caught.exception))

    def test_B6_a_screenshot_nobody_read_is_refused(self):
        self.shot("d1", "phone")["observation"] = "   "
        self.write_record(self.record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("A SCREENSHOT IS LOOKED AT, NOT MERELY PRODUCED",
                      str(caught.exception))

    def test_B7_a_clause_with_no_action_sequence_is_refused(self):
        next(r for r in self.record["clauses"] if r["id"] == "d2")["actions"] = []
        self.write_record(self.record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("clause d2: no action sequence", str(caught.exception))

    def test_B8_an_action_sequence_that_never_names_the_clause_is_refused(self):
        row = next(r for r in self.record["clauses"] if r["id"] == "d2")
        for action in row["actions"]:
            del action["clause"]
        self.write_record(self.record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("EVERY STEP SAYS WHICH CLAUSE IT EXERCISED",
                      str(caught.exception))
        # And a sequence keyed to the WRONG clause is the same fault, not a pass.
        for action in row["actions"]:
            action["clause"] = "d1"
        self.write_record(self.record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("names clause 'd1', not 'd2'", str(caught.exception))

    def test_B9_a_gap_in_the_driven_sequence_is_refused(self):
        row = next(r for r in self.record["clauses"] if r["id"] == "d1")
        row["actions"][1]["step"] = 3
        self.write_record(self.record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("numbered 1..n", str(caught.exception))

    def test_B10_an_action_missing_what_it_observed_is_refused(self):
        row = next(r for r in self.record["clauses"] if r["id"] == "d1")
        for key in ("action", "expect", "observed"):
            with self.subTest(key=key):
                kept = row["actions"][0][key]
                row["actions"][0][key] = ""
                self.write_record(self.record)
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify("pass")
                self.assertIn(f"needs a non-empty '{key}'", str(caught.exception))
                row["actions"][0][key] = kept
                self.write_record(self.record)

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

    def test_B12_a_pass_that_drove_nothing_at_all_is_silence_not_a_pass(self):
        # Every clause verdict present, every screenshot present and correctly
        # sized — and nothing driven. THE ROW'S OWN RULE: silence is not a pass.
        for row in self.record["clauses"]:
            row["actions"] = []
        self.write_record(self.record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("no action sequence", str(caught.exception))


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

    def test_C2_a_pass_is_refused_while_the_defect_stands(self):
        self.drive(DEFECT)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("you asked to record PASS", str(caught.exception))
        self.assertIn("d2 = fail", str(caught.exception))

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

    def test_C4_the_whole_gate_through_the_real_verb_refuses_and_records_nothing(self):
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.assertIn("DONE-LINE:", prepared.stdout)
        self.assertIn("CLAUSE d1:", prepared.stdout)
        self.assertIn("CLAUSE d2:", prepared.stdout)
        self.assertIn("390x844", prepared.stdout)
        self.addCleanup(self.remove_worktrees)
        self.fill_checks()
        self.drive(DEFECT)

        refused = self.cli("live-check", "done", MISSION, "--verdict", "pass")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("THE DONE-LINE IS NOT SATISFIED", refused.stderr)
        self.assertIn("d2 = fail", refused.stderr)
        # NOTHING WAS RECORDED, so `policy` cannot reach a merge call: the
        # chunk is refused, which is the whole point.
        self.assertIn(self.run_record().get("liveChecks", {})
                      .get(MISSION, {}).get("verdict"), ("", None))
        decision = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                            "--live-check", "pass")
        self.assertNotEqual(decision.returncode, 0)
        self.assertIn("NO live check is recorded", decision.stderr)
        # AND THE OBLIGATION IS `failed` AND STILL OUTSTANDING (S458's rule).
        rows = DL["queue_rows"](self.data)
        self.assertEqual([(r["mission"], r["status"]) for r in rows],
                         [(MISSION, "failed")])
        self.assertEqual([r["mission"] for r in DL["outstanding"](self.data)], [MISSION])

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
        self.assertEqual([(r["mission"], r["status"])
                          for r in DL["queue_rows"](self.data)],
                         [(MISSION, "satisfied")])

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
        self.assertEqual([(r["mission"], r["status"])
                          for r in DL["queue_rows"](self.data)],
                         [(MISSION, "satisfied")])

    def test_C7_CONTROL_evidence_deleted_after_the_fact_goes_RED(self):
        self.drive(FIXED)
        record, _ = self.verify("pass")
        self.assertEqual(record["exercised"]["screenshots"], 4)
        # The record still says pass, every clause still carries its verdict and
        # its observation — and the artefacts are gone. IT MUST GO RED.
        for shot in self.evidence.glob("*.png"):
            shot.unlink()
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("is not a file", str(caught.exception))
        self.assertIn("An absence of evidence is a RED, not a pass",
                      str(caught.exception))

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

    def test_D9_a_bugs_verdict_the_record_CONTRADICTS_is_refused(self):
        """An all-pass record and a `bugs` verdict cannot both be right."""
        self.drive(FIXED)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs")
        message = str(caught.exception)
        self.assertIn("the record says every done-line clause PASSES", message)
        self.assertIn("d1=pass, d2=pass", message)


# ===========================================================================
# E. `report.pictures: true` AS AN OBLIGATION WITH A LIFECYCLE
# ===========================================================================

class Obligation(Fixture):
    """E1-E8. S458's lifecycle, on the look. And the must-NOT-fire direction."""

    def test_E1_a_chunk_at_verify_owes_a_look_and_it_is_on_the_plan(self):
        kinds, result = self.plan_kinds()
        self.assertIn("pictures-due", kinds, result.stdout)
        self.assertIn("report.pictures is true", result.stdout)
        self.assertIn(MISSION, result.stdout)
        rows = DL["queue_rows"](self.data)
        self.assertEqual([(r["mission"], r["status"]) for r in rows],
                         [(MISSION, "unsatisfied")])
        self.assertEqual(rows[0]["queuedAt"], iso(START))

    def test_E2_MUST_NOT_FIRE_a_run_that_owes_nothing_raises_nothing(self):
        """The must-not-fire direction, which is the one that matters."""
        cases = {
            "pictures off": lambda: self.write_run(pictures=False),
            "nothing at verify": lambda: self.write_mission(stage="implement"),
            "already done": lambda: self.write_mission(stage="done"),
            "work order ended": lambda: self.write_run(ended=True),
        }
        for name, apply in cases.items():
            with self.subTest(case=name):
                self.setUp()
                apply()
                self.assertEqual(DL["due"](self.data), "")
                kinds, result = self.plan_kinds()
                self.assertNotIn("pictures-due", kinds, result.stdout)
                self.assertEqual(DL["queue_rows"](self.data), [])

    def test_E3_a_refused_look_fails_the_row_and_it_STAYS_outstanding(self):
        DL["reconcile"](self.data)
        DL["settle"](self.data, MISSION, "failed", "the gate refused it")
        rows = DL["queue_rows"](self.data)
        self.assertEqual(rows[0]["status"], "failed")
        self.assertEqual([r["mission"] for r in DL["outstanding"](self.data)], [MISSION])
        self.assertIn("pictures-due", self.plan_kinds()[0])
        # Only a satisfied row leaves the outstanding set.
        DL["settle"](self.data, MISSION, "satisfied", "recorded")
        self.assertEqual(DL["outstanding"](self.data), [])
        self.assertEqual(DL["due"](self.data), "")
        self.assertNotIn("pictures-due", self.plan_kinds()[0])

    def test_E4_an_unsatisfied_look_older_than_one_cadence_alarms(self):
        DL["reconcile"](self.data)
        # Inside one cadence: owed, but not late.
        early = DL["due"](self.data, now=START + CADENCE_SECONDS - 1)
        self.assertNotIn("OVERDUE", early)
        late = DL["due"](self.data, now=START + CADENCE_SECONDS + 60)
        self.assertIn("PICTURE OBLIGATION OVERDUE", late)
        self.assertIn(MISSION, late)
        self.assertIn(iso(START), late)
        self.assertIn("age 1860s", late)
        # On the channel that reaches the agent: the plan line, not a question.
        kinds, result = self.plan_kinds(now=START + CADENCE_SECONDS + 60)
        self.assertIn("pictures-due", kinds)
        self.assertIn("PICTURE OBLIGATION OVERDUE", result.stdout)

    def test_E5_a_failed_row_still_ages_out_and_says_it_was_refused(self):
        DL["reconcile"](self.data)
        DL["settle"](self.data, MISSION, "failed", "refused once")
        late = DL["due"](self.data, now=START + CADENCE_SECONDS + 60)
        self.assertIn("PICTURE OBLIGATION OVERDUE", late)
        self.assertIn("refused once already: " + MISSION, late)

    def test_E6_a_row_whose_age_cannot_be_told_is_OVERDUE_not_fine(self):
        DL["reconcile"](self.data)
        rows = DL["queue_rows"](self.data)
        rows[0]["queuedAt"] = "sometime last night"
        DL["save_rows"](self.data, rows)
        late = DL["due"](self.data, now=START + 10)
        self.assertIn("PICTURE OBLIGATION OVERDUE", late)
        self.assertIn("age CANNOT BE TOLD, which is overdue, not fine", late)

    def test_E7_the_alarm_is_a_print_and_never_a_captain_question(self):
        before = self.run_record()
        kinds, result = self.plan_kinds(now=START + CADENCE_SECONDS + 60)
        self.assertIn("pictures-due", kinds)
        after = self.run_record()
        self.assertEqual(after.get("questions"), before.get("questions"))
        self.assertNotIn("awaiting", result.stdout.lower())
        # Liveness and progress stay separate by construction (S458's rule): the
        # obligation never becomes a result record on a milestone.
        self.assertEqual(after.get("missions"), before.get("missions"))

    def test_E8_the_obligation_only_exists_where_pictures_were_asked_for(self):
        self.write_run(pictures=False)
        self.assertEqual(DL["reconcile"](self.data), [])
        self.write_run(pictures=True)
        self.assertEqual([r["mission"] for r in DL["reconcile"](self.data)], [MISSION])
        # Reconciling twice does not open a second row for the same chunk.
        self.assertEqual(DL["reconcile"](self.data), [])
        self.assertEqual(len(DL["queue_rows"](self.data)), 1)

    def test_E9_the_picture_obligation_shares_S458s_lock_and_clock(self):
        """One implementation, not two — the extension this session was told to make.

        Asserted by IDENTITY inside the module, not by reading the source: every
        primitive the obligation ages and locks with IS the object S458's
        publish.py exported, so there is no second clock to disagree with the
        first (which is exactly how S458's own fix round 1 bit)."""
        for name in ("stamp", "entry_age", "overdue_rows", "queue_lock",
                     "read_object", "write_object"):
            with self.subTest(primitive=name):
                self.assertIs(DL[name], DL["PUBLISH"][name])
        # And publish.py still exports the names S458's own suites bind to.
        for name in ("stamp", "entry_age", "overdue_rows", "queue_lock",
                     "overdue_entries", "queue_entries", "enqueue"):
            self.assertIn(name, PUBLISH)
        # S458's own callers are unaffected by the generalisation.
        with PUBLISH["queue_lock"](self.data):
            self.assertTrue((self.data / "standups/.publish-queue.lock").is_file())
        with DL["queue_lock"](self.data, DL["QUEUE_NAME"]):
            self.assertTrue((self.data / "standups/.picture-obligations.lock").is_file())
        # And a held obligation lock does not take `next` down with it.
        with DL["queue_lock"](self.data, DL["QUEUE_NAME"]):
            self.assertEqual(DL["due"](self.data), "")


# ===========================================================================
# F. THE KEY THIS IS ALL BUILT ON, AND THE VIEWPORTS IT DECLARES
# ===========================================================================

class Viewports(Fixture):
    """F1-F5. `report.pictures` is one of the seventeen keys S463 rescued."""

    def test_F1_a_run_that_declares_no_viewport_still_has_dimensions_asserted(self):
        self.write_run(viewports=None)
        views, source = DL["viewports"](self.run_record())
        self.assertEqual(source, "default")
        self.assertEqual(views, [{"name": "desktop", "width": 1280, "height": 800}])
        record = self.prepare()
        self.assertEqual(record["viewportsSource"], "default")
        # A default is RECORDED as a default; it is never passed off as a
        # declaration, and the dimensions are still checked.
        for number, row in enumerate(record["clauses"], 1):
            cid = row["id"]
            row["verdict"] = "pass"
            row["actions"] = [{"clause": cid, "step": 1, "action": "notes.py list",
                               "expect": "notes", "observed": "notes: 1"}]
            shot = self.evidence / f"{cid}.png"
            # d1's shot is PHONE-SIZED and labelled `desktop`: a real screenshot,
            # of the wrong viewport. d2's is the declared size, so the refusal
            # below can only be the dimension check and nothing else.
            shot.write_bytes(png(390, 844, "wrong") if number == 1
                             else png(1280, 800, "right"))
            row["screenshots"] = [{"viewport": "desktop", "path": shot.name,
                                   "observation": "looked"}]
        self.write_record(record)
        # S473 — THE DIMENSIONS ARE STILL MEASURED AND STILL SHOWN. d1's shot is
        # phone-sized and labelled `desktop`; that disagreement is now a
        # RECORDED FACT the captain can look at, not a refusal.
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        d1 = next(r for r in accepted["clauses"] if r["id"] == "d1")
        self.assertEqual(d1["screenshots"][0]["measured"],
                         {"width": 390, "height": 844, "format": "png",
                          "declared": "1280x800", "matchesDeclared": False,
                          "scale": None})
        d2 = next(r for r in accepted["clauses"] if r["id"] == "d2")
        self.assertIs(d2["screenshots"][0]["measured"]["matchesDeclared"], True)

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

    def test_F6_a_blocked_clause_says_what_blocked_it_and_is_never_a_pass(self):
        record = self.drive(FIXED)
        row = next(r for r in record["clauses"] if r["id"] == "d2")
        row["verdict"] = "blocked"
        row["reason"] = ""
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("blocked and says why nowhere", str(caught.exception))
        row["reason"] = "the fixture store is read-only in this environment"
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("d2 = blocked", str(caught.exception))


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
        # AND THE OBLIGATION IS NOT CLAIMED AS DISCHARGED. Nothing settled a row
        # at all, so the next `reconcile` opens it `unsatisfied` and `next` goes
        # on asking — which is right: a run with no done-line has had nothing
        # checked against one.
        self.assertEqual(DL["queue_rows"](self.data), [])
        DL["reconcile"](self.data)
        self.assertEqual([(r["mission"], r["status"])
                          for r in DL["queue_rows"](self.data)],
                         [(MISSION, "unsatisfied")])

    def test_G4_bugs_with_no_record_at_all_is_recorded_and_NAMED(self):
        record, warnings = self.verify("bugs")
        self.assertIsNone(record)
        self.assertEqual(len(warnings), 1)
        self.assertIn("EVERY CLAUSE UNVERIFIED", warnings[0])
        # ...while `pass` on the same absence is still a hard red.
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("no per-clause record", str(caught.exception))

    def test_G5_bugs_still_refuses_what_it_can_PROVE_wrong(self):
        """The softening must not have opened the hole it was softening around."""
        record = self.drive(DEFECT)
        self.route(record, "d2", "logged-bug")
        # (a) a clause claiming PASS with no artefact behind it
        row = next(r for r in record["clauses"] if r["id"] == "d1")
        row["screenshots"] = []
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs")
        self.assertIn("clause d1 is recorded PASS with no evidence anybody looked",
                      str(caught.exception))
        # (b) a failing clause routed down the wrong channel
        record = self.drive(DEFECT)
        self.route(record, "d2", "bug-mission")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs")
        self.assertIn("NEVER BY THE AGENT'S PREFERENCE", str(caught.exception))
        # (c) a failing clause with no routing at all
        record = self.drive(DEFECT)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs")
        self.assertIn("clause d2 routing", str(caught.exception))

    def test_G6_a_partly_filled_record_keeps_the_obligation_OUTSTANDING(self):
        record = self.drive(DEFECT)
        next(r for r in record["clauses"] if r["id"] == "d1")["verdict"] = None
        self.route(record, "d2", "logged-bug")
        accepted, warnings = self.verify("bugs")
        self.assertEqual(accepted["exercised"]["unverified"], ["d1"])
        self.assertEqual(accepted["exercised"]["verdicts"], {"d2": "fail"})
        self.assertTrue(any("clause d1 has NO VERDICT" in w for w in warnings), warnings)
        # The run still owes a look at d1, so `next` must keep asking.
        DL["reconcile"](self.data)
        self.assertEqual([r["mission"] for r in DL["outstanding"](self.data)], [MISSION])
        self.assertIn("pictures-due", self.plan_kinds()[0])

    def test_G7_PASS_is_unchanged_by_the_fix(self):
        """The control: everything round 1 got right is still exactly as strict."""
        self.drive(FIXED)
        record, warnings = self.verify("pass")
        self.assertEqual(record["exercised"]["verdicts"], {"d1": "pass", "d2": "pass"})
        self.assertEqual(record["exercised"]["unverified"], [])
        self.assertEqual(warnings, [])
        for breakage, expected in (
                ("no-verdict", "clause d2 has NO VERDICT"),
                ("no-shot", "A VERDICT WITH NO ARTEFACT IS REFUSED"),
                ("no-actions", "no action sequence"),
                ("wrong-clause", "EVERY STEP SAYS WHICH CLAUSE IT EXERCISED")):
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
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify("pass")
                self.assertIn(expected, str(caught.exception))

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

    def test_H4_policy_cannot_answer_merge_off_a_pass_whose_evidence_has_gone(self):
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.merge_order()
        self.fill_checks()
        self.drive(FIXED)
        done = self.cli("live-check", "done", MISSION, "--verdict", "pass")
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        # CONTROL FIRST, AND IT IS THE HALF THAT MATTERS: with the evidence
        # present this reaches a real merge call. A gate that refused
        # everything would pass the test below and close nothing.
        clean = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                         "--live-check", "pass")
        self.assertEqual(clean.returncode, 0, clean.stderr + clean.stdout)
        self.assertIn("ACTION: merge", clean.stdout)
        self.assertEqual([(r["mission"], r["status"])
                          for r in DL["queue_rows"](self.data)],
                         [(MISSION, "satisfied")])
        # Now delete the artefacts and CHANGE NOTHING ELSE. The recorded
        # verdict still says pass; the pictures it rests on are gone.
        removed = sorted(self.evidence.glob("*.png"))
        self.assertEqual(len(removed), 4)
        for shot in removed:
            shot.unlink()
        stale = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                         "--live-check", "pass")
        self.assertNotEqual(stale.returncode, 0, stale.stdout)
        self.assertNotIn("ACTION: merge", stale.stdout)
        self.assertIn("NO LONGER STANDS UP", stale.stderr)
        # By clause id, from the one checker — not a second, vaguer one.
        self.assertIn("clause d1 screenshot 1", stale.stderr)
        self.assertIn("An absence of evidence is a RED, not a pass", stale.stderr)
        # AND THE OBLIGATION RE-OPENS, so `next` keeps asking.
        self.assertEqual([(r["mission"], r["status"])
                          for r in DL["queue_rows"](self.data)],
                         [(MISSION, "failed")])
        self.assertIn("pictures-due", self.plan_kinds()[0])

    def test_H5_reconcile_re_opens_a_satisfied_row_whose_artefacts_have_gone(self):
        self.drive(FIXED)
        self.verify("pass")
        DL["settle"](self.data, MISSION, "satisfied", "recorded")
        # MUST NOT FIRE: with the evidence intact a re-check leaves the row
        # alone and `next` stays quiet. This is the direction row 62 paid for.
        self.assertEqual(DL["reconcile"](self.data), [])
        self.assertEqual([(r["mission"], r["status"])
                          for r in DL["queue_rows"](self.data)],
                         [(MISSION, "satisfied")])
        self.assertEqual(DL["due"](self.data), "")
        self.assertNotIn("pictures-due", self.plan_kinds()[0])
        # Delete the artefacts. The row still SAYS satisfied; it is re-measured
        # against disk and RE-OPENS, by a component that did not write it.
        for shot in self.evidence.glob("*.png"):
            shot.unlink()
        reopened = DL["reconcile"](self.data)
        self.assertEqual([r["mission"] for r in reopened], [MISSION])
        rows = DL["queue_rows"](self.data)
        self.assertEqual([(r["mission"], r["status"]) for r in rows],
                         [(MISSION, "failed")])
        self.assertIn("RE-OPENED", rows[0]["detail"])
        self.assertIn("is not a file", rows[0]["detail"])
        # `failed` is OUTSTANDING: it ages, it alarms and it is on the plan.
        self.assertEqual([r["mission"] for r in DL["outstanding"](self.data)],
                         [MISSION])
        self.assertIn("report.pictures is true", DL["due"](self.data))
        self.assertIn("pictures-due", self.plan_kinds()[0])

    def test_H6_the_gate_and_the_re_check_refuse_the_SAME_things(self):
        """Two checkers is how the two drift apart — so this measures BEHAVIOUR.

        An earlier draft of this test asserted that `reverify` resolved
        `clause_evidence` out of the module's own globals, and an ablation that
        gave `reverify` its own second checker WALKED STRAIGHT PAST IT. An
        identity assertion proves a name is bound, not that the code calls it,
        and a re-check that was fractionally more generous than the gate is
        exactly the hole this fix exists to close. So the gate and the re-check
        are pointed at the SAME broken records and are required to refuse each
        one, with the same named reason.
        """
        cases = {
            "the file is gone": ("is not a file", lambda path: path.unlink()),
            "the file is empty": ("is empty", lambda path: path.write_bytes(b"")),
        }
        for name, (expected, break_it) in cases.items():
            with self.subTest(case=name):
                self.setUp()
                self.drive(FIXED)
                # THE CONTROL, EVERY TIME: both accept the intact record. A
                # re-check that refused everything would pass the half below
                # and close nothing.
                accepted, _ = self.verify("pass")
                self.assertEqual(accepted["exercised"]["screenshots"], 4)
                _, summary = DL["reverify"](self.run_record(), MISSION,
                                            self.evidence)
                self.assertEqual(summary["screenshots"], 4)
                self.assertEqual(len(summary["files"]), 4)
                break_it(self.evidence / "d1-phone.png")
                with self.assertRaises(DL["Refused"]) as gate:
                    self.verify("pass")
                with self.assertRaises(DL["Refused"]) as recheck:
                    DL["reverify"](self.run_record(), MISSION, self.evidence)
                self.assertIn(expected, str(gate.exception))
                # NOT MERELY "both refused" — THE SAME REFUSAL, WORD FOR WORD.
                # A re-check that refused for a different reason, or in a
                # different voice, is a second checker whatever it is called,
                # and the drift would start at the first message that only one
                # of them knew how to produce.
                self.assertEqual(str(gate.exception), str(recheck.exception))
                self.assertIn("d1-phone.png", str(recheck.exception))

    def test_H7_an_unenforced_done_line_is_still_not_a_refusal_on_the_re_check(self):
        """The fact that earned this file's FIRST fix round, re-asserted here.

        A work order that states no done-line has nothing for the re-check to
        measure. That is a different fact from "the answer is missing", it gets
        its own exception and its own exit status, and `policy` says it out loud
        instead of refusing — because refusing every repo briefed before S464 is
        how round 1 was earned.
        """
        record = self.run_record()
        del record["workOrder"]["fields"]["done_when"]
        self.save(self.data / "autopilot.json", record)
        with self.assertRaises(DL["NoDoneLine"]):
            DL["reverify"](self.run_record(), MISSION, self.evidence)
        done_line = subprocess.run(
            ["python3", str(SOURCE / "skills/lcars-eeh/done-line.py"), "recheck",
             str(self.data / "autopilot.json"), MISSION, str(self.evidence)],
            capture_output=True, text=True, env=self.env, cwd=self.repo)
        self.assertEqual(done_line.returncode, 3, done_line.stderr)
        self.assertIn("UNENFORCED", done_line.stderr)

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
        # THE ACTION STILL STANDS, and the gap is NAMED rather than discovered.
        self.assertIn("ACTION: merge", answered.stdout)
        self.assertIn("NO DONE-LINE WAS ENFORCED", answered.stdout)
        self.assertNotIn("NO LONGER STANDS UP", answered.stderr)


# ===========================================================================
# J. S473 — THE OBLIGATION IS PER CLAUSE, AND "NO PICTURE" IS A RECORDED
#    DECISION, NEVER A SILENT SKIP
# ===========================================================================
#
# THE CAPTAIN RAISED THE GAP HIMSELF: *"what about cases that are API-based,
# where the UI didn't change at all? My worry is this creates a situation where
# the thing always expects some level of UI."* MEASURED, AND HE WAS RIGHT:
# `report.pictures` is read from `report_fields(run)` — RUN-LEVEL, with no
# per-clause opt-out anywhere in the file. An API-only run is fine (the default
# is false), but a MIXED run — UI screens and an API enhancement under one work
# order with pictures on — demanded a screenshot of the API clause too.
#
# ⚠ AND THE HOLE IT OPENS IS THE ONE THAT MATTERS: a clause must not dodge the
# requirement by CLAIMING no visual surface when it has one. So the declaration
# is TRUSTED AND LEAVES A RECEIPT — the ECH declares it, the gate records the
# declaration with its reason and makes it visible on the surfaces the captain
# reads. A validator that decided for itself whether a clause "really" has a UI
# would be Number One again, and Number One was a disaster.

class PerClauseSurface(Fixture):
    """J1-J8. The mixed run passes; the silent skip does not exist."""

    API_REASON = ("this clause is an HTTP API enhancement with no visual surface; "
                  "exercised with `notes.py list` and its stdout is recorded above")

    def api_clause(self, record, cid="d2", reason=None, surface=False, shots=None):
        row = next(r for r in record["clauses"] if r["id"] == cid)
        row["visualSurface"] = surface
        if reason is not None:
            row["noPictureReason"] = reason
        for view in VIEWPORTS:
            shot = self.evidence / f"{cid}-{view['name']}.png"
            if shot.exists():
                shot.unlink()
        row["screenshots"] = shots if shots is not None else []
        self.write_record(record)
        return row

    def test_J1_a_clause_with_no_visual_surface_passes_on_what_it_drove(self):
        """THE MIXED RUN, WHICH IS WHY THIS SESSION RUNS BEFORE THE CAPSTONE.

        d1 is a UI clause with its pictures; d2 is the API clause. One work
        order, `report.pictures: true`, and the API clause reaches done on its
        exercised action sequence ALONE.
        """
        record = self.drive(FIXED)
        self.api_clause(record, reason=self.API_REASON)
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["exercised"]["verdicts"],
                         {"d1": "pass", "d2": "pass"})
        # TWO shots, not four, and the record says WHY the other two are absent.
        self.assertEqual(accepted["exercised"]["screenshots"], 2)
        self.assertEqual(accepted["exercised"]["noVisualSurface"],
                         {"d2": self.API_REASON})
        # And d1 — the UI clause in the same record — is untouched by it.
        d1 = next(r for r in accepted["clauses"] if r["id"] == "d1")
        self.assertEqual(len(d1["screenshots"]), 2)
        self.assertIsNone(d1.get("visualSurface"))
        PROOF_SURFACE.add("a MIXED run's API clause reaches done on its "
                          "exercised action sequence alone")

    def test_J2_MUST_NOT_FIRE_a_ui_clause_still_cannot_pass_unexercised(self):
        """THE CONTROL THAT MATTERS. Removing the prescription must not remove

        the obligation: a clause that declares NOTHING and shows NOTHING is
        still refused, by its own id, exactly as S464 refused it.
        """
        record = self.drive(FIXED)
        self.api_clause(record, surface=None, reason="")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        message = str(caught.exception)
        self.assertIn("clause d2 is recorded PASS with no evidence anybody looked",
                      message)
        self.assertIn("A VERDICT WITH NO ARTEFACT IS REFUSED", message)
        # Declaring the clause DOES have a visual surface is the same refusal —
        # saying "yes it has a UI" is not a way out of showing it.
        self.api_clause(record, surface=True, reason=self.API_REASON)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("clause d2 is recorded PASS with no evidence anybody looked",
                      str(caught.exception))
        PROOF_SURFACE.add("a UI clause with no declaration still cannot pass "
                          "unexercised")

    def test_J3_THE_SILENT_SKIP_a_no_picture_claim_with_no_reason_is_refused(self):
        """*"This needs no picture" must be a RECORDED, VISIBLE DECISION that

        reaches the report, NEVER A SILENT SKIP.* The declaration is trusted —
        and it is refused when it leaves no receipt, which is the only thing
        standing between "trust with a receipt" and "a flag that turns the gate
        off".
        """
        record = self.drive(FIXED)
        for empty in (None, "", "   "):
            with self.subTest(reason=empty):
                self.api_clause(record, reason="" if empty is None else empty)
                if empty is None:
                    row = next(r for r in record["clauses"] if r["id"] == "d2")
                    row.pop("noPictureReason", None)
                    self.write_record(record)
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify("pass")
                message = str(caught.exception)
                self.assertIn("clause d2 declares it has NO VISUAL SURFACE", message)
                self.assertIn("IS A SILENT SKIP", message)
                self.assertIn("noPictureReason", message)
        PROOF_SURFACE.add("a wrongly-silent no-picture claim is REFUSED, so the "
                          "declaration can never be a silent skip")

    def test_J4_the_declaration_REACHES_THE_READER_through_the_real_verbs(self):
        """ARRIVAL, NOT COMPOSITION. A signal composed and dropped at render is

        the defect wearing a hat (S471 did exactly that), so this drives the
        REAL surfaces — `live-check done`'s own readout and `ech.sh report`'s
        looked-at block — and asserts the decision ARRIVES on both.
        """
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.fill_checks()
        record = self.drive(FIXED)
        self.api_clause(record, reason=self.API_REASON)
        done = self.cli("live-check", "done", MISSION, "--verdict", "pass")
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        # READER ONE: the verb's own readout, which is what a seat sees.
        self.assertIn("NO VISUAL SURFACE DECLARED", done.stdout)
        self.assertIn(self.API_REASON, done.stdout)
        # READER TWO: the HTML the captain reads later, cold, after a merge he
        # may have delegated — *"if I go back and look at it later on, I want
        # to make sure I can be convinced too."*
        report = self.cli("report")
        self.assertEqual(report.returncode, 0, report.stderr)
        page = self.data / "autopilot/report.html"
        self.assertTrue(page.is_file(), report.stdout)
        html = page.read_text()
        self.assertIn("NO VISUAL SURFACE DECLARED", html, report.stdout)
        self.assertIn(self.API_REASON, html)
        PROOF_SURFACE.add("the no-visual-surface decision ARRIVES on the real "
                          "verb readout and on the HTML the captain reads later")

    fill_checks = PlantedDefect.fill_checks
    remove_worktrees = PlantedDefect.remove_worktrees

    def test_J5_a_visualSurface_that_is_not_a_yes_or_a_no_is_refused(self):
        record = self.drive(FIXED)
        self.api_clause(record, surface="no", reason=self.API_REASON)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("`visualSurface` must be true or false", str(caught.exception))

    def test_J6_the_RE_CHECK_applies_the_same_per_clause_rule(self):
        """One checker, called twice — S464's own fix-round-1 rule, kept.

        `policy` and `reconcile` re-run `clause_evidence` later; a re-check that
        did not know about the declaration would re-open an obligation the gate
        had correctly discharged, and the run would never be able to finish.
        """
        record = self.drive(FIXED)
        self.api_clause(record, reason=self.API_REASON)
        self.verify("pass")
        _, summary = DL["reverify"](self.run_record(), MISSION, self.evidence)
        self.assertEqual(summary["screenshots"], 2)
        self.assertEqual(summary["clauses"], ["d1", "d2"])
        # AND THE RE-CHECK CARRIES THE RECEIPT TOO. `recheck` is what `policy`
        # runs before a merge, and its JSON is the audit record of that
        # certification — a re-check that certified the chunk without saying
        # which clause was excused is the silent skip at the merge gate.
        # (MEASURED: ablating this field reddened NOTHING until this line
        # existed, and a guard whose ablation reddens nothing is not a guard.)
        self.assertEqual(summary["noVisualSurface"], {"d2": self.API_REASON})
        # And the silent skip is refused on the re-check too, in the same words.
        row = next(r for r in self.record_on_disk()["clauses"] if r["id"] == "d2")
        broken = self.record_on_disk()
        next(r for r in broken["clauses"] if r["id"] == "d2")["noPictureReason"] = ""
        self.write_record(broken)
        with self.assertRaises(DL["Refused"]) as recheck:
            DL["reverify"](self.run_record(), MISSION, self.evidence)
        self.assertIn("IS A SILENT SKIP", str(recheck.exception))
        self.assertEqual(row["noPictureReason"], self.API_REASON)

    def test_J7_the_brief_TELLS_the_seat_the_declaration_exists(self):
        """A way out nobody is told about is not a way out — it is a stall.

        S472's fix moved a circle one surface over; the cure is that the
        surface which states the obligation also states how to discharge it.
        """
        self.prepare()
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            DL["brief"](self.evidence / "done-line.json")
        printed = buffer.getvalue()
        self.assertIn("visualSurface", printed)
        self.assertIn("noPictureReason", printed)
        self.assertIn("no visual surface", printed.lower())

    def test_J8_a_FAILING_clause_is_routed_with_EVIDENCE_not_an_assertion(self):
        """THE THIRTEENTH REFUSAL, SOFTENED AND NOT DELETED. The substance is

        his standard — a bug is routed with EVIDENCE, never an assertion — and
        it stays. The word *picture* was the prescription and it goes.
        """
        record = self.drive(DEFECT)
        row = next(r for r in record["clauses"] if r["id"] == "d2")
        self.assertEqual(row["verdict"], "fail")
        self.api_clause(record, surface=None, reason="")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("bugs")
        message = str(caught.exception)
        self.assertIn("clause d2 is recorded FAIL with no evidence anybody looked",
                      message)
        self.assertIn("NEVER WITH AN ASSERTION", message)
        self.assertNotIn("with the picture that shows it", message)
        # AND THE WAY OUT IS THE SAME ONE: an API clause that failed is routed
        # on what it drove, with the decision recorded.
        self.api_clause(record, reason=self.API_REASON)
        self.route(record, "d2", "logged-bug")
        accepted, _ = self.verify("bugs")
        self.assertEqual(accepted["exercised"]["noVisualSurface"],
                         {"d2": self.API_REASON})

    CLI_REASON = ("this whole chunk is the `notes.py` HTTP/CLI surface and has no "
                  "screen at all; exercised end to end and its stdout is recorded "
                  "against every step above")

    def test_J9_the_PURE_API_RUN_every_clause_excused_reaches_done(self):
        """⚠ THE CAPTAIN'S OWN NAMED CASE, AND THE SESSION'S HEADLINE DELIVERABLE.

        *"What about cases that are API-based, where the UI didn't change at
        all?"* — a run where EVERY clause honestly declares no visual surface
        and NOT ONE screenshot exists. J1 only ever covered one excused clause
        inside a MIXED run, so the run-wide allowance that makes the pure case
        possible was carried by nothing: FIX ROUND 1 MEASURED IT, and reverting
        BOTH halves of it (`len(no_surface) < len(verdicts)` in `verify` and
        `len(no_surface) < len(checked)` in `reverify`) back to HEAD's
        strictness left all 81 tests green. A future session could reintroduce
        his stall and this suite would have said nothing.

        Both halves are asserted here, because `policy` runs the re-check
        before a merge: a gate that passes the API-only run and a re-check that
        re-opens it is the stall moved one surface over (S472's own defect).
        """
        record = self.drive(FIXED)
        for cid in ("d1", "d2"):
            self.api_clause(record, cid=cid, reason=self.CLI_REASON)
        for row in self.record_on_disk()["clauses"]:
            self.assertEqual(row["screenshots"], [], row["id"])

        # HALF ONE — THE GATE. `report.pictures` is TRUE and there is not one
        # picture in the run, and that is a PASS, not the red it was at HEAD.
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["verdict"], "pass")
        self.assertEqual(accepted["exercised"]["screenshots"], 0)
        self.assertTrue(accepted["exercised"]["pictures"],
                        "the run must still be one that ASKED for pictures, or "
                        "this proves nothing about the allowance")
        self.assertEqual(accepted["exercised"]["verdicts"],
                         {"d1": "pass", "d2": "pass"})
        # THE RECEIPT IS ON EVERY CLAUSE — the whole point is that a run with no
        # pictures is readable, not that it is quiet.
        self.assertEqual(accepted["exercised"]["noVisualSurface"],
                         {"d1": self.CLI_REASON, "d2": self.CLI_REASON})

        # HALF TWO — THE RE-CHECK, which is what `policy` certifies a merge on.
        _, summary = DL["reverify"](self.run_record(), MISSION, self.evidence)
        self.assertEqual(summary["screenshots"], 0)
        self.assertEqual(summary["clauses"], ["d1", "d2"])
        self.assertEqual(summary["noVisualSurface"],
                         {"d1": self.CLI_REASON, "d2": self.CLI_REASON})

        # AND IT IS NOT A HOLE. One clause dropping its declaration puts the
        # run straight back to the run-wide red, so "every clause excused" is
        # an allowance for the honest case and not an off switch.
        broken = self.record_on_disk()
        row = next(r for r in broken["clauses"] if r["id"] == "d1")
        row.pop("visualSurface", None)
        row.pop("noPictureReason", None)
        self.write_record(broken)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("no evidence anybody looked", str(caught.exception))
        PROOF_SURFACE.add("the PURE API-ONLY run — every clause excused, zero "
                          "screenshots — reaches done at the gate AND on the "
                          "re-check")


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
        # The re-check agrees — one rule, two callers.
        _, summary = DL["reverify"](self.run_record(), MISSION, self.evidence)
        self.assertEqual(summary["screenshots"], 4)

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
        # MUST STILL FIRE: the done-line itself changing IS still a red.
        self.write_run(done="Something else entirely happens.")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("a question nobody is asking any more", str(caught.exception))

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

    def test_K5_MUST_NOT_FIRE_none_of_the_kept_obligations_moved(self):
        """THE WHOLE POINT OF THE SESSION, ASSERTED AS ONE BLOCK: the twelve

        prescriptions are gone and THE OBLIGATIONS ARE NOT. Each of these is a
        refusal S464 earned and S473 was told to leave alone.
        """
        kept = {
            "no action sequence at all": (
                "recorded as data or it did not happen",
                lambda record: [row.__setitem__("actions", [])
                                for row in record["clauses"]]),
            "a screenshot nobody read": (
                "A SCREENSHOT IS LOOKED AT, NOT MERELY PRODUCED",
                lambda record: record["clauses"][0]["screenshots"][0].__setitem__(
                    "observation", "  ")),
            "a clause with no verdict": (
                "an absence of evidence is a RED, not a pass",
                lambda record: record["clauses"][1].__setitem__("verdict", None)),
            "a step that names no clause": (
                "EVERY STEP SAYS WHICH CLAUSE IT EXERCISED",
                lambda record: [a.pop("clause", None)
                                for a in record["clauses"][1]["actions"]]),
        }
        for name, (expected, break_it) in kept.items():
            with self.subTest(obligation=name):
                self.setUp()
                record = self.drive(FIXED)
                break_it(record)
                self.write_record(record)
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify("pass")
                self.assertIn(expected, str(caught.exception))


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


class MissionOwnsItsSlice(Fixture):
    """L1-L10. Tonight's exact shape: seven clauses, three owned, four not."""

    # The capstone's own seven, shortened. d1-d3 are what an initialization
    # chunk really delivers; d4-d7 are finished-game behaviour its PRD's *Out
    # of Scope* forbids it from touching.
    SEVEN = [
        {"id": "d1", "text": "Open Expert and the grid renders 30x16."},
        {"id": "d2", "text": "A left click reveals a cell."},
        {"id": "d3", "text": "The counter and the timer render at their start values."},
        {"id": "d4", "text": "Chording a satisfied number opens its neighbours."},
        {"id": "d5", "text": "Chording a wrong flag loses the game."},
        {"id": "d6", "text": "Losing reveals every mine."},
        {"id": "d7", "text": "New game resets the timer to 0 and the counter to 99."},
    ]
    NOT_MINE = ("chunk M2 (the game engine) owns this clause; this initialization "
                "chunk delivers the board and its PRD's Out of Scope forbids chording, "
                "loss and reset, so nothing here could prove it")

    def seven_clause_run(self, rewrite=True):
        """Prepare a 7-clause record and drive the 3 clauses this chunk owns.

        `rewrite=False` for the real-verb test: `write_run` saves autopilot.json
        WHOLESALE, so calling it after `live-check` has prepared its targets
        wipes them and the verb refuses with "enumerate every prepared target".
        """
        if rewrite:
            self.write_run(clauses=self.SEVEN)
        self.runs = getattr(self, "runs", 0) + 1
        record = self.prepare()
        driver = Driver(self.product(FIXED), self.work / f"own{self.runs}",
                        self.evidence, VIEWPORTS)
        driver.workdir.mkdir(parents=True, exist_ok=True)
        driver.clause(record, "d1", [(("add", "milk"), "added: milk")])
        driver.clause(record, "d2", [(("list",), "- milk")])
        driver.clause(record, "d3", [(("add", "bread"), "notes: 2")])
        self.write_record(record)
        return record

    def disown(self, record, ids=("d4", "d5", "d6", "d7"), reason=None,
               owned=False, verdict="blocked"):
        for cid in ids:
            row = next(r for r in record["clauses"] if r["id"] == cid)
            row["owned"] = owned
            if reason is not None:
                row[NOT_OWNED_REASON] = reason
            if verdict is not None:
                row["verdict"] = verdict
                row["reason"] = "not delivered by this chunk"
        self.write_record(record)
        return record

    # -- L1. THE DEFECT ---------------------------------------------------

    def test_L1_an_intermediate_chunk_passes_on_the_clauses_it_owns(self):
        """TONIGHT'S EXACT SHAPE, AND IT IS THE ONE THAT WAS IMPOSSIBLE.

        Seven clauses in the work order's `done_when`; this Mission owns three,
        disowns four WITH RECEIPTS, and records `pass`. Before the cure this
        raised "you asked to record PASS and the per-clause record does not say
        pass: d4 = blocked; ...".
        """
        record = self.seven_clause_run()
        self.disown(record, reason=self.NOT_MINE)
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["verdict"], "pass")
        summary = accepted["exercised"]
        # THE RECORD NAMES THE FOUR AS DISOWNED, WITH WHY, AND NEVER AS PASSED.
        self.assertEqual(sorted(summary["disowned"]), ["d4", "d5", "d6", "d7"])
        self.assertEqual(set(summary["disowned"].values()), {self.NOT_MINE})
        self.assertEqual(summary["owned"], ["d1", "d2", "d3"])
        self.assertEqual(summary["ownedJudged"], ["d1", "d2", "d3"])
        self.assertEqual(summary["verdicts"], {
            "d1": "pass", "d2": "pass", "d3": "pass",
            "d4": "blocked", "d5": "blocked", "d6": "blocked", "d7": "blocked"})
        # A READER CAN TELL "3 OF THE 3 IT OWNS" FROM "7 CLAUSES PASSED".
        self.assertEqual(summary["clauses"], 7)
        self.assertEqual(len(summary["owned"]), 3)
        for cid in ("d4", "d5", "d6", "d7"):
            row = next(r for r in accepted["clauses"] if r["id"] == cid)
            self.assertIs(row["owned"], False)
            self.assertEqual(row[NOT_OWNED_REASON], self.NOT_MINE)
            self.assertNotEqual(row["verdict"], "pass")
        PROOF_SURFACE.add("an INTERMEDIATE CHUNK of a multi-chunk run records a "
                          "live-check pass on the clauses it owns, with the four it "
                          "disowns named and receipted")

    # -- L2-L6, L8. THE CONTROLS, WHICH ARE WHY THIS IS NOT A HOLE ---------

    def test_L2_MUST_NOT_FIRE_disowning_a_clause_with_no_reason_is_refused(self):
        """THE CONTROL THAT MATTERS MOST. A Mission that could shrug off a

        clause it really owns without a word is the exact fault the row exists
        to stop, and it is refused by clause id — missing, empty and blank all.
        """
        for reason in ("", "   ", None):
            with self.subTest(reason=reason):
                self.setUp()
                record = self.seven_clause_run()
                if reason is None:
                    for cid in ("d4", "d5", "d6", "d7"):
                        row = next(r for r in record["clauses"] if r["id"] == cid)
                        row.pop(NOT_OWNED_REASON, None)
                    self.disown(record, reason=None)
                else:
                    self.disown(record, reason=reason)
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify("pass")
                message = str(caught.exception)
                self.assertIn("clause d4 is DISOWNED", message)
                self.assertIn("AN UNRECORDED DECISION IS A SILENT SKIP", message)
        PROOF_SURFACE.add("a disownership with NO RECEIPT is REFUSED, so the "
                          "declaration can never be a silent skip")

    def test_L3_MUST_NOT_FIRE_an_owned_blocked_clause_still_refuses_a_pass(self):
        """THE OTHER HALF OF THE GOLD BAR. Disowning four does not buy a pass

        on a fifth the Mission never disowned: `pass` still means every clause
        it OWNS passed, and the refusal names the owned one, not the four.
        """
        record = self.seven_clause_run()
        self.disown(record, reason=self.NOT_MINE)
        d3 = next(r for r in record["clauses"] if r["id"] == "d3")
        d3["verdict"] = "blocked"
        d3["reason"] = "the store would not open"
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        message = str(caught.exception)
        self.assertIn("the per-clause record does not say pass: d3 = blocked", message)
        # AND IT SAYS WHICH ONES ARE NOT THE PROBLEM, so a seat is not sent
        # hunting through the four it correctly disowned.
        self.assertIn("d4, d5, d6, d7", message)
        self.assertNotIn("d4 = blocked", message)
        # A FAILING OWNED CLAUSE IS REFUSED THE SAME WAY.
        self.setUp()
        record = self.seven_clause_run()
        self.disown(record, reason=self.NOT_MINE)
        d2 = next(r for r in record["clauses"] if r["id"] == "d2")
        d2["verdict"] = "fail"
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("d2 = fail", str(caught.exception))
        PROOF_SURFACE.add("a clause this Mission OWNS, blocked or failing, still "
                          "refuses a pass after four others are disowned")

    def test_L4_MUST_NOT_FIRE_a_run_with_no_disownership_is_unchanged(self):
        """THE REGRESSION CONTROL. Every existing run declares nothing, so

        nothing about it may move: silence means OWNED, the summary says so,
        and the readout does not grow a line about ownership it has no reason
        to print.
        """
        record = self.drive(FIXED)
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        summary = accepted["exercised"]
        self.assertEqual(summary["disowned"], {})
        self.assertEqual(summary["owned"], ["d1", "d2"])
        for row in accepted["clauses"]:
            self.assertIsNone(row.get("owned"))
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            DL["exercised"](self.evidence / "done-line.json")
        self.assertNotIn("DISOWNED", printed.getvalue())
        self.assertNotIn("OWNED BY THIS MISSION", printed.getvalue())
        # And the re-check that certifies the merge says the same.
        _, recheck = DL["reverify"](self.run_record(), MISSION, self.evidence)
        self.assertEqual(recheck["disowned"], {})
        self.assertEqual(recheck["owned"], ["d1", "d2"])

    def test_L5_MUST_NOT_FIRE_a_disowned_clause_cannot_carry_pass_or_fail(self):
        """A claim about work the Mission has just said is not its slice. A

        `pass` on a disowned clause is the overclaim this row exists to stop
        wearing modesty; a `fail` routes a finding nobody here owns.
        """
        for decided in ("pass", "fail"):
            with self.subTest(verdict=decided):
                self.setUp()
                record = self.seven_clause_run()
                self.disown(record, ids=("d4",), reason=self.NOT_MINE,
                            verdict=decided)
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify("pass")
                message = str(caught.exception)
                self.assertIn("clause d4 is DISOWNED", message)
                self.assertIn(decided.upper(), message)

    def test_L6_MUST_NOT_FIRE_an_owned_flag_that_is_not_a_yes_or_a_no(self):
        record = self.seven_clause_run()
        self.disown(record, ids=("d4",), reason=self.NOT_MINE, owned="no")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("`owned` must be true or false", str(caught.exception))

    def test_L8_MUST_NOT_FIRE_a_mission_that_disowns_everything_is_refused(self):
        """A chunk that owns no clause of the done-line has no live-check to

        pass, and must be told THAT rather than "silence is not a pass", which
        would send it off to invent actions for clauses it correctly disowned.
        """
        record = self.seven_clause_run()
        self.disown(record, ids=tuple(c["id"] for c in self.SEVEN),
                    reason=self.NOT_MINE)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("OWNS NONE", str(caught.exception))

    # -- L7. THE RE-CHECK, WHICH IS WHAT CERTIFIES THE MERGE ---------------

    def test_L7_the_recheck_agrees_with_the_gate_and_re_measures_the_receipt(self):
        """FIX ROUND 1's RULE, HELD: the component that recorded the pass is

        not the component that certifies it later. `policy` and `reconcile`
        call `reverify`, so the declaration is re-measured there — a receipt
        deleted out of the record AFTER the gate accepted it is a RED.
        """
        record = self.seven_clause_run()
        self.disown(record, reason=self.NOT_MINE)
        accepted, _ = self.verify("pass")
        _, summary = DL["reverify"](self.run_record(), MISSION, self.evidence)
        self.assertEqual(summary["verdict"], "pass")
        self.assertEqual(sorted(summary["disowned"]), ["d4", "d5", "d6", "d7"])
        self.assertEqual(summary["owned"], ["d1", "d2", "d3"])
        self.assertEqual(summary["clauses"], ["d1", "d2", "d3"])
        # NOW DELETE THE RECEIPT behind the gate's back, as a teardown or a
        # hand-edit would, and the certifier goes red.
        on_disk = self.record_on_disk()
        next(r for r in on_disk["clauses"]
             if r["id"] == "d5")[NOT_OWNED_REASON] = ""
        self.write_record(on_disk)
        with self.assertRaises(DL["Refused"]) as caught:
            DL["reverify"](self.run_record(), MISSION, self.evidence)
        self.assertIn("clause d5 is DISOWNED", str(caught.exception))
        # And a `pass` pasted onto a disowned clause afterwards is red too.
        on_disk = self.record_on_disk()
        row = next(r for r in on_disk["clauses"] if r["id"] == "d5")
        row[NOT_OWNED_REASON] = self.NOT_MINE
        row["verdict"] = "pass"
        self.write_record(on_disk)
        with self.assertRaises(DL["Refused"]) as caught:
            DL["reverify"](self.run_record(), MISSION, self.evidence)
        self.assertIn("DISOWNED", str(caught.exception))
        PROOF_SURFACE.add("the disownership is RE-MEASURED by the re-check that "
                          "certifies the merge, not only by the component that "
                          "wrote it")

    # -- L9, L10. ARRIVAL ON THE SURFACES A READER ACTUALLY READS ----------

    def test_L9_the_owned_disowned_split_reaches_the_readout(self):
        record = self.seven_clause_run()
        self.disown(record, reason=self.NOT_MINE)
        self.verify("pass")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            DL["exercised"](self.evidence / "done-line.json")
        out = printed.getvalue()
        self.assertIn("3 of 3 clause(s) it owns recorded pass", out)
        self.assertIn("DISOWNED: 4 of 7 clause(s)", out)
        self.assertIn("d4: DISOWNED (recorded blocked)", out)
        self.assertIn("NOT OWNED BY THIS MISSION: " + self.NOT_MINE, out)
        # NEVER AS A PASS, on the line a reader scans.
        self.assertNotIn("d4: pass", out)

    def test_L10_the_declaration_REACHES_THE_READER_through_the_real_verbs(self):
        """ARRIVAL, NOT COMPOSITION — S471's lesson, applied to this signal.

        The real `live-check done` readout and the real `ech.sh report` HTML
        the captain reads COLD, after a merge he may have delegated.
        """
        self.write_run(clauses=self.SEVEN)
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.fill_checks()
        record = self.seven_clause_run(rewrite=False)
        self.disown(record, reason=self.NOT_MINE)
        done = self.cli("live-check", "done", MISSION, "--verdict", "pass")
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        self.assertIn("DISOWNED", done.stdout)
        self.assertIn(self.NOT_MINE, done.stdout)
        report = self.cli("report")
        self.assertEqual(report.returncode, 0, report.stderr)
        page = self.data / "autopilot/report.html"
        self.assertTrue(page.is_file(), report.stdout)
        html = page.read_text()
        self.assertIn("NOT OWNED BY THIS MISSION", html, report.stdout)
        self.assertIn(self.NOT_MINE, html)
        self.assertIn("DISOWNED (recorded blocked)", html)
        PROOF_SURFACE.add("the disownership ARRIVES on the real verb readout and on "
                          "the HTML the captain reads later")

    def test_L11_THE_HONEST_ROUTE_TO_LAND_EXISTS_END_TO_END(self):
        """⚠ THE WHOLE POINT, THROUGH THE REAL VERBS AND NOTHING MOCKED.

        Tonight the chain dead-ended three times: `pass` was refused by the
        gate, `bugs` was refused by the ECH (correctly — fabricated children
        block the parent from acceptance, 2026-11-18), and `policy` then
        refused a merge on an empty verdict. So the cure is not proven by the
        gate accepting a record; it is proven by `policy` — THE COMPONENT THAT
        DID NOT WRITE THE RECORD — re-checking it and reaching a real merge
        call with four clauses disowned.
        """
        self.write_run(clauses=self.SEVEN)
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.merge_order()
        self.fill_checks()
        record = self.seven_clause_run(rewrite=False)
        self.disown(record, reason=self.NOT_MINE)
        done = self.cli("live-check", "done", MISSION, "--verdict", "pass")
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        landed = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                          "--live-check", "pass")
        self.assertEqual(landed.returncode, 0, landed.stderr + landed.stdout)
        self.assertIn("ACTION: merge", landed.stdout)
        self.assertEqual([(r["mission"], r["status"])
                          for r in DL["queue_rows"](self.data)],
                         [(MISSION, "satisfied")])
        # AND THE GATE IS STILL A GATE ON THE SAME RUN: delete the evidence
        # behind the clauses this Mission OWNS and the certifier goes red, with
        # the obligation re-opened. Disowning four bought nothing for the three.
        removed = sorted(self.evidence.glob("*.png"))
        self.assertEqual(len(removed), 6)
        for shot in removed:
            shot.unlink()
        stale = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                         "--live-check", "pass")
        self.assertNotEqual(stale.returncode, 0, stale.stdout)
        self.assertNotIn("ACTION: merge", stale.stdout)
        self.assertIn("An absence of evidence is a RED, not a pass", stale.stderr)
        PROOF_SURFACE.add("`policy` — the component that did not write the record "
                          "— re-checks it and reaches a REAL MERGE CALL with four "
                          "clauses disowned, and still reds when the owned "
                          "clauses' evidence is deleted")

    merge_order = FixRoundOne.merge_order
    fill_checks = PlantedDefect.fill_checks
    remove_worktrees = PlantedDefect.remove_worktrees


# ===========================================================================
# M. S478 — A MISSION THAT OWNS NONE OF THE DONE-LINE
# ===========================================================================
# S477 (class L above) assumed a FALSE PREMISE: that every Mission owns AT
# LEAST ONE clause. The capstone's ECH disproved it clause by clause on the
# night of 2026-12-27 — an INITIALIZATION Mission delivers A TEST SYSTEM, not
# game behaviour, so of the seven done-line clauses it owns ZERO: every clause
# needs board, grid, chord or settings behaviour, and d7 needs all five chunks.
# It disowned all seven with a reason naming the real owner for each, and S477's
# own refusal then told it to "say which clauses are its slice, OR TAKE THE
# CHUNK TO DONE WITHOUT CLAIMING ONE" — a route with NO IMPLEMENTATION
# ANYWHERE. The only two moves left were to invent ownership of features that do
# not exist, or to record `bugs` against provably correct work. BOTH ARE FAKES,
# and the ECH refused both, correctly, all night.
#
# SO THE CURE IS A FOURTH RECORDABLE OUTCOME AND ONE MERGE-TABLE ROW. And
# because it opens a merge path that PROVES NO PRODUCT CLAUSE, the controls are
# the point of this class and not a formality:
#   M2  a PRODUCT chunk disowning all seven -> REFUSED, by name
#   M3  one clause OWNED plus `owns-none`   -> REFUSED
#   M4  a disowned clause with NO REASON    -> still REFUSED
#   M5  `owns-none` pasted onto a record with an owned clause, AFTER the gate
#       -> REDS AT THE RE-CHECK, which is `policy` and `reconcile`
#   M6  a run with NO disownership at all   -> behaves exactly as today
#   M7  it satisfies NO picture obligation and is NEVER a pass on any surface
# and L3 above — "disowning four buys nothing for the three" — stays green and
# untouched, which is the other half of the gold bar.

class OwnsNoneOfIt(Fixture):
    """M1-M9. Tonight's other exact shape: seven clauses, and it owns NONE.

    ⚠ `Fixture`, NOT `MissionOwnsItsSlice`: subclassing the class above would
    re-run L1-L11 a second time under a new name, which inflates the count and
    makes a failure read as two. The equipment it needs is borrowed by name at
    the bottom of the class, the way the classes above already borrow theirs.
    """

    SEVEN = MissionOwnsItsSlice.SEVEN

    # Each of the capstone's own seven, with the real owner named — which is
    # what the whole outcome rests on. A reason per clause, never one reason
    # pasted seven times, because the receipt is the justification.
    OWNERS = {
        "d1": "chunk M1 (the board) owns the grid render; this chunk builds the "
              "TEST SYSTEM and ships no board",
        "d2": "chunk M2 (the game engine) owns reveal-on-click",
        "d3": "chunk M4 (the chrome) owns the counter and the timer",
        "d4": "chunk M2 (the game engine) owns chording",
        "d5": "chunk M2 (the game engine) owns loss on a wrong flag",
        "d6": "chunk M3 (the reveal) owns the mine reveal",
        "d7": "d7 needs ALL FIVE chunks and is owed by the final integration "
              "Mission; nothing here could prove it",
    }

    def initialization_mission(self):
        """The Mission's OWN RECORDED TYPE — `file.sh` stamps exactly this key."""
        self.write_mission(missionType="initialization")

    def owns_nothing(self, rewrite=True, reasons=None, verdict="blocked"):
        """Prepare a 7-clause record and disown EVERY clause, with receipts.

        NOTHING IS DRIVEN, because there is nothing this Mission owns to drive —
        and that is precisely why this cannot be, and is not, a pass.
        """
        if rewrite:
            self.write_run(clauses=self.SEVEN)
        record = self.prepare()
        for clause in self.SEVEN:
            row = next(r for r in record["clauses"] if r["id"] == clause["id"])
            row["owned"] = False
            why = (reasons or self.OWNERS).get(clause["id"])
            if why is not None:
                row[NOT_OWNED_REASON] = why
            if verdict is not None:
                row["verdict"] = verdict
                row["reason"] = "not delivered by this chunk, see the owner above"
        self.write_record(record)
        return record

    # -- M1. THE DEFECT, AND THE ROUTE THAT DID NOT EXIST ------------------

    def test_M1_A_MISSION_THAT_OWNS_NOTHING_HAS_AN_HONEST_ROUTE_TO_DONE(self):
        """⚠ TONIGHT'S EXACT SHAPE. `missionType: initialization`, a 7-clause

        `done_when`, all seven disowned with a receipt naming the real owner.
        Before the cure the gate answered "verdict must be pass or bugs" to
        `owns-none` and, to `pass`, the OWNS NONE refusal that named a route
        with no implementation. There was no third move that was not a fake.
        """
        self.initialization_mission()
        self.owns_nothing()
        accepted, warnings = self.verify(OWNS_NONE)
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["verdict"], OWNS_NONE)
        summary = accepted["exercised"]
        # IT OWNS NONE, IT PROVED NONE, AND THE RECORD SAYS BOTH.
        self.assertEqual(summary["owned"], [])
        self.assertEqual(summary["ownedJudged"], [])
        self.assertEqual(sorted(summary["disowned"]), [c["id"] for c in self.SEVEN])
        self.assertEqual(summary["actions"], 0)
        self.assertEqual(summary["screenshots"], 0)
        # THE ELIGIBILITY IS A RECORD, NOT AN INFERENCE, and the receipt says so.
        self.assertEqual(summary["ownsNone"]["missionType"], "initialization")
        self.assertEqual(summary["ownsNone"]["disowned"], dict(self.OWNERS))
        # AND IT IS NOT A PASS, ANYWHERE IN THE RECORD.
        self.assertNotEqual(accepted["verdict"], "pass")
        self.assertEqual(set(summary["verdicts"].values()), {"blocked"})
        PROOF_SURFACE.add("a Mission that genuinely owns NONE of the done-line "
                          "records `owns-none` with a receipt per clause, and it is "
                          "never a pass")

    def test_M1b_POLICY_REACHES_A_MERGE_CALL_ON_IT_END_TO_END(self):
        """THE WHOLE POINT, THROUGH THE REAL VERBS WITH NOTHING MOCKED.

        The cure is not proven by the gate accepting a record — it is proven by
        `policy`, THE COMPONENT THAT DID NOT WRITE THE RECORD, re-measuring it
        and reaching a real merge call. And the answer must never read as a
        pass: it says OWNS NONE and it says NO PRODUCT CLAUSE WAS PROVEN.
        """
        self.initialization_mission()
        self.write_run(clauses=self.SEVEN)
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.merge_order()
        self.fill_checks()
        self.owns_nothing(rewrite=False)
        done = self.cli("live-check", "done", MISSION, "--verdict", OWNS_NONE)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        self.assertIn("OWNS NONE (recorded blocked)", done.stdout)
        self.assertIn("NO PRODUCT CLAUSE WAS PROVEN", done.stdout)
        self.assertIn(self.OWNERS["d7"], done.stdout)
        landed = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                          "--live-check", OWNS_NONE)
        self.assertEqual(landed.returncode, 0, landed.stderr + landed.stdout)
        self.assertIn("ACTION: merge", landed.stdout)
        self.assertIn("OWNS NONE (recorded blocked)", landed.stdout)
        self.assertIn("PROVED NO PRODUCT CLAUSE", landed.stdout)
        PROOF_SURFACE.add("`policy` reaches a REAL MERGE CALL on an `owns-none` "
                          "record it did not write, and says NO PRODUCT CLAUSE WAS "
                          "PROVEN while doing it")

    # -- M2-M6. THE FENCES. THIS IS A MERGE PATH THAT PROVES NOTHING. ------

    def test_M2_MUST_NOT_FIRE_a_PRODUCT_chunk_that_owns_none_is_REFUSED(self):
        """⚠ THE CONTROL THE WHOLE DESIGN TURNS ON. A product chunk that owns

        none of the done-line has NOT found a gap in the gate — it has a
        done-line nobody mapped to its slice, or it disowned work that is
        genuinely its own. Both at `missionType` ABSENT (the ordinary feature
        Mission the fixture writes) and at an explicitly recorded other type.
        """
        for kind in (None, "feature", "bookkeeping", "large-scale-change"):
            with self.subTest(missionType=kind):
                self.setUp()
                if kind is not None:
                    self.write_mission(missionType=kind)
                self.owns_nothing()
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify(OWNS_NONE)
                message = str(caught.exception)
                self.assertIn("OWNS-NONE IS NOT A ROUTE A PRODUCT CHUNK MAY TAKE",
                              message)
                self.assertIn("initialization", message)
                if kind is not None:
                    self.assertIn(repr(kind), message)
                # AND THE PASS PATH IS NOT AN ALTERNATIVE FOR IT EITHER.
                with self.assertRaises(DL["Refused"]) as refused_pass:
                    self.verify("pass")
                self.assertIn("OWNS NONE", str(refused_pass.exception))
        PROOF_SURFACE.add("a PRODUCT chunk disowning every done-line clause is "
                          "REFUSED `owns-none` BY NAME, so the route a game chunk "
                          "could take does not exist")

    def test_M3_MUST_NOT_FIRE_owning_even_one_clause_refuses_owns_none(self):
        """OWNS-NONE MEANS OWNS NONE. A record that owns even one clause has a

        clause to prove, and that is the ORDINARY path — this is no shortcut
        around proving an owned clause. The refusal NAMES the owned clause and
        sends it back to `pass`.
        """
        self.initialization_mission()
        for owned in ("d1", "d7"):
            with self.subTest(owned=owned):
                record = self.owns_nothing()
                row = next(r for r in record["clauses"] if r["id"] == owned)
                row["owned"] = True
                row.pop(NOT_OWNED_REASON, None)
                self.write_record(record)
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify(OWNS_NONE)
                message = str(caught.exception)
                self.assertIn("OWNS-NONE MEANS OWNS NONE", message)
                self.assertIn(owned, message)
                self.assertIn("`--verdict pass`", message)
        PROOF_SURFACE.add("a record that OWNS EVEN ONE CLAUSE is refused "
                          "`owns-none` and sent back to the ordinary pass path")

    def test_M4_MUST_NOT_FIRE_a_disowned_clause_with_no_reason_is_refused(self):
        """SILENCE IS STILL REFUSED, PER CLAUSE ID — by the SAME `ownership`

        the pass path uses. The entire justification for this outcome is the
        per-clause receipts, so a disownership with none is the silent skip
        with a flag on it, and `owns-none` buys no exemption from it.
        """
        for reason in ("", "   ", None):
            with self.subTest(reason=reason):
                self.setUp()
                self.initialization_mission()
                # EVERY OTHER CLAUSE KEEPS ITS RECEIPT, so the refusal has to
                # name d4 and not merely the first disowned clause it meets.
                reasons = dict(self.OWNERS)
                if reason is None:
                    del reasons["d4"]
                else:
                    reasons["d4"] = reason
                self.owns_nothing(reasons=reasons)
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify(OWNS_NONE)
                message = str(caught.exception)
                self.assertIn("clause d4 is DISOWNED", message)
                self.assertIn("AN UNRECORDED DECISION IS A SILENT SKIP", message)
        PROOF_SURFACE.add("a disownership with NO RECEIPT is still REFUSED under "
                          "`owns-none`, by clause id")

    def test_M5_owns_none_PASTED_ON_AFTER_THE_GATE_REDS_AT_THE_RECHECK(self):
        """FIX ROUND 1's RULE, HELD FOR THE FOURTH OUTCOME: the component that

        recorded it is not the component that certifies it later. `policy` and
        `reconcile` call `reverify`, which re-measures `owns-none` WITH THE
        SAME FUNCTION — so an `owns-none` pasted onto a record that owns a
        clause, a receipt deleted out of one after the gate accepted it, and a
        Mission whose recorded type is not `initialization`, ALL RED THERE.
        """
        self.initialization_mission()
        self.owns_nothing()
        self.verify(OWNS_NONE)
        # The honest record re-checks clean, and the receipt travels with it.
        _, summary = DL["reverify"](self.run_record(), MISSION, self.evidence,
                                    missions=self.missions)
        self.assertEqual(summary["verdict"], OWNS_NONE)
        self.assertEqual(summary["owned"], [])
        self.assertEqual(summary["clauses"], [])
        self.assertEqual(summary["ownsNone"]["missionType"], "initialization")

        # (a) AN OWNED CLAUSE PASTED IN UNDER AN ALREADY-ACCEPTED `owns-none`.
        on_disk = self.record_on_disk()
        row = next(r for r in on_disk["clauses"] if r["id"] == "d2")
        row["owned"] = True
        row.pop(NOT_OWNED_REASON, None)
        self.write_record(on_disk)
        with self.assertRaises(DL["Refused"]) as caught:
            DL["reverify"](self.run_record(), MISSION, self.evidence,
                           missions=self.missions)
        self.assertIn("OWNS-NONE MEANS OWNS NONE", str(caught.exception))

        # (b) A RECEIPT DELETED OUT OF THE RECORD BEHIND THE GATE'S BACK.
        on_disk = self.record_on_disk()
        next(r for r in on_disk["clauses"]
             if r["id"] == "d6")[NOT_OWNED_REASON] = ""
        self.write_record(on_disk)
        with self.assertRaises(DL["Refused"]) as caught:
            DL["reverify"](self.run_record(), MISSION, self.evidence,
                           missions=self.missions)
        self.assertIn("clause d6 is DISOWNED", str(caught.exception))

        # (c) A VERDICT DELETED OUT OF THE RECORD AFTER THE GATE ACCEPTED IT.
        # The gate refuses an absent verdict outright, so this is reachable
        # only by a later edit — and an absence of evidence is a RED.
        self.owns_nothing()
        self.verify(OWNS_NONE)
        on_disk = self.record_on_disk()
        next(r for r in on_disk["clauses"] if r["id"] == "d5").pop("verdict")
        self.write_record(on_disk)
        with self.assertRaises(DL["Refused"]) as caught:
            DL["reverify"](self.run_record(), MISSION, self.evidence,
                           missions=self.missions)
        self.assertIn("carry NO VERDICT in a record that claims", str(caught.exception))
        self.assertIn("d5", str(caught.exception))

        # (d) THE MISSION TYPE REWRITTEN AFTER THE FACT — or a certifier that
        # cannot read it at all. An unread type is NOT a licence.
        self.owns_nothing()
        self.verify(OWNS_NONE)
        self.write_mission(missionType="feature")
        with self.assertRaises(DL["Refused"]) as caught:
            DL["reverify"](self.run_record(), MISSION, self.evidence,
                           missions=self.missions)
        self.assertIn("OWNS-NONE IS NOT A ROUTE A PRODUCT CHUNK MAY TAKE",
                      str(caught.exception))
        with self.assertRaises(DL["Refused"]) as caught:
            DL["reverify"](self.run_record(), MISSION, self.evidence)
        self.assertIn("NOT RECORDED AS ANY MISSION TYPE THIS COULD READ",
                      str(caught.exception))
        PROOF_SURFACE.add("`owns-none` is RE-MEASURED by the re-check that "
                          "certifies the merge — a pasted-on token, a deleted "
                          "receipt and a rewritten mission type all RED there")

    def test_M5b_POLICY_ITSELF_REDS_ON_A_TAMPERED_owns_none(self):
        """AND THROUGH THE REAL VERB, because `reverify` green in-process is not

        the same fact as `policy` refusing the merge call it would otherwise
        answer. Same run, same recorded verdict, one clause re-claimed as owned.
        """
        self.initialization_mission()
        self.write_run(clauses=self.SEVEN)
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.merge_order()
        self.fill_checks()
        self.owns_nothing(rewrite=False)
        done = self.cli("live-check", "done", MISSION, "--verdict", OWNS_NONE)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        on_disk = self.record_on_disk()
        row = next(r for r in on_disk["clauses"] if r["id"] == "d3")
        row["owned"] = True
        row.pop(NOT_OWNED_REASON, None)
        self.write_record(on_disk)
        stale = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                         "--live-check", OWNS_NONE)
        self.assertNotEqual(stale.returncode, 0, stale.stdout)
        self.assertNotIn("ACTION: merge", stale.stdout)
        self.assertIn("OWNS-NONE MEANS OWNS NONE", stale.stderr)

    def test_M6_MUST_NOT_FIRE_a_run_with_no_disownership_is_unchanged(self):
        """THE REGRESSION GUARD. An ordinary two-clause run that disowns nothing

        and never says `owns-none` behaves EXACTLY as it did before — a clean
        pass passes, a blocked clause still refuses it, and nothing about the
        fourth outcome appears anywhere in the record or the readout.
        """
        self.drive(FIXED)
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["verdict"], "pass")
        self.assertEqual(accepted["exercised"]["disowned"], {})
        self.assertNotIn("ownsNone", accepted["exercised"])
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            DL["exercised"](self.evidence / "done-line.json")
        self.assertNotIn("OWNS NONE", printed.getvalue())
        # ⚠ NO `missions=` KEYWORD HERE, DELIBERATELY. This is the control that
        # must be GREEN ON BOTH TREES — pre-cure and cured — and passing an
        # argument the pre-cure signature does not have would red it with a
        # TypeError in the RIG, which proves only that the rig is new.
        _, summary = DL["reverify"](self.run_record(), MISSION, self.evidence)
        self.assertEqual(summary["verdict"], "pass")
        self.assertNotIn("ownsNone", summary)
        # And a blocked OWNED clause still refuses the pass, with no mention of
        # a route it is not entitled to.
        record = self.record_on_disk()
        d2 = next(r for r in record["clauses"] if r["id"] == "d2")
        d2["verdict"], d2["reason"] = "blocked", "the store would not open"
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("the per-clause record does not say pass", str(caught.exception))
        self.assertNotIn("owns-none", str(caught.exception))

    # -- M7. IT IS NEVER A PASS, AND IT NEVER COUNTS AS HAVING LOOKED ------

    def test_M7_it_SATISFIES_NO_PICTURE_OBLIGATION_and_is_never_a_pass(self):
        """⚠ THE LINE THIS ROW EXISTS TO HOLD. Every clause on an `owns-none`

        record is `blocked`, so `unverified` is empty and the obligation would
        have settled `satisfied` — marking a chunk LOOKED AT when NOBODY LOOKED
        AT A SINGLE PRODUCT CLAUSE. And on every surface the captain reads it
        says OWNS NONE, never the pass token and never the pass CSS class.
        """
        self.initialization_mission()
        self.write_run(clauses=self.SEVEN)
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.fill_checks()
        self.owns_nothing(rewrite=False)
        done = self.cli("live-check", "done", MISSION, "--verdict", OWNS_NONE)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        # THE OBLIGATION IS NOT DISCHARGED, and the verb says so out loud.
        self.assertIn("THE PICTURE OBLIGATION STAYS OUTSTANDING", done.stdout)
        self.assertEqual([(r["mission"], r["status"])
                          for r in DL["queue_rows"](self.data)
                          if r["mission"] == MISSION], [])
        DL["reconcile"](self.data)
        self.assertEqual([(r["mission"], r["status"])
                          for r in DL["queue_rows"](self.data)],
                         [(MISSION, "unsatisfied")])
        # THE READOUT: OWNS NONE, with the receipt per clause, never a pass.
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            DL["exercised"](self.evidence / "done-line.json")
        out = printed.getvalue()
        self.assertIn("OWNS NONE (recorded blocked)", out)
        self.assertIn("PROVED NO PRODUCT CLAUSE", out)
        self.assertIn("satisfies no picture obligation", out)
        self.assertIn("d7: DISOWNED (recorded blocked)", out)
        self.assertIn(self.OWNERS["d7"], out)
        self.assertNotIn(": pass", out)
        # THE HTML HE READS COLD, after a merge he may have delegated.
        report = self.cli("report")
        self.assertEqual(report.returncode, 0, report.stderr)
        html = (self.data / "autopilot/report.html").read_text()
        self.assertIn("OWNS NONE (recorded blocked)", html)
        self.assertIn('data-verdict="owns-none"', html)
        self.assertIn("NO PRODUCT CLAUSE WAS PROVEN HERE", html)
        self.assertIn("NOT OWNED BY THIS MISSION", html)
        self.assertIn(self.OWNERS["d4"], html)
        # NEVER THE PASS TOKEN AND NEVER THE PASS CLASS on this Mission's cells.
        self.assertNotIn('<td class="pass"', html)
        self.assertNotIn('<strong class="pass"', html)
        PROOF_SURFACE.add("`owns-none` SATISFIES NO PICTURE OBLIGATION, and it "
                          "renders as OWNS NONE (recorded blocked) — never the pass "
                          "token and never the pass CSS class — on the readout and "
                          "the HTML the captain reads later")

    def test_M8_the_brief_TELLS_THE_SEAT_THE_ROUTE_EXISTS(self):
        """A ROUTE A SEAT CANNOT FIND IS A ROUTE THAT DOES NOT EXIST — which is

        literally what went wrong: the refusal named an exit with no
        implementation and three agents dead-ended on it. The instruction is
        printed from the PREPARED RECORD, beside the ownership rules it
        qualifies, so the instruction and the gate cannot drift apart.
        """
        self.initialization_mission()
        self.write_run(clauses=self.SEVEN)
        self.prepare()
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            DL["brief"](self.evidence / "done-line.json")
        out = printed.getvalue()
        self.assertIn("--verdict owns-none", out)
        self.assertIn("OWNS NONE (recorded blocked)", out)
        self.assertIn("satisfies NO picture obligation", out)
        self.assertIn("missionType: initialization", out)
        self.assertIn("is REFUSED to a", out)
        self.assertIn("product chunk; owning even ONE clause sends it back", out)

    def test_M9_the_merge_table_CARRIES_THE_ROW(self):
        """`policy --table` is where a hologram looks up what an outcome means.

        A recordable outcome missing from it is a route nobody can audit.
        """
        table = self.cli("policy", "--table")
        self.assertEqual(table.returncode, 0, table.stderr)
        self.assertIn("owns-none", table.stdout)
        self.assertIn("NO PRODUCT CLAUSE PROVEN", table.stdout)
        self.assertIn("OWNS-NONE IS NOT A PASS", table.stdout)

    merge_order = FixRoundOne.merge_order
    fill_checks = PlantedDefect.fill_checks
    remove_worktrees = PlantedDefect.remove_worktrees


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


class ClauseDeclaresItsOwner(Fixture):
    """N1-N11. Tonight's shape, with the clauses finally mapped to chunks.

    THE WORK ORDER'S FIVE CHUNKS, named as the live run named them:
      M0  the board / engine slice  <- THE MISSION UNDER TEST (`m-notes`)
      M1  ui-render                 <- a UI chunk
      M2  ui-input                  <- a UI chunk
      M3  final-integration         <- owns the rule-coverage clause

    d1-d2 are the engine clauses a CORRECTLY MAPPED work order gives the board;
    d3-d6 are the UI chunks' and d7 is the final-integration chunk's, which is
    exactly the live mapping. ⚠ WITHOUT d1-d2 THE BOARD OWNS NOTHING, and that
    is not a second defect to cure — it is N3, where the refusal stands.
    """

    CHUNKS = [{"id": "M0", "title": "board", "depends_on": []},
              {"id": "M1", "title": "ui-render", "depends_on": ["M0"]},
              {"id": "M2", "title": "ui-input", "depends_on": ["M0"]},
              {"id": "M3", "title": "final-integration",
               "depends_on": ["M0", "M1", "M2"]}]
    # The recorded bridge from chunk id to Mission id. ONLY M0's is filed; the
    # others are chunks this run has not reached, which is the ordinary state of
    # a run at its first chunk's gate.
    MISSIONS = {"M0": {"id": MISSION}, "M1": {"id": ""},
                "M2": {"id": ""}, "M3": {"id": ""}}

    MAPPED = [
        {"id": "d1", "chunk": "M0",
         "text": "The board generates 30x16 with 99 mines and no first-click mine."},
        {"id": "d2", "chunk": "M0",
         "text": "Revealing an empty cell floods its neighbours."},
        {"id": "d3", "chunk": "M1",
         "text": "Open Expert and the grid renders 30x16."},
        {"id": "d4", "chunk": "M1",
         "text": "The counter and the timer render at their start values."},
        {"id": "d5", "chunk": "M2",
         "text": "Chording a satisfied number opens its neighbours."},
        {"id": "d6", "chunk": "M2",
         "text": "Chording a wrong flag loses the game and reveals every mine."},
        {"id": "d7", "chunk": "M3",
         "text": "Every rule R1-R6 has a test that fails if the rule is removed."},
    ]
    # The SAME seven, with the board's own two handed to a UI chunk as well.
    # This is the live work order: nothing in d1-d7 is the board's.
    NONE_MINE = [dict(row, chunk="M1") if row["id"] in ("d1", "d2") else dict(row)
                 for row in MAPPED]
    UNMAPPED = [{k: v for k, v in row.items() if k != "chunk"} for row in MAPPED]

    def mapped_run(self, clauses=None):
        self.write_run(clauses=clauses if clauses is not None else self.MAPPED,
                       chunks=self.CHUNKS, missions=self.MISSIONS)

    def merge_order(self):
        record = self.run_record()
        record["workOrder"]["merge_policy"] = "merge"
        self.save(self.data / "autopilot.json", record)

    def remove_worktrees(self):
        listed = subprocess.run(["git", "-C", str(self.repo), "worktree", "list",
                                 "--porcelain"], capture_output=True, text=True)
        for line in listed.stdout.splitlines():
            if line.startswith("worktree ") and line.split(" ", 1)[1] != str(self.repo):
                subprocess.run(["git", "-C", str(self.repo), "worktree", "remove",
                                "--force", line.split(" ", 1)[1]],
                               capture_output=True, text=True)

    def fill_checks(self):
        """Satisfy the PRE-EXISTING target/control machinery, untouched by S479."""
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

    def drive_own_two(self, record):
        """Drive the two clauses the work order says are this chunk's."""
        self.runs = getattr(self, "runs", 0) + 1
        driver = Driver(self.product(FIXED), self.work / f"map{self.runs}",
                        self.evidence, VIEWPORTS)
        driver.workdir.mkdir(parents=True, exist_ok=True)
        driver.clause(record, "d1", [(("add", "milk"), "added: milk")])
        driver.clause(record, "d2", [(("list",), "- milk")])
        return record

    def block_the_rest(self, record, ids=("d3", "d4", "d5", "d6", "d7")):
        """The seat records `blocked` on the clauses it was handed as not-its.

        ⚠ THE VERDICT IS STILL THE SEAT'S TO WRITE. `prepare` seeds the
        OWNERSHIP and its receipt and NEVER the verdict, not even `blocked`: an
        absence of evidence is a RED, and a gate that answers its own question
        is not a gate.
        """
        for cid in ids:
            row = next(r for r in record["clauses"] if r["id"] == cid)
            row["verdict"] = "blocked"
            row["reason"] = "not delivered by this chunk; see its declared owner"
        self.write_record(record)
        return record

    # -- N1. THE DEFECT ----------------------------------------------------

    def test_N1_a_chunk_is_judged_against_ITS_OWN_clauses(self):
        """⚠ TONIGHT'S EXACT SHAPE, AND IT IS THE ONE THAT WAS IMPOSSIBLE.

        A seven-clause `done_when` whose clauses NAME THEIR OWNING CHUNK. The
        `board` Mission is seeded with its own two clauses OWNED and the other
        five PRE-SEEDED AS NOT-OWNED WITH THEIR DECLARED OWNER AS THE RECEIPT —
        so it proves what it owns and records `pass`.

        BEFORE THE CURE it owned all seven: every UI clause came back `owned:
        None` (silence means owned), the only truthful verdict for them was
        `blocked`, and the gate answered "you asked to record PASS and the
        per-clause record does not say pass: d3 = blocked; d4 = blocked; ...".
        Its only other move was to disown all seven and be refused `owns-none`.
        """
        self.mapped_run()
        record = self.prepare()
        # THE SEEDING ITSELF, BEFORE ANYTHING IS DRIVEN.
        seeded = {row["id"]: row for row in record["clauses"]}
        for cid in ("d1", "d2"):
            self.assertIsNone(seeded[cid]["owned"], f"{cid} is this chunk's own")
            self.assertEqual(seeded[cid][NOT_OWNED_REASON], "")
        for cid, owner in (("d3", "M1"), ("d4", "M1"), ("d5", "M2"),
                           ("d6", "M2"), ("d7", "M3")):
            self.assertIs(seeded[cid]["owned"], False, cid)
            # THE RECEIPT IS THE DECLARATION, so the seat invents nothing.
            self.assertIn(f"chunk {owner} owns this clause",
                          seeded[cid][NOT_OWNED_REASON])
            self.assertIn("this Mission is chunk M0", seeded[cid][NOT_OWNED_REASON])
        self.drive_own_two(record)
        self.block_the_rest(record)
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["verdict"], "pass")
        summary = accepted["exercised"]
        self.assertEqual(summary["owned"], ["d1", "d2"])
        self.assertEqual(summary["ownedJudged"], ["d1", "d2"])
        self.assertEqual(sorted(summary["disowned"]),
                         ["d3", "d4", "d5", "d6", "d7"])
        self.assertEqual(summary["verdicts"], {
            "d1": "pass", "d2": "pass", "d3": "blocked", "d4": "blocked",
            "d5": "blocked", "d6": "blocked", "d7": "blocked"})
        # AND NO CLAUSE IT DOES NOT OWN IS EVER RENDERED AS PASSED.
        for cid in ("d3", "d4", "d5", "d6", "d7"):
            row = next(r for r in accepted["clauses"] if r["id"] == cid)
            self.assertNotEqual(row["verdict"], "pass")
        PROOF_SURFACE.add("a done-line clause DECLARES the chunk that owns it, and a "
                          "chunk Mission is judged against ITS OWN clauses instead of "
                          "the whole product's")

    # -- N2. THE BACKWARD-COMPATIBILITY FENCE, WHICH IS NON-NEGOTIABLE -----

    def test_N2_MUST_NOT_FIRE_an_unmapped_done_line_is_BYTE_IDENTICAL(self):
        """EVERY RUN BRIEFED BEFORE TONIGHT IS UNMAPPED, so silence must still

        mean owned and the prepared record must not gain a field. Asserted on
        the BYTES — the keys, their order and their values — because "behaves
        the same" is the claim and a reordered or extra key is a different file.
        """
        # (a) the suite's own two-clause prose done-line, untouched.
        prose = DL["done_line"](self.run_record())
        for clause in prose["clauses"]:
            self.assertEqual(sorted(clause), ["digest", "id", "text"])
            self.assertNotIn("chunk", clause)
        before = json.dumps(self.prepare(), indent=2)
        # (b) an EXPLICIT seven-clause enumeration that declares no owner, in a
        # real four-chunk run — the mapping machinery is present and silent.
        self.write_run(clauses=self.UNMAPPED, chunks=self.CHUNKS,
                       missions=self.MISSIONS)
        record = self.prepare()
        for row in record["clauses"]:
            self.assertNotIn("chunk", row)
            self.assertIsNone(row["owned"])
            self.assertEqual(row[NOT_OWNED_REASON], "")
            self.assertEqual(list(row), ["id", "text", "digest", "verdict",
                                         "screenshots", "actions", "routing",
                                         "reason", "visualSurface",
                                         NO_SURFACE_REASON, "owned",
                                         NOT_OWNED_REASON])
        # (c) and the ordinary two-clause pass still passes, unchanged.
        self.write_run()
        self.assertEqual(json.dumps(self.prepare(), indent=2), before)
        self.drive(FIXED)
        accepted, warnings = self.verify("pass")
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["verdict"], "pass")
        self.assertEqual(accepted["exercised"]["disowned"], {})
        self.assertEqual(accepted["exercised"]["owned"], ["d1", "d2"])
        PROOF_SURFACE.add("an UNMAPPED done-line is byte-identical to what it was "
                          "before the mapping existed — silence still means owned")

    # -- N3. THE FENCE THE WHOLE DESIGN TURNS ON ---------------------------

    def test_N3_MUST_NOT_FIRE_a_product_chunk_that_STILL_owns_nothing_is_REFUSED(self):
        """⚠ `owns-none` IS NOT WEAKENED BY ONE WORD.

        Same cure, same machinery, and the live work order: every one of the
        seven declared to somebody else, so the board chunk owns none. The
        answer is STILL the refusal, in the SAME WORDS, because a product chunk
        that owns nothing has a done-line nobody mapped to its slice — which is
        a fault in the WORK ORDER and not a route to a merge.
        """
        self.mapped_run(self.NONE_MINE)
        record = self.prepare()
        # The mapping seeded all seven as somebody else's, with receipts.
        self.assertEqual([row["id"] for row in record["clauses"]
                          if row["owned"] is False],
                         ["d1", "d2", "d3", "d4", "d5", "d6", "d7"])
        self.block_the_rest(record, ids=[c["id"] for c in self.MAPPED])
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify(OWNS_NONE)
        message = str(caught.exception)
        self.assertIn("OWNS-NONE IS NOT A ROUTE A PRODUCT CHUNK MAY TAKE", message)
        self.assertIn("a done-line nobody mapped to its slice", message)
        # And `pass` is refused too: it owns nothing it could have passed.
        with self.assertRaises(DL["Refused"]):
            self.verify("pass")
        PROOF_SURFACE.add("a product chunk that STILL owns nothing after the mapping "
                          "is STILL refused `owns-none` in the same words — the cure "
                          "is that a mapped chunk owns something, not that the "
                          "refusal goes away")

    # -- N4-N6. THE FENCES ON THE MAPPING ITSELF ---------------------------

    def test_N4_MUST_NOT_FIRE_a_clause_mapped_to_THIS_chunk_must_be_PROVEN(self):
        """A mapping that handed a chunk a clause and then let it skip the

        clause would be worse than the stall. d1 and d2 are declared M0's, and
        M0 is this Mission: an unproven one refuses the pass BY NAME, and the
        refusal says the disowned five are NOT what is refusing it.
        """
        self.mapped_run()
        record = self.prepare()
        self.drive_own_two(record)
        row = next(r for r in record["clauses"] if r["id"] == "d2")
        row["verdict"] = "blocked"
        row["reason"] = "ran out of night"
        self.block_the_rest(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        message = str(caught.exception)
        self.assertIn("d2 = blocked", message)
        self.assertIn("are not what is refusing this pass", message)
        for cid in ("d3", "d4", "d5", "d6", "d7"):
            self.assertNotIn(f"{cid} = ", message)
        PROOF_SURFACE.add("a clause the mapping gives THIS chunk is OWNED and must be "
                          "proven — it cannot be silently skipped")

    def test_N5_MUST_NOT_FIRE_disowning_a_clause_it_DOES_own_still_needs_a_reason(self):
        """The seat's own `owned: false` route is UNTOUCHED, refusal included.

        d1 is declared M0's — this Mission's. A seat that re-declares it not
        mine WITHOUT A REASON is refused by clause id, exactly as before, and
        the pre-seeded receipts on the other five do not cover for it.
        """
        self.mapped_run()
        record = self.prepare()
        self.drive_own_two(record)
        self.block_the_rest(record)
        for reason in ("", "   ", None):
            with self.subTest(reason=reason):
                row = next(r for r in record["clauses"] if r["id"] == "d1")
                row["owned"] = False
                row["verdict"] = "blocked"
                row["reason"] = "nobody looked"
                if reason is None:
                    row.pop(NOT_OWNED_REASON, None)
                else:
                    row[NOT_OWNED_REASON] = reason
                self.write_record(record)
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify("pass")
                message = str(caught.exception)
                self.assertIn("clause d1 is DISOWNED", message)
                self.assertIn("AN UNRECORDED DECISION IS A SILENT SKIP", message)
        PROOF_SURFACE.add("a seat disowning a clause the mapping says it DOES own "
                          "still needs its own reason, and is still refused without "
                          "one")

    def test_N6_MUST_NOT_FIRE_the_mapping_NEVER_disowns_a_clause_this_chunk_owns(self):
        """THE DIRECTION OF THE CURE, ASSERTED AS A PROPERTY.

        Run the seeding for EVERY chunk in the work order and assert the
        invariant: a clause is pre-seeded not-owned ONLY when its declared owner
        is some OTHER chunk. A clause declared to the chunk being prepared, and
        a clause declaring no owner at all, are never touched.
        """
        for unit, mission in (("M0", MISSION), ("M1", "m-ui-render"),
                              ("M2", "m-ui-input"), ("M3", "m-final")):
            with self.subTest(chunk=unit):
                rows = {u: {"id": mission if u == unit else ""}
                        for u in ("M0", "M1", "M2", "M3")}
                self.write_run(clauses=self.MAPPED, chunks=self.CHUNKS,
                               missions=rows)
                self.write_mission(mid=mission)
                record = DL["prepare"](self.run_record(), mission,
                                       self.missions / mission / "live-check",
                                       BRANCH, "verify")
                for row in record["clauses"]:
                    declared = next(c["chunk"] for c in self.MAPPED
                                    if c["id"] == row["id"])
                    if declared == unit:
                        self.assertIsNone(row["owned"], f"{unit}/{row['id']}")
                    else:
                        self.assertIs(row["owned"], False, f"{unit}/{row['id']}")
                # EVERY CHUNK OWNS SOMETHING, which is the point: a mapped
                # work order leaves no chunk judged against the whole product.
                self.assertTrue(any(row["owned"] is None
                                    for row in record["clauses"]), unit)
        PROOF_SURFACE.add("the mapping can only ever disown a clause declared to "
                          "ANOTHER chunk — never one this Mission owns, and never an "
                          "unmapped one")

    # -- N7-N8. A DECLARATION NOBODY CAN READ IS NOT A DECLARATION ---------

    def test_N7_MUST_NOT_FIRE_an_owner_naming_no_declared_chunk_is_REFUSED(self):
        """A typo'd owner would disown that clause for EVERY chunk in the run —

        nobody's id would ever match it — and the done-line would quietly belong
        to nobody. That is the very fault this field closes, wearing a flag, so
        it is REFUSED and named rather than dropped.
        """
        typo = [dict(row, chunk="M9") if row["id"] == "d7" else dict(row)
                for row in self.MAPPED]
        self.write_run(clauses=typo, chunks=self.CHUNKS, missions=self.MISSIONS)
        with self.assertRaises(DL["Refused"]) as caught:
            DL["done_line"](self.run_record())
        message = str(caught.exception)
        self.assertIn("'M9'", message)
        self.assertIn("owned by NOBODY", message)
        # And a value that is not a chunk id at all.
        for bad in (7, True, [], {"id": "M1"}, "   "):
            with self.subTest(chunk=bad):
                rows = [dict(row, chunk=bad) if row["id"] == "d1" else dict(row)
                        for row in self.MAPPED]
                self.write_run(clauses=rows, chunks=self.CHUNKS,
                               missions=self.MISSIONS)
                with self.assertRaises(DL["Refused"]):
                    DL["done_line"](self.run_record())
        PROOF_SURFACE.add("an owner naming a chunk the work order does not declare is "
                          "REFUSED by name, so a typo cannot leave the done-line "
                          "owned by nobody")

    def test_N8_MUST_NOT_FIRE_a_mission_this_run_cannot_place_owns_EVERYTHING(self):
        """THE SAFE DIRECTION, STATED AS A TEST. Owning too much REDS; owning

        too little PASSES. So a Mission the run's own record cannot place in a
        chunk — unfiled, absent from the map, or claimed by two units — has
        NOTHING pre-seeded and owns every clause exactly as it did before.
        """
        cases = {
            "absent from the map": {"M1": {"id": "m-other"}},
            "claimed by two units": {"M0": {"id": MISSION}, "M1": {"id": MISSION}},
            "no map at all": None,
        }
        for why, rows in cases.items():
            with self.subTest(case=why):
                self.write_run(clauses=self.MAPPED, chunks=self.CHUNKS,
                               missions=rows if rows is not None else {})
                run = self.run_record()
                if rows is None:
                    run.pop("missions")
                self.assertIsNone(MISSION_CHUNK(run, MISSION))
                record = DL["prepare"](run, MISSION, self.evidence, BRANCH, "verify")
                for row in record["clauses"]:
                    self.assertIsNone(row["owned"], f"{why}/{row['id']}")
                    self.assertEqual(row[NOT_OWNED_REASON], "")
        PROOF_SURFACE.add("a Mission this run's own record cannot place in a chunk "
                          "has nothing pre-seeded and owns every clause, as today — "
                          "owning too much reds, owning too little passes")

    # -- N9. THE DECLARATION REACHES THE SEAT ------------------------------

    def test_N9_the_brief_TELLS_the_seat_which_clauses_are_its_own(self):
        """A mapping the seat cannot see is a mapping that pushed it into

        inventing a reason — or, on the live run, into recording a PASS with a
        prose caveat. So the brief names each clause's DECLARED OWNER, says
        which are this Mission's to prove, and says the mapping is the WORK
        ORDER'S to repair.
        """
        self.mapped_run()
        self.prepare()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            DL["brief"](self.evidence / "done-line.json")
        page = out.getvalue()
        self.assertIn("DECLARED OWNER: chunk M3", page)
        self.assertIn("NOT THIS MISSION'S SLICE", page)
        self.assertIn("THIS MISSION'S OWN CLAUSE", page)
        self.assertIn("A CLAUSE'S DECLARED OWNER IS THE WORK ORDER'S, NOT YOURS",
                      page)
        # AND AN UNMAPPED RUN'S BRIEF IS UNCHANGED — not one of those lines.
        self.write_run()
        self.prepare()
        plain = io.StringIO()
        with contextlib.redirect_stdout(plain):
            DL["brief"](self.evidence / "done-line.json")
        self.assertNotIn("DECLARED OWNER", plain.getvalue())
        PROOF_SURFACE.add("the brief TELLS the seat which clauses the work order "
                          "declared as its own, and says the mapping is the work "
                          "order's to repair")

    # -- N10-N11. THROUGH THE REAL VERBS, AND RE-MEASURED BY THE CERTIFIER --

    def test_N10_THE_HONEST_ROUTE_EXISTS_END_TO_END(self):
        """THE WHOLE POINT, THROUGH THE REAL VERBS WITH NOTHING MOCKED.

        `live-check` prepares the record from the mapped work order,
        `live-check done --verdict pass` records it, and `policy` — THE
        COMPONENT THAT DID NOT WRITE THE RECORD — re-measures it and reaches a
        real merge call for a chunk that proved its own two clauses out of seven.
        """
        self.mapped_run()
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        # THE SEAT IS TOLD, ON THE SURFACE IT ACTUALLY READS.
        self.assertIn("DECLARED OWNER: chunk M1", prepared.stdout)
        self.merge_order()
        self.fill_checks()
        record = self.record_on_disk()
        self.drive_own_two(record)
        self.block_the_rest(record)
        done = self.cli("live-check", "done", MISSION, "--verdict", "pass")
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        self.assertIn("DISOWNED", done.stdout)
        self.assertIn("chunk M3 owns this clause", done.stdout)
        landed = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                          "--live-check", "pass")
        self.assertEqual(landed.returncode, 0, landed.stderr + landed.stdout)
        self.assertIn("ACTION: merge", landed.stdout)
        PROOF_SURFACE.add("the mapped chunk reaches a REAL MERGE CALL end to end — "
                          "`live-check`, `live-check done --verdict pass` and "
                          "`policy`, which did not write the record")

    def test_N11_the_recheck_agrees_with_the_gate(self):
        """THE CERTIFIER RE-MEASURES THE SAME DECLARATION BY THE SAME FUNCTION.

        And a pre-seeded receipt DELETED out of the record after the gate
        accepted it still reds there — the receipt is not believed because it
        was once written, it is re-read.
        """
        self.mapped_run()
        record = self.prepare()
        self.drive_own_two(record)
        self.block_the_rest(record)
        accepted, _ = self.verify("pass")
        self.write_record(accepted)
        _, summary = DL["reverify"](self.run_record(), MISSION, self.evidence,
                                    missions=self.missions)
        self.assertEqual(summary["owned"], ["d1", "d2"])
        self.assertEqual(sorted(summary["disowned"]),
                         ["d3", "d4", "d5", "d6", "d7"])
        self.assertEqual(summary["clauses"], ["d1", "d2"])
        row = next(r for r in accepted["clauses"] if r["id"] == "d7")
        row[NOT_OWNED_REASON] = ""
        self.write_record(accepted)
        with self.assertRaises(DL["Refused"]) as caught:
            DL["reverify"](self.run_record(), MISSION, self.evidence,
                           missions=self.missions)
        self.assertIn("clause d7 is DISOWNED", str(caught.exception))
        PROOF_SURFACE.add("the declared-owner receipt is RE-MEASURED by the re-check "
                          "that certifies the merge, and a deleted one reds there")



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


class HeadlessChunkOwnsNone(Fixture):
    """O1-O9. The board chunk: `ui: false` in the work order, and no clause."""

    CHUNKS = [
        {"id": "M0", "title": "board", "depends_on": [],
         "source": "product.md#engine", "ui": False,
         "ui_source": "product.md#engine — generation and flood-fill are headless"},
        {"id": "M1", "title": "grid", "depends_on": ["M0"],
         "source": "product.md#grid", "ui": True, "ui_source": "product.md#grid"},
        {"id": "M2", "title": "chord", "depends_on": ["M1"],
         "source": "product.md#chord", "ui": True, "ui_source": "product.md#chord"},
        {"id": "M3", "title": "final-integration", "depends_on": ["M0", "M1", "M2"],
         "source": "product.md#rules", "ui": True, "ui_source": "product.md#rules"},
    ]
    MISSIONS = {"M0": {"id": MISSION}, "M1": {"id": ""},
                "M2": {"id": ""}, "M3": {"id": ""}}

    # ⚠ THE LIVE WORK ORDER, HONESTLY MAPPED: every clause is a person clicking
    # and seeing, so every clause lands on a ui:true chunk and the board owns
    # NONE. Nothing here is mapped to M0, and that is the point.
    SEVEN = [
        {"id": "d1", "chunk": "M1",
         "text": "Open Expert and the grid renders 30x16."},
        {"id": "d2", "chunk": "M1", "text": "A left click reveals a cell."},
        {"id": "d3", "chunk": "M1",
         "text": "The counter and the timer render at their start values."},
        {"id": "d4", "chunk": "M2",
         "text": "Chording a satisfied number opens its neighbours."},
        {"id": "d5", "chunk": "M2", "text": "Chording a wrong flag loses the game."},
        {"id": "d6", "chunk": "M2", "text": "Losing reveals every mine."},
        {"id": "d7", "chunk": "M3",
         "text": "Every rule R1-R6 has a test that fails if the rule is removed."},
    ]

    # THE REFUSAL S478 WROTE, EMBEDDED AS A LITERAL. O2 asserts EQUALITY, not a
    # substring: *"message byte-identical to today's"* is the requirement, and a
    # substring check would pass over an appended sentence.
    REFUSAL = (
        "this record asks to be recorded owns-none and m-notes is NOT RECORDED AS "
        "ANY MISSION TYPE THIS COULD READ, not 'initialization'. OWNS-NONE IS NOT A "
        "ROUTE A PRODUCT CHUNK MAY TAKE: it exists for the one Mission type that by "
        "definition delivers a TEST SYSTEM and no product behaviour, so it has no "
        "product clause to own. A product chunk that owns none of the done-line has "
        "not found a gap in the gate — it has a done-line nobody mapped to its "
        "slice, or it disowned work that is genuinely its own. Say which clauses are "
        "its slice and prove them, or record `bugs` and route what you found. (The "
        "type is read off the Mission's own state.json and is never inferred from a "
        "PRD.)")

    def board_run(self, clauses=None, chunks=None, missions=None):
        self.write_run(clauses=clauses if clauses is not None else self.SEVEN,
                       chunks=chunks if chunks is not None else self.CHUNKS,
                       missions=missions if missions is not None else self.MISSIONS)

    def merge_order(self):
        record = self.run_record()
        record["workOrder"]["merge_policy"] = "merge"
        self.save(self.data / "autopilot.json", record)

    def remove_worktrees(self):
        listed = subprocess.run(["git", "-C", str(self.repo), "worktree", "list",
                                 "--porcelain"], capture_output=True, text=True)
        for line in listed.stdout.splitlines():
            if line.startswith("worktree ") and line.split(" ", 1)[1] != str(self.repo):
                subprocess.run(["git", "-C", str(self.repo), "worktree", "remove",
                                "--force", line.split(" ", 1)[1]],
                               capture_output=True, text=True)

    def fill_checks(self):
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

    def blocked_record(self, record=None):
        """Every clause `blocked` with its reason. NOTHING IS DRIVEN.

        The ownership itself is NOT written here: on a mapped work order
        `prepare` already seeded every clause as another chunk's, with the
        declaration as its receipt. That is the whole shape under test.
        """
        record = record if record is not None else self.prepare()
        for row in record["clauses"]:
            row["verdict"] = "blocked"
            row["reason"] = "not delivered by this chunk; see its declared owner"
        self.write_record(record)
        return record

    # -- O1. THE DEFECT ----------------------------------------------------

    def test_O1_a_headless_chunk_with_no_mapped_clause_reaches_owns_none(self):
        """⚠ THE BOARD CHUNK. `ui: false` in the work order, zero clauses mapped

        to it by an honest mapping, so NO PICTURE EXISTS FOR IT TO SKIP. Before
        this it was refused forever: "OWNS-NONE IS NOT A ROUTE A PRODUCT CHUNK
        MAY TAKE", with no honest alternative — `pass` needs a clause it owns,
        `bugs` would need fabricated children, and mapping a UI clause onto it
        would be the overclaim corrected on d7 the same night.
        """
        self.board_run()
        self.assertEqual(HEADLESS_CHUNK(self.run_record(), MISSION,
                                        DL["done_line"](self.run_record()))[0], "M0")
        self.blocked_record()
        accepted, warnings = self.verify(OWNS_NONE)
        self.assertEqual(warnings, [])
        self.assertEqual(accepted["verdict"], OWNS_NONE)
        summary = accepted["exercised"]
        self.assertEqual(summary["owned"], [])
        self.assertEqual(sorted(summary["disowned"]), [c["id"] for c in self.SEVEN])
        self.assertEqual(summary["actions"], 0)
        self.assertEqual(summary["screenshots"], 0)
        # THE RECEIPT NAMES THE ROUTE AND THE SOURCE THE `ui: false` WAS QUOTED
        # FROM, so a reader can check the planning fact this rests on.
        receipt = summary["ownsNone"]
        self.assertEqual(receipt["headlessChunk"], "M0")
        self.assertIn("product.md#engine", receipt["uiSource"])
        self.assertIsNone(receipt["missionType"])
        # AND IT IS STILL NEVER A PASS.
        self.assertNotEqual(accepted["verdict"], "pass")
        self.assertEqual(set(summary["verdicts"].values()), {"blocked"})
        PROOF_SURFACE.add("a chunk the WORK ORDER declares `ui: false` with zero "
                          "clauses mapped to it reaches `owns-none` — it has no "
                          "picture to take, so there is nothing for the route to let "
                          "it skip")

    def test_O1b_the_readout_says_HEADLESS_and_never_the_test_system_sentence(self):
        """A readout that told the captain his board chunk "delivers a TEST

        SYSTEM and no product behaviour" would be the report saying something
        untrue about his own run. It names the chunk, the `ui: false`, its
        source, and that THE HEADLESS SUITE IS STILL OWED IN FULL.
        """
        self.board_run()
        self.blocked_record()
        accepted, _ = self.verify(OWNS_NONE)
        self.write_record(accepted)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            DL["exercised"](self.evidence / "done-line.json")
        out = printed.getvalue()
        self.assertIn("OWNS NONE (recorded blocked)", out)
        self.assertIn("declared `ui: false` in the WORK ORDER", out)
        self.assertIn("product.md#engine", out)
        self.assertIn("THE HEADLESS SUITE, WHICH IT STILL OWES IN FULL", out)
        self.assertNotIn("TEST SYSTEM and no product behaviour", out)
        PROOF_SURFACE.add("the readout names the HEADLESS route, its `ui_source` and "
                          "the suite still owed — never the test-system sentence that "
                          "belongs to an initialization Mission")

    # -- O2-O7. THE CONTROLS, WHICH ARE THE FENCE ---------------------------

    def test_O2_MUST_NOT_FIRE_a_ui_TRUE_chunk_with_no_clause_is_STILL_REFUSED(self):
        """⚠ THE CONTROL THE RE-CUT TURNS ON, AND THE MESSAGE IS ASSERTED

        BYTE-FOR-BYTE. A chunk WITH a visual surface that owns no clause has a
        picture it could have taken, so `owns-none` would be skipping it. The
        answer is the refusal S478 wrote, unchanged to the character — because
        what was wrong with that fence was WHERE IT WAS CUT, not what it says to
        a chunk that really is on the wrong side of it.
        """
        # M1 is `ui: true` and the mapping gives it d1-d3; hand those to M2 so
        # M1 owns nothing while keeping its visual surface.
        clauses = [dict(row, chunk="M2") if row["chunk"] == "M1" else dict(row)
                   for row in self.SEVEN]
        self.board_run(clauses=clauses, missions={"M0": {"id": ""},
                                                  "M1": {"id": MISSION},
                                                  "M2": {"id": ""},
                                                  "M3": {"id": ""}})
        self.assertIsNone(HEADLESS_CHUNK(self.run_record(), MISSION,
                                         DL["done_line"](self.run_record())))
        self.blocked_record()
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify(OWNS_NONE)
        self.assertEqual(str(caught.exception), self.REFUSAL)
        PROOF_SURFACE.add("a chunk WITH a visual surface that owns no clause is STILL "
                          "refused `owns-none`, in the byte-identical words S478 "
                          "wrote — the fence moved, it did not soften")

    def test_O3_MUST_NOT_FIRE_the_route_is_UNREACHABLE_BY_DISOWNING(self):
        """⚠ (b) IS A PLANNING FACT, NEVER A SEAT'S DECLARATION.

        The `grid` chunk is ui:true AND the mapping gives it three clauses. Its
        seat disowns all seven with receipts — the one move that would turn
        "owns clauses" into "owns none" on the RECORD — and it is still refused,
        because the condition is read off `workOrder.fields.chunks` and the
        mapped done-line and never off the record under test.
        """
        self.board_run(missions={"M0": {"id": ""}, "M1": {"id": MISSION},
                                 "M2": {"id": ""}, "M3": {"id": ""}})
        record = self.prepare()
        for row in record["clauses"]:
            row["owned"] = False
            row[NOT_OWNED_REASON] = "the seat says this is not its slice"
            row["verdict"] = "blocked"
            row["reason"] = "the seat did not prove it"
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify(OWNS_NONE)
        self.assertEqual(str(caught.exception), self.REFUSAL)
        # AND A HEADLESS CHUNK CANNOT BUY ITS WAY IN EITHER: M0 is ui:false but
        # the SAME disowning on a work order that DOES map a clause to it is
        # refused too.
        self.setUp()
        mapped_to_board = [dict(row, chunk="M0") if row["id"] == "d2" else dict(row)
                           for row in self.SEVEN]
        self.board_run(clauses=mapped_to_board)
        record = self.prepare()
        self.assertIsNone(HEADLESS_CHUNK(self.run_record(), MISSION,
                                         DL["done_line"](self.run_record())))
        for row in record["clauses"]:
            row["owned"] = False
            row[NOT_OWNED_REASON] = "the seat says this is not its slice"
            row["verdict"] = "blocked"
            row["reason"] = "the seat did not prove it"
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify(OWNS_NONE)
        self.assertEqual(str(caught.exception), self.REFUSAL)
        PROOF_SURFACE.add("the headless route is UNREACHABLE BY DISOWNING — a chunk "
                          "the plan gave clauses is refused even when its seat "
                          "disowns every one of them, headless or not")

    def test_O4_MUST_NOT_FIRE_the_initialization_route_is_UNCHANGED(self):
        """The first route is ALONGSIDE the second, never replaced by it, and

        its receipt is byte-identical to the one S478 wrote: no `headlessChunk`,
        no `uiSource`, and the test-system sentence on the readout.
        """
        self.write_mission(missionType="initialization")
        # A ui:TRUE chunk, so eligibility can ONLY be coming from the type.
        self.board_run(missions={"M0": {"id": ""}, "M1": {"id": MISSION},
                                 "M2": {"id": ""}, "M3": {"id": ""}})
        record = self.prepare()
        for row in record["clauses"]:
            row["owned"] = False
            row[NOT_OWNED_REASON] = "this chunk ships the TEST SYSTEM, not the product"
            row["verdict"] = "blocked"
            row["reason"] = "not delivered by this chunk"
        self.write_record(record)
        accepted, warnings = self.verify(OWNS_NONE)
        self.assertEqual(warnings, [])
        receipt = accepted["exercised"]["ownsNone"]
        self.assertEqual(receipt["missionType"], "initialization")
        self.assertNotIn("headlessChunk", receipt)
        self.assertNotIn("uiSource", receipt)
        self.write_record(accepted)
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            DL["exercised"](self.evidence / "done-line.json")
        self.assertIn("TEST SYSTEM and no product behaviour", printed.getvalue())
        PROOF_SURFACE.add("the `missionType: initialization` route is unchanged by "
                          "the re-cut — same eligibility, same receipt, same readout")

    def test_O5_MUST_NOT_FIRE_ui_false_anywhere_a_SEAT_can_write_it_is_IGNORED(self):
        """⚠ READ ONLY FROM `workOrder.fields.chunks`, AND NOWHERE ELSE.

        That is what makes this a record rather than a self-grant: `cmd_record`
        refuses `workOrder.*` outright, `cmd_init` is one-shot, and `brief.sh`
        will not accept a `ui` without a quoted `ui_source`. So a `ui: false`
        pasted into the Mission's own state.json, the run record's top level,
        config.json, or a chunk list outside the work order buys NOTHING.
        """
        plain = [{"id": c["id"], "title": c["title"], "depends_on": c["depends_on"]}
                 for c in self.CHUNKS]
        for where in ("mission state.json", "run record top level", "config.json",
                      "a chunks list outside the work order"):
            with self.subTest(where=where):
                self.setUp()
                self.board_run(chunks=plain)
                run = self.run_record()
                if where == "mission state.json":
                    self.write_mission(ui=False, ui_source="I say so")
                elif where == "run record top level":
                    run["ui"] = False
                    run["chunks"] = self.CHUNKS
                elif where == "config.json":
                    config = self.read("config.json")
                    config["chunks"] = self.CHUNKS
                    self.save(self.data / "config.json", config)
                else:
                    run["workOrder"]["chunks"] = self.CHUNKS
                self.save(self.data / "autopilot.json", run)
                self.assertIsNone(HEADLESS_CHUNK(self.run_record(), MISSION,
                                                 DL["done_line"](self.run_record())))
                self.blocked_record()
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify(OWNS_NONE)
                self.assertEqual(str(caught.exception), self.REFUSAL)
        PROOF_SURFACE.add("`ui: false` asserted anywhere other than "
                          "`workOrder.fields.chunks` — a Mission's state.json, the "
                          "run record, config.json — leaves the route SHUT")

    def test_O6_MUST_NOT_FIRE_an_UNMAPPED_done_line_leaves_the_route_SHUT(self):
        """⚠ THE THIRD CONDITION THE ADDENDUM DID NOT NAME, AND THE ROUTE IS

        UNSAFE WITHOUT IT. "No clause declares this chunk" is TRIVIALLY TRUE of
        an unmapped done-line, where every chunk owns everything by silence —
        so without this, every `ui: false` chunk on every work order briefed
        before tonight could reach the route BY DISOWNING, which is precisely
        what (b) exists not to be.
        """
        unmapped = [{"id": c["id"], "text": c["text"]} for c in self.SEVEN]
        self.board_run(clauses=unmapped)
        self.assertIsNone(HEADLESS_CHUNK(self.run_record(), MISSION,
                                         DL["done_line"](self.run_record())))
        record = self.prepare()
        for row in record["clauses"]:
            self.assertIsNone(row["owned"])
            row["owned"] = False
            row[NOT_OWNED_REASON] = "the seat says this is not its slice"
            row["verdict"] = "blocked"
            row["reason"] = "the seat did not prove it"
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify(OWNS_NONE)
        self.assertEqual(str(caught.exception), self.REFUSAL)
        PROOF_SURFACE.add("an UNMAPPED done-line leaves the headless route SHUT, so a "
                          "pre-S479 work order cannot reach it by disowning")

    def test_O7_MUST_NOT_FIRE_a_ui_flag_that_is_not_a_BOOL_leaves_it_SHUT(self):
        """UNKNOWN IS NEVER `false`. This answer only ever widens a merge path,

        so an absent `ui`, the STRING `"false"`, a null and a 0 all leave it
        shut — a chunk nobody declared headless is not a headless chunk.
        """
        for value in (None, "false", "no", 0, [], {}, "FALSE"):
            with self.subTest(ui=value):
                self.setUp()
                chunks = [dict(c) for c in self.CHUNKS]
                if value is None:
                    chunks[0].pop("ui")
                else:
                    chunks[0]["ui"] = value
                self.board_run(chunks=chunks)
                self.assertIsNone(HEADLESS_CHUNK(self.run_record(), MISSION,
                                                 DL["done_line"](self.run_record())))
                self.blocked_record()
                with self.assertRaises(DL["Refused"]) as caught:
                    self.verify(OWNS_NONE)
                self.assertEqual(str(caught.exception), self.REFUSAL)
        PROOF_SURFACE.add("a `ui` flag that is not a BOOL — absent, the string "
                          "\"false\", null, 0 — leaves the headless route shut, "
                          "because unknown is never false")

    # -- O8-O9. THE CERTIFIER AND THE REAL VERBS ----------------------------

    def test_O8_the_recheck_that_certifies_the_merge_AGREES(self):
        """THE RE-CHECK RE-MEASURES THE SAME TWO CONDITIONS BY THE SAME

        FUNCTION, off the work order on disk. And `ui` FLIPPED TO TRUE after the
        gate accepted the record REDS THERE — the planning fact is re-read, not
        believed because it was once true.
        """
        self.board_run()
        self.blocked_record()
        accepted, _ = self.verify(OWNS_NONE)
        self.write_record(accepted)
        _, summary = DL["reverify"](self.run_record(), MISSION, self.evidence,
                                    missions=self.missions)
        self.assertEqual(summary["owned"], [])
        self.assertEqual(summary["ownsNone"]["headlessChunk"], "M0")
        run = self.run_record()
        run["workOrder"]["fields"]["chunks"][0]["ui"] = True
        self.save(self.data / "autopilot.json", run)
        with self.assertRaises(DL["Refused"]) as caught:
            DL["reverify"](self.run_record(), MISSION, self.evidence,
                           missions=self.missions)
        self.assertEqual(str(caught.exception), self.REFUSAL)
        PROOF_SURFACE.add("the headless eligibility is RE-MEASURED by the re-check "
                          "that certifies the merge, and a `ui` flipped to true after "
                          "the gate reds there")

    def test_O9_THE_HONEST_ROUTE_EXISTS_END_TO_END(self):
        """THROUGH THE REAL VERBS, WITH NOTHING MOCKED: `live-check`,

        `live-check done --verdict owns-none`, and a `policy` merge call made by
        the component that did not write the record. This is the board chunk's
        whole night, and before tonight it had no end.
        """
        self.board_run()
        prepared = self.cli("live-check", MISSION, "--type", "cli")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        self.addCleanup(self.remove_worktrees)
        self.merge_order()
        self.fill_checks()
        self.blocked_record(self.record_on_disk())
        done = self.cli("live-check", "done", MISSION, "--verdict", OWNS_NONE)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        self.assertIn("OWNS NONE (recorded blocked)", done.stdout)
        self.assertIn("declared `ui: false` in the WORK ORDER", done.stdout)
        self.assertIn("THE HEADLESS SUITE, WHICH IT STILL OWES IN FULL", done.stdout)
        # THE PICTURE OBLIGATION STILL STAYS OUTSTANDING. Nothing here is a look.
        self.assertIn("THE PICTURE OBLIGATION STAYS OUTSTANDING", done.stdout)
        landed = self.cli("policy", "--mission", MISSION, "--verdict", "high",
                          "--live-check", OWNS_NONE)
        self.assertEqual(landed.returncode, 0, landed.stderr + landed.stdout)
        self.assertIn("ACTION: merge", landed.stdout)
        self.assertIn("PROVED NO PRODUCT CLAUSE", landed.stdout)
        PROOF_SURFACE.add("the headless chunk reaches a REAL MERGE CALL end to end, "
                          "and the picture obligation STILL stays outstanding — "
                          "nothing about this route is a look")


class ProofSurface(unittest.TestCase):
    """THE SUITE CANNOT GO GREEN WITHOUT EXERCISING WHAT IT CLAIMS TO PROVE.

    S467 reported `OK (skipped=7)` and nobody read the word `skipped`; row 63's
    answer is that an absent proof surface is a FAILURE THAT NAMES ITSELF, not
    a quiet pass. These are the four facts S473's session doc declares as its
    proof surface, and each is added to the ledger BY THE TEST THAT ESTABLISHED
    IT — so deleting, renaming or skipping any of them reddens this.
    """

    REQUIRED = {
        "a MIXED run's API clause reaches done on its exercised action sequence "
        "alone",
        "a UI clause with no declaration still cannot pass unexercised",
        "a wrongly-silent no-picture claim is REFUSED, so the declaration can "
        "never be a silent skip",
        "the no-visual-surface decision ARRIVES on the real verb readout and on "
        "the HTML the captain reads later",
        # FIX ROUND 1 — the headline deliverable, which nothing proved.
        "the PURE API-ONLY run — every clause excused, zero screenshots — "
        "reaches done at the gate AND on the re-check",
        # S477 — the unplanned hotfix's own five.
        "an INTERMEDIATE CHUNK of a multi-chunk run records a live-check pass on "
        "the clauses it owns, with the four it disowns named and receipted",
        "a disownership with NO RECEIPT is REFUSED, so the declaration can never "
        "be a silent skip",
        "a clause this Mission OWNS, blocked or failing, still refuses a pass "
        "after four others are disowned",
        "the disownership is RE-MEASURED by the re-check that certifies the "
        "merge, not only by the component that wrote it",
        "the disownership ARRIVES on the real verb readout and on the HTML the "
        "captain reads later",
        "`policy` — the component that did not write the record — re-checks it "
        "and reaches a REAL MERGE CALL with four clauses disowned, and still "
        "reds when the owned clauses' evidence is deleted",
        # S478 — the fourth outcome, and the fences that keep it narrow.
        "a Mission that genuinely owns NONE of the done-line records "
        "`owns-none` with a receipt per clause, and it is never a pass",
        "`policy` reaches a REAL MERGE CALL on an `owns-none` record it did not "
        "write, and says NO PRODUCT CLAUSE WAS PROVEN while doing it",
        "a PRODUCT chunk disowning every done-line clause is REFUSED "
        "`owns-none` BY NAME, so the route a game chunk could take does not "
        "exist",
        "a record that OWNS EVEN ONE CLAUSE is refused `owns-none` and sent "
        "back to the ordinary pass path",
        "a disownership with NO RECEIPT is still REFUSED under `owns-none`, by "
        "clause id",
        "`owns-none` is RE-MEASURED by the re-check that certifies the merge — "
        "a pasted-on token, a deleted receipt and a rewritten mission type all "
        "RED there",
        "`owns-none` SATISFIES NO PICTURE OBLIGATION, and it renders as OWNS "
        "NONE (recorded blocked) — never the pass token and never the pass CSS "
        "class — on the readout and the HTML the captain reads later",
        # S479 — the clause->chunk mapping, and the fences on it.
        "a done-line clause DECLARES the chunk that owns it, and a "
        "chunk Mission is judged against ITS OWN clauses instead of the "
        "whole product's",
        "an UNMAPPED done-line is byte-identical to what it was before "
        "the mapping existed — silence still means owned",
        "a product chunk that STILL owns nothing after the mapping is "
        "STILL refused `owns-none` in the same words — the cure is that "
        "a mapped chunk owns something, not that the refusal goes away",
        "a clause the mapping gives THIS chunk is OWNED and must be "
        "proven — it cannot be silently skipped",
        "a seat disowning a clause the mapping says it DOES own still "
        "needs its own reason, and is still refused without one",
        "the mapping can only ever disown a clause declared to ANOTHER "
        "chunk — never one this Mission owns, and never an unmapped one",
        "an owner naming a chunk the work order does not declare is "
        "REFUSED by name, so a typo cannot leave the done-line owned by "
        "nobody",
        "a Mission this run's own record cannot place in a chunk has "
        "nothing pre-seeded and owns every clause, as today — owning "
        "too much reds, owning too little passes",
        "the brief TELLS the seat which clauses the work order declared "
        "as its own, and says the mapping is the work order's to repair",
        "the mapped chunk reaches a REAL MERGE CALL end to end — "
        "`live-check`, `live-check done --verdict pass` and `policy`, "
        "which did not write the record",
        "the declared-owner receipt is RE-MEASURED by the re-check that "
        "certifies the merge, and a deleted one reds there",
    }

    def test_zzz_the_declared_proof_surface_was_exercised(self):
        missing = sorted(self.REQUIRED - PROOF_SURFACE)
        self.assertEqual(
            missing, [],
            "THIS SUITE WENT GREEN WITHOUT EXERCISING ITS OWN DECLARED PROOF "
            "SURFACE. NOT EXERCISED: " + "; ".join(missing))


if __name__ == "__main__":
    unittest.main(verbosity=2)
