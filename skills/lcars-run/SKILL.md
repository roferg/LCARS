---
name: lcars-run
description: >-
  Advance an LCARS Mission through the pipeline. By default `lcars run <id>`
  AUTO-ADVANCES — a thin, token-free bash driver sequences the Stages
  back-to-back (Research → Validate → Plan → Plan Review → Schedule →
  Implement), each spawned as a cold isolated worker, and stops only at a
  human gate, firing a walk-away notification. It halts when a Stage
  escalates a question (awaiting-human), at the Verify review gate, at an
  stale base, or on an error;
  `lcars run <id> --step` advances exactly one Stage (the old one-at-a-time
  behaviour, for debugging). After `lcars feedback`, Research advances
  headlessly with the correction already appended to the PRD. Use when the user runs
  `lcars run <mission-id>`, asks to advance / progress / continue / auto-run
  a mission, or to run a single Research, Validate, Plan, Plan Review,
  Schedule, Implement, or Verify stage.
---

# lcars run

`lcars run <mission-id>` **auto-advances** a Mission through the LCARS pipeline:
a thin, **token-free** bash driver runs the Stages back-to-back until it hits a
**human gate**, then stops and pings you. `lcars run <mission-id> --step`
advances **exactly one Stage** and stops — the previous one-at-a-time behaviour,
kept for debugging and inspection.

Every **headless** Stage's LLM work runs in a **cold subprocess worker** —
`run.sh` assembles the worker's prompt from a per-Stage template plus the
artifact *paths* alone and spawns it through the shared role engine resolver.
`$LCARS_WORKER_BIN` remains the highest-priority operator/test override.
You (Claude) do **no** Stage reasoning: you invoke the driver and
report what it printed. The driver itself does no model reasoning — it only
sequences the Stages; all the thinking happens in the cold workers each Stage
spawns. The bundled `run.sh` does the spawning, validation, and mechanical
persistence so it all stays under test.

### Recorded engine split

`engine-resolver.py` is the single role-to-engine seam used by `run.sh` before
model translation and by `worker-adapter.sh` immediately before spawning.
It reads `.git/lcars/autopilot.json`: the saved brief's
`workOrder.fields.engines` and the run's `engines.workers`.
Both declarations must agree for the requested role. A uniform `claude` or
`copilot` declaration must also agree with `config.json.workerBin` and any
Mission `state.json.workerBin`; refusals
name both values and source files, and start no worker.

`workers: "mix"` requires `routing`: either the brief's semicolon-separated
`role: engine` text or a JSON role-to-engine map. Exact role names take
precedence over the brief categories (research, implementation, helpers,
validation), then an explicit `all other subordinate roles` assignment.
Unrouted roles refuse by name. A mixed split deliberately replaces the global
`workerBin` default with explicit per-role choices.

A table recording only the orchestrator, with no worker declaration in the saved
brief either, **refuses** rather than assuming that the unrelated legacy worker
default answers the missing question. Complete it
with `lcars-ech record engines.workers copilot` (or `claude` / `mix`, with
`lcars-ech record engines.routing '<routing>'`). Jobs with no engine table or
saved brief split retain the existing Mission/config/host resolution.
Internal LCARS re-pins are not operator overrides.

Before exec, each spawn saves `.worker.engine.json` beside `.worker.argv`
and appends to `.git/lcars/engine-spawns.jsonl`. The engine is the CLI interface
actually invoked, **not** the model vendor: Copilot may run `claude-opus-5.5`.
ECH status and published standups show declared and observed engines, including
an `ENGINE CONTRADICTION` when an explicit override differs from the split.

### Rule rollouts and repository-wide work

Treat a rule-introducing or repo-wide change as a **Large-Scale Change**, not an
ordinary chunk competing with the work it governs. The captain explicitly
approves its whole sharded plan once:

```bash
bash skills/lcars-run/run.sh declare-rollout --mission <id> \
  --plan <sharded-plan.json> --detail "<change and impact>"
```

The plan must contain at least two uniquely named tickets with explicit
`relevantFiles` and `testFiles`. This records the Mission category
`missionType: "large-scale-change"` and a plan-bound `rollout-approval.json`.
Plan changes require renewed approval. This is a captain command: workers must
not declare their own Mission a rollout. A ticket's `missionType`, `rollout`,
or result fields grant no authority, nor does a forged Mission-local approval:
the matching receipt lives in the repository's `rollout-approvals` store, outside
the worker's Mission input grant. Worker and delegated-seat invocations of the
approval command are refused. No per-package approval is required, but
local owners should see the impact statement.

Each shard can edit its approved files across packages; proofs still execute
from each test's package root. Ordinary tickets retain their declared surface
and the single-package proof contract. No other chunk may merge while the
rollout is in flight, through either approve or the host adapter. The final
merge and declaration share a lock, so a racing approval cannot pass the gate.
Exclusivity ends only when the rollout is Done, not when a worker reports green.
The fence also discovers repository receipts and Mission-local approvals: losing
`state.json` or its `missionType` cannot make an approved rollout disappear.
Restore damaged state before retrying; renew captain approval with
`declare-rollout` if the repository-owned receipt is missing or mismatched.

At execution, proof scope checks verify Mission rollout authority, then package
boundaries, then the ticket's declared file surface. Thus cross-package refusals
name the package split; single-package surface drift still names the undeclared
files.
The earlier declared-edit guard checks edited tests' workspace membership before
their file surface too. It does not combine those edits into one proof leg;
ordinary undeclared-edit checks and package-local execution still apply.

`implement-ticket` re-opens delivered work against the current Mission branch
tip, drops the prior invocation's wave base, and refuses pending edits outside
that ticket's declared surface. Creating the new worker worktree records a fresh
`.commit-base` at that tip. It never assigns siblings' historical edits to the
re-opened ticket.

For already-green, landed code, `defer-ticket --bookkeeping --ticket <id>
--detail "<remaining report or paperwork>"` archives a local, human-only
bookkeeping follow-on. It re-verifies committed tests, requires a clean tree,
leaves the code ticket and its plan/proofs in place, and clears only that
ticket's human gate. Ordinary code deferral still refuses delivered code.
Neither mode waives the final suite or undeclared-edit gates.

When the ticket-suites regression gate fails without establishing the cause, its
report names the selected test **files**, includes raw failure output, and says
it cannot attribute the break to a ticket or change. File ownership is not
causal blame.

### The ticket-suites regression gate, and what it does NOT cover

This gate was called `full_suite_gate` and printed "FULL-SUITE GATE". **It has
never run the repository's suite.** It re-runs each ticket's OWN recorded proof
tests against the assembled branch, and the old name read as a whole-repo
guarantee it does not give. It was renamed because a reader who believed the
name had no reason to ask what was not being checked.

It now also runs a **collateral leg**: every test-classified file that lives in
a package some ticket's own commit changed, and that **no ticket declared**, is
re-run once against the branch tip. That is the half that catches a
pre-existing assertion a ticket's source change falsified without touching the
test file at all. Test files another ticket declared are left to that ticket's
own leg, which already runs them and owns their attribution.

A collateral failure is reported as its own reason and is **not** attributed to
a ticket: what the gate establishes is that the file is red at the tip, lives
in a package that ticket's commit touched, and is owned by no proof record. It
is not handed to self-heal as an authored regression.

**How a scope is chosen, and why the root is crippled.** The scope is the
nearest ancestor directory *below the repository root* holding a package
manifest (`package.json`, `pyproject.toml`, `go.mod`, `Cargo.toml`, …). Failing
that it is the changed file's own directory. Failing that it is the repository
root — in **ROOT-SCOPE MODE**, which may contribute only files with a
demonstrable link to the change and **can never alphabetical-fill**. An
alphabetical fill from the root is the S308/B1-ROOT disaster: in a repository
with no manifest at all it turns every ticket into "the first N test files in
the tree".

**Selection is by blast radius, never alphabetical.** Candidates are ordered
`touched` (a test the commit changed but never declared), then `adjacent` (same
directory as a changed file), then `stem` (`frame.tsx` ↔ `frame.test.tsx`),
then `references` (its text mentions a changed file), then `scope-fill`. A cap
truncates the tail, so it can only ever drop the lowest-ranked. The tier each
file ran under is recorded in the verdict. A sample that can omit the file that
matters is not a bound.

**A file that could not RUN is not a red tip.** If a collateral file fails
without reaching an assertion — unprovisioned environment, unresolved import,
compile error — the gate reports that, attributes it to no ticket, sets the
environment-fault flag and dispatches no reconcile worker. A collateral file is
nobody's declared proof, so there is no green baseline to call it a regression
against.

**The bound is printed, green or red.** The gate states how many collateral
files it ran and how each was selected, that this is not a whole-repository
run, any cap it hit (`LCARS_COLLATERAL_MAX`, default 20 per scope;
`LCARS_COLLATERAL_TOTAL`, default 60 across the gate), how a scope was narrowed,
and every ticket it could NOT check — a ticket with no recorded commit range is
skipped with that reason, never passed silently. `LCARS_COLLATERAL=0` switches
the leg off. **Still not covered:** a regression in a scope no ticket's commit
touched, and anything in ROOT-SCOPE MODE with no demonstrable link to the
change. Both remain Verify's question.
### The captain's checkout and shared equipment

Every cold worker runs in a Git worktree, including a direct
`implement-ticket` call and context-pack generation. LCARS never switches the
captain's primary checkout to a Mission branch or commits worker edits there.
An absent/unresolvable Mission branch or an unavailable worktree is a
**worker-worktree rule refusal**, not an in-tree fallback. Repair the recorded
branch or re-file the Mission. The adapter independently refuses hires in the
primary checkout, even if a caller bypasses the Stage driver. If the captain's checkout already holds the
Mission branch, landing refuses and names its holder; the captain must release
that branch themselves. LCARS does not switch it for them. A direct ticket that
is green but cannot land parks awaiting-human rather than advancing. Stage failures
leave the captain's branch, index, and working files untouched.

Ticket worktree bases are recorded before the worker starts. Landing enumerates
the full ancestor-to-tip commit chain in parent-first order, rather than picking
only its tip. Existing cumulative ticket squashing remains supported.

**No-synthetic-load rule:** workers may not reproduce a flake by manufacturing
CPU load: no `yes` spinners, stress generators, or empty unbounded busy loops.
Run the real failing test instead. CPU-heavy tests and builds are legitimate.
The adapter appends this instruction and installs a command-time `PreToolUse`
hook through Claude's `--settings` or Copilot's `--plugin-dir`; denials name
`no-synthetic-load`. Hook setup failure refuses the hire.

This is a **mistake fence, not a sandbox**. It catches recognized command shapes,
not determination. A worker can invoke an unrecognized wrapper or put a spinner
in a script the hook does not inspect; disabled/unhonored CLI hooks also defeat
it. The adapter tests exercise the actual emitted hook configuration with CLI
doubles, not a paid live-model measurement of either host's hook enforcement.

The narrowing control intentionally uses **`PROOF_LEG_RAW_CMD`**, the configured
test command *before* the leg appends reporter/counting flags.
`PROOF_LEG_CMD` is the decorated, recorded diagnostic invocation; replaying it
would carry the original selection/reporting into the control. The control
changes scope through `LCARS_TESTS_DIR` and runs the raw command in
`PROOF_LEG_RUN_DIR`. Do not diagnose the difference as a missing flag.

### Health and automatic recovery

Stage is a position, not a pulse. `run.sh health --mission <id>` derives a
separate condition on every read; `lcars status` prints it too. It trusts
`state.json.awaitingHuman`, just as `respond.sh list` does, not the mere
existence of `pending.json`. Live driver/stage ownership, stage and ticket
completion events, and the worker's last output supply the other evidence.
An ownerless mission reads **stopped** immediately. A live owner without fresh
evidence reads **unknown** after a 300-second grace, never indefinitely healthy.

