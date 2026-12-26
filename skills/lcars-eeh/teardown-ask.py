#!/usr/bin/env python3
"""teardown-ask.py — the run ASKS before it erases what it did, and never erases unasked.

=============================================================================
S472 — AUTOMATIC TEARDOWN IS THE BUG, AND THAT IS THE WHOLE POINT
=============================================================================

Filed 2026-12-25 on the captain's own proposal, after phase 2 of `runway`
finished and left 14 processes and 7 mission worktrees standing:

    "when it hits the goal that it was supposed to do, it requests if it
     should clean up and tear everything down so that way it's all nice and
     clean, and then the human can basically say yep go for it, or hey I
     think there's still some gaps."

THE ORCHESTRATOR'S FIRST INSTINCT WAS "HAVE THE FACTORY CLEAN UP AFTER
ITSELF". That is wrong, and this row's premise says why: **teardown destroys
the evidence that the run was wrong about being finished.** 52.8% of frontier
agents explicitly claim completion on incomplete runs. An agent that cleans up
the moment it BELIEVES it is done erases the worktrees, logs, screenshots and
process state that are the only means of discovering the claim was false. On
2026-12-25 the seven leftover worktrees in `runway` were the SOLE surviving
record of what phase 2 actually did.

So the ask is not politeness. It is the only thing standing between "I think
I'm finished" and "the proof is gone."

=============================================================================
⚠ THE THREE BOUNDS, AND EACH ONE IS A MEASURED INCIDENT, NOT A PREFERENCE
=============================================================================

  1. THE ASK MUST NOT BLOCK, AND TEARDOWN MUST NEVER FIRE ON A TIMEOUT.
     Three unattended nights died at a modal dialog nobody was awake to
     answer, most recently 4h15m on 2026-10-03. So `raise` and `offer`
     RETURN IMMEDIATELY and always exit 0; nothing here ever reads stdin,
     and nothing here ever sleeps. UNANSWERED MEANS EVERYTHING STAYS
     STANDING and the run carries on or parks normally.

     ⛔ AND THERE IS NO CLOCK IN THE RELEASE PATH AT ALL. Not a deadline, not
     a grace period, not an "assume yes after N hours". `release` reads
     exactly one field — the recorded answer — and the passage of time can
     never write it. A TIMEOUT THAT REAPS IS STRICTLY WORSE THAN NO FEATURE:
     it is automatic teardown with a delay, which is the thing this file
     exists to prevent. `test_no_timeout_*` proves it by moving the recorded
     clock a hundred years and asserting the refusal is unchanged.

  2. IT MUST SURVIVE THE RUN THAT RAISED IT. The 2026-12-25 leftovers
     outlived their parents by SIX DAYS, every one reparented to init. So the
     request cannot live in the exiting process's memory: it is A RECORD ON
     DISK (`autopilot/teardown-request.json`) that the NEXT verb finds and
     offers. That is row 62's outbox shape used correctly for once, rather
     than discovered missing.

  3. IT IS NOT A QUESTION, AND IT MUST NOT BECOME ONE. A run-wide question
     (`mission: "-"`) makes `ech.sh`'s `run_wide_question_exists` replace
     "ALSO RUNNABLE" with "NOTHING ELSE IS OFFERED" and makes
     `stalled-alarms.blocking()` suppress the driverless lane for every
     Mission on the board. S467 parked a whole run exactly that way. A
     teardown ask is answerable ONLY by the captain, so filing it as a
     question would turn every night he sleeps through into a stop. It
     therefore lives in its OWN file, is read by its OWN verb, and parks
     nothing: `build_plan`'s line 1 is untouched and no hold row is added.

=============================================================================
⛔ THE INVENTORY — MEASURED AGAINST THE REAL CORPUS BEFORE A LINE WAS WRITTEN
=============================================================================

The session doc asked whether the `runway` leftovers carry `worker-reaper.py`
records at all, and said to MEASURE IT FIRST. Measured 2026-12-26, read-only,
fixed-depth globs over `~/Projects/runway` (127 mission directories):

  * `missions/*/.workers` — THE REAPER'S REGISTRY — DOES NOT EXIST ANYWHERE.
  * The reaper is NOT INSTALLED AT ALL: `~/.claude/skills/lcars-run` resolves
    to `~/Projects/lcars/skills/lcars-run` (main @ c82cb934), which has no
    `worker-reaper.py` and whose `run.sh` contains ZERO references to
    `worker_reaper`. S462's reaper lives only on `fix/row62-routing`. The
    code that produced the leftovers had no reaper in it whatsoever.

So the reaper is structurally blind to them, as the doc suspected. BUT THE
DOC'S PROPOSED FALLBACK — "build the inventory by walking the mission tree" —
WAS MEASURED TOO, AND IT IS ALSO BLIND, which is the finding this file is
built around:

  * 14 processes reference `runway` (8 with ppid 1, 6 their children).
  * 12 of the 14 execute out of
    `missions/lcars-20261219-018-6a71/worktrees/t-002/...` and
    `missions/lcars-20261219-021-6a71/worktrees/t-001/...` —
    AND BOTH OF THOSE MISSION DIRECTORIES NO LONGER EXIST.
  * The 7 leftover worktrees belong to a THIRD mission entirely,
    `lcars-20261223-005-6a71` (t-003/006/007/010/015/016/017, ~3.2 GB), whose
    `state.json` reads `review: merged`, PR 729 MERGED — which is S473's
    delegated-merge dependency, live, on his disk.

  ⛔ THE PROCESS SET AND THE WORKTREE SET ARE DISJOINT. Walking the mission
  tree finds the 7 worktrees and ZERO of the 14 processes. Reading reaper
  records finds nothing at all. NEITHER SOURCE NAMED IN THE BRIEF CAN BUILD
  THIS INVENTORY.

Hence THREE sources, and every entry says which one found it:

  `ledger`     — what the run RECORDED AT CREATION TIME
                 (`autopilot/teardown-ledger.jsonl`). ORCHESTRATION.md's
                 "record, don't infer". THIS IS THE ONLY SOURCE THAT SURVIVES
                 ITS MISSION DIRECTORY BEING DELETED, and therefore the only
                 one that could ever have seen those 12.
  `tree`       — `missions/*/worktrees/*` at FIXED DEPTH. No recursive walk:
                 one timed out against his repo on 2026-12-25.
  `run-record` — `autopilot.json`'s `liveChecks.<m>.worktree` / `.evidence`,
                 which is also where S464's done-line verdicts come from.

AND WHAT THE INVENTORY CANNOT SEE IS NAMED IN THE ASK ITSELF, under `blind`.
An absence of evidence is a RED, not a pass — so a ledger that recorded
nothing says "nothing was recorded", out loud, in the text the captain reads,
rather than presenting an empty list as a clean bill of health.

=============================================================================
⚠ THE DESTRUCTIVE HALF IS THE SMALLEST THING IN THIS FILE, DELIBERATELY
=============================================================================

`release` is the ONLY verb that destroys anything, and it refuses unless an
answer of `release` is recorded by a human hand. Its guards, each of which is
a rule this project paid for:

  * NEVER BY NAME AND NEVER BY PATTERN. There is no `pgrep`, no `pkill`, no
    command-text match. The only thing signalled is a process group id the
    LEDGER RECORDED ITSELF, whose leader's pid, pgid AND absolute start time
    still match the record (worker-reaper.py's ownership proof — a reused pid
    can never be killed on a stale record).
  * A PATH IS REFUSED UNLESS IT IS NON-EMPTY, ABSOLUTE, AND UNDER THE
    RECORDED RUN ROOT. S471's implementor destroyed its own fixtures with an
    empty variable; this file is ABOUT destruction, so the empty case is
    refused first and by name.
  * `~/Projects/runway` IS REFUSED OUTRIGHT, wherever it appears — AND THAT
    SENTENCE WAS ONCE A CLAIM THIS FILE DID NOT HOLD. It covered paths only;
    the process loop read pid, pgid and lstart and never consulted the filter
    at all, and a sleeper recorded with a `cwd` inside a protected runway was
    shown in the ask with that cwd and then signalled TERM. It now covers BOTH
    halves: a process whose recorded cwd, repo or argv resolves into a
    forbidden prefix is NAMED AS REFUSED in the ask and is never signalled.
    The comparison is case-insensitive where the filesystem is (three case
    variants reached the same inode and all three were ALLOWED), and the
    prefixes are resolved the same way the candidate is (under a symlinked
    `$HOME` the added prefix could never match anything).
    ⚠ THE HONEST LIMIT: this is a path-prefix filter. A bind-style second path
    to the same inode is NOT refusable by any filter of this shape, and
    nothing here claims otherwise.
  * `LCARS_TEARDOWN_DISABLE=1` turns every release into a dry run.

Verbs:
    record   --root R --kind process|worktree|evidence --path P [--pid N]
             [--pgid N] [--mission M] [--argv A]   the run records what it made
    inventory --root R [--json]   build it; signal nothing, destroy nothing
    raise    --root R [--goal G]  write the ask to disk; destroy nothing
    offer    --root R             print a pending ask; always exit 0
    answer   --root R --release|--gaps [--note N]   the captain's answer
    repair   --root R             clear an UNREADABLE ask; destroys nothing
    release  --root R [--dry-run] act, and ONLY on a recorded `release`
"""

