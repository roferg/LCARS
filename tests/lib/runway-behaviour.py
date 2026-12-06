"""S382: real runner controls at the flip-flop CLI, including broken variants."""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import time


ROOT = Path.cwd()
RUN = ROOT / os.environ.get("LCARS_RUN_SCRIPT", "skills/lcars-run/run.sh")
SCRATCH = ROOT / os.environ.get("LCARS_RUNWAY_SCRATCH", ".s382")
SCRATCH.mkdir(exist_ok=True)


def command(args, cwd=ROOT, env=None, check=True):
    result = subprocess.run(
        args, cwd=cwd, env=env, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=180,
    )
    if check and result.returncode:
        raise RuntimeError(f"{args}: exit {result.returncode}\n{result.stdout}")
    return result


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def dump(path, value):
    write(path, json.dumps(value))


def git(repo, *args):
    return command(["git", *args], repo).stdout.strip()


def fixture(base, runner, inert=False, unscoped=False, dead=False, partial_dead=False,
            skipped=False):
    repo = base / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "fixture")
    git(repo, "config", "user.name", "S382")
    git(repo, "config", "user.email", "s382@example.invalid")
    write(repo / ".gitignore", "node_modules\n")
    if runner == "playwright":
        test = (
            "const {test, expect} = require('@playwright/test');\n"
            "const value = require('../value');\n"
            "test('value', () => expect(value).toBe(2));\n"
        )
        script = 'node node_modules/@playwright/test/cli.js test --workers=1 --reporter=line'
        write(repo / "playwright.config.js",
              "module.exports = {testDir: './tests', outputDir: './artifacts'};\n")
    elif runner == "pnpm":
        test = (
            "import {test, expect} from 'vitest';\n"
            "import value from '../value.js';\n"
            "test('value', () => expect(value).toBe(2));\n"
        )
        script = "pnpm --filter runner test"
        dump(repo / "package.json", {"name": "root", "private": True})
        write(repo / "pnpm-workspace.yaml", "packages:\n  - runner\n")
        dump(repo / "runner/package.json", {
            "name": "runner", "private": True,
            "scripts": {"test": "vitest run --no-cache --maxWorkers=1 --no-file-parallelism"},
        })
    else:
        test = (
            "const {test} = require('node:test');\n"
            "const assert = require('node:assert/strict');\n"
            "test('value', () => assert.equal(require('../value'), 2));\n"
        )
        script = "node --test --test-concurrency=1"
    prefix = "runner/" if runner == "pnpm" else ""
    suffix = "spec.js" if runner == "playwright" else "test.js"
    tests = [f"{prefix}tests/a.{suffix}", f"{prefix}tests/b.{suffix}"]
    # A tracked undeclared sibling forces the narrowing control to run.
    sibling = "other" if runner == "playwright" else "tests"
    write(repo / f"{prefix}{sibling}/smoke.test.js", test)
    write(repo / f"{prefix}value.js",
          "export default 1;\n" if runner == "pnpm" else "module.exports = 1;\n")
    # Workspace dependencies resolve from the root, leaving the pnpm leaf
    # without node_modules even though its runner is fully provisioned.
    dispatch = (
        '#!/usr/bin/env bash\n'
        f'{script} "${{LCARS_TESTS_DIR:-tests}}"\n'
    )
    if unscoped:
        dispatch = f"#!/usr/bin/env bash\n{script} tests\n"
    parent_dispatch = dispatch
    if dead:
        parent_dispatch = "#!/usr/bin/env bash\nexec ./missing-runner\n"
    if partial_dead:
        parent_dispatch = (
            'case "${LCARS_TESTS_DIR:-}" in */b.test.js) exec ./missing-runner ;; esac\n'
            + dispatch
        )
    write(repo / f"{prefix}dispatch.sh", parent_dispatch)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "parent")
    parent = git(repo, "rev-parse", "HEAD")
    write(repo / f"{prefix}dispatch.sh", dispatch)
    for path in tests:
        write(repo / path, test)
    if partial_dead:
        write(repo / tests[0],
              "const {test} = require('node:test'); test('smoke', () => {});\n")
    if inert:
        write(repo / tests[1], "// This declared file defines no tests.\n")
    if skipped:
        write(repo / tests[1], test.replace("test('value'", "test.skip('value'"))
    write(repo / f"{prefix}value.js",
          "export default 2;\n" if runner == "pnpm" else "module.exports = 2;\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "tip")
    (repo / "node_modules").symlink_to(base.parent / "tools/node_modules",
                                       target_is_directory=True)
    md = repo / ".git/lcars/missions/m-001"
    dump(md / "state.json", {"id": "m-001", "stage": "implement", "type": "feature"})
    dump(md / "tickets/t-001/result.json", {
        "ticketId": "t-001", "passed": True, "attempts": 1,
        "newTests": tests, "testEdits": [], "flipFlop": "expected",
    })
    dump(repo / ".git/lcars/config.json", {
        "stack": "js", "testCommand": "bash dispatch.sh",
        "gateTimeout": 60,
        "worktreeSetupCommand":
            "ln -s " + shlex.quote(str(base.parent / "tools/node_modules")) + " node_modules",
    })
    return repo, parent, md


def gate(base, runner, **kwargs):
    repo, parent, md = fixture(base, runner, **kwargs)
    env = dict(os.environ, LCARS_GH_BIN="true", LCARS_GIT_BIN="git",
               TMPDIR=str(base), CI="1", NO_COLOR="1",
               LCARS_STATE_LIB=str(ROOT / "skills/lcars-init/lcars-state.sh"),
               LCARS_COMMON_LIB=str(ROOT / "skills/lcars-init/lcars-common.sh"),
               LCARS_RENDER_LIB=str(ROOT / "skills/lcars-status/render.sh"))
    env.pop("LCARS_TESTS_DIR", None)
    result = command(
        ["bash", str(RUN), "flip-flop-gate-test", "--mission", "m-001",
         "--ticket", "t-001", "--sha", parent], repo, env,
    )
    write(base / "gate.log", result.stdout)
    proof = json.loads((md / "tickets/t-001/flip-flop.json").read_text())
    return proof, repo


def check_dispatch(base):
    proof, _ = gate(base, "node")
    assert proof["verdict"] == "pass", proof
    assert proof["scopeControl"]["narrowingProven"] is True, proof
    assert proof["gate"]["scopeKind"] == "files", proof


def check_unscoped(base):
    proof, _ = gate(base, "node", unscoped=True)
    assert proof["verdict"] == "inconclusive", proof
    assert proof["scopeControl"]["narrowingProven"] is False, proof


def check_pnpm(base):
    proof, _ = gate(base, "pnpm")
    assert proof["verdict"] == "pass", proof
    assert int(proof["executed"]["parent"]) > 0, proof
    assert "node_modules missing" in json.dumps(proof), proof


def check_dead(base):
    proof, _ = gate(base, "node", dead=True)
    assert proof["verdict"] == "inconclusive", proof
    assert proof["parent"]["kind"] == "env-failure", proof
    assert proof["executed"]["parent"] == "", proof


def check_playwright(base):
    proof, repo = gate(base, "playwright")
    assert proof["verdict"] == "pass", proof
    assert proof["executed"]["tip"] == "", proof
    assert proof["declaredRan"]["method"] == "ablation", proof
    assert not git(repo, "status", "--porcelain", "--untracked-files=no")


def check_partial_dead(base):
    proof, _ = gate(base, "node", partial_dead=True)
    assert proof["verdict"] == "inconclusive", proof
    assert proof["parent"]["kind"] == "env-failure", proof
    assert "missing-runner" in proof["parent"]["tail"], proof


def check_skipped(base):
    proof, _ = gate(base, "playwright", skipped=True)
    assert proof["verdict"] == "inconclusive", proof
    assert "tests/b.spec.js" in proof["declaredRan"]["unaccounted"], proof


def check_inert(base):
    proof, _ = gate(base, "playwright", inert=True)
    assert proof["verdict"] == "inconclusive", proof
    assert "tests/b.spec.js" in proof["declaredRan"]["unaccounted"], proof


CONTROLS = {
    "dispatcher": check_dispatch, "unnarrowable": check_unscoped,
    "pnpm-red": check_pnpm, "dead-runner": check_dead,
    "playwright": check_playwright, "no-test": check_inert,
    "partially-dead": check_partial_dead,
    "skipped-file": check_skipped,
}

MUTATIONS = {
    "dispatcher": (
        '    proof_say_scope "$root"\n',
        '    if [ "$PROOF_LEG_SCOPE_KIND" = files ]; then\n'
        '      scopes="$(printf \'%s\' "$scopes" | head -1)"\n'
        '      PROOF_LEG_SCOPE_KIND=tree\n'
        '    fi\n    proof_say_scope "$root"\n',
    ),
    "unnarrowable": (
        '        FF_GATE_SCOPE_CONTROL="$PROOF_SCOPE_CONTROL"\n',
        '        PROOF_SCOPE_CONTROL="node 0"\n'
        '        FF_GATE_SCOPE_CONTROL="$PROOF_SCOPE_CONTROL"\n',
    ),
    "pnpm-red": (
        '  executed="$(proof_executed_count "$out")"\n',
        '  executed=""\n',
    ),
    "dead-runner": (
        'if [ "$FF_PAR_KIND" = env-failure ] || [ "$FF_PAR_KIND" = configuration-red ]; then',
        'if [ "$FF_PAR_KIND" = never-env ] || [ "$FF_PAR_KIND" = configuration-red ]; then',
    ),
    "playwright": (
        'countless=1; kind=ablation',
        'PROOF_DECL_METHOD=unreadable-runner; PROOF_DECL_UNACC="$rels"; return 0',
    ),
    "no-test": (
        '  local n legn legrunner rel idx c crunner sum=0 names\n',
        '  PROOF_DECL_METHOD=ablation; return 0\n'
        '  local n legn legrunner rel idx c crunner sum=0 names\n',
    ),
    "partially-dead": (
        'FF_PAR_KIND="$(proof_parent_red_kind "$par_zero_out" "$changed_src" "$parent" "$wt")"',
        'FF_PAR_KIND="$(proof_parent_red_kind "$par_out" "$changed_src" "$parent" "$wt")"',
    ),
    "skipped-file": (
        'if re.search(r"^\\s*[1-9]\\d* skipped',
        'if False and re.search(r"^\\s*[1-9]\\d* skipped',
    ),
}


def main():
    global RUN
    parser = argparse.ArgumentParser()
    parser.add_argument("--control", choices=CONTROLS)
    parser.add_argument("--mutations", action="store_true",
                        help="compatibility alias; mutations always run")
    args = parser.parse_args()
    selected = {args.control: CONTROLS[args.control]} if args.control else CONTROLS
    started = time.monotonic()
    failed = 0
    # All generated repositories, dependencies and runner artifacts stay here.
    with tempfile.TemporaryDirectory(prefix="runway-", dir=SCRATCH) as tmp:
        work = Path(tmp)
        if any(name in selected for name in ("pnpm-red", "playwright", "no-test",
                                             "skipped-file")):
            tools = work / "tools"
            dump(tools / "package.json", {
                "private": True, "dependencies": {
                    "@playwright/test": "1.57.0", "vitest": "3.2.4",
                },
            })
            command(["npm", "install", "--no-audit", "--no-fund", "--silent"], tools)
        for name, control in selected.items():
            case = work / name
            case.mkdir()
            tick = time.monotonic()
            try:
                control(case)
                print(f"PASS {name} ({time.monotonic() - tick:.2f}s)", flush=True)
            except (AssertionError, subprocess.SubprocessError) as error:
                failed += 1
                print(f"FAIL {name}: {error}", flush=True)
        mutation_count = 0
        if not failed:
            original = RUN
            source = original.read_text()
            mutant = work / "mutant"
            shutil.copytree(original.parent, mutant)
            for name in selected:
                before, after = MUTATIONS[name]
                assert source.count(before) == 1, (name, source.count(before))
                write(mutant / "run.sh", source.replace(before, after))
                RUN = mutant / "run.sh"
                case = work / ("mutation-" + name)
                case.mkdir()
                tick = time.monotonic()
                try:
                    CONTROLS[name](case)
                except AssertionError as error:
                    proof = error.args[0]
                    if not isinstance(proof, dict) or "verdict" not in proof:
                        raise
                    mutation_count += 1
                    print(f"CAUGHT mutation {name} "
                          f"({time.monotonic() - tick:.2f}s): "
                          f"verdict={proof['verdict']}, "
                          f"narrowing={proof['scopeControl']['narrowing']}, "
                          f"method={proof['declaredRan']['method']}, "
                          f"parent={proof['parent']['kind']}", flush=True)
                else:
                    failed += 1
                    print(f"FAIL mutation {name} SURVIVED", flush=True)
                finally:
                    RUN = original
    print(f"{len(selected)} controls; "
          f"{mutation_count} mutations caught; {failed} failed; "
          f"ELAPSED {time.monotonic() - started:.2f}s")
    return bool(failed)


if __name__ == "__main__":
    raise SystemExit(main())
