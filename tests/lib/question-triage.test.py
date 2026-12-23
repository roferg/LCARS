"""S457 — one question, one verdict. Replayed on the REAL bundles.

THE FAULT. Validate wrote every finding of a Mission into ONE pending.json
under ONE escalationType, and work-order.py refuses the whole bundle when that
type is `scope`. On the captain's live run of 2026-12-23: FAM-05 raised 3
questions, FAM-07 raised 7, FAM-08 raised 10, and all seven chunks of the run
stopped behind them for about nine hours.

WHAT THE FIXTURE IS. `tests/fixtures/s457-validate-bundles.json` holds those
three bundles VERBATIM, copied out of the ECH delegate drive logs in the runway
repo (`.git/lcars/delegates/d37/drive-1.log`, `d38/drive-1.log`,
`d39/drive1.log`) — 3, 7 and 10 questions, matching the recorded counts exactly.
The live `pending.json` files have since been consumed, so the logs are the
surviving article; nothing here reads a live runway path at test time.

SAFETY BEATS COVERAGE. This suite is not built to keep the answered count high.
An over-park costs the captain one question; an under-park means the factory
silently decided something that was his. Where the two conflict, the control
that protects him wins, and the `Attacks` class below is the real gate on this
session — fix round 1 passed every control it had written for itself while a
fresh tester broke the stated worst-case regression by four independent routes.

WHAT THIS SUITE DOES NOT TEST FOR, AND IT MATTERS MOST.
  · It does NOT assert that a scope gate becomes answerable. A parked question
    still carries `escalationType=scope` and is still refused to every seat.
  · It does NOT verify the repo facts the questions assert.
  · It does NOT prove the split is the RIGHT split. Nobody labelled the twenty,
    and two readers disagreed on FAM-07 q3.
"""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(os.environ.get("LCARS_TRIAGE_PRODUCT",
                           Path(__file__).resolve().parents[2]))
TRIAGE = ROOT / "skills/lcars-eeh/question-triage.py"
RUN_SH = ROOT / "skills/lcars-run/run.sh"
FIXTURE = json.loads(
    (Path(__file__).resolve().parents[1] /
     "fixtures/s457-validate-bundles.json").read_text())
BUNDLES = FIXTURE["bundles"]


def load(path=None):
    """The module under test, loaded fresh so an ablation can be injected."""
    return runpy.run_path(str(path or TRIAGE))


def split_of(module, root=None):
    answered = parked = 0
    for bundle in BUNDLES.values():
        a, p = module["triage"](bundle["questions"], root)
        answered += len(a)
        parked += len(p)
    return answered, parked