from datetime import datetime, timezone
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import signal
import subprocess
import sys

SCHEMA = "lcars-teardown-request-v1"
REQUEST_NAME = "teardown-request.json"
LEDGER_NAME = "teardown-ledger.jsonl"
LOCK_NAME = "teardown-release.lock"


def _forbidden_prefixes():
    """The one repository this row may never touch, in any direction.

    ⛔ IT IS RESOLVED FROM THE PASSWD DATABASE, NOT FROM `$HOME`, AND THAT IS A
    DEFECT THIS SESSION'S OWN SUITE CAUGHT. The first version read
    `Path.home()`, which reads `$HOME` — so any caller that redirects `$HOME`
    (every suite in this tree does, and so does any sandbox) silently RELOCATED
    the guard, and the captain's `runway` stopped being protected at all. A hard
    filter an environment variable can move is not a hard filter. Both forms are
    forbidden now, so redirecting `$HOME` can only ever ADD a protected prefix.
    `clock_safety.real_clocks()` reads passwd for exactly this reason.
    """
    prefixes = []
    try:
        prefixes.append(str(Path(pwd.getpwuid(os.getuid()).pw_dir) / "Projects/runway"))
    except (KeyError, OSError):
        pass
    prefixes.append(str(Path.home() / "Projects/runway"))
    return tuple(dict.fromkeys(prefixes))


FORBIDDEN_PREFIXES = _forbidden_prefixes()

# ⛔ THIS FILESYSTEM DOES NOT DISTINGUISH CASE, AND A HARD FILTER THAT DOES IS
# NOT A HARD FILTER. MEASURED 2026-12-26: `~/Projects/RUNWAY/...`,
# `~/Projects/Runway/...` and `~/PROJECTS/runway/...` all reach THE SAME INODE
# here, and all three were ALLOWED while the lowercase spelling was REFUSED.
# `os.path.realpath` does not canonicalise case on macOS, so the comparison has
# to. OVER-REFUSING IS THE SAFE DIRECTION and under-refusing is the incident, so
# this is on for every platform whose filesystem is case-insensitive by default.
_CASE_BLIND_FS = sys.platform in ("darwin", "win32")


def _canon(text):
    """ONE spelling of a path, FOR COMPARISON ONLY AND NEVER FOR REMOVAL.

    Trailing slashes dropped and case folded where the filesystem folds it.
    Nothing is ever removed through this spelling: `release()` removes the path
    exactly as it was recorded, and this only decides whether it may.
    """
    out = str(text or "")
    while len(out) > 1 and out.endswith("/"):
        out = out[:-1]
    return out.casefold() if _CASE_BLIND_FS else out


def _resolved_forbidden():
    """{comparison spelling: THE SPELLING TO SHOW HIM} for every forbidden prefix.

    ⛔ THE PREFIX IS RESOLVED THE SAME WAY THE CANDIDATE IS, AND THAT IS A DEFECT
    THE FRESH TESTER CAUGHT. `_path_is_releasable` resolved the candidate with
    `realpath` but compared it against the prefix AS GIVEN — so under a symlinked
    `$HOME` the added prefix pointed at the link and the candidate at the target,
    and the two could never match. The claim that "redirecting $HOME can only ADD
    protection" is FALSE for a symlinked redirect: it adds a prefix that matches
    nothing. Both spellings are kept, because keeping both can only ever refuse
    more.
    """
    out = {}
    for prefix in FORBIDDEN_PREFIXES:
        out.setdefault(_canon(prefix), prefix)
        try:
            out.setdefault(_canon(os.path.realpath(prefix)), prefix)
        except OSError:
            pass
    return out


def _forbidden_prefix_of(path):
    """The forbidden prefix `path` lies under — AS GIVEN OR AS RESOLVED — or None.

    ⚠ THE HONEST LIMIT, STATED SO NOBODY OVERCLAIMS IT: this is a PATH-PREFIX
    filter. A bind-style second path to the same inode — a mount, a firmlink —
    resolves to a different prefix and is NOT refusable by any filter of this
    shape. Case folding and prefix resolution close the two spellings that DO
    resolve the same way; they do not make the filter inode-aware.
    """
    if not str(path or "").strip():
        return None
    spellings = [_canon(path)]
    try:
        spellings.append(_canon(os.path.realpath(str(path))))
    except OSError:
        pass
    for forbidden, shown in _resolved_forbidden().items():
        for spelling in spellings:
            if spelling == forbidden or spelling.startswith(forbidden + "/"):
                return shown
    return None


def _forbidden_prefix_in_text(text):
    """A forbidden prefix NAMED ANYWHERE inside free text, e.g. a recorded argv.

    An argv is not a path, so it is searched rather than resolved: a worker whose
    command line mentions the captain's runway at all is one his runway owns.
    """
    hay = _canon(" ".join(str(text or "").split()))
    for forbidden, shown in _resolved_forbidden().items():
        if forbidden and forbidden in hay:
            return shown
    return None


def _path_key(path):
    """ONE inventory key per directory, however it happened to be spelled.

    ⚠ `seen_paths` used to dedupe on the RAW STRING, so `/a/b` and `/a/b/` were
    different keys: one directory appeared TWICE, attributed to two different
    sources at once, and the ask reported `2 worktree(s) [20 KB]` for a single
    10 KB directory. A deduper that misses the commonest spelling difference in
    a recorded path is a miscount presented to him as an inventory.
    """
    text = str(path or "")
    try:
        return _canon(os.path.realpath(text))
    except OSError:
        return _canon(text)


class Refused(Exception):
    """A refusal is a sentence a human can act on, never a traceback."""


def stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {} if default is None else default


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(tmp, path)


