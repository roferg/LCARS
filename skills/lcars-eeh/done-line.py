#!/usr/bin/env python3
"""S464 — DONE MEANS SOMEBODY LOOKED.

THE FAULT, in the captain's own words: *"I asked it a simple question — have you
been validating and taking pictures and including that in the reports? And the
answer was no. Nothing, not the sub-ECHs or the main ECH, was actually opening
up the product and trying it to file bugs."*

THE GOLD BAR WAS NOT IGNORED — IT WAS UNENFORCED. His work order already said
`report.pictures: true`. His done-line already named observable behaviour.
Nothing in the factory read either one:

  * `report.pictures` was read in exactly ONE place before this session —
    `standup-clock.py:prepare`, which checks it is a boolean and that it does
    not contradict a text-only gist. Nothing ever asked whether a picture was
    taken.
  * `done_when` was a single opaque text blob. `brief.sh` refuses a VAGUE one
    and `lcars-run` quotes it into stage prompts. Nothing ever enumerated it,
    so no surface could carry a verdict against any part of it.

AND THE ROW'S DEFINING RULE GOVERNS EVERY LINE OF THIS FILE. It comes from the
research, not from taste: among incomplete agent runs, 52.8% explicitly claimed
completion and a further 27.5% left the gap undisclosed. YOU CANNOT ASK AN
AGENT WHETHER IT CHECKED. So nothing here accepts a sentence. Evidence is a
file on disk with a checkable shape, keyed to the clause it claims to prove:

  * a screenshot is an IMAGE whose pixel dimensions this module reads out of
    its own header and compares against a viewport the WORK ORDER declared;
  * an action sequence is DATA — ordered, contiguous steps, each naming the
    clause it exercised;
  * a verdict with no artefact is REFUSED, by clause id, in the refusal text.

FIX ROUND 1 ADDED THE TWO THINGS A FRESH TESTER MEASURED MISSING, and both are
the same mistake in different clothes — EVIDENCE WAS BEING TRUSTED RATHER THAN
MEASURED:

  * THE GATE WAS A MONITOR. A recorded pass whose four screenshots were then
    deleted still reached ACTION: merge, because `liveChecks.<m>.verdict` is a
    record of a PAST check and nothing re-ran the check. The per-clause artefact
    check is now a function of its own (`clause_evidence`), and `reverify` runs
    it again — from `policy`, before any merge-shaped action, and from
    `reconcile`, over every row already marked `satisfied`. THE COMPONENT THAT
    RECORDED THE PASS IS NOT THE COMPONENT THAT CERTIFIES IT LATER.
  * A SCREENSHOT WAS NOT KEYED TO ITS CLAUSE. Every cited file's dimensions were
    measured and nothing asked whether two clauses cited the SAME file, so one
    correctly-sized pair backed an unlimited number of clauses and the record
    still said `screenshots: 4`. `cite` keys every shot by its RESOLVED REAL
    PATH — a symlink to a real image stays accepted, two clauses laundering one
    image through a link do not — and the `exercised` readout now NAMES each
    file, so the reuse is visible to a reader and not only to the gate.

AND THE INVERSE, which row 62 paid for five times: AN ABSENCE OF EVIDENCE IS A
RED, NOT A PASS. A clause with no verdict is a red. A record whose done-line
digest no longer matches the work order's is a red (the evidence was for a
different question). An obligation whose age cannot be computed is OVERDUE, not
fine. A validation pass that exercised nothing cannot report a pass at all —
silence is not a pass, so `verify` returns what was exercised and refuses to
return a pass when that is empty.

THE CHANNEL IS DECIDED BY WHETHER THE WORK HAS LANDED, NEVER BY THE AGENT'S
PREFERENCE (the captain's routing rule, 2026-12-24):

    still at `verify`         -> a LOGGED BUG against that mission, so it folds
                                 into the parent and is retested before
                                 anything lands
    already merged to `main`  -> a FRESH BUG MISSION; there is nothing to fold
                                 into and nothing to retest in place

`landed_state` answers that from git — `merge-base --is-ancestor` — and records
the command, its exit status and the shas with the decision. `verify` then
refuses a routing whose channel disagrees with the computed one. An agent may
state a preference; it cannot act on one.

⚠ AND THE BAR IS NOT ZERO BUGS. The captain: *"I'm fine with there being bugs;
the goal is not zero bugs."* A session that makes finding a bug expensive has
failed. So a `bugs` verdict is a FIRST-CLASS, CHEAP OUTCOME here: it needs the
same evidence a pass needs, no more, and it does NOT require the bug to have
been successfully filed — because `file-bug` is broken until S469 lands (it
prints "no bug mission was filed" for bugs it DID file). An unverified filing
is recorded AS unverified and named in the output. It is never silently
treated as done, and it never blocks the finding from being recorded.

===========================================================================
S473 — THE EXIT REQUIREMENT IS UNFORGETTABLE, AND THE METHOD IS THE ECH'S
===========================================================================

S464 BUILT THE MACHINERY FOR A LIAR, AND THE LIAR IS NOT THE THREAT MODEL.
The captain's ruling, 2026-12-26, in his own words:

    *"All I want is: hey, you didn't forget to measure that. That is an exit
    requirement… I'm scared about adding any level of rigidity where it's like
    you need to measure this by pixels. If I'm a boss of people at work, I
    don't tell them I need it exactly like this… just prove to me that this
    works. If you can bring enough evidence to convince me that this works, I
    believe you — IF I CAN LOOK AT IT."*

He built a rule-enforcer called Number One and it was a disaster; he backs the
ECH because it JUDGES. His fault is OMISSION, not FABRICATION. So this file
keeps the OBLIGATION and gives up the ADJUDICATION. Of the 65 distinct refusals
S464 emitted, TWELVE were prescriptive and are gone — all one family: the
run-wide viewport declaration and its validation, the pixel-dimension gate,
the screenshot-shape checks, and the picture-file disjointness policing. A
THIRTEENTH was SOFTENED, not deleted: a finding is still routed with EVIDENCE
and never with an assertion; the word *picture* was the prescription and went.

THE OTHER 53 ARE OBLIGATIONS AND THEY STAND, UNWEAKENED. A pass with no action
recorded is silence and silence is not a pass. A verdict with no artefact is
refused. An absence of evidence is a red. A failing clause records where the
finding was routed, and the channel is decided by whether the work landed.
Those are "prove it worked", not "prove it this way".

AND THE MEASUREMENT IS KEPT. *"Removing the grading must never become removing
the showing."* The dimensions are still read, still written to the record and
still printed beside the viewport that was declared — they simply cannot
refuse. He may delegate the merge; he cannot delegate being able to go back
and look, so the record is an AUDIT SURFACE and not a gate he stands at.

THE MIXED RUN, WHICH HE RAISED HIMSELF: *"what about cases that are API-based,
where the UI didn't change at all?"* `report.pictures` was run-wide with no
per-clause opt-out, so a work order with UI screens AND an API enhancement
demanded a screenshot of the API clause too. The obligation is now PER CLAUSE,
and the way out is a DECLARATION WITH A RECEIPT: `visualSurface: false` plus
`noPictureReason`, recorded on the clause, carried on the `exercised` summary
and rendered on every surface that reads this record. The ECH declares it; the
gate records the declaration and makes it visible. TRUST WITH A RECEIPT, NOT A
REFEREE — a validator that decided for itself whether a clause "really" has a
UI would be Number One again. The one thing refused is a declaration with no
receipt, because that is the silent skip with a flag on it.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import struct
import subprocess
import sys


_HERE = Path(__file__).resolve().parent
CLOCK = runpy.run_path(str(_HERE / "standup-clock.py"))
# S458's outbox, reused rather than re-invented. `stamp`, `entry_age`,
# `read_object`, `write_object`, `queue_lock` and `overdue_rows` all come from
# there, so the picture obligation ages on the SAME clock, locks with the SAME
# flock and goes overdue by the SAME rule as the report obligation. Two modules
# disagreeing about what a bad clock means is exactly how S458's fix round 1
# bit; one implementation is the cure.
PUBLISH = runpy.run_path(str(_HERE.parent / "lcars-standup" / "publish.py"))
stamp = PUBLISH["stamp"]
entry_age = PUBLISH["entry_age"]
read_object = PUBLISH["read_object"]
write_object = PUBLISH["write_object"]
queue_lock = PUBLISH["queue_lock"]
overdue_rows = PUBLISH["overdue_rows"]
QueueBusy = PUBLISH["QueueBusy"]

# ---------------------------------------------------------------------------
# THE PICTURE OBLIGATION'S LIFECYCLE — S458's, with its own three words.
#
#   unsatisfied  owed. Nobody has looked at this chunk yet.
#   satisfied    a complete per-clause record exists, with its artefacts.
#   failed       a look was attempted and the record was REFUSED. STILL AN
#                OBLIGATION — counted outstanding, still ages, still alarms.
#                `failed` is not a tombstone; a run that could drop a picture
#                obligation by failing it once is a run back where it started.
# ---------------------------------------------------------------------------
UNSATISFIED, SATISFIED, FAILED = "unsatisfied", "satisfied", "failed"
LIFECYCLE = (UNSATISFIED, SATISFIED, FAILED)
OUTSTANDING = (UNSATISFIED, FAILED)
QUEUE_NAME = "picture-obligations"
QUEUE = f"standups/{QUEUE_NAME}.json"

RECORD = "done-line.json"
VERDICTS = ("pass", "fail", "blocked")
# The two channels, named once. `logged` folds into the parent and is retested
# before anything lands; `mission` is a fresh bug Mission for work that already
# merged and has nothing to fold into.
LOGGED, MISSION = "logged-bug", "bug-mission"
CHANNELS = (LOGGED, MISSION)
# S469 is not landed. `file-bug` prints "no bug mission was filed" for bugs it
# DID file (that is how missions 002 and 004 were double-filed on 2026-12-23),
# and a parent carrying ANY unrelated open gate refuses the Verify attach. So a
# filing this module cannot see on disk is recorded as exactly that and said
# out loud, never inferred either way.
FILINGS = ("filed", "refused", "unverified")

# A declared viewport is a NAME and two integers. The name is what a clause's
# screenshot keys itself to, so it is required: "1280x800" read back off a file
# cannot tell you which of two same-width viewports was meant.
DEFAULT_VIEWPORTS = ({"name": "desktop", "width": 1280, "height": 800},)
# Device pixel ratio. A retina screenshot of a 390pt viewport is 780px wide and
# is the SAME viewport; a 1280px shot of a 390pt viewport is a different page.
# Bounded at 3 because every shipping DPR is 1, 2 or 3 and an unbounded factor
# would accept any width that happens to divide.
SCALES = (1, 2, 3)


class Refused(ValueError):
    """A record that does not carry its own proof. Always names what is missing."""


class NoDoneLine(Refused):
    """The WORK ORDER states no done-line, so there is no question to answer.

    FIX ROUND 1, AND THE DISTINCTION IS THE WHOLE POINT. An absent ANSWER is a
    red — that is the row's rule and this module enforces it everywhere. An
    absent QUESTION is a different fact: `brief.sh` requires `done_when`, but
    `lcars-ech init --work-order` accepts a bare permission record
    (`{"merge_policy": ..., "ceiling_policy": ...}` — `work-order.py` requires
    nothing else), and every repo briefed before S464 has one of those. Refusing
    those runs would stop `live-check done` recording ANY verdict on them, which
    is how fix round 1 was earned: five identifiers in `lcars-ech.test.sh` went
    red on exactly that fixture.

    So this is raised separately, the CLI gives it its own exit status, and
    `ech.sh` prints it as a LOUD, NAMED, UNENFORCED condition instead of a
    refusal — with the cure. Saying "no done-line is enforced on this run"
    out loud is the honest answer; silently passing, or blocking the verb, are
    the two dishonest ones.
    """


# ===========================================================================
# 1. THE DONE-LINE BECOMES ENUMERABLE
# ===========================================================================
# A single blob cannot carry a verdict, so it cannot be half-done, and
# "verified" against it means whatever the reporter wants it to mean. Each
# clause gets an id (`d1`, `d2`, ...) AND a digest of its own text.
#
# THE DIGEST IS THE LOAD-BEARING HALF. Ids alone let a record survive the
# done-line being edited underneath it — evidence gathered against "create a
# note offline" would still read as a green `d1` after the clause became
# "create, reload and delete a note offline". The digest makes that a RED with
# a name, which is the only honest answer: the evidence is for a question
# nobody is asking any more.

_BULLET = re.compile(r"^\s*(?:[-*•–]|\(?\d{1,2}[.)])\s+(?P<body>\S.*)$")
# A sentence end: . ! ? followed by whitespace or end of string. Deliberately
# NOT a comma and NOT the word "and" — splitting those mangles real clauses
# ("create, reload and delete a note") into fragments no screenshot can prove,
# and an id that names a fragment is worse than no id at all.
_SENTENCE = re.compile(r"(?<=[.!?])(?=\s|$)")


def normalise(text):
    return re.sub(r"\s+", " ", str(text)).strip()


def digest(text):
    return hashlib.sha256(normalise(text).encode("utf-8")).hexdigest()[:12]


def split_clauses(text):
    """The done-line's clauses, in the captain's own order.

    THREE SOURCES, IN PRIORITY ORDER, and the first that produces two or more
    clauses wins. An enumeration the captain wrote by hand is always a better
    answer than one this function guesses, so it is looked for first.
    """
    raw = str(text or "")
    bullets = [m.group("body").strip() for line in raw.splitlines()
               if (m := _BULLET.match(line))]
    if len(bullets) >= 2:
        return [normalise(b) for b in bullets if normalise(b)]
    flat = normalise(raw)
    if not flat:
        return []
    parts = []
    for chunk in flat.split(";"):
        parts.extend(piece for piece in _SENTENCE.split(chunk))
    clauses = [normalise(p).rstrip() for p in parts]
    clauses = [c for c in clauses if c and c not in ".!?"]
    return clauses or [flat]


def done_line(run):
    """`{text, source, digest, clauses:[{id,text,digest}]}` from the work order.

    Reads `workOrder.fields.done_when`, which is the captain's own field and is
    admitted into the run record byte-for-byte. An explicit
    `done_when.clauses` list is honoured as written — that is the enumerable
    done-line stated rather than derived, and a captain who numbered his own
    acceptance criteria should get his numbers back.
    """
    fields = ((run.get("workOrder") or {}).get("fields") or {})
    spec = fields.get("done_when")
    if isinstance(spec, str):
        spec = {"text": spec, "source": ""}
    if not isinstance(spec, dict):
        raise NoDoneLine(
            "the work order carries no `done_when` object, so there is no done-line "
            "to enumerate and NO DONE-LINE IS ENFORCED ON THIS RUN. Nothing here can "
            "tell you whether the product does what the captain asked, because the "
            "work order never says. Cure: re-brief with `lcars brief`, which refuses "
            "to assemble a work order without a done-line.")
    text = str(spec.get("text") or "")
    if not normalise(text):
        raise NoDoneLine(
            "`done_when.text` is empty, so NO DONE-LINE IS ENFORCED ON THIS RUN. An "
            "empty done-line would make every verdict vacuously true, which is the "
            "fault this session exists to close. Cure: re-brief with `lcars brief`.")
    declared = spec.get("clauses")
    if declared is not None:
        if (not isinstance(declared, list) or not declared
                or any(not isinstance(c, (str, dict)) for c in declared)):
            raise Refused("`done_when.clauses` must be a non-empty list of clause "
                          "texts (or objects carrying `text`).")
        bodies = []
        for item in declared:
            body = normalise(item if isinstance(item, str) else item.get("text", ""))
            if not body:
                raise Refused("`done_when.clauses` carries an empty clause; an id "
                              "that names nothing cannot be proven.")
            bodies.append(body)
        ids = [str((item.get("id") if isinstance(item, dict) else "") or f"d{n}")
               for n, item in enumerate(declared, 1)]
    else:
        bodies = split_clauses(text)
        if not bodies:
            raise Refused("the done-line could not be enumerated into clauses.")
        ids = [f"d{n}" for n in range(1, len(bodies) + 1)]
    if len(set(ids)) != len(ids):
        raise Refused(f"the done-line clause ids are not unique: {ids}")
    return {"text": normalise(text), "source": str(spec.get("source") or ""),
            "digest": digest(text),
            "clauses": [{"id": i, "text": b, "digest": digest(b)}
                        for i, b in zip(ids, bodies)]}


# ===========================================================================
# 2. EVIDENCE CHECKABLE BY SHAPE
# ===========================================================================

def report_fields(run):
    """The work order's `report` block, falling back to the run's own record.

    ⚠ `report` IS ONE OF THE SEVENTEEN TOP-LEVEL KEYS S463 RESCUED from being
    deleted by `lcars_config_merge`, which treats its desired list as a
    canonical schema and drops every key absent from it. `report.pictures` only
    survives a `lcars update` because S463 landed; three earlier sessions each
    paid a fix round for one key falling off that same list. This function
    therefore prefers the WORK ORDER's copy — admitted verbatim and never
    merged — and treats the run record as the fallback, so a config merge can
    never be what decides whether pictures were owed.
    """
    fields = ((run.get("workOrder") or {}).get("fields") or {})
    report = fields.get("report")
    if not isinstance(report, dict):
        report = run.get("report")
    return report if isinstance(report, dict) else {}


def pictures_required(run):
    value = report_fields(run).get("pictures", False)
    if type(value) is not bool:
        raise Refused("report.pictures must be a boolean; "
                      f"this run records {value!r}.")
    return value


def viewports(run):
    """`(rows, source)` — the viewports the work order SUGGESTS. S473: NEVER A GATE.

    S464 made a declared viewport a PRECONDITION: five of this module's twelve
    prescriptive refusals lived in this one function, and `standup-clock.py`
    called it at `init` so a viewport it could not read stopped the whole run
    before a single chunk was driven.

    THE CAPTAIN'S RULING, 2026-12-26, IS WHY THAT IS GONE: *"I'm scared about
    adding any level of rigidity where it's like you need to measure this by
    pixels. If I'm a boss of people at work, I don't tell them I need it
    exactly like this… just prove to me that this works."* So a viewport is now
    a HINT — printed in the brief so the ECH knows what he likes to see, and
    printed in the record so he can see what was actually taken. A hint this
    function cannot read is DROPPED FROM THE MEASUREMENT AND NAMED IN THE
    SOURCE, which keeps the fact visible without letting it refuse anything.

    A DEFAULT IS STILL RECORDED AS A DEFAULT, never passed off as a
    declaration, because a reader has to be able to tell a measured viewport
    from an assumed one.
    """
    declared = report_fields(run).get("viewports")
    if declared is None:
        return [dict(v) for v in DEFAULT_VIEWPORTS], "default"
    if not isinstance(declared, list):
        declared = [declared]
    rows, unreadable, seen = [], [], set()
    for position, item in enumerate(declared, 1):
        if not isinstance(item, dict):
            unreadable.append(f"entry {position} ({item!r})")
            continue
        name = normalise(item.get("name") or "") or f"viewport {position}"
        width, height = item.get("width"), item.get("height")
        if (type(width) is not int or type(height) is not int
                or width <= 0 or height <= 0):
            unreadable.append(f"{name} ({width!r}x{height!r})")
            continue
        if name in seen:
            unreadable.append(f"{name} (declared twice)")
            continue
        seen.add(name)
        rows.append({"name": name, "width": int(width), "height": int(height)})
    if not rows:
        return [dict(v) for v in DEFAULT_VIEWPORTS], (
            "default" if not unreadable else
            "default — the work order's viewports could not be read: "
            + "; ".join(unreadable))
    if unreadable:
        return rows, "work order (could not be read: " + "; ".join(unreadable) + ")"
    return rows, "work order"


class Unreadable(Refused):
    """The file is not an image this module can measure. Never a pass."""


def image_size(path):
    """`(width, height, format)` read out of the file's OWN header.

    NO DEPENDENCY, ON PURPOSE. Pillow is not installed on the captain's machine
    and an evidence check that cannot run is an evidence check that does not
    exist. PNG/JPEG/GIF/WEBP headers are a few bytes each and cover every
    screenshot any tool in this factory produces.

    ⚠ S473 — IT NO LONGER REFUSES ANYTHING, AND THE DOCSTRING SAYS SO. At HEAD
    this read "THIS IS THE ONE CHECK A BLANK FILE CANNOT SURVIVE", which was
    true while `Unreadable` threw the file out. It does not any more:
    `check_screenshot` catches it and records `dimensions` instead, so the only
    floor under a blank file is the `st_size == 0` refusal above it. A one-byte
    garbage file with an observation written against it now reaches done — that
    is the deliberate soft edge of *"the form is yours"*, not an oversight, and
    a sentence here claiming otherwise would be the wrong premise behind the
    right conclusion this row has already corrected three times.
    """
    blob = Path(path).read_bytes()
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        if len(blob) < 24 or blob[12:16] != b"IHDR":
            raise Unreadable(f"{path} claims to be a PNG and has no IHDR header")
        width, height = struct.unpack(">II", blob[16:24])
        return int(width), int(height), "png"
    if blob.startswith(b"\xff\xd8"):
        index = 2
        while index + 9 < len(blob):
            if blob[index] != 0xFF:
                index += 1
                continue
            marker = blob[index + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                index += 2
                continue
            length = struct.unpack(">H", blob[index + 2:index + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                height, width = struct.unpack(">HH", blob[index + 5:index + 9])
                return int(width), int(height), "jpeg"
            index += 2 + length
        raise Unreadable(f"{path} is a JPEG with no frame header")
    if blob[:6] in (b"GIF87a", b"GIF89a"):
        width, height = struct.unpack("<HH", blob[6:10])
        return int(width), int(height), "gif"
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        if blob[12:16] == b"VP8X":
            width = int.from_bytes(blob[24:27], "little") + 1
            height = int.from_bytes(blob[27:30], "little") + 1
            return width, height, "webp"
        if blob[12:16] == b"VP8 ":
            width = struct.unpack("<H", blob[26:28])[0] & 0x3FFF
            height = struct.unpack("<H", blob[28:30])[0] & 0x3FFF
            return int(width), int(height), "webp"
        if blob[12:16] == b"VP8L":
            bits = int.from_bytes(blob[21:25], "little")
            return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1, "webp"
    raise Unreadable(f"{path} is not a PNG, JPEG, GIF or WEBP screenshot "
                     f"(first bytes {blob[:8]!r}); its dimensions are RECORDED "
                     "AS UNMEASURED, not refused — the form of the evidence is "
                     "the ECH's to choose, and this module keeps the "
                     "measurement without the power to throw the file out")


def match_viewport(width, height, viewport):
    """The integer device-pixel-ratio this shot was taken at, or None.

    Width is EXACT (times the scale) and height is a FLOOR. A full-page
    screenshot is taller than the viewport by design and clipping it would make
    the honest artefact the failing one; a screenshot NARROWER than the
    viewport was not taken at that viewport at all, whatever it is a picture
    of.
    """
    for scale in SCALES:
        if width == viewport["width"] * scale and height >= viewport["height"] * scale:
            return scale
    return None


def check_screenshot(shot, index, clause, views, base):
    """One piece of looked-at evidence. MEASURED AND SHOWN, NEVER GRADED (S473).

    WHAT STILL REFUSES, because each of these is an OBLIGATION and not a
    method: the row names a file, the file is there, the file is not empty,
    and SOMEBODY SAID WHAT THEY SAW. *"A screenshot is looked at, not just
    taken"* is kept deliberately — it forces the ECH to say what it saw rather
    than merely produce a file, which is his standard working rather than a
    format rule.

    WHAT STOPPED REFUSING, and why: the viewport name no longer has to match a
    declaration (a viewport nobody declared is a fact about the look, not an
    offence), the pixel dimensions are no longer asserted against it, and a
    file whose header this module cannot parse is RECORDED AS UNMEASURED
    rather than thrown out. The last one is the pixel gate's other branch — a
    screen recording or a captured response is still something he can look at,
    and deciding otherwise is this module choosing the form for him.

    THE MEASUREMENT IS KEPT AND MADE LOUDER, which is the half of his standard
    that survives — *"if I can look at it."* When the shot names a viewport the
    work order declared, the record carries the DECLARED size beside the
    MEASURED one and says whether they agree, so the disagreement the gate no
    longer judges is still in front of a reader.
    """
    where = f"clause {clause['id']} screenshot {index}"
    if not isinstance(shot, dict):
        shot = {}
    name = normalise(shot.get("viewport") or "")
    raw = shot.get("path") or ""
    if not isinstance(raw, str) or not raw.strip():
        raise Refused(f"{where}: needs a path. A VERDICT WITH NO ARTEFACT IS REFUSED.")
    path = Path(raw)
    if not path.is_absolute():
        path = base / path
    if not path.is_file():
        raise Refused(f"{where}: {path} is not a file. An absence of evidence is a "
                      "RED, not a pass.")
    if path.stat().st_size == 0:
        raise Refused(f"{where}: {path} is empty.")
    observation = shot.get("observation")
    if not isinstance(observation, str) or not observation.strip():
        raise Refused(f"{where}: needs an observation. A SCREENSHOT IS LOOKED AT, NOT "
                      "MERELY PRODUCED — a file nobody read proves a renderer ran, "
                      "not that the clause holds.")
    row = {"viewport": name or None, "path": str(path.resolve()),
           "observation": observation.strip()}
    want = next((v for v in views if v["name"] == name), None) if name else None
    try:
        width, height, kind = image_size(path)
    except Unreadable as error:
        # NOT A REFUSAL ANY MORE. `progress-beat.py:looked_lines` and
        # `standup.py:clause_shot_lines` already render a shot with no
        # `measured` block as "dimensions not recorded" — this is the record
        # they were written for.
        row["dimensions"] = str(error)
        return row
    row["measured"] = {
        "width": width, "height": height, "format": kind,
        "declared": f"{want['width']}x{want['height']}" if want else None,
        "matchesDeclared": (match_viewport(width, height, want) is not None
                            if want else None),
        "scale": match_viewport(width, height, want) if want else None}
    return row


def check_actions(rows, clause):
    """The action sequence, as DATA. Each step must NAME the clause it exercised.

    THE THIRD ABLATION THIS SESSION WAS TOLD TO RUN ends here: "an action
    sequence that never names the clause". A run of steps floating free of any
    clause is a transcript, and a transcript is the self-report this whole row
    refuses. The `clause` field is what keys the driving to the thing it
    claims to prove.
    """
    if not isinstance(rows, list) or not rows:
        raise Refused(f"clause {clause['id']}: no action sequence. A clause is proven "
                      "by DRIVING the product, and the sequence that was driven is "
                      "recorded as data or it did not happen.")
    checked = []
    for position, row in enumerate(rows, 1):
        where = f"clause {clause['id']} action {position}"
        if not isinstance(row, dict):
            raise Refused(f"{where}: must be an object with clause, step, action, "
                          "expect and observed.")
        if row.get("clause") != clause["id"]:
            raise Refused(f"{where}: names clause {row.get('clause')!r}, not "
                          f"{clause['id']!r}. EVERY STEP SAYS WHICH CLAUSE IT "
                          "EXERCISED, or the sequence proves nothing in particular.")
        if row.get("step") != position:
            raise Refused(f"{where}: step is {row.get('step')!r}; the sequence must be "
                          "numbered 1..n in the order it was driven, with no gaps — a "
                          "gap is a step that was skipped or a step that was deleted.")
        for key in ("action", "expect", "observed"):
            value = row.get(key)
            if not isinstance(value, str) or not value.strip():
                raise Refused(f"{where}: needs a non-empty {key!r}.")
        checked.append({"clause": clause["id"], "step": position,
                        "action": row["action"].strip(),
                        "expect": row["expect"].strip(),
                        "observed": row["observed"].strip()})
    return checked


# ===========================================================================
# ONE CHECKER, CALLED TWICE — FIX ROUND 1 (DEFECTS A AND B)
# ===========================================================================
# THE GATE WAS A MONITOR, NOT A GATE. `verify` ran the per-clause artefact
# check inline, which meant the ONLY component that ever asked whether a
# clause's evidence existed was the one that had just written it down. Measured:
# record a clean evidenced pass, delete all four screenshots, change nothing
# else — `policy --live-check pass` still answered ACTION: merge, the obligation
# stayed `satisfied`, and `next` printed no pictures-due line. `live-check done`
# DOES go red when re-run; nothing re-ran it. A teardown that cleans its own tmp
# directory between the gate and the merge silently voided every screenshot
# while the merge proceeded.
#
# SO THE CHECK IS FACTORED OUT AND RE-RUN BY A DIFFERENT COMPONENT. The thing
# that recorded the pass is not the thing that certifies it later: `policy`
# re-verifies before it can answer merge, and `reconcile` re-verifies every row
# it finds already marked `satisfied`. Both call `clause_evidence` — THE SAME
# FUNCTION `verify` calls — because two checkers is how the two drift apart, and
# a second checker that was fractionally more generous would be the hole.

# ---------------------------------------------------------------------------
# S473 — THE OBLIGATION IS PER CLAUSE, AND "NO PICTURE" IS A RECORDED DECISION
#
# THE CAPTAIN RAISED THE GAP HIMSELF, 2026-12-26: *"what about cases that are
# API-based, where the UI didn't change at all? My worry is this creates a
# situation where the thing always expects some level of UI."* MEASURED, AND HE
# WAS RIGHT: `report.pictures` is read run-wide from `report_fields(run)` and
# there was no per-clause opt-out anywhere in this file. An API-only run was
# fine (the default is false) — but a MIXED run, UI screens and an API
# enhancement under one work order with pictures on, demanded a screenshot of
# the API clause too, and nothing could say it has no visual surface. That is a
# stall, and the capstone would have hit it first.
#
# ⚠ AND THE HOLE IT OPENS IS THE ONE THAT MATTERS: a clause must not dodge the
# requirement by CLAIMING no visual surface when it has one. The temptation is a
# validator that decides for itself whether a clause "really" has a UI — and
# that is Number One, which he built as a rule-enforcer and which was a
# disaster. So: THE ECH DECLARES IT; THE GATE RECORDS THE DECLARATION AND MAKES
# IT VISIBLE. Trust with a receipt, not a referee. The one thing refused is a
# declaration with no receipt, because "this needs no picture" with no reason
# recorded is not a decision — it is the silent skip with a flag on it.
NO_SURFACE_REASON = "noPictureReason"


def visual_surface(row, clause):
    """`(has_surface, reason)` — the ECH's own declaration, with its receipt.

    Absent or `true` means ordinary: this clause has something to show and the
    obligation stands. `false` means the ECH states there is nothing to look
    at, and it must say what it exercised instead.
    """
    declared = row.get("visualSurface")
    if declared is None or declared is True:
        return True, ""
    if declared is not False:
        raise Refused(f"clause {clause['id']}: `visualSurface` must be true or false; "
                      f"got {declared!r}. It is the ECH's own declaration of whether "
                      "this clause has anything to look at, and a value nobody can "
                      "read is not a declaration.")
    reason = row.get(NO_SURFACE_REASON)
    if not isinstance(reason, str) or not reason.strip():
        raise Refused(
            f"clause {clause['id']} declares it has NO VISUAL SURFACE and says why "
            f"nowhere — {clause['text']!r}. \"THIS NEEDS NO PICTURE\" IS A DECISION, "
            "AND AN UNRECORDED DECISION IS A SILENT SKIP. Record "
            f"`{NO_SURFACE_REASON}` naming what you exercised instead — the call you "
            "made, the response you read, the log line you checked. The declaration "
            "is TRUSTED; it leaves a receipt, and the receipt reaches the report.")
    return False, reason.strip()


def clause_evidence(row, clause, views, base, pictures, decided):
    """ONE clause's artefacts, measured against DISK. `(actions, screenshots)`.

    Raises `Refused`, by clause id, for anything it can prove wrong. This is
    `verify`'s PASS TWO body, so the re-check and the gate cannot answer
    differently.
    """
    actions = check_actions(row.get("actions"), clause)
    shots = row.get("screenshots")
    if not isinstance(shots, list):
        raise Refused(f"clause {clause['id']}: screenshots must be a list.")
    looked = [check_screenshot(shot, index, clause, views, base)
              for index, shot in enumerate(shots, 1)]
    if not pictures:
        return actions, looked
    has_surface, _ = visual_surface(row, clause)
    if looked or not has_surface or decided not in ("pass", "fail"):
        return actions, looked
    if decided == "pass":
        raise Refused(
            f"clause {clause['id']} is recorded PASS with no evidence anybody looked "
            f"at it — {clause['text']!r}. `report.pictures: true` for this run: A "
            "VERDICT WITH NO ARTEFACT IS REFUSED. Record what you looked at — a "
            "screenshot, a capture, a recording, whatever shows it; the FORM IS "
            "YOURS. If this clause genuinely has nothing to look at, say so on the "
            f"clause: `visualSurface: false` with `{NO_SURFACE_REASON}` naming what "
            "you exercised instead.")
    # THE THIRTEENTH REFUSAL, SOFTENED AND NOT DELETED. The substance is his
    # standard — a bug is routed with EVIDENCE, never an assertion — and that
    # stays. The word *picture* was the prescription and it is gone.
    raise Refused(
        f"clause {clause['id']} is recorded FAIL with no evidence anybody looked at "
        f"it — {clause['text']!r}. The bar is not zero bugs — but A FINDING IS ROUTED "
        "WITH THE EVIDENCE THAT SHOWS IT, NEVER WITH AN ASSERTION. Record what you "
        f"saw, or declare `visualSurface: false` with `{NO_SURFACE_REASON}`.")


def files_cited(cited, clause_id, shots):
    """Key every shot by the file the filesystem will actually open. S473: RECORD.

    S464 REFUSED REUSE HERE (`cite`), and that refusal is gone. It existed
    solely to catch a FORGER — a seat pointing two clauses at one picture — and
    the forger is not the threat model: *"his fault is OMISSION, not
    FABRICATION… if it remembers, it does a good job."*

    BUT THE KEYING ITSELF SURVIVES, because the captain's complaint was *"have
    you been validating and taking pictures AND INCLUDING THAT IN THE
    REPORTS"*, and a report that says `4 screenshots` when one picture was shown
    four times is the overclaiming this row exists to stop. `os.path.realpath`
    collapses the link, the mount and the `..`, so the DISTINCT-FILE count beside
    the shot count tells a reader exactly how many things were looked at. The
    reuse is now SHOWN instead of POLICED.
    """
    for index, shot in enumerate(shots, 1):
        cited.setdefault(os.path.realpath(str(shot["path"])), (clause_id, index))
    return cited


def reverify(run, mission, evdir, *, record=None):
    """RE-CHECK AN ALREADY-RECORDED LOOK AGAINST WHAT IS ON DISK RIGHT NOW.

    `(record, summary)`. Raises `NoDoneLine` when the work order states no
    done-line — which is NOT a refusal, it is a different fact, and its caller
    says so out loud exactly as `verify`'s caller does. Raises `Refused`, by
    clause id, for evidence that no longer stands up.

    IT TRUSTS NOTHING THE RECORD SAYS ABOUT ITSELF except which files it cited.
    The verdicts, the digests and the paths are re-measured here; the recorded
    `exercised` summary is never read, because that summary is the claim under
    test.
    """
    line = done_line(run)
    base = Path(evdir)
    path = base / RECORD
    if record is None:
        if not path.is_file():
            raise Refused(
                f"there is no per-clause record at {path}. The look that was recorded "
                "for this chunk cannot be re-checked because its record is GONE, and "
                "an absence of evidence is a RED, not a pass.")
        record = read_object(path)
    decided_overall = record.get("verdict")
    if decided_overall not in ("pass", "bugs"):
        raise Refused(
            f"{path} carries no recorded verdict ({decided_overall!r}), so there is "
            "nothing to re-check: the record was prepared and never verified.")
    recorded = record.get("doneLine") or {}
    if recorded.get("digest") != line["digest"]:
        raise Refused(
            f"this record was written against a DIFFERENT done-line (recorded "
            f"{recorded.get('digest')!r}, the work order now digests to "
            f"{line['digest']!r}). The evidence answers a question nobody is asking "
            "any more.")
    rows = record.get("clauses")
    if not isinstance(rows, list):
        raise Refused(f"{path} clauses must be a list, one row per done-line clause.")
    by_id = {}
    for row in rows:
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            by_id[row["id"]] = row
    # S473 — A DECLARED VIEWPORT IS A HINT, NOT A PRECONDITION. `<path> records
    # no declared viewports` used to refuse here and in `verify`; a run that
    # declared none simply has none to show, and the look still counts.
    views = record.get("viewports")
    views = [v for v in views if isinstance(v, dict)] if isinstance(views, list) else []
    pictures = bool(record.get("pictures"))
    strict = decided_overall == "pass"
    cited, actions_seen, shots_seen, checked = {}, 0, 0, []
    no_surface = {}
    for clause in line["clauses"]:
        row = by_id.get(clause["id"])
        if row is None or (row.get("verdict") or "") == "":
            if strict:
                raise Refused(
                    f"clause {clause['id']} has NO VERDICT in a record that claims "
                    f"PASS — {clause['text']!r}. An absence of evidence is a RED.")
            continue
        if row.get("digest") != clause["digest"]:
            raise Refused(
                f"clause {clause['id']}: the record holds {row.get('digest')!r} and "
                f"the done-line now digests to {clause['digest']!r} — "
                f"{clause['text']!r}. The clause was edited after the evidence was "
                "gathered.")
        decided = row.get("verdict")
        if decided not in VERDICTS:
            raise Refused(f"clause {clause['id']}: {decided!r} is not a verdict; "
                          f"use one of {VERDICTS}.")
        if decided == "blocked":
            continue
        actions, shots = clause_evidence(row, clause, views, base, pictures, decided)
        files_cited(cited, clause["id"], shots)
        actions_seen += len(actions)
        shots_seen += len(shots)
        checked.append(clause["id"])
        has_surface, why = visual_surface(row, clause)
        if not has_surface:
            no_surface[clause["id"]] = why
    # S473 — the run-wide "no screenshot at all" red now has to allow the run
    # where EVERY clause honestly declared no visual surface, which is the
    # API-only mixed case the captain named. A pass that showed nothing AND
    # declared nothing is still a red.
    if strict and shots_seen == 0 and pictures and len(no_surface) < len(checked):
        raise Refused("report.pictures is true and the recorded pass carries no "
                      "evidence anybody looked at all.")
    if strict and actions_seen == 0:
        raise Refused("a PASS with no action recorded against any clause is SILENCE, "
                      "AND SILENCE IS NOT A PASS.")
    return record, {"mission": mission, "record": str(path), "verdict": decided_overall,
                    "clauses": checked, "actions": actions_seen,
                    "screenshots": shots_seen, "distinctFiles": len(cited),
                    "noVisualSurface": no_surface,
                    "files": sorted(cited), "recheckedAt": stamp()}


# ===========================================================================
# THE CAPTAIN'S ROUTING RULE — DECIDED BY THE LANDED STATE, NEVER BY PREFERENCE
# ===========================================================================

def channel_for(landed):
    return MISSION if landed else LOGGED


def landed_state(repo, branch, main, stage, git="git"):
    """Has this work landed on `main`? Answered by git, recorded with its evidence.

    `git merge-base --is-ancestor <branch> <main>` is the question in one call:
    exit 0 means every commit on the branch is already reachable from main, so
    the work HAS merged and there is nothing left to fold a bug into. Exit 1
    means it has not. Any other exit — an unknown ref, a broken repository — is
    NOT an answer and is refused by name, because guessing here picks the wrong
    channel for the captain's own rule.
    """
    if not branch:
        raise Refused("the mission records no branch, so whether its work has landed "
                      "cannot be told — and the channel a bug takes is decided by "
                      "that and nothing else. Nothing was routed.")
    argv = [git, "-C", str(repo), "merge-base", "--is-ancestor", branch, main]
    done = subprocess.run(argv, capture_output=True, text=True)
    if done.returncode not in (0, 1):
        raise Refused(
            f"`{' '.join(argv[3:])}` exited {done.returncode}: "
            f"{(done.stderr or done.stdout).strip() or 'no output'}. Whether the work "
            "has landed is UNKNOWN, and an unknown landed state is a red, not a "
            "default channel.")
    landed = done.returncode == 0
    head = subprocess.run([git, "-C", str(repo), "rev-parse", "--short", branch],
                          capture_output=True, text=True)
    return {"landed": landed, "channel": channel_for(landed),
            "evidence": {"command": " ".join(argv), "exit": done.returncode,
                         "branch": branch, "mainBranch": main,
                         "branchHead": (head.stdout or "").strip() or None,
                         "stage": stage,
                         "rule": ("already merged to main -> a fresh bug mission"
                                  if landed else
                                  "not merged -> a logged bug against that mission, "
                                  "folded into the parent and retested before "
                                  "anything lands")}}


def resolve_main(repo, config=None, git="git"):
    """config `mainBranch` -> local `main` -> local `master`, launch.sh's own order.

    THE SAME PREFERENCE AS `lcars launch`, deliberately. The landed state is
    "is this branch an ancestor of main", and two readers disagreeing about
    which ref `main` is would route a bug down the wrong channel on a repo
    whose default branch is `master` — which is this repository's own.
    """
    if config is None:
        config = Path(repo) / ".git/lcars/config.json"
    name = read_object(Path(config)).get("mainBranch")
    if isinstance(name, str) and name.strip():
        return name.strip()
    for candidate in ("main", "master"):
        done = subprocess.run([git, "-C", str(repo), "rev-parse", "--verify",
                               "--quiet", f"refs/heads/{candidate}"],
                              capture_output=True, text=True)
        if done.returncode == 0:
            return candidate
    raise Refused("no mainBranch is configured and neither `main` nor `master` exists "
                  "here, so whether this work has landed cannot be told. Set "
                  "mainBranch in .git/lcars/config.json. Nothing was routed.")


def check_routing(routing, clause, computed, missions, parent, base):
    """A finding's channel, checked against the landed state that produced it."""
    where = f"clause {clause['id']} routing"
    if not isinstance(routing, dict):
        raise Refused(f"{where}: a failing clause must record where the finding was "
                      "routed. A bug nobody routed is a bug nobody will fix.")
    named = routing.get("channel")
    if named not in CHANNELS:
        raise Refused(f"{where}: channel must be one of {CHANNELS}; got {named!r}.")
    if named != computed["channel"]:
        raise Refused(
            f"{where}: you recorded {named!r} and the landed state says "
            f"{computed['channel']!r} ({computed['evidence']['rule']}). THE CHANNEL IS "
            "DECIDED BY WHETHER THE WORK HAS LANDED, NEVER BY THE AGENT'S PREFERENCE. "
            "Nothing was recorded.")
    raw = routing.get("evidence") or ""
    if not isinstance(raw, str) or not raw.strip():
        raise Refused(f"{where}: needs an evidence file — the bug PRD, or the recorded "
                      "finding the routing decision was made from.")
    path = Path(raw)
    if not path.is_absolute():
        path = base / path
    if not path.is_file() or path.stat().st_size == 0:
        raise Refused(f"{where}: {path} is missing or empty.")
    filing = routing.get("filing", "unverified")
    if filing not in FILINGS:
        raise Refused(f"{where}: filing must be one of {FILINGS}; got {filing!r}.")
    mission = routing.get("mission")
    if mission is not None:
        if not isinstance(mission, str) or not mission.strip():
            raise Refused(f"{where}: `mission` must be the filed Mission's id.")
        state = Path(missions) / mission / "state.json"
        if not state.is_file():
            raise Refused(f"{where}: names Mission {mission!r} and there is no "
                          f"{state}. ⚠ `file-bug` PRINTS 'no bug mission was filed' "
                          "FOR BUGS IT DID FILE, and that is how two missions were "
                          "double-filed on 2026-12-23 — so this reads the disk and "
                          "not the verb's own output. Check `lcars status` for what "
                          "was really filed before re-filing anything.")
        if named == LOGGED:
            record = read_object(state)
            if record.get("parentMission") != parent:
                raise Refused(
                    f"{where}: Mission {mission!r} records parentMission "
                    f"{record.get('parentMission')!r}, not {parent!r}. A LOGGED BUG "
                    "THAT IS NOT LINKED TO ITS PARENT DOES NOT FOLD IN and will not "
                    "be retested before the parent lands — which is the entire reason "
                    "this channel exists.")
        filing = "filed"
    elif filing == "filed":
        raise Refused(f"{where}: filing says 'filed' and no `mission` id is recorded, "
                      "so there is nothing on disk to check. Record the Mission id, or "
                      "record filing as 'unverified' and say so.")
    return {"channel": named, "landed": computed["landed"],
            "decidedBy": computed["evidence"], "evidence": str(path.resolve()),
            "filing": filing, "mission": mission}


