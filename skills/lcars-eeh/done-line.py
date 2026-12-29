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
where the UI didn't change at all?"* The answer is now the simplest one: THERE
IS NO PICTURE OBLIGATION AT ALL, so there is nothing to opt out of and no
declaration to make. S481 removed it on his ruling of 2026-12-28.

⚠ THIS PARAGRAPH USED TO SAY the opposite — that the obligation was PER CLAUSE
and the way out was a declaration with a receipt (`visualSurface: false` plus
`noPictureReason`). That machinery is GONE from the code, and the sentence is
corrected rather than deleted because a stale instruction is worse than none:
an ECH reading it would do work that no longer exists and, worse, would come
away believing pictures are still required. If there is something to look at,
show it, because a person shows another person — that is the whole of it.

===========================================================================
S481 — CHECKING THE WORK IS A REMINDER, NOT A GATE
===========================================================================

⛔ EVERYTHING ABOVE THIS LINE DESCRIBES A GATE THAT NO LONGER EXISTS, AND IT IS
KEPT RATHER THAN DELETED BECAUSE THE REASONING IS THE RECORD OF HOW THIS FILE
GOT HERE. Read it as history. What is TRUE NOW is only what follows.

THE CAPTAIN'S RULING, 2026-12-28, in his own words:

    *"I want to take the two sessions that were meant to make sure that it
    checked things and make it so it is literally just don't forget that you
    have to check things and file bugs. A human does work, a human checks that
    work the best way they can — spin up the product, hit the API endpoint,
    somehow spin up a service — they check their work, file bugs where needed,
    and that's it."*

    *"The issue wasn't that when it checked it wasn't thoroughly checking it and
    finding bugs and filing them. IT FORGOT."*

THE ECH WAS ALWAYS GOOD AT CHECKING. This file did not exist before 2026-12-25.
The farming game and the runway application were driven — an empty repo with no
test system, pure logic, a live API — with none of this machinery. S464 built
the machinery for a LIAR; the fault is OMISSION. AND IT COULD NOT BE SATISFIED
UNATTENDED: there is no recorder verb for `live-check/checks.json`, so an agent
had to hand-author the record certifying its own work, which Claude's oversight
layer correctly refuses. Measured twice on 2026-12-28.

SO THIS MODULE IS A RECORDER. `verify` writes down what a look found and
refuses nothing for what a look did not do. Gone with the gate: the per-clause
artefact requirement, the screenshot obligation, the `visualSurface` /
`noPictureReason` declaration, the `owned` / `notOwnedReason` declaration, the
`owns-none` verdict and both of its routes, the clause->chunk mapping, the
re-check `policy` ran before a merge, and the whole `report.pictures` obligation
lifecycle (its queue, its three states, its age, its alarm and its plan line).
Roughly 1,800 lines. NOTHING REFUSING MEANS NOTHING NEEDS AN EXEMPTION, so a
clause with no visual surface needs NO declaration, NO reason field and NO
route.

WHAT STILL REFUSES, AND ONLY THIS — A RECORD THAT STATES SOMETHING FALSE:
  * an unknown verdict token, a clause row the done-line does not contain, a
    clause id recorded twice;
  * a finding routed down a channel its LANDED STATE contradicts — the captain's
    own routing rule, computed from `git merge-base --is-ancestor`, cheap and
    correct;
  * an `observe` record claiming a screenshot that is not a readable image.
    RECORDING A FALSEHOOD IS A DIFFERENT ACT FROM OMITTING A RECORD, and only
    the first stays refused. `observe` can afford to measure precisely because
    it gates nothing: refusing to record an observation stalls no work.

AND WHAT REPLACES THE REFUSAL IS VISIBILITY, WHICH IS THE RIGHT KIND OF
ACCOUNTABILITY. `exercised.nobodyChecked` is stamped by the producer here and
read by `ech.sh` (at the gate and at the merge call), by the progress beat, by
the published standup and by `ech.sh report` — all of which say NOBODY CHECKED
THIS CHUNK in those words. The reminder itself is a CADENCE, not a document:
`ech.sh:check_your_work_say` re-delivers it on `next` (every stage transition)
and on `progress-beat` (every beat), because the failure was context rot at hour
seventeen and a sentence stated once at the start is exactly what gets lost.

⚠ AND THE WORDING IS LOAD-BEARING. It must never read as "you have to take
pictures": *"if there is something to look at, show it, because a person shows
another person."* That is the reason and the only reason, and it is advice.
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
import zlib


_HERE = Path(__file__).resolve().parent
CLOCK = runpy.run_path(str(_HERE / "standup-clock.py"))
# S458's outbox, reused rather than re-invented: `stamp`, `read_object` and
# `write_object` come from there, so every reading in this module is taken
# against the SAME clock and written through the SAME atomic replace as the
# report's. Two modules disagreeing about what a bad clock means is exactly how
# S458's fix round 1 bit; one implementation is the cure.
#
# S481 — `entry_age`, `queue_lock`, `overdue_rows` AND `QueueBusy` ARE GONE WITH
# THE PICTURE-OBLIGATION QUEUE. A look is not an outbox entry; it is advice and a
# reminder, and advice does not need a flock.
PUBLISH = runpy.run_path(str(_HERE.parent / "lcars-standup" / "publish.py"))
stamp = PUBLISH["stamp"]
read_object = PUBLISH["read_object"]
write_object = PUBLISH["write_object"]

RECORD = "done-line.json"
VERDICTS = ("pass", "fail", "blocked")
# ---------------------------------------------------------------------------
# S481 — THE VERDICTS ARE TWO AGAIN, AND THE THIRD ONE'S REASON IS GONE.
#
# `owns-none` was minted because a Mission that owned none of the done-line had
# no honest route past a MANDATORY gate: `pass` was refused, `bugs` would have
# been fabricated defects against correct work, and `policy` refused a merge on
# an empty verdict. Then a second route was cut for a headless chunk, and then a
# clause->chunk mapping to decide who owned what. Roughly 1,400 lines, all of it
# carving exemptions out of one refusal. NOTHING REFUSES NOW, SO NOTHING NEEDS AN
# EXEMPTION — a chunk that looked at no product clause records what it did look
# at, and every surface says NOBODY CHECKED THIS rather than reading it green.
OVERALL_VERDICTS = ("pass", "bugs")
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


# S481 — AND THE CLAUSE->CHUNK MAPPING IS GONE WITH IT. `done_when.clauses[].chunk`,
# `clause_owner`, `declared_chunk_ids` and `mission_chunk` existed to pre-seed a
# clause as somebody else's so the gate would stop judging an engine-only slice
# against six UI clauses. With nothing refusing, a clause nobody proved is simply
# a clause nobody proved — named as unverified on the record and in the report.
# `lcars brief` never had a producer for the field either, so the mapping had no
# writer anywhere in the factory.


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
    """⚰ INERT SINCE S481 (2026-12-28). READ THIS BEFORE YOU "FIX" IT.

    This returns the recorded `report.pictures` flag and seeds it onto the
    record, AND NOTHING READS IT BACK. That is deliberate, not an oversight:
    S481 removed the picture obligation on the captain's ruling, and this field
    is the last inert trace of it. It is kept only because ~60 assertions across
    20 test files — including twelve `lcars-xo-*` suites, i.e. NUMBER ONE's own
    surfaces, which he keeps switched OFF — still reference it, and churning
    those to delete a field that changes no behaviour is a worse trade.

    ⛔ DO NOT RE-IMPLEMENT AN OBLIGATION FOR IT. A field named `pictures` beside
    one named `required` is an invitation, and taking it is exactly how S464
    turned "remind the agent to check its work" into a mandatory certification
    gate that killed two capstone runs. If there is something to look at, show
    it, because a person shows another person. That is the whole of the rule.
    """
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


def measure_screenshot(shot, index, clause, views, base):
    """One piece of looked-at evidence, RECORDED. S481: it refuses NOTHING.

    S464 made a screenshot a PRECONDITION and asserted its pixel dimensions
    against a declared viewport by reading the image header. S473 removed the
    grading and kept the obligation: a verdict with no artefact was still
    refused, and the viewport was still printed beside the measurement. S481
    removes the obligation too, because it is the half that could not be
    satisfied unattended and it is not what broke.

    SO EVERY FAULT IS NOW A RECORDED FACT. A shot with no path, a path that is
    not a file, an empty file, a file whose header will not parse, a shot
    nobody wrote an observation for: each is written into the record AS THAT,
    and `standup.py` and `progress-beat.py` already render an `unavailable`
    shot and a missing `measured` block as "dimensions not recorded". The
    reader can see what is thin; nothing stops a merge.

    ⚠ THE MEASUREMENT IS KEPT, which is the half of his standard that matters —
    *"if I can look at it."* The dimensions are still read off the file and
    still written beside whatever viewport was named, because a session that
    removed the refusal AND the showing would have removed the one thing he
    said he cannot delegate: being able to go back and look.
    """
    where = clause.get("where") or f"clause {clause['id']} screenshot {index}"
    if not isinstance(shot, dict):
        shot = {}
    name = normalise(shot.get("viewport") or "")
    raw = shot.get("path") or ""
    observation = shot.get("observation")
    row = {"viewport": name or None,
           "observation": observation.strip()
           if isinstance(observation, str) and observation.strip() else "",
           "where": where}
    if not isinstance(raw, str) or not raw.strip():
        row["path"] = ""
        row["unavailable"] = "no path was recorded for this evidence"
        return row
    path = Path(raw)
    if not path.is_absolute():
        path = base / path
    row["path"] = str(path.resolve()) if path.exists() else str(path)
    if not path.is_file():
        row["unavailable"] = f"{path} is not a file"
        return row
    if path.stat().st_size == 0:
        row["unavailable"] = f"{path} is empty"
        return row
    if not row["observation"]:
        # A SCREENSHOT IS LOOKED AT, NOT MERELY PRODUCED — and a file nobody
        # read proves a renderer ran, not that the clause holds. That is still
        # true and it is still said; it is said ON THE RECORD now.
        row["unread"] = ("no observation was recorded — a file nobody read proves a "
                         "renderer ran, not that the clause holds")
    try:
        width, height, kind = image_size(path)
    except Unreadable as error:
        row["dimensions"] = str(error)
        return row
    want = next((v for v in views if v["name"] == name), None) if name else None
    row["measured"] = {
        "width": width, "height": height, "format": kind,
        "declared": f"{want['width']}x{want['height']}" if want else None}
    return row