def read_request(root):
    """The ask on disk AS A MAPPING, plus a sentence if it is not one.

    ⛔ A REFUSAL IS A SENTENCE A HUMAN CAN ACT ON, NEVER A TRACEBACK — this
    file's own rule, broken by this file. MEASURED 2026-12-26: a top-level
    `null` or `[1,2,3]`, or an `answer` that is a string, a list or an int, made
    `gate()` and `answer()` die on `AttributeError` at lines 748/750.

    ⚠ AND THE SILENT HALF WAS WORSE THAN THE TRACEBACK. `pending()` read a
    truthy non-dict `answer` as "already answered", so `offer` PRINTED NOTHING:
    the ask vanished from `next`, no verb cleared or repaired it, the leftovers
    stayed standing and the captain was never told an ask existed. That is this
    row's recurring class — the factory holding the one signal that explains a
    failure and saying nothing — on the boundary where saying nothing leaves
    3.2 GB of evidence in limbo. So a malformed ask is REFUSED WITH A SENTENCE
    and KEPT VISIBLE, with `teardown repair` as the route out.
    """
    path = request_path(root)
    if not path.exists():
        return {}, None
    try:
        raw = json.loads(path.read_text())
    except OSError as exc:
        return {}, (f"the teardown request at {path} could not be read ({exc}). "
                    "NOTHING WAS DESTROYED.")
    except ValueError as exc:
        return {}, (f"the teardown request at {path} is not readable JSON ({exc}). "
                    "NOTHING WAS DESTROYED.")
    if not isinstance(raw, dict):
        return {}, (f"the teardown request at {path} is a "
                    f"{type(raw).__name__}, not an object, so it names no answer "
                    "and no inventory. NOTHING WAS DESTROYED.")
    recorded = raw.get("answer")
    if recorded is not None and not isinstance(recorded, dict):
        return raw, (f"the teardown request at {path} records an `answer` that is a "
                     f"{type(recorded).__name__} ({recorded!r}), not the object "
                     "`teardown approve` writes, so there is no answer to act on. "
                     "NOTHING WAS DESTROYED.")
    return raw, None


def apdir(root):
    return Path(root) / "autopilot"


def request_path(root):
    return apdir(root) / REQUEST_NAME


def ledger_path(root):
    return apdir(root) / LEDGER_NAME


def lock_path(root):
    return apdir(root) / LOCK_NAME


# --- the ONE place a process is observed -------------------------------------
# pid, pgid and absolute start time for ONE pid. No name, no command, no
# pattern: the pid is supplied, never discovered. Lifted deliberately from
# worker-reaper.py so there is one ownership proof in this tree and not two.
def ps_fields(pid):
    try:
        out = subprocess.run(["ps", "-o", "pid=,pgid=,lstart=", "-p", str(int(pid))],
                             capture_output=True, text=True, timeout=20)
    except (ValueError, OSError, subprocess.SubprocessError):
        return None
    line = (out.stdout or "").strip()
    if not line:
        return None
    parts = line.split(None, 2)
    if len(parts) < 3:
        return None
    try:
        return {"pid": int(parts[0]), "pgid": int(parts[1]), "lstart": parts[2].strip()}
    except ValueError:
        return None


def size_kb(path):
    """Bytes a directory holds, as KB, WITHOUT a recursive shell-out.

    `du -s` on his repo is exactly the recursive walk this row forbids against
    `runway`, and one timed out there on 2026-12-25. `os.walk` over a path the
    LEDGER recorded is bounded by the run's own output, and it is wrapped
    because a path can vanish between the inventory and the read.
    """
    total = 0
    try:
        if not Path(path).is_dir():
            return Path(path).stat().st_size // 1024
        for base, _dirs, files in os.walk(path, onerror=lambda _e: None):
            for name in files:
                try:
                    total += os.lstat(os.path.join(base, name)).st_size
                except OSError:
                    continue
    except OSError:
        return 0
    return total // 1024


# ===========================================================================
# 1. THE RUN RECORDS WHAT IT MADE — the only source that outlives a mission dir
# ===========================================================================
def record(root, kind, path=None, pid=None, pgid=None, mission=None, argv=None):
    """Append one creation to the ledger. BEST EFFORT AND NEVER FATAL.

    A failure to record costs a possible leftover; a failure to drive costs the
    run. `worker_reaper`'s wrappers make the same trade for the same reason.

    ⛔ THE PROCESS ROW CAPTURES ITS OWNERSHIP PROOF HERE, AT SPAWN, and not at
    teardown — pgid and absolute start time, read once, while the process is
    provably the one we mean. Discovering them later is how a reused pid gets a
    stranger killed.
    """
    if kind not in ("process", "worktree", "evidence"):
        raise Refused(f"unknown kind {kind!r} — one of process, worktree, evidence.")
    row = {"kind": kind, "recordedAt": stamp(), "mission": mission or "-"}
    if kind == "process":
        if pid is None:
            raise Refused("a process row needs --pid: a pid is recorded, never discovered.")
        observed = ps_fields(pid) or {}
        row.update({"pid": int(pid),
                    "pgid": int(pgid) if pgid is not None else observed.get("pgid"),
                    "lstart": observed.get("lstart"),
                    "argv": argv or "",
                    "cwd": str(path) if path else ""})
    else:
        if not path:
            raise Refused(f"a {kind} row needs --path.")
        row["path"] = str(path)
    target = ledger_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "a") as handle:
        handle.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def ledger_rows(root):
    rows = []
    try:
        text = ledger_path(root).read_text()
    except OSError:
        return rows
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            # FAIL VISIBLE, NOT SILENT. An unreadable ledger line is counted and
            # NAMED in `blind` below. Row 62 named the class this file refuses
            # to join: the factory captures the exact signal that explains a
            # failure and then discards it. S466 did it again with a `broken`
            # count it computed and never attached.
            rows.append({"kind": "unreadable", "line": line[:120]})
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


