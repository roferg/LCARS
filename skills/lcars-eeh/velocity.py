#!/usr/bin/env python3
"""velocity.py — am I getting anywhere? Read off the repository, never from a report.

=============================================================================
S467 — PROGRESS IS MEASURED, NOT CLAIMED
=============================================================================

THE CAPTAIN FOUND BOTH STALLS BY WATCHING COMMIT VELOCITY. NOTHING IN LCARS
WATCHED IT. His words, 2026-12-23: *"it just kind of shit its pants and stopped
monitoring stuff, so things that were running kind of petered out. I noticed a
drop in commit velocity — that's what clued me into it."*

⛔ AND THE RESEARCH DECIDES WHERE THIS READS FROM. *Quantifying Overclaiming
Propensity in Frontier LLM Agents* measured that, among INCOMPLETE runs, 52.8%
of frontier agents explicitly claimed completion and a further 27.5% left the
gap undisclosed — four in five either claim or hide — and *The Unreliable
Progress Bar* asks whether an agent can report its own progress at all. So an
agent's self-reported progress is PRECISELY the signal that cannot be trusted
here, and a detector built on it would inherit the failure it exists to catch.
Every number in this file comes from a file on disk that the agent did not
write about itself:

  * `events.jsonl` — the RECORD of what the harness did (run.sh's `emit_event`).
  * the repository's own git history — commits, which no prose can fake into
    existence.

⚠ AND NOT FROM `state.json`. E3's lesson is that `state.json` is a CLAIM and
`events.jsonl` is the RECORD; the ECH read the claim, reported it, and was wrong
three times in a row on one Mission. `completedAt` in a Mission's state.json is
therefore NOT counted as an advance by this file, even though it would be the
easiest row to read. Counting a claim as progress is the exact substitution this
session exists to detect.
⚠ WHAT THAT TRADES, MEASURED ON THE S449 RIG RATHER THAN ASSUMED: the rig's four
wind-down completions at T+20h exist ONLY as `completedAt` in state.json — there
is no `mission_done` event anywhere in that run — so this file does not see them
and reads the end of that run as silent. The rig's END state is nonetheless
reported as EXPLAINED (every unfinished Mission there is waiting on the captain,
by its own question ledger), so the silence does not become a gate. The trade is
named here instead of being discovered later.

=============================================================================
⚠ A DETECTOR, AND NEVER A TARGET. READ THIS BEFORE EXTENDING IT.
=============================================================================

The row doc says this in capitals and it is the first design constraint, ahead
of accuracy: *"DO NOT MAKE VELOCITY A TARGET. It is a detector. A factory
optimising for commits per hour will produce commits per hour. The gate reports
a drop; it never rewards a rise."* And after S464, **a burst of commits with no
evidence attached is worse than a quiet hour.**

So the shape of this file is deliberate, and three properties enforce it:

  1. **THERE IS NO REWARD TO WIN.** `steady` produces NOTHING on the gate path —
     byte-for-byte the same empty output as a run with no history at all. No
     caller is given a rate, a score or a ranking it could act on. The only
     consumer is `stalled-alarms.py`, which turns a DROP into one captain
     question and does nothing whatever with the other verdicts.
  2. **IT WRITES NOTHING, ANYWHERE.** No ledger, no cache, no "best rate so
     far". There is nothing on disk for a later component to start optimising
     against, and `test_the_detector_writes_nothing_anywhere` holds that line.
  3. **IT CANNOT GATE WORK.** Nothing here can refuse a merge, hold a chunk or
     fail a ticket. The worst it can do is ask the captain a question.

⛔ WHAT THIS METRIC WOULD REWARD IF SOMEBODY GAMED IT — written down because
whatever is measured becomes something a future agent can optimise toward, and
the honest answer is that each of these buys SILENCE and nothing else:

  * **Many tiny commits.** `git log` counts commits, not value, so one commit
    per file beats one commit per working change. Nothing here looks at a diff.
  * **`ticket_green` without substance.** A green ticket is the strongest single
    advance signal this file reads. An engine that marks tickets green without
    building anything reads as maximum throughput. S464's done-line evidence
    gate is the thing that catches that, NOT this file, and the two must not be
    confused for each other.
  * **Stage churn.** `lcars feedback` sends a Mission back with no event, and a
    re-drive then emits a fresh `stage_done`, so a Mission bouncing between
    stages for ever looks perfectly healthy here while shipping nothing.
  * **One long in-flight stage.** The `stage-within-rhythm` explanation below is
    bounded by the run's OWN longest recorded duration for that stage, so a run
    that records one enormous stage early raises its own suppression ceiling for
    the rest of the run.
  * **The env knobs.** `LCARS_ECH_VELOCITY_FLOOR` and `..._SUSTAIN` can be set
    to numbers that silence this for ever. They are validated for shape, not for
    sincerity, and they are printed in the report so a reader can see what the
    detector was told.

**None of those produce a PASS, a merge, a landing or a done**, because this
file has no such output to give. Gaming it buys exactly one thing: the captain
is not asked a question about a quiet patch. That is the whole prize, and it is
why this is a safe thing to measure. The dangerous version of this session is
the one that reports a rate somebody can be judged on; that version is not here
and must not be added.

=============================================================================
LIVENESS AND PROGRESS ARE SEPARATE DEFINITIONS SHARING ONE VOICE
=============================================================================

Row 61's S450 is the standing proof of what happens when those two become one
number. The beat answers *am I alive*; this answers *am I getting anywhere*.
They are computed independently, here and in `progress-beat.py`, and they MEET
only at the captain-facing card: a drop raises one ordinary question through
`write_pending`, which the Tier 3 NEEDS YOU card already renders and the one
`notify` call site already pushes. This file does not render a card, does not
own a channel, and does not add a tier.

⛔ AND THAT IS WHY THE READER IS NAMED BEFORE THE WRITER (house rule from
instance six, built INSIDE the fix for instance one): the finding this module
produces is consumed by `stalled-alarms.py:alarms()`, which `ech.sh:5955
stalled_alarms` raises through `write_pending` — and `cmd_stalled` calls
`stalled_alarms` IMMEDIATELY BEFORE `progress-beat.py tick` in the same call, so
a drop detected on a tick reaches the captain's card on that same tick. That
path is asserted end to end by `test_a_drop_arrives_on_the_needs_you_card`,
which drives the real `ech.sh stalled` and reads the rendered card. A test that
asserted this module had COMPOSED a sentence would be the defect wearing a hat.

=============================================================================
THE RULE: THE RUN'S OWN ROLLING BASELINE, NOT A FIXED THRESHOLD
=============================================================================

The right rate for a 7-ticket wave is not the right rate for a 19-ticket one, so
there is no "commits per hour" constant anywhere in this file. Two arms, both
ratios against the run's own recorded rhythm, both stateless:

  * **ARM A — STOPPED.** `silence / rhythm`, where `rhythm` is the mean interval
    over the last `WINDOW` recorded advances and `silence` is the time since the
    most recent one. Fires at `SUSTAIN` (3.0) — the run has gone three of its own
    expected advances without recording one. A single missed advance can never
    fire it; that is what "sustained" means on a stateless detector.
  * **ARM B — SLOWED TO A TRICKLE.** The mean interval over the last `WINDOW`
    advances against the mean over the `WINDOW` before them. Fires at the same
    `SUSTAIN`. Arm A alone would miss a run that halves its rate for ever, which
    is a *drop in throughput* by the session's own words.

Each arm reports `unmeasured` BY NAME when the record is too short for it — arm B
needs `2*WINDOW+1` advances — because this row's rule is that an absence of
evidence is a red, not a pass, and a silent arm would be indistinguishable from
a passing one.

⚠ `FLOOR` IS A NOISE GUARD AND NOT THE DETECTION RULE. A run whose rhythm is
seconds would otherwise raise a question 30 seconds after its last advance. The
floor can only ever make this detector QUIETER, never louder: nothing fires below
it, and nothing fires because of it. That asymmetry is why a fixed number is
tolerable here at all.

=============================================================================
QUIET THAT THE DISK EXPLAINS IS NOT A STALL — AND A CRY-WOLF DETECTOR IS WORSE
=============================================================================

*"A detector that cries wolf gets ignored, and an ignored detector is worse than
none."* So a drop is checked against the recorded facts that EXPLAIN quiet. Each
explanation is computed from disk, and **every one of them is printed whether or
not it suppresses** — instance seven of this row's recurring class was a fact
that was computed and then discarded, inside the file whose docstring quotes the
rule.

A drop the disk explains is reported as `explained`, never as `steady`: it is a
real measured drop with a recorded reason, and only `drop` raises a question.

  * `run-ended` — `workOrder.endedAt` is recorded. The run is over.
  * `awaiting-human` — EVERY in-job Mission that is not `done` is itself waiting
    on the captain: `paused`, `awaitingHuman`, named by an open unanswered
    question in the run's own ledger, or at `verify` UNDER `merge_policy: wait`
    (see `explanations` for why the policy decides that one). The run is quiet because it is
    waiting for him, and the Tier 3 card is already telling him so; a second
    question about the same quiet is noise.
    ⛔ THE NARROWNESS OF THIS ONE IS MEASURED, NOT GUESSED. The obvious version —
    *"a question is open, so quiet is legitimate"* — is WRONG, and the S449 rig
    proves it: `q4` (a driverless bug Mission) is raised at T+3h and is STILL
    OPEN at T+20h, so a blanket rule would have silenced this detector across
    the entire 17-hour stall it exists to catch, while `m-wing`, `m-solo` and
    `m-delegate` sat at `implement`. One Mission waiting on a human does not
    explain a whole run going quiet. Every unfinished one, does.
  * `stage-within-rhythm` — a stage is IN FLIGHT per the record (a `stage_start`
    with no terminal event after it) and has not yet run longer than the LONGEST
    completed stage of that kind this run recorded. This is the row's own
    must-not-fire control — *"a single long ticket, a Research stage"* — and it
    is bounded by the run's own measurements rather than by a constant.
    ⚠ If the run has recorded NO completed stage of that kind, this explanation
    cannot be measured and therefore does NOT suppress; the report says so in
    those words rather than going quiet.

=============================================================================
WHAT THIS CANNOT PROVE, stated rather than hidden
=============================================================================
  * **It measures THIS RUN'S OWN WORK, and the boundary is printed rather than
    declared.** The first version counted advances from every Mission the board
    knew and commits from `git log --all`, on the reasoning that `scope` is a
    claim. Both holes were then MEASURED and both were far wider than the
    sentence that declared them: scope `[core]` with `m-core` idle twenty hours
    and one foreign Mission advancing read `steady` with ZERO questions, and
    NINETEEN COMMITS ON AN UNRELATED BRANCH turned a five-hour total stall into
    `steady`. So advances come from the Missions the board binds to a chunk in
    scope and commits from the refs the run itself records (`run_branches`), the
    excluded advances are COUNTED AND PRINTED as `out-of-job`, and the report
    names the branches the commit count was read from.
    ⚠ THE RESIDUAL, STATED: the main branch is shared, so a commit another actor
    lands on it still counts. That is on the report, by ref name, every time.
  * **ANOTHER LANE'S GATE SUPPRESSES THIS ONE, AND IT IS MEASURED, NOT
    SUSPECTED.** `stalled-alarms.py`'s driverless lane raises a question per
    idle Mission after a ten-minute grace. Once it has done so for EVERY
    unfinished Mission, `awaiting-human` suppresses this detector on the next
    tick — measured: tick 1 raises `q1`/`q2` (driverless) and `q3` (this gate),
    and the verdict at tick 2 is `steady`, explained by *"every unfinished in-job
    Mission is waiting on the captain: m-core, m-wing"*. That is deliberate (he
    has already been asked about every one of them, by name) and it is pinned by
    `test_the_driverless_lane_suppresses_this_one_on_the_next_tick`. The
    consequence to know: on a run where every Mission goes driverless, this lane
    speaks ONCE and then defers. The scenario it uniquely covers — E1's, where
    the drivers are alive and nothing is advancing — raises no driverless alarm
    at all, so nothing suppresses it there.
    ⛔ AND THAT IS EXACTLY WHY A RULING NO LONGER SILENCES IT FOR EVER (S467 fix
    round 1, F2). In E1's scenario the first version was MEASURED EVERY TICK AND
    REPORTED ONCE: the captain answered the question once, as the gate's own
    `command` field tells him to, and `velocity` then read `drop` at T+2h, +3h,
    +6h, +12h and +20h with the open-question set EMPTY at every one, with no
    other lane covering it — nineteen hours of a correctly measured drop and
    nothing on the captain's card. `escalation_band` is the answer: a ruled stall
    re-raises when it has DOUBLED past the arm's own firing point, and never
    while an earlier band is still unanswered. See that function for why banded
    and not periodic.
  * **It cannot tell WHY the work stopped.** It names the quiet and the facts
    that failed to explain it. `startable.py` answers what should be running and
    `ech-reconciler.py` repairs what it can; this file neither diagnoses a cause
    nor acts on one.
  * **A repository with no commits is half-blind, and NOW says so.** The S449 rig
    has none at all, so on that rig this file measures the Mission record only.
    ⛔ IT DID NOT SAY SO, AND THAT WAS MEASURED (S467 fix round 1, F8): `git log
    --all` exits 0 with no output on a commit-less repository, so the reason was
    empty and the report printed `commits 0 — read from the repository's own
    history`, i.e. a successful measurement of zero, indistinguishable from a busy
    repository that committed nothing this window. A count that could not be
    taken now prints the WORD `unmeasured`, with the reason beside it, and the
    gate's own `why` says the number could not be measured rather than naming a
    zero.
  * **It cannot see work that records nothing.** An engine that advances a
    Mission without emitting an event and without committing is invisible to it,
    and would read as a stall. That is a producer-side gap, not something a
    reader can fix.
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys


HERE = Path(__file__).resolve().parent
BOARD = runpy.run_path(str(HERE / "board.py"))
AUTHORITY = runpy.run_path(str(HERE / "work-order.py"))

read = AUTHORITY["read"]
records = BOARD["records"]
resolve = AUTHORITY["MISSION_RECORD"]["resolve"]
# board.py's `text` escapes every control character, so a Mission id or a commit
# subject read off disk can never put a raw escape on the captain's terminal.
# The real tab is put back by `columns` — startable.py measured that trap first.
sanitise = BOARD["text"]


def columns(*fields):
    return "\t".join(sanitise(field) for field in fields)


# ---------------------------------------------------------------------------
# WHAT COUNTS AS AN ADVANCE. A CLOSED LIST, WITH THE REASON FOR EACH.
# ---------------------------------------------------------------------------
# Every one of these is a recorded fact that work GOT SOMEWHERE. The exclusions
# matter more than the inclusions and are listed below them.
ADVANCE_KINDS = {
    # run.sh:17188 — emitted ONLY after the immutable-tests check, so it is the
    # strongest per-unit evidence the harness produces.
    "ticket_green": "a ticket passed its gates",
    # run.sh — the post-commit re-check of that green on the integration branch.
    "ticket_postcommit_ok": "a ticket's green held after commit",
    # run.sh:29444 — a Stage finished. Emitted inside `if new_stage != stage`,
    # so it cannot be written by a stage that went nowhere.
    "stage_done": "a Stage finished",
    "mission_done": "a Mission finished",
    "merged": "work landed on the integration branch",
}

# ⛔ DELIBERATELY NOT ADVANCES, because an agent can produce these for ever
# without getting anywhere, and a detector that counted them would be gameable
# by thrashing — which is the shape this row is named after.
NOT_ADVANCES = {
    "stage_start": "starting a stage is not finishing one",
    "ticket_start": "starting a ticket is not passing one",
    "ticket_attempt": "an attempt is not a result",
    "wave_start": "starting a wave is not completing one",
    "gate": "a gate is a stop, not a step",
    "paused": "a pause is not progress",
    "resumed": "resuming is not advancing",
    "error": "a failure is not progress",
}

# A stage event that ENDS the stage it names — startable.py's own list, same
# source. A `stage_start` with none of these after it means the record says that
# stage is running right now.
STAGE_TERMINAL = ("stage_done", "error", "gate", "paused")

# The rolling baseline's width, in ADVANCES (not in time): the mean interval over
# the last WINDOW advances is this run's own current rhythm. Six is the smallest
# number that survives a burst — the S449 rig records two ticket_greens on the
# same second twice — without reaching back so far that an early wave sets the
# expectation for a late one.
WINDOW = 6

# The fewest advances that can describe a rhythm at all: two intervals. Below
# this the verdict is `unmeasured`, never `steady`.
MIN_ADVANCES = 3

# The ratio at which a drop is SUSTAINED rather than a lull: three of the run's
# own expected advances missed in a row (arm A), or an interval three times its
# own recent one held over a whole window (arm B).
SUSTAIN = 3.0

# ⛔ AND AN OVERRIDE CANNOT GO BELOW ONE (S467 fix round 1, F1). `SUSTAIN` is a
# ratio against the run's OWN rhythm, so a value under 1.0 fires before even a
# single expected advance has been missed — which is not a SUSTAINED drop by any
# reading of the word. MEASURED on this tree: `LCARS_ECH_VELOCITY_SUSTAIN=0`
# raised `drop` on a perfectly healthy run with ZERO silence, and combined with
# the `next` park F1 also names, ONE environment variable parked an entire run
# for as long as the captain was asleep. The docstring's own asymmetry — a knob
# on a DETECTOR may only ever make it quieter — was written about `FLOOR` and
# never enforced on `SUSTAIN`; the loud direction is now a refusal, by name.
SUSTAIN_MIN = 1.0

# The noise floor, in seconds. See the docstring: it can only make this quieter.
FLOOR = 1800

# The most commits one `git log` will return. A bound is required — this runs on
# every heartbeat tick — but a TRUNCATED read is an incomplete measurement, so
# hitting it is REPORTED rather than silently read as "that many commits". An
# absence of evidence is a red, not a pass, and a cap nobody is told about is
# exactly that.
COMMIT_CAP = 5000

VERDICT_DROP = "drop"
VERDICT_STEADY = "steady"
VERDICT_UNMEASURED = "unmeasured"
# ⛔ A SUPPRESSED DROP IS NOT A STEADY RUN, AND SAYING SO IN ONE WORD MATTERS.
# The first version printed `steady` for both, which reads as "throughput is
# fine" when what actually happened is "throughput DID drop and the disk explains
# why". This row's rule is that an absence of a gate must not read as a pass, so
# the two are separate words and a reader can tell which one they are looking at.
# It changes nothing on the gate path: only `drop` ever produces a question.
VERDICT_EXPLAINED = "explained"

# The first words of the captain-facing question, and the ONE marker
# `stalled-alarms.blocking()` recognises this gate by. It is a progress
# MEASUREMENT and not a thing a Mission is blocked on, so it must not be read as
# a human gate that explains an idle Mission — see `blocking()` for the measured
# cost of getting that wrong. Keep the two in step: the prefix is asserted
# against this constant by `test_the_gate_text_is_stable_across_ticks`.
WHAT_PREFIX = "Progress has dropped:"


def is_velocity_question(question):
    """Is this ledger entry THIS detector's own gate?

    ⛔ THE ONE DEFINITION, AND THERE ARE NOW THREE READERS (S467 fix round 1,
    F1). `stalled-alarms.blocking()` asks it to keep a progress MEASUREMENT from
    explaining an idle Mission's missing driver; `ech.sh:run_wide_question_exists`
    asks it to keep one from PARKING THE WHOLE RUN; and `finding()` below asks it
    to recognise its own standing question in the ledger. The cost of the second
    reader not existing was measured on this tree: with a velocity question open,
    `next` replaced `ALSO RUNNABLE: verify-gate m-wing` with "NOTHING ELSE IS
    OFFERED: that question is a run-wide prerequisite", so a MEASURED DROP
    converted the one surface a seat reads for its next move into a STOP — the
    detector creating the stall it exists to report. A copy of this predicate in
    each reader is how the wrong one survives an edit (S456's three copies of one
    command line), so there is exactly one and they all call it.
    """
    what = question.get("what") if isinstance(question, dict) else None
    return isinstance(what, str) and what.startswith(WHAT_PREFIX)


def knob(name, default, minimum=0.0):
    """A numeric override, validated for SHAPE exactly as ech.sh validates
    `LCARS_ECH_DRIVER_GRACE` — a bad value is a refusal, never a silent fallback
    to the default, because a knob that quietly ignores what it was told is how a
    detector gets disabled without anybody noticing.

    ⚠ `minimum` IS THE LOUD DIRECTION, AND IT IS A REFUSAL (S467 fix round 1,
    F1). See `SUSTAIN_MIN`: a knob on a detector may make it quieter — that is
    the captain's business — but a value that makes it fire on a healthy run is
    a weapon pointed at the run, not a setting, so it is refused by name instead
    of being clamped silently.
    """
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default, False
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{name} must be a non-negative number of seconds; found {raw!r}")
    if value < 0 or value != value or value in (float("inf"), float("-inf")):
        raise ValueError(f"{name} must be a non-negative finite number; found {raw!r}")
    if value < minimum:
        raise ValueError(
            f"{name} must be at least {number(minimum)}; found {raw!r}. Below that this "
            "detector fires before one of the run's own expected advances has been "
            "missed, which is not a sustained drop — and a knob on a detector may only "
            "ever make it quieter, never louder.")
    return value, True


def clock_text(value):
    """'2033-05-18 08:20 UTC' — a FIXED point in time, never an elapsed duration.

    ⛔ THIS IS LOad-BEARING FOR DEDUPE, not cosmetic. `write_pending` keys a
    question on (mission, what) over the OPEN set, so a `what` that changed every
    tick would re-raise the same stall as a new question for ever and push the
    captain on every single tick. The last-advance clock is fixed while the
    condition persists, and changes only when progress actually resumes — at
    which point a NEW stall is genuinely a new question. `stalled-alarms.py`'s
    own docstring records the same reasoning for the delegate lane.

    ⛔ AND IT CARRIES THE DATE (S467 fix round 1, F4). It did not, and the cost
    was MEASURED on this tree rather than reasoned about: a stall whose last
    advance was 04:33 UTC was raised and RULED; work resumed, stopped again the
    next day with its last advance at 04:33 UTC exactly 24h later, and the second
    stall's `what` was BYTE-IDENTICAL — so `ruled()` matched it and the gate was
    SILENTLY suppressed while `velocity` read `drop` with an empty open-question
    set. Last-advance times cluster on ten-minute and hourly cadences, so this is
    nowhere near one-in-1440, and this row's own exit test is explicitly a LONG
    run. The date is what makes the dedupe key unique over a whole run instead of
    over one day of it.
    """
    return datetime.fromtimestamp(int(value), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def duration_text(seconds):
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours and minutes:
        return f"{hours}h {minutes}m"
    if hours:
        return f"{hours}h"
    if minutes:
        return f"{minutes}m"
    return f"{secs}s"


def number(value):
    return f"{value:.1f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------------------
# THE RECORD
# ---------------------------------------------------------------------------

def mission_events(directory):
    """Every readable event line, in file order, plus the count of lines that
    could not be read. A bad line is never guessed at, and never silently
    dropped either: `broken` is carried all the way onto the report, because an
    events log this file could not parse is a hole in the measurement and this
    row's rule is that an absence of evidence is a red."""
    rows, broken = [], 0
    path = Path(directory) / "events.jsonl"
    try:
        lines = path.read_text().splitlines()
    except (OSError, ValueError):
        return rows, broken
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except ValueError:
            broken += 1
            continue
        if isinstance(value, dict):
            rows.append(value)
        else:
            broken += 1
    return rows, broken


