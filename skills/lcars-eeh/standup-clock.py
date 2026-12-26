"""Model-free reporting clock, driven by the existing ECH heartbeat."""
from datetime import datetime, timezone
import fcntl
import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys


def read(path):
    return json.loads(path.read_text()) if path.exists() else {}


def timestamp(value):
    if isinstance(value, (int, float)):
        return float(value)
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return float(value)
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if date.tzinfo is None:
        raise ValueError("reporting timestamps must include a timezone")
    return date.timestamp()


def now():
    value = os.environ.get("LCARS_NOW")
    return timestamp(value) if value else datetime.now(timezone.utc).timestamp()


CADENCE_CEILING_SECONDS = 7 * 86400


def cadence_seconds(value):
    units = {"s": 1, "sec": 1, "second": 1, "m": 60, "min": 60, "minute": 60,
             "h": 3600, "hr": 3600, "hour": 3600, "d": 86400, "day": 86400}
    text = str(value).strip().lower()
    parts = list(re.finditer(r"(\d+(?:\.\d+)?)\s*([a-z]+)", text))
    rest = re.sub(r"\d+(?:\.\d+)?\s*[a-z]+", "", text)
    if not parts or rest.strip():
        raise ValueError(f"invalid standup cadence {value!r}; name minutes or hours")
    total = 0
    for part in parts:
        unit = part[2].removesuffix("s") if part[2] != "s" else "s"
        if unit not in units:
            raise ValueError(f"invalid standup cadence unit {part[2]!r}")
        total += float(part[1]) * units[unit]
    if total < 60 or total % 60:
        raise ValueError("standup cadence must be a positive whole number of minutes")
    # FIX ROUND 1, F2 — AN UPPER BOUND, BECAUSE A TYPO MUST NOT MEAN "NEVER DUE".
    # `0 minutes`, `30 seconds` and `-30 minutes` were all refused by name; an
    # absurd cadence was SILENT, and silence here is indistinguishable from a
    # working clock that simply has not come round yet — for the life of the run.
    # Seven days is the bound: a report the captain is told about less often than
    # weekly is not the half-hourly check-in this machinery exists to deliver.
    if total > CADENCE_CEILING_SECONDS:
        raise ValueError(f"standup cadence {value!r} is longer than "
                         f"{CADENCE_CEILING_SECONDS // 86400} days; that is a typo, not a "
                         "cadence — a report due less often than weekly would never arrive")
    return int(total)


def cadence(run):
    return run.get("cadence", run.get("workOrder", {}).get("fields", {}).get(
        "cadence", "2 hours"))