# ===========================================================================
# 2. THE INVENTORY — three sources, every entry says which one found it
# ===========================================================================
def inventory(root):
    """Exactly what teardown WOULD destroy, with nothing destroyed to find out.

    ⛔ THE THIRD SOURCE IS THE WHOLE POINT, and the measurement in the docstring
    above is why: 12 of the 14 real leftovers live in mission directories THAT
    HAVE BEEN DELETED, so neither the reaper's registry nor a walk of the
    mission tree can see them. Only what the run wrote down at creation time
    survives its own mission directory.
    """
    root = Path(root)
    processes, worktrees, evidence, blind = [], [], [], []
    seen_paths = set()
    # ⚠ PROCESSES WERE NOT DEDUPED AT ALL. `seen_paths` deduped paths and
    # nothing deduped pids, so three `record` calls for one pid — a retry loop —
    # made the ask say "3 process(es)" for ONE process and made `release`
    # signal the same group three times over. The key is the ownership proof
    # itself, so two genuinely different processes are never collapsed.
    seen_procs = set()
    unknown_kinds = []
    duplicate_procs = 0
    ledger_has_process = False

    # --- source: ledger (survives a deleted mission dir) --------------------
    unreadable = 0
    ledger_any = ledger_path(root).exists()
    for row in ledger_rows(root):
        kind = row.get("kind")
        if kind == "unreadable":
            unreadable += 1
            continue
        if kind == "process":
            ledger_has_process = True
            proc_key = (row.get("pid"), row.get("pgid"), row.get("lstart"))
            if proc_key in seen_procs:
                duplicate_procs += 1
                continue
            seen_procs.add(proc_key)
            observed = ps_fields(row.get("pid"))
            processes.append({
                "pid": row.get("pid"), "pgid": row.get("pgid"),
                "lstart": row.get("lstart"), "argv": row.get("argv") or "",
                "cwd": row.get("cwd") or "", "mission": row.get("mission") or "-",
                "source": "ledger",
                "alive": bool(observed),
                # THE OWNERSHIP PROOF, EVALUATED NOW AND SHOWN TO HIM. A pid
                # that is alive but no longer the process we recorded is NOT a
                # candidate, and the ask says so rather than hiding it.
                "ownershipProof": bool(observed
                                       and observed.get("pgid") == row.get("pgid")
                                       and observed.get("lstart") == row.get("lstart")),
                # ⛔ THE RUNWAY FILTER, EVALUATED HERE AND CARRIED INTO THE ASK so
                # he is TOLD which processes are refused rather than discovering
                # it from what survived.
                "protected": _process_is_releasable(
                    {"cwd": row.get("cwd") or "", "repo": row.get("repo") or "",
                     "argv": row.get("argv") or ""}) or "",
            })
            continue
        # ⚠ AN UNRECOGNISED KIND IS NOT EVIDENCE. The old line was
        # `(worktrees if kind == "worktree" else evidence)`, so ANY kind the
        # schema does not know — a hand-edited row, a future schema, a typo —
        # was silently filed as EVIDENCE and shown to him as an evidence
        # directory. `record()` validates kind, but the inventory re-reads the
        # ledger FROM DISK, where nothing had validated it, and nothing
        # appeared under `blind`.
        if kind not in ("worktree", "evidence"):
            unknown_kinds.append(f"{kind!r} ({row.get('path') or 'no path'})")
            continue
        path = row.get("path") or ""
        key = _path_key(path)
        if not path or key in seen_paths:
            continue
        seen_paths.add(key)
        entry = {"path": path, "mission": row.get("mission") or "-",
                 "source": "ledger", "exists": Path(path).exists(),
                 "isDir": Path(path).is_dir(),
                 "sizeKb": size_kb(path) if Path(path).exists() else 0}
        (worktrees if kind == "worktree" else evidence).append(entry)

    # --- source: tree, at FIXED DEPTH ONLY ----------------------------------
    # ⚠ NO RECURSIVE WALK OF THE MISSION TREE. `missions/*/worktrees/*` is two
    # globs deep by hand; one recursive find timed out against his repo.
    missions = root / "missions"
    for mission_dir in sorted(p for p in missions.glob("*") if p.is_dir()):
        for wt in sorted(p for p in (mission_dir / "worktrees").glob("*") if p.is_dir()):
            if _path_key(wt) in seen_paths:
                continue
            seen_paths.add(_path_key(wt))
            worktrees.append({"path": str(wt), "mission": mission_dir.name,
                              "source": "tree", "exists": True, "isDir": True,
                              "sizeKb": size_kb(wt)})

    # --- source: run record (also where S464's verdicts live) ---------------
    job = read_json(root / "autopilot.json")
    live_checks = job.get("liveChecks") or {}
    for mid, check in sorted(live_checks.items()):
        if not isinstance(check, dict):
            continue
        for key, bucket in (("worktree", worktrees), ("evidence", evidence)):
            path = check.get(key) or ""
            if not path or _path_key(path) in seen_paths:
                continue
            seen_paths.add(_path_key(path))
            bucket.append({"path": path, "mission": mid, "source": "run-record",
                           "exists": Path(path).exists(),
                           "isDir": Path(path).is_dir(),
                           "sizeKb": size_kb(path) if Path(path).exists() else 0})

    # --- WHAT THIS CANNOT SEE, SAID OUT LOUD --------------------------------
    # AN ABSENCE OF EVIDENCE IS A RED, NOT A PASS. An empty inventory is the one
    # answer a human must not read as "nothing to clean up", so the gaps are
    # named in the ask itself and not in a comment nobody opens.
    if not ledger_any:
        blind.append("NOTHING WAS RECORDED: this run wrote no teardown ledger, so "
                     "every process it spawned is invisible here. Measured on the "
                     "captain's own runway corpus 2026-12-26: 12 of 14 leftover "
                     "processes lived in mission directories that had already been "
                     "deleted, so the mission tree could not see them either. An "
                     "empty process list is NOT evidence that nothing is running.")
    # ⛔ CONDITIONED PER KIND, BECAUSE THE FILE-EXISTENCE TEST WAS A LIE OF
    # OMISSION. The notice above fires on `if not ledger_any` — the mere
    # EXISTENCE of the ledger — so a run that recorded WORKTREES but no
    # processes has a ledger, suppresses the notice, shows an empty process
    # list, and presents it as a clean bill of health. AN EMPTY LIST READ AS A
    # CLEAN BILL OF HEALTH IS THIS ROW'S EXACT SUBJECT.
    if ledger_any and not ledger_has_process:
        blind.append("NOTHING WAS RECORDED ABOUT ANY PROCESS: this run's teardown "
                     "ledger exists but holds not one process row, so every process it "
                     "spawned is invisible here and the empty process list above "
                     "means only that nothing was written down. Measured on the "
                     "captain's own runway corpus 2026-12-26: 12 of 14 leftover "
                     "processes lived in mission directories that had already been "
                     "deleted, so the mission tree could not see them either. An "
                     "empty process list is NOT evidence that nothing is running.")
    if duplicate_procs:
        blind.append(f"{duplicate_procs} duplicate process row(s) in the ledger "
                     "named a pid, pgid and start time already listed above and "
                     "were collapsed into one entry each, so the count is of "
                     "PROCESSES and not of ledger rows.")
    if unknown_kinds:
        blind.append("teardown-ledger row(s) of an UNRECOGNISED kind — "
                     + ", ".join(sorted(unknown_kinds))
                     + " — are not one of process, worktree or evidence, so this "
                       "inventory does not know what they describe and has NOT "
                       "guessed. Whatever they recorded is unaccounted for.")
    if unreadable:
        blind.append(f"{unreadable} teardown-ledger line(s) could not be parsed and "
                     "are counted here rather than dropped; whatever they recorded "
                     "is unaccounted for.")
    if not (root / "missions").is_dir():
        blind.append("no missions/ directory under this run root — the mission-tree "
                     "source contributed nothing.")
    stale = [p["pid"] for p in processes if p["alive"] and not p["ownershipProof"]]
    if stale:
        blind.append("pid(s) " + ", ".join(str(p) for p in stale)
                     + " are alive but no longer match the pgid/start-time this run "
                       "recorded, so they are NOT this run's and will not be "
                       "signalled. Something else holds those pids now.")
    # The reaper's registry is the source the session doc asked about. Say
    # plainly whether it contributed, so the next reader does not re-measure it.
    registries = [d for d in missions.glob("*/.workers") if d.is_dir()] \
        if missions.is_dir() else []
    if not registries:
        blind.append("worker-reaper.py's registry (missions/*/.workers) is absent, so "
                     "it contributed nothing. MEASURED on the real corpus: it is "
                     "absent across all 127 runway mission dirs, and the reaper is "
                     "not in the installed tree at all. The reaper is triggered by an "
                     "EXITING READER, never by a mission completing, so nothing walks "
                     "a whole run at the end. That is why this inventory does not read it.")

    return {"processes": processes, "worktrees": worktrees,
            "evidence": evidence, "blind": blind}


def anything_to_destroy(inv):
    """Is there a single thing a teardown would actually destroy?

    A live process whose ownership proof holds, or a path still on disk. A
    process that is already gone and a worktree that has already been removed
    are in the inventory so the record is complete, and are NOT reasons to ask.
    """
    return bool([p for p in inv["processes"] if p.get("alive")]
                or [w for w in inv["worktrees"] if w.get("exists")]
                or [e for e in inv["evidence"] if e.get("exists")])


def digest(inv):
    """A stable fingerprint of WHAT WOULD BE DESTROYED.

    Used to decide whether a declined ask is RE-OFFERED or merely re-printed.
    ⚠ It deliberately excludes `blind` and every size, because row 62's S457
    measured a gate re-raising itself seventeen times when its signature
    embedded a growing count. A digest that changes every tick is approval
    fatigue by construction.
    """
    keys = sorted(
        [f"p:{p['pid']}" for p in inv["processes"]]
        + [f"w:{w['path']}" for w in inv["worktrees"]]
        + [f"e:{e['path']}" for e in inv["evidence"]])
    return hashlib.sha256("\n".join(keys).encode()).hexdigest()[:16]


