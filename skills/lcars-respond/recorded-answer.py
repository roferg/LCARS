"""Match a saved answer to this gate, never to an unrelated earlier decision."""
import hashlib
import json
from pathlib import Path
import sys


def match(mission):
    pending = json.loads((mission / "pending.json").read_text())
    saved = json.loads((mission / "answers.json").read_text())
    state = json.loads((mission / "state.json").read_text())
    records = saved.get("answers", [saved])
    if not isinstance(records, list):
        raise ValueError("answers.json answers must be a list")
    for answer in reversed(records):
        if not isinstance(answer, dict):
            continue
        if (not pending.get("questions")
                or answer.get("stage") != pending.get("stage")
                or answer.get("questions") != pending["questions"]
                or answer.get("ticketId") != pending.get("ticketId")
                or not answer.get("answeredAt")
                or not isinstance(answer.get("answer"), str)
                or not answer["answer"].strip()):
            continue
        fingerprint = hashlib.sha256(json.dumps(
            [pending, answer], sort_keys=True).encode()).hexdigest()
        if state.get("consumedAnswer") == fingerprint:
            raise ValueError("this answer was already consumed; the stage must apply "
                             "the recorded decision before retrying")
        return answer | {"fingerprint": fingerprint}
    raise ValueError("no recorded answer matches this pending stage, questions and ticket")


if __name__ == "__main__":
    try:
        print(json.dumps(match(Path(sys.argv[1]))))
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        print(str(exc).replace("\n", " "), file=sys.stderr)
        sys.exit(1)
