#!/usr/bin/env python3
"""worker-reaper.py — kill a cold worker whose reader has gone, and NOTHING else.

=============================================================================
S462 / F68 — ABANDONED WORKERS ARE ORPHANED TO INIT AND NEVER REAPED
=============================================================================

MEASURED on the captain's live run, 2026-12-23 19:05Z: two `copilot -p` worker
processes, PID 15806 and 32645, ELAPSED 04:40:47 and 04:41:46, PPID 1, cwd
the target repository's SHARED WORKING TREE. No lock file in any live mission
referenced either pid; the workers actually serving the in-flight tickets were
separate, fresh processes. These two were abandoned when their parent
implement-ticket moved on, and ran for four and a half hours producing output
nobody could ever read.

`run_worker_hang_guarded` already launches each worker as its OWN session /
group leader (`perl POSIX::setsid`), so the group-kill machinery exists. What
did not exist is a REAPER: nothing kills a worker whose READER has exited. When
the parent stage dies — killed, SIGKILLed, or simply finished while a spawn was
still in flight — the setsid'd worker is reparented to init and keeps burning.

=============================================================================
⚠ A REAPER THAT KILLS A LIVE WORKER IS FAR WORSE THAN THE ORPHANS IT CLEANS UP
=============================================================================

This is the row's central hazard and it governs every line below. The
must-NOT-fire direction is the one that matters, so the rules are:

  • NEVER BY NAME AND NEVER BY PATTERN. There is no `pgrep`, no `pkill`, no
    command-text matching anywhere in this file. The captain's viewscreen
    daemon and every unrelated worktree on this machine share every pattern
    worth matching. The ONLY thing that is ever signalled is a process group
    id this harness RECORDED ITSELF at spawn time.
  • RECORD, DON'T INFER (ORCHESTRATION.md). `register` writes the pgid, the
    reader's pid, and — the ownership proof — BOTH processes' absolute start
    times as `ps` reports them. A reap requires the live group leader's start
    time to still match the recorded one, so a REUSED pid can never be killed
    on a stale record.
  • A LIVE READER IS AN ABSOLUTE VETO. If the recorded reader pid is alive and
    its start time still matches, the decision is LEAVE, whatever else is true.
  • EVERY REFUSAL IS A SENTENCE. `reap --dry-run` and `inspect` print the
    decision and its reason for every record, so the reaper can be audited
    without signalling anything.
  • FAIL CLOSED. A record that cannot be parsed, a pgid that is not a positive
    integer, a pgid that is 1, a pgid that is the reaper's OWN group, or a
    leader pid that is no longer its group's leader — all LEAVE.
  • `LCARS_REAPER_DISABLE=1` turns every reap into a dry run. Kill switch.

WHAT THIS CANNOT PROVE, stated rather than hidden:
  • It cannot tell a worker whose reader died from one whose reader died
    HALF A SECOND AGO and would have been collected anyway. It does not try.
  • `ps -o lstart=` has one-second resolution. Two processes with the SAME pid
    and the same start second cannot exist, so the pair is sound, but the
    guarantee rests on `ps`, not on this file.
  • It reaps only what `register` recorded. A worker spawned outside
    `run_worker_hang_guarded` — by hand, or by an agent running the CLI
    directly — is invisible to it, which is exactly why it is not a sweeper.
  • THE TRUST BOUNDARY IS THE FILESYSTEM, NOT `register`. Anything that can
    write a file with this magic into a swept directory can name a process
    group, and it will be signalled if its start time matches. The magic and
    the moved-record check below are accident guards, not security. A mission
    directory is already a trusted location — if it is not, this is not the
    first thing that breaks.
  • A WORKER SPAWNED WITH NO $MISSION_DIR IS NEVER SWEPT. `register` still
    writes the record beside its output, but `worker_reaper_sweep` has no
    registry to walk, so that worker can never be reaped. Safe direction (it is
    never killed), and it means the Align context-pack path is not covered.
  • A GROUP WHOSE LEADER HAS EXITED BUT WHOSE CHILDREN SURVIVE IS LEFT. The
    ownership proof is the leader's start time, and once the leader is gone
    there is nothing left to verify the survivors against, so the decision is
    LEAVE — the reap reports how many processes remain so the gap is visible
    rather than silent. Safe direction, and a real hole: an orphaned child
    whose leader died is exactly what nothing collects.

Verbs:
    register <outdir> <pgid> <reader-pid> [cwd]   record a live worker
    clear    <outdir> [pgid]                      a worker that exited is not an orphan
    inspect  <outdir>                             print the decision, signal nothing
    reap     [--dry-run] [--exiting-reader <pid>] <dir>...
                                                  decide and (unless dry) group-kill.
                                                  --exiting-reader names a pid that is
                                                  ON ITS WAY OUT and applies ONLY to
                                                  records that pid owns.
"""

