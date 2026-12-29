---
name: lcars-standup
description: >-
  Render a local standup for a repository run or one LCARS Mission directly
  from recorded state. Use when the captain runs lcars standup.
---

# lcars standup

For the captain's run-wide report, use the on-PATH command `./install.sh` put
there (S444 — it is the same `lcars-standup` launcher a headless driver with no
assistant in the loop calls too, wired at this skill's own bundled script):

```bash
lcars-standup --run
```

For the existing per-Mission report, select its directory ID:

```bash
lcars-standup --mission <id>
```

Without the launcher on `PATH` (or from this repo's own working tree), the
bundled script still works directly:

```bash
bash skills/lcars-standup/standup.sh --run
```

Report the printed file path and, when present, the published URL verbatim.
Do not write, summarize, or embellish the standup yourself. Every figure comes
from the record. Collection and rendering use no model or network; only the
optional publishing hop contacts a destination.

The command collects `standup.json` first, then renders it through
`template.html` to `index.html`. Both live in
`.git/lcars/standups/<utc-timestamp>/`; `latest` points at the completed
snapshot. Nothing is added to the target working tree.

Run reports name the recorded `run:<startedAt>` identity, run start, report
number and work-order `fields.slice` on the page. A missing goal is stated
explicitly. Report numbering and predecessor links stay within the same run;
the totals still cover all repository Mission directories, not only that run's
owned work. Mission reports show the recorded title alongside the directory ID.

When engine declarations or spawn observations exist, the publication hop adds
an Engine split panel and saves its source text as `engine-report.txt` beside
the page. It uses the same recorded observations as `lcars-ech status`, naming
declared/observed mismatches as `ENGINE CONTRADICTION`. This is publication
evidence, separate from `standup.json`; the collector, figures, and standalone
`--render` path are unchanged.

## Caller and destination

The existing repo heartbeat calls `stalled`, which renders and publishes a
standup when the run's recorded `cadence` is due (default: 2 hours). It uses
the same single tagged crontab line: hourly at :17 by default, or more often
when the cadence requires it (30 minutes uses :17 and :47). There is no second
scheduler and no model in this path. Install the clock with
`lcars-ech heartbeat install` before `init`; a run cannot start without it.
The ECH's separate helper-liveness check remains every 30 minutes.

An overdue standup is itself a stall: the heartbeat names its overdue minutes
and `lcars standup --run` in both output and the notification. Concurrent or
repeated heartbeats do not render again inside the same cadence window.
The work order's `report.destination` owns the run's publishing target;
`report.required` makes publication a deliverable before the run can say done.
File publication updates `standups/run-<startedAt>/index.html`, a stable target
owned by that run. A later run gets a different target; `standups/latest` is
only the repository's convenience pointer. Viewscreens use the corresponding
`/standup/run-<startedAt>/index.html` route. Remote publishers reuse the identity
recorded under that run's scope, never a previous run's URL.
`lcars-ech status` and `lcars-ech publish-queue list` expose that scope's report
destination, publication state and recorded URL from `standups/destinations.json`,
even when nothing is queued. A run without a recorded URL says `not published yet`.

At `lcars-ech init`, a required report must have a publisher the unattended
heartbeat can call. An unavailable destination refuses before opening a run,
with its reason and cure. **LCARS ships no artifact publisher:** a Claude
artifact tool is a tool call, not `LCARS_ARTIFACT_BIN`. Required `artifact`
therefore refuses unless an executable publisher is configured, on either
engine. Choose `file` for a local report; `gist` remains an explicit,
outward-facing choice, never a default.

**A NON-REQUIRED `artifact` REPORT IS DOWNGRADED, NOT QUEUED INTO THE VOID.**
Because nothing unattended can publish an artifact, the destination works only
while a live orchestrator drains the queue. That orchestrator **registers
itself** — `lcars-ech publish-queue attend "<who>" [<pid>]`, cleared with
`publish-queue leave` — and that registration is a LEASE it must re-assert each
cadence, so a killed orchestrator stops counting and the `file` fallback returns
instead of a promise nobody checks silencing every report. With no live
registration, `init` records
`report.destination: file` plus `report.downgrade` (requested, effective,
reason), says so in its own summary, and every render reports to file with
`downgradedFrom` on its receipt and one loud line on stderr. `publish-queue
list` repeats it. An executable `LCARS_ARTIFACT_BIN` satisfies the check on its
own, with or without a drainer. This is the honest limit stated early, in place
of a queue that grew one unpublishable row every cadence for twenty hours.

**THE DOWNGRADE IS RECOVERABLE, AND EVERY SURFACE THAT REPORTS IT SAYS HOW.**
An unattended cadence rewrites `report.destination` to `file` for the rest of the
run, and a drainer registering afterwards does not lift that by itself. The cure
is two commands — `lcars-ech publish-queue attend "<who>" [<pid>]`, then
`lcars-ech record report.destination artifact` — and the second RETIRES the
`report.downgrade` record along with the substitution it described, so no surface
goes on reporting a downgrade that has stopped. A re-`init` is not the cure: it
discards the run. The lease a drainer takes is **twice the run's cadence**,
derived from the cadence itself, so a drainer re-asserting once per cadence is
never read as stale; `LCARS_DRAINER_LEASE_SECONDS` overrides it. A `required:
true` report is never downgraded at all — the contract stays, unmet, and
`publish-queue leave` on such a run says exactly that.

### Human attention clock

At every heartbeat, collect this same standup and inspect `rightNow.humanWaits`.
It reports the number of Missions examined and waiting, then names each waiting
Mission, the responsible role (`ECH / captain`), decision or landing reason,
start timestamp, elapsed seconds, and the 1800-second threshold. Scope is the
selected Mission and directly linked Missions in `--mission` mode; `--run`
examines all recorded Missions, just like its totals.

The shared state writer records `state.humanWaitStartedAt` as Unix seconds
**when entering** `awaitingHuman`, `prdPending`, or Verify for landing.
The gate and clock are published together; repeated writes do not restart the
clock. Clearing the wait clears its clock; a new wait gets a new start.
The clock also works on the writer's no-Python and audited operator paths.
`LCARS_WAIT_NOW` injects Unix seconds for deterministic clock drives without
overloading other verbs' ISO-valued `LCARS_NOW`.

The age is measured at `collectedAt`, not continuously in an open page.
At **30 minutes (1800 seconds), inclusive**, the snapshot and page still finish,
but the command prints a named `DELEGATE_OR_ESCALATE` alarm to stderr and exits
**2**. Assign an authorized seat now, or escalate to the captain; this never
grants permission to merge. Normal shorter waits exit zero without that alarm.
Thirty minutes matches the recorded idle-gap boundary and heartbeat, rather than
crying wolf on every ordinary decision. Verify/landing waits count so finished
Missions cannot disappear from the attention metric.

An initial pre-PRD Mission is parked in its creation write, so its recorded
timezone-qualified `created` timestamp supplies that wait's start when no
explicit wait clock exists. It never uses the first standup's observation time.
Other legacy/direct-created waits with no recorded start, invalid timestamps, and
future starts are **unknown**, never fabricated zeroes. They remain visible in
the page and print `RECORD_START_OR_ESCALATE` without an age-based exit alarm.
Do not stamp the collection time as if it were the historical start.

No control proves a live model obeys a written rule: a rule with a recorded
64-minute cost was broken anyway. The wording is the weakest control.
This metric and its nonzero alarm make waiting visible when collected. The repo
heartbeat schedules due collection, but neither mechanism summons a seat or
proves that an ECH will act.

### Publishing destination

`lcars init` asks for the destination once and records `config.json.standup`.
Change it with `lcars update --standup <off|file|gist|artifact|viewscreen>`,
used on its own:

- **file** is the default, including when nothing is configured. The local
  snapshot is always rendered before any publishing attempt.
- **off** refuses a collection call clearly, before creating any files, even
  when the ECH calls anyway.
- **gist** works on either engine through `LCARS_GH_BIN` (default `gh`).
  Creation tries `gh gist create --private`; versions without that flag use
  gh's documented secret-by-default creation, with privacy verified through
  the API. An existing gist must still be secret before an update is uploaded.
  Secret means unlisted, **not access-controlled**: anyone with its URL can
  read it. Do not choose this destination for sensitive records.
- **artifact** requires an executable publisher, `LCARS_ARTIFACT_BIN`, not a
  particular orchestrator engine. Claude, Copilot and unrecorded orchestrators
  use the same executable seam. An unset publisher or a failed publish keeps
  the file, says why, and **queues** it for a registered drainer (see *Publish
  queue*); with no LIVE drainer registered it downgrades to `file` and queues
  nothing. No URL is recorded for a failed attempt. At most ONE queued row per
  run is actionable: a newer render `supersede`s the older ones, which are not
  failures and do not alarm, and the survivor inherits the oldest row's
  `queuedAt` so the obligation never becomes young again. An existing backlog
  collapses the same way in one command, `publish-queue collapse`, through the
  same single retirement writer — and `publish-queue supersede <id>` by hand is
  **refused unless a newer render of that report is really queued**, because a
  row with nothing newer behind it is undelivered, not superseded.
- **viewscreen** reuses the already-running local daemon, at
  the run-owned route above (or `/standup/latest/index.html` without a run).
  The daemon records its address in
  `.git/lcars/viewscreen.json`; the publisher verifies it serves the current
  bytes. Start/restart the existing viewscreen from a normal terminal if it
  is unavailable. The standup never starts a server.

The render never branches on engine. A publishing failure never discards the
completed snapshot: stderr says why, and sibling `publish.json` records
`destination`, `status` (`published` or `file`), and the URL or reason.
Publishing configuration does not affect the explicit offline `--render` mode.

`standups/destinations.json` remembers one destination per publishing type for
the ECH run's recorded `autopilot.json.startedAt`, shared across its Missions.
Without an ECH run identity it remembers one per Mission. Subsequent invocations
update that identity, including after switching away and back; a failed update
does not create a replacement. The collector lock also serializes publishing.
This ledger and each snapshot's `publish.json` own the URL; there is no duplicate
`report.url` field in the run record.

### Snapshot retention

`config.json.standupRetention` is a positive integer, default **50**. After
publication, collection keeps the N newest collected snapshot directories plus
any snapshot referenced by a pending queue entry (including archived queues)
or a recorded destination URL. New destination records also name their current
snapshot explicitly. Failed renders with a collected `standup.json` also count.
Symlinks, directories without `standup.json`, queue archives, ledgers and
unrelated files are not deletion candidates. If publication references
cannot be read or the queue lock is busy, retention warns and does not prune
unverified snapshots.

`standups/latest-by-scope.json` records the latest snapshot per run and Mission.
Previous-snapshot lookup reads at most two candidates, not all historical
snapshots; a new run does not inherit the previous run's report history.
An older installation without this index starts a new baseline on its first
collection rather than scanning the old tree. Retention may remove old
unprotected history; it does not recursively pin every previous-snapshot link.

Gists are text-file destinations, not HTML hosting. The stable `index.html`
entry and named snapshot/archive HTML files can be downloaded together.
Pictures are already embedded in the rendered HTML; the upload copy rewrites
sibling HTML links without modifying the local snapshot.

### Artifact publisher contract

If an external integration supplies `LCARS_ARTIFACT_BIN`, it must name an
executable implementing the contract below. **No such executable is
included in LCARS**, and a host's in-turn artifact tool does not satisfy this
contract. It is called without a shell:

```text
<binary> create <absolute-or-cwd-relative-index.html>
<binary> update <recorded-id> <absolute-or-cwd-relative-index.html>
```

The executable publishes the page **and its sibling feed pages and img/**
without changing the local render. It prints a single non-empty HTTP(S) URL on
stdout and exits zero only after successfully publishing at that URL. The URL
becomes the stable identity for subsequent `update` calls. The existing JSON
response, `{"id":"stable-id","url":"https://..."}`, remains supported; updates
must return the same ID and URL. Diagnostics go to stderr. Nonzero exit,
timeout, empty or malformed output, or an identity change keeps the file and
queues the snapshot with the failure reason, without recording a successful
destination. A URL must have a host and contain no whitespace; reachability
and completed delivery are the executable's responsibility, not inferred from
its orchestrator engine. LCARS does not invoke a model or invent an artifact API.

### Publish queue

A host's in-turn artifact capability is not an executable on `PATH`; the standup
driver cannot invoke it directly. A configured executable can publish on either
engine. When no publisher is callable, or an artifact publish fails, the standup
writes its file exactly as before and records one pending
entry per snapshot in `.git/lcars/standups/publish-queue.json` — `id` (the
snapshot directory name), `standup` (its `index.html`), `mission`, `scope`,
`queuedAt`, `reason` — and the snapshot's `publish.json` names it in `queued`.
With no publisher configured, nothing outward is contacted; the driver
continues at once.
This is an optional/manual handoff, not a promise that an artifact publisher
will arrive later: `init` refuses a missing executable when `report.required`
is true.

On every new `init` (including `--force`), entries belonging to previous run
scopes are moved intact, reasons included, into a new JSON file under
`standups/publish-queue-archive/`. Init prints the entry count and exact archive
path. They are no longer in the active queue and cannot be inherited by the
new run. `publish-queue list` groups pending entries under separate scope
headings.

`lcars-ech status` and the heartbeat (`lcars-ech stalled`) say how many are
waiting. The orchestrator drains it:

```text
lcars-ech publish-queue                        # list outstanding entries
lcars-ech publish-queue record <id> <url>      # after publishing with its own tool
lcars-ech publish-queue fail <id> "<reason>"   # the publisher refused; still owed
```

### The lifecycle, and why a relay needs one

This queue is a **transactional outbox**, and the component that creates the
obligation cannot discharge it: cron renders and queues the standup, and only an
agent can publish an artifact, because that is a tool inside a turn and not an
executable. So every row carries an explicit state, and the run that owns it:

| state | meaning |
|---|---|
| `pending` | unsent; the relay still owes it |
| `published` | sent; `url` and `publishedAt` recorded |
| `failed` | the relay tried and could not. **Still outstanding** — it keeps its place, its `queuedAt`, its `attempts` and its `lastError`, and it keeps alarming. Failing a row never discharges it. |

`fail` exists so a relay whose publisher refused can say so instead of going
quiet; re-queueing a failed row returns it to `pending` **without** resetting
`queuedAt`, so a row that keeps failing cannot stay permanently young.

### Monitoring: an unsent row older than one cadence is an alarm

A queue nobody watches is how twenty hours of reports disappeared with the clock
running correctly throughout. The heartbeat's own line is therefore an **alarm**,
not a count, once any row for this run is older than one cadence:

```text
UNSENT STANDUPS OVERDUE: 2 of 5 queued standups are older than one 30 minutes
cadence (oldest: <id>, queued <when>, 94 minutes ago). Rendering a standup is
not delivering one. …
```

Below one cadence it stays the plain `PUBLISH QUEUE: N … waiting` count. The
obligation is **never** raised as a question for the captain: he cannot
discharge it, and a run-wide question would park every milestone besides.

**This heartbeat line is corroboration, not the fix.** It goes to cron's stdout
and a notify push — the same channel F14 already proved nobody acts on. What
actually gets the report out is `report-due` in `lcars-ech next`, ahead of every
`drive`, `verify-gate`, `file` and `land`: the one surface an agent must consult
to find its next move. The shift-worker rule, enforced rather than suggested.
(It is not always the `NEXT:` line — the chat progress beat sits above it — so
read `next --all`.)

### One report per run, updated in place

A run publishes **one** report and updates that same one every cadence; a report
whose URL moves is one the captain cannot keep open. `publish-queue list` names
it (`report for run:<id> (artifact): UPDATE IN PLACE <url>`), and recording a
*different* URL for the same run and destination is refused by name.

Recording marks the entry `published` with its `url` and `publishedAt`, and
rewrites that snapshot's `publish.json` to `published`, which satisfies a
required-report obligation. Recording the same URL again is a no-op; a
different URL for a published entry is refused, so a standup is never
published twice. The heartbeat never duplicates an entry for a queued
snapshot. If its existing executable publisher becomes reachable, the heartbeat
publishes that snapshot directly and records the queued entry as published.

The queue lock (`standups/.publish-queue.lock`) is **never waited on**: the
standup tries it once, non-blockingly. If another process holds it, the
standup keeps its file, writes `queueError: "publish queue busy …"` (and no
`queued`) into that snapshot's `publish.json`, prints `NOT queued yet` on
stderr, and continues. The entry is deferred, not lost: the un-queued,
unpublished receipt makes the standup clock's next tick publish again, which
queues it then — or rerun `lcars standup --run`.

A `publish-queue.json` that cannot be read — for **any** reason (invalid or
empty JSON, `null`, wrong shape, binary, a directory in its place, no read
permission) — is one named fault, not a stopped
board: `lcars-ech status` prints `standup publish queue: WARNING publish queue
unreadable — <reason>` and renders the rest of the board in full.

That fault is a **warning beside the answer, never the answer**. A publish that
would succeed still succeeds (its `publish.json` carries `queueWarning`); a
publish that fails keeps its own `reason`, with the queue fault in `queueError`
and printed after it. A run that never handed a standup to the queue — a `file`
destination, say — is unaffected: `stalled` exits as it would with no queue and
prints the warning on stderr only. The fault becomes the heartbeat's headline
only when the current standup was handed to the queue.

> **LCARS ships the executable seam, not an artifact publisher.**
> Either engine can publish when `LCARS_ARTIFACT_BIN` supplies an executable.
> Without one, a required artifact report refuses at init instead of becoming
> a permanent pending entry. Optional artifact reports may still be queued for
> explicit manual publication; nothing assumes that a later model turn drains
> them.

## Record contract

`standup.json` contains `schemaVersion`, `mission`, `scope`, `collectedAt`,
`previous`, `goal`, `figures`, `rightNow`, `flow`, `work`, `stages`, `gates`,
`suites`, `decisions`, `answers`, `questions`, `feed`, `assets`, and
`previousStandup`.

`identity` records the selected directory ID with its Mission state as evidence;
`mission` remains the snapshot/baseline selector. Older snapshots without
`identity` can still be re-rendered.

Readings have `{value, sources}`. Each source stores a path relative to
`.git/lcars/`, a JSON Pointer, a format (`json`, `jsonl`, or `text`), and the
exact source value. For JSONL, the pointer addresses the parsed nonblank lines
as an array. This freezes the evidence even when the live run advances.

### Run-wide mode

`--run`, `--mission`, and `--render` are mutually exclusive. Run snapshots use
`mission: null` as their baseline selector; per-Mission JSON is unchanged.
Run `scope` lists **all Mission directory names**, not just the autopilot scope
map: carried work and logged bugs outside that map must not disappear. The page
shows the scope count with every ID inside a closed disclosure. These are
repository-ledger totals, not a claim that every Mission was created or completed
during the current run.

Run shipped, bug-fixed and merged-ticket totals follow the same evidence rules
as per-Mission totals below. No Missions, a missing state, or an incomplete stage
record yields unknown totals, never invented zeroes. Run-wide human waits and
shipment feed use all recorded states; Mission-specific goal, plan and flow are
not synthesized into one fictional Mission.

The run page opens with a top-line banner before any section: how many Missions
(and open questions) wait on the captain — or plainly **Nothing is waiting on
you.** — work done versus outstanding as an LCARS meter, and run health
(overdue waits, waits with no recorded start). The headline count is only the
waits the record gives the captain: a recorded `awaitingHuman` or `prdPending`
gate, at any stage. A bare Verify landing is the ECH's; those are counted on a
separate, labelled line ("N landings waiting on the ECH, not on you"), each wait
row says whose it is, and the frozen JSON carries `waitingOn` (`captain`/`ECH`)
with the state field that decided it, plus `captainMissions`/`echMissions`. The
banner never asserts all-clear over an ambiguous record: a Mission marked `done`
but still flagged awaiting a human, or one with no recorded stage, is named on
an **Unclear** line instead. A **Work breakdown** section
groups every Mission in scope under the unit that owns it (`autopilot.json`
`scope`/`missions`/`units`, followed through `parentMission`, or
`deferredFrom.fromMission` for a deferred ticket's Mission, so deferred work
stays in its unit's total), each with a
done-of-total meter, stage chips and a collapsed member list. Meter figures are
counted from the record only; an unknown total or stage shows **Progress
unknown**, never 0% or 100%. Run decisions are grouped by kind and collapsed,
each keeping its full recorded content as a readable outline (durations, Yes/No,
timestamps; ids used as keys verbatim), so nothing is dropped.

After the banner, the run page shows shipped figures, a single human-wait table when there
are waits, and recorded in-flight Missions when present. It omits the Mission
goal and empty sections; missing readings still say **not recorded**. Each
figure reads as one label/value/delta line and retains its provenance link.
Waiting rows use recorded state titles with secondary IDs (or **Title not
recorded**), human reasons and instructions, and durations measured at collection.
Known ages sort longest first, followed by unknown ages ordered by ID; unknown
rows explicitly say **age not recorded**. Action tokens remain in row metadata
and the frozen JSON, not reading text. Waiting Missions are not also presented
as in flight. Pictures remain after these summaries and the table. Ornament
follows content in reading order and moves below it on phones.

Run questions come from `autopilot.json.questions`, an object keyed by question
ID. The count is sourced to that ledger; each question carries its ID and the
first line of `what`, sourced to its original entry. Any entry carrying `answer`
or a non-null `answeredAt` is excluded. An explicitly empty ledger supports zero;
a missing ledger leaves the reading `null`. Full question text stays in source
evidence rather than appearing on the page.

**Chunks merged (scoped recorded landings since run start)** counts distinct
Mission IDs **within the declared repository Mission-directory scope** in
`decisions.jsonl` entries with `what: merged`, `via: approve.sh`, and
timestamps on or after numeric `autopilot.json.startedAt`, through collection.
Carried Mission directories count even outside the autopilot scope map;
unknown or deleted Mission directories are outside this scope and do not count.
ECH's landing verb records these after approval; folded bug Missions therefore
do not inflate the chunk count. Duplicate landing entries count once.
The label deliberately describes recorded landings, not a Git topology count:
no trunk is guessed, and squash/rebase merges need no merge commit. The figure
is omitted without the run start or decision ledger, or when landing evidence
is incomplete. It cannot count unrecorded/manual landings; an explicit empty
ledger supports a sourced zero. Other run totals remain repository-wide.

### Per-Mission mode

- Totals cover the selected Mission and its directly linked bug Missions
  (`parentMission`). Shipped/fixed means the record's `stage` is `done`.
  Merged tickets require both a `merged` event and `ticket_green` events
  within a done Mission; a green ticket on an unmerged branch is not shipped.
  If a done Mission lacks merge evidence, the merged-ticket total is unknown
  and omitted, not printed as zero.
- Every available total gets a delta against the newest completed snapshot
  **for this Mission**. The baseline is the stored figure, never a re-read of
  its original sources. No previous snapshot, a missing reading, or an
  unsourced baseline means no delta.
- Goal text is stored as the PRD verbatim; the panel strips common Markdown
  markers for reading, without interpreting embedded HTML. Optional links are file-time `attachments`;
  no independent external spec URL field is recorded by the filing command.
- Flow, work, current ticket activity, stage events, gates, decisions, answers,
  and questions describe the selected Mission. The approved plan is preferred
  over a still-editable plan. Wave membership comes only from `waves.json`.
  Worker-session counts come from `ticket_attempt` events with `phase: tdd`,
  not the worker's own `result.json.attempts` iteration count.
  A missing event ledger makes worker counts, lifecycle and activity unknown;
  neither waves nor a passing gate supplies that evidence. An available empty
  ledger supports genuine zero counts and a pending lifecycle. Partial event
  fields make the affected readings unknown too. Event types, ticket identities
  and attempt phases must be nonblank strings; whitespace-only and non-string
  values cannot establish zero activity.
- Activity is **last recorded**, not a process-liveness assertion. Recorded
  elapsed seconds run from `state.created` to the latest recorded event, not
  to the current wall clock. XO suite durations appear only when `ran` is true;
  their recorded timeout is not described as a performance budget.
- Displayed missing readings use `value: null` with no invented sources and
  render as **not recorded**, including missing PRD text (`text: null`) and
  optional table cells. Recorded zero, pending, passing and valid empty text
  are preserved. Missing or invalid (blank or non-string) stages/types in scoped
  Mission records make the affected shipped/fixed totals unknown. Missing merge
  evidence and elapsed measurements remain omitted; elapsed requires a recorded
  timestamp on every event.
- Waiting without question details says **waiting, details not recorded**,
  never zero open questions. A genuine zero requires explicit
  `awaitingHuman: false`, or an explicitly empty `pending.json.questions`
  ledger when the state does not say it is waiting.
- Other unrecorded measurements stay absent. `newTests[]` records test-file paths,
  not test-case additions, so there is no invented "tests added" count.
  The harness version comes only from `config.json.lcarsVersion`.

The collector reads each source file once per invocation. It does not lock or
modify the live Mission; this is a per-file snapshot, not an atomic transaction
across a running writer. Malformed records fail explicitly without advancing
`latest`. A standup lock serializes collectors with each other only.

## Presentation seam

Structured values use recursive labelled fields and numbered list items, not
Python representations or JSON dumps. Lists containing only scalars of at most
80 characters per entry read inline, comma-separated, including singletons.
Lists with longer entries or structured values remain itemized.
Booleans read **Yes**/**No**, empty
collections **None recorded**, and recorded timestamps display in UTC.
Unrecognized record fields remain visible under their recorded field names.
These are presentation changes only; stored values and provenance remain intact.

All markup, including repeated rows, lives in `template.html`. Its named
`<!-- template:name -->` fragments use escaped `$placeholders`; the renderer
only repeats/substitutes those fragments. It computes no figures or deltas.
### Needs the captain — one voice, including the presentation

A run report carries `rightNow.needsYou`: the **chat beat's own** `needs_you_items`
(`progress-beat.py`), not a second derivation of the same gates. Each entry keeps
the beat's `kind`, `mission`, `headline`, `recommendation` and `run` **verbatim**,
so the two surfaces cannot disagree about what needs the captain or about how it
is worded to him — tweak the wording once, in one place, and both change.

It renders as its **own card**, first in the run panel, under the fixed caption
`label_needsYou` ("Needs the captain…") and in the beat's shape: the `⚑ NEEDS
YOU` flag, a `N things pending your answer` headline using the same count the
beat's own Tier 1 line uses, then one entry per item with its kind, headline,
`REC` and `RUN`. With nothing open it says so explicitly. It is deliberately
excluded from the generic reading list: rendering it twice would put the beat's
voice beside a generic paraphrase of itself.

The reading is **absent, not empty**, when it cannot be computed (no sibling
`lcars-eeh`, or an unreadable board): an empty list on the page is the claim
"nothing needs you", and this page does not make claims it did not measure.

Fixed reading captions live in `label_*` template fragments (snapshot `label`
fields remain descriptive metadata), not in dynamic page data. Those fragment
names also define the fixed reading identities used in HTML attributes. Unknown
reading keys use the fixed caption **Recorded reading** and the fixed identity
`recordedReading`; their values and deltas still render normally. All displayed
data, including record/table cells and attachment attributes, must carry
evidence; a missing value may instead be `null` and display **not recorded**.
The scoped test guard probes document leaves and mapping keys through the real
renderer and parses its HTML text and attributes, independent of record shape
or template tags. Key
probes retain structural lookup keys and add marked aliases. No field spelling,
including `sources`, is excluded from probing. Evidence inheritance recognizes
only source lists with the documented source schema. Explicit empty or invalid
source fields withdraw inherited evidence. An exact recorded source value and
its descendants are raw payload: fields named `sources` there remain ordinary
recorded data, not nested provenance overrides.
The default template is a single dark LCARS panel. Its palette comes from
`docs/lcars.css`; one rail variable controls the grid column and both elbow
strokes. Numbered palette segments retain their varied fixed heights and gaps;
only a neutral flexible filler extends the desktop rail to the bottom elbow as
content grows. Headers, nested field labels, and table body text wrap between
words, not within them. The blue-grey secondary-text token maintains at least
4.5:1 contrast on its rendered backgrounds.
At phone width the rail becomes a horizontal strip and the sweep
disappears. Nested fields stay within their table cells; wide tables scroll
within their own region, not the page. Display
fonts use local fallbacks: the page fetches no fonts, scripts or styles.

## Updates and pictures

Updates are the final section, newest first, with at most 20 moments per
HTML page. Overflow goes to sibling `feed-2.html`, `feed-3.html`, and so on;
each page links onward and to the previous standup for the same Mission.
The frozen JSON retains all collected moments so re-rendering cannot lose
the archive. Older snapshots without feed fields still render.

The collector takes shipment moments from scoped `merged` events (a bug
Mission's merge is a bug-fixed moment), screen changes from `screen_changed`
events, and explicit `shipped`, `bug_fixed`, or `decided_alone` events.
Each recorded `decisions.json.decisions[]` entry is also a decision moment.
Do not record an explicit update for a moment already represented by a merge
or decision record. Nothing is inferred from processes or screenshots.

Events use finite Unix seconds in `ts`; the collector stores their UTC display
timestamp with the original event as evidence. Missing observation timestamps
say **not recorded**. Evidence images without an observation timestamp sort
by their captured file modification time, explicitly labelled as such in the
figure; other untimed moments sort last. Optional `title` and `detail` are recorded text;
without them the template supplies a fixed kind caption and displays the
original record. Every moment carries the source event/decision and, for
events, the Mission state.

A moment may carry `pictures`, for example:

```json
{
  "type": "screen_changed",
  "ts": 1796083400,
  "title": "Review screen changed",
  "detail": "The recorded before and after.",
  "pictures": [
    {"path": "screens/before.png", "role": "before", "alt": "Earlier review",
     "caption": "Earlier review", "width": 320, "height": 200},
    {"path": "screens/after.png", "role": "after", "alt": "Updated review",
     "caption": "Updated review", "width": 320, "height": 200}
  ]
}
```

Paths must resolve inside that Mission, including through symlinks. Files must
exist and use PNG, JPEG, GIF, WebP or SVG extensions. Width/height are positive
integer intrinsic dimensions; alt text and captions are required. Roles are
`new` (the default), or exactly one ordered `before`/`after` pair. A pair is a
labelled two-up; new pictures form a wrapping row. The collector records the
relative `img/<content-hash>.<extension>` destination with the event's
provenance and an `assets` copy manifest. The command copies those files
beside the page before advancing `latest`. Invalid or missing pictures fail
explicitly and leave `latest` unchanged.

Images are embedded inline as `data:image/...;base64,...`, with lazy loading
and recorded dimensions when available. Click a picture, or focus it with Tab
and press Enter, to expand its existing figure to the full content-column width.
The CSS-only `:target` fragment reuses the same image node and encoded payload:
no script, library, network request or navigation to a local file or data URI.
The complete caption and provenance remain below the image. The expanded
image is at least column-width and retains its natural resolution when larger;
pan within its frame when it is wider than the phone or content column.
The figure stays in document flow, so page scrolling remains usable even if styles
are unavailable; this is not a modal or a scroll lock.
The visible **Return to thumbnail** link is the next Tab stop after opening;
Enter or a click collapses the figure and returns focus to its image link.
Both links have visible keyboard-focus outlines; the image link's scroll margin
keeps its recovered outline in view even with high-resolution images and long captions.
Native fragment navigation
does not support Escape dismissal; use Return or browser Back instead.
The **total encoded image payload across all HTML pages in one snapshot is
limited to 4 MiB**, counting each encoded URI once. This leaves 12 MiB of a
16 MiB published-artifact ceiling for markup and other content; it is an image
budget, not a guarantee that an arbitrarily large text record fits that ceiling.
The newest available prefix is carried, stopping at the first group that does
not fit. Explicit before/after pairs are indivisible. Each page reports the
embedded count and omitted count, distinguishing budget exclusions from
unavailable images; every exclusion also names its path and source. A missing
half excludes the pair rather than implying an intact comparison. No pictures
means **no pictures**, never an empty grid.

Pictures also come from the existing `missions/<id>/live-check/checks.json`
list, specifically each row's `target.evidence` and `control.evidence`.
Evidence paths resolve relative to `live-check/`, as in the live-check validator;
absolute paths are accepted only inside the same Mission, including symlinks.
Each figure cites the row/role JSON pointer and the evidence path and retains
the recorded verdict and observation, or **not recorded**. A target/control
pair is **not** a before/after comparison. No image is discovered by scanning
unrecorded files or inferring roles from filenames.

Mission-relative `state.json.attachments[]` images are carried in both Mission
and run readouts. Nonimage attachments/evidence are plain local-path labels
that explicitly say they will not open remotely, not `file://` hyperlinks.
Missing/unreadable evidence images are counted as unavailable and **not
recorded**; absent evidence fields remain explicit unrecorded check moments.
The existing strict validation of explicit event pictures is unchanged.

Identical bytes share one archived sibling file. Re-rendering needs no live
Mission or original picture files; it reads those frozen sibling images and
applies the same budget. The local archive still retains the complete image
manifest/files; the size budget applies to portable rendered HTML, not the
local evidence archive. There is no lightbox or new screenshot capture.

Re-render a stored snapshot without reading Mission state:

```bash
lcars-standup --render <standup.json>
```

This writes `index.html` and any feed archive pages beside that document,
using the current template. It does not collect or advance `latest`.
Python 3.9+ and Git are
required; `LCARS_PYTHON_BIN` can select the Python executable.

The default scoped suite also requires Node and a local headless Chrome
binary (`LCARS_TEST_CHROME` overrides the standard macOS location). It measures
320/400px table wrapping and containment, every rendered text node's composited
contrast at phone and desktop widths, and file/HTTP image loading through owned CDP pipes, without
installing a driver or contacting an external service. All mutations run by
default. Image controls decode the carried bytes, check bounded encoded payload
growth, frozen archive re-rendering, provenance, and file/HTTP loading. Contrast
equipment measures every wrapped text rectangle, including figure captions.

`bash tests/lcars-standup-publish.test.sh` exercises destination configuration,
private-gist transport, Claude-only degradation, three-call identity reuse,
the existing daemon route, engine-independent rendering and absence of
scheduling. Its mutations run by default and use no external service.

`bash tests/lcars-standup-run.test.sh` drives run collection and stored rendering
against on-disk Git fixtures, including carried work, missing readings, question
filtering and chunk evidence. It also decodes carried PNG bytes from actual
rendered HTML, checks explicit pairs, source provenance, attachment labels,
missing evidence, newest-prefix budgeting across archive pages, and frozen
re-rendering. Its frozen per-Mission JSON fixture was captured
before adding run mode and is compared byte-for-byte at a fixed collection clock.
