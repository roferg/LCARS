#!/usr/bin/env python3
"""ech-reconciler.py — re-derive the world from disk each tick and ACT on the difference.

=============================================================================
S465 / E1 / F18 — THE SUPERVISOR ACTS INSTEAD OF ADVISING
=============================================================================

`stalled`, `ech-supervisor.py`, the progress beat and `lcars standup` all
compute the right answer and then WRITE IT SOMEWHERE A HUMAN OR AN AGENT MUST
CHOOSE TO READ. F18 measured the consequence: a `BLOCKED` beat lands in
`autopilot.json` and nothing reads it; the hourly cron runs `stalled`, which
spots it, and writes to a log file nothing opens.

E1 is the ECH's own version of the same fault, and it is why this file exists.
Its only visibility was a `Monitor` that EXPIRES EVERY 30 MINUTES AND MUST BE
RE-ARMED BY HAND. It re-armed five times and then stopped while deep in a chain
of gate work. While it was down one Mission sat at `verify` with no driver and
no gate, one sat at `align`, and three awaited an answer only it could give —
and it went on reporting progress, truthfully as far as it went, while the
machine was quieter than it believed. The captain saw it from his phone first:
*"at some point you just lost and forgot to re-monitor."*

**A SUPERVISOR THAT DEPENDS ON AN AGENT REMEMBERING TO RE-ARM IT IS NOT A
SUPERVISOR.** So this is a RECONCILER, not a reminder. Each tick it re-derives
the world from disk — every Mission's `state.json`, every delegate's last beat,
the lock files, the recorded worker groups — compares it to what the board says
should be true, and acts on the difference. It is STATELESS BETWEEN TICKS BY
CONSTRUCTION: `derive()` opens files and returns a value, holds nothing, and
caches nothing, because any memory it keeps is the thing that decays. The only
thing that survives a tick is `decisions.jsonl`, which is the ladder's durable
attempt record and is RE-READ, never remembered.

=============================================================================
⛔ LIVENESS IS A PROPERTY OF THE WORK, NOT OF THE PROCESS — MEASURED TWICE
=============================================================================

`lcars-dev/s465-orphan-census.txt` holds two real process censuses taken on
2026-12-25. Thirty-seven orphaned mission-health supervisors on one machine.
ALL 37 had ppid 1. ALL 37 still had their mission directory present. The OLDEST
(pid 85740, 6d15h) was the supervisor of the captain's LIVE run on the one
repository this work is forbidden to touch.

  | candidate rule                        | what it does to pid 85740          |
  |---------------------------------------|------------------------------------|
  | "ppid is 1, so it is orphaned"         | KILLS IT. All 37 had ppid 1 — a    |
  |                                        | long-running supervisor is SUPPOSED |
  |                                        | to be reparented.                   |
  | "older than N hours, so it is stale"   | KILLS IT. It was the oldest in the  |
  |                                        | census and the healthiest.          |
  | "its mission dir is gone"              | Fires on NONE of the 37. The most   |
  |                                        | principled-sounding rule detects    |
  |                                        | nothing at all.                     |

And then the answer changed while the evidence did not. The first census was
taken at 17:40 while that run was LIVE. At 18:02 the captain said it was done.
Pid 85740 was IDENTICAL in every respect a reaper can inspect — same command,
same ppid 1, same start time — and only `etime` had advanced. **A reaper run at
17:40 and one run at 18:02 see byte-identical evidence and must reach opposite
verdicts.** Even `autopilot.json`'s mtime had gone quiet at 14:03, nearly four
hours before the run was declared done, so it is a lagging indicator and not a
clock.

AGE, PARENTAGE AND A MISSING DIRECTORY ARE DISQUALIFIED AS LIVENESS TESTS. This
file contains no rule that reads any of them. Grep it: there is no `ppid`, no
`etime`, no elapsed-time threshold on any process, and no `pgrep`/`pkill`/
`killall` anywhere.

=============================================================================
⚠ THE SPLIT THAT RESOLVES THAT CENSUS, AND IT GOVERNS EVERY RUNG BELOW
=============================================================================

**A DESTRUCTIVE ACTION REQUIRES RECORDED OWNERSHIP PROOF PLUS AN OBSERVED FACT.
IT MAY NEVER REST ON A STALENESS INFERENCE.** The only destructive rung here
delegates its entire decision to `lcars-run/worker-reaper.py`, whose table
LEAVES unless the RECORDED reader pid is provably gone and the RECORDED group
leader's start time still matches. This file adds no kill code of its own; it
only generalises the reaper's TRIGGER from "a reader on its way out" to "every
tick", which is S462's own stated gap ("it is not a sweeper").

**A NON-DESTRUCTIVE ACTION MAY USE THE WORK-ADVANCE IDLE TEST** — reclassifying
a state, restarting a seat, raising an escalation — because the cost of a wrong
answer there is a duplicate hire, and a duplicate hire has its own live-owner
veto (`_live_seat_veto`) and the one-attempt ladder on top of it.

Under BOTH halves pid 85740 is untouchable: no recorded worker record names it,
and no rung keys on age or parentage at all.

**AND THE REPO BOUNDARY IS A HARD FILTER, NOT A HEURISTIC.** A root that
resolves into a protected repository refuses the whole tick before anything is
derived (`_protected_repo_veto`). The default list names the captain's live
factory because that census proves a reaper will meet it. Structurally the
reconciler also never reaches outside its own `--root`, so the named filter is
belt and braces rather than the only guard.

=============================================================================
THE RUNGS — row 56's S416 ladder, not a second one
=============================================================================

`ech-supervisor.py` already owns the ladder: one DURABLE attempt per cause per
target per work order, recorded in `decisions.jsonl`, escalate-and-notify once
when a cause cannot be repaired. This file IMPORTS that ladder (`attempt_limit`,
`ledger`, `escalate`, `recovery_state`, `launch_seat`) rather than growing a
rival. The rungs it adds, lowest blast radius first:

  0. RECLASSIFY (F81) — a parent waiting on its own passengers is a `waiting`
     state, not a question. State-only, reversible, no process touched.
  1. REAP — hand the in-scope Mission directories to `worker-reaper.py reap`.
     Its decision table is the authority. The only destructive rung.
  2. RESTART THE SEAT — an OPEN seat past its own recorded beat limit, whose
     Mission is affirmatively ungated, has not advanced inside the idle limit,
     and whose recorded owner is gone.
  3. ESCALATE A DRIVERLESS, UNSTAFFED MISSION — live, ungated, no driver, no
     open sub-ECH. The product refuses the main ECH a build by name ("THE FIRST
     HOLOGRAM NEVER BUILDS"), so minting a seat is a hire with a budget and a
     tier decision in it, and the ladder names it rather than forcing it.
  4. ESCALATE — anything else that differs and cannot be repaired.

AT MOST ONE ACTING REPAIR (rungs 1–3) PER TICK. Reclassifications are applied
together because they signal nothing and start nothing. A tick can therefore
never fan out, and convergence happens across ticks — which is the whole point
of re-deriving instead of remembering. The opposite failure is on the record: a
supervisor relaunching a seat every two minutes for a Mission already at verify,
burning credits and advancing nothing.

`LCARS_RECONCILER_DISABLE=1` turns every tick into a dry run. Kill switch.

WHAT THIS CANNOT PROVE, stated rather than hidden:
  • It cannot reap a worker nobody registered. A worker spawned by hand, or by
    an agent running the CLI directly, has no record and is invisible to it —
    which is exactly why it is not a sweeper and why the 37 orphans in the
    census are not its business.
  • It cannot tell a Mission that is thinking from a Mission that is dead. The
    idle test is a declared threshold on recorded advance, and a long, honest,
    quiet step looks the same. That is why the idle rungs only ADD work and the
    live-owner veto sits in front of the hire.
  • Reclassifying a parent to `waiting` does not touch its GitHub label. The
    reconciler makes no network call, by design; the producer fix in
    `lcars-resolve-logs/resolve-logs.sh` is what stops the label being applied
    in the first place, and a gate raised BEFORE that fix keeps its stale label
    until a verb that already talks to GitHub next touches it.
"""

