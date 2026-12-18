#!/usr/bin/env python3
"""Derived mission conditions; phase is never a claim of forward progress."""
import argparse
from datetime import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


PROGRESS_EVENTS = {"stage_done", "ticket_green", "ticket_postcommit_ok"}
DRIVABLE_STAGES = {"align", "research", "validate", "plan", "plan-review",
                  "schedule", "implement"}


def read_json(path):
    with path.open() as stream:
        return json.load(stream)


def driver_pid(mission):
    for path in (mission / "driver.lock/pid", mission / "drive.pid", mission / "stage.pid"):
        try:
            owners = path.read_text().splitlines()
        except FileNotFoundError:
            continue
        for owner in owners[:2] if path.name == "stage.pid" else owners[:1]:
            try:
                pid = int(owner)
            except ValueError:
                continue
            if pid <= 0:
                continue
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                continue
            except PermissionError:
                pass
            return pid
    return None


def progress(mission, include_liveness=True):
    """Starts prove recent activity, not a successful advance for retry budgets."""
    latest = 0
    outcomes = []
    try:
        with (mission / "events.jsonl").open() as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue  # An append in flight is not a completed event.
                if not isinstance(event, dict):
                    raise ValueError("events.jsonl contains a non-object event")
                kind = event.get("type")
                if kind in PROGRESS_EVENTS or kind == "stage_start":
                    latest = max(latest, float(event.get("ts", 0)))
                if kind in PROGRESS_EVENTS:
                    outcomes.append(event)
    except FileNotFoundError:
        pass
    if include_liveness:
        try:
            live = read_json(mission / "worker-liveness.json")
            if not isinstance(live, dict):
                raise ValueError("worker-liveness.json must contain an object")
            latest = max(latest, float(live.get("lastOutputTs", 0)))
        except FileNotFoundError:
            pass
    return latest, outcomes


def health(mission):
    try:
        state = read_json(mission / "state.json")
    except (FileNotFoundError, json.JSONDecodeError) as error:
        return {"stage": None, "condition": "unknown", "canResume": False,
                "reason": f"Cannot read state.json: {error}"}
    if not isinstance(state, dict):
        return {"stage": None, "condition": "unknown", "canResume": False,
                "reason": "state.json must contain an object"}
    stage = state.get("stage")
    pid = driver_pid(mission)
    evidence_error = None
    try:
        latest, _ = progress(mission)
    except (ValueError, TypeError) as error:
        latest = 0
        evidence_error = f"Cannot read progress evidence: {error}"
    try:
        started = (mission / "drive.pid").read_text().splitlines()[1]
        latest = max(latest, datetime.fromisoformat(started.replace("Z", "+00:00")).timestamp())
    except (FileNotFoundError, IndexError, ValueError):
        pass
    grace = float(os.environ.get("LCARS_HEALTH_GRACE", "300"))
    condition = "stopped"
    if pid:
        condition = "working" if time.time() - latest <= grace else "unknown"
    if evidence_error:
        condition = "unknown"
    if stage == "done":
        condition = "complete"
    elif state.get("awaitingHuman") is True:
        condition = "waiting-human"
    elif (state.get("paused") is True or (mission / "xo-stop").exists()
          or (isinstance(state.get("parentMission"), str) and state["parentMission"]
              and (mission.parent / state["parentMission"] / "xo-stop").exists())):
        condition = "paused"
    elif state.get("prdPending") is True:
        condition = "waiting-human"
    elif stage == "verify":
        condition = "review"
    elif stage == "align" and (mission / "feedback.md").exists():
        condition = "waiting-human"
    elif stage not in DRIVABLE_STAGES:
        condition = "unknown"
    supervised = False
    try:
        with (mission / "recovery.lock").open() as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                supervised = True
    except FileNotFoundError:
        pass
    reason = evidence_error or state.get("failedReason")
    if condition == "stopped" and not supervised:
        reason = "stalled / unsupervised" + (f": {reason}" if reason else "")
    return {
        "stage": stage,
        "condition": condition,
        "canResume": condition == "stopped",
        "driverPid": pid,
        "lastProgressAt": latest or None,
        "graceSeconds": grace,
        "supervised": supervised,
        "reason": reason,
    }


