"""Job authority through the shipped CLI, with real git and local forge equipment."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule
import shutil
import sys
import time
import pty
import re

from importlib.util import module_from_spec, spec_from_file_location

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = Path(os.environ.get("LCARS_AUTH_PRODUCT", ROOT))
spec = spec_from_file_location("brief_equipment", ROOT / "tests/lib/lcars-brief.test.py")
brief = module_from_spec(spec)
spec.loader.exec_module(brief)


class WorkOrder(unittest.TestCase):
    def setUp(self):
        Path(os.environ["TMPDIR"]).mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"], prefix="order-")
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.tmp = self.home / "tmp"
        self.tmp.mkdir()
        self.repo = self.home / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Authority test")
        self.git("config", "user.email", "test@example.invalid")
        (self.repo / "seed").write_text("base\n")
        self.git("add", "seed")
        self.git("commit", "-qm", "base")
        self.base = self.git("rev-parse", "HEAD")
        self.origin()
        self.git("branch", "lcars/m-order")
        self.lcars = self.repo / ".git/lcars"
        self.mission = self.lcars / "missions/m-order"
        self.mission.mkdir(parents=True)
        self.state = self.mission / "state.json"
        self.state.write_text(json.dumps({
            "id": "m-order", "title": "Deliver notes", "type": "feature",
            "stage": "verify", "branch": "lcars/m-order", "base": "main",
            "prUrl": "https://example.invalid/pull/1", "prNumber": 1,
        }, indent=2))
        (self.mission / "prd.md").write_text("# Notes\nPersist notes.\n")
        self.config = self.lcars / "config.json"
        self.config.write_text('{"testCommand":"true","prReviewers":[],"numberOne":{"enabled":false}}')
        self.ap = self.lcars / "autopilot.json"
        self.ap.write_text(json.dumps({
            "scope": ["M0"], "missions": {"M0": {"id": "m-order"}}, "drivers": {},
            "testCommand": "true", "liveChecks": {"m-order": {"verdict": "pass"}},
        }))
        self.fake = self.home / "fake"
        self.fake.write_text("#!/usr/bin/env bash\nexit 0\n")
        self.fake.chmod(0o755)
        self.cron_table = self.home / "cron-table"
        self.cron_table.write_text(f"* * * * * true # LCARS-ECH {self.repo}\n")
        self.cron = self.home / "crontab"
        self.cron.write_text("""#!/usr/bin/env python3
import os, sys
from pathlib import Path
table = Path(os.environ["TEST_CRON_TABLE"])
if sys.argv[1:] == ["-l"]:
    print(table.read_text(), end="")
elif sys.argv[1:] == ["-"]:
    table.write_text(sys.stdin.read())
else:
    sys.exit(1)
""")
        self.cron.chmod(0o755)
        self.bins = self.home / "bin"
        self.bins.mkdir()
        mktemp = self.bins / "mktemp"
        mktemp.write_text("""#!/usr/bin/env bash
if [ "$#" -eq 0 ] || { [ "$#" -eq 1 ] && [ "$1" = -d ]; }; then
  exec /usr/bin/mktemp "$@" "${TMPDIR:?}/tmp.XXXXXX"
fi
exec /usr/bin/mktemp "$@"
""")
        mktemp.chmod(0o755)
        self.shim_log = self.home / "engine-shims.log"
        self.addCleanup(self.count_shims)

    engine_calls = 0
    model_calls = 0

    def count_shims(self):
        rows = self.shim_log.read_text().splitlines() if self.shim_log.exists() else []
        WorkOrder.engine_calls += len(rows)
        WorkOrder.model_calls += sum("--model" in row for row in rows)

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", str(self.repo), *args], text=True,
            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, timeout=10).strip()

    def command(self, script, *args, terminal=False, **env):
        master, slave = pty.openpty() if terminal else (None, subprocess.DEVNULL)
        try:
            return subprocess.run(
                ["bash", str(PRODUCT / script), *map(str, args)], cwd=self.repo,
                env=dict(os.environ, TMPDIR=str(self.tmp),
                         LCARS_ECH_CWD=str(self.repo),
                         LCARS_GH_BIN=str(self.fake), LCARS_NOTIFY=str(self.fake),
                         LCARS_CRONTAB_BIN=str(self.cron),
                         TEST_CRON_TABLE=str(self.cron_table),
                         LCARS_XO_SCRIPT=str(self.fake), LCARS_VERSION_CHECK="0",
                         LCARS_OWNER_ENFORCE="0", LCARS_XO_ENFORCE="0",
                         LCARS_MERGE_RETRIES="1", LCARS_MERGE_RETRY_SLEEP="0",
                         PATH=str(self.bins) + ":" + str(ROOT / "tests/lib/shims/deploy-watcher") + ":" + os.environ["PATH"],
                         LCARS_DRIVE_SHIM_LOG=str(self.shim_log)) | env,
                text=True, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, stdin=slave, timeout=40)
        finally:
            if terminal:
                os.close(slave)
                os.close(master)

    def test_captain_at_terminal_without_assistant_context_merges_without_identity(self):
        self.prepare_tip()
        self.ap.unlink()
        log = self.home / "forge.jsonl"
        terminal = self.home / "captain-terminal"
        terminal.write_text("""#!/usr/bin/env bash
[ -t 0 ] || exit 99
printf 'CAPTAIN TERMINAL\\n'
exec bash "$@"
""")
        result = self.command(terminal, PRODUCT / "skills/lcars-approve/approve.sh",
                              "--mission", "m-order", terminal=True,
                              LCARS_ECH_AS="", LCARS_ECH_CALLER="",
                              LCARS_GH_BIN=str(self.forge()), FORGE_LOG=str(log),
                              LCARS_RUN_SCRIPT=str(self.fake))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("CAPTAIN TERMINAL", result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.tip)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "done")
        self.assertIn('["pr", "merge"', log.read_text())

    def anonymous_approval(self, route="approve"):
        log = self.home / "forge.jsonl"
        env = dict(LCARS_ECH_AS="", LCARS_ECH_CALLER="",
                   LCARS_GH_BIN=str(self.forge()), FORGE_LOG=str(log),
                   LCARS_RUN_SCRIPT=str(self.fake),
                   LCARS_APPROVE_SCRIPT=str(PRODUCT / "skills/lcars-approve/approve.sh"))
        if route == "inbox":
            return self.command("skills/lcars-answer/answer.sh", "approve",
                                "--mission", "m-order", **env)
        if route == "web":
            dispatch = self.home / "web-dispatch"
            dispatch.write_text(f"""#!/usr/bin/env bash
python3 - <<'PY'
import os, sys
sys.path.insert(0, {str(ROOT / "web")!r})
from lcars_serve.actions import Actions
class JoinedActions(Actions):
    def _spawn(self, *args, **kwargs):
        self.child = super()._spawn(*args, **kwargs)
        return self.child
actions = JoinedActions(os.getcwd(),
                        {{"approve": os.environ["LCARS_APPROVE_SCRIPT"]}},
                        gh_bin=os.environ["LCARS_GH_BIN"])
actions.verify("m-order", "approve")
try:
    code = actions.child.wait(timeout=35)
finally:
    if actions.child.poll() is None:
        actions.child.kill()
        actions.child.wait()
