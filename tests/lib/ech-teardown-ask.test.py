"""S472 — the run ASKS before it erases what it did.

THE PROOF SURFACE, as the session doc declares it: a rig run to a COMPLETION
CLAIM with planted leftovers — registered workers, UNREGISTERED workers,
worktrees and evidence dirs. It asserts the ask names every one, that nothing is
destroyed before an answer, that "yep" releases all of it, that "gaps" releases
none of it, that AN UNANSWERED ASK DESTROYS NOTHING AND NEVER FIRES ON A
TIMEOUT, and that the request is still findable after the process that raised it
has exited.

⛔ THE MUST-NOT-FIRE CONTROL IS THE ONE THAT MATTERS, AND IT IS THE WHOLE
SESSION. A timeout that reaps is strictly worse than no feature: it is automatic
teardown with a delay. `test_no_timeout_*` moves the recorded clock a hundred
years and asserts the refusal is unchanged and every planted leftover is still
on disk, byte for byte.

⚠ RULE 1 OF THIS ROW: A TEST THAT ASSERTS A SIGNAL WAS COMPOSED INSTEAD OF
DELIVERED IS THE DEFECT WEARING A HAT. S465 wrote findings nothing could read;
S467 measured a stall for nineteen hours and told nobody; S471 composed the
looked-at facts and dropped them at render because its suite drove `--run` twice
and `--mission` zero times. So every arrival assertion here goes through
`self.cli("next")` — THE REAL SHELL VERB a seat and the captain actually type —
and reads the ask out of ITS stdout. `offer_text()` is never called directly to
prove arrival.

⚠ WHO READS IT, PROVEN REACHABLE (rule 2, the class is at ten instances): the
reader is the captain, at `lcars-ech next`, and
`test_the_ask_arrives_in_the_real_next_verb` is the proof that the reader is
reachable. A second reader, `lcars-ech teardown offer`, is proven by
`test_the_ask_survives_the_process_that_raised_it`.

⚠ DO NOT BUILD A STALL (rule 3). This session ADDS AN ASK, so it is the
highest-risk session in the row for one. `test_the_ask_never_parks_the_run`
asserts `next`'s `NEXT:` line is unchanged and that `startable` still offers
work while an ask is pending; `test_the_ask_is_not_a_question` asserts the
question ledger is untouched, because a run-wide question makes
`run_wide_question_exists` print "NOTHING ELSE IS OFFERED" and makes
`stalled-alarms.blocking()` blind the driverless lane. And every command the
refusals print is RUN, exactly as printed.

⚠ GUARDS ARE ABLATED ONE AT A TIME ON A COPY and the `test_zzz_ablating_*`
tests name the identifier each one reddens. A guard whose ablation reddens
nothing is not a guard.

NO PROCESS IS EVER SIGNALLED HERE BY NAME OR PATTERN. Every process this suite
touches was spawned by it with `start_new_session=True`; pid, ppid, pgid and
full argv are established first, and the teardown path is exercised in DRY RUN
except in the one test that proves a release actually reaps, which asserts the
pid it reaped is one of its own.

NO WATCHER POLLS A PATTERN. Nothing here waits on `pgrep`; every wait is on a
pid this suite holds (`Popen.poll`).
"""

from pathlib import Path
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import clock_safety  # noqa: E402  (the guard that proves his real clock was never written)


def setUpModule():
    """⚠ THE CLOCK GUARD, ARMED AT THE MODULE AND AGAIN AT EVERY TEST.

    `guard_real_clocks()` snapshots the real `~/Library/LaunchAgents` and
    `crontab -l` and prints its verdict once, so an OBSERVER reading the output
    can see it rather than having to trust that it ran. Each test additionally
    brackets itself (`assert_clock_untouched`), which narrows a breach to the
    one test that caused it instead of the whole module.

    ⚠ IT IS DETECTIVE, NOT PREVENTIVE, and S469 is why that distinction is
    written down: its implementor wrote 130 real LaunchAgents into the captain's
    home. What PREVENTS a write here is that every clock destination is
    redirected (`LCARS_LAUNCHAGENTS_DIR` / `LCARS_LAUNCHCTL_BIN` /
    `LCARS_CRONTAB_BIN` / `LCARS_CLOCK_SUITE_ACTIVE=1`) and that this suite
    never runs `lcars-ech init`, so it mints no job record and installs no
    clock. `LCARS_ALLOW_REAL_CLOCK_INSTALL` is never set.
    """
    os.environ.pop("LCARS_CLOCK_GUARD_HOME", None)
    clock_safety.guard_real_clocks()


class Rig(unittest.TestCase):
    """One disposable run driven to a COMPLETION CLAIM, with planted leftovers."""

    # --- the rig -------------------------------------------------------------
    def setUp(self):
        scratch = SOURCE / ".test-artifacts"
        scratch.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="s472-", dir=scratch)
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.product = SOURCE
        self.repo = self.base / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", "."], cwd=self.repo,
                       check=True, capture_output=True, text=True, timeout=60)
        self.root = self.repo / ".git/lcars"
        (self.root / "missions").mkdir(parents=True)
        (self.root / "autopilot").mkdir(parents=True)
        self.save("config.json", {"standup": "off", "engine": "copilot",
                                  "testCommand": "true", "numberOne": False})
        self.external = self.base / "external.log"
        self.bin = self.base / "bin"
        self.bin.mkdir()
        for name in ("claude", "copilot", "gh", "crontab", "launchctl"):
            shim = self.bin / name
            shim.write_text('#!/bin/sh\nprintf "%s\\n" "$0 $*" >> "$S472_EXTERNAL"\n'
                            'exit 99\n')
            shim.chmod(0o755)
        notify = self.bin / "notify"
        notify.write_text('#!/bin/sh\nprintf "%s\\n" "notify $*" >> "$S472_EXTERNAL"\n')
        notify.chmod(0o755)
        self.home = self.base / "home"
        self.home.mkdir()
        # ⚠ LCARS_SKILLS_DEST IS A `cp -a`-POPULATED THROWAWAY SCRATCH DIR, never
        # the worktree's own skills/ and never unset. On 2026-12-23 it was
        # pointed at a worktree and replaced all 23 skill directories with
        # self-referencing symlinks; unset, it installs over ~/.claude/skills
        # under his LIVE run. Both the override and its destination are
        # load-bearing, so it is populated here even though nothing in this
        # suite runs install.sh.
        self.skills_dest = self.base / "skills-dest"
        subprocess.run(["cp", "-a", str(SOURCE / "skills"), str(self.skills_dest)],
                       check=True, capture_output=True, text=True, timeout=300)
        # ⚠ CLOCK SAFETY. S469's implementor wrote 130 real LaunchAgents into the
        # captain's home. Every clock tool is redirected into this temp dir and
        # the real ~/Library/LaunchAgents + crontab are snapshotted read-only
        # around the whole suite. LCARS_ALLOW_REAL_CLOCK_INSTALL IS NEVER SET.
        self.agents = self.base / "agents"
        self.agents.mkdir()
        self.clock = clock_safety.real_clocks()
        self.addCleanup(self.assert_clock_untouched)
        self.job = {
            "startedAt": 1700000000, "scope": [], "missions": {}, "drivers": {},
            "delegates": {}, "questions": {}, "pending": {}, "liveChecks": {},
            "report": {"destination": "off", "required": False},
            "workOrder": {"id": "wo-472", "schema": "lcars-work-order-v1",
                          "merge_policy": "wait", "ceiling_policy": "park",
                          "budget": {}, "fields": {"slice": "a notes app",
                                                   "chunks": []}},
        }
        self.spawned = []
        self.addCleanup(self.report_ledger)
        self.addCleanup(self.stop_spawned)
        self.addCleanup(self.assert_no_external_calls)
        self.persist()

    def assert_clock_untouched(self):
        clock_safety.assert_clocks_unchanged(self.clock, clock_safety.real_clocks())

    def assert_no_external_calls(self):
        self.assertFalse(self.external.exists(),
                         "a worker, forge or real-clock binary was called: "
                         + (self.external.read_text() if self.external.exists() else ""))

    def report_ledger(self):
        """THE PROCESS LEDGER, PER TEST — spawned / reaped / leaked, by pid.

        Required of every suite in this row since S465's own suite deleted its
        fixture around a child it had left running.
        """
        leaked = [c.pid for c in self.spawned if c.poll() is None]
        print(f"\n  PROCESS LEDGER {self.id().rsplit('.', 1)[-1]}: "
              f"spawned {[c.pid for c in self.spawned]} / "
              f"reaped {[c.pid for c in self.spawned if c.poll() is not None]} / "
              f"leaked {leaked}")
        self.assertEqual(leaked, [], f"this test leaked pids {leaked}")

    def save(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n")

    def persist(self):
        self.save("autopilot.json", self.job)

    def chunk(self, cid, mission=None, stage="done"):
        self.job["workOrder"]["fields"]["chunks"].append(
            {"id": cid, "title": f"Chunk {cid}", "depends_on": [],
             "source": "the captain's brief", "ui": False, "ui_source": "n/a"})
        if cid not in self.job["scope"]:
            self.job["scope"].append(cid)
        if mission is not None:
            self.job["missions"][cid] = {"id": mission}
            directory = self.root / "missions" / mission
            directory.mkdir(parents=True, exist_ok=True)
            (directory / "state.json").write_text(json.dumps(
                {"id": mission, "title": f"Mission {mission}", "stage": stage},
                indent=2) + "\n")
        self.persist()

    def finished_run(self):
        """THE COMPLETION CLAIM: every milestone in scope at `done`.

        This is literally `build_plan`'s terminal row — `done  -  every
        milestone in scope is done` — i.e. the moment the run believes it hit
        the goal it was given. Nothing here fakes it.
        """
        self.chunk("notes", mission="m-notes", stage="done")
        self.chunk("search", mission="m-search", stage="done")

    # --- the leftovers, planted the way the real ones arrived ---------------
    def spawn_sleeper(self):
        """A real, disposable process IN ITS OWN SESSION whose pid we hold."""
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        self.spawned.append(child)
        return child

    def plant_registered_worker(self, mission="m-notes"):
        """A worker the run RECORDED AT CREATION TIME — the ledger source."""
        child = self.spawn_sleeper()
        self.teardown_py("record", "--kind", "process", "--pid", str(child.pid),
                         "--pgid", str(os.getpgid(child.pid)), "--mission", mission,
                         "--argv", f"python3 -c sleep600 #{child.pid}")
        return child

    def plant_unregistered_worker(self):
        """A worker NOTHING recorded — the structural blind spot, planted.

        MEASURED on the real corpus 2026-12-26 and this is why it is here: 12 of
        the 14 leftover processes in `runway` lived in mission directories that
        had ALREADY BEEN DELETED, so neither the reaper's registry nor a walk of
        the mission tree could see them. An inventory that quietly reports an
        empty process list in this situation is the overclaiming this row exists
        to stop, so the ask must SAY it is blind.
        """
        return self.spawn_sleeper()

    def plant_worktree(self, mission, ticket, source="tree", kb=1):
        wt = self.root / "missions" / mission / "worktrees" / ticket
        wt.mkdir(parents=True, exist_ok=True)
        (wt / "payload.bin").write_bytes(b"x" * (kb * 1024))
        if source == "ledger":
            self.teardown_py("record", "--kind", "worktree", "--path", str(wt),
                             "--mission", mission)
        return wt

    def plant_evidence(self, mission, kb=2):
        evidence = self.root / "autopilot" / "evidence" / mission
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / "shot.png").write_bytes(b"P" * (kb * 1024))
        self.job["liveChecks"].setdefault(mission, {})["evidence"] = str(evidence)
        self.persist()
        return evidence

    def plant_fake_runway(self):
        """A FAKE runway INSIDE THIS RIG'S OWN $HOME. The real one is never read.

        ⚠ IT HAS TO BE UNDER `self.home`, AND THAT IS THE CORRECTION TO THE
        TESTER'S BEHAVIOURAL CLAIM. Its repro planted a fake runway under the
        scratchpad while the rig's `$HOME` pointed elsewhere, so that path was
        never in `FORBIDDEN_PREFIXES` at all and the sleeper it recorded was an
        ORDINARY process being correctly reaped. The structural half of the
        finding — the process loop never consulting the filter — was the real
        proof, and this is the rig that makes it behavioural without going
        anywhere near `~/Projects/runway`.
        """
        fake = self.home / "Projects/runway/missions/m-x/worktrees/t-1"
        fake.mkdir(parents=True, exist_ok=True)
        (fake / "evidence.txt").write_text("the only record of what phase 2 did\n")
        return fake

    def plant_done_line(self, mission, verdicts, clauses=2, actions=3, shots=2):
        """S464's record, exactly as `live-check done` writes it."""
        self.job["liveChecks"].setdefault(mission, {}).update({
            "verdict": "pass" if all(v == "pass" for v in verdicts.values()) else "bugs",
            "doneLine": {"clauses": clauses, "verdicts": verdicts,
                         "unverified": [], "actions": actions,
                         "screenshots": shots,
                         "viewports": ["desktop 1440x900"],
                         "viewportsSource": "the work order",
                         "pictures": True, "failing": [], "blocked": [],
                         "steps": [f"{c}.1 clicked" for c in verdicts]},
        })
        self.persist()

    def stop_spawned(self):
        # BY PID, ONLY EVER BY PID, and only pids this suite itself started.
        for child in reversed(self.spawned):
            if child.poll() is None:
                try:
                    os.killpg(os.getpgid(child.pid), signal.SIGKILL)
                except (OSError, ProcessLookupError):
                    pass
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass

    # --- the product under test ---------------------------------------------
    def use_product(self, relative, find, replace):
        """Copy the product, make ONE edit, and point this test at the copy.

        ⚠ `skills/` ONLY — never `cp -a` of the worktree. `.git` here is a FILE
        pointing at the parent repo, so a copy would share the real index and
        produce false deltas. Nothing under `.git` is copied at all.
        """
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
            S472_EXTERNAL=str(self.external),
            LCARS_ECH_AS="", LCARS_ECH_CALLER="", LCARS_VERSION_CHECK="0",
            LCARS_GH_BIN=str(self.bin / "gh"),
            LCARS_WORKER_BIN=str(self.bin / "copilot"),
            LCARS_COPILOT_BIN=str(self.bin / "copilot"),
            LCARS_CLAUDE_BIN=str(self.bin / "claude"),
            LCARS_CRONTAB_BIN=str(self.bin / "crontab"),
            LCARS_LAUNCHCTL_BIN=str(self.bin / "launchctl"),
            LCARS_LAUNCHAGENTS_DIR=str(self.agents),
            LCARS_CLOCK_SUITE_ACTIVE="1",
            LCARS_SKILLS_DEST=str(self.skills_dest),
            LCARS_OWNER_ENFORCE="0", PYTHONDONTWRITEBYTECODE="1")

    def cli(self, *args, product=None, expect=0):
        """THE REAL VERB, through the real shell entry point."""
        result = subprocess.run(
            ["bash", str((product or self.product) / "skills/lcars-eeh/ech.sh"), *args],
            cwd=self.repo, env=self.env(), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=300)
        if expect is not None:
            self.assertEqual(result.returncode, expect,
                             result.stdout + result.stderr)
        return result

    def teardown_py(self, *args, product=None, expect=0, root=None):
        result = subprocess.run(
            [sys.executable,
             str((product or self.product) / "skills/lcars-eeh/teardown-ask.py"),
             *args, "--root", str(root or self.root)],
            cwd=self.repo, env=self.env(), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=300)
        if expect is not None:
            self.assertEqual(result.returncode, expect,
                             result.stdout + result.stderr)
        return result

    # --- reading the answer ---------------------------------------------------
    def request(self):
        path = self.root / "autopilot/teardown-request.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def world(self):
        """Every planted leftover's existence + bytes, and every spawned pid's
        liveness. THE SNAPSHOT THAT PROVES NOTHING WAS DESTROYED."""
        paths = {}
        for base in ((self.root / "missions"), (self.root / "autopilot/evidence")):
            for found in sorted(base.rglob("*")):
                if found.is_file():
                    paths[str(found)] = found.stat().st_size
        return {"paths": paths,
                "alive": {c.pid: c.poll() is None for c in self.spawned}}

    def assert_nothing_destroyed(self, before, note=""):
        """NOTHING WAS DESTROYED: every file in `before` is still there at the
        same size and every pid that was alive still is.

        ⚠ A SUBSET, NOT AN EQUALITY, AND DELIBERATELY SO. The run carrying on is
        the correct behaviour after "there are still gaps", and a run that
        carries on writes state — so an equality assertion here would fail on
        the very thing this session is trying to allow. The property under test
        is DESTRUCTION, and only destruction."""
        after = self.world()
        gone = {path: size for path, size in before["paths"].items()
                if after["paths"].get(path) != size}
        self.assertEqual(gone, {}, f"{note} THESE WERE DESTROYED: {sorted(gone)}")
        killed = [pid for pid, live in before["alive"].items()
                  if live and not after["alive"].get(pid)]
        self.assertEqual(killed, [], f"{note} THESE PIDS WERE SIGNALLED: {killed}")

    def releasable(self, path, home=None):
        """Ask the PRODUCT ITSELF whether `path` may be removed. Read-only.

        Returns the refusal sentence, or None if it is ALLOWED. The run root is
        the path's own owner so that ONLY the runway filter can refuse it — this
        probe is about that filter and nothing else.
        """
        owner = os.path.dirname(os.path.dirname(os.path.realpath(path)))
        probe = subprocess.run(
            [sys.executable, "-c",
             "import runpy,sys,json;"
             "m=runpy.run_path(sys.argv[1]);"
             "print(json.dumps(m['_path_is_releasable'](sys.argv[2], sys.argv[3])))",
             str(self.product / "skills/lcars-eeh/teardown-ask.py"), str(path),
             owner + "/.git/lcars"],
            env=dict(self.env(), HOME=home or str(self.home)),
            capture_output=True, text=True, timeout=60)
        self.assertEqual(probe.returncode, 0, probe.stdout + probe.stderr)
        return json.loads(probe.stdout)

    def next_screen(self, *extra):
        return self.cli("next", *extra).stdout

    def printed_verbs(self, text):
        """EVERY teardown verb a surface prints, IN BOTH SPELLINGS IT PRINTS THEM.

        ⛔ THIS IS THE WIDENING, AND IT IS THE WHOLE POINT OF THE SECOND ROUND.
        Both circle tests scoped themselves to `r"lcars-ech (teardown [a-z]+)"` and
        were therefore STRUCTURALLY BLIND to the circle that shipped: `gate()`'s
        UNANSWERED refusal printed `` `teardown release` `` WITHOUT the
        `lcars-ech` prefix, so the regex never saw it and the verb that emitted
        the refusal went on naming itself as the way out of it. A harvester that
        only sees one spelling cannot catch the next relocation either, so this
        one sees both and every caller uses it.
        """
        return (set(re.findall(r"lcars-ech (teardown [a-z]+)", text))
                | set(re.findall(r"`(teardown [a-z]+)`", text)))

    def verbs_in_order(self, text):
        """The same verbs, IN THE ORDER THE TEXT NAMES THEM, first mention only.

        ⚠ ORDER IS THE WHOLE PROPERTY. A refusal may legitimately MENTION
        `teardown release` — it is step two of the route — but the FIRST verb it
        names is the one the captain types next, and that one has to advance.
        The shipped circle named `release` first, out of `release`'s own refusal.
        """
        # ⚠ THE TWO SPELLINGS AND ONLY THOSE TWO: `lcars-ech teardown X`, or
        # `teardown X` in backticks. A looser pattern reads the refusal's own
        # prose — "this teardown request is UNANSWERED" — as a verb called
        # `teardown request`, and a harvester that invents verbs is no better at
        # catching a circle than one that misses them.
        out = []
        for match in re.finditer(r"lcars-ech\s+(teardown [a-z]+)"
                                 r"|`(teardown [a-z]+)`", text):
            verb = match.group(1) or match.group(2)
            if verb not in out:
                out.append(verb)
        return out

    def next_line(self, screen):
        for line in screen.splitlines():
            if line.startswith("NEXT: "):
                return line
        return ""


