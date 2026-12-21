"""Read-only real-clock guard shared by the clock CLI suites."""
import hashlib
import os
from pathlib import Path
import pwd
import shutil
import subprocess
import unittest


def agent_snapshot(directory):
    if directory.is_symlink():
        return "symlink", {".": ("symlink", os.readlink(directory))}
    if not directory.exists():
        return "absent", {}
    if not directory.is_dir():
        return "file", {".": ("file", hashlib.sha256(directory.read_bytes()).hexdigest())}
    entries = {}
    for path in directory.rglob("*"):
        name = str(path.relative_to(directory))
        if path.is_symlink():
            entries[name] = ("symlink", os.readlink(path))
        elif path.is_dir():
            entries[name] = ("directory",)
        else:
            entries[name] = ("file", hashlib.sha256(path.read_bytes()).hexdigest())
    return "directory", entries


def real_clocks():
    redirected_home = os.environ.get("LCARS_CLOCK_GUARD_HOME")
    home = Path(redirected_home) if redirected_home else Path(pwd.getpwuid(os.getuid()).pw_dir)
    binary = os.environ.get("LCARS_CLOCK_GUARD_CRONTAB_BIN") \
        or shutil.which("crontab", path=os.defpath)
    cron = subprocess.run([binary, "-l"], stdin=subprocess.DEVNULL,
                          capture_output=True, timeout=10) if binary else None
    return {"agents": agent_snapshot(home / "Library/LaunchAgents"),
            "crontab": (cron.returncode, cron.stdout, cron.stderr) if cron else None}


def assert_clocks_unchanged(before, after):
    problems = []
    old_state, old_entries = before["agents"]
    new_state, new_entries = after["agents"]
    if old_state != new_state:
        problems.append(f"~/Library/LaunchAgents: {old_state} -> {new_state}")
    for name in sorted(new_entries.keys() - old_entries.keys()):
        problems.append(f"LaunchAgents appeared: {name}")
    for name in sorted(old_entries.keys() - new_entries.keys()):
        problems.append(f"LaunchAgents disappeared: {name}")
    for name in sorted(old_entries.keys() & new_entries.keys()):
        if old_entries[name] != new_entries[name]:
            problems.append(f"LaunchAgents changed: {name}")
    if before["crontab"] != after["crontab"]:
        problems.append("real crontab -l changed (exit status, stdout bytes or stderr bytes)")
        if before["crontab"] is not None and after["crontab"] is not None:
            old_lines = before["crontab"][1].splitlines()
            for line in after["crontab"][1].splitlines():
                if line not in old_lines:
                    problems.append(f"crontab appeared: {line!r}")
    if problems:
        raise AssertionError("REAL CLOCKS CHANGED:\n" + "\n".join(problems))


def guard_real_clocks():
    before = real_clocks()

    def finish():
        after = real_clocks()
        assert_clocks_unchanged(before, after)
        label = "REDIRECTED CLOCKS" if os.environ.get("LCARS_CLOCK_GUARD_HOME") else "REAL CLOCKS"
        print(f"{label} UNCHANGED: ~/Library/LaunchAgents={after['agents'][0]}; "
              "crontab -l byte-identical (including exit status and stderr)", flush=True)

    unittest.addModuleCleanup(finish)