def event_time(row):
    value = row.get("ts")
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdecimal():
        return int(value.strip())
    return None


def board_records(root, job):
    """`board.records()`, with the ONE degradation a HEARTBEAT reader must have.

    ⛔ MEASURED AS A REGRESSION BY `question-triage`'s SUITE, NOT REASONED ABOUT.
    `records()` → `scope_roots()` → `recorded_scope()` RAISES on a board with no
    recorded `scope` key at all, and `tests/lib/question-triage.test.py:400`
    drives `alarms()` against exactly such a board. Wiring this detector in
    unguarded therefore took down the WHOLE alarm lane — the delegate-blocked
    gate, the awaiting-human mirror, the driverless alarm — on any degraded or
    legacy run. `work-order.py:318` already records the reasoning for the
    neighbouring key: *"ABSENT IS NOT CORRUPT … not a reason for the hourly
    clock's tick to hard-error on every single heartbeat (S444)."*

    ⚠ IT DEGRADES, IT DOES NOT GO QUIET. Falling back to "no verdict" would be an
    absence of evidence read as a pass, which this row forbids. So every Mission
    on disk is read directly and treated as in-job, the reason is carried onto
    the report and into the gate's own `why`, and the measurement — which comes
    from `events.jsonl` and git, neither of which needs `scope` — still happens.
    """
    try:
        return records(Path(root), job), ""
    except (OSError, ValueError) as error:
        rows = {}
        for path in sorted((Path(root) / "missions").glob("*/state.json")):
            record = resolve(Path(root) / "missions", path.parent.name)
            record["chunk"] = path.parent.name
            rows[path.parent.name] = record
        return rows, (f"autopilot.json's scoped board could not be read ({error}); "
                      "every Mission on disk was measured instead")


