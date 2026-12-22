"""Model-free assessment of recorded work; observing never grants authority."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import time


AUTHORITY = runpy.run_path(str(Path(__file__).with_name("work-order.py")))
resolve = AUTHORITY["MISSION_RECORD"]["resolve"]


def text(value):
    return "".join(c if ord(c) >= 32 and not 127 <= ord(c) <= 159
                   else f"\\x{ord(c):02x}" for c in str(value))


def records(root, job):
    missions = root / "missions"
    roots = AUTHORITY["scope_roots"](job)
    ids = {directory.name for base in (missions, root / "archived-missions")
           for directory in base.glob("*") if directory.is_dir()}
    ids.update(row["id"] for row in (job.get("missions") or {}).values()
               if isinstance(row, dict) and isinstance(row.get("id"), str))
    result = {}
    for mid in sorted(ids):
        record = resolve(missions, mid)
        record["chunk"] = roots.get(mid)
        if record["kind"] != "broken":
            try:
                ancestor = AUTHORITY["mission_root"](missions / mid, roots)
                record["chunk"] = roots.get(ancestor)
            except (OSError, ValueError) as error:
                if record["kind"] != "retired":
                    record.update(kind="broken", reason=f"unreadable ancestry: {error}")
        result[mid] = record
    return result


def membership_rows(root, selection, landing=False):
    job = AUTHORITY["read"](root / "autopilot.json")
    for mid, row in records(root, job).items():
        if (row["chunk"] is None) != (selection == "outside-job"):
            continue
        chunk = row["chunk"] if row["chunk"] is not None else "-"
        if not landing:
            print(f"{text(mid)}\t{text(chunk)}")
        elif row["kind"] == "broken":
            print(f"{text(mid)}\t{text(chunk)}\tUNKNOWN\t{text(row['reason'])}")
        elif row["kind"] == "live" and row["state"]["stage"] == "verify":
            print(f"{text(mid)}\t{text(chunk)}\tverify\t-")


def question_mission(job, question):
    mid = question.get("mission") or "-"
    return ((job.get("missions") or {}).get(mid) or {}).get("id") or mid


def obsolete_questions(root):
    job = AUTHORITY["read"](root / "autopilot.json")
    for key, question in (job.get("questions") or {}).items():
        if not isinstance(question, dict) or question.get("answeredAt"):
            continue
        mid = question_mission(job, question)
        if mid == "-":
            continue
        row = resolve(root / "missions", mid)
        if row["kind"] == "retired":
            reason = f"withdrawn: Mission {mid} was retired - {row['reason']}"
        elif row["kind"] == "live" and row["state"]["stage"] == "done":
            reason = f"withdrawn: Mission {mid} reached done; its decision is no longer live."
        else:
            continue
        print(f"{text(key)}\t{text(reason)}")


def driver_exit(driver, now):
    stamp = driver.get("exitedAt")
    if stamp is None:
        return "exit not recorded"
    elapsed = now - int(stamp)
    for seconds, unit in ((86400, "d"), (3600, "h"), (60, "min"), (1, "s")):
        if abs(elapsed) >= seconds or seconds == 1:
            age = f"{abs(elapsed) // seconds} {unit}"
            return f"exited {age} ago" if elapsed >= 0 else f"exit recorded {age} in the future"


def survey(root, cwd, details=False):
    job = AUTHORITY["read"](root / "autopilot.json")
    board = records(root, job)
    order = job.get("workOrder") or {}
    fields = order.get("fields") or {}
    print("GLOBAL ASSESSMENT")
    print(f"Work order {text(order.get('id') or '(not recorded)')}: "
          f"{text(fields.get('slice') or job.get('spec') or '(no intent recorded)')}")
    print(f"Source of truth: {text(job.get('spec') or '(not recorded)')}; "
          f"recorded scope: {text(', '.join(job.get('scope') or []) or '(none)')}.")
    print("Ownership follows scoped milestones and their recorded descendants, never driver history.")
    print("Full inventory: lcars-ech survey --details (long narratives are excerpts; source records are unchanged).")
    print("\nPLAN")
    print("  1. Ask for one yes to this assessment and plan at preflight; record that answer before proceeding.")
    pending = []
    for chunk in job.get("scope") or []:
        mid = ((job.get("missions") or {}).get(chunk) or {}).get("id")
        if not mid:
            pending.append(f"{chunk} (unfiled)")
        for owned, row in sorted(board.items(), key=lambda item: (item[0] != mid, item[0])):
            if (row["chunk"] != chunk or row["kind"] == "retired"
                    or row["state"].get("stage") == "done"):
                continue
            pending.append(f"{chunk} ({owned}, {row['state'].get('stage') or row['kind']})")
    print("  2. Work only this job, in recorded scope order and respecting recorded dependencies:")
    for step in pending or ["nothing unfinished is recorded"]:
        print("     " + text(step))
    print("     Use existing delegation and LCARS gates; surface this job's unreadable records before driving them.")
    policy = order.get("merge_policy")
    # S445 F41: `lcars approve` is a Claude Code SKILL, never a shell verb —
    # install.sh puts no `lcars` or `lcars-approve` binary on PATH, so a
    # shell-driven ECH (this board's own reader) could print this RUN line
    # and then have nowhere to type it. `lcars-ech land <mission>` is the
    # real command (approve.sh + hygiene) for that caller; the skill path
    # is still exactly right for a captain or model driving interactively.
    print("  3. Verify this job's work, then "
          + ("merge with `lcars-ech land <mission>` (a shell-driven caller) "
             "or the `lcars approve` skill (an interactive one) — the only merge paths."
             if policy == "merge" else "leave PRs open for the captain; no merge authority is assumed."))
    print("  4. Deliberately leaving alone: someone else's Missions and questions (no authority),")
    print("     retired archives (already settled), and orphan drivers and branches (history is not permission to repair or delete).")
    print("     Report foreign stranded work, but do not block this job on it.")
    for heading, selected in (
        ("MINE", lambda row: row["kind"] == "live" and row["chunk"] is not None),
        ("BROKEN", lambda row: row["kind"] == "broken"),
    ):
        print("\n" + heading)
        rows = [(mid, row) for mid, row in board.items() if selected(row)]
        if not rows:
            print("  none")
        for mid, row in rows:
            if not details and row["kind"] == "live" and row["state"].get("stage") == "done":
                continue
            state = row["state"]
            detail = (row["reason"] if row["kind"] in ("retired", "broken") else
                      f"stage={state['stage']}; {state.get('title') or '(no title recorded)'}")
            if row["chunk"] is not None:
                detail = f"chunk={row['chunk']}; " + detail
            detail = text(re.sub(r"[ \t\r\n]+", " ", detail).strip(" "))
            print(f"  {text(mid)} - {detail if len(detail) <= 180 else detail[:177] + '...'}")
        completed = sum(row["kind"] == "live" and row["state"].get("stage") == "done"
                        for _, row in rows)
        if not details and completed:
            print(f"  {completed} completed Mission{'s' if completed != 1 else ''} in this job; records preserved.")
    print("\nOPEN QUESTIONS")
    questions = [(key, q) for key, q in (job.get("questions") or {}).items()
                 if isinstance(q, dict) and not q.get("answeredAt")]
    for key, question in questions:
        mid = question_mission(job, question)
        row = board.get(mid)
        live = (row is not None and row["kind"] == "live"
                and row["state"].get("stage") != "done")
        status = ("live" if live else "not live"
                  if row is not None else "run-wide" if mid == "-" else "no Mission record")
        print(f"  {text(question.get('id') or key)} - {text(mid)} - {status} - "
              f"{text(question.get('what') or '(no question text)')}")
    if not questions:
        print("  none")
    print("\nSOMEONE ELSE'S")
    foreign = [(mid, row) for mid, row in board.items()
               if row["kind"] == "live" and row["chunk"] is None]
    completed = sum(row["state"]["stage"] == "done" for _, row in foreign)
    for mid, row in foreign:
        state = row["state"]
        if not details and state["stage"] == "done":
            continue
        detail = text(re.sub(r"[ \t\r\n]+", " ",
                            f"stage={state['stage']}; {state.get('title') or '(no title recorded)'}"))
        print(f"  {text(mid)} - {detail if len(detail) <= 180 else detail[:177] + '...'}")
    if not details and completed:
        print(f"  {completed} completed foreign Mission{'s' if completed != 1 else ''}; no authority to alter them.")
    if not foreign:
        print("  none")
    print("\nSETTLED (retired)")
    retired = [(mid, row) for mid, row in board.items() if row["kind"] == "retired"]
    reasons = sum(row["reason"] != "(no reason recorded)" for _, row in retired)
    if not details:
        shape = ("all with a recorded reason" if reasons == len(retired) else
                 f"{reasons} with a recorded reason; {len(retired) - reasons} without one")
        print(f"  {len(retired)} retired; {shape}." if retired else "  0 retired.")
    else:
        for mid, row in retired:
            detail = row["reason"]
            if row["chunk"] is not None:
                detail = f"chunk={row['chunk']}; " + detail
            detail = text(re.sub(r"[ \t\r\n]+", " ", detail).strip(" "))
            print(f"  {text(mid)} - {detail if len(detail) <= 180 else detail[:177] + '...'}")
        if not retired:
            print("  none")
    print("\nORPHAN DRIVERS")
    orphans = [(mid, driver) for mid, driver in (job.get("drivers") or {}).items()
               if mid == "-" or not (root / "missions" / mid / "state.json").is_file()]
    if details:
        now = int(os.environ.get("LCARS_NOW", time.time()))
        for mid, driver in orphans:
            row = board.get(mid)
            disposition = "settled (retired)" if row and row["kind"] == "retired" else "no live Mission state"
            print(f"  {text(mid)} - {disposition}; "
                  f"pid={text(driver.get('pid') or 'none')}; "
                  f"{driver_exit(driver, now)}; record preserved.")
        if not orphans:
            print("  none")
    else:
        exits = sum(driver.get("exitedAt") is not None for _, driver in orphans)
        print(f"  {len(orphans)} orphan driver{'s' if len(orphans) != 1 else ''}; "
              f"{exits} recorded exit{'s' if exits != 1 else ''}; history preserved.")
    print("\nORPHAN BRANCHES")
    git = os.environ.get("LCARS_GIT_BIN") or "git"
    branches = subprocess.run(
        [git, "-C", str(cwd), "for-each-ref", "--format=%(refname:short)", "refs/heads"],
        check=True, capture_output=True, text=True).stdout.splitlines()
    live_branches = {row["state"].get("branch") or "lcars/" + mid
                     for mid, row in board.items() if row["kind"] == "live"}
    recorded_branches = {row["state"].get("branch") for row in board.values()}
    recorded_branches.update(driver.get("branch") for driver in
                             (job.get("drivers") or {}).values())
    orphan_branches = [branch for branch in branches
                       if (branch.startswith("lcars/") or branch in recorded_branches)
                       and branch not in live_branches]
    if details:
        for branch in orphan_branches:
            count = subprocess.run([git, "-C", str(cwd), "rev-list", "--count", branch, "--not", "main"],
                                   capture_output=True, text=True)
            ahead = f"{count.stdout.strip()} commits not on main" if count.returncode == 0 else "distance from main unknown"
            print(f"  {text(branch)} - no live Mission; {ahead}; branch preserved.")
        if not orphan_branches:
            print("  none found in local git refs")
    else:
        print(f"  {len(orphan_branches)} orphan branch{'es' if len(orphan_branches) != 1 else ''} "
              "in local git refs; preserved, not adopted.")


if __name__ == "__main__":
    try:
        root, cwd = Path(sys.argv[1]), Path(sys.argv[2])
        if sys.argv[3:] == ["obsolete-questions"]:
            obsolete_questions(root)
        elif len(sys.argv) == 5 and sys.argv[3] in ("members", "landing"):
            membership_rows(root, sys.argv[4], landing=sys.argv[3] == "landing")
        elif sys.argv[3:] in ([], ["--details"]):
            survey(root, cwd, details=bool(sys.argv[3:]))
        else:
            raise ValueError("use survey [--details]")
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print(f"lcars ech: survey: {error}", file=sys.stderr)
        sys.exit(1)
