#!/usr/bin/env python3
"""Collect a ledger snapshot, then render that document without reading the run."""
import argparse
import base64
from datetime import datetime, timezone
import fcntl
import hashlib
from html import escape
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import runpy
import shutil
from string import Template
import subprocess
import sys
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree
import zlib
from publish import (effective_destination, publish, queue_entries,
                     queue_lock, read_object, record_downgrade, write_object)


HERE = Path(__file__).resolve().parent
# S450: the ONE computation of "does a merge gate need the captain" already
# lives in progress-beat.py's `_verify_gate_missions` (S444 fix round 2) -
# a mission sitting at `verify` under the work order's `merge_policy: wait`.
# The standup must READ that same function, never re-derive its own second
# rule for the same question from awaitingHuman/prdPending alone - that
# duplication is exactly how the chat beat and this page disagreed about
# whether the captain was needed (S450's root cause).
#
# Loaded lazily, once, and tolerant of the sibling file being absent: a real
# install (install.sh symlinks every skills/* directory as a sibling under
# the same destination, and `.resolve()` here follows that symlink back to
# this same checkout) always has it; some of this module's own unit suites
# deliberately copy ONLY skills/lcars-standup into an isolated sandbox to
# exercise it standalone, and must keep doing that without this optional
# read crashing the whole collector.
#
# S458 EXTENDS THAT FROM ONE FUNCTION TO THE WHOLE SURFACE, because the captain
# asked for it in those words: the chat message and the published report must
# render from THE SAME COMPUTED FACTS in THE SAME THEMED FORMAT, so they cannot
# disagree — "he tweaks it once and gets it everywhere". So this module now
# reads the beat's own `needs_you_items` (the RAW item list the chat card's
# count, its tier selection and its NEEDS YOU headlines are all built from) and
# renders those very strings, rather than describing the same gates in a second
# vocabulary of its own. One definition, one voice, two surfaces.
_BEAT = None
_BEAT_LOAD_TRIED = False


def beat(name):
    """One lazy load of the beat module; None when this sandbox has no sibling.

    A real install (install.sh symlinks every skills/* directory as a sibling
    under the same destination, and `.resolve()` here follows that symlink back
    to this same checkout) always has it. Some of this module's own unit suites
    deliberately copy ONLY skills/lcars-standup into an isolated sandbox to
    exercise it standalone, and must keep doing that without this optional read
    crashing the whole collector.
    """
    global _BEAT, _BEAT_LOAD_TRIED
    if not _BEAT_LOAD_TRIED:
        _BEAT_LOAD_TRIED = True
        path = HERE.parent / "lcars-eeh" / "progress-beat.py"
        if path.is_file():
            _BEAT = runpy.run_path(str(path))
    return (_BEAT or {}).get(name)


def verify_gate_missions(run, current):
    computed = beat("_verify_gate_missions")
    return computed(run, current) if computed else []


