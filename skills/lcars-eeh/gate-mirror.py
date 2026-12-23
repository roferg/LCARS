"""One answer clears BOTH records of one gate (S456, row 62, F64).

THE FAULT, MEASURED. A human gate is recorded twice: in the Mission as
`pending.json` plus `state.json`'s `awaitingHuman`/`pendingQuestion`, and in the
run as an `autopilot.json` question the ECH raised for the same thing. Clearing
one did not clear the other. On the night of 2026-12-22 the captain was woken
twice, answered q3, q5 and q6 from his phone, and every answer recorded
correctly AT THE RUN LEVEL while the Mission mirrors stayed set — so the board
was still frozen when he looked again. His words for the whole row: he could not
tell whether anything had moved.

THE DIRECTION THIS CLOSES IT IN, AND WHY. The forward door is the Mission-level
act (`run.sh validate-advance`), so that act is what retires the run-level
question. The other direction — letting `lcars-ech answered` clear a Mission's
gate — is deliberately NOT built here: for an `escalationType=scope` gate that
would be a second route around the escalation refusal, which S456 is forbidden
to widen, and it would let an agent typing the verb be indistinguishable from
the captain having decided.

IT RETIRES, IT NEVER DELETES, and it is a WITHDRAWAL, not an answer: `answeredAt`
plus `withdrawnAt`, exactly as `ech.sh`'s own `ap_withdraw` writes them, so
`pf_settled` and every other reader can still tell a retirement from a decision
the captain actually made. A question that is answered already is untouched, and
a question belonging to another Mission is untouched.

IT RETIRES ONLY THE GATE'S OWN QUESTION, NEVER EVERY QUESTION OF THE MISSION
(S456 fix round 1, D2 — the most serious finding of the round). The first draft
keyed on the mission/chunk alias ALONE. A fresh tester planted a second open
question for the same chunk — `{"id":"q9","what":"Spend $400 on the paid tier?"}`
— and `validate-advance` withdrew that too, stamped it with "the Validate gate was
cleared by validate-advance" (false for it), and then reset `pending` to `{}` so
the ECH read "no open questions". The writers of mission-keyed questions include
the money and permission family at `ech.sh:5505, 5590, 6429, 6462, 6532`, which
this session is FORBIDDEN to touch — and silently answering one of those in the
captain's name is far worse than the fault being fixed. So the alias is now only
half the key: a question must ALSO match the text of the gate that is being
cleared, the way `ap_withdraw` keys on its own `what`.

Usage:  gate-mirror.py retire <lcars-dir> <mission-id> <reason> <gate-text>...
`gate-text` is one argument per question the cleared gate actually carried
(pending.json's questions, plus state.json's pendingQuestion). WITH NO GATE TEXT
IT RETIRES NOTHING — an unidentifiable gate must not authorise a sweep.

Prints the ids it retired, one line, or nothing. Exit 0 either way — a run with
no autopilot.json (the plain `lcars run` case, with no ECH at all) is the normal
case, not a failure.
"""
import json
import os
from pathlib import Path
import sys
import time


LOCK_RETRIES = 100
LOCK_SLEEP = 0.05


def chunk_aliases(record, mission):
    """Every key a question may have used for this Mission.

    `write_pending` stores whatever its caller passed as `mission`, and the
    callers are inconsistent on purpose: `land` passes the Mission id, while the
    ECH's own sweeps pass the CHUNK key (`C01`, `M0`). The live incident's q3,
    q5 and q6 were chunk-keyed. Both shapes have to match, or this closes
    exactly the questions that were never the problem.
    """
    aliases = {mission}
    for key, row in (record.get("missions") or {}).items():
        if isinstance(row, dict) and row.get("id") == mission:
            aliases.add(key)
    return aliases


# A gate question shorter than this cannot identify a gate, so it is not allowed
# to select one. An empty or near-empty `pendingQuestion` would otherwise be a
# substring of every `what` in the ledger — the alias-only sweep by another name.
MIN_GATE_TEXT = 12