def in_job(record):
    """Does the board BIND this Mission to a chunk this run is responsible for?

    One predicate, three readers (`recorded_advances`, `explanations`,
    `stage_in_flight_explanation`), because a run whose advances are counted
    narrowly and whose quiet is explained widely is the same masking hole wearing
    the other hat. The degraded board (`board_records`) sets `chunk` on every
    Mission on disk on purpose, so a legacy board is treated as entirely in-job
    and degrades loud rather than going blind.
    """
    return record["kind"] == "live" and record.get("chunk") is not None


def recorded_advances(root, job, now):
    """Advances recorded by the Missions this run OWNS, as
    [{'at', 'kind', 'where'}], plus the per-Mission bookkeeping the report needs,
    plus the out-of-job advances — counted, reported, and not used.

    ⚠ Events dated AFTER `now` are excluded. A replay at a simulated clock must
    not be able to see its own future, and the suite replays the S449 rig at
    several points inside a recorded 20-hour run.

    ⛔ IT USED TO COUNT EVERY MISSION ON THE BOARD, AND THE HOLE THAT LEFT WAS
    MEASURED, NOT PREDICTED (S467 fix round 1, F6). The first version counted
    advances from every Mission the board knew, on the reasoning that `scope` is a
    claim in `autopilot.json` and narrowing a measurement by a claim reintroduces
    the thing this file exists not to trust. Replayed: scope `[core]`, `m-core`
    idle for TWENTY HOURS, one foreign Mission advancing on the same disk, drivers
    alive — verdict `steady`, ZERO questions, and nothing anywhere saying the run
    had stopped. A claim that NARROWS what this file is willing to call progress
    cannot inflate throughput; a claim that widens it, can, and did. So membership
    is read from the board and the advances it excludes are COUNTED AND PRINTED
    (`out-of-job` on the report) rather than discarded — a measured fact that is
    thrown away is this row's instance seven.
    """
    advances, broken, stages = [], 0, {}
    outside = {"advances": 0, "where": []}
    missions = Path(root) / "missions"
    board, board_reason = board_records(root, job)
    for mid, record in sorted(board.items()):
        directory = missions / mid
        rows, bad = mission_events(directory)
        broken += bad
        started, last_done, mine, finished = {}, {}, [], False
        for row in rows:
            at = event_time(row)
            kind = row.get("type")
            if at is None or not isinstance(kind, str) or at > now:
                continue
            if kind in ADVANCE_KINDS:
                mine.append({"at": at, "kind": kind, "where": mid})
                if kind in ("mission_done", "merged"):
                    finished = True
            stage = row.get("stage") if isinstance(row.get("stage"), str) else ""
            if kind == "stage_start":
                started[stage] = at
            elif kind in STAGE_TERMINAL and stage in started:
                last_done[stage] = (started.pop(stage), at)
        if in_job(record):
            advances.extend(mine)
        elif mine:
            outside["advances"] += len(mine)
            outside["where"].append(mid)
        stages[mid] = {"inFlight": started, "completed": last_done,
                       "record": record, "finished": finished}
    advances.sort(key=lambda row: (row["at"], row["where"], row["kind"]))
    return advances, broken, stages, board_reason, outside