import argparse
import fcntl
import json
import math
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time


HERE = Path(__file__).resolve().parent
SUPERVISOR = runpy.run_path(str(HERE / "ech-supervisor.py"))
WATCH = runpy.run_path(str(HERE / "watch-progress.py"))
REAPER = str(HERE.parent / "lcars-run/worker-reaper.py")

# The S416 ladder, imported rather than restated.
read = SUPERVISOR["read"]
digest = SUPERVISOR["digest"]
ledger = SUPERVISOR["ledger"]
escalate = SUPERVISOR["escalate"]
identifier = SUPERVISOR["identifier"]
attempt_limit = SUPERVISOR["attempt_limit"]
recovery_state = SUPERVISOR["recovery_state"]
launch_seat = SUPERVISOR["launch_seat"]
process_identity = SUPERVISOR["process_identity"]
save = SUPERVISOR["save"]
snapshot = WATCH["snapshot"]
driver_pid = runpy.run_path(str(HERE.parent / "lcars-run/mission-health.py"))["driver_pid"]

# Stages a Mission can be DRIVEN from. `verify` and `done` are absent on
# purpose: verify is the captain's review gate and done is finished work.
DRIVABLE = {"research", "validate", "plan", "plan-review", "schedule", "implement"}

# The reverify family — the only parent gates F81 may reclassify. A `scope`,
# `cap` or any other escalation is a real question and is never touched.
REVERIFY_KINDS = {"reverify", "reverify-blocked"}


# --- the hard repo filter ----------------------------------------------------
# WRITTEN AS A FILTER AND NOT A HEURISTIC because s465-orphan-census.txt proves
# a reaper will meet one: the oldest process in that census supervised the
# captain's live run in this exact repository, and it was indistinguishable from
# a leftover in every respect a process table can show.
PROTECTED_REPOS = ("~/Projects/runway",)


def protected_repos():
    """The shipped default ALWAYS applies; the environment only ADDS to it.

    ⛔ S465 FIX ROUND 1, F-T1 — THE HARD FILTER WAS ONE EMPTY ENV VAR FROM
    NOTHING. This used to REPLACE the default whenever
    LCARS_RECONCILER_PROTECTED_REPOS was set at all, and `""`, `"   "` and `":"`
    each yielded an EMPTY list. Proven end to end on a fake HOME: with the
    variable unset the tick refused; with `LCARS_RECONCILER_PROTECTED_REPOS=""`
    the SAME board reaped a worker inside the protected repository. Adding one
    repo to the list silently unprotected the captain's live factory, and no
    behavioural test covered the default because every test in the suite set the
    variable. A list you can only ADD to cannot be emptied by an unset-looking
    value, a trailing colon, or a caller who meant to extend it.
    """
    declared = os.environ.get("LCARS_RECONCILER_PROTECTED_REPOS") or ""
    names = list(PROTECTED_REPOS) + declared.split(os.pathsep)
    out = []
    for name in names:
        if not name.strip():
            continue
        try:
            out.append(Path(name).expanduser().resolve())
        except (OSError, RuntimeError):
            continue
    return out


def repo_of(root):
    """<repo>/.git/lcars → <repo>. The reconciler never reaches outside it."""
    return Path(root).resolve().parent.parent


