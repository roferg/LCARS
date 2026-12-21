# S433 CAPSTONE — a real unattended run on a real repo

**Date:** 2026-12-20 · **Target:** `/Users/roganferguson/Projects/runway` (the captain's live repo)
**Build under test:** `fix/ech-walks-in` @ `43237ca` — sessions 424–432, **unmerged, running together for the first time**
**Captain:** away (Christmas holiday). Start half pre-authorised in writing (charter A9). Needed again only to JUDGE.
**Outcome: IT FINISHED SOMETHING.** GitHub issue #175 is fixed on `main` (merge `7544649`, PR #523).

## The ten measurements

| # | Measurement | Verdict |
|---|---|---|
| 1 | Opens cold, no privileged command | **PASS** — per-user LaunchAgent; no Full Disk Access, no password, no sudo |
| 2 | Says what it found, asks once | **PASS** — ONE consolidated question, 8-line plan, board split mine/foreign/settled |
| 3 | The report is its own and publishes itself | **PASS** — own page, queue 0 undrained, refreshes to the finished state |
| 4 | It talks on the clock | **PASS** — beats composed as sentences, cadence 30m, "NEXT BEAT: in 15 min" |
| 5 | Dead air raises an alarm | **PASS** — `OVERDUE STANDUP` alarm fired unprompted; no human asked |
| 6 | Tidying does not brick it | **PARTIAL — deliberately not fully tested** (see below) |
| 7 | No green that cannot be checked out | **PASS** — `t-001` commit `fafa6fd5` reachable AND differs from base |
| 8 | A correct fix is not punished; a park is not a dead end | **PASS** — 0 parks, 0 wasted attempts; the one blocker was reported and cleared |
| 9 | Briefs and questions are honest | **PASS** — S432 validated in the wild (see below) |
| 10 | **It finishes something** | **PASS** — merged to `main`, verified by the orchestrator post-merge |

### Measurement 9, in detail — S432 proven on real work
The minted delegate brief (607 lines) carried the ECH's recorded tier reasoning **verbatim with its
digits** and the PRD acceptance criteria intact (`exits 0`, `exits 2`). Before S432's
`--recorded-prose` fix every one of those numbers would have read "undetermined". The single
`undetermined` in the brief is the **control working**: an inventory count it genuinely could not
establish, refusing to invent one, and naming why.

### Measurement 6 — why it is partial, and that is a choice not a gap
The brief says to retire Missions to leave a clean board. The board carried **7 non-terminal
Missions, 3 of them `awaitingHuman=True`**, waiting on the captain since 2026-12-09 and 2026-12-19.
Retiring a Mission that is waiting on his answer decides on his behalf something A9 reserves to him.
**The product enforced the same rule independently** — it classed all 7 as SOMEONE ELSE'S with
"no authority to alter them". Measured on this run's own Mission instead. Recorded as a limitation.

## Findings

| id | class | what |
|---|---|---|
| **C1** | **NEW — caused by this round (S427, `90cdfe2`)** | A non-`yes` answer to the preflight question **wedges the run permanently**, and the printed remedy cannot be run |
| **C2** | INHERITED (`6de41a2`, in `main`) | `lcars-ech status`, documented "one screen", printed **926 lines** — 905 `Engine spawn:` rows, 8 distinct |
| **C3** | STRUCTURAL | A work order targeting an already-filed issue **must duplicate it**; no way to bind a Mission to an existing issue |
| **C4** | **NEW — gap in S424's guard** | A **real LaunchAgent leaked** onto the captain's machine during S432's suites |
| **C5** | NEW | **A refusal that exits 0** — `run.sh` exec path refused and returned success; `lcars-ech drive` returned 1 for the identical refusal |
| **C6** | NEW | `delegate` **seated d30 on a unit it could not start** — milestone unbound, and the binding verb is refused to delegates by name |
| **C7** | NEW | The captain-facing report prints `No Mission recorded for this unit` **twice, identically**, for a Mission that is recorded and done |

### C1 — the one that would have ended an unattended night
`ech.sh:3838-3845` lowercases the recorded answer and matches `y|yes` **exactly**. A prose answer
falls through to "not a yes, so this run stays stopped; not asking again" (exit 10). The printed
remedy is `lcars-ech answered <id>` — but the question now has `answeredAt`, so `answered` refuses
it as closed. **Stop says re-answer; answer says the question is closed.** The only escape is
`lcars-ech record questions.q1.answer yes`, which the stop message never mentions.

### C4 — the leak, and why S424 did not catch it
Two plists were loaded in `gui/501`. One was this run's (expected — S433 is the announced
exception). The other, created **15:26 during S432's suite runs**, hashed a temp fixture path.
Cause: `ech init` installs the heartbeat as a side effect, and **four suites call `init` without
setting `LCARS_LAUNCHAGENTS_DIR`** — `lcars-eeh`, `lcars-init`, `lcars-ech`, `ech-work-order`.
S424 sandboxed the clock *suites*; it never covered the suites that reach a clock install *through*
`init`, and `clock_safety.py` is imported by only three suites, none of those four.
**Both were booted out and removed; `~/Library/LaunchAgents` is confirmed absent again.**

