"""Match a saved answer to this gate, never to an unrelated earlier decision."""
import hashlib
import json
from pathlib import Path
import re
import sys


# === WHY THE QUESTIONS ARE COMPARED THROUGH A NORMALISER ====================
# MEASURED on the live capstone Mission lcars-20261228-002-424f (2026-12-28):
# two answers were recorded against the same full-suite gate and BOTH were
# rejected with "no recorded answer matches this pending stage, questions and
# ticket". Stage, ticketId, the failing-test list and every count were
# identical. The ONLY differences were node --test's reporter timings:
#
#     -  "ℹ duration_ms 180.673375"      +  "ℹ duration_ms 177.76625"
#     -  "✖ .../minesweeper-spec.md (67.427416ms)"
#                                        +  "✖ .../minesweeper-spec.md (64.8165ms)"
#
# A re-running gate re-measures those numbers every single time, so an answer
# recorded against run N can NEVER equal run N+1 and EVERY re-running gate is
# unanswerable in principle. The captain hit it; so did the ECH.
#
# A TIMING IS AN OBSERVATION, NOT A QUESTION. The gate asks "this suite has
# these failures — what do you want to do"; how many milliseconds it took is
# reporter noise. So the two timing TOKENS below have their NUMBER replaced
# with a fixed placeholder for the COMPARISON ONLY.
#
# WHAT THIS DELIBERATELY DOES NOT DO, because the docstring above is the fence:
#   * It is POSITIONAL. The arrays must still be the SAME LENGTH and line i
#     must match line i. Nothing is sorted, set-compared or subset-matched.
#   * Only the NUMBER inside a timing token is replaced. Every other byte of
#     the line — test names, file paths, pass/fail/skip counts, the
#     failing-test list, the ordering — is compared exactly.
#   * NOTHING ON DISK IS NORMALISED. Records are recorded verbatim; the
#     placeholder exists only inside this comparison.
#   * The fingerprint below is still computed over the RAW pending and answer,
#     so the consumed-answer check is byte-for-byte what it always was.
#
# THE ONE WAY THIS COULD DO HARM, and the guard for it. If a gate's question
# stated a duration BUDGET — the captain's spec section 4 sets a "fast suite:
# under 30 seconds" budget — erasing the number would let an answer about a 45s
# run clear a 90s run. MEASURED over this repo: of the 17 lines anywhere in
# skills/ and tests/ that these two patterns touch, ZERO carry budget or
# threshold wording; they are all reporter output. The nearest thing to a
# budget verdict in any gate text ("it exceeded its ${budget}s budget and was
# killed", run.sh) is written as `<n>s budget`, a form neither pattern can
# reach. The guard is therefore belt-and-braces rather than load-bearing
# today — but it costs one regex and it makes the hazard impossible by
# construction instead of by today's grep, so a line that talks about a
# budget, a threshold, or being over/slower than one is compared EXACTLY.
# Excluding a line can only ever make matching STRICTER, never looser.
TIMING_PLACEHOLDER = "<timing>"
_DURATION_MS = re.compile(r"(duration_ms[ \t]+)\d+(?:\.\d+)?")
_TRAILING_MS = re.compile(r"\(\d+(?:\.\d+)?ms\)(?=[ \t]*$)")
_BUDGET_WORD = re.compile(
    r"budget|exceeds|exceeded|threshold|slower than|too slow|time limit|\bsla\b",
    re.IGNORECASE)


def comparable_question(question):
    """One question line as it is COMPARED: timing numbers only, placeheld."""
    if not isinstance(question, str) or _BUDGET_WORD.search(question):
        return question
    line = _DURATION_MS.sub(lambda m: m.group(1) + TIMING_PLACEHOLDER, question)
    return _TRAILING_MS.sub("(" + TIMING_PLACEHOLDER + "ms)", line)


def comparable_questions(questions):
    """The questions array as it is COMPARED — same length, line i for line i."""
    if not isinstance(questions, list):
        return questions
    return [comparable_question(question) for question in questions]


def match(mission):
    pending = json.loads((mission / "pending.json").read_text())
    saved = json.loads((mission / "answers.json").read_text())
    state = json.loads((mission / "state.json").read_text())
    records = saved.get("answers", [saved])
    if not isinstance(records, list):
        raise ValueError("answers.json answers must be a list")
    asked = comparable_questions(pending.get("questions"))
    for answer in reversed(records):
        if not isinstance(answer, dict):
            continue
        if (not pending.get("questions")
                or answer.get("stage") != pending.get("stage")
                or comparable_questions(answer.get("questions")) != asked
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