from pathlib import Path
print(Path(".git/lcars/logs/spawn-approve-m-order.log").read_text())
raise SystemExit(code)
PY
""")
            return self.command(dispatch, **env)
        args = ["--mission", "m-order"]
        if route == "reapprove":
            args.append("--reapprove")
        return self.command("skills/lcars-approve/approve.sh", *args, **env)

    def assert_anonymous_refused(self, route="approve"):
        before = self.state.read_text()
        order_before = self.ap.read_text() if self.ap.exists() else None
        result = self.anonymous_approval(route)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("missing caller identity", result.stdout)
        self.assertEqual(self.state.read_text(), before)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.ap.read_text() if self.ap.exists() else None, order_before)
        log = self.home / "forge.jsonl"
        calls = [json.loads(row) for row in log.read_text().splitlines()] if log.exists() else []
        if route == "web":
            self.assertTrue(all(call[:2] == ["pr", "view"] for call in calls), calls)
        else:
            self.assertEqual(calls, [], "anonymous approval reached the forge")
        return result

    def anonymous_order_route(self, route):
        self.prepare_tip()
        if route == "reapprove":
            data = json.loads(self.state.read_text())
            data.update(reconcileStatus="awaiting-reapprove", awaitingHuman=True)
            self.state.write_text(json.dumps(data, indent=2))
        for policy in ("merge", "wait", "invalid", None, "absent"):
            with self.subTest(policy=policy):
                self.order(policy)
                if policy == "absent":
                    data = json.loads(self.ap.read_text())
                    del data["workOrder"]["merge_policy"]
                    self.ap.write_text(json.dumps(data))
                    (self.mission / "work-order.json").write_text(
                        json.dumps(data["workOrder"]))
                self.assert_anonymous_refused(route)

    def test_anonymous_work_order_normal_approve_refuses_before_mutation(self):
        self.anonymous_order_route("approve")

    def test_anonymous_work_order_reapprove_refuses_before_mutation(self):
        self.anonymous_order_route("reapprove")

    def test_anonymous_work_order_inbox_approve_refuses_before_mutation(self):
        self.anonymous_order_route("inbox")

    def test_anonymous_work_order_web_dispatch_refuses_before_mutation(self):
        self.anonymous_order_route("web")

    def test_legacy_no_order_noninteractive_captain_approval_still_merges(self):
        self.prepare_tip()
        result = self.anonymous_approval()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.tip)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "done")

    def test_anonymous_mission_bound_order_without_active_record_refuses(self):
        self.order("merge")
        self.prepare_tip()
        self.ap.unlink()
        self.assert_anonymous_refused()

    def test_anonymous_unattended_driver_without_order_refuses(self):
        self.prepare_tip()
        data = json.loads(self.ap.read_text())
        data["drivers"] = {"m-order": {"startedAt": "2026-12-05", "pid": ""}}
        self.ap.write_text(json.dumps(data))
        self.assert_anonymous_refused()

    def test_anonymous_malformed_context_fails_closed_with_repair_guidance(self):
        self.prepare_tip()
        for record in ("{", "[]", '{"drivers":null}', '{"workOrder":null}',
                       '{"workOrder":{}}'):
            with self.subTest(record=record):
                self.ap.write_text(record)
                self.assert_anonymous_refused()
        self.ap.unlink()
        (self.mission / "work-order.json").write_text("{")
        result = self.anonymous_approval()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("missing caller identity", result.stdout)
        self.assertIn("repair the recorded context", result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertFalse((self.home / "forge.jsonl").exists())

    def test_anonymous_unreadable_context_is_not_treated_as_absent(self):
        self.prepare_tip()
        self.ap.unlink()
        for context in (self.ap, self.mission / "work-order.json"):
            context.symlink_to("missing-record")
            result = self.assert_anonymous_refused()
            self.assertIn("repair the recorded context", result.stdout)
            context.unlink()

    def test_permission_is_explicit_and_job_scoped_not_a_standing_default(self):
        data = brief.fields()
        fields = self.home / "fields.json"
        fields.write_text(json.dumps(data))
        result = self.command("skills/lcars-brief/brief.sh", "assemble", fields)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("this work order only", result.stdout)
        self.assertIn("a run can last days", result.stdout)
        order = fields.with_suffix(".work-order.json")
        self.assertEqual(json.loads(order.read_text())["merge_policy"], "wait")

        answers = self.home / "answers.json"
        answers.write_text('{"merge_policy":"merge"}')
        refused = self.command("skills/lcars-brief/brief.sh", "defaults", "set", answers)
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        del data["merge_policy"]
        fields.write_text(json.dumps(data))
        refused = self.command("skills/lcars-brief/brief.sh", "assemble", fields)
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("merge_policy", refused.stdout)

    def order(self, policy):
        data = json.loads(self.ap.read_text())
        data["workOrder"] = {"id": "job-one", "merge_policy": policy,
                             "ceiling_policy": "ask"}
        self.ap.write_text(json.dumps(data))
        (self.mission / "work-order.json").write_text(json.dumps(data["workOrder"]))
        return data

    def orphan_binding(self):
        data = self.order("merge")
        old = dict(data["workOrder"])
        del old["ceiling_policy"]
        (self.mission / "work-order.json").write_text(json.dumps(old))
        return data, old

    def migrate_bindings(self, *args, **env):
        return self.command("skills/lcars-eeh/ech.sh", "migrate-bindings",
                            "--field", "ceiling_policy", *args, **env)

    def test_migrate_bindings_previews_explicit_fill_records_and_is_idempotent(self):
        data, old = self.orphan_binding()
        binding = self.mission / "work-order.json"
        ledger = self.lcars / "decisions.jsonl"
        ledger.write_text('{"event":"existing decision","ts":1}\n')
        before = self.ap.read_bytes(), self.state.read_bytes(), binding.read_bytes()
        preview = self.migrate_bindings()
        self.assertEqual(preview.returncode, 0, preview.stdout)
        self.assertIn("ceiling_policy", preview.stdout)
        self.assertIn('"ask"', preview.stdout)
        self.assertIn("missions/m-order/work-order.json", preview.stdout)
        self.assertIn("<absent>", preview.stdout)
        self.assertEqual((self.ap.read_bytes(), self.state.read_bytes(),
                          binding.read_bytes()), before)
        self.assertEqual(ledger.read_text(), '{"event":"existing decision","ts":1}\n')
        self.assertNotEqual(self.authority("bind").returncode, 0)
        result = self.migrate_bindings("--apply", "--by", "Captain Test")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertLess(result.stdout.index("<absent>"), result.stdout.index("Migrated"))
        self.assertEqual(json.loads(binding.read_text()), data["workOrder"])
        self.assertEqual((self.ap.read_bytes(), self.state.read_bytes()), before[:2])
        self.assertEqual(self.authority("bind").returncode, 0)
        self.assertEqual(self.authority(action="approve").returncode, 0)
        rows = ledger.read_text().splitlines()
        self.assertEqual(rows[0], '{"event":"existing decision","ts":1}')
        self.assertEqual(len(rows), 2)
        event = json.loads(rows[1])
        self.assertEqual(event["event"], "work-order-bindings-migration")
        self.assertEqual(event["by"], "Captain Test")
        self.assertIsInstance(event["ts"], int)
        self.assertGreater(event["ts"], 0)
        self.assertEqual(event["workOrder"], "job-one")
        self.assertEqual(event["field"], "ceiling_policy")
        self.assertEqual(event["bindings"], [{
            "path": "missions/m-order/work-order.json",
            "old": old, "new": data["workOrder"],
        }])
        after = binding.read_bytes(), ledger.read_bytes()
        again = self.migrate_bindings("--apply", "--by", "Captain Test")
        self.assertEqual(again.returncode, 0, again.stdout)
        self.assertIn("No bindings need migration", again.stdout)
        self.assertEqual((binding.read_bytes(), ledger.read_bytes()), after)

    def migration_snapshot(self):
        return {str(path.relative_to(self.lcars)): path.read_bytes()
                for path in self.lcars.rglob("*") if path.is_file()}

    def test_migrate_bindings_refuses_live_driver_before_any_writes(self):
        self.orphan_binding()
        child = self.lcars / "missions/z-child"
        child.mkdir()
        (child / "state.json").write_text(json.dumps({
            "id": "z-child", "parentMission": "m-order", "stage": "implement"}))
        (child / "work-order.json").write_bytes(
            (self.mission / "work-order.json").read_bytes())
        driver = subprocess.Popen(["sleep", "30"])
        try:
            lock = child / "driver.lock"
            lock.mkdir()
            (lock / "pid").write_text(str(driver.pid))
            proposal = self.home / "split.json"
            proposal.write_text("[]")
            correction = self.command(
                "skills/lcars-run/run.sh", "correct-ticket", "--mission", "z-child",
                "--ticket", "t-001", "--plan", proposal)
            self.assertNotEqual(correction.returncode, 0, correction.stdout)
            self.assertIn("a driver is running", correction.stdout)
            before = self.migration_snapshot()
            result = self.migrate_bindings("--apply", "--by", "Captain Test")
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("a driver is running", result.stdout)
            self.assertIn("z-child", result.stdout)
            self.assertIn("pause", result.stdout)
            self.assertEqual(self.migration_snapshot(), before)
            self.assertIsNone(driver.poll(), "migration stopped the live driver")
        finally:
            driver.terminate()
            driver.wait(timeout=5)

    def test_migrate_bindings_succeeds_without_live_driver(self):
        data, _ = self.orphan_binding()
        result = self.migrate_bindings("--apply", "--by", "Captain Test")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads((self.mission / "work-order.json").read_text()),
                         data["workOrder"])
        self.assertEqual(self.authority("bind").returncode, 0)

    def printed_migration_commands(self):
        refused = self.authority("bind")
        self.assertNotEqual(refused.returncode, 0, refused.stdout)
        self.assertIn("no permission inherited", refused.stdout)
        commands = re.findall(r"`(lcars-ech migrate-bindings [^`]+)`", refused.stdout)
        self.assertTrue(commands, refused.stdout)
        return commands

    def test_orphan_binding_refusal_names_migration(self):
        self.orphan_binding()
        before = self.migration_snapshot()
        commands = self.printed_migration_commands()
        self.assertTrue(any("--apply" not in command for command in commands), commands)
        self.assertTrue(any("--apply" in command for command in commands), commands)
        self.assertEqual(self.migration_snapshot(), before)

    def test_orphan_binding_printed_migration_command_clears_lockup(self):
        self.orphan_binding()
        commands = self.printed_migration_commands()
        prefix = self.home / "install"
        path = str(prefix / "bin") + ":" + os.environ["PATH"]
        installed = self.command("install.sh", LCARS_INSTALL_PREFIX=str(prefix), PATH=path)
        self.assertEqual(installed.returncode, 0, installed.stdout)
        command = next(command for command in commands if "--apply" in command)
        script = self.home / "printed-migration"
        script.write_text("#!/usr/bin/env bash\n" + command + "\n")
        result = self.command(script, LCARS_INSTALL_PREFIX=str(prefix), PATH=path)
        self.assertEqual(result.returncode, 0, command + "\n" + result.stdout)
        self.assertEqual(self.authority("bind").returncode, 0)
        self.assertEqual(self.authority(action="approve").returncode, 0)

    def test_migrate_bindings_refuses_other_grants_before_touching_any_binding(self):
        for difference in ({"id": "another-job"}, {"merge_policy": "wait"},
                           {"extra": "not the same grant"}, {"endedAt": 123}):
            with self.subTest(difference=difference):
                data, old = self.orphan_binding()
                child = self.lcars / "missions/z-child"
                child.mkdir(exist_ok=True)
                (child / "state.json").write_text(json.dumps({
                    "id": "z-child", "parentMission": "m-order", "stage": "verify"}))
                (child / "work-order.json").write_text(json.dumps(old | difference))
                before = self.migration_snapshot()
                for args in ((), ("--apply", "--by", "Captain Test")):
                    result = self.migrate_bindings(*args)
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    self.assertIn("not otherwise the same grant", result.stdout)
                    self.assertIn("z-child", result.stdout)
                    self.assertEqual(self.migration_snapshot(), before)

    def test_migrate_bindings_never_overwrites_an_existing_permission(self):
        for value in ("park", None, "", False, [], {"policy": "ask"}):
            with self.subTest(value=value):
                data, old = self.orphan_binding()
                old["ceiling_policy"] = value
                (self.mission / "work-order.json").write_text(json.dumps(old))
                before = self.migration_snapshot()
                result = self.migrate_bindings("--apply", "--by", "Captain Test")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("ceiling_policy already exists", result.stdout)
                self.assertIn("will not overwrite", result.stdout)
                self.assertEqual(self.migration_snapshot(), before)

    def test_migrate_bindings_refuses_undeclared_or_nonpermission_fields(self):
        self.orphan_binding()
        for field in ("undeclared_policy", "id", "schema", "merge_policy"):
            with self.subTest(field=field):
                before = self.migration_snapshot()
                result = self.command("skills/lcars-eeh/ech.sh", "migrate-bindings",
                                      "--field", field, "--apply", "--by", "Captain Test")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("only ceiling_policy", result.stdout)
                self.assertEqual(self.migration_snapshot(), before)
        data = json.loads(self.ap.read_text())
        del data["workOrder"]["ceiling_policy"]
        self.ap.write_text(json.dumps(data))
        before = self.migration_snapshot()
        result = self.migrate_bindings("--apply", "--by", "Captain Test")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("not declared on the work order", result.stdout)
        self.assertEqual(self.migration_snapshot(), before)

    def test_migrate_bindings_apply_requires_named_operator(self):
        for args in (("--apply",), ("--apply", "--by", ""),
                     ("--apply", "--by", " \t")):
            with self.subTest(args=args):
                self.orphan_binding()
                before = self.migration_snapshot()
                result = self.migrate_bindings(*args)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("--by <operator>", result.stdout)
                self.assertEqual(self.migration_snapshot(), before)

    def test_migrate_bindings_interrupted_apply_resumes_without_duplicate_ledger(self):
        data, old = self.orphan_binding()
        child = self.lcars / "missions/z-child"
        child.mkdir()
        (child / "state.json").write_text(json.dumps({
            "id": "z-child", "parentMission": "m-order", "stage": "verify"}))
        binding = child / "work-order.json"
        binding.write_text(json.dumps(old))
        # A real filesystem failure after the first binding, not a private mock.
        binding.chmod(0o444)
        child.chmod(0o555)
        try:
            result = self.migrate_bindings("--apply", "--by", "Captain Test")
            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn("Permission denied", result.stdout)
            self.assertEqual(json.loads(binding.read_text()), old)
        finally:
            child.chmod(0o755)
            binding.chmod(0o644)
        ledger = self.lcars / "decisions.jsonl"
        authorized = ledger.read_bytes()
        result = self.migrate_bindings("--apply", "--by", "Captain Test")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(binding.read_text()), data["workOrder"])
        self.assertEqual(ledger.read_bytes(), authorized)
        self.assertEqual(len(authorized.splitlines()), 1)

    def test_migrate_bindings_refuses_busy_order_without_stealing_its_lock(self):
        self.orphan_binding()
        lock = self.lcars / "autopilot.json.lock"
        lock.mkdir()
        (lock / "owner").write_text("another operator\n")
        before = self.migration_snapshot()
        result = self.migrate_bindings("--apply", "--by", "Captain Test")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("work order is busy", result.stdout)
        self.assertEqual(self.migration_snapshot(), before)

    def test_migrate_bindings_refuses_unterminated_ledger_before_writing(self):
        self.orphan_binding()
        (self.lcars / "decisions.jsonl").write_text('{"event":"saved without newline"}')
        before = self.migration_snapshot()
        result = self.migrate_bindings("--apply", "--by", "Captain Test")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("decisions.jsonl must end with a newline", result.stdout)
        self.assertEqual(self.migration_snapshot(), before)

    def authority(self, mode="check", action="drive"):
        wrapper = self.home / "authority"
        wrapper.write_text("""#!/usr/bin/env bash