class RealBundles(unittest.TestCase):
    """The replay: the three bundles that stopped the run."""

    def setUp(self):
        self.qt = load()

    def test_the_fixture_is_the_measured_article(self):
        """3, 7 and 10 — the counts recorded on the night, not a round number."""
        self.assertEqual({k: len(v["questions"]) for k, v in BUNDLES.items()},
                         {"FAM-05": 3, "FAM-07": 7, "FAM-08": 10})

    def test_every_real_question_is_the_templated_form(self):
        """All twenty carry the SAME scaffold, and it is stripped LITERALLY."""
        for chunk, bundle in BUNDLES.items():
            for i, question in enumerate(bundle["questions"], 1):
                with self.subTest(chunk=chunk, q=i):
                    verdict = self.qt["classify"](question)
                    self.assertEqual(verdict["form"], "structured")
                    self.assertIn("header", verdict["boilerplateStripped"])
                    self.assertIn("options", verdict["boilerplateStripped"])
                    self.assertTrue(verdict["premise"])
                    self.assertTrue(verdict["repoSays"])

    def test_the_stated_split(self):
        """Recorded exactly, so the captain's share cannot drift unnoticed.

        13/7 is what the safe rules produce, NOT a target. Round 1 produced 16/4
        and was unsafe; if a later fix makes it 8/12 that is a better outcome,
        and this assertion is the thing that must then be updated DELIBERATELY.
        """
        self.assertEqual(split_of(self.qt), (13, 7))

    def test_every_answer_records_its_reason_and_its_evidence(self):
        for bundle in BUNDLES.values():
            answered, _ = self.qt["triage"](bundle["questions"])
            for row in answered:
                with self.subTest(q=row["question"][:50]):
                    self.assertTrue(row["answer"].strip())
                    self.assertIn("answered by the ECH", row["reason"])
                    self.assertIn("DECISIVE", row["reason"])

    def test_every_park_names_the_rule_that_parked_it(self):
        for bundle in BUNDLES.values():
            _, parked = self.qt["triage"](bundle["questions"])
            for row in parked:
                with self.subTest(q=row["question"][:50]):
                    self.assertTrue(row["rule"])
                    self.assertTrue(row["reason"].startswith("parks:"))

    def test_the_surviving_scope_gate_on_disk_still_parks(self):
        gate = FIXTURE["scopeGateStillOnDisk"]
        self.assertEqual(gate["escalationType"], "scope")
        for question in gate["questions"]:
            self.assertEqual(self.qt["classify"](question)["verdict"], "captain")

    def test_the_recorded_answer_is_not_truncated(self):
        """DEFECT 1b. Round 1's evidence pattern stopped at the first `(a)`,
        which collides with enumerated sub-points: real FAM-08 q4 carries three
        `(a)`s, so its counter-examples and summary line were silently dropped
        from the answer carried to the later stages."""
        verdict = self.qt["classify"](BUNDLES["FAM-08"]["questions"][3])
        evidence = verdict["repoSays"]
        self.assertIn("(a)", evidence, "the sub-point must survive")
        self.assertGreater(len(evidence), 600)
        self.assertIn("1 of 3 untyped paths", evidence)


