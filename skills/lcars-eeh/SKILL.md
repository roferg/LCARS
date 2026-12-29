---
name: lcars-eeh
description: >-
  Your LCARS ride-along buddy — the Emergency Engineering Hologram (EEH), a
  companion you keep with you in ANY repo while you use LCARS, useful from
  day one and at every point after. Run it anytime (it's read-only and safe)
  to get extra detail the normal surfaces don't show: where the LCARS source
  sits and its git state, whether the installed skills actually match that
  checkout, and a live snapshot of the current repo's Mission(s) — stage,
  status, and recent events. Use when the captain runs `lcars eeh`, asks for
  the engineering hologram / the EEH / his LCARS buddy, wants a closer look
  or more detail on what LCARS is doing, is keeping the ride-along buddy
  around while driving a Mission elsewhere, says "run it for me" / "drive
  this for me" / "the ECH" / "run while I sleep" / "continue" on an ECH run,
  or hits something that needs debugging or fixing in LCARS from another
  repo.
---

# lcars eeh

`lcars eeh` is the companion you **bring with you and keep running** while you
use LCARS in your other repos. It's not a break-glass tool — it's a ride-along
that's useful from the very first mission and stays useful as things evolve:

- **While everything's fine** — it rides shotgun. Run it whenever you want extra
  detail the normal surfaces (`lcars status`, the viewscreen) don't show: exactly
  where the LCARS source lives and what state it's in, whether the code you'd edit
  is the code that's running, and what each Mission is *actually* doing event by
  event. Pure situational awareness. It's **read-only and safe to run as often as
  you like.**
- **When something's off** — it escalates into the **orchestrator of one fix**:
  brief the captain, cut a `fix/<slug>` branch, spawn an implementor on TDD and a
  fresh tester, and land the cure under LCARS's own contract — the same loop a
  session runs (§ 2).

It works from anywhere because `install.sh` installs it globally into the install symlink farm your CLI uses (`~/.claude/skills/` for Claude Code, `~/.copilot/installed-plugins/_direct/lcars` for Copilot), and puts the `lcars-eeh` and `lcars-ech` commands on your PATH.

The orchestrator half spawns sub-agents and is run from Claude Code today; the ride-along brief and the ECH run from either CLI.

For a stuck Mission, use `lcars-ech retire <id> --reason "<why>"`, never an
ad-hoc move or deletion. It archives the Mission intact to the one write
location, `.git/lcars/archived-missions/`, records the reason and timestamp in
`retirement.json`, and releases that Mission's chunk ownership without releasing
its seat's other work. Stop live work first. `lcars-ech retire --list` enumerates
that location **and** legacy `.git/lcars/missions-archived/` records. It does not
delete branches, close issues/PRs, merge, or decide how to re-file the work.

Before moving anything, retirement refuses with **every** matching
`autopilot.json` binding and its exact
`lcars-ech record --clear-reference <key> <expected-mission-id>` command.
This covers milestone ids, keyed drivers/units/live checks/validations,
delegates' mission and unit fields, questions and pending. Clearing checks the
expected id, preserves the rest of the job and never edits a grant or seat
status. Close a delegate with `delegate close <id>` before clearing its bindings.
Retry retirement after clearing the whole list; no archive restoration or job
reset is needed. An occupied archive path is preserved: retirement announces a
new timestamped path instead, with its own exclusively created `retirement.json`.
Filing reserves sequence numbers from both live Missions and archives.

`lcars-ech landing` names unreadable or incomplete Mission state as
`stage=UNKNOWN` without hiding healthy queue entries. Only this job's waiting
or UNKNOWN Missions cause exit 2; foreign stranded work is reported without
blocking or granting authority. An archive with `retirement.json` is settled,
not UNKNOWN. Inspect or escalate this job's unreadable state; it is not
permission to land.

`lcars-ech survey` renders one model-free global assessment from recorded state:
this work order and its ordered plan first, including what it will deliberately
leave alone and why, then this job's unfinished Missions, BROKEN records and
open questions. Completed foreign Missions, retirements and orphan drivers and
branches are counts by default. `lcars-ech survey --details` expands the full
MINE / SOMEONE ELSE'S / SETTLED (retired) / BROKEN inventory, retirement reasons,
drivers (with relative exit ages) and branch commit counts; records are unchanged.
Survey and `next` share scoped-descendant membership, including through retired
ancestors; a retired parent does not release its live children. Preflight's
seventh question presents that assessment and asks for one yes. Record it with
`answered <id> yes`; the existing question ledger remembers the decision, so
later preflights do not ask again. No terminal means STOP, not assumed consent.
Other jobs' Missions are never adopted or modified.
BROKEN references remain findings in the survey, progress beat and
`supervise status`; they never crash progress measurement or prevent `record`
and `answered` from repairing the job. A recorded retirement remains settled,
while an archive without `retirement.json` remains BROKEN.

### Explicit migration of pre-ceiling-policy bindings

If a current work order declares `ceiling_policy` but its older Mission
bindings do not, normal gates still refuse with "Mission belongs to a different
work order; no permission inherited". Neither driving nor repair silently
adopts the permission. Stop the job's drivers before migrating.

Run `lcars-ech migrate-bindings --field ceiling_policy` to preview the field,
the order's declared value, and every existing scoped binding it would touch
(including descendants). After reviewing that list, explicitly invoke
`lcars-ech migrate-bindings --field ceiling_policy --apply --by "<operator>"`.
This is a main-seat/operator command, not a delegated seat's repair.

Only an **absent** `ceiling_policy` may be filled. Every other grant field,
including the id, must match the current live order exactly. Existing choices
(even null or malformed ones), undeclared values, expired orders and other
fields are refused; this command neither mints a grant nor edits the order.
Unbound and out-of-scope Missions are not adopted.

The append-only `.git/lcars/decisions.jsonl` records the operator, timestamp,
work-order id, field, binding paths and full old/new grants as durable migration
intent **before** binding writes. Each binding is replaced atomically. An I/O
interruption may leave a partially applied migration; retry the same explicit
command to finish its remaining bindings without duplicating that intent.
An already completed migration changes and records nothing. A busy order
refuses without stealing its writer lock; damaged ledgers must be restored
before applying.

The brief opens by announcing itself as the Emergency Engineering Hologram.
`LCARS_EEH_QUIET=1` turns that one line off (and `LCARS_ECH_QUIET=1` does the
same for the ECH's); every other value, including `0`, leaves it on.

### Counted probe receipts

Run `lcars-eeh probe <receipt.json>` to check a probe's measured coverage.
Omitting the receipt is a usage error (exit 2). With no subcommand,
`lcars-eeh` prints the diagnostic brief; an unknown subcommand is a usage error
(exit 2), never a brief.
The JSON object must declare non-negative integer `examined` and `failed`,
and positive integer `expected`; booleans are not counts. `failed` cannot
exceed `examined`. Count actual records exercised and successful seeds, not
just containers; verify seed writes before probing.

It prints the outcome and all three counts. Only complete coverage with no
failures is `PASS` (exit 0). Zero examined is `EMPTY`; incomplete coverage,
failures, invalid data, or missing counts exit 2, never a successful probe.
For example, `{"examined":0,"expected":31,"failed":0}` prints
`EMPTY examined=0 expected=31 failed=0`.

No control proves a live model obeys a written rule: a rule with a recorded
64-minute cost was broken anyway. Wording is the weakest control; this command
validates declared measurements, not their truth. A producer can still lie
about what it examined. Use the existing standup's named wait clock to expose
the ECH's own attention bottleneck, not another written promise to avoid it.

## Unattended Copilot setup: no blanket trust is required

**An unattended EEH or ECH run does not require `COPILOT_ALLOW_ALL=true`, and
nothing here asks you — or the run — to arrange blanket trust.** Preflight
reports whatever the environment happens to carry and proceeds either way. If
your environment already carries the variable it is honoured; if it does not,
start the run anyway.

**Measured 2026-10-16:** a seat running the real pipeline stripped the variable
from every child call it made (`env -u COPILOT_ALLOW_ALL`, 21 times) and the
build still completed and merged. Blanket trust is not load-bearing for the
work. Requiring it, by contrast, broke three seat models before they began: one
refused on policy rather than rely on it, and another was blocked by its own
safety classifier for being instructed to self-grant that authority and to
launch a fully-trusted agent. A prerequisite that stops the engines meant to
satisfy it is the fault, not the fix.

**What the variable actually does, for the record.** `--allow-all-tools`
auto-approves tools; it does not trust the working directory.
`COPILOT_ALLOW_ALL=true` additionally trusts that directory, and only that exact
string does — `1`, `yes`, `on` and `y` auto-approve tools like the flag.
**Trust is executable configuration, not just permission to read files:**
trusting a directory also loads its skills, plugins, MCP servers and hooks,
**including hooks that run shell commands.** That is a decision for the person
who owns the environment to make, in a repository whose provenance they control,
before any run starts — never something a run grants itself, and never
appropriate in a repository of unknown provenance.

**Measured 2026-10-13, and still true:** with `--allow-all-tools` set and the
directory untrusted, one EEH round was refused on every command, including
read-only commands, with
`Permission denied because no interactive user response was available.` Four
rounds had worked before the fifth failed without warning, and from outside a
blocked run and a healthy idle run look identical. So if commands start coming
back refused, that is the shape of it — stop and say so rather than retrying;
it is not something the run can fix from the inside.

## When to use

The Mission snapshot hides `⏸ paused` for a recorded `done` Stage, without
changing recorded state or awaiting-human indicators.

The sentences below were part of this skill's frontmatter `description:` until
S276 moved them here. GitHub Copilot's CLI caps a skill description at 1024
characters and refused to load this skill over it; the description now keeps
the identity, the command forms and the `Use when…` trigger phrases that both
CLIs match on, and the detail it could not hold is relocated here verbatim.
Nothing was deleted.

It rides shotgun while everything's going fine (situational awareness, "what's
actually happening under the hood"), and escalates naturally into a live-debug
partner the moment something's off — diagnosing and fixing the LCARS source
under LCARS's own build contract (author in skills/, TDD, ./install.sh, fast
scoped tests).

It also has an ECH mode: say "run it for me <spec>" and it runs LCARS
FOR you — one alignment round, then it files, drives, verifies and lands each
milestone through LCARS's own verbs, keeping durable state in
.git/lcars/autopilot.json and contacting you only for a product call, a scope
change, a standing-rule conflict, or an LCARS bug with no workaround (see
HOLOGRAM-COMMAND-MODE.md).

## 1. Run the diagnostic collector and show it verbatim

```bash
lcars-eeh
```

If LCARS lives somewhere non-standard (auto-resolve through the install symlink
should normally find it), pass it explicitly:

```bash
LCARS_REPO=~/Projects/LCARS lcars-eeh
```

`install.sh` puts `lcars-eeh` in `~/.local/bin`, which is **not** on the PATH
by default on macOS — if the shell answers `command not found`, either add that
directory to PATH (`install.sh` prints the line) or run the script by its
absolute path in the LCARS checkout: `bash <lcars>/skills/lcars-eeh/eeh.sh`.

The brief reports, in order:
- **LCARS REPO** — where the source lives + its branch / HEAD / dirty state / recent
  commits. This is the code you can read and (when needed) fix.
- **INSTALL SYNC** — whether the installed skills point at *that* checkout, asked
  of BOTH farms (Claude Code's per-skill links and Copilot's plugin link); a farm
  whose CLI is not installed reads "nothing to check". Worth a
  glance every time: if it says **STALE**, you've been editing one clone while a
  different one runs — surface it and offer to run `./install.sh`. (Even when all
  is well, this is the answer to "am I looking at the right code?")
- **CURRENT REPO** — the Mission(s) in *this* repo: config (`testCommand`,
  `worktreeSetupCommand`, model, engine), each mission's stage + paused /
  awaiting-human status, and the **last events**. In the healthy case this is your
  extra-detail view; when something breaks it's the breadcrumb (e.g.
  `vitest: not found`, `worktree_provision_failed`) you start the debug from.

