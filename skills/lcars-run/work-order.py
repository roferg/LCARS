"""Mission-owned large-scale-change approval and bounded ticket recovery."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import fcntl
from contextlib import contextmanager


class Refusal(ValueError):
    pass


def load(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise Refusal(f"mission record {path} cannot be read: {error}") from error


def load_object(path):
    record = load(path)
    if not isinstance(record, dict):
        raise Refusal(f"mission record {path} must be a JSON object; restore the record")
    return record


def safe_path(value):
    if (not isinstance(value, str) or not value or value.startswith(("/", "~"))
            or "\\" in value or any(ord(c) < 32 for c in value)
            or any(part in ("", ".", "..", ".git") for part in value.split("/"))):
        raise Refusal(f"unsafe test path {value!r}")
    return value


def digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


def surface(ticket):
    paths = ticket.get("relevantFiles", []) + ticket.get("testFiles", [])
    return {safe_path(path) for path in paths}


def receipt_path(mission):
    return mission.parent.parent / "rollout-approvals" / f"{mission.name}.json"


def proof_scope_receipt(mission, ticket_id):
    return mission.parent.parent / "proof-scope-corrections" / mission.name / f"{ticket_id}.json"


def proof_scope_approval(mission, ticket, candidate=None):
    if mission is None:
        return None
    receipt = proof_scope_receipt(mission, ticket["id"])
    record = load(Path(candidate)) if candidate else (load(receipt) if receipt.exists() else None)
    if record is None or (candidate and record.get("ticket") != ticket["id"]):
        return None
    before = record.get("before", {})
    if (record.get("kind") != "proof-scope" or record.get("policy") != "correct-ticket"
            or record.get("mission") != mission.name or not record.get("reason", "").strip()
            or record.get("after") != [ticket]
            or {k: v for k, v in before.items() if k != "testFiles"}
            != {k: v for k, v in ticket.items() if k != "testFiles"}
            or not set(before.get("testFiles", [])) < set(ticket.get("testFiles", []))):
        raise Refusal(f"proof-scope correction does not cover ticket {ticket['id']}; "
                      "obtain a recorded correct-ticket correction from the captain or main")
    if not candidate and record not in load_object(mission / "decisions.json").get("decisions", []):
        raise Refusal("proof-scope correction has no matching append-only decision")
    return record


def approval(mission, plan=None):
    state = load_object(mission / "state.json")
    file = mission / "rollout-approval.json"
    receipt = receipt_path(mission)
    if (state.get("missionType") != "large-scale-change"
            and not file.exists() and not receipt.exists()):
        return None
    if not file.is_file():
        raise Refusal("large-scale-change requires Mission approval: declare-rollout")
    record = load_object(file)
    if not receipt.is_file() or load_object(receipt) != record:
        raise Refusal("rollout approval requires its repository-owned receipt; "
                      "a ticket cannot grant approval inside its Mission. "
                      "Renew captain approval with declare-rollout")
    if plan is None:
        plan = load(mission / "approved-plan.json")
    if (record.get("missionId") != state["id"] or not record.get("impact")
            or record.get("planDigest") != digest(plan)):
        raise Refusal("rollout approval does not cover this plan; obtain one approval "
                      "for the complete sharded rollout with declare-rollout")
    return record


def proof_paths(mission, ticket_id, paths):
    """The approved obligations run even when the worker had no cause to edit them."""
    file = mission / "approved-plan.json"
    if file.exists():
        plan = load(file)
        tickets = plan["tickets"] if isinstance(plan, dict) else plan
        ticket = next((t for t in tickets if t["id"] == ticket_id), None)
        if ticket is None:
            raise Refusal(f"ticket {ticket_id} is absent from the Mission plan")
        approved = ticket.get("testFiles", [])
        if not isinstance(approved, list):
            raise Refusal(f"ticket {ticket_id} requires approved testFiles")
        paths = list(paths) + approved
    return sorted({safe_path(path) for path in paths if path})


def ticket_scope(mission, ticket_id, paths, plan=None, tests_only=False,
                 edits_only=False):
    if plan is None:
        if not (mission / "approved-plan.json").exists():
            # Historical tickets have no plan surface; their existing declared
            # test-edit and package gates still apply. A rollout never uses this.
            return approval(mission, [])
        plan = load(mission / "approved-plan.json")
    record = approval(mission, plan)
    tickets = plan["tickets"] if isinstance(plan, dict) else plan
    ticket = next((t for t in tickets if t["id"] == ticket_id), None)
    if ticket is None:
        raise Refusal(f"ticket {ticket_id} is absent from the Mission plan")
    declared = surface(ticket)
    if record:
        outside = {safe_path(path) for path in paths} - declared
        if outside:
            raise Refusal(f"ticket {ticket_id} exceeds its own declared surface: "
                          + ", ".join(sorted(outside)))
    elif tests_only and "testFiles" in ticket:
        approved = ticket["testFiles"]
        if not isinstance(approved, list):
            raise Refusal(f"ticket {ticket_id} requires approved testFiles")
        expected = {safe_path(path) for path in approved}
        actual = {safe_path(path) for path in paths}
        missing = set() if edits_only else expected - actual
        if missing or actual - expected:
            raise Refusal(f"ticket {ticket_id} proof differs from approved testFiles; "
                          f"missing: {', '.join(sorted(missing)) or 'none'}; "
                          f"unapproved: {', '.join(sorted(actual - expected)) or 'none'}. "
                          "Restore the approved tests or obtain a revised plan.")
    return record


def admit(missions, mission_id, check_self=True):
    candidates = {file.parent for file in missions.glob("*/state.json")}
    candidates.update(file.parent for file in missions.glob("*/rollout-approval.json"))
    candidates.update(missions / file.stem
                      for file in (missions.parent / "rollout-approvals").glob("*.json"))
    for mission in sorted(candidates):
        file = mission / "state.json"
        state = load_object(file)
        if state.get("id") == mission_id:
            if check_self:
                approval(file.parent)
            continue
        if state.get("stage") == "done":
            continue
        if (state.get("missionType") == "large-scale-change"
                or (file.parent / "rollout-approval.json").exists()
                or receipt_path(file.parent).exists()):
            raise Refusal(f"exclusive rollout {state.get('id', file.parent.name)} "
                          "is in flight; no other chunk may land until it is Done. "
                          "Nothing has been merged")


@contextmanager
def landing_lock(missions):
    missions.parent.mkdir(parents=True, exist_ok=True)
    with (missions.parent / "rollout-landing.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Refusal("a landing or rollout approval is already in flight; retry "
                          "after it finishes. Nothing has been merged") from error
        yield


def declare(mission, file, impact):
    with landing_lock(mission.parent):
        declare_locked(mission, file, impact)


def declare_locked(mission, file, impact):
    state = load_object(mission / "state.json")
    if state.get("stage") == "done":
        raise Refusal("cannot declare a rollout on a Done Mission")
    if not impact.strip():
        raise Refusal("rollout approval requires a short change and impact statement")
    plan = load(file)
    if not isinstance(plan, list) or len(plan) < 2:
        raise Refusal("large-scale-change must be sharded into at least two tickets")
    ids = set()
    for ticket in plan:
        if not ticket.get("id") or ticket["id"] in ids:
            raise Refusal("rollout shards require unique ticket ids")
        ids.add(ticket["id"])
        if not surface(ticket) or not ticket.get("testFiles"):
            raise Refusal("every rollout shard requires explicit relevantFiles/testFiles")
    admit(mission.parent, state["id"], check_self=False)
    record = {"missionId": state["id"], "impact": impact, "planDigest": digest(plan),
              "shards": {ticket["id"]: sorted(surface(ticket)) for ticket in plan}}
    encoded = json.dumps(record, indent=2) + "\n"
    receipt = receipt_path(mission)
    receipt.parent.mkdir(exist_ok=True)
    receipt.write_text(encoded)
    (mission / "rollout-approval.json").write_text(encoded)
    state["missionType"] = "large-scale-change"
    (mission / "state.json").write_text(json.dumps(state, indent=2) + "\n")
    print(f"ROLLOUT APPROVED: {state['id']}; {len(plan)} shards; exclusive until Done.\n"
          f"Impact: {impact}")


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True,
                          text=True, capture_output=True).stdout.strip()


def reopen(mission, ticket_id, root):
    state = load_object(mission / "state.json")
    if git(root, "symbolic-ref", "--short", "HEAD") != state.get("branch"):
        raise Refusal("re-open on the Mission branch tip, not another checkout")
    paths = git(root, "diff", "--name-only", "HEAD").splitlines()
    paths += git(root, "ls-files", "--others", "--exclude-standard").splitlines()
    plan = load(mission / "approved-plan.json")
    tickets = plan["tickets"] if isinstance(plan, dict) else plan
    ticket = next((t for t in tickets if t["id"] == ticket_id), None)
    if ticket is None or not surface(ticket):
        raise Refusal("re-open requires the ticket's own declared surface in the plan")
    ticket_scope(mission, ticket_id, paths, plan)
    # The old wave base belongs to the old invocation, never to a re-open.
    directory = mission / "tickets" / ticket_id
    (directory / ".commit-base").unlink(missing_ok=True)
    (directory / "reopen-base").write_text(git(root, "rev-parse", "HEAD") + "\n")


def main():
    action, directory, *args = sys.argv[1:]
    mission = Path(directory)
    if action == "declare":
        declare(mission, Path(args[0]), args[1])
    elif action == "admit":
        admit(mission, args[0])
    elif action == "scope":
        ticket_scope(mission, args[0], sys.stdin.read().splitlines())
    elif action == "proof-paths":
        print("\n".join(proof_paths(mission, args[0], sys.stdin.read().splitlines())))
    elif action == "unchanged-proof":
        edited = set(sys.stdin.read().splitlines())
        print("\n".join(path for path in proof_paths(mission, args[0], [])
                        if path not in edited))
    elif action == "reopen":
        reopen(mission, args[0], Path(args[1]))
    elif action == "land":
        with landing_lock(mission):
            admit(mission, args[0])
            sys.exit(subprocess.run(args[1:]).returncode)
    else:
        raise Refusal(f"unknown work order action: {action}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"work order refused: {error}", file=sys.stderr)
        sys.exit(1)
