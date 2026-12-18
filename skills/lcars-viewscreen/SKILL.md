---
name: lcars-viewscreen
description: >-
  Start the LCARS Kanban web board — the bridge **viewscreen**, a local,
  browser-based command-and-control view of every active Mission (PRD
  §5.1–5.2, §6; ADR-001/002/003/007). `lcars viewscreen` (alias `lcars
  serve`, the older power verb that still works) launches a
  Python-3-stdlib-only daemon (NO pip/npm/build step) that serves a vanilla
  LCARS-themed static front end rendering the Kanban board: all active
  Missions as cards in their correct Stage columns, each with one cost pill
  + two difficulty pills (reasoning + implementation,
  low=teal/med=amber/high=red), awaiting-you and paused card states, nested
  ticket rows, and Implement wave/ticket progress. `lcars viewscreen --open`
  is the one-command launcher — it boots on a free port and opens the board
  in your browser. Use when the captain runs `lcars viewscreen` or `lcars
  serve`, asks to open / start / launch the LCARS viewscreen / board / web
  UI / Kanban / dashboard in a browser, or wants a live visual view of the
  mission fleet.
---

# lcars viewscreen

The existing local daemon also serves the latest rendered standup at
`/standup/latest/index.html`, with sibling pictures and frozen snapshot/archive
routes under `/standup/`. These are no-cache read routes, available on a local
read-only board too; JSON state is not exposed. The daemon records its address
in the checkout's `.git/lcars/viewscreen.json` so `lcars standup` can reuse it
when configured with `lcars update --standup viewscreen`. It never collects or
schedules a standup, and the standup verb never starts a second server.

`lcars viewscreen` starts the **LCARS Kanban interface** — the bridge
viewscreen, the browser-based command-and-control board promised in `vision.md`
→ *Future: The Kanban Interface*, specified in the Kanban PRD §5.1–5.2 and §6. It
removes the terminal from the daily glance: every active Mission shows as a card
in its Stage column, with its estimator pills, gate/paused state, nested tickets,
and live Implement progress, refreshing as the harness advances.

> **Power alias:** `lcars serve` is the older verb and **still works** (the LCARS
> "old verbs stay as power aliases" pattern). It execs the exact same launcher
> via a thin `serve.sh` shim next to `viewscreen.sh`, so any script or
> muscle-memory keeps working; the documented verb is now `lcars viewscreen`.

The bundled `viewscreen.sh` launches the daemon so the skill stays testable; you
(Claude) just announce the action, print the URL, and report.

## When to use

The sentences below were part of this skill's frontmatter `description:` until
S276 moved them here. GitHub Copilot's CLI caps a skill description at 1024
characters and refused to load this skill over it; the description now keeps
the identity, the command forms and the `Use when…` trigger phrases that both
CLIs match on, and the detail it could not hold is relocated here verbatim.
Nothing was deleted.

It exposes a small read API (`GET /api/board`, `GET /api/mission/<id>`) plus a
live channel (SSE) that pushes on state change, and — on the LOCAL adapter —
operator write endpoints (file / start / pause / resume / respond / verify /
log) that dispatch to the `lcars` skills; the GitHub adapter and `--read-only`
keep it view-only.

ONE adapter-neutral board shape backs two interchangeable read adapters
(ADR-003): a LOCAL adapter parsing `.git/lcars/missions/*` (default) and a
GITHUB adapter reading issues + `lcars:*` labels via `$LCARS_GH_BIN`; the
front end depends only on the shape, so a hosted view-only build is a
configuration away.

## Start the board

```bash
lcars-viewscreen
# the power alias is identical: lcars-serve
lcars-viewscreen --help  # also -h; usage only, safe inside either agent
```

