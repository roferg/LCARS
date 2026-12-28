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
import zlib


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
# ---------------------------------------------------------------------------
# S478 — THE FOURTH OUTCOME, AND IT IS NOT A PASS
# ---------------------------------------------------------------------------
# S477 let a Mission disown the clauses that are not its slice, and that was
# right as far as it went. It assumed a false premise: that every Mission owns
# AT LEAST ONE clause. The capstone's ECH went clause by clause and proved
# otherwise — an INITIALIZATION Mission delivers A TEST SYSTEM, not game
# behaviour, so of the seven done-line clauses it owns ZERO. S477's own
# `OWNS NONE` refusal then named a route that did not exist ("or take the chunk
# to done without claiming one"), and the only two moves left were to invent
# ownership of features that do not exist or to record `bugs` against correct
# work. Both are fakes, and the ECH refused both, correctly, all night.
#
# SO THERE IS A FOURTH RECORDABLE OUTCOME. It is a SEPARATE TOKEN, never `pass`
# with a flag on it, because a reader scanning a column must not have to know a
# rule to avoid reading it as green: it renders as `OWNS NONE (recorded
# blocked)` everywhere, it never takes the pass CSS class, and it SATISFIES NO
# PICTURE OBLIGATION — nobody looked at a product clause, and saying otherwise
# is the one thing this whole row exists to stop.
OWNS_NONE = "owns-none"
OVERALL_VERDICTS = ("pass", "bugs", OWNS_NONE)
# The one Mission type that can own none of a product's done-line, read as a
# RECORD off the Mission's own state.json (`file.sh` and `establish-vision.sh`
# stamp it; `approve.sh` and `ech.sh` already read it) and NEVER inferred from
# the PRD's prose. ⚠ THIS IS ELIGIBILITY, NOT A BYPASS: it excuses no owned
# clause and no failed gate. Keying the PASS on a mission type would let an
# initialization Mission pass work it genuinely failed; keying OWNS-NONE
# ELIGIBILITY on it recognises only that a type which by definition delivers no
# product behaviour has no product clause to own. A PRODUCT CHUNK MUST NEVER
# REACH THIS ROUTE.
OWNS_NONE_TYPE = "initialization"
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


# ===========================================================================
# S479 — A CLAUSE MAY DECLARE THE CHUNK THAT OWNS IT
# ===========================================================================
# MEASURED ON THE LIVE CAPSTONE, 2026-12-27. `done_when` was one prose blob
# enumerated to d1-d7, every clause describing FINISHED-PRODUCT UI behaviour,
# and the work order separately declared five chunks with their own spec
# sources — WITH NOTHING TYING A CLAUSE TO A CHUNK. So every Mission reaching
# verify was judged against all seven. The `board` chunk is an engine-only
# slice with no UI: it honestly owns NONE of d1-d6, and d7 ("every rule R1-R6
# has a test that fails if the rule is removed") needs all six rules to exist.
# Its ECH disowned all seven with receipts naming the real owner of each, and
# `owns-none` CORRECTLY REFUSED, in the words this session will not weaken:
# *"A product chunk that owns none of the done-line has not found a gap in the
# gate — it has a done-line nobody mapped to its slice."*
#
# ⚠ AND THE REAL COST WAS NOT THE STALL. A seat recorded d7 as OWNED AND
# PASSED with a prose note saying it covered R1 only; the ECH corrected it to
# disowned, because A RECORDED PASS ASSERTS THE WHOLE CLAUSE AND A PROSE CAVEAT
# DOES NOT NARROW A MACHINE-READABLE PASS — the report would have rendered d7
# PASSED while R2-R6 had no tests at all. CLAUSE OWNERSHIP BEING UNDECLARED IS
# WHAT PUSHED A SEAT INTO CLAIMING A CLAUSE IT COULD NOT PROVE.
#
# SO THE OWNER IS A RECORD, EXACTLY LIKE `missionType` AND `visualSurface`:
#   - It is read off `done_when.clauses[].chunk`, a field the CAPTAIN (or
#     `lcars brief`) writes. NOTHING HERE READS A PRD, guesses from a chunk's
#     spec source, or matches clause text against a chunk title. Those are the
#     infer-vs-record sin (S147, S156, S188 each burned a round on it).
#   - SILENCE STILL MEANS OWNED. A clause with no declared chunk behaves
#     EXACTLY as it did before this field existed, which is what keeps every
#     run briefed before tonight byte-identical.
#   - IT CAN ONLY EVER DISOWN A CLAUSE DECLARED TO SOMEBODY ELSE. A mapping
#     never turns a clause this Mission DOES own into one it does not, and the
#     only route to disowning your own clause is still the seat's own
#     `owned: false` + `notOwnedReason`, which is untouched.
#   - `owns-none` IS NOT WEAKENED BY *THIS* CHANGE. A mapped product chunk with
#     a visual surface now OWNS SOMETHING, which is why it no longer needs that
#     route — not because the route opened.
#
# ⚠ THIS PARAGRAPH WAS WRITTEN BEFORE S479 (2) AND ONCE SAID `owns-none` "stays
# reserved for `missionType: initialization`". THAT IS NO LONGER TRUE and the
# sentence is corrected rather than deleted, because a stale reassurance about a
# merge path is worse than none: the next reader would trust it. Mapping the
# done-line is what EXPOSED the second route — it proved `board` and `reveal`
# own zero clauses under any honest mapping, forever. See S479 (2) at
# `headless_unmapped_chunk`, which opens a second route for a chunk the work
# order declares has NO VISUAL SURFACE, and which closes the hole this mapping
# would otherwise have left: that route additionally requires the done-line to
# BE mapped, so it can never be reached by disowning.


def declared_chunk_ids(fields):
    """The chunk ids the WORK ORDER ITSELF declares, or `None` if unreadable.

    `None` is not an empty set, for `run_chunk_units`' reason: a work order
    that declares no chunks has nothing to check an owner against, and treating
    that as "every owner is invented" would refuse an honest mapping.
    """
    chunks = (fields or {}).get("chunks")
    if not isinstance(chunks, list):
        return None
    ids = {str(c.get("id")) for c in chunks
           if isinstance(c, dict) and isinstance(c.get("id"), str) and c.get("id")}
    return ids or None