def check_actions(rows, clause):
    """The action sequence, as DATA. Each step must NAME the clause it exercised.

    THE THIRD ABLATION THIS SESSION WAS TOLD TO RUN ends here: "an action
    sequence that never names the clause". A run of steps floating free of any
    clause is a transcript, and a transcript is the self-report this whole row
    refuses. The `clause` field is what keys the driving to the thing it
    claims to prove.

    ⚠ S476 FIX ROUND 1 (D5) — THE WORDS ARE THE CALLER'S, THE RULES ARE NOT. An
    ORCHESTRATOR OBSERVATION is keyed by a minted `obs-n` id and is NOT a
    done-line clause, so four messages read out of here told a cold ECH that
    "clause obs-6" would be "proven" and that every step must "say which CLAUSE
    it exercised" — whose natural fix is to name a REAL clause, which is exactly
    what is refused. Three optional keys let the caller supply the NOUN while
    the rules stay one implementation: `stepPrefix`, `stepWord`, `keyedNote` and
    `noSequence`. ABSENT THEM EVERY MESSAGE IS BYTE-IDENTICAL TO BEFORE, and
    they are named so no done-line clause on any record can collide with them.
    """
    prefix = clause.get("stepPrefix") or f"clause {clause['id']}"
    step_word = clause.get("stepWord") or "action"
    if not isinstance(rows, list) or not rows:
        raise Refused(clause.get("noSequence")
                      or f"clause {clause['id']}: no action sequence. A clause is proven "
                      "by DRIVING the product, and the sequence that was driven is "
                      "recorded as data or it did not happen.")
    checked = []
    for position, row in enumerate(rows, 1):
        where = f"{prefix} {step_word} {position}"
        if not isinstance(row, dict):
            raise Refused(f"{where}: must be an object with clause, step, action, "
                          "expect and observed.")
        if row.get("clause") != clause["id"]:
            raise Refused(f"{where}: names clause {row.get('clause')!r}, not "
                          f"{clause['id']!r}. " + (clause.get("keyedNote")
                          or "EVERY STEP SAYS WHICH CLAUSE IT "
                          "EXERCISED, or the sequence proves nothing in particular."))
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
# S481 — ONE RECORDER, AND IT IS NOT A CHECKER ANY MORE
# ===========================================================================
# WHAT USED TO BE HERE, AND WHY IT IS GONE. `clause_evidence` was the gate's
# pass-two body: a verdict with no screenshot was refused by clause id, a
# screenshot of the wrong dimensions was refused, and a clause with no visual
# surface had to DECLARE that with a receipt (`visualSurface: false` plus
# `noPictureReason`) or the pass was refused. Then a Mission had to declare the
# clauses it did not own (`owned: false` plus `notOwnedReason`), then a fourth
# verdict token for a Mission that owned none, then a second route for a
# headless chunk, then a clause->chunk mapping to decide who owned what.
#
# EVERY ONE OF THOSE IS AN EXEMPTION CARVED OUT OF ONE REFUSAL, and the captain's
# ruling is that the refusal was curing the wrong failure: *"The issue wasn't
# that when it checked it wasn't thoroughly checking it and finding bugs and
# filing them. It forgot."* NOTHING REFUSING MEANS NOTHING NEEDS AN EXEMPTION —
# so a clause with no visual surface needs NO declaration, NO reason field and
# NO route, and this function records what it is given.
#
# ⚠ AND THE RECORD IS NOT THINNED, only the power to refuse. The actions, the
# shots, the measured dimensions and the viewport each shot names are all still
# written down, because the report is what carries them to the person who asked
# and that is the half of his sentence that was never the problem.


def clause_record(row, clause, views, base):
    """ONE clause's artefacts, RECORDED off disk. `(actions, screenshots, notes)`.

    `notes` is what a reader needs to be told and nothing here refuses: a
    malformed action sequence is named and dropped rather than thrown, because
    `check_actions`' rules are shared with the orchestrator-observation channel,
    where a false claim IS still refused. Two surfaces, one implementation, and
    only the channel that can stall nothing does the refusing.
    """
    notes = []
    try:
        actions = check_actions(row.get("actions"), clause)
    except Refused as error:
        actions = []
        notes.append(f"clause {clause['id']}: the action sequence could not be read "
                     f"as data and is NOT counted — {error}")
    shots = row.get("screenshots")
    if not isinstance(shots, list):
        if shots is not None:
            notes.append(f"clause {clause['id']}: `screenshots` is not a list and was "
                         "not read.")
        shots = []
    looked = [measure_screenshot(shot, index, clause, views, base)
              for index, shot in enumerate(shots, 1)]
    for shot in looked:
        if shot.get("unavailable"):
            notes.append(f"{shot['where']}: {shot['unavailable']} — RECORDED AS "
                         "UNAVAILABLE, not believed.")
    return actions, looked, notes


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


# ===========================================================================
# S476 — THE ORCHESTRATOR'S OWN EYES COUNT
# ===========================================================================
# THE CAPTAIN'S COMPLAINT IN ITS SHARPEST FORM, FILED 2026-12-27 ON HIS RULING.
# On the capstone re-run a cold ECH DID drive the real product, unprompted: `/`
# returned HTTP 200 with one `role=grid` and 81 covered `role=gridcell`, and
# clicking `cell-4-4` left 80 covered / 1 revealed with `aria-label "Row 5,
# column 5, revealed"`. THE STANDUP FOR THAT SAME RUN READS "0 of 7 done-line
# clauses judged across 1 chunk(s); 0 action(s) driven and 0 screenshot(s)
# recorded." Every word of it is true.
#
# EVERYTHING ABOVE THIS LINE HANGS OFF A CHUNK'S GATE. `verify` writes a record
# when a chunk reaches `live-check done`; S471 renders what a chunk recorded. An
# orchestrator verifying the product BETWEEN chunks, or verifying a chunk that
# never reached its gate, writes NOTHING ANYWHERE — so a validating orchestrator
# is INDISTINGUISHABLE IN THE REPORT from one that never looked. Row 62's outbox
# shape a fourth time: the obligation exists, the evidence exists, and nothing
# carries it to the person who asked.
#
# ⚠ AND THIS IS THE DANGEROUS ONE. A channel that lets the orchestrator write its
# own verdicts is a channel that can MANUFACTURE THE APPEARANCE OF LOOKING. The
# reasoning at lines 122-127 — TRUST WITH A RECEIPT, NOT A REFEREE — is right
# where it stands, and the reason it is right is that a chunk's gate CAN STALL A
# RUN: a referee there is Number One, who was a disaster. THAT REASON DOES NOT
# REACH HERE. An orchestrator observation is a DETECTOR, NEVER A TARGET (S467's
# rule for progress): it gates nothing, it satisfies no done-line, no merge waits
# on it, and refusing to RECORD one cannot stall anything. A channel with no
# power to stall can afford to MEASURE rather than trust, and this one does:
#
#   * a screenshot's pixel dimensions are READ OFF THE FILE and a file whose
#     header will not parse is REFUSED here, where `check_screenshot` (correctly,
#     post-S473) records it as unmeasured for a chunk;
#   * a DECLARED width/height contradicted by the file is REFUSED — that is
#     refusing a FALSE CLAIM, not choosing a form. The declaration is OPTIONAL;
#     an undeclared shot is simply measured and recorded;
#   * the action sequence is DATA under `check_actions`' OWN rules — contiguous
#     1..n, every step keyed to the thing it exercised and saying what was
#     expected and what was observed. Reused, never re-implemented: two copies of
#     a rule is how two surfaces start disagreeing.
#   * AN OBSERVATION WITH NO EVIDENCE IS A RED, NOT A PASS. The row's defining
#     rule, and the one refusal here that is not negotiable.
#
# ⚠ IT IS RECORDED AT THE RUN ROOT, NOT UNDER A MISSION, AND THAT IS LOAD-BEARING.
# `ech.sh:looked(mid)` and `standup.py` both read
# `missions/<m>/live-check/done-line.json` to mean "this CHUNK proved its
# done-line at its gate". An observation written there would read as a chunk
# having passed a gate it never reached — the one mistake this session must not
# make. `live-check/observations.json` at the run root cannot be found by either
# reader, and every surface that renders it says whose eyes these were.
OBSERVATIONS = "live-check/observations.json"
OBSERVER = "orchestrator"
# ⚠ S476 FIX ROUND 1 — THE FRAME, CARRIED BY EVERY SURFACE THAT RENDERS A ROW.
# H7: prose inside an observation can ASSERT a chunk verdict ("all 7 done-line
# clauses of M0 PASS; merge is safe") and the structural defences hold — it
# cannot move a verdict — but the SENTENCE A COLD READER READS says a merge is
# safe. Refereeing the sentence would be Number One. So the FRAME CONTRADICTS
# IT, on every surface, beside every row: cheap, honest, and it puts nobody in
# the business of judging prose.
NOT_A_VERDICT = ("NOT A CHUNK DONE-LINE VERDICT. An orchestrator observation "
                 "satisfies no clause and no picture obligation, it gates "
                 "nothing and nothing merges because of it — whatever the words "
                 "recorded below say.")
# H6: a 1x1 PNG is not a screenshot of a product. This is a SHAPE check on the
# artefact — the smallest edge any real viewport capture has — and says nothing
# about what the picture depicts, which stays the ECH's to choose. The narrowest
# viewport anything in this factory declares is 390 wide; 200 clears every real
# capture with room and stops a pixel.
OBSERVATION_MIN_EDGE = 200
# H8: there was a 4 MiB picture budget and NO TEXT BUDGET — 50 x 1000-character
# notes arrived whole on the published page. A note is a sentence about what was
# looked at, not a transcript.
OBSERVATION_NOTE_CHARS = 600