> **From either CLI.** `lcars-viewscreen` (alias `lcars-serve`) is a real command
> on your `PATH` — `./install.sh` drops a wrapper into `~/.local/bin` that execs
> the repo's `viewscreen.sh` by absolute path, with no `~/.claude` (or
> `~/.copilot`) path. The daemon runs in the **foreground** and is
> **session-bound** — it stays up for that terminal session and closing the
> session stops the board. There is no separate stop command.
>
> **Run it from a plain terminal, NOT from inside a Claude Code / Copilot
> session.** An agent session is sandboxed, so the board would load but DEPLOY
> MAIN / `lcars launch` can't reach the desktop windowing session to actually
> start an app (mach_port 1100). So when `viewscreen.sh` detects an agent session
> (`CLAUDECODE=1`, or Copilot's `COPILOT_RUN_APP=1` / `COPILOT_CLI_BINARY_VERSION`)
> it **refuses to launch and prints a copy-paste `cd … && lcars-viewscreen --open`
> to run in a real terminal**, unless `LCARS_VIEWSCREEN_ALLOW_AI=1` is set (the
> bypass tests/automation use to boot a headless daemon deliberately).
> Copilot's markers take precedence if it inherited `CLAUDECODE=1`.
> `--help` / `-h` only print usage, without running Python, the version check,
> or the board; actual board starts still pass through the session guard.

This launches a **Python-3-stdlib-only** `http.server` daemon (no pip, no npm, no
build step — ADR-007) bound to `127.0.0.1:8765` by default, serving:

- `GET /` — the static, vanilla **Kanban board** (all nine Stage columns; each
  active Mission a card in its current Stage column with one **cost** pill + two
  **difficulty** pills — reasoning and implementation, low=teal/med=amber/high=red
  — an **AWAITING YOU** state when gated, a paused state, nested **ticket** rows,
  and an Implement **wave/ticket progress** strip). It shares ONE LCARS token
  stylesheet with `docs/lcars.css` (served at `/lcars.css`) — the palette is
  never forked.
- `GET /api/board` — the full **adapter-neutral board JSON**.
- `GET /api/mission/<id>` — mission detail including the **activity feed**.
- `GET /api/base-freshness` — this repo's **live base-freshness verdict** (S160),
  the record `skills/lcars-init/base-freshness.sh --json` prints. **A read**: the
  reporter behind it is read-only by construction (it measures, and never moves a
  ref), so it answers on a `--read-only` board too. An adapter with no local
  checkout to look at (the GitHub one) has no such reader and returns `404`; a
  reporter failure answers `{"baseFreshness": null}`, never a 500. Deliberately
  **not** folded into `/api/board`: it takes a bounded `git fetch`, and a board
  that re-renders on every SSE push must never do network I/O.
- `GET /api/events` — a **live channel** (Server-Sent Events) that pushes exactly
  one update whenever Mission state changes on disk, so the board re-renders
  itself live.

#### Base freshness on the board (S160)

`lcars file` and `lcars run` decide whether the branch a Mission is cut from is
the tree the rest of the world sees, and record the verdict on the Mission as
`state.json.baseFreshness` — but both print their warning to **stdout**, which
the daemon swallows, so a captain filing from the board never saw it. Two
surfaces fix that, and both are **additive and condition-gated**:

- a compact amber **⚠ BASE** pill on the Mission card (with the long form under
  the detail header), present ONLY when the record's carried `loud` is true;
- a **PRE-FLIGHT line** above the idea box in the File console, so a stale or
  dirty base is named **before** the idea is typed. It loads asynchronously and
  never blocks or walls off filing (**warn loudly, file anyway**).

Both are gated on the record's `loud` field and **never on the verdict name**:
`unknown` covers both the silent everyday no-remote repo and a loud unreachable
origin, so an allowlist of verdict names is provably wrong about one of them.
Both display the guard's own `reason` and `fix` verbatim rather than composing a
second sentence about git state, and `behindBy: null` (never measured) renders
as an absence — never as a reassuring `0`. A board with no loud record is
**byte-identical** to before S160.

The **headline names what is BLOCKING**, built from the record's carried
`blocker` (`⚠ BASE · DIRTY TREE · 1 BEHIND`), never from the commit count alone:
"1 behind" is the state a captain is ruled safe to ignore, so a dirty-and-behind
base whose headline said only that hid the half that actually stopped the
fast-forward. An unrecognised blocker token falls back to the distance rather
than rendering a raw token. And **`Fix:` labels a command and only a command** —
one runnable line, pasteable verbatim; the record's `fixNote` (the alternative,
the caveat, the manual step) renders below it UNLABELLED, because prose dressed
as a command is prose a captain pastes into a shell. Some lanes have NO command
at all — an origin that has to come back first, a merge git itself refused, an
unfinished rebase only the captain can end — and those render guidance with
nothing labelled `Fix:`.

The File console's pre-flight line mounts **below the idea field**. It answers
asynchronously (1.3–1.8s against a real remote, 16s against a slow one) while the
console is interactive at ~37ms, and above the field its arrival shoved the
textarea down 169px under a captain mid-sentence. Reserving the height instead
would leave a permanent empty gap on every healthy repo, where the block is
absent entirely.

