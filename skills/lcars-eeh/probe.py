#!/usr/bin/env python3
"""Check a probe's declared coverage; this cannot certify the producer's honesty."""
import argparse
import json
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    try:
        receipt = json.loads(args.receipt.read_text())
        if not isinstance(receipt, dict):
            raise ValueError("receipt must be an object")
        for key in ("examined", "expected", "failed"):
            if type(receipt.get(key)) is not int or receipt[key] < 0:
                raise ValueError(f"{key} must be a non-negative integer")
        if receipt["expected"] == 0:
            raise ValueError("expected must be positive")
        if receipt["failed"] > receipt["examined"]:
            raise ValueError("failed cannot exceed examined")
    except (OSError, ValueError) as error:
        print("INVALID examined=unknown expected=unknown failed=unknown")
        print(f"lcars-eeh probe: {error}", file=sys.stderr)
        return 2
    examined, expected, failed = (receipt[key] for key in ("examined", "expected", "failed"))
    outcome = ("EMPTY" if examined == 0 else
               "FAIL" if failed or examined != expected else "PASS")
    print(f"{outcome} examined={examined} expected={expected} failed={failed}")
    return 0 if outcome == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
