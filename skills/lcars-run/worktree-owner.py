"""Receipts for worktrees created by the factory, stored in Git's admin dir."""
import json
import os
from pathlib import Path
import subprocess
import sys


GIT = os.environ.get("LCARS_GIT_BIN", "git")


def git(path, *args):
    return subprocess.check_output(
        [GIT, "-C", str(path), *args], text=True, stderr=subprocess.DEVNULL
    ).strip()


def identity(path):
    root = Path(path).resolve(strict=True)
    if root != Path(git(root, "rev-parse", "--show-toplevel")).resolve():
        raise ValueError("the target is not a worktree root")
    admin = Path(git(root, "rev-parse", "--absolute-git-dir")).resolve()
    common = Path(git(root, "rev-parse", "--git-common-dir"))
    common = (root / common).resolve()
    if admin == common or admin.parent != common / "worktrees":
        raise ValueError("the target is not a linked worktree")
    if Path((admin / "gitdir").read_text().strip()).resolve() != root / ".git":
        raise ValueError("the Git registration does not belong to the target")
    return root, admin, common


def receipt(path, kind=None, owner=None, expected=None):
    root, admin, common = identity(path)
    caller_common = Path(git(".", "rev-parse", "--git-common-dir")).resolve()
    if caller_common != common:
        raise ValueError("the target belongs to a different repository")
    value = json.loads((admin / "lcars-owner.json").read_text())
    if (value.get("root") != str(root) or value.get("admin") != str(admin)
            or value.get("common") != str(common)
            or value.get("kind") not in ("stage", "ticket", "landing", "reconcile", "number-one-live", "context")
            or not value.get("owner")):
        raise ValueError("the factory receipt does not match the Git registration")
    if kind and value["kind"] != kind:
        raise ValueError("the factory worktree has a different purpose")
    if owner and value["owner"] != owner:
        raise ValueError("the factory worktree has a different owner")
    if expected and root != Path(expected).resolve():
        raise ValueError("the factory worktree is not the expected target")
    if value["kind"] not in ("landing", "reconcile"):
        result = subprocess.run(
            [GIT, "-C", str(root), "symbolic-ref", "-q", "HEAD"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode != 1:
            raise ValueError("a worker worktree must remain detached")
    return root, admin, common


def main():
    action, path, *args = sys.argv[1:]
    if action == "record":
        kind, owner = args
        root, admin, common = identity(path)
        with (admin / "lcars-owner.json").open("x") as stream:
            json.dump(dict(root=str(root), admin=str(admin), common=str(common),
                           kind=kind, owner=owner), stream)
        receipt(path, kind, owner)
    elif action == "check":
        receipt(path, *args)
    elif action == "remove":
        if not os.path.lexists(path):
            return
        root, _, common = receipt(path, *args)
        subprocess.run([GIT, "--git-dir", str(common), "worktree", "remove",
                        "--force", str(root)], check=True)
    else:
        raise ValueError("unknown factory worktree operation")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"worker-worktree rule: REFUSING an unowned or unexpected target "
              f"({error}). Preserve it for inspection; no primary checkout fallback.",
              file=sys.stderr)
        sys.exit(1)