def git_run(repo, *arguments, timeout=60):
    """One read-only git read, with its failure REPORTED rather than swallowed.

    `GIT_OPTIONAL_LOCKS=0` is set because git may refresh the index otherwise,
    and this row's own hard constraint is that nothing a detector does may write
    into a repository somebody else is working in.
    """
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *arguments], capture_output=True, text=True,
            timeout=timeout, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    except (OSError, subprocess.SubprocessError) as error:
        return None, f"git {arguments[0]} failed: {type(error).__name__}: {error}"
    if result.returncode != 0:
        reason = (result.stderr or result.stdout or "").strip().splitlines()
        return None, (f"git {arguments[0]} exit {result.returncode}: "
                      f"{reason[0] if reason else 'no reason given'}")
    return result.stdout, ""


def main_branch(root, heads):
    """config `mainBranch` -> local `main` -> local `master`: `done-line.py:748`'s
    own order, which is also `launch.sh`'s, so this READER cannot disagree with
    the writer about where a `merged` advance lands.

    ⚠ ABSENT IS NOT CORRUPT, and that rule is `work-order.py:318`'s own words
    about the neighbouring key: *"not a reason for the hourly clock's tick to
    hard-error on every single heartbeat (S444)"*. `read()` raises on a missing
    file, and this one runs on every tick, so a board with no `config.json` falls
    back to the SAME local-branch order `done-line` uses when no `mainBranch` is
    configured. Nothing is hidden by that: the refs this count was actually read
    from are printed on the report, every time.

    ⚠ ABSENT, AND ONLY ABSENT. There is no try/except here: a config.json that
    exists and cannot be parsed RAISES, the heartbeat reports it and exits 1. A
    detector that swallows its own failure is this row's defining defect, and a
    corrupt config is a different thing from a board that never had one.
    """
    path = Path(root) / "config.json"
    configured = read(path).get("mainBranch") if path.is_file() else None
    if isinstance(configured, str) and configured.strip():
        return configured.strip() if configured.strip() in heads else None
    for name in ("main", "master"):
        if name in heads:
            return name
    return None


def run_branches(root, job, stages):
    """Every ref THIS RUN records as its own working line.

    ⛔ `git log --all` WAS THE HOLE, AND IT IS MUCH WIDER THAN THE DECLARED ONE
    (S467 fix round 1, F6). The declared blind spot said "an out-of-job MISSION
    masks a stalled run". What was MEASURED is that NINETEEN COMMITS ON AN
    UNRELATED BRANCH turned a five-hour total stall from `drop` into `steady`,
    because `--all` sees every branch in the repository — a sibling run, another
    worktree off the same repo, the captain's own hand-commits. There are three
    worktrees off this one repository on this machine, so that is not a thought
    experiment.

    So the refs are the ones the RUN ITSELF names: each in-job Mission's recorded
    `branch`, or `lcars/<id>` where it records none (`board.py:222` already
    resolves a Mission's branch that exact way, and this reader uses the writer's
    convention rather than inventing a second one); any branch recorded against a
    driver; and the main branch, which is where this run's own `merged` advances
    land.

    ⚠ THE RESIDUAL BOUNDARY, STATED AND MEASURED RATHER THAN DECLARED AWAY: the
    main branch is SHARED, so a commit another actor lands on it still counts,
    and `test_the_report_names_the_branches_its_commit_count_was_read_from`
    prints the ref list the count came from so a reader can see the boundary
    instead of being told about it. When the run names no ref that exists, the
    commit count is UNMEASURED and says so — which can only make this detector
    louder, never quieter, and that is the safe direction for a guess.
    """
    names = set()
    for mid, info in sorted(stages.items()):
        if not in_job(info["record"]):
            continue
        branch = (info["record"].get("state") or {}).get("branch")
        names.add(branch.strip() if isinstance(branch, str) and branch.strip()
                  else f"lcars/{mid}")
    for driver in (job.get("drivers") or {}).values():
        if isinstance(driver, dict) and isinstance(driver.get("branch"), str) \
                and driver["branch"].strip():
            names.add(driver["branch"].strip())
    return names


