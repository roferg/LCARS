"""Move an unlanded leaf ticket to a parked, local follow-on Mission."""
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sys
import tempfile
import subprocess
from datetime import datetime, timezone


def load(path):
    return json.loads(path.read_bytes())


def encoded(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def raw_ticket(plan, ticket_id):
    decoder = json.JSONDecoder()
    pos = 1
    while True:
        pos = re.compile(r"[\s,]*").match(plan, pos).end()
        if plan[pos] == "]":
            raise ValueError(f"ticket {ticket_id} is absent from approved-plan.json")
        ticket, end = decoder.raw_decode(plan, pos)
        if ticket["id"] == ticket_id:
            return plan[pos:end]
        pos = end


def externalize_dependencies(raw):
    decoder = json.JSONDecoder()
    pos = 1
    while True:
        pos = re.compile(r"[\s,]*").match(raw, pos).end()
        if raw[pos] == "}":
            return raw
        key, pos = decoder.raw_decode(raw, pos)
        pos = re.compile(r"\s*:\s*").match(raw, pos).end()
        _, end = decoder.raw_decode(raw, pos)
        if key == "dependencies":
            return raw[:pos] + "[]" + raw[end:]
        pos = end


def check_eligible(mission, ticket_id, run_script, respond_script):
    state = load(mission / "state.json")
    if state.get("stage") != "implement":
        raise ValueError("ticket deferral applies only in Implement")
    plan_bytes = (mission / "approved-plan.json").read_bytes()
    plan = json.loads(plan_bytes)
    waves = load(mission / "waves.json")
    first = next((t["id"] for w in waves for t in w["tickets"]), None)
    if state.get("missionType") == "initialization" and ticket_id == first:
        raise ValueError("cannot defer the initialization scaffold: later tickets need its runner")
    ticket = next((t for t in plan if t["id"] == ticket_id), None)
    if ticket is None:
        raise ValueError(f"no ticket {ticket_id} in approved-plan.json")
    if len(plan) <= 1:
        raise ValueError("cannot defer the last ticket: the origin would have no runnable work")
    result = mission / "tickets" / ticket_id / "result.json"
    if result.exists() and load(result).get("passed") is True:
        raise ValueError(f"{ticket_id} is already delivered (green/merged); nothing can be moved")
    if (mission / "tickets" / ticket_id / ".commit-sha").exists():
        raise ValueError(f"{ticket_id} has a recorded commit; deferring cannot undo landed code")
    dependents = [t["id"] for t in plan if ticket_id in t.get("dependencies", [])]
    if dependents:
        retry = shlex.join(["bash", run_script, "implement-ticket",
                            "--mission", state["id"], "--ticket", ticket_id])
        raise ValueError(f"{', '.join(dependents)} depend on {ticket_id}; "
                         "dependent tickets are never silently detached. Retry with "
                         f"{retry}")
    if state.get("awaitingHuman"):
        question = state.get("pendingQuestion", "")
        pending = load(mission / "pending.json")
        if (not question.startswith(f"Ticket {ticket_id} ")
                or pending.get("stage") != "implement"):
            answer = shlex.join(["bash", respond_script, "answer", "--mission",
                                 state["id"], "--answer", "<direction>"])
            raise ValueError(f"unrelated human gate: answer it with {answer} first")
    follow_id = f"{state['id']}-defer-{ticket_id}"
    follow = mission.parent / follow_id
    archive = mission / "deferrals" / ticket_id
    if follow.exists() or archive.exists():
        raise ValueError("deferral destination/archive already exists; inspect it before retrying")
    if not any(t["id"] == ticket_id for w in waves for t in w["tickets"]):
        raise ValueError(f"{ticket_id} is absent from waves.json")
    return state, plan_bytes, plan, ticket, waves, follow, archive


def defer(mission, ticket_id, reason, run_script, respond_script):
    state, plan_bytes, plan, ticket, waves, follow, archive = check_eligible(
        mission, ticket_id, run_script, respond_script)
    follow_id = follow.name
    record = {
        "ticketId": ticket_id, "fromMission": state["id"],
        "toMission": follow_id, "reason": reason,
        "at": datetime.now(timezone.utc).isoformat(),
        "sourceIssue": next(t.get("issue") for w in waves
                            for t in w["tickets"] if t["id"] == ticket_id),
        "dependencies": ticket.get("dependencies", []),
    }
    question = (f"Deferred from {state['id']}: {reason}. Wait until that Mission "
                "has landed and its base is up to date, then answer to schedule "
                f"{ticket_id}. Original dependencies: {record['dependencies']}.")
    next_state = {
        "id": follow_id, "title": ticket["title"], "type": "feature",
        "stage": "schedule", "branch": f"lcars/{follow_id}",
        "base": state.get("base", "main"), "githubIssue": None,
        "awaitingHuman": True, "pendingQuestion": question,
        "deferredFrom": record,
    }
    for key in ("workerBin", "workerModel", "stageModels"):
        if key in state:
            next_state[key] = state[key]
    new_state = dict(state)
    new_state.setdefault("deferredTickets", []).append(record)
    new_state.pop("awaitingHuman", None)
    new_state.pop("pendingQuestion", None)
    active_plan = [t for t in plan if t["id"] != ticket_id]
    active_waves = []
    for wave in waves:
        wave = dict(wave)
        wave["tickets"] = [t for t in wave["tickets"] if t["id"] != ticket_id]
        if wave["tickets"]:
            active_waves.append(wave)
    updates = {
        "approved-plan.json": encoded(active_plan),
        "waves.json": encoded(active_waves),
        "state.json": encoded(new_state),
    }
    if (mission / "plan.json").exists():
        updates["plan.json"] = encoded(
            [t for t in load(mission / "plan.json") if t["id"] != ticket_id])

    # Publish the full source snapshot before changing any active artifacts.
    archive.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".defer-", dir=mission) as tmp:
        staging = Path(tmp)
        source = staging / "source"
        source.mkdir()
        for name in ("state.json", "plan.json", "approved-plan.json", "waves.json",
                     "pending.json", "answers.json", "prd.md", "adr.md",
                     "validated-plan.md", "repo-map.md"):
            path = mission / name
            if path.exists():
                shutil.copy2(path, source / name)
        for name in ("manifests", "research", "attachments", "mockups"):
            if (mission / name).is_dir():
                shutil.copytree(mission / name, source / name)
        if (mission / "tickets" / ticket_id).is_dir():
            shutil.copytree(mission / "tickets" / ticket_id,
                            source / "ticket")
        (source / "deferral.json").write_bytes(encoded(record))
        raw = raw_ticket(plan_bytes.decode(), ticket_id)
        (source / "ticket.json").write_bytes(raw.encode())
        scheduled = externalize_dependencies(raw)
        destination = staging / "follow"
        destination.mkdir()
        shutil.copytree(source, destination / "source")
        (destination / "state.json").write_bytes(encoded(next_state))
        (destination / "pending.json").write_bytes(encoded(
            {"stage": "schedule", "questions": [question]}))
        (destination / "approved-plan.json").write_bytes(
            ("[\n" + scheduled + "\n]\n").encode())
        (destination / "plan.json").write_bytes(
            (destination / "approved-plan.json").read_bytes())
        (destination / "prd.md").write_text(
            f"# {ticket['title']}\n\nDeferred ticket {ticket_id} from "
            f"Mission {state['id']}.\n\nReason: {reason}\n\n"
            "The exact spec and acceptance criteria are in approved-plan.json; "
            "the original Mission artifacts are archived under source/.\n")
        if (source / "manifests").is_dir():
            shutil.copytree(source / "manifests", destination / "manifests")
        for name, value in updates.items():
            (staging / name).write_bytes(value)
        os.rename(source, archive)
        os.rename(destination, follow)
        try:
            for name in updates:
                os.replace(staging / name, mission / name)
        except OSError:
            for name in updates:
                shutil.copy2(archive / name, mission / name)
            os.rename(follow, mission.parent / f".incomplete-{follow_id}")
            raise
    print(f"DEFERRED: {ticket_id} -> {follow_id}\nReason: {reason}")
    print(f"Archived: deferrals/{ticket_id}; follow-on is local-only, awaiting-human.")
    print("Origin: " + shlex.join(
        ["bash", run_script, "drive", "--mission", state["id"]]))
    print("After the origin lands and its base is up to date: "
          + shlex.join(["bash", respond_script, "answer", "--mission", follow_id,
                        "--answer", "Origin landed; base is ready"]))


