"""Drive the public ticket deferral command against real local missions."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(os.environ.get("LCARS_RUN_SCRIPT", ROOT / "skills/lcars-run/run.sh")).resolve()


class Deferral(unittest.TestCase):
    def setUp(self):
        scratch = Path(os.environ.get("LCARS_TEST_SCRATCH", ROOT / ".s381"))
        scratch.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q", "-b", "lcars/origin", str(self.repo)], check=True)
        (self.repo / "notes.py").write_text("def export():\n    return 'notes'\n")
        (self.repo / "fixture_test.py").write_text(
            "import unittest\nfrom notes import export\n"
            "class ExistingExport(unittest.TestCase):\n"
            "    def test_export(self):\n"
            "        self.assertEqual(export(), 'notes')\n")
        (self.repo / "CONTEXT.md").write_text("Notes is an offline export application.\n")
        subprocess.run(["git", "-C", str(self.repo), "add",
                        "notes.py", "fixture_test.py", "CONTEXT.md"], check=True)
        subprocess.run(
            ["git", "-C", str(self.repo), "-c", "user.name=Fixture",
             "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false",
             "-c", f"core.hooksPath={self.repo / '.git/hooks'}", "commit", "-qm",
             "fixture: established notes export\n\n"
             "Co-authored-by: Copilot <223556219+Copilot@users.noreply.github.com>\n"
             "Copilot-Session: 403ebc9b-799a-4eb1-982a-94a4a95caf8d\n"
             "Co-Authored-By: GitHub Copilot <noreply@github.com>"], check=True)
        self.mission = self.repo / ".git/lcars/missions/origin"
        self.mission.mkdir(parents=True)
        (self.repo / ".git/lcars/config.json").write_text(json.dumps({
            "testCommand": "python3 -m unittest -q fixture_test"}))
        self.plan = [
            {"id": "t-008", "title": "Browser journey",
             "description": "Keep  spaces, a quote: \"hello\", and newline\nhere.",
             "acceptanceCriteria": ["Sign in\nwithout losing state", "Keep  spacing."],
             "dependencies": [], "estimatedReadLoc": 10, "estimatedTestLoc": 10,
             "estimatedNewLoc": 10, "rationale": "User journey"},
            {"id": "t-009", "title": "Offline export", "description": "Export notes",
             "acceptanceCriteria": ["Export opens offline"], "dependencies": [],
             "estimatedReadLoc": 10, "estimatedTestLoc": 10,
             "estimatedNewLoc": 10, "rationale": "Independent"},
            {"id": "t-010", "title": "Search", "description": "Find notes",
             "acceptanceCriteria": ["Find a note"], "dependencies": [],
             "estimatedReadLoc": 10, "estimatedTestLoc": 10,
             "estimatedNewLoc": 10, "rationale": "Independent"},
        ]
        self.write("state.json", {
            "id": "origin", "title": "Notes", "type": "feature",
            "stage": "implement", "branch": "lcars/origin",
            "awaitingHuman": True,
            "pendingQuestion": "Ticket t-008 failed its proof gates after 3 session(s) — needs a human.",
        })
        self.write("pending.json", {
            "stage": "implement", "questions": ["Ticket t-008 was rejected by the proof gates."]})
        self.write("plan.json", self.plan)
        self.write("approved-plan.json", self.plan)
        self.write("waves.json", [
            {"wave": 1, "tickets": [{"id": "t-008", "issue": 108}]},
            {"wave": 2, "tickets": [{"id": "t-009", "issue": None},
                                    {"id": "t-010", "issue": None}]},
        ])
        (self.mission / "prd.md").write_bytes(b"# Original scope\nExact  text.\r\n")
        (self.mission / "manifests").mkdir()
        (self.mission / "manifests/t-008.md").write_bytes(b"Exact  manifest\r\n")
        (self.mission / "tickets/t-008").mkdir(parents=True)
        (self.mission / "tickets/t-008/gate.log").write_bytes(b"Original failed proof\n")
        self.env = os.environ.copy()
        self.env["LCARS_GH_BIN"] = "false"
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"
        shim = self.repo / "bin"
        shim.mkdir()
        for name in ("claude", "copilot", "gh"):
            path = shim / name
            path.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >>"$LCARS_TEST_CALLS"\nexit 99\n')
            path.chmod(0o755)
        self.env["PATH"] = str(shim) + os.pathsep + self.env["PATH"]
        self.env["LCARS_TEST_CALLS"] = str(self.repo / "calls")
        self.addCleanup(self.assert_no_hires)

    def assert_no_hires(self):
        calls = self.repo / "calls"
        lines = calls.read_text().splitlines() if calls.exists() else []
        modeled = sum("--model" in shlex.split(line) for line in lines)
        self.assertEqual(len(lines), 0, f"worker-shim calls={len(lines)}, --model={modeled}")

    def write(self, name, value):
        (self.mission / name).write_text(json.dumps(value, indent=2) + "\n")

    def read(self, name):
        return json.loads((self.mission / name).read_text())

    def run_command(self, command, *args):
        return subprocess.run(
            ["bash", str(SCRIPT), command, "--mission", "origin", *args],
            cwd=self.repo, env=self.env, text=True, capture_output=True, timeout=15)

    def defer(self):
        return self.run_command("defer-ticket", "--ticket", "t-008",
                                "--detail", "Browser proof needs a separate session")

    def assert_refused(self, reason):
        before = {p.relative_to(self.mission): p.read_bytes()
                  for p in self.mission.rglob("*") if p.is_file()}
        result = self.defer()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(reason, result.stdout + result.stderr)
        after = {p.relative_to(self.mission): p.read_bytes()
                 for p in self.mission.rglob("*") if p.is_file()}
        self.assertEqual(after, before, "a refusal changed Mission artifacts")
        self.assertEqual([p.name for p in self.mission.parent.iterdir()], ["origin"])

    def test_product_artifacts_agree_at_proof_and_deferral_readers(self):
        state = self.read("state.json")
        state["stage"] = "plan"
        state.pop("awaitingHuman")
        state.pop("pendingQuestion")
        self.write("state.json", state)
        (self.mission / "pending.json").unlink()
        for ticket in self.plan:
            ticket["relevantFiles"] = ["notes.py"]
            ticket["testFiles"] = ["fixture_test.py"]
        self.write("candidate-plan.json", self.plan)
        self.write("review.json", {"passed": True, "issues": []})
        for command, args in (
                ("plan-save", ("--plan", str(self.mission / "candidate-plan.json"))),
                ("review-save", ("--verdict", str(self.mission / "review.json"))),
                ("schedule", ())):
            result = self.run_command(command, *args)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        self.assertEqual(self.read("approved-plan.json"), self.plan)
        self.assertEqual(
            [ticket["id"] for wave in self.read("waves.json")
             for ticket in wave["tickets"]], ["t-008", "t-009", "t-010"])
        before = (self.mission / "approved-plan.json").read_bytes()
        for ticket in self.plan:
            with self.subTest(ticket=ticket["id"]):
                proof = subprocess.run(
                    ["python3", str(SCRIPT.with_name("work-order.py")), "proof-paths",
                     str(self.mission), ticket["id"]], input="",
                    cwd=self.repo, env=self.env, text=True, capture_output=True, timeout=15)
                self.assertEqual(proof.returncode, 0, proof.stdout + proof.stderr)
                self.assertEqual(proof.stdout.splitlines(), ["fixture_test.py"])
                deferred = subprocess.run(
                    ["python3", str(SCRIPT.with_name("defer-ticket.py")), "--check",
                     str(self.mission), ticket["id"], str(SCRIPT), "respond.sh"],
                    cwd=self.repo, env=self.env, text=True, capture_output=True, timeout=15)
                self.assertEqual(deferred.returncode, 0, deferred.stdout + deferred.stderr)
        self.assertEqual((self.mission / "approved-plan.json").read_bytes(), before)

    def test_fixture_only_plan_wrapper_is_not_accepted_by_one_reader(self):
        self.plan[0]["testFiles"] = ["fixture_test.py"]
        self.write("approved-plan.json", {"tickets": self.plan})
        for script, args in (
                ("defer-ticket.py", ("--check", str(self.mission), "t-008",
                                     str(SCRIPT), "respond.sh")),
                ("work-order.py", ("proof-paths", str(self.mission), "t-008")),
                ("work-order.py", ("scope", str(self.mission), "t-008"))):
            with self.subTest(script=script, args=args):
                result = subprocess.run(
                    ["python3", str(SCRIPT.with_name(script)), *args], input="",
                    cwd=self.repo, env=self.env, text=True, capture_output=True, timeout=15)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_move_preserves_spec_and_unblocks_later_wave(self):
        before = (self.mission / "approved-plan.json").read_bytes()
        result = self.defer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        state = self.read("state.json")
        self.assertTrue(state.get("deferredTickets"), "origin lost its deferral audit")
        record = state["deferredTickets"][0]
        self.assertEqual(record["ticketId"], "t-008")
        self.assertEqual(record["fromMission"], "origin")
        self.assertEqual(record["toMission"], "origin-defer-t-008")
        self.assertEqual(record["sourceIssue"], 108)
        follow = self.mission.parent / record["toMission"]
        moved = json.loads((follow / "approved-plan.json").read_text())[0]
        self.assertEqual(moved, self.plan[0])
        self.assertIn(b'"description": "Keep  spaces, a quote: \\"hello\\", and newline\\nhere."',
                      (follow / "approved-plan.json").read_bytes())
        self.assertIn(b'"acceptanceCriteria": [\n      "Sign in\\nwithout losing state",\n'
                      b'      "Keep  spacing."\n    ]',
                      (follow / "approved-plan.json").read_bytes())
        self.assertEqual((follow / "source/approved-plan.json").read_bytes(), before)
        self.assertEqual((follow / "source/prd.md").read_bytes(),
                         (self.mission / "prd.md").read_bytes())
        self.assertEqual((follow / "manifests/t-008.md").read_bytes(),
                         b"Exact  manifest\r\n")
        self.assertEqual(json.loads((follow / "state.json").read_text())["deferredFrom"]["reason"],
                         "Browser proof needs a separate session")
        self.assertNotIn("t-008", [t["id"] for t in self.read("approved-plan.json")])
        self.assertNotIn("t-008", [t["id"] for t in self.read("plan.json")])
        self.assertFalse(state.get("awaitingHuman"))
        status = self.run_command("impl-status")
        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        self.assertIn("t-009 t-010", status.stdout)
        self.assertNotIn("t-008", status.stdout)
        follow_state = json.loads((follow / "state.json").read_bytes())
        self.assertTrue(follow_state["awaitingHuman"])
        self.assertEqual(follow_state["stage"], "schedule")
        self.assertEqual(follow_state["deferredFrom"], record)
        self.assertEqual(record["reason"], "Browser proof needs a separate session")
        self.assertEqual((self.mission / "deferrals/t-008/approved-plan.json").read_bytes(),
                         before)
        self.assertEqual((follow / "source/ticket/gate.log").read_bytes(),
                         b"Original failed proof\n")

    def test_external_prerequisites_are_recorded_not_dangling(self):
        self.plan[0]["dependencies"] = ["t-009"]
        self.write("approved-plan.json", self.plan)
        self.write("plan.json", self.plan)
        result = self.defer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        record = self.read("state.json")["deferredTickets"][0]
        follow = self.mission.parent / record["toMission"]
        moved = json.loads((follow / "approved-plan.json").read_bytes())[0]
        self.assertEqual(moved["dependencies"], [])
        self.assertEqual(record["dependencies"], ["t-009"])
        self.assertEqual(json.loads((follow / "source/ticket.json").read_bytes()), self.plan[0])
        self.assertIn("t-009", (follow / "pending.json").read_text())
        result = subprocess.run(
            ["bash", str(SCRIPT), "schedule", "--mission", follow.name],
            cwd=self.repo, env=self.env, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads((follow / "waves.json").read_bytes())[0]["tickets"][0]["id"],
                         "t-008")

    def test_refuses_initialization_scaffold(self):
        state = self.read("state.json")
        state["missionType"] = "initialization"
        self.write("state.json", state)
        self.assert_refused("initialization scaffold")

    def test_refuses_wave_scaffold_even_if_plan_reordered(self):
        state = self.read("state.json")
        state["missionType"] = "initialization"
        self.write("state.json", state)
        self.write("approved-plan.json", self.plan[1:] + self.plan[:1])
        self.assert_refused("initialization scaffold")

    def test_non_scaffold_initialization_ticket_can_move(self):
        state = self.read("state.json")
        state["missionType"] = "initialization"
        self.write("state.json", state)
        scaffold = dict(self.plan[1], id="t-001", title="Establish runner")
        self.write("approved-plan.json", [scaffold] + self.plan)
        self.write("plan.json", [scaffold] + self.plan)
        waves = self.read("waves.json")
        self.write("waves.json", [{"wave": 0, "tickets": [{"id": "t-001", "issue": None}]}]
                   + waves)
        result = self.defer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read("approved-plan.json")[0]["id"], "t-001")
        self.assertEqual(self.read("state.json")["missionType"], "initialization")

    def test_refuses_delivered_ticket(self):
        self.write("tickets/t-008/result.json", {"passed": True})
        self.assert_refused("already delivered")

    def test_refuses_committed_ticket(self):
        (self.mission / "tickets/t-008/.commit-sha").write_text("abc123")
        self.assert_refused("recorded commit")

    def test_refuses_named_dependents(self):
        self.plan[1]["dependencies"] = ["t-008"]
        self.plan[2]["dependencies"] = ["t-008"]
        self.write("approved-plan.json", self.plan)
        self.assert_refused("t-009, t-010 depend on t-008")

    def test_refuses_wrong_stage(self):
        state = self.read("state.json")
        state["stage"] = "verify"
        self.write("state.json", state)
        self.assert_refused("stage 'verify', not 'implement'")

    def test_refuses_unknown_ticket(self):
        self.write("approved-plan.json", self.plan[1:])
        self.assert_refused("no ticket t-008")

    def test_refuses_empty_origin(self):
        self.write("approved-plan.json", self.plan[:1])
        self.assert_refused("last ticket")

    def test_refuses_unrelated_gate(self):
        state = self.read("state.json")
        state["pendingQuestion"] = "Ticket t-009 failed — needs a human."
        self.write("state.json", state)
        self.assert_refused("unrelated human gate")

    def test_refuses_existing_destination(self):
        (self.mission.parent / "origin-defer-t-008").mkdir()
        result = self.defer()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("already exists", result.stderr)
        self.assertEqual(len(self.read("approved-plan.json")), 3)

    def test_refuses_missing_reason(self):
        for extra in ([], ["--detail", ""], ["--detail", " \t\n"]):
            with self.subTest(extra=extra):
                result = self.run_command("defer-ticket", "--ticket", "t-008", *extra)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("reason", result.stderr)

    def test_refuses_live_driver(self):
        lock = self.mission / "driver.lock"
        lock.mkdir()
        (lock / "pid").write_text(str(os.getpid()))
        result = self.defer()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pause.sh pause origin", result.stderr)
        self.assertEqual((lock / "pid").read_text(), str(os.getpid()))

    def test_hints_resolve_from_foreign_repo(self):
        result = self.defer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        command = next(line.removeprefix("Origin: ") for line in result.stdout.splitlines()
                       if line.startswith("Origin: "))
        args = shlex.split(command)
        script = Path(args[1])
        if not script.is_absolute():
            script = self.repo / script
        self.assertTrue(script.is_file(), f"advertised command does not exist: {command}")

    def test_origin_cannot_retry_deferred_ticket(self):
        result = self.defer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.env["LCARS_WORKER_BIN"] = "missing-worker"
        result = self.run_command("implement-ticket", "--ticket", "t-008")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("deferred to origin-defer-t-008", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
