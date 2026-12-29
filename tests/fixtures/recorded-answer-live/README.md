# recorded-answer-live — the gate that could not be answered

`pending.json` and `answers.json` are the REAL pair captured from the live
capstone Mission `lcars-20261228-002-424f` on 2026-12-28, after
`skills/lcars-respond/recorded-answer.py` refused BOTH recorded answers with
"no recorded answer matches this pending stage, questions and ticket".

Stage (`implement`), `ticketId` (absent on both sides), the failing-test list
and every count are identical. The ONLY differences are node --test's
wall-clock timings, which are re-measured on every run by construction:

| line | pending.json | the answer recorded against it |
|-----:|--------------|-------------------------------|
|   19 | `ℹ duration_ms 177.76625` | `ℹ duration_ms 179.604375` |
|   22 | `✖ …/minesweeper-spec.md (64.8165ms)` | `✖ …/minesweeper-spec.md (65.385125ms)` |

So an answer recorded against run N could never equal run N+1 and EVERY
re-running gate was unanswerable in principle. `tests/recorded-answer.test.sh`
asserts those two indices are still the only ones that differ, so the fixture
cannot quietly stop being the captain's case.

ONE EDIT WAS MADE TO THE CAPTURED BYTES, applied identically to both files: the
absolute checkout root was rewritten to `/srv/capstone-minesweeper`, because
tests/hygiene.test.sh refuses a tracked file carrying the captain's home path.
Nothing else was touched — not a timing, not a count, not a line's position.