. "$LCARS_AUTH_PRODUCT/skills/lcars-eeh/work-order.sh"
if [ "$1" = bind ]; then
  lcars_ech_bind_order .git/lcars/missions/m-order
else
  lcars_ech_authorize "$2" .git/lcars/missions/m-order
fi
""")
        return self.command(wrapper, mode, action, LCARS_ECH_AS="main",
                            LCARS_AUTH_PRODUCT=str(PRODUCT))

    def test_drive_authority_refusal_is_nonzero_without_a_driver(self):
        data = self.order("merge")
        data["workOrder"] = {"mergePolicy": "merge", "scopeOfGrant": "M0"}
        self.ap.write_text(json.dumps(data))
        before = self.ap.read_bytes()
        expected = self.authority(mode="bind")
        result = self.command("skills/lcars-eeh/ech.sh", "drive", "m-order")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(result.stdout, expected.stdout)
        self.assertIn("ECH authority: workOrder has no id", result.stdout)
        self.assertIn("take a backup first", result.stdout)
        self.assertEqual(self.ap.read_bytes(), before)
        self.assertEqual(json.loads(self.ap.read_text())["drivers"], {})
        self.assertFalse((self.lcars / "autopilot/drive-m-order.log").exists())

    def test_probe_requires_receipt_and_accepts_a_counted_probe(self):
        result = self.command("skills/lcars-eeh/eeh.sh", "probe")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("usage:", result.stdout)
        self.assertIn("receipt", result.stdout)
        self.assertNotIn("LCARS EEH", result.stdout)
        receipt = self.home / "receipt.json"
        receipt.write_text('{"examined":3,"expected":3,"failed":0}')
        result = self.command("skills/lcars-eeh/eeh.sh", "probe", receipt)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout, "PASS examined=3 expected=3 failed=0\n")

    def test_unknown_eeh_subcommands_are_usage_errors_not_a_brief(self):
        for verb in ("proeb", "doc", "missing-subcommand"):
            with self.subTest(verb=verb):
                result = self.command("skills/lcars-eeh/eeh.sh", verb,
                                      LCARS_REPO=str(PRODUCT),
                                      LCARS_SKILLS_DEST=str(self.home / "no-skills"),
                                      LCARS_AGENTS_DEST=str(self.home / "no-agents"),
                                      LCARS_COPILOT_PLUGINS_DIR=str(self.home / "no-plugins"),
                                      LCARS_CLAUDE_BIN=str(self.fake),
                                      LCARS_COPILOT_BIN=str(self.fake))
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn(f"unknown subcommand '{verb}'", result.stdout)
                self.assertIn("usage:", result.stdout)
                self.assertIn("probe <receipt.json>", result.stdout)
                self.assertIn("docs", result.stdout)
                self.assertNotIn("LCARS EEH", result.stdout)

    def status(self):
        return self.command("skills/lcars-eeh/ech.sh", "status",
                            LCARS_SELF_CMD="lcars-ech", LCARS_CLAUDE_CEILING="")

    def frozen_board(self):
        return (ROOT / "tests/fixtures/ech-status-valid.txt").read_bytes().replace(
            b"<repo>", str(self.repo).encode())

    def test_valid_status_is_byte_identical_to_frozen_board(self):
        for policy in ("merge", "wait"):
            with self.subTest(policy=policy):
                self.order(policy)
                before = self.ap.read_bytes(), self.state.read_bytes()
                result = self.status()
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertEqual(result.stdout.encode(), self.frozen_board())
                self.assertEqual((self.ap.read_bytes(), self.state.read_bytes()), before)

    def test_status_shows_shared_authority_refusal_before_unchanged_board(self):
        for order in (
                "absent",
                ["legacy"],
                {"mergePolicy": "merge", "scopeOfGrant": "M0"},
                {"id": "job-one", "merge_policy": "auto"},
                {"id": "job-one", "merge_policy": "merge", "endedAt": 1}):
            with self.subTest(order=order):
                data = self.order("merge")
                if order == "absent":
                    del data["workOrder"]
                else:
                    data["workOrder"] = order
                self.ap.write_text(json.dumps(data))
                before = self.ap.read_bytes(), self.state.read_bytes()
                refusal = self.authority()
                self.assertEqual(refusal.returncode, 1, refusal.stdout)
                result = self.status()
                self.assertEqual(result.returncode, refusal.returncode, result.stdout)
                self.assertEqual((self.ap.read_bytes(), self.state.read_bytes()), before)
                self.assertEqual(result.stdout.encode(),
                                 refusal.stdout.encode() + self.frozen_board())

    def test_absent_permission_has_actionable_schema_diagnostic_through_wrapper(self):
        before = self.ap.read_bytes(), self.state.read_bytes()
        result = self.authority()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("ECH authority: no workOrder key; no work order permission "
                      "recorded for this job.", result.stdout)
        self.assertIn('Expected workOrder.schema="lcars-work-order-v1"; '
                      'found <missing>.', result.stdout)
        self.assertIn("lcars-ech init --spec <spec> --work-order <record> --force",
                      result.stdout)
        self.assertEqual((self.ap.read_bytes(), self.state.read_bytes()), before)
        self.assertFalse((self.mission / "work-order.json").exists())

    def test_pre_authority_permission_explains_safe_remint_without_losing_answers(self):
        for order, marker in (
                ({"mergePolicy": "merge", "scopeOfGrant": "M0"}, "<missing>"),
                ({"scopeOfGrant": "M0", "source": "captain"}, "<missing>"),
                ({"mergePolicy": "wait", "schema": "older"}, '"older"')):
            with self.subTest(order=order):
                data = json.loads(self.ap.read_text())
                data["workOrder"] = order
                self.ap.write_text(json.dumps(data))
                before = self.ap.read_bytes(), self.state.read_bytes()
                for mode in ("check", "bind"):
                    result = self.authority(mode)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn("ECH authority: workOrder has no id; this record predates "
                                  "this authority check and was valid for the build that "
                                  "wrote it.", result.stdout)
                    self.assertIn("This is not a missing grant; nothing in the record "
                                  "is lost.", result.stdout)
                    self.assertIn("Use the captain's own saved answers from `lcars brief` "
                                  "as <record> to re-mint through init.", result.stdout)
                    self.assertIn('Expected workOrder.schema="lcars-work-order-v1"; '
                                  f'found {marker}.', result.stdout)
                    self.assertIn("lcars-ech init --spec <spec> --work-order <record> --force",
                                  result.stdout)
                    self.assertIn("Re-minting resets the job record; take a backup first.",
                                  result.stdout)
                self.assertEqual((self.ap.read_bytes(), self.state.read_bytes()), before)
                self.assertFalse((self.mission / "work-order.json").exists())

    def test_invalid_merge_policy_names_found_value_schema_and_remedy(self):
        for policy in (None, "auto", "", [], {"merge": True}):
            with self.subTest(policy=policy):
                data = self.order(policy)
                data["workOrder"]["schema"] = "future-v9"
                if policy is None:
                    del data["workOrder"]["merge_policy"]
                self.ap.write_text(json.dumps(data))
                before = self.ap.read_bytes(), self.state.read_bytes()
                for mode in ("check", "bind"):
                    result = self.authority(mode)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    found = "<missing>" if policy is None else json.dumps(policy)
                    self.assertIn("ECH authority: this work order must declare "
                                  "merge_policy: merge or wait; "
                                  f"found {found}.", result.stdout)
                    self.assertIn('Expected workOrder.schema="lcars-work-order-v1"; '
                                  'found "future-v9".', result.stdout)
                    self.assertIn("lcars-ech init --spec <spec> --work-order <record> --force",
                                  result.stdout)
                    self.assertNotIn("predates", result.stdout)
                self.assertEqual((self.ap.read_bytes(), self.state.read_bytes()), before)

    def test_schema_marker_is_diagnostic_only_and_current_orders_are_unchanged(self):
        bound = self.mission / "work-order.json"
        for marker in (None, "lcars-work-order-v1", "future-v9", 7):
            for policy in ("merge", "wait"):
                with self.subTest(marker=marker, policy=policy):
                    data = self.order(policy)
                    if marker is not None:
                        data["workOrder"]["schema"] = marker
                    self.ap.write_text(json.dumps(data))
                    bound.unlink()
                    before = self.ap.read_bytes(), self.state.read_bytes()
                    result = self.authority("bind")
                    self.assertEqual(result.returncode, 0, result.stdout)
                    self.assertEqual(json.loads(bound.read_text()), data["workOrder"])
                    bound_before = bound.read_bytes()
                    result = self.authority(action="approve")
                    self.assertEqual(result.returncode, 0 if policy == "merge" else 1,
                                     result.stdout)
                    self.assertIn(f"work order job-one: {policy}", result.stdout)
                    result = self.authority(action="policy")
                    self.assertEqual(result.returncode, 0 if policy == "merge" else 10,
                                     result.stdout)
                    self.assertEqual((self.ap.read_bytes(), self.state.read_bytes()), before)
                    self.assertEqual(bound.read_bytes(), bound_before)

    def test_malformed_orders_remain_denied_without_claiming_a_legacy_grant(self):
        for order in (None, False, [], "merge", {}, {"id": ""},
                      {"id": None, "mergePolicy": "merge"}):
            with self.subTest(order=order):
                data = json.loads(self.ap.read_text())
                data["workOrder"] = order
                self.ap.write_text(json.dumps(data))
                before = self.ap.read_bytes(), self.state.read_bytes()
                result = self.authority()
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("ECH authority:", result.stdout)
                self.assertNotIn("was valid", result.stdout)
                self.assertEqual((self.ap.read_bytes(), self.state.read_bytes()), before)
                self.assertFalse((self.mission / "work-order.json").exists())

    def test_ended_orders_stay_refused_regardless_of_schema_marker(self):
        for marker in (None, "lcars-work-order-v1", "future-v9"):
            with self.subTest(marker=marker):
                data = self.order("merge")
                data["workOrder"]["endedAt"] = 123
                if marker is not None:
                    data["workOrder"]["schema"] = marker
                self.ap.write_text(json.dumps(data))
                before = self.ap.read_bytes(), self.state.read_bytes()
                for mode in ("bind", "check"):
                    result = self.authority(mode)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertEqual(result.stdout, "ECH authority: this job has ended; "
                                     "its work order permission has expired\n")
                self.assertEqual((self.ap.read_bytes(), self.state.read_bytes()), before)

    def forge(self):
        script = self.home / "gh"
        script.write_text("""#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path
