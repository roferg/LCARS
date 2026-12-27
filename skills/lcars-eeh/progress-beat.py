"""Model-free cadence text for the orchestrator to paste into the chat.

S444: a three-tier beat, replacing the single FINISHED/RUNNING/LEFT/WAITING
ON/NEXT BEAT format. The captain's own design (agreed line by line, rejecting
a single-mission first draft because a run can hold a dozen missions):

  TIER 1 - a one-line liveness tick, on the clock, ONLY when nothing changed.
  TIER 2 - a full card, on a MEANINGFUL CHANGE or every ~2h of silence.
  TIER 3 - a NEEDS YOU card, IMMEDIATE, never suppressed, never collapsed
           into a tick. Several asks batch into ONE card.

Every tier leads with YOU - "do I need to do anything?" - and every portfolio
count is RUN-WIDE (missions/tickets/bugs), never a single mission's wave
numbers mistaken for the headline. Nothing here is a new ledger: every field
is read from autopilot.json, mission state.json, waves.json, events.jsonl and
xo/verdict.json, all already recorded by the rest of the harness.
"""
from datetime import datetime, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import re
import runpy
import sys


CLOCK = runpy.run_path(str(Path(__file__).with_name("standup-clock.py")))
read = CLOCK["read"]
timestamp = CLOCK["timestamp"]
STAGES = ("align", "research", "validate", "plan", "plan-review",
          "schedule", "implement", "verify", "done")
BOARD = runpy.run_path(str(Path(__file__).with_name("board.py")))

# TIER 2's "every ~2h if nothing changed" fallback. Deliberately NOT the run's
# configured chat `cadence` (which drives the Tier 1 liveness tick and can be
# set to minutes) - this is the captain's own stated ceiling on how long he
# goes without a full picture, independent of how chatty the liveness tick is.
TIER2_FALLBACK_SECONDS = 2 * 3600