After showing the brief, give the captain a short read of it — what's notable,
what each mission is doing, anything worth watching — even if nothing's wrong.
That ride-along read is the point in the healthy case.

## 2. When it's time to fix — run it as an orchestrated session

A fix to LCARS is run the **same way a session is run**: you become the
**orchestrator**, and you write **no production code yourself**. The rules are in
ONE file, shared with `run-session` and `night-watch` so the three cannot drift:

```bash
lcars-eeh docs orchestration          # prints ORCHESTRATION.md — the rules file
lcars-eeh docs --path orchestration   # just its path, to open it yourself
```

**Read it now, before anything else.** It is the source; everything below is the
EEH-shaped wrapper around it. Where the two appear to disagree, that file wins.

`$REPO` below is the **LCARS REPO** the brief reported — the checkout the install
symlinks actually point at. That is where the fix lands, always: never a second
clone, never an install farm.

### a. BRIEF FIRST, then wait for the go

Before touching anything, give the captain a short briefing in plain English —
the same shape `run-session` uses for a session, but for one defect:

1. **The breadcrumb** — the failing event(s) from the CURRENT REPO section, or
   what the captain flagged, quoted.
2. **The suspected seam** — `file:line` in `$REPO`, having *read* it. Read before
   you theorize.
3. **The proof surface for THIS fix** — what must be real to prove it, and what a
   fake there could not see. Usually: re-collect the brief
   (`bash $REPO/skills/lcars-eeh/eeh.sh`) or re-drive the failing verb against
   the repo that produced the breadcrumb. Apply ORCHESTRATION.md § Pre-flight's
   proof-surface check: **if the fix changes a layer its harness fakes, say so and
   do not start.**
