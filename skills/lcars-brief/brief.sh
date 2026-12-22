#!/usr/bin/env bash
set -euo pipefail
exec python3 - "$(dirname "${BASH_SOURCE[0]}")/../lcars-eeh/work-order.py" "$@" <<'PY'
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

validate_ceiling_policy = runpy.run_path(sys.argv.pop(1))["validate_ceiling_policy"]

REQUIRED = {
    "orchestrator engine": r"The orchestrator is (?:Claude|Copilot);",
    "worker engines": r"everything beneath it runs on (?:Claude|Copilot|a mix \([^\n)]+\))\.",
    "Number One choice": r"Number One (?:on|off):",
    "config verification": "verify this setting in `config.json`, never from a verb's output",
    "headless": "Headless always.",
    "helper progress": "report progress per helper;",
    "stalled-helper restart": "detect and restart stalled helpers",
    "orphans": "orphaned processes",
    "temporary directories": "temp dirs",
    "disk growth": "disk growth",
    "process count": "overall process count",
    "standup cadence": r"Standup every [^\n:]+:",
    "standup verb": "run `lcars standup`",
    "standup record": "every figure comes from the record",
    "standup pictures": "include pictures (screenshots or rendered progress diagrams);",
    "single artifact": "publish to ONE artifact and update it rather than re-create it.",
    "stop and ask": "Stop and ask:",
    "cleanup": "Clean up after yourself:",
    "job permission": "this work order only",
    "seat ownership": "Seats own chunks by default",
    "delegation carve-out": "Seats are explicitly exempt from the no-delegation rule",
    "seats not workers": "factory workers do not substitute for seats",
    "landing ownership": "Delegate landing to an authorized seat",
    "human wait threshold": "30 minutes (1800 seconds)",
    "counted probes": "Every probe must report examined, expected, and failed counts",
    "probe receipt": "lcars-eeh probe",
    "empty probe": "Zero examined is EMPTY, never PASS",
    "honest rule limit": "No control proves a live model obeys a written rule",
    "measured rule cost": "64-minute",
    "fault triage buckets": "Sort every fault found mid-round into exactly one "
                            "bucket: BLOCKS, FILES, or NOTES.",
    "blocks rule": "Fix it. Three rounds max on the blocking set, then stop and ask.",
    "files rule": "File it, name it in the standup, and ship anyway.",
    "notes rule": "NOTES: cosmetic or speculative. One line in the log, nothing else.",
    "termination signal": "Termination signal is not a round counter: track whether "
                          "the BLOCKS queue is shrinking round over round",
    "mis-specified done-line": "the Done-when line itself was wrong; stop and "
                               "report what is left and what it would take",
    "fixed means observed": "FIXED means observed, never claimed: before a BLOCKS "
                            "item leaves the bucket, state what you would have to "
                            "SEE to call it fixed, then see it.",
}
FORBIDDEN = {
    "branch-per-Mission": r"branch[\s-]+per[\s-]+mission",
    "PR-per-chunk": r"pr[\s-]+per[\s-]+chunk",
    "merge only when CI is green": r"merge\s+only\s+when\s+ci\s+is\s+green",
    "use LCARS": r"use\s+lcars",
    "file a Mission": r"file\s+a\s+mission",
    "don't hand-write code": r"(?:don't|do\s+not)\s+hand[\s-]+write\s+code",
}
# S445 leg A — the done_when field already existed but was purely decorative:
# it printed a heading and nothing else ever read it. A vague, quality-shaped
# done_when ("make it good", "no bugs") has no finite end state, so a fix loop
# built against it never terminates (captain, 2026-12-21). This is a closed
# denylist of the captain's own named failure phrasings, matched the same way
# FORBIDDEN already is — never a semantic "is this vague" classifier, which
# this project has watched lose to rewording every time it has been tried
# (see validate_ceiling_policy's own comment on the same lesson).
#
# "perfect" is narrowed to QUALITY-CLAIM shapes only (measured, 2026-12-21):
# a bare r"perfect" also refused "perfect forward secrecy handshake completes"
# and "perfect hash" — real, specific, technical acceptance criteria where
# "perfect" names a thing rather than claiming the work is unimprovable.
# The other six phrases were checked for the same failure mode and found
# clear: none of them is also a fixed technical compound term, so they stay
# bare-phrase matches.
VAGUE_DONE_WHEN = {
    "make it good": r"make it good",
    "no bugs": r"no bugs",
    "bug-free": r"bug[\s-]free",
    "looks good": r"looks good",
    "high quality": r"high[\s-]quality",
    "works well": r"works well",
    "perfect": r"(?:is|looks?|seems?|was|were|be)\s+perfect|"
               r"(?:make|made)\s+it\s+perfect|perfect\s+it|works?\s+perfectly",
}


