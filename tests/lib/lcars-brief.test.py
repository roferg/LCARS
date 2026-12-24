"""Public script controls; fixtures and mutants stay under .s380-f1/."""
import http.server
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import threading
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
        # S459 F54/F56 — a brief is only assemblable now if it answered both
        # of the questions the captain had to ask for: a report destination the
        # unattended run can actually deliver (stated here, though `file` is
        # also the default since D2), and the Holodeck permit that a slice with
        # ui chunks can only be granted at `init`.
        "report": {"destination": "file"},
        "viewscreen_permit": True,
        "viewscreen_permit_source": "captain, approved in this work order",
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

    def product(self, name="product"):
        """A real git checkout to stand in for the PRODUCT repo.

        S459 D1: the brief binds the lcars root through `git rev-parse`, so a
        fixture that is merely a directory is a path fault, not a product repo.
        """
        path = self.directory / name
        path.mkdir(exist_ok=True)
        subprocess.run(["git", "init", "-q", str(path)], check=True,
                       stdin=subprocess.DEVNULL)
        return path

    def serve(self, respond):
        """A loopback HTTP server on a KERNEL-CHOSEN port — never 8765, which
        the captain's own viewscreen daemon owns on this machine."""

        class Handler(http.server.BaseHTTPRequestHandler):
            def reply(self):
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def do_GET(self):
                respond(self)

            def log_message(self, *_):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server.server_address[1]

    def run_script(self, *args, env=None):
        environment = dict(os.environ)
        # S459: the deliverability check reads the SAME environment init reads.
        # Tests must own it, never inherit a publisher the captain happens to have.
        environment.pop("LCARS_ARTIFACT_BIN", None)
        for key, value in (env or {}).items():
            if value is None:
                environment.pop(key, None)
            else:
                environment[key] = value
        return subprocess.run(
            ["bash", str(ROOT / SCRIPT), *map(str, args)], cwd=self.repo,
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, timeout=10, env=environment)

    def assemble(self, data=None, env=None):
        path = self.directory / "fields.json"
        path.write_text(json.dumps(fields() if data is None else data))
        return self.run_script("assemble", path, env=env)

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

    # ===================================================================
    # S459 F56 — THE BRIEF ASKS FOR THE HOLODECK PERMIT, AND SAYS WHY.
    #
    # S448 (row 61) made `viewscreen_permit` optional so the captain's
    # already-recorded live work orders, which predate the field, keep
    # working at `init` and at `holodeck-start`. They still do: that
    # backward compatibility lives in ech.sh and is proved by
    # tests/lcars-holodeck-start.test.sh, NOT here. What changed in S459
    # is the NEW-work-order path only: `lcars brief` wrote a slice with
    # four ui:true chunks and never asked for the permit, which
    # `ech.sh cmd_holodeck_start` can only mint at `init` and can never
    # add afterwards. So a brief being assembled now must ask.
    # ===================================================================
    def test_ui_chunks_with_no_permit_answer_are_refused_at_brief_time(self):
        data = fields()
        del data["viewscreen_permit"]
        del data["viewscreen_permit_source"]
        result = self.assemble(data)
        self.assertNotEqual(result.returncode, 0, "a ui slice assembled with no permit")
        self.assertEqual(result.stdout, "")
        self.assertIn("viewscreen_permit", result.stderr)
        # The EXECUTIVE half: one line that says why it is needed and what
        # happens without it — never a bare "missing field".
        reason = result.stderr.strip()
        self.assertEqual(len(reason.splitlines()), 1, reason)
        for said in ("1 of this slice's 2 chunks build UI (editor)",
                     "holodeck-first", "can only", "init",
                     "never be added", "viewscreen_permit_source"):
            self.assertIn(said, reason)

    def test_a_slice_with_no_ui_chunks_is_never_asked_for_the_permit(self):
        # CONTROL, the other way: the question must not be asked when the
        # answer cannot matter.
        data = fields()
        del data["viewscreen_permit"]
        del data["viewscreen_permit_source"]
        data["chunks"] = [dict(data["chunks"][0])]
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("No UI chunks in this slice", result.stdout)
        self.assertNotIn("viewscreen_permit", result.stderr)
        self.assertNotIn("Viewscreen permit", result.stdout)
        self.assertNotIn("holodeck", result.stdout.lower())

    # ===================================================================
    # S459 F54 — THE REPORT DESTINATION IS VALIDATED AT BRIEF TIME, with
    # the same reader `init` uses (publish.py's require_publisher), so the
    # brief can never promise a destination init is guaranteed to refuse.
    # ===================================================================
    def test_undeliverable_report_destination_is_refused_at_brief_time(self):
        data = fields()
        data["report"] = {"destination": "artifact"}
        result = self.assemble(data)
        self.assertNotEqual(result.returncode, 0, "artifact assembled with no publisher")
        self.assertEqual(result.stdout, "")
        for said in ("report.destination 'artifact'", "not deliverable",
                     "LCARS_ARTIFACT_BIN is unset", "init", "REFUSES",
                     "costs the whole run", "costs nothing", "`file`"):
            self.assertIn(said, result.stderr)

    def test_artifact_destination_is_accepted_when_a_real_publisher_exists(self):
        # Not a blanket ban on `artifact`: the brief asks the publisher
        # contract, so the answer moves when the environment moves.
        publisher = self.directory / "publisher.sh"
        publisher.write_text("#!/bin/sh\nexit 0\n")
        publisher.chmod(0o755)
        data = fields()
        data["report"] = {"destination": "artifact"}
        result = self.assemble(data, env={"LCARS_ARTIFACT_BIN": str(publisher)})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Standup destination: artifact.", result.stdout)

    def test_deliverable_destination_passes_without_comment(self):
        # CONTROL, the other way: a writable product repo delivers `file` and
        # the captain is told nothing about it.
        data = fields()
        data["repo"] = dict(data["repo"], path=str(self.product()))
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("Standup destination: file.", result.stdout)
        self.assertNotIn("not deliverable", result.stdout)
        self.assertNotIn("NOT VERIFIED", result.stdout)

    # ===================================================================
    # S459 D2 — the brief's default destination is the one `init` also
    # defaults to. The old `artifact` default made the brief REFUSE a
    # shape init ACCEPTS, and broke every fields JSON with no report key.
    # ===================================================================
    def test_destination_default_is_file_and_matches_the_init_time_default(self):
        data = fields()
        del data["report"]
        data["repo"] = dict(data["repo"], path=str(self.product()))
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Standup destination: file.", result.stdout)
        record = json.loads((self.directory / "fields.work-order.json").read_text())
        self.assertEqual(record["report"],
                         {"destination": "file", "pictures": True, "required": True})
        # The same default `standup-clock.py prepare` resolves when a work
        # order names no destination and config.json names none either.
        clock = runpy.run_path(str(ROOT / "skills/lcars-eeh/standup-clock.py"))
        prepared = clock["prepare"]({"fields": {"cadence": "30 minutes"}}, {},
                                    self.product() / ".git/lcars", "claude")
        self.assertEqual(prepared["report"]["destination"],
                         record["report"]["destination"])

    # ===================================================================
    # S459 D1/D6 — the root is BOUND through git, and a path fault is
    # reported as a path fault. An error naming the wrong remedy is the
    # F65 shape this row opened with.
    # ===================================================================
    def test_the_checked_root_is_named_in_the_document_with_inits_own_formula(self):
        product = self.product()
        data = fields()
        data["repo"] = dict(data["repo"], path=str(product))
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("checked at brief time against {}".format(
            product.resolve() / ".git/lcars"), result.stdout)
        self.assertIn("LCARS_ECH_CWD", result.stdout)
        self.assertIn("the two can still disagree", result.stdout)

    def test_the_root_comes_from_git_not_from_string_arithmetic(self):
        # A RELATIVE repo.path used to resolve against whatever directory
        # `lcars brief` happened to run in. The repo the brief runs in IS a
        # checkout, so "." must resolve to it, absolutely.
        data = fields()
        data["repo"] = dict(data["repo"], path=".")
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("checked at brief time against {}".format(
            self.repo.resolve() / ".git/lcars"), result.stdout)
        # And a path INSIDE a checkout resolves to that checkout's top, which
        # string arithmetic on repo.path cannot produce.
        product = self.product()
        inner = product / "src" / "deep"
        inner.mkdir(parents=True)
        data["repo"] = dict(data["repo"], path=str(inner))
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("checked at brief time against {}".format(
            product.resolve() / ".git/lcars"), result.stdout)
        self.assertNotIn(str(inner / ".git"), result.stdout)

    def test_a_path_fault_is_diagnosed_as_a_path_fault_not_a_missing_daemon(self):
        regular = self.directory / "a-file"
        regular.write_text("not a repo")
        nongit = self.directory / "plain"
        nongit.mkdir()
        for path, said in (
            (self.directory / "gone", "does not exist yet"),
            (regular, "is not a directory"),
            (nongit, "is not a git checkout"),
        ):
            with self.subTest(path=path.name):
                data = fields()
                data["repo"] = dict(data["repo"], path=str(path))
                data["report"] = {"destination": "viewscreen"}
                result = self.assemble(data)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn(said, result.stderr)
                self.assertNotIn("start lcars viewscreen in a terminal", result.stderr)

    def test_viewscreen_destination_without_a_running_daemon_is_refused(self):
        data = fields()
        data["repo"] = dict(data["repo"], path=str(self.product()))
        data["report"] = {"destination": "viewscreen"}
        result = self.assemble(data)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("report.destination 'viewscreen'", result.stderr)
        self.assertIn("no existing viewscreen daemon recorded", result.stderr)

    def test_viewscreen_destination_is_accepted_when_the_daemon_answers(self):
        product = self.product()
        port = self.serve(lambda handler: handler.reply())
        (product / ".git/lcars").mkdir(parents=True)
        (product / ".git/lcars/viewscreen.json").write_text(json.dumps(
            {"url": "http://127.0.0.1:{}/".format(port)}))
        data = fields()
        data["repo"] = dict(data["repo"], path=str(product))
        data["report"] = {"destination": "viewscreen"}
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Standup destination: viewscreen.", result.stdout)

    # ===================================================================
    # S459 D8 — a WALL-CLOCK bound. publish.py's timeout=5 is per socket
    # operation: a server dripping one header line every four seconds kept
    # `assemble` alive for 24.15s and it still SUCCEEDED.
    # ===================================================================
    def test_a_slow_recorded_viewscreen_cannot_hold_the_brief_open(self):
        import time
        product = self.product()
        # DRIPS one header line at a time, each gap well under publish.py's
        # own per-operation timeout=5, which is the measured case where that
        # timeout never fires at all. Disabling the deadline therefore shows up
        # as a LATE SUCCESS rather than a hang the harness cannot read.
        def drip(handler):
            handler.wfile.write(b"HTTP/1.0 200 OK\r\n")
            for header in (b"Content-Type: text/plain\r\n", b"Content-Length: 2\r\n",
                           b"X-Dripping: yes\r\n"):
                time.sleep(1.2)
                handler.wfile.write(header)
                handler.wfile.flush()
            handler.wfile.write(b"\r\nok")

        port = self.serve(drip)
        (product / ".git/lcars").mkdir(parents=True)
        (product / ".git/lcars/viewscreen.json").write_text(json.dumps(
            {"url": "http://127.0.0.1:{}/".format(port)}))
        data = fields()
        data["repo"] = dict(data["repo"], path=str(product))
        data["report"] = {"destination": "viewscreen"}
        started = time.monotonic()
        result = self.assemble(data, env={"LCARS_BRIEF_PUBLISHER_TIMEOUT": "2"})
        elapsed = time.monotonic() - started
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("did not answer within 2 seconds", result.stderr)
        self.assertLess(elapsed, 5, "no wall-clock bound: {:.1f}s".format(elapsed))

    # ===================================================================
    # S459 D7 — `file` gets a REAL check, or the document says it was not
    # checked. require_publisher returns immediately for `file` and
    # verifies nothing, so neither may be implied.
    # ===================================================================
    def test_an_unwritable_product_repo_refuses_destination_file(self):
        product = self.product()
        lcars = product / ".git/lcars"
        lcars.mkdir(parents=True)
        lcars.chmod(0o500)
        self.addCleanup(lcars.chmod, 0o700)
        data = fields()
        data["repo"] = dict(data["repo"], path=str(product))
        result = self.assemble(data)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        self.assertIn("is not writable", result.stderr)

    def test_an_unresolvable_root_discloses_that_file_was_not_verified(self):
        data = fields()
        data["repo"] = dict(data["repo"], mode="new-private",
                            path=str(self.directory / "not-created-yet"))
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Standup destination NOT VERIFIED at brief time", result.stdout)
        self.assertIn("does not exist yet", result.stdout)
        self.assertIn("is the first real check", result.stdout)

    # ===================================================================
    # S459 D10 — the artifact verdict is only as good as the shell the
    # brief ran in, so the binary that was verified is RECORDED.
    # ===================================================================
    def test_the_verified_artifact_publisher_is_recorded_and_named(self):
        publisher = self.directory / "publisher.sh"
        publisher.write_text("#!/bin/sh\nexit 0\n")
        publisher.chmod(0o755)
        data = fields()
        data["report"] = {"destination": "artifact"}
        result = self.assemble(data, env={"LCARS_ARTIFACT_BIN": str(publisher)})
        self.assertEqual(result.returncode, 0, result.stderr)
        record = json.loads((self.directory / "fields.work-order.json").read_text())
        self.assertEqual(record["report"].get("publisher"), str(publisher))
        self.assertIn("LCARS_ARTIFACT_BIN=" + str(publisher), result.stdout)
        self.assertIn("run `lcars-ech init` with the SAME value", result.stdout)

    # ===================================================================
    # S459 D9 — EVERY brief-time refusal in ONE pass. Reporting only the
    # first cost the captain two round trips, in the session built to
    # stop round trips.
    # ===================================================================
    def test_both_brief_time_faults_are_reported_in_one_pass(self):
        data = fields()
        del data["viewscreen_permit"]
        del data["viewscreen_permit_source"]
        data["report"] = {"destination": "artifact"}
        result = self.assemble(data)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")
        reason = result.stderr.strip()
        self.assertEqual(len(reason.splitlines()), 1, reason)
        self.assertIn("report.destination 'artifact'", reason)
        self.assertIn("viewscreen_permit must be answered", reason)

    # ===================================================================
    # S459 D3 — a WITHHELD permit must not still order the holodeck step.
    # ===================================================================
    def test_a_withheld_permit_does_not_also_order_the_holodeck_step(self):
        data = fields()
        data["viewscreen_permit"] = False
        data["viewscreen_permit_source"] = "captain declined at brief time"
        result = self.assemble(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("holodeck-first: editor", result.stdout)
        self.assertNotIn("Prototype and review these UI chunks", result.stdout)
        self.assertIn("NO holodeck step for editor", result.stdout)
        self.assertIn("holodeck-first review CANNOT run", result.stdout)
        self.assertIn("Viewscreen permit: WITHHELD", result.stdout)
        granted = fields()
        self.assertIn("holodeck-first: editor", self.assemble(granted).stdout)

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
                del data["viewscreen_permit_source"]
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
        # ---- S459 F54: the report destination is checked at brief time ----
        ("F54 destination unchecked at brief time",
         "    refusal, disclosure = check_deliverable(target, root, root_note,\n"
         "                                            engines.get(\"orchestrator\"))\n",
         "    refusal, disclosure = None, None\n",
         "test_undeliverable_report_destination_is_refused_at_brief_time", {}),
        ("F54 second opinion instead of publish.py's reader",
         '            with deadline(PUBLISHER_DEADLINE, "the artifact publisher"):\n'
         '                publisher_reader()(root, {"engine": engine}, target)',
         '            with deadline(PUBLISHER_DEADLINE, "the artifact publisher"):\n'
         '                raise ValueError("artifact is never deliverable")',
         "test_artifact_destination_is_accepted_when_a_real_publisher_exists", {}),
        ("F54 refusal stops naming what it costs",
         '        "leaving this answer costs the whole run before a line of it is built, "\n',
         "", "test_undeliverable_report_destination_is_refused_at_brief_time", {}),
        ("F54 refusal stops naming what the alternatives deliver",
         '        "deliver: `file` writes every standup, pictures included, under "',
         '        "deliver: something else, under "',
         "test_undeliverable_report_destination_is_refused_at_brief_time", {}),
        # ---- S459 F56: the brief asks for the Holodeck permit, and says why ----
        ("F56 ui chunks assemble with no permit answer",
         "    if ui and viewscreen_permit is None:", "    if False:",
         "test_ui_chunks_with_no_permit_answer_are_refused_at_brief_time", {}),
        ("F56 permit asked for even with no ui chunks",
         "    if ui and viewscreen_permit is None:", "    if viewscreen_permit is None:",
         "test_a_slice_with_no_ui_chunks_is_never_asked_for_the_permit", {}),
        ("F56 ask stops naming the guard that needs it",
         '            "chunks build UI ({}), this work order\'s own holodeck-first rule sends "',
         '            "chunks build UI ({}), and something downstream sends "',
         "test_ui_chunks_with_no_permit_answer_are_refused_at_brief_time", {}),
        ("F56 ask stops naming what happens without it",
         '            "from this record — it can never be added once the run has started, so "',
         '            "from this record, so "',
         "test_ui_chunks_with_no_permit_answer_are_refused_at_brief_time", {}),
        # ---- S459 fix round 1: D1/D2/D3/D6/D7/D8/D9/D10 ----
        ("D1 root not bound through git",
         '    return Path(result.stdout.strip()) / ".git/lcars", None',
         '    return path / ".git/lcars", None',
         "test_the_root_comes_from_git_not_from_string_arithmetic", {}),
        ("D1 document stops naming the root it checked",
         '        "Standup destination checked at brief time against {}; `lcars-ech init` "\n',
         "", "test_the_checked_root_is_named_in_the_document_with_inits_own_formula", {}),
        ("D2 default destination back to artifact",
         '    target = choice(report.get("destination", "file"),',
         '    target = choice(report.get("destination", "artifact"),',
         "test_destination_default_is_file_and_matches_the_init_time_default", {}),
        ("D3 withheld permit still orders the holodeck step",
         "    if ui and viewscreen_permit is False:", "    if False:",
         "test_a_withheld_permit_does_not_also_order_the_holodeck_step", {}),
        ("D6 path fault reported as a missing daemon",
         "    if not path.exists():", "    if False:",
         "test_a_path_fault_is_diagnosed_as_a_path_fault_not_a_missing_daemon", {}),
        ("D7 destination file never actually checked",
         "        if not os.access(existing, os.W_OK):", "        if False:",
         "test_an_unwritable_product_repo_refuses_destination_file", {}),
        ("D7 unverified root passes silently",
         "    if disclosure:", "    if False:",
         "test_an_unresolvable_root_discloses_that_file_was_not_verified", {}),
        ("D8 no wall-clock deadline on the probe",
         "    signal.setitimer(signal.ITIMER_REAL, seconds)",
         "    signal.setitimer(signal.ITIMER_REAL, 0)",
         "test_a_slow_recorded_viewscreen_cannot_hold_the_brief_open", {}),
        ("D9 only the first refusal surfaces",
         '        # D9 — ONE PASS: every brief-time refusal, joined, never just the first.\n'
         '        raise ValueError("; ".join(problems))',
         "        raise ValueError(problems[0])",
         "test_both_brief_time_faults_are_reported_in_one_pass", {}),
        ("D10 verified publisher not recorded",
         '        data["report"]["publisher"] = os.environ.get("LCARS_ARTIFACT_BIN", "")',
         "        pass", "test_the_verified_artifact_publisher_is_recorded_and_named", {}),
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
        # S459, measured: a mutant dropped in a BARE temp directory never ran a
        # single mutated line. brief.sh resolves work-order.py relatively
        # (`$(dirname "${BASH_SOURCE[0]}")/../lcars-eeh/work-order.py`), so a
        # relocated copy died at line 13 with FileNotFoundError — and every
        # variant below was "caught" only because its control crashed on that
        # traceback, whatever the mutation was. The mutants now live in a
        # mirrored skills/ layout, where that lookup still resolves.
        #
        # D4, CORRECTING THE FIRST VERSION OF THIS COMMENT: that repair does
        # NOT make every caught variant meaningful. FOUR are still vacuous one
        # layer down — `required: fault triage buckets`, `termination signal`,
        # `mis-specified done-line` and `fixed means observed` each delete only
        # the FIRST line of a multi-line REQUIRED entry, so the mutant dies on
        # `SyntaxError: ':' expected after dictionary key` instead of running.
        # A tester closed that gap independently and confirmed all four items
        # genuinely ARE enforced, so nothing is hiding behind them — but this
        # harness does not prove it, and the claim is not made here.
        #
        # Also not caught through this path: a mutation of `publish.py`.
        # `SKILLS = WORK_ORDER_PY.resolve().parents[1]` follows the `lcars-eeh`
        # symlink out of the mirror and back into the worktree, so the mutant
        # reads the REAL publish.py, never a mutated copy.
        skills = Path(directory) / "skills"
        (skills / "lcars-brief").mkdir(parents=True)
        for sibling in ("lcars-eeh", "lcars-standup"):
            (skills / sibling).symlink_to(ROOT / "skills" / sibling)
        for index, (name, old, new, control, extra_env) in enumerate(variants):
            if source.count(old) != 1:
                raise AssertionError("mutation must replace exactly one site: " + name)
            script = skills / "lcars-brief" / ("mutant-{}.sh".format(index))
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