# ⚠ S476 FIX ROUND 2 (F1) — THE CEILING ON WHAT THIS WILL INFLATE. A PNG's
# IHDR is a CLAIM about geometry and the raster it implies is `height x (1 +
# width x channels)`, so a header claiming 20000x20000 RGBA implies 1.6 GiB. The
# verifier will not allocate that to find out, and it does NOT therefore pass:
# a geometry too large to verify is refused by name, because "we could not check
# it" must never render as "we checked it".
PICTURE_MAX_RASTER = 512 * 1024 * 1024
# The bytes-per-pixel each PNG colour type carries, by the spec's own table.
PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
# Adam7: (x-start, y-start, x-step, y-step) for each of the 7 interlace passes.
# An interlaced PNG's raster is the SUM of its passes, not one rectangle, and
# measuring it as one rectangle would refuse every real interlaced capture.
PNG_ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
             (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def png_raster_bytes(width, height, depth, colour, interlace):
    """The EXACT inflated size the IHDR geometry implies, or `None` if unknown.

    One filter byte per scanline plus the packed pixels, which is the whole of
    the PNG spec's raster layout. `None` means this module does not know the
    layout (a colour type or bit depth outside the spec's table, or an interlace
    method that is not 0 or 1) — and `None` is NOT a pass: the caller refuses it
    by name rather than waving it through.
    """
    channels = PNG_CHANNELS.get(colour)
    if channels is None or depth not in (1, 2, 4, 8, 16):
        return None
    if (colour in (2, 4, 6) and depth not in (8, 16)) or (
            colour == 3 and depth == 16):
        return None

    def scanlines(pass_width, pass_height):
        if pass_width <= 0 or pass_height <= 0:
            return 0
        return pass_height * (1 + (pass_width * channels * depth + 7) // 8)

    if interlace == 0:
        return scanlines(width, height)
    if interlace != 1:
        return None
    return sum(scanlines((width - x0 + xs - 1) // xs, (height - y0 + ys - 1) // ys)
               for x0, y0, xs, ys in PNG_ADAM7)


def picture_is_whole(path):
    """`(problem, verified)` — WHY the file is not a whole picture, and the
    geometry that its own PIXEL DATA proves rather than merely declares.

    `problem` is `None` when the file carries a complete image, else the
    sentence saying what is wrong with it. `verified` is `(width, height)` ONLY
    where this module has DECODED the picture and the pixels agree with the
    header; it is `None` wherever the guarantee is structural, and the caller
    must then say so rather than present a claim as a measurement.

    ⚠ WHICH FORMATS GET WHICH GUARANTEE, STATED HERE BECAUSE A SILENT WEAKER
    GUARANTEE IS THE DEFECT:

      * **PNG — DECODED.** Every `IDAT` payload is concatenated and INFLATED,
        and the inflated length must equal `height x (1 + width x channels)`
        exactly, for the geometry the IHDR declares (Adam7 summed across its
        seven passes when interlaced). A stream that inflates short, long, or
        not at all is refused, and a geometry too large to inflate is refused
        rather than passed. `verified` is returned.
      * **JPEG — STRUCTURAL ONLY.** SOI, a frame header, a start-of-scan with
        entropy-coded bytes behind it, and EOI at the very end. The scan data is
        NOT Huffman-decoded and its length has no fixed relation to the frame
        geometry, so a JPEG's dimensions remain a CLAIM. `verified` is `None`.
      * **GIF — STRUCTURAL ONLY.** Header, a non-zero logical screen, at least
        one image descriptor, and the trailer. The LZW stream is not decoded.
        `verified` is `None`.
      * **WEBP — STRUCTURAL ONLY.** A RIFF length inside the file and a known
        frame chunk. The VP8/VP8L bitstream is not decoded. `verified` is
        `None`.

    ⚠ S476 FIX ROUND 1 (D4) — A HEADER IS NOT A PICTURE. `head -c 60 board.png`
    keeps the signature and the IHDR, so `image_size` measures it 1280x800 and
    this channel recorded and embedded 60 bytes as a measured desk screenshot
    while macOS's own decoder refused it. AND IT IS AN ACCIDENT BEFORE IT IS AN
    ATTACK: a capture killed mid-write produces exactly this file.

    ⚠ S476 FIX ROUND 2 (F1) — AND A COMPLETE CHUNK TABLE IS NOT A PICTURE
    EITHER. Round 1 asked only *does an `IDAT` appear* and *is there an `IEND`*,
    which nine appended bytes satisfy: a 60-byte header plus `IDAT`/`IEND` was
    ACCEPTED and rendered `desk measured 1280x800`. Worse, a 69-byte file whose
    `IDAT` is a VALID zlib stream of 64 bytes passed the standup's own decoder
    too and was base64-embedded with no tell on either surface. Asking whether
    the bytes INFLATE TO THE GEOMETRY is the difference between a chunk table
    and a picture, and it is the only question that cannot be answered by
    appending nine bytes.

    It is deliberately NOT folded into `image_size`, which the CHUNK gate shares
    and which must keep refusing nothing (S473). This runs only where refusing
    stalls no work.
    """
    blob = Path(path).read_bytes()
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        if len(blob) < 33 or blob[12:16] != b"IHDR":
            return ("it claims to be a PNG and carries no readable IHDR", None)
        width = int.from_bytes(blob[16:20], "big")
        height = int.from_bytes(blob[20:24], "big")
        depth, colour, _compression, _filter, interlace = blob[24:29]
        want = png_raster_bytes(width, height, depth, colour, interlace)
        if want is None:
            return (f"its IHDR declares a PNG layout this module cannot verify "
                    f"(bit depth {depth}, colour type {colour}, interlace "
                    f"{interlace}), so its pixels cannot be checked against its "
                    "geometry", None)
        if want > PICTURE_MAX_RASTER:
            return (f"its IHDR claims {width}x{height}, whose raster would be "
                    f"{want} bytes — beyond the {PICTURE_MAX_RASTER}-byte ceiling "
                    "this module will inflate to verify it. A geometry too large "
                    "to check is not a geometry this channel will report as "
                    "measured", None)
        offset, compressed, carries_data = 8, bytearray(), False
        while offset + 12 <= len(blob):
            end = offset + 12 + int.from_bytes(blob[offset:offset + 4], "big")
            kind = blob[offset + 4:offset + 8]
            if end > len(blob):
                return ("its PNG chunk table runs off the end of the file", None)
            if kind == b"IDAT":
                carries_data = True
                compressed.extend(blob[offset + 8:end - 4])
            if kind == b"IEND":
                if not carries_data:
                    return ("it carries no PNG image data at all", None)
                try:
                    engine = zlib.decompressobj()
                    raster = engine.decompress(bytes(compressed), want + 1)
                except zlib.error as error:
                    return (f"its PNG image data is not a readable compressed "
                            f"stream ({error}) — the chunk table is complete and "
                            "there is no picture behind it", None)
                if engine.unconsumed_tail or not engine.eof:
                    return (f"its PNG image data inflates to MORE than the "
                            f"{want} bytes its {width}x{height} header implies — "
                            "the pixels and the geometry are different pictures",
                            None)
                if len(raster) != want:
                    return (f"its PNG image data inflates to {len(raster)} bytes "
                            f"and its {width}x{height} header implies {want} — "
                            "the header is a claim the pixels do not support, "
                            "which is what a truncated or hand-built file looks "
                            "like", None)
                return (None, (width, height))
            offset = end
        return ("it has no PNG IEND chunk — the file stops before the picture "
                "does, which is what a capture killed mid-write leaves behind",
                None)
    if blob.startswith(b"\xff\xd8"):
        # STRUCTURAL. The scan must exist and carry bytes; its length tells us
        # nothing about the frame geometry, which therefore stays a claim.
        if not blob.endswith(b"\xff\xd9"):
            return ("it has no JPEG end-of-image marker — the file is truncated",
                    None)
        scan = blob.find(b"\xff\xda")
        if scan < 0:
            return ("it has no JPEG start-of-scan marker — there is a header and "
                    "no picture behind it", None)
        if len(blob) - scan < 16:
            return ("its JPEG scan carries no entropy-coded data — the markers "
                    "are there and the picture is not", None)
        return (None, None)
    if blob[:6] in (b"GIF87a", b"GIF89a"):
        # STRUCTURAL, for the same reason: the LZW stream is not decoded here.
        if not blob.endswith(b"\x3b"):
            return ("it has no GIF trailer — the file is truncated", None)
        if b"\x2c" not in blob[13:]:
            return ("it carries no GIF image descriptor — there is a screen "
                    "declaration and no image in it", None)
        return (None, None)
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP":
        # STRUCTURAL: the VP8 bitstream is not decoded here.
        if int.from_bytes(blob[4:8], "little") + 8 > len(blob):
            return ("its RIFF length is longer than the file — it is truncated",
                    None)
        if blob[12:16] not in (b"VP8 ", b"VP8L", b"VP8X"):
            return ("it is a RIFF/WEBP container with no VP8 frame chunk in it",
                    None)
        return (None, None)
    return (None, None)


# ⚠ S476 FIX ROUND 2 (F3) — A CHUNK ID IS A LOOKUP, NOT A MATTER OF WORDING.
# The drop rule is `not steps and not measured`, so a hand-written row with NO
# FILES AT ALL and a well-formed invented step list renders — and what it then
# claimed on the captain's page was `obs-1 — opened chunk M0 — every done-line
# clause of mission m-core`, beside the sentence "all 7 done-line clauses PASS
# and the merge is safe to take". The NOT_A_VERDICT frame renders next to it on
# both surfaces and refereeing the prose would be Number One — but naming a
# CHUNK THIS RUN DOES NOT HAVE is a structural falsehood, checkable against the
# run's own record, and that part is not a matter of wording.
#
# ⚠ WHAT THIS DOES NOT COVER, SAID PLAINLY: a chunk id has the factory's own
# fixed shape (`M` + digits) and can be looked up. A MISSION id has no fixed
# shape, so an invented `mission m-core` in the prose is NOT detected here —
# there is nothing to match it against. The frame is still the answer to that.
CHUNK_TOKEN = re.compile(r"\bM\d+\b")


def run_chunk_units(root):
    """The chunk ids THIS RUN's own record contains, or `None` if unknowable.

    `None` is not an empty set: a run root with no readable `autopilot.json` has
    no chunk ids to check against, and treating that as "every chunk is
    invented" would mark every honest observation in a run this module cannot
    read. Absence of the record is not evidence of a falsehood.
    """
    try:
        run = read_object(Path(root) / "autopilot.json")
    except (OSError, ValueError):
        return None
    if not isinstance(run, dict):
        return None
    scope = run.get("scope")
    missions = run.get("missions")
    units = set()
    if isinstance(scope, list):
        units.update(str(unit) for unit in scope if isinstance(unit, str))
    if isinstance(missions, dict):
        units.update(str(unit) for unit in missions if isinstance(unit, str))
    return units or None


def chunks_not_in_this_run(target, root):
    """The chunk ids `opened` names that this run's record does not contain."""
    units = run_chunk_units(root)
    if units is None:
        return []
    named = CHUNK_TOKEN.findall(target or "")
    return sorted({token for token in named if token not in units})


def check_observation_shot(shot, index, where, base):
    """One piece of ORCHESTRATOR evidence. MEASURED, and the claim is checked.

    S481 — THE FLOOR LIVES HERE NOW, AND THAT IS THE WHOLE POINT OF THE SPLIT.
    `measure_screenshot` used to carry it for both channels and REFUSED a chunk's
    shot that named no file, named a file that is not there, named an empty one
    or carried no observation. A chunk's gate can stall a run, so for that
    channel every one of those is now a RECORDED fact. THIS CHANNEL STALLS
    NOTHING — it gates no clause, no merge waits on it, and refusing to record an
    observation cannot stop any work — so a channel with no power to stall can
    afford to MEASURE rather than trust, and this one does. Two things are then
    added on top of the floor:

      * THE DIMENSIONS MUST BE READABLE. A chunk's shot whose header will not
        parse is recorded as unmeasured (S473, deliberately — a screen recording
        or a captured response is still something he can look at, and a gate
        that threw it out would be choosing his form for him). Here there is no
        work to stall, and "a screenshot is an IMAGE whose pixel dimensions are
        read off the file" is the whole shape this channel is checked on.
      * A DECLARATION MUST SURVIVE THE FILE. `width`/`height` are the
        orchestrator's own statement about what it captured. Stating 1280x800
        and citing a 390x844 file is a FALSE CLAIM, not a different form, and
        refusing it is not Number One: the statement is optional, and an
        undeclared shot is measured and recorded without complaint.
    """
    row = measure_screenshot(
        shot, index, {"id": where, "where": f"{where} picture {index}"}, (), base)
    # THE FLOOR, REFUSED HERE AND RECORDED THERE. Same facts, same words; the
    # difference is only which channel may act on them.
    if row.get("unavailable"):
        raise Refused(
            f"{where} screenshot {index}: {row['unavailable']}. AN OBSERVATION "
            "WITH NO EVIDENCE IS A RED, NOT A PASS — cite the picture itself.")
    if row.get("unread"):
        raise Refused(
            f"{where} screenshot {index}: {row['path']} needs an observation. A "
            "SCREENSHOT IS LOOKED AT, NOT MERELY PRODUCED — a file nobody read "
            "proves a renderer ran, not that anything holds.")
    if "measured" not in row:
        raise Refused(
            f"{where} screenshot {index}: {row['path']} is cited as a picture and "
            "ITS DIMENSIONS CANNOT BE READ OFF THE FILE "
            f"({row.get('dimensions')}). An orchestrator observation records a "
            "picture as an IMAGE whose size this module measures, never a path "
            "and never a sentence; this channel gates nothing, so refusing it "
            "stalls no work. Cite the image itself.")
    want = {key: shot.get(key) for key in ("width", "height")}
    if not row.get("measured"):
        return row
    broken, verified = picture_is_whole(row["path"])
    if broken is not None:
        raise Refused(
            f"{where} screenshot {index}: {row['path']} measures "
            f"{row['measured']['width']}x{row['measured']['height']} OUT OF ITS "
            f"HEADER AND IS NOT A WHOLE PICTURE — {broken}. A header is not a "
            "screenshot: reporting those bytes as a measured picture of the "
            "product would be reporting a size nothing was ever drawn at. "
            "Re-take the capture.")
    # ⚠ S476 FIX ROUND 2 (F1) — THE FLOOR IS APPLIED TO THE VERIFIED GEOMETRY.
    # Round 1 measured the shortest edge off the numbers in the IHDR, which is
    # the very thing a hand-built file forges, so a 69-byte "1280x800" walked
    # straight through a 200px floor. Where `picture_is_whole` DECODED the
    # picture (PNG), the geometry its pixels prove is what the floor is applied
    # to; where the guarantee is only structural, the record says so out loud
    # beside the figure rather than presenting a claim as a measurement.
    if verified is not None:
        row["measured"]["width"], row["measured"]["height"] = verified
        row["measured"]["geometry"] = "decoded"
    else:
        row["measured"]["geometry"] = (
            "claimed (read out of the file's own header; this format gets a "
            "structural wholeness check, not a decoded one)")
    edge = min(row["measured"]["width"], row["measured"]["height"])
    if edge < OBSERVATION_MIN_EDGE:
        raise Refused(
            f"{where} screenshot {index}: {row['path']} measures "
            f"{row['measured']['width']}x{row['measured']['height']} — its "
            f"shortest edge is {edge}px and A SINGLE PIXEL IS NOT A SCREENSHOT "
            f"OF A PRODUCT. A picture recorded here must be at least "
            f"{OBSERVATION_MIN_EDGE}px on its shortest edge. This is a check on "
            "the SHAPE of the artefact and says nothing about what it depicts.")
    if want["width"] is None and want["height"] is None:
        row["measured"]["declared"] = None
        row["measured"]["matchesDeclared"] = None
        return row
    if type(want["width"]) is not int or type(want["height"]) is not int:
        raise Refused(
            f"{where} screenshot {index}: `width` and `height` are the size you "
            f"say you captured and must be whole numbers; got {want!r}. Leave "
            "both out and the file is simply measured.")
    row["measured"]["declared"] = f"{want['width']}x{want['height']}"
    got = f"{row['measured']['width']}x{row['measured']['height']}"
    row["measured"]["matchesDeclared"] = (got == row["measured"]["declared"])
    if not row["measured"]["matchesDeclared"]:
        raise Refused(
            f"{where} screenshot {index}: declared {row['measured']['declared']} "
            f"and the file measures {got} — {row['path']}. A DECLARATION THE FILE "
            "CONTRADICTS IS A FALSE CLAIM, not a different form of evidence. "
            "Either cite the shot you declared, or leave `width`/`height` out and "
            "let the file be measured.")
    return row


def check_observation_steps(rows, obs_id, target):
    """The driven sequence, under `check_actions`' own rules, keyed to the look.

    `check_actions` demands every step NAME the thing it exercised, because a
    run of steps floating free of any claim is a transcript and a transcript is
    the self-report this row refuses. An observation is that claim here, and its
    id is minted by this module — so an absent `clause` is filled in with the id
    rather than demanded of a writer who cannot know it yet. A step that names a
    DIFFERENT thing is still refused, unchanged.

    ⚠ S476 FIX ROUND 1 (D5) — AND IT SAYS "OBSERVATION", NOT "CLAUSE". Four
    messages read out of `check_actions` called `obs-6` a clause; one promised a
    cold ECH that its clause would be "proven" (flatly contradicting this
    channel's own "it satisfies no clause") and one told it every step must name
    the clause it exercised, whose natural fix is to name a real done-line
    clause — precisely what the next line refuses. The RULES are unchanged and
    still one implementation; only the noun is this caller's.
    """
    if isinstance(rows, list):
        rows = [dict(row, clause=obs_id)
                if isinstance(row, dict) and row.get("clause") is None else row
                for row in rows]
    return check_actions(rows, {
        "id": obs_id, "text": target,
        "stepPrefix": f"observation {obs_id}", "stepWord": "step",
        "noSequence": (f"observation {obs_id}: no action sequence. An "
                       "observation is made by DRIVING the product, and the "
                       "sequence that was driven is recorded as data or it did "
                       "not happen. It proves no clause either way."),
        "keyedNote": (f"{obs_id!r} is an id THIS MODULE MINTED for this "
                      "observation — it is not a done-line clause and naming a "
                      "real clause here is refused, because an observation "
                      "satisfies none. Leave `clause` out and it is filled in.")})

def check_observation(payload, obs_id, base):
    """One orchestrator observation, measured against disk. Raises `Refused`."""
    if not isinstance(payload, dict):
        raise Refused("an observation must be an object with `opened`, `actions` "
                      "and `screenshots`.")
    target = payload.get("opened")
    if not isinstance(target, str) or not target.strip():
        raise Refused(
            f"{obs_id} MUST NAME WHAT WAS OPENED — the URL, the command, the "
            "screen. An observation that does not say what it looked at cannot "
            "be checked against anything, and an unverifiable look is the "
            "self-report this row exists to refuse.")
    target = target.strip()
    strangers = chunks_not_in_this_run(target, Path(base).parent)
    if strangers:
        raise Refused(
            f"{obs_id} says it opened {', '.join(strangers)} and THIS RUN'S "
            f"RECORD HAS NO SUCH CHUNK — its scope is "
            f"{sorted(run_chunk_units(Path(base).parent) or [])}. Naming a chunk "
            "that is not in this run is a structural falsehood, not a turn of "
            "phrase: a reader cannot tell it from a look at a chunk that really "
            "exists. Say what you actually opened.")
    shots = payload.get("screenshots") or []
    if not isinstance(shots, list):
        raise Refused(f"{obs_id}: screenshots must be a list.")
    looked = [check_observation_shot(shot, index, obs_id, base)
              for index, shot in enumerate(shots, 1)]
    actions = (check_observation_steps(payload["actions"], obs_id, target)
               if payload.get("actions") else [])
    # ⚠ THE ROW'S DEFINING RULE, AND THE ONE REFUSAL HERE THAT IS NOT
    # NEGOTIABLE. Driven actions OR a measured picture — either is evidence, and
    # demanding a picture of an orchestrator that read 81 gridcells out of the
    # DOM would be the pixel gate S473 removed, re-grown in a new place. Neither
    # is a SENTENCE, and a sentence is what 52.8% of incomplete agent runs
    # offered while explicitly claiming completion.
    if not actions and not looked:
        raise Refused(
            f"{obs_id} records no driven action and no measured picture — "
            f"{target!r}. AN OBSERVATION WITH NO EVIDENCE IS A RED, NOT A PASS. "
            "Record the sequence you drove (each step with what you expected and "
            "what you observed) or a picture this module can measure. A note "
            "saying it worked is the self-report, not the look.")
    row = {"id": obs_id, "by": OBSERVER, "opened": target,
           "actions": actions, "screenshots": looked}
    note = payload.get("note")
    if isinstance(note, str) and note.strip():
        # H8 — A TEXT BUDGET, BECAUSE THERE WAS ONLY A PICTURE ONE. Fifty
        # 1000-character blocks reached the published page whole. A note says
        # what was looked at; a transcript belongs in the driven steps, which
        # are data and are checked.
        if len(note.strip()) > OBSERVATION_NOTE_CHARS:
            raise Refused(
                f"{obs_id}: the note is {len(note.strip())} characters and the "
                f"budget is {OBSERVATION_NOTE_CHARS}. There is a 4 MiB budget on "
                "the pictures and this is the one on the words. Say what you "
                "looked at; the sequence you drove is recorded as DATA in "
                "`actions`, where it is checked.")
        row["note"] = note.strip()
    return row


def observe(root, payload):
    """RECORD one orchestrator observation at the RUN root. Returns the row.

    INFER-VS-RECORD: `at` is written HERE, by the producer, off the same
    `stamp()` clock every other reading in this run is taken against — not
    worked out later from a file's mtime by a reader. The id is minted from the
    rows already on disk for the same reason.

    ⚠ S476 FIX ROUND 1 — THE WRITE IS PINNED TO THE RUN ROOT. `observe
    missions/<id> …` was ACCEPTED and wrote `missions/<id>/live-check/
    observations.json`, inert only because no reader looks there. "Inert because
    nobody reads it" is the weakest guarantee in the factory: the next reader
    added makes it a mission's own record claiming an orchestrator's look, which
    is the one mistake this channel must not make. A root inside a `missions`
    tree is now refused by name.
    """
    root = Path(root)
    if "missions" in Path(os.path.abspath(root)).parts:
        raise Refused(
            f"{root} is inside a `missions` tree. AN ORCHESTRATOR OBSERVATION IS "
            "RECORDED AT THE RUN ROOT, never under a Mission: "
            "`missions/<id>/live-check/` is where a CHUNK records that it proved "
            "its done-line at its gate, and an observation written there would "
            "read as a gate that was never reached. Pass the run root (the "
            "`.git/lcars` directory).")
    path = root / OBSERVATIONS
    path.parent.mkdir(parents=True, exist_ok=True)
    book = read_object(path)
    rows = book.get("observations")
    rows = rows if isinstance(rows, list) else []
    row = check_observation(payload, f"obs-{len(rows) + 1}", path.parent)
    row["at"] = stamp()
    rows.append(row)
    write_object(path, {"observations": rows})
    return row


# ===========================================================================
# S476 FIX ROUND 1 — THE READERS RE-MEASURE. THE WRITER'S WORD IS NOT EVIDENCE.
# ===========================================================================
# THE CORE DEFECT THE ADVERSARY BROKE THE CHANNEL ON, in one sentence: THE
# VALIDATOR WAS AT THE WRITE DOOR AND THE READERS RE-CHECKED NOTHING. Hand-write
# `live-check/observations.json`, never call `observe`, and EVERY REFUSAL ABOVE
# IS VOID. Measured on the real surfaces: 50 rows citing 50 files that have
# never existed rendered as "50 action(s) driven and 50 picture(s) measured";
# a row with no evidence at all rendered beside the note "I validated the whole
# product and it all worked" — the exact sentence this row exists to refuse,
# counted as an observation on the captain's published page; `{"by": "captain"}`
# rendered "the captain reviewed this himself and signed it off"; and a GENUINE
# 1280x800 shot recorded through the real door, then swapped for a text file or
# deleted outright, still rendered "desk measured 1280x800".
#
# ⚠ AND THE CURE WAS ALREADY IN THIS FILE, FOR THE OTHER CHANNEL. `reverify`
# below: *"IT TRUSTS NOTHING THE RECORD SAYS ABOUT ITSELF except which files it
# cited."* That is the S473 defect's cure, and S476 re-grew the defect in a new
# place — the only component that ever asked whether the evidence existed was
# the one that had just written it down.
#
# ⚠ WHY REFUSING AT READ TIME IS SAFE HERE, in this channel's own words: THE
# CHANNEL GATES NOTHING, SO A READER THAT REFUSES A ROW STALLS NOTHING. The same
# argument that lets the write door MEASURE rather than trust lets every reader
# do it again.
#
# ⚠ ABSENT STAYS ABSENT; INVALID BECOMES DROPPED OR MARKED. The renderers' own
# leniency rationale — *"an empty block would read as 'nothing was found', which
# is a claim; absence is the truth"* — argues for rendering NOTHING on a bad
# record. It never argued for rendering a fabrication as a measured picture.
# A missing, empty or corrupt file still returns `[]` and renders nothing.
#
# ⚠ ONE IMPLEMENTATION, TWO READERS. `standup.py` and `ech.sh report` both call
# THIS function, for the reason `clause_evidence` is called by three components:
# two copies of a rule is how two surfaces start disagreeing, and a second
# checker that was fractionally more generous would be the hole.
def revalidate_observation(row, index, base):
    """ONE recorded row, re-measured against disk NOW. `None` if it must be dropped.

    WHAT IS RE-DERIVED AND NEVER BELIEVED:
      * `id` — minted from the row's POSITION, so `{"id": "M0 done-line"}`
        cannot make a reader's prose name a chunk;
      * `by`  — forced to `OBSERVER`, so `{"by": "captain"}` cannot make a page
        say the captain reviewed it himself and signed it off.

    WHAT IS RE-MEASURED: every cited picture, through `check_observation_shot` —
    the SAME function the write door calls. The recorded `measured` block is fed
    back in as the DECLARATION, so a file that has been swapped, truncated,
    shrunk or deleted since it was recorded now contradicts the record and is
    marked unavailable rather than reported as a measured picture.

    WHAT IS RE-CHECKED: the step sequence, through `check_observation_steps` —
    contiguous 1..n, every step keyed to this observation and saying what was
    expected and what was observed.

    WHAT CANNOT BE RE-DERIVED, AND IS THEREFORE NOT TRUSTED AS A MEASUREMENT:
    `at`. It is the producer's own clock reading and no reader can check it, so
    every surface renders it as what the RECORD SAYS, never as a measured fact.
    """
    if not isinstance(row, dict):
        return None
    target = row.get("opened")
    if not isinstance(target, str) or not target.strip():
        return None
    obs_id = f"obs-{index}"
    problems = []
    # ⚠ S476 FIX ROUND 2 (F3) — AND THE READER ASKS IT AGAIN, because the write
    # door is the one thing a hand-written record never went through. A row is
    # not dropped for this: it may carry real driven steps and a real picture,
    # and the falsehood is in what it says it opened. It is MARKED, which puts
    # it under the re-measurement heading on both surfaces.
    for stranger in chunks_not_in_this_run(target.strip(), Path(base).parent):
        problems.append(
            f"it says it opened {stranger} and THIS RUN'S RECORD HAS NO SUCH "
            "CHUNK — whatever was opened, it was not that")
    try:
        steps = (check_observation_steps(row.get("actions"), obs_id, target.strip())
                 if row.get("actions") else [])
    except Refused as error:
        steps, _ = [], problems.append(
            f"the recorded action sequence no longer stands up: {error}")
    shots = []
    for position, shot in enumerate(row.get("screenshots") or [], 1):
        if not isinstance(shot, dict):
            problems.append(f"picture {position} is not a record at all and was dropped")
            continue
        claim = shot.get("measured") if isinstance(shot.get("measured"), dict) else {}
        try:
            fresh = check_observation_shot(
                {"path": shot.get("path"), "viewport": shot.get("viewport"),
                 "observation": shot.get("observation"),
                 "width": claim.get("width"), "height": claim.get("height")},
                position, obs_id, base)
        except Refused as error:
            problems.append(str(error))
            shots.append({"viewport": shot.get("viewport"),
                          "path": shot.get("path") if isinstance(shot.get("path"), str) else "",
                          "observation": shot.get("observation"),
                          "unavailable": str(error)})
            continue
        shots.append(fresh)
    measured = [shot for shot in shots if not shot.get("unavailable")]
    # ⚠ THE ROW'S DEFINING RULE, RE-APPLIED BY THE READER. An observation with
    # no driven action and no measured picture is a RED, NOT A PASS — and after
    # re-measurement a hand-written fabrication has neither, so it is not
    # rendered at all. It is DROPPED and not marked, because a marked row is
    # still a row: the captain's page would carry an id, a sentence and a
    # headline count for a look that never happened.
    if not steps and not measured:
        return None
    note = row.get("note") if isinstance(row.get("note"), str) else None
    if note is not None and len(note) > OBSERVATION_NOTE_CHARS:
        note = (note[:OBSERVATION_NOTE_CHARS]
                + f" […truncated at the {OBSERVATION_NOTE_CHARS}-character note budget]")
        problems.append("the note was over the note budget and was truncated")
    out = {"id": obs_id, "by": OBSERVER, "opened": target.strip(),
           "at": row.get("at") if isinstance(row.get("at"), str) else None,
           "actions": steps, "screenshots": shots,
           "notAVerdict": NOT_A_VERDICT}
    if note:
        out["note"] = note
    if problems:
        out["problems"] = problems
    return out


def revalidate_observations(root):
    """Every recorded observation, RE-MEASURED. `[]` when there is nothing good."""
    root = Path(root)
    path = root / OBSERVATIONS
    if not path.is_file():
        return []
    try:
        book = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    rows = book.get("observations") if isinstance(book, dict) else None
    if not isinstance(rows, list):
        return []
    out = []
    for index, row in enumerate(rows, 1):
        try:
            fresh = revalidate_observation(row, index, path.parent)
        except (OSError, ValueError, TypeError, KeyError):
            fresh = None
        if fresh is not None:
            out.append(fresh)
    return out


# S481 — `reverify` IS GONE. It re-ran the whole per-clause gate from `policy`
# and `reconcile` and RAISED, so a recorded pass whose artefacts had changed was
# refused a merge. The refusing half is what this session removed.
#
# ===========================================================================
# S481 FIX ROUND 1 (D5) — A STALE GREEN IS A DIFFERENT THING FROM NO RECORD
# ===========================================================================
# WHAT WAS DELETED WITHOUT AUTHORISATION, AND WHY IT COMES BACK. `recheck` went
# with `reverify`, and it is named in NEITHER the charter NOR the session filing.
# MEASURED A/B, an honest evidenced pass staged in both trees and its screenshots
# then deleted with nothing else touched: HEAD answered rc=1 "THE RECORDED PASS
# FOR m-mine NO LONGER STANDS UP … the evidence behind it has changed or gone
# since it was written"; the working tree answered rc=0 and said nothing.
#
# THE CAPTAIN'S RULING WAS ABOUT NOT BLOCKING AN ABSENT RECORD. It was never
# about believing a CONTRADICTED one, and the two are different acts — exactly
# the line `verify` itself already draws, where omission is recorded and a
# provable falsehood is still refused. A recorded pass whose evidence has since
# vanished is a STALE GREEN.
#
# ⚠ SO THIS MEASURES AND REPORTS, AND IT REFUSES NOTHING. It returns what it
# found and leaves the deciding to the caller; `ech.sh:cmd_policy` SAYS it on the
# merge call and still answers its ACTION. Visibility instead of refusal, which
# is this session's own shape. Nothing here raises except `NoDoneLine`, which is
# "there is no question" rather than "the answer is missing".

def recheck(run, mission, evdir):
    """Re-measure the artefacts a recorded verdict cites. REPORTS; refuses nothing.

    A recorded verdict is a record of a PAST check (S353's rule, one block over
    in `ech.sh`), and a teardown that cleans its own tmp directory between the
    gate and the merge call voids every artefact while the merge proceeds. So the
    files are read again HERE, by a different component from the one that wrote
    the record, and whatever has changed or gone is NAMED.
    """
    line = done_line(run)
    path = Path(evdir) / RECORD
    summary = {"mission": mission, "record": str(path), "gone": [],
                "screenshots": 0, "clauses": 0, "recheckedAt": stamp()}
    if not path.is_file():
        # NOT A FINDING. An absent record is the state this session made
        # reachable on purpose, and `nobody_checked_say` is the surface that
        # names it. Calling it a stale green here would re-create the refusal.
        summary["noRecord"] = True
        return summary
    try:
        record = read_object(path)
    except (OSError, ValueError) as error:
        summary["noRecord"] = True
        summary["unreadable"] = str(error)
        return summary
    summary["verdict"] = record.get("verdict")
    recorded = record.get("doneLine") or {}
    if recorded.get("digest") and recorded["digest"] != line["digest"]:
        summary["gone"].append(
            f"the done-line itself was edited after this record was written "
            f"(recorded {recorded['digest']}, the work order now digests to "
            f"{line['digest']})")
    rows = record.get("clauses")
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        summary["clauses"] += 1
        cid = row.get("id")
        for shot in row.get("screenshots") or []:
            if not isinstance(shot, dict):
                continue
            # A SHOT THE RECORD ITSELF MARKED UNAVAILABLE IS NOT NEWS. It was
            # already recorded as thin and already rendered as thin; reporting
            # it again at the merge call would be an alarm about nothing new.
            if shot.get("unavailable"):
                continue
            raw = shot.get("path")
            if not isinstance(raw, str) or not raw.strip():
                continue
            summary["screenshots"] += 1
            shot_path = Path(raw)
            if not shot_path.is_absolute():
                shot_path = Path(evdir) / shot_path
            name = shot_path.name
            if not shot_path.is_file():
                summary["gone"].append(f"clause {cid}: {name} is no longer a file "
                                       f"({shot_path})")
                continue
            if shot_path.stat().st_size == 0:
                summary["gone"].append(f"clause {cid}: {name} is now empty")
                continue
            try:
                width, height, _ = image_size(shot_path)
            except Unreadable as error:
                summary["gone"].append(f"clause {cid}: {name} no longer reads as an "
                                       f"image — {error}")
                continue
            measured = shot.get("measured") or {}
            if (type(measured.get("width")) is int
                    and type(measured.get("height")) is int
                    and (measured["width"], measured["height"]) != (width, height)):
                summary["gone"].append(
                    f"clause {cid}: {name} measured "
                    f"{measured['width']}x{measured['height']} when the record was "
                    f"written and measures {width}x{height} now")
        routing = row.get("routing")
        if isinstance(routing, dict) and isinstance(routing.get("evidence"), str) \
                and routing["evidence"].strip():
            found = Path(routing["evidence"])
            if not found.is_absolute():
                found = Path(evdir) / found
            if not found.is_file():
                summary["gone"].append(
                    f"clause {cid}: the finding routed down {routing.get('channel')} "
                    f"cites {found.name}, which is no longer a file")
    return summary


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

def seed_clause(clause):
    """One empty clause row. S481: NOTHING IS PRE-SEEDED AND NOTHING IS OWED.

    S479 pre-seeded `owned: false` with the work order's declared owner as its
    receipt, so a chunk Mission would not be judged against the whole product's
    done-line. S473 pre-seeded `visualSurface` and its receipt so a clause with
    no UI had a declared way out. BOTH EXISTED BECAUSE A PASS WAS REFUSED
    WITHOUT THEM. Nothing refuses now, so the row carries exactly what a look
    fills in and nothing a seat has to answer around.

    A VERDICT IS STILL NEVER PRE-FILLED. A record that answered its own question
    would make every reading of it vacuous, and the whole remaining value of
    this file is that the report can say which clauses nobody reached.
    """
    return {**clause, "verdict": None, "screenshots": [], "actions": [],
            "routing": None, "reason": ""}


def prepare(run, mission, evdir, branch=None, stage=None):
    """Write the empty per-clause record the look will fill in.

    PREPARED, NOT INFERRED, exactly as `live-check` already prepares its
    target/control pairs: the clause ids, their digests and the suggested
    viewports are written down BEFORE anybody looks, so what a reader compares
    later is a filled record against a stated question rather than whatever
    shape turned up.
    """
    line = done_line(run)
    views, source = viewports(run)
    pictures = pictures_required(run)
    record = {
        "mission": mission, "branch": branch, "stage": stage,
        "doneLine": {k: line[k] for k in ("text", "source", "digest")},
        # ⚰ `pictures` is seeded here and READ BACK BY NOTHING (dead since S481,
        # 2026-12-28). Kept only because ~60 assertions across 20 test files
        # reference it, twelve of them Number One's own `lcars-xo-*` suites.
        # ⛔ Do not give it a job: that is how S464 became a mandatory gate.
        "pictures": pictures, "viewports": views, "viewportsSource": source,
        "preparedAt": stamp(),
        "clauses": [seed_clause(clause) for clause in line["clauses"]],
    }
    path = Path(evdir) / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    write_object(path, record)
    return record


def verify(run, mission, evdir, verdict, *, repo=None, missions=None,
           branch=None, stage=None, main=None, git="git"):
    """RECORD what a look found. Returns `(record, warnings)`.

    S481 — THIS IS NO LONGER A GATE, AND THAT IS THE WHOLE SESSION.

    WHAT IT WAS. S464 made it the place a chunk was REFUSED: a clause with no
    verdict, a verdict with no screenshot, a screenshot of the wrong dimensions,
    a record whose digest no longer matched — each a named red, and `pass` was
    the only verdict that could reach a merge, so the full refusal sat on it.
    S473 added a per-clause `visualSurface` declaration to get out of it, S477 a
    per-clause `owned` declaration, S478 a fourth verdict token, S479 a
    clause->chunk mapping and a second `owns-none` route.

    WHY IT IS GONE, in the captain's own words, 2026-12-28: *"The issue wasn't
    that when it checked it wasn't thoroughly checking it and finding bugs and
    filing them. It forgot."* The ECH drove an empty repo with no test system,
    pure logic and a live API before this file existed at all. A mandatory
    certification record cures FABRICATION; the fault is OMISSION. And it could
    not be satisfied unattended: there is no recorder verb, so an agent had to
    hand-author the record certifying its own work.

    SO EVERY ABSENCE IS A WARNING AND A RECORDED FACT. A missing record, a
    half-filled record, a clause nobody reached, a cited file that has gone, a
    clause with nothing to look at: each is NAMED in `warnings` and written into
    `exercised` so the readout and the standup can say it. None of them refuses.

    WHAT STILL REFUSES, AND ONLY THIS: a record that states something this
    module can prove FALSE. An unknown verdict token, a clause row the done-line
    does not contain, a clause id recorded twice, and — the captain's own
    routing rule — a finding routed down a channel its landed state contradicts.
    Recording a falsehood is a different act from omitting a record, and only the
    first is still refused.
    """
    if verdict not in OVERALL_VERDICTS:
        raise Refused(f"verdict must be pass or bugs; got {verdict!r}.")
    # THE QUESTION BEFORE THE ANSWER. `done_line` raises NoDoneLine when the
    # work order states no done-line, and that fact outranks whether a record
    # exists: on a run with no done-line there is nothing a record could be an
    # answer to, and reporting "no per-clause record" would send a seat off to
    # prepare one that can never be prepared.
    line = done_line(run)
    base = Path(evdir)
    path = base / RECORD
    warnings = []
    if not path.is_file():
        return None, [
            f"NOBODY CHECKED THIS. There is no per-clause record at {path}, so "
            f"`{verdict}` rests on nothing anybody looked at. It is RECORDED as "
            "that and it does not stop a merge — but the report will say nobody "
            "checked this chunk. Check your work the way a human would: run the "
            "thing, hit the endpoint, open the page, and file bugs if you find "
            "them."]
    try:
        record = read_object(path)
    except (OSError, ValueError) as error:
        return None, [f"NOBODY CHECKED THIS, as far as anything can tell: {path} "
                      f"cannot be read ({error}), so there is no record of a look "
                      "behind this verdict."]

    recorded = record.get("doneLine") or {}
    if recorded.get("digest") != line["digest"]:
        warnings.append(
            f"this record was written against a DIFFERENT done-line (recorded "
            f"{recorded.get('digest')!r}, the work order now digests to "
            f"{line['digest']!r}). The evidence answers a question nobody is asking "
            "any more, so read it as evidence for the old one.")
    rows = record.get("clauses")
    if not isinstance(rows, list):
        return None, [f"{path} carries no clause list, so there is no record of a "
                      "look behind this verdict. NOBODY CHECKED THIS."]
    by_id = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise Refused(f"{path} carries a clause row with no id.")
        if row["id"] in by_id:
            raise Refused(f"{path} carries clause {row['id']!r} twice.")
        by_id[row["id"]] = row
    expected = [c["id"] for c in line["clauses"]]
    extra = [i for i in by_id if i not in expected]
    if extra:
        raise Refused(f"the record carries clause(s) {', '.join(sorted(extra))} that "
                      "the done-line does not contain.")
    for clause in line["clauses"]:
        row = by_id.get(clause["id"])
        if row is not None and row.get("digest") != clause["digest"]:
            warnings.append(
                f"clause {clause['id']}: the record holds {row.get('digest')!r} and "
                f"the done-line now digests to {clause['digest']!r} — "
                f"{clause['text']!r}. The clause was edited after the evidence was "
                "gathered, so that evidence is NOT counted for it.")
            del by_id[clause["id"]]

    views = record.get("viewports")
    views = [v for v in views if isinstance(v, dict)] if isinstance(views, list) else []
    pictures = bool(record.get("pictures"))

    # ---- WHAT WAS RECORDED, CLAUSE BY CLAUSE ----
    #
    # ONE PASS, NOT TWO. S464 ran the verdicts first and the artefacts second so
    # that a refusal could name every disagreeing clause before anybody opened a
    # file. With nothing refusing there is nothing to order.
    verdicts, unverified = {}, []
    actions_seen = screenshots_seen = 0
    cited, judged = {}, []
    for clause in line["clauses"]:
        row = by_id.get(clause["id"])
        decided = (row or {}).get("verdict")
        if row is None or decided is None or decided == "":
            unverified.append(clause["id"])
            warnings.append(
                f"clause {clause['id']} has NO VERDICT — {clause['text']!r}. NOBODY "
                "RECORDED LOOKING AT IT, and that is what the report will say.")
            continue
        if decided not in VERDICTS:
            raise Refused(f"clause {clause['id']}: {decided!r} is not a verdict; "
                          f"use one of {VERDICTS}.")
        verdicts[clause["id"]] = decided
        if decided == "blocked":
            if not str(row.get("reason") or "").strip():
                warnings.append(f"clause {clause['id']} is blocked and says why "
                                "nowhere. A blocked clause should name what blocked "
                                "it; nobody can act on an unexplained block.")
            continue
        judged.append(clause["id"])
        actions, shots, notes = clause_record(row, clause, views, base)
        warnings.extend(notes)
        row["actions"] = actions
        actions_seen += len(actions)
        files_cited(cited, clause["id"], shots)
        row["screenshots"] = shots
        screenshots_seen += len(shots)
        if decided == "fail":
            # ⚠ THE ONE RULE THAT STILL REFUSES, AND IT IS THE CAPTAIN'S OWN.
            # The channel is decided by whether the work has landed, NEVER by
            # the agent's preference: still at verify -> a LOGGED BUG that folds
            # into this mission and is retested before anything lands; already
            # merged -> a FRESH BUG MISSION, because there is nothing to fold
            # into. An agent may state a preference; it cannot act on one.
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

    failing = sorted(i for i, v in verdicts.items() if v == "fail")
    blocked = sorted(i for i, v in verdicts.items() if v == "blocked")
    # S481 — A `pass` OVER A FAILING CLAUSE IS NOT REFUSED; IT IS CONTRADICTED
    # OUT LOUD. The refusal was the merge-stopper, and the honest substitute is
    # that the record and every surface that renders it carry the disagreement.
    if verdict == "pass" and (failing or blocked):
        warnings.append(
            "you recorded PASS and the per-clause record does not say pass: "
            + "; ".join(f"{i} = {verdicts[i]}" for i in failing + blocked)
            + ". The record stands as written and the report will show both.")
    if verdict == "pass" and actions_seen == 0 and screenshots_seen == 0:
        warnings.append(
            "NOBODY CHECKED THIS. This pass records no action driven and no evidence "
            "recorded against any clause — silence is not a look. It is recorded and "
            "it does not stop a merge; the report will say nobody checked this chunk.")

    exercised = {
        "clauses": len(line["clauses"]),
        "verdicts": verdicts,
        "unverified": unverified,
        "judged": judged,
        "actions": actions_seen,
        "screenshots": screenshots_seen,
        # BOTH NUMBERS, so "4 screenshots" can never quietly mean one picture
        # shown four times now that the reuse is shown and not refused.
        "distinctFiles": len(cited),
        "files": sorted(cited),
        "viewports": [f"{v['name']} {v['width']}x{v['height']}" for v in views],
        "viewportsSource": record.get("viewportsSource"),
        "pictures": pictures,
        "failing": failing,
        "blocked": blocked,
        # ⚠ THE FIELD EVERY SURFACE READS TO SAY IT PLAINLY. `nobody_checked_say`
        # in `ech.sh`, `ech.sh report`, the standup's own card and the chat card
        # all answer this question, and they answer it off ONE recorded fact
        # rather than each deriving it.
        #
        # ⚠ S481 FIX ROUND 1 (D1) — A RECORDED VERDICT IS NOT A LOOK, AND THAT
        # WAS THE SEVEREST DEFECT IN THE SESSION. It read `not judged and
        # actions == 0 and screenshots == 0`, and `judged` collects any clause
        # carrying `pass` or `fail` — while `prepare` seeds every row
        # `"verdict": null, "screenshots": [], "actions": []`. So a seat at hour
        # seventeen that types `verdict: "pass"` into the seeded rows and
        # records nothing else — THE EXACT EDIT FORGETTING PRODUCES — computed
        # the banner away with both counts still at zero. Measured: the words
        # reached 1 of the 5 surfaces the playbook promises them on.
        #
        # SO THE QUESTION IS THE ONE THE WORDS ASK: was any action driven, was
        # any evidence recorded. It is the same test the `pass`-with-no-evidence
        # warning twenty lines up already applies, and the two said opposite
        # things about one record. Nothing here refuses; a verdict with nothing
        # behind it is recorded, lands, and is NAMED.
        "nobodyChecked": actions_seen == 0 and screenshots_seen == 0,
        "steps": [f"{a['clause']}.{a['step']} {a['action']}"
                  for clause in line["clauses"]
                  for a in ((by_id.get(clause["id"]) or {}).get("actions") or [])],
    }
    # ⚠ S481 FIX ROUND 1 (D4) — EVERY DONE-LINE CLAUSE SURVIVES INTO THE RECORD,
    # AND A SHRINKING DENOMINATOR IS AN OVERCLAIM. This line rebuilt the clause
    # list from the rows it had, so a record carrying one of three clauses — a
    # half-filled record, or one whose clause text was edited after the evidence
    # was gathered — left the other two off disk entirely. The standup then
    # counted the survivors and reported `1 of 1` judged while
    # `exercised.unverified` said `['d2','d3']` in the same file, and `ech.sh
    # report` rendered no row for them at all, under a heading that reads "A
    # clause with no verdict is a red, never a pass". The denominator was
    # shrinking to meet the numerator, which is the one thing this project
    # refuses. A clause nobody reached is now carried as what it is: a seeded
    # row with NO verdict, which every surface already renders as NO VERDICT
    # RECORDED.
    record["clauses"] = [by_id[c["id"]] if c["id"] in by_id else seed_clause(c)
                         for c in line["clauses"]]
    record["verdict"] = verdict
    record["verifiedAt"] = stamp()
    record["exercised"] = exercised
    write_object(path, record)
    return record, warnings


# ===========================================================================
# S481 — `report.pictures` IS ADVICE AGAIN, AND THE LIFECYCLE IS GONE
# ===========================================================================
# S464 turned `report.pictures: true` into S458's outbox shape with a LOOK as
# the payload: a row per chunk with three states (`unsatisfied`, `satisfied`,
# `failed`), an age, a flock, an overdue rule, a `pictures-due` plan line above
# all the work, and a reconcile pass that re-opened a satisfied row whose
# artefacts had gone. `queue_rows`, `save_rows`, `mission_stages`, `reconcile`,
# `settle`, `outstanding`, `overdue` and `due` all served it.
#
# THE CAPTAIN'S RULING, 2026-12-28: *"I don't want to force say like a picture
# thing or force it. We can say hey if there is, why you should take pictures,
# because a human would take pictures to show other humans and say look, this is
# proof."* An obligation with a lifecycle, an age and an alarm is the exact
# opposite of that sentence. WHAT REPLACES IT IS ADVICE AND A CADENCE: `brief`
# says why a picture is worth taking, `ech.sh:check_your_work_say` re-delivers
# the reminder at every stage transition and on the beat, and
# `ech.sh:nobody_checked_say` plus the standup's own card say plainly when
# nobody looked. Visibility, not refusal.


def _run(path):
    return read_object(Path(path))


def brief(path):
    """What a look is WORTH DOING, printed from the PREPARED RECORD, not from prose.

    The checklist pairs `live-check` already prints teach a seat to open the
    product. This says what this chunk's own done-line is and what a reader will
    be able to see afterwards — read out of the record that was just written, so
    the advice and the record can never drift apart.

    S481 — AND IT IS ADVICE, NOT A SPECIFICATION. Every "is REFUSED" in the old
    body named a refusal that no longer exists, and the longest paragraphs were
    the ways OUT of them: `visualSurface: false` with a receipt, `owned: false`
    with a receipt, `--verdict owns-none`, the headless re-cut, the mapping. A
    seat reading those was reading a rulebook for a referee that has been
    deleted.
    """
    record = read_object(Path(path))
    views = record["viewports"]
    out = [f"  source: {record['doneLine']['source'] or 'the work order'}",
           f'  "{record["doneLine"]["text"]}"']
    for clause in record["clauses"]:
        out.append(f"  CLAUSE {clause['id']}: {clause['text']}")
    out += [
        "  CHECK YOUR WORK THE WAY A HUMAN WOULD. Run the thing, hit the endpoint,",
        "  open the page — whatever this product actually is — and FILE BUGS IF YOU",
        "  FIND THEM. THE BAR IS NOT ZERO BUGS: a session that made finding a bug",
        "  expensive would have failed.",
        "  Record a verdict per clause (pass, fail or blocked with what blocked it)",
        "  and the sequence you drove, as data: every step carries `clause`, `step`",
        "  (1..n, no gaps), `action`, `expect` and `observed`. NOTHING HERE REFUSES A",
        "  MERGE FOR A GAP — a clause nobody reached is recorded as unverified and the",
        "  report says plainly that nobody checked it.",
    ]
    if record.get("pictures"):
        out.append("  AND IF THERE IS SOMETHING TO LOOK AT, SHOW IT — because a person")
        out.append("  shows another person. `report.pictures` is TRUE for this run, which")
        out.append("  is the captain saying he likes to be able to go and look. THE FORM")
        out.append("  IS YOURS: a screenshot, a capture, a recording. Nothing grades it,")
        out.append("  nothing requires it, and a clause with nothing to look at needs NO")
        out.append("  declaration, NO reason and NO route — just say what you drove.")
        if views:
            out.append(f"  The {record.get('viewportsSource')} suggests these viewports; they are")
            out.append("  RECORDED AND SHOWN beside whatever you actually took, never enforced:")
            for view in views:
                out.append(f"    {view['name']:<12} {view['width']}x{view['height']}")
    else:
        out.append("  `report.pictures` is FALSE for this run, so nobody is asking for a")
        out.append("  picture. If there IS something worth looking at, show it anyway — a")
        out.append("  person shows another person.")
    out += [
        "  A failing clause records WHERE THE FINDING WENT, and THE CHANNEL IS DECIDED",
        "  BY WHETHER THE WORK HAS LANDED, NEVER BY YOUR PREFERENCE. This is the one",
        "  rule here that still refuses, and it is cheap:",
        f'    not merged to main yet -> "channel": "{LOGGED}"   (folds into this mission',
        "      and is retested BEFORE anything lands)",
        f'    already merged to main -> "channel": "{MISSION}" (nothing to fold into,',
        "      nothing to retest in place)",
    ]
    print("\n".join(out))


def exercised(path):
    """What this look actually exercised, read out of its own recorded record.

    S464 (4): A VALIDATION PASS THAT FINDS NOTHING MUST SAY WHAT IT EXERCISED.
    Nothing here is composed — every line is a field of the record, so the
    readout cannot describe a check that was not made.

    S481 — AND THE LINE THAT MATTERS MOST IS NOW THE ABSENCE. With the gate
    deleted, a chunk nobody opened reaches done; the trade is that it is SAID,
    here and on the standup, in words a cold reader cannot misread as green.
    """
    record = read_object(Path(path))
    summary = record.get("exercised")
    if not summary:
        print("  DONE-LINE: NOBODY CHECKED THIS — there is no recorded look at all.")
        return
    verdicts = summary.get("verdicts") or {}
    distinct = summary.get("distinctFiles")
    print(f"  EXERCISED: {summary['clauses']} done-line clause(s), "
          f"{summary['actions']} action(s), {summary['screenshots']} screenshot(s)"
          # BOTH NUMBERS. The reuse is not refused, so the reader is told how
          # many DISTINCT files back those shots.
          + (f" from {distinct} distinct file(s)" if distinct is not None else ""))
    if summary.get("nobodyChecked"):
        print("    ⚠ NOBODY CHECKED THIS CHUNK. No action was driven and no evidence "
              "was recorded against any clause, so this verdict rests on nothing "
              "anybody looked at.")
    unverified = summary.get("unverified") or []
    if unverified:
        print(f"    NOT CHECKED BY ANYBODY: {len(unverified)} of {summary['clauses']} "
              f"clause(s) carry no verdict — {', '.join(unverified)}")
    print("    viewports: " + ", ".join(summary.get("viewports") or ["none"])
          + f"  ({summary.get('viewportsSource')}; "
          + ("pictures suggested" if summary.get("pictures") else "pictures optional")
          + ")")
    for clause in record.get("clauses", []):
        mark = verdicts.get(clause["id"], "NOT CHECKED")
        print(f"    {clause['id']}: {mark} — {clause['text']}")
        for shot in clause.get("screenshots") or []:
            measured = shot.get("measured") or {}
            # THE SHOT LINE NAMES ITS FILE. It printed the viewport and the
            # observation and NOT the filename, so a record that cited one
            # picture four times read exactly like four pictures. The
            # measurement is printed beside whatever viewport was named, which
            # is the half of his standard that survives: *"if I can look at
            # it."*
            size = (f"{measured['width']}x{measured['height']}" if measured
                    else "dimensions not recorded")
            against = (f" (declared {measured['declared']})"
                       if measured.get("declared") else "")
            print(f"      shot  {Path(shot['path']).name}  "
                  f"{shot.get('viewport') or 'viewport not recorded'} {size}"
                  + (f" {measured['format']}" if measured.get("format") else "")
                  + against
                  + (f": {shot['observation']}" if shot.get("observation")
                     else ": NO OBSERVATION RECORDED — a file nobody read")
                  + (f"  [{shot['unavailable']}]" if shot.get("unavailable") else ""))
        routing = clause.get("routing")
        if routing:
            print(f"      routed {routing['channel']} "
                  f"(landed={routing['landed']}, filing={routing['filing']}"
                  + (f", mission {routing['mission']}" if routing.get("mission") else "")
                  + ")")
    for step in summary.get("steps") or []:
        print(f"    drove {step}")
    if not summary.get("steps"):
        print("    drove NOTHING — and nobody can tell that from a look that never "
              "happened.")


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
            # S481 FIX ROUND 1 (D5) — `recheck <apjson> <mission> <evdir>`. THE
            # ARTEFACTS, RE-MEASURED BY SOMEBODY ELSE. `cmd_policy` calls it
            # before it answers and SAYS what is gone; it does not refuse, so
            # this exits 0 with its findings on stdout and the caller decides
            # whether there is anything to say.
            apjson, mission_id, evdir = rest[0], rest[1], rest[2]
            try:
                summary = recheck(_run(apjson), mission_id, evdir)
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
        if verb == "observe":
            # S476 — THE ORCHESTRATOR'S OWN EYES. `observe <lcars-dir>
            # <payload.json>`. Exit 1 on a refusal, which stalls NOTHING: no
            # gate, no merge and no chunk verdict reads this record.
            root, spec = rest[0], rest[1]
            row = observe(root, json.loads(Path(spec).read_text()))
            print(f"  ORCHESTRATOR OBSERVATION {row['id']} recorded — "
                  f"{row['opened']}")
            print(f"    {len(row['actions'])} action(s) driven, "
                  f"{len(row['screenshots'])} picture(s) measured")
            for shot in row["screenshots"]:
                # A shot with no `measured` block cannot be recorded by
                # `check_observation_shot` — but the RECEIPT must not be the
                # thing that decides that. A printer that raises on a row the
                # recorder accepted would turn a successful write into a
                # non-zero exit with the record already on disk, which is the
                # worst of both answers.
                size = shot.get("measured") or {}
                print(f"    picture {Path(shot['path']).name} "
                      + (f"{size['width']}x{size['height']} {size['format']}"
                         if size else "dimensions not recorded")
                      + (f" (declared {size['declared']})" if size.get("declared")
                         else "")
                      + f": {shot['observation']}")
            for step in row["actions"]:
                print(f"    drove {step['step']}. {step['action']} -> "
                      f"{step['observed']}")
            print("    THIS IS NOT A CHUNK DONE-LINE VERDICT. It satisfies no "
                  "clause and gates nothing.")
            return 0
        if verb == "exercised":
            exercised(rest[0])
            return 0
        if verb == "brief":
            brief(rest[0])
            return 0
    except Refused as error:
        sys.stderr.write(f"done-line {verb}: REFUSED: {error}\n")
        return 1
    except IndexError:
        sys.stderr.write(f"done-line {verb}: missing argument\n")
        return 2
    sys.stderr.write(f"done-line: unknown verb {verb!r}\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