def gate_match(question, texts):
    """Does this ledger question correspond to the gate being cleared?

    The ECH does not store the gate's text verbatim: `stalled-alarms.py` writes
    `what = f"Mission {mid} awaiting the captain at {stage}: {question}"`, where
    `question` is the Mission's `pendingQuestion`. So the gate's text is a
    SUBSTRING of the ledger question's `what`, and the containment is checked in
    that direction only. One-way containment is what keeps it narrow: a money
    question about a paid tier does not contain a Validate scope question's text.
    """
    what = question.get("what")
    if not isinstance(what, str):
        return False
    return any(text in what for text in texts)


def retire(root, mission, reason, texts=()):
    path = Path(root) / "autopilot.json"
    if not path.exists():
        return []
    # NO TEXT, NO SWEEP. Without the cleared gate's own wording there is nothing
    # to tell this gate's question from a money or permission stop on the same
    # Mission, and the alias alone is exactly the key that withdrew the tester's
    # planted $400 question. Retiring nothing is the correct, safe outcome: the
    # caller reports it, the run-level record stays open, and a human sees it.
    texts = [text for text in texts
             if isinstance(text, str) and len(text.strip()) >= MIN_GATE_TEXT]
    if not texts:
        return []
    lock = Path(root) / "autopilot.json.lock"
    # The SAME mkdir lock `ech.sh` takes (ap_lock), by the same path, so a live
    # ECH writing its record and this retirement cannot interleave. The stale
    # break-in after LOCK_RETRIES mirrors ap_lock's too — a held lock whose
    # owner died must not park a Mission for ever.
    for attempt in range(LOCK_RETRIES + 1):
        try:
            lock.mkdir()
            break
        except FileExistsError:
            if attempt == LOCK_RETRIES:
                try:
                    lock.rmdir()
                except OSError:
                    pass
                lock.mkdir(exist_ok=True)
                break
            time.sleep(LOCK_SLEEP)
    try:
        try:
            record = json.loads(path.read_text())
        except (OSError, ValueError):
            # An unreadable record is the ECH's problem to report, never a
            # reason to fail the advance that has already happened on disk.
            return []
        if not isinstance(record, dict):
            return []
        questions = record.get("questions")
        if not isinstance(questions, dict):
            return []
        aliases = chunk_aliases(record, mission)
        now = int(time.time())
        retired = []
        for key in sorted(questions):
            question = questions[key]
            # BOTH HALVES OF THE KEY. The alias says "this Mission"; the text
            # says "this gate". Either one alone is wrong: the alias alone sweeps
            # the Mission's money and permission stops (D2), and the text alone
            # would reach an identically-worded question on a different Mission.
            if (not isinstance(question, dict) or question.get("answeredAt")
                    or question.get("mission") not in aliases
                    or not gate_match(question, texts)):
                continue
            question["answeredAt"] = now
            question["withdrawnAt"] = now
            question["answer"] = reason
            retired.append(question.get("id") or key)
        if not retired:
            return []
        record["questions"] = questions
        still_open = [q for q in questions.values()
                      if isinstance(q, dict) and not q.get("answeredAt")]
        still_open.sort(key=lambda q: (q.get("raisedAt") or 0, q.get("id") or ""))
        record["pending"] = dict(still_open[0]) if still_open else {}
        tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
        tmp.write_text(json.dumps(record, indent=2) + "\n")
        os.replace(tmp, path)
        return retired
    finally:
        try:
            lock.rmdir()
        except OSError:
            pass


if __name__ == "__main__":
    if sys.argv[1:2] != ["retire"] or len(sys.argv) < 5:
        raise SystemExit("gate-mirror.py retire <lcars-dir> <mission-id> <reason> "
                         "<gate-text>...")
    ids = retire(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:])
    if ids:
        print(" ".join(ids))