def validate_routing(routing):
    required = {"research", "implementation", "helpers", "validation"}
    routed = set()
    for clause in routing.split(";"):
        roles, separator, engine = clause.strip().partition(":")
        if not separator or engine.strip().lower() not in ("claude", "copilot"):
            raise ValueError("unrouted worker roles: " + (roles.strip() or "unnamed role") +
                             " (name Claude or Copilot after ':')")
        roles = roles.strip().lower()
        if roles == "all other subordinate roles":
            routed.update(required)
        else:
            names = re.split(r"\s*,\s*|\s+and\s+", roles)
            if any(not name for name in names):
                raise ValueError("unrouted worker roles: unnamed role")
            routed.update(names)
    missing = required - routed
    if missing:
        raise ValueError("unrouted worker roles: " + ", ".join(sorted(missing)))


def validate(prompt):
    problems = []
    for name, phrase in REQUIRED.items():
        pattern = phrase if name in (
            "orchestrator engine", "worker engines", "Number One choice",
            "standup cadence") else re.escape(phrase)
        if not re.search(pattern, prompt):
            problems.append("missing required item: " + name)
    for routing in re.findall(
            r"everything beneath it runs on a mix \(([^\n)]+)\)\.", prompt):
        validate_routing(routing)
    normalized = prompt.translate(str.maketrans({
        "\u2019": "'", "\u2018": "'",
        **{chr(code): "-" for code in range(0x2010, 0x2016)},
    }))
    for phrase, pattern in FORBIDDEN.items():
        if re.search(r"\b(?:" + pattern + r")\b", normalized, re.IGNORECASE):
            problems.append("forbidden phrase: " + phrase)
    for phrase, pattern in VAGUE_DONE_WHEN.items():
        if re.search(r"\b(?:" + pattern + r")\b", normalized, re.IGNORECASE):
            problems.append(
                "vague done_when phrase (not enumerable, no finite end state): " +
                phrase + " — rewrite the done-line as what must still pass and "
                "what must not regress, not a quality bar.")
    if problems:
        raise ValueError("; ".join(problems))


def text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(name + " must be non-empty text")
    return value.strip()


def sourced(value, name):
    if not isinstance(value, dict):
        raise ValueError(name + " must contain text and source")
    return '{} [source: {}]'.format(
        text(value.get("text"), name + ".text"),
        text(value.get("source"), name + ".source"))


def choice(value, options, name):
    if value not in options:
        raise ValueError(name + " must be one of: " + ", ".join(options))
    return value


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError("{}: {}".format(path, exc)) from exc


