"""Public plan-save controls; --mutations proves each control can fail."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(os.environ.get("LCARS_RUN_SCRIPT", ROOT / "skills/lcars-run/run.sh")).resolve()
SCRATCH = ROOT / ".s383"


def ticket(ticket_id, title, **fields):
    return {
        "id": ticket_id, "title": title, "description": title,
        "acceptanceCriteria": ["The declared behaviour works."],
        "estimatedReadLoc": 10, "estimatedTestLoc": 10, "estimatedNewLoc": 10,
        "dependencies": [], "rationale": "An independent vertical slice.",
        **fields,
    }


class InitializationPlan(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.mission = self.repo / ".git/lcars/missions/init"
        self.mission.mkdir(parents=True)
        self.state = {"id": "init", "type": "feature", "title": "Foundation",
                      "stage": "plan", "missionType": "initialization"}
        self.plan = [
            ticket("t-001", "Establish the test runner", flipFlop="not-applicable"),
            ticket("t-008", "Playwright browser journey", estimatedNewLoc=0,
                   dependencies=["t-001"], flipFlop="not-applicable"),
        ]

    def save(self, *flags):
        (self.mission / "state.json").write_text(json.dumps(self.state))
        plan = self.repo / "candidate.json"
        plan.write_text(json.dumps(self.plan, indent=2) + "\n")
        env = dict(os.environ, LCARS_GH_BIN="false", LCARS_WORKER_BIN="false")
        self.result = subprocess.run(
            ["bash", str(SCRIPT), "plan-save", "--mission", "init",
             "--plan", str(plan), *flags], cwd=self.repo, env=env,
            capture_output=True, text=True, timeout=30)
        self.output = self.result.stdout + self.result.stderr
        return self.result

    def test_browser_waiver_refused_at_plan(self):
        self.assertNotEqual(self.save().returncode, 0, self.output)
        self.assertIn("t-008", self.output)
        self.assertIn("t-001", self.output)
        self.assertIn("Only the scaffold", self.output)
        self.assertIn("defer-ticket", self.output)
        self.assertIn("Implement only", self.output)
        self.assertIn("split", self.output)
        state = json.loads((self.mission / "state.json").read_text())
        self.assertEqual(state["stage"], "plan")
        self.assertFalse((self.mission / "plan.json").exists())
        self.assertFalse((self.mission / "waves.json").exists())

    def test_browser_only_needs_a_proof_plan(self):
        del self.plan[1]["flipFlop"]
        self.assertNotEqual(self.save().returncode, 0, self.output)
        self.assertIn("t-008", self.output)
        self.assertIn("browser-only", self.output)
        self.assertIn("flipFlopReason", self.output)

    def assert_advanced(self):
        self.assertEqual(self.save().returncode, 0, self.output)
        state = json.loads((self.mission / "state.json").read_text())
        self.assertEqual(state["stage"], "plan-review")
        self.assertEqual(json.loads((self.mission / "plan.json").read_text()), self.plan)

    def test_scaffold_only_waiver_passes(self):
        self.plan = self.plan[:1]
        self.assert_advanced()

    def test_normal_mission_same_tickets_passes(self):
        del self.state["missionType"]
        self.assert_advanced()

    def test_non_scaffold_without_waiver_passes(self):
        self.plan[1] = ticket("t-008", "Add offline export",
                              dependencies=["t-001"])
        self.assert_advanced()

    def test_browser_with_red_parent_proof_passes(self):
        self.plan[1]["flipFlop"] = "expected"
        self.plan[1]["flipFlopReason"] = (
            "The committed browser runner fails when the new journey file is absent.")
        self.assert_advanced()

    def test_browser_feature_without_waiver_passes(self):
        del self.plan[1]["flipFlop"]
        self.plan[1]["estimatedNewLoc"] = 20
        self.assert_advanced()

    def test_blank_browser_proof_is_not_a_waiver_escape(self):
        self.plan[1]["flipFlop"] = "expected"
        self.plan[1]["flipFlopReason"] = "  "
        self.assertNotEqual(self.save().returncode, 0, self.output)
        self.assertIn("t-008", self.output)

    def test_all_offenders_are_named(self):
        self.plan.append(ticket("t-009", "Configuration", flipFlop="not-applicable"))
        self.assertNotEqual(self.save().returncode, 0, self.output)
        self.assertIn("t-008:", self.output)
        self.assertIn("t-009:", self.output)

    def test_final_attempt_still_refused(self):
        self.assertNotEqual(self.save("--final-attempt").returncode, 0, self.output)
        self.assertIn("t-008", self.output)
        self.assertEqual(json.loads((self.mission / "state.json").read_text())["stage"],
                         "plan")


def mutations():
    """Run each broken variant only against its designated public control."""
    SCRATCH.mkdir(exist_ok=True)
    original_driver = (ROOT / "skills/lcars-run/run.sh").read_text()
    original_helper = (ROOT / "skills/lcars-run/initialization-plan.py").read_text()
    hook = '''  if [ "$_vrc" -eq 0 ] && mission_is_initialization; then
    "${LCARS_PYTHON_BIN:-python3}" "$SKILL_DIR/initialization-plan.py" \\
      "$PLAN" "$MISSION_ID" "$SELF" 2>>"$_verr" || _vrc=$?
  fi
'''
    variants = [
        ("waiver ignored", "browser_waiver_refused_at_plan", "helper",
         '''offenders.append((ticket["id"], 'declares flipFlop "not-applicable"'))''',
         "pass"),
        ("undeclared browser ignored", "browser_only_needs_a_proof_plan", "helper",
         "if browser_only and not proof_planned:", "if False:"),
        ("scaffold refused", "scaffold_only_waiver_passes", "helper",
         "for ticket in plan[1:]:", "for ticket in plan:"),
        ("normal mission refused", "normal_mission_same_tickets_passes", "driver",
         "&& mission_is_initialization; then", "; then"),
        ("ordinary slice refused", "non_scaffold_without_waiver_passes", "helper",
         "if browser_only and not proof_planned:", "if not proof_planned:"),
        ("honest browser refused", "browser_with_red_parent_proof_passes", "helper",
         "if browser_only and not proof_planned:", "if browser_only:"),
        ("browser feature refused", "browser_feature_without_waiver_passes", "helper",
         'ticket.get("estimatedNewLoc") == 0', 'True'),
        ("blank proof accepted", "blank_browser_proof_is_not_a_waiver_escape", "helper",
         "bool(reason.strip())", "True"),
        ("second offender hidden", "all_offenders_are_named", "helper",
         "for ticket in plan[1:]:", "for ticket in plan[1:2]:"),
        ("last attempt bypass", "final_attempt_still_refused", "driver",
         "&& mission_is_initialization; then",
         '&& mission_is_initialization && [ "${FINAL_ATTEMPT:-0}" != "1" ]; then'),
        ("refusal after persistence", "browser_waiver_refused_at_plan", "driver",
         hook, ""),
    ]
    caught = 0
    with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
        skills = Path(tmp) / "skills"
        skills.mkdir()
        for path in (ROOT / "skills").iterdir():
            if path.name != "lcars-run":
                (skills / path.name).symlink_to(path, target_is_directory=path.is_dir())
        run = skills / "lcars-run"
        run.mkdir()
        for path in (ROOT / "skills/lcars-run").iterdir():
            if path.name not in ("run.sh", "initialization-plan.py"):
                (run / path.name).symlink_to(path, target_is_directory=path.is_dir())
        (run / "run.sh").write_text(original_driver)
        (run / "initialization-plan.py").write_text(original_helper)
        baseline = subprocess.run(
            ["python3", str(Path(__file__).resolve())],
            env=dict(os.environ, LCARS_RUN_SCRIPT=str(run / "run.sh")),
            capture_output=True, text=True, timeout=300)
        if baseline.returncode:
            print(baseline.stdout + baseline.stderr, file=sys.stderr)
            raise RuntimeError("unmutated variant-tree controls failed")
        print("PASS unmutated variant-tree controls", flush=True)
        for name, control, target, old, new in variants:
            driver, helper = original_driver, original_helper
            source = driver if target == "driver" else helper
            if source.count(old) != 1:
                raise RuntimeError(f"{name}: mutation target is not unique")
            source = source.replace(old, new)
            if target == "driver":
                driver = source
            else:
                helper = source
            if name == "refusal after persistence":
                marker = '  cp "$PLAN" "$MISSION_DIR/plan.json"\n'
                if driver.count(marker) != 1:
                    raise RuntimeError("persistence target is not unique")
                driver = driver.replace(marker, marker + hook)
            (run / "run.sh").write_text(driver)
            (run / "initialization-plan.py").write_text(helper)
            result = subprocess.run(
                ["python3", str(Path(__file__).resolve()),
                 f"InitializationPlan.test_{control}"],
                env=dict(os.environ, LCARS_RUN_SCRIPT=str(run / "run.sh")),
                capture_output=True, text=True, timeout=60)
            output = result.stdout + result.stderr
            if result.returncode == 1 and "FAIL:" in output and "ERROR:" not in output:
                caught += 1
                print(f"CAUGHT {name}: test_{control}", flush=True)
            else:
                print(output, file=sys.stderr)
                raise RuntimeError(f"{name}: mutation survived or control broke")
    print(f"{caught}/{len(variants)} mutations caught")


if __name__ == "__main__":
    if sys.argv[1:] == ["--mutations"]:
        mutations()
    else:
        unittest.main(verbosity=2)
