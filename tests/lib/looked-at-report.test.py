#!/usr/bin/env python3
"""S471 — THE REPORT SAYS WHAT WAS LOOKED AT.

THE FOURTH CLAUSE OF THE CAPTAIN'S OWN SENTENCE: *"have you been validating and
taking pictures AND INCLUDING THAT IN THE REPORTS?"* S464 built the first three.
It records a verdict per done-line clause, screenshots at the declared viewports
with their dimensions asserted, the action sequence that was driven and the
channel each finding was routed down — and NONE OF IT REACHED HIM UNLESS HE RAN
A VERB. That is row 62's outbox shape a third time: the obligation exists, the
evidence exists, and nothing carries it to the person who asked.

⚠ THIS SUITE IS ENTIRELY ABOUT DELIVERY, AND SO IT NEVER ASSERTS COMPOSITION.
Three sessions in a row shipped a signal that was computed and never arrived:
S465 wrote findings to a file whose only reader was unreachable; S467 measured a
stall for nineteen hours and told nobody; S469 delivered a message that rendered
as one line with a literal `\\n` in it. The row named the class — *a test that
asserts a signal was COMPOSED instead of DELIVERED is the defect wearing a hat*.
So every test below drives the REAL path (`ech.sh stalled`, `standup.py --run`,
`ech.sh report`) and asserts the fact ARRIVED, in the published artefact, in a
form a human can read.

WHO READS EACH SURFACE, AND THAT READER IS REACHABLE (row 63's rule 2):
  * the Tier 3 chat card — the captain, pasted into chat by the orchestrator;
    reachable because the beat's own obligation machinery (`unmet`/`delivered`)
    already refuses to go quiet until it is pasted. Proven here by driving
    `ech.sh stalled` and reading the card off its STDOUT.
  * the published standup page — the captain, at a URL; reachable because
    `standup.py --run` writes `index.html` and S458's relay publishes it.
    Proven here by reading the rendered page off disk.
  * `ech.sh report` — the captain, as a file he opens. Proven here by reading
    the written HTML.

THE TWO HAZARDS, BOTH MEASURED BEFORE A LINE WAS WRITTEN:
  1. `merge_item`'s HEADLINES ARE ASSERTED VERBATIM by several suites — S464
     learned it one file over, where rewording a queue receipt from "publish
     queue busy" to "publish-queue busy" broke `standup-publish-queue` test_9.
     The wording WAS the contract.
  2. The headline IS the beat's DEDUPE PAYLOAD: `needs_you_signature` is
     `json.dumps([(kind, mission, headline)])`. Row 62's S457 measured a gate
     re-raising itself SEVENTEEN times because its text embedded a growing count,
     so the signature changed every tick.
So everything this session renders lands in a NEW item key, never in `headline`,
`rec` or `run`, and `test_dedupe_signature_is_byte_identical_*` plus
`test_an_outstanding_picture_obligation_is_raised_once_*` hold both halves.

⚠ PICTURES IN THE REPORT MEANS PICTURES, NOT PATHS. Row 62's capstone produced
eleven real product screenshots and the captain still had to be handed them by
hand. So where a destination can carry an image it carries one — the standup
page base64-embeds every clause screenshot, `ech.sh report` renders each as an
`<img>` — and where it cannot, it SAYS WHICH DESTINATION CANNOT AND WHY rather
than degrading silently into a list of filenames. A chat card is text; it says
so in those words, and names the page that does carry the pictures.

THE DECLARED PROOF SURFACE IS THE S449 CAPSTONE RIG and `test_zzz_...` REFUSES
rather than skips when it is absent, because a suite that greens without
exercising the thing it exists to exercise is this row's central failure wearing
a green tick (S467's suite reported `OK (skipped=7)` with both halves of its own
proof surface skipped).
"""
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import re
import runpy
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from clock_harness import guard_clock_suite as setUpModule


SOURCE = Path(__file__).resolve().parents[2]
ECH = SOURCE / "skills/lcars-eeh/ech.sh"
STANDUP = SOURCE / "skills/lcars-standup/standup.py"
BEAT = SOURCE / "skills/lcars-eeh/progress-beat.py"
# The card's own label, and therefore the hanging indent `looked()` keys the
# end of the LOOKED block on. Pinned against the product in
# `test_no_line_this_session_adds_runs_past_the_cards_own_border`, so it
# cannot drift away from `progress-beat.LOOKED_LABEL` unnoticed.
LOOKED_LABEL = "LOOKED"
START = 2000000000
RIG = Path(os.environ.get("LCARS_S449_RIG",
                          Path.home() / "Projects/lcars-dev/s449-capstone-rig"))
# The S449 run's own startedAt, read off its board — the same constant
# tests/lib/ech-velocity.test.py measured it at, not a second guess.
RIG_START = 1797832800
HOUR = 3600
VIEWPORTS = [{"name": "phone", "width": 390, "height": 844},
             {"name": "desk", "width": 1280, "height": 800}]
DONE_WHEN = ("1. The board renders at every declared viewport.\n"
             "2. A left click reveals a cell.\n"
             "3. A flagged cell cannot be revealed.")


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def png(path, width, height):
    """A real PNG of exactly these pixel dimensions.

    REAL BYTES, NOT A STUB: `done-line.py:image_size` reads the IHDR out of the
    file and `lcars-standup/standup.py:picture_mime` decompresses the IDAT
    stream before it will embed anything. A fixture of fake bytes would prove
    the renderer runs, not that a picture arrived.
    """
    raw = b"".join(b"\x00" + b"\x40\x80\xc0" * width for _ in range(height))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b""))


def noisy_png(path, width, height, seed):
    """A real PNG of these dimensions that DOES NOT COMPRESS.

    The flat-colour fixture above deflates to a few hundred bytes, so a board
    built from it can never reach the 4 MiB inline budget however many pictures
    it has - and the budget is the thing under test. Deterministic (a seeded
    `random.Random`, whose stream is a documented guarantee), so two renders of
    one board stay byte-identical, which the budget-order control rests on.
    """
    noise = random.Random(seed)
    raw = bytearray()
    for _ in range(height):
        raw.append(0)
        raw += noise.randbytes(width * 3)

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 1))
        + chunk(b"IEND", b""))


def done_line_record(live_check_dir, mission, *, shots=True):
    """A COMPLETED S464 record, in the exact shape `done-line.py verify` writes.

    Hand-written rather than driven through `live-check done` because that verb
    needs a worktree, a branch and a git ancestry check; the SHAPE is what this
    session renders, and it is taken from `done-line.py`'s own `prepare`,
    `check_screenshot`, `check_actions` and `check_routing` return values, not
    invented here.
    """
    if shots:
        png(live_check_dir / "d1-phone.png", 390, 844)
        png(live_check_dir / "d1-desk.png", 1280, 800)
        png(live_check_dir / "d2-phone.png", 390, 844)
    (live_check_dir / "finding-d3.md").write_text(
        "a flagged cell was revealed by a left click\n")

    def shot(name, view, width, height, observation):
        return {"viewport": view, "path": str((live_check_dir / name).resolve()),
                "observation": observation,
                "measured": {"width": width, "height": height,
                             "format": "png", "scale": 1}}

    clauses = [
        {"id": "d1", "text": "The board renders at every declared viewport.",
         "digest": "d1d", "verdict": "pass", "reason": "", "routing": None,
         "actions": [
             {"clause": "d1", "step": 1, "action": "open the board",
              "expect": "a 9x9 grid", "observed": "a 9x9 grid"},
             {"clause": "d1", "step": 2, "action": "resize to 390x844",
              "expect": "the grid stays square", "observed": "the grid stayed square"}],
         "screenshots": ([shot("d1-phone.png", "phone", 390, 844,
                               "nine columns, no horizontal scroll"),
                          shot("d1-desk.png", "desk", 1280, 800, "grid centred")]
                         if shots else [])},
        {"id": "d2", "text": "A left click reveals a cell.", "digest": "d2d",
         "verdict": "pass", "reason": "", "routing": None,
         "actions": [{"clause": "d2", "step": 1, "action": "click cell 4,4",
                      "expect": "it reveals", "observed": "it revealed a 3"}],
         "screenshots": ([shot("d2-phone.png", "phone", 390, 844,
                               "cell 4,4 shows a 3")] if shots else [])},
        {"id": "d3", "text": "A flagged cell cannot be revealed.", "digest": "d3d",
         "verdict": "fail", "reason": "a flagged cell revealed on a left click",
         "actions": [{"clause": "d3", "step": 1,
                      "action": "flag cell 1,1 then left click it",
                      "expect": "nothing happens", "observed": "it revealed a mine"}],
         "screenshots": [],
         "routing": {"channel": "logged-bug", "landed": False,
                     "decidedBy": {"rule": "branch is not an ancestor of main"},
                     "evidence": str((live_check_dir / "finding-d3.md").resolve()),
                     "filing": "filed", "mission": "m-bug-1"}},
    ]
    actions = sum(len(c["actions"]) for c in clauses)
    screenshots = sum(len(c["screenshots"]) for c in clauses)
    return {
        "mission": mission, "branch": f"chunk/{mission}", "stage": "verify",
        "doneLine": {"text": DONE_WHEN, "source": "workOrder.fields.done_when",
                     "digest": "abc123"},
        "pictures": True, "viewports": VIEWPORTS, "viewportsSource": "declared",
        "preparedAt": iso(START + 1200), "verifiedAt": iso(START + 3000),
        "verdict": "bugs", "clauses": clauses,
        "exercised": {
            "clauses": len(clauses),
            "verdicts": {c["id"]: c["verdict"] for c in clauses},
            "unverified": [], "actions": actions, "screenshots": screenshots,
            "viewports": [f"{v['name']} {v['width']}x{v['height']}" for v in VIEWPORTS],
            "viewportsSource": "declared", "pictures": True,
            "failing": ["d3"], "blocked": [],
            "steps": [f"{a['clause']}.{a['step']} {a['action']}"
                      for c in clauses for a in c["actions"]],
        },
    }