def defer_bookkeeping(mission, ticket_id, reason):
    state = load(mission / "state.json")
    directory = mission / "tickets" / ticket_id
    if state.get("stage") != "implement":
        raise ValueError("bookkeeping deferral applies only in Implement")
    if not (directory / "result.json").is_file() or load(
            directory / "result.json").get("passed") is not True:
        raise ValueError("bookkeeping cannot defer unfinished code: a green result is required")
    root = Path(subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], check=True,
        capture_output=True, text=True).stdout.strip())
    sha = (directory / ".commit-sha").read_text().strip()
    landed = subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", sha, state["branch"]],
        capture_output=True)
    dirty = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain"],
        check=True, capture_output=True, text=True).stdout
    if landed.returncode or dirty:
        raise ValueError("bookkeeping cannot defer pending code: recorded commit must "
                         "be landed and the working tree clean")
    if state.get("awaitingHuman") and not state.get(
            "pendingQuestion", "").startswith(f"Ticket {ticket_id} "):
        raise ValueError("unrelated human gate: answer it before deferring bookkeeping")
    archive = mission / "bookkeeping" / ticket_id
    if archive.exists():
        raise ValueError("bookkeeping already deferred; inspect its archive")
    follow_id = f"{state['id']}-bookkeeping-{ticket_id}"
    follow = mission.parent / follow_id
    if follow.exists():
        raise ValueError("bookkeeping follow-on already exists")
    record = {"kind": "bookkeeping", "ticketId": ticket_id, "reason": reason,
              "landedCommit": sha, "toMission": follow_id,
              "at": datetime.now(timezone.utc).isoformat()}
    question = f"Bookkeeping only for {state['id']}/{ticket_id}: {reason}. No code is deferred."
    next_state = {
        "id": follow_id, "title": reason, "missionType": "bookkeeping",
        "stage": "verify", "awaitingHuman": True, "pendingQuestion": question,
        "bookkeepingFrom": record,
    }
    state.setdefault("deferredBookkeeping", []).append(record)
    state.pop("awaitingHuman", None)
    state.pop("pendingQuestion", None)
    archive.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".bookkeeping-", dir=mission) as tmp:
        staging = Path(tmp)
        source = staging / "source"
        source.mkdir()
        for name in ("pending.json", "state.json"):
            if (mission / name).exists():
                shutil.copy2(mission / name, source / name)
        (source / "deferral.json").write_bytes(encoded(record))
        destination = staging / "follow"
        destination.mkdir()
        (destination / "state.json").write_bytes(encoded(next_state))
        (destination / "pending.json").write_bytes(encoded(
            {"stage": "verify", "questions": [question]}))
        (staging / "state.json").write_bytes(encoded(state))
        os.rename(source, archive)
        os.rename(destination, follow)
        os.replace(staging / "state.json", mission / "state.json")
    (mission / "pending.json").unlink(missing_ok=True)
    print(f"BOOKKEEPING DEFERRED: {ticket_id} -> {follow_id}; code and proof gates unchanged")


if __name__ == "__main__":
    checking = sys.argv[1:2] == ["--check"]
    try:
        if sys.argv[1:2] == ["--bookkeeping"]:
            defer_bookkeeping(Path(sys.argv[2]), *sys.argv[3:5])
        elif checking:
            check_eligible(Path(sys.argv[2]), *sys.argv[3:6])
        else:
            defer(Path(sys.argv[1]), *sys.argv[2:6])
    except ValueError as error:
        print(f"lcars run defer-ticket: {error}", file=sys.stderr)
        sys.exit(3 if checking else 1)
    except (OSError, KeyError, StopIteration, IndexError, subprocess.CalledProcessError) as error:
        print(f"lcars run defer-ticket: {error}", file=sys.stderr)
        sys.exit(1)
