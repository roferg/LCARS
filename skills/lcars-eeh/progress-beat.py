"""Model-free cadence text for the orchestrator to paste into the chat."""
from datetime import datetime, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import runpy
import sys


CLOCK = runpy.run_path(str(Path(__file__).with_name("standup-clock.py")))
read = CLOCK["read"]
timestamp = CLOCK["timestamp"]
bounded = runpy.run_path(str(Path(__file__).with_name("stalled-notify.py")))["bounded"]
STAGES = ("align", "research", "validate", "plan", "plan-review",
          "schedule", "implement", "verify", "done")
BOARD = runpy.run_path(str(Path(__file__).with_name("board.py")))


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def next_beat_time(now, next_at):
    if next_at < now:
        return "overdue"
    if next_at == now:
        return "due now"
    hours, minutes = divmod(math.ceil((next_at - now) / 60), 60)
    if hours:
        return f"in {hours} h" + (f" {minutes} min" if minutes else "")
    return f"in {minutes} min"


def snapshot(root, run, live):
    board = BOARD["records"](root, run)
    owned = {mid: row["state"] for mid, row in board.items()
             if row["chunk"] is not None and row["kind"] == "live"}
    broken = {mid: row["reason"] for mid, row in board.items()
              if row["chunk"] is not None and row["kind"] == "broken"}
    foreign = {mid: ("BROKEN: " + row["reason"] if row["kind"] == "broken"
                     else row["state"].get("title") or mid) for mid, row in board.items()
               if row["chunk"] is None and (row["kind"] == "broken"
                  or row["kind"] == "live" and (row["state"].get("stage") == "verify"
                                              or row["state"].get("awaitingHuman")))}
    return {"missions": owned, "delegates": run.get("delegates") or {},
            "questions": run.get("questions") or {}, "live": sorted(live),
            "foreignStranded": foreign, "brokenOwned": broken}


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


