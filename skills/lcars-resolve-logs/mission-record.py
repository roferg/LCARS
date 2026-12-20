"""Read a Mission's disposition, including the retirement accounting."""
import json
from pathlib import Path
import sys


STAGES = ("align", "research", "validate", "plan", "plan-review",
          "schedule", "implement", "verify", "done")


def read_object(path):
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected an object")
    return value


def resolve(missions, mid):
    path = missions / mid / "state.json"
    archive = missions.parent / "archived-missions" / mid
    kind, reason = "live", ""
    # This is resolve-logs' passenger rule: an archive is not a disposition.
    # Only retirement.json accounts for a Mission that left the live directory.
    if not path.is_file():
        marker = archive / "retirement.json"
        if marker.is_file():
            path = archive / "state.json"
            try:
                reason = read_object(marker).get("reason") or "(no reason recorded)"
            except (OSError, ValueError) as error:
                return {"kind": "broken", "statePath": str(path), "state": {},
                        "reason": f"unreadable retirement.json: {error}"}
            kind = "retired"
        else:
            reason = ("archived with no retirement.json; nothing records why"
                      if archive.is_dir() else "no Mission and no archive for this id")
            return {"kind": "broken", "statePath": str(path), "state": {}, "reason": reason}
    try:
        state = read_object(path)
        if kind != "retired" and state.get("stage") not in STAGES:
            raise ValueError(f"{path}: missing or invalid stage")
    except (OSError, ValueError) as error:
        state = {}
        if kind != "retired":
            kind, reason = "broken", f"unreadable or incomplete state.json: {error}"
    return {"kind": kind, "statePath": str(path), "state": state, "reason": reason}


if __name__ == "__main__":
    record = resolve(Path(sys.argv[1]), sys.argv[2])
    if sys.argv[3:] == ["--shell"]:
        status = ("Retired - settled, not driven - " + str(record["reason"])
                  if record["kind"] == "retired" else "MISSING - " + str(record["reason"]))
        print(record["statePath"] + "\t" + status.replace("\t", " ").replace("\n", " "))
    elif sys.argv[3:] == ["--stage"]:
        print("SETTLED" if record["kind"] == "retired" else
              "UNKNOWN" if record["kind"] == "broken" else record["state"]["stage"])
    else:
        print(json.dumps(record))
