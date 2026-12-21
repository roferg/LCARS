#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/clock-sandbox.sh" || exit 1
# S377: render every driver gate/notification from its actual call site.
set -euo pipefail
python3 - "$@" <<'PY'
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path.cwd()
RUN = Path(os.environ.get("LCARS_RUN_SCRIPT", "skills/lcars-run/run.sh")).resolve()
GUARD = Path(os.environ.get("LCARS_MERGE_GUARD", "skills/lcars-run/merge-guard.sh")).resolve()
APPROVE = Path(os.environ.get("LCARS_APPROVE_SCRIPT", "skills/lcars-approve/approve.sh")).resolve()
RESOLVE = Path(os.environ.get("LCARS_RESOLVE_LOGS_SCRIPT", "skills/lcars-resolve-logs/resolve-logs.sh")).resolve()
ECH = Path(os.environ.get("LCARS_ECH_SCRIPT", "skills/lcars-eeh/ech.sh")).resolve()
ANSWER = Path(os.environ.get("LCARS_ANSWER_SCRIPT", "skills/lcars-answer/answer.sh")).resolve()
ENTRY_POINTS = tuple(Path(os.environ.get(env, path)).resolve() for env, path in (
    ("LCARS_INIT_SCRIPT", "skills/lcars-init/init.sh"),
    ("LCARS_FILE_SCRIPT", "skills/lcars-file/file.sh"),
    ("LCARS_LOG_SCRIPT", "skills/lcars-log/log.sh"),
))


def entry_calls(source):
    lines = source.splitlines()
    for i, line in enumerate(lines):
        text = line.strip()
        if text.startswith("#") or re.match(r'\w+\(\)', text):
            continue
        if re.match(r'(MODEL_SEED_NOTE|ENGINE_MODEL_NOTE)=".+', text):
            block = [text]
            while not block[-1].endswith('"'):
                i += 1
                block.append(lines[i])
            text = "\n".join(block)
            if "lcars " in text:
                yield i + 1, text + '; printf "%s\\n" "${MODEL_SEED_NOTE}${ENGINE_MODEL_NOTE}"'
        elif re.search(r'lcars (?:init|update|file|run)\b(?!:)', text):
            match = re.search(r'(?:printf |echo |die "|GH_NOTE=")', text)
            if match:
                text = re.sub(r'\s*;;$', '', text[match.start():])
                if text.startswith('GH_NOTE='):
                    text += '; printf "%s\\n" "$GH_NOTE"'
                yield i + 1, text


def runnable_commands(test, message):
    commands = []
    for line in message.splitlines():
        if not re.search(r'lcars (?:init|update|file|run)\b', line):
            continue
        test.assertIn(" — run: bash ", line, line)
        command = line.rsplit(" — run: ", 1)[-1]
        args = shlex.split(command)
        test.assertEqual(args[0], "bash")
        test.assertTrue(Path(args[1]).is_file(), command)
        commands.append(args)
    test.assertTrue(commands, message)
    return commands


def calls(source, path):
    lines = source.splitlines()
    for i, line in enumerate(lines):
        text = line.strip()
        matched = re.match(r'(notify_gate (?!\()|emit_event (gate |approve_refused |reconcile_(?:escalated|env_blocked|reapprove) ))', text)
        if path == ECH and text.startswith('notify "$1" "awaiting-human"'):
            matched = True
        if path == ANSWER and text.startswith("printf '    →"):
            matched = True
        if path == APPROVE:
            match = re.search(r'(echo "(?:APPROVE:|lcars approve: reconcile failed)|die "(?:no open PR|gh not found|Mission stays at verify|\$(?:f?note|mnote)))', text)
            if match:
                text = text[match.start():].split("; exit ")[0]
                matched = True
            if text.startswith('echo "APPROVE: merged'):
                continue
        assignment = re.match(r'(?:local )?(note|fnote|mnote|ask|ASK|STUCK_NOTE)=".+', text)
        if assignment and (text.endswith('=""') or '="$(lcars_json_string ' in text):
            assignment = None
        if path in (APPROVE, RESOLVE) and assignment:
            matched = True
        if path == RUN:
            match = re.search(r'(die "mission is awaiting a human answer|emit_event error |echo "RECONCILE: (?:escalated|cannot reconcile|awaiting-reapprove))', text)
            if match:
                text = text[match.start():]
                matched = True
            if re.match(r"""(?:echo "  (?:Merge through|Stage: verify)|printf '(?:  (?:Merge the PR|Send back with feedback)|Resume|rewrite the PRD|RECONCILE: (?:escalated|env-blocked)|⏹ stopped at: verify \(folds))""", text):
                matched = True
        if path == RESOLVE and re.match(r"""(?:echo "  (?:Record the parent|Fix the push|Answer this child|Accept \()|printf '  Send the Mission back)""", text):
            matched = True
        if not matched:
            continue
        if text.startswith("emit_event gate done "):
            continue  # Completed work is not an instruction.
        while text.endswith("\\"):
            i += 1
            text = text[:-1] + lines[i].strip()
        text = re.sub(r'\s*;;$', '', text)
        if assignment and path in (APPROVE, RESOLVE):
            text += f'; printf \'%s\\n\' "${assignment[1]}"'
        yield i + 1, text


