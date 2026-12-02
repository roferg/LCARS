"""Describe declared change history without interpreting answer prose."""
import json
from pathlib import Path
import sys


def describe(mission, ticket_id, attempt):
    path = mission / "answers.json"
    records = json.loads(path.read_text()).get("answers", []) if path.exists() else []
    records = [entry for entry in records
               if entry.get("stage") == "implement" and entry.get("ticketId") == ticket_id]
    unchanged = sum(entry.get("changeReported") is False for entry in records)
    streak = 0
    for entry in reversed(records):
        if entry.get("changeReported") is not False:
            break
        streak += 1
    text = (f"Attempt {attempt} on this ticket (lifetime); {unchanged} prior answers "
            f"reported no change; the last {streak} answers reported no change.")
    if records:
        text += " Last change statement: " + records[-1]["whatChanged"]
    return text


if __name__ == "__main__":
    print(describe(Path(sys.argv[1]), sys.argv[2], sys.argv[3]))