def clause_owner(item, fields):
    """The chunk a declared clause says owns it, or `None`. A RECORD, NEVER A GUESS.

    REFUSED, not silently dropped, when it names a chunk the work order does not
    declare: a typo'd owner would disown that clause for EVERY chunk in the run
    — nobody's id would ever match it — and the done-line would quietly belong
    to nobody. That is the fault this field exists to close, wearing a flag.
    """
    if not isinstance(item, dict):
        return None
    owner = item.get("chunk")
    if owner is None or owner == "":
        return None
    if not isinstance(owner, str) or not owner.strip():
        raise Refused(
            f"`done_when.clauses` carries `chunk: {owner!r}`, which is not a chunk "
            "id. The owner of a clause is a RECORD — the id of a chunk this work "
            "order declares — and a value nobody can read is not a record.")
    owner = owner.strip()
    known = declared_chunk_ids(fields)
    if known is not None and owner not in known:
        raise Refused(
            f"`done_when.clauses` declares chunk {owner!r} owns a clause and this "
            f"work order declares no such chunk (it declares {sorted(known)}). A "
            "clause mapped to a chunk that does not exist is owned by NOBODY: no "
            "Mission's id would ever match it, so every chunk in the run would "
            "pre-seed it as somebody else's and the done-line would quietly belong "
            "to no one. Fix the id in `workOrder.fields.done_when.clauses`.")
    return owner


def mission_chunk(run, mission):
    """The chunk id THIS RUN's own record maps to this Mission. `None` if unmapped.

    A RECORD, NOT AN INFERENCE, and it is the SAME mapping `label_for()` in
    `ech.sh` walks: `autopilot.json`'s `missions` is `{unit: {"id": <mission>}}`,
    written by `init` and filled in as each chunk is filed. Unit ids and mission
    ids are two different id spaces and this is the recorded bridge between them.

    `None` on ANYTHING UNCLEAR — no map, an unfiled Mission, or (defensively) a
    Mission that two units both claim — and `None` means NOTHING IS PRE-SEEDED,
    so the Mission owns every clause exactly as it did before. THAT IS THE SAFE
    DIRECTION: owning too much reds, owning too little passes.
    """
    rows = run.get("missions") if isinstance(run, dict) else None
    if not isinstance(rows, dict) or not mission:
        return None
    found = [str(unit) for unit, row in rows.items()
             if isinstance(row, dict) and str(row.get("id") or "") == str(mission)]
    return found[0] if len(found) == 1 else None