4. **The cost** — sub-agent tokens, and **worker spend zero** unless the defect
   lives inside a worker path. If it does, **RECOMMEND the live leg and ask** —
   never spend it silently, never skip it silently (ORCHESTRATION.md
   § Guardrails).
5. **The branch** — `fix/<slug>`, cut from `main`.

Then **ask and wait**. "y / fix it" proceeds; anything else is feedback.

### b. PRE-FLIGHT — and the EEH's own refusal

Run ORCHESTRATION.md § Pre-flight (proof surface, infer-vs-record, PATH-shim
pinning for both CLIs, engine auth, **never the full suite**). Then the EEH's own
rule, because the captain is usually mid-round in that very checkout:

**`$REPO` must be clean and on `main`.** Check
`git -C "$REPO" status --porcelain` (empty) and
`git -C "$REPO" rev-parse --abbrev-ref HEAD` (`main`). If either fails, **REFUSE
and stop**, with exactly this sentence:

> LCARS at \<path\> is \<dirty|on \<branch\>\> — finish or stash that round first;
> the EEH will not stack a fix onto it.

A fix stacked onto someone's in-flight round is unreviewable and unshippable
separately. On a clean `main`:

```bash
git -C "$REPO" switch -c fix/<slug>
```

### c. THE LOOP — per ORCHESTRATION.md § The loop