def fingerprint(mission):
    try:
        state = read_json(mission / "state.json")
    except json.JSONDecodeError:
        return hashlib.sha256((mission / "state.json").read_bytes()).hexdigest()
    if not isinstance(state, dict):
        return hashlib.sha256((mission / "state.json").read_bytes()).hexdigest()
    try:
        _, outcomes = progress(mission, include_liveness=False)
    except (ValueError, TypeError) as error:
        outcomes = [{"error": str(error)}]
    try:
        answers = (mission / "answers.json").read_text()
    except FileNotFoundError:
        answers = ""
    # Neither a new launch, a heartbeat nor a rewritten failure buys more tries.
    value = [state.get("stage"), state.get("awaitingHuman"), state.get("paused"),
             answers, outcomes]
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def save_record(mission, record):
    path = mission / "recovery.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(record) + "\n")
    temporary.replace(path)


def load_record(mission):
    try:
        record = read_json(mission / "recovery.json")
        if (not isinstance(record, dict)
                or not isinstance(record.get("fingerprint"), str)
                or type(record.get("attempts")) is not int
                or not 0 <= record["attempts"] <= 3
                or not isinstance(record.get("nextRetryAt"), (int, float))
                or not isinstance(record.get("notified"), bool)):
            raise ValueError("invalid recovery journal fields")
        return record
    except FileNotFoundError:
        return {}
    except ValueError as error:
        reason = f"Cannot read recovery.json; retry budget is unknown: {error}"
        print(reason, file=sys.stderr, flush=True)
        return {"fingerprint": fingerprint(mission), "attempts": 3,
                "nextRetryAt": 0, "notified": False, "error": reason}


def notify(mission, repo, record, reason):
    if record.get("notified"):
        return
    hook = os.environ.get("LCARS_NOTIFY", str(Path(__file__).with_name("notify.sh")))
    subprocess.run([hook, mission.name, "stalled", reason], cwd=repo,
                   env=dict(os.environ, LCARS_CFG=str(mission.parent.parent / "config.json")),
                   check=True, timeout=30)
    record["notified"] = True
    record["notification"] = reason
    save_record(mission, record)