# ===========================================================================
# 3. THE ASK — a record on disk, carrying S464's evidence beside the inventory
# ===========================================================================
def raise_ask(root, goal=None):
    """Write the ask. DESTROYS NOTHING, BLOCKS ON NOTHING, ALWAYS RETURNS.

    ⛔ AN ASK THAT DOES NOT CARRY THE EVIDENCE IS THE SAME UNRELIABLE PROGRESS
    BAR IN A NEW COSTUME. He is answering "is this actually done?" and he
    cannot answer that from a process count, so S464's done-line record travels
    WITH the inventory: what was validated, what was photographed, which
    clauses passed.
    """
    root = Path(root)
    existing, problem = read_request(root)
    if problem:
        # ⛔ A MALFORMED ASK IS NOT OVERWRITTEN AND NOT IGNORED. Minting a second
        # ask over it would discard whatever it recorded; ignoring it is what made
        # the leftovers stand with nobody told. It is left exactly as it is and
        # `offer` prints it with the route to repair it.
        return existing, "malformed"
    inv = inventory(root)
    now = digest(inv)
    answer = (existing or {}).get("answer") or {}

    if existing.get("schema") == SCHEMA:
        if not answer:
            # STILL PENDING. Refresh the inventory in place; do NOT mint a
            # second ask. Nothing is destroyed either way.
            existing["inventory"] = inv
            existing["digest"] = now
            existing["doneLine"] = done_line_records(root)
            write_json(request_path(root), existing)
            return existing, "pending"
        if existing.get("digest") == now:
            # ⚠ AN ANSWERED ASK IS RE-OFFERED, NOT RE-ASKED IMMEDIATELY, AND
            # THAT HOLDS FOR BOTH ANSWERS. "There are still gaps" resumed the
            # run with everything intact, and "yep, go for it" has already been
            # acted on; until what would be destroyed actually CHANGES, raising
            # again is row 62's gate re-raising itself seventeen times —
            # approval fatigue by construction, on the one boundary where
            # fatigue gets evidence deleted.
            return existing, "answered"

    # NOTHING TO TEAR DOWN IS NOT AN ASK. A run that left no process standing,
    # no worktree and no evidence directory has nothing to offer him, and an ask
    # whose honest answer is "destroy nothing" is noise on the one channel that
    # must stay worth reading. `inventory` still reports the blind spots on
    # demand; this only declines to INTERRUPT him with them.
    if not (anything_to_destroy(inv)):
        return existing or {}, "nothing-standing"

    job = read_json(root / "autopilot.json")
    ask = {
        "schema": SCHEMA,
        "runRoot": str(root),
        "workOrder": ((job.get("workOrder") or {}).get("id") or ""),
        "raisedAt": stamp(),
        "raisedBy": {"pid": os.getpid()},
        "goal": goal or "the run believes every milestone in scope is done",
        "answer": None,
        "inventory": inv,
        "doneLine": done_line_records(root),
        "digest": now,
        "priorAnswers": (existing.get("priorAnswers") or [])
                        + ([answer] if answer else []),
    }
    write_json(request_path(root), ask)
    return ask, "raised"


def done_line_records(root):
    """S464's per-clause evidence, keyed by mission, straight off the record.

    NOTHING HERE IS COMPOSED. Every field is one `live-check done` wrote to
    `liveChecks.<m>.doneLine`, so the ask cannot describe a check that was not
    made — and a mission with NO record says so, because a missing verdict is a
    red and not a pass.
    """
    job = read_json(Path(root) / "autopilot.json")
    out = {}
    for mid, check in sorted((job.get("liveChecks") or {}).items()):
        if not isinstance(check, dict):
            continue
        out[mid] = {"verdict": check.get("verdict") or "",
                    "doneLine": check.get("doneLine") or None,
                    "evidence": check.get("evidence") or ""}
    return out


def pending(root):
    """The ask awaiting an answer, or None. THE RECORD IS THE ONLY STATE.

    This is what makes the ask outlive the process that raised it. The
    2026-12-25 leftovers outlived their parents by six days; a request held in
    an exiting process's memory would have died with it.
    """
    ask, problem = read_request(root)
    if problem:
        # ⛔ KEPT VISIBLE. The old line was `if ask.get("answer"): return None`, and
        # a truthy NON-DICT answer satisfied it — so a malformed ask printed
        # NOTHING, vanished from `next`, and left the leftovers standing with the
        # captain never told. Silence is the failure mode this row is named after.
        inv = ask.get("inventory") if isinstance(ask.get("inventory"), dict) else {}
        return {"_problem": problem, "inventory": inv, "doneLine": {},
                "goal": ask.get("goal") if isinstance(ask.get("goal"), str) else ""}
    if ask.get("schema") != SCHEMA:
        return None
    if ask.get("answer"):
        return None
    return ask


def offer_text(ask):
    """What the captain actually reads. Composed from the record, nothing else."""
    problem = ask.get("_problem")
    if problem:
        # ⛔ A REFUSAL IS A SENTENCE AND THE ASK STAYS ON THE SCREEN. Both halves
        # matter: the traceback told him nothing, and the silence told him less.
        return "\n".join([
            "TEARDOWN REQUESTED, BUT THIS REQUEST CANNOT BE READ:",
            f"  {problem}",
            "  NOTHING HAS BEEN DESTROYED and nothing will be while it stays this "
            "way — a request that cannot be read",
            "  records no answer, and `release` acts on a recorded answer and on "
            "nothing else. Everything the run left",
            "  standing is STILL STANDING, and is still listed by "
            "`lcars-ech teardown inventory`.",
            "  REPAIR IT  ->  lcars-ech teardown repair   (clears the unreadable "
            "answer; destroys nothing)",
            "                 lcars-ech next              (then the ask is raised "
            "again, with a fresh inventory)",
        ])
    inv = ask.get("inventory") or {}
    procs = inv.get("processes") or []
    wts = [w for w in (inv.get("worktrees") or []) if w.get("exists")]
    evs = [e for e in (inv.get("evidence") or []) if e.get("exists")]
    # ⛔ A PROTECTED PROCESS IS NOT IN THE "WOULD DESTROY" COUNT, BECAUSE IT WOULD
    # NOT BE DESTROYED. It is named on its own line as REFUSED instead.
    protected = [p for p in procs if p.get("protected")]
    live = [p for p in procs if p.get("alive") and not p.get("protected")]
    lines = [
        "TEARDOWN REQUESTED: " + str(ask.get("goal")),
        "  NOTHING HAS BEEN DESTROYED. This is a request, not a report — the run "
        "asks before it erases what it did,",
        "  because teardown destroys the evidence that it was wrong about being "
        "finished. Leaving this unanswered",
        "  keeps EVERYTHING standing; it never times out into a teardown.",
        f"  WOULD DESTROY: {len(live)} process(es), {len(wts)} worktree(s), "
        f"{len([e for e in evs if e.get('isDir')])} evidence dir(s)"
        + (f", {len([e for e in evs if not e.get('isDir')])} evidence FILE(s)"
           if [e for e in evs if not e.get("isDir")] else "")
        + f" [{sum(w.get('sizeKb') or 0 for w in wts + evs)} KB]",
    ]
    if protected:
        lines.append(f"  WOULD REFUSE AND LEAVE STANDING: {len(protected)} "
                     "process(es) a protected runway owns — named below, and "
                     "NOTHING here signals them.")
    for proc in procs:
        state = "alive" if proc.get("alive") else "already gone"
        if proc.get("alive") and not proc.get("ownershipProof"):
            state = "alive BUT NOT OURS — will not be signalled"
        if proc.get("protected"):
            state = "REFUSED, WILL NOT BE SIGNALLED — " + str(proc.get("protected"))
        lines.append(f"    process pid {proc.get('pid')} pgid {proc.get('pgid')} "
                     f"[{proc.get('source')}] {state}: {proc.get('argv') or '(argv not recorded)'}")
    for wt in inv.get("worktrees") or []:
        lines.append(f"    worktree {wt.get('path')} "
                     f"[{wt.get('source')}] {wt.get('sizeKb')} KB"
                     + ("" if wt.get("exists") else " (already gone)")
                     + ("" if wt.get("isDir") or not wt.get("exists")
                        else " ⚠ NOT A DIRECTORY — recorded as a worktree but it is a FILE"))
    for ev in inv.get("evidence") or []:
        lines.append(f"    evidence {ev.get('path')} "
                     f"[{ev.get('source')}] {ev.get('sizeKb')} KB"
                     + ("" if ev.get("exists") else " (already gone)")
                     + ("" if ev.get("isDir") or not ev.get("exists")
                        else " ⚠ NOT A DIRECTORY — this is a FILE, not an evidence dir"))

    # S464's record, BESIDE the inventory, because he is answering "is this
    # actually done?" and a process count cannot answer that.
    done = ask.get("doneLine") or {}
    if done:
        lines.append("  IS IT ACTUALLY DONE? — the done-line record, per mission:")
        for mid, rec in sorted(done.items()):
            summary = rec.get("doneLine") or {}
            if not summary:
                lines.append(f"    {mid}: NO DONE-LINE RECORD — nothing says anybody "
                             "looked. An absence of evidence is a RED, not a pass.")
                continue
            verdicts = summary.get("verdicts") or {}
            passed = sum(1 for v in verdicts.values() if v == "pass")
            lines.append(
                f"    {mid}: verdict {rec.get('verdict') or 'NONE'} — "
                f"{passed}/{summary.get('clauses', 0)} clause(s) pass, "
                f"{summary.get('actions', 0)} action(s) driven, "
                f"{summary.get('screenshots', 0)} screenshot(s) at "
                + (", ".join(summary.get("viewports") or ["no declared viewport"])))
            for cid, verdict in sorted(verdicts.items()):
                lines.append(f"      {cid}: {verdict}")
    else:
        lines.append("  IS IT ACTUALLY DONE? NO DONE-LINE RECORD EXISTS FOR THIS RUN "
                     "AT ALL — nothing here says anybody opened the product.")

    for note in inv.get("blind") or []:
        lines.append(f"  BLIND SPOT: {note}")

    lines += [
        # ⛔ THE WAY OUT MUST ACTUALLY ADVANCE, AND THE FIRST VERSION OF THESE
        # TWO LINES DID NOT. They named `teardown release` as the answer to
        # "yep, go for it" — but `release` REFUSES an unanswered ask and its
        # refusal says to answer it, so the captain typing exactly what he was
        # told would have been sent in a circle. That is a REFUSAL WHOSE WAY-OUT
        # IS FALSE, which this row counts as a stall, and it is the fifth one
        # built in row 63 if it ships. `approve` records; `release` then acts,
        # and each line now names the command that genuinely moves the state.
        "  ANSWER WHEN YOU LIKE — the run does not wait on this:",
        "    yep, go for it   ->  lcars-ech teardown approve   (records it; destroys nothing)",
        "                         lcars-ech teardown release   (then this acts on it)",
        "    still some gaps  ->  lcars-ech teardown gaps      (nothing is touched, the run resumes)",
        "  Unanswered, everything above stays exactly as it is.",
    ]
    return "\n".join(lines)


