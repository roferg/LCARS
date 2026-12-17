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
import shutil
from string import Template
import subprocess
import sys
from xml.etree import ElementTree
import zlib
from publish import destination as standup_destination, publish


HERE = Path(__file__).resolve().parent
INLINE_SCALAR_MAX_CHARS = 80
HUMAN_WAIT_THRESHOLD_SECONDS = 1800
IMAGE_BUDGET_BYTES = 4 * 1024 * 1024


def load(path):
    return json.loads(path.read_text())


def fact(value, sources):
    return {"value": value, "sources": sources}


def recorded_string(value):
    return isinstance(value, str) and bool(value.strip())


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


def collect(root, mission):
    run_mode = mission is None
    now = float(os.environ.get("LCARS_WAIT_NOW", datetime.now(timezone.utc).timestamp()))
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

    def evidence_moment(original, source, mission_dir, title, detail, path):
        if original is None:
            feed.append({"record": {"kind": "screen_changed", "ts": None,
                                   "title": title, "detail": detail + " — evidence not recorded",
                                   "pictures": []}, "sources": [source]})
            return
        if not original.resolve().is_relative_to(mission_dir.resolve()):
            raise ValueError(f"{source['path']}: evidence escapes the Mission")
        mime = mimetypes.guess_type(original.name)[0]
        pictures = []
        modified = None
        if mime and mime.startswith("image/"):
            picture = {"path": path, "src": None, "role": "new",
                       "alt": title, "caption": detail}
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
    waits = []
    for source in states:
        value = source["value"]
        if value.get("stage") == "done":
            continue
        decision = value.get("awaitingHuman") is True or value.get("prdPending") is True
        if not decision and value.get("stage") != "verify":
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
        waits.append({
            "mission": Path(source["path"]).parent.name, "owner": "ECH / captain",
            "reason": "decision" if decision else "landing",
            "startedAt": started, "elapsedSeconds": elapsed,
            "thresholdSeconds": HUMAN_WAIT_THRESHOLD_SECONDS, "status": status,
            "requiredAction": ("DELEGATE_OR_ESCALATE" if status == "overdue" else
                               "RECORD_START_OR_ESCALATE" if status == "unknown" else "none"),
        })
    right_now["humanWaits"] = {
        "label": "Waiting on ECH / captain (seconds at collection)",
        **fact({"measuredMissions": len(states), "waitingMissions": len(waits),
                "missions": waits}, states),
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
    for candidate in sorted((root / "standups").iterdir(), reverse=True):
        if candidate.is_symlink() or not candidate.is_dir():
            continue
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
        "identity": fact("Repository run", states) if run_mode else
                    fact(mission, [record.source(state_path)]),
        "collectedAt": datetime.fromtimestamp(now, timezone.utc).isoformat(),
        "scope": run_scope if run_mode else
                 [s["value"].get("id", Path(s["path"]).parent.name) for s in states],
        "goal": goal, "figures": figures,
        "rightNow": right_now, "flow": flow, "work": work, "stages": stages, "gates": gates,
        "suites": suites, "decisions": decisions, "answers": answers,
        "questions": questions,
        "previous": previous,
        "previousStandup": fact(
            f"../{Path(previous).parent.name}/index.html",
            [record.source(previous, "/mission")]) if previous else fact(None, []),
        "feed": feed, "assets": assets,
    }


