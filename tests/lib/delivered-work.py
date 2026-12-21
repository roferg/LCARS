"""S429: delivered means recoverable on the Mission branch, not result-file green."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest


ROOT = Path.cwd()
RUN = Path(os.environ.get("LCARS_DELIVERED_RUN", ROOT / "skills/lcars-run/run.sh")).absolute()
SCRATCH = ROOT / ".s402"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def dump(path, value):
    write(path, json.dumps(value, indent=2) + "\n")


class DeliveredWork(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(prefix="s429-", dir=SCRATCH)
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.md = self.repo / ".git/lcars/missions/m-429"
        self.env = dict(os.environ, LCARS_VERSION_CHECK="0",
                        LCARS_GH_BIN="true", LCARS_NOTIFY="true",
                        LCARS_OWNER_ENFORCE="0", LCARS_XO_ENFORCE="0",
                        LCARS_WORKER_TRIES="1", LCARS_MAX_PARALLEL="1",
                        LCARS_WORKER_HANG_SECS="0", LCARS_USAGE_CAPTURE="0",
                        LCARS_WORKER_CLI="claude", PYTHONDONTWRITEBYTECODE="1")
        for key in ("LCARS_TEST_CMD", "LCARS_TESTS_DIR", "LCARS_WORKER_ADAPTER",
                    "LCARS_TICKET_WT_BASE", "LCARS_TICKET_WORKTREE",
                    "LCARS_TICKET_BRANCH", "LCARS_CONTEXT_PACK"):
            self.env.pop(key, None)
        self.git("init", "-q", "-b", "captain")
        self.git("config", "user.name", "S429")
        self.git("config", "user.email", "s429@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", ".git/hooks")
        bins = self.repo / ".git/bin"
        for cli in ("claude", "copilot"):
            path = bins / cli
            write(path, '#!/bin/sh\nprintf "%s\\n" "$*" >>"$S429_ENGINE_LOG"\nexit 97\n')
            path.chmod(0o755)
        self.env.update(PATH=str(bins) + ":" + self.env["PATH"],
                        S429_ENGINE_LOG=str(self.repo / ".git/engine-calls"),
                        LCARS_WORKER_BIN="claude",
                        TMPDIR=str(self.repo / ".git/tmp"))
        (self.repo / ".git/tmp").mkdir()
        self.addCleanup(self.no_paid_workers)
        dump(self.repo / "package.json", {
            "name": "s429", "private": True,
        })
        write(self.repo / "pnpm-workspace.yaml", "packages:\n  - packages/*\n")
        write(self.repo / ".gitignore", "*.ignored\n")
        write(self.repo / "CONTEXT.md", "S429 disposable two-package workspace.\n")
        for name in ("alpha", "beta"):
            dump(self.repo / f"packages/{name}/package.json", {
                "name": name, "version": "1.0.0", "private": True,
            })
            write(self.repo / f"packages/{name}/value.js", "module.exports = 1;\n")
            write(self.repo / f"packages/{name}/base.test.js",
                  "const {test} = require('node:test');\n"
                  "const assert = require('node:assert/strict');\n"
                  "test('value is positive', () => assert.ok(require('./value.js') > 0));\n")
        self.git("add", ".")
        self.git("commit", "-qm", "two-package parent")
        self.base = self.git("rev-parse", "HEAD").stdout.strip()
        self.git("branch", "lcars/m-429")
        dump(self.repo / ".git/lcars/config.json", {
            "stack": "js", "testRunner": "node",
            "testCommand": 'if [ -n "$LCARS_TESTS_DIR" ]; then '
                           'node --test "$LCARS_TESTS_DIR"; else node --test; fi',
            "contextFile": "CONTEXT.md", "commentHeartbeatSeconds": 0,
            "contextPackFile": "CONTEXT.md",
            "gateTimeout": 20,
        })
        dump(self.md / "state.json", {
            "id": "m-429", "stage": "implement", "type": "feature",
            "title": "Deliver both packages", "branch": "lcars/m-429",
            "base": "captain",
        })
        self.plan = [{
            "id": f"t-00{index}", "title": f"Deliver {name}",
            "description": f"Set {name}'s value to two",
            "acceptanceCriteria": ["Value is two"], "dependencies": [],
            "relevantFiles": [f"packages/{name}/value.js"],
            "testFiles": [f"packages/{name}/value.test.js"],
        } for index, name in enumerate(("alpha", "beta"), 1)]
        dump(self.md / "approved-plan.json", self.plan)
        dump(self.md / "waves.json", [{"wave": 1, "tickets": [
            {"id": ticket["id"], "issue": None} for ticket in self.plan]}])

    def call(self, *args, check=True, **kwargs):
        result = subprocess.run(args, cwd=self.repo, env=self.env,
                                capture_output=True, text=True,
                                stdin=subprocess.DEVNULL, timeout=90, **kwargs)
        if check:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def git(self, *args, **kwargs):
        return self.call("git", *args, **kwargs)

    def run_cli(self, verb, *args, check=True):
        return self.call("bash", str(RUN), verb, "--mission", "m-429",
                         *args, check=check)

    def read(self, name):
        return json.loads((self.md / name).read_text())

    def no_paid_workers(self):
        path = self.repo / ".git/engine-calls"
        self.assertFalse(path.exists(), path.read_text() if path.exists() else "")

    def green(self, ticket, sha=None):
        directory = self.md / "tickets" / ticket
        dump(directory / "result.json", {
            "ticketId": ticket, "passed": True, "attempts": 1,
            "summary": "Delivered", "newTests": [], "testEdits": [],
            "flipFlop": "expected",
        })
        if sha is not None:
            write(directory / ".commit-sha", sha + "\n")

    def dangling_tickets(self):
        seed = self.repo / ".git/seed-tree"
        self.git("worktree", "add", "-q", "--detach", str(seed), self.base)
        shas = []
        for ticket, name in zip(self.plan, ("alpha", "beta")):
            write(seed / f"packages/{name}/value.js", "module.exports = 2;\n")
            self.git("-C", str(seed), "add", ".")
            self.git("-C", str(seed), "commit", "-qm", ticket["title"])
            sha = self.git("-C", str(seed), "rev-parse", "HEAD").stdout.strip()
            self.green(ticket["id"], sha)
            shas.append(sha)
        self.git("worktree", "remove", str(seed))
        return shas

    def test_unreferenced_green_commits_refuse_and_name_every_ticket(self):
        shas = self.dangling_tickets()
        for sha in shas:
            self.assertEqual(self.git("for-each-ref", "--contains", sha).stdout, "")
        result = self.run_cli("impl-advance", check=False)
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        for ticket, sha in zip(self.plan, shas):
            self.assertIn(ticket["id"], output)
            self.assertIn(sha, output)

    def test_same_mission_advances_once_commits_are_reachable(self):
        shas = self.dangling_tickets()
        self.assertNotEqual(self.run_cli("impl-advance", check=False).returncode, 0)
        self.git("update-ref", "refs/heads/lcars/m-429", shas[-1], self.base)
        result = self.run_cli("impl-advance")
        self.assertEqual(self.read("state.json")["stage"], "verify",
                         result.stdout + result.stderr)

    def test_reachable_baseline_records_refuse_every_ticket(self):
        for ticket in self.plan:
            self.green(ticket["id"], self.base)
            write(self.md / "tickets" / ticket["id"] / ".commit-base",
                  self.base + "\n")
        result = self.run_cli("impl-advance", check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        for ticket in self.plan:
            self.assertIn(
                f"ticket {ticket['id']}: recorded commit {self.base} is the "
                "ticket's base commit; nothing was delivered.", result.stderr)

    def test_real_child_of_ticket_base_advances(self):
        shas = self.dangling_tickets()
        self.git("update-ref", "refs/heads/lcars/m-429", shas[-1], self.base)
        for ticket, parent in zip(self.plan, (self.base, shas[0])):
            write(self.md / "tickets" / ticket["id"] / ".commit-base",
                  parent + "\n")
        result = self.run_cli("impl-advance")
        self.assertEqual(self.read("state.json")["stage"], "verify",
                         result.stdout + result.stderr)
        self.assertNotIn("missing .commit-base", result.stdout + result.stderr)

    def test_empty_descendant_of_ticket_base_refuses(self):
        self.git("checkout", "-q", "lcars/m-429")
        self.git("commit", "--allow-empty", "-qm", "empty delivery")
        sha = self.git("rev-parse", "HEAD").stdout.strip()
        self.assertNotEqual(sha, self.base)
        self.git("merge-base", "--is-ancestor", self.base, sha)
        for ticket in self.plan:
            self.green(ticket["id"], sha)
            write(self.md / "tickets" / ticket["id"] / ".commit-base",
                  self.base + "\n")
        result = self.run_cli("impl-advance", check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        for ticket in self.plan:
            self.assertIn(
                f"ticket {ticket['id']}: recorded commit {sha} leaves the tree "
                f"identical to base {self.base}; nothing was delivered.",
                result.stderr)

    def test_empty_descendant_with_failed_tree_comparison_refuses(self):
        self.git("checkout", "-q", "lcars/m-429")
        self.git("commit", "--allow-empty", "-qm", "empty delivery")
        sha = self.git("rev-parse", "HEAD").stdout.strip()
        for ticket in self.plan:
            self.green(ticket["id"], sha)
            write(self.md / "tickets" / ticket["id"] / ".commit-base",
                  self.base + "\n")
        self.git("config", "diff.algorithm", "s429-invalid-algorithm")
        self.assertEqual(self.git("diff", "--quiet", self.base, sha,
                                  check=False).returncode, 128)
        result = self.run_cli("impl-advance", check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        for ticket in self.plan:
            self.assertIn(
                f"ticket {ticket['id']}: could not compare commit {sha} "
                f"with base {self.base} (git diff exit 128); delivery is unproven.",
                result.stderr)

    def test_real_changes_with_failed_tree_comparison_refuse(self):
        shas = self.dangling_tickets()
        self.git("update-ref", "refs/heads/lcars/m-429", shas[-1], self.base)
        parents = (self.base, shas[0])
        for ticket, parent in zip(self.plan, parents):
            write(self.md / "tickets" / ticket["id"] / ".commit-base",
                  parent + "\n")
        self.git("config", "diff.algorithm", "s429-invalid-algorithm")
        for sha, parent in zip(shas, parents):
            self.assertEqual(self.git("diff", "--quiet", parent, sha,
                                      check=False).returncode, 128)
        result = self.run_cli("impl-advance", check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        for ticket, sha, parent in zip(self.plan, shas, parents):
            self.assertIn(
                f"ticket {ticket['id']}: could not compare commit {sha} "
                f"with base {parent} (git diff exit 128); delivery is unproven.",
                result.stderr)

    def test_descendant_restoring_ticket_base_tree_refuses(self):
        self.git("checkout", "-q", "lcars/m-429")
        write(self.repo / "packages/alpha/value.js", "module.exports = 2;\n")
        self.git("add", "packages/alpha/value.js")
        self.git("commit", "-qm", "temporary delivery")
        self.git("revert", "--no-edit", "HEAD")
        sha = self.git("rev-parse", "HEAD").stdout.strip()
        self.assertNotEqual(sha, self.base)
        self.git("merge-base", "--is-ancestor", self.base, sha)
        self.git("diff", "--exit-code", self.base, sha)
        for ticket in self.plan:
            self.green(ticket["id"], sha)
            write(self.md / "tickets" / ticket["id"] / ".commit-base",
                  self.base + "\n")
        result = self.run_cli("impl-advance", check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        for ticket in self.plan:
            self.assertIn(
                f"ticket {ticket['id']}: recorded commit {sha} leaves the tree "
                f"identical to base {self.base}; nothing was delivered.",
                result.stderr)

    def test_reachable_commit_not_descended_from_ticket_base_refuses(self):
        shas = self.dangling_tickets()
        self.git("update-ref", "refs/heads/lcars/m-429", shas[-1], self.base)
        write(self.md / "tickets/t-001/.commit-base", shas[-1] + "\n")
        write(self.md / "tickets/t-002/.commit-base", shas[0] + "\n")
        result = self.run_cli("impl-advance", check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        self.assertIn(
            f"ticket t-001: recorded commit {shas[0]} is not a descendant "
            f"of the ticket's base commit {shas[-1]}.", result.stderr)

    def test_absent_ticket_base_advances_with_explicit_weaker_proof(self):
        for ticket in self.plan:
            self.green(ticket["id"], self.base)
        result = self.run_cli("impl-advance")
        self.assertEqual(self.read("state.json")["stage"], "verify",
                         result.stdout + result.stderr)
        for ticket in self.plan:
            self.assertIn(
                f"ticket {ticket['id']}: missing .commit-base; recorded commit "
                f"{self.base} checked for existence and Mission reachability "
                "only; ticket-added work is unproven.", result.stderr)
        summary = self.run_cli("verify-summary")
        self.assertIn("missing .commit-base", summary.stdout)
        self.assertIn("ticket-added work is unproven", summary.stdout)

    def test_green_ticket_without_commit_record_refuses(self):
        self.green("t-001")
        self.green("t-002", self.base)
        result = self.run_cli("impl-advance", check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        self.assertIn("t-001", result.stderr)
        self.assertIn(".commit-sha", result.stderr)

    def test_nonexistent_recorded_commit_refuses(self):
        missing = "f" * 40
        self.green("t-001", missing)
        self.green("t-002", self.base)
        result = self.run_cli("impl-advance", check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        self.assertIn("t-001", result.stderr)
        self.assertIn(missing, result.stderr)
        self.assertIn("does not exist", result.stderr)

    def test_commit_on_other_branch_is_not_mission_delivery(self):
        shas = self.dangling_tickets()
        self.git("branch", "other-mission", shas[-1])
        result = self.run_cli("impl-advance", check=False)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        for ticket, sha in zip(self.plan, shas):
            self.assertIn(ticket["id"], result.stderr)
            self.assertIn(sha, result.stderr)
        self.assertIn("lcars/m-429", result.stderr)

    def test_verify_tally_distinguishes_green_from_delivered(self):
        shas = self.dangling_tickets()
        state = self.read("state.json")
        state["stage"] = "verify"
        dump(self.md / "state.json", state)
        result = self.run_cli("verify-summary")
        self.assertIn("2/2 ticket(s) green; 0/2 green and reachable", result.stdout)
        self.assertIn("t-001", result.stdout)
        self.assertIn("NOT delivered", result.stdout)
        self.git("update-ref", "refs/heads/lcars/m-429", shas[-1], self.base)
        result = self.run_cli("verify-summary")
        self.assertIn("2/2 ticket(s) green; 2/2 green and reachable", result.stdout)

    def test_delivery_is_rechecked_after_full_suite_before_verify(self):
        shas = self.dangling_tickets()
        self.git("update-ref", "refs/heads/lcars/m-429", shas[-1], self.base)
        for ticket, name, parent in zip(self.plan, ("alpha", "beta"), (self.base, shas[0])):
            directory = self.md / "tickets" / ticket["id"]
            result = json.loads((directory / "result.json").read_text())
            path = f"packages/{name}/base.test.js"
            ticket["testFiles"] = result["newTests"] = [path]
            dump(directory / "result.json", result)
            write(directory / ".commit-base", parent + "\n")
            digest = hashlib.sha256((self.repo / path).read_bytes()).hexdigest()
            write(directory / "proof-tests.sha256", f"{digest}  {path}\n")
        dump(self.md / "approved-plan.json", self.plan)
        config_path = self.md.parent.parent / "config.json"
        config = json.loads(config_path.read_text())
        config["testCommand"] = (
            'git update-ref refs/heads/lcars/m-429 "$S429_BASE"; '
            'node --test "$LCARS_TESTS_DIR"')
        dump(config_path, config)
        self.env["S429_BASE"] = self.base
        result = self.run_cli("impl-advance", check=False)
        self.assertEqual(self.git("rev-parse", "lcars/m-429").stdout.strip(), self.base,
                         "the proof runner must actually move the Mission ref")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        self.assertIn("t-001", result.stderr)
        self.assertIn("t-002", result.stderr)

    def worker(self):
        adapter = self.repo / ".git/adapter.sh"
        write(adapter, """#!/usr/bin/env bash