import errno
import json
import os
import signal
import subprocess
import sys
import time

RECORD_NAME = ".worker.pgid"
MAGIC = "lcars-worker-reaper/1"


# --- the ONE place a process is observed -------------------------------------
# pid, pgid and absolute start time for ONE pid. No name, no command, no
# pattern: the pid is supplied, never discovered.
def ps_fields(pid):
    try:
        out = subprocess.run(
            ["ps", "-o", "pid=,pgid=,lstart=", "-p", str(int(pid))],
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


# === S462 / F68 FIX ROUND 1 — A-1: `--exiting-reader` IS NOW CHECKED =========
# Round 1's docstring claimed "a process may declare its OWN exit and nobody
# else's", and `decide()` only compared the argument to the record's readerPid —
# it never checked that the CALLER is that pid. MEASURED by the tester: with a
# live, non-exiting pid, `reap --dry-run --exiting-reader <live pid>` printed
# WOULD REAP. The blast radius was closed only by convention at one call site.
#
# The check is ANCESTRY, not equality, and that is deliberate: run.sh invokes
# this script as a CHILD of the driver (`worker_reaper reap --exiting-reader
# "$$"`), and a test invokes it inside a `$( )` SUBSHELL, so the claimed pid is
# a parent or grandparent rather than this process. Walking the ppid chain (a
# bounded 12 hops, by pid only, no names) makes the docstring true for both.
def _ancestry(limit=12):
    """This process's own pid chain, innermost first. Pure `ps`, by pid only."""
    chain = []
    pid = os.getpid()
    for _ in range(limit):
        chain.append(pid)
        if pid <= 1:
            break
        try:
            out = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)],
                                 capture_output=True, text=True, timeout=20)
            pid = int((out.stdout or "").strip())
        except (ValueError, OSError, subprocess.SubprocessError):
            break
    return chain


