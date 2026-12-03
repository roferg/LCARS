#!/usr/bin/env python3
"""Collect a ledger snapshot, then render that document without reading the run."""
import argparse
from datetime import datetime, timezone
import fcntl
from html import escape
import json
import math
import os
from pathlib import Path
import re
from string import Template
import subprocess
import sys


HERE = Path(__file__).resolve().parent


def load(path):
    return json.loads(path.read_text())


def fact(value, sources):
    return {"value": value, "sources": sources}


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
    record = Record(root)
    mdir = root / "missions" / mission
    state_path = f"missions/{mission}/state.json"
    state = record.source(state_path)["value"]
    prd_path = f"missions/{mission}/prd.md"
    goal = {"text": "", "sources": [], "links": []}
    if (root / prd_path).is_file():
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
    for path in sorted((root / "missions").glob("*/state.json")):
        source = record.source(path.relative_to(root).as_posix())
        value = source["value"]
        if path.parent.name == mission or value.get("parentMission") == mission:
            states.append(source)
    shipped = [s for s in states if s["value"].get("stage") == "done"]
    merged_sources = list(states)
    merged_tickets = set()
    merge_records_complete = True
    flow, work, stages, gates, suites, decisions, answers, questions = (
        [], [], [], [], [], [], [], [])
    selected_events = []
    for source in states:
        mid = Path(source["path"]).parent.name
        prefix = f"missions/{mid}"
        events_path = f"{prefix}/events.jsonl"
        events = []
        if (root / events_path).is_file():
            events_source = record.source(events_path, kind="jsonl")
            events = events_source["value"]
            merged_sources.append(events_source)
        if mid == mission:
            selected_events = events
        is_shipped = source["value"].get("stage") == "done"
        has_merge = any(e.get("type") == "merged" for e in events)
        if is_shipped and not has_merge:
            merge_records_complete = False
        # A green ticket in a shipped Mission has reached the merged branch.
        if is_shipped and has_merge:
            merged_tickets.update((mid, e["ticket"]) for e in events
                                  if e.get("type") == "ticket_green" and e.get("ticket"))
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
                    "wave": record.field(waves_path, f"/{wi}/wave"),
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
                history = [record.source(events_path, f"/{i}", "jsonl")
                           for i, _ in ticket_events]
                node["workerSessions"] = fact(len(attempts), history or [
                    record.source(waves_path, base)])
                lifecycle = {
                    "ticket_attempt": "in-flight", "ticket_start": "in-flight",
                    "ticket_green": "green", "ticket_flagged": "flagged",
                    "ticket_gate_bounce": "retrying", "ticket_replay_failed": "blocked",
                    "ticket_replay_conflict": "blocked",
                }
                relevant = [(i, e) for i, e in ticket_events if e.get("type") in lifecycle]
                node["state"] = fact(
                    lifecycle[relevant[-1][1]["type"]] if relevant else "pending",
                    history or [record.source(waves_path, base)],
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
        if state.get("awaitingHuman") is True:
            pending_path = f"{prefix}/pending.json"
            if (root / pending_path).is_file():
                pending = record.source(pending_path)["value"]
                for i, question in enumerate(pending.get("questions", [])):
                    questions.append(fact(question, [
                        record.source(pending_path, f"/questions/{i}")]))
            if not questions and state.get("pendingQuestion"):
                questions.append(record.field(state_path, "/pendingQuestion"))
    figures = {
        "missionsShipped": {
            "label": "Missions shipped (recorded done)", **fact(len(shipped), states),
        },
        "bugsFixed": {
            "label": "Bugs fixed (recorded done)",
            **fact(sum(s["value"].get("type") == "bug" for s in shipped), states),
        },
        "ticketsMerged": {
            "label": "Tickets merged", **fact(len(merged_tickets), merged_sources),
        },
    }
    if not merge_records_complete:
        del figures["ticketsMerged"]
    if "created" in state and selected_events:
        start = datetime.fromisoformat(state["created"].replace("Z", "+00:00")).timestamp()
        stamps = [(i, e["ts"]) for i, e in enumerate(selected_events)
                  if isinstance(e.get("ts"), (int, float))]
        if stamps:
            i, end = max(stamps, key=lambda pair: pair[1])
            if end >= start:
                figures["recordedElapsedSeconds"] = {
                    "label": "Recorded elapsed seconds (not a live clock)",
                    **fact(end - start, [record.source(state_path, "/created"),
                                        record.source(f"missions/{mission}/events.jsonl",
                                                      f"/{i}/ts", "jsonl")]),
                }
    right_now = {
        "stage": record.field(state_path, "/stage"),
        "openQuestions": {"label": "Open questions", **fact(
            len(questions), [s for q in questions for s in q["sources"]]
            or [record.source(state_path)])},
    }
    if (root / f"missions/{mission}/waves.json").is_file():
        graph_source = record.source(f"missions/{mission}/waves.json")
        right_now.update({
            "inFlight": {"label": "Tickets in flight (last recorded activity)", **fact(
                sum(n["state"]["value"] == "in-flight" for n in flow),
                [s for n in flow for s in n["state"]["sources"]] or [graph_source])},
            "pastTwoAttempts": {"label": "Tickets past two worker sessions", **fact(
                sum(n["workerSessions"]["value"] > 2 for n in flow),
                [s for n in flow for s in n["workerSessions"]["sources"]] or [graph_source])},
        })
    config = record.source("config.json")["value"]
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
            if type(old) not in (int, float) or not math.isfinite(old):
                raise ValueError(f"{previous}: invalid stored figure {key}")
            delta = figure["value"] - old
            figure["delta"] = {
                "value": delta, "display": f"{delta:+g}", "previousValue": old,
                "sources": [*figure["sources"],
                            record.source(previous, f"/figures/{key}/value")],
            }
        break
    return {
        "schemaVersion": 1, "mission": mission,
        "collectedAt": datetime.now(timezone.utc).isoformat(),
        "scope": [s["value"].get("id", Path(s["path"]).parent.name) for s in states],
        "goal": goal, "figures": figures,
        "rightNow": right_now, "flow": flow, "work": work, "stages": stages, "gates": gates,
        "suites": suites, "decisions": decisions, "answers": answers,
        "questions": questions,
        "previous": previous,
    }


def render(document, output):
    doc = load(document)
    template = (HERE / "template.html").read_text()
    pattern = r"<!-- template:(\w+) -->(.*?)<!-- /template:\1 -->"
    fragments = {name: Template(body.strip())
                 for name, body in re.findall(pattern, template, re.DOTALL)}

    def text(value):
        return escape(str(value))

    def fragment(name, **values):
        return fragments[name].substitute(values)

    def rows(items, columns):
        return "".join(fragment("row", cells="".join(
            fragment("cell", value=text(item[key]["value"]) if key in item else "")
            for key in columns)) for item in items)

    def records(items):
        return "".join(fragment("record", value=text(json.dumps(item["record"], indent=2)))
                       for item in items)

    def record_rows(items, columns):
        return "".join(fragment("row", cells="".join(
            fragment("cell", value=text(item["record"].get(key, "")))
            for key in columns)) for item in items)

    figures = []
    for key, item in doc["figures"].items():
        delta = fragment("delta", key=text(key), value=text(item["delta"]["display"])) \
            if "delta" in item else ""
        figures.append(fragment("figure", key=text(key), label=text(item["label"]),
                                value=text(item["value"]), delta=delta))
    values = {
        "mission": text(doc["mission"]), "goal": text(doc["goal"]["text"]),
        "figures": "".join(figures),
        "stage": text(doc["rightNow"]["stage"]["value"]),
        "right_now": "".join(fragment("reading", key=text(key), label=text(item["label"]),
                                      value=text(item["value"]))
                             for key, item in doc["rightNow"].items() if "label" in item),
        "links": "".join(fragment("link", href=text(link["href"]), label=text(link["label"]))
                         for link in doc["goal"]["links"]),
        "flow": rows(doc["flow"], ("id", "title", "wave", "state",
                                   "workerSessions", "dependencies")),
        "suites": rows(doc["suites"], ("command", "outcome", "durationSeconds", "timeoutSeconds")),
        "questions": "".join(fragment("question", value=text(q["value"]))
                             for q in doc["questions"]),
        "work": record_rows(doc["work"], ("id", "title", "dependencies")),
        "stages": record_rows(doc["stages"], ("ts", "stage", "type", "detail")),
        "gates": record_rows(doc["gates"], ("ticketId", "verdict", "reason", "executed", "gate")),
    }
    values.update({key: records(doc[key])
                   for key in ("decisions", "answers")})
    output.write_text(Template(re.sub(pattern, "", template, flags=re.DOTALL)).substitute(values))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--mission")
    modes.add_argument("--render", type=Path, metavar="STANDUP_JSON")
    args = parser.parse_args()
    if args.render is not None:
        render(args.render, args.render.with_name("index.html"))
        print(args.render.with_name("index.html"))
        return
    if args.mission in (".", "..") or "/" in args.mission or "\\" in args.mission:
        parser.error("mission must be a single mission directory name")
    result = subprocess.run(["git", "rev-parse", "--git-dir"], check=True,
                            text=True, stdout=subprocess.PIPE)
    root = Path(result.stdout.strip()) / "lcars"
    if not (root / "missions" / args.mission / "state.json").is_file():
        parser.error("mission state not found; run lcars init / lcars file first")
    standups = root / "standups"
    standups.mkdir(exist_ok=True)
    with (standups / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        doc = collect(root, args.mission)
        name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        directory = standups / name
        directory.mkdir()
        document = directory / "standup.json"
        document.write_text(json.dumps(doc, indent=2, ensure_ascii=True) + "\n")
        render(document, directory / "index.html")
        pointer = standups / f".latest-{name}"
        pointer.symlink_to(name)
        os.replace(pointer, standups / "latest")
    print(directory / "index.html")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"lcars standup: {error}", file=sys.stderr)
        sys.exit(1)
