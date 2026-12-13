"""Recorded package-local splits, not a general-purpose plan editor."""
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid


def load(path):
    return json.loads(path.read_bytes())


def encoded(value):
    return json.dumps(value, indent=2, ensure_ascii=True)


def encoded_ticket(ticket):
    # The plan validator needs ticket fields on separate lines, nested objects inline.
    return "{\n" + ",\n".join(
        f"  {json.dumps(key)}: {json.dumps(value, ensure_ascii=True)}"
        for key, value in ticket.items()) + "\n}"


def durable_write(path, value):
    with path.open("xb") as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())


def array_items(text):
    decoder = json.JSONDecoder()
    pos = text.index("[") + 1
    while True:
        pos = re.compile(r"[\s,]*").match(text, pos).end()
        if text[pos] == "]":
            return
        value, end = decoder.raw_decode(text, pos)
        yield value, pos, end
        pos = end


def field_span(text, name):
    decoder = json.JSONDecoder()
    pos = text.index("{") + 1
    while True:
        pos = re.compile(r"[\s,]*").match(text, pos).end()
        if text[pos] == "}":
            raise ValueError(f"missing {name}")
        key, pos = decoder.raw_decode(text, pos)
        pos = re.compile(r"\s*:\s*").match(text, pos).end()
        _, end = decoder.raw_decode(text, pos)
        if key == name:
            return pos, end
        pos = end


def replace_ticket(text, ticket_id, parts):
    matches = [(start, end) for t, start, end in array_items(text)
               if t["id"] == ticket_id]
    if len(matches) != 1:
        raise ValueError(f"expected exactly one {ticket_id} in plan")
    start, end = matches[0]
    return text[:start] + ",\n".join(encoded_ticket(t) for t in parts) + text[end:]


def split_waves(text, ticket_id, parts):
    waves = []
    found = 0
    for wave, start, end in array_items(text):
        if any(t["id"] == ticket_id for t in wave["tickets"]):
            found += 1
            for part in parts[:-1]:
                waves.append(encoded({"wave": 0, "tickets": [
                    {"id": part["id"], "title": part["title"], "issue": None}]}))
        waves.append(text[start:end])
    if found != 1:
        raise ValueError("the named ticket must occur in exactly one scheduled wave")
    for index, wave in enumerate(waves):
        start, end = field_span(wave, "wave")
        waves[index] = wave[:start] + str(index + 1) + wave[end:]
    return "[\n" + ",\n".join(waves) + "\n]\n"


def append_decision(text, decision):
    ledger = json.loads(text)
    if not isinstance(ledger.get("decisions"), list):
        raise ValueError("decisions.json must contain a decisions array")
    start, end = field_span(text, "decisions")
    raw = text[start:end]
    array = raw[:raw.rindex("]")]
    return (text[:start] + array + (",\n" if ledger["decisions"] else "\n")
            + encoded(decision) + "\n]" + text[end:])


