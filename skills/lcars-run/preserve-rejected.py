"""Retain a rejected ticket's cumulative work without changing its real index."""
import ast
import ctypes
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile


def preserve(repo, directory, attempt, git, scratch):
    base = (directory / ".commit-base").read_text().strip()
    if not base:
        raise ValueError("the ticket has no recorded worktree base")

    def run(*args, env=None):
        return subprocess.run([git, "-C", str(repo), *args], env=env,
                              capture_output=True, check=True).stdout

    base = run("rev-parse", "--verify", base + "^{commit}").decode().strip()
    before = set()
    for path in (directory / ".untracked-before").read_bytes().splitlines():
        # ls-files quotes unusual names using Git's C-style byte escapes.
        before.add(ast.literal_eval("b" + path.decode("ascii"))
                   if path.startswith(b'"') else path)
    fnmatch = ctypes.CDLL(None).fnmatch
    fnmatch.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
    fnmatch.restype = ctypes.c_int
    globs = [os.fsencode(pattern) for pattern in scratch.splitlines() if pattern]

    patch = directory / f"rejected-attempt-{attempt}.patch"
    with tempfile.TemporaryDirectory(prefix=".rejected-", dir=directory) as temporary:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temporary) / "index"))
        run("read-tree", "HEAD", env=env)
        run("add", "-u", "--", ".", env=env)
        for path in run("ls-files", "--others", "-z", env=env).split(b"\0"):
            if not path or path in before or any(fnmatch(g, path, 0) == 0 for g in globs):
                continue
            # Ignored worker output is valuable too. Force-add only to this
            # disposable index, never the ticket's index or a delivered commit.
            run("add", "-f", "--", os.fsdecode(path), env=env)
        contents = run("diff", "--cached", "--binary", "--full-index",
                       "--no-ext-diff", "--no-textconv", "--no-renames", base, "--", env=env)
        pending = Path(temporary) / "attempt.patch"
        with pending.open("wb") as stream:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, patch)
        recipe = (f"Preserved rejected attempt {attempt}: {patch} (base {base}). "
                  "In a fresh isolated worktree at that base, recover with: "
                  + shlex.join(["git", "apply", "--allow-empty", "--binary", str(patch)])
                  + ". On a newer Mission tip use git apply --3way --binary with that "
                  "patch and resolve conflicts. Reuse this work, then rerun all proof "
                  "gates; preservation is not acceptance.")
        record = {"attempt": attempt, "base": base, "patch": str(patch), "recipe": recipe}
        pending = Path(temporary) / "rejected-work.json"
        with pending.open("w") as stream:
            stream.write(json.dumps(record, indent=2) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, directory / "rejected-work.json")


if __name__ == "__main__":
    try:
        repo, directory, attempt, git, scratch = sys.argv[1:]
        preserve(Path(repo).resolve(), Path(directory).resolve(), int(attempt), git, scratch)
    except (OSError, ValueError, SyntaxError, subprocess.CalledProcessError) as error:
        detail = (error.stderr.decode(errors="replace").strip()
                  if isinstance(error, subprocess.CalledProcessError) else str(error))
        print(f"could not preserve rejected work: {detail}", file=sys.stderr)
        sys.exit(1)