LABEL_WIDTH = 10  # "RUNNING   ", "NEXT UP   ", "BLOCKED   " - one hanging indent


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clock_text(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%H:%M")


def elapsed_text(seconds):
    """'11h 22m' / '45m' - the run's own age, never a commitment about anything."""
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes = remainder // 60
    if hours and minutes:
        return f"{hours}h {minutes}m"
    if hours:
        return f"{hours}h"
    return f"{minutes}m"


def eta_text(seconds):
    """'~25m' / '~1h' - always a GUESS, so always tilde-prefixed. None in, None
    out. S444 fix round 3 (D7): a NEGATIVE value means the stage has already
    run longer than its own measured median - that is OVERDUE, not "about to
    finish", so it is never clamped to a reassuring near-zero guess (10h
    elapsed against a 2h median used to read "~1m", the same text a
    healthy, nearly-finished stage gets)."""
    if seconds is None:
        return None
    seconds = int(seconds)
    if seconds < 0:
        return f"OVERDUE by {elapsed_text(-seconds)}"
    if seconds < 90:
        return "~1m"
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"~{hours}h{minutes}m"
    if hours:
        return f"~{hours}h"
    return f"~{minutes}m"


def clean(text):
    return " ".join(str(text).split())


# S452 (2026-12-22): the captain reversed test_24/25's own original ruling
# ("a title is NEVER truncated" - S444) after a 109-char title rendered at
# full length inside this card's 60-char border, and a comma-joined "still
# working" line (separately bounded by STILL_WORKING_MAX below) hit 284
# characters - seven wrapped lines on a phone. This budget is a CARD
# rendering choice ONLY: this module never writes a Mission's own record
# (state.json), and the themed HTML/chat standup (lcars-standup/standup.py)
# reads `title` straight off state.json, never through this module - so the
# full name the captain typed is never lost, only ever shortened on the one
# surface that has to be read in four seconds on a phone.
CARD_TITLE_MAX = 60


def card_title(text):
    text = clean(text)
    if len(text) <= CARD_TITLE_MAX:
        return text
    return text[:CARD_TITLE_MAX - 1].rstrip() + "…"


def name(mid, state):
    title = clean(state.get("title") or "") if isinstance(state, dict) else ""
    return card_title(title) if title else mid


# ---------------------------------------------------------------------------
# Reading what is already recorded. Nothing below writes a new ledger; it
# reads waves.json, events.jsonl and xo/verdict.json the way lcars-standup
# already does, but leniently (a missing or unreadable file is "not recorded",
# never a crash - this runs on every heartbeat and must survive a half-written
# file exactly the way Leg B's scope_roots fix made an absent `missions` key
# an ordinary empty state rather than corruption).
# ---------------------------------------------------------------------------

def _read_jsonl(path):
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def mission_tickets(root, mid):
    """{'green': g, 'total': t, 'wave': 'K/N'} from waves.json + events.jsonl, or None."""
    waves_path = root / "missions" / mid / "waves.json"
    try:
        waves = json.loads(waves_path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(waves, list) or not waves:
        return None
    green_ids = {event["ticket"] for event in _read_jsonl(root / "missions" / mid / "events.jsonl")
                 if event.get("type") == "ticket_green" and isinstance(event.get("ticket"), str)}
    total = green = 0
    current_wave = None
    for index, wave in enumerate(waves):
        tickets = wave.get("tickets") if isinstance(wave, dict) else None
        if not isinstance(tickets, list):
            continue
        wave_complete = True
        for ticket in tickets:
            tid = ticket.get("id") if isinstance(ticket, dict) else None
            if not isinstance(tid, str):
                continue
            total += 1
            if tid in green_ids:
                green += 1
            else:
                wave_complete = False
        if current_wave is None and not wave_complete:
            current_wave = index + 1
    if current_wave is None:
        current_wave = len(waves)
    return {"green": green, "total": total, "wave": f"{current_wave}/{len(waves)}"}


def mission_live_check(root, mid):
    """True (all targets passed) / False (a target failed) / None (not recorded)."""
    path = root / "missions" / mid / "live-check/checks.json"
    try:
        checks = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(checks, list) or not checks:
        return None
    verdicts = [check.get("target", {}).get("verdict") for check in checks
                if isinstance(check, dict)]
    if not verdicts or any(v is None for v in verdicts):
        return None
    return all(v == "pass" for v in verdicts)


# ---------------------------------------------------------------------------
# S471 — THE REPORT SAYS WHAT WAS LOOKED AT.
#
# The captain's sentence had four clauses: "have you been validating and taking
# pictures AND INCLUDING THAT IN THE REPORTS?" S464 built the first three. It
# writes a per-clause record to `missions/<m>/live-check/done-line.json`, copies
# its `exercised` summary to `liveChecks.<m>.doneLine` on the run record, and
# opens a picture obligation per chunk that reaches the gate. NONE OF IT REACHED
# HIM UNLESS HE RAN A VERB. That is row 62's outbox shape a third time — the
# obligation exists, the evidence exists, and nothing carries it to the person
# who asked.
#
# ⚠ THE RECORD IS THE SOURCE, NOT THE SUMMARY. `liveChecks.<m>.doneLine` is a
# COPY written by `live-check done`; the file on disk is what `reverify` re-reads
# and is the only place the per-clause ROUTING lives (the `exercised` summary has
# no routing field at all). Row 61's rule — every figure comes from the record,
# never composed by hand — means reading the record.
#
# ⚠ AND IT IS ADDED TO WHAT IS RENDERED WITHOUT WIDENING WHAT IS DEDUPED ON.
# `needs_you_signature` is `json.dumps([(kind, mission, headline)])` and nothing
# else; `batch_items` keys on `(kind, run, rec)`. So this lands in a NEW item key
# (`looked`) and NEVER in `headline`, `rec` or `run`. Two measured reasons:
#   * several suites assert those headlines VERBATIM — S464 learned it one file
#     over, where rewording a queue receipt from "publish queue busy" to
#     "publish-queue busy" broke `standup-publish-queue` test_9, because the
#     wording WAS the contract;
#   * the headline IS the dedupe payload, and row 62's S457 measured a gate
#     re-raising itself SEVENTEEN times because its text embedded a growing
#     count, so the signature changed every tick. The picture obligation's AGE
#     below changes every tick by construction — putting it in the headline would
#     turn one obligation into a notification every cadence, which is the defect
#     this session exists downstream of, not a feature.
# `test_dedupe_signature_is_byte_identical_with_and_without_a_look` and
# `test_an_outstanding_picture_obligation_is_raised_once_not_once_per_cadence`
# hold both halves.
# ---------------------------------------------------------------------------

_DONE_LINE = None
_DONE_LINE_LOAD_TRIED = False


def done_line_module():
    """One lazy load of S464's module; None when this sandbox has no sibling.

    Lazy and optional for the same reason `lcars-standup/standup.py:beat()` is:
    some suites copy a single skills/* directory into an isolated sandbox, and a
    beat that crashed because an OPTIONAL reading could not be taken would be a
    worse failure than the reading being absent. It is loaded rather than
    re-implemented because the obligation's "which row is outstanding" and
    "whose age cannot be told, which is overdue, not fine" rules are S464's, and
    a second copy of a rule is how two surfaces start disagreeing.
    """
    global _DONE_LINE, _DONE_LINE_LOAD_TRIED
    if not _DONE_LINE_LOAD_TRIED:
        _DONE_LINE_LOAD_TRIED = True
        path = Path(__file__).with_name("done-line.py")
        if path.is_file():
            try:
                _DONE_LINE = runpy.run_path(str(path))
            except Exception:
                _DONE_LINE = None
    return _DONE_LINE


def mission_done_line(root, mid):
    """S464's per-clause record for one mission, or None when nothing looked.

    LENIENT BY DESIGN, and the control that proves it matters is
    `test_a_run_with_no_done_line_record_renders_exactly_as_it_does_today`: a
    run whose work order states no done-line, or whose record is absent or
    unreadable, must render the card it renders today — no new line, no new
    dedupe field. An absent record is not a claim that nothing was looked at;
    `due`'s plan line is the surface that already says nobody has looked, and it
    reaches the agent, not this card.
    """
    path = root / "missions" / mid / "live-check/done-line.json"
    try:
        record = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or not isinstance(record.get("clauses"), list):
        return None
    if not record.get("clauses"):
        return None
    return record


def picture_rows(root):
    """Every picture-obligation row, or None when the queue cannot be read.

    None and not [] — an empty list here is the claim "nothing is owed", and
    this module is not allowed to make a claim it did not measure (row 63's
    standing rule, and the exact distinction `lcars-standup`'s `needs_you`
    already draws between absent and empty).
    """
    module = done_line_module()
    if not module:
        return None
    try:
        return module["queue_rows"](root)
    except Exception:
        return None


def picture_obligation(rows, mid):
    """The outstanding row for one mission, or None. Never a guess."""
    module = done_line_module()
    if not module or rows is None:
        return None
    outstanding = module["OUTSTANDING"]
    for row in rows:
        if isinstance(row, dict) and row.get("mission") == mid \
                and row.get("status") in outstanding:
            return row
    return None


def obligation_age_text(row, now):
    """'owed for 3h 12m since <stamp>' — or that the age CANNOT BE TOLD.

    S464's own rule, kept rather than softened: an obligation whose age cannot
    be computed is OVERDUE, not fine. A row with no readable `queuedAt` says so
    in those words instead of rendering a reassuring blank.
    """
    stamp = row.get("queuedAt")
    try:
        age = now - timestamp(stamp)
    except (TypeError, ValueError, OSError, OverflowError):
        age = None
    if age is None:
        return (f"owed since {stamp or 'an unknown time'}, and its AGE CANNOT BE TOLD, "
                "which is overdue, not fine")
    if age < 0:
        # NOT folded into "cannot be told": a stamp AHEAD of this tick is a
        # different fault with a different repair (a clock, not a missing
        # field), and collapsing the two would hand a reader the wrong thing to
        # go and fix. Still outstanding either way.
        return (f"owed since {stamp}, which is AHEAD OF THIS TICK by "
                f"{elapsed_text(-age)} — a clock disagrees somewhere, and the "
                "obligation is outstanding regardless")
    return f"{elapsed_text(age)}, since {stamp}"


# A chat card is text. It cannot carry an image, and S471's rule is that where a
# destination cannot carry one it SAYS SO and names the one that can, rather than
# degrading silently into a list of filenames — which is what the captain already
# refused once, when row 62's capstone produced eleven real product screenshots
# and he still had to be handed them by hand.
# ⚠ AND IT IS KEPT SHORT, BECAUSE THE LENGTH WAS MEASURED. The first draft of
# this sentence rendered at 176 characters inside a 60-character card border -
# three wrapped lines on a phone for one line of a card whose whole job is to be
# read in four seconds. That is S452's measured defect exactly (a comma-joined
# "still working" line at 284 characters, seven wrapped lines), so it is not
# repeated here: the SHORT form goes on the card, the reasoning stays in this
# comment, and `looked_card_lines` wraps whatever is left.
CHAT_CANNOT_CARRY_AN_IMAGE = "pictures: in the published standup page (a card is text)"


CARD_WIDTH = 60
LOOKED_LABEL = "LOOKED"


def looked_card_lines(looked, label=LOOKED_LABEL, width=CARD_WIDTH):
    """The look, wrapped to the card's own border with a hanging indent.

    ⚠ MEASURED, NOT ASSUMED. Before this existed the longest rendered line was
    176 characters inside a 60-character border - and the module's own S452 note
    says exactly why that is a defect: this card "has to be read in four seconds
    on a phone", and a 284-character line there measured as seven wrapped lines.
    The REC line at HEAD is long too and the captain accepted it, so this is not
    a rule about every line; it is a bound on the lines THIS session added, in
    the one place that is a presentation choice. Nothing is dropped - a long line
    wraps, it never truncates, because a truncated verdict is a verdict nobody
    can act on.

    ⚠ AND IT BREAKS A LONG TOKEN, NOT JUST A LONG LINE. The first version wrapped
    on SPACES only, so any single token wider than `room` sailed straight through
    the border untouched - measured at 105 characters for a captain-written
    `done_when` clause id and 89 for a routed bug-mission id, inside a
    60-character card. The ids LCARS mints are short (`lcars-YYYYMMDD-NNN-fp`,
    and `d1..dn` for default clauses) so the overflow needs a hand-written one -
    but the captain WRITES the done-line, so it is a reachable input, not a
    theoretical one. A token too wide for the border is split across lines
    instead, which still drops nothing: every character is on the card, and the
    card stays inside its own frame.
    """
    pad = " " * (6 + len(label) + 1)
    room = max(20, width - len(pad))
    out = []
    for line in looked:
        words, current = str(line).split(), ""
        for word in words:
            while len(word) > room:
                # Split the oversized token itself. Flush whatever is buffered
                # first so the pieces stay in order.
                if current:
                    out.append(current)
                    current = ""
                out.append(word[:room])
                word = word[room:]
            if current and len(current) + 1 + len(word) > room:
                out.append(current)
                current = word
            else:
                current = f"{current} {word}" if current else word
        out.append(current)
    return [(f"      {label} " if index == 0 else pad) + text
            for index, text in enumerate(out)]


def looked_lines(record, obligation, now):
    """What was looked at, as the card's own lines. Every figure off the record.

    Per chunk, exactly what S471 was filed for: the per-clause verdicts, the
    viewports WITH THEIR MEASURED DIMENSIONS (the declared size and the size the
    shot actually measured, because a shot of the wrong dimensions is not a shot
    of that viewport), how many actions were driven, what was routed and down
    which channel, and — when a picture obligation is outstanding — that it is
    outstanding and how old.
    """
    lines = []
    clauses = record["clauses"]
    judged = [c for c in clauses if c.get("verdict")]
    verdicts = " · ".join(
        f"{c.get('id')} {'FAIL' if c.get('verdict') == 'fail' else c.get('verdict')}"
        for c in judged) or "no clause carries a verdict"
    lines.append(f"{len(judged)}/{len(clauses)} done-line clauses judged: {verdicts}")

    declared = record.get("viewports")
    declared = declared if isinstance(declared, list) else []
    measured, shot_at = {}, set()
    for clause in clauses:
        for shot in clause.get("screenshots") or []:
            if not isinstance(shot, dict):
                continue
            # A SHOT IS RECORDED EVEN WHEN ITS DIMENSIONS ARE NOT. Tracked
            # separately from `measured` on purpose - see the wording below.
            shot_at.add(shot.get("viewport"))
            size = shot.get("measured") or {}
            if type(size.get("width")) is int and type(size.get("height")) is int:
                measured.setdefault(shot.get("viewport"), set()).add(
                    f"{size['width']}x{size['height']}")
    views = []
    for view in declared:
        if not isinstance(view, dict):
            continue
        want = f"{view.get('name')} {view.get('width')}x{view.get('height')}"
        shots = sorted(measured.get(view.get("name")) or [])
        # ⚠ THREE STATES, NOT TWO. A shot with no MEASURED block is not the same
        # fact as NO SHOT, and saying "NO SHOT RECORDED AT THIS VIEWPORT" about a
        # screenshot that is on disk is this card telling the captain something
        # untrue - two lines above its own "N screenshot(s) recorded". It also
        # DISAGREED with `standup.py:clause_shot_lines`, which says "dimensions
        # not recorded" on the identical record: row 61's rule is that the same
        # facts render in the same words on every surface, so this branch now
        # uses the same words. Today's `check_screenshot` always writes
        # `measured`, but S473 is chartered to keep the measurement and remove
        # its power to refuse, which produces exactly this record.
        if shots:
            views.append(want + " shot " + ", ".join(shots))
        elif view.get("name") in shot_at:
            views.append(want + " (shot recorded, dimensions not recorded)")
        else:
            views.append(want + " (NO SHOT RECORDED AT THIS VIEWPORT)")
    # ⚠ S473 FIX ROUND 1 — A SHOT KEYED TO NOTHING THE WORK ORDER DECLARED IS
    # STILL A SHOT. S473 removed the two refusals that made a missing or
    # undeclared viewport name illegal, so such a shot now reaches this card —
    # and this loop, which keys only off `declared`, rendered it NOWHERE while
    # the tally below still counted it. The card then said "(NO SHOT RECORDED AT
    # THIS VIEWPORT)" at EVERY viewport two lines above its own "1 screenshot(s)
    # recorded": the same self-contradiction the branch above was rewritten to
    # stop telling. `standup.py:clause_shot_lines` already renders these as
    # "viewport not recorded", so the card now says it in the same words.
    for name in sorted(shot_at - {view.get("name") for view in declared
                                  if isinstance(view, dict)},
                       key=lambda value: (value is None, str(value))):
        sizes = sorted(measured.get(name) or [])
        where = name if isinstance(name, str) and name.strip() \
            else "viewport not recorded"
        views.append(where + (" shot " + ", ".join(sizes) if sizes
                              else " (shot recorded, dimensions not recorded)"))
    source = record.get("viewportsSource")
    if views:
        lines.append(f"viewports {source or 'source not recorded'}: " + "; ".join(views))

    actions = sum(len(c.get("actions") or []) for c in clauses)
    shots = sum(len(c.get("screenshots") or []) for c in clauses)
    lines.append(f"{actions} action(s) driven, {shots} screenshot(s) recorded")
    # ⚠ S473 FIX ROUND 1 — THE RECEIPT REACHES THIS CARD TOO. A clause may now
    # declare `visualSurface: false` with a reason, and without this the card
    # read WORSE than silence: it asserted "(NO SHOT RECORDED AT THIS VIEWPORT)"
    # against a passing clause that had honestly said it has nothing to look at
    # and named what it exercised instead. The gate, the `exercised` readout,
    # `ech.sh report` and the published page all carry the receipt; this is the
    # fourth surface, and the one he reads in chat while the run is still going.
    for clause in clauses:
        if clause.get("visualSurface") is False or clause.get("noPictureReason"):
            lines.append(
                f"{clause.get('id')} NO VISUAL SURFACE DECLARED: "
                + (clause.get("noPictureReason")
                   or "NO REASON RECORDED, WHICH IS A SILENT SKIP"))
    lines.append(CHAT_CANNOT_CARRY_AN_IMAGE)

    for clause in clauses:
        routing = clause.get("routing")
        if not isinstance(routing, dict):
            continue
        filed = routing.get("mission")
        filing = routing.get("filing")
        where = (f"filed as {filed}" if filing == "filed" and filed else
                 "FILING REFUSED, nothing is on disk" if filing == "refused" else
                 "NO FILED MISSION IS ON DISK FOR IT — `file-bug` prints 'no bug "
                 "mission was filed' for bugs it DID file, so confirm with `lcars "
                 "status` before re-filing")
        lines.append(f"{clause.get('id')} → {routing.get('channel')}: {where}")

    if obligation is not None:
        lines.append(f"PICTURES OWED ({obligation.get('status')}): "
                     + obligation_age_text(obligation, now))
    return lines


def mission_verdict(root, mid):
    """Number One's own recorded recommendation, or None - never invented here."""
    path = root / "missions" / mid / "xo/verdict.json"
    try:
        verdict = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(verdict, dict) or not verdict.get("recommendation"):
        return None
    return verdict


def stage_durations(root, mids):
    """{stage: [completed-durations-seconds]} from this run's own events.jsonl files.

    A stage's ETA is a GUESS off the run's own measured history, never a
    canned number - and with fewer than two completions for a stage, there is
    no guess to make (the ETA rule below leaves it ABSENT rather than invented).
    """
    durations = {}
    for mid in mids:
        starts = {}
        for event in _read_jsonl(root / "missions" / mid / "events.jsonl"):
            stage, ts, kind = event.get("stage"), event.get("ts"), event.get("type")
            if not isinstance(stage, str) or type(ts) not in (int, float):
                continue
            if kind == "stage_start":
                starts[stage] = ts
            elif kind == "stage_done" and stage in starts:
                durations.setdefault(stage, []).append(ts - starts.pop(stage))
    return durations


def eta_seconds(stage_durs, stage, elapsed):
    """The remaining guess, or - S444 fix round 3 (D7) - a NEGATIVE amount
    when `elapsed` already exceeds the measured median: that is the stage
    running overdue, a fact `eta_text` must be able to see and say rather
    than one clamped away here before it ever reaches rendering."""
    samples = sorted(stage_durs.get(stage) or [])
    if len(samples) < 2 or elapsed is None:
        return None
    n = len(samples)
    median = samples[n // 2] if n % 2 else (samples[n // 2 - 1] + samples[n // 2]) / 2
    return median - elapsed


def stage_elapsed(state, now):
    since = state.get("stageStartedAt", state.get("created"))
    if since is None:
        return None
    try:
        return max(0, now - timestamp(since))
    except (ValueError, TypeError):
        return None


def answer_latency_seconds(run):
    """The captain's own recorded answer latency this run - a cost GUESS, same rule as ETA."""
    samples = []
    for question in (run.get("questions") or {}).values():
        if not isinstance(question, dict):
            continue
        raised, answered = question.get("raisedAt"), question.get("answeredAt")
        if type(raised) in (int, float) and type(answered) in (int, float) and answered >= raised:
            samples.append(answered - raised)
    if len(samples) < 2:
        return None
    samples.sort()
    n = len(samples)
    return samples[n // 2] if n % 2 else (samples[n // 2 - 1] + samples[n // 2]) / 2


def snapshot(root, run, live):
    board = BOARD["records"](root, run)
    owned = {mid: row["state"] for mid, row in board.items()
             if row["chunk"] is not None and row["kind"] == "live"}
    broken = {mid: row["reason"] for mid, row in board.items()
              if row["chunk"] is not None and row["kind"] == "broken"}
    # S452 (2026-12-22): the captain reversed this module's own prior
    # inclusion of a foreign LIVE-stranded Mission (verify/awaitingHuman,
    # chunk is None) in the beat's BLOCKED line. His standing instruction,
    # given twice: he does not read other jobs' state - and a red BLOCKED
    # line naming an id he has no authority over and cannot act on is
    # exactly that. `lcars-ech survey` still reports foreign stranded work
    # in its own SOMEONE ELSE'S section (board.py, untouched) - that is
    # survey's job, unchanged. A foreign BROKEN record stays here: it is
    # not "someone else's live work in progress", it is a structurally
    # broken record (unreadable state, missing retirement.json) found while
    # walking every Mission directory this repo has, the same BROKEN
    # finding `survey` itself reports - see
    # test_broken_unscoped_reference_is_a_finding_without_granting_ownership,
    # which locks exactly this half and is unchanged by this fix.
    foreign = {mid: "BROKEN: " + row["reason"] for mid, row in board.items()
               if row["chunk"] is None and row["kind"] == "broken"}
    # S444 fix round 2 (D12, count half): a mission's own ticket history
    # (waves.json/events.jsonl) is a file SEPARATE from its state.json, so a
    # broken state.json (unreadable or an invalid `stage`) does not make its
    # recorded ticket progress unreadable too - read it for `broken` mids as
    # well as `owned` ones, so a broken record's tickets never silently
    # vanish from the portfolio's "N of M tickets green" count.
    tickets = {mid: info for mid in (set(owned) | set(broken))
               if (info := mission_tickets(root, mid)) is not None}
    verdicts = {mid: verdict for mid in owned
                if (verdict := mission_verdict(root, mid)) is not None}
    live_checks = {mid: check for mid in owned
                   if (check := mission_live_check(root, mid)) is not None}
    # S471: the per-clause record goes in its OWN key. `liveChecks` here is this
    # module's own True/False/None reading of `live-check/checks.json` (several
    # suites assert exactly that shape), and the run record's `liveChecks.<m>`
    # object is a different thing with the same name - widening either one would
    # be the kind of collision this file has already paid for once.
    done_lines = {mid: record for mid in owned
                  if (record := mission_done_line(root, mid)) is not None}
    return {"missions": owned, "delegates": run.get("delegates") or {},
            "questions": run.get("questions") or {}, "live": sorted(live),
            "foreignStranded": foreign, "brokenOwned": broken,
            "tickets": tickets, "verdicts": verdicts, "liveChecks": live_checks,
            "doneLines": done_lines, "pictureRows": picture_rows(root),
            "stageDurations": stage_durations(root, owned)}


def save(path, value):
    pending = path.with_suffix(".new")
    try:
        pending.write_text(json.dumps(value) + "\n")
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def pending_beats(root):
    run = read(root / "autopilot.json")
    if "startedAt" not in run:
        return []
    scope = "run:" + str(run["startedAt"])
    return [beat for beat in read(root / "autopilot/progress-beat.json").get("beats", [])
            if beat["scope"] == scope and beat.get("deliveredAt") is None]


def unmet(root):
    beats = pending_beats(root)
    if not beats:
        return ""
    selfcmd = os.environ.get("LCARS_SELF_CMD") or "lcars-ech"
    return (f"unmet chat progress beat obligation: {len(beats)} due, not delivered; "
            f"run `{selfcmd} progress-beat`, paste each block in chat, then "
            f"`{selfcmd} progress-beat delivered <id>` after each paste")


def show(root):
    selfcmd = os.environ.get("LCARS_SELF_CMD") or "lcars-ech"
    for beat in pending_beats(root):
        print(f"DUE CHAT BEAT [{beat['id']}] -- paste the block, then "
              f"`{selfcmd} progress-beat delivered {beat['id']}`.")
        if beat.get("body"):
            print(beat["body"])
        else:
            print(f"Composition is pending; run `{selfcmd} stalled` to retry it.")


def delivered(root, bid):
    path = root / "autopilot/progress-beat.json"
    if not path.exists():
        raise ValueError(f"no due chat beat {bid!r}")
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        saved = read(path)
        scope = "run:" + str(read(root / "autopilot.json").get("startedAt"))
        beat = next((beat for beat in saved.get("beats", [])
                     if beat["id"] == bid and beat["scope"] == scope), None)
        if beat is None or not beat.get("body"):
            raise ValueError(f"no composed, due chat beat {bid!r} in this run")
        if beat.get("deliveredAt") is None:
            beat["deliveredAt"] = int(CLOCK["now"]())
            save(path, saved)
        print(f"DELIVERED CHAT BEAT [{bid}].")


# ---------------------------------------------------------------------------
# Portfolio arithmetic. Every count below is RUN-WIDE - the exact thing the
# captain rejected the single-mission first draft over - and a single
# mission's own wave/ticket numbers appear ONLY inside its RUNNING row.
# ---------------------------------------------------------------------------

def portfolio_counts(run, current):
    states = current["missions"]
    scope = run.get("scope") if isinstance(run.get("scope"), list) else None
    # S450 (captain-visible number #1): the declared work order `scope` can
    # be SMALLER than the actual mission roster once a bug is filed against
    # it mid-run (a bug Mission is never added to that declared list) - a
    # bare `len(scope)` then undercounts the denominator while `done` below
    # still counts every actually-done mission, bugs included, producing
    # the self-contradicting "6 of 5 missions done" this round measured
    # (the HTML standup's own scope is every mission DIRECTORY, so it never
    # has this gap - see work_breakdown in standup.py). The denominator
    # must never read smaller than the roster whose done-ness it is
    # dividing, so it is the larger of the two counts, never a silent clamp
    # down to the declared plan.
    total = max(len(scope), len(states)) if scope else len(states)
    done = sum(1 for state in states.values() if state.get("stage") == "done")
    # S444 fix round 3 (D8): a mission with `paused: true` (what lcars-pause
    # writes) is not advancing - it is deliberately stopped at a safe
    # boundary until the captain resumes it - so it must not be counted
    # "running" just because its driver is still a live process. It still
    # occupies its scope slot, so excluding it here correctly falls through
    # to `queued` below by the same arithmetic-default reasoning a BROKEN
    # record already relies on.
    running = sum(1 for mid in current["live"] if states.get(mid, {}).get("stage") != "done"
                  and not states.get(mid, {}).get("paused"))
    # A BROKEN mission still occupies a scope slot and is neither done nor
    # running, so it counts as "queued" here by arithmetic default - this
    # is deliberate (an earlier round's own fix: a broken record must never
    # silently zero out the run's outstanding work). What the earlier round
    # left unfixed is `tier2`'s NEXT UP line flatly contradicting this
    # count with "nothing queued" when the gap is entirely broken records -
    # that reconciliation (D12) happens at render time, below, reading the
    # SAME `brokenOwned`, never by changing this count.
    queued = max(0, total - done - running)
    tickets = current.get("tickets") or {}
    tickets_green = sum(info["green"] for info in tickets.values())
    tickets_total = sum(info["total"] for info in tickets.values())
    bugs = [mid for mid, state in states.items() if state.get("type") == "bug"]
    bugs_blocking = sum(1 for mid in bugs if states[mid].get("stage") != "done")
    return {"done": done, "running": running, "queued": queued, "total": total,
            "ticketsGreen": tickets_green, "ticketsTotal": tickets_total,
            "bugsFiled": len(bugs), "bugsBlocking": bugs_blocking}


def blocked_entries(current):
    """Mine-broken records, plus foreign records that are BROKEN (not merely
    someone else's live work) - read-only findings, no authority over the
    foreign ones. S452 (2026-12-22): a Mission merely STRANDED at verify or
    awaitingHuman in someone else's job no longer appears here - see the
    `foreign` comment in `snapshot` for why; `foreignStranded` below now only
    ever holds foreign BROKEN entries, already prefixed "BROKEN: ".
    """
    entries = [f"{mid}: BROKEN: {clean(reason)}"
               for mid, reason in (current.get("brokenOwned") or {}).items()]
    for mid, title in (current.get("foreignStranded") or {}).items():
        entries.append(f"{mid}: {clean(title)} (not this job; no authority)")
    return entries


def running_rows(run, current, now):
    states = current["missions"]
    durations = current.get("stageDurations") or {}
    rows = []
    for mid in current["live"]:
        state = states.get(mid)
        if not state or state.get("stage") == "done":
            continue
        stage = state.get("stage", "unknown")
        info = (current.get("tickets") or {}).get(mid)
        elapsed = stage_elapsed(state, now)
        eta = eta_text(eta_seconds(durations, stage, elapsed))
        row = name(mid, state) + "  " + stage
        if info and info.get("wave"):
            row += "  wave " + info["wave"]
        if eta:
            row += "  " + eta
        rows.append(row)
    return rows


def queued_names(run, current):
    states = current["missions"]
    broken = set(current.get("brokenOwned") or {})
    live = set(current["live"])
    names = [name(mid, state) for mid, state in states.items()
             if state.get("stage") != "done" and mid not in live and mid not in broken]
    missions_by_unit = run.get("missions") if isinstance(run.get("missions"), dict) else {}
    scope = run.get("scope") if isinstance(run.get("scope"), list) else []
    for unit in scope:
        binding = missions_by_unit.get(unit) if isinstance(missions_by_unit, dict) else None
        if not isinstance(binding, dict) or not binding.get("id"):
            names.append(unit)
    return names


def _pending_merge_missions(run, current):
    """RUNNING missions whose next stage transition is INTO verify, under a
    `wait` merge policy - the ONE set of future MERGE needs this module
    knows about. Anything else either needs no captain action (merge_policy
    merge) or is already a needs-you item (needs_you_items' own verify-stage
    check) and so is a CURRENT need, not a future one.

    `next_merge_eta` and `you_line_tier2`'s no-ETA fallback both read this
    SAME set (S444 fix round 2, D5) rather than each re-deriving it, so they
    can never name a different number of pending merges on one card.
    """
    policy = (run.get("workOrder") or {}).get("merge_policy")
    if policy != "wait":
        return []
    states = current["missions"]
    return [mid for mid in current["live"] if states.get(mid, {}).get("stage") == "implement"]


def next_merge_eta(run, current, now):
    """The soonest 'will need you' moment this beat can honestly guess, or None."""
    durations = current.get("stageDurations") or {}
    etas = []
    for mid in _pending_merge_missions(run, current):
        elapsed = stage_elapsed(current["missions"][mid], now)
        remaining = eta_seconds(durations, "implement", elapsed)
        if remaining is not None:
            etas.append(remaining)
    if not etas:
        return None
    return len(etas), min(etas)


def you_line_tier2(run, current, now):
    """S444 fix round 2 (D5): a negative YOU must never be the bare constant
    "Nothing needed." when there is a knowable next thing - it names the
    next thing and, when the ETA machinery has enough history to guess,
    roughly when. Falling through this chain is a chain of HONEST
    refusals, never an invented time: a pending merge with no recorded
    history says so plainly rather than a fabricated ETA, and a broken
    record (D12, the YOU half) is named rather than silently passed over.
    """
    found = next_merge_eta(run, current, now)
    if found is not None:
        count, seconds = found
        noun = "merge" if count == 1 else "merges"
        if seconds < 0:
            # D7 - the same overdue fact, said as a sentence rather than
            # "will, in OVERDUE by 8h" (which eta_text's own phrasing would
            # read as backwards grammar glued onto "will, in").
            verb = "is" if count == 1 else "are"
            return (f"Nothing needed. Next: {count} {noun} {verb} running longer than "
                    f"its own measured median — OVERDUE by {elapsed_text(-seconds)}.")
        return f"Nothing needed. Next: {count} {noun} will, in {eta_text(seconds)}"
    pending = len(_pending_merge_missions(run, current))
    if pending:
        noun = "merge" if pending == 1 else "merges"
        return (f"Nothing needed. Next: {pending} {noun} pending, no ETA yet "
                "(not enough recorded history this run).")
    broken = len(current.get("brokenOwned") or {})
    if broken:
        noun, verb = ("record", "needs") if broken == 1 else ("records", "need")
        return f"Nothing needed. {broken} broken {noun} {verb} a look (see BLOCKED)."
    return "Nothing needed."


# ---------------------------------------------------------------------------
# NEEDS YOU - Tier 3. Each item carries a REC (mandatory, with its reason and,
# when there genuinely is none, saying so and why) and a RUN (the one
# recorded command). Nothing here is invented: the command is the one already
# recorded for the question (write_pending's own `command` field) or the
# approve path already named by lcars-ech survey for a `wait` merge policy.
#
# Number One's own recorded verdict is the best source for REC and is always
# preferred when one exists. But the captain runs Number One OFF, so its
# absence is the NORMAL case, not the exceptional one (S444 fix round 1).
# "Number One did not evaluate this question (or is off)" is a non-answer
# that happened to satisfy "REC is never blank" while telling him nothing -
# the fix is to derive a real recommendation from the SAME recorded facts the
# MERGE item already uses (ticket green/total, live check), classified by the
# recorded gate's own wording. When no recognised class and no ticket data
# exist, REC falls back to naming what is MISSING to recommend - never who
# failed to evaluate.
# ---------------------------------------------------------------------------

# Recorded `what` texts this module knows how to reason about. Matched by
# substring against the question's own recorded wording - never a new field,
# never a lookup into a subsystem the captain can switch off.
_DRIVERLESS_RE = re.compile(r"no live driver and no gate|workers alive and no gate set")
_CEILING_RE = re.compile(r"failed its proof gates after (\d+) session", re.IGNORECASE)

# S444 fix round 3 (D3): the three wordings a fresh tester actually filed
# using the factory's OWN exact recorded text from real write_pending call
# sites (ech.sh `land`'s refused-merge and logged-bug-blocks-land paths, and
# `cmd_waiter`'s drive-failure cap) - all three fell through to the generic
# "No recommendation recorded" boilerplate before this round, because only
# the driverless class above was ever classified.
_DRIVE_FAILS_RE = re.compile(r"has failed (\d+) drives? in a row \(last exit (-?\d+)\)")
_MERGE_REFUSED_RE = re.compile(r"^LCARS refused to merge \S+ \(approve exit (-?\d+)\): (.+)$")
_LOGGED_BUG_RE = re.compile(r"cannot be landed: its logged bug Mission\(s\) (.+) are still open\.")


def _mission_ticket_fraction(current, mid):
    info = (current.get("tickets") or {}).get(mid) if mid else None
    if not isinstance(info, dict):
        return None, None
    return info.get("green"), info.get("total")


def _driverless_rec(current, mid):
    """A worker is not advancing anything - say how far it got and what
    re-driving costs, from the SAME ticket counts the MERGE item reads."""
    stage = current["missions"].get(mid, {}).get("stage") if mid else None
    green, total = _mission_ticket_fraction(current, mid)
    if green is not None and total is not None and green > 0:
        where = f" at {stage}" if stage else ""
        return (f"Re-drive it. {green}/{total} ticket(s) are already recorded green"
                f"{where}; restarting the driver resumes the wave — nothing recorded is lost.")
    if stage:
        return (f"Re-drive it. Nothing is recorded built yet at {stage}, "
                "so restarting costs no rework.")
    return ("Re-drive it. No worker is alive for any mission; `next --all` resumes "
            "whichever mission is next, at no recorded cost.")


def _ceiling_rec(match):
    """An implement ticket hit its attempt ceiling and ceiling_policy is ask.

    The record here gives an attempt count but not this module's own history
    of whether the blocking set has shrunk across rounds - so an honest
    refusal names that gap rather than inventing ask vs. park.
    """
    sessions = match.group(1)
    return (f"I cannot recommend ask vs. park — the record shows {sessions} failed "
            "attempt(s) on this ticket but not whether the blocking set is shrinking "
            "across rounds; that trend is what tells ask from park.")


def _drive_failures_rec(match):
    """The drive-failure cap (ech.sh `cmd_waiter`, MAX_DRIVE_FAILURES).

    Reason: an unattended retry of an identical failure most likely fails
    the same way again - that is exactly WHY the ECH stopped retrying.
    Cost: looking at it once in the foreground costs nothing recorded that
    a fourth silent retry would not also have cost.
    """
    fails, exit_code = match.group(1), match.group(2)
    return (f"Look at it by hand before retrying — {fails} drives in a row have "
            f"ended the same way (last exit {exit_code}), so an unattended retry "
            "would most likely fail the same way again; running it once in the "
            "foreground costs nothing recorded that a silent retry would not "
            "also cost.")


def _merge_refused_rec(match):
    """A real `approve` refusal, with its own recorded reason already on
    the record (the SAME text LCARS itself printed) - echo it back rather
    than inventing a second guess at what broke.

    Reason: the recorded refusal names its own cause. Cost: nothing was
    merged, so clearing the cause and retrying is the only cost, not a
    second route or a hand merge (both are on the never-list).
    """
    reason = clean(match.group(2))
    return (f"Clear the refusal — {reason} — then re-run approve; nothing was "
            "merged, so there is nothing to undo, only the one cause left to "
            "fix.")


def _logged_bug_land_rec(match):
    """A parent blocked at `land` by its own open, unowned logged bug(s)
    (ech.sh's bug-ownership gate - see the comment above its write_pending
    call site for why an UNOWNED bug blocks and an owned-and-driven one
    does not).

    Reason: the named bug Mission(s) are still open and nobody is driving
    them. Cost: nothing was merged yet, so resolving them first costs only
    the wait, never a re-implementation.
    """
    blocking = clean(match.group(1))
    return (f"Resolve the open bug(s) first — {blocking} — then re-verify and "
            "land again; nothing was merged yet, so landing later costs "
            "nothing beyond the wait.")


def _widen_or_park_rec(current, mid):
    """The fix sits outside the approved plan: widen scope, or park it.

    The captain's own worked example ("Widen. The cause is genuinely there,
    and parking costs a re-implementation") is derived reasoning, not a
    lookup - built here from whether this mission's own tickets are already
    recorded green (work a park would discard) the same way a MERGE item
    reads them.
    """
    green, total = _mission_ticket_fraction(current, mid)
    if green is not None and total is not None and green > 0:
        return (f"Widen. {green}/{total} of this mission's tickets are already "
                "recorded green — parking now discards that work rather than landing it.")
    return ("I cannot recommend widen vs. park — the record does not say whether the "
            "blocked work already passed its own proof gates.")


def derived_ruling_rec(current, mid, what):
    """REC for a RULING item with no Number One verdict recorded.

    Classified by the question's OWN recorded wording, never a new field:
    the common recorded gate classes get a recommendation mechanically
    derived from facts already on hand; anything else is an honest refusal
    naming what is missing, not who failed to evaluate.
    """
    lowered = what.lower()
    ceiling = _CEILING_RE.search(what)
    if ceiling:
        return _ceiling_rec(ceiling)
    merge_refused = _MERGE_REFUSED_RE.search(what)
    if merge_refused:
        return _merge_refused_rec(merge_refused)
    logged_bug = _LOGGED_BUG_RE.search(what)
    if logged_bug:
        return _logged_bug_land_rec(logged_bug)
    drive_fails = _DRIVE_FAILS_RE.search(what)
    if drive_fails:
        return _drive_failures_rec(drive_fails)
    if "outside the approved plan" in lowered or ("widen" in lowered and "park" in lowered):
        return _widen_or_park_rec(current, mid)
    if _DRIVERLESS_RE.search(lowered):
        return _driverless_rec(current, mid)
    # S444 fix round 3 (D3): this used to also claim "the question above is
    # the full picture" - FALSE whenever a `why` was recorded, because the
    # card never rendered it. `ruling_item` now renders a recorded `why` as
    # its own WHY line (when there is one), so "what is already shown above"
    # is accurate whether or not a `why` exists, rather than a claim that
    # was only ever true by omission.
    return ("No recommendation recorded — the record does not say what this question "
            "needs beyond what is already shown above.")


def merge_item(run, current, mid, state, now=None):
    info = (current.get("tickets") or {}).get(mid) or {}
    green, total = info.get("green"), info.get("total")
    check = (current.get("liveChecks") or {}).get(mid)
    verdict = (current.get("verdicts") or {}).get(mid)
    if green is not None and total is not None:
        ticket_text = f"{green}/{total} green"
    else:
        ticket_text = "ticket counts not recorded"
    check_text = ("live check passed" if check is True else
                  "live check FAILED" if check is False else "live check not recorded")
    if verdict:
        rec = clean(verdict["recommendation"]).capitalize()
        why = verdict.get("recommendationWhy")
        rec = rec + (" — " + clean(why) if why else "") + "."
    elif green is not None and total is not None and green == total and total > 0 and check is True:
        # S444 fix round 3 (D3): this REASON used to carry no COST - "nothing
        # recorded blocks it" says why merging is safe, not what delaying
        # costs. The binding rule the derived RULING recs above already
        # follow is reason AND cost.
        rec = ("Merge it. All tickets are green and the live check passed; "
               "nothing recorded blocks it, and delaying costs only a branch "
               "drifting further from main for no recorded reason.")
    else:
        gaps = []
        if green is None or total is None:
            gaps.append("ticket counts are not fully recorded")
        elif green != total:
            gaps.append(f"only {green}/{total} tickets are green")
        if check is not True:
            gaps.append("the live check has not recorded a pass")
        rec = "No recommendation — " + "; ".join(gaps) + "."
    # S471 — WHAT WAS LOOKED AT, IN A NEW KEY. Not in `headline` (the dedupe
    # payload AND a verbatim contract), not in `rec` or `run` (the batching key).
    # Absent, not empty, when nothing looked: see `mission_done_line`.
    record = (current.get("doneLines") or {}).get(mid)
    # `now` is optional because `needs_you_items` has two callers with different
    # signatures (the beat's own `compose`, which has the tick's clock, and
    # lcars-standup's `needs_you`, which carries the item list onto the page and
    # does not). An obligation's AGE is a fact about the present, so when the
    # caller did not state the present, read the same clock every other reading
    # in this run is taken against - never invent a zero.
    looked = (looked_lines(record, picture_obligation(current.get("pictureRows"), mid),
                           CLOCK["now"]() if now is None else now)
              if record else None)
    return {"kind": "MERGE", "mission": mid,
            "headline": f"{name(mid, state)} — {ticket_text}, {check_text}",
            **({"looked": looked} if looked else {}),
            # S445 F41: `lcars approve` is not a shell command anywhere this
            # driver's RUN line can be typed from — `lcars` is a Claude Code
            # SKILL, and install.sh puts no `lcars-approve` launcher on PATH
            # either. `lcars-ech land <mission>` is the real shell-driven
            # merge path (approve.sh + hygiene; see ech.sh's own `usage`).
            "rec": rec, "run": f"lcars-ech land {mid}"}


def ruling_item(current, qid, question):
    mid = question.get("mission")
    state = current["missions"].get(mid) if mid in current["missions"] else None
    label = name(mid, state) if state else ("run-wide" if not mid or mid == "-" else mid)
    verdict = (current.get("verdicts") or {}).get(mid) if mid else None
    what = clean(question.get("what") or "a decision is needed")
    # S444 fix round 3 (D3b): `ech.sh ask --rec` lets the hologram record its
    # OWN view on this exact question - preferred over everything else,
    # because it is the most specific recorded fact this module has (a
    # mission-level Number One verdict and a derived guess are both reasoning
    # ABOUT the question; a recorded `rec` IS the answer).
    recorded_rec = question.get("rec")
    if isinstance(recorded_rec, str) and clean(recorded_rec):
        rec = clean(recorded_rec)
        if not rec.endswith((".", "!", "?")):
            rec += "."
    elif verdict:
        rec = clean(verdict["recommendation"]).capitalize()
        verdict_why = verdict.get("recommendationWhy")
        rec = rec + (" — " + clean(verdict_why) if verdict_why else "") + "."
    else:
        rec = derived_ruling_rec(current, mid, what)
    # S452 real defect: a RUN line of bare "-" is not a command the captain
    # can run. "-" is `ech.sh ask`'s own placeholder for "no command given"
    # (the same convention `why` already treats specially, two lines below) -
    # previously only `why` got this treatment, so a question raised by
    # `ask` with no `--command` (e.g. a pure widen-vs-park ruling) rendered
    # an unusable "RUN    -" on the one card a terminal-only reader sees.
    raw_command = clean(question.get("command") or "")
    command = (raw_command if raw_command and raw_command != "-"
               else f'lcars-ech answered {qid} "<his answer>"')
    # S444 fix round 3 (D3): render the recorded `--why` text, when there is
    # one, instead of never showing it at all (the boilerplate REC used to
    # claim "the question above is the full picture" while this was true).
    # "-" is write_pending's own placeholder for "no why given" (`ask`'s
    # default), not a real recorded reason, so it renders as absent too.
    raw_why = clean(question.get("why") or "")
    why = "" if raw_why in ("", "-") else raw_why
    return {"kind": "RULING", "mission": mid, "why": why,
            "headline": f"{label} — {what}", "rec": rec, "run": command}


def batch_items(items):
    """Same class + same remedy -> ONE card entry (S444 fix round 1).

    Four items where two are the identical ask with the identical fix is
    noise on a card whose whole job is to be read in four seconds. The key
    is (kind, run, rec): two items only collapse when BOTH the recorded
    command and the derived recommendation are byte-identical, which is
    exactly "the same class with the same remedy" - a distinct ask (a
    different command, or a different recommendation because the recorded
    facts differ) always stays its own item.
    """
    order, groups = [], {}
    for item in items:
        key = (item["kind"], item["run"], item["rec"])
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(item)
    batched = []
    for key in order:
        group = groups[key]
        if len(group) == 1:
            batched.append(group[0])
            continue
        kind, run, rec = key
        labels, tails = [], []
        for item in group:
            label, sep, tail = item["headline"].partition(" — ")
            labels.append(label)
            tails.append(tail if sep else item["headline"])
        if len(set(tails)) == 1:
            shared = tails[0]
        else:
            # The tails usually differ only by an embedded mission id (e.g.
            # "Mission m-fire-insights at align has no live driver..." vs
            # "Mission m-scenarios at align has no live driver..."); their
            # longest common SUFFIX is the shared finding with the id gone.
            # A short or empty suffix means the asks are not alike enough to
            # summarise this way, so the full per-item text is kept instead.
            suffix = os.path.commonprefix([tail[::-1] for tail in tails])[::-1]
            # Trim back to the next word boundary: the raw suffix can start
            # mid-word (e.g. matching a trailing "s" two different ids both
            # happen to end with), which would otherwise read as a typo.
            if " " in suffix:
                suffix = suffix.split(" ", 1)[1]
            shared = suffix.strip(" ,.;:-") if len(suffix) >= 15 else None
        headline = (", ".join(labels) + " — " + shared if shared
                    else "; ".join(item["headline"] for item in group))
        # S444 fix round 3 (D3): carry a WHY through a batch only when every
        # item in it recorded the SAME one - a batched display line is one
        # card entry, so it can show one WHY, never a guess at which of
        # several differing recorded reasons applies to the whole group.
        whys = {item.get("why") or "" for item in group}
        why = next(iter(whys)) if len(whys) == 1 else ""
        # S471: carry the LOOKS through a batch, each line named with the chunk
        # it was taken on. MERGE items cannot in fact batch today - their `run`
        # is `lcars-ech land <mission>`, which differs per mission, so the key
        # never collides - but a key that silently DROPPED what was looked at
        # would be instance N of the class this row keeps finding: the factory
        # captures the exact signal and then discards it. Proven, not assumed, by
        # `test_a_batched_item_keeps_every_chunks_look_named_by_chunk`.
        looked = [f"{item['mission']}: {line}"
                  for item in group for line in (item.get("looked") or [])]
        batched.append({"kind": kind, "mission": [item["mission"] for item in group],
                        "headline": headline, "why": why, "rec": rec, "run": run,
                        **({"looked": looked} if looked else {})})
    return batched


def _verify_gate_missions(run, current):
    """Missions sitting at `verify` under a `wait` merge policy - the ONLY
    stage/policy combination that raises a captain MERGE ask right now.

    S444 fix round 2 (D1/D2/D4): this is THE single computed truth about
    what needs the captain from a merge gate. Tier selection, the open
    item count, and the footer's "N gates open" all read this SAME set -
    never a second, independent `stage == verify` scan (that mismatch,
    "Nothing needed" above a footer that still said a gate was open, was
    D4; its real cause was never asking the one question twice the same
    way).
    """
    policy = (run.get("workOrder") or {}).get("merge_policy")
    if policy != "wait":
        return []
    return [mid for mid, state in sorted(current["missions"].items())
            if state.get("stage") == "verify"]


def needs_you_items(run, current, now=None):
    """RAW, unbatched items - one entry per distinct thing needing the
    captain. S444 fix round 2 (D1/D2): this list, not its batched display
    form, is the single truth tier selection and the YOU headline count
    both read. `batch_items` (called only when RENDERING a Tier 3 card)
    may fold several of these into one display line when they share a
    class and remedy, but that is a presentation choice - it must never
    change how many things the captain is told need him.
    """
    items = []
    for mid in _verify_gate_missions(run, current):
        items.append(merge_item(run, current, mid, current["missions"][mid], now))
    for qid, question in sorted(current["questions"].items()):
        if isinstance(question, dict) and not question.get("answeredAt"):
            items.append(ruling_item(current, qid, question))
    return items


def needs_you_signature(items):
    return json.dumps([(item["kind"], item["mission"], item["headline"]) for item in items],
                      sort_keys=True)


# ---------------------------------------------------------------------------
# Change detection, for Tier 2's trigger ("a mission finishes or starts, a
# bug is filed, a wave completes") versus Tier 1's "nothing changed".
# ---------------------------------------------------------------------------

def meaningful_change(current, previous):
    before_missions = previous.get("missions") or {}
    for mid, state in current["missions"].items():
        before = before_missions.get(mid)
        if state.get("stage") == "done" and (before is None or before.get("stage") != "done"):
            return True  # a mission finished
        if before is None and state.get("type") == "bug":
            return True  # a bug was filed
    if set(current["live"]) - set(previous.get("live") or []):
        return True  # a mission started
    before_tickets = previous.get("tickets") or {}
    for mid, info in (current.get("tickets") or {}).items():
        prior = before_tickets.get(mid)
        if prior and info.get("wave") != prior.get("wave") and info.get("green", 0) > prior.get("green", 0):
            return True  # a wave completed
    return False


# ---------------------------------------------------------------------------
# Rendering.
# ---------------------------------------------------------------------------

def header(run, now, *, needs_you=False):
    slice_text = clean((run.get("workOrder") or {}).get("fields", {}).get("slice") or "this run")
    elapsed = elapsed_text(now - timestamp(run["startedAt"]))
    core = f"LCARS · {slice_text} · {clock_text(now)} · {elapsed}"
    core += " ⚑ NEEDS YOU" if needs_you else " in"
    line = "━━━ " + core + " ━━"
    width = 60
    return line + "━" * max(0, width - len(line))


def footer(width=60):
    return "━" * width


def engine_footer(run, gates_open):
    # S452 noise fix: "1 gates open" is wrong plural agreement - a small
    # thing, but it is exactly the kind of line the captain reads in the
    # two seconds he spends deciding "do I need to do anything?"
    noun = "gate" if gates_open == 1 else "gates"
    return f"  {run.get('engine') or 'engine not recorded'} · {gates_open} {noun} open"


def tier1(run, current, now, *, pending=0):
    counts = portfolio_counts(run, current)
    # S444 fix round 2 (D1): a standing, deduped Tier 3 ask must not make
    # this liveness tick lie by omission. `pending` is the SAME raw
    # needs_you_items count the (suppressed) Tier 3 card was built from -
    # never a second guess at whether something is open.
    status = ("nothing needed" if not pending else
               f"{pending} {'thing' if pending == 1 else 'things'} pending your answer")
    return (f"LCARS · {elapsed_text(now - timestamp(run['startedAt']))} · "
            f"{counts['done']}/{counts['total']} missions · "
            f"{counts['ticketsGreen']}/{counts['ticketsTotal']} tickets · {status}")


def tier2(run, current, previous, now, *, meaningful=True, pending=0):
    counts = portfolio_counts(run, current)
    if pending:
        # S444 fix round 2 (D1): the ~2h Tier 2 fallback must keep firing
        # even while a Tier 3 ask sits open and deduped - and when it does,
        # it must say so rather than claim "Nothing needed" next to a
        # footer that (now, D4) reads the very same open-gate count.
        you = (f"{pending} {'thing' if pending == 1 else 'things'} already asked — "
               "see the last NEEDS YOU card above.")
    else:
        you = you_line_tier2(run, current, now)
        if not meaningful:
            # An honest, explicit signal that this card is the ~2h check-in, not
            # news - the same fact the old single-tier design said as "no change
            # since <time>", restated for a card that otherwise reads identically
            # whether or not anything happened.
            you += " Nothing changed since the last update."
    lines = [header(run, now), "", f"  YOU    {you}", ""]
    lines.append(f"  {counts['done']} of {counts['total']} missions done · "
                 f"{counts['running']} running · {counts['queued']} queued")
    bug_text = f"{counts['bugsFiled']} bugs filed"
    if counts["bugsBlocking"]:
        bug_text += f", {counts['bugsBlocking']} blocking"
    lines.append(f"  {counts['ticketsGreen']} of {counts['ticketsTotal']} tickets green · {bug_text}")
    lines.append("")
    running = running_rows(run, current, now)
    if running:
        lines.append("  RUNNING".ljust(2 + LABEL_WIDTH) + running[0])
        for row in running[1:]:
            lines.append(" " * (2 + LABEL_WIDTH) + row)
    else:
        lines.append("  RUNNING".ljust(2 + LABEL_WIDTH) + "nothing")
    queued = queued_names(run, current)
    if queued:
        next_up = ", ".join(queued)
    else:
        # S444 fix round 2 (D12, count half): the "queued" count above can
        # be positive purely because a broken owned mission occupies a
        # scope slot (deliberate - see portfolio_counts) while `queued`
        # (this function) correctly never names a broken record as
        # something to pick up next. A bare "nothing queued" would then
        # flatly contradict the count two lines up; name the gap instead,
        # reading the SAME brokenOwned record BLOCKED already names.
        broken_count = len(current.get("brokenOwned") or {})
        if counts["queued"] and broken_count:
            noun = "record" if broken_count == 1 else "records"
            next_up = f"nothing - {broken_count} broken {noun} occupy the count (see BLOCKED)"
        else:
            next_up = "nothing queued"
    lines.append("  NEXT UP".ljust(2 + LABEL_WIDTH) + next_up)
    blocked = blocked_entries(current)
    lines.append("  BLOCKED".ljust(2 + LABEL_WIDTH) + ("; ".join(blocked) if blocked else "none"))
    lines.append("")
    # S444 fix round 2 (D4): read the SAME set needs_you_items uses for a
    # merge ask, never a second `stage == verify` scan of our own - that
    # second scan is exactly how this footer once said "1 gates open" right
    # under a YOU line that said "Nothing needed."
    gates_open = len(_verify_gate_missions(run, current))
    lines.append(engine_footer(run, gates_open))
    lines.append(footer())
    return "\n".join(lines)


# S444 fix round 3 (D8/D10): "Still working while you decide" used to
# comma-join every uninvolved live mission's FULL title with no limit - a
# 109-char title, five more titles and a bare id measured at 284 characters,
# seven wrapped lines on a phone. Individual titles never truncate
# (test_24/25, locked - the captain's own prior ruling against cutting a
# title), so the fix bounds the COUNT of titles shown instead, naming the
# rest rather than silently dropping them.
STILL_WORKING_MAX = 3


def still_working_text(names):
    if len(names) <= STILL_WORKING_MAX:
        return ", ".join(names)
    shown = names[:STILL_WORKING_MAX]
    rest = len(names) - STILL_WORKING_MAX
    return ", ".join(shown) + f", and {rest} more"


def tier3(run, current, now, items):
    """`items` is the RAW, unbatched needs_you_items() list - the single
    truth of how many things need the captain (S444 fix round 2, D2). It is
    batched here, for DISPLAY ONLY, into `display_items`; the YOU headline
    counts `items` itself, never the display-group count.
    """
    counts = portfolio_counts(run, current)
    cost = answer_latency_seconds(run)
    noun = "thing" if len(items) == 1 else "things"
    you = f"{len(items)} {noun}"
    if cost is not None:
        # S452 noise fix: "about 38 min each" of a single thing is not
        # English - "each" only makes sense once there is more than one.
        you += f", about {max(1, round(cost / 60))} min" + (" each" if len(items) != 1 else "")
    lines = [header(run, now, needs_you=True), "", f"  YOU   {you}", ""]
    display_items = batch_items(items)
    involved = set()
    for index, item in enumerate(display_items, 1):
        # A batched item (batch_items, S444 fix round 1) names several
        # missions as a list; an ordinary item names one. Either way, every
        # mission it covers is "involved" and drops out of "still working".
        missions = item["mission"] if isinstance(item["mission"], list) else [item["mission"]]
        involved.update(missions)
        lines.append(f"  {index} · {item['kind']}  {item['headline']}")
        # S444 fix round 3 (D3): render the recorded WHY, when there is one,
        # instead of never showing it (see derived_ruling_rec's own note).
        why_text = item.get("why")
        if why_text:
            lines.append(f"      WHY    {why_text}")
        # S471: what the factory actually exercised against the running product,
        # between the headline it supports and the REC it justifies. A batched
        # item (batch_items) keys on (kind, run, rec), so two chunks only ever
        # collapse when their remedy is identical; their looks are then
        # concatenated rather than one standing in for the other.
        lines.extend(looked_card_lines(item.get("looked") or []))
        lines.append(f"      REC    {item['rec']}")
        lines.append(f"      RUN    {item['run']}")
        lines.append("")
    lines.append(f"  {counts['done']} of {counts['total']} missions done · "
                 f"{counts['running']} running · {counts['queued']} queued")
    # S444 fix round 3 (D8): a paused mission (lcars-pause's own `paused:
    # true`) is not working - it is deliberately stopped until the captain
    # resumes it, the same fact `portfolio_counts`' "running" count above
    # now also respects.
    others = [name(mid, current["missions"][mid]) for mid in current["live"]
              if mid not in involved and current["missions"].get(mid, {}).get("stage") != "done"
              and not current["missions"].get(mid, {}).get("paused")]
    if others:
        lines.append("  Still working while you decide: " + still_working_text(others))
    # S444 fix round 2 (D9): "ENGINE on the footer always" is a binding
    # rule - Tier 3 ended at the counts/still-working line with no engine
    # and no gates-open, even with an engine recorded. Tier 2 already reads
    # the same `_verify_gate_missions` single truth; Tier 3 now does too.
    gates_open = len(_verify_gate_missions(run, current))
    lines.append(engine_footer(run, gates_open))
    lines.append(footer())
    return "\n".join(lines)


def compose(run, current, previous, now, *, force_full=False, first=False):
    """Decide and render the tier. Returns {tier, body, meaningful, needsYou,
    signature, pendingCount}. `pendingCount` is the raw needs_you_items()
    count (0 when there is none) - the single truth `tick` reuses to keep
    Tier 1/2 honest while a Tier 3 ask is open but deduped (D1).
    """
    items = needs_you_items(run, current, now)
    if items:
        return {"tier": 3, "body": tier3(run, current, now, items), "meaningful": True,
                "needsYou": True, "signature": needs_you_signature(items),
                "pendingCount": len(items)}
    changed = meaningful_change(current, previous)
    if first or changed or force_full:
        return {"tier": 2, "body": tier2(run, current, previous, now, meaningful=changed or first),
                "meaningful": changed, "needsYou": False, "signature": None, "pendingCount": 0}
    return {"tier": 1, "body": tier1(run, current, now), "meaningful": False,
            "needsYou": False, "signature": None, "pendingCount": 0}


def tick(root, now, live):
    run = read(root / "autopilot.json")
    if "startedAt" not in run or run.get("workOrder", {}).get("endedAt"):
        return
    directory = root / "autopilot"
    directory.mkdir(exist_ok=True)
    with (directory / "progress-beat.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = directory / "progress-beat.json"
        saved = read(path)
        scope = "run:" + str(run["startedAt"])
        if saved.get("scope") != scope:
            saved = {"beats": []}
        first = "snapshot" not in saved
        current = snapshot(root, run, live)
        previous = saved.get("snapshot", {})

        # THE TIER 1 CLOCK, advanced on every call that crosses a boundary -
        # regardless of which tier actually prints. A tier2/tier3 card that
        # preempts a boundary still consumes it: nothing here replays a
        # suppressed tick, and the next liveness check is due at the next
        # boundary strictly after `now`, not immediately again.
        interval = CLOCK["cadence_seconds"](CLOCK["cadence"](run))
        started = timestamp(run["startedAt"])
        next_at = saved.get("nextAt", started + interval)
        due_tier1 = now >= next_at
        if due_tier1:
            next_at = started + (int((now - started) // interval) + 1) * interval

        force_full = (not first) and (
            now - saved.get("lastTier2At", started) >= TIER2_FALLBACK_SECONDS)
        result = compose(run, current, previous, now, force_full=force_full, first=first)

        beat_body, extra = None, {}
        if result["needsYou"]:
            # IMMEDIATE and NEVER SUPPRESSED - but also never re-queued for the
            # SAME open set: an undelivered beat already says exactly this.
            outstanding = next((beat for beat in saved.get("beats", [])
                                if beat["scope"] == scope and beat.get("deliveredAt") is None
                                and beat.get("needsYouSignature") == result["signature"]), None)
            if outstanding is None:
                beat_body, extra = result["body"], {"needsYouSignature": result["signature"]}
            else:
                # D1 - THE BLOCKER. De-duping an UNCHANGED ask-set is correct
                # (nobody wants the same card re-pasted every cadence tick),
                # but that de-dupe must never silence liveness: the captain
                # must be able to tell the run is alive even while a gate he
                # has not yet answered sits open overnight. The Tier 1 clock
                # and the ~2h Tier 2 fallback both keep ticking here, each
                # naming the SAME pending count the suppressed Tier 3 card
                # was built from - never "nothing needed".
                incomplete = next((beat for beat in saved.get("beats", [])
                                   if beat["scope"] == scope and not beat.get("body")), None)
                if force_full:
                    beat_body = tier2(run, current, previous, now, meaningful=True,
                                      pending=result["pendingCount"])
                    saved["lastTier2At"] = now
                elif due_tier1 or incomplete is not None:
                    beat_body = tier1(run, current, now, pending=result["pendingCount"])
        elif result["tier"] == 2:
            beat_body = result["body"]
            saved["lastTier2At"] = now
        else:
            # TIER 1 - clock-gated only, PLUS the old resilience: a beat
            # already due but never composed (a prior crash mid-composition)
            # still gets retried here instead of being silently dropped.
            incomplete = next((beat for beat in saved.get("beats", [])
                               if beat["scope"] == scope and not beat.get("body")), None)
            if due_tier1 or incomplete is not None:
                beat_body = result["body"]

        if beat_body is not None:
            beat = {"id": f"beat-{run['startedAt']}-{int(now)}-{len(saved.get('beats', []))}",
                    "scope": scope, "dueAt": int(now), "deliveredAt": None,
                    "body": beat_body, "composedAt": now, **extra}
            saved.setdefault("beats", []).append(beat)
        saved.update(scope=scope, at=now, snapshot=current, nextAt=next_at)
        save(path, saved)
        if beat_body is not None:
            print(beat_body)


if __name__ == "__main__":
    try:
        command, directory, *args = sys.argv[1:]
        if command == "tick":
            tick(Path(directory), int(args[0]), set(args[1].split()))
        elif command == "unmet" and not args:
            message = unmet(Path(directory))
            if message:
                print(message)
        elif command == "pending" and not args:
            show(Path(directory))
        elif command == "delivered" and len(args) == 1:
            delivered(Path(directory), args[0])
        else:
            raise ValueError("use `lcars-ech progress-beat [delivered <id>]`")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"lcars ech: progress beat: {error}", file=sys.stderr)
        sys.exit(1)
