"""Run-wide standups through the real CLI, repository ledgers, JSON and HTML."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest
import uuid


BASELINE = Path("tests/fixtures/standup-mission-baseline.json")


class RunStandup(unittest.TestCase):
    def setUp(self):
        self.repo = Path("tests") / f".standup-run-{uuid.uuid4().hex}"
        self.assertFalse(self.repo.exists(), "fixture must not overwrite existing work")
        self.repo.mkdir()
        self.addCleanup(shutil.rmtree, self.repo)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.data = self.repo / ".git/lcars"
        self.data.mkdir()
        shutil.copytree("skills/lcars-standup", self.data / "test-skill",
                        ignore=shutil.ignore_patterns("__pycache__"))
        self.env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
                    "LCARS_WAIT_NOW": "1796600000"}
        self.save("config.json", {"lcarsVersion": "2026.12.4", "standup": "file"})
        self.save("autopilot.json", {
            "startedAt": 1796590000,
            "scope": {"active": {}},
            "questions": {
                "q-open": {"id": "q-open", "mission": "carried", "raisedAt": 1796590010,
                           "what": "Choose <storage>?\nLong explanation must not appear."},
                "q-answered": {"id": "q-answered", "what": "Resolved question",
                               "answeredAt": 1796590020, "answer": "Use disk"},
            },
        })
        for mid, stage, kind in (("active", "implement", "feature"),
                                 ("carried", "done", "feature"),
                                 ("feature", "done", "feature"),
                                 ("bug", "done", "bug")):
            self.save(f"missions/{mid}/state.json", {
                "id": mid, "type": kind, "stage": stage, "awaitingHuman": False,
                "created": "2026-12-01T00:00:00Z",
            })
            path = self.data / f"missions/{mid}/prd.md"
            path.write_text("# Goal\n\nBuild a local instrument.\n")
            events = [{"ts": 1796590100, "type": "ticket_green", "ticket": "a"}]
            if stage == "done":
                events += [{"ts": 1796590110, "type": "ticket_green", "ticket": "a"},
                           {"ts": 1796590200, "type": "merged"}]
            self.events(f"missions/{mid}/events.jsonl", events)

    def save(self, relative, value):
        path = self.data / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def events(self, relative, entries):
        (self.data / relative).write_text(
            "".join(json.dumps(entry) + "\n" for entry in entries))

    def cli(self, *args):
        result = subprocess.run(
            ["python3", ".git/lcars/test-skill/standup.py", *args],
            cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def snapshot(self, *args):
        self.cli(*args)
        latest = self.data / "standups/latest"
        raw = (latest / "standup.json").read_bytes()
        doc = json.loads(raw)
        self.assert_sources(doc)
        return doc, raw, (latest / "index.html").read_text()

    def assert_sources(self, node):
        if isinstance(node, dict):
            if {"path", "pointer", "kind", "value"} <= node.keys():
                path = self.data / node["path"]
                if node["kind"] == "text":
                    value = path.read_text()
                elif node["kind"] == "jsonl":
                    value = [json.loads(row) for row in path.read_text().splitlines()]
                else:
                    value = json.loads(path.read_text())
                parts = node["pointer"].strip("/").split("/") if node["pointer"] else []
                for part in parts:
                    key = part.replace("~1", "/").replace("~0", "~")
                    value = value[int(key)] if isinstance(value, list) else value[key]
                self.assertEqual(value, node["value"], node)
                return
            for value in node.values():
                self.assert_sources(value)
        elif isinstance(node, list):
            for value in node:
                self.assert_sources(value)

    def test_mission_baseline_byte_identical(self):
        doc, raw, _ = self.snapshot("--mission", "active")
        self.assertEqual(doc["scope"], ["active"])
        self.assertEqual(doc["figures"]["missionsShipped"]["value"], 0)
        self.assertEqual(raw, BASELINE.read_bytes())

    def test_run_counts_all_missions_including_carried_and_done_bug(self):
        mission, _, _ = self.snapshot("--mission", "active")
        doc, _, _ = self.snapshot("--run")
        self.assertEqual(mission["figures"]["missionsShipped"]["value"], 0)
        self.assertEqual(doc["figures"]["missionsShipped"]["value"], 3)
        self.assertEqual(doc["figures"]["bugsFixed"]["value"], 1)
        self.assertEqual(doc["figures"]["ticketsMerged"]["value"], 3)
        self.assertEqual(doc["scope"], ["active", "bug", "carried", "feature"])
        for key in ("missionsShipped", "bugsFixed", "ticketsMerged"):
            self.assertTrue(doc["figures"][key]["sources"])
        self.assertEqual(doc["rightNow"]["humanWaits"]["value"]["measuredMissions"], 4)

    def test_no_missions_is_not_recorded_not_zero(self):
        shutil.rmtree(self.data / "missions")
        doc, _, page = self.snapshot("--run")
        self.assertEqual(doc["scope"], [])
        for key in ("missionsShipped", "bugsFixed"):
            self.assertIsNone(doc["figures"][key]["value"])
            self.assertEqual(doc["figures"][key]["sources"], [])
        self.assertNotIn("ticketsMerged", doc["figures"])
        self.assertIn("not recorded", page)

    def test_scope_includes_directory_with_missing_state_and_does_not_guess(self):
        (self.data / "missions/unrecorded").mkdir()
        doc, _, _ = self.snapshot("--run")
        self.assertEqual(doc["scope"],
                         ["active", "bug", "carried", "feature", "unrecorded"])
        self.assertIsNone(doc["figures"]["missionsShipped"]["value"])
        self.assertIsNone(doc["figures"]["bugsFixed"]["value"])
        self.assertNotIn("ticketsMerged", doc["figures"])

    def test_run_does_not_select_a_mission_named_none(self):
        self.save("missions/None/state.json", {
            "id": "None", "type": "feature", "stage": "implement"})
        self.save("missions/None/waves.json", [{"wave": 1, "tickets": [{"id": "a"}]}])
        doc, _, _ = self.snapshot("--run")
        self.assertIn("None", doc["scope"])
        self.assertEqual(doc["figures"]["missionsShipped"]["value"], 3)
        self.assertEqual(doc["flow"], [])

    def test_open_questions_and_scope_render_from_stored_snapshot(self):
        autopilot = json.loads((self.data / "autopilot.json").read_text())
        autopilot["questions"].update({
            "q-answer-only": {"id": "q-answer-only", "what": "Answer already given",
                              "answer": ""},
            "q-timestamp-only": {"id": "q-timestamp-only", "what": "Answered without text",
                                 "answeredAt": 1796590020},
        })
        self.save("autopilot.json", autopilot)
        doc, _, page = self.snapshot("--run")
        self.assertEqual(doc["rightNow"]["openQuestions"]["value"], 1)
        self.assertEqual(doc["questions"][0]["value"],
                         {"id": "q-open", "firstLine": "Choose <storage>?"})
        self.assertEqual(doc["questions"][0]["sources"][0]["pointer"],
                         "/questions/q-open")
        self.assertEqual(doc["rightNow"]["openQuestions"]["sources"][0]["path"],
                         "autopilot.json")
        self.assertEqual(doc["rightNow"]["scope"]["value"], doc["scope"])
        self.assertIn('<h1 class="title">Repository run</h1>', page)
        self.assertIn("Scope (all repository Mission directories)", page)
        for mid in doc["scope"]:
            self.assertIn(mid, page)
        self.assertIn("q-open", page)
        self.assertIn("Choose &lt;storage&gt;?", page)
        for excluded in ("q-answered", "q-answer-only", "q-timestamp-only",
                         "Long explanation must not appear."):
            self.assertNotIn(excluded, page)
        shutil.rmtree(self.data / "missions")
        (self.data / "autopilot.json").unlink()
        self.cli("--render", ".git/lcars/standups/latest/standup.json")
        self.assertEqual((self.data / "standups/latest/index.html").read_text(), page)

    def test_question_zero_requires_an_explicit_empty_ledger(self):
        self.save("autopilot.json", {"questions": {}})
        doc, _, _ = self.snapshot("--run")
        self.assertEqual(doc["rightNow"]["openQuestions"]["value"], 0)
        self.assertTrue(doc["rightNow"]["openQuestions"]["sources"])
        shutil.rmtree(self.data / "standups")
        self.save("autopilot.json", {})
        doc, _, _ = self.snapshot("--run")
        self.assertIsNone(doc["rightNow"]["openQuestions"]["value"])
        self.assertEqual(doc["rightNow"]["openQuestions"]["sources"], [])

    def test_chunks_count_distinct_recorded_landings_since_run_start(self):
        self.events("decisions.jsonl", [
            {"ts": 1796589999, "what": "merged", "mission": "bug", "via": "approve.sh"},
            {"ts": 1796590200, "what": "merged", "mission": "carried", "via": "approve.sh"},
            {"ts": 1796590201, "what": "merged", "mission": "carried", "via": "approve.sh"},
            {"ts": 1796590000, "what": "merged", "mission": "feature", "via": "approve.sh"},
            {"ts": 1796590300, "what": "checked", "mission": "active"},
        ])
        doc, _, page = self.snapshot("--run")
        self.assertEqual(doc["figures"]["chunksMerged"]["value"], 2)
        paths = {s["path"] for s in doc["figures"]["chunksMerged"]["sources"]}
        self.assertEqual(paths, {"autopilot.json", "decisions.jsonl"})
        self.assertIn("Chunks merged (scoped recorded landings since run start)", page)
        self.assertEqual(doc["figures"]["missionsShipped"]["value"], 3)
        self.assertEqual(doc["figures"]["bugsFixed"]["value"], 1)
        shutil.rmtree(self.data / "standups")
        mission, _, _ = self.snapshot("--mission", "active")
        self.assertNotIn("chunksMerged", mission["figures"])

    def test_chunk_zero_and_unsupported_records_are_distinguished(self):
        self.events("decisions.jsonl", [])
        doc, _, _ = self.snapshot("--run")
        self.assertEqual(doc["figures"]["chunksMerged"]["value"], 0)
        self.assertTrue(doc["figures"]["chunksMerged"]["sources"])
        for entries, autopilot in (
                (None, {"startedAt": 1796590000}),
                ([], {}),
                ([{"what": "merged", "mission": "feature", "via": "approve.sh"}],
                 {"startedAt": 1796590000})):
            with self.subTest(entries=entries, autopilot=autopilot):
                shutil.rmtree(self.data / "standups")
                self.save("autopilot.json", autopilot)
                if entries is None:
                    (self.data / "decisions.jsonl").unlink()
                else:
                    self.events("decisions.jsonl", entries)
                doc, _, _ = self.snapshot("--run")
                self.assertNotIn("chunksMerged", doc["figures"])

    def test_chunks_exclude_landings_outside_declared_directory_scope(self):
        self.events("decisions.jsonl", [
            {"ts": 1796590200, "what": "merged", "mission": "carried",
             "via": "approve.sh"},
            {"ts": 1796590300, "what": "merged", "mission": "outside-scope",
             "via": "approve.sh"},
        ])
        doc, _, page = self.snapshot("--run")
        self.assertEqual(doc["figures"]["chunksMerged"]["value"], 1)
        self.assertEqual(doc["scope"], ["active", "bug", "carried", "feature"])
        self.assertEqual(doc["rightNow"]["scope"]["value"], doc["scope"])
        self.assertNotIn("outside-scope", doc["scope"])
        self.assertEqual({source["path"] for source in
                          doc["figures"]["chunksMerged"]["sources"]},
                         {"autopilot.json", "decisions.jsonl"})
        self.assertIn(
            "Chunks merged (scoped recorded landings since run start)", page)
        self.assertEqual(doc["figures"]["missionsShipped"]["value"], 3)
        self.assertEqual(doc["figures"]["bugsFixed"]["value"], 1)
        self.assertEqual(doc["figures"]["ticketsMerged"]["value"], 3)


if __name__ == "__main__":
    unittest.main()
