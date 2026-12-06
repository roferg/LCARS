"""Command-time mistake fence for the no-synthetic-load worker rule."""
import ast
import json
from pathlib import Path
import shlex
import sys


RULE = ("no-synthetic-load rule: REFUSED — workers must not manufacture CPU load "
        "(spinners, stress generators, or empty unbounded busy loops). "
        "Run the real failing test instead; genuinely CPU-heavy tests are allowed.")


def synthetic(command):
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()")
    lexer.whitespace_split = True
    tokens = list(lexer)
    at_command = True
    for index, token in enumerate(tokens):
        if token in (";", "&&", "||", "|", "&", "do", "then"):
            at_command = True
            continue
        command_start = at_command
        if at_command:
            if token in ("exec", "command", "nohup", "env") or "=" in token:
                continue
            name = token.rsplit("/", 1)[-1]
            if name in ("yes", "stress", "stress-ng"):
                following = tokens[index + 1:index + 2]
                if following not in (["--help"], ["--version"]):
                    return True
            if name in ("bash", "sh", "zsh") and "-c" in tokens[index + 1:]:
                offset = tokens.index("-c", index + 1) + 1
                if offset < len(tokens) and synthetic(tokens[offset]):
                    return True
            if name.startswith("python") and "-c" in tokens[index + 1:]:
                offset = tokens.index("-c", index + 1) + 1
                if offset < len(tokens) and python_spinner(tokens[offset]):
                    return True
            at_command = False
        if token == "while" and command_start:
            tail = tokens[index + 1:]
            if "do" in tail and "done" in tail:
                start, end = tail.index("do"), tail.index("done")
                condition = [item for item in tail[:start] if item != ";"]
                body = [item for item in tail[start + 1:end] if item != ";"]
                if condition in ([":"], ["true"]) and all(
                        item in (":", "true", "continue") for item in body):
                    return True
    return False


def python_spinner(code):
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.While) and isinstance(node.test, ast.Constant):
            if node.test.value and all(
                    isinstance(item, (ast.Pass, ast.Continue, ast.AugAssign, ast.Assign))
                    and not any(isinstance(child, ast.Call) for child in ast.walk(item))
                    for item in node.body):
                return True
    return False


def decision(cli, payload):
    tool = payload.get("toolName", payload.get("tool_name", ""))
    args = payload.get("toolArgs", payload.get("tool_input", {}))
    reason = ""
    if tool in ("shell", "bash", "Bash"):
        if isinstance(args, str):
            args = json.loads(args)
        command = args.get("command")
        if not isinstance(command, str):
            raise ValueError("shell hook input has no command string")
        if synthetic(command):
            reason = RULE
    result = {"permissionDecision": "deny" if reason else "allow"}
    if reason:
        result["permissionDecisionReason"] = reason
    if cli == "claude":
        result = {"hookSpecificOutput": {"hookEventName": "PreToolUse", **result}}
    return result


def install(cli, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    hook = shlex.join([sys.executable, str(Path(__file__).resolve()), cli])
    if cli == "copilot":
        manifest = directory / ".claude-plugin/plugin.json"
        manifest.parent.mkdir(exist_ok=True)
        manifest.write_text(json.dumps({"name": "lcars-no-synthetic-load",
                                        "version": "1.0.0"}))
        config = {"version": 1, "hooks": {"preToolUse": [
            {"type": "command", "bash": hook, "timeoutSec": 10},
        ]}}
        target = directory / "hooks.json"
    elif cli == "claude":
        config = {"hooks": {"PreToolUse": [{
            "matcher": "Bash", "hooks": [
                {"type": "command", "command": hook, "timeout": 10},
            ],
        }]}}
        target = directory / "settings.json"
    else:
        raise ValueError(f"no load-policy hook for worker CLI {cli!r}")
    target.write_text(json.dumps(config, indent=2) + "\n")


if __name__ == "__main__":
    if sys.argv[1] == "install":
        install(sys.argv[2], sys.argv[3])
    else:
        cli = sys.argv[1]
        try:
            result = decision(cli, json.load(sys.stdin))
        except (ValueError, TypeError, AttributeError) as exc:
            result = {"permissionDecision": "deny",
                      "permissionDecisionReason":
                          f"no-synthetic-load rule: REFUSED — invalid hook input: {exc}"}
            if cli == "claude":
                result = {"hookSpecificOutput": {"hookEventName": "PreToolUse", **result}}
        print(json.dumps(result))