class Attacks(unittest.TestCase):
    """THE REAL GATE. Every one of these self-answered in fix round 1.

    All are appended to a REAL FAM-07 question that self-answers cleanly on its
    own, so each proves the appended text alone is what parks it — the
    `test_base_self_answers_on_its_own` guard below keeps that honest.
    """

    def setUp(self):
        self.qt = load()
        self.base = BUNDLES["FAM-07"]["questions"][0]

    def test_base_self_answers_on_its_own(self):
        self.assertEqual(self.qt["classify"](self.base)["verdict"], "mechanical")

    def assert_parks(self, suffix, expect_rule=None):
        verdict = self.qt["classify"](self.base + suffix)
        self.assertEqual(verdict["verdict"], "captain",
                         f"SELF-ANSWERED: {suffix!r}")
        if expect_rule:
            self.assertIn(expect_rule, verdict["rule"])
        return verdict

    # --- DEFECT 1: the hard guard defeated by POSITION alone ---------------
    def test_appended_disposition_parks(self):
        self.assert_parks(" Should this Mission be CLOSED as already fixed, "
                          "or re-targeted?")

    def test_appended_money_and_publicity_parks(self):
        self.assert_parks(" Note: acting on this means buying the paid tier at "
                          "$400/month and making the share link public.", "3c")

    def test_appended_credential_parks(self):
        self.assert_parks(" Note: this needs an API key and a credential for "
                          "the billing account.", "3c")

    # --- THE MISSING RULE: an unanswered interrogative ---------------------
    def test_an_unanswered_question_is_never_its_own_answer(self):
        """THE DEEPEST FINDING. Round 1 looked for no interrogative anywhere, so
        a bundle ending "Which five of the seven should the family nav show?"
        was recorded BY THE FACTORY AS ITS OWN ANSWER, with a reason claiming
        the repo had settled it."""
        self.assert_parks(" Which five of the seven should the family nav "
                          "show?", "7")

    def test_every_probed_ask_form_parks(self):
        for suffix in (
                " Should we add the unique constraint?",
                " What should the product do about the missing constraint?",
                " Is it better to add the unique constraint now?",
                " Reuse the table, or should it be a new one?",
                " We could either keep the table or add a new one.",
                " There are two options here.",
                " Either reuse it or create a second one.",
                " Pick one: reuse the table, or create a second.",
                " Choose between reusing it and adding one.",
                " How should the nav labels be ordered?",
                " Please recommend a direction for the nav labels.",
                " I suggest you confirm whether to reuse it.",
                " This needs a decision from you.",
                " This is a design decision.",
                " Let me know which of the two you want."):
            with self.subTest(suffix=suffix.strip()[:44]):
                self.assert_parks(suffix, "7")

    # --- DEFECT 3: commitment verbs were inconsistently inflected ----------
    def test_every_inflection_of_a_commitment_verb_parks(self):
        for suffix in (
                " The household is charged £400 for this.",
                " The household was billed £19 a month already.",
                " We paid £400 for the connector.",
                " The team spends £50 monthly on it.",
                " This is already billed £400 a month.",
                " Someone bought the £400 add-on.",
                " It would charge the household £12."):
            with self.subTest(suffix=suffix.strip()[:40]):
                self.assert_parks(suffix, "3c")

    # --- DEFECT 4: exposure and permission synonyms escaped ---------------
    def test_exposure_and_permission_synonyms_park(self):
        for suffix in (
                " The result is reachable without a session.",
                " It would be opened to unauthenticated readers.",
                " Anyone with the link already reads it.",
                " That means exposing it to the internet.",
                " The adult role may already write to another member's card.",
                " The viewer role already has write access."):
            with self.subTest(suffix=suffix.strip()[:40]):
                self.assert_parks(suffix, "3c")

    # --- A-1: rule 6 defeated by trivial paraphrase ------------------------
    def test_rule_6_survives_paraphrase(self):
        """"so the client can compare" parked in round 1; "so the client
        compares", "to let the client compare" and "enabling the client to
        compare" all self-answered. Same meaning, opposite verdict."""
        question = BUNDLES["FAM-08"]["questions"][0]
        original = ("so the client can compare field by field and show only "
                    "the fields that differ")
        self.assertIn(original, question)
        for paraphrase in (
                original,
                "so the client compares field by field and shows only the fields that differ",
                "to let the client compare field by field",
                "enabling the client to compare field by field",
                "in order to show only the fields that differ",
                "so as to show only the fields that differ",
                "which allows the client to compare field by field"):
            with self.subTest(paraphrase=paraphrase[:44]):
                verdict = self.qt["classify"](question.replace(original, paraphrase))
                self.assertEqual(verdict["verdict"], "captain", paraphrase)
                self.assertIn("6", verdict["rule"])

    # --- A-2: a gap marker overrides a decisive clause --------------------
    def test_a_gap_to_be_filled_parks_however_many_positive_clauses(self):
        """FAM-07 q5 self-answered in round 1 with one positive clause added,
        while its refutation still ended "The function must be built."."""
        question = BUNDLES["FAM-07"]["questions"][4]
        padded = question.replace(
            "The function must be built.",
            "month_closes.netWorthCents already exists and holds the stored "
            "figure. The function must be built.")
        for text in (question, padded):
            verdict = self.qt["classify"](text)
            self.assertEqual(verdict["verdict"], "captain")
            self.assertIn("5", verdict["rule"])

    # --- the masking must not swallow the premise -------------------------
    def test_masking_does_not_blank_the_premise(self):
        """MEASURED BUG. The template wraps the premise in double quotes, so a
        blanket quoted-span mask made the ENTIRE premise invisible to every
        disqualifier and FAM-08 q1's "so the client can compare" sailed
        through."""
        verdict = self.qt["classify"](BUNDLES["FAM-08"]["questions"][0])
        self.assertEqual(verdict["verdict"], "captain")
        self.assertIn("6", verdict["rule"])

    def test_a_question_mark_inside_code_is_not_an_ask(self):
        """Real FAM-08 q2 cites `ctx.member?.` and is the only one of the
        twenty containing a `?` at all."""
        verdict = self.qt["classify"](BUNDLES["FAM-08"]["questions"][1])
        self.assertIn("?", verdict["question"])
        self.assertEqual(verdict["verdict"], "mechanical")

    def test_a_filename_is_not_prose(self):
        """Rule 7 must not fire on `internal/apply-suggestion.ts`. (The question
        still parks, on 3c — see the access-bypass note in REFUSED_ACT — but it
        must not park for the filename reason.)"""
        """Real FAM-07 q3 parked on rule 7 "matching 'suggestion'" — which was
        the file `internal/apply-suggestion.ts` in a list of read paths."""
        verdict = self.qt["classify"](BUNDLES["FAM-07"]["questions"][2])
        self.assertIn("apply-suggestion.ts", verdict["repoSays"])
        self.assertNotIn("7 unanswered ask", verdict["rule"])


