"""Public script controls; fixtures and mutants stay under .s380-f1/."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import sys


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = os.environ.get("LCARS_BRIEF_SCRIPT", "skills/lcars-brief/brief.sh")

REQUIRED = (
    ("orchestrator engine", "The orchestrator is Claude;"),
    ("worker engines", "everything beneath it runs on Copilot."),
    ("Number One choice", "Number One off:"),
    ("config verification", "verify this setting in `config.json`, never from a verb's output"),
    ("headless", "Headless always."),
    ("helper progress", "report progress per helper;"),
    ("stalled-helper restart", "detect and restart stalled helpers"),
    ("orphans", "orphaned processes"),
    ("temporary directories", "temp dirs"),
    ("disk growth", "disk growth"),
    ("process count", "overall process count"),
    ("standup cadence", "Standup every 30 minutes:"),
    ("standup verb", "run `lcars standup`"),
    ("standup record", "every figure comes from the record"),
    ("standup pictures", "include pictures (screenshots or rendered progress diagrams);"),
    ("single artifact", "publish to ONE artifact and update it rather than re-create it."),
    ("stop and ask", "Stop and ask:"),
    ("cleanup", "Clean up after yourself:"),
    ("job permission", "this work order only"),
    ("fault triage buckets",
     "Sort every fault found mid-round into exactly one bucket: BLOCKS, FILES, or NOTES."),
    ("blocks rule", "Fix it. Three rounds max on the blocking set, then stop and ask."),
    ("files rule", "File it, name it in the standup, and ship anyway."),
    ("notes rule", "NOTES: cosmetic or speculative. One line in the log, nothing else."),
    ("termination signal",
     "Termination signal is not a round counter: track whether the BLOCKS queue is "
     "shrinking round over round"),
    ("mis-specified done-line",
     "the Done-when line itself was wrong; stop and report what is left and what "
     "it would take"),
    ("fixed means observed",
     "FIXED means observed, never claimed: before a BLOCKS item leaves the bucket, "
     "state what you would have to SEE to call it fixed, then see it."),
)
FORBIDDEN = (
    "branch-per-Mission", "PR-per-chunk", "merge only when CI is green",
    "use LCARS", "file a Mission", "don't hand-write code",
)
VAGUE_DONE_WHEN = (
    "make it good", "no bugs", "bug-free", "looks good", "high quality",
    "works well", "perfect",
)
# "perfect" is narrowed to quality-claim shapes (is/looks/seems/was/were/be
# perfect; make/made it perfect; perfect it; works/work perfectly) so the
# bare word stops over-triggering on real technical terms ("perfect forward
# secrecy", "perfect hash") — see VAGUE_DONE_WHEN_EXAMPLES below.
VAGUE_DONE_WHEN_EXAMPLES = {
    "perfect": "Make it perfect, nothing more to say.",
}


def fields():
    return {
        "spec": {"location": "product.md", "source": "product.md"},
        "slice": "Offline notes",
        "repo": {"mode": "existing", "name": "notes", "path": "~/Projects/notes"},
        "presence": "away",
        "working_hours": "Mon-Fri 09:00-17:00 America/Los_Angeles",
        "merge_policy": "wait",
        "ceiling_policy": "ask",
        "cadence": "30 minutes",
        "engines": {"orchestrator": "claude", "workers": "copilot"},
        "number_one": "off",
        "chunks": [
            {"id": "store", "title": "Local store", "depends_on": [],
             "source": "product.md#storage", "ui": False,
             "ui_source": "product.md#storage"},
            {"id": "editor", "title": "Notes editor", "depends_on": ["store"],
             "source": "product.md#editor", "ui": True,
             "ui_source": "product.md#editor"},
        ],
        "test_budgets": [{"text": "Scoped tests <= 20 seconds.",
                          "source": "product.md#testing"}],
        "guards": [{"text": "Never overwrite an existing note.",
                    "source": "product.md#safety"}],
        "done_when": {"text": "Create and reload a note offline.",
                      "source": "product.md#acceptance"},
    }


class Brief(unittest.TestCase):
    def setUp(self):
        scratch = Path(os.environ.get("TMPDIR", ROOT / ".s393/tmp"))
        scratch.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=scratch, prefix="brief-")
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.repo = self.directory / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True,
                       stdin=subprocess.DEVNULL)

    def run_script(self, *args):
        return subprocess.run(
            ["bash", str(ROOT / SCRIPT), *map(str, args)], cwd=self.repo,
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, timeout=10)

    def assemble(self, data=None):
        path = self.directory / "fields.json"
        path.write_text(json.dumps(fields() if data is None else data))
        return self.run_script("assemble", path)

    def validate(self, prompt):
        path = self.directory / "prompt.txt"
        path.write_text(prompt)
        return self.run_script("validate", path)

    def remember(self, answers):
        path = self.directory / "answers.json"
        path.write_text(json.dumps(answers))
        return self.run_script("defaults", "set", path)

    def test_assembly_is_deterministic_and_spec_grounded(self):
        first = self.assemble()
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.assemble()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        for expected in (
            "Offline notes", "product.md#storage", "editor <- store",
            "Natural concurrency cap: 1", "Scoped tests <= 20 seconds.",
            "product.md#testing", "prove these fire; do not redesign them.",
            "Never overwrite an existing note.", "product.md#safety",
            "Done when", "Create and reload a note offline.",
            "product.md#acceptance", "holodeck-first: editor",
            "product.md#editor", "America/Los_Angeles",
        ):
            self.assertIn(expected, first.stdout)

    def test_ech_runs_recorded_standup_with_two_hour_default(self):
        data = fields()
        del data["cadence"]
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Standup every 2 hours:", result.stdout)
        self.assertIn("run `lcars standup`", result.stdout)
        self.assertIn("every figure comes from the record", result.stdout)
        self.assertIn("Heartbeat every 30 minutes:", result.stdout)
        skill = (ROOT / "skills/lcars-brief/SKILL.md").read_text()
        self.assertIn("otherwise 2 hours", skill)

    def test_reporting_deliverable_survives_in_saved_work_order(self):
        data = fields()
        data["report"] = {"destination": "file"}
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads((self.directory / "fields.work-order.json").read_text())
        self.assertEqual(record["report"], {
            "destination": "file", "required": True, "pictures": True})
        self.assertIn("Standup destination: file.", result.stdout)
        self.assertEqual(record["cadence"], "30 minutes")

    def test_required_contract_refuses_each_missing_item_by_name(self):
        assembled = self.assemble()
        self.assertEqual(assembled.returncode, 0, assembled.stderr)
        self.assertEqual(self.validate(assembled.stdout).returncode, 0)
        for name, phrase in REQUIRED:
            if os.environ.get("LCARS_BRIEF_REQUIRED_ITEM", name) != name:
                continue
            with self.subTest(item=name):
                self.assertIn(phrase, assembled.stdout)
                result = self.validate(assembled.stdout.replace(phrase, "[removed]"))
                self.assertNotEqual(result.returncode, 0, name + " was accepted")
                self.assertIn(name, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_forbidden_contract_refuses_each_phrase_by_name(self):
        assembled = self.assemble()
        self.assertEqual(assembled.returncode, 0, assembled.stderr)
        for phrase in FORBIDDEN:
            if os.environ.get("LCARS_BRIEF_FORBIDDEN_ITEM", phrase) != phrase:
                continue
            with self.subTest(phrase=phrase):
                result = self.validate(assembled.stdout + "\n" + phrase)
                self.assertNotEqual(result.returncode, 0, phrase + " was accepted")
                self.assertIn(phrase, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_temp_directory_and_orphan_monitoring_have_distinct_refusals(self):
        assembled = self.assemble()
        self.assertEqual(assembled.returncode, 0, assembled.stderr)
        for phrase, missing, present in (
            ("temp dirs", "temporary directories", "orphans"),
            ("orphaned processes", "orphans", "temporary directories"),
        ):
            with self.subTest(missing=missing):
                result = self.validate(assembled.stdout.replace(phrase, "[removed]"))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("missing required item: " + missing, result.stderr)
                self.assertNotIn("missing required item: " + present, result.stderr)

    def test_assembly_validates_before_publishing_any_text(self):
        data = fields()
        data["slice"] = "Build it; use LCARS"
        result = self.assemble(data)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("use LCARS", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_forbidden_spelling_variations_and_word_boundaries(self):
        assembled = self.assemble()
        self.assertEqual(assembled.returncode, 0, assembled.stderr)
        for phrase, canonical in (
            ("BRANCH PER MISSION", "branch-per-Mission"),
            ("pr\u2011per\u2011chunk", "PR-per-chunk"),
            ("Merge  only\nwhen CI is green", "merge only when CI is green"),
            ("Use lcars", "use LCARS"),
            ("FILE A MISSION", "file a Mission"),
            ("don\u2019t hand\u2010write code", "don't hand-write code"),
            ("do not hand write code", "don't hand-write code"),
        ):
            with self.subTest(phrase=phrase):
                result = self.validate(assembled.stdout + "\n" + phrase)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(canonical, result.stderr)
        self.assertEqual(self.validate(
            assembled.stdout + "\nDo not confuse LCARStore with this product.").returncode, 0)

    def test_engines_and_number_one_are_explicit_choices(self):
        for orchestrator, workers, number_one in (
            ("claude", "claude", "on"), ("copilot", "copilot", "off"),
            ("copilot", "mix", "on"),
        ):
            data = fields()
            data["engines"] = {"orchestrator": orchestrator, "workers": workers}
            if workers == "mix":
                data["engines"]["routing"] = (
                    "Research: Claude; implementation: Copilot; "
                    "helpers: Copilot; validation: Claude")
            data["number_one"] = number_one
            result = self.assemble(data)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("The orchestrator is " + orchestrator.capitalize() + ";",
                          result.stdout)
            self.assertIn("Number One " + number_one + ":", result.stdout)
            self.assertIn("everything beneath it runs on " + (
                "a mix (Research: Claude; implementation: Copilot; "
                "helpers: Copilot; validation: Claude)."
                if workers == "mix" else workers.capitalize() + "."), result.stdout)
            if number_one == "on":
                self.assertNotIn("Number One off", result.stdout)
                self.assertEqual(self.validate(result.stdout).returncode, 0)
        for missing in ("engines", "number_one"):
            data = fields()
            del data[missing]
            result = self.assemble(data)
            self.assertNotEqual(result.returncode, 0, missing + " silently defaulted")
            self.assertIn(missing, result.stderr)
            self.assertEqual(result.stdout, "")
        data = fields()
        data["engines"]["workers"] = "mix"
        result = self.assemble(data)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("routing", result.stderr)

    def test_incomplete_engine_routing_names_unrouted_roles(self):
        assembled = self.assemble()
        self.assertEqual(assembled.returncode, 0, assembled.stderr)
        routes = {
            "research": "Claude", "implementation": "Copilot",
            "helpers": "Copilot", "validation": "Claude",
        }
        cases = [("Research: Claude", ("implementation", "helpers", "validation"))]
        cases.extend(
            ("; ".join(role + ": " + engine for role, engine in routes.items()
                       if role != missing), (missing,))
            for missing in routes)
        cases.append((
            "Research: Claude; implementation: Copilot; helpers: Copilot; validation:",
            ("validation",)))
        for routing, missing in cases:
            with self.subTest(routing=routing):
                data = fields()
                data["engines"].update(workers="mix", routing=routing)
                edited = assembled.stdout.replace(
                    "everything beneath it runs on Copilot.",
                    "everything beneath it runs on a mix (" + routing + ").")
                for result in (self.assemble(data), self.validate(edited)):
                    self.assertNotEqual(result.returncode, 0, routing + " was accepted")
                    self.assertEqual(result.stdout, "")
                    for role in missing:
                        self.assertIn(role, result.stderr.lower())

    def test_complete_mixed_engine_routing_is_accepted(self):
        assembled = self.assemble()
        self.assertEqual(assembled.returncode, 0, assembled.stderr)
        for routing in (
            "Research: Claude; implementation: Copilot; helpers: Copilot; validation: Claude",
            "Research: Claude; all other subordinate roles: Copilot",
            "Research: Copilot; implementation, helpers and validation: Claude",
        ):
            with self.subTest(routing=routing):
                data = fields()
                data["engines"].update(workers="mix", routing=routing)
                result = self.assemble(data)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("a mix (" + routing + ").", result.stdout)
                edited = assembled.stdout.replace(
                    "everything beneath it runs on Copilot.",
                    "everything beneath it runs on a mix (" + routing + ").")
                self.assertEqual(self.validate(edited).returncode, 0)

    def test_number_one_verification_is_an_instruction_for_the_chosen_setting(self):
        for setting in ("off", "on"):
            with self.subTest(setting=setting):
                data = fields()
                data["number_one"] = setting
                self.assertFalse((self.repo / ".git/lcars/config.json").exists())
                result = self.assemble(data)
                self.assertEqual(result.returncode, 0, result.stderr)
                instruction = next(line for line in result.stdout.splitlines()
                                   if line.startswith("Number One "))
                self.assertTrue(instruction.startswith("Number One " + setting + ":"))
                self.assertIn(
                    "verify this setting in `config.json`, never from a verb's output",
                    instruction)
                self.assertIn(".git/lcars/config.json", instruction)
                self.assertNotIn("verified from", instruction)
                self.assertEqual(self.validate(result.stdout).returncode, 0)
                edited = result.stdout.replace(
                    instruction, "Number One " + setting +
                    ": verified from `config.json`, never from a verb's output "
                    "(.git/lcars/config.json).")
                refused = self.validate(edited)
                self.assertNotEqual(refused.returncode, 0)
                self.assertIn("config verification", refused.stderr)

    def test_standing_answers_survive_second_run_without_reasking_hours(self):
        self.assertEqual(self.run_script("defaults", "show").stdout, "{}\n")
        answers = {"projects_dir": "~/Work", "working_hours": "10-16 UTC",
                   "cadence": "45 minutes"}
        saved = self.remember(answers)
        self.assertEqual(saved.returncode, 0, saved.stderr)
        self.assertEqual(json.loads(self.run_script("defaults", "show").stdout), answers)
        data = fields()
        for key in ("working_hours", "cadence"):
            del data[key]
        del data["repo"]["path"]
        first = self.assemble(data)
        second = self.assemble(data)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        for phrase in ("10-16 UTC", "open PRs and wait", "45 minutes",
                       "local path: ~/Work/notes"):
            self.assertIn(phrase, second.stdout)
        self.assertEqual(self.remember({"cadence": "60 minutes"}).returncode, 0)
        expected = dict(answers, cadence="60 minutes")
        self.assertEqual(json.loads(self.run_script("defaults", "show").stdout), expected)
        data["working_hours"] = "weekends only UTC"
        self.assertIn("weekends only UTC", self.assemble(data).stdout)
        self.assertEqual(self.run_script("defaults", "show").stdout,
                         json.dumps(expected, sort_keys=True) + "\n")
        self.assertTrue((self.repo / ".git/lcars/brief-defaults.json").is_file())
        self.assertEqual(subprocess.check_output(
            ["git", "-C", str(self.repo), "status", "--porcelain"], text=True), "")

    def test_invalid_or_corrupt_standing_answers_are_not_silently_replaced(self):
        self.assertEqual(self.remember({"working_hours": "10-16 UTC"}).returncode, 0)
        before = self.run_script("defaults", "show").stdout
        for bad in ({"working_hours": ""}, {"merge_policy": "whatever"},
                    {"engine": "claude"}, []):
            result = self.remember(bad)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertEqual(self.run_script("defaults", "show").stdout, before)
        state = self.repo / ".git/lcars/brief-defaults.json"
        state.write_text("{broken")
        result = self.remember({"cadence": "30 minutes"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("brief-defaults.json", result.stderr)
        self.assertEqual(state.read_text(), "{broken")

    def test_url_spec_is_saved_first_and_non_ui_slice_has_no_holodeck_step(self):
        data = fields()
        data["spec"] = {"location": "https://example.test/spec", "source": "captain URL"}
        data["chunks"] = data["chunks"][:1]
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("save it into the repo first; sub-agents cannot open the link",
                      result.stdout)
        self.assertIn("[source: https://example.test/spec]", result.stdout)
        self.assertNotIn("holodeck-first", result.stdout)
        local = self.assemble()
        self.assertNotIn("sub-agents cannot open the link", local.stdout)

    def test_graph_width_includes_independent_chunks_across_waves(self):
        data = fields()
        base = data["chunks"][0]
        data["chunks"] = [
            dict(base, id="a"),
            dict(base, id="b", depends_on=["a"]),
            dict(base, id="c", depends_on=["a"]),
            dict(base, id="d"),
        ]
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Dependency waves: a, d -> b, c", result.stdout)
        self.assertIn("Natural concurrency cap: 3", result.stdout)
        for deps in (["missing"], ["b"]):
            data["chunks"][0]["depends_on"] = deps
            result = self.assemble(data)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("dependencies", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_mid_round_fault_triage_is_derived_from_done_when(self):
        result = self.assemble()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("## Mid-round fault triage (derived from Done when)", result.stdout)
        for _, phrase in REQUIRED[-7:]:
            self.assertIn(phrase, result.stdout)
        self.assertEqual(self.validate(result.stdout).returncode, 0)

    def test_captains_own_ui_done_when_is_accepted_as_specific(self):
        data = fields()
        data["done_when"] = {
            "text": "the frame and home screen in real headed Chrome at 1440px "
                    "and 390px, light and dark, looked at.",
            "source": "captain's UI work order",
        }
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("looked at.", result.stdout)

    def test_technical_perfect_done_when_is_accepted_not_a_quality_claim(self):
        # Measured over-trigger (coordinator, 2026-12-21): a bare r"perfect"
        # also refused this real, specific, technical acceptance criterion.
        # "perfect" here names a cryptographic property, not a quality bar.
        data = fields()
        data["done_when"] = {
            "text": "perfect forward secrecy handshake completes against the "
                    "spec's three listed cipher suites.",
            "source": "product.md#crypto",
        }
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("perfect forward secrecy", result.stdout)

    def test_vague_done_when_is_refused_by_name_before_any_text_publishes(self):
        for phrase in VAGUE_DONE_WHEN:
            with self.subTest(phrase=phrase):
                text = VAGUE_DONE_WHEN_EXAMPLES.get(
                    phrase, "Just " + phrase + ", nothing more to say.")
                data = fields()
                data["done_when"] = {"text": text, "source": "captain's spec"}
                result = self.assemble(data)
                self.assertNotEqual(result.returncode, 0, phrase + " was accepted")
                self.assertIn("vague done_when", result.stderr)
                self.assertIn(phrase, result.stderr)
                self.assertEqual(result.stdout, "")

    def test_missing_done_when_still_refuses_with_no_usable_done_line(self):
        data = fields()
        del data["done_when"]
        result = self.assemble(data)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("done_when", result.stderr)
        self.assertEqual(result.stdout, "")

    # S448 F40/F44 — the captain's existing live work orders carry no
    # `viewscreen_permit` key at all, so the baseline `fields()` fixture
    # (unmodified, still carrying its own ui:true "editor" chunk) MUST keep
    # assembling and validating exactly as every other test above proves,
    # and it must say nothing about a permit it was never asked about.
    def test_existing_shape_work_order_with_no_viewscreen_permit_key_is_unaffected(self):
        data = fields()
        self.assertNotIn("viewscreen_permit", data)
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("viewscreen_permit", result.stdout.lower())
        self.assertNotIn("Viewscreen permit", result.stdout)

    def test_viewscreen_permit_granted_is_recorded_and_visible_in_the_work_order(self):
        data = fields()
        data["viewscreen_permit"] = True
        data["viewscreen_permit_source"] = "captain, 2026-12-22 standup"
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Viewscreen permit: GRANTED for this work order only "
                      "[source: captain, 2026-12-22 standup]", result.stdout)
        self.assertIn("holodeck-start", result.stdout)
        saved = json.loads((self.directory / "fields.work-order.json").read_text())
        self.assertIs(saved["viewscreen_permit"], True)
        self.assertEqual(saved["viewscreen_permit_source"], "captain, 2026-12-22 standup")

    def test_viewscreen_permit_withheld_is_recorded_and_visible_too(self):
        data = fields()
        data["viewscreen_permit"] = False
        data["viewscreen_permit_source"] = "captain declined at brief time"
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Viewscreen permit: WITHHELD for this work order "
                      "[source: captain declined at brief time]", result.stdout)
        self.assertNotIn("GRANTED", result.stdout)

    def test_viewscreen_permit_must_be_a_bool(self):
        data = fields()
        data["viewscreen_permit"] = "yes"
        data["viewscreen_permit_source"] = "captain"
        result = self.assemble(data)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("viewscreen_permit must be true or false", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_viewscreen_permit_requires_a_source(self):
        for value in (True, False):
            with self.subTest(viewscreen_permit=value):
                data = fields()
                data["viewscreen_permit"] = value
                result = self.assemble(data)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("viewscreen_permit_source", result.stderr)
                self.assertEqual(result.stdout, "")


def mutations():
    source = (ROOT / SCRIPT).read_text()
    variants = []
    for name, _ in REQUIRED:
        variants.append(("required: " + name,
                         next(line for line in source.splitlines(True)
                              if line.startswith('    "' + name + '":')),
                         "", "test_required_contract_refuses_each_missing_item_by_name",
                         {"LCARS_BRIEF_REQUIRED_ITEM": name}))
    for phrase in FORBIDDEN:
        variants.append(("forbidden: " + phrase,
                         next(line for line in source.splitlines(True)
                              if line.startswith('    "' + phrase + '":')),
                         "", "test_forbidden_contract_refuses_each_phrase_by_name",
                         {"LCARS_BRIEF_FORBIDDEN_ITEM": phrase}))
    variants.extend([
        ("determinism", 'return "\\n".join(lines) + "\\n"',
         'return "\\n".join(lines) + "\\n" + str(os.getpid()) + "\\n"',
         "test_assembly_is_deterministic_and_spec_grounded", {}),
        ("standup default", 'data.get("cadence", "2 hours")',
         'data.get("cadence", "30 minutes")',
         "test_ech_runs_recorded_standup_with_two_hour_default", {}),
        ("heartbeat cadence", "Heartbeat every 30 minutes:",
         "Heartbeat every 2 hours:",
         "test_ech_runs_recorded_standup_with_two_hour_default", {}),
        ("standing-answer persistence",
         "    return check_defaults(answers)",
         "    return {}", "test_standing_answers_survive_second_run_without_reasking_hours", {}),
        ("assembly checks before stdout", "        validate(prompt)\n", "",
         "test_assembly_validates_before_publishing_any_text", {}),
        ("engine choice", 'orchestrator, workers),', '"Claude", "Copilot"),',
         "test_engines_and_number_one_are_explicit_choices", {}),
        ("Number One choice",
         'number_one = choice(data.get("number_one"), ("on", "off"), "number_one")',
         'number_one = "off"', "test_engines_and_number_one_are_explicit_choices", {}),
        ("D1 conflated monitoring refusal",
         '    "orphans": "orphaned processes",\n    "temporary directories": "temp dirs",',
         '    "orphans": "orphaned processes and temp dirs",',
         "test_temp_directory_and_orphan_monitoring_have_distinct_refusals", {}),
        ("D2 incomplete routing accepted", "        validate_routing(routing)",
         "        pass", "test_incomplete_engine_routing_names_unrouted_roles", {}),
        ("D2 complete mixed routing refused", "        validate_routing(routing)",
         '        raise ValueError("unrouted worker roles: research, implementation, helpers, validation")',
         "test_complete_mixed_engine_routing_is_accepted", {}),
        ("D3 unperformed verification claimed",
         '"Number One {}: {}verify this setting in',
         '"Number One {}: verified from `config.json`; {}verify this setting in',
         "test_number_one_verification_is_an_instruction_for_the_chosen_setting", {}),
        ("no silent engine default", 'engines = data.get("engines")',
         'engines = data.get("engines", {"orchestrator": "claude", "workers": "copilot"})',
         "test_engines_and_number_one_are_explicit_choices", {}),
        ("no silent Number One default", 'data.get("number_one")',
         'data.get("number_one", "off")',
         "test_engines_and_number_one_are_explicit_choices", {}),
        ("standing-answer validation", "    updated = dict(load_defaults(path), **check_defaults(answers))",
         "    updated = dict(load_defaults(path), **answers)",
         "test_invalid_or_corrupt_standing_answers_are_not_silently_replaced", {}),
        ("URL handoff", 'if urlsplit(location).scheme.lower() in ("http", "https"):',
         "if False:", "test_url_spec_is_saved_first_and_non_ui_slice_has_no_holodeck_step", {}),
        ("graph width", "width = len(graph) - sum(augment(key, set()) for key in sorted(graph))",
         "width = max(map(len, waves))",
         "test_graph_width_includes_independent_chunks_across_waves", {}),
        ("holodeck-first", 'if chunk["ui"]:', "if False:",
         "test_assembly_is_deterministic_and_spec_grounded", {}),
        ("spec budgets", 'lines.extend("- " + sourced(item, "test_budgets") for item in data["test_budgets"])',
         "pass", "test_assembly_is_deterministic_and_spec_grounded", {}),
        ("spec guards", 'lines.extend("- " + sourced(item, "guards") for item in data["guards"])',
         "pass", "test_assembly_is_deterministic_and_spec_grounded", {}),
        ("exit test", 'sourced(data.get("done_when"), "done_when")',
         '"Unspecified"', "test_assembly_is_deterministic_and_spec_grounded", {}),
        ("forbidden normalization",
         'if re.search(r"\\b(?:" + pattern + r")\\b", normalized, re.IGNORECASE):\n'
         '            problems.append("forbidden phrase: " + phrase)',
         'if re.search(r"\\b(?:" + pattern + r")\\b", normalized, 0):\n'
         '            problems.append("forbidden phrase: " + phrase)',
         "test_forbidden_spelling_variations_and_word_boundaries", {}),
    ])
    scratch = Path(os.environ.get("TMPDIR", ROOT / ".s393/tmp"))
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="mutations-") as directory:
        for index, (name, old, new, control, extra_env) in enumerate(variants):
            if source.count(old) != 1:
                raise AssertionError("mutation must replace exactly one site: " + name)
            script = Path(directory) / ("mutant-{}.sh".format(index))
            script.write_text(source.replace(old, new))
            result = subprocess.run(
                ["bash", "tests/lcars-brief.test.sh", "Brief." + control],
                cwd=ROOT, env=dict(os.environ, LCARS_BRIEF_SCRIPT=str(script), **extra_env),
                stdin=subprocess.DEVNULL, text=True, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=60)
            if result.returncode == 0 or "AssertionError" not in result.stdout:
                raise AssertionError("mutant survived or control did not execute: " +
                                     name + "\n" + result.stdout)
            failure = next(line for line in result.stdout.splitlines()
                           if line.startswith("AssertionError:"))
            print("CAUGHT {} -> {}: {}".format(name, control, failure[:200]), flush=True)
    print("{} broken variants caught.".format(len(variants)))


if __name__ == "__main__":
    if sys.argv[1:] == ["--mutations"]:
        mutations()
    else:
        unittest.main()
