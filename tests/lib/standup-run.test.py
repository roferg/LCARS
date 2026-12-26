"""Run-wide standups through the real CLI, repository ledgers, JSON and HTML."""
import base64
from collections import Counter
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import unittest
import uuid


BASELINE = Path("tests/fixtures/standup-mission-baseline.json")


class Pictures(HTMLParser):
    """⚠ `images` IS EVERY PICTURE ON THE PAGE; `inline` IS THE BUDGETED ONES.

    S471 FIX-ROUND-1 split these apart. The 4 MiB budget bounds the bytes
    EMBEDDED IN THE HTML, and until that fix anything over the budget rendered as
    its original path - dead text on a published page, while a byte-identical copy
    sat unlinked in `img/` beside it (MEASURED: 24 of 30 on a five-chunk board).
    Over-budget pictures are now shown FROM that copy, so `len(images)` is no
    longer a proxy for "what the budget allowed". `inline` is, and it is what the
    payload assertions below bound.
    """

    def __init__(self, page):
        super().__init__()
        self.images, self.figures, self.links = [], [], []
        self.feed(page)

    @property
    def inline(self):
        return [image for image in self.images
                if image.get("src", "").startswith("data:")]

    @property
    def beside(self):
        return [image for image in self.images
                if image.get("src", "").startswith("img/")]

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "img":
            self.images.append(attrs)
        elif tag == "figure":
            self.figures.append(attrs)
        elif tag == "a":
            self.links.append(attrs.get("href", ""))