### Filter the board by ownership (S196 B5)

A strip of chips above the board — **ALL / MINE / THEIRS / UNASSIGNED /
REMOTE**, each with the count it selects. It is a SET of toggles ORed together,
not a radio group, because `remote` is a **card class and not an owner**: a
remote mission can be assigned to you, to somebody else, or to nobody.

- **The vocabulary is the one that already exists.** `THEIRS` calls the light
  lock's own predicate, so a card the board will not let you drive and a card
  the filter calls someone else's can never disagree; `UNASSIGNED` is
  `ownership.sh`'s "empty is unowned, never locked"; `REMOTE` is `card.remote`.
- **It costs no forge round trip** (the S152 constraint). Filtering happens on
  the board the page already holds — one `localStorage` write and a client-only
  repaint. Measured in real Chrome: **50 filter applications, 0 fetches, `gh`
  invocations 1 → 1.**
- **It survives a refresh**, in `localStorage` under `lcars-owner-filter`. The
  stored value is the captain's CHOICE; what is applied is that choice made
  legal for the board on screen, so a facet with no cards today drops out
  instead of blanking the board — and is still there tomorrow.
- **Identity absent changes nothing.** With no `meta.self` the board cannot say
  what "mine" means, so MINE and THEIRS are not offered and a remembered `mine`
  simply stops applying. Every uncertain case shows MORE, never less.
- **A facet with no cards is not offered**, and a board with fewer than two
  kinds of ownership on it shows no strip at all — the same no-dead-controls
  ruling that emptied the remote card's control row.