# ===========================================================================
# PREPARE / VERIFY
# ===========================================================================

def prepare(run, mission, evdir, branch=None, stage=None):
    """Write the empty per-clause record the look will fill in.

    PREPARED, NOT INFERRED, exactly as `live-check` already prepares its
    target/control pairs: the clause ids, their digests, the declared viewports
    and whether pictures are owed are all written down BEFORE anybody looks, so
    `verify` compares a filled record against a stated expectation instead of
    believing whatever shape turns up.
    """
    line = done_line(run)
    views, source = viewports(run)
    pictures = pictures_required(run)
    record = {
        "mission": mission, "branch": branch, "stage": stage,
        "doneLine": {k: line[k] for k in ("text", "source", "digest")},
        "pictures": pictures, "viewports": views, "viewportsSource": source,
        "preparedAt": stamp(),
        # S473 — `visualSurface` AND ITS RECEIPT ARE PREPARED, NOT INFERRED, for
        # the same reason every other field here is: a seat compares a filled
        # record against a stated expectation, and a field nobody was shown is
        # a way out nobody can take.
        "clauses": [{**clause, "verdict": None, "screenshots": [], "actions": [],
                     "routing": None, "reason": "", "visualSurface": None,
                     NO_SURFACE_REASON: ""} for clause in line["clauses"]],
    }
    path = Path(evdir) / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    write_object(path, record)
    return record


