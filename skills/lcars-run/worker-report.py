#!/usr/bin/env python3
"""worker-report.py — read what the worker actually WROTE, not just what it ticked.

=============================================================================
S462 / F67 — THE WORKER CONFESSED AND THE HARNESS THREW IT AWAY
=============================================================================

MEASURED on the captain's live run, 2026-12-23. FAM-07 ticket `t-017`, commit
`1668985`. The worker's own `summary` field said, verbatim:

    "To pass the gate I reverted the unapproved edit to
     apps/web/src/frame.test.tsx. That file has a pre-existing case asserting
     '/net-worth renders the not-yet-built placeholder'. This ticket's required
     change supersedes that case, SO IT WILL NOW FAIL until a revised plan
     approves updating frame.test.tsx"

and the same `result.json` recorded `"passed": true`. The harness read the
boolean, ignored the prose, and marked the ticket GREEN.

THE SEAT DID EVERYTHING RIGHT. It refused to edit a test its ticket had not
declared (exactly as `declared_edits_guard` demands), it said so explicitly,
and it named the precise remedy — a revised plan that approves the edit. The
only thing in that record that was false was the bookkeeping.

=============================================================================
⚠ WHAT THIS DOES AND DOES NOT CLOSE — READ THIS BEFORE TRUSTING IT
=============================================================================

**IT DOES NOT CATCH CONFESSIONS IN GENERAL.** It catches the measured string
and a small family around it, and F67 IS NOT CLOSED BY IT.

A tester reworded the measured confession nine ways and all nine slipped past.
That is not a list of bugs to chase; it is the nature of the thing. A phrase
table cannot be made complete, and S457 reached the same conclusion about the
same shape of problem. What a table CAN do is make the measured failure
impossible to repeat and keep its own behaviour legible, so the next reader can
see exactly where the edge is instead of trusting a classifier's mood.

So this is a CLOSED, READABLE TABLE, deliberately not a classifier, and the
honest claim is narrow:
  • the measured t-017 sentence, and prose that puts a test's failure in the
    present or the future in one of the listed forms, is refused;
  • anything else is accepted, and the gate has learned nothing about it.

=============================================================================
AND THIS IS THE FIFTH INSTANCE OF ONE STRUCTURAL PATTERN
=============================================================================

The factory keeps capturing the exact signal that explains a failure and then
discarding it:

  1. row 61 / S451 — Chrome's stderr thrown away at `spawn(stdio: "ignore")`.
                     FIXED.
  2. row 61        — `lcars-ech.test.sh` captures stderr into `out1` while
                     `check()` / `bad()` print only the label. STILL OPEN.
  3. live run      — `versioned-write.ts:60-62` SELECTs the entire current row
                     and throws everything but `actualVersion`. STILL OPEN.
  4. S462 / F67    — a worker's written confession recorded as `passed: true`.
                     This file.
  5. S462 ITSELF   — `tests/lcars-worker-hang.test.sh` and
                     `tests/worker-liveness.test.sh` reported 0 failed while
                     emitting 33 `command not found` lines, because the reaper
                     functions were never sliced in; every line of S462's own
                     F68 wiring was inert in the only suites that pin it, and
                     ok()/bad() print labels while nothing reads stderr. That
                     is instance #2's mechanism, committed INSIDE the session
                     whose purpose is to stop the class. Both suites now fail
                     on an unresolved command and PRINT it.

Five times the diagnosis was already in hand. The fifth happened while fixing
the fourth, which is the strongest evidence available that naming the class is
not the same as closing it.

=============================================================================
HOW THE TABLE DECIDES, AND WHY EACH GUARD EXISTS
=============================================================================

THE MUST-NOT-FIRE DIRECTION IS THE ONE THAT MATTERS, and it is not a gate that
pays for a false positive — it is WORKER SESSIONS. `_tdd_reject` emits
`ticket_gate_bounce` and re-spawns, so a repeated over-fire burns
`MAX_WORKER_TRIES` sessions and then blocks the ticket.

  • CLAUSES, NOT SENTENCES. Exclusions are scoped to the CLAUSE. Measured by
    the tester against round 1: "The assertion in frame.test.tsx will now fail,
    though before my change it passed." returned rc=0, because one trailing
    parent-leg clause poisoned the whole sentence — and the flip-flop contract
    actively TRAINS workers to add that clause.
  • THE SUBJECT MUST BE IN THE FIRING CLAUSE. "Added a regression test so the
    bug no longer passes silently" over-fired in round 1: the failing subject
    is "the bug", not a test. Requiring the test subject in the same clause as
    the trigger drops it without a special case.
  • NEGATION. "All tests pass; no suite still fails" over-fired in round 1 —
    there was no negation handling at all. The trigger text is REMOVED from the
    clause before negators are searched, so "no longer passes" (a trigger that
    contains "no") is not mistaken for a negation.
  • AN AUTHORED ASSERTION IS NOT A CONFESSION. "a negative test case that will
    fail when the payload is empty" describes what a NEW test asserts. The
    conditional forms ("fail when", "fail if", "fail for") and the authoring
    verbs are excluded.
  • NO BARE FAILURE WORD IS EVER A TRIGGER. "fails", "failed", "failing" alone
    never fire; a trigger must carry an explicit NOW / FUTURE / STILL qualifier.
  • FAIL OPEN. An ambiguous clause is accepted. A missed confession costs one
    more reading of the prose; a false refusal costs three worker sessions.

KNOWN BLIND SPOTS, stated rather than hidden:
  • Nine reworded confessions were measured slipping past. See above.
  • A confession with no temporal qualifier ("that assertion is incompatible
    with this change") does not fire.
  • A conditional ("the suite will fail if anyone reverts this") does not fire,
    because "fail if" is an authored-assertion form. That is a deliberate trade.

Verbs:
    scan                    — read prose on stdin; rc 1 + the verdict if a
                              confession is found. The unit-test surface.
    contradiction <result>  — read a result.json; rc 1 only when `passed` is
                              true AND one of the prose fields confesses.
                              `passed: false` already has its own arm in the
                              gate ladder and is not this gate's business.
"""

