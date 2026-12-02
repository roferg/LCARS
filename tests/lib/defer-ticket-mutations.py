"""Broken variants of ticket deferral, driven through its public command."""
import os
from pathlib import Path
import re
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
HAPPY = "test_move_preserves_spec_and_unblocks_later_wave"
GRAPH = "test_external_prerequisites_are_recorded_not_dangling"
MUTATIONS = [
    ("hire-a-worker", "helper", 'state = load(mission / "state.json")',
     'state = load(mission / "state.json")\n    '
     '__import__("subprocess").run(["claude", "--model", "sonnet"], check=False)', HAPPY),
    ("lose-spec", "helper", "scheduled = externalize_dependencies(raw)",
     'scheduled = externalize_dependencies(raw.replace("Keep  spaces", "Lost spec"))', HAPPY),
    ("lose-criteria", "helper", "scheduled = externalize_dependencies(raw)",
     'scheduled = encoded(dict(ticket, acceptanceCriteria=[])).decode()', HAPPY),
    ("lose-identity", "helper", "scheduled = externalize_dependencies(raw)",
     'scheduled = encoded(dict(ticket, id="t-lost")).decode()', HAPPY),
    ("lose-source-bytes", "helper", "shutil.copy2(path, source / name)",
     'shutil.copy2(path, source / name)\n                '
     'if name == "approved-plan.json":\n                    '
     '(source / name).write_bytes(b"[]")', HAPPY),
    ("lose-prd-bytes", "helper", "shutil.copy2(path, source / name)",
     'shutil.copy2(path, source / name)\n                '
     'if name == "prd.md":\n                    '
     '(source / name).write_bytes(b"lost")', HAPPY),
    ("lose-manifest", "helper",
     'shutil.copytree(source / "manifests", destination / "manifests")',
     'shutil.copytree(source / "manifests", destination / "manifests")\n            '
     '(destination / "manifests/t-008.md").write_bytes(b"lost")', HAPPY),
    ("lose-proof-history", "helper",
     'shutil.copytree(mission / "tickets" / ticket_id,\n                            source / "ticket")',
     'shutil.copytree(mission / "tickets" / ticket_id,\n                            source / "ticket")\n'
     '            (source / "ticket/gate.log").write_bytes(b"lost")', HAPPY),
    ("lose-origin-archive", "helper", "os.rename(source, archive)",
     'os.rename(source, archive)\n        '
     '(archive / "approved-plan.json").write_bytes(b"[]")', HAPPY),
    ("leave-wave-blocked", "helper", '"waves.json": encoded(active_waves)',
     '"waves.json": encoded(waves)', HAPPY),
    ("leave-active-ticket", "helper", '"approved-plan.json": encoded(active_plan)',
     '"approved-plan.json": encoded(plan)', HAPPY),
    ("leave-unapproved-ticket", "helper",
     '[t for t in load(mission / "plan.json") if t["id"] != ticket_id]',
     'load(mission / "plan.json")', HAPPY),
    ("leave-origin-parked", "helper", 'new_state.pop("awaitingHuman", None)',
     'new_state["awaitingHuman"] = True', HAPPY),
    ("unpark-follow-on", "helper", '"awaitingHuman": True, "pendingQuestion": question',
     '"awaitingHuman": False, "pendingQuestion": question', HAPPY),
    ("lose-origin-audit", "helper", 'new_state.setdefault("deferredTickets", []).append(record)',
     'new_state["deferredTickets"] = []', HAPPY),
    ("lose-follow-on-audit", "helper", '"deferredFrom": record',
     '"deferredFrom": dict(record, reason="lost")', HAPPY),
    ("lose-source-mission", "helper", '"fromMission": state["id"]',
     '"fromMission": "lost"', HAPPY),
    ("lose-destination-mission", "helper", '"toMission": follow_id',
     '"toMission": "lost"', HAPPY),
    ("lose-source-issue", "helper", 'next(t.get("issue") for w in waves',
     'next(None for w in waves', HAPPY),
    ("dangling-prerequisites", "helper", "scheduled = externalize_dependencies(raw)",
     "scheduled = raw", GRAPH),
    ("lose-prerequisite-record", "helper", '"dependencies": ticket.get("dependencies", [])',
     '"dependencies": []', GRAPH),
    ("allow-delivered", "helper", 'if result.exists() and load(result).get("passed") is True:',
     "if False:", "test_refuses_delivered_ticket"),
    ("allow-committed", "helper",
     'if (mission / "tickets" / ticket_id / ".commit-sha").exists():',
     "if False:", "test_refuses_committed_ticket"),
    ("allow-dependents", "helper", "if dependents:", "if False:",
     "test_refuses_named_dependents"),
    ("allow-empty-origin", "helper", "if len(plan) <= 1:", "if False:",
     "test_refuses_empty_origin"),
    ("remove-unknown-refusal", "helper", "if ticket is None:", "if False:",
     "test_refuses_unknown_ticket"),
    ("allow-unrelated-gate", "helper", 'if state.get("awaitingHuman"):',
     "if False:", "test_refuses_unrelated_gate"),
    ("overwrite-destination", "helper", "if follow.exists() or archive.exists():",
     "if False:", "test_refuses_existing_destination"),
    ("allow-wrong-stage", "driver", "  require_stage implement", "  :",
     "test_refuses_wrong_stage"),
    ("allow-empty-reason", "driver",
     '  [ -n "${EV_DETAIL//[[:space:]]/}" ] || die "deferral needs a reason — pass --detail <reason>."',
     "  :", "test_refuses_missing_reason"),
    ("allow-whitespace-reason", "driver",
     '  [ -n "${EV_DETAIL//[[:space:]]/}" ]',
     '  [ -n "$EV_DETAIL" ]', "test_refuses_missing_reason"),
    ("ignore-live-driver", "driver",
     '  acquire_driver_lock || die "a driver is running for $MISSION_ID — run '
     '$pause_cmd and wait for it to stop before deferring."',
     "  :", "test_refuses_live_driver"),
    ("invent-pause-verb", "driver",
     "printf -v pause_cmd 'bash %q pause %q'",
     "printf -v pause_cmd 'bash %q warp %q'", "test_refuses_live_driver"),
    ("break-foreign-repo-hint", "helper",
     '["bash", run_script, "drive", "--mission", state["id"]]',
     '["bash", "skills/lcars-run/run.sh", "drive", "--mission", state["id"]]',
     "test_hints_resolve_from_foreign_repo"),
    ("allow-init-scaffold", "driver",
     '  if mission_is_initialization && init_is_scaffold_ticket "$TICKET"; then',
     "  if false; then", "test_refuses_initialization_scaffold"),
    ("ignore-wave-scaffold-order", "driver",
     '  if mission_is_initialization && init_is_scaffold_ticket "$TICKET"; then',
     '  if mission_is_initialization && [ "$TICKET" = "t-never" ]; then',
     "test_refuses_wave_scaffold_even_if_plan_reordered"),
    ("reject-all-initialization", "driver",
     '  if mission_is_initialization && init_is_scaffold_ticket "$TICKET"; then',
     "  if mission_is_initialization; then", "test_non_scaffold_initialization_ticket_can_move"),
    ("retry-deferred-origin", "retry-driver", '  if [ -f "$deferred" ] &&',
     "  if false &&", "test_origin_cannot_retry_deferred_ticket"),
]