def verify(run, mission, evdir, verdict, *, repo=None, missions=None,
           branch=None, stage=None, main=None, git="git"):
    """The gate. Returns `(record, warnings)`; raises `Refused` with the reason.

    EVERY REFUSAL NAMES THE CLAUSE. The failure this replaces was a chunk
    reported done with nothing behind it; a refusal that says only "evidence
    missing" would send a seat looking through four artefacts for which one.
    """
    if verdict not in ("pass", "bugs"):
        raise Refused(f"verdict must be pass or bugs; got {verdict!r}.")
    # ==================================================================
    # FIX ROUND 1 — THE GATE IS A GATE ON `pass`, AND THAT IS NOT A SOFTENING.
    # ==================================================================
    # `pass` is the ONLY verdict that can reach a merge: `cmd_policy` answers
    # send-back on a recorded `bugs`, and `land` never runs. So the full
    # refusal belongs on `pass`, where a chunk would otherwise reach done with
    # nothing behind it — which IS the fault this session exists to close.
    #
    # ON `bugs` IT REFUSES ONLY WHAT IT CAN PROVE WRONG: a clause claiming
    # `pass` with no artefact behind it, a `fail` clause routed down a channel
    # its landed state does not dictate, or a record claiming every clause
    # passes while the seat types `bugs`. Everything else — an absent record, a
    # clause nobody reached — is a clause NAMED AS UNVERIFIED in a warning, and
    # the picture obligation STAYS OUTSTANDING so `next` keeps asking for it.
    #
    # THE CAPTAIN'S OWN BAR IS WHY, in his words: *"I'm fine with there being
    # bugs; the goal is not zero bugs."* A seat that opened the product, found
    # a defect in the first minute and wants it on the record must not have to
    # fill in a verdict for every other clause first. A session that made
    # finding a bug expensive would have failed, and round 1 of this one did
    # exactly that.
    strict = verdict == "pass"
    # THE QUESTION BEFORE THE ANSWER. `done_line` raises NoDoneLine when the
    # work order states no done-line, and that fact outranks whether a record
    # exists: on a run with no done-line there is nothing a record could be an
    # answer to, and reporting "no per-clause record" would send a seat off to
    # prepare one that can never be prepared.
    line = done_line(run)
    base = Path(evdir)
    path = base / RECORD
    if not path.is_file():
        message = (
            f"there is no per-clause record at {path}. THE DONE-LINE IS ENUMERABLE AND "
            "NOTHING ENUMERATED IT: run `live-check <mission> --type <types>` to "
            "prepare one, drive the product, and fill in a verdict per clause. An "
            "absence of evidence is a RED, not a pass.")
        if strict:
            raise Refused(message)
        return None, [message + " Recording `bugs`, with EVERY CLAUSE UNVERIFIED and "
                               "the picture obligation still outstanding."]
    try:
        record = read_object(path)
    except (OSError, ValueError) as error:
        if not strict:
            return None, [f"{path} cannot be read: {error}. Recording `bugs`, with "
                          "every clause UNVERIFIED."]
        raise Refused(f"{path} cannot be read: {error}") from error

    recorded = record.get("doneLine") or {}
    if recorded.get("digest") != line["digest"] and strict:
        raise Refused(
            f"this record was written against a DIFFERENT done-line "
            f"(recorded {recorded.get('digest')!r}, the work order now digests to "
            f"{line['digest']!r}). The evidence answers a question nobody is asking "
            "any more. Re-prepare and look again — a stale record read as green is "
            "precisely the self-report this row refuses.")
    rows = record.get("clauses")
    if not isinstance(rows, list):
        raise Refused(f"{path} clauses must be a list, one row per done-line clause.")
    by_id = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise Refused(f"{path} carries a clause row with no id.")
        if row["id"] in by_id:
            raise Refused(f"{path} carries clause {row['id']!r} twice.")
        by_id[row["id"]] = row
    expected = [c["id"] for c in line["clauses"]]
    missing = [i for i in expected if i not in by_id]
    extra = [i for i in by_id if i not in expected]
    warnings = []
    if missing:
        message = (
            f"the record carries no verdict for {', '.join(missing)} of "
            f"{len(expected)} done-line clause(s): "
            + "; ".join(f"{c['id']} = {c['text']}" for c in line["clauses"]
                        if c["id"] in missing)
            + ". A MISSING CLAUSE IS A RED, NEVER A PASS.")
        if strict:
            raise Refused(message)
        warnings.append(message)
    if extra:
        raise Refused(f"the record carries clause(s) {', '.join(sorted(extra))} that "
                      "the done-line does not contain.")
    for clause in line["clauses"]:
        row = by_id.get(clause["id"])
        if row is None:
            continue
        if row.get("digest") != clause["digest"]:
            message = (f"clause {clause['id']}: the record holds "
                       f"{row.get('digest')!r} and the done-line now digests to "
                       f"{clause['digest']!r} — {clause['text']!r}. The clause was "
                       "edited after the evidence was gathered.")
            if strict:
                raise Refused(message)
            warnings.append(message)
            del by_id[clause["id"]]

    # S473 — TWO PRESCRIPTIONS REMOVED HERE. `<path> records no declared
    # viewports` made a hint a precondition for a pass, and `the record was
    # prepared for viewports [...] and the work order now declares [...]`
    # refused a look because somebody RENAMED A VIEWPORT. Neither changes the
    # QUESTION the evidence answers — the done-line digest is what does, and
    # that red is an obligation and stays exactly where it was, above.
    views = record.get("viewports")
    views = [v for v in views if isinstance(v, dict)] if isinstance(views, list) else []
    pictures = bool(record.get("pictures"))
    if pictures_required(run) and not pictures:
        raise Refused("report.pictures is true for this run and the record was "
                      "prepared without it. Re-prepare the record.")

    # ---- PASS ONE: THE VERDICTS THEMSELVES, BEFORE ANY ARTEFACT IS OPENED ----
    #
    # ORDER MATTERS AND IT IS THE READER'S ORDER, not the implementation's. A
    # seat that typed `--verdict pass` over a record whose d2 says `fail` must
    # be told THAT, and not sent to fix the routing on a finding it did not
    # think it had. Collecting every clause's verdict first is also what makes
    # the refusal name EVERY disagreeing clause instead of the first one.
    verdicts, unverified = {}, []
    for clause in line["clauses"]:
        row = by_id.get(clause["id"])
        decided = (row or {}).get("verdict")
        if decided is None or decided == "":
            message = (
                f"clause {clause['id']} has NO VERDICT — {clause['text']!r}. A clause "
                "nobody recorded a verdict against is a clause nobody looked at, and "
                "an absence of evidence is a RED, not a pass. Verdicts are "
                f"{VERDICTS}.")
            if strict:
                raise Refused(message)
            unverified.append(clause["id"])
            warnings.append(message)
            continue
        if decided not in VERDICTS:
            raise Refused(f"clause {clause['id']}: {decided!r} is not a verdict; "
                          f"use one of {VERDICTS}.")
        if decided == "blocked" and not str(row.get("reason") or "").strip():
            raise Refused(f"clause {clause['id']} is blocked and says why nowhere. "
                          "A blocked clause names what blocked it.")
        verdicts[clause["id"]] = decided
    failing = sorted(i for i, v in verdicts.items() if v == "fail")
    blocked = sorted(i for i, v in verdicts.items() if v == "blocked")
    if verdict == "pass" and (failing or blocked):
        raise Refused(
            "you asked to record PASS and the per-clause record does not say pass: "
            + "; ".join(f"{i} = {verdicts[i]}" for i in failing + blocked)
            + ". Record `--verdict bugs` and route what you found.")
    # A `bugs` verdict is contradicted ONLY by a record that says every clause
    # passes. A record that is silent about a clause does not contradict
    # anything — it is a gap, and it is named as one above.
    if verdict == "bugs" and verdicts and not failing and not unverified \
            and all(v == "pass" for v in verdicts.values()):
        raise Refused(
            "you asked to record BUGS and the record says every done-line clause "
            f"PASSES ({', '.join(f'{i}={verdicts[i]}' for i in sorted(verdicts))}), so "
            "the two contradict each other. Record the failing clause and route it, or "
            "record `--verdict pass`.")

    # ---- PASS TWO: THE ARTEFACTS, WHICH ARE WHAT A VERDICT RESTS ON ----
    #
    # FIX ROUND 1: the body of this loop is `clause_evidence`, and `cited` is
    # what makes a screenshot keyed to ONE clause. Both are shared with
    # `reverify`, which `policy` and `reconcile` call later against the same
    # files — so the gate and the re-check cannot answer differently.
    actions_seen = screenshots_seen = 0
    cited, no_surface = {}, {}
    for clause in line["clauses"]:
        if clause["id"] not in verdicts:
            continue
        row = by_id[clause["id"]]
        decided = verdicts[clause["id"]]
        if decided == "blocked":
            continue
        actions, shots = clause_evidence(row, clause, views, base, pictures, decided)
        row["actions"] = actions
        actions_seen += len(actions)
        files_cited(cited, clause["id"], shots)
        row["screenshots"] = shots
        screenshots_seen += len(shots)
        # S473 — THE DECLARATION IS NORMALISED ONTO THE ROW AND COLLECTED FOR
        # THE SUMMARY, so every surface that renders this record can show it.
        has_surface, why = visual_surface(row, clause)
        if not has_surface:
            row["visualSurface"] = False
            row[NO_SURFACE_REASON] = why
            no_surface[clause["id"]] = why
        if decided == "fail":
            computed = landed_state(repo, branch or record.get("branch"),
                                    main or resolve_main(repo, git=git),
                                    stage or record.get("stage"), git)
            row["routing"] = check_routing(row.get("routing"), clause, computed,
                                           missions, mission, base)
            if row["routing"]["filing"] == "unverified":
                warnings.append(
                    f"clause {clause['id']}: the finding is recorded and its channel is "
                    f"{row['routing']['channel']}, but NO FILED MISSION IS ON DISK for "
                    "it. ⚠ THIS IS EXPECTED AND IT IS NOT FINE: `file-bug` prints 'no "
                    "bug mission was filed' for bugs it DID file, and a parent carrying "
                    "any unrelated open gate refuses the Verify attach. S469 fixes "
                    "both. Until it lands, confirm with `lcars status` what was really "
                    "filed BEFORE re-filing — on 2026-12-23 that exact output "
                    "double-filed two missions.")

    if verdict == "pass":
        if actions_seen == 0:
            raise Refused("a PASS with no action recorded against any clause is "
                          "SILENCE, AND SILENCE IS NOT A PASS. Say what you drove.")
        # S473 — a run whose every clause HONESTLY DECLARED no visual surface is
        # the API-only case the captain named, and it is not a red. A pass that
        # showed nothing and declared nothing still is.
        if pictures and screenshots_seen == 0 and len(no_surface) < len(verdicts):
            raise Refused("report.pictures is true and this pass carries no evidence "
                          "anybody looked at all.")

    exercised = {
        "clauses": len(line["clauses"]),
        "verdicts": verdicts,
        "unverified": unverified,
        "actions": actions_seen,
        "screenshots": screenshots_seen,
        # S473 — BOTH NUMBERS, so "4 screenshots" can never quietly mean one
        # picture shown four times now that the reuse is shown and not refused.
        "distinctFiles": len(cited),
        "files": sorted(cited),
        # S473 — THE RECEIPT FOR EVERY "this needs no picture", carried on the
        # summary every reader of this record already reads.
        "noVisualSurface": no_surface,
        "viewports": [f"{v['name']} {v['width']}x{v['height']}" for v in views],
        "viewportsSource": record.get("viewportsSource"),
        "pictures": pictures,
        "failing": failing,
        "blocked": blocked,
        "steps": [f"{a['clause']}.{a['step']} {a['action']}"
                  for clause in line["clauses"]
                  for a in ((by_id.get(clause["id"]) or {}).get("actions") or [])],
    }
    record["clauses"] = [by_id[c["id"]] for c in line["clauses"] if c["id"] in by_id]
    record["verdict"] = verdict
    record["verifiedAt"] = stamp()
    record["exercised"] = exercised
    write_object(path, record)
    return record, warnings


