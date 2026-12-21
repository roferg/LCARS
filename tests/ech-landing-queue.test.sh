source "$(dirname "${BASH_SOURCE[0]}")/lib/clock-sandbox.sh" || exit 1
set -uo pipefail

# Run from the repository root; all fixtures and dependencies stay under .s402.
python3 - <<'PY'
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

root = Path(".s402") / ("landing-rig-%s" % os.getpid())
root.mkdir()
passed = failed = 0
try:
    home = root / "home"
    stubs = root / "stubs"
    repo = root / "repo"
    missions = repo / ".git/lcars/missions"
    for directory in (home, stubs, missions, root / "tmp"):
        directory.mkdir(parents=True, exist_ok=True)
    calls = root / "forbidden.log"
    calls.write_text("")
    blocked = stubs / "blocked"
    blocked.write_text('printf "%s\\n" "$0 $*" >> "$FORBIDDEN_LOG"\nexit 97\n')
    blocked.chmod(0o755)
    for name in ("claude", "copilot", "gh", "curl", "wget", "git", "crontab",
                 "ssh", "npm", "npx"):
        (stubs / name).symlink_to("blocked")
    clock = stubs / "date"
    clock.write_text('if [ "$1" = +%s ]; then echo 1800000000; else exit 97; fi\n')
    clock.chmod(0o755)
    env = dict(os.environ)
    for key in tuple(env):
        if key.startswith("LCARS_"):
            del env[key]
    env.update(
        HOME=str(home), TMPDIR=str(root / "tmp"),
        XDG_CONFIG_HOME=str(home / "config"),
        PATH=str(stubs) + os.pathsep + env["PATH"],
        FORBIDDEN_LOG=str(calls), LCARS_ECH_CWD=str(repo),
        LCARS_SELF_CMD="lcars-ech", LCARS_GIT_BIN=str(stubs / "git"),
        LCARS_GH_BIN=str(stubs / "gh"), LCARS_WORKER_BIN=str(blocked),
        LCARS_COPILOT_BIN=str(stubs / "copilot"),
        LCARS_CLAUDE_BIN=str(stubs / "claude"),
        LCARS_VERSION_STAMP=str(home / "version"),
        LCARS_SKILLS_DEST=str(home / "skills"),
        LCARS_COPILOT_PLUGINS_DIR=str(home / "plugins"),
        LCARS_AGENTS_DEST=str(home / "agents"),
        LCARS_BIN_DEST=str(home / "bin"),
        LCARS_CRONTAB_BIN=str(stubs / "crontab"),
    )
    for key in ("RUN", "APPROVE", "XO", "RESPOND", "LOG", "FILE", "RESOLVE_LOGS"):
        env["LCARS_%s_SCRIPT" % key] = str(blocked)
    env["LCARS_NOTIFY"] = str(blocked)
    (repo / ".git/lcars/config.json").write_text('{"engine":"copilot"}')
    job = {
        "engine": "copilot", "scope": ["C01b", "C06"],
        "missions": {"C01b": {"id": "m-parent"}, "C06": {"id": "m-import"}},
        "drivers": {}, "questions": {}, "captainOnlySteps": [],
        "chunking": {"decision": "single"},
    }
    ap = repo / ".git/lcars/autopilot.json"
    ap.write_text(json.dumps(job))

    def mission(mid, stage):
        directory = missions / mid
        directory.mkdir(exist_ok=True)
        (directory / "state.json").write_text(json.dumps({"id": mid, "stage": stage}))
        return directory

    def run(verb):
        result = subprocess.run(
            ["bash", "skills/lcars-eeh/ech.sh", verb], env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, timeout=30,
        )
        print("COMMAND: bash skills/lcars-eeh/ech.sh %s\nEXIT: %s\n%s" %
              (verb, result.returncode, result.stdout), end="")
        return result.returncode, result.stdout

    def check(label, condition):
        global passed, failed
        if condition:
            passed += 1
            print("PASS " + label)
        else:
            failed += 1
            print("FAIL " + label)

    mission("m-parent", "verify")
    mission("m-import", "verify")
    rc, output = run("landing")
    check("two Verify missions raise attention exit 2", rc == 2)
    for mid, chunk in (("m-parent", "C01b"), ("m-import", "C06")):
        lines = [line for line in output.splitlines() if mid in line]
        check("%s names chunk, stage and exact land command on one line" % mid,
              any(chunk in line and "verify" in line and
                  "lcars-ech land " + mid in line for line in lines))
    rc, output = run("status")
    check("status reports two items beside parallel slots",
          "parallel slots in use: 0/2\n  landing queue: 2 waiting on you" in output)

    mission("m-parent", "done")
    mission("m-import", "implement")
    rc, output = run("landing")
    check("missions outside the gate produce exit 0 and EMPTY",
          rc == 0 and "EMPTY" in output and "land m-" not in output)
    rc, output = run("status")
    check("status reports an empty queue", "landing queue: empty" in output)

    shutil.rmtree(missions / "m-parent")
    shutil.rmtree(missions / "m-import")
    job["missions"] = {}
    ap.write_text(json.dumps(job))
    rc, output = run("landing")
    check("no missions is explicitly EMPTY, not PASS by absence",
          rc == 0 and "EMPTY" in output and "no missions at all" in output.lower()
          and "PASS" not in output)

    job["scope"] = ["C01b"]
    job["missions"] = {"C01b": {"id": "m-parent"}}
    ap.write_text(json.dumps(job))
    for stage in ("align", "research", "validate", "plan", "plan-review",
                  "schedule", "implement", "verify", "done"):
        mission("m-parent", stage)
        rc, landing = run("landing")
        _, status = run("status")
        scope_line = next(line for line in status.splitlines()
                          if "C01b" in line and "gate=" in line)
        at_hologram_gate = "gate=%s" % stage in scope_line
        check("%s landing and status gate classification agree" % stage,
              (rc == 2) == at_hologram_gate and
              ("landing queue: 1 waiting on you" in status) == at_hologram_gate)

    mission("m-parent", "verify")
    child = mission("m-bug", "verify")
    (child / "state.json").write_text(json.dumps({
        "id": "m-bug", "type": "bug", "parentMission": "m-parent", "stage": "verify",
    }))
    grandchild = mission("m-nested-bug", "verify")
    (grandchild / "state.json").write_text(json.dumps({
        "id": "m-nested-bug", "type": "bug", "parentMission": "m-bug", "stage": "verify",
    }))
    mission("m-driven", "verify")
    mission("m-unrelated", "verify")
    job["drivers"] = {"m-driven": {"exitedAt": 1799999880},
                      "m-parent": {"exitedAt": 1799999940}}
    ap.write_text(json.dumps(job))
    rc, output = run("landing")
    job_section = output.split("also stranded in this repository", 1)[0]
    for mid in ("m-parent", "m-bug", "m-nested-bug"):
        check("current job includes %s exactly once" % mid,
              rc == 2 and sum("lcars-ech land %s`" % mid in line
                              for line in job_section.splitlines()) == 1)
    check("driver-only history does not adopt a Mission into this job",
          "m-driven" not in job_section and "lcars-ech land m-driven`" in output)
    check("unrelated mission is named outside this job's queue",
          "m-unrelated" in output and
          "also stranded in this repository — NOT this job's missions" in output and
          "m-unrelated" not in output.split("also stranded in this repository", 1)[0])
    rc, output = run("status")
    check("status counts scoped logged descendants but not driver-only history",
          "landing queue: 3 waiting on you" in output)

    saved_states = {mid: (missions / mid / "state.json").read_text()
                    for mid in ("m-parent", "m-bug", "m-nested-bug", "m-driven")}
    for mid in ("m-parent", "m-bug", "m-nested-bug", "m-driven", "m-unrelated"):
        mission(mid, "done")
    carried = mission("m-carried", "verify")
    carried_bug = mission("m-carried-bug", "verify")
    (carried_bug / "state.json").write_text(json.dumps({
        "id": "m-carried-bug", "type": "bug",
        "parentMission": "m-carried", "stage": "verify",
    }))
    (carried / "events.jsonl").write_text('{"ts":1799992800}\n')
    before_job = ap.read_text()
    rc, output = run("landing")
    job_section, outside_section = output.split(
        "also stranded in this repository — NOT this job's missions", 1)
    check("foreign-only stranded missions are reported without blocking this job",
          rc == 0 and "landing queue: EMPTY" in job_section)
    for mid in ("m-carried", "m-carried-bug"):
        check("%s is named only in the not-this-job section" % mid,
              mid not in job_section and
              sum("lcars-ech land %s`" % mid in line
                  for line in outside_section.splitlines()) == 1 and
              any("stage=verify" in line and "lcars-ech land %s`" % mid in line
                  for line in outside_section.splitlines()))
    check("repository alarm states these are not this job's work",
          "not this job's work" in outside_section and
          "does not grant ownership or landing authority" in outside_section)
    check("carried mission silence uses its recorded event",
          any("silent=7200s" in line and "lcars-ech land m-carried`" in line
              for line in outside_section.splitlines()))
    check("repository-wide alarm leaves the job membership unchanged",
          ap.read_text() == before_job)
    job["missions"] = {}
    job["drivers"] = {}
    ap.write_text(json.dumps(job))
    rc, output = run("landing")
    check("empty job membership cannot hide carried missions",
          rc == 0 and "this job has no missions at all" in output and
          "lcars-ech land m-carried`" in output and
          "lcars-ech land m-carried-bug`" in output)
    for mid in ("m-carried", "m-carried-bug"):
        mission(mid, "done")
    rc, output = run("landing")
    check("both sections empty return exit 0 without naming a landing",
          rc == 0 and "NOT this job's missions" in output and
          "lcars-ech land " not in output)
    job["missions"] = {"C01b": {"id": "m-parent"}}
    job["drivers"] = {"m-driven": {"exitedAt": 1799999880}, "m-parent": {}}
    ap.write_text(json.dumps(job))
    for mid, state in saved_states.items():
        (missions / mid / "state.json").write_text(state)

    events = missions / "m-parent/events.jsonl"
    events.write_text(
        '{"ts":1799992800,"type":"stage_done","stage":"verify"}\n'
        '{"ts":1799996400,"type":"stage_done","stage":"verify"}\n'
        '{"ts":1799994600,"type":"older_event"}\n'
        'truncated trailing event\n')
    job["drivers"]["m-parent"] = {}
    ap.write_text(json.dumps(job))
    (grandchild / "events.jsonl").write_text('{"ts":1800000060}\n')
    rc, output = run("landing")
    lines = {mid: next(line for line in output.splitlines()
                       if "lcars-ech land %s`" % mid in line)
             for mid in ("m-parent", "m-driven", "m-bug", "m-nested-bug")}
    check("silence age uses newest recorded event, not fresh file mtime",
          "silent=3600s" in lines["m-parent"])
    check("driver exit is recorded activity when events are absent",
          "silent=120s" in lines["m-driven"])
    check("missing activity is unknown, not fabricated zero age",
          "silent=unknown (no recorded activity)" in lines["m-bug"])
    check("future activity is untimeable rather than fresh",
          "silent=unknown (recorded activity is in the future)" in lines["m-nested-bug"])
    job["drivers"]["m-parent"]["exitedAt"] = 1799999940
    ap.write_text(json.dumps(job))
    rc, output = run("landing")
    check("newer recorded driver exit supersedes old event timestamps",
          any("silent=60s" in line and "lcars-ech land m-parent`" in line
              for line in output.splitlines()))
    for directory in missions.iterdir():
        shutil.rmtree(directory)
    job["missions"] = {"C01b": {"id": "m-parent"}}
    job["drivers"] = {}
    ap.write_text(json.dumps(job))
    for kind, content in (
        ("truncated", '{"stage":"verify"'), ("empty", ""), ("missing", None),
        ("no-stage", "{}"), ("null", "null"), ("list", "[]"),
        ("wrong-stage-type", '{"stage":["verify"]}'),
        ("empty-stage", '{"stage":""}'),
    ):
        for mid in ("m-parent", "m-foreign"):
            directory = mission(mid, "verify")
            state = directory / "state.json"
            if content is None:
                state.unlink()
            else:
                state.write_text(content)
            rc, output = run("landing")
            section = output.split("also stranded in this repository", 1)[
                0 if mid == "m-parent" else 1]
            check("%s %s state is named UNKNOWN and raises attention" % (mid, kind),
                  rc == 2 and any(mid in line and "UNKNOWN" in line
                                  for line in section.splitlines()))
            if mid == "m-foreign":
                check("%s foreign damage cannot hide healthy Verify work" % kind,
                      any("stage=verify" in line and "lcars-ech land m-parent`" in line
                          for line in output.splitlines()))
                shutil.rmtree(directory)
            else:
                mission("m-parent", "verify")
    shutil.rmtree(missions / "m-parent")
    rc, output = run("landing")
    check("job reference without a Mission directory is named UNKNOWN",
          rc == 2 and any("m-parent" in line and "UNKNOWN" in line
                          for line in output.splitlines()))
    contract = Path("skills/lcars-eeh/HOLOGRAM-COMMAND-MODE.md").read_text()
    verify_section = contract.split("\n## 6. The Verify gate", 1)[1].split("\n## ", 1)[0]
    words = " ".join(verify_section.split())
    check("completion and every hand-back require the landing alarm",
          "Before reporting completion or handing back for any reason" in words
          and "run `lcars-ech landing`" in words)
    check("attention exit requires clearing or named escalation with remedy",
          "exits 2" in words and "not done" in words and "clear each item" in words
          and "captain by name" in words and "reason and the clearing command" in words)
    check("completion contract states stranded-work cost",
          "looks like success in every record while shipping nothing" in words)
    check("completion rule reports foreign work without blocking or widening ownership",
          "this job's section" in words and "not this job's work" in words and
          "does not grant ownership or landing authority" in words and
          "does not block this job's landing" in words)
    check("no engine, network or external verb invoked", not calls.read_text())
finally:
    shutil.rmtree(root)
print("%s passed, %s failed" % (passed, failed))
sys.exit(1 if failed else 0)
PY
