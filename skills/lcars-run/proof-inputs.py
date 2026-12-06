"""Explicit fixture roles: audited inputs, never standalone proof targets."""
import json
from pathlib import Path
import shutil
import sys

from importlib.util import module_from_spec, spec_from_file_location


spec = spec_from_file_location("workspace_scope", Path(__file__).with_name("workspace-scope.py"))
scope = module_from_spec(spec)
spec.loader.exec_module(scope)


def fixtures(result):
    edits = result.get("testEdits", [])
    runnable = set(result.get("newTests", [])) | {
        edit["path"] for edit in edits if edit.get("role", "test") == "test"}
    inputs = []
    for edit in edits:
        role = edit.get("role", "test")
        if role not in ("test", "fixture"):
            raise ValueError(f"unknown testEdits role {role!r}; use test or fixture")
        if role != "fixture":
            continue
        path = scope.safe_path(edit["path"])
        consumers = edit.get("consumedBy")
        if (not isinstance(consumers, list) or not consumers
                or any(not isinstance(value, str) or value not in runnable
                       for value in consumers)):
            raise ValueError(f"fixture {path}: consumedBy must name declared runnable tests")
        if path in runnable or path in inputs:
            raise ValueError(f"fixture {path} also declared as a test or duplicate input")
        inputs.append(path)
    return inputs


def main():
    action, file, *args = sys.argv[1:]
    result = json.loads(Path(file).read_text()) if Path(file).is_file() else {}
    inputs = fixtures(result)
    if action == "validate":
        return
    if action == "filter":
        for path in sys.stdin.read().splitlines():
            if path not in inputs:
                print(path)
    elif action == "stage":
        tip, parent = map(Path, args)
        for path in inputs:
            for root in (tip, parent):
                node = root
                for part in path.split("/"):
                    node /= part
                    if node.is_symlink():
                        raise ValueError(f"fixture {path} traverses a symlink")
            destination = parent / path
            # A declared deletion must be absent on BOTH legs too.
            if not (tip / path).is_file():
                if destination.is_file():
                    destination.unlink()
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tip / path, destination)
    else:
        raise ValueError(f"unknown proof input action: {action}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"proof fixture declaration refused: {error}", file=sys.stderr)
        sys.exit(1)
