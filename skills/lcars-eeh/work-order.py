"""The job's permission, never a repo preference or an inferred prose grant."""
import argparse
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import time


MISSION_RECORD = runpy.run_path(str(
    Path(__file__).resolve().parent.parent / "lcars-resolve-logs/mission-record.py"))
# S456: the ONE place the forward door's text lives, so the refusal below, the
# `pending.json` record and `respond.sh show` cannot drift apart again.
#
# S456 fix round 1, D7 — GUARDED, BECAUSE THIS IS MODULE SCOPE. Unguarded, a
# missing or unreadable gate-door.py made EVERY authority check in this file die
# on a raw FileNotFoundError traceback: fail-closed, which is right, but
# unactionable, and a partial install is a specific risk of this row (the
# captain's `~/.claude/skills/lcars-*` are symlinks into a checkout that may be
# mid-update). Permission is still never granted without it — the refusal in
# `forward_door` below re-raises — but the operator gets a sentence naming the
# file instead of a stack trace.
GATE_DOOR_PATH = Path(__file__).with_name("gate-door.py")
try:
    GATE_DOOR = runpy.run_path(str(GATE_DOOR_PATH))
except (OSError, ValueError, SyntaxError) as exc:
    GATE_DOOR = None
    GATE_DOOR_ERROR = f"{type(exc).__name__}: {exc}"
WORK_ORDER_SCHEMA = "lcars-work-order-v1"
MIGRATE_BINDINGS_COMMAND = "migrate-bindings"
MIGRATABLE_BINDING_FIELDS = ("ceiling_policy",)


class WaitPermission(Exception):
    pass


def read(path):
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain an object")
    return data


def active_order(mission):
    return recorded_order(mission.parent.parent / "autopilot.json")


def validate_ceiling_policy(order):
    policy = order.get("ceiling_policy")
    if policy not in ("ask", "park", "replan"):
        found = json.dumps(policy) if "ceiling_policy" in order else "<missing>"
        # Name only the values that WORK. `replan` is accepted by the membership
        # test below purely so it earns its own honest refusal; advertising it
        # here sent the captain to a second refusal for a verb nobody has built.
        raise ValueError("this work order must declare ceiling_policy: ask or park; "
                         f"found {found}. No permission is defaulted.")
    if policy == "replan":
        raise ValueError("ceiling_policy replan is unavailable: No per-ticket re-plan "
                         "command exists. Choose ceiling_policy: ask or park.")
    return policy


