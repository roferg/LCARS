"""S469 — a stuck mission has a way forward, and the verbs tell the truth.

(skill source: skills/lcars-log/log.sh, skills/lcars-eeh/ech.sh § cmd_file_bug +
 cmd_status, skills/lcars-resolve-logs/resolve-logs.sh § attach,
 skills/lcars-run/run.sh § cmd_reconcile, skills/lcars-run/work-order.py § reopen)

WHAT THIS SUITE EXISTS FOR. Five faults, every one of them measured on the
captain's live run before a line of this was written:

  F72/F76  `lcars log` and `lcars-ech file-bug` print "no bug mission was filed"
           for bugs that ARE on disk. Three contradictory lines in one output
           and the last two are the ones a reader believes. Cost: missions 002
           and 004 double-filed on 2026-12-23. The ECH's own verdict: "the
           single most expensive untruth in the toolchain."
  F71b     a parent carrying ANY unrelated open gate refuses the ride-along
           attach -- which is the step `lcars log` runs on its own filing path,
           so an unrelated `scope` gate on the parent turned every bug filed
           against it into one of those untruths.
  F71a     `reconcile`, the one verb built for a moved base, refuses at
           `implement` -- the stage where bases move.
  F80      re-opening a ticket to declare an inherited test edit crashes on a
           DETACHED HEAD, which is the shape LCARS's own ticket worktrees have
           by design (run.sh:3056-3061, `worktree add -q --detach`).
  F75      `status` ends with `answer one with: lcars-ech answered <id>`, a verb
           that records in the run ledger and changes NOTHING on the Mission.

PROOF SURFACE. *Real:* real git repos, real commits, real branches and a real
detached HEAD; the real `lcars log`, the real `resolve-logs attach`, the real
`ridealong.py`, the real `ech.sh file-bug` and `ech.sh status`, the real
`run.sh reconcile` stage guard and the real `work-order.py reopen`. *Faked:* the
forge (a `gh` stub) and both AI CLIs (a binary that exits 97, so a spend is a
loud failure rather than a bill). *Blind to:* whether a real forge's
`pr-view` agrees with the stub, and anything a live worker would decide.

EVERY ASSERTION DRIVES THE REAL PATH AND ASSERTS ARRIVAL. None of these tests
calls a composer and checks that a sentence was BUILT; each one runs the verb a
seat would run and reads the bytes that verb actually emitted. A test that
asserts composition instead of delivery is the defect wearing a hat, and this
row has shipped three of those.

AND THE RIG CANNOT BE ABSENT QUIETLY. `test_zzz_...` fails, naming every
surface that was not exercised, if any declared surface never ran -- because a
suite that greens without exercising its declared proof surface is worthless.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import clock_safety  # noqa: E402  (tests/lib sibling)


SOURCE = Path(__file__).resolve().parents[2]   # tests/lib/<file> -> repo root


def setUpModule():
    """⛔ THIS SUITE MINTS A REAL ECH JOB RECORD, AND `lcars-ech init` INSTALLS A
    HEARTBEAT CLOCK. Measured the hard way on 2026-12-26: an earlier draft of
    this file ran `init` without sandboxing the clock destinations and wrote
    **130 real LaunchAgents into the captain's ~/Library/LaunchAgents**, every
    one scheduled at minute :17 — the same minute as his live runway crontab
    line — and pointing at temp repos that no longer existed.

    So the clock destinations are redirected per test (see setUp:
    LCARS_LAUNCHAGENTS_DIR / LCARS_LAUNCHCTL_BIN / LCARS_CRONTAB_BIN /
    LCARS_CLOCK_SUITE_ACTIVE), and this guard is the proof rather than the
    promise: it snapshots the real ~/Library/LaunchAgents and the real
    `crontab -l` before anything runs and FAILS THE WHOLE MODULE if either
    moved. A redirection that silently stops working is exactly the kind of
    fence this row refuses to take on trust.

    ⛔ AND THE ATTRIBUTION, CORRECTED (S469 fix round 1). This guard is
    DETECTIVE, NOT PREVENTIVE: it snapshots, compares, and raises at
    tearDownModule, so the write LANDS, the test reports `ok`, and only then
    does the module error. What makes the 130-plist incident UNREPEATABLE is
    `LCARS_CLOCK_SUITE_ACTIVE="1"` in setUp -- `heartbeat-clock.py`'s
    `permit_agent_write()` / `permit_crontab_write()` (S460, at HEAD, NOT this
    session's code) REFUSE a write to the real `~/Library/LaunchAgents` under
    it. `test_p_...` asserts that line so it cannot be removed quietly.

    LCARS_CLOCK_GUARD_HOME IS CLEARED FIRST, deliberately. The guard honours it
    from the ambient environment, so whatever invoked this suite could point the
    watcher at a redirected home -- it relabels its output, so it is not silent,
    but a fence the caller can aim elsewhere is not a fence. Nothing in this
    suite needs the redirect: every clock destination it writes to is already
    inside the test's own temp dir."""
    os.environ.pop("LCARS_CLOCK_GUARD_HOME", None)
    clock_safety.guard_real_clocks()
SKILLS = SOURCE / "skills"

# THE DECLARED PROOF SURFACE, BY NAME. Each test stamps the surfaces it drove
# into EXERCISED; the last test refuses a green run that left one unstamped.
SURFACES = {
    "log.sh",                 # the filing path itself
    "ech.sh file-bug",        # the ECH's filing verb
    "resolve-logs attach",    # the ride-along declaration
    "run.sh reconcile",       # the moved-base verb's stage guard
    "work-order.py reopen",   # the inherited-test-edit re-open
    "ech.sh status",          # the answer-channel surface
    "answer.sh inbox",        # S469 fix round 1: where the coverage is READ
}
EXERCISED = set()


def drove(*names):
    for name in names:
        assert name in SURFACES, "undeclared proof surface: " + name
        EXERCISED.add(name)


class WayForward(unittest.TestCase):
    # ---------------------------------------------------------------- rig ---
    def setUp(self):
        for required in (SKILLS / "lcars-log/log.sh",
                         SKILLS / "lcars-eeh/ech.sh",
                         SKILLS / "lcars-resolve-logs/resolve-logs.sh",
                         SKILLS / "lcars-resolve-logs/ridealong.py",
                         SKILLS / "lcars-run/run.sh",
                         SKILLS / "lcars-run/work-order.py"):
            self.assertTrue(required.is_file(),
                            "PROOF SURFACE MISSING: " + str(required))
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main", ".")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "Tester")
        (self.repo / "README.md").write_text("seed\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "seed")
        self.missions = self.repo / ".git/lcars/missions"
        self.missions.mkdir(parents=True)
        (self.repo / ".git/lcars/config.json").write_text(
            json.dumps({"testCommand": "true", "engine": "copilot"}) + "\n")

        # The forge, faked. One answer, overridable per test.
        self.gh = Path(self.tmp.name) / "gh"
        self.gh.write_text(
            '#!/bin/sh\ncase "$*" in\n'
            '  "pr view "*) printf \'{"state":"%s","mergedAt":null}\\n\' '
            '"${TEST_PR_STATE:-OPEN}";;\n'
            'esac\nexit 0\n')
        self.gh.chmod(0o755)
        # THE SPEND FUSE: any engine invocation is a loud 97, never a bill.
        self.block = Path(self.tmp.name) / "no-engine"
        self.block.write_text("#!/bin/sh\nexit 97\n")
        self.block.chmod(0o755)
        self.notify = Path(self.tmp.name) / "notify"
        self.notify.write_text("#!/bin/sh\nexit 0\n")
        self.notify.chmod(0o755)
        # THE CLOCK FENCE (see setUpModule for what it cost to learn). Every
        # destination `lcars-ech init`'s heartbeat clock can write is pointed
        # inside this test's own temp dir, and both clock binaries are stubs.
        self.agents = Path(self.tmp.name) / "LaunchAgents"
        self.agents.mkdir()
        self.clockcalls = Path(self.tmp.name) / "clock-calls.log"
        for name in ("launchctl", "crontab"):
            stub = Path(self.tmp.name) / name
            stub.write_text('#!/bin/sh\nprintf "%s %s\\n" "%s" "$*" >>"%s"\nexit 0\n'
                            % ("%s", "%s", name, self.clockcalls))
            stub.chmod(0o755)
        self.env = dict(
            os.environ,
            LCARS_GH_BIN=str(self.gh),
            LCARS_RUN_BIN=str(self.block),
            LCARS_WORKER_BIN=str(self.block),
            LCARS_NOTIFY=str(self.notify),
            LCARS_OWNER_ENFORCE="0",
            LCARS_XO_ENFORCE="0",
            LCARS_RESPOND_RESUME="0",
            LCARS_LAUNCHAGENTS_DIR=str(self.agents),
            LCARS_LAUNCHCTL_BIN=str(Path(self.tmp.name) / "launchctl"),
            LCARS_CRONTAB_BIN=str(Path(self.tmp.name) / "crontab"),
            LCARS_CLOCK_SUITE_ACTIVE="1",
        )
        # A REAL ECH job record, minted by the real `init`, because `file-bug`
        # and `status` both refuse without one and a hand-written record would
        # be a fixture of the thing rather than the thing.
        self.spec = Path(self.tmp.name) / "spec.md"
        self.spec.write_text("# Spec\n\nOne chunk.\n")
        self.order = Path(self.tmp.name) / "work-order.json"
        self.order.write_text(json.dumps({
            "schema": "lcars-work-order-v1", "id": "job-s469",
            "merge_policy": "wait", "ceiling_policy": "ask"}) + "\n")
        minted = self.ech("init", "--spec", str(self.spec),
                          "--work-order", str(self.order), "--scope", "M0")
        self.assertTrue((self.repo / ".git/lcars/autopilot.json").is_file(),
                        "PROOF SURFACE MISSING: `lcars-ech init` left no job "
                        "record:\n" + minted.stdout + minted.stderr)
        # The real chunking gate refuses any filing until the decision exists,
        # so it is recorded through the real verb rather than stubbed out.
        decided = self.ech("chunking", "--chunks", "1", "--trigger", "none",
                           "--why", "one chunk; this rig files bugs, not work")
        self.assertEqual(decided.returncode, 0,
                         decided.stdout + decided.stderr)

        self.parent = self.missions / "parent"
        self.parent.mkdir()
        self.write(self.parent / "state.json", {
            "id": "parent", "title": "Parent", "stage": "verify",
            "branch": "lcars/parent", "base": "main",
            "prUrl": "https://github.com/test/test/pull/1",
        })
        self.git("branch", "-q", "lcars/parent", "main")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args],
                              text=True, capture_output=True, check=True).stdout

    @staticmethod
    def write(path, value):
        path.write_text(json.dumps(value, indent=2) + "\n")

    def read(self, mission="parent"):
        return json.loads((self.missions / mission / "state.json").read_text())

    def mission_ids(self):
        return {p.parent.name for p in self.missions.glob("*/state.json")}

    def bug_prd(self, name="bug.md", typed=True, evidence=False):
        """A bug PRD. `evidence=True` satisfies `file-bug`'s evidence-first
        validator in full (its own required sections, a declared Seam and the
        round-trip criterion that a declared Seam obliges); the plain form is
        what `lcars log` accepts on its own."""
        path = Path(self.tmp.name) / name
        body = ["# Mission: the toggle keeps the old label after a save", ""]
        body.append("**Type:** bug" if typed else "**Kind:** bug")
        body += ["", "**Goal:** the label follows the saved value.", ""]
        if evidence:
            body += ["**Seam:** the settings writer -> the label renderer", ""]
        body += ["## Acceptance criteria", ""]
        if evidence:
            body += ["1. Observed live: saving the toggle at 1440x900 left the "
                     "label reading `Off` while state.json said `on`.",
                     "2. Round-trip: the writer saves `on` and the renderer "
                     "reads `on` back, with no fixture between them.", ""]
        else:
            body += ["1. The label follows the saved value.", ""]
        body += ["## Out of Scope", "",
                 "- anything the renderer does on first paint.", "",
                 "## Constraints", "",
                 "- no change to the stored shape.", ""]
        path.write_text("\n".join(body) + "\n")
        return path

    def break_the_attach(self):
        """Make the Verify-routing step fail AFTER the Mission is on disk, with
        the exact two lines the captain's live run produced on 2026-12-23.

        Stubbed through the same env seam every other external dependency in
        this file takes (`LCARS_GH_BIN`, `LCARS_RUN_BIN`, …), because what
        tests A and C measure is the REPORT, and it must be true whatever made
        the post-filing step fail -- not only the unrelated-gate cause that
        tests E/F/G drive for real.
        """
        stub = Path(self.tmp.name) / "failing-resolve-logs.sh"
        stub.write_text(
            "#!/bin/sh\n"
            "echo 'lcars resolve-logs: Mission parent has an unrelated gate; "
            "answer it before refreshing coverage' >&2\n"
            "echo 'lcars resolve-logs: could not write passenger coverage.' >&2\n"
            "exit 1\n")
        stub.chmod(0o755)
        self.env["LCARS_RESOLVE_LOGS_SCRIPT"] = str(stub)
        return stub

    def run_log(self, *extra, parent="parent", prd=None, check=False):
        prd = prd or self.bug_prd()
        result = subprocess.run(
            ["bash", str(SKILLS / "lcars-log/log.sh"),
             "--parent", parent, "--prd", str(prd), "--confirm-distinct", *extra],
            cwd=self.repo, env=self.env, text=True, capture_output=True)
        if check:
            self.assertEqual(result.returncode, 0,
                             result.stdout + result.stderr)
        return result

    def resolve_logs(self, *args):
        return subprocess.run(
            ["bash", str(SKILLS / "lcars-resolve-logs/resolve-logs.sh"), *args],
            cwd=self.repo, env=self.env, text=True, capture_output=True)

    def scope_gate_on_parent(self, kind="scope"):
        """Give the parent an open gate of an UNRELATED kind."""
        state = self.read()
        state["awaitingHuman"] = True
        state["pendingQuestion"] = "Approve the scope change?"
        self.write(self.parent / "state.json", state)
        self.write(self.parent / "pending.json", {
            "stage": "verify", "kind": kind, "escalationType": kind,
            "questions": ["Approve the scope change?"]})

    # ======================================================================
    # F72 / F76 — the filing report tells the truth
    # ======================================================================
    def test_a_filing_whose_attach_fails_is_reported_as_filed_not_as_unfiled(self):
        """The headline. A Mission on disk is never reported as not filed."""
        drove("log.sh", "resolve-logs attach")
        self.scope_gate_on_parent()
        before = self.mission_ids()
        result = self.run_log()
        after = self.mission_ids()
        new = after - before
        self.assertEqual(len(new), 1,
                         "the filing minted no Mission at all: " + result.stderr)
        mid = next(iter(new))
        out = result.stdout + result.stderr
        self.assertNotIn("No bug mission was filed", out,
                         "THE UNTRUTH: %s is on disk at %s and the output says "
                         "nothing was filed.\n%s" % (mid, self.missions / mid, out))
        self.assertIn(mid, out, "the output must NAME the Mission it filed")

    def test_a2_a_failure_after_the_filing_names_the_mission_and_the_retry(self):
        """The same untruth from the other direction: when the step AFTER the
        filing fails for any reason at all, the report must still say the
        Mission exists and name only the step to retry."""
        drove("log.sh")
        self.break_the_attach()
        before = self.mission_ids()
        result = self.run_log()
        new = self.mission_ids() - before
        self.assertEqual(len(new), 1, result.stdout + result.stderr)
        mid = next(iter(new))
        out = result.stdout + result.stderr
        self.assertNotIn("No bug mission was filed", out,
                         "%s is on disk and the output says nothing was "
                         "filed.\n%s" % (mid, out))
        self.assertIn(mid, out)
        self.assertIn("DO NOT FILE IT AGAIN", out,
                      "the double filing is what this costs; say so:\n" + out)
        self.assertIn("attach --parent parent --bug " + mid, out,
                      "name the one step to retry, as a runnable command:\n" + out)

    def test_b_a_genuine_filing_failure_still_says_nothing_was_filed(self):
        """CONTROL, and it is the one that matters. A PRD that is refused
        BEFORE any mkdir files nothing, and the report must still say so."""
        drove("log.sh")
        before = self.mission_ids()
        result = self.run_log(prd=self.bug_prd("bad.md", typed=False))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.mission_ids(), before,
                         "a refused PRD must leave no Mission behind")
        out = result.stdout + result.stderr
        # S469 FIX ROUND 1 — TIGHTENED TO THE SENTENCE. This asserted two loose
        # substrings, `"not" in out.lower() and "filed" in out.lower()`, ANYWHERE
        # in the output -- and "not" is a substring of "nothing", "another",
        # "cannot" and "note", so almost any English paragraph satisfied it. A
        # control that passes on text it was never shown is not a control.
        self.assertIn("No bug mission was filed for it", out,
                      "a genuine filing failure must still say, in the "
                      "sentence, that nothing was filed:\n" + out)
        self.assertNotIn("THE BUG WAS FILED", out, out)
        self.assertNotIn("IS ON DISK", out, out)

    # ------------------------------------------------------------------
    # S469 FIX ROUND 1 — AND IT MUST NOT LIE IN THE OTHER DIRECTION.
    # A fresh tester drove four shapes through the arm above and every one of
    # them earned "THE BUG WAS FILED - DO NOT FILE IT AGAIN" with nothing
    # usable on disk. `log.sh` asserted the claim from MINTED_FILE, a record it
    # wrote at mkdir time, and never re-read the filesystem. `ech.sh` was
    # immune because it derives its answer from a live `children_of()` read.
    # These three tests are the arm in the OTHER direction, and each one fails
    # if the re-read is removed.
    # ------------------------------------------------------------------
    def break_the_attach_destructively(self, how):
        """Make the post-filing step fail AND take the record with it.

        `how` is "remove" (the directory is gone), "empty" (the directory
        survives with nothing in it) or "half" (state.json is truncated to zero
        bytes). All three happen for real whenever a step between `mkdir` and
        the state.json write fails; the stub makes them deterministic through
        the same env seam `break_the_attach` uses.
        """
        body = {
            "remove": 'rm -rf ".git/lcars/missions/$bug"\n',
            "empty": 'rm -rf ".git/lcars/missions/$bug"/* 2>/dev/null\n',
            "half": ': > ".git/lcars/missions/$bug/state.json"\n',
        }[how]
        stub = Path(self.tmp.name) / ("destructive-%s.sh" % how)
        stub.write_text(
            "#!/bin/sh\n"
            'bug=""; while [ $# -gt 0 ]; do [ "$1" = "--bug" ] && bug="$2"; shift; done\n'
            + body
            + "echo 'lcars resolve-logs: failed, and the record did not survive' >&2\n"
            "exit 1\n")
        stub.chmod(0o755)
        self.env["LCARS_RESOLVE_LOGS_SCRIPT"] = str(stub)
        return stub

    def test_a3_a_filing_rolled_back_is_never_reported_as_filed(self):
        """A1-F1. The Mission directory was created and then REMOVED. There is
        NOTHING on disk, and the old arm still said DO NOT FILE IT AGAIN -- so
        a reader who believed it dropped a real bug on the floor."""
        drove("log.sh")
        self.break_the_attach_destructively("remove")
        before = self.mission_ids()
        result = self.run_log()
        out = result.stdout + result.stderr
        self.assertEqual(self.mission_ids(), before,
                         "the rig did not actually roll the filing back")
        self.assertFalse(list(self.missions.glob("lcars-*")),
                         "the rig left a directory behind")
        self.assertNotIn("THE BUG WAS FILED", out,
                         "NOTHING is on disk and the output claims a filing:\n"
                         + out)
        self.assertNotIn("DO NOT FILE IT AGAIN", out,
                         "a dropped bug is what that sentence costs:\n" + out)
        self.assertIn("No bug mission was filed for it", out,
                      "with nothing on disk the TRUE arm must be the one that "
                      "prints:\n" + out)

    def test_a4_an_unusable_record_says_retire_and_re_file_not_retry(self):
        """A1-F2 + A1-F3. The directory survives but there is no readable
        record. The old arm claimed a filing AND printed a retry that returns
        rc 1 for ever ("cannot read state.json (invalid JSON)") -- a permanent
        stall with a real bug on disk and no verb that can advance it."""
        drove("log.sh")
        self.break_the_attach_destructively("half")
        before = self.mission_ids()
        result = self.run_log()
        out = result.stdout + result.stderr
        left = [p.name for p in self.missions.glob("lcars-*")]
        self.assertEqual(len(left), 1, "the rig left no debris: %s" % left)
        self.assertEqual(
            (self.missions / left[0] / "state.json").stat().st_size, 0,
            "this test is pointless unless the record really is unreadable")
        self.assertEqual(len(self.mission_ids() - before), 1,
                         "the debris directory is the one minted here")
        self.assertNotIn("THE BUG WAS FILED", out, out)
        self.assertNotIn("DO NOT FILE IT AGAIN", out, out)
        self.assertIn("NOT A USABLE MISSION", out,
                      "say what is actually on disk:\n" + out)
        self.assertIn("RETIRE IT AND FILE AGAIN", out,
                      "the one thing a reader can DO about an unusable record "
                      "is retire it and file again; say so:\n" + out)
        self.assertIn("lcars-ech retire " + left[0], out,
                      "name the retire route as a runnable command:\n" + out)
        # AND IT MUST NOT PRINT THE RETRY THAT CANNOT CLEAR. Measured: the
        # printed `resolve-logs attach` returned rc 1 three times on this exact
        # record. A command that cannot work is worse than none (S456).
        self.assertNotIn("attach --parent parent --bug " + left[0], out,
                         "the attach retry CANNOT clear an unreadable record "
                         "-- it returned rc 1 three times on it:\n" + out)

    def test_a5_the_two_verbs_never_contradict_each_other_about_one_disk_state(self):
        """A1-F4, THE HEADLINE OF THIS ROUND. `lcars log` said FILED / DO NOT
        FILE IT AGAIN about the SAME bytes `lcars-ech file-bug` called "no new
        Mission appeared ... nothing is claimed as filed" -- the
        contradictory-lines defect this session exists to kill, reproduced
        between its own two fixes, with the ECH (the reader that double-filed)
        on the side that would file again.

        The gate is now the SAME read in both: directory, parseable state.json,
        `type` bug, `parentMission` this parent (`children_of()`'s test), so
        they cannot answer differently."""
        drove("log.sh", "ech.sh file-bug")
        self.break_the_attach_destructively("half")
        direct = self.run_log()
        log_out = direct.stdout + direct.stderr
        for stale in self.missions.glob("lcars-*"):
            subprocess.run(["rm", "-rf", str(stale)], check=True)
        viaech = self.ech("file-bug", "--parent", "parent",
                          "--prd", str(self.bug_prd("evid.md", evidence=True)))
        ech_out = viaech.stdout + viaech.stderr
        log_claims_filed = "THE BUG WAS FILED" in log_out
        ech_claims_filed = "THE BUG WAS FILED" in ech_out
        self.assertEqual(
            log_claims_filed, ech_claims_filed,
            "THE TWO VERBS CONTRADICT EACH OTHER ABOUT ONE DISK STATE.\n"
            "lcars log said filed=%s; lcars-ech file-bug said filed=%s.\n"
            "--- lcars log ---\n%s\n--- file-bug ---\n%s"
            % (log_claims_filed, ech_claims_filed, log_out, ech_out))
        self.assertFalse(log_claims_filed,
                         "neither verb may claim a filing for an unreadable "
                         "record:\n" + log_out)

    def test_c_file_bug_reports_a_filed_mission_it_can_see(self):
        """ARRIVAL through the real ECH verb, which is the reader that
        double-filed. `cmd_file_bug` already computes the new child and then
        discards it to print 'nothing is claimed as filed'."""
        drove("ech.sh file-bug", "log.sh", "resolve-logs attach")
        self.break_the_attach()
        before = self.mission_ids()
        result = self.ech("file-bug", "--parent", "parent",
                          "--prd", str(self.bug_prd("evid.md", evidence=True)))
        new = self.mission_ids() - before
        self.assertEqual(len(new), 1,
                         "file-bug minted no Mission: " + result.stdout + result.stderr)
        mid = next(iter(new))
        out = result.stdout + result.stderr
        self.assertNotIn("nothing is claimed as filed", out,
                         "THE UNTRUTH, at the ECH's own reader: %s is on disk "
                         "and file-bug says nothing is claimed as filed.\n%s"
                         % (mid, out))
        self.assertIn(mid, out)
        self.assertIn("resolve-logs", out,
                      "the report must name the step to RETRY, not the filing")

    def test_d_file_bug_still_refuses_when_lcars_log_filed_nothing(self):
        """CONTROL both ways: a log that genuinely files nothing must still be
        reported as a filing failure."""
        drove("ech.sh file-bug")
        silent = Path(self.tmp.name) / "silent-log"
        silent.write_text("#!/bin/sh\nexit 3\n")
        silent.chmod(0o755)
        before = self.mission_ids()
        result = self.ech("file-bug", "--parent", "parent",
                          "--prd", str(self.bug_prd("evid2.md", evidence=True)),
                          log_script=str(silent))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.mission_ids(), before)
        out = result.stdout + result.stderr
        self.assertIn("nothing is claimed as filed", out,
                      "a filing that really filed nothing must still say so:\n" + out)

    # ======================================================================
    # F71b — an unrelated gate on the parent does not refuse the attach
    # ======================================================================
    def test_e_attach_succeeds_against_a_parent_carrying_an_unrelated_gate(self):
        drove("resolve-logs attach", "log.sh")
        self.scope_gate_on_parent()
        before = self.mission_ids()
        self.run_log()
        mid = next(iter(self.mission_ids() - before))
        result = self.resolve_logs("attach", "--parent", "parent", "--bug", mid)
        self.assertEqual(result.returncode, 0,
                         "an unrelated gate is a fact about the PARENT, not a "
                         "reason to refuse the attach:\n" + result.stderr)
        child = self.read(mid)
        self.assertEqual(child.get("verifyWith"), "parent")
        self.assertIn(mid, self.read().get("verifyPassengers") or [],
                      "the declaration the merge guard and the board read must "
                      "be on the parent")
        # ARRIVAL, not composition: the coverage must land in the ONE record
        # every surface already opens, beside the question that was there.
        pending = json.loads((self.parent / "pending.json").read_text())
        self.assertIn("Approve the scope change?", pending["questions"],
                      "the captain's own question must still be there")
        self.assertTrue(any(mid in q for q in pending["questions"]),
                        "the coverage must name the passenger in the gate the "
                        "inbox and the board actually read:\n%r" % pending)
        self.assertIn(mid, self.read().get("pendingQuestion") or "",
                      "and in the state mirror the status surfaces read")

    def ready_passenger(self):
        """A passenger that is genuinely READY — at verify with a passing
        ticket proof — which is the only state in which the coverage refresh
        would otherwise ping. Built the way log-ridealong builds one."""
        before = self.mission_ids()
        self.run_log()
        mid = next(iter(self.mission_ids() - before))
        directory = self.missions / mid
        state = self.read(mid)
        state["stage"] = "verify"
        self.write(directory / "state.json", state)
        self.write(directory / "waves.json",
                   [{"wave": 1, "tickets": [{"id": "t-001"}]}])
        (directory / "tickets/t-001").mkdir(parents=True)
        self.write(directory / "tickets/t-001/result.json", {"passed": True})
        return mid

    def counting_notify(self):
        """ONE LINE PER INVOCATION, not per line of the message. A first draft
        echoed `$*`, and the coverage ask is five lines long, so one ping
        counted as five — the measuring instrument was the thing that was
        wrong. A control whose instrument miscounts proves nothing."""
        pings = Path(self.tmp.name) / "pings.log"
        notify = Path(self.tmp.name) / "counting-notify"
        notify.write_text('#!/bin/sh\necho PING >>"%s"\nexit 0\n' % pings)
        notify.chmod(0o755)
        self.env["LCARS_NOTIFY"] = str(notify)
        return pings

    def test_e2_no_second_ping_for_a_gate_that_was_already_standing(self):
        """A gate already up has already pinged him. Row 62's S457 measured a
        gate re-raising itself seventeen times — "approval fatigue by
        construction" — and this row has built the double-ping twice in one
        night. Driven at the ONE state where the refresh would otherwise ping:
        every passenger ready, with an unrelated gate already standing."""
        drove("resolve-logs attach")
        mid = self.ready_passenger()
        pings = self.counting_notify()
        self.scope_gate_on_parent()
        result = self.resolve_logs("refresh", "--parent", "parent")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(mid, "\n".join(json.loads(
            (self.parent / "pending.json").read_text())["questions"]),
            "the coverage must have landed, or this control proves nothing")
        sent = pings.read_text().splitlines() if pings.exists() else []
        self.assertEqual(sent, [],
                         "the parent was already gated and the coverage was "
                         "appended to that same question; a second ping for it "
                         "is approval fatigue by construction: %r" % sent)

    def test_e3_a_ready_passenger_with_no_gate_standing_still_pings_once(self):
        """CONTROL for e2, and the one that matters: suppressing the ping must
        not suppress the FIRST one. A run with nothing standing must still
        reach him."""
        drove("resolve-logs attach")
        self.ready_passenger()
        pings = self.counting_notify()
        result = self.resolve_logs("refresh", "--parent", "parent")
        self.assertEqual(result.returncode, 0, result.stderr)
        sent = pings.read_text().splitlines() if pings.exists() else []
        self.assertEqual(len(sent), 1,
                         "a genuinely new coverage gate must ping exactly "
                         "once: %r" % sent)

    def test_f_the_unrelated_gate_is_not_destroyed_by_the_attach(self):
        """CONTROL. The refusal existed for a real reason and that reason
        stands: the captain's open question must survive."""
        drove("resolve-logs attach", "log.sh")
        self.scope_gate_on_parent()
        self.run_log()
        pending = json.loads((self.parent / "pending.json").read_text())
        self.assertEqual(pending["kind"], "scope",
                         "the attach must not overwrite an unrelated gate")
        self.assertIn("Approve the scope change?", pending["questions"])
        self.assertIs(self.read().get("awaitingHuman"), True)

    def test_g_the_way_out_is_real_and_reachable(self):
        """A refusal whose way-out is false or unreachable is a stall. Answer
        the unrelated gate, then run the named command, and the coverage gate
        must actually appear."""
        drove("resolve-logs attach", "log.sh")
        self.scope_gate_on_parent()
        before = self.mission_ids()
        self.run_log()
        mid = next(iter(self.mission_ids() - before))
        (self.parent / "pending.json").unlink()
        state = self.read()
        state.pop("awaitingHuman", None)
        state.pop("pendingQuestion", None)
        self.write(self.parent / "state.json", state)
        result = self.resolve_logs("refresh", "--parent", "parent")
        self.assertEqual(result.returncode, 0, result.stderr)
        pending = json.loads((self.parent / "pending.json").read_text())
        self.assertIn(pending["kind"], ("reverify", "reverify-blocked"))
        self.assertIn(mid, "\n".join(pending["questions"]))

    # ======================================================================
    # F71a — reconcile runs at the stage where bases move
    # ======================================================================
    def run_sh(self, *args):
        return subprocess.run(
            ["bash", str(SKILLS / "lcars-run/run.sh"), *args],
            cwd=self.repo, env=self.env, text=True, capture_output=True)

    def staged(self, stage):
        state = self.read()
        state["stage"] = stage
        self.write(self.parent / "state.json", state)

    def test_h_reconcile_runs_at_implement(self):
        drove("run.sh reconcile")
        self.staged("implement")
        result = self.run_sh("reconcile", "--mission", "parent")
        out = result.stdout + result.stderr
        self.assertNotIn("not 'verify'", out,
                         "`implement` IS the stage where bases move, and "
                         "reconcile is the one verb built for a moved base:\n" + out)

    def test_h2_a_reconcile_at_implement_does_not_file_a_verify_stage_gate(self):
        """Widening the stage must not introduce a NEW untruth. A gate raised by
        a reconcile at `implement` must be filed at `implement` and must not add
        `lcars:verify` to an issue that still carries `lcars:implement`."""
        drove("run.sh reconcile")
        self.staged("implement")
        state = self.read()
        state.pop("prUrl", None)
        state["githubIssue"] = 7
        self.write(self.parent / "state.json", state)
        # Move the base ahead of the mission branch, for real.
        (self.repo / "base-moved.txt").write_text("x\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "main moves ahead of the mission branch")
        labels = Path(self.tmp.name) / "labels.log"
        gh = Path(self.tmp.name) / "gh-labels"
        gh.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >>"%s"\nexit 0\n'
                      % ("$*", labels))
        gh.chmod(0o755)
        env = dict(self.env, LCARS_GH_BIN=str(gh), LCARS_RECONCILE_MAX="0")
        result = subprocess.run(
            ["bash", str(SKILLS / "lcars-run/run.sh"),
             "reconcile", "--mission", "parent"],
            cwd=self.repo, env=env, text=True, capture_output=True)
        out = result.stdout + result.stderr
        self.assertIn("RECONCILE: escalated", out,
                      "the rig did not reach the escalation path:\n" + out)
        pending = json.loads((self.parent / "pending.json").read_text())
        self.assertEqual(pending.get("stage"), "implement",
                         "the gate must be filed at the Stage the Mission is "
                         "actually at:\n%r" % pending)
        written = labels.read_text() if labels.exists() else ""
        self.assertNotIn("lcars:verify", written,
                         "an implementing Mission must not be labelled "
                         "lcars:verify:\n" + written)
        self.assertIn("lcars:implement", written, written)

    def test_h3_the_escalation_names_a_door_that_is_not_refused(self):
        """S469 FIX ROUND 1. The escalation printed `respond_hint` -- the RAW
        `bash .../respond.sh answer ...` -- and a fresh tester ran it EXACTLY AS
        PRINTED in this rig (which is ECH-controlled: `init` minted a real job
        record above) and got "ECH authority: missing caller identity ...
        Re-run the SAME command through the ECH". The text is pre-existing; it
        is NEWLY REACHABLE because this session permits `reconcile` at
        `implement`, and this is the session whose stated point is that a stuck
        Mission has a way forward."""
        drove("run.sh reconcile")
        self.staged("implement")
        state = self.read()
        state.pop("prUrl", None)
        state["githubIssue"] = 7
        self.write(self.parent / "state.json", state)
        (self.repo / "base-moved.txt").write_text("x\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "main moves ahead of the mission branch")
        env = dict(self.env, LCARS_RECONCILE_MAX="0")
        result = subprocess.run(
            ["bash", str(SKILLS / "lcars-run/run.sh"),
             "reconcile", "--mission", "parent"],
            cwd=self.repo, env=env, text=True, capture_output=True)
        out = result.stdout + result.stderr
        self.assertIn("RECONCILE: escalated", out,
                      "the rig did not reach the escalation path:\n" + out)
        self.assertIn("lcars-ech exec lcars-respond/respond.sh answer "
                      "--mission parent", out,
                      "under ECH authority the RAW respond.sh form is REFUSED; "
                      "the escalation must print the door:\n" + out)
        self.assertNotIn("bash " + str(SKILLS / "lcars-respond/respond.sh"), out,
                         "the RAW respond.sh form is the one that was refused; "
                         "it must not still be printed:\n" + out)

    def test_i_reconcile_still_refuses_at_a_stage_with_no_base_to_move(self):
        """CONTROL. Widening the guard must not open it."""
        drove("run.sh reconcile")
        self.staged("plan")
        result = self.run_sh("reconcile", "--mission", "parent")
        out = result.stdout + result.stderr
        self.assertIn("stage 'plan'", out,
                      "a stage with nothing to reconcile must still refuse:\n" + out)
        # S469 FIX ROUND 1 — AND IT MUST OFFER A WAY OUT. This asserted ONLY the
        # string "stage 'plan'", which a refusal that names the stage and hands
        # over nothing satisfies perfectly -- so the control passed on exactly
        # the dead end row 62 exists to remove. A refusal is half a refusal
        # without a runnable next step, and the step is printed through the
        # ECH door because this rig is ECH-controlled and the raw `drive` form
        # enters the build boundary (`lcars_ech_pickup`), so it would be refused.
        self.assertIn("WHAT TO RUN INSTEAD", out,
                      "a refusal with no way out is the dead end this row "
                      "exists to remove:\n" + out)
        self.assertIn("lcars-ech exec lcars-run/run.sh drive --mission parent",
                      out,
                      "name the verb that runs the Stage this Mission IS at, "
                      "through the door that is not refused:\n" + out)

    # ======================================================================
    # F80 — the sanctioned re-open works from the checkout LCARS itself cuts
    # ======================================================================
    def seed_reopenable_ticket(self):
        self.write(self.parent / "approved-plan.json", [
            {"id": "t-001", "relevantFiles": ["src/a.ts"],
             "testFiles": ["src/a.test.ts"]},
            {"id": "t-002", "relevantFiles": ["src/b.ts"],
             "testFiles": ["src/b.test.ts"]},
        ])
        ticket = self.parent / "tickets/t-001"
        ticket.mkdir(parents=True)
        (ticket / ".commit-base").write_text(self.git("rev-parse", "HEAD"))
        return ticket

    def work_order(self, root):
        return subprocess.run(
            ["python3", str(SKILLS / "lcars-run/work-order.py"),
             "reopen", str(self.parent), "t-001", str(root)],
            cwd=self.repo, env=self.env, text=True, capture_output=True)

    def test_j_reopen_works_on_a_detached_head_at_the_mission_tip(self):
        drove("work-order.py reopen")
        ticket = self.seed_reopenable_ticket()
        worktree = Path(self.tmp.name) / "wt"
        tip = self.git("rev-parse", "lcars/parent").strip()
        self.git("worktree", "add", "-q", "--detach", str(worktree), tip)
        self.addCleanup(lambda: subprocess.run(
            ["git", "-C", str(self.repo), "worktree", "remove", "--force",
             str(worktree)], capture_output=True))
        result = self.work_order(worktree)
        out = result.stdout + result.stderr
        self.assertNotIn("exit status 128", out,
                         "git's own rc is not a sentence a reader can act on:\n" + out)
        self.assertEqual(result.returncode, 0,
                         "a DETACHED checkout at the Mission branch TIP is the "
                         "shape LCARS's own ticket worktrees have by design:\n" + out)
        self.assertTrue((ticket / "reopen-base").is_file())

    def test_k_reopen_off_the_tip_refuses_in_a_sentence(self):
        """CONTROL. Off the tip is still refused -- but with a sentence, never
        a git return code."""
        drove("work-order.py reopen")
        self.seed_reopenable_ticket()
        (self.repo / "drift.txt").write_text("x\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "ahead of the mission branch")
        worktree = Path(self.tmp.name) / "wt2"
        self.git("worktree", "add", "-q", "--detach", str(worktree), "main")
        self.addCleanup(lambda: subprocess.run(
            ["git", "-C", str(self.repo), "worktree", "remove", "--force",
             str(worktree)], capture_output=True))
        result = self.work_order(worktree)
        out = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("exit status 128", out, out)
        self.assertIn("lcars/parent", out,
                      "the refusal must name the branch whose tip it wanted:\n" + out)
        # S469 FIX ROUND 1 — AND A ROUTE BACK. This asserted only the branch
        # name, so it passed on a refusal that named both sides correctly (the
        # F80 fix) and gave a seat nothing to run -- with every other route
        # already closed, which is how this fault cost the ECH 17 hand-resolved
        # conflicts. Both printed routes are read-first and neither can lose the
        # uncommitted edit the seat is here to declare.
        self.assertIn("THE WAY BACK", out, out)
        tip = self.git("rev-parse", "lcars/parent").strip()
        self.assertIn("worktree list", out,
                      "name how to FIND the checkout that is at the tip:\n" + out)
        self.assertIn("checkout --detach " + tip, out,
                      "name how to move THIS checkout onto the tip, with the "
                      "commit resolved, not described:\n" + out)

    # ======================================================================
    # F75 — status names the answer channel that works
    # ======================================================================
    def ech(self, *args, log_script=None):
        env = dict(self.env)
        env["LCARS_ECH_CWD"] = str(self.repo)
        env["LCARS_LOG_SCRIPT"] = log_script or str(SKILLS / "lcars-log/log.sh")
        return subprocess.run(
            ["bash", str(SKILLS / "lcars-eeh/ech.sh"), *args],
            cwd=self.repo, env=env, text=True, capture_output=True,
            stdin=subprocess.DEVNULL)

    def seed_autopilot(self, questions):
        """Inject open questions into the REAL job record `init` minted, exactly
        the way `write_pending`/`land` record one. Injected rather than driven
        because the plumbing that raises a question is not what F75 is about."""
        path = self.repo / ".git/lcars/autopilot.json"
        record = json.loads(path.read_text())
        record["questions"] = questions
        record["pending"] = dict(list(questions.values())[0])
        path.write_text(json.dumps(record, indent=2) + "\n")

    def test_l_status_names_the_channel_that_changes_the_mission(self):
        drove("ech.sh status")
        state = self.read()
        state["awaitingHuman"] = True
        state["pendingQuestion"] = "Which label wins?"
        self.write(self.parent / "state.json", state)
        self.write(self.parent / "pending.json", {
            "stage": "verify", "kind": "verify",
            "questions": ["Which label wins?"]})
        self.seed_autopilot({"q1": {"id": "q1", "mission": "parent",
                                    "what": "Which label wins?", "raisedAt": 1}})
        result = self.ech("status")
        out = result.stdout + result.stderr
        self.assertIn("respond.sh answer", out,
                      "`answered` records in the run ledger and changes NOTHING "
                      "on the Mission; status must name the channel that "
                      "works:\n" + out)
        self.assertIn("parent", out)

    def test_m_a_run_wide_question_still_names_the_run_ledger_verb(self):
        """CONTROL. A question with no Mission behind it has no Mission gate to
        clear, so `answered <id>` is the right and only channel for it."""
        drove("ech.sh status")
        self.seed_autopilot({"q1": {"id": "q1", "mission": "-",
                                    "what": "Which engine tonight?", "raisedAt": 1}})
        result = self.ech("status")
        out = result.stdout + result.stderr
        self.assertIn("answered", out, out)
        self.assertNotIn("respond.sh answer --mission -", out,
                         "a run-wide question has no Mission to answer against:\n" + out)
        # And it must say WHY the ledger verb is the whole answer here, not fall
        # through to a sentence about a Mission record that was never named.
        # (Without this the run-level arm could be removed and nothing would go
        # red — measured: ablation A12 reddened nothing until this line existed.)
        self.assertIn("run-level", out,
                      "a run-wide question must be named as run-level, not "
                      "reported as a Mission whose record cannot be read:\n" + out)
        self.assertNotIn("no readable Mission record for -", out, out)

    def test_n_a_scope_gate_is_never_handed_a_command_that_refuses_it(self):
        """CONTROL, and it is row 62's S456 scar: the inbox handed the captain
        `respond.sh answer` for a `scope` gate twice, at 2am and 4:45am, and
        nothing moved."""
        drove("ech.sh status")
        self.scope_gate_on_parent()
        self.seed_autopilot({"q1": {"id": "q1", "mission": "parent",
                                    "what": "Approve the scope change?",
                                    "raisedAt": 1}})
        result = self.ech("status")
        out = result.stdout + result.stderr
        self.assertNotIn("respond.sh answer --mission parent", out,
                         "`respond.sh answer` is REFUSED on a scope gate; "
                         "status must not hand it over:\n" + out)

    # ======================================================================
    # S469 FIX ROUND 1 / F71b — DELIVERED IS NOT THE SAME AS LEGIBLE
    # ======================================================================
    def test_o_the_coverage_reaches_the_inbox_as_LINES_he_can_read(self):
        """F71b genuinely delivers: the coverage reaches `lcars answer`'s inbox
        beside the captain's own question, verified end to end. But the coverage
        is MULTI-LINE and `read_questions()` in both answer.sh and respond.sh
        decoded only `\\"` and `\\\\`, never `\\n` -- so he saw ONE long line with
        literal escapes in it and the commands inside it (`lcars approve
        parent`, `lcars feedback ...`) buried mid-sentence. Pre-existing
        renderer, newly routed through it by this session. His standing rule is
        that the evidence must be something he can READ."""
        drove("log.sh", "resolve-logs attach", "answer.sh inbox")
        self.scope_gate_on_parent()
        before = self.mission_ids()
        filed = self.run_log()
        new = self.mission_ids() - before
        self.assertEqual(len(new), 1, filed.stdout + filed.stderr)
        mid = next(iter(new))
        recorded = json.loads((self.parent / "pending.json").read_text())
        coverage = [q for q in recorded["questions"] if "Passenger Verify" in q]
        self.assertEqual(len(coverage), 1,
                         "the rig did not append the coverage: %r" % recorded)
        self.assertIn("\n", coverage[0],
                      "this test is pointless unless the recorded coverage is "
                      "genuinely multi-line: %r" % coverage[0])
        inbox = subprocess.run(
            ["bash", str(SKILLS / "lcars-answer/answer.sh")],
            cwd=self.repo, env=self.env, text=True, capture_output=True)
        out = inbox.stdout + inbox.stderr
        self.assertIn(mid, out, "DELIVERY FAILURE -- the inbox never shows "
                                "it:\n" + out)
        self.assertIn("Approve the scope change?", out,
                      "the captain's own question must survive:\n" + out)
        self.assertNotIn("\\n", out,
                         "he is being shown literal \\n escapes instead of "
                         "line breaks:\n" + out)
        # THE COMMANDS ARE ON THEIR OWN LINES, which is the whole point: he
        # copies them. Asserted as whole lines, not as substrings of a paragraph.
        lines = [line.strip() for line in out.splitlines()]
        self.assertTrue(
            any(line.startswith("Approve parent + verified passengers together:")
                for line in lines),
            "the approve command must start a line of its own:\n" + out)
        self.assertTrue(
            any(line.startswith("Send ONE passenger back:") for line in lines),
            "the send-back command must start a line of its own:\n" + out)

    # ======================================================================
    # S469 FIX ROUND 1 — THE CLOCK FENCE, ATTRIBUTED TO WHAT ACTUALLY PREVENTS
    # ======================================================================
    def test_p_the_preventive_clock_fence_is_the_one_that_refuses(self):
        """⛔ THE GUARD IS DETECTIVE, NOT PREVENTIVE, and the first draft of
        this suite's notes and of its register row credited
        `clock_safety.guard_real_clocks()` with making the 130-plist incident
        unrepeatable. It does not: it registers `addModuleCleanup`, snapshots
        before, compares after and raises at tearDownModule -- a fresh tester
        proved twice that the offending plist is WRITTEN, the test reports `ok`,
        and only then does the module error. It cannot stop a 131st plist; it
        can only make one impossible to miss.

        WHAT ACTUALLY PREVENTS is at HEAD and is not this session's code:
        `skills/lcars-eeh/heartbeat-clock.py`'s `permit_agent_write()` and
        `permit_crontab_write()` (S460) REFUSE a write to the real
        `~/Library/LaunchAgents` whenever `LCARS_CLOCK_SUITE_ACTIVE=1`. So the
        line that closes the hole is the one asserted here. This test exists so
        that deleting it from setUp cannot go green, and so the next reader of
        this file is told which line is load-bearing."""
        self.assertEqual(self.env.get("LCARS_CLOCK_SUITE_ACTIVE"), "1",
                         "the PREVENTIVE fence is LCARS_CLOCK_SUITE_ACTIVE=1 -- "
                         "heartbeat-clock.py REFUSES a real-clock write under "
                         "it. The module guard only observes.")
        guard = SKILLS / "lcars-eeh/heartbeat-clock.py"
        self.assertTrue(guard.is_file(), "PROOF SURFACE MISSING: " + str(guard))
        text = guard.read_text()
        for needed in ("LCARS_CLOCK_SUITE_ACTIVE",
                       "def permit_agent_write", "def permit_crontab_write"):
            self.assertIn(needed, text,
                          "the refusal this suite relies on is gone from "
                          "%s: %s" % (guard, needed))
        # AND THE DETECTIVE GUARD MUST BE WATCHING THE REAL HOME. It honours an
        # ambient LCARS_CLOCK_GUARD_HOME; pointed at a redirected home it would
        # observe the wrong directory (it does relabel its output, so it is not
        # silent -- but a fence that can be aimed elsewhere by the environment
        # that invoked it is not a fence). setUpModule clears it.
        self.assertIsNone(os.environ.get("LCARS_CLOCK_GUARD_HOME"),
                          "the module guard is watching a REDIRECTED home, so "
                          "it is not watching the captain's.")

    # ======================================================================
    # THE RIG MAY NOT BE ABSENT QUIETLY
    # ======================================================================
    def test_zzz_every_declared_proof_surface_was_exercised(self):
        missing = SURFACES - EXERCISED
        self.assertEqual(missing, set(),
                         "THIS SUITE WENT GREEN WITHOUT EXERCISING: "
                         + ", ".join(sorted(missing))
                         + " -- a suite that greens without driving the thing "
                           "it exists to drive is worthless.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
