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
                  ended=False, clauses=None, cadence=CADENCE):
        report = {"destination": "file", "required": True, "pictures": pictures}
        if viewports is not None:
            report["viewports"] = viewports
        done_when = {"text": done, "source": "product.md#acceptance"}
        if clauses is not None:
            done_when["clauses"] = clauses
        order = {"id": "wo-s464", "schema": "lcars-work-order-v1",
                 "merge_policy": "wait", "ceiling_policy": "ask",
                 "fields": {"slice": "done means somebody looked", "cadence": cadence,
                            "chunks": [{"id": "M0", "title": "notes", "depends_on": []}],
                            "report": report, "done_when": done_when}}
        if ended:
            order["endedAt"] = iso(START + 3600)
        self.save(self.data / "autopilot.json", {
            "startedAt": START, "cadence": cadence, "engine": "claude",
            "scope": ["M0"], "missions": {"M0": {"id": MISSION}},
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
        self.assertIn("clause d2 is recorded PASS with no screenshot at phone, desktop",
                      message)
        self.assertIn("A VERDICT WITH NO ARTEFACT IS REFUSED", message)

    def test_B1b_one_missing_viewport_is_still_refused_and_named(self):
        row = next(r for r in self.record["clauses"] if r["id"] == "d1")
        row["screenshots"] = [s for s in row["screenshots"] if s["viewport"] != "desktop"]
        self.write_record(self.record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("clause d1 is recorded PASS with no screenshot at desktop",
                      str(caught.exception))

    def test_B2_a_screenshot_of_the_wrong_dimensions_is_refused(self):
        shot = self.shot("d1", "phone")
        (self.evidence / shot["path"]).write_bytes(png(1280, 800, "wrong viewport"))
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        message = str(caught.exception)
        self.assertIn("measures 1280x800", message)
        self.assertIn("viewport 'phone' is 390x844", message)
        self.assertIn("wrong dimensions", message)

    def test_B3_retina_and_full_page_are_the_same_viewport_narrower_is_not(self):
        shot = self.shot("d1", "phone")
        path = self.evidence / shot["path"]
        for width, height, want in ((780, 1688, 2), (390, 4000, 1), (1170, 2532, 3)):
            with self.subTest(size=(width, height)):
                path.write_bytes(png(width, height, "dpr"))
                record, _ = self.verify("pass")
                measured = record["clauses"][0]["screenshots"][0]["measured"]
                self.assertEqual((measured["width"], measured["scale"]),
                                 (width, want))
        path.write_bytes(png(389, 844, "one pixel narrow"))
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("measures 389x844", str(caught.exception))

    def test_B4_a_file_that_is_not_an_image_is_refused(self):
        shot = self.shot("d1", "phone")
        (self.evidence / shot["path"]).write_text("I took a screenshot, honest.\n")
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("is not a PNG, JPEG, GIF or WEBP screenshot",
                      str(caught.exception))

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

    def test_B11_a_screenshot_naming_an_undeclared_viewport_is_refused(self):
        self.shot("d1", "phone")["viewport"] = "tablet"
        self.write_record(self.record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("viewport 'tablet' is not declared by the work order",
                      str(caught.exception))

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
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        self.assertIn("measures 390x844", str(caught.exception))
        self.assertIn("viewport 'desktop' is 1280x800", str(caught.exception))

    def test_F2_a_malformed_viewport_refuses_at_init_not_at_the_gate(self):
        bad = [({"name": "phone", "width": 0, "height": 844}, "positive integer"),
               ({"name": "", "width": 390, "height": 844}, "needs a name"),
               ({"name": "phone", "width": "390", "height": 844}, "positive integer")]
        for item, expected in bad:
            with self.subTest(viewport=item):
                with self.assertRaises(ValueError) as caught:
                    CLOCK["prepare"]({"fields": {
                        "cadence": CADENCE,
                        "report": {"destination": "file", "pictures": True,
                                   "viewports": [item]}}}, {}, self.data, "claude")
                self.assertIn(expected, str(caught.exception))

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
        self.assertIn("clause d1 is recorded PASS with no screenshot", str(caught.exception))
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

    # -- DEFECT B: one picture cannot back two clauses --------------------

    def test_H1_one_picture_cannot_back_two_clauses(self):
        record = self.drive(FIXED)
        d1 = next(r for r in record["clauses"] if r["id"] == "d1")
        d2 = next(r for r in record["clauses"] if r["id"] == "d2")
        for view in VIEWPORTS:
            (self.evidence / f"d2-{view['name']}.png").unlink()
        d2["screenshots"] = [dict(shot) for shot in d1["screenshots"]]
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        message = str(caught.exception)
        # IT NAMES THE SHARED FILE AND BOTH CLAUSE IDS — a refusal that said
        # only "duplicate screenshot" would send a seat through four artefacts.
        self.assertIn("d1-phone.png", message)
        self.assertIn("A SCREENSHOT IS KEYED TO THE CLAUSE IT PROVES", message)
        self.assertIn("both d1 and d2", message)
        # And the reuse never reaches the recorded count.
        self.assertIsNone(self.record_on_disk().get("exercised"))

    def test_H2_the_reuse_cannot_be_laundered_through_a_symlink(self):
        """Attack 3 established a symlink to a real image is accepted BY DESIGN.

        So the key is the RESOLVED real path, or two clauses would launder the
        reuse through a link and the fix would be decoration.
        """
        record = self.drive(FIXED)
        d1 = next(r for r in record["clauses"] if r["id"] == "d1")
        d2 = next(r for r in record["clauses"] if r["id"] == "d2")
        for view in VIEWPORTS:
            target = self.evidence / f"d2-{view['name']}.png"
            target.unlink()
            target.symlink_to(self.evidence / f"d1-{view['name']}.png")
        self.write_record(record)
        with self.assertRaises(DL["Refused"]) as caught:
            self.verify("pass")
        message = str(caught.exception)
        self.assertIn("d1-phone.png", message)
        self.assertIn("both d1 and d2", message)
        self.assertIn("RESOLVED real path", message)
        # MUST NOT FIRE: a symlink to this clause's OWN, UNIQUE image is still
        # accepted. The link is not the offence; the shared file is.
        self.setUp()
        record = self.drive(FIXED)
        d1 = next(r for r in record["clauses"] if r["id"] == "d1")
        link = self.evidence / "d1-phone-link.png"
        link.symlink_to(self.evidence / "d1-phone.png")
        next(s for s in d1["screenshots"] if s["viewport"] == "phone")["path"] = link.name
        self.write_record(record)
        accepted, warnings = self.verify("pass")
        self.assertEqual(accepted["exercised"]["screenshots"], 4)
        self.assertEqual(warnings, [])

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
            self.assertRegex(line, r"shot  \S+\.png  \w+ \d+x\d+ @\dx png: ")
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
            "the wrong viewport": ("wrong dimensions",
                                   lambda path: path.write_bytes(
                                       png(1280, 800, "wrong viewport"))),
            "not an image at all": ("is not a PNG, JPEG, GIF or WEBP screenshot",
                                    lambda path: path.write_text("honest.\n")),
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
