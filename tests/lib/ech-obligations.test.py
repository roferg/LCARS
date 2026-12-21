"""First-hologram obligations through the real ECH and factory CLIs."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule
from importlib.util import module_from_spec, spec_from_file_location
from unittest.mock import patch


ROOT = Path(os.environ.get("LCARS_OBLIGATIONS_PRODUCT", Path(__file__).parent.parent.parent))
FARM = Path(os.environ.get("LCARS_OBLIGATIONS_FARM",
                           ROOT / "../../lcars-fixtures/s404-farm"))


class Obligations(unittest.TestCase):
    def setUp(self):
        for engine in ("claude", "copilot"):
            self.assertTrue(os.access(ROOT / "tests/lib/shims/deploy-watcher" / engine,
                                      os.X_OK), "SPEND FUSE: missing engine shim")
        FARM.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="obligations-", dir=FARM)
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.lcars = self.repo / ".git/lcars"
        self.mission = self.lcars / "missions/m-build"
        self.mission.mkdir(parents=True)
        (self.mission / "state.json").write_text(json.dumps({
            "id": "m-build", "stage": "done", "title": "Build the unit",
        }, indent=2) + "\n")
        (self.mission / "prd.md").write_text(
            "# Build\n\n**Goal:** A saved note survives reopening the app.\n")
        (self.lcars / "config.json").write_text('{"engine":"copilot"}\n')
        self.ap = self.lcars / "autopilot.json"
        self.record = {
            "scope": ["C06"], "missions": {"C06": {"id": "m-build"}},
            "units": {}, "delegates": {}, "drivers": {},
        }
        self.save()
        self.fake = self.repo / "fake"
        self.fake.write_text("#!/usr/bin/env bash\nexit 0\n")
        self.fake.chmod(0o755)
        self.shim_log = self.repo / "engine.log"
        self.addCleanup(self.no_engine)

    def save(self):
        self.ap.write_text(json.dumps(self.record, indent=2) + "\n")

    def no_engine(self):
        self.assertFalse(self.shim_log.exists() and self.shim_log.read_text(),
                         "An engine was invoked")

    def command(self, script, *args, seat=""):
        relative = lambda path: os.path.relpath(path, self.repo)
        env = dict(os.environ,
                   LCARS_ECH_CWD=".", LCARS_ECH_AS=seat, LCARS_ECH_CALLER="",
                   LCARS_RUN_BIN=relative(FARM / "bin/lcars-run"),
                   LCARS_SKILLS_DEST=relative(FARM / "claude-skills"),
                   LCARS_UPDATE_BIN=relative(FARM / "bin/lcars-update"),
                   LCARS_INSTALL_PREFIX=relative(FARM / "install"),
                   LCARS_GH_BIN="./fake", LCARS_NOTIFY="./fake",
                   LCARS_CRONTAB_BIN="./fake", LCARS_RUN_SCRIPT="./fake",
                   LCARS_APPROVE_SCRIPT="./fake", LCARS_XO_SCRIPT="./fake",
                   LCARS_VERSION_CHECK="0", LCARS_OWNER_ENFORCE="0",
                   LCARS_DRIVE_SHIM_LOG="engine.log",
                   PATH=relative(ROOT / "tests/lib/shims/deploy-watcher")
                   + ":" + os.environ["PATH"])
        return subprocess.run(
            ["bash", relative(ROOT / script), *args], cwd=self.repo, env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, timeout=40)

    def ech(self, *args, **kwargs):
        return self.command("skills/lcars-eeh/ech.sh", *args, **kwargs)

    def mint(self):
        result = self.ech("tier", "C06", "--tier", "T1", "--why", "one owner")
        self.assertEqual(result.returncode, 0, result.stdout)
        result = self.ech("delegate", "C06")
        self.assertEqual(result.returncode, 0, result.stdout)
        return result

    def test_main_t0_refuses_without_recording_and_names_t1(self):
        before = self.ap.read_bytes()
        result = self.ech("tier", "C06", "--tier", "T0", "--why", "small unit")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('lcars-ech tier C06 --tier T1 --why "', result.stdout)
        self.assertEqual(self.ap.read_bytes(), before)

    def test_seat_tier_remains_refused_for_escalation_chain(self):
        self.mint()
        before = self.ap.read_bytes()
        result = self.ech("tier", "C06", "--tier", "T0", "--why", "mine", seat="d1")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("tier: NOT A VERB A SUB-ECH MAY RUN", result.stdout)
        self.assertIn("escalation chain", result.stdout)
        self.assertEqual(self.ap.read_bytes(), before)

    def test_main_t1_still_records_reason(self):
        result = self.ech("tier", "C06", "--tier", "T1", "--why", "one owner")
        self.assertEqual(result.returncode, 0, result.stdout)
        unit = json.loads(self.ap.read_text())["units"]["C06"]
        self.assertEqual(unit["tier"], "T1")
        self.assertEqual(unit["tierWhy"], "one owner")

    def test_legacy_t0_handoff_names_legal_retiering_not_top_layer_building(self):
        self.record["units"] = {"C06": {"tier": "T0"}}
        self.save()
        before = self.ap.read_bytes()
        result = self.ech("delegate", "C06")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("T0 is yours to do", result.stdout)
        self.assertIn("lcars-ech tier C06 --tier T1", result.stdout)
        self.assertEqual(self.ap.read_bytes(), before)

    def test_main_drive_without_tier_or_delegate_is_refused_before_pickup(self):
        self.record["drivers"] = {"m-build": {"pid": os.getpid()}}
        self.save()
        before = self.ap.read_bytes()
        result = self.ech("drive", "m-build")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("lcars-ech delegate C06", result.stdout)
        self.assertIn('lcars-ech tier C06 --tier T1 --why "', result.stdout)
        self.assertIn("Spot-testing", result.stdout)
        self.assertIn("opinions downwards", result.stdout)
        self.assertEqual(self.ap.read_bytes(), before)
        self.assertFalse((self.mission / "driver.lock").exists())
        print("PICKUP REFUSAL:", result.stdout.strip())

    def test_factory_drive_and_exec_cannot_bypass_pickup(self):
        for route in ("factory", "exec"):
            with self.subTest(route=route):
                before = self.ap.read_bytes()
                if route == "factory":
                    result = self.command("skills/lcars-run/run.sh", "drive",
                                          "--mission", "m-build", "--step")
                else:
                    result = self.ech("exec", "lcars-run/run.sh", "drive",
                                      "--mission=m-build", "--step")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("lcars-ech delegate C06", result.stdout)
                self.assertEqual(self.ap.read_bytes(), before)
                self.assertFalse((self.mission / "driver.lock").exists())

    def test_direct_build_stages_cannot_pick_up_an_unstaffed_unit(self):
        for stage in ("research", "validate", "plan", "plan-review", "schedule",
                      "implement", "implement-ticket", "gate", "save", "plan-save",
                      "review-save", "validate-pause", "validate-advance",
                      "impl-save-result", "impl-advance"):
            with self.subTest(stage=stage):
                result = self.command("skills/lcars-run/run.sh", stage,
                                      "--mission", "m-build")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("lcars-ech delegate C06", result.stdout)

    def test_internal_waiter_cannot_pick_up_an_unstaffed_unit(self):
        before = self.ap.read_bytes()
        result = self.ech("_waiter", "m-build", "waiter-test.log")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("lcars-ech delegate C06", result.stdout)
        self.assertEqual(self.ap.read_bytes(), before)
        self.assertFalse((self.repo / "waiter-test.log").exists())

    def verification_equipment(self, staffed):
        spec = spec_from_file_location("work_order_equipment",
                                       ROOT / "tests/lib/ech-work-order.test.py")
        equipment = module_from_spec(spec)
        spec.loader.exec_module(equipment)
        case = equipment.WorkOrder("runTest")
        with patch.dict(os.environ, {"TMPDIR": str(FARM / "proof-tmp")}):
            case.setUp()
        def cleanup():
            try:
                self.assertFalse(case.shim_log.exists() and case.shim_log.read_text(),
                                 "An engine was invoked by verification equipment")
            finally:
                case.doCleanups()
        self.addCleanup(cleanup)
        case.order("merge")
        if staffed:
            goal = case.home / "goal.md"
            goal.write_text("A saved note survives reopening the app.\n")
            for args in (("tier", "M0", "--tier", "T1", "--why", "one owner"),
                         ("delegate", "M0", "--goal", str(goal))):
                result = case.command("skills/lcars-eeh/ech.sh", *args)
                self.assertEqual(result.returncode, 0, result.stdout)
        return case

    def test_top_layer_live_check_and_remeasurement_with_or_without_delegate(self):
        for staffed in (False, True):
            with self.subTest(staffed=staffed):
                case = self.verification_equipment(staffed)
                for _ in range(2):
                    result = case.command("skills/lcars-eeh/ech.sh", "live-check",
                                          "m-order", "--type", "cli")
                    self.assertEqual(result.returncode, 0, result.stdout)
                    self.assertIn("LIVE CHECK", result.stdout)
                    print(f"live-check staffed={staffed}: exit={result.returncode}")

    def test_top_layer_real_approve_and_land_with_or_without_delegate(self):
        for staffed in (False, True):
            for route in ("approve", "land"):
                with self.subTest(staffed=staffed, route=route):
                    case = self.verification_equipment(staffed)
                    case.prepare_tip()
                    case.origin()
                    log = case.home / "forge.jsonl"
                    args = (("skills/lcars-eeh/ech.sh", "land", "m-order")
                            if route == "land" else
                            ("skills/lcars-eeh/ech.sh", "exec",
                             "lcars-approve/approve.sh", "--mission", "m-order"))
                    result = case.command(*args, LCARS_GH_BIN=str(case.forge()),
                                          FORGE_LOG=str(log),
                                          LCARS_RUN_SCRIPT=str(case.fake))
                    self.assertEqual(result.returncode, 0, result.stdout)
                    self.assertEqual(case.git("rev-parse", "main"), case.tip)
                    self.assertEqual(json.loads(case.state.read_text())["stage"], "done")
                    self.assertIn('["pr", "merge"', log.read_text())
                    print(f"{route} staffed={staffed}: exit={result.returncode}; "
                          "real approve merged, stage=done")

    def test_seat_delegate_still_refused_by_s366_depth_cap(self):
        self.mint()
        before = self.ap.read_bytes()
        result = self.ech("delegate", "C06", seat="d1")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("delegate: NOT A VERB A SUB-ECH MAY RUN", result.stdout)
        self.assertIn("SUB-ECHS ARE EXACTLY ONE LAYER DEEP", result.stdout)
        self.assertIn("HAND THE WORK BACK UP", result.stdout)
        self.assertIn("CHUNK IT INTO MORE MISSIONS", result.stdout)
        self.assertEqual(self.ap.read_bytes(), before)
        print("S366 delegate: nonzero; depth-cap reason; record unchanged")

    def test_hourly_contradiction_still_prints_without_offering_delegate_t0(self):
        for tier in ("T1", "T2"):
            with self.subTest(tier=tier):
                self.record["units"] = {"C06": {"tier": tier}}
                self.save()
                before = self.ap.read_bytes()
                for verb in ("status", "stalled"):
                    result = self.ech(verb)
                    self.assertIn(f"CONTRADICTION: C06 declared={tier} delegate=none",
                                  result.stdout)
                    self.assertIn("lcars-ech delegate C06", result.stdout)
                    self.assertNotIn("a delegate may choose T0", result.stdout)
                    self.assertNotIn("--tier T0", result.stdout)
                self.assertEqual(self.ap.read_bytes(), before)

    def test_named_delegate_route_mints_an_ech_with_its_existing_boundary(self):
        self.record["drivers"] = {"m-build": {"pid": os.getpid()}}
        self.save()
        refused = self.ech("drive", "m-build")
        self.assertIn("lcars-ech delegate C06", refused.stdout)
        self.mint()
        record = json.loads(self.ap.read_text())
        seat = record["delegates"]["d1"]
        self.assertEqual((seat["mintedBy"], seat["depth"]), ("main", 1))
        brief = (self.lcars / "delegates/d1/BRIEF.md").read_text()
        actor = re.search(r"export LCARS_ECH_AS=([a-z0-9-]+)", brief)
        self.assertIsNotNone(actor, brief)
        self.assertEqual(actor[1], "d1")
        result = self.ech("tier", "C06", "--tier", "T0", "--why", "mine",
                          seat=actor[1])
        self.assertIn("tier: NOT A VERB A SUB-ECH MAY RUN", result.stdout)
        self.assertNotEqual(result.returncode, 0)
        result = self.ech("drive", "m-build")
        self.assertIn("already live", result.stdout)
        self.assertNotIn("THE FIRST HOLOGRAM NEVER BUILDS", result.stdout)

    def test_staffed_factory_pickup_and_seat_work_stay_legal(self):
        self.mint()
        for seat in ("", "d1"):
            with self.subTest(seat=seat or "main"):
                result = self.ech("exec", "lcars-run/run.sh", "drive",
                                  "--mission", "m-build", "--step", seat=seat)
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertIn("Mission shipped", result.stdout)

    def test_direct_factory_cannot_treat_an_unbacked_or_wrong_seat_as_a_driver(self):
        result = self.command("skills/lcars-run/run.sh", "drive",
                              "--mission", "m-build", "--step", seat="missing")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.mint()
        other = self.lcars / "missions/m-other"
        other.mkdir()
        (other / "state.json").write_text(json.dumps({"id": "m-other", "stage": "done"}))
        result = self.command("skills/lcars-run/run.sh", "drive",
                              "--mission", "m-other", "--step", seat="d1")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.record = json.loads(self.ap.read_text())
        self.record["delegates"]["d1"]["validates"] = "C06"
        self.save()
        result = self.command("skills/lcars-run/run.sh", "drive",
                              "--mission", "m-build", "--step", seat="d1")
        self.assertNotEqual(result.returncode, 0, result.stdout)

    def test_closed_or_validator_only_seat_does_not_staff_build_work(self):
        self.mint()
        marker = self.lcars / "delegates/d1/OPEN"
        marker.unlink()
        result = self.command("skills/lcars-run/run.sh", "drive",
                              "--mission", "m-build", "--step")
        self.assertIn("lcars-ech delegate C06", result.stdout)
        self.assertNotEqual(result.returncode, 0)
        marker.touch()
        self.record = json.loads(self.ap.read_text())
        self.record["delegates"]["d1"]["validates"] = "C06"
        self.save()
        result = self.command("skills/lcars-run/run.sh", "drive",
                              "--mission", "m-build", "--step")
        self.assertIn("lcars-ech delegate C06", result.stdout)
        self.assertNotEqual(result.returncode, 0)

    def test_open_marker_not_a_second_status_rule_decides_seat_liveness(self):
        self.mint()
        self.record = json.loads(self.ap.read_text())
        self.record["delegates"]["d1"]["status"] = "done"
        self.save()
        result = self.command("skills/lcars-run/run.sh", "drive",
                              "--mission", "m-build", "--step")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_ancestor_and_filed_chunk_ownership_both_staff_the_actual_work(self):
        self.mint()
        child = self.lcars / "missions/m-child"
        child.mkdir()
        state = {"id": "m-child", "stage": "done", "parentMission": "m-build"}
        (child / "state.json").write_text(json.dumps(state, indent=2))
        for owned in (False, True):
            with self.subTest(filed=owned):
                if owned:
                    del state["parentMission"]
                    (child / "state.json").write_text(json.dumps(state, indent=2))
                    (self.lcars / "chunk-owners").write_text("m-child\td1\n")
                result = self.command("skills/lcars-run/run.sh", "drive",
                                      "--mission", "m-child", "--step")
                self.assertEqual(result.returncode, 0, result.stdout)

    def test_standalone_factory_without_ech_job_is_unchanged(self):
        self.ap.unlink()
        result = self.command("skills/lcars-run/run.sh", "drive",
                              "--mission", "m-build", "--step")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("Mission shipped", result.stdout)

    def test_top_layer_spot_test_and_note_to_child_stay_legal(self):
        for staffed in (False, True):
            with self.subTest(staffed=staffed):
                if staffed:
                    self.mint()
                result = self.ech("exec", "lcars-run/run.sh", "health",
                                  "--mission", "m-build")
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertNotIn("THE FIRST HOLOGRAM NEVER BUILDS", result.stdout)
        brief = self.lcars / "delegates/d1/BRIEF.md"
        with brief.open("a") as handle:
            handle.write("\nSpot-test opinion: keep the empty-state copy shorter.\n")
        self.assertIn("Spot-test opinion:", brief.read_text())
        result = self.ech("beat", "d1", "Opinion downwards: shorten empty-state copy")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_no_surface_claims_a_delegate_can_choose_t0(self):
        forbidden = ("a delegate may choose T0", "A **delegate** may tier a unit T0",
                     "nesting needs a floor", "advisory, not a gate")
        for path in ("skills/lcars-eeh/DELEGATION.md", "skills/lcars-eeh/ech.sh"):
            text = (ROOT / path).read_text()
            for sentence in forbidden:
                self.assertNotIn(sentence.lower(), text.lower(), f"{path}: {sentence}")
        doc = (ROOT / "skills/lcars-eeh/DELEGATION.md").read_text()
        self.assertEqual(doc.count("### ONE LAYER, AND WHAT STILL GOES UP"), 1)
        self.assertIn("subech_boundary_or_die", doc)
        self.assertIn("subech_exec_target_or_die", doc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
