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
        clear_cap_gate(mission)
    print("released")


def drop(mission, ticket, reason):
    """Settle parked work without claiming it was delivered."""
    if not reason.strip():
        raise ValueError("a drop must carry a reason; it is recorded beside the park")
    path = mission / "tickets" / ticket / "ceiling.json"
    with (mission / "ceiling-policy.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not parked(mission, ticket):
            raise ValueError(f"ticket {ticket} is not parked under this work order; nothing to drop")
        parked_decision = authority["read"](path)
        decision = {"ts": time.time(), "policy": "drop", "ticket": ticket,
                    "status": "SETTLED-WITHOUT-DELIVERY",
                    "attempt": parked_decision.get("attempt"), "owner": "main",
                    "workOrderId": parked_decision.get("workOrderId"),
                    "reason": reason,
                    "detail": (f"drop: ticket {ticket} SETTLED-WITHOUT-DELIVERY; "
                               f"NOT marked green, no work claimed delivered; reason: {reason}")}
        ledger_path = mission / "decisions.json"
        ledger = authority["read"](ledger_path) if ledger_path.exists() else {"decisions": []}
        ledger["decisions"].append(decision)
        save(ledger_path, ledger)
        path.unlink()
        clear_cap_gate(mission)
    print(f"ticket {ticket}: SETTLED-WITHOUT-DELIVERY (NOT marked green)")


def dropped(mission, ticket):
    ledger_path = mission / "decisions.json"
    if not ledger_path.exists() or (mission / "tickets" / ticket / "ceiling.json").exists():
        return False
    ledger = authority["read"](ledger_path)
    decision = next((entry for entry in reversed(ledger["decisions"])
                     if entry.get("ticket") == ticket
                     and entry.get("policy") in ("ask", "park", "release", "drop")), {})
    if decision.get("policy") != "drop":
        return False
    order = order_for(mission)
    return (order is not None and order["ceiling_policy"] == "park"
            and decision.get("status") == "SETTLED-WITHOUT-DELIVERY"
            and decision.get("owner") == "main"
            and decision.get("workOrderId") == order["id"])


def clear_cap_gate(mission):
    """Take down the cap gate once nothing is parked behind it.

    Found by delegate d8 within an hour of `release-ticket` shipping: releasing the
    park removed `ceiling.json` but left the `cap` escalation standing in
    pending.json, so the very next drive stopped again on a question about a ticket
    that was no longer parked. The release looked like it worked and the run went
    nowhere — which is the stall this round exists to kill, reintroduced by its own
    cure.

    Deliberately conservative. It clears ONLY an escalation whose type is `cap`,
    and only when NO ticket is still parked. Another parked ticket means the gate is
    still telling the truth, and a different escalation is not this function's
    business — a release must not silently answer a question somebody else asked.
    """
    if any((mission / "tickets").glob("*/ceiling.json")):
        return
    pending = mission / "pending.json"
    if pending.is_file() and authority["read"](pending).get("escalationType") == "cap":
        pending.unlink()
    state_path = mission / "state.json"
    if state_path.is_file():
        state = authority["read"](state_path)
        if state.get("awaitingHuman"):
            state["awaitingHuman"] = False
            state.pop("humanWaitStartedAt", None)
            save(state_path, state)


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
        elif action == "drop":
            drop(mission, ticket, sys.argv[4])
        elif action == "dropped":
            sys.exit(0 if dropped(mission, ticket) else 1)
        elif action == "validate":
            order_for(mission)
        else:
            raise ValueError(f"unknown ceiling action {action}")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"ceiling policy: {error}", file=sys.stderr)
        sys.exit(2)
