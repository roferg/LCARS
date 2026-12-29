---
name: lcars-init
description: >-
  Initialize a repo for LCARS mission-based development. Scaffolds
  .git/lcars/ (config + missions dir), detects CONTEXT.md, verifies the
  Claude CLI, and creates the LCARS GitHub label set. Use when the user runs
  `lcars init`, asks to set up / bootstrap LCARS in a repo, or wants to
  prepare a repo for LCARS missions.
---

# lcars init

`lcars init` prepares a repo to run LCARS — the mission-based development
system where Claude runs the workflow and the captain (the user) makes the
decisions. It is **idempotent**: safe to run multiple times.

## What it does

**LOCAL**
- Creates `.git/lcars/` inside the repo's git dir (travels with the repo, stays
  out of the working tree):
  ```
  .git/lcars/
    config.json     ← { model, projectName, contextFile, created }
    missions/       ← one subdir per mission, added later by `lcars file`
  ```
- Scans the repo root for `CONTEXT.md`. If present, records its path in
  `config.json`; otherwise `contextFile` is `null`.
- Verifies the Claude CLI is available (`claude --version`). If it is missing,
  init stops with a clear error before doing GitHub work.

**GITHUB** — creates the LCARS label set on the current repo, skipping any that
already exist:

| Group | Color | Labels |
|-------|-------|--------|
| Stage | `#FF9900` | `lcars:align` `lcars:research` `lcars:validate` `lcars:plan` `lcars:plan-review` `lcars:schedule` `lcars:implement` `lcars:verify` `lcars:done` |
| Type | `#4499FF` | `lcars:feature` `lcars:bug` |
| Status | `#FF3344` | `lcars:paused` `lcars:awaiting-human` |
| Relationship | `#9977FF` | `lcars:linked` |
| Role | `#00B894` | `lcars:mission` `lcars:ticket` |
| Number One | `#FF9966` | `lcars:xo:high` `lcars:xo:medium` `lcars:xo:low` `lcars:xo:engaged` |

That is **20 labels** total.

## How to run it

```text
usage: lcars init [--help|-h] [--dry-run] [--standup <off|file|gist|artifact|viewscreen>]
```

`--help` (or `-h`) prints this usage and exits successfully. Unknown options
exit non-zero with a usage error on stderr. Neither path creates local state
or calls `gh`.

`--dry-run` prints the config JSON a real init would merge and the canonical
label names and colors it would create if missing. It preserves existing
config values in the preview, but writes nothing, seeds no commit, runs no
worker or test probe, and makes no `gh` calls. Because existing GitHub labels
are not queried, all 20 candidate labels are listed. A new clone identity and
creation timestamp in the preview are provisional until a real init.

With no arguments, initialization runs as before.

On first setup, ask once where standups should go: `off`, `file` (recommended
default), `gist`, `artifact`, or `viewscreen`. Explain that a gist is unlisted,
not access-controlled, and that artifact publishing requires a Claude host
plug-in. Pass the answer with `--standup <destination>`. Do not re-ask when
`config.json.standup` already exists. In a direct terminal invocation the
script asks if the setting is missing; unattended setup defaults to `file`.
Dry runs do not ask or persist anything. Re-running init preserves the choice;
change it later with `lcars update --standup <destination>`, on its own.
The ECH calls `lcars standup`; init installs no scheduling.

The detected test command gets one live probe, bounded to 500 seconds by
default (`LCARS_PROBE_TIMEOUT` overrides it). Proof gates also default to 500
seconds. A timed-out probe records a provisional larger `gateTimeout` when
unset, stating only the exceeded bound, not a measured suite duration or a
passing verdict. Adjust it with `lcars update --gate-timeout <seconds>`
(1–3600), then re-probe with a suitable `LCARS_PROBE_TIMEOUT`.