def _protected_repo_veto(repo):
    """→ a sentence when this repo is off limits, else None. REFUSES THE TICK.

    A NAMED VETO SO IT CAN BE ABLATED AND SHOWN TO MATTER. Removing it is what
    the must-NOT-fire control in tests/ech-reconciler.test.sh proves goes red.
    """
    for protected in protected_repos():
        if repo == protected or protected in repo.parents:
            return (f"{repo} is inside the protected repository {protected} — a "
                    "reconciler never acts there, whatever else is true of it "
                    "(s465-orphan-census.txt: its live supervisor was byte-identical "
                    "to a leftover)")
    return None


# --- derivation: every tick, from disk, cached nowhere -----------------------
def advance_at(mission, seats):
    """When this MISSION last advanced, from the files the producers write.

    THE MISSION'S OWN ADVANCE, never the process table. `state.json` moves on
    every stage write, `events.jsonl` on every recorded event, a ticket's
    `result.json` / `.commit-sha` when a chunk lands, and a seat's `lastBeatAt`
    is written by `ech.sh beat` itself. Re-read every tick; nothing is carried.
    """
    latest = 0.0
    paths = [mission / "state.json", mission / "events.jsonl", mission / "pending.json"]
    try:
        paths.extend(sorted((mission / "tickets").glob("*/result.json")))
        paths.extend(sorted((mission / "tickets").glob("*/.commit-sha")))
    except OSError:
        pass
    for path in paths:
        try:
            latest = max(latest, path.stat().st_mtime)
        except OSError:
            continue
    for seat in seats:
        beat = seat.get("lastBeatAt")
        if isinstance(beat, int) and not isinstance(beat, bool):
            latest = max(latest, float(beat))
    return latest


# THE REGISTRY run.sh ACTUALLY WRITES. `run_worker_hang_guarded` registers each
# worker with `LCARS_WORKER_REGISTRY="$MISSION_DIR/.workers"`, and
# `worker_reaper_sweep` sweeps exactly that directory. Sweeping the Mission
# directory itself instead looked right and found NOTHING — `records_under()`
# walks only one level and would also have handed `state.json` to the reaper as
# a candidate record. Measured, not assumed: the first run of this session's own
# suite reaped zero of a planted orphan until the path matched the producer.
WORKER_REGISTRY = ".workers"


def worker_registry(mission):
    return Path(mission) / WORKER_REGISTRY


def worker_records(mission):
    """READ-ONLY: what worker-reaper would decide here. Signals nothing."""
    registry = worker_registry(mission)
    if not registry.is_dir():
        return []
    result = subprocess.run([sys.executable, REAPER, "reap", "--dry-run", str(registry)],
                            capture_output=True, text=True, timeout=60)
    rows = []
    for line in (result.stdout or "").splitlines():
        if line.startswith("WOULD REAP") or line.startswith("LEAVE"):
            rows.append(line.strip())
    return rows


def derive(root, now, job=None):
    """THE WHOLE WORLD, FROM DISK, AS A VALUE. Holds nothing between calls."""
    root = Path(root)
    job = job if job is not None else read(root / "autopilot.json")
    records = snapshot(root)
    seats = {}
    for did, seat in sorted((job.get("delegates") or {}).items()):
        if not isinstance(seat, dict):
            continue
        directory = root / "delegates" / did
        receipt_path = directory / "supervisor-process.json"
        receipt = {}
        if receipt_path.exists():
            try:
                receipt = read(receipt_path)
            except (OSError, ValueError):
                receipt = {}
        seats[did] = {
            "id": did,
            "mission": seat.get("mission"),
            "status": seat.get("status") or "-",
            "open": (directory / "OPEN").is_file(),
            "lastBeatAt": seat.get("lastBeatAt"),
            "createdAt": seat.get("createdAt"),
            "beatLimit": seat.get("beatLimit"),
            "engine": seat.get("engine"),
            "model": seat.get("model"),
            "receipt": receipt,
        }
    missions = {}
    for mid, record in sorted(records.items()):
        mission = root / "missions" / mid
        mine = [s for s in seats.values() if s["mission"] == mid]
        state = {}
        try:
            state = read(mission / "state.json")
        except (OSError, ValueError):
            state = {}
        pending = {}
        if (mission / "pending.json").exists():
            try:
                pending = read(mission / "pending.json")
            except (OSError, ValueError):
                pending = {}
        at = advance_at(mission, mine)
        missions[mid] = {
            "id": mid,
            "stage": record["stage"],
            "gate": record["gate"],
            "state": state,
            "pending": pending,
            "parent": state.get("parentMission"),
            "type": state.get("type"),
            "paused": state.get("paused") is True or (mission / "xo-stop").exists(),
            "driverPid": driver_pid(mission),
            "advanceAt": at,
            "idleSeconds": None if at <= 0 else max(0.0, now - at),
            "seats": [s["id"] for s in mine],
            "workers": worker_records(mission),
            "dir": str(mission),
        }
    for mid, row in missions.items():
        row["children"] = sorted(c for c, other in missions.items()
                                 if other["parent"] == mid and c != mid)
    return {"at": now, "root": str(root), "repo": str(repo_of(root)),
            "missions": missions, "delegates": seats}


# --- the named vetoes. EACH ONE IS A MUST-NOT-FIRE GUARD. --------------------
def _terminal_veto(row):
    """Finished or unreadable work is never a target."""
    if row["stage"] in ("done", "UNKNOWN"):
        return f"Mission {row['id']} is at {row['stage']} — finished or unreadable work is left alone"
    if row["gate"].startswith("BROKEN:"):
        return f"Mission {row['id']} is BROKEN on the board — a reconciler repairs momentum, not records"
    return None