def render(document, output):
    doc = load(document)
    template = (HERE / "template.html").read_text()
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
        "goal": goal_text(doc["goal"]["text"]),
        "figures": "".join(figures),
        "stage": text(doc["rightNow"]["stage"]["value"]),
        "right_now": "".join(fragment("reading", key=reading_key(key), label=label(key),
                                      value=text(item["value"]))
                             for key, item in doc["rightNow"].items() if "label" in item),
        "links": "".join(
            "<p>Local path (will not open remotely): " + text(link["label"]) + "</p>"
            if str(link.get("href", "")).startswith("file:") else
            fragment("link", href=text(link["href"]), label=text(link["label"]))
            for link in doc["goal"]["links"]),
        "flow": rows(doc["flow"], ("id", "title", "wave", "state",
                                   "workerSessions", "dependencies")),
        "waves": "".join(fragment("wave", nodes="".join(nodes)) for nodes in waves.values()),
        "feed": "", "older": "", "previous": "",
        "suites": rows(doc["suites"], ("command", "outcome", "durationSeconds", "timeoutSeconds")),
        "questions": "".join(fragment("question", value=text(q["value"]))
                             for q in doc["questions"]),
        "work": record_rows(doc["work"], ("id", "title", "dependencies")),
        "stages": record_rows(doc["stages"], ("ts", "stage", "type", "detail")),
        "gates": record_rows(doc["gates"], ("ticketId", "verdict", "reason", "executed", "gate")),
    }
    values.update({key: records(doc[key])
                   for key in ("decisions", "answers")})
    if doc["mission"] is None:
        def section(title, body):
            return ('<h2><span class="k">' + title +
                    '</span><span class="b"></span><span class="n"></span></h2>' + body)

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
                                .get(row["reason"], "Reason not recorded")),
                    age=("age not recorded" if row["elapsedSeconds"] is None else
                         duration(row["elapsedSeconds"]) + " at collection"),
                    action=text(action)))
            run_now += section("Waiting on a human", fragment("wait_table", rows="".join(wait_rows)))
        if active:
            run_now += section("In flight", "<ul>" + "".join(
                "<li>" + text(source["value"].get("title") or Path(source["path"]).parent.name) +
                ": " + text(source["value"].get("stage")) + "</li>" for source in active) + "</ul>")
        run_now += '<ul class="stand">' + "".join(
            fragment("run_reading", key=reading_key(key), label=label(key), value=text(item["value"]))
            for key, item in doc["rightNow"].items()
            if "label" in item and key not in ("humanWaits", "scope")) + "</ul>"
        run_now += fragment("scope", count=text(len(doc["scope"])),
                            ids="".join("<li>" + text(mid) + "</li>" for mid in doc["scope"]))
        values["run_now"] = run_now
        run_content = section("Shipped so far", '<ul class="stand">$figures</ul>') + "$run_now"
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
    kinds = {"shipped": "ship", "screen_changed": "screen",
             "bug_fixed": "bug", "decided_alone": "call"}
    feed = doc.get("feed", [])
    embedded_pictures = {}
    used = 0
    omissions = {}
    budget_full = False
    for item in feed:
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
                omissions.update((id(candidate[0]), "embedded-image budget")
                                 for candidate in group)
                continue
            carried = {id(picture): prefix + base64.b64encode(data).decode()
                       for picture, data, prefix, _ in group}
            used += cost
            embedded_pictures.update(carried)
    unavailable = sum(reason.startswith("image unavailable")
                      for reason in omissions.values())
    image_notice = (f"<p>Pictures: {len(embedded_pictures)} embedded; {len(omissions)} omitted "
                    f"({unavailable} unavailable, not recorded; "
                    f"{len(omissions) - unavailable} beyond the 4 MiB embedded-image budget). "
                    "Newest available pictures first; recorded pairs stay together.</p>")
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
                if id(picture) not in embedded_pictures:
                    omitted_here.append(
                        "<p>1 omitted: " + text(picture["path"]) + " — " +
                        text(omissions[id(picture)]) + " — Sources: " +
                        text("; ".join(source["path"] + " " + source.get("pointer", "")
                                       for source in item.get("sources", [])) or None) + "</p>")
                    continue
                role = picture.get("role")
                embedded = embedded_pictures[id(picture)]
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
                    " — " + text(picture["path"]) + " — Sources: " +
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
    publish_target = standup_destination(root)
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
        publish(root, args.mission or "run", directory, publish_target)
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
