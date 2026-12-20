"""S431: recorded rulings cross the real Implement and Respond boundaries."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path.cwd()
SKILLS = Path(os.environ.get("LCARS_RULING_SKILLS", ROOT / "skills")).absolute()
SCRATCH = ROOT / ".s402"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def dump(path, value):
    write(path, json.dumps(value, indent=2) + "\n")


class RulingInput(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="s431-", dir=SCRATCH)
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve()
        self.mission = self.repo / ".git/lcars/missions/m-ruling"
        self.env = dict(os.environ, LCARS_VERSION_CHECK="0",
                        LCARS_GH_BIN="true", LCARS_NOTIFY="true",
                        LCARS_OWNER_ENFORCE="0", LCARS_XO_ENFORCE="0",
                        LCARS_RESPOND_RESUME="0", LCARS_USAGE_CAPTURE="0",
                        LCARS_WORKER_TRIES="1", LCARS_MAX_PARALLEL="1",
                        LCARS_WORKER_HANG_SECS="0", LCARS_WORKER_CLI="claude",
                        LCARS_WORKER_BIN="s431-worker",
                        PYTHONDONTWRITEBYTECODE="1")
        for key in ("LCARS_TEST_CMD", "LCARS_TESTS_DIR", "LCARS_WORKER_ADAPTER",
                    "LCARS_TICKET_WT_BASE", "LCARS_TICKET_WORKTREE",
                    "LCARS_TICKET_BRANCH", "LCARS_CONTEXT_PACK",
                    "LCARS_WORKER_ROLE", "LCARS_ECH_AS", "LCARS_ECH_CALLER"):
            self.env.pop(key, None)
        self.call("git", "init", "-q", "-b", "captain")
        self.call("git", "config", "user.name", "S431")
        self.call("git", "config", "user.email", "s431@example.invalid")
        self.call("git", "config", "commit.gpgsign", "false")
        self.call("git", "config", "core.hooksPath", ".git/hooks")
        write(self.repo / "CONTEXT.md", "Disposable offline ruling-input fixture.\n")
        write(self.repo / "value.py", "VALUE = 1\n")
        write(self.repo / "tests/test_value.py",
              "import unittest\nfrom value import VALUE\n"
              "class ValueTest(unittest.TestCase):\n"
              "    def test_value(self):\n        self.assertEqual(VALUE, 1)\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "parent")
        self.base = self.call("git", "rev-parse", "HEAD").stdout.strip()
        self.call("git", "branch", "lcars/m-ruling")
        dump(self.mission / "state.json", {
            "id": "m-ruling", "title": "Rulings", "type": "feature",
            "stage": "implement", "branch": "lcars/m-ruling", "base": "captain",
        })
        self.plan = [{
            "id": ticket, "title": ticket, "description": "Deliver a value",
            "acceptanceCriteria": ["Value is proven"], "dependencies": [],
            "relevantFiles": ["value.py"], "testFiles": ["tests/test_value.py"],
        } for ticket in ("t-001", "t-002")]
        dump(self.mission / "approved-plan.json", self.plan)
        dump(self.mission / "waves.json", [{"wave": 1, "tickets": [
            {"id": ticket["id"], "issue": None} for ticket in self.plan]}])
        dump(self.repo / ".git/lcars/config.json", {
            "testCommand": "python3 -m unittest discover -s tests",
            "contextFile": "CONTEXT.md", "contextPackFile": "CONTEXT.md",
            "commentHeartbeatSeconds": 0, "gateTimeout": 20,
        })
        bins = self.repo / ".git/bin"
        self.capture = self.repo / ".git/captured-prompt.txt"
        write(bins / "s431-worker", '#!/bin/sh\nprintf "%s" "$2" >"$S431_CAPTURE"\n'
              "echo 'Offline capture worker: no result supplied.'\n")
        (bins / "s431-worker").chmod(0o755)
        for cli in ("claude", "copilot"):
            write(bins / cli, "#!/bin/sh\necho 'Unexpected AI worker' >&2\nexit 99\n")
            (bins / cli).chmod(0o755)
        self.env.update(PATH=str(bins) + ":" + self.env["PATH"],
                        S431_CAPTURE=str(self.capture),
                        TMPDIR=str(self.repo / ".git/tmp"))
        (self.repo / ".git/tmp").mkdir()

    def call(self, *args, check=True):
        result = subprocess.run(args, cwd=self.repo, env=self.env,
                                capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=90)
        if check:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def run_cli(self, verb, *args, check=True):
        return self.call("bash", str(SKILLS / "lcars-run/run.sh"), verb,
                         "--mission", "m-ruling", *args, check=check)

    def ceiling(self, action, ticket, *args, check=True):
        return self.call("python3", str(SKILLS / "lcars-run/ceiling-policy.py"),
                         action, str(self.mission), ticket, *args, check=check)

    def read(self, name):
        return json.loads((self.mission / name).read_text())

    def pending(self, stage="validate", ticket="t-001", question="Which reporter should run?"):
        state = self.read("state.json")
        state.update(stage=stage, awaitingHuman=True, pendingQuestion=question)
        dump(self.mission / "state.json", state)
        dump(self.mission / "pending.json", {
            "stage": stage, "ticketId": ticket, "questions": [question],
        })

    def respond(self, verb="answer", check=True):
        flags = ["--answer", "Use the existing reporter."] if verb == "answer" else []
        return self.call("bash", str(SKILLS / "lcars-respond/respond.sh"), verb,
                         "--mission", "m-ruling", *flags, check=check)

    def rearm_gate(self):
        state = self.read("state.json")
        state["awaitingHuman"] = True
        dump(self.mission / "state.json", state)

    def order(self):
        order = {"id": "s431-order", "merge_policy": "wait", "ceiling_policy": "park"}
        dump(self.repo / ".git/lcars/autopilot.json", {
            "scope": ["M0"], "missions": {"M0": {"id": "m-ruling"}},
            "delegates": {"d-worker": {"unit": "M0", "mission": "m-ruling"}},
            "workOrder": order,
        })
        dump(self.mission / "work-order.json", order)
        seat = self.repo / ".git/lcars/delegates/d-worker"
        write(seat / "BRIEF.md", "Own the offline fixture.\n")
        write(seat / "OPEN", "")

    def park(self, ticket="t-001", reason="Reporter cannot read the proof."):
        self.order()
        (self.mission / "tickets" / ticket).mkdir(parents=True, exist_ok=True)
        self.ceiling("apply", ticket, "3", reason)

    def test_release_ruling_arrives_only_for_this_ticket_in_captured_worker_input(self):
        self.park(reason="RULING-431: preserve the existing assertion.")
        self.run_cli("release-ticket", "--ticket", "t-001", "--detail",
                     "RULING-431: fix the reporter; do not rewrite the assertion.")
        self.park("t-002", "OTHER-TICKET-431: this must stay private to t-002.")
        self.env["LCARS_ECH_AS"] = "d-worker"
        self.run_cli("implement-ticket", "--ticket", "t-001")
        prompt = self.capture.read_text()
        self.assertIn("RULING-431: fix the reporter; do not rewrite the assertion.", prompt)
        self.assertIn("RULING-431: preserve the existing assertion.", prompt)
        self.assertIn("DECIDED", prompt)
        self.assertNotIn("OTHER-TICKET-431", prompt)
        self.assertNotIn(str(self.mission / "decisions.json"), prompt,
                         "the worker must not be sent to the whole Mission ledger")
        write(SCRATCH / "s431-release-prompt.txt", prompt)

    def test_drop_appends_settlement_without_delivery_and_clears_the_cap_gate(self):
        self.park()
        before = self.read("decisions.json")["decisions"]
        state = self.read("state.json")
        state.update(awaitingHuman=True, humanWaitStartedAt=1)
        dump(self.mission / "state.json", state)
        dump(self.mission / "pending.json", {
            "stage": "implement", "escalationType": "cap",
            "questions": ["Resolve the parked ticket."],
        })
        result = self.ceiling("drop", "t-001", "Already delivered by the parent Mission.")
        ledger = self.read("decisions.json")["decisions"]
        self.assertEqual(ledger[:-1], before, "the park must remain in the ledger")
        self.assertEqual(ledger[-1]["policy"], "drop")
        self.assertEqual(ledger[-1]["status"], "SETTLED-WITHOUT-DELIVERY")
        self.assertEqual(ledger[-1]["ticket"], "t-001")
        self.assertEqual(ledger[-1]["attempt"], 3)
        self.assertEqual(ledger[-1]["owner"], "main")
        self.assertEqual(ledger[-1]["workOrderId"], "s431-order")
        self.assertEqual(ledger[-1]["reason"], "Already delivered by the parent Mission.")
        self.assertFalse((self.mission / "tickets/t-001/ceiling.json").exists())
        self.assertFalse((self.mission / "tickets/t-001/result.json").exists(),
                         "a drop must never manufacture green")
        self.assertFalse((self.mission / "pending.json").exists())
        self.assertFalse(self.read("state.json").get("awaitingHuman"))
        self.assertNotIn("humanWaitStartedAt", self.read("state.json"))
        self.assertIn("SETTLED-WITHOUT-DELIVERY", result.stdout)

    def test_drop_without_a_park_refuses_without_changing_the_ledger(self):
        self.park("t-002")
        before = (self.mission / "decisions.json").read_bytes()
        result = self.ceiling("drop", "t-001", "Do not retry it.", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("is not parked", result.stderr)
        self.assertEqual((self.mission / "decisions.json").read_bytes(), before)

    def test_impl_status_and_verify_pass_a_drop_but_still_refuse_a_park(self):
        self.call("git", "checkout", "-q", "lcars/m-ruling")
        write(self.repo / "value.py", "VALUE = 1\n# Delivered sibling work.\n")
        self.call("git", "add", "value.py")
        self.call("git", "commit", "-qm", "deliver sibling")
        delivered = self.call("git", "rev-parse", "HEAD").stdout.strip()
        dump(self.mission / "tickets/t-002/result.json", {
            "ticketId": "t-002", "passed": True, "attempts": 1,
            "summary": "Sibling delivered", "newTests": [], "testEdits": [],
            "flipFlop": "expected",
        })
        write(self.mission / "tickets/t-002/.commit-sha", delivered + "\n")
        write(self.mission / "tickets/t-002/.commit-base", self.base + "\n")
        self.park()
        control = self.run_cli("impl-status").stdout
        self.assertIn("IMPLEMENT: parked wave 1", control)
        refused = self.run_cli("impl-advance", check=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("t-001", refused.stderr)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        self.ceiling("drop", "t-001", "Scope settled by the main ECH.")
        status = self.run_cli("impl-status").stdout
        self.assertIn("IMPLEMENT: complete", status)
        self.assertIn("SETTLED-WITHOUT-DELIVERY: t-001", status)
        self.assertNotIn("Every ticket in every wave is green", status)
        advanced = self.run_cli("impl-advance").stdout
        self.assertEqual(self.read("state.json")["stage"], "verify")
        self.assertIn("SETTLED-WITHOUT-DELIVERY: t-001", advanced)
        self.assertFalse((self.mission / "tickets/t-001/result.json").exists())

    def test_park_gate_names_release_and_drop_never_an_unconsumable_answer(self):
        self.park()
        self.park("t-002")
        self.env["LCARS_ECH_AS"] = "d-worker"
        result = self.run_cli("implement")
        pending = self.read("pending.json")
        for surface in (result.stdout, "\n".join(pending["questions"]),
                        self.run_cli("drive").stdout):
            with self.subTest(surface=surface):
                self.assertIn("release-ticket", surface)
                self.assertIn("drop", surface)
                self.assertIn("retry", surface)
                self.assertIn("without delivery", surface)
                self.assertNotRegex(surface, r"respond(?:\.sh)? answer")
        self.assertTrue(self.read("state.json")["awaitingHuman"])
        self.assertFalse(self.capture.exists(), "a parked wave must not hire a worker")

    def test_nonimplement_ticket_answer_matches_and_clears_its_gate(self):
        self.pending()
        self.respond()
        entry = self.read("answers.json")["answers"][-1]
        self.assertEqual(entry.get("ticketId"), "t-001")
        self.rearm_gate()
        pending = self.read("pending.json")
        pending["ticketId"] = "t-002"
        dump(self.mission / "pending.json", pending)
        refused = self.respond("consume", check=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertTrue(self.read("state.json")["awaitingHuman"])
        pending["ticketId"] = "t-001"
        dump(self.mission / "pending.json", pending)
        self.respond("consume")
        self.assertFalse(self.read("state.json").get("awaitingHuman"))
        self.assertEqual(self.read("answers.json")["answers"], [entry],
                         "consume must not append the same answer again")
        self.pending()
        pending = self.read("pending.json")
        del pending["ticketId"]
        dump(self.mission / "pending.json", pending)
        matched = self.respond()
        self.assertIn("Gate: CLEARED", matched.stdout)
        self.assertFalse(self.read("state.json").get("awaitingHuman"))
        self.assertNotIn("ticketId", self.read("answers.json")["answers"][-1])

    def test_question_quotes_backslashes_and_newlines_round_trip_to_the_matcher(self):
        question = 'Use "reporter" at C:\\notes\\new\\runner?\nKeep \\literal\\ bytes.\n'
        self.pending(question=question)
        self.respond()
        self.assertEqual(self.read("answers.json")["questions"], [question])
        self.assertEqual(self.read("answers.json")["answers"][-1]["questions"], [question])
        self.rearm_gate()
        self.respond("consume")
        self.assertFalse(self.read("state.json").get("awaitingHuman"))

    def test_unmatched_submission_refuses_once_and_preserves_the_gate_and_ledger(self):
        for questions, answer in (([], "Use the existing reporter."),
                                  (["Which reporter should run?"], "   ")):
            with self.subTest(questions=questions, answer=answer):
                self.pending(question="Earlier resolved question?")
                self.respond()
                before = self.read("answers.json")["answers"]
                self.pending()
                pending = self.read("pending.json")
                pending["questions"] = questions
                dump(self.mission / "pending.json", pending)
                result = self.call(
                    "bash", str(SKILLS / "lcars-respond/respond.sh"), "answer",
                    "--mission", "m-ruling", "--answer", answer, check=False)
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                self.assertIn("RESPOND: refused m-ruling", output)
                self.assertNotIn("SUCCESS", output)
                self.assertNotIn("RESPOND: answered", output)
                self.assertNotIn("RESPOND: answer recorded", output)
                self.assertRegex(output, r"(?m)^  Gate: NOT CLEARED$")
                reasons = [line for line in output.splitlines()
                           if line.startswith("  Reason:")]
                self.assertEqual(reasons, [
                    "  Reason: no recorded answer matches this pending stage, questions and ticket"])
                self.assertTrue(self.read("state.json")["awaitingHuman"])
                self.assertEqual(self.read("pending.json"), pending)
                ledger = self.read("answers.json")["answers"]
                self.assertEqual(ledger[:-1], before)
                self.assertEqual(ledger[-1]["answer"], answer)

    def test_dropped_ticket_is_not_rehired_by_a_direct_implement_call(self):
        self.park()
        self.ceiling("drop", "t-001", "Do not spend another session on closed work.")
        self.env["LCARS_ECH_AS"] = "d-worker"
        result = self.run_cli("implement-ticket", "--ticket", "t-001", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SETTLED-WITHOUT-DELIVERY", result.stderr)
        self.assertFalse(self.capture.exists(), "drop must not requeue the ticket")

    def test_captured_input_includes_own_ceiling_reason_but_not_another_tickets(self):
        self.park(reason="CEILING-431: repair the reporter before retrying.")
        self.park("t-002", "PRIVATE-431: unrelated ceiling reason.")
        self.env["LCARS_ECH_AS"] = "d-worker"
        self.run_cli("implement-ticket", "--ticket", "t-001")
        prompt = self.capture.read_text()
        marker = "## Recorded rulings for ticket t-001"
        self.assertIn(marker, prompt)
        block = prompt.split(marker, 1)[1]
        record, _ = json.JSONDecoder().raw_decode(block[block.index("{"):])
        self.assertEqual(record["ceiling"]["reason"],
                         "CEILING-431: repair the reporter before retrying.")
        self.assertTrue(all(entry["ticket"] == "t-001" for entry in record["decisions"]))
        self.assertNotIn("PRIVATE-431", prompt)
        write(SCRATCH / "s431-ceiling-prompt.txt", prompt)

    def test_drop_preserves_sibling_park_and_cannot_inherit_another_work_orders_permission(self):
        self.park()
        self.park("t-002")
        self.pending(stage="implement")
        pending = self.read("pending.json")
        pending["escalationType"] = "cap"
        dump(self.mission / "pending.json", pending)
        self.ceiling("drop", "t-001", "Closed work.")
        self.assertTrue(self.read("state.json")["awaitingHuman"])
        self.assertEqual(self.read("pending.json"), pending)
        before = (self.mission / "decisions.json").read_bytes()
        order_path = self.repo / ".git/lcars/autopilot.json"
        record = json.loads(order_path.read_text())
        record["workOrder"]["id"] = "another-order"
        dump(order_path, record)
        refused = self.ceiling("drop", "t-002", "Do not inherit permission.", check=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("no ceiling permission inherited", refused.stderr)
        self.assertEqual((self.mission / "decisions.json").read_bytes(), before)
        self.assertTrue((self.mission / "tickets/t-002/ceiling.json").exists())


if __name__ == "__main__":
    unittest.main()