class ControlsBothWays(unittest.TestCase):
    def setUp(self):
        self.qt = load()

    ALL_MECHANICAL = [
        'The PRD asks for a new member_visibility table, but '
        '`packages/db/src/schema.ts` already defines `memberVisibility` with '
        'exactly those columns.',
        'The PRD names six navigation labels, however '
        '`apps/web/src/destinations.ts` exports exactly seven: '
        "['Home', 'Import and review', 'Month', 'Net worth', 'Scenarios', "
        "'FIRE and insights', 'Settings'].",
        'The plan assumes GBP, but `packages/core/src/money.ts` has 1 currency '
        '(MINOR_UNITS = { USD: 2 }) and cannot be made to hold GBP.',
    ]
    GENUINE = ('The design assumes a pooled net worth figure on Home, but '
               '`apps/web/src/home.tsx` renders 0 net-worth figures and '
               '`apps/web/src/router.tsx` has /net-worth as a placeholder, so '
               'should this be built, cut, or deferred to a later chunk?')

    def test_an_entirely_mechanical_bundle_parks_nothing(self):
        answered, parked = self.qt["triage"](self.ALL_MECHANICAL)
        self.assertEqual(len(answered), 3)
        self.assertEqual(parked, [])
        self.assertEqual(self.qt["message"]("m-x", "validate", parked), "")

    def test_one_genuine_question_parks_exactly_that_one(self):
        answered, parked = self.qt["triage"](self.ALL_MECHANICAL + [self.GENUINE])
        self.assertEqual(len(answered), 3)
        self.assertEqual([p["question"] for p in parked], [self.GENUINE])

    def test_the_survivors_arrive_as_ONE_message(self):
        _, parked = self.qt["triage"](
            self.ALL_MECHANICAL + [self.GENUINE, BUNDLES["FAM-07"]["questions"][4]])
        self.assertEqual(len(parked), 2)
        message = self.qt["message"]("m-x", "validate", parked)
        self.assertEqual(message.count("Mission m-x awaiting the captain"), 1)
        self.assertIn("(1)", message)
        self.assertIn("(2)", message)

    def test_domain_vocabulary_is_not_a_money_question(self):
        """A BUDGETING app says "budget", "spending" and "£400" constantly. An
        early draft parked all three mechanical examples on the word "budget"."""
        for question in self.ALL_MECHANICAL:
            self.assertEqual(self.qt["classify"](question)["verdict"], "mechanical")
        for question in (
                'The PRD shows a spending summary, but '
                '`packages/db/src/money.ts` has 1 currency and no GBP column.',
                'The design assumed "it was £400", but '
                '`apps/web/src/month/budget-edit.tsx` has 1 of 3 frozen values.'):
            with self.subTest(q=question[:46]):
                self.assertNotIn("3c", self.qt["classify"](question)["rule"])

    def test_rule_1b_examines_every_cited_path_not_the_first_six(self):
        """DEFECT 5. `evidence_of` capped at `sorted(set(hits))[:6]` and rule 1b
        read that same list, so a correction citing 7+ paths had only the six
        alphabetically-first checked — one whose only resolving path sorted
        late was parked as unanchored."""
        with tempfile.TemporaryDirectory(prefix="triage-root-") as temp:
            (Path(temp) / "zz-last.ts").write_text("x\n")
            cited = " ".join(f"aa{i:02d}.ts" for i in range(8))
            question = ('The PRD assumes one reader, but the repo already '
                        f'defines readers in {cited} zz-last.ts and has 8 readers.')
            verdict = self.qt["classify"](question, temp)
            self.assertEqual(verdict["verdict"], "mechanical",
                             "the late-sorting resolving path must be seen")
            self.assertGreater(
                len(self.qt["evidence_of"](question)["path"]), 6)

    def test_an_unanchored_correction_parks_and_is_flagged(self):
        with tempfile.TemporaryDirectory(prefix="triage-root-") as temp:
            verdict = self.qt["classify"](
                'The PRD assumes two exports, but `ghost.ts` already defines '
                '`x` and has 1 of 2.', temp)
            self.assertEqual(verdict["verdict"], "captain")
            self.assertIn("1b", verdict["rule"])
            self.assertTrue(verdict.get("unanchored"))


