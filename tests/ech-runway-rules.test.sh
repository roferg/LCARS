#!/usr/bin/env bash
source "$(dirname "${BASH_SOURCE[0]}")/lib/clock-sandbox.sh" || exit 1
# Semantic documentation contract; mutations run in memory, never on live files.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 - "$@" <<'PY'
import re
import sys
from pathlib import Path

ECH = "agents/ech.md"
ORCHESTRATION = "skills/lcars-eeh/ORCHESTRATION.md"

# Each facet is required in one Markdown section, not scattered across a file.
# Alternatives allow wording/formatting changes, but not loss of the obligation.
RULES = {
    "test-equipment": (ORCHESTRATION, [
        r"before committing.{0,100}(test equipment|fixtures)",
        r"tests/lib/manifest",
        r"tests/fixtures/manifest",
        r"(name|identify).{0,80}(suite|consumer).{0,80}(imports|executes|reads)",
        r"stage.{0,80}(files|equipment).{0,100}python3 tests/lib/cage.py 300 bash tests/no-rigs.test.sh",
    ], [
        r"reason.{0,180}(closed|allow.list).{0,100}(index|staged)",
        r"cost.{0,100}sixteen sessions.{0,100}seventeen.{0,80}undeclared",
    ]),
    "branch-ground-truth": (ECH, [
        r"verify against ground truth.{0,80}(on the branch|branch contents)",
        r"not.{0,60}log line.{0,40}exit code",
        r"(inspect|read|check).{0,80}(commit|diff).{0,100}(answer|recovery|change)",
    ], [
        r"reason.{0,180}(old|stale).{0,80}log.{0,100}(success|happened)",
        r"reason.{0,250}wrapper exit cannot prove.{0,60}operation succeeded",
        r"cost.{0,160}reported success.{0,80}had not happened",
        r"cost.{0,350}hours.old log.{0,140}gate answer.{0,80}shell backtick.{0,80}reported success",
    ]),
    "pause-owner-clock": (ORCHESTRATION, [
        r"pause is a state with an owner and a clock.{0,80}not a step inside a task",
        r"(record|persist).{0,80}(owner|who).{0,100}(timestamp|time)",
        r"paused by me.{0,80}more than 20 minutes.{0,80}alarm",
        r"(independent|unrelated).{0,80}(work|parts).{0,80}(continue|start|running)",
    ], [
        r"reason.{0,200}(browser|waiting).{0,100}(stop|hold|block)",
        r"reason.{0,250}paused task cannot.{0,80}(wake|review).{0,60}pause",
        r"cost.{0,80}8 hours.{0,50}10.hour window.{0,120}two parts.{0,80}never started",
    ]),
    "heartbeat-alarm": (ORCHESTRATION, [
        r"heartbeat.{0,100}must raise an alarm",
        r"(file|log).{0,80}nobody reads.{0,60}theatre",
        r"(notification|alarm).{0,100}(recipient|owner).{0,100}(test|verify)",
    ], [
        r"reason.{0,180}driver ended.{0,80}nobody picked it up",
        r"reason.{0,250}recording a fault does not summon",
        r"cost.{0,100}two outages.{0,60}40 minutes.{0,100}blocked.{0,60}347 minutes",
    ]),
    "park-verdict": (ECH, [
        r"read the verdict.{0,100}name the fault in one sentence.{0,80}before answering.{0,30}park",
        r"(cannot|can't) name it.{0,70}(guessing|do not answer)",
        r"same fault.{0,100}change the shape of the work.{0,60}(not|rather than).{0,30}answer",
        r"defer-ticket.{0,200}s381",
    ], [
        r"reason.{0,160}(new words|reword).{0,100}(fix|fault|gate)",
        r"reason.{0,250}unchanged work.{0,80}identical failure",
        r"cost.{0,80}29 sessions.{0,50}one ticket",
    ]),
    "test-command": (ORCHESTRATION, [
        r"before recording.{0,100}test command.{0,100}scratch checkout",
        r"all three gate properties",
        r"runner starts",
        r"non.zero exit.{0,60}real.{0,30}failure",
        r"scope.{0,50}(actually narrows|really narrows)",
    ], [
        r"reason.{0,180}(one property|one gate).{0,80}(breaking|breaks) another",
        r"reason.{0,250}launch.{0,40}failure propagation.{0,40}selection.{0,60}simultaneously",
        r"cost.{0,100}four wrong configurations.{0,120}fourth.{0,80}four minutes",
    ]),
    "detached-worktree": (ORCHESTRATION, [
        r"only git worktree add --detach <sha>",
        r"never.{0,60}branch name",
        r"(resolved|resolve).{0,80}(commit|sha)",
    ], [
        r"reason.{0,180}one working tree per branch.{0,160}wedg",
        r"reason.{0,350}no changes",
        r"cost.{0,160}40 minutes.{0,120}wedged ticket.{0,100}64 minutes",
    ]),
    "mission-type": (ECH, [
        r"(match|choose).{0,80}mission type.{0,80}before filing",
        r"initialization.{0,100}(test system|test infrastructure)",
        r"(browser journey|browser journeys).{0,100}ci workflow.{0,100}leak guard",
        r"follow.on.{0,80}not scaffold",
    ], [
        r"reason.{0,160}(cannot|could never) pass",
        r"reason.{0,120}non.scaffold.{0,80}cannot borrow.{0,80}proof exception",
        r"cost.{0,100}one ticket",
    ]),
}


