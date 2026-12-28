#!/usr/bin/env bash
set -euo pipefail
exec python3 - "$(dirname "${BASH_SOURCE[0]}")/../lcars-eeh/work-order.py" "$@" <<'PY'
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import runpy
import signal
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

WORK_ORDER_PY = Path(sys.argv.pop(1))
validate_ceiling_policy = runpy.run_path(str(WORK_ORDER_PY))["validate_ceiling_policy"]
# .../skills/lcars-eeh/work-order.py -> .../skills
SKILLS = WORK_ORDER_PY.resolve().parents[1]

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


# S459 D8 — A REAL WALL-CLOCK BOUND ON THE PUBLISHER PROBE. `publish.py`'s own
# `timeout=5` is PER SOCKET OPERATION, not a deadline: measured against a server
# dripping one header line every four seconds, `assemble` took 24.15 seconds and
# still SUCCEEDED. A brief must not be held open by whatever is listening on the
# other end of a recorded URL, so the whole probe gets one deadline, once.
PUBLISHER_DEADLINE = float(os.environ.get("LCARS_BRIEF_PUBLISHER_TIMEOUT", "10"))


@contextmanager
def deadline(seconds, what):
    def expire(signum, frame):
        raise TimeoutError("{} did not answer within {:g} seconds".format(what, seconds))
    previous = signal.signal(signal.SIGALRM, expire)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def publisher_reader():
    """`publish.py`'s `require_publisher`, the SAME reader `init` uses.

    S458's init-time gate (`lcars-eeh/standup-clock.py` `prepare`) calls this
    exact function. The brief calls it too rather than forming a second opinion
    about what is deliverable: two readers would drift, and a brief that
    disagreed with init would put the captain back where he started.
    """
    sys.path.insert(0, str(SKILLS / "lcars-standup"))
    try:
        from publish import require_publisher
    except ImportError as error:
        raise ValueError(
            "cannot read the publisher contract at {}: {}".format(
                SKILLS / "lcars-standup/publish.py", error)) from error
    return require_publisher