args = sys.argv[1:]
with open(os.environ["FORGE_LOG"], "a") as f:
    f.write(json.dumps(args) + "\\n")
if args[:2] == ["pr", "view"]:
    if "statusCheckRollup" in " ".join(args):
        print(json.dumps({"statusCheckRollup": [{"status": "COMPLETED",
              "conclusion": os.environ.get("CHECK_CONCLUSION", "SUCCESS")}]}))
    elif "headRefName" in " ".join(args):
        print("lcars/m-order")
    else:
        print(json.dumps({"state":"OPEN","mergedAt":None}))
elif args[:2] == ["pr", "merge"]:
    if os.environ.get("MERGE_FAILURE"):
        print("conflict: resolve the PR conflicts before retrying", file=sys.stderr)
        sys.exit(1)
    subprocess.run(["git", "merge", "--ff-only", "lcars/m-order"],
                   check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], check=True)
elif args[:2] == ["pr", "create"]:
    print("https://example.invalid/pull/1")
""")
        script.chmod(0o755)
        return script

    def prepare_tip(self):
        self.git("checkout", "-q", "lcars/m-order")
        (self.repo / "notes").write_text("delivered\n")
        self.git("add", "notes")
        self.git("commit", "-qm", "deliver")
        self.tip = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")

    def land(self, policy):
        self.order(policy)
        self.prepare_tip()
        self.log = self.home / "forge.jsonl"
        self.gh = self.forge()
        self.origin()
        data = json.loads(self.state.read_text())
        del data["prUrl"]
        del data["prNumber"]
        self.state.write_text(json.dumps(data, indent=2))
        result = self.command("skills/lcars-eeh/ech.sh", "exec", "lcars-run/run.sh",
                              "drive", "--mission", "m-order", "--step",
                              LCARS_GH_BIN=str(self.gh), FORGE_LOG=str(self.log))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn('["pr", "create"', self.log.read_text())
        self.assertEqual(json.loads(self.state.read_text())["stage"], "verify")
        self.assertEqual(json.loads(self.state.read_text())["prUrl"],
                         "https://example.invalid/pull/1")
        self.open_trace = self.log.read_text()
        self.log.unlink()
        # This is the real ECH landing verb, calling the real approval script.
        return self.command("skills/lcars-eeh/ech.sh", "land", "m-order",
                            LCARS_GH_BIN=str(self.gh), FORGE_LOG=str(self.log),
                            LCARS_RUN_SCRIPT=str(self.fake))

    def test_merge_permission_lands_without_a_human(self):
        result = self.land("merge")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.tip)
        self.assertEqual(subprocess.check_output(
            ["git", "--git-dir", str(self.home / "origin.git"), "rev-parse", "main"],
            text=True).strip(), self.tip)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "done")
        self.assertIn("work order job-one: merge", result.stdout)
        self.assertIn('["pr", "merge"', self.log.read_text())

    def test_existing_scoped_mission_binds_at_land_and_merges(self):
        self.order("merge")
        (self.mission / "work-order.json").unlink()
        self.prepare_tip()
        self.origin()
        log = self.home / "forge.jsonl"
        result = self.command("skills/lcars-eeh/ech.sh", "land", "m-order",
                              LCARS_GH_BIN=str(self.forge()), FORGE_LOG=str(log),
                              LCARS_RUN_SCRIPT=str(self.fake))
        print(result.stdout)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.tip)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "done")
        self.assertEqual(json.loads((self.mission / "work-order.json").read_text()),
                         json.loads(self.ap.read_text())["workOrder"])
        self.assertIn('["pr", "merge"', log.read_text())

    def test_wait_permission_stops_with_open_pr_and_no_merge(self):
        result = self.land("wait")
        self.assertEqual(result.returncode, 10, result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(subprocess.check_output(
            ["git", "--git-dir", str(self.home / "origin.git"), "rev-parse", "main"],
            text=True).strip(), self.base)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "verify")
        self.assertIn("work order job-one: wait", result.stdout)
        self.assertIn("PR remains open", result.stdout)
        self.assertFalse(self.log.exists(), "wait reached the forge after opening")

    def test_existing_wait_order_parks_without_changing_mission(self):
        self.order("wait")
        (self.mission / "work-order.json").unlink()
        before = self.state.read_bytes()
        log = self.home / "forge.jsonl"
        result = self.command("skills/lcars-eeh/ech.sh", "land", "m-order",
                              LCARS_GH_BIN=str(self.forge()), FORGE_LOG=str(log))
        print(result.stdout)
        self.assertEqual(result.returncode, 10, result.stdout)
        self.assertIn("merge_policy is wait; PR remains open", result.stdout)
        self.assertEqual(self.state.read_bytes(), before)
        self.assertFalse(log.exists())

    def test_failed_merge_leaves_existing_mission_at_verify_never_done(self):
        self.order("merge")
        (self.mission / "work-order.json").unlink()
        self.prepare_tip()
        self.origin()
        log = self.home / "forge.jsonl"
        result = self.command("skills/lcars-eeh/ech.sh", "land", "m-order",
                              LCARS_GH_BIN=str(self.forge()), FORGE_LOG=str(log),
                              LCARS_RUN_SCRIPT=str(self.fake), MERGE_FAILURE="1")
        state = json.loads(self.state.read_text())
        print(result.stdout)
        print("AFTER FAILED MERGE: stage=" + state["stage"])
        self.assertEqual(result.returncode, 10, result.stdout)
        self.assertIn('["pr", "merge"', log.read_text())
        self.assertEqual(state["stage"], "verify")
        self.assertEqual(state["reconcileStatus"], "merge-failed")
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(subprocess.check_output(
            ["git", "--git-dir", str(self.home / "origin.git"), "rev-parse", "main"],
            text=True).strip(), self.base)
        print("BARE REMOTE main unchanged: true")
        self.assertIn("resolve conflicts/checks/auth", result.stdout)
        self.assertNotIn("landed m-order", result.stdout)
        decisions = self.lcars / "autopilot/decisions.jsonl"
        self.assertFalse(decisions.exists() and '"merged"' in decisions.read_text())

    def test_sub_ech_merge_still_refused_by_verb_and_exec(self):
        data = self.order("merge")
        data["delegates"] = {"d1": {"id": "d1", "mission": "m-order", "unit": "M0"}}
        self.ap.write_text(json.dumps(data))
        seat = self.lcars / "delegates/d1"
        seat.mkdir(parents=True)
        (seat / "BRIEF.md").write_text("Own M0.\n")
        (seat / "OPEN").touch()
        before = self.state.read_bytes(), self.ap.read_bytes()
        log = self.home / "forge.jsonl"
        for args, refusal in (
                (("land", "m-order"), "NOT A VERB A SUB-ECH MAY RUN"),
                (("approve", "m-order"), "NOT A VERB A SUB-ECH MAY RUN"),
                (("exec", "lcars-approve/approve.sh", "--mission", "m-order"),
                 "IS NOT A SCRIPT A SUB-ECH MAY REACH")):
            with self.subTest(args=args):
                result = self.command("skills/lcars-eeh/ech.sh", *args,
                                      LCARS_ECH_AS="d1",
                                      LCARS_GH_BIN=str(self.forge()), FORGE_LOG=str(log))
                print("SUB-ECH " + " ".join(args) + ":\n" + result.stdout)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn(refusal, result.stdout)
                self.assertEqual((self.state.read_bytes(), self.ap.read_bytes()), before)
                self.assertFalse(log.exists())

    def test_factory_policy_uses_the_jobs_merge_permission(self):
        for policy, action in (("merge", "merge"), ("wait", "wait")):
            with self.subTest(policy=policy):
                self.order(policy)
                result = self.command("skills/lcars-eeh/ech.sh", "policy",
                                      "--mission", "m-order", "--verdict", "off",
                                      "--live-check", "pass")
                self.assertEqual(result.returncode, 0, result.stdout)
                self.assertIn("ACTION: " + action + "\n", result.stdout)

    def test_existing_scoped_mission_policy_binds_before_reading_permission(self):
        self.order("merge")
        (self.mission / "work-order.json").unlink()
        result = self.command("skills/lcars-eeh/ech.sh", "policy",
                              "--mission", "m-order", "--verdict", "off",
                              "--live-check", "pass")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("ACTION: merge\n", result.stdout)

    def test_c01b_escalation_is_refused_before_spending_attention(self):
        data = self.order("merge")
        data["scope"] = ["C05", "C06", "C07", "C08", "C09", "C10"]
        data["missions"] = {"C01b": {"id": "m-order"}}
        self.ap.write_text(json.dumps(data))
        before = self.ap.read_bytes()
        for unit in ("C01b", "m-order"):
            with self.subTest(unit=unit):
                result = self.command("skills/lcars-eeh/ech.sh", "ask",
                                      "Does the merge grant cover C01b?",
                                      "--mission", unit)
                print(result.stdout)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("C01b", result.stdout)
                self.assertIn("scope [C05, C06, C07, C08, C09, C10]", result.stdout)
                self.assertIn("add C01b to scope, or drop it", result.stdout)
                self.assertEqual(self.ap.read_bytes(), before)

    def test_direct_approval_cannot_bypass_wait_or_claim_an_unknown_seat(self):
        self.order("wait")
        self.prepare_tip()
        gh = self.forge()
        log = self.home / "forge.jsonl"
        before = self.state.read_text()
        for caller in ("main", "unknown-seat"):
            with self.subTest(caller=caller):
                result = self.command("skills/lcars-approve/approve.sh",
                                      "--mission", "m-order", LCARS_ECH_AS=caller,
                                      LCARS_GH_BIN=str(gh), FORGE_LOG=str(log),
                                      LCARS_RUN_SCRIPT=str(self.fake))
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertEqual(self.state.read_text(), before)

    def pending(self, kind):
        data = json.loads(self.state.read_text())
        data.update(stage="plan-review", awaitingHuman=True)
        self.state.write_text(json.dumps(data, indent=2))
        (self.mission / "pending.json").write_text(json.dumps({
            "stage": "plan-review", "escalationType": kind,
            "questions": ["Decide this gate."],
        }, indent=2))

    def test_in_work_gate_is_answered_and_resumes_without_a_human(self):
        self.order("merge")
        self.pending("cap")
        result = self.command("skills/lcars-eeh/ech.sh", "exec",
                              "lcars-respond/respond.sh", "answer", "--mission",
                              "m-order", "--answer", "Use the existing plan.",
                              LCARS_RUN_SCRIPT=str(self.fake))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertFalse(json.loads(self.state.read_text()).get("awaitingHuman"))
        self.assertEqual(json.loads((self.mission / "answers.json").read_text())
                         ["answers"][-1].get("answeredBy"), "ECH main")

    def saved_gate(self, questions=None):
        self.order("merge")
        self.pending("cap")
        state = json.loads(self.state.read_text())
        state["stage"] = "verify"
        self.state.write_text(json.dumps(state, indent=2))
        pending = json.loads((self.mission / "pending.json").read_text())
        pending["stage"] = "verify"
        (self.mission / "pending.json").write_text(json.dumps(pending, indent=2))
        record = {"stage": "verify", "questions": questions or pending["questions"],
                  "answer": "Use the existing plan.", "answeredAt": "2026-12-12T10:00:00Z"}
        (self.mission / "answers.json").write_text(json.dumps(
            record | {"answers": [record]}, indent=2))
        return (self.mission / "answers.json").read_bytes()

    def test_driver_consumes_recorded_answer_instead_of_asking_again(self):
        before = self.saved_gate()
        result = self.command("skills/lcars-run/run.sh", "drive", "--mission",
                              "m-order", "--step", LCARS_ECH_CALLER="main",
                              LCARS_GH_BIN=str(self.forge()),
                              FORGE_LOG=str(self.home / "forge.jsonl"))
        print(result.stdout)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertFalse(json.loads(self.state.read_text()).get("awaitingHuman"))
        self.assertIn("Consumed recorded answer", result.stdout)
        self.assertNotIn("awaiting your answer", result.stdout)
        self.assertEqual((self.mission / "answers.json").read_bytes(), before)

    def test_ech_consumes_stale_pending_mirror_of_answered_question(self):
        data = self.order("merge")
        question = {"id": "q16", "mission": "m-order",
                    "what": "May the main ECH land?", "raisedAt": 1}
        data["pending"] = dict(question)
        data["questions"] = {"q16": question | {
            "answeredAt": 2, "answer": "Yes, for this work order."}}
        self.ap.write_text(json.dumps(data))
        result = self.status()
        self.assertEqual(result.returncode, 0, result.stdout)
        after = json.loads(self.ap.read_text())
        self.assertEqual(after["questions"], data["questions"])
        self.assertEqual(after["pending"], {})

    def test_unrelated_answer_cannot_clear_gate_and_reason_is_one_line(self):
        before = self.saved_gate(["An unrelated question"])
        result = self.command("skills/lcars-run/run.sh", "drive", "--mission",
                              "m-order", "--step", LCARS_ECH_CALLER="main")
        print(result.stdout)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(json.loads(self.state.read_text()).get("awaitingHuman"))
        reasons = [line for line in result.stdout.splitlines()
                   if line.startswith("  Reason:")]
        self.assertEqual(len(reasons), 1, result.stdout)
        self.assertIn("no recorded answer matches", reasons[0])
        self.assertIn("  Gate: NOT CLEARED", result.stdout)
        self.assertNotIn("awaiting your answer", result.stdout)
        self.assertEqual((self.mission / "answers.json").read_bytes(), before)

    def test_recorded_answer_is_not_consumed_twice_or_for_another_ticket(self):
        self.saved_gate()
        pending_path = self.mission / "pending.json"
        pending = json.loads(pending_path.read_text())
        pending["ticketId"] = "t-other"
        pending_path.write_text(json.dumps(pending, indent=2))
        result = self.command("skills/lcars-respond/respond.sh", "consume",
                              "--mission", "m-order", LCARS_ECH_CALLER="main",
                              LCARS_RESPOND_RESUME="0")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("no recorded answer matches", result.stdout)
        del pending["ticketId"]
        pending_path.write_text(json.dumps(pending, indent=2))
        result = self.command("skills/lcars-respond/respond.sh", "consume",
                              "--mission", "m-order", LCARS_ECH_CALLER="main",
                              LCARS_RESPOND_RESUME="0")
        self.assertEqual(result.returncode, 0, result.stdout)
        state = json.loads(self.state.read_text())
        state["awaitingHuman"] = True
        self.state.write_text(json.dumps(state, indent=2))
        result = self.command("skills/lcars-respond/respond.sh", "consume",
                              "--mission", "m-order", LCARS_ECH_CALLER="main",
                              LCARS_RESPOND_RESUME="0")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("already consumed", result.stdout)
        self.assertTrue(json.loads(self.state.read_text()).get("awaitingHuman"))

    def test_money_public_and_spec_deviation_still_stop_with_merge_permission(self):
        self.order("merge")
        for kind in ("money", "public", "scope"):
            with self.subTest(kind=kind):
                self.pending(kind)
                before = self.state.read_text()
                result = self.command("skills/lcars-eeh/ech.sh", "exec",
                                      "lcars-respond/respond.sh", "answer",
                                      "--mission", "m-order", "--answer", "Yes",
                                      LCARS_RUN_SCRIPT=str(self.fake))
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("stop and ask", result.stdout)
                self.assertEqual(self.state.read_text(), before)
                self.assertFalse((self.mission / "answers.json").exists())

    def test_send_back_enters_research_and_advances_with_feedback(self):
        self.order("merge")
        result = self.command("skills/lcars-eeh/ech.sh", "exec",
                              "lcars-feedback/feedback.sh", "--mission", "m-order",
                              "--feedback", "Persist notes on reload.")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "research")
        self.assertIn("Persist notes on reload.", (self.mission / "prd.md").read_text())
        worker = self.home / "worker"
        worker.write_text("""#!/usr/bin/env python3