def clock(run):
    interval = math.gcd(60, cadence_seconds(cadence(run)) // 60)
    return {"intervalSeconds": interval * 60,
            "minutes": [minute for minute in range(60) if (minute - 17) % interval == 0]}


def prepare(order, config, root, engine):
    fields = order["fields"]
    value = fields.get("cadence", "2 hours")
    cadence_seconds(value)
    report = fields.get("report", {})
    if not isinstance(report, dict):
        raise ValueError("work order report must be an object")
    target = report.get("destination", config.get("standup", "file"))
    if target not in ("off", "file", "gist", "artifact", "viewscreen"):
        raise ValueError(f"invalid standup destination {target!r}")
    pictures = report.get("pictures", False)
    required = report.get("required", target != "off")
    if type(pictures) is not bool or type(required) is not bool:
        raise ValueError("report.pictures and report.required must be booleans")
    if target == "gist" and pictures:
        raise ValueError("gist accepts text only, but the work order requires pictures; "
                         "choose a picture-capable standup destination")
    # S464 — THE VIEWPORTS ARE VALIDATED WHERE `report` ALREADY IS, AND AT INIT.
    #
    # `report.pictures: true` is the captain's gold bar, and S464 makes it an
    # obligation whose discharge is a screenshot AT A DECLARED VIEWPORT with
    # ITS DIMENSIONS ASSERTED. A malformed `report.viewports` therefore has to
    # refuse HERE, at init, and not four hours later when a seat has driven the
    # product and is trying to record what it saw — which is the same
    # discipline S459 applied to an undeliverable report destination.
    #
    # It is validated by `done-line.py:viewports`, not by a second copy of the
    # rule: one reader of the key, so init and the gate can never disagree
    # about what a viewport is.
    views, source = runpy.run_path(str(Path(__file__).with_name("done-line.py")))[
        "viewports"]({"workOrder": {"fields": {"report": report}}})
    if target == "off" and required:
        raise ValueError("a required published standup contradicts destination off")
    if required:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lcars-standup"))
        from publish import require_publisher
        try:
            require_publisher(root, {"engine": engine}, target)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            cure = {
                "artifact": "choose report.destination=file, or supply an executable "
                            "LCARS_ARTIFACT_BIN to a Claude orchestrator; LCARS ships no "
                            "artifact publisher and a tool call is not a binary",
                "gist": "authenticate the configured LCARS_GH_BIN with gh auth login, "
                        "or choose report.destination=file",
                "viewscreen": "start the existing viewscreen from a normal terminal, "
                              "or choose report.destination=file",
                "file": "make the local standup directory writable",
            }[target]
            raise ValueError(f"required report destination {target!r} is not deliverable "
                             f"unattended: {error}. Cure: {cure}") from error
    return {"cadence": value,
            "report": {"destination": target, "pictures": pictures,
                       "required": required, "viewports": views,
                       "viewportsSource": source}}


# ---------------------------------------------------------------------------
# S460 — A DOWNGRADED CADENCE IS RECORDED, NOT JUST SAID.
#
# F1: the captain asked for a 30-minute standup and got hourly reports with
# nothing said, because `init` could not rewrite his crontab and the only cure
# anyone found was to edit the cadence down by hand. F55: that hand edit did
# not survive the next `--force`, and nothing warned.
#
# So when the installed clock cannot be re-armed, the cadence the run REPORTS
# ON becomes the one the clock can actually deliver, and the gap is written
# onto the run record. Two reasons it is a record and not a message: every
# later surface (`due`, `tick`, the overdue alarm, the heartbeat line) reads
# `cadence` and would otherwise call a perfectly healthy hourly run overdue
# every half hour for ever; and a fact on disk is re-stated at the next
# `init --force`, where a terminal line from last week cannot be.
# ---------------------------------------------------------------------------

def apply_downgrade(reporting, record):
    """`reporting` (from prepare) with the clock's real cadence, and the gap named."""
    effective = record["effective"]
    if cadence_seconds(effective) < int(record["clockIntervalSeconds"]):
        raise ValueError(f"downgraded cadence {effective!r} is faster than the "
                         f"{record['clockIntervalSeconds']}s clock it was derived from")
    return {**reporting, "cadence": effective,
            "cadenceDowngrade": {key: record[key] for key in
                                 ("requested", "requestedSeconds", "effective",
                                  "effectiveSeconds", "backend",
                                  "clockIntervalSeconds", "reason")
                                 if key in record}}


def unmet(root):
    beat = runpy.run_path(str(Path(__file__).with_name("progress-beat.py")))["unmet"](root)
    run = read(root / "autopilot.json")
    report = run.get("report", run.get("workOrder", {}).get("fields", {}).get("report", {}))
    if not report.get("required"):
        return beat
    target = report.get("destination", read(root / "config.json").get("standup", "file"))
    scope = "run:" + str(run["startedAt"])
    saved = read(root / "standups/destinations.json").get(scope, {}).get(target) or {}
    queue, fault = None, ""
    for path in (root / "standups").glob("*/publish.json"):
        receipt = read(path)
        if receipt.get("scope", scope) != scope:
            continue
        snapshot = read(path.with_name("standup.json"))
        # Published by this process (ledger) or by the orchestrator (queue record).
        # The queue is read only for a receipt that was handed to it; its fault is
        # named beside the answer, never instead of it.
        if receipt.get("queued") and queue is None:
            try:
                queue = {entry.get("id"): entry for entry in
                         read(root / "standups/publish-queue.json").get("entries", [])}
            except Exception as error:  # any failure to read the queue, one condition
                queue, fault = {}, f" (WARNING publish queue unreadable — {error})"
        handed = (queue or {}).get(receipt.get("queued")) or {}
        url = handed.get("url") if handed.get("status") == "published" else saved.get("url")
        if (url and receipt.get("status") == "published"
                and receipt.get("destination") == target and receipt.get("url") == url
                and timestamp(snapshot["collectedAt"]) >= timestamp(run["startedAt"])):
            return beat
    return "\n".join(filter(None, (
        beat, f"unmet reporting obligation: required published standup to {target}; "
        "run `lcars standup --run` before reporting done" + fault)))


# ---------------------------------------------------------------------------
# S458 — THE DUE-FLAG, AND THE MONITORING ON THE OUTBOX.
#
# THE CAPTAIN'S OWN DESIGN: "every 30 minutes, hey it's that time, you need to
# go take a second or two to go update the report, and if that means something
# you're watching gets temporarily paused, what is the next thing up when you
# get back to it." The report is a shift obligation that PREEMPTS, taking one
# to three minutes, not a chore that waits for an idle moment.
#
# WHY IT NEVER HAPPENED: cron renders the standup and queues it; only an agent
# can publish an artifact, because that is a tool inside a turn and not an
# executable; and NOTHING EVER TOLD THE AGENT. `build_plan` asked `unmet()` for
# the reporting obligation only once every milestone in scope was already done
# (ech.sh's `any = 0` branch) — so for the whole working life of a run, the one
# surface a seat reads for its next move never mentioned the report at all.
#
# `due()` is the flag that surface reads, and it answers ONE question: does the
# agent owe a report right now. It deliberately does NOT include the progress
# beat. `unmet()` below concatenates the two because its caller wants every
# unmet obligation at the end of a run; a due-flag that carried the liveness
# beat into a progress claim is exactly the confusion row 61's S450 was spent
# fixing (a frozen run reporting "Steady" for seventeen hours). The beat
# answers "am I alive"; this answers "am I getting anywhere, and have I said
# so". Same voice, never the same definition.
# ---------------------------------------------------------------------------

def reporting(root, run):
    """(target, required) for this run — the one place the two are resolved."""
    report = run.get("report", run.get("workOrder", {}).get("fields", {}).get("report", {}))
    if not isinstance(report, dict):
        report = {}
    target = report.get("destination", read(root / "config.json").get("standup", "file"))
    return target, bool(report.get("required"))


def last_published(root, scope):
    """When this run last got a report OUT, not when one was last rendered.

    Rendering is not delivery. The clock's own `previous` reads
    `collectedAt`, which is right for deciding when to render again; a
    due-flag that read the same thing would go quiet the moment cron rendered
    a standup nobody ever published — which is the exact 20-hour failure.
    """
    latest = timestamp(run_started(root, scope))
    for path in (root / "standups").glob("*/publish.json"):
        receipt = read(path)
        if receipt.get("scope") != scope or receipt.get("status") != "published":
            continue
        snapshot = read(path.with_name("standup.json"))
        if "collectedAt" not in snapshot:
            continue
        latest = max(latest, timestamp(snapshot["collectedAt"]))
    return latest


def run_started(root, scope):
    return scope.removeprefix("run:")


def due(root):
    """The reporting obligation ALONE, in the captain's voice. "" when nothing is due.

    FIX ROUND 1, B-1 — A REPORTING OBLIGATION MUST NEVER BE ABLE TO TAKE DOWN THE
    SURFACE A SEAT READS TO FIND ITS NEXT MOVE. `build_plan` calls this with
    `|| return $?`, so anything this function raises empties `next`, `next --all`,
    `next --chunking` AND `status` — rc=1 with no stdout at all. Round 1 guarded
    the queue read and the cadence read and left five others open:
    `destinations.json` (which the relay path THIS SESSION ADDED is what writes
    it), each published snapshot's `publish.json` and `standup.json`,
    `config.json`, and the run's own `startedAt` stamp. A corrupt ledger — a file
    this session taught the product to write — left a seat with NOTHING.

    So the guard is on the WHOLE body, not on five call sites: no read added here
    later can reopen the hole either. It degrades to the same named UNKNOWN the
    queue's own unreadable case already used, because "I cannot tell whether a
    report is owed" is a true and actionable thing to say, and an empty plan is
    not. The rest of the plan is printed by `build_plan` regardless.
    """
    try:
        return _due(root)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as fault:
        # Deliberately not a list of kinds (unparseable JSON, a directory in
        # place of a file, mode 000, a stamp that is not a timestamp...): any
        # failure to read this run's reporting records is the same named fault,
        # the discipline `publish.py:QueueUnreadable` already documents.
        return (f"REPORT DUE: this run's reporting records cannot be read ({fault}), so "
                f"whether it owes the captain a report is UNKNOWN. Repair the records "
                f"under {root / 'standups'} (destinations.json and each snapshot's "
                f"publish.json/standup.json) and {root / 'autopilot.json'}, then run "
                f"`lcars standup --run`. Everything else in this plan still stands.")


def _due(root):
    run = read(root / "autopilot.json")
    if "startedAt" not in run or run.get("workOrder", {}).get("endedAt"):
        return ""
    scope = "run:" + str(run["startedAt"])
    target, required = reporting(root, run)
    if target == "off":
        return ""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lcars-standup"))
    from publish import run_destination, outstanding_for
    current = now()
    try:
        # F6: `outstanding_for` includes an `unscoped` orphan, because no other
        # run can ever act on one and the due-flag is the binding channel. A row
        # that was only visible in a count was, in practice, silent.
        unsent = outstanding_for(root, scope)
    except Exception as fault:  # any failure to read the queue, one condition
        return (f"REPORT DUE: the publish queue cannot be read ({fault}), so whether this "
                f"run owes the captain a report is UNKNOWN; repair "
                f"{root / 'standups/publish-queue.json'}, then run `lcars standup --run`")
    if unsent:
        # THE RELAY OBLIGATION. This fires whatever `required` says, because a
        # queued row is not a preference — it is work already done and not
        # delivered, and only an agent can deliver it.
        oldest = min((e.get("queuedAt") or "") for e in unsent)
        where = run_destination(root, scope, target)
        return (f"REPORT DUE: the published standup to {target} is rendered and UNSENT — "
                f"{len(unsent)} for this run (oldest queued "
                f"{oldest or 'at an unrecorded time'}). Only you can publish it. "
                + (f"Update {where['url']} in place" if where
                   else f"Publish ONE {target} report for this run")
                + ", then `lcars-ech publish-queue record <id> <url>` — or "
                  "`lcars-ech publish-queue fail <id> \"<reason>\"` if your publisher "
                  "refused. This takes a minute; take your turn, then pick the work back up.")
    if not required:
        # Nothing is queued and no published report was contracted. A `file`
        # destination the driver itself can write is not an agent's obligation;
        # `tick()` already keeps it current without a turn.
        return ""
    try:
        # Read HERE, not above: a corrupted cadence must not be able to fail
        # `next` outright. `prepare()` validates it at init, so reaching this
        # means the record was damaged afterwards — which is itself worth
        # saying, in the one place that was going to speak anyway.
        interval = cadence_seconds(cadence(run))
    except ValueError as fault:
        return (f"REPORT DUE: this run's recorded cadence is unusable ({fault}), so when "
                f"its next report falls due cannot be told; repair `cadence` in "
                f"{root / 'autopilot.json'}, then run `lcars standup --run`")
    late = current - last_published(root, scope) - interval
    if late >= 0:
        # "required published standup to <target>" is the CONTRACT PHRASE this
        # obligation is named by everywhere else — in `unmet()`, in the work
        # order's `report.required`, in the standup SKILL. The due-flag uses the
        # same words on purpose: one obligation, one vocabulary, whichever
        # surface the reader is holding.
        return (f"REPORT DUE: the required published standup to {target} is unmet — this "
                f"run's {cadence(run)} report is {int(late // 60)} "
                f"minute{'s' if int(late // 60) != 1 else ''} past due (last delivered "
                f"report for this run: {iso_clock(last_published(root, scope))}). Run "
                f"`lcars standup --run`, then publish and record it. One to three minutes; "
                f"the work you paused is still there.")
    return ""


def iso_clock(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime("%H:%M UTC")


def own_outstanding(root, fallback):
    """How many unsent rows THIS run owns (its own plus any orphan). D8."""
    try:
        run = read(root / "autopilot.json")
        if "startedAt" not in run:
            return fallback
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lcars-standup"))
        from publish import outstanding_for
        return len(outstanding_for(root, "run:" + str(run["startedAt"])))
    except Exception:  # a side-file fault never fails the heartbeat
        return fallback


def overdue_rows(root, current):
    """THIS RUN's unsent standups older than one cadence, oldest first.

    The one place the cadence and the outbox are read together, so the
    heartbeat line and the due-flag cannot disagree about what "late" means.
    Empty for a finished run, for reporting that is off, and for any fault
    reading the queue — a side-file fault never fails a heartbeat.
    """
    run = read(root / "autopilot.json")
    if "startedAt" not in run or run.get("workOrder", {}).get("endedAt"):
        return []
    scope = "run:" + str(run["startedAt"])
    target, _ = reporting(root, run)
    if target == "off":
        return []
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lcars-standup"))
    from publish import overdue_entries
    try:
        return overdue_entries(root, current, cadence_seconds(cadence(run)), scope)
    except Exception:  # any failure to read the queue, one condition
        return []


def handed_off(receipt, target):
    """Queued for the orchestrator: a hand-off to report, not a failure to retry."""
    return bool(receipt.get("queued")) and receipt.get("destination") == target \
        and receipt.get("status") != "published"


def report_queue(root, waiting, in_use=False):
    try:
        if not (root / "standups/publish-queue.json").exists():
            return
        count = len(waiting(root))
    except Exception as fault:  # any failure to read the queue, one condition
        # A side-file fault never fails the heartbeat. It is the headline only when
        # the current standup was handed to the queue; otherwise a warning beside it.
        print(f"PUBLISH QUEUE: WARNING publish queue unreadable — {fault}",
              file=sys.stdout if in_use else sys.stderr, flush=True)
        return
    if count:
        selfcmd = os.environ.get("LCARS_SELF_CMD") or "lcars-ech"
        # S458 (3): AN UNSENT ROW OLDER THAN ONE CADENCE IS ITSELF AN ALARM.
        # A queue nobody watches is how 20 hours disappeared, and this line —
        # which `cmd_stalled` both prints and feeds to the notify channel — was
        # a bare count with no notion of late. A count says "there is a queue";
        # an age says "this run has stopped reporting".
        overdue = overdue_rows(root, now())
        if overdue:
            entry, age = overdue[0]
            aged = f"{int(age // 60)} minutes" if age is not None else "an unrecorded time"
            # FIX ROUND 1, D8: BOTH NUMBERS ARE THIS RUN'S. `N` was scope-aware
            # and `M` was `len(waiting(root))` across EVERY scope, so another
            # run's leftover row inflated the denominator and the sentence
            # described a queue the reader does not own.
            count = own_outstanding(root, count)
            print(f"UNSENT STANDUPS OVERDUE: {len(overdue)} of {count} queued "
                  f"standup{'s are' if len(overdue) != 1 else ' is'} older than one "
                  f"{cadence(read(root / 'autopilot.json'))} cadence (oldest: "
                  f"{entry.get('id')}, queued {entry.get('queuedAt')}, {aged} ago). "
                  f"Rendering a standup is not delivering one. Run `{selfcmd} "
                  f"publish-queue`, publish each with your own tool, then `{selfcmd} "
                  f"publish-queue record <id> <url>` — or `{selfcmd} publish-queue fail "
                  f"<id> \"<reason>\"` if your publisher refused.", flush=True)
            return
        print(f"PUBLISH QUEUE: {count} standup{'s' if count != 1 else ''} waiting for the "
              f"orchestrator to publish; run `{selfcmd} publish-queue`, publish each with "
              f"your own tool, then `{selfcmd} publish-queue record <id> <url>`.", flush=True)


def tick(root, skills):
    run = read(root / "autopilot.json")
    if "startedAt" not in run or run.get("workOrder", {}).get("endedAt"):
        return
    directory = root / "autopilot"
    directory.mkdir(exist_ok=True)
    with (directory / "standup-clock.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = now()
        latest = read(root / "standups/latest/standup.json")
        receipt = read(root / "standups/latest/publish.json")
        latest_scope = receipt.get("scope") or read(
            root / "standups/latest-by-scope.json").get("latest", {}).get("scope")
        if latest_scope != "run:" + str(run["startedAt"]):
            latest = {}
        previous = max(timestamp(run["startedAt"]),
                       timestamp(latest["collectedAt"]) if latest else 0)
        interval = cadence_seconds(cadence(run))
        sys.path.insert(0, str(skills / "lcars-standup"))
        from publish import destination, publish, require_publisher, Unavailable, waiting
        if run.get("report", {}).get("destination",
               read(root / "config.json").get("standup", "file")) == "off":
            return
        target = destination(root)
        pending = (latest and timestamp(latest["collectedAt"]) >= timestamp(run["startedAt"])
                   and (receipt.get("status") != "published"
                        or receipt.get("destination") != target))
        if current - previous < interval:
            if not pending:
                return report_queue(root, waiting)
            reachable = not handed_off(receipt, target)
            if not reachable:
                try:
                    require_publisher(root, run, target)
                    reachable = True
                except Unavailable:
                    pass  # Still a model-tool handoff; do not enqueue it again.
            if reachable:
                print("UNPUBLISHED STANDUP: published standup obligation is unmet; "
                      "run `lcars standup --run`.", flush=True)
                publish(root, "run", (root / "standups/latest").resolve(), target)
        else:
            print(f"OVERDUE STANDUP: standup is {int((current - previous - interval) // 60)} "
                  "minutes overdue; run `lcars standup --run`.", flush=True)
            environment = dict(os.environ, LCARS_WAIT_NOW=str(current))
            result = subprocess.run(
                ["bash", str(skills / "lcars-standup/standup.sh"), "--run"],
                env=environment, stdin=subprocess.DEVNULL, capture_output=True,
                text=True, timeout=120)
            sys.stdout.write(result.stdout)
            sys.stderr.write(result.stderr)
            if result.returncode not in (0, 2):
                raise ValueError(f"automatic standup failed (exit {result.returncode}); "
                                 "run `lcars standup --run`")
        receipt = read(root / "standups/latest/publish.json")
        if (receipt.get("status") == "published" and receipt.get("destination") == target) \
                or handed_off(receipt, target):
            return report_queue(root, waiting, handed_off(receipt, target))
        if receipt.get("status") != "published" or receipt.get("destination") != target:
            raise ValueError(f"required published standup to {target} is unmet: "
                             f"{receipt.get('reason', 'no publication receipt')}; "
                             "run `lcars standup --run`")


if __name__ == "__main__":
    try:
        command, root, *args = sys.argv[1:]
        if command == "tick":
            tick(Path(root), Path(args[0]))
        elif command == "prepare":
            config = Path(args[0])
            print(json.dumps(prepare(json.loads(root), read(config), config.parent, args[1])))
        elif command == "now":
            print(int(now()))
        elif command == "minutes":
            run = json.loads(args[0]) if args and args[0] else read(Path(root))
            print(",".join(map(str, clock(run)["minutes"])))
        elif command == "cadence-check":
            # <value> [<clock-interval-seconds>] — S458's reader, reused as a
            # door. With an interval it also answers "can the clock on this
            # machine keep it", which is the question `record cadence` must ask
            # (fix round 1, F-b) and had no way to.
            seconds = cadence_seconds(root)
            if args and args[0]:
                interval = int(args[0])
                if seconds < interval:
                    raise ValueError(
                        f"a {root} cadence needs a clock that fires at least that often; "
                        f"the recorded clock fires every {interval}s")
            print(seconds)
        elif command == "downgrade":
            # <reporting-json> <downgrade-record.json> -> reporting with the
            # cadence the installed clock can actually keep.
            print(json.dumps(apply_downgrade(json.loads(root), read(Path(args[0])))))
        elif command == "unmet":
            message = unmet(Path(root))
            if message:
                print(message)
        elif command == "due":
            # The reporting obligation ALONE — never the progress beat with it.
            message = due(Path(root))
            if message:
                print(message)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"lcars ech: reporting obligation: {error}", file=sys.stderr)
        sys.exit(1)