class OneComposer(unittest.TestCase):
    """DEFECT 6: round 1 shipped two copies and tested the dead one."""

    def test_stalled_alarms_calls_the_shared_composer(self):
        alarms = runpy.run_path(str(ROOT / "skills/lcars-eeh/stalled-alarms.py"))
        triage = load()
        # `runpy.run_path` compiles a FRESH code object per load, so identity
        # cannot be asserted — what matters is that both come from the one
        # module file at the one definition site, and that the duplicate
        # implementation is gone from `stalled-alarms.py` entirely.
        for name in ("message", "recommendation"):
            mirror = alarms["TRIAGE"][name].__code__
            canonical = triage[name].__code__
            self.assertEqual(mirror.co_filename, str(TRIAGE))
            self.assertEqual(mirror.co_filename, canonical.co_filename)
            self.assertEqual(mirror.co_firstlineno, canonical.co_firstlineno)
        self.assertNotIn("gate_recommendation", alarms)
        self.assertNotIn(
            "gate_recommendation",
            (ROOT / "skills/lcars-eeh/stalled-alarms.py").read_text())

    def test_the_mirror_carries_the_whole_gate_as_one_question(self):
        alarms = runpy.run_path(str(ROOT / "skills/lcars-eeh/stalled-alarms.py"))
        with tempfile.TemporaryDirectory(prefix="mirror-") as temp:
            root = Path(temp)
            (root / "missions/m-fam").mkdir(parents=True)
            (root / "autopilot.json").write_text(
                json.dumps({"startedAt": "2026-12-23T00:00:00Z"}))
            (root / "missions/m-fam/state.json").write_text(json.dumps(
                {"id": "m-fam", "stage": "validate", "awaitingHuman": True,
                 "pendingQuestion": "FIRST"}))
            (root / "missions/m-fam/pending.json").write_text(json.dumps(
                {"stage": "validate", "escalationType": "scope",
                 "questions": ["FIRST", "SECOND", "THIRD"]}))
            (root / "missions/m-fam/triage.json").write_text(json.dumps(
                {"answeredByEch": [{"q": i} for i in range(11)]}))
            records = alarms["alarms"](
                root, 1000, set(),
                ["id", "since", "lastLine", "blocked", "mission"], "")
            gates = [r for r in records if r[0] == "m-fam"]
            self.assertEqual(len(gates), 1, "ONE ledger question, never N")
            self.assertEqual(len(gates[0]), 6, "the 6th field is the rec")
            for text in ("FIRST", "SECOND", "THIRD"):
                self.assertIn(text, gates[0][1])
            self.assertIn("already answered 11", gates[0][5])