import os
from pathlib import Path
out = Path(os.environ["LCARS_WORK_OUT"])
(out / "questions.txt").write_text("")
with open(os.environ["WORKER_LOG"], "a") as f:
    f.write(os.environ["LCARS_WORKER_ROLE"] + "\\n")
""")
        worker.chmod(0o755)
        result = self.command("skills/lcars-run/run.sh", "drive", "--mission",
                              "m-order", "--step", LCARS_WORKER_BIN=str(worker),
                              LCARS_WORKER_CLI="claude", LCARS_WORKER_HANG_SECS="0",
                              LCARS_ECH_CALLER="main",
                              WORKER_LOG=str(self.home / "workers.log"))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "validate")
        self.assertIn("research-questions", (self.home / "workers.log").read_text())

    def research_worker(self):
        worker = self.home / "research-worker"
        worker.write_text("""#!/usr/bin/env python3
import os
from pathlib import Path
(Path(os.environ["LCARS_WORK_OUT"]) / "questions.txt").write_text("")
with open(os.environ["WORKER_LOG"], "a") as f:
    f.write(os.environ["LCARS_WORKER_ROLE"] + "\\n")
""")
        worker.chmod(0o755)
        (self.mission / "prd.md").write_text("# Notes\nPersist notes.\n")
        data = json.loads(self.state.read_text())
        data["stage"] = "research"
        self.state.write_text(json.dumps(data, indent=2))
        return worker

    def drive_research(self, subcommand="drive"):
        worker = self.research_worker()
        return self.command("skills/lcars-run/run.sh", subcommand, "--mission",
                            "m-order", "--step", LCARS_WORKER_BIN=str(worker),
                            LCARS_WORKER_CLI="claude", LCARS_WORKER_HANG_SECS="0",
                            WORKER_LOG=str(self.home / "workers.log"))

    def test_driver_hard_stop_never_returns_success_even_if_stage_exits_zero(self):
        data = self.order("merge")
        data["delegates"] = {"d-worker": {"unit": "M0", "mission": "m-order"}}
        self.ap.write_text(json.dumps(data))
        seat = self.lcars / "delegates/d-worker"
        seat.mkdir(parents=True)
        (seat / "BRIEF.md").write_text("Own M0.\n")
        (seat / "OPEN").touch()
        state = json.loads(self.state.read_text())
        state.update(stage="research")
        state.pop("prUrl")
        state.pop("prNumber")
        self.state.write_text(json.dumps(state, indent=2) + "\n")
        (self.bins / "python-real").symlink_to(shutil.which("python3"))
        python = self.bins / "python3"
        python.write_text("""#!/usr/bin/env bash
case "${1##*/}:${2:-}" in
  mission-health.py:stage)
    printf '%s\\n' "ECH authority: Mission is outside this work order's scoped work; record its scoped milestone before driving it"
    exit "$TEST_STAGE_RC" ;;
