"""Correction's public CLI seam, backed by disposable git repositories."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import re
import hashlib


SKILLS = Path("skills")


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value)


def dump(path, value):
    write(path, json.dumps(value, indent=2) + "\n")


class Correction(unittest.TestCase):
    def setUp(self):
        scratch = Path(".s414")
        scratch.mkdir(exist_ok=True)
        if os.environ.get("LCARS_S414_PROOF") == "1":
            self.repo = Path("../../lcars-fixtures/s414-repo")
            if self.repo.exists():
                self.fail("disposable proof path already exists; refusing to reuse it")
            self.repo.mkdir()
            self.addCleanup(lambda path=self.repo: shutil.rmtree(path))
        else:
            self.tmp = tempfile.TemporaryDirectory(prefix="correction-", dir=scratch)
            self.addCleanup(self.tmp.cleanup)
            self.repo = Path(self.tmp.name)
        self.env = dict(os.environ, CI="1", LCARS_GH_BIN="true",
                        LCARS_NOTIFY="true", LCARS_OWNER_ENFORCE="0",
                        LCARS_USAGE_CAPTURE="0", PYTHONDONTWRITEBYTECODE="1")
        self.script = os.path.relpath(SKILLS / "lcars-run/run.sh", self.repo)
        self.env["LCARS_RUN_BIN"] = self.script
        self.call("git", "init", "-q", "-b", "fixture")
        self.call("git", "config", "user.name", "S414 implementor")
        self.call("git", "config", "user.email", "s414@example.invalid")
        self.call("git", "config", "commit.gpgsign", "false")
        self.call("git", "config", "core.hooksPath", ".git/hooks")
        dump(self.repo / "package.json", {"private": True, "name": "root",
                                         "packageManager": "pnpm@10.24.0"})
        write(self.repo / "pnpm-workspace.yaml", "packages:\n  - packages/*\n")
        for package in ("a", "b"):
            dump(self.repo / f"packages/{package}/package.json", {
                "name": package, "version": "1.0.0", "private": True})
            write(self.repo / f"packages/{package}/value.js", "module.exports = 0;\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "base")
        self.md = self.repo / ".git/lcars/missions/m-correct"
        dump(self.md / "state.json", {
            "id": "m-correct", "stage": "implement", "branch": "fixture",
            "base": "fixture", "type": "feature", "title": "Values become two"})
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "node",
            "testCommand": 'node --test "$LCARS_TESTS_DIR"', "gateTimeout": 20})
        self.ticket = {
            "id": "t-003", "title": "Values become two",
            "description": "Set both package values to two.",
            "acceptanceCriteria": ["Both packages export two."],
            "estimatedReadLoc": 10, "estimatedTestLoc": 10, "estimatedNewLoc": 2,
            "rationale": "One behavior", "dependencies": [],
            "relevantFiles": ["packages/a/value.js", "packages/b/value.js"],
            "testFiles": ["packages/a/tests/value.test.js"],
        }
        self.plan = [dict(self.ticket, id="t-001",
                          relevantFiles=["packages/a/value.js"]),
                     dict(self.ticket, id="t-002",
                          relevantFiles=["packages/a/value.js"]),
                     self.ticket]
        for name in ("plan.json", "approved-plan.json"):
            dump(self.md / name, self.plan)
        dump(self.md / "waves.json", [
            {"wave": 1, "tickets": [{"id": t["id"], "title": t["title"],
                                      "issue": None} for t in self.plan]}])
        self.parts = [copy.deepcopy(self.ticket), copy.deepcopy(self.ticket)]
        self.parts[0].update(id="t-003-a", relevantFiles=["packages/a/value.js"])
        self.parts[1].update(dependencies=["t-003-a"],
                             relevantFiles=["packages/b/value.js"],
                             testFiles=["packages/b/tests/value.test.js"])

    def run_command(self, *args, env=None):
        return subprocess.run(args, cwd=self.repo, env=env or self.env,
                              text=True, capture_output=True, timeout=60,
                              stdin=subprocess.DEVNULL)

    def call(self, *args):
        result = self.run_command(*args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def snapshot(self):
        return {str(p.relative_to(self.md)): p.read_bytes()
                for p in self.md.rglob("*") if p.is_file()
                and p.name not in ("driver.json", "pid")}

    def raw_ticket(self, text, tid):
        decoder = json.JSONDecoder()
        for match in re.finditer(r"\{", text):
            try:
                value, end = decoder.raw_decode(text, match.start())
            except ValueError:
                continue
            if isinstance(value, dict) and value.get("id") == tid:
                return text[match.start():end].encode()
        self.fail(f"missing raw ticket {tid}")

    def correct(self, parts=None, ticket="t-003", reason="Split package-local proof"):
        dump(self.repo / ".git/proposal.json", self.parts if parts is None else parts)
        return self.run_command("bash", self.script, "correct-ticket",
                                "--mission", "m-correct", "--ticket", ticket,
                                "--plan", ".git/proposal.json", "--detail", reason)

    def refused(self, expected, **kwargs):
        before = self.snapshot()
        result = self.correct(**kwargs)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(expected, result.stderr)
        self.assertEqual(before, self.snapshot(), "a refusal changed Mission artifacts")

    def test_scope_change_refused_without_writes(self):
        self.parts[1]["acceptanceCriteria"] = ["Also publish values over HTTP."]
        self.refused("scope is immutable")

    def test_false_green_cannot_drop_tests_or_implementation(self):
        for field in ("testFiles", "relevantFiles"):
            with self.subTest(field=field):
                parts = copy.deepcopy(self.parts)
                parts[0][field] = []
                self.refused("cannot remove", parts=parts)

    def test_delivered_ticket_refused_without_writes(self):
        dump(self.md / "tickets/t-003/result.json", {"passed": True})
        self.refused("already delivered")
        (self.md / "tickets/t-003/result.json").unlink()
        write(self.md / "tickets/t-003/.commit-sha", self.call("git", "rev-parse", "HEAD"))
        self.refused("recorded commit")

    def test_existing_failing_proof_cannot_be_reset_by_split(self):
        for name, value in (
                ("result.json", '{"passed": false}\n'),
                ("gate-signal.txt", "flip-flop: parent tests are green\n"),
                ("flip-flop.json", '{"parentExit": 0, "tipExit": 0}\n')):
            with self.subTest(evidence=name):
                path = self.md / "tickets/t-003" / name
                write(path, value)
                self.refused("existing proof")
                path.unlink()

    def test_s413_plan_time_check_refuses_uncovered_split(self):
        self.parts[0]["relevantFiles"] = self.ticket["relevantFiles"]
        self.parts[1]["relevantFiles"] = []
        self.refused("changed implementation package roots are not covered")

    def seamed_plan(self):
        declarations = {
            "seams": [{
                "producer": "value writer emits {value}",
                "consumer": "value reader parses {value}",
                "roundTripTest": "tests/value-roundtrip.test.js",
                "roundTripProof": "Calls the real writer and gives its output to the real reader.",
            }],
            "entrypoints": [{
                "kind": "cli", "path": "bin/value",
                "realRunTest": "tests/value-cli.test.js",
                "realRunProof": "Runs the real CLI from the repository root.",
            }],
        }
        for ticket in self.plan + self.parts:
            ticket.update(copy.deepcopy(declarations))
        for name in ("plan.json", "approved-plan.json"):
            write(self.md / name, "[\n" + ",\n".join(
                "{\n" + ",\n".join(
                    f"  {json.dumps(key)}: {json.dumps(value)}"
                    for key, value in ticket.items()) + "\n}"
                for ticket in self.plan) + "\n]\n")

    def plan_check(self):
        return self.run_command(
            "bash", self.script, "plan-check", "--mission", "m-correct",
            "--plan", str(Path(".git/lcars/missions/m-correct/approved-plan.json")))

    def test_seams_and_entrypoints_round_trip_through_correction(self):
        self.ticket["relevantFiles"] = ["packages/a/value.js"]
        self.parts[1].update(
            relevantFiles=["packages/a/value.js"],
            testFiles=["packages/a/tests/value.test.js"])
        self.seamed_plan()
        original = self.plan_check()
        self.assertEqual(original.returncode, 0, original.stdout + original.stderr)
        result = self.correct()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        checked = self.plan_check()
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        saved = json.loads((self.md / "approved-plan.json").read_text())
        self.assertEqual(saved, self.plan[:-1] + self.parts)

    def test_seamed_correction_still_refuses_missing_required_field(self):
        self.seamed_plan()
        for name in ("plan.json", "approved-plan.json"):
            path = self.md / name
            path.write_text(path.read_text().replace('  "rationale": "One behavior",', "", 1))
        checked = self.plan_check()
        self.assertNotEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertIn('missing "rationale"', checked.stdout + checked.stderr)
        before = self.snapshot()
        result = self.correct()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('missing "rationale"', result.stdout + result.stderr)
        self.assertEqual(before, self.snapshot())

    def test_recorded_split_preserves_other_ticket_bytes_and_ledger(self):
        dump(self.md / "decisions.json", {"decisions": [
            {"detail": "Previous captain decision", "ts": 1}]})
        write(self.md / "events.jsonl", '{"type":"ticket_done","ticket":"t-001"}\n')
        for tid in ("t-001", "t-002"):
            dump(self.md / f"tickets/{tid}/result.json", {"passed": True})
            write(self.md / f"tickets/{tid}/.commit-sha", "delivered\n")
        # Deliberately noncanonical formatting: an object equality assertion
        # would miss rewriting these neighboring tickets.
        for name in ("plan.json", "approved-plan.json"):
            path = self.md / name
            path.write_text(path.read_text().replace(
                '"id": "t-001"', '"id" :    "t-001"').replace(
                '"id": "t-002"', '"id" :    "t-002"'))
            path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        waves_path = self.md / "waves.json"
        waves_path.write_bytes(waves_path.read_bytes().replace(b"\n", b"\r\n"))
        before = self.snapshot()
        result = self.correct()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        after = self.snapshot()
        for tid in ("t-001", "t-002"):
            for name in ("plan.json", "approved-plan.json", "waves.json"):
                self.assertEqual(self.raw_ticket(before[name].decode(), tid),
                                 self.raw_ticket(after[name].decode(), tid), (tid, name))
            for name, value in before.items():
                if name.startswith(f"tickets/{tid}/"):
                    self.assertEqual(value, after[name], name)
        self.assertEqual(before["state.json"], after["state.json"])
        self.assertTrue(after["events.jsonl"].startswith(before["events.jsonl"]))
        ledger = json.loads(after["decisions.json"])["decisions"]
        self.assertEqual(ledger[0], {"detail": "Previous captain decision", "ts": 1})
        record = ledger[-1]
        self.assertEqual(record["policy"], "correct-ticket")
        self.assertEqual(record["ticket"], "t-003")
        self.assertEqual(record["who"], "S414 implementor <s414@example.invalid>")
        self.assertEqual(record["reason"], "Split package-local proof")
        self.assertGreater(record["ts"], 1)
        self.assertEqual(record["before"], self.ticket)
        self.assertEqual(record["after"], self.parts)
        plan = json.loads(after["approved-plan.json"])
        self.assertEqual(plan[-2:], self.parts)
        waves = json.loads(after["waves.json"])
        ids = [t["id"] for w in waves for t in w["tickets"]]
        self.assertEqual(ids.count("t-003"), 1)
        self.assertLess(ids.index("t-003-a"), ids.index("t-003"))
        web = os.path.relpath(Path("web"), self.repo)
        env = dict(self.env, PYTHONPATH=web)
        board = self.run_command("python3", "-c",
            "import json; from lcars_serve.local_adapter import LocalAdapter; "
            "print(json.dumps(LocalAdapter('.', read_only=True).mission('m-correct')))",
            env=env)
        self.assertEqual(board.returncode, 0, board.stderr)
        activity = json.loads(board.stdout)["activity"]
        event = next(e for e in activity if e["type"] == "plan_corrected")
        self.assertEqual(event["data"], record)
        standup = os.path.relpath(SKILLS / "lcars-standup/standup.sh", self.repo)
        self.call("bash", standup, "--mission", "m-correct")
        document = json.loads(
            (self.repo / ".git/lcars/standups/latest/standup.json").read_text())
        self.assertIn(record, [d["record"] for d in document["decisions"]])

    def test_split_cannot_reuse_ids_or_detach_dependency_gates(self):
        cases = []
        parts = copy.deepcopy(self.parts)
        parts[0]["id"] = "t-001"
        parts[1]["dependencies"] = ["t-001"]
        cases.append(parts)
        parts = copy.deepcopy(self.parts)
        parts[1]["id"] = "t-replacement"
        cases.append(parts)
        parts = copy.deepcopy(self.parts)
        parts[1]["dependencies"] = []
        cases.append(parts)
        for parts in cases:
            with self.subTest(parts=parts):
                self.refused("split identity/dependency contract", parts=parts)

    def test_existing_criteria_can_be_distributed_but_not_removed(self):
        criteria = ["Package a exports two.", "Package b exports two."]
        self.ticket["acceptanceCriteria"] = criteria
        self.parts[0]["acceptanceCriteria"] = criteria[:1]
        self.parts[1]["acceptanceCriteria"] = criteria[1:]
        for name in ("plan.json", "approved-plan.json"):
            dump(self.md / name, self.plan)
        parts = copy.deepcopy(self.parts)
        parts[1]["acceptanceCriteria"] = criteria[:1]
        self.refused("scope is immutable", parts=parts)
        result = self.correct()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_silent_or_delegated_correction_refused(self):
        self.refused("recorded reason", reason="  ")
        for key, value in (("LCARS_WORKER_ROLE", "implementor"),
                           ("LCARS_ECH_AS", "delegate"),
                           ("LCARS_ECH_CALLER", "delegate")):
            with self.subTest(identity=key):
                self.env[key] = value
                self.refused("captain or main")
                self.env.pop(key)

    def test_incomplete_correction_blocks_build_and_another_edit(self):
        dump(self.md / "correction-pending.json", {"archive": "corrections/interrupted"})
        self.refused("incomplete correction")
        result = self.run_command("bash", self.script, "impl-status",
                                  "--mission", "m-correct")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("incomplete correction", result.stderr)

    def test_partial_publish_has_a_visible_audit_before_plan_changes(self):
        # Fail at the filesystem boundary, after staging but during publication.
        tools = self.repo / ".git/fault-tools"
        write(tools / "sitecustomize.py",
              "import os\n"
              "_replace = os.replace\n"
              "def replace(source, target, *args, **kwargs):\n"
              "    if str(target).endswith('/approved-plan.json'):\n"
              "        raise OSError('injected rename failure')\n"
              "    return _replace(source, target, *args, **kwargs)\n"
              "os.replace = replace\n")
        self.env["PYTHONPATH"] = str(tools.resolve())
        before = (self.md / "plan.json").read_bytes()
        result = self.correct()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("injected rename failure", result.stderr)
        self.assertNotEqual(before, (self.md / "plan.json").read_bytes())
        self.assertTrue((self.md / "correction-pending.json").is_file())
        self.assertTrue((self.md / "decisions.json").is_file(),
                        "partial plan changes must never precede their audit")
        record = json.loads((self.md / "decisions.json").read_text())["decisions"][-1]
        self.assertEqual(record["before"], self.ticket)
        self.assertEqual(record["after"], self.parts)
        events = [json.loads(line) for line in
                  (self.md / "events.jsonl").read_text().splitlines()]
        self.assertEqual(events[-1]["data"], record)
        blocked = self.run_command("bash", self.script, "impl-status",
                                   "--mission", "m-correct")
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("incomplete correction", blocked.stderr)

    def test_active_driver_and_dirty_code_are_not_plan_corrections(self):
        write(self.md / "driver.lock/pid", str(os.getpid()))
        self.refused("a driver is running")
        (self.md / "driver.lock/pid").unlink()
        (self.md / "driver.lock").rmdir()
        write(self.repo / "packages/a/value.js", "module.exports = -1;\n")
        self.refused("clean committed tree")

    def test_unknown_ticket_is_an_actionable_refusal(self):
        self.refused("no unique ticket t-missing", ticket="t-missing")

    def test_real_runner_delivered_neighbors_correct_and_drive_to_verify(self):
        for package in ("a", "b"):
            write(self.repo / f"packages/{package}/value.js",
                  "module.exports = {stable: 0, extra: 0, value: 0};\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "two independent behaviors per package")
        for index, package in enumerate(("a", "b")):
            self.plan[index].update(
                title=f"Stable {package} is one",
                description=f"Stable {package} is one",
                acceptanceCriteria=[f"Stable {package} is one"],
                relevantFiles=[f"packages/{package}/value.js"],
                testFiles=[f"packages/{package}/tests/stable.test.js"])
        criteria = ["Package a value is two", "Package b value is two"]
        self.ticket["acceptanceCriteria"] = criteria
        self.parts[0]["acceptanceCriteria"] = criteria[:1]
        self.parts[1]["acceptanceCriteria"] = criteria[1:]
        third = copy.deepcopy(self.plan[0])
        third.update(id="t-green-003", title="Extra a is one",
                     description="Extra a is one", acceptanceCriteria=["Extra a is one"],
                     testFiles=["packages/a/tests/extra.test.js"])
        self.plan.insert(2, third)
        for name in ("plan.json", "approved-plan.json"):
            dump(self.md / name, self.plan)
        dump(self.md / "waves.json", [
            {"wave": 1, "tickets": [{"id": t["id"], "title": t["title"],
                                      "issue": None} for t in self.plan]}])
        # A paid engine must be impossible, including on an unexpected retry.
        for engine in ("claude", "copilot"):
            path = self.repo / ".git/tools" / engine
            write(path, "#!/bin/sh\nprintf called >> .git/unexpected-engine\nexit 91\n")
            path.chmod(0o755)
        self.env["PATH"] = str((self.repo / ".git/tools").resolve()) + ":" + self.env["PATH"]
        transcript = []

        def cli(*args):
            output = self.call("bash", self.script, *args, "--mission", "m-correct")
            transcript.append({"command": list(args), "output": output})
            return output

        def deliver(tid, package, field, expected):
            parent = self.call("git", "rev-parse", "HEAD").strip()
            primary, script, env = self.repo, self.script, self.env
            worktree = self.md / "worktrees" / tid
            self.call("git", "worktree", "add", "-q", "--detach",
                      str(worktree.relative_to(primary)), parent)
            owner = os.path.relpath(SKILLS / "lcars-run/worktree-owner.py", primary)
            self.call("python3", owner, "record", str(worktree.relative_to(primary)),
                      "ticket", f"m-correct/{tid}")
            self.repo = worktree
            self.script = os.path.relpath(SKILLS / "lcars-run/run.sh", worktree)
            self.env = dict(env, LCARS_TICKET_WORKTREE=str(worktree.resolve()))
            path = f"packages/{package}/tests/{field}.test.js"
            write(self.repo / path,
                  "const {test} = require('node:test');\n"
                  "const assert = require('node:assert/strict');\n"
                  f"test('{package} {field} is {expected}', () => "
                  f"assert.equal(require('../value.js').{field}, {expected}));\n")
            red = self.run_command("node", "--test", path)
            self.assertEqual(red.returncode, 1, red.stdout + red.stderr)
            self.assertIn("ERR_ASSERTION", red.stdout + red.stderr)
            transcript.append({"ticket": tid, "testBeforeCode": "assertion-red",
                               "output": red.stdout + red.stderr})
            source = self.repo / f"packages/{package}/value.js"
            write(source, re.sub(rf"{field}: \d+", f"{field}: {expected}",
                                 source.read_text()))
            result = {"ticketId": tid, "passed": True, "attempts": 1,
                      "summary": f"{package} {field} is {expected}",
                      "newTests": [path], "testEdits": [], "flipFlop": "expected"}
            dump(self.md / f"tickets/{tid}/result.json", result)
            supplied = self.md / "supplied-result.json"
            dump(supplied, result)
            output = cli("flip-flop-gate-test", "--ticket", tid, "--sha", parent)
            self.assertIn("FFRC=0", output)
            output = cli("declared-edits-guard-test", "--ticket", tid, "--sha", parent)
            self.assertIn("DERC=0", output)
            cli("impl-save-result", "--ticket", tid,
                "--result", os.path.relpath(supplied, worktree))
            self.assertTrue(json.loads(
                (self.md / f"tickets/{tid}/result.json").read_text())["passed"])
            self.assertTrue((self.md / f"tickets/{tid}/.commit-sha").is_file())
            self.repo, self.script, self.env = primary, script, env
            sha = (self.md / f"tickets/{tid}/.commit-sha").read_text().strip()
            self.call("git", "merge", "--ff-only", "-q", sha)
            self.call("python3", owner, "remove", str(worktree.relative_to(primary)),
                      "ticket", f"m-correct/{tid}")
            self.assertFalse((primary / ".git/unexpected-engine").exists())

        deliver("t-001", "a", "stable", 1)
        deliver("t-002", "b", "stable", 1)
        deliver("t-green-003", "a", "extra", 1)
        green_ids = ("t-001", "t-002", "t-green-003")
        before = self.snapshot()
        delivered = {k: v for k, v in before.items()
                     if any(k.startswith(f"tickets/{tid}/") for tid in green_ids)}
        original_ticket_bytes = {
            f"{name}:{tid}": self.raw_ticket(before[name].decode(), tid)
            for name in ("plan.json", "approved-plan.json", "waves.json")
            for tid in green_ids}
        green_tests = {
            f"packages/{p}/tests/stable.test.js":
                (self.repo / f"packages/{p}/tests/stable.test.js").read_bytes()
            for p in ("a", "b")}
        green_tests["packages/a/tests/extra.test.js"] = (
            self.repo / "packages/a/tests/extra.test.js").read_bytes()
        commits = {tid: (self.md / f"tickets/{tid}/.commit-sha").read_text().strip()
                   for tid in green_ids}
        check = self.run_command("bash", self.script, "plan-check", "--mission",
                                 "m-correct", "--plan",
                                 ".git/lcars/missions/m-correct/approved-plan.json")
        self.assertNotEqual(check.returncode, 0)
        self.assertIn("not covered", check.stderr)
        corrected = self.correct()
        self.assertEqual(corrected.returncode, 0, corrected.stdout + corrected.stderr)
        for name, value in delivered.items():
            self.assertEqual(value, self.snapshot()[name], name)
        for key, value in original_ticket_bytes.items():
            name, tid = key.split(":")
            self.assertEqual(value, self.raw_ticket(
                (self.md / name).read_bytes().decode(), tid), key)
        self.assertIn("t-003-a", cli("impl-status"))
        deliver("t-003-a", "a", "value", 2)
        status = cli("impl-status")
        self.assertIn("Pending ticket(s) in wave 2: t-003", status)
        deliver("t-003", "b", "value", 2)
        self.assertIn("IMPLEMENT: complete", cli("impl-status"))
        cli("impl-advance")
        self.assertEqual(json.loads((self.md / "state.json").read_text())["stage"], "verify")
        for name, value in delivered.items():
            self.assertEqual(value, self.snapshot()[name], name)
        after_bytes = self.snapshot()
        for key, value in original_ticket_bytes.items():
            name, tid = key.split(":")
            after_bytes[key] = self.raw_ticket((self.md / name).read_bytes().decode(), tid)
            self.assertEqual(value, after_bytes[key], key)
        for path, value in green_tests.items():
            after_bytes[path] = (self.repo / path).read_bytes()
            self.assertEqual(value, after_bytes[path], path)
        for sha in commits.values():
            self.call("git", "merge-base", "--is-ancestor", sha, "HEAD")
        self.assertFalse((self.repo / ".git/unexpected-engine").exists())
        if os.environ.get("LCARS_S414_PROOF") == "1":
            artifacts = Path("../../lcars-fixtures/s414-artifacts")
            self.call("git", "bundle", "create",
                      os.path.relpath(artifacts / "proof.bundle", self.repo), "--all")
            write(artifacts / "proof-git-log.txt",
                  self.call("git", "--no-pager", "log", "--format=%H %s", "--stat"))
            shutil.copytree(self.md, artifacts / "proof-mission")
            dump(artifacts / "proof-transcript.json", transcript)
            dump(artifacts / "green-byte-proof.json", {
                name: {"before": hashlib.sha256(value).hexdigest(),
                       "after": hashlib.sha256(after_bytes[name]).hexdigest(),
                       "byteIdentical": value == after_bytes[name]}
                for name, value in {**delivered, **original_ticket_bytes, **green_tests}.items()})
            dump(artifacts / "proof-summary.json", {
                "beforeCorrection": "three post-commit-verified delivered green tickets",
                "originalPlanRefused": check.stderr,
                "correction": corrected.stdout,
                "deliveredCommitsStillAncestors": commits,
                "finalStage": "verify", "paidEngineCalls": 0})


if __name__ == "__main__":
    unittest.main(verbosity=2)
