"""Drive the standup CLI against real Git repositories; no model or network."""
import json
import base64
import copy
import functools
from html.parser import HTMLParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import runpy
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
import zlib


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "skills/lcars-standup/standup.sh"


def display_injections():
    """Each scalar substitution site, plus values easily mistaken for absence."""
    yield "mission-identity", ("identity",), {"value": "999", "sources": []}
    yield "goal-text", ("goal",), {
        "text": "Unbacked goal", "links": [], "sources": []}
    for field in ("label", "href"):
        yield f"attachment-{field}", ("goal", "links", 0), {
            "label": "Unbacked attachment" if field == "label" else None,
            "href": "file:///unbacked" if field == "href" else None, "sources": []}
    yield "figure-value", ("figures", "missionsShipped"), {
        "label": "Missions shipped (recorded done)", "value": 999, "sources": []}
    yield "delta-display", ("figures", "missionsShipped", "delta"), {
        "value": 999, "display": "+999", "sources": []}
    yield "current-stage", ("rightNow", "stage"), {"value": "verify", "sources": []}
    for field in ("openQuestions", "inFlight", "pastTwoAttempts", "harnessVersion",
                  "questionStatus"):
        yield f"reading-{field}", ("rightNow", field), {
            "label": field, "value": 999, "sources": []}
    for field in ("id", "title", "wave", "state", "workerSessions", "dependencies"):
        value = ["unbacked"] if field == "dependencies" else 999
        yield f"flow-{field}", ("flow", 0, field), {"value": value, "sources": []}
    for section, columns in (
        ("work", ("id", "title", "dependencies")),
        ("stages", ("ts", "stage", "type", "detail")),
        ("gates", ("ticketId", "verdict", "reason", "executed", "gate")),
    ):
        for field in columns:
            value = "pass" if field == "verdict" else 999
            yield f"{section}-{field}", (section, 0), {
                "record": {field: value}, "sources": []}
    for field in ("command", "outcome", "durationSeconds", "timeoutSeconds"):
        yield f"suite-{field}", ("suites", 0, field), {"value": 999, "sources": []}
    for section in ("decisions", "answers"):
        yield f"{section}-record", (section, 0), {
            "record": {"nested": {"claim": "Unbacked"}}, "sources": []}
    yield "question-text", ("questions", 0), {"value": "Unbacked?", "sources": []}
    for name, value in (("zero", 0), ("false", False), ("empty-text", ""),
                        ("unknown-text", "not recorded"), ("empty-array", []),
                        ("empty-object", {})):
        yield f"unsourced-{name}", ("flow", 0, "dependencies"), {
            "value": value, "sources": []}
    for name, record in (
        ("raw-sources-list", {"sources": ["Unbacked quoted source"]}),
        ("raw-sources-map", {"sources": {"nested": "Unbacked quoted source"}}),
        ("raw-sources-empty", {"sources": []}),
        ("raw-key-null", {"Unbacked choice key": None}),
        ("raw-key-empty", {"Unbacked choice key": {}}),
        ("raw-nested-sources", {"nested": [{"sources": ["Unbacked"]}]}),
    ):
        yield name, ("decisions", 0), {"record": record, "sources": []}
    source = [{"path": "missions/main/plan.json", "pointer": "/0/title",
               "kind": "json", "value": "Storage"}]
    yield "raw-key-backed-child", ("decisions", 0), {
        "record": {"Unbacked choice key": {"value": "Storage", "sources": source}},
        "sources": []}
    for name, child in (
        ("scalar", {"value": "Unbacked", "sources": []}),
        ("key", {"Unbacked nested key": None, "sources": []}),
        ("null", {"value": "Unbacked", "sources": None}),
        ("map", {"value": "Unbacked", "sources": {"value": "Not evidence"}}),
        ("list", {"value": "Unbacked", "sources": ["Not evidence"]}),
    ):
        yield f"inherited-sources-{name}-override", ("decisions", 0), {
            "record": {"choice": child}, "sources": source}


DISPLAY_INJECTIONS = list(display_injections())


