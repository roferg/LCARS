"""Optional last-hop publishers. The collector and renderer never choose an engine."""
import base64
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import fcntl
from html import escape, unescape
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.parse import quote, urlsplit
from urllib.request import urlopen
import uuid


DESTINATIONS = ("off", "file", "gist", "artifact", "viewscreen")
QUEUE = "standups/publish-queue.json"
QUEUE_HINT = ("list with `lcars-ech publish-queue`; after publishing with your own "
              "tool, `lcars-ech publish-queue record <id> <url>`")
LEDGER = "standups/destinations.json"

# S458 — THE OUTBOX LIFECYCLE, NAMED. This queue is a transactional outbox: the
# component that creates the obligation (a driver, or cron) cannot discharge it,
# because publishing an artifact is a tool inside an agent's turn and not an
# executable. The pattern's own rule is that a separate RELAY polls the unsent
# rows, publishes them, and marks them done — so every row needs an explicit
# state, not just "present or absent", and the relay needs to be able to say
# "I tried and it did not work" without the row looking published.
#
#   pending   unsent; the relay still owes this one.
#   published sent; `url` and `publishedAt` are recorded.
#   failed    the relay tried and could not. STILL AN OBLIGATION — it is
#             counted as outstanding and it still alarms when it ages out.
#             `failed` is not a tombstone, it is a pending row that carries
#             its last error, so a run cannot quietly drop a report by
#             failing it once.
#   superseded A NEWER render of the SAME run carries the same report, so this
#             one can never be published: S458 (4) allows ONE artifact per run,
#             updated in place. It is NOT a failure and must not alarm as one.
#             S475: with a 30-minute cadence, every render but the newest is
#             unpublishable the MOMENT it is queued, and the only verbs were
#             `record` and `fail` — so an observer draining a real run on
#             2026-12-27 had to record 16 unpublishable renders as `failed`
#             with a hand-written reason, which left all 16 outstanding and
#             still alarming. The obligation is not dropped: it MOVES to the
#             newer row, which inherits this one's `queuedAt` so the run's
#             report never becomes permanently young (F14's own hole).
#
# OUTSTANDING is what "unsent" means everywhere: a row the relay still owes.
# Deliberately NOT just `status == "pending"` — a failed row that stopped being
# counted is precisely how an obligation disappears without anyone deciding to
# drop it (F14: 13 standups queued over ~20 hours, not one delivered).
PENDING, PUBLISHED, FAILED = "pending", "published", "failed"
SUPERSEDED = "superseded"
# The named marker for a row whose run could not be resolved when it was queued.
# It is NOT a run id: nothing inherits it, `archive_previous_runs` sweeps it, and
# the current run alarms on it while it exists (F6).
UNSCOPED = "unscoped"
LIFECYCLE = (PENDING, PUBLISHED, FAILED, SUPERSEDED)
OUTSTANDING = (PENDING, FAILED)


# S475 — THE DRAINER IS REGISTERED, NEVER INFERRED.
#
# `standup: artifact` cannot work unattended and no code can make it: the
# publisher is a tool inside a model's turn, `artifact_binary` needs an
# executable LCARS_ARTIFACT_BIN that LCARS does not ship, the clock fires from
# launchd with no session attached, and a headless `claude -p --allowedTools
# Artifact` answers NO_ARTIFACT_TOOL. So the only thing that can ever discharge
# an artifact obligation is a LIVE orchestrator draining the queue.
#
# Whether one exists is a FACT SOMEBODY KNOWS AT THE TIME, not something to be
# worked out later by reading a pile of unsent rows — three sessions (S147,
# S156, S188) each burned rounds inferring a fact the producer could have
# written down. So the orchestrator writes it down: `publish-queue attend`.
# Absent that record there is no drainer, and queueing is queueing into the
# void — which is the actual bug three sessions of better bookkeeping never
# touched.
DRAINER = "standups/drainer.json"

# FIX ROUND 1, D3 — A PROMISE NOBODY CHECKS MUST NEVER DISABLE A PATH THAT WORKS.
#
# Round 1 wrote `registeredAt` and never read it. Measured consequence: register
# a drainer, kill the orchestrator (which is how one ends — nobody calls
# `leave`), and seven cadences later there was no `destinations.json` at all and
# not one report of any kind delivered, where the SAME run with no drainer
# registered delivered a `file` report every cadence. The flag turned off a
# working path and nothing could turn it back on: strictly worse than before the
# flag existed.
#
# So a registration is a LEASE, not a declaration. It expires, and an expired
# lease reads as NO DRAINER — the safe direction, where the fallback returns.
# The drainer re-asserts it with the same `attend` it already ran to make the
# promise, which is the smallest mechanism that cannot go stale silently; and
# when it names its pid, that pid is probed, so a killed orchestrator stops
# counting at the next read instead of at the next lease boundary.
# FIX ROUND 2, R4 — THE LEASE IS DERIVED FROM THE CADENCE, NOT GUESSED AT.
#
# 3600s is a judgement about ONE cadence. Measured on a `cadence: 4h` run with a
# drainer re-asserting once per cadence exactly as the playbook instructs: the
# lease expired at +1h and `deliverable` answered no at +1h, +2h, +3h and +4h —
# a diligent, live drainer read as stale for three hours out of every four, so
# the run downgraded to file while somebody was genuinely attending. The cadence
# ceiling is seven days, so this is reachable, not theoretical.
#
# The cadence is a string (`4h`) and the ONE parser for it is
# `standup-clock.py:cadence_seconds`; importing it here would be circular and a
# second parser is the sin this session already paid for. So the REGISTRAR
# passes the seconds in — `ech.sh:cmd_publish_queue` asks `standup-clock.py
# cadence-seconds`, which reads this run's own cadence through that one parser —
# and the lease is derived from it here, at registration, once.
#
# ONE CADENCE OF GRACE: a drainer re-asserting at each cadence boundary against a
# lease of exactly one cadence would race its own expiry, so the lease is two.
# That bounds trust in a dead drainer at two cadences, which is what the probed
# pid is for: a killed orchestrator stops counting at the next read, not at the
# next lease boundary. 3600 stays as the FLOOR — and it is exactly 2 × the
# 30-minute cadence it was first chosen for.
DRAINER_LEASE_SECONDS = 3600


def drainer_lease_seconds(cadence_seconds=None):
    value = os.environ.get("LCARS_DRAINER_LEASE_SECONDS")
    if not value:
        if cadence_seconds:
            return max(DRAINER_LEASE_SECONDS, 2 * int(cadence_seconds))
        return DRAINER_LEASE_SECONDS
    try:
        seconds = int(float(value))
    except ValueError as fault:
        raise ValueError(f"LCARS_DRAINER_LEASE_SECONDS={value!r} is not a number of "
                         f"seconds ({fault})") from fault
    if seconds <= 0:
        raise ValueError(f"LCARS_DRAINER_LEASE_SECONDS={value!r} must be positive; a "
                         f"lease that has already expired is not a registration")
    return seconds


def moment(value):
    """One ISO stamp as epoch seconds, or None when it cannot be told."""
    if not isinstance(value, str):
        return None
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return None if when.tzinfo is None else when.timestamp()


def process_alive(pid):
    """Whether `pid` is a live process. None when the question cannot be answered."""
    try:
        os.kill(int(pid), 0)
    except (TypeError, ValueError):
        return None
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # alive and owned by somebody else
    except OSError:
        return None
    return True


def drainer_status(root, scope):
    """(the registration on disk or None, the named reason it is NOT live or None).

    Two values because the reason is worth saying out loud: "a drainer went away
    and nobody said so" is a different sentence from "nobody ever registered",
    and the captain's cure for the two is different.
    """
    try:
        record = read_object(root / DRAINER)
    except (OSError, ValueError):
        return None, None
    who = record.get("who")
    if not isinstance(who, str) or not who.strip():
        return None, None
    # A registration belongs to one run, exactly as a queue row does (F15). A
    # dead run's drainer is not this run's drainer.
    if scope is not None and record.get("scope") != scope:
        return record, (f"the registered drainer {who!r} attends "
                        f"{record.get('scope')!r}, not this run ({scope})")
    alive = process_alive(record.get("pid"))
    if alive is False:
        return record, (f"the registered drainer {who!r} named pid {record.get('pid')}, "
                        f"and that process is gone — a killed orchestrator does not "
                        f"call `publish-queue leave`")
    expires = moment(record.get("expiresAt"))
    current = moment(stamp())
    if expires is None:
        return record, (f"the registration for {who!r} records no usable lease expiry, "
                        f"so nothing can tell whether it is still being attended")
    if current is not None and current >= expires:
        return record, (f"the lease {who!r} took at {record.get('registeredAt')} expired "
                        f"at {record.get('expiresAt')} and was never re-asserted")
    return record, None


def drainer(root, scope):
    """The orchestrator that has promised to drain THIS run's queue, or None.

    LIVE ones only. An expired or dead registration is not a drainer, because
    the whole point of the record is that something will actually publish.
    """
    record, stale = drainer_status(root, scope)
    return None if stale else record


def spell_seconds(seconds):
    """A duration a reader can act on — `4h 32m`, never `16320`."""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    hours, minutes = seconds // 3600, (seconds // 60) % 60
    if hours and minutes:
        return f"{hours}h {minutes}m"
    return f"{hours}h" if hours else f"{minutes}m"