def main():
    scratch = Path(os.environ.get("LCARS_TEST_SCRATCH", ROOT / ".s381"))
    scratch.mkdir(exist_ok=True)
    baseline = subprocess.run(
        ["python3", "tests/lib/defer-ticket.test.py"], cwd=ROOT,
        text=True, capture_output=True, timeout=120)
    if baseline.returncode:
        print("Unmodified controls are not green:\n" + baseline.stdout + baseline.stderr)
        return 1
    count = re.search(r"Ran (\d+) tests", baseline.stderr).group(1)
    print(f"Unmodified controls: {count}/{count} passed", flush=True)
    killed = 0
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        base = Path(tmp)
        skills = base / "skills"
        skills.mkdir()
        for path in (ROOT / "skills").iterdir():
            if path.name != "lcars-run":
                (skills / path.name).symlink_to(path, target_is_directory=path.is_dir())
        run = skills / "lcars-run"
        run.mkdir()
        for path in (ROOT / "skills/lcars-run").iterdir():
            if path.name not in ("run.sh", "defer-ticket.py"):
                (run / path.name).symlink_to(path, target_is_directory=path.is_dir())
        original_driver = (ROOT / "skills/lcars-run/run.sh").read_text()
        original_helper = (ROOT / "skills/lcars-run/defer-ticket.py").read_text()
        for name, kind, old, new, control in MUTATIONS:
            driver, helper = original_driver, original_helper
            if kind == "driver":
                start = driver.index("cmd_defer_ticket() {")
                end = driver.index("\ncmd_implement_ticket() {", start)
                command = driver[start:end]
                assert command.count(old) == 1, (name, old)
                driver = driver[:start] + command.replace(old, new) + driver[end:]
                # Scope is also checked by the predicate shared with park advice.
                if name == "allow-wrong-stage":
                    scope = 'if state.get("stage") != "implement":'
                    assert helper.count(scope) == 1, (name, scope)
                    helper = helper.replace(scope, "if False:")
                if name in ("allow-init-scaffold", "ignore-wave-scaffold-order"):
                    scope = ('if state.get("missionType") == "initialization" '
                             'and ticket_id == first:')
                    assert helper.count(scope) == 1, (name, scope)
                    helper = helper.replace(scope, "if False:")
            elif kind == "retry-driver":
                assert driver.count(old) == 1, (name, old)
                driver = driver.replace(old, new)
            else:
                assert helper.count(old) == 1, (name, old)
                helper = helper.replace(old, new)
            (run / "run.sh").write_text(driver)
            (run / "defer-ticket.py").write_text(helper)
            env = dict(os.environ, LCARS_RUN_SCRIPT=str(run / "run.sh"),
                       PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run(
                ["python3", "tests/lib/defer-ticket.test.py", f"Deferral.{control}"],
                cwd=ROOT, env=env, text=True, capture_output=True, timeout=30)
            caught = result.returncode == 1 and "AssertionError" in result.stderr
            if name == "hire-a-worker":
                caught = caught and "worker-shim calls=1, --model=1" in result.stderr
            print(f"{'KILLED' if caught else 'SURVIVED'} {name}: {control}", flush=True)
            if caught:
                killed += 1
            else:
                print(result.stdout + result.stderr, flush=True)
        print(f"MUTATIONS: {killed}/{len(MUTATIONS)} killed")
        print("Unmodified worker shims: calls=0, --model=0. "
              "Deliberate hire mutant: shim calls=1, --model=1; real model calls=0.")
    return 0 if killed == len(MUTATIONS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