class Standup(unittest.TestCase):
    def setUp(self):
        scratch = Path(os.environ.get("TMPDIR", ROOT / ".s393/tmp"))
        scratch.mkdir(parents=True, exist_ok=True)
        self.repo = Path(tempfile.mkdtemp(prefix="standup-", dir=scratch))
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.data = self.repo / ".git/lcars"
        self.mission = self.data / "missions/main"
        self.env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        self.env["LCARS_STANDUP_FORBIDDEN_CALL"] = str(self.data / "forbidden-call")
        for name in ("claude", "copilot", "gh", "curl"):
            path = self.data / "bin" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('#!/bin/sh\nprintf "%s\\n" "$0" >> '
                            '"$LCARS_STANDUP_FORBIDDEN_CALL"\nexit 97\n')
            path.chmod(0o755)
        self.env["PATH"] = str(self.data / "bin") + os.pathsep + os.environ["PATH"]
        self.write(self.data / "config.json", {"lcarsVersion": "2026.12.4"})
        self.write(self.mission / "state.json", {
            "id": "main", "title": "Build the recorded goal", "type": "feature",
            "stage": "implement", "created": "2026-12-01T00:00:00Z",
        })
        (self.mission / "prd.md").write_text("# Goal\n\nBuild a local instrument.\n")

    def tearDown(self):
        try:
            self.assertFalse((self.data / "forbidden-call").exists(), "model/network tool invoked")
        finally:
            shutil.rmtree(self.repo)

    @staticmethod
    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def run_cli(self, *args, ok=True):
        result = subprocess.run(
            ["bash", str(getattr(self, "script", SCRIPT)), *args], cwd=self.repo, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10,
            stdin=subprocess.DEVNULL,
            env=self.env,
        )
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        elif ok is False:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result

    def snapshot(self):
        self.run_cli("--mission", "main")
        latest = self.data / "standups/latest"
        self.assertTrue(latest.is_symlink())
        return latest.resolve(), json.loads((latest / "standup.json").read_text())

    def known_run(self):
        state = json.loads((self.mission / "state.json").read_text())
        state.update(awaitingHuman=True, pendingQuestion="Which storage?",
                     attachments=["attachments/spec.md"])
        self.write(self.mission / "state.json", state)
        (self.mission / "attachments").mkdir(exist_ok=True)
        (self.mission / "attachments/spec.md").write_text("Recorded input")
        self.write(self.mission / "pending.json",
                   {"stage": "implement", "questions": ["Which storage?"]})
        self.write(self.mission / "plan.json", [
            {"id": "a", "title": "Storage", "dependencies": []},
            {"id": "b", "title": "Reader", "dependencies": ["a"]},
        ])
        self.write(self.mission / "waves.json", [
            {"wave": 1, "tickets": [{"id": "a", "issue": 21}]},
            {"wave": 2, "tickets": [{"id": "b", "issue": 22}]},
        ])
        self.write(self.mission / "tickets/a/result.json",
                   {"ticketId": "a", "passed": True, "attempts": 9,
                    "newTests": ["tests/storage.py"], "summary": "Stored"})
        self.write(self.mission / "tickets/a/flip-flop.json",
                   {"ticketId": "a", "verdict": "pass", "gate": {"timeoutSecs": 40},
                    "executed": {"tip": "7", "parent": "7", "checked": True}})
        self.write(self.mission / "tickets/b/result.json",
                   {"ticketId": "b", "passed": False, "attempts": 9, "newTests": []})
        self.write(self.mission / "xo/tests.json",
                   {"ran": True, "durationSeconds": 12.5, "timeoutSeconds": 40,
                    "outcome": "passed", "command": "python3 -m unittest"})
        self.write(self.mission / "decisions.json", {"decisions": [{
            "question": "Storage?", "options": ["disk", "memory"], "chose": "disk",
            "why": "Survives restart", "where": "Storage",
        }]})
        self.write(self.mission / "answers.json",
                   {"answers": [{"stage": "plan", "answer": "Use disk",
                                 "questions": ["Storage?"]}]})
        self.events(self.mission, [
            {"ts": 1796083200, "type": "ticket_start", "stage": "implement", "ticket": "a"},
            *[{"ts": 1796083210 + n, "type": "ticket_attempt", "stage": "implement",
               "ticket": "a", "phase": "tdd", "attempt": n} for n in (1, 2, 3)],
            {"ts": 1796083300, "type": "ticket_green", "stage": "implement", "ticket": "a"},
            {"ts": 1796083310, "type": "ticket_attempt", "stage": "implement",
             "ticket": "b", "phase": "tdd", "attempt": 1},
            {"ts": 1796083320, "type": "stage_start", "stage": "implement"},
        ])
        bug = self.data / "missions/bug"
        self.write(bug / "state.json",
                   {"id": "bug", "type": "bug", "parentMission": "main", "stage": "done"})
        self.write(bug / "waves.json", [{"wave": 1, "tickets": [{"id": "fix", "issue": 23}]}])
        self.write(bug / "tickets/fix/result.json",
                   {"passed": True, "newTests": ["tests/fix.py"]})
        self.events(bug, [{"ts": 1796083250, "type": "ticket_green", "ticket": "fix"},
                          {"ts": 1796083260, "type": "merged", "stage": "verify"}])
        self.write(self.data / "missions/unrelated/state.json",
                   {"id": "unrelated", "stage": "done", "type": "bug"})

    @staticmethod
    def events(mission, rows):
        (mission / "events.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in rows))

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
                for part in node["pointer"].strip("/").split("/") if node["pointer"] else []:
                    key = part.replace("~1", "/").replace("~0", "~")
                    value = value[int(key)] if isinstance(value, list) else value[key]
                self.assertEqual(value, node["value"], node)
                return
            for value in node.values():
                self.assert_sources(value)
        elif isinstance(node, list):
            for value in node:
                self.assert_sources(value)

    def assert_rendered_figure(self, directory, key, expected, delta=None):
        html = (directory / "index.html").read_text()
        match = re.search(
            rf'<li data-figure="{key}">.*?<strong>(.*?)</strong>(.*?)</li>', html)
        self.assertIsNotNone(match, key)
        self.assertEqual(float(match[1]), expected, key)
        if delta is not None:
            self.assertIn(f'data-delta="{key}">{delta:+g}</span>', match[2])

    def assert_display_evidence(self, directory, doc):
        class Page(HTMLParser):
            def __init__(self, html):
                super().__init__()
                self.content = []
                self.feed(html)

            def handle_data(self, data):
                self.content.append(data)

            def handle_starttag(self, tag, attrs):
                self.content.extend(value for _, value in attrs if value is not None)

        # Keep lookup keys intact; aliases expose keys that iteration or
        # serialization actually emits, without breaking structural lookups.
        leaves, keys, empty = {}, {}, []

        def source_list(value):
            return isinstance(value, list) and all(
                isinstance(source, dict)
                and set(source) == {"path", "pointer", "kind", "value"}
                and isinstance(source["path"], str)
                and isinstance(source["pointer"], str)
                and source["kind"] in ("json", "jsonl", "text")
                for source in value)

        def visit(node, pointer="", sources=(), raw=False):
            # A source's exact recorded value is raw payload, including any
            # fields named "sources". Outside it, provenance can override an
            # ancestor (including an explicitly empty evidence list).
            raw = raw or any(node == source["value"] for source in sources)
            if isinstance(node, dict) and not raw and "sources" in node:
                sources = node["sources"] if source_list(node["sources"]) else ()
            if isinstance(node, (dict, list)) and not node and not sources:
                empty.append((pointer, node))
            if isinstance(node, dict):
                result = {}
                for key, value in node.items():
                    path = pointer + "/" + key.replace("~", "~0").replace("/", "~1")
                    result[key] = visit(value, path, sources, raw)
                    if not sources:
                        marker = f"S391_EVIDENCE_KEY_{len(keys):06d}_END"
                        keys[marker] = (path, key)
                        result[marker] = result[key]
                return result
            elif isinstance(node, list):
                return [visit(value, f"{pointer}/{i}", sources, raw)
                        for i, value in enumerate(node)]
            marker = f"S391_EVIDENCE_LEAF_{len(leaves):06d}_END"
            leaves[marker] = (pointer, node, sources)
            if re.fullmatch(r"/feed/\d+/record/pictures/\d+/src", pointer):
                # Asset lookup must still decode the archived image while
                # displayed captions/alt text undergo the evidence perturbation.
                asset = directory / node
                marked_asset = marker + asset.suffix
                shutil.copyfile(asset, probe / marked_asset)
                return marked_asset
            return marker

        probe = directory / "evidence-probe"
        probe.mkdir(exist_ok=True)
        if (directory / "img").exists():
            shutil.copytree(directory / "img", probe / "img")
        def rendered_pages(folder):
            return "\n".join(page.read_text() for page in sorted(folder.glob("*.html")))
        try:
            self.write(probe / "standup.json", doc)
            self.run_cli("--render", str(probe / "standup.json"))
            self.assertEqual(rendered_pages(directory), rendered_pages(probe),
                             "displayed page differs from its stored document/template")
            self.write(probe / "standup.json", visit(doc))
            self.run_cli("--render", str(probe / "standup.json"))
            page = "\n".join(Page(rendered_pages(probe)).content)
            for marker, (pointer, value, sources) in leaves.items():
                if marker in page and value is not None:
                    self.assertTrue(sources, f"unsourced displayed scalar: {pointer} = {value!r}")
            for marker, (pointer, key) in keys.items():
                self.assertNotIn(marker, page, f"unsourced displayed key: {pointer} = {key!r}")
            # Empty collections might be displayed values or merely empty row
            # lists. Perturb them individually: structural lists cannot render
            # a scalar, whereas displayed [] / {} must still have evidence.
            for pointer, value in empty:
                candidate = copy.deepcopy(doc)
                parts = pointer.strip("/").split("/")
                parent = candidate
                for part in parts[:-1]:
                    key = part.replace("~1", "/").replace("~0", "~")
                    parent = parent[int(key)] if isinstance(parent, list) else parent[key]
                key = parts[-1].replace("~1", "/").replace("~0", "~")
                parent[int(key) if isinstance(parent, list) else key] = "S391_EMPTY_VALUE"
                self.write(probe / "standup.json", candidate)
                result = self.run_cli("--render", str(probe / "standup.json"), ok=None)
                if result.returncode == 0:
                    page = "\n".join(Page(rendered_pages(probe)).content)
                    self.assertNotIn("S391_EMPTY_VALUE", page,
                                     f"unsourced displayed collection: {pointer} = {value!r}")
        finally:
            shutil.rmtree(probe)

    def test_goal_is_verbatim_and_snapshot_stays_inside_git(self):
        directory, doc = self.snapshot()
        self.assertEqual(doc["goal"]["text"], "# Goal\n\nBuild a local instrument.\n")
        self.assertEqual(doc["goal"]["sources"][0]["path"], "missions/main/prd.md")
        self.assertEqual(doc["mission"], "main")
        self.assertTrue((directory / "index.html").is_file())
        self.assertEqual(subprocess.check_output(
            ["git", "status", "--porcelain"], cwd=self.repo, text=True), "")
        self.assertEqual(doc["figures"]["missionsShipped"]["value"], 0)
        self.assertEqual(doc["figures"]["bugsFixed"]["value"], 0)
        self.assertEqual(doc["figures"]["ticketsMerged"]["value"], 0)
        self.assertEqual(doc["goal"]["links"], [])
        self.assertNotIn("testsAdded", doc["figures"])
        self.assertNotIn("runningSeconds", doc["figures"])
        self.assertNotIn("harnessVersion", doc["figures"])
        self.assertEqual(doc["suites"], [])
        self.assertEqual(doc["flow"], [])
        self.assertEqual(doc["decisions"], [])
        self.assertEqual(doc["questions"], [])
        self.assertNotIn("inFlight", doc["rightNow"])

    def browser(self, page, screenshot=None, width=400, interaction=None):
        result = subprocess.run(
            ["node", str(ROOT / "tests/lib/standup-browser.cjs"), page,
             str(self.repo / "chrome"), str(screenshot) if screenshot else "-", str(width),
             *([interaction] if interaction else [])],
            text=True, capture_output=True, timeout=40, stdin=subprocess.DEVNULL,
            env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def readable_run(self):
        self.known_run()
        nested = {"enabled": True, "checks": [
            {"name": "Storage check", "passed": False, "ts": 1796083200},
            {"futureField": {"explanation": "Retain this recorded extension"}},
        ], "emptyList": [], "emptyMap": {}}
        self.write(self.mission / "tickets/a/flip-flop.json", {
            "ticketId": "a", "verdict": "pass", "gate": nested,
            "executed": {"tip": {"count": 7, "checked": True}},
            "futureGate": {"note": "Unknown gate field"},
        })
        self.write(self.mission / "tickets/b/flip-flop.json", "Legacy gate note")
        self.write(self.mission / "decisions.json", {"decisions": [
            {"question": "Storage?", "chose": nested, "ts": 1796083200},
            ["A scalar list member", {"futureChoice": nested}], False, None,
        ]})
        self.write(self.mission / "answers.json", {"answers": [
            {"answer": nested, "answeredAt": "2026-12-01T00:00:00Z"},
        ]})
        self.events(self.mission, [
            {"ts": 1796083320, "type": "stage_start", "stage": "implement",
             "detail": nested, "futureStage": {"note": "Unknown stage field"}},
            {"ts": 1796083400, "type": "screen_changed",
             "title": "Nested recorded update", "detail": nested,
             "futureEvent": {"note": "Unknown event field"}},
        ])

    def assert_readable_body(self, metrics):
        body = metrics["visibleText"]
        self.assertNotIn("{'", body)
        self.assertNotIn("': '", body)
        self.assertNotRegex(body, r"\b(?:True|False)\b")
        self.assertNotRegex(body, r"[{}]", "rendered records must not dump objects")

    def test_recorded_values_are_readable_in_browser(self):
        self.readable_run()
        directory, doc = self.snapshot()
        metrics = self.browser((directory / "index.html").as_uri())
        self.assert_readable_body(metrics)
        self.assertEqual(metrics["splitHeaderWords"], [], "headers and field labels split words across lines")
        self.assertLessEqual(metrics["width"], metrics["clientWidth"], metrics)
        body = metrics["visibleText"]
        for expected in ("Enabled", "Yes", "No", "Checks", "Item 1", "Name",
                         "Storage check", "Future field", "Explanation",
                         "Retain this recorded extension", "Empty list", "Empty map",
                         "None recorded", "Unknown gate field", "Unknown stage field",
                         "Unknown event field", "A scalar list member",
                         "01 Dec 2026", "00:00:00 UTC", "Answered at"):
            self.assertIn(expected, body)
        self.assertNotIn("1796083200", body)
        self.assertNotIn("2026-12-01T00:00:00", body)
        self.assertIn("Value\nLegacy gate note", body, "unknown scalar records need a named row")
        self.assert_sources(doc)
        self.assert_display_evidence(directory, doc)

    def test_goal_has_no_visible_markdown_markers(self):
        (self.mission / "prd.md").write_text(
            "# Goal\n\n## **Recorded aim**\n"
            "- Keep the **local** instrument.\n"
            "> Read the [design](design.md).\n"
            "1. Preserve `facts` and _evidence_.\n"
            "```text\nNo injected <script>code()</script>\n```\n")
        directory, doc = self.snapshot()
        metrics = self.browser((directory / "index.html").as_uri())
        body = metrics["visibleText"]
        self.assertNotRegex(body, r"(?m)^\s*(?:#{1,6}\s|[-*+>]\s|\d+[.)]\s|`{3}|~{3})")
        for expected in ("Recorded aim", "Keep the local instrument.",
                         "Read the design", "Preserve facts and evidence.",
                         "No injected <script>code()</script>"):
            self.assertIn(expected, body)
        self.assertNotIn("**", body)
        self.assertNotIn("_evidence_", body)
        self.assertIn("# Goal", doc["goal"]["text"], "snapshot must retain the recorded goal")
        self.assertNotIn("<script>", (directory / "index.html").read_text())
        self.assert_display_evidence(directory, doc)

    def test_all_rendered_text_has_composited_browser_contrast(self):
        self.picture_run(count=3)
        picture_event = json.loads((self.mission / "events.jsonl").read_text().splitlines()[-1])
        picture_event["ts"] += 60
        self.readable_run()
        with (self.mission / "events.jsonl").open("a") as ledger:
            ledger.write(json.dumps(picture_event) + "\n")
        directory, _ = self.snapshot()
        for width in (320, 400, 1100):
            with self.subTest(width=width):
                metrics = self.browser((directory / "index.html").as_uri(), width=width)
                self.assertEqual(metrics["unsupportedContrast"], [])
                self.assertGreater(len(metrics["contrast"]), 150)
                captions = [text for text in metrics["contrast"]
                            if text["tag"] == "FIGCAPTION"]
                self.assertEqual({text["captionIndex"] for text in captions}, {0, 1, 2})
                self.assertGreaterEqual(len(captions), 3)
                if width == 320:
                    self.assertGreater(len(captions), 3,
                                       "wrapped captions need every text rectangle measured")
                failures = [text for text in metrics["contrast"] if text["ratio"] < 4.5]
                self.assertEqual(failures, [], "rendered text contrast below 4.5:1")

    def test_phone_table_body_wraps_only_between_words(self):
        self.readable_run()
        directory, _ = self.snapshot()
        for width in (320, 400):
            with self.subTest(width=width):
                metrics = self.browser((directory / "index.html").as_uri(), width=width)
                self.assertEqual(metrics["splitBodyWords"], [],
                                 "table body must wrap whole words")
                self.assertLessEqual(metrics["width"], metrics["clientWidth"])

    def test_phone_nested_fields_stay_inside_table_cells(self):
        self.readable_run()
        nested = {"RecordedExtensibleField" * 8: {
            "checks": [{"description": "UnbrokenRecordedValue" * 20,
                        "reason": "Keep complete recorded words readable. " * 12}],
            "nested": {"details": {"items": [{"note": "Nested recorded detail"}]}}
        }}
        self.write(self.mission / "tickets/a/flip-flop.json", {
            "ticketId": "a", "verdict": "pass", "gate": nested,
            "executed": {"tip": {"count": 7, "checked": True}},
        })
        directory, _ = self.snapshot()
        for width in (320, 400):
            with self.subTest(width=width):
                metrics = self.browser((directory / "index.html").as_uri(), width=width)
                self.assertEqual(metrics["tableOverflow"], [],
                                 "nested table content must not overflow a container or cell")
                self.assertEqual(metrics["splitBodyWords"], [],
                                 "nested table body must wrap whole words")
                self.assertLessEqual(metrics["width"], metrics["clientWidth"],
                                     "tables must scroll locally, never the page")
                self.assertIn("UnbrokenRecordedValue" * 20, metrics["visibleText"])

    def test_short_scalar_lists_are_inline_but_objects_and_long_entries_are_itemized(self):
        self.known_run()
        self.write(self.mission / "decisions.json", {"decisions": [{
            "options": ["disk", "memory"],
            "single": ["a"],
            "scalars": ["<local> & safe", 0, False, None, ""],
            "boundary": ["x" * 80],
            "longEntries": ["y" * 81, "short"],
            "objects": [{"choice": "disk"}, {"choice": "memory"}],
            "nested": [["disk", "memory"], ["a"]],
            "empty": [],
        }]})
        directory, doc = self.snapshot()
        metrics = self.browser((directory / "index.html").as_uri())
        fields = {f["label"]: f for f in metrics["fields"]}
        for label, expected in (
            ("Options", "disk, memory"), ("Single", "a"),
            ("Scalars", "<local> & safe, 0, No, not recorded, "),
            ("Boundary", "x" * 80),
        ):
            self.assertEqual(fields[label]["text"].strip(), expected.strip(),
                             "all short scalar lists must read inline, without Item labels")
            self.assertEqual(fields[label]["items"], [])
        self.assertEqual(fields["Long entries"]["items"], ["Item 1", "Item 2"],
                         "long entry lists must remain itemized")
        self.assertEqual(fields["Objects"]["items"],
                         ["Item 1", "Choice", "Item 2", "Choice"],
                         "object lists must remain itemized")
        self.assertEqual(fields["Nested"]["items"], ["Item 1", "Item 2"],
                         "nested lists must remain itemized")
        self.assertEqual(fields["Empty"]["text"], "None recorded")
        for table in metrics["tables"][:2]:
            dependency = table[0].index("Dependencies")
            row = next(r for r in table[1:] if r[0] == "b")
            self.assertEqual(row[dependency], "a", "singleton dependencies must read inline")
        self.assert_readable_body(metrics)
        self.assertLessEqual(metrics["width"], metrics["clientWidth"], metrics)
        self.assertEqual(metrics["splitHeaderWords"], [])
        self.assert_sources(doc)
        self.assert_display_evidence(directory, doc)

    def test_panel_is_measured_at_phone_width(self):
        self.known_run()
        (self.mission / "prd.md").write_text("LongGoal" * 100)
        directory, _ = self.snapshot()
        metrics = self.browser((directory / "index.html").as_uri())
        self.assertEqual(metrics["viewport"], 400)
        self.assertLessEqual(metrics["width"], metrics["clientWidth"], metrics)
        self.assertGreaterEqual(metrics["left"], 16, metrics)
        self.assertGreaterEqual(metrics["right"], 16, metrics)
        self.assertEqual(metrics["rail"], "row")
        self.assertEqual(metrics["splitHeaderWords"], [], "phone headers split words across lines")
        self.assertEqual(metrics["sections"][-1], "Bridge log")
        html = (directory / "index.html").read_text()
        self.assertIn('class="frame"', html)
        self.assertIn("border-left:var(--rail)", html)
        self.assertIn("grid-template-columns:var(--rail)", html)
        self.assertIn('class="node', html)

    def test_elbows_rail_and_column_share_measured_geometry(self):
        self.known_run()
        directory, _ = self.snapshot()
        metrics = self.browser((directory / "index.html").as_uri(), width=1100)
        geometry = metrics["geometry"]
        self.assertEqual(geometry["stroke"], 148)
        self.assertEqual(geometry["stroke"], geometry["rail"])
        self.assertEqual(geometry["stroke"], geometry["footStroke"])
        self.assertEqual(geometry["topStroke"], geometry["bar"])
        self.assertAlmostEqual(metrics["left"], geometry["railRight"] + geometry["gap"])
        self.assertAlmostEqual(metrics["left"],
                               geometry["capLeft"] + geometry["stroke"] + geometry["gap"])
        self.assertEqual(geometry["rounded"], ["cap", "foot-cap"])
        self.assertAlmostEqual(geometry["railBottom"], geometry["contentBottom"])
        self.assertAlmostEqual(geometry["footTop"] - geometry["railBottom"], geometry["gap"])
        self.assertGreater(float(geometry["fillerHeight"].removesuffix("px")), 0)
        (self.mission / "prd.md").write_text("Recorded long-content goal.\n" * 160)
        longer, _ = self.snapshot()
        extended = self.browser((longer / "index.html").as_uri(), width=1100)["geometry"]
        self.assertGreater(extended["contentHeight"], geometry["contentHeight"] + 2000)
        self.assertGreater(extended["railHeight"], geometry["railHeight"] + 2000,
                           "rail height must follow content, not a constant")
        self.assertAlmostEqual(extended["railBottom"], extended["contentBottom"])
        self.assertAlmostEqual(extended["footTop"] - extended["railBottom"], extended["gap"])

    def test_rail_has_fixed_numbered_palette_segments_and_neutral_slack(self):
        self.known_run()
        directory, _ = self.snapshot()
        geometry = self.browser((directory / "index.html").as_uri(), width=1100)["geometry"]

        def visible_segments(measured):
            return [s for s in measured["railSegments"]
                    if s["width"] > 0 and s["height"] > 0 and s["display"] != "none"
                    and s["visibility"] == "visible" and s["opacity"] > 0
                    and s["color"] != "rgba(0, 0, 0, 0)"]

        segments = visible_segments(geometry)
        self.assertGreater(len(segments), 1, "rail must have separate visible segments")
        self.assertGreater(len({s["color"] for s in segments}), 1,
                           "rail must have varied computed palette colors")
        self.assertGreater(len({s["height"] for s in segments}), 1,
                           "rail segments must have varied heights")
        for segment in segments:
            self.assertRegex(segment["number"], r"^\d+$", "rail segments must be numbered")
            self.assertEqual(segment["width"], geometry["rail"])
            self.assertIn(segment["height"], (19, 38, 84), "colored blocks must not stretch")
        for first, second in zip(segments, segments[1:]):
            self.assertGreaterEqual(second["top"] - first["bottom"], geometry["gap"])
        self.assertEqual(geometry["fillerColor"], "rgb(27, 39, 66)",
                         "only neutral filler may absorb rail slack")
        self.assertGreater(float(geometry["fillerHeight"].removesuffix("px")), 0)
        self.assertAlmostEqual(geometry["railBottom"], geometry["contentBottom"])
        self.assertAlmostEqual(geometry["footTop"] - geometry["railBottom"], geometry["gap"])

        (self.mission / "prd.md").write_text("Recorded long-content goal.\n" * 160)
        longer, _ = self.snapshot()
        extended = self.browser((longer / "index.html").as_uri(), width=1100)["geometry"]
        self.assertEqual(visible_segments(extended), [
            {**s, "top": e["top"], "bottom": e["bottom"]}
            for s, e in zip(segments, visible_segments(extended))],
            "content growth must not change colored segment sizes, colors or numbers")
        self.assertGreater(float(extended["fillerHeight"].removesuffix("px")),
                           float(geometry["fillerHeight"].removesuffix("px")) + 2000)
        self.assertAlmostEqual(extended["railBottom"], extended["contentBottom"])
        self.assertAlmostEqual(extended["footTop"] - extended["railBottom"], extended["gap"])

    def picture_run(self, count=1, moments=1, unique=False):
        self.known_run()
        # A real, deliberately non-tiny PNG makes embedded payload growth observable.
        def chunk(kind, data):
            return (struct.pack(">I", len(data)) + kind + data +
                    struct.pack(">I", zlib.crc32(kind + data)))
        pixels = bytes((n * 71 + n // 256) % 256 for n in range(320 * 200 * 3))
        png = (b"\x89PNG\r\n\x1a\n" +
               chunk(b"IHDR", struct.pack(">IIBBBBB", 320, 200, 8, 2, 0, 0, 0)) +
               chunk(b"IDAT", zlib.compress(b"".join(
                   b"\0" + pixels[n:n + 960] for n in range(0, len(pixels), 960)))) +
               chunk(b"tEXt", b"fixture\0" + pixels) + chunk(b"IEND", b""))
        images = self.mission / "screens"
        images.mkdir(exist_ok=True)
        pictures = []
        for n in range(count):
            payload = (png[:-12] + chunk(b"tEXt", f"view\0{n}".encode()) + png[-12:]
                       if unique else png)
            (images / f"view-{n}.png").write_bytes(payload)
            pictures.append({"path": f"screens/view-{n}.png", "alt": f"View {n}",
                             "width": 320, "height": 200, "caption": f"View {n}",
                             "role": ("before", "after")[n] if count == 2 else "new"})
        self.events(self.mission, [
            {"type": "screen_changed", "ts": 1796083400 + n,
             "title": f"Moment {n:03}", "detail": "A recorded screen change.",
             "pictures": pictures if n == moments - 1 else []}
            for n in range(moments)])

    def test_pictures_embed_recorded_bytes_with_bounded_html_payload(self):
        sizes = []
        for count in (0, 1, 20):
            with self.subTest(pictures=count):
                if (self.data / "missions").exists():
                    shutil.rmtree(self.data / "missions")
                self.write(self.mission / "state.json", {
                    "id": "main", "stage": "implement", "type": "feature"})
                (self.mission / "prd.md").write_text("Goal")
                self.picture_run(count)
                directory, doc = self.snapshot()
                self.assert_sources(doc)
                html = (directory / "index.html").read_text()
                sizes.append(len(html.encode()))
                class Images(HTMLParser):
                    def __init__(self):
                        super().__init__()
                        self.images = []
                        self.links = []
                    def handle_starttag(self, tag, attrs):
                        if tag == "img":
                            self.images.append(dict(attrs))
                        if tag == "a":
                            self.links.append(dict(attrs).get("href"))
                page = Images()
                page.feed(html)
                # ⚠ THE BUDGET BOUNDS THE EMBEDDED BYTES, NOT THE PICTURES. Over
                # the budget, S471 FIX-ROUND-1 shows the rest from the
                # byte-identical copy stored beside the page (`img/<sha>.png`)
                # instead of printing their original paths as dead text. So the
                # count that must stay under the budget is the INLINE one, and
                # EVERY recorded picture must be on the page one way or another.
                inline = [image for image in page.images
                          if image["src"].startswith("data:")]
                beside = [image for image in page.images
                          if image["src"].startswith("img/")]
                self.assertEqual(len(page.images), count,
                                 "every recorded picture must be viewable")
                if count < 20:
                    self.assertEqual(len(inline), count)
                    self.assertEqual(beside, [])
                else:
                    self.assertGreater(len(inline), 0)
                    self.assertLess(len(inline), count)
                    self.assertIn(f"{count - len(inline)} omitted", html)
                    self.assertEqual(len(beside), count - len(inline))
                    for image in beside:
                        self.assertTrue((directory / image["src"]).is_file())
                self.assertFalse(any(link.startswith(("data:", "file:"))
                                     for link in page.links))
                self.assertLessEqual(sum(len(image["src"]) for image in inline),
                                     4 * 1024 * 1024)
                for image in inline:
                    self.assertTrue(image["src"].startswith("data:image/png;base64,"))
                    self.assertEqual(base64.b64decode(image["src"].split(",", 1)[1]),
                                     (self.mission / "screens/view-0.png").read_bytes())
                    self.assertEqual(image["loading"], "lazy")
                    self.assertEqual((image["width"], image["height"]), ("320", "200"))
                    self.assertIn("missions/main/events.jsonl /", html)
                    self.assertIn(image["alt"], html.split("<figcaption>", 1)[1])
                # The renderer must need no live records or original image files.
                shutil.rmtree(self.data / "missions")
                self.run_cli("--render", str(directory / "standup.json"))
                self.assertEqual((directory / "index.html").read_text(), html)
        self.assertGreater(sizes[1] - sizes[0], 250000, sizes)
        self.assertLess(max(sizes) - min(sizes), 4 * 1024 * 1024 + 80000, sizes)

    def test_html_size_scales_with_encoded_payload_until_total_budget(self):
        sizes = []
        for count in (0, 1, 20):
            self.picture_run(count)
            directory, _ = self.snapshot()
            sizes.append((directory / "index.html").stat().st_size)
        print(f"HTML BYTES 0/1/20 pictures: {sizes}", flush=True)
        self.assertGreater(sizes[1] - sizes[0], 250000,
                           f"HTML must carry recorded image bytes: {sizes}")
        self.assertLess(max(sizes) - min(sizes), 4 * 1024 * 1024 + 80000,
                        f"HTML payload exceeded image budget plus bounded markup: {sizes}")

    def test_picture_sources_load_from_file_and_http(self):
        self.picture_run(2, 21)
        events = [json.loads(line) for line in (self.mission / "events.jsonl").read_text().splitlines()]
        events[0]["pictures"] = events[-1]["pictures"]
        self.events(self.mission, events)
        directory, _ = self.snapshot()
        html = (directory / "index.html").read_text()
        self.assertIn('class="shots pair"', html)
        self.assertIn("<figcaption>Before", html)
        self.assertIn("<figcaption>After", html)
        self.assertNotIn("<script", html)
        handler = functools.partial(SimpleHTTPRequestHandler, directory=str(directory))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            for url in (
                    (directory / "index.html").as_uri(),
                    f"http://127.0.0.1:{server.server_port}/index.html",
                    (directory / "feed-2.html").as_uri(),
                    f"http://127.0.0.1:{server.server_port}/feed-2.html"):
                with self.subTest(url=url):
                    metrics = self.browser(url)
                    self.assertEqual(len(metrics["srcs"]), 2)
                    for image in metrics["srcs"]:
                        self.assertTrue(image["loaded"], "embedded picture must load")
                        self.assertTrue(image["src"].startswith("data:image/png;base64,"))
                        self.assertEqual(image["resolved"], image["src"])
                        self.assertEqual(base64.b64decode(image["src"].split(",", 1)[1]),
                                         (self.mission / "screens/view-0.png").read_bytes())
                    self.assertLessEqual(metrics["width"], metrics["clientWidth"])
                    self.assertGreaterEqual(metrics["left"], 16)
                    self.assertGreaterEqual(metrics["right"], 16)
                    before, after = metrics["pictures"]
                    self.assertTrue(before["caption"].startswith("Before — View 0"))
                    self.assertTrue(after["caption"].startswith("After — View 1"))
                    for picture in (before, after):
                        self.assertIn("Sources: missions/main/events.jsonl /",
                                      picture["caption"])
                    self.assertEqual(before["y"], after["y"])
                    self.assertGreater(after["x"], before["x"])
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

    def published_picture_page(self, count=2):
        self.picture_run(count, unique=True)
        self.write(self.data / "autopilot.json", {
            "startedAt": 1796590000, "scope": {"main": {}}})
        self.run_cli("--run")
        directory = (self.data / "standups/latest").resolve()
        publish = runpy.run_path(str(ROOT / "skills/lcars-standup/publish.py"))
        page = directory / "published.html"
        page.write_text(publish["gist_files"](directory)["index.html"]["content"])
        return page

    def test_pictures_expand_offline_without_duplicate_payload_or_layout_drift(self):
        page = self.published_picture_page()
        html = page.read_text()
        for width in (320, 1100):
            with self.subTest(width=width):
                metrics = self.browser(page.as_uri(), width=width, interaction="pointer")
                self.assertEqual(len(metrics["expansion"]), 2)
                self.assertEqual(metrics["networkRequests"], [])
                self.assertLessEqual(metrics["width"], metrics["clientWidth"])
                self.assertGreaterEqual(metrics["left"], 16)
                self.assertGreaterEqual(metrics["right"], 16)
                self.assertEqual(metrics["splitHeaderWords"], [])
                for expansion in metrics["expansion"]:
                    self.assertTrue("expanded" in expansion, "image must be activatable")
                    before, expanded, restored = (
                        expansion[key] for key in ("before", "expanded", "restored"))
                    self.assertTrue(expanded["target"],
                                    "image must navigate to its expanded figure")
                    self.assertTrue(expanded["visible"])
                    self.assertGreater(expanded["width"], before["width"] * 1.25)
                    self.assertTrue(expanded["sameNode"])
                    self.assertEqual(expanded["src"], before["src"])
                    self.assertEqual(html.count(before["src"]), 1)
                    self.assertEqual(expanded["caption"], before["caption"])
                    self.assertIn("Sources: missions/main/events.jsonl /", expanded["caption"])
                    self.assertTrue(expanded["captionUnclipped"])
                    self.assertTrue(expanded["dismissVisible"])
                    self.assertFalse(expanded["scrollLocked"])
                    self.assertTrue(expanded["pageFits"])
                    self.assertTrue(expanded["panUsable"])
                    self.assertFalse(restored["target"])
                    self.assertEqual(restored["width"], before["width"])
                    self.assertTrue(restored["scrollUsable"])
                    self.assertTrue(restored["pageFits"])

    def test_picture_keyboard_open_and_dismiss_have_visible_focus(self):
        page = self.published_picture_page()
        for width in (320, 1100):
            with self.subTest(width=width):
                metrics = self.browser(page.as_uri(), width=width, interaction="keyboard")
                self.assertEqual(metrics["networkRequests"], [])
                self.assertEqual(len(metrics["keyboard"]), 2)
                for picture in metrics["keyboard"]:
                    opener, expanded, dismiss, restored = (
                        picture[key] for key in ("opener", "expanded", "dismiss", "restored"))
                    self.assertTrue(opener["openerFocused"])
                    self.assertTrue(opener["focusVisible"])
                    self.assertTrue(expanded["target"])
                    self.assertGreater(expanded["width"], opener["width"] * 1.25)
                    self.assertEqual(expanded["caption"], opener["caption"])
                    self.assertTrue(dismiss["dismissFocused"],
                                    "the next Tab after expansion must reach Return")
                    self.assertTrue(dismiss["focusVisible"], dismiss)
                    self.assertFalse(restored["target"])
                    self.assertTrue(restored["openerFocused"])
                    self.assertTrue(restored["focusVisible"])
                    self.assertEqual(restored["width"], opener["width"])

    def test_high_resolution_picture_recovers_visible_keyboard_focus_with_long_caption(self):
        page = self.published_picture_page()
        html = page.read_text()

        def chunk(kind, data):
            return (struct.pack(">I", len(data)) + kind + data +
                    struct.pack(">I", zlib.crc32(kind + data)))

        png = (b"\x89PNG\r\n\x1a\n" +
               chunk(b"IHDR", struct.pack(">IIBBBBB", 2400, 1600, 8, 2, 0, 0, 0)) +
               chunk(b"IDAT", zlib.compress((b"\0" + b"\x80" * 7200) * 1600)) +
               chunk(b"IEND", b""))
        image = "data:image/png;base64," + base64.b64encode(png).decode()
        for original in re.findall(r'<img src="([^"]+)"', html):
            html = html.replace(original, image)
        caption = " A high-resolution product screenshot with retained provenance." * 80
        page.write_text(html.replace("</figcaption>", caption + "</figcaption>"))
        for width in (320, 1100):
            with self.subTest(width=width):
                metrics = self.browser(page.as_uri(), width=width, interaction="keyboard")
                self.assertEqual(metrics["networkRequests"], [])
                self.assertEqual(len(metrics["keyboard"]), 2)
                for picture in metrics["keyboard"]:
                    opener, expanded, dismiss, restored = (
                        picture[key] for key in ("opener", "expanded", "dismiss", "restored"))
                    self.assertTrue(expanded["target"])
                    self.assertGreater(expanded["width"], opener["width"] * 1.25)
                    self.assertEqual((expanded["naturalWidth"], expanded["naturalHeight"]),
                                     (2400, 1600))
                    self.assertIn(caption, expanded["caption"])
                    self.assertEqual(expanded["caption"], restored["caption"])
                    self.assertTrue(dismiss["dismissFocused"])
                    self.assertTrue(dismiss["focusVisible"])
                    self.assertFalse(restored["target"])
                    self.assertTrue(restored["openerFocused"])
                    self.assertTrue(restored["focusOutlineVisible"], restored["focusBox"])
                    self.assertEqual(restored["width"], opener["width"])
                    print(f"STRESS FOCUS {width}: {restored['focusBox']} "
                          f"outline={restored['outline']} fully visible", flush=True)

    def test_single_picture_also_enlarges_on_phone_without_page_overflow(self):
        page = self.published_picture_page(count=1)
        metrics = self.browser(page.as_uri(), width=320, interaction="pointer")
        self.assertEqual(metrics["networkRequests"], [])
        picture, = metrics["expansion"]
        self.assertGreater(picture["expanded"]["width"], picture["before"]["width"] * 1.25)
        self.assertTrue(picture["expanded"]["pageFits"])
        self.assertTrue(picture["expanded"]["panUsable"])
        self.assertTrue(picture["expanded"]["captionUnclipped"])
        self.assertFalse(picture["expanded"]["scrollLocked"])
        self.assertEqual(picture["expanded"]["caption"], picture["before"]["caption"])
        self.assertEqual(picture["restored"]["width"], picture["before"]["width"])
        self.assertTrue(picture["restored"]["scrollUsable"])

    def test_picture_links_and_captions_remain_usable_without_styles(self):
        page = self.published_picture_page(count=1)
        metrics = self.browser(page.as_uri(), width=320, interaction="fallback")
        self.assertEqual(metrics["networkRequests"], [])
        picture, = metrics["expansion"]
        self.assertTrue(picture["expanded"]["sameNode"])
        self.assertEqual(picture["expanded"]["caption"], picture["before"]["caption"])
        self.assertTrue(picture["expanded"]["dismissVisible"])
        self.assertFalse(picture["expanded"]["scrollLocked"])
        self.assertFalse(picture["restored"]["target"])
        self.assertTrue(picture["restored"]["scrollUsable"])
    def test_feed_is_newest_first_bounded_and_links_onward(self):
        self.picture_run(0, 45)
        first, _ = self.snapshot()
        directory, doc = self.snapshot()
        self.assert_sources(doc)
        html = (directory / "index.html").read_text()
        self.assertEqual(html.count('<article class="post '), 20)
        self.assertIn("Moment 044", html)
        self.assertIn("Moment 043", html)
        self.assertLess(html.index("Moment 044"), html.index("Moment 043"))
        self.assertNotIn("Moment 024", html)
        self.assertIn('href="feed-2.html"', html)
        self.assertIn(f'href="../{first.name}/index.html"', html)
        self.assertIn("Moment 024", (directory / "feed-2.html").read_text())
        self.assertIn('href="feed-3.html"', (directory / "feed-2.html").read_text())
        self.assertIn("Moment 000", (directory / "feed-3.html").read_text())
        for path in directory.glob("*.html"):
            self.assertLessEqual(path.read_text().count('<article class="post '), 20)

    def test_feed_keeps_evidence_and_rejects_unsourced_claims(self):
        self.picture_run(2, 21)
        directory, doc = self.snapshot()
        self.assertTrue(doc["feed"])
        self.assert_display_evidence(directory, doc)
        doc["feed"][0]["sources"] = []
        self.write(directory / "standup.json", doc)
        self.run_cli("--render", str(directory / "standup.json"))
        with self.assertRaisesRegex(AssertionError, "unsourced displayed"):
            self.assert_display_evidence(directory, doc)
        doc["feed"][0]["sources"] = copy.deepcopy(doc["feed"][1]["sources"])
        doc["feed"][-1]["sources"] = []
        self.write(directory / "standup.json", doc)
        self.run_cli("--render", str(directory / "standup.json"))
        with self.assertRaisesRegex(AssertionError, "unsourced displayed"):
            self.assert_display_evidence(directory, doc)

    def test_template_swap_changes_no_collected_data(self):
        self.picture_run(2)
        first, before = self.snapshot()
        skill = self.data / "panel-template-control"
        shutil.copytree(Path(getattr(self, "script", SCRIPT)).parent, skill)
        template = skill / "template.html"
        template.write_text(template.read_text().replace(
            '<article class="post $status">', '<section class="post $status">').replace(
                "</article>", "</section>"))
        (self.data / "standups").rename(self.data / "stored-standups")
        self.script = skill / "standup.sh"
        directory, after = self.snapshot()
        before.pop("collectedAt")
        after.pop("collectedAt")
        self.assertEqual(before, after, "template swap changed the collector")
        self.assertIn('<section class="post screen">', (directory / "index.html").read_text())

    def test_bad_picture_record_does_not_advance_latest(self):
        self.picture_run(1)
        first, _ = self.snapshot()
        path = self.mission / "events.jsonl"
        baseline = [json.loads(line) for line in path.read_text().splitlines()]
        for field, value in (("path", "../outside.png"), ("width", 0),
                             ("alt", ""), ("role", "after")):
            with self.subTest(field=field, value=value):
                events = copy.deepcopy(baseline)
                events[0]["pictures"][0][field] = value
                self.events(self.mission, events)
                result = self.run_cli("--mission", "main", ok=False)
                self.assertIn("lcars standup:", result.stderr)
                self.assertEqual((self.data / "standups/latest").resolve(), first)

    def test_missing_picture_file_is_reported_and_advances_latest(self):
        self.picture_run(1)
        first, _ = self.snapshot()
        path = self.mission / "events.jsonl"
        events = [json.loads(line) for line in path.read_text().splitlines()]
        events[0]["pictures"][0]["path"] = "screens/missing.png"
        self.events(self.mission, events)

        directory, doc = self.snapshot()
        html = (directory / "index.html").read_text()
        self.assertIn("screens/missing.png", html)
        self.assertIn("image unavailable, not recorded", html)
        self.assertIn("0 embedded; 1 omitted", html)
        self.assertNotIn("<img ", html)
        self.assert_sources(doc)
        self.assertNotEqual(directory, first)
        self.assertEqual((self.data / "standups/latest").resolve(), directory)

    def test_feed_preserves_arbitrary_recorded_decision_values(self):
        self.write(self.mission / "decisions.json", {
            "decisions": [None, "A recorded choice", ["disk", "memory"], 12]})
        directory, doc = self.snapshot()
        self.assertEqual(len(doc["feed"]), 4)
        self.assertIn("A recorded choice", (directory / "index.html").read_text())
        self.assert_sources(doc)
        self.assert_display_evidence(directory, doc)

    def test_known_figures_trace_to_ledger_and_change_with_it(self):
        self.known_run()
        first, doc = self.snapshot()
        self.assert_sources(doc)
        self.assertEqual(set(doc["scope"]), {"main", "bug"})
        for key, expected in {
            "missionsShipped": 1, "bugsFixed": 1, "ticketsMerged": 1,
            "recordedElapsedSeconds": 120,
        }.items():
            self.assertEqual(doc["figures"][key]["value"], expected, key)
            self.assertTrue(doc["figures"][key]["sources"])
            self.assert_rendered_figure(first, key, expected)
        self.assertEqual(doc["rightNow"]["pastTwoAttempts"]["value"], 1)
        self.assertEqual(doc["rightNow"]["inFlight"]["value"], 1)
        self.assertEqual(doc["rightNow"]["openQuestions"]["value"], 1)
        self.assertEqual(doc["rightNow"]["harnessVersion"]["value"], "2026.12.4")
        self.assertEqual([n["state"]["value"] for n in doc["flow"]], ["green", "in-flight"])
        self.assertEqual(doc["flow"][1]["dependencies"]["value"], ["a"])
        self.assertEqual(len(doc["suites"]), 1, "recorded suite omitted")
        self.assertEqual(doc["suites"][0]["durationSeconds"]["value"], 12.5)
        self.assertEqual(doc["suites"][0]["timeoutSeconds"]["value"], 40)
        self.assertEqual(len(doc["decisions"]), 1, "recorded decision omitted")
        self.assertEqual(doc["decisions"][0]["record"]["chose"], "disk")
        self.assertEqual(len(doc["answers"]), 1, "recorded answer omitted")
        self.assertEqual(doc["answers"][0]["record"]["answer"], "Use disk")

        self.write(self.data / "config.json", {"lcarsVersion": "2026.12.5"})
        self.write(self.data / "missions/bug/state.json",
                   {"id": "bug", "parentMission": "main", "type": "bug", "stage": "verify"})
        events = [json.loads(s) for s in (self.mission / "events.jsonl").read_text().splitlines()]
        events.append({"ts": 1796083380, "type": "ticket_attempt", "stage": "implement",
                       "ticket": "b", "phase": "tdd", "attempt": 2})
        events.append({"ts": 1796083381, "type": "ticket_attempt", "stage": "implement",
                       "ticket": "b", "phase": "tdd", "attempt": 3})
        self.events(self.mission, events)
        suite = json.loads((self.mission / "xo/tests.json").read_text())
        suite.update(durationSeconds=19.25, timeoutSeconds=55)
        self.write(self.mission / "xo/tests.json", suite)
        second, changed = self.snapshot()
        self.assert_sources(changed)
        for key, expected in {
            "missionsShipped": 0, "bugsFixed": 0, "ticketsMerged": 0,
            "recordedElapsedSeconds": 181,
        }.items():
            self.assertEqual(changed["figures"][key]["value"], expected, key)
            self.assertNotEqual(doc["figures"][key]["value"],
                                changed["figures"][key]["value"], key)
            self.assert_rendered_figure(second, key, expected)
        self.assertEqual(changed["rightNow"]["pastTwoAttempts"]["value"], 2)
        self.assertEqual(changed["rightNow"]["harnessVersion"]["value"], "2026.12.5")
        self.assertEqual(changed["suites"][0]["durationSeconds"]["value"], 19.25)
        self.assertEqual(changed["suites"][0]["timeoutSeconds"]["value"], 55)
        html = (second / "index.html").read_text()
        self.assertIn("19.25", html)
        self.assertIn("2026.12.5", html)
        self.assertNotEqual((first / "index.html").read_text(), html)

    def test_deltas_use_previous_stored_figures_and_are_mission_scoped(self):
        self.known_run()
        first, baseline = self.snapshot()
        self.assertNotIn("delta", baseline["figures"]["bugsFixed"])
        baseline["figures"]["bugsFixed"]["value"] = 6
        baseline["figures"]["ticketsMerged"]["value"] = 11
        baseline["figures"]["recordedElapsedSeconds"]["value"] = 20
        self.write(first / "standup.json", baseline)
        # A newer standup for another Mission must not become this one's baseline.
        self.run_cli("--mission", "unrelated")
        second, doc = self.snapshot()
        self.assertNotEqual(first, second)
        self.assertEqual(doc["previous"], first.relative_to(self.data).as_posix() + "/standup.json")
        for key, value, delta in (
            ("bugsFixed", 1, -5), ("ticketsMerged", 1, -10),
            ("recordedElapsedSeconds", 120, 100),
        ):
            item = doc["figures"][key]
            self.assertEqual(item["delta"]["value"], delta, key)
            self.assertEqual(item["delta"]["previousValue"], baseline["figures"][key]["value"])
            self.assert_rendered_figure(second, key, value, delta)
        self.assert_sources(doc)

    def test_renderer_reads_only_snapshot_and_template(self):
        self.known_run()
        directory, doc = self.snapshot()
        original = (directory / "index.html").read_text()
        shutil.rmtree(self.data / "missions")
        (self.data / "config.json").unlink()
        (directory / "index.html").unlink()
        self.run_cli("--render", str(directory / "standup.json"))
        self.assertEqual((directory / "index.html").read_text(), original)
        legacy = copy.deepcopy(doc)
        del legacy["identity"]
        self.write(directory / "standup.json", legacy)
        self.run_cli("--render", str(directory / "standup.json"))
        self.assertEqual((directory / "index.html").read_text(), original)
        doc["figures"]["bugsFixed"]["value"] = 27
        self.write(directory / "standup.json", doc)
        self.run_cli("--render", str(directory / "standup.json"))
        self.assert_rendered_figure(directory, "bugsFixed", 27)
        skill = self.data / "template-control"
        shutil.copytree(Path(getattr(self, "script", SCRIPT)).parent, skill)
        template = skill / "template.html"
        source = template.read_text()
        self.assertIn("<strong>$value</strong>", source)
        template.write_text(source.replace("<strong>$value</strong>", "<output>$value</output>"))
        self.script = skill / "standup.sh"
        self.run_cli("--render", str(directory / "standup.json"))
        self.assertIn("<output>27</output>", (directory / "index.html").read_text())

    def test_record_mutations_reach_each_block_and_html_is_escaped(self):
        self.known_run()
        _, before = self.snapshot()
        (self.mission / "prd.md").write_text("Build <script>bad()</script> & keep it local.")
        state = json.loads((self.mission / "state.json").read_text())
        state.update(stage="verify", attachments=[])
        self.write(self.mission / "state.json", state)
        self.write(self.mission / "pending.json",
                   {"stage": "verify", "questions": ["Where?", "When?"]})
        plan = json.loads((self.mission / "plan.json").read_text())
        plan[1].update(title="Read from the record", dependencies=[])
        self.write(self.mission / "approved-plan.json", plan)
        waves = json.loads((self.mission / "waves.json").read_text())
        waves[1]["wave"] = 8
        self.write(self.mission / "waves.json", waves)
        events = [json.loads(s) for s in (self.mission / "events.jsonl").read_text().splitlines()]
        events.extend([
            {"ts": 1796083390, "type": "ticket_flagged", "stage": "implement", "ticket": "a"},
            {"ts": 1796083391, "type": "ticket_green", "stage": "implement", "ticket": "b"},
            {"ts": 1796083400, "type": "stage_done", "stage": "implement"},
        ])
        self.events(self.mission, events)
        self.write(self.mission / "decisions.json", {"decisions": [
            {"question": "Storage?", "chose": "memory", "why": "Ephemeral"}]})
        self.write(self.mission / "answers.json",
                   {"stage": "verify", "answer": "Keep it local", "questions": ["Where?"]})
        self.write(self.mission / "tickets/a/flip-flop.json",
                   {"ticketId": "a", "verdict": "fail", "gate": {"timeoutSecs": 55},
                    "executed": {"tip": "17"}})
        directory, after = self.snapshot()
        self.assert_sources(after)
        self.assertEqual(after["rightNow"]["stage"]["value"], "verify")
        self.assertEqual(after["rightNow"]["openQuestions"]["value"], 2)
        self.assertEqual(after["rightNow"]["inFlight"]["value"], 0)
        self.assertEqual(after["flow"][1]["wave"]["value"], 8)
        self.assertEqual(after["flow"][1]["dependencies"]["value"], [])
        self.assertEqual(after["flow"][0]["state"]["value"], "flagged")
        self.assertEqual(after["goal"]["links"], [])
        self.assertNotEqual(before["goal"], after["goal"])
        html = (directory / "index.html").read_text()
        for expected in ("&lt;script&gt;bad()&lt;/script&gt;", "&amp; keep",
                         "Read from the record", "memory", "Ephemeral", "Keep it local",
                         "stage_done", "<dt>Tip</dt><dd>17</dd>", "flagged",
                         "Where?", "When?"):
            self.assertIn(expected, html)
        self.assertNotIn("<script>", html)

    def test_missing_measurements_are_absent_and_corruption_does_not_move_latest(self):
        self.known_run()
        self.write(self.data / "config.json", {})
        self.write(self.mission / "xo/tests.json",
                   {"ran": False, "durationSeconds": 0, "timeoutSeconds": 45})
        (self.data / "missions/bug/events.jsonl").unlink()
        first, doc = self.snapshot()
        self.assertNotIn("harnessVersion", doc["rightNow"])
        self.assertEqual(doc["suites"], [])
        self.assertNotIn("testsAdded", doc["figures"])
        self.assertNotIn("ticketsMerged", doc["figures"])
        (self.mission / "waves.json").write_text("{broken")
        result = self.run_cli("--mission", "main", ok=False)
        self.assertIn("lcars standup:", result.stderr)
        self.assertEqual((self.data / "standups/latest").resolve(), first)
        self.run_cli("--mission", "../main", ok=False)

    def test_missing_events_do_not_invent_activity_or_lifecycle(self):
        self.known_run()
        (self.mission / "events.jsonl").unlink()
        directory, doc = self.snapshot()
        for node in doc["flow"]:
            for key in ("workerSessions", "state"):
                self.assertEqual(node[key], {"value": None, "sources": []}, key)
        for key in ("inFlight", "pastTwoAttempts"):
            self.assertIsNone(doc["rightNow"][key]["value"], key)
            self.assertEqual(doc["rightNow"][key]["sources"], [], key)
        self.assertNotIn("recordedElapsedSeconds", doc["figures"])
        html = (directory / "index.html").read_text()
        self.assertIn("<td>not recorded</td>", html)
        self.assertNotIn("<td>pending</td>", html)
        self.assertNotIn("<td>green</td>", html)
        self.assertIn('data-reading="inFlight">Tickets in flight (last recorded activity): '
                      '<strong>not recorded</strong>', html)

    def test_questions_require_waiting_details_or_recorded_no_questions(self):
        state = json.loads((self.mission / "state.json").read_text())
        state["awaitingHuman"] = True
        self.write(self.mission / "state.json", state)
        directory, doc = self.snapshot()
        self.assertIsNone(doc["rightNow"]["openQuestions"]["value"])
        self.assertEqual(doc["rightNow"]["openQuestions"]["sources"], [])
        self.assertIn("waiting, details not recorded", (directory / "index.html").read_text())
        self.write(self.mission / "pending.json", {"questions": []})
        _, doc = self.snapshot()
        self.assertIsNone(doc["rightNow"]["openQuestions"]["value"])
        self.write(self.mission / "pending.json", {"questions": [None, "Which storage?"]})
        directory, doc = self.snapshot()
        self.assertIsNone(doc["rightNow"]["openQuestions"]["value"])
        self.assertIn("waiting, details not recorded", (directory / "index.html").read_text())
        self.write(self.mission / "pending.json", {"questions": None})
        _, doc = self.snapshot()
        self.assertIsNone(doc["rightNow"]["openQuestions"]["value"])
        (self.mission / "pending.json").unlink()
        state["awaitingHuman"] = False
        self.write(self.mission / "state.json", state)
        _, doc = self.snapshot()
        self.assertEqual(doc["rightNow"]["openQuestions"]["value"], 0)
        self.assertEqual(doc["rightNow"]["openQuestions"]["sources"][0]["pointer"],
                         "/awaitingHuman")
        del state["awaitingHuman"]
        self.write(self.mission / "state.json", state)
        self.write(self.mission / "pending.json", {"questions": []})
        _, doc = self.snapshot()
        self.assertEqual(doc["rightNow"]["openQuestions"]["value"], 0)
        self.assertEqual(doc["rightNow"]["openQuestions"]["sources"][0]["path"],
                         "missions/main/pending.json")
        state["pendingQuestion"] = "Unresolved?"
        self.write(self.mission / "state.json", state)
        _, doc = self.snapshot()
        self.assertIsNone(doc["rightNow"]["openQuestions"]["value"])
        (self.mission / "pending.json").unlink()
        _, doc = self.snapshot()
        self.assertIsNone(doc["rightNow"]["openQuestions"]["value"])

    def test_sparse_measurements_are_visible_and_deltas_stay_unknown(self):
        self.known_run()
        first, _ = self.snapshot()
        (self.mission / "prd.md").unlink()
        self.write(self.mission / "state.json", {"id": "main"})
        (self.data / "config.json").unlink()
        self.write(self.mission / "plan.json", [{"id": "a"}])
        self.write(self.mission / "waves.json", [{"wave": 0, "tickets": [{"id": "a"}]}])
        self.write(self.mission / "xo/tests.json", {"ran": True, "durationSeconds": 0})
        self.write(self.mission / "tickets/a/flip-flop.json",
                   {"ticketId": "a", "verdict": "pass"})
        self.events(self.mission, [{"type": "stage_start", "detail": ""}])
        directory, doc = self.snapshot()
        self.assertEqual(doc["goal"], {
            "text": "Goal not recorded in the available work order or Mission PRD.",
            "unavailable": True, "sources": [], "links": []})
        self.assertEqual(doc["rightNow"]["stage"], {"value": None, "sources": []})
        self.assertNotIn("harnessVersion", doc["rightNow"])
        for key in ("missionsShipped", "bugsFixed"):
            self.assertIsNone(doc["figures"][key]["value"], key)
            self.assertEqual(doc["figures"][key]["sources"], [], key)
            self.assertNotIn("delta", doc["figures"][key])
        self.assertNotIn("ticketsMerged", doc["figures"])
        self.assertNotIn("recordedElapsedSeconds", doc["figures"])
        self.assertEqual(doc["suites"][0]["durationSeconds"]["value"], 0)
        html = (directory / "index.html").read_text()
        self.assertIn("<pre>Goal not recorded in the available work order or Mission PRD.</pre>", html)
        self.assertIn("<td>a</td><td>not recorded</td><td>0</td>", html)
        self.assertIn("<td>stage_start</td><td></td>", html)
        self.assertIn("<td>pass</td><td>not recorded</td>", html)
        self.assertIn("<td>not recorded</td><td>not recorded</td><td>0</td>"
                      "<td>not recorded</td>", html)
        self.assert_display_evidence(directory, doc)
        self.assert_sources(doc)
        # A recorded total must not subtract a missing (or unsourced) baseline.
        self.write(self.mission / "state.json",
                   {"id": "main", "stage": "done", "type": "feature"})
        directory, restored = self.snapshot()
        self.assertEqual(restored["figures"]["missionsShipped"]["value"], 2)
        self.assertNotIn("delta", restored["figures"]["missionsShipped"])
        self.assert_display_evidence(directory, restored)
        baseline = json.loads((directory / "standup.json").read_text())
        baseline["figures"]["missionsShipped"]["sources"] = []
        self.write(directory / "standup.json", baseline)
        _, doc = self.snapshot()
        self.assertNotIn("delta", doc["figures"]["missionsShipped"])
        self.assertTrue(first.is_dir())

    def test_recorded_empty_events_preserve_real_zero_and_pending(self):
        self.known_run()
        self.events(self.mission, [])
        state = json.loads((self.mission / "state.json").read_text())
        state["awaitingHuman"] = False
        self.write(self.mission / "state.json", state)
        directory, doc = self.snapshot()
        for node in doc["flow"]:
            self.assertEqual(node["workerSessions"]["value"], 0)
            self.assertEqual(node["state"]["value"], "pending")
            for key in ("workerSessions", "state"):
                self.assertEqual(node[key]["sources"][0]["path"], "missions/main/events.jsonl")
                self.assertEqual(node[key]["sources"][0]["value"], [])
        for key in ("inFlight", "pastTwoAttempts", "openQuestions"):
            self.assertEqual(doc["rightNow"][key]["value"], 0)
        html = (directory / "index.html").read_text()
        self.assertIn("<td>pending</td><td>0</td>", html)
        self.assertIn('data-reading="inFlight">Tickets in flight (last recorded activity): '
                      '<strong>0</strong>', html)
        self.assertIn("<td>pass</td>", html)
        self.assertIn("<td>Storage</td>", html)
        self.assertIn("<td>Reader</td>", html)
        self.assert_display_evidence(directory, doc)
        self.events(self.mission, [{"type": "stage_start", "stage": "implement"}])
        directory, doc = self.snapshot()
        self.assertEqual(doc["flow"][0]["state"]["value"], "pending")
        self.assert_display_evidence(directory, doc)

    def test_partial_child_states_do_not_fabricate_merged_or_bug_totals(self):
        self.known_run()
        child = self.data / "missions/bug"
        self.write(child / "state.json", {"id": "bug", "parentMission": "main",
                                        "stage": "done"})
        directory, doc = self.snapshot()
        self.assertEqual(doc["figures"]["missionsShipped"]["value"], 1)
        self.assertIsNone(doc["figures"]["bugsFixed"]["value"])
        self.assertEqual(doc["figures"]["bugsFixed"]["sources"], [])
        self.assertEqual(doc["figures"]["ticketsMerged"]["value"], 1)
        self.assert_display_evidence(directory, doc)
        self.write(child / "state.json", {"id": "bug", "parentMission": "main",
                                        "type": "bug"})
        directory, doc = self.snapshot()
        for key in ("missionsShipped", "bugsFixed"):
            self.assertIsNone(doc["figures"][key]["value"])
        self.assertNotIn("ticketsMerged", doc["figures"])
        self.assert_display_evidence(directory, doc)
        self.write(child / "state.json", {"id": "bug", "parentMission": "main",
                                        "stage": "done", "type": "bug"})
        (child / "events.jsonl").unlink()
        directory, doc = self.snapshot()
        self.assertEqual(doc["figures"]["bugsFixed"]["value"], 1)
        self.assertNotIn("ticketsMerged", doc["figures"])
        self.assert_display_evidence(directory, doc)
        self.events(child, [{"type": "merged"}, {"type": "ticket_green"}])
        _, doc = self.snapshot()
        self.assertNotIn("ticketsMerged", doc["figures"])

    def test_all_displayed_readings_have_evidence(self):
        self.known_run()
        for _ in range(2):
            directory, doc = self.snapshot()
            self.assert_display_evidence(directory, doc)
            self.assert_sources(doc)

    def test_display_guard_rejects_unsourced_work_title(self):
        self.known_run()
        directory, doc = self.snapshot()
        doc["work"] = [{"record": {"title": 999}, "sources": []}]
        self.write(directory / "standup.json", doc)
        self.run_cli("--render", str(directory / "standup.json"))
        self.assertIn("<td>999</td>", (directory / "index.html").read_text())
        with self.assertRaisesRegex(AssertionError, "unsourced displayed"):
            self.assert_display_evidence(directory, doc)

    def test_display_guard_rejects_unsourced_gate_verdict(self):
        self.known_run()
        directory, doc = self.snapshot()
        doc["gates"] = [{"record": {"verdict": "pass"}, "sources": []}]
        self.write(directory / "standup.json", doc)
        self.run_cli("--render", str(directory / "standup.json"))
        self.assertIn("<td>pass</td>", (directory / "index.html").read_text())
        with self.assertRaisesRegex(AssertionError, "unsourced displayed"):
            self.assert_display_evidence(directory, doc)

    def test_display_guard_rejects_each_rendered_value_site(self):
        self.known_run()
        directory, baseline = self.snapshot()
        for name, path, value in DISPLAY_INJECTIONS:
            with self.subTest(injection=name):
                doc = copy.deepcopy(baseline)
                parent = doc
                for part in path[:-1]:
                    parent = parent[part]
                parent[path[-1]] = value
                self.write(directory / "standup.json", doc)
                self.run_cli("--render", str(directory / "standup.json"))
                self.assert_sources(doc)
                with self.assertRaisesRegex(AssertionError, "unsourced displayed"):
                    self.assert_display_evidence(directory, doc)
                print(f"DISPLAY INJECTION REJECTED {name}", flush=True)

    def test_display_guard_checks_raw_keys_and_source_overrides(self):
        self.known_run()
        directory, baseline = self.snapshot()
        source = baseline["decisions"][0]["sources"]
        for name, row in (
            ("key-with-backed-child", {
                "record": {"Unbacked choice key": {"value": "disk", "sources": source}},
                "sources": []}),
            ("nested-empty-override", {
                "record": {"choice": {"value": "Unbacked", "sources": []}},
                "sources": source}),
            ("nested-key-empty-override", {
                "record": {"choice": {"Unbacked nested key": None, "sources": []}},
                "sources": source}),
        ):
            with self.subTest(injection=name):
                doc = copy.deepcopy(baseline)
                doc["decisions"] = [row]
                self.write(directory / "standup.json", doc)
                self.run_cli("--render", str(directory / "standup.json"))
                with self.assertRaisesRegex(AssertionError, "unsourced displayed"):
                    self.assert_display_evidence(directory, doc)
                print(f"DISPLAY INJECTION REJECTED {name}", flush=True)

    def test_display_guard_accepts_recorded_arbitrary_source_named_data(self):
        self.known_run()
        source = {"path": "missions/main/plan.json", "pointer": "/0/title",
                  "kind": "json", "value": "Storage"}
        for value in ([], ["Quoted source"], {"nested": None},
                      [{"value": "Quoted value", "sources": []}], [source]):
            with self.subTest(raw_sources=value):
                self.write(self.mission / "decisions.json", {"decisions": [{
                    "sources": value, "Raw choice key": {"sources": [], "value": None},
                }]})
                directory, doc = self.snapshot()
                self.assertIn("Raw choice key", (directory / "index.html").read_text())
                self.assert_display_evidence(directory, doc)
                self.assert_sources(doc)

    def test_unknown_reading_keys_have_static_attributes_and_captions(self):
        self.known_run()
        self.snapshot()
        directory, doc = self.snapshot()
        for section in ("figures", "rightNow"):
            doc[section]["UnbackedFigureAttribute"] = {
                "label": "Unbacked caption", "value": None, "sources": []}
        self.write(directory / "standup.json", doc)
        self.run_cli("--render", str(directory / "standup.json"))
        html = (directory / "index.html").read_text()
        self.assertNotIn("UnbackedFigureAttribute", html)
        self.assertNotIn("Unbacked caption", html)
        self.assertIn("Recorded reading", html)
        self.assert_display_evidence(directory, doc)
        doc["figures"]["AdditionalRecordedReading"] = copy.deepcopy(
            doc["figures"]["bugsFixed"])
        doc["rightNow"]["AdditionalRecordedReading"] = copy.deepcopy(
            doc["rightNow"]["harnessVersion"])
        self.write(directory / "standup.json", doc)
        self.run_cli("--render", str(directory / "standup.json"))
        html = (directory / "index.html").read_text()
        self.assertNotIn("AdditionalRecordedReading", html)
        self.assertIn('data-figure="recordedReading"><span>Recorded reading</span>: '
                      '<strong>1</strong>(delta <span data-delta="recordedReading">+0</span>)',
                      html)
        self.assertIn('data-reading="recordedReading">Recorded reading: '
                      '<strong>2026.12.4</strong>', html)
        self.assert_display_evidence(directory, doc)
        self.assert_sources(doc)

    def test_display_guard_rejects_dynamic_keys_in_attributes(self):
        self.known_run()
        directory, doc = self.snapshot()
        skill = self.data / "dynamic-key-control"
        shutil.copytree(Path(getattr(self, "script", SCRIPT)).parent, skill)
        renderer = skill / "standup.py"
        renderer.write_text(renderer.read_text().replace(
            "key=reading_key(key)", "key=text(key)"))
        self.script = skill / "standup.sh"
        for section in ("figures", "rightNow"):
            with self.subTest(section=section):
                candidate = copy.deepcopy(doc)
                candidate[section]["UnbackedFigureAttribute"] = {
                    "label": "Unbacked caption", "value": None, "sources": []}
                self.write(directory / "standup.json", candidate)
                self.run_cli("--render", str(directory / "standup.json"))
                self.assertIn("UnbackedFigureAttribute",
                              (directory / "index.html").read_text())
                with self.assertRaisesRegex(AssertionError, "unsourced displayed key"):
                    self.assert_display_evidence(directory, candidate)
                print(f"DISPLAY INJECTION REJECTED dynamic-{section}-attribute", flush=True)

    def test_display_guard_follows_swapped_template_text_and_attributes(self):
        self.known_run()
        directory, doc = self.snapshot()
        skill = self.data / "evidence-template"
        shutil.copytree(Path(getattr(self, "script", SCRIPT)).parent, skill)
        template = skill / "template.html"
        template.write_text(template.read_text()
                            .replace("<strong>$value</strong>", "<output>$value</output>")
                            .replace("<pre>$goal</pre>", '<input value="$goal">'))
        self.script = skill / "standup.sh"
        self.run_cli("--render", str(directory / "standup.json"))
        self.assert_display_evidence(directory, doc)
        doc["goal"].update(text="Attribute-only claim", sources=[])
        self.write(directory / "standup.json", doc)
        self.run_cli("--render", str(directory / "standup.json"))
        with self.assertRaisesRegex(AssertionError, "unsourced displayed scalar: /goal/text"):
            self.assert_display_evidence(directory, doc)

    def test_partial_event_fields_are_not_zero_or_pending(self):
        self.known_run()
        self.write(self.mission / "waves.json", [{"tickets": [{"id": "a"}]}])
        for events, sessions, lifecycle in (
            ([{"type": "ticket_attempt", "ticket": "a"}], None, "in-flight"),
            ([{"type": "ticket_attempt", "phase": "tdd"}], None, None),
            ([{"ticket": "a"}], None, None),
        ):
            with self.subTest(events=events):
                self.events(self.mission, events)
                directory, doc = self.snapshot()
                node = doc["flow"][0]
                self.assertEqual(node["workerSessions"]["value"], sessions)
                self.assertEqual(node["state"]["value"], lifecycle)
                self.assertIsNone(node["wave"]["value"])
                self.assertIsNone(doc["rightNow"]["pastTwoAttempts"]["value"])
                if lifecycle is None:
                    self.assertIsNone(doc["rightNow"]["inFlight"]["value"])
                self.assert_display_evidence(directory, doc)
        # A partial timestamp must not turn a known elapsed time into a stale one.
        self.events(self.mission, [{"ts": 1796083320, "type": "stage_start"},
                                   {"type": "stage_done"}])
        _, doc = self.snapshot()
        self.assertNotIn("recordedElapsedSeconds", doc["figures"])

    def test_blank_or_invalid_discriminators_do_not_prove_inactivity(self):
        self.known_run()
        child = self.data / "missions/bug"
        child_state = {"id": "bug", "parentMission": "main",
                       "stage": "done", "type": "bug"}
        merged = [{"type": "merged"}, {"type": "ticket_green", "ticket": "fix"}]
        for invalid in ("", " \t\n", None, 0, False, [], {}):
            for field in ("type", "ticket", "phase"):
                with self.subTest(event_field=field, invalid=invalid):
                    event = {"type": "ticket_attempt", "ticket": "a", "phase": "tdd"}
                    event[field] = invalid
                    self.events(self.mission, [event])
                    directory, doc = self.snapshot()
                    node = doc["flow"][0]
                    self.assertEqual(node["workerSessions"], {"value": None, "sources": []})
                    self.assertIsNone(doc["rightNow"]["pastTwoAttempts"]["value"])
                    if field == "phase":
                        self.assertEqual(node["state"]["value"], "in-flight")
                        self.assertEqual(doc["rightNow"]["inFlight"]["value"], 1)
                    else:
                        self.assertEqual(node["state"], {"value": None, "sources": []})
                        self.assertIsNone(doc["rightNow"]["inFlight"]["value"])
                    self.assert_display_evidence(directory, doc)
                    self.assert_sources(doc)
            self.events(self.mission, [])
            for field in ("stage", "type"):
                with self.subTest(child_field=field, invalid=invalid):
                    self.write(child / "state.json", {**child_state, field: invalid})
                    directory, doc = self.snapshot()
                    self.assertEqual(doc["figures"]["bugsFixed"],
                                     {"label": "Bugs fixed (recorded done)",
                                      "value": None, "sources": []})
                    if field == "stage":
                        self.assertIsNone(doc["figures"]["missionsShipped"]["value"])
                        self.assertNotIn("ticketsMerged", doc["figures"])
                    else:
                        self.assertEqual(doc["figures"]["missionsShipped"]["value"], 1)
                        self.assertEqual(doc["figures"]["ticketsMerged"]["value"], 1)
                    self.assert_display_evidence(directory, doc)
                    self.assert_sources(doc)
            self.write(child / "state.json", child_state)
            for event in ({"type": invalid}, {"type": "ticket_green", "ticket": invalid}):
                with self.subTest(merge_event=event):
                    self.events(child, [*merged, event])
                    directory, doc = self.snapshot()
                    self.assertNotIn("ticketsMerged", doc["figures"])
                    self.assert_display_evidence(directory, doc)
                    self.assert_sources(doc)
            self.events(child, merged)
        # An empty PRD does not establish a goal; other recorded strings stay intact.
        (self.mission / "prd.md").write_text("")
        self.events(self.mission, [{"type": "ticket_attempt", "ticket": "a", "phase": "tdd "},
                                   {"type": "ticket_green", "ticket": "a"}])
        directory, doc = self.snapshot()
        self.assertEqual(doc["goal"]["text"],
                         "Goal not recorded in the available work order or Mission PRD.")
        self.assertEqual(doc["flow"][0]["workerSessions"]["value"], 0)
        self.assertEqual(doc["flow"][0]["state"]["value"], "green")
        self.assertEqual(doc["flow"][1]["state"]["value"], "pending")
        self.assertEqual(doc["rightNow"]["inFlight"]["value"], 0)
        self.assertEqual(doc["rightNow"]["pastTwoAttempts"]["value"], 0)
        self.assert_display_evidence(directory, doc)
        self.assert_sources(doc)

    def test_default_controls_reject_broken_implementations(self):
        source = (SCRIPT.parent / "standup.py").read_text()
        mutants = [
            ("shipped-count", "len(shipped) if stages_complete else None",
             "0 if stages_complete else None",
             "test_known_figures_trace_to_ledger_and_change_with_it"),
            ("empty-is-not-shipped", "len(shipped) if stages_complete else None",
             "1 if stages_complete else None",
             "test_goal_is_verbatim_and_snapshot_stays_inside_git"),
            ("frozen-page", 'value=text(item["value"]), delta=delta',
             'value=text(0), delta=delta',
             "test_known_figures_trace_to_ledger_and_change_with_it"),
            ("zero-baseline", 'old = prior["figures"][key]["value"]', "old = 0",
             "test_deltas_use_previous_stored_figures_and_are_mission_scoped"),
            ("cross-mission-baseline", 'if prior["mission"] != mission:', "if False:",
             "test_deltas_use_previous_stored_figures_and_are_mission_scoped"),
            ("worker-history", "len(attempts) if sessions_complete else None",
             "0 if sessions_complete else None",
             "test_known_figures_trace_to_ledger_and_change_with_it"),
            ("question-count", 'enumerate(pending.get("questions") or [])', "enumerate([])",
             "test_record_mutations_reach_each_block_and_html_is_escaped"),
            ("suite-omitted", 'if suite.get("ran") is True:', "if False:",
             "test_known_figures_trace_to_ledger_and_change_with_it"),
            ("ledger-omitted", 'entries = ledger.get(key, [])', "entries = []",
             "test_known_figures_trace_to_ledger_and_change_with_it"),
            ("wrong-provenance", '"pointer": pointer, "kind": kind, "value": value',
             '"pointer": "", "kind": kind, "value": value',
             "test_known_figures_trace_to_ledger_and_change_with_it"),
            ("unsafe-html", 'else goal_text(doc["goal"]["text"])',
             'else doc["goal"]["text"]',
             "test_record_mutations_reach_each_block_and_html_is_escaped"),
            ("live-render", "doc = load(document)",
             'doc = collect(document.parents[2], load(document)["mission"])',
             "test_renderer_reads_only_snapshot_and_template"),
            ("fixed-markup", 'template = (HERE / "template.html").read_text()',
             'template = (HERE / "template.html").read_text().replace('
             '"<output>$value</output>", "<strong>$value</strong>")',
             "test_renderer_reads_only_snapshot_and_template"),
            ("invented-tests", '    return {\n        "schemaVersion": 1',
             '    figures["testsAdded"] = {"label": "Tests added", "value": 42, "sources": []}\n'
             '    return {\n        "schemaVersion": 1',
             "test_goal_is_verbatim_and_snapshot_stays_inside_git"),
            ("missing-merge-is-zero", "    if not merge_records_complete:",
             "    if False:",
             "test_missing_measurements_are_absent_and_corruption_does_not_move_latest"),
            ("model-call", "        doc = collect(root, args.mission)",
             '        subprocess.run(["copilot", "--version"], check=False)\n'
             "        doc = collect(root, args.mission)",
             "test_goal_is_verbatim_and_snapshot_stays_inside_git"),
            ("error-is-success", "sys.exit(1)", "sys.exit(0)",
             "test_missing_measurements_are_absent_and_corruption_does_not_move_latest"),
            ("missing-events-workers", "len(attempts) if sessions_complete else None",
             "len(attempts)",
             "test_missing_events_do_not_invent_activity_or_lifecycle"),
            ("missing-events-in-flight", "if activity_sources else None, activity_sources",
             "if activity_sources else 0, activity_sources",
             "test_missing_events_do_not_invent_activity_or_lifecycle"),
            ("missing-events-past-two", "if session_sources else None, session_sources",
             "if session_sources else 0, session_sources",
             "test_missing_events_do_not_invent_activity_or_lifecycle"),
            ("missing-events-pending", "if lifecycle_complete else None,",
             'if lifecycle_complete else "pending",',
             "test_missing_events_do_not_invent_activity_or_lifecycle"),
            ("missing-question-is-zero", "len(questions) if question_sources else None",
             "len(questions)",
             "test_questions_require_waiting_details_or_recorded_no_questions"),
            ("missing-goal-is-empty", 'goal.update(text=GOAL_NOT_RECORDED, unavailable=True)',
             'goal.update(text="", unavailable=True)',
             "test_sparse_measurements_are_visible_and_deltas_stay_unknown"),
            ("swallowed-real-zero", 'return "not recorded" if value is None',
             'return "not recorded" if not value',
             "test_recorded_empty_events_preserve_real_zero_and_pending"),
            ("lost-real-pending", 'if relevant else "pending"', 'if relevant else None',
             "test_recorded_empty_events_preserve_real_zero_and_pending"),
            ("unsourced-displayed-figure", '    return {\n        "schemaVersion": 1',
             '    figures["unbackedReading"] = {"label": "Unbacked", "value": 42, "sources": []}\n'
             '    return {\n        "schemaVersion": 1',
             "test_all_displayed_readings_have_evidence"),
            ("partial-stage-is-done-count", "stages_complete = all(",
             "stages_complete = True or all(",
             "test_partial_child_states_do_not_fabricate_merged_or_bug_totals"),
            ("missing-bug-type-is-zero", "bug_types_complete = stages_complete and all(",
             "bug_types_complete = stages_complete or all(",
             "test_partial_child_states_do_not_fabricate_merged_or_bug_totals"),
            ("sparse-cells-are-empty", 'item["record"].get(key)', 'item["record"].get(key, "")',
             "test_sparse_measurements_are_visible_and_deltas_stay_unknown"),
            ("partial-events-are-typed", 'all(recorded_string(e.get("type")) for e in events)',
             "True",
             "test_partial_event_fields_are_not_zero_or_pending"),
            ("partial-elapsed-is-stale", "if stamps and len(stamps) == len(selected_events):",
             "if stamps:",
             "test_partial_event_fields_are_not_zero_or_pending"),
            ("unsourced-baseline-is-measured", 'or not prior["figures"][key].get("sources")',
             "or False",
             "test_sparse_measurements_are_visible_and_deltas_stay_unknown"),
            ("blank-discriminators-are-complete",
             "return isinstance(value, str) and bool(value.strip())",
             "return isinstance(value, str)",
             "test_blank_or_invalid_discriminators_do_not_prove_inactivity"),
            ("dynamic-figure-attribute", 'fragment("figure", key=reading_key(key)',
             'fragment("figure", key=text(key)',
             "test_all_displayed_readings_have_evidence"),
            ("dynamic-reading-attribute", 'fragment("reading", key=reading_key(key)',
             'fragment("reading", key=text(key)',
             "test_all_displayed_readings_have_evidence"),
            ("dynamic-delta-attribute", 'fragment("delta", key=reading_key(key)',
             'fragment("delta", key=text(key)',
             "test_all_displayed_readings_have_evidence"),
        ]
        for name, path, value in DISPLAY_INJECTIONS:
            target = "doc" + "".join(f"[{part!r}]" for part in path)
            mutants.append((
                f"display-{name}", "        doc = collect(root, args.mission)",
                "        doc = collect(root, args.mission)\n"
                f"        {target} = {value!r}",
                "test_all_displayed_readings_have_evidence"))
        for name, old, new, method in mutants:
            with self.subTest(mutation=name):
                self.assertEqual(source.count(old), 1, name)
                mutated = source.replace(old, new)
                compile(mutated, name, "exec")
                skill = self.data / "mutations" / name
                shutil.copytree(SCRIPT.parent, skill)
                (skill / "standup.py").write_text(mutated)
                case = Standup(method)
                case.script = skill / "standup.sh"
                result = unittest.TestResult()
                case.run(result)
                self.assertEqual(result.errors, [], f"mutation crashed: {name}")
                self.assertFalse(result.wasSuccessful(), f"mutation survived: {name}")
                reason = next(line for line in result.failures[0][1].splitlines()
                              if line.startswith("AssertionError"))[:180]
                print(f"MUTATION KILLED {name}: {reason}", flush=True)

    def test_default_panel_controls_reject_broken_implementations(self):
        controls = [
            ("dim-text-contrast", "template.html", "--dim:#7183a0", "--dim:#50688a",
             "test_all_rendered_text_has_composited_browser_contrast",
             "rendered text contrast below 4.5:1"),
            ("dim-timestamp-contrast", "template.html",
             ".post time{font:500 11px/1 var(--mono);color:var(--dim)}",
             ".post time{font:500 11px/1 var(--mono);color:#50688a}",
             "test_all_rendered_text_has_composited_browser_contrast",
             "rendered text contrast below 4.5:1"),
            ("dim-table-header-contrast", "template.html",
             "color:var(--dim);text-align:left", "color:#50688a;text-align:left",
             "test_all_rendered_text_has_composited_browser_contrast",
             "rendered text contrast below 4.5:1"),
            ("midword-phone-table-body", "template.html",
             "vertical-align:top;overflow-wrap:normal",
             "vertical-align:top;overflow-wrap:anywhere",
             "test_phone_table_body_wraps_only_between_words",
             "table body must wrap whole words"),
            ("nested-table-fields-escape", "template.html",
             "table{border-collapse:separate", "table{table-layout:fixed;border-collapse:separate",
             "test_phone_nested_fields_stay_inside_table_cells",
             "nested table content must not overflow a container or cell"),
            ("midword-nested-table-body", "template.html",
             "vertical-align:top;overflow-wrap:normal",
             "vertical-align:top;overflow-wrap:anywhere",
             "test_phone_nested_fields_stay_inside_table_cells",
             "nested table"),
            ("object-json-dump", "standup.py", "    def text(value):\n",
             "    def text(value):\n"
             "        if isinstance(value, dict):\n"
             "            return escape(json.dumps(value))\n",
             "test_recorded_values_are_readable_in_browser",
             "rendered records must not dump objects"),
            ("object-python-repr", "standup.py", "    def text(value):\n",
             "    def text(value):\n"
             "        if isinstance(value, dict):\n"
             "            return escape(str(value))\n",
             "test_recorded_values_are_readable_in_browser", None),
            ("python-booleans", "standup.py", 'return "Yes" if value else "No"',
             "return str(value)", "test_recorded_values_are_readable_in_browser", None),
            ("unnamed-scalar-record", "standup.py", 'value=text({"value": item["record"]})',
             'value=text(item["record"])',
             "test_recorded_values_are_readable_in_browser", "unknown scalar records need a named row"),
            ("visible-goal-markdown", "standup.py",
             'else goal_text(doc["goal"]["text"])', 'else text(doc["goal"]["text"])',
             "test_goal_has_no_visible_markdown_markers", None),
            ("fixed-height-rail", "template.html", "align-self:stretch",
             "align-self:start;height:420px",
             "test_elbows_rail_and_column_share_measured_geometry", None),
            ("single-slab-rail", "template.html", ".rail i{height:var(--h,38px);",
             ".rail i{display:none!important;height:var(--h,38px);",
             "test_rail_has_fixed_numbered_palette_segments_and_neutral_slack",
             "rail must have separate visible segments"),
            ("monochrome-rail", "template.html",
             "background:var(--c,var(--peach));display:flex;",
             "background:var(--amber);display:flex;",
             "test_rail_has_fixed_numbered_palette_segments_and_neutral_slack",
             "rail must have varied computed palette colors"),
            ("unnumbered-rail-segment", "template.html", ">1701</i>", "></i>",
             "test_rail_has_fixed_numbered_palette_segments_and_neutral_slack",
             "rail segments must be numbered"),
            ("gapless-rail", "template.html",
             "flex-direction:column;gap:var(--gap);align-self:stretch",
             "flex-direction:column;gap:0;align-self:stretch",
             "test_rail_has_fixed_numbered_palette_segments_and_neutral_slack", None),
            ("stretched-colored-segments", "template.html", "flex-shrink:0;", "flex:1;",
             "test_rail_has_fixed_numbered_palette_segments_and_neutral_slack",
             "colored blocks must not stretch"),
            ("colored-rail-slack", "template.html",
             ".rail .fill{flex:1;background:var(--idle)",
             ".rail .fill{flex:1;background:var(--peach)",
             "test_rail_has_fixed_numbered_palette_segments_and_neutral_slack",
             "only neutral filler may absorb rail slack"),
            ("short-scalars-itemized", "standup.py", "if value and all(", "if False and all(",
             "test_short_scalar_lists_are_inline_but_objects_and_long_entries_are_itemized",
             "all short scalar lists must read inline"),
            ("object-lists-inline", "standup.py", "not isinstance(child, (dict, list))",
             "not isinstance(child, list)",
             "test_short_scalar_lists_are_inline_but_objects_and_long_entries_are_itemized",
             "object lists must remain itemized"),
            ("long-entry-lists-inline", "standup.py",
             "len(str(child)) <= INLINE_SCALAR_MAX_CHARS", "True",
             "test_short_scalar_lists_are_inline_but_objects_and_long_entries_are_itemized",
             "long entry lists must remain itemized"),
            ("nested-lists-inline", "standup.py", "not isinstance(child, (dict, list))",
             "not isinstance(child, dict)",
             "test_short_scalar_lists_are_inline_but_objects_and_long_entries_are_itemized",
             "nested lists must remain itemized"),
            ("midword-phone-headers", "template.html",
             "h1,h2,h3,th{overflow-wrap:normal;word-break:normal;hyphens:none}",
             "h1,h2,h3,th{overflow-wrap:anywhere;word-break:normal;hyphens:none}",
             "test_panel_is_measured_at_phone_width", None),
            ("midword-nested-field-labels", "template.html",
             ".fields dt{font-weight:600;color:var(--bright);overflow-wrap:normal}",
             ".fields dt{font-weight:600;color:var(--bright);overflow-wrap:anywhere}",
             "test_recorded_values_are_readable_in_browser",
             "headers and field labels split words across lines"),
            ("unbounded-embedded-image-payload", "standup.py",
             "if group and (budget_full or used + cost > IMAGE_BUDGET_BYTES):",
             "if False:",
             "test_html_size_scales_with_encoded_payload_until_total_budget",
             "HTML payload exceeded image budget"),
            ("corrupted-embedded-image-bytes", "standup.py", "src=embedded,",
             'src="data:image/png;base64,Y29ycnVwdA==",',
             "test_pictures_embed_recorded_bytes_with_bounded_html_payload", None),
            ("pictures-not-copied", "standup.py",
             'for target, original in doc["assets"].items():',
             "for target, original in {}.items():",
             "test_pictures_embed_recorded_bytes_with_bounded_html_payload", None),
            ("absolute-image-reference", "standup.py", 'src=embedded,',
             'src=text((document.parent / picture["src"]).resolve().as_uri()),',
             "test_picture_sources_load_from_file_and_http", None),
            ("broken-relative-reference", "standup.py", 'src=embedded,',
             'src=text("../" + picture["src"]),',
             "test_picture_sources_load_from_file_and_http", None),
            ("eager-pictures", "template.html", 'loading="lazy"', 'loading="eager"',
             "test_pictures_embed_recorded_bytes_with_bounded_html_payload", None),
            ("wrong-picture-dimensions", "template.html", '$dimensions>',
             'width="1" height="1">',
             "test_pictures_embed_recorded_bytes_with_bounded_html_payload", None),
            ("blocked-full-size-link", "template.html",
             'href="#$picture_id" aria-label="Expand: $alt"',
             'href="$src" aria-label="Expand: $alt"',
             "test_pictures_expand_offline_without_duplicate_payload_or_layout_drift",
             "image must navigate to its expanded figure"),
            ("stacked-before-after", "template.html",
             ".shots.pair{display:grid;", ".shots.pair{display:block;",
             "test_picture_sources_load_from_file_and_http", None),
            ("unlabelled-before", "template.html",
             "<!-- template:before -->Before", "<!-- template:before -->Image",
             "test_picture_sources_load_from_file_and_http", None),
            ("unbounded-feed", "standup.py", "page_size = 20", "page_size = 20000",
             "test_feed_is_newest_first_bounded_and_links_onward", None),
            ("oldest-first-feed", "standup.py",
             "feed.sort(key=feed_time, reverse=True)",
             "feed.sort(key=feed_time, reverse=False)",
             "test_feed_is_newest_first_bounded_and_links_onward", None),
            ("missing-archive-link", "standup.py",
             'if offset + page_size < len(feed) else ""', 'if False else ""',
             "test_feed_is_newest_first_bounded_and_links_onward", None),
            ("missing-previous-standup", "standup.py",
             'previous = doc.get("previousStandup", {}).get("value")', "previous = None",
             "test_feed_is_newest_first_bounded_and_links_onward", None),
            ("no-phone-gutter", "template.html",
             "padding:1.1rem 16px 2rem", "padding:1.1rem 0 2rem",
             "test_panel_is_measured_at_phone_width", None),
            ("page-scrolls-sideways", "template.html",
             ".scroll{overflow-x:auto;", ".scroll{overflow-x:visible;",
             "test_panel_is_measured_at_phone_width", None),
            ("ten-pixel-page-overflow", "template.html",
             "body{margin:0;", "body{width:calc(100% + 10px);margin:0;",
             "test_panel_is_measured_at_phone_width", None),
            ("phone-rail-not-collapsed", "template.html",
             ".rail{grid-column:1;flex-direction:row;",
             ".rail{grid-column:1;flex-direction:column;",
             "test_panel_is_measured_at_phone_width", None),
            ("flow-blocks-omitted", "standup.py",
             '"waves": "".join(fragment("wave", nodes="".join(nodes)) for nodes in waves.values())',
             '"waves": ""', "test_panel_is_measured_at_phone_width", None),
            ("feed-before-fixed-state", "template.html",
             '<div class="feed">$feed</div>',
             '<div class="feed">$feed</div><h2>More fixed state</h2>',
             "test_panel_is_measured_at_phone_width", None),
            ("unbacked-feed", "standup.py",
             '"feed": feed, "assets": assets,',
             '"feed": [{**item, "sources": []} for item in feed], "assets": assets,',
             "test_feed_keeps_evidence_and_rejects_unsourced_claims", None),
            ("template-sensitive-collector", "standup.py", "    feed.sort(key=feed_time,",
             '    if \'<section class="post $status">\' in (HERE / "template.html").read_text():\n'
             '        goal["text"] = "Template-sensitive goal"\n'
             '    feed.sort(key=feed_time,',
             "test_template_swap_changes_no_collected_data", None),
            ("zero-image-width-accepted", "standup.py",
             "picture[dimension] <= 0", "picture[dimension] < 0",
             "test_bad_picture_record_does_not_advance_latest", None),
            ("rail-drifts-from-elbow", "template.html",
             ".rail{grid-column:1;display:flex;", ".rail{grid-column:1;width:100px;display:flex;",
             "test_elbows_rail_and_column_share_measured_geometry", None),
            ("header-is-not-top-stroke", "template.html",
             "border-top:var(--barh) solid var(--amber)",
             "border-top:12px solid var(--amber)",
             "test_elbows_rail_and_column_share_measured_geometry", None),
            ("rounded-cards", "template.html",
             ".stand li{background:", ".stand li{border-radius:8px;background:",
             "test_elbows_rail_and_column_share_measured_geometry", None),
            ("scalar-decisions-no-longer-render", "standup.py",
             "payload = entry if isinstance(entry, dict) else {}", "payload = entry",
             "test_feed_preserves_arbitrary_recorded_decision_values", None),
        ]
        for name, file, old, new, method, expected in controls:
            with self.subTest(mutation=name):
                source = (SCRIPT.parent / file).read_text()
                self.assertEqual(source.count(old), 1, name)
                skill = self.data / "panel-mutations" / name
                shutil.copytree(SCRIPT.parent, skill)
                (skill / file).write_text(source.replace(old, new))
                case = Standup(method)
                case.script = skill / "standup.sh"
                result = unittest.TestResult()
                case.run(result)
                self.assertEqual(result.errors, [], f"mutation crashed: {name}")
                self.assertFalse(result.wasSuccessful(), f"mutation survived: {name}")
                reasons = "\n".join(failure for _, failure in result.failures)
                if expected:
                    self.assertIn(expected, reasons, name)
                reason = next(line for line in reasons.splitlines()
                              if line.startswith("AssertionError"))[:180]
                print(f"PANEL MUTATION KILLED {name}: {reason}", flush=True)


if __name__ == "__main__":
    unittest.main()
