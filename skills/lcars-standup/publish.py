"""Optional last-hop publishers. The collector and renderer never choose an engine."""
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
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
#
# OUTSTANDING is what "unsent" means everywhere: a row the relay still owes.
# Deliberately NOT just `status == "pending"` — a failed row that stopped being
# counted is precisely how an obligation disappears without anyone deciding to
# drop it (F14: 13 standups queued over ~20 hours, not one delivered).
PENDING, PUBLISHED, FAILED = "pending", "published", "failed"
# The named marker for a row whose run could not be resolved when it was queued.
# It is NOT a run id: nothing inherits it, `archive_previous_runs` sweeps it, and
# the current run alarms on it while it exists (F6).
UNSCOPED = "unscoped"
LIFECYCLE = (PENDING, PUBLISHED, FAILED)
OUTSTANDING = (PENDING, FAILED)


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
    verb = args[0] if args else "list"
    if verb == "list" and len(args) <= 1:
        pending = waiting(root)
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
    elif verb == "count" and len(args) == 1:
        if (root / QUEUE).exists():
            print(len(waiting(root)))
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
                         "publish-queue record <id> <url> | publish-queue fail <id> <reason>")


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


def publish(root, mission, directory, target):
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
        elif len(sys.argv) >= 3 and sys.argv[1] == "queue":
            queue_main(Path(sys.argv[2]), sys.argv[3:])
        else:
            raise ValueError("usage: publish.py report <lcars-dir> | "
                             "queue <lcars-dir> [list|count|record <id> <url>]")
    except (OSError, ValueError) as error:
        print(f"lcars publish-queue: {error}", file=sys.stderr)
        sys.exit(1)
