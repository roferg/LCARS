"""Select recorded blockers; ech.sh raises them through write_pending."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import runpy
import sys


CLOCK = runpy.run_path(str(Path(__file__).with_name("standup-clock.py")))
# The ONE place the captain-facing message and its recommendation are composed
# (S457 fix round 2, DEFECT 6). Loaded the same way CLOCK is.
TRIAGE = runpy.run_path(str(Path(__file__).with_name("question-triage.py")))
# S467 — PROGRESS, MEASURED FROM THE REPOSITORY RATHER THAN FROM A REPORT. This
# module is the one consumer of `velocity.py`, and `ech.sh`'s `stalled_alarms`
# raises what it returns through `write_pending` — which is why the detector can
# be proven to ARRIVE on the captain's Tier 3 card instead of merely having
# composed a sentence. It is loaded the same way CLOCK and TRIAGE are.
VELOCITY = runpy.run_path(str(Path(__file__).with_name("velocity.py")))


def clock_text(value):
    """'14:03 UTC' - a human clock reading, never a raw unix epoch in a
    headline a phone has to read (S444 fix round 3, D10/D11). This is a
    FIXED point in time (the mission's own recorded stage-start, or a
    driver's own recorded start/exit), not an elapsed duration that would
    grow on every tick - that distinction matters because `what` is the
    (mission, what) dedupe key write_pending holds over the OPEN set; a
    text that changed every tick here would re-raise the same condition as
    a new question forever instead of recognising it as the same one.
    """
    return datetime.fromtimestamp(value, timezone.utc).strftime("%H:%M UTC")


def blocked_what(delegate, since, line):
    # S452 noise fix: `since` used to be a raw unix epoch (e.g. 1797839100)
    # rendered straight into prose the captain reads - he does not read raw
    # timestamps. `since` is a FIXED point (see the module docstring on
    # `clock_text`, which this reuses), so converting it changes nothing
    # about the (mission, what) dedupe key's stability across ticks.
    when = clock_text(int(since)) if re.fullmatch(r"-?\d+", str(since)) else "unknown time"
    return f"Delegate {delegate} BLOCKED at {when}: {line}"


def ruled(run, mission, what):
    """A ruling is the answered gate itself, never a second suppression store."""
    return any(q.get("answeredAt") and q.get("mission") == mission and q.get("what") == what
               for q in (run.get("questions") or {}).values() if isinstance(q, dict))


def blocking(question):
    """Does this open question explain why a Mission is not being driven?

    ⛔ IT IS A REAL DISTINCTION AND THE COST OF MISSING IT WAS MEASURED, HERE, ON
    2026-12-26, BEFORE S467's GATE WAS WIRED UP. The per-Mission driverless lane
    below suppresses itself when a question is open on that Mission OR RUN-WIDE
    (`mission == "-"`). Measured on a one-Mission board: with no questions the
    lane reports `Mission m-quiet at implement has no live driver and no gate`;
    with ONE open run-wide question it reports NOTHING AT ALL. S458 recorded the
    same mechanism in its own words — *"filed run-wide as `-`, it ARRIVED — and
    then suppressed the driverless alarm on `m-core-bug-blocks` for the rest of
    the run"* — which is why S458's report alarm was never raised here.

    So S467's velocity gate, which is run-wide by nature, would have BLINDED the
    driverless detector for every Mission for the rest of any run it fired in:
    the session written to measure stalls would have hidden them. A progress
    MEASUREMENT does not explain any individual Mission's missing driver —
    answering it releases no work — so it is excluded here, and ONLY here.

    ⚠ It is deliberately NOT excluded from `gated` further down. `gated` asks
    whether a captain gate exists at all, and this question IS one; keeping it
    there is what stops the run-wide "no workers alive and no gate set" alarm
    double-pinging him about the same quiet. One voice, two definitions.
    ⛔ THAT SENTENCE WAS FALSE ON TICK 1 UNTIL S467 fix round 1, F3 — see `gated`
    below, where the velocity record is now computed BEFORE the predicate and
    appended after it.

    Keying on the question's recorded text is the pattern this subsystem already
    uses: `progress-beat.py:552-563` recognises this very lane's driverless and
    ceiling questions by regex over the same field. ⚠ THE PREDICATE ITSELF LIVES
    IN `velocity.py` AND NOWHERE ELSE (S467 fix round 1, F1): `ech.sh`'s
    `run_wide_question_exists` needs the identical exclusion to stop a measured
    drop PARKING THE WHOLE RUN, and a second copy of it here is how the wrong copy
    survives an edit.
    """
    if question.get("mission") not in ("-", None, ""):
        return True
    return not VELOCITY["is_velocity_question"](question)


def mission_clock(state):
    for key in ("stageStartedAt", "stageChangedAt", "createdAt", "created"):
        if state.get(key) is not None:
            return CLOCK["timestamp"](state[key])
    return None


def ech_answered(record_path):
    """How many findings the ECH answered itself, from the Mission's own
    `triage.json`. 0 when there is no record — never a guess."""
    try:
        return len(json.loads(record_path.read_text()).get("answeredByEch") or [])
    except (OSError, ValueError):
        return 0


def alarms(root, now, live, columns, rows):
    run = json.loads((root / "autopilot.json").read_text())
    if "startedAt" not in run or run.get("workOrder", {}).get("endedAt"):
        return []
    result = []
    selfcmd = os.environ.get("LCARS_SELF_CMD") or "lcars-ech"
    grace = os.environ.get("LCARS_ECH_DRIVER_GRACE", "600")
    if not grace.isascii() or not grace.isdecimal():
        raise ValueError("LCARS_ECH_DRIVER_GRACE must be a non-negative number of seconds")
    grace = int(grace)
    # NAMED `run_pending`, NOT `pending` (S457 fix round 2, DEFECT 11). The
    # Mission loop below rebinds a DIFFERENT `pending` — that Mission's own
    # pending.json. The two never collided only because this one is consumed
    # before the loop starts, which is luck, not design, and it is the identical
    # class of bug as the `questions` shadow fixed in this same function.
    run_pending = run.get("pending") or {}
    if run_pending.get("what"):
        result.append((run_pending.get("mission") or "-", run_pending["what"],
                       run_pending.get("why") or "A recorded question awaits the captain.",
                       run_pending.get("command") or f"{selfcmd} answered <question-id> \"<answer>\"",
                       run_pending.get("rollback") or "No work changed."))
    for line in rows.splitlines():
        if not line:
            continue
        fields = line.split("\t")
        if len(fields) != len(columns):
            raise ValueError("delegate_beat_rows has an unexpected number of alarm columns")
        row = dict(zip(columns, fields))
        if row["blocked"] != "1":
            continue
        what = blocked_what(row["id"], row["since"], row["lastLine"])
        mission = row["mission"]
        if not ruled(run, mission, what):
            result.append((mission, what, "The delegate is waiting for a ruling.",
                           f"{selfcmd} answered <question-id> \"<ruling>\"",
                           "No work changed; re-brief or replace the delegate."))
    questions = [q for q in (run.get("questions") or {}).values()
                 if isinstance(q, dict) and not q.get("answeredAt")]
    states = {}
    warming = False
    for path in sorted((root / "missions").glob("*/state.json")):
        state = json.loads(path.read_text())
        mid, stage = path.parent.name, state.get("stage")
        states[mid] = state
        if state.get("awaitingHuman"):
            pending_path = path.with_name("pending.json")
            pending = json.loads(pending_path.read_text()) if pending_path.exists() else {}
            # S457 — THE SURVIVORS ARRIVE AS ONE MESSAGE, NOT AS N GATES.
            # This mirror used to take `pendingQuestion` ALONE, which is the
            # FIRST question of the bundle, so a gate carrying ten findings
            # reached the beat as one line about finding #1 and the other nine
            # were invisible.
            #
            # THE COMPOSITION LIVES IN `question-triage.py` AND ONLY THERE
            # (fix round 2, DEFECT 6). Round 1 shipped TWO copies: that
            # module's `message()`/`recommendation()` were dead code while this
            # function re-implemented both inline — and the suite tested the
            # copy nothing called. That is exactly the fault S456 fixed one
            # commit earlier, where three copies of a command line let the wrong
            # remedy survive in three places.
            #
            # IT IS DELIBERATELY STILL *ONE* LEDGER QUESTION PER GATED MISSION.
            # The research names per-item approval as the wrong fix: approval
            # rates drift towards 100% with seconds spent per item. What changed
            # is that the one question now carries all of the gate instead of a
            # twelfth of it.
            gate_questions = [q for q in (pending.get("questions") or [])
                              if isinstance(q, str) and q.strip()]
            if not gate_questions:
                single = state.get("pendingQuestion") or pending.get("question")
                gate_questions = [single] if single else ["recorded human gate"]
            what = TRIAGE["message"](mid, stage, gate_questions)
            rec = TRIAGE["recommendation"](
                ech_answered(path.with_name("triage.json")), len(gate_questions))
            result.append((mid, what, "The Mission records awaitingHuman: true.",
                           f"{selfcmd} exec lcars-respond/respond.sh show --mission {mid}",
                           "No work changed; the Mission's human gate remains in force.",
                           rec))
        if stage not in ("align", "research", "validate", "plan", "plan-review",
                         "schedule", "implement") or mid in live:
            continue
        if (state.get("awaitingHuman") or path.with_name("pending.json").exists()
                or any(q.get("mission") in (mid, "-") for q in questions if blocking(q))
                or any(record[0] in (mid, "-") for record in result)):
            continue
        since = mission_clock(state)
        if since is not None and now - since < grace:
            warming = True
            continue
        clock = clock_text(since) if since is not None else "unknown"
        what = f"Mission {mid} at {stage} has no live driver and no gate (since {clock})."
        elapsed = f"{int(now - since)}s" if since is not None else "unknown"
        result.append((mid, what,
                       f"No worker is advancing this Mission; elapsed {elapsed}; "
                       f"driver grace {grace}s. The clock is the Mission's filing/stage "
                       "timestamp, never the run's start.",
                       f"{selfcmd} next --all",
                       "No work changed; arrange a driving delegate or record a ruling."))
    unfinished = not states or any(state.get("stage") != "done" for state in states.values())
    unfinished = unfinished or any(
        (run.get("missions", {}).get(unit) or {}).get("id") not in states
        for unit in run.get("scope", []))
    if not states and now - CLOCK["timestamp"](run["startedAt"]) < grace:
        warming = True
    # S467 — THE VELOCITY RECORD IS COMPUTED HERE AND APPENDED AT THE BOTTOM, AND
    # THE SPLIT IS THE FIX FOR A MEASURED DOUBLE-PING (fix round 1, F3).
    # `blocking()`'s docstring claimed that keeping this question inside `gated`
    # is what stops the run-wide "no workers alive and no gate set" alarm
    # double-pinging about the same quiet. It was FALSE on tick 1, because
    # `gated` was computed BEFORE the append: measured on a one-Mission board at
    # verify under `merge_policy: merge`, HEAD raised 1 question and pushed 1
    # notify; with the velocity gate it raised 2 questions and pushed 2 notify
    # pushes, same quiet, same tick, both run-wide. HOLOGRAM-COMMAND-MODE § 9 is
    # an interrupt budget and this row has already reintroduced a double-ping
    # once tonight (S465).
    #
    # ⚠ COMPUTED EARLY, APPENDED LATE, AND BOTH HALVES MATTER. Appending it here
    # would put a run-wide record into `result` where the per-Mission driverless
    # loop above scans it (`any(record[0] in (mid, "-") …)`) — the live-tick twin
    # of the cross-tick hazard `blocking()` documents. Computing it here is what
    # lets `gated` see it. The append order on the wire is unchanged.
    #
    # ⚠ NOT WRAPPED IN A try/except, DELIBERATELY. A detector that swallows its
    # own failure is this row's defining defect. If the measurement cannot be
    # taken, `alarms()` raises, `__main__` prints `lcars ech: stalled alarms: …`
    # on stderr and exits 1 — and `cmd_stalled` still runs the beat and then
    # returns that failure, so the heartbeat is never silently half-blind.
    #
    # `ruled()` is the same suppression the delegate lane uses: once the captain
    # has answered a stall it is HIS ruling. It no longer silences the stall for
    # ever — `velocity.escalation_band` re-raises a stall that has doubled past
    # the arm's own firing point — and when a ruling DOES hold, this record is
    # absent from `gated`, so the liveness lane below speaks instead of nothing.
    found = VELOCITY["finding"](root, now, selfcmd)
    velocity_record = None
    if found is not None and not ruled(run, found["mission"], found["what"]):
        velocity_record = (found["mission"], found["what"], found["why"],
                           found["command"], found["rollback"], found["rec"])
    gated = questions or result or velocity_record is not None or any(
        state.get("awaitingHuman") or (root / "missions" / mid / "pending.json").exists()
        for mid, state in states.items())
    if unfinished and not (live or gated or warming):
        witnesses = [CLOCK["timestamp"](run["startedAt"])]
        for driver in (run.get("drivers") or {}).values():
            witnesses.extend(CLOCK["timestamp"](driver[key])
                             for key in ("startedAt", "exitedAt") if driver.get(key) is not None)
        what = f"No workers alive and no gate set (since {clock_text(max(witnesses))})."
        result.append(("-", what, "The active run has no live Mission worker or driver "
                       "and no captain gate; this is not a busy run.",
                       f"{selfcmd} next --all",
                       "No work changed; arrange a driving delegate or record a ruling."))
    # S458 — THE REPORT ALARM IS DELIBERATELY *NOT* RAISED HERE, and the reason
    # is the whole session. This function's records become CAPTAIN QUESTIONS via
    # `write_pending`, and an undelivered report is not the captain's to
    # discharge — it is the agent's. Routing it to him would repeat, inside the
    # fix, the exact category error the fix exists to correct.
    #
    # It was tried, and the recorded 20-hour run showed what it costs: filed
    # against the queue row's own `mission` ("run"), `work-order.py escalate`
    # refused a unit the scope does not name and the alarm vanished silently;
    # filed run-wide as "-", it ARRIVED — and then suppressed the driverless
    # alarm on `m-core-bug-blocks` for the rest of the run, because a run-wide
    # open question parks every milestone by design, and it would have sat open
    # for ever after the report was delivered, with no remedy but an answer to a
    # question that was never his.
    #
    # THE FIX RESTS ON ONE CHANNEL, NOT TWO — round 1's framing was wrong and is
    # corrected here. `report_queue`'s `UNSENT STANDUPS OVERDUE:` line goes to
    # this heartbeat's stdout and the notify push, which is the SAME channel F14
    # already proved nobody acts on; 22 of them fired across the recorded
    # 20-hour withheld run and nothing changed. Upgrading a count into an age
    # produced a better sentence, not a better reader. The thing that actually
    # gets the report out is `report-due` in `build_plan` — the one surface an
    # agent MUST consult to find its next move. The heartbeat line is
    # corroboration for a reader who is already looking.
    # S467 — AND NOW: AM I GETTING ANYWHERE? Everything above this line is
    # LIVENESS — a driver that died, a delegate that stopped beating, a run with
    # nobody home. None of it can see the captain's own complaint, which was a
    # run that was alive, reporting progress truthfully as far as it went, and
    # not getting anywhere: *"things that were running kind of petered out. I
    # noticed a drop in commit velocity."* That is a separate definition and it
    # is measured from the REPOSITORY (events.jsonl advances and real commits),
    # never from anything the agent said about itself.
    #
    # IT IS APPENDED LAST ON PURPOSE. `result` above is scanned by the driverless
    # lane (`any(record[0] in (mid, "-") …)`), so a run-wide record appended
    # before that loop would suppress every per-Mission alarm within this same
    # tick — the live-tick twin of the cross-tick hazard `blocking()` documents.
    # It is COMPUTED further up, above `gated`, and that split is S467 fix round
    # 1's F3; the reasoning is recorded there.
    #
    # The `what` carries the DATED clock of the last recorded advance, so the
    # question is idempotent across ticks (write_pending dedupes on (mission,
    # what)) and a stall that resumes and stops again is a genuinely NEW question
    # with a new clock. ⚠ THE DATE IS LOAD-BEARING AND WAS MISSING (S467 fix round
    # 1, F4): without it, two stalls a day apart whose last advances fell on the
    # same wall-clock minute produced byte-identical text and the second was
    # silently ruled by the first. A ruled stall that never advances again no
    # longer stays ruled for ever either — `velocity.escalation_band` re-raises it
    # once it has DOUBLED past the arm's own firing point, and never while an
    # earlier band is still unanswered (fix round 1, F2).
    #
    # The record itself was computed above `gated` (S467 fix round 1, F3); this
    # is the append, which stays LAST so the per-Mission driverless loop never
    # sees a run-wide record in `result` on its own tick.
    if velocity_record is not None:
        result.append(velocity_record)
    # S457: every record carries a SIXTH field, the recommendation, so
    # `write_pending`'s existing optional `rec` argument can be fed from here.
    # Only the Mission-gate branch sets one today; the rest pass "" and behave
    # exactly as before, which is why this is a widening of the existing
    # channel rather than a second one.
    return [record if len(record) == 6 else tuple(record) + ("",) for record in result]


if __name__ == "__main__":
    try:
        directory, now, live, columns = sys.argv[1:]
        for record in alarms(Path(directory), int(now), set(live.split()),
                             columns.split(), sys.stdin.read()):
            for field in record:
                sys.stdout.buffer.write(field.encode("utf-8") + b"\0")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"lcars ech: stalled alarms: {error}", file=sys.stderr)
        sys.exit(1)