def correction(mission, ticket_id, proposal, reason, run_script):
    if (mission / "correction-pending.json").exists():
        raise ValueError("incomplete correction: recover its archived transaction first")
    if not reason.strip():
        raise ValueError("a recorded reason is required")
    if (os.environ.get("LCARS_WORKER_ROLE")
            or any(os.environ.get(key, "") not in ("", "main")
                   for key in ("LCARS_ECH_AS", "LCARS_ECH_CALLER"))):
        raise ValueError("correction requires the captain or main, not a delegate")
    dirty = subprocess.run(
        ["git", "status", "--porcelain"], text=True, capture_output=True, check=True)
    if dirty.stdout.strip():
        raise ValueError("correction requires a clean committed tree; repair or "
                         "finish in-flight code rather than editing its plan")
    plan = load(mission / "approved-plan.json")
    matches = [t for t in plan if t["id"] == ticket_id]
    if len(matches) != 1:
        raise ValueError(f"no unique ticket {ticket_id} in approved-plan.json; "
                         "name exactly one existing ticket")
    original = matches[0]
    directory = mission / "tickets" / ticket_id
    result = directory / "result.json"
    if result.exists() and load(result).get("passed") is True:
        raise ValueError(f"{ticket_id} is already delivered; green work is immutable")
    if (directory / ".commit-sha").exists():
        raise ValueError(f"{ticket_id} has a recorded commit; correction cannot undo code")
    if directory.exists() and any(directory.iterdir()):
        raise ValueError("existing proof or attempts must be repaired in place, not "
                         "reset by a split; correction only accepts unstarted tickets")
    parts = load(proposal)
    mutable = {"id", "dependencies", "relevantFiles", "testFiles", "acceptanceCriteria"}
    scope = {k: v for k, v in original.items() if k not in mutable}
    if not isinstance(parts, list) or not parts or any(
            not isinstance(t, dict) or
            {k: v for k, v in t.items() if k not in mutable} != scope for t in parts):
        raise ValueError("scope is immutable: keep every delivery, criterion, "
                         "seam and gate declaration unchanged in each split")
    criteria = {json.dumps(c, sort_keys=True) for c in original["acceptanceCriteria"]}
    if (any(not isinstance(t.get("acceptanceCriteria"), list)
            or not t["acceptanceCriteria"] for t in parts)
            or {json.dumps(c, sort_keys=True) for t in parts
                for c in t["acceptanceCriteria"]} != criteria):
        raise ValueError("scope is immutable: distribute the exact original "
                         "acceptance criteria; no additions or removals")
    ids = [t.get("id") for t in parts]
    existing = {t["id"] for t in plan}
    if (len(parts) < 2 or ids[-1] != ticket_id
            or any(not isinstance(tid, str) or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_-]*", tid) for tid in ids)
            or len(set(ids)) != len(ids)
            or any(tid in existing or (mission / "tickets" / tid).exists()
                   for tid in ids[:-1])
            or any(t.get("dependencies") != (
                original.get("dependencies", []) if index == 0 else [ids[index - 1]])
                for index, t in enumerate(parts))):
        raise ValueError("split identity/dependency contract: use fresh safe IDs; "
                         "keep the original ID last and chain every proof leg "
                         "behind all original dependencies")
    for field in ("relevantFiles", "testFiles"):
        before = set(original.get(field, []))
        after = {p for t in parts for p in t.get(field, [])}
        if not before <= after:
            raise ValueError(f"cannot remove {field}: removing a failing obligation "
                             "is not repairing its cause")
        if field == "relevantFiles" and before != after:
            raise ValueError("scope is immutable: no new implementation paths")
    with tempfile.TemporaryDirectory(prefix=".correction-", dir=mission.parent) as tmp:
        path = Path(tmp) / "candidate.json"
        path.write_text(replace_ticket(
            (mission / "approved-plan.json").read_bytes().decode(), ticket_id, parts))
        result = subprocess.run(
            ["bash", run_script, "plan-check", "--mission", mission.name,
             "--plan", str(path)], text=True, capture_output=True, timeout=90)
        if result.stdout:
            print(result.stdout, end="")
        if result.stderr:
            print(result.stderr, end="", file=sys.stderr)
        if result.returncode:
            raise ValueError("candidate failed the fresh-plan contract; no correction saved")
    updates = {}
    for name in ("plan.json", "approved-plan.json"):
        raw = (mission / name).read_bytes().decode()
        current = next(t for t in json.loads(raw) if t["id"] == ticket_id)
        if current != original:
            raise ValueError("plan and approved plan disagree about the named ticket")
        updates[name] = replace_ticket(raw, ticket_id, parts).encode()
    updates["waves.json"] = split_waves(
        (mission / "waves.json").read_bytes().decode(), ticket_id, parts).encode()
    who = subprocess.run(
        ["git", "var", "GIT_AUTHOR_IDENT"], text=True, capture_output=True, check=True
    ).stdout.rsplit(" ", 2)[0]
    record = {
        "id": uuid.uuid4().hex, "ts": time.time(), "policy": "correct-ticket",
        "mission": mission.name, "ticket": ticket_id, "who": who,
        "reason": reason, "before": original, "after": parts,
        "detail": f"correct-ticket: {ticket_id} split by {who}; reason: {reason}",
    }
    with (mission / "ceiling-policy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger = mission / "decisions.json"
        updates["decisions.json"] = append_decision(
            ledger.read_bytes().decode() if ledger.exists() else '{"decisions":[]}\n',
            record).encode()
        events = mission / "events.jsonl"
        previous = events.read_bytes() if events.exists() else b""
        updates["events.jsonl"] = previous + (
            json.dumps({"ts": record["ts"], "type": "plan_corrected",
                        "stage": "implement", "detail": record["detail"],
                        "data": record}) + "\n").encode()
        archive = mission / "corrections" / record["id"]
        archive.mkdir(parents=True)
        for name, value in updates.items():
            path = mission / name
            if path.exists():
                (archive / (name + ".before")).write_bytes(path.read_bytes())
            durable_write(archive / (name + ".after"), value)
            durable_write(archive / (name + ".publish"), value)
        durable_write(archive / "decision.json", (encoded(record) + "\n").encode())
        pending = mission / "correction-pending.json"
        durable_write(pending, (encoded({
            "id": record["id"], "archive": str(archive.relative_to(mission)),
            "recovery": "Inspect before/after files; restore or finish all files, "
                        "then remove this marker. Never drive a partial plan.",
        }) + "\n").encode())
        for name in ("decisions.json", "events.jsonl", "plan.json",
                     "approved-plan.json", "waves.json"):
            temporary = archive / (name + ".publish")
            os.replace(temporary, mission / name)
        pending.unlink()
    print(f"CORRECTED: {ticket_id}; recorded {record['id']}. "
          "No ticket was marked green; all proof gates still apply.")


if __name__ == "__main__":
    try:
        directory, ticket, proposal, reason, run_script = sys.argv[1:]
        correction(Path(directory), ticket, Path(proposal), reason, run_script)
    except (OSError, ValueError, KeyError, TypeError, StopIteration,
            subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
        print(f"correction refused: {error}", file=sys.stderr)
        sys.exit(1)
