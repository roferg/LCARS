# tests/lib — shared test EQUIPMENT (not rigs)

A clone of LCARS has to stay testable (`CLAUDE.md`'s golden rule), so this is
the one place under `tests/` that carries executable helpers besides the
suites themselves.

## `MANIFEST` is the source of truth, not this table

`tests/lib/MANIFEST` is a **closed allow-list**: `tests/no-rigs.test.sh`
refuses any tracked path under `tests/lib/` that has no row in it, so a rig
cannot be smuggled in by dropping it beside the equipment. **A new file here
fails the build until you add a row.** That friction is the point.

The gate also checks each row's git mode and its `status` column, so the
inventory below cannot drift the way it did before: the earlier version of
this README stated a flat rule — *"everything here is sourced or exec'd by a
shipped suite"* — that three of its own entries did not meet, and nothing
checked the claim.

| file | status | who needs it |
|---|---|---|
| `cage.py` | exercised | `harness`, `lcars-eeh`, `lcars-xo-observe`, `lcars-xo-press`, `lcars-xo-phone`, `lcars-xo-evidence`, `lcars-xo-render-gate` |
| `temp.sh`, `temp_guard.py` | exercised | shell suites — checked allocation and safe EXIT cleanup; `temp-safety` proves both boundaries |
| `temp-safety.test.py` | exercised | `temp-safety` — bounded destructive regression in a nested disposable detached checkout |
| `drive-rig.sh` | exercised | `establish-vision`, `foundation-gate` (was `tests/drives/s182/rig.sh`) |
| `real-worker.sh` | exercised | `real-worker-resolution` |
| `evaluate_prompt_guard.py` | exercised | `lcars-xo-drives`, `lcars-xo-eyes` — the load-bearing headings of the Number One evaluate prompt |
| `home_marks_guard.py` | exercised | `lcars-xo-selfrun` — every `"HOME": "…"` in every live-check checklist is a mark the fence takes |
| `landing_forbidden_cures.py` | exercised | `lcars-xo-landing` — the landing-rail cures a diff may not use |
| `optional_runner.py` | exercised | `optional-runner`, `gate-execution-findings`, `settings-findings` — shared optional dependency preflight |
| `phone-mkfixture.py` | exercised | `lcars-xo-phone` (was `tests/drives/s213/phone/mkfixture.py`) |
| `ptyrun.py` | exercised | `harness` |
| `stdin_guard.py` | exercised | `harness` (reached as `"$DIR/lib/stdin_guard.py"`, not by full path) |
| `shims/holodeck/copilot`, `shims/deploy-watcher/copilot`, `shims/align-heal-faultinj/copilot` | exercised | `lcars-worker-guard` — committed CLI stubs the worker guard must ALLOW |
| `shims/holodeck/claude`, `shims/deploy-watcher/claude` | **unused** | the claude half of each shim pair. **No suite runs these.** Kept because engines are separate end-to-end paths in LCARS and a copilot stub without its claude sibling is half a fixture — but they are exercised by nobody today, and the manifest says so out loud. |
| `README.md`, `shims/holodeck/README.md` | doc | documentation, not scanned either way |

## Suite temporary directories and EXIT cleanup

Source `lib/temp.sh` before creating fixtures. Allocate the suite root with
`test_temp_dir TMPROOT [template]`, then use
`trap 'test_cleanup "$TMPROOT"' EXIT`. `test_temp_file LIB [template]`
provides the same checked allocation for a regular temporary file (remove that
file with `rm -f`, never recursive directory cleanup). These functions assign
the named variable in the calling shell, rather than a command substitution:
a failed `mktemp`, empty result, wrong result type, or invalid explicit `TMPDIR`
exits the suite immediately, even without `set -e`.

The independent cleanup guard rechecks the target at EXIT. It refuses empty
paths, filesystem root, home, non-directories, directory symlinks, the current
working directory and its ancestors, Git metadata (including bare repositories),
and directories containing a repository or any `.git` marker, including a
worktree's `.git` file. Scan failures refuse cleanup rather than assume safety.
An unregistered unsafe target is left entirely untouched.

**Git fixtures need a different lifecycle from ordinary temporary files.**
Removing a directory containing a `.git` is forbidden even when a test created
it. Renaming `.git` to hide it from the guard is not a solution. The allocation
function therefore records the exact canonical directories it created in the
current shell. For these owned roots only, cleanup can prune repository-free
sibling branches while preserving whole repository fixtures and their ancestor
directories. It never recursively removes a protected repository. This ownership
check is an additional guard on partial fixture cleanup, not an exemption from
the unsafe-target checks. Ordinary repository-free roots are removed completely.
Roots containing Git fixtures necessarily remain, with an explicit `retained
Git fixtures` message; externally produced, unregistered Git fixtures are
refused wholesale. Metadata must be retained for inspection or managed by a
separate explicit fixture lifecycle, not silently deleted by an EXIT trap.

`temp-safety.test.sh` is separate from the PTY/hang harness so destructive
filesystem regressions stay fast, focused, and independently caged. Its most
important probe runs the actual `lcars-eeh.test.sh` with a bad `TMPDIR` inside a
nested detached disposable checkout, retaining evidence outside that checkout.
It also tests cleanup through shell EXIT traps (unsafe `rm` is intercepted),
ordinary cleanup on both successful and failing exits, and Git-preserving
owned-fixture pruning. Run it **only in a disposable copy**, with an explicitly
created relative `TMPDIR`, under `python3 tests/lib/cage.py 70`.

## Equipment vs rig

A **rig** is one session's drive harness. Rigs are **not** committed to this
repo (captain's ruling, 2026-09-25) — they live in `lcars-dev/tests/drives/`,
and `tests/no-rigs.test.sh` fails the build if one reappears here under any
name. The dividing line is *declaration*, not a guess from the filename: if
it has a row in `tests/lib/MANIFEST` it is equipment, if it has a row in
`tests/fixtures/MANIFEST` it is fixture data, and everything else tracked
under `tests/` must be a `*.test.sh` suite or `run.sh`. Anything else is
refused by default.

`tests/fixtures/` is a **second closed inventory**, with its own manifest —
it was not always. It used to be open, with one narrow refusal on the exec
bit, and a fresh tester walked 120 real rig files through it at mode 644
while the gate printed the clean-tree tally: a rig script at 644 runs
perfectly under `bash`, and the recorded `.json`/`.log` artefacts that were
the actual bulk of the original 109 MB are inert data no exec-bit rule can
ever reach. So **a new fixture fails the build until you add a row to
`tests/fixtures/MANIFEST`**, exactly as a new file here does. The manifest
declares a mode as well as a path, so an executable or a symlink planted at
a declared path is still refused.

## Optional runners: unavailable is SKIPPED, not PASS or FAIL

Use `runner_available` from `lib/optional_runner.py` before an optional runner's
fixtures or assertions. Supply the case name, executable, dependency, actionable
remedy (including its interpreter-selection environment variable), a `results`
list, and the importable `module` when needed. It returns `True` only when the
runner is available. Otherwise it prints `SKIPPED` with the reason and remedy
and appends a record with `skipped=True`, separate from passes and failures.
Include those records in the suite's skipped count, not its failure exit status.
Once available, run the real assertions unchanged; a product failure is not a
reason to skip. Do not duplicate this preflight in individual suites or use
session-scratch interpreter paths as defaults.

## `cage.py` — the one gotcha worth knowing

It is the process-group hang cage: `start_new_session=True`, `killpg` on
timeout, `stdin=DEVNULL`, and it prints `ELAPSED` so a fast pass is
distinguishable from a kill.

```
python3 tests/lib/cage.py 420 bash tests/<name>.test.sh
```

**It exits what the caged process did (S289).** A child that exits N makes the
cage exit N; a child killed by signal N gives 128+N; a child that outran the
deadline gives **124** (`timeout(1)`'s convention), so a FAILING suite and a
suite that outran its budget are distinguishable by a caller. So
`cage … && <next step>` can be trusted, which is the point: unattended is
exactly where nobody reads the printed line.

**It used to exit 0 on every path** — pass, fail and hang alike — so a red suite
read as a pass to anything keyed on the status, and the docs here told you to
parse the text instead. That is no longer necessary; the text is still there and
still authoritative about WHICH case it was (`EXIT <n>` vs
`*** TIMED OUT — exceeded the <d>s deadline ***`), because 124 as a status
cannot tell a deadline from a child that exits 124 on its own. Read the status
for pass/fail; read the first line for which.
