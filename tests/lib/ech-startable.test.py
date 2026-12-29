"""S466 — what to do next is READ OFF THE BOARD, not remembered.

THE PROOF SURFACE is two things, and the second is the one the row's standing
instructions require.

1. Disposable boards at several shapes, driven through the REAL CLI — mid-wave,
   post-gate, everything held, everything done, an unfiled dependent chunk, a
   cycle, an unknown dependency id, and STATE/EVENT DIVERGENCE PLANTED
   DELIBERATELY. Each asserted on `lcars-ech startable` AND on `lcars-ech next`,
   because a derivation the loop does not consume is the defect wearing a hat.

2. THE S449 CAPSTONE RIG — the only long-horizon evidence this project owns, a
   recorded ~20-hour multi-mission run with its ground truth. It is not decoration
   here: `s449-capstone-rig/rig.md` declares `m-wing` with
   `depends_on: ["m-core"]` in the work order's own `fields.chunks` and then says,
   in its own words, that the ordering was *"enforced by this script's own
   sequencing, not by a product-level scheduler (no such cross-mission gate
   exists in the code; ECH missions are each independently driven)"*. That
   sentence IS this session's fault, measured four sessions before it was filed.
   `test_s449_*` replays that board and asserts the gate now exists.

⛔ THE CONTROL RUNS BOTH WAYS AND THE MUST-NOT-FIRE HALF IS PROVEN ABLE TO FAIL.
A board with no declared graph must behave EXACTLY as it did before this file
existed, and `test_zzz_ablating_*` removes each named guard from a COPY of the
product and shows the matching assertion go red. A guard that reddens nothing
when ablated is not a guard.

⚠ AND THE DANGEROUS FAILURE HERE IS A SCHEDULER THAT ALWAYS FINDS SOMETHING TO
DO. `test_nothing_startable_*` and `test_every_chunk_in_scope_is_accounted_for`
are that control: a board where genuinely nothing can start must say so plainly,
and no chunk may be quietly dropped on the way to that answer.

NO PROCESS IS EVER KILLED HERE BY NAME OR PATTERN. The one live process this
suite starts is spawned by it, in its own session, and is signalled only by the
pid it holds.

=============================================================================
⛔ S466 FIX ROUND 1 — THE SESSION WAS WRITTEN TO STOP STALLS AND BUILT THREE
=============================================================================
A fresh tester refused this session for three permanent stalls, and every one
of them is this row's own failure mode turned inward. Each now has a test that
asserts the run ADVANCES, not merely that a hold is reported:

  * `test_a_dependency_outside_scope_does_not_park_the_run` — a chunk the
    captain's `--scope` excludes was held against its dependents, and
    `build_plan` walks scope, so the chunk the verb itself called startable
    could never be offered. The plan was one `wait-dependency` row, rc 0, for
    ever, with nothing to wait for.
  * `test_a_feedback_send_back_is_not_a_divergence_and_the_run_advances` and
    `test_no_healthy_producer_sequence_trips_the_divergence_rule` — the
    claim/record rule fired on a healthy `file → drive → lcars feedback`
    sequence, and the only thing that could ever clear it was the drive the
    hold was refusing. The second test walks run.sh's WHOLE stage→action table
    instead of the one backward arm the first version spot-checked.
  * `test_s449_board_mid_run_holds_m_wing_on_m_core` — the headline
    long-horizon scenario was a TOTAL stall (neither Mission offered) that
    this suite could not see, because it only asserted that the dependent was
    held and never that the blocking chunk stayed startable.

AND THE WAY OUT IS ASSERTED, NOT JUST THE HOLD. A plan row that says "not this
one" without naming something that EXISTS on the surface it points at is a
dead end a seat cannot leave, so each hold kind's way out is checked for the
action that actually clears it: a file to repair, a pid to watch, a human to
ask.
"""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from clock_harness import guard_clock_suite as setUpModule


SOURCE = Path(__file__).resolve().parents[2]
RIG = Path(os.environ.get(
    "LCARS_S449_RIG",
    Path.home() / "Projects/lcars-dev/s449-capstone-rig"))


