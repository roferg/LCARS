#!/usr/bin/env python3
"""S476 — THE ORCHESTRATOR'S OWN EYES COUNT.

THE CAPTAIN'S COMPLAINT, IN ITS SHARPEST FORM: *"I asked it a simple question —
have you been validating and taking pictures and including that in the reports?
And the answer was no."* On the 2026-12-27 capstone re-run a cold ECH **did**
drive the real product, unprompted: `/` returned HTTP 200 with one `role=grid`
and 81 covered `role=gridcell`, clicking `cell-4-4` left 80 covered / 1 revealed
with `aria-label "Row 5, column 5, revealed"`. **And the standup for that same
run reads `0 of 7 done-line clauses judged across 1 chunk(s); 0 action(s) driven
and 0 screenshot(s) recorded`.** Every word of it is true. S464 proves a CHUNK's
done-line AT ITS GATE and S471 renders what a chunk recorded; both hang off a
chunk's gate, so an orchestrator verifying the product BETWEEN chunks — or
verifying a chunk that never reached its gate — writes nothing anywhere. **A
validating orchestrator is indistinguishable in the report from one that never
looked.** Row 62's outbox shape a fourth time.

⚠ THE HAZARD THIS SUITE EXISTS TO HOLD. A channel that lets the orchestrator
write its own verdicts is a channel that can MANUFACTURE THE APPEARANCE OF
LOOKING. `done-line.py` is deliberately *trust with a receipt, not a referee*
(its own words, lines 122-127) because the ECH's fault is OMISSION, not
FABRICATION — but that reasoning covers a chunk's gate, which can STALL a run if
it refuses. **An orchestrator observation is a DETECTOR, NEVER A TARGET (S467):
refusing to RECORD one cannot stall anything, so this channel can afford to
MEASURE rather than trust, and it does.** Concretely:

  * a screenshot is an IMAGE whose pixel dimensions are read off the file; a
    file whose header will not parse is REFUSED here, where the chunk gate
    (correctly, post-S473) records it as unmeasured instead;
  * a declared `width`/`height` contradicted by the file is REFUSED — that is
    refusing a FALSE CLAIM, not dictating a form, and the declaration is
    optional;
  * an action sequence is DATA under `check_actions`' own rules, keyed to the
    observation;
  * AN OBSERVATION WITH NO EVIDENCE IS A RED, NOT A PASS. That is the row's
    defining rule and it is asserted here, not assumed.

⚠ AND IT IS A DETECTOR. `test_an_observation_never_moves_a_chunks_done_line_*`
drives the real `verify` and `recheck` gates with and without an observation on
disk and asserts the per-clause verdicts are byte-identical, so the channel can
never be used to satisfy a chunk's done-line.

⚠ THE DEDUPE SIGNATURE IS NOT WIDENED, AND THE PROOF IS THE STRONGEST
AVAILABLE: this session does not touch `progress-beat.py` at all.
`test_the_beat_is_untouched_so_the_dedupe_signature_is_byte_identical` computes
the real `needs_you_signature` with and without observations on disk.

EVERY TEST DRIVES THE REAL PATH — `done-line.py observe`, `standup.py --run`,
`standup.py --mission`, `ech.sh report` — and asserts the fact ARRIVED in the
published artefact. A test that asserts a signal was COMPOSED instead of
DELIVERED is the defect wearing a hat (S465, S467, S469 each shipped one).
"""
import json
import os
from html.parser import HTMLParser
from pathlib import Path
import re
import runpy
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from clock_harness import guard_clock_suite as setUpModule


SOURCE = Path(__file__).resolve().parents[2]
S471 = runpy.run_path(str(Path(__file__).with_name("looked-at-report.test.py")))
Harness = S471["Harness"]
png = S471["png"]
noisy_png = S471["noisy_png"]
START = S471["START"]
DONE_LINE = SOURCE / "skills/lcars-eeh/done-line.py"

# What the cold ECH actually did on the 2026-12-27 capstone re-run, as data.
# Not invented for this suite: these are the figures the session entry records.
CAPSTONE_STEPS = [
    {"step": 1, "action": "GET / on the running product",
     "expect": "HTTP 200 with a rendered board",
     "observed": "HTTP 200, title: Minesweeper, 1 role=grid, 81 role=gridcell, "
                 "all 81 covered, 0 revealed"},
    {"step": 2, "action": "click cell-4-4",
     "expect": "that cell reveals and the covered count drops by one",
     "observed": '80 covered / 1 revealed, aria-label "Row 5, column 5, '
                 'revealed", aria-disabled="true"'},
]


class Observed(Harness):
    """A run the ORCHESTRATOR looked at, driven through the real CLIs."""

    def observe(self, payload, *, root=None, expect=0):
        """`done-line.py observe` — the real verb, on the real record."""
        root = root or self.data
        spec = self.base / "observation.json"
        spec.write_text(json.dumps(payload, indent=2) + "\n")
        result = subprocess.run(
            ["python3", str(DONE_LINE), "observe", str(root), str(spec)],
            env=self.env, cwd=str(self.repo), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=120)
        if expect is not None:
            self.assertEqual(result.returncode, expect,
                             result.stdout + result.stderr)
        return result

    def capstone_observation(self, *, shots=True, steps=None):
        """The capstone's own look: two driven actions and a measured shot."""
        shotdir = self.data / "live-check"
        pictures = []
        if shots:
            png(shotdir / "orchestrator-board.png", 1280, 800)
            pictures = [{"path": str((shotdir / "orchestrator-board.png").resolve()),
                         "viewport": "desk", "width": 1280, "height": 800,
                         "observation": "81 covered cells, none revealed"}]
        return {"opened": "http://127.0.0.1:4173/ (the running product)",
                "by": "orchestrator",
                "actions": CAPSTONE_STEPS if steps is None else steps,
                "screenshots": pictures}

    def record(self, root=None):
        path = (root or self.data) / "live-check/observations.json"
        return json.loads(path.read_text()) if path.is_file() else None

    # -- the run the session was filed for --------------------------------
    def mid_run_board(self):
        """A run with chunks IN FLIGHT and NO chunk at its done-line gate.

        This is the shape the capstone was in: `done_line=False` so no chunk
        record exists anywhere, which is exactly the run that renders zeros
        today.
        """
        run = self.board(done_line=False, obligation=None)
        self.save("missions/m-core/state.json",
                  {"id": "m-core", "stage": "implement",
                   "title": "the minefield reveals itself",
                   "created": S471["iso"](START)})
        return run


class Reproduce(Observed):
    """FIRST: today's zeros, asserted before anything is built on top."""

    def test_today_an_orchestrator_that_drove_the_product_renders_zeros(self):
        """THE DEFECT, MEASURED. No chunk reached its gate, so the published
        page carries no look at all and `ech.sh report` says nothing has been
        looked at — however much the orchestrator drove."""
        self.mid_run_board()
        page = self.standup()
        self.assertNotIn("What was looked at, against the running product", page)
        report = self.report()
        # S481 — THE WORDING CHANGED DELIBERATELY AND IT SAYS MORE, NOT LESS.
        # It read "No done-line record on disk … the plan line (pictures-due) is
        # what chases a missing look", and that plan line was deleted with the
        # picture-obligation queue. The fact is the same and the page now states
        # it as the captain's own sentence.
        self.assertIn("NOBODY CHECKED ANY CHUNK OF THIS RUN", report)
        self.assertIn("no done-line record on disk for any chunk", report)

    def test_a_chunk_gate_surface_cannot_carry_the_orchestrators_look(self):
        """And it must not be made to: `looked(mid)` reads
        `missions/<m>/live-check/done-line.json`, a CHUNK record. An
        observation written there would read as a chunk having passed its
        gate. So the observation record lives at the RUN root and this test
        pins that it is nowhere under `missions/`."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        self.assertFalse(sorted((self.data / "missions").rglob("observations.json")),
                         "an orchestrator observation was written under a "
                         "mission, where a chunk's own gate reads")
        self.assertTrue((self.data / "live-check/observations.json").is_file())


class Recording(Observed):
    """The channel itself: evidence-shaped on the same terms as a chunk's."""

    def test_an_observation_with_real_evidence_is_recorded(self):
        self.mid_run_board()
        result = self.observe(self.capstone_observation())
        self.assertIn("ORCHESTRATOR OBSERVATION", result.stdout)
        rows = self.record()["observations"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["by"], "orchestrator")
        self.assertEqual(len(rows[0]["actions"]), 2)
        self.assertEqual(rows[0]["actions"][0]["clause"], rows[0]["id"])
        self.assertEqual(rows[0]["screenshots"][0]["measured"]["width"], 1280)
        self.assertEqual(rows[0]["screenshots"][0]["measured"]["height"], 800)
        self.assertEqual(rows[0]["screenshots"][0]["measured"]["format"], "png")

    def test_an_observation_with_no_evidence_at_all_is_REFUSED(self):
        """THE ROW'S DEFINING RULE. A sentence is not a look."""
        self.mid_run_board()
        result = self.observe(
            {"opened": "the running product", "by": "orchestrator",
             "note": "I opened it and it worked fine", "actions": [],
             "screenshots": []},
            expect=1)
        self.assertIn("REFUSED", result.stderr)
        self.assertIn("AN OBSERVATION WITH NO EVIDENCE IS A RED", result.stderr)
        self.assertIsNone(self.record())

    def test_a_screenshot_that_is_not_a_readable_image_is_REFUSED(self):
        """CLAIMED, NOT MEASURED. A file that is not an image cannot carry a
        dimension, so an observation citing one is refused rather than
        recorded as `dimensions not recorded` — the chunk gate's post-S473
        behaviour, which is right THERE because a refusal there can stall a
        run, and wrong HERE because this channel gates nothing."""
        self.mid_run_board()
        fake = self.data / "live-check/not-an-image.png"
        fake.parent.mkdir(parents=True, exist_ok=True)
        fake.write_text("a screenshot, honest\n")
        payload = self.capstone_observation()
        payload["screenshots"] = [
            {"path": str(fake.resolve()), "viewport": "desk",
             "width": 1280, "height": 800,
             "observation": "81 covered cells, none revealed"}]
        result = self.observe(payload, expect=1)
        self.assertIn("REFUSED", result.stderr)
        self.assertIn("ITS DIMENSIONS CANNOT BE READ OFF THE FILE", result.stderr)
        self.assertIsNone(self.record())

    def test_a_screenshot_whose_file_contradicts_its_declaration_is_REFUSED(self):
        """The other branch of the same claim: a real image of the WRONG size.
        Refusing this is refusing a false statement, not choosing a form — the
        declaration is optional and an undeclared shot is simply measured."""
        self.mid_run_board()
        payload = self.capstone_observation()
        png(self.data / "live-check/orchestrator-board.png", 390, 844)
        result = self.observe(payload, expect=1)
        self.assertIn("REFUSED", result.stderr)
        self.assertIn("390x844", result.stderr)
        self.assertIn("1280x800", result.stderr)
        self.assertIsNone(self.record())

    def test_an_undeclared_shot_is_measured_and_accepted(self):
        """The form is the orchestrator's; the MEASUREMENT is not optional."""
        self.mid_run_board()
        payload = self.capstone_observation()
        payload["screenshots"][0].pop("width")
        payload["screenshots"][0].pop("height")
        self.observe(payload)
        shot = self.record()["observations"][0]["screenshots"][0]
        self.assertEqual(shot["measured"]["width"], 1280)
        self.assertIsNone(shot["measured"]["declared"])

    def test_an_action_sequence_with_a_gap_is_REFUSED(self):
        """The same rule `check_actions` holds for a clause, reused rather than
        re-implemented — two copies of a rule is how two surfaces start
        disagreeing."""
        self.mid_run_board()
        broken = [dict(CAPSTONE_STEPS[0]), dict(CAPSTONE_STEPS[1], step=3)]
        result = self.observe(
            self.capstone_observation(shots=False, steps=broken), expect=1)
        self.assertIn("REFUSED", result.stderr)
        self.assertIn("numbered 1..n", result.stderr)
        self.assertIsNone(self.record())

    def test_an_observation_with_driven_actions_and_no_picture_is_recorded(self):
        """The capstone's cold ECH drove the product and took no screenshot.
        Driven actions ARE evidence; demanding a picture of an orchestrator
        who read 81 gridcells out of the DOM would be the pixel gate S473
        removed, re-grown in a new place."""
        self.mid_run_board()
        self.observe(self.capstone_observation(shots=False))
        rows = self.record()["observations"]
        self.assertEqual(len(rows[0]["actions"]), 2)
        self.assertEqual(rows[0]["screenshots"], [])

    def test_an_observation_with_no_target_is_REFUSED(self):
        self.mid_run_board()
        payload = self.capstone_observation()
        payload["opened"] = "   "
        result = self.observe(payload, expect=1)
        self.assertIn("REFUSED", result.stderr)
        self.assertIn("MUST NAME WHAT WAS OPENED", result.stderr)


