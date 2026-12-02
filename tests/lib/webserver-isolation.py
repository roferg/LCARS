"""Real parallel worktrees, real Playwright, and default mutation controls."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest


SCRATCH = Path(os.environ.get("LCARS_SERVER_SCRATCH", ".s389"))
SKILLS = Path(os.environ.get("LCARS_SERVER_SKILLS", "skills"))
TOOLS = Path(os.environ.get("LCARS_SERVER_TOOLS", ".s389/tools"))
spec = importlib.util.spec_from_file_location("postmortem", "tests/lib/runway-postmortem.py")
equipment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(equipment)
write, dump, command = equipment.write, equipment.dump, equipment.command


class Servers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="server-", dir=SCRATCH)
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self.processes = []
        self.addCleanup(self.reap)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.env = dict(os.environ, CI="", NO_COLOR="1", LCARS_GH_BIN="true",
                        LCARS_GIT_BIN="git", LCARS_NOTIFY="true",
                        LCARS_OWNER_ENFORCE="0", LCARS_USAGE_CAPTURE="0",
                        PYTHONDONTWRITEBYTECODE="1",
                        LCARS_SERVER_LOCK_DIR=str((self.base / "locks").resolve()))
        self.git("init", "-q", "-b", "fixture")
        self.git("config", "user.name", "S389")
        self.git("config", "user.email", "s389@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        write(self.repo / ".gitignore", "node_modules\nartifacts\n")
        dump(self.repo / "package.json", {"private": True})
        write(self.repo / "value.js", "module.exports = 'old';\n")
        write(self.repo / "server.js", f"""
const http = require('node:http');
const value = require('./value');
http.createServer((req, res) => res.end(value)).listen({self.port}, '127.0.0.1');
""")
        write(self.repo / "playwright.config.ts", f"""
import fs from 'node:fs';
if (process.env.S389_CONFIGURED)
  fs.writeFileSync(process.env.S389_CONFIGURED, 'configured');
export default {{
  testDir: './tests', outputDir: './artifacts', workers: 1,
  webServer: {{
    command: 'node server.js', url: 'http://127.0.0.1:{self.port}',
    reuseExistingServer: !process.env.CI, timeout: 10000,
  }},
}};
""")
        self.git("add", ".")
        self.git("commit", "-qm", "parent")
        self.parent = self.git("rev-parse", "HEAD").strip()
        (self.repo / "node_modules").symlink_to(
            os.path.relpath(TOOLS / "node_modules", self.repo), target_is_directory=True)
        self.md = self.repo / ".git/lcars/missions/m-001"
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "playwright", "gateTimeout": 90,
            "testCommand": 'node node_modules/@playwright/test/cli.js test '
                           '--reporter=line "$LCARS_TESTS_DIR"',
            "worktreeSetupCommand":
                'ln -s "$(git rev-parse --git-common-dir)/../node_modules" node_modules',
        })
        dump(self.md / "state.json", {
            "id": "m-001", "stage": "implement", "type": "feature", "branch": "fixture",
        })
        dump(self.md / "approved-plan.json", [
            {"id": name, "title": name, "dependencies": []} for name in ("t-a", "t-b")
        ])
        self.sides = {}
        for name, value in (("a", "RUNNING"), ("b", "running")):
            side = self.base / name
            self.git("worktree", "add", "-q", "-b", name, os.path.relpath(side, self.repo))
            write(side / "value.js", f"module.exports = '{value}';\n")
            write(side / "tests/a.spec.js", f"""
