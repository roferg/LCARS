"""Explicit test ownership and clock isolation, independent of snapshot guards.

LCARS_CLOCK_SUITE_ACTIVE is written here, not inferred by the product from
paths, runners or inherited fixture variables. Every clock-capable suite must
enter this bootstrap; clock-harness.test.py audits that entry mechanically.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from clock_safety import guard_real_clocks


@contextmanager
def sandbox_clocks():
    with tempfile.TemporaryDirectory(prefix="lcars-clock-suite-") as directory:
        root = Path(directory)
        bins = root / "bin"
        bins.mkdir()
        table = root / "crontab"
        table.write_bytes(b"")
        loaded = root / "loaded"
        loaded.mkdir()
        scripts = {
            "crontab": """import pathlib, sys
table = pathlib.Path(__file__).parent.parent / 'crontab'
if sys.argv[1:] == ['-l']:
    sys.stdout.buffer.write(table.read_bytes())
elif sys.argv[1:] == ['-']:
    table.write_bytes(sys.stdin.buffer.read())
else:
    sys.exit(97)
""",
            "launchctl": """import pathlib, plistlib, sys
loaded = pathlib.Path(__file__).parent.parent / 'loaded'
args = sys.argv[1:]
if args[0] == 'bootstrap':
    path = pathlib.Path(args[2])
    label = plistlib.loads(path.read_bytes())['Label']
    (loaded / label).write_text(str(path))
elif args[0] in ('print', 'bootout'):
    path = loaded / args[1].rsplit('/', 1)[-1]
    if not path.exists(): sys.exit(1)
    if args[0] == 'bootout': path.unlink()
    else: print('state = waiting')
else:
    sys.exit(97)
""",
        }
        engine = """import json, pathlib, sys
with (pathlib.Path(__file__).parent.parent / 'engines.jsonl').open('a') as log:
    log.write(json.dumps(sys.argv) + '\\n')
print('REAL ENGINE FORBIDDEN: suite PATH shim', file=sys.stderr)
sys.exit(97)
"""
        scripts.update(claude=engine, copilot=engine)
        for name, body in scripts.items():
            path = bins / name
            path.write_text("#!/usr/bin/env python3\n" + body)
            path.chmod(0o755)
        before = dict(os.environ)
        os.environ.pop("LCARS_ALLOW_REAL_CLOCK_INSTALL", None)
        os.environ.update(
            LCARS_CLOCK_SUITE_ACTIVE="1",
            LCARS_LAUNCHAGENTS_DIR=str(root / "agents"),
            LCARS_CRONTAB_BIN=str(bins / "crontab"),
            LCARS_LAUNCHCTL_BIN=str(bins / "launchctl"),
            PATH=str(bins) + os.pathsep + os.environ["PATH"])
        if not os.environ.get("LCARS_INSTALL_PREFIX"):
            os.environ["LCARS_INSTALL_PREFIX"] = str(root / "install")
        try:
            yield
        finally:
            calls = root / "engines.jsonl"
            rows = [json.loads(row) for row in calls.read_text().splitlines()] \
                if calls.exists() else []
            print(f"CLOCK HARNESS PATH SHIM: invocations={len(rows)} "
                  f"with --model={sum('--model' in row for row in rows)}", flush=True)
            os.environ.clear()
            os.environ.update(before)


def guard_clock_suite():
    guard_real_clocks()
    if os.environ.get("LCARS_CLOCK_SUITE_ACTIVE") != "1":
        sandbox = sandbox_clocks()
        sandbox.__enter__()
        unittest.addModuleCleanup(sandbox.__exit__, None, None, None)


def run(command):
    guard_real_clocks()
    try:
        with sandbox_clocks():
            return subprocess.run(command).returncode
    finally:
        unittest.doModuleCleanups()


if __name__ == "__main__":
    raise SystemExit(run(sys.argv[1:]))
