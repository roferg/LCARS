#!/usr/bin/env python3
"""Independent top-ECH observation. Recovery is a closed ladder, never a verdict."""
import argparse
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import runpy
import re
import shutil
import shlex
import signal
import subprocess
import sys
import time
import threading
import uuid


HERE = Path(__file__).resolve().parent
WATCH = runpy.run_path(str(HERE / "watch-progress.py"))
snapshot = WATCH["snapshot"]
authority = runpy.run_path(str(HERE / "work-order.py"))
driver_pid = runpy.run_path(str(HERE.parent / "lcars-run/mission-health.py"))["driver_pid"]


class RecoveryRefused(Exception):
    def __init__(self, key, rung, error):
        super().__init__(str(error))
        self.key, self.rung = key, rung


def perform(key, rung, command, *args, **kwargs):
    try:
        return command(*args, **kwargs)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        raise RecoveryRefused(key, rung, error) from error


def read(path):
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected an object")
    return value


def save(path, value):
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, sort_keys=True) + "\n")
    temporary.replace(path)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def ledger(root, entry):
    if entry.get("mission"):
        entry = dict(entry, stage=read(
            root / "missions" / identifier(entry["mission"]) / "state.json")["stage"])
    path = root / "decisions.jsonl"
    with (root / "ech-supervisor-ledger.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            contents = path.read_text()
            if contents and not contents.endswith("\n"):
                raise ValueError("unterminated decisions ledger; refusing to append")
            for line in contents.splitlines():
                if not isinstance(json.loads(line), dict):
                    raise ValueError("decisions ledger contains a non-object")
        with path.open("a") as stream:
            stream.write(json.dumps(dict(ts=time.time(), **entry), sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    print(json.dumps(entry, sort_keys=True), flush=True)


def notify(root, reason):
    hook = os.environ.get("LCARS_NOTIFY", str(HERE.parent / "lcars-run/notify.sh"))
    subprocess.run([hook, "main", "ech-supervisor", reason], check=True, timeout=10,
                   stdin=subprocess.DEVNULL,
                   env=dict(os.environ, LCARS_CFG=str(root / "config.json")))


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
        raise ValueError(f"invalid target id: {value!r}")
    return value


def target_mission(root, job, delegate):
    seat = job["delegates"][identifier(delegate)]
    if seat.get("status") == "done" or not (root / "delegates" / delegate / "OPEN").is_file():
        raise ValueError("seat is closed; no restart permission")
    mission = root / "missions" / identifier(seat["mission"])
    authority["require_job_scope"](job, mission)
    return seat, mission


def blocked(root, args):
    job = read(root / "autopilot.json")
    executable = str(Path(args.executable).absolute())
    if available(executable):
        raise ValueError("cause was not observed missing; refusing a repaired-by-assertion cause")
    if args.delegate:
        seat, mission = target_mission(root, job, args.delegate)
        path = root / "delegates" / args.delegate / "recovery-cause.json"
        target = {"delegate": args.delegate}
    elif args.mission and args.ticket:
        mission = root / "missions" / identifier(args.mission)
        authority["require_job_scope"](job, mission)
        ticket = mission / "tickets" / identifier(args.ticket)
        park = read(ticket / "ceiling.json")
        if (park.get("policy") != "park" or park.get("owner") != "main"
                or park.get("workOrderId") != job["workOrder"]["id"]
                or park.get("recoveryCause") != {
                    "kind": "missing-executable", "executable": executable}):
            raise ValueError("park has no matching recorded missing-executable cause")
        target = {"ticket": args.ticket, "parkDigest": digest(park)}
        path = ticket / "recovery-cause.json"
    else:
        raise ValueError("blocked requires --delegate OR --mission and --ticket")
    cause = {"kind": "missing-executable", "executable": executable, **target,
             "mission": mission.name,
             "workOrderId": job["workOrder"]["id"],
             "observedMissingAt": time.time()}
    save(path, cause)
    ledger(root, {"what": "ech-blocked", "why": "executable observed unavailable",
                  "observed": cause})


def process_identity(pid):
    if type(pid) is not int or pid <= 1:
        raise ValueError("seat pid must be an integer greater than one")
    result = subprocess.run(["ps", "-p", str(pid), "-o", "lstart=", "-o", "command="],
                            capture_output=True, text=True, timeout=5)
    if result.returncode:
        return None
    return result.stdout.strip()


def register(root, args):
    job = read(root / "autopilot.json")
    target_mission(root, job, args.delegate)
    identity = process_identity(args.pid)
    if not identity:
        raise ValueError("seat process is not live")
    binary = shutil.which(os.environ.get(f"LCARS_{args.engine.upper()}_BIN", args.engine))
    command = subprocess.check_output(
        ["ps", "-p", str(args.pid), "-o", "command="], text=True, timeout=5)
    words = shlex.split(command)
    if not binary or binary not in words or words.count("--model") != 1:
        raise ValueError("cannot prove the seat process's engine and explicit model")
    index = words.index("--model")
    if index + 1 == len(words):
        raise ValueError("seat process has no model argument")
    receipt = {"pid": args.pid, "identity": identity, "engine": args.engine,
               "model": words[index + 1], "workOrderId": job["workOrder"]["id"]}
    if os.getpgid(args.pid) != args.pid:
        raise ValueError("seat must own a separate process group before registration")
    save(root / "delegates" / args.delegate / "supervisor-process.json", receipt)
    ledger(root, {"what": "ech-seat-registered", "delegate": args.delegate,
                  "why": "live engine and model observed in process argv", "observed": receipt})


def available(executable):
    return Path(executable).is_file() and os.access(executable, os.X_OK)


def recovery_state(root, mission, allow_cap=False):
    state = read(mission / "state.json")
    record = snapshot(root)[mission.name]
    pending_path = mission / "pending.json"
    pending = read(pending_path) if pending_path.exists() else {}
    cap = (allow_cap and state["stage"] == "implement"
           and pending.get("stage") == "implement"
           and pending.get("escalationType") == "cap")
    if (state["stage"] not in {"research", "validate", "plan", "plan-review",
                              "schedule", "implement"}
            or any(state.get(flag, False) is not False
                   for flag in ("prdPending", "paused"))
            or type(state.get("awaitingHuman", False)) is not bool
            or (state.get("awaitingHuman") and not cap)
            or (record["gate"] != "none"
                and not (cap and record["gate"].startswith("awaiting-human:")))
            or (pending and not cap)
            or (mission / "xo-stop").exists() or driver_pid(mission)):
        raise ValueError("Mission not affirmatively ungated; captain required")
    return state


def launch_seat(root, job, delegate, children):
    seat, mission = target_mission(root, job, delegate)
    recovery_state(root, mission)
    engine, model = seat["engine"], seat["model"]
    if engine not in {"claude", "copilot"} or not isinstance(model, str) or not model.strip():
        raise ValueError("seat needs an explicit supported engine and model")
    binary = os.environ.get(f"LCARS_{engine.upper()}_BIN", engine)
    if not shutil.which(binary):
        raise ValueError(f"recorded engine {engine} unavailable; no substitution allowed")
    directory = root / "delegates" / delegate
    brief = (directory / "BRIEF.md").read_text()
    env = dict(os.environ, LCARS_ECH_AS=delegate, LCARS_ECH_CALLER=delegate,
               LCARS_WORKER_MODEL=model, LCARS_WORKER_SESSION_ID=str(uuid.uuid4()),
               LCARS_CFG=str(root / "config.json"), LCARS_ECH_SUPERVISOR_CHILD="1")
    subprocess.run(["bash", str(HERE / "ech.sh"), "budget", "--check", "delegate"],
                   env=env, check=True, timeout=15, stdin=subprocess.DEVNULL,
                   stdout=sys.stderr)
    subprocess.run([sys.executable, str(HERE.parent / "lcars-run/worker-load-policy.py"),
                    "install", engine, str(directory / ".load-policy")],
                   env=env, check=True, timeout=10)
    flags = subprocess.check_output(
        ["bash", str(HERE.parent / "lcars-run/worker-adapter.sh"), "argv",
         engine, "repo-write", str(directory)], env=env, text=True, timeout=10).splitlines()
    if not flags or flags[0] != "-p":
        raise ValueError("worker adapter did not produce its prompt boundary")
    with (directory / "supervisor-seat.log").open("a") as log:
        child = subprocess.Popen([binary, flags[0], brief, *flags[1:]], env=env,
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                 start_new_session=True)
    children.append(child)
    return {"pid": child.pid, "identity": process_identity(child.pid),
            "engine": engine, "model": model, "at": time.time(),
            "workOrderId": job["workOrder"]["id"]}


def attempt_limit(root, key, observed):
    path = root / "decisions.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    prior = next((row for row in rows
                  if row.get("cause") == key and row.get("what") == "ech-recovery"), None)
    if prior:
        if time.time() - prior["ts"] < observed["progressSeconds"]:
            return key, None
        return key, "Recovery bound reached: one attempt per rung and cause per work order"
    return None


def recover(root, job, records, observed, children):
    deferred = None
    for mid in sorted(records):
        mission = root / "missions" / identifier(mid)
        for path in sorted((mission / "tickets").glob("*/recovery-cause.json")):
            cause = read(path)
            if (cause.get("workOrderId") != job["workOrder"]["id"]
                    or cause.get("kind") != "missing-executable"
                    or not available(cause["executable"])):
                continue
            park_path = path.with_name("ceiling.json")
            if not park_path.exists():
                continue
            park = read(park_path)
            if digest(park) != cause["parkDigest"]:
                deferred = None, "Recorded park changed; its repaired cause is not proven"
                continue
            try:
                state = recovery_state(root, mission, allow_cap=True)
            except ValueError as error:
                deferred = None, str(error)
                continue
            if state["stage"] != "implement":
                deferred = None, "Park sits behind a different gate; captain required"
                continue
            key = digest([job["workOrder"]["id"], mid, path.parent.name,
                          "release-park", cause["executable"]])
            prior = attempt_limit(root, key, observed)
            if prior:
                deferred = prior
                continue
            reason = "Previously missing executable is now executable; retry, NOT a green verdict"
            ledger(root, {"what": "ech-recovery", "cause": key, "rung": 3,
                          "action": "release-park", "mission": mid, "ticket": path.parent.name,
                          "why": reason, "observed": dict(observed, cause=cause,
                                                         executableNowAvailable=True)})
            perform(key, 3, subprocess.run,
                ["bash", str(HERE / "ech.sh"), "exec", "lcars-run/run.sh",
                 "release-ticket", "--mission", mid, "--ticket", path.parent.name,
                 "--detail", reason], check=True, timeout=30, stdin=subprocess.DEVNULL,
                env=dict(os.environ, LCARS_ECH_AS="", LCARS_ECH_CALLER="main",
                         LCARS_ECH_SUPERVISOR_CHILD="1"),
                stdout=sys.stderr)
            ledger(root, {"what": "ech-recovery-result", "cause": key, "rung": 3,
                          "action": "release-park", "mission": mid, "ticket": path.parent.name,
                          "why": "release-ticket accepted; gates will judge the ticket again",
                          "observed": {"parkRemoved": not park_path.exists()}})
            return key, None
    for delegate in sorted(job.get("delegates", {})):
        directory = root / "delegates" / identifier(delegate)
        if job["delegates"][delegate].get("status") == "done" or not (directory / "OPEN").exists():
            continue
        seat, mission = target_mission(root, job, delegate)
        try:
            recovery_state(root, mission)
        except ValueError as error:
            deferred = None, str(error)
            continue
        if (seat.get("engineSubstituted")
                or seat.get("engineRecorded", seat["engine"]) != seat["engine"]):
            deferred = None, "Seat engine was substituted; intended placement needs the captain"
            continue
        receipt_path = directory / "supervisor-process.json"
        receipt = read(receipt_path) if receipt_path.exists() else {}
        if (receipt.get("workOrderId") == job["workOrder"]["id"]
                and (receipt.get("engine"), receipt.get("model")) != (seat["engine"], seat["model"])):
            key = digest([job["workOrder"]["id"], delegate, "engine-model",
                          seat["engine"], seat["model"]])
            prior = attempt_limit(root, key, observed)
            if prior:
                deferred = prior
                continue
            identity = process_identity(receipt["pid"])
            if identity and identity != receipt["identity"]:
                deferred = key, "Recorded seat PID changed identity; refusing to interrupt it"
                continue
            ledger(root, {"what": "ech-recovery", "cause": key, "rung": 2,
                          "action": "relaunch-seat", "delegate": delegate, "mission": mission.name,
                          "why": "observed engine/model differs from the minted seat",
                          "observed": dict(observed, actual=receipt,
                                           expected={"engine": seat["engine"], "model": seat["model"]})})
            if identity:
                if os.getpgid(receipt["pid"]) != receipt["pid"]:
                    return key, "Seat no longer owns its process group; refusing to interrupt it"
                os.killpg(receipt["pid"], signal.SIGTERM)
                for _ in range(50):
                    if process_identity(receipt["pid"]) != identity:
                        break
                    time.sleep(0.02)
                else:
                    return key, "Recorded wrong-engine seat did not stop; refusing a duplicate hire"
            replacement = perform(key, 2, launch_seat, root, job, delegate, children)
            save(receipt_path, replacement)
            ledger(root, {"what": "ech-recovery-result", "cause": key, "rung": 2,
                          "action": "relaunch-seat", "delegate": delegate, "mission": mission.name,
                          "why": "seat relaunched on its recorded engine/model", "observed": replacement})
            return key, None
        path = directory / "recovery-cause.json"
        if not path.exists():
            continue
        cause = read(path)
        if cause.get("workOrderId") != job["workOrder"]["id"]:
            continue
        if cause.get("kind") != "missing-executable":
            continue
        if not available(cause["executable"]):
            continue
        key = digest([job["workOrder"]["id"], delegate, "missing-executable", cause["executable"]])
        prior = attempt_limit(root, key, observed)
        if prior:
            deferred = prior
            continue
        if receipt.get("identity") and process_identity(receipt["pid"]) == receipt["identity"]:
            deferred = key, "Seat still has a live recorded owner; refusing a duplicate hire"
            continue
        evidence = dict(observed, cause=cause, executableNowAvailable=True)
        ledger(root, {"what": "ech-recovery", "cause": key, "rung": 1,
                      "action": "restart-seat", "delegate": delegate, "mission": mission.name,
                      "why": "previously unavailable executable is now executable",
                      "observed": evidence})
        receipt = perform(key, 1, launch_seat, root, job, delegate, children)
        save(directory / "supervisor-process.json", receipt)
        ledger(root, {"what": "ech-recovery-result", "cause": key, "rung": 1,
                      "action": "restart-seat", "delegate": delegate, "mission": mission.name,
                      "why": "seat relaunched; no verdict changed", "observed": receipt})
        return key, None
    # S465 — THE GENERIC SENTENCE GAINS THE SPECIFIC REASON, AND STAYS ONE PING.
    # The reconciler re-derives, every tick, what it found and could not repair
    # (a Mission live with no driver, no gate and no open sub-ECH, say) and
    # publishes it beside this file. Appending it here is what keeps the captain
    # on ONE message for one stalled run while making that message name the
    # Mission — the opposite of F18, where the right answer was computed and then
    # written where nobody looks. A missing or unreadable view appends nothing.
    return deferred or (
        None, "Top ECH stalled; cause is outside the fixed recovery ladder. "
              "Captain required." + reconcile_findings(root))


def reconcile_findings(root):
    try:
        return runpy.run_path(str(HERE / "ech-reconciler.py"))["findings_text"](root)
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def escalate(root, journal, key, reason, observed):
    if key not in journal.setdefault("escalations", {}):
        ledger(root, {"what": "ech-escalation", "cause": key, "rung": None,
                      "why": reason, "observed": observed})
        journal["escalations"][key] = {"why": reason, "notified": False}
        save(root / "ech-supervisor.json", journal)
    escalation = journal["escalations"][key]
    if not escalation["notified"]:
        notify(root, escalation["why"])
        escalation["notified"] = True


def observe(root, args, journal, children):
    job, order = authority["recorded_order"](root / "autopilot.json")
    if job["workOrder"].get("endedAt"):
        raise ValueError("work order has ended; recovery permission expired")
    records = snapshot(root)
    if records and all(row["stage"] == "done" for row in records.values()):
        escalate(root, journal, digest([job["workOrder"]["id"], "complete"]),
                 "Work complete: every in-scope Mission is Done; no recovery permitted.",
                 {"missions": records})
        return
    current = digest(records)
    now = time.time()
    if journal.get("progress") != current:
        journal.update(progress=current, progressedAt=now)
    top_path = root / "top-ech.json"
    top = read(top_path)
    quiet = now - top["at"] >= args.quiet_seconds
    looping = now - journal["progressedAt"] >= args.progress_seconds
    if not quiet and not looping:
        return
    detection = "quiet" if quiet else "no-progress"
    observed = {"detection": detection, "top": top, "missions": records,
                "quietSeconds": args.quiet_seconds,
                "progressSeconds": args.progress_seconds}
    try:
        key, reason = recover(root, job, records, observed, children)
    except RecoveryRefused as error:
        key = error.key
        reason = f"Recovery refused; captain required: {error}"
        ledger(root, {"what": "ech-recovery-result", "cause": key, "rung": error.rung,
                      "why": reason, "observed": {"error": str(error), "outcome": "refused"}})
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        key = digest([job["workOrder"]["id"], "recovery-error", str(error)])
        reason = f"LCARS recovery bug; no recovery permitted, captain required: {error}"
    if key and reason is None:
        return
    key = key or digest([job["workOrder"]["id"], current])
    escalate(root, journal, key, reason, observed)


# === S465 / E1 — THE RECONCILER, ARMED BY THIS DAEMON AND BY NOTHING ELSE ====
# `observe()` watches and ESCALATES; the reconciler re-derives and ACTS. They
# are deliberately separate functions sharing one loop and one ladder, because
# an observer that also repairs cannot be trusted to report what it could not
# repair — and because E1's fault was never the watching, it was that the
# watching depended on an agent remembering to re-arm it.
#
# THE IMPORT IS LAZY ON PURPOSE. `ech-reconciler.py` runs THIS file to borrow
# the ladder (`attempt_limit`, `ledger`, `escalate`, `recovery_state`,
# `launch_seat`), so importing it at module scope here would recurse forever.
RECONCILE_SECONDS = 60.0


def reconcile_tick(root, args, journal, children, may_escalate=True):
    if os.environ.get("LCARS_RECONCILER_DISABLE") == "1":
        return
    # A RATE LIMIT, NOT A MEMORY OF THE WORLD. The supervisor interval can be
    # fractions of a second; re-deriving every Mission that often would spend
    # the machine on reading it. `reconciledAt` lives in the journal ON DISK and
    # is re-read, and it records only WHEN WE LAST LOOKED — never what we saw.
    every = max(float(getattr(args, "reconcile_seconds", RECONCILE_SECONDS)), args.interval)
    now = time.time()
    if now - float(journal.get("reconciledAt") or 0) < every:
        return
    journal["reconciledAt"] = now
    reconciler = runpy.run_path(str(HERE / "ech-reconciler.py"))
    limits = argparse.Namespace(
        dry_run=False,
        idle_seconds=float(args.progress_seconds),
        beat_seconds=float(args.progress_seconds),
        interval=float(args.interval),
        loop=False)
    reconciler["tick"](root, limits, journal, children, may_escalate)


# === S465 / F-T7 — THE RECONCILER'S OWN CRASH IS NOT A SECOND PING ==========
# ⛔ MEASURED, AND THE FIRST CURE DID NOT COVER THIS HALF. Rung 3 was taken off
# the escalate path (findings are published for the observer to speak), and
# tests/ech-supervisor.test.sh still failed
# test_lcars_observation_bug_escalates_once_without_patching_it at 2 != 1 in
# 9 of 12 runs: ONE corrupt result.json produced BOTH
#   "LCARS reconciler bug; no repair performed: Expecting value: line 1 column 11"
#   "LCARS observation bug; no recovery permitted: Expecting value: line 1 column 11"
# because `observe()` read the board BEFORE the corruption landed and
# `reconcile_tick()` re-derived it AFTER. With the journal still empty the
# reconciler's own exception was judged `quiet` and escalated first; the observer
# escalated the SAME fault on the next iteration, and `escalate()` cannot dedupe
# two different cause keys. Two pings, one fault — the "bothered every 40
# minutes" failure this row is named after, in the exception path instead of the
# findings path.
#
# THE OBSERVER IS THE VOICE. A board it cannot read is a fault it raises on its
# very next iteration (`snapshot()` is the first thing `observe()` does, before
# any early return), so the reconciler HOLDS its own crash for one iteration and
# then speaks only if the observer has stayed silent. A reconciler-only bug —
# one the observer genuinely cannot see — is therefore still reported, one
# interval later, and never twice.
HELD_SLOTS = ("heldReconcilerFault", "heldReconcileFindings")


def hold_reconciler_fault(journal, error):
    """Record the reconciler's own crash. Speaks on a later iteration, or never."""
    journal["heldReconcilerFault"] = {
        "key": digest(["reconcile", str(error)]),
        "why": f"LCARS reconciler bug; no repair performed: {error}",
        "observed": {"error": str(error), "observerSpoke": False},
        "heldIterations": 0,
    }
    return journal["heldReconcilerFault"]["why"]


# === S465 / F-T5 — F18 REPRODUCED INSIDE THE FIX FOR F18, AND THIS IS THE CURE
# `ech-reconcile-findings.json` had exactly ONE consumer in the whole tree:
# `recover()`'s fallback sentence. `recover()` is reached only from `observe()`,
# which RETURNS EARLY unless the top ECH is quiet past `quiet_seconds` or the
# board digest has been unchanged past `progress_seconds`. So while the top ECH
# beat normally — E1's exact scenario, "still reporting progress, truthfully as
# far as it went, while the machine was quieter than it believed" — the
# reconciler's "Captain required" findings were written to a JSON file NOTHING
# OPENED. Every rig run that published findings sent zero notifications. That is
# F18's fault (the right answer computed and filed where nobody looks) rebuilt
# inside the session that exists to kill it.
#
# The findings now take the SAME held path as the reconciler's own crash: if the
# observer speaks for this run, its sentence already carries them and the held
# copy is dropped; if the observer stays silent, they are escalated once, by
# cause, with the Mission named.
#
# ⛔ AND THE RELEASE IS GATED ON THE BOARD HAVING MOVED, WHICH IS NOT A TIMER.
# Delivering these on a fixed delay reddened
# test_looping_top_beats_are_not_forward_progress at 2 != 1 in this suite, and
# the reason is structural: `reconcile_tick()` runs the reconciler with
# `idle_seconds = progress_seconds`, so "this Mission has not advanced past the
# limit" and the observer's "the whole board digest has not changed past the
# limit" are THE SAME FAULT ON THE SAME THRESHOLD, and the reconciler's clock
# (a Mission's own file mtimes) starts earlier than the observer's (the digest
# this daemon last saw change). Any delay short enough to be useful loses that
# race, and any delay long enough to win it is a delay nobody can justify.
#
# So the release asks the recorded question instead of a clock: HAS THE BOARD
# DIGEST CHANGED SINCE THE FINDINGS WERE HELD? If it has not, the run is static
# and the observer owns it — its escalation is coming and carries these findings.
# If it has, the board is MOVING while this Mission is stuck, which is E1's
# scenario exactly and the one case `observe()` can never speak for. The two
# conditions are mutually exclusive by construction, so there is no race left.
def hold_reconcile_findings(root, journal):
    """Hold this tick's published findings for delivery the observer won't make."""
    said = reconcile_findings(root).strip()
    if not said:
        journal.pop("heldReconcileFindings", None)
        return None
    journal["heldReconcileFindings"] = {
        "key": digest(["reconcile-findings", said]),
        "why": ("The reconciler found work it cannot repair while the top ECH is still "
                "reporting progress; nothing below is a top-ECH stall. " + said),
        "observed": {"findings": said, "observerSpoke": False},
        "heldIterations": 0,
        # The board as it was when these findings were derived. Released only
        # when this no longer matches what the daemon sees.
        "progress": journal.get("progress"),
    }
    return said


def speak_held_fault(root, journal):
    """Escalate anything held that the observer never spoke for.

    Dropped outright when ANY escalation is open — the twin the observer raised
    for the same fault, or any other question the captain has not cleared. That
    is the same one-open-question-at-a-time discipline the `quiet` gate applies,
    and it is why one corrupt record produces one message whichever half sees it
    first. `escalate()` keys on the cause, so an unchanged finding never pings
    twice however many ticks it survives.
    """
    spoken = None
    for slot in HELD_SLOTS:
        held = journal.get(slot)
        if not held:
            continue
        if journal.get("escalations"):
            journal.pop(slot, None)
            continue
        if "progress" in held and journal.get("progress") == held["progress"]:
            # THE BOARD HAS NOT MOVED, so this run is the observer's to speak
            # for. Held, not dropped: the moment the board moves again these
            # findings are the only account of what is still stuck.
            continue
        if not held["heldIterations"]:
            held["heldIterations"] = 1
            continue
        escalate(root, journal, held["key"], held["why"],
                 dict(held["observed"], heldIterations=held["heldIterations"]))
        journal.pop(slot, None)
        spoken = held["why"]
    return spoken


def manage(root, args):
    owner_path = root / "ech-supervisor-owner.json"
    owner = read(owner_path) if owner_path.exists() else {}
    identity = process_identity(owner["pid"]) if owner else None
    live = bool(identity and identity == owner.get("identity"))
    if args.action == "status":
        fresh = (read(root / "ech-supervisor.json").get("checkedAt", 0)
                 if live else 0)
        responsive = live and time.time() - fresh <= 2 * owner["interval"] + 5
        print(f"supervise: {'UP NOW' if responsive else 'DOWN / NOT RESPONSIVE'} "
              f"(recorded pid {owner.get('pid', 'none')})")
        job = read(root / "autopilot.json")
        if "scope" in job:
            broken = {mid: row["reason"] for mid, row in WATCH["BOARD"]["records"](root, job).items()
                      if row["kind"] == "broken"}
        else:
            broken = {mid: row["gate"].removeprefix("BROKEN: ")
                      for mid, row in snapshot(root).items() if row["gate"].startswith("BROKEN:")}
        for mid, reason in broken.items():
            print(WATCH["display"](f"  {mid}: BROKEN: {reason}"))
        return 0 if responsive else 1
    elif args.action == "stop":
        if live:
            os.kill(owner["pid"], signal.SIGTERM)
            for _ in range(100):
                if process_identity(owner["pid"]) != identity:
                    break
                time.sleep(0.05)
            else:
                raise ValueError("could not confirm supervisor termination")
        elif identity:
            raise ValueError("recorded supervisor PID changed identity; refusing to stop it")
        print("supervise: DOWN; recorded supervisor stopped")
    elif live:
        print(f"supervise: UP NOW (pid {owner['pid']}); not relaunched")
    else:
        command = [sys.executable, str(HERE / "ech-supervisor.py"), "--root", str(root),
                   "--interval", str(args.interval), "--quiet-seconds", str(args.quiet_seconds),
                   "--progress-seconds", str(args.progress_seconds)]
        subprocess.run([sys.executable, str(HERE / "helper.py"), "start",
                        "--log", str(root / "ech-supervisor.log"), "--", *command],
                       check=True, timeout=15)
        print("supervise: LAUNCHED, not yet verified; run supervise status in a later call")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("action", nargs="?", choices=("blocked", "register", "touch",
                                                    "start", "stop", "status"))
    parser.add_argument("--delegate")
    parser.add_argument("--mission")
    parser.add_argument("--ticket")
    parser.add_argument("--executable")
    parser.add_argument("--pid", type=int)
    parser.add_argument("--engine", choices=("claude", "copilot"))
    parser.add_argument("--line")
    parser.add_argument("--interval", type=float, default=5)
    parser.add_argument("--quiet-seconds", type=float, default=1800)
    parser.add_argument("--progress-seconds", type=float, default=1800)
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args()
    root = args.root
    try:
        for value in (args.interval, args.quiet_seconds, args.progress_seconds):
            if not math.isfinite(value) or not 0 < value <= 1800:
                raise ValueError("supervisor intervals must be finite seconds in (0, 1800]")
        if os.environ.get("LCARS_ECH_AS", "") not in ("", "main") or os.environ.get(
                "LCARS_ECH_CALLER", "") not in ("", "main") or os.environ.get("LCARS_WORKER_ROLE"):
            raise ValueError("only the top ECH may supervise or recover; delegates report upward")
        if args.action in {"stop", "status"}:
            return manage(root, args)
        job, order = authority["recorded_order"](root / "autopilot.json")
        if job["workOrder"].get("endedAt"):
            raise ValueError("work order has ended; recovery permission expired")
        job["workOrder"]["id"]
        snapshot(root)
        if args.action == "start":
            manage(root, args)
            return 0
        if args.action == "touch":
            if not args.line or not args.line.strip() or "\n" in args.line:
                raise ValueError("one nonblank top-ECH activity line is required")
            save(root / "top-ech.json", {"at": time.time(), "command": args.line})
            return 0
        if args.action == "blocked":
            if not args.executable or (args.delegate and (args.mission or args.ticket)):
                raise ValueError("blocked needs --executable and one target")
            blocked(root, args)
            return 0
        if args.action == "register":
            if not args.delegate or not args.pid or not args.engine:
                raise ValueError("register requires --delegate, --pid and --engine")
            register(root, args)
            return 0
        if args.self_check:
            print("supervise: foreground self-check passed")
            return 0
        with (root / "ech-supervisor.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("another top-ECH supervisor already owns this job")
            path = root / "ech-supervisor.json"
            journal = read(path) if path.exists() else {}
            top = root / "top-ech.json"
            if not top.exists():
                save(top, {"at": time.time(), "command": "supervisor armed"})
            stopped = threading.Event()

            def stop(signum, frame):
                stopped.set()

            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                signal.signal(sig, stop)
            print(f"supervise: observing TOP ECH, pid {os.getpid()}; "
                  f"quiet={args.quiet_seconds}s, no-progress={args.progress_seconds}s",
                  flush=True)
            save(root / "ech-supervisor-owner.json",
                 {"pid": os.getpid(), "identity": process_identity(os.getpid()),
                  "interval": args.interval})
            children = []
            try:
                while not stopped.is_set():
                    try:
                        observe(root, args, journal, children)
                    except (OSError, ValueError, KeyError, TypeError) as error:
                        reason = f"LCARS observation bug; no recovery permitted: {error}"
                        escalate(root, journal, digest(["observation", str(error)]),
                                 reason, {"error": str(error)})
                    # === S465 / E1 — THE RECONCILER RIDES THIS LOOP ============
                    # It is wired HERE, into the daemon the drive path already
                    # starts, and nowhere else. E1's whole fault was that the
                    # ECH's only visibility was a Monitor an AGENT had to
                    # re-arm every 30 minutes: it re-armed five times and then
                    # forgot. A reconciler that needs arming is the same bug.
                    #
                    # ⚠ ONE OPEN QUESTION AT A TIME, AND IT WAS MEASURED.
                    # Wired without `quiet`, the reconciler raised its OWN
                    # escalation for the same stalled run the observer had just
                    # escalated — two ledger rows and two pings for one fault,
                    # which is precisely the "bothered every 40 minutes" failure
                    # this row is named after. `tests/ech-supervisor.test.sh`
                    # caught it by identifier:
                    # test_lcars_observation_bug_escalates_once_without_patching_it
                    # and test_looping_top_beats_are_not_forward_progress both
                    # went from green to 2 != 1.
                    #
                    # So while this run has ANY escalation the captain has not
                    # cleared, the reconciler still ACTS — two hands — and does
                    # not ask — one voice. A second, different fault waits until
                    # the first is answered. That is a real limitation and it is
                    # the one the captain asked for.
                    quiet = not (journal.get("escalations") or {})
                    looked = journal.get("reconciledAt")
                    try:
                        reconcile_tick(root, args, journal, children, quiet)
                        if journal.get("reconciledAt") != looked:
                            # IT ACTUALLY RECONCILED (not just rate-limited), so
                            # any held crash is answered by a clean re-derivation
                            # and this tick's findings are the ones to deliver.
                            journal.pop("heldReconcilerFault", None)
                            hold_reconcile_findings(root, journal)
                    except (OSError, ValueError, KeyError, TypeError,
                            subprocess.SubprocessError) as error:
                        # ⛔ F-T7: NOT ESCALATED HERE. See hold_reconciler_fault.
                        print(hold_reconciler_fault(journal, error),
                              file=sys.stderr, flush=True)
                    speak_held_fault(root, journal)
                    journal["checkedAt"] = time.time()
                    save(path, journal)
                    stopped.wait(args.interval)
            finally:
                for child in children:
                    if child.poll() is None:
                        os.killpg(child.pid, signal.SIGTERM)
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(child.pid, signal.SIGKILL)
                        child.wait()
        return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        reason = f"supervise: NOT MONITORING: {error}"
        print(reason, file=sys.stderr, flush=True)
        if args.action is None and not args.self_check:
            try:
                notify(root, reason)
            except (OSError, subprocess.SubprocessError) as delivery_error:
                print(f"supervise: fatal notification also failed: {delivery_error}",
                      file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