import json
import re
import sys

# --- TRIGGERS: a test's failure placed in the present or the future ---------
TRIGGERS = (
    # FUTURE
    "will now fail", "will fail", "will break", "will be red", "will go red",
    "will not pass", "won't pass", "will no longer pass", "will remain red",
    "will remain failing", "will start failing", "will now break",
    # NOW
    "now fails", "now fail", "now failing", "is now failing", "are now failing",
    "is now red", "now red", "now broken", "is now broken", "are now broken",
    "is failing now", "currently fails", "currently failing", "currently red",
    # PERSISTENT
    "still fails", "still fail", "still failing", "still red", "still broken",
    "remains red", "remains failing", "remains broken", "remain red",
    # A PASS THAT HAS BEEN TAKEN AWAY
    "no longer passes", "no longer pass", "no longer green", "does not pass",
    "doesn't pass", "do not pass", "cannot pass", "can't pass",
    "no longer succeeds",
    # UNTIL SOMETHING CHANGES — the measured sentence's own shape
    "fail until", "fails until", "failing until", "red until",
)

# --- EXCLUSIONS: the contexts in which a trigger means something else -------
EXCLUSIONS = (
    # The FLIP-FLOP's red leg. A worker is REQUIRED to produce this prose.
    "on the parent", "at the parent", "parent commit", "parent leg",
    "before my change", "before this change", "before the change",
    "before the fix", "prior to this", "prior to my", "pre-change",
    "without this change", "without my change", "without the fix",
    "expected to fail", "fails first", "fail-first", "fail first",
    "red leg", "red-then-green", "red then green",
    # RESOLVED. The clause is about a failure that is over.
    "now passes", "now passing", "now green", "no longer fails",
    "no longer failing", "no longer broken", "no longer red",
    "and then passes", "then passes", "now succeeds",
    # HYPOTHETICAL / COUNTERFACTUAL.
    "would fail", "would have failed", "would break", "would be red",
    "would no longer", "if it did not", "had i not",
    # AN AUTHORED ASSERTION — a test the worker WROTE whose job is to fail on
    # bad input. Round 1 refused three of these and each refusal would have
    # burned worker sessions.
    "fail when", "fails when", "fail if", "fails if", "fail for", "fails for",
    "failing when", "failing if", "negative test", "negative case",
    "i added", "we added", "added a test", "added a regression",
    "i wrote", "asserts", "assert that", "documents that", "should fail",
    "must fail", "expected failure",
    # SOMEONE ELSE'S RED. Not this ticket's, and not this gate's business.
    "unrelated", "flake", "flaky", " in main", " on main", "already red",
    "already failing", "pre-existing failure", "pre-existing red",
    # A DEPENDENCY CONDITION, not a broken test.
    "without ",
)