# ===========================================================================
# 3. `report.pictures: true` AS AN OBLIGATION WITH A LIFECYCLE
# ===========================================================================
# S458 proved the shape on the report: an obligation the creating component
# cannot discharge needs an explicit state per row, an age, and monitoring. The
# picture obligation is the same outbox with a different payload — the thing
# owed is a LOOK, and only an agent driving the real product can discharge it.
#
# IT IS CREATED BY THE WORK REACHING ITS GATE, NOT BY SOMEBODY RUNNING THE
# CHECK. That distinction is the fault: if the row only appeared when a seat
# ran `live-check`, a seat that never ran it would owe nothing and the hole
# would be exactly where it started. `reconcile` opens a row for every mission
# in scope that has reached `verify`, whether or not anyone has looked.

def queue_rows(root):
    record = read_object(Path(root) / QUEUE)
    rows = record.get("entries", [])
    if not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows):
        raise Refused(f"{Path(root) / QUEUE} entries must be a list of objects")
    return rows


def save_rows(root, rows):
    write_object(Path(root) / QUEUE, {"entries": rows})


def mission_stages(root):
    stages = {}
    for state in sorted((Path(root) / "missions").glob("*/state.json")):
        try:
            stages[state.parent.name] = read_object(state).get("stage")
        except (OSError, ValueError):
            # An unreadable state file is NOT an absent mission. It is recorded
            # as unknown, which keeps its obligation open; treating it as absent
            # would retire an obligation on a read error.
            stages[state.parent.name] = None
    return stages


