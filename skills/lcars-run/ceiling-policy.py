"""Job-scoped ceiling decisions; a parked ticket is never a green ticket."""
import fcntl
import json
import os
from pathlib import Path
import runpy
import sys
import time


authority = runpy.run_path(str(Path(__file__).parent.parent / "lcars-eeh/work-order.py"))


def order_for(mission):
    path = mission.parent.parent / "autopilot.json"
    bound = mission / "work-order.json"
    if not path.exists() and not bound.exists():
        return None
    record, order = authority["active_order"](mission)
    authority["require_job_scope"](record, mission)
    if not bound.is_file() or authority["read"](bound) != order:
        raise ValueError("Mission has no matching live work order; no ceiling permission inherited")
    return order


def save(path, value):
    temporary = path.with_name(path.name + f".tmp.{os.getpid()}")
    try:
        temporary.write_text(json.dumps(value, indent=2) + "\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def parked(mission, ticket):
    path = mission / "tickets" / ticket / "ceiling.json"
    if not path.exists():
        return False
    decision = authority["read"](path)
    order = order_for(mission)
    return (order is not None and order["ceiling_policy"] == "park"
            and decision.get("policy") == "park" and decision.get("owner") == "main"
            and decision.get("ticket") == ticket
            and decision.get("workOrderId") == order["id"])


def release(mission, ticket, reason):
    """Undo a park so the ticket can be built again.

    S411 shipped `park` with NO way out: `lcars-brief/SKILL.md` told the captain to
    "retry the ticket explicitly after repairing its cause" and no command did that.
    Within one work order a parked ticket was parked FOREVER, and since a parked
    ticket also blocks later waves and Verify, that quietly stranded the Mission.
    Found by delegate d8 on live state, with two real tickets parked and no way to
    resume them.

    The release is RECORDED, never silent: the decision is appended to the same
    append-only ledger the park was, so the board and the standup show that someone
    released it and why. It does NOT mark the ticket green — it only returns it to
    the pending wave so the gates can judge it again on its merits.
    """
    if not reason.strip():
        raise ValueError("a release must carry a reason; it is recorded beside the park")
    path = mission / "tickets" / ticket / "ceiling.json"
    if not path.exists():
        raise ValueError(f"ticket {ticket} is not parked; nothing to release")
    parked_decision = authority["read"](path)
    decision = {"ts": time.time(), "policy": "release", "ticket": ticket,
                "attempt": parked_decision.get("attempt"), "owner": "main",
                "workOrderId": parked_decision.get("workOrderId"),
                "reason": reason,
                "detail": (f"release: ticket {ticket} returned to its wave after being "
                           f"parked at attempt {parked_decision.get('attempt')}; "
                           f"NOT marked green, the gates judge it again; reason: {reason}")}
    with (mission / "ceiling-policy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger_path = mission / "decisions.json"
        ledger = authority["read"](ledger_path) if ledger_path.exists() else {"decisions": []}
        ledger["decisions"].append(decision)
        save(ledger_path, ledger)
        path.unlink()
    print("released")


def apply(mission, ticket, attempt, reason):
    order = order_for(mission)
    policy = order["ceiling_policy"] if order else "ask"
    owner = "main" if order else "captain"
    detail = (f"ceiling_policy={policy}: ticket {ticket}, attempt {attempt}; "
              f"owner={owner}" + (f", work order {order['id']}" if order else "")
              + ("; dropped from wave, not delivered" if policy == "park" else
                 "; awaiting-human behavior unchanged") + f"; reason: {reason}")
    decision = {"ts": time.time(), "policy": policy, "ticket": ticket,
                "attempt": attempt, "owner": owner,
                "workOrderId": order["id"] if order else None,
                "reason": reason, "detail": detail}
    # Ticket processes share the Mission; keep the standup ledger append atomic.
    with (mission / "ceiling-policy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = mission / "decisions.json"
        ledger = authority["read"](path) if path.exists() else {"decisions": []}
        ledger["decisions"].append(decision)
        save(path, ledger)
        if policy == "park":
            save(mission / "tickets" / ticket / "ceiling.json", decision)
    print(policy)


if __name__ == "__main__":
    try:
        action, directory, ticket = sys.argv[1:4]
        mission = Path(directory)
        if action == "parked":
            sys.exit(0 if parked(mission, ticket) else 1)
        elif action == "apply":
            apply(mission, ticket, int(sys.argv[4]), sys.argv[5])
        elif action == "release":
            release(mission, ticket, sys.argv[4])
        elif action == "validate":
            order_for(mission)
        else:
            raise ValueError(f"unknown ceiling action {action}")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"ceiling policy: {error}", file=sys.stderr)
        sys.exit(2)
