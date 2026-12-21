#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
test_temp_dir TMP
trap 'test_cleanup "$TMP"' EXIT

python3 - "$REPO_ROOT" "$TMP" <<'PY'
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile

source, temporary = map(Path, sys.argv[1:])
fixtures = tempfile.TemporaryDirectory(dir=temporary)
os.environ["TMPDIR"] = fixtures.name
repo = Path(fixtures.name) / "repo"
subprocess.run(["git", "clone", "--quiet", "--shared", str(source), str(repo)],
               check=True)
subprocess.run(["git", "symbolic-ref", "--quiet", "HEAD"], cwd=repo, check=True,
               stdout=subprocess.DEVNULL)
suite = repo / "tests/docs-links.test.sh"
whole = (source / "tests/docs-links.test.sh").read_text()
good = "ok   control: the link check does detect a target that does not exist"
bad = "FAIL control: a link to a non-existent file was not detected as missing"
passed = failed = 0


def check(label, condition, evidence):
    global passed, failed
    if condition:
        passed += 1
        print("  PASS " + label)
    else:
        failed += 1
        print("  FAIL " + label)
    print("       " + evidence)


def run(text):
    suite.write_text(text)
    result = subprocess.run(["bash", "tests/docs-links.test.sh"], cwd=repo,
                            env=os.environ, capture_output=True, text=True,
                            timeout=120)
    output = result.stdout + result.stderr
    evidence = [line.strip() for line in output.splitlines()
                if good in line or bad in line or line.startswith("docs-links:")]
    return result.returncode, output, f"exit={result.returncode}; " + "; ".join(evidence)


# Keep attachment and cwd identical for the whole and mutated checker.
(repo / "bugs.md").unlink()
rc, output, evidence = run(whole)
check("whole checker reaches a GREEN missing-link control", rc == 0 and good in output,
      evidence)
mutation = whole.replace("md_targets() {", "md_targets() {\n  return 0", 1)
assert mutation != whole, "checker mutation did not apply"
rc, output, evidence = run(mutation)
check("empty-output checker reaches a RED missing-link control",
      rc != 0 and bad in output and good not in output, evidence)

(repo / "bugs.md").write_text("An ordinary repository file.\n")
rc, output, evidence = run(whole)
check("creating bugs.md leaves the whole suite GREEN", rc == 0 and good in output,
      evidence)

# Even a repository directory containing the exact target cannot satisfy the
# control: its own broken.md is a regular file, not this repository directory.
(repo / "broken.md").mkdir()
(repo / "broken.md/missing").write_text("The repository target exists.\n")
rc, output, evidence = run(whole)
check("adding the control target to the repository cannot satisfy it",
      rc == 0 and good in output, evidence)
rc, output, evidence = run(mutation)
check("repository additions cannot hide a broken checker",
      rc != 0 and bad in output and good not in output, evidence)

no_rigs = repo / "tests/no-rigs.test.sh"
baseline = subprocess.run(["bash", "tests/no-rigs.test.sh"], cwd=repo,
                          capture_output=True, text=True, timeout=120)
baseline_output = re.sub(r"\x1b\[[0-9;]*m", "", baseline.stdout + baseline.stderr)
shutil.copyfile(source / "tests/no-rigs.test.sh", no_rigs)
for name in ("tests/lib/zz-not-a-real-file",
             "tests/fixtures/zz-not-a-real-fixture.json",
             "tests/zz-no-rigs-control-decoy.test.sh"):
    (repo / name).write_text("# Ordinary repository addition.\n")
result = subprocess.run(["bash", "tests/no-rigs.test.sh"], cwd=repo,
                        capture_output=True, text=True, timeout=120)
output = re.sub(r"\x1b\[[0-9;]*m", "", result.stdout + result.stderr)
baseline_failures = [line for line in baseline_output.splitlines() if "  FAIL " in line]
failures = [line for line in output.splitlines() if "  FAIL " in line]
check("sibling changes add no failures to the base no-rigs suite",
      result.returncode == baseline.returncode and failures == baseline_failures,
      f"base exit={baseline.returncode}, changed exit={result.returncode}; "
      f"base failures={baseline_failures}; changed failures={failures}")
for label, message in (
    ("equipment absence control survives an ordinary repository addition",
     "CONTROL: the on-disk/tracked checks DO fail for a path that isn't there"),
    ("fixture absence control survives an ordinary repository addition",
     "CONTROL: the on-disk/tracked checks DO fail for a fixture row that isn't there"),
    ("decoy isolation control survives an unrelated file with the old name",
     "CONTROL: the decoy lives in the throwaway repo; the product repo was never written to"),
):
    check(label, message in output, f"exit={result.returncode}; " +
          "; ".join(line.strip() for line in output.splitlines()
                    if message in line or "impossible child" in line
                    or "known-absent probe" in line
                    or "the decoy is in the PRODUCT" in line))

fixtures.cleanup()
print(f"docs-links-control: {passed} passed, {failed} failed")
sys.exit(bool(failed))
PY