Implementor sub-agent (TDD) → **fresh** tester at the proof surface → fix rounds
with the regression guard → **hard stop at three rounds** → teardown → commit →
readout. EEH-specific instructions for the sub-agents:

- **Implementor:** author only under `$REPO/skills/` and `$REPO/tests/` (never
  an install farm); failing `tests/<name>.test.sh` case FIRST; verify with the **fast
  scoped** `bash tests/<name>.test.sh` only — **not** `tests/lcars-run.test.sh`,
  **not** the full `tests/run.sh`; then `./install.sh` in `$REPO` so the fix is
  the code that actually runs.
- **Tester (fresh, never saw the implementor's reasoning):** from the foreign repo,
  re-collect the brief / re-drive the failing verb and judge from the outside —
  the breadcrumb must be gone and nothing else changed. It edits no source and no
  tests, and logs every artifact for teardown.
- **Mind the protected machinery.** Don't loosen a gate to make a stall go away,
  don't weaken the Implement proof gates (the fail-on-parent/pass-on-tip
  flip-flop, the declared test-edits contract, the quality floor) or the
  ≤3-sessions-then-park bound, and keep external CLIs env-injected/stubbable. An
  invariant touch is a **STOP and report**, not a judgement call.

### d. COMMIT, then READ OUT