def attending_lines(root):
    """WHO is attending this run's queue, and how long they have held the lease.

    FIX ROUND 2, R3 (the visibility half) — THE LIMIT HE CAN SEE.
    A lease proves a process exists; it does not prove anybody is draining. That
    is the honest limit of the mechanism and this round does not pretend to
    detect negligence. What it stops doing is HIDING it: the listing never said
    who was attending, so the captain could not see from the one command every
    alarm points him at that something had held a lease for four and a half
    hours and delivered nothing. A drainer that registers and never publishes is
    loud (one row carrying the true original age, `due` firing every cadence);
    this is the line that names WHO is making that noise.
    """
    try:
        scope = run_scope(root)
    except (OSError, ValueError, KeyError, TypeError):
        scope = None
    if not scope:
        # No run, so there is nothing to attend and nobody to name. The line
        # above has already said there is no current run.
        return []
    record, stale = drainer_status(root, scope)
    if record is None:
        return ["attending: NOBODY — no orchestrator has registered to drain this run's "
                "queue, and nothing unattended can publish an artifact. An orchestrator "
                "that can publish registers with `lcars-ech publish-queue attend "
                "\"<who>\" [<pid>]`."]
    since = record.get("heldSince") or record.get("registeredAt")
    taken, current = moment(since), moment(stamp())
    held = (spell_seconds(current - taken) if taken is not None and current is not None
            and current >= taken else "an unreadable time")
    lease = record.get("leaseSeconds")
    derived = (f" (this run's cadence is {spell_seconds(record['cadenceSeconds'])})"
               if record.get("cadenceSeconds") else "")
    # A registration belongs to ONE run (F15), so a record from another run is
    # named as what it is rather than described as this run's.
    owner = ("this run's lease" if record.get("scope") == scope
             else f"a lease on {record.get('scope')!r}, NOT this run,")
    lines = [f"attending: {record.get('who')!r}"
             + (f" (pid {record['pid']})" if record.get("pid") is not None
                else " (NO PID NAMED, so nothing can probe whether it is still alive)")
             + f" has held {owner} {held}, since {since}; the lease runs "
             + (f"{spell_seconds(lease)}{derived}" if lease else "an unrecorded length")
             + f" and expires {record.get('expiresAt')}"
             + (f" (last re-asserted {record.get('registeredAt')})"
                if record.get("registeredAt") != since else "") + "."]
    if stale:
        # FIX ROUND 3, F3 — A TRUE DIAGNOSIS WITH THE WRONG REMEDY. The
        # foreign-run branch inherited the expiry case's sentence, so a
        # registration that attends ANOTHER run told the reader this run
        # reports to file "until the lease is re-asserted" — re-asserting that
        # other run's lease would never help this one. The cure for a foreign
        # registration is a registration FOR THIS RUN.
        cure = ("the lease is re-asserted" if record.get("scope") == scope else
                "an orchestrator registers for THIS run with `lcars-ech publish-queue "
                "attend \"<who>\" [<pid>]`; re-asserting the "
                f"{record.get('scope')!r} lease would not help this run")
        lines.append(f"  NOT LIVE: {stale}. This run therefore reports to file until "
                     f"{cure}.")
        return lines
    try:
        drained = len([entry for entry in queue_entries(root)
                       if entry.get("status") == PUBLISHED
                       and (scope is None or entry.get("scope") in (scope, UNSCOPED))
                       and (moment(entry.get("publishedAt")) or 0) >= (taken or 0)])
    except (OSError, ValueError):  # QueueUnreadable included — a corrupt queue
        return lines               # is a side-file fault, never instead of this line
    lines.append(f"  {drained} of this run's rows have been published in that time. A "
                 f"LEASE PROVES A PROCESS EXISTS, NOT THAT ANYBODY IS DRAINING — "
                 f"nothing here detects negligence, so read this line: a long hold with "
                 f"nothing published is a drainer that is not draining.")
    return lines


def register_drainer(root, scope, who, pid=None, cadence_seconds=None):
    who = str(who).strip()
    if not who:
        raise ValueError("publish-queue attend <who>: name the orchestrator that will "
                         "drain this run's queue; an unnamed drainer is no drainer")
    # D12: the registration verifies what it CAN. A name cannot be checked, so
    # the optional pid is the thing a caller can offer that is checkable — and
    # a pid that is already dead is refused at the door rather than trusted for
    # a whole lease.
    if pid is not None:
        if process_alive(pid) is False:
            raise ValueError(f"publish-queue attend: pid {pid} is not a live process, so "
                             f"it cannot drain anything; register the pid of the "
                             f"orchestrator that will actually publish, or omit it")
        try:
            pid = int(pid)
        except (TypeError, ValueError) as fault:
            raise ValueError(f"publish-queue attend: pid {pid!r} is not a process id "
                             f"({fault})") from fault
    (root / "standups").mkdir(parents=True, exist_ok=True)
    taken = stamp()
    lease = drainer_lease_seconds(cadence_seconds)
    expires = datetime.fromisoformat(taken.replace("Z", "+00:00")) \
        + timedelta(seconds=lease)
    # FIX ROUND 2, R3 — HOW LONG THIS NAME HAS BEEN CLAIMING TO ATTEND.
    #
    # `registeredAt` moves forward on every re-assertion, so it can only ever
    # say "a minute ago" — and the thing the captain cannot see from the listing
    # is that something has held a lease for four and a half hours and published
    # nothing. So the FIRST registration of this name for this run is kept
    # across re-assertions. Deliberately kept across a LAPSED one too: the gap is
    # itself part of what this name has been doing, and restarting the clock
    # would hide the total. A different name, or a different run, starts its own.
    try:
        previous = read_object(root / DRAINER)
    except (OSError, ValueError):
        previous = {}
    held_since = taken
    if previous.get("who") == who and previous.get("scope") == scope:
        held_since = previous.get("heldSince") or previous.get("registeredAt") or taken
    record = {"who": who, "scope": scope, "registeredAt": taken,
              "heldSince": held_since, "leaseSeconds": lease,
              "expiresAt": expires.strftime("%Y-%m-%dT%H:%M:%SZ")}
    if cadence_seconds:
        # Where the lease came from, beside it — a lease nobody can account for
        # is the 3600 this round had to go and find.
        record["cadenceSeconds"] = int(cadence_seconds)
    if pid is not None:
        record["pid"] = pid
    write_object(root / DRAINER, record)
    return record


def undeliverable(root, scope, target):
    """Named reason `target` cannot reach the captain for this run, or None.

    The ONE reader of that question, so `init`, `record`, the render and the
    clock cannot give four different answers about the same run.
    """
    if target != "artifact":
        return None
    binary = os.environ.get("LCARS_ARTIFACT_BIN")
    if binary and shutil.which(binary):
        return None
    record, stale = drainer_status(root, scope)
    if record and not stale:
        return None
    detail = (f"LCARS_ARTIFACT_BIN={binary!r} is not executable or not on PATH"
              if binary else "LCARS_ARTIFACT_BIN is unset (LCARS ships none, and the "
                             "artifact tool is a tool call, not a binary)")
    # D3: a registration that WENT STALE is a different sentence from one that
    # was never made, and the cure differs — re-assert the lease, versus take
    # one. Saying "no drainer registered" about a dead one would be the same
    # unchecked promise, re-told.
    lapsed = (f"THE REGISTERED DRAINER IS NOT LIVE: {stale}. " if stale else
              "NO DRAINER REGISTERED for this run and no artifact publisher: ")
    return (f"{lapsed}{detail}, "
            "and nothing live has undertaken to drain the publish queue — so an artifact "
            "standup would queue into the void and alarm about it every cadence. Cure: "
            "an orchestrator that CAN publish registers itself with `lcars-ech "
            "publish-queue attend \"<who>\"` and RE-ASSERTS it each cadence while it "
            "drains the queue; otherwise report to file.")


# `ech.sh:ap_lock` waits 100 × 0.05s before it breaks a lock it takes to be held
# by a dead process. The same number here, for the same reason — see below.
AUTOPILOT_LOCK_SECONDS = 5.0


@contextmanager
def autopilot_lock(root):
    """`ech.sh:ap_lock`, taken from Python — THE SAME LOCK, not a second one.

    FIX ROUND 2, R5. `record_downgrade` read-modify-writes `autopilot.json`, and
    the render that calls it is CRON-DRIVEN while every `ech.sh record` is
    agent-driven: two writers of one file, genuinely concurrent. Every other
    writer of that file takes `ap_lock`, which is a `mkdir` of
    `autopilot.json.lock` with a five-second self-heal (100 tries × 0.05s) for
    the holder that died without releasing it. An advisory `flock` would not
    interlock with a `mkdir` at all, so this is the same protocol over the same
    path — NOT `queue_lock`, which guards the queue and would interlock with
    nothing here.

    The lost write was never demonstrated (a render raced against `record
    claudeCeilingPct` landed both), so this is structural: an undemonstrated
    lost write in the RUN RECORD is not worth leaving.

    IT YIELDS INSTEAD OF SLEEPING, on purpose. `standup-publish.test.py:
    test_standup_path_has_no_scheduling` forbids `sleep` anywhere on this path —
    the standup renderer must never acquire a clock of its own — and a `select`
    or `monotonic` loop dressed up as a wait would be that guard evaded rather
    than respected. Contention here is one read plus one write of a small JSON
    file, so the spin is microseconds in every case except a holder that died,
    which is the case the five seconds exist for. The wait matches `ap_lock`'s
    exactly BECAUSE it must: breaking the lock sooner than the other writer does
    would break it out from under a live holder.
    """
    lock = root / "autopilot.json.lock"
    deadline = time.monotonic() + AUTOPILOT_LOCK_SECONDS
    while True:
        try:
            lock.mkdir(parents=True)
            break
        except FileExistsError:
            if time.monotonic() >= deadline:
                # `ap_lock`'s own self-heal: after this long the holder is taken
                # to be gone (a kill -9, a closed lid) and the lock is broken.
                shutil.rmtree(lock, ignore_errors=True)
                deadline = time.monotonic() + AUTOPILOT_LOCK_SECONDS
            else:
                os.sched_yield()
    try:
        yield
    finally:
        shutil.rmtree(lock, ignore_errors=True)


def restore_cure(requested):
    """The ONE command that puts `requested` back, said wherever the downgrade is.

    FIX ROUND 2, R2 — THE DOWNGRADE WAS STICKY AND RECOVERY WAS UNDOCUMENTED.
    One unattended cadence rewrote `report.destination` to `file` permanently: a
    drainer registering afterwards changed nothing, the next cadence still
    reported to file, and NO SURFACE said how to get `artifact` back. That is the
    night-watch shape exactly — the captain asks for an artifact report, one
    unattended cadence happens first, and he quietly never gets it. The record is
    his to restore, so every surface that reports the downgrade says the command
    that lifts it, and `record report.destination` clears the record when it does.
    """
    return (f"RESTORE {requested}: an orchestrator that can publish registers itself "
            f"with `lcars-ech publish-queue attend \"<who>\" [<pid>]` and re-asserts it "
            f"each cadence; then `lcars-ech record report.destination {requested}` puts "
            f"the destination back and RETIRES this record. No re-`init` is needed, and "
            f"`init` is not the cure — it would discard the whole run.")


def standing_downgrade(run):
    """The recorded downgrade STILL IN FORCE for `run`, or None.

    FIX ROUND 2, R1 — A STALE DOWNGRADE WAS RENDERED AS CURRENT TRUTH.
    Measured: a cadence with no drainer records the downgrade, then a live
    orchestrator registers and `record report.destination artifact` restores the
    destination — and the captain's own surface then read "REPORT DOWNGRADED:
    this run reports to artifact, not the artifact it asked for", with "NO
    DRAINER REGISTERED" beside a live lease sitting on disk, about a downgrade
    that was not in force at all. Three falsehoods in one breath, on the exact
    surface this session built to make that line honest.

    A downgrade describes ONE substitution: asked for X, delivering Y. Once the
    run is no longer delivering Y it is history, not truth — so it is read
    through here and nowhere else, and the writer that ends the substitution
    (`lcars-ech record report.destination`) retires the record outright.
    """
    report = run.get("report") if isinstance(run, dict) else None
    if not isinstance(report, dict):
        return None
    standing = report.get("downgrade")
    if not isinstance(standing, dict) or not standing.get("requested"):
        return None
    if report.get("destination") != standing.get("effective"):
        return None
    if standing.get("requested") == report.get("destination"):
        return None
    return standing


