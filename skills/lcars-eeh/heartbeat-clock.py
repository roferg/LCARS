"""Recorded clock cadence and a redirectable per-repository LaunchAgent backend."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import plistlib
import pwd
import shutil
import subprocess
import sys


CLOCK = importlib.import_module("standup-clock")


class ClockWriteRefused(ValueError):
    pass


def receipt_path(directory):
    return Path(directory) / "heartbeat-clock.json"


def fingerprint(body):
    return hashlib.sha256(body).hexdigest()


def minute_slots(text):
    slots = set()
    for field in text.split(","):
        span, slash, step = field.partition("/")
        stride = int(step) if slash else 1
        if stride <= 0:
            raise ValueError("minute step must be positive")
        if span == "*":
            start, end = 0, 59
        elif "-" in span:
            start, end = map(int, span.split("-"))
        else:
            start = end = int(span)
        if not 0 <= start <= end < 60:
            raise ValueError("minute slots must be in 0..59")
        slots.update(range(start, end + 1, stride))
    return sorted(slots)


def slot_interval(slots):
    if not slots:
        raise ValueError("clock has no minute slots")
    return max(b - a for a, b in zip(slots, slots[1:] + [slots[0] + 60])) * 60


def settings(run_path, overrides=""):
    return json.loads(overrides) if overrides else CLOCK.read(Path(run_path))


def record(repo, backend, directory, clock, body):
    receipt = {"repo": repo, "backend": backend, **clock, "fingerprint": fingerprint(body)}
    path = receipt_path(directory)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(receipt, indent=2) + "\n")
    temporary.replace(path)


def clock_body(repo, backend):
    """The bytes of the clock that is ALREADY on this machine for this repo."""
    if backend == "launchagent":
        body = agent_path(repo).read_bytes()
        if launchctl("print", f"gui/{os.getuid()}/{identity(repo)}").returncode:
            raise ValueError(f"LaunchAgent DOWN: {agent_path(repo)}")
        return body
    return sys.stdin.buffer.read()


def installed_clock(repo, backend, directory, body):
    """(intervalSeconds, minute slots) of the clock already installed.

    Split out of `check` for S460: when a clock fires LESS often than the
    recorded cadence needs, the decision is no longer "refuse"; it is "re-arm
    it, and if the table will not take the write, say what this clock CAN
    deliver". Both answers need the same measurement, so there is one reader.
    """
    receipt = CLOCK.read(receipt_path(directory))
    if (receipt.get("repo") == repo and receipt.get("backend") == backend
            and receipt.get("fingerprint") == fingerprint(body)):
        interval = receipt["intervalSeconds"]
        slots = receipt["minutes"]
    elif backend == "crontab":
        slots = set()
        for line in body.decode().splitlines():
            fields = line.split()
            if len(fields) < 6 or fields[1:5] != ["*"] * 4:
                raise ValueError("INSUFFICIENT: cannot verify a restricted crontab schedule")
            slots.update(minute_slots(fields[0]))
        slots = sorted(slots)
        interval = slot_interval(slots)
    else:
        agent = plistlib.loads(body)
        calendar = agent.get("StartCalendarInterval")
        if calendar is not None:
            rows = calendar if isinstance(calendar, list) else [calendar]
            if any(set(row) != {"Minute"} or type(row["Minute"]) is not int
                   or not 0 <= row["Minute"] < 60 for row in rows):
                raise ValueError("INSUFFICIENT: cannot verify a restricted LaunchAgent calendar")
            slots = sorted({row["Minute"] for row in rows})
            interval = slot_interval(slots)
        else:
            interval, slots = agent.get("StartInterval"), []
    if type(interval) is not int or interval <= 0:
        raise ValueError("INSUFFICIENT: clock has no verifiable positive interval")
    return interval, slots


def check(repo, backend, directory, run_path, overrides=""):
    run = settings(run_path, overrides)
    required = CLOCK.cadence_seconds(CLOCK.cadence(run))
    interval, slots = installed_clock(repo, backend, directory,
                                      clock_body(repo, backend))
    # A CLOCK THAT FIRES AT LEAST AS OFTEN AS THE CADENCE NEEDS IS SUFFICIENT.
    # THIS RULE IS ROW 61'S (`0294b7dc`), NOT S460'S, and S460 only moved the
    # measurement above it into `installed_clock`. Saying so matters because
    # S460's brief described the work as "an exact-match clock is the wrong
    # precondition", and that precondition was already gone: `17,47` already
    # satisfied an hourly cadence here, with a passing test. THE CAPTAIN'S CASE
    # NEVER REACHED THIS BRANCH — his was 3600 > 1800, genuinely insufficient,
    # so what cures F1 is everything BELOW this line: the re-arm, the named
    # downgrade, and the record that carries it.
    if interval > required:
        desired = CLOCK.clock(run)["minutes"]
        missing = ",".join(str(m) for m in desired if m not in slots)
        print(f"heartbeat: INSUFFICIENT {backend} clock ({interval}s > {required}s); "
              f"missing minute slots: {missing or 'a faster interval is required'}. "
              "Nothing was written.", file=sys.stderr)
        return 11
    print(f"heartbeat: SUFFICIENT {backend} clock ({interval}s <= {required}s); "
          "unchanged, nothing was written.")
    return 0


def cadence_text(seconds):
    """A cadence string for a clock interval, ROUNDED UP and round-tripped.

    Up, never down: the string this returns becomes the cadence the run
    reports on, so promising anything faster than the clock actually fires
    would re-create the fault it exists to name. `cadence_seconds` is S458's
    reader and its ceiling, and it is the authority here too — a clock slower
    than that ceiling has no honest downgrade and this raises instead of
    inventing one.
    """
    minutes = -(-int(seconds) // 60)
    if minutes % 1440 == 0:
        days = minutes // 1440
        text = f"{days} day" + ("s" if days != 1 else "")
    elif minutes % 60 == 0:
        hours = minutes // 60
        text = f"{hours} hour" + ("s" if hours != 1 else "")
    else:
        text = f"{minutes} minute" + ("s" if minutes != 1 else "")
    if CLOCK.cadence_seconds(text) < int(seconds):
        raise ValueError(f"cannot name a cadence for a {seconds}s clock")
    return text


def achievable(repo, backend, directory, run_path, overrides="", reason=""):
    """What the clock already installed CAN deliver, when the asked-for one cannot.

    Printed as one JSON object so `ech.sh` can both SAY it to the captain and
    RECORD it on the run: the downgrade is a fact about this job, not a log
    line that scrolls away.
    """
    run = settings(run_path, overrides)
    requested = CLOCK.cadence(run)
    required = CLOCK.cadence_seconds(requested)
    interval, slots = installed_clock(repo, backend, directory,
                                      clock_body(repo, backend))
    if interval <= required:
        raise ValueError(f"the installed {backend} clock ({interval}s) already meets the "
                         f"recorded cadence ({required}s); there is nothing to downgrade")
    effective = cadence_text(interval)
    print(json.dumps({"backend": backend, "requested": requested,
                      "requestedSeconds": required, "effective": effective,
                      "effectiveSeconds": CLOCK.cadence_seconds(effective),
                      "clockIntervalSeconds": interval, "minutes": slots,
                      "reason": reason}))
    return 0


def identity(repo):
    return "com.lcars.ech." + hashlib.sha256(os.fsencode(repo)).hexdigest()[:24]


def agent_path(repo):
    directory = Path(os.environ.get("LCARS_LAUNCHAGENTS_DIR",
                                    str(Path.home() / "Library/LaunchAgents")))
    return directory / (identity(repo) + ".plist")


def launchctl(*args):
    return subprocess.run([os.environ.get("LCARS_LAUNCHCTL_BIN", "launchctl"), *args],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=10)


def real_command(binary, name):
    resolved = shutil.which(binary)
    system = shutil.which(name, path=os.defpath)
    return binary == name or (
        resolved and system and Path(resolved).resolve() == Path(system).resolve())


def permit_agent_write(path):
    if os.environ.get("LCARS_CLOCK_SUITE_ACTIVE") != "1":
        return
    protected = {(Path.home() / "Library/LaunchAgents").resolve(),
                 Path(pwd.getpwuid(os.getuid()).pw_dir) / "Library/LaunchAgents"}
    destination = path.parent.resolve()
    real_directory = any(
        destination == directory or directory in destination.parents
        for directory in protected)
    binary = os.environ.get("LCARS_LAUNCHCTL_BIN", "launchctl")
    if real_directory or real_command(binary, "launchctl"):
        raise ClockWriteRefused(
            f"refusing test-harness LaunchAgent write/load at {path} via {binary}; "
            "sandbox both LCARS_LAUNCHAGENTS_DIR and LCARS_LAUNCHCTL_BIN. "
            "Real installs need no clock permit.")


def permit_crontab_write(binary):
    if os.environ.get("LCARS_CLOCK_SUITE_ACTIVE") == "1" and real_command(binary, "crontab"):
        raise ClockWriteRefused(
            f"refusing test-harness crontab write via {shutil.which(binary) or binary}; "
            "set LCARS_CRONTAB_BIN to a sandbox executable. "
            "Real installs need no clock permit.")


def launch(command, repo, *args):
    path = agent_path(repo)
    target = f"gui/{os.getuid()}/{identity(repo)}"
    if command == "path":
        print(path)
        return 0
    if command == "status":
        if not path.is_file():
            return 1
        result = launchctl("print", target)
        print(f"heartbeat: LaunchAgent {'UP' if result.returncode == 0 else 'DOWN'} -- {path}")
        if result.returncode:
            print(result.stderr, file=sys.stderr, end="")
        return result.returncode
    if command == "install":
        permit_agent_write(path)
        script, directory, run_path, overrides = args
        clock = CLOCK.clock(settings(run_path, overrides))
        path.parent.mkdir(parents=True, exist_ok=True)
        log = str(Path(directory) / "heartbeat.log")
        agent = {
            "Label": identity(repo), "WorkingDirectory": repo,
            "ProgramArguments": ["/bin/bash", script, "stalled"],
            "StartCalendarInterval": [{"Minute": m} for m in clock["minutes"]],
            "StandardOutPath": log, "StandardErrorPath": log,
        }
        temporary = path.with_suffix(".plist.tmp")
        temporary.write_bytes(plistlib.dumps(agent))
        temporary.replace(path)
        try:
            result = launchctl("bootstrap", f"gui/{os.getuid()}", str(path))
        except OSError:
            path.unlink()
            raise
        if result.returncode == 0:
            result = launchctl("print", target)
            if result.returncode and launchctl("bootout", target).returncode:
                raise ValueError(f"LaunchAgent could not be verified or unloaded: {path}")
        if result.returncode:
            print(f"heartbeat: LaunchAgent refused -- {result.stderr.strip()}", file=sys.stderr)
            path.unlink()
            return 1
        record(repo, "launchagent", directory, clock, path.read_bytes())
        # S445 F34: this used to be the line's WHOLE content — no word on
        # WHAT it is, WHY `init` just did it, or how to undo it. It is
        # required machinery (the clock must exist before `init` can open a
        # run, so this is not asked as a yes/no), but a required side effect
        # is still a side effect, and a captain reading this for the first
        # time deserves the other two facts in the same breath.
        selfcmd = os.environ.get("LCARS_SELF_CMD") or "lcars-ech"
        print(f"heartbeat installed (per-user LaunchAgent): {path}")
        print(f"  WHY: this run's clock — it calls `{selfcmd} stalled` on a schedule "
              "so standups publish and stalls get caught while you are away. "
              "Required before a run can open; not something `init` asked about.")
        print(f"  UNDO: `{selfcmd} heartbeat remove` (unloads it and deletes this file; "
              "a job's own clock is also removed automatically once it reaches done).")
        return 0
    if command == "remove":
        permit_agent_write(path)
        result = launchctl("bootout", target)
        if result.returncode and launchctl("print", target).returncode == 0:
            raise ValueError(f"LaunchAgent still loaded: {path}; {result.stderr.strip()}")
        if launchctl("print", target).returncode == 0:
            raise ValueError(f"LaunchAgent still loaded after bootout: {path}")
        path.unlink()
        print(f"heartbeat removed (LaunchAgent): {path}")
        return 0
    raise ValueError(f"unknown LaunchAgent command {command}")


if __name__ == "__main__":
    try:
        command, repo, *args = sys.argv[1:]
        if command == "check":
            result = check(repo, *args)
        elif command == "achievable":
            result = achievable(repo, *args)
        elif command == "record":
            backend, directory, run_path, overrides = args
            record(repo, backend, directory, CLOCK.clock(settings(run_path, overrides)),
                   sys.stdin.buffer.read())
            result = 0
        elif command == "permit-crontab":
            permit_crontab_write(repo)
            result = 0
        else:
            result = launch(command, repo, *args)
        raise SystemExit(result)
    except ClockWriteRefused as error:
        print(f"heartbeat: {error}", file=sys.stderr)
        raise SystemExit(12)
    except (OSError, ValueError, KeyError, TypeError, plistlib.InvalidFileException,
            subprocess.SubprocessError) as error:
        print(f"heartbeat: {error}", file=sys.stderr)
        raise SystemExit(1)