An ordinary auto-drive starts an independent, single-instance supervisor.
Every 15 seconds it resumes an eligible ownerless mission, including one whose
answer is already recorded. A surviving stage or child still owns the work;
recovery never interrupts it. Human gates still wait, pauses and stand-down
markers still stop, and Verify/Done never trigger another hire. Explicit
`--step` remains a single step and does not start supervision.

`recovery.json` is a durable retry journal, **not a health assertion**. With no
new stage/ticket outcome or answer, recovery gets at most three attempts:
immediate, then 120 and 240 seconds apart. Exponential delays are capped at
3600 seconds. Starts, heartbeats, failure rewrites and stale pending questions
do not reset this budget. Unknown progress and exhausted/unreadable retry
budgets escalate through the existing `$LCARS_NOTIFY` hook, once per unchanged
stall after successful delivery.

The writable local viewscreen also discovers previously dispatched missions
whose drive was already lost before it started. It never starts merely filed
missions; a read-only viewscreen never recovers anything. If all runtime
processes are gone, a later ordinary `lcars`, `lcars answer` list, or
`lcars status` snapshot offers a single opportunistic recovery tick. This
uses the supervisor's same lock, persisted three-attempt budget, back-off and
notification deduplication, not a second retry path. It does not wait for a
retry deadline or install a service: further invocations offer further ticks,
and starting the writable viewscreen restores periodic recovery. With no
driver or supervisor, status and the viewscreen visibly report
**stalled / unsupervised**, not working. With no later invocation or running
supervisor/daemon, nothing can run recovery.

Timing seams are `LCARS_HEALTH_GRACE`, `LCARS_RECOVERY_INTERVAL`,
`LCARS_RECOVERY_BACKOFF` and `LCARS_RECOVERY_BACKOFF_MAX` (seconds, defaults
300/15/120/3600). Retry attempts remain capped at three.

### Stage isolation: headless Stages are cold workers, not inline reasoning

The reason the LLM work is a subprocess and not something you do inline is
**isolation** (vision.md → *Stage Isolation*; closes BUG-004). A worker shares
**no** context with you or with the previous Stage — its prompt is built by
`run.sh` from the on-disk artifact **paths** only (the worker `Read`s them
itself), so there is no channel for one Stage's reasoning to leak into the next,
even when the whole pipeline runs in one sitting. Because the worker is one
swappable binary, this is also the CLI-portability groundwork (BUG-003): run
LCARS under Claude Code and every worker is Claude; under Copilot, every worker
is Copilot.

Each headless Stage is therefore a single driver subcommand you run and report:

| Stage | Driver | What it spawns |
|---|---|---|
| Research | `run.sh research --mission <id>` | a question-generator worker, then **N parallel** stateless research workers (one per question) |
| Validate | `run.sh validate --mission <id>` | one Validator worker (fed only `prd.md` + `research/*.json`) |
| Plan | `run.sh plan --mission <id>` | one Planner worker (fed only `prd.md` + `validated-plan.md`) |
| Plan Review | `run.sh plan-review --mission <id>` | one fresh reviewer worker (fed only `plan.json`) |
| Implement | `run.sh implement-ticket --mission <id> --ticket <id>` | one unified TDD worker, proven post-hoc by the harness gates |

Live operator controls (`pause`, `resume`, and `xo on`/`xo off`, including
repo-wide switches and linked-child pauses) record each successful `state.json`
write in the mission's append-only `operator-writes.tsv`; pause/resume also record
their `events.jsonl` append. Each row names the file, exact input/output content
fingerprints, and control. The post-turn worker fence accepts only new records
that form an unbroken chain from its pre-turn fingerprint to its post-turn
fingerprint. Unrecorded worker writes, extra watched-file changes, and code
checkout changes still stop the Stage with `worker_fence_breach`. A failed write
records nothing; a failed recording is a loud failure, never an exemption.

Each driver prints a **`⊘ isolated`** marker naming the worker it ran in. If no
worker binary is available the driver refuses **loudly** (`⚠ NOT ISOLATED`) and
changes nothing — an inline/uncovered run must never masquerade as isolated. A
malformed worker output stops the Stage and is re-dispatched up to a few attempts
before surfacing failure; the Stage never silently advances on bad output.

When a ticket exhausts its proof-session budget, the park shows its **lifetime**
attempt number across drives, total and consecutive answers reporting no change,
and the latest recorded change statement. It names concrete recovery commands:
fix the cause and re-answer with `--changed "<sentence>"` (or `--no-change`),
defer the ticket **only when the real `defer-ticket` eligibility check accepts
it**, or re-file a revised scope without it. Respond records the statement in
the answer ledger. This adds information, not a lifetime cap or a new answer gate.

**Schedule** is mechanical (no worker). Initial Align stays on the host CLI;
Verify decisions are made by the captain or the ECH under this job's work order,
not a cold Stage worker. The driver subcommands sit on top of the mechanical persistence
subcommands (`gate` / `save` / `validate-*` / `plan-save` / `review-save` /
`impl-*`), which they reuse to record results.

Plan may declare supplied build-input files in each ticket's `inputPaths`.
Schedule commits their union on the Mission branch as **ticket zero** before
Implement. NEW untracked paths first park Schedule behind `write_pending`'s
awaiting-human gate; answer with `approve` via `lcars respond` to resume.
Ignored or missing paths are refused by name, with the matching ignore rule
when applicable. Approval never edits `.gitignore` or force-adds ignored inputs.
No declarations means no ticket zero, gate, or added output.

**This build implements the Research, Validate, Plan, Plan Review, Schedule,
Implement, and Verify stages.** A Mission filed by `lcars file` sits at stage
`align` (the Align grilling already happened during `lcars file`), so the next
Stage to execute is **Research**; when Research finishes the Mission parks at
`validate`, ready for **Validate**; when Validate finishes it parks at `plan`,
ready for **Plan**; when Plan finishes it parks at `plan-review`, ready for
**Plan Review**; when Plan Review passes it parks at `schedule`, ready for
**Schedule**; when Schedule finishes it parks at `implement`, ready for
**Implement**; when Implement finishes it parks at `verify`, ready for
**Verify**. Verify is a human gate: `lcars run` prints the pre-ship summary and
stops, and the captain ships with **`lcars approve`** or bounces it back with
**`lcars feedback`** (each its own skill). A feedback bounce resets the Mission
to `research` with the correction appended to `prd.md` and the accumulated
`feedback.md` on disk, so the next `lcars run` advances without another interview.

## When to use

The sentences below were part of this skill's frontmatter `description:` until
S276 moved them here. GitHub Copilot's CLI caps a skill description at 1024
characters and refused to load this skill over it; the description now keeps
the identity, the command forms and the `Use when…` trigger phrases that both
CLIs match on, and the detail it could not hold is relocated here verbatim.
Nothing was deleted.

Research reads the PRD, generates 0–20 questions, dispatches stateless
research subagents, and saves their findings; Validate synthesises those
findings against the PRD into a validated plan, escalating scope changes to
the human; Plan decomposes the validated plan into small, vertical-slice
tickets in plan.json; Plan Review runs a fresh reviewer over those tickets
alone, approving them to Schedule or looping back to Plan with objections
(escalating to the human after three rounds); Schedule builds the ticket
dependency graph into sequential waves, opens one GitHub sub-issue per ticket,
and advances to Implement; Implement processes the waves sequentially, running
each ticket through ONE unified TDD worker whose work is then proven by
deterministic gates (fail-on-parent/pass-on-tip flip-flop, declared test
edits, a quality floor — a rejection bounces to a fresh worker up to 3
sessions, then parks awaiting-human) and advancing to Verify when every ticket
is green; and Verify prints the captain's pre-ship summary and the two next
moves, then stops at the human gate.

## How you run it: the auto-advance driver

For almost every Mission you run **one command** and report what it printed:

```bash
bash ~/.claude/skills/lcars-run/run.sh drive --mission <id>          # auto-advance (default)
bash ~/.claude/skills/lcars-run/run.sh drive --mission <id> --step   # one Stage, then stop
```

The `drive` loop reads `state.json`, sequences the per-Stage advances below
(each a cold isolated worker), and **halts at a human gate**, printing a
stage-by-stage summary and the reason it stopped. Auto mode and `--step` share
the **exact same** per-Stage code path — the only difference is the loop.

### Before the first Stage: the base-freshness re-check (S159)

Every `drive` — auto or `--step` — re-asks the question `lcars file` asked when
the Mission was filed: **is the base branch still current?** Filing and starting
are different moments, and a Mission driven the next morning otherwise reasons
about last night's tree.

The check runs after the driver lock and again at each Stage boundary, *before* any Stage
worker is spawned, through the same `ensure_base_current` guard `lcars file`
uses. A measured **stale** base blocks before a worker; a current or safely
updated base does not. This is not a merge queue and changes no GitHub configuration.
The check holds the captain's clone sacred: it
may fast-forward the base only when that branch is checked out and the tree is
clean, and it never resets, forces, stashes, cleans, rebases, or checks anything
out. What it does, it prints:

| what you see | what happened |
|---|---|
| *(nothing)* | the base already contained everything origin has |
| `✓ base main fast-forwarded N commit(s) from origin.` | the base was behind and LCARS brought it current |
| `⚠ BASE FRESHNESS …` | the base is behind and LCARS could **not** fix it (dirty tree, diverged, …) — the block names why, and the exact command that clears it |
| `⊘ base lcars/<id> is a Mission branch …` | the base is another Mission's branch (a logged bug's parent), so there is nothing to bring down from origin and nothing was touched |
| `✓ MISSION BRANCH — lcars/<id> fast-forwarded N commit(s) onto main.` | the Mission's own branch carried no commits of its own, so the drive brought it onto the refreshed base too |
| `⚠ MISSION BRANCH …` | the lossless fast-forward was refused (for example, a dirty checkout or a local file would be overwritten). The block names the blocker and remedy |
| `RECOVERY — merged …` | a working Mission was behind its base; the existing detached merge recovery preserved its commits and the Stage continues on the merged tip |
| `Recovery refused …` / `Recovery merge failed …` | recovery could not publish safely; the Mission parks awaiting-human before any Stage worker runs, with the diagnosis in `pending.json` and `recovery-diagnosis.txt` |

**Why the Mission branch matters more than the base.** Every read-only Stage is
pinned to `lcars/<id>` and told to ignore the ambient checkout, so bringing only
the base current would still hand each Stage the filing-time tree. The drive
therefore fast-forwards `lcars/<id>` as well — but ONLY when that is lossless (no
commits of its own), by a pointer move when it is not checked out and by a real
`--ff-only` inside its own checkout when it is, never into a dirty tree and never
by a checkout, reset or force. `lcars file` does none of this: at file time a
branch cut at an older commit was cut there on purpose.

**Implement self-heal recovery is different from the startup fast-forward.**
When the ticket-suites regression gate needs a repair and the Mission has both
its own commits
and a newer base, the self-heal guard merges the base instead of rewriting those
commits. It builds the merge in a detached recovery worktree under the replay
mutex, checks that both original tips remain ancestors, and publishes only if
the Mission tip has not changed. The existing ticket re-check and the
ticket-suites regression gate then judge the merged state. A dirty tree, an operation in progress, a
Mission branch checked out elsewhere, or a failed/conflicting merge stops
recovery for a human without spending a repair round. The startup helper's
refusal to force-move committed work and Verify's stage restriction are unchanged.

**Drive-level reach (S348).** Before non-Implement Stages, the drive calls that
same recovery when the lossless helper refuses a behind-base branch carrying
work. Local branch bases and recorded `origin/main` bases are supported. Recovery
events name the actual starting Stage, never a substituted `implement`.
Implement retains its existing self-heal flow and re-test gates. A Mission
parked at `research` resumes the same Research gate/save flow as `align`.
Recovery's one-shot `--no-deref` compare-and-swap, both-tip ancestry checks and
worktree cleanup remain mandatory; it never retries or force-publishes.