def record_downgrade(root, requested, reason):
    """Write the mid-run loss of deliverability ONTO THE RUN RECORD. None if nothing to do.

    FIX ROUND 1, D4 AND D7 — A DOWNGRADE THAT IS NOT RECORDED IS NOT A DOWNGRADE.
    Round 1 wrote `report.downgrade` only in `prepare()` (init) and rendered it
    only from `cmd_init`, so EVERY mid-run loss of deliverability produced no
    record and no ⚠ on any surface he reads later — and `publish-queue leave`,
    the verb that creates that loss on purpose, left `report.destination` saying
    `artifact` with no downgrade beside it. A `required: true` artifact
    obligation was then discharged by a `file` receipt and the run could report
    done. A-3's lesson, which this session's own header quotes: a record nobody
    renders is bookkeeping.

    So the record stops claiming the destination it cannot deliver, which is
    what lets `unmet()` be satisfied honestly instead of by substitution.
    """
    path = root / "autopilot.json"
    # R5: the whole read-modify-write under the SAME lock every other writer of
    # this file takes, because the render that calls this is cron-driven and
    # `ech.sh record` is agent-driven.
    with autopilot_lock(root):
        return _record_downgrade(path, requested, reason)


def _record_downgrade(path, requested, reason):
    run = read_object(path)
    report = run.get("report")
    if not isinstance(report, dict) or report.get("destination") != requested:
        return None
    if report.get("required"):
        # S459's precedent, honoured mid-run: a REQUIRED published standup to an
        # undeliverable destination is refused, not quietly substituted. There
        # is no automatic downgrade of a contract — the run keeps asking for
        # what it was told to deliver, `unmet()` says it is unmet, and the gate
        # holds until a drainer is registered or the captain changes the
        # contract himself.
        return None
    downgrade = {"requested": requested, "effective": "file", "reason": reason,
                 "recordedAt": stamp()}
    run["report"] = {**report, "destination": "file", "downgrade": downgrade}
    write_object(path, run)
    return downgrade


def effective_destination(root):
    """(destination this run can ACTUALLY deliver, downgrade record or None).

    S475: the render path used to ask only what the captain ASKED for. A run
    nobody can drain then rendered to `artifact`, failed, queued, and alarmed,
    every thirty minutes, for twenty hours — the measured capstone shape.
    """
    target = destination(root)
    try:
        scope = run_scope(root)
    except (OSError, ValueError, KeyError, TypeError):
        scope = None
    reason = undeliverable(root, scope, target)
    if reason:
        # `fresh`: this render DISCOVERED the loss. Only a fresh one shouts on
        # stderr and writes the run record — a downgrade already recorded is a
        # standing fact, and restating it every thirty minutes is precisely the
        # noise the captain filed this session about.
        return "file", {"requested": target, "effective": "file", "reason": reason,
                        "fresh": True}
    # A downgrade ALREADY RECORDED still belongs on every receipt (fix round 1,
    # D7): a reader holding the twenty-fourth receipt must be able to tell the
    # report was not the one that was asked for, without going to find the run
    # record. Said once, carried everywhere.
    if target == "file":
        # R1: read through the ONE reader of that record, which answers whether
        # the substitution it describes is still the one happening.
        standing = standing_downgrade(read_object(root / "autopilot.json"))
        if standing:
            return target, {**standing, "effective": "file", "fresh": False}
    return target, None


class Unavailable(ValueError):
    """No publisher this process can call; the orchestrator must publish it in its turn.

    An orchestrator's artifact capability is a tool inside its own turn, not an
    executable, so a driver cannot block on it. It queues instead.
    """


def destination(root):
    run = read_object(root / "autopilot.json")
    value = run.get("report", {}).get("destination",
                read_object(root / "config.json").get("standup", "file"))
    if value not in DESTINATIONS:
        raise ValueError("invalid standup destination; use lcars update --standup "
                         "<off|file|gist|artifact|viewscreen>")
    if value == "off":
        raise ValueError("standups are off; use lcars update --standup file to enable")
    return value


def read_object(path):
    value = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain an object")
    return value