## What the delegation model got right
d30 was handed an unstartable unit and **did not fake it**: it pinned the pre-change baseline as
bytes first, refused to pick up the unit, handed back `BLOCKED` with the exact remedy, and filed two
ledger entries. The ECH acted on it, bound the milestone, and re-seated d31, which finished the work.
Both delegates cured their own environment problems (`npx` denied → `node_modules/.bin/tsx`;
`/tmp` denied → scratch under `.git/lcars/`) instead of stalling.

**The gates refused two unevidenced claims of mine**, which is the system working:
`policy --live-check pass` was rejected as "a claim with nothing behind it", and `live-check done`
was rejected until every row named **the same detector used on BOTH cases**. Nine paired rows were
then recorded: 9/9 target pass, 9/9 known-fail control fail, the control being unfixed `main`.

## The fix that shipped
Five lines in `apps/server/src/cli.ts` — three cases added to the existing switch, reusing the
existing `USAGE` constant — plus 45 lines of test.

| case | exit | result (verified on `main` after merge) |
|---|---|---|
| `--help` / `-h` / `help` | 0 | 339-byte usage |
| no argument | 2 | `error: missing command` — **byte-identical to the pre-change baseline** |
| `frobnicate` | 2 | `error: unknown command frobnicate` |
| `--HELP`, `-help`, `--help=x`, `--hel`, Cyrillic `hеlp` | 2 | all correctly refused |

## Cost
**252.88 Copilot credits** across two delegate legs (d30 61.26, d31 191.62). **No billed Claude
drive for any child** — the capstone's hard-abort condition never fired. Weekly Claude 26% against
a 90% ceiling.

## What the proof was blind to
Anything needing more than one unattended window — a slow leak, a monthly boundary, a second repo.
No Number One verdict (recorded off). The PR carried **zero CI checks**. Whole-repo tests fail in
two packages on the PR head *and identically on unfixed `main`*, so inherited, not caused here.
The report screenshots are Chrome real-engine renders, **not headed screencaptures**: the display
was unreachable (`could not create image from display`), and that is labelled on both captions.

## What changed on the captain's machine
- `runway` `main` advanced by the authorised merge `7544649`. **Undo: `git revert -m 1 7544649`.**
- `autopilot.json` replaced by the capstone's work order (`--force`). His original is saved at
  `scratchpad/s433/autopilot.PRE.json` — **171KB, versus 33KB now**: ~138KB of delegation and tier
  history was discarded, as `init` warned. Mission records and brief files are untouched.
  **Undo: copy that file back over `.git/lcars/autopilot.json`.**
- GitHub issue **#522** opened (duplicate of #175) and auto-closed by the merge; cross-referenced.
- Issue **#175** annotated with the fix and evidence, **deliberately left open** — his Mission
  `lcars-20261207-012-6a71` is still bound to it.
- Both LaunchAgents removed; `~/Library/LaunchAgents` absent again. Crontab unchanged (3 entries).
- d31's stray worktree and the LCARS approve worktree removed; `runway` has one worktree, clean.
