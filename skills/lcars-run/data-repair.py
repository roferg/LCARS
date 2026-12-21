"""An approved JSON data region may change; its surrounding assertion may not."""
import json
import os
from pathlib import Path
import subprocess
import sys


def region(source, declaration):
    lines = source.splitlines(keepends=True)
    positions = []
    for key in ("startMarker", "endMarker"):
        marker = declaration[key].encode()
        found = [i for i, line in enumerate(lines) if line.rstrip(b"\r\n") == marker]
        if len(found) != 1:
            raise ValueError(f"dataRepair {key} must name one exact, unique marker line")
        positions.append(found[0])
    start, end = positions
    if start >= end:
        raise ValueError("dataRepair markers must surround a JSON data region")
    data = b"".join(lines[start + 1:end])
    value = json.loads(data)
    if not isinstance(value, (dict, list)):
        raise ValueError("dataRepair region must be a JSON object or array, not executable scan code")
    return b"".join(lines[:start + 1]), data, b"".join(lines[end:])


def validate(root, ticket):
    declaration = ticket.get("dataRepair")
    if declaration is None:
        return None
    if (not isinstance(declaration, dict)
            or set(declaration) != {"path", "startMarker", "endMarker"}
            or any(not isinstance(value, str) or not value.strip()
                   or "\n" in value or "\r" in value for value in declaration.values())):
        raise ValueError("dataRepair requires path, startMarker and endMarker strings")
    path = declaration["path"]
    if path not in (ticket.get("testFiles") or []):
        raise ValueError("dataRepair path must be one of the approved testFiles")
    if ticket.get("flipFlop") == "not-applicable":
        raise ValueError("dataRepair is a proof category, not a flipFlop waiver")
    file = root / path
    if not file.resolve().is_relative_to(root.resolve()) or not file.is_file():
        raise ValueError("dataRepair requires an existing assertion inside the repository")
    region(file.read_bytes(), declaration)
    return declaration


def check(mission, ticket_id, parent, root):
    plan = mission / "approved-plan.json"
    result_file = mission / "tickets" / ticket_id / "result.json"
    result = json.loads(result_file.read_text()) if result_file.exists() else {}
    requested = result.get("dataRepair")
    if not plan.exists():
        if requested is not None:
            raise ValueError(f"dataRepair (data-repair) is a plan-approved proof category; "
                             f"ticket {ticket_id} has no dataRepair approval in "
                             "approved-plan.json; a worker result cannot grant it")
        return
    tickets = json.loads(plan.read_text())
    ticket = next((t for t in tickets if t["id"] == ticket_id), None)
    if ticket is None:
        raise ValueError(f"ticket {ticket_id} is absent from the approved plan")
    if requested is not None and requested != ticket.get("dataRepair"):
        raise ValueError(f"dataRepair (data-repair) is a plan-approved proof category; "
                         f"ticket {ticket_id} has no matching dataRepair approval in "
                         "approved-plan.json; a worker result cannot grant it")
    declaration = validate(root, ticket)
    if declaration is None:
        return

    def git(*args):
        return subprocess.run(
            [os.environ.get("LCARS_GIT_BIN", "git"), "-C", str(root), *args],
            capture_output=True, check=True).stdout

    path = declaration["path"]
    changed = set(filter(None, git(
        "diff", "--no-renames", "--name-only", "-z", parent, "--").decode().split("\0")))
    changed.update(p for p in git("ls-files", "--others", "--exclude-standard", "-z")
                   .decode().split("\0") if p and not (root / p).is_symlink())
    if changed != {path}:
        raise ValueError("dataRepair may change only its approved data-bearing assertion; "
                         "other edits cannot borrow this proof category")
    before = region(git("show", f"{parent}:{path}"), declaration)
    after = region((root / path).read_bytes(), declaration)
    if before[0] != after[0] or before[2] != after[2]:
        raise ValueError(f"dataRepair refused: scan changed outside the approved JSON data region: {path}")
    if before[1] == after[1]:
        raise ValueError("dataRepair has no declared data change to prove")
    print(f"approved data/manifest repair: scan unchanged outside the approved JSON data region in {path}")


if __name__ == "__main__":
    try:
        mission, ticket, parent, root = sys.argv[1:]
        check(Path(mission), ticket, parent, Path(root))
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"data repair refused: {error}", file=sys.stderr)
        sys.exit(1)
