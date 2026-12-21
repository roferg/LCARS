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
                       "required": required}}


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
        elif command == "unmet":
            message = unmet(Path(root))
            if message:
                print(message)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"lcars ech: reporting obligation: {error}", file=sys.stderr)
        sys.exit(1)