def reconcile(root, run=None, gate="verify"):
    """Open an `unsatisfied` row per in-scope mission that has reached the gate."""
    root = Path(root)
    if run is None:
        run = read_object(root / "autopilot.json")
    if not pictures_required(run):
        return []
    scope = run.get("scope") or []
    wanted = []
    for unit in scope:
        mid = ((run.get("missions") or {}).get(unit) or {}).get("id")
        if mid:
            wanted.append((unit, mid))
    stages = mission_stages(root)
    opened, reopened = [], []
    with queue_lock(root, QUEUE_NAME):
        rows = queue_rows(root)
        # ==============================================================
        # FIX ROUND 1 — A `satisfied` ROW IS RE-CHECKED, NEVER TRUSTED.
        # ==============================================================
        # `reconcile` only ever OPENED rows. So an obligation discharged by a
        # look whose artefacts were then deleted stayed `satisfied` for ever,
        # `next` went quiet, and the chunk read as looked-at with nothing on
        # disk behind it. The row is re-measured against the SAME files the
        # gate measured, through the SAME `clause_evidence`, and a row whose
        # evidence has gone RE-OPENS as `failed` — which is outstanding, which
        # ages, and which puts `pictures-due` back on the plan line.
        #
        # `failed` AND NOT `unsatisfied`, DELIBERATELY: a look WAS attempted and
        # its record was refused on re-check, which is exactly what `failed`
        # means here, and the due line then says "refused once already".
        #
        # ⚠ THE ONE CASE IT CANNOT SPEAK TO, said out loud rather than papered
        # over: a row settled `satisfied` with NO per-clause record on disk at
        # all is skipped, because `settle` is a public entry point and a run
        # whose work order states no done-line legitimately has no record to
        # re-check. The merge gate is what covers that case — `policy` refuses
        # outright when the record it was told to re-check is absent.
        for row in rows:
            if row.get("status") != SATISFIED:
                continue
            mid = row.get("mission")
            evdir = ((run.get("liveChecks") or {}).get(mid) or {}).get("evidence") \
                or str(root / "missions" / str(mid) / "live-check")
            if not (Path(evdir) / RECORD).is_file():
                continue
            try:
                reverify(run, mid, evdir)
            except NoDoneLine:
                continue
            except (Refused, OSError, ValueError, KeyError, TypeError) as error:
                row["status"] = FAILED
                row["detail"] = (
                    "RE-OPENED: this chunk was recorded as looked-at and its evidence "
                    f"no longer stands up to a re-check against disk — {error}")
                row["failedAt"] = stamp()
                row["reopenedAt"] = stamp()
                reopened.append(row)
        known = {row.get("mission") for row in rows}
        for unit, mid in wanted:
            if mid in known or stages.get(mid) != gate:
                continue
            row = {"id": f"pictures:{mid}", "mission": mid, "unit": unit,
                   "status": UNSATISFIED, "queuedAt": stamp(),
                   "scope": "run:" + str(run.get("startedAt")),
                   "reason": "report.pictures is true and nothing has looked at this "
                             "chunk's done-line against the running product"}
            rows.append(row)
            opened.append(row)
        if opened or reopened:
            save_rows(root, rows)
    return opened + reopened


