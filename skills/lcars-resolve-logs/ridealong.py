#!/usr/bin/env python3
"""Durable passenger declarations consumed by the existing resolver gate."""
import json
from pathlib import Path
import subprocess
import sys
import time


def save(path, value):
    if path.name == "state.json":
        previous = read(path)
        changes = []
        for key, entry in value.items():
            if key not in previous or previous[key] != entry:
                changes.extend(("set", key, json.dumps(entry, ensure_ascii=True)))
        for key in previous.keys() - value.keys():
            changes.extend(("unset", key, ""))
        if changes:
            library = Path(__file__).parent / "../lcars-init/lcars-state.sh"
            subprocess.run([
                "bash", "-c",
                '. "$1" || exit; shift; state="$1"; shift; '
                'while [ "$#" -gt 0 ]; do '
                'if [ "$1" = set ]; then lcars_state_set "$state" "$2" "$3" || exit; '
                'else lcars_state_unset "$state" "$2" || exit; fi; shift 3; done',
                "ridealong-state", str(library), str(path), *changes,
            ], check=True)
        return
    text = json.dumps(value, indent=2, ensure_ascii=True) + "\n"
    if not path.exists() or path.read_text() != text:
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(text)
        temporary.replace(path)


def read(path):
    return json.loads(path.read_text())


def mission_path(root, mission, *parts):
    if not isinstance(mission, str) or not mission or mission in (".", "..") or "/" in mission:
        raise ValueError("invalid Mission id in Verify routing")
    base = root.resolve()
    directory = (base / mission).resolve()
    candidate = directory.joinpath(*parts).resolve()
    if (directory == base or not directory.is_relative_to(base)
            or candidate == base or not candidate.is_relative_to(base)):
        raise ValueError(f"Mission {mission} escapes the Missions directory")
    return candidate


def mission_directory(root, mission):
    directory = mission_path(root, mission)
    for name in ("state.json", "pending.json", "events.jsonl", "ridealong-verify-gate.json"):
        path = mission_path(root, mission, name)
        mission_path(root, mission, name + ".tmp")
        mission_path(root, mission, name + ".lcars-tmp")
        mission_path(root, mission, path.with_suffix(path.suffix + ".tmp"))
        mission_path(root, mission, str(path) + ".lcars-tmp")
    return directory


def verify_root(root, mission):
    seen = set()
    for _ in range(64):
        if not isinstance(mission, str) or not mission or mission in (".", "..") or "/" in mission:
            raise ValueError("invalid Mission id in Verify routing")
        if mission in seen:
            raise ValueError(f"cycle in Verify routing at {mission}")
        seen.add(mission)
        state = read(mission_directory(root, mission) / "state.json")
        parent = state.get("verifyWith")
        if not parent:
            return mission
        mission = parent
    raise ValueError("Verify routing exceeds the 64-Mission limit")


def event(directory, title, detail):
    with (directory / "events.jsonl").open("a") as stream:
        stream.write(json.dumps({"type": "decided_alone", "ts": time.time(),
                                 "title": title, "detail": detail}) + "\n")