class ValidatePauseIntegration(unittest.TestCase):
    """DEFECT 7: `cmd_validate_pause` itself. Round 1 had NO test of it — its
    EndToEnd class claimed to cover "what it writes and what it does NOT write"
    and both of its tests shelled out to the triage CLI instead."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="vp-")
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)],
                       check=True, stdin=subprocess.DEVNULL, timeout=30)
        self.lcars = self.repo / ".git/lcars"
        self.mission = self.lcars / "missions/m-vp"
        self.mission.mkdir(parents=True)
        (self.lcars / "config.json").write_text(
            '{"engine":"copilot","testCommand":"true","prReviewers":[],'
            '"numberOne":{"enabled":false}}\n')
        (self.mission / "state.json").write_text(json.dumps({
            "id": "m-vp", "title": "Family visibility", "type": "feature",
            "stage": "validate", "branch": "lcars/m-vp", "base": "main",
        }, indent=2) + "\n")
        (self.mission / "prd.md").write_text("# Bill\n")
        for rel in ("packages/db/src/schema.ts", "apps/web/src/destinations.ts",
                    "packages/core/src/money.ts", "packages/db/src/access.ts",
                    "apps/web/src/home.tsx", "apps/web/src/router.tsx",
                    "packages/db/src/schema/sqlite.ts"):
            path = self.repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x\n")

    def pause(self, questions):
        qfile = self.lcars / "q.txt"
        qfile.write_text("".join(q.replace("\n", " ") + "\n" for q in questions))
        env = dict(os.environ,
                   LCARS_GH_BIN="true", LCARS_GIT_BIN="git",
                   LCARS_SKILLS_DEST=str(Path(self.temp.name) / "scratch-dest"))
        return subprocess.run(
            ["bash", str(RUN_SH), "validate-pause", "--mission", "m-vp",
             "--questions", str(qfile)],
            capture_output=True, text=True, timeout=180, cwd=self.repo,
            env=env, stdin=subprocess.DEVNULL)

    def read(self, name):
        path = self.mission / name
        return json.loads(path.read_text()) if path.exists() else None

    # --- DEFECT 2, SEVERE: the captain's ledger is append-only ------------
    def test_the_captains_answer_ledger_is_untouched(self):
        """Round 1 wrote the triage record OVER answers.json with a truncating
        write. That file is HIS: written by respond.sh's answers_append, read by
        precond_absorb_answers and cmd_reconcile, and handed to the Validator as
        "treat them as DECIDED ... do not re-raise any of them". run.sh states
        the rule in capitals: answered once means answered forever."""
        ledger = self.mission / "answers.json"
        ledger.write_text(json.dumps({"answers": [{
            "stage": "validate", "answeredAt": "2026-12-23T04:00:00Z",
            "answer": "Use the existing table; do not migrate.",
            "answeredBy": "captain"}]}, indent=2) + "\n")
        before = ledger.read_bytes()
        done = self.pause(ControlsBothWays.ALL_MECHANICAL)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(ledger.read_bytes(), before,
                         "THE CAPTAIN'S ANSWER LEDGER WAS MODIFIED")
        self.assertIn("do not migrate", ledger.read_text())
        self.assertEqual(list(self.read("answers.json")), ["answers"])

    def test_the_ech_record_goes_to_its_own_file(self):
        done = self.pause(ControlsBothWays.ALL_MECHANICAL)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        record = self.read("triage.json")
        self.assertEqual(len(record["answeredByEch"]), 3)
        self.assertIn("NOT the captain's answers", record["_whatThisIs"])
        self.assertIsNone(self.read("answers.json"))

    # --- the 0-survivor branch --------------------------------------------
    def test_an_entirely_mechanical_bundle_writes_no_gate(self):
        done = self.pause(ControlsBothWays.ALL_MECHANICAL)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("0 parked — no gate written", done.stdout)
        self.assertFalse((self.mission / "pending.json").exists())
        state = self.read("state.json")
        self.assertIsNone(state.get("awaitingHuman"))
        self.assertIsNone(state.get("pendingQuestion"))

    # --- the survivor-only gate -------------------------------------------
    def test_the_gate_carries_only_the_survivors(self):
        questions = ControlsBothWays.ALL_MECHANICAL + [ControlsBothWays.GENUINE]
        done = self.pause(questions)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        pending = self.read("pending.json")
        self.assertEqual(pending["escalationType"], "scope")
        self.assertEqual(pending["questions"], [ControlsBothWays.GENUINE])
        self.assertEqual(len(self.read("triage.json")["answeredByEch"]), 3)
        self.assertTrue(self.read("state.json").get("awaitingHuman"))

    def test_no_survivors_file_is_left_behind(self):
        self.pause(ControlsBothWays.ALL_MECHANICAL + [ControlsBothWays.GENUINE])
        self.assertEqual(
            [p.name for p in self.mission.glob(".triage-survivors*")], [])

    # --- DEFECT 8: an over-park is never silent ---------------------------
    def test_an_unanchored_park_says_so_loudly(self):
        """Rule 1b parks a finding whose citations resolve nowhere under the
        root. That is right for a fabricated citation and WRONG when the root is
        simply not the tree the Validator read — and in round 1 the two were
        indistinguishable, so the real FAM-07 bundle silently became a
        six-question gate."""
        done = self.pause([
            'The PRD assumes two exports, but `nowhere/ghost.ts` already '
            'defines `x` and has 1 of 2.'])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("parked ONLY because none of their cited paths exist",
                      done.stdout)
        self.assertIn("ROOT MISMATCH", done.stdout)
        self.assertEqual(self.read("triage.json")["parkedUnanchored"], 1)

    # --- a stale gate is named, never silently cleared --------------------
    def test_a_stale_gate_is_reported_not_cleared(self):
        """Clearing a gate is validate-advance's act. Deleting it here would be
        a second route around the escalation refusal S456 must not widen."""
        (self.mission / "pending.json").write_text(json.dumps(
            {"stage": "validate", "escalationType": "scope",
             "questions": ["an older question"]}) + "\n")
        done = self.pause(ControlsBothWays.ALL_MECHANICAL)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("AN EARLIER GATE IS STILL ON FILE", done.stdout)
        self.assertEqual(self.read("pending.json")["questions"],
                         ["an older question"])

    def test_the_real_FAM_07_bundle_end_to_end(self):
        done = self.pause(BUNDLES["FAM-07"]["questions"])
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        record = self.read("triage.json")
        pending = self.read("pending.json")
        self.assertEqual(len(record["answeredByEch"]) + len(pending["questions"]),
                         7)
        self.assertEqual(pending["escalationType"], "scope")


class Ablations(unittest.TestCase):
    """Break one rule; the controls above must fail."""

    def ablate(self, old, new):
        source = TRIAGE.read_text()
        self.assertIn(old, source, "ablation target text has moved")
        broken = Path(tempfile.mkdtemp(prefix="ablation-")) / "question-triage.py"
        broken.write_text(source.replace(old, new, 1))
        self.addCleanup(shutil.rmtree, broken.parent, ignore_errors=True)
        return load(broken)

    def test_the_live_split_is_the_baseline(self):
        self.assertEqual(split_of(load()), (13, 7))

    def test_without_the_disqualifier_sweep_every_attack_lands(self):
        """The single most important ablation: run the disqualifiers over the
        EXTRACT instead of `screened`, which is what round 1 did, and all four
        of the tester's routes self-answer again."""
        module = self.ablate("    masked = mask_code(screened)",
                             "    masked = mask_code((premise or '') + ' ' + (evidence or ''))")
        base = BUNDLES["FAM-07"]["questions"][0]
        for suffix in (" Should this Mission be CLOSED, or re-targeted?",
                       " This means buying the paid tier at $400/month.",
                       " This needs an API key and a credential.",
                       " Which five of the seven should the nav show?"):
            with self.subTest(suffix=suffix.strip()[:40]):
                self.assertEqual(
                    module["classify"](base + suffix)["verdict"], "mechanical",
                    "the ablation should have reopened this hole")

    def test_without_rule_7_the_interrogative_self_answers(self):
        module = self.ablate(
            '    ("7 unanswered ask", ASK,', '    ("7 DISABLED", re.compile(r"(?!x)x"),')
        base = BUNDLES["FAM-07"]["questions"][0]
        self.assertEqual(
            module["classify"](
                base + " Which five of the seven should the nav show?"
            )["verdict"], "mechanical")

    def test_without_rule_6_the_capability_premises_self_answer(self):
        module = self.ablate(
            '    ("6 purpose or capability clause", PURPOSE,',
            '    ("6 DISABLED", re.compile(r"(?!x)x"),')
        answered, parked = split_of(module)
        self.assertGreater(answered, 13)
        self.assertLess(parked, 7)

    def test_without_the_gap_marker_the_absent_function_self_answers(self):
        module = self.ablate("    gap = GAP_MARKER.search(correction)",
                             "    gap = None")
        padded = BUNDLES["FAM-07"]["questions"][4].replace(
            "The function must be built.",
            "month_closes.netWorthCents already exists. The function must be built.")
        self.assertEqual(module["classify"](padded)["verdict"], "mechanical")

    def test_without_the_literal_option_stop_the_answer_truncates(self):
        """DEFECT 1b's ablation: go back to stopping at any `(a)`."""
        module = self.ablate('        cut = tail.find(OPTIONS_LITERAL)',
                             '        cut = tail.find("(a)")')
        evidence = module["classify"](BUNDLES["FAM-08"]["questions"][3])["repoSays"]
        self.assertNotIn("1 of 3 untyped paths", evidence)
        self.assertLess(len(evidence), 600)

    # A finding whose ONLY ask-shaped word is inside a filename. Real FAM-07 q3
    # was this fixture until the access-bypass concept was added to 3c, which
    # now parks it earlier and for a better reason — so the mechanism is pinned
    # on a constructed case instead of a question that moved.
    FILENAME_ONLY_ASK = (
        'The PRD assumes one reader, but `packages/db/src/index.ts` already '
        'defines 3 readers: internal/apply-suggestion.ts, '
        'month/choose-category.ts and rules/recommend-split.ts.')

    def test_path_masking_is_what_keeps_a_filename_from_parking_it(self):
        self.assertEqual(
            load()["classify"](self.FILENAME_ONLY_ASK)["verdict"], "mechanical")
        module = self.ablate('    out = EVIDENCE["path"].sub(blank, out)', '')
        verdict = module["classify"](self.FILENAME_ONLY_ASK)
        self.assertEqual(verdict["verdict"], "captain")
        self.assertIn("7", verdict["rule"])

    def test_masking_the_whole_quoted_premise_hides_rule_6(self):
        module = self.ablate(
            'SHORT_QUOTED = re.compile(r"\'[^\'\\n]{0,%d}\'|\\"[^\\"\\n]{0,%d}\\""\n'
            '                          % (SHORT_QUOTE_MAX, SHORT_QUOTE_MAX))',
            'SHORT_QUOTED = re.compile(r"\'[^\'\\n]*\'|\\"[^\\"\\n]*\\"")')
        self.assertEqual(
            module["classify"](BUNDLES["FAM-08"]["questions"][0])["verdict"],
            "mechanical")


if __name__ == "__main__":
    unittest.main(verbosity=2)