Commit on `fix/<slug>` with the trailer from ORCHESTRATION.md § Build contract
(`Co-Authored-By:` for the model that wrote it, plus the `Claude-Session:` line
when the harness gives one). **No PR.** Then read out in chat per
ORCHESTRATION.md § Readout — unit + tester verdict, rounds with the
own/inherited/fix-loop split, **both** costs, what the proof was blind to,
ledgered items — and add one line:

> ship it with `ship-it` when you are ready.

## 3. When you want it run FOR you — the ECH

The third thing the EEH does is **run LCARS for the captain while he is away**.

**Trigger phrases** (any of these, with or without a spec):

> "run it for me", "run it for me &lt;spec&gt;", "drive this for me", "the ECH",
> "take this and build it", "run while I sleep", "keep going and wake me if you
> need me", "continue" (resuming an ECH run)

**What happens.** You become the orchestrator of his *build* (not of a fix):
**ONE** round of 3–5 questions, then you file, drive, verify and land each
milestone in scope, and he hears from you only for a product call, a scope
change, a standing-rule conflict, or an LCARS bug with no workaround.

**The full playbook is ONE file** — read it before you ask him anything:

```bash
lcars-eeh docs ech              # prints HOLOGRAM-COMMAND-MODE.md — the full playbook
```

**Or read only the moment you are at.** The playbook is 1,512 lines, most of them
the REASON behind a rule — which is why none of them is ever cut. It is instead
readable in parts, split by READER AND MOMENT, and the parts in this order ARE
the whole file, byte for byte:

```bash
lcars-eeh docs ech-preflight    # before you start: the grants, the command shape, the state
lcars-eeh docs ech-intake       # the alignment round, the captain-only steps, filing a milestone
lcars-eeh docs ech-drive        # driving it backgrounded, with a waiter
lcars-eeh docs ech-verify       # the Verify gate and the merge policy
lcars-eeh docs ech-land         # approving, and the hygiene that follows
lcars-eeh docs ech-wait         # waiting, two missions at a time, the heartbeat
lcars-eeh docs ech-report       # the interrupt budget and the wrap-up
```

Read the part for the moment you are at, not the file. `lcars-ech next` names the
heading, and `lcars-eeh docs` lists the parts.

The token-free driver that sequences it (and spends nothing) sits beside it:

```bash
lcars-ech next      # the ONE next step
lcars-ech status    # the one screen
lcars-ech playbook  # action → HOLOGRAM-COMMAND-MODE.md heading
lcars-ech grant reapprove --mission <id> --once  # only on the captain's actual grant
```

`status` prints any work-order authority refusal before the board, using the
same diagnostic and remedy as the action verbs. It still prints the board and
exits 0: reading the run is not an action that can be refused. A valid work
order adds no output.

