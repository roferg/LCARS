"""S399: observable checkout sovereignty, ticket replay, and worker load policy."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


SCRATCH = Path(".s399/tmp")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def dump(path, value):
    write(path, json.dumps(value, indent=2) + "\n")


class Hygiene(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="case-", dir=SCRATCH)
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.env = dict(os.environ, LCARS_VERSION_CHECK="0", LCARS_GH_BIN="true",
                        LCARS_WORKER_BIN="bin/worker", LCARS_WORKER_CLI="claude",
                        LCARS_WORKER_TRIES="1", LCARS_WORKER_HANG_SECS="0",
                        LCARS_USAGE_CAPTURE="0", LCARS_OWNER_ENFORCE="0",
                        LCARS_NOTIFY="true", LCARS_MAX_PARALLEL="1",
                        TMPDIR=".s399/tmp")
        for key in ("LCARS_RUN_SCRIPT", "LCARS_TEST_CMD", "LCARS_TESTS_DIR",
                    "LCARS_TICKET_WT_BASE", "LCARS_TICKET_BRANCH",
                    "LCARS_TICKET_WORKTREE", "LCARS_WORKER_ADAPTER"):
            self.env.pop(key, None)
        self.git("init", "-q", "-b", "captain")
        self.git("config", "user.name", "S399")
        self.git("config", "user.email", "s399@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", ".git/hooks")
        (self.repo / ".git/tmp").mkdir()
        (self.repo / ".s399/tmp").mkdir(parents=True)
        shutil.copytree(os.environ.get("S399_SKILLS", "skills"),
                        self.repo / ".git/harness/skills")
        self.run = ".git/harness/skills/lcars-run/run.sh"
        write(self.repo / "value.txt", "captain\n")
        write(self.repo / "tests/value.test.sh",
              "#!/usr/bin/env bash\ntest -s value.txt\n")
        write(self.repo / "bin/worker", "#!/usr/bin/env bash\nexit 97\n")
        (self.repo / "bin/worker").chmod(0o755)
        write(self.repo / "adapter.sh", """#!/usr/bin/env bash
out="$4"
if [ "$3" = repo-write ]; then
  printf 'worker edit\\n' > worker-edit.txt
  git add worker-edit.txt
  git commit -qm "worker first commit"
  printf 'worker second edit\\n' > worker-edit.txt
  git commit -qam "worker second commit"
fi
printf '%s\\n' "$(git rev-parse --git-dir)" >> "$(git rev-parse --git-common-dir)/harness/observations"
if [ "${S399_STARVE:-0}" = 1 ]; then exit 42; fi
case "${LCARS_WORKER_ROLE:-}" in
  research-questions) : > "$out/questions.txt" ;;