esac
exec python-real "$@"
""")
        python.chmod(0o755)
        for stage_rc, expected_rc in ((0, 1), (1, 1), (7, 7), (10, 10)):
            with self.subTest(stage_rc=stage_rc):
                result = self.command(
                    "skills/lcars-eeh/ech.sh", "exec", "lcars-run/run.sh", "drive",
                    "--mission", "m-order", "--step", TEST_STAGE_RC=str(stage_rc),
                    LCARS_ECH_CALLER="main")
                self.assertEqual(result.returncode, expected_rc, result.stdout)
                self.assertIn("outside this work order", result.stdout)
                self.assertIn("stopped:", result.stdout)
                self.assertEqual(json.loads(self.state.read_text())["stage"], "research")

    def origin(self):
        remote = self.home / "origin.git"
        if remote.exists():
            return remote
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True,
                       stdin=subprocess.DEVNULL, timeout=10)
        self.git("remote", "add", "origin", str(remote))
        self.git("push", "-q", "origin", "main")
        return remote

    def stale_origin(self):
        remote = self.origin()
        self.git("checkout", "-qb", "incoming")
        (self.repo / "incoming").write_text("new merged chunk\n")
        self.git("add", "incoming")
        self.git("commit", "-qm", "incoming chunk")
        self.git("push", "-q", str(remote), "incoming:main")
        self.git("checkout", "-q", "main")
        (self.repo / "seed").write_text("captain's uncommitted work\n")

    def test_stale_base_blocks_before_any_stage_worker(self):
        self.stale_origin()
        result = self.drive_research()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(json.loads(self.state.read_text()).get("awaitingHuman"))
        self.assertEqual(json.loads(self.state.read_text())["stage"], "research")
        self.assertFalse((self.home / "workers.log").exists(), result.stdout)
        self.assertIn("stale base", result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.base)

    def test_direct_stage_cannot_bypass_the_stale_base_block(self):
        self.stale_origin()
        result = self.drive_research("research")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertFalse((self.home / "workers.log").exists(), result.stdout)
        self.assertIn("stale base", result.stdout)

    def test_fixing_the_base_clears_only_its_gate_and_advances(self):
        self.stale_origin()
        first = self.drive_research()
        self.assertEqual(first.returncode, 0, first.stdout)
        self.assertTrue(json.loads(self.state.read_text()).get("awaitingHuman"))
        (self.repo / "seed").write_text("base\n")
        result = self.drive_research()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "validate")
        self.assertFalse(json.loads(self.state.read_text()).get("awaitingHuman"))
        self.assertIn("research-questions", (self.home / "workers.log").read_text())

    def test_fresh_base_does_not_block_the_stage(self):
        self.origin()
        result = self.drive_research()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "validate")
        self.assertFalse(json.loads(self.state.read_text()).get("awaitingHuman"))
        self.assertIn("research-questions", (self.home / "workers.log").read_text())

    def test_failing_or_pending_checks_block_ech_merge(self):
        self.order("merge")
        self.prepare_tip()
        log = self.home / "forge.jsonl"
        gh = self.forge()
        for conclusion in ("FAILURE", ""):
            with self.subTest(conclusion=conclusion):
                result = self.command("skills/lcars-approve/approve.sh",
                                      "--mission", "m-order", LCARS_ECH_AS="main",
                                      LCARS_GH_BIN=str(gh), FORGE_LOG=str(log),
                                      CHECK_CONCLUSION=conclusion,
                                      LCARS_RUN_SCRIPT=str(self.fake))
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertEqual(self.git("rev-parse", "main"), self.base)
                self.assertEqual(json.loads(self.state.read_text())["stage"], "verify")
                self.assertNotIn('["pr", "merge"', log.read_text())

    def test_new_job_cannot_inherit_the_previous_jobs_permission(self):
        self.order("merge")
        self.prepare_tip()
        prior = json.loads(self.ap.read_text())
        prior["workOrder"]["id"] = "job-two"
        self.ap.write_text(json.dumps(prior))
        before = self.state.read_text()
        result = self.command("skills/lcars-approve/approve.sh", "--mission",
                              "m-order", LCARS_ECH_AS="main",
                              LCARS_GH_BIN=str(self.forge()),
                              FORGE_LOG=str(self.home / "forge.jsonl"),
                              LCARS_RUN_SCRIPT=str(self.fake))
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("matching live work order", result.stdout)
        self.assertEqual(self.state.read_text(), before)

    def test_new_order_without_merge_policy_refuses_instead_of_inheriting(self):
        data = self.order("merge")
        data["workOrder"] = {"id": "job-two", "schema": "lcars-work-order-v1"}
        self.ap.write_text(json.dumps(data))
        before = self.state.read_bytes(), self.ap.read_bytes()
        result = self.command("skills/lcars-eeh/ech.sh", "land", "m-order")
        print(result.stdout)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("must declare merge_policy: merge or wait", result.stdout)
        self.assertIn("found <missing>", result.stdout)
        self.assertEqual((self.state.read_bytes(), self.ap.read_bytes()), before)
        self.assertEqual(json.loads((self.mission / "work-order.json").read_text())
                         ["id"], "job-one")

    def test_new_order_without_ceiling_policy_refuses_instead_of_inheriting(self):
        data = self.order("merge")
        data["workOrder"] = {"id": "job-two", "schema": "lcars-work-order-v1",
                             "merge_policy": "merge"}
        self.ap.write_text(json.dumps(data))
        before = self.state.read_bytes(), self.ap.read_bytes()
        result = self.command("skills/lcars-eeh/ech.sh", "land", "m-order")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("must declare ceiling_policy: ask or park", result.stdout)
        self.assertIn("found <missing>", result.stdout)
        # S411 fix round 1: a refusal must not advertise a value the SAME
        # validator rejects. Offering `replan` here sent the captain to a second
        # refusal, which is the "names a capability that does not exist" defect
        # this round has now hit six times.
        self.assertNotIn("replan", result.stdout)
        self.assertEqual((self.state.read_bytes(), self.ap.read_bytes()), before)

    def test_nonsense_ceiling_policy_names_the_value_and_only_legal_ones(self):
        data = self.order("merge")
        data["workOrder"] = {"id": "job-three", "schema": "lcars-work-order-v1",
                             "merge_policy": "merge", "ceiling_policy": "banana"}
        self.ap.write_text(json.dumps(data))
        before = self.state.read_bytes(), self.ap.read_bytes()
        result = self.command("skills/lcars-eeh/ech.sh", "land", "m-order")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("must declare ceiling_policy: ask or park", result.stdout)
        self.assertIn('found "banana"', result.stdout)
        self.assertNotIn("replan", result.stdout)
        self.assertEqual((self.state.read_bytes(), self.ap.read_bytes()), before)

    # S411 shipped `park` with NO way out: lcars-brief/SKILL.md promised "retry the
    # ticket explicitly" and no command did it, so within one work order a parked
    # ticket was parked forever AND blocked later waves and Verify. Found by a
    # delegate on live state with two real tickets stranded. These four cases are
    # the contract for the cure, and the two refusals are what prove the release
    # is a decision somebody owns rather than a silent escape hatch.
    def ceiling_release(self, *args):
        script = PRODUCT / "skills/lcars-run/ceiling-policy.py"
        return subprocess.run([sys.executable, str(script), "release", *map(str, args)],
                              capture_output=True, text=True)

    def parked_mission(self, attempt=15):
        home = self.home / f"rel{attempt}"
        (home / "tickets" / "t-cap").mkdir(parents=True, exist_ok=True)
        (home / "tickets" / "t-cap" / "ceiling.json").write_text(json.dumps({
            "ts": 1, "policy": "park", "ticket": "t-cap", "attempt": attempt,
            "owner": "main", "workOrderId": "wo-1", "reason": "worker crashed twice",
            "detail": "parked"}))
        (home / "decisions.json").write_text(json.dumps({"decisions": []}))
        return home

    def test_release_without_a_reason_is_refused(self):
        mission = self.parked_mission()
        result = self.ceiling_release(mission, "t-cap", "   ")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must carry a reason", result.stderr)
        self.assertTrue((mission / "tickets/t-cap/ceiling.json").exists(),
                        "a refused release must leave the park in place")

    def test_release_of_an_unparked_ticket_is_refused(self):
        mission = self.parked_mission()
        result = self.ceiling_release(mission, "t-other", "cause repaired")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("is not parked", result.stderr)

    def test_release_returns_the_ticket_and_records_who_and_why(self):
        mission = self.parked_mission()
        result = self.ceiling_release(mission, "t-cap", "the reporter bug is fixed")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((mission / "tickets/t-cap/ceiling.json").exists(),
                         "the ticket must return to its wave")
        ledger = json.loads((mission / "decisions.json").read_text())["decisions"]
        entry = [row for row in ledger if row.get("policy") == "release"]
        self.assertEqual(len(entry), 1, "the release must be recorded, never silent")
        self.assertEqual(entry[0]["attempt"], 15, "it must carry the attempt it was parked at")
        self.assertEqual(entry[0]["owner"], "main")
        self.assertIn("reporter bug", entry[0]["reason"])
        self.assertIn("NOT marked green", entry[0]["detail"])

    def test_release_twice_is_refused_rather_than_silently_repeated(self):
        mission = self.parked_mission()
        self.assertEqual(self.ceiling_release(mission, "t-cap", "first").returncode, 0)
        again = self.ceiling_release(mission, "t-cap", "second")
        self.assertNotEqual(again.returncode, 0)
        self.assertIn("is not parked", again.stderr)

    # Found by a delegate within an hour of release-ticket shipping: the release
    # removed the park but left the `cap` escalation standing, so the next drive
    # stopped again on a question about a ticket that was no longer parked. These
    # three cases are the contract: clear it when nothing is parked, LEAVE it when
    # something still is, and never touch an escalation somebody else raised.
    def cap_gate(self, mission, ticket="t-cap", escalation="cap"):
        (mission / "pending.json").write_text(json.dumps(
            {"stage": "implement", "escalationType": escalation,
             "questions": [f"  Dropped ticket(s): {ticket}"]}))
        (mission / "state.json").write_text(json.dumps(
            {"stage": "implement", "awaitingHuman": True, "humanWaitStartedAt": 1}))

    def test_release_takes_down_the_cap_gate_when_nothing_is_parked(self):
        mission = self.parked_mission(attempt=21)
        self.cap_gate(mission)
        self.assertEqual(self.ceiling_release(mission, "t-cap", "cause repaired").returncode, 0)
        self.assertFalse((mission / "pending.json").exists(),
                         "a stale cap gate stops the very next drive")
        state = json.loads((mission / "state.json").read_text())
        self.assertFalse(state["awaitingHuman"])
        self.assertNotIn("humanWaitStartedAt", state)

    def test_release_leaves_the_cap_gate_up_while_another_ticket_is_parked(self):
        mission = self.parked_mission(attempt=22)
        other = mission / "tickets" / "t-two"
        other.mkdir(parents=True)
        (other / "ceiling.json").write_text(json.dumps(
            {"policy": "park", "ticket": "t-two", "attempt": 4, "owner": "main",
             "workOrderId": "wo-1", "reason": "still stuck"}))
        self.cap_gate(mission)
        self.assertEqual(self.ceiling_release(mission, "t-cap", "cause repaired").returncode, 0)
        self.assertTrue((mission / "pending.json").exists(),
                        "the gate is still telling the truth while t-two is parked")
        self.assertTrue(json.loads((mission / "state.json").read_text())["awaitingHuman"])

    def test_release_never_answers_an_escalation_it_did_not_raise(self):
        mission = self.parked_mission(attempt=23)
        self.cap_gate(mission, escalation="scope-change")
        self.assertEqual(self.ceiling_release(mission, "t-cap", "cause repaired").returncode, 0)
        self.assertTrue((mission / "pending.json").exists(),
                        "a scope-change question belongs to somebody else")

    def test_replan_ceiling_policy_refuses_before_creating_a_job(self):
        fields = self.home / "fields.json"
        fields.write_text('{"merge_policy":"merge","ceiling_policy":"replan"}')
        before = self.ap.read_bytes()
        result = self.command("skills/lcars-eeh/ech.sh", "init", "--spec",
                              self.mission / "prd.md", "--work-order", fields, "--force")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("No per-ticket re-plan command exists.", result.stdout)
        self.assertIn("ceiling_policy: ask or park", result.stdout)
        self.assertEqual(self.ap.read_bytes(), before)

    def ceiling_ticket(self, policy):
        data = self.order("merge")
        data["workOrder"]["ceiling_policy"] = policy
        data["delegates"] = {"d-worker": {"unit": "M0", "mission": "m-order"}}
        self.ap.write_text(json.dumps(data))
        seat = self.lcars / "delegates/d-worker"
        seat.mkdir(parents=True)
        (seat / "BRIEF.md").write_text("Own M0.\n")
        (seat / "OPEN").touch()
        (self.mission / "work-order.json").write_text(json.dumps(data["workOrder"]))
        state = json.loads(self.state.read_text())
        state.update(stage="implement", workerBin="copilot", awaitingHuman=False)
        self.state.write_text(json.dumps(state, indent=2) + "\n")
        (self.repo / "CONTEXT.md").write_text("Offline ceiling-policy fixture.\n")
        self.git("add", "CONTEXT.md")
        self.git("commit", "-qm", "context")
        self.git("branch", "-f", "lcars/m-order", "HEAD")
        plan = [{"id": tid, "title": tid, "description": "Deliver a ticket",
                 "acceptanceCriteria": ["work is proven"], "rationale": "fixture",
                 "relevantFiles": ["seed"], "testFiles": ["seed.test"],
                 "dependencies": []} for tid in ("t-cap", "t-next")]
        (self.mission / "approved-plan.json").write_text(json.dumps(plan))
        (self.mission / "waves.json").write_text(json.dumps([
            {"wave": 1, "tickets": [{"id": t["id"], "issue": None} for t in plan]}],
            indent=2))
        ticket = self.mission / "tickets/t-cap"
        ticket.mkdir(parents=True)
        (ticket / "worker-crashes.json").write_text(json.dumps([
            {"engine": "copilot", "signal": "SIGILL", "count": 2}]))
        (self.mission / "events.jsonl").write_text("".join(
            json.dumps({"ts": n, "type": "ticket_attempt", "stage": "implement",
                        "ticket": "t-cap", "phase": "tdd", "attempt": n},
                       separators=(",", ":")) + "\n"
            for n in (1, 2)))
        return ticket

    def test_park_ceiling_drops_ticket_without_a_mission_and_keeps_owner(self):
        ticket = self.ceiling_ticket("park")
        before = sorted(p.name for p in self.mission.parent.iterdir())
        result = self.command("skills/lcars-run/run.sh", "implement-ticket",
                              "--mission", "m-order", "--ticket", "t-cap",
                              LCARS_ECH_AS="d-worker")
        self.assertEqual(result.returncode, 0, result.stdout)
        status = self.command("skills/lcars-run/run.sh", "impl-status",
                              "--mission", "m-order")
        self.assertIn("Pending ticket(s) in wave 1: t-next\n", status.stdout)
        self.assertEqual(sorted(p.name for p in self.mission.parent.iterdir()), before)
        record = json.loads((ticket / "ceiling.json").read_text())
        self.assertEqual((record["policy"], record["ticket"], record["attempt"],
                          record["owner"], record["workOrderId"]),
                         ("park", "t-cap", 2, "main", "job-one"))
        self.assertFalse(json.loads(self.state.read_text())["awaitingHuman"])
        self.assertFalse((ticket / "result.json").exists())

    def test_park_wave_drives_sibling_and_names_owned_ticket_on_board_and_standup(self):
        self.ceiling_ticket("park")
        worker = self.bins / "copilot"
        worker.write_text("#!/usr/bin/env bash\n"
                          'printf "copilot offline crash shim\\n" >>"$LCARS_DRIVE_SHIM_LOG"\n'
                          'printf "offline SIGILL fixture\\n"\nexit 132\n')
        worker.chmod(0o755)
        before = len(list(self.mission.parent.glob("*/state.json")))
        result = self.command("skills/lcars-run/run.sh", "implement", "--mission",
                              "m-order", LCARS_ECH_AS="d-worker",
                              LCARS_WORKER_TRIES="1", LCARS_EMPTY_WORKER_TRIES="1",
                              LCARS_USAGE_CAPTURE="0", LCARS_MAX_PARALLEL="1")
        self.assertEqual(result.returncode, 0, result.stdout)
        events = [json.loads(line) for line in
                  (self.mission / "events.jsonl").read_text().splitlines()]
        self.assertTrue(any(e["type"] == "ticket_attempt" and
                            e.get("data", e).get("ticket") == "t-next" for e in events),
                        result.stdout)
        dropped = next(i for i, e in enumerate(events) if e["type"] == "ticket_flagged"
                       and e.get("data", e).get("ticket") == "t-cap")
        sibling = next(i for i, e in enumerate(events) if e["type"] == "ticket_attempt"
                       and e.get("data", e).get("ticket") == "t-next")
        self.assertLess(dropped, sibling, "the sibling must proceed after the ceiling decision")
        self.assertEqual(len(list(self.mission.parent.glob("*/state.json"))), before)
        self.assertTrue(json.loads(self.state.read_text())["awaitingHuman"])
        self.assertIn("t-cap", json.loads(self.state.read_text())["pendingQuestion"])
        decision = json.loads((self.mission / "tickets/t-cap/ceiling.json").read_text())
        self.assertEqual(decision["owner"], "main")
        self.assertEqual(decision["attempt"], 2)
        event = events[dropped]
        wire = self.home / "board-event.json"
        wire.write_text(json.dumps(event))
        board = subprocess.check_output(
            ["node", str(ROOT / "web/tests/board_verify_harness.js"),
             "renderEvent", str(wire)], text=True, timeout=10)
        for word in ("ceiling_policy=park", "t-cap", "attempt 2", "owner=main"):
            self.assertIn(word, board)
        config = json.loads(self.config.read_text())
        config["standup"] = "file"
        self.config.write_text(json.dumps(config))
        standup = self.command("skills/lcars-standup/standup.sh", "--mission", "m-order")
        self.assertEqual(standup.returncode, 0, standup.stdout)
        html = (self.lcars / "standups/latest/index.html").read_text()
        for word in ("ceiling_policy=park", "t-cap", "attempt 2", "owner=main"):
            self.assertIn(word, html)

    def test_ask_ceiling_keeps_existing_human_gate_and_records_attempt(self):
        self.ceiling_ticket("ask")
        result = self.command("skills/lcars-run/run.sh", "implement-ticket",
                              "--mission", "m-order", "--ticket", "t-cap",
                              LCARS_ECH_AS="d-worker")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("IMPLEMENT: ticket flagged", result.stdout)
        self.assertTrue(json.loads(self.state.read_text())["awaitingHuman"])
        pending = json.loads((self.mission / "pending.json").read_text())
        self.assertEqual(pending["escalationType"], "cap")
        self.assertEqual(pending["ticketId"], "t-cap")
        decision = json.loads((self.mission / "decisions.json").read_text())["decisions"][-1]
        self.assertEqual((decision["policy"], decision["ticket"], decision["attempt"]),
                         ("ask", "t-cap", 2))
        self.assertFalse((self.mission / "tickets/t-cap/ceiling.json").exists())

    def test_park_permission_expires_with_its_order_and_cannot_waive_verify(self):
        self.ceiling_ticket("park")
        result = self.command("skills/lcars-run/run.sh", "implement-ticket",
                              "--mission", "m-order", "--ticket", "t-cap",
                              LCARS_ECH_AS="d-worker")
        self.assertEqual(result.returncode, 0, result.stdout)
        denied = self.command("skills/lcars-run/run.sh", "impl-advance",
                              "--mission", "m-order", LCARS_ECH_AS="d-worker")
        self.assertNotEqual(denied.returncode, 0, denied.stdout)
        self.assertIn("t-cap", denied.stdout)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "implement")
        data = json.loads(self.ap.read_text())
        data["workOrder"]["endedAt"] = 123
        self.ap.write_text(json.dumps(data))
        status = self.command("skills/lcars-run/run.sh", "impl-status",
                              "--mission", "m-order")
        self.assertIn("t-cap t-next", status.stdout)
        data["workOrder"].pop("endedAt")
        data["workOrder"]["id"] = "job-two"
        data["workOrder"].pop("ceiling_policy")
        self.ap.write_text(json.dumps(data))
        result = self.command("skills/lcars-run/run.sh", "implement-ticket",
                              "--mission", "m-order", "--ticket", "t-cap",
                              LCARS_ECH_AS="d-worker")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("ceiling_policy", result.stdout)

    def test_an_unrelated_mission_cannot_borrow_the_active_jobs_permission(self):
        self.order("merge")
        unrelated = self.mission.parent / "m-unrelated"
        unrelated.mkdir()
        (unrelated / "state.json").write_text(self.state.read_text())
        result = self.command("skills/lcars-eeh/ech.sh", "exec",
                              "lcars-approve/approve.sh", "--mission", "m-unrelated")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("outside this work order", result.stdout)
        self.assertFalse((unrelated / "work-order.json").exists())
        (unrelated / "work-order.json").write_text(
            (self.mission / "work-order.json").read_text())
        result = self.command("skills/lcars-approve/approve.sh", "--mission",
                              "m-unrelated", LCARS_ECH_CALLER="main")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("outside this work order", result.stdout)
        child = json.loads((unrelated / "state.json").read_text())
        child.update(type="bug", parentMission="m-order")
        (unrelated / "state.json").write_text(json.dumps(child, indent=2))
        result = self.command("skills/lcars-eeh/ech.sh", "exec",
                              "lcars-feedback/feedback.sh", "--mission", "m-unrelated",
                              "--feedback", "Correct the existing parent work.")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads((unrelated / "state.json").read_text())["stage"],
                         "research")

    def test_init_requires_usable_permission_before_creating_or_resetting_a_job(self):
        before = self.ap.read_bytes()
        config_before = self.config.read_bytes()
        spec = self.home / "spec.md"
        spec.write_text("M0: deliver notes\n")
        fields = self.home / "captain.work-order.json"
        for existing in (False, True):
            for supplied in (None, "", "missing", "{", "{}", '{"merge_policy":"auto"}'):
                with self.subTest(existing=existing, supplied=supplied):
                    if existing:
                        self.ap.write_bytes(before)
                    elif self.ap.exists():
                        self.ap.unlink()
                    args = ["--force"] if existing else []
                    if supplied is not None:
                        if supplied:
                            if fields.exists():
                                fields.unlink()
                            if supplied != "missing":
                                fields.write_text(supplied)
                        args += ["--work-order", fields if supplied else ""]
                    result = self.command("skills/lcars-eeh/ech.sh", "init",
                                          "--spec", spec, "--scope", "M0", *args)
                    self.assertNotEqual(result.returncode, 0, result.stdout)
                    if existing:
                        self.assertEqual(self.ap.read_bytes(), before, result.stdout)
                    else:
                        self.assertFalse(self.ap.exists(), result.stdout)
                    self.assertEqual(self.config.read_bytes(), config_before)
                    for message in ("work order is required", "permission",
                                    "every later command checks", "--work-order",
                                    '"schema": "lcars-work-order-v1"', '"id":',
                                    "merge", "wait", "--repair-work-order",
                                    "damaged existing record"):
                        self.assertIn(message, result.stdout)

    def test_factory_admits_and_binds_only_the_explicit_work_order(self):
        fields = self.home / "fields.json"
        fields.write_text(json.dumps(brief.fields() | {"merge_policy": "merge"}))
        result = self.command("skills/lcars-brief/brief.sh", "assemble", fields)
        self.assertEqual(result.returncode, 0, result.stdout)
        config_before = self.config.read_text()
        result = self.command("skills/lcars-eeh/ech.sh", "init", "--force",
                              "--spec", str(fields), "--scope", "M0",
                              "--work-order", fields.with_suffix(".work-order.json"))
        self.assertIn(result.returncode, (0, 10), result.stdout)
        self.assertEqual(self.config.read_text(), config_before)
        admitted = json.loads(self.ap.read_text())["workOrder"]
        self.assertEqual(admitted["merge_policy"], "merge")
        self.assertEqual(admitted["schema"], "lcars-work-order-v1")
        self.assertTrue(admitted["id"])
        self.assertEqual(admitted["fields"],
                         json.loads(fields.with_suffix(".work-order.json").read_text()))
        self.assertIn("this work order only", result.stdout)
        result = self.command("skills/lcars-eeh/ech.sh", "record",
                              "missions.M0.id", "m-order")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.pending("cap")
        result = self.command("skills/lcars-eeh/ech.sh", "exec",
                              "lcars-respond/respond.sh", "show", "--mission", "m-order")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue((self.mission / "work-order.json").is_file(),
                        "the factory did not bind this work order to its Mission")
        self.assertEqual(json.loads((self.mission / "work-order.json").read_text()), admitted)
        # A new job without a work order must not recover the old permission.
        result = self.command("skills/lcars-eeh/ech.sh", "init", "--force",
                              "--spec", str(fields), "--scope", "M0")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(json.loads(self.ap.read_text())["workOrder"], admitted)
        result = self.command("skills/lcars-approve/approve.sh", "--mission",
                              "m-order", LCARS_ECH_AS="main")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.config.read_text(), config_before)

    def test_repair_work_order_preserves_all_other_bytes_and_restores_authority(self):
        prefix = (
            '{\r\n  "scope" : ["M0"], "engine":"copilot",\r\n'
            '  "missions": {"M0":{"id":"m-order","delivered":true}},\r\n'
            '  "drivers": {"m-order":{"pid":42}}, "tiers":{"M0":"T2"},\r\n'
            '  "questions":{"q1":{"answer":"captain said café"}},\r\n'
            '  "decisions":[{"workOrder":{"nested":"leave alone"}}],\r\n'
            '  "workOrder"  : '
        ).encode()
        malformed = b'{"id":"job-one","mergePolicy":"merge","scopeOfGrant":"M0","old":"discard"}'
        suffix = (
            ',\r\n  "testCommand":"true", "numberOne":{"enabled":false},\r\n'
            '  "startedAt":1.234e+09, "chunking":{"approved":true},\r\n'
            '  "delegates":{"s1":{"mission":"m-order"},"s2":{"closed":true}}\r\n}\r\n'
        ).encode()
        self.ap.write_bytes(prefix + malformed + suffix)
        fields = self.home / "captain.work-order.json"
        supplied = {"merge_policy": "wait", "ceiling_policy": "ask", "id": "not-a-grant",
                    "schema": "not-a-schema", "answers": {"permission": "this job"}}
        fields.write_text(json.dumps(supplied))
        bound = self.mission / "work-order.json"
        bound.write_text(json.dumps({
            "id": "job-one", "schema": "lcars-work-order-v1",
            "merge_policy": "wait", "ceiling_policy": "ask", "fields": supplied,
        }, indent=2) + "\n")
        bound_before = bound.read_bytes()
        record_before, config_before = fields.read_bytes(), self.config.read_bytes()
        result = self.command("skills/lcars-eeh/ech.sh", "init",
                              "--repair-work-order", "--work-order", fields)
        self.assertEqual(result.returncode, 0, result.stdout)
        after = self.ap.read_bytes()
        self.assertTrue(after.startswith(prefix), after)
        self.assertTrue(after.endswith(suffix), after)
        minted = json.loads(after[len(prefix):-len(suffix)])
        self.assertEqual(json.loads(after)["workOrder"], minted)
        self.assertTrue(minted["id"])
        self.assertNotEqual(minted["id"], supplied["id"])
        self.assertEqual(minted["merge_policy"], "wait")
        self.assertEqual(minted["schema"], "lcars-work-order-v1")
        self.assertEqual(minted["fields"], supplied)
        self.assertEqual(minted, json.loads(bound_before))
        self.assertEqual(bound.read_bytes(), bound_before)
        self.assertNotIn("old", minted)
        self.assertEqual((fields.read_bytes(), self.config.read_bytes()),
                         (record_before, config_before))
        self.assertIn(minted["id"], result.stdout)
        self.assertIn("wait", result.stdout)
        self.assertIn("preserved", result.stdout)
        self.assertIn("byte-for-byte", result.stdout)
        result = self.authority(mode="bind")
        self.assertEqual(result.returncode, 0, result.stdout)
        result = self.authority()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(bound.read_bytes(), bound_before)

    def test_repair_work_order_refuses_to_reroll_existing_permission(self):
        fields = self.home / "captain.work-order.json"
        fields.write_text('{"merge_policy":"merge","ceiling_policy":"ask"}')
        for extra in ({}, {"schema": "lcars-work-order-v1"},
                      {"endedAt": 123}, {"schema": "future-v9"}):
            with self.subTest(extra=extra):
                data = self.order("wait")
                data["workOrder"].update(extra)
                self.ap.write_text(json.dumps(data))
                before = self.ap.read_bytes(), self.state.read_bytes()
                bound = (self.mission / "work-order.json").read_bytes()
                result = self.command("skills/lcars-eeh/ech.sh", "init",
                                      "--repair-work-order", "--work-order", fields)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertIn("job-one", result.stdout)
                self.assertEqual((self.ap.read_bytes(), self.state.read_bytes()), before)
                self.assertEqual((self.mission / "work-order.json").read_bytes(), bound)

    def test_repair_work_order_requires_explicit_saved_human_permission(self):
        data = json.loads(self.ap.read_text())
        data["workOrder"] = {"mergePolicy": "merge", "merge_policy": "merge"}
        self.ap.write_text(json.dumps(data))
        before = self.ap.read_bytes(), self.config.read_bytes()
        fields = self.home / "captain.work-order.json"
        for supplied in (None, {}, {"mergePolicy": "merge"},
                         {"merge_policy": "auto"}, {"merge_policy": None},
                         {"merge_policy": True}, {"merge_policy": []}, []):
            with self.subTest(supplied=supplied):
                args = []
                if supplied is not None:
                    fields.write_text(json.dumps(supplied))
                    args = ["--work-order", fields]
                result = self.command("skills/lcars-eeh/ech.sh", "init",
                                      "--repair-work-order", *args)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                if supplied is None:
                    self.assertIn("requires --work-order <record>", result.stdout)
                else:
                    self.assertIn("explicitly declare merge_policy: merge or wait",
                                  result.stdout)
                self.assertEqual((self.ap.read_bytes(), self.config.read_bytes()), before)
        result = self.command("skills/lcars-eeh/ech.sh", "init", "--repair-work-order",
                              "--work-order", self.home / "missing.json")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual((self.ap.read_bytes(), self.config.read_bytes()), before)

    def test_repair_work_order_adds_missing_permission_without_reformatting_history(self):
        fields = self.home / "captain.work-order.json"
        fields.write_text('{"merge_policy":"merge","ceiling_policy":"ask"}')
        for prefix, suffix in (
                (b'{"missions" : {"M0":{"id":"m-order"}},\n'
                 b' "questions":{"escaped":"quote: \\" and brace: }"},'
                 b' "decisions":[{"workOrder":{"id":"nested"}}]\r\n ', b'}\r\n'),
                (b'{ \r\n\t', b'} \n')):
            with self.subTest(prefix=prefix):
                self.ap.write_bytes(prefix + suffix)
                previous = json.loads(self.ap.read_bytes())
                result = self.command("skills/lcars-eeh/ech.sh", "init",
                                      "--repair-work-order", "--work-order", fields)
                self.assertEqual(result.returncode, 0, result.stdout)
                after = self.ap.read_bytes()
                self.assertTrue(after.startswith(prefix), after)
                self.assertTrue(after.endswith(suffix), after)
                repaired = json.loads(after)
                minted = repaired.pop("workOrder")
                self.assertEqual(repaired, previous)
                self.assertEqual(minted["merge_policy"], "merge")
                self.assertEqual(minted["schema"], "lcars-work-order-v1")
                self.assertTrue(minted["id"])
        self.ap.unlink()
        result = self.command("skills/lcars-eeh/ech.sh", "init",
                              "--repair-work-order", "--work-order", fields)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertFalse(self.ap.exists(), "repair created a new job")

    def test_missing_or_malformed_permission_names_surgical_repair_before_reset(self):
        for malformed in ("absent", None, [], {}, {"id": ""},
                          {"mergePolicy": "merge"}, {"id": "old", "merge_policy": "auto"}):
            with self.subTest(malformed=malformed):
                data = json.loads(self.ap.read_text())
                if malformed == "absent":
                    data.pop("workOrder", None)
                else:
                    data["workOrder"] = malformed
                self.ap.write_text(json.dumps(data))
                before = self.ap.read_bytes()
                result = self.authority()
                self.assertEqual(result.returncode, 1, result.stdout)
                surgical = "lcars-ech init --repair-work-order --work-order <record>"
                destructive = "lcars-ech init --spec <spec> --work-order <record> --force"
                self.assertIn(surgical, result.stdout)
                self.assertLess(result.stdout.index(surgical),
                                result.stdout.index(destructive))
                self.assertIn("genuinely new job", result.stdout)
                self.assertEqual(self.ap.read_bytes(), before)

    def test_repair_work_order_cannot_revive_an_expired_malformed_grant(self):
        data = json.loads(self.ap.read_text())
        data["workOrder"] = {"id": "ended-job", "mergePolicy": "merge", "endedAt": 123}
        self.ap.write_text(json.dumps(data))
        before = self.ap.read_bytes()
        fields = self.home / "captain.work-order.json"
        fields.write_text('{"merge_policy":"merge","ceiling_policy":"ask"}')
        result = self.command("skills/lcars-eeh/ech.sh", "init",
                              "--repair-work-order", "--work-order", fields)
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("permission has expired", result.stdout)
        self.assertEqual(self.ap.read_bytes(), before)

    def test_permission_cannot_be_self_granted_with_record(self):
        self.order("wait")
        before = self.ap.read_text()
        result = self.command("skills/lcars-eeh/ech.sh", "record",
                              "workOrder.merge_policy", "merge")
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.ap.read_text(), before)

    def test_finished_work_order_cannot_authorise_later_work(self):
        result = self.land("merge")
        self.assertEqual(result.returncode, 0, result.stdout)
        result = self.command("skills/lcars-eeh/ech.sh", "next")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("NEXT: done", result.stdout)
        self.pending("cap")
        result = self.command("skills/lcars-eeh/ech.sh", "exec",
                              "lcars-respond/respond.sh", "answer", "--mission",
                              "m-order", "--answer", "Reuse the old yes.",
                              LCARS_RUN_SCRIPT=str(self.fake))
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn("job has ended", result.stdout)
        self.assertFalse((self.mission / "answers.json").exists())

    def test_job_permission_covers_green_reapproval_without_a_second_question(self):
        self.order("merge")
        self.prepare_tip()
        evidence = self.home / "live-evidence"
        evidence.write_text("Live target pass; known-fail control failed.\n")
        data = json.loads(self.ap.read_text())
        data["liveChecks"]["m-order"]["evidence"] = str(evidence)
        self.ap.write_text(json.dumps(data))
        reconcile = self.home / "reconcile"
        reconcile.write_text("""#!/usr/bin/env bash