def _gate_veto(row):
    """A Mission behind ANY gate belongs to whoever the gate names."""
    if row["gate"] != "none":
        return (f"Mission {row['id']} is behind the gate {row['gate']!r} — the gate "
                "names its owner and a reconciler never crosses one")
    if row["paused"]:
        return f"Mission {row['id']} is paused or xo-stopped — a deliberate stop is not a stall"
    return None


def _driver_present_veto(row):
    """THE GUARD WHOSE ABLATION IS THE MUST-NOT-FIRE CONTROL.

    A Mission with a live recorded driver is ALREADY MOVING. Removing this is
    exactly the failure on the record — a supervisor relaunching work every two
    minutes for a Mission that already has hands on it.
    """
    if row["driverPid"] is not None:
        return (f"Mission {row['id']} already has a live driver (pid {row['driverPid']}) "
                "— it is moving, and starting a second one is the failure this rung exists "
                "to avoid, not the repair")
    return None


def _idle_veto(row, limit):
    """Recorded advance, re-derived this tick, against a DECLARED threshold."""
    idle = row["idleSeconds"]
    if idle is None:
        return (f"Mission {row['id']} records no advance timestamp at all, so nothing "
                "can be said about whether it is moving — refusing to act on an absence")
    if idle < limit:
        return (f"Mission {row['id']} advanced {int(idle)}s ago, inside the declared "
                f"{int(limit)}s idle limit — it is moving")
    return None


def _live_seat_veto(seat):
    """A seat whose RECORDED owner is still the live process is never re-hired."""
    receipt = seat.get("receipt") or {}
    pid, want = receipt.get("pid"), receipt.get("identity")
    if not isinstance(pid, int) or not want:
        return None
    if process_identity(pid) == want:
        return (f"seat {seat['id']} still has a live recorded owner (pid {pid}) — "
                "refusing a duplicate hire")
    return None


def seat_owns(seat, mid, missions):
    """Does this seat own `mid`? ANCESTRY, the way chunk ownership resolves.

    A seat is minted against a chunk's root Mission, and a logged bug filed
    under that Mission is still that seat's work. Bounded by the number of
    Missions on the board, and it never leaves it.
    """
    current, seen = mid, set()
    while current and current not in seen:
        if current == seat.get("mission"):
            return True
        seen.add(current)
        row = missions.get(current)
        current = row["parent"] if row else None
    return False


def _seat_silent(seat, now, default_limit):
    """→ seconds of silence when this seat is past ITS OWN recorded limit.

    The limit comes from the record the MINTER wrote (`beatLimit`), exactly as
    `ech.sh stalled` reads it, and falls back to the declared default. A seat
    that has never beaten is timed from its mint, and one with no timestamp at
    all is NOT called silent — an absence of evidence is not a verdict to act on.
    """
    if seat["status"] == "done" or not seat["open"]:
        return None
    limit = seat.get("beatLimit")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
        limit = default_limit
    since = seat.get("lastBeatAt")
    if not isinstance(since, int) or isinstance(since, bool):
        since = seat.get("createdAt")
    if not isinstance(since, int) or isinstance(since, bool):
        return None
    if since > now:
        return None
    elapsed = now - since
    return elapsed if elapsed >= limit else None


# --- F81: a parent waiting on passengers is a `waiting` state ----------------
def waiting_on(row, missions):
    """→ the passengers this parent is merely WAITING for, or None.

    F81, MEASURED: a parent waiting for its own children raises an
    `awaitingHuman` gate, so a wait is indistinguishable from a question.
    Answering clears it for a moment, `resolve-logs` reports the children have
    not reached Verify, and the identical gate is re-raised. Three answers,
    three re-raises, nothing a human can say advances it.

    The test is deliberately narrow: the gate must be one of the reverify kinds,
    and NO child may itself be awaiting an answer. A child with a real question
    means the parent's gate IS answerable — through that child — and it stays.
    """
    if row["state"].get("awaitingHuman") is not True:
        return None
    if str((row["pending"] or {}).get("kind") or "") not in REVERIFY_KINDS:
        return None
    pending_children = []
    for cid in row["children"]:
        child = missions.get(cid)
        if child is None or child["stage"] == "done":
            continue
        if child["state"].get("awaitingHuman") is True:
            return None       # a real question lives below; the gate is answerable
        # ⛔ A STOPPED PASSENGER IS NOT A WAIT — S465 FIX ROUND 1, FINDING 1c.
        # `paused` (lcars pause, lcars-xo on a child) and a recorded
        # `failedStage`/`failedReason` with no question of its own
        # (drive_mark_stage_failed) are both SHIPPED AND REACHABLE, and neither
        # advances without a human. Measured: a paused passenger left the parent
        # showing `waiting: …`, the child spared by `_gate_veto` as a deliberate
        # stop, and ZERO findings and ZERO notifications for the whole run — a
        # deadlock nobody was told about. The parent's gate IS answerable here
        # (unpause or re-drive the passenger) and it stays up.
        if child["paused"] or child["state"].get("failedStage") \
                or child["state"].get("failedReason"):
            return None
        if child["stage"] in ("verify", "UNKNOWN") or child["gate"].startswith("BROKEN:"):
            continue
        pending_children.append(cid)
    return pending_children or None


def wait_is_over(row, missions):
    """→ True when a recorded `waitingOn` has nothing left to wait for.

    THE OTHER DIRECTION OF THE SAME LIE. A parent left carrying `waitingOn`
    after its passengers folded shows `waiting:` on the board for finished work,
    and a reconciler that only ever RAISED the wait would have built the stall it
    was written to clear. Cleared when every named passenger has reached verify
    or done, or has a question of its own (which re-gates the parent anyway).
    """
    waiting = row["state"].get("waitingOn")
    if not isinstance(waiting, list) or not waiting:
        return False
    for cid in waiting:
        child = missions.get(str(cid))
        if child is None:
            continue
        if child["stage"] in ("verify", "done"):
            continue
        if child["state"].get("awaitingHuman") is True:
            continue
        return False
    return True