class Board(unittest.TestCase):
    """One disposable LCARS run with a DECLARED chunk dependency graph."""

    def setUp(self):
        scratch = SOURCE / ".test-artifacts"
        scratch.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="s466-", dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.product = SOURCE
        self.repo = self.base / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", "."], cwd=self.repo,
                       check=True, capture_output=True, text=True, timeout=60)
        self.root = self.repo / ".git/lcars"
        (self.root / "missions").mkdir(parents=True)
        self.save("config.json", {"standup": "off", "engine": "copilot",
                                  "testCommand": "true", "numberOne": False})
        self.external = self.base / "external.log"
        self.bin = self.base / "bin"
        self.bin.mkdir()
        for name in ("claude", "copilot", "gh", "crontab", "launchctl"):
            shim = self.bin / name
            shim.write_text('#!/bin/sh\nprintf "%s\\n" "$0 $*" >> "$S466_EXTERNAL"\n'
                            'exit 99\n')
            shim.chmod(0o755)
        notify = self.bin / "notify"
        notify.write_text('#!/bin/sh\nprintf "%s\\n" "notify $*" >> "$S466_EXTERNAL"\n')
        notify.chmod(0o755)
        self.home = self.base / "home"
        self.home.mkdir()
        self.job = {
            "startedAt": 1700000000, "scope": [], "missions": {}, "drivers": {},
            "delegates": {}, "questions": {}, "pending": {},
            "report": {"destination": "off", "required": False},
            "workOrder": {"id": "wo-466", "schema": "lcars-work-order-v1",
                          "merge_policy": "wait", "ceiling_policy": "park",
                          "budget": {}, "fields": {"slice": "a notes app",
                                                   "chunks": []}},
        }
        self.spawned = []
        self.addCleanup(self.stop_spawned)
        self.addCleanup(self.assert_no_external_calls)
        self.persist()

    # --- the rig ------------------------------------------------------------
    def assert_no_external_calls(self):
        self.assertFalse(self.external.exists(),
                         "a worker, forge or real-clock binary was called: "
                         + (self.external.read_text() if self.external.exists() else ""))

    def save(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n")

    def persist(self):
        self.save("autopilot.json", self.job)

    def chunk(self, cid, depends_on=(), mission=None, stage="align", **fields):
        """Declare a chunk exactly as `lcars brief` records it, and file it."""
        self.job["workOrder"]["fields"]["chunks"].append(
            {"id": cid, "title": f"Chunk {cid}", "depends_on": list(depends_on),
             "source": "the captain's brief", "ui": False, "ui_source": "n/a"})
        if cid not in self.job["scope"]:
            self.job["scope"].append(cid)
        if mission is not None:
            self.job["missions"][cid] = {"id": mission}
            self.mission(mission, stage=stage, **fields)
        self.persist()

    def mission(self, mid, stage="align", **fields):
        directory = self.root / "missions" / mid
        directory.mkdir(parents=True, exist_ok=True)
        state = {"id": mid, "title": f"Mission {mid}", "stage": stage}
        state.update(fields)
        (directory / "state.json").write_text(json.dumps(state, indent=2) + "\n")
        self.persist()
        return directory

    def set_stage(self, mid, stage):
        path = self.root / "missions" / mid / "state.json"
        state = json.loads(path.read_text())
        state["stage"] = stage
        path.write_text(json.dumps(state, indent=2) + "\n")

    def events(self, mid, *lines):
        (self.root / "missions" / mid / "events.jsonl").write_text(
            "".join(json.dumps(line) + "\n" for line in lines))

    def stage_event(self, mid, stage, kind, ts=1700000000):
        return {"ts": ts, "mission": mid, "stage": stage, "type": kind,
                "detail": kind}

    def question(self, qid, mission, what="Which schema?"):
        self.job["questions"][qid] = {"id": qid, "mission": mission, "what": what}
        self.persist()

    def spawn_sleeper(self):
        """A real, disposable process IN ITS OWN SESSION whose pid we hold."""
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        self.spawned.append(child)
        return child

    def stop_spawned(self):
        # BY PID, ONLY EVER BY PID, and only pids this suite itself started.
        for child in reversed(self.spawned):
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except (OSError, ProcessLookupError):
                    pass
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass

    def hold_drive_lock(self, mid, pid):
        lock = self.root / "missions" / mid / "driver.lock"
        lock.mkdir(parents=True, exist_ok=True)
        (lock / "pid").write_text(f"{pid}\n")

    # --- the product under test ---------------------------------------------
    def use_product(self, relative, find, replace):
        """Copy the product, make ONE edit, and point this test at the copy."""
        copy = self.base / "ablated"
        if not copy.exists():
            shutil.copytree(SOURCE / "skills", copy / "skills", symlinks=True)
        target = copy / relative
        text = target.read_text()
        self.assertIn(find, text, f"the ablation anchor is not in {relative}")
        target.write_text(text.replace(find, replace, 1))
        self.product = copy
        return copy

    def env(self):
        return dict(
            os.environ, HOME=str(self.home),
            PATH=f"{self.bin}:{os.environ['PATH']}",
            LCARS_ECH_CWD=str(self.repo), LCARS_SELF_CMD="lcars-ech",
            LCARS_NOTIFY=str(self.bin / "notify"),
            S466_EXTERNAL=str(self.external),
            LCARS_ECH_AS="", LCARS_ECH_CALLER="", LCARS_VERSION_CHECK="0",
            LCARS_GH_BIN=str(self.bin / "gh"),
            LCARS_WORKER_BIN=str(self.bin / "copilot"),
            LCARS_COPILOT_BIN=str(self.bin / "copilot"),
            LCARS_CLAUDE_BIN=str(self.bin / "claude"),
            LCARS_CRONTAB_BIN=str(self.bin / "crontab"),
            LCARS_LAUNCHCTL_BIN=str(self.bin / "launchctl"),
            LCARS_LAUNCHAGENTS_DIR=str(self.base / "agents"),
            LCARS_OWNER_ENFORCE="0", PYTHONDONTWRITEBYTECODE="1")

    def cli(self, *args, product=None, expect=0):
        """THE REAL VERB, through the real shell entry point."""
        result = subprocess.run(
            ["bash", str((product or self.product) / "skills/lcars-eeh/ech.sh"), *args],
            cwd=self.repo, env=self.env(), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=180)
        if expect is not None:
            self.assertEqual(result.returncode, expect,
                             result.stdout + result.stderr)
        return result

    def verb(self, *args, expect=0):
        """`lcars-ech startable` through the shell entry point the captain and a
        seat actually type — the verb itself, not just the helper behind it."""
        return self.cli("startable", *args, expect=expect)

    def startable(self, product=None, root=None, expect=0):
        result = subprocess.run(
            [sys.executable,
             str((product or self.product) / "skills/lcars-eeh/startable.py"),
             "--root", str(root or self.root), "report"],
            cwd=self.repo, env=self.env(), capture_output=True, text=True, timeout=180)
        if expect is not None:
            self.assertEqual(result.returncode, expect,
                             result.stdout + result.stderr)
        return result.stdout

    # --- reading the answer --------------------------------------------------
    def section(self, report, heading):
        """The DATA rows under one heading, as the verb printed them.

        A data row is tab-separated; the "none …" line a section prints when it
        is empty is prose and carries no tab, which is what tells the two apart.
        The first version of this helper counted that prose as a row, so EVERY
        empty-section assertion in this file passed for the wrong reason and six
        ablations reported "did not bite" when they had.
        """
        rows, inside = [], False
        for line in report.splitlines():
            if re.match(r"^[A-Z][A-Z ]+ \(\d+\)$", line):
                inside = line.startswith(heading + " (")
                continue
            if inside and line.startswith("  ") and "\t" in line:
                rows.append(line[2:])
        return rows

    def ids(self, report, heading):
        return [row.split("\t")[0] for row in self.section(report, heading)]

    def plan(self, output):
        """The `PLAN (in order):` block `next --all` prints, as raw lines."""
        rows, inside = [], False
        for line in output.splitlines():
            if line.startswith("PLAN (in order):"):
                inside = True
                continue
            if inside and line.strip():
                rows.append(line.strip())
        return rows

    def snapshot(self):
        out = {}
        for path in sorted(self.root.rglob("*")):
            if path.is_file():
                stat = path.stat()
                out[str(path)] = (stat.st_size, stat.st_mtime_ns)
        return out

    # =======================================================================
    # THE DECLARED GRAPH — the field that was on disk and read by nothing
    # =======================================================================
    def test_the_declared_dependency_holds_the_dependent_chunk(self):
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        report = self.startable()
        self.assertEqual(self.ids(report, "STARTABLE"), ["drive"])
        self.assertIn("m-store", self.section(report, "STARTABLE")[0])
        held = self.section(report, "NOT STARTABLE")
        self.assertEqual(len(held), 1, report)
        self.assertTrue(held[0].startswith("wait-dependency\teditor\tm-editor"), report)
        self.assertIn("workOrder.fields.chunks", held[0])

    def test_the_loop_itself_no_longer_offers_a_dependency_held_chunk(self):
        """⛔ ARRIVAL, NOT COMPOSITION. The hold has to reach the one surface a
        seat reads for its next move, through the real verb."""
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: drive m-store", out)
        self.assertNotIn("drive m-editor", out,
                         "the loop still offers a chunk whose declared foundation "
                         "has not landed:\n" + out)
        rows = self.plan(out)
        self.assertTrue(any("wait-dependency m-editor" in row for row in rows),
                        "the reason never reached the plan — and it names the "
                        "MISSION, per startable.py's one `plan_arg` rule:\n" + out)

    def test_the_hold_lifts_the_moment_the_blocking_chunk_reaches_done(self):
        """THE CONTROL THE OTHER WAY: it must not be a permanent park."""
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        self.assertNotIn("drive m-editor", self.cli("next", "--all").stdout)
        self.set_stage("m-store", "done")
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: drive m-editor", out, out)
        self.assertNotIn("wait-dependency", out, out)

    def test_a_verify_stage_dependency_still_holds_its_dependents(self):
        """`verify` is finished-but-unreviewed. The threshold is DECLARED as
        `done`, so a dependent waits — and the blocking chunk's own Verify gate
        is what the plan offers instead, so the run is never stuck."""
        self.chunk("store", mission="m-store", stage="verify")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: verify-gate m-store", out)
        self.assertNotIn("drive m-editor", out)
        self.assertIn("is at verify, not done", self.startable())

    def test_a_dependent_chunk_that_is_already_at_verify_is_never_held(self):
        """⛔ A HOLD MUST NEVER STRAND FINISHED WORK. Work driven ahead of its
        foundation still reaches the captain's gate; holding it would make
        completed work vanish off the board entirely."""
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="verify")
        report = self.startable()
        self.assertIn("verify-gate", self.ids(report, "STARTABLE"), report)
        rows = self.plan(self.cli("next", "--all").stdout)
        self.assertTrue(any("verify-gate m-editor" in row for row in rows), rows)

    def test_an_unfiled_dependent_chunk_is_not_offered_for_filing_either(self):
        """Filing is not free — it runs the Align/Research grill and produces a
        plan premised on a foundation that has not landed."""
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"])
        out = self.cli("next", "--all").stdout
        self.assertNotIn("file editor", out, out)
        self.assertTrue(any("wait-dependency editor" in row for row in self.plan(out)),
                        out)
        self.set_stage("m-store", "done")
        self.assertIn("file editor", self.cli("next", "--all").stdout)

    # =======================================================================
    # ⛔ S466 FIX ROUND 1 — A DEPENDENCY OUTSIDE `--scope` IS A FACT ABOUT THE
    # RUN, NOT A REASON TO PARK IT
    # =======================================================================
    def narrowed(self, stage="plan"):
        """The board `lcars-ech init --spec … --scope M1 --work-order wo.json`
        creates when `wo.json` declares M0 and M1 and `--scope` is narrowed to
        M1 — "M0 landed last run, run what is left". `work-order.py scope`
        validates only that scope is a list of strings and never cross-checks it
        against `workOrder.fields.chunks`, so the shape is fully supported."""
        self.chunk("M0")
        self.chunk("M1", depends_on=["M0"], mission="m-m1", stage=stage)
        self.job["scope"] = ["M1"]
        self.persist()

    def test_a_dependency_outside_scope_does_not_park_the_run(self):
        """⛔ THE MOST VALUABLE FINDING OF THE REFUSAL, AND IT IS A PERMANENT
        STALL. The first version held M1 on M0 and `build_plan` iterates
        `${initialization:-$scope}`, so the chunk the verb ITSELF called
        startable (`file M0`) was never offered — `NEXT: wait-dependency M1`
        was the whole plan, rc 0, for ever, with nothing to wait for and
        nothing to do."""
        self.narrowed()
        report = self.startable()
        self.assertEqual(self.ids(report, "STARTABLE"), ["drive"], report)
        self.assertEqual(self.section(report, "NOT STARTABLE"), [], report)
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: drive m-m1", out, out)
        self.assertNotIn("wait-dependency", out, out)

    def test_a_chunk_outside_scope_is_reported_and_never_offered_for_filing(self):
        """THE OTHER HALF OF THE SAME CONTRADICTION. `derive()` answers for every
        chunk the graph names, and the first version printed the out-of-scope
        one as `file M0` STARTABLE — an action `build_plan` can never print,
        because it walks recorded scope. The verb and the one surface a seat
        reads for its next move disagreed about the same board."""
        self.narrowed()
        report = self.startable()
        self.assertNotIn("file", self.ids(report, "STARTABLE"), report)
        rows = self.section(report, "OUT OF SCOPE")
        self.assertEqual(len(rows), 1, report)
        self.assertTrue(rows[0].startswith("M0\t"), rows[0])
        self.assertIn("NOT in its recorded scope", rows[0])
        self.assertNotIn("file M0", self.cli("next", "--all").stdout)

    def test_the_narrowing_is_disclosed_on_the_dependent_s_own_row(self):
        """NOT HELD IS NOT THE SAME AS NOT SAID. Silence about a declared
        dependency this run cannot see would be the whole class this row is
        named after, so the fact rides the row that is being offered."""
        self.narrowed()
        startable = self.section(self.startable(), "STARTABLE")
        self.assertEqual(len(startable), 1)
        self.assertIn("DECLARED DEPENDENCY OUTSIDE THIS RUN'S SCOPE", startable[0])
        self.assertIn("depends on M0", startable[0])

    def test_an_in_scope_dependency_is_still_held_when_scope_is_narrowed(self):
        """⛔ THE MUST-NOT-FIRE HALF: narrowing scope must not switch the guard
        off for the chunks the run DOES own."""
        self.chunk("M0")
        self.chunk("M1", depends_on=["M0"], mission="m-m1", stage="plan")
        self.chunk("M2", depends_on=["M1"], mission="m-m2", stage="plan")
        self.job["scope"] = ["M1", "M2"]
        self.persist()
        report = self.startable()
        held = [row for row in self.section(report, "NOT STARTABLE")
                if row.startswith("wait-dependency\tM2")]
        self.assertEqual(len(held), 1, report)
        self.assertIn("chunk M1's Mission m-m1 is at plan, not done", held[0])

    def test_zzz_ablating_the_scope_boundary_rebuilds_the_permanent_stall(self):
        """⛔ THE STALL ITSELF, PROVEN ABLE TO COME BACK. Remove the boundary and
        the SAME board parks on a dependency no action on the plan can clear."""
        self.narrowed()
        self.assertIn("NEXT: drive m-m1", self.cli("next", "--all").stdout)

        self.use_product("skills/lcars-eeh/startable.py",
                         "        if in_scope and cid not in in_scope:\n",
                         "        if False:\n")
        self.use_product("skills/lcars-eeh/startable.py",
                         "        if in_scope and dep not in in_scope:\n",
                         "        if False:\n")
        out = self.cli("next", "--all").stdout
        self.assertNotIn("NEXT: drive m-m1", out,
                         "ABLATION DID NOT BITE — the scope boundary cannot fail, so "
                         "the claim that an out-of-scope dependency no longer parks "
                         "the run proves nothing.\n" + out)
        self.assertIn("wait-dependency", out, out)

    def test_a_retired_dependency_is_named_rather_than_treated_as_satisfied(self):
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        shutil.move(str(self.root / "missions/m-store"),
                    str(self.root / "archived-missions/m-store"))
        (self.root / "archived-missions/m-store/retirement.json").write_text(
            json.dumps({"reason": "the captain cut it"}, indent=2) + "\n")
        report = self.startable()
        held = " | ".join(self.section(report, "NOT STARTABLE"))
        self.assertIn("RETIRED", held, report)
        self.assertIn("needs a human", held, report)

    # =======================================================================
    # THE RECORDED GRAPH IS RE-VALIDATED, NOT TRUSTED
    # =======================================================================
    def test_an_unknown_dependency_id_is_reported_rather_than_dropped(self):
        self.chunk("api", depends_on=["nowhere"], mission="m-api", stage="align")
        report = self.startable()
        self.assertEqual(self.ids(report, "STARTABLE"), [], report)
        held = " | ".join(self.section(report, "NOT STARTABLE"))
        self.assertIn("graph-unreadable", held)
        self.assertIn("does not name at all", held)
        self.assertNotIn("drive m-api", self.cli("next", "--all").stdout)

    def test_a_cycle_in_the_recorded_graph_is_reported_and_holds_its_chunks(self):
        self.chunk("a", depends_on=["b"], mission="m-a", stage="align")
        self.chunk("b", depends_on=["a"], mission="m-b", stage="align")
        report = self.startable()
        held = " | ".join(self.section(report, "NOT STARTABLE"))
        self.assertIn("cycle", held, report)
        self.assertEqual(self.ids(report, "STARTABLE"), [], report)
        out = self.cli("next", "--all").stdout
        self.assertNotIn("drive m-a", out)
        self.assertNotIn("drive m-b", out)

    def test_a_depends_on_that_is_not_a_list_of_ids_is_held_not_assumed_free(self):
        self.chunk("api", mission="m-api", stage="align")
        self.job["workOrder"]["fields"]["chunks"][0]["depends_on"] = "store"
        self.persist()
        report = self.startable()
        self.assertIn("WORK ORDER PROBLEM", report)
        self.assertIn("graph-unreadable", " ".join(self.section(report, "NOT STARTABLE")))

    def test_a_self_dependency_is_reported_as_an_unreadable_order(self):
        self.chunk("cs", depends_on=["cs"], mission="m-s", stage="plan")
        report = self.startable()
        self.assertEqual(self.ids(report, "STARTABLE"), [], report)
        self.assertIn("graph-unreadable", self.ids(report, "NOT STARTABLE"), report)

    # =======================================================================
    # ⛔ S466 FIX ROUND 1 — THREE HOLD KINDS, THREE WAYS OUT. A HOLD WHOSE WAY
    # OUT LIES IS THE SAME DEFECT AS A HOLD THAT IS WRONG.
    # =======================================================================
    def test_an_unreadable_order_is_its_own_plan_kind_and_names_the_file(self):
        """The first version printed `NEXT: wait-dependency ca` for a CYCLE and
        told the seat the run was "waiting on work that is already in flight or
        already gated" — both false — while nothing anywhere said "repair
        autopilot.json". An unreadable order needs a human, and the one surface
        a seat reads for its next move has to say which file."""
        self.chunk("a", depends_on=["b"], mission="m-a", stage="align")
        self.chunk("b", depends_on=["a"], mission="m-b", stage="align")
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: graph-unreadable m-a", out, out)
        self.assertNotIn("wait-dependency", out, out)
        self.assertIn("REPAIR THIS FILE: .git/lcars/autopilot.json", out, out)
        self.assertIn("workOrder.fields.chunks", out, out)
        self.assertIn("WHO: a human.", out, out)
        self.assertIn("PLAYBOOK: ## 8a.", out, out)
        self.assertIn("repair .git/lcars/autopilot.json",
                      " | ".join(self.section(self.startable(), "NOT STARTABLE")))

    def test_an_in_flight_hold_is_its_own_plan_kind_and_says_a_pid_settles_it(self):
        """It was announced as `NEXT: wait-dependency c-one` and told "WHAT
        SETTLES IT: the chunk named above reaching done". What settles it is a
        worker process exiting, and the way out now says exactly that — and
        says not to kill it."""
        self.chunk("store", mission="m-store", stage="implement")
        self.events("m-store", self.stage_event("m-store", "implement", "stage_start"))
        child = self.spawn_sleeper()
        self.hold_drive_lock("m-store", child.pid)
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: in-flight m-store", out, out)
        self.assertNotIn("wait-dependency", out, out)
        self.assertIn("THE PROCESS NAMED IN THE REASON ABOVE EXITING", out, out)
        self.assertIn("CHECK IT, DO NOT KILL IT", out, out)
        self.assertNotIn("the chunk named above reaching done", out, out)

    def test_a_retired_dependency_is_its_own_plan_kind_with_a_human_s_way_out(self):
        """`chunk_disposition` said in its own words that a dependent of retired
        work "needs a human, not a start order", and the first version then
        handed that sentence to the plan kind whose way out says to wait for the
        chunk to reach done. Retired work never reaches done."""
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        (self.root / "archived-missions").mkdir(parents=True, exist_ok=True)
        shutil.move(str(self.root / "missions/m-store"),
                    str(self.root / "archived-missions/m-store"))
        (self.root / "archived-missions/m-store/retirement.json").write_text(
            json.dumps({"reason": "the captain cut it"}, indent=2) + "\n")
        report = self.startable()
        self.assertIn("dependency-unreachable", self.ids(report, "NOT STARTABLE"),
                      report)
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: dependency-unreachable m-editor", out, out)
        self.assertIn("THIS IS NOT A WAIT.", out, out)
        self.assertIn("will NEVER reach done", out, out)
        self.assertIn("lcars-ech ask", out, out)

    def test_every_hold_kind_the_loop_consumes_has_a_playbook_heading(self):
        """A plan kind with no heading prints a `PLAYBOOK:` line naming nothing,
        which is how a seat ends up working from memory — and the first version
        shipped three kinds behind one heading."""
        rows = dict(line.split("\t", 1) for line in
                    self.cli("playbook").stdout.splitlines() if "\t" in line)
        for kind in ("wait-dependency", "dependency-unreachable", "in-flight",
                     "graph-unreadable", "divergence"):
            self.assertIn(kind, rows)
            self.assertTrue(rows[kind].startswith("## "), rows.get(kind))

    def test_zzz_ablating_the_per_kind_plan_rows_collapses_them_again(self):
        """⛔ THE DISTINCTION ITSELF, PROVEN LOAD-BEARING. With `plan_lines`
        printing one kind for all of them, an in-flight hold is announced as a
        dependency wait and told to wait for a chunk to reach done."""
        self.chunk("store", mission="m-store", stage="implement")
        self.events("m-store", self.stage_event("m-store", "implement", "stage_start"))
        child = self.spawn_sleeper()
        self.hold_drive_lock("m-store", child.pid)
        self.assertIn("NEXT: in-flight m-store", self.cli("next", "--all").stdout)

        self.use_product("skills/lcars-eeh/startable.py",
                         '        row("line", item["kind"], plan_arg(item), item["why"])',
                         '        row("line", "wait-dependency", plan_arg(item), '
                         'item["why"])')
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: wait-dependency m-store", out,
                      "ABLATION DID NOT BITE — the per-kind plan row cannot fail, so "
                      "the claim that each hold gets its own way out proves nothing.\n"
                      + out)

    def test_a_live_mission_driver_the_ech_never_recorded_holds_the_mission(self):
        """⛔ THE UNPROVEN GUARD, GIVEN A CONTROL. `_driver_veto` was ablatable
        with NOTHING reddening, because its answer was filed under a kind the
        loop's hold set excludes. `driver_live` (ech.sh:1635) reads
        `drivers.<id>.pid` out of autopilot.json — THE ECH'S OWN table — so a
        Mission held by a worker the ECH did not start has no older arm at all,
        and `next` offered a drive straight into it. There is no unterminated
        `stage_start` here, so `_in_flight_veto` returns None first and this is
        the only guard that can answer."""
        self.chunk("store", mission="m-store", stage="implement")
        self.events("m-store",
                    self.stage_event("m-store", "schedule", "stage_start"),
                    self.stage_event("m-store", "schedule", "stage_done"))
        child = self.spawn_sleeper()
        self.hold_drive_lock("m-store", child.pid)
        report = self.startable()
        held = self.section(report, "NOT STARTABLE")
        self.assertEqual(len(held), 1, report)
        self.assertTrue(held[0].startswith("in-flight\tstore\tm-store"), held[0])
        self.assertIn("live recorded driver of its own", held[0])
        self.assertIn(str(child.pid), held[0])
        self.assertNotIn("drive m-store", self.cli("next", "--all").stdout)

    def test_zzz_ablating_the_mission_driver_guard_offers_a_second_pair_of_hands(self):
        """⛔ THE CONTROL THAT WAS MISSING. With the guard gone the loop offers a
        drive on a Mission a live worker is holding."""
        self.chunk("store", mission="m-store", stage="implement")
        self.events("m-store",
                    self.stage_event("m-store", "schedule", "stage_start"),
                    self.stage_event("m-store", "schedule", "stage_done"))
        child = self.spawn_sleeper()
        self.hold_drive_lock("m-store", child.pid)
        self.assertNotIn("drive m-store", self.cli("next", "--all").stdout)

        self.use_product("skills/lcars-eeh/startable.py",
                         "    pid = driver_pid(Path(mission_dir))\n"
                         "    if pid is not None:\n",
                         "    pid = None\n    if pid is not None:\n")
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: drive m-store", out,
                      "ABLATION DID NOT BITE — the Mission-driver guard cannot fail, "
                      "so it is still an unproven guard.\n" + out)

    def test_a_held_row_reports_its_own_unreadable_events_lines(self):
        """⛔ THIS ROW'S OWN CLASS, INSIDE THE FILE WHOSE DOCSTRING QUOTES THE
        RULE. `recorded()` counted the unparsable lines and the incomplete-record
        note was computed, and both were attached ONLY on the STARTABLE
        branches — so a HELD Mission's gap in the record was measured and then
        thrown away."""
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        (self.root / "missions/m-editor/events.jsonl").write_text(
            "GARBAGE\nALSO GARBAGE\n")
        held = self.section(self.startable(), "NOT STARTABLE")
        self.assertEqual(len(held), 1, held)
        self.assertIn("2 unreadable events.jsonl line(s)", held[0])
        self.assertIn("a gap, not a pass", held[0])

    def test_zzz_ablating_the_held_row_notes_discards_the_gap_again(self):
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        (self.root / "missions/m-editor/events.jsonl").write_text(
            "GARBAGE\nALSO GARBAGE\n")
        self.assertIn("2 unreadable events.jsonl line(s)",
                      self.section(self.startable(), "NOT STARTABLE")[0])

        self.use_product(
            "skills/lcars-eeh/startable.py",
            '                             "why": join_notes(reason, narrowed, extra)})',
            '                             "why": reason})')
        held = self.section(self.startable(), "NOT STARTABLE")
        self.assertNotIn("unreadable events.jsonl line(s)", held[0],
                         "ABLATION DID NOT BITE — the held row's notes cannot fail, so "
                         "the claim that the gap is reported proves nothing.\n"
                         + held[0])

    # =======================================================================
    # E3 — `state.json` IS A CLAIM; `events.jsonl` IS THE RECORD
    # =======================================================================
    def test_a_divergent_mission_is_named_and_not_resolved(self):
        self.chunk("store", mission="m-store", stage="implement")
        self.events("m-store",
                    self.stage_event("m-store", "implement", "stage_start"),
                    self.stage_event("m-store", "implement", "stage_done"))
        before = json.loads((self.root / "missions/m-store/state.json").read_text())
        report = self.startable()
        rows = self.section(report, "DIVERGENCE")
        self.assertEqual(len(rows), 1, report)
        self.assertIn("state.json CLAIMS stage=implement", rows[0])
        self.assertIn("events.jsonl RECORDS stage_done implement", rows[0])
        self.assertIn("rather than picking a side", rows[0])
        self.assertEqual(self.ids(report, "STARTABLE"), [], report)
        self.assertEqual(
            before, json.loads((self.root / "missions/m-store/state.json").read_text()),
            "the verb RESOLVED the divergence by rewriting the claim")

    def test_the_loop_holds_a_divergent_mission_and_says_what_settles_it(self):
        self.chunk("store", mission="m-store", stage="implement")
        self.events("m-store",
                    self.stage_event("m-store", "implement", "stage_start"),
                    self.stage_event("m-store", "implement", "stage_done"))
        out = self.cli("next", "--all").stdout
        self.assertNotIn("drive m-store", out, out)
        self.assertIn("NEXT: divergence m-store", out, out)
        self.assertIn("DO NOT PICK A SIDE", out)
        self.assertIn("events.jsonl", out)
        self.assertIn("PLAYBOOK: ## 8a.", out,
                      "a plan kind with no playbook heading is how a seat ends up "
                      "working from memory")

    def test_a_healthy_producer_sequence_is_not_called_divergent(self):
        """THE MUST-NOT-FIRE HALF. run.sh writes `stage_done X` only once the
        stage pointer has already left X, so a normal advance must be silent —
        and so must Plan Review's BACKWARD send-back, which the first version of
        this rule flagged."""
        self.chunk("store", mission="m-store", stage="validate")
        self.events("m-store",
                    self.stage_event("m-store", "research", "stage_start"),
                    self.stage_event("m-store", "research", "stage_done"))
        self.assertEqual(self.section(self.startable(), "DIVERGENCE"), [])
        self.set_stage("m-store", "plan")
        self.events("m-store",
                    self.stage_event("m-store", "plan-review", "stage_start"),
                    self.stage_event("m-store", "plan-review", "stage_done"))
        report = self.startable()
        self.assertEqual(self.section(report, "DIVERGENCE"), [], report)
        self.assertIn("drive", self.ids(report, "STARTABLE"), report)

    # ---- S466 FIX ROUND 1: the rule's premise was only true of a DRIVE -------
    #
    # run.sh's own table, read off the producer rather than remembered:
    #   `run.sh:29304-29306` maps each stage to the ONE action that advances it,
    #   `run.sh:29342`/`:29444` emit `stage_start`/`stage_done` with that ACTION,
    #   and `advance()` leaves the pointer at the stage AFTER it.
    STAGE_ACTION = {"align": "research", "research": "research",
                    "validate": "validate", "plan": "plan",
                    "plan-review": "plan-review", "schedule": "schedule",
                    "implement": "implement"}
    AFTER_ACTION = {"research": "validate", "validate": "plan",
                    "plan": "plan-review", "plan-review": "schedule",
                    "schedule": "implement", "implement": "verify"}

    def test_no_healthy_producer_sequence_trips_the_divergence_rule(self):
        """⛔ THE MISS THAT MADE THE FIRST VERSION A PERMANENT STALL, ASSERTED
        OVER THE WHOLE TABLE INSTEAD OF ONE ARM.

        The first version checked exactly ONE backward arm (Plan Review's
        send-back) and declared the rule safe. S466's own tester found the other
        one. So this walks EVERY advance run.sh can make, plus both of its
        no-event backward moves, and asserts the rule is silent for all of them
        — the enumeration, not a spot check.
        """
        self.chunk("store", mission="m-store", stage="align")
        for stage, action in sorted(self.STAGE_ACTION.items()):
            self.set_stage("m-store", self.AFTER_ACTION[action])
            self.events("m-store",
                        self.stage_event("m-store", action, "stage_start"),
                        self.stage_event("m-store", action, "stage_done"))
            report = self.startable()
            self.assertEqual(self.section(report, "DIVERGENCE"), [],
                             f"a healthy advance from {stage} (action {action}) is "
                             f"reported as a divergence:\n{report}")
        # Plan Review's BACKWARD send-back (run.sh:6028 set_stage "plan").
        self.set_stage("m-store", "plan")
        self.events("m-store",
                    self.stage_event("m-store", "plan-review", "stage_start"),
                    self.stage_event("m-store", "plan-review", "stage_done"))
        self.assertEqual(self.section(self.startable(), "DIVERGENCE"), [])
        # `lcars feedback`'s backward send-back: set_stage "research", NO event,
        # feedback.md appended first (feedback.sh:209 before :254/:310).
        self.set_stage("m-store", "research")
        self.events("m-store",
                    self.stage_event("m-store", "research", "stage_start"),
                    self.stage_event("m-store", "research", "stage_done"))
        (self.root / "missions/m-store/feedback.md").write_text(
            "## 2026-12-25 — captain\nthe PRD missed the offline case\n")
        report = self.startable()
        self.assertEqual(self.section(report, "DIVERGENCE"), [], report)

    def feedback_send_back(self):
        """THE SEQUENCE THE TESTER REPRODUCED, with the trace the verb leaves:
        file a Mission, drive it one Stage from `align` (both stage events carry
        the ACTION, which `run.sh:29304` maps to `research`), then
        `lcars feedback` — which appends feedback.md and does
        `set_stage "research"` with no event at all."""
        self.chunk("store", mission="m-store", stage="research")
        self.events("m-store",
                    self.stage_event("m-store", "research", "stage_start"),
                    self.stage_event("m-store", "research", "stage_done"))
        (self.root / "missions/m-store/feedback.md").write_text(
            "## 2026-12-25 — captain\nthe PRD missed the offline case\n")

    def test_a_feedback_send_back_is_not_a_divergence_and_the_run_advances(self):
        """⛔ A PERMANENT STALL ON A HEALTHY BOARD. The first version called this
        board divergent, and the loop then refused the only drive that could
        ever write another `stage_done` — so "let it settle, then run startable
        again" was a dead end BY CONSTRUCTION."""
        self.feedback_send_back()
        report = self.startable()
        self.assertEqual(self.section(report, "DIVERGENCE"), [], report)
        self.assertEqual(self.ids(report, "STARTABLE"), ["drive"], report)
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: drive m-store", out, out)
        self.assertNotIn("divergence", out, out)

    def test_the_suppressed_divergence_hold_says_so_rather_than_going_quiet(self):
        """A guard that stops firing silently is the other half of the same
        defect: the fact is stated on the row it applies to."""
        self.feedback_send_back()
        startable = self.section(self.startable(), "STARTABLE")
        self.assertEqual(len(startable), 1)
        self.assertIn("SEND-BACK, NOT A DIVERGENCE", startable[0])
        self.assertIn("feedback.md", startable[0])

    def test_the_same_board_without_the_send_back_trace_is_still_divergent(self):
        """⛔ THE MUST-NOT-FIRE CONTROL'S OWN CONTROL. The escape is keyed on
        `feedback.md`, the producer's own durable trace — not on the stage name
        — so the identical board WITHOUT it is still reported."""
        self.feedback_send_back()
        (self.root / "missions/m-store/feedback.md").unlink()
        report = self.startable()
        self.assertEqual(len(self.section(report, "DIVERGENCE")), 1, report)
        self.assertIn("no feedback.md", self.section(report, "DIVERGENCE")[0])

    def test_zzz_ablating_the_send_back_reader_rebuilds_the_permanent_stall(self):
        """⛔ THE SECOND READER, PROVEN LOAD-BEARING. Remove it and the healthy
        send-back board parks for ever again."""
        self.feedback_send_back()
        self.assertIn("NEXT: drive m-store", self.cli("next", "--all").stdout)

        self.use_product(
            "skills/lcars-eeh/startable.py",
            '    if claimed != FEEDBACK_STAGE:\n',
            "    if True:\n")
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: divergence m-store", out,
                      "ABLATION DID NOT BITE — the send-back reader cannot fail, so "
                      "the claim that a healthy send-back no longer parks the run "
                      "proves nothing.\n" + out)

    def test_the_divergence_way_out_names_an_action_that_exists(self):
        """A HOLD WHOSE WAY OUT LIES IS THE SAME DEFECT AS A HOLD THAT IS WRONG.
        "let it settle, then run startable again" could never clear this one —
        the only thing that writes another `stage_done` is the drive the hold is
        refusing. The way out now says so and names `ask`."""
        self.chunk("store", mission="m-store", stage="implement")
        self.events("m-store",
                    self.stage_event("m-store", "implement", "stage_start"),
                    self.stage_event("m-store", "implement", "stage_done"))
        out = self.cli("next", "--all").stdout
        self.assertIn("NEXT: divergence m-store", out)
        self.assertIn("Re-reading will NOT change the", out, out)
        self.assertIn("lcars-ech ask", out, out)
        self.assertIn("This hold parks ONE Mission.", out, out)

    def test_a_recorded_stage_in_flight_under_a_live_process_holds_the_mission(self):
        """S312's measured fault: `next` reads only the pid the ECH recorded, so
        a Mission advanced by `respond`, `--step` or a delegate is invisible to
        it and a second drive writes state under a running worker."""
        self.chunk("store", mission="m-store", stage="implement")
        self.events("m-store", self.stage_event("m-store", "implement", "stage_start"))
        child = self.spawn_sleeper()
        self.hold_drive_lock("m-store", child.pid)
        report = self.startable()
        held = " | ".join(self.section(report, "NOT STARTABLE"))
        self.assertIn("in-flight", self.ids(report, "NOT STARTABLE"), report)
        self.assertIn("stage_start implement", held)
        self.assertIn(str(child.pid), held)
        self.assertNotIn("drive m-store", self.cli("next", "--all").stdout)

    def test_a_dead_stage_start_is_reported_as_an_incomplete_record_not_a_hold(self):
        """⛔ THE ANTI-STALL CONTROL. A SIGKILLed stage writes no end event, so a
        hold on the record alone would park that Mission FOR EVER — the stall
        this row is named after, built by the session written to stop it. The
        same fact is reported instead, and the Mission stays startable."""
        self.chunk("store", mission="m-store", stage="implement")
        self.events("m-store", self.stage_event("m-store", "implement", "stage_start"))
        report = self.startable()
        startable = self.section(report, "STARTABLE")
        self.assertEqual(len(startable), 1, report)
        self.assertIn("RECORD INCOMPLETE", startable[0], report)
        self.assertIn("ended without recording how", startable[0])
        self.assertIn("NEXT: drive m-store", self.cli("next", "--all").stdout)

    def test_an_unreadable_events_line_is_counted_as_a_gap_not_swallowed(self):
        self.chunk("store", mission="m-store", stage="implement")
        (self.root / "missions/m-store/events.jsonl").write_text("not json at all\n")
        self.assertIn("unreadable events.jsonl line(s)", self.startable())

    # =======================================================================
    # ⚠ A SCHEDULER THAT ALWAYS FINDS SOMETHING TO DO IS THE DANGEROUS FAILURE
    # =======================================================================
    def test_nothing_startable_is_said_plainly_and_nothing_is_invented(self):
        self.chunk("store", mission="m-store", stage="implement",
                   awaitingHuman=True)
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        report = self.startable()
        self.assertEqual(self.ids(report, "STARTABLE"), [], report)
        self.assertIn("nothing is startable right now", report)
        self.assertIn("this verb does not invent work", report)
        self.assertEqual(len(self.section(report, "NOT STARTABLE")), 2, report)

    def test_everything_done_is_reported_as_finished_and_not_as_startable(self):
        self.chunk("store", mission="m-store", stage="done")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="done")
        report = self.startable()
        self.assertEqual(self.ids(report, "STARTABLE"), [], report)
        self.assertEqual(self.ids(report, "NOT STARTABLE"), [], report)
        self.assertEqual(sorted(self.ids(report, "FINISHED")), ["editor", "store"])

    def test_a_scope_chunk_outside_the_declared_graph_is_still_answered_for(self):
        """A chunk in `scope` that the work order's graph does not name is
        dependency-FREE, not invisible. Scope order is not a dependency claim,
        so it gets the answer it would have had before this file existed."""
        self.chunk("store", mission="m-store", stage="implement")
        self.job["scope"].append("never-declared")
        self.persist()
        report = self.startable()
        self.assertIn("never-declared", report)
        self.assertNotIn("ACCOUNTING RED", report, report)

    def test_the_accounting_guard_fires_when_a_bucket_drops_a_chunk(self):
        """⛔ THE GUARD IS PROVEN REACHABLE, NOT ASSERTED TO BE.

        `account()` is an invariant over `derive()`: no board this suite can
        build reaches it, because every branch of `derive()` appends somewhere.
        That makes it exactly the shape this row calls out — a guard that
        reddens nothing — UNLESS its reachability is demonstrated. So the thing
        it watches is broken on a COPY of the product: one bucket stops
        recording, a chunk falls through, and the guard names it by id. Without
        this the sentence "no chunk is silently dropped" would be decoration.
        """
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("ghost", mission="m-ghost", stage="done")
        self.assertNotIn("ACCOUNTING RED", self.startable())

        self.use_product(
            "skills/lcars-eeh/startable.py",
            '                finished.append({"chunk": cid, "mission": mid, '
            '"why": "at done"})\n',
            "                pass\n")
        report = self.startable()
        self.assertIn("ACCOUNTING RED", report, report)
        self.assertIn("ghost", report.split("ACCOUNTING RED")[1])

    def test_a_gated_mission_is_held_with_its_gate_named(self):
        self.chunk("store", mission="m-store", stage="implement", awaitingHuman=True)
        (self.root / "missions/m-store/pending.json").write_text(
            json.dumps({"stage": "implement", "kind": "scope"}, indent=2) + "\n")
        held = " | ".join(self.section(self.startable(), "NOT STARTABLE"))
        self.assertIn("awaitingHuman gate (scope)", held)
        self.assertIn("never crosses one", held)

    def test_a_gate_that_has_cleared_makes_its_chunk_startable_again(self):
        """THE POST-GATE SHAPE. A gate is only an answer away from being work
        again, and the board must say so on the very next call — nothing is
        carried from the call that held it."""
        self.chunk("store", mission="m-store", stage="implement", awaitingHuman=True)
        self.question("q1", "m-store")
        self.assertEqual(self.ids(self.startable(), "STARTABLE"), [])

        self.job["questions"]["q1"]["answeredAt"] = 1700000900
        self.job["questions"]["q1"]["answer"] = "yes, the v2 schema"
        self.persist()
        self.mission("m-store", stage="implement", awaitingHuman=False)
        report = self.startable()
        self.assertEqual(self.ids(report, "STARTABLE"), ["drive"], report)
        self.assertIn("NEXT: drive m-store", self.cli("next", "--all").stdout)

    def test_mid_wave_reports_the_recorded_wave_position_and_decides_nothing(self):
        """THE MID-WAVE SHAPE. run.sh owns the wave scheduler; this file would be
        a rival to it, so the position is REPORTED in the reason and the startable
        verdict is the same with or without it."""
        self.chunk("store", mission="m-store", stage="implement")
        (self.root / "missions/m-store/waves.json").write_text(json.dumps([
            {"tickets": [{"id": "t1"}, {"id": "t2"}]},
            {"tickets": [{"id": "t3"}]}], indent=2) + "\n")
        self.events("m-store",
                    {"ts": 1700000001, "mission": "m-store", "stage": "implement",
                     "type": "ticket_green", "ticket": "t1"})
        report = self.startable()
        rows = self.section(report, "STARTABLE")
        self.assertEqual(len(rows), 1, report)
        self.assertIn("wave 1/2, 1/3 tickets green", rows[0], report)
        self.assertTrue(rows[0].startswith("drive\t"), rows[0])

    def test_a_paused_mission_is_held_as_a_deliberate_stop(self):
        self.chunk("store", mission="m-store", stage="implement")
        (self.root / "missions/m-store/xo-stop").write_text("")
        self.assertIn("deliberate stop is not a stall",
                      " | ".join(self.section(self.startable(), "NOT STARTABLE")))

    def test_an_open_question_holds_only_its_own_mission(self):
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("solo", mission="m-solo", stage="implement")
        self.question("q1", "m-store")
        report = self.startable()
        self.assertIn("[q1]", " | ".join(self.section(report, "NOT STARTABLE")))
        self.assertEqual([row.split("\t")[2] for row in self.section(report, "STARTABLE")],
                         ["m-solo"], report)

    # =======================================================================
    # STATELESS BY CONSTRUCTION
    # =======================================================================
    def test_a_repeat_call_is_byte_identical_and_writes_nothing(self):
        """Identical on a repeat call with NOTHING carried between them — the
        row's own requirement. No timestamp is printed anywhere, so this holds
        by construction rather than by luck."""
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        before = self.snapshot()
        first = self.startable()
        second = self.startable()
        self.assertEqual(first, second, "two calls on an unchanged board differ")
        self.assertEqual(before, self.snapshot(),
                         "the derivation WROTE to the board it was reading")

    def test_the_board_with_no_declared_graph_is_dependency_free(self):
        """⛔ THE MUST-NOT-FIRE CONTROL. A run with no recorded work order, or
        none that names chunks, has NO declared graph — and scope ORDER is not a
        dependency claim, so nothing may be inferred from it."""
        self.job["workOrder"]["fields"].pop("chunks")
        self.job["scope"] = ["store", "editor"]
        self.job["missions"] = {"store": {"id": "m-store"}, "editor": {"id": "m-editor"}}
        self.mission("m-store", stage="implement")
        self.mission("m-editor", stage="align")
        self.persist()
        report = self.startable()
        self.assertEqual(sorted(row.split("\t")[2] for row
                                in self.section(report, "STARTABLE")),
                         ["m-editor", "m-store"], report)
        self.assertEqual(self.section(report, "NOT STARTABLE"), [], report)
        out = self.cli("next", "--all").stdout
        self.assertIn("drive m-store", out)
        self.assertIn("drive m-editor", out)
        self.assertNotIn("wait-dependency", out)

    def test_an_unreadable_board_makes_next_refuse_rather_than_offer_work(self):
        """FAIL CLOSED. S465's fix round 1 found a hard filter one empty
        environment variable away from nothing; a board this driver cannot read
        is not a board that says to go ahead."""
        self.chunk("store", mission="m-store", stage="implement")
        (self.root / "missions/m-store/state.json").write_text("{ not json\n")
        result = self.cli("next", "--all", expect=None)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertNotIn("NEXT: drive", result.stdout, result.stdout)

    def test_the_verb_itself_answers_through_the_shell_entry_point(self):
        """The helper being right is not the same as the VERB being reachable.
        This drives `lcars-ech startable` the way a seat types it, and also
        proves it refuses an argument rather than quietly ignoring one."""
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        out = self.verb().stdout
        self.assertIn("STARTABLE (1)", out)
        self.assertIn("wait-dependency\teditor\tm-editor", out)
        self.assertIn("Nothing was remembered and nothing was written.", out)
        refused = self.verb("--all", expect=None)
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("takes no arguments", refused.stdout + refused.stderr)
        self.assertIn("startable", self.cli("--help", expect=None).stdout
                      + self.cli("--help", expect=None).stderr)

    def test_the_playbook_names_both_new_plan_kinds(self):
        """A plan kind with no heading prints a `PLAYBOOK:` line naming nothing,
        which is S464's own recorded reason for checking this."""
        rows = dict(line.split("\t", 1) for line in
                    self.cli("playbook").stdout.splitlines() if "\t" in line)
        for kind in ("wait-dependency", "divergence"):
            self.assertIn(kind, rows)
            self.assertTrue(rows[kind].startswith("## "), rows.get(kind))

    # =======================================================================
    # THE S449 CAPSTONE RIG — the only long-horizon evidence this project owns
    # =======================================================================
    def s449(self):
        if not (RIG / "repo/.git/lcars/autopilot.json").is_file():
            self.skipTest(f"the S449 capstone rig is not on disk at {RIG}")
        copy = self.base / "s449"
        shutil.copytree(RIG / "repo", copy)
        return copy / ".git/lcars"

    def test_s449_recorded_board_reports_nothing_startable_with_every_chunk_named(self):
        """The rig's END state. Its own question ledger has q5 open on `m-ghost`
        and q6 open on `m-longtitle-control`, and every other Mission at `done`
        — so the correct answer is that nothing is startable, with a reason for
        each, and no ACCOUNTING RED."""
        root = self.s449()
        report = self.startable(root=root)
        self.assertEqual(self.ids(report, "STARTABLE"), [], report)
        self.assertIn("nothing is startable right now", report)
        held = " | ".join(self.section(report, "NOT STARTABLE"))
        self.assertIn("[q5]", held, report)
        self.assertIn("[q6]", held, report)
        self.assertNotIn("ACCOUNTING RED", report, report)

    def rewind_s449_to_mid_run(self, root):
        """Put the rig's board back into the window `rig.md` describes: `m-core`
        at implement with `m-wing` live at align.

        ⛔ IT REWINDS THE RECORD AS WELL AS THE CLAIM, AND THE FIRST VERSION DID
        NOT. S466's own tester measured the consequence: rewinding ONLY
        `state.json` left `m-core`'s last recorded `stage_done implement` equal
        to its new claim, so the claim/record rule fired and `m-core` was
        DIVERGENT-held too — the headline long-horizon scenario was a TOTAL
        stall (neither Mission offered) that the assertions below could not see,
        because they only ever asked about `m-wing`. A rewind that moves the
        pointer and leaves the log where it was does not reproduce a mid-run
        window; it manufactures a divergence. So the log is truncated to the
        events that had actually been written at that moment — everything
        strictly before the `stage_done implement` that ended that stage.
        """
        path = root / "missions/m-core/events.jsonl"
        kept = []
        for line in path.read_text().splitlines(keepends=True):
            try:
                event = json.loads(line)
            except ValueError:
                kept.append(line)
                continue
            if event.get("type") == "stage_done" and event.get("stage") == "implement":
                break
            kept.append(line)
        path.write_text("".join(kept))
        for mid, stage in (("m-core", "implement"), ("m-wing", "align")):
            state_path = root / "missions" / mid / "state.json"
            state = json.loads(state_path.read_text())
            state["stage"] = stage
            state_path.write_text(json.dumps(state, indent=2) + "\n")

    def test_s449_board_mid_run_holds_m_wing_on_m_core(self):
        """⛔ THE HEADLINE MEASUREMENT, AGAINST A RECORDED 20-HOUR RUN.

        `rig.md` declares `m-wing` with `depends_on: ["m-core"]` and states that
        the ordering was *"enforced by this script's own sequencing, not by a
        product-level scheduler (no such cross-mission gate exists in the code;
        ECH missions are each independently driven)"*. This rewinds that board
        to the window the rig describes — `m-core` still at implement, `m-wing`
        live at align — and asserts the gate now exists in the product.

        ⛔ AND IT ASSERTS THE OTHER HALF, WHICH IS WHY IT WENT BLIND. The first
        version asserted only that `m-wing` was held. It never asked whether
        `m-core` — the chunk the whole scenario is waiting ON — was still
        startable, so a board on which NOTHING was offered passed this test. A
        gate that holds the dependent is only half the claim; the other half is
        that the run advances. Both are asserted here. (The loop's own half of
        this — that a held chunk is not offered while a startable one still is —
        is `test_the_loop_itself_no_longer_offers_a_dependency_held_chunk`, on a
        board this suite builds; the rig is replayed through the derivation
        only, because driving the real `next` at a recorded 20-hour board would
        have it write to that board.)
        """
        root = self.s449()
        self.rewind_s449_to_mid_run(root)
        report = self.startable(root=root)
        held = [row for row in self.section(report, "NOT STARTABLE")
                if row.startswith("wait-dependency\tm-wing")]
        self.assertEqual(len(held), 1, report)
        self.assertIn("chunk m-core's Mission m-core is at implement, not done", held[0])
        self.assertNotIn("m-wing", " ".join(self.section(report, "STARTABLE")), report)
        # THE RUN ADVANCES: m-core is the work this board has to do.
        self.assertEqual(self.section(report, "DIVERGENCE"), [],
                         "the blocking chunk is DIVERGENT-held, so this scenario is a "
                         "total stall and the hold above proves nothing:\n" + report)
        core = [row for row in self.section(report, "STARTABLE")
                if row.split("\t")[2] == "m-core"]
        self.assertEqual(len(core), 1, report)
        self.assertTrue(core[0].startswith("drive\t"), core[0])

    # =======================================================================
    # ABLATION — EVERY CONTROL IS PROVEN ABLE TO FAIL
    # (named `zzz_` so they run last and never leave an ablated copy in play)
    # =======================================================================
    def test_zzz_ablating_the_dependency_veto_turns_the_hold_control_red(self):
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        self.assertIn("wait-dependency", self.ids(self.startable(), "NOT STARTABLE"))

        self.use_product("skills/lcars-eeh/startable.py",
                         "    deps = graph.get(cid)\n    if not deps:\n",
                         "    deps = graph.get(cid)\n    if True:\n")
        report = self.startable()
        self.assertEqual(self.ids(report, "NOT STARTABLE"), [],
                         "ABLATION DID NOT BITE — the dependency hold cannot fail, so "
                         "it proves nothing.\n" + report)
        self.assertEqual(len(self.section(report, "STARTABLE")), 2, report)

    def test_zzz_ablating_the_loop_integration_turns_the_arrival_control_red(self):
        """⛔ THE DELIVERY ITSELF, PROVEN LOAD-BEARING. Remove the hold set from
        `build_plan` and the SAME derivation still composes the right answer
        while the loop goes on offering the held chunk — which is the defect
        wearing a hat, and exactly what S465 paid a tester cycle for."""
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="align")
        self.assertNotIn("drive m-editor", self.cli("next", "--all").stdout)

        self.use_product("skills/lcars-eeh/ech.sh",
                         '      case " $held_ids " in\n        *" $id "*) continue ;;\n      esac\n',
                         "      :\n")
        out = self.cli("next", "--all").stdout
        self.assertIn("drive m-editor", out,
                      "ABLATION DID NOT BITE — the loop's hold set cannot fail, so the "
                      "claim that the answer ARRIVES proves nothing.\n" + out)

    def test_zzz_ablating_the_divergence_rule_turns_its_control_red(self):
        self.chunk("store", mission="m-store", stage="implement")
        self.events("m-store",
                    self.stage_event("m-store", "implement", "stage_start"),
                    self.stage_event("m-store", "implement", "stage_done"))
        self.assertEqual(len(self.section(self.startable(), "DIVERGENCE")), 1)

        self.use_product("skills/lcars-eeh/startable.py",
                         '    if not isinstance(claimed, str) or record["done"] != claimed:\n',
                         "    if True:\n")
        report = self.startable()
        self.assertEqual(self.section(report, "DIVERGENCE"), [],
                         "ABLATION DID NOT BITE — the divergence rule cannot fail\n"
                         + report)
        self.assertIn("drive", self.ids(report, "STARTABLE"), report)

    def test_zzz_ablating_the_in_flight_corroboration_builds_the_stall_it_prevents(self):
        """⛔ THE ANTI-STALL GUARD, PROVEN ABLE TO FAIL. With the live-process
        corroboration gone, a stage that died without writing its end parks its
        Mission permanently — a run that cannot be restarted by anything, which
        is the failure this whole row exists to stop."""
        self.chunk("store", mission="m-store", stage="implement")
        self.events("m-store", self.stage_event("m-store", "implement", "stage_start"))
        self.assertIn("NEXT: drive m-store", self.cli("next", "--all").stdout)

        self.use_product("skills/lcars-eeh/startable.py",
                         "    pid = driver_pid(Path(mission_dir))\n    if pid is None:\n"
                         "        return None\n",
                         "    pid = driver_pid(Path(mission_dir))\n    if False:\n"
                         "        return None\n")
        out = self.cli("next", "--all").stdout
        self.assertNotIn("drive m-store", out,
                         "ABLATION DID NOT BITE — the corroboration cannot fail, so the "
                         "claim that this cannot stall a run proves nothing.\n" + out)

    def test_zzz_ablating_the_verify_exemption_strands_finished_work(self):
        """Remove the `stage in DRIVABLE` guard on the dependency veto and a
        Mission that has already been BUILT disappears from the board."""
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("editor", depends_on=["store"], mission="m-editor", stage="verify")
        self.assertIn("verify-gate", self.ids(self.startable(), "STARTABLE"))

        self.use_product(
            "skills/lcars-eeh/startable.py",
            "                    ((dependency[1] if stage in DRIVABLE else None)\n",
            "                    ((dependency[1] if True else None)\n")
        report = self.startable()
        self.assertNotIn("verify-gate", self.ids(report, "STARTABLE"),
                         "ABLATION DID NOT BITE — the verify exemption cannot fail, so "
                         "the claim that a hold never strands finished work proves "
                         "nothing.\n" + report)
        self.assertIn("wait-dependency", self.ids(report, "NOT STARTABLE"))

    def test_zzz_ablating_the_accounting_guard_hides_a_dropped_chunk(self):
        """The same broken bucket, with the GUARD removed as well: the chunk
        vanishes and nothing says so. Two edits to one copy, so the red in the
        test above cannot be a coincidence of the first edit."""
        self.chunk("store", mission="m-store", stage="implement")
        self.chunk("ghost", mission="m-ghost", stage="done")
        self.use_product(
            "skills/lcars-eeh/startable.py",
            '                finished.append({"chunk": cid, "mission": mid, '
            '"why": "at done"})\n',
            "                pass\n")
        self.assertIn("ACCOUNTING RED", self.startable())

        self.use_product("skills/lcars-eeh/startable.py",
                         '    return sorted(set(answer["scope"]) - seen)\n',
                         "    return []\n")
        report = self.startable()
        self.assertNotIn("ACCOUNTING RED", report,
                         "ABLATION DID NOT BITE — the accounting guard cannot fail, so "
                         "the claim that no chunk is silently dropped proves nothing.\n"
                         + report)
        self.assertNotIn("ghost", report, report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
