"""Persisted captain gates, driven through the model-free public verbs."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = Path(os.environ.get("S432_PRODUCT", ROOT))


class CaptainGates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.lcars = self.repo / ".git/lcars"
        self.mission = self.lcars / "missions/m-one"
        self.mission.mkdir(parents=True)
        self.state = self.mission / "state.json"
        self.state.write_text(json.dumps({
            "id": "m-one", "title": "Notes", "stage": "validate", "githubIssue": None},
            indent=2) + "\n")
        (self.lcars / "config.json").write_text("{}")
        self.ap = self.lcars / "autopilot.json"
        self.ap.write_text(json.dumps({
            "scope": ["m-one"], "missions": {}, "questions": {}, "pending": {}}))
        self.env = dict(os.environ, LCARS_ECH_CWD=str(self.repo),
                        LCARS_GH_BIN="true", LCARS_NOTIFY="true",
                        LCARS_VERSION_CHECK="0", LCARS_OWNER_ENFORCE="0",
                        LCARS_XO_ENFORCE="0", LCARS_CRONTAB_BIN="true")

    def command(self, script, *args):
        return subprocess.run(
            ["bash", str(PRODUCT / "skills" / script), *args], cwd=self.repo,
            env=self.env, text=True, capture_output=True, timeout=30)

    def test_missing_mission_gate_is_one_sentence(self):
        self.state.unlink()
        result = self.command("lcars-eeh/ech.sh", "ask", "What next?",
                              "--mission", "m-one")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        question = json.loads(self.ap.read_text())["pending"]["what"]
        self.assertEqual(question, "Mission m-one: state.json is missing.")
        self.assertNotIn("Traceback", question)
        self.assertNotIn("sed:", question)
        self.assertEqual(len(question.splitlines()), len(set(question.splitlines())))

    def test_both_writers_refuse_tracebacks_from_any_caller(self):
        diagnostic = ('sed: state.json: No such file\n' * 3
                      + 'Traceback (most recent call last):\n'
                      + 'FileNotFoundError: state.json')
        questions = self.repo / "questions.txt"
        questions.write_text(diagnostic)
        calls = [
            ("lcars-eeh/ech.sh", "ask", diagnostic, "--mission", "m-one"),
            ("lcars-run/run.sh", "validate-pause", "--mission", "m-one",
             "--questions", str(questions)),
        ]
        for script, *args in calls:
            with self.subTest(writer=script):
                if script == "lcars-run/run.sh":
                    self.ap.unlink()
                result = self.command(script, *args)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                if self.ap.exists():
                    self.assertNotIn("Traceback", self.ap.read_text())
                pending = self.mission / "pending.json"
                if pending.exists():
                    self.assertNotIn("Traceback", pending.read_text())
                self.assertNotIn("Traceback", result.stdout + result.stderr)
                self.assertIn("Mission m-one", result.stdout + result.stderr)

    def test_reraised_gate_uses_current_stage_not_old_question(self):
        self.ap.unlink()
        parent = json.loads(self.state.read_text())
        parent.update(stage="verify", verifyPassengers=["m-child"])
        self.state.write_text(json.dumps(parent, indent=2) + "\n")
        child = self.lcars / "missions/m-child"
        child.mkdir()
        (child / "state.json").write_text(json.dumps({
            "id": "m-child", "title": "Child notes", "stage": "verify",
            "type": "bug", "parentMission": "m-one", "awaitingHuman": True,
            "pendingQuestion": "STUCK AT IMPLEMENT; nothing folded"}))
        result = self.command("lcars-resolve-logs/resolve-logs.sh", "--parent", "m-one")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        pending = json.loads((self.mission / "pending.json").read_text())
        self.assertNotIn("STUCK AT IMPLEMENT", "\n".join(pending["questions"]))
        self.assertIn("verify", "\n".join(pending["questions"]).lower())
        self.assertEqual(pending["blockedMission"], "m-child")

    def test_refresh_replaces_obsolete_blocker_instead_of_appending_coverage(self):
        self.ap.unlink()
        parent = json.loads(self.state.read_text())
        parent.update(stage="verify", verifyPassengers=["m-child"], awaitingHuman=True)
        self.state.write_text(json.dumps(parent, indent=2) + "\n")
        child = self.lcars / "missions/m-child"
        child.mkdir()
        (child / "state.json").write_text(json.dumps({
            "id": "m-child", "stage": "done", "title": "Child notes",
            "type": "bug", "parentMission": "m-one", "verifyWith": "m-one"}))
        (self.mission / "pending.json").write_text(json.dumps({
            "stage": "verify", "kind": "reverify-blocked", "blockedMission": "m-child",
            "questions": ["m-child is STUCK AT IMPLEMENT; nothing folded"]}))
        result = self.command("lcars-resolve-logs/resolve-logs.sh", "refresh",
                              "--parent", "m-one")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        pending = json.loads((self.mission / "pending.json").read_text())
        self.assertEqual(len(pending["questions"]), 1, pending)
        self.assertNotIn("STUCK AT IMPLEMENT", "\n".join(pending["questions"]))
        self.assertIn("Done", pending["questions"][0])
        self.assertNotIn("blockedMission", pending)
        state = json.loads(self.state.read_text())
        self.assertEqual(state["pendingQuestion"], "\n".join(pending["questions"]))


if __name__ == "__main__":
    unittest.main()
