"""S436: bind filed issues and scoped units through the shipped commands."""
import importlib.util
import json
from pathlib import Path
import re
import unittest
from clock_harness import guard_clock_suite as setUpModule

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "order_equipment", ROOT / "tests/lib/ech-work-order.test.py")
equipment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(equipment)


class BindExistingWork(equipment.WorkOrder):
    def filing(self, *args, issue_state="OPEN", park=False):
        self.forge_log = self.home / "filing-forge.jsonl"
        forge = self.home / "filing-forge"
        forge.write_text("""#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FILING_FORGE_LOG"], "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1:3] == ["issue", "view"]:
    if os.environ["FILING_ISSUE_STATE"] == "MISSING":
        print("Could not resolve to an Issue with the number of 175", file=sys.stderr)
        sys.exit(1)
    print(os.environ["FILING_ISSUE_STATE"])
elif sys.argv[1:3] == ["issue", "create"]:
    print("https://example.invalid/issues/522")
""")
        forge.chmod(0o755)
        prd = self.home / "file-prd.md"
        prd.write_text("""# Mission: Bind the existing issue

**Type:** bug
**Goal:** Deliver the fix on the existing issue.
**Acceptance Criteria:**
- No duplicate issue is opened.
**Out of Scope:**
- Other work orders.
**Constraints:**
- Keep existing authority checks.
""")
        return self.command(
            "skills/lcars-file/file.sh",
            *(("--park", "Deliver the existing issue") if park else ("--prd", prd)),
            *args,
            LCARS_GH_BIN=str(forge), FILING_FORGE_LOG=str(self.forge_log),
            FILING_ISSUE_STATE=issue_state, LCARS_RUN_BIN=str(self.fake))

    def test_s436_existing_issue_is_bound_without_creating(self):
        result = self.filing("--issue", "175")
        self.assertEqual(result.returncode, 0, result.stdout)
        calls = [json.loads(row) for row in self.forge_log.read_text().splitlines()]
        self.assertTrue(any(row[:3] == ["issue", "view", "175"] for row in calls), calls)
        states = [json.loads(p.read_text()) for p in self.mission.parent.glob("lcars-*/state.json")]
        self.assertEqual(len(states), 1, result.stdout)
        self.assertEqual(states[0]["githubIssue"], 175)
        self.assertIn("Mission filed:", result.stdout)
        self.assertFalse(any(row[:2] == ["issue", "create"] for row in calls), calls)
        print("EXISTING ISSUE REACHED:", calls[0], "=> Mission githubIssue=175; no create")

    def test_s436_closed_or_missing_issue_is_refused_before_filing(self):
        for state, reason in (("CLOSED", "closed"), ("MISSING", "Could not resolve")):
            with self.subTest(state=state):
                before = list(self.mission.parent.glob("lcars-*"))
                result = self.filing("--issue", "175", issue_state=state)
                self.assertTrue(self.forge_log.exists(), result.stdout)
                calls = [json.loads(row) for row in self.forge_log.read_text().splitlines()]
                self.assertIn(["issue", "view", "175", "--json", "state", "--jq", ".state"],
                              calls, result.stdout)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("#175", result.stdout)
                self.assertIn(reason, result.stdout)
                self.assertFalse(any(row[:2] == ["issue", "create"] for row in calls), calls)
                self.assertEqual(list(self.mission.parent.glob("lcars-*")), before)
                print("REFUSAL REACHED:", calls[0], "=>", result.stdout.strip())
                self.forge_log.unlink()

    def test_s436_default_filing_still_creates_an_issue(self):
        result = self.filing()
        self.assertEqual(result.returncode, 0, result.stdout)
        calls = [json.loads(row) for row in self.forge_log.read_text().splitlines()]
        self.assertEqual(sum(row[:2] == ["issue", "create"] for row in calls), 1, calls)
        self.assertFalse(any(row[:2] == ["issue", "view"] for row in calls), calls)
        states = [json.loads(p.read_text()) for p in self.mission.parent.glob("lcars-*/state.json")]
        self.assertEqual(states[0]["githubIssue"], 522)
        print("DEFAULT CREATE REACHED: githubIssue=522; exactly one issue create")

    def test_s436_park_binds_existing_issue_without_creating(self):
        result = self.filing("--issue", "175", park=True)
        self.assertEqual(result.returncode, 0, result.stdout)
        calls = [json.loads(row) for row in self.forge_log.read_text().splitlines()]
        self.assertTrue(any(row[:3] == ["issue", "view", "175"] for row in calls), calls)
        states = [json.loads(p.read_text()) for p in self.mission.parent.glob("lcars-*/state.json")]
        self.assertEqual(states[0]["githubIssue"], 175)
        self.assertTrue(states[0]["prdPending"])
        self.assertIn("Mission parked:", result.stdout)
        self.assertFalse(any(row[:2] == ["issue", "create"] for row in calls), calls)

    def test_s436_empty_issue_cannot_fall_back_to_creating(self):
        result = self.filing("--issue=")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("--issue", result.stdout)
        self.assertEqual(list(self.mission.parent.glob("lcars-*")), [])
        self.assertFalse(self.forge_log.exists(), result.stdout)

    def unbound_unit(self):
        data = self.order("merge")
        data.update(scope=["help-exits-zero"], missions={})
        self.ap.write_text(json.dumps(data))
        tier = self.command("skills/lcars-eeh/ech.sh", "tier", "help-exits-zero",
                            "--tier", "T1", "--why", "A bounded independently driven unit")
        self.assertEqual(tier.returncode, 0, tier.stdout)
        self.goal = self.home / "goal.txt"
        self.goal.write_text("Deliver notes through the existing factory.\n")

    def test_s436_unbound_delegate_refuses_and_printed_binding_executes(self):
        self.unbound_unit()
        result = self.command("skills/lcars-eeh/ech.sh", "delegate", "help-exits-zero",
                              "--goal", self.goal)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("help-exits-zero has no bound Mission", result.stdout)
        self.assertFalse(list((self.lcars / "delegates").glob("*/BRIEF.md")))
        command = re.search(r"run: (.+)", result.stdout)
        self.assertIsNotNone(command, result.stdout)
        launcher = self.bins / "lcars-ech"
        launcher.write_text(f'#!/usr/bin/env bash\nexec bash "{equipment.PRODUCT}/skills/lcars-eeh/ech.sh" "$@"\n')
        launcher.chmod(0o755)
        recovery = self.home / "recover"
        recovery.write_text("#!/usr/bin/env bash\n" + command[1] + "\n")
        bound = self.command(recovery, MISSION_ID="m-order")
        self.assertEqual(bound.returncode, 0, bound.stdout)
        self.assertEqual(json.loads(self.ap.read_text())["missions"]["help-exits-zero"]["id"],
                         "m-order")
        print("EXECUTED PRINTED BINDING:", command[1], "=>", bound.returncode)
        minted = self.command("skills/lcars-eeh/ech.sh", "delegate", "help-exits-zero",
                              "--goal", self.goal)
        self.assertEqual(minted.returncode, 0, minted.stdout)
        self.assertIn("MINTED: d1", minted.stdout)
        worker = self.research_worker()
        driven = self.command(
            "skills/lcars-eeh/ech.sh", "exec", "lcars-run/run.sh", "drive",
            "--mission", "m-order", "--step", LCARS_ECH_AS="d1",
            LCARS_WORKER_BIN=str(worker), LCARS_WORKER_CLI="claude",
            LCARS_WORKER_HANG_SECS="0", WORKER_LOG=str(self.home / "workers.log"))
        self.assertEqual(driven.returncode, 0, driven.stdout)
        self.assertIn("research-questions", (self.home / "workers.log").read_text())
        self.assertEqual(json.loads(self.state.read_text())["stage"], "validate")
        print("DELEGATED REAL FACTORY DRIVE:", driven.returncode, "research -> validate;",
              "worker role:", (self.home / "workers.log").read_text().strip())


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(BindExistingWork(name) for name in
                              loader.getTestCaseNames(BindExistingWork)
                              if name.startswith("test_s436_"))


def tearDownModule():
    print(f"ENGINE SHIMS: {equipment.WorkOrder.engine_calls} invocations, "
          f"{equipment.WorkOrder.model_calls} with --model")


if __name__ == "__main__":
    unittest.main()