def clear_waiting(root, row, now, dry_run):
    """Drop the recorded wait. STATE ONLY, through the one state writer."""
    if dry_run:
        return {"cleared": False, "dryRun": True}
    state_path = Path(row["dir"]) / "state.json"
    writer = HERE.parent / "lcars-init/lcars-state.sh"
    script = (f'set -eu; . {str(writer)!r}\n'
              f'lcars_state_unset {str(state_path)!r} waitingOn\n'
              f'lcars_state_unset {str(state_path)!r} waitingSince\n'
              'lcars_state_refused && exit 1\nexit 0\n')
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise ValueError("the one state writer REFUSED clearing the wait on "
                         f"{state_path}: {(result.stderr or result.stdout).strip()}")
    return {"cleared": True, "stateWriter": "lcars-init/lcars-state.sh"}


def reclassify_waiting(root, row, children, now, dry_run):
    """Clear the question, record the wait. STATE ONLY — nothing is signalled.

    ⚠ THE WRITE GOES THROUGH THE ONE STATE WRITER, NOT THROUGH `json.dump`.
    S207 made `lcars-init/lcars-state.sh` the single `state.json` field writer
    precisely because eight hand-rolled copies shared one defect, and it is the
    thing that keeps the file in the one-field-per-line shape every sed/awk
    reader in LCARS assumes — a flat `numberOne` object lives on ONE line, and a
    Python rewrite with `indent=2` would silently explode it and break the
    one-line-object editor. So this calls the shipped writer and honours its
    refusal rather than inventing a ninth copy.
    """
    mission = Path(row["dir"])
    state_path = mission / "state.json"
    if dry_run:
        return {"waitingOn": list(children), "applied": False, "dryRun": True}
    writer = HERE.parent / "lcars-init/lcars-state.sh"
    script = (
        f'set -eu; . {str(writer)!r}\n'
        f'lcars_state_unset {str(state_path)!r} awaitingHuman\n'
        f'lcars_state_unset {str(state_path)!r} pendingQuestion\n'
        f'lcars_state_set {str(state_path)!r} waitingOn {json.dumps(json.dumps(list(children)))}\n'
        f'lcars_state_set {str(state_path)!r} waitingSince {int(now)}\n'
        'lcars_state_refused && exit 1\nexit 0\n')
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise ValueError("the one state writer REFUSED the reclassification of "
                         f"{state_path}: {(result.stderr or result.stdout).strip()}")
    # ⛔ THE QUESTION FILE GOES WITH THE QUESTION — S465 FIX ROUND 1, F-T2.
    # This first WROTE a `pending.json` with `kind: "waiting"` while the producer
    # half (`resolve-logs.record_parent_wait`) wrote none, so a wait had a
    # question file or not depending on which half made it. Worse, the file is
    # what `skills/lcars-eeh/stalled-alarms.py` keys "gated" on
    # (`awaitingHuman OR pending.json.exists()`), so leaving one behind
    # SUPPRESSES the "no workers alive and no gate set" alarm this row exists to
    # fire, and every reader of pending.json (lcars-answer, question-triage,
    # gate-mirror, gate-door, lcars status) is handed a question with no
    # questions in it. A wait is `waitingOn` in state.json and NOTHING ELSE.
    try:
        (mission / "pending.json").unlink()
    except OSError:
        pass
    return {"waitingOn": list(children), "applied": True, "pendingRemoved": True,
            "stateWriter": "lcars-init/lcars-state.sh"}