def resolve_root(repo):
    """Bind the lcars root `init` will use, or say plainly that it cannot be bound.

    D1, measured: the brief used to compute `Path(repo.path)/".git/lcars"` and
    SKILL.md claimed that made a brief-time pass equivalent to an init-time
    pass. It does not. `init` resolves `${LCARS_ECH_CWD:-$PWD}/.git/lcars`
    (ech.sh "where we are"); the FORMULA matches, but the INPUTS are unbound —
    `repo.path` is a string the captain typed and `LCARS_ECH_CWD` is wherever
    `init` is later run. Repo A recording a daemon and repo B not recording one
    was demonstrated end to end as BRIEF ASSEMBLED / INIT REFUSED. Worse, a
    RELATIVE `repo.path` used to resolve against whatever directory `lcars
    brief` happened to run in, so it could probe a different machine-local
    daemon on each invocation.

    So this binds what CAN be bound and names what cannot: the declared path is
    made absolute against the brief's own cwd, and `git -C <path> rev-parse
    --show-toplevel` must agree that it is a real checkout — the same way
    `defaults_path()` already trusts git rather than string arithmetic. A path
    that is missing, not a directory, or not a checkout is reported AS THAT
    (D6), never as a missing daemon: an error naming the wrong remedy is the
    F65 shape this row opened with.

    Returns (root, note). `note` is non-None exactly when the root is unbound.
    """
    declared = text(repo.get("path"), "repo.path")
    path = Path(declared).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    if not path.exists():
        return None, ("the product repo path {} (declared as {!r}) does not exist yet"
                      .format(path, declared))
    if not path.is_dir():
        return None, ("the product repo path {} (declared as {!r}) is not a directory"
                      .format(path, declared))
    result = subprocess.run(
        [os.environ.get("LCARS_GIT_BIN", "git"), "-C", str(path),
         "rev-parse", "--show-toplevel"],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode or not result.stdout.strip():
        return None, ("the product repo path {} is not a git checkout, so `lcars-ech "
                      "init` cannot run there and this round can record nothing in it"
                      .format(path))
    return Path(result.stdout.strip()) / ".git/lcars", None


def undeliverable(target, where, reason):
    """The executive refusal: what it costs, and what the alternatives deliver."""
    return (
        "report.destination {!r} is not deliverable by the unattended run: {}. "
        "`lcars-ech init` runs this same check and REFUSES the work order, so "
        "leaving this answer costs the whole run before a line of it is built, "
        "while changing it now costs nothing. What the alternatives actually "
        "deliver: `file` writes every standup, pictures included, under "
        "{}/standups, needing only a writable repo; `viewscreen` serves those same "
        "standups in a browser, but only where a viewscreen daemon is already "
        "recorded in that repo and answering; `artifact` needs an executable "
        "LCARS_ARTIFACT_BIN, which LCARS does not ship.".format(
            target, reason, where))


def check_deliverable(target, root, root_note, engine):
    """F54 — check the destination HERE, where a different answer is still free.

    `lcars brief` wrote `report.destination: artifact` into a work order that
    `lcars-ech init` was GUARANTEED to refuse: there is no unattended artifact
    publisher. `LCARS_ARTIFACT_BIN` is unset, and an orchestrator's artifact
    capability is a tool inside its own turn, not an executable a driver can
    run. That was the brief's own doing, not the captain's answer, and it cost
    him a refused run he had already reviewed and approved.

    Returns (refusal, disclosure). NOTHING here claims a verification it did
    not perform — D7 caught exactly that: `require_publisher` returns
    IMMEDIATELY for `file` and checks nothing at all, while init's cure text
    ("make the local standup directory writable") implies otherwise. So `file`
    gets a real check, declared as the brief's own, and an unbindable root
    produces an honest disclosure in the document instead of a silent pass.

    SIDE EFFECT, stated because it is not obvious: for `viewscreen` this sends
    ONE loopback HTTP GET to the URL recorded in that repo's `viewscreen.json`
    and reads one byte. `viewscreen_base` already confines that to http on
    127.0.0.1 / localhost / ::1, but nothing confines the port or path, so
    briefing a repo whose record names the captain's own live daemon WILL
    contact it.
    """
    if target == "artifact":
        # Root-independent: this is an environment fact, so it is checked
        # whether or not the product repo can be resolved yet.
        try:
            with deadline(PUBLISHER_DEADLINE, "the artifact publisher"):
                publisher_reader()(root, {"engine": engine}, target)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            return undeliverable(target, root or "<the product repo>", str(error)), None
        return None, None
    if target == "viewscreen":
        if root is None:
            return undeliverable(
                target, root or "<the product repo>",
                root_note + ", and a viewscreen daemon is only ever recorded INSIDE "
                "the product repo"), None
        try:
            with deadline(PUBLISHER_DEADLINE, "the recorded viewscreen"):
                publisher_reader()(root, {"engine": engine}, target)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            return undeliverable(target, root, str(error)), None
        return None, None
    if target == "file":
        if root is None:
            return None, (
                "Standup destination NOT VERIFIED at brief time: {}. `lcars-ech init` "
                "is the first real check of destination {!r}; nothing in this document "
                "proved it deliverable.".format(root_note, target))
        # The brief's OWN check, NOT the shared reader's: `require_publisher`
        # returns immediately for `file`. Said plainly here because implying
        # otherwise is the defect D7 named.
        standups = root / "standups"
        existing = standups
        while not existing.exists() and existing != existing.parent:
            existing = existing.parent
        if not os.access(existing, os.W_OK):
            return undeliverable(
                target, root, "the nearest existing directory on the way to {} is {}, "
                "and it is not writable".format(standups, existing)), None
        return None, None
    return undeliverable(target, root or "<the product repo>",
                         "it has no unattended publisher"), None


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
    # S459 D2 — THE DEFAULT IS `file`, NOT `artifact`.
    # Measured on one fields object with no `report` key: the old default made
    # the brief REFUSE a shape `init` ACCEPTS (`standup-clock.py prepare`
    # defaults to `config.get("standup", "file")`), which is F54's own mirror.
    # A default guaranteed to be refused on a host with no artifact publisher
    # is the wrong default for a session called "a briefing, not an
    # interrogation" — especially while this script's own refusal text names
    # `file` as the answer that needs only a writable repo.
    target = choice(report.get("destination", "file"),
                    ("file", "gist", "artifact", "viewscreen"), "report.destination")
    if target == "gist":
        raise ValueError("gist accepts text only, but this work order requires pictures")
    if report.get("pictures", True) is not True or report.get("required", True) is not True:
        raise ValueError("this work order requires a published standup with pictures")
    # ⚰ `pictures` / `required` — PARTLY DEAD, AND THE LIVE PART CONTRADICTS S481.
    #    DOWNSTREAM they are dead: written here, seeded onto the done-line record
    #    by `done-line.py:pictures_required`, and READ BACK BY NOTHING since S481
    #    removed the picture obligation on the captain's ruling (2026-12-28).
    #    ⛔ BUT THE REFUSAL ABOVE IS LIVE: it rejects a work order that sets
    #    `pictures: false`, and the `gist` arm rejects that destination "because
    #    this work order requires pictures". So `lcars brief` still ENFORCES the
    #    requirement the rest of the factory stopped enforcing — a work order
    #    cannot currently be briefed with pictures off. Ledgered in roadmap.md
    #    under DEAD LOGIC AWAITING CLEANUP; see the note there before touching it.
    #    ⛔ DO NOT give these fields a job. The hazard is never the dead field —
    #    it is the next session noticing it is unused and "fixing" that. S464 is
    #    how that goes: "remind the agent to check its work" became a mandatory
    #    gate that killed two capstone runs.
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
    # F54 — the destination is checked against what the unattended path can
    # actually deliver, at BRIEF time.
    root, root_note = resolve_root(repo)
    refusal, disclosure = check_deliverable(target, root, root_note,
                                            engines.get("orchestrator"))
    # S459 D9 — EVERY brief-time refusal in ONE pass. Reporting only the first
    # made the captain fix one answer, re-run, and be told the next — two round
    # trips, in the session built to stop round trips.
    problems = [refusal] if refusal else []
    if target == "artifact" and not refusal:
        # D10 — the verdict on `artifact` is only as good as the shell the
        # brief ran in, so the binary that was verified is RECORDED, and the
        # document tells whoever runs `init` to supply the same one.
        data["report"]["publisher"] = os.environ.get("LCARS_ARTIFACT_BIN", "")
    # S448 F40/F44 — OPTIONAL AT THE RECORD, now REQUIRED OF A UI SLICE AT
    # ASSEMBLY (S459 F56, below). Absent entirely, no permission is ever
    # defaulted, and every work order already recorded without this field —
    # including the captain's own live ones — is read exactly as before by
    # `init` and `holodeck-start`. What S459 changed is only the question this
    # script asks before it will assemble a NEW one. `holodeck-start` (lcars-eeh/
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
    # S459 F56 — ASK FOR THE PERMIT, AND SAY WHY IN ONE LINE.
    #
    # S448 left this field OPTIONAL so the captain's already-recorded live work
    # orders, which predate it, keep working at `init` and `holodeck-start`.
    # That compatibility is unchanged and still lives in ech.sh. What was wrong
    # was here: `lcars brief` never ASKED. It assembled a slice whose four P2
    # chunks were `ui: true` and said nothing about a permission that
    # `ech.sh cmd_holodeck_start` can only mint at `init` and can NEVER add to
    # a run afterwards — three hours after S448 of row 61 shipped the very door
    # it walked into. That was the brief's own work, and the captain paid for it
    # by having to ask what the extra Holodeck permission was even for.
    #
    # So the refusal below is not "a required field is missing". It names how
    # many chunks need it, which guard in THIS document sends them through the
    # Holodeck, and that now is the only time it can be granted — the captain
    # should never have to ask what a question is for.
    if ui and viewscreen_permit is None:
        problems.append(
            "viewscreen_permit must be answered true or false, with "
            "viewscreen_permit_source naming who said so: {} of this slice's {} "
            "chunks build UI ({}), this work order's own holodeck-first rule sends "
            "every one of them through the Holodeck before implementation, and "
            "`lcars-ech holodeck-start` can only mint that permission at `init` "
            "from this record — it can never be added once the run has started, so "
            "an unanswered permit costs those chunks their holodeck step for the "
            "whole run.".format(len(ui), len(graph), ", ".join(ui)))
    if problems:
        # D9 — ONE PASS: every brief-time refusal, joined, never just the first.
        raise ValueError("; ".join(problems))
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
    # S459 D3 — A WITHHELD PERMIT MUST NOT STILL ORDER THE HOLODECK STEP.
    # Measured: ui chunks plus `viewscreen_permit: false` assembled a document
    # that said BOTH "holodeck-first: editor. Prototype and review these UI
    # chunks before implementation" AND "holodeck-start will refuse" — it
    # instructed a step it had already guaranteed would be refused, which is
    # the exact fault shape this session exists to kill. `false` is a real
    # answer and still records as WITHHELD; what changes is that the document
    # now states the consequence instead of contradicting itself.
    if ui and viewscreen_permit is False:
        lines.extend(["", "NO holodeck step for " + ", ".join(ui) +
                      ": these chunks build UI, but the viewscreen permit is WITHHELD "
                      "for this work order, so `lcars-ech holodeck-start` will refuse "
                      "and the holodeck-first review CANNOT run for them. Build them "
                      "without it, or stop and ask the captain to grant the permit in "
                      "a new work order before `init` — it can never be added to a run "
                      "already started [sources: UI citations above]."])
    elif ui:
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
        # D1 — say WHICH root was checked and that `init` re-checks from its own
        # cwd. The brief cannot bind `init`'s working directory, so it reports
        # the context it actually examined rather than claiming an equivalence.
        "Standup destination checked at brief time against {}; `lcars-ech init` "
        "re-checks from its own working directory (${{LCARS_ECH_CWD:-$PWD}}/.git/lcars), "
        "so run it in this repo or the two can still disagree.".format(
            root if root is not None else "<unresolved: " + str(root_note) + ">"),
        "Stop and ask: spending money, making anything public, a spec deviation "
        "an ADR cannot cover, ambiguous or missing spec requirements, "
        "data-safety risks, new credentials or unapproved paid services, permission changes, "
        "irrecoverable stalls, or resource limits that cannot be respected. "
        "When away, park blocked work and report; do not guess approval.",
        "Clean up after yourself: stop owned helpers and remove owned temporary "
        "files and directories; preserve evidence and never remove unrelated resources.",
    ])
    # D7 — when the root could not be bound, the document SAYS the destination
    # was not verified rather than letting a silent pass read as a check.
    if disclosure:
        lines.append(disclosure)
    if target == "artifact":
        lines.append(
            "Standup publisher: LCARS_ARTIFACT_BIN={} was verified executable at brief "
            "time and is recorded in `report.publisher`; run `lcars-ech init` with the "
            "SAME value or its own check will refuse this destination.".format(
                data["report"].get("publisher", "<unrecorded>")))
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