The verdict is recorded on the Mission as `state.json.baseFreshness`
(`verdict` ∈ `current | updated | stale | unknown | child-base`, plus `reason`,
`fix` (one runnable command or nothing), `fixNote`, `blocker`,
`behindBy`, `baseSha`, `checkedAt`, and `missionBranchAtBase` — `true` only when
`lcars/<id>` really does contain the base tip, so a move that did not happen is
never reported as one). A drive that *began* against a base that was
genuinely behind also logs one `base_stale` event to the Mission timeline; an
unchanged re-drive logs nothing new.

### Auto-advance with the foreground per-Stage loop (the portable default)

A full `drive` can run for many minutes (Research → … → Implement), so two naive
shapes both break:

- **One blocking `drive`** shows the captain nothing until it returns *and* can
  exceed a host's per-call time cap (Claude Code's Bash tool tops out around ten
  minutes), so a long Implement Stage gets **killed mid-Stage** — a regression.
- **Backgrounding (`&`) + piping (`| tee`)** is **denied under headless GitHub
  Copilot CLI** even with `--allow-all-tools` ("Permission denied and could not
  request permission from user"). A SKILL that mandates `&` reliably fails there.

So the **required, CLI-agnostic** way to auto-advance is the **foreground
per-Stage loop**: drive **one Stage at a time in the foreground** with `--step`,
relay each Stage's printed output, and loop until the driver reports a halt. No
`&`, no `| tee`, no pipe — every call is a plain foreground invocation, and each
`--step` advance is a single (short) Stage, so no one call risks the time cap and
nothing needs job control:

```bash
# Loop, one foreground Stage per pass, until the driver reports a halt.
bash ~/.claude/skills/lcars-run/run.sh drive --mission <id> --step
```

Each pass:

1. **Run exactly one foreground `--step`** and **relay what it printed** — the
   per-Stage line and its `⊘ isolated … via <cli>` marker — to the captain, so
   the session reads as a Stage-by-Stage ticker, not a wall of repeats.
2. **Read the printed halt line** the driver returns after the Stage. `--step`
   ends each pass with either `⏹ stepped one Stage → now at: <stage>` (keep
   looping) **or** a terminal halt (stop — see *Halt conditions* below).
3. **If it stepped to a new non-terminal stage, loop** — run the next foreground
   `--step`. **If it reported a halt** (an awaiting-human gate, `verify`, an
   legacy `align` feedback re-entry, `done`, or `⚠ NOT ISOLATED`/error), **stop the
   loop**, relay the driver's **final summary byte-for-byte**, and **fire/echo
   the notification exactly as today** at the two human gates.

The driver does all the Stage work; you do **no** Stage reasoning — you sequence
the foreground `--step` calls and relay output. The end-of-run summary and the
`⊘ isolated … via <cli>` / `⚠ NOT ISOLATED` markers are the driver's, relayed
**byte-for-byte** — the loop changes only *when* progress is shown, never its
shape. It does **not** change the driver's stage logic or the event format.

> **Optional, job-control-only:** in a shell that *permits* backgrounding (e.g.
> an interactive Claude Code session — **never** headless Copilot, which denies
> `&`/pipes), you may instead run `drive` (no `--step`) **detached** —
> `bash …/run.sh drive --mission <id> > /tmp/lcars-drive-<id>.log 2>&1 &`,
> capturing `DRIVE_PID=$!` — and relay a periodic digest while it runs, looping
> `kill -0 "$DRIVE_PID"` until the driver exits and rendering each pass with
> `bash …/status.sh --once <id>` (the deterministic snapshot, **never** the
> worker) every `${LCARS_WATCH_INTERVAL:-60}` seconds. This is a convenience for
> shells with job control only — **not** the default path. The portable
> foreground per-Stage loop above is what you use unless you know the shell
> permits `&`.

A single `--step` for debugging needs no loop at all: it returns immediately
after one Stage — run it blocking and report what it printed.

**Halt conditions** (the driver stops and returns to you):

| Halt | Why | What the driver does |
|---|---|---|
| `awaitingHuman === true` | a Stage escalated (Research >20 Qs, Validate scope change, Plan Review round-3, Implement 3-worker-session cap) | prints the pending question(s) + the runnable hint for **that kind** of gate, **fires the notification** — see the scope-gate note below |
| `stage === "verify"` | the human review gate — never auto-passed | prints the ship-or-send-back next moves, **fires the notification** |
| `stage === "align"` **with** `feedback.md` | a legacy send-back remains parked for an interactive Align re-grill | stops and tells you to re-grill (see below) — **no notification** |
| `stage === "done"` | terminal — the PR is open | reports it is shipped |
| a Stage errors | malformed worker output, missing worker, etc. | stops, surfaces the error, does **not** continue — **no notification** |

The summary marks each headless Stage `⊘ isolated` (the cold-worker handoff). If
a Stage ever prints `⚠ NOT ISOLATED` the driver stops loudly — there is no
worker binary; tell the captain to set `$LCARS_WORKER_BIN` (e.g. `claude`). Do
**not** substitute your own session for a worker.

Each front-half Stage line also carries a **`⌂ <branch> @ <sha>`** marker — the
tree that Stage actually read. Relay it: it is the captain's only sight of which
code their Research/Validate/Plan reasoned about, and the question every
surprising Stage result starts with. A line with **no** `⌂` means that Mission
has no branch of its own and the Stage read the ambient checkout — say that
plainly rather than filling in a branch name.

### Feedback re-entry needs no new interview

`feedback.sh` records the supplied correction in the PRD and re-enters Research.
Run the foreground per-Stage loop; the existing artifacts and every feedback
note remain available. Initial Align is still the human grilling session.
Legacy Missions already parked at `align` with feedback retain their explicit
re-grill gate; new send-backs never take that route.

If the mission dir or `state.json` is missing, tell the captain the id is wrong
/ the mission isn't filed, and stop.

### When you want one Stage at a time

`--step` advances exactly one Stage and stops (no notification unless that single
Stage lands on a gate). The per-Stage sections below document what each composed
step does and remain the reference for `--step` and for debugging; the driver
simply runs them in sequence. **A paused Stage never re-runs on its own:** when
`awaitingHuman` is `true`, the underlying Stage driver refuses until the gate is
cleared — auto mode and `--step` both inherit that.

**WHICH COMMAND CLEARS IT DEPENDS ON `pending.json`'s `escalationType` (S456).**
For `cap`, `regression`, `environment` and a verify-stage send-back it is
`respond.sh answer --mission <id> --answer "…"`. **For `escalationType: scope` it
is NOT** — the escalation check in `lcars-eeh/work-order.py` refuses that type for
every ECH and every seat, and naming the answer verb anyway is what parked seven
chunks for nine hours on 2026-12-22. A `scope` gate at **`validate`** is cleared
by delivering the synthesis:

```bash
lcars-ech exec lcars-run/run.sh validate-advance --mission <id> --plan <plan.md>
```

with all four headings, literally: `# Validated Plan`, `## Synthesis`,
`## Decisions`, `## Rationale`. A `scope` gate at **any other stage** (the
full-suite proof-scope refusal writes one at `implement`) has **no
agent-runnable cure at all** — read its `technicalDetail`, make the correction it
names, and ask the captain. Never substitute the answer verb for it. The one
source of this text is `skills/lcars-eeh/gate-door.py`; every surface reads it
from there.

## The Research stage

**Do not read the PRD, generate questions, or spawn agents yourself.** Research
is a headless Stage: run the one driver and report. It spawns a cold
question-generator worker (fed only `prd.md`), gates on the count, and on
dispatch fans out **N parallel** stateless research workers — each given only its
single question, no PRD and no siblings (CONTEXT.md → *Research Agent*) — then
saves the findings and advances to `validate`.

```bash
bash ~/.claude/skills/lcars-run/run.sh research --mission <id>
```

The driver prints the gate decision plus a `⊘ isolated` marker:

| Driver output | Meaning | What you do |
|---|---|---|
| `GATE: skip` then `⊘ isolated` | 0 questions — the PRD was unambiguous. The mission has **already** advanced (stage + label → `validate`). | Report it. **Done.** |
| `GATE: dispatch N` … `SAVE: N responses` … `⊘ isolated` | N research workers ran in parallel and their findings were saved; the mission advanced to `validate`. | Report how many ran and that it is ready for **Validate**. |
| `GATE: too-many N` (exit 3) | More than 20 questions — the driver escalated to the **awaiting-human** gate (card moved to the Research column, `lcars:awaiting-human` overlaid). | Surface the two options — **override** (re-run `research` to proceed) or **return-to-align** (re-run `lcars file` with the context to sharpen the PRD). The captain answers with `respond.sh answer --mission <id> --answer "…"`. |

If the driver prints `⚠ NOT ISOLATED` and refuses, there is no worker binary —
tell the captain to set `$LCARS_WORKER_BIN` (e.g. `claude`); do **not** try to do
the Stage inline.

### A negative-existence claim is CHECKED, not believed (S180)

When a finding asserts that a **specific named, code-shaped identifier** is
absent from the repository *as a whole*, `save` runs that search itself — a
literal `git grep` of the Mission's own branch. **A worker's report of having
searched is never the evidence.** Measured: a finding said a name did not exist
"anywhere in the repo (grep returns zero matches)"; it was defined and used three
times in the one file the Mission was about to rewrite, and every later Stage
took the fabrication as fact.

The check is deterministic and deliberately narrow, so it fires rarely and is
always right: only an **unqualified, repository-wide** claim about a
`SCREAMING_SNAKE_CASE` / `snake_case` / `camelCase` name counts. A claim scoped to
one file, one call site or one subject, and any claim about a concept rather than
a name, is left alone — swept over 144 real findings it yields one candidate.

`SAVE: … / REFUTED:` means the repository contradicted a finding. The findings are
still saved, the Mission moves to **Validate** and parks there **awaiting-human**
with the identifier, the ref searched and the matching lines. Surface that to the
captain; his answer reaches the Validator as a decided input. `save` still exits
0 — a park is a gate, not an error.

## The Validate stage

Runs when `state.json.stage` is `validate` and `awaitingHuman` is not `true`
(see Dispatch). **Do not synthesise the findings yourself.** Run the driver: it
spawns one cold **Validator** worker fed only `prd.md` + `research/*.json`. The
worker reviews every finding *in the context of the PRD*, writes a
`validated-plan.md` synthesis (with `## Synthesis`, `## Decisions`, and a
`## Rationale` section recording the *why*), and emits zero or more
**scope-change** questions — a point counts only if it changes *what* gets built,
not *how* (CONTEXT.md → *Validate*). The driver persists the outcome.

```bash
bash ~/.claude/skills/lcars-run/run.sh validate --mission <id>
```

| Driver output | Meaning | What you do |
|---|---|---|
| `VALIDATE: advanced` … `⊘ isolated` | No scope question. The worker's `validated-plan.md` is saved and the mission advanced to `plan`. | Report that it is at **Plan**. |
| `VALIDATE: paused` … | A scope question. The driver wrote `pending.json`, set the awaiting-human gate, and kept the card in Validate. | Surface the question(s); the captain answers with `respond.sh answer --mission <id> --answer "…"`. **Stop.** |

A worker whose plan is malformed (e.g. it drops the `## Rationale`) is rejected
and re-dispatched; if it never produces a valid plan the driver stops the Stage
without advancing.

**Resume after the human answers:** once `respond.sh answer --mission <id>`
records the answers and clears `awaitingHuman`, it hands straight back to
`run.sh drive --mission <id>` itself, which falls through to Validate again and
re-runs the driver. The fresh Validator worker reads the recorded
answers alongside the PRD and findings, folds them in, and — assuming no new
scope question — advances to Plan, clearing the gate.

## The Plan stage

Runs when `state.json.stage` is `plan`. **Do not decompose the plan yourself.**
Run the driver: it spawns one cold **Planner** worker fed only `prd.md` +
`validated-plan.md` — the *what* and the agreed *how* — which decomposes them
into small, vertical-slice tickets and writes `plan.json`. The driver validates
and installs it, advancing to `plan-review`.

```bash
bash ~/.claude/skills/lcars-run/run.sh plan --mission <id>
```

Each ticket the worker produces carries `id`, `title`, `description`,
`acceptanceCriteria` (≥1), three comprehension-load estimates —
`estimatedReadLoc` (existing code to read), `estimatedTestLoc` (the test suite),
and `estimatedNewLoc` (net-new production code), whose sum targets
`comprehensionBudget`, default 1200 — `dependencies` (only ids in
this plan), and a **`rationale`** — *why* this slice exists and why it is drawn
where it is. `plan-save` (invoked by the driver) refuses a plan that drops any
required field, including the rationale, so the Stage will re-dispatch the worker
and ultimately stop rather than advance on a half-formed plan. On success the
driver prints `PLAN: advanced` and a `⊘ isolated` marker.

Workspace tickets also require explicit `relevantFiles` so ownership can be
checked against their package-local `testFiles`. Missing or null scope is refused;
implementation scope must be non-empty. Test-only work may declare
`relevantFiles: []` and `estimatedNewLoc: 0`, without waiving the standalone
regression-lock rule. The explicit no-test waiver remains unchanged.

For initialization missions, `plan-save` refuses non-scaffold flip-flop waivers
before persisting the plan. Test-only browser journeys also need an explicit
red-on-parent proof plan (`flipFlop: "expected"` plus `flipFlopReason`), or must
be folded into a behaviour-changing slice / split into a follow-on mission.
The scaffold waiver and normal missions are unchanged. This check is preventive;
Implement still proves every declared result.

**Report:** how many tickets the plan holds (`plan.json`) and that the Mission is
now at **Plan Review**. (On a Plan Review loop-back, this same driver re-runs; the
fresh Planner worker reads the latest `plan-review-<round>.json` objections
itself — see Plan Review below.)

### A revision is a PATCH (S178)

When Plan Review bounces a plan back, `review_fail` writes
**`plan-under-review.json`** — a snapshot of the exact tickets the reviewer read.
That file is the *evidence* that a revision was requested, and everything below
keys off it and off nothing else:

- the Plan prompt lists it as an input and adds a contract saying plainly that
  this is a REVISION: apply what the objections ask and change nothing else,
  keeping every ticket's `dependencies` exactly as they were unless an objection
  names that ticket;
- `plan-save` **compares the two dependency graphs** before overwriting
  `plan.json`, then **consumes the snapshot**.

It is a one-shot token, never an archive, and it is deliberately not inferred
from the presence of `plan-review-*.json`: `lcars feedback` (the Verify
send-back) keeps every artifact, so a re-plan against a corrected PRD would
otherwise be diffed against the plan the captain had just rejected.

Edges the revision ADDED are refused when no objection names either end — the
SOURCE ticket (named anywhere in an objection) or the TARGET ticket (an
objection's own `ticketId`, since "every row ticket must depend on t-004" asks
for inbound edges without naming the rows). The rejection names each edge, is
threaded into the next worker's prompt, and the retry rides the Plan Stage's
existing `MAX_WORKER_TRIES` budget — no new stage, no new label, no new gate.

**It never kills a plan.** When the check cannot be trusted — no snapshot, an
unreadable plan, a renumbered or resized ticket set, an objection that names no
ticket in the plan, or the check itself crashing — it prints `⚠ REVISION
UNCHECKED`, says why, and passes the plan through. And on the worker's LAST
attempt the guard is advisory: a plan that passes `validate_plan_json` is saved
with an `⚠ OVER-CORRECTION UNRESOLVED` note and handed to Plan Review, which has
its own rounds and its own escalation, rather than deadlocking the Stage.
Removed edges are reported and never bounced on.

This exists because one objection asking for a single edge (`t-010` →
`t-012`) came back as a 14-ticket single-file chain and 14 waves of one ticket
each. It cannot catch over-correction on a FIRST plan (nothing to diff), and a
planner that renumbers its tickets defeats the comparison — both are stated in
the code and both are Plan Review's judgement to make.

## The Plan Review stage

Runs when `state.json.stage` is `plan-review` and `awaitingHuman` is not `true`
(see Dispatch). **Do not review the tickets yourself.** Run the driver: it spawns
one **fresh reviewer** worker fed **only** `plan.json` — never `prd.md` or
`validated-plan.md`. That independence is the whole point (vision.md → *Plan
Review*): the session that planned the work must not also grade it, so leaking
the spec in is structurally prevented — the driver simply doesn't put it on the
worker's path list. The worker audits every ticket (vertical slice, <300 LoC,
testable, deps in-plan) and emits a verdict; the driver branches on it.

