#!/usr/bin/env python3
"""suite_watch.py — the S454 coverage predicate: every tests/*.test.sh suite
must be either CI-GATED (a real `run:` step in a GitHub Actions workflow) or
REGISTERED (a row in a suite-watch register JSON naming a checkable reason
it is not). Neither is "decoration": a suite that is both, or neither, is a
refusal, printed as JSON on stdout.

Built for S454 ("nothing ships unwatched"). The S453 survey measured 261
suites and found 251 watched only by whoever thinks to run them. "Gate all
261" is the wrong answer (see tests/fixtures/suite-watch-register.json's
`meta` block and SURVEY.md) — some suites are slow, some inherited, some
need a toolchain CI does not provision. So the obligation this file enforces
is narrower and permanent: EVERY suite is accounted for, one way or the
other, not that every suite runs in CI.

Used by tests/suite-watch.test.sh, which drives this predicate against both
the real repo and throwaway control fixtures so the check is provably able
to fail.

STDOUT CONTRACT: one JSON object, keys below. Exit 0 iff `ok` is true.
    total            — suite count found under <repo>/tests/*.test.sh
    gated            — sorted list of suite names with a real CI run: step
    registered       — sorted list of suite names with a register row
    uncovered        — sorted list: neither gated nor registered (THE FAULT)
    overlap          — sorted list: both gated AND registered (a lying row)
    stale_register   — sorted list: registered but no such suite file exists
    ok               — bool; true iff uncovered == [] and overlap == []
"""
import json
import re
import sys
from pathlib import Path

CAGE_RUN_RE = re.compile(
    r"^\s*run:\s*.*\bcage\.py\s+\d+\s+bash\s+tests/([A-Za-z0-9_.-]+)\.test\.sh\b"
)


def suite_names(tests_dir: Path):
    names = set()
    for f in tests_dir.glob("*.test.sh"):
        names.add(f.name[: -len(".test.sh")])
    return names


def gated_names(ci_yml_path: Path):
    """Suite names with a genuine `run:` cage step in the workflow.

    Deliberately NOT a plain substring search: ci.yml's own exclusion
    comments mention suite names too ("Exclude tests/harness.test.sh:
    45 passed 3 failed..."), and a comment is not a gate. Only a `run:`
    line that actually invokes cage.py against the suite counts.
    """
    gated = set()
    if not ci_yml_path.is_file():
        return gated
    for line in ci_yml_path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = CAGE_RUN_RE.match(line)
        if m:
            gated.add(m.group(1))
    return gated


def registered_names(register_path: Path):
    if not register_path.is_file():
        return set()
    data = json.loads(register_path.read_text(encoding="utf-8"))
    entries = data.get("entries", {})
    if not isinstance(entries, dict):
        raise ValueError("register 'entries' must be an object: %s" % register_path)
    return set(entries.keys())


def evaluate(repo_root: Path, ci_yml_rel="/.github/workflows/ci.yml",
             register_rel="/tests/fixtures/suite-watch-register.json",
             tests_rel="/tests"):
    tests_dir = repo_root / tests_rel.lstrip("/")
    ci_yml_path = repo_root / ci_yml_rel.lstrip("/")
    register_path = repo_root / register_rel.lstrip("/")

    suites = suite_names(tests_dir)
    gated = gated_names(ci_yml_path)
    registered = registered_names(register_path)

    uncovered = suites - gated - registered
    overlap = gated & registered
    stale_register = registered - suites

    return {
        "total": len(suites),
        "gated": sorted(gated),
        "registered": sorted(registered),
        "uncovered": sorted(uncovered),
        "overlap": sorted(overlap),
        "stale_register": sorted(stale_register),
        "ok": not uncovered and not overlap,
    }


def main(argv):
    if not argv:
        print("usage: suite_watch.py <repo-root> [ci-yml-rel] [register-rel] [tests-rel]",
              file=sys.stderr)
        return 2
    repo_root = Path(argv[0]).resolve()
    kwargs = {}
    if len(argv) > 1:
        kwargs["ci_yml_rel"] = argv[1]
    if len(argv) > 2:
        kwargs["register_rel"] = argv[2]
    if len(argv) > 3:
        kwargs["tests_rel"] = argv[3]
    result = evaluate(repo_root, **kwargs)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