def migrate_bindings(path, field, apply, operator):
    if apply and (not operator or not operator.strip()):
        raise ValueError("migration --apply requires --by <operator>; "
                         "name who explicitly authorized this migration")
    if field not in MIGRATABLE_BINDING_FIELDS:
        raise ValueError(f"migration supports only {', '.join(MIGRATABLE_BINDING_FIELDS)}; identity, schema "
                         "and other permission fields cannot be migrated")
    declared = read(path).get("workOrder")
    if not isinstance(declared, dict) or field not in declared:
        raise ValueError(f"{field} is not declared on the work order; "
                         "no permission is defaulted")
    record, order = recorded_order(path)
    scope = recorded_scope(record)
    roots = {value["id"] for key, value in (record.get("missions") or {}).items()
             if key in scope and isinstance(value, dict)
             and isinstance(value.get("id"), str)}
    changes, missions = [], []
    for binding in sorted((path.parent / "missions").glob("*/work-order.json")):
        if not in_mission_tree(binding.parent, roots):
            continue
        missions.append(str(binding.parent))
        bound = read(binding)
        if bound == order:
            continue
        if ({key: value for key, value in bound.items() if key != field}
                != {key: value for key, value in order.items() if key != field}):
            raise ValueError(f"{binding}: not otherwise the same grant; "
                             "no bindings were changed")
        if field in bound:
            raise ValueError(f"{binding}: {field} already exists; will not overwrite "
                             "an existing permission. No bindings were changed")
        updated = dict(bound)
        updated[field] = order[field]
        changes.append({"path": str(binding.relative_to(path.parent)),
                        "old": bound, "new": updated})
    if not changes:
        print("No bindings need migration.")
        return
    print(f"Work order {order['id']}: fill {field} = {json.dumps(order[field])}",
          flush=True)
    for change in changes:
        print(f"  {change['path']}: <absent> -> {json.dumps(order[field])}",
              flush=True)
    if not apply:
        print("Preview only; nothing changed. Re-run with --apply --by <operator>.")
        return
    guard = Path(__file__).resolve().parent.parent / "lcars-run/driver-live.sh"
    result = subprocess.run(
        ["bash", str(guard), *missions], check=False)
    if result.returncode:
        raise ValueError("driver liveness check refused migration; no bindings were changed")
    event = {"event": "work-order-bindings-migration", "ts": int(time.time()),
             "by": operator, "workOrder": order["id"], "field": field,
             "bindings": changes}
    ledger = path.parent / "decisions.jsonl"
    previous = []
    if ledger.exists():
        source = ledger.read_text()
        if source and not source.endswith("\n"):
            raise ValueError("decisions.jsonl must end with a newline; restore the "
                             "ledger before retrying. No bindings were changed")
        previous = [json.loads(line) for line in source.splitlines()]
    # The append is the operator's durable intent, before any binding changes.
    # A retry after an I/O failure reuses it for the unfinished subset.
    recorded = any(
        isinstance(entry, dict)
        and entry.get("event") == event["event"]
        and entry.get("workOrder") == order["id"]
        and entry.get("field") == field
        and isinstance(entry.get("bindings"), list)
        and all(change in entry["bindings"] for change in changes)
        for entry in previous)
    if not recorded:
        with ledger.open("a") as handle:
            handle.write(json.dumps(event, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    print("Migration intent recorded in decisions.jsonl; interrupted applies may "
          "be retried without another record.", flush=True)
    for change in changes:
        binding = path.parent / change["path"]
        target = binding.with_name(binding.name + f".tmp.{os.getpid()}")
        try:
            with target.open("x") as handle:
                handle.write(json.dumps(change["new"], indent=2) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(target, binding.stat().st_mode)
            os.replace(target, binding)
        finally:
            target.unlink(missing_ok=True)
    print(f"Migrated {len(changes)} bindings; recorded in decisions.jsonl.")


def binding_migration_recovery():
    commands = []
    for field in MIGRATABLE_BINDING_FIELDS:
        command = f"lcars-ech {MIGRATE_BINDINGS_COMMAND} --field {field}"
        commands.append(
            f"If only {field} is absent from an otherwise identical grant, "
            f"preview with `{command}`; explicitly authorize the fill with "
            f'`{command} --apply --by "$(id -un)"`.')
    return " ".join(commands)


def repair_order(path, order):
    source = path.read_bytes().decode("utf-8")
    record = json.loads(source)
    if not isinstance(record, dict):
        raise ValueError(f"{path} must contain an object")
    existing = record.get("workOrder")
    if (isinstance(existing, dict) and existing.get("id")
            and existing.get("merge_policy") in ("merge", "wait")
            and existing.get("ceiling_policy") in ("ask", "park")):
        raise ValueError(f"workOrder {existing['id']} already has valid permission; "
                         "refusing to re-mint it")
    if isinstance(existing, dict) and existing.get("endedAt"):
        raise ValueError("this job has ended; its work order permission has expired")
    roots = {value["id"] for key, value in (record.get("missions") or {}).items()
             if key in (record.get("scope") or []) and isinstance(value, dict)
             and isinstance(value.get("id"), str)}
    bound_order = None
    for binding in sorted((path.parent / "missions").glob("*/work-order.json")):
        if not in_mission_tree(binding.parent, roots):
            continue
        bound = read(binding)
        if (not bound.get("id") or bound.get("endedAt")
                or bound.get("merge_policy") != order.get("merge_policy")
                or bound.get("ceiling_policy") != order.get("ceiling_policy")
                or (isinstance(existing, dict) and existing.get("id")
                    and bound["id"] != existing["id"])
                or (bound_order is not None and bound != bound_order)):
            raise ValueError(f"cannot restore the recorded permission in {binding}; "
                             "restore consistent saved Mission work orders matching "
                             "the captain's merge_policy and ceiling_policy, then retry "
                             "`lcars-ech init --repair-work-order --work-order <record>`")
        bound_order = bound
    # Bindings compare the whole grant, not just its id. Restore it without re-minting.
    if bound_order is not None:
        order = bound_order
    decoder = json.JSONDecoder()
    cursor = source.index("{") + 1
    spans = []

    def skip_space(index):
        while source[index] in " \t\r\n":
            index += 1
        return index

    # Decode top-level values for their spans; never re-serialize the job history.
    while True:
        cursor = skip_space(cursor)
        if source[cursor] == "}":
            break
        key, cursor = decoder.raw_decode(source, cursor)
        cursor = skip_space(cursor)
        start = skip_space(cursor + 1)
        _, end = decoder.raw_decode(source, start)
        if key == "workOrder":
            spans.append((start, end))
        cursor = skip_space(end)
        if source[cursor] == ",":
            cursor += 1
        else:
            break
    if len(spans) > 1:
        raise ValueError("repair refuses duplicate workOrder keys")
    permission = json.dumps(order)
    replacement = permission
    if spans:
        start, end = spans[0]
    else:
        start = end = cursor
        replacement = (", " if record else "") + '"workOrder": ' + replacement
    updated = (source[:start] + replacement + source[end:]).encode("utf-8")
    target = path.with_name(path.name + f".tmp.{os.getpid()}")
    try:
        target.write_bytes(updated)
        os.chmod(target, path.stat().st_mode)
        os.replace(target, path)
    finally:
        target.unlink(missing_ok=True)
    print("Repaired workOrder: " + permission)
    print("preserved every other byte in autopilot.json byte-for-byte; "
          "no job history was reset.")


def recorded_order(path):
    record = read(path)
    order = record.get("workOrder")
    marker = (json.dumps(order["schema"]) if isinstance(order, dict) and "schema" in order
              else "<missing>")
    recovery = (f'Expected workOrder.schema="{WORK_ORDER_SCHEMA}"; found {marker}. '
                "Repair only workOrder with `lcars-ech init --repair-work-order "
                "--work-order <record>`; every other byte is preserved. "
                "For a genuinely new job only, use "
                "`lcars-ech init --spec <spec> --work-order <record> "
                "--force`. Re-minting resets the job record; take a backup first.")
    if "workOrder" not in record:
        raise ValueError("no workOrder key; no work order permission recorded for this job. "
                         + recovery)
    if isinstance(order, dict) and order and "id" not in order:
        raise ValueError("workOrder has no id; this record predates this authority check "
                         "and was valid for the build that wrote it. This is not a missing "
                         "grant; nothing in the record is lost. Use the captain's own saved "
                         "answers from `lcars brief` as <record> to re-mint through init. "
                         + recovery)
    if not isinstance(order, dict) or not order.get("id"):
        raise ValueError("no work order permission recorded for this job. " + recovery)
    if order.get("endedAt"):
        raise ValueError("this job has ended; its work order permission has expired")
    if order.get("merge_policy") not in ("merge", "wait"):
        policy = json.dumps(order["merge_policy"]) if "merge_policy" in order else "<missing>"
        raise ValueError("this work order must declare merge_policy: merge or wait; "
                         f"found {policy}. " + recovery)
    validate_ceiling_policy(order)
    return record, order


def mission_root(mission, roots):
    current, seen = mission.name, set()
    while current and current not in seen and current not in roots:
        seen.add(current)
        record = MISSION_RECORD["resolve"](mission.parent, current)
        if record["kind"] == "broken":
            raise ValueError(f"{current}: {record['reason']}")
        state_path = record["statePath"]
        parent = record["state"].get("parentMission")
        if parent is not None and not isinstance(parent, str):
            raise ValueError(f"{state_path}: parentMission must be a string or null; "
                             "repair the recorded ancestry before retrying")
        current = parent
    return current if current in roots else None


def in_mission_tree(mission, roots):
    return mission_root(mission, roots) is not None


def recorded_scope(record):
    scope = record.get("scope")
    if not isinstance(scope, list) or any(not isinstance(key, str) for key in scope):
        found = type(scope).__name__ if "scope" in record else "missing"
        raise ValueError("autopilot.json scope must be a list of milestone strings; "
                         f"found {found}. Restore or repair the recorded scope "
                         "before retrying")
    return scope


def scope_roots(record):
    scope = recorded_scope(record)
    # ABSENT IS NOT CORRUPT. A legacy/degraded record can predate the
    # `missions` key entirely — `bind()` above already tolerates a legacy run
    # with no `workOrder` for the same reason, and every other reader of this
    # key elsewhere in ech.sh treats it the same way (`d.get("missions") or
    # {}`). No key recorded means no Mission has been bound to a milestone
    # yet, which is an ordinary, empty state — not a reason for the hourly
    # clock's tick to hard-error on every single heartbeat (S444). A key that
    # IS present but is the wrong type (a list, a string, …) is still real
    # corruption and still raises.
    missions = record.get("missions")
    if missions is None:
        missions = {}
    if not isinstance(missions, dict):
        raise ValueError("autopilot.json missions must contain an object; "
                         "restore or repair the scoped Mission records before retrying")
    return {value["id"]: key for key, value in missions.items()
            if key in scope and isinstance(value, dict)
            and isinstance(value.get("id"), str)}


def require_job_scope(record, mission):
    if not in_mission_tree(mission, scope_roots(record)):
        raise ValueError("Mission is outside this work order's scoped work; "
                         "record its scoped milestone before driving it")


def require_delegate_binding(path, unit, command):
    record = read(path)
    if unit not in recorded_scope(record):
        return
    missions = record.get("missions") or {}
    binding = missions.get(unit) or {}
    mid = binding.get("id") if isinstance(binding, dict) else None
    if isinstance(mid, str) and mid and (path.parent / "missions" / mid / "state.json").is_file():
        return
    raise ValueError(
        f"delegate: {unit} has no bound Mission on disk; nothing was minted. "
        "The main ECH must file the Mission first, then set MISSION_ID to its id "
        "and bind this scoped milestone before delegating.\n"
        f"run: {shlex.quote(command)} record {shlex.quote('missions.' + unit + '.id')} "
        '"${MISSION_ID:?set MISSION_ID to the filed Mission id}"')


def escalation_scope(path, unit):
    if unit == "-":
        return
    record = read(path)
    scope = recorded_scope(record)
    missions = record.get("missions") or {}
    if unit in scope:
        return
    name = next((key for key, value in missions.items()
                 if isinstance(value, dict) and value.get("id") == unit), unit)
    roots = {value["id"] for key, value in missions.items()
             if key in scope and isinstance(value, dict)
             and isinstance(value.get("id"), str)}
    mission = path.parent / "missions" / unit
    if (mission / "state.json").exists() and in_mission_tree(mission, roots):
        return
    raise ValueError(f"unit {name} is outside this work order's scope "
                     f"[{', '.join(scope)}]; add {name} to scope, or drop it. "
                     "No escalation was raised.")


def bind(mission):
    record_path = mission.parent.parent / "autopilot.json"
    if not record_path.exists() or not read(record_path).get("workOrder"):
        return  # A legacy run may drive, but cannot claim authority at a gate.
    record, order = active_order(mission)
    require_job_scope(record, mission)
    path = mission / "work-order.json"
    if path.exists():
        if read(path) != order:
            raise ValueError("Mission belongs to a different work order; no permission inherited. "
                             + binding_migration_recovery())
        return
    with path.open("x") as handle:
        handle.write(json.dumps(order, indent=2) + "\n")


def pickup(mission, caller):
    """Staff the work before any driver, including a direct factory invocation."""
    delegated = caller not in ("", "main")
    directory = mission.parent.parent
    path = directory / "autopilot.json"
    if not path.exists() and not caller:
        return  # Standalone LCARS, not an ECH job.
    record = read(path)
    mappings = record.get("missions") or {}
    ancestors, current = set(), mission.name
    while current and current not in ancestors:
        ancestors.add(current)
        current = read(mission.parent / current / "state.json").get("parentMission")
    owners = {}
    ledger = directory / "chunk-owners"
    if ledger.exists():
        for line in ledger.read_text().splitlines():
            mid, seat = line.split("\t")
            owners[mid] = seat
    for did, seat in (record.get("delegates") or {}).items():
        if delegated and did != caller:
            continue
        if not isinstance(seat, dict) or seat.get("validates"):
            continue
        marker = directory / "delegates" / did
        if not (marker / "BRIEF.md").is_file() or not (marker / "OPEN").is_file():
            continue
        unit = seat.get("unit")
        root = seat.get("mission") or (mappings.get(unit) or {}).get("id") or unit
        if root in ancestors or any(owners.get(mid) == did for mid in ancestors):
            return
    unit = next((key for key, value in mappings.items()
                 if isinstance(value, dict) and value.get("id") in ancestors), mission.name)
    if delegated:
        raise ValueError(
            f"build pickup: {caller} is not an open driving sub-ECH for {mission.name}; "
            "an unknown, closed, validating or out-of-chunk seat cannot pick it up. "
            f"Restore the minted seat identity, or have the MAIN ECH arrange "
            f"`lcars-ech delegate {unit}`. "
            "Nothing was driven or claimed.")
    raise ValueError(
        f"THE FIRST HOLOGRAM NEVER BUILDS: {unit} has no open driving sub-ECH. "
        f"If the tier is absent or historical T0, first `lcars-ech tier {unit} --tier T1 "
        f'--why "<reason>"`. Hand it off with `lcars-ech delegate {unit}`; '
        "that existing command mints "
        "the ECH brief and carries LCARS_ECH_AS and its seat boundary. "
        "Spot-testing, re-measuring a hand-back, live-check, approve, land and "
        "opinions downwards (including notes to a child's brief) stay legal; "
        "what is refused is picking up the unit. Nothing was driven or claimed.")


def reentry(mission, command):
    """F58's cure: the SAME command, re-run through the seat that carries an
    identity. A seat that lands here has already paid for the stage it tried to
    start, so what it needs back is something it can paste, not a description
    of the mechanism. `command` is what the calling script recorded in
    LCARS_ECH_REENTRY; with nothing recorded we still name the shape rather
    than nothing, because `lcars-ech exec <script> ...` is the answer either
    way."""
    typed = command.strip() or "<the script and arguments you just ran>"
    return ("\n  lcars-ech exec " + typed
            + "\n  A delegated seat exports its own identity from its brief "
              "(`export LCARS_ECH_AS=<seat>`); the main ECH needs no flag. "
              f"Nothing about Mission {mission.name} was read or changed.")


def anonymous(mission, command=""):
    """Recognize legacy captains and the terminal handoff for a live wait order."""
    try:
        record_path = mission.parent.parent / "autopilot.json"
        record = read(record_path) if record_path.exists() or record_path.is_symlink() else {}
        drivers = record.get("drivers", {})
        if not isinstance(drivers, dict):
            raise ValueError("autopilot.json drivers must contain an object")
        bound = mission / "work-order.json"
        bound_present = bound.exists() or bound.is_symlink()
        if bound_present:
            read(bound)
        assistant = "workOrder" in record or bound_present or bool(drivers)
    except (OSError, ValueError) as exc:
        raise ValueError("missing caller identity; cannot read assistant context: "
                         f"{exc}; repair the recorded context before retrying") from exc
    if assistant:
        if os.isatty(0):
            context, order = active_order(mission)
            if order["merge_policy"] == "wait" and bound_present and read(bound) == order:
                require_job_scope(context, mission)
                return
        raise ValueError("missing caller identity for recorded assistant context: "
                         "this stage was started outside a seat, so it carries "
                         "no ECH identity. Re-run the SAME command through the "
                         "ECH, which carries one for you:"
                         + reentry(mission, command))


def forward_door(kind, pending, mission):
    """The sanctioned next step for a refused gate, or nothing.

    ONLY `scope` HAS ONE. `money`, `spend`, `public` and `permission` have no
    command that discharges them — inventing a cure for those would repeat
    exactly the fault S456 fixes, in the other direction.

    S456 fix round 1, D3 — AND `scope` IS NOT ONLY A VALIDATE GATE. The first
    draft of this docstring asserted that `validate-pause` is the only writer of
    `escalationType=scope`. THAT WAS FALSE, and a fresh tester proved it:
    `run.sh:17970` sets `esctype="scope"` on `FULL_SUITE_SCOPE_REFUSAL` and
    `run.sh:18032` writes it with `write_pending "$q" "implement"`. So the stage
    is passed through to `gate-door.cure`, which answers with the Validate door
    at `validate` and with an explicit "there is no runnable cure for this one"
    anywhere else — never by reaching for the nearest command.
    """
    if kind != "scope":
        return ""
    if GATE_DOOR is None:
        # The refusal still stands; it just cannot carry its cure. Say which file
        # is missing rather than printing a cure that is not there (D7).
        return (" The cure for this gate could not be composed: "
                f"{GATE_DOOR_PATH} is unreadable ({GATE_DOOR_ERROR}). "
                "Restore it (reinstall LCARS) to get the runnable remedy; "
                "nothing was changed and no permission was granted.")
    return " " + GATE_DOOR["cure"](mission.name, kind,
                                   str(pending.get("stage") or "unknown"))


def check(action, mission, caller):
    record, order = active_order(mission)
    path = mission / "work-order.json"
    if not path.exists() or read(path) != order:
        raise ValueError("Mission has no matching live work order; no permission inherited")
    require_job_scope(record, mission)
    state = read(mission / "state.json")
    if state.get("stage") == "done":
        raise ValueError("this Mission is done; its job permission has ended")
    if caller != "main":
        seat = (record.get("delegates") or {}).get(caller)
        root = seat.get("mission") if isinstance(seat, dict) else None
        if not isinstance(root, str) or not in_mission_tree(mission, {root}):
            raise ValueError(f"seat {caller} does not own Mission {mission.name}")
    if action == "respond" or state.get("awaitingHuman"):
        pending_path = mission / "pending.json"
        if not pending_path.exists():
            if state.get("reconcileStatus") != "awaiting-reapprove":
                raise ValueError("unclassified human gate; stop and ask")
        else:
            pending = read(pending_path)
            kind = pending.get("escalationType")
            if kind in ("money", "spend", "public", "scope", "permission"):
                # THE REFUSAL IS UNCHANGED — still every one of these five
                # types, still every caller. What is ADDED is the cure, for the
                # one type that has a sanctioned forward door: a Validate
                # `scope` gate clears by delivering the synthesis. S456 exists
                # because this line used to stop here, and every surface that
                # suggested a next step suggested the one command that cannot
                # work. HOLOGRAM-COMMAND-MODE.md § "A REFUSAL THAT NAMES ITS OWN
                # CURE IS NOT A WALL" is the standing rule this now satisfies.
                raise ValueError(f"{kind} is outside this work order's authority; "
                                 "stop and ask."
                                 + forward_door(kind, pending, mission))
            if not kind and pending.get("stage") == "validate":
                raise ValueError("unclassified spec deviation; stop and ask")
            if kind == "freshness":
                raise ValueError("stale base must be fixed before the gate can be answered")
    policy = order["merge_policy"]
    print(f"ECH {caller}, work order {order['id']}: {policy} (this work order only)")
    if action == "policy" and policy == "wait":
        raise WaitPermission("merge_policy is wait; PR remains open for the captain")
    if action in ("approve", "reapprove") and policy != "merge":
        raise ValueError("merge_policy is wait; PR remains open, no approval or merge")


if __name__ == "__main__":
    try:
        if sys.argv[1] == MIGRATE_BINDINGS_COMMAND:
            parser = argparse.ArgumentParser(prog=f"lcars-ech {MIGRATE_BINDINGS_COMMAND}")
            parser.add_argument("path", type=Path)
            parser.add_argument("--field", required=True)
            parser.add_argument("--apply", action="store_true")
            parser.add_argument("--by")
            args = parser.parse_args(sys.argv[2:])
            if args.apply:
                lock = args.path.with_name(args.path.name + ".lock")
                try:
                    lock.mkdir()
                except FileExistsError as exc:
                    raise ValueError("work order is busy; retry migration when its "
                                     "writer has finished. No bindings were changed") from exc
                try:
                    migrate_bindings(args.path, args.field, True, args.by)
                finally:
                    lock.rmdir()
            else:
                migrate_bindings(args.path, args.field, False, args.by)
        elif sys.argv[1] == "repair":
            repair_order(Path(sys.argv[2]), json.loads(sys.argv[3]))
        elif sys.argv[1] == "status":
            recorded_order(Path(sys.argv[2]))
        elif sys.argv[1] == "scope":
            recorded_scope(read(Path(sys.argv[2])))
        elif sys.argv[1] == "delegate":
            require_delegate_binding(Path(sys.argv[2]), sys.argv[3], sys.argv[4])
        elif sys.argv[1] == "escalate":
            escalation_scope(Path(sys.argv[2]), sys.argv[3])
        elif sys.argv[1] == "bind":
            bind(Path(sys.argv[2]))
        elif sys.argv[1] == "pickup":
            pickup(Path(sys.argv[2]), sys.argv[3])
        elif sys.argv[1] == "anonymous":
            anonymous(Path(sys.argv[2]), *sys.argv[3:4])
        else:
            check(sys.argv[2], Path(sys.argv[3]), sys.argv[4])
    except WaitPermission as exc:
        print(str(exc))
        sys.exit(10)
    except (OSError, ValueError) as exc:
        print("ECH authority: " + str(exc), file=sys.stderr)
        sys.exit(1)
