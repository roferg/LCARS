import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import sys
import time
import unittest
from clock_harness import guard_clock_suite as setUpModule
from unittest.mock import patch


ROOT = Path(os.environ.get("LCARS_BOUNDARIES_ROOT", Path(__file__).resolve().parents[2]))


class Boundaries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.lcars = self.repo / ".git/lcars"
        self.missions = self.lcars / "missions"
        self.missions.mkdir(parents=True)
        (self.lcars / "config.json").write_text('{"numberOne":{"enabled":false}}')
        self.gh = self.repo / "gh"
        self.gh.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$*" >>"$GH_LOG"\n'
            'case "$1 $2" in\n'
            ' "pr view") printf \'{"state":"%s","mergedAt":null}\\n\' "$GH_PR_STATE";;\n'
            ' "issue create") echo https://github.com/acme/repo/issues/43;;\n'
            'esac\n'
        )
        self.gh.chmod(0o755)
        self.env = dict(os.environ, LCARS_GH_BIN=str(self.gh),
                        GH_LOG=str(self.repo / "gh.log"), GH_PR_STATE="MERGED",
                        LCARS_RUN_BIN=str(self.repo / "no-estimator"),
                        LCARS_OWNER_ENFORCE="0", LCARS_XO_ENFORCE="0",
                        LCARS_XO_DRIVE="0", LCARS_VERSION_CHECK="0",
                        LCARS_COMMENT_MIRROR="/dev/null")
        for key in ("LCARS_SKILLS_DEST", "LCARS_AGENTS_DEST", "LCARS_COPILOT_PLUGINS_DIR"):
            self.env[key] = str(self.repo / "unused-install")
        # A missing shim must fail before any drive can resolve a real worker.
        shims = ROOT / "tests/lib/shims/deploy-watcher"
        for name in ("claude", "copilot"):
            self.assertTrue(os.access(shims / name, os.X_OK))
        self.env["PATH"] = str(shims) + os.pathsep + self.env["PATH"]
        self.env["LCARS_DRIVE_SHIM_LOG"] = str(self.repo / "workers.log")
        self.addCleanup(self.check_workers)

    def check_workers(self):
        log = self.repo / "workers.log"
        self.assertFalse(log.exists() and log.read_text(), "unexpected worker invocation")

    def mission(self, mid="parent", **fields):
        directory = self.missions / mid
        directory.mkdir(exist_ok=True)
        state = dict(id=mid, title="Example Mission", stage="verify",
                     type="feature", githubIssue=42, branch="lcars/" + mid)
        state.update(fields)
        (directory / "state.json").write_text(json.dumps(state, indent=2) + "\n")
        return directory

    def run_script(self, script, *args):
        return subprocess.run(["bash", str(ROOT / "skills" / script), *args],
                              cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, timeout=90)

    def assert_bypass(self, output):
        self.assertIn("parent", output)
        self.assertIn("MERGE BYPASS", output)
        self.assertIn("logged bugs", output)
        self.assertIn("lcars approve", output)

    def test_merge_contradiction_status(self):
        mission = self.mission(prUrl="https://github.com/acme/repo/pull/77",
                               prNumber=77, review="open")
        before = (mission / "state.json").read_bytes()
        for args in ((), ("--once", "parent")):
            with self.subTest(args=args):
                result = self.run_script("lcars-status/status.sh", *args)
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assert_bypass(result.stdout)
                self.assertEqual((mission / "state.json").read_bytes(), before)
        self.env["GH_PR_STATE"] = "OPEN"
        self.assertNotIn("MERGE BYPASS",
                         self.run_script("lcars-status/status.sh").stdout)

    def test_empty_mission_set_has_no_merge_error(self):
        self.missions.rmdir()
        (self.lcars / "autopilot.json").write_text('{"scope":[]}')
        result = self.run_script("lcars-eeh/ech.sh", "next")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("NEXT:", result.stdout)
        self.assertNotIn("MERGE CHECK UNAVAILABLE", result.stdout)

    def test_merge_contradiction_inbox_and_ech(self):
        mission = self.mission(prUrl="https://github.com/acme/repo/pull/77",
                               review="open")
        (self.lcars / "autopilot.json").write_text(json.dumps({
            "scope": ["M0"], "missions": {"M0": {"id": "parent"}}}))
        before = (mission / "state.json").read_bytes()
        for script, args in (
                ("lcars-answer/answer.sh", ()),
                ("lcars-eeh/eeh.sh", ()),
                ("lcars-eeh/ech.sh", ("status",)),
                ("lcars-eeh/ech.sh", ("next",)),
                ("lcars-eeh/ech.sh", ("report",))):
            with self.subTest(script=script, args=args):
                result = self.run_script(script, *args)
                self.assert_bypass(result.stdout)
                self.assertEqual((mission / "state.json").read_bytes(), before)
                if args == ("report",):
                    self.assert_bypass(
                        (self.lcars / "autopilot/report.html").read_text())

    def test_merge_contradiction_drive_never_repairs(self):
        mission = self.mission(prUrl="https://github.com/acme/repo/pull/77",
                               prNumber=77, review="open", paused=True)
        before = (mission / "state.json").read_bytes()
        result = self.run_script("lcars-run/run.sh", "drive", "--mission", "parent")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assert_bypass(result.stdout)
        self.assertEqual((mission / "state.json").read_bytes(), before)
        self.assertNotIn("add-label", (self.repo / "gh.log").read_text())

    def test_merge_contradiction_web(self):
        sys.path.insert(0, str(ROOT / "web"))
        from lcars_serve.local_adapter import LocalAdapter
        mission = self.mission(prUrl="https://github.com/acme/repo/pull/77",
                               review="open")
        before = (mission / "state.json").read_bytes()
        with patch.dict(os.environ, self.env):
            adapter = LocalAdapter(str(self.repo), git_url_reader=lambda: "",
                                   readiness_script="/dev/null")
            deadline = time.monotonic() + 5
            while True:
                card = adapter.mission("parent")
                if card.get("mergeHealth") or time.monotonic() > deadline:
                    break
                time.sleep(0.05)
            self.assert_bypass((card.get("mergeHealth") or {}).get("message", ""))
            self.assertEqual(card["stage"], "verify")
            self.assertEqual((mission / "state.json").read_bytes(), before)
            payload = self.repo / "card.json"
            payload.write_text(json.dumps({"mission": card}))
            for mode in ("card", "detail"):
                result = subprocess.run(
                    ["node", str(ROOT / "web/tests/board_basefresh_harness.js"),
                     mode, str(payload)], capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assert_bypass(result.stdout)
                tree = json.loads(result.stdout)["node"]

                def descendants(node):
                    yield node
                    for child in node["children"]:
                        yield from descendants(child)

                nodes = list(descendants(tree))
                visible = " ".join(node["text"] for node in nodes)
                message = card["mergeHealth"]["message"]
                if mode == "card":
                    pills = [child for node in nodes if node["cls"] == "pills"
                             for child in node["children"]
                             if child["text"] == "MERGE BYPASS"]
                    self.assertEqual(len(pills), 1, "card needs one compact merge pill")
                    self.assertEqual(pills[0]["tag"], "span")
                    self.assertIn("pill", pills[0]["cls"].split())
                    self.assertIn("basefresh", pills[0]["cls"].split())
                    self.assertEqual(pills[0]["title"], message)
                    self.assertNotIn(message, visible, "long warning belongs in detail")
                    self.assertFalse(any(node["tag"] == "p" and node["text"] == message
                                         for node in nodes))
                else:
                    self.assertIn(message, visible)

    def test_duplicate_bug_requires_explicit_decision(self):
        self.mission(stage="implement")
        prd = self.repo / "bug.md"
        prd.write_text("# Mission: Same symptom\n\n**Type:** bug\n"
                       "**Goal:** Restore the missing control.\n"
                       "**Acceptance Criteria:**\n- The control works.\n")
        script = "lcars-log/log.sh"
        args = ("--parent", "parent", "--prd", str(prd))
        first = self.run_script(script, *args)
        self.assertEqual(first.returncode, 0, first.stdout)
        children = [p for p in self.missions.iterdir() if p.name != "parent"]
        self.assertEqual(len(children), 1)
        first_id = children[0].name
        before = (children[0] / "state.json").read_bytes()
        second = self.run_script(script, *args)
        self.assertNotEqual(second.returncode, 0, second.stdout)
        self.assertIn(first_id, second.stdout)
        self.assertIn("Same symptom", second.stdout)
        self.assertIn("--confirm-distinct", second.stdout)
        self.assertNotRegex(second.stdout, r"(?m)^  lcars-")
        self.assertEqual(len(list(self.missions.iterdir())), 2)
        self.assertEqual((children[0] / "state.json").read_bytes(), before)
        confirmed = self.run_script(script, "--confirm-distinct", *args)
        self.assertEqual(confirmed.returncode, 0, confirmed.stdout)
        self.assertIn(first_id, confirmed.stdout)
        self.assertEqual(sum(line.startswith("  lcars-")
                             for line in confirmed.stdout.splitlines()), 1,
                         confirmed.stdout)
        later = [p for p in self.missions.iterdir()
                 if p.name not in ("parent", first_id)]
        self.assertEqual(len(later), 1)
        state = json.loads((later[0] / "state.json").read_text())
        self.assertEqual(state["duplicateReview"], [first_id])

    def test_open_siblings_are_candidates_without_matching_prose(self):
        self.mission(stage="implement")
        sibling = self.mission("older-bug", type="bug", parentMission="parent",
                               title="Completely different wording", stage="research")
        prd = self.repo / "bug.md"
        prd.write_text("# Mission: Missing icon\n**Type:** bug\n")
        args = ("--parent", "parent", "--prd", str(prd))
        blocked = self.run_script("lcars-log/log.sh", *args)
        self.assertNotEqual(blocked.returncode, 0, blocked.stdout)
        self.assertIn("older-bug", blocked.stdout)
        state = json.loads((sibling / "state.json").read_text())
        state["stage"] = "done"
        (sibling / "state.json").write_text(json.dumps(state))
        self.mission("elsewhere", stage="implement")
        self.mission("unrelated", type="bug", parentMission="elsewhere")
        allowed = self.run_script("lcars-log/log.sh", *args)
        self.assertEqual(allowed.returncode, 0, allowed.stdout)

    def test_retire_archives_intact_lists_and_releases_only_its_claim(self):
        mission = self.mission("stuck", stage="research")
        (mission / "nested").mkdir()
        (mission / "nested/evidence.bin").write_bytes(b"\x00keep\xff")
        before = {p.relative_to(mission): p.read_bytes()
                  for p in mission.rglob("*") if p.is_file()}
        owners = self.lcars / "chunk-owners"
        owners.write_text("stuck\td0\nother\td0\nstuck\td1\n")
        legacy = self.lcars / "missions-archived/legacy"
        legacy.mkdir(parents=True)
        (legacy / "state.json").write_text('{"id":"legacy","title":"Old archive"}')
        # Both directories predate this retirement.
        canonical = self.lcars / "archived-missions"
        canonical.mkdir()
        old = canonical / "old"
        old.mkdir()
        (old / "state.json").write_text('{"id":"old"}')
        result = self.run_script("lcars-eeh/ech.sh", "retire", "stuck",
                                 "--reason", "Worker cannot make progress")
        self.assertEqual(result.returncode, 0, result.stdout)
        archived = canonical / "stuck"
        self.assertFalse(mission.exists())
        self.assertTrue(archived.is_dir(), result.stdout)
        for path, content in before.items():
            self.assertEqual((archived / path).read_bytes(), content)
        reason = json.loads((archived / "retirement.json").read_text())
        self.assertEqual(reason["reason"], "Worker cannot make progress")
        self.assertTrue(reason["retiredAt"])
        self.assertEqual(owners.read_text(), "other\td0\n")
        listed = self.run_script("lcars-eeh/ech.sh", "retire", "--list")
        self.assertEqual(listed.returncode, 0, listed.stdout)
        listed_ids = {line.split()[0] for line in listed.stdout.splitlines()}
        self.assertEqual(listed_ids, {"stuck", "legacy", "old"})
        self.assertIn("Worker cannot make progress", listed.stdout)

    def retirement_job(self):
        return {
            "scope": ["C01"], "missions": {"C01": {"id": "stuck"}},
            "drivers": {"stuck": {"exitedAt": 1}},
            "delegates": {"d1": {"mission": "stuck", "unit": "stuck", "status": "done"}},
            "units": {"stuck": {"tier": "heavy"}},
            "liveChecks": {"stuck": {"verdict": "pass"}},
            "validations": {"stuck": {"passed": True}},
            "questions": {"q7": {"id": "q7", "mission": "stuck", "answeredAt": 1}},
            "pending": {"mission": "stuck"},
            "captainAnswer": "Keep this job and all its evidence",
        }

    def test_retire_refuses_with_every_binding_and_moves_nothing(self):
        mission = self.mission("stuck", stage="research")
        job = self.retirement_job()
        ap = self.lcars / "autopilot.json"
        ap.write_text(json.dumps(job, indent=2) + "\n")
        before = {str(p): p.read_bytes() for p in self.lcars.rglob("*") if p.is_file()}
        result = self.run_script("lcars-eeh/ech.sh", "retire", "stuck",
                                 "--reason", "Superseded by proven work")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("Nothing moved", result.stdout)
        for key in ("missions.C01.id", "drivers.stuck", "delegates.d1.mission",
                    "delegates.d1.unit", "units.stuck", "liveChecks.stuck",
                    "validations.stuck", "questions.q7.mission", "pending.mission"):
            with self.subTest(key=key):
                self.assertIn(f"lcars-ech record --clear-reference {key} stuck", result.stdout)
        self.assertEqual(before, {str(p): p.read_bytes()
                                  for p in self.lcars.rglob("*") if p.is_file()})
        self.assertTrue(mission.is_dir())
        self.assertFalse((mission / "retirement.json").exists())
        self.assertFalse((self.lcars / "archived-missions/stuck").exists())

    def test_retire_clearing_commands_work_without_resetting_job_or_erasing_questions(self):
        self.mission("stuck", stage="research")
        ap = self.lcars / "autopilot.json"
        job = self.retirement_job()
        ap.write_text(json.dumps(job, indent=2) + "\n")
        refused = self.run_script("lcars-eeh/ech.sh", "retire", "stuck",
                                  "--reason", "Superseded by proven work")
        commands = [shlex.split(line.strip())[1:] for line in refused.stdout.splitlines()
                    if line.strip().startswith("lcars-ech record ")]
        self.assertEqual(len(commands), 9, refused.stdout)
        for command in commands:
            result = self.run_script("lcars-eeh/ech.sh", *command)
            self.assertEqual(result.returncode, 0, result.stdout)
        cleared = json.loads(ap.read_text())
        self.assertEqual(cleared["captainAnswer"], job["captainAnswer"])
        self.assertEqual(cleared["scope"], ["C01"])
        self.assertEqual(cleared["delegates"]["d1"], {"status": "done"})
        self.assertEqual(cleared["questions"]["q7"], {"id": "q7", "answeredAt": 1})
        self.assertEqual(cleared["missions"]["C01"], {})
        for field in ("drivers", "units", "liveChecks", "validations", "pending"):
            self.assertEqual(cleared[field], {})
        retired = self.run_script("lcars-eeh/ech.sh", "retire", "stuck",
                                  "--reason", "Superseded by proven work")
        self.assertEqual(retired.returncode, 0, retired.stdout)
        self.assertIn("RETIRED: stuck", retired.stdout)

    def test_reference_clearing_cannot_edit_open_seats_grants_or_a_rebound_key(self):
        self.mission("stuck", stage="research")
        job = self.retirement_job()
        job["delegates"]["d1"]["status"] = "minted"
        job["workOrder"] = {"id": "stuck", "merge_policy": "wait"}
        ap = self.lcars / "autopilot.json"
        ap.write_text(json.dumps(job, indent=2) + "\n")
        seat = self.lcars / "delegates/d1"
        seat.mkdir(parents=True)
        (seat / "BRIEF.md").write_text("Open seat; do not sever its binding.\n")
        (seat / "OPEN").touch()
        for key, expected, message in (
            ("delegates.d1.mission", "stuck", "delegate close d1"),
            ("delegates.d1.status", "stuck", "does not reference"),
            ("workOrder.id", "stuck", "does not reference"),
            ("missions.C01.id", "another-mission", "does not reference"),
        ):
            with self.subTest(key=key):
                before = ap.read_bytes()
                result = self.run_script("lcars-eeh/ech.sh", "record",
                                         "--clear-reference", key, expected)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(message, result.stdout)
                self.assertEqual(ap.read_bytes(), before)
                self.assertTrue((seat / "OPEN").is_file())

    def test_clearing_question_and_pending_does_not_readopt_the_broken_reference(self):
        self.mission("stuck", stage="research")
        job = self.retirement_job()
        question = {"id": "q7", "mission": "stuck", "what": "Replace this binding", "raisedAt": 1}
        job["questions"] = {"q7": question}
        job["pending"] = dict(question)
        ap = self.lcars / "autopilot.json"
        ap.write_text(json.dumps(job, indent=2) + "\n")
        refused = self.run_script("lcars-eeh/ech.sh", "retire", "stuck",
                                  "--reason", "Superseded by proven work")
        commands = [shlex.split(line.strip())[1:] for line in refused.stdout.splitlines()
                    if line.strip().startswith("lcars-ech record ")]
        self.assertEqual(len(commands), 9, refused.stdout)
        for command in commands:
            result = self.run_script("lcars-eeh/ech.sh", *command)
            self.assertEqual(result.returncode, 0, result.stdout)
        cleared_question = {key: value for key, value in question.items() if key != "mission"}
        cleared = json.loads(ap.read_text())
        self.assertEqual(cleared["questions"], {"q7": cleared_question})
        self.assertEqual(cleared["pending"], cleared_question)
        retired = self.run_script("lcars-eeh/ech.sh", "retire", "stuck",
                                  "--reason", "Superseded by proven work")
        self.assertEqual(retired.returncode, 0, retired.stdout)

    def test_retiring_the_highest_sequence_never_frees_its_id_for_filing(self):
        highest = "lcars-20261220-001-abcd"
        self.mission(highest, stage="align")
        (self.lcars / "config.json").write_text(json.dumps({
            "numberOne": {"enabled": False}, "cloneId": "abcd" * 8, "testCommand": "true",
        }, indent=2) + "\n")
        self.env["LCARS_DATE"] = "20261220"
        result = self.run_script("lcars-eeh/ech.sh", "retire", highest,
                                 "--reason", "First idea was superseded")
        self.assertEqual(result.returncode, 0, result.stdout)
        archived = self.lcars / "archived-missions" / highest
        before = {p.name: p.read_bytes() for p in archived.iterdir() if p.is_file()}
        filed = self.run_script("lcars-file/file.sh", "--park", "A different idea")
        self.assertEqual(filed.returncode, 0, filed.stdout)
        live = [path.name for path in self.missions.iterdir() if path.is_dir()]
        self.assertEqual(live, ["lcars-20261220-002-abcd"], filed.stdout)
        retired = self.run_script("lcars-eeh/ech.sh", "retire", live[0],
                                  "--reason", "Second idea also superseded")
        self.assertEqual(retired.returncode, 0, retired.stdout)
        self.assertEqual(before, {p.name: p.read_bytes()
                                  for p in archived.iterdir() if p.is_file()})
        self.assertTrue((self.lcars / "archived-missions" / live[0] / "retirement.json").is_file())

    def test_colliding_retirements_use_timestamped_paths_without_changing_either_record(self):
        for archive_name in ("archived-missions", "missions-archived"):
            with self.subTest(archive=archive_name):
                mid = "same-" + archive_name
                old = self.lcars / archive_name / mid
                old.mkdir(parents=True)
                (old / "state.json").write_text('{"id":"' + mid + '","title":"First Mission"}\n')
                (old / "retirement.json").write_text(
                    '{"reason":"First retirement","retiredAt":"2026-12-19T00:00:00Z"}\n')
                (old / "evidence.bin").write_bytes(b"first evidence\x00\xff")
                before = {p.name: p.read_bytes() for p in old.iterdir()}
                live = self.mission(mid, stage="research", title="A different Mission")
                live_before = (live / "state.json").read_bytes()
                result = self.run_script("lcars-eeh/ech.sh", "retire", mid,
                                         "--reason", "Second retirement")
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertIn("timestamped", result.stdout)
                self.assertFalse(live.exists())
                candidates = list((self.lcars / "archived-missions").glob(mid + "--*"))
                self.assertEqual(len(candidates), 1, result.stdout)
                new = candidates[0]
                self.assertIn(str(new), result.stdout)
                marker = json.loads((new / "retirement.json").read_text())
                self.assertEqual(marker["reason"], "Second retirement")
                stamp = marker["retiredAt"].translate(str.maketrans("", "", "-:")).replace("+0000", "Z")
                self.assertEqual(new.name, mid + "--" + stamp)
                self.assertEqual((new / "state.json").read_bytes(), live_before)
                self.assertEqual(before, {p.name: p.read_bytes() for p in old.iterdir()})
                listed = self.run_script("lcars-eeh/ech.sh", "retire", "--list")
                self.assertEqual(listed.returncode, 0, listed.stdout)
                self.assertIn("First retirement", listed.stdout)
                self.assertIn("Second retirement", listed.stdout)

    def test_retirement_record_is_exclusive_and_never_rewritten(self):
        mission = self.mission("exclusive", stage="research")
        (mission / "retirement.json").write_text(
            '{"reason":"Keep this original record","retiredAt":"2026-12-19T00:00:00Z"}\n')
        before = {p.name: p.read_bytes() for p in mission.iterdir()}
        result = self.run_script("lcars-eeh/ech.sh", "retire", "exclusive",
                                 "--reason", "Must not overwrite the record")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("FileExistsError", result.stdout)
        self.assertEqual(before, {p.name: p.read_bytes() for p in mission.iterdir()})
        self.assertEqual(list((self.lcars / "archived-missions").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