def supervise(mission, repo, run_bin, once=False):
    interval = float(os.environ.get("LCARS_RECOVERY_INTERVAL", "15"))
    base = float(os.environ.get("LCARS_RECOVERY_BACKOFF", "120"))
    maximum = float(os.environ.get("LCARS_RECOVERY_BACKOFF_MAX", "3600"))
    if min(interval, base, maximum) <= 0 or maximum < base:
        raise ValueError("recovery intervals must be positive; maximum must be >= back-off")
    child = None
    with (mission / "recovery.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        record = load_record(mission)
        while (mission / "state.json").exists():
            if child is not None and child.poll() is not None:
                child = None
            answer = health(mission)
            key = fingerprint(mission)
            if key != record.get("fingerprint"):
                record = {"fingerprint": key, "attempts": 0, "nextRetryAt": 0,
                          "notified": False}
                save_record(mission, record)
            condition = answer["condition"]
            if condition in {"complete", "review", "paused"}:
                return
            if answer["canResume"] and child is None:
                if record["attempts"] >= 3:
                    notify(mission, repo, record, record.get("error") or
                           "Automatic resume made no progress after 3 attempts; "
                           "inspect recovery.log and answer or re-drive after fixing the cause.")
                    return
                if time.time() >= record["nextRetryAt"]:
                    delay = min(maximum, base * (2 ** record["attempts"]))
                    record["attempts"] += 1
                    record["nextRetryAt"] = time.time() + delay
                    save_record(mission, record)
                    with (mission / "recovery.log").open("a") as log:
                        child = subprocess.Popen(
                            ["bash", str(run_bin), "drive", "--mission", mission.name],
                            cwd=repo, stdin=subprocess.DEVNULL, stdout=log,
                            stderr=subprocess.STDOUT,
                            env=dict(os.environ, LCARS_RECOVERY_CHILD="1"))
            elif condition == "unknown":
                notify(mission, repo, record, answer.get("reason") or
                       "Progress evidence expired or the stage is unsupported; "
                       "a live owner is never interrupted. Inspect the mission.")
            if once:
                return
            time.sleep(interval)


def recover(missions, repo, run_bin):
    """One cheap opportunity to use the supervisor's locked, durable policy."""
    for state in missions.glob("*/state.json"):
        mission = state.parent
        if health(mission)["condition"] not in {"stopped", "unknown"}:
            continue
        if not any((mission / name).exists()
                   for name in ("events.jsonl", "answers.json", "drive.pid")):
            continue  # Merely filed Missions are not permission to hire.
        supervise(mission, repo, run_bin, once=True)


def watch(missions, repo, run_bin, stop):
    """The writable daemon also discovers drives lost before it started."""
    children = {}
    interval = float(os.environ.get("LCARS_RECOVERY_INTERVAL", "15"))
    if interval <= 0:
        raise ValueError("recovery interval must be positive")
    while not stop.is_set():
        children = {mission: child for mission, child in children.items()
                    if child.poll() is None}
        for state in missions.glob("*/state.json"):
            mission = state.parent
            child = children.get(mission)
            if child is not None and child.poll() is None:
                continue
            answer = health(mission)
            if answer["condition"] not in {"stopped", "unknown"}:
                continue
            if not any((mission / name).exists()
                       for name in ("events.jsonl", "answers.json", "drive.pid")):
                continue  # Filing a mission is not permission to start it.
            record = load_record(mission)
            if (record.get("fingerprint") == fingerprint(mission)
                    and record.get("attempts", 0) >= 3 and record.get("notified")):
                continue
            with (mission / "recovery.lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
            with (mission / "recovery.log").open("a") as log:
                children[mission] = subprocess.Popen(
                    [sys.executable, str(Path(__file__)), "supervise",
                     "--mission-dir", str(mission), "--repo", str(repo),
                     "--run-bin", str(run_bin)],
                    cwd=repo, stdin=subprocess.DEVNULL, stdout=log,
                    stderr=subprocess.STDOUT)
        stop.wait(interval)


def run_stage(mission, command):
    path = mission / "stage.pid"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(f"{os.getpid()}\n")
    temporary.replace(path)
    try:
        child = subprocess.Popen(command)
        temporary.write_text(f"{os.getpid()}\n{child.pid}\n")
        temporary.replace(path)
        return child.wait()
    finally:
        path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["health", "supervise", "recover", "stage"])
    parser.add_argument("--mission-dir", type=Path, required=True)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--run-bin", type=Path, default=Path(__file__).with_name("run.sh"))
    parser.add_argument("--summary", action="store_true")
    argv = sys.argv[1:]
    command = []
    if "--" in argv:
        index = argv.index("--")
        command = argv[index + 1:]
        argv = argv[:index]
    args = parser.parse_args(argv)
    if args.command == "health":
        answer = health(args.mission_dir)
        if args.summary:
            print(f"{args.mission_dir.name}  health: {answer['condition']}"
                  + (f" - {answer['reason']}" if answer.get("reason") else ""))
        else:
            print(json.dumps(answer))
    elif args.command == "supervise":
        supervise(args.mission_dir, args.repo, args.run_bin)
    elif args.command == "recover":
        recover(args.mission_dir, args.repo, args.run_bin)
    else:
        if not command:
            parser.error("stage requires a command after --")
        sys.exit(run_stage(args.mission_dir, command))


if __name__ == "__main__":
    main()