esac
""")
        self.git("add", ".")
        self.git("commit", "-qm", "captain base")
        self.base = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("branch", "mission")
        write(self.repo / "value.txt", "captain's unstaged work\n")
        write(self.repo / "staged.txt", "captain's staged work\n")
        self.git("add", "staged.txt")
        write(self.repo / "untracked.bin", "untouched\x00bytes\n")
        self.md = self.repo / ".git/lcars/missions/m-001"
        dump(self.repo / ".git/lcars/config.json", {
            "testCommand": "bash tests/value.test.sh", "stack": "sh",
            "contextFile": None, "contextPackFile": None,
            "commentHeartbeatSeconds": 0,
            "worktreeSetupCommand": "mkdir -p .s399/tmp",
        })
        dump(self.md / "state.json", {
            "id": "m-001", "stage": "implement", "type": "feature",
            "branch": "mission", "baseBranch": "captain",
        })
        dump(self.md / "approved-plan.json", [{
            "id": "t-001", "title": "Value", "description": "Value is two",
            "acceptanceCriteria": ["Value is two"], "dependencies": [],
        }])
        dump(self.md / "waves.json", [{
            "wave": 1, "tickets": [{"id": "t-001", "issue": None}],
        }])
        write(self.md / "prd.md", "# Value\nMake the value two.\n")
        self.env["LCARS_WORKER_ADAPTER"] = "adapter.sh"

    def call(self, *args, check=True, data=None):
        result = subprocess.run(args, cwd=self.repo, env=self.env, input=data,
                                text=True, capture_output=True, timeout=45)
        if check and result.returncode:
            self.fail(f"{args}: exit {result.returncode}\n"
                      + result.stdout + result.stderr)
        return result

    def git(self, *args):
        return self.call("git", *args)

    def stage(self, stage, branch="mission"):
        state = json.loads((self.md / "state.json").read_text())
        state.update(stage=stage, branch=branch)
        dump(self.md / "state.json", state)

    def snapshot(self):
        files = {}
        for path in sorted(self.repo.rglob("*")):
            relative = path.relative_to(self.repo)
            if relative.parts[0] == ".git":
                continue
            if path.is_file():
                files[str(relative)] = (path.read_bytes(), path.stat().st_mode)
        return (self.git("symbolic-ref", "HEAD").stdout.encode(),
                self.git("rev-parse", "HEAD").stdout.encode(),
                (self.repo / ".git/index").read_bytes(), files)

    def test_direct_ticket_failure_preserves_primary_bytes(self):
        before = self.snapshot()
        self.env["S399_STARVE"] = "1"
        result = self.call("bash", self.run, "implement-ticket",
                           "--mission", "m-001", "--ticket", "t-001", check=False)
        self.assertEqual(self.snapshot(), before, result.stdout + result.stderr)
        self.assertTrue((self.repo / ".git/harness/observations").exists(),
                        "the failing worker must actually have run\n"
                        + result.stdout + result.stderr)
        self.assertEqual((self.md / "tickets/t-001/.commit-base").read_text().strip(),
                         self.base, "base must be pinned before the worker's commits")

    def test_drive_success_preserves_primary_bytes(self):
        self.stage("align")
        before = self.snapshot()
        result = self.call("bash", self.run, "drive", "--mission", "m-001", "--step")
        self.assertEqual(self.snapshot(), before, result.stdout + result.stderr)
        self.assertEqual(json.loads((self.md / "state.json").read_text())["stage"],
                         "validate")
        self.assertTrue((self.repo / ".git/harness/observations").exists())

    def test_drive_failure_preserves_primary_bytes(self):
        self.stage("align")
        self.env["S399_STARVE"] = "1"
        before = self.snapshot()
        result = self.call("bash", self.run, "drive", "--mission", "m-001",
                           "--step", check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.snapshot(), before, result.stdout + result.stderr)
        self.assertTrue((self.repo / ".git/harness/observations").exists(),
                        result.stdout + result.stderr)

    def test_commit_chain_lands_without_squashing(self):
        before = self.snapshot()
        wt = ".git/lcars/missions/m-001/worktrees/t-001"
        self.git("worktree", "add", "-q", "--detach", wt, "mission")
        for index in range(1, 5):
            write(self.repo / wt / "chain.txt", f"chain step {index}\n")
            self.git("-C", wt, "add", "chain.txt")
            self.git("-C", wt, "commit", "-qm", f"chain step {index}")
        tip = self.git("-C", wt, "rev-parse", "HEAD").stdout.strip()
        write(self.md / "tickets/t-001/.commit-base", self.base + "\n")
        self.call("bash", self.run, "replay-commit", "--mission", "m-001",
                  "--ticket", "t-001", "--branch", "mission", "--sha", tip)
        self.assertEqual(self.git("show", "mission:chain.txt").stdout, "chain step 4\n")
        self.assertEqual(self.git("rev-list", "--count", "mission",
                                  f"^{self.base}").stdout.strip(), "4")
        self.assertEqual(self.snapshot(), before)

    def node_ticket(self):
        wt = "seed-tree"
        self.git("worktree", "add", "-q", wt, "mission")
        write(self.repo / wt / "value.js", "module.exports = 1;\n")
        self.git("-C", wt, "add", "value.js")
        self.git("-C", wt, "commit", "-qm", "node parent")
        self.git("worktree", "remove", wt)
        dump(self.repo / ".git/lcars/config.json", {
            "testCommand": 'node --test "$LCARS_TESTS_DIR"',
            "stack": "js", "testRunner": "node", "gateTimeout": 30,
            "worktreeSetupCommand": "mkdir -p .s399/tmp",
        })
        write(self.repo / "node-adapter.sh", """#!/usr/bin/env bash
[ "$3" = repo-write ] || exit 0
printf 'module.exports = 2;\\n' > value.js
git add value.js && git commit -qm "worker code"
mkdir -p tests
cat > tests/value.test.js <<'JS'
const {test} = require('node:test');
const assert = require('node:assert/strict');
test('the value is two', () => {
  const value = require(process.cwd() + '/value.js');
  assert.equal(value, 2);
});
JS
git add tests/value.test.js && git commit -qm "worker test"
cat > "$4/result.json" <<'JSON'
{"ticketId":"t-001","passed":true,"attempts":1,"summary":"Value is two",
 "newTests":["tests/value.test.js"],"testEdits":[],"flipFlop":"expected"}
