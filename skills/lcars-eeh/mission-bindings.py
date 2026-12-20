"""Enumerate the Mission references held by an ECH job."""
import json
import os
from pathlib import Path
import shlex
import sys


def bindings(job):
    result = {}

    def add(mid, *path):
        if isinstance(mid, str) and mid:
            result.setdefault(mid, []).append(path)

    for key, row in (job.get("missions") or {}).items():
        if isinstance(row, dict):
            add(row.get("id"), "missions", key, "id")
    for field in ("drivers", "units", "liveChecks", "validations"):
        for mid in job.get(field) or {}:
            add(mid, field, mid)
    for seat, row in (job.get("delegates") or {}).items():
        if isinstance(row, dict):
            for field in ("mission", "unit"):
                add(row.get(field), "delegates", seat, field)
    for key, row in (job.get("questions") or {}).items():
        if isinstance(row, dict):
            add(row.get("mission"), "questions", key, "mission")
    pending = job.get("pending")
    if isinstance(pending, dict):
        add(pending.get("mission"), "pending", "mission")
    return result


def main():
    command, filename, mid, selfcmd, *args = sys.argv[1:]
    path = Path(filename)
    job = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(job, dict):
        raise ValueError(f"{path}: expected an object")
    references = bindings(job).get(mid, [])
    if command == "clear" and len(args) == 1:
        key = next((key for key in references if ".".join(key) == args[0]), None)
        if key is None:
            raise ValueError(f"{args[0]} does not reference {mid}; nothing changed")
        if key[0] == "delegates":
            seat = job["delegates"][key[1]]
            if seat.get("status") != "done" or (path.parent / "delegates" / key[1] / "OPEN").exists():
                raise ValueError("seat is not closed; first run "
                                 + shlex.join([selfcmd, "delegate", "close", key[1]])
                                 + "; nothing changed")
        current = job
        for part in key[:-1]:
            current = current[part]
        del current[key[-1]]
        temporary = path.with_name(path.name + f".tmp.{os.getpid()}")
        try:
            temporary.write_text(json.dumps(job, indent=2) + "\n")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        print(f"cleared reference {args[0]} -> {mid}; all other job records preserved")
        return
    if command != "list" or args:
        raise ValueError("expected list or clear <key>")
    for key in references:
        print("  " + ".".join(key))
        if key[0] == "delegates":
            seat = job["delegates"][key[1]]
            if seat.get("status") != "done" or (path.parent / "delegates" / key[1] / "OPEN").exists():
                print("    First close the seat: " + shlex.join([selfcmd, "delegate", "close", key[1]]))
        print("    " + shlex.join([selfcmd, "record", "--clear-reference", ".".join(key), mid]))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError) as error:
        sys.exit(f"lcars ech: Mission bindings: {error}")