class Ask(Rig):
    # =====================================================================
    # 1. A COMPLETION CLAIM IS AN ASK, NOT AN ACTION
    # =====================================================================
    def test_the_ask_arrives_in_the_real_next_verb(self):
        """ARRIVAL, not composition. The run reaches its goal and the ask is in
        `lcars-ech next`'s own stdout — the one screen a seat and the captain
        read for the next move. S471 composed its facts and dropped them at
        render because its suite never drove the real path; this drives it."""
        self.finished_run()
        worker = self.plant_registered_worker()
        self.plant_worktree("m-notes", "t-001", kb=3)
        self.plant_evidence("m-notes")
        self.plant_done_line("m-notes", {"c1": "pass", "c2": "pass"})

        screen = self.next_screen()
        self.assertIn("NEXT: done", self.next_line(screen), screen)
        self.assertIn("TEARDOWN REQUESTED", screen, screen)
        self.assertIn("NOTHING HAS BEEN DESTROYED", screen, screen)
        self.assertIn(f"pid {worker.pid}", screen, screen)
        self.assertIn("t-001", screen, screen)
        self.assertIn("evidence", screen, screen)

    def test_the_ask_carries_the_done_line_record_beside_the_inventory(self):
        """He is answering "is this actually done?" and cannot answer that from a
        process count. S464's per-clause verdicts travel WITH the inventory."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        self.plant_done_line("m-notes", {"c1": "pass", "c2": "fail"})
        self.plant_done_line("m-search", {"c1": "pass"}, clauses=1, shots=1)

        screen = self.next_screen()
        self.assertIn("IS IT ACTUALLY DONE?", screen, screen)
        self.assertIn("c2: fail", screen, screen)
        self.assertIn("desktop 1440x900", screen, screen)
        self.assertRegex(screen, r"m-notes: verdict bugs — 1/2 clause\(s\) pass", screen)
        self.assertRegex(screen, r"m-search: verdict pass — 1/1 clause\(s\) pass", screen)

    def test_a_mission_with_no_done_line_record_is_a_red_in_the_ask(self):
        """AN ABSENCE OF EVIDENCE IS A RED, NOT A PASS. A run whose evidence dir
        exists but whose done-line record does not must say nobody looked —
        otherwise the ask is the unreliable progress bar in a new costume."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        self.plant_evidence("m-notes")          # evidence dir, NO done-line record
        screen = self.next_screen()
        self.assertIn("NO DONE-LINE RECORD", screen, screen)
        self.assertIn("RED, not a pass", screen, screen)

    def test_the_inventory_names_every_planted_leftover_by_identifier(self):
        """Processes BY PID, worktrees BY PATH, evidence dirs WITH THEIR SIZE —
        never a count. Reported by identifier, as this row requires."""
        self.finished_run()
        worker = self.plant_registered_worker()
        wt_a = self.plant_worktree("m-notes", "t-001", kb=4)
        wt_b = self.plant_worktree("m-search", "t-002", source="ledger", kb=5)
        evidence = self.plant_evidence("m-notes", kb=6)

        inv = json.loads(self.teardown_py("inventory", "--json").stdout)
        self.assertIn(worker.pid, [p["pid"] for p in inv["processes"]])
        paths = [w["path"] for w in inv["worktrees"]]
        self.assertIn(str(wt_a), paths)
        self.assertIn(str(wt_b), paths)
        self.assertIn(str(evidence), [e["path"] for e in inv["evidence"]])
        sizes = {w["path"]: w["sizeKb"] for w in inv["worktrees"]}
        self.assertGreaterEqual(sizes[str(wt_a)], 4)
        self.assertGreaterEqual(sizes[str(wt_b)], 5)

    def test_the_inventory_says_which_source_found_each_entry(self):
        """THREE sources, and each entry names its own. The ledger is the only
        one that outlives a deleted mission directory, so a reader must be able
        to tell a ledger row from a tree row without guessing."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-tree")
        self.plant_worktree("m-search", "t-ledger", source="ledger")
        self.plant_evidence("m-notes")
        inv = json.loads(self.teardown_py("inventory", "--json").stdout)
        by_ticket = {Path(w["path"]).name: w["source"] for w in inv["worktrees"]}
        self.assertEqual(by_ticket["t-tree"], "tree")
        self.assertEqual(by_ticket["t-ledger"], "ledger")
        self.assertEqual([e["source"] for e in inv["evidence"]], ["run-record"])

    def test_the_ledger_sees_a_worktree_whose_mission_directory_is_gone(self):
        """⛔ THE MEASUREMENT THAT CORRECTS THE BRIEF, AS A TEST.

        Measured on the captain's own corpus 2026-12-26: 12 of the 14 leftover
        `runway` processes lived under
        `missions/lcars-20261219-018-6a71/worktrees/t-002` and
        `missions/lcars-20261219-021-6a71/worktrees/t-001`, AND BOTH MISSION
        DIRECTORIES NO LONGER EXIST; the 7 leftover worktrees belonged to a
        third mission entirely. The process set and the worktree set are
        DISJOINT, so the session doc's fallback — "walk the mission tree" — is
        blind to exactly the half the reaper is blind to. Only what the run
        recorded at creation time survives. This replays that shape."""
        self.finished_run()
        wt = self.plant_worktree("m-search", "t-001", source="ledger", kb=3)
        worker = self.plant_registered_worker(mission="m-search")
        # The mission directory is deleted, exactly as his was.
        shutil.rmtree(self.root / "missions/m-search")
        self.assertFalse(wt.exists())

        inv = json.loads(self.teardown_py("inventory", "--json").stdout)
        self.assertIn(str(wt), [w["path"] for w in inv["worktrees"]],
                      "the ledger lost a worktree when its mission dir was deleted — "
                      "then nothing in this inventory can see the real leftovers")
        self.assertIn(worker.pid, [p["pid"] for p in inv["processes"]],
                      "the ledger lost a PROCESS when its mission dir was deleted — "
                      "that is 12 of the 14 real leftovers, invisible")

    def test_an_unregistered_worker_is_named_as_a_blind_spot_not_hidden(self):
        """A worker nothing recorded cannot be in the inventory — that is the
        structural hole. So the ask SAYS SO, in the text he reads, rather than
        presenting an empty process list as a clean bill of health."""
        self.finished_run()
        stray = self.plant_unregistered_worker()
        self.plant_worktree("m-notes", "t-001")
        screen = self.next_screen()
        self.assertIn("BLIND SPOT", screen, screen)
        self.assertIn("NOTHING WAS RECORDED", screen, screen)
        self.assertIn("is NOT evidence that nothing is running", screen, screen)
        self.assertNotIn(f"pid {stray.pid}", screen,
                         "an unrecorded process must not appear as though it were "
                         "accounted for")

    def test_one_directory_spelled_two_ways_is_counted_once(self):
        """⛔ THE INVENTORY MISCOUNTED AND MISATTRIBUTED AT THE SAME TIME.

        `seen_paths` deduped on the RAW STRING, so `/a/b` and `/a/b/` were
        different keys: ONE directory appeared TWICE, ATTRIBUTED TO TWO DIFFERENT
        SOURCES AT ONCE, and the ask told him `2 worktree(s) [20 KB]` for a
        single 10 KB directory. A deduper that misses a trailing slash — the
        commonest spelling difference there is in a recorded path — is a
        miscount presented to him as an inventory.
        """
        self.finished_run()
        worktree = self.plant_worktree("m-notes", "t-001", source="tree", kb=10)
        self.teardown_py("record", "--kind", "worktree", "--path", str(worktree) + "/",
                         "--mission", "m-notes")
        self.job["liveChecks"].setdefault("m-notes", {})["worktree"] = str(worktree)
        self.persist()
        inventory = json.loads(self.teardown_py("inventory", "--json").stdout)
        same = [w for w in inventory["worktrees"]
                if os.path.realpath(w["path"]) == os.path.realpath(str(worktree))]
        self.assertEqual(len(same), 1,
                         "one directory is listed more than once, under more than "
                         f"one source: {same}")
        self.assertEqual(sum(w["sizeKb"] for w in inventory["worktrees"]),
                         same[0]["sizeKb"],
                         "the WOULD DESTROY byte total double-counts one directory")
        self.assertIn("WOULD DESTROY: 0 process(es), 1 worktree(s)",
                      self.next_screen())

    def test_a_pid_recorded_three_times_is_one_process_signalled_once(self):
        """⛔ PROCESSES WERE NOT DEDUPED AT ALL. `seen_paths` deduped paths and
        nothing deduped pids, so three `record` calls for one pid — a retry loop
        — made the ask say "3 process(es)" for ONE process and made `release`
        signal the same group THREE TIMES, the second and third coming back
        `Operation not permitted` in the record of what it did."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        child = self.spawn_sleeper()
        for _ in range(3):
            self.teardown_py("record", "--kind", "process", "--pid", str(child.pid),
                             "--pgid", str(os.getpgid(child.pid)),
                             "--mission", "m-notes", "--argv", "a retried spawn")
        inventory = json.loads(self.teardown_py("inventory", "--json").stdout)
        pids = [p["pid"] for p in inventory["processes"]]
        self.assertEqual(pids, [child.pid],
                         f"one process is listed {len(pids)} times: {pids}")
        self.assertIn("duplicate process row", "\n".join(inventory["blind"]),
                      "the collapsed duplicates are not named as a blind spot: "
                      + json.dumps(inventory["blind"]))
        screen = self.next_screen()
        self.assertIn("WOULD DESTROY: 1 process(es)", screen, screen)
        self.cli("teardown", "approve")
        out = self.cli("teardown", "release").stdout
        self.assertEqual(out.count(f"process {child.pid}:"), 1,
                         f"the same process group was signalled more than once:\n{out}")
        self.assertNotIn("Operation not permitted", out, out)
        child.wait(timeout=30)

    def test_an_unrecognised_ledger_kind_is_named_blind_not_filed_as_evidence(self):
        """⛔ IT GUESSED, AND IT GUESSED WRONG, SILENTLY.
        `(worktrees if kind == "worktree" else evidence)` filed ANY unrecognised
        kind as EVIDENCE and showed it to him as an evidence directory. `record()`
        validates kind, but the inventory re-reads the ledger FROM DISK, where
        nothing had validated it, and nothing appeared under `blind`."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        stray = self.root / "autopilot/evidence/x"
        stray.mkdir(parents=True)
        (stray / "f").write_bytes(b"q" * 1024)
        with open(self.root / "autopilot/teardown-ledger.jsonl", "a") as handle:
            handle.write(json.dumps({"kind": "banana", "path": str(stray),
                                     "mission": "m-x",
                                     "recordedAt": "2026-12-26T00:00:00Z"}) + "\n")
        inventory = json.loads(self.teardown_py("inventory", "--json").stdout)
        for bucket in ("worktrees", "evidence"):
            self.assertEqual([e for e in inventory[bucket] if str(stray) in e["path"]],
                             [], f"a row of kind 'banana' was filed under {bucket}")
        self.assertIn("UNRECOGNISED kind", "\n".join(inventory["blind"]),
                      json.dumps(inventory["blind"]))
        self.assertIn("banana", "\n".join(inventory["blind"]))

    def test_an_evidence_entry_that_is_a_file_is_not_called_a_directory(self):
        """There was no `is_dir()` check anywhere, so ANY file became an
        "evidence dir" in the sentence he reads — and the real fixture shape in
        two shipped suites is `liveChecks.<m>.evidence = "/dev/null"`, which
        EXISTS."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        a_file = self.root / "autopilot/evidence/not-a-dir.png"
        a_file.parent.mkdir(parents=True, exist_ok=True)
        a_file.write_bytes(b"P" * 2048)
        self.job["liveChecks"].setdefault("m-notes", {})["evidence"] = str(a_file)
        self.persist()
        inventory = json.loads(self.teardown_py("inventory", "--json").stdout)
        entry = [e for e in inventory["evidence"] if e["path"] == str(a_file)][0]
        self.assertFalse(entry["isDir"], entry)
        screen = self.next_screen()
        self.assertIn("evidence FILE(s)", screen, screen)
        self.assertIn("NOT A DIRECTORY", screen, screen)

    def test_a_ledger_with_no_process_row_still_says_no_process_was_recorded(self):
        """⛔ AN EMPTY LIST PRESENTED AS A CLEAN BILL OF HEALTH IS THIS ROW'S
        EXACT SUBJECT. The notice fired on `if not ledger_any` — the mere
        EXISTENCE of the ledger file — so a run that recorded WORKTREES but no
        processes had a ledger, suppressed the notice, showed an empty process
        list, and said nothing at all about being blind to every worker."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001", source="ledger", kb=3)
        stray = self.plant_unregistered_worker()
        self.assertTrue((self.root / "autopilot/teardown-ledger.jsonl").exists())
        inventory = json.loads(self.teardown_py("inventory", "--json").stdout)
        self.assertEqual(inventory["processes"], [])
        self.assertIn("NOTHING WAS RECORDED ABOUT ANY PROCESS", "\n".join(inventory["blind"]),
                      "an empty process list was presented with no warning at all: "
                      + json.dumps(inventory["blind"]))
        self.assertIn("NOTHING WAS RECORDED ABOUT ANY PROCESS", self.next_screen())
        self.assertIsNone(stray.poll())

    def test_the_inventory_states_the_reaper_contributed_nothing(self):
        """MEASURED, NOT GUESSED (rule 5). `missions/*/.workers` is absent across
        all 127 runway mission dirs and `worker-reaper.py` is not in the
        installed tree at all, so the inventory says plainly that the reaper
        contributed nothing and why — triggered by an EXITING READER, never by a
        mission completing."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        screen = self.teardown_py("inventory").stdout
        self.assertIn("missions/*/.workers", screen, screen)
        self.assertIn("EXITING READER", screen, screen)

    # =====================================================================
    # 2. NOTHING IS DESTROYED BEFORE THE ANSWER
    # =====================================================================
    def test_raising_the_ask_destroys_nothing(self):
        """Not reduced, not partially reaped, not "cleaned the obviously safe
        ones first". Byte-for-byte identical, and every pid still alive."""
        self.finished_run()
        self.plant_registered_worker()
        self.plant_worktree("m-notes", "t-001", kb=3)
        self.plant_worktree("m-search", "t-002", source="ledger", kb=4)
        self.plant_evidence("m-notes")
        before = self.world()

        self.next_screen()
        self.next_screen()                      # and again: still an ask, not an act
        self.teardown_py("inventory")
        self.teardown_py("offer")

        self.assert_nothing_destroyed(
            before, "something was destroyed before the captain answered.")
        self.assertTrue(self.request().get("inventory"))
        self.assertIsNone(self.request().get("answer"))

    def test_release_refuses_an_unanswered_ask_and_destroys_nothing(self):
        """The destructive verb, run deliberately against an UNANSWERED ask."""
        self.finished_run()
        self.plant_registered_worker()
        self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        before = self.world()

        result = self.teardown_py("release", expect=1)
        self.assertIn("UNANSWERED", result.stderr, result.stderr)
        self.assertIn("NOTHING WAS", result.stderr, result.stderr)
        self.assertIn("never becomes a release by waiting", result.stderr, result.stderr)
        self.assert_nothing_destroyed(before)

    # =====================================================================
    # 3. ⛔ THE MUST-NOT-FIRE CONTROL: NO TIMEOUT, EVER
    # =====================================================================
    def test_no_timeout_fires_a_teardown_however_old_the_ask_is(self):
        """⛔ THE ONE THAT MATTERS. A timeout that reaps is strictly worse than
        no feature: it is automatic teardown with a delay. Three unattended
        nights died at a dialog nobody was awake to answer, most recently 4h15m
        on 2026-10-03.

        The recorded clock is moved to 1926 — a HUNDRED YEARS stale, far past any
        deadline a careless implementation could carry — and the refusal must be
        BYTE-IDENTICAL and the world untouched."""
        self.finished_run()
        worker = self.plant_registered_worker()
        self.plant_worktree("m-notes", "t-001", kb=3)
        self.plant_evidence("m-notes")
        self.next_screen()
        fresh = self.teardown_py("release", expect=1).stderr
        before = self.world()

        ask = self.request()
        ask["raisedAt"] = "1926-01-01T00:00:00Z"
        for row in ask["inventory"]["processes"]:
            row["recordedAt"] = "1926-01-01T00:00:00Z"
        (self.root / "autopilot/teardown-request.json").write_text(
            json.dumps(ask, indent=2) + "\n")

        stale = self.teardown_py("release", expect=1).stderr
        self.assertEqual(fresh, stale,
                         "the refusal CHANGED with age — something in the release "
                         "path reads a clock, and a clock in this path is automatic "
                         "teardown with a delay")
        self.assert_nothing_destroyed(
            before, "A HUNDRED-YEAR-OLD UNANSWERED ASK DESTROYED SOMETHING.")
        self.assertTrue(self.world()["alive"][worker.pid])
        # And `next` still only OFFERS it — it never acts on the old ask either.
        screen = self.next_screen()
        self.assertIn("TEARDOWN REQUESTED", screen, screen)
        self.assert_nothing_destroyed(before)

    def test_no_clock_reads_the_release_decision(self):
        """The STRUCTURAL half of the proof above. A behavioural test can only
        disprove the deadlines it thought to try; this reads the decision
        itself. `gate()` is the one function that decides whether anything is
        destroyed, and no clock may appear in it.

        ⚠ THIS TEST FOUND A REAL PROBLEM AND IS THE REASON `gate()` EXISTS. The
        first version of the product inlined the decision in `release()`, whose
        closing lines legitimately stamp a record of what it did — so the proof
        could not distinguish "no clock decides" from "a clock is mentioned
        somewhere nearby". The gate was split out to make the claim checkable."""
        text = (SOURCE / "skills/lcars-eeh/teardown-ask.py").read_text()
        self.assertIn("\ndef gate(ask):", text,
                      "the decision is not in a function a reader can audit")
        body = text.split("\ndef gate(ask):", 1)[1].split("\ndef ", 1)[0]
        # ⚠ STRIP THE PROSE BEFORE SCANNING THE CODE. The refusal text itself
        # says "it does not expire", and the first version of this test read its
        # own product's promise as a violation of that promise. The words a
        # refusal uses are not inputs to a decision; what executes is.
        code = re.sub(r'"[^"]*"|\'[^\']*\'', '""',
                      body.split('"""', 2)[-1])
        for forbidden in ("stamp(", "time(", "timeout", "expire", "deadline",
                          "elapsed", "datetime", "sleep", "raisedAt", "age"):
            self.assertNotIn(
                forbidden, code,
                f"gate() reads `{forbidden}` — a clock in the release decision IS "
                "automatic teardown with a delay")
        # And `release()` reaches its decision ONLY through that gate.
        after = text.split("\ndef release(root", 1)[1].split("\ndef ", 1)[0]
        self.assertIn("gate(ask)", after, after)

    def test_the_ask_never_blocks_and_never_reads_stdin(self):
        """A teardown request that halts the run while waiting is the modal
        dialog wearing a useful hat. Driven with stdin CLOSED, and `next`
        returns with the run's own exit code."""
        self.finished_run()
        self.plant_registered_worker()
        self.plant_worktree("m-notes", "t-001")
        result = self.cli("next")               # stdin=DEVNULL in self.cli
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("TEARDOWN REQUESTED", result.stdout)

    # =====================================================================
    # 4. IT MUST SURVIVE THE RUN THAT RAISED IT
    # =====================================================================
    def test_the_ask_survives_the_process_that_raised_it(self):
        """The 2026-12-25 leftovers outlived their parents by SIX DAYS, every one
        reparented to init. So the ask is a RECORD ON DISK the next verb finds:
        the process that raised it has fully exited before anything reads it,
        and the reader is a different process entirely."""
        self.finished_run()
        worker = self.plant_registered_worker()
        self.plant_worktree("m-notes", "t-001", kb=3)
        raiser = self.cli("next")
        self.assertEqual(raiser.returncode, 0)   # the raising process has EXITED

        found = self.teardown_py("offer").stdout
        self.assertIn("TEARDOWN REQUESTED", found, found)
        self.assertIn(f"pid {worker.pid}", found, found)
        later = self.next_screen()
        self.assertIn("TEARDOWN REQUESTED", later, later)

    def test_a_second_next_does_not_mint_a_second_ask(self):
        """One pending ask, however many verbs run. A request that re-raises per
        invocation is row 62's seventeen-times gate: approval fatigue by
        construction."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()
        first = self.request()["raisedAt"]
        for _ in range(3):
            self.next_screen()
        self.assertEqual(self.request()["raisedAt"], first)
        self.assertEqual(self.request().get("priorAnswers"), [])

    # =====================================================================
    # 5. DO NOT BUILD A STALL — the highest-risk property of this session
    # =====================================================================
    def test_the_ask_never_parks_the_run(self):
        """⚠ FIVE STALLS HAVE BEEN BUILT IN THIS ROW AND THIS SESSION ADDS AN
        ASK. A pending ask must not change the `NEXT:` line, must not stop
        `startable` offering work, and must not turn `next` into a stop."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()                      # ask now pending
        self.assertIsNone(self.request().get("answer"))

        # Work appears again while the ask is open: the run must advance.
        self.chunk("export", mission="m-export", stage="implement")
        screen = self.next_screen()
        self.assertIn("NEXT: drive m-export", self.next_line(screen), screen)
        self.assertNotIn("NOTHING ELSE IS OFFERED", screen, screen)
        startable = self.cli("startable").stdout
        self.assertIn("m-export", startable, startable)

    def test_the_ask_is_not_a_question(self):
        """A run-wide question (`mission: "-"`) makes `run_wide_question_exists`
        print "NOTHING ELSE IS OFFERED" and makes `stalled-alarms.blocking()`
        blind the per-Mission driverless lane for the rest of the run — S467
        parked a whole run exactly that way, and only the captain can answer a
        teardown ask. So the question ledger must be UNTOUCHED."""
        self.finished_run()
        self.plant_registered_worker()
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()
        job = json.loads((self.root / "autopilot.json").read_text())
        self.assertEqual(job.get("questions") or {}, {},
                         "the teardown ask was filed as a QUESTION — that parks the "
                         "whole run for as long as the captain is asleep")
        self.assertEqual(job.get("pending") or {}, {})

    def test_every_command_the_ask_prints_actually_runs(self):
        """⚠ RUN EVERY COMMAND YOU PRINT, EXACTLY AS PRINTED. S469's fix round
        found a trailing full stop being read as part of a path. A refusal whose
        way-out is unreachable IS a stall."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        screen = self.next_screen()
        printed = sorted(self.printed_verbs(screen))
        self.assertTrue(printed, screen)
        self.assertIn("teardown approve", printed)
        self.assertIn("teardown release", printed)
        self.assertIn("teardown gaps", printed)
        for command in sorted(set(printed)):
            result = self.cli(*command.split(), expect=None)
            self.assertNotIn("use offer | inventory", result.stderr,
                             f"`lcars-ech {command}` — printed in the ask — is not a "
                             f"verb this CLI accepts.\n{result.stderr}")
            self.assertNotIn("unknown", result.stderr.lower(), result.stderr)

    def test_the_way_out_actually_advances_and_is_not_a_circle(self):
        """⛔ A REFUSAL WHOSE WAY-OUT IS FALSE OR UNREACHABLE IS A STALL, AND
        THIS TEST CAUGHT ONE IN THIS SESSION'S OWN TEXT.

        The ask's first version answered "yep, go for it" with
        `lcars-ech teardown release` — but `release` REFUSES an unanswered ask,
        and its refusal says to answer it, so the captain typing exactly what he
        was told was sent in a circle. `test_every_command_the_ask_prints_
        actually_runs` could not see it: the verb existed, it simply did not
        advance. So this walks the printed route IN ORDER and asserts the state
        MOVED at each step — which is the only version of that check that would
        have caught it."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001", kb=3)
        screen = self.next_screen()
        route = re.findall(r"lcars-ech (teardown (?:approve|release))", screen)
        self.assertEqual(route, ["teardown approve", "teardown release"],
                         "the ask does not print the two steps in the order they "
                         f"must be run.\n{screen}")
        # ⚠ AND THE UNPREFIXED SPELLING TOO. This assertion is here because the
        # version above missed a real circle: the refusal printed its verbs
        # WITHOUT the `lcars-ech` prefix and the regex above cannot see those.
        self.assertIn("teardown approve", self.printed_verbs(screen), screen)

        first = self.cli(*route[0].split())
        self.assertEqual((self.request().get("answer") or {}).get("answer"), "release",
                         "step 1 of the printed way-out did not record the answer — "
                         f"the route is a circle.\n{first.stdout}{first.stderr}")
        second = self.cli(*route[1].split())
        self.assertIn("TEARDOWN RELEASED", second.stdout,
                      "step 2 of the printed way-out did not act on the recorded "
                      f"answer.\n{second.stdout}{second.stderr}")

    def test_no_refusal_names_a_verb_that_does_not_advance(self):
        """⛔ THE CIRCLE DID NOT CLOSE IN ROUND 1 — IT MOVED ONE SURFACE OVER.

        `gate()`'s UNANSWERED refusal said *"answer it with `teardown release` or
        `teardown gaps`"* — and `teardown release` IS THE VERB THAT EMITTED IT.
        Reproduced through the real CLI 2026-12-26: byte-identical refusal, rc=1,
        `answer` still None. A refusal whose way-out is false is a stall by this
        row's own definition, and this is the second time this session built one.

        ⚠ AND BOTH EXISTING CIRCLE TESTS WERE BLIND TO IT, which is the finding
        that matters more than the typo: they scoped their regex to
        `lcars-ech (teardown [a-z]+)` and the refusal prints its verbs
        UNPREFIXED.
        So this harvests EVERY teardown verb EVERY refusal surface prints, in
        BOTH spellings, and asserts each one MOVES THE STATE — never that it
        merely exists.
        """
        self.finished_run()
        self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()

        refusal = self.cli("teardown", "release", expect=1).stderr
        named = self.verbs_in_order(refusal)
        self.assertTrue(named, refusal)

        # 1. IT DOES NOT NAME THE VERB THAT PRINTED IT.
        self.assertEqual(named[0], "teardown approve",
                         "the UNANSWERED refusal names "
                         f"`{named[0]}` first. `teardown release` IS the verb that "
                         f"printed it — naming it first is the circle.\n{refusal}")
        self.assertNotIn("teardown release", named,
                         "the UNANSWERED refusal names `teardown release`, which is "
                         "the verb that printed it and which refuses again from "
                         f"this state.\n{refusal}")

        # 2. AND EVERY VERB IT NAMES ACTUALLY MOVES THE STATE, each judged from
        #    the SAME state so one answer does not mask the next.
        snapshot = json.dumps(self.request(), sort_keys=True)
        for verb in named:
            result = self.cli(*verb.split(), expect=None)
            self.assertNotEqual(
                snapshot, json.dumps(self.request(), sort_keys=True),
                f"the UNANSWERED refusal names `{verb}` as a way to answer it, but "
                f"running it moved nothing (rc={result.returncode}). THAT IS THE "
                f"CIRCLE.\n{refusal}\n{result.stdout}{result.stderr}")
            (self.root / "autopilot/teardown-request.json").write_text(
                snapshot + "\n")
        self.assertNotEqual(
            self.cli("teardown", "approve").stdout, "",
            "the refusal's way-out says nothing back")
        (self.root / "autopilot/teardown-request.json").write_text(snapshot + "\n")

        # 3. EVERY VERB EVERY REFUSAL NAMES IS A VERB THIS CLI ACCEPTS, in both
        #    spellings — the check that was scoped to the prefixed one only.
        for text in (refusal, self.cli("teardown", "repair", expect=1).stderr):
            for verb in sorted(self.printed_verbs(text)):
                result = self.cli(*verb.split(), expect=None)
                self.assertNotIn("use offer | inventory", result.stderr,
                                 f"a refusal names `lcars-ech {verb}`, which this "
                                 f"CLI does not accept.\n{text}\n{result.stderr}")

    def test_a_healthy_run_prints_no_teardown_line_at_all(self):
        """⛔ THE OTHER MUST-NOT-FIRE CONTROL. A run that has NOT reached its goal
        must print output with nothing of this session in it; several suites
        assert `next`'s screen verbatim and the wording is the contract."""
        self.chunk("notes", mission="m-notes", stage="implement")
        screen = self.next_screen()
        self.assertIn("NEXT: drive m-notes", self.next_line(screen), screen)
        self.assertNotIn("TEARDOWN", screen, screen)
        self.assertFalse((self.root / "autopilot/teardown-request.json").exists())
        self.assertEqual(self.teardown_py("offer").stdout, "",
                         "`offer` spoke on a run with no request — that is a new line "
                         "on every healthy screen in the product")

    # =====================================================================
    # 6. BOTH ANSWERS, AND "GAPS" IS FIRST-CLASS
    # =====================================================================
    def test_gaps_releases_nothing_and_resumes_the_run_intact(self):
        """"There are still gaps" is a FIRST-CLASS ANSWER. Everything stays, and
        the run carries on."""
        self.finished_run()
        worker = self.plant_registered_worker()
        self.plant_worktree("m-notes", "t-001", kb=3)
        self.plant_worktree("m-search", "t-002", source="ledger", kb=4)
        self.plant_evidence("m-notes")
        self.next_screen()
        before = self.world()

        answered = self.cli("teardown", "gaps")
        self.assertIn("NOTHING WAS DESTROYED", answered.stdout, answered.stdout)
        self.assert_nothing_destroyed(before, "`gaps` destroyed something.")
        self.assertTrue(self.world()["alive"][worker.pid])

        refused = self.teardown_py("release", expect=1)
        self.assertIn("STILL GAPS", refused.stderr, refused.stderr)
        self.assert_nothing_destroyed(before, "`release` after `gaps` destroyed something.")

        # The run resumes, with the evidence intact.
        self.chunk("export", mission="m-export", stage="implement")
        screen = self.next_screen()
        self.assertIn("NEXT: drive m-export", self.next_line(screen), screen)
        self.assert_nothing_destroyed(
            before, "resuming the run after `gaps` destroyed something.")

    def test_gaps_is_re_offered_not_re_asked_immediately(self):
        """Teardown is RE-OFFERED, not re-asked immediately. Until what would be
        destroyed actually CHANGES, a declined ask stays declined — otherwise it
        is row 62's gate re-raising itself seventeen times."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()
        self.cli("teardown", "gaps")
        for _ in range(3):
            self.assertNotIn("TEARDOWN REQUESTED", self.next_screen())
        self.assertEqual((self.request().get("answer") or {}).get("answer"), "gaps")

        # What would be destroyed changes -> it is offered again, ONCE.
        self.plant_worktree("m-search", "t-009", kb=2)
        screen = self.next_screen()
        self.assertIn("TEARDOWN REQUESTED", screen, screen)
        self.assertIn("t-009", screen, screen)
        self.assertEqual([a["answer"] for a in self.request()["priorAnswers"]], ["gaps"])

    def test_a_run_with_nothing_standing_is_never_asked_at_all(self):
        """NOTHING TO TEAR DOWN IS NOT AN ASK. A completed run that left no
        process, no worktree and no evidence directory has nothing to offer him,
        and an ask whose honest answer is "destroy nothing" is noise on the one
        channel that has to stay worth reading."""
        self.finished_run()                     # done, but nothing was left behind
        screen = self.next_screen()
        self.assertIn("NEXT: done", self.next_line(screen), screen)
        self.assertNotIn("TEARDOWN REQUESTED", screen, screen)
        self.assertFalse((self.root / "autopilot/teardown-request.json").exists())

    def test_a_released_ask_is_not_raised_again_on_the_next_verb(self):
        """After "yep, go for it" has been acted on, `next` must not mint a
        fresh ask every invocation. The same re-raise rule covers BOTH answers:
        until what would be destroyed CHANGES, the ask stays answered."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        self.cli("teardown", "approve")
        self.cli("teardown", "release")
        raised_at = self.request()["raisedAt"]
        for _ in range(3):
            screen = self.next_screen()
            self.assertNotIn("TEARDOWN REQUESTED", screen, screen)
        self.assertEqual(self.request()["raisedAt"], raised_at)
        self.assertEqual((self.request().get("answer") or {}).get("answer"), "release")

    def test_yep_go_for_it_releases_all_of_it(self):
        """The captain's other answer. `approve` RECORDS and destroys nothing;
        `release` then acts, and every planted leftover goes — including a real
        process, reaped BY PGID with the ownership proof re-established, and
        asserted to be one this suite itself spawned."""
        self.finished_run()
        worker = self.plant_registered_worker()
        wt_a = self.plant_worktree("m-notes", "t-001", kb=3)
        wt_b = self.plant_worktree("m-search", "t-002", source="ledger", kb=4)
        evidence = self.plant_evidence("m-notes")
        self.next_screen()
        before = self.world()

        approved = self.cli("teardown", "approve")
        self.assertIn("Nothing has been destroyed YET", approved.stdout, approved.stdout)
        self.assert_nothing_destroyed(
            before, "`approve` destroyed something — the word and the deed must not "
                    "be the same keystroke on this boundary.")

        self.assertEqual(worker.pid, self.spawned[0].pid)   # OURS, by pid
        released = self.cli("teardown", "release")
        self.assertIn("TEARDOWN RELEASED", released.stdout, released.stdout)
        worker.wait(timeout=30)
        self.assertIsNotNone(worker.poll(), released.stdout)
        self.assertFalse(wt_a.exists(), released.stdout)
        self.assertFalse(wt_b.exists(), released.stdout)
        self.assertFalse(evidence.exists(), released.stdout)

    def test_an_answered_ask_cannot_be_answered_a_second_time(self):
        """An answered ask cannot be re-answered, and the refusal says what the
        answer was rather than failing silently.

        ⚠ THIS TEST USED TO BE CALLED `test_release_is_refused_twice_over_after_
        it_has_run` AND IT NEVER RAN `release` — it re-ran `approve`. The
        identifier asserted a property the product did not have, which is this
        row's own central failure in a test's clothing: a green tick over an
        unexercised claim. It is renamed to what it actually proves, and
        `test_a_second_release_is_refused_and_the_first_record_survives` below
        proves the property the old name claimed.
        """
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()
        self.cli("teardown", "approve")
        again = self.cli("teardown", "approve", expect=1)
        self.assertIn("already answered", again.stderr, again.stderr)

    def test_a_second_release_is_refused_and_the_first_record_survives(self):
        """⛔ THE PROPERTY THE OLD NAME CLAIMED, NOW ACTUALLY EXERCISED.

        MEASURED 2026-12-26: a second sequential `teardown release` returned
        rc=0 and printed "TEARDOWN RELEASED" again, because `gate()` never
        consulted `ask["released"]`. It looked harmless — everything was
        `already gone` — but it OVERWROTE the one on-disk record of what
        teardown destroyed with a record saying every item was already gone,
        which is the opposite of what happened. On a row whose subject is
        "teardown destroys the evidence", that record IS the evidence.
        """
        self.finished_run()
        worktree = self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        self.cli("teardown", "approve")
        first = self.cli("teardown", "release")
        self.assertIn("TEARDOWN RELEASED", first.stdout, first.stdout)
        self.assertIn(f"path {worktree}: removed", first.stdout, first.stdout)
        recorded = self.request().get("released") or {}
        self.assertIn(f"path {worktree}: removed", recorded.get("done") or [])

        second = self.cli("teardown", "release", expect=1)
        self.assertNotIn("TEARDOWN RELEASED", second.stdout, second.stdout)
        self.assertIn("ALREADY BEEN RELEASED", second.stderr, second.stderr)
        self.assertEqual(self.request().get("released"), recorded,
                         "the second release OVERWROTE the record of what the first "
                         "one actually destroyed")

    def test_a_dry_run_does_not_block_the_real_release_that_follows(self):
        """⚠ THE CONTROL ON THE GUARD ABOVE. A dry run destroys nothing, so it
        must not be mistaken for a release that already happened — otherwise the
        guard that stops a second release turns `--dry-run` into a one-way door
        and the captain can never act on his own answer."""
        self.finished_run()
        worktree = self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        self.cli("teardown", "approve")
        dry = self.teardown_py("release", "--dry-run")
        self.assertIn("TEARDOWN DRY RUN", dry.stdout, dry.stdout)
        self.assertTrue(worktree.exists(), dry.stdout)
        real = self.cli("teardown", "release")
        self.assertIn("TEARDOWN RELEASED", real.stdout, real.stdout)
        self.assertFalse(worktree.exists(), real.stdout)

    # =====================================================================
    # 7. THE DESTROY BOUNDARY
    # =====================================================================
    def test_the_record_is_proven_durable_before_anything_is_destroyed(self):
        """⛔ IT DESTROYED FIRST AND RECORDED LAST.

        MEASURED 2026-12-26 with `autopilot/` at chmod 555: the worktree WAS
        REMOVED and the process WAS KILLED, and then the `released` audit write
        threw `PermissionError`, the process died on a traceback, and
        `released: None` was left on disk. FOR A ROW WHOSE SUBJECT IS "TEARDOWN
        DESTROYS THE EVIDENCE", A RELEASE THAT DESTROYS AND THEN LOSES THE RECORD
        OF DESTROYING IS THE EXACT FAILURE MODE.

        Now the release proves it can write before it touches anything: it takes
        a lock beside the request and writes its INTENT to destroy, so an
        unwritable run root refuses with everything still standing.
        """
        self.finished_run()
        worker = self.plant_registered_worker()
        worktree = self.plant_worktree("m-notes", "t-001", kb=3)
        evidence = self.plant_evidence("m-notes")
        self.next_screen()
        self.cli("teardown", "approve")
        before = self.world()

        autopilot = self.root / "autopilot"
        os.chmod(autopilot, 0o555)
        self.addCleanup(os.chmod, autopilot, 0o755)
        refused = self.cli("teardown", "release", expect=1)
        os.chmod(autopilot, 0o755)

        self.assertNotIn("Traceback", refused.stderr, refused.stderr)
        self.assertIn("REFUSED:", refused.stderr, refused.stderr)
        self.assertIn("NOTHING WAS DESTROYED", refused.stderr, refused.stderr)
        self.assert_nothing_destroyed(before, "an unwritable run root:")
        self.assertTrue(worktree.exists() and evidence.exists(), refused.stderr)
        self.assertIsNone(worker.poll(),
                          "a process was signalled by a release that could not "
                          f"record what it did.\n{refused.stderr}")

        # AND THE INTENT IS ON DISK BEFORE THE ACT, on a release that can write.
        acted = self.cli("teardown", "release")
        self.assertIn("TEARDOWN RELEASED", acted.stdout, acted.stdout)
        intent = (self.request().get("releasing") or {}).get("intent") or []
        self.assertIn(f"path {worktree}", intent, intent)
        self.assertIn(f"process {worker.pid}", intent, intent)

    def test_concurrent_releases_are_serialised_and_the_record_tells_the_truth(self):
        """⛔ THE ONE RECORD OF WHAT TEARDOWN DESTROYED SAID THE OPPOSITE.

        MEASURED 2026-12-26: three concurrent `teardown release` calls EACH
        printed "TEARDOWN RELEASED", and the surviving last-writer-wins record
        said `already gone` and `Operation not permitted` for a worktree and two
        process groups THIS VERY RUN had removed and killed — wrong on all three
        items. There was no lock of any kind.
        """
        import threading
        self.finished_run()
        first = self.plant_registered_worker()
        second = self.plant_registered_worker()
        worktree = self.plant_worktree("m-notes", "t-001", kb=8)
        self.next_screen()
        self.cli("teardown", "approve")

        results = {}

        def go(index):
            results[index] = self.cli("teardown", "release", expect=None)

        threads = [threading.Thread(target=go, args=(i,)) for i in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=300)

        claimed = [i for i, r in results.items() if "TEARDOWN RELEASED" in r.stdout]
        self.assertEqual(len(claimed), 1,
                         "more than one concurrent release claimed to have acted: "
                         + json.dumps({i: r.stdout for i, r in results.items()}))
        for index, result in results.items():
            if index not in claimed:
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertNotIn("Traceback", result.stderr, result.stderr)

        record = self.request().get("released") or {}
        self.assertIn(f"path {worktree}: removed", record.get("done") or [],
                      f"the record does not say what happened: {record}")
        self.assertFalse(worktree.exists(), record)
        for child in (first, second):
            child.wait(timeout=30)
            self.assertIsNotNone(child.poll(), record)
            self.assertIn(f"process {child.pid}: group ",
                          "\n".join(record.get("done") or []),
                          "the record does not say this process was signalled, and "
                          f"it was: {record}")
        self.assertEqual([line for line in (record.get("refused") or [])
                          if "Operation not permitted" in line], [],
                         "the record blames `Operation not permitted` for a process "
                         f"this run signalled itself: {record}")

    def test_a_malformed_request_is_refused_with_a_sentence_and_stays_visible(self):
        """⛔ A REFUSAL IS A SENTENCE A HUMAN CAN ACT ON, NEVER A TRACEBACK — this
        file's own rule, which this file broke.

        MEASURED 2026-12-26: a top-level `null` or `[1,2,3]`, or an `answer` that
        is a string, a list or an int, made `gate()` and `answer()` die on
        `AttributeError`.

        ⚠ AND THE SILENT HALF WAS WORSE. `pending()` read a truthy non-dict
        `answer` as "already answered", so `offer` PRINTED NOTHING: the ask
        vanished from `next`, no verb cleared or repaired it, the leftover stayed
        standing and the captain was never told. That is this row's recurring
        class, on the boundary where silence leaves the evidence in limbo.
        """
        self.finished_run()
        worktree = self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        path = self.root / "autopilot/teardown-request.json"
        good = path.read_text()

        for label, payload in (("top-level null", "null"),
                               ("top-level list", "[1,2,3]"),
                               ("answer is a string",
                                '{"schema": "lcars-teardown-request-v1", '
                                '"answer": "release"}'),
                               ("answer is a list",
                                '{"schema": "lcars-teardown-request-v1", '
                                '"answer": ["release"]}'),
                               ("answer is an int",
                                '{"schema": "lcars-teardown-request-v1", '
                                '"answer": 7}')):
            path.write_text(payload)
            for verb in ("release", "approve", "gaps"):
                result = self.cli("teardown", verb, expect=1)
                self.assertNotIn("Traceback", result.stderr,
                                 f"{label} + `{verb}`: a refusal came back as a "
                                 f"traceback.\n{result.stderr}")
                self.assertIn("REFUSED:", result.stderr, result.stderr)
                self.assertIn("NOTHING WAS", result.stderr.upper(), result.stderr)
            # IT MUST NOT GO SILENT: the captain has to be told it exists.
            offered = self.cli("teardown", "offer").stdout
            self.assertIn("CANNOT BE READ", offered,
                          f"{label}: the ask VANISHED from `teardown offer` — the "
                          "leftovers stand and nobody is told.")
            self.assertIn("teardown repair", offered, offered)
            self.assertIn("TEARDOWN REQUESTED", self.next_screen(),
                          f"{label}: the ask vanished from `next`")
            self.assertTrue(worktree.exists(), f"{label}: something was destroyed")
        path.write_text(good)

    def test_repair_clears_an_unreadable_ask_and_the_route_out_advances(self):
        """⛔ A REFUSAL WITH NO WAY OUT IS A STALL. "Your request is malformed"
        with no verb that repairs it is exactly that, so the printed route is
        WALKED IN ORDER here and the state must move at every step."""
        self.finished_run()
        worktree = self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        path = self.root / "autopilot/teardown-request.json"
        broken = json.loads(path.read_text())
        broken["answer"] = "release"
        path.write_text(json.dumps(broken, indent=2) + "\n")

        offered = self.cli("teardown", "offer").stdout
        self.assertIn("lcars-ech teardown repair", offered, offered)
        repaired = self.cli("teardown", "repair")
        self.assertIn("REPAIRED", repaired.stdout, repaired.stdout)
        self.assertIsNone(self.request().get("answer"), self.request())
        self.assertTrue(worktree.exists(), "repair destroyed something")
        self.assertIn("UNREADABLE",
                      json.dumps(self.request().get("priorAnswers") or []),
                      "repair discarded the broken answer without keeping it")

        self.assertIn("TEARDOWN REQUESTED", self.next_screen())
        self.cli("teardown", "approve")
        acted = self.cli("teardown", "release")
        self.assertIn("TEARDOWN RELEASED", acted.stdout, acted.stdout)
        self.assertFalse(worktree.exists(), acted.stdout)

    def test_repair_refuses_a_request_that_reads_correctly(self):
        """The control on the verb above: `repair` is not a way to clear an ask
        the captain simply has not answered yet. It touches a request that CANNOT
        BE READ and nothing else."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()
        before = json.dumps(self.request(), sort_keys=True)
        refused = self.cli("teardown", "repair", expect=1)
        self.assertIn("nothing to repair", refused.stderr, refused.stderr)
        self.assertEqual(json.dumps(self.request(), sort_keys=True), before)

    def test_release_refuses_an_empty_path_before_anything_else(self):
        """⚠ S471's implementor destroyed its own fixtures with an EMPTY
        VARIABLE, and this session is ABOUT destruction. The empty case is
        refused FIRST and BY NAME."""
        self.finished_run()
        keep = self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        ask = self.request()
        ask["inventory"]["worktrees"].insert(0, {"path": "", "mission": "m-notes",
                                                 "source": "ledger", "exists": True,
                                                 "sizeKb": 0})
        (self.root / "autopilot/teardown-request.json").write_text(
            json.dumps(ask, indent=2) + "\n")
        self.cli("teardown", "approve")
        out = self.cli("teardown", "release").stdout
        self.assertIn("the recorded path is EMPTY", out, out)
        self.assertFalse(keep.exists(), "the real entries should still have gone")

    def test_release_refuses_a_path_outside_the_run(self):
        """This run did not create it, so it is not this run's to destroy."""
        self.finished_run()
        stranger = self.base / "not-ours"
        stranger.mkdir()
        (stranger / "keep.txt").write_text("keep me\n")
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()
        ask = self.request()
        ask["inventory"]["evidence"].append(
            {"path": str(stranger), "mission": "m-notes", "source": "ledger",
             "exists": True, "sizeKb": 1})
        (self.root / "autopilot/teardown-request.json").write_text(
            json.dumps(ask, indent=2) + "\n")
        self.cli("teardown", "approve")
        out = self.cli("teardown", "release").stdout
        self.assertIn("is not under", out, out)
        self.assertTrue((stranger / "keep.txt").exists(), out)

    def test_release_refuses_the_captains_runway_outright(self):
        """⛔ A HARD FILTER, NOT A HEURISTIC. S465's census proves a sweeper will
        meet `~/Projects/runway`, and this row may never touch it in any
        direction — and the real leftovers it holds are 3.2 GB of the only
        surviving record of what phase 2 did."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()
        ask = self.request()
        forged = str(Path.home() / "Projects/runway/.git/lcars/missions/x/worktrees/y")
        ask["inventory"]["worktrees"].append(
            {"path": forged, "mission": "x", "source": "ledger",
             "exists": True, "sizeKb": 1})
        (self.root / "autopilot/teardown-request.json").write_text(
            json.dumps(ask, indent=2) + "\n")
        self.cli("teardown", "approve")
        out = self.cli("teardown", "release").stdout
        self.assertIn("which this run may never touch", out, out)
        self.assertIn("Projects/runway", out, out)

    def test_the_runway_filter_cannot_be_moved_by_redirecting_home(self):
        """⛔ THE DEFECT THIS SUITE CAUGHT IN ITS OWN PRODUCT, KEPT AS A TEST.

        The filter was computed from `Path.home()`, which reads `$HOME` — so
        every caller that redirects `$HOME` (this suite does; so does any
        sandbox) silently RELOCATED the guard and left the captain's `runway`
        unprotected. A hard filter an environment variable can move is not a
        hard filter. It is resolved from the passwd database now, and the
        REDIRECTED home is kept as an additional prefix so a redirect can only
        ever add protection."""
        text = (SOURCE / "skills/lcars-eeh/teardown-ask.py").read_text()
        self.assertIn("pwd.getpwuid(os.getuid()).pw_dir", text,
                      "the runway filter is back on $HOME and can be relocated")
        import pwd as pwd_module
        real = str(Path(pwd_module.getpwuid(os.getuid()).pw_dir) / "Projects/runway")
        probe = subprocess.run(
            [sys.executable, "-c",
             "import runpy,sys;"
             "m=runpy.run_path(sys.argv[1]);"
             "print('\\n'.join(m['FORBIDDEN_PREFIXES']))",
             str(SOURCE / "skills/lcars-eeh/teardown-ask.py")],
            env=dict(self.env(), HOME=str(self.home)), capture_output=True,
            text=True, timeout=60)
        self.assertIn(real, probe.stdout.splitlines(),
                      "with $HOME redirected the REAL runway is no longer "
                      f"protected:\n{probe.stdout}{probe.stderr}")

    def test_a_process_the_runway_owns_is_refused_and_an_ordinary_one_is_reaped(self):
        """⛔ THE CAPTAIN'S HARDEST STANDING RULE, AND THE FILE CLAIMED IT WITHOUT
        HOLDING IT. He has said twice, unprompted, that nothing may signal any
        process his runway owns. The module docstring said `~/Projects/runway` IS
        REFUSED OUTRIGHT, WHEREVER IT APPEARS — and `release()`'s process loop
        read pid, pgid and lstart and consulted the filter NOWHERE. The recorded
        cwd was carried into the ask, SHOWN TO HIM, and then ignored.

        The census says this is not hypothetical: 12 OF THE 14 real runway
        processes execute out of mission directories. A teardown that reaps a
        worktree correctly and then kills a process inside his live run is the
        worst outcome this feature can produce.

        BOTH WAYS IN ONE RUN: the protected process is named as refused and
        survives, and an ordinary one beside it is still reaped — because a
        filter that refuses everything is not a filter either.
        """
        self.finished_run()
        fake_runway = self.plant_fake_runway()
        protected = self.spawn_sleeper()
        ordinary = self.spawn_sleeper()
        self.teardown_py("record", "--kind", "process", "--pid", str(protected.pid),
                         "--pgid", str(os.getpgid(protected.pid)), "--mission", "m-x",
                         "--path", str(fake_runway), "--argv", "a worker his runway owns")
        self.teardown_py("record", "--kind", "process", "--pid", str(ordinary.pid),
                         "--pgid", str(os.getpgid(ordinary.pid)), "--mission", "m-notes",
                         "--path", str(self.repo / "wt/t-9"), "--argv", "an ordinary worker")
        screen = self.next_screen()

        self.assertIn("WOULD REFUSE AND LEAVE STANDING", screen,
                      "the ask does not tell him a protected process is refused:\n"
                      + screen)
        self.assertIn(f"process pid {protected.pid}", screen, screen)
        self.assertIn("REFUSED, WILL NOT BE SIGNALLED", screen, screen)

        self.cli("teardown", "approve")
        out = self.cli("teardown", "release").stdout
        self.assertIn(f"process {protected.pid}: REFUSED", out, out)
        self.assertIn("may never touch in any direction", out, out)
        self.assertIsNone(protected.poll(),
                          "A PROCESS THE CAPTAIN'S RUNWAY OWNS WAS SIGNALLED. That is "
                          f"the rule he has restated twice.\n{out}")
        self.assertTrue((fake_runway / "evidence.txt").exists(), out)

        ordinary.wait(timeout=30)
        self.assertIsNotNone(ordinary.poll(),
                             "the ordinary process was NOT reaped — a filter that "
                             f"refuses everything is not a filter.\n{out}")

    def test_the_runway_filter_is_not_defeated_by_a_letter_of_case(self):
        """⛔ THE ONE HARD FILTER WAS A LETTER-CASE FROM NOTHING.

        MEASURED 2026-12-26 on this filesystem: `~/Projects/RUNWAY/...`,
        `~/Projects/Runway/...` and `~/PROJECTS/runway/...` were ALLOWED while
        the lowercase spelling was REFUSED — and all four spellings REACH THE
        SAME INODE here. `os.path.realpath` does not canonicalise case on macOS,
        so the comparison has to.

        ⚠ THE HONEST LIMIT, STATED SO NOBODY OVERCLAIMS IT: this is a path-prefix
        filter. A bind-style duplicate path to the same inode is not refusable by
        any filter of this shape, and nothing here claims otherwise.
        """
        fake = self.plant_fake_runway()
        same_inode = []
        for spelling in (str(fake),
                         str(fake).replace("/runway/", "/RUNWAY/"),
                         str(fake).replace("/runway/", "/Runway/"),
                         str(fake).replace("/Projects/", "/PROJECTS/")):
            verdict = self.releasable(spelling)
            self.assertIsNotNone(
                verdict,
                f"{spelling} is ALLOWED while its lowercase twin is REFUSED, and "
                "they are the same directory on this filesystem")
            self.assertIn("may never touch in any direction", verdict)
            try:
                same_inode.append(os.stat(spelling).st_ino)
            except OSError:
                pass
        self.assertEqual(len(set(same_inode)), 1,
                         "this filesystem distinguishes case, so the premise of this "
                         f"test does not hold here: {same_inode}")

    def test_the_runway_filter_resolves_its_prefixes_the_way_it_resolves_a_path(self):
        """⛔ "A REDIRECT CAN ONLY ADD PROTECTION" IS FALSE FOR A SYMLINKED ONE.

        `_path_is_releasable` resolved the CANDIDATE with `realpath` and compared
        it against the prefix AS GIVEN. So under a symlinked `$HOME` the prefix
        named the link and the candidate resolved to the target, and the added
        prefix could never match anything: BOTH spellings of the same fake
        runway were ALLOWED. A prefix that cannot match is not protection, it is
        the appearance of it.
        """
        fake = self.plant_fake_runway()
        link = self.base / "linked-home"
        if not link.exists():
            os.symlink(str(self.home), str(link))
        through_link = str(link / "Projects/runway/missions/m-x/worktrees/t-1")
        for spelling, label in ((str(fake), "the resolved spelling"),
                                (through_link, "the symlink spelling")):
            verdict = self.releasable(spelling, home=str(link))
            self.assertIsNotNone(
                verdict,
                f"{label} of a runway under a SYMLINKED $HOME is ALLOWED — the "
                "added prefix names the link and the candidate resolves to the "
                "target, so it can never match")
            self.assertIn("may never touch in any direction", verdict)

    def test_release_leaves_a_process_that_is_no_longer_ours(self):
        """THE OWNERSHIP PROOF, RE-ESTABLISHED IMMEDIATELY BEFORE SIGNALLING. A
        pid that is alive but whose pgid/start time no longer match the record is
        somebody else's now, and is LEFT — the pid-reuse guard. A reaper that
        kills a live worker is far worse than the orphans."""
        self.finished_run()
        survivor = self.spawn_sleeper()
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()
        ask = self.request()
        ask["inventory"]["processes"].append(
            {"pid": survivor.pid, "pgid": os.getpgid(survivor.pid),
             "lstart": "Thu Jan  1 00:00:00 1970", "argv": "forged record",
             "cwd": "", "mission": "m-notes", "source": "ledger",
             "alive": True, "ownershipProof": True})
        (self.root / "autopilot/teardown-request.json").write_text(
            json.dumps(ask, indent=2) + "\n")
        self.cli("teardown", "approve")
        out = self.cli("teardown", "release").stdout
        self.assertIn(f"process {survivor.pid}: LEFT", out, out)
        self.assertIsNone(survivor.poll(),
                          "a process whose start time does not match the record was "
                          "SIGNALLED — that is the pid-reuse kill this guard exists "
                          "to refuse")

    def test_the_release_path_matches_nothing_by_name_or_pattern(self):
        """NEVER BY NAME AND NEVER BY PATTERN. There is no `pgrep`, no `pkill`
        and no command-text match anywhere in this file; the only thing ever
        signalled is a pgid the ledger recorded itself."""
        text = (SOURCE / "skills/lcars-eeh/teardown-ask.py").read_text()
        body = "\n".join(line for line in text.splitlines()
                         if not line.strip().startswith("#"))
        for forbidden in ("pgrep", "pkill", "killall", "-f "):
            self.assertNotIn(forbidden, body.split('"""', 2)[-1],
                             f"`{forbidden}` appears in the release machinery")

    def test_the_disable_switch_turns_every_release_into_a_dry_run(self):
        self.finished_run()
        keep = self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        self.cli("teardown", "approve")
        result = subprocess.run(
            [sys.executable, str(SOURCE / "skills/lcars-eeh/teardown-ask.py"),
             "release", "--root", str(self.root)],
            cwd=self.repo, env=dict(self.env(), LCARS_TEARDOWN_DISABLE="1"),
            capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("DRY RUN", result.stdout, result.stdout)
        self.assertTrue(keep.exists(), result.stdout)

    # =====================================================================
    # 8. ⚠ AN ABSENT RIG MUST FAIL, NAMING WHAT WAS NOT EXERCISED
    # =====================================================================
    def test_aaa_the_declared_proof_surface_is_actually_present(self):
        """⚠ S467 REPORTED `OK (skipped=7)` WITH ITS WHOLE PROOF SURFACE SKIPPED.
        A suite that greens without exercising the thing it exists to exercise
        is this row's central failure wearing a green tick. Nothing in this file
        skips; this test FAILS, naming the missing piece, if the product or the
        rig is absent."""
        missing = [str(p) for p in
                   (SOURCE / "skills/lcars-eeh/teardown-ask.py",
                    SOURCE / "skills/lcars-eeh/ech.sh") if not p.exists()]
        self.assertEqual(missing, [], f"NOT EXERCISED: {missing} absent")
        self.assertIn("teardown)    cmd_teardown",
                      (SOURCE / "skills/lcars-eeh/ech.sh").read_text(),
                      "NOT EXERCISED: the teardown verb is not wired into ech.sh's "
                      "dispatch, so every `self.cli('teardown', ...)` assertion in "
                      "this file would be proving nothing about the real CLI")
        self.assertIn("teardown_offer_say",
                      (SOURCE / "skills/lcars-eeh/ech.sh").read_text(),
                      "NOT EXERCISED: `next` does not offer the ask, so the ARRIVAL "
                      "assertions in this file are composition tests in disguise")
        probe = self.spawn_sleeper()
        self.assertIsNone(probe.poll(), "NOT EXERCISED: this rig cannot spawn a real "
                                        "process, so no process assertion here means "
                                        "anything")

    # =====================================================================
    # 9. ABLATIONS — one at a time, on a COPY, each naming what it reddens
    # =====================================================================
    def test_zzz_ablating_the_answer_gate_lets_an_unanswered_ask_destroy(self):
        """THE GUARD: `gate()`'s `if verdict == "release"`. Ablated, an
        UNANSWERED ask destroys everything — which is automatic teardown, the
        exact defect this session exists to prevent.
        REDDENS: test_release_refuses_an_unanswered_ask_and_destroys_nothing
             and test_no_timeout_fires_a_teardown_however_old_the_ask_is."""
        self.finished_run()
        keep = self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        self.teardown_py("release", expect=1)
        self.assertTrue(keep.exists())

        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         '    if verdict == "release":\n        return True\n',
                         "    return True\n")
        result = self.teardown_py("release", product=self.product, expect=0)
        self.assertIn("TEARDOWN RELEASED", result.stdout,
                      "ABLATION DID NOT BITE — the answer gate cannot fail, so the "
                      "claim that an unanswered ask destroys nothing proves "
                      "nothing.\n" + result.stdout)
        self.assertFalse(keep.exists(), result.stdout)

    def test_zzz_ablating_the_path_prefix_guard_lets_a_stranger_be_destroyed(self):
        """THE GUARD: `_path_is_releasable`'s owner-prefix check. Ablated, a path
        outside the run is removed.
        REDDENS: test_release_refuses_a_path_outside_the_run."""
        self.finished_run()
        stranger = self.base / "not-ours"
        stranger.mkdir()
        (stranger / "keep.txt").write_text("keep me\n")
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()
        ask = self.request()
        ask["inventory"]["evidence"].append(
            {"path": str(stranger), "mission": "m-notes", "source": "ledger",
             "exists": True, "sizeKb": 1})
        (self.root / "autopilot/teardown-request.json").write_text(
            json.dumps(ask, indent=2) + "\n")
        self.cli("teardown", "approve")

        self.use_product(
            "skills/lcars-eeh/teardown-ask.py",
            '    if not (resolved == owner or resolved.startswith(owner.rstrip("/") + "/")):\n',
            "    if False:\n")
        out = self.cli("teardown", "release", product=self.product).stdout
        self.assertNotIn("is not under", out,
                         "ABLATION DID NOT BITE — the prefix guard cannot fail, so "
                         "the claim that only this run's own paths are destroyed "
                         "proves nothing.\n" + out)
        self.assertFalse((stranger / "keep.txt").exists(), out)

    def test_zzz_ablating_the_empty_path_guard_destroys_on_an_empty_variable(self):
        """THE GUARD: `_path_is_releasable`'s empty check — S471's own defect.
        Ablated, an empty path is no longer refused by name.
        REDDENS: test_release_refuses_an_empty_path_before_anything_else."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()
        ask = self.request()
        ask["inventory"]["worktrees"].insert(0, {"path": "", "mission": "m-notes",
                                                 "source": "ledger", "exists": True,
                                                 "sizeKb": 0})
        (self.root / "autopilot/teardown-request.json").write_text(
            json.dumps(ask, indent=2) + "\n")
        self.cli("teardown", "approve")

        self.use_product(
            "skills/lcars-eeh/teardown-ask.py",
            '    if not path or not str(path).strip():\n',
            "    if False:\n")
        out = self.cli("teardown", "release", product=self.product).stdout
        self.assertNotIn("the recorded path is EMPTY", out,
                         "ABLATION DID NOT BITE — the empty-path guard cannot fail, "
                         "which is precisely how S471's implementor destroyed its own "
                         "fixtures.\n" + out)

    def test_zzz_ablating_the_ownership_proof_kills_a_process_that_is_not_ours(self):
        """THE GUARD: `release()`'s pgid/lstart re-check. Ablated, a forged
        record kills a live process this run never spawned — a reaper that kills
        a live worker is far worse than the orphans.
        REDDENS: test_release_leaves_a_process_that_is_no_longer_ours."""
        self.finished_run()
        victim = self.spawn_sleeper()
        self.plant_worktree("m-notes", "t-001")
        self.next_screen()
        ask = self.request()
        ask["inventory"]["processes"].append(
            {"pid": victim.pid, "pgid": os.getpgid(victim.pid),
             "lstart": "Thu Jan  1 00:00:00 1970", "argv": "forged record",
             "cwd": "", "mission": "m-notes", "source": "ledger",
             "alive": True, "ownershipProof": True})
        (self.root / "autopilot/teardown-request.json").write_text(
            json.dumps(ask, indent=2) + "\n")
        self.cli("teardown", "approve")

        self.use_product(
            "skills/lcars-eeh/teardown-ask.py",
            '        if observed.get("pgid") != pgid or observed.get("lstart") != proc.get("lstart"):\n',
            "        if False:\n")
        out = self.cli("teardown", "release", product=self.product).stdout
        self.assertNotIn(f"process {victim.pid}: LEFT", out,
                         "ABLATION DID NOT BITE — the ownership proof cannot fail, so "
                         "the pid-reuse guard proves nothing.\n" + out)
        victim.wait(timeout=30)
        self.assertIsNotNone(victim.poll(), out)

    def test_zzz_ablating_the_blind_spot_notice_hides_an_unrecorded_worker(self):
        """THE GUARD: `inventory()`'s `if not ledger_any` notice. Ablated, a run
        that recorded nothing presents an EMPTY process list as a clean bill of
        health — an absence of evidence read as a pass.
        REDDENS: test_an_unregistered_worker_is_named_as_a_blind_spot_not_hidden."""
        self.finished_run()
        self.plant_unregistered_worker()
        self.plant_worktree("m-notes", "t-001")
        self.assertIn("NOTHING WAS RECORDED", self.next_screen())

        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         "    if not ledger_any:\n", "    if False:\n")
        (self.root / "autopilot/teardown-request.json").unlink()
        screen = self.cli("next", product=self.product).stdout
        self.assertNotIn("NOTHING WAS RECORDED", screen,
                         "ABLATION DID NOT BITE — the blind-spot notice cannot fail, "
                         "so the claim that an empty inventory names its own gaps "
                         "proves nothing.\n" + screen)
        self.assertIn("TEARDOWN REQUESTED", screen, screen)

    def test_zzz_ablating_the_offer_silence_adds_a_line_to_every_healthy_screen(self):
        """THE GUARD: `offer()`'s `if not ask: return 0`. Ablated, `offer`
        speaks on a run with no request — a new line on every healthy `next`
        screen in the product, and several suites assert that screen verbatim.
        REDDENS: test_a_healthy_run_prints_no_teardown_line_at_all."""
        self.chunk("notes", mission="m-notes", stage="implement")
        self.assertEqual(self.teardown_py("offer").stdout, "")

        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         "    ask = pending(root)\n    if not ask:\n        return 0\n",
                         '    ask = pending(root) or {"goal": "none", "inventory": {}}\n')
        out = self.teardown_py("offer", product=self.product).stdout
        self.assertNotEqual(out, "",
                            "ABLATION DID NOT BITE — the silence guard cannot fail, so "
                            "the claim that a healthy screen is unchanged proves "
                            "nothing.")
        self.assertIn("TEARDOWN REQUESTED", out, out)

    # =====================================================================
    # 10. ABLATIONS FOR FIX ROUND 1 — one per fix, each naming what it reddens
    # =====================================================================
    def test_zzz_ablating_the_process_runway_filter_signals_what_it_owns(self):
        """THE GUARD: `release()`'s `protected = _process_is_releasable(proc)`.
        Ablated, a process whose recorded cwd is inside a protected runway is
        signalled — which is the state the product shipped in.
        REDDENS: test_a_process_the_runway_owns_is_refused_and_an_ordinary_one_is_reaped."""
        self.finished_run()
        fake_runway = self.plant_fake_runway()
        victim = self.spawn_sleeper()
        self.teardown_py("record", "--kind", "process", "--pid", str(victim.pid),
                         "--pgid", str(os.getpgid(victim.pid)), "--mission", "m-x",
                         "--path", str(fake_runway), "--argv", "a worker his runway owns")
        self.next_screen()
        self.cli("teardown", "approve")

        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         "            protected = _process_is_releasable(proc)\n",
                         "            protected = None\n")
        out = self.cli("teardown", "release", product=self.product).stdout
        self.assertNotIn(f"process {victim.pid}: REFUSED", out,
                         "ABLATION DID NOT BITE — the process-half runway filter "
                         "cannot fail, so the claim that nothing signals a process "
                         f"his runway owns proves nothing.\n{out}")
        victim.wait(timeout=30)
        self.assertIsNotNone(victim.poll(), out)

    def test_zzz_ablating_the_case_fold_lets_one_letter_defeat_the_filter(self):
        """THE GUARD: `_canon`'s `casefold()` on a case-insensitive filesystem.
        Ablated, `~/Projects/RUNWAY/...` is ALLOWED while its lowercase twin —
        the same inode — is REFUSED.
        REDDENS: test_the_runway_filter_is_not_defeated_by_a_letter_of_case."""
        fake = self.plant_fake_runway()
        variant = str(fake).replace("/runway/", "/RUNWAY/")
        self.assertIsNotNone(self.releasable(variant))

        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         "    return out.casefold() if _CASE_BLIND_FS else out\n",
                         "    return out\n")
        self.assertIsNone(self.releasable(variant),
                          "ABLATION DID NOT BITE — the case fold cannot fail, so the "
                          "claim that a letter of case cannot defeat the one hard "
                          "filter proves nothing")

    def test_zzz_ablating_the_prefix_resolution_makes_a_symlinked_home_blind(self):
        """THE GUARD: `_resolved_forbidden`'s `realpath` of each prefix. Ablated,
        a runway under a SYMLINKED `$HOME` is ALLOWED — the prefix names the
        link, the candidate resolves to the target, and they never meet.
        REDDENS: test_the_runway_filter_resolves_its_prefixes_the_way_it_resolves_a_path."""
        fake = self.plant_fake_runway()
        link = self.base / "linked-home"
        if not link.exists():
            os.symlink(str(self.home), str(link))
        self.assertIsNotNone(self.releasable(str(fake), home=str(link)))

        self.use_product(
            "skills/lcars-eeh/teardown-ask.py",
            "            out.setdefault(_canon(os.path.realpath(prefix)), prefix)\n",
            "            pass\n")
        self.assertIsNone(
            self.releasable(str(fake), home=str(link)),
            "ABLATION DID NOT BITE — the prefix resolution cannot fail, so the "
            "claim that a symlinked redirect still protects proves nothing")

    def test_zzz_ablating_the_refusal_wording_restores_the_circle(self):
        """THE GUARD: the word `approve` in `gate()`'s UNANSWERED refusal.
        Ablated back to `teardown release`, the verb that emits the refusal names
        itself as the way out of it and the printed route does not advance.
        REDDENS: test_no_refusal_names_a_verb_that_does_not_advance."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        honest = self.cli("teardown", "release", expect=1).stderr
        self.assertEqual(self.verbs_in_order(honest)[0], "teardown approve", honest)

        self.use_product(
            "skills/lcars-eeh/teardown-ask.py",
            '"`teardown approve` (yep, go for it) or `teardown gaps` "',
            '"`teardown release` or `teardown gaps` "')
        circular = self.cli("teardown", "release", product=self.product,
                            expect=1).stderr
        self.assertEqual(self.verbs_in_order(circular)[0], "teardown release",
                         "ABLATION DID NOT BITE — the refusal's wording cannot fail, "
                         "so the claim that no refusal names a verb that does not "
                         f"advance proves nothing.\n{circular}")
        before = json.dumps(self.request(), sort_keys=True)
        again = self.cli("teardown", "release", product=self.product, expect=1)
        self.assertEqual(json.dumps(self.request(), sort_keys=True), before)
        self.assertEqual(again.stderr, circular,
                         "the refusal it names as its own way out comes back "
                         "byte-identical — THAT IS THE CIRCLE")

    def test_zzz_ablating_the_durable_record_destroys_then_loses_the_record(self):
        """THE GUARD: the release lock's `open` and the intent write, both of
        which prove the record is writable BEFORE anything is destroyed. Ablated,
        an unwritable run root removes the worktree, kills the process and THEN
        dies on the audit write, leaving `released: None` on disk.
        REDDENS: test_the_record_is_proven_durable_before_anything_is_destroyed."""
        self.finished_run()
        worker = self.plant_registered_worker()
        worktree = self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        self.cli("teardown", "approve")

        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         "        handle = open(path, \"a+\")\n",
                         "        handle = open(os.devnull, \"a+\")\n")
        self.use_product(
            "skills/lcars-eeh/teardown-ask.py",
            "        try:\n            write_json(request_path(root), ask)\n"
            "        except OSError as exc:\n",
            "        try:\n            pass\n        except OSError as exc:\n")
        autopilot = self.root / "autopilot"
        os.chmod(autopilot, 0o555)
        self.addCleanup(os.chmod, autopilot, 0o755)
        result = self.cli("teardown", "release", product=self.product, expect=None)
        os.chmod(autopilot, 0o755)

        self.assertFalse(
            worktree.exists(),
            "ABLATION DID NOT BITE — the durability guard cannot fail, so the "
            f"claim that nothing is destroyed unrecorded proves nothing.\n"
            f"{result.stdout}{result.stderr}")
        self.assertIsNone(self.request().get("released"),
                          "the ablated product still recorded what it destroyed")
        worker.wait(timeout=30)

    def test_zzz_ablating_the_release_lock_lets_three_calls_all_claim_success(self):
        """THE GUARD: THE SERIALISATION, IN ITS TWO LAYERS — `_hold_release_lock`'s
        `flock` and `gate()`'s already-released check. BOTH are ablated here
        together, deliberately: they are redundant on purpose, so ablating either
        one alone leaves the other catching the second caller and the ablation
        proves nothing about the layer under test. With both gone the measured
        before-state returns exactly — three calls, three claims of success.
        REDDENS: test_concurrent_releases_are_serialised_and_the_record_tells_the_truth."""
        import threading
        self.finished_run()
        self.plant_registered_worker()
        self.plant_worktree("m-notes", "t-001", kb=8)
        self.next_screen()
        self.cli("teardown", "approve")

        self.use_product(
            "skills/lcars-eeh/teardown-ask.py",
            "        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)\n",
            "        pass\n")
        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         '    prior = ask.get("released")\n',
                         "    prior = None\n")
        results = {}

        def go(index):
            results[index] = self.cli("teardown", "release", product=self.product,
                                      expect=None)

        threads = [threading.Thread(target=go, args=(i,)) for i in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=300)
        claimed = [i for i, r in results.items() if "TEARDOWN RELEASED" in r.stdout]
        self.assertGreater(
            len(claimed), 1,
            "ABLATION DID NOT BITE — the release lock cannot fail, so the claim "
            "that only one release acts proves nothing: "
            + json.dumps({i: r.stdout for i, r in results.items()}))

    def test_zzz_ablating_the_already_released_guard_releases_a_second_time(self):
        """THE GUARD: `gate()`'s `prior = ask.get("released")`. Ablated, a second
        sequential release returns rc=0, prints "TEARDOWN RELEASED" and
        overwrites the record of what the first one destroyed.
        REDDENS: test_a_second_release_is_refused_and_the_first_record_survives."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        self.cli("teardown", "approve")
        self.cli("teardown", "release")

        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         '    prior = ask.get("released")\n',
                         "    prior = None\n")
        again = self.cli("teardown", "release", product=self.product, expect=None)
        self.assertIn("TEARDOWN RELEASED", again.stdout,
                      "ABLATION DID NOT BITE — the already-released guard cannot "
                      "fail, so the claim that a release is not repeatable proves "
                      f"nothing.\n{again.stdout}{again.stderr}")
        self.assertIn("already gone", again.stdout, again.stdout)

    def test_zzz_ablating_the_malformed_ask_visibility_makes_it_vanish(self):
        """THE GUARD: `pending()`'s `if problem:` branch. Ablated, an ask whose
        `answer` is a non-dict prints NOTHING: it vanishes from `next`, no verb
        repairs it, the leftover stands and the captain is never told.
        REDDENS: test_a_malformed_request_is_refused_with_a_sentence_and_stays_visible."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001", kb=3)
        self.next_screen()
        path = self.root / "autopilot/teardown-request.json"
        broken = json.loads(path.read_text())
        broken["answer"] = "release"
        path.write_text(json.dumps(broken, indent=2) + "\n")
        self.assertIn("CANNOT BE READ", self.teardown_py("offer").stdout)

        self.use_product(
            "skills/lcars-eeh/teardown-ask.py",
            "    ask, problem = read_request(root)\n    if problem:\n"
            "        # ⛔ KEPT VISIBLE.",
            "    ask, problem = read_request(root)\n    if False:\n"
            "        # ⛔ KEPT VISIBLE.")
        self.assertEqual(
            self.teardown_py("offer", product=self.product).stdout, "",
            "ABLATION DID NOT BITE — the visibility branch cannot fail, so the "
            "claim that a malformed ask stays on his screen proves nothing")

    def test_zzz_ablating_the_path_key_counts_one_directory_twice(self):
        """THE GUARD: `inventory()`'s `_path_key`. Ablated back to the raw string,
        one directory is listed twice under two sources and its bytes are counted
        twice in WOULD DESTROY.
        REDDENS: test_one_directory_spelled_two_ways_is_counted_once."""
        self.finished_run()
        worktree = self.plant_worktree("m-notes", "t-001", source="tree", kb=10)
        self.teardown_py("record", "--kind", "worktree", "--path", str(worktree) + "/",
                         "--mission", "m-notes")

        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         "        key = _path_key(path)\n", "        key = path\n")
        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         "            if _path_key(wt) in seen_paths:\n",
                         "            if str(wt) in seen_paths:\n")
        inventory = json.loads(
            self.teardown_py("inventory", "--json", product=self.product).stdout)
        same = [w for w in inventory["worktrees"]
                if os.path.realpath(w["path"]) == os.path.realpath(str(worktree))]
        self.assertGreater(len(same), 1,
                           "ABLATION DID NOT BITE — the path key cannot fail, so the "
                           "claim that one directory is counted once proves nothing: "
                           + json.dumps(inventory["worktrees"]))

    def test_zzz_ablating_the_process_dedupe_signals_one_group_three_times(self):
        """THE GUARD: `inventory()`'s `if proc_key in seen_procs`. Ablated, one
        pid recorded three times is three entries and three signals.
        REDDENS: test_a_pid_recorded_three_times_is_one_process_signalled_once."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        child = self.spawn_sleeper()
        for _ in range(3):
            self.teardown_py("record", "--kind", "process", "--pid", str(child.pid),
                             "--pgid", str(os.getpgid(child.pid)),
                             "--mission", "m-notes", "--argv", "a retried spawn")

        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         "            if proc_key in seen_procs:\n",
                         "            if False:\n")
        inventory = json.loads(
            self.teardown_py("inventory", "--json", product=self.product).stdout)
        pids = [p["pid"] for p in inventory["processes"]]
        self.assertGreater(len(pids), 1,
                           "ABLATION DID NOT BITE — the process dedupe cannot fail, "
                           f"so the claim that one pid is one process proves nothing: {pids}")
        child.wait(timeout=1) if child.poll() is not None else None

    def test_zzz_ablating_the_kind_check_files_anything_as_evidence(self):
        """THE GUARD: `inventory()`'s `if kind not in ("worktree", "evidence")`.
        Ablated, a ledger row of ANY kind is filed as EVIDENCE and shown to him
        as an evidence directory, with nothing under `blind`.
        REDDENS: test_an_unrecognised_ledger_kind_is_named_blind_not_filed_as_evidence."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001")
        stray = self.root / "autopilot/evidence/x"
        stray.mkdir(parents=True)
        (stray / "f").write_bytes(b"q" * 1024)
        with open(self.root / "autopilot/teardown-ledger.jsonl", "a") as handle:
            handle.write(json.dumps({"kind": "banana", "path": str(stray),
                                     "mission": "m-x"}) + "\n")

        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         '        if kind not in ("worktree", "evidence"):\n',
                         "        if False:\n")
        inventory = json.loads(
            self.teardown_py("inventory", "--json", product=self.product).stdout)
        self.assertTrue([e for e in inventory["evidence"] if str(stray) in e["path"]],
                        "ABLATION DID NOT BITE — the kind check cannot fail, so the "
                        "claim that an unknown kind is never guessed at proves "
                        "nothing: " + json.dumps(inventory))

    def test_zzz_ablating_the_per_kind_notice_hides_an_empty_process_list(self):
        """THE GUARD: `inventory()`'s `if ledger_any and not ledger_has_process`.
        Ablated, a run that recorded worktrees but no processes shows an EMPTY
        process list with no warning at all — an absence of evidence read as a
        clean bill of health.
        REDDENS: test_a_ledger_with_no_process_row_still_says_no_process_was_recorded."""
        self.finished_run()
        self.plant_worktree("m-notes", "t-001", source="ledger", kb=3)
        self.plant_unregistered_worker()
        self.assertIn("NOTHING WAS RECORDED ABOUT ANY PROCESS",
                      self.teardown_py("inventory").stdout)

        self.use_product("skills/lcars-eeh/teardown-ask.py",
                         "    if ledger_any and not ledger_has_process:\n",
                         "    if False:\n")
        out = self.teardown_py("inventory", product=self.product).stdout
        self.assertNotIn("NOTHING WAS RECORDED ABOUT ANY PROCESS", out,
                         "ABLATION DID NOT BITE — the per-kind notice cannot fail, "
                         "so the claim that an empty process list names its own gap "
                         f"proves nothing.\n{out}")
        self.assertNotIn("NOTHING WAS RECORDED", out, out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