# --- planning ----------------------------------------------------------------
def plan(world, job, limits):
    """→ (reclassifications, repairs, unrepairable). Pure; reads no disk."""
    order = job["workOrder"]["id"]
    missions = world["missions"]
    now = world["at"]
    reclass, repairs, stuck = [], [], []

    for mid, row in sorted(missions.items()):
        children = waiting_on(row, missions)
        if children:
            reclass.append({
                "rung": 0, "action": "reclassify-waiting", "mission": mid,
                "children": children,
                "cause": digest([order, mid, "parent-waiting", children]),
                "why": ("a parent waiting for its own passengers raised an awaiting-human "
                        "gate, so a WAIT was indistinguishable from a QUESTION; no answer "
                        "the captain can give advances it"),
            })
        elif wait_is_over(row, missions):
            reclass.append({
                "rung": 0, "action": "clear-finished-wait", "mission": mid,
                "children": [str(c) for c in row["state"]["waitingOn"]],
                "cause": digest([order, mid, "wait-over", row["state"]["waitingOn"]]),
                "why": ("every passenger this parent records a wait on has reached Verify, "
                        "Done, or a question of its own — the wait is over and leaving it "
                        "on the board would show a stall for finished work"),
            })

    # RUNG 1 — the reap. One sweep, delegated whole to worker-reaper.py.
    sweep = sorted(mid for mid, row in missions.items()
                   if any(line.startswith("WOULD REAP") for line in row["workers"]))
    if sweep:
        repairs.append({
            "rung": 1, "action": "reap-orphaned-worker", "missions": sweep,
            "cause": digest([order, sweep, "reap-orphaned-worker"]),
            "why": ("a recorded worker group's RECORDED reader is gone, so nobody can "
                    "ever read its output — the decision is worker-reaper.py's, on its "
                    "own recorded ownership proof, never on age or parentage"),
            "observed": {mid: missions[mid]["workers"] for mid in sweep},
        })

    # RUNG 2 — RESTART THE SEAT.
    #
    # ⚠ AND THIS IS WHY THERE IS NO `drive` RUNG. The first attempt at this
    # session's third condition ran `ech.sh drive` for a driverless Mission and
    # the product refused it by name: "THE FIRST HOLOGRAM NEVER BUILDS: C01 has
    # no open driving sub-ECH." `work-order.py pickup()` grants a build only to
    # an OPEN driving seat that owns the Mission's chunk, so the main ECH — which
    # is the only actor allowed to reconcile — can never be the driver. The
    # sanctioned way to put hands back on stopped work is therefore to RESTART
    # THE SEAT that owns it, which is this rung, and a Mission with no seat at
    # all is an escalation (rung 3) rather than a verb the ladder may force.
    for did, seat in sorted(world["delegates"].items()):
        row = missions.get(seat["mission"])
        if row is None:
            if seat["open"] and seat["status"] != "done":
                stuck.append((digest([order, did, "seat-off-board"]),
                              f"seat {did} names Mission {seat['mission']!r}, which is not "
                              "on the board — a reconciler cannot place a seat the board "
                              "does not know", f"seat {did}"))
            continue
        # ⚠ SILENCE IS THE WHOLE TRIGGER, AND A SECOND ONE WAS MEASURED DEAD.
        # This rung first carried a separate `seat-driverless` cause — an open
        # seat on a Mission with no driver — and its own test was 50% flaky with
        # "ZERO actions" until the reason came out: `advance_at()` counts a
        # seat's `lastBeatAt` as the Mission advancing, BECAUSE IT IS, so a
        # Mission whose seat is beating is never idle and the two causes
        # collapse into one. A beating seat on a driverless Mission is work in
        # progress and is left alone; a Mission with no seat at all is rung 3.
        # Deleted rather than made to fire, per the three-rounds rule.
        silent = _seat_silent(seat, now, limits["beat"])
        if silent is None:
            continue
        # THE DRIVER TEST IS NOT REPEATED IN THE TRIGGER, AND THAT IS THE POINT.
        # An earlier version wrote `row["driverPid"] is None` here as well as in
        # `_driver_present_veto`, and the duplication made the veto UNABLATABLE:
        # neutering it changed nothing, so the must-not-fire control could not
        # fail and proved nothing. The named vetoes are the ONLY thing that
        # spares a candidate, so each one is load-bearing and each one can be
        # shown to matter by removing it.
        refusal = (_terminal_veto(row) or _gate_veto(row) or _driver_present_veto(row)
                   or _idle_veto(row, limits["idle"]) or _live_seat_veto(seat))
        if refusal:
            stuck.append((digest([order, did, "seat-refused", refusal]),
                          f"seat {did} has been quiet {int(silent)}s but {refusal}",
                          f"seat {did}"))
            continue
        repairs.append({
            "rung": 2, "action": "restart-seat", "delegate": did, "mission": row["id"],
            "cause": digest([order, did, "seat-silent", seat["engine"], seat["model"]]),
            "why": (f"seat {did} has not beaten for {int(silent)}s, past its own recorded "
                    "limit, its Mission has not advanced inside the idle limit, and its "
                    "recorded owner is gone"),
            "observed": {"silentSeconds": int(silent), "seat": seat["id"],
                         "cause": "seat-silent",
                         "idleSeconds": int(row["idleSeconds"])},
        })

    # RUNG 3 — a Mission with no driver, no gate AND NO SEAT. Escalate.
    for mid, row in sorted(missions.items()):
        if row["stage"] not in DRIVABLE:
            continue
        if _terminal_veto(row) or _gate_veto(row) or _driver_present_veto(row) \
                or _idle_veto(row, limits["idle"]):
            continue
        if any(seat_owns(seat, mid, missions) and seat["open"] and seat["status"] != "done"
               for seat in world["delegates"].values()):
            continue      # rung 2 owns this Mission; the seat is the driver
        stuck.append((
            digest([order, mid, "driverless-unstaffed", row["stage"]]),
            f"Mission {mid} is live at {row['stage']} with NO driver, NO gate and NO open "
            f"sub-ECH, and has not advanced for {int(row['idleSeconds'])}s. THE FIRST "
            "HOLOGRAM NEVER BUILDS, so nothing the ladder may do restarts it: a seat has to "
            "be minted (`lcars-ech delegate <unit>`), which is a hire with a budget and a "
            "tier decision in it. Captain required.", mid))

    repairs.sort(key=lambda f: (f["rung"], f.get("mission") or "", f.get("delegate") or ""))
    return reclass, repairs, stuck


# --- acting -------------------------------------------------------------------
def act(root, job, finding, world, children_handles, dry_run):
    """Perform ONE repair. Every branch is a recorded, bounded verb."""
    if finding["action"] == "reap-orphaned-worker":
        paths = [str(worker_registry(world["missions"][mid]["dir"]))
                 for mid in finding["missions"]]
        if dry_run:
            return {"reaped": False, "dryRun": True, "paths": paths}
        result = subprocess.run([sys.executable, REAPER, "reap", *paths],
                                capture_output=True, text=True, timeout=120)
        return {"reaped": True, "output": (result.stdout or "").strip().splitlines(),
                "rc": result.returncode}
    if finding["action"] == "restart-seat":
        root = Path(root)
        recovery_state(root, root / "missions" / identifier(finding["mission"]))
        if dry_run:
            return {"relaunched": False, "dryRun": True}
        receipt = launch_seat(root, job, finding["delegate"], children_handles)
        save(root / "delegates" / finding["delegate"] / "supervisor-process.json", receipt)
        return receipt
    raise ValueError(f"unknown reconciler action {finding['action']!r}")