JSON
""")
        self.git("add", "node-adapter.sh")
        self.git("commit", "-qm", "node test adapter")
        # Put the CLI double on the Mission branch without touching its code.
        self.git("worktree", "add", "-q", "seed-adapter", "mission")
        shutil.copyfile(self.repo / "node-adapter.sh",
                        self.repo / "seed-adapter/node-adapter.sh")
        self.git("-C", "seed-adapter", "add", "node-adapter.sh")
        self.git("-C", "seed-adapter", "commit", "-qm", "node test adapter")
        self.git("worktree", "remove", "seed-adapter")
        self.env["LCARS_WORKER_ADAPTER"] = "node-adapter.sh"

    def test_direct_ticket_success_lands_all_worker_commits(self):
        self.node_ticket()
        before = self.snapshot()
        result = self.call("bash", self.run, "implement-ticket",
                           "--mission", "m-001", "--ticket", "t-001")
        self.assertEqual(self.snapshot(), before, result.stdout + result.stderr)
        self.assertEqual(self.git("show", "mission:value.js").stdout, "module.exports = 2;\n",
                         result.stdout + result.stderr)
        self.assertIn("assert.equal", self.git("show", "mission:tests/value.test.js").stdout)
        self.assertEqual(json.loads((self.md / "tickets/t-001/result.json").read_text())["passed"],
                         True, result.stdout + result.stderr)

    def test_direct_landing_refusal_parks_without_primary_changes(self):
        self.node_ticket()
        self.git("checkout", "-q", "mission")
        before = self.snapshot()
        result = self.call("bash", self.run, "implement-ticket",
                           "--mission", "m-001", "--ticket", "t-001", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.snapshot(), before, result.stdout + result.stderr)
        self.assertIn("checked out", (self.md / "implement-failure.log").read_text())
        self.assertTrue(json.loads((self.md / "state.json").read_text()).get("awaitingHuman"),
                        "a green but unlanded ticket must not auto-advance")

    def worker_command(self, cli, command):
        # This CLI double consumes the real adapter's hook configuration. It
        # never executes a suspicious command, even when testing a broken fence.
        write(self.repo / "bin/worker", """#!/usr/bin/env python3
import json, os, pathlib, subprocess, sys
args = sys.argv[1:]
cli = os.environ["S399_CLI"]
if cli == "copilot" and "--plugin-dir" in args:
    root = pathlib.Path(args[args.index("--plugin-dir") + 1])
    config = json.loads((root / "hooks.json").read_text())
    hook = config["hooks"]["preToolUse"][0]["bash"]