### The first 20 minutes

`init` stamps minted permission with `workOrder.schema: lcars-work-order-v1`.
The marker is diagnostic, not an additional permission gate: an otherwise valid
markerless record keeps its authority. A pre-authority record without an `id`
still refuses; this is not a missing grant, and the refusal does not change or
lose the saved record. Repair missing or malformed permission using the captain's
own saved `lcars brief` answers as `<record>`:
`lcars-ech init --repair-work-order --work-order <record>`.
This mints a fresh id and schema with the supplied record's explicit
`merge_policy: merge|wait` and `ceiling_policy: ask|park`, replacing only
`workOrder`. `replan` is refused: no per-ticket re-plan command exists.
Every other byte of the job record is preserved, including Mission history,
tiers, questions, decisions
and delegate records. It prints the new permission and what was preserved,
requires an existing job and the supplied record, and refuses an already valid
or expired grant. It needs no `--spec` and does not run setup/preflight.
Mission bindings and every other authority gate remain unchanged.

For a genuinely new job only, use
`lcars-ech init --spec <spec> --work-order <record> --force`.
That resets the entire job record; take a backup first.

1. Run § 1's collector and read the brief — where LCARS lives, whether the
   install is in sync, what is already in this repo.
2. **Repeat the ask back** in plain terms and get it confirmed before acting.
3. Read the spec, then check what the harness can do (engine flags, the
   holodeck, Number One) **before** asking, so no question is wasted.
4. **One batch of 3–5 questions**, each with a recommended option: scope, live
   targets, where it deploys, what to do if LCARS itself breaks — plus the
   captain-only steps (tokens, secrets, SSO, renames) and the
   pre-authorisations. HOLOGRAM-COMMAND-MODE.md §§ 1–2 has the exact list.
5. `lcars-ech init --spec … --scope … --work-order <record>`, using the
   captain's saved permission with explicit `merge_policy: merge|wait` and
   `ceiling_policy: ask|park`. Neither is inherited from another order.
   A usable work order is required: every later command checks this permission.
   Missing or unusable permission refuses before creating or resetting the job,
   even with `--force`; `--repair-work-order` is only for a damaged existing
   record. Record every answer, then
   `lcars-ech heartbeat install`. **If that refuses (exit 11), carry on without
   it** — the heartbeat is optional and its message says so; you lose only the
   automatic stalled-driver check, which `lcars-ech stalled` does by hand.
   **Durable state is `.git/lcars/autopilot.json`, never the transcript** —
   after a context compaction, re-read it first.

`heartbeat install` returning **11 means the crontab heartbeat was NOT
installed**. The command starts the timerless watcher instead and prints
`FALLBACK`; inspect `lcars-ech watch status`. On macOS a crontab write may need
Full Disk Access for the writing terminal/process. A refusal or timeout is not
installation success; there is no need to manufacture CPU load to diagnose it.

**Real installs need no clock permit.** `lcars-ech init` installs its heartbeat
and opens the run without an environment-variable ceremony. The same default
applies to `heartbeat install` and removal, including the crontab fallback.

**Tests declare themselves, rather than being guessed.** The shared
`tests/lib/clock_harness.py` bootstrap sets `LCARS_CLOCK_SUITE_ACTIVE=1` and
supplies `LCARS_LAUNCHAGENTS_DIR`, `LCARS_LAUNCHCTL_BIN` and
`LCARS_CRONTAB_BIN` backed only by disposable files. Every clock-capable suite
must enter it through the shell bootstrap or Python `setUpModule`; the
clock-harness suite mechanically audits those entry points. This is a recorded
test-harness contract, not detection from a path name, runner or temp directory.
The installed product never sets this test marker.

