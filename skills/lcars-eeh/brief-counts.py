"""Mint inventory counts from Mission records, never a handed-in goal."""
from collections import Counter
import json
from pathlib import Path
import re
import sys


def prose(text, recorded=False):
    quantity = (r"(?<![\w/.-])\d+(?:[,.]\d+)*(?![\w/-]|\.[A-Za-z])|"
                r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|"
                r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|"
                r"eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
                r"eighty|ninety|hundred|thousand|million|billion|dozen)\b")
    if recorded:
        # Recorded measurements are not Mission inventory; inventory() alone
        # establishes those counts. F9's first fix decided whether to mask by
        # whether the LINE MENTIONS an inventory noun — a category error: "one
        # mission, one stylesheet, one delegate" tripped it on the word
        # "mission" and destroyed every number on the line, including two that
        # were never inventory counts at all (F47, measured live on d32's
        # brief: "undetermined mission, undetermined stylesheet, undetermined
        # delegate"). Narrowing the noun list preserved that error; it only
        # shrank the blast radius, which is why F9 came back.
        #
        # THE FIX IS ADJACENCY. Mask a quantity only when it is syntactically
        # BOUND to the inventory noun it counts — immediately before it, with
        # at most one other word between them ("3 missions", "twelve tickets",
        # "five child Missions") — never merely because the noun occurs
        # somewhere else on the same line. The lookahead's gap is [ \t]+, not
        # \s+, so it cannot cross a newline either.
        inventory_terms = r"(?:missions?|children|child|tickets?|backlog|rollback entries)"
        bound_quantity = (
            r"(?:" + quantity + r")"
            r"(?=(?:[ \t]+[A-Za-z]+)?[ \t]+" + inventory_terms + r"\b)")
        return re.sub(bound_quantity, "undetermined", text, flags=re.IGNORECASE)
    return re.sub(quantity, "undetermined", text, flags=re.IGNORECASE)


def load_object(path):
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must contain an object")
    return value


def inventory(missions, mission_id):
    print("### Counts measured from disk")
    print("Source: missions/*/state.json and this Mission's approved-plan.json. "
          "Only these records establish inventory counts; quantities quoted "
          "from the captain's PRD are requirements or source facts, not inventory evidence.")
    try:
        if not missions.is_dir():
            raise ValueError("Mission directory is missing")
        records = [load_object(d / "state.json")
                   for d in sorted(missions.iterdir()) if d.is_dir()]
        print(f"Mission count (repository): {len(records)}")
        if not (missions / mission_id / "state.json").is_file():
            print(f"Child count: undetermined — no Mission record for {mission_id}")
        else:
            children = [r for r in records if r.get("parentMission") == mission_id]
            active = [r for r in children if r["stage"] != "done"]
            stages = Counter(r["stage"] for r in active)
            print(f"Linked children (including done): {len(children)}")
            suffix = "; ".join(f"{stage}: {count}" for stage, count in sorted(stages.items()))
            print(f"Active logged children: {len(active)}" + (f" ({suffix})" if suffix else ""))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Mission/child counts: undetermined — cannot read Mission records: {exc}")
    try:
        path = missions / mission_id / "approved-plan.json"
        plan = json.loads(path.read_text())
        tickets = plan if isinstance(plan, list) else plan["tickets"]
        if not isinstance(tickets, list) or any(
                not isinstance(ticket, dict) or not isinstance(ticket.get("id"), str)
                or not ticket["id"] for ticket in tickets):
            raise ValueError("approved tickets must be a list of ticket records with ids")
        print(f"Ticket count (approved Mission plan): {len(tickets)}")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Ticket count: undetermined — cannot read approved Mission plan: {exc}")


if __name__ == "__main__":
    if sys.argv[1] in ("--prose", "--recorded-prose"):
        sys.stdout.write(prose(sys.stdin.read(), recorded=sys.argv[1] == "--recorded-prose"))
    else:
        inventory(Path(sys.argv[1]), sys.argv[2])
