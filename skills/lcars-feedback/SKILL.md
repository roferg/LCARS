---
name: lcars-feedback
description: >-
  Send an LCARS Mission back to Research with the captain's feedback — the
  Verify feedback loop. Appends the note to the Mission's feedback.md (a
  durable, accumulating history), appends the correction to the PRD, resets the
  stage to `research`, and moves the GitHub label to `lcars:research`, keeping prior planning artifacts
  (PRD, research, validated/approved plans) but clearing implement results so the next `lcars run`
  re-enters Research headlessly with the full history. Use when the captain runs `lcars
  feedback <mission-id> "<feedback>"`, or asks to send a Mission back /
  reject it with changes / re-align it after reviewing it in Verify.
---

# lcars feedback

`lcars feedback <mission-id> "<feedback>"` is the captain's "send it back" at
**Verify** (vision.md → Verify can approve or send feedback that re-enters the
loop). It is purely mechanical — no LLM — so you just run the one script and
report.

## What it does

Map the captain's free-form note to the `--feedback` flag:

```bash
bash ~/.claude/skills/lcars-feedback/feedback.sh \
  --mission <id> --feedback "<the captain's feedback, verbatim>"
```

`feedback.sh`:

1. **Appends the note to `feedback.md`** — a growing, stamped history, never
   overwritten, so a Mission bounced back more than once keeps every note in
   order.
2. **Appends the correction to `prd.md` and resets the stage to `research`** in `state.json`.
3. **Moves the GitHub label to `lcars:research`** — removes whatever stage label
   the card carried (and any `lcars:awaiting-human` overlay) and adds
   `lcars:research`, so the card returns to the Research column.
4. **Mirrors the history to the issue as ONE living comment** — a
   `## Verify feedback` comment, created on the FIRST send-back and edited in
   place on every one after, carrying `feedback.md` verbatim. So the issue shows
   *why* the card went back, however many rounds it takes, without a thread of
   near-duplicate comments. It does **not** touch the issue BODY: the body is
   rebuilt only at the two transfer points (the re-grill completion and Verify
   entry), so the spec on GitHub moves when the spec moves, not when a note is
   filed.

The PRD, research findings, `plan.json`, and validated/approved plans stay on
disk. The stale `waves.json`, `tickets/`, and `manifests/` are removed so Schedule
and Implement rebuild instead of reusing the rejected run's passing results.
Top-level send-back records the mission branch's SHA as `state.json.rejectedTip`;
Implement cannot advance to Verify, and a new PR cannot open, until that tip
changes. Refusals name the rejected SHA, its commit age, and the remedy:
implement the feedback and commit new work on the mission branch. An absent
`rejectedTip` means no measurement and adds no gate to a first-time mission.
Logged-bug send-back re-enters grounding Research and does not record this key.

## Re-entering Research with the full history

The next `lcars run <id>` advances Research without another interview. The
captain or authorised ECH has already supplied the correction, and Research
reads it in `prd.md`; `feedback.md` retains every stamped note. Sending work
back is not a new permission question or an interactive Align session.

## Guards & failure modes

- **Empty feedback is refused** — a send-back must say what to fix; nothing
  changes if `--feedback` is blank.
- **Unknown mission id** → the script dies without touching anything.
- **`gh` missing / edit fails / local-only mission** → the local stage reset
  still happens; you get a warning to relabel the issue by hand.

## Report

Tell the captain the note is recorded and the Mission is back at **Research**
with its full history intact, ready to advance headlessly.

## Implementation

The logic lives in `feedback.sh` next to this file; its behaviour is covered by
`tests/lcars-feedback.test.sh` and `tests/stale-implement-gate.test.sh` in the
LCARS repo (run each scoped with `python3 tests/lib/cage.py 900 bash
tests/<suite>.test.sh < /dev/null`).
`LCARS_GH_BIN` and `LCARS_NOW` are taken via env so tests can stub them. Edit
the repo copy, not `~/.claude` — `./install.sh` symlinks it in.
