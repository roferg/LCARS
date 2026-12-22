"""Permit only S444's explicitly retired superseded wording.

Checked against THIS session's own starting commit (the branch tip before
this session's changes, per LCARS_BASELINE_REF) - not a fixed historical
point, which is why the allow-list below names only this session's own
deliberate removal and not a prior session's (a prior session's own retired
text is already part of that starting commit, so it is not part of this
diff at all). S444 replaced the single FINISHED/RUNNING/LEFT/WAITING
ON/NEXT BEAT cadence block (and its 1024-byte phone-push bound) with the
three-tier beat; the "Paste the cadence beat into chat" section describing
the old format is the one deliberate removal this session makes here.
"""
from pathlib import Path
import subprocess
import sys

repo, baseline = sys.argv[1:]
path = "skills/lcars-eeh/HOLOGRAM-COMMAND-MODE.md"
diff = subprocess.run(
    ["git", "--no-pager", "-c", "color.ui=false", "-C", repo,
     "diff", baseline, "--", path],
    check=True, capture_output=True, text=True,
).stdout
removed = [line for line in diff.splitlines()
           if line.startswith("-") and not line.startswith("---") and len(line) > 1]
retired = """-### Paste the cadence beat into chat, even when nothing changed
-On every recorded cadence, the main ECH **must paste the exact five-field
-progress block into the captain's chat**: FINISHED, RUNNING, LEFT, WAITING ON,
-NEXT BEAT. `stalled` composes it without a model, within 1024 UTF-8 bytes.
-An unchanged tick explicitly says "no change since <time>"; silence is not a
-healthy beat. This is cadence text, not a phone push, a state-change feed or a
-report link. The existing gate push remains unchanged.""".splitlines()
if removed != retired:
    print("Unexpected playbook removals in " + str(Path(repo) / path), file=sys.stderr)
    print("\n".join(removed), file=sys.stderr)
    sys.exit(1)
