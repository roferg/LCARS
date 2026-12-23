"""S445 F38: `init` must never silently open a job with an empty scope.

`init` used to write `"scope": []` into autopilot.json whenever `--scope` was
omitted, even when the work order it was handed declared real chunks in
`fields.chunks` (the milestone list `lcars-brief` writes). Those chunk ids
were echoed straight back into `workOrder.fields.chunks` and then never read
into `scope` — the one field every later verb checks authority against. A
job opened this way reported "recorded scope: (none)", a captain's single
yes to that assessment looked like approving an empty job rather than a
broken one, and `preflight` then exited 0 on every later run: a silently-
did-nothing job that reports success.

`init` now defaults `scope` from the work order's declared chunks when
`--scope` is left out, and an explicit `--scope` still always wins (the
operator overriding the work order on purpose). This suite drives the real
`ech.sh init` end to end, with every outward dependency env-injected, so a
regression here is caught as a real run, not a unit of python.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule


ROOT = Path(__file__).resolve().parents[2]
ECH = ROOT / "skills/lcars-eeh/ech.sh"


class ScopeFromChunks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="lcars-s445-scope-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.repo = self.root / "repo"
        subprocess.run(["git", "init", "-qb", "main", str(self.repo)], check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.email",
                        "t@example.com"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.name", "Tester"],
                       check=True)
        (self.repo / "README.md").write_text("seed\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-qm", "seed"], check=True)
        self.data = self.repo / ".git/lcars"
        self.data.mkdir()
        self.write(self.data / "config.json", {})
        self.spec = self.root / "spec.md"
        self.spec.write_text("# A spec\n")
        self.order = self.root / "work-order.json"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.agents = self.root / "agents"
        self.executable("launchctl", "#!/usr/bin/env bash\nexit 0\n")
        self.executable("gh", "#!/usr/bin/env bash\nexit 0\n")
        self.table = self.root / "crontab.txt"
        self.table.write_bytes(b"")
        self.executable("crontab", """#!/usr/bin/env python3
import pathlib, sys
table = pathlib.Path(sys.argv[0]).parent.parent / "crontab.txt"
if sys.argv[1:] == ["-l"]:
    sys.stdout.buffer.write(table.read_bytes())
elif sys.argv[1:] == ["-"]:
    table.write_bytes(sys.stdin.buffer.read())
else:
    sys.exit(97)
""")
        self.executable("notify", "#!/usr/bin/env bash\nexit 0\n")
        self.env = dict(
            os.environ, LCARS_ECH_CWD=str(self.repo), LCARS_SELF_CMD="lcars-ech",
            LCARS_CLOCK_SUITE_ACTIVE="1",
            LCARS_LAUNCHAGENTS_DIR=str(self.agents),
            LCARS_LAUNCHCTL_BIN=str(self.bin / "launchctl"),
            LCARS_CRONTAB_BIN=str(self.bin / "crontab"),
            LCARS_GH_BIN=str(self.bin / "gh"), LCARS_NOTIFY=str(self.bin / "notify"),
            LCARS_WORKER_BIN=str(self.bin / "notify"),
            LCARS_COPILOT_BIN=str(self.bin / "notify"),
            LCARS_CLAUDE_BIN=str(self.bin / "notify"),
            LCARS_VERSION_CHECK="0", PYTHONDONTWRITEBYTECODE="1")

    @staticmethod
    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def executable(self, name, body):
        path = self.bin / name
        path.write_text(body)
        path.chmod(0o755)
        return path

    def init(self, *extra):
        return subprocess.run(
            ["bash", str(ECH), "init", "--spec", str(self.spec),
             "--work-order", str(self.order), *extra],
            cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=60)

    def scope(self):
        return json.loads((self.data / "autopilot.json").read_text())["scope"]

    # 1 ------------------------------------------------------------------
    def test_scope_defaults_from_the_work_orders_declared_chunks(self):
        """THE CONTROL: a work order with real chunks and no --scope at all."""
        self.write(self.order, {
            "merge_policy": "wait", "ceiling_policy": "ask",
            "chunks": [{"id": "store", "title": "Local store", "depends_on": []},
                      {"id": "editor", "title": "Notes editor", "depends_on": ["store"]}],
        })
        result = self.init()
        self.assertIn(result.returncode, (0, 10), result.stdout + result.stderr)
        self.assertTrue((self.data / "autopilot.json").is_file(), result.stdout)
        self.assertEqual(self.scope(), ["store", "editor"],
                         "init must record the work order's declared chunk ids as "
                         "scope when --scope is omitted, never an empty list")
        # The board assessment must name them too, not read as an empty job.
        self.assertIn("recorded scope: store, editor", result.stdout)
        self.assertNotIn("recorded scope: (none)", result.stdout)

    # 2 ------------------------------------------------------------------
    def test_explicit_scope_wins_over_the_declared_chunks(self):
        """An operator who passes --scope is overriding the work order on
        purpose; the chunk default must never clobber that choice."""
        self.write(self.order, {
            "merge_policy": "wait", "ceiling_policy": "ask",
            "chunks": [{"id": "store", "title": "Local store", "depends_on": []},
                      {"id": "editor", "title": "Notes editor", "depends_on": ["store"]}],
        })
        result = self.init("--scope", "only-this-one")
        self.assertIn(result.returncode, (0, 10), result.stdout + result.stderr)
        self.assertEqual(self.scope(), ["only-this-one"],
                         "an explicit --scope must win over the work order's chunks")

    # 3 ------------------------------------------------------------------
    def test_genuinely_empty_scope_still_stops_for_the_captains_yes_on_the_first_run(self):
        """A work order that declares NO chunks (so there is nothing honest
        to default) must never exit 0 on the very first, unattended
        preflight — it has to stop for the captain's own explicit yes, the
        same as every other case `pf_q_board` already covers, rather than
        silently proceed on an empty board."""
        self.write(self.order, {"merge_policy": "wait", "ceiling_policy": "ask"})
        result = self.init()
        self.assertEqual(self.scope(), [],
                         "with no chunks declared there is nothing honest to "
                         "default scope to; it must stay empty, not guessed")
        self.assertEqual(result.returncode, 10, result.stdout + result.stderr)
        self.assertIn("QUESTION FOR THE CAPTAIN", result.stdout)
        self.assertIn("Whole-board assessment", result.stdout)


if __name__ == "__main__":
    unittest.main()