def write_object(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    os.replace(temporary, path)


def stamp():
    """The run's own clock, not the wall clock.

    S458, found by driving the S449 capstone rig: this used to read
    `datetime.now()` unconditionally while every other part of the reporting
    path (`standup-clock.py:now`, the heartbeat, the rig, every replay) reads
    `LCARS_NOW`. The monitor asks "how long has this row been outstanding",
    and with the row's `queuedAt` on one clock and the heartbeat's `now` on
    another, that question had no answer: under a simulated clock every row was
    stamped in the future, its age came out negative, and AN UNSENT ROW COULD
    NEVER AGE OUT. The alarm was unreachable by anything that replays a run —
    which is every proof this session has, and the recorded 20-hour run the
    whole fault was measured on.
    """
    value = os.environ.get("LCARS_NOW")
    if not value:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # FIX ROUND 1, C-2: A BAD CLOCK IS REFUSED, NOT SILENTLY REPLACED BY THE
    # WALL CLOCK. Round 1 fell back here, which re-opened the exact hole the
    # capstone rig had just found: under `LCARS_NOW=garbage`, or a naive
    # timestamp, the row got a wall-clock `queuedAt` in a simulated run's
    # future, its age came out negative, and it was excluded from
    # `overdue_entries` for ever. `standup-clock.now()` REFUSES the same input,
    # and two modules disagreeing about what a bad clock means is how this
    # bites. The raise is caught by every caller that already handles a queue
    # fault by name, so a receipt is never lost — only a lie is.
    try:
        if re.fullmatch(r"\d+(?:\.\d+)?", value):
            when = datetime.fromtimestamp(float(value), timezone.utc)
        else:
            when = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if when.tzinfo is None:
                raise ValueError("it must include a timezone")
    except (ValueError, OverflowError, OSError) as fault:
        raise ValueError(f"LCARS_NOW={value!r} is not a usable time ({fault}), so a queued "
                         f"report cannot be stamped with a reliable age; unset it or give "
                         f"it a timezone-qualified ISO time or Unix seconds") from fault
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class QueueBusy(ValueError):
    """Another process holds the queue lock; the caller must not wait for it."""


@contextmanager
def queue_lock(root, name="publish-queue", directory="standups"):
    """The ONE non-blocking queue lock in LCARS.

    S464 generalised the two fixed names into parameters and changed nothing
    else, because the picture obligation is the SAME transactional outbox with
    a different payload, and a second hand-rolled `flock` would be a second
    thing that can be subtly wrong. Both defaults are S458's own values, so
    every existing caller is byte-for-byte unaffected.
    """
    # One non-blocking attempt, never a wait: a driver that waited here could hang
    # the factory. On contention the caller defers; it never sleeps or retries.
    (root / directory).mkdir(parents=True, exist_ok=True)
    path = root / directory / f".{name}.lock"
    with path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            # THE WORDING IS THE CONTRACT, NOT DECORATION. `standup-publish-queue`
            # asserts the receipt's `queueError` says "publish queue busy", and a
            # generalisation that quietly reworded it would have broken a
            # recorded behaviour to tidy an internal name. The label is derived
            # from the queue's own name so every queue gets the same sentence.
            raise QueueBusy(f"{name.replace('-', ' ')} busy: {path} "
                            "is held by another process") from None
        yield


class QueueUnreadable(ValueError):
    """The queue cannot be read, for any reason; one condition, whatever its cause."""


def queue_entries(root):
    path = root / QUEUE
    try:
        record = read_object(path)
        entries = record.get("entries", [])
        if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
            raise ValueError(f"{path} entries must be a list of objects")
        return entries
    except json.JSONDecodeError as error:
        raise QueueUnreadable(f"{path} is not valid JSON: {error}") from error
    except Exception as error:
        # Deliberately not a list of kinds (a directory, mode 000, binary, wrong
        # shape...): any failure to read the queue is the same named fault.
        detail = str(error) or type(error).__name__
        raise QueueUnreadable(detail if str(path) in detail
                              else f"{path} cannot be read: {detail}") from error


def waiting(root):
    """Every row the relay still owes: unsent, whether or not it has failed once."""
    return [entry for entry in queue_entries(root) if entry.get("status") in OUTSTANDING]


def run_scope(root):
    """The scope every row of THIS run carries. F15: a report belongs to a run.

    `init --force` starts a new run in the same directory, so a queue keyed by
    nothing but the repo handed the new run the PREVIOUS run's 13 unsent rows,
    each still naming the old run's id. Scope is how a row says which run owes
    it; `archive_previous_runs` reads the same key to set the others aside.
    """
    run = read_object(root / "autopilot.json")
    return "run:" + str(run["startedAt"]) if "startedAt" in run else None


def scoped(root, scope):
    return [entry for entry in queue_entries(root) if entry.get("scope") == scope]


def run_destination(root, scope, target):
    """The ONE report this run publishes to `target`, if one is recorded yet.

    S458 (4): publication updates one artifact IN PLACE, per run. This is the
    single recorded answer to "which one" — read by the queue listing (so the
    relay is told what to update rather than guessing) and enforced by
    `record_published` (so a relay that created a second one is refused).
    """
    if not scope:
        return None
    saved = read_object(root / LEDGER).get(scope)
    if not isinstance(saved, dict):
        return None
    recorded = saved.get(target)
    if isinstance(recorded, dict) and isinstance(recorded.get("url"), str) \
            and recorded["url"]:
        return recorded
    return None


def url_owner(root, url, scope):
    """The OTHER run in this repository that already publishes to `url`, or None.

    FIX ROUND 1, A-1. The round-1 uniqueness check asked only "does THIS run
    already have a recorded URL", which is silent about the failure that
    actually happens: a relay reusing the URL it remembers from the PREVIOUS
    run. That satisfies the obligation for ever while the captain's report is
    another run's page — F15's exact shape, in a new place, inside the fix
    for F15. A URL is a report; a report belongs to one run.
    """
    for other, saved in read_object(root / LEDGER).items():
        if other == scope or not isinstance(saved, dict):
            continue
        for kind, recorded in saved.items():
            if isinstance(recorded, dict) and recorded.get("url") == url:
                return other, kind
    return None


def foreign_row(root, entry):
    """Named reason this row is not the CURRENT run's to mark, or None.

    FIX ROUND 1, A-1: `record_failed` had no scope check at all, so a relay
    could mark a previous run's orphan and believe it had discharged this run's
    obligation. `init` archives prior scopes out of the active queue, so a
    foreign row reaching here is already an anomaly worth naming rather than
    silently acting on.

    An UNREADABLE run record is not a mismatch: without knowing which run is
    current there is nothing to compare, so the check abstains rather than
    inventing a refusal. `due()`'s own guard covers the reporting side of that
    same corruption.
    """
    try:
        current = run_scope(root)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    scope = entry.get("scope")
    if current is None or scope is None or scope == current:
        return None
    return (f"{entry.get('id')} belongs to {scope}, not to this run ({current}); "
            f"a relay drains its OWN run's rows. `lcars-ech init` archives prior "
            f"scopes out of the active queue — if this one survived that, archive "
            f"or remove it rather than publishing it as this run's report.")


def entry_age(entry, now):
    """Seconds this row has been outstanding, or None when it cannot be told."""
    queued = entry.get("queuedAt")
    if not isinstance(queued, str):
        return None
    try:
        when = datetime.fromisoformat(queued.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        return None
    return now - when.timestamp()


def outstanding_for(root, scope):
    """Rows THIS run must drain: its own, plus any orphan no run owns (F6)."""
    return [entry for entry in queue_entries(root)
            if entry.get("status") in OUTSTANDING
            and (scope is None or entry.get("scope") in (scope, UNSCOPED))]


def overdue_entries(root, now, interval, scope=None):
    """S458 (3): THE MONITORING THE PATTERN REQUIRES AND OURS DID NOT HAVE.

    An unsent row older than one cadence is itself an alarm. A queue nobody
    watches is how 20 hours disappeared with cron running correctly the whole
    time: the rows piled up, the count was printed on a heartbeat nobody was
    required to act on, and nothing ever said "this one is late".

    Oldest first, so the caller's headline names a FIXED moment (the oldest
    row's own queuedAt) rather than a duration that grows on every tick — the
    same dedupe discipline `stalled-alarms.py:blocked_what` documents.
    """
    return overdue_rows(queue_entries(root), now, interval, scope)


def overdue_rows(entries, now, interval, scope=None, outstanding=OUTSTANDING):
    """S458's selection, lifted out of the publish queue so S464 reuses IT.

    The picture obligation needs the identical question — "which outstanding
    row is older than one cadence, oldest first" — and the identical answer for
    a row whose age cannot be told, which is OVERDUE, never fine. Copying
    fourteen lines would have been two implementations of the rule the row
    calls its own: an absence of evidence is a RED, not a pass.
    """
    rows = []
    for entry in entries:
        if entry.get("status") not in outstanding:
            continue
        # F6: an `unscoped` orphan belongs to no run, so the CURRENT run is the
        # only thing that can ever act on it. Excluding it made it silent in
        # every alarm while still being counted in the bare queue line.
        if scope is not None and entry.get("scope") not in (scope, UNSCOPED):
            continue
        age = entry_age(entry, now)
        if age is None or age >= interval:
            rows.append((entry, age))
    rows.sort(key=lambda row: (row[1] is not None, -(row[1] or 0)))
    return rows


def run_report(root):
    run = read_object(root / "autopilot.json")
    if "startedAt" not in run:
        return "standup report: no current run recorded"
    scope = "run:" + str(run["startedAt"])
    target = run.get("report", {}).get("destination",
                 read_object(root / "config.json").get("standup", "file"))
    heading = f"current run report: scope={scope} destination={target}"
    # S475: `publish-queue` is the ONE command every alarm tells the reader to
    # run, so it is where a destination that cannot be delivered has to say so.
    # A run reporting to `file` because nothing can drain its queue must not
    # read, here, as a run that asked for `file`.
    undelivered = undeliverable(root, scope, target)
    if undelivered:
        heading += f" - DOWNGRADED to file: {undelivered}"
        return heading
    # And a downgrade ALREADY RECORDED keeps saying so here (fix round 1, D7).
    # Once the run record is rewritten to `file` the live check is silent — of
    # course it is, `file` is deliverable — and round 1's one ⚠ then existed
    # only at `init`. A record nobody renders is bookkeeping.
    #
    # FIX ROUND 2, R1 AND R2: read through `standing_downgrade`, so a record that
    # describes a substitution no longer happening is history and says nothing —
    # this line once read "DOWNGRADED from artifact" on a run whose destination
    # was artifact again, with a live lease on disk. And when it IS in force it
    # names the command that lifts it, because a downgrade nobody can undo is
    # how one unattended cadence took the captain's report away for the night.
    standing = standing_downgrade(run)
    if standing:
        heading += (f" - DOWNGRADED from {standing['requested']}: "
                    f"{standing.get('reason')} {restore_cure(standing['requested'])}")
    if target == "off":
        return f"{heading} - not published (reporting off)"
    if target not in DESTINATIONS:
        raise ValueError(f"invalid standup destination {target!r}")
    path = root / "standups/destinations.json"
    saved = read_object(path).get(scope, {})
    if not isinstance(saved, dict):
        raise ValueError(f"{path}: recorded run destinations must contain an object")
    report = saved.get(target)
    if report is None:
        return f"{heading} - not published yet (no recorded URL)"
    if not isinstance(report, dict) or not isinstance(report.get("url"), str) \
            or not report["url"]:
        raise ValueError(f"{path}: recorded standup destination must contain a URL")
    return f"{heading} - published; URL={report['url']}"


def archive_previous_runs(root, scope):
    """Set aside prior runs' entries intact before the new run can use the queue."""
    if not (root / QUEUE).exists():
        return 0, None
    with queue_lock(root):
        entries = queue_entries(root)
        # FIX ROUND 1, F6: `unscoped` IS SWEPT TOO. Round 1 named the orphan and
        # left it in place — never archived (this filter only knew `run:`
        # prefixes), never alarmed on, counted only in the bare queue line, and
        # outliving every run in the directory. Renaming an orphan is not
        # removing one. A row no run owns is, by definition, not the new run's
        # to inherit, so it is set aside intact with the rest.
        archived = [entry for entry in entries
                    if (str(entry.get("scope", "")).startswith("run:")
                        and entry["scope"] != scope)
                    or entry.get("scope") == UNSCOPED]
        if not archived:
            return 0, None
        directory = root / "standups/publish-queue-archive"
        directory.mkdir(exist_ok=True)
        path = directory / (uuid.uuid4().hex + ".json")
        with path.open("x") as output:
            json.dump({"archivedAt": stamp(), "entries": archived}, output, indent=2)
            output.write("\n")
        record = read_object(root / QUEUE)
        record["entries"] = [entry for entry in entries if entry not in archived]
        write_object(root / QUEUE, record)
        return len(archived), path


def queued_entry(root, directory):
    """The queue entry for this standup snapshot, if one was ever recorded."""
    for entry in queue_entries(root):
        if entry.get("id") == directory.name:
            return entry
    return None


def enqueue(root, mission, scope, directory, target, reason):
    """Record a pending publish; one entry per standup snapshot, never a second."""
    # F15: EVERY ROW NAMES ITS RUN, with no exception for the failure that
    # queued it. `publish()` computes `scope` only after it has read
    # autopilot.json, so any fault raised before that line (an unreadable run
    # record, a destination ledger that will not parse) used to queue a row
    # with `scope: null` — a row no run owns, which `archive_previous_runs`
    # skips for ever (it archives `run:`-prefixed scopes) and which therefore
    # outlives every run in the directory. Resolve it here, where the run
    # record is read again for exactly this purpose, and fall back to a NAMED
    # unscoped marker so an un-attributable row is visible rather than silent.
    if not scope:
        try:
            scope = run_scope(root) or UNSCOPED
        except (OSError, ValueError):
            scope = UNSCOPED
    with queue_lock(root):
        entries = queue_entries(root)
        entry = next((e for e in entries if e.get("id") == directory.name), None)
        if entry is None:
            entry = {"id": directory.name, "status": PENDING, "destination": target,
                     "standup": str((directory / "index.html").resolve()),
                     "mission": mission, "scope": scope, "queuedAt": stamp(),
                     "reason": reason}
            retire_superseded(entries, entry)
            entries.append(entry)
            write_object(root / QUEUE, {"entries": entries})
        elif entry.get("status") == FAILED:
            # Re-offered to the relay. The failure history stays on the row;
            # only its state returns to unsent. `queuedAt` is NOT reset — the
            # obligation is as old as it ever was, and resetting it would let a
            # row that keeps failing stay permanently young and never alarm.
            entry["status"] = PENDING
            entry["reason"] = reason
            write_object(root / QUEUE, {"entries": entries})
        return entry, sum(e.get("status") in OUTSTANDING for e in entries)


SUPERSEDED_BY_NEWER = ("a newer render of this run carries the same report; one run "
                       "publishes ONE report, updated in place")


def same_report(one, other):
    """Whether two rows are two renders of THE SAME report.

    FIX ROUND 1, D6: round 1 matched on scope and destination and ignored
    `mission`, so a MISSION standup and the RUN report retired each other as
    "the same report" — measured in both orders, with the survivor inheriting
    the other report's `queuedAt` on top. Two renders of one run reading as one
    waiting item is the new truth this session is for; a mission report and a
    run report reading as one is a dropped obligation wearing its clothes.
    """
    return (one.get("scope") == other.get("scope")
            and one.get("destination") == other.get("destination")
            and one.get("mission") == other.get("mission"))


def retire_in_favour_of(entry, newest, reason=None):
    """Retire ONE row because `newest` carries its report. THE ONE RETIREMENT WRITER.

    FIX ROUND 1, D2 — TWO IMPLEMENTATIONS OF ONE RULE IS WHAT PRODUCED THE BUG.
    Round 1 had the enqueue path (`retire_superseded`) move the obligation's age
    onto the survivor, and the hand verb (`record_superseded`) reference
    `queuedAt` zero times. Measured on the captain's real queue: 21 rows, oldest
    owed since 2026-12-27T05:17:05Z, drained by hand exactly as the playbook
    says — and the survivor then read "oldest queued 21:47:04Z". An obligation
    owed for 16½ hours read as ten minutes old, which is the same disappearing
    obligation three sessions were spent on, achieved with a friendlier word.
    So both paths call THIS, for the same reason `undeliverable()` is the one
    reader of deliverability: paths that cannot diverge do not diverge.
    """
    entry.update(status=SUPERSEDED, supersededAt=stamp(),
                 supersededBy=newest["id"],
                 supersededReason=reason or SUPERSEDED_BY_NEWER)
    entry.pop("lastError", None)
    # THE OBLIGATION MOVES, IT IS NOT DROPPED. The survivor carries the oldest
    # retired row's `queuedAt`, so `overdue_rows` still measures how long THIS
    # RUN'S REPORT has been owed and still names a fixed moment. Its own render
    # time is kept as `renderedAt` — set once, because after the first
    # inheritance `queuedAt` is no longer this row's render time.
    retired_at = entry.get("queuedAt")
    survivor_at = newest.get("queuedAt")
    if isinstance(retired_at, str) and isinstance(survivor_at, str):
        if retired_at < survivor_at:
            newest.setdefault("renderedAt", survivor_at)
            newest["queuedAt"] = retired_at
        newest["obligationSince"] = newest["queuedAt"]
    return entry


def retire_superseded(entries, newest):
    """Retire this run's older OUTSTANDING renders in favour of `newest`.

    S475 — THE QUEUE COLLAPSES TO ONE ACTIONABLE ITEM PER RUN. Sixteen rows that
    all mean "this run's report is waiting" read, to the person who has to act,
    as sixteen things that went wrong. They are one thing, and it is the newest
    render: reports 26 and 27 of the 2026-12-27 capstone were MATERIALLY
    IDENTICAL apart from their back-link.

    THE OBLIGATION IS MOVED, NOT DROPPED. The survivor inherits the oldest
    retired row's `queuedAt`, so `overdue_rows` still measures how long THIS
    RUN'S REPORT has been owed and still names a fixed moment. Without that,
    collapsing every cadence would reset the age every cadence and the alarm
    would be unreachable for ever — which is exactly the hole `enqueue` already
    refuses to open when it re-offers a failed row.
    """
    retired = []
    for entry in entries:
        if entry is newest or entry.get("status") not in OUTSTANDING:
            continue
        if not same_report(entry, newest):
            continue
        retired.append(retire_in_favour_of(entry, newest))
    return retired


def superseded_note(entry):
    """Why a retired row is not the caller's to act on, or None."""
    if entry.get("status") != SUPERSEDED:
        return None
    return (f"{entry.get('id')} was superseded: {entry.get('supersededReason') or 'retired'}"
            + (f" (by {entry['supersededBy']}, which is this run's one actionable report)"
               if entry.get("supersededBy") else "")
            + ". A superseded render is not an outstanding obligation; publish the newest "
              "render instead, or list the queue with `lcars-ech publish-queue`.")


def superseding_render(entries, entry):
    """The NEWER render of the same report that actually carries it, or None.

    FIX ROUND 1, D1 — `supersede` MEANS "A NEWER RENDER CARRIES THIS REPORT".
    Round 1 took the word on trust: `record_superseded` raised only for an
    unknown id, a foreign scope and an already-published row, with no
    `supersededBy` requirement and no newer-render check of any kind. Measured:
    one run, a survivor three hours overdue, and
    `supersede <id> "nothing to publish, it looked the same to me"` took the
    count to 0, the due-flag to empty and the alarm to silence — a one-command
    mute on the alarm three sessions were spent building, with a free-text
    reason. And the asymmetry ran the wrong way: `fail` refuses to touch a
    retired row (the SAFE direction, closed) while `supersede` could drop any
    obligation at all (the dangerous one, wide open).

    A row with nothing newer behind it is NOT superseded. It is undelivered.
    """
    newer = [other for other in entries
             if other is not entry and same_report(other, entry)
             and other.get("status") != SUPERSEDED
             and isinstance(other.get("queuedAt"), str)
             and isinstance(entry.get("queuedAt"), str)
             and (other["queuedAt"], str(other.get("id"))) >
                 (entry["queuedAt"], str(entry.get("id")))]
    if not newer:
        return None
    return max(newer, key=lambda other: (other["queuedAt"], str(other.get("id"))))


def record_superseded(root, ident, reason):
    """Retire one row by hand. Truthful, and it STOPS ALARMING — unlike `fail`.

    It stops alarming ONLY because something newer is still alarming in its
    place, and this is where that is proved rather than asserted.
    """
    reason = str(reason).strip() or SUPERSEDED_BY_NEWER
    with queue_lock(root):
        entries = queue_entries(root)
        entry = next((e for e in entries if e.get("id") == ident), None)
        if entry is None:
            raise ValueError(f"no queued standup {ident!r}; list with "
                             "`lcars-ech publish-queue`")
        foreign = foreign_row(root, entry)
        if foreign:
            raise ValueError(foreign)
        if entry.get("status") == PUBLISHED:
            raise ValueError(f"{ident} is already published at {entry.get('url')}; "
                             "refusing to supersede a published standup")
        newest = superseding_render(entries, entry)
        if newest is None:
            raise ValueError(
                f"{ident} has NOTHING NEWER behind it: no later render of the same "
                f"report (scope={entry.get('scope')!r} destination="
                f"{entry.get('destination')!r} mission={entry.get('mission')!r}) is on "
                f"this queue, so it is not superseded — it is UNDELIVERED, queued "
                f"{entry.get('queuedAt')}, and the captain is still owed it. "
                f"`supersede` retires a render a NEWER one replaced; it is not a way to "
                f"close an obligation nobody met. Render a newer report (`lcars standup "
                f"--run`, which supersedes this row itself), publish this one and "
                f"`publish-queue record {ident} <url>`, or say what went wrong with "
                f"`publish-queue fail {ident} \"<reason>\"` — which keeps it outstanding, "
                f"on purpose.")
        retire_in_favour_of(entry, newest, reason)
        write_object(root / QUEUE, {"entries": entries})
        return entry


def collapsible(entries, scope):
    """[(survivor, [rows it supersedes])] for every report with more than one render.

    The SELECTION only — `collapse_queue` is what writes. Read by the listing so
    it can say, without mutating anything, how many rows one command would
    retire; a listing that quietly rewrote the queue it was asked to print would
    be the worst kind of helpful.
    """
    groups = []
    for entry in entries:
        if entry.get("status") not in OUTSTANDING:
            continue
        if scope is not None and entry.get("scope") not in (scope, UNSCOPED):
            continue
        if not isinstance(entry.get("queuedAt"), str):
            # An age that cannot be told is OVERDUE, never fine (`overdue_rows`),
            # and it cannot be ordered either — so it is never retired by a bulk
            # verb on the strength of a guess.
            continue
        for rows in groups:
            if same_report(rows[0], entry):
                rows.append(entry)
                break
        else:
            groups.append([entry])
    collapses = []
    for rows in groups:
        if len(rows) < 2:
            continue
        rows.sort(key=lambda row: (row["queuedAt"], str(row.get("id"))))
        collapses.append((rows[-1], rows[:-1]))
    return collapses


def collapse_queue(root):
    """Retire every older render in favour of its newest, in ONE command.

    FIX ROUND 1, D9 AND D11 — THE MANDATE WAS "MAKE DRAINING TRIVIAL", AND ON HIS
    REAL QUEUE IT WAS NOT. Round 1 retired older renders only at ENQUEUE, so the
    21-row backlog this session was filed on listed all 21 rows unchanged, and
    clearing it took 20 hand-typed `supersede <id> "<reason>"` invocations with
    each id copied out of the listing. Retirement is a property of the queue, not
    of the moment a row is added, so it is available as a verb over the rows that
    are already there — and it goes through the one retirement writer, so a
    backlog collapsed by hand keeps the obligation's age exactly as one collapsed
    at enqueue does.
    """
    with queue_lock(root):
        entries = queue_entries(root)
        try:
            scope = run_scope(root)
        except (OSError, ValueError, KeyError, TypeError):
            scope = None
        retired = []
        for survivor, older in collapsible(entries, scope):
            for entry in older:
                retired.append(retire_in_favour_of(entry, survivor))
        if retired:
            write_object(root / QUEUE, {"entries": entries})
        return retired, [entry for entry in entries
                         if entry.get("status") in OUTSTANDING]


def record_failed(root, ident, reason):
    """The relay tried and could not. Still outstanding, now with its reason.

    A relay that can only say "published" has no way to report a publisher that
    refused, so the only honest options left to it were to lie or to say nothing
    — and saying nothing is what F14 measured. A failed row keeps its place in
    the queue, keeps its age, and keeps alarming.
    """
    reason = str(reason).strip() or "no reason recorded"
    with queue_lock(root):
        entries = queue_entries(root)
        entry = next((e for e in entries if e.get("id") == ident), None)
        if entry is None:
            raise ValueError(f"no queued standup {ident!r}; list with "
                             "`lcars-ech publish-queue`")
        foreign = foreign_row(root, entry)
        if foreign:
            raise ValueError(foreign)
        if entry.get("status") == PUBLISHED:
            raise ValueError(f"{ident} is already published at {entry.get('url')}; "
                             "refusing to mark a published standup failed")
        retired = superseded_note(entry)
        if retired:
            # S475: `fail` is a PENDING row with an error on it, so failing a
            # retired render would resurrect it as an obligation nobody can
            # ever discharge — 16 rows alarming for ever, which is the exact
            # shape this session exists to end.
            raise ValueError(retired)
        attempts = entry.get("attempts")
        entry.update(status=FAILED, failedAt=stamp(), lastError=reason,
                     attempts=(attempts + 1 if type(attempts) is int else 1))
        write_object(root / QUEUE, {"entries": entries})
        return entry


def record_published(root, ident, url):
    """Mark one entry published at url. Returns False when it already was (no-op)."""
    parsed = urlsplit(url)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise ValueError(f"not an http(s) URL: {url!r}")
    with queue_lock(root):
        entries = queue_entries(root)
        entry = next((e for e in entries if e.get("id") == ident), None)
        if entry is None:
            raise ValueError(f"no queued standup {ident!r}; list with `lcars-ech publish-queue`")
        if entry.get("status") == PUBLISHED:
            if entry.get("url") == url:
                return entry, False
            raise ValueError(f"{ident} is already published at {entry.get('url')}; "
                             "refusing to record a second publish of the same standup")
        # A SUPERSEDED ROW IS STILL RECORDABLE, DELIBERATELY. A relay can be
        # mid-publish when the clock enqueues a newer render; refusing its
        # receipt would strand a real artifact it had already created, and the
        # NEXT row would then be published as a SECOND artifact for one run —
        # S458 (4) inverted by its own cure. Recording it writes the ledger, so
        # the newer row is told to UPDATE THAT ONE IN PLACE.
        # S458 (4): ONE ARTIFACT PER RUN, UPDATED IN PLACE. The relay is told
        # which one to update by the queue listing; this is the half that makes
        # that an obligation rather than a hint. A run whose report moved to a
        # new URL every cadence is a run the captain cannot keep open in a tab,
        # and it is indistinguishable, from his side, from no report at all.
        foreign = foreign_row(root, entry)
        if foreign:
            raise ValueError(foreign)
        target = entry.get("destination") or "artifact"
        scope = entry.get("scope")
        try:
            recorded = run_destination(root, scope, target)
        except (OSError, ValueError, KeyError, TypeError) as fault:
            # DELIBERATELY STILL A REFUSAL, but a named and actionable one
            # instead of a traceback. Recording a URL while unable to check
            # which report this run already owns is exactly the hole A-1
            # names; so the obligation stays owed, the file to repair is
            # named, and so is the way to say "I could not" without going
            # quiet (`fail` writes no ledger and always works).
            raise ValueError(
                f"cannot tell which report this run already owns: {root / LEDGER} cannot "
                f"be read ({fault}). Repair or remove it and record again — or record a "
                f"failure now, `lcars-ech publish-queue fail {ident} \"ledger unreadable\"`, "
                f"so this row stays visible instead of going quiet.") from fault
        owner = url_owner(root, url, scope)
        if owner:
            raise ValueError(
                f"{url} is already this repository's {owner[1]} report for {owner[0]}; "
                f"one report belongs to ONE run. Publish a new {target} report for this "
                f"run and record that — do not hand the captain another run's page.")
        if recorded and recorded["url"] != url:
            raise ValueError(
                f"this run already reports to {recorded['url']}; one run publishes ONE "
                f"{target} report, updated in place. Update THAT one with your own tool "
                f"and record its own URL — do not create a second one. (If it was "
                f"deleted, clear {scope!r} from {root / LEDGER} first.)")
        entry.update(status=PUBLISHED, url=url, publishedAt=stamp())
        write_object(root / QUEUE, {"entries": entries})
        if scope:
            # Record it where `publish()` and the queue listing both already
            # look, so the NEXT cadence tells the relay to update this one
            # instead of starting another. `id` is the only handle a relay
            # publish ever returns, which is its URL.
            ledger = root / LEDGER
            destinations = read_object(ledger)
            saved = destinations.setdefault(scope, {})
            if isinstance(saved, dict):
                previous = saved.get(target) if isinstance(saved.get(target), dict) else {}
                saved[target] = {**previous, "id": previous.get("id") or url,
                                 "url": url, "snapshot": ident, "via": "queue"}
                write_object(ledger, destinations)
        directory = Path(entry["standup"]).parent
        if directory.is_dir():
            write_object(directory / "publish.json",
                         {"destination": entry.get("destination", "artifact"),
                          "status": "published", "url": url, "queued": ident,
                          "scope": entry.get("scope")})
        return entry, True


def queue_main(root, args):
    args = list(args)
    # R4: the REGISTRAR passes the cadence in, because the one parser for a
    # cadence string lives in `standup-clock.py` and a second one here would be
    # this session's own sin, twice. `ech.sh:cmd_publish_queue` supplies it.
    cadence_seconds = None
    if "--cadence-seconds" in args:
        index = args.index("--cadence-seconds")
        if index + 1 >= len(args):
            raise ValueError("--cadence-seconds needs a number of seconds")
        value = args[index + 1]
        del args[index:index + 2]
        if args[:1] != ["attend"]:
            raise ValueError("--cadence-seconds belongs to `publish-queue attend`, which "
                             "is where a lease is taken")
        try:
            cadence_seconds = int(float(value))
        except ValueError as fault:
            raise ValueError(f"--cadence-seconds {value!r} is not a number of seconds "
                             f"({fault})") from fault
        if cadence_seconds <= 0:
            raise ValueError(f"--cadence-seconds {value!r} must be positive")
    verb = args[0] if args else "list"
    if verb == "list" and len(args) <= 1:
        pending = waiting(root)
        try:
            everything = queue_entries(root)
        except QueueUnreadable:
            everything = pending
        print(f"standup publish queue: {len(pending)} waiting")
        # FIX ROUND 1, B-1: THE REMEDY THE ALARM NAMES MUST NOT DIE WITH THE
        # LEDGER. `run_report` reads standups/destinations.json, so a corrupt
        # ledger used to take down the whole listing — the one command the
        # overdue alarm tells the relay to run. The rows are what a relay needs;
        # the run's recorded destination is context beside them, never instead.
        try:
            print(f"  {run_report(root)}")
        except (OSError, ValueError, KeyError, TypeError) as fault:
            print(f"  standup report: WARNING this run's recorded destination cannot be "
                  f"read — {fault}; repair {root / LEDGER}. The rows below are unaffected.")
        for line in attending_lines(root):
            print(f"  {line}")
        scopes = sorted({str(entry.get("scope", "unrecorded")) for entry in pending})
        for scope in scopes:
            grouped = [entry for entry in pending
                       if str(entry.get("scope", "unrecorded")) == scope]
            print(f"  scope={scope} ({len(grouped)} waiting)")
            for entry in grouped:
                print(f"    {entry.get('id')}\t{entry.get('standup')}\t"
                      f"mission={entry.get('mission')}\tscope={entry.get('scope')}\t"
                      f"queued={entry.get('queuedAt')}\tstatus={entry.get('status')}"
                      + (f"\tattempts={entry['attempts']}\tlastError={entry.get('lastError')}"
                         if entry.get("status") == FAILED else ""))
            # S475 (2): ONE ACTIONABLE ITEM, and the rest accounted for rather
            # than vanished. Sixteen rows that all mean "the report is waiting"
            # read as sixteen faults; silence about them would be the other
            # failure, an obligation disappearing with nobody deciding to drop
            # it. Deliberately NOT prefixed `  scope=` — that exact prefix is
            # this listing's per-run HEADING, parsed by
            # tests/lib/standup-run-lifecycle.test.py:461 to decide which run
            # the rows beneath belong to.
            retired = [e for e in everything
                       if e.get("status") == SUPERSEDED
                       and str(e.get("scope", "unrecorded")) == scope]
            if retired:
                # The ids are deliberately NOT listed. Each row records which
                # render retired it (a chain, which is what happened), and
                # printing fifteen of those is fifteen more things to read in a
                # listing whose whole job is to leave ONE. The row that is owed
                # is above; this line is the accounting for the rest.
                print(f"    superseded: {len(retired)} older render"
                      f"{'s' if len(retired) != 1 else ''} of this run, retired by a "
                      f"newer render of the same report — not failures, nothing to "
                      f"publish (full history in {root / QUEUE})")
        if pending:
            # S458 (4): the relay is TOLD which artifact to update. Guessing is
            # how one run ends up with a different report URL every cadence.
            for scope in scopes:
                for target in sorted({str(entry.get("destination") or "artifact")
                                      for entry in pending
                                      if str(entry.get("scope", "unrecorded")) == scope}):
                    try:
                        recorded = run_destination(root, scope, target)
                    except (OSError, ValueError, KeyError, TypeError) as fault:
                        print(f"  report for {scope} ({target}): WARNING cannot be read "
                              f"— {fault}; repair {root / LEDGER} before recording, or "
                              f"record a failure so the row does not go quiet")
                        continue
                    # NOT PREFIXED `  scope=`: that exact prefix is this
                    # listing's per-run HEADING, which readers (including
                    # tests/lib/standup-run-lifecycle.test.py:461) parse to
                    # decide which run the rows beneath belong to. A second
                    # line opening the same way silently re-opened the heading.
                    print(f"  report for {scope} ({target}): "
                          + (f"UPDATE IN PLACE {recorded['url']} (this run's one report)"
                             if recorded else
                             "no report published for this run yet — create ONE, then "
                             "update that same one every cadence"))
            print("  publish each file with your own artifact tool, then record it: "
                  "`lcars-ech publish-queue record <id> <url>`")
            print("  if your publisher refused, say so instead of going quiet: "
                  "`lcars-ech publish-queue fail <id> \"<reason>\"` "
                  "(the row stays outstanding and keeps alarming)")
            # FIX ROUND 1, D8 AND D11: the footer advertised ONLY `fail`, so a
            # drainer working from this listing reached for the verb that
            # produced sixteen alarming rows. And retirement ran only at
            # enqueue, so an EXISTING backlog — including the 21-row one this
            # session was filed on — listed every row unchanged until each was
            # retired by hand, twenty invocations with the ids copied out of
            # this very listing.
            try:
                # THE SAME SCOPE `collapse` ITSELF USES, or the listing would
                # advertise rows the verb will not touch.
                groups = collapsible(queue_entries(root), run_scope(root))
            except (QueueUnreadable, OSError, ValueError, KeyError, TypeError):
                groups = []
            older = sum(len(rows) for _, rows in groups)
            if older:
                print(f"  {older} of these are OLDER RENDERS of a report a newer row "
                      f"already carries. Retire them all in one command — "
                      f"`lcars-ech publish-queue collapse` — which leaves "
                      f"{len(groups)} actionable row{'s' if len(groups) != 1 else ''} "
                      f"still carrying the obligation's original age. Do NOT `fail` "
                      f"them: a failed row stays outstanding and keeps alarming, which "
                      f"is how sixteen identical renders became sixteen alarms.")
            print("  a render a NEWER one has replaced is retired, not failed: "
                  "`lcars-ech publish-queue supersede <id> \"<reason>\"` "
                  "(refused unless a newer render of the same report is really here — "
                  "nothing newer behind it means it is undelivered, not superseded)")
    elif verb == "count" and len(args) == 1:
        if (root / QUEUE).exists():
            print(len(waiting(root)))
    elif verb == "attend" and len(args) in (2, 3):
        try:
            scope = run_scope(root)
        except (OSError, ValueError, KeyError, TypeError) as fault:
            raise ValueError(f"cannot tell which run would be drained: {fault}") from fault
        if not scope:
            raise ValueError("no current run recorded in autopilot.json; a drainer "
                             "registers for ONE run, exactly as a queued row belongs "
                             "to one run")
        record = register_drainer(root, scope, args[1],
                                  args[2] if len(args) == 3 else None,
                                  cadence_seconds)
        print(f"publish queue drainer registered for {scope}: {record['who']} "
              f"(every cadence: `lcars-ech publish-queue`, publish the one waiting "
              f"render with your own artifact tool, then `publish-queue record <id> "
              f"<url>`). THE LEASE EXPIRES AT {record['expiresAt']}"
              + (f" (it runs {spell_seconds(record['leaseSeconds'])}"
                 + (f", twice this run's {spell_seconds(record['cadenceSeconds'])} "
                    f"cadence — a lease shorter than the cadence reads a diligent "
                    f"drainer as stale"
                    if record.get("cadenceSeconds")
                    and record["leaseSeconds"] == 2 * record["cadenceSeconds"]
                    else f"; this run's cadence is "
                         f"{spell_seconds(record['cadenceSeconds'])}"
                    if record.get("cadenceSeconds") else "") + ")"
                 if record.get("leaseSeconds") else "")
              + (f" and pid {record['pid']} is probed on every read"
                 if "pid" in record else "")
              + f": re-assert it with the same `publish-queue attend "
                f"\"{record['who']}\"` each cadence, or the destination falls back to "
                f"file — a promise nobody checks must never be able to turn off a "
                f"delivery path that works. Standing down on purpose: "
                f"`publish-queue leave`.")
        # FIX ROUND 3, F2 — THE ONE PARTY THAT CAN CLOSE THE NO-PID WINDOW IS
        # THE ONLY ONE NOT TOLD. `NO PID NAMED, so nothing can probe whether it
        # is still alive` appeared in the LISTING and nowhere else, which is
        # enough for the captain and useless to the registrar: the orchestrator
        # registering is the one party that can close that window, with one
        # extra argument, and registration is the exact moment it opens. A
        # pid-less registration is still accepted — this is a line, not a rule.
        if "pid" not in record:
            print(f"  NO PID NAMED, so nothing can probe whether it is still alive and "
                  f"only the lease expiry at {record['expiresAt']} can catch this "
                  f"registration dying: re-run `publish-queue attend "
                  f"\"{record['who']}\" <pid>` with the pid of the process that will "
                  f"publish to close that window.")
        # R2: THE ACTOR WHO CAN LIFT THE DOWNGRADE IS TOLD THE MOMENT IT CAN.
        # A cadence that happened before this registration rewrote
        # `report.destination` to file for good; registering afterwards changed
        # nothing and no surface said how to get the asked-for destination back,
        # which is the night-watch shape — he asks for an artifact report, one
        # unattended cadence happens first, and he quietly never gets it.
        standing = standing_downgrade(read_object(root / "autopilot.json"))
        if standing:
            print(f"  ⚠ THIS RUN IS STILL REPORTING TO "
                  f"{standing.get('effective')}: a cadence before this registration "
                  f"recorded a downgrade from {standing['requested']}, and registering "
                  f"does not lift it by itself. {restore_cure(standing['requested'])}")
    elif verb == "leave" and len(args) == 1:
        existing, stale = drainer_status(root, None)
        (root / DRAINER).unlink(missing_ok=True)
        if not existing:
            print("no publish queue drainer was registered")
        else:
            # D4/D7: the verb that MAKES the destination undeliverable records
            # the downgrade it just caused, right here, instead of leaving
            # `report.destination: artifact` standing with nothing behind it.
            noted, target, required, blocked = None, None, False, None
            try:
                report = read_object(root / "autopilot.json").get("report", {})
                target = report.get("destination") if isinstance(report, dict) else None
                required = bool(report.get("required")) if isinstance(report, dict) else False
                if target:
                    try:
                        scope = run_scope(root)
                    except (OSError, ValueError, KeyError, TypeError):
                        scope = None
                    blocked = undeliverable(root, scope, target)
                    if blocked:
                        noted = record_downgrade(root, target, blocked)
            except (OSError, ValueError) as fault:
                print(f"  WARNING the run record could not be updated — {fault}; "
                      f"repair {root / 'autopilot.json'}")
            # FIX ROUND 2, R6 — THE RIGHT BEHAVIOUR, SAID WRONGLY.
            # This printed "an artifact standup now DOWNGRADES to file instead of
            # queueing" unconditionally — including on a `required: true` run,
            # where the behaviour is the opposite and correct: a contract is not
            # downgraded and not substituted, so the destination STAYS and the
            # obligation goes unmet until a drainer registers again. The one
            # thing this verb must not do is describe a downgrade that did not
            # happen, on the surface built to stop exactly that.
            consequence = ("); nothing about this run's report destination changes"
                           if not blocked else
                           f"); this run's report contract is REQUIRED, so {target} is "
                           f"NOT downgraded and NOT substituted: the destination stays "
                           f"{target} and the obligation is now UNMET until a drainer "
                           f"registers again" if required else
                           f"); an artifact standup now DOWNGRADES to file instead of "
                           f"queueing")
            print(f"publish queue drainer cleared ({existing['who']}"
                  + (f", whose registration was already stale: {stale}" if stale else "")
                  + consequence)
            if noted:
                print(f"  report.destination is now file, recorded at report.downgrade "
                      f"in {root / 'autopilot.json'} (requested {noted['requested']}). "
                      f"{restore_cure(noted['requested'])}")
    elif verb == "collapse" and len(args) == 1:
        retired, left = collapse_queue(root)
        if not retired:
            # FIX ROUND 2, R7 — THE ALL-CLEAR OVER-CLAIMED.
            # "each the newest render of its own report" was false for two kinds
            # of row this verb correctly leaves alone for OTHER reasons: a row
            # belonging to another run (collapse never crosses scopes) and a row
            # whose `queuedAt` cannot be read (nothing can tell which render is
            # newer, so nothing is retired on a guess). Both are right to be
            # left; the sentence describing them was not. The behaviour is
            # unchanged — only the account of it.
            try:
                scope = run_scope(root)
            except (OSError, ValueError, KeyError, TypeError):
                scope = None
            mine, foreign, unorderable = [], [], []
            for entry in left:
                if scope is not None and entry.get("scope") not in (scope, UNSCOPED):
                    foreign.append(entry)
                elif not isinstance(entry.get("queuedAt"), str):
                    unorderable.append(entry)
                else:
                    mine.append(entry)
            accounts = []
            if mine:
                accounts.append(f"{len(mine)} the newest render of its own report")
            if foreign:
                accounts.append(f"{len(foreign)} belonging to another run, which "
                                f"`collapse` never crosses — a render is retired only "
                                f"in favour of a newer one of the SAME run, so one of "
                                f"these may well not be the newest of its report")
            if unorderable:
                accounts.append(f"{len(unorderable)} whose queuedAt cannot be read, so "
                                f"nothing can tell which render is newer or how old the "
                                f"obligation is — never retired on a guess, and OVERDUE "
                                f"rather than fine")
            print(f"nothing to collapse: {len(left)} outstanding row"
                  f"{'s' if len(left) != 1 else ''}"
                  + (" — " + "; ".join(accounts) if accounts else "")
                  + f". Publish them, or say why with `publish-queue fail <id> "
                    f"\"<reason>\"`.")
        else:
            print(f"collapsed {len(retired)} older render"
                  f"{'s' if len(retired) != 1 else ''} into the newest of each report; "
                  f"{len(left)} actionable row{'s' if len(left) != 1 else ''} left, "
                  f"each carrying the age of the obligation it inherited — the oldest "
                  f"is still owed since "
                  f"{min((e.get('queuedAt') or '?') for e in left) if left else 'n/a'}. "
                  f"A collapsed render is not a failure and nothing was dropped.")
    elif verb == "supersede" and len(args) == 3:
        entry = record_superseded(root, args[1], args[2])
        print(f"standup {entry['id']} superseded by {entry['supersededBy']}, the newer "
              f"render that now carries this report and inherits its age: "
              f"{entry['supersededReason']}; it is not a failure and it no longer alarms "
              f"({len(waiting(root))} waiting)")
    elif verb == "fail" and len(args) == 3:
        entry = record_failed(root, args[1], args[2])
        print(f"standup {entry['id']} recorded FAILED after {entry['attempts']} "
              f"attempt{'s' if entry['attempts'] != 1 else ''}: {entry['lastError']}; "
              f"it is still outstanding ({len(waiting(root))} waiting)")
    elif verb == "record" and len(args) == 3:
        entry, changed = record_published(root, args[1], args[2])
        if changed:
            print(f"standup {entry['id']} published at {entry['url']}; "
                  f"{len(waiting(root))} still waiting")
        else:
            print(f"standup {entry['id']} already published at {entry['url']}; "
                  "nothing recorded")
    else:
        raise ValueError("usage: publish-queue [list] | publish-queue count | "
                         "publish-queue record <id> <url> | publish-queue fail <id> <reason> "
                         "| publish-queue supersede <id> <reason> | publish-queue collapse "
                         "| publish-queue attend <who> [<pid>] [--cadence-seconds <n>] "
                         "| publish-queue leave")


def command(binary, *args):
    result = subprocess.run([binary, *map(str, args)], text=True, capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=60)
    if result.returncode:
        raise ValueError(f"{Path(binary).name}: {result.stderr.strip() or 'publisher failed'}")
    return result.stdout.strip()


def gist_files(directory):
    """Gists accept text only; package pictures only in the upload, never the render."""
    files = {}
    standups = directory.parent.resolve()
    snapshots = [directory.resolve()]
    for snapshot in snapshots:
        for page in snapshot.glob("*.html"):
            def link(match):
                attribute, original = match.groups()
                reference = unescape(original)
                if urlsplit(reference).scheme or reference.startswith(("/", "#")):
                    return match.group()
                path = (snapshot / reference).resolve()
                path.relative_to(standups)
                if path.suffix == ".html":
                    reference = path.parent.name + "-" + path.name
                elif path.parent == (snapshot / "img").resolve():
                    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                    reference = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
                return f'{attribute}="{escape(reference, quote=True)}"'
            content = re.sub(r'(href|src)="([^"]+)"', link, page.read_text())
            files[snapshot.name + "-" + page.name] = {"content": content}
            if snapshot == directory.resolve() and page.name == "index.html":
                files["index.html"] = {"content": content}
        previous = read_object(snapshot / "standup.json").get("previousStandup", {}).get("value")
        if previous:
            older = (snapshot / previous).resolve().parent
            older.relative_to(standups)
            if older not in snapshots:
                snapshots.append(older)
    return files


def gist(directory, previous):
    binary = os.environ.get("LCARS_GH_BIN", "gh")
    files = gist_files(directory)
    if previous:
        identity = previous["id"]
        privacy = json.loads(command(binary, "api", f"gists/{identity}"))
        if not isinstance(privacy, dict) or privacy.get("public") is not False:
            raise ValueError("recorded gist is not private; refusing to upload")
        payload = directory / "gist-update.json"
        payload.write_text(json.dumps({"files": files}))
        command(binary, "api", f"gists/{identity}", "--method", "PATCH", "--input", payload)
        return previous
    upload = directory / ".gist"
    upload.mkdir()
    paths = []
    for name, entry in files.items():
        path = upload / name
        path.write_text(entry["content"])
        paths.append(path)
    try:
        url = command(binary, "gist", "create", "--private", *paths)
    except ValueError as error:
        if "unknown flag: --private" not in str(error):
            raise
        print("lcars standup: gh lacks --private; using its secret-by-default create "
              "and verifying privacy", file=sys.stderr)
        url = command(binary, "gist", "create", *paths)
    parsed = urlsplit(url)
    identity = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    if parsed.scheme != "https" or parsed.hostname != "gist.github.com" \
            or not re.fullmatch(r"[a-fA-F0-9]+", identity):
        raise ValueError("gist create returned no valid gist URL")
    result = {"id": identity, "url": url}
    return result


def artifact_binary(root, run):
    binary = os.environ.get("LCARS_ARTIFACT_BIN")
    if not binary:
        raise Unavailable("Claude artifact publisher is unavailable (LCARS_ARTIFACT_BIN is unset)")
    return binary


def require_publisher(root, run, target):
    """Check only publishers the unattended process can invoke, never model tools."""
    if target == "file":
        return
    if target in ("artifact", "gist"):
        binary = artifact_binary(root, run) if target == "artifact" \
            else os.environ.get("LCARS_GH_BIN", "gh")
        if shutil.which(binary) is None:
            raise ValueError(f"{target} publisher {binary!r} is not executable or not on PATH")
        if target == "gist":
            command(binary, "auth", "status")
        return
    if target == "viewscreen":
        base = viewscreen_base(root)
        with urlopen(base, timeout=5) as response:
            response.read(1)
        return
    raise ValueError(f"{target} has no unattended publisher")


def artifact(root, run, directory, previous):
    binary = artifact_binary(root, run)
    args = ["update", previous["id"]] if previous else ["create"]
    output = command(binary, *args, directory / "index.html")
    invalid = "artifact publisher must return an http(s) URL or JSON with id and http(s) url"
    try:
        result = json.loads(output) if output.startswith("{") else {
            "id": previous["id"] if previous else output, "url": output}
    except json.JSONDecodeError as error:
        raise ValueError(invalid) from error
    if not isinstance(result, dict) or not isinstance(result.get("id"), str) \
            or not result["id"].strip() or not isinstance(result.get("url"), str) \
            or not result["url"] or any(c.isspace() for c in result["url"]):
        raise ValueError(invalid)
    try:
        parsed = urlsplit(result["url"])
        if parsed.scheme not in ("https", "http") or not parsed.hostname:
            raise ValueError(invalid)
        parsed.port
    except ValueError as error:
        raise ValueError(invalid) from error
    result = {"id": result["id"], "url": result["url"]}
    if previous and result != previous:
        raise ValueError("artifact publisher changed the recorded destination")
    return result


def file_pointer(root, run, directory):
    pointer = root.resolve() / "standups/latest"
    if "startedAt" in run:
        pointer = root.resolve() / "standups" / ("run-" + quote(str(run["startedAt"]), safe=""))
        temporary = pointer.with_name("." + uuid.uuid4().hex + ".tmp")
        temporary.symlink_to(directory.name)
        os.replace(temporary, pointer)
    return pointer


def viewscreen_base(root):
    record = read_object(root / "viewscreen.json")
    base = record.get("url", "")
    if not isinstance(base, str):
        raise ValueError("existing viewscreen URL must be text")
    parsed = urlsplit(base)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("no existing viewscreen daemon recorded; start lcars viewscreen in a terminal")
    return base


def viewscreen(root, directory):
    base = viewscreen_base(root)
    pointer = file_pointer(root, read_object(root / "autopilot.json"), directory)
    route = pointer.relative_to(root.resolve() / "standups").as_posix()
    url = base.rstrip("/") + "/standup/" + quote(route, safe="/") + "/index.html"
    with urlopen(url, timeout=5) as response:
        if response.read() != (directory / "index.html").read_bytes():
            raise ValueError("existing viewscreen is not serving this standup")
    return {"id": route, "url": url}


def publish(root, mission, directory, target, downgrade=None):
    """Publish one rendered standup to `target`.

    `downgrade` is `effective_destination`'s second value: the destination the
    captain ASKED for and the named reason this run cannot deliver it. It is
    carried into the receipt and said on stderr, because a destination that
    silently became something else is the complaint this session was filed on.
    """
    # A corrupt queue is a side-file fault: reported beside the outcome, never instead
    # of it. The publish proceeds (or fails for its own reason) as if no queue existed.
    warning = None
    scope = None
    try:
        try:
            entry = queued_entry(root, directory) if target == "artifact" else None
        except ValueError as fault:
            entry, warning = None, str(fault)
        if entry and entry.get("status") == "published":
            # The orchestrator already published this snapshot; never a second time.
            write_object(directory / "publish.json",
                         {"destination": target, "status": "published",
                          "url": entry["url"], "queued": entry["id"],
                          "scope": entry.get("scope")})
            print(entry["url"])
            return
        run = read_object(root / "autopilot.json")
        scope = "run:" + str(run["startedAt"]) if "startedAt" in run else "mission:" + mission
        if run.get("engines") or (root / "engine-spawns.jsonl").is_file():
            resolver = Path(__file__).parent / "../lcars-run/engine-resolver.py"
            engines = command(sys.executable, "-B", resolver, "report", root)
            (directory / "engine-report.txt").write_text(engines + "\n")
            page = directory / "index.html"
            panel = ('<section data-engine-report><h2><span class="k">Engine split</span>'
                     '<span class="b"></span><span class="n"></span></h2><pre>'
                     + escape(engines)
                     + '</pre><a href="engine-report.txt">Engine provenance</a></section>')
            page.write_text(page.read_text().replace("</main>", panel + "</main>", 1))
        ledger = root / "standups/destinations.json"
        destinations = read_object(ledger)
        saved = destinations.setdefault(scope, {})
        if not isinstance(saved, dict):
            raise ValueError("recorded standup destinations must contain an object")
        previous = saved.get(target)
        if previous is not None and (not isinstance(previous, dict)
                                     or not isinstance(previous.get("id"), str)
                                     or not isinstance(previous.get("url"), str)):
            raise ValueError("recorded standup destination must contain id and url")
        if previous is not None:
            previous = {key: previous[key] for key in ("id", "url")}
        if target == "file":
            pointer = file_pointer(root, run, directory)
            result = {"id": scope, "url": (pointer / "index.html").as_uri()}
        elif target == "gist":
            result = gist(directory, previous)
        elif target == "artifact":
            result = artifact(root, run, directory, previous)
        elif target == "viewscreen":
            result = viewscreen(root, directory)
        else:
            raise ValueError(f"{target} publisher is unavailable")
        saved[target] = {**result, "snapshot": directory.name}
        # Save before verification so an interrupted read-back cannot cause
        # the next invocation to create a second destination.
        write_object(ledger, destinations)
        if target == "gist":
            privacy = json.loads(command(os.environ.get("LCARS_GH_BIN", "gh"),
                                         "api", f"gists/{result['id']}"))
            if not isinstance(privacy, dict) or privacy.get("public") is not False:
                raise ValueError("gist privacy could not be verified")
        report = {"destination": target, "status": "published", "url": result["url"],
                  "scope": scope}
        if downgrade:
            report["downgradedFrom"] = downgrade["requested"]
            report["downgradeReason"] = downgrade["reason"]
        if entry:
            try:
                record_published(root, entry["id"], result["url"])
                report["queued"] = entry["id"]
            except (OSError, ValueError) as fault:
                warning = str(fault)
        if warning:
            report["queueWarning"] = warning
        write_object(directory / "publish.json", report)
        print(result["url"])
        if downgrade:
            # LOUD, AND ON THE STREAM THE CLOCK RELAYS, EVERY CADENCE. This is
            # one line about the render in hand, not an alarm about a failure:
            # an unattended run speaks only through this stream, and a sentence
            # said once at 02:00 is a sentence he will never see. What is said
            # ONCE is the RECORD (`record_downgrade` self-gates on the
            # destination it already rewrote), so the ⚠ he reads on `status`
            # and `heartbeat status` does not multiply. `standup-clock.tick`
            # copies this stderr straight through, so the launchd log and
            # `lcars-ech stalled` both carry it — not a queue he has to go and
            # read, which is the whole complaint.
            # R2: and the way back, on the one stream an unattended run speaks
            # through. The downgrade was permanent and silent about its own cure.
            print(f"lcars standup: REPORT DOWNGRADED to file — "
                  f"{downgrade['requested']} is undeliverable for this run: "
                  f"{downgrade['reason']} {restore_cure(downgrade['requested'])}",
                  file=sys.stderr)
        if warning:
            print(f"lcars standup: WARNING publish queue unreadable — {warning}",
                  file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        report = {"destination": target, "status": "file", "reason": str(error), "scope": scope}
        queued, busy = None, False
        if isinstance(error, Unavailable) or target == "artifact":
            try:
                queued, count = enqueue(root, mission, scope, directory, target, str(error))
                report["queued"] = queued["id"]
            except (OSError, ValueError) as failure:
                # Not queued, but not lost: this receipt stays unpublished and un-queued,
                # so the standup clock's next tick re-publishes and re-queues it (a busy
                # lock clears itself; a corrupt queue needs repair first).
                report["queueError"] = str(failure)
                busy = isinstance(failure, QueueBusy)
        if warning and "queueError" not in report:
            report["queueWarning"] = warning
        (directory / "publish.json").write_text(json.dumps(report, indent=2) + "\n")
        print(f"lcars standup: {error}; kept file {directory / 'index.html'}", file=sys.stderr)
        if queued:
            print(f"lcars standup: queued {queued['id']} for the orchestrator to publish "
                  f"({count} waiting); {QUEUE_HINT}", file=sys.stderr)
        elif "queueError" in report:
            retry = ("NOT queued yet — the standup clock re-queues it on its next tick, "
                     "or rerun `lcars standup --run`") if busy else \
                (f"NOT queued — repair or remove {root / QUEUE}, then rerun "
                 "`lcars standup --run`")
            print(f"lcars standup: WARNING could not queue for the orchestrator: "
                  f"{report['queueError']}; {retry}", file=sys.stderr)
        elif warning:
            print(f"lcars standup: WARNING publish queue unreadable — {warning}",
                  file=sys.stderr)


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "report":
            print(run_report(Path(sys.argv[2])))
        elif len(sys.argv) == 4 and sys.argv[1] == "deliverable":
            # The door `lcars-ech record report.destination` stands in. The
            # capstone's own ledger shows this run reporting to `file` and then
            # to `artifact` mid-run, with no preflight anywhere on that path.
            root = Path(sys.argv[2])
            try:
                scope = run_scope(root)
            except (OSError, ValueError, KeyError, TypeError):
                scope = None
            reason = undeliverable(root, scope, sys.argv[3])
            if reason:
                raise ValueError(f"report.destination={sys.argv[3]} is undeliverable "
                                 f"for this run: {reason}")
        elif len(sys.argv) >= 3 and sys.argv[1] == "queue":
            queue_main(Path(sys.argv[2]), sys.argv[3:])
        else:
            raise ValueError("usage: publish.py report <lcars-dir> | "
                             "deliverable <lcars-dir> <destination> | "
                             "queue <lcars-dir> [list|count|record <id> <url>]")
    except (OSError, ValueError) as error:
        print(f"lcars publish-queue: {error}", file=sys.stderr)
        sys.exit(1)
