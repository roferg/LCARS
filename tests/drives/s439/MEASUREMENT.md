# S439 CAPSTONE — row 60's fixes measured where the faults were found

**Date:** 2026-12-20 · **Builds compared:** row 59 tip `9a9b298` vs row 60 tip `1796ff7`
**Captain:** away, approved the shape in advance. **Target:** disposable repos and a COPY of his
real board. His `runway` repo and his machine were never written to.

## Layer 1 — differential replay, one script against both builds

Each probe targets exactly one session's fix. **CWD attachment held constant** (both worktrees
attached to a branch), per the rig lesson S434 paid for.

| probe | from | OLD `9a9b298` | NEW `1796ff7` |
|---|---|---|---|
| A — a reasoned "yes" at the assessment gate | S434 | **FAIL** — wedges the run, exit 10 | **PASS** — "Assessment accepted" |
| B — the stop names a remedy that works | S434 | **FAIL** — names `answered`, which a closed question refuses | **PASS** — names `record questions.<id>.answer` |
| C — a real clock write is refused | S435 | **FAIL** — no guard exists at all | **PASS** — refused, rc=12, nothing written |
| D — a Mission can bind an existing issue | S436 | **FAIL** — no `--issue`; duplication forced | **PASS** — `--issue` binds |
| E — a report identifies its run | S437 | **FAIL** — identity is "Repository run" on every report | **PASS** — identity is `run:1797836203` |
| F — publishing is not gated on a Claude orchestrator | S438 | **FAIL** — gated on the engine | **PASS** — gated on a publisher |

**OLD fails all six. NEW passes all six.** That is the control that matters: without it, a green
replay would only show the replay was easier than the night that found the faults.

### What each probe actually exercises, stated honestly
- **A, C, E are BEHAVIOURAL** — a real run opened, a real installer invoked, a real report minted
  and its `standup.json` read.
- **B, D, F are SOURCE probes** and are labelled `src` in the output. They establish presence of
  the fix, not its behaviour. B, D and F are each covered behaviourally by their own session's
  verification, recorded in the chain log.
- **C's OLD side is source-established**: OLD has **0** permit checks and **0** refusal messages,
  so no code path exists by which it could refuse. Executing OLD's installer unguarded was
  **refused by the Claude Code classifier as a destructive action, correctly** — the whole point
  of S435 is that nothing should run a clock installer with its safety stripped. Not routed around.

## Layer 2 — the same probes over a COPY of his real board

Copied read-only from `runway`: **89 Missions, 57 archived, and the real 911-record engine ledger**.

| build | `status` output | raw `Engine spawn:` rows |
|---|---:|---:|
| OLD `9a9b298` | **937 lines** | 911 |
| NEW `1796ff7` | **34 lines** | 8 distinct |

S437 proven at real scale on real data: 911 records collapse to 8 distinct rows, total output
937 → 34, **no observation dropped**. His `runway` was never written to (0 dirty files, HEAD
unchanged at `7544649`).

## Layer 3 — mutation controls, and what was NOT done
The differential IS a mutation control at **build granularity**: OLD is row 60 with all five fixes
absent, and it fails all six probes. **Per-fix mutations — reverting one fix at a time — were not
run**, so the claim "each individual fix is load-bearing" rests on each probe targeting exactly one
session rather than on an isolated reversion. S435's own session did run a true per-fix mutation
(removing its snapshot guard turns its planted-stray control red) and that is recorded there.

## THE INSTRUMENT WAS WRONG FIVE TIMES, AND THAT IS THE MAIN FINDING
This capstone's own probes were defective in five distinct ways before producing a trustworthy
number. Every one was the same family of error — **measuring something adjacent to the thing
intended** — and every one was caught only by asking why a result looked the way it did:

1. **Probe A tested a constant.** I embedded the new matcher inline, so it passed on OLD, which is
   impossible if it were reading the build.
2. **Probe C scored a crash as a refusal.** `rc=1` was `not enough values to unpack` from my own
   malformed invocation; the probe treated "non-zero and no file" as a guard working.
3. **Probe E grepped for strings that never existed** (`runId`, `reportIndex`), so it reported FAIL
   on a build I had already verified by hand.
4. **Probe A, second error: it answered the wrong question.** It took the first question id, which
   in a repo with no git remote is *"Somewhere to push"*, not the board assessment. The product
   correctly refused "yes - proceed…" as neither a remote URL nor a local-only decision. The probe
   read that as the wedge.
5. **Layer 2 measured an empty ledger.** The first copy omitted `engine-spawns.jsonl`, so both
   builds printed 27 lines and the fix was invisible. "937 → 34" only became true once the real
   911-record ledger was copied.

A green from a broken instrument is indistinguishable from a green from working code. The only
defence that worked, repeatedly, was refusing to accept a result without knowing the mechanism
behind it.

## What this capstone did NOT prove
- That a live model obeys what it is handed — no model was driven.
- Anything needing more than one window: a slow leak, a month boundary, a second repo.
- That the captain's actual board survives these builds — it ran on a COPY, deliberately.
- A real publisher binary end to end: S438's seam is proven, but publishing from a *process* still
  needs an API or daemon behind `LCARS_ARTIFACT_BIN`.

## State
`main` untouched at `90ec065`. Row 60 is six commits on `fix/ech-walks-in`, unpushed, no PR.
`runway` clean at `7544649`. `~/Library/LaunchAgents` absent. Crontab unchanged at 3 entries.