def offer(root):
    """Print a pending ask. ALWAYS EXITS 0, PRINTS NOTHING WHEN THERE IS NONE.

    ⚠ The silence matters as much as the text: `ech.sh next` calls this on
    every invocation, and a healthy run with no completed goal must print
    BYTE-IDENTICAL output to the shipped one. `test_a_healthy_run_prints_*`
    is that control.
    """
    ask = pending(root)
    if not ask:
        return 0
    print(offer_text(ask))
    return 0


def answer(root, verdict, note=None):
    """Record the captain's answer. THE ONLY WAY `release` IS EVER PERMITTED.

    ⛔ A HUMAN HAND WRITES THIS FIELD AND NOTHING ELSE DOES. There is no clock
    path, no default and no inference that can reach it. That sentence is the
    whole safety argument of this file, and `test_no_timeout_*` and
    `test_zzz_ablating_the_answer_gate_*` are what make it a proof rather than
    a claim.
    """
    if verdict not in ("release", "gaps"):
        raise Refused("answer must be `release` (yep, go for it) or `gaps` "
                      "(there are still gaps).")
    ask, problem = read_request(root)
    if problem:
        raise Refused(problem + " Nothing was changed. Run `teardown repair` to "
                      "clear it, then `next` to raise the ask again.")
    if ask.get("schema") != SCHEMA:
        raise Refused("there is no teardown request to answer. Nothing is standing "
                      "by to be destroyed, so nothing was changed.")
    if ask.get("answer"):
        raise Refused("this teardown request is already answered "
                      f"({(ask['answer'] or {}).get('answer')}). Nothing was changed; "
                      "a fresh ask is raised when the run next reaches its goal and "
                      "what would be destroyed has changed.")
    ask["answer"] = {"answer": verdict, "at": stamp(), "note": note or "",
                     "by": "captain"}
    write_json(request_path(root), ask)
    return ask


def repair(root):
    """Clear an UNREADABLE ask so it can be answered again. DESTROYS NOTHING.

    ⛔ THE ROUTE OUT OF THE SILENT STATE, AND THE REASON THE REFUSAL IS WORTH
    PRINTING. A refusal whose way-out is false is a stall by this row's own
    definition, and "your request is malformed" with no verb that repairs it is
    a refusal with no way out at all. This verb touches the REQUEST and nothing
    else: no process is signalled and no path is removed by any path through it.
    """
    path = request_path(root)
    ask, problem = read_request(root)
    if not path.exists():
        raise Refused("there is no teardown request here, so there is nothing to "
                      "repair. Nothing was changed.")
    if not problem:
        raise Refused("this teardown request reads correctly — there is nothing to "
                      "repair. Nothing was changed. Use `teardown offer` to read "
                      "it, `teardown approve` to answer it, or `teardown gaps` to "
                      "decline it.")
    if not ask:
        # The whole file is unreadable, so there is nothing to repair IN PLACE.
        # ⚠ IT IS SET ASIDE, NEVER DELETED. This row is about not destroying the
        # evidence that something went wrong, and the broken request IS that
        # evidence.
        kept = path.with_name(path.name + ".unreadable")
        os.replace(path, kept)
        print(f"REPAIRED: the unreadable teardown request was KEPT at {kept} — it "
              "is evidence and was not deleted — and cleared out of the way. "
              "NOTHING WAS DESTROYED. Run `lcars-ech next` to raise the ask again "
              "with a fresh inventory.")
        return 0
    prior = ask.get("priorAnswers")
    ask["priorAnswers"] = (prior if isinstance(prior, list) else []) + [
        {"answer": "UNREADABLE", "at": stamp(), "by": "repair",
         "note": f"discarded by `teardown repair`: {ask.get('answer')!r}"}]
    ask["answer"] = None
    write_json(path, ask)
    print("REPAIRED: the unreadable answer was cleared and kept in `priorAnswers`. "
          "NOTHING WAS DESTROYED and everything the run left standing is still "
          "standing. The ask is answerable again — `teardown offer` to read it, "
          "`teardown approve` then `teardown release` to act, `teardown gaps` to "
          "decline.")
    return 0


def _hold_release_lock(root):
    """ONE RELEASE AT A TIME, OR NONE AT ALL.

    ⛔ MEASURED 2026-12-26: three concurrent `teardown release` calls EACH
    printed "TEARDOWN RELEASED", and the one surviving record — last writer wins
    — said `already gone` and `Operation not permitted` for a worktree and two
    process groups THAT VERY RUN HAD REMOVED AND KILLED. The single on-disk
    record of what teardown destroyed said the opposite of what happened, on all
    three items. On a row whose subject is "teardown destroys the evidence",
    that record is the evidence, and a record that lies is worse than none.

    ⚠ IT ALSO PROVES THE RECORD IS WRITABLE BEFORE ANYTHING IS DESTROYED. The
    lock lives beside the request, so a run root that cannot be written refuses
    HERE, with nothing signalled and nothing removed, instead of removing a
    worktree, killing a process and then dying on the audit write.
    """
    path = lock_path(root)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(path, "a+")
    except OSError as exc:
        raise Refused(f"the release lock {path} could not be opened ({exc}), so this "
                      "release could neither be serialised against another one nor "
                      "record what it did. NOTHING WAS DESTROYED.")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise Refused("another `teardown release` is ALREADY RUNNING in this run "
                      "root, so this one did nothing at all. NOTHING WAS DESTROYED "
                      "by this call. Let the first one finish and read its record "
                      f"in {request_path(root)}.")
    return handle


