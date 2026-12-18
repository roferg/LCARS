"""Default-on S399 known-broken controls; mutate disposable source copies only."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time


SCRATCH = Path(".s399/tmp")
start = time.monotonic()
mutants = [
    ("switch-captain", "lcars-run/run.sh", [
        ('  local ref="$1" stage="${2:-}"',
         '  local ref="$1" stage="${2:-}"\n  "$GIT_BIN" checkout "$ref"'),
    ], ["test_drive_success_preserves_primary_bytes",
        "test_drive_failure_preserves_primary_bytes"]),
    ("direct-primary-fallback", "lcars-run/run.sh", [
        ('  if [ -z "${LCARS_TICKET_WT_BASE:-}" ]; then',
         '  if false; then'),
        ('  if [ "$("$GIT_BIN" rev-parse --git-dir)" = "$("$GIT_BIN" rev-parse --git-common-dir)" ]; then',
         '  if false; then'),
    ], ["test_direct_ticket_failure_preserves_primary_bytes"]),
    ("tip-only-pick", "lcars-run/run.sh", [
        ('cherry-pick --allow-empty "${picks[@]}"',
         'cherry-pick --allow-empty "$sha"'),
    ], ["test_commit_chain_lands_without_squashing"]),
    ("late-ticket-base", "lcars-run/run.sh", [
        ('    "$GIT_BIN" rev-parse HEAD >"$(ticket_dir "$TICKET")/.commit-base"',
         '    : >"$(ticket_dir "$TICKET")/.commit-base"'),
    ], ["test_direct_ticket_failure_preserves_primary_bytes"]),
    ("allow-spinners", "lcars-run/worker-load-policy.py", [
        ('name in ("yes", "stress", "stress-ng")',
         'name in ("stress", "stress-ng")'),
    ], ["test_worker_refuses_synthetic_load"]),
    ("allow-shell-busy-loop", "lcars-run/worker-load-policy.py", [
        ('if condition in ([":"], ["true"])',
         'if False and condition in ([":"], ["true"])'),
    ], ["test_claude_worker_refuses_busy_loop"]),
    ("allow-python-busy-loop", "lcars-run/worker-load-policy.py", [
        ('if node.test.value and all(', 'if False and node.test.value and all('),
    ], ["test_python_worker_refuses_busy_loop"]),
    ("block-honest-work", "lcars-run/worker-load-policy.py", [
        ('def synthetic(command):', 'def synthetic(command):\n    return True'),
    ], ["test_cpu_heavy_real_test_is_allowed",
        "test_legitimate_command_shapes_are_allowed"]),
    ("unhook-copilot", "lcars-run/worker-adapter.sh", [
        ("        '--plugin-dir' \"$outdir/.load-policy\" \\\n", ""),
    ], ["test_worker_refuses_synthetic_load"]),
    ("unhook-claude", "lcars-run/worker-adapter.sh", [
        ("      printf '%s\\n' '--settings' \"$outdir/.load-policy/settings.json\"\n", ""),
    ], ["test_claude_worker_refuses_busy_loop"]),
    ("hire-in-primary", "lcars-run/worker-adapter.sh", [
        ('  if [ "$(git rev-parse --is-inside-work-tree 2>/dev/null)" != true ] \\\n'
         '      || [ "$(git rev-parse --git-dir)" = "$(git rev-parse --git-common-dir)" ]; then',
         '  if false; then'),
    ], ["test_adapter_refuses_primary_checkout"]),
    ("advance-unlanded-ticket", "lcars-run/run.sh", [
        ('            lcars_state_set "$STATE" awaitingHuman true\n'
         '            lcars_state_set_string "$STATE" pendingQuestion "Ticket $TICKET is green but not landed: $replay_reason"',
         '            lcars_state_set "$STATE" awaitingHuman false\n'
         '            lcars_state_set_string "$STATE" pendingQuestion "Ticket $TICKET is green but not landed: $replay_reason"'),
    ], ["test_direct_landing_refusal_parks_without_primary_changes"]),
]
dead = 0
for name, source, edits, cases in mutants:
    with tempfile.TemporaryDirectory(prefix=f"mutant-{name}-", dir=SCRATCH) as tmp:
        target = Path(tmp) / "skills"
        shutil.copytree("skills", target)
        path = target / source
        text = path.read_text()
        for old, new in edits:
            if text.count(old) != 1:
                raise RuntimeError(f"{name}: mutation anchor occurs {text.count(old)} times")
            text = text.replace(old, new, 1)
        path.write_text(text)
        env = dict(os.environ, S399_SKILLS=str(target))
        result = subprocess.run(
            ["python3", "tests/lib/runway-hygiene.py",
             *(f"Hygiene.{case}" for case in cases)],
            env=env, text=True, capture_output=True, timeout=75)
        output = result.stdout + result.stderr
        # A crash/import error is not proof that a behavioral assertion caught it.
        killed = result.returncode != 0 and "FAIL:" in output and "ERROR:" not in output
        print(f"{name}: {'KILLED' if killed else 'SURVIVED/INVALID'}")
        if not killed:
            print(output)
        dead += killed
print(f"S399 mutations: {dead}/{len(mutants)} killed; "
      f"ELAPSED {time.monotonic() - start:.1f}s")
raise SystemExit(dead != len(mutants))