```bash
bash ~/.claude/skills/lcars-run/run.sh plan-review --mission <id>
```

| Driver output | Meaning | What you do |
|---|---|---|
| `PLAN-REVIEW: passed` … `⊘ isolated` | Every ticket cleared review. `approved-plan.json` written; advanced to `schedule`. | Report it is at **Schedule**. |
| `PLAN-REVIEW: revise — round N` | The verdict failed (rounds 1–2). Objections logged to `plan-review-<round>.json`; looped back to `plan`. | Surface the objections; the next `run.sh drive --mission <id>` re-runs **Plan**, whose worker reads the objections and revises. |
| `PLAN-REVIEW: escalated` | The 3rd failed round. The driver wrote the unresolved objections to `pending.json`, set the awaiting-human gate, and kept the card in Plan Review. | Surface them; the captain overrides (proceed) or redirects via `respond.sh answer --mission <id> --answer "…"`. **Stop.** |

`planReviewRound` persists across the loop, so the third failure escalates rather
than looping forever. **An answered escalation RESETS it** (S180): the captain's
answer is information the reviewer has never seen, so it buys a fresh three
rounds — bounded by `planReviewEscalations`, which caps how many times that may
happen (3) so the loop still cannot run forever. A `passed:false` verdict with no issues is malformed — the
driver re-dispatches the reviewer and ultimately stops rather than moving on a
verdict that names nothing.

## The Schedule stage

Runs when `state.json.stage` is `schedule`. **This Stage is purely mechanical —
there is no LLM work to do.** The dependency graph, the wave grouping, and the
GitHub sub-issue creation are all deterministic, so you do **not** spawn agents
or reason over the plan: you just run the one subcommand and report what it did.

### STEP 1 — Run the schedule subcommand

```bash
bash ~/.claude/skills/lcars-run/run.sh schedule --mission <id>
```

`schedule` reads `approved-plan.json` (the ticket list Plan Review approved) and:

1. **Builds the dependency graph** from each ticket's `dependencies` array.
2. **Groups the tickets into sequential waves** by topological order — wave 1 is
   every ticket with no dependencies; wave *N* is every remaining ticket whose
   dependencies all sit in earlier waves (see CONTEXT.md → *Wave*). Tickets in a
   wave are mutually independent and so implementable in parallel.