def main():
    if sys.argv[1] == "blocker":
        root, parent_id, child_id = sys.argv[2:]
        directory = mission_directory(Path(root), child_id)
        path = directory / "state.json"
        if not path.is_file():
            print(f"Mission {child_id}: state.json is missing.")
            return
        child = read(path)
        if not isinstance(child, dict) or not isinstance(child.get("stage"), str):
            raise ValueError(f"Mission {child_id}: state.json has no current stage")
        stage = child["stage"]
        status = ("awaiting a captain decision" if child.get("awaitingHuman") is True
                  else "not awaiting a captain decision")
        print(f"Mission {child_id} is currently at {stage}, {status}; "
              f"re-evaluate the logged-bug batch for Mission {parent_id}.")
        return
    if sys.argv[1] == "paths":
        root = Path(sys.argv[2])
        for directory in sorted(root.iterdir()):
            if directory.is_dir() or directory.is_symlink():
                mission_directory(root, directory.name)
        return
    if sys.argv[1] == "root":
        print(verify_root(Path(sys.argv[2]), sys.argv[3]))
        return
    if sys.argv[1] == "gate":
        root, parent_id, coverage, ready = sys.argv[2:]
        directory = mission_directory(Path(root), parent_id)
        path = directory / "pending.json"
        state = read(directory / "state.json")
        pending = read(path) if path.exists() else {}
        if pending and pending.get("kind") not in ("reverify", "reverify-blocked"):
            # === S469 / F71 — THE COVERAGE RIDES BESIDE THE UNRELATED GATE ===
            #
            # This used to `raise`, and the refusal was HALF right: the
            # captain's open question must survive, and replacing it with a
            # coverage ask would destroy it. What was wrong is that nothing
            # could then declare a ride-along at all — and because `lcars log`
            # runs `resolve-logs attach` on its own filing path, EVERY bug
            # filed against a parent carrying an unrelated gate came back as
            # "No bug mission was filed" for a Mission that was on disk. That
            # is how missions 002 and 004 were double-filed on 2026-12-23.
            #
            # So neither record is replaced and no SECOND gate is raised: the
            # coverage is APPENDED to the questions of the gate that is already
            # standing. `kind` and `stage` are untouched, so `gate-door.py`
            # still routes a `scope` gate to its own refusal and the inbox
            # still refuses to print a command that gate rejects. The coverage
            # reaches its reader through the one record every surface already
            # opens — `lcars answer`'s inbox, the board's card, `respond show`
            # — rather than through a new field nobody reads.
            #
            # A gate with no `kind` at all takes this path too: an untyped
            # question is somebody's open question, and overwriting it would
            # lose it exactly as a typed one.
            questions = [q for q in (pending.get("questions") or [])
                         if isinstance(q, str)]
            if coverage not in questions:
                questions.append(coverage)
            pending["questions"] = questions
            save(path, pending)
            print("\n".join(questions))
            return
        pending = {"kind": "reverify" if ready == "1" else "reverify-blocked"}
        pending["stage"] = state["stage"]
        pending["questions"] = [coverage]
        save(path, pending)
        print("\n".join(pending["questions"]))
        return
    if sys.argv[1] == "proof":
        directory = Path(sys.argv[2])
        root, mission = directory.parent, directory.name
        waves_path = mission_path(root, mission, "waves.json")
        if not waves_path.exists():
            sys.exit("not verified: no scheduled fix tickets")
        waves = read(waves_path)
        tickets = [ticket["id"] for wave in waves for ticket in wave["tickets"]]
        if not tickets:
            sys.exit("not verified: no scheduled fix tickets")
        for ticket in tickets:
            result = mission_path(root, mission, "tickets", ticket, "result.json")
            if not result.exists() or read(result).get("passed") is not True:
                sys.exit(f"not verified: {ticket} has no passing proof")
        return
    standalone = sys.argv[1] == "standalone"
    root, parent_id, bug_id, reason = sys.argv[2:] if standalone else sys.argv[1:]
    root = Path(root)
    parent_dir = mission_directory(root, parent_id)
    child_dir = mission_directory(root, bug_id)
    parent = read(parent_dir / "state.json")
    child = read(child_dir / "state.json")
    if child.get("parentMission") != parent_id or child.get("type") != "bug":
        raise ValueError(f"{bug_id} is not a logged bug of {parent_id}")
    if standalone:
        if child.get("verifyMode") != "standalone":
            child["verifyMode"] = "standalone"
            child["rideAlongReason"] = reason
            save(child_dir / "state.json", child)
            detail = f"{bug_id} keeps an independent Verify gate from {parent_id}: {reason}"
            event(child_dir, "Independent Verify declared", detail)
            event(parent_dir, "Independent Verify declared", detail)
        return
    pending_path = child_dir / "pending.json"
    pending = read(pending_path) if pending_path.exists() else {}
    if child.get("stage") == "verify" and child.get("awaitingHuman"):
        if pending.get("kind") not in (None, "reverify", "verify"):
            raise ValueError(f"{bug_id} has a non-Verify escalation; answer it before backfill")
    if child.get("verifyWith") != parent_id:
        child["verifyWith"] = parent_id
        child["verifyMode"] = "parent"
        child["rideAlongReason"] = reason
        save(child_dir / "state.json", child)
        event(child_dir, "Ride-along declared", f"{bug_id} verifies with {parent_id}: {reason}")
    passengers = parent.setdefault("verifyPassengers", [])
    if bug_id not in passengers:
        passengers.append(bug_id)
        passengers.sort()
        save(parent_dir / "state.json", parent)
        event(parent_dir, "Ride-along accepted", f"{parent_id} covers {bug_id}: {reason}")
    if child.get("stage") == "verify" and child.get("awaitingHuman"):
        child["awaitingHuman"] = False
        child.pop("pendingQuestion", None)
        save(child_dir / "state.json", child)
        if pending_path.exists():
            pending_path.rename(child_dir / "ridealong-verify-gate.json")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        sys.exit(f"lcars resolve-logs: {error}")