def needs_you(root, run, live=()):
    """THE chat beat's own "what needs the captain", verbatim, for this page.

    Returns the beat's raw item list (kind / mission / headline / rec / run) or
    None when it cannot be computed here — never a second, locally-derived
    answer to the same question, and never a silent empty list standing in for
    an unknown (an empty list on this page means "nothing needs him", which is a
    claim; absence means "not recorded", which is the truth when the sibling
    module or the run's own board cannot be read).
    """
    items, snapshot = beat("needs_you_items"), beat("snapshot")
    if not items or not snapshot:
        return None
    try:
        return items(run, snapshot(root, run, set(live)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        # A page that fails to render is worth less to the captain than a page
        # that renders and says this one reading is not recorded.
        return None
INLINE_SCALAR_MAX_CHARS = 80
HUMAN_WAIT_THRESHOLD_SECONDS = 1800
IMAGE_BUDGET_BYTES = 4 * 1024 * 1024
GOAL_NOT_RECORDED = "Goal not recorded in the available work order or Mission PRD."


def snapshot_identity(root, mission):
    run = read_object(root / "autopilot.json")
    scope = "run:" + str(run["startedAt"]) if "startedAt" in run else "unscoped"
    return scope, json.dumps([scope, mission])


def retention_limit(root):
    value = read_object(root / "config.json").get("standupRetention", 50)
    if type(value) is not int or value < 1:
        raise ValueError("config.json standupRetention must be a positive integer")
    return value


def prune_snapshots(root, limit):
    """Keep recent snapshots and publication evidence; never follow deletion symlinks."""
    standups = root / "standups"
    try:
        with queue_lock(root):
            if standups.is_symlink():
                raise ValueError("standups is a symlink; refusing to prune")
            snapshots = sorted(
                (path for path in standups.iterdir()
                 if re.fullmatch(r"\d{8}T\d{6}(?:\.\d{6})?Z", path.name)
                 and not path.is_symlink() and path.is_dir()
                 and (path / "standup.json").is_file()),
                reverse=True)
            keep = {path.name for path in snapshots[:limit]}
            names = {path.name for path in snapshots}

            def protect_path(path):
                resolved = path.resolve()
                if resolved.is_relative_to(standups.resolve()):
                    relative = resolved.relative_to(standups.resolve())
                    if relative.parts:
                        keep.add(relative.parts[0])

            def protect_url(url):
                parsed = urlsplit(url)
                parts = unquote(parsed.path).split("/")
                keep.update(names.intersection(parts))
                if parsed.scheme == "file" and parsed.netloc in ("", "localhost"):
                    protect_path(Path(unquote(parsed.path)))
                elif "/standup/" in parsed.path:
                    protect_path(standups / unquote(parsed.path.split("/standup/", 1)[1]))

            protect_path(standups / "latest")
            entries = queue_entries(root)
            for archive in (standups / "publish-queue-archive").glob("*.json"):
                archived = read_object(archive).get("entries", [])
                if not isinstance(archived, list) or not all(isinstance(e, dict) for e in archived):
                    raise ValueError(f"{archive}: entries must be a list of objects")
                entries.extend(archived)
            for entry in entries:
                if entry.get("status") != "pending":
                    continue
                keep.add(entry.get("id"))
                reference = Path(entry["standup"])
                protect_path(reference if reference.is_absolute() else root / reference)
            for saved in read_object(standups / "destinations.json").values():
                if not isinstance(saved, dict):
                    raise ValueError("standup destinations must contain objects")
                for target in saved.values():
                    if not isinstance(target, dict) or not isinstance(target.get("url"), str):
                        raise ValueError("standup destination must contain a URL")
                    keep.add(target.get("snapshot"))
                    protect_url(target["url"])
            removed = 0
            for path in snapshots:
                if path.name not in keep:
                    shutil.rmtree(path)
                    removed += 1
            if removed:
                index_path = standups / "latest-by-scope.json"
                index = read_object(index_path)
                index["snapshots"] = {
                    key: name for key, name in index.get("snapshots", {}).items()
                    if name in keep}
                write_object(index_path, index)
                print(f"lcars standup: retention pruned {removed} snapshots; kept the "
                      f"{limit} most recent plus publication references", file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"lcars standup: WARNING retention could not finish: {error}; "
              "unverified snapshots were not pruned", file=sys.stderr)


def load(path):
    return json.loads(path.read_text())


def fact(value, sources):
    return {"value": value, "sources": sources}


def recorded_string(value):
    return isinstance(value, str) and bool(value.strip())


def measured_figure(measured):
    """`WxH`, and WHETHER THAT FIGURE WAS DECODED OR ONLY CLAIMED.

    ⚠ S476 FIX ROUND 2 (F1). A picture's dimensions come out of its own header,
    which is a CLAIM. For PNG `done-line.py:picture_is_whole` inflates the pixel
    data and refuses a header its pixels do not support, so the figure is a
    measurement. For JPEG, GIF and WEBP the wholeness check is structural only,
    the bitstream is not decoded, and the figure stays a claim — which this page
    says beside it rather than leaving the reader to assume otherwise. A named
    weaker guarantee is honest; a silent one is the defect.
    """
    figure = f"{measured.get('width')}x{measured.get('height')}"
    if measured.get("geometry") == "decoded":
        return figure
    if measured.get("geometry"):
        return f"{figure} (claimed by the file's header, not decoded)"
    return figure


def picture_mime(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        offset, compressed = 8, bytearray()
        if (data[12:16] != b"IHDR" or len(data) < 33
                or not int.from_bytes(data[16:20], "big")
                or not int.from_bytes(data[20:24], "big")):
            return None
        while offset + 12 <= len(data):
            size = int.from_bytes(data[offset:offset + 4], "big")
            kind = data[offset + 4:offset + 8]
            end = offset + 12 + size
            if end > len(data):
                return None
            if kind == b"IDAT":
                compressed.extend(data[offset + 8:end - 4])
            if kind == b"IEND":
                try:
                    return "image/png" if zlib.decompress(compressed) else None
                except zlib.error:
                    return None
            offset = end
        return None
    if (data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 14
            and int.from_bytes(data[6:8], "little")
            and int.from_bytes(data[8:10], "little")
            and b"\x2c" in data[13:] and data.endswith(b"\x3b")):
        return "image/gif"
    if data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
        return "image/jpeg"
    if (data.startswith(b"RIFF") and data[8:12] == b"WEBP"
            and data[12:16] in (b"VP8 ", b"VP8L", b"VP8X")
            and 20 < int.from_bytes(data[4:8], "little") + 8 <= len(data)):
        return "image/webp"
    if data.lstrip().startswith(b"<"):
        try:
            root = ElementTree.fromstring(data)
        except ElementTree.ParseError:
            return None
        if root.tag in ("svg", "{http://www.w3.org/2000/svg}svg"):
            return "image/svg+xml"
    return None


# S471 — a destination that CANNOT carry an image says which one can, and why.
# The captain asked for the pictures IN the reports. A report that lists
# filenames has not satisfied him: row 62's capstone produced eleven real
# product screenshots and he still had to be handed them by hand. So where a
# shot cannot be carried, the reason is named next to it and the surface that
# does carry it is named too - never a silent degradation to a path.
OUTSIDE_THE_MISSION = (
    "carried as a path, not as an image: the recorded screenshot resolves "
    "outside this Mission's directory AND outside this run's own evidence area "
    "(.git/lcars), and this page only embeds bytes it can prove belong to the "
    "run it is reporting on")

# S478 — THE RUN ROOT IS THE RUN'S OWN EVIDENCE AREA, AND THIS IS THE ONLY
# BOUNDARY LEFT. HOLOGRAM-COMMAND-MODE.md:1149 tells the ECH to capture its
# pictures under `.git/lcars/` - "the RECORD goes to the run root; the PICTURE
# should as well" - and the ECH obeys it. A Mission's `live-check/checks.json`
# therefore legitimately cites run-root shots; `orchestrator_observations` has
# always read those same files without complaint, because it reads its record
# AT the run root rather than under a Mission. Measuring a Mission's evidence
# against the MISSION DIRECTORY alone made the doc and the renderer disagree,
# and the renderer won by killing the page:
#     lcars standup: missions/lcars-20261228-001-424f/live-check/checks.json:
#     evidence escapes the Mission
# on the 2026-12-28 capstone run. What is still refused is what the run never
# captured: a shot in /tmp, in the repo working tree, or anywhere else off the
# run's own evidence area. Refused, and NAMED - never silently dropped, and
# never fatal.
OUTSIDE_THE_RUN_ROOT = (
    "the recorded evidence resolves outside this run's own evidence area "
    "(.git/lcars), so this page cannot prove it belongs to the run it is "
    "reporting on and will not show it")
UNRESOLVABLE_EVIDENCE = (
    "the recorded evidence path could not be resolved on this filesystem, so "
    "this page cannot show it")


def clause_shot_lines(clause):
    """Each screenshot's viewport, DECLARED size and the size it MEASURED.

    Both numbers, deliberately: S464 refuses a shot whose dimensions do not
    match its declared viewport, so showing only the declared one would be
    showing the expectation rather than the measurement - which is the
    self-report this row exists to refuse.
    """
    lines = []
    for shot in clause.get("screenshots") or []:
        if not isinstance(shot, dict):
            continue
        size = shot.get("measured") or {}
        width, height = size.get("width"), size.get("height")
        measured = (f"{width}x{height}" if type(width) is int and type(height) is int
                    else "dimensions not recorded")
        lines.append({"viewport": shot.get("viewport") or "viewport not recorded",
                      "measured": measured, "format": size.get("format"),
                      "scale": size.get("scale"),
                      "observation": shot.get("observation") or "observation not recorded",
                      "path": shot.get("path")})
    return lines


# ===========================================================================
# S476 — WHAT THE ORCHESTRATOR ITSELF LOOKED AT
# ===========================================================================
# `looked_at` below renders a CHUNK's done-line record, written at that chunk's
# gate. On the 2026-12-27 capstone re-run a cold ECH drove the real product —
# 81 covered gridcells, a click revealing one — NO CHUNK REACHED ITS GATE, and
# this page therefore rendered the orchestrator's look nowhere at all. Row 62's
# outbox shape a fourth time.
#
# ⚠ IT IS A SEPARATE CARD, NOT A ROW IN THE CHUNK CARD, AND THAT IS THE POINT.
# "It renders beside the chunk verdicts, CLEARLY ATTRIBUTED TO THE ORCHESTRATOR
# rather than to a chunk, so it can never be mistaken for a chunk having passed
# its gate." A chunk's card is keyed `data-looked-mission`; this one is keyed
# `data-observer="orchestrator"` and says in words that it is not a done-line
# verdict. The record it reads lives at the RUN root for the same reason — see
# `done-line.py:OBSERVATIONS`.
#
# ⚠ AND IT IS LENIENT, for the reason `mission_done_line` is: an OPTIONAL reading
# that is absent, empty or corrupt must render exactly as today, with no new
# line. An empty block would read as "nothing was found", which is a claim;
# absence is the truth.
# ⚠⚠ S476 FIX ROUND 1 — THIS READER RE-MEASURES. IT BELIEVED EVERYTHING BEFORE.
# At the pre-cure code this function filtered on `isinstance(row, dict)` and
# `recorded_string(row.get("opened"))` AND NOTHING ELSE. Hand-write
# `live-check/observations.json`, never call `observe`, and every refusal at the
# write door was void: 50 rows citing 50 files that have never existed rendered
# "50 action(s) driven and 50 picture(s) measured"; `{"by": "captain", "id": "M0
# done-line"}` rendered "recorded … by the captain"; a row with NO EVIDENCE AT
# ALL rendered beside "I validated the whole product and it all worked" — the
# exact sentence this row exists to refuse, counted as an observation on the
# captain's published page.
#
# THE CURE IS `done-line.py:revalidate_observations`, CALLED HERE AND BY
# `ech.sh report`, because two copies of a rule is how two surfaces start
# disagreeing. ABSENT STILL MEANS ABSENT — a missing, empty or corrupt record
# returns `[]` and renders nothing, which is what the rationale above argues
# for. INVALID NOW MEANS DROPPED OR MARKED, which is what it never argued for.
OBSERVATIONS_PATH = "live-check/observations.json"
# S481 — WHAT THIS PAGE SAYS WHEN NOBODY LOOKED, AND IT IS THE WHOLE TRADE THIS
# SESSION MAKES. The gate that refused a merge for a missing done-line record is
# gone, so an unchecked chunk is now REACHABLE — and the captain reads this page
# cold. It is spelled out in the same words `ech.sh` uses at the gate and at the
# merge call, so one fact reads identically wherever he meets it.
NOBODY_CHECKED_SHOWN = ("NOBODY CHECKED THIS CHUNK — no action driven and no "
                        "evidence recorded against any done-line clause")
_DONE_LINE, _DONE_LINE_TRIED = None, False


def done_line(name):
    """One symbol out of `done-line.py`, or `None` — loaded the way `beat` is."""
    global _DONE_LINE, _DONE_LINE_TRIED
    if not _DONE_LINE_TRIED:
        _DONE_LINE_TRIED = True
        path = HERE.parent / "lcars-eeh" / "done-line.py"
        if path.is_file():
            try:
                _DONE_LINE = runpy.run_path(str(path))
            except Exception:                                 # noqa: BLE001
                _DONE_LINE = None
    return (_DONE_LINE or {}).get(name)


def orchestrator_observations(record, root):
    """The run-root observation rows, RE-MEASURED AGAINST DISK, or `[]`.

    ⚠ NOT ONE FIGURE HERE IS TAKEN ON THE RECORD'S WORD. `id` and `by` are
    re-derived, every cited picture is re-measured against the file that is on
    disk right now, the step sequence is re-checked, and a row left with no
    driven action and no measured picture is DROPPED — an observation with no
    evidence is a red, not a pass, and a reader that refuses a row stalls
    nothing because this channel gates nothing.

    `at` is the one thing no reader can re-derive: it is the producer's own
    clock reading. It is carried through and every surface renders it as what
    the RECORD SAYS, never as something this module measured.
    """
    if not (root / OBSERVATIONS_PATH).is_file():
        return []
    revalidate = done_line("revalidate_observations")
    if revalidate is None:
        # The re-validator is the only thing that makes this record believable,
        # so without it the honest page says NOTHING. Absence is the truth; a
        # card rendered on an unchecked record is the defect.
        return []
    try:
        record.source(OBSERVATIONS_PATH)
        rows = revalidate(root)
    except (OSError, ValueError):
        return []
    out = []
    for row in rows:
        shots = row.get("screenshots") or []
        steps = row.get("actions") or []
        # ⚠ S476 FIX ROUND 2 (F1) — THIS PAGE'S OWN DECODER IS NOW CONSULTED BY
        # THE CAPTION, THE FIGURE AND THE HEADLINE. `picture_mime` already
        # refused a 60-byte header-plus-`IDAT` ("image unavailable, not
        # recorded: invalid or unsupported image") — and it was asked ONLY at
        # the moment of embedding, so the caption beside that span still read
        # `desk measured 1280x800`, `picturesMeasured` still counted it and the
        # headline still said "1 picture(s) measured". A decoder whose answer
        # reaches one `<span>` and none of the figures is not a check. It is
        # asked HERE, once, where the count is computed, so a file this page
        # cannot decode is DROPPED rather than captioned.
        for shot in shots:
            if shot.get("unavailable") or not shot.get("path"):
                continue
            try:
                blob = Path(shot["path"]).read_bytes()
            except OSError as fault:
                shot["unavailable"] = (
                    f"{shot['path']} could not be read when this page was "
                    f"rendered ({fault}), so nothing here is a measurement")
                continue
            if picture_mime(blob) is None:
                shot["unavailable"] = (
                    f"{shot['path']} is not an image THIS PAGE CAN DECODE — its "
                    "header parses and its pixels do not come back. It is not "
                    "counted, not captioned with a size and not shown, because a "
                    "size beside a picture that will not decode is a measurement "
                    "of nothing")
        out.append({
            "id": row["id"],
            "by": row["by"],
            "opened": row["opened"],
            "at": row.get("at") or "not recorded",
            "note": row.get("note"),
            "notAVerdict": row["notAVerdict"],
            "problems": row.get("problems") or [],
            "actionsDriven": len(steps),
            "picturesMeasured": sum(1 for shot in shots if not shot.get("unavailable")),
            "steps": [{"step": step.get("step"),
                       "action": step.get("action") or "not recorded",
                       "expect": step.get("expect") or "not recorded",
                       "observed": step.get("observed") or "not recorded"}
                      for step in steps],
            "screenshots": [
                {"viewport": shot.get("viewport") or "viewport not recorded",
                 "measured": (measured_figure(shot["measured"])
                              if shot.get("measured") and not shot.get("unavailable")
                              else "dimensions not recorded"),
                 "path": shot.get("path") or "",
                 "observation": shot.get("observation") or "not recorded",
                 **({"unavailable": shot["unavailable"]} if shot.get("unavailable") else {})}
                for shot in shots],
        })
    return out


def looked_at(record, root, mid, prefix, done_line_path, done, evidence_moment):
    """One chunk's look, as recorded facts, with its pictures put in the feed.

    EVERY FIGURE COMES FROM THE RECORD (row 61's rule) - the clause verdicts, the
    declared viewports, the measured dimensions, the action count and the routing
    channel are all read out of `live-check/done-line.json`, never composed here.
    """
    mission_dir = root / prefix
    clauses, actions, shots = [], 0, 0
    for index, clause in enumerate(done["clauses"]):
        if not isinstance(clause, dict):
            raise ValueError(f"{done_line_path}: clause {index} must be an object")
        steps = clause.get("actions") or []
        pictures = clause_shot_lines(clause)
        actions += len(steps)
        shots += len(pictures)
        routing = clause.get("routing")
        clauses.append({
            "id": clause.get("id"), "text": clause.get("text"),
            # A clause with NO verdict is a red, never a pass (S464's own rule,
            # and row 63's standing one: an absence of evidence is a red).
            "verdict": clause.get("verdict") or "NO VERDICT RECORDED",
            "reason": clause.get("reason") or "",
            "actionsDriven": len(steps),
            "steps": [f"{step.get('step')}. {step.get('action')} — expected "
                      f"{step.get('expect')}, observed {step.get('observed')}"
                      for step in steps if isinstance(step, dict)],
            "screenshots": pictures,
            # S481 — `noVisualSurface` AND `notOwned` ARE GONE FROM THIS CARD
            # WITH THE DECLARATIONS THEY RENDERED. Both were receipts for a way
            # out of a refusal: `visualSurface: false` + `noPictureReason` and
            # `owned: false` + `notOwnedReason`. With nothing refusing, a clause
            # with no visual surface needs no declaration at all, so there is no
            # receipt to carry and a clause with no shot simply says so.
            **({"routedDown": routing.get("channel"),
                "routedFiling": routing.get("filing"),
                "routedMission": routing.get("mission")}
               if isinstance(routing, dict) else {}),
        })
        for position, shot in enumerate(pictures, 1):
            raw = shot["path"]
            # ⚠ THE MISSION IS NAMED FIRST. The default clause ids are `d1..dn`,
            # so on a five-chunk run every chunk contributes a "clause d1" and
            # the alt text alone could not tell them apart - only the figcaption's
            # path disambiguated them, and alt text is what a reader who cannot
            # see the picture gets. The clause phrase that follows is left
            # byte-identical, because the suite asserts it verbatim.
            title = (f"Mission {mid} — Done-line clause {clause.get('id')} — "
                     f"{shot['viewport']} {shot['measured']}")
            detail = (f"verdict {clause.get('verdict') or 'NO VERDICT RECORDED'} — "
                      f"{shot['observation']}")
            original = Path(raw) if recorded_string(raw) else None
            if original is not None and not original.is_absolute():
                original = mission_dir / "live-check" / original
            if original is not None and not (
                    original.resolve().is_relative_to(mission_dir.resolve())
                    # S478 — and the run root, the same boundary
                    # `evidence_moment` now applies. A clause shot the ECH
                    # captured to `.git/lcars/shots/` as instructed is the
                    # run's own evidence: it is SHOWN, not named.
                    or original.resolve().is_relative_to(root.resolve())):
                # NAMED, NOT DROPPED. A page that refuses to render is worth
                # less to the captain than a page that renders and says this
                # one shot could not be carried (S458's own ruling, applied to
                # a picture). S478: `evidence_moment` no longer RAISES on an
                # escape either — it degrades the same way — so this is now the
                # CLAUSE-CARD half of one shared rule rather than a guard in
                # front of a fatal one.
                feed_path = record.source(done_line_path,
                                          f"/clauses/{index}/screenshots/{position - 1}/path")
                clauses[-1]["screenshots"][position - 1]["unavailable"] = OUTSIDE_THE_MISSION
                continue
            # ==========================================================
            # ⚠ S481 FIX ROUND 1 (D5) — A PICTURE THAT IS GONE IS NOT A
            # PICTURE THIS PAGE HAS, AND THE COUNT MUST NOT SAY OTHERWISE
            # ==========================================================
            # MEASURED: an honest evidenced pass with its three screenshots then
            # deleted published `"screenshotsRecorded": 3` into `standup.json`
            # with three `unavailable` notes elsewhere in the same document, and
            # captioned every one of them `phone measured 390x844` off the
            # record's own word. The ORCHESTRATOR's card has answered this since
            # S476 — "every figure was RE-MEASURED off the files on disk as this
            # report was written, never taken on the record's word", and
            # `picturesMeasured` counts only what came back. The CHUNK card,
            # which is the one a merge rests on, took the record's word. So the
            # file is read again here and a cited picture that is not on disk is
            # NAMED rather than counted. Nothing refuses; the page renders and
            # the clause keeps its verdict.
            missing = None
            if not original.is_file():
                missing = (f"{raw} was cited by this record and is NOT ON DISK "
                           "now, so nothing here is a measurement of it")
            elif original.stat().st_size == 0:
                missing = (f"{raw} is empty now, so nothing here is a "
                           "measurement of it")
            if missing is not None:
                record.source(done_line_path,
                              f"/clauses/{index}/screenshots/{position - 1}/path")
                line = clauses[-1]["screenshots"][position - 1]
                line["unavailable"] = missing
                line["measured"] = "dimensions not recorded"
                continue
            # The MEASURED numbers are two keys away in the same record, so the
            # `<img>` carries them: a tag with no width/height reflows the page
            # as each picture loads, and the numbers were already on the record.
            size = clause.get("screenshots")[position - 1].get("measured") or {} \
                if isinstance(clause.get("screenshots"), list) else {}
            evidence_moment(
                original,
                record.source(done_line_path,
                              f"/clauses/{index}/screenshots/{position - 1}"),
                mission_dir, title, detail, str(raw),
                width=size.get("width"), height=size.get("height"))
    # S481 — THE PICTURE-OBLIGATION QUEUE IS GONE AND THIS IS WHAT REPLACES IT.
    # It read `standups/picture-obligations.json` for a row whose status was
    # `unsatisfied` or `failed` and rendered `PICTURE OBLIGATION OUTSTANDING —
    # owed for 3h 12m`. There is no queue now; the fact the captain needs is
    # simpler and is recorded by the gate itself, so it is read and not derived.
    nobody_checked = bool((done.get("exercised") or {}).get("nobodyChecked"))
    # S481 FIX ROUND 1 (D5). `shots` above is what the RECORD CITES; what this
    # page HAS is what came back off disk. Both numbers go out, so a reader can
    # reconcile the card with the record instead of choosing which to believe.
    carried = sum(1 for row in clauses for shot in row["screenshots"]
                  if not shot.get("unavailable"))
    declared = done.get("viewports")
    return {
        "mission": mid,
        "verdict": done.get("verdict") or "NO VERDICT RECORDED",
        "verifiedAt": done.get("verifiedAt"),
        "clausesJudged": sum(1 for c in clauses if c["verdict"] != "NO VERDICT RECORDED"),
        "clausesTotal": len(clauses),
        "actionsDriven": actions,
        "screenshotsRecorded": carried,
        "screenshotsCited": shots,
        "screenshotsUnavailable": shots - carried,
        "picturesOwed": bool(done.get("pictures")),
        "viewportsSource": done.get("viewportsSource") or "not recorded",
        "viewportsDeclared": [f"{v.get('name')} {v.get('width')}x{v.get('height')}"
                              for v in declared if isinstance(v, dict)]
                             if isinstance(declared, list) else [],
        "clauses": clauses,
        "nobodyChecked": nobody_checked,
    }


class Record:
    def __init__(self, root):
        self.root = root
        self.documents = {}

    def source(self, path, pointer="", kind="json"):
        key = (path, kind)
        if key not in self.documents:
            file = self.root / path
            if kind == "text":
                value = file.read_text()
            elif kind == "jsonl":
                value = [json.loads(line) for line in file.read_text().splitlines() if line.strip()]
            else:
                value = load(file)
            self.documents[key] = value
        value = self.documents[key]
        if pointer:
            for part in pointer.strip("/").split("/"):
                key = part.replace("~1", "/").replace("~0", "~")
                value = value[int(key)] if isinstance(value, list) else value[key]
        return {"path": path, "pointer": pointer, "kind": kind, "value": value}

    def field(self, path, pointer):
        source = self.source(path, pointer)
        return fact(source["value"], [source])


def pointer_key(key):
    return key.replace("~", "~0").replace("/", "~1")


def work_breakdown(record, root, scope, states):
    """Group every Mission in scope under its recorded unit, else its parent tree.

    Counts are taken only from recorded stages; a group whose total or stages the
    record does not hold carries None, never a guessed zero.
    """
    by_id = {Path(source["path"]).parent.name: source for source in states}
    autopilot = record.source("autopilot.json")["value"] if (root / "autopilot.json").is_file() else {}
    if not isinstance(autopilot, dict):
        autopilot = {}
    units, unit_sources, unit_mission = [], {}, {}
    declared = autopilot.get("scope")
    for i, key in enumerate(declared if isinstance(declared, list) else []):
        if recorded_string(key) and key not in unit_sources:
            units.append(key)
            unit_sources[key] = [record.source("autopilot.json", f"/scope/{i}")]
    for ledger in ("missions", "units"):
        table = autopilot.get(ledger)
        for key, value in (table.items() if isinstance(table, dict) else []):
            pointer = f"/{ledger}/{pointer_key(key)}"
            if key not in unit_sources:
                units.append(key)
                unit_sources[key] = []
            if ledger == "missions" and key not in unit_mission:
                if isinstance(value, dict) and recorded_string(value.get("id")):
                    unit_mission[key] = (value["id"], record.source("autopilot.json", pointer + "/id"))
                elif recorded_string(value):
                    unit_mission[key] = (value, record.source("autopilot.json", pointer))
            if not unit_sources[key]:
                unit_sources[key] = [record.source("autopilot.json", pointer)]
    in_scope = set(scope)

    def parent(mid):
        value = by_id[mid]["value"] if mid in by_id else {}
        up = value.get("parentMission")
        # A deferred ticket's Mission records where it came from instead.
        if not recorded_string(up) and isinstance(value.get("deferredFrom"), dict):
            up = value["deferredFrom"].get("fromMission")
        return up if recorded_string(up) and up in in_scope and up != mid else None

    def member(mid):
        source = by_id.get(mid)
        value = source["value"] if source else {}
        entry = {"id": mid, "parent": parent(mid), "sources": []}
        for field in ("stage", "title"):
            entry[field] = value[field] if recorded_string(value.get(field)) else None
            if entry[field] is not None:
                entry["sources"].append(record.source(source["path"], f"/{field}"))
        return entry

    owner = {}
    for unit in units:
        mid = unit_mission.get(unit, (None,))[0]
        if mid in in_scope:
            owner.setdefault(mid, unit)
    children = {}
    for mid in scope:
        if parent(mid):
            children.setdefault(parent(mid), []).append(mid)
    placed = {}
    for mid in scope:
        chain, seen, cursor = [], set(), mid
        while cursor is not None and cursor not in seen:
            seen.add(cursor)
            chain.append(cursor)
            if cursor in owner:
                break
            cursor = parent(cursor)
        top = chain[-1]
        placed[mid] = (("unit", owner[top]) if top in owner else
                       ("tree", top) if children.get(top) else ("standalone", None))
    groups = []

    def group(kind, unit, root_id, members, total_known=True, note=None, sources=()):
        entries = [member(mid) for mid in sorted(
            members, key=lambda mid: (mid != root_id, mid))]
        total = len(entries) if total_known else None
        stages_known = all(entry["stage"] is not None for entry in entries)
        groups.append({
            "kind": kind, "unit": unit, "root": root_id,
            "rootTitle": member(root_id)["title"] if root_id in in_scope else None,
            "missions": entries, "total": total,
            "done": sum(entry["stage"] == "done" for entry in entries)
            if total is not None and stages_known else None,
            "note": note, "sources": list(sources)})

    for unit in units:
        mid, source = unit_mission.get(unit, (None, None))
        members = [m for m in scope if placed[m] == ("unit", unit)]
        if mid is None:
            note = f"No Mission binding recorded for unit {unit}"
        elif mid not in in_scope:
            note = f"Mission {mid} is not among the repository's Mission directories"
        elif owner.get(mid) != unit:
            note = f"Mission {mid} is recorded for unit {owner[mid]} as well; counted there"
        else:
            note = None
        group("unit", unit, mid, members, total_known=note is None, note=note,
              sources=[*unit_sources[unit], *([source] if source else [])])
    for top in sorted({key for kind, key in placed.values() if kind == "tree"}):
        group("tree", None, top, [m for m in scope if placed[m] == ("tree", top)])
    standalone = [m for m in scope if placed[m] == ("standalone", None)]
    if standalone:
        group("standalone", None, None, standalone)
    return {"groups": groups, "units": units}


def collect(root, mission):
    run_mode = mission is None
    # S458 FIX ROUND 1, C-1 — ONE CLOCK FOR THE WHOLE REPORTING PATH.
    # `LCARS_WAIT_NOW` is what the cron tick sets, and it set `LCARS_NOW` too, so
    # that path was always consistent. But the due-flag's own instruction to the
    # agent is "run `lcars standup --run`, then publish and record it" — and a
    # hand-run `standup.sh --run` under `LCARS_NOW` alone wrote `collectedAt` on
    # the WALL clock. Publish that and `standup-clock.last_published` reads a
    # future timestamp, so the required-cadence branch of the due-flag goes
    # PERMANENTLY SILENT (measured silent at +30m, +2h and +20h against a control
    # that fires). That branch is the one that fires when the queue is EMPTY —
    # exactly when the relay is working and the cadence is all that is left
    # watching. Same class as the `publish.py:stamp()` defect the capstone rig
    # found, one step down.
    clock = os.environ.get("LCARS_WAIT_NOW") or os.environ.get("LCARS_NOW")
    if clock:
        try:
            if re.fullmatch(r"\d+(?:\.\d+)?", clock):
                now = float(clock)
            else:
                when = datetime.fromisoformat(clock.replace("Z", "+00:00"))
                if when.tzinfo is None:
                    # Naive is REFUSED, matching `standup-clock.timestamp()`.
                    # Two modules disagreeing about what a bad clock means is
                    # exactly how this class of fault bites (C-2).
                    raise ValueError("reporting timestamps must include a timezone")
                now = when.timestamp()
        except (ValueError, OverflowError, OSError) as fault:
            raise ValueError(f"collection clock {clock!r} is not a usable time: {fault}") from fault
    else:
        now = datetime.now(timezone.utc).timestamp()
    if not math.isfinite(now) or now < 0:
        raise ValueError("collection clock must be finite non-negative Unix seconds")
    record = Record(root)
    mdir = root / "missions" / mission if not run_mode else None
    state_path = f"missions/{mission}/state.json"
    state = record.source(state_path)["value"] if not run_mode else {}
    prd_path = f"missions/{mission}/prd.md"
    goal = {"text": None, "sources": [], "links": []}
    if not run_mode and (root / prd_path).is_file():
        source = record.source(prd_path, kind="text")
        goal.update(text=source["value"], sources=[source])
    if run_mode and (root / "autopilot.json").is_file():
        run = record.source("autopilot.json")["value"]
        order = run.get("workOrder")
        fields = order.get("fields") if isinstance(order, dict) else None
        slice_text = fields.get("slice") if isinstance(fields, dict) else None
        if recorded_string(slice_text):
            source = record.source("autopilot.json", "/workOrder/fields/slice")
            goal.update(text=source["value"], sources=[source])
    if not recorded_string(goal["text"]):
        goal.update(text=GOAL_NOT_RECORDED, unavailable=True)
    for i, attachment in enumerate(state.get("attachments", [])):
        if not isinstance(attachment, str):
            raise ValueError(f"{state_path}: attachment must be a path string")
        # File-time attachments are mission-relative copies, not arbitrary URLs.
        target = mdir / attachment
        if not target.resolve().is_relative_to(mdir.resolve()):
            raise ValueError(f"{state_path}: attachment escapes the Mission")
        goal["links"].append({
            "label": attachment, "href": target.resolve().as_uri(),
            "sources": [record.source(state_path, f"/attachments/{i}")],
        })
    states = []
    run_scope = sorted(path.name for path in (root / "missions").glob("*")
                       if path.is_dir()) if run_mode else []
    state_files = ([root / "missions" / name / "state.json" for name in run_scope]
                   if run_mode else sorted((root / "missions").glob("*/state.json")))
    for path in state_files:
        source = record.source(path.relative_to(root).as_posix())
        value = source["value"]
        if run_mode or path.parent.name == mission or value.get("parentMission") == mission:
            for field in ("awaitingHuman", "prdPending"):
                if field in value and type(value[field]) is not bool:
                    raise ValueError(f"{source['path']}: {field} must be a boolean")
            states.append(source)
    shipped = [s for s in states if s["value"].get("stage") == "done"]
    stages_complete = all(recorded_string(s["value"].get("stage")) for s in states)
    if run_mode:
        stages_complete = stages_complete and bool(states) and len(states) == len(run_scope)
    bug_types_complete = stages_complete and all(
        recorded_string(s["value"].get("type")) for s in shipped)
    merged_sources = list(states)
    merged_tickets = set()
    merge_records_complete = stages_complete
    flow, work, stages, gates, suites, decisions, answers, questions = (
        [], [], [], [], [], [], [], [])
    selected_events = []
    selected_events_source = None
    question_sources = []
    feed, assets = [], {}
    looked_missions = []
    # ⚠ S481 FIX ROUND 1 (D2) — EACH ENTRY CARRIES ITS OWN PROVENANCE, because
    # one of them has no done-line file to cite. `rightNow.lookedAt` used to
    # source EVERY entry from `missions/<mid>/live-check/done-line.json`,
    # including the entries the branch below creates PRECISELY BECAUSE that file
    # is absent — so the one state this session made reachable (a recorded
    # verdict with no record on disk, the shape both capstone runs died in) blew
    # the whole page up with `FileNotFoundError` and rc=1 on `--run` and
    # `--mission` alike. Nothing rendered and the banner was unreachable. A
    # surface may decline to show a fact; it may never decline to render the
    # page (S478's own ruling). The source for that row is the run record, which
    # is the only producer of the verdict it reads.
    looked_sources = []

    def mission_questions(state_path, pending_path, pending):
        entries = [record.field(pending_path, f"/questions/{i}")
                   for i, _ in enumerate(pending.get("questions") or [])]
        mission_state = record.source(state_path)["value"]
        if not entries and mission_state.get("pendingQuestion"):
            entries.append(record.field(state_path, "/pendingQuestion"))
        return entries

    def moment(entry, source, kind, evidence=()):
        payload = entry if isinstance(entry, dict) else {}
        stamp = payload.get("ts")
        if stamp is not None and (type(stamp) not in (int, float) or not math.isfinite(stamp)):
            raise ValueError(f"{source['path']}: feed ts must be finite Unix seconds")
        pictures = []
        for picture in payload.get("pictures", []):
            path = picture["path"]
            original = root / Path(source["path"]).parent / path
            if (not isinstance(path, str) or Path(path).is_absolute()
                    or not original.resolve().is_relative_to(
                        (root / Path(source["path"]).parent).resolve())):
                raise ValueError(f"{source['path']}: picture escapes the Mission")
            suffix = original.suffix.lower()
            if suffix not in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"):
                raise ValueError(f"{source['path']}: unsupported picture format")
            for dimension in ("width", "height"):
                if type(picture.get(dimension)) is not int or picture[dimension] <= 0:
                    raise ValueError(f"{source['path']}: picture {dimension} must be positive")
            for field in ("alt", "caption"):
                if not recorded_string(picture.get(field)):
                    raise ValueError(f"{source['path']}: picture {field} is required")
            role = picture.get("role", "new")
            if role not in ("before", "after", "new"):
                raise ValueError(f"{source['path']}: invalid picture role")
            try:
                digest = hashlib.sha256(original.read_bytes()).hexdigest()
            except OSError as error:
                pictures.append({**picture, "src": None, "role": role,
                                 "unavailable": f"image unavailable, not recorded: {error.strerror}"})
                continue
            target = f"img/{digest}{suffix}"
            assets[target] = original.relative_to(root).as_posix()
            pictures.append({**picture, "src": target, "role": role})
        roles = [picture["role"] for picture in pictures]
        if ("before" in roles or "after" in roles) and roles != ["before", "after"]:
            raise ValueError(f"{source['path']}: before/after requires one ordered pair")
        feed.append({"record": {
            "kind": kind,
            "ts": datetime.fromtimestamp(stamp, timezone.utc).isoformat()
            if stamp is not None else None,
            "title": payload.get("title"),
            "detail": payload.get("detail", json.dumps(entry, ensure_ascii=True)),
            "pictures": pictures,
        }, "sources": [source, *evidence]})

    def evidence_moment(original, source, mission_dir, title, detail, path,
                        width=None, height=None):
        # ⚠ S478 — THERE IS EXACTLY ONE DEGRADE PATH AND EVERY REFUSAL GOES
        # DOWN IT. This used to `raise ValueError` on an out-of-scope path, two
        # lines under a branch that already knew how to say "evidence not
        # recorded" and carry on. So ONE unshowable picture destroyed the
        # captain's ENTIRE report - row 62's "the report does not reach him"
        # class, the thing this row exists to end - and he learned of it as a
        # stack-free one-line exit from `lcars standup`. A renderer may decline
        # to show a file; it may never decline to render the page. The reason
        # is composed HERE and rendered WITH the card (a record nobody renders
        # is bookkeeping), and it names WHICH file as well as why.
        unshowable = None
        if original is None:
            unshowable = ""
        else:
            try:
                resolved = original.resolve()
                # The Mission directory first, because that is the common case
                # and the cheaper statement; the run root because the
                # orchestrator's own captures live there BY INSTRUCTION.
                inside = (resolved.is_relative_to(mission_dir.resolve())
                          or resolved.is_relative_to(root.resolve()))
            except OSError as fault:
                unshowable = (f": {UNRESOLVABLE_EVIDENCE} — recorded path: "
                              f"{path} ({fault.strerror})")
            else:
                if not inside:
                    unshowable = (f": {OUTSIDE_THE_RUN_ROOT} — recorded path: "
                                  f"{path}")
        if unshowable is not None:
            feed.append({"record": {"kind": "screen_changed", "ts": None,
                                   "title": title,
                                   "detail": detail + " — evidence not recorded" + unshowable,
                                   "pictures": []}, "sources": [source]})
            return
        mime = mimetypes.guess_type(original.name)[0]
        pictures = []
        modified = None
        if mime and mime.startswith("image/"):
            picture = {"path": path, "src": None, "role": "new",
                       "alt": title, "caption": detail,
                       **({"width": width, "height": height}
                          if type(width) is int and width > 0
                          and type(height) is int and height > 0 else {})}
            try:
                digest = hashlib.sha256(original.read_bytes()).hexdigest()
                modified = original.stat().st_mtime
            except OSError:
                picture["unavailable"] = "image unavailable, not recorded"
            else:
                target = f"img/{digest}{original.suffix.lower()}"
                assets[target] = original.resolve().relative_to(root.resolve()).as_posix()
                picture["src"] = target
            pictures.append(picture)
        else:
            detail += f" — Local path (will not open remotely): {path}"
        entry = {"kind": "screen_changed", "ts": None, "title": title,
                 "detail": detail, "pictures": pictures}
        if modified is not None:
            entry["evidenceModifiedAt"] = modified
        feed.append({"record": entry, "sources": [source]})

    for source in states:
        mid = Path(source["path"]).parent.name
        prefix = f"missions/{mid}"
        for i, attachment in enumerate(source["value"].get("attachments", [])):
            if not isinstance(attachment, str) or Path(attachment).is_absolute():
                raise ValueError(f"{source['path']}: attachment must be a Mission-relative path")
            evidence_moment(
                root / prefix / attachment,
                record.source(source["path"], f"/attachments/{i}"),
                root / prefix, f"Mission {mid} attachment", attachment, attachment)
        # ===============================================================
        # S471 — THE REPORT SAYS WHAT WAS LOOKED AT.
        # ===============================================================
        # S464 records a verdict per done-line clause, the screenshots that back
        # it at the declared viewports, the action sequence that was driven and
        # the channel each finding was routed down. Until this session, the only
        # way the captain saw ANY of it was to run a verb — the fourth clause of
        # his own sentence ("validating and taking pictures AND INCLUDING THAT IN
        # THE REPORTS") left undone, and row 62's outbox shape for the third time.
        #
        # ⚠ PICTURES IN THE REPORT MEANS PICTURES, NOT PATHS. Row 62's capstone
        # produced eleven real product screenshots and he still had to be handed
        # them by hand. This page CAN carry an image — it already base64-embeds
        # the feed's pictures under a 4 MiB budget — so every clause screenshot
        # goes into the feed as an IMAGE, captioned with the clause it proves,
        # the viewport it was taken at and the dimensions it MEASURED. The chat
        # card cannot carry an image and says so in those words rather than
        # degrading silently into a list of filenames.
        done_line_path = f"{prefix}/live-check/done-line.json"
        if (root / done_line_path).is_file():
            done = record.source(done_line_path)["value"]
            if not isinstance(done, dict) or not isinstance(done.get("clauses"), list):
                raise ValueError(f"{done_line_path}: expected a per-clause record")
            looked_missions.append(looked_at(record, root, mid, prefix,
                                             done_line_path, done, evidence_moment))
            looked_sources.append(record.source(done_line_path))
        elif (root / "autopilot.json").is_file():
            # ==========================================================
            # S481 — A RECORDED VERDICT WITH NO RECORD BEHIND IT SAYS SO
            # ==========================================================
            # ⚠ THIS IS THE HALF THAT USED TO BE IMPOSSIBLE. `live-check done`
            # refused to write a verdict the done-line gate had not satisfied,
            # and `policy` refused a merge while that verdict was empty — so a
            # chunk with no per-clause record could never reach this page with
            # a verdict at all, and the card was ABSENT, which read as "no look
            # is on record". With both refusals removed the state is reachable,
            # and absence would now read as silence about a merge.
            #
            # SO THE ROW IS RENDERED, WITH NOTHING INVENTED. Every figure is
            # zero because nothing was recorded, and the banner says NOBODY
            # CHECKED THIS CHUNK in the same words `ech.sh` uses at the gate and
            # at the merge call. The verdict itself is read off the run record,
            # which is the only producer of it.
            checks = (record.source("autopilot.json")["value"].get("liveChecks")
                      or {})
            recorded = (checks.get(mid) or {}).get("verdict") \
                if isinstance(checks, dict) and isinstance(checks.get(mid), dict) \
                else None
            if recorded:
                looked_missions.append({
                    "mission": mid, "verdict": recorded,
                    "verifiedAt": (checks.get(mid) or {}).get("at"),
                    "clausesJudged": 0, "clausesTotal": 0, "actionsDriven": 0,
                    "screenshotsRecorded": 0, "screenshotsCited": 0,
                    "screenshotsUnavailable": 0, "picturesOwed": False,
                    "viewportsSource": "not recorded", "viewportsDeclared": [],
                    "clauses": [], "nobodyChecked": True,
                })
                # THE RUN RECORD, NOT THE FILE THAT IS NOT THERE.
                looked_sources.append(
                    record.source("autopilot.json", f"/liveChecks/{mid}/verdict"))
        checks_path = f"{prefix}/live-check/checks.json"
        if (root / checks_path).is_file():
            checks = record.source(checks_path)["value"]
            if not isinstance(checks, list):
                raise ValueError(f"{checks_path}: expected target/control rows")
            for i, check in enumerate(checks):
                for role in ("target", "control"):
                    result = check.get(role, {})
                    path = result.get("evidence")
                    original = Path(path) if recorded_string(path) else None
                    if original is not None and not original.is_absolute():
                        original = root / Path(checks_path).parent / original
                    evidence_moment(
                        original, record.source(checks_path, f"/{i}/{role}"),
                        root / prefix,
                        f"Live check {check.get('id', 'not recorded')} — {role}",
                        f"{role}: {result.get('verdict') or 'not recorded'} — "
                        f"{result.get('observation') or 'not recorded'}", path)
        events_path = f"{prefix}/events.jsonl"
        events = []
        events_source = None
        if (root / events_path).is_file():
            events_source = record.source(events_path, kind="jsonl")
            events = events_source["value"]
            merged_sources.append(events_source)
        if mid == mission:
            selected_events = events
            selected_events_source = events_source
        for i, event in enumerate(events):
            kind = event.get("type")
            if kind == "merged":
                kind = "bug_fixed" if source["value"].get("type") == "bug" else "shipped"
            if kind in ("shipped", "screen_changed", "bug_fixed", "decided_alone"):
                moment(event, record.source(events_path, f"/{i}", "jsonl"), kind, [source])
        is_shipped = source["value"].get("stage") == "done"
        has_merge = any(e.get("type") == "merged" for e in events)
        if is_shipped and (not has_merge or any(
                not recorded_string(e.get("type")) or
                (e.get("type") == "ticket_green" and not recorded_string(e.get("ticket")))
                for e in events)):
            merge_records_complete = False
        # A green ticket in a shipped Mission has reached the merged branch.
        if is_shipped and has_merge:
            merged_tickets.update((mid, e["ticket"]) for e in events
                                  if e.get("type") == "ticket_green"
                                  and recorded_string(e.get("ticket")))
        if run_mode and source["value"].get("awaitingHuman") is True:
            pending_path = f"{prefix}/pending.json"
            pending = record.source(pending_path)["value"] if (root / pending_path).is_file() else {}
            entries = mission_questions(source["path"], pending_path, pending)
            questions.extend(entries)
            question_sources.extend(
                evidence for question in entries for evidence in question["sources"])
        if mid != mission:
            continue
        for i, event in enumerate(events):
            if event.get("type") in ("stage_start", "stage_done"):
                stages.append({"record": event, "sources": [
                    record.source(events_path, f"/{i}", "jsonl")]})
        plan_path = f"{prefix}/approved-plan.json"
        if not (root / plan_path).is_file():
            plan_path = f"{prefix}/plan.json"
        plan = record.source(plan_path)["value"] if (root / plan_path).is_file() else []
        if not isinstance(plan, list):
            raise ValueError(f"{plan_path}: expected the recorded plan array")
        plans = {t["id"]: (i, t) for i, t in enumerate(plan)}
        work = [{"record": t, "sources": [record.source(plan_path, f"/{i}")]}
                for i, t in enumerate(plan)]
        waves_path = f"{prefix}/waves.json"
        waves = record.source(waves_path)["value"] if (root / waves_path).is_file() else []
        lifecycle = {
            "ticket_attempt": "in-flight", "ticket_start": "in-flight",
            "ticket_green": "green", "ticket_flagged": "flagged",
            "ticket_gate_bounce": "retrying", "ticket_replay_failed": "blocked",
            "ticket_replay_conflict": "blocked",
        }
        typed_events = events_source is not None and all(recorded_string(e.get("type")) for e in events)
        lifecycle_complete = typed_events and all(
            recorded_string(e.get("ticket")) for e in events if e.get("type") in lifecycle)
        attempts_complete = typed_events and all(
            recorded_string(e.get("ticket")) for e in events if e.get("type") == "ticket_attempt")
        seen = set()
        for wi, wave in enumerate(waves):
            for ti, ticket in enumerate(wave["tickets"]):
                tid = ticket["id"]
                if tid in seen:
                    raise ValueError(f"{waves_path}: duplicate ticket {tid}")
                seen.add(tid)
                base = f"/{wi}/tickets/{ti}"
                node = {
                    "id": record.field(waves_path, base + "/id"),
                    "wave": record.field(waves_path, f"/{wi}/wave")
                    if "wave" in wave else fact(None, []),
                }
                if "issue" in ticket:
                    node["issue"] = record.field(waves_path, base + "/issue")
                if tid in plans:
                    pi, planned = plans[tid]
                    for field in ("title", "dependencies"):
                        if field in planned:
                            node[field] = record.field(plan_path, f"/{pi}/{field}")
                ticket_events = [(i, e) for i, e in enumerate(events)
                                 if e.get("ticket") == tid]
                attempts = [(i, e) for i, e in ticket_events
                            if e.get("type") == "ticket_attempt" and e.get("phase") == "tdd"]
                sessions_complete = attempts_complete and all(
                    recorded_string(e.get("phase")) for _, e in ticket_events
                    if e.get("type") == "ticket_attempt")
                node["workerSessions"] = fact(
                    len(attempts) if sessions_complete else None,
                    [events_source] if sessions_complete else [])
                relevant = [(i, e) for i, e in ticket_events
                            if recorded_string(e.get("type")) and e["type"] in lifecycle]
                node["state"] = fact(
                    (lifecycle[relevant[-1][1]["type"]] if relevant else "pending")
                    if lifecycle_complete else None,
                    [events_source] if lifecycle_complete else [],
                )
                result_path = f"{prefix}/tickets/{tid}/result.json"
                if (root / result_path).is_file():
                    node["result"] = {"record": record.source(result_path)["value"],
                                      "sources": [record.source(result_path)]}
                gate_path = f"{prefix}/tickets/{tid}/flip-flop.json"
                if (root / gate_path).is_file():
                    gates.append({"ticket": tid, "record": record.source(gate_path)["value"],
                                  "sources": [record.source(gate_path)]})
                flow.append(node)
        suite_path = f"{prefix}/xo/tests.json"
        if (root / suite_path).is_file():
            suite = record.source(suite_path)["value"]
            if suite.get("ran") is True:
                row = {"sources": [record.source(suite_path, "/ran")]}
                for field in ("command", "outcome", "durationSeconds", "timeoutSeconds"):
                    if field in suite and suite[field] is not None:
                        row[field] = record.field(suite_path, f"/{field}")
                suites.append(row)
        for filename, key, destination in (
            ("decisions.json", "decisions", decisions),
            ("answers.json", "answers", answers),
        ):
            path = f"{prefix}/{filename}"
            if (root / path).is_file():
                ledger = record.source(path)["value"]
                entries = ledger.get(key, [])
                if filename == "answers.json" and "answers" not in ledger and "answer" in ledger:
                    destination.append({"record": ledger, "sources": [record.source(path)]})
                for i, entry in enumerate(entries):
                    destination.append({"record": entry, "sources": [
                        record.source(path, f"/{key}/{i}")]})
                    if key == "decisions":
                        moment(entry, record.source(path, f"/{key}/{i}"), "decided_alone")
        pending_path = f"{prefix}/pending.json"
        pending = record.source(pending_path)["value"] if (root / pending_path).is_file() else {}
        if state.get("awaitingHuman") is True:
            questions.extend(mission_questions(state_path, pending_path, pending))
            if all(q["value"] is not None for q in questions):
                question_sources = [s for q in questions for s in q["sources"]]
        elif state.get("awaitingHuman") is False:
            question_sources = [record.source(state_path, "/awaitingHuman")]
        elif pending.get("questions") == [] and not state.get("pendingQuestion"):
            question_sources = [record.source(pending_path, "/questions")]
    if (root / "decisions.jsonl").is_file():
        entries = record.source("decisions.jsonl", kind="jsonl")["value"]
        for index, entry in enumerate(entries):
            if (isinstance(entry, dict)
                    and entry.get("what") in (
                        "ech-recovery", "ech-recovery-result", "ech-escalation")
                    and (run_mode or entry.get("mission") in (None, mission))):
                decisions.append({
                    "record": entry, "sources": [
                        record.source("decisions.jsonl", f"/{index}", kind="jsonl")]})
    figures = {
        "missionsShipped": {
            "label": "Missions shipped (recorded done)", **fact(
                len(shipped) if stages_complete else None, states if stages_complete else []),
        },
        "bugsFixed": {
            "label": "Bugs fixed (recorded done)",
            **fact(sum(s["value"].get("type") == "bug" for s in shipped)
                   if bug_types_complete else None, states if bug_types_complete else []),
        },
        "ticketsMerged": {
            "label": "Tickets merged", **fact(len(merged_tickets), merged_sources),
        },
    }
    if not merge_records_complete:
        del figures["ticketsMerged"]
    if state.get("created") is not None and selected_events:
        start = datetime.fromisoformat(state["created"].replace("Z", "+00:00")).timestamp()
        stamps = [(i, e["ts"]) for i, e in enumerate(selected_events)
                  if isinstance(e.get("ts"), (int, float))]
        if stamps and len(stamps) == len(selected_events):
            i, end = max(stamps, key=lambda pair: pair[1])
            if end >= start:
                figures["recordedElapsedSeconds"] = {
                    "label": "Recorded elapsed seconds (not a live clock)",
                    **fact(end - start, [record.source(state_path, "/created"),
                                        record.source(f"missions/{mission}/events.jsonl",
                                                      f"/{i}/ts", "jsonl")]),
                }
    right_now = {
        "stage": record.field(state_path, "/stage") if "stage" in state else fact(None, []),
        "openQuestions": {"label": "Open questions", **fact(
            len(questions) if question_sources else None, question_sources)},
    }
    autopilot = {}
    if run_mode:
        right_now["scope"] = {
            "label": "Scope (all repository Mission directories)", **fact(run_scope, states)}
        if (root / "autopilot.json").is_file():
            autopilot = record.source("autopilot.json")["value"]
            if "questions" in autopilot:
                ledger = autopilot["questions"]
                if not isinstance(ledger, dict):
                    raise ValueError("autopilot.json: expected the questions object")
                for qid, question in ledger.items():
                    if not isinstance(question, dict):
                        raise ValueError("autopilot.json: expected a question object")
                    if "answer" in question or question.get("answeredAt") is not None:
                        continue
                    pointer = qid.replace("~", "~0").replace("/", "~1")
                    lines = question.get("what")
                    first_line = (lines.splitlines()[0] if lines.splitlines() else "") \
                        if isinstance(lines, str) else None
                    questions.append(fact(
                        {"id": question.get("id", qid), "firstLine": first_line},
                        [record.source("autopilot.json", f"/questions/{pointer}")]))
                right_now["openQuestions"] = {
                    "label": "Open questions", **fact(
                        len(questions), [
                            record.source("autopilot.json", "/questions"), *question_sources])}
            start = autopilot.get("startedAt")
            if (type(start) in (int, float) and math.isfinite(start) and 0 <= start <= now
                    and (root / "decisions.jsonl").is_file()):
                source = record.source("decisions.jsonl", kind="jsonl")
                entries = source["value"]
                typed = all(isinstance(entry, dict) and recorded_string(entry.get("what"))
                            for entry in entries)
                landings = [entry for entry in entries
                            if isinstance(entry, dict) and entry.get("what") == "merged"]
                complete = typed and all(
                    entry.get("via") == "approve.sh"
                    and recorded_string(entry.get("mission"))
                    and type(entry.get("ts")) in (int, float)
                    and math.isfinite(entry["ts"]) and 0 <= entry["ts"] <= now
                    for entry in landings)
                if complete:
                    # Folded bug Missions are Done, but only the parent's landing is a chunk.
                    chunks = {entry["mission"] for entry in landings
                              if entry["ts"] >= start and entry["mission"] in run_scope}
                    figures["chunksMerged"] = {
                        "label": "Chunks merged (scoped recorded landings since run start)",
                        **fact(len(chunks), [
                            record.source("autopilot.json", "/startedAt"), source])}
    # S450: the ONE place that decides a merge gate needs the captain -
    # read, never re-derived (see PROGRESS_BEAT above). A mission sitting
    # at `verify` under the work order's `merge_policy: wait` sets no
    # awaitingHuman/prdPending flag of its own (nothing in `lcars-ech`
    # writes one for this case), so without this the loop below falls
    # through to "waitingOn: ECH" for exactly the mission the chat beat's
    # NEEDS YOU card already told the captain was his - the fault this
    # round measured end to end.
    merge_gate_mids = set(verify_gate_missions(
        autopilot, {"missions": {Path(s["path"]).parent.name: s["value"] for s in states}})) \
        if run_mode else set()
    waits = []
    for source in states:
        value = source["value"]
        if value.get("stage") == "done":
            continue
        mid = Path(source["path"]).parent.name
        decision = value.get("awaitingHuman") is True or value.get("prdPending") is True
        merge_gate = mid in merge_gate_mids
        if not decision and not merge_gate and value.get("stage") != "verify":
            continue
        started = value.get("humanWaitStartedAt")
        # A parked pre-PRD Mission starts waiting in its creation write.
        if started is None and value.get("prdPending") is True and recorded_string(value.get("created")):
            try:
                created = datetime.fromisoformat(value["created"].replace("Z", "+00:00"))
                if created.tzinfo is not None:
                    started = created.timestamp()
            except (ValueError, OverflowError, OSError):
                started = None
        known = type(started) in (int, float) and 0 <= started <= now and math.isfinite(started)
        elapsed = now - started if known else None
        status = ("unknown" if not known else
                  "overdue" if elapsed >= HUMAN_WAIT_THRESHOLD_SECONDS else "normal")
        # Who acts is what the state records: an explicit human gate
        # (awaitingHuman / prdPending) is the captain's; so, S450, is a
        # verify-stage landing the work order's merge_policy marks `wait` -
        # that is a MERGE the captain must approve, not the ECH's landing
        # verb. Only a bare Verify landing under any OTHER merge policy
        # stays the ECH's own job.
        gate = ("awaitingHuman" if value.get("awaitingHuman") is True else
                "prdPending" if value.get("prdPending") is True else "stage")
        waits.append({
            "mission": mid, "owner": "ECH / captain",
            **({"waitingOn": "captain" if (decision or merge_gate) else "ECH",
                "waitingOnEvidence": record.source(source["path"], f"/{gate}")
                                     if (decision or not merge_gate) else
                                     record.source("autopilot.json", "/workOrder/merge_policy")}
               if run_mode else {}),
            "reason": "decision" if decision else "landing",
            "startedAt": started, "elapsedSeconds": elapsed,
            "thresholdSeconds": HUMAN_WAIT_THRESHOLD_SECONDS, "status": status,
            "requiredAction": ("DELEGATE_OR_ESCALATE" if status == "overdue" else
                               "RECORD_START_OR_ESCALATE" if status == "unknown" else "none"),
        })
    right_now["humanWaits"] = {
        "label": "Waiting on ECH / captain (seconds at collection)",
        **fact({"measuredMissions": len(states), "waitingMissions": len(waits),
                **({"captainMissions": sum(w["waitingOn"] == "captain" for w in waits),
                    "echMissions": sum(w["waitingOn"] == "ECH" for w in waits)}
                   if run_mode else {}),
                "missions": waits}, states),
    }
    if run_mode:
        # S458 — ONE VOICE. These are the chat beat's OWN NEEDS YOU entries,
        # carried onto the page verbatim: the same kind, the same headline, the
        # same recommendation, the same command to run. Not a second rendering
        # of the same gates in this module's vocabulary — the identical strings,
        # from the identical function (`progress-beat.py:needs_you_items`), so
        # the two surfaces cannot disagree about what needs the captain or about
        # how it is phrased to him. He tweaks the wording once, in one place,
        # and both surfaces change together.
        #
        # ABSENT, NOT EMPTY, when it cannot be computed: an empty list on this
        # page is the claim "nothing needs you", and this page is not allowed to
        # make a claim it did not measure.
        # `live` is not passed: the beat's snapshot records it, but nothing in
        # `needs_you_items` reads it, and a guessed live-set here would be this
        # module deriving a fact of its own again.
        items = needs_you(root, autopilot)
        if items is not None:
            right_now["needsYou"] = {
                "label": "Needs the captain (the chat beat's own NEEDS YOU items)",
                **fact({"items": len(items),
                        "entries": [{"kind": item.get("kind"),
                                     "mission": item.get("mission"),
                                     "headline": item.get("headline"),
                                     "recommendation": item.get("rec"),
                                     "run": item.get("run")} for item in items]},
                       [record.source("autopilot.json", "/startedAt")] + states),
            }
    if looked_missions:
        # S471 — ABSENT, NOT EMPTY, when nothing has been looked at. An empty
        # block on this page would read as "nothing was found", which is a claim;
        # absence reads as "no look is on record", which is the truth. The
        # S481 — and a chunk that DID reach its gate with nobody looking is NOT
        # absent: it gets a row with the NOBODY CHECKED banner, because a merge
        # nothing refused is exactly the case this page must not be silent about.
        right_now["lookedAt"] = {
            "label": "What was looked at, against the running product",
            **fact({"chunks": len(looked_missions),
                    "clausesJudged": sum(m["clausesJudged"] for m in looked_missions),
                    "clausesTotal": sum(m["clausesTotal"] for m in looked_missions),
                    "actionsDriven": sum(m["actionsDriven"] for m in looked_missions),
                    "screenshotsRecorded": sum(m["screenshotsRecorded"]
                                               for m in looked_missions),
                    "missions": looked_missions},
                   list(looked_sources)),
        }
    observed = orchestrator_observations(record, root)
    if observed:
        # ⚠ S476 FIX ROUND 1 (D1) — PICTURES IN THE REPORT MEANS PICTURES, NOT
        # PATHS, AND ON THIS PAGE IT MEANT NEITHER. Measured on the real
        # rendered page: `<img>` tags in the observation card = 0, occurrences
        # of the filename = 0, `href=` in the card = []. The path survived into
        # `standup.json` and was dropped on the way into the HTML, so the
        # picture was NOT REACHABLE FROM THAT PAGE BY ANY MEANS — he could not
        # click it, see it, or learn the file's name. `ech.sh report` embedded
        # it correctly, which is the contrast: one surface had the picture and
        # the one he reads had a sentence. So every re-measured picture is
        # copied beside the page here, exactly as a chunk's is, and carries the
        # `img/<sha>` target the renderer embeds or links.
        for entry in observed:
            for shot in entry["screenshots"]:
                if shot.get("unavailable") or not shot["path"]:
                    continue
                original = Path(shot["path"])
                suffix = original.suffix.lower()
                try:
                    digest = hashlib.sha256(original.read_bytes()).hexdigest()
                    inside = original.resolve().relative_to(root.resolve()).as_posix()
                except OSError as fault:
                    shot["pictureUnavailable"] = (
                        f"not copied beside this page: {fault}")
                    continue
                except ValueError:
                    # Outside the run root (a symlink or an absolute path to a
                    # real file elsewhere) is NOT a hole — it resolves to the
                    # target's real path and was measured there. It simply
                    # cannot be copied beside the page, so it is NAMED, the way
                    # S458 ruled a shot that cannot be carried must be.
                    # ⚠ S476 FIX ROUND 2 (D1 RESIDUAL) — A PICTURE OUTSIDE THE
                    # RUN ROOT IS STILL CARRIED. § 6.0.1's own example is
                    # `"path": "/abs/path/board.png"`, so an ECH that captures
                    # to a scratch dir, `/tmp` or the repo working tree followed
                    # the doc exactly and got a path on the one surface he
                    # reads while `ech.sh report` embedded it fine. The file was
                    # just read above to digest it, so it can be copied; the
                    # asset source is simply recorded ABSOLUTE and
                    # `shutil.copyfile` resolves it the same way. Only a file
                    # that cannot be read at all is named instead of shown, and
                    # the reason is RENDERED (round 1 computed it and no surface
                    # ever read it, which is bookkeeping nobody renders).
                    inside = original.resolve().as_posix()
                shot["src"] = f"img/{digest}{suffix}"
                shot["file"] = original.name
                assets[shot["src"]] = inside
        # S476 — ABSENT, NOT EMPTY (S471's rule, same reason).
        right_now["observedByOrchestrator"] = {
            "label": "What the ORCHESTRATOR itself looked at, between the chunk gates",
            **fact({"count": len(observed),
                    "actionsDriven": sum(o["actionsDriven"] for o in observed),
                    # ⚠ THE HEADLINE COUNTS WHAT RE-MEASURED, NOT WHAT WAS
                    # CLAIMED. Pre-cure this was `len(o["screenshots"])`, which
                    # is how a file that has never existed became "1 picture(s)
                    # measured" and `"screenshotsRecorded": 1` in standup.json.
                    "screenshotsRecorded": sum(o["picturesMeasured"] for o in observed),
                    "picturesClaimed": sum(len(o["screenshots"]) for o in observed),
                    "observations": observed},
                   [record.source(OBSERVATIONS_PATH)]),
        }
    if state.get("awaitingHuman") is True and not question_sources:
        right_now["questionStatus"] = {
            "label": "Question status", **fact("waiting, details not recorded",
                                             [record.source(state_path, "/awaitingHuman")])}
    if not run_mode and (root / f"missions/{mission}/waves.json").is_file():
        activity_sources = [selected_events_source] if lifecycle_complete else []
        session_sources = [selected_events_source] if attempts_complete and all(
            n["workerSessions"]["value"] is not None for n in flow) else []
        right_now.update({
            "inFlight": {"label": "Tickets in flight (last recorded activity)", **fact(
                sum(n["state"]["value"] == "in-flight" for n in flow)
                if activity_sources else None, activity_sources)},
            "pastTwoAttempts": {"label": "Tickets past two worker sessions", **fact(
                sum(n["workerSessions"]["value"] > 2 for n in flow)
                if session_sources else None, session_sources)},
        })
    config = record.source("config.json")["value"] if (root / "config.json").is_file() else {}
    if "lcarsVersion" in config:
        right_now["harnessVersion"] = {
            "label": "Harness version", **record.field("config.json", "/lcarsVersion")}
    previous = None
    report_scope, index_key = snapshot_identity(root, mission)
    index = read_object(root / "standups/latest-by-scope.json")
    candidates = [index.get("latest", {}),
                  {"scope": report_scope, "snapshot": index.get("snapshots", {}).get(index_key)}]
    for saved in candidates:
        name = saved.get("snapshot")
        if saved.get("scope") != report_scope or not name:
            continue
        if not isinstance(name, str) or not re.fullmatch(r"\d{8}T\d{6}(?:\.\d{6})?Z", name):
            raise ValueError("invalid standup snapshot in latest-by-scope.json")
        candidate = root / "standups" / name
        if candidate.is_symlink():
            raise ValueError("indexed standup snapshot must not be a symlink")
        document = candidate / "standup.json"
        if not document.is_file() or not (candidate / "index.html").is_file():
            continue
        prior = load(document)
        if prior["mission"] != mission:
            continue
        previous = document.relative_to(root).as_posix()
        for key, figure in figures.items():
            if key not in prior["figures"]:
                continue
            old = prior["figures"][key]["value"]
            if (figure["value"] is None or old is None or not figure["sources"]
                    or not prior["figures"][key].get("sources")):
                continue
            if type(old) not in (int, float) or not math.isfinite(old):
                raise ValueError(f"{previous}: invalid stored figure {key}")
            delta = figure["value"] - old
            figure["delta"] = {
                "value": delta, "display": f"{delta:+g}", "previousValue": old,
                "sources": [*figure["sources"],
                            record.source(previous, f"/figures/{key}/value")],
            }
        break
    def feed_time(item):
        entry = item["record"]
        if entry["ts"] is not None:
            return datetime.fromisoformat(entry["ts"]).timestamp()
        return entry.get("evidenceModifiedAt", 0)

    feed.sort(key=feed_time, reverse=True)
    return {
        "schemaVersion": 1, "mission": mission,
        "identity": fact(report_scope, [record.source("autopilot.json", "/startedAt")])
                    if run_mode and report_scope != "unscoped" else
                    fact("Repository run", states) if run_mode else
                    fact(mission, [record.source(state_path)]),
        **({"runStartedAt": record.field("autopilot.json", "/startedAt")}
           if run_mode and report_scope != "unscoped" else {}),
        **({"missionTitle": record.field(state_path, "/title")}
           if not run_mode and recorded_string(state.get("title")) else {}),
        "collectedAt": datetime.fromtimestamp(now, timezone.utc).isoformat(),
        "scope": run_scope if run_mode else
                 [s["value"].get("id", Path(s["path"]).parent.name) for s in states],
        "goal": goal, "figures": figures,
        "rightNow": right_now, "flow": flow, "work": work, "stages": stages, "gates": gates,
        "suites": suites, "decisions": decisions, "answers": answers,
        "questions": questions,
        "previous": previous,
        **({"reportNumber": prior.get("reportNumber", 1) + 1 if previous else 1}
           if run_mode else {}),
        "previousStandup": fact(
            f"../{Path(previous).parent.name}/index.html",
            [record.source(previous, "/mission")]) if previous else fact(None, []),
        "feed": feed, "assets": assets,
        **({"breakdown": work_breakdown(record, root, run_scope, states)} if run_mode else {}),
    }


def render(document, output):
    doc = load(document)
    template = (HERE / "template.html").read_text()
    template = re.sub(r"<title>.*?</title>",
                      "<title>LCARS | Ship's log — $page_title</title>", template, flags=re.DOTALL)
    pattern = r"<!-- template:(\w+) -->(.*?)<!-- /template:\1 -->"
    fragments = {name: Template(body.strip())
                 for name, body in re.findall(pattern, template, re.DOTALL)}

    def text(value):
        if isinstance(value, dict):
            return fragment("fields", fields="".join(
                fragment("field", label=field_label(key), value=field_value(child, key))
                for key, child in value.items())) if value else fragment("empty")
        if isinstance(value, list):
            if value and all(not isinstance(child, (dict, list))
                             and len(str(child)) <= INLINE_SCALAR_MAX_CHARS for child in value):
                return ", ".join(text(child) for child in value)
            return fragment("fields", fields="".join(
                fragment("field", label=("Recorded entry" if doc["mission"] is None else f"Item {i}"),
                         value=text(child))
                for i, child in enumerate(value, 1))) if value else fragment("empty")
        if isinstance(value, bool):
            return "Yes" if value else "No"
        if isinstance(value, str):
            if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)", value):
                try:
                    return timestamp(datetime.fromisoformat(value.replace("Z", "+00:00")))
                except ValueError:
                    pass
            try:
                decoded = json.loads(value)
            except (ValueError, TypeError):
                pass
            else:
                if not isinstance(decoded, str):
                    return text(decoded)
        return "not recorded" if value is None else escape(str(value))

    def fragment(name, **values):
        return fragments[name].substitute(values)

    def field_label(key):
        if doc["mission"] is None and key.endswith("Seconds"):
            key = key[:-7] + "Time"
        if re.fullmatch(r"[a-z][a-zA-Z0-9_-]*", key):
            key = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", key).replace("_", " ").replace("-", " ")
            key = key[0].upper() + key[1:].lower()
        return escape(key)

    def timestamp(value):
        return value.astimezone(timezone.utc).strftime("%d %b %Y · %H:%M:%S UTC")

    def field_value(value, key):
        if doc["mission"] is None and key.endswith("Seconds"):
            return duration(value)
        if key in ("ts", "timestamp", "created", "updated") or key.endswith(("At", "Timestamp")):
            if type(value) in (int, float):
                try:
                    return timestamp(datetime.fromtimestamp(value, timezone.utc))
                except (ValueError, OverflowError, OSError):
                    pass
        return text(value)

    def duration(value):
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            return text(None)
        seconds = int(value)
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        readable = (f"{hours}h {minutes}m" if hours else
                    f"{minutes}m {seconds}s" if minutes else f"{seconds}s")
        return '<span data-duration>' + readable + '</span>'

    def goal_text(value):
        if not isinstance(value, str):
            return text(value)
        value = re.sub(r"(?m)^[ \t]*(?:`{3,}|~{3,}).*$", "", value)
        value = re.sub(r"(?m)^[ \t]*(?:[-*_][ \t]*){3,}$", "", value)
        value = re.sub(r"(?m)^[ \t]*(?:(?:#{1,6}|[-+*>]|\d+[.)])[ \t]+)+", "", value)
        value = re.sub(r"(?m)[ \t]+#+[ \t]*$", "", value)
        value = re.sub(r"!?\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", value)
        value = re.sub(r"(\*\*|~~|`|\*)(.+?)\1", r"\2", value)
        value = re.sub(r"(?<!\w)(__|_)(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", value)
        return text(value)

    def label(key):
        return fragments.get("label_" + key, Template("Recorded reading")).substitute()

    def reading_key(key):
        return text(key) if "label_" + key in fragments else "recordedReading"

    def rows(items, columns):
        return "".join(fragment("row", cells="".join(
            fragment("cell", value=field_value(item[key]["value"] if key in item else None, key))
            for key in columns)) for item in items)

    def records(items):
        return "".join(fragment("record", value=text(
            item["record"] if isinstance(item["record"], (dict, list))
            else {"value": item["record"]}))
                       for item in items)

    def record_rows(items, columns):
        rendered = []
        for item in items:
            if not isinstance(item["record"], dict):
                rendered.append(fragment("row", cells=fragment(
                    "cell", value=text({"value": item["record"]})) + "".join(
                        fragment("cell", value=text(None)) for _ in columns[1:])))
                continue
            extra = {key: value for key, value in item["record"].items() if key not in columns}
            rendered.append(fragment("row", cells="".join(
                fragment("cell", value=field_value(item["record"].get(key), key)
                         + (text(extra) if extra and key == columns[-1] else ""))
                for key in columns)))
        return "".join(rendered)

    # `section` and `plural` used to live inside the run-scope branch below. They
    # are hoisted here because the looked-at card is rendered in BOTH scopes now
    # (see `looked_at_card_html`), and a helper that only exists in one scope is
    # exactly how that card came to be composed on the per-Mission page and
    # dropped before it reached the HTML.
    def section(title, body, anchor=None):
        return ('<h2' + (f' id="{anchor}"' if anchor else '') + '><span class="k">' + title +
                '</span><span class="b"></span><span class="n"></span></h2>' + body)

    def plural(count, word):
        return f"{count} {word}{'' if count == 1 else 's'}"

    # =====================================================================
    # WHICH PICTURES THE PAGE CAN EMBED - DECIDED BEFORE ANYTHING IS WRITTEN.
    # =====================================================================
    # This pass used to run AFTER the cards were composed, which meant the
    # looked-at card could only claim "the pictures themselves are below" and
    # had no way to know that 24 of 30 of them were not. It runs first now, so
    # every surface on the page is written against the same decision.
    kinds = {"shipped": "ship", "screen_changed": "screen",
             "bug_fixed": "bug", "decided_alone": "call"}
    feed = doc.get("feed", [])

    def feed_chunk(item):
        """Which Mission a feed item belongs to, read off its own sources."""
        for source in item.get("sources", []):
            parts = Path(str(source.get("path", ""))).parts
            if len(parts) >= 2 and parts[0] == "missions":
                return parts[1]
        return ""

    # ⚠ FEED ORDER IS NOT BUDGET ORDER. Strict newest-first feed order gave the
    # LAST chunk every inline slot and chunks 1-4 none at all: measured on a
    # five-chunk, thirty-screenshot board, 6 embedded and 24 omitted, all six
    # belonging to m-c4. "The last chunk gets all of them" is the worst possible
    # distribution of a scarce budget on a run whose whole point is five chunks,
    # so the budget is now offered ROUND ROBIN across the chunks - each chunk's
    # newest picture, then each chunk's next - while the DISPLAY order below is
    # left exactly as it was. Chunks are taken in the order they appear in the
    # feed, so this is still fully deterministic: the same record renders the
    # same bytes.
    by_chunk, chunk_order = {}, []
    for index, item in enumerate(feed):
        key = feed_chunk(item)
        if key not in by_chunk:
            by_chunk[key] = []
            chunk_order.append(key)
        by_chunk[key].append(index)
    budget_order = []
    for round_index in range(max((len(v) for v in by_chunk.values()), default=0)):
        for key in chunk_order:
            if round_index < len(by_chunk[key]):
                budget_order.append(by_chunk[key][round_index])

    embedded_pictures = {}
    linked_pictures = {}
    used = 0
    omissions = {}
    budget_full = False
    for position in budget_order:
        item = feed[position]
        candidates = []
        pictures = item["record"].get("pictures", [])
        pair = [p.get("role") for p in pictures] == ["before", "after"]
        for picture in pictures:
            if picture.get("unavailable") or not picture.get("src"):
                omissions[id(picture)] = (picture.get("unavailable")
                                          or "image unavailable, not recorded")
                continue
            asset = document.parent / picture["src"]
            if not asset.resolve().is_relative_to(document.parent.resolve()):
                raise ValueError("stored picture escapes the standup")
            try:
                data = asset.read_bytes()
            except OSError:
                omissions[id(picture)] = "image unavailable, not recorded"
                continue
            mime = picture_mime(data)
            if mime is None:
                omissions[id(picture)] = "image unavailable, not recorded: invalid or unsupported image"
                continue
            prefix = f"data:{mime};base64,"
            size = len(prefix) + 4 * ((len(data) + 2) // 3)
            candidates.append((picture, data, prefix, size))
        if pair and any(id(picture) in omissions for picture in pictures):
            omissions.update((id(picture), "image unavailable, not recorded (pair incomplete)")
                             for picture in pictures)
            continue
        groups = [candidates] if pair else [[candidate] for candidate in candidates]
        for group in groups:
            cost = sum(candidate[3] for candidate in group)
            if group and (budget_full or used + cost > IMAGE_BUDGET_BYTES):
                budget_full = True
                # ⚠ OMITTED FROM THE INLINE BYTES IS NOT OMITTED FROM THE PAGE.
                # Every recorded picture is ALSO copied to `img/<sha>.<ext>`
                # beside this page - 15 MB of them on the five-chunk board - and
                # until now `index.html` referenced that directory ZERO times
                # while rendering the omitted shots as their original paths:
                # dead text, with a byte-identical copy sitting unlinked next to
                # it. The captain's rule is "pictures in the report means
                # PICTURES, NOT PATHS", and the test he applies is "if I can
                # look at it". So a shot the inline budget cannot carry is shown
                # FROM THE CO-LOCATED COPY instead, and the omission notice says
                # both things: that it is not inline, and where it is.
                for candidate in group:
                    omissions[id(candidate[0])] = "embedded-image budget"
                    linked_pictures[id(candidate[0])] = candidate[0]["src"]
                continue
            carried = {id(picture): prefix + base64.b64encode(data).decode()
                       for picture, data, prefix, _ in group}
            used += cost
            embedded_pictures.update(carried)
    unavailable = sum(reason.startswith("image unavailable")
                      for reason in omissions.values())
    # ⚠ A PICTURE EXCLUDED BEFORE THE FEED IS STILL A PICTURE NOT SHOWN. A clause
    # screenshot that resolves outside its Mission is named on the card and then
    # `continue`d before it ever becomes a feed picture, so it reached neither
    # `embedded_pictures` nor `omissions` and the notice read "0 omitted" on a
    # page that showed 4 of 5 recorded shots. It is counted here, from the
    # record, so the notice's own arithmetic adds up.
    carried_out = sum(
        1 for entry in (doc["rightNow"].get("lookedAt") or {}).get("value", {}).get("missions", [])
        for clause in entry.get("clauses", [])
        for shot in clause.get("screenshots", [])
        if shot.get("unavailable"))
    omitted_total = len(omissions) + carried_out
    # ⚠ THE COUNTS AND THEIR WORDING ARE A CONTRACT. `standup.test.py`,
    # `standup-run.test.py` and `standup-publish.test.py` assert
    # "N embedded; M omitted" and "embedded-image budget" as literal substrings -
    # S464 learned one file over that rewording a receipt breaks a suite that
    # asserts it verbatim. So nothing here is reworded; what the page could not
    # say before is APPENDED.
    image_notice = (f"<p>Pictures: {len(embedded_pictures)} embedded; {omitted_total} omitted "
                    f"({unavailable + carried_out} unavailable, not recorded; "
                    f"{omitted_total - unavailable - carried_out} beyond the 4 MiB "
                    "embedded-image budget). "
                    "Newest available pictures first; recorded pairs stay together. "
                    f"Of the omitted, {len(linked_pictures)} are still shown on this "
                    "page from the byte-identical copy stored beside it (img/), so "
                    "every recorded picture here can be looked at. Inline budget "
                    "offered round robin across the chunks, newest first within each "
                    "chunk; display order is unchanged.</p>")

    # How each chunk's clause screenshots actually came out, so the card can say
    # so instead of promising "the pictures themselves are below".
    looked_shots = {}
    for item in feed:
        if not any(str(source.get("pointer", "")).startswith("/clauses/")
                   for source in item.get("sources", [])):
            continue
        tally = looked_shots.setdefault(
            feed_chunk(item), {"embedded": 0, "linked": 0, "absent": 0})
        for picture in item["record"].get("pictures", []):
            tally["embedded" if id(picture) in embedded_pictures else
                  "linked" if id(picture) in linked_pictures else "absent"] += 1

    # =====================================================================
    # S471 - WHAT WAS LOOKED AT, IN THE SAME VOICE AS THE CHAT CARD.
    # =====================================================================
    # S458's ruling (E-1) applies verbatim: carrying the facts onto the page and
    # letting them fall through the GENERIC reading renderer would print them as
    # "Recorded reading: Chunks 1 - Clauses judged 3 - ...", and the words the
    # captain asked for would appear nowhere. So it gets its own card, in the
    # beat's shape - clause, verdict, what was driven, where the finding went,
    # and the shots with the dimensions they MEASURED.
    #
    # ⚠ AND IT IS BUILT IN ONE PLACE FOR BOTH SCOPES. The first version of this
    # card was written INSIDE the run-scope branch while `lookedAt` was added to
    # BOTH generic reading-renderer exclusion lists, which DO run in Mission
    # scope - so `standup.py --mission <m>` composed the whole thing, published
    # `rightNow.lookedAt` into `standup.json`, embedded the clause pictures in
    # the feed, and then rendered the words "What was looked at" ZERO times. That
    # is this row's own named class: a signal COMPOSED and not DELIVERED. At HEAD
    # a new `rightNow` key would at least have fallen through to "Recorded
    # reading: ..."; excluding it from the fallback while emitting it in one
    # scope only put NOTHING in its place. One builder, rendered in both.
    def looked_at_card_html():
        looked_item = doc["rightNow"].get("lookedAt")
        if looked_item is None:
            return ""
        missions_html = ""
        for entry in looked_item["value"]["missions"]:
            clauses_html = ""
            for clause in entry["clauses"]:
                shots = "".join(fragment(
                    "looked_at_shot", viewport=text(shot["viewport"]),
                    measured=text(shot["measured"]),
                    observation=text(shot.get("unavailable") or shot["observation"]))
                    for shot in clause["screenshots"])
                drove = (plural(clause["actionsDriven"], "action") + " driven"
                         + ("; " + text("; ".join(clause["steps"]))
                            if clause["steps"] else ""))
                routed = ""
                if "routedDown" in clause:
                    filed = clause.get("routedMission")
                    routed = fragment("looked_at_routing", value=text(
                        f"{clause['routedDown']} — "
                        + (f"filed as {filed}" if clause.get("routedFiling") == "filed"
                           and filed else
                           "FILING REFUSED, nothing is on disk"
                           if clause.get("routedFiling") == "refused" else
                           "NO FILED MISSION IS ON DISK FOR IT")))
                clauses_html += fragment(
                    "looked_at_clause", id=text(clause["id"]),
                    verdict=text(clause["verdict"]),
                    shown=text(clause["verdict"]),
                    text=text(clause["text"]), drove=drove, routing=routed,
                    shots=(fragment("looked_at_shots", shots=shots) if shots
                           else "<p>no screenshot recorded against this clause</p>"))
            tally = looked_shots.get(entry["mission"], {})
            carried = sum(1 for clause in entry["clauses"]
                          for shot in clause["screenshots"] if shot.get("unavailable"))
            unseen = tally.get("absent", 0) + carried
            where = (f"{tally.get('embedded', 0)} embedded in the log below, "
                     f"{tally.get('linked', 0)} shown from the copy beside this page"
                     + (f", {unseen} not shown" if unseen else ""))
            missions_html += fragment(
                "looked_at_mission", mission=text(entry["mission"]),
                summary=text(
                    f"verdict {entry['verdict']}"
                    f" — {entry['clausesJudged']} of "
                    f"{entry['clausesTotal']} clauses judged, "
                    f"{entry['actionsDriven']} action(s) driven, "
                    f"{entry['screenshotsRecorded']} screenshot(s) recorded "
                    f"({where})"),
                source=text(entry["viewportsSource"]),
                viewports=text(", ".join(entry["viewportsDeclared"])
                               or "none declared"),
                # S481 — AND THE BANNER THAT REPLACED THE OBLIGATION'S. The
                # captain reads this page cold and a chunk nobody opened is now
                # a reachable state, so it is said in the same words `ech.sh`
                # uses at the gate and at the merge call — on an alarm line,
                # above the clause list, where the obligation's used to be.
                obligation=(fragment("looked_at_obligation",
                                     value=text(NOBODY_CHECKED_SHOWN))
                            if entry.get("nobodyChecked") else ""),
                clauses=clauses_html)
        value = looked_item["value"]
        # ⚠ THE HEADLINE TELLS THE TRUTH ABOUT THE PICTURES. It used to end "the
        # pictures themselves are below" on a page where 24 of 30 of them were
        # not below at all, and the card never named the omission its own feed
        # notice did. The counts come from the budget pass above, so the card and
        # the log cannot disagree about what the captain can actually look at.
        inline = sum(t["embedded"] for t in looked_shots.values())
        beside = sum(t["linked"] for t in looked_shots.values())
        missing = sum(t["absent"] for t in looked_shots.values()) + sum(
            1 for entry in value["missions"] for clause in entry["clauses"]
            for shot in clause["screenshots"] if shot.get("unavailable"))
        pictures = (f" — {inline} of them embedded in the log below"
                    + (f", {beside} shown from the byte-identical copy stored "
                       "beside this page because the 4 MiB inline budget could "
                       "not carry them" if beside else "")
                    + (f", {missing} not shown at all" if missing else ""))
        return fragment(
            "looked_at_card", chunks=str(value["chunks"]),
            headline=text(
                f"{value['clausesJudged']} of {value['clausesTotal']} done-line "
                f"clauses judged across {value['chunks']} chunk(s); "
                f"{value['actionsDriven']} action(s) driven and "
                f"{value['screenshotsRecorded']} screenshot(s) recorded"
                + pictures),
            missions=missions_html)

    # =====================================================================
    # S476 — WHAT THE ORCHESTRATOR ITSELF LOOKED AT, IN ITS OWN CARD.
    # =====================================================================
    # ONE BUILDER, RENDERED IN BOTH SCOPES — S471's own measured defect was a
    # card composed inside the run-scope branch while its key was excluded from
    # the generic reading renderer that DOES run in Mission scope, so the
    # Mission page composed the whole thing and rendered the words zero times.
    # The observation is RUN-WIDE, so both scopes render the same card from the
    # same builder.
    def observed_card_html():
        item = doc["rightNow"].get("observedByOrchestrator")
        if item is None:
            return ""
        value = item["value"]
        rows = ""
        # ⚠ S476 FIX ROUND 1 (D1/D2) — THE PICTURE IS ON THE PAGE, AND IT TAKES
        # WHAT THE CHUNKS LEFT. `used` above is the chunk feed's spend against
        # the SAME 4 MiB; this detector is served last on purpose. D2's measured
        # shape on `ech.sh report` was the reverse — the ungated detector was
        # served first and DEMOTED A CHUNK'S GATING SCREENSHOT from a picture to
        # a path. The gating evidence wins the budget; the detector takes the
        # remainder, and what the remainder cannot carry is still REACHABLE as a
        # link to the copy sitting beside this page.
        spent = [used]
        def observed_picture(shot, alt):
            if not shot.get("src"):
                # ⚠ S476 FIX ROUND 2 — THE REASON IS RENDERED. Round 1 computed
                # `pictureUnavailable` and no surface read it, so the captain
                # saw an unexplained "Local path (will not open remotely)".
                return ("<span>not shown here: "
                        + text(shot.get("pictureUnavailable")
                               or "no copy of this picture was placed beside this page")
                        + " &mdash; " + text(shot["path"]) + "</span>")
            asset = document.parent / shot["src"]
            try:
                data = asset.read_bytes()
            except OSError:
                return "<span>image unavailable, not recorded</span>"
            mime = picture_mime(data)
            if mime is None:
                return ("<span>image unavailable, not recorded: invalid or "
                        "unsupported image</span>")
            prefix = f"data:{mime};base64,"
            cost = len(prefix) + 4 * ((len(data) + 2) // 3)
            if spent[0] + cost > IMAGE_BUDGET_BYTES:
                return fragment("observed_shot_link", src=text(shot["src"]), alt=alt)
            spent[0] += cost
            # ⚠ THE TAG IS BUILT HERE, NOT IN THE TEMPLATE, FOR ONE REASON:
            # `standup.test.py`'s `eager-pictures` mutation control requires
            # `loading="lazy"` to appear EXACTLY ONCE in `template.html` so it
            # can mutate it, and a second copy silently disarms that control.
            # The attribute is still on the tag.
            return ('<img loading="lazy" src="'
                    + prefix + base64.b64encode(data).decode()
                    + '" alt="' + alt + '">')
        for entry in value["observations"]:
            shots = ""
            for shot in entry["screenshots"]:
                if shot.get("unavailable"):
                    shots += fragment(
                        "observed_shot_dropped",
                        viewport=text(shot["viewport"]),
                        unavailable=text(shot["unavailable"]))
                    continue
                alt = f"{entry['id']} {shot.get('file') or shot['path']}"
                shots += fragment(
                    "observed_shot", viewport=text(shot["viewport"]),
                    measured=text(shot["measured"]),
                    observation=text(shot["observation"]),
                    file=text(shot.get("file") or shot["path"]),
                    picture=observed_picture(shot, text(alt)))
            steps = "".join(fragment(
                "observed_step", step=text(step["step"]), action=text(step["action"]),
                expect=text(step["expect"]), observed=text(step["observed"]))
                for step in entry["steps"])
            rows += fragment(
                "observed_row", id=text(entry["id"]), opened=text(entry["opened"]),
                # ⚠ S476 FIX ROUND 2 (F2) — AND IT IS LABELLED, THE WAY
                # `ech.sh report` has always labelled it. Round 1 published
                # `<small>recorded teatime, probably</small>` and
                # `<small>recorded 01 Jan 2099 · 00:00:00 UTC</small>` as plain
                # fact on the surface HE RECEIVES, while the report beside it
                # said the record only STAMPS it and no reader can re-measure
                # it. Two surfaces disagreeing about how much a figure is worth
                # is how the weaker one gets believed. Same wording, both pages.
                at=text("observed by the %s — the record stamps it %s, which is "
                        "the one figure no reader can re-measure"
                        % (entry["by"], entry["at"])),
                # ⚠ H7, AND THE FRAME CARRIES IT BESIDE EVERY SINGLE ROW. A note
                # reading "all 7 done-line clauses of M0 PASS; merge is safe" is
                # rendered verbatim and cannot move a verdict — but a cold reader
                # reads the sentence. Refereeing prose would be Number One. So
                # the frame contradicts it, here, next to the words.
                # ⚠ S476 FIX ROUND 2 (F4) — THE FRAME IS NOT A FAILURE. Round 1
                # rendered the NOT_A_VERDICT frame under the heading "RE-MEASURED
                # AND DID NOT STAND UP" on rows whose `problems` array is empty,
                # which brands an intact row as a failed one AND drains that
                # label of meaning for the rows that genuinely did fail
                # re-measurement. Two different statements, two headings.
                note=(fragment("observed_frame", value=text(entry["notAVerdict"]))
                      + (fragment("observed_note", value=text(entry["note"]))
                         if recorded_string(entry.get("note")) else "")
                      + ("".join(fragment("observed_problems", value=text(problem))
                                 for problem in entry.get("problems") or []))),
                drove=(plural(entry["actionsDriven"], "action") + " driven, "
                       + plural(entry["picturesMeasured"], "picture")
                       + " re-measured on this page"
                       + (f" ({len(entry['screenshots'])} claimed by the record)"
                          if len(entry["screenshots"]) != entry["picturesMeasured"]
                          else "")),
                steps=(fragment("observed_steps", steps=steps) if steps else ""),
                shots=(fragment("looked_at_shots", shots=shots) if shots
                       else "<p>no picture recorded against this observation</p>"))
        return fragment(
            "observed_card", count=str(value["count"]),
            headline=text(
                f"{value['count']} orchestrator observation(s) against the running "
                f"product; {value['actionsDriven']} action(s) driven and "
                f"{value['screenshotsRecorded']} picture(s) measured"),
            # ⚠ THE ONE SENTENCE THIS CARD MUST CARRY. It is the orchestrator's
            # OWN look, recorded between the chunk gates — it satisfies no
            # clause, no picture obligation and no merge, and a reader who took
            # it for a chunk verdict would be reading a pass that nobody gave.
            caution=text(
                "the ORCHESTRATOR's own look, recorded between the chunk gates. "
                "This is NOT a chunk done-line verdict: it satisfies no clause "
                "and no picture obligation, and nothing merges because of it. "
                "Every figure above was RE-MEASURED off the files on disk when "
                "this page was rendered, never taken on the record's word; a "
                "picture that no longer measures what the record claims is "
                "dropped and said so, and an observation left with no driven "
                "action and no measured picture is not shown at all. The "
                "recorded time is the only thing no reader can re-derive."),
            rows=rows)

    observed_card = observed_card_html()
    values_observed = observed_card and section(
        label("observedByOrchestrator"), observed_card, anchor="observed")

    looked_card = looked_at_card_html()
    # The per-Mission page renders the SAME card from the SAME builder. It is
    # substituted as a VALUE, never spliced into the template, because a clause's
    # own text may contain a `$` and `Template.substitute` does not recurse.
    values_looked_at = looked_card and section(
        label("lookedAt"), looked_card, anchor="looked-at")


    figures = []
    for key, item in doc["figures"].items():
        if doc["mission"] is None:
            figure_label = {"missionsShipped": "Missions shipped",
                            "bugsFixed": "Bugs fixed"}.get(key, label(key))
            delta_text = (" (delta " + text(item["delta"]["display"]) + ")"
                          if "delta" in item else "")
            figures.append(fragment(
                "run_figure", key=reading_key(key),
                line=figure_label + ": " + field_value(item["value"], key) + delta_text))
            continue
        delta = fragment("delta", key=reading_key(key), value=text(item["delta"]["display"])) \
            if "delta" in item else ""
        figures.append(fragment("figure", key=reading_key(key), label=label(key),
                                value=text(item["value"]), delta=delta))
    waves = {}
    for node in doc["flow"]:
        wave = str(node.get("wave", {}).get("value"))
        state = node.get("state", {}).get("value")
        status = {"green": "done", "in-flight": "now", "retrying": "now",
                  "flagged": "blocked", "blocked": "blocked"}.get(state, "idle")
        waves.setdefault(wave, []).append(fragment(
            "node", status=status, id=text(node["id"]["value"]), state=text(state)))
    values = {
        "heading": ("Mission " if doc["mission"] is not None else "") +
                   text(doc.get("identity", {"value": doc["mission"]})["value"]),
        "goal": GOAL_NOT_RECORDED if doc["goal"].get("unavailable") else goal_text(doc["goal"]["text"]),
        "figures": "".join(figures),
        "stage": text(doc["rightNow"]["stage"]["value"]),
        # `needsYou` is excluded here for the same reason it is excluded from the
        # run-mode list below: it has its OWN card (E-1), and rendering it twice
        # would put the beat's voice next to a generic paraphrase of itself.
        "right_now": "".join(fragment("reading", key=reading_key(key), label=label(key),
                                      value=text(item["value"]))
                             for key, item in doc["rightNow"].items()
                             if "label" in item
                             and key not in ("needsYou", "lookedAt",
                                             "observedByOrchestrator")),
        "links": "".join(
            "<p>Local path (will not open remotely): " + text(link["label"]) + "</p>"
            if str(link.get("href", "")).startswith("file:") else
            fragment("link", href=text(link["href"]), label=text(link["label"]))
            for link in doc["goal"]["links"]),
        "flow": rows(doc["flow"], ("id", "title", "wave", "state",
                                   "workerSessions", "dependencies")),
        "waves": "".join(fragment("wave", nodes="".join(nodes)) for nodes in waves.values()),
        "feed": "", "older": "", "previous": "",
        # Mission scope renders the looked-at card here; run scope rewrites
        # `<main>` entirely and puts the same card in `$run_now`.
        "looked_at": values_looked_at or "",
        # S476 renders the SAME run-wide card here; run scope rewrites `<main>`
        # and puts it in `$run_now` beside the chunk verdicts.
        "observed": values_observed or "",
        "suites": rows(doc["suites"], ("command", "outcome", "durationSeconds", "timeoutSeconds")),
        "questions": "".join(fragment("question", value=text(q["value"]))
                             for q in doc["questions"]),
        "work": record_rows(doc["work"], ("id", "title", "dependencies")),
        "stages": record_rows(doc["stages"], ("ts", "stage", "type", "detail")),
        "gates": record_rows(doc["gates"], ("ticketId", "verdict", "reason", "executed", "gate")),
    }
    values.update({key: records(doc[key])
                   for key in ("decisions", "answers")})
    values["page_title"] = values["heading"]
    if "missionTitle" in doc:
        values["mission_title"] = text(doc["missionTitle"]["value"])
        values["page_title"] += " — " + values["mission_title"]
        template = template.replace('<main class="col">',
                                    '<main class="col"><p>Mission title: $mission_title</p>')
    if doc["mission"] is None and "reportNumber" in doc:
        values["page_title"] += " · Report " + text(doc["reportNumber"])
    if doc["mission"] is None:
        def counted(value):
            return type(value) is int and value >= 0

        def meter(kind, done, total, noun, why_unknown):
            # A percentage only from two recorded counts; otherwise say unknown.
            if counted(done) and counted(total) and total > 0 and done <= total:
                pct = done * 100 // total
                return (f'<div class="meter" data-progress="{kind}" data-done="{done}" '
                        f'data-total="{total}" data-pct="{pct}"><i style="width:{pct}%"></i></div>'
                        f'<p class="meter-line">{done} of {total} {noun}done · '
                        f'{total - done} outstanding · {pct}%</p>')
            shown = lambda value: str(value) if counted(value) else "unknown"
            return (f'<div class="meter unknown" data-progress="{kind}" data-done="{shown(done)}" '
                    f'data-total="{shown(total)}" data-pct="unknown"></div>'
                    '<p class="meter-line">Progress unknown — ' + text(why_unknown) + '</p>')

        def topline():
            waits = doc["rightNow"].get("humanWaits", {}).get("value", {})
            rows = waits.get("missions", [])
            # Older snapshots carry no waitingOn; leave those on the captain, never hide them.
            mine = [row for row in rows if row.get("waitingOn", "captain") != "ECH"]
            ech = [row for row in rows if row.get("waitingOn") == "ECH"]
            waiting = len(mine)
            overdue = sum(row.get("status") == "overdue" for row in rows)
            unclocked = sum(row.get("status") == "unknown" for row in rows)
            questions = doc["rightNow"].get("openQuestions", {}).get("value")
            # States the record leaves ambiguous are named, never folded into all-clear.
            waiting_ids = {row.get("mission") for row in rows}
            flagged_done = sorted(
                Path(source["path"]).parent.name
                for source in doc["rightNow"].get("humanWaits", {}).get("sources", [])
                if isinstance(source.get("value"), dict) and source["value"].get("stage") == "done"
                and (source["value"].get("awaitingHuman") is True
                     or source["value"].get("prdPending") is True))
            no_stage = sorted(entry["id"] for g in doc.get("breakdown", {}).get("groups", [])
                              for entry in g["missions"]
                              if entry["stage"] is None and entry["id"] not in waiting_ids)
            unclear = []
            if flagged_done:
                unclear.append(plural(len(flagged_done), "Mission") +
                               " marked done but still flagged awaiting a human (" +
                               ", ".join(flagged_done) + ")")
            if no_stage:
                unclear.append(plural(len(no_stage), "Mission") +
                               " with no recorded stage, so whether it waits is unknown (" +
                               ", ".join(no_stage) + ")")
            if waiting or (counted(questions) and questions):
                needs = "yes"
                verdict = plural(waiting, "Mission") + " waiting on you" if waiting else \
                    "No Mission waiting on you"
                if counted(questions) and questions:
                    verdict += " · " + plural(questions, "open question")
            elif unclear:
                needs, verdict = "unknown", "Not confirmed clear — the record is unclear (below)"
            elif counted(questions):
                needs, verdict = "no", "Nothing is waiting on you."
            else:
                needs, verdict = "unknown", "No Mission waiting on you; open questions not recorded"
            detail = []
            if any(row.get("status") == "overdue" for row in mine):
                detail.append(f"{sum(row.get('status') == 'overdue' for row in mine)} overdue")
            if any(row.get("status") == "unknown" for row in mine):
                detail.append(f"{sum(row.get('status') == 'unknown' for row in mine)} "
                              "with no recorded start")
            ech_line = ""
            if ech:
                ech_detail = [f"{n} {label}" for n, label in (
                    (sum(row.get("status") == "overdue" for row in ech), "overdue"),
                    (sum(row.get("status") == "unknown" for row in ech), "with no recorded start"))
                    if n]
                ech_line = (f'<p class="verdict-ech" data-ech-waiting="{len(ech)}">' + text(
                    plural(len(ech), "landing") + " waiting on the ECH, not on you" +
                    (" · " + " · ".join(ech_detail) if ech_detail else "")) + '</p>')
            shipped = doc["figures"].get("missionsShipped", {}).get("value")
            scope = len(doc["scope"])
            work = meter("overall", shipped, scope or None, "Missions ",
                         "no Missions recorded" if not scope else
                         "a Mission's stage is not recorded")
            unstaged = sum(entry["stage"] is None for g in doc.get("breakdown", {}).get("groups", [])
                           for entry in g["missions"])
            problems = [plural(overdue, "overdue wait")] if overdue else []
            if unclocked:
                problems.append(plural(unclocked, "wait") + " with no recorded start")
            if unstaged:
                problems.append(plural(unstaged, "Mission") + " with no recorded stage")
            health = ("Attention — " + " · ".join(problems)) if problems else \
                "Steady — no overdue waits and every stage recorded"
            jumps = ([('waiting', 'Waiting list')] if rows else []) + \
                ([('breakdown', 'Work breakdown')] if doc.get("breakdown") else [])
            return (f'<section class="topline" data-topline data-waiting="{waiting}" '
                    f'data-ech-waiting="{len(ech)}" data-unclear="{len(flagged_done) + len(no_stage)}" '
                    f'data-needs="{needs}"><p class="verdict">' + text(verdict) + '</p>'
                    + ('<p class="verdict-detail">' + text(" · ".join(detail)) + '</p>' if detail else '')
                    + ('<p class="verdict-unclear">Unclear: ' + text(" · ".join(unclear)) + '</p>'
                       if unclear else '')
                    + ech_line
                    + '<ul class="tiles">'
                    '<li style="--c:var(--teal)"><span class="k">Work done vs outstanding</span>'
                    + work + '</li>'
                    '<li style="--c:var(--' + ('gold' if problems else 'blue') + ')">'
                    '<span class="k">Run health</span><p class="meter-line">' + text(health) +
                    '</p></li></ul>'
                    + ('<p class="jump">' + " · ".join(
                        f'<a href="#{anchor}">{label}</a>' for anchor, label in jumps) + '</p>'
                       if jumps else '')
                    + '</section>')

        def breakdown():
            groups = doc.get("breakdown", {}).get("groups", [])
            if not groups:
                return ""
            body = ""
            for g in groups:
                if g["kind"] == "unit":
                    key, title = g["unit"], g["rootTitle"] or g["root"]
                elif g["kind"] == "tree":
                    key, title = "Mission tree", g["rootTitle"] or g["root"]
                else:
                    key, title = "Standalone Missions", None
                tally = {}
                for entry in g["missions"]:
                    stage = entry["stage"] or "stage not recorded"
                    tally[stage] = tally.get(stage, 0) + 1
                chips = "".join(
                    '<span class="chip"' + (' style="--c:var(--teal)"' if stage == "done" else "")
                    + '>' + text(stage) + f' {count}</span>'
                    for stage, count in sorted(tally.items(), key=lambda kv: (kv[0] == "done", kv[0])))
                members = "".join(
                    '<li data-member="' + text(entry["id"]) + '"><code>' + text(entry["id"]) +
                    '</code> · ' + text(entry["stage"]) +
                    (' — ' + text(entry["title"]) if entry["title"] else '') + '</li>'
                    for entry in g["missions"])
                why = g["note"] or "a Mission's stage is not recorded"
                body += ('<section class="unit" data-group data-unit="' +
                         text(g["unit"] or "") + '"><h3><span class="unit-key">' + text(key) +
                         '</span>' + (' ' + text(title) if title else '') + '</h3>' +
                         meter("group", g["done"], g["total"], "", why) +
                         ('<p class="tally">' + chips + '</p>' if chips else '') +
                         ('<details><summary>' + plural(len(g["missions"]), "Mission") +
                          '</summary><ul class="members">' + members + '</ul></details>'
                          if members else '') +
                         '</section>')
            return section("Work breakdown", body, anchor="breakdown")

        def outline(value, depth=0):
            # Same human formatting as field rows (durations, Yes/No, timestamps), as
            # indented lines; ids used as keys are kept verbatim, not re-labelled.
            if not isinstance(value, (dict, list)):
                return ["  " * depth + text(value)]
            if not value:
                return ["  " * depth + "None recorded"]
            lines = []
            pairs = value.items() if isinstance(value, dict) else \
                ((None, entry) for entry in value)
            for key, item in pairs:
                label = ("-" if key is None else field_label(key)
                         if re.fullmatch(r"[a-z][a-zA-Z0-9]*", str(key)) else escape(str(key)))
                inline = not isinstance(item, (dict, list)) or not item or (
                    isinstance(item, list) and all(
                        not isinstance(c, (dict, list))
                        and len(str(c)) <= INLINE_SCALAR_MAX_CHARS for c in item))
                if inline:
                    try:
                        nested = isinstance(item, str) and isinstance(json.loads(item), (dict, list))
                    except (ValueError, TypeError):
                        nested = False
                    shown = ("None recorded" if isinstance(item, (dict, list)) and not item else
                             escape(item) if nested else
                             text(item) if key is None else field_value(item, key))
                    lines.append("  " * depth + label + (" " if key is None else ": ") + shown)
                else:
                    lines.append("  " * depth + label + ("" if key is None else ":"))
                    lines.extend(outline(item, depth + 1))
            return lines

        def decisions():
            kinds = {}
            for item in doc["decisions"]:
                entry = item["record"]
                kind = entry.get("what") if isinstance(entry, dict) else None
                kinds.setdefault(kind, []).append(entry)
            body = ""
            for kind, entries in kinds.items():
                rows = []
                for entry in sorted(entries, key=lambda e: -(e.get("ts") or 0)
                                    if isinstance(e, dict) and type(e.get("ts")) in (int, float) else 0):
                    head = entry if isinstance(entry, dict) else {}
                    line = " · ".join(part for part in (
                        field_value(head.get("ts"), "ts") if "ts" in head else "",
                        text(head.get("mission")) if recorded_string(head.get("mission")) else "",
                        text(head.get("why") or head.get("detail") or "reason not recorded"),
                    ) if part)
                    # The full record stays on the page, collapsed, in readable form.
                    rows.append('<li data-decision><details><summary>' + line + '</summary>'
                                '<pre class="raw">' + "\n".join(outline(entry)) +
                                '</pre></details></li>')
                body += ('<li class="decision-group"><details><summary>' +
                         text(kind or "kind not recorded") + ' — ' +
                         plural(len(entries), "recorded entry").replace("entrys", "entries") +
                         '</summary><ul>' + "".join(rows) + '</ul></details></li>')
            return body

        values["decisions"] = decisions()
        values["topline"] = topline()

        waiting = doc["rightNow"].get("humanWaits", {}).get("value", {}).get("missions", [])
        state_sources = doc["rightNow"].get("humanWaits", {}).get("sources", [])
        states_by_id = {Path(source["path"]).parent.name: source["value"]
                        for source in state_sources}
        active = [source for source in state_sources
                  if source["value"].get("stage") != "done"
                  and Path(source["path"]).parent.name not in {row["mission"] for row in waiting}]
        # Recorded titles, ids and readings are data: they reach the page only as
        # the value of $run_now, never as template text, so a "$7,315.00" in a
        # record is not read as a placeholder.
        run_now = ""
        # S458 FIX ROUND 1, E-1 — THE VOICE IS THE PRESENTATION TOO, NOT ONLY
        # THE STRINGS. Round 1 carried the chat beat's own NEEDS YOU items onto
        # the page and then let them fall through the GENERIC reading renderer:
        # the recorded label was never used (no `label_needsYou` fragment
        # existed), so the words "Needs the captain" appeared ZERO times in the
        # rendered page, and the items came out buried under "Waiting on a
        # human" as `Recorded reading: Items 1 · Entries · Recorded entry · Kind
        # MERGE · …`. One voice in the data and a different voice on the page is
        # not what the captain asked for — "he tweaks it once and gets it
        # everywhere" is about what he READS.
        #
        # So it gets the card the chat beat gives it, FIRST on the page, in the
        # beat's own shape: the ⚑ NEEDS YOU flag, the YOU headline with the same
        # count the beat's Tier 1 line uses, then one entry per item carrying its
        # kind, its headline, its REC and its RUN — the same five recorded
        # strings, laid out the same way.
        needs_you_item = doc["rightNow"].get("needsYou")
        if needs_you_item is not None:
            entries = needs_you_item["value"]["entries"]
            if entries:
                items = "".join(fragment(
                    "needs_you_item",
                    kind=text(entry.get("kind") or "kind not recorded"),
                    mission=text(entry.get("mission") or "run-wide"),
                    headline=text(entry.get("headline") or "not recorded"),
                    rec=(fragment("needs_you_rec", value=text(entry["recommendation"]))
                         if recorded_string(entry.get("recommendation")) else ""),
                    run=(fragment("needs_you_run", value=text(entry["run"]))
                         if recorded_string(entry.get("run")) else ""))
                    for entry in entries)
                count = len(entries)
                body = fragment("needs_you_card", count=str(count), items=items,
                                headline=f"{count} thing{'s' if count != 1 else ''} "
                                         "pending your answer")
            else:
                body = fragment("needs_you_none")
            run_now += section(label("needsYou"), body, anchor="needs-you")
        if looked_card:
            run_now += section(label("lookedAt"), looked_card, anchor="looked-at")
        if observed_card:
            run_now += section(label("observedByOrchestrator"), observed_card,
                               anchor="observed")
        if waiting:
            wait_rows = []
            for row in sorted(waiting, key=lambda row: (
                    row["elapsedSeconds"] is None,
                    -(row["elapsedSeconds"] or 0), row["mission"])):
                token = row["requiredAction"]
                action = {
                    "DELEGATE_OR_ESCALATE": "assign a seat or escalate to the captain; do not bypass approval",
                    "RECORD_START_OR_ESCALATE": "no start time recorded — establish it or escalate",
                    "none": "answer the decision" if row["reason"] == "decision" else "review and approve the landing",
                }.get(token, "action not recorded")
                wait_rows.append(fragment(
                    "wait_row", id=text(row["mission"]), token=text(token),
                    title=text(states_by_id.get(row["mission"], {}).get("title") or "Title not recorded"),
                    reason=text({"decision": "Awaiting a decision", "landing": "Awaiting a landing"}
                                .get(row["reason"], "Reason not recorded") +
                                {"captain": " — yours", "ECH": " — the ECH's, not yours"}
                                .get(row.get("waitingOn"), "")),
                    age=("age not recorded" if row["elapsedSeconds"] is None else
                         duration(row["elapsedSeconds"]) + " at collection"),
                    action=text(action)))
            run_now += section("Waiting on a human", fragment("wait_table", rows="".join(wait_rows)),
                               anchor="waiting")
        if active:
            run_now += section("In flight", "<ul>" + "".join(
                "<li>" + text(source["value"].get("title") or Path(source["path"]).parent.name) +
                ": " + text(source["value"].get("stage")) + "</li>" for source in active) + "</ul>")
        run_now += '<ul class="stand">' + "".join(
            fragment("run_reading", key=reading_key(key), label=label(key), value=text(item["value"]))
            for key, item in doc["rightNow"].items()
            if "label" in item
            and key not in ("humanWaits", "needsYou", "lookedAt",
                            "observedByOrchestrator", "scope")) + "</ul>"
        run_now += fragment("scope", count=text(len(doc["scope"])),
                            ids="".join("<li>" + text(mid) + "</li>" for mid in doc["scope"]))
        # S452 noise fix: "Captain, no Missions recorded for this watch."
        # used to be written into every report's HTML unconditionally, with
        # only a CSS `:has()` rule hiding it next to a non-empty scope list.
        # A real browser applies that rule correctly (this is what
        # test_theme_empty_watch_reports_absence_to_the_captain already
        # proves), but the capstone rig measured the raw markup, where the
        # sentence sits directly beneath a list of five in-flight Missions -
        # anything that reads this report as text rather than rendering it
        # (a markdown export, a stripped-CSS view) would show both. Emitting
        # it only when the scope truly is empty makes the markup correct by
        # construction, not just correct once a browser's CSS runs.
        if not doc["scope"]:
            run_now += fragment("scope_empty")
        run_now += breakdown()
        values["run_now"] = run_now
        run_context = ("<p>Run started: " + field_value(doc["runStartedAt"]["value"], "startedAt") +
                       "</p>" if "runStartedAt" in doc else "")
        if "reportNumber" in doc:
            run_context += ("<p>Report " + text(doc["reportNumber"]) + " collected: " +
                            text(doc["collectedAt"]) + "</p>" +
                            ("<p>First report of this run</p>" if not doc["previous"] else ""))
        run_content = "$topline" + run_context + section(
            "The goal", '<div class="brief"><pre>$goal</pre></div><ul>$links</ul>') + section(
            "Shipped so far", '<ul class="stand">$figures</ul>') + "$run_now"
        original_main = re.search(r'<main class="col">(.*?)</main>', template, re.DOTALL)[1]
        for part in re.split(r"(?=<h2)", original_main):
            match = re.search(r'\$(flow|work|stages|gates|suites|decisions|answers|questions|feed)\b', part)
            if match and doc.get(match[1]):
                run_content += part.replace("$older", "").replace("$previous", "")
        run_content += '<p><a href="standup.json">Data and provenance</a></p>$older$previous'
        template = re.sub(r'<main class="col">.*?</main>',
                          '<main class="col">' + run_content + '</main>', template, flags=re.DOTALL)
        rail = re.search(r'  <div class="rail".*?<div class="fill"></div>.*?</div>',
                         template, re.DOTALL)[0]
        template = template.replace(rail, "").replace("</main>", "</main>\n" + rail)
        template = template.replace('<div class="bar">LCARS standup</div>', '<div class="bar"></div>')
        template = template.replace("</style>", """
.stand{grid-template-columns:1fr}
.stand li{font-size:15px;color:var(--text)}
.figure-line{font-weight:600;color:var(--bright)}
</style>""")
        template = template.replace(".rail{grid-column:1;display:",
                                    ".rail{grid-row:2;grid-column:1;display:")
        template = template.replace(".rail{grid-column:1;flex-direction:row;",
                                    ".rail{grid-row:auto;grid-column:1;flex-direction:row;")
    page_size = 20
    for offset in range(0, max(1, len(feed)), page_size):
        posts = []
        for item in feed[offset:offset + page_size]:
            entry = item["record"]
            style = kinds.get(entry["kind"], "call")
            caption = fragment("caption_" + style)
            pictures = entry.get("pictures", [])
            pair = [p.get("role") for p in pictures] == ["before", "after"]
            shots = []
            omitted_here = []
            for picture in pictures:
                linked = linked_pictures.get(id(picture))
                if id(picture) not in embedded_pictures and linked is None:
                    # Nothing to show: no bytes were stored for this one. The
                    # line still names it and says why, which is the only honest
                    # thing left to render.
                    omitted_here.append(
                        "<p>1 omitted: " + text(picture["path"]) + " — " +
                        text(omissions[id(picture)]) + " — not shown at all: no "
                        "copy of it was stored beside this page — Sources: " +
                        text("; ".join(source["path"] + " " + source.get("pointer", "")
                                       for source in item.get("sources", [])) or None) + "</p>")
                    continue
                role = picture.get("role")
                # The co-located copy is a real picture, not a path: `img/<sha>`
                # is relative to this page and to every paginated feed page
                # beside it, so a shot the inline budget could not carry is
                # still one the captain can LOOK AT.
                embedded = embedded_pictures.get(id(picture)) or linked
                if linked is not None:
                    omitted_here.append(
                        "<p>1 omitted: " + text(picture["path"]) + " — " +
                        text(omissions[id(picture)]) +
                        " — not embedded inline; shown above from the copy stored "
                        "beside this page, " + text(linked) + " — Sources: " +
                        text("; ".join(source["path"] + " " + source.get("pointer", "")
                                       for source in item.get("sources", [])) or None) + "</p>")
                provenance = "; ".join(
                    source["path"] + " " + source.get("pointer", "")
                    for source in item.get("sources", []))
                shots.append(fragment(
                    "picture", status="was" if role == "before" else "now",
                    picture_id=f"picture-{len(posts)}-{len(shots)}",
                    src=embedded, alt=text(picture["alt"]),
                    dimensions=(f'width="{picture["width"]}" height="{picture["height"]}"'
                                if all(type(picture.get(d)) is int and picture[d] > 0
                                       for d in ("width", "height")) else ""),
                    caption=(fragment("before" if role == "before" else "after") + " — "
                             if pair else "") + text(picture["caption"]) +
                    " — " + text(picture["path"]) +
                    (" — not embedded inline; shown from " + text(linked)
                     if linked is not None else "") + " — Sources: " +
                    text(provenance or None) +
                    (" — Ordering: file modification time; observation time not recorded"
                     if entry.get("evidenceModifiedAt") is not None else "")))
            posts.append(fragment(
                "post", status=style, caption=caption, ts=field_value(entry.get("ts"), "ts"),
                title=text(entry.get("title")) if entry.get("title") is not None else caption,
                detail=text(entry.get("detail")) + "".join(
                    text({key: value for key, value in source["value"].items()
                          if key not in ("ts", "type", "title", "detail", "pictures")})
                    for source in item.get("sources", [])[:1]
                    if isinstance(source.get("value"), dict)
                    and "detail" in source["value"]
                    and any(key not in ("ts", "type", "title", "detail", "pictures")
                            for key in source["value"])),
                pictures=(fragment(
                    "shots", status="pair" if pair else "row", pictures="".join(shots))
                if shots else "<p>no pictures</p>") + "".join(omitted_here)))
        values["feed"] = image_notice + ("".join(posts) if posts else "<p>no pictures</p>")
        next_page = offset // page_size + 2
        values["older"] = fragment("older", href=f"feed-{next_page}.html") \
            if offset + page_size < len(feed) else ""
        previous = doc.get("previousStandup", {}).get("value")
        values["previous"] = fragment("previous", href=text(previous)) if previous else ""
        if doc["mission"] is None:
            values["previous"] = values["previous"].replace("Previous standup",
                                                          "Previous report of this run")
        page = output if offset == 0 else output.with_name(f"feed-{offset // page_size + 1}.html")
        page.write_text(Template(re.sub(pattern, "", template, flags=re.DOTALL)).substitute(values))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--mission")
    modes.add_argument("--run", action="store_true",
                       help="cover all repository Mission directories, including carried work")
    modes.add_argument("--render", type=Path, metavar="STANDUP_JSON")
    args = parser.parse_args()
    if args.render is not None:
        render(args.render, args.render.with_name("index.html"))
        print(args.render.with_name("index.html"))
        return
    if args.mission is not None and (
            args.mission in (".", "..") or "/" in args.mission or "\\" in args.mission):
        parser.error("mission must be a single mission directory name")
    result = subprocess.run(["git", "rev-parse", "--git-dir"], check=True,
                            text=True, stdout=subprocess.PIPE)
    root = Path(result.stdout.strip()) / "lcars"
    if args.mission is not None and not (root / "missions" / args.mission / "state.json").is_file():
        parser.error("mission state not found; run lcars init / lcars file first")
    # S475: what this run can ACTUALLY deliver, and the named reason it is not
    # what the captain asked for. One reader, so the render, `init`, `record`
    # and the clock cannot disagree about the same run.
    publish_target, publish_downgrade = effective_destination(root)
    if publish_downgrade:
        # FIX ROUND 1, D7: EVERY PATH THAT DISCOVERS A MID-RUN LOSS RECORDS IT.
        # Round 1 wrote `report.downgrade` in `prepare()` alone, so a render
        # that found the destination undeliverable said so on its own stderr and
        # left no trace on any surface the captain reads later. `record_downgrade`
        # refuses to rewrite a REQUIRED report (S459's precedent): that one stays
        # unmet instead of being quietly substituted.
        try:
            record_downgrade(root, publish_downgrade["requested"],
                             publish_downgrade["reason"])
        except (OSError, ValueError) as fault:
            print(f"lcars standup: WARNING the report downgrade could not be recorded "
                  f"on {root / 'autopilot.json'} — {fault}; it still applies to this "
                  f"render.", file=sys.stderr)
    keep_snapshots = retention_limit(root)
    standups = root / "standups"
    standups.mkdir(exist_ok=True)
    with (standups / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        doc = collect(root, args.mission)
        name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        directory = standups / name
        directory.mkdir()
        for target, original in doc["assets"].items():
            destination = directory / target
            destination.parent.mkdir(exist_ok=True)
            shutil.copyfile(root / original, destination)
        document = directory / "standup.json"
        document.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + "\n")
        render(document, directory / "index.html")
        pointer = standups / f".latest-{name}"
        pointer.symlink_to(name)
        os.replace(pointer, standups / "latest")
        report_scope, index_key = snapshot_identity(root, args.mission)
        index_path = standups / "latest-by-scope.json"
        index = read_object(index_path)
        index["latest"] = {"scope": report_scope, "snapshot": name}
        index.setdefault("snapshots", {})[index_key] = name
        write_object(index_path, index)
        publish(root, args.mission or "run", directory, publish_target,
                publish_downgrade)
        prune_snapshots(root, keep_snapshots)
    print(directory / "index.html")
    attention = doc["rightNow"]["humanWaits"]["value"]
    for row in attention["missions"]:
        if row["status"] == "unknown":
            print(f"lcars standup: {row['mission']} waiting on {row['owner']}: clock unknown; "
                  "RECORD_START_OR_ESCALATE; cannot establish age from the record.",
                  file=sys.stderr)
    alerts = [row for row in attention["missions"] if row["status"] == "overdue"]
    for row in alerts:
        print(f"lcars standup: {row['mission']} waiting on {row['owner']}: "
              f"{row['elapsedSeconds']} seconds ({row['status']}); "
              "DELEGATE_OR_ESCALATE: assign an authorized seat now, or escalate "
              "to the captain; do not bypass approval.", file=sys.stderr)
    if alerts:
        sys.exit(2)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"lcars standup: {error}", file=sys.stderr)
        sys.exit(1)