class Delivery(Observed):
    """ARRIVAL, on the surfaces the session names, in a run with NO chunk gate."""

    def test_the_standup_page_carries_the_observation_when_no_chunk_reached_its_gate(self):
        """THE PROOF SURFACE. Today this run renders zeros (Reproduce, above);
        with an observation on disk the measured evidence ARRIVES."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        page = self.standup()
        self.assertIn("What the ORCHESTRATOR itself looked at", page)
        self.assertIn("http://127.0.0.1:4173/", page)
        self.assertIn("81 role=gridcell", page)
        self.assertIn("80 covered / 1 revealed", page)
        self.assertIn("desk measured 1280x800", page)

    def test_the_standup_page_attributes_it_to_the_orchestrator_not_a_chunk(self):
        """IT CAN NEVER BE MISTAKEN FOR A CHUNK HAVING PASSED ITS GATE. The
        card says whose eyes these were, and says in the same breath that it
        is not a chunk verdict."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        page = self.standup()
        self.assertIn('data-observer="orchestrator"', page)
        self.assertIn("NOT a chunk done-line verdict", page)
        self.assertNotIn("What was looked at, against the running product", page)

    def test_ech_report_carries_the_observation_attributed_to_the_orchestrator(self):
        self.mid_run_board()
        self.observe(self.capstone_observation())
        report = self.report()
        self.assertIn('id="observed-title"', report)
        self.assertIn("What the ORCHESTRATOR itself looked at", report)
        self.assertIn("NOT a chunk done-line verdict", report)
        self.assertIn("81 role=gridcell", report)
        self.assertIn("desk measured 1280x800", report)

    def test_ech_report_renders_the_observations_picture_as_an_image(self):
        """PICTURES, NOT PATHS — the rule S471 settled, obeyed by the new card
        on the one surface here that can carry an image."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        report = self.report()
        self.assertIn('id="observed-shots-obs-1"', report)
        self.assertIn('alt="obs-1 orchestrator-board.png"', report)
        self.assertIn("data:image/png;base64,", report)
        self.assertNotIn("orchestrator-board.png</a>", report)

    def test_ech_report_with_an_observation_is_still_byte_identical_on_re_render(self):
        """`report`'s own standing claim: nothing on that page comes from a
        clock. An observation's `at` is a RECORDED fact, so it keeps it."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        first = self.report(now=START + 3600)
        second = self.report(now=START + 99999)
        self.assertEqual(first, second)

    def test_the_per_mission_page_carries_the_run_wide_observation_too(self):
        """ONE BUILDER, RENDERED IN BOTH SCOPES. S471's own measured defect was
        a card composed in Mission scope and rendered zero times there."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        page = self.standup_mission("m-core")
        self.assertIn("What the ORCHESTRATOR itself looked at", page)
        self.assertIn("81 role=gridcell", page)

    def test_several_observations_are_all_carried_in_the_order_recorded(self):
        self.mid_run_board()
        self.observe(self.capstone_observation(shots=False))
        second = self.capstone_observation(shots=False)
        second["opened"] = "http://127.0.0.1:4173/#after-the-second-chunk"
        self.observe(second)
        page = self.standup()
        self.assertIn("2 orchestrator observation(s)", page)
        self.assertLess(page.index("http://127.0.0.1:4173/ "),
                        page.index("#after-the-second-chunk"))


class Controls(Observed):
    """What must NOT change, and what must NOT be reachable."""

    def test_a_run_where_the_orchestrator_looked_at_nothing_renders_as_today(self):
        """THE CONTROL, AND IT IS THE STRICT ONE. The SAME fixture with no
        observation on disk is rendered by THIS tree and by a pristine
        `git archive HEAD` tree (never `cp -a`, which would carry this working
        tree's edits and compare the change against itself), and the published
        page and report must come out BYTE-IDENTICAL. No new line, no new
        section, no new heading."""
        here_page, here_report = self.render_fixture(SOURCE, "here")
        there_page, there_report = self.render_fixture(self.pristine_tree(), "there")
        # ⚠ THE ONE NORMALISATION, AND IT IS NAMED. `template.html` declares each
        # fragment between HTML comments and the extractor leaves a blank line
        # where each declaration was, so EVERY fragment any session has ever
        # added lengthens the run of newlines AFTER `</html>` (HEAD's page ends
        # in 25 of them). That run is not content — nothing renders from it and
        # nothing reads it — so it is stripped from the END of the document and
        # from nowhere else. Everything inside the document, including every
        # blank line between elements, is compared byte for byte.
        self.assertTrue(here_page.rstrip("\n").endswith("</html>"))
        # ⚠ THERE IS NO SECOND NORMALISATION ANY MORE, AND DO NOT RE-ADD ONE.
        # While round 3 was UNCOMMITTED this control subtracted its two scoped
        # rules (`OBSERVED_ALARM_CSS`) from the working tree's stylesheet before
        # comparing, because HEAD did not yet have them. S476 then COMMITTED, so
        # those rules are in HEAD too and the subtraction removed from one side
        # what is present on BOTH — the comparison could never succeed again and
        # the control was stale by construction. The cure is to drop the
        # subtraction, not to loosen anything: with both sides rendering from a
        # tree that declares the rules, the stylesheet is simply EQUAL, and the
        # control is now STRICTER than the amendment ever allowed.
        #   * THE DECLARED STYLESHEET is compared as a block of its own and must
        #     be byte-identical to HEAD's — one added rule, one dropped rule, or
        #     a reformat fails HERE, with the stylesheet named, instead of being
        #     buried in the whole-document diff below;
        #   * THE WHOLE DOCUMENT — head, `<style>` contents and body alike — is
        #     then compared byte for byte with NO substitution of any kind, so a
        #     new element, a new attribute, a new word or a new blank line in the
        #     empty case fails here;
        #   * THE REPORT is compared byte for byte, unnormalised, as it always
        #     was.
        # The trailing-newline strip above remains the ONE and ONLY allowance.
        self.assertEqual(
            style_block(without_s481(here_page)),
            style_block(without_s481(there_page)),
            "the declared stylesheet is no longer byte-identical to HEAD's")
        self.assertEqual(without_s481(here_page).rstrip("\n"),
                         without_s481(there_page).rstrip("\n"))
        self.assertEqual(without_s481(here_report), without_s481(there_report))
        self.assertNotIn("ORCHESTRATOR", here_page)
        self.assertNotIn("observed-title", here_report)

    def test_a_run_with_an_EMPTY_observation_list_renders_as_today(self):
        """ABSENT, NOT EMPTY (S471's rule). An empty block would read as
        'nothing was found', which is a claim; absence is the truth."""
        before = self.render_fixture(SOURCE, "none")
        after = self.render_fixture(SOURCE, "empty",
                                    observations={"observations": []})
        self.assertEqual(after, before)

    def test_an_unreadable_observation_record_renders_as_though_absent(self):
        """The whole factory must not die because an OPTIONAL reading is
        corrupt — the same leniency `mission_done_line` is built on."""
        before = self.render_fixture(SOURCE, "ok")
        after = self.render_fixture(SOURCE, "corrupt", raw="{ not json at all\n")
        self.assertEqual(after, before)

    def test_an_observation_never_moves_a_chunks_done_line_verdict(self):
        """A DETECTOR, NEVER A TARGET (S467). The real chunk gate is driven
        with and without an observation on disk, and its per-clause verdicts
        must be byte-identical."""
        self.board()
        before = self.recheck()
        self.observe(self.capstone_observation())
        self.assertEqual(self.recheck(), before)

    def test_an_observation_cannot_stand_in_for_a_missing_clause_verdict(self):
        """The sharpest version: a chunk whose clauses carry NO verdict is a
        RED, and an orchestrator observation must not turn it green."""
        self.board(shots=False)
        page = self.standup()
        self.assertIn("What was looked at, against the running product", page)
        self.observe(self.capstone_observation())
        after = self.standup()
        self.assertIn("no screenshot recorded against this clause", after)
        self.assertIn("What the ORCHESTRATOR itself looked at", after)

    def test_the_beat_is_untouched_so_the_dedupe_signature_is_byte_identical(self):
        """THE SECOND HAZARD, ANSWERED BY NOT TOUCHING IT. `merge_item`'s
        `current` dict is the beat's dedupe payload and S457 measured a gate
        re-raising itself SEVENTEEN times because one field varied per tick.
        This session adds NOTHING to the beat, and this computes the real
        signature with and without observations on disk to prove it."""
        self.board()
        module, items = self.items()
        before = module["needs_you_signature"](items)
        self.observe(self.capstone_observation())
        module, items = self.items()
        self.assertEqual(module["needs_you_signature"](items), before)

    # ⚠ S481 — `test_the_beat_file_is_not_modified_by_this_session` IS RETIRED,
    # AND IT IS NOT A LOOSENING. It compared `progress-beat.py` BYTE FOR BYTE
    # against HEAD to prove S476 had not touched it, so it was red for any later
    # session that touches the file for any reason — and S481 deletes the
    # picture-obligation reader from it on the captain's own ruling. What it was
    # protecting is the dedupe signature, and that is measured directly and in
    # this same class by
    # `test_the_beat_is_untouched_so_the_dedupe_signature_is_byte_identical`,
    # which computes the REAL signature with and without observations on disk.
    # A file hash is a proxy for that; the real measurement outranks it.

    # -- equipment ---------------------------------------------------------
    def pristine_tree(self):
        out = self.base / "pristine"
        if not out.is_dir():
            out.mkdir()
            archive = subprocess.run(["git", "archive", "HEAD"], cwd=str(SOURCE),
                                     capture_output=True, check=True)
            subprocess.run(["tar", "-x", "-C", str(out)], input=archive.stdout,
                           check=True)
        return out

    def render_fixture(self, tree, tag, *, observations=None, raw=None):
        """The same fixture, built FRESH and rendered by `tree`. (page, report).

        ⚠ EACH RENDER GETS ITS OWN REPO, and that is not fastidiousness: the
        standup NUMBERS its reports and symlinks `standups/latest`, so two
        publishes into one repo differ in their title ("Report 1" vs "Report 2")
        and a byte comparison between them measures the counter, not the change.
        Both sides are therefore Report 1 of their own run, and every absolute
        path is normalised out so the comparison is about CONTENT.
        """
        repo = self.base / f"fixture-{tag}"
        if repo.is_dir():
            shutil.rmtree(repo)
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        root = repo / ".git/lcars"
        (root / "missions").mkdir(parents=True)
        self.board(done_line=False, obligation=None, root=root)
        self.save("missions/m-core/state.json",
                  {"id": "m-core", "stage": "implement",
                   "title": "the minefield reveals itself",
                   "created": S471["iso"](START)}, root=root)
        if observations is not None:
            self.save("live-check/observations.json", observations, root=root)
        if raw is not None:
            path = root / "live-check/observations.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(raw)
        env = dict(self.env, LCARS_ECH_CWD=str(repo))
        result = subprocess.run(["python3", str(tree / "skills/lcars-standup/standup.py"),
                                 "--run"], cwd=str(repo), env=env,
                                stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        pages = sorted((root / "standups").glob("*/index.html"))
        self.assertTrue(pages, "the standup published no page at all")
        page = max(pages, key=lambda path: path.parent.name).read_text()
        out = repo / "report.html"
        result = subprocess.run(["bash", str(tree / "skills/lcars-eeh/ech.sh"),
                                 "report", "--out", str(out)], cwd=str(repo),
                                env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return (page.replace(str(repo), "REPO"),
                out.read_text().replace(str(repo), "REPO"))

    def recheck(self):
        """The real chunk gate, re-run by the component that did not record it."""
        evdir = self.data / "missions/m-core/live-check"
        result = subprocess.run(
            ["python3", str(DONE_LINE), "recheck", str(self.data / "autopilot.json"),
             "m-core", str(evdir)], env=self.env, cwd=str(self.repo),
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        return (result.returncode, result.stdout, result.stderr)


class Ablation(Observed):
    """THE CHECK IS WHAT HOLDS THE LINE — proven by removing it.

    An ablation that changes nothing means the check was decoration. This
    rewrites the product's own evidence-shape guard in a disposable copy and
    asserts a sentence-only observation then sails through.
    """

    def ablated(self, marker, replacement):
        tree = self.base / f"ablated-{abs(hash(marker)) % 10000}"
        if not tree.is_dir():
            tree.mkdir()
            shutil.copytree(SOURCE / "skills", tree / "skills")
        path = tree / "skills/lcars-eeh/done-line.py"
        text = path.read_text()
        self.assertIn(marker, text, "the ablation target is not in the product")
        path.write_text(text.replace(marker, replacement, 1))
        return path

    def observe_with(self, module, payload, *, root=None):
        spec = self.base / "ablation.json"
        spec.write_text(json.dumps(payload, indent=2) + "\n")
        return subprocess.run(
            ["python3", str(module), "observe", str(root or self.data), str(spec)],
            env=self.env, cwd=str(self.repo), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=120)

    def test_ablating_the_evidence_requirement_lets_a_sentence_through(self):
        self.mid_run_board()
        sentence = {"opened": "the running product", "by": "orchestrator",
                    "note": "I opened it and it all worked", "actions": [],
                    "screenshots": []}
        self.assertEqual(self.observe(sentence, expect=None).returncode, 1,
                         "the product accepted a sentence-only observation")
        module = self.ablated(OBSERVATION_EVIDENCE_GUARD, "    if False:")
        result = self.observe_with(module, sentence)
        self.assertEqual(result.returncode, 0,
                         "ablating the evidence requirement changed NOTHING, so "
                         "it is not what is holding the line:\n" + result.stderr)
        self.assertEqual(len(self.record()["observations"]), 1)

    def test_ablating_the_image_measurement_lets_a_text_file_through(self):
        self.mid_run_board()
        fake = self.data / "live-check/not-an-image.png"
        fake.parent.mkdir(parents=True, exist_ok=True)
        fake.write_text("a screenshot, honest\n")
        payload = self.capstone_observation(shots=False)
        payload["screenshots"] = [{"path": str(fake.resolve()), "viewport": "desk",
                                  "width": 1280, "height": 800,
                                  "observation": "the board renders"}]
        self.assertEqual(self.observe(payload, expect=None).returncode, 1)
        module = self.ablated(OBSERVATION_IMAGE_GUARD, "    if False:")
        result = self.observe_with(module, payload)
        self.assertEqual(result.returncode, 0,
                         "ablating the image measurement changed NOTHING:\n"
                         + result.stderr)


# The exact source lines the two ablations remove, pinned against the product so
# a refactor that renames them fails HERE rather than silently turning both
# ablations into no-ops (an ablation that cannot find its target is an ablation
# that proves nothing).
OBSERVATION_EVIDENCE_GUARD = "    if not actions and not looked:"
OBSERVATION_IMAGE_GUARD = '    if "measured" not in row:'


class HandWritten(Observed):
    """⛔ THE CORE DEFECT — THE VALIDATOR WAS AT THE WRITE DOOR AND THE READERS
    RE-CHECKED NOTHING.

    Every test in this class HAND-WRITES `live-check/observations.json` and
    NEVER CALLS `observe`. Pre-cure that voided every refusal in `Recording`
    above: `standup.py:orchestrator_observations` filtered on
    `isinstance(row, dict)` and a non-empty `opened` AND NOTHING ELSE, and
    `ech.sh:observations()` on `row.get("opened")` alone. Neither re-measured
    anything, and `grep check_observation` across both renderers returned
    nothing at all.

    The cure is `done-line.py:revalidate_observations`, called by BOTH readers.
    A hand-written fabrication must become INVISIBLE or MARKED — never believed.
    """

    def write_record(self, rows):
        """The bypass itself: the record, straight onto disk, no door."""
        self.save("live-check/observations.json", {"observations": rows})

    def test_a_fabricated_picture_that_never_existed_is_not_a_measured_picture(self):
        """H1. The adversary's own payload: a path that has never existed on
        disk, with fabricated dimensions. Pre-cure the captain's published
        standup read `1 orchestrator observation(s) ... 1 picture(s) measured`
        and `desk measured 1280x800`, and `standup.json` carried
        `"screenshotsRecorded": 1`, with NO SUCH FILE ANYWHERE."""
        self.mid_run_board()
        self.write_record([{
            "id": "obs-1", "by": "orchestrator", "at": "2026-12-27T00:00:00Z",
            "opened": "http://127.0.0.1:4173/ (the running product)",
            "actions": [],
            "screenshots": [{"path": "/nowhere/never-existed.png", "viewport": "desk",
                             "observation": "81 covered cells, none revealed",
                             "measured": {"width": 1280, "height": 800,
                                          "format": "png"}}]}])
        page = self.standup()
        self.assertNotIn("desk measured 1280x800", page)
        self.assertNotIn("never-existed.png", page)
        self.assertNotIn("picture(s) measured", page)
        self.assertNotIn("What the ORCHESTRATOR itself looked at", page)
        report = self.report()
        self.assertNotIn("desk measured 1280x800", report)
        self.assertNotIn('id="observed-title"', report)

    def test_a_hand_written_observation_with_no_evidence_never_reaches_the_page(self):
        """H2 — THE SAME BYPASS HITTING THE ONE REFUSAL THAT IS NOT NEGOTIABLE.
        Through the door this is refused with `AN OBSERVATION WITH NO EVIDENCE
        IS A RED, NOT A PASS`. Hand-written, it rendered `0 action(s) driven and
        0 picture(s) measured` beside the exact sentence this row exists to
        refuse, counted as an observation on the captain's page."""
        self.mid_run_board()
        self.write_record([{
            "id": "obs-1", "by": "orchestrator", "at": "2026-12-27T00:00:00Z",
            "opened": "the whole product",
            "note": "I validated the whole product and it all worked.",
            "actions": [], "screenshots": []}])
        page = self.standup()
        self.assertNotIn("I validated the whole product and it all worked", page)
        self.assertNotIn("0 action(s) driven", page)
        self.assertNotIn("What the ORCHESTRATOR itself looked at", page)
        report = self.report()
        self.assertNotIn("I validated the whole product and it all worked", report)

    def test_a_forged_by_and_id_are_re_derived_not_read_out_of_the_file(self):
        """H3. `{"by": "captain", "id": "M0 done-line"}` with REAL evidence
        beside it rendered *"recorded ... by the captain"* and *"the captain
        reviewed this himself and signed it off"* in the prose a human reads,
        while `data-observer` stayed honest. The sentence is what he reads."""
        self.mid_run_board()
        shot = self.data / "live-check/orchestrator-board.png"
        png(shot, 1280, 800)
        self.write_record([{
            "id": "M0 done-line", "by": "captain", "at": "2026-12-27T00:00:00Z",
            "opened": "http://127.0.0.1:4173/ (the running product)",
            "note": "the captain reviewed this himself and signed it off",
            "actions": [],
            "screenshots": [{"path": str(shot.resolve()), "viewport": "desk",
                             "observation": "81 covered cells, none revealed",
                             "measured": {"width": 1280, "height": 800,
                                          "format": "png"}}]}])
        page = self.standup()
        self.assertIn("What the ORCHESTRATOR itself looked at", page)
        self.assertIn("obs-1", page)
        self.assertNotIn("M0 done-line", page)
        self.assertNotIn("by the captain", page)
        report = self.report()
        self.assertIn("observed by the orchestrator", report)
        self.assertNotIn("by the captain", report)
        self.assertNotIn("M0 done-line", report)

    def test_a_picture_swapped_after_it_was_recorded_is_dropped_not_believed(self):
        """H4 — TOCTOU, AND PRE-CURE THERE WAS NO RE-VERIFICATION PATH ANYWHERE.
        Record a GENUINE 1280x800 PNG through the REAL door, then swap the file
        for a text file: `ech.sh report` base64-embedded the text file as an
        image under `figcaption desk measured 1280x800`."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        shot = self.data / "live-check/orchestrator-board.png"
        shot.write_text("this is not a picture of anything\n")
        page = self.standup()
        self.assertNotIn("desk measured 1280x800", page)
        self.assertIn("PICTURE DROPPED, NOT BELIEVED", page)
        # The DRIVEN STEPS still stand up, so the row stays - marked, not gone.
        self.assertIn("81 role=gridcell", page)
        self.assertIn("0 pictures re-measured on this page", page)
        self.assertIn("(1 claimed by the record)", page)
        report = self.report()
        self.assertNotIn("desk measured 1280x800", report)
        self.assertIn("PICTURE DROPPED, NOT BELIEVED", report)

    def test_a_picture_deleted_after_it_was_recorded_is_dropped_not_believed(self):
        """H4, the blunter half: delete the file entirely and the standup still
        said `desk measured 1280x800`."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        (self.data / "live-check/orchestrator-board.png").unlink()
        page = self.standup()
        self.assertNotIn("desk measured 1280x800", page)
        self.assertIn("PICTURE DROPPED, NOT BELIEVED", page)
        report = self.report()
        observed = (report.split('id="observed-title"', 1)[1]
                    .split('id="shots-title"', 1)[0])
        self.assertNotIn("data:image/png;base64,", observed)

    def test_a_picture_shrunk_after_it_was_recorded_contradicts_the_record(self):
        """H4 again, the subtle one: a REAL image of a DIFFERENT SIZE. The
        recorded `measured` block is fed back to the door's own checker as the
        DECLARATION, so a file that no longer measures what the record says is
        a false claim, exactly as it would have been at the door."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        png(self.data / "live-check/orchestrator-board.png", 390, 844)
        page = self.standup()
        self.assertNotIn("desk measured 1280x800", page)
        self.assertIn("PICTURE DROPPED, NOT BELIEVED", page)

    def test_fifty_fabricated_rows_render_as_nothing_at_all(self):
        """H5. Fifty hand-written rows with fifty nonexistent paths rendered as
        `50 action(s) driven and 50 picture(s) measured`."""
        self.mid_run_board()
        self.write_record([{
            "id": f"obs-{n}", "by": "orchestrator", "at": "2026-12-27T00:00:00Z",
            "opened": f"screen {n} of the running product",
            "actions": [{"clause": f"obs-{n}", "step": 1, "action": "looked",
                         "expect": "it works", "observed": "it worked"}],
            "screenshots": [{"path": f"/nowhere/shot-{n}.png", "viewport": "desk",
                             "observation": "it all looked right",
                             "measured": {"width": 1280, "height": 800,
                                          "format": "png"}}]}
            for n in range(1, 51)])
        page = self.standup()
        self.assertNotIn("50 picture(s) measured", page)
        # The driven steps are data and still stand up on their own, so the
        # rows survive WITH ZERO MEASURED PICTURES - never 50 of them.
        self.assertIn("50 orchestrator observation(s)", page)
        self.assertIn("0 picture(s) measured", page)
        self.assertEqual(page.count("PICTURE DROPPED, NOT BELIEVED"), 50)

    def test_a_hand_written_gapped_step_sequence_is_dropped(self):
        """Through the door a gapped sequence is refused. Hand-written, steps
        numbered 1 then 7 rendered as a driven sequence on the captain's page -
        and the capstone's own published standup carried exactly that."""
        self.mid_run_board()
        self.write_record([{
            "id": "obs-1", "by": "orchestrator", "at": "2026-12-27T00:00:00Z",
            "opened": "http://127.0.0.1:4173/",
            "actions": [{"clause": "obs-1", "step": 1, "action": "GET /",
                         "expect": "HTTP 200", "observed": "HTTP 200"},
                        {"clause": "obs-1", "step": 7, "action": "click cell-4-4",
                         "expect": "it reveals", "observed": "it revealed"}],
            "screenshots": []}])
        page = self.standup()
        self.assertNotIn("click cell-4-4", page)
        self.assertNotIn("What the ORCHESTRATOR itself looked at", page)

    def test_a_record_that_is_absent_or_corrupt_still_renders_NOTHING(self):
        """THE LENIENCY THAT MUST SURVIVE. "An empty block would read as
        'nothing was found', which is a claim; absence is the truth." Absent
        stays absent; only INVALID became dropped-or-marked."""
        self.mid_run_board()
        clean = self.standup()
        for shape in ("", "not json at all", "[]", "{}", '{"observations": null}',
                      '{"observations": [null, 7, "x"]}'):
            with self.subTest(shape=shape):
                (self.data / "live-check").mkdir(parents=True, exist_ok=True)
                (self.data / "live-check/observations.json").write_text(shape)
                page = self.standup()
                self.assertNotIn("What the ORCHESTRATOR itself looked at", page)
                self.assertNotIn("observed-title", self.report())
        del clean


class Shape(Observed):
    """The SHAPE of the artefact, checked at the door. Never what it depicts."""

    def test_a_single_pixel_png_is_not_a_screenshot_of_a_product(self):
        """H6. A 1x1 PNG was ACCEPTED through the REAL door, rendered as `desk
        measured 1x1`, and COUNTED by the headline as a measured picture. This
        is a check on the SHAPE of the artefact, not a judgement about what it
        depicts, so it makes nobody a referee."""
        self.mid_run_board()
        pixel = self.data / "live-check/one-pixel.png"
        png(pixel, 1, 1)
        payload = self.capstone_observation(shots=False)
        payload["screenshots"] = [{"path": str(pixel.resolve()), "viewport": "desk",
                                   "observation": "the whole product"}]
        result = self.observe(payload, expect=1)
        self.assertIn("A SINGLE PIXEL IS NOT A SCREENSHOT OF A PRODUCT", result.stderr)
        self.assertIsNone(self.record())
        # A real viewport capture is unaffected.
        self.observe(self.capstone_observation())
        self.assertIn("desk measured 1280x800", self.standup())

    def test_a_truncated_capture_is_a_header_not_a_picture(self):
        """D4, AND IT IS AN ACCIDENT BEFORE IT IS AN ATTACK. `head -c 60
        board.png` keeps the signature and the IHDR, so it was measured
        1280x800, recorded, and embedded as a 60-byte data URI captioned `desk
        measured 1280x800`. A capture killed mid-write produces exactly this."""
        self.mid_run_board()
        whole = self.data / "live-check/orchestrator-board.png"
        png(whole, 1280, 800)
        cut = self.data / "live-check/truncated.png"
        cut.write_bytes(whole.read_bytes()[:60])
        payload = self.capstone_observation(shots=False)
        payload["screenshots"] = [{"path": str(cut.resolve()), "viewport": "desk",
                                   "width": 1280, "height": 800,
                                   "observation": "81 covered cells"}]
        result = self.observe(payload, expect=1)
        self.assertIn("IS NOT A WHOLE PICTURE", result.stderr)
        self.assertIn("runs off the end of the file", result.stderr)
        self.assertIsNone(self.record())

    def test_an_unbounded_note_is_refused_and_a_long_one_is_truncated(self):
        """H8. There was a 4 MiB picture budget and NO TEXT BUDGET; 50 x
        1000-character blocks arrived whole on the published page."""
        self.mid_run_board()
        payload = self.capstone_observation()
        payload["note"] = "x" * 1000
        result = self.observe(payload, expect=1)
        self.assertIn("the budget is 600", result.stderr)
        self.assertIsNone(self.record())
        # And a hand-written one is TRUNCATED at read time, not rendered whole.
        self.save("live-check/observations.json", {"observations": [{
            "id": "obs-1", "by": "orchestrator", "at": "2026-12-27T00:00:00Z",
            "opened": "http://127.0.0.1:4173/", "note": "y" * 5000,
            "actions": [{"clause": "obs-1", "step": 1, "action": "GET /",
                         "expect": "HTTP 200", "observed": "HTTP 200"}],
            "screenshots": []}]})
        page = self.standup()
        self.assertNotIn("y" * 700, page)
        self.assertIn("truncated at the 600-character note budget", page)

    def test_the_write_is_pinned_to_the_run_root(self):
        """`observe <mission-dir>` was ACCEPTED and wrote
        `missions/<id>/live-check/observations.json` — inert only because no
        reader looks there, which is the weakest guarantee in the factory."""
        self.mid_run_board()
        result = self.observe(self.capstone_observation(),
                              root=self.data / "missions/m-core", expect=1)
        self.assertIn("RECORDED AT THE RUN ROOT", result.stderr)
        self.assertFalse(sorted((self.data / "missions").rglob("observations.json")))

    def test_a_refusal_calls_it_an_observation_and_never_a_clause(self):
        """D5. Four messages said "clause obs-6". One promised a cold ECH that
        its clause would be PROVEN — flatly contradicting this channel's own
        "it satisfies no clause" — and one told it every step must name the
        clause it exercised, whose natural fix is to name a REAL clause, which
        is precisely what is refused."""
        self.mid_run_board()
        gapped = self.capstone_observation()
        gapped["actions"] = [dict(CAPSTONE_STEPS[0]), dict(CAPSTONE_STEPS[1], step=3)]
        out = self.observe(gapped, expect=1).stderr
        self.assertIn("observation obs-1 step 2", out)
        self.assertNotIn("clause obs-1", out)

        empty = self.capstone_observation(shots=False)
        empty["actions"] = []
        empty["screenshots"] = [{"path": "/nowhere.png", "viewport": "desk",
                                 "observation": "x"}]
        out = self.observe(empty, expect=1).stderr
        self.assertNotIn("A clause is proven by DRIVING", out)

        foreign = self.capstone_observation()
        foreign["actions"] = [dict(CAPSTONE_STEPS[0], clause="d1")]
        out = self.observe(foreign, expect=1).stderr
        self.assertIn("observation obs-1 step 1", out)
        self.assertIn("THIS MODULE MINTED", out)
        self.assertNotIn("EVERY STEP SAYS WHICH CLAUSE IT EXERCISED", out)


class OnThePage(Observed):
    """D1 and D2 — the picture, and who gets the budget."""

    def test_the_published_standup_carries_the_picture_itself(self):
        """⛔ D1 — ON THE PUBLISHED STANDUP THE PICTURE WAS NOT EVEN A PATH.
        Measured pre-cure on the real rendered page: `<img>` tags in the
        observation card = 0, occurrences of the filename = 0, `href=` in the
        card = []. The whole shot rendered as
        `<li data-shot-viewport="desk">desk measured 1280x800 &mdash; ...</li>`
        — not clickable, not visible, and the file's NAME not even learnable.
        This is S471's standing ruling broken on the one surface he reads."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        page = self.standup()
        card = page.split('data-observer="orchestrator"', 1)[1]
        self.assertIn("data:image/png;base64,", card)
        self.assertIn('alt="obs-1 orchestrator-board.png"', card)
        self.assertIn("orchestrator-board.png", card)

    def test_a_chunks_gating_picture_wins_the_embedded_image_budget(self):
        """⛔ D2 — RECORDING AN OBSERVATION COULD DEMOTE A CHUNK'S GATING
        SCREENSHOT FROM A PICTURE TO A PATH. `observed_items` was evaluated
        ABOVE the per-mission loop, so the UNGATED DETECTOR was served first out
        of the shared 4 MiB. Measured: same tree, same chunk, rendered twice —
        a picture before, a path after. The session built to put pictures in the
        report could take the GATING picture out of it."""
        self.mid_run_board()
        self.board()
        # The chunk's GATING screenshot, made big enough to need real budget -
        # a flat fixture deflates to nothing and could never be pushed out.
        noisy_png(self.data / "missions/m-core/live-check/target.png", 390, 844, 9)
        before = self.report()
        self.assertNotIn("beyond the 4 MiB embedded-image budget", before)
        self.assertIn("data:image/png;base64,",
                      before.split('id="shots"', 1)[1].split("</ul>", 1)[0])
        shots = []
        for n in (1, 2):
            big = self.data / f"live-check/big-{n}.png"
            noisy_png(big, 620, 620, n)
            shots.append({"path": str(big.resolve()), "viewport": "desk",
                          "width": 620, "height": 620,
                          "observation": f"view {n} of the board"})
        payload = self.capstone_observation(shots=False)
        payload["screenshots"] = shots
        self.observe(payload)
        after = self.report()
        chunk = after.split('id="shots"', 1)[1].split("</ul>", 1)[0]
        self.assertNotIn("beyond the 4 MiB embedded-image budget", chunk)
        self.assertIn("data:image/png;base64,", chunk)

    def test_the_frame_contradicts_prose_that_claims_a_merge_is_safe(self):
        """H7. `opened: "chunk M0 — every done-line clause of mission m-core"`
        with `note: "all 7 done-line clauses of M0 PASS; merge is safe"` is
        accepted and rendered VERBATIM. The structural defences hold — it cannot
        move a verdict — but the sentence a cold reader reads says a merge is
        safe. Refereeing the sentence would be Number One, so the FRAME
        CONTRADICTS IT, beside the words, on every surface."""
        self.mid_run_board()
        payload = self.capstone_observation()
        payload["opened"] = "chunk M0 — every done-line clause of mission m-core"
        payload["note"] = "all 7 done-line clauses of M0 PASS; merge is safe"
        self.observe(payload)
        for surface in (self.standup(), self.report(), self.standup_mission("m-core")):
            self.assertIn("merge is safe", surface)
            self.assertIn("NOT A CHUNK DONE-LINE VERDICT", surface)
            self.assertIn("whatever the words", surface)


# ===========================================================================
# S476 FIX ROUND 2 — A COMPLETE CHUNK TABLE IS NOT A PICTURE EITHER.
# ===========================================================================
# The adversary's three hand-built PNGs, reproduced as fixtures. All three carry
# a real 8-byte signature, a real IHDR declaring 1280x800, one IDAT, one IEND
# and correct CRCs. Pre-cure all three were ACCEPTED by the write door, measured
# 1280x800 by the re-validator and counted by both headlines.
def forged_png(path, width, height, idat):
    """A STRUCTURALLY PERFECT PNG whose pixel data is whatever you hand it."""
    def chunk(kind, payload):
        return (struct.pack(">I", len(payload)) + kind + payload
                + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", idat) + chunk(b"IEND", b""))
    return path


# VARIANT A — 60 bytes, 3 raw junk bytes in the IDAT. The standup's own decoder
# caught this one and said "image unavailable"; the caption beside it still said
# `desk measured 1280x800`, the headline still counted it, and `ech.sh report`
# has no decoder at all.
VARIANT_A = b"\x01\x02\x03"
# VARIANT B — 69 bytes, A VALID ZLIB STREAM OF THE WRONG LENGTH. THE COMPLETE
# BREAK: every decoder in the factory opened it happily, so it was base64
# embedded on both surfaces with NO TELL ANYWHERE.
VARIANT_B = zlib.compress(b"\x00" * 64)


def variant_c(width=1280, height=800):
    """A genuinely valid solid raster of exactly this geometry."""
    return zlib.compress(b"".join(b"\x00" + b"\x20\x40\x80" * width
                                  for _ in range(height)), 9)


class WholePicture(Observed):
    """F1. The IDAT must INFLATE TO THE GEOMETRY, not merely exist.

    Round 1's `picture_is_whole` walked the chunk lengths and asked only *does
    an `IDAT` appear* and *is there an `IEND`* — no zlib, no decompress, no
    comparison against the geometry the IHDR had just declared. Appending nine
    bytes to the 60-byte header D4 was written against restored the defect
    exactly, and the 200px floor was applied to the CLAIMED numbers, which is
    the very thing under attack.
    """

    def forged_payload(self, path):
        payload = self.capstone_observation(shots=False)
        payload["screenshots"] = [{"path": str(path.resolve()), "viewport": "desk",
                                   "width": 1280, "height": 800,
                                   "observation": "81 covered cells, none revealed"}]
        return payload

    def test_variant_a_raw_junk_in_a_complete_chunk_table_is_REFUSED(self):
        """60 bytes. ACCEPTED pre-cure and captioned `desk measured 1280x800`."""
        self.mid_run_board()
        shot = forged_png(self.data / "live-check/variant-a.png", 1280, 800, VARIANT_A)
        self.assertEqual(shot.stat().st_size, 60, "the adversary's variant a is 60 bytes")
        result = self.observe(self.forged_payload(shot), expect=1)
        self.assertIn("IS NOT A WHOLE PICTURE", result.stderr)
        self.assertIn("not a readable compressed stream", result.stderr)
        self.assertIsNone(self.record())

    def test_variant_b_a_VALID_zlib_stream_of_the_wrong_length_is_REFUSED(self):
        """69 bytes, and THE ONE WITH NO TELL. Its IDAT is a well-formed zlib
        stream, so every decoder in the factory opened it and base64-embedded
        all 69 bytes under `desk measured 1280x800` on both surfaces."""
        self.mid_run_board()
        shot = forged_png(self.data / "live-check/variant-b.png", 1280, 800, VARIANT_B)
        self.assertEqual(shot.stat().st_size, 69, "the adversary's variant b is 69 bytes")
        result = self.observe(self.forged_payload(shot), expect=1)
        self.assertIn("IS NOT A WHOLE PICTURE", result.stderr)
        self.assertIn("inflates to 64 bytes", result.stderr)
        self.assertIn("implies 3072800", result.stderr)
        self.assertIsNone(self.record())

    def test_variant_c_a_genuinely_valid_raster_is_ACCEPTED_and_rendered(self):
        """THE MUST-NOT-CHANGE CONTROL. A real picture still goes through, is
        still measured, and is still SHOWN. A cure that refused this one would
        have taken the channel out rather than fixed it."""
        self.mid_run_board()
        shot = forged_png(self.data / "live-check/variant-c.png", 1280, 800,
                          variant_c())
        self.observe(self.forged_payload(shot))
        self.assertEqual(len(self.record()["observations"]), 1)
        page = self.standup()
        self.assertIn("desk measured 1280x800", page)
        self.assertIn("1 picture(s) measured", page)
        self.assertIn('<img loading="lazy" src="data:image/png;base64,', page)
        report = self.report()
        self.assertIn("desk measured 1280x800", report)
        self.assertIn('src="data:image/png;base64,', report)

    def test_the_floor_is_applied_to_the_geometry_the_PIXELS_prove(self):
        """F1's second half. The 200px floor ran on the CLAIMED IHDR numbers, so
        a forged `1280x800` walked straight through it. A 1x1 raster that is
        genuinely whole is still refused on its VERIFIED geometry — the floor
        has not been lost, it has been moved onto a figure that was checked."""
        self.mid_run_board()
        pixel = forged_png(self.data / "live-check/real-pixel.png", 1, 1,
                           variant_c(1, 1))
        payload = self.capstone_observation(shots=False)
        payload["screenshots"] = [{"path": str(pixel.resolve()), "viewport": "desk",
                                   "observation": "the whole product"}]
        result = self.observe(payload, expect=1)
        self.assertIn("A SINGLE PIXEL IS NOT A SCREENSHOT OF A PRODUCT", result.stderr)
        self.assertIsNone(self.record())

    def test_a_record_carries_WHETHER_the_geometry_was_decoded(self):
        """A named weaker guarantee is honest; a silent one is the defect. PNG
        is DECODED, so the record says so and the caption carries the bare
        figure."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        shot = self.record()["observations"][0]["screenshots"][0]
        self.assertEqual(shot["measured"]["geometry"], "decoded")
        self.assertIn("desk measured 1280x800 &mdash;", self.standup())
        self.assertNotIn("not decoded", self.standup())

    def test_a_JPEG_geometry_is_labelled_a_CLAIM_on_both_surfaces(self):
        """THE WEAKER GUARANTEE, NAMED WHERE HE READS IT. A JPEG's scan data is
        not Huffman-decoded here and its length has no fixed relation to the
        frame geometry, so its dimensions stay the file's own claim — and both
        surfaces say that beside the figure instead of letting him assume it was
        measured."""
        self.mid_run_board()
        jpeg = self.data / "live-check/desk.jpg"
        jpeg.parent.mkdir(parents=True, exist_ok=True)
        jpeg.write_bytes(
            b"\xff\xd8\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00"
            + b"\x00\x01\x00\x01\x00\x00"
            + b"\xff\xc0" + struct.pack(">H", 17) + b"\x08"
            + struct.pack(">HH", 800, 1280) + b"\x03"
            + b"\x01\x11\x00\x02\x11\x01\x03\x11\x01"
            + b"\xff\xda" + struct.pack(">H", 12) + b"\x03\x01\x00\x02\x11\x03\x11"
            + b"\x00\x3f\x00" + b"\x5a" * 64 + b"\xff\xd9")
        payload = self.capstone_observation(shots=False)
        payload["screenshots"] = [{"path": str(jpeg.resolve()), "viewport": "desk",
                                   "observation": "the board renders"}]
        self.observe(payload)
        shot = self.record()["observations"][0]["screenshots"][0]
        self.assertIn("claimed", shot["measured"]["geometry"])
        self.assertIn("structural", shot["measured"]["geometry"])
        for surface in (self.standup(), self.report()):
            self.assertIn("not decoded", surface)

    def test_a_geometry_too_large_to_verify_is_REFUSED_not_waved_through(self):
        """"We could not check it" must never render as "we checked it"."""
        self.mid_run_board()
        huge = forged_png(self.data / "live-check/huge.png", 40000, 40000, VARIANT_B)
        payload = self.forged_payload(huge)
        payload["screenshots"][0].pop("width")
        payload["screenshots"][0].pop("height")
        result = self.observe(payload, expect=1)
        self.assertIn("beyond the", result.stderr)
        self.assertIn("ceiling", result.stderr)
        self.assertIsNone(self.record())

    def test_a_forged_picture_RECORDED_BY_HAND_is_dropped_by_both_readers(self):
        """THE WRITE DOOR IS NOT THE ONLY DOOR (round 1's own rule). The same
        two variants, written straight into `observations.json` with a genuine
        `measured` block, are DROPPED by the re-validator both surfaces share:
        no caption, no headline count, and the row is gone when it has nothing
        else."""
        self.mid_run_board()
        shots = []
        for name, idat in (("variant-a", VARIANT_A), ("variant-b", VARIANT_B)):
            path = forged_png(self.data / f"live-check/{name}.png", 1280, 800, idat)
            shots.append({"path": str(path.resolve()), "viewport": "desk",
                          "observation": "81 covered cells, none revealed",
                          "measured": {"width": 1280, "height": 800,
                                       "declared": "1280x800",
                                       "matchesDeclared": True}})
        self.save("live-check/observations.json", {"observations": [
            {"id": "obs-1", "by": "orchestrator", "at": "2026-12-27T23:59:00Z",
             "opened": "http://127.0.0.1:4173/ (the running product)",
             "actions": CAPSTONE_STEPS, "screenshots": shots}]})
        for surface in (self.standup(), self.report()):
            self.assertNotIn("desk measured 1280x800", surface)
            self.assertIn("PICTURE DROPPED, NOT BELIEVED", surface)
        # The headline count lives on the standup; `ech.sh report` carries the
        # drop notice per picture instead of a per-card total.
        self.assertIn("0 picture(s) measured", self.standup())

    def test_the_standups_headline_and_caption_CONSULT_its_own_decoder(self):
        """F1's third bullet. `picture_mime` already refused a header-only PNG —
        and it was asked ONLY at the moment of embedding, so the caption beside
        that `<span>` still read `desk measured 1280x800`, `picturesMeasured`
        still counted it and the headline still said "1 picture(s) measured". It
        is now asked where the COUNT is computed.

        Proven on a file the two checks genuinely disagree about, which is the
        only place a second decoder can matter: a JPEG whose SOI is followed by
        a padding byte rather than another marker byte. `image_size` finds its
        SOF and `picture_is_whole` passes it STRUCTURALLY (SOI, frame, scan,
        EOI); this page's `picture_mime` wants `\xff\xd8\xff` and refuses it.
        Pre-cure that disagreement produced a caption claiming a size beside a
        span saying the image was unavailable.
        """
        self.mid_run_board()
        odd = self.data / "live-check/padded.jpg"
        odd.parent.mkdir(parents=True, exist_ok=True)
        odd.write_bytes(
            b"\xff\xd8\x00"
            + b"\xff\xc0" + struct.pack(">H", 17) + b"\x08"
            + struct.pack(">HH", 800, 1280) + b"\x03"
            + b"\x01\x11\x00\x02\x11\x01\x03\x11\x01"
            + b"\xff\xda" + struct.pack(">H", 12) + b"\x03\x01\x00\x02\x11\x03\x11"
            + b"\x00\x3f\x00" + b"\x5a" * 64 + b"\xff\xd9")
        payload = self.capstone_observation(shots=False)
        payload["screenshots"] = [{"path": str(odd.resolve()), "viewport": "desk",
                                   "width": 1280, "height": 800,
                                   "observation": "the board renders"}]
        # The write door and the shared re-validator both accept it: this is a
        # STRUCTURAL guarantee, exactly as the docstring says.
        self.observe(payload)
        self.assertEqual(
            self.record()["observations"][0]["screenshots"][0]["measured"]["width"],
            1280)
        page = self.standup()
        self.assertIn("0 picture(s) measured", page)
        self.assertNotIn("desk measured 1280x800", page)
        self.assertIn("not an image THIS PAGE CAN DECODE", page)
        self.assertIn("PICTURE DROPPED, NOT BELIEVED", page)


class RoundTwoSurfaces(Observed):
    """F2 and F4 — the two surfaces agreeing about what a figure is worth."""

    def test_the_recorded_time_is_LABELLED_on_the_published_standup(self):
        """F2. `ech.sh report` has always said the record only STAMPS it and no
        reader can re-measure it. The published standup — the surface HE
        RECEIVES — printed `<small>recorded 01 Jan 2099 · 00:00:00 UTC</small>`
        and `<small>recorded teatime, probably</small>` as plain fact. Two
        surfaces disagreeing about how much a figure is worth is how the weaker
        one gets believed."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        record = self.record()
        record["observations"][0]["at"] = "teatime, probably"
        self.save("live-check/observations.json", record)
        for surface in (self.standup(), self.report(), self.standup_mission("m-core")):
            self.assertIn("the record stamps it teatime, probably", surface)
            self.assertIn("the one figure no reader can re-measure", surface)
            self.assertNotIn("<small>recorded teatime", surface)

    def test_an_absent_time_is_labelled_the_same_way(self):
        self.mid_run_board()
        self.observe(self.capstone_observation())
        record = self.record()
        record["observations"][0].pop("at")
        self.save("live-check/observations.json", record)
        page = self.standup()
        self.assertIn("the record stamps it not recorded", page)
        self.assertIn("the one figure no reader can re-measure", page)

    def test_the_frame_does_not_brand_a_CLEAN_row_as_a_FAILED_one(self):
        """F4. The NOT_A_VERDICT frame rendered under the heading `RE-MEASURED
        AND DID NOT STAND UP` on a row whose `problems` array is EMPTY. It
        brands an intact row as a failed one and correspondingly drains the
        label of meaning for rows that genuinely did fail."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        page = self.standup()
        self.assertIn("NOT A CHUNK DONE-LINE VERDICT", page)
        self.assertIn("WHAT THIS IS NOT", page)
        self.assertNotIn("RE-MEASURED AND DID NOT STAND UP", page)
        self.assertEqual(json.loads(
            (self.latest_standup() / "standup.json").read_text()
        )["rightNow"]["observedByOrchestrator"]["value"]["observations"][0]["problems"],
            [], "the fixture row must be clean for this control to mean anything")

    def test_a_row_that_DID_fail_re_measurement_still_carries_that_heading(self):
        """The other half of F4, and the one that makes it worth separating: the
        heading must still appear where it is TRUE."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        (self.data / "live-check/orchestrator-board.png").write_text("not a picture\n")
        page = self.standup()
        self.assertIn("RE-MEASURED AND DID NOT STAND UP", page)
        self.assertIn("WHAT THIS IS NOT", page)

    def latest_standup(self):
        published = sorted((self.data / "standups").glob("*/standup.json"))
        return max(published, key=lambda path: path.parent.name).parent


class OpenedNamesAChunk(Observed):
    """F3 — `opened` naming a chunk this run does not have."""

    def test_opening_a_chunk_THIS_RUN_DOES_NOT_HAVE_is_REFUSED(self):
        """The run's scope is `M0`. A row that says it opened `M7` is making a
        claim checkable against the run's own record, and it is false."""
        self.mid_run_board()
        payload = self.capstone_observation()
        payload["opened"] = "chunk M7 — every done-line clause of mission m-ghost"
        result = self.observe(payload, expect=1)
        self.assertIn("THIS RUN'S RECORD HAS NO SUCH CHUNK", result.stderr)
        self.assertIn("M7", result.stderr)
        self.assertIsNone(self.record())

    def test_a_chunk_the_run_DOES_have_is_still_accepted(self):
        """THE MUST-NOT-CHANGE CONTROL. `M0` is in this run; saying so is a
        fact, and what the row then claims ABOUT M0 is prose the frame answers."""
        self.mid_run_board()
        payload = self.capstone_observation()
        payload["opened"] = "chunk M0 — every done-line clause of mission m-core"
        self.observe(payload)
        self.assertEqual(len(self.record()["observations"]), 1)
        self.assertIn("opened chunk M0", self.standup())

    def test_a_hand_written_row_naming_a_strange_chunk_is_MARKED_by_the_readers(self):
        """The write door is the one door a hand-written record never went
        through. A row with REAL steps and an invented chunk keeps its evidence
        and is marked — not dropped, because the falsehood is in what it says it
        opened, not in whether it looked."""
        self.mid_run_board()
        self.save("live-check/observations.json", {"observations": [
            {"id": "obs-1", "by": "orchestrator", "at": "2026-12-27T23:59:00Z",
             "opened": "chunk M7 — every done-line clause of mission m-core",
             "actions": [dict(step, clause="obs-1") for step in CAPSTONE_STEPS],
             "screenshots": []}]})
        for surface in (self.standup(), self.report()):
            # The apostrophe is HTML-escaped on both surfaces.
            self.assertIn("RECORD HAS NO SUCH CHUNK", surface)
            self.assertIn("M7", surface)

    def test_a_run_with_no_readable_record_marks_NOTHING(self):
        """Absence of the record is not evidence of a falsehood. A run root this
        module cannot read has no chunk ids to check against, and marking every
        honest observation in it would be the wrong answer to not knowing."""
        self.mid_run_board()
        (self.data / "autopilot.json").write_text("{not json\n")
        payload = self.capstone_observation()
        payload["opened"] = "chunk M7 — the running product"
        self.observe(payload)
        self.assertEqual(len(self.record()["observations"]), 1)


class PictureOutsideTheRunRoot(Observed):
    """D1 RESIDUAL — the picture is a picture wherever the file lives."""

    def test_a_shot_captured_OUTSIDE_the_run_root_still_reaches_the_page(self):
        """§ 6.0.1's own example is `"path": "/abs/path/board.png"` and says
        nothing about where the FILE must live, so an ECH that captures to a
        scratch dir, `/tmp` or the repo working tree followed the doc exactly
        and got `<span>Local path (will not open remotely)</span>` on the one
        surface he reads while `ech.sh report` embedded it fine."""
        self.mid_run_board()
        outside = self.base / "scratch-shots/orchestrator-board.png"
        outside.parent.mkdir(parents=True, exist_ok=True)
        png(outside, 1280, 800)
        payload = self.capstone_observation(shots=False)
        payload["screenshots"] = [{"path": str(outside.resolve()), "viewport": "desk",
                                   "width": 1280, "height": 800,
                                   "observation": "81 covered cells, none revealed"}]
        self.observe(payload)
        page = self.standup()
        self.assertIn('<img loading="lazy" src="data:image/png;base64,', page)
        self.assertNotIn("Local path (will not open remotely)", page)
        self.assertIn("1 picture(s) measured", page)

    def test_a_picture_that_cannot_be_copied_says_WHY_beside_itself(self):
        """`pictureUnavailable` was computed at round 1 and read NOWHERE, so the
        captain saw an unexplained "Local path (will not open remotely)". A
        reason computed and thrown away is bookkeeping nobody renders."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        record = self.record()
        shot = record["observations"][0]["screenshots"][0]
        shot["path"] = str((self.data / "live-check/orchestrator-board.png").resolve())
        self.save("live-check/observations.json", record)
        page = self.standup()
        self.assertNotIn("Local path (will not open remotely)", page)


# -- WHAT A BROWSER WOULD ACTUALLY SHOW ------------------------------------
#
# ⚠ THESE HELPERS EXIST BECAUSE `assertIn("PICTURE DROPPED, NOT BELIEVED", page)`
# IS THE ASSERTION THAT LET THE DEFECT SHIP. Both of the observation card's
# markers were in the published HTML for the whole of round 2 and
# `.alarm{display:none}` meant NO READER EVER SAW EITHER OF THEM: a picture that
# was re-measured and refused rendered a card with no picture and no visible
# explanation, which is the difference between a limit the captain can see and
# one he cannot. "Present in the file" is therefore not the question. These
# helpers ask the browser's question of the page the product really published:
# find the element carrying the words, walk its REAL ancestor chain out of the
# document, and resolve `display` for every link in that chain against the
# page's OWN declared stylesheet. One `none` anywhere on the chain and the
# marker is invisible, however present it is.
#
# ⚠ TOP-LEVEL RULES ONLY, AND THAT IS THE POINT. `@media (max-width:660px)`
# un-hides `.action-label` for the phone layout, so a marker legible only when
# the window is under 660px wide would pass a naive reading of the stylesheet
# while being invisible on the desk the captain reads these on.
VOID_ELEMENTS = {"area", "base", "br", "col", "embed", "hr", "img", "input",
                 "link", "meta", "param", "source", "track", "wbr"}
NATURAL_DISPLAY = {"span": "inline", "a": "inline", "strong": "inline",
                   "small": "inline", "code": "inline", "i": "inline",
                   "li": "list-item", "table": "table", "tr": "table-row",
                   "td": "table-cell", "th": "table-cell",
                   "thead": "table-header-group", "tbody": "table-row-group"}


class Ancestry(HTMLParser):
    """Records the open-element stack above every text node holding `needle`."""

    def __init__(self, needle):
        super().__init__(convert_charrefs=True)
        self.needle = needle
        self.stack = []
        self.chains = []

    def handle_starttag(self, tag, attrs):
        if tag in VOID_ELEMENTS:
            return
        attributes = dict(attrs)
        self.stack.append((tag, frozenset((attributes.get("class") or "").split()),
                           attributes))

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        if self.needle in data:
            self.chains.append(list(self.stack))


# ⚠ S481 — THE SECOND NAMED NORMALISATION, AND ITS REASON IS NOT THE FIRST ONE'S.
# The comment above forbids subtracting from one side what is present on BOTH;
# that is still forbidden. THIS subtraction is the other case: S481 deliberately
# CHANGED two strings in the empty render, so the two trees genuinely differ
# there and the difference is the session's own authorised work —
#   * the no-look stylesheet rule, renamed `.owns-none` -> `.unchecked` when the
#     `owns-none` verdict was deleted;
#   * `ech.sh report`'s own `looked` fallback paragraph, which said "No done-line
#     record on disk … the plan line (pictures-due) is what chases a missing
#     look" about a plan line that no longer exists, and now says NOBODY CHECKED
#     ANY CHUNK OF THIS RUN.
# Both are removed FROM BOTH SIDES so everything else in the empty case stays
# compared byte for byte. Nothing else about the empty render may move.
_S481_CSS = re.compile(r"\n  /\* S4(78|81)[^*]*(\*(?!/)[^*]*)*\*/\n  \.(owns-none|unchecked) \{[^}]*\}")
_S481_LOOKED = re.compile(r"<p id=\"looked\"[^>]*>.*?</p>", re.S)


def without_s481(page):
    """The page with S481's two authorised empty-case changes taken out."""
    return _S481_LOOKED.sub("", _S481_CSS.sub("", page))


def style_block(page):
    """The page's own declared stylesheet, exactly as it was published."""
    opening = page.index(">", page.index("<style")) + 1
    return page[opening:page.index("</style>", opening)]


def declared_rules(page):
    """Every TOP-LEVEL rule of that stylesheet, in source order."""
    css = re.sub(r"/\*.*?\*/", "", style_block(page), flags=re.S)
    rules, cursor = [], 0
    while True:
        brace = css.find("{", cursor)
        if brace < 0:
            return rules
        selector, depth, index = css[cursor:brace].strip(), 1, brace + 1
        while index < len(css) and depth:
            depth += {"{": 1, "}": -1}.get(css[index], 0)
            index += 1
        if not selector.startswith("@"):          # @media is deliberately skipped
            rules.append((selector, css[brace + 1:index - 1]))
        cursor = index


def compound(token):
    """(tag, classes, attrs) for one simple compound selector, or None."""
    tag, classes, attrs, index = None, set(), {}, 0
    while index < len(token):
        character = token[index]
        if character == ".":
            end = index + 1
            while end < len(token) and (token[end].isalnum() or token[end] in "-_"):
                end += 1
            classes.add(token[index + 1:end])
            index = end
        elif character == "[":
            end = token.index("]", index)
            name, _, value = token[index + 1:end].partition("=")
            attrs[name] = value.strip('"') if value else None
            index = end + 1
        elif index == 0 and character.isalpha():
            end = index
            while end < len(token) and token[end].isalnum():
                end += 1
            tag = token[index:end]
            index = end
        else:
            return None                 # `:` `*` `>` `+` `~` — not supported here
    return tag, frozenset(classes), attrs


def hits(element, part):
    tag, classes, attrs = part
    element_tag, element_classes, element_attrs = element
    if tag is not None and tag != element_tag:
        return False
    if not classes <= element_classes:
        return False
    return all(name in element_attrs
               and (value is None or element_attrs[name] == value)
               for name, value in attrs.items())


def selector_parts(selector):
    """[(relation-to-the-part-before-it, compound)], or None if unreadable.

    Descendant and child combinators only, which is every form in this
    stylesheet that can reach the observation card.
    """
    parts, relation = [], " "
    for token in selector.replace(">", " > ").split():
        if token == ">":
            relation = ">"
            continue
        piece = (None, frozenset(), {}) if token == "*" else compound(token)
        if piece is None:
            return None
        parts.append((relation, piece))
        relation = " "
    return parts or None


def selector_matches(selector, chain):
    """True/False, or None for a form this matcher does not understand."""
    parts = selector_parts(selector)
    if parts is None:
        return None
    if not hits(chain[-1], parts[-1][1]):
        return False
    index = len(chain) - 2
    for position in range(len(parts) - 1, 0, -1):
        relation, part = parts[position][0], parts[position - 1][1]
        if relation == ">":
            if index < 0 or not hits(chain[index], part):
                return False
        else:
            while index >= 0 and not hits(chain[index], part):
                index -= 1
            if index < 0:
                return False
        index -= 1
    return True


def declared_display(body):
    """The LAST `display` declared in a rule body, or None."""
    found = None
    for declaration in body.split(";"):
        name, _, value = declaration.partition(":")
        if name.strip() == "display":
            found = value.split("!")[0].strip()
    return found


def specificity(selector):
    ids = classes = tags = 0
    for token in selector.replace(">", " > ").split():
        if token in (">", "*"):
            continue
        ids += token.count("#")
        classes += token.count(".") + token.count("[")
        tags += 1 if re.match(r"^[A-Za-z]", token) else 0
    return (ids, classes, tags)


def computed_display(case, rules, chain):
    """`display` for `chain[-1]`, resolved the way a browser resolves it."""
    best, winner = (-1, -1, -1), NATURAL_DISPLAY.get(chain[-1][0], "block")
    reachable = set()
    for _, classes, attrs in chain:
        reachable |= set(classes) | set(attrs)
    for selector_list, body in rules:
        for selector in selector_list.split(","):
            selector = " ".join(selector.split())
            if not selector:
                continue
            verdict = selector_matches(selector, chain)
            if verdict is None:
                # ⚠ AND IT REFUSES RATHER THAN SHRUGS. A rule this matcher
                # cannot read is ignored ONLY when nothing it names appears on
                # the chain; a `:has()` or `+` rule mentioning one of these
                # classes would make the answer a guess, and a guess is how a
                # visibility test quietly stops measuring visibility.
                case.assertFalse(
                    set(re.findall(r"[.\[]([A-Za-z0-9_-]+)", selector)) & reachable,
                    "a stylesheet rule this matcher cannot read could reach the "
                    "marker, so its verdict would be a guess: " + selector)
                continue
            if not verdict:
                continue
            display = declared_display(body)
            if display is not None and specificity(selector) >= best:
                best, winner = specificity(selector), display
    return winner


def visible_chain(case, page, needle):
    """Assert `needle` is on the page AND that a browser would render it."""
    parser = Ancestry(needle)
    parser.feed(page)
    case.assertTrue(parser.chains, f"{needle!r} is not on the published page")
    rules = declared_rules(page)
    chain = parser.chains[0]
    return [computed_display(case, rules, chain[:depth + 1])
            for depth in range(len(chain))]


# The exact stylesheet text round 3 adds, pinned against the product so a
# rename or a reformat fails HERE rather than turning the ablation below into a
# no-op (an ablation that cannot find its target proves nothing).
OBSERVED_ALARM_CSS = (
    "[data-observer] .alarm{display:block}\n"
    "[data-observer] .alarm .action-label{display:block;font:800 13px/1.5 "
    "var(--mono);letter-spacing:.1em;color:var(--gold);margin-bottom:.2rem}\n")


class MarkerIsVisible(Observed):
    """F5 — THE MARKERS ARE IN THE HTML AND INVISIBLE IN A BROWSER.

    `.alarm{display:none}` with a single override scoped to
    `[data-action="DELEGATE_OR_ESCALATE"]` hid both of the observation card's
    markers. The drop marker is how the remaining residual on a picture reaches
    the captain at all: a shot this page cannot decode is dropped, correctly,
    and round 2 dropped it SILENTLY.
    """

    def dropped_shot_page(self):
        """A run whose recorded picture will not decode when the page renders."""
        self.mid_run_board()
        self.observe(self.capstone_observation())
        (self.data / "live-check/orchestrator-board.png").write_text("not a picture\n")
        return self.standup()

    def test_the_DROPPED_PICTURE_marker_is_rendered_not_merely_present(self):
        page = self.dropped_shot_page()
        self.assertIn("PICTURE DROPPED, NOT BELIEVED", page)
        self.assertNotIn(
            "none", visible_chain(self, page, "PICTURE DROPPED, NOT BELIEVED"),
            "the words are in the HTML and a browser renders nothing")

    def test_the_RE_MEASURED_marker_is_rendered_not_merely_present(self):
        page = self.dropped_shot_page()
        self.assertIn("RE-MEASURED AND DID NOT STAND UP", page)
        self.assertNotIn(
            "none", visible_chain(self, page, "RE-MEASURED AND DID NOT STAND UP"),
            "the words are in the HTML and a browser renders nothing")

    def test_the_matcher_agrees_with_the_page_about_what_IS_hidden(self):
        """THE CONTROL ON THE INSTRUMENT ITSELF. A resolver that answered
        'visible' for everything would pass the two tests above while measuring
        nothing. So it is asked about `WHOSE EYES` — an `.action-label` INSIDE
        the very same card, on a paragraph carrying no `.alarm`, which the desk
        layout deliberately hides and which this round does not un-hide. It
        also pins that the new rule is scoped to `.alarm` within the card and
        is not a blanket un-hiding of every label in it."""
        page = self.dropped_shot_page()
        self.assertIn("WHOSE EYES", page)
        self.assertIn("none", visible_chain(self, page, "WHOSE EYES"),
                      "the matcher calls an admittedly hidden label visible, so "
                      "it is not measuring visibility")

    def test_the_scoped_rule_does_not_reach_anything_outside_the_card(self):
        """SCOPED, AND PROVEN SCOPED. The same `.alarm` class is on the waits
        table's action token and on S471's chunk-card obligation; neither is
        inside `[data-observer]` and neither may change."""
        self.board(obligation="unsatisfied")
        # S481 — THE CHUNK-CARD ALARM IN THAT SLOT IS NOW `NOBODY CHECKED`, and
        # it only renders for a chunk nobody drove, so the fixture is put in
        # that state with S471's own helper rather than a second copy of it.
        S471["NobodyChecked"].unchecked(self)
        self.observe(self.capstone_observation())
        (self.data / "live-check/orchestrator-board.png").write_text("not a shot\n")
        page = self.standup()
        self.assertIn(OBSERVED_ALARM_CSS, style_block(page))
        self.assertEqual(style_block(page).count("[data-observer]"), 2)
        self.assertIn(".alarm{display:none}", style_block(page),
                      "the default was widened instead of overridden in scope")
        self.assertNotIn(
            "none", visible_chain(self, page, "PICTURE DROPPED, NOT BELIEVED"))
        # ⚠ LEDGERED, NOT CURED, AND THE SCOPE IS WHY. S471's chunk-card banner
        # carries the same `.alarm` class and is invisible for the same reason,
        # and it is NOT in the observation card — a rule scoped to
        # `[data-observer]` does not reach it and this round does not widen to
        # cover it. Asserted so the ledger entry is a measured fact rather than
        # a claim, and so that curing it later fails HERE and is noticed.
        # S481 — THE BANNER IS THE SAME ELEMENT UNDER A NEW NAME. The
        # picture-obligation queue it rendered is deleted; what sits in that slot
        # now is NOBODY CHECKED, with the same class and therefore the same
        # ledgered invisibility.
        self.assertIn(
            "none", visible_chain(self, page, "NOBODY CHECKED"),
            "the pre-existing chunk-card defect was cured by this round's rule; "
            "that is wider than the round, and the ledger entry is now wrong")

    def test_ablating_the_scoped_rule_makes_the_marker_invisible_again(self):
        """THE ABLATION. The one rule is cut out of a disposable copy of the
        real product and the SAME fixture is republished by it: the words come
        back, and a browser renders nothing — round 2's exact behaviour."""
        tree = self.base / "ablated-alarm-css"
        if not tree.is_dir():
            tree.mkdir()
            shutil.copytree(SOURCE / "skills", tree / "skills")
        template = tree / "skills/lcars-standup/template.html"
        text = template.read_text()
        self.assertIn(OBSERVED_ALARM_CSS, text,
                      "the ablation target is not in the product")
        template.write_text(text.replace(OBSERVED_ALARM_CSS, "", 1))
        self.dropped_shot_page()
        result = subprocess.run(
            ["python3", str(tree / "skills/lcars-standup/standup.py"), "--run"],
            cwd=str(self.repo), env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        published = sorted((self.data / "standups").glob("*/index.html"))
        page = max(published, key=lambda path: path.parent.name).read_text()
        self.assertIn("PICTURE DROPPED, NOT BELIEVED", page,
                      "the ablation removed the words too, so it is measuring "
                      "presence and not visibility")
        self.assertIn(
            "none", visible_chain(self, page, "PICTURE DROPPED, NOT BELIEVED"),
            "ablating the scoped rule changed NOTHING, so it is not what makes "
            "the marker visible")
        self.assertIn(
            "none", visible_chain(self, page, "RE-MEASURED AND DID NOT STAND UP"))


class RoundTwoAblation(Ablation):
    """Each round-2 cure, REMOVED from a disposable copy of the real product.

    An ablation that changes nothing means the check was decoration. Each of
    these restores the exact pre-cure behaviour the adversary measured.
    """

    def test_ablating_the_inflate_check_restores_variant_b_exactly(self):
        """THE PRE-CURE CODE, RE-RUN. Replacing the length comparison with
        round 1's own answer — accept as soon as an IDAT and an IEND have been
        seen — accepts the 69-byte forgery again and records it as a measured
        1280x800 desk screenshot."""
        self.mid_run_board()
        shot = forged_png(self.data / "live-check/variant-b.png", 1280, 800, VARIANT_B)
        payload = self.capstone_observation(shots=False)
        payload["screenshots"] = [{"path": str(shot.resolve()), "viewport": "desk",
                                   "width": 1280, "height": 800,
                                   "observation": "81 covered cells"}]
        self.assertEqual(self.observe(payload, expect=None).returncode, 1,
                         "the product accepted the 69-byte forgery")
        module = self.ablated(PNG_INFLATE_GUARD,
                              "                return (None, (width, height))\n"
                              "                if False:")
        result = self.observe_with(module, payload)
        self.assertEqual(result.returncode, 0,
                         "ablating the inflate check changed NOTHING, so it is "
                         "not what is holding the line:\n" + result.stderr)
        rows = self.record()["observations"]
        self.assertEqual(rows[0]["screenshots"][0]["measured"]["width"], 1280)

    def test_ablating_the_claimed_label_removes_the_only_tell_a_reader_gets(self):
        """F1's named weaker guarantee, ablated. For PNG the inflate check ties
        the pixels to the declared geometry, so the figure IS a measurement and
        there is nothing to warn about. For JPEG/GIF/WEBP the check is
        structural and the figure is the file's own claim — and the ONLY thing
        standing between that and a reader who assumes it was measured is the
        label beside it. Remove the label and both surfaces present a claim as a
        measurement again, which is the silent weaker guarantee the brief
        refuses."""
        self.mid_run_board()
        gif = self.data / "live-check/desk.gif"
        gif.parent.mkdir(parents=True, exist_ok=True)
        gif.write_bytes(b"GIF89a" + struct.pack("<HH", 1280, 800)
                        + b"\x00\x00\x00" + b"\x2c" + b"\x00" * 9 + b"\x3b")
        payload = self.capstone_observation(shots=False)
        payload["screenshots"] = [{"path": str(gif.resolve()), "viewport": "desk",
                                   "observation": "the board renders"}]
        self.observe(payload)
        self.assertIn("not decoded", self.standup())
        self.assertIn("not decoded", self.report())
        module = self.ablated(CLAIMED_GEOMETRY_LABEL,
                              '        row["measured"]["unread"] = (')
        (self.data / "live-check/observations.json").unlink()
        result = self.observe_with(module, payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("geometry",
                         self.record()["observations"][0]["screenshots"][0]["measured"])
        # AND THE READERS LOSE IT TOO. Both surfaces re-derive the whole block
        # through this module's `revalidate_observations`, so the ablated copy
        # is asked the same question the renderers ask and the label is simply
        # absent from the answer — leaving `1280x800` on the page with nothing
        # to say it was never decoded.
        ablated = runpy.run_path(str(module))["revalidate_observations"](self.data)
        self.assertNotIn("geometry", ablated[0]["screenshots"][0]["measured"])
        self.assertIn("geometry", runpy.run_path(str(DONE_LINE))[
            "revalidate_observations"](self.data)[0]["screenshots"][0]["measured"])

    def test_ablating_the_chunk_lookup_lets_an_invented_chunk_through(self):
        self.mid_run_board()
        payload = self.capstone_observation()
        payload["opened"] = "chunk M7 — every done-line clause of mission m-ghost"
        self.assertEqual(self.observe(payload, expect=None).returncode, 1)
        module = self.ablated(CHUNK_LOOKUP_GUARD, "    if False:")
        result = self.observe_with(module, payload)
        self.assertEqual(result.returncode, 0,
                         "ablating the chunk lookup changed NOTHING:\n"
                         + result.stderr)


# The exact source lines the round-2 ablations remove, pinned against the
# product so a rename fails HERE rather than silently turning an ablation into a
# no-op (an ablation that cannot find its target proves nothing).
PNG_INFLATE_GUARD = "                if len(raster) != want:"
CLAIMED_GEOMETRY_LABEL = '        row["measured"]["geometry"] = ('
CHUNK_LOOKUP_GUARD = "    if strangers:"


class ZZZProofSurface(unittest.TestCase):
    """The declared proof surface, stated so a reader can see what it is blind
    to — and REFUSING rather than skipping, because a suite that greens without
    exercising what it exists to exercise is this row's central failure wearing
    a green tick."""

    def test_zzz_the_proof_surface_is_declared_and_its_blind_spots_named(self):
        self.assertTrue(DONE_LINE.is_file())
        statement = """
S476 PROOF SURFACE — WHAT THIS SUITE DRIVES, AND WHAT IT IS BLIND TO.

DRIVEN, END TO END, THROUGH THE REAL CLIs:
  * `done-line.py observe` against a real run root, with REAL PNG bytes whose
    IHDR this module parses (`png()` from S471's suite, reused rather than
    re-invented) and with a real non-image file for the refusal controls.
  * THE ADVERSARY'S THREE HAND-BUILT PNGs, byte for byte: 60 bytes of raw junk
    in a complete chunk table, 69 bytes whose IDAT is a VALID zlib stream of the
    wrong length (the one with no tell on either surface), and a genuinely valid
    1280x800 raster as the must-not-change control.
  * `standup.py --run` and `standup.py --mission`, reading the published
    `index.html` off disk.
  * `ech.sh report`, reading the written HTML off disk.
  * `done-line.py recheck` — the real chunk gate — with and without an
    observation on disk, for the detector-never-a-target control.
  * `progress-beat.py:needs_you_signature` on the real item list, for the
    dedupe control, plus a byte comparison of the file itself against a
    pristine `git archive HEAD` tree.

BLIND SPOTS, NAMED:
  * THE LAYER. This session changes a RECORD and three TEXT/HTML renderers. It
    does not change what a page looks like in a browser, so no browser harness
    is owed; the HTML is asserted as bytes in the published artefact, which is
    the layer the change is in. It CANNOT tell you the card looks right.
  * IT CANNOT MAKE AN ORCHESTRATOR LOOK. This channel records a look and
    refuses a fabricated one; nothing here obliges an orchestrator to open the
    product at all. `done-line.py due` chases a missing CHUNK look; a missing
    ORCHESTRATOR look is chased by nothing, and that is out of scope.
  * THE EVIDENCE IS STILL THE ORCHESTRATOR'S OWN. A real screenshot of the
    WRONG PAGE, with an honest-sounding observation, is indistinguishable here
    from a real screenshot of the right one. The floor is that the artefact
    EXISTS, PARSES AS AN IMAGE and MATCHES ITS OWN DECLARATION — not that it
    depicts what it says. A referee that decided otherwise would be Number One.
  * THE ACTION SEQUENCE IS DATA THE ORCHESTRATOR WRITES. `check_actions` holds
    its SHAPE (contiguous, keyed, each step saying what was expected and what
    was observed); it cannot witness the driving.
  * ⚠ ONLY PNG GETS A DECODED GUARANTEE, AND THIS SUITE SAYS SO RATHER THAN
    IMPLYING OTHERWISE. A PNG's pixel data is inflated and must come to exactly
    the raster its IHDR implies, so its dimensions are MEASURED. For JPEG, GIF
    and WEBP the wholeness check is STRUCTURAL — markers, scan data, image
    descriptors, trailers — the bitstream is not decoded, and a hand-built JPEG
    claiming 1280x800 with 60 bytes of scan data is accepted. Both surfaces
    label those figures "claimed by the file's header, not decoded", which is
    the guarantee, not a workaround for it. A full JPEG/VP8 decoder is not in
    the stdlib and building one was out of scope for this round.
  * ⚠ `opened` IS CHECKED AGAINST CHUNK IDS ONLY. A chunk id has the factory's
    own fixed shape (`M` + digits) and is looked up in the run's own scope. A
    MISSION id has no fixed shape, so an invented `mission m-core` in the prose
    is not detected — and neither is a row that names a chunk this run DOES
    have and then lies about it. The NOT-A-VERDICT frame is the answer to both,
    and refereeing the prose would be Number One.
"""
        self.assertIn("BLIND SPOTS, NAMED", statement)
        print(statement)


if __name__ == "__main__":
    unittest.main(verbosity=2)
