"""Captain-facing read commands, driven against real repository records."""
from clock_harness import guard_clock_suite as setUpModule
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]


class CaptainReadout(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix=".captain-readout-", dir=ROOT / "tests")
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        self.data = self.repo / ".git/lcars"
        self.mission = self.data / "missions/m-readout"
        self.mission.mkdir(parents=True)
        self.save("config.json", {"testCommand": "true", "standup": "file"})
        self.save("autopilot.json", {
            "startedAt": 1796590000, "scope": ["M0"],
            "missions": {"M0": {"id": "m-readout"}}, "drivers": {}, "questions": {},
            "workOrder": {"schema": "lcars-work-order-v1", "id": "readout",
                          "merge_policy": "wait", "ceiling_policy": "ask"},
        })
        self.state = {"id": "m-readout", "title": 'Make "$help" & <usage> answer',
                      "stage": "verify", "created": "2026-12-01T00:00:00Z",
                      "awaitingHuman": False}
        self.save("missions/m-readout/state.json", self.state)
        (self.mission / "prd.md").write_text("# Goal\nHelp must answer.\n")
        self.bin = self.repo / "bin"
        self.bin.mkdir()
        for name in ("claude", "copilot", "gh"):
            path = self.bin / name
            path.write_text('#!/bin/sh\nprintf "%s\\n" "$0" >> "$READOUT_CALLS"\nexit 97\n')
            path.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
                        LCARS_GH_BIN=str(self.bin / "gh"), LCARS_ECH_CWD=str(self.repo),
                        LCARS_VERSION_CHECK="0", READOUT_CALLS=str(self.repo / "calls"))
        self.addCleanup(self.assert_no_external_calls)

    def assert_no_external_calls(self):
        self.assertFalse((self.repo / "calls").exists())

    def save(self, relative, value):
        path = self.data / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2))

    def command(self, skill, *args, expected=0):
        result = subprocess.run(
            ["bash", str(ROOT / "skills" / skill), *args],
            cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout

    def test_status_preserves_decoded_newlines_and_orders_whole_mission_records(self):
        self.state.update(title="First line\nSecond line\n", stage="implement")
        self.save("missions/m-readout/state.json", self.state)
        self.save("missions/older/state.json", {
            "id": "older", "title": "Older mission", "stage": "done",
            "created": "2026-11-01T00:00:00Z"})
        output = self.command("lcars-status/status.sh")
        self.assertIn("LCARS", output)
        self.assertIn("older", output, "the populated table must have been reached")
        self.assertIn("First line\nSecond line\n\n", output)
        self.assertEqual(output.count("First line\nSecond line\n\n"), 1)
        self.assertLess(output.index("m-readout"), output.index("older"))

    def test_action_surfaces_name_the_mission_as_well_as_its_id(self):
        for command, reached in (("next", "NEXT: verify-gate m-readout"),
                                 ("landing", "stage=verify")):
            with self.subTest(command=command):
                output = self.command("lcars-eeh/ech.sh", command,
                                      expected=2 if command == "landing" else 0)
                self.assertIn(reached, output, "the real action path must be reached")
                self.assertIn(self.state["title"], output)
        self.state.update(awaitingHuman=True, pendingQuestion="Which help text?")
        self.save("missions/m-readout/state.json", self.state)
        with self.subTest(command="respond list"):
            output = self.command("lcars-respond/respond.sh", "list")
            self.assertIn("Which help text?", output)
            self.assertIn(self.state["title"], output)
        with self.subTest(command="standup --mission"):
            self.command("lcars-standup/standup.sh", "--mission", "m-readout")
            page = (self.data / "standups/latest/index.html").read_text()
            parser = HTMLParser()
            visible = []
            parser.handle_data = visible.append
            parser.feed(page.split("<body>", 1)[1])
            self.assertIn(self.state["title"], "".join(visible))

    def test_next_all_names_each_mission_not_only_the_first_action(self):
        run = json.loads((self.data / "autopilot.json").read_text())
        run["scope"].append("M1")
        run["missions"]["M1"] = {"id": "m-second"}
        self.save("autopilot.json", run)
        self.save("missions/m-second/state.json", {
            "id": "m-second", "title": "Keep the second Mission identifiable",
            "stage": "implement"})
        output = self.command("lcars-eeh/ech.sh", "next", "--all")
        self.assertIn("PLAN (in order):", output)
        self.assertIn("m-second", output, "the second planned action must be present")
        self.assertIn("Keep the second Mission identifiable", output)


if __name__ == "__main__":
    unittest.main()
