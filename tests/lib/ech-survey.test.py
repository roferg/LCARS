"""S427: assess a messy board without inheriting somebody else's work."""
import hashlib
import json
import os
from pathlib import Path
import pty
import re
import runpy
import select
import shlex
import shutil
import subprocess
import tempfile
import time
import unittest
from clock_harness import guard_clock_suite as setUpModule


ROOT = Path(__file__).resolve().parents[2]
PRODUCT = Path(os.environ.get("LCARS_SURVEY_PRODUCT", ROOT))


class Survey(unittest.TestCase):
    engine_calls = 0
    model_calls = 0

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="s427-", dir=os.environ.get("TMPDIR"))
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.repo = self.home / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "s427@example.invalid")
        self.git("config", "user.name", "S427 proof")
        self.git("commit", "-qm", "base", "--allow-empty")
        self.lcars = self.repo / ".git/lcars"
        self.missions = self.lcars / "missions"
        self.missions.mkdir(parents=True)
        self.archive = self.lcars / "archived-missions"
        self.archive.mkdir()
        self.ap = self.lcars / "autopilot.json"
        self.job = {
            "startedAt": 1800000000, "engine": "copilot",
            "spec": "spec.md", "scope": ["current"],
            "workOrder": {
                "id": "s427-order", "schema": "lcars-work-order-v1",
                "merge_policy": "merge", "ceiling_policy": "park",
                "fields": {"slice": "Deliver the current startup assessment"},
            },
            "missions": {"current": {"id": "m-mine"}},
            "drivers": {}, "questions": {}, "pending": {},
            "chunking": {"decision": "single"}, "captainOnlySteps": [],
            "testCommand": "true", "launchDir": str(self.home / "launch"),
            "push": {"mode": "local-only"},
            "numberOne": {"choice": "off", "appliedAt": 1800000000},
        }
        self.save()
        (self.lcars / "config.json").write_text(json.dumps({
            "engine": "copilot", "testCommand": "true", "lcarsVersion": "2026.12.1",
        }))
        (self.repo / "spec.md").write_text("Deliver the current startup assessment.\n")
        (self.repo / "tests").mkdir()
        (self.repo / "tests/proof.test.py").write_text("assert True\n")
        self.mission("m-mine", "research")
        self.bins = self.home / "bin"
        self.bins.mkdir()
        self.calls = self.home / "forbidden.jsonl"
        for name in ("claude", "copilot", "gh", "curl", "wget", "crontab", "launchctl"):
            path = self.bins / name
            path.write_text(
                "#!/usr/bin/env python3\nimport json,os,sys\n"
                "with open(os.environ['S427_CALLS'],'a') as f:\n"
                " print(json.dumps(sys.argv),file=f)\n"
                "sys.exit(97)\n")
            path.chmod(0o755)
        self.noop = self.home / "noop.sh"
        self.noop.write_text("#!/usr/bin/env bash\nexit 0\n")
        self.noop.chmod(0o755)
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith("LCARS_")}
        self.env.update(
            HOME=str(self.home), PATH=str(self.bins) + os.pathsep + os.environ["PATH"],
            TMPDIR=str(self.home), LCARS_INSTALL_PREFIX=str(self.home / "install"),
            LCARS_VERSION_STAMP=str(self.home / "version-stamp"),
            LCARS_VERSION_CHECK="0", LCARS_ECH_CWD=str(self.repo),
            LCARS_SELF_CMD="lcars-ech", S427_CALLS=str(self.calls),
            LCARS_NOTIFY=str(self.noop), LCARS_XO_SCRIPT=str(self.noop),
            LCARS_ECH_QUIET="1", LCARS_OWNER_ENFORCE="0", LCARS_XO_ENFORCE="0",
        )
        self.addCleanup(self.check_calls)

    def check_calls(self):
        rows = [json.loads(line) for line in self.calls.read_text().splitlines()
                ] if self.calls.exists() else []
        engine = [row for row in rows if Path(row[0]).name in ("claude", "copilot")]
        Survey.engine_calls += len(engine)
        Survey.model_calls += sum("--model" in row for row in engine)
        self.assertEqual(rows, [], "unexpected external operation")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.repo), *args], text=True,
            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=10).strip()

    def save(self):
        self.ap.write_text(json.dumps(self.job, indent=2) + "\n")

    def mission(self, mid, stage, *, retired=False, **state):
        directory = (self.archive if retired else self.missions) / mid
        directory.mkdir(exist_ok=True)
        (directory / "state.json").write_text(json.dumps(
            {"id": mid, "title": mid + " title", "stage": stage,
             "branch": "lcars/" + mid, **state}, indent=2))
        if retired:
            (directory / "retirement.json").write_text(json.dumps(
                {"reason": "Captain retired " + mid, "retiredAt": 1799990000}))
        return directory

    def command(self, *args, **env):
        return subprocess.run(
            ["bash", str(PRODUCT / "skills/lcars-eeh/ech.sh"), *args],
            cwd=self.repo, env=self.env | env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=30)

    def printed_command(self, command):
        launcher = self.bins / "lcars-ech"
        launcher.write_text(
            "#!/usr/bin/env bash\nexec bash "
            + shlex.quote(str(PRODUCT / "skills/lcars-eeh/ech.sh")) + ' "$@"\n')
        launcher.chmod(0o755)
        return subprocess.run(
            shlex.split(command), cwd=self.repo, env=self.env,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)

    def drifting_source(self):
        (self.repo / "VERSION").write_text("2026.12.1\n")
        self.git("add", "VERSION")
        self.git("commit", "-qm", "versioned source")
        (self.repo / "drift").write_text("unversioned change\n")
        self.git("add", "drift")
        self.git("commit", "-qm", "unversioned source")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")
        stamp = self.home / "version-stamp"
        stamp.write_text("1800000000\n2026.12.1\n")
        return {
            "LCARS_VERSION_CHECK": "1", "LCARS_REPO": str(self.repo),
            "LCARS_VERSION": "2026.12.1", "LCARS_VERSION_CWD": str(self.repo),
            "LCARS_VERSION_STAMP": str(stamp), "LCARS_NOW_EPOCH": "1800000001",
            "LCARS_SESSION_ID": "s427-conversation",
        }

    def fingerprint(self):
        return {str(path.relative_to(self.lcars)): hashlib.sha256(path.read_bytes()).hexdigest()
                for directory in (self.missions, self.archive)
                for path in directory.rglob("*") if path.is_file()}

    def section(self, text, heading):
        return text.split(heading + "\n", 1)[1].split("\n\n", 1)[0]

    def test_survey_groups_every_mission_and_states_a_bounded_plan(self):
        self.mission("m-foreign", "verify")
        self.mission("m-child", "implement", parentMission="m-mine")
        self.mission("m-retired", "verify", retired=True)
        broken = self.mission("m-broken", "research")
        (broken / "state.json").write_text('{"stage":')
        self.job["questions"] = {
            "q1": {"id": "q1", "mission": "m-foreign", "what": "Choose foreign scope",
                   "raisedAt": 1800000001},
            "q2": {"id": "q2", "mission": "m-retired", "what": "Historical decision",
                   "raisedAt": 1800000002},
        }
        self.save()
        before = self.fingerprint()
        result = self.command("survey", "--details")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Deliver the current startup assessment", result.stdout)
        self.assertIn("m-mine", self.section(result.stdout, "MINE"))
        self.assertIn("m-child", self.section(result.stdout, "MINE"))
        self.assertIn("m-foreign", self.section(result.stdout, "SOMEONE ELSE'S"))
        self.assertIn("m-retired", self.section(result.stdout, "SETTLED (retired)"))
        self.assertIn("Captain retired m-retired", result.stdout)
        self.assertIn("m-broken", self.section(result.stdout, "BROKEN"))
        self.assertIn("state.json", self.section(result.stdout, "BROKEN"))
        self.assertRegex(result.stdout, r"q1.*m-foreign.*live.*Choose foreign scope")
        self.assertRegex(result.stdout, r"q2.*m-retired.*not live.*Historical decision")
        plan = self.section(result.stdout, "PLAN")
        self.assertIn("1.", plan)
        self.assertIn("2.", plan)
        self.assertIn("leaving alone", plan)
        self.assertIn("no authority", plan)
        self.assertIn("one", plan.lower())
        self.assertEqual(self.fingerprint(), before, "survey must not mutate any Mission")

    def test_survey_57_retirements_are_settled_but_an_unmarked_archive_is_broken(self):
        source = os.environ.get("LCARS_SURVEY_BOARD")
        if source:
            for directory in (Path(source) / "archived-missions").iterdir():
                shutil.copytree(directory, self.archive / directory.name)
        else:
            for index in range(57):
                self.mission(f"m-retired-{index:02}", "verify", retired=True)
        retired = sorted(path.parent.name for path in self.archive.glob("*/retirement.json"))
        self.assertEqual(len(retired), 57)
        missing_marker = self.archive / "m-disappeared"
        missing_marker.mkdir()
        (missing_marker / "state.json").write_text('{"stage":"done"}')
        self.job["missions"].update({mid: {"id": mid} for mid in retired})
        self.job["scope"].extend(retired)
        self.save()
        before = self.fingerprint()
        result = self.command("survey", "--details")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        settled = self.section(result.stdout, "SETTLED (retired)")
        for mid in retired:
            with self.subTest(mission=mid):
                self.assertEqual(sum(line.startswith("  " + mid + " ")
                                     for line in settled.splitlines()), 1)
        broken = self.section(result.stdout, "BROKEN")
        self.assertIn("m-disappeared", broken)
        self.assertIn("no retirement.json", broken)
        self.assertNotIn("m-disappeared", settled)
        self.assertEqual(self.fingerprint(), before)

    def test_survey_plan_keeps_live_owned_descendants_after_the_parent_is_settled(self):
        self.mission("m-mine", "done")
        self.mission("m-child", "verify", parentMission="m-mine", type="bug")
        self.job["scope"].append("future")
        self.save()
        result = self.command("survey")
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = self.section(result.stdout, "PLAN")
        self.assertIn("current (m-child, verify)", plan)
        self.assertLess(plan.index("m-child"), plan.index("future (unfiled)"))
        self.assertNotIn("current (m-mine", plan)
        self.mission("m-mine", "done", retired=True)
        shutil.rmtree(self.missions / "m-mine")
        result = self.command("survey")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("current (m-child, verify)", self.section(result.stdout, "PLAN"))

    def test_snapshot_measures_fifteen_retired_references_and_a_broken_scoped_archive(self):
        for index in range(16):
            mid = f"m-retired-{index:02}"
            directory = self.mission(mid, "verify", retired=True)
            self.job["scope"].append(mid)
            self.job["missions"][mid] = {"id": mid}
        broken = "m-retired-15"
        (directory / "retirement.json").unlink()
        self.save()
        before = self.fingerprint()
        observer = runpy.run_path(str(PRODUCT / "skills/lcars-eeh/watch-progress.py"))
        measured = observer["snapshot"](self.lcars)
        self.assertEqual(set(measured), {"m-mine", broken})
        self.assertEqual(measured[broken]["stage"], "UNKNOWN")
        self.assertIn("BROKEN", measured[broken]["gate"])
        self.assertIn("archived with no retirement.json", measured[broken]["gate"])
        self.assertEqual(self.fingerprint(), before)

    def test_broken_scoped_archive_is_reported_by_survey_beat_and_supervisor_status(self):
        broken = self.mission("m-broken", "verify", retired=True)
        (broken / "retirement.json").unlink()
        self.job["scope"].append("broken")
        self.job["missions"]["broken"] = {"id": "m-broken"}
        self.save()
        before = self.fingerprint()
        survey = self.command("survey")
        self.assertEqual(survey.returncode, 0, survey.stderr)
        self.assertIn("m-broken", self.section(survey.stdout, "BROKEN"))
        self.assertIn("no retirement.json", self.section(survey.stdout, "BROKEN"))
        self.assertNotIn("m-broken", self.section(survey.stdout, "SETTLED (retired)"))
        beat = subprocess.run(
            ["python3", str(PRODUCT / "skills/lcars-eeh/progress-beat.py"),
             "tick", str(self.lcars), "1800007201", ""],
            env=self.env, stdin=subprocess.DEVNULL, capture_output=True,
            text=True, timeout=10)
        self.assertEqual(beat.returncode, 0, beat.stderr)
        self.assertIn("m-broken", beat.stdout)
        self.assertIn("no retirement.json", beat.stdout)
        status = self.command("supervise", "status")
        self.assertEqual(status.returncode, 1, status.stdout + status.stderr)
        self.assertIn("DOWN / NOT RESPONSIVE", status.stdout)
        self.assertIn("BROKEN", status.stdout)
        self.assertIn("m-broken", status.stdout)
        self.assertIn("no retirement.json", status.stdout)
        self.assertEqual(self.fingerprint(), before)

    def test_record_and_answered_can_repair_a_broken_scoped_reference_with_supervision_armed(self):
        broken = self.mission("m-broken", "verify", retired=True)
        (broken / "retirement.json").unlink()
        self.job["scope"].append("broken")
        self.job["missions"]["broken"] = {"id": "m-broken"}
        self.job["questions"]["q1"] = {
            "id": "q1", "mission": "m-broken", "what": "Replace this broken binding",
            "raisedAt": 1800000001,
        }
        self.save()
        (self.lcars / "top-ech.json").write_text('{"at":1,"command":"stalled"}')
        before = self.fingerprint()
        for args in (("record", "repairNote", "Captain authorized rebinding"),
                     ("answered", "q1", "Replace the broken binding"),
                     ("next", "--all"), ("policy", "--table")):
            with self.subTest(command=args[0]):
                result = self.command(*args)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(json.loads((self.lcars / "top-ech.json").read_text())["command"],
                                 args[0])
        for args in (("drive", "no-such-mission"),
                     ("delegate", "close", "no-such-seat"),
                     ("tier", "--invalid"),
                     ("exec", "no-such-skill/no-script.sh"),
                     ("land", "no-such-mission"),
                     ("live-check", "no-such-mission", "--type", "cli")):
            with self.subTest(command=args[0]):
                result = self.command(*args)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertNotIn("could not record top-ECH activity", result.stderr)
                self.assertEqual(json.loads((self.lcars / "top-ech.json").read_text())["command"],
                                 args[0])
        job = json.loads(self.ap.read_text())
        self.assertEqual(job["repairNote"], "Captain authorized rebinding")
        self.assertEqual(job["questions"]["q1"]["answer"], "Replace the broken binding")
        self.assertEqual(self.fingerprint(), before)

    def test_broken_unscoped_reference_is_a_finding_without_granting_ownership(self):
        broken = self.mission("m-old-broken", "verify", retired=True)
        (broken / "retirement.json").unlink()
        self.job["missions"]["old-job"] = {"id": "m-old-broken"}
        self.save()
        observer = runpy.run_path(str(PRODUCT / "skills/lcars-eeh/watch-progress.py"))
        self.assertEqual(set(observer["snapshot"](self.lcars)), {"m-mine"})
        beat = subprocess.run(
            ["python3", str(PRODUCT / "skills/lcars-eeh/progress-beat.py"),
             "tick", str(self.lcars), "1800007201", ""],
            env=self.env, stdin=subprocess.DEVNULL, capture_output=True,
            text=True, timeout=10)
        self.assertEqual(beat.returncode, 0, beat.stderr)
        for text in (beat.stdout, self.command("supervise", "status").stdout):
            with self.subTest(output=text):
                self.assertIn("BROKEN", text)
                self.assertIn("m-old-broken", text)
                self.assertIn("no retirement.json", text)
        self.assertIn("no authority", beat.stdout)

    def test_retirement_recovery_keeps_record_next_land_policy_and_supervision_working(self):
        self.mission("m-old", "research")
        self.job["scope"].append("old")
        self.job["missions"]["old"] = {"id": "m-old"}
        self.job["drivers"]["m-old"] = {"exitedAt": 1}
        self.job["delegates"] = {"d1": {"mission": "m-old", "status": "done"}}
        self.job["liveChecks"] = {"m-old": {"verdict": "pass"}}
        self.job["workOrder"]["merge_policy"] = "wait"
        self.save()
        (self.lcars / "top-ech.json").write_text('{"at":1,"command":"stalled"}')
        refused = self.command("retire", "m-old", "--reason", "Work is settled")
        self.assertNotEqual(refused.returncode, 0, refused.stdout + refused.stderr)
        commands = [shlex.split(line.strip())[1:] for line in refused.stderr.splitlines()
                    if line.strip().startswith("lcars-ech record ")]
        self.assertEqual(len(commands), 4, refused.stdout + refused.stderr)
        for args in commands:
            result = self.command(*args)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        retired = self.command("retire", "m-old", "--reason", "Work is settled")
        self.assertEqual(retired.returncode, 0, retired.stdout + retired.stderr)
        archived = {key: value for key, value in self.fingerprint().items()
                    if key.startswith("archived-missions/")}
        for args, code, message in (
            (("record", "repairNote", "Bindings cleared"), 0, "recorded repairNote"),
            (("next", "--all"), 0, "NEXT"),
            (("land", "m-mine"), 10, "STOP: no merge attempted"),
            (("policy", "--table"), 0, "merge"),
            (("supervise", "--self-check"), 0, "foreground self-check passed"),
            (("supervise", "status"), 1, "DOWN / NOT RESPONSIVE"),
        ):
            with self.subTest(command=args):
                result = self.command(*args)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertIn(message, result.stdout + result.stderr)
        self.assertEqual({key: value for key, value in self.fingerprint().items()
                          if key.startswith("archived-missions/")}, archived)

    def test_next_offers_exactly_the_survey_owned_set_under_retired_scoped_parents(self):
        shutil.rmtree(self.missions / "m-mine")
        self.mission("m-mine", "verify", retired=True)
        self.mission("m-second-parent", "verify", retired=True)
        self.job["scope"] = ["current", "second", "future"]
        self.job["missions"]["second"] = {"id": "m-second-parent"}
        expected = {"m-owned-019", "m-owned-025", "m-owned-033", "m-owned-034"}
        for mid, parent, stage in (
            ("m-owned-019", "m-mine", "implement"),
            ("m-owned-025", "m-mine", "align"),
            ("m-owned-033", "m-second-parent", "align"),
            ("m-owned-034", "m-second-parent", "align"),
        ):
            self.mission(mid, stage, parentMission=parent, type="bug")
        self.mission("m-foreign-parent", "verify", retired=True)
        self.mission("m-foreign-child", "implement", parentMission="m-foreign-parent")
        self.job["missions"]["previous-job"] = {"id": "m-foreign-parent"}
        self.job["drivers"]["m-foreign-child"] = {"exitedAt": 1799999900}
        self.save()
        before = self.fingerprint()
        survey = self.command("survey")
        self.assertEqual(survey.returncode, 0, survey.stdout + survey.stderr)
        mine = set(re.findall(r"^  (\S+) - ", self.section(survey.stdout, "MINE"), re.M))
        self.assertEqual(mine, expected)
        result = self.command("next", "--all")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        offered = set(re.findall(r"^  \d+\. (?:drive|verify-gate) (\S+)", result.stdout, re.M))
        self.assertEqual(offered, mine, result.stdout)
        self.assertIn("file future", result.stdout)
        self.assertNotIn("m-foreign-child", self.section(survey.stdout, "MINE"))
        self.assertNotIn("m-foreign-child", result.stdout)
        self.assertEqual(self.fingerprint(), before)

    def test_survey_briefs_before_bulk_history_and_names_the_full_detail_route(self):
        for index in range(57):
            self.mission(f"m-retired-{index:02}", "verify", retired=True)
        for index in range(81):
            self.mission(f"m-foreign-done-{index:02}", "done")
        for index in range(14):
            self.job["drivers"][f"m-orphan-{index:02}"] = {"exitedAt": 1799938800}
        broken = self.mission("m-broken", "research")
        (broken / "state.json").write_text('{"stage":')
        self.job["questions"]["q1"] = {
            "id": "q1", "mission": "m-mine", "what": "Choose the current scope",
        }
        self.save()
        before = self.fingerprint()
        result = self.command("survey", LCARS_NOW="1800000000")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        lines = result.stdout.splitlines()
        self.assertLess(lines.index("PLAN"), 40)
        self.assertLess(len(lines), 65, result.stdout)
        self.assertLess(len(result.stdout), 10000)
        self.assertIn("81 completed", result.stdout)
        self.assertIn("57 retired; all with a recorded reason", result.stdout)
        self.assertIn("14 orphan drivers", result.stdout)
        self.assertIn("14 recorded exits", result.stdout)
        self.assertIn("lcars-ech survey --details", result.stdout)
        for heading, mid in (("MINE", "m-mine"), ("BROKEN", "m-broken"),
                             ("OPEN QUESTIONS", "q1")):
            self.assertIn(mid, self.section(result.stdout, heading))
            self.assertLess(result.stdout.index(heading + "\n"),
                            result.stdout.index("SETTLED (retired)\n"))
        for suppressed in ("m-foreign-done-", "m-retired-", "m-orphan-"):
            self.assertNotIn(suppressed, result.stdout)
        self.assertNotRegex(result.stdout, r"\b\d{10,}\b")
        details = self.command("survey", "--details", LCARS_NOW="1800000000")
        self.assertEqual(details.returncode, 0, details.stdout + details.stderr)
        for mid in ("m-foreign-done-80", "m-retired-56", "m-orphan-13"):
            self.assertIn(mid, details.stdout)
        self.assertIn("17 h ago", details.stdout)
        self.assertNotIn("exitedAt=", details.stdout)
        self.assertNotRegex(details.stdout, r"\b\d{10,}\b")
        self.assertEqual(self.fingerprint(), before)

    def test_survey_question_liveness_uses_the_recorded_milestone_mission(self):
        self.job["questions"]["q1"] = {
            "id": "q1", "mission": "current", "what": "Choose a layout", "raisedAt": 1,
        }
        self.save()
        result = self.command("survey")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("q1 - m-mine - live - Choose a layout",
                      self.section(result.stdout, "OPEN QUESTIONS"))

    def test_survey_excerpts_long_recorded_narratives_without_changing_them(self):
        self.mission("m-mine", "research", title="Long title " + "x" * 1000)
        retired = self.mission("m-retired", "verify", retired=True)
        (retired / "retirement.json").write_text(json.dumps({
            "reason": "Delivered in full. " + "Evidence " * 200,
        }))
        before = self.fingerprint()
        result = self.command("survey", "--details")
        self.assertEqual(result.returncode, 0, result.stderr)
        for heading in ("MINE", "SETTLED (retired)"):
            row = self.section(result.stdout, heading)
            self.assertLess(len(row), 260)
            self.assertIn("...", row)
        self.assertIn("Long title", result.stdout)
        self.assertIn("Delivered in full", result.stdout)
        self.assertIn("excerpts", result.stdout)
        self.assertEqual(self.fingerprint(), before)

    def test_survey_renders_multiline_reasons_and_titles_as_readable_prose(self):
        self.mission("m-mine", "research",
                     title="Long title\n\nwith\tspaces\r\n" + "x" * 300)
        retired = self.mission("m-retired", "verify", retired=True)
        (retired / "retirement.json").write_text(json.dumps({
            "reason": "Delivered in full.\n\nEvidence\tis recorded.\r\nNo work remains.",
        }))
        before = self.fingerprint()
        result = self.command("survey", "--details")
        self.assertEqual(result.returncode, 0, result.stderr)
        for heading, prose in (
            ("MINE", "Long title with spaces " + "x" * 20),
            ("SETTLED (retired)", "Delivered in full. Evidence is recorded. No work remains."),
        ):
            with self.subTest(heading=heading):
                self.assertIn(prose, self.section(result.stdout, heading))
        for escaped in (r"\x0a", r"\x09", r"\x0d"):
            self.assertNotIn(escaped, result.stdout)
        self.assertEqual(self.fingerprint(), before)

    def test_survey_still_escapes_terminal_controls_in_titles_and_reasons(self):
        narrative = "Evidence\x07 is \x1b[31mred\x1b[0m; control=\x1c\x85."
        self.mission("m-mine", "research", title=narrative)
        retired = self.mission("m-retired", "verify", retired=True)
        (retired / "retirement.json").write_text(json.dumps({"reason": narrative}))
        result = self.command("survey", "--details")
        self.assertEqual(result.returncode, 0, result.stderr)
        for heading in ("MINE", "SETTLED (retired)"):
            with self.subTest(heading=heading):
                row = self.section(result.stdout, heading)
                self.assertIn(r"Evidence\x07 is \x1b[31mred\x1b[0m; control=\x1c\x85.",
                              row)
        for control in ("\x07", "\x1b", "\x1c", "\x85"):
            self.assertNotIn(control, result.stdout)

    def test_survey_prose_whitespace_preserves_headings_and_one_line_per_entry(self):
        self.mission("m-mine", "research", title="Current\n\nwork\tcontinues")
        self.mission("m-foreign", "verify", title="Other\ncaptain's\twork")
        for mid in ("m-retired-a", "m-retired-b"):
            retired = self.mission(mid, "verify", retired=True)
            (retired / "retirement.json").write_text(json.dumps({
                "reason": "Work landed.\n\nRecord\tsettled.",
            }))
        broken = self.mission("m-broken", "research")
        (broken / "state.json").write_text('{"stage":')
        result = self.command("survey", "--details")
        self.assertEqual(result.returncode, 0, result.stderr)
        headings = ("GLOBAL ASSESSMENT", "PLAN", "MINE", "BROKEN", "OPEN QUESTIONS",
                    "SOMEONE ELSE'S", "SETTLED (retired)", "ORPHAN DRIVERS",
                    "ORPHAN BRANCHES")
        self.assertEqual([line for line in result.stdout.splitlines()
                          if line and not line.startswith("  ") and line in headings],
                         list(headings))
        for heading, mids in (
            ("MINE", ["m-mine"]), ("SOMEONE ELSE'S", ["m-foreign"]),
            ("SETTLED (retired)", ["m-retired-a", "m-retired-b"]),
            ("BROKEN", ["m-broken"]),
        ):
            with self.subTest(heading=heading):
                rows = self.section(result.stdout, heading).splitlines()
                self.assertEqual(len(rows), len(mids))
                for row, mid in zip(rows, mids):
                    self.assertTrue(row.startswith(f"  {mid} - "), row)

    def test_landing_clear_job_is_zero_despite_foreign_work_but_own_gate_is_two(self):
        self.mission("m-mine", "done")
        self.mission("m-foreign", "verify")
        foreign_broken = self.mission("m-foreign-broken", "research")
        (foreign_broken / "state.json").write_text("truncated")
        before = self.fingerprint()
        clear = self.command("landing")
        self.assertEqual(clear.returncode, 0, clear.stdout + clear.stderr)
        mine, foreign = clear.stdout.split("also stranded in this repository", 1)
        self.assertIn("landing queue: EMPTY", mine)
        self.assertIn("m-foreign", foreign)
        self.assertIn("m-foreign-broken", foreign)
        self.assertIn("does not grant ownership or landing authority", foreign)
        self.mission("m-mine", "verify")
        own = self.command("landing")
        self.assertEqual(own.returncode, 2, own.stdout + own.stderr)
        self.assertIn("lcars-ech land m-mine", own.stdout.split(
            "also stranded in this repository", 1)[0])
        self.mission("m-mine", "done")
        self.assertEqual(self.fingerprint(), before)

    def test_landing_retired_scoped_missions_are_settled_not_unknown(self):
        self.mission("m-mine", "done")
        self.mission("m-retired", "verify", retired=True)
        self.job["scope"].append("retired")
        self.job["missions"]["retired"] = {"id": "m-retired"}
        self.job["drivers"]["m-retired"] = {"exitedAt": 1799999900}
        self.save()
        before = self.fingerprint()
        result = self.command("landing")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("UNKNOWN", result.stdout)
        self.assertNotIn("land m-retired", result.stdout)
        self.assertEqual(self.fingerprint(), before)

    def test_next_never_offers_to_drive_a_settled_scoped_archive(self):
        self.mission("m-mine", "done")
        self.mission("m-retired", "verify", retired=True)
        self.job["scope"].append("retired")
        self.job["missions"]["retired"] = {"id": "m-retired"}
        self.save()
        result = self.command("next", "--all")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("NEXT: drive m-retired", result.stdout)
        self.assertNotIn("m-retired is at", result.stdout)
        self.assertIn("NEXT: done", result.stdout)

    def test_survey_reports_recorded_orphan_branches_even_without_the_lcars_prefix(self):
        self.mission("m-retired", "verify", retired=True, branch="feature/retired-work")
        self.job["drivers"]["m-disappeared"] = {
            "exitedAt": 1799999900, "branch": "repair/historical-driver",
        }
        self.save()
        for branch in ("feature/retired-work", "repair/historical-driver", "captains-notes"):
            self.git("branch", branch)
        before = self.fingerprint()
        refs = self.git("for-each-ref", "--format=%(refname) %(objectname)", "refs/heads")
        result = self.command("survey", "--details")
        self.assertEqual(result.returncode, 0, result.stderr)
        branches = self.section(result.stdout, "ORPHAN BRANCHES")
        for branch in ("feature/retired-work", "repair/historical-driver"):
            self.assertIn(branch + " - no live Mission; 0 commits not on main", branches)
        self.assertNotIn("captains-notes", branches)
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(self.git("for-each-ref", "--format=%(refname) %(objectname)",
                                  "refs/heads"), refs)

    def test_landing_membership_matches_authority_for_old_parent_and_twelve_children(self):
        self.mission("m-mine", "done")
        self.mission("m-own-child", "verify", parentMission="m-mine", type="bug")
        self.mission("m-old-parent", "verify")
        self.job["missions"]["previous-job"] = {"id": "m-old-parent"}
        foreign = ["m-old-parent"]
        for index in range(12):
            mid = f"m-old-child-{index:02}"
            self.mission(mid, "verify", parentMission="m-old-parent", type="bug")
            self.job["drivers"][mid] = {"exitedAt": 1799999900}
            foreign.append(mid)
        self.save()
        result = self.command("landing")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        mine, outside = result.stdout.split("also stranded in this repository", 1)
        for mid in ("m-own-child", *foreign):
            with self.subTest(mission=mid):
                authority = subprocess.run(
                    ["python3", str(PRODUCT / "skills/lcars-eeh/work-order.py"),
                     "bind", str(self.missions / mid)],
                    env=self.env, capture_output=True, text=True, timeout=10)
                expected_owned = mid == "m-own-child"
                self.assertEqual(authority.returncode == 0, expected_owned,
                                 authority.stdout + authority.stderr)
                self.assertEqual(f"lcars-ech land {mid}`" in mine, expected_owned)
                self.assertEqual(f"lcars-ech land {mid}`" in outside, not expected_owned)
                if not expected_owned:
                    self.assertFalse((self.missions / mid / "work-order.json").exists())

    def test_progress_beat_excludes_foreign_stranded_work_the_captain_does_not_read(self):
        # S444 (original ruling, now reversed): the old single-tier beat said
        # this in a "WAITING ON" line inside its FINISHED/RUNNING/LEFT/
        # WAITING ON/NEXT BEAT block, and the three-tier redesign carried the
        # same guarantee into the Tier 2 card's BLOCKED line - a foreign
        # (not-this-job, chunk is None) Mission stranded at verify, named by
        # id, with a "not this job; no authority" note.
        #
        # S452 (2026-12-22): the captain reversed that ruling after this
        # exact shape measured real on the S449 capstone card - a red
        # BLOCKED line naming an id he has no authority over and cannot act
        # on. His standing instruction, given twice: he does not read other
        # jobs' state. So foreign stranded work now comes OUT of the beat
        # entirely - the BLOCKED line only ever names HIS OWN broken
        # records - while `lcars-ech survey` keeps reporting it (that is
        # survey's job, unchanged; see the SOMEONE ELSE'S assertion below).
        # The portfolio counts stay exactly as before (2 of 2, never
        # inflated by the foreign Mission) - that half of the original
        # guarantee did not change. A second, genuinely live owned Mission
        # keeps this run off the unrelated "no workers alive" alarm so the
        # card under test is the ordinary Tier 2 full card, not a NEEDS YOU
        # one (which never shows BLOCKED - a deliberate, separately-tested
        # S444 property).
        self.mission("m-mine", "done")
        self.mission("m-active", "implement")
        self.mission("m-foreign", "verify")
        self.job["scope"].append("active")
        self.job["missions"]["active"] = {"id": "m-active"}
        self.job["drivers"]["m-active"] = {"pid": os.getpid()}
        self.job["cadence"] = "10 minutes"
        self.job["report"] = {"destination": "off", "required": False}
        self.save()
        before = self.fingerprint()
        result = self.command("stalled", LCARS_NOW="1800000600")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("1 of 2 missions done", result.stdout)
        self.assertIn("1 running", result.stdout)
        self.assertIn("0 queued", result.stdout)
        self.assertNotIn("m-foreign", result.stdout)
        self.assertNotIn("not this job", result.stdout)
        self.assertNotIn("no authority", result.stdout)
        self.assertIn("  BLOCKED".ljust(12) + "none", result.stdout)
        self.assertEqual(self.fingerprint(), before)
        # survey's own job is unchanged: it still reports the foreign Mission.
        survey = self.command("survey")
        self.assertEqual(survey.returncode, 0, survey.stdout + survey.stderr)
        self.assertIn("m-foreign", self.section(survey.stdout, "SOMEONE ELSE'S"))

    def test_progress_beat_does_not_report_zero_work_when_an_owned_mission_is_broken(self):
        # S444: "LEFT: 1; next: m-mine." is gone with the old single-tier
        # format. The surviving guarantee - a broken OWNED Mission is never
        # silently dropped to zero outstanding work - is now the portfolio
        # "queued" count (still 1, not 0) plus the Tier 2 full card's BLOCKED
        # line naming the broken record and its reason. A second, genuinely
        # live owned Mission keeps this off the unrelated "no workers alive"
        # alarm for the same reason as above.
        (self.missions / "m-mine/state.json").write_text("{}")
        self.mission("m-active", "implement")
        self.job["scope"].append("active")
        self.job["missions"]["active"] = {"id": "m-active"}
        self.job["drivers"]["m-active"] = {"pid": os.getpid()}
        self.job["cadence"] = "10 minutes"
        self.job["report"] = {"destination": "off", "required": False}
        self.save()
        result = self.command("stalled", LCARS_NOW="1800000600")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("0 of 2 missions done", result.stdout)
        self.assertIn("1 running", result.stdout)
        self.assertIn("1 queued", result.stdout)
        self.assertRegex(result.stdout, r"BLOCKED.*m-mine.*unreadable")
        self.assertNotIn("0 of 2 missions done · 1 running · 0 queued", result.stdout)

    def test_preflight_accepts_affirmative_with_reasoning(self):
        first = self.command("preflight")
        self.assertEqual(first.returncode, 10, first.stdout + first.stderr)
        question = next(iter(json.loads(self.ap.read_text())["questions"].values()))
        answer = self.command("answered", question["id"],
                              "Yes - proceed, because this plan leaves other jobs alone.")
        self.assertEqual(answer.returncode, 0, answer.stdout + answer.stderr)
        result = self.command("preflight")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Assessment accepted", result.stdout)

    def test_preflight_open_stop_prints_an_executable_answer(self):
        first = self.command("preflight")
        self.assertEqual(first.returncode, 10, first.stdout + first.stderr)
        printed = re.search(r'record his answer with: (lcars-ech answered q\d+ "<what he said>")',
                            first.stdout)
        self.assertIsNotNone(printed, first.stdout)
        command = printed.group(1).replace("<what he said>", "yes")
        answered = self.printed_command(command)
        print(f"REMEDY EXECUTED: {command}; exit={answered.returncode}")
        self.assertEqual(answered.returncode, 0, answered.stdout + answered.stderr)
        resumed = self.command("preflight")
        self.assertEqual(resumed.returncode, 0, resumed.stdout + resumed.stderr)

    def test_preflight_rejects_words_that_only_start_with_yes_or_y(self):
        first = self.command("preflight")
        self.assertEqual(first.returncode, 10, first.stdout + first.stderr)
        question = next(iter(json.loads(self.ap.read_text())["questions"].values()))
        for answer in ("yesterday", "yesman", "no", "No - leave the run stopped."):
            with self.subTest(answer=answer):
                recorded = self.command("record", f"questions.{question['id']}.answer", answer)
                self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)
                # Close it once; later corrections must not reopen it.
                if answer == "yesterday":
                    closed = self.command("answered", question["id"], answer)
                    self.assertEqual(closed.returncode, 0, closed.stdout + closed.stderr)
                stopped = self.command("preflight")
                self.assertEqual(stopped.returncode, 10, stopped.stdout + stopped.stderr)
                self.assertIn("not a yes", stopped.stdout)
                self.assertNotIn("answered <id>", stopped.stdout)
                self.assertIn(f"lcars-ech record questions.{question['id']}.answer yes",
                              stopped.stdout)
                self.assertNotIn("Assessment accepted", stopped.stdout)

    def test_preflight_ambiguous_answer_prints_an_executable_correction(self):
        first = self.command("preflight")
        self.assertEqual(first.returncode, 10, first.stdout + first.stderr)
        question = next(iter(json.loads(self.ap.read_text())["questions"].values()))
        answered = self.command("answered", question["id"], "perhaps")
        self.assertEqual(answered.returncode, 0, answered.stdout + answered.stderr)
        stopped = self.command("preflight")
        self.assertEqual(stopped.returncode, 10, stopped.stdout + stopped.stderr)
        self.assertIn("not a yes", stopped.stdout)
        commands = re.findall(r"`(lcars-ech record questions\.[^`]+)`", stopped.stdout)
        self.assertEqual(commands, [f"lcars-ech record questions.{question['id']}.answer yes"],
                         stopped.stdout)
        command = commands[0]
        corrected = self.printed_command(command)
        print(f"REMEDY EXECUTED: {command}; exit={corrected.returncode}")
        self.assertEqual(corrected.returncode, 0, corrected.stdout + corrected.stderr)
        resumed = self.command("preflight")
        self.assertEqual(resumed.returncode, 0, resumed.stdout + resumed.stderr)
        saved = json.loads(self.ap.read_text())
        self.assertEqual(len(saved["questions"]), 1)
        self.assertTrue(saved["questions"][question["id"]]["answeredAt"])
        self.assertEqual(saved["questions"][question["id"]]["answer"], "yes")

    def test_closed_board_decision_has_a_documented_correction(self):
        first = self.command("preflight")
        self.assertEqual(first.returncode, 10, first.stdout + first.stderr)
        question = next(iter(json.loads(self.ap.read_text())["questions"].values()))
        self.assertEqual(self.command("answered", question["id"], "no").returncode, 0)
        docs = (PRODUCT / "skills/lcars-eeh/HOLOGRAM-COMMAND-MODE.md").read_text()
        command = f"lcars-ech record questions.{question['id']}.answer yes"
        self.assertTrue(command in docs, "closed-question correction is undocumented")
        result = self.printed_command(command)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.command("preflight")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_scoped_refusal_has_the_same_nonzero_status_through_exec_and_drive(self):
        self.mission("m-foreign", "research")
        self.job["delegates"] = {
            "d-foreign": {"unit": "foreign", "mission": "m-foreign"}}
        self.save()
        seat = self.lcars / "delegates/d-foreign"
        seat.mkdir(parents=True)
        (seat / "BRIEF.md").write_text("Foreign work; not this work order.\n")
        (seat / "OPEN").touch()
        direct = self.command("drive", "m-foreign")
        through_exec = self.command("exec", "lcars-run/run.sh", "drive",
                                    "--mission", "m-foreign")
        for result in (direct, through_exec):
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("outside this work order", result.stderr)
        self.assertEqual(direct.stderr, through_exec.stderr)
        self.assertFalse((self.missions / "m-foreign/work-order.json").exists())
        self.assertEqual(json.loads(self.ap.read_text())["drivers"], {})

    def test_drive_and_exec_reject_invalid_work_order_fields_without_success(self):
        self.job["delegates"] = {
            "d-mine": {"unit": "current", "mission": "m-mine"}}
        seat = self.lcars / "delegates/d-mine"
        seat.mkdir(parents=True)
        (seat / "BRIEF.md").write_text("Current work.\n")
        (seat / "OPEN").touch()
        original = json.loads(json.dumps(self.job))
        invalid = {
            "id": (None, ""),
            "merge_policy": (None, "", "invalid"),
            "ceiling_policy": (None, "", "invalid", "replan"),
            "endedAt": (1800000001,),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    self.job = json.loads(json.dumps(original))
                    self.job["workOrder"][field] = value
                    self.save()
                    direct = self.command("drive", "m-mine")
                    through_exec = self.command("exec", "lcars-run/run.sh", "drive",
                                                "--mission", "m-mine")
                    for result in (direct, through_exec):
                        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                        self.assertIn("ECH authority:", result.stderr)
                    self.assertEqual(direct.stderr, through_exec.stderr)
                    self.assertEqual(json.loads(self.ap.read_text())["drivers"], {})
                    self.assertFalse((self.missions / "m-mine/work-order.json").exists())

    def test_preflight_records_one_board_decision_and_never_asks_it_again(self):
        self.mission("m-foreign", "verify")
        before = self.fingerprint()
        first = self.command("preflight")
        self.assertEqual(first.returncode, 10, first.stdout + first.stderr)
        self.assertEqual(first.stdout.count("GLOBAL ASSESSMENT"), 1)
        self.assertIn("7. Whole-board assessment", first.stdout)
        saved = json.loads(self.ap.read_text())
        self.assertEqual(len(saved["questions"]), 1)
        question = next(iter(saved["questions"].values()))
        self.assertEqual(question["mission"], "-")
        self.assertIn("GLOBAL ASSESSMENT", question["why"])
        self.assertIn("PLAN", question["why"])
        self.assertIn("m-foreign", question["why"])
        self.assertEqual(saved["pending"]["id"], question["id"])
        repeated = self.command("preflight")
        self.assertEqual(repeated.returncode, 10, repeated.stdout + repeated.stderr)
        self.assertEqual(len(json.loads(self.ap.read_text())["questions"]), 1)
        answer = self.command("answered", question["id"], "yes")
        self.assertEqual(answer.returncode, 0, answer.stdout + answer.stderr)
        for _ in range(2):
            later = self.command("preflight")
            self.assertEqual(later.returncode, 0, later.stdout + later.stderr)
            self.assertNotIn("GLOBAL ASSESSMENT", later.stdout)
            self.assertNotIn("QUESTION FOR THE CAPTAIN", later.stdout)
        saved = json.loads(self.ap.read_text())
        self.assertEqual(len(saved["questions"]), 1)
        self.assertEqual(saved["questions"][question["id"]]["answer"], "yes")
        self.assertEqual(saved["pending"], {})
        self.assertEqual(self.fingerprint(), before)

    def test_preflight_does_not_turn_a_recorded_no_into_permission_or_reask(self):
        first = self.command("preflight")
        self.assertEqual(first.returncode, 10, first.stdout + first.stderr)
        question = next(iter(json.loads(self.ap.read_text())["questions"].values()))
        self.assertEqual(self.command("answered", question["id"], "no").returncode, 0)
        later = self.command("preflight")
        self.assertEqual(later.returncode, 10, later.stdout + later.stderr)
        self.assertNotIn("GLOBAL ASSESSMENT", later.stdout)
        self.assertNotIn("QUESTION FOR THE CAPTAIN", later.stdout)
        self.assertNotIn("proceeding.", later.stdout)
        self.assertEqual(len(json.loads(self.ap.read_text())["questions"]), 1)

    def terminal_board_answer(self, answer):
        pid, terminal = pty.fork()
        if pid == 0:
            os.chdir(self.repo)
            os.execvpe("bash", ["bash", str(PRODUCT / "skills/lcars-eeh/ech.sh"),
                               "preflight"], self.env)
        output = b""
        answered = False
        status = None
        deadline = time.monotonic() + 15
        try:
            while time.monotonic() < deadline:
                ready, _, _ = select.select([terminal], [], [], 0.1)
                if ready:
                    try:
                        chunk = os.read(terminal, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    output += chunk
                    if b"GLOBAL ASSESSMENT" in output and output.endswith(b"> ") and not answered:
                        os.write(terminal, answer.encode() + b"\n")
                        answered = True
                done, child_status = os.waitpid(pid, os.WNOHANG)
                if done:
                    status = child_status
                    break
            else:
                self.fail(output.decode(errors="replace"))
            if status is None:
                _, status = os.waitpid(pid, 0)
        finally:
            os.close(terminal)
            try:
                done, _ = os.waitpid(pid, os.WNOHANG)
                if not done:
                    os.kill(pid, 15)
                    os.waitpid(pid, 0)
            except ChildProcessError:
                pass
        self.assertTrue(answered, output.decode(errors="replace"))
        return os.waitstatus_to_exitcode(status), output.decode(errors="replace")

    def test_preflight_terminal_yes_is_recorded_only_after_showing_the_assessment(self):
        status, output = self.terminal_board_answer("yes")
        self.assertEqual(status, 0, output)
        question = next(iter(json.loads(self.ap.read_text())["questions"].values()))
        self.assertEqual(question["answer"], "yes")
        self.assertTrue(question["answeredAt"])
        self.assertIn("GLOBAL ASSESSMENT", question["why"])
        later = self.command("preflight")
        self.assertEqual(later.returncode, 0, later.stdout + later.stderr)
        self.assertNotIn("GLOBAL ASSESSMENT", later.stdout)

    def test_preflight_terminal_empty_answer_is_not_a_yes_to_the_board_plan(self):
        status, output = self.terminal_board_answer("")
        self.assertEqual(status, 10, output)
        question = next(iter(json.loads(self.ap.read_text())["questions"].values()))
        self.assertFalse(question.get("answeredAt"), question)
        self.assertFalse(question.get("answer"), question)

    def test_completed_mission_question_is_withdrawn_with_reason_by_next_and_watch(self):
        self.mission("m-mine", "done", awaitingHuman=True,
                     pendingQuestion="Obsolete ticket decision")
        for verb in (("next", "--all"), ("watch",)):
            with self.subTest(verb=verb):
                question = {"id": "q7", "mission": "m-mine",
                            "what": "Obsolete ticket decision", "raisedAt": 1800000001}
                self.job.update(questions={"q7": question}, pending=dict(question))
                self.save()
                before = self.fingerprint()
                result = self.command(*verb)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                saved = json.loads(self.ap.read_text())
                withdrawn = saved["questions"]["q7"]
                self.assertTrue(withdrawn.get("withdrawnAt"), result.stdout)
                self.assertTrue(withdrawn.get("answeredAt"))
                self.assertIn("done", withdrawn.get("answer", ""))
                self.assertIn("m-mine", withdrawn["answer"])
                self.assertEqual(saved["pending"], {})
                self.assertNotIn("Obsolete ticket decision", result.stdout)
                self.assertNotIn("NEXT: answer-pending", result.stdout)
                self.assertNotIn("HUMAN NEEDED", result.stdout)
                self.assertEqual(self.fingerprint(), before)

    def test_retirement_withdraws_only_its_question_not_a_live_mission_with_same_words(self):
        self.mission("m-retired", "verify", retired=True)
        question = {"what": "Same decision", "raisedAt": 1800000001}
        self.job["questions"] = {
            "q1": dict(question, id="q1", mission="m-retired"),
            "q2": dict(question, id="q2", mission="m-mine"),
        }
        self.job["pending"] = self.job["questions"]["q1"].copy()
        self.save()
        result = self.command("next", "--all")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        saved = json.loads(self.ap.read_text())
        self.assertTrue(saved["questions"]["q1"].get("withdrawnAt"), result.stdout)
        self.assertIn("retired", saved["questions"]["q1"].get("answer", ""))
        self.assertIn("Captain retired m-retired", saved["questions"]["q1"]["answer"])
        self.assertFalse(saved["questions"]["q2"].get("answeredAt"))
        self.assertEqual(saved["pending"]["id"], "q2")

    def test_orphan_findings_are_survey_only_and_branches_and_driver_history_survive(self):
        self.mission("m-mine", "done")
        self.mission("m-archived", "verify", retired=True)
        self.job["scope"].append("retired")
        self.job["missions"]["retired"] = {"id": "m-archived"}
        self.job["scope"].append("future")
        orphans = [f"m-orphan-{index:02}" for index in range(13)]
        for mid in orphans:
            self.job["drivers"][mid] = {"exitedAt": 1799999900}
        self.save()
        (self.lcars / "top-ech.json").write_text('{"at":1800000000,"command":"start"}')
        self.git("checkout", "-q", "-b", "lcars/m-orphan-00")
        for index in range(24):
            self.git("commit", "-qm", f"preserved orphan work {index}", "--allow-empty")
        self.git("checkout", "-q", "main")
        tip = self.git("rev-parse", "lcars/m-orphan-00")
        before = self.fingerprint()
        briefing = self.command("survey")
        self.assertEqual(briefing.returncode, 0, briefing.stdout + briefing.stderr)
        self.assertIn("13 orphan drivers", briefing.stdout)
        self.assertIn("1 orphan branch in local git refs", briefing.stdout)
        self.assertIn("lcars-ech survey --details", briefing.stdout)
        result = self.command("survey", "--details")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        finding = self.section(result.stdout, "ORPHAN DRIVERS")
        for mid in orphans:
            self.assertEqual(sum(line.startswith("  " + mid + " ")
                                 for line in finding.splitlines()), 1)
        self.assertRegex(self.section(result.stdout, "ORPHAN BRANCHES"),
                         r"lcars/m-orphan-00.*24 commits")
        for args in (("next", "--all"), ("record", "s427Probe", "measured"),
                     ("land", "m-mine"),
                     ("policy", "--mission", "m-mine", "--verdict", "low",
                      "--live-check", "pass"),
                     ("landing",), ("status",), ("watch", "--self-check")):
            with self.subTest(verb=args[0]):
                response = self.command(*args)
                self.assertNotIn("ignoring exited historical driver",
                                 response.stdout + response.stderr)
                self.assertNotIn("NOT MONITORING", response.stdout + response.stderr)
                if args[0] in ("next", "record", "landing", "watch"):
                    self.assertEqual(response.returncode, 0, response.stdout + response.stderr)
        saved = json.loads(self.ap.read_text())
        self.assertEqual(saved["drivers"], self.job["drivers"])
        self.assertEqual(self.git("rev-parse", "lcars/m-orphan-00"), tip)
        after = self.fingerprint()
        after.pop("missions/m-mine/work-order.json", None)
        self.assertEqual(after, before)

    def test_drift_warning_is_stderr_once_per_session_but_report_verdict_stays_available(self):
        env = self.env | self.drifting_source()
        outputs = []
        for mode in ("warn", "report", "ask", "warn"):
            result = subprocess.run(
                ["bash", str(PRODUCT / "skills/lcars-version/check.sh"), mode],
                cwd=self.repo, env=env, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            outputs.append(result)
        with self.subTest(stream="stdout"):
            self.assertNotIn("unversioned changes", "".join(row.stdout for row in outputs))
        with self.subTest(stream="stderr"):
            self.assertEqual(sum(row.stderr.count("unversioned changes") for row in outputs), 1)
        self.assertIn("verdict=drift", outputs[1].stdout)
        self.assertIn("unversioned changes", outputs[0].stderr)
        another_session = subprocess.run(
            ["bash", str(PRODUCT / "skills/lcars-version/check.sh"), "warn"],
            cwd=self.repo, env=env | {"LCARS_SESSION_ID": "s427-next-conversation"},
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
        self.assertNotIn("unversioned changes", another_session.stdout)
        self.assertEqual(another_session.stderr.count("unversioned changes"), 1)

    def test_drift_never_enters_resolve_logs_ask_block_or_recorded_question(self):
        env = self.drifting_source()
        self.mission("m-mine", "verify", verifyPassengers=["m-retired"])
        self.mission("m-retired", "verify", retired=True)
        before = self.fingerprint()
        coverage = subprocess.run(
            ["bash", str(PRODUCT / "skills/lcars-resolve-logs/resolve-logs.sh"),
             "check", "--parent", "m-mine"],
            cwd=self.repo, env=self.env | env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=15)
        self.assertEqual(coverage.returncode, 0, coverage.stdout + coverage.stderr)
        recorded = self.command("ask", coverage.stdout.strip(), "--mission", "m-mine",
                                "--why", "Recorded passenger coverage")
        self.assertEqual(recorded.returncode, 0, recorded.stdout + recorded.stderr)
        question = next(iter(json.loads(self.ap.read_text())["questions"].values()))
        with self.subTest(surface="ASK block"):
            self.assertTrue(coverage.stdout.startswith("Passenger Verify coverage"), coverage.stdout)
            self.assertNotIn("unversioned changes", coverage.stdout)
        with self.subTest(surface="recorded question"):
            self.assertNotIn("unversioned changes", question["what"])
            self.assertNotIn("unversioned changes", question["why"])
        self.assertIn("unversioned changes", coverage.stderr)
        self.assertEqual(self.fingerprint(), before)

    def test_nested_stderr_capture_keeps_drift_out_of_preflight_refusal_questions(self):
        env = self.drifting_source()
        self.job["numberOne"].pop("appliedAt")
        self.save()
        xo = self.home / "refused-xo.sh"
        xo.write_text(
            "#!/usr/bin/env bash\n"
            'bash "$S427_VERSION_CHECK" warn\n'
            "echo 'Number One choice could not be applied' >&2\nexit 1\n")
        result = self.command(
            "preflight", LCARS_XO_SCRIPT=str(xo),
            S427_VERSION_CHECK=str(PRODUCT / "skills/lcars-version/check.sh"), **env)
        self.assertEqual(result.returncode, 10, result.stdout + result.stderr)
        questions = json.loads(self.ap.read_text())["questions"]
        self.assertTrue(any("could not be applied" in q["what"] for q in questions.values()))
        self.assertTrue(any("Number One choice could not be applied" in q["why"]
                            for q in questions.values()))
        self.assertNotIn("unversioned changes", json.dumps(questions))
        self.assertEqual(result.stderr.count("unversioned changes"), 1)


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        print(f"ENGINE SHIMS: {Survey.engine_calls} calls; {Survey.model_calls} with --model")