const {{test, expect}} = require('@playwright/test');
const fs = require('node:fs');
test('own origin', async ({{request}}) => {{
  const response = await request.get('http://127.0.0.1:{self.port}/');
  const actual = await response.text();
  fs.writeFileSync(process.env.S389_STARTED, actual);
  if (process.env.S389_HOLD && require('../value') !== 'old')
    while (!fs.existsSync(process.env.S389_RELEASE))
      await new Promise(resolve => setTimeout(resolve, 25));
  expect(actual).toBe('{value}');
}});
""")
            command(["git", "add", "."], side)
            command(["git", "commit", "-qm", name], side)
            (side / "node_modules").symlink_to(
                os.path.relpath(TOOLS / "node_modules", side), target_is_directory=True)
            dump(self.md / f"tickets/t-{name}/result.json", {
                "newTests": ["tests/a.spec.js"], "testEdits": [], "passed": True,
            })
            self.sides[name] = side
        (self.repo / ".git/tmp").mkdir()
        self.env["TMPDIR"] = str((self.repo / ".git/tmp").resolve())

    def git(self, *args):
        return command(["git", *args], self.repo)

    def reap(self):
        write(self.base / "release", "cleanup")
        for process, log in self.processes:
            if process.poll() is None:
                try:
                    process.wait(timeout=110)
                except subprocess.TimeoutExpired:
                    process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            log.close()

    def launch(self, name, gate=False, hold=False):
        side = self.sides[name]
        env = dict(self.env, S389_STARTED=str((self.base / f"started-{name}").resolve()),
                   S389_CONFIGURED=str((self.base / f"configured-{name}").resolve()),
                   S389_RELEASE=str((self.base / "release").resolve()))
        if hold:
            env["S389_HOLD"] = "1"
        if gate:
            args = ["bash", os.path.relpath(SKILLS / "lcars-run/run.sh", side),
                    "flip-flop-gate-test", "--mission", "m-001", "--ticket", f"t-{name}",
                    "--sha", self.parent]
        else:
            env["PLAYWRIGHT_JSON_OUTPUT_NAME"] = str((self.base / f"raw-{name}.json").resolve())
            args = ["node", "node_modules/@playwright/test/cli.js", "test",
                    "--reporter=line,json"]
        log = (self.base / f"log-{name}").open("w")
        process = subprocess.Popen(args, cwd=side, env=env, stdin=subprocess.DEVNULL,
                                   stdout=log, stderr=subprocess.STDOUT)
        self.processes.append((process, log))
        return process

    def wait_started(self, name, process, prefix="started", seconds=40):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            if (self.base / f"{prefix}-{name}").exists():
                return
            if process.poll() is not None:
                self.fail((self.base / f"log-{name}").read_text())
            time.sleep(.025)
        self.fail("runner never reached a test")

    def proof(self, name):
        return json.loads((self.md / f"tickets/t-{name}/flip-flop.json").read_text())

    def test_collision_reproduced(self):
        first = self.launch("a", hold=True)
        self.wait_started("a", first)
        second = self.launch("b")
        self.assertEqual(second.wait(timeout=40), 1)
        write(self.base / "release", "go")
        self.assertEqual(first.wait(timeout=40), 0)
        self.assertEqual((self.base / "started-b").read_text(), "RUNNING")
        report = json.loads((self.base / "raw-b.json").read_text())
        self.assertEqual(report["stats"]["unexpected"], 1)
        failures = json.loads(command(
            ["python3", str(SKILLS / "lcars-run/failure-report.py"), "feedback",
             "playwright", str(self.base / "raw-b.json"), str(self.sides["b"]),
             str(self.base / "log-b"), "1"]))
        self.assertIn('Expected: "running"', failures["failures"][0]["error"])
        self.assertIn('Received: "RUNNING"', failures["failures"][0]["error"])
        print("MEASURED wrong-origin RUNNING reached the running assertion", flush=True)

    def test_bound_gates_isolated(self):
        first = self.launch("a", gate=True, hold=True)
        self.wait_started("a", first)
        second = self.launch("b", gate=True)
        self.wait_started("b", second, "configured")
        deadline = time.monotonic() + 20
        while (time.monotonic() < deadline and second.poll() is None
               and not (self.base / "started-b").exists()):
            time.sleep(.025)
        premature = (self.base / "started-b").exists()
        self.assertIsNone(first.poll(), "first server must still be held")
        write(self.base / "release", "go")
        first.wait(timeout=90)
        second.wait(timeout=90)
        proof = self.proof("b")
        print(f"MEASURED shared-port second gate: {proof['verdict']} — {proof['reason']}",
              flush=True)
        if premature:
            print(f"MEASURED wrong-origin response: "
                  f"{(self.base / 'started-b').read_text()}", flush=True)
        self.assertFalse(premature, "second test ran against first worktree's server")
        self.assertEqual(self.proof("a")["verdict"], "pass", self.proof("a"))
        self.assertEqual(proof["verdict"], "pass", proof)

    def test_external_collision_environment(self):
        first = self.launch("a", hold=True)
        self.wait_started("a", first)
        second = self.launch("b", gate=True)
        second.wait(timeout=90)
        write(self.base / "release", "go")
        self.assertEqual(first.wait(timeout=40), 0)
        proof = self.proof("b")
        self.assertEqual(proof["verdict"], "inconclusive", proof)
        self.assertIn("environment", proof["reason"].lower())
        self.assertIn("occupied", proof["reason"])
        self.assertIn("origin", proof["reason"])
        self.assertIn("occupied", proof["tip"]["failureFeedback"].get(
            "environmentFailure", {}).get("reason", ""))
        self.assertNotIn("started-b", [path.name for path in self.base.iterdir()])

    def test_assertion_still_red(self):
        side = self.sides["b"]
        write(side / "value.js", "module.exports = 'BROKEN';\n")
        command(["git", "add", "value.js"], side)
        command(["git", "commit", "-qm", "broken"], side)
        self.launch("b", gate=True).wait(timeout=90)
        proof = self.proof("b")
        self.assertEqual(proof["verdict"], "fail", proof)
        feedback = proof["tip"]["failureFeedback"]
        self.assertEqual(feedback["status"], "extracted", feedback)
        failure = feedback["failures"][0]
        self.assertIn("own origin", failure["name"])
        self.assertEqual(failure["file"], "tests/a.spec.js")
        self.assertIsInstance(failure["line"], int)
        self.assertIn('Expected: "running"', failure["error"])
        self.assertIn('Received: "BROKEN"', failure["error"])
        self.assertNotIn("environmentFailure", feedback)

    def test_dead_runner_still_dead(self):
        config = self.repo / ".git/lcars/config.json"
        value = json.loads(config.read_text())
        value["testCommand"] = './missing-runner "$LCARS_TESTS_DIR"'
        dump(config, value)
        self.launch("b", gate=True).wait(timeout=90)
        proof = self.proof("b")
        self.assertEqual(proof["verdict"], "inconclusive", proof)
        self.assertIn("no evidence of executed test methods", proof["reason"])
        feedback = proof["tip"]["failureFeedback"]
        self.assertEqual(feedback["status"], "raw", feedback)
        self.assertIn("missing-runner", feedback["rawTail"])
        self.assertNotIn("environmentFailure", feedback)
        self.assertNotIn("occupied", proof["reason"])

    def test_port_free_gates_parallel(self):
        for name, side in self.sides.items():
            write(side / "playwright.config.ts", """