class RunStandup(unittest.TestCase):
    def test_unfiled_unit_note_is_stated_once_and_done_binding_is_not_missing(self):
        run = json.loads((self.data / "autopilot.json").read_text())
        run.update(scope=["M0", "M1"], missions={"M0": {"id": "carried"}})
        self.save("autopilot.json", run)
        doc, _, page = self.snapshot("--run")
        known = next(g for g in doc["breakdown"]["groups"] if g["unit"] == "M0")
        self.assertEqual((known["root"], known["done"]), ("carried", 1))
        missing = next(g for g in doc["breakdown"]["groups"] if g["unit"] == "M1")
        self.assertEqual(page.count(missing["note"]), 1)
        self.assertNotIn("No Mission recorded", re.search(
            r'<section class="unit" data-group data-unit="M0">(.*?)</section>', page)[1])

    def test_goal_explains_missing_evidence_instead_of_going_blank(self):
        for args in (("--run",), ("--mission", "active")):
            with self.subTest(args=args):
                (self.data / "missions/active/prd.md").unlink(missing_ok=True)
                doc, _, page = self.snapshot(*args)
                self.assertEqual(doc["goal"]["text"],
                                 "Goal not recorded in the available work order or Mission PRD.")
                self.assertIn("Goal not recorded in the available work order or Mission PRD.", page)

    def test_goal_explains_an_unrecorded_work_order_or_fields(self):
        run = json.loads((self.data / "autopilot.json").read_text())
        for order in (None, {"fields": None}, {"fields": {"slice": " \n"}}):
            with self.subTest(order=order):
                run["workOrder"] = order
                self.save("autopilot.json", run)
                doc, _, page = self.snapshot("--run")
                self.assertEqual(doc["goal"]["text"],
                                 "Goal not recorded in the available work order or Mission PRD.")
                self.assertIn(doc["goal"]["text"], page)

    def test_reports_distinguish_same_run_sequence_from_a_new_run(self):
        first, _, first_page = self.snapshot("--run")
        second, _, second_page = self.snapshot("--run")
        self.assertIn("Report 1", first_page)
        self.assertIn("Report 2", second_page)
        self.assertIn("First report of this run", first_page)
        self.assertIn("Previous report of this run", second_page)
        self.assertNotEqual(re.search(r"<title>(.*?)</title>", first_page)[1],
                            re.search(r"<title>(.*?)</title>", second_page)[1])
        run = json.loads((self.data / "autopilot.json").read_text())
        run["startedAt"] = 1796600000
        self.save("autopilot.json", run)
        third, _, third_page = self.snapshot("--run")
        self.assertIn("run:1796600000", third_page)
        self.assertIn("Report 1", third_page)
        self.assertIn("First report of this run", third_page)
        self.assertIsNone(third["previousStandup"]["value"])
        self.assertIsNotNone(second["previousStandup"]["value"])

    def test_report_states_run_start_and_work_order_goal_on_its_face(self):
        run = json.loads((self.data / "autopilot.json").read_text())
        run["workOrder"] = {"fields": {"slice": "Make runway --help answer instead of refusing."}}
        self.save("autopilot.json", run)
        doc, _, page = self.snapshot("--run")
        visible = []
        parser = HTMLParser()
        parser.handle_data = visible.append
        parser.feed(page.split("<body>", 1)[1])
        body = " ".join(visible)
        self.assertIn("run:1796590000", body)
        self.assertIn("06 Dec 2026", body)
        self.assertIn("20:46:40 UTC", body)
        self.assertIn("Make runway --help answer instead of refusing.", body)
        self.assertEqual(doc["goal"]["text"], "Make runway --help answer instead of refusing.")

    def test_theme_is_self_contained_and_disallows_network_subresources(self):
        self.snapshot("--run")
        for path in (self.data / "standups/latest").glob("*.html"):
            tags = []
            parser = HTMLParser()
            parser.handle_starttag = lambda tag, attrs: tags.append((tag, dict(attrs)))
            parser.feed(path.read_text())
            self.assertTrue(any(tag == "meta" and
                                attrs.get("http-equiv") == "Content-Security-Policy" and
                                "default-src 'none'" in attrs.get("content", "")
                                for tag, attrs in tags),
                            "the self-contained report must reject network subresources")
            for tag, attrs in tags:
                if tag in ("script", "link"):
                    self.assertNotIn("src" if tag == "script" else "href", attrs)
            self.assertNotRegex(path.read_text(), r"(?:@import|url\(\s*['\"]?https?://)")
        requests = self.browser(390)["networkRequests"]
        self.assertTrue(all(url.startswith("http://127.0.0.1:") for url in requests), requests)

    def test_theme_empty_watch_reports_absence_to_the_captain(self):
        shutil.rmtree(self.data / "missions")
        self.save("autopilot.json", {"scope": {"active": {}}, "questions": {}})
        self.snapshot("--run")
        metrics = self.browser(390)
        self.assertIn("Captain, no Missions recorded for this watch.", metrics["visibleText"])
        self.save("missions/active/state.json", {"id": "active", "stage": "implement"})
        self.snapshot("--run")
        self.assertNotIn("Captain, no Missions recorded for this watch.",
                         self.browser(390)["visibleText"])

    def test_theme_phone_has_gutters_no_page_scroll_and_visible_actions(self):
        self.waiting_fixture()
        self.snapshot("--run", expected_returncode=2)
        for width in (390, 320):
            with self.subTest(width=width):
                metrics = self.browser(width)
                self.assertEqual(metrics["left"], 16)
                self.assertEqual(metrics["right"] - (width - metrics["clientWidth"]), 16)
                self.assertLessEqual(metrics["width"], metrics["clientWidth"])
                for box in metrics["reading"]["phoneBounds"]:
                    self.assertGreaterEqual(box["left"], 16, box)
                    self.assertLessEqual(box["right"], metrics["clientWidth"] - 16, box)
                self.assertEqual(len(metrics["reading"]["waits"]), 13)

    def test_theme_stall_alarm_and_captain_gate_are_visually_distinct(self):
        self.waiting_fixture()
        _, _, page = self.snapshot("--run", expected_returncode=2)
        self.assertRegex(page, r'data-action="DELEGATE_OR_ESCALATE"')
        self.assertRegex(page, r'data-action="none"')
        rows = self.browser(1100)["reading"]["waits"]
        stalled = next(row for row in rows if row["actionToken"] == "DELEGATE_OR_ESCALATE")
        gate = next(row for row in rows if row["actionToken"] == "none")
        self.assertEqual(stalled["alarm"], ["DELEGATE_OR_ESCALATE"])
        self.assertEqual(gate["alarm"], [])
        self.assertNotEqual(stalled["accent"], gate["accent"])
        self.assertNotEqual(stalled["actionBackground"], gate["actionBackground"])

    def test_theme_addresses_the_captain_in_run_and_mission_reports(self):
        for args in (("--run",), ("--mission", "active")):
            with self.subTest(args=args):
                _, _, page = self.snapshot(*args)
                self.assertTrue(
                    "Captain, your bridge report. Figures remain as recorded." in page,
                    "the report must address its captain directly")

    def test_theme_title_names_the_report_and_keeps_bridge_headings_and_stardate(self):
        _, _, page = self.snapshot("--run")
        self.assertIn("<title>LCARS | Ship's log — run:1796590000 · Report 1</title>", page)
        self.assertIn('<span class="log-title">Ship\'s log</span>', page)
        self.assertIn('<span class="k">Bridge log</span>', page)
        self.assertIn('<span class="k">Captain\'s decisions</span>', page)
        self.assertRegex(page, r"<time><span>STARDATE</span> \d+ \w+ \d+ .*?UTC</time>")

    def test_theme_preserves_every_figure_and_numeric_occurrence_on_identical_snapshots(self):
        """Paired renders of identical JSON: every number stays; static labels change."""
        self.waiting_fixture()
        self.events("missions/active/events.jsonl", [
            {"type": "screen_changed", "ts": 1796590400 + i,
             "title": f"Recorded view {i}", "detail": f"Recorded repair {i}"}
            for i in range(23)])
        skill = self.data / "test-skill"
        current = (skill / "template.html").read_bytes()
        for mode in ("--run", "--mission"):
            with self.subTest(mode=mode):
                shutil.copyfile("tests/fixtures/standup-before-s403.html",
                                skill / "template.html")
                args = (mode, "active") if mode == "--mission" else (mode,)
                self.cli(*args, expected_returncode=2 if mode == "--run" else 0)
                self.cli(*args, expected_returncode=2 if mode == "--run" else 0)
                latest = self.data / "standups/latest"
                raw = (latest / "standup.json").read_bytes()
                before = {p.name: p.read_text() for p in latest.glob("*.html")}
                (skill / "template.html").write_bytes(current)
                self.cli("--render", str((latest / "standup.json").resolve()))
                after = {p.name: p.read_text() for p in latest.glob("*.html")}
                self.assertEqual((latest / "standup.json").read_bytes(), raw)
                self.assertEqual(before.keys(), after.keys())
                self.assertGreater(len(before), 1, "pagination must be exercised")
                for name in before:
                    old, new = FigureInventory(before[name]), FigureInventory(after[name])
                    self.assertTrue(old.figures, "guard must actually observe figures")
                    self.assertEqual(new.figures, old.figures,
                                     "figure/reading/delta keys, multiplicities and numbers")
                    self.assertEqual(new.numbers, old.numbers,
                                     "every visible numeric occurrence, including ages and clocks")
                    self.assertNotEqual(new.labels, old.labels, "static labels must change")
                print(f"FIGURE IDENTITY {mode}: JSON byte-identical; "
                      f"{len(before)} page(s); figure/readings and all numeric counts identical; "
                      "static labels differ", flush=True)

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

    def cli(self, *args, expected_returncode=0):
        result = subprocess.run(
            ["python3", ".git/lcars/test-skill/standup.py", *args],
            cwd=self.repo, env=self.env, stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, expected_returncode, result.stderr)
        return result

    def snapshot(self, *args, expected_returncode=0):
        self.cli(*args, expected_returncode=expected_returncode)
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

    def browser(self, width):
        class QuietHandler(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(QuietHandler, directory=str(self.data / "standups/latest")))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = subprocess.run(
                ["node", "tests/lib/standup-browser.cjs",
                 f"http://127.0.0.1:{server.server_port}/index.html",
                 str(self.repo / f"chrome-{width}"), "-", str(width)],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_run_leads_with_shipped_waiting_and_in_flight_without_empty_sections(self):
        self.save("missions/wait/state.json", {
            "id": "wait", "title": "Local instrument", "stage": "implement",
            "awaitingHuman": True})
        self.snapshot("--run")
        for width in (320, 1100):
            with self.subTest(width=width):
                metrics = self.browser(width)
                self.assertEqual(metrics["reading"]["headings"][:4],
                                 ["The goal", "Shipped so far", "Waiting on a human", "In flight"])
                self.assertIn("The goal", metrics["sections"])
                self.assertNotIn("Work plan", metrics["sections"])
                self.assertFalse(metrics["reading"]["railBeforeContent"])
                # S422: the top-line banner now leads; the rail must not rise above it.
                self.assertGreaterEqual(metrics["reading"]["railTop"],
                                        metrics["reading"]["firstContentTop"])
                self.assertEqual(metrics["visibleText"].upper().count("LCARS STANDUP"), 0)
        _, raw, _ = self.snapshot("--mission", "active")
        self.assertEqual(raw, BASELINE.read_bytes())
        self.assertIn("The goal", self.browser(320)["sections"])

    def waiting_fixture(self):
        for i in range(13):
            self.save(f"missions/wait-{i:02}/state.json", {
                "id": f"wait-{i:02}", "title": f"Recorded mission {i:02}",
                "stage": "verify" if i == 1 else "implement",
                "awaitingHuman": i != 1,
                **({"humanWaitStartedAt": 1796552458.5} if i == 12 else
                   {"humanWaitStartedAt": 1796599990} if i == 1 else {})})

    def test_waiting_table_keeps_every_title_and_human_instruction_with_readable_ages(self):
        self.waiting_fixture()
        doc, _, page = self.snapshot("--run", expected_returncode=2)
        waits = doc["rightNow"]["humanWaits"]
        self.assertEqual(waits["value"]["waitingMissions"], 13)
        self.assertTrue(waits["sources"])
        for width in (320, 1100):
            with self.subTest(width=width):
                metrics = self.browser(width)
                rows = metrics["reading"]["waits"]
                self.assertEqual([row["id"] for row in rows],
                                 ["wait-12", "wait-01"] +
                                 [f"wait-{i:02}" for i in range(12) if i != 1])
                for row in rows:
                    i = int(row["id"].split("-")[1])
                    self.assertEqual(len(row["cells"]), 4)
                    self.assertIn(f"Recorded mission {i:02}", row["cells"][0])
                    self.assertIn(row["id"], row["cells"][0])
                    self.assertIn("Awaiting a landing" if i == 1 else "Awaiting a decision",
                                  row["cells"][1])
                    self.assertTrue(row["cells"][3])
                self.assertEqual(rows[0]["duration"], "13h 12m")
                self.assertEqual(rows[1]["duration"], "10s")
                self.assertIn("assign a seat or escalate", rows[0]["cells"][3])
                self.assertEqual(rows[0]["actionToken"], "DELEGATE_OR_ESCALATE")
                self.assertIn("no start time recorded", rows[2]["cells"][3])
                self.assertEqual(rows[2]["actionToken"], "RECORD_START_OR_ESCALATE")
                self.assertTrue(all("age not recorded" in r["cells"][2] for r in rows[2:]))
                for forbidden in ("Item 1",
                                  "RECORD_START_OR_ESCALATE", "Elapsed seconds",
                                  "Threshold seconds", "47541.5"):
                    self.assertNotIn(forbidden, metrics["visibleText"])
        self.assertIn('data-action="DELEGATE_OR_ESCALATE"', page)
        shutil.rmtree(self.data / "missions")
        self.cli("--render", ".git/lcars/standups/latest/standup.json")
        self.assertEqual((self.data / "standups/latest/index.html").read_text(), page)

    def test_merge_gate_under_wait_policy_counts_as_waiting_on_you(self):
        # S450: a mission sitting at `verify` under a work order's
        # `merge_policy: wait` needs the CAPTAIN to approve the landing -
        # the exact same fact progress-beat.py's `_verify_gate_missions`
        # already computes for the chat beat (S444 fix round 2). This
        # mission never sets awaitingHuman/prdPending, so the standup must
        # read that SAME single computation rather than deciding "waiting
        # on you" from those two flags alone - otherwise the phone page
        # says "No Mission waiting on you" while the beat says NEEDS YOU,
        # for the identical mission, at the identical moment.
        #
        # This suite's own `.cli()` runs standup.py from an ISOLATED copy
        # of just skills/lcars-standup (test_theme_* etc. rely on that
        # isolation), so the sibling lcars-eeh this fix reads is copied
        # in here, matching what a real install's symlinked skills/
        # directory already provides every run.
        shutil.copytree("skills", self.data, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
        run = json.loads((self.data / "autopilot.json").read_text())
        run["workOrder"] = {"merge_policy": "wait"}
        self.save("autopilot.json", run)
        self.save("missions/gate/state.json", {
            "id": "gate", "title": "Ready to land", "stage": "verify"})
        doc, _, page = self.snapshot("--run")
        waits = doc["rightNow"]["humanWaits"]["value"]
        row = next(r for r in waits["missions"] if r["mission"] == "gate")
        self.assertEqual(row["waitingOn"], "captain",
                         "a merge gate under merge_policy wait is the captain's, not the ECH's")
        self.assertGreaterEqual(waits["captainMissions"], 1)
        self.assertIn("Mission waiting on you", page)
        self.assertNotIn("No Mission waiting on you", page)
        self.assertRegex(page, r'<section class="topline"[^>]*\bdata-needs="yes"')

    def test_merge_gate_under_merge_policy_stays_the_ech_landing(self):
        # The control for the above: with the default auto-merge policy
        # (no `wait`), a bare verify-stage landing is still the ECH's own
        # job, not a captain ask - unchanged from before this round. Same
        # lcars-eeh sibling present as the test above, different policy.
        shutil.copytree("skills", self.data, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
        self.save("missions/gate/state.json", {
            "id": "gate", "title": "Ready to land", "stage": "verify"})
        doc, _, page = self.snapshot("--run")
        waits = doc["rightNow"]["humanWaits"]["value"]
        row = next(r for r in waits["missions"] if r["mission"] == "gate")
        self.assertEqual(row["waitingOn"], "ECH")
        self.assertIn("No Mission waiting on you", page)

    def test_scope_is_a_count_with_all_ids_in_a_closed_disclosure(self):
        for i in range(39):
            self.save(f"missions/extra-{i:02}/state.json", {"id": f"extra-{i:02}", "stage": "done"})
        doc, _, _ = self.snapshot("--run")
        self.assertEqual(len(doc["scope"]), 43)
        for width in (320, 1100):
            with self.subTest(width=width):
                metrics = self.browser(width)
                self.assertEqual(len(metrics["reading"]["scope"]), 1)
                scope = metrics["reading"]["scope"][0]
                self.assertIn("43 missions", scope["summary"])
                self.assertFalse(scope["open"])
                self.assertEqual(scope["ids"], doc["scope"])
                self.assertNotIn("extra-00", metrics["visibleText"])
                self.assertIn("not recorded", metrics["visibleText"])

    def test_figure_label_value_and_delta_share_one_readable_element_and_provenance(self):
        self.snapshot("--run")
        doc, _, _ = self.snapshot("--run")
        for width in (320, 1100):
            with self.subTest(width=width):
                figures = self.browser(width)["reading"]["figures"]
                shipped = next(f for f in figures if f["key"] == "missionsShipped")
                self.assertEqual(shipped.get("line"), "Missions shipped: 3 (delta +0)")
                self.assertTrue(all(f["fragments"] == 0 for f in figures))
                self.assertTrue(all(f["provenance"] for f in figures))
                self.assertTrue(all("\n" not in f["line"] for f in figures))
        self.assertTrue(doc["figures"]["missionsShipped"]["sources"])
        self.assertEqual(doc["figures"]["missionsShipped"]["delta"]["display"], "+0")

    def test_pictures_remain_loaded_after_figures_and_waiting_table_at_both_widths(self):
        self.waiting_fixture()
        self.image()
        self.events("missions/active/events.jsonl", [
            self.screen_event([("screens/one.png", "new")])])
        self.snapshot("--run", expected_returncode=2)
        for width in (320, 1100):
            with self.subTest(width=width):
                metrics = self.browser(width)
                self.assertEqual(len(metrics["srcs"]), 1)
                self.assertTrue(metrics["srcs"][0]["loaded"])
                self.assertTrue(metrics["reading"]["picturesAfterSummary"])
                self.assertTrue(metrics["reading"]["picturesBelowTable"])
                self.assertEqual(len(metrics["reading"]["waits"]), 13)

    def test_unrecorded_titles_and_nested_recorded_durations_stay_honest_and_readable(self):
        self.save("missions/wait/state.json", {
            "id": "wait", "stage": "implement", "awaitingHuman": True,
            "humanWaitStartedAt": "unknown"})
        self.events("missions/active/events.jsonl", [
            {"type": "screen_changed", "ts": 1796590100, "title": "Duration proof",
             "detail": {"details": [{"elapsedSeconds": 47741.532776117325}]}}])
        _, _, page = self.snapshot("--run")
        metrics = self.browser(320)
        self.assertIn("Title not recorded", metrics["reading"]["waits"][0]["cells"][0])
        self.assertIn("age not recorded", metrics["reading"]["waits"][0]["cells"][2])
        self.assertNotIn("Item 1", metrics["visibleText"])
        self.assertNotIn("47741.532776117325", page)
        self.assertIn("13h 15m", metrics["visibleText"])

    def image(self, name="screens/one.png", padding=0):
        path = self.data / "missions/active" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
            "/x8AAwMCAO+aX1sAAAAASUVORK5CYII=") + b"x" * padding
        path.write_bytes(png)
        return png

    def screen_event(self, pictures, ts=1796590100):
        return {"type": "screen_changed", "ts": ts, "title": "Recorded view",
                "detail": "Observed screen", "pictures": [
                    {"path": name, "role": role, "alt": name, "caption": name,
                     "width": 1, "height": 1} for name, role in pictures]}

    def test_recorded_png_is_embedded_with_figure_provenance_and_frozen_rerender(self):
        png = self.image()
        self.events("missions/active/events.jsonl", [
            self.screen_event([("screens/one.png", "new")])])
        _, _, page = self.snapshot("--mission", "active")
        parsed = Pictures(page)
        self.assertEqual(len(parsed.images), 1)
        self.assertTrue(parsed.images[0]["src"].startswith("data:image/png;base64,"))
        self.assertEqual(base64.b64decode(parsed.images[0]["src"].split(",", 1)[1]), png)
        self.assertNotIn("file://", page)
        self.assertIn("missions/active/events.jsonl /0", page)
        self.assertIn("screens/one.png", page)
        shutil.rmtree(self.data / "missions")
        self.cli("--render", ".git/lcars/standups/latest/standup.json")
        self.assertEqual((self.data / "standups/latest/index.html").read_text(), page)

    def test_explicit_before_after_pair_preserves_both_recorded_captions(self):
        self.image("screens/earlier.png")
        self.image("screens/later.png")
        event = self.screen_event([
            ("screens/earlier.png", "before"), ("screens/later.png", "after")])
        event["pictures"][0]["caption"] = "Measured earlier screen"
        event["pictures"][1]["caption"] = "Measured later screen"
        self.events("missions/active/events.jsonl", [event])
        _, _, page = self.snapshot("--mission", "active")
        parsed = Pictures(page)
        self.assertEqual(len(parsed.images), 2)
        self.assertEqual([p["class"] for p in parsed.figures], ["was", "now"])
        self.assertIn('class="shots pair"', page)
        captions = page.split("<figcaption>")[1:]
        self.assertTrue(captions[0].startswith("Before — Measured earlier screen"))
        self.assertTrue(captions[1].startswith("After — Measured later screen"))

    def test_embedded_picture_offers_no_blocked_full_size_navigation(self):
        # S406 asserted that NO link may wrap an image, because the only
        # full-size target then available was a broken one. S409 added the
        # captain's requested click-to-expand, which necessarily wraps the
        # image in a link — so the old assertion now defends a superseded
        # requirement. The INVARIANT it was protecting is unchanged and is
        # what this asserts instead: a wrapping link must resolve INSIDE this
        # page. A published artifact has no network and no access to this
        # machine, so an off-page target is the defect, not the link itself.
        self.image()
        self.events("missions/active/events.jsonl", [
            self.screen_event([("screens/one.png", "new")])])
        _, _, page = self.snapshot("--mission", "active")
        self.assertEqual(len(Pictures(page).images), 1)
        wrapping = re.findall(r'<a\b([^>]*)>\s*<img\b', page)
        self.assertEqual(len(wrapping), 1, "the recorded image needs a click-to-expand link")
        for attrs in wrapping:
            href = re.search(r'href="([^"]*)"', attrs)
            self.assertIsNotNone(href, f"a link wrapping an image has no href: {attrs}")
            self.assertTrue(
                href.group(1).startswith("#"),
                f"an image's link must target this page, not {href.group(1)!r}")
            self.assertGreater(len(href.group(1)), 1, "the image needs a named target")
            target = re.search(
                r'<figure\b[^>]*\bid="' + re.escape(href.group(1)[1:]) +
                r'"[^>]*>(.*?)</figure>', page, re.S)
            self.assertIsNotNone(target, "the image link must resolve to an existing figure")
            self.assertIn("<img", target.group(1))
        self.assertNotIn('href="file://', page)
        self.assertFalse(any(link.startswith("data:") for link in Pictures(page).links))

    def test_no_images_says_no_pictures_without_an_empty_grid(self):
        for mode in ("--run", "--mission"):
            with self.subTest(mode=mode):
                args = (mode, "active") if mode == "--mission" else (mode,)
                _, _, page = self.snapshot(*args)
                self.assertTrue("no pictures" in page)
                self.assertEqual(Pictures(page).images, [])
                self.assertNotIn('<div class="shots ', page)

    def test_live_check_target_and_control_embed_without_inventing_a_comparison(self):
        target = self.image("live-check/10-product.png")
        control = self.image("live-check/10-login.png")
        self.save("missions/active/live-check/checks.json", [{
            "id": "web:10", "check": "Inspect product", "detector": "look",
            "target": {"verdict": "pass", "evidence": "10-product.png",
                       "observation": "Product visible"},
            "control": {"verdict": "fail", "evidence": "10-login.png",
                        "observation": "Login wall visible",
                        "knownFailure": "Signed out"},
        }])
        _, _, page = self.snapshot("--run")
        parsed = Pictures(page)
        self.assertEqual(len(parsed.images), 2)
        self.assertEqual([base64.b64decode(p["src"].split(",", 1)[1])
                          for p in parsed.images], [target, control])
        self.assertNotIn('class="shots pair"', page)
        self.assertNotIn('class="was"', page)
        for role, observation in (("target", "Product visible"),
                                  ("control", "Login wall visible")):
            self.assertTrue(f"missions/active/live-check/checks.json /0/{role}" in page)
            self.assertTrue(observation in page)
        self.assertNotIn("file://", page)

    def test_budget_keeps_newest_prefix_and_counts_omissions_across_pages(self):
        payloads = {}
        events = []
        for i in range(3):
            name = f"screens/view-{i}.png"
            payloads[name] = self.image(name, padding=1700000)
            events.append(self.screen_event([(name, "new")], ts=1796590100 + i))
        events += [{"type": "screen_changed", "ts": 1796590000 - i,
                    "title": f"Older {i}"} for i in range(21)]
        self.events("missions/active/events.jsonl", events)
        _, _, page = self.snapshot("--mission", "active")
        parsed = Pictures(page)
        self.assertEqual(len(parsed.inline), 1)
        carried = base64.b64decode(parsed.inline[0]["src"].split(",", 1)[1])
        self.assertEqual(carried, payloads["screens/view-2.png"])
        self.assertTrue("2 omitted" in page)
        self.assertTrue("4 MiB" in page)
        self.assertTrue("budget" in page)
        # The two the budget could not carry are still LOOKABLE, from the copy
        # stored beside the page - they used to render as their original paths.
        self.assertEqual(len(parsed.beside), 2)
        for image in parsed.beside:
            self.assertTrue((self.data / "standups/latest" / image["src"]).is_file())
        pages = list((self.data / "standups/latest").glob("*.html"))
        self.assertEqual(sum(len(Pictures(p.read_text()).inline) for p in pages), 1)
        self.assertLess(sum(p.stat().st_size for p in pages), 4 * 1024 * 1024)

    def test_missing_evidence_is_counted_and_not_recorded_not_silently_dropped(self):
        self.save("missions/active/live-check/checks.json", [{
            "id": "web:10", "check": "Inspect", "detector": "",
            "target": {"verdict": None, "evidence": "10-missing.png", "observation": ""},
            "control": {"verdict": None, "evidence": "", "observation": ""},
        }])
        _, _, page = self.snapshot("--run")
        self.assertTrue("1 omitted" in page)
        self.assertTrue("unavailable" in page)
        self.assertTrue("not recorded" in page)
        self.assertTrue("10-missing.png" in page)
        self.assertTrue("Live check web:10 — control" in page)
        self.assertTrue("evidence not recorded" in page)
        self.assertEqual(Pictures(page).images, [])
        self.assertNotIn('<div class="shots ', page)

    def test_attachments_embed_images_and_label_nonimages_local_in_both_modes(self):
        png = self.image("attachments/example.png")
        (self.data / "missions/active/attachments/notes.txt").write_text("Local notes")
        state = json.loads((self.data / "missions/active/state.json").read_text())
        state["attachments"] = ["attachments/example.png", "attachments/notes.txt"]
        self.save("missions/active/state.json", state)
        for args in (("--mission", "active"), ("--run",)):
            with self.subTest(args=args):
                _, _, page = self.snapshot(*args)
                parsed = Pictures(page)
                self.assertEqual(len(parsed.images), 1)
                self.assertEqual(base64.b64decode(
                    parsed.images[0]["src"].split(",", 1)[1]), png)
                self.assertNotIn("file://", page)
                self.assertTrue("Local path (will not open remotely)" in page)
                self.assertTrue("attachments/notes.txt" in page)
                self.assertTrue("missions/active/state.json /attachments/0" in page)
                self.assertFalse(any("notes.txt" in href for href in parsed.links))

    def test_missing_event_image_does_not_destroy_report(self):
        self.events("missions/active/events.jsonl", [
            self.screen_event([("missing.png", "new")])])
        for args in (("--run",), ("--mission", "active")):
            with self.subTest(args=args):
                _, _, page = self.snapshot(*args)
                self.assertIn("0 embedded; 1 omitted", page)
                self.assertIn("missing.png", page)
                self.assertIn("image unavailable, not recorded", page)
                self.assertIn("missions/active/events.jsonl /0", page)
                self.assertIn("Observed screen", page)
                self.assertEqual(Pictures(page).images, [])

    def test_invalid_images_are_not_claimed_embedded(self):
        self.image("screens/empty.png")
        (self.data / "missions/active/screens/empty.png").write_bytes(b"")
        (self.data / "missions/active/screens/text.png").write_text("not an image")
        gif = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")
        (self.data / "missions/active/screens/recovered.png").write_bytes(gif)
        self.events("missions/active/events.jsonl", [self.screen_event([
            ("screens/empty.png", "new"), ("screens/text.png", "new"),
            ("screens/recovered.png", "new")])])
        _, _, page = self.snapshot("--run")
        self.assertIn("1 embedded; 2 omitted", page)
        self.assertIn("screens/empty.png", page)
        self.assertIn("screens/text.png", page)
        self.assertIn("invalid or unsupported image", page)
        images = Pictures(page).images
        self.assertEqual(len(images), 1)
        self.assertTrue(images[0]["src"].startswith("data:image/gif;base64,"))
        self.assertEqual(base64.b64decode(images[0]["src"].split(",", 1)[1]), gif)
        metrics = self.browser(320)
        self.assertTrue(all(source["loaded"] for source in metrics["srcs"]))

    def test_truncated_event_png_is_omitted_not_embedded(self):
        png = self.image()
        (self.data / "missions/active/screens/one.png").write_bytes(png[:33])
        self.events("missions/active/events.jsonl", [
            self.screen_event([("screens/one.png", "new")])])
        _, _, page = self.snapshot("--run")
        self.assertIn("0 embedded; 1 omitted", page)
        self.assertIn("invalid or unsupported image", page)
        self.assertEqual(Pictures(page).images, [])

    def test_unavailable_half_of_recorded_pair_omits_both_with_an_explicit_reason(self):
        self.image("screens/before.png")
        self.image("screens/after.png", padding=1)
        self.events("missions/active/events.jsonl", [self.screen_event([
            ("screens/before.png", "before"), ("screens/after.png", "after")])])
        self.snapshot("--mission", "active")
        next((self.data / "standups/latest/img").glob("*.png")).unlink()
        self.cli("--render", ".git/lcars/standups/latest/standup.json")
        page = (self.data / "standups/latest/index.html").read_text()
        self.assertEqual(len(Pictures(page).images), 0)
        self.assertTrue("2 omitted" in page)
        self.assertTrue("unavailable" in page)
        self.assertTrue("not recorded" in page)
        self.assertTrue("pair" in page)
        self.assertNotIn('<div class="shots ', page)

    def test_newest_evidence_uses_file_time_only_when_observation_time_is_unrecorded(self):
        newest = self.image("live-check/10-new.png", padding=1700000)
        self.image("screens/old.png", padding=1700001)
        os.utime(self.data / "missions/active/live-check/10-new.png",
                 (1796590200, 1796590200))
        self.save("missions/active/live-check/checks.json", [{
            "id": "web:10", "target": {"evidence": "10-new.png", "verdict": "pass",
                                     "observation": "Latest recorded evidence"},
            "control": {"evidence": "", "verdict": None, "observation": ""}}])
        self.events("missions/active/events.jsonl", [
            self.screen_event([("screens/old.png", "new")], ts=1796590100)])
        _, _, page = self.snapshot("--run")
        parsed = Pictures(page)
        self.assertEqual(len(parsed.inline), 1)
        self.assertEqual(base64.b64decode(parsed.inline[0]["src"].split(",", 1)[1]), newest)
        self.assertTrue("file modification time" in page)
        self.assertTrue("observation time not recorded" in page)

    def test_budget_carries_a_prefix_of_a_large_row_but_never_splits_a_pair(self):
        first = self.image("screens/first.png", padding=1700000)
        self.image("screens/second.png", padding=1700001)
        self.image("screens/third.png", padding=1700002)
        self.events("missions/active/events.jsonl", [self.screen_event([
            ("screens/first.png", "new"), ("screens/second.png", "new"),
            ("screens/third.png", "new")])])
        _, _, page = self.snapshot("--mission", "active")
        parsed = Pictures(page)
        self.assertEqual(len(parsed.inline), 1)
        self.assertEqual(base64.b64decode(parsed.inline[0]["src"].split(",", 1)[1]), first)
        self.assertTrue("2 omitted" in page)
        self.assertEqual(len(parsed.beside), 2)
        shutil.rmtree(self.data / "standups")
        self.events("missions/active/events.jsonl", [self.screen_event([
            ("screens/first.png", "before"), ("screens/second.png", "after")])])
        _, _, page = self.snapshot("--mission", "active")
        # A PAIR IS STILL BOTH OR NEITHER. Over the inline budget the pair is not
        # split: neither half is embedded, and both are shown from the copy
        # beside the page, which keeps the before/after readable as a pair.
        parsed = Pictures(page)
        self.assertEqual(parsed.inline, [])
        self.assertEqual(len(parsed.beside), 2)
        self.assertTrue("2 omitted" in page)

    def test_live_check_normalized_evidence_path_stays_inside_the_mission(self):
        png = self.image("live-check/10-normalized.png")
        evidence = str((self.data / "missions/active/live-check/10-normalized.png").resolve())
        self.save("missions/active/live-check/checks.json", [{
            "id": "web:10", "target": {"evidence": evidence, "verdict": "pass",
                                     "observation": "Normalized evidence"},
            "control": {"evidence": "", "verdict": None, "observation": ""}}])
        _, _, page = self.snapshot("--run")
        images = Pictures(page).images
        self.assertEqual(len(images), 1)
        self.assertEqual(base64.b64decode(images[0]["src"].split(",", 1)[1]), png)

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
        self.assertIn('<h1 class="title"><span class="log-title">Ship\'s log</span>run:1796590000</h1>', page)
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

    def test_open_questions_include_waiting_mission_pending_questions(self):
        self.save("autopilot.json", {"questions": {}})
        self.save("missions/carried/state.json", {
            "id": "carried", "stage": "validate", "type": "feature",
            "awaitingHuman": True, "pendingQuestion": "Use disk or memory?",
        })
        self.save("missions/carried/pending.json", {"questions": ["Use disk or memory?"]})
        doc, _, page = self.snapshot("--run")
        self.assertEqual(doc["rightNow"]["openQuestions"]["value"], 1,
                         "an unanswered in-scope mission question was excluded")
        self.assertIn("Use disk or memory?", page)
        self.assertTrue(any(
            source["path"] == "missions/carried/pending.json"
            for source in doc["rightNow"]["openQuestions"]["sources"]))

    def test_run_questions_include_each_waiting_mission_fallback_not_stale_pending(self):
        for mid, question in (("carried", "Choose storage"), ("bug", "Approve repair")):
            self.save(f"missions/{mid}/state.json", {
                "id": mid, "stage": "validate", "type": "feature",
                "awaitingHuman": True, "pendingQuestion": question,
            })
        self.save("missions/carried/pending.json", {"questions": ["Choose storage"]})
        self.save("missions/feature/pending.json", {"questions": ["Already resolved"]})
        doc, _, page = self.snapshot("--run")
        self.assertEqual(doc["rightNow"]["openQuestions"]["value"], 3)
        for question in ("Choose storage", "Approve repair", "Choose &lt;storage&gt;?"):
            self.assertIn(question, page)
        self.assertNotIn("Already resolved", page)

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


class FigureInventory(HTMLParser):
    """Observe rendered text, not CSS measurements or JSON's source duplicates."""
    def __init__(self, page):
        super().__init__()
        self.hidden = 0
        self.depth = 0
        self.stack = []
        self.figures = []
        self.text = []
        self.feed(page)
        self.numbers = Counter(re.findall(r"[+-]?\d+(?:\.\d+)?", " ".join(self.text)))
        self.labels = Counter(re.findall(r"[A-Za-z][A-Za-z'-]*", " ".join(self.text)))

    def handle_starttag(self, tag, attrs):
        if tag not in ("area", "base", "br", "col", "embed", "hr", "img", "input",
                       "link", "meta", "param", "source", "track", "wbr"):
            self.depth += 1
        if tag in ("style", "script"):
            self.hidden += 1
        attrs = dict(attrs)
        keys = tuple((key, attrs[key]) for key in
                     ("data-figure", "data-reading", "data-delta") if key in attrs)
        if keys:
            self.stack.append((self.depth, keys, []))

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)
            for _, _, text in self.stack:
                text.append(data)

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.hidden -= 1
        if self.stack and self.stack[-1][0] == self.depth:
            _, keys, text = self.stack.pop()
            self.figures.append((keys, re.findall(r"[+-]?\d+(?:\.\d+)?", " ".join(text))))
        self.depth -= 1


if __name__ == "__main__":
    unittest.main()