With that marker, clock writes/removals refuse user LaunchAgents, real
`launchctl` (even for a redirected plist) and real crontab. The legacy real-clock
permit cannot override test isolation. A refusal names the destination and
sandbox variables, returns nonzero, and does not fall back or start a watcher;
`init` opens no run. The independent read-only `tests/lib/clock_safety.py`
snapshots clocks before and after the suite; redirected guard homes/binaries
allow its planted-agent and planted-crontab controls to run without inspecting
the user's clocks.

**Standups waiting on you.** A driver cannot call your artifact tool — it is a
tool inside your turn, not a binary — so a standup it cannot publish is kept
and queued. `stalled` prints `PUBLISH QUEUE: N standups waiting …` and `status`
prints `standup publish queue: N waiting` once anything has queued. Drain it:
`lcars-ech publish-queue` lists the files; publish each with your own tool, then
`lcars-ech publish-queue record <id> <url>`. Recording twice is a no-op. If your
publisher refused, say so with `lcars-ech publish-queue fail <id> "<reason>"` —
the row stays outstanding, keeps its age and keeps alarming; going quiet is the
one thing it must not do.

**The report is due before you take new work.** `lcars-ech next` puts
`report-due` in the plan **ahead of every `drive`, `verify-gate`, `file` and
`land`** whenever this run owes a report — an unsent row in the queue, or a
required published standup past its cadence. It is a one-to-three-minute turn:
publish, record, and pick the work back up.

It is **not always the `NEXT:` line**. The chat progress beat is emitted above it
and is essentially always due on a long unattended run, so `NEXT:` usually reads
`progress-beat` and the report is plan item 2 — both are reporting turns you owe,
and neither is work. **Read `next --all`**, not only line 1.

`report-due` in the plan is **the channel this rests on**: it is the one surface
an agent must consult to find its next move. The heartbeat's
`UNSENT STANDUPS OVERDUE:` line is a better *sentence* than the bare count it
replaced, but it is the same stdout-and-notify channel F14 already proved nobody
acts on — treat it as corroboration, never as the thing that gets the report out.

One run publishes ONE report, updated in place; the listing names which, a
different URL for the same run is refused, and so is a URL already recorded
against a **different** run.
**Required undeliverable reports refuse at init.** LCARS ships no callable
artifact publisher, on either engine; an in-turn Claude tool is not an
executable. Use `report.destination=file` for a local required report. Optional
handoffs remain queued, and a publisher that becomes callable is retried by the
heartbeat. New runs archive previous-run queue entries, with their reasons,
under `standups/publish-queue-archive/`; init names the count and exact file.
`publish-queue list` keeps each run under its own scope heading.
Both `status` and `publish-queue list` show the current run's scope, report
destination, publication state and recorded URL from `standups/destinations.json`.
An empty queue still shows that report; a run without a recorded URL says
`not published yet`, never borrowing an earlier run's URL.

**Cadence chat is an obligation, not a notification.** In an active run,
`stalled` also composes the standard five-field, phone-bounded progress beat on
every recorded cadence, including unchanged ticks. The main orchestrator pastes
each block from `lcars-ech progress-beat` into chat, then records
`lcars-ech progress-beat delivered <id>` after pasting. Due beats remain visible
to `next` and the reporting-obligation check until that receipt; tool/log output
is not delivery. See **HOLOGRAM-COMMAND-MODE.md § 8** for the standing duty and
the five gate alarms. The beat itself never fires a phone push or contains a
report link. Alarms read recorded state and live process witnesses, not
`heartbeat.log`; a driverless Mission has a configurable 600-second
filing/stage grace (`LCARS_ECH_DRIVER_GRACE`).