def git_advances(root, job, stages, started, now):
    """Real commits on THIS RUN's own branches. Read-only, bounded, and the
    reason a count could not be taken is REPORTED rather than returned as zero.

    ⛔ A MEASUREMENT THAT COULD NOT BE TAKEN IS NOT A ZERO (S467 fix round 1,
    F8). The docstring claimed "a repository with no commits is half-blind, and
    says so"; it did not. `git log --all` exits 0 with no output on a commit-less
    repository, so the reason was EMPTY and the report printed `commits 0 — read
    from the repository's own history`: a successful measurement of zero,
    indistinguishable from a busy repository that committed nothing this window.
    The third return value is the refs the count was actually read from; empty
    means UNMEASURED, and `render` prints that word instead of a number.
    """
    repo = Path(root).parent.parent
    if not (repo / ".git").exists():
        return [], f"no git repository at {repo}", []
    listing, reason = git_run(repo, "for-each-ref", "--format=%(refname:short)",
                              "refs/heads")
    if listing is None:
        return [], reason, []
    heads = {line.strip() for line in listing.splitlines() if line.strip()}
    if not heads:
        return [], ("this repository has no branch at all — not one commit has ever "
                    "been made in it — so NO commit count could be taken; this is an "
                    "UNMEASURED commit count and not a measured zero"), []
    wanted = run_branches(root, job, stages)
    found = main_branch(root, heads)
    if found:
        wanted.add(found)
    refs = sorted(wanted & heads)
    if not refs:
        return [], ("none of the branches this run records as its own exists in the "
                    f"repository ({', '.join(sorted(wanted)) or 'it records none'}), so "
                    "NO commit count could be taken; this is an UNMEASURED commit count "
                    "and not a measured zero"), []
    since = max(0, int(started))
    out, reason = git_run(repo, "log", "--no-notes", f"--since={since}",
                          f"--max-count={COMMIT_CAP}", "--format=%ct", *refs, "--")
    if out is None:
        return [], reason, []
    rows, seen = [], 0
    for line in out.splitlines():
        line = line.strip()
        if not line.lstrip("-").isdecimal():
            continue
        seen += 1
        at = int(line)
        if started <= at <= now:
            rows.append({"at": at, "kind": "commit", "where": "git"})
    if seen >= COMMIT_CAP:
        return rows, (f"git log was capped at {COMMIT_CAP} commits, so this count is a "
                      "FLOOR and not the whole history"), refs
    return rows, "", refs


# ---------------------------------------------------------------------------
# THE TWO ARMS
# ---------------------------------------------------------------------------

def interval(advances):
    """The mean interval over a run of advances, or None when it spans no time.

    Duplicate timestamps are REAL — the S449 rig records two `ticket_green`s on
    the same second, twice — so this is a span over a count and never a median
    of gaps, which those duplicates would drag to zero and make the detector
    hair-trigger.
    """
    if len(advances) < 2:
        return None
    span = advances[-1]["at"] - advances[0]["at"]
    if span <= 0:
        return None
    return span / (len(advances) - 1)


def arm_stopped(advances, now, sustain, floor):
    """ARM A — the run has recorded nothing for SUSTAIN of its own intervals."""
    if len(advances) < MIN_ADVANCES:
        return {"arm": "stopped", "state": VERDICT_UNMEASURED,
                "detail": (f"{len(advances)} advance(s) recorded; a rhythm needs "
                           f"{MIN_ADVANCES}")}
    window = advances[-WINDOW:]
    if interval(window) is None:
        # ⛔ A BURST CAN FILL THE WHOLE WINDOW WITH ONE TIMESTAMP, AND THAT WAS
        # MEASURED, NOT IMAGINED: 200 Missions advancing in lockstep (40,000
        # recorded ticket_greens) left the last six advances all on one second,
        # and the first version answered `unmeasured` for ever — a wide parallel
        # wave would have switched this detector off exactly when the factory was
        # busiest. So the window WIDENS until it spans time. It stays
        # `unmeasured` only when the run's ENTIRE record is one instant, which is
        # the honest answer to a record that contains no interval at all.
        for size in range(WINDOW + 1, len(advances) + 1):
            window = advances[-size:]
            if interval(window) is not None:
                break
    rhythm = interval(window)
    if rhythm is None:
        return {"arm": "stopped", "state": VERDICT_UNMEASURED,
                "detail": (f"the last {len(window)} advances all carry one "
                           "timestamp, so this run has no measurable interval")}
    silence = max(0, now - advances[-1]["at"])
    ratio = silence / rhythm
    # The duration at which this arm fires at all — both conditions below, as one
    # number. `escalation_band` counts DOUBLINGS of it (S467 fix round 1, F2), so
    # it is reported rather than recomputed from the parts by a second reader.
    trigger = max(floor, sustain * rhythm)
    state = VERDICT_STEADY
    if silence >= floor and ratio >= sustain:
        state = VERDICT_DROP
    return {"arm": "stopped", "state": state, "rhythm": rhythm, "silence": silence,
            "ratio": ratio, "since": advances[-1]["at"], "span": len(window),
            "trigger": trigger,
            "detail": (f"{duration_text(silence)} since the last recorded advance at "
                       f"{clock_text(advances[-1]['at'])}, against a rhythm of one every "
                       f"{duration_text(rhythm)} over the last {len(window)} "
                       f"({number(ratio)}x; a drop at {number(sustain)}x, floor "
                       f"{duration_text(floor)})")}


def arm_slowed(advances, now, sustain):
    """ARM B — the recent window's interval against the window before it.

    Arm A measures a STOP. This measures a run that halved its rate and kept
    going, which is a drop in throughput by the session's own words and which
    arm A can never see, because a trickle keeps `silence` at about one interval
    for ever.
    """
    need = 2 * WINDOW + 1
    if len(advances) < need:
        return {"arm": "slowed", "state": VERDICT_UNMEASURED,
                "detail": (f"two windows need {need} advances; {len(advances)} "
                           "recorded")}
    recent = advances[-(WINDOW + 1):]
    prior = advances[-(2 * WINDOW + 1):-WINDOW]
    recent_interval = interval(recent)
    prior_interval = interval(prior)
    if not recent_interval or not prior_interval:
        return {"arm": "slowed", "state": VERDICT_UNMEASURED,
                "detail": "one of the two windows spans no time at all"}
    ratio = recent_interval / prior_interval
    state = VERDICT_DROP if ratio >= sustain else VERDICT_STEADY
    return {"arm": "slowed", "state": state, "ratio": ratio,
            "recent": recent_interval, "prior": prior_interval,
            "since": advances[-1]["at"],
            "detail": (f"one advance every {duration_text(recent_interval)} over the last "
                       f"{WINDOW}, against one every {duration_text(prior_interval)} over the "
                       f"{WINDOW} before them ({number(ratio)}x slower; a drop at "
                       f"{number(sustain)}x)")}


# ---------------------------------------------------------------------------
# QUIET THE DISK EXPLAINS
# ---------------------------------------------------------------------------

def open_questions(job):
    return [question for question in (job.get("questions") or {}).values()
            if isinstance(question, dict) and not question.get("answeredAt")]