def defaults_path():
    result = subprocess.run(
        [os.environ.get("LCARS_GIT_BIN", "git"), "rev-parse", "--git-common-dir"],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode:
        raise ValueError("standing answers require a git repository: " + result.stderr.strip())
    return Path(result.stdout.strip()) / "lcars/brief-defaults.json"


def check_defaults(answers):
    if not isinstance(answers, dict):
        raise ValueError("standing answers must be a JSON object")
    for key, value in answers.items():
        if key not in ("projects_dir", "working_hours", "cadence"):
            raise ValueError("unknown standing answer: " + key)
        text(value, key)
    return answers


def load_defaults(path):
    answers = read_json(path) if path.exists() else {}
    if isinstance(answers, dict):
        answers = dict(answers)
        for key in ("merge_policy", "ceiling_policy"):
            if key in answers:
                del answers[key]
                print(f"lcars brief: legacy {key} ignored; permission must be "
                      "granted for this work order only.", file=sys.stderr)
    return check_defaults(answers)


def save_defaults(path, answers):
    updated = dict(load_defaults(path), **check_defaults(answers))
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(json.dumps(updated, sort_keys=True) + "\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def with_defaults(data, answers):
    if not isinstance(data, dict):
        raise ValueError("fields must be a JSON object")
    merged = dict(answers, **data)
    repo = data.get("repo")
    if isinstance(repo, dict) and "path" not in repo and "projects_dir" in answers:
        name = text(repo.get("name"), "repo.name").rsplit("/", 1)[-1]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            raise ValueError("repo.name must end in a repository name")
        merged["repo"] = dict(repo, path=answers["projects_dir"].rstrip("/") + "/" + name)
    return merged


def assemble(data):
    if not isinstance(data, dict):
        raise ValueError("fields must be a JSON object")
    spec = data.get("spec")
    repo = data.get("repo")
    if not isinstance(spec, dict) or not isinstance(repo, dict):
        raise ValueError("spec and repo must be objects")
    location = text(spec.get("location"), "spec.location")
    origin = text(spec.get("source"), "spec.source")
    mode = choice(repo.get("mode"), ("new-private", "existing"), "repo.mode")
    presence = choice(data.get("presence"), ("present", "away"), "presence")
    merge = choice(data.get("merge_policy"), ("merge", "wait"), "merge_policy")
    ceiling = validate_ceiling_policy(data)
    chunks = data.get("chunks")
    if not isinstance(chunks, list) or not chunks:
        raise ValueError("chunks must be a non-empty list")
    graph = {}
    rows = []
    ui = []
    for chunk in chunks:
        if not isinstance(chunk, dict):
            raise ValueError("each chunk must be an object")
        key = text(chunk.get("id"), "chunk.id")
        if key in graph:
            raise ValueError("duplicate chunk: " + key)
        deps = chunk.get("depends_on")
        if not isinstance(deps, list) or any(
                not isinstance(dep, str) or not dep.strip() for dep in deps):
            raise ValueError("chunk.depends_on must be a list of ids")
        graph[key] = deps
        title = text(chunk.get("title"), "chunk.title")
        source = text(chunk.get("source"), "chunk.source")
        if not isinstance(chunk.get("ui"), bool):
            raise ValueError("chunk.ui must be true or false")
        ui_source = text(chunk.get("ui_source"), "chunk.ui_source")
        rows.append("- {} <- {}: {} [source: {}]; UI: {} [source: {}]".format(
            key, ", ".join(deps) or "none", title, source,
            "yes" if chunk["ui"] else "no", ui_source))
        if chunk["ui"]:
            ui.append(key)
    remaining = set(graph)
    completed = set()
    waves = []
    while remaining:
        ready = sorted(key for key in remaining if set(graph[key]) <= completed)
        if not ready:
            raise ValueError("chunk dependencies contain a cycle or unknown id")
        waves.append(ready)
        completed.update(ready)
        remaining.difference_update(ready)
    # Width is the largest antichain, not just the largest topological wave.
    reachable = {}
    for wave in waves:
        for key in wave:
            reachable[key] = set(graph[key])
            for dep in graph[key]:
                reachable[key].update(reachable[dep])
    matching = {}

    def augment(key, seen):
        for dep in sorted(reachable[key]):
            if dep in seen:
                continue
            seen.add(dep)
            if dep not in matching or augment(matching[dep], seen):
                matching[dep] = key
                return True
        return False

    width = len(graph) - sum(augment(key, set()) for key in sorted(graph))
    hours = text(data.get("working_hours"), "working_hours")
    cadence = text(data.get("cadence", "2 hours"), "cadence")
    report = data.get("report", {})
    if not isinstance(report, dict):
        raise ValueError("report must be an object")
    target = choice(report.get("destination", "artifact"),
                    ("file", "gist", "artifact", "viewscreen"), "report.destination")
    if target == "gist":
        raise ValueError("gist accepts text only, but this work order requires pictures")
    if report.get("pictures", True) is not True or report.get("required", True) is not True:
        raise ValueError("this work order requires a published standup with pictures")
    data["report"] = {"destination": target, "pictures": True, "required": True}
    data["cadence"] = cadence
    engines = data.get("engines")
    if not isinstance(engines, dict):
        raise ValueError("engines must declare orchestrator and workers")
    orchestrator = choice(engines.get("orchestrator"), ("claude", "copilot"),
                          "engines.orchestrator").capitalize()
    workers = choice(engines.get("workers"), ("claude", "copilot", "mix"),
                     "engines.workers")
    workers = ("a mix (" + text(engines.get("routing"), "engines.routing") + ")"
               if workers == "mix" else workers.capitalize())
    number_one = choice(data.get("number_one"), ("on", "off"), "number_one")
    # S448 F40/F44 — OPTIONAL. Absent entirely (every existing work order,
    # including the captain's own live ones) assembles and validates exactly
    # as before: no permission is defaulted, and `holodeck-start` (lcars-eeh/
    # ech.sh) refuses to touch LCARS_VIEWSCREEN_ALLOW_AI without this field
    # present and true. When the captain reviews and approves THIS document —
    # the one place he already reviews and approves a round, before it starts
    # — a declared `viewscreen_permit: true` is his advance consent for the
    # daemon the round's own "ui: true" chunks need; it is recorded in
    # `workOrder.fields` (never inherited by another run) and is never typed
    # at a terminal mid-round. The guard in viewscreen.sh is NOT touched: this
    # only lets trusted, tested code (not a human, not a second bypass env
    # var) compute the SAME existing bypass from a grant he already signed.
    viewscreen_permit = data.get("viewscreen_permit")
    viewscreen_permit_source = None
    if viewscreen_permit is not None:
        if not isinstance(viewscreen_permit, bool):
            raise ValueError("viewscreen_permit must be true or false")
        viewscreen_permit_source = text(data.get("viewscreen_permit_source"),
                                        "viewscreen_permit_source")
    lines = [
        "# ECH work order: " + text(data.get("slice"), "slice"),
        "Spec: {} [source: {}]".format(location, origin),
        "Repository: {} {}; local path: {} [captain]".format(
            mode, text(repo.get("name"), "repo.name"),
            text(repo.get("path"), "repo.path")),
        "Presence: {} [captain]".format(presence),
        "Autonomy: " + ("proceed within this slice; queue non-blocking questions."
                        if presence == "away" else
                        "report decisions as they arise; captain is present."),
        "Merge policy: {} [captain]".format(
            "merge as work passes" if merge == "merge" else "open PRs and wait"),
        "Ceiling policy: {} [captain / this work order only]".format(ceiling),
        "Permission: {} for this work order only; a run can last days. "
        "It ends with this job and is never inherited by another run.".format(merge),
        "Working hours: {} [captain / standing answer]".format(hours),
        "Throttle machine load during these working hours; defer heavy parallel work "
        "outside them. Never exceed the natural concurrency cap.",
        "",
        "## Run shape (derived from the cited spec sections)",
        *rows,
        "Dependency waves: " + " -> ".join(", ".join(wave) for wave in waves),
        "Natural concurrency cap: {} (dependency-graph width; sources above)".format(width),
        "",
        "## Test time budgets (verbatim from spec)",
    ]
    for field in ("test_budgets", "guards"):
        if not isinstance(data.get(field), list) or not data[field]:
            raise ValueError(field + " must be a non-empty list of sourced text")
    lines.extend("- " + sourced(item, "test_budgets") for item in data["test_budgets"])
    lines.extend(["", "## Guard rules: prove these fire; do not redesign them."])
    lines.extend("- " + sourced(item, "guards") for item in data["guards"])
    lines.extend(["", "## Done when", sourced(data.get("done_when"), "done_when")])
    lines.extend([
        "",
        "## Mid-round fault triage (derived from Done when)",
        "Sort every fault found mid-round into exactly one bucket: BLOCKS, FILES, or NOTES.",
        "BLOCKS: it violates the Done-when line above, or it is a regression in a "
        "file this round touched. Fix it. Three rounds max on the blocking set, "
        "then stop and ask.",
        "FILES: real and reproducible, but outside the Done-when line. File it, "
        "name it in the standup, and ship anyway.",
        "NOTES: cosmetic or speculative. One line in the log, nothing else.",
        "Termination signal is not a round counter: track whether the BLOCKS "
        "queue is shrinking round over round, using the standup's own bugs-filed "
        "/ blocking counts (`lcars standup` already renders both). If three "
        "rounds pass and the blocking count has not shrunk, the Done-when line "
        "itself was wrong; stop and report what is left and what it would take, "
        "rather than grinding a fourth round.",
        "FIXED means observed, never claimed: before a BLOCKS item leaves the "
        "bucket, state what you would have to SEE to call it fixed, then see it.",
    ])
    if urlsplit(location).scheme.lower() in ("http", "https"):
        lines.extend(["", "Spec handoff: save it into the repo first; sub-agents cannot "
                      "open the link. Pass the saved local path to helpers "
                      "[source: " + location + "]."])
    if ui:
        lines.extend(["", "holodeck-first: " + ", ".join(ui) +
                      ". Prototype and review these UI chunks before implementation "
                      "[sources: UI citations above]."])
    else:
        lines.extend(["", "No UI chunks in this slice [sources: UI citations above]."])
    if viewscreen_permit is not None:
        if viewscreen_permit:
            lines.append(
                "Viewscreen permit: GRANTED for this work order only [source: {}]. "
                "`lcars-ech holodeck-start` may read this recorded grant and start "
                "the holodeck daemon for this round's ui chunks itself, with no "
                "permit variable in anyone's shell and no second ask at the "
                "terminal; the viewscreen's own headless gate is untouched and "
                "still the only door.".format(viewscreen_permit_source))
        else:
            lines.append(
                "Viewscreen permit: WITHHELD for this work order [source: {}]. "
                "`lcars-ech holodeck-start` will refuse to start the holodeck "
                "daemon; stop and ask the captain before any ui chunk needs "
                "it.".format(viewscreen_permit_source))
    lines.extend([
        "",
        "## Operating instructions",
        "The orchestrator is {}; everything beneath it runs on {}.".format(
            orchestrator, workers),
        "The shared role resolver enforces the saved engine split at cold-worker "
        "spawn and refuses contradictions. Do not silently substitute engines.",
        "Seats own chunks by default, including small independent chunks, within the "
        "dependency cap. Seats are explicitly exempt from the no-delegation rule; "
        "factory workers do not substitute for seats. Apply this work order's engine "
        "routing to every seat, not just factory workers.",
        "Delegate landing to an authorized seat when you cannot attend; if authority "
        "is missing, escalate to the captain. Never bypass an approval gate or "
        "leave landing reserved to an unavailable ECH.",
        "Number One {}: {}verify this setting in `config.json`, never from a verb's output "
        "(.git/lcars/config.json).".format(
            number_one, "enable the chosen reviewer; then " if number_one == "on" else ""),
        "Headless always.",
        "Heartbeat every 30 minutes: report progress per helper; detect and restart stalled helpers "
        "after preserving their evidence.",
        "Heartbeat: inspect orphaned processes and temp dirs, disk growth, and "
        "overall process count; reconcile these against this run's owned resources.",
        "At every heartbeat, run `lcars standup` and read each named Mission's wait "
        "seconds on ECH / captain, including landing. At 30 minutes (1800 seconds), "
        "DELEGATE_OR_ESCALATE now; exit 2 is an attention alarm, not a failed render. "
        "This catches the recorded >=30-minute gaps without alarming on shorter waits. "
        "An unknown start is unknown, never zero; establish its evidence or escalate.",
        "Every probe must report examined, expected, and failed counts. Check seed "
        "writes succeeded and count actual records exercised, not empty containers. "
        "Use `lcars-eeh probe <receipt.json>` with integer examined, positive expected, "
        "and integer failed. Zero examined is EMPTY, never PASS; missing counts or "
        "incomplete coverage cannot pass. A receipt validates declared measurements, "
        "not their truth.",
        "No control proves a live model obeys a written rule: a rule with a recorded "
        "64-minute cost was broken anyway. These wording changes are the weakest "
        "control; measured wait ages and counted receipts expose omissions, not obedience.",
        "Standup every {}: run `lcars standup`; every figure comes from the record, "
        "never compose a report by hand; include pictures (screenshots or rendered progress diagrams); "
        "publish to ONE artifact and update it rather than re-create it. "
        "Standup destination: {}.".format(cadence, target),
        "Stop and ask: spending money, making anything public, a spec deviation "
        "an ADR cannot cover, ambiguous or missing spec requirements, "
        "data-safety risks, new credentials or unapproved paid services, permission changes, "
        "irrecoverable stalls, or resource limits that cannot be respected. "
        "When away, park blocked work and report; do not guess approval.",
        "Clean up after yourself: stop owned helpers and remove owned temporary "
        "files and directories; preserve evidence and never remove unrelated resources.",
    ])
    return "\n".join(lines) + "\n"


parser = argparse.ArgumentParser(description="Assemble an ECH work order from declared JSON fields.")
sub = parser.add_subparsers(dest="command", required=True)
assembly = sub.add_parser("assemble")
assembly.add_argument("fields", type=Path)
validation = sub.add_parser("validate")
validation.add_argument("prompt", type=Path)
defaults = sub.add_parser("defaults")
actions = defaults.add_subparsers(dest="action", required=True)
actions.add_parser("show")
setting = actions.add_parser("set")
setting.add_argument("answers", type=Path)
args = parser.parse_args()
try:
    if args.command == "assemble":
        fields = with_defaults(read_json(args.fields), load_defaults(defaults_path()))
        order = args.fields.with_suffix(".work-order.json")
        prompt = assemble(fields)
        prompt += ("Work order record: " + str(order.resolve()) +
                   "; start this job with `lcars-ech init --spec <saved-spec> "
                   "--work-order <this-record>`.\n")
        validate(prompt)
        order.write_text(json.dumps(fields, indent=2) + "\n", encoding="utf-8")
        sys.stdout.write(prompt)
    elif args.command == "validate":
        validate(args.prompt.read_text(encoding="utf-8"))
    elif args.command == "defaults":
        path = defaults_path()
        if args.action == "set":
            save_defaults(path, read_json(args.answers))
        else:
            sys.stdout.write(json.dumps(load_defaults(path), sort_keys=True) + "\n")
except (ValueError, OSError) as exc:
    print("lcars brief: " + str(exc), file=sys.stderr)
    sys.exit(1)
PY