def normalize(text):
    return re.sub(r"\s+", " ", re.sub(r"[*`_]", "", text)).lower()


def sections(text):
    starts = list(re.finditer(r"^#{1,6} .+$", text, re.M))
    return [(match.start(), starts[i + 1].start() if i + 1 < len(starts)
             else len(text)) for i, match in enumerate(starts)]


def matches(text, facets):
    text = normalize(text)
    return all(re.search(facet, text) for facet in facets)


def check(docs):
    errors = []
    for name, (owner, action, evidence) in RULES.items():
        locations = [(path, start, end) for path, text in docs.items()
                     for start, end in sections(text)
                     if matches(text[start:end], action)]
        if len(locations) != 1 or locations[0][0] != owner:
            errors.append(f"{name}: require one substantive rule in {owner}; "
                          f"found {len(locations)} across both files")
        else:
            block = docs[owner][locations[0][1]:locations[0][2]]
            paragraphs = re.split(r"\n\s*\n", block)
            if not all(any(matches(paragraph, [facet]) for paragraph in paragraphs)
                       for facet in evidence):
                errors.append(f"{name}: missing reason or measured cost in {owner}")
    return errors


def main():
    root = Path(sys.argv[2]) if len(sys.argv) == 3 and sys.argv[1] == "--check" else Path(".")
    if len(sys.argv) != 1 and not (len(sys.argv) == 3 and sys.argv[1] == "--check"):
        raise SystemExit("usage: bash tests/ech-runway-rules.test.sh [--check ROOT]")
    docs = {path: (root / path).read_text() for path in (ECH, ORCHESTRATION)}
    errors = check(docs)
    if errors:
        for error in errors:
            print(f"FAIL {error}")
        return 1
    print(f"PASS real documents: {len(RULES)} rules, reasons, costs and single owners")
    if len(sys.argv) != 1:
        return 0
    passed = 1

    def expect_failure(label, mutated, name):
        nonlocal passed
        if not any(error.startswith(name + ":") for error in check(mutated)):
            raise AssertionError(f"mutation survived: {name} {label}")
        passed += 1
        print(f"PASS mutation {name}: {label}")

    for name, (owner, action, evidence) in RULES.items():
        start, end = next((s, e) for s, e in sections(docs[owner])
                          if matches(docs[owner][s:e], action))
        block = docs[owner][start:end]
        expect_failure("rule removed", {**docs, owner: docs[owner][:start] +
                                       docs[owner][end:]}, name)
        # Remove evidence separately: retaining the instruction cannot mask loss
        # of its reason or its measured cost.
        for label in ("Reason", "Cost"):
            stripped, count = re.subn(rf"^\*\*{label}\.\*\*.*(?:\n(?!\n).+)*",
                                      "", block, flags=re.M)
            if count != 1:
                raise AssertionError(f"{name}: need one {label} paragraph for mutation")
            expect_failure(label.lower() + " removed",
                           {**docs, owner: docs[owner][:start] + stripped +
                            docs[owner][end:]}, name)
        other = ORCHESTRATION if owner == ECH else ECH
        expect_failure("duplicated into other authority",
                       {**docs, other: docs[other] + "\n" + block}, name)
        for i, facet in enumerate(action):
            weakened, count = re.subn(facet, "omitted", normalize(block), count=1)
            if count != 1:
                raise AssertionError(f"{name}: missing mutation facet {i + 1}")
            expect_failure(f"obligation facet {i + 1} removed",
                           {**docs, owner: docs[owner][:start] +
                            "### Weakened rule\n" + weakened + "\n" +
                            docs[owner][end:]}, name)
        for i, facet in enumerate(evidence):
            paragraphs = re.split(r"\n\s*\n", block)
            for j, paragraph in enumerate(paragraphs):
                weakened, count = re.subn(facet, "omitted", normalize(paragraph), count=1)
                if count:
                    paragraphs[j] = weakened
                    break
            else:
                raise AssertionError(f"{name}: missing evidence facet {i + 1}")
            expect_failure(f"evidence facet {i + 1} removed",
                           {**docs, owner: docs[owner][:start] +
                            "\n\n".join(paragraphs) + "\n\n" + docs[owner][end:]}, name)
    # Positive control: formatting, heading and whitespace edits are not drift.
    reworded = {path: re.sub(r"^### .+$", "### Operational guidance", text, flags=re.M)
               .replace("**", "").replace("\n\n", "\n\n\n")
               .replace("Match the mission type", "Choose the mission type")
               .replace("actually narrows", "really narrows")
               for path, text in docs.items()}
    if check(reworded):
        raise AssertionError("formatting/paraphrase positive control failed")
    print("PASS formatting/paraphrase positive control")
    print(f"ech-runway-rules: {passed + 1} passed, 0 failed")
    return 0


sys.exit(main())
PY