# ===========================================================================
# 4. RELEASE — the only destructive verb, and it refuses an unanswered ask
# ===========================================================================
def _path_is_releasable(path, run_root):
    """Every reason a path must NOT be removed, in the order they can bite.

    ⚠ S471's implementor destroyed its own fixtures with an EMPTY VARIABLE, and
    this session is about destruction, so the empty case is refused first and
    by name. The prefix check is the `case` guard that belongs beside every
    `rm -rf "${VAR:?}"`, written here in Python because this is where the
    removal happens.
    """
    if not path or not str(path).strip():
        return "the recorded path is EMPTY — refused before anything else is read."
    text = str(path)
    if not text.startswith("/"):
        return f"{text} is not an absolute path."
    resolved = os.path.realpath(text)
    if resolved in ("/", os.path.expanduser("~")):
        return f"{text} resolves to {resolved} — refused outright."
    forbidden = _forbidden_prefix_of(text)
    if forbidden:
        return (f"{text} is under {forbidden}, which this run may never touch "
                "in any direction.")
    root = os.path.realpath(str(run_root))
    # The run root is `<repo>/.git/lcars`; everything a run creates lives under
    # the repository that contains it. Anything else was not made here.
    owner = os.path.dirname(os.path.dirname(root)) if root.endswith("/.git/lcars") \
        else root
    if not (resolved == owner or resolved.startswith(owner.rstrip("/") + "/")):
        return (f"{text} is not under {owner} — this run did not create it, so it "
                "is not this run's to destroy.")
    return None


def _process_is_releasable(proc):
    """Every reason a recorded PROCESS must NOT be signalled — THE SAME HARD
    FILTER THE PATHS GET, WHICH IT DID NOT HAVE AT ALL.

    ⛔ THIS IS THE CAPTAIN'S HARDEST STANDING RULE AND THE FILE CLAIMED IT
    WITHOUT HOLDING IT. The module docstring said `~/Projects/runway` IS REFUSED
    OUTRIGHT, WHEREVER IT APPEARS — and `release()`'s process loop read only
    pid, pgid and lstart. It never consulted `FORBIDDEN_PREFIXES` and never
    called `_path_is_releasable`. PROVEN BEHAVIOURALLY 2026-12-26: a sleeper
    recorded with a `cwd` inside a protected runway was shown to him in the ask
    WITH THAT CWD and then signalled TERM.

    And the census says this is not hypothetical: 12 OF THE 14 real runway
    processes execute out of mission directories. A teardown that reaps a
    worktree correctly and then kills a process inside his live run is the worst
    outcome this feature can produce — strictly worse than never having built
    it, because it destroys the thing the ask exists to protect.

    The recorded cwd and repo are resolved as paths; the recorded argv is
    searched as text, because a worker whose command line names his runway is a
    worker his runway owns.
    """
    if not isinstance(proc, dict):
        return ("this process entry is not an object, so its ownership cannot be "
                "established — refused rather than signalled.")
    for field in ("cwd", "repo"):
        value = proc.get(field) or ""
        forbidden = _forbidden_prefix_of(value)
        if forbidden:
            return (f"its recorded {field} {value} is under {forbidden}, which this "
                    "run may never touch in any direction. That runway owns this "
                    "process and NOTHING here signals it.")
    forbidden = _forbidden_prefix_in_text(proc.get("argv"))
    if forbidden:
        return (f"its recorded argv names {forbidden}, which this run may never "
                "touch in any direction. That runway owns this process and "
                "NOTHING here signals it.")
    return None


def gate(ask):
    """THE WHOLE DECISION, IN ONE AUDITABLE FUNCTION WITH NO CLOCK IN IT.

    ⛔ READ THESE EIGHT LINES AND NOTHING ELSE IS NEEDED TO SEE THE SAFETY
    PROPERTY. There is no clock here: no deadline, no grace period, no
    elapsed-time fallback, no `stamp()`, no `datetime`. The ONLY input is the
    answer a human hand recorded, so the passage of time cannot reach this
    decision at all. That is the difference between this feature and the three
    unattended nights that died at a dialog nobody was awake to answer — and
    between this feature and being STRICTLY WORSE than no feature, because a
    timeout that reaps is automatic teardown with a delay.

    ⚠ IT IS A SEPARATE FUNCTION BECAUSE THE PROOF IS STRUCTURAL. The first
    version of this file put the gate inline in `release()`, whose closing
    lines legitimately stamp a record of what it did, and
    `test_no_clock_reads_the_release_decision` could not then tell "no clock
    decides" from "a clock is mentioned somewhere in the function". Splitting
    it makes the claim checkable by reading, instead of only by the finite set
    of deadlines a behavioural test thought to try.
    """
    if not isinstance(ask, dict):
        raise Refused("the teardown request is not an object, so it records no "
                      "answer and there is nothing to act on. NOTHING WAS "
                      "DESTROYED. Run `teardown repair` to clear it, then "
                      "`lcars-ech next` to raise the ask again.")
    if ask.get("schema") != SCHEMA:
        raise Refused("there is no teardown request. NOTHING WAS DESTROYED.")
    prior = ask.get("released")
    if isinstance(prior, dict) and not prior.get("dryRun"):
        raise Refused("this teardown request HAS ALREADY BEEN RELEASED, and a "
                      "release is not something to run twice: the second run "
                      "would overwrite the one on-disk record of what was "
                      "destroyed with a record saying every item was `already "
                      "gone`, which is the opposite of what happened. NOTHING WAS "
                      "DESTROYED by this call and the first record is intact. A "
                      "fresh ask is raised when the run next reaches its goal and "
                      "what would be destroyed has changed.")
    recorded = ask.get("answer")
    if recorded is not None and not isinstance(recorded, dict):
        raise Refused("the teardown request records an answer that is not the "
                      "object `teardown approve` writes, so there is no recorded "
                      "answer to act on. NOTHING WAS DESTROYED. Run `teardown "
                      "repair` to clear it, then `lcars-ech next` to raise the ask "
                      "again.")
    verdict = (recorded or {}).get("answer")
    if verdict == "release":
        return True
    if verdict == "gaps":
        raise Refused("the captain answered THERE ARE STILL GAPS. Everything is "
                      "left exactly as it is; the run resumes with the evidence "
                      "intact. NOTHING WAS DESTROYED.")
    # ⛔ `teardown release` IS THE VERB THAT EMITS THIS REFUSAL, AND IT USED TO
    # NAME ITSELF AS THE WAY OUT OF IT. Reproduced through the real CLI
    # 2026-12-26: the refusal came back BYTE-IDENTICAL, rc=1, and `answer`
    # stayed None. The circle did not close in this session's first round — it
    # MOVED one surface over, out of `offer_text` and into the refusal. The word
    # that advances is `approve`, which is what `offer_text` and `cmd_teardown`
    # both already use.
    # ⚠ AND IT NAMES *ONLY* VERBS THAT ADVANCE FROM HERE. An earlier wording
    # added "(then `teardown release` acts on it)" — true, and still a verb this
    # refusal names that refuses from this state, which the harness reads as a
    # circle and which is a fair reading. Step two belongs to `approve`'s own
    # output, which already prints "run `teardown release` to act on this
    # answer", so the route stays complete without this refusal naming the verb
    # that emitted it.
    raise Refused("this teardown request is UNANSWERED, so NOTHING WAS "
                  "DESTROYED and nothing will be. It does not expire and it "
                  "never becomes a release by waiting — answer it with "
                  "`teardown approve` (yep, go for it) or `teardown gaps` "
                  "(there are still gaps) whenever you like.")


