"""Engine choices are proved at the adapter's public spawn boundary with PATH shims."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule


REPO = Path(__file__).resolve().parents[2]
ADAPTER = REPO / "skills/lcars-run/worker-adapter.sh"


class Routing(unittest.TestCase):
    def test_status_aggregates_repeated_spawns_without_erasing_engine_differences(self):
        self.assertEqual(self.spawn().returncode, 0)
        self.assertEqual(self.spawn(LCARS_WORKER_BIN=str(self.shims / "claude")).returncode, 0)
        ledger = self.lcars / "engine-spawns.jsonl"
        rows = [json.loads(line) for line in ledger.read_text().splitlines()]
        entries = [dict(rows[i % 2], recordedAt=1000 + i, outdir=f"attempt-{i}")
                   for i in range(905)]
        raw = "".join(json.dumps(row) + "\n" for row in entries)
        ledger.write_text(raw)
        result = subprocess.run(
            ["bash", str(REPO / "skills/lcars-eeh/ech.sh"), "status"],
            cwd=self.root, env={**self.env, "LCARS_ECH_CWD": ".",
                                "LCARS_VERSION_CHECK": "0"},
            text=True, capture_output=True, timeout=30)
        output = result.stdout + result.stderr
        self.assertIn("parallel slots in use:", output, "status must reach the full board")
        self.assertLess(len(output.splitlines()), 40)
        self.assertIn("count=453", output)
        self.assertIn("count=452", output)
        self.assertEqual(output.count("ENGINE CONTRADICTION:"), 1)
        self.assertEqual(output.count("Engine spawn:"), 1)
        self.assertEqual(ledger.read_text(), raw)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="lcars-engine-routing-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q", self.root], check=True)
        self.lcars = self.root / ".git/lcars"
        self.lcars.mkdir()
        self.shims = self.root / "bin"
        self.shims.mkdir()
        for engine in ("claude", "copilot", "override"):
            shim = self.shims / engine
            shim.write_text(
                "#!/usr/bin/env python3\n"
                "import json, os, sys\n"
                "with open(os.environ['SPAWNS'], 'a') as f:\n"
                "    f.write(json.dumps({'engine': os.path.basename(sys.argv[0]), "
                "'engineRecorded': os.path.isfile(os.path.join(os.environ['LCARS_WORK_OUT'], "
                "'.worker.engine.json')), "
                "'argv': sys.argv[1:]}) + '\\n')\n")
            shim.chmod(0o755)
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith("LCARS_WORKER_")}
        self.env.update(PATH=str(self.shims) + os.pathsep + os.environ["PATH"],
                        SPAWNS=str(self.root / "spawns.jsonl"))
        self.configure({"workers": "copilot"}, "copilot")

    def configure(self, engines, worker):
        (self.lcars / "autopilot.json").write_text(json.dumps({
            "engines": engines, "scope": [], "missions": {}, "drivers": {},
            "workOrder": {"schema": "lcars-work-order-v1", "id": "routing-proof",
                          "merge_policy": "wait"},
        }))
        (self.lcars / "config.json").write_text(json.dumps(
            {"workerBin": worker, "standup": "file"}))

    def spawn(self, role="research-questions", cli="claude", **env):
        return subprocess.run(
            ["bash", str(ADAPTER), "spawn", cli, "repo-read",
             str(self.root / role), "Return OK."],
            cwd=self.root, env={**self.env, "LCARS_WORKER_ROLE": role, **env},
            text=True, capture_output=True)

    def calls(self):
        path = self.root / "spawns.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_copilot_declaration_drives_spawn_not_legacy_cli(self):
        result = self.spawn(LCARS_WORKER_MODEL="claude-opus-5.5")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call["engine"] for call in self.calls()], ["copilot"])
        argv = self.calls()[0]["argv"]
        self.assertIn("--available-tools", argv)
        self.assertEqual(argv[argv.index("--model") + 1], "claude-opus-5.5")

    def test_claude_declaration_drives_claude_argv_and_model(self):
        self.configure({"workers": "claude"}, "claude")
        result = self.spawn(cli="copilot", LCARS_WORKER_MODEL="opus")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call["engine"] for call in self.calls()], ["claude"])
        argv = self.calls()[0]["argv"]
        self.assertEqual(argv[:1], ["-p"])
        self.assertIn("--disallowedTools", argv)
        self.assertNotIn("--available-tools", argv)
        self.assertEqual(argv[argv.index("--model") + 1], "opus")

    def test_conflicting_config_refuses_and_names_both_values_and_files(self):
        self.configure({"workers": "copilot"}, "claude")
        result = self.spawn()
        self.assertNotEqual(result.returncode, 0)
        for text in ("REFUSING", "copilot", "claude",
                     ".git/lcars/autopilot.json", ".git/lcars/config.json"):
            self.assertIn(text, result.stderr)
        self.assertEqual(self.calls(), [])

    def test_explicit_worker_override_beats_even_a_contradictory_table(self):
        self.configure({"workers": "copilot"}, "claude")
        result = self.spawn(LCARS_WORKER_BIN=str(self.shims / "override"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call["engine"] for call in self.calls()], ["override"])

    def test_mix_routes_named_roles_to_different_engines(self):
        self.configure({"workers": "mix",
                        "routing": "Research: Claude; validation: Copilot"}, "")
        first = self.spawn(LCARS_WORKER_MODEL="opus")
        second = self.spawn(role="validate", LCARS_WORKER_MODEL="claude-opus-5.5")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual([call["engine"] for call in self.calls()], ["claude", "copilot"])

    def test_mix_missing_named_role_refuses_by_name_without_spawn(self):
        self.configure({"workers": "mix", "routing": "research: Claude"}, "")
        result = self.spawn(role="validation-helper")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("validation-helper", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_orchestrator_only_table_refuses_instead_of_silent_worker_fallback(self):
        self.configure({"settledBy": "captain", "settledAt": 1,
                        "orchestrator": {"engine": "claude"}}, "copilot")
        result = self.spawn(cli="copilot")
        self.assertNotEqual(result.returncode, 0)
        for text in ("missing engines.workers", "autopilot.json",
                     "workerBin=copilot", "config.json", "no worker spawned"):
            self.assertIn(text, result.stderr)
        self.assertEqual(self.calls(), [])

    def test_each_spawn_records_declared_and_observed_engine_beside_argv(self):
        result = self.spawn(LCARS_WORKER_BIN=str(self.shims / "claude"))
        self.assertEqual(result.returncode, 0, result.stderr)
        observation = self.root / "research-questions/.worker.engine.json"
        self.assertTrue(observation.is_file(), "spawn must leave an engine observation")
        observed = json.loads(observation.read_text())
        self.assertEqual(observed["role"], "research-questions")
        self.assertEqual(observed["engine"], "claude")
        self.assertEqual(observed["declared"], "copilot")
        self.assertEqual(observed["source"], "env")
        self.assertTrue(observed["mismatch"])
        self.assertEqual(observed["binary"], str(self.shims / "claude"))
        ledger = self.lcars / "engine-spawns.jsonl"
        self.assertEqual(json.loads(ledger.read_text()), observed)

    def test_ech_status_exposes_declared_observed_difference(self):
        self.assertEqual(self.spawn(LCARS_WORKER_BIN=str(self.shims / "claude")).returncode, 0)
        result = subprocess.run(
            ["bash", str(REPO / "skills/lcars-eeh/ech.sh"), "status"],
            cwd=self.root, env={**self.env, "LCARS_ECH_CWD": ".",
                                "LCARS_VERSION_CHECK": "0"},
            text=True, capture_output=True)
        output = result.stdout + result.stderr
        for text in ("ENGINE CONTRADICTION", "research-questions",
                     "declared=copilot", "observed=claude", "source=env"):
            self.assertIn(text, output)

    def test_published_standup_exposes_the_same_engine_difference(self):
        self.assertEqual(self.spawn(LCARS_WORKER_BIN=str(self.shims / "claude")).returncode, 0)
        result = subprocess.run(
            ["bash", str(REPO / "skills/lcars-standup/standup.sh"), "--run"],
            cwd=self.root, env=self.env, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        page = (self.lcars / "standups/latest/index.html").read_text()
        for text in ("ENGINE CONTRADICTION", "research-questions",
                     "declared=copilot", "observed=claude", "source=env"):
            self.assertIn(text, page)

    def test_driver_resolves_engine_before_translating_stage_model(self):
        subprocess.run(["git", "-C", str(self.root), "fetch", "-q",
                        str(REPO), "HEAD:refs/heads/proof"], check=True)
        mission = self.lcars / "missions/routing"
        mission.mkdir(parents=True)
        (mission / "state.json").write_text(json.dumps({
            "id": "routing", "branch": "proof", "stage": "research",
            "base": "proof",
        }, indent=2))
        tree = self.root / "isolated"
        subprocess.run(["git", "-C", str(self.root), "worktree", "add", "-q",
                        "--detach", str(tree), "proof"], check=True)
        subprocess.run(["python3", str(REPO / "skills/lcars-run/worktree-owner.py"),
                        "record", str(tree), "stage", "routing"], cwd=self.root, check=True)
        self.configure({"workers": "claude"}, "claude")
        (self.lcars / "config.json").write_text(json.dumps({
            "workerBin": "claude", "stages": {"research": {"model": "sonnet"}},
        }))
        result = subprocess.run(
            ["bash", str(REPO / "skills/lcars-run/run.sh"),
             "spawn-stage", "--mission", "routing", "research-questions"],
            cwd=tree, env={**self.env, "LCARS_WORKER_BIN": str(self.shims / "copilot"),
                                "LCARS_WORKER_BIN_INTERNAL": "1",
                                "LCARS_WORKER_CLI": "copilot",
                                "LCARS_WORKER_HANG_SECS": "0"},
            text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([call["engine"] for call in self.calls()], ["claude"],
                         result.stdout + result.stderr)
        argv = self.calls()[0]["argv"]
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")

    def test_saved_brief_fields_drive_spawn_when_matrix_only_records_orchestrator(self):
        run = json.loads((self.lcars / "autopilot.json").read_text())
        run["workOrder"]["fields"] = {"engines": {"workers": "copilot",
                                                 "orchestrator": "claude"}}
        run["engines"] = {"orchestrator": {"engine": "claude"}}
        (self.lcars / "autopilot.json").write_text(json.dumps(run))
        result = self.spawn()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call["engine"] for call in self.calls()], ["copilot"])
        observed = json.loads((self.root / "research-questions/.worker.engine.json").read_text())
        self.assertEqual(observed["source"], "workOrder.fields.engines.workers")

    def test_brief_and_matrix_disagreement_refuses_instead_of_picking_a_winner(self):
        run = json.loads((self.lcars / "autopilot.json").read_text())
        run["workOrder"]["fields"] = {"engines": {"workers": "claude"}}
        (self.lcars / "autopilot.json").write_text(json.dumps(run))
        result = self.spawn()
        self.assertNotEqual(result.returncode, 0)
        for text in ("copilot", "claude", "engines.workers",
                     "workOrder.fields.engines.workers", "autopilot.json"):
            self.assertIn(text, result.stderr)
        self.assertEqual(self.calls(), [])

    def test_record_can_complete_the_captains_orchestrator_only_split(self):
        self.configure({"orchestrator": {"engine": "claude"}}, "copilot")
        result = subprocess.run(
            ["bash", str(REPO / "skills/lcars-eeh/ech.sh"), "record",
             "engines.workers", "copilot"], cwd=self.root, env=self.env,
            text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = json.loads((self.lcars / "autopilot.json").read_text())
        self.assertEqual(saved["engines"]["orchestrator"], {"engine": "claude"})
        self.assertEqual(self.spawn().returncode, 0)
        self.assertEqual([call["engine"] for call in self.calls()], ["copilot"])

    def test_explicit_override_survives_invalid_mix_routing(self):
        self.configure({"workers": "mix", "routing": "not a route"}, "claude")
        result = self.spawn(LCARS_WORKER_BIN=str(self.shims / "override"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([call["engine"] for call in self.calls()], ["override"])
        self.assertIn("override", result.stderr)

    def test_mix_accepts_recorded_role_map(self):
        self.configure({"workers": "mix"}, "copilot")
        routing = {"research-questions": "claude", "validate": "copilot"}
        result = subprocess.run(
            ["bash", str(REPO / "skills/lcars-eeh/ech.sh"), "record",
             "engines.routing", json.dumps(routing)], cwd=self.root, env=self.env,
            text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.spawn().returncode, 0)
        self.assertEqual(self.spawn(role="validate").returncode, 0)
        self.assertEqual([call["engine"] for call in self.calls()], ["claude", "copilot"])

    def test_engine_is_recorded_before_worker_can_hang_or_exit(self):
        result = self.spawn()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.calls()[0]["engineRecorded"],
                        "the running worker must already have its spawn observation")

    def test_explicit_override_survives_an_unreadable_engine_declaration(self):
        for content in ('{"engines": null}', '{"engines":'):
            with self.subTest(content=content):
                (self.lcars / "autopilot.json").write_text(content)
                result = self.spawn(LCARS_WORKER_BIN=str(self.shims / "override"))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("declaration unavailable", result.stderr)
        self.assertEqual([call["engine"] for call in self.calls()], ["override", "override"])

    def test_empty_recorded_engine_table_is_not_a_legacy_default(self):
        self.configure({}, "copilot")
        result = self.spawn(cli="copilot")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing engines.workers", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_contradictory_mission_pin_also_refuses_without_spawn(self):
        state = self.lcars / "state.json"
        state.write_text('{"workerBin": "claude"}')
        result = self.spawn(LCARS_WORKER_STATE=str(state))
        self.assertNotEqual(result.returncode, 0)
        for text in ("copilot", "claude", "state.json", "autopilot.json"):
            self.assertIn(text, result.stderr)
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
