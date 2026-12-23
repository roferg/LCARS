"""S456 — a scope gate names the door that works, on a disposable target.

THE FAULT, AS MEASURED ON THE LIVE RUN (row 62, F58/F64/F65). A Validate scope
gate was named by three surfaces — the ECH authority refusal, the Mission's own
`pending.json`, and `respond.sh show` — and every one of them pointed at
`respond.sh answer`, which `work-order.py`'s escalation check refuses for the
main ECH, for every seat, and for the captain. The door that WORKS,
`run.sh validate-advance`, was named nowhere. Three seats burned a run each on
the refused command; seven chunks sat parked for about nine hours.

WHAT THIS SUITE DOES NOT TEST FOR. It never asserts that a scope gate becomes
answerable. The refusal is CORRECT and the controls here pin it in both
directions: the remedy gets a seat through, and `respond.sh answer` is STILL
refused — to main, to the owning seat, and to an unknown one.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get("LCARS_SCOPE_GATE_PRODUCT",
                           Path(__file__).resolve().parents[2]))

# The literal command line every surface must print, and the four headings the
# plan file it names must carry. Asserted as TEXT, because what failed on the
# live run was text a seat had to read and type.
DOOR = ("lcars-ech exec lcars-run/run.sh validate-advance "
        "--mission m-gate --plan <plan.md>")
HEADINGS = ("# Validated Plan", "## Synthesis", "## Decisions", "## Rationale")


class ScopeGate(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="scope-gate-")
        self.addCleanup(self.temp.cleanup)
        # The product under test. Swapped for a pruned COPY by product_without();
        # the real checkout is never modified by this suite.
        self.product = ROOT
        self.repo = Path(self.temp.name).resolve() / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)],
                       check=True, stdin=subprocess.DEVNULL, timeout=20)
        self.lcars = self.repo / ".git/lcars"
        self.mission = self.lcars / "missions/m-gate"
        self.mission.mkdir(parents=True)
        self.state = self.mission / "state.json"
        self.state.write_text(json.dumps({
            "id": "m-gate", "title": "Bill the screen", "type": "feature",
            "stage": "validate", "branch": "lcars/m-gate", "base": "main",
        }, indent=2) + "\n")
        (self.mission / "prd.md").write_text("# Bill\n\n**Goal:** One screen.\n")
        (self.lcars / "config.json").write_text(
            '{"engine":"copilot","testCommand":"true","prReviewers":[],'
            '"numberOne":{"enabled":false}}\n')
        self.order = {"id": "job-row62", "merge_policy": "merge",
                      "ceiling_policy": "ask"}
        (self.mission / "work-order.json").write_text(json.dumps(self.order))
        # The seat that is standing in front of the gate: an OPEN delegate that
        # owns this Mission, built from the same two marker files
        # `lcars_chunk_seat_open` reads, so `pickup` lets it drive.
        self.ap = self.lcars / "autopilot.json"
        self.record = {
            "spec": "row62", "scope": ["C01"],
            "missions": {"C01": {"id": "m-gate"}},
            "units": {"C01": {"tier": "T1", "tierWhy": "one owner"}},
            "delegates": {"d1": {"id": "d1", "unit": "C01", "mission": "m-gate",
                                 "mintedBy": "main", "depth": 1}},
            "drivers": {}, "workOrder": dict(self.order),
            "testCommand": "true",
        }
        self.save()
        seat = self.lcars / "delegates/d1"
        seat.mkdir(parents=True)
        (seat / "BRIEF.md").write_text("export LCARS_ECH_AS=d1\n")
        (seat / "OPEN").write_text("")
        self.fake = self.repo / "fake"
        self.fake.write_text("#!/usr/bin/env bash\nexit 0\n")
        self.fake.chmod(0o755)
        self.shim_log = self.repo / "engine.log"
        self.addCleanup(self.no_engine)

    def no_engine(self):
        self.assertFalse(self.shim_log.exists() and self.shim_log.read_text(),
                         "SPEND FUSE: an engine was invoked")

    # --- hiding ONE product file, without ever touching the real tree -------
    # The partial-install tests need `gate-door.py` / `gate-mirror.py` absent.
    # Renaming them in the checkout would mutate the product under a live ECH and
    # race every other suite, so instead the whole 7MB skills tree is copied into
    # this test's own temp dir and the one file is removed from the COPY.
    @contextmanager
    def product_without(self, relative):
        copy = Path(self.temp.name) / ("product-" + Path(relative).name)
        if not copy.exists():
            copy.mkdir()
            shutil.copytree(ROOT / "skills", copy / "skills", symlinks=True)
        missing = copy / relative
        self.assertTrue(missing.is_file(), f"{relative} should exist to be hidden")
        missing.unlink()
        previous, self.product = self.product, copy
        try:
            yield
        finally:
            self.product = previous

    def door_hidden(self):
        return self.product_without("skills/lcars-eeh/gate-door.py")

    def mirror_hidden(self):
        return self.product_without("skills/lcars-eeh/gate-mirror.py")

    # --- the planted gate, written the way validate-pause writes it ---------
    def plant(self, escalation="scope", question="Does C01 cover billing?",
              stage="validate"):
        """The REAL record: pending.json + the two state fields, plus the
        run-level question the ECH raises for the same gate."""
        state = json.loads(self.state.read_text())
        state.update(stage=stage, awaitingHuman=True,
                     pendingQuestion=question)
        self.state.write_text(json.dumps(state, indent=2) + "\n")
        (self.mission / "pending.json").write_text(json.dumps({
            "stage": stage, "escalationType": escalation,
            "questions": [question],
        }, indent=2) + "\n")
        # THE SECOND RECORD. `mission` is the CHUNK key here, which is the shape
        # the live run had: q3/q5/q6 were raised against C01-style keys, the
        # captain answered them at the run level, and the Mission mirror stayed
        # set — so nothing moved.
        q = {"id": "q3", "mission": "C01", "what": question, "why": "-",
             "command": "-", "rollback": "-", "raisedAt": 1}
        self.record["questions"] = {"q3": q}
        self.record["pending"] = dict(q)
        self.save()

    def save(self):
        self.ap.write_text(json.dumps(self.record, indent=2) + "\n")

    def synthesis(self):
        plan = self.repo / "validated-plan.md"
        plan.write_text("# Validated Plan\n\n## Synthesis\nOne screen, the CLI "
                        "first.\n\n## Decisions\nBilling is in C01.\n\n"
                        "## Rationale\nThe screen needs the API that C01 "
                        "already ships.\n")
        return plan

    def command(self, script, *args, seat="d1", **extra):
        relative = lambda path: os.path.relpath(path, self.repo)
        product = self.product
        env = dict(os.environ,
                   LCARS_ECH_CWD=".", LCARS_ECH_AS=seat, LCARS_ECH_CALLER="",
                   # NEVER the real farm and never the worktree's own skills/:
                   # install.sh backs a destination up and symlinks it to
                   # itself, so pointing this at either is destructive.
                   LCARS_SKILLS_DEST=relative(self.repo / "claude-skills"),
                   LCARS_INSTALL_PREFIX=relative(self.repo / "install"),
                   LCARS_GH_BIN="./fake", LCARS_NOTIFY="./fake",
                   LCARS_CRONTAB_BIN="./fake", LCARS_XO_SCRIPT="./fake",
                   LCARS_VERSION_CHECK="0", LCARS_OWNER_ENFORCE="0",
                   LCARS_XO_ENFORCE="0",
                   LCARS_DRIVE_SHIM_LOG="engine.log",
                   PATH=relative(ROOT / "tests/lib/shims/deploy-watcher")
                   + ":" + os.environ["PATH"]) | extra
        return subprocess.run(
            ["bash", relative(product / script), *args], cwd=self.repo, env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, timeout=60)

    def ech(self, *args, **kwargs):
        return self.command("skills/lcars-eeh/ech.sh", *args, **kwargs)

    def gate_is_set(self):
        state = json.loads(self.state.read_text())
        return (bool(state.get("awaitingHuman")),
                (self.mission / "pending.json").exists())

    # === (a) the refusal names the door that works =========================
    def test_scope_refusal_prints_the_runnable_forward_door(self):
        self.plant()
        before = self.ap.read_bytes(), self.state.read_bytes()
        result = self.ech("exec", "lcars-respond/respond.sh", "answer",
                          "--mission", "m-gate", "--answer", "Yes, include it.")
        # CONTROL, DIRECTION TWO: still refused, and nothing was cleared.
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual((self.ap.read_bytes(), self.state.read_bytes()), before)
        self.assertEqual(self.gate_is_set(), (True, True))
        self.assertIn("scope is outside this work order's authority",
                      result.stdout)
        # ...AND it names the one command that does clear it.
        self.assertIn(DOOR, result.stdout)
        for heading in HEADINGS:
            self.assertIn(heading, result.stdout)

    def test_every_caller_is_refused_and_every_one_is_told_the_same_door(self):
        """The refusal must not widen, AND each caller is handed the remedy.

        FIX ROUND 1: this test used to assert only `rc != 0` and the gate state,
        while its docstring claimed all three callers got the same remedy — and
        `main`/`d-unknown` never reached the escalation check in this fixture at
        all, which is why it was the one test of eight that still passed against
        pre-change skills. It now drives `main` the way a real main ECH arrives
        (LCARS_ECH_CALLER, not LCARS_ECH_AS) and asserts the remedy text itself.
        """
        for caller, env in (("main", {"LCARS_ECH_CALLER": "main"}),
                            ("d1", {}), ("d-unknown", {})):
            with self.subTest(caller=caller):
                self.plant()
                seat = "" if caller == "main" else caller
                result = self.ech("exec", "lcars-respond/respond.sh", "answer",
                                  "--mission", "m-gate", "--answer", "Yes.",
                                  seat=seat, **env)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertEqual(self.gate_is_set(), (True, True))
                if caller == "d-unknown":
                    # A seat nobody minted is refused EARLIER, by `ech.sh`'s own
                    # identity check, and never reaches the escalation check at
                    # all. That is correct, and is asserted as such rather than
                    # demanding a remedy this caller was never shown — it must
                    # above all NOT be promoted to main.
                    self.assertIn("no delegate d-unknown", result.stdout)
                    self.assertNotIn(DOOR, result.stdout)
                    continue
                self.assertIn("scope is outside this work order's authority",
                              result.stdout)
                self.assertIn(DOOR, result.stdout)

    def test_pending_json_itself_records_the_working_door(self):
        """The record, not just the console line: `validate-pause` is what
        wrote the remedy a seat later reads off the board."""
        questions = self.repo / "scope.txt"
        questions.write_text("Does C01 cover billing?\n")
        result = self.command("skills/lcars-run/run.sh", "validate-pause",
                              "--mission", "m-gate", "--questions",
                              str(questions))
        self.assertEqual(result.returncode, 0, result.stdout)
        pending = json.loads((self.mission / "pending.json").read_text())
        self.assertEqual(pending["escalationType"], "scope")
        self.assertIn(DOOR, pending.get("technicalDetail", ""))
        self.assertIn(DOOR, result.stdout)
        for heading in HEADINGS:
            self.assertIn(heading, result.stdout)
        # It must not OFFER the answer verb any more. It still NAMES it, in the
        # sentence saying it cannot clear a scope gate — telling a seat which
        # command will fail is the point, so the only thing that must be gone is
        # the old `Answer with:` prompt that presented it as the remedy.
        self.assertNotIn("Answer with:", result.stdout)
        self.assertIn("cannot clear a scope gate", result.stdout)

    def test_respond_show_names_the_working_door_for_a_scope_gate(self):
        self.plant()
        result = self.ech("exec", "lcars-respond/respond.sh", "show",
                          "--mission", "m-gate")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn(DOOR, result.stdout)

    # === (b) one answer clears both records ================================
    def test_the_printed_remedy_clears_the_gate_and_the_run_level_record(self):
        """CONTROL, DIRECTION ONE. The seat does exactly what the refusal told
        it to, and BOTH records clear — the Mission mirror and the run-level
        question the captain's phone would otherwise answer into the void."""
        self.plant()
        plan = self.synthesis()
        result = self.command("skills/lcars-run/run.sh", "validate-advance",
                              "--mission", "m-gate", "--plan", str(plan))
        self.assertEqual(result.returncode, 0, result.stdout)
        state = json.loads(self.state.read_text())
        self.assertEqual(state["stage"], "plan")
        self.assertFalse(state.get("awaitingHuman"))
        self.assertFalse((self.mission / "pending.json").exists())
        question = json.loads(self.ap.read_text())["questions"]["q3"]
        self.assertTrue(question.get("answeredAt"), question)
        self.assertEqual(json.loads(self.ap.read_text())["pending"], {})

    def test_advance_retires_only_this_missions_open_gate_questions(self):
        """It must not retire a question that belongs to another Mission, nor
        one the captain already answered."""
        self.plant()
        self.record["missions"]["C02"] = {"id": "m-other"}
        self.record["scope"].append("C02")
        self.record["questions"]["q4"] = {
            "id": "q4", "mission": "C02", "what": "Another Mission's call.",
            "raisedAt": 2}
        self.record["questions"]["q5"] = {
            "id": "q5", "mission": "C01", "what": "Already settled.",
            "raisedAt": 3, "answeredAt": 7, "answer": "The captain said yes."}
        self.save()
        other = self.lcars / "missions/m-other"
        other.mkdir()
        (other / "state.json").write_text(json.dumps({"id": "m-other",
                                                      "stage": "plan"}))
        result = self.command("skills/lcars-run/run.sh", "validate-advance",
                              "--mission", "m-gate", "--plan",
                              str(self.synthesis()))
        self.assertEqual(result.returncode, 0, result.stdout)
        after = json.loads(self.ap.read_text())["questions"]
        self.assertTrue(after["q3"].get("answeredAt"))
        self.assertIsNone(after["q4"].get("answeredAt"))
        self.assertEqual(after["q5"]["answeredAt"], 7)
        self.assertEqual(after["q5"]["answer"], "The captain said yes.")

    def test_advance_leaves_another_question_of_the_same_mission_alone(self):
        """D2, THE MOST SERIOUS FINDING OF FIX ROUND 1. The first draft keyed the
        retirement on the mission/chunk alias ALONE, so clearing a Validate scope
        gate also withdrew a money question for the same chunk — stamped with
        "the Validate gate was cleared", which is false for it — and reset
        `pending` to {} so the ECH read "no open questions". The writers of those
        questions are the money and permission family this session may not touch.
        """
        self.plant()
        money = {"id": "q9", "mission": "C01",
                 "what": "Spend $400 on the paid tier?", "why": "-",
                 "command": "-", "rollback": "-", "raisedAt": 5}
        self.record["questions"]["q9"] = money
        self.save()
        result = self.command("skills/lcars-run/run.sh", "validate-advance",
                              "--mission", "m-gate", "--plan",
                              str(self.synthesis()))
        self.assertEqual(result.returncode, 0, result.stdout)
        after = json.loads(self.ap.read_text())
        # The gate's own question is retired...
        self.assertTrue(after["questions"]["q3"].get("answeredAt"))
        self.assertTrue(after["questions"]["q3"].get("withdrawnAt"))
        # ...and the money question is UNTOUCHED, byte for byte.
        self.assertEqual(after["questions"]["q9"], money)
        # ...and the ECH still reads it as the open question, not as "none".
        self.assertEqual(after["pending"].get("id"), "q9")

    def test_advance_retires_nothing_when_the_gate_cannot_be_identified(self):
        """No gate text, no sweep. An unidentifiable gate must not authorise one
        — retiring nothing and saying so is the safe outcome."""
        self.plant()
        # A gate with no questions and no pendingQuestion: nothing to key on.
        (self.mission / "pending.json").write_text(json.dumps({
            "stage": "validate", "escalationType": "scope", "questions": [],
        }, indent=2) + "\n")
        state = json.loads(self.state.read_text())
        state.pop("pendingQuestion", None)
        self.state.write_text(json.dumps(state, indent=2) + "\n")
        result = self.command("skills/lcars-run/run.sh", "validate-advance",
                              "--mission", "m-gate", "--plan",
                              str(self.synthesis()))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIsNone(json.loads(self.ap.read_text())
                          ["questions"]["q3"].get("answeredAt"))

    # === (a) the implement-stage scope gate (D3) ===========================
    def test_scope_gate_outside_validate_is_told_there_is_no_runnable_cure(self):
        """D3: `run.sh:17970` writes escalationType=scope at stage=implement on
        the full-suite proof-scope refusal. On that path the ORIGINAL fault was
        still live — refused with no cure, and `show` still offered the answer
        verb. It must now say there is no runnable cure, and must NOT print the
        validate-advance command, which would refuse at this stage."""
        self.plant()
        for surface in ("refusal", "show"):
            with self.subTest(surface=surface):
                self.plant(stage="implement")
                if surface == "refusal":
                    result = self.ech("exec", "lcars-respond/respond.sh",
                                      "answer", "--mission", "m-gate",
                                      "--answer", "Yes.")
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                else:
                    result = self.ech("exec", "lcars-respond/respond.sh", "show",
                                      "--mission", "m-gate")
                    self.assertEqual(result.returncode, 0, result.stdout)
                self.assertIn("NO", result.stdout)
                self.assertIn("implement", result.stdout)
                self.assertNotIn("--plan <plan.md>", result.stdout)
                self.assertNotIn("Answer with:", result.stdout)
                self.assertEqual(self.gate_is_set(), (True, True))

    # === the surfaces degrade honestly when gate-door.py is gone (D8/D9) ===
    def test_show_refuses_loudly_when_the_cure_cannot_be_composed(self):
        """D8: it used to print the promise 'it is cleared by delivering the
        synthesis:' then a Python can't-open-file error, and EXIT 0."""
        self.plant()
        with self.door_hidden():
            result = self.ech("exec", "lcars-respond/respond.sh", "show",
                              "--mission", "m-gate")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("could not be composed", result.stdout)
        self.assertNotIn("it is cleared by delivering the synthesis:",
                         result.stdout)

    def test_advance_says_so_when_the_run_level_record_was_not_cleared(self):
        """D9: a missing gate-mirror.py was swallowed, so validate-advance exited
        0, printed nothing, and left the run-level record open — the F64 fault
        returning completely invisibly. Best-effort is right; silent is not."""
        self.plant()
        with self.mirror_hidden():
            result = self.command("skills/lcars-run/run.sh", "validate-advance",
                                  "--mission", "m-gate", "--plan",
                                  str(self.synthesis()))
        # The advance itself still stands...
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "plan")
        # ...and the half that did not happen is named.
        self.assertIn("RUN-LEVEL RECORD NOT CLEARED", result.stdout)
        self.assertIsNone(json.loads(self.ap.read_text())
                          ["questions"]["q3"].get("answeredAt"))

    def test_authority_check_fails_with_a_sentence_when_gate_door_is_gone(self):
        """D7: module-scope runpy meant EVERY authority check died on a raw
        FileNotFoundError traceback. Fail-closed is right; unactionable is not."""
        self.plant()
        with self.door_hidden():
            result = self.ech("exec", "lcars-respond/respond.sh", "answer",
                              "--mission", "m-gate", "--answer", "Yes.")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("Traceback", result.stdout)
        self.assertIn("gate-door.py", result.stdout)
        self.assertEqual(self.gate_is_set(), (True, True))

    def test_advance_still_refuses_a_plan_missing_a_heading(self):
        """The forward door is not widened either: a half-formed synthesis is
        still refused, and BOTH records survive the refusal."""
        for drop in HEADINGS:
            with self.subTest(missing=drop):
                self.plant()
                plan = self.synthesis()
                plan.write_text("\n".join(
                    line for line in plan.read_text().splitlines()
                    if line != drop) + "\n")
                result = self.command("skills/lcars-run/run.sh",
                                      "validate-advance", "--mission", "m-gate",
                                      "--plan", str(plan))
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertEqual(self.gate_is_set(), (True, True))
                self.assertIsNone(json.loads(self.ap.read_text())
                                  ["questions"]["q3"].get("answeredAt"))

    # === (c) F58 — a stage started outside a seat ==========================
    def test_missing_caller_identity_names_the_runnable_reentry(self):
        """F58: every seat lost about ten minutes here before it even reached
        the gate. The refusal must hand back a command, not a description.

        `gate` is the measured path — `cmd_gate` and `cmd_research` are the two
        that call `lcars_ech_authorize` with whatever identity the environment
        carries, and F48 records a real run billed $1.55 before this same
        refusal fired. Driven here with no seat in the environment and an OPEN
        seat on the record, which is exactly a stage started outside a seat."""
        self.plant()
        questions = self.repo / "align.txt"
        questions.write_text("")
        for sub in ("gate", "research"):
            with self.subTest(subcommand=sub):
                result = self.command("skills/lcars-run/run.sh", sub,
                                      "--mission", "m-gate", seat="",
                                      LCARS_ECH_CALLER="")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("missing caller identity", result.stdout)
                self.assertEqual(self.gate_is_set(), (True, True))
                # The cure is a command, with the caller's own verb in it.
                self.assertIn(f"lcars-ech exec lcars-run/run.sh {sub} "
                              "--mission m-gate", result.stdout)


if __name__ == "__main__":
    unittest.main()
