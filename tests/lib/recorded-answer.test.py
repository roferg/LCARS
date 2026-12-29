"""A re-running gate is answerable: reporter timings are observations, not questions.

THE DEFECT THIS SUITE EXISTS FOR, measured on the live capstone Mission
lcars-20261228-002-424f (2026-12-28). `recorded-answer.py` compared the saved
answer's `questions` array to the pending gate's with WHOLE-VALUE equality. That
array embeds node --test's wall-clock timings, which are re-measured on every
run by construction:

    -  "ℹ duration_ms 180.673375"          +  "ℹ duration_ms 177.76625"
    -  "✖ .../minesweeper-spec.md (67.427416ms)"
                                           +  "✖ .../minesweeper-spec.md (64.8165ms)"

Stage, ticketId, the failing-test list and every count were identical. Two
answers were recorded against that gate and BOTH were refused with "no recorded
answer matches this pending stage, questions and ticket", so EVERY re-running
gate in the factory was unanswerable in principle.

The REAL captured pending.json/answers.json pair is the first fixture here, so
the case the captain actually hit is the case the suite proves.

WHAT THE SUITE HOLDS THE CURE TO. The matcher's own docstring is the fence —
"never to an unrelated earlier decision" — so every control below asks the
matcher to REFUSE, and the one positive case is the live pair. The controls
cover the failing-test list, the counts, the stage, the ticketId, the array
LENGTH, the ORDER of the lines, the already-consumed fingerprint, and a gate
question carrying a BUDGET verdict. The budget control is the hazard: if a
question's number IS the question ("under 30 seconds"), placeholding it would
let an answer about a 45s run clear a 90s run.
"""
import copy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from clock_harness import guard_clock_suite as setUpModule  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
SKILLS = Path(os.environ.get("LCARS_RECORDED_ANSWER_SKILLS", ROOT / "skills"))
MATCHER = SKILLS / "lcars-respond/recorded-answer.py"
LIVE = ROOT / "tests/fixtures/recorded-answer-live"