def settle(root, mission, status, detail):
    """Move one obligation to `satisfied` or `failed`. `failed` STAYS outstanding."""
    if status not in (SATISFIED, FAILED):
        raise Refused(f"status must be {SATISFIED} or {FAILED}; got {status!r}.")
    root = Path(root)
    with queue_lock(root, QUEUE_NAME):
        rows = queue_rows(root)
        hit = next((row for row in rows if row.get("mission") == mission), None)
        if hit is None:
            hit = {"id": f"pictures:{mission}", "mission": mission, "unit": None,
                   "status": UNSATISFIED, "queuedAt": stamp(), "scope": None,
                   "reason": "opened by the look itself"}
            rows.append(hit)
        hit["status"] = status
        hit["detail"] = detail
        hit[("satisfiedAt" if status == SATISFIED else "failedAt")] = stamp()
        save_rows(root, rows)
    return hit


def outstanding(root):
    return [row for row in queue_rows(root) if row.get("status") in OUTSTANDING]


def overdue(root, now, interval, scope=None):
    return overdue_rows(queue_rows(root), now, interval, scope, OUTSTANDING)


def due(root, run=None, now=None):
    """The line `build_plan` prints. Empty string when nothing is owed.

    THIS IS THE CHANNEL THAT REACHES THE AGENT, and S458 measured that the
    difference between a channel that works and one that does not is whether it
    lands on the surface a seat reads for its NEXT MOVE. 22 overdue report
    alarms fired on the recorded 20-hour run through the heartbeat and nothing
    changed; the plan line is what got the report out. So the picture
    obligation rides the same surface, above the work.
    """
    root = Path(root)
    if run is None:
        run = read_object(root / "autopilot.json")
    if not pictures_required(run) or (run.get("workOrder") or {}).get("endedAt"):
        return ""
    try:
        reconcile(root, run)
    except QueueBusy:
        # Another process holds the queue. NEVER WAIT HERE — this runs inside
        # `next`, and a plan that blocked on a lock would hang the factory
        # (S458's own rule for the publish queue). The rows already on disk are
        # still reported below, so contention loses a newly-opened row for one
        # tick and never loses the obligation.
        pass
    rows = outstanding(root)
    if not rows:
        return ""
    if now is None:
        now = CLOCK["timestamp"](stamp())
    interval = CLOCK["cadence_seconds"](CLOCK["cadence"](run))
    late = overdue(root, now, interval)
    missions = ", ".join(sorted(row["mission"] for row in rows))
    head = (f"report.pictures is true and {len(rows)} chunk(s) have no look on record: "
            f"{missions}. Run `live-check <mission> --type <types>`, drive the "
            "done-line clause by clause, and record a verdict per clause with the "
            "evidence that shows it — the form is yours, and a clause with no "
            "visual surface says so on the clause. DONE MEANS SOMEBODY LOOKED.")
    if late:
        row, age = late[0]
        when = row.get("queuedAt") or "an unknown time"
        failed = [r["mission"] for r, _ in late if r.get("status") == FAILED]
        head = (f"PICTURE OBLIGATION OVERDUE: {len(late)} of {len(rows)} outstanding "
                f"look(s) are older than one cadence ({int(interval)}s); the oldest, "
                f"{row['mission']}, has been owed since {when}"
                + (f" (age {int(age)}s)" if age is not None else
                   " (its age CANNOT BE TOLD, which is overdue, not fine)")
                + (f"; refused once already: {', '.join(failed)}" if failed else "")
                + ". " + head)
    return head