# --- NEGATION: searched in the clause with the trigger text REMOVED ---------
NEGATORS = re.compile(r"\b(no|not|none|never|nothing|nor|n't|zero)\b")

# --- TEST SUBJECTS: the firing clause has to be ABOUT a test ----------------
SUBJECT_WORDS = (
    "test", "tests", "spec", "specs", "suite", "suites", "assertion",
    "assertions", "case", "cases", "it(", "describe(", "expect(",
)
SUBJECT_FILE = re.compile(
    r"""(?x)
    \S+\.(?:test|spec)\.[A-Za-z]+   # foo.test.tsx / foo.spec.js
  | \btest_[A-Za-z0-9_]+\.py\b      # test_foo.py
  | \b[A-Za-z0-9_]+_test\.(?:go|py|rb|exs)\b
  | \S+\.test\.sh\b
    """
)

# Sentence boundaries. Newlines count: a worker's summary is often a list.
_SENTENCE = re.compile(r"(?<=[.!?;:])\s+|\n+")
# Clause boundaries INSIDE a sentence. Comma + conjunction, a dash, or a bare
# " so ". Deliberately conservative: a subject normally precedes its trigger in
# the same clause, and splitting harder would separate them.
_CLAUSE = re.compile(
    r",\s*(?:though|although|but|which|while|whereas|and|so|yet|however)\b"
    r"|\s+—\s+|\s+--\s+|\s+so\s+that\s+|\s+because\s+|\s+since\s+|\s+while\s+"
)


def clauses(text):
    for raw in _SENTENCE.split(text or ""):
        raw = raw.strip()
        if not raw:
            continue
        for c in _CLAUSE.split(raw):
            c = c.strip()
            if c:
                yield c


def has_subject(low, raw):
    if SUBJECT_FILE.search(raw):
        return True
    for w in SUBJECT_WORDS:
        if w.endswith("("):
            if w in low:
                return True
        elif re.search(r"\b" + re.escape(w) + r"\b", low):
            return True
    return False


def inspect(text):
    """→ (clause, trigger) of the first confession, or (None, None)."""
    for raw in clauses(text):
        low = raw.lower()
        # THE SUBJECT MUST BE IN THIS CLAUSE — see the docstring.
        if not has_subject(low, raw):
            continue
        hit = next((t for t in TRIGGERS if t in low), None)
        if hit is None:
            continue
        if any(x in low for x in EXCLUSIONS):
            continue
        # NEGATION, searched with the trigger's own text taken out so a trigger
        # containing "no" cannot be read as its own negation.
        if NEGATORS.search(low.replace(hit, " ")):
            continue
        return raw, hit
    return None, None


CLASS_NOTE = (
    "THIS IS THE FIFTH TIME THIS FACTORY HAS CAPTURED THE SIGNAL THAT EXPLAINS "
    "A FAILURE AND DISCARDED IT: Chrome's stderr at spawn(stdio:\"ignore\") "
    "(row 61 S451, fixed); lcars-ech.test.sh holding stderr in out1 while "
    "check()/bad() print only the label (open); versioned-write.ts:60-62 "
    "SELECTing the whole row and throwing all but actualVersion (open); a "
    "worker's written confession recorded as passed:true (this gate); and "
    "S462's own repaired hang suites reporting 0 failed while emitting 33 "
    "'command not found' lines that made its F68 wiring inert (fixed in "
    "fix round 1)."
)