def waiting_missions(job):
    """Mission ids named by an OPEN question in the run's own ledger."""
    waiting = set()
    for question in open_questions(job):
        mid = question.get("mission")
        if isinstance(mid, str) and mid not in ("", "-"):
            waiting.add(mid)
    return waiting


def explanations(job, now, stages):
    """Every recorded fact that could explain quiet, each with whether it DOES.

    ⛔ ALL OF THEM ARE RETURNED, suppressing or not. Instance seven of this row's
    recurring class was a fact that was computed and then thrown away because the
    branch that held it never attached it, inside the file whose own docstring
    quotes the rule. A fact this function measured and did not report would be
    instance eight.
    """
    found = []

    ended = (job.get("workOrder") or {}).get("endedAt")
    found.append({"code": "run-ended", "suppresses": bool(ended),
                  "detail": (f"workOrder.endedAt is recorded ({ended})" if ended
                             else "workOrder.endedAt is not recorded; this run is open")})

    waiting = waiting_missions(job)
    # ⛔ `verify` EXPLAINS QUIET ONLY UNDER `merge_policy: wait`, AND THE PRODUCT'S
    # OWN TWO POLICIES ARE WHY. `work-order.py:278` admits exactly `merge` and
    # `wait`. Under `wait`, a Mission at verify is finished-but-unreviewed and
    # the captain's MERGE ask is already on the card —
    # `progress-beat._verify_gate_missions` keys that ask on this same policy, and
    # a second question about the same quiet would be noise. Under `merge` the
    # run merges itself, so a Mission that SITS at verify is work the run owes
    # ITSELF, nobody is being asked anything, and calling that "waiting on the
    # captain" would be a permanent silence on a real stall.
    # ⛔ THIS BRANCH READS state.json's CLAIMS, AND THE CONTRADICTION IS NOT LEFT
    # SILENT (S467 fix round 1, F5). The module docstring REFUSES this file for
    # ADVANCES — "state.json is a CLAIM, events.jsonl is the RECORD" — and then
    # this function keys `awaiting-human` on `stage`, `completedAt`, `paused` and
    # `awaitingHuman`, all of which are the same claims. Here is the justification
    # and its price, in the code, where the next reader will find it:
    #
    #   * A claim is never counted as an ADVANCE here, and cannot be. It moves no
    #     rhythm, no silence and neither arm's ratio: the whole measurement comes
    #     from `events.jsonl` and git. What a claim can do is remove a Mission
    #     from the set of things still EXPECTED to be moving.
    #   * THE DIRECTION IS WHAT MAKES IT ADMISSIBLE. `paused`/`awaitingHuman` and
    #     an open question in the run's OWN ledger say "no progress is expected
    #     here", and the captain has already been told so by another lane; they
    #     narrow the expectation, not the measurement.
    #   * THE COST OF REFUSING THEM OUTRIGHT WAS MEASURED BEFORE THIS WAS WRITTEN,
    #     on the one recorded long run this project owns. The S449 rig's eight
    #     Mission records contain ZERO `mission_done` and ZERO `merged` events —
    #     counted, not assumed — so requiring the RECORD to prove completion
    #     would read that rig's genuinely finished END state as a `drop`. "A
    #     detector that cries wolf gets ignored, and an ignored detector is worse
    #     than none" is this file's own rule, so the done claim is read.
    #   * THE DIRECTION THAT BIT IS CLOSED, NOT ARGUED WITH. A `completedAt` dated
    #     AFTER the moment being measured is a claim about the FUTURE, and the
    #     partial-false-done it produced was measured: on the UNREWOUND S449 rig
    #     at T+8h, four Missions claiming `completedAt` at T+20h narrowed
    #     `unfinished` to the two question-held ones, `everyone_held` went true
    #     and a real stall read `explained`. `recorded_advances` already refuses
    #     an event dated after `now`; a completion claim gets the same treatment,
    #     for the same reason.
    #   * AND WHAT IS STILL ONLY A CLAIM IS PRINTED AS ONE. Every in-job Mission
    #     counted finished with nothing in the record to show for it is named on
    #     the report, suppressing or not — a fact this function measured and did
    #     not report would be instance eight.
    policy = (job.get("workOrder") or {}).get("merge_policy")
    held_stages = ("verify", "paused") if policy == "wait" else ("paused",)
    unfinished, held, ahead, unevidenced = [], [], [], []
    for mid, info in sorted(stages.items()):
        record = info["record"]
        if not in_job(record):
            continue
        state = record["state"]
        stage = state.get("stage")
        claimed = state.get("completedAt")
        future = (isinstance(claimed, (int, float)) and not isinstance(claimed, bool)
                  and claimed > now)
        if stage == "done" and not future:
            if not info.get("finished"):
                unevidenced.append(mid)
            continue
        if stage == "done":
            ahead.append(mid)
        unfinished.append(mid)
        if (stage in held_stages or state.get("awaitingHuman")
                or state.get("paused") or mid in waiting):
            held.append(mid)
    everyone_held = bool(unfinished) and len(held) == len(unfinished)
    if not unfinished:
        detail = "no in-job Mission is unfinished"
    elif everyone_held:
        detail = ("every unfinished in-job Mission is waiting on the captain: "
                  + ", ".join(held))
    else:
        moving = [mid for mid in unfinished if mid not in held]
        detail = (f"{len(moving)} unfinished in-job Mission(s) are NOT waiting on the "
                  f"captain: {', '.join(moving)}"
                  + (f" (waiting: {', '.join(held)})" if held else ""))
    if ahead:
        detail += ("; counted UNFINISHED despite a `done` claim dated AFTER the moment "
                   "being measured, which is a claim about the future: " + ", ".join(ahead))
    if unevidenced:
        detail += ("; counted finished on state.json's CLAIM alone, with no "
                   "`mission_done` or `merged` event in the record: " + ", ".join(unevidenced))
    found.append({"code": "awaiting-human", "suppresses": everyone_held,
                  "detail": detail})

    found.append(stage_in_flight_explanation(now, stages))
    return found


def stage_in_flight_explanation(now, stages):
    """A stage the RECORD says is running, and whether it has outlasted the
    longest one of its kind this run finished.

    This is the row's own must-not-fire control — *"a single long ticket, a
    Research stage"* — and the ceiling is the run's OWN measurement, never a
    constant. ⚠ When the run has recorded no completed stage of that kind, the
    ceiling CANNOT be measured, so this does not suppress and says why: an
    absence of evidence is a red, not a pass.

    ⛔ IT TAKES *EVERY* IN-FLIGHT STAGE, NOT ANY ONE OF THEM, AND THAT WAS
    MEASURED RATHER THAN CHOSEN. The first version suppressed when ANY in-flight
    stage was within its ceiling. Replayed against the S449 rig's recorded stall
    it delayed the gate to **T+5h20m — three hours after the last recorded
    advance** — because `m-wing`'s implement stage started at T+3h and stayed
    "young" for 2h20m while four older stages sat past their own ceilings. The
    bar that matters is reached only when this explanation is being consulted AT
    ALL: arm A has already found that NOTHING ANYWHERE advanced for three of the
    run's own intervals, so one freshly started stage does not explain the rest
    of the board going silent. With every in-flight stage required to be
    plausibly young, the same rig fires at T+3h20m — one hour after the last
    recorded advance, which is the earliest arm A itself allows — and the
    single-long-ticket and
    Research controls — where the stage in flight is the ONLY one — still hold.
    """
    longest = {}
    for info in stages.values():
        if not in_job(info["record"]):
            continue
        for stage, (opened, closed) in info["completed"].items():
            longest[stage] = max(longest.get(stage, 0), max(0, closed - opened))
    rows, within = [], []
    for mid, info in sorted(stages.items()):
        # S467 fix round 1, F6: a Mission this run does not own cannot explain
        # this run's quiet, for the same reason its advances no longer count it
        # as progress. Counting its advances narrowly and reading its stages
        # widely would be the same masking hole wearing the other hat.
        if not in_job(info["record"]):
            continue
        for stage, opened in sorted(info["inFlight"].items()):
            elapsed = max(0, now - opened)
            ceiling = longest.get(stage)
            if ceiling is None:
                within.append(False)
                rows.append(f"{mid} {stage or '(unnamed)'} in flight "
                            f"{duration_text(elapsed)}; this run has recorded no completed "
                            f"{stage or '(unnamed)'} stage, so its expected length is "
                            "UNMEASURED and does not explain the quiet")
            elif elapsed <= ceiling:
                within.append(True)
                rows.append(f"{mid} {stage or '(unnamed)'} in flight "
                            f"{duration_text(elapsed)}, within this run's own longest "
                            f"recorded {stage or '(unnamed)'} ({duration_text(ceiling)})")
            else:
                within.append(False)
                rows.append(f"{mid} {stage or '(unnamed)'} in flight "
                            f"{duration_text(elapsed)}, PAST this run's own longest "
                            f"recorded {stage or '(unnamed)'} ({duration_text(ceiling)})")
    if not rows:
        rows.append("the record shows no stage in flight")
    return {"code": "stage-within-rhythm", "suppresses": bool(within) and all(within),
            "detail": "; ".join(rows)}


