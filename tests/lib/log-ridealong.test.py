"""CLI contracts for the default parent gate; no engine or real forge."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[2]  # tests/lib/<file> -> repo root


class RideAlong(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.missions = self.repo / ".git/lcars/missions"
        self.parent = self.missions / "parent"
        self.parent.mkdir(parents=True)
        self.write(self.parent / "state.json", {
            "id": "parent", "title": "Parent", "stage": "verify",
            "branch": "lcars/parent", "base": "main",
            "prUrl": "https://github.com/test/test/pull/1",
        })
        self.gh = self.repo / "gh"
        self.gh.write_text(
            '#!/bin/sh\ncase "$*" in\n'
            '  "pr view "*) printf \'{"state":"%s","mergedAt":null}\\n\' '
            '"${TEST_PR_STATE:-OPEN}";;\n'
            'esac\n')
        self.gh.chmod(0o755)
        self.block = self.repo / "no-engine"
        self.block.write_text("#!/bin/sh\nexit 97\n")
        self.block.chmod(0o755)
        self.notify_log = self.repo / "notify.log"
        notify = self.repo / "notify"
        notify.write_text('#!/bin/sh\nprintf "%s\\n" "$1" >>"$TEST_NOTIFY_LOG"\n')
        notify.chmod(0o755)
        self.env = dict(os.environ, LCARS_GH_BIN=str(self.gh),
                        LCARS_RUN_BIN=str(self.block),
                        LCARS_WORKER_BIN=str(self.block),
                        LCARS_NOTIFY=str(notify), TEST_NOTIFY_LOG=str(self.notify_log),
                        LCARS_OWNER_ENFORCE="0",
                        LCARS_XO_ENFORCE="0", LCARS_RESPOND_RESUME="0")

    @staticmethod
    def write(path, value):
        path.write_text(json.dumps(value, indent=2) + "\n")

    def read(self, mission="parent"):
        return json.loads((self.missions / mission / "state.json").read_text())

    def cli(self, skill, *args, success=True):
        result = subprocess.run(
            ["bash", str(SOURCE / "skills" / ("lcars-" + skill) /
                         (skill + ".sh")), *args],
            cwd=self.repo, env=self.env, text=True, capture_output=True)
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def log(self, parent="parent"):
        before = {p.parent.name for p in self.missions.glob("*/state.json")}
        prd = self.repo / "bug.md"
        prd.write_text("# Mission: Broken toggle\n\n**Type:** bug\n\nFix toggle.\n")
        self.cli("log", "--parent", parent, "--prd", str(prd), "--confirm-distinct")
        return next(p.parent.name for p in self.missions.glob("*/state.json")
                    if p.parent.name not in before)

    def test_nested_log_has_one_root_gate_and_own_proof_blocks_root_approval(self):
        passenger = self.log()
        child = self.log(passenger)
        self.assertEqual(self.read(child).get("verifyWith"), "parent")
        self.assertEqual(self.read(child)["parentMission"], "parent",
                         "the bug belongs to the root's approval/fold family")
        for mid in (passenger, child):
            directory = self.missions / mid
            state = self.read(mid)
            state["stage"] = "verify"
            self.write(directory / "state.json", state)
            self.write(directory / "waves.json", [{"wave": 1, "tickets": [{"id": "t-001"}]}])
            ticket = directory / "tickets/t-001"
            ticket.mkdir(parents=True)
            self.write(ticket / "result.json", {"passed": mid == passenger})
        seat = self.missions.parent / "delegates/d1"
        seat.mkdir(parents=True)
        (seat / "BRIEF.md").write_text("Own these fixes.\n")
        (seat / "OPEN").touch()
        (self.missions.parent / "chunk-owners").write_text(
            "".join(mid + "\td1\n" for mid in (passenger, child)))
        self.cli("run", "drive", "--mission", child, "--step", success=False)
        self.cli("resolve-logs", "refresh", "--parent", "parent")
        check = self.cli("resolve-logs", "check", "--parent", "parent", success=False)
        self.assertNotEqual(check.returncode, 0)
        self.assertIn(child + " - Broken toggle - not verified: t-001 has no passing proof",
                      check.stdout)
        self.assertEqual(sum(bool(self.read(mid).get("awaitingHuman"))
                             for mid in ("parent", passenger, child)), 1)
        inbox = self.cli("answer", "list")
        self.assertNotIn("verify, ready for your review", inbox.stdout)
        refused = self.cli("approve", "--mission", "parent", "--reapprove", success=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertEqual(self.read()["stage"], "verify")
        self.write(self.missions / child / "tickets/t-001/result.json", {"passed": True})
        self.cli("run", "drive", "--mission", child, "--step")
        green = self.cli("resolve-logs", "check", "--parent", "parent")
        self.assertIn(child + " - Broken toggle - GREEN", green.stdout)
        self.cli("approve", "--mission", "parent", "--reapprove")
        self.assertTrue(all(self.read(mid)["stage"] == "done"
                            for mid in ("parent", passenger, child)))

    def test_open_parent_owns_the_only_verify_gate_from_filing(self):
        child = self.log()
        state = self.read(child)
        self.assertEqual(state.get("verifyWith"), "parent")
        self.assertEqual(state["stage"], "align", "grounding is preserved")
        self.assertFalse(state.get("awaitingHuman", False))
        gate = json.loads((self.parent / "pending.json").read_text())
        self.assertIn(child, "\n".join(gate["questions"]))
        self.assertIn("not verified", "\n".join(gate["questions"]))
        self.assertFalse(self.notify_log.exists(), "filing an unverified bug does not ping a second gate")

    def test_passenger_title_is_decoded_faithfully_in_the_root_gate(self):
        mid = self.log()
        title = 'The "new layout" contradicts itself \u2014 preserve C:\\imports\\layout'
        state = self.read(mid)
        state["title"] = title
        self.write(self.missions / mid / "state.json", state)
        self.cli("resolve-logs", "refresh", "--parent", "parent")
        self.assertIn(mid + " - " + title + " - not verified: stage align",
                      self.read()["pendingQuestion"])
        check = self.cli("resolve-logs", "check", "--parent", "parent", success=False)
        self.assertIn(mid + " - " + title + " - not verified: stage align", check.stdout)

    def test_deep_passenger_chain_files_at_root(self):
        previous = "parent"
        for index in range(5):
            mid = "legacy-%d" % index
            directory = self.missions / mid
            directory.mkdir()
            self.write(directory / "state.json", {
                "id": mid, "title": mid, "type": "bug", "stage": "research",
                "parentMission": previous, "verifyWith": previous,
                "verifyMode": "parent", "branch": "lcars/parent"})
            previous = mid
        child = self.log(previous)
        self.assertEqual(self.read(child)["verifyWith"], "parent")
        self.assertEqual(self.read(child)["parentMission"], "parent")
        self.assertIn(child, self.read()["pendingQuestion"])
        self.assertEqual(sum(bool(self.read(mid).get("awaitingHuman"))
                             for mid in ("parent", *("legacy-%d" % i for i in range(5)), child)), 1)
        directory = self.missions / child
        state = self.read(child)
        state["stage"] = "verify"
        self.write(directory / "state.json", state)
        self.write(directory / "waves.json", [{"wave": 1, "tickets": [{"id": "t-001"}]}])
        ticket = directory / "tickets/t-001"
        ticket.mkdir(parents=True)
        self.write(ticket / "result.json", {"passed": False})
        seat = self.missions.parent / "delegates/d1"
        seat.mkdir(parents=True)
        (seat / "BRIEF.md").write_text("Own the deep-chain fix.\n")
        (seat / "OPEN").touch()
        (self.missions.parent / "chunk-owners").write_text(child + "\td1\n")
        red = self.cli("resolve-logs", "check", "--parent", "parent", success=False)
        self.assertNotEqual(red.returncode, 0)
        self.assertIn(child + " - Broken toggle - not verified: t-001 has no passing proof",
                      red.stdout)
        self.write(ticket / "result.json", {"passed": True})
        green = self.cli("resolve-logs", "check", "--parent", "parent")
        self.assertIn(child + " - Broken toggle - GREEN", green.stdout)

    def test_cycle_missing_root_and_overlong_chain_refuse_before_filing(self):
        prd = self.repo / "bug.md"
        prd.write_text("# Mission: Broken toggle\n\n**Type:** bug\n\nFix toggle.\n")
        for index in range(70):
            directory = self.missions / ("link-%d" % index)
            directory.mkdir()
            self.write(directory / "state.json", {
                "id": directory.name, "title": directory.name, "stage": "research",
                "verifyWith": "link-%d" % (index + 1) if index < 69 else "parent"})
        for routing, expected, start in (("parent", "64-Mission limit", "link-0"),
                                         ("link-68", "cycle", "link-68"),
                                         ("missing", "missing", "link-69"),
                                         (".", "invalid Mission id", "link-69"),
                                         ("..", "invalid Mission id", "link-69"),
                                         ("bad/id", "invalid Mission id", "link-69")):
            tail = self.read("link-69")
            tail["verifyWith"] = routing
            self.write(self.missions / "link-69/state.json", tail)
            before = {str(p): p.read_bytes() for p in self.missions.rglob("*") if p.is_file()}
            refused = self.cli("log", "--parent", start, "--prd", str(prd),
                               "--confirm-distinct", success=False)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn(expected, refused.stderr)
            self.assertEqual(before, {str(p): p.read_bytes()
                                      for p in self.missions.rglob("*") if p.is_file()})

    def test_escaping_verify_root_is_refused_without_reading_or_mutating_it(self):
        outside = self.missions.parent / "outside-root"
        outside.mkdir()
        self.write(outside / "state.json", {
            "id": "escape", "title": "OUTSIDE SENTINEL", "stage": "verify"})
        self.write(outside / "pending.json", {"questions": ["Leave this alone"]})
        (outside / "events.jsonl").write_text("outside sentinel\n")
        (self.missions / "escape").symlink_to("../outside-root", target_is_directory=True)
        state = self.read()
        state["verifyWith"] = "escape"
        self.write(self.parent / "state.json", state)
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in outside.iterdir()}
        prd = self.repo / "bug.md"
        prd.write_text("# Mission: Broken toggle\n\n**Type:** bug\n\nFix toggle.\n")
        refused = self.cli("log", "--parent", "parent", "--prd", str(prd),
                           "--confirm-distinct", success=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("Mission escape escapes the Missions directory", refused.stderr)
        self.assertNotIn("OUTSIDE SENTINEL", refused.stdout + refused.stderr)
        self.assertEqual(before, {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                  for p in outside.iterdir()})
        (outside / "state.json").write_text("not JSON: must never be read")
        result = subprocess.run(
            ["python3", str(SOURCE / "skills/lcars-resolve-logs/ridealong.py"),
             "root", str(self.missions), "parent"],
            env=self.env, text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Mission escape escapes the Missions directory", result.stderr)
        refused = self.cli("log", "--parent", "parent", "--prd", str(prd),
                           "--confirm-distinct", success=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("Mission escape escapes the Missions directory", refused.stderr)

    def test_write_commands_refuse_escaping_paths_before_any_mutation(self):
        for index, (command, target, entry) in enumerate((
                ("gate", "root", ""),
                ("attach", "bug", ""),
                ("standalone", "root", ""),
                ("gate", "root", "pending.json"),
                ("gate", "root", "pending.json.tmp"),
                ("attach", "root", "events.jsonl"),
                ("attach", "root", "state.json.lcars-tmp"),
                ("attach", "bug", "pending.json"),
                ("attach", "bug", "ridealong-verify-gate.json"))):
            with self.subTest(command=command, target=target, entry=entry):
                root_id, bug_id = "root-%d" % index, "bug-%d" % index
                root = self.missions / root_id
                bug = self.missions / bug_id
                root.mkdir()
                bug.mkdir()
                self.write(root / "state.json", {
                    "id": root_id, "stage": "verify", "title": "Root"})
                self.write(bug / "state.json", {
                    "id": bug_id, "type": "bug", "stage": "verify",
                    "parentMission": root_id, "awaitingHuman": True})
                self.write(bug / "pending.json", {"kind": "verify"})
                outside = self.missions.parent / ("outside-%d" % index)
                outside.mkdir()
                chosen = root if target == "root" else bug
                if entry:
                    sentinel = outside / entry
                    sentinel.write_text('{"questions": ["OUTSIDE SENTINEL"]}\n')
                    path = chosen / entry
                    if path.exists():
                        path.unlink()
                    path.symlink_to(sentinel)
                else:
                    (outside / "state.json").write_bytes((chosen / "state.json").read_bytes())
                    (chosen / "state.json").unlink()
                    if (chosen / "pending.json").exists():
                        (chosen / "pending.json").unlink()
                    chosen.rmdir()
                    chosen.symlink_to(outside, target_is_directory=True)
                before = {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in self.missions.parent.rglob("*") if p.is_file()}
                args = (["gate", str(self.missions), root_id, "coverage"]
                        if command == "gate" else
                        ([str(self.missions), root_id, bug_id, "reason"]
                         if command == "attach" else
                         ["standalone", str(self.missions), root_id, bug_id, "reason"]))
                result = subprocess.run(
                    ["python3", str(SOURCE / "skills/lcars-resolve-logs/ridealong.py"), *args],
                    env=self.env, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("Mission " + chosen.name + " escapes the Missions directory",
                              result.stderr)
                self.assertEqual(before, {
                    str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in self.missions.parent.rglob("*") if p.is_file()})

    def test_proof_refuses_escaping_wave_and_ticket_paths(self):
        outside = self.missions.parent / "outside-proof"
        outside.mkdir()
        self.write(outside / "waves.json", [{"tickets": [{"id": "t-001"}]}])
        self.write(outside / "result.json", {"passed": True})
        for index, entry in enumerate(("waves.json", "tickets/t-001/result.json")):
            with self.subTest(entry=entry):
                directory = self.missions / ("proof-%d" % index)
                ticket = directory / "tickets/t-001"
                ticket.mkdir(parents=True)
                self.write(directory / "waves.json", [{"tickets": [{"id": "t-001"}]}])
                self.write(ticket / "result.json", {"passed": True})
                path = directory / entry
                path.unlink()
                path.symlink_to(outside / path.name)
                result = subprocess.run(
                    ["python3", str(SOURCE / "skills/lcars-resolve-logs/ridealong.py"),
                     "proof", str(directory)],
                    env=self.env, text=True, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Mission " + directory.name + " escapes the Missions directory",
                              result.stderr)

    def test_in_tree_mission_symlink_keeps_root_routing_and_gate_writes(self):
        (self.missions / "inside").symlink_to("parent", target_is_directory=True)
        script = str(SOURCE / "skills/lcars-resolve-logs/ridealong.py")
        for args, expected in ((["root", str(self.missions), "inside"], "inside"),
                               (["gate", str(self.missions), "inside", "coverage"], "coverage")):
            result = subprocess.run(["python3", script, *args], env=self.env,
                                    text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), expected)
        pending = json.loads((self.parent / "pending.json").read_text())
        self.assertEqual(pending["questions"], ["coverage"])

    def test_landed_root_of_passenger_explicitly_files_independent_mission(self):
        passenger = self.log()
        before = (self.parent / "pending.json").read_bytes()
        for stage, pr_state in (("done", "OPEN"), ("verify", "MERGED"), ("verify", "CLOSED")):
            with self.subTest(stage=stage, pr_state=pr_state):
                root_state = self.read()
                root_state["stage"] = stage
                self.write(self.parent / "state.json", root_state)
                self.env["TEST_PR_STATE"] = pr_state
                child = self.log(passenger)
                state = self.read(child)
                self.assertEqual(state.get("verifyMode"), "standalone")
                self.assertNotIn("verifyWith", state)
                self.assertEqual(state["branch"], "lcars/" + child)
                self.assertEqual(state["base"], "main")
                self.assertIn("landed" if stage == "done" else pr_state, state["rideAlongReason"])
                self.assertEqual(before, (self.parent / "pending.json").read_bytes())

    def test_landed_or_closed_parent_keeps_an_independent_mission(self):
        for pr_state in ("MERGED", "CLOSED"):
            with self.subTest(pr_state=pr_state):
                self.env["TEST_PR_STATE"] = pr_state
                child = self.log()
                state = self.read(child)
                self.assertEqual(state.get("verifyMode"), "standalone")
                self.assertNotIn("verifyWith", state)
                self.assertEqual(state["branch"], "lcars/" + child)
                self.assertFalse((self.parent / "pending.json").exists())
        state = self.read()
        state["stage"] = "done"
        self.write(self.parent / "state.json", state)
        child = self.log()
        self.assertEqual(self.read(child).get("verifyMode"), "standalone")
        child_state = self.read(child)
        child_state.update(stage="verify", prUrl="https://github.com/test/test/pull/2")
        self.write(self.missions / child / "state.json", child_state)
        opened = self.cli("run", "open-pr", "--mission", child)
        self.assertIn("https://github.com/test/test/pull/2", opened.stdout)
        self.assertNotIn("skipped", opened.stdout)
        before = {str(p): p.read_bytes() for p in self.missions.rglob("*") if p.is_file()}
        refused = self.cli("resolve-logs", "backfill", "--parent", "parent",
                           "--bug", child, success=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("landed", refused.stderr)
        self.assertEqual(before, {str(p): p.read_bytes()
                                 for p in self.missions.rglob("*") if p.is_file()})

    def test_explicit_backfill_is_idempotent_and_names_every_passenger(self):
        for mid in ("bug-a", "bug-b"):
            directory = self.missions / mid
            directory.mkdir()
            self.write(directory / "state.json", {
                "id": mid, "type": "bug", "title": mid, "stage": "verify",
                "parentMission": "parent", "branch": "lcars/parent",
                "awaitingHuman": True,
            })
        self.cli("resolve-logs", "backfill", "--parent", "parent")
        before = {str(p): p.read_bytes() for p in self.missions.rglob("*") if p.is_file()}
        self.cli("resolve-logs", "backfill", "--parent", "parent")
        after = {str(p): p.read_bytes() for p in self.missions.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        question = self.read()["pendingQuestion"]
        for mid in ("bug-a", "bug-b"):
            self.assertIn(mid, question)
            self.assertFalse(self.read(mid).get("awaitingHuman", False))
            for directory in (self.parent, self.missions / mid):
                self.assertIn(mid, (directory / "events.jsonl").read_text())

    def test_passenger_requires_its_own_green_proof_not_a_live_owner(self):
        mid = self.log()
        directory = self.missions / mid
        state = self.read(mid)
        state["stage"] = "verify"
        self.write(directory / "state.json", state)
        self.write(directory / "waves.json", [{"wave": 1, "tickets": [{"id": "t-001"}]}])
        ticket = directory / "tickets/t-001"
        ticket.mkdir(parents=True)
        self.write(ticket / "result.json", {"passed": False})
        lcars = self.missions.parent
        seat = lcars / "delegates/d1"
        seat.mkdir(parents=True)
        (seat / "BRIEF.md").write_text("Own this fix.\n")
        (seat / "OPEN").touch()
        (lcars / "chunk-owners").write_text(mid + "\td1\n")
        self.cli("resolve-logs", "refresh", "--parent", "parent")
        self.assertIn("not verified", self.read()["pendingQuestion"])
        approve = self.cli("approve", "--mission", "parent", "--reapprove", success=False)
        self.assertNotEqual(approve.returncode, 0, approve.stdout + approve.stderr)
        self.assertEqual(self.read()["stage"], "verify")
        refused = self.cli("resolve-logs", "complete", "--parent", "parent", success=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertEqual(self.read(mid)["stage"], "verify")
        self.write(ticket / "result.json", {"passed": True})
        self.cli("run", "drive", "--mission", mid, "--step")
        self.assertIn("GREEN", self.read()["pendingQuestion"])
        self.assertEqual(self.notify_log.read_text().splitlines(), ["parent"])
        events = [json.loads(line) for line in (directory / "events.jsonl").read_text().splitlines()]
        self.assertFalse(any(e.get("type") == "gate" and e.get("stage") == "verify"
                             for e in events), "a passenger emits no independent Verify gate")
        (seat / "OPEN").unlink()
        self.cli("resolve-logs", "refresh", "--parent", "parent")
        self.assertIn("GREEN", self.read()["pendingQuestion"])
        self.assertIn("owner d1 (provenance)", self.read()["pendingQuestion"])
        self.cli("resolve-logs", "complete", "--parent", "parent")
        self.cli("approve", "--mission", "parent", "--reapprove")
        self.assertEqual(self.read()["stage"], "done")
        self.assertEqual(self.read(mid)["stage"], "done")

    def verified_fix_with_closed_seat(self, reachable=True):
        def git(*args):
            return subprocess.check_output(
                ["git", "-C", str(self.repo), *args], text=True,
                stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=10).strip()

        git("config", "user.email", "s428@example.invalid")
        git("config", "user.name", "S428 proof")
        git("commit", "-qm", "base", "--allow-empty")
        git("branch", "-M", "main")
        git("branch", "lcars/parent")
        mid = self.log()
        if reachable:
            git("checkout", "-q", "lcars/parent")
        else:
            git("checkout", "-qb", "unlanded-fix")
        git("commit", "-qm", f"lcars({mid}) t-001: fix the toggle", "--allow-empty")
        sha = git("rev-parse", "HEAD")
        directory = self.missions / mid
        state = self.read(mid)
        state["stage"] = "verify"
        self.write(directory / "state.json", state)
        self.write(directory / "waves.json", [{"wave": 1, "tickets": [{"id": "t-001"}]}])
        ticket = directory / "tickets/t-001"
        ticket.mkdir(parents=True)
        self.write(ticket / "result.json", {"passed": True})
        (ticket / ".commit-sha").write_text(sha + "\n")
        seat = self.missions.parent / "delegates/d1"
        seat.mkdir(parents=True)
        (seat / "BRIEF.md").write_text("The fix is finished; this seat is closed.\n")
        self.write(self.missions.parent / "autopilot.json", {
            "delegates": {"d1": {"mission": mid, "status": "done"}},
        })
        self.assertFalse((seat / "OPEN").exists())
        return mid, sha

    def test_verified_reachable_fix_folds_after_its_seat_is_closed(self):
        mid, sha = self.verified_fix_with_closed_seat()
        result = self.cli("resolve-logs", "complete", "--parent", "parent")
        self.assertIn("GREEN", result.stdout + result.stderr)
        self.assertEqual(self.read(mid)["stage"], "done")
        self.assertEqual(self.read(mid)["foldedInto"], "parent")
        self.assertEqual(self.read(mid)["foldCommit"], sha)
        self.assertFalse((self.missions.parent / "delegates/d1/OPEN").exists())

    def test_unreachable_fix_still_refuses_in_commit_terms_not_seat_terms(self):
        mid, _ = self.verified_fix_with_closed_seat(reachable=False)
        result = self.cli("resolve-logs", "complete", "--parent", "parent", success=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read(mid)["stage"], "verify")
        self.assertNotIn("foldCommit", self.read(mid))
        self.assertIn("fix commit is not reachable on the parent branch lcars/parent",
                      result.stdout + result.stderr)
        self.assertNotRegex(result.stdout + result.stderr, r"(?i)seat|owner")

    def test_closed_seat_does_not_substitute_for_recorded_passing_proof(self):
        mid, _ = self.verified_fix_with_closed_seat()
        self.write(self.missions / mid / "tickets/t-001/result.json", {"passed": False})
        result = self.cli("resolve-logs", "complete", "--parent", "parent", success=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("t-001 has no passing proof", result.stdout + result.stderr)
        self.assertEqual(self.read(mid)["stage"], "verify")

    def test_existing_scope_question_survives_and_one_bug_can_be_sent_back(self):
        state = self.read()
        state["awaitingHuman"] = True
        self.write(self.parent / "state.json", state)
        self.write(self.parent / "pending.json", {
            "stage": "verify", "kind": "scope", "questions": ["Approve the scope change?"]})
        first = self.log()
        second = self.log()
        pending = json.loads((self.parent / "pending.json").read_text())
        self.assertEqual(pending["kind"], "scope")
        self.assertIn("Approve the scope change?", pending["questions"])
        parent_stage = self.read()["stage"]
        second_before = {str(p): p.read_bytes()
                         for p in (self.missions / second).rglob("*") if p.is_file()}
        self.cli("feedback", "--mission", first, "--feedback", "Only this bug is wrong")
        self.assertEqual(self.read(first)["stage"], "research")
        self.assertEqual(self.read()["stage"], parent_stage,
                         "sending one bug back preserves the parent's Stage, not GREEN coverage")
        self.assertEqual(second_before, {str(p): p.read_bytes()
                                        for p in (self.missions / second).rglob("*") if p.is_file()},
                         "sending one bug back leaves every sibling file byte-identical")
        self.assertIn("stage research", self.read()["pendingQuestion"])
        self.assertIn("not verified", self.read()["pendingQuestion"])

    def test_untyped_existing_question_is_not_silently_discarded(self):
        state = self.read()
        state["awaitingHuman"] = True
        self.write(self.parent / "state.json", state)
        self.write(self.parent / "pending.json", {
            "stage": "verify", "questions": ["Approve the scope change?"]})
        mid = self.log()
        pending = json.loads((self.parent / "pending.json").read_text())
        self.assertIn("Approve the scope change?", pending["questions"])
        self.assertIn(mid, self.read()["pendingQuestion"])

    def test_sixteen_passengers_are_named_on_one_board_gate_and_in_standup(self):
        ids = ["bug-%02d" % n for n in range(16)]
        for mid in ids:
            directory = self.missions / mid
            directory.mkdir()
            self.write(directory / "state.json", {
                "id": mid, "type": "bug", "title": mid, "stage": "verify",
                "parentMission": "parent", "branch": "lcars/parent",
                "awaitingHuman": True})
        self.cli("resolve-logs", "backfill", "--parent", "parent")
        inbox = self.cli("answer", "list")
        self.assertNotIn("verify, ready for your review", inbox.stdout)
        code = ("import sys,json; sys.path.insert(0,sys.argv[1]); "
                "from lcars_serve.local_adapter import LocalAdapter; "
                "print(json.dumps(LocalAdapter(sys.argv[2],read_only=True,"
                "engines_reader=lambda: []).board()))")
        board = subprocess.run(
            ["python3", "-c", code, str(SOURCE / "web"), str(self.repo)],
            cwd=self.repo, env=self.env, check=True, capture_output=True, text=True)
        cards = json.loads(board.stdout)["missions"]
        self.assertEqual(sum(bool(c["awaiting"]) for c in cards), 1)
        parent_card = next(c for c in cards if c["id"] == "parent")
        for mid in ids:
            self.assertIn(mid, parent_card["question"])
            card = next(c for c in cards if c["id"] == mid)
            self.assertEqual(card.get("verifyWith"), "parent")
            self.assertIn("OPEN", card.get("rideAlongReason", ""))
        subprocess.run(
            ["python3", str(SOURCE / "skills/lcars-standup/standup.py"),
             "--mission", "parent"], cwd=self.repo, env=self.env, check=True,
            capture_output=True, text=True)
        reports = list((self.missions.parent / "standups").glob("*/standup.json"))
        self.assertTrue(reports)
        report = reports[0].read_text()
        for mid in ids:
            self.assertIn(mid, report)
        self.assertIn("Ride-along", report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
