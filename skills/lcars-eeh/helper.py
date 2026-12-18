#!/usr/bin/env python3
"""The managed launch boundary for long-lived LCARS helpers."""
import argparse
import os
from pathlib import Path
import re
import signal
import subprocess
import sys


def foreground(command):
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True) as process:
        try:
            output, _ = process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise ValueError("foreground smoke test exceeded 5 seconds")
        if process.returncode:
            raise ValueError(f"foreground smoke test exited {process.returncode}: "
                             + output.decode("utf-8", "replace"))
        return output.decode("utf-8", "replace")


def smoke(command):
    if Path(command[0]).name == "bash":
        version = foreground([command[0], "--version"]).splitlines()[0]
        if len(command) < 2:
            raise ValueError("bash smoke test requires a script")
        foreground([command[0], "-n", command[1]])
        try:
            foreground([*command, "--self-check"])
        except ValueError as error:
            raise ValueError(f"bash smoke failed on {version}: {error}") from error
        # A self-check that exits before its bash-4-only body is still unsafe.
        source = Path(command[1]).read_text()
        if re.search(r"(^|[;\n]|\bthen\s+)\s*(declare|typeset|local)\s+-[a-zA-Z]*A\b", source):
            raise ValueError(f"bash 3.2 compatibility smoke failed: associative array; {version}")
        if re.search(r"(^|[;\n])\s*(mapfile|readarray|setsid)\s", source):
            raise ValueError(f"bash 3.2/macOS compatibility smoke failed; {version}")
    else:
        foreground([*command, "--self-check"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "check"))
    parser.add_argument("--log")
    separator = sys.argv.index("--") if "--" in sys.argv else len(sys.argv)
    args = parser.parse_args(sys.argv[1:separator])
    command = sys.argv[separator + 1:]
    if not command:
        parser.error("a helper command is required")
    try:
        smoke(command)
        if args.action == "check":
            print("helper: foreground smoke PASSED; NOT RUNNING (check only).")
            return 0
        if not args.log:
            parser.error("start requires --log")
        with open(args.log, "ab") as log:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                       stdout=log, stderr=log, start_new_session=True)
        print(process.pid)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"helper: NOT RUNNING: smoke/launch failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