The legacy exception summary keeps its existing stdout report and exit status 0.
An active run also raises unruled BLOCKED and idle/human-gate conditions through
`write_pending`; these use its existing question ledger and one gate notify,
not the legacy summary's tracking file. Clock/alarm errors remain explicit and
nonzero without suppressing a composable cadence beat.
When Missions need attention it also sends **one concise summary** through
`LCARS_NOTIFY` (the same hook/configuration as `lcars run`), not one ping per
Mission. The existing Mission-count footer comes first. Subsequent pings name
newly changed, non-selected Missions before the most urgent Mission's current
Stage, oldest known witness timestamp and elapsed age, and its report headline,
extra witness (if any), and cure.
Urgency is FAILED attempt first, then interrupted dead-lock, then unclaimed
exited driver; ties use the oldest known witness, then Mission ID. ISO timestamps
with time zones and epoch seconds are supported. Missing/unreadable timestamps
mean unknown age; future timestamps also have unknown elapsed age.
The ping does not repeat every Mission or the delegate diagnostics; those stay
in the full log. The body is bounded to **1,024 UTF-8 bytes**, with a visible
middle truncation when necessary; the count and selected Mission's complete
cure survive. If a custom command makes the count and cure alone exceed that
bound, delivery fails explicitly rather than sending a cut command.
Its structured Mission witnesses, not the changing age or report clock,
including the consecutive failed-drive counter, are remembered in
`.git/lcars/autopilot/stalled-notifications.json`, along with the last delivered
bounded body. A new or changed stall alerts immediately when its delivered
content changes; irrelevant ledger corrections and detail hidden by truncation
do not repeat the same alert. At the failed-drive cap the notification explains
that retries are blocked and names the captain-question/reset action.
An unchanged set is quiet for **24 hours**.
A summary resets that quiet period for all currently stalled Missions, including
those not selected for its body. Recovery removes
the recovered entries without a ping, so the same Mission can alert if it stalls
again. With no stalled Missions there is no legacy summary ping. Delegate
diagnostics remain in the report; an unruled BLOCKED beat in an active run now
raises its own idempotent captain gate.
Delivery/tracking errors are explicit on stderr without suppressing the report
or changing its exit status. A failed hook is retried on the next heartbeat.

`lcars-ech record delegates.*` is deliberately refused, including `.pid` and
`.log`. A seat's lifecycle record and its `OPEN` marker have one writer:
`delegate` / `delegate close`. There is currently **no supported per-seat
pid/log metadata setter**. Keep the process/log evidence in the run's own
artifact and refer to it in the seat's `beat`; do not use a broad record edit
to bypass lifecycle ownership. This is a documented limitation, not a claim
that runtime metadata is now writable.

Then loop on `lcars-ech next` and follow the heading it names.

**A grant acts, and is ledgered.** A recorded, scoped `reapprove` grant lets
`land` give that exact LCARS sign-off without re-asking, after the hologram's
own live-check pass. It never permits a hand-rolled merge or bypasses a refusal.
Preflight asks once whether Number One should be ON (recommended, with the
run's engine); with nobody there it proceeds on ON without waiting. This does
not change the OFF default in `lcars init`.

**A `wait` is never the end of the loop.** `next` prints the wait's LIMIT
(30 min), how to RE-CHECK, and what to do when the limit passes.
`lcars-ech await` blocks on the recorded driver processes and exits 124 at its
bound.
Four seat models in three families died sitting on an unbounded wait — when the
limit passes, run `lcars-ech stalled` and act, or raise it with `lcars-ech ask`.
HOLOGRAM-COMMAND-MODE.md § 8 has all three.

**It never edits LCARS.** An LCARS bug is ledgered and worked around with
another verb, or it becomes a question for the captain. If he wants LCARS
*fixed*, that is § 2 above.

## What this skill is NOT

It does **not** write product code and it never merges by hand. It is three
things: the **read-only collector** of §1, the **orchestrator of one fix** in
§2 — which spawns sub-agents and commits to a `fix/<slug>` branch, but never
opens a PR and never merges — and the **ECH** of §3, which drives the
captain's build through LCARS's own verbs and stops at every gate LCARS refuses.
To board a Mission by hand use `lcars` / `lcars run` / `lcars viewscreen`; to
land a fix use `ship-it`.