def done_line(run):
    """`{text, source, digest, clauses:[{id,text,digest}]}` from the work order.

    Reads `workOrder.fields.done_when`, which is the captain's own field and is
    admitted into the run record byte-for-byte. An explicit
    `done_when.clauses` list is honoured as written — that is the enumerable
    done-line stated rather than derived, and a captain who numbered his own
    acceptance criteria should get his numbers back.

    S479 — AND SUCH AN ENTRY MAY ALSO CARRY `chunk`, the id of the chunk that
    OWNS that clause. It is carried onto the clause as `chunk` and is PRESENT
    ONLY WHEN DECLARED; a clause that declares none is unmapped and SILENCE
    MEANS OWNED, exactly as before. See `clause_owner`.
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
        owners = [clause_owner(item, fields) for item in declared]
    else:
        bodies = split_clauses(text)
        if not bodies:
            raise Refused("the done-line could not be enumerated into clauses.")
        ids = [f"d{n}" for n in range(1, len(bodies) + 1)]
        # S479 — A DERIVED CLAUSE HAS NO DECLARED OWNER, AND THAT IS NOT A GAP
        # TO FILL BY GUESSING. Nothing in a prose blob says which chunk answers
        # for which sentence, and matching clause text against a chunk title is
        # the infer-vs-record sin this module refuses everywhere else. SILENCE
        # MEANS OWNED, so a derived done-line behaves EXACTLY as it did before
        # this field existed.
        owners = [None] * len(bodies)
    if len(set(ids)) != len(ids):
        raise Refused(f"the done-line clause ids are not unique: {ids}")
    return {"text": normalise(text), "source": str(spec.get("source") or ""),
            "digest": digest(text),
            # S479 — `chunk` IS PRESENT ONLY WHEN IT WAS DECLARED. An unmapped
            # done-line must produce the byte-identical clause list it produced
            # before, because every run briefed before this session is unmapped
            # and a `"chunk": null` on every row would rewrite all of them.
            "clauses": [{"id": i, "text": b, "digest": digest(b),
                         **({"chunk": o} if o else {})}
                        for i, b, o in zip(ids, bodies, owners)]}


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
    where = clause.get("where") or f"clause {clause['id']} screenshot {index}"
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


# ---------------------------------------------------------------------------
# S477 — A MISSION ANSWERS FOR THE CLAUSES IT OWNS, AND SAYS WHICH THOSE ARE
#
# MEASURED ON A LIVE RUN, 2026-12-27, AND IT BLOCKED THREE AGENTS SEPARATELY:
# IN A MULTI-CHUNK RUN NO INTERMEDIATE CHUNK COULD EVER RECORD A LIVE-CHECK
# PASS. `done_line` reads `workOrder.fields.done_when` — ONE RUN-LEVEL FIELD,
# the whole product's acceptance criteria — and every chunk's gate is judged
# against all of it. The capstone's done-line is d1-d7 (open Expert and click,
# flag a mine, chord a satisfied number, chord a wrong flag and lose, see every
# mine revealed, New game -> timer 0 / counter 99, R1-R6 tested). THE
# INITIALIZATION CHUNK DELIVERS NONE OF THEM and its own PRD forbids them, so
# the only truthful per-clause verdict for d4-d7 is `blocked` — and a `pass`
# over a blocked clause is refused below. The ECH then refused to record `bugs`,
# CORRECTLY: there are no bugs, and filing fabricated defects as logged children
# blocks the parent from acceptance (the measured failure of 2026-11-18 that
# `DELEGATION.md` documents). `policy` then refuses a merge on an empty verdict.
# THERE WAS NO HONEST ROUTE TO LAND.
#
# ⚠ THE CURE IS NOT A BYPASS AND IT IS NOT A REFEREE. Two cures were rejected
# before this one:
#   - `missionType: initialization` as a magic skip. An initialization mission
#     is NOT special; it simply OWNS FEWER CLAUSES. A fix keyed on the type
#     would pass an initialization mission that genuinely failed its own work.
#   - READING THE PRD's *Out of Scope* PROSE and deciding ownership from it.
#     That is the infer-vs-record sin (S147, S156, S188 each burned rounds on
#     it) AND the referee this module forbids.
#
# SO IT IS `visualSurface`'s SHAPE, EXACTLY: THE MISSION DECLARES, THE GATE
# RECORDS. A clause this Mission does not answer for carries `owned: false`
# plus `notOwnedReason`, and `pass` then means EVERY CLAUSE THIS MISSION OWNS
# PASSED. The one thing refused is a declaration with no receipt, because
# "not mine" with no reason recorded is the silent skip with a flag on it.
#
# ⚠⚠ AND THE HOLE THIS MUST NOT OPEN IS THE ONE THE WHOLE ROW EXISTS FOR: a
# Mission disowning a clause it REALLY owns, silently, is far worse than the
# stall. So the disownership is REFUSED WITHOUT A REASON, is RENDERED ON EVERY
# SURFACE THAT RENDERS THE VERDICT as disowned and never as passed, is
# ATTRIBUTED to the Mission that declared it, and CANNOT CARRY `pass` OR `fail`
# — a finding against a clause you say you do not own is still a finding, and a
# pass on one is a claim about work you just said was not yours. A disowned
# clause still records a verdict (`blocked`) with its reason: AN ABSENCE OF
# EVIDENCE REMAINS A RED, which is this row's defining rule and is not for sale.
NOT_OWNED_REASON = "notOwnedReason"


def ownership(row, clause):
    """`(owned, reason)` — the Mission's own declaration of what it answers for.

    Absent or `true` means ordinary: THIS MISSION OWNS THIS CLAUSE and must
    prove it. SILENCE MEANS OWNED, deliberately — a Mission that says nothing
    has disowned nothing, so the defect this closes cannot become a default.
    `false` means the Mission states this clause is not its slice, and it must
    say why.
    """
    declared = row.get("owned")
    if declared is None or declared is True:
        return True, ""
    if declared is not False:
        raise Refused(f"clause {clause['id']}: `owned` must be true or false; "
                      f"got {declared!r}. It is the Mission's own declaration of "
                      "whether this clause is its slice to prove, and a value nobody "
                      "can read is not a declaration.")
    reason = row.get(NOT_OWNED_REASON)
    if not isinstance(reason, str) or not reason.strip():
        raise Refused(
            f"clause {clause['id']} is DISOWNED — this Mission declares the clause is "
            f"not its slice — and says why nowhere: {clause['text']!r}. \"NOT MINE\" "
            "IS A DECISION, AND AN UNRECORDED DECISION IS A SILENT SKIP; a Mission "
            "that could disown a clause it really owns without a word is the exact "
            f"fault this gate exists to stop. Record `{NOT_OWNED_REASON}` naming "
            "which Mission or chunk DOES own it and why this one cannot prove it. "
            "The declaration is TRUSTED; it leaves a receipt, and the receipt "
            "reaches every surface that renders this verdict.")
    return False, reason.strip()


def mission_type(missions, mission):
    """The Mission's OWN RECORDED type, off its own `state.json`. `None` if unread.

    A RECORD, NOT AN INFERENCE. `file.sh` stamps `missionType: "initialization"`
    and `establish-vision.sh` stamps it for the vision mission; `approve.sh` and
    `ech.sh` already read exactly this key. Nothing here opens a PRD.
    """
    if not missions or not mission:
        return None
    try:
        state = read_object(Path(missions) / str(mission) / "state.json")
    except (OSError, ValueError, TypeError):
        return None
    kind = state.get("missionType") if isinstance(state, dict) else None
    return kind if isinstance(kind, str) and kind.strip() else None


# ===========================================================================
# S479 (2) — THE SECOND ROUTE: A CHUNK WITH NO VISUAL SURFACE AND NO CLAUSE
# ===========================================================================
# ⛔ THE FENCE THIS SESSION RE-CUT, AND IT IS A CORRECTION AND NOT A SOFTENING.
#
# S478's own comment said `owns-none` *"must never be a route a product chunk
# may take"*. THAT WAS THE WRONG CUT, and the clause->chunk mapping above is
# what exposed it. Measured on the live capstone: EVERY ONE of the captain's
# `done_when` clauses d1-d6 is a person clicking and seeing, and d7 is the meta
# clause over all six rules. So under ANY HONEST MAPPING every clause lands on a
# chunk with a visual surface, and the `board` and `reveal` chunks own ZERO —
# forever. Mapping d1 onto `board` to get it moving would be AN OVERCLAIM: it is
# the exact fault corrected on d7 the same night, where a seat recorded a pass
# over a clause it had proven one sixth of.
#
# THE HONEST STATEMENT OF THE FENCE IS:
#
#   `owns-none` must never be a route a chunk WITH A VISUAL SURFACE may take.
#
# WHAT THE ROUTE LETS A CHUNK SKIP IS THE PICTURE. The captain's own spec, § 4,
# verbatim: *"R1 and R2 must be proven headless, with no screenshot at all —
# they have no visual surface and the done-line should say so rather than
# photograph one."* A chunk with no picture to take has nothing to skip. Its
# proof obligation is THE HEADLESS SUITE, WHICH IT STILL OWES IN FULL — the
# flip-flop proof, the declared-test-edits contract and the post-commit check
# are untouched by this and are what such a chunk is actually judged on.
#
# ⚠ AND IT IS A RECORD, WITH STRONGER PROVENANCE THAN `missionType`. `ui` is
# read ONLY from `workOrder.fields.chunks`, never from a Mission, a seat, or
# anything a seat can write — verified in the source, not assumed:
#   * `ui` enters at `ech.sh` cmd_init from the captain's own `lcars brief` work
#     order, BEFORE ANY MISSION EXISTS;
#   * `cmd_init` REFUSES when autopilot.json already exists, so it is one-shot
#     (`--force` is the operator re-supplying a whole work order, the same door);
#   * `cmd_record` refuses `workOrder` and `workOrder.*` outright — *"work order
#     permission is supplied only by init --work-order; it is never a repo
#     default or a self-grant"* — so no seat can flip this key mid-run;
#   * `brief.sh` REQUIRES `chunk.ui` to be a bool AND `chunk.ui_source` to be
#     non-empty text, so `ui: false` cannot be declared without quoting a source;
#   * NOTHING in the whole skills tree ever ASSIGNS `ui` or `ui_source`; every
#     other reference is a read.
# `missionType`, by contrast, is per-Mission and is written AFTER init.
#
# ⚠⚠ AND THE THIRD CONDITION, WHICH THE ADDENDUM DID NOT NAME AND WHICH THIS
# ROUTE IS UNSAFE WITHOUT: THE DONE-LINE MUST ACTUALLY BE MAPPED. "No clause
# declares this chunk" is trivially true of an UNMAPPED done-line, where every
# chunk owns everything by silence — so without it a `ui: false` chunk on any
# pre-S479 work order could reach this route BY DISOWNING, which is exactly what
# (b) exists not to be. With it, (b) is a PLANNING FACT: somebody mapped the
# done-line, and mapped none of it here.


def chunk_visual_surface(run, unit):
    """`(ui, ui_source)` for a chunk, READ ONLY FROM THE WORK ORDER'S OWN CHUNKS.

    `(None, "")` when it cannot be read as a bool — absent, misspelt, or the
    string `"false"`, which is not a declaration. UNKNOWN IS NEVER `false`: this
    answer only ever widens a merge path, so anything unclear leaves it shut.
    """
    if not isinstance(run, dict) or not unit:
        return None, ""
    fields = ((run.get("workOrder") or {}).get("fields") or {})
    chunks = fields.get("chunks")
    if not isinstance(chunks, list):
        return None, ""
    for chunk in chunks:
        if not isinstance(chunk, dict) or str(chunk.get("id") or "") != str(unit):
            continue
        ui = chunk.get("ui")
        if not isinstance(ui, bool):
            return None, ""
        source = chunk.get("ui_source")
        return ui, (source.strip() if isinstance(source, str) else "")
    return None, ""


def headless_unmapped_chunk(run, mission, line):
    """`(unit, ui_source)` when this Mission's chunk may honestly own nothing.

    BOTH CONDITIONS, AND THE THIRD ONE ABOVE, OR `None`:
      (a) the WORK ORDER declares the chunk `ui: false` — no visual surface, so
          there is no picture for this route to let it skip; AND
      (b) the mapped done-line maps ZERO clauses to it — a planning fact off the
          work order, NEVER a seat's declaration, so the route cannot be reached
          by disowning clauses the plan really did give this chunk.
    """
    unit = mission_chunk(run, mission)
    if not unit:
        return None
    ui, source = chunk_visual_surface(run, unit)
    if ui is not False:
        return None
    owners = [c.get("chunk") for c in line["clauses"] if c.get("chunk")]
    if not owners or unit in owners:
        return None
    return unit, source


def owns_none(missions, mission, line, disowned, judged, unverified=(), run=None):
    """REFUSE unless this record HONESTLY OWNS NONE of the done-line.

    ⚠ THIS IS THE NARROW GATE ON A MERGE PATH THAT PROVES NO PRODUCT CLAUSE, so
    every one of its conditions is a fence and not a formality. Called by the
    gate (`verify`) AND by the certifier (`reverify`) — THE SAME FUNCTION, so a
    receipt deleted after the gate accepted it, or an `owns-none` pasted onto a
    record that owns a clause, reds at `policy` and `reconcile` too.
    """
    kind = mission_type(missions, mission)
    # S479 (2) — THE SECOND ROUTE, ALONGSIDE THE FIRST AND NEVER INSTEAD OF IT.
    # The refusal below is UNCHANGED, DOWN TO THE BYTE, for every chunk that
    # takes neither: a chunk WITH a visual surface still reads exactly the
    # sentence S478 wrote for it, and so does a chunk that tried to reach this
    # route by DISOWNING clauses the plan gave it — `headless` is `None` there,
    # because (b) is read off the work order and never off the record.
    headless = headless_unmapped_chunk(run, mission, line)
    if kind != OWNS_NONE_TYPE and headless is None:
        raise Refused(
            f"this record asks to be recorded {OWNS_NONE} and {mission} is "
            + (f"recorded `missionType: {kind!r}`" if kind
               else "NOT RECORDED AS ANY MISSION TYPE THIS COULD READ")
            + f", not {OWNS_NONE_TYPE!r}. OWNS-NONE IS NOT A ROUTE A PRODUCT CHUNK MAY "
            "TAKE: it exists for the one Mission type that by definition delivers a "
            "TEST SYSTEM and no product behaviour, so it has no product clause to "
            "own. A product chunk that owns none of the done-line has not found a "
            "gap in the gate — it has a done-line nobody mapped to its slice, or it "
            "disowned work that is genuinely its own. Say which clauses are its "
            "slice and prove them, or record `bugs` and route what you found. "
            "(The type is read off the Mission's own state.json and is never "
            "inferred from a PRD.)")
    owned = [c["id"] for c in line["clauses"] if c["id"] not in disowned]
    if owned:
        raise Refused(
            f"this record asks to be recorded {OWNS_NONE} and it OWNS "
            f"{len(owned)} clause(s) — {', '.join(owned)}. OWNS-NONE MEANS OWNS "
            "NONE, and a record that owns even one clause has a clause to prove: "
            "that is the ORDINARY path, and `--verdict pass` is what it records "
            "once every clause it owns has passed. Nothing here is a shortcut "
            "around proving an owned clause.")
    if judged:
        raise Refused(
            f"this record asks to be recorded {OWNS_NONE} and it carries a judged "
            f"verdict for {', '.join(judged)}. A clause this Mission judged is a "
            "clause it acted on, and this outcome is for a Mission that proved NO "
            "product clause at all.")
    if not disowned:
        raise Refused(
            f"this record asks to be recorded {OWNS_NONE} and DISOWNS NOTHING, so "
            "it says nowhere which clauses are not its slice or why. The whole "
            "receipt for this outcome is the per-clause disownership: every clause "
            "carries `owned: false` with a reason naming the Mission or chunk that "
            "DOES own it.")
    # EVERY REASON IS ALREADY NON-BLANK: `disowned` is populated only by
    # `ownership`, which refuses a disownership with no receipt by clause id.
    # Re-asserted here rather than assumed, because this is the one outcome
    # whose ENTIRE justification is those reasons.
    if unverified:
        # S478 — AND THE RECORD MUST STILL BE COMPLETE AT THE CERTIFIER. The
        # gate refuses an absent verdict outright (`strict`), so this can only
        # be reached by a verdict DELETED out of the record after the gate
        # accepted it. An absence of evidence is a RED, not a pass, and it is
        # not an owns-none either.
        raise Refused(
            f"clause(s) {', '.join(sorted(unverified))} carry NO VERDICT in a record "
            f"that claims {OWNS_NONE}. Every clause on such a record is disowned AND "
            "records `blocked` with what blocked it; a clause with no verdict at all "
            "is a clause nobody wrote down, and AN ABSENCE OF EVIDENCE IS A RED.")
    blank = sorted(i for i, why in disowned.items() if not str(why or "").strip())
    if blank:
        raise Refused(
            f"clause(s) {', '.join(blank)} are disowned with NO REASON RECORDED and "
            f"this record asks to be recorded {OWNS_NONE}. The disownership "
            "receipts are the only thing this outcome rests on.")
    receipt = {"missionType": kind, "disowned": dict(disowned),
               "clauses": [c["id"] for c in line["clauses"]]}
    # S479 (2) — THE SECOND ROUTE LEAVES ITS OWN RECEIPT, AND IT NAMES THE
    # SOURCE THE `ui: false` WAS QUOTED FROM. The keys are added ONLY when it is
    # the route taken, so an INITIALIZATION record's receipt stays byte-identical
    # to the one S478 wrote.
    if kind != OWNS_NONE_TYPE and headless:
        receipt["headlessChunk"] = headless[0]
        receipt["uiSource"] = headless[1]
    return receipt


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

    `check_screenshot` carries the floor every look in this file shares — the
    row names a file, the file is there, the file is not empty, and SOMEBODY
    SAID WHAT THEY SAW. Two things are added, and only because this channel
    gates nothing and so cannot stall a run by refusing:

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
    row = check_screenshot(
        shot, index, {"id": where, "where": f"{where} picture {index}"}, (), base)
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


def reverify(run, mission, evdir, *, record=None, missions=None):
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
    if decided_overall not in OVERALL_VERDICTS:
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
    no_surface, disowned, unverified = {}, {}, []
    for clause in line["clauses"]:
        row = by_id.get(clause["id"])
        # S477 — THE DISOWNERSHIP IS RE-MEASURED HERE, BEFORE THE `blocked`
        # SKIP, BY THE SAME FUNCTION THE GATE CALLED. The record on disk is the
        # claim under test: a reason deleted out of it after the gate accepted
        # it, or an `owned: false` pasted in afterwards, is caught by `policy`
        # and `reconcile` and not only by the component that wrote it.
        if row is not None:
            owned, not_owned_why = ownership(row, clause)
            if not owned:
                disowned[clause["id"]] = not_owned_why
                if (row.get("verdict") or "") in ("pass", "fail"):
                    raise Refused(
                        f"clause {clause['id']} is DISOWNED ({not_owned_why}) and the "
                        f"record holds {row.get('verdict')!r} — {clause['text']!r}. A "
                        "record cannot say both that a clause is not this Mission's "
                        "slice and that this Mission judged it.")
        if row is None or (row.get("verdict") or "") == "":
            if strict:
                raise Refused(
                    f"clause {clause['id']} has NO VERDICT in a record that claims "
                    f"PASS — {clause['text']!r}. An absence of evidence is a RED.")
            # S478 — COLLECTED, not swallowed: `owns-none` is judged on the
            # complete set below and a verdict deleted after the gate is a RED
            # there. A `bugs` record is unaffected — a gap in one is NAMED as a
            # gap and was never a claim.
            unverified.append(clause["id"])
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
    # S478 — THE FOURTH OUTCOME IS RE-MEASURED BY THE SAME FUNCTION THE GATE
    # CALLED, and for the same reason the disownership is: the record on disk is
    # the claim under test. An `owns-none` pasted onto a record that owns a
    # clause, a receipt deleted out of one after the gate accepted it, or a
    # Mission whose recorded type is not `initialization`, all RED HERE — which
    # is `policy` and `reconcile`, not the component that wrote the record.
    owns_none_receipt = None
    if decided_overall == OWNS_NONE:
        owns_none_receipt = owns_none(missions, mission, line, disowned, checked,
                                      unverified, run=run)
    return record, {"mission": mission, "record": str(path), "verdict": decided_overall,
                    "clauses": checked, "actions": actions_seen,
                    "screenshots": shots_seen, "distinctFiles": len(cited),
                    "noVisualSurface": no_surface,
                    # S477 — THE RE-CHECK CARRIES THE SAME RECEIPT, so a reader
                    # of `policy`'s certification sees the same owned/disowned
                    # split the gate recorded and not a bare clause count.
                    "owned": [c["id"] for c in line["clauses"]
                              if c["id"] not in disowned],
                    "disowned": disowned,
                    **({"ownsNone": owns_none_receipt} if owns_none_receipt else {}),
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

def seed_clause(clause, unit):
    """One empty clause row, with its ownership PRE-SEEDED FROM THE DECLARATION.

    S479 — THE WHOLE CURE IS HERE, AND IT IS THREE LINES WIDE ON PURPOSE.

    A clause the work order declares belongs to ANOTHER chunk is seeded
    `owned: false` WITH THE DECLARED OWNER AS ITS RECEIPT, so a chunk Mission is
    judged against its own clauses instead of the whole product's — and so the
    seat is never left to invent a reason for something the work order already
    states. On the live run the invented reasons were the honest part; what
    they could not do was stop the gate judging an engine-only slice against six
    UI clauses.

    EVERYTHING ELSE IS LEFT EXACTLY AS IT WAS:
      * A clause with NO declared owner seeds `owned: None` — SILENCE MEANS
        OWNED, and the row is byte-identical to the one this function's
        predecessor wrote.
      * A clause declared to THIS chunk also seeds `owned: None`. It is OWNED
        AND MUST BE PROVEN; it can be disowned only the way it always could, by
        the seat writing `owned: false` with a reason of its own.
      * A verdict is NEVER pre-filled, not even `blocked`. The seat still
        records one per clause with what blocked it, because AN ABSENCE OF
        EVIDENCE IS A RED and a gate that answers its own question is not a
        gate.
    """
    row = {**clause, "verdict": None, "screenshots": [], "actions": [],
           "routing": None, "reason": "", "visualSurface": None,
           NO_SURFACE_REASON: "", "owned": None, NOT_OWNED_REASON: ""}
    owner = clause.get("chunk")
    if owner and unit and owner != unit:
        row["owned"] = False
        row[NOT_OWNED_REASON] = (
            f"chunk {owner} owns this clause — the work order's own done-line "
            f"declares it — and this Mission is chunk {unit}. Pre-seeded from that "
            "declaration, not inferred: nothing here read a PRD or guessed from a "
            "spec source.")
    return row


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
    # S479 — WHICH CHUNK IS THIS MISSION? Read off the run's own `missions` map,
    # never guessed. `None` pre-seeds nothing at all.
    unit = mission_chunk(run, mission)
    record = {
        "mission": mission, "branch": branch, "stage": stage,
        "doneLine": {k: line[k] for k in ("text", "source", "digest")},
        "pictures": pictures, "viewports": views, "viewportsSource": source,
        "preparedAt": stamp(),
        # S473 — `visualSurface` AND ITS RECEIPT ARE PREPARED, NOT INFERRED, for
        # the same reason every other field here is: a seat compares a filled
        # record against a stated expectation, and a field nobody was shown is
        # a way out nobody can take.
        # S477 — `owned` AND ITS RECEIPT ARE PREPARED TOO, and for the reason
        # S473 gave for the one above it: a field nobody was shown is a way out
        # nobody can take, and the chunk that most needs to say "d4-d7 are not
        # my slice" is the one that has never seen the field exists.
        "clauses": [seed_clause(clause, unit) for clause in line["clauses"]],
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
    if verdict not in OVERALL_VERDICTS:
        raise Refused("verdict must be pass, bugs or "
                      f"{OWNS_NONE}; got {verdict!r}.")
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
    # S478 — `owns-none` IS AS STRICT AS `pass`, NOT LESS. It is a merge path,
    # so a record behind it must be COMPLETE: every clause present, every digest
    # current, every clause carrying a verdict. The one thing it does not ask
    # for is evidence of a look, because there is nothing this Mission owns to
    # have looked at — and that is exactly why it is not a pass.
    strict = verdict in ("pass", OWNS_NONE)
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
    verdicts, unverified, disowned = {}, [], {}
    for clause in line["clauses"]:
        row = by_id.get(clause["id"])
        # S477 — THE DECLARATION IS READ BEFORE THE VERDICT IT QUALIFIES, and
        # for EVERY row including the blocked ones, because pass two skips
        # `blocked` and a disownership with no receipt must never ride through
        # on the back of a verdict that is never evidenced.
        owned, not_owned_why = (True, "") if row is None else ownership(row, clause)
        if not owned:
            disowned[clause["id"]] = not_owned_why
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
        # S477 — A DISOWNED CLAUSE CANNOT CARRY `pass` OR `fail`. Both are
        # claims about work the Mission has just said is not its slice: a
        # `fail` would route a finding nobody here owns, and a `pass` would be
        # the overclaim this row exists to stop, dressed as modesty.
        if not owned and decided in ("pass", "fail"):
            raise Refused(
                f"clause {clause['id']} is DISOWNED ({not_owned_why}) and recorded "
                f"{decided.upper()} — {clause['text']!r}. The two contradict each "
                "other and the record cannot say both. A FINDING AGAINST A CLAUSE "
                "YOU SAY YOU DO NOT OWN IS STILL A FINDING: own the clause and route "
                "it, or record `blocked` with the reason it is not this Mission's to "
                "prove. A PASS on a disowned clause is a claim about somebody else's "
                "work.")
        verdicts[clause["id"]] = decided
    failing = sorted(i for i, v in verdicts.items() if v == "fail")
    blocked = sorted(i for i, v in verdicts.items() if v == "blocked")
    # S477 — `pass` MEANS "EVERY CLAUSE THIS MISSION OWNS PASSED", so the
    # refusal is computed over the OWNED clauses only. `failing` needs no
    # filter — a disowned `fail` is refused by name above and can never reach
    # here — and it is left unfiltered on purpose so that if that refusal is
    # ever softened, a disowned failure still blocks the pass rather than
    # quietly stops counting.
    blocked_owned = [i for i in blocked if i not in disowned]
    if verdict == "pass" and (failing or blocked_owned):
        raise Refused(
            "you asked to record PASS and the per-clause record does not say pass: "
            + "; ".join(f"{i} = {verdicts[i]}" for i in failing + blocked_owned)
            + ". Record `--verdict bugs` and route what you found."
            + (" (The clause(s) this Mission DISOWNED — "
               + ", ".join(sorted(disowned)) + " — are not what is refusing this "
               "pass; the clause(s) named above are ones it OWNS.)"
               if disowned else ""))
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
    cited, no_surface, judged = {}, {}, []
    for clause in line["clauses"]:
        if clause["id"] not in verdicts:
            continue
        row = by_id[clause["id"]]
        decided = verdicts[clause["id"]]
        # S477 — THE DECLARATION IS NORMALISED ONTO THE ROW FOR EVERY DISOWNED
        # CLAUSE, blocked ones included, because `blocked` leaves this loop one
        # line below and the surfaces that render this record read the ROW.
        if clause["id"] in disowned:
            row["owned"] = False
            row[NOT_OWNED_REASON] = disowned[clause["id"]]
        if decided == "blocked":
            continue
        judged.append(clause["id"])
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
        # S477 — A MISSION THAT OWNS NOTHING HAS PROVEN NOTHING. `actions_seen
        # == 0` below already refuses this, but it refuses it as SILENCE, which
        # would send a seat off to write down actions for clauses it has just
        # correctly said are not its slice. The real answer is that a chunk with
        # no clause of its own has no live-check to pass.
        if disowned and not judged:
            raise Refused(
                "this record DISOWNS every done-line clause it carries a verdict for ("
                + ", ".join(sorted(disowned)) + ") and OWNS NONE, so a PASS here would "
                "mean this Mission proved nothing at all. A chunk that owns no clause "
                "of the done-line has no live-check to pass: say which clauses are "
                # S478 — AND THE SECOND ROUTE IS NOW A REAL ONE. This sentence
                # used to end "or take the chunk to done without claiming one",
                # which named no implementation anywhere — the refusal offered
                # an exit that did not exist and the capstone dead-ended on it
                # for a night. `owns-none` IS that exit, and it is a RECORDED
                # OUTCOME that can never be read as a pass.
                f"its slice, or record `--verdict {OWNS_NONE}` — the outcome for a "
                f"Mission that genuinely owns none, open only to a recorded "
                f"`missionType: {OWNS_NONE_TYPE}` and never a pass.")
        if actions_seen == 0:
            raise Refused("a PASS with no action recorded against any clause is "
                          "SILENCE, AND SILENCE IS NOT A PASS. Say what you drove.")
        # S473 — a run whose every clause HONESTLY DECLARED no visual surface is
        # the API-only case the captain named, and it is not a red. A pass that
        # showed nothing and declared nothing still is.
        # S477 — measured against the clauses whose EVIDENCE WAS ACTUALLY
        # CHECKED (`judged`), not against every verdict in the record. A `pass`
        # could not carry a `blocked` clause before this session, so `verdicts`
        # and `judged` were the same set and this is not a softening; now that a
        # DISOWNED clause may be blocked under a pass, counting it in the
        # denominator would demand a screenshot from the clauses that remain to
        # cover a clause nobody looked at. `reverify` has always compared
        # against its own `checked` list, and the two now agree by construction.
        if pictures and screenshots_seen == 0 and len(no_surface) < len(judged):
            raise Refused("report.pictures is true and this pass carries no evidence "
                          "anybody looked at all.")

    # S478 — THE FOURTH OUTCOME'S OWN GATE. Deliberately a SEPARATE BRANCH from
    # `pass` above: nothing in this block can relax a condition on the pass
    # path, and nothing on the pass path can be reached from here.
    owns_none_receipt = None
    if verdict == OWNS_NONE:
        owns_none_receipt = owns_none(missions, mission, line, disowned, judged,
                                      run=run)

    exercised = {
        "clauses": len(line["clauses"]),
        "verdicts": verdicts,
        "unverified": unverified,
        # S477 — WHICH CLAUSES THIS MISSION OWNED, AND WHICH IT DISOWNED AND
        # WHY. The reader has to be able to tell "this Mission proved 3 of the 3
        # it owns" from "this Mission passed 7 clauses", and a verdict map alone
        # cannot: both read as three greens. `owned` is every clause MINUS the
        # disowned ones, because silence means owned.
        "owned": [c["id"] for c in line["clauses"] if c["id"] not in disowned],
        "disowned": disowned,
        "ownedJudged": judged,
        # S478 — AND WHETHER THIS MISSION OWNED ANY CLAUSE AT ALL, with the
        # recorded mission type that made the outcome eligible. Present ONLY on
        # an owns-none record, so every other record reads exactly as before.
        **({"ownsNone": owns_none_receipt} if owns_none_receipt else {}),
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
                # S478 — THE MISSIONS ROOT IS HANDED OVER, not guessed at
                # inside: `owns-none` eligibility is read off the Mission's own
                # state.json, and a certifier that could not find it must RED
                # rather than wave the record through.
                reverify(run, mid, evdir, missions=root / "missions")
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
        # S479 — THE DECLARED OWNER, ON THE LINE UNDER ITS OWN CLAUSE. A seat
        # that is told nothing about the mapping is the seat that invents a
        # reason for a clause the work order already assigned — or, worse,
        # records a PASS with a prose caveat, which is the overclaim measured on
        # 2026-12-27. Printed ONLY where an owner was declared, so an unmapped
        # done-line reads exactly as it did before.
        if clause.get("chunk"):
            out.append(
                f"    DECLARED OWNER: chunk {clause['chunk']}"
                + (" — NOT THIS MISSION'S SLICE. Already seeded `owned: false` with"
                   " that declaration as its receipt; record `blocked` and what"
                   " blocked it."
                   if clause.get("owned") is False else
                   " — THIS MISSION'S OWN CLAUSE. Prove it; it is what your `pass`"
                   " means."))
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
        "  THE DONE-LINE IS THE WHOLE PRODUCT'S, AND THIS CHUNK MAY NOT BE. A clause",
        "  that is NOT THIS MISSION'S SLICE — a later chunk's screen, behaviour this",
        "  chunk's PRD puts out of scope — SAYS SO ON THE CLAUSE, with its receipt,",
        "  and still records `blocked` and what blocked it:",
        '    "verdict": "blocked", "reason": "why nobody could prove it here",',
        '    "owned": false,',
        f'    "{NOT_OWNED_REASON}": "which chunk owns it and why this one cannot"',
        "  `pass` then means EVERY CLAUSE THIS MISSION OWNS PASSED. A disowned clause",
        "  is recorded and rendered AS DISOWNED, never as passed, and it is attributed",
        "  to this Mission. SAYING NOTHING MEANS YOU OWN IT: a clause you own and",
        "  cannot prove is still a RED, and a disowned clause with no reason, or one",
        "  carrying `pass` or `fail`, is REFUSED.",
        # S479 — AND THE SEAT IS TOLD WHERE THE MAPPING COMES FROM, so a clause
        # it believes is misassigned goes back to the ORCHESTRATOR'S WORK ORDER
        # rather than being quietly re-claimed or quietly shrugged off. Printed
        # ONLY on a mapped done-line: an unmapped one must read exactly as it
        # did before this field existed, down to the line.
        *(["  A CLAUSE'S DECLARED OWNER IS THE WORK ORDER'S, NOT YOURS. If the mapping",
           "  is wrong, say so in a beat and the orchestrator repairs",
           "  `done_when.clauses[].chunk`; disowning one of YOUR OWN clauses is still",
           "  the `owned: false` + reason route above, and still needs that reason."]
          if any(c.get("chunk") for c in record["clauses"]) else []),
        # S478 — AND THE SEAT IS TOLD THE FOURTH OUTCOME EXISTS, HERE, because a
        # route a seat cannot find is a route that does not exist. The capstone
        # spent a night on a refusal that named an exit with no implementation.
        "  AND IF IT OWNS NONE OF THEM — an INITIALIZATION Mission delivers a TEST",
        f"  SYSTEM, not product behaviour — record `--verdict {OWNS_NONE}`, with every",
        "  clause disowned and receipted. It is a RECORDED OUTCOME AND NEVER A PASS:",
        "  it renders as OWNS NONE (recorded blocked) on every surface, it proves no",
        "  product clause, and it satisfies NO picture obligation. It is open ONLY to",
        f"  a Mission recorded `missionType: {OWNS_NONE_TYPE}` and is REFUSED to a",
        "  product chunk; owning even ONE clause sends it back to `pass`.",
        # S479 (2) — THE RE-CUT, ON THE SURFACE THE SEAT READS, because a route
        # a seat cannot find is a route that does not exist and that is literally
        # what went wrong twice this week. Printed only on a MAPPED done-line:
        # the route is unreachable without the mapping, and advertising an exit
        # that is shut is how the last dead-end happened.
        *(["  ⚠ WITH ONE CORRECTION, WHICH IS A RE-CUT OF THAT FENCE AND NOT A",
           "  SOFTENING: it is ALSO open to a chunk the WORK ORDER declares",
           "  `ui: false` that the mapped done-line gives NO CLAUSE. What this route",
           "  lets a chunk skip is THE PICTURE, and a chunk with no visual surface",
           "  has no picture to take. ITS PROOF IS THE HEADLESS SUITE AND IT STILL",
           "  OWES THAT IN FULL. A chunk WITH a visual surface is still refused in",
           "  those same words, and so is one that tries to reach this by DISOWNING",
           "  clauses the plan gave it: the `ui` flag and the mapping are BOTH read",
           "  off the work order, never off your record."]
          if any(c.get("chunk") for c in record["clauses"]) else []),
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
    # S477 — THE OWNED/DISOWNED SPLIT, ON THE LINE ABOVE THE CLAUSE LIST. "3
    # clause(s) passed" out of a seven-clause done-line is the sentence a reader
    # cannot act on: it never says whether this Mission proved everything it
    # owns or three sevenths of the product. Printed only when something was
    # disowned, so a run with no disownership reads exactly as it did before.
    disowned = summary.get("disowned") or {}
    # S478 — AND WHEN IT OWNS NONE, THAT IS THE HEADLINE AND IT SAYS SO IN THE
    # WORDS THE REFUSAL USED. `0 of 0 clause(s) it owns recorded pass` below is
    # true and unreadable; a reader scanning for green must be told, on the line
    # above the clause list, that NO PRODUCT CLAUSE WAS PROVEN HERE.
    if record.get("verdict") == OWNS_NONE:
        receipt = summary.get("ownsNone") or {}
        # S479 (2) — THE READOUT NAMES THE ROUTE IT WAS ACTUALLY ELIGIBLE FOR. A
        # headless chunk is not an initialization Mission, and printing "which
        # delivers a TEST SYSTEM and no product behaviour" over it would be the
        # readout telling the captain something untrue about his own run.
        if receipt.get("headlessChunk"):
            print(f"    OWNS NONE (recorded blocked) — THIS MISSION OWNS NO DONE-LINE "
                  f"CLAUSE AND PROVED NO PRODUCT CLAUSE. Chunk "
                  f"{receipt['headlessChunk']} is declared `ui: false` in the WORK "
                  f"ORDER (source: {receipt.get('uiSource') or 'not recorded'}) and "
                  "the mapped done-line gives it NO CLAUSE, so there was no picture "
                  "here to take. THIS IS NOT A PASS and it satisfies no picture "
                  "obligation; ITS PROOF IS THE HEADLESS SUITE, WHICH IT STILL OWES "
                  "IN FULL. Every clause is disowned with its reason below, and the "
                  "clauses themselves are owed by the chunks named there.")
        else:
            print(f"    OWNS NONE (recorded blocked) — THIS MISSION OWNS NO DONE-LINE "
                  f"CLAUSE AND PROVED NO PRODUCT CLAUSE. Recorded `missionType: "
                  f"{receipt.get('missionType') or 'not recorded'}`, which delivers a "
                  "TEST SYSTEM and no product behaviour. THIS IS NOT A PASS and it "
                  "satisfies no picture obligation; every clause is disowned with its "
                  "reason below, and the clauses themselves are owed by the chunks "
                  "named there.")
    if disowned:
        owned = summary.get("owned") or []
        passed = [i for i in owned if (verdicts.get(i) or "") == "pass"]
        print(f"    OWNED BY THIS MISSION: {len(passed)} of {len(owned)} clause(s) it "
              f"owns recorded pass — {', '.join(owned) or 'none'}")
        print(f"    DISOWNED: {len(disowned)} of {summary['clauses']} clause(s) "
              "declared NOT THIS MISSION'S SLICE, each with its reason below. A "
              "DISOWNED CLAUSE IS NOT A PASSED CLAUSE.")
    print("    viewports: " + ", ".join(summary.get("viewports") or ["none"])
          + f"  ({summary.get('viewportsSource')}; "
          + ("pictures required" if summary.get("pictures") else "pictures optional")
          + ")")
    for clause in record.get("clauses", []):
        mark = verdicts.get(clause["id"], "NOT CHECKED")
        print(f"    {clause['id']}: "
              # S477 — THE MARK ITSELF SAYS IT. A reader scanning this column
              # must never have to pair `blocked` with a line further down to
              # learn that nobody here was ever going to prove it.
              + ("DISOWNED (recorded " + str(mark) + ")"
                 if clause["id"] in disowned else str(mark))
              + f" — {clause['text']}")
        if clause["id"] in disowned:
            print("      NOT OWNED BY THIS MISSION: " + (
                disowned[clause["id"]] or "NO REASON RECORDED, WHICH IS A SILENT SKIP"))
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
            # S478 — `recheck <apjson> <mission> <evdir> [missions]`. The
            # missions root is OPTIONAL so every existing caller keeps working;
            # without it an `owns-none` record cannot be certified and REDS,
            # which is the safe direction.
            missions_dir = (rest[3] if len(rest) > 3 else None) or None
            try:
                _, summary = reverify(_run(apjson), mission_id, evdir,
                                      missions=missions_dir)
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
                  "clause and no picture obligation.")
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