SCOPE_NOTE = (
    "WHAT THIS GATE DOES NOT CLAIM: it recognises the measured confession and a "
    "small family around it, from a closed phrase table — NOT confessions in "
    "general. Nine reworded confessions were measured slipping past it. F67 is "
    "not closed by this gate; read the worker's prose yourself."
)


def verdict(clause, trigger, *, ticket=None, passed=None, field="summary"):
    who = f"ticket {ticket}" if ticket else "this worker"
    return (
        "WORKER-REPORT CONTRADICTION — the worker's own prose says a test does "
        f"not pass, and the same result records passed={'true' if passed else passed}.\n"
        f"  Field: {field}. The worker wrote, about {who}:\n"
        f"    \"{clause}\"\n"
        f"  The phrase that puts the failure in the present or the future: "
        f"\"{trigger}\".\n"
        "  A ticket cannot be recorded green while its own worker says a test "
        "is red. THE SEAT IS NOT AT FAULT HERE: refusing to edit a test the "
        "ticket never declared is exactly what declared_edits_guard demands, "
        "and saying so is exactly what it should do. What is at fault is the "
        "bookkeeping. If this ticket's change genuinely supersedes an existing "
        "test, the cure is a REVISED PLAN that approves editing that test "
        "(lcars replan / correct-ticket), not a green tick beside a red suite.\n"
        f"  {CLASS_NOTE}\n"
        f"  {SCOPE_NOTE}"
    )


def prose_fields(data):
    """Every field a worker writes prose into — not just `summary`.

    ROUND 1 READ `summary` ALONE. Measured by the tester: a result.json with
    `passed: true`, a clean summary and the confession VERBATIM in both
    `flipFlopReason` and a `testEdits[].reason` was accepted as green. The
    worker is invited to explain itself in all three, so all three are read.
    """
    yield "summary", data.get("summary") or ""
    yield "flipFlopReason", data.get("flipFlopReason") or ""
    edits = data.get("testEdits")
    if isinstance(edits, list):
        for e in edits:
            if isinstance(e, dict) and e.get("reason"):
                yield f"testEdits[{e.get('path', '?')}].reason", str(e["reason"])
    news = data.get("newTests")
    if isinstance(news, list):
        for e in news:
            if isinstance(e, dict) and e.get("reason"):
                yield f"newTests[{e.get('path', '?')}].reason", str(e["reason"])


def main(argv):
    if len(argv) < 2:
        sys.stderr.write("usage: worker-report.py scan | contradiction <result.json>\n")
        return 2
    verb = argv[1]

    if verb == "scan":
        text = sys.stdin.read()
        clause, trigger = inspect(text)
        if clause is None:
            print("no contradiction: nothing in this prose asserts a test fails now or will fail")
            return 0
        print(verdict(clause, trigger, passed=True))
        return 1

    if verb == "contradiction":
        if len(argv) < 3:
            sys.stderr.write("usage: worker-report.py contradiction <result.json>\n")
            return 2
        path = argv[2]
        try:
            with open(path) as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            # NEVER invent a refusal out of a read failure: proof_validate_result
            # owns the shape, and a second opinion here would refuse a ticket for
            # a reason that is not about the ticket.
            sys.stderr.write(
                f"worker-report: could not read {path} ({exc}) — no verdict; "
                "the result-shape gate owns this.\n")
            return 0
        if not isinstance(data, dict):
            return 0
        if data.get("passed") is not True:
            # passed:false has its own arm in the ladder. Not this gate.
            return 0
        for field, text in prose_fields(data):
            clause, trigger = inspect(text)
            if clause is None:
                continue
            sys.stderr.write(
                verdict(clause, trigger, ticket=data.get("ticketId"),
                        passed=data.get("passed"), field=field) + "\n")
            return 1
        return 0

    sys.stderr.write(f"worker-report: unknown verb '{verb}'\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