3. **Isolates every infrastructure-establishing ticket** into a wave of its own.
   Such a ticket rides ALONE in its wave, and every ticket after it in plan order
   lands in a LATER wave, so later tickets build AGAINST the shared build/test
   infrastructure instead of beside it. Siblings in a wave are blind to each
   other: a docs ticket that authored a test against a base with no Vite config
   once had that test permanently broken by its own wave-mate's `vite.config.ts`,
   and eleven tickets built on top before anything noticed.

   The classification is **DECLARED, not guessed**: the Plan worker sets
   `establishesSharedInfrastructure` on each ticket (`stages/plan.md`) and Plan
   Review audits it (`stages/plan-review.md`). Schedule OBEYS the flag — `true`
   isolates, `false` never does, and no prose is inspected. **This is the
   mechanism.**

   Only when the field is ABSENT (an older plan, a mission already in flight)
   does a narrow **backstop** read the ticket's title, description, acceptance
   criteria and rationale. It has exactly ONE signal: a build/test **config
   filename** named on a line that also carries a create/change verb, ignoring
   negations, "existing"/"already" framing, and documentation references.
   **What it does NOT catch: any infrastructure ticket that never names a config
   file** — "Create the Django project and its settings module", "Stand up the
   test runner", "Add the GitHub Actions job that runs the unit tests",
   "Migrate the existing Jest suites onto Vitest" are all missed, deliberately.
   An earlier version also matched infrastructure phrasing; measured against a
   reworded corpus its recall fell from 14/14 to 5/14, and it scored 13/23 on
   unseen tickets while misfiring on ordinary work — so the phrase matching was
   deleted rather than widened. `tests/wave-isolation.test.sh` encodes those
   misses as explicit KNOWN-MISS assertions, including the phrasing coin-flip:
   the ground-truth scaffold ticket written as "Create the project scaffold —
   package.json, vite.config.ts and tsconfig.json" is isolated, while the same
   ticket written as "Create the app entry and wire the dev/build/test scripts"
   is not.

   **The one residual false positive: a repo whose subject matter IS build
   configuration.** The backstop cannot distinguish "this ticket changes
   `vite.config`" from "this ticket adds a feature that reads `vite.config`", so
   a dependency scanner, a language server, a CI dashboard or a template gallery
   will see tickets like "Add Gemfile support to the audit tool" or "Add the
   .csproj upload endpoint" inferred as infrastructure. LCARS itself is such a
   repo. Declaring the field removes the class completely — the text is then
   never read — and while undeclared the cost is **wall-clock only**: extra
   one-ticket waves, never wrong code. Always declare the field.

   **Provenance is always in the readout** — how many tickets declared the flag,
   how many were read from text, and a plain warning when NOTHING was declared,
   so you can tell "the planner decided" from "the harness guessed". A `false`
   that contradicts a config-file match is honoured (the plan's call wins) and
   reported in one line. `plan-save` raises the same warning earlier, where Plan
   Review can still act on it.

   Dependencies always win. A ticket never lands before one of its declared
   dependencies. When an infra ticket depends on a ticket ordered AFTER it, only
   that ticket's OWN unplaced dependencies are allowed past its barrier. Two
   such infra tickets can still force a third ticket ahead of the second
   barrier — the plan cannot satisfy both — and when that happens the reason
   string says so explicitly instead of calling it a dependency. Every
   "which it depends on" clause is checked against the dependency graph.
4. **Creates one GitHub sub-issue per ticket**, titled with the ticket title and
   bodied with its description plus an **Acceptance Criteria** list, labelled
   `lcars:implement,lcars:<type>` (the Mission's type — `feature`/`bug`).
5. **Writes `waves.json`** — an array of `{ wave, tickets:[ { id, issue } ] }`,
   each ticket carrying the number of the sub-issue just opened for it. An
   isolated wave also carries an additive `"reason"` string; a wave that was not
   isolated has no `reason` key at all.
6. **Advances** the stage to `implement` and moves the Mission's own issue label
   `lcars:schedule` → `lcars:implement`.

On success it prints:

```
SCHEDULE: advanced
  Grouped 4 ticket(s) into 2 wave(s); opened 4 sub-issue(s).
  Wave shape: 2 waves, up to 3 ticket(s) in parallel.
  Wrote waves.json.
  Stage:  implement
```

The **wave shape** line (S178) accompanies the count whenever the shape is
actually known — it is deliberately omitted, rather than guessed, when the wave
map could not be read. The wave COUNT alone does not say whether the plan can be
worked in parallel; the shape does, and a plan whose graph collapsed into a queue
says so in as many words:

```
  Wave shape: 14 waves, 1 ticket each — NO parallelism. CAUSE: the plan declares a dependency queue — all 14 tickets form a single chain, each one depending on the ticket before it. If that chain is not genuinely true, this run is as slow as it can possibly be.
```

On the serial branch it also NAMES ITS CAUSE (S181), because the two mechanisms
that serialise a plan need different repairs: `CAUSE: infrastructure isolation`
when every wave was an `establishesSharedInfrastructure` barrier, `CAUSE: the
plan declares a dependency queue` when the declared graph is one chain. When BOTH
are present it names both and says outright that repairing one alone will not
widen the plan (clearing every flag leaves the chain, and the chain alone still
gives one ticket per wave). The infrastructure remedy is worded off what was
measured: a DECLARED flag is repaired in the declaration, an INFERRED one has no
flag to clear and is repaired in the ticket text. When neither mechanism is
measurable it names NO cause and says the shape could not be attributed — a cause
is never inferred from the shape alone.

The same signal rides the board card, under the `WAVE x/y · TICKET n/m` strip,
and a compacted form rides `lcars run`'s per-Stage line and `events.jsonl`.

…and, when a wave was isolated, names it and why — stating whether the ticket
DECLARED the flag or the backstop inferred it:

```
SCHEDULE: advanced
  Grouped 12 ticket(s) into 8 wave(s); opened 12 sub-issue(s).
  Wave shape: 8 waves, up to 3 ticket(s) in parallel.
  Isolated 1 infrastructure ticket into a wave of its own:
    wave 1 — t-001 declares establishesSharedInfrastructure: true — isolated into a wave of its own so later tickets build against it
  Wrote waves.json.
  Stage:  implement
```

When the flag was absent, the same line reads as the inference it is, and names
the config file it matched:

```
    wave 1 — t-001 has no establishesSharedInfrastructure flag; the harness INFERRED shared build/test infrastructure because its text changes a shared config file (vite.config) — isolated into a wave of its own so later tickets build against it
```

The provenance line is printed on EVERY run, including a plan with no
infrastructure at all:

```
  Infrastructure: all 4 ticket(s) declared establishesSharedInfrastructure (1 true, 3 false).
  ⚠ NO ticket declared establishesSharedInfrastructure — the harness fell back to reading ticket text, which only catches a ticket that NAMES a build/test config file. …
  t-001 declares establishesSharedInfrastructure: false, overriding a config-file match (package.json) — the plan's call wins, so it shares its wave.
```

### STEP 2 — Circular dependencies stop the Stage

If the tickets form a dependency cycle, no wave can be built. `schedule` names
the stuck tickets and **changes nothing** — no `waves.json`, no sub-issues, no
stage move:

```
lcars run: circular dependency detected among the remaining tickets: t-002 t-003
```

The approved plan should never contain a cycle (`plan-save` already rejects
dangling dependency refs, and a clean plan is acyclic), so treat this as a
planning bug: surface the cycle to the captain. It cannot be resolved by
re-running Schedule — the plan itself has to change.

### STEP 3 — Report

Tell the captain how many waves the Mission was scheduled into, where the wave
graph lives (`waves.json`), that one sub-issue was opened per ticket, and that
the Mission is now at **Implement**.

## The Implement stage

Runs when `state.json.stage` is `implement` and `awaitingHuman` is not `true`.
The Mission's `waves.json` (from Schedule) is the work plan: **process the waves
in order, and within a wave build the tickets in parallel.** S133: each ticket is
built by **ONE unified TDD worker** (it writes the tests AND the code, in-tree at
the repo's own convention), and the harness **proves the work afterwards** with
deterministic gates — the parent commit is the snapshot.

**The driver composes this whole loop for you.** Both auto mode and `--step` run
the Implement Stage by spawning one subcommand —
`run.sh implement --mission <id>` — which sequences STEPs 1–4 below (find the
wave → build each pending ticket → advance to Verify, or stop at the
awaiting-human gate if a ticket flags). The STEP-by-STEP breakdown that follows
is the **reference** for what that subcommand composes; you do not normally run
the `impl-*` subcommands by hand. The script owns every mechanical, testable
handoff.

### Correct one ticket without replanning delivered work

```bash
bash skills/lcars-run/run.sh correct-ticket --mission <id> \
  --ticket <ticket-id> --plan <split.json> --detail "<why>"
```

`split.json` is an array replacing **only the named ticket**, not a new Mission
plan. This is not a general plan editor. Run it at
Implement, as the captain or main, with the driver stopped and a clean committed
tree. The command refuses workers/delegates, delivered results and recorded
commits. A **split** also refuses any existing attempt/proof artifacts. It never clears a human gate,
releases a park, resets attempts, or marks work green.

**Split an unstarted ticket:** copy the original ticket into each part. Only `id`, `dependencies`,
`relevantFiles`, `testFiles`, and `acceptanceCriteria` may differ. Distribute the
exact existing criteria (including structured provenance) without adding or
removing any. The union of implementation paths must be identical; no original
test path may disappear. Every other field, including gate waivers, seams and
delivery descriptions, is immutable. Use fresh IDs for earlier parts and keep
the **original ID last**, so every existing dependent still waits for the whole
delivery. The first part retains the original dependencies; every subsequent
part depends on the preceding part.

**Widen proof to its measured cause:** supply a one-element array containing the
original ticket with **only `testFiles` growing**. Each added test must belong to
a package outside the original proof packages. The original must already have
runnable approved proof, not an empty/no-test waiver. The mandatory `--detail` records
the diagnosis: why the measured cause needs that cross-package proof. This
captain/main-only route accepts a started or parked ticket, retaining its
ceiling, rejected result, gate signal, attempts, waves and human gate. It cannot
add implementation paths, remove an approved test, change criteria, or change
any other declaration. It does not release the ticket for retry.

The entire candidate passes the same `plan-check` contract used by `plan-save`,
including S413's workspace coverage rule and runner consistency. Split proof
legs enter separate waves before the original ticket; a proof widening leaves
waves unchanged. Other tickets' JSON bytes and proof files are
preserved, not reserialized. Each new leg must earn the ordinary parent-red,
tip-green and committed/full-suite gates.

The append-only decision ledger and board activity record who (Git author
identity), when, why, and the complete before/after tickets. Standup reads the
same decision. `corrections/<record-id>/` holds exact before/after artifacts.
The audit feeds are published before any active plan changes. A record denotes
the recorded correction, not permission to ignore an incomplete publication.
An interrupted publish leaves `correction-pending.json`; Mission runner commands
refuse until an operator inspects that archive and restores or finishes the
transaction. Do not remove the marker merely to get past the refusal.
A widening also publishes a repository-owned receipt under
`.git/lcars/proof-scope-corrections/<mission>/<ticket>.json`, checked against the
decision ledger at execution. It authorizes separate package-local proof
invocations, not a general workspace-scope bypass. Each package needs its own
scope measurement (or the filesystem fact that all its tests are approved);
one package's control cannot credit another package's unexecuted proof.
A worker cannot edit this
receipt or `approved-plan.json` to approve itself: the worker fence stops it.

**`ceiling_policy: replan` remains unavailable.** A ceiling ticket already has
attempt/proof history, which this deliberately narrow command never resets.
Automatic correction would need a separate, cause-preserving recovery protocol;
mapping it to this command would strand the wave or launder failed proof.
Continue to choose `ask` or `park`.

### Resolve a parked ticket: retry or settle without delivery

The ceiling gate prints these two exits for each parked ticket:

```bash
bash skills/lcars-run/run.sh release-ticket --mission <id> \
  --ticket <ticket-id> --detail "<what changed and why retry>"
python3 skills/lcars-run/ceiling-policy.py drop \
  <mission-directory> <ticket-id> "<why no delivery is required>"
```

`release-ticket` returns the ticket to its wave for another proof attempt; it
never marks it green. `drop` requires a park under the matching live work order
and appends a `SETTLED-WITHOUT-DELIVERY` decision to the same `decisions.json`
ledger as the park. It claims no delivered work and creates no green result.
Status and the Verify boundary exclude that settled ticket from remaining work;
an unresolved park still blocks later waves and Verify. Both exits use the
existing cap-gate cleanup.

The implement prompt inlines **only this ticket's** recorded decisions, oldest
first, and its own `ceiling.json` record when present. Treat those rulings as
**DECIDED**, alongside the captain's answers; a later ruling on the same
question stands. They do not waive proof gates or widen the approved surface.
The worker is not sent to read the whole Mission decision ledger.

### Defer an unlanded ticket instead of retrying it

```bash
bash ~/.claude/skills/lcars-run/run.sh defer-ticket \
  --mission <id> --ticket <ticket-id> --detail "<why this should wait>"
```

This mechanical command runs only at **Implement**, with the driver stopped.
If a driver is live, the refusal prints the real `pause.sh pause` invocation;
pause and wait for the safe boundary first. Standalone ticket workers must
also have finished before deferring. No worker is hired and no branch is created.

The ticket leaves both active plans and its wave, so `impl-status` can expose the
remaining work. Empty waves are removed without regrouping other tickets.
The original plans, PRD, manifest, proof attempts and supporting inputs are
archived under `deferrals/<ticket-id>/`, not deleted. Both Mission states record
the reason, original ticket id, source issue, and destination/source Mission.

The follow-on is a **local-only Mission**, named `<origin>-defer-<ticket-id>`,
parked awaiting-human at Schedule with the already-approved ticket. It does not
open, close or reparent GitHub issues; the existing issue number remains in the
audit record. Its spec and acceptance criteria retain their original JSON bytes;
`source/ticket.json` also retains the original dependency list. Dependencies on
origin tickets become explicitly recorded external prerequisites, not dangling
edges in the one-ticket follow-on. Wait for the origin to land and its base to
be updated, then use the printed **real `respond.sh answer` command** to release
the follow-on. Its eventual branch is created by the normal Implement driver.

Deferral **refuses any ticket with dependents**, naming every direct dependent;
it never silently severs their graph. It also refuses green/delivered tickets,
recorded ticket commits, the initialization scaffold (using wave order), the last
ticket, unknown tickets, existing destinations, and unrelated human gates.
Only a gate for the deferred ticket is cleared. An explicitly paused origin
stays paused; use the existing `pause.sh resume <id>` after deferring.
`implement-ticket` refuses a retry of the deferred ticket in its origin before
resolving a worker, and names its follow-on.
An interrupted filesystem write may leave an archive for inspection; do not
overwrite it or re-file the chunk to hide it.

### STEP 1 — Find the current wave

Ask the script which wave to build and which of its tickets still need work:

```bash
bash ~/.claude/skills/lcars-run/run.sh impl-status --mission <id>
```

`impl-status` prints the **lowest-numbered wave that still has an unfinished
ticket** and lists that wave's pending ticket ids — it will **not** reveal a
later wave while an earlier one has open work, which is exactly the
sequential-wave rule. Two outcomes:

| Output | Meaning | What you do next |
|---|---|---|
| `IMPLEMENT: wave N active` | Wave N is the current wave; the line lists its pending tickets. | Build **every** listed ticket (STEP 2), then loop back to STEP 1. |
| `IMPLEMENT: complete` | Every remaining ticket is green; any drops are named separately as settled without delivery. | Go to STEP 4 — advance to Verify. |
| `IMPLEMENT: parked wave N` | Remaining work in this wave is parked, not delivered. | Use the printed `release-ticket` or `drop` command. |

### STEP 2 — Build each pending ticket (the unified TDD worker + proof gates)

In a pnpm workspace, Plan requires package-local `testFiles` and validates
membership using the workspace's own package graph. Ordinary cross-package declarations
are refused before execution with a split-ticket reason; only the recorded
captain/main correction above (or an approved rollout) permits multiple roots.
Old plans and committed
retests are checked again at their proof boundary. Unknown workspace tools or an
unavailable graph refuse explicitly. Graph command failures retain the underlying
error (or say `no error output`), and direct the operator to check pnpm on PATH,
install missing workspace dependencies with `pnpm install`, and retry
`pnpm --recursive list --depth -1 --json` from the workspace root.
A repo without a workspace tool retains
its existing single-package narrowing (`testFiles` is optional there).

Runner-fed files can be declared in `testEdits` with `role: "fixture"`,
`reason`, and `consumedBy` naming declared runnable consumers. They remain in the
edit/drift audit, but not the runnable proof set or quality floor. The parent
leg receives the same fixture bytes as the tip, without renaming the input.

For each pending ticket the current wave lists, run the **implement-ticket**
driver. **Do not write tests or implement anything yourself** — the driver
spawns ONE cold **unified TDD worker** (fed the ticket from
`approved-plan.json`): it writes failing tests AND the code that satisfies them,
in any order, authored **in-tree at the repo's own test convention**, iterating
freely (its `attempts` count — the worker's OWN internal iteration count — is
honest and uncapped; it gates nothing and is forensic only, so no captain-facing
surface quotes it), and reports `result.json` v2 (`{ ticketId, passed, attempts,
summary, newTests[], testEdits[], flipFlop }`). On the wire that number rides
event data as **`iterations`**; the count the captain is shown is **`sessions`**
— how many times LCARS had to hire a fresh worker.

```bash
bash ~/.claude/skills/lcars-run/run.sh implement-ticket --mission <id> --ticket <ticket-id>
```

**The harness then PROVES the work with deterministic gates** — the parent
commit is the snapshot; a worker rewarded for a green suite cannot talk its way
around them (see vision.md → *Implement*):

- **result v2 validation** — the shape above, rejected legibly when malformed.
- **Declared edits** — every test-classified path in the diff vs the parent
  (adds, edits, deletions, renames) must be declared (`newTests` ∪
  `testEdits[].path`, each edit with a reason); an undeclared test edit voids
  the session. Verified declarations land in `tickets/<id>/test-edits.json`.
- **Quality floor** — ≥1 asserting test among approved obligations and runnable
  test edits, unless the result declares
  `flipFlop: "not-applicable"` with a reason.
- **Approved proof is not an edit requirement.** An existing `testFiles` entry
  may remain byte-identical: it must execute and satisfy the proof gate, not be
  edited merely to appear in the diff. An unchanged approved test that does not
  execute still refuses, including an inert-file exclusion. Test edits outside
  the plan still refuse as `unapproved:`; declaring them in `result.json`
  cannot widen the plan.
- **Flip-flop** — ordinarily, the ticket's tests must be **GREEN on the tip** and **RED on
  the parent commit** (a scratch worktree at the parent sha). A test file that is
  NEW at the parent is staged into it; one that ALREADY EXISTED there runs the
  **parent's own committed copy**, so an honest REPAIR of a test that was already
  broken is provable, while weakening a test that passed on the parent still
  fails (S157). On the repair path one source-blind check applies: the
  RUNNER must not execute fewer tests on the tip than on the parent (tests that
  actually ran, and only when one runner parsed both legs). It is vacuous when
  the parent's copy was dead at import — it executed nothing — so Verify lists
  every repaired file for the human rather than the harness claiming the edit was
  honest. A diff touching ANY non-test path stages every file, as before, and says
  which path did it. Zero-collected legs are INCONCLUSIVE, never a pass. Verdict, both legs'
  runner tails, and the per-file source provenance (`parentLeg`) land in
  `tickets/<id>/flip-flop.json`.

  **Approved data/manifest repair.** A ticket may declare `dataRepair` in its
  plan: `{"path":"tests/manifest.test.js","startMarker":"// manifest:start",
  "endMarker":"// manifest:end"}`. The named existing approved assertion must
  contain a JSON object or array between those unique marker lines. Only that
  JSON region may change; all surrounding scan/assertion bytes and every other
  authored path must remain unchanged. The assertion must execute positively
  and pass on the tip, without executing fewer tests than the parent. Its
  parent may already pass: the artifact records `proofKind: "data-repair"` and
  explicitly makes no parent-red claim. Plan Review judges whether declared
  data really is the repair's subject. A worker's result cannot award this
  category, and changing the scan refuses it.

  **Declared failure reporters (S386/S388).** Run
  `lcars update --test-runner <name>` with `playwright`, `vitest`, `jest`, or
  `pytest` to record the repo reporter. A ticket's `testRunner` in
  `approved-plan.json` overrides it. Foundation promotion records the runner
  automatically at merge when the established command names a supported runner
  or a package test script does; an existing declaration wins. The js/py scoped
  legs request JSON from Playwright/vitest/Jest, or JUnit from pytest, alongside
  normal runner output. `testCommand` must invoke that runner directly, or use a
  dispatcher that forwards its trailing arguments; compound commands should
  use such a dispatcher. The gate does not guess the runner from output.
  Reporter arguments are appended to the **end** of `testCommand`. Readiness
  parses that same adapted command, not the bare string; a bare `case … esac`
  must be moved into a dispatcher. A ticket inheriting a runner that disagrees
  with imports or the package test script gets a loud **TEST RUNNER MISMATCH**
  warning even if a local reporter plugin absorbs the foreign flags. Declare
  the ticket's runner explicitly; the gate never silently switches runners.

  On a failed TIP invocation, `tip.failureFeedback` records every reported
  failed test's name, file, line and assertion/error, without a line-window
  limit. File/line are each `null` if omitted by the reporter; line numbers
  are one-based. These records ride the existing `## GATE FEEDBACK` block into
  the next worker. A structured failed-test record also establishes that a
  failed test ran when the human-readable summary is unreadable. A passing TIP
  has **no** `failureFeedback` block.

  No declaration preserves the existing command. Unknown runners, dispatchers
  that discard reporter arguments, missing/malformed reports, native legs and
  pre-run refusals use explicitly labelled raw feedback:
  **"failures could not be extracted; this is the raw tail."** The reason and
  raw tail accompany that notice; this never claims extraction or "no failures".
  A dead runner yields **ERROR — could not measure**, not a test failure or a
  pass. An ordinary proof that already passed on the parent instead reports
  **FAILURE** with that reason, never a measurement error.
  `flip-flop.json` adds `outcome: error|failure|pass|skipped`; its legacy
  `verdict: inconclusive|fail|pass|skipped` remains for existing consumers.
  Structured records preserve `kind: error|failure` (including JUnit's actual
  element kind); setup errors and timeouts cannot prove assertion failure.
  An honest assertion red remains **FAILURE**, including in committed and
  full-suite checks. A committed red does not prove that code is absent.
  Both proof legs retain structured feedback when available.

  Playwright result history and Vitest's invocation-local retry reporter record
  reruns. Jest's reported invocation count is also read, but has not been
  exercised live here. A green that required a rerun records `outcome: flaky`
  with its count in the leg's feedback and blocks a clean gate pass. Failure
  to read requested retry evidence is an error, never a clean pass. These are
  observed retries, not a flakiness prediction: one green run establishes no
  timing-sensitive guarantee, and no automatic rerun erases a prior result.
  Reporter files are invocation-local and removed after extraction.

  **Playwright webServer isolation (S389).** Declared Playwright scoped legs
  acquire host-local, per-user listening-port locks before server startup and
  hold them through server teardown. Tickets sharing a port wait; port-free
  legs and worker scheduling remain parallel. Multiple server ports are locked
  in sorted order. Locks live in `~/.cache/lcars/server-locks`; the files remain
  but the operating system releases ownership when the runner exits or dies.
  Lock waiting is inside the gate's existing hard timeout.

  After acquiring a local port, an already listening external server refuses
  the leg as an **environment failure**, with `tip.failureFeedback.environmentFailure`
  recording the reason. Reusing an unproven origin cannot produce a ticket RED.
  This follows the existing pre-run INCONCLUSIVE route; actual assertion
  failures still produce RED and the same extracted failures. The reporter
  reads Playwright's loaded configuration, including its attached internal
  server array; if that configuration or isolation cannot be measured, it
  refuses INCONCLUSIVE rather than guessing from source or test-error wording.
  This is prevention, not a general classifier of network assertion failures.

  A non-zero TIP command is RED only when its failing invocation reports
  executed tests or runner-reported failed-test evidence (including Go's
  `--- FAIL: Test…`, quiet pytest's failed-test identifier plus nonzero failure
  summary, and Node dot's failed-test record with a test callback stack).
  Node TAP's `ERR_TEST_FAILURE` file-process wrappers alone do not prove test
  methods ran: boot-only failures are INCONCLUSIVE for both TAP and dot.
  Assertion text alone, including text in a passing doctest, is not failure
  evidence. Zero or unreadable execution evidence without failed-test evidence is
  INCONCLUSIVE, with the command recorded in the reason.
  An unreadable GREEN parent likewise cannot justify FAIL by claiming the
  ticket's tests passed there.
  For file scopes, direct `python -m unittest discover -s "$LCARS_TESTS_DIR"`
  commands receive the file's directory as the start directory and its basename
  as the discovery pattern. Directory-scoped commands are unchanged.
  Declared files must **take part**: produce executed tests, or have a function,
  method, or class defined there called during tests in a passing, positive
  file-scoped Python invocation. `sys.monitoring` observes direct
  `python -m unittest` and `python -m pytest` commands, including dynamically
  resolved calls; merely loading a module or executing its import-time body
  earns no credit. No source import scan or
  worker-declared helper exemption is used. A zero-test invocation supplies no
  call credit. For ancestor-directory scopes, positive file-scoped probes
  must agree with calls observed in the actual leg. Runtime participation appears
  as `path=called` in `declaredRan.each`. The independent inert-source exclusion
  is retained: inert Python source plus direct unittest loading that confirms
  zero tests appears in `declaredRan.excluded`. Plain module-name assignments
  of literal strings, numbers (including signed numbers), booleans, `None`,
  and recursively literal tuples/lists/dicts/sets are also inert. Calls,
  imports, comprehensions, classes, annotations, attribute/unpacking targets,
  and assignments to `load_tests` or dunder names cannot use this exclusion.
  The post-commit Python gate applies the same accounting.
  A declared file with neither executed tests nor observed participation stays
  INCONCLUSIVE. Wrappers, compound shell commands, isolated Python processes,
  and other runtimes have no call observer and retain count/ablation
  accounting; inability to observe is not permission to accept zero.

  **What a leg is scoped to, and the clock it runs under** (S308), both recorded
  in that file's `gate` block. The scope is the ticket's DECLARED test file; for
  several files it is their common ancestor DIRECTORY only when that directory
  holds no test the ticket did not declare — otherwise the leg runs the declared
  files one at a time. (A flat `tests/` layout makes that ancestor the whole
  suite: on one real repo a two-file ticket ran all 1255 tests, was terminated at
  the timeout, and scored INCONCLUSIVE five times.) A leg that cannot be narrowed
  at all says so by name — `proof_scope_full_suite_fallback` — instead of quietly
  running everything. And a scope the repo's own testCommand **cannot select**
  (the very common `$(find "$LCARS_TESTS_DIR" -name "*.test.js")` matches nothing
  for a declared `…_spec.js`, so the runner gets an empty argument list and
  discovers its own tests) refuses the leg before it runs: INCONCLUSIVE, named
  `proof_scope_selected_nothing`, with `gate.scopeSelectedNothing` recorded —
  never a confident verdict about tests that never took part.

  **The scope is PROVEN to have narrowed the run, not asserted.** LCARS does not
  know how a repo's testCommand turns `$LCARS_TESTS_DIR` into a file list, and a
  selection written in backticks, piped through `grep`, or spelled as a bare glob
  all hand the runner an empty argument list and let it discover its own tests.
  So the question is settled by EXPERIMENT: one **control run** per gate re-runs
  the repo's own testCommand with the scope pointed at an EMPTY directory. If any
  invocation of the leg executed the same number of tests under the same runner
  as that control, the scope selected nothing and the verdict is INCONCLUSIVE
  (`proof_scope_not_narrowed`). The comparison is made **per invocation**, where
  each count was produced — a declared-files leg runs once per file, and
  comparing only the SUM let a ticket pass while one of its two declared tests
  was red and never executed.

  The control is the FULL-SUITE-shaped run (an empty scope is what makes a
  command fall back to discovery), so it is budgeted against the repo's own
  recorded `gateTimeout` — or 120s — rather than a one-off narrow
  `LCARS_GATE_TIMEOUT`. Unittest controls use an empty importable package under
  the runner's working directory so `-t "$PWD"` remains valid. An unreadable
  control records its actual exit and runner diagnostic; a timeout names the
  gate-chosen budget, not a supposed repository defect or selection failure.
  A narrowing the gate cannot establish is **not** a
  licence to decide: `scopeControl.narrowing` records which it was — `proven`,
  `moot` (every tracked test file in the tree is one the ticket declared, so
  discovery could only run the ticket's own tests), `not-narrowed`,
  `uncountable` (this runner prints no test count), or `unproven` — and an
  `unproven` leg is INCONCLUSIVE with the reason naming why
  (`proof_scope_narrowing_unproven`), never a confident PASS or FAIL.

  **The control also consults the repo's FULL-SUITE SIZE.** Two counts that
  merely DIFFER are not a narrowing: on the live capstone of 18 Nov 2026 the
  control recorded `executed: 7393` with `narrowingProven: true` against a leg
  that executed 7,400 — and a full suite of 7,381. Both numbers were the whole
  suite. `lcars init` and `lcars update --probe-tests` now measure that suite
  and record it as `suiteSize` in `.git/lcars/config.json`, and when the
  control's count **and** the leg's count are both at or above it, the narrowing
  is `unproven`: the scope excluded nothing, whatever the delta says. **Both**
  numbers are required, because an empty scope can degenerate into the runner's
  own discovery in a repo whose command narrows perfectly well — a control-only
  rule parks honest tickets. With no `suiteSize` recorded the comparison is
  inert and the gate behaves exactly as it did.

  **And the record is never trusted over a fresher number.** The comparison is
  made against the LARGER of the recorded `suiteSize` and the control's own
  count, because in exactly the case it fires the control has just measured the
  whole suite itself. Nothing refreshes `suiteSize` automatically, so a growing
  repo's record is permanently stale-low: measured 20 Nov 2026, a suite grown to
  22 tests with `suiteSize` still 2 turned an honest 2-test leg `inconclusive`.
  Taking the larger of the two is a tightening of the RECORD and never of the
  verdict — the effective size is never below the recorded one, so no leg that
  passed before can start failing.

  **Zero executed is never evidence, on EITHER leg.** A run that exits green
  while its own runner reports executing zero tests is INCONCLUSIVE
  (`proof_leg_zero_executed`) — on the tip because a green on nothing is not a
  pass, and on the parent because "the ticket's tests pass on the parent commit"
  would describe a run that never happened. Zero on a **red** leg is untouched:
  that is the flagship legitimate red, the greenfield parent whose copy of the
  test dies at import because the module the ticket adds is not there yet.

  The timeout is resolved PER LEG as `LCARS_GATE_TIMEOUT` >
  `gateTimeout` in `.git/lcars/config.json` > 120s, so a repo can record what its
  suite really needs and a drive resumed by `lcars respond` cannot lose it. An
  unusable `gateTimeout` is **never discarded in silence**: a quoted or
  whitespace-padded integer (`"30"`, `"  12  "` — plausible, since every other
  value in that file is quoted) is honoured and the coercion is said out loud;
  anything else (`abc`, `-5`, `0`, `7.5`, `true`) falls back to 120s with one
  line naming the offending value; and a value above **3600s** is capped, because
  a bound longer than an hour stops protecting against the never-settling suite
  the gate exists to catch. What was wrong and what was used instead is recorded
  as `gate.timeoutNote`.

On a full pass the driver commits the ticket (tests + code in one commit),
re-verifies against the committed state (post-commit gate), and prints
`⊘ isolated — implement(<id>)`.

The post-commit gate and ticket-suite retests reuse the flip-flop gate's command
adapter: a Python `unittest discover` file scope becomes its directory plus a
basename pattern; directory-scoped commands stay byte-identical. At post-commit,
zero collection or an unimportable discovery start directory is a
**could not run the tests** error, never evidence that the implementation is
missing (rc 6). A real failing test keeps the existing missing-implementation
verdict.

**A gate rejection bounces, it does not die**: the verdict + runner tail is
written to `tickets/<id>/gate-signal.txt` and a FRESH worker is spawned carrying
that signal, up to `LCARS_WORKER_TRIES` (default 3) total sessions. Exhaustion
**parks the Mission awaiting-human** with the last gate verdict quoted — the
ticket then needs `respond.sh answer --mission <id> --answer "…"`; do not re-run it
until answered.

Run `implement-ticket` for **every** pending ticket the current wave lists (they
are independent within the wave), then loop back to STEP 1, which reveals the
next wave only once this one is fully green.

### STEP 3 — Finish the wave before the next

`impl-status` enforces this for you: it never surfaces wave N+1 while wave N has
a pending ticket. So the loop is simply: STEP 1 → build the wave (STEP 2) →
STEP 1 again, until `impl-status` reports `complete`.

### STEP 4 — Advance to Verify

When `impl-status` reports `complete`, advance the Mission:

```bash
bash ~/.claude/skills/lcars-run/run.sh impl-advance --mission <id>
```

`impl-advance` re-checks that **every** ticket in **every** wave has a passing
result, then sets the stage to `verify` and moves the label `lcars:implement` →
`lcars:verify`. If any ticket is still unfinished (or flagged), it refuses and
names the first blocker — a half-built Mission can never slip into Verify.

### STEP 5 — Report

Tell the captain that every ticket passed across all waves, where the per-ticket
tests and results live (`tickets/<id>/tests/`, `tickets/<id>/result.json`), and
that the Mission is now at **Verify** — or, if a ticket flagged the human, which
ticket failed and how to resolve it (`respond.sh answer --mission <id> --answer "…"`).

## The Verify stage

Runs when `state.json.stage` is `verify`. Implement parks the Mission here once
every ticket is green across every wave. **This Stage is a human gate** — the
captain reads the diff, runs the app, and decides whether to ship. You print the
summary and stop; you do **not** advance the Mission yourself.

The driver's automatic PR-open step (`open-pr`, also used by `drive`) exits
non-zero if it cannot open a PR, keeping the Mission at `verify` with no new
review/Done state. A degraded-open notification fires only once across retries.
When this repo has no `origin` remote, connect an **existing hosted repo** first:
`git remote add origin <repository-url>` (a manual remedy, never run automatically).
Then retry. The current Git configuration decides this, not an old
`baseFreshness.reason`; with an origin configured, the normal push/auth/gh
failure advice still applies.

### STEP 1 — Print the pre-ship summary

```bash
bash ~/.claude/skills/lcars-run/run.sh verify-summary --mission <id>
```

`verify-summary` is read-only. It prints the mission title, every completed
ticket with its result (✓ + how many WORKER SESSIONS it took, counted from the
mission's `ticket_attempt` events — a ticket that landed on its first hire says
nothing at all), the overall test tally (e.g. `4/4 ticket(s) green
across 2 wave(s)`), and the two next moves:

```
VERIFY: <title>
  All tickets completed:
    ✓ t-001 — green
    ✓ t-002 — green after 2 worker sessions
    …
  Test results: 4/4 ticket(s) green across 2 wave(s).
  Review the changes and run the app if needed.
    lcars approve <id>    — create the PR
    lcars feedback <id>   — send back with feedback
```

### STEP 2 — Hand the decision to the captain

Surface that summary and stop. The captain drives the outcome with a separate
skill — neither is part of `lcars run`:

- **`lcars approve <id>`** (the `lcars-approve` skill) — ship it: open the PR,
  mark the Mission `done`.
- **`lcars feedback <id> "<feedback>"`** (the `lcars-feedback` skill) — send it
  back: append the note to `feedback.md` and the PRD, and reset to `research`.

Do not call `verify-summary` again on a loop and do not try to advance the
Mission — Verify only moves when the captain approves or sends feedback.

## Notifications — the walk-away ping

When the driver halts at a **human gate** — `awaitingHuman === true` **or**
`stage === "verify"` — it fires the notify hook **once**, with the mission id,
the gate type, and a **one-line, decision-ready summary** (what it's asking and
what each answer does). A whole Stage's questions are batched into that single
notification — never one ping per question. The hook fires **only** at those two
gates; a clean Stage-to-Stage transition, an error, an `align` re-entry, and a
`done` Mission never ping.

Delivery is layered and local-first, handled by the bundled `notify.sh`:

- **Always** — a terminal bell + a one-line banner (and, on macOS, a desktop
  notification). Zero config.
- **Opt-in phone push** — set an ntfy topic (`LCARS_NTFY_TOPIC`, or
  `notifyNtfyTopic` in `.git/lcars/config.json`; optional `LCARS_NTFY_SERVER`)
  or Pushover credentials (`LCARS_PUSHOVER_TOKEN` + `LCARS_PUSHOVER_USER`, or the
  `notifyPushover{Token,User}` config keys).

The hook is `$LCARS_NOTIFY` (defaults to the bundled `notify.sh`), env-injectable
like `$LCARS_GH_BIN` so the test suite asserts the call without sending anything,
and the push uses `$LCARS_CURL_BIN` so the network call is stubbable too. The
driver fires it; you just relay the summary the driver printed.

## The Research re-entry (after feedback)

`lcars feedback` appends the correction to the PRD, preserves the accumulated
history and re-enters `research`. There is no new Align interview or permission
question: the captain or authorised ECH has already supplied what to fix.
Research reads the corrected PRD, then Validate and the remaining Stages run
normally. Logged bugs re-enter grounding Research and still ride the parent's PR.
Research and Verify entry refresh the GitHub issue body from the current PRD.

## One source of truth: stage and label always agree

A Mission's position is stored in two places — `state.json.stage` on disk and
the GitHub label (which is what the kanban board reads). **They always hold the
same value**, so there is one unambiguous answer to "where is this Mission?" —
the Stage `lcars run` will execute next:

- A freshly filed Mission sits at **`align`** (Align already happened during
  `lcars file`). `lcars run` treats `align` as the signal to run **Research**.
- When Research finishes, both move to **`validate`** together — the card lands
  in the Validate column, and the next `lcars run` will run Validate.
- When Validate finishes, both move to **`plan`** together. While Validate is
  paused on a scope question, the stage stays `validate` and the additive
  `lcars:awaiting-human` label overlays it — the card stays in the Validate
  column, flagged as awaiting input, until the captain answers.
- When Plan finishes, both move to **`plan-review`** together — the card lands
  in the Plan Review column, ready for the Plan Review stage.
- When Plan Review passes, both move to **`schedule`** together. When it fails,
  both loop back to **`plan`** together so the card returns to the Plan column
  for revision; after three failed rounds the stage stays `plan-review` and the
  additive `lcars:awaiting-human` label overlays it — the card stays in the Plan
  Review column, flagged as awaiting input, until the captain answers.
- When Schedule finishes, both move to **`implement`** together — the card lands
  in the Implement column. The per-ticket sub-issues Schedule opens are *new*
  GitHub issues, each created already at `lcars:implement`; the Mission's own
  issue label is what moves `lcars:schedule` → `lcars:implement`.
- When Implement finishes (every ticket green across every wave), both move to
  **`verify`** together — the card lands in the Verify column. While a ticket is
  flagged for the human (it exhausted its 3 worker sessions), the stage stays
  `implement` and the additive `lcars:awaiting-human` label overlays it — the
  card stays in the Implement column, flagged as awaiting input, until the
  captain resolves it.
- At **`verify`** the Mission waits on the captain or an authorised ECH.
  `lcars run` opens the PR and prints the summary; **`lcars approve`** advances
  both stage and label to **`done`** (the card lands in the Done column once the
  PR is merged), while **`lcars feedback`** resets both back to **`research`**
  and appends the correction to `feedback.md` and the PRD. Research advances
  headlessly with the prior history; no new Align interview is needed.

GitHub labels are the board's source of truth; `.git/lcars/` is the run-time
store. Keeping them in lockstep is what lets you call `lcars run` repeatedly and
trust the board to show exactly where every Mission is.

## What gets written

```
.git/lcars/missions/<id>/
  research/
    1.json, 2.json, …   ← one stateless agent's findings per file (Research)
  validated-plan.md     ← the Validator's synthesis: Synthesis + Decisions + Rationale (Validate → Plan)
  plan.json             ← the Planner's ticket list, each ticket carrying its rationale (Plan → Plan Review)
  approved-plan.json    ← copy of plan.json once Plan Review passes (→ Schedule)
  plan-review-<n>.json  ← the reviewer's verdict for failed round n (Plan Review)
  plan-under-review.json ← S178 one-shot revision token: the plan the reviewer reviewed. Written by review_fail on a loop-back, consumed by plan-save when the revision lands.
  waves.json            ← the wave graph: [ { wave, tickets:[ { id, issue } ] } ] (Schedule → Implement)
                          an ISOLATED wave also carries "reason" (additive; absent otherwise)
  tickets/
    <ticket-id>/
      result.json         ← v2: { ticketId, passed, attempts, summary, newTests, testEdits, flipFlop } (Implement)
      flip-flop.json      ← the flip-flop gate's verdict + both legs' rc/tails (Implement)
      test-edits.json     ← the verified declared test edits [{path, reason}] (Implement)
      proof-tests.sha256  ← proof-time hashes of the ticket's tests (the drift baseline)
      gate-signal.txt     ← the last gate rejection fed to the next session (bounce loop)
  pending.json          ← scope/objection/flagged-ticket questions, while paused at the human gate only
  feedback.md           ← accumulated Verify feedback, also appended to the PRD for Research re-entry
  work-order.json       ← this Mission's exact job-scoped ECH permission record, when driven by the factory
  state.json            ← stage pointer + branch/base; baseFreshness (refreshed before Stage work); + planReviewRound, awaitingHuman/pendingQuestion while paused
```

All LCARS state stays inside `.git/`. Implement writes to the git history proper
in exactly one place: each green ticket's produced files are committed to
`lcars/<id>`, never to the base branch. The **only** other refs a drive moves are
the base branch and `lcars/<id>` itself, and only as the base-freshness re-check
below describes — fast-forwards of a clean tree, never anything else.

## Notes & failure modes

- **Headless Stages are cold workers — never do their reasoning inline.** For
  Research / Validate / Plan / Plan Review / Implement you run the driver and
  report; the LLM thinking happens in a subprocess worker whose prompt `run.sh`
  builds from artifact *paths* alone. If a driver prints `⚠ NOT ISOLATED` it
  found no worker binary — set `$LCARS_WORKER_BIN` (e.g. `claude`); do **not**
  substitute your own session for the worker.
- **Wrong stage for the Stage** → `run.sh` exits non-zero and changes nothing.
  Research runs on an `align` or `research` mission; Validate only on a `validate` one;
  Plan only on a `plan` one; Plan Review only on a `plan-review` one; Schedule
  only on a `schedule` one; Implement only on an `implement` one.
- **No GitHub issue on file** (`githubIssue: null`) → the stage still advances;
  the relabel is skipped with a warning telling you to do it by hand.
- **`gh` missing / edit fails** → same: the local stage advances; you get a
  warning with the exact `gh` relabel to run later.
- **Research workers stay stateless — by construction.** The driver hands each
  research worker only its single question; it never puts `prd.md` or a sibling
  finding on the worker's path list. Synthesis against the PRD is the Validate
  worker's job.
- **Validate escalates scope, not implementation.** Only a finding that changes
  *what* gets built belongs in a scope question; the Validator worker decides
  everything else and records it under `## Decisions` (with its `## Rationale`).
  Over-escalating turns the walk-away gate into a chat.
- **A paused Validate must not re-run on its own.** When `awaitingHuman` is
  `true`, the `validate` driver refuses — wait for `lcars respond`. A fresh
  Validator worker only runs once the answer is recorded and the gate is cleared.
- **Decisions/rationale are required, not optional.** `validate-advance` refuses
  a `validated-plan.md` with no `## Rationale`, and `plan-save` refuses any
  ticket missing its `rationale` field — the artifact is the only thing crossing
  the Stage boundary, so it must carry the *why* (vision.md → *Stage Isolation*).
  The driver re-dispatches the worker and ultimately stops; it never advances on
  an artifact that drops its reasoning.
- **Malformed worker output stops the Stage, after retries.** Any worker artifact
  that fails its persistence validator is re-dispatched up to a few attempts;
  if it never validates the driver stops the Stage and changes nothing — no
  silent advance.
- **Every Plan ticket is a vertical slice under 300 LoC.** That sizing keeps
  each ticket inside an implementer LLM's window — the Planner worker must not
  emit horizontal, layer-only tickets or ones that blow past the limit.
- **The Plan Review reviewer is independent by construction.** The driver puts
  only `plan.json` on the reviewer worker's path list — never `prd.md` or
  `validated-plan.md` — so the session that planned the work cannot also grade it
  (vision.md → *Plan Review*), the same way a research worker never sees the PRD.
- **A failed verdict must name its objections.** `review-save` refuses a
  `passed:false` verdict with an empty `issues` list and changes nothing — a
  failing review has to say *what* failed so Plan can revise.
- **Plan Review escalates after three rounds, it does not loop forever.**
  `planReviewRound` persists across the loop-back to Plan; the third failure
  parks the card at the awaiting-human gate (stage stays `plan-review`) for the
  captain to override or redirect, rather than bouncing Plan again.
- **Schedule is mechanical — don't reason over it.** The wave grouping, the
  infrastructure-ticket isolation, and the sub-issue creation are all
  deterministic; never spawn an LLM at Schedule time to "decide" the waves or to
  classify a ticket as infrastructure. The infrastructure call is made UPSTREAM,
  by the Plan worker declaring `establishesSharedInfrastructure` and Plan Review
  auditing it. Just run `schedule` and report. A canonical `approved-plan.json` is
  acyclic (deps were validated at `plan-save`), so a reported cycle is a
  planning bug to surface, not something Schedule can retry away.
- **Schedule degrades gracefully without gh.** If `gh` is missing or a create
  fails, the waves are still grouped and `waves.json` is still written (with
  `"issue": null` for the un-opened tickets) and the stage still advances; you
  get a warning to open the sub-issues by hand.
- **Implement's honesty is enforced by the harness, not by trust.** S133: the
  unified worker's work is proven post-hoc by deterministic gates in `run.sh`
  (see *The Implement stage* above): **result v2 validation**, the
  **declared-edits guard** (an undeclared test edit voids the session — a test
  may only change when the ticket declares it with a reason), the **quality
  floor**, and the **flip-flop gate** (green-on-tip + red-on-parent; test
  command from `testCommand`/`$LCARS_TEST_CMD`). A worker that games the
  contract trips one of these and the session bounces with the verdict — it
  never silently advances.
- **Implement processes waves strictly in order.** `impl-status` never reveals a
  later wave while an earlier one has an open ticket, and `impl-advance` refuses
  to reach Verify until *every* ticket in *every* wave is green — so a half-built
  Mission can't slip forward. Build all of the current wave before looping back.
- **A ticket flags the human at the session cap.** After `LCARS_WORKER_TRIES`
  (default 3) gate-rejected sessions, `implement-ticket` parks the Mission at
  the awaiting-human gate with the last gate verdict quoted (stage stays
  `implement`, `lcars:awaiting-human` overlays the card). Don't keep re-running
  a flagged ticket — wait for `lcars respond`.
- **Worker signal crashes are not transient CLI misses.** The adapter's raw
  exit status names signals such as SIGILL, SIGSEGV, SIGABRT and SIGKILL;
  timeout/watchdog stops and interrupt/termination cancellation are not counted
  as crashes. Each ticket records signal/engine/executable-content counts in
  `tickets/<id>/worker-crashes.json` across drives. The first crash gets one
  retry within the ordinary session budget; the second identical crash uses the
  existing awaiting-human ticket gate. Re-driving that binary hires no further
  workers, including context generation. Status and the driver name the engine,
  signal and count rather than blaming the code. Repair the executable or select
  a different worker binary before answering; unchanged binaries keep their cap
  even after a human answer. Executable identity is a local SHA-256 of the
  resolved CLI file, not a paid version probe. Switching back to previous
  executable contents retains their historical counts.
  An invalid persisted count is conservatively capped at two rather than
  granting more retries; an unreadable or malformed ledger refuses the drive.
  Missing, empty or nonnumeric recorded exit status stops as
  `unknown-worker-status`, with an instruction to inspect adapter status
  recording. It is neither evidence of a signal crash nor a transient miss.
  Normal-exit empty output retains its existing classification and message.
- **Implement commits each green ticket to the Mission's branch.** The files
  the unified worker produces are committed to `lcars/<id>` (recorded
  by `lcars file`) the moment a ticket goes green, so the eventual PR has
  content. The commit is best-effort and jq-free: no branch on file, no file
  changes, or a git failure just leaves a warning — the saved result still
  stands. Don't hand-commit the Implementer's output elsewhere; let
  `impl-save-result` do it onto the branch.
  Newly produced ignored files get a loud warning naming the path and Git's
  matching rule (including its source file), with guidance to move the work
  product to a non-ignored path or review the rule and commit it by hand.
  LCARS does not force-add these files or change ignore rules; legitimate
  tracked changes still commit. Harness scratch remains silent, even when
  ignored; non-scratch output ignored by `.git/info/exclude` is still reported.
  The before-ticket snapshot includes ignored paths so older files are not
  misreported as new output. A genuine no-op keeps the existing no-changes note.
- **Verify is a human gate — `lcars run` never advances it.** `verify-summary`
  is read-only; the Mission only leaves Verify when the captain runs
  `lcars approve` (→ `done`) or `lcars feedback` (→ `research`). Don't try to ship
  or bounce a Mission from inside `lcars run`.
- **Send-back advances headlessly from Research.** The PRD already contains the
  correction; the presence of `feedback.md` does not require another interview.

## Implementation

`run.sh` next to this file holds three layers. The **auto-advance driver**
(`drive`, with `--step`) is a thin, token-free loop: it reads `state.json`,
sequences the Stage drivers below, halts at a human gate, prints the
stage-by-stage summary, and fires the notify hook. It does **no** Stage
reasoning and **no** model work — it never becomes the one session that thinks
about every Stage. **Stage drivers** spawn the cold workers and persist their
output: `research`, `validate`, `plan`, `plan-review`, `implement` (the whole
wave loop), `implement-ticket` (one ticket). **Persistence subcommands** (which
the drivers reuse, and which the test suite drives directly) do the mechanical,
jq-free recording: `gate`, `save`, `validate-pause`, `validate-advance`,
`plan-save`, `review-save`, `schedule`, `impl-save-result`,
`impl-status`, `impl-advance`, `verify-summary`. Each headless Stage's worker
prompt is a template under `skills/lcars-run/stages/<role>.md`; `run.sh`
assembles the final prompt from the template plus the artifact *paths* and spawns
it via `$LCARS_WORKER_BIN` (default `claude`) with the Stage's restricted tool
set. The walk-away ping is the bundled `notify.sh` (`$LCARS_NOTIFY`), fired by
the driver only at a human gate.

The Verify gate's two outcomes are separate skills — `lcars-approve` and
`lcars-feedback` — each with its own script and test suite. Behaviour is covered
by `tests/lcars-run.test.sh` (run with `bash tests/run.sh`); its stage-isolation
section stubs `$LCARS_WORKER_BIN`, and its auto-advance section stubs both that
and `$LCARS_NOTIFY`, so the spawn/assemble/validate/persist/notify plumbing runs
token-free with no real pings. The skill source lives in `skills/lcars-run/` and
is symlinked into `~/.claude/skills/` by `./install.sh`; edit the repo copy, not
`~/.claude`. If you change `run.sh`, a stage template, or `notify.sh`, keep those
tests green.