def hint_functions(source):
    lines = source.splitlines()
    for i, line in enumerate(lines):
        if re.match(r'^\w+_hint\(\) \{', line):
            block = [line]
            if not line.endswith("}"):
                for tail in lines[i + 1:]:
                    block.append(tail)
                    if tail == "}":
                        break
            yield "\n".join(block)


class Instructions(unittest.TestCase):
    def test_entry_point_instructions_resolve(self):
        rendered = 0
        dispatched = set()
        with tempfile.TemporaryDirectory(prefix=".s379-audit-", dir=".") as scratch:
            subprocess.run(["git", "init", "-q", scratch], check=True)
            for path in ENTRY_POINTS:
                for number, call in entry_calls(path.read_text()):
                    with self.subTest(path=path.name, line=number):
                        env = dict(os.environ, SCRIPT_DIR=str(path.parent),
                                   FILE_SKILL_DIR=str(path.parent), SKILL_DIR=str(path.parent),
                                   ID="lcars-audit", first_id="lcars-audit",
                                   PRD_SRC="prd.md", ENGINE_CHOSEN="copilot",
                                   ENGINE_RECORD_RAW="gpt5", DEFAULT_MODEL="gpt-5",
                                   MODEL_SEED_WHY="No engine recorded", LCARS_ENGINES="claude copilot",
                                   EXISTING_MODEL="claude-sonnet", STATE="state.json",
                                   MISSION_DIR="mission", MODEL_SEED_NOTE="", ENGINE_MODEL_NOTE="")
                        script = """
die() { printf '%s\\n' "$1"; }
lcars_engine_bin() { printf '%s' "$1"; }
lcars_default_model_for_engine() { printf 'gpt-5'; }
""" + "\n".join(hint_functions(path.read_text())) + "\n" + call
                        result = subprocess.run(["bash", "-uc", script], env=env,
                                                text=True, capture_output=True)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        message = (result.stdout + result.stderr).strip()
                        commands = runnable_commands(self, message)
                        with self.assertRaises(AssertionError):
                            runnable_commands(self, re.sub(r" — run: .*", "", message))
                        with self.assertRaises(AssertionError):
                            runnable_commands(self, re.sub(r" — run: .*", " — run: bash .s379-command-does-not-exist", message))
                        for args in commands:
                            if tuple(args) in dispatched:
                                continue
                            dispatched.add(tuple(args))
                            # Dispatch the exact rendered argv, not --help or a
                            # substitute command, in an uninitialized repository.
                            result = subprocess.run(args, cwd=scratch,
                                                    env=dict(env, LCARS_VERSION_CHECK="0",
                                                             LCARS_GH_BIN="false",
                                                             LCARS_WORKER_BIN="false",
                                                             LCARS_CLAUDE_BIN="s379-no-worker-installed",
                                                             LCARS_COPILOT_BIN="s379-no-worker-installed"),
                                                    text=True, capture_output=True, timeout=15)
                            output = result.stdout + result.stderr
                            self.assertNotRegex(output, r"unknown (?:subcommand|argument|option)|unexpected argument|command not found|No such file")
                            self.assertRegex(output.lower(), r"mission|not initialized|lcars init|prd|lcars update")
                        rendered += len(commands)
        self.assertGreaterEqual(rendered, 25, "entry-point audit lost instructions")
        print(f"Audited {rendered} entry-point instructions; paste-dispatched {len(dispatched)} distinct commands; caught missing-form and missing-command mutations at every call site")

    def test_every_audited_message_ends_in_runnable_command(self):
        source = RUN.read_text()
        # These are the product's real hint functions, not a test's command list.
        start = source.index('RESPOND_SCRIPT=')
        end = source.index('# --- tiny JSON readers', start)
        helpers = source[start:end]
        environment = dict(os.environ, SELF=str(RUN), SKILL_DIR=str(RUN.parent),
                           MISSION_ID="lcars-audit", BASE="main", RECONCILE_MAX="3",
                           first="A real question", what="Proof failed", summary="Details",
                           parent="lcars-parent", pr2="https://example.test/pull/77",
                           total="2", short="abcdef", open="lcars-bug\tBug\timplement",
                           broken="bad/state.json", RUN_SCRIPT=str(RUN), PARENT_ID="lcars-parent",
                           PARENT_TITLE="Parent", bid="lcars-bug", bstage="implement",
                           bq="Which design?", waiting=" Two siblings queued.", qid="q1",
                           n="2", noun="logged bugs", id="lcars-audit",
                           PR_URL="https://example.test/pull/77", merge_tries="2",
                           APPROVE_SCRIPT=str(APPROVE), FEEDBACK_SCRIPT=str(ROOT / "skills/lcars-feedback/feedback.sh"),
                           WAVE_ERRORED="lcars-bug", STUCK_NOTE="", action="research",
                           stage_timeout="30")
        rendered = 0
        commands = set()
        for path in (RUN, GUARD, APPROVE, RESOLVE, ECH, ANSWER):
            content = path.read_text()
            for number, call in calls(content, path):
                with self.subTest(path=path.name, line=number):
                    note = ""
                    for var in ("note", "fnote", "mnote"):
                        if re.search(r'\$' + var + r'\b', call) and not call.startswith("local "):
                            assignments = re.findall(r'^\s*local ' + var + r'=".*$', "\n".join(content.splitlines()[:number - 1]), re.M)
                            self.assertTrue(assignments, "message's note has no auditable producer")
                            note += "\n" + assignments[-1]
                    script = f"""
{helpers}
. {shlex.quote(str(GUARD))}
{chr(10).join(hint_functions(content)) if path in (APPROVE, RESOLVE) else ""}
emit_event() {{ printf '%s\\n' "$3"; }}
notify_gate() {{ printf '%s\\n' "$2"; }}
notify() {{ printf '%s\\n' "$3"; }}
die() {{ printf '%s\\n' "$1"; }}
lcars_json_string() {{ printf 'implement'; }}
audit() {{
set -- lcars-audit "A question"
{note}
{call}
}}
audit
"""
                    env = dict(environment, SELF=str(path), SKILL_DIR=str(path.parent), SELF_DIR=str(path.parent))
                    result = subprocess.run(["bash", "-c", script], env=env,
                                            text=True, capture_output=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    message = (result.stdout + result.stderr).strip()
                    if re.fullmatch(r"Mission \S+: state\.json is missing\.", message):
                        rendered += 1
                        continue
                    self.assertRegex(message, r' — run: bash .+$', message)
                    command = message.rsplit(" — run: ", 1)[-1]
                    args = shlex.split(command)
                    self.assertEqual(args[0], "bash")
                    self.assertTrue(Path(args[1]).is_file(), command)
                    if "PR opened —" in message or message.startswith("PR open:") or "in review — PR open;" in message:
                        self.assertEqual(Path(args[1]).name, "approve.sh", "Verify must name the sanctioned merge command")
                    commands.add(tuple(args))
                    rendered += 1
        self.assertGreaterEqual(rendered, 40, "audit unexpectedly stopped discovering gates")
        # Resolve the actual commands through their real parsers, against an
        # empty repo: no Mission exists, so no worker/merge can be dispatched.
        scratch = ROOT / ".s377"
        scratch.mkdir(exist_ok=True)
        repo = Path(tempfile.mkdtemp(prefix="hint-dispatch-", dir=scratch))
        try:
            subprocess.run(["git", "init", "-q", str(repo)], check=True)
            for args in commands:
                with self.subTest(command=shlex.join(args)):
                    env = dict(os.environ, LCARS_VERSION_CHECK="0", LCARS_GH_BIN="false",
                               LCARS_WORKER_BIN="false", LCARS_RESPOND_RESUME="0")
                    result = subprocess.run(args, cwd=repo, env=env, text=True,
                                            capture_output=True, timeout=15)
                    output = result.stdout + result.stderr
                    self.assertNotEqual(result.returncode, 0, output)
                    self.assertNotRegex(output, r"unknown (?:subcommand|argument)|unexpected argument|command not found|No such file")
                    self.assertRegex(output.lower(), r"mission|not initialized|lcars init|no .*autopilot|no .*state")
        finally:
            shutil.rmtree(repo)
        print(f"Audited {rendered} messages; resolved {len(commands)} distinct commands")


unittest.main(argv=["merge-instructions", *__import__("sys").argv[1:]], verbosity=2)
PY