# ---------------------------------------------------------------------------
# THE ASSESSMENT
# ---------------------------------------------------------------------------

def assess(root, now):
    """Everything this file knows, as one dict. Pure: it reads and returns, and
    writes nothing anywhere — there is no ledger for a later component to start
    optimising against."""
    root = Path(root)
    job = read(root / "autopilot.json")
    sustain, sustain_set = knob("LCARS_ECH_VELOCITY_SUSTAIN", SUSTAIN, SUSTAIN_MIN)
    floor, floor_set = knob("LCARS_ECH_VELOCITY_FLOOR", FLOOR)
    started = job.get("startedAt")
    started = int(started) if isinstance(started, (int, float)) else None

    advances, broken, stages, board_reason, outside = recorded_advances(root, job, now)
    commits, git_reason, git_refs = \
        ([], "the run records no startedAt", []) if started is None \
        else git_advances(root, job, stages, started, now)
    everything = sorted(advances + commits, key=lambda row: row["at"])

    arms = [arm_stopped(everything, now, sustain, floor),
            arm_slowed(everything, now, sustain)]
    reasons = explanations(job, now, stages)
    suppressed = [row for row in reasons if row["suppresses"]]

    dropped = [arm for arm in arms if arm["state"] == VERDICT_DROP]
    if started is None:
        verdict, why = VERDICT_UNMEASURED, "autopilot.json records no startedAt"
    elif dropped and not suppressed:
        verdict, why = VERDICT_DROP, dropped[0]["detail"]
    elif dropped:
        verdict = VERDICT_EXPLAINED
        why = ("a drop is recorded but the disk explains it: "
               + "; ".join(row["code"] for row in suppressed))
    elif all(arm["state"] == VERDICT_UNMEASURED for arm in arms):
        verdict, why = VERDICT_UNMEASURED, arms[0]["detail"]
    else:
        verdict, why = VERDICT_STEADY, arms[0]["detail"]

    kinds = {}
    for row in everything:
        kinds[row["kind"]] = kinds.get(row["kind"], 0) + 1
    return {
        "verdict": verdict, "why": why, "now": now, "startedAt": started,
        "advances": everything, "kinds": kinds, "broken": broken,
        "boardReason": board_reason,
        "commits": len(commits), "gitReason": git_reason,
        # S467 fix round 1, F8 — "could not be measured" is not "zero".
        "gitRefs": git_refs, "commitsMeasured": bool(git_refs),
        # S467 fix round 1, F6 — what the narrowing EXCLUDED, carried not discarded.
        "outside": outside,
        # S467 fix round 1, F2 — `finding()` reads the run's own question ledger to
        # recognise a stall it has already asked about. It is the same ledger
        # `explanations` already reads; carrying it costs nothing and keeps this
        # function the one place `autopilot.json` is opened.
        "job": job,
        "arms": arms, "explanations": reasons, "suppressed": suppressed,
        "sustain": sustain, "floor": floor,
        "knobs": {"LCARS_ECH_VELOCITY_SUSTAIN": sustain_set,
                  "LCARS_ECH_VELOCITY_FLOOR": floor_set},
        "dropped": dropped,
    }


# ---------------------------------------------------------------------------
# THE FINDING — what `stalled-alarms.py` carries to `write_pending`
# ---------------------------------------------------------------------------

def escalation_band(arm):
    """How many DOUBLINGS past its own firing point this stall has gone.

    ⛔ WHY A STALL ESCALATES AT ALL (S467 fix round 1, F2). The gate was
    MEASURED EVERY TICK AND REPORTED ONCE, for ever: in E1's own scenario —
    drivers ALIVE, nothing advancing, the one case this file claims it uniquely
    covers — the captain answers the question once, WHICH THE GATE'S OWN
    `command` FIELD TELLS HIM TO DO, and `ruled()` plus arm A's frozen
    last-advance clock then suppress it for the rest of the run. Replayed:
    `velocity` read `drop` at T+2h, +3h, +6h, +12h and +20h with the open-question
    set EMPTY at every one of them, and no other lane spoke (the driverless lane
    skipped because the drivers were live, and "no workers alive" was suppressed
    because `live` was non-empty). NINETEEN HOURS of a correctly measured drop
    with zero captain-facing output, which is the row's own complaint — a
    detector that stops monitoring — reproduced inside the fix for it.

    ⚠ AND IT IS BANDED RATHER THAN PERIODIC, BECAUSE § 9 IS AN INTERRUPT BUDGET.
    A re-raise every tick would be the double-ping this subsystem keeps
    reintroducing. A band is a DOUBLING of the arm's own firing point, so the
    `what` is stable inside a band (`write_pending` dedupes on (mission, what),
    so one band is one question however many ticks it spans) and a 20-hour stall
    costs him about five of them, each one a materially deeper fact than the
    last. `finding()` also refuses to open a second band while an earlier one is
    still UNANSWERED: an escalation is for a ruling he has already made, never a
    pile of questions he has not read.
    """
    trigger = arm.get("trigger") or 0
    silence = arm.get("silence") or 0
    if trigger <= 0:
        return 0
    band, step = 0, trigger
    while silence >= step * 2:
        step *= 2
        band += 1
    return band