# ===========================================================================
# CLI — one subcommand per act, so ech.sh never re-implements a rule in sh
# ===========================================================================

def _run(path):
    return read_object(Path(path))


def brief(path):
    """What a seat must produce, printed from the PREPARED RECORD, never from prose.

    The checklist pairs `live-check` already prints teach a seat to open the
    product. This teaches it what evidence this chunk's own done-line needs —
    read out of the record that was just written, so the instruction and the
    gate can never drift apart. A seat told one shape and judged by another is
    how a factory earns a reputation for arbitrary refusals.
    """
    record = read_object(Path(path))
    views = record["viewports"]
    out = [f"  source: {record['doneLine']['source'] or 'the work order'}",
           f'  "{record["doneLine"]["text"]}"']
    for clause in record["clauses"]:
        out.append(f"  CLAUSE {clause['id']}: {clause['text']}")
    if record.get("pictures"):
        out.append("  report.pictures is TRUE, so EVERY clause you record `pass` or")
        out.append("  `fail` needs EVIDENCE SOMEBODY LOOKED, with its observation. THE")
        out.append("  FORM IS YOURS — a screenshot, a capture, a recording: bring enough")
        out.append("  to convince a reader who can open it. Nothing here grades pixels.")
        if views:
            out.append(f"  The {record.get('viewportsSource')} suggests these viewports; they are")
            out.append("  RECORDED AND SHOWN beside whatever you actually took, never enforced:")
            for view in views:
                out.append(f"    {view['name']:<12} {view['width']}x{view['height']}")
        out.append("  A CLAUSE WITH NO VISUAL SURFACE — an API change, a log line, a")
        out.append("  migration — says so ON THE CLAUSE, and that is a DECISION, never a")
        out.append("  silent skip:")
        out.append('    "visualSurface": false,')
        out.append(f'    "{NO_SURFACE_REASON}": "what you exercised instead, in a sentence"')
        out.append("  The declaration is TRUSTED and it leaves a receipt: it is recorded,")
        out.append("  and it reaches the report the captain reads later.")
    else:
        out.append("  report.pictures is FALSE for this run: screenshots are optional. The")
        out.append("  per-clause verdict and its action sequence are NOT.")
    out += [
        "  Each clause ALSO needs the action sequence you drove, AS DATA: every step",
        "  carries `clause` (its own id), `step` (1..n, no gaps), `action`, `expect`",
        "  and `observed`. A step that does not name its clause proves nothing in",
        "  particular, and a verdict with no artefact is REFUSED by clause id.",
        "  A clause you could not satisfy is `fail` — THE BAR IS NOT ZERO BUGS, and a",
        "  session that made finding a bug expensive would have failed. A failing",
        "  clause records where the finding went, and THE CHANNEL IS DECIDED BY",
        "  WHETHER THE WORK HAS LANDED, NEVER BY YOUR PREFERENCE:",
        f'    not merged to main yet -> "channel": "{LOGGED}"   (folds into this mission',
        "      and is retested BEFORE anything lands)",
        f'    already merged to main -> "channel": "{MISSION}" (nothing to fold into,',
        "      nothing to retest in place)",
    ]
    print("\n".join(out))


