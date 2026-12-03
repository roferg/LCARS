---
name: lcars-standup
description: >-
  Render a local standup for one LCARS Mission directly from its recorded
  state. Use when the captain runs lcars standup or asks for a Mission standup.
---

# lcars standup

Run the bundled script with the selected Mission directory ID:

```bash
bash ~/.claude/skills/lcars-standup/standup.sh --mission <id>
```

Report the printed file path verbatim. Do not write, summarize, or embellish
the standup yourself. No model or network is used by this command.

The command collects `standup.json` first, then renders it through
`template.html` to `index.html`. Both live in
`.git/lcars/standups/<utc-timestamp>/`; `latest` points at the completed
snapshot. Nothing is published or added to the target working tree.

## Record contract

`standup.json` contains `schemaVersion`, `mission`, `scope`, `collectedAt`,
`previous`, `goal`, `figures`, `rightNow`, `flow`, `work`, `stages`, `gates`,
`suites`, `decisions`, `answers`, and `questions`.

`identity` records the selected directory ID with its Mission state as evidence;
`mission` remains the snapshot/baseline selector. Older snapshots without
`identity` can still be re-rendered.

Readings have `{value, sources}`. Each source stores a path relative to
`.git/lcars/`, a JSON Pointer, a format (`json`, `jsonl`, or `text`), and the
exact source value. For JSONL, the pointer addresses the parsed nonblank lines
as an array. This freezes the evidence even when the live run advances.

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
- Goal text is the PRD verbatim. Optional links are file-time `attachments`;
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

All markup, including repeated rows, lives in `template.html`. Its named
`<!-- template:name -->` fragments use escaped `$placeholders`; the renderer
only repeats/substitutes those fragments. It computes no figures or deltas.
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
There is no theme, feed, publishing adapter, or viewscreen route.

Re-render a stored snapshot without reading Mission state:

```bash
bash ~/.claude/skills/lcars-standup/standup.sh --render <standup.json>
```

This replaces only `index.html` beside that document, using the current
template. It does not collect or advance `latest`. Python 3.9+ and Git are
required; `LCARS_PYTHON_BIN` can select the Python executable.