printf '0\\n' >"$4/.worker.rc"
[ "$LCARS_WORKER_ROLE" = implement-tdd ] || exit 0
case "$(basename "$PWD")" in
  t-001) name=alpha; ticket=t-001 ;;
  t-002) name=beta; ticket=t-002 ;;
  *) exit 98 ;;
esac
printf '%s\\n' "$5" >"$S429_MISSION/prompt-$ticket"
printf 'module.exports = 2;\\n' >"packages/$name/value.js"
cat >"packages/$name/value.test.js" <<'JS'
const {test} = require('node:test');
const assert = require('node:assert/strict');
test('delivered value is two', () => assert.equal(require('./value.js'), 2));
JS
cat >"$4/result.json" <<JSON
{"ticketId":"$ticket","passed":true,"attempts":1,"summary":"Deliver $name",
 "newTests":["packages/$name/value.test.js"],"testEdits":[],"flipFlop":"expected"}
JSON
if [ "${S429_BLOCK_COMMIT:-0}" = 1 ]; then
  mkdir -p "$S429_MISSION/tickets/$ticket/.commit-sha"
fi
if [ "${S429_REJECT:-0}" = 1 ]; then
  printf 'module.exports = 3;\\n' >packages/beta/value.js
  python3 - <<'PY'
import os
from pathlib import Path
import shutil
Path("packages/alpha/new file.bin").write_bytes(b"worker\\x00binary\\xff\\n")
Path("packages/alpha/new.ignored").write_text("recover ignored work too\\n")
Path("packages/alpha/tool.sh").write_text("#!/bin/sh\\necho recovered\\n")
Path("packages/alpha/tool.sh").chmod(0o755)
Path("packages/alpha/link").symlink_to("new file.bin")
shutil.copytree(".", Path(os.environ["S429_MISSION"]) / "expected",
                symlinks=True, dirs_exist_ok=True,
                ignore=shutil.ignore_patterns(".git", "pre-existing.txt"))