- **`o` cycles it** from the keyboard (the help console's `?` deck lists it),
  and the counts agree: each chip's number is what the board draws, and a
  column head counts the cards it is actually drawing. A filtered board says so
  in its own status line — *"2 of 6 missions · filtered"*.
- **Filtering is a READ**, so the chips stay live on a view-only board.

### Operator actions (write layer — LOCAL adapter only)

The LOCAL-adapter daemon also serves the operator **write endpoints**, each of
which **dispatches to the matching `lcars` skill** (ADR-002 — the harness stays
the single implementation; the daemon never reimplements Stage logic):

- `POST /api/mission` — file a mission `{idea, engine?, type?}` → `file.sh`
- `POST /api/mission/<id>/start` — drive the run `{override?}` → `run.sh drive`
- `POST /api/mission/<id>/pause` / `…/resume` → `pause.sh`
- `POST /api/mission/<id>/respond` — answer a gate `{answer}` → `respond.sh`
- `POST /api/mission/<id>/verify` — `{decision:"approve"|"send-back", feedback?}`
  → `approve.sh` (approve) **or** `feedback.sh` (send-back)
- `POST /api/mission/<id>/log` — preview the linked bug missions (read)
- `POST /api/mission/<id>/log/run` — drive the logged bugs → `resolve-logs.sh`

Each returns `{ "ok": true, "state": … }`; a missing required field is `400` and
an unknown mission id is `404`. A write that changes `.git/lcars` moves the
adapter fingerprint, so the existing `/api/events` SSE channel pushes one update
and the board re-renders — no extra push path.

**View-only safety (ADR-006).** The write layer is a LOCAL-BRIDGE concern. The
GitHub adapter and an explicit `--read-only` flag run the daemon with **no write
layer**: the GET read/render path keeps working unchanged and every POST is
declined with `403`. So a hosted view-only build drops the write layer with no
rewrite.

Each skill path is **env-injected** (so tests stub it): `LCARS_FILE_SCRIPT`,
`LCARS_RUN_SCRIPT`, `LCARS_PAUSE_SCRIPT`, `LCARS_RESPOND_SCRIPT`,
`LCARS_APPROVE_SCRIPT`, `LCARS_FEEDBACK_SCRIPT`, `LCARS_LOG_SCRIPT`,
`LCARS_RESOLVE_SCRIPT` (defaults point at the installed `~/.claude/skills/…`).

### Enter the interface

```bash
lcars-viewscreen --open
```

`--open` boots the daemon on a **free port** (the OS assigns one; the daemon
reads it back), prints the resolved URL, and opens it in the system browser.
Auto-open is guarded by **`LCARS_SERVE_NO_OPEN`** so scripts/tests never spawn a
browser; `lcars viewscreen` with no `--open` stays **headless** on the fixed
port.

Open the printed URL (default `http://127.0.0.1:8765/`) in a browser. Stop with
Ctrl-C.

**If the port is already taken** (a second board, or anything else holding
`8765`), the daemon refuses in ONE plain line — naming the port, naming the
process holding it where `lsof` can tell, and giving both ways out (`lcars
viewscreen --open` for a free port, or `--port N`) — and exits non-zero. No
traceback. The guard is at the bind and is port-agnostic, so an explicit
`--port` / `LCARS_SERVE_PORT` gets the same sentence; the `--open` free-port
path never trips it.

## Two adapters, one shape (ADR-003)

ONE adapter-neutral board shape backs two interchangeable read adapters; the
renderer depends only on the shape, never on which adapter served it — which is
what keeps a future view-only hosted build a configuration, not a rewrite:

- **LOCAL adapter (default)** — parses `.git/lcars/missions/*/{state,pending,
  plan,waves,estimate}.json` and `events.jsonl` directly for a low-latency board.
  It mirrors `status.sh`'s gate rule exactly: a Mission parked behind a gate
  stays in its **real in-flight Stage column** (from `pending.json.stage`, NOT
  the `state.json.stage` resume pointer) and renders the AWAITING-YOU state.
- **GITHUB adapter** — reads open issues + `lcars:*` labels (+ S65 mirrored
  comments) via `$LCARS_GH_BIN`, mapping them to the SAME board shape. This is
  the read path a hosted reader would use.

Select the adapter via flag or env (flag wins, then `LCARS_SERVE_ADAPTER`, then a
`serveAdapter` key in `.git/lcars/config.json`, else `local`):

```bash
lcars-viewscreen --adapter github
# or
LCARS_SERVE_ADAPTER=github lcars-viewscreen
```

## Remote missions — the second laptop's board (S191)

On the LOCAL adapter the board also shows missions that exist **on GitHub and
not in this clone**, as read-only **REMOTE** cards, so a laptop with no
`.git/lcars` for a mission can still watch it while another machine drives it.

- What the card carries comes off the issue and nothing else: the Stage from
  the `lcars:<stage>` **label** (never the handoff envelope, which is refreshed
  at only two transfer points and is stale mid-pipeline by construction),
  AWAITING-YOU from `lcars:awaiting-human`, the owner from the assignee, the
  Estimate pills from the body, and — at Implement — closed/total over the
  mission's `lcars:ticket` sub-issues.
- **Local missions always win.** Once a mission is adopted here it is a local
  mission and the issue never draws a second card.
- **Read-only, and the CARD offers only what it can do** (S196 B2/B3, captain
  ruling): nothing on a remote card is actionable by definition, so the card
  draws NO dead control at all — the stage line `#34 · lcars:verify` already
  carries the state a disabled `▶ Start` was standing in for. The one
  live control is **◆ Adopt**, offered at exactly the two ENDS of the pipeline
  (align / verify) — the v1 portability boundary; it dispatches `lcars adopt`.
  The DETAIL still renders the mission's controls, now wearing the house lock
  treatment (hollow, dashed, `⊘`) and the tooltip *"driven from another machine
  — adopt at Align/Verify to act here"*.
- **One slow, cached forge poll.** ONE `gh issue list` per cycle (default 30s,
  `LCARS_REMOTE_POLL`, floored at 10s), reused by every remote card, and never
  on the live channel. A forge that cannot be reached shows
  `○ REMOTE DATA UNAVAILABLE` in the footer and leaves every local card alone.
- **No `gh` ⇒ no overlay at all**, and the board is byte-identical to a
  pre-S191 one. `LCARS_REMOTE_OVERLAY=0` turns it off explicitly.
- **A refusal reads as a refusal.** A write POSTed straight at a remote
  mission (past the disabled button) answers **409** with the same sentence the
  card carries — not `404 no such mission`, which contradicted the card it came
  from. An `adopt` the skill honestly refuses (wrong stage, no handoff envelope,
  no `gh`) is **409** too, carrying `lcars adopt`'s own words; a genuine crash
  still answers 502.

## Automatic recovery

The writable local daemon periodically checks previously dispatched Missions
for abandoned drives, using the same derived health and single-instance
recovery supervisor as `lcars run`. Recorded answers are consumed without
another human action. New, never-started Missions, live owners, human gates,
pauses and Verify/Done are left alone. Read-only and GitHub-adapter daemons
never launch recovery. See `lcars-run/SKILL.md` for grace, retry and escalation
rules. Cards derive their health from that same reader; an ownerless Mission
without supervision visibly reads **STALLED / UNSUPERVISED**, even on a
passive read-only board. Ordinary `lcars`, inbox list and status snapshot
invocations can also offer one shared-policy recovery tick after an all-dead
period; a passive HTTP read never does.

## Screenshots of the board (headless)

**The board renders fine headless.** Measured in S238 against a real 27-mission
tree: `/api/board` answered 200 with 38 KB of JSON, the page logged zero
exceptions and zero console messages, `#status` cleared to "24 active missions",
and the shots taken at 5s and at 15s were byte-identical — a fully painted LCARS
board. So a blank or half-drawn screenshot is a fault in the **probe**, not in
the board. Four things make the difference, and all four are harness-side:

- **`--headless=new`** — the old headless had no compositor for the board's CSS.
- **a FRESH `--user-data-dir`** (a new temp dir per run, never reused). A
  carried-over profile is the single most common cause of a hung or empty load.
- **`--window-size=1280,900`** — with no explicit size the viewport can come up
  too small for the Kanban columns to lay out at all.
- **enable the CDP domains `Runtime`, `Log`, `Page` and `Network`**
  — all four enabled **before navigating**, never after. Enabled after the
  navigate, the first paint's console messages,
  exceptions and requests are simply never recorded — so a probe reports "no
  errors" about a page it was not yet listening to. This is the one that turns a
  real failure into a silent one.

A working probe is committed in **lcars-dev** at
`lcars-dev/tests/drives/s238/probe2-drive.js` — drive it from there rather than
copying it into this repo (rigging lives in lcars-dev, per the orchestration
contract).

## When a holodeck plan is impossible against the drawing

A filed holodeck program is **locked** — it is the record of what was agreed, and
nothing edits it in place. So when the plan turns out to be impossible against
the drawing (the mockup says something the app cannot be made to do, or the basis
it was derived from was wrong), the route out is not to unlock it:
**duplicate the locked program, edit the duplicate, and re-file that.**
The original stays locked
as the record of what was decided and why it could not be built, and the
duplicate carries the work forward.

## Options (all via flag or env)

- `--host` / `LCARS_SERVE_HOST` (default `127.0.0.1`)
- `--port` / `LCARS_SERVE_PORT` (default `8765`)
- `--adapter` / `LCARS_SERVE_ADAPTER` — `local` | `github`
- `--repo-root` / `LCARS_SERVE_REPO_ROOT` — the working tree whose `.git/lcars`
  the local adapter reads (defaults to the repo `lcars viewscreen` is run in)
- `--gh-bin` / `LCARS_GH_BIN` — the `gh` binary for the GitHub adapter
- `--gh-repo` / `LCARS_SERVE_GH_REPO` — `owner/name` for the GitHub adapter
- `LCARS_REMOTE_POLL` — seconds between remote-overlay forge polls
  (default `30`, floored at `10`)
- `LCARS_REMOTE_OVERLAY=0` — turn the remote-mission overlay off entirely

## Report

After starting, tell the captain the board is live at the printed URL, which
adapter is serving, whether operator actions are available (LOCAL adapter) or it
is view-only (GitHub adapter / `--read-only`), and that it refreshes itself as
the harness advances. Stop with Ctrl-C.

## Implementation

The launcher is `viewscreen.sh` next to this file (with a thin `serve.sh` shim
preserving the `lcars serve` power alias — it just execs `viewscreen.sh`); the
daemon + static front end live in the repo's `web/` directory (Python package
`lcars_serve` + `web/static/` — the package name and the `LCARS_SERVE_*` env
names are intentionally unchanged; only the user-facing verb was renamed). Its
behaviour is covered by `web/tests/` (run with `cd web && python3 -m unittest
discover`) and a smoke test in `tests/lcars-viewscreen.test.sh` (run with `bash
tests/run.sh`). `LCARS_PYTHON_BIN`, `LCARS_WEB_DIR`, and `LCARS_GH_BIN` are taken
via env so tests can stub them. `./install.sh` both symlinks the skill in and
drops the on-PATH **`lcars-viewscreen`** launcher (alias `lcars-serve`) into
`~/.local/bin` — a generated wrapper that execs this repo's `viewscreen.sh` by
absolute path, so the one command works from any shell on either CLI and `git
pull` keeps it current with no re-install. Always edit the repo copy, never
`~/.claude` or `~/.copilot` (those are install targets only).