class RecordedAnswer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="recorded-answer-")
        self.addCleanup(self.tmp.cleanup)
        self.mission = Path(self.tmp.name) / "mission"
        self.mission.mkdir()

    # --- the rig ----------------------------------------------------------
    def write(self, pending, answers, state=None):
        (self.mission / "pending.json").write_text(
            json.dumps(pending, indent=2) + "\n")
        (self.mission / "answers.json").write_text(
            json.dumps(answers, indent=2) + "\n")
        (self.mission / "state.json").write_text(
            json.dumps(state or {}, indent=2) + "\n")

    def match(self):
        return subprocess.run(
            ["python3", str(MATCHER), str(self.mission)],
            capture_output=True, text=True, timeout=30,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))

    def matched(self):
        result = self.match()
        self.assertEqual(result.returncode, 0,
                         f"expected a match; stderr={result.stderr!r}")
        return json.loads(result.stdout)

    def refused(self, because):
        result = self.match()
        self.assertEqual(result.returncode, 1,
                         f"expected a refusal ({because}); stdout={result.stdout!r}")
        return result.stderr.strip()

    def live(self):
        """The real captured pair, loaded fresh so a case can mutate its copy."""
        return (json.loads((LIVE / "pending.json").read_text()),
                json.loads((LIVE / "answers.json").read_text()))

    def gate(self, questions, stage="implement", ticket=None):
        """A synthetic gate plus one answer recorded against the SAME lines."""
        pending = {"stage": stage, "questions": list(questions)}
        if ticket is not None:
            pending["ticketId"] = ticket
        record = {"stage": stage, "answeredAt": "2026-12-28T06:22:26Z",
                  "answer": "Proceed.", "questions": list(questions)}
        if ticket is not None:
            record["ticketId"] = ticket
        return pending, {"answers": [record]}

    # --- 1. THE LIVE PAIR -------------------------------------------------
    def test_the_real_captured_gate_and_answer_now_match(self):
        pending, answers = self.live()
        self.assertEqual(
            [i for i, (a, b) in enumerate(
                zip(pending["questions"], answers["answers"][-1]["questions"]))
             if a != b], [19, 22],
            "the fixture must still differ ONLY in its two timing lines")
        self.write(pending, answers)
        got = self.matched()
        self.assertEqual(got["answeredBy"], "ECH d3")
        self.assertIn("minesweeper-spec.md is the product spec document",
                      got["answer"])

    def test_the_live_pair_matches_the_most_recent_record_not_the_first(self):
        pending, answers = self.live()
        self.write(pending, answers)
        self.assertEqual(self.matched()["answeredAt"], "2026-12-28T06:22:26Z")

    def test_matching_normalises_nothing_on_disk(self):
        pending, answers = self.live()
        self.write(pending, answers)
        before = ((self.mission / "pending.json").read_bytes(),
                  (self.mission / "answers.json").read_bytes())
        self.matched()
        self.assertEqual(((self.mission / "pending.json").read_bytes(),
                          (self.mission / "answers.json").read_bytes()), before,
                         "the records are the audit trail; they stay verbatim")
        self.assertIn("duration_ms 177.76625",
                      (self.mission / "pending.json").read_text())
        self.assertIn("duration_ms 179.604375",
                      (self.mission / "answers.json").read_text())

    def test_the_fingerprint_is_still_computed_over_the_raw_records(self):
        """A timing change must still change the fingerprint: it is not normalised."""
        pending, answers = self.live()
        self.write(pending, answers)
        first = self.matched()["fingerprint"]
        pending["questions"][19] = "ℹ duration_ms 999.5"
        self.write(pending, answers)
        self.assertNotEqual(self.matched()["fingerprint"], first)

    # --- 2. CONTROLS: what must STILL be refused --------------------------
    def test_control_a_differing_failing_test_list_still_fails_to_match(self):
        pending, answers = self.live()
        for record in answers["answers"]:
            self.assertIn("minesweeper-spec.md:1:1", record["questions"][21])
            record["questions"][21] = "test at docs/spec/other-spec.md:1:1"
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("a different failing test was answered"))

    def test_control_b_differing_pass_fail_counts_still_fail_to_match(self):
        pending, answers = self.live()
        for record in answers["answers"]:
            self.assertEqual(record["questions"][14], "ℹ pass 87")
            record["questions"][14] = "ℹ pass 86"
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("the counts differ"))

    def test_control_b2_a_differing_fail_count_still_fails_to_match(self):
        pending, answers = self.live()
        for record in answers["answers"]:
            self.assertEqual(record["questions"][15], "ℹ fail 1")
            record["questions"][15] = "ℹ fail 2"
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("the fail count differs"))

    def test_control_c_a_differing_stage_still_fails_to_match(self):
        pending, answers = self.live()
        for record in answers["answers"]:
            record["stage"] = "validate"
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("the answer was given at another stage"))

    def test_control_d_a_differing_ticket_id_still_fails_to_match(self):
        pending, answers = self.live()
        pending["ticketId"] = "t-004"
        for record in answers["answers"]:
            record["ticketId"] = "t-003"
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("the answer was given for another ticket"))

    def test_control_e_a_different_array_length_still_fails_to_match(self):
        pending, answers = self.live()
        for record in answers["answers"]:
            record["questions"] = record["questions"][:-1]
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("a question was dropped"))

    def test_control_e2_a_longer_array_still_fails_to_match(self):
        pending, answers = self.live()
        for record in answers["answers"]:
            record["questions"] = record["questions"] + ["ℹ todo 0"]
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("a question was added"))

    def test_control_f_reordered_questions_still_fail_to_match(self):
        """Positional: line i must match line i. Nothing is sorted or set-compared."""
        pending, answers = self.live()
        for record in answers["answers"]:
            lines = record["questions"]
            lines[14], lines[15] = lines[15], lines[14]
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("the same lines in another order"))

    def test_control_g_an_already_consumed_answer_still_raises(self):
        """On a gate whose lines are byte-identical — so it is green BOTH sides."""
        pending, answers = self.gate(("ℹ pass 87", "ℹ fail 1"))
        self.write(pending, answers)
        fingerprint = self.matched()["fingerprint"]
        self.write(pending, answers, {"consumedAnswer": fingerprint})
        self.assertIn("already consumed",
                      self.refused("the fingerprint is on record as consumed"))

    def test_control_g2_the_live_pair_consumed_answer_still_raises(self):
        """And on the live pair, which only reaches this path after the cure."""
        pending, answers = self.live()
        self.write(pending, answers)
        fingerprint = self.matched()["fingerprint"]
        self.write(pending, answers, {"consumedAnswer": fingerprint})
        self.assertIn("already consumed",
                      self.refused("the fingerprint is on record as consumed"))

    # --- 3. THE BUDGET HAZARD --------------------------------------------
    # If a question's NUMBER IS THE QUESTION, placeholding it would let an
    # answer about a 45s run clear a 90s run. MEASURED over this repo: no gate
    # question compares a timing against a budget today — of the 17 lines in
    # skills/ and tests/ that the normaliser's two patterns touch, zero carry
    # budget or threshold wording. These three controls hold the line anyway, so
    # the day a budget verdict IS rendered into a gate question the suite is
    # already standing there. Control (a) is LOAD-BEARING: delete the
    # `_BUDGET_WORD` guard from the matcher and it is the one case that reds.
    def test_budget_control_a_differing_budget_verdict_in_a_timing_token(self):
        """The dangerous shape: a budget verdict ending in a (<n>ms) token."""
        over = ("✖ fast suite exceeded the 30s budget (45200ms)",
                "  'suite too slow'")
        under = ("✖ fast suite exceeded the 30s budget (90400ms)",
                 "  'suite too slow'")
        pending, answers = self.gate(over)
        answers["answers"][0]["questions"] = list(under)
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("45200ms and 90400ms are different verdicts"))

    def test_budget_control_b_differing_budget_verdict_in_prose(self):
        pending, answers = self.gate(
            ("Fast suite budget: under 30 seconds.",
             "MEASURED 45.2s — OVER BUDGET. Ship anyway?"))
        answers["answers"][0]["questions"] = [
            "Fast suite budget: under 30 seconds.",
            "MEASURED 90.4s — OVER BUDGET. Ship anyway?"]
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("45.2s and 90.4s are different verdicts"))

    def test_budget_control_c_an_identical_budget_verdict_does_match(self):
        """The must-NOT-fire half: the budget guard refuses NOTHING by itself."""
        pending, answers = self.gate(
            ("Fast suite budget: under 30 seconds.",
             "MEASURED 45.2s — OVER BUDGET. Ship anyway?"))
        self.write(pending, answers)
        self.assertEqual(self.matched()["answer"], "Proceed.")

    # --- 4. THE NORMALISER'S OWN EDGES ------------------------------------
    def test_only_the_timing_number_is_placeheld(self):
        """A pure-timing difference matches, in both token shapes at once."""
        pending, answers = self.gate(
            ("ℹ duration_ms 180.673375",
             "✖ /repo/test/a.test.js (67.427416ms)"))
        answers["answers"][0]["questions"] = [
            "ℹ duration_ms 1.0", "✖ /repo/test/a.test.js (2ms)"]
        self.write(pending, answers)
        self.assertEqual(self.matched()["answer"], "Proceed.")

    def test_control_h_a_changed_path_behind_the_same_timing_still_fails(self):
        """The must-not-fire half of the case above — green on BOTH sides."""
        pending, answers = self.gate(
            ("ℹ duration_ms 180.673375",
             "✖ /repo/test/a.test.js (67.427416ms)"))
        answers["answers"][0]["questions"] = [
            "ℹ duration_ms 1.0", "✖ /repo/test/b.test.js (2ms)"]
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("the FILE changed, not just its timing"))

    def test_a_mid_line_ms_token_is_not_placeheld(self):
        """Only a TRAILING (<n>ms) is reporter noise; mid-line text is content."""
        pending, answers = self.gate(
            ("the retry window (150ms) was too short for the runner",))
        answers["answers"][0]["questions"] = [
            "the retry window (900ms) was too short for the runner"]
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("a mid-line (<n>ms) is part of the question"))

    def test_a_blank_answer_is_still_no_answer(self):
        pending, answers = self.gate(("ℹ duration_ms 1.0",))
        answers["answers"][0]["answer"] = "   "
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("the recorded answer is blank"))

    def test_a_gate_with_no_questions_matches_nothing(self):
        pending, answers = self.gate(("ℹ duration_ms 1.0",))
        pending["questions"] = []
        self.write(pending, answers)
        self.assertIn("no recorded answer matches",
                      self.refused("there is no question to answer"))

    def test_a_legacy_single_slot_answers_file_still_matches(self):
        """answers.json without an `answers` list is the pre-S180 shape."""
        pending, answers = self.gate(("ℹ duration_ms 180.673375",))
        single = copy.deepcopy(answers["answers"][0])
        single["questions"] = ["ℹ duration_ms 177.76625"]
        self.write(pending, single)
        self.assertEqual(self.matched()["answer"], "Proceed.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