PY
  git add packages/alpha/value.js
  if [ "${S429_BLOCK_PATCH:-0}" = 1 ]; then
    mkdir -p "$S429_MISSION/tickets/$ticket/rejected-attempt-1.patch"
  fi
fi
""")
        self.env["LCARS_WORKER_ADAPTER"] = str(adapter)
        self.env["S429_MISSION"] = str(self.md)

    def prepare_park(self, policy="park"):
        self.worker()
        self.env["S429_REJECT"] = "1"
        dump(self.md / "approved-plan.json", self.plan[:1])
        dump(self.md / "waves.json", [{"wave": 1, "tickets": [
            {"id": "t-001", "issue": None}]}])
        order = {"id": "s429-order", "schema": "lcars-work-order-v1",
                 "merge_policy": "wait", "ceiling_policy": policy}
        dump(self.md.parent.parent / "autopilot.json", {
            "scope": ["M0"], "missions": {"M0": {"id": "m-429"}},
            "workOrder": order,
            "delegates": {"d-429": {"unit": "M0", "mission": "m-429"}},
        })
        seat = self.md.parent.parent / "delegates/d-429"
        write(seat / "BRIEF.md", "Own M0 in the disposable S429 fixture.\n")
        (seat / "OPEN").touch()
        self.env["LCARS_ECH_AS"] = "d-429"
        dump(self.md / "work-order.json", order)
        config = json.loads((self.md.parent.parent / "config.json").read_text())
        config["worktreeSetupCommand"] = "printf 'pre-existing\\n' >pre-existing.txt"
        dump(self.md.parent.parent / "config.json", config)

    def tree(self, root):
        return {
            path.relative_to(root).as_posix():
                ("link", os.readlink(path)) if path.is_symlink() else
                (stat.S_IMODE(path.stat().st_mode), path.read_bytes())
            for path in root.rglob("*")
            if ".git" not in path.relative_to(root).parts
            and (path.is_file() or path.is_symlink())
            and path.name != "pre-existing.txt"
        }

    def test_park_patch_reconstructs_worker_tree_including_new_files(self):
        self.prepare_park()
        wt = self.md / "worktrees/t-001"
        result = self.run_cli("implement")
        expected = self.tree(self.md / "expected")
        self.assertIn("packages/alpha/new file.bin", expected)
        directory = self.md / "tickets/t-001"
        patch = directory / "rejected-attempt-1.patch"
        self.assertTrue(patch.is_file(), result.stdout + result.stderr)
        self.assertTrue((directory / "rejected-result.json").is_file())
        self.assertFalse(wt.exists(), "preservation must not leak the worker worktree")
        recovery = self.repo / ".git/recovered"
        self.git("worktree", "add", "-q", "--detach", str(recovery), self.base)
        self.git("-C", str(recovery), "apply", "--binary", str(patch))
        self.assertEqual(self.tree(recovery), expected)
        self.assertFalse((recovery / "pre-existing.txt").exists())
        self.assertFalse((directory / "result.json").exists())
        self.assertEqual(self.read("state.json")["stage"], "implement")
        self.git("worktree", "remove", "--force", str(recovery))

    def test_patch_write_failure_is_loud_and_retains_worker_tree(self):
        self.prepare_park()
        self.env["S429_BLOCK_PATCH"] = "1"
        result = self.run_cli("implement", check=False)
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("could not preserve rejected work", output)
        self.assertIn("t-001", output)
        wt = self.md / "worktrees/t-001"
        self.assertTrue(wt.is_dir(), output)
        self.assertEqual(self.tree(wt), self.tree(self.md / "expected"))
        self.assertFalse((self.md / "tickets/t-001/result.json").exists())
        self.assertEqual(self.read("state.json")["stage"], "implement")

    def test_release_records_patch_recipe_and_next_worker_receives_it(self):
        self.prepare_park()
        self.run_cli("implement")
        previous = self.read("decisions.json")["decisions"]
        patch = self.md / "tickets/t-001/rejected-attempt-1.patch"
        self.run_cli("release-ticket", "--ticket", "t-001",
                     "--detail", "Proof-scope diagnosis repaired.")
        decisions = self.read("decisions.json")["decisions"]
        self.assertEqual(decisions[:-1], previous, "the ledger must remain append-only")
        release = decisions[-1]
        self.assertEqual(release["policy"], "release")
        self.assertIn("Proof-scope diagnosis repaired.", release["reason"])
        self.assertIn(str(patch), release["reason"])
        self.assertIn(self.base, release["reason"])
        self.assertIn("git apply", release["reason"])
        self.assertIn("NOT marked green", release["detail"])
        self.assertFalse((self.md / "tickets/t-001/result.json").exists())
        self.env["S429_REJECT"] = "0"
        self.run_cli("implement")
        prompt = (self.md / "prompt-t-001").read_text()
        self.assertIn(str(patch), prompt)
        self.assertIn("git apply", prompt)
        self.assertIn("rerun all proof gates", prompt)

    def test_commit_record_write_failure_does_not_deliver_ticket(self):
        self.worker()
        self.env["S429_BLOCK_COMMIT"] = "1"
        result = self.run_cli("implement-ticket", "--ticket", "t-001", check=False)
        output = result.stdout + result.stderr
        self.assertFalse((self.md / "tickets/t-001/result.json").exists(), output)
        self.assertEqual(self.read("state.json")["stage"], "implement")
        self.assertIn("could not record", output)
        self.assertIn(".commit-sha", output)
        self.assertNotIn("IMPLEMENT: result saved", output)
        self.assertTrue((self.md / "tickets/t-001/rejected-result.json").is_file(),
                        "failing closed must not lose the rejected worker's declarations")

    def test_ordinary_green_wave_advances_with_reachable_landed_records(self):
        self.worker()
        state = self.read("state.json")
        state.update(prUrl="https://example.invalid/pull/429", prNumber=429)
        dump(self.md / "state.json", state)
        result = self.run_cli("drive", "--step", check=False)
        output = result.stdout + result.stderr
        output += "\n".join(path.read_text() for path in
                            (self.md / "tickets").glob("*/gate-signal.txt"))
        self.assertEqual(result.returncode, 0, output)
        self.assertEqual(self.read("state.json")["stage"], "verify", output)
        for count, (ticket, name) in enumerate(zip(self.plan, ("alpha", "beta")), 3):
            directory = self.md / "tickets" / ticket["id"]
            sha = (directory / ".commit-sha").read_text().strip()
            base = (directory / ".commit-base").read_text().strip()
            self.assertNotEqual(sha, base)
            self.git("merge-base", "--is-ancestor", base, sha)
            self.git("merge-base", "--is-ancestor", sha, "lcars/m-429")
            self.assertEqual(self.git("show", f"lcars/m-429:packages/{name}/value.js").stdout,
                             "module.exports = 2;\n")
            checkout = self.repo / ".git" / f"checkout-{ticket['id']}"
            self.git("worktree", "add", "-q", "--detach", str(checkout), sha)
            try:
                tests = self.call(
                    "node", "--test", "--test-reporter=tap",
                    *sorted(str(path) for path in checkout.glob("packages/*/*.test.js")))
                self.assertIn(f"# tests {count}\n", tests.stdout)
                self.assertIn(f"# pass {count}\n", tests.stdout)
                self.assertIn("# fail 0\n", tests.stdout)
            finally:
                self.git("worktree", "remove", str(checkout))
        self.assertNotIn("missing .commit-base", output)
        self.assertFalse((self.md / "worktrees").exists())
        events = [json.loads(line) for line in
                  (self.md / "events.jsonl").read_text().splitlines()]
        completed = [e for e in events if e["type"] == "stage_done"
                     and e.get("stage") == "implement"]
        self.assertEqual(len(completed), 1, events)
        self.assertIn("2/2 green and reachable", completed[0]["detail"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