FINDINGS_NAME = "ech-reconcile-findings.json"
FINDINGS_BUDGET = 400


def findings_path(root):
    return Path(root) / FINDINGS_NAME


def findings(root, stuck):
    """Publish this tick's unrepairable findings for the observer to speak.

    OVERWRITTEN EVERY TICK, NEVER APPENDED. This is a DERIVED VIEW of what was
    just re-read from disk, not a memory of what used to be true — the moment it
    accumulated it would be the decaying state this design refuses to keep. An
    empty tick writes an empty list, so a stale finding can never outlive the
    condition that produced it.
    """
    path = findings_path(root)
    try:
        temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
        temporary.write_text(json.dumps(
            {"at": time.time(),
             "findings": [reason for _, reason, _s in stuck],
             # WHO EACH FINDING IS ABOUT, so a truncated sentence can still name
             # what it had to leave out (F-T3). Carried from the finding, never
             # re-parsed out of its prose.
             "subjects": [subject for _c, _r, subject in stuck]},
            indent=2) + "\n")
        temporary.replace(path)
    except OSError:
        pass          # the ledger is the record; this view is a convenience


def _not_shown(total, subjects, shown):
    """→ the clause that names what truncation dropped, or ''."""
    missing = total - shown
    if missing <= 0:
        return ""
    named = ", ".join(dict.fromkeys(s for s in subjects[shown:] if s))
    if len(named) > 120:
        named = named[:119] + "…"
    return (f" (+{missing} more finding{'' if missing == 1 else 's'} NOT SHOWN"
            + (f", about {named}" if named else "")
            + f"; all of them are in {FINDINGS_NAME})")


def findings_text(root, budget=FINDINGS_BUDGET):
    """→ the findings as one sentence to append to an escalation, or ''.

    ⛔ TRUNCATION IS ALLOWED. SILENCE ABOUT IT IS NOT — S465 FIX ROUND 1, F-T3.
    This joined every finding with " | " and cut the result at the budget with a
    bare string slice. Measured on a five-finding board, the captain's one
    sentence named m-alive and half of m-gone and SILENTLY DROPPED m-main,
    m-unreg and m-zombie — three Missions it had just said he was required for,
    deleted by a slice, with nothing in the message to say so.

    So whole findings only, and the clause that says how many were dropped and
    which Missions they were about is RESERVED BEFORE the body is filled, which
    is why it survives even when not one finding fits.
    """
    try:
        record = json.loads(findings_path(root).read_text())
        rows = [str(row) for row in record.get("findings") or []]
        subjects = [str(row) for row in record.get("subjects") or []]
    except (OSError, ValueError, TypeError, AttributeError):
        return ""
    if not rows:
        return ""
    head = " Reconciler findings: "
    subjects += [""] * (len(rows) - len(subjects))
    shown = 0
    while shown < len(rows):
        candidate = (head + " | ".join(rows[:shown + 1])
                     + _not_shown(len(rows), subjects, shown + 1))
        if len(candidate) > budget:
            break
        shown += 1
    if shown:
        return head + " | ".join(rows[:shown]) + _not_shown(len(rows), subjects, shown)
    note = _not_shown(len(rows), subjects, 1)
    room = budget - len(head) - len(note) - 1
    text = head + (rows[0][:room] if room > 0 else "") + "…" + note
    return text if len(text) <= budget else text[:budget - 1] + "…"


def _row(finding, what, why, observed):
    """ONE ledger row shape, and it shares `ech-recovery` with the S416 ladder.

    DELIBERATELY THE SAME `what`. `attempt_limit()` keys the one-durable-attempt
    bound on `what == "ech-recovery"`, so a reconcile row written under its own
    name would be invisible to the ladder and this file would silently have
    grown a SECOND ladder — the exact thing row 56's S416 says not to build.
    `lane` is what tells the two apart in the ledger; the BOUND is shared.
    """
    entry = {"what": what, "lane": "reconcile", "cause": finding["cause"],
             "rung": finding["rung"], "action": finding["action"],
             "why": why, "observed": observed}
    if finding.get("mission"):
        entry["mission"] = finding["mission"]
    if finding.get("delegate"):
        entry["delegate"] = finding["delegate"]
    return entry


def _subject(finding):
    """Who a finding is ABOUT, so a truncated sentence can still name it (F-T3).

    Carried from the finding itself. Re-parsing it back out of the finding's
    prose would be a second source of truth for something already recorded.
    """
    return str(finding.get("mission") or finding.get("delegate")
               or ", ".join(finding.get("missions") or []) or "-")


def attempt(finding, observed):
    return _row(finding, "ech-recovery", finding["why"], observed)


def outcome(finding, why, observed):
    return _row(finding, "ech-recovery-result", why, observed)


