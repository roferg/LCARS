"""Render the on-disk inputs behind a parked ticket's proof verdict."""
import json
from pathlib import Path
import sys


def render(mission, ticket_id):
    plan_path = mission / "approved-plan.json"
    if plan_path.exists():
        plan = json.loads(plan_path.read_text())
        tickets = plan if isinstance(plan, list) else plan["tickets"]
        ticket = next((t for t in tickets if t["id"] == ticket_id), None)
    else:
        ticket = None
    print("Approved ticket entry (approved-plan.json):")
    print(json.dumps(ticket, indent=2, ensure_ascii=False) if ticket is not None
          else "undetermined: no approved entry found")
    print("Declared tests (approved-plan.json testFiles):")
    print(json.dumps(ticket["testFiles"], indent=2, ensure_ascii=False)
          if ticket is not None and "testFiles" in ticket
          else "undetermined: no approved testFiles declaration")
    result_path = mission / "tickets" / ticket_id / "rejected-result.json"
    print("Worker declarations (rejected result.json; NOT accepted work):")
    if result_path.exists():
        raw_result = result_path.read_text()
        try:
            result = json.loads(raw_result)
            if not isinstance(result, dict):
                raise ValueError("worker result must be an object")
        except ValueError as exc:
            print(f"undetermined: rejected result.json is unreadable: {exc}")
            print(raw_result)
        else:
            print(json.dumps({key: result.get(key) for key in ("newTests", "testEdits")},
                             indent=2, ensure_ascii=False))
    else:
        print("undetermined: no rejected result.json captured")
    print("The worker cannot widen its own approved test declaration. "
          "Plan-owner channel: consult the plan owner and use the Re-file without "
          "this ticket --park action above for revised scope at Align. "
          "This creates a new Mission; it does not change this ticket. "
          "No per-ticket re-plan command exists; do not direct a worker to widen the plan.")
    print("Attempt/session history (events.jsonl):")
    events_path = mission / "events.jsonl"
    if not events_path.exists():
        print("undetermined: no events.jsonl")
    else:
        for line in events_path.read_text().splitlines():
            event = json.loads(line)
            data = event.get("data", event)
            if (data.get("ticket") == ticket_id and event.get("type") in
                    ("ticket_attempt", "ticket_gate_bounce", "ticket_flagged")):
                print(json.dumps(event, ensure_ascii=False))


if __name__ == "__main__":
    try:
        render(Path(sys.argv[1]), sys.argv[2])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        sys.exit(f"ticket decision inputs could not be read: {exc}")