class Harness(unittest.TestCase):
    """A disposable run, driven through the REAL CLIs, with every clock, engine
    and forge redirected into this fixture. Nothing here ever reaches the
    captain's own `~/Library/LaunchAgents`, his crontab, port 8765 or a worker.
    """

    def setUp(self):
        scratch = SOURCE / ".test-artifacts"
        scratch.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="s471-", dir=scratch)
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.repo = self.base / "repo"
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        self.data = self.repo / ".git/lcars"
        (self.data / "missions").mkdir(parents=True)
        self.home = self.base / "home"
        self.home.mkdir()
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.external = self.base / "external.log"
        for name in ("claude", "copilot", "gh", "crontab", "launchctl"):
            shim = self.bin / name
            shim.write_text(
                "#!/bin/sh\nprintf '%s\\n' \"$0 $*\" >> \"$S471_EXTERNAL\"\nexit 99\n")
            shim.chmod(0o755)
        notify = self.bin / "notify"
        notify.write_text("#!/bin/sh\nexit 0\n")
        notify.chmod(0o755)
        self.env = dict(
            os.environ, HOME=str(self.home), PATH=f"{self.bin}:{os.environ['PATH']}",
            LCARS_ECH_CWD=str(self.repo), LCARS_SELF_CMD="lcars-ech",
            LCARS_NOTIFY=str(notify), S471_EXTERNAL=str(self.external),
            LCARS_ECH_AS="", LCARS_ECH_CALLER="",
            LCARS_NOW=str(START + 3600), LCARS_VERSION_CHECK="0",
            LCARS_GH_BIN=str(self.bin / "gh"),
            LCARS_WORKER_BIN=str(self.bin / "copilot"),
            LCARS_COPILOT_BIN=str(self.bin / "copilot"),
            LCARS_CLAUDE_BIN=str(self.bin / "claude"),
            LCARS_CRONTAB_BIN=str(self.bin / "crontab"),
            LCARS_LAUNCHCTL_BIN=str(self.bin / "launchctl"),
            LCARS_LAUNCHAGENTS_DIR=str(self.base / "agents"),
            LCARS_CLOCK_SUITE_ACTIVE="1",
            LCARS_OWNER_ENFORCE="0", PYTHONDONTWRITEBYTECODE="1")
        self.addCleanup(self.assert_no_external_calls)

    def assert_no_external_calls(self):
        self.assertFalse(self.external.exists(),
                         "a worker, forge or real-clock path was called")

    # -- fixture -----------------------------------------------------------
    def save(self, name, value, *, root=None):
        path = (root or self.data) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n")

    def board(self, *, done_line=True, obligation="satisfied", shots=True,
              root=None):
        """A run with one chunk at the verify gate under `merge_policy: wait`."""
        root = root or self.data
        self.save("config.json", {"standup": "file", "engine": "copilot",
                                  "testCommand": "true", "numberOne": False},
                  root=root)
        self.save("missions/m-core/state.json",
                  {"id": "m-core", "stage": "verify",
                   "title": "the minefield reveals itself", "created": iso(START)},
                  root=root)
        self.save("missions/m-core/waves.json",
                  [{"tickets": [{"id": "t1"}, {"id": "t2"}]},
                   {"tickets": [{"id": "t3"}, {"id": "t4"}]}], root=root)
        (root / "missions/m-core/events.jsonl").write_text("".join(
            json.dumps({"type": "ticket_green", "ticket": t}) + "\n"
            for t in ("t1", "t2", "t3", "t4")))
        lc = root / "missions/m-core/live-check"
        png(lc / "target.png", 390, 844)
        self.save("missions/m-core/live-check/checks.json",
                  [{"id": "c1",
                    "target": {"verdict": "pass", "observation": "the board renders",
                               "evidence": "target.png"},
                    "control": {"verdict": "fail", "observation": "ablated build is blank",
                                "evidence": "target.png"}}], root=root)
        run = {
            "startedAt": START, "cadence": "10 minutes", "scope": ["M0"],
            "missions": {"M0": {"id": "m-core"}},
            "drivers": {"m-core": {"pid": 1}}, "delegates": {}, "questions": {},
            "report": {"destination": "file", "required": False},
            "workOrder": {"merge_policy": "wait", "fields": {
                "slice": "minesweeper", "chunks": [{"id": "M0"}],
                "done_when": DONE_WHEN,
                "report": {"pictures": True, "viewports": VIEWPORTS}}},
            "liveChecks": {},
        }
        if done_line:
            record = done_line_record(lc, "m-core", shots=shots)
            self.save("missions/m-core/live-check/done-line.json", record, root=root)
            self.save("missions/m-bug-1/state.json",
                      {"id": "m-bug-1", "stage": "plan", "type": "bug",
                       "parentMission": "m-core", "title": "a flagged cell reveals"},
                      root=root)
            run["liveChecks"]["m-core"] = {
                "verdict": "bugs", "evidence": str(lc.resolve()),
                "at": START + 3000, "doneLine": record["exercised"]}
        if obligation:
            self.save("standups/picture-obligations.json", {"entries": [
                {"id": "pictures:m-core", "mission": "m-core", "unit": "M0",
                 "status": obligation, "queuedAt": iso(START + 1200),
                 "scope": f"run:{START}"}]}, root=root)
        self.save("autopilot.json", run, root=root)
        return run

    # -- the real CLIs -----------------------------------------------------
    def cli(self, *args, now=None, cwd=None):
        env = dict(self.env)
        if now is not None:
            env["LCARS_NOW"] = str(now)
        return subprocess.run(["bash", str(ECH), *args], cwd=str(cwd or self.repo),
                              env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=120)

    def card(self, result):
        """The boxed card a tick printed, verbatim, or '' for a Tier 1 tick."""
        lines = result.stdout.splitlines()
        for index, line in enumerate(lines):
            if line.startswith("━━━ LCARS"):
                for end in range(index + 1, len(lines)):
                    if re.fullmatch("━+", lines[end]):
                        return "\n".join(lines[index:end + 1])
        return ""

    def looked(self, result):
        """The LOOKED block of the card, UNWRAPPED into one normalised string.

        The block is wrapped to the card's 60-character border with a hanging
        indent (MEASURED: the first draft ran to 176 characters on a card whose
        own S452 note says it must be readable in four seconds on a phone).
        Asserting a phrase against the raw card would therefore be testing the
        WRAP POSITION, not the fact. This joins the block back up so every
        assertion is about what ARRIVED, and
        `test_no_line_this_session_adds_runs_past_the_cards_own_border` is what
        holds the wrap itself.

        ⚠ FIX ROUND 1 — IT ENDS THE BLOCK ON THE INDENT, NOT ON THREE LETTERS.
        It used to stop at the first STRIPPED line starting "REC", "RUN" or
        "WHY" — and `looked_card_lines` hangs its continuations at the same
        words it wraps, so a viewport line that wrapped immediately before
        "RECORDED AT THIS VIEWPORT)" ended the block mid-sentence and every
        assertion after it silently asked about nothing. MEASURED: it truncated
        two of this session's new cards, and an `assertNotIn` against a
        truncated block is a test that cannot fail. A continuation is indented
        by exactly `6 + len(label) + 1`; a new field is not.
        """
        card = self.card(result)
        pad = " " * (6 + len(LOOKED_LABEL) + 1)
        block, collecting = [], False
        for line in card.splitlines():
            stripped = line.strip()
            if not collecting:
                collecting = stripped.startswith(LOOKED_LABEL)
            elif not line.startswith(pad):
                break
            if collecting:
                block.append(stripped)
        return " ".join(" ".join(line.split()) for line in block)

    def published(self, root=None):
        """The directory of the NEWEST published standup — page and `img/`.

        S478 needs the copied bytes, not only the page text: "shown" means the
        picture is beside the page AND inline in it, and a test that reads only
        the HTML cannot tell an embedded picture from a mentioned one.
        """
        root = root or self.data
        pages = sorted((root / "standups").glob("*/index.html"))
        self.assertTrue(pages, "the standup published no page at all")
        return max(pages, key=lambda path: path.parent.name).parent

    def standup(self, now=None, cwd=None):
        env = dict(self.env)
        if now is not None:
            env["LCARS_NOW"] = str(now)
        result = subprocess.run(["python3", str(STANDUP), "--run"],
                                cwd=str(cwd or self.repo), env=env,
                                stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        root = (cwd or self.repo) / ".git/lcars" if cwd else self.data
        published = sorted((root / "standups").glob("*/index.html"))
        self.assertTrue(published, "the standup published no page at all")
        newest = max(published, key=lambda path: path.parent.name)
        return newest.read_text()

    def standup_mission(self, mission="m-core", now=None):
        """The PER-MISSION page, through the same real CLI.

        ⚠ THIS HELPER EXISTS BECAUSE ITS ABSENCE WAS THE DEFECT. The first draft
        of this suite drove `--run` twice and `--mission` not once, and the
        per-Mission page therefore composed the whole looked-at card, published
        `rightNow.lookedAt` into its own `standup.json`, embedded the clause
        pictures in its feed - and rendered the words "What was looked at" ZERO
        times, which nothing here could see. A surface with no coverage is a
        surface with no delivery guarantee.
        """
        env = dict(self.env)
        if now is not None:
            env["LCARS_NOW"] = str(now)
        before = {path.parent for path in (self.data / "standups").glob("*/index.html")} \
            if (self.data / "standups").is_dir() else set()
        result = subprocess.run(["python3", str(STANDUP), "--mission", mission],
                                cwd=str(self.repo), env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        fresh = [path for path in (self.data / "standups").glob("*/index.html")
                 if path.parent not in before]
        self.assertTrue(fresh, "the per-Mission standup published no page at all")
        return max(fresh, key=lambda path: path.parent.name).read_text()

    def heavy_board(self, chunks=4):
        """Several chunks whose clause screenshots together EXCEED the 4 MiB
        inline budget - the shape the capstone is, and the one the budget was
        never measured on until it rendered 80% of a five-chunk run's pictures
        as dead paths.
        """
        self.save("config.json", {"standup": "file", "engine": "copilot",
                                  "testCommand": "true", "numberOne": False})
        ids = [f"m-c{index}" for index in range(chunks)]
        run = {
            "startedAt": START, "cadence": "10 minutes",
            "scope": [f"M{index}" for index in range(chunks)],
            "missions": {f"M{index}": {"id": mid} for index, mid in enumerate(ids)},
            "drivers": {mid: {"pid": 1} for mid in ids}, "delegates": {},
            "questions": {}, "report": {"destination": "file", "required": False},
            "workOrder": {"merge_policy": "wait", "fields": {
                "slice": "minesweeper",
                "chunks": [{"id": f"M{index}"} for index in range(chunks)],
                "done_when": DONE_WHEN,
                "report": {"pictures": True, "viewports": VIEWPORTS}}},
            "liveChecks": {},
        }
        seed = 1
        for mid in ids:
            self.save(f"missions/{mid}/state.json",
                      {"id": mid, "stage": "verify", "title": f"{mid} renders",
                       "created": iso(START)})
            self.save(f"missions/{mid}/waves.json",
                      [{"tickets": [{"id": "t1"}, {"id": "t2"}]}])
            (self.data / f"missions/{mid}/events.jsonl").write_text("".join(
                json.dumps({"type": "ticket_green", "ticket": t}) + "\n"
                for t in ("t1", "t2")))
            lc = self.data / f"missions/{mid}/live-check"
            clauses = []
            for number in (1, 2, 3):
                shots = []
                for view in VIEWPORTS:
                    name = f"d{number}-{view['name']}.png"
                    noisy_png(lc / name, 400, 340, seed)
                    seed += 1
                    shots.append({"viewport": view["name"],
                                  "path": str((lc / name).resolve()),
                                  "observation": f"{mid} d{number} at {view['name']}",
                                  "measured": {"width": 400, "height": 340,
                                               "format": "png", "scale": 1}})
                clauses.append({
                    "id": f"d{number}", "text": f"clause {number} of {mid}",
                    "digest": f"d{number}d", "verdict": "pass", "reason": "",
                    "routing": None,
                    "actions": [{"clause": f"d{number}", "step": 1,
                                 "action": f"drive d{number}", "expect": "it works",
                                 "observed": "it worked"}],
                    "screenshots": shots})
            record = {
                "mission": mid, "branch": f"chunk/{mid}", "stage": "verify",
                "doneLine": {"text": DONE_WHEN, "source": "workOrder.fields.done_when",
                             "digest": "abc123"},
                "pictures": True, "viewports": VIEWPORTS,
                "viewportsSource": "declared",
                "preparedAt": iso(START + 1200), "verifiedAt": iso(START + 3000),
                "verdict": "pass", "clauses": clauses,
                "exercised": {"clauses": 3,
                              "verdicts": {c["id"]: c["verdict"] for c in clauses},
                              "unverified": [], "actions": 3, "screenshots": 6,
                              "viewports": [f"{v['name']} {v['width']}x{v['height']}"
                                            for v in VIEWPORTS],
                              "viewportsSource": "declared", "pictures": True,
                              "failing": [], "blocked": [], "steps": []},
            }
            self.save(f"missions/{mid}/live-check/done-line.json", record)
            run["liveChecks"][mid] = {"verdict": "pass", "evidence": str(lc.resolve()),
                                      "at": START + 3000, "doneLine": record["exercised"]}
        self.save("autopilot.json", run)
        return ids

    def report(self, now=None):
        out = self.base / "report.html"
        result = self.cli("report", "--out", str(out), now=now)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return out.read_text()

    def items(self, *, now=START + 3600, root=None):
        """The beat's RAW item list, from the real module against real files."""
        module = runpy.run_path(str(BEAT))
        root = root or self.data
        run = json.loads((root / "autopilot.json").read_text())
        snapshot = module["snapshot"](root, run, {"m-core"})
        items = module["needs_you_items"](run, snapshot, now)
        return module, items


class Delivery(Harness):
    """ARRIVAL, on each of the three surfaces, through its real driver."""

    def test_the_chat_card_carries_the_per_clause_verdicts(self):
        """The thing S464 recorded and nothing carried: a verdict per clause.

        Driven through `ech.sh stalled`, read off its STDOUT — the bytes the
        orchestrator pastes into chat. Not `merge_item(...)` called directly:
        that would assert COMPOSITION, which is the defect wearing a hat.
        """
        self.board()
        result = self.cli("stalled")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("⚑ NEEDS YOU", self.card(result))
        looked = self.looked(result)
        self.assertIn("3/3 done-line clauses judged", looked)
        for clause, verdict in (("d1", "pass"), ("d2", "pass"), ("d3", "FAIL")):
            self.assertIn(f"{clause} {verdict}", looked)

    def test_the_chat_card_carries_the_viewports_with_their_measured_dimensions(self):
        """DECLARED and MEASURED, both. Showing only the declared size would be
        showing the expectation; S464 refuses a shot whose dimensions do not
        match, so the measurement is the fact worth carrying."""
        self.board()
        looked = self.looked(self.cli("stalled"))
        self.assertIn("phone 390x844 shot 390x844", looked)
        self.assertIn("desk 1280x800 shot 1280x800", looked)

    def test_the_chat_card_carries_the_actions_driven_and_the_routing(self):
        self.board()
        looked = self.looked(self.cli("stalled"))
        self.assertIn("4 action(s) driven, 3 screenshot(s) recorded", looked)
        self.assertIn("d3 → logged-bug: filed as m-bug-1", looked)

    def test_the_chat_card_says_it_cannot_carry_an_image_and_names_what_can(self):
        """PICTURES, NOT PATHS — and where a destination cannot carry one, it
        says so and names the one that does, rather than degrading silently
        into a list of filenames (which the captain already refused once)."""
        self.board()
        result = self.cli("stalled")
        self.assertIn("pictures: in the published standup page", self.looked(result))
        self.assertIn("a card is text", self.looked(result))
        self.assertNotIn("d1-phone.png", self.card(result))

    def test_the_published_standup_page_carries_the_clause_verdicts(self):
        self.board()
        page = self.standup()
        self.assertIn("What was looked at, against the running product", page)
        self.assertIn('data-clause="d1" data-verdict="pass"', page)
        self.assertIn('data-clause="d3" data-verdict="fail"', page)
        self.assertIn("A flagged cell cannot be revealed.", page)

    def test_the_published_standup_page_carries_the_measured_viewports(self):
        self.board()
        page = self.standup()
        self.assertIn("phone 390x844, desk 1280x800", page)
        self.assertIn("phone measured 390x844", page)
        self.assertIn("desk measured 1280x800", page)

    def test_the_published_standup_page_carries_the_routing_and_the_channel(self):
        self.board()
        page = self.standup()
        self.assertIn("ROUTED", page)
        self.assertIn("logged-bug — filed as m-bug-1", page)

    def test_the_published_standup_page_carries_the_pictures_not_the_paths(self):
        """THE HEADLINE OF THIS SESSION'S PICTURE RULE. The page is a
        destination that CAN carry an image, so every clause screenshot is
        embedded in it as bytes, captioned with the clause it proves and the
        dimensions it measured. A page that listed filenames would be the thing
        row 62's capstone already produced, after which he still had to be
        handed the shots by hand."""
        self.board()
        page = self.standup()
        self.assertIn("data:image/png;base64,", page)
        for clause, view, size in (("d1", "phone", "390x844"),
                                   ("d1", "desk", "1280x800"),
                                   ("d2", "phone", "390x844")):
            self.assertIn(f"Done-line clause {clause} — {view} {size}", page)

    def test_ech_report_renders_every_screenshot_as_an_image(self):
        """`ech.sh report` used to carry a LIST OF FILENAMES, each a link. An
        `<img>` is what this destination can carry, so it carries one."""
        self.board()
        page = self.report()
        self.assertIn("<img loading=\"lazy\"", page)
        self.assertEqual(page.count("<img loading=\"lazy\""), 4,
                         "one <img> per screenshot on disk")

    def test_ech_report_carries_what_was_looked_at_per_chunk(self):
        self.board()
        page = self.report()
        self.assertIn('id="looked-title"', page)
        self.assertIn("viewports (declared): phone 390x844, desk 1280x800", page)
        self.assertIn("phone measured 390x844", page)
        self.assertIn("ROUTED down logged-bug", page)
        self.assertIn("filed as m-bug-1", page)

    def test_ech_report_stays_clock_free_so_a_re_render_is_byte_identical(self):
        """The page's own standing claim ("nothing on that page comes from a
        clock — re-render it and it is identical") is a claim S471 could have
        broken by rendering an obligation's AGE. It renders the recorded STATUS
        and the time it was OWED SINCE instead, and this holds that line."""
        self.board(obligation="unsatisfied")
        first = self.report(now=START + 3600)
        second = self.report(now=START + 99999)
        self.assertEqual(first, second)
        # S481 — THE PICTURE OBLIGATION'S BANNER IS GONE WITH ITS QUEUE, and
        # what sits in that slot is NOBODY CHECKED, which this fixture's chunk
        # is not: it drove four actions and recorded three shots. The fact is
        # asserted where it is reachable, in `NobodyChecked` below.


    def test_ech_report_carries_the_picture_bytes_not_a_route_to_them(self):
        """THE CAPTAIN MAILS THIS FILE. An `<img src>` that is a relative path
        into `.git/lcars/missions/...` is a picture only while the page stays
        exactly that many directories from the repo - moved, mailed or uploaded
        on its own it loses every screenshot and he is back to being handed the
        shots by hand, which is the defect row 62's capstone already produced.
        PROVEN BY MOVING THE PAGE, because that is what self-contained means.
        """
        self.board()
        page = self.report()
        self.assertIn('src="data:image/png;base64,', page)
        self.assertEqual(page.count('src="data:image/png;base64,'),
                         page.count('<img loading="lazy"'),
                         "every screenshot on this page must carry its own bytes")
        elsewhere = self.base / "mailed"
        elsewhere.mkdir()
        (elsewhere / "report.html").write_text(page)
        moved = (elsewhere / "report.html").read_text()
        self.assertIn('src="data:image/png;base64,', moved)
        self.assertNotIn('src="../', moved)

    def test_ech_report_names_the_clause_each_screenshot_backs(self):
        """The Screenshots grid is a DIRECTORY LISTING, so its captions named
        the chunk and the filename and never the clause. With the default
        `d1/d2/d3` ids across five chunks those cannot be told apart; the record
        knows, two keys away, so the caption says it."""
        self.board()
        page = self.report()
        self.assertIn("clause d1 at phone 390x844", page)
        self.assertIn("clause d1 at desk 1280x800", page)


class Controls(Harness):
    """Both directions, and the must-NOT-fire one is the one that matters."""

    def test_a_run_with_no_done_line_record_renders_exactly_as_it_does_today(self):
        """THE CONTROL THE SESSION WAS GIVEN: no record, no new line, no new
        dedupe field. An absent record is not a claim that nothing was looked
        at — `done-line.py due`'s plan line is the surface that chases a missing
        look, and it reaches the AGENT, not this card."""
        self.board(done_line=False, obligation=None)
        card = self.card(self.cli("stalled"))
        self.assertIn("⚑ NEEDS YOU", card)
        self.assertNotIn("LOOKED", card)
        self.assertNotIn("done-line clauses judged", card)
        _, items = self.items()
        # BY IDENTIFIER, never by count: the MERGE item for m-core is the one
        # this session touches. A tick on a board whose only driver is a pid
        # that does not exist also raises a driverless RULING, which is S465's
        # and not ours; naming the kind is what keeps this control honest.
        merges = [item for item in items if item["kind"] == "MERGE"]
        self.assertEqual([sorted(item) for item in merges],
                         [["headline", "kind", "mission", "rec", "run"]],
                         "a run with no look must carry NO new item key")

    def test_a_run_with_no_done_line_record_has_no_looked_at_block_on_the_page(self):
        """ABSENT, NOT EMPTY. An empty block would read as "nothing was found",
        which is a claim; absence reads as "no look is on record"."""
        self.board(done_line=False, obligation=None)
        page = self.standup()
        self.assertNotIn("What was looked at, against the running product", page)
        self.assertNotIn("looked-clauses", page)

    def test_an_unreadable_done_line_record_renders_as_though_absent(self):
        """A side-file fault never breaks the card. Row 62's own rule for the
        publish queue, applied to this record."""
        self.board()
        (self.data / "missions/m-core/live-check/done-line.json").write_text("{ not json")
        card = self.card(self.cli("stalled"))
        self.assertIn("⚑ NEEDS YOU", card)
        self.assertNotIn("LOOKED", card)

    def test_dedupe_signature_is_byte_identical_with_and_without_a_look(self):
        """HAZARD 2, HELD. The signature is `(kind, mission, headline)` and
        nothing this session renders goes into any of the three."""
        self.board()
        module, with_look = self.items()
        signature_with = module["needs_you_signature"](with_look)
        shutil.rmtree(self.data)
        (self.data / "missions").mkdir(parents=True)
        self.board(done_line=False, obligation=None)
        module, without = self.items()
        self.assertEqual(signature_with, module["needs_you_signature"](without))
        merge_with = next(i for i in with_look if i["kind"] == "MERGE")
        merge_without = next(i for i in without if i["kind"] == "MERGE")
        self.assertIn("looked", merge_with)
        self.assertNotIn("looked", merge_without)

    def test_an_outstanding_picture_obligation_is_raised_once_not_once_per_cadence(self):
        """ROW 62's S457 MEASURED SEVENTEEN RE-RAISES of one gate because its
        text embedded a changing figure. An obligation's AGE changes every tick
        BY CONSTRUCTION, so if it reached the headline this card would become a
        notification every cadence — approval fatigue by construction. Driven
        over five real ticks an hour apart: the card is composed ONCE and every
        later tick finds it already pending."""
        self.board(obligation="unsatisfied")
        first = self.cli("stalled", now=START + 3600)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        for tick in range(2, 6):
            result = self.cli("stalled", now=START + tick * 3600)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        beats = json.loads(
            (self.data / "autopilot/progress-beat.json").read_text())["beats"]
        needing = [beat for beat in beats if beat.get("needsYouSignature")]
        self.assertEqual(len(needing), 1,
                         "the MERGE ask was raised more than once across five ticks: "
                         + json.dumps([b.get("needsYouSignature") for b in needing]))
        signatures = {beat["needsYouSignature"] for beat in needing}
        self.assertEqual(len(signatures), 1)
        # S481 — THE AGE CANNOT REACH THE DEDUPE PAYLOAD BECAUSE THERE IS NO AGE.
        # The clock-derived field this guarded is deleted with the queue, so the
        # guard is now structural rather than textual: nothing in the signature
        # may vary per tick, and five real ticks an hour apart prove it above.
        self.assertNotIn("PICTURES OWED", next(iter(signatures)))

    def test_a_clause_with_no_verdict_is_a_red_never_a_pass(self):
        """AN ABSENCE OF EVIDENCE IS A RED (row 63's standing rule). A clause
        the record leaves unjudged is named as unjudged on the page, never
        folded into the judged count."""
        self.board()
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        record["clauses"][1]["verdict"] = None
        path.write_text(json.dumps(record, indent=2))
        page = self.standup()
        self.assertIn("NO VERDICT RECORDED", page)
        self.assertIn("2 of 3 clauses judged", page)

    def test_a_screenshot_outside_the_mission_is_named_not_dropped(self):
        """THE RECURRING CLASS, REFUSED: the factory captures the exact signal
        and then discards it. A shot whose recorded path resolves outside the
        Mission cannot be embedded — `evidence_moment` RAISES on it — so it is
        rendered WITH ITS REASON instead of vanishing, and the page still
        renders (a page that refuses to render is worth less than a page that
        says one reading could not be taken)."""
        self.board()
        outside = self.base / "elsewhere.png"
        png(outside, 390, 844)
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        record["clauses"][0]["screenshots"][0]["path"] = str(outside.resolve())
        path.write_text(json.dumps(record, indent=2))
        page = self.standup()
        self.assertIn("carried as a path, not as an image", page)
        self.assertIn("resolves outside this Mission", page)

    # =====================================================================
    # S478 — THE RUN ROOT IS THE RUN'S OWN EVIDENCE AREA.
    # =====================================================================
    # HOLOGRAM-COMMAND-MODE.md:1149 tells the ECH to capture its pictures under
    # `.git/lcars/` ("the RECORD goes to the run root; the PICTURE should as
    # well"), and the ECH obeyed it exactly. `evidence_moment` then measured a
    # Mission's recorded evidence against the MISSION DIRECTORY and RAISED, so
    # on the 2026-12-28 capstone run the whole standup died with
    #     missions/lcars-20261228-001-424f/live-check/checks.json:
    #     evidence escapes the Mission
    # Two separate faults, and the second is the worse one:
    #   A. the scope was wrong — a Mission legitimately cites the orchestrator's
    #      own run-root captures, which is precisely what the doc instructs, and
    #      the orchestrator-observation card already reads those same files fine;
    #   B. it RAISED. One unshowable picture destroyed the captain's entire
    #      report. That is row 62's "the report does not reach him" class, and
    #      no path this renderer takes may ever kill the page over one shot.
    # Anything genuinely outside the run root is STILL refused — but it degrades
    # into the shape a missing original already takes, with the reason and the
    # path named on the page, because silently dropping evidence is worse than
    # naming the problem.

    def test_a_live_check_shot_under_the_run_root_is_shown_not_refused(self):
        """FAULT A AND FAULT B TOGETHER, ON THE REAL PATH. Pre-cure this does
        not render a degraded card — `standup.py --run` EXITS NON-ZERO and
        there is no page at all. After the cure the run-root shot is not merely
        named: it is copied beside the page and embedded in it."""
        self.board()
        shot = self.data / "shots/fnd-desktop.png"
        noisy_png(shot, 1280, 800, 478)
        checks = self.data / "missions/m-core/live-check/checks.json"
        rows = json.loads(checks.read_text())
        rows[0]["control"]["evidence"] = str(shot.resolve())
        checks.write_text(json.dumps(rows, indent=2))
        page = self.standup()
        raw = shot.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        copied = self.published() / f"img/{digest}.png"
        self.assertTrue(copied.is_file(),
                        "the run-root shot was never copied beside the page")
        self.assertEqual(copied.read_bytes(), raw,
                         "the copy beside the page is not the recorded bytes")
        self.assertIn(base64.b64encode(raw).decode()[:96], page,
                      "the run-root shot is named on the page but not SHOWN in it")
        self.assertNotIn("evidence not recorded", page)

    def test_live_check_evidence_inside_the_mission_is_unchanged(self):
        """CONTROL. The mission-directory case — every live check the fixture
        records — keeps working exactly as it does today."""
        self.board()
        page = self.standup()
        target = self.data / "missions/m-core/live-check/target.png"
        raw = target.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        self.assertTrue((self.published() / f"img/{digest}.png").is_file())
        self.assertIn(base64.b64encode(raw).decode()[:96], page)
        self.assertIn("Live check c1", page)
        self.assertNotIn("evidence not recorded", page)

    def test_live_check_evidence_outside_the_run_root_degrades_not_dies(self):
        """CONTROL, AND IT IS FAULT B'S OWN TEST. A shot in a scratch dir, in
        `/tmp` or in the repo working tree is NOT the run's evidence and is
        still refused — but refusing it must cost one card, not the report. The
        page renders, the omission reuses the SAME degrade shape a missing
        original takes, and it names WHICH file and WHY."""
        self.board()
        stray = self.base / "stray.png"
        noisy_png(stray, 390, 844, 479)
        checks = self.data / "missions/m-core/live-check/checks.json"
        rows = json.loads(checks.read_text())
        rows[0]["control"]["evidence"] = str(stray.resolve())
        checks.write_text(json.dumps(rows, indent=2))
        page = self.standup()
        self.assertIn("evidence not recorded", page)
        self.assertIn("outside this run", page)
        self.assertIn(str(stray.resolve()), page,
                      "the page must name WHICH file it would not show")
        # the REST of the report still arrived
        self.assertIn("Live check c1", page)
        self.assertIn("What was looked at", page)
        digest = hashlib.sha256(stray.read_bytes()).hexdigest()
        self.assertFalse((self.published() / f"img/{digest}.png").is_file(),
                         "a file outside the run root was copied beside the page")

    def test_a_run_with_no_live_check_evidence_renders_as_today(self):
        """CONTROL. Nothing on this path fires when no live check recorded any
        evidence at all; the page is the one it has always been."""
        self.board()
        (self.data / "missions/m-core/live-check/checks.json").unlink()
        page = self.standup()
        self.assertNotIn("Live check", page)
        self.assertNotIn("evidence not recorded", page)
        self.assertIn("What was looked at", page)

    def test_a_declared_viewport_with_no_shot_says_so(self):
        """Silence is not a pass. A viewport the work order declared and nothing
        was shot at is NAMED on the card, not quietly omitted."""
        self.board()
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        for clause in record["clauses"]:
            clause["screenshots"] = [shot for shot in clause["screenshots"]
                                     if shot["viewport"] != "desk"]
        path.write_text(json.dumps(record, indent=2))
        looked = self.looked(self.cli("stalled"))
        self.assertIn("desk 1280x800 (NO SHOT RECORDED AT THIS VIEWPORT)", looked)

    def test_an_unfiled_routing_is_named_as_unfiled(self):
        """S464's own warning, carried to the surfaces: `file-bug` prints "no
        bug mission was filed" for bugs it DID file, which is how two missions
        were double-filed on 2026-12-23. An `unverified` filing must never read
        as done."""
        self.board()
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        record["clauses"][2]["routing"].update(filing="unverified", mission=None)
        path.write_text(json.dumps(record, indent=2))
        self.assertIn("NO FILED MISSION IS ON DISK FOR IT",
                      self.looked(self.cli("stalled")))
        self.assertIn('id="looked-title"', self.report())

    def test_the_run_is_not_parked_by_anything_this_session_renders(self):
        """DO NOT BUILD A STALL — five were built in this row. `next` is the one
        surface a seat reads for its next move, and a run-wide `mission: "-"`
        question turns it into "NOTHING ELSE IS OFFERED". This session raises no
        question, no alarm and no plan line, and that is asserted rather than
        reasoned about."""
        self.board(obligation="unsatisfied")
        self.cli("stalled")
        result = self.cli("next")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("NOTHING ELSE IS OFFERED", result.stdout)
        run = json.loads((self.data / "autopilot.json").read_text())
        self.assertEqual([qid for qid, q in (run.get("questions") or {}).items()
                          if q.get("mission") in (None, "-")], [])

    def test_no_line_this_session_adds_runs_past_the_cards_own_border(self):
        """MEASURED, AND IT WAS A REAL DEFECT. The first draft rendered a
        176-character line inside a 60-character card border — three wrapped
        lines on a phone for one line of a card whose own S452 note says it
        "has to be read in four seconds on a phone", where a 284-character line
        measured as SEVEN wrapped lines. The LOOKED block is now wrapped to the
        border with a hanging indent and nothing is truncated. Bounded on the
        lines this session ADDED; the REC line is long at HEAD and the captain
        accepted it, so this is not a rule about every line on the card."""
        self.board(obligation="unsatisfied")
        card = self.card(self.cli("stalled"))
        module = runpy.run_path(str(BEAT))
        label = module["LOOKED_LABEL"]
        self.assertEqual(label, LOOKED_LABEL,
                         "the card's label moved and `looked()`'s hanging-indent "
                         "terminator did not move with it")
        block, collecting = [], False
        for line in card.splitlines():
            if line.strip().startswith(label):
                collecting = True
            elif collecting and line.strip().startswith(("REC", "RUN", "WHY")):
                collecting = False
            if collecting:
                block.append(line)
        self.assertTrue(block, "no LOOKED block was rendered at all")
        over = [(len(line), line) for line in block if len(line) > module["CARD_WIDTH"]]
        self.assertEqual(over, [], f"LOOKED lines past the card border: {over}")
        # and nothing was lost to the wrapping
        joined = " ".join(" ".join(line.split()) for line in block)
        self.assertIn("filed as m-bug-1", joined)

    def test_a_captain_written_identifier_too_wide_for_the_border_is_broken(self):
        """THE BOUND ABOVE WAS WORD-WRAP ONLY, AND IT VARIED NOTHING.

        `looked_card_lines` wrapped on SPACES, so it bounded a long LINE and not
        a long TOKEN: a single token wider than the 47 characters left inside the
        60-character border sailed through untouched. MEASURED at 105 characters
        for a `done_when` clause id and 89 for a routed bug-mission id. The ids
        LCARS mints are short - `lcars-YYYYMMDD-NNN-fp` is 23 and the default
        clause ids are `d1..dn` - so the overflow needs a hand-written one; but
        THE CAPTAIN WRITES THE DONE-LINE, which makes it a reachable input, not a
        theoretical one. Its own tick, because the beat DEDUPES a repeated card:
        a second `stalled` on one fixture renders no card and proves nothing.
        """
        self.board(obligation="unsatisfied")
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        long_clause = "d1-the-board-renders-at-every-single-one-of-the-declared-viewports-0001"
        record["clauses"][0]["id"] = long_clause
        for action in record["clauses"][0]["actions"]:
            action["clause"] = long_clause
        long_view = "phone-portrait-at-the-smallest-width-the-captain-ever-opens-it-on"
        record["viewports"] = [dict(record["viewports"][0], name=long_view)]
        for shot in record["clauses"][0]["screenshots"]:
            shot["viewport"] = long_view
        long_bug = "m-bug-a-very-long-bug-mission-identifier-nobody-would-ever-shorten-0001"
        record["clauses"][2]["routing"]["mission"] = long_bug
        path.write_text(json.dumps(record, indent=2))
        card = self.card(self.cli("stalled"))
        module = runpy.run_path(str(BEAT))
        label = module["LOOKED_LABEL"]
        block, collecting = [], False
        for line in card.splitlines():
            if line.strip().startswith(label):
                collecting = True
            elif collecting and line.strip().startswith(("REC", "RUN", "WHY")):
                collecting = False
            if collecting:
                block.append(line)
        self.assertTrue(block, "no LOOKED block was rendered at all")
        over = [(len(line), line) for line in block if len(line) > module["CARD_WIDTH"]]
        self.assertEqual(over, [], f"LOOKED lines past the card border: {over}")
        # NOTHING TRUNCATED: a truncated verdict is a verdict nobody can act on,
        # so each long token is on the card in full, in pieces.
        joined = "".join("".join(line.split()) for line in block)
        for token in (long_clause, long_view, long_bug):
            self.assertIn(token, joined, token)

    def test_a_batched_item_keeps_every_chunks_look_named_by_chunk(self):
        """MERGE items cannot batch today — `run` is `lcars-ech land <mission>`,
        which differs per mission — but a batching key that silently DROPPED
        what was looked at would be the recurring class again. Proven on a
        hand-built pair that DOES share a remedy."""
        self.board()
        module, items = self.items()
        twin = dict(items[0], mission="m-twin", looked=["twin look"])
        pair = [dict(items[0], run="same", rec="same"),
                dict(twin, run="same", rec="same")]
        batched = module["batch_items"](pair)
        self.assertEqual(len(batched), 1)
        self.assertIn("m-twin: twin look", batched[0]["looked"])
        self.assertTrue(any(line.startswith("m-core: ") for line in batched[0]["looked"]))



class PerMissionPage(Harness):
    """THE SURFACE THE SUITE DROVE ZERO TIMES.

    `standup.py --mission <m>` is the page the captain opens for ONE chunk, and
    the first version of this session composed the whole looked-at card for it -
    published `rightNow.lookedAt` into its `standup.json` with `clausesJudged: 3`
    and embedded five clause pictures in its feed - then rendered the words
    "What was looked at" ZERO times, because the renderer was nested inside the
    run-scope branch while `lookedAt` was ALSO excluded from both generic
    fallback renderers, which do run here. COMPOSED AND DROPPED, the exact class
    this suite's own docstring names. Nothing saw it because nothing drove
    `--mission`: the suite used `"--run"` twice and `--mission` not at all.
    """

    def test_the_per_mission_page_says_what_was_looked_at(self):
        """DELIVERY, on the per-Mission page, in the words he asked for."""
        self.board()
        page = self.standup_mission()
        self.assertIn("What was looked at", page)
        self.assertIn('id="looked-at"', page)
        self.assertIn("looked-clause", page)
        self.assertIn("Viewports", page)
        self.assertIn("logged-bug", page)

    def test_the_per_mission_page_carries_the_same_facts_as_the_run_page(self):
        """ROW 61's RULE ACROSS SCOPES: the same facts in the same words. A
        per-Mission page that paraphrased the run page would be two surfaces
        able to disagree about one record."""
        self.board(obligation="unsatisfied")
        mission_page = self.standup_mission()
        run_page = self.standup()
        for fact in ("The board renders at every declared viewport.",
                     "logged-bug — filed as m-bug-1",
                     "phone measured 390x844"):
            self.assertIn(fact, mission_page, fact)
            self.assertIn(fact, run_page, fact)

    def test_the_per_mission_page_embeds_the_clause_pictures(self):
        """It already put the bytes in its feed before this fix; that half was
        never the defect, and it stays asserted so a narrowing of this page
        cannot quietly take it away."""
        self.board()
        page = self.standup_mission()
        self.assertIn("data:image/png;base64,", page)
        self.assertIn("Done-line clause d1 — phone 390x844", page)

    def test_a_per_mission_page_with_no_record_has_no_looked_at_block(self):
        """ABSENT, NOT EMPTY - the same control the run page has. An empty card
        here would read as "nothing was found", which is a claim."""
        self.board(done_line=False)
        page = self.standup_mission()
        self.assertNotIn("What was looked at", page)
        self.assertNotIn('id="looked-at"', page)


class PictureBudget(Harness):
    """80% OF THE EVIDENCE WAS A DEAD PATH, WITH THE CURE ALREADY ON DISK.

    MEASURED on a five-chunk, thirty-screenshot board: 6 embedded, 24 omitted,
    and all six belonged to the LAST chunk, so chunks 1-4 got no picture at all.
    The omission was honestly NAMED - but every one of the thirty was ALSO
    copied to `standups/<ts>/img/<sha>.png` beside the page, and `index.html`
    referenced `img/` ZERO times while rendering the omitted shots as their
    original paths. A byte-identical copy sat unlinked next to dead text, on the
    shape the capstone actually is.
    """

    def test_every_recorded_picture_can_be_looked_at_from_the_page(self):
        """THE CAPTAIN'S OWN TEST: "if I can look at it". Not one recorded
        screenshot may render as text alone."""
        self.heavy_board()
        page = self.standup()
        newest = max((path.parent for path in (self.data / "standups").glob("*/index.html")),
                     key=lambda path: path.name)
        pages = [path.read_text() for path in sorted(newest.glob("*.html"))]
        inline = sum(blob.count('src="data:image/png;base64,') for blob in pages)
        beside = sum(len(re.findall(r'src="img/[^"]+"', blob)) for blob in pages)
        self.assertEqual(inline + beside, 24,
                         "every recorded screenshot must be viewable from the page")
        self.assertGreater(beside, 0,
                           "this board must exceed the inline budget or it proves nothing")
        for blob in pages:
            for ref in set(re.findall(r'src="(img/[^"]+)"', blob)):
                self.assertTrue((newest / ref).is_file(), f"{ref} is referenced and absent")
        self.assertIn("img/", page)

    def test_the_card_names_what_it_could_not_embed(self):
        """The headline used to end "the pictures themselves are below" on a
        page where most of them were not below at all, and the card never named
        the omission its own feed notice did."""
        self.heavy_board()
        page = self.standup()
        self.assertNotIn("the pictures themselves are below", page)
        self.assertIn("embedded in the log below", page)
        self.assertIn("shown from the byte-identical copy stored beside this page", page)

    def test_the_inline_budget_is_spread_across_the_chunks(self):
        """"THE LAST CHUNK GETS ALL SIX" IS THE WORST DISTRIBUTION of a scarce
        budget on a run whose whole point is five chunks. `budget_full` LATCHES,
        so the order the pictures are offered in decides everything; they are
        offered round robin across the chunks now, and the notice says so."""
        ids = self.heavy_board()
        page = self.standup()
        newest = max((path.parent for path in (self.data / "standups").glob("*/index.html")),
                     key=lambda path: path.name)
        blob = "".join(path.read_text() for path in sorted(newest.glob("*.html")))
        for mid in ids:
            posts = [part for part in re.split(r"(?=<article)", blob) if mid in part]
            inline = sum(part.count('src="data:image/png;base64,') for part in posts)
            self.assertGreater(inline, 0, f"{mid} got no inline picture at all")
        self.assertIn("round robin across the chunks", page)

    def test_the_budget_outcome_is_the_same_on_a_second_render(self):
        """DETERMINISM IS THE PRICE OF A ROUND ROBIN: two renders of one board
        must choose the same pictures in the same order, or the page is not
        reviewable."""
        self.heavy_board()
        first = self.standup()
        second = self.standup()
        pick = lambda blob: re.findall(
            r'src="(img/[^"]+|data:image/png;base64,[A-Za-z0-9+/]{24})', blob)
        self.assertEqual(pick(first), pick(second))

    def test_the_notice_counts_a_shot_excluded_before_the_feed(self):
        """4 EMBEDDED OF 5 RECORDED READ AS "0 OMITTED". A clause screenshot
        that resolves outside its Mission is `continue`d before it becomes a
        feed picture, so it reached neither tally and the notice's own
        arithmetic did not add up. The per-shot line always named it; the count
        did not, and the count is what a reader scans."""
        def counts(page):
            notice = re.search(r"Pictures: (\d+) embedded; (\d+) omitted", page)
            self.assertTrue(notice, "the page lost its picture notice entirely")
            return int(notice[1]), int(notice[2])

        self.board()
        inside = counts(self.standup())
        self.assertEqual(inside[1], 0, "nothing is omitted on an unmodified board")
        outside = self.base / "elsewhere.png"
        png(outside, 390, 844)
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        record["clauses"][0]["screenshots"][0]["path"] = str(outside.resolve())
        path.write_text(json.dumps(record, indent=2))
        after = counts(self.standup())
        # ONE shot moved from embedded to omitted, so the TOTAL cannot change.
        self.assertEqual(after[0], inside[0] - 1)
        self.assertEqual(after[0] + after[1], inside[0] + inside[1])
        self.assertGreaterEqual(after[1], 1)


# ===========================================================================
# S481 — THE REPORT SAYS PLAINLY WHEN NOBODY CHECKED
# ===========================================================================
# THE TRADE THIS SESSION MAKES, AND THE HALF THAT HAS TO BE LOUD. The gate that
# refused a merge for a missing or partial done-line record is deleted on the
# captain's ruling — it cured the wrong failure and could not be satisfied
# unattended. What stands in its place is VISIBILITY, which is the right KIND of
# accountability: a chunk nobody opened reaches done, and every surface that
# renders it says NOBODY CHECKED THIS CHUNK in those words. If that line is
# quiet, the deletion was a loss.


class NobodyChecked(Harness):
    """The chunk nobody opened, on the card, the page and `ech.sh report`."""

    def unchecked(self):
        """The record the gate writes for a chunk nobody drove.

        Exactly what `done-line.py verify` produces: every clause present and
        unjudged, nothing driven, nothing recorded, and `nobodyChecked` stamped
        on the summary by the producer rather than derived by a reader.
        """
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        for clause in record["clauses"]:
            clause["verdict"] = None
            clause["actions"] = []
            clause["screenshots"] = []
            clause["routing"] = None
        record["exercised"] = dict(
            record["exercised"], verdicts={}, judged=[], actions=0, screenshots=0,
            distinctFiles=0, files=[], steps=[], failing=[], blocked=[],
            unverified=[c["id"] for c in record["clauses"]], nobodyChecked=True)
        path.write_text(json.dumps(record, indent=2))
        run = json.loads((self.data / "autopilot.json").read_text())
        run["liveChecks"]["m-core"]["doneLine"] = record["exercised"]
        (self.data / "autopilot.json").write_text(json.dumps(run, indent=2))
        return record

    def test_a_chunk_nobody_opened_says_so_on_the_card(self):
        self.board()
        self.unchecked()
        card = self.looked(self.cli("stalled"))
        self.assertIn("NOBODY CHECKED THIS CHUNK", card)

    def test_a_chunk_nobody_opened_says_so_on_the_published_page(self):
        self.board()
        self.unchecked()
        page = self.standup()
        self.assertIn("NOBODY CHECKED", page)
        self.assertIn("no action driven and no evidence recorded", page)

    def test_a_chunk_nobody_opened_says_so_in_ech_report(self):
        self.board()
        self.unchecked()
        self.assertIn("NOBODY CHECKED THIS CHUNK", self.report())

    def test_MUST_NOT_FIRE_a_chunk_somebody_DID_check_says_none_of_it(self):
        """THE CONTROL, BOTH WAYS. A banner that renders over a chunk whose
        evidence is on disk is the false alarm that teaches a reader to skip
        it, which is exactly how the obligation's own alarms stopped working."""
        self.board()
        self.assertNotIn("NOBODY CHECKED", self.standup())
        self.assertNotIn("NOBODY CHECKED", self.report())
        self.assertNotIn("NOBODY CHECKED", self.looked(self.cli("stalled")))


# ===========================================================================
# S481 FIX ROUND 1 — THE VISIBILITY HAS TO BE HONEST, OR THE DELETION IS A LOSS
# ===========================================================================
# A fresh adversarial tester drove the shipped tree and found the banner SILENT
# on the one state a forgetful seat actually produces. This session's whole
# trade is VISIBILITY INSTEAD OF REFUSAL, so a banner that does not fire is not
# a cosmetic defect — it is the trade not being made. NOTHING BELOW RE-ADDS A
# GATE: every assertion is about what a surface SAYS, and every driven verb
# still exits 0.
#
# ⚠ AND IT IS DRIVEN, NOT STAMPED. `NobodyChecked` above hand-stamps
# `nobodyChecked=True` into the fixture, which proves the RENDERERS and leaves
# the COMPUTATION — the half that was actually wrong — unexercised for a whole
# session. Every test here runs the real `done-line.py prepare`, makes the edit
# a forgetful seat makes, and records it through the real `live-check done`.


class ForgetfulVerdict(Harness):
    """The record a seat writes when it forgets: a verdict and nothing behind it."""

    DL = SOURCE / "skills/lcars-eeh/done-line.py"

    def doneline(self, *argv):
        return subprocess.run(
            ["python3", str(self.DL), *[str(a) for a in argv]],
            cwd=str(self.repo), env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=120)

    def prepared(self, mid="m-core", run=None):
        """The SEEDED record, written by the real `prepare`.

        `prepare` is what `live-check <m> --type …` runs, and it seeds every row
        `"verdict": null, "screenshots": [], "actions": []`. Driving it is the
        only way the shape under test is the shape the product produces: a
        hand-written fixture is a guess about the producer.
        """
        if run is None:
            run = self.board(done_line=False, obligation=None)
        run["workOrder"]["id"] = "wo-s481"
        # The authority layer refuses a work order with no ceiling policy, and
        # `policy` is one of the surfaces under test here.
        run["workOrder"]["ceiling_policy"] = "ask"
        self.save("autopilot.json", run)
        evdir = self.data / f"missions/{mid}/live-check"
        made = self.doneline("prepare", self.data / "autopilot.json", mid, evdir)
        self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
        return evdir / "done-line.json"

    def record_verdict(self, mid="m-core", verdict="pass"):
        return self.cli("live-check", "done", mid, "--verdict", verdict)

    def forget(self, mid="m-core", keep=None, run=None):
        """THE EDIT A SEAT ACTUALLY MAKES AT HOUR SEVENTEEN: `pass` typed into
        the seeded rows and nothing else — no action, no screenshot. `keep`
        limits it to a subset of clause ids, which is the half-filled record.
        """
        path = self.prepared(mid, run=run)
        record = json.loads(path.read_text())
        rows = [row for row in record["clauses"]
                if keep is None or row["id"] in keep]
        for row in rows:
            row["verdict"] = "pass"
        record["clauses"] = rows
        path.write_text(json.dumps(record, indent=2))
        done = self.record_verdict(mid)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done, json.loads(path.read_text())

    def honest(self, mid="m-core", run=None):
        """THE CONTROL'S OWN RECORD, DRIVEN THE SAME WAY: a verdict with a driven
        action and a real measured picture behind every clause."""
        path = self.prepared(mid, run=run)
        record = json.loads(path.read_text())
        evdir = path.parent
        for row in record["clauses"]:
            name = f"{row['id']}-phone.png"
            png(evdir / name, 390, 844)
            row["verdict"] = "pass"
            row["actions"] = [{"clause": row["id"], "step": 1,
                               "action": "opened the board and looked",
                               "expect": "it renders", "observed": "it rendered"}]
            row["screenshots"] = [
                {"viewport": "phone", "path": str((evdir / name).resolve()),
                 "observation": "nine columns, no horizontal scroll"}]
        path.write_text(json.dumps(record, indent=2))
        done = self.record_verdict(mid)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done, json.loads(path.read_text())

    def merge_call(self, mid="m-core"):
        answered = self.cli("policy", "--mission", mid, "--verdict", "high",
                            "--live-check", "pass")
        self.assertEqual(answered.returncode, 0,
                         answered.stdout + answered.stderr)
        self.assertIn("ACTION:", answered.stdout,
                      "the merge call must still ANSWER — this is not a gate")
        return answered.stdout

    # -- D1 ---------------------------------------------------------------

    def test_D1_a_bare_verdict_computes_as_nobody_checked(self):
        """THE SEVEREST ONE, AND IT IS THE PRODUCER UNDER TEST. `nobodyChecked`
        was `not judged and actions == 0 and screenshots == 0`, and `judged`
        collects any clause carrying `pass` — so typing `pass` into the seeded
        rows, which is EXACTLY what a seat forgets with, computed the banner
        away while every count stayed zero. A recorded verdict with no action
        and no screenshot behind it is not a look."""
        done, record = self.forget()
        summary = record["exercised"]
        self.assertEqual(summary["actions"], 0, summary)
        self.assertEqual(summary["screenshots"], 0, summary)
        self.assertEqual(summary["verdicts"],
                         {"d1": "pass", "d2": "pass", "d3": "pass"})
        self.assertTrue(summary["nobodyChecked"],
                        "a verdict with nothing behind it is NOT a look")

    def test_D1_the_gate_says_it_on_its_own_output(self):
        done, _ = self.forget()
        self.assertIn("NOBODY CHECKED THIS", done.stdout)

    def test_D1_the_merge_call_says_it(self):
        """THE SURFACE THAT MATTERS MOST TO AN UNATTENDED RUN. `policy` is where
        a run with nobody awake decides, and it said nothing at all: the banner
        only fired when NO verdict was recorded, and the forgetful seat records
        one."""
        self.forget()
        self.assertIn("NOBODY CHECKED THIS", self.merge_call())

    def test_D1_ech_report_says_it(self):
        self.forget()
        self.assertIn("NOBODY CHECKED THIS CHUNK", self.report(),
                      "the report never said it")

    def test_D1_the_published_standup_says_it(self):
        self.forget()
        page = self.standup()
        self.assertIn("NOBODY CHECKED", page, "the published page never said it")
        self.assertIn("no action driven and no evidence recorded", page,
                      "the page said it in other words")

    def test_D1_the_chat_card_says_it(self):
        self.forget()
        self.assertIn("NOBODY CHECKED THIS CHUNK",
                      self.looked(self.cli("stalled")))

    def test_D1_MUST_NOT_FIRE_a_driven_look_is_branded_nowhere(self):
        """THE CONTROL, DRIVEN THROUGH THE SAME PRODUCER. A banner over a chunk
        whose evidence is on disk is the false alarm that teaches a reader to
        skip it — which is precisely how the picture obligation's own alarms
        stopped working."""
        done, record = self.honest()
        summary = record["exercised"]
        self.assertEqual(summary["actions"], 3, summary)
        self.assertEqual(summary["screenshots"], 3, summary)
        self.assertFalse(summary["nobodyChecked"], summary)
        self.assertNotIn("NOBODY CHECKED", done.stdout)
        self.assertNotIn("NOBODY CHECKED", self.merge_call())
        self.assertNotIn("NOBODY CHECKED", self.report(),
                         "the report branded a chunk whose evidence is on disk")
        self.assertNotIn("NOBODY CHECKED", self.standup(),
                         "the page branded a chunk whose evidence is on disk")
        self.assertNotIn("NOBODY CHECKED", self.looked(self.cli("stalled")))

    # -- D2 ---------------------------------------------------------------

    def test_D2_the_standup_renders_a_verdict_with_no_record_on_disk(self):
        """THE HEADLINE CASE, AND BOTH CAPSTONE RUNS DIED IN IT. A chunk with a
        recorded verdict and NO done-line record on disk is the state this
        session made reachable, and `standup.py` cited that absent file as the
        provenance of the very row it creates BECAUSE the file is absent:
        `FileNotFoundError`, rc=1, nothing rendered, banner unreachable."""
        run = self.board(done_line=False, obligation=None)
        run["liveChecks"]["m-core"] = {"verdict": "pass", "at": START + 3000,
                                       "evidence": str(
                                           (self.data / "missions/m-core/live-check"
                                            ).resolve())}
        self.save("autopilot.json", run)
        self.assertFalse(
            (self.data / "missions/m-core/live-check/done-line.json").exists())
        page = self.standup()
        self.assertIn("NOBODY CHECKED", page, "the page rendered without it")

    def test_D2_the_per_mission_page_renders_it_too(self):
        run = self.board(done_line=False, obligation=None)
        run["liveChecks"]["m-core"] = {"verdict": "pass", "at": START + 3000,
                                       "evidence": str(
                                           (self.data / "missions/m-core/live-check"
                                            ).resolve())}
        self.save("autopilot.json", run)
        self.assertIn("NOBODY CHECKED", self.standup_mission(),
                      "the per-Mission page rendered without it")

    # -- D3 ---------------------------------------------------------------

    def two_chunks(self):
        """One honest chunk and one nobody opened — the shape of a long run."""
        run = self.board(done_line=False, obligation=None)
        run["scope"] = ["M0", "M1"]
        run["missions"]["M1"] = {"id": "m-second"}
        run["drivers"]["m-second"] = {"pid": 2}
        run["workOrder"]["fields"]["chunks"] = [{"id": "M0"}, {"id": "M1"}]
        self.save("missions/m-second/state.json",
                  {"id": "m-second", "stage": "verify",
                   "title": "the second chunk", "created": iso(START)})
        self.save("missions/m-second/waves.json",
                  [{"tickets": [{"id": "t1"}]}], root=self.data)
        self.honest("m-core", run=run)
        run = json.loads((self.data / "autopilot.json").read_text())
        run["liveChecks"]["m-second"] = {
            "verdict": "pass", "at": START + 3200,
            "evidence": str((self.data / "missions/m-second/live-check").resolve())}
        run["missions"]["M1"]["liveCheck"] = "pass"
        self.save("autopilot.json", run)
        return run

    def test_D3_one_honest_chunk_does_not_hide_an_unchecked_sibling(self):
        """`ech.sh report` appended a looked-at block only `if dl is not None`,
        with no else, and the run-wide fallback fired only when the list was
        EMPTY. Driven: chunk A honest, chunk B a verdict nobody looked behind —
        0 hits of NOBODY CHECKED, and chunk B absent from the page entirely."""
        self.two_chunks()
        page = self.report()
        self.assertIn("NOBODY CHECKED THIS CHUNK", page,
                      "no chunk was named as unchecked")
        self.assertIn("m-second", page, "the unchecked sibling is not on the page")

    def test_D3_MUST_NOT_FIRE_the_honest_sibling_is_not_branded(self):
        """And the chunk that WAS checked keeps its own block unbranded, so the
        per-chunk banner cannot be read as a run-wide one."""
        self.two_chunks()
        page = self.report()
        head = page.split("m-second")[0]
        self.assertIn("m-core", head, "the honest chunk left the page")
        self.assertNotIn("NOBODY CHECKED", head,
                         "the honest chunk was branded unchecked")

    # -- D4 ---------------------------------------------------------------

    def test_D4_the_denominator_is_the_done_lines_real_clause_count(self):
        """A SHRINKING DENOMINATOR IS AN OVERCLAIM. `verify` rebuilt
        `record["clauses"]` from the rows it found, so a record carrying one of
        three clauses reported `1 of 1` judged while `exercised.unverified`
        said `['d2','d3']` on the same disk. A false denominator reads as a
        complete pass."""
        done, record = self.forget(keep=["d1"])
        summary = record["exercised"]
        self.assertEqual(summary["clauses"], 3, summary)
        self.assertEqual(summary["unverified"], ["d2", "d3"], summary)
        self.assertEqual([row["id"] for row in record["clauses"]],
                         ["d1", "d2", "d3"],
                         "every done-line clause must survive into the record")
        self.assertEqual(
            [row.get("verdict") for row in record["clauses"]],
            ["pass", None, None],
            "and the ones nobody reached must carry NO verdict")

    def test_D4_the_standup_headline_counts_every_clause(self):
        self.forget(keep=["d1"])
        page = self.standup()
        self.assertIn("1 of 3 done-line clauses judged", page,
                      "the headline does not count every clause")
        self.assertNotIn("1 of 1 done-line clauses judged", page,
                         "the denominator shrank to match the numerator")

    def test_D4_ech_report_names_the_clauses_nobody_reached(self):
        self.forget(keep=["d1"])
        page = self.report()
        self.assertIn("NO VERDICT RECORDED", page, "no clause was named unverified")
        self.assertIn("A left click reveals a cell.", page, "d2 is not on the page")
        self.assertIn("A flagged cell cannot be revealed.", page,
                      "d3 is not on the page")

    def test_D4_MUST_NOT_FIRE_a_complete_record_still_counts_all_of_them(self):
        """THE CONTROL: a record with every clause judged reads `3 of 3`, which
        is what it already said — the denominator only moved when rows were
        missing, and it must not move now."""
        self.honest()
        page = self.standup()
        self.assertIn("3 of 3 done-line clauses judged", page,
                      "a complete record stopped reading as complete")
        self.assertNotIn("NO VERDICT RECORDED", self.report(),
                         "a complete record grew an unverified clause")

    # -- D5, the standup half ---------------------------------------------

    def test_D5_the_page_does_not_count_a_picture_that_is_GONE(self):
        """THE SMALL LIE BESIDE THE STALE GREEN. An honest evidenced pass with
        its pictures then deleted published `"screenshotsRecorded": 3` into
        `standup.json` with three `unavailable` notes in the same document, and
        captioned every one of them `phone measured 390x844` off the record's
        own word. The ORCHESTRATOR's own card has re-measured off disk since
        S476; the CHUNK card — the one a merge rests on — did not."""
        self.honest()
        gone = sorted(self.data.glob("missions/m-core/live-check/d*-phone.png"))
        self.assertEqual(len(gone), 3)
        for shot in gone:
            shot.unlink()
        self.standup()
        doc = json.loads((self.published() / "standup.json").read_text())
        looked = doc["rightNow"]["lookedAt"]["value"]["missions"][0]
        self.assertEqual(looked["screenshotsRecorded"], 0,
                         "the page counted pictures that are not on disk")
        self.assertEqual(looked["screenshotsCited"], 3,
                         "what the record cites must still be readable")
        self.assertEqual(looked["screenshotsUnavailable"], 3)
        for clause in looked["clauses"]:
            for shot in clause["screenshots"]:
                self.assertIn("unavailable", shot, shot)
                self.assertEqual(shot["measured"], "dimensions not recorded")

    def test_D5_MUST_NOT_FIRE_pictures_on_disk_are_counted_and_measured(self):
        """THE CONTROL: with the files where the record says they are, every
        figure is exactly what it was."""
        self.honest()
        self.standup()
        doc = json.loads((self.published() / "standup.json").read_text())
        looked = doc["rightNow"]["lookedAt"]["value"]["missions"][0]
        # ⚠ READ WITH `.get`, SO THIS CONTROL IS GREEN ON BOTH SIDES OF THE FIX.
        # A control that KeyErrors on the unfixed tree is not a control — it
        # cannot tell a false alarm from a missing field.
        self.assertEqual(looked["screenshotsRecorded"], 3)
        self.assertEqual(looked.get("screenshotsUnavailable", 0), 0)
        for clause in looked["clauses"]:
            for shot in clause["screenshots"]:
                self.assertNotIn("unavailable", shot, shot)
                self.assertEqual(shot["measured"], "390x844")

class SurfacesAgree(Harness):
    """ROW 61's SAME-FACTS/SAME-FORMAT RULE, where two surfaces disagreed."""

    def test_a_shot_with_no_dimensions_is_not_reported_as_no_shot(self):
        """THE CARD SAID "NO SHOT RECORDED AT THIS VIEWPORT" TWO LINES ABOVE ITS
        OWN "5 screenshot(s) recorded". `looked_lines` only counted a shot once
        its width and height were both ints, and its else-branch used the
        absent-SHOT wording rather than an absent-DIMENSION one - while
        `standup.py:clause_shot_lines` on the IDENTICAL record said the truthful
        "dimensions not recorded". S473, the next session, is chartered to keep
        the measurement and remove its power to refuse, which produces exactly
        this record.
        """
        self.board()
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        for clause in record["clauses"]:
            for shot in clause["screenshots"]:
                shot.pop("measured", None)
        path.write_text(json.dumps(record, indent=2))
        looked = self.looked(self.cli("stalled"))
        self.assertIn("screenshot(s) recorded", looked)
        self.assertIn("dimensions not recorded", looked)
        self.assertNotIn("NO SHOT RECORDED AT THIS VIEWPORT", looked)
        # the other surface, on the same record, in the same words
        self.assertIn("dimensions not recorded", self.standup())

    def test_a_viewport_with_no_shot_at_all_still_says_no_shot(self):
        """And the branch it was confused with still fires - three states are
        three states, not two."""
        self.board()
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        for clause in record["clauses"]:
            clause["screenshots"] = [shot for shot in clause["screenshots"]
                                     if shot["viewport"] != "desk"]
        path.write_text(json.dumps(record, indent=2))
        looked = self.looked(self.cli("stalled"))
        self.assertIn("desk 1280x800 (NO SHOT RECORDED AT THIS VIEWPORT)", looked)
        self.assertNotIn("desk 1280x800 (shot recorded", looked)

    NO_SURFACE_REASON = ("exercised GET /api/notes and read the 200 JSON body; "
                         "this clause has no screen")

    def excused(self, cid="d2"):
        """`cid` declares no visual surface, with its reason, and keeps no shot.

        Exactly the record `done-line.py verify` writes for it: the clause
        carries `visualSurface: false` and `noPictureReason`, and the run-wide
        `exercised` summary carries the same receipt under `noVisualSurface`.
        """
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        clause = next(c for c in record["clauses"] if c["id"] == cid)
        clause["screenshots"] = []
        clause["visualSurface"] = False
        clause["noPictureReason"] = self.NO_SURFACE_REASON
        record["exercised"]["screenshots"] = sum(
            len(c["screenshots"]) for c in record["clauses"])
        record["exercised"]["noVisualSurface"] = {cid: self.NO_SURFACE_REASON}
        path.write_text(json.dumps(record, indent=2))
        return record

    # ⚠ S481 — `test_a_clause_that_declared_no_visual_surface_says_so_on_BOTH_surfaces` IS DELETED WITH THE DECLARATION IT RENDERED.
    # It asserted that a per-clause way OUT of a refusal arrived on
    # both surfaces. The refusal is gone, so the declaration has no
    # purpose and no producer, and a clause with nothing to look at
    # simply says it recorded no screenshot.

    # ⚠ S481 — `test_a_clause_with_NO_declaration_and_no_shot_still_says_no_screenshot` IS DELETED WITH THE DECLARATION IT RENDERED.
    # It asserted that a per-clause way OUT of a refusal arrived on
    # both surfaces. The refusal is gone, so the declaration has no
    # purpose and no producer, and a clause with nothing to look at
    # simply says it recorded no screenshot.

    NOT_MINE = ("chunk M2 (the game engine) owns this clause; this initialization "
                "chunk delivers the board only and nothing here could prove it")

    def disowned(self, cid="d2"):
        """`cid` is declared NOT THIS MISSION'S SLICE, with its reason.

        Exactly the record `done-line.py verify` writes for it after S477: the
        clause carries `owned: false` and `notOwnedReason`, keeps the `blocked`
        verdict that is the only truthful one, and the run-wide `exercised`
        summary carries the same receipt under `disowned`.
        """
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        clause = next(c for c in record["clauses"] if c["id"] == cid)
        clause["screenshots"] = []
        clause["verdict"] = "blocked"
        clause["reason"] = "not delivered by this chunk"
        clause["owned"] = False
        clause["notOwnedReason"] = self.NOT_MINE
        record["exercised"]["verdicts"][cid] = "blocked"
        record["exercised"]["disowned"] = {cid: self.NOT_MINE}
        record["exercised"]["owned"] = [c["id"] for c in record["clauses"]
                                       if c["id"] != cid]
        path.write_text(json.dumps(record, indent=2))
        return record

    def owns_none(self):
        """The record `live-check done --verdict owns-none` writes (S478).

        EVERY clause disowned with its own receipt, a `blocked` verdict on each,
        and the run-level verdict `owns-none` — the shape an INITIALIZATION
        Mission produces, because it delivers a TEST SYSTEM and owns NONE of the
        product's done-line.
        """
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        receipts = {}
        for clause in record["clauses"]:
            clause["screenshots"] = []
            clause["actions"] = []
            clause["verdict"] = "blocked"
            clause["reason"] = "not delivered by this chunk"
            clause["owned"] = False
            clause["notOwnedReason"] = f"{self.NOT_MINE} (clause {clause['id']})"
            receipts[clause["id"]] = clause["notOwnedReason"]
            record["exercised"]["verdicts"][clause["id"]] = "blocked"
        record["verdict"] = "owns-none"
        record["exercised"]["disowned"] = receipts
        record["exercised"]["owned"] = []
        record["exercised"]["ownedJudged"] = []
        record["exercised"]["ownsNone"] = {"missionType": "initialization",
                                           "disowned": receipts}
        path.write_text(json.dumps(record, indent=2))
        return record

    # ⚠ S481 — `test_a_mission_that_OWNS_NONE_says_so_on_the_published_page` IS DELETED WITH THE DECLARATION IT RENDERED.
    # It asserted that a per-clause way OUT of a refusal arrived on
    # both surfaces. The refusal is gone, so the declaration has no
    # purpose and no producer, and a clause with nothing to look at
    # simply says it recorded no screenshot.

    def test_a_record_with_an_ordinary_verdict_renders_exactly_as_before(self):
        """MUST NOT FIRE. Every run recorded before S478 carries `pass` or

        `bugs`, and nothing about such a page may move: the OWNS NONE line is
        not printed over a record that merely disowned a clause or two.
        """
        self.board()
        self.disowned("d2")
        page = self.standup()
        self.assertNotIn("OWNS NONE", page)
        self.assertNotIn("NO PRODUCT CLAUSE WAS PROVEN", page)
        self.assertIn("verdict pass", page)

    # ⚠ S481 — `test_a_clause_this_mission_DISOWNED_says_so_on_the_published_page` IS DELETED WITH THE DECLARATION IT RENDERED.
    # It asserted that a per-clause way OUT of a refusal arrived on
    # both surfaces. The refusal is gone, so the declaration has no
    # purpose and no producer, and a clause with nothing to look at
    # simply says it recorded no screenshot.

    def test_a_clause_with_NO_ownership_declaration_renders_exactly_as_before(self):
        """MUST NOT FIRE. Every run recorded before S477 declares nothing, so

        silence means OWNED and nothing about such a page may move — the new
        line is not printed over every clause that merely went blocked.
        """
        self.board()
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        clause = next(c for c in record["clauses"] if c["id"] == "d2")
        clause["verdict"] = "blocked"
        clause["reason"] = "the store would not open"
        record["exercised"]["verdicts"]["d2"] = "blocked"
        path.write_text(json.dumps(record, indent=2))
        page = self.standup()
        self.assertNotIn("NOT OWNED BY THIS MISSION", page)
        self.assertNotIn("DISOWNED", page)
        self.assertIn('data-clause="d2" data-verdict="blocked"', page)

    def test_a_shot_keyed_to_no_declared_viewport_is_still_SHOWN_on_the_card(self):
        """⚠ S473'S OWN CONSEQUENCE: "NO SHOT" AT EVERY VIEWPORT, AND ONE SHOT
        RECORDED, TWO LINES APART.

        S473 removed the refusals that made a missing or undeclared viewport
        name illegal, so a shot keyed to neither declared name now reaches this
        card for the first time. `looked_lines` built its viewport line only
        from the DECLARED names, so the shot was invisible there while the tally
        below still counted it — the exact self-contradiction the three-state
        branch above was rewritten to stop telling. The page already said
        "viewport not recorded"; the card now says it in the same words.
        """
        self.board()
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        keep = record["clauses"][0]["screenshots"][0]
        keep.pop("viewport", None)
        record["clauses"][0]["screenshots"] = [keep]
        record["clauses"][1]["screenshots"] = []
        record["exercised"]["screenshots"] = 1
        path.write_text(json.dumps(record, indent=2))

        card = self.looked(self.cli("stalled"))
        self.assertIn("1 screenshot(s) recorded", card)
        self.assertIn("viewport not recorded shot 390x844", card)
        # the page, on the identical record, in the identical words
        self.assertIn("viewport not recorded", self.standup())

    def test_a_shot_naming_an_UNDECLARED_viewport_is_shown_under_that_name(self):
        """The other half of the same consequence — a name nobody declared is a
        fact about the look, not an offence, and it is not swallowed either."""
        self.board()
        path = self.data / "missions/m-core/live-check/done-line.json"
        record = json.loads(path.read_text())
        keep = record["clauses"][0]["screenshots"][0]
        keep["viewport"] = "watch"
        record["clauses"][0]["screenshots"] = [keep]
        record["clauses"][1]["screenshots"] = []
        record["exercised"]["screenshots"] = 1
        path.write_text(json.dumps(record, indent=2))

        card = self.looked(self.cli("stalled"))
        self.assertIn("1 screenshot(s) recorded", card)
        self.assertIn("watch shot 390x844", card)
        self.assertIn("watch", self.standup())


class Capstone(Harness):
    """THE DECLARED PROOF SURFACE — the S449 capstone rig, a recorded 20-hour
    run with its own ground truth, driven with a completed done-line record
    present. A session about what a long run reports that proved itself only on
    a five-minute fixture would have proved nothing (row 63's standing rule).
    """

    def rig_copy(self):
        if not (RIG / "repo/.git/lcars/autopilot.json").is_file():
            self.skipTest(f"the S449 capstone rig is not on disk at {RIG}")
        copy = self.base / "s449"
        # symlinks=True: the rig carries `standups/latest` as a SYMLINK, and
        # resolving it into a real directory makes the publisher's own
        # `os.replace(pointer, latest)` fail with "Is a directory" — i.e. the
        # copy, not the product, would be what failed. Measured.
        shutil.copytree(RIG / "repo", copy, symlinks=True)
        root = copy / ".git/lcars"
        run = json.loads((root / "autopilot.json").read_text())
        order = run.setdefault("workOrder", {})
        order["merge_policy"] = "wait"
        fields = order.setdefault("fields", {})
        fields["done_when"] = DONE_WHEN
        fields["report"] = {"pictures": True, "viewports": VIEWPORTS}
        lc = root / "missions/m-core/live-check"
        lc.mkdir(parents=True, exist_ok=True)
        record = done_line_record(lc, "m-core")
        (lc / "done-line.json").write_text(json.dumps(record, indent=2) + "\n")
        run.setdefault("liveChecks", {})["m-core"] = {
            "verdict": "bugs", "evidence": str(lc.resolve()),
            "at": RIG_START + 3 * HOUR, "doneLine": record["exercised"]}
        (root / "autopilot.json").write_text(json.dumps(run, indent=2) + "\n")
        state = root / "missions/m-core/state.json"
        value = json.loads(state.read_text())
        value["stage"] = "verify"
        state.write_text(json.dumps(value, indent=2) + "\n")
        (root / "standups").mkdir(exist_ok=True)
        (root / "standups/picture-obligations.json").write_text(json.dumps(
            {"entries": [{"id": "pictures:m-core", "mission": "m-core", "unit": "M0",
                          "status": "unsatisfied",
                          "queuedAt": iso(RIG_START + 2 * HOUR),
                          "scope": f"run:{RIG_START}"}]}, indent=2) + "\n")
        config = root / "config.json"
        value = json.loads(config.read_text()) if config.is_file() else {}
        value["standup"] = "file"
        config.write_text(json.dumps(value, indent=2) + "\n")
        run["report"] = dict(run.get("report") or {}, destination="file")
        (root / "autopilot.json").write_text(json.dumps(run, indent=2) + "\n")
        return copy, root

    def test_s449_the_rigs_verify_gate_card_says_what_was_looked_at(self):
        copy, root = self.rig_copy()
        env = dict(self.env, LCARS_ECH_CWD=str(copy))
        result = subprocess.run(
            ["bash", str(ECH), "stalled"], cwd=str(copy),
            env=dict(env, LCARS_NOW=str(RIG_START + 4 * HOUR)),
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        looked = self.looked(result)
        self.assertIn("3/3 done-line clauses judged", looked)
        self.assertIn("phone 390x844 shot 390x844", looked)
        self.assertIn("d3 → logged-bug", looked)
        # S481 — THE PICTURE OBLIGATION'S BANNER IS GONE WITH ITS QUEUE, and
        # what sits in that slot is NOBODY CHECKED, which this fixture's chunk
        # is not: it drove four actions and recorded three shots. The fact is
        # asserted where it is reachable, in `NobodyChecked` below.


    def test_s449_the_published_standup_of_the_rig_embeds_the_pictures(self):
        copy, root = self.rig_copy()
        env = dict(self.env, LCARS_ECH_CWD=str(copy),
                   LCARS_NOW=str(RIG_START + 4 * HOUR))
        result = subprocess.run(["python3", str(STANDUP), "--run"], cwd=str(copy),
                                env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        published = sorted((root / "standups").glob("*/index.html"))
        self.assertTrue(published, "the rig's standup published no page")
        page = max(published, key=lambda path: path.parent.name).read_text()
        self.assertIn("What was looked at, against the running product", page)
        self.assertIn("data:image/png;base64,", page)
        self.assertIn("Done-line clause d1 — phone 390x844", page)
        self.assertIn("logged-bug — filed as m-bug-1", page)
        # S481 — THE PICTURE OBLIGATION'S BANNER IS GONE WITH ITS QUEUE, and
        # what sits in that slot is NOBODY CHECKED, which this fixture's chunk
        # is not: it drove four actions and recorded three shots. The fact is
        # asserted where it is reachable, in `NobodyChecked` below.



class ProofSurface(Harness):
    def test_zzz_the_declared_proof_surface_was_exercised(self):
        """⛔ AN ABSENT RIG IS A FAILURE, LOUDLY, NAMING WHAT WAS NOT EXERCISED.

        S467's suite reported `OK (skipped=7)` with both halves of its own proof
        surface, its headline, its latency bisection and its END state all
        skipped — a suite that greens without exercising the thing it exists to
        exercise is this row's central failure wearing a green tick. This is
        deliberately the LAST thing the suite says, so the refusal sits above
        the summary line rather than buried in a skip list.

        ⚠ IT CANNOT BE ABLATED THE WAY A PRODUCT GUARD CAN — it has no product
        line behind it, it IS the assertion. What stands in for an ablation is
        pointing `LCARS_S449_RIG` at an empty directory, which turns this suite
        from green into a named refusal.
        """
        if (RIG / "repo/.git/lcars/autopilot.json").is_file():
            return
        self.fail(
            "⛔ REFUSED: THE DECLARED PROOF SURFACE WAS NOT EXERCISED.\n"
            f"The S449 capstone rig is not on disk at {RIG}, so both of\n"
            "  test_s449_the_rigs_verify_gate_card_says_what_was_looked_at\n"
            "  test_s449_the_published_standup_of_the_rig_embeds_the_pictures\n"
            "SKIPPED. This suite's green then says nothing about the only\n"
            "recorded long-horizon run this project owns, which is the surface\n"
            "S471 was told to prove itself on. Supply the rig (it lives in\n"
            "lcars-dev, by the captain's 2026-09-25 ruling that rigs stay out of\n"
            "this repo) or point LCARS_S449_RIG at it, and run again.")

    def test_zzz_no_strays(self):
        """The process ledger, asserted rather than asserted-about: this suite
        spawns no long-lived children, and nothing it ran reached a worker, a
        forge or a real clock. Every subprocess above is a bounded, synchronous
        `subprocess.run` with a timeout — there is no watcher anywhere in this
        file, and therefore none that could poll for its own argv."""
        self.board()
        self.cli("stalled")
        self.assertFalse(self.external.exists())
        self.assertFalse((self.base / "agents").exists(),
                         "no clock job may be installed by this suite")


if __name__ == "__main__":
    unittest.main(verbosity=2)