def _group_members(pgid):
    """Pids whose process group is <pgid>. READ-ONLY — never a kill selector."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,pgid="],
                             capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in (out.stdout or "").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].isdigit() and int(parts[1]) == pgid:
            found.append(int(parts[0]))
    return found


def record_path(outdir):
    return os.path.join(outdir, RECORD_NAME)


def registry_dir():
    reg = os.environ.get("LCARS_WORKER_REGISTRY") or ""
    return reg if reg else None


def cmd_register(outdir, pgid, reader_pid, cwd=None):
    pgid = int(pgid)
    reader_pid = int(reader_pid)
    leader = ps_fields(pgid)
    reader = ps_fields(reader_pid)
    rec = {
        "magic": MAGIC,
        "pgid": pgid,
        "leaderStart": leader["lstart"] if leader else None,
        "readerPid": reader_pid,
        "readerStart": reader["lstart"] if reader else None,
        "cwd": cwd or os.getcwd(),
        "outdir": os.path.abspath(outdir),
        "registeredAt": int(time.time()),
    }
    os.makedirs(outdir, exist_ok=True)
    blob = json.dumps(rec, indent=2, sort_keys=True) + "\n"
    tmp = record_path(outdir) + f".tmp.{os.getpid()}"
    with open(tmp, "w") as fh:
        fh.write(blob)
    os.replace(tmp, record_path(outdir))
    reg = registry_dir()
    if reg:
        try:
            os.makedirs(reg, exist_ok=True)
            with open(os.path.join(reg, f"{pgid}.json"), "w") as fh:
                fh.write(blob)
        except OSError:
            pass          # the record in $outdir is the authority; the index is a convenience
    return 0


def cmd_clear(outdir, pgid=None):
    try:
        if pgid is None:
            with open(record_path(outdir)) as fh:
                pgid = json.load(fh).get("pgid")
    except (OSError, ValueError):
        pgid = pgid
    for p in (record_path(outdir),):
        try:
            os.unlink(p)
        except OSError:
            pass
    reg = registry_dir()
    if reg and pgid is not None:
        try:
            os.unlink(os.path.join(reg, f"{int(pgid)}.json"))
        except (OSError, ValueError):
            pass
    return 0


def load(path):
    try:
        with open(path) as fh:
            rec = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, f"the record at {path} could not be read ({exc})"
    if not isinstance(rec, dict) or rec.get("magic") != MAGIC:
        return None, (f"the record at {path} was not written by this reaper "
                      "(no magic) — refusing to signal anything on it")
    # === S462 / F68 FIX ROUND 1 — A-2: A CHEAP PROVENANCE CHECK ==============
    # THE TRUST BOUNDARY IS THE FILESYSTEM, NOT `register`, AND THAT IS STATED
    # IN THE MODULE DOCSTRING. The tester hand-wrote a record naming an
    # arbitrary live group and got WOULD REAP. This does not and cannot fix
    # that — anyone who can write into a mission directory can write a record —
    # but it does refuse a record that has been MOVED or COPIED, which is the
    # accident this would otherwise cause: a stale record carried into another
    # mission's directory names a pgid that has nothing to do with it.
    want_dir = rec.get("outdir")
    if want_dir:
        here = os.path.dirname(os.path.abspath(path))
        if os.path.basename(path) == RECORD_NAME and \
                os.path.realpath(here) != os.path.realpath(want_dir):
            return None, (f"the record at {path} says its worker's outdir is "
                          f"{want_dir!r}, which is not where the record is — it has "
                          "been moved or copied, so its pgid cannot be trusted to "
                          "name that worker")
    return rec, None


def decide(rec, exiting_reader=None):
    """→ (action, reason). action is 'reap' or 'leave'. Reasons are sentences.

    `exiting_reader` is a pid that is ON ITS WAY OUT and says so about ITSELF.

    WHY THIS EXISTS, and it is not a convenience. The driver reaps its workers
    from its own EXIT/INT/TERM trap — and at that moment the driver is STILL
    ALIVE, because it is the thing running the trap. Without this, the
    live-reader veto would refuse every record the driver owns, in exactly the
    case the reaper was built for: a stage TERMed while blocked in
    `run_worker_hang_guarded`'s `wait`. Measured as dead code before it ever
    shipped.

    IT IS DELIBERATELY NARROW. It applies ONLY to records whose recorded reader
    pid EQUALS this pid: a process may declare its OWN exit and nobody else's.
    A record belonging to another live reader is still vetoed, which
    tests/worker-reaper.test.sh pins as a control — otherwise this one argument
    would quietly become a blanket override of the veto that matters most.
    """
    pgid = rec.get("pgid")
    if not isinstance(pgid, int) or pgid <= 1:
        return "leave", (f"the recorded pgid {pgid!r} is not a usable process group "
                         "(must be an integer above 1) — nothing is signalled")
    try:
        mine = os.getpgid(0)
    except OSError:
        mine = None
    if mine is not None and pgid == mine:
        return "leave", (f"pgid {pgid} is the REAPER'S OWN process group — a reaper "
                         "that kills itself takes the driver with it")
    leader = ps_fields(pgid)
    if leader is None:
        remain = _group_members(pgid)
        if remain:
            return "leave", (f"pgid {pgid}'s LEADER has exited but {len(remain)} "
                             f"process(es) remain in the group ({', '.join(map(str, remain))}). "
                             "The leader's start time was the ownership proof and it is "
                             "gone, so these cannot be verified as ours and are NOT "
                             "signalled. This is a real gap and it is reported rather "
                             "than guessed at")
        return "leave", f"pgid {pgid} has no live leader: the worker is already gone"
    if leader["pgid"] != pgid:
        return "leave", (f"pid {pgid} is alive but its process group is "
                         f"{leader['pgid']}, not {pgid} — it is NOT the group this "
                         "harness started, so its parentage is not established")
    want = rec.get("leaderStart")
    if want and leader["lstart"] != want:
        return "leave", (f"pid {pgid} started at {leader['lstart']!r}, but the record "
                         f"says {want!r} — THE PID HAS BEEN REUSED. Killing it would "
                         "kill a process this harness never started")
    if not want:
        return "leave", (f"pgid {pgid} was recorded without a start time, so its "
                         "identity cannot be re-established — refusing to signal it")
    reader_pid = rec.get("readerPid")
    if not isinstance(reader_pid, int) or reader_pid <= 0:
        return "leave", (f"the record names no readable reader pid ({reader_pid!r}); "
                         "with no reader to be dead, nothing is orphaned")
    if exiting_reader is not None and reader_pid == exiting_reader \
            and exiting_reader in _ancestry():
        return "reap", (f"the reader pid {reader_pid} is THIS PROCESS AND IT IS EXITING, "
                        f"so worker pgid {pgid} is about to be orphaned to init with "
                        "nobody left to read it")
    if exiting_reader is not None and reader_pid == exiting_reader:
        return "leave", (f"pid {exiting_reader} was declared as EXITING, but it is "
                         "not this process nor any of its ancestors — a process may "
                         "declare its own exit and nobody else's, so the claim is "
                         "refused and the live-reader veto still applies")
    reader = ps_fields(reader_pid)
    if reader is not None:
        rwant = rec.get("readerStart")
        if not rwant or reader["lstart"] == rwant:
            return "leave", (f"THE READER IS ALIVE — pid {reader_pid} is still running "
                             f"and still the process recorded at spawn. Its worker "
                             f"(pgid {pgid}) is being read and MUST NOT be reaped")
        return "reap", (f"the reader pid {reader_pid} is alive but started at "
                        f"{reader['lstart']!r} rather than the recorded {rwant!r}, so "
                        f"THE RECORDED READER IS GONE and its pid was reused; worker "
                        f"pgid {pgid} is orphaned")
    return "reap", (f"the reader pid {reader_pid} is GONE and worker pgid {pgid} is "
                    f"still running (started {leader['lstart']}) — nobody can ever "
                    "read its output")


def group_kill(pgid):
    """TERM the group, give it a second, then KILL. ONLY ever killpg."""
    sent = []
    for sig, label in ((signal.SIGTERM, "TERM"), (signal.SIGKILL, "KILL")):
        try:
            os.killpg(pgid, sig)
            sent.append(label)
        except OSError as exc:
            if exc.errno == errno.ESRCH:
                break     # the group is gone; TERM was enough
            return sent, f"{label} to process group {pgid} failed: {exc}"
        if sig is signal.SIGTERM:
            deadline = time.time() + 1.0
            while time.time() < deadline:
                if ps_fields(pgid) is None:
                    return sent, None
                time.sleep(0.1)
    return sent, None


def records_under(path):
    """Records to consider: a worker outdir, a registry dir, or a mission dir."""
    found = []
    if os.path.isfile(path):
        return [path]
    direct = os.path.join(path, RECORD_NAME)
    if os.path.isfile(direct):
        found.append(direct)
    try:
        for name in sorted(os.listdir(path)):
            full = os.path.join(path, name)
            if name.endswith(".json") and os.path.isfile(full):
                found.append(full)
            elif os.path.isdir(full) and os.path.isfile(os.path.join(full, RECORD_NAME)):
                found.append(os.path.join(full, RECORD_NAME))
    except OSError:
        pass
    return found


def cmd_reap(paths, dry_run, exiting_reader=None):
    if os.environ.get("LCARS_REAPER_DISABLE") == "1":
        dry_run = True
        print("worker-reaper: LCARS_REAPER_DISABLE=1 — every decision below is a DRY RUN; "
              "nothing is signalled")
    reaped = 0
    for path in paths:
        for rpath in records_under(path):
            rec, why = load(rpath)
            if rec is None:
                print(f"LEAVE   {rpath}: {why}")
                continue
            action, reason = decide(rec, exiting_reader)
            pgid = rec.get("pgid")
            if action == "leave":
                print(f"LEAVE   pgid={pgid}: {reason}")
                continue
            if dry_run:
                print(f"WOULD REAP pgid={pgid}: {reason}")
                continue
            sent, err = group_kill(pgid)
            if err:
                print(f"LEAVE   pgid={pgid}: {reason} — but {err}")
                continue
            reaped += 1
            print(f"REAPED  pgid={pgid} (sent {'+'.join(sent) or 'nothing'}, cwd "
                  f"{rec.get('cwd')!r}): {reason}")
            outdir = rec.get("outdir")
            if outdir:
                cmd_clear(outdir, pgid)
            else:
                try:
                    os.unlink(rpath)
                except OSError:
                    pass
    print(f"worker-reaper: {reaped} worker group(s) reaped")
    return 0


def cmd_inspect(outdir):
    rpath = outdir if os.path.isfile(outdir) else record_path(outdir)
    rec, why = load(rpath)
    if rec is None:
        print(f"LEAVE   {rpath}: {why}")
        return 0
    action, reason = decide(rec)
    print(f"{'WOULD REAP' if action == 'reap' else 'LEAVE'}   pgid={rec.get('pgid')}: {reason}")
    return 0


def main(argv):
    if len(argv) < 2:
        sys.stderr.write(__doc__.split("Verbs:")[-1])
        return 2
    verb = argv[1]
    try:
        if verb == "register":
            return cmd_register(argv[2], argv[3], argv[4], argv[5] if len(argv) > 5 else None)
        if verb == "clear":
            return cmd_clear(argv[2], argv[3] if len(argv) > 3 else None)
        if verb == "inspect":
            return cmd_inspect(argv[2])
        if verb == "reap":
            args = argv[2:]
            dry = "--dry-run" in args
            exiting = None
            if "--exiting-reader" in args:
                i = args.index("--exiting-reader")
                try:
                    exiting = int(args[i + 1])
                except (IndexError, ValueError):
                    sys.stderr.write("worker-reaper: --exiting-reader needs a pid\n")
                    return 2
                args = args[:i] + args[i + 2:]
            paths = [a for a in args if a != "--dry-run"]
            return cmd_reap(paths, dry, exiting)
    except IndexError:
        sys.stderr.write(f"worker-reaper: '{verb}' is missing an argument\n")
        return 2
    sys.stderr.write(f"worker-reaper: unknown verb '{verb}'\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