def finding(root, now, selfcmd="lcars-ech"):
    """The ONE captain-facing output: a drop, as a question, or None.

    `steady` and `unmeasured` produce NOTHING here — byte-identically nothing —
    so there is no rise for anything downstream to reward. See the docstring.
    """
    answer = assess(root, now)
    if answer["verdict"] != VERDICT_DROP:
        return None
    arm = answer["dropped"][0]
    since = clock_text(arm["since"]) if arm["arm"] == "stopped" else ""
    # ⛔ THE TWO ARMS NEED DIFFERENT HEADLINES, AND THE REASON IS THE DEDUPE KEY,
    # NOT THE PROSE. `write_pending` keys on (mission, what) over the OPEN set.
    #   * ARM A names the DATED clock of the last recorded advance, plus an
    #     escalation band. While the run is stopped that clock cannot move, so
    #     every tick inside one band raises the SAME question; when progress
    #     resumes and stops again, the clock is new and so is the question.
    #     ⚠ THE DATE AND THE BAND ARE BOTH S467 fix round 1. Without the date two
    #     stalls a day apart on the same wall-clock minute collided and the
    #     second was silently ruled by the first (F4). Without the band one
    #     ruling silenced a stall for ever, which cost nineteen hours of a
    #     measured drop with nothing on the captain's card (F2, `escalation_band`).
    #   * ARM B must NOT carry a clock. A trickle keeps recording advances, so
    #     any timestamp in its headline — the last advance, the start of the
    #     window, the point the slowdown began — moves on every single advance
    #     and would push the captain once per trickle. Its numbers live in `why`,
    #     which is not part of the key.
    #     ⚠ THE PRICE, STATED, AND IT IS ARM B's ALONE: once he rules on a
    #     trickle, `ruled()` keeps it ruled for the rest of that run, because the
    #     headline never changes again. Arm A no longer has that price (it bands;
    #     see `escalation_band`), and arm A still fires if the trickle stops dead.
    #     Banding arm B on its RATIO was considered and rejected: a trickle's
    #     ratio wanders, so it would flap across a band edge and re-raise, which
    #     is the double-ping § 9 forbids.
    if arm["arm"] == "stopped":
        band = escalation_band(arm)
        what = (f"{WHAT_PREFIX} nothing has advanced since {since}." if band == 0 else
                f"{WHAT_PREFIX} nothing has advanced since {since}, and still nothing "
                f"{duration_text(arm['trigger'] * 2 ** band)} later.")
        # ONE UNANSWERED QUESTION AT A TIME ABOUT ONE STALL (S467 fix round 1,
        # F2). A deeper band is a new fact and deserves a new question — but only
        # once he has ruled on the last one. While a question about THIS stall
        # (same dated last-advance clock, which `clock_text` now makes unique
        # across days) is still open, this returns nothing at all, which is
        # byte-identically what the first version did on every tick after the
        # first: the standing question is already on his Tier 3 card.
        standing = [question for question in open_questions(answer["job"])
                    if (question.get("mission") or "-") == "-"
                    and is_velocity_question(question)
                    and f"since {since}" in (question.get("what") or "")]
        if standing:
            return None
    else:
        what = f"{WHAT_PREFIX} this run is advancing well below its own recent rhythm."
    counted = ", ".join(f"{kind}x{count}" for kind, count in sorted(answer["kinds"].items()))
    why = (f"MEASURED FROM THE REPOSITORY, not from a report: {arm['detail']}. "
           f"{len(answer['advances'])} advance(s) recorded in this run ({counted or 'none'}), "
           + (f"of which {answer['commits']} are real commits"
              if answer["commitsMeasured"] else
              "and the number of real commits could NOT be measured")
           + (f" ({answer['gitReason']})" if answer["gitReason"] else "")
           + (f". ⚠ {answer['boardReason']}" if answer["boardReason"] else "")
           + ". Nothing on disk explains the quiet: "
           # ⚠ THE CODES AND A POINTER, NOT EVERY WORD OF THE MEASUREMENT, AND
           # THIS IS A DELIBERATE TRADE RATHER THAN A DISCARD. On the S449 rig's
           # stall window the full `stage-within-rhythm` detail alone runs past
           # 500 characters — five Missions, each with its own elapsed and
           # ceiling — and this text is rendered on a card whose whole job is to
           # be read on a phone in four seconds. So the gate names every
           # explanation it measured, says that none of them applied, and names
           # the verb that prints each one in full. The facts are not thrown
           # away (that is instance seven of this row's class); they are one
           # command away and the gate says which command.
           + "; ".join(f"{row['code']}: no" for row in answer["explanations"])
           + f". `{selfcmd} velocity` prints the measurement behind each.")
    command = f"{selfcmd} answered <question-id> \"<ruling>\""
    rollback = ("No work changed; this is a measurement. Nothing was started, stopped "
                "or reverted to raise it.")
    # THE RECOMMENDATION NAMES READING, NEVER PRODUCING. A rec that said "land
    # something" would turn a detector into a target, which the row forbids in
    # capitals.
    rec = (f"Read the board before answering: `{selfcmd} startable` names what should be "
           f"runnable and why, and `{selfcmd} next --all` names the step. This gate reports "
           "a drop and asks; it never asks for a faster rate.")
    # EVERY FIELD IS SANITISED. A Mission id, a commit message or a git error
    # read off disk reaches a terminal, a phone notification and
    # `lcars_question_guard` (which REFUSES a question carrying a tool
    # diagnostic) through here. `board.text` escapes every control character, so
    # a newline in a recorded field can neither split this question across lines
    # nor manufacture a line that reads as a traceback.
    return {"mission": "-", "what": sanitise(what), "why": sanitise(why),
            "command": sanitise(command), "rollback": sanitise(rollback),
            "rec": sanitise(rec), "assessment": answer}


# ---------------------------------------------------------------------------
# THE REPORT
# ---------------------------------------------------------------------------

def render(answer, stream=sys.stdout):
    def section(heading, rows):
        print(f"{heading} ({len(rows)})", file=stream)
        for row in rows:
            print("  " + row, file=stream)

    print("VELOCITY — am I getting anywhere? Read off the repository, never from "
          "a report.", file=stream)
    print("", file=stream)
    section("VERDICT", [columns(answer["verdict"], answer["why"])])
    print("", file=stream)
    counted = ", ".join(f"{kind}x{count}" for kind, count in sorted(answer["kinds"].items()))
    measured = [
        columns("advances", str(len(answer["advances"])), counted or "none recorded"),
        # S467 fix round 1, F8/F6: the WORD `unmeasured` where no count could be
        # taken, and the refs the count was read FROM where one could — so the
        # boundary of the measurement is on the report rather than in a docstring.
        columns("commits",
                str(answer["commits"]) if answer["commitsMeasured"] else "unmeasured",
                "; ".join(part for part in (
                    ("read from this run's own branches: "
                     + ", ".join(answer["gitRefs"])) if answer["gitRefs"] else "",
                    answer["gitReason"]) if part) or "no reason given"),
    ]
    if answer["outside"]["advances"]:
        measured.append(columns(
            "out-of-job", str(answer["outside"]["advances"]),
            "advance(s) recorded by Mission(s) this run's board does not bind to a "
            "chunk in scope. COUNTED HERE AND DELIBERATELY EXCLUDED from the verdict, "
            "because somebody else's throughput is not this run's: "
            + ", ".join(answer["outside"]["where"])))
    if answer["boardReason"]:
        measured.append(columns("board", "degraded", answer["boardReason"]))
    if answer["broken"]:
        measured.append(columns(
            "unreadable", str(answer["broken"]),
            "events.jsonl line(s) this detector could not parse — the record has a "
            "hole and the measurement is that much blinder"))
    for arm in answer["arms"]:
        measured.append(columns(arm["arm"], arm["state"], arm["detail"]))
    section("MEASURED", measured)
    print("", file=stream)
    section("EXPLAINED", [columns(row["code"],
                                  "suppresses" if row["suppresses"] else "does not suppress",
                                  row["detail"])
                          for row in answer["explanations"]])
    print("", file=stream)
    knobs = [columns(name, "set" if was else "default",
                     duration_text(answer["floor"]) if name.endswith("FLOOR")
                     else f"{number(answer['sustain'])}x")
             for name, was in sorted(answer["knobs"].items())]
    section("SETTINGS", knobs)
    print("", file=stream)
    print("This is a DETECTOR, never a target: a steady or rising rate produces no "
          "output at all,", file=stream)
    print("nothing here can gate work, and nothing is written to disk. See the "
          "module docstring for", file=stream)
    print("what this metric would reward if somebody gamed it.", file=stream)
    return answer["verdict"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", required=True, help="the run's .git/lcars directory")
    parser.add_argument("--now", type=int, default=None,
                        help="the clock to measure against (default: LCARS_NOW, else real)")
    parser.add_argument("command", choices=("report", "finding"))
    args = parser.parse_args(argv)
    now = args.now
    if now is None:
        raw = os.environ.get("LCARS_NOW") or ""
        now = int(raw) if raw.lstrip("-").isdecimal() else int(
            datetime.now(timezone.utc).timestamp())
    if args.command == "report":
        render(assess(args.root, now))
        return 0
    found = finding(args.root, now,
                    os.environ.get("LCARS_SELF_CMD") or "lcars-ech")
    if found is None:
        return 0
    # NUL-separated, exactly the shape `stalled_alarms` already reads from
    # `stalled-alarms.py`, so the one caller needs no new parsing.
    for field in ("mission", "what", "why", "command", "rollback", "rec"):
        sys.stdout.write(found[field] + "\0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