import fs from 'node:fs';
fs.writeFileSync(process.env.S389_CONFIGURED, 'configured');
export default {testDir: './tests', outputDir: './artifacts', workers: 1};
""")
            test = side / "tests/a.spec.js"
            source = test.read_text()
            source = source.replace(
                f"const response = await request.get('http://127.0.0.1:{self.port}/');\n"
                "  const actual = await response.text();",
                "const actual = require('../value');")
            test.write_text(source)
            command(["git", "add", "."], side)
            command(["git", "commit", "-qm", "no server"], side)
        first = self.launch("a", gate=True, hold=True)
        self.wait_started("a", first)
        second = self.launch("b", gate=True)
        self.wait_started("b", second, "configured")
        self.wait_started("b", second, seconds=10)
        self.assertIsNone(first.poll(), "first gate must still be running")
        write(self.base / "release", "go")
        first.wait(timeout=90)
        second.wait(timeout=90)
        self.assertEqual(self.proof("a")["verdict"], "pass", self.proof("a"))
        self.assertEqual(self.proof("b")["verdict"], "pass", self.proof("b"))


def mutations(names):
    global SKILLS
    reporter = "lcars-run/webserver-reporter.cjs"
    helper = "lcars-run/failure-report.py"
    driver = "lcars-run/run.sh"
    red = ('    _ff_finish "$t" "$parent" "$ffj" fail \\\n'
           '      "the TIP leg is RED')
    dead = ('      _ff_finish "$t" "$parent" "$ffj" inconclusive \\\n'
            '        "the TIP command supplied no evidence')
    variants = [
        ("test_collision_reproduced", None, "res.end(value)", "res.end('running')"),
        ("test_bound_gates_isolated", reporter, "const servers = full.webServers;",
         "const servers = [];"),
        ("test_external_collision_environment", reporter,
         'if sys.argv[2] == "local":', "if False:"),
        ("test_external_collision_environment", helper,
         '"reason": evidence["reason"], "environmentFailure": evidence,',
         '"reason": evidence["reason"],'),
        ("test_assertion_still_red", driver, red, red.replace(" fail ", " inconclusive ")),
        ("test_assertion_still_red", helper, '"name": name,', '"name": "unrelated",'),
        ("test_dead_runner_still_dead", driver, dead, dead.replace(" inconclusive ", " fail ")),
        ("test_port_free_gates_parallel", reporter, "const servers = full.webServers;",
         "const servers = full.webServers.length ? full.webServers : "
         "[{url: 'http://remote.invalid:65432'}];"),
    ]
    original = SKILLS
    caught = 0
    with tempfile.TemporaryDirectory(prefix="variants-", dir=SCRATCH) as tmp:
        tree = Path(tmp) / "skills"
        tree.mkdir()
        for source in original.iterdir():
            target = tree / source.name
            if source.name == "lcars-run":
                shutil.copytree(source, target)
            else:
                target.symlink_to(os.path.relpath(source, target.parent),
                                  target_is_directory=source.is_dir())
        SKILLS = tree
        try:
            baseline = unittest.TestResult()
            Servers("test_bound_gates_isolated").run(baseline)
            if not baseline.wasSuccessful():
                raise RuntimeError(f"unmutated copied-tree control failed: "
                                   f"{baseline.errors} {baseline.failures}")
            print("PASS unmutated copied-tree isolation control", flush=True)
            for name, file, old, new in variants:
                if name not in names:
                    continue
                path = tree / file if file else Path(__file__)
                source = path.read_text()
                body = source if file else source.split("\ndef mutations", 1)[0]
                if body.count(old) != 1:
                    raise RuntimeError(f"{name}: mutation target count {body.count(old)}")
                tick = time.monotonic()
                result = unittest.TestResult()
                try:
                    if file:
                        path.write_text(source.replace(old, new))
                        Servers(name).run(result)
                    else:
                        copy = Path(tmp) / "equipment.py"
                        copy.write_text(body.replace(old, new) + source[len(body):])
                        spec = importlib.util.spec_from_file_location("mutant", copy)
                        module = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(module)
                        module.SKILLS, module.TOOLS = SKILLS, TOOLS
                        module.Servers(name).run(result)
                finally:
                    if file:
                        path.write_text(source)
                if result.testsRun != 1 or len(result.failures) != 1 or result.errors:
                    raise RuntimeError(f"{name}: mutant survived or equipment broke: "
                                       f"{result.errors} {result.failures}")
                caught += 1
                print(f"CAUGHT {name} ({file or 'wrong-origin equipment'}; "
                      f"{time.monotonic() - tick:.2f}s)", flush=True)
        finally:
            SKILLS = original
    return caught


def run():
    names = sys.argv[1:] or unittest.defaultTestLoader.getTestCaseNames(Servers)
    suite = unittest.defaultTestLoader.loadTestsFromNames(
        ["Servers." + name for name in names], sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    caught = mutations(names) if result.wasSuccessful() else 0
    print(f"{result.testsRun} controls; {caught} mutations caught (default, not opt-in)",
          flush=True)
    return not result.wasSuccessful()


def main():
    global TOOLS
    SCRATCH.mkdir(exist_ok=True)
    started = time.monotonic()
    try:
        if "LCARS_SERVER_TOOLS" in os.environ:
            return run()
        with tempfile.TemporaryDirectory(prefix="tools-", dir=SCRATCH) as tmp:
            TOOLS = Path(tmp)
            dump(TOOLS / "package.json", {
                "private": True, "dependencies": {"@playwright/test": "1.57.0"},
            })
            command(["npm", "install", "--no-audit", "--no-fund", "--silent"], TOOLS)
            return run()
    finally:
        print(f"ELAPSED {time.monotonic() - started:.2f}s", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