A passing suite is not yet a usable proof instrument, so a passing probe is
followed by a **narrowing probe** of up to two more bounded runs. The first
points the scope at an **empty directory**: a command that then runs fewer
tests than the whole suite APPLIES its scope, which is the narrowing the
Implement gates need, and nothing further is measured. If that changed nothing
the command is run once more with a **single tracked test file** in
`$LCARS_TESTS_DIR`; running fewer tests than the whole suite is again a
narrowing (the shape whose selection is built with `find`, which falls back to
the runner's own discovery when it comes back empty).

A command is **refused by name at setup** — `TEST SYSTEMS CANNOT NARROW` —
only when BOTH scopes took nothing away, because the project's own test script
already selects everything and the per-ticket scope is appended rather than
applied. The refusal carries every measured count, the consequence, and the
corrected form (the scope REPLACING the selection, e.g.
`node --test "${LCARS_TESTS_DIR:-tests/**/*.test.js}"`) plus the
`lcars update --test-command` line that records it — a verb that now probes
what it records. `TEST SYSTEMS ONLINE` is withheld, but setup itself still
completes: config and labels are done and correct.

The measured full-suite size is recorded as `suiteSize`, which the Implement
proof gate's narrowing control reads. A command is **never refused on a file
the probe cannot show the default run executes** — the measuring file is chosen
from the files the whole-suite run named in its own output where a runner names
them, and an unresolved case is reported as *narrowing not measured* with the
certification kept. A repo whose runner can only be handed a directory
(`unittest discover -s`), or that tracks fewer than two test files, is likewise
reported as not measured rather than refused.

Python detection reuses an existing interpreter from the shared git directory's
`lcars/testenv`, `.venv`, or `venv`, in that order, before falling back to
`python3`/`pytest`. It records an absolute interpreter path so isolated gate
worktrees use the same installed dependencies. On fresh init, if the detected
Python command's live probe does not pass, init probes the other existing
environments and PATH's `python3`, retaining the first command that actually
passes the suite. If none passes, the original command and its probe verdict
remain; an executable alone is not proof of capability. This does not run when
probes are skipped, in dry-run mode, or for an existing captain command.
A unittest suite containing only skips or expected failures is inconclusive,
never verified, and the search continues. Only an executed-and-genuinely-passed
test certifies: a passing run with some skipped tests or expected failures still
qualifies when at least one test genuinely passed.
Without an existing environment,
a missing dependency remains a reported probe failure, never a verified suite.
Existing customized test commands are preserved.

Run the bundled script from the repo you want to initialize:

```bash
bash ~/.claude/skills/lcars-init/init.sh
```

The script handles everything above and prints a readiness summary. Show its
output to the user. It looks like:

```
  ◇ NO ENGINE RECORDED — model seeded as "sonnet" for claude:
    nothing records which engine this repo runs on, so init took claude — LCARS's historical default.
    If this repo should run on another engine, record it rather than letting a
    mission re-guess it:  lcars update --engine <engine>
  ✓ .git/lcars/ created
  ✓ config.json written  (model: sonnet, context: CONTEXT.md)
  ✓ Claude CLI verified  (2.0.44 (Claude Code))
  ✓ 20 labels created on github.com/owner/repo
  LCARS ready — run `lcars file` to start your first Mission.
```

### The seed writes `workerModel` as well as `model` — the key the worker resolver reads (S463)

**F78, measured on a live run.** `lcars init` seeded the model under `model`.
`skills/lcars-run/run.sh`'s `resolve_worker_model` and `resolve_stage_model`
read **`workerModel`**, which did not exist — so the worker model was empty, the
adapter emitted no `--model` flag at all, every stage line in every drive log
read `model=- (model: unset)`, and `ps` on a live worker showed `copilot -p …`
with **no `--model` in argv**, across 639 implement-tdd, 178 plan and 112
validate spawns. **The tool surface changes with the model** (measured, and
documented in `worker-adapter.sh`): with no `--model`, copilot's `create` tool is
simply absent and the worker writes no file. **A config key that looks like the
answer and is read by nothing is worse than no key.**

**The same seam failed in October 2026** (S309, below): that fix made the seeded
*value* engine-aware and never made the seeded *key* the one the reader reads.
So S463 fixed **both halves** — this seed, and a `workerModel` → `model`
fallback in every reader — because the failure mode of this seam is that one
half gets fixed and the other does not.

- `workerModel` is in the **canonical schema** of both `init` and `update`.
  It has to be: `lcars_config_merge` deletes every top-level key absent from that
  list, so until S463 a hand-set `workerModel` was wiped by the next run.
- It is seeded from the **same value** as `model`, and from the repo's existing
  top-level `model` when it has one — the two keys agree or neither is
  trustworthy.
- An existing `workerModel` is **preserved**, never clobbered.
- **The model is verified by a real invocation before it is accepted.** See
  *the model is not guessed*, below.

### ⚠ The claude seed is `sonnet` — `claude-sonnet` was never a real id (S463 fix round 1)

**Measured against the live CLI, twice, independently, 2026-12-25:**

| invocation | result |
|---|---|
| `claude --model sonnet` | **rc=0**, ~2s, replies `OK` |
| `claude --model opus` / `--model haiku` | **rc=0** |
| `claude --model claude-sonnet` | **rc=1**, ~1s, `[claude-code:unrecognized_model]` |
| `copilot --model claude-opus-5.5` | **rc=0**, 1m07s |

`lcars_default_model_for_engine claude` returned **`claude-sonnet`** for months.
It was invisible because **nothing ever sent it**: while the worker resolver read
a key init never wrote (F78), the seeded value never reached an argv, so a wrong
constant cost nothing. S463's own fallback is what would have started sending it
— turning *"the worker runs with no `--model`"* into *"the worker is rejected by
the CLI in about a second"*. A bare `git init` + `lcars init` exited 1.

The project already knew the right answer in two places and used it in neither
here: `alias_for_tier` maps the claude sonnet tier to `sonnet`, and
`delegate-launch.py` carries `{"claude-sonnet": "sonnet"}`. This seed was the
third opinion and the only wrong one.

**Repos already on disk hold the broken id**, so `lcars_engine_native_model`
(lcars-common.sh) is now the one home for LCARS's legacy renames —
`claude-sonnet`→`sonnet`, `claude-opus`→`opus`, `claude-haiku`→`haiku`. It is a
**rename table for three exact literals LCARS itself wrote**, not a guesser:
every other value passes through byte-for-byte to be accepted or refused by
name, and it is engine-scoped. All three readers apply it
(`resolve_worker_model`, `resolve_stage_model`, `launch_worker_model`), and
`init` additionally **migrates the file**, fingerprint-gated, so the config stops
lying to whoever reads it.

### The model is not guessed — it is verified, or refused by name (S463)

`lcars_default_model_for_engine` is a **constant**. A constant naming a model id
the engine has retired, or one this account cannot reach, seeds a repo whose
workers die or silently run with no model — which is exactly what the row above
records happening. So before writing it, init runs the engine once:

```
<engine> --model <model> -p 'Reply with the single word OK and nothing else.'
```

Exit 0 → accepted, silently. Anything else → **a refusal naming the model, the
engine, the invocation that was run, what the engine said, and the verb that
corrects it — and nothing is written.** It never names a substitute it would have
used instead; a refusal that offers one is how a guess gets taken.

**It blames the right thing.** An auth failure (`Invalid API key · Please run
/login`) and an exhausted quota (`Claude usage limit reached`) are the ENGINE's
fault, not the model's. Three statuses, two cures:

| status | headline | cure |
|---|---|---|
| the engine rejected the model | `THE ENGINE REFUSED THE MODEL` | `lcars update --model '<model>'` |
| credentials / quota / network | `THE ENGINE COULD NOT ANSWER — "<m>" is UNVERIFIED, not rejected` | fix what the engine reported; **the model was never judged** |
| no answer inside the deadline | `THE MODEL PROBE DID NOT ANSWER — "<m>" is UNVERIFIED, not rejected` | re-run, or `LCARS_MODEL_PROBE=0` |

All three still **refuse** — an absence of evidence is a red — but only the first
tells the captain to change the model.

**And the cure recovers.** `lcars update --model` now probes before recording and
writes **`workerModel`** as well as `model`. Until S463 fix round 1 it did
neither: `lcars update --model garbage-model-0001` exited 0, wrote it, made zero
engine invocations, and left `workerModel` untouched — so since the resolver
reads `workerModel` first, the captain's correction had **no effect on what the
worker got**. That is S364's Defect B one verb over: *the one door a refusal
tells the captain to use and the one door the probe did not watch.*

- **Bounded, and the bound is measured.** `LCARS_MODEL_PROBE_TIMEOUT`, default
  **180s**. Against the real Copilot CLI (1.0.89, 2026-12-25) an accepted model
  returned 0 after **1 minute 7 seconds**; a 60s bound would have refused a model
  the engine plainly takes. A refused model came back in under a second. A probe
  that does not answer is a **red, not a pass**: it refuses too, naming the
  deadline — and it runs in an **empty directory**, because the same measurement
  caught copilot ingesting the repo it was standing in (37.5k tokens) to answer a
  one-word prompt.
- **Skipped, never silently.** No probe on `--dry-run`, none when the engine's
  CLI is not on this machine (there is nothing to ask, and init already has its
  own worded note for that), none under `LCARS_INIT_SKIP_PROBE` (this script's
  existing no-spend switch, which every other bounded probe in it obeys), and
  none under `LCARS_MODEL_PROBE=0` — which makes init print a
  `◇ MODEL NOT VERIFIED` line rather than imply the check passed.
- **Not re-paid on every re-init.** A value this repo already records under
  `workerModel`, unchanged, was verified by the init that wrote it. The probe
  fires when the value is NEW or CHANGED; `LCARS_MODEL_PROBE=force` re-verifies
  an unchanged one anyway. Measured cost of not doing this: three consecutive
  inits made three real invocations, at ~1m07s and ~7 AI credits each on copilot.
- **It runs in its own process GROUP and the deadline kills the group.** A stub
  that forked before sleeping was measured left at `PPID 1, ALIVE` after init
  returned; real engines fork (copilot runs node subprocesses). The group is
  signalled only after `ps` confirms the child leads its own group and that the
  group is not this shell's — never by name, never by pattern.
- **Its stdin is `/dev/null`.** The engine itself asked for this: *"Warning: no
  stdin data received in 3s … redirect stdin explicitly: < /dev/null"*. Without
  it the probe inherited `lcars init`'s stdin, which in an interactive setup is
  the captain's terminal.

### The `model` seed follows the recorded engine (S309)

`model` is **not** a constant. It is seeded from the engine this repo or this
run actually **recorded**, in this order:

1. `$LCARS_MODEL` — the captain named it; it wins outright.
2. an existing `model` in `config.json` — preserved by the merge, never clobbered.
3. the repo's `workerBin` pin, else an ECH run's `.git/lcars/autopilot.json`
   `engine` (a record for an engine that is **not installed** is skipped, never
   obeyed), then `lcars_default_model_for_engine`: `claude` → `sonnet`,
   `copilot` → `claude-opus-5.5`.
4. nothing recorded → the engine installed here, and init prints the
   `◇ NO ENGINE RECORDED` line above naming the engine, the reason and the verb
   that corrects it (`lcars update --engine <engine>`). It is a calm readout
   line, not a `⚠`: a fresh repo with nothing recorded is the normal first run.

**A record that was read and skipped is never reported as no record.** When a
record exists but names an engine that is **not installed here**, the skip is
correct — and saying nothing was recorded would be false, at the one moment the
captain most needs telling (on an unattended leg with a trimmed PATH, the record
that would have saved him the bill is the thing being thrown away). Init says
which of the two happened:

```
  ◇ RECORDED ENGINE NOT INSTALLED — model seeded as "sonnet" for claude:
    this repo's run record names 'copilot', but 'copilot' is not on this machine
    (looked for 'copilot'). The record stands and was NOT obeyed:
    init seeded the model for claude, the engine that IS installed here.
    Install copilot, or record the engine this repo should run on:  lcars update --engine <engine>
```

And a record naming something LCARS does not drive at all is a THIRD case, not
that one: there is no binary to look for and nothing to install, so saying
"not installed (looked for '')" would send the captain after a thing that does
not exist. It gets `lcars update --engine`'s sentence instead:

```
  ◇ RECORDED ENGINE NOT RECOGNISED — model seeded as "sonnet" for claude:
    this repo's run record names 'gpt5', but 'gpt5' is not an engine LCARS drives —
    it knows claude and copilot. There is nothing to install.
    The record stands and was NOT obeyed: init seeded the model for claude,
    the engine that IS installed here.
    Record the engine this repo should run on:  lcars update --engine <engine>
```

**And an incoherent pair is named, not left silent.** When init records an
engine pin for the first time while PRESERVING a `model` the repo already
carried — both individually correct — the pair it leaves can disagree, so it
says so in one line and names the verb that aligns them. It is a note, never a
refusal: top-level `model` is read by `lcars xo` (Number One's model) and not by
run.sh's resolver, which uses `modelAliases` / `stages.*.model`.

```
  ◇ ENGINE AND MODEL DISAGREE — engine recorded as "copilot", model left as "sonnet":
    a model this repo already records is never clobbered, so init kept yours, and copilot
    runs "claude-opus-5.5". Align them when you want to —
    `lcars update --engine copilot` records the engine and moves the model with it;
    `lcars update --model '<model>'` sets the model alone.
```

This closes a measured **cost surprise**: a run started
`lcars-ech init --engine copilot` had its engine recorded in `autopilot.json`
and init wrote a claude model anyway, so a mission filed without an explicit
engine would have billed a captain who asked for Copilot only. When the engine
is recorded, init also writes the `workerBin` pin, so no later stage re-guesses
it. `numberOne.enabled` stays `false` — the model seeding changed, not the switch.

## Notes & failure modes

- **Not a git repo** → the script exits with an error. Offer to `git init`.
- **Claude CLI missing** → the script exits non-zero with an install hint. This
  is intentional: LCARS depends on the CLI, so init refuses to half-finish.
- **`gh` missing or no GitHub remote** → local scaffolding still completes; the
  GitHub label step is skipped with a warning, and the user can re-run after
  installing/authenticating `gh`. Re-running only creates the missing labels.
- **Re-running** → existing labels are skipped, `.git/lcars/` is reused, and the
  original `created` timestamp in `config.json` is preserved.

## Implementation

The logic lives in `init.sh` next to this file so it can be exercised directly.
Its behaviour is covered by `tests/lcars-init.test.sh` in the LCARS repo (run
with `bash tests/lcars-init.test.sh`). The skill source lives in `skills/lcars-init/` in the
repo and is symlinked into `~/.claude/skills/` by `./install.sh`; edit the repo
copy, not `~/.claude`. If you change `init.sh`, keep those tests green.
