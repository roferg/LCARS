"""Public Implement/Respond controls, with sequential broken-variant proofs."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest


SKILLS = Path(os.environ.get("LCARS_PARK_SKILLS", "skills"))
SCRATCH = Path(".s384")


class TicketPark(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.skills = Path(os.path.relpath(SKILLS, self.repo))
        self.run = self.skills / "lcars-run/run.sh"
        self.respond = self.skills / "lcars-respond/respond.sh"
        self.call("git", "init", "-q", "-b", "lcars/park")
        self.call("git", "config", "user.name", "Fixture")
        self.call("git", "config", "user.email", "fixture@example.invalid")
        self.call("git", "config", "commit.gpgsign", "false")
        self.call("git", "config", "core.hooksPath", ".git/hooks")
        (self.repo / "seed").write_text("seed\n")
        self.call("git", "add", "seed")
        self.call("git", "commit", "-qm", "seed")
        self.mission = self.repo / ".git/lcars/missions/park"
        self.mission.mkdir(parents=True)
        self.write("state.json", {"id": "park", "type": "feature", "title": "Park",
                                 "stage": "implement", "branch": "lcars/park"})
        self.plan = [
            {"id": "t-001", "title": "Export", "description": "Export notes",
             "acceptanceCriteria": ["Export works"], "dependencies": []},
            {"id": "t-002", "title": "Search", "description": "Search notes",
             "acceptanceCriteria": ["Search works"], "dependencies": []},
        ]
        self.write("approved-plan.json", self.plan)
        self.write("waves.json", [{"wave": 1, "tickets": [
            {"id": "t-001", "issue": None}, {"id": "t-002", "issue": None}]}])
        (self.repo / ".git/lcars/config.json").write_text(
            json.dumps({"testCommand": "printf '1 passed\\n'"}))
        (self.repo / "bin").mkdir()
        worker = self.repo / "bin/claude"
        worker.write_text("#!/bin/sh\necho 'Runner needs fixing; no result supplied.'\n")
        worker.chmod(0o755)
        self.env = dict(os.environ, LCARS_GH_BIN="false",
                        LCARS_WORKER_BIN="bin/claude", LCARS_WORKER_CLI="claude",
                        LCARS_TEST_CMD="printf '1 passed\\n'",
                        LCARS_USAGE_CAPTURE="0", LCARS_WORKER_HANG_SECS="0",
                        LCARS_RESPOND_RESUME="0", LCARS_OWNER_ENFORCE="0")
        # Keep the driver's own scratch under the session's named directory.
        self.env["TMPDIR"] = os.path.relpath(self.repo, self.repo) + "/.git/tmp"
        (self.repo / ".git/tmp").mkdir()

    def call(self, *args, **kwargs):
        result = subprocess.run(args, cwd=self.repo, capture_output=True,
                                text=True, timeout=120, **kwargs)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def write(self, name, value):
        (self.mission / name).write_text(json.dumps(value, indent=2) + "\n")

    def read(self, name):
        return json.loads((self.mission / name).read_text())

    def park(self):
        self.output = self.call("bash", str(self.run), "implement-ticket",
                                "--mission", "park", "--ticket", "t-001", env=self.env)
        self.assertTrue(self.read("state.json")["awaitingHuman"], self.output)
        return json.dumps(self.read("pending.json"))

    def answer(self, *flags):
        return self.call("bash", str(self.respond), "answer", "--mission", "park",
                         "--answer", "Retry this ticket.", *flags, env=self.env)

    def test_lifetime_survives_answer_and_redrive(self):
        self.assertIn("Attempt 3 on this ticket", self.park())
        self.answer()
        self.assertIn("Attempt 6 on this ticket", self.park())
        self.assertIn("Attempt 6 on this ticket", self.output)
        self.assertIn("Attempt 6 on this ticket", self.read("state.json")["pendingQuestion"])

    def test_change_records_and_retry_after_fix(self):
        worker = self.repo / "bin/claude"
        worker.write_text("#!/bin/sh\nbin/pnpm >.git/fixed-retry 2>&1\n"
                          "rc=$?\ncat .git/fixed-retry\nexit \"$rc\"\n")
        self.park()
        self.assertFalse((self.repo / "bin/pnpm").exists())
        self.assertRegex((self.repo / ".git/fixed-retry").read_text(),
                         r"(not found|No such file or directory)")
        self.answer("--no-change")
        entry = self.read("answers.json")["answers"][-1]
        self.assertEqual(entry.get("ticketId"), "t-001")
        self.assertEqual(entry.get("whatChanged"), "No change reported.")
        self.assertIs(entry.get("changeReported"), False)
        pending = self.park()
        self.assertIn("the last 1 answers reported no change", pending)
        self.assertIn("No change reported.", pending)
        # A real machine fix is declared, persisted verbatim, and does not
        # require the harness to judge whether that fix is good enough.
        tool = self.repo / "bin/pnpm"
        tool.write_text("#!/bin/sh\necho 'pnpm fixture now launches'\n")
        tool.chmod(0o755)
        self.answer("--changed", "Installed pnpm.")
        self.assertNotIn("awaitingHuman", self.read("state.json"))
        entry = self.read("answers.json")["answers"][-1]
        self.assertEqual(entry.get("whatChanged"), "Installed pnpm.")
        self.assertIs(entry.get("changeReported"), True)
        pending = self.park()
        self.assertIn("Attempt 9 on this ticket", pending)
        self.assertIn("the last 0 answers reported no change", pending)
        self.assertIn("1 prior answers reported no change", pending)
        self.assertIn("Installed pnpm.", pending)
        self.assertEqual((self.repo / ".git/fixed-retry").read_text(),
                         "pnpm fixture now launches\n")
        self.assertEqual(len(self.read("answers.json")["answers"]), 2)

    def quickpark(self):
        self.env["LCARS_WORKER_TRIES"] = "1"
        return self.park()

    def test_named_exits_resolve(self):
        self.quickpark()
        questions = self.read("pending.json")["questions"]
        commands = {}
        for label in ("Fix the cause and re-answer:", "Defer ticket:", "Re-file without this ticket:"):
            command = next((q.split(label, 1)[1].strip()
                            for q in questions if q.startswith(label)), None)
            self.assertIsNotNone(command, f"missing exit {label}: {questions}")
            words = shlex.split(command)
            self.assertEqual(words[0], "bash")
            self.assertTrue((self.repo / words[1]).is_file(), command)
            commands[label] = words
        self.call(*commands["Fix the cause and re-answer:"], env=self.env)
        self.quickpark()
        self.call(*commands["Defer ticket:"], env=self.env)
        self.assertEqual([t["id"] for t in self.read("approved-plan.json")], ["t-002"])
        self.call(*commands["Re-file without this ticket:"], env=self.env)
        ideas = list((self.repo / ".git/lcars/missions").glob("*/idea.md"))
        self.assertEqual(len(ideas), 1)
        self.assertNotIn("defer-ticket", ideas[0].read_text())

    def test_last_ticket_has_no_defer_exit(self):
        self.write("approved-plan.json", self.plan[:1])
        self.assertNotIn("defer-ticket", self.quickpark())
        self.assertIn("Fix the cause and re-answer:", self.output)
        self.assertIn("Re-file without this ticket:", self.output)

    def test_dependency_has_no_defer_exit(self):
        self.plan[1]["dependencies"] = ["t-001"]
        self.write("approved-plan.json", self.plan)
        self.assertNotIn("defer-ticket", self.quickpark())

    def test_scaffold_has_no_defer_exit(self):
        state = self.read("state.json")
        state["missionType"] = "initialization"
        self.write("state.json", state)
        self.assertNotIn("defer-ticket", self.quickpark())

    def test_existing_deferral_has_no_defer_exit(self):
        (self.mission / "deferrals/t-001").mkdir(parents=True)
        self.assertNotIn("defer-ticket", self.quickpark())

    def test_committed_ticket_has_no_defer_exit(self):
        ticket = self.mission / "tickets/t-001"
        ticket.mkdir(parents=True)
        (ticket / ".commit-sha").write_text("already committed\n")
        self.assertNotIn("defer-ticket", self.quickpark())

    def test_history_is_per_ticket_and_stage(self):
        self.write("answers.json", {"answers": [
            {"stage": "implement", "ticketId": "t-001", "changeReported": False,
             "whatChanged": "No change reported."},
            {"stage": "implement", "ticketId": "t-002", "changeReported": True,
             "whatChanged": "Changed a different ticket."},
            {"stage": "validate", "ticketId": "t-001", "changeReported": True,
             "whatChanged": "Changed the scope."},
            {"stage": "implement", "answer": "Legacy answer without declarations."},
        ]})
        pending = self.quickpark()
        self.assertIn("1 prior answers reported no change; the last 1 answers", pending)
        self.assertIn("Last change statement: No change reported.", pending)
        self.assertNotIn("Changed a different ticket.", pending)
        self.assertNotIn("Changed the scope.", pending)

    def test_answer_wrapper_and_omission_never_block(self):
        self.quickpark()
        self.call("bash", str(self.skills / "lcars-answer/answer.sh"), "respond",
                  "--mission", "park", "--answer", "Retry", "--changed",
                  "Installed pnpm.", env=self.env)
        self.assertEqual(self.read("answers.json")["answers"][-1].get("whatChanged"),
                         "Installed pnpm.")
        self.quickpark()
        self.answer()
        entry = self.read("answers.json")["answers"][-1]
        self.assertEqual(entry.get("whatChanged"), "No change reported.")
        self.assertIs(entry.get("changeReported"), False)
        self.assertNotIn("awaitingHuman", self.read("state.json"))

    def test_missing_change_value_does_not_hang(self):
        for script, verb in ((self.respond, "answer"),
                             (self.skills / "lcars-answer/answer.sh", "respond")):
            with self.subTest(script=str(script)):
                try:
                    result = subprocess.run(
                        ["bash", str(script), verb, "--mission", "park",
                         "--answer", "Retry", "--changed"],
                        cwd=self.repo, env=self.env, text=True,
                        capture_output=True, timeout=5)
                except subprocess.TimeoutExpired:
                    self.fail("missing --changed value loops in argument parsing")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--changed needs a sentence", result.stderr)


def mutations(selected=()):
    """Each deliberately broken tree must fail its designated public control."""
    SCRATCH.mkdir(exist_ok=True)
    targets = ("lcars-run/run.sh", "lcars-run/ticket-history.py",
               "lcars-run/defer-ticket.py", "lcars-respond/respond.sh",
               "lcars-answer/answer.sh")
    originals = {name: (SKILLS / name).read_text() for name in targets}
    variants = [
        ("retry exit missing", "named_exits_resolve", "lcars-run/run.sh",
         "Fix the cause and re-answer:", "Retry elsewhere:"),
        ("defer exit missing", "named_exits_resolve", "lcars-run/run.sh",
         "Defer ticket:", "Move elsewhere:"),
        ("refile exit missing", "named_exits_resolve", "lcars-run/run.sh",
         "Re-file without this ticket:", "Start elsewhere:"),
        ("retry command unresolved", "named_exits_resolve", "lcars-run/run.sh",
         'answer --mission %q --answer "<direction>"',
         'answer-typo --mission %q --answer "<direction>"'),
        ("defer command unresolved", "named_exits_resolve", "lcars-run/run.sh",
         "Defer ticket: bash %q defer-ticket", "Defer ticket: bash %q defer-typo"),
        ("refile command unresolved", "named_exits_resolve", "lcars-run/run.sh",
         'Re-file without this ticket: bash %q --park',
         'Re-file without this ticket: bash %q --park-typo'),
        ("last ticket wrongly offered", "last_ticket_has_no_defer_exit",
         "lcars-run/defer-ticket.py", "if len(plan) <= 1:", "if False:"),
        ("dependent wrongly offered", "dependency_has_no_defer_exit",
         "lcars-run/defer-ticket.py", "if dependents:", "if False:"),
        ("scaffold wrongly offered", "scaffold_has_no_defer_exit",
         "lcars-run/defer-ticket.py",
         'if state.get("missionType") == "initialization" and ticket_id == first:',
         "if False:"),
        ("existing deferral wrongly offered", "existing_deferral_has_no_defer_exit",
         "lcars-run/defer-ticket.py", "if follow.exists() or archive.exists():", "if False:"),
        ("committed ticket wrongly offered", "committed_ticket_has_no_defer_exit",
         "lcars-run/defer-ticket.py",
         'if (mission / "tickets" / ticket_id / ".commit-sha").exists():', "if False:"),
        ("lifetime reset to per-drive", "lifetime_survives_answer_and_redrive",
         "lcars-run/run.sh",
         '"$MISSION_DIR" "$TICKET" "$awtry")', '"$MISSION_DIR" "$TICKET" "$sessions")'),
        ("ticket identity lost", "change_records_and_retry_after_fix",
         "lcars-respond/respond.sh", 'entry["ticketId"] = pending["ticketId"]',
         'entry["ticketId"] = "other"'),
        ("change sentence lost", "change_records_and_retry_after_fix",
         "lcars-respond/respond.sh", 'entry["whatChanged"] = changed or "No change reported."',
         'entry["whatChanged"] = "Lost statement."'),
        ("no-change misrecorded", "change_records_and_retry_after_fix",
         "lcars-respond/respond.sh", 'entry["changeReported"] = bool(changed)',
         'entry["changeReported"] = True'),
        ("total erased", "change_records_and_retry_after_fix",
         "lcars-run/ticket-history.py",
         'unchanged = sum(entry.get("changeReported") is False for entry in records)',
         "unchanged = 0"),
        ("streak never resets after fix", "change_records_and_retry_after_fix",
         "lcars-run/ticket-history.py",
         'if entry.get("changeReported") is not False:', "if False:"),
        ("other ticket counted", "history_is_per_ticket_and_stage",
         "lcars-run/ticket-history.py",
         'and entry.get("ticketId") == ticket_id', ""),
        ("other stage counted", "history_is_per_ticket_and_stage",
         "lcars-run/ticket-history.py",
         'entry.get("stage") == "implement" and ', ""),
        ("real fix answer blocked", "change_records_and_retry_after_fix",
         "lcars-respond/respond.sh", '  answers_append "$stage"\n',
         '  [ -z "$WHAT_CHANGED" ] || die "mutant refuses real fix"\n'
         '  answers_append "$stage"\n'),
        ("omitted statement blocks answer", "answer_wrapper_and_omission_never_block",
         "lcars-respond/respond.sh", '  answers_append "$stage"\n',
         '  [ -n "$WHAT_CHANGED" ] || die "mutant refuses omission"\n'
         '  answers_append "$stage"\n'),
        ("wrapper loses statement", "answer_wrapper_and_omission_never_block",
         "lcars-answer/answer.sh",
         '${CHANGE_ARGS[@]+"${CHANGE_ARGS[@]}"}', '""'),
        ("respond missing value hangs", "missing_change_value_does_not_hang",
         "lcars-respond/respond.sh",
         '    --changed)\n'
         '      [ $# -ge 2 ] || die "--changed needs a sentence; use --no-change if nothing changed."\n'
         '      WHAT_CHANGED="$2"; shift 2 ;;',
         '    --changed) WHAT_CHANGED="${2:-}"; shift 2 ;;'),
        ("wrapper missing value hangs", "missing_change_value_does_not_hang",
         "lcars-answer/answer.sh",
         '    --changed)\n'
         '      [ $# -ge 2 ] || die "--changed needs a sentence; use --no-change if nothing changed."\n'
         '      CHANGE_ARGS=(--changed "$2"); shift 2 ;;',
         '    --changed) CHANGE_ARGS=(--changed "${2:-}"); shift 2 ;;'),
    ]
    if selected:
        unknown = set(selected) - {variant[0] for variant in variants}
        if unknown:
            raise RuntimeError(f"unknown mutations: {sorted(unknown)}")
        variants = [variant for variant in variants if variant[0] in selected]
    caught = 0
    with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
        tree = Path(tmp) / "skills"
        tree.mkdir()
        edited_dirs = {Path(name).parts[0] for name in targets}
        for directory in SKILLS.iterdir():
            destination = tree / directory.name
            if directory.name not in edited_dirs:
                destination.symlink_to(os.path.relpath(directory, destination.parent),
                                       target_is_directory=directory.is_dir())
                continue
            destination.mkdir()
            for source in directory.iterdir():
                target = destination / source.name
                name = str(Path(directory.name) / source.name)
                if name in originals:
                    target.write_text(originals[name])
                else:
                    target.symlink_to(os.path.relpath(source, target.parent),
                                      target_is_directory=source.is_dir())
        env = dict(os.environ, LCARS_PARK_SKILLS=str(tree), PYTHONDONTWRITEBYTECODE="1")
        # A passing variant tree distinguishes test equipment breakage from a kill.
        baseline = subprocess.run(
            ["python3", "tests/lib/ticket-park.py", "TicketPark.test_named_exits_resolve"],
            env=env, text=True, capture_output=True, timeout=300)
        if baseline.returncode:
            raise RuntimeError("unmutated tree failed:\n" + baseline.stdout + baseline.stderr)
        print("PASS unmutated variant-tree command controls", flush=True)
        for label, control, name, old, new in variants:
            source = originals[name]
            if source.count(old) != 1:
                raise RuntimeError(f"{label}: expected one mutation target, got {source.count(old)}")
            (tree / name).write_text(source.replace(old, new))
            result = subprocess.run(
                ["python3", "tests/lib/ticket-park.py", f"TicketPark.test_{control}"],
                env=env, text=True, capture_output=True, timeout=420)
            (tree / name).write_text(source)
            output = result.stdout + result.stderr
            if result.returncode != 1 or "FAIL:" not in output or "ERROR:" in output:
                raise RuntimeError(f"{label}: survived or equipment broke:\n{output}")
            caught += 1
            print(f"CAUGHT {label}: test_{control}", flush=True)
    print(f"{caught}/{len(variants)} mutations caught "
          f"({'selected rerun' if selected else 'default, not opt-in'})", flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--mutations"]:
        mutations(sys.argv[2:])
    elif sys.argv[1:]:
        unittest.main()
    else:
        result = unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(TicketPark))
        if not result.wasSuccessful():
            sys.exit(1)
        mutations()