def tick(root, args, journal, children_handles, may_escalate=True):
    """ONE reconciliation. Derives, compares, acts, and keeps nothing."""
    root = Path(root)
    repo = repo_of(root)
    refusal = _protected_repo_veto(repo)
    if refusal:
        print(f"reconcile: REFUSED — {refusal}", flush=True)
        return 0
    dry_run = bool(args.dry_run) or os.environ.get("LCARS_RECONCILER_DISABLE") == "1"
    if os.environ.get("LCARS_RECONCILER_DISABLE") == "1":
        print("reconcile: LCARS_RECONCILER_DISABLE=1 — every decision below is a DRY RUN; "
              "nothing is signalled, started or written", flush=True)
    job = read(root / "autopilot.json")
    if job["workOrder"].get("endedAt"):
        print("reconcile: the work order has ended; recovery permission expired", flush=True)
        return 0
    now = time.time()
    world = derive(root, now, job)
    limits = {"idle": args.idle_seconds, "beat": args.beat_seconds}
    reclass, repairs, stuck = plan(world, job, limits)
    acted = 0

    for finding in reclass:
        bound = attempt_limit(root, finding["cause"], {"progressSeconds": args.idle_seconds})
        if bound:
            if bound[1]:
                stuck.append((bound[0], bound[1], _subject(finding)))
            continue
        row = world["missions"][finding["mission"]]
        ledger(root, attempt(finding, {"children": finding["children"], "gate": row["gate"]}))
        if finding["action"] == "clear-finished-wait":
            result = clear_waiting(root, row, now, dry_run)
            said = ("the recorded wait is gone; the parent's own gate is what speaks for "
                    "it now")
        else:
            result = reclassify_waiting(root, row, finding["children"], now, dry_run)
            said = ("the parent now records a WAIT, not a question; no answer is asked "
                    "for and the passengers are what must move")
        ledger(root, outcome(finding, said, result))
        acted += 1

    for finding in repairs:
        bound = attempt_limit(root, finding["cause"], {"progressSeconds": args.idle_seconds})
        if bound:
            if bound[1]:
                stuck.append((bound[0], bound[1], _subject(finding)))
            continue
        ledger(root, attempt(finding, finding.get("observed", {})))
        try:
            result = act(root, job, finding, world, children_handles, dry_run)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            # A REFUSAL IS AN OUTCOME, NOT A CRASH. The product refusing a verb
            # is the system working: the attempt is spent, the sentence goes to
            # the captain, and the tick ENDS NORMALLY so the next one still
            # reconciles everything else. Returning non-zero here would have
            # made one unrepairable cause look like a broken reconciler.
            reason = f"Reconcile refused; captain required: {error}"
            ledger(root, outcome(finding, reason,
                                 {"outcome": "refused", "error": str(error)}))
            if may_escalate:
                escalate(root, journal, finding["cause"], reason, finding.get("observed", {}))
            # ⚠ NOT AN EARLY RETURN. The first version returned here, and the
            # published findings view was then left holding the PREVIOUS tick's
            # answer — a stale finding outliving its cause, which is the decaying
            # state this whole design exists to refuse. The tick falls through to
            # `findings()` below so the view is always this tick's.
            acted += 1
            break
        ledger(root, outcome(finding, "the difference was acted on; no verdict was changed",
                             result))
        acted += 1
        break           # AT MOST ONE ACTING REPAIR PER TICK. A tick never fans out.

    # ⛔ WHAT IT CANNOT REPAIR GOES TO THE CAPTAIN THROUGH THE OBSERVER'S ONE
    # VOICE, NOT THROUGH A SECOND PING — MEASURED, BY IDENTIFIER.
    #
    # These findings first raised their own escalations, and
    # tests/ech-supervisor.test.sh went red on two identifiers:
    # test_lcars_observation_bug_escalates_once_without_patching_it and
    # test_looping_top_beats_are_not_forward_progress, both 2 != 1. The reason is
    # not a bug in either half — it is that the reconciler's "this Mission is
    # idle and unstaffed" and the observer's "no progress for progress_seconds"
    # are THE SAME FAULT measured two ways, on the same threshold, and they race.
    # Two pings for one stalled run is the failure this row is named after.
    #
    # So the findings are RECORDED where the observer's existing escalation
    # reads them (`recover()` appends them to its fallback sentence), which means
    # the captain still gets them — once, in the message he was already going to
    # receive, now with the specific Mission named instead of a generic stall.
    # That is the opposite of F18's fault: not a log nobody opens, but the one
    # message he does open, made specific.
    findings(root, stuck)
    for cause, reason, subject in stuck:
        ledger(root, {"what": "ech-reconcile-finding", "cause": cause, "rung": 3,
                      "lane": "reconcile", "action": "escalate-via-observer",
                      "why": reason, "subject": subject,
                      "observed": {"repo": world["repo"]}})
    if not acted and not stuck:
        print("reconcile: the board and the disk agree — ZERO actions", flush=True)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--idle-seconds", type=float, default=1800)
    parser.add_argument("--beat-seconds", type=float, default=1800)
    parser.add_argument("--interval", type=float, default=60)
    parser.add_argument("--loop", action="store_true")
    args = parser.parse_args(argv)
    for value in (args.idle_seconds, args.beat_seconds, args.interval):
        if not math.isfinite(value) or not 0 < value <= 86400:
            print("reconcile: thresholds must be finite seconds in (0, 86400]", file=sys.stderr)
            return 2
    if os.environ.get("LCARS_ECH_AS", "") not in ("", "main") or os.environ.get(
            "LCARS_ECH_CALLER", "") not in ("", "main") or os.environ.get("LCARS_WORKER_ROLE"):
        print("reconcile: only the top ECH may reconcile; delegates report upward",
              file=sys.stderr)
        return 2
    journal_path = args.root / "ech-supervisor.json"
    children = []
    try:
        # ONE RECONCILER PER ROOT. Two would each see the other's half-applied
        # repair as a difference and act on it again — the fan-out this design
        # refuses. The LADDER is durable in `decisions.jsonl`, which `ledger()`
        # flocks; this lock only stops two ticks overlapping.
        with (args.root / "ech-reconciler.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print("reconcile: another reconciler already owns this root", file=sys.stderr)
                return 1
            while True:
                journal = read(journal_path) if journal_path.exists() else {}
                journal.setdefault("progressedAt", time.time())
                status = tick(args.root, args, journal, children)
                if not args.loop:
                    return status
                time.sleep(args.interval)
    except KeyboardInterrupt:
        return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"reconcile: NOT RECONCILING: {error}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
