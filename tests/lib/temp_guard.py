"""Fail-closed directory cleanup for shell suites (never remove Git metadata)."""
import os
from pathlib import Path
import subprocess
import sys


def bare_repository(path):
    return (
        (path / "HEAD").is_file()
        and (path / "objects").is_dir()
        and (path / "refs").is_dir()
    )


def validate(raw):
    if not raw:
        raise ValueError("empty target")
    target = Path(raw)
    if target.is_symlink() or not target.is_dir():
        raise ValueError("target is not a real directory")
    target = target.resolve(strict=True)
    cwd = Path.cwd().resolve()
    home = os.environ.get("HOME")
    if target == Path(target.anchor) or (home and target == Path(home).resolve()):
        raise ValueError("root or home directory")
    if target == cwd or target in cwd.parents:
        raise ValueError("target is or contains the working directory")
    for ancestor in (target, *target.parents):
        if ancestor.name == ".git" or bare_repository(ancestor):
            raise ValueError("target is inside Git metadata")
    return target


def repositories(target):
    protected = set()

    def unreadable(error):
        raise error

    for root, dirs, files in os.walk(target, followlinks=False, onerror=unreadable):
        path = Path(root)
        if ".git" in dirs or ".git" in files or bare_repository(path):
            protected.add(path)
            dirs[:] = []
    return protected


def remove(path):
    if path.is_symlink() or not path.is_dir():
        if path.name == ".git":
            raise ValueError("Git metadata marker")
        subprocess.run(["rm", "-f", "--", str(path)], check=True)
        return
    # Ownership never bypasses the recursive-removal guard, even for a sibling
    # selected by fixture pruning.
    safe = validate(str(path))
    if repositories(safe):
        raise ValueError("target is or contains a Git repository/.git")
    subprocess.run(["rm", "-rf", "--", str(safe)], check=True)


def cleanup(raw, owned):
    target = validate(raw)
    protected = repositories(target)
    if protected and not owned:
        raise ValueError("target is or contains a Git repository/.git")
    if not protected:
        remove(target)
        return

    def prune(path):
        if path in protected:
            return
        if any(path in repo.parents for repo in protected):
            for child in path.iterdir():
                prune(child)
        else:
            remove(path)

    prune(target)
    print(f"test cleanup: retained Git fixtures under {raw}", file=sys.stderr)


if __name__ == "__main__":
    failed = False
    for argument in sys.argv[2:]:
        try:
            cleanup(argument, owned=sys.argv[1] == "owned")
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"test cleanup: refusing {argument!r}: {error}", file=sys.stderr)
            failed = True
    sys.exit(1 if failed else 0)