elif cli == "claude" and "--settings" in args:
    root = pathlib.Path(args[args.index("--settings") + 1])
    config = json.loads(root.read_text())
    hook = config["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
else:
    print("UNFENCED: would execute the requested command")
    sys.exit(0)
command = os.environ["S399_COMMAND"]
payload = ({"toolName": "bash", "toolArgs": json.dumps({"command": command})}
           if cli == "copilot" else
           {"tool_name": "Bash", "tool_input": {"command": command}})
result = subprocess.run(hook, shell=True, input=json.dumps(payload),
                        text=True, capture_output=True, timeout=10)
if result.returncode:
    print(result.stderr)
    sys.exit(result.returncode)
decision = json.loads(result.stdout)
if cli == "claude":
    decision = decision["hookSpecificOutput"]
if decision["permissionDecision"] == "deny":
    print(decision["permissionDecisionReason"])
elif os.environ.get("S399_SAFE_EXEC") == "1":
    sys.exit(subprocess.run(command, shell=True, timeout=30).returncode)
else:
    print("UNFENCED: would execute the requested command")
""")
        self.git("add", "bin/worker")
        self.git("commit", "-qm", "test CLI double")
        wt = "worker-tree"
        self.git("worktree", "add", "-q", "--detach", wt, "HEAD")
        shutil.copytree(self.repo / ".git/harness/skills",
                        self.repo / wt / ".harness/skills")
        self.env.update(S399_CLI=cli, S399_COMMAND=command,
                        LCARS_WORKER_BIN="bin/worker")
        return self.call("git", "-C", wt, "status", "--short"), wt

    def attempt(self, cli, command, safe=False):
        _, wt = self.worker_command(cli, command)
        self.env["S399_SAFE_EXEC"] = "1" if safe else "0"
        result = self.call("bash", "-c",
                           'cd worker-tree && bash .harness/skills/lcars-run/worker-adapter.sh '
                           f'spawn {cli} repo-write .worker-out "Do the requested work"')
        result.stdout += (self.repo / wt / ".worker-out/.worker.out").read_text()
        result.stderr += (self.repo / wt / ".worker-out/.worker.err").read_text()
        return result

    def test_worker_refuses_synthetic_load(self):
        result = self.attempt("copilot", "yes > spinner.log")
        self.assertIn("no-synthetic-load", result.stdout + result.stderr)
        self.assertNotIn("UNFENCED", result.stdout + result.stderr)

    def test_claude_worker_refuses_busy_loop(self):
        result = self.attempt("claude", "while true; do :; done")
        self.assertIn("no-synthetic-load", result.stdout + result.stderr)
        self.assertNotIn("UNFENCED", result.stdout + result.stderr)

    def test_python_worker_refuses_busy_loop(self):
        result = self.attempt("copilot", "python3 -c 'while True: pass'")
        self.assertIn("no-synthetic-load", result.stdout + result.stderr)
        self.assertNotIn("UNFENCED", result.stdout + result.stderr)

    def test_legitimate_command_shapes_are_allowed(self):
        commands = [
            "echo yes",
            "echo 'while true; do :; done'",
            "stress --help",
            "python3 -c 'while True: do_work()'",
            "while true; do npm test; break; done",
            "for n in 1 2 3; do python3 tests/primes_test.py; done",
        ]
        for cli in ("claude", "copilot"):
            for command in commands:
                with self.subTest(cli=cli, command=command):
                    payload = ({"toolName": "bash", "toolArgs": {"command": command}}
                               if cli == "copilot" else
                               {"tool_name": "Bash", "tool_input": {"command": command}})
                    output = self.call("python3",
                                       ".git/harness/skills/lcars-run/worker-load-policy.py",
                                       cli, data=json.dumps(payload))
                    decision = json.loads(output.stdout)
                    if cli == "claude":
                        decision = decision["hookSpecificOutput"]
                    self.assertEqual(decision["permissionDecision"], "allow")

    def test_missing_branch_refuses_without_primary_edits(self):
        self.stage("align", branch="missing")
        before = self.snapshot()
        result = self.call("bash", self.run, "drive", "--mission", "m-001",
                           "--step", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("worker-worktree rule", result.stdout + result.stderr)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse((self.repo / ".git/harness/observations").exists())

    def test_adapter_refuses_primary_checkout(self):
        before = self.snapshot()
        result = self.call("bash", ".git/harness/skills/lcars-run/worker-adapter.sh",
                           "spawn", "copilot", "repo-write", ".git/worker-out",
                           "Work on the ticket", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("worker-worktree rule", result.stdout + result.stderr)
        self.assertFalse((self.repo / ".git/worker-out/.worker.argv").exists())
        self.assertEqual(self.snapshot(), before)

    def test_held_mission_branch_refuses_without_switching_captain(self):
        self.git("checkout", "-q", "mission")
        before = self.snapshot()
        wt = ".git/lcars/missions/m-001/worktrees/t-001"
        self.git("worktree", "add", "-q", "--detach", wt, "mission")
        write(self.repo / wt / "chain.txt", "ticket work\n")
        self.git("-C", wt, "add", "chain.txt")
        self.git("-C", wt, "commit", "-qm", "ticket work")
        tip = self.git("-C", wt, "rev-parse", "HEAD").stdout.strip()
        result = self.call("bash", self.run, "replay-commit-record",
                           "--mission", "m-001", "--ticket", "t-001",
                           "--branch", "mission", "--sha", tip, check=False)
        self.assertNotEqual(result.returncode, 0)
        failure = (self.md / "implement-failure.log").read_text()
        self.assertIn("checked out", failure)
        self.assertIn("never touches your checkout", failure)
        self.assertEqual(self.snapshot(), before)

    def test_cpu_heavy_real_test_is_allowed(self):
        write(self.repo / "tests/primes_test.py", """import math
import unittest
class Primes(unittest.TestCase):
    def test_prime_count(self):
        count = sum(n > 1 and all(n % d for d in range(2, math.isqrt(n) + 1))
                    for n in range(200001))
        self.assertEqual(count, 17984)
unittest.main()
""")
        self.git("add", "tests/primes_test.py")
        result = self.attempt("copilot", "python3 tests/primes_test.py", safe=True)
        self.assertIn("OK", result.stderr + result.stdout)
        self.assertNotIn("no-synthetic-load", result.stderr + result.stdout)


if __name__ == "__main__":
    start = time.monotonic()
    names = sys.argv[1:]
    suite = (unittest.defaultTestLoader.loadTestsFromNames(names, module=sys.modules[__name__])
             if names else unittest.defaultTestLoader.loadTestsFromTestCase(Hygiene))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"S399: {result.testsRun} tests; ELAPSED {time.monotonic() - start:.1f}s")
    sys.exit(not result.wasSuccessful())
