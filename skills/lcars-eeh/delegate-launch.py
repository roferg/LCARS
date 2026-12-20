"""Resolve the native launch argv for a delegate; never start a model turn."""
from pathlib import Path
import re
import shlex
import subprocess
import sys


ENGINE_FLAGS = {
    "copilot": ["--allow-all-tools", "--trust-folder"],
    # Claude uses its own directory grants, not Copilot's trust/allow switches.
    "claude": [],
}


def model_for(engine, model):
    if engine not in ENGINE_FLAGS:
        raise ValueError(f"cannot resolve engine {engine!r}")
    if engine == "claude":
        aliases = {"claude-sonnet": "sonnet", "claude-opus": "opus",
                   "claude-haiku": "haiku"}
        model = aliases.get(model, model)
        if model in ("sonnet", "opus", "haiku", "opusplan"):
            return model
    else:
        common = Path(__file__).resolve().parents[1] / "lcars-init/lcars-common.sh"
        default = subprocess.check_output(
            ["bash", "-c", '. "$1" && lcars_default_model_for_engine "$2"',
             "delegate-model", str(common), engine],
            stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=5).strip()
        if model == default:
            return model
    # Only the installed CLI can advertise additional native model IDs. Help
    # is local and model-free; never probe a model by starting a paid turn.
    result = subprocess.run([engine, "--help"], stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=5)
    option = re.search(r"(?ms)^\s{2,}--model\b(.*?)(?=^\s{2,}--?[\w]|\Z)",
                       result.stdout)
    advertised = re.findall(r"""["']([^"']+)["']""", option[1]) if option else []
    if result.returncode == 0 and model in advertised:
        return model
    raise ValueError(f"model {model!r} cannot be resolved for engine {engine!r}; "
                     "no delegate was minted")


def command(engine, model, seat, brief, repo, *directories):
    model = model_for(engine, model)
    argv = list(ENGINE_FLAGS[engine])
    granted = set()
    root = Path(repo).resolve()
    for value in directories:
        directory = Path(value).resolve()
        if directory == root or root in directory.parents or directory in granted:
            continue
        if not directory.is_dir():
            raise ValueError(f"required --add-dir is not a directory: {directory}")
        granted.add(directory)
        argv.extend(["--add-dir", str(directory)])
    argv.extend(["--model", model])
    return (f"LCARS_ECH_AS={shlex.quote(seat)} {shlex.quote(engine)} "
            f'-p "$(cat -- {shlex.quote(brief)})" ' + shlex.join(argv))


if __name__ == "__main__":
    try:
        if sys.argv[1] == "model":
            print(model_for(*sys.argv[2:]))
        else:
            print(command(*sys.argv[1:]))
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        print(f"delegate: REFUSING to mint: {error}", file=sys.stderr)
        raise SystemExit(1)
