"""Real local work orders, scope gates and recovery; mutations run by default."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


SCRATCH = Path(".s398b")
SKILLS = Path(os.environ.get("LCARS_LSC_SKILLS", "skills"))


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def dump(path, value):
    write(path, json.dumps(value, indent=2) + "\n")


class Rollout(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="lsc-", dir=SCRATCH)
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        shutil.copytree(SKILLS, self.repo / "skills")
        self.env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                        LCARS_GH_BIN="true", LCARS_NOTIFY="true",
                        LCARS_USAGE_CAPTURE="0", LCARS_OWNER_ENFORCE="0",
                        TMPDIR=".s398b/tmp", CI="1", NO_COLOR="1")
        for key in ("LCARS_TEST_CMD", "LCARS_TESTS_DIR", "LCARS_TICKET_WORKTREE",
                    "LCARS_TICKET_WT_BASE"):
            self.env.pop(key, None)
        (self.repo / ".s398b/tmp").mkdir(parents=True)
        self.call("git", "init", "-q", "-b", "lcars/rollout")
        self.call("git", "config", "user.name", "Work order test")
        self.call("git", "config", "user.email", "test@example.invalid")
        self.call("git", "config", "commit.gpgsign", "false")
        self.call("git", "config", "core.hooksPath", ".git/hooks")
        write(self.repo / ".gitignore", "skills\n.s398b\n__pycache__\n")
        dump(self.repo / "package.json", {"name": "root", "private": True})
        write(self.repo / "pnpm-workspace.yaml", "packages:\n  - packages/*\n")
        self.paths = []
        for name in ("a", "b", "c"):
            prefix = f"packages/{name}"
            dump(self.repo / prefix / "package.json",
                 {"name": name, "version": "1.0.0", "private": True})
            write(self.repo / prefix / "value.js", "module.exports = 1;\n")
            path = f"{prefix}/tests/value.test.js"
            write(self.repo / path,
                  "const {test} = require('node:test');\n"
                  "const assert = require('node:assert/strict');\n"
                  "test('rule compliance', () => assert.equal(require('../value.js'), 1));\n")
            self.paths.append(path)
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "ordinary packages")
        self.parent = self.call("git", "rev-parse", "HEAD").stdout.strip()
        self.md = self.repo / ".git/lcars/missions/rollout"
        self.state = {"id": "rollout", "title": "Rule rollout", "type": "feature",
                      "stage": "implement", "branch": "lcars/rollout"}
        self.plan = [
            {"id": "t-001", "title": "Introduce rule across packages",
             "description": "Require value two", "acceptanceCriteria": ["Every package complies"],
             "dependencies": [], "relevantFiles": [
                 f"packages/{name}/value.js" for name in ("a", "b", "c")],
             "testFiles": self.paths[:2], "estimatedReadLoc": 10,
             "estimatedTestLoc": 10, "estimatedNewLoc": 3, "rationale": "Rule change"},
            {"id": "t-002", "title": "Final shard", "description": "Final package",
             "acceptanceCriteria": ["Final package complies"], "dependencies": ["t-001"],
             "relevantFiles": ["packages/c/value.js"], "testFiles": self.paths[2:],
             "estimatedReadLoc": 10, "estimatedTestLoc": 10, "estimatedNewLoc": 1,
             "rationale": "Final shard"},
        ]
        self.save()
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "node:test",
            "testCommand": 'node --test "$LCARS_TESTS_DIR"', "gateTimeout": 15})

    def call(self, *args, input=None):
        result = subprocess.run(args, cwd=self.repo, env=self.env, input=input,
                                text=True, capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def command(self, verb, *args, cwd=None):
        return subprocess.run(["bash", "skills/lcars-run/run.sh", verb,
                               "--mission", "rollout", *args], cwd=cwd or self.repo,
                              env=self.env, text=True, capture_output=True, timeout=60)

    def save(self):
        dump(self.md / "state.json", self.state)
        dump(self.md / "approved-plan.json", self.plan)
        dump(self.md / "plan.json", self.plan)
        dump(self.md / "waves.json", [
            {"wave": 1, "tickets": [{"id": "t-001", "issue": None}]},
            {"wave": 2, "tickets": [{"id": "t-002", "issue": None}]}])
        dump(self.repo / ".s398b/plan.json", self.plan)

    def approve(self):
        result = self.command("declare-rollout", "--plan", ".s398b/plan.json",
                              "--detail", "Introduce value-two rule; all packages must comply")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.state = json.loads((self.md / "state.json").read_text())

    def change(self, paths):
        for path in paths:
            text = (self.repo / path).read_text()
            write(self.repo / path, text.replace("), 1)", "), 2)"))
            write(self.repo / Path(path).parent.parent / "value.js", "module.exports = 2;\n")

    def result(self, paths, ticket="t-001"):
        dump(self.md / f"tickets/{ticket}/result.json", {
            "ticketId": ticket, "passed": True, "attempts": 1, "summary": "Rule rollout",
            "newTests": [], "testEdits": [{"path": path, "reason": "Approved rule rollout"}
                                         for path in paths], "flipFlop": "expected"})

    def ordinary_workspace(self):
        self.call("git", "rm", "-qr", "packages/c")
        for name in ("a", "b"):
            prefix = f"packages/{name}"
            self.call("git", "rm", "-q", f"{prefix}/value.js")
            write(self.repo / prefix / "src/value.js", "exports.add = (a, b) => a + b;\n")
            write(self.repo / prefix / "tests/value.test.js",
                  "const {test} = require('node:test');\n"
                  "const assert = require('node:assert/strict');\n"
                  "test('addition', () => assert.equal(require('../src/value.js').add(1, 1), 2));\n")
        path = "packages/a/tests/double.test.js"
        self.plan = [{
            "id": "t-001", "title": "Add doubling", "description": "Double a value",
            "acceptanceCriteria": ["double(3) equals 6"], "dependencies": [],
            "testFiles": [path], "rationale": "Ordinary package feature",
        }]
        self.save()
        dump(self.md / "waves.json", [
            {"wave": 1, "tickets": [{"id": "t-001", "issue": None}]}])
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "node:test", "workerBin": "claude",
            "testCommand": 'if [ -d "$LCARS_TESTS_DIR" ]; then '
                           'node --test "$LCARS_TESTS_DIR"/*.test.js; else '
                           'node --test "$LCARS_TESTS_DIR"; fi',
            "gateTimeout": 15})
        write(self.repo / "CONTEXT.md", "Two packages; implement the ordinary package feature.\n")
        write(self.repo / "fixture-bin/worker.py",
              "import json, os\n"
              "from pathlib import Path\n"
              "assert os.environ.get('LCARS_WORKER_ROLE') == 'implement-tdd'\n"
              "out = Path(os.environ['LCARS_WORK_OUT'])\n"
              "Path('packages/a/src/value.js').write_text("
              "'exports.add = (a, b) => a + b;\\nexports.double = a => a * 2;\\n')\n"
              f"Path({path!r}).write_text("
              "\"const {test} = require('node:test');\\n\""
              "\"const assert = require('node:assert/strict');\\n\""
              "\"test('doubling', () => assert.equal(require('../src/value.js').double(3), 6));\\n\")\n"
              "(out / 'result.json').write_text(json.dumps({"
              "'ticketId': 't-001', 'passed': True, 'attempts': 1,"
              "'summary': 'Add doubling',"
              f"'newTests': [{path!r}], 'testEdits': [], 'flipFlop': 'expected'"
              "}))\n")
        for engine in ("claude", "copilot"):
            shim = self.repo / "fixture-bin" / engine
            write(shim, 'exec python3 fixture-bin/worker.py "$@"\n')
            shim.chmod(0o755)
        self.env.update(PATH="fixture-bin:" + self.env["PATH"],
                        LCARS_WORKER_BIN="claude", LCARS_WORKER_CLI="claude",
                        LCARS_CLAUDE_BIN="claude", LCARS_COPILOT_BIN="copilot")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "ordinary two-package workspace")
        self.parent = self.call("git", "rev-parse", "HEAD").stdout.strip()
        self.call("git", "checkout", "-q", "--detach")
        return path

    def test_ordinary_testfiles_ticket_reaches_verify(self):
        path = self.ordinary_workspace()
        built = self.command("implement-ticket", "--ticket", "t-001")
        self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
        self.assertTrue((self.md / "tickets/t-001/flip-flop.json").is_file(),
                        built.stdout + built.stderr)
        proof = json.loads((self.md / "tickets/t-001/flip-flop.json").read_text())
        self.assertEqual(proof["verdict"], "pass", proof["reason"])
        self.call("git", "checkout", "-q", "lcars/rollout")
        self.assertEqual(set(self.call("git", "diff", "--name-only",
                                      self.parent, "HEAD").stdout.splitlines()),
                         {"packages/a/src/value.js", path})
        advanced = self.command("impl-advance")
        self.assertEqual(advanced.returncode, 0, advanced.stdout + advanced.stderr)
        self.assertEqual(json.loads((self.md / "state.json").read_text())["stage"], "verify")

    def test_rollout_remains_confined_to_approved_shard(self):
        self.plan[0]["relevantFiles"] = ["packages/a/value.js"]
        self.plan[0]["testFiles"] = self.paths[:1]
        self.save()
        self.approve()
        self.change(self.paths[:1])
        self.result(self.paths[:1])
        allowed = self.command("declared-edits-guard-test", "--ticket", "t-001",
                               "--sha", self.parent)
        self.assertIn("DERC=0", allowed.stdout + allowed.stderr)
        write(self.repo / "packages/b/value.js", "module.exports = 2;\n")
        refused = self.command("declared-edits-guard-test", "--ticket", "t-001",
                               "--sha", self.parent)
        self.assertIn("DERC=1", refused.stdout + refused.stderr)
        self.assertIn("declared surface: packages/b/value.js", refused.stdout + refused.stderr)

    def test_ordinary_testfiles_ticket_keeps_declared_drift_gate(self):
        path = self.ordinary_workspace()
        write(self.repo / "packages/a/src/value.js",
              "exports.add = (a, b) => a + b;\nexports.double = a => a * 2;\n")
        write(self.repo / path,
              "const {test} = require('node:test');\n"
              "const assert = require('node:assert/strict');\n"
              "test('doubling', () => assert.equal(require('../src/value.js').double(3), 6));\n")
        dump(self.md / "tickets/t-001/result.json", {
            "ticketId": "t-001", "passed": True, "attempts": 1, "summary": "Add doubling",
            "newTests": [path], "testEdits": [], "flipFlop": "expected"})
        clean = self.command("declared-edits-guard-test", "--ticket", "t-001",
                             "--sha", self.parent)
        self.assertIn("DERC=0", clean.stdout + clean.stderr)
        existing = "packages/a/tests/value.test.js"
        write(self.repo / existing,
              (self.repo / existing).read_text().replace("), 2)", "), 200)"))
        drift = self.command("declared-edits-guard-test", "--ticket", "t-001",
                             "--sha", self.parent)
        self.assertIn("DERC=1", drift.stdout + drift.stderr)
        self.assertIn("UNDECLARED test edit", drift.stdout + drift.stderr)
        self.assertIn(existing, drift.stdout + drift.stderr)

    def test_rollout_gate_all_packages(self):
        self.approve()
        self.change(self.paths[:2])
        self.result(self.paths[:2])
        declared = self.command("declared-edits-guard-test", "--ticket", "t-001",
                                "--sha", self.parent)
        self.assertEqual(declared.returncode, 0, declared.stdout + declared.stderr)
        gate = self.command("flip-flop-gate-test", "--ticket", "t-001", "--sha", self.parent)
        self.assertEqual(gate.returncode, 0, gate.stdout + gate.stderr)
        proof = json.loads((self.md / "tickets/t-001/flip-flop.json").read_text())
        self.assertEqual(proof["verdict"], "pass", proof["reason"])
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "first approved shard")
        shard_parent = self.call("git", "rev-parse", "HEAD").stdout.strip()
        self.change(self.paths[2:])
        self.result(self.paths[2:], "t-002")
        gate = self.command("flip-flop-gate-test", "--ticket", "t-002", "--sha", shard_parent)
        self.assertEqual(gate.returncode, 0, gate.stdout + gate.stderr)
        proof = json.loads((self.md / "tickets/t-002/flip-flop.json").read_text())
        self.assertEqual(proof["verdict"], "pass", proof["reason"])
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "final approved shard")
        for ticket, paths in (("t-001", self.paths[:2]), ("t-002", self.paths[2:])):
            write(self.md / f"tickets/{ticket}/proof-tests.sha256", "".join(
                hashlib.sha256((self.repo / path).read_bytes()).hexdigest()
                + "  " + path + "\n" for path in paths))
            committed = self.command("post-commit-gate-test", "--ticket", ticket)
            self.assertIn("PCRC=0", committed.stdout + committed.stderr)
            self.assertIn("PCSKIP=\n", committed.stdout + committed.stderr)
        assembled = self.command("full-suite-gate-test")
        self.assertIn("FSRC=0", assembled.stdout + assembled.stderr)

    def test_ordinary_cannot_claim_rollout(self):
        result = self.command("declare-rollout", "--ticket", "t-001",
                              "--plan", ".s398b/plan.json", "--detail", "Ticket override")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Mission, not a ticket", result.stdout + result.stderr)
        self.env["LCARS_WORKER_ROLE"] = "implement-tdd"
        result = self.command("declare-rollout", "--plan", ".s398b/plan.json",
                              "--detail", "Worker override")
        self.env.pop("LCARS_WORKER_ROLE")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("worker self-grant", result.stdout + result.stderr)
        self.plan[0]["testFiles"] = self.paths[:1]
        self.plan[0]["relevantFiles"] = ["packages/a/value.js"]
        self.plan[0]["missionType"] = "large-scale-change"
        self.plan[0]["rollout"] = {"approved": True, "impact": "Anything"}
        self.save()
        self.change(self.paths[:2])
        self.result(self.paths[:1])
        result = self.command("declared-edits-guard-test", "--ticket", "t-001",
                              "--sha", self.parent)
        self.assertIn("DERC=1", result.stdout + result.stderr)
        self.assertIn("UNDECLARED test edit", result.stdout + result.stderr)
        self.result(self.paths[:1])
        write(self.repo / self.paths[1],
              (self.repo / self.paths[1]).read_text().replace("), 2)", "), 1)"))
        write(self.repo / "packages/b/value.js", "module.exports = 1;\n")
        result = self.command("declared-edits-guard-test", "--ticket", "t-001",
                              "--sha", self.parent)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_historical_tickets_keep_declared_edit_guards(self):
        self.change(self.paths[:1])
        self.result(self.paths[:1])
        legacy = [{key: value for key, value in ticket.items()
                   if key not in ("relevantFiles", "testFiles")} for ticket in self.plan]
        dump(self.md / "approved-plan.json", {"tickets": legacy})
        result = self.command("declared-edits-guard-test", "--ticket", "t-001",
                              "--sha", self.parent)
        self.assertIn("DERC=0", result.stdout + result.stderr)
        (self.md / "approved-plan.json").unlink()
        result = self.command("declared-edits-guard-test", "--ticket", "t-001",
                              "--sha", self.parent)
        self.assertIn("DERC=0", result.stdout + result.stderr)
        self.change(self.paths[1:2])
        result = self.command("declared-edits-guard-test", "--ticket", "t-001",
                              "--sha", self.parent)
        self.assertIn("DERC=1", result.stdout + result.stderr)
        self.assertIn("UNDECLARED", result.stdout + result.stderr)

    def test_unapproved_mission_and_expanded_shard_refused(self):
        self.state["missionType"] = "large-scale-change"
        self.save()
        self.result(self.paths[:2])
        self.change(self.paths[:2])
        result = self.command("declared-edits-guard-test", "--ticket", "t-001",
                              "--sha", self.parent)
        self.assertIn("DERC=1", result.stdout + result.stderr)
        self.assertIn("approval", result.stdout + result.stderr)
        # A worker can write its Mission artifacts; that is not captain approval.
        dump(self.md / "rollout-approval.json", {
            "missionId": "rollout", "impact": "Forged worker approval",
            "planDigest": hashlib.sha256(
                json.dumps(self.plan, sort_keys=True).encode()).hexdigest(),
            "shards": {},
        })
        result = self.command("declared-edits-guard-test", "--ticket", "t-001",
                              "--sha", self.parent)
        self.assertIn("DERC=1", result.stdout + result.stderr)
        self.assertIn("repository-owned receipt", result.stdout + result.stderr)
        (self.md / "rollout-approval.json").unlink()
        self.state.pop("missionType")
        self.save()
        self.approve()
        self.plan[0]["testFiles"].append(self.paths[2])
        self.save()
        result = self.command("declared-edits-guard-test", "--ticket", "t-001",
                              "--sha", self.parent)
        self.assertIn("DERC=1", result.stdout + result.stderr)
        self.assertIn("approval", result.stdout + result.stderr)

    def merge(self, head="lcars/ordinary"):
        dump(self.repo / ".git/lcars/missions/ordinary/state.json", {
            "id": "ordinary", "stage": "verify", "branch": head})
        write(self.repo / ".s398b/gh",
              '#!/bin/sh\nprintf "%s\\n" "$*" >> .git/merge-calls\n')
        (self.repo / ".s398b/gh").chmod(0o755)
        env = dict(self.env, LCARS_GH_BIN=".s398b/gh")
        return subprocess.run(["bash", "skills/lcars-run/host-adapter.sh", "pr-merge",
                               "--head", head], cwd=self.repo, env=env,
                              text=True, capture_output=True, timeout=15)

    def test_exclusive_landing_both_directions(self):
        self.approve()
        result = self.merge()
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("exclusive rollout", result.stdout + result.stderr)
        self.assertFalse((self.repo / ".git/merge-calls").exists())
        result = self.merge("feature/ordinary")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.repo / ".git/merge-calls").exists())
        self.state["stage"] = "done"
        dump(self.md / "state.json", self.state)
        result = self.merge()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("pr merge", (self.repo / ".git/merge-calls").read_text())

    def test_declaration_and_landing_share_exclusive_lock(self):
        import fcntl
        lock_file = self.repo / ".git/lcars/rollout-landing.lock"
        with lock_file.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = self.command("declare-rollout", "--plan", ".s398b/plan.json",
                                  "--detail", "New rule")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("already in flight", result.stdout + result.stderr)
            result = self.merge()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("already in flight", result.stdout + result.stderr)
            self.assertFalse((self.repo / ".git/merge-calls").exists())
        self.approve()

    def test_reopen_uses_tip_and_refuses_pending_scope_drift(self):
        self.plan[0]["testFiles"] = self.paths[:1]
        self.plan[0]["relevantFiles"] = ["packages/a/value.js"]
        self.save()
        self.approve()
        self.change(self.paths[:1])
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "ticket one")
        landed = self.call("git", "rev-parse", "HEAD").stdout.strip()
        write(self.md / "tickets/t-001/.commit-sha", landed)
        write(self.md / "tickets/t-001/.commit-base", self.parent)
        self.change(self.paths[1:2])
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "sibling ticket")
        tip = self.call("git", "rev-parse", "HEAD").stdout.strip()
        self.call("python3", "skills/lcars-run/work-order.py", "reopen",
                  ".git/lcars/missions/rollout", "t-001", ".")
        self.assertFalse((self.md / "tickets/t-001/.commit-base").exists())
        # Stop before a hire: the public recovery command still runs its preflight.
        dump(self.repo / ".git/lcars/config.json", {"stack": "js", "testCommand": ""})
        self.command("implement-ticket", "--ticket", "t-001")
        self.assertTrue((self.md / "tickets/t-001/reopen-base").is_file())
        self.assertEqual((self.md / "tickets/t-001/reopen-base").read_text().strip(), tip)
        self.assertEqual((self.md / "tickets/t-001/.commit-base").read_text().strip(), tip)
        self.assertEqual(self.call("git", "rev-parse", "HEAD").stdout.strip(), tip)
        worktree = self.md / "worktrees/t-001"
        shutil.copytree(self.repo / "skills", worktree / "skills")
        write(worktree / "packages/a/value.js", "module.exports = 3;\n")
        self.env["LCARS_TICKET_WORKTREE"] = "."
        committed = self.command("commit-ticket-test", "--ticket", "t-001", cwd=worktree)
        self.assertIn("CTRC=0", committed.stdout + committed.stderr)
        wt_path = str(worktree.relative_to(self.repo))
        self.assertEqual(self.call("git", "-C", wt_path, "rev-parse", "HEAD^").stdout.strip(), tip)
        self.assertEqual(self.call("git", "-C", wt_path, "diff", "--name-only", tip, "HEAD").stdout.strip(),
                         "packages/a/value.js")
        self.assertEqual(self.call("git", "rev-parse", "HEAD").stdout.strip(), tip)
        write(self.md / "tickets/t-001/.commit-base", self.parent)
        write(self.repo / "packages/b/value.js", "module.exports = 3;\n")
        result = self.command("implement-ticket", "--ticket", "t-001")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("declared surface", result.stdout + result.stderr)
        self.assertEqual((self.md / "tickets/t-001/.commit-base").read_text(), self.parent)

    def test_bookkeeping_deferral_does_not_defer_code(self):
        self.plan[0]["testFiles"] = self.paths[:1]
        self.plan[0]["relevantFiles"] = ["packages/a/value.js"]
        self.plan[1]["dependencies"] = []
        self.save()
        self.change(self.paths[:1])
        self.result(self.paths[:1])
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "delivered code")
        landed = self.call("git", "rev-parse", "HEAD").stdout.strip()
        write(self.md / "tickets/t-001/.commit-sha", landed)
        self.state["awaitingHuman"] = True
        self.state["pendingQuestion"] = "Ticket t-001 needs bookkeeping"
        dump(self.md / "state.json", self.state)
        dump(self.md / "pending.json", {"stage": "implement",
                                        "questions": [self.state["pendingQuestion"]]})
        before = (self.md / "approved-plan.json").read_bytes()
        result = self.command("defer-ticket", "--ticket", "t-001", "--detail", "Code")
        self.assertNotEqual(result.returncode, 0)
        result = self.command("defer-ticket", "--ticket", "t-001",
                              "--bookkeeping", "--detail", "Write rollout report")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.md / "approved-plan.json").read_bytes(), before)
        self.assertEqual(self.call("git", "rev-parse", "HEAD").stdout.strip(), landed)
        record = json.loads((self.md / "bookkeeping/t-001/deferral.json").read_text())
        self.assertEqual(record["kind"], "bookkeeping")
        self.assertFalse(json.loads((self.md / "state.json").read_text()).get("awaitingHuman"))
        self.assertTrue((self.md / "tickets/t-001/result.json").is_file())

    def test_bookkeeping_cannot_hide_pending_code(self):
        self.result(self.paths[:1])
        write(self.md / "tickets/t-001/.commit-sha", self.parent)
        write(self.repo / "packages/a/value.js", "module.exports = 3;\n")
        result = self.command("defer-ticket", "--ticket", "t-001",
                              "--bookkeeping", "--detail", "Pretend code is paperwork")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("code", result.stdout + result.stderr)
        self.assertFalse((self.md / "bookkeeping").exists())

    def test_unattributed_gate_names_files_not_tickets(self):
        self.result(self.paths[:1])
        self.plan[0]["testFiles"] = self.paths[:1]
        self.plan[0]["relevantFiles"] = ["packages/a/value.js"]
        self.save()
        # The snapshot is of a green suite. Later code breaks it.
        path = self.paths[0]
        content = (self.repo / path).read_bytes()
        write(self.md / "tickets/t-001/proof-tests.sha256",
              hashlib.sha256(content).hexdigest() + "  " + path + "\n")
        write(self.repo / "packages/a/value.js", "module.exports = 2;\n")
        self.call("git", "add", ".")
        self.call("git", "commit", "-qm", "different chunk breaks rule")
        result = self.command("full-suite-gate-test")
        out = (self.md / "fs-test-signal.txt").read_text()
        self.assertIn("cannot attribute", out)
        self.assertIn(path, out)
        self.assertNotIn("t-001", out)


if __name__ == "__main__":
    start = time.monotonic()
    (SCRATCH / "tmp").mkdir(parents=True, exist_ok=True)
    control = sys.argv[2] if sys.argv[1:2] == ["--control"] else None
    suite = (unittest.TestSuite([Rollout(control)]) if control
             else unittest.defaultTestLoader.loadTestsFromTestCase(Rollout))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"ELAPSED {time.monotonic() - start:.1f}s; "
          f"{result.testsRun} controls; {len(result.failures) + len(result.errors)} failures",
          flush=True)
    if not result.wasSuccessful() or control:
        sys.exit(not result.wasSuccessful())
    mutations = [
        ("rollout-cross-package", "lcars-run/workspace-scope.py",
         "if len(owners) > 1 and not rollout:", "if len(owners) > 1:",
         "test_rollout_gate_all_packages"),
        ("ordinary-testfiles-fence", "lcars-run/work-order.py",
         "    if record:\n        outside",
         '    if record or "relevantFiles" in ticket or "testFiles" in ticket:\n        outside',
         "test_ordinary_testfiles_ticket_reaches_verify"),
        ("rollout-shard-fence", "lcars-run/work-order.py",
         "    if record:\n        outside", "    if False:\n        outside",
         "test_rollout_remains_confined_to_approved_shard"),
        ("ordinary-declared-drift", "lcars-run/run.sh",
         'if [ -n "$undeclared" ] || [ -n "$absent" ]; then',
         "if false; then", "test_ordinary_testfiles_ticket_keeps_declared_drift_gate"),
        ("ticket-approval-override", "lcars-run/run.sh",
         '[ -z "${TICKET:-}" ] || die "rollout approval belongs to a Mission, not a ticket."',
         ":", "test_ordinary_cannot_claim_rollout"),
        ("worker-approval-override", "lcars-run/run.sh",
         '[ -z "${LCARS_WORKER_ROLE:-}" ] || die "rollout approval requires the captain, not a worker self-grant."',
         ":", "test_ordinary_cannot_claim_rollout"),
        ("mission-approval", "lcars-run/work-order.py",
         'raise Refusal("large-scale-change requires Mission approval: declare-rollout")',
         "return {'approved': True}", "test_unapproved_mission_and_expanded_shard_refused"),
        ("approval-plan-binding", "lcars-run/work-order.py",
         'or record.get("planDigest") != digest(plan)', "or False",
         "test_unapproved_mission_and_expanded_shard_refused"),
        ("approval-receipt", "lcars-run/work-order.py",
         "if not receipt.is_file() or load(receipt) != record:", "if False:",
         "test_unapproved_mission_and_expanded_shard_refused"),
        ("rollout-exclusive", "lcars-run/work-order.py",
         'if (state.get("missionType") == "large-scale-change"\n'
         '                or (file.parent / "rollout-approval.json").exists()\n'
         '                or receipt_path(file.parent).exists()):',
         "if False:", "test_exclusive_landing_both_directions"),
        ("rollout-release", "lcars-run/work-order.py",
         'if state.get("stage") == "done":\n            continue',
         "if False:\n            continue",
         "test_exclusive_landing_both_directions"),
        ("landing-lock", "lcars-run/work-order.py",
         "fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)", "pass",
         "test_declaration_and_landing_share_exclusive_lock"),
        ("reopen-base", "lcars-run/work-order.py",
         '(directory / ".commit-base").unlink(missing_ok=True)', "pass",
         "test_reopen_uses_tip_and_refuses_pending_scope_drift"),
        ("reopen-surface", "lcars-run/work-order.py",
         "ticket_scope(mission, ticket_id, paths, plan)", "pass",
         "test_reopen_uses_tip_and_refuses_pending_scope_drift"),
        ("bookkeeping-exit", "lcars-run/defer-ticket.py",
         'print(f"BOOKKEEPING DEFERRED: {ticket_id} -> {follow_id}; code and proof gates unchanged")',
         'raise ValueError("bookkeeping refused")', "test_bookkeeping_deferral_does_not_defer_code"),
        ("bookkeeping-pending-code", "lcars-run/defer-ticket.py",
         "if landed.returncode or dirty:", "if landed.returncode:",
         "test_bookkeeping_cannot_hide_pending_code"),
        ("code-deferral", "lcars-run/defer-ticket.py",
         "def defer(mission, ticket_id, reason, run_script, respond_script):",
         "def defer(mission, ticket_id, reason, run_script, respond_script):\n"
         "    defer_bookkeeping(mission, ticket_id, reason)\n    return",
         "test_bookkeeping_deferral_does_not_defer_code"),
        ("file-attribution", "lcars-run/run.sh",
         'local detail="TICKET-SUITES REGRESSION GATE — FAILURE: failing runs selected these FILES:',
         'local detail="TICKET-SUITES REGRESSION GATE — FAILURE: suspects ${regressed}:',
         "test_unattributed_gate_names_files_not_tickets"),
        ("unproven-attribution-notice", "lcars-run/run.sh",
         "The gate cannot attribute the break to a ticket or change. These are",
         "The gate identifies the culprit. These are",
         "test_unattributed_gate_names_files_not_tickets"),
    ]
    killed = 0
    for name, file, old, new, selected in mutations:
        with tempfile.TemporaryDirectory(prefix="mutation-", dir=SCRATCH) as tmp:
            mutated = Path(tmp) / "skills"
            shutil.copytree(SKILLS, mutated)
            path = mutated / file
            source = path.read_text()
            if source.count(old) != 1:
                raise AssertionError(f"mutation {name}: expected one target, got {source.count(old)}")
            path.write_text(source.replace(old, new, 1))
            env = dict(os.environ, LCARS_LSC_SKILLS=str(mutated))
            mutant = subprocess.run(
                ["python3", "tests/lib/cage.py", "90", "python3",
                 "tests/lib/runway-lsc.py", "--control", selected],
                env=env, text=True, capture_output=True, timeout=100)
            measured = mutant.stdout + mutant.stderr
            if (mutant.returncode == 1 and "FAIL:" in measured
                    and "ERROR:" not in measured and "TIMEOUT" not in measured):
                killed += 1
                print(f"MUTATION KILLED {name}: {selected}", flush=True)
            else:
                print(f"MUTATION NOT PROVEN {name}\n{measured}", flush=True)
                sys.exit(1)
    print(f"{result.testsRun} controls passed; {killed}/{len(mutations)} mutations killed; "
          f"ELAPSED {time.monotonic() - start:.1f}s", flush=True)