def exercised(path):
    """What this look actually exercised, read out of its own verified record.

    S464 (4): A VALIDATION PASS THAT FINDS NOTHING MUST SAY WHAT IT EXERCISED.
    Nothing here is composed — every line is a field of the record the gate
    just accepted, so the readout cannot describe a check that was not made.
    """
    record = read_object(Path(path))
    summary = record.get("exercised")
    if not summary:
        print("  DONE-LINE: no verified record — nothing was exercised, and that is "
              "not a pass.")
        return
    verdicts = summary.get("verdicts") or {}
    distinct = summary.get("distinctFiles")
    print(f"  EXERCISED: {summary['clauses']} done-line clause(s), "
          f"{summary['actions']} action(s), {summary['screenshots']} screenshot(s)"
          # S473 — BOTH NUMBERS. The reuse is no longer refused, so the reader
          # is told how many DISTINCT files back those shots.
          + (f" from {distinct} distinct file(s)" if distinct is not None else ""))
    print("    viewports: " + ", ".join(summary.get("viewports") or ["none"])
          + f"  ({summary.get('viewportsSource')}; "
          + ("pictures required" if summary.get("pictures") else "pictures optional")
          + ")")
    for clause in record.get("clauses", []):
        mark = verdicts.get(clause["id"], "NOT CHECKED")
        print(f"    {clause['id']}: {mark} — {clause['text']}")
        why = (summary.get("noVisualSurface") or {}).get(clause["id"])
        if why:
            # S473 — THE RECEIPT, ON THE SURFACE A SEAT ACTUALLY READS. A
            # decision that reaches no reader is the silent skip with extra
            # steps.
            print(f"      NO VISUAL SURFACE DECLARED: {why}")
        for shot in clause.get("screenshots") or []:
            measured = shot.get("measured") or {}
            # FIX ROUND 1 — THE SHOT LINE NAMES ITS FILE. It printed the
            # viewport and the observation and NOT the filename, so a record
            # that cited one picture four times read exactly like four
            # pictures. The captain's complaint is literally "have you been
            # validating and taking pictures and including that in the
            # reports"; a readout that says four when one was shown four times
            # is the overclaiming, not the cure. The gate now refuses the reuse
            # (`cite`), and this line is what lets a READER see it too.
            # S473 — THE MEASUREMENT IS STILL PRINTED, and a disagreement with
            # a declared viewport is printed BESIDE it instead of refusing it:
            # *"keep the measurement, keep printing it so the captain can see
            # it, remove its power to refuse."* A file whose dimensions could
            # not be read says so, in the same words the chat card and the
            # published page already use.
            size = (f"{measured['width']}x{measured['height']}" if measured
                    else "dimensions not recorded")
            against = ""
            if measured.get("declared"):
                against = (f" (declared {measured['declared']}"
                           + ("" if measured.get("matchesDeclared")
                              else ", WHICH IS NOT WHAT THIS SHOT MEASURES")
                           + ")")
            print(f"      shot  {Path(shot['path']).name}  "
                  f"{shot.get('viewport') or 'viewport not recorded'} {size}"
                  + (f" {measured['format']}" if measured.get("format") else "")
                  + against + f": {shot['observation']}")
        routing = clause.get("routing")
        if routing:
            print(f"      routed {routing['channel']} "
                  f"(landed={routing['landed']}, filing={routing['filing']}"
                  + (f", mission {routing['mission']}" if routing.get("mission") else "")
                  + ")")
    for step in summary.get("steps") or []:
        print(f"    drove {step}")
    if not summary.get("steps"):
        print("    drove NOTHING — and silence is not a pass.")


def main(argv):
    if not argv:
        print(__doc__.strip().splitlines()[0])
        return 2
    verb, rest = argv[0], argv[1:]
    try:
        if verb == "clauses":
            print(json.dumps(done_line(_run(rest[0])), indent=2))
            return 0
        if verb == "prepare":
            apjson, mission, evdir = rest[0], rest[1], rest[2]
            branch = rest[3] if len(rest) > 3 else None
            stage = rest[4] if len(rest) > 4 else None
            try:
                record = prepare(_run(apjson), mission, evdir,
                                 branch or None, stage or None)
            except NoDoneLine as error:
                sys.stderr.write(f"done-line prepare: UNENFORCED: {error}\n")
                return 3
            print(json.dumps(record, indent=2))
            return 0
        if verb == "verify":
            apjson, mission, evdir, verdict, repo, missions = rest[:6]
            branch = rest[6] if len(rest) > 6 else None
            stage = rest[7] if len(rest) > 7 else None
            main_branch = (rest[8] if len(rest) > 8 else None) or None
            try:
                record, warnings = verify(
                    _run(apjson), mission, evdir, verdict, repo=repo, missions=missions,
                    branch=branch or None, stage=stage or None, main=main_branch,
                    git=os.environ.get("LCARS_GIT_BIN", "git"))
            except NoDoneLine as error:
                # EXIT 3 — "there is no question", NOT "the answer is missing".
                # ech.sh prints this loudly and still records the verdict.
                sys.stderr.write(f"done-line verify: UNENFORCED: {error}\n")
                return 3
            for warning in warnings:
                sys.stderr.write("live-check done: WARNING: " + warning + "\n")
            print(json.dumps(record) if record is not None else "null")
            return 0
        if verb == "recheck":
            # THE GATE, RE-RUN BY SOMEBODY ELSE. `cmd_policy` calls this before
            # it may answer merge; the component that recorded the pass is not
            # the component that certifies it later.
            apjson, mission_id, evdir = rest[0], rest[1], rest[2]
            try:
                _, summary = reverify(_run(apjson), mission_id, evdir)
            except NoDoneLine as error:
                sys.stderr.write(f"done-line recheck: UNENFORCED: {error}\n")
                return 3
            print(json.dumps(summary, indent=2))
            return 0
        if verb == "landed":
            repo, branch, main_branch, stage = rest[0], rest[1], rest[2], rest[3]
            main_branch = main_branch or resolve_main(
                repo, git=os.environ.get("LCARS_GIT_BIN", "git"))
            print(json.dumps(landed_state(repo, branch, main_branch, stage,
                                          os.environ.get("LCARS_GIT_BIN", "git")),
                             indent=2))
            return 0
        if verb == "exercised":
            exercised(rest[0])
            return 0
        if verb == "brief":
            brief(rest[0])
            return 0
        if verb == "due":
            # THIS CALL IS INSIDE `build_plan`, so its failure mode is the
            # factory's. A traceback here would make `next` die and leave the
            # run with no plan at all, which is a worse fault than the one this
            # session closes. But SILENCE IS NOT AN OPTION EITHER — the row's
            # own rule is that an absence of evidence is a RED. So an
            # unreadable run record or obligation queue becomes a LOUD PLAN
            # LINE that names it, and `next` keeps working.
            try:
                text = due(rest[0])
            except Refused as error:
                text = (f"THE PICTURE OBLIGATION CANNOT BE READ: {error} Until this is "
                        "repaired, nothing can tell you whether any chunk has been "
                        "looked at. Treat every chunk as unlooked-at.")
            except (OSError, ValueError) as error:
                text = (f"THE PICTURE OBLIGATION CANNOT BE READ: {error}. An "
                        "unreadable obligation is a RED, not a pass: repair "
                        "autopilot.json / the obligation queue, and treat every chunk "
                        "as unlooked-at until it reads.")
            if text:
                print(text)
            return 0
        if verb == "reconcile":
            print(json.dumps(reconcile(rest[0]), indent=2))
            return 0
        if verb == "settle":
            print(json.dumps(settle(rest[0], rest[1], rest[2],
                                    rest[3] if len(rest) > 3 else ""), indent=2))
            return 0
        if verb == "obligations":
            print(json.dumps(queue_rows(rest[0]), indent=2))
            return 0
    except Refused as error:
        sys.stderr.write(f"done-line {verb}: REFUSED: {error}\n")
        return 1
    except QueueBusy as error:
        sys.stderr.write(f"done-line {verb}: {error}\n")
        return 1
    except IndexError:
        sys.stderr.write(f"done-line {verb}: missing argument\n")
        return 2
    sys.stderr.write(f"done-line: unknown verb {verb!r}\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