def release(root, dry_run=False):
    """Act on a RECORDED `release`, and on nothing else. `gate()` decides.

    ⛔ IT IS ONE FUNCTION WITH THE LOCK HELD ACROSS THE WHOLE OF IT, AND THAT IS
    DELIBERATE: the reader must be able to see that there is no route from this
    verb to a `killpg` or an `rmtree` that does not pass `gate(ask)` first, and a
    helper the real work hides in would break that reading.
    """
    # ⛔ SERIALISED FIRST, BEFORE A SINGLE FIELD IS READ. Three concurrent calls
    # each claimed a successful release and the one surviving record
    # contradicted all three on every item — see `_hold_release_lock`.
    handle = _hold_release_lock(root)
    try:
        ask, problem = read_request(root)
        if problem:
            raise Refused(problem + " Run `teardown repair` to clear it, then "
                          "`lcars-ech next` to raise the ask again.")
        gate(ask)

        disabled = os.environ.get("LCARS_TEARDOWN_DISABLE") == "1"
        dry = dry_run or disabled
        inv = ask.get("inventory") or {}
        done, refused = [], []
        items = list(inv.get("worktrees") or []) + list(inv.get("evidence") or [])

        # ⛔ THE INTENT TO DESTROY IS RECORDED BEFORE ANYTHING IS DESTROYED.
        # MEASURED 2026-12-26 with `autopilot/` at chmod 555: the worktree WAS
        # REMOVED and the process WAS KILLED, and then the `released` audit write
        # threw PermissionError and the process died on a traceback, leaving
        # `released: None` on disk. For a row whose subject is "teardown destroys
        # the evidence", a release that destroys and then loses the record of
        # destroying is the exact failure mode. This write proves the record is
        # durable while everything is still standing, and refuses if it is not.
        ask["releasing"] = {
            "at": stamp(), "dryRun": bool(dry),
            "intent": ([f"process {p.get('pid')}"
                        for p in inv.get("processes") or []]
                       + [f"path {e.get('path')}" for e in items]),
        }
        try:
            write_json(request_path(root), ask)
        except OSError as exc:
            raise Refused("the intent to destroy could not be written to "
                          f"{request_path(root)} ({exc}), so this release stopped "
                          "before it touched anything rather than destroying "
                          "things it could not then record. NOTHING WAS "
                          "DESTROYED.")

        for proc in inv.get("processes") or []:
            pid, pgid = proc.get("pid"), proc.get("pgid")
            # ⛔ THE RUNWAY FILTER, ON THE PROCESS HALF, WHICH IT DID NOT HAVE AT
            # ALL. FIRST, BEFORE THE PROCESS IS EVEN OBSERVED: a process a
            # protected runway owns is refused BY NAME, not by whatever `ps`
            # happens to say about it.
            protected = _process_is_releasable(proc)
            if protected:
                refused.append(f"process {pid}: REFUSED — {protected}")
                continue
            observed = ps_fields(pid)
            if not observed:
                done.append(f"process {pid}: already gone")
                continue
            # THE OWNERSHIP PROOF, RE-ESTABLISHED IMMEDIATELY BEFORE SIGNALLING.
            if observed.get("pgid") != pgid or observed.get("lstart") != proc.get("lstart"):
                refused.append(f"process {pid}: LEFT — it no longer matches the pgid/"
                               "start time this run recorded, so it is not ours.")
                continue
            if not isinstance(pgid, int) or pgid <= 1 or pgid == os.getpgid(0):
                refused.append(f"process {pid}: LEFT — pgid {pgid} is unusable (init, "
                               "non-positive, or our own group).")
                continue
            if dry:
                done.append(f"process {pid}: WOULD signal group {pgid}")
                continue
            try:
                os.killpg(pgid, signal.SIGTERM)
                done.append(f"process {pid}: group {pgid} signalled TERM")
            except (OSError, ProcessLookupError) as exc:
                refused.append(f"process {pid}: could not signal group {pgid}: {exc}")

        # ⚠ THE CONCATENATION IS SPELLED OUT HERE, NOT HOISTED, so the
        # structural probes that split this function on this exact line
        # keep working. `items` above is the same list, for the intent record.
        for entry in list(inv.get("worktrees") or []) + list(inv.get("evidence") or []):
            path = entry.get("path")
            reason = _path_is_releasable(path, ask.get("runRoot") or root)
            if reason:
                refused.append(f"path REFUSED: {reason}")
                continue
            if not Path(path).exists():
                done.append(f"path {path}: already gone")
                continue
            if dry:
                done.append(f"path {path}: WOULD remove ({entry.get('sizeKb')} KB)")
                continue
            try:
                shutil.rmtree(path) if Path(path).is_dir() else os.unlink(path)
                done.append(f"path {path}: removed")
            except OSError as exc:
                refused.append(f"path {path}: could not remove: {exc}")

        ask["released"] = {"at": stamp(), "dryRun": bool(dry), "done": done,
                           "refused": refused}
        write_json(request_path(root), ask)
        print(("TEARDOWN DRY RUN — nothing was destroyed:" if dry
               else "TEARDOWN RELEASED on the captain's answer:"))
        for line in done:
            print(f"  {line}")
        for line in refused:
            print(f"  {line}")
        if disabled:
            print("  LCARS_TEARDOWN_DISABLE=1 — every release is a dry run.")
        return 0
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="teardown-ask.py", add_help=True)
    parser.add_argument("verb", choices=["record", "inventory", "raise", "offer",
                                         "answer", "release", "repair"])
    parser.add_argument("--root", required=True)
    parser.add_argument("--kind")
    parser.add_argument("--path")
    parser.add_argument("--pid", type=int)
    parser.add_argument("--pgid", type=int)
    parser.add_argument("--mission")
    parser.add_argument("--argv", dest="argv_text")
    parser.add_argument("--goal")
    parser.add_argument("--note")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--release", action="store_true")
    parser.add_argument("--gaps", action="store_true")
    opts = parser.parse_args(argv)

    try:
        if opts.verb == "record":
            row = record(opts.root, opts.kind, path=opts.path, pid=opts.pid,
                         pgid=opts.pgid, mission=opts.mission, argv=opts.argv_text)
            print(json.dumps(row, sort_keys=True))
            return 0
        if opts.verb == "inventory":
            inv = inventory(opts.root)
            if opts.json:
                print(json.dumps(inv, indent=2, sort_keys=True))
                return 0
            ask = {"goal": "inventory only — nothing is being requested",
                   "inventory": inv, "doneLine": done_line_records(opts.root)}
            print(offer_text(ask))
            return 0
        if opts.verb == "raise":
            ask, how = raise_ask(opts.root, goal=opts.goal)
            print(f"TEARDOWN ASK {how}: {request_path(opts.root)}")
            if how in ("raised", "pending"):
                print(offer_text(ask))
            elif how == "malformed":
                # KEEP IT VISIBLE AND NAME THE ROUTE OUT, on the verb that found it.
                offer(opts.root)
            return 0
        if opts.verb == "offer":
            return offer(opts.root)
        if opts.verb == "repair":
            return repair(opts.root)
        if opts.verb == "answer":
            if opts.release == opts.gaps:
                raise Refused("answer needs exactly one of --release or --gaps.")
            ask = answer(opts.root, "release" if opts.release else "gaps",
                         note=opts.note)
            verdict = (ask["answer"] or {}).get("answer")
            if verdict == "gaps":
                print("RECORDED: there are still gaps. NOTHING WAS DESTROYED and "
                      "nothing will be — the run resumes with every process, "
                      "worktree and evidence directory intact. Teardown will be "
                      "re-offered when what it would destroy has changed.")
            else:
                print("RECORDED: yep, go for it. Nothing has been destroyed YET — "
                      "run `teardown release` to act on this answer.")
            return 0
        if opts.verb == "release":
            return release(opts.root, dry_run=opts.dry_run)
    except Refused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