python3 - <<'PY'
import json
from pathlib import Path
p = Path(".git/lcars/missions/m-order/state.json")
d = json.loads(p.read_text())
d.update(reconcileStatus="awaiting-reapprove", awaitingHuman=True)
p.write_text(json.dumps(d, indent=2))
raise SystemExit(30)
PY
""")
        reconcile.chmod(0o755)
        result = self.command("skills/lcars-eeh/ech.sh", "land", "m-order",
                              LCARS_GH_BIN=str(self.forge()),
                              FORGE_LOG=str(self.home / "forge.jsonl"),
                              LCARS_RUN_SCRIPT=str(reconcile))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.git("rev-parse", "main"), self.tip)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "done")
        self.assertFalse((self.lcars / "autopilot.pending").exists())


if __name__ == "__main__":
    if not all((ROOT / "tests/lib/shims/deploy-watcher" / name).is_file()
               for name in ("claude", "copilot")):
        raise SystemExit("SPEND FUSE: both engine shims must exist")
    started = time.monotonic()
    program = unittest.main(exit=False)
    print(f"ENGINE SHIMS: {WorkOrder.engine_calls} invocations, "
          f"{WorkOrder.model_calls} with --model")
    print(f"CONTROLS: {program.result.testsRun} tests; "
          f"ELAPSED {time.monotonic() - started:.1f}s")
    sys.exit(not program.result.wasSuccessful())
