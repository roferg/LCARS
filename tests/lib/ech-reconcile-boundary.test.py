"""Reconcile may check and merge, but only staffed work may hire a repair worker."""
import json
import hashlib
import os
from pathlib import Path
import unittest
from clock_harness import guard_clock_suite as setUpModule
from importlib.util import module_from_spec, spec_from_file_location

ROOT = Path(os.environ.get("LCARS_OBLIGATIONS_PRODUCT",
                           Path(__file__).parent.parent.parent))
spec = spec_from_file_location("obligations", ROOT / "tests/lib/ech-obligations.test.py")
obligations = module_from_spec(spec)
spec.loader.exec_module(obligations)


class ReconcileBoundary(unittest.TestCase):
    setUp = obligations.Obligations.setUp
    save = obligations.Obligations.save
    no_engine = obligations.Obligations.no_engine
    command = obligations.Obligations.command
    ech = obligations.Obligations.ech
    verification_equipment = obligations.Obligations.verification_equipment

    def equipment(self, staffed=False):
        case = self.verification_equipment(staffed)
        adapter = case.home / "adapter"
        adapter.write_text("""#!/usr/bin/env bash
printf '%s\\n' "$LCARS_WORKER_ROLE" >> "$ADAPTER_LOG"
if [ "$LCARS_WORKER_ROLE" = reconcile-resolve ]; then
  printf 'both intents\\n' > seed
fi
""")
        adapter.chmod(0o755)
        case.adapter = adapter
        case.adapter_log = case.home / "adapter.log"
        return case

    def divergent(self, case, conflict):
        case.git("checkout", "-q", "lcars/m-order")
        (case.repo / "seed").write_text("mission intent\n")
        case.git("add", "seed")
        case.git("commit", "-qm", "mission intent")
        case.tip = case.git("rev-parse", "HEAD")
        case.git("checkout", "-q", "main")
        (case.repo / ("seed" if conflict else "base-note")).write_text("base intent\n")
        case.git("add", ".")
        case.git("commit", "-qm", "base intent")
        case.git("push", "-q", "origin", "main")

    def reconcile(self, case, route, seat=""):
        args = (("skills/lcars-run/run.sh", "reconcile", "--mission", "m-order")
                if route == "factory" else
                ("skills/lcars-eeh/ech.sh", "exec", "lcars-run/run.sh",
                 "reconcile", "--mission", "m-order"))
        return case.command(
            *args, LCARS_ECH_AS=seat, LCARS_ECH_CALLER="",
            LCARS_WORKER_ADAPTER=str(case.adapter), ADAPTER_LOG=str(case.adapter_log),
            LCARS_WORKER_BIN="claude", LCARS_MAX_WORKER_TRIES="1",
            LCARS_RECONCILE_MAX="1", LCARS_LOG_SCRIPT=str(case.fake),
            LCARS_RESOLVE_LOGS_SCRIPT=str(case.fake))

    def test_unstaffed_conflict_refused_before_any_worker_by_both_routes(self):
        refusals = []
        for route in ("factory", "exec"):
            with self.subTest(route=route):
                case = self.equipment()
                self.divergent(case, conflict=True)
                before = case.ap.read_bytes()
                result = self.reconcile(case, route)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("lcars-ech delegate M0", result.stdout)
                self.assertIn("live-check, approve, land", result.stdout)
                self.assertFalse(case.adapter_log.exists(), result.stdout)
                self.assertEqual(case.ap.read_bytes(), before)
                self.assertEqual(case.git("rev-parse", "lcars/m-order"), case.tip)
                self.assertEqual(len(case.git("worktree", "list").splitlines()), 1)
                refusals.append(next(line for line in result.stdout.splitlines()
                                     if line.startswith("ECH authority:")))
                print(f"{route}: exit={result.returncode}; workers=0\n{result.stdout}")
        self.assertEqual(len(refusals), 2)
        self.assertEqual(refusals[0], refusals[1])

    def test_unstaffed_check_fast_forward_and_clean_merge_need_no_worker(self):
        for route in ("factory", "exec"):
            for shape in ("not-ahead", "fast-forward", "clean-merge"):
                with self.subTest(route=route, shape=shape):
                    case = self.equipment()
                    state = json.loads(case.state.read_text())
                    del state["prUrl"]
                    case.state.write_text(json.dumps(state))
                    if shape == "fast-forward":
                        (case.repo / "base-note").write_text("new base\n")
                        case.git("add", "base-note")
                        case.git("commit", "-qm", "advance base")
                        case.git("push", "-q", "origin", "main")
                    elif shape == "clean-merge":
                        self.divergent(case, conflict=False)
                    result = self.reconcile(case, route)
                    self.assertEqual(result.returncode, 0, result.stdout)
                    self.assertIn("RECONCILE: ok", result.stdout)
                    case.git("merge-base", "--is-ancestor", "main", "lcars/m-order")
                    self.assertFalse(case.adapter_log.exists(), result.stdout)
                    print(f"{route} {shape}: exit=0; workers=0\n{result.stdout}")

    def test_staffed_conflict_repairs_for_main_and_seat_on_both_routes(self):
        for route in ("factory", "exec"):
            for seat in ("", "d1"):
                with self.subTest(route=route, seat=seat or "main"):
                    case = self.equipment(staffed=True)
                    self.divergent(case, conflict=True)
                    result = self.reconcile(case, route, seat)
                    self.assertEqual(result.returncode, 30, result.stdout)
                    self.assertIn("awaiting-reapprove", result.stdout)
                    self.assertEqual(case.adapter_log.read_text(), "reconcile-resolve\n")
                    self.assertEqual(case.git("show", "lcars/m-order:seed"), "both intents")
                    print(f"{route} staffed actor={seat or 'main'}: repaired; "
                          "workers=1; existing reapprove gate=30")

    def test_unstaffed_logical_conflict_refuses_author_and_undoes_red_merge(self):
        for route in ("factory", "exec"):
            with self.subTest(route=route):
                case = self.equipment()
                self.divergent(case, conflict=False)
                case.git("checkout", "-q", "lcars/m-order")
                suite = case.repo / "tests/proof.sh"
                suite.parent.mkdir()
                content = """python3 - <<'PY'
from pathlib import Path
import unittest
class OriginalBehavior(unittest.TestCase):
    def test_base_note_is_absent(self):
        self.assertFalse(Path("base-note").exists())
unittest.main()
PY
"""
                suite.write_text(content)
                case.git("add", "tests/proof.sh")
                case.git("commit", "-qm", "prove original behavior")
                case.tip = case.git("rev-parse", "HEAD")
                case.git("checkout", "-q", "main")
                ticket = case.mission / "tickets/t-001"
                ticket.mkdir(parents=True)
                (ticket / "proof-tests.sha256").write_text(
                    hashlib.sha256(content.encode()).hexdigest()
                    + "  tests/proof.sh\n")
                (ticket / "result.json").write_text('{"passed":true,"attempts":1}\n')
                (case.mission / "approved-plan.json").write_text(
                    '[{"id":"t-001","title":"Keep the original behavior"}]\n')
                (case.mission / "waves.json").write_text(json.dumps(
                    [{"wave": 1, "tickets": [{"id": "t-001", "issue": 101}]}], indent=2))
                case.config.write_text('{"testCommand":"bash tests/proof.sh"}\n')
                result = self.reconcile(case, route)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("lcars-ech delegate M0", result.stdout)
                self.assertFalse(case.adapter_log.exists(), result.stdout)
                self.assertEqual(case.git("rev-parse", "lcars/m-order"), case.tip)
                self.assertEqual(len(case.git("worktree", "list").splitlines()), 1)
                print(f"{route} logical conflict: exit=1; workers=0; red merge undone")

    def test_unstaffed_approve_and_land_use_real_reconcile_and_merge(self):
        for staffed in (False, True):
            for route in ("approve", "land"):
                with self.subTest(staffed=staffed, route=route):
                    case = self.equipment(staffed)
                    case.prepare_tip()
                    log = case.home / "forge.jsonl"
                    args = (("skills/lcars-eeh/ech.sh", "land", "m-order")
                            if route == "land" else
                            ("skills/lcars-eeh/ech.sh", "exec",
                             "lcars-approve/approve.sh", "--mission", "m-order"))
                    result = case.command(
                        *args, LCARS_ECH_AS="", LCARS_ECH_CALLER="",
                        LCARS_GH_BIN=str(case.forge()), FORGE_LOG=str(log),
                        LCARS_RUN_SCRIPT=str(ROOT / "skills/lcars-run/run.sh"),
                        LCARS_WORKER_ADAPTER=str(case.adapter),
                        ADAPTER_LOG=str(case.adapter_log))
                    self.assertEqual(result.returncode, 0, result.stdout)
                    self.assertIn("RECONCILE: ok", result.stdout)
                    self.assertIn("APPROVE: merged", result.stdout)
                    self.assertEqual(case.git("rev-parse", "main"), case.tip)
                    self.assertEqual(json.loads(case.state.read_text())["stage"], "done")
                    self.assertIn('["pr", "merge"', log.read_text())
                    self.assertFalse(case.adapter_log.exists(), result.stdout)
                    print(f"{route} staffed={staffed}: exit=0; pr merge in forge; "
                          "Main equals delivered tip; Mission Done; workers=0\n"
                          f"{result.stdout}")

    def test_shipped_docs_and_usage_name_only_choices_the_actor_can_make(self):
        case = self.equipment()
        result = case.command("skills/lcars-eeh/eeh.sh", "docs", "delegation")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("--tier T0|T1|T2", result.stdout)
        self.assertNotIn("high/high estimate tiered T0 is a legitimate call", result.stdout)
        self.assertIn("high/high estimate tiered T1", result.stdout)
        self.assertIn("low/low", result.stdout)
        self.assertIn("FREE JUDGEMENT", result.stdout)
        self.assertIn("not a floor", result.stdout)
        self.assertIn("main ECH", result.stdout)
        self.assertIn("A sub-ECH cannot run `tier`", result.stdout)
        for args in (("--help",), ("tier",), ("tier", "M0"),
                     ("tier", "M0", "--tier", "invalid", "--why", "reason")):
            with self.subTest(args=args):
                result = case.command("skills/lcars-eeh/ech.sh", *args)
                self.assertNotIn("--tier T0|T1|T2", result.stdout)
                self.assertIn("T1|T2", result.stdout)

    def test_free_judgement_keeps_choice_estimate_and_reason_in_ledger(self):
        case = self.equipment()
        for tier, criticality in (("T1", "high"), ("T2", "low")):
            with self.subTest(tier=tier):
                estimate = {"reasoningCriticality": criticality,
                            "implCriticality": criticality}
                (case.mission / "estimate.json").write_text(json.dumps(estimate))
                reason = "I disagree with the estimate"
                result = case.command("skills/lcars-eeh/ech.sh", "tier", "M0",
                                      "--tier", tier, "--why", reason)
                self.assertEqual(result.returncode, 0, result.stdout)
                unit = json.loads(case.ap.read_text())["units"]["M0"]
                entry = unit["tierLedger"]["t1" if tier == "T1" else "t2"]
                self.assertEqual((entry["tier"], entry["why"]), (tier, reason))
                self.assertIn(criticality, entry["estimateShown"])
                self.assertIn(criticality, unit["estimateShown"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
