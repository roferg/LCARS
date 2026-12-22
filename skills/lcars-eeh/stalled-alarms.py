"""Select recorded blockers; ech.sh raises them through write_pending."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import runpy
import sys


CLOCK = runpy.run_path(str(Path(__file__).with_name("standup-clock.py")))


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


def mission_clock(state):
    for key in ("stageStartedAt", "stageChangedAt", "createdAt", "created"):
        if state.get(key) is not None:
            return CLOCK["timestamp"](state[key])
    return None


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
    pending = run.get("pending") or {}
    if pending.get("what"):
        result.append((pending.get("mission") or "-", pending["what"],
                       pending.get("why") or "A recorded question awaits the captain.",
                       pending.get("command") or f"{selfcmd} answered <question-id> \"<answer>\"",
                       pending.get("rollback") or "No work changed."))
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
            question = state.get("pendingQuestion") or pending.get("question") or "recorded human gate"
            what = f"Mission {mid} awaiting the captain at {stage}: {question}"
            result.append((mid, what, "The Mission records awaitingHuman: true.",
                           f"{selfcmd} exec lcars-respond/respond.sh show --mission {mid}",
                           "No work changed; the Mission's human gate remains in force."))
        if stage not in ("align", "research", "validate", "plan", "plan-review",
                         "schedule", "implement") or mid in live:
            continue
        if (state.get("awaitingHuman") or path.with_name("pending.json").exists()
                or any(q.get("mission") in (mid, "-") for q in questions)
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
    gated = questions or result or any(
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
    return result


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