def compose(run, current, previous, now, next_at, previous_at=None):
    states = current["missions"]

    def name(mid):
        return " ".join((states.get(mid, {}).get("title") or mid).split()) or mid

    before = previous.get("missions", {})
    finished = []
    for mid, state in states.items():
        stage = state.get("stage")
        old = before.get(mid, {}).get("stage")
        if old in STAGES and stage in STAGES and STAGES.index(stage) > STAGES.index(old):
            finished.append(f"{name(mid)}/{old}")
        elif not previous and stage == "done":
            completed = state.get("completedAt", state.get("doneAt"))
            if completed is not None and timestamp(completed) >= timestamp(run["startedAt"]):
                finished.append(name(mid))
    delegates = current["delegates"]
    finished.extend(f"delegate {did}" for did, seat in delegates.items()
                    if seat.get("status") == "done"
                    and did in previous.get("delegates", {})
                    and previous["delegates"][did].get("status") != "done")
    running = []
    for mid in current["live"]:
        state = states.get(mid)
        if not state or state.get("stage") == "done":
            continue
        seats = [did for did, seat in delegates.items()
                 if seat.get("status") != "done" and
                 (seat.get("mission") or (run.get("missions", {}).get(
                     seat.get("unit"), {}) or {}).get("id")) == mid]
        driver = (run.get("drivers") or {}).get(mid, {})
        since = state.get("stageStartedAt", driver.get("startedAt", state.get("created")))
        age = f"{max(0, int(now - timestamp(since))) // 60}m" if since is not None else "unknown"
        if not running:
            first_running = mid
        running.append(f"{name(mid)}/{state.get('stage', 'unknown')}/"
                       f"{','.join(seats) or 'no delegate recorded'} ({age} elapsed)")
    broken = current.get("brokenOwned") or {}
    left = [mid for mid, state in states.items() if state.get("stage") != "done"] + list(broken)
    unfiled = [unit for unit in run.get("scope", [])
               if not (run.get("missions", {}).get(unit) or {}).get("id")]
    next_mid = next((mid for mid in left if mid not in current["live"]),
                    next(iter(unfiled or left), "nothing"))
    next_item = name(next_mid)
    waiting = [f"{q.get('id', key)}: "
               + (f"{name(q['mission'])}: " if q.get("mission") in states else "")
               + q.get("what", "captain question")
               for key, q in current["questions"].items() if not q.get("answeredAt")]
    waiting.extend(f"{name(mid)}: captain gate" for mid, state in states.items()
                   if state.get("awaitingHuman"))
    waiting.extend(f"{mid}: BROKEN Mission record: {reason}" for mid, reason in broken.items())
    own_waiting = len(waiting)
    foreign = current.get("foreignStranded") or {}
    broken_count = len(broken) + sum(title.startswith("BROKEN:") for title in foreign.values())
    waiting.extend(f"{title} ({mid}): stranded, not this job; no authority"
                   for mid, title in foreign.items())
    finished_text = "; ".join(finished) if finished else "nothing recorded"
    if current == previous:
        finished_text = f"no change since {iso(previous_at)}"
    body = "\n".join(" ".join(line.split()) for line in (
        "FINISHED: " + finished_text + ".",
        "RUNNING: " + ("; ".join(running) if running else "nothing") + ".",
        f"LEFT: {len(left) + len(unfiled)}; next: {next_item}.",
        "WAITING ON: " + ("; ".join(waiting) if waiting else "nothing") + ".",
        f"NEXT BEAT: {next_beat_time(now, next_at)}.",
    ))
    def detail(text, mid):
        text = " ".join(text.split())
        if len(text.encode("utf-8")) <= 180:
            return text
        shortened = text.encode("utf-8")[:177].decode("utf-8", "ignore").rpartition(" ")[0]
        return shortened + "\u2026" if shortened else mid

    summary = "\n".join((
        "FINISHED: " + (finished_text if current == previous else
                        f"{len(finished)} completion{'s' if len(finished) != 1 else ''} (summarised)") + ".",
        "RUNNING: " + (f"{len(running)} Mission{'s' if len(running) != 1 else ''} (summarised); "
                       f"first: {detail(running[0], first_running)}" if running else "nothing") + ".",
        f"LEFT: {len(left) + len(unfiled)}; next: {detail(next_item, next_mid)}.",
        "WAITING ON: " + (f"{own_waiting} "
                          + ("gate or captain question" if own_waiting == 1
                             else "gates and captain questions") + " (summarised)"
                          if own_waiting else "nothing")
        + (f"; {len(foreign)} foreign stranded (not this job; no authority)" if foreign else "")
        + (f"; {broken_count} BROKEN Mission records" if broken_count else "") + ".",
        f"NEXT BEAT: {next_beat_time(now, next_at)}.",
    ))
    return bounded(body, "", "", len(states) + len(broken) + len(foreign), summary=summary)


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
            saved = {"beats": saved.get("beats", [])}
        interval = CLOCK["cadence_seconds"](CLOCK["cadence"](run))
        due = saved.get("nextAt", timestamp(run["startedAt"]) + interval)
        incomplete = next((beat for beat in saved.get("beats", [])
                           if beat["scope"] == scope and not beat.get("body")), None)
        if now < due and incomplete is None:
            return
        next_at = timestamp(run["startedAt"]) + (
            int((now - timestamp(run["startedAt"])) // interval) + 1) * interval
        if incomplete is None:
            incomplete = {"id": f"beat-{run['startedAt']}-{int(next_at - interval)}",
                          "scope": scope, "dueAt": int(next_at - interval),
                          "deliveredAt": None}
            saved.setdefault("beats", []).append(incomplete)
        saved.update(scope=scope, nextAt=next_at)
        # A failed composition must still leave a due, undelivered obligation.
        save(path, saved)
        current = snapshot(root, run, live)
        body = compose(run, current, saved.get("snapshot", {}), now, next_at, saved.get("at"))
        incomplete.update(body=body, composedAt=now)
        saved.update(at=now, snapshot=current)
        save(path, saved)
        print(body)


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
