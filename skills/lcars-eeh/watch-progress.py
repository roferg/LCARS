#!/usr/bin/env python3
"""Measure watch cycles from Mission records; never from drive output."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import runpy
import signal
import subprocess
import sys
import time


BOARD = runpy.run_path(str(Path(__file__).with_name("board.py")))
# S456 fix round 1, D4/D7: the one place a gate's cure text lives. Guarded for
# the same reason work-order.py guards it — a watcher must not die on a partial
# install, and the alarm below degrades to a plain statement instead.
try:
    GATE_DOOR = runpy.run_path(str(Path(__file__).with_name("gate-door.py")))
except (OSError, ValueError, SyntaxError):
    GATE_DOOR = {}


def display(text):
    return "".join(c if ord(c) >= 32 and not 127 <= ord(c) <= 159
                   else f"\\x{ord(c):02x}" for c in str(text))


def read_object(path):
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected an object")
    return value


def snapshot(root):
    job = read_object(root / "autopilot.json")
    broken = {}
    if "scope" in job:
        board = BOARD["records"](root, job)
        states = {}
        for mid, row in board.items():
            if row["chunk"] is None or row["kind"] == "retired":
                continue
            if row["kind"] == "broken":
                broken[mid] = row["reason"]
            else:
                states[mid] = row["state"]
        ids = states.keys() | broken.keys()
    else:
        # Legacy observer records have no scope grant. This read-only fallback
        # preserves their measurements; it confers no work-order authority.
        ids = {row["id"] for row in job.get("missions", {}).values() if row.get("id")}
        resolved = {path.parent.name: BOARD["resolve"](root / "missions", path.parent.name)
                    for path in (root / "missions").glob("*/state.json")}
        states = {mid: row["state"] for mid, row in resolved.items() if row["kind"] == "live"}
        for mid, driver in job.get("drivers", {}).items():
            if mid == "-" or (mid not in states and driver.get("exitedAt") and not driver.get("pid")):
                continue  # Historical findings are shown once by the startup survey.
            ids.add(mid)
    while True:
        children = {mid for mid, state in states.items()
                    if state.get("parentMission") in ids}
        if children <= ids:
            break
        ids.update(children)
    records = {}
    for mid in sorted(ids):
        if mid not in states:
            row = BOARD["resolve"](root / "missions", mid)
            if mid not in broken and row["kind"] == "retired":
                continue
            records[mid] = {"stage": "UNKNOWN",
                            "gate": "BROKEN: " + broken.get(mid, row["reason"]),
                            "tickets": {}, "commits": {}}
            continue
        state = states[mid]
        mission = root / "missions" / mid
        gate = "none"
        escalation = ""
        if state.get("awaitingHuman") is True:
            gate = "awaiting-human: " + str(state.get("pendingQuestion") or "answer required")
            # S456 fix round 1, D4: remember WHICH KIND of gate this is, so the
            # alarm below does not tell the captain to run the answer verb on a
            # `scope` gate that refuses it.
            try:
                pending = read_object(mission / "pending.json")
                escalation = str(pending.get("escalationType") or "")
                escalation_stage = str(pending.get("stage") or "unknown")
            except (OSError, ValueError):
                escalation, escalation_stage = "", "unknown"
        elif isinstance(state.get("waitingOn"), list) and state["waitingOn"]:
            # S465 / F81 — A WAIT IS NOT A QUESTION, AND THE BOARD HAS TO SAY SO.
            # A parent waiting for its own passengers used to raise an
            # `awaitingHuman` gate, so a wait was indistinguishable from a
            # question: answering cleared it for a moment, `resolve-logs`
            # reported the children had not reached Verify, and the identical
            # gate came back. Three answers, three re-raises, nothing a human
            # could say. `waitingOn` is now the recorded state, and it must
            # appear HERE rather than fall through to `none` — a parent showing
            # no gate is a parent the reconciler would try to DRIVE.
            gate = ("waiting: " + ", ".join(str(c) for c in state["waitingOn"])
                    + " have not reached Verify")
        elif state.get("prdPending") is True:
            gate = "PRD required"
        elif state.get("paused") is True or (mission / "xo-stop").exists():
            gate = "paused"
        elif state["stage"] == "verify":
            gate = "verify: review required"
        elif state["stage"] == "align" and (mission / "feedback.md").exists():
            gate = "align: feedback requires human"
        tickets = {}
        commits = {}
        for ticket in sorted((mission / "tickets").glob("*")):
            if not ticket.is_dir():
                continue
            result = ticket / "result.json"
            if result.exists():
                data = read_object(result)
                tickets[ticket.name] = {"passed": data.get("passed")}
            sha = ticket / ".commit-sha"
            if sha.exists():
                commits[ticket.name] = sha.read_text().strip()
        records[mid] = {"stage": state["stage"], "gate": gate,
                        "tickets": tickets, "commits": commits,
                        "escalation": escalation,
                        "escalationStage": escalation_stage if escalation else ""}
        if state.get("awaitingHuman") is True:
            pending_path = mission / "pending.json"
            pending = read_object(pending_path) if pending_path.exists() else {}
            child_id = pending.get("blockedMission")
            if not child_id:
                # Compatibility with gates written before blockedMission existed.
                target = re.search(r"--mission\s+([a-zA-Z0-9_-]+)\b", gate)
                child_id = target.group(1) if target else None
            child = states.get(child_id)
            if child_id != mid and child:
                records[mid]["answerMission"] = child_id
                if child.get("awaitingHuman") is True:
                    records[mid]["decision"] = str(child.get("pendingQuestion") or
                                                   "answer required")
                else:
                    records[mid]["refreshParent"] = mid
                    records[mid]["decision"] = (
                        f"Mission {child_id} is currently at {child['stage']}; "
                        "refresh the parent's passenger coverage")
    return records


def alarm(root, mid, record, reason, deliver=True):
    gate = record["gate"]
    name = os.environ.get("LCARS_SELF_CMD", "lcars-ech")
    if record.get("refreshParent"):
        cure = (f"{name} exec lcars-resolve-logs/resolve-logs.sh refresh "
                f"--parent {record['refreshParent']}")
    elif gate.startswith("awaiting-human"):
        target = re.search(r"--mission\s+([a-zA-Z0-9_-]+)\b", gate)
        answer_mission = record.get("answerMission") or (target.group(1) if target else mid)
        # S456 fix round 1, D4 — A `scope` GATE DOES NOT GET THE ANSWER VERB.
        # This alarm is one of the surfaces that pushed the captain at the one
        # command the escalation check refuses. The text comes from
        # `gate-door.py`, the same single source every other surface uses; a
        # missing gate-door.py degrades to a plain statement that the answer verb
        # is refused, never to printing it.
        if record.get("escalation") == "scope":
            try:
                cure = GATE_DOOR["line"](answer_mission, "scope",
                                         record.get("escalationStage") or "unknown")
            except Exception:
                cure = ("NO RUNNABLE CURE — scope gate; the answer verb is "
                        "refused for it. Read its technicalDetail and ask the captain.")
        else:
            cure = (f'{name} exec lcars-respond/respond.sh answer --mission {answer_mission} '
                    '--answer "<decision>"')
    elif gate.startswith("waiting:"):
        # S465 / F81 — THE CURE IS NOT AN ANSWER, BECAUSE THERE IS NO QUESTION.
        # What moves a waiting parent is its passengers moving, so the command
        # names the FIRST passenger rather than pushing the captain at an answer
        # verb that would clear the gate and change nothing three times running.
        first = gate.removeprefix("waiting:").strip().split(",")[0].strip().split(" ")[0]
        cure = f"{name} drive {first}" if first else f"{name} next --all"
    elif gate.startswith("verify"):
        cure = f"{name} land {mid}"
    else:
        cure = f"{name} next --all"
    blocker = gate if gate != "none" else "no recorded stage, gate, ticket or commit change"
    summarised = False
    if record.get("decision"):
        blocker = "awaiting-human: " + record["decision"]
        summarised = True
    blocker = display(blocker)
    heading = (f"{display(reason)}: Mission {display(mid)}, "
               f"stage {display(record['stage'])}.\nBlocker: ")
    ending = (f".\nClear it: {display(cure)}\n"
              "No work was restarted or killed. Inspect the gate before retrying.")
    summary = "\nSummarised: 1 finding(s). Gate context trimmed."
    if len((heading + blocker + ending).encode()) > 1024:
        summarised = True
    available = 1024 - len((heading + ending + (summary if summarised else "")).encode())
    if available < 0:
        raise ValueError("watch: phone bound cannot fit the exact clearing command")
    blocker = blocker.encode()[:available].decode("utf-8", "ignore")
    body = heading + blocker + ending + (summary if summarised else "")
    print(body, flush=True)
    if not deliver:
        return
    hook = os.environ.get("LCARS_NOTIFY", str(Path(__file__).parent.parent / "lcars-run/notify.sh"))
    with subprocess.Popen([hook, mid, "no-progress", body],
                          env=dict(os.environ, LCARS_CFG=str(root / "config.json")),
                          stdout=sys.stderr, start_new_session=True) as delivery:
        try:
            status = delivery.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(delivery.pid, signal.SIGKILL)
            delivery.wait()
            raise
        if status:
            raise subprocess.CalledProcessError(status, delivery.args)


def measure(root, command, interval):
    directory = root / "autopilot"
    directory.mkdir(exist_ok=True)
    journal = directory / "watch-progress.json"
    current = snapshot(root)
    if command == "begin" and not journal.exists():
        previous = {}
    else:
        previous = read_object(journal)
    next_records = {}
    rows = []
    threshold = math.ceil(1800 / min(interval, 1800))
    for mid, record in current.items():
        old = previous.get(mid, {})
        changes = []
        if old:
            before = old["record"]
            for field in ("stage", "gate"):
                if before[field] != record[field]:
                    changes.append(f"{field} {before[field]} -> {record[field]}")
            for field, label in (("tickets", "ticket"), ("commits", "commit")):
                for key in sorted(before[field].keys() | record[field].keys()):
                    a = before[field].get(key, "none")
                    b = record[field].get(key, "none")
                    if a != b:
                        changes.append(f"{label} {key} {a} -> {b}")
        count = 0 if changes else old.get("noProgressCycles", 0) + 1
        if command == "begin":
            count = old.get("noProgressCycles", 0)
        next_records[mid] = {"record": record, "noProgressCycles": count,
                             "notified": old.get("notified", False) if not changes else False}
        if command == "begin" and old:
            next_records[mid] = old
        if command == "cycle":
            rows.append({"mission": mid, "record": record, "progressed": bool(changes),
                         "changes": changes, "noProgressCycles": count,
                         "thresholdCycles": threshold, "ts": time.time(),
                         "status": "advanced" if changes else
                         "escalated" if count >= threshold and record["stage"] != "done"
                         else "no-change"})
    with (directory / "watch-cycles.jsonl").open("a") as stream:
        for row in rows:
            stream.write(json.dumps(row, sort_keys=True) + "\n")
            if row["progressed"]:
                print(display(f"advanced: {row['mission']} " + "; ".join(row["changes"])))
            else:
                print(display(f"no change: {row['record']['stage']} {row['record']['gate']}, "
                      f"cycle {row['noProgressCycles']} of no progress "
                      f"(Mission {row['mission']})"))
    active = {mid: record for mid, record in current.items() if record["stage"] != "done"}
    if current and not active:
        print("watch: COMPLETE NOW — every in-scope Mission records stage done; "
              "no helper or drive was restarted.")
        if command == "begin":
            return 20
    cannot_act = command == "begin" and active and all(
        record["gate"] != "none" for record in active.values())
    if cannot_act:
        print("watch: CANNOT ACT AT START — every in-scope Mission is on a "
              "gate this observer cannot answer. NOT COVERAGE.")
        for mid, record in active.items():
            row = next_records[mid]
            if row["record"] != record:
                row.update(record=record, noProgressCycles=0, notified=False)
            if not row["notified"]:
                alarm(root, mid, record, "CANNOT ACT AT START — NOT COVERAGE")
                row["notified"] = True
            else:
                print(display(f"Blocker: {mid} {row['record']['gate']}"))
    stalled = [mid for mid, row in next_records.items()
               if row["record"]["stage"] != "done" and row["noProgressCycles"] >= threshold]
    for mid in stalled:
        row = next_records[mid]
        if not row["notified"]:
            alarm(root, mid, row["record"], "ESCALATED: no progress for 30 minutes")
            row["notified"] = True
        else:
            alarm(root, mid, row["record"],
                  "ESCALATED: no progress for 30 minutes (notification hook already succeeded)",
                  deliver=False)
    temporary = journal.with_suffix(".new")
    temporary.write_text(json.dumps(next_records, sort_keys=True) + "\n")
    temporary.replace(journal)
    return 10 if stalled or cannot_act else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("begin", "cycle", "check"))
    parser.add_argument("--lcars-dir", type=Path, required=True)
    parser.add_argument("--interval", type=float, required=True)
    args = parser.parse_args()
    try:
        if not math.isfinite(args.interval) or args.interval <= 0:
            raise ValueError("interval must be positive finite seconds")
        if args.command == "check":
            snapshot(args.lcars_dir)
            print("watch foreground self-check passed; no guard started.")
            return 0
        return measure(args.lcars_dir, args.command, args.interval)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"watch: NOT MONITORING: cannot measure progress: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
