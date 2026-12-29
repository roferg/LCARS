#!/usr/bin/env python3
"""startable.py — what is startable right now, and WHY, read off the board.

=============================================================================
S466 — WHAT TO DO NEXT IS READ OFF THE BOARD, NOT REMEMBERED
=============================================================================

S465's reconciler re-derives the world each tick and acts on the difference, and
its own stated limit is this session's hinge: IT CAN RESTART A WORKER BUT IT
CANNOT DECIDE WHICH CHUNK TO START. That decision lived in the orchestrator's
context — the plan, the dependency graph, what is unblocked — and behavioural
state decay is precisely the burial of decision-relevant state as a trajectory
grows. Keeping the machinery running is not the same as keeping the
orchestrator thinking.

⛔ THE DECLARED GRAPH WAS ALREADY ON DISK AND READ BY NOTHING. This is the row's
own recurring shape — a declared obligation owed by a component that never has
to discharge it — and it is MEASURED, not assumed:

  * `lcars brief` asks the captain for `chunks[].depends_on`, VALIDATES it
    (`skills/lcars-brief/brief.sh:427-448`: every id a non-empty string, no
    cycle, no unknown id) and computes the wave order from it.
  * `lcars-ech init` records that list verbatim into `autopilot.json` at
    `workOrder.fields.chunks`, and ech.sh:4271 even reads it back — for SCOPE,
    and only for scope.
  * `grep -rn depends_on skills/` names exactly two producers (brief.sh and its
    own SKILL.md) and NOTHING THAT CONSUMES IT.
  * `build_plan` (ech.sh) therefore walks `scope` in flat recorded order and
    offers `drive` for any Mission with no driver and no open question. The
    captain's declared ordering is not consulted, so "which chunk is startable"
    is composed from whatever the agent still remembers of the plan.

So this file answers ONE question from the files on disk: **what is startable
right now, and why?** It holds nothing between calls, writes nothing anywhere,
and prints no timestamp, so two calls with nothing carried between them are
BYTE-IDENTICAL by construction. The loop then CONSUMES this answer
(`build_plan` reads `plan-lines`) instead of composing it from memory.

=============================================================================
⚠ E3 — `state.json` IS A CLAIM; `events.jsonl` IS THE RECORD
=============================================================================

The ECH read the claim, reported it, and was wrong three times in a row on one
Mission while the state was genuinely in motion. Its own lesson: *"after the
first wrong call the right move was to wait for the state to settle, not to
narrate each new reading as the answer."* So where the two disagree this file
REPORTS THE DIVERGENCE AND REFUSES TO PICK A SIDE — it never rewrites a state
file, never prefers one reader, and never offers a divergent Mission as
startable.

**THE DIVERGENCE RULE IS GROUNDED IN THE PRODUCER, NOT INVENTED.**
`run.sh:29444` emits `stage_done <action>` inside `if [ "$new_stage" != "$stage" ]`
— the stage pointer has ALREADY moved off that stage before the event is
written. A healthy DRIVE can therefore never leave the last `stage_done`
naming the stage `state.json` still claims: `run.sh:29304-29306` maps each
stage to the single action that advances it, and `advance()` always leaves the
pointer at the stage AFTER that action.

⚠ AND THE NAIVE VERSION OF THIS RULE WAS WRONG, WHICH IS WHY IT IS NOT THE
RULE. "the recorded stage's index is at or past the claimed stage's index" was
the first formulation; `run.sh:6028` makes Plan Review send a Mission BACKWARD
(`set_stage "plan"` after `stage_done plan-review`), so that rule fires on a
perfectly healthy send-back. The narrow rule — the last `stage_done` names the
stage still claimed — does not.

⛔ AND THE NARROW RULE WAS *ALSO* WRONG, MEASURED BY S466's OWN TESTER, AND
THAT MISS IS WHY `sent_back_without_an_event` EXISTS. The premise above holds
for a DRIVE and only for a drive. It says nothing about a verb that moves the
stage pointer BACKWARD and emits no event at all, and the product has exactly
one of those:

  * `lcars feedback` (`feedback.sh:254` and `:310`) does `set_stage "research"`
    from ANY stage, writes NO event, and has no stage guard.
  * `run.sh:29342`/`:29444` emit `stage_start`/`stage_done` with the ACTION,
    and `run.sh:29304` maps stage `align` → action `research`. So a healthy
    Mission driven one Stage from `align` records `stage_done research` while
    the pointer moves to `validate` — the pointer NEVER claimed `research`.

Put together: file a Mission, drive it one Stage, send it back with
`lcars feedback`, and the last `stage_done` is `research` and the claim is
`research` with no divergence whatsoever. The first version of this file called
that board DIVERGENT and the loop then refused the only drive that could ever
write another `stage_done` — a PERMANENT stall, built by the session written to
stop stalls. So the rule now requires that no legitimate no-event send-back
explains the equality, and `feedback.sh`'s own durable trace (`feedback.md`,
appended at `feedback.sh:209` BEFORE either `set_stage`, and read by
`run.sh:29294` as the send-back marker) is the second reader that answers it.
It is a RECORDED FACT on disk, not an inference, and when it suppresses the
hold it SAYS SO on the row rather than going quiet.

⚠ WHAT THAT TRADES, STATED RATHER THAN HIDDEN: a Mission that has ever been
sent back carries `feedback.md` for ever, so a GENUINE claim/record divergence
on such a Mission at `research` is reported as a note instead of a hold. That
is a deliberate choice between a false negative that still prints the fact and
a false positive that parks a run for ever with no way out.

⚠ AND ONE RESIDUAL FALSE-POSITIVE SURFACE IS LEFT, NAMED RATHER THAN PAPERED
OVER. `lcars adopt` is a SECOND no-event stage writer: on an EXISTING Mission
(`adopt.sh:689`) it writes `stage` from the GitHub label and leaves
`events.jsonl` alone (`adopt.sh:102`), and — unlike its fresh-write path
(`adopt.sh:733`) — it records no `adopted` key on that copy, so it leaves no
trace this file could read. An adopt whose label stage happens to equal the
Mission's last recorded `stage_done` action therefore still reports as a
divergence. It is a narrower shape than the send-back (which needed no
coincidence at all), and the hold it produces is no longer a dead end: the way
out `cmd_next` prints for it names `ask`, says in plain words that this run
cannot clear it and that a human must, and the rest of the plan keeps running.
Fixing it properly needs a producer-side change (an event, or a recorded
marker, on every no-event stage write), which is not this session's surface.

A `stage_start` with no terminal event for that stage is a different fact: a
stage is IN FLIGHT per the record. That is a SECOND, INDEPENDENT READER of
liveness, because `driver_live` only knows the pid `autopilot.json` recorded —
a `--step` resume, a hand-run stage or a delegate's own drive registers no
driver at all, and today `next` would offer `drive` on top of it.

=============================================================================
⚠ A SCHEDULER THAT ALWAYS FINDS SOMETHING TO DO IS THE DANGEROUS FAILURE
=============================================================================

So nothing here invents an action. Every chunk in recorded scope lands in
exactly one bucket with a stated reason, and `account()` asserts that: a chunk
that reached neither bucket is printed as an ACCOUNTING red, because an absence
of evidence is a red and not a pass. A board where genuinely nothing is
startable prints STARTABLE (0) and the reason for every single chunk.

=============================================================================
WHAT THIS CANNOT PROVE, stated rather than hidden
=============================================================================
  * It does not schedule TICKETS inside a Mission. `run.sh` owns the wave
    scheduler and this file would be a rival to it. It REPORTS the recorded
    wave position (waves.json + `ticket_green` events) in the reason so the
    board shows how far a chunk got, and it decides nothing from it.
  * A chunk's dependency is satisfied only when the blocking chunk's root
    Mission is at `done`. That is `lcars brief`'s own wave arithmetic
    (`set(graph[key]) <= completed`), and it is a DECLARED threshold, not a
    measurement: work sitting at `verify` is finished-but-unreviewed and this
    file holds its dependents. On a board whose chunks all sit at verify that
    is reported as "nothing startable", which is the correct answer and not a
    stall.
  * It reads the graph the work order RECORDED. A run initialised without a
    work order, or with `chunks` absent, has no declared graph; every chunk is
    then dependency-free and the answer is exactly what it was before this file
    existed. It does not infer an order from scope position, because scope
    order is not a dependency claim.
  * A DEPENDENCY OUTSIDE `--scope` IS A FACT ABOUT THE RUN, NOT A REASON TO
    PARK IT — and the first version of this file got that exactly backwards.
    `lcars-ech init --scope M1` on a work order that declares `M0` and
    `M1 depends_on ["M0"]` is the ordinary "M0 landed last run, run what is
    left" case (`work-order.py scope` never cross-checks scope against
    `workOrder.fields.chunks`, so the board is fully supported). The captain's
    narrowing is the authority over what THIS run does: a chunk the run does
    not own cannot be started, advanced or waited out by it, so it is reported
    as OUT OF SCOPE and never held against its dependents. The disclosure
    rides the dependent's own row, because silence there would be the whole
    class this row is named after.
  * It cannot tell a Mission that is thinking from one that is dead. That is
    S465's reconciler's job and this file never acts.
"""

import argparse
import json
import os
from pathlib import Path
import runpy
import sys


HERE = Path(__file__).resolve().parent
BOARD = runpy.run_path(str(HERE / "board.py"))
AUTHORITY = runpy.run_path(str(HERE / "work-order.py"))
MISSION_HEALTH = runpy.run_path(str(HERE.parent / "lcars-run/mission-health.py"))

read = AUTHORITY["read"]
records = BOARD["records"]
driver_pid = MISSION_HEALTH["driver_pid"]

# ⚠ board.py's `text` ESCAPES EVERY CONTROL CHARACTER, TAB INCLUDED. That is
# exactly right for a field read off disk — a Mission title carrying a newline
# or an ANSI escape must not reach a terminal raw — and exactly wrong for the
# separator, because escaping it emitted a literal `\x09` where the column
# break should be. So each FIELD is sanitised and the real tab is put back by
# `columns`. Measured on the first smoke run of this file.
sanitise = BOARD["text"]


def columns(*fields):
    return "\t".join(sanitise(field) for field in fields)


def join_notes(*parts):
    """One reason sentence out of a head and any notes that apply, dropping the
    ones that do not. It exists because the first version attached the notes by
    hand on SOME branches only, which is how a held Mission's unreadable
    `events.jsonl` lines were computed and then discarded."""
    return "; ".join(part for part in parts if part)

# The canonical order, identical to lcars-resolve-logs/mission-record.py and
# ech-supervisor's own copy. Kept for REPORTING a stage's position, never for
# the divergence rule — see the docstring for why an index comparison is wrong.
STAGES = ("align", "research", "validate", "plan", "plan-review",
          "schedule", "implement", "verify", "done")

# Stages a Mission can be DRIVEN from — ech-reconciler.py's own list, same
# reasoning: `verify` is the captain's review gate and `done` is finished work.
DRIVABLE = ("align", "research", "validate", "plan", "plan-review",
            "schedule", "implement")

# A stage event that ENDS the stage it names. `stage_start` with none of these
# after it means the record says that stage is running right now.
STAGE_TERMINAL = ("stage_done", "error", "gate", "paused")

# The one stage a chunk's dependents may start behind. DECLARED, not measured;
# it is `lcars brief`'s own wave arithmetic.
SATISFIED_STAGE = "done"

# The file a human repairs when the recorded order cannot be read at all. NAMED
# ON THE SURFACE, because S466's own tester measured that nothing anywhere said
# "repair autopilot.json" while every chunk sat parked on an unreadable graph.
GRAPH_FILE = ".git/lcars/autopilot.json (workOrder.fields.chunks)"


def events(mission):
    """Every readable event line, in file order. A bad line is SKIPPED, never
    guessed at — but the count of unreadable lines is reported, because an
    events log this file could not parse is a gap in the record and the row's
    rule is that an absence of evidence is a red."""
    rows, broken = [], 0
    path = Path(mission) / "events.jsonl"
    try:
        lines = path.read_text().splitlines()
    except (OSError, ValueError):
        return rows, broken
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except ValueError:
            broken += 1
            continue
        if isinstance(value, dict):
            rows.append(value)
        else:
            broken += 1
    return rows, broken


def recorded(mission):
    """THE RECORD's own reading: {'done': <last stage_done stage>,
    'inFlight': <a stage started and not ended>, 'broken': <unparsable lines>}.

    Both are derived by walking the log in order, never by trusting its tail —
    a `stage_start` followed later by its `stage_done` is finished, and the
    LAST unterminated start is what is in flight.
    """
    rows, broken = events(mission)
    last_done, running = None, None
    for row in rows:
        stage, kind = row.get("stage"), row.get("type")
        if not isinstance(stage, str) or not isinstance(kind, str):
            continue
        if kind == "stage_start":
            running = stage
        elif kind in STAGE_TERMINAL:
            if kind == "stage_done":
                last_done = stage
            if running == stage:
                running = None
    return {"done": last_done, "inFlight": running, "broken": broken}


def wave_position(mission):
    """`K/N, g/t green` from waves.json + `ticket_green` events, or None.

    REPORTED, NEVER DECIDED FROM. run.sh owns the wave scheduler; this is the
    board showing how far a chunk got, which is what makes "startable" readable
    for a Mission already inside implement.
    """
    try:
        waves = json.loads((Path(mission) / "waves.json").read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(waves, list) or not waves:
        return None
    rows, _broken = events(mission)
    green_ids = {row["ticket"] for row in rows
                 if row.get("type") == "ticket_green" and isinstance(row.get("ticket"), str)}
    total = green = 0
    current = None
    for index, wave in enumerate(waves):
        tickets = wave.get("tickets") if isinstance(wave, dict) else None
        if not isinstance(tickets, list):
            continue
        complete = True
        for ticket in tickets:
            tid = ticket.get("id") if isinstance(ticket, dict) else None
            if not isinstance(tid, str):
                continue
            total += 1
            if tid in green_ids:
                green += 1
            else:
                complete = False
        if current is None and not complete:
            current = index + 1
    if total == 0:
        return None
    if current is None:
        current = len(waves)
    return f"wave {current}/{len(waves)}, {green}/{total} tickets green"


def declared_graph(job):
    """→ ({chunk: [deps]}, [problems]) from the RECORDED work order.

    ⚠ RE-VALIDATED HERE EVEN THOUGH `lcars brief` VALIDATED IT. The brief
    refuses a cycle or an unknown id at assembly time; that is evidence about
    the document the captain approved, NOT about the copy in autopilot.json,
    which is a hand-editable file. A graph this file cannot trust is REPORTED,
    and every chunk it implicates is held — never silently topologically
    ordered anyway.
    """
    chunks = ((job.get("workOrder") or {}).get("fields") or {}).get("chunks")
    graph, problems = {}, []
    if not isinstance(chunks, list):
        return graph, problems
    for chunk in chunks:
        if not isinstance(chunk, dict):
            problems.append("a recorded chunk is not an object; its dependencies "
                            f"cannot be read. REPAIR {GRAPH_FILE}")
            continue
        cid = chunk.get("id")
        if not isinstance(cid, str) or not cid.strip():
            problems.append("a recorded chunk has no usable id; its dependencies "
                            f"cannot be read. REPAIR {GRAPH_FILE}")
            continue
        deps = chunk.get("depends_on")
        if deps is None:
            graph[cid] = []
            continue
        if not isinstance(deps, list) or any(not isinstance(d, str) or not d.strip()
                                             for d in deps):
            problems.append(f"chunk {cid} records a depends_on that is not a list of "
                            "ids; it is held rather than assumed dependency-free. "
                            f"REPAIR {GRAPH_FILE}")
            graph[cid] = None
            continue
        graph[cid] = list(deps)
    return graph, problems


def unresolvable(graph, scope):
    """→ {chunk: reason} for every chunk whose declared order cannot be trusted.

    Unknown ids and cycles, computed by the SAME peel `lcars brief` uses: strip
    chunks whose dependencies are all already stripped; whatever will not strip
    is in, or behind, a cycle.
    """
    out = {}
    known = set(graph) | set(scope)
    for cid, deps in graph.items():
        if deps is None:
            out[cid] = "its recorded depends_on is unreadable"
            continue
        missing = sorted(d for d in deps if d not in known)
        if missing:
            out[cid] = ("it depends on " + ", ".join(missing)
                        + ", which the recorded board does not name at all")
    remaining = {cid: list(deps or []) for cid, deps in graph.items() if cid not in out}
    settled = set(out)
    while True:
        ready = [cid for cid, deps in remaining.items()
                 if all(dep not in remaining for dep in deps)]
        if not ready:
            break
        for cid in ready:
            settled.add(cid)
            remaining.pop(cid)
    for cid in sorted(remaining):
        out[cid] = ("its recorded dependencies contain a cycle, so no start order "
                    "can be derived from them")
    return out


def chunk_of(job, board, graph):
    """→ {chunk: [mission ids]}, every live Mission filed against each chunk.

    Membership is board.py's — ancestry through `scope_roots`, the same answer
    `survey` and `landing` give — so this verb and the inventory can never
    disagree about who owns what.
    """
    out = {cid: [] for cid in sorted(set(job.get("scope") or []) | set(graph))}
    for mid, row in sorted(board.items()):
        cid = row.get("chunk")
        if cid is None:
            continue
        out.setdefault(cid, []).append(mid)
    return out


def root_mission(job, cid):
    row = (job.get("missions") or {}).get(cid)
    return row.get("id") if isinstance(row, dict) and isinstance(row.get("id"), str) else None


def chunk_disposition(job, board, cid):
    """→ (satisfied, sentence, reachable). The dependency test, and ONLY the root
    Mission's own recorded stage decides it.

    ⛔ `reachable` IS THE THIRD ANSWER AND IT IS NOT DECORATION. This function
    already said, in its own words, that a dependent of RETIRED work "needs a
    human, not a start order" — and the first version then handed that sentence
    to the same `wait-dependency` plan kind whose way-out says "WHAT SETTLES IT:
    the chunk named above reaching done". Retired work never reaches done, and a
    broken record is repaired by a human and never started, so those two are a
    DIFFERENT kind of hold with a DIFFERENT way out. Saying the right thing in
    the reason and the wrong thing in the way out is this row's own class.
    """
    mid = root_mission(job, cid)
    if mid is None:
        return False, f"chunk {cid} is not filed yet", True
    row = board.get(mid)
    if row is None:
        return False, (f"chunk {cid}'s Mission {mid} has no record on the board — a "
                       "record is repaired by a human, never started"), False
    if row["kind"] == "retired":
        return False, (f"chunk {cid}'s Mission {mid} was RETIRED ({row['reason']}) — a "
                       "dependent of retired work needs a human, not a start order"), False
    if row["kind"] == "broken":
        return False, (f"chunk {cid}'s Mission {mid} is BROKEN on the board "
                       f"({row['reason']}) — a record is repaired by a human, never "
                       "started"), False
    stage = row["state"].get("stage")
    if stage == SATISFIED_STAGE:
        return True, f"chunk {cid} is done", True
    return (False, f"chunk {cid}'s Mission {mid} is at {stage}, not {SATISFIED_STAGE}",
            True)


# --- the named vetoes. EACH IS A SEPARATE, ABLATABLE GUARD. ------------------
def dependencies_outside_scope(cid, graph, in_scope):
    """→ a DISCLOSURE sentence for the declared dependencies this run does not
    own, or None.

    ⛔ THIS IS NOT A HOLD AND IT MUST NEVER BECOME ONE. See the docstring: a
    dependency outside `--scope` is a fact about the run. The run cannot start
    it, cannot advance it and cannot wait it out, so holding on it parks the
    board for ever with nothing to wait for — which is what S466's own tester
    measured on a board `lcars-ech init` itself created. It is DISCLOSED on the
    dependent's own row instead, so the narrowing is visible rather than silent.
    """
    deps = graph.get(cid)
    if not deps or not in_scope:
        return None
    outside = sorted({d for d in deps if d not in in_scope})
    if not outside:
        return None
    return ("DECLARED DEPENDENCY OUTSIDE THIS RUN'S SCOPE: chunk " + cid
            + " depends on " + ", ".join(outside)
            + ", which this run's recorded scope does not include, so this run "
            "cannot start, advance or wait on it. The captain's --scope is the "
            "authority over what this run does; if that narrowing is wrong, "
            "widen scope rather than driving past it")


def _dependency_veto(job, board, cid, graph, in_scope):
    """⛔ THE GUARD THIS SESSION EXISTS FOR: the captain's own declared order.

    → (kind, reason) or None. `kind` is `wait-dependency` when the blocking work
    can still reach done by itself, and `dependency-unreachable` when it cannot
    (retired, or a record only a human repairs) — two holds with two different
    ways out, because one is a wait and the other is a human's decision.

    Ablating it is what proves the control — with it gone the SAME board offers
    a chunk whose foundation has not landed, which is what the loop did before
    this file existed.

    ⚠ IT ONLY ASKS ABOUT CHUNKS THIS RUN OWNS. A dependency outside recorded
    scope is handled by `dependencies_outside_scope` and is never unmet here.
    """
    deps = graph.get(cid)
    if not deps:
        return None
    unmet, reachable = [], True
    for dep in sorted(set(deps)):
        if in_scope and dep not in in_scope:
            continue
        satisfied, sentence, dep_reachable = chunk_disposition(job, board, dep)
        if not satisfied:
            unmet.append(sentence)
            reachable = reachable and dep_reachable
    if not unmet:
        return None
    return (("wait-dependency" if reachable else "dependency-unreachable"),
            f"chunk {cid} waits on its declared dependencies: " + "; ".join(unmet)
            + " (recorded in this run's own work order, workOrder.fields.chunks)")


# The one stage a no-event send-back resets to. `lcars feedback` writes
# `set_stage "research"` at feedback.sh:254 and :310 and nothing else in the
# product moves a stage pointer backward without emitting an event.
FEEDBACK_STAGE = "research"


def sent_back_without_an_event(mission_dir, claimed):
    """→ a sentence when `lcars feedback`'s own recorded trace explains the
    claim/record equality, else None.

    ⛔ THE SECOND READER THAT STOPS A PERMANENT STALL, AND IT IS MEASURED, NOT
    INFERRED. `feedback.sh:209` appends to `feedback.md` BEFORE either of its
    `set_stage "research"` calls, and `run.sh:29294` reads that same file as the
    send-back marker — so the file is the producer's own durable record of a
    backward stage move that emits no event. On a Mission whose claim is
    `research` and whose last recorded `stage_done` is `research` (which a
    healthy `align` drive writes, because `run.sh:29304` maps stage `align` to
    action `research` and both stage events carry the ACTION), that file is the
    difference between a send-back and a divergence.

    It returns the sentence rather than just a boolean because a suppressed hold
    that says nothing is the same defect in the other direction.
    """
    if claimed != FEEDBACK_STAGE:
        return None
    if not (Path(mission_dir) / "feedback.md").exists():
        return None
    return (f"SEND-BACK, NOT A DIVERGENCE: state.json claims {FEEDBACK_STAGE} and "
            f"events.jsonl's last stage_done is {FEEDBACK_STAGE}, and this Mission "
            "carries feedback.md — `lcars feedback` resets the stage pointer to "
            f"{FEEDBACK_STAGE} and emits no event, so the two agreeing is what a "
            "send-back looks like. The claim/record hold is NOT applied")


def _divergence_veto(mid, row, record, mission_dir):
    """⛔ E3: THE CLAIM AND THE RECORD DISAGREE — REPORTED, NEVER RESOLVED.

    ⚠ AND IT NO LONGER FIRES ON A HEALTHY SEND-BACK. See
    `sent_back_without_an_event` and the module docstring: the first version of
    this rule held `file → drive one Stage → lcars feedback` as a divergence,
    and the loop then refused the only drive that could ever write another
    `stage_done`. That hold could never clear — the stall this row is named
    after, built by the session written to stop it.
    """
    claimed = row["state"].get("stage")
    if not isinstance(claimed, str) or record["done"] != claimed:
        return None
    if sent_back_without_an_event(mission_dir, claimed):
        return None
    return (f"state.json CLAIMS stage={claimed}; events.jsonl RECORDS stage_done "
            f"{claimed}, which the producer only writes once the stage pointer has "
            "already moved off it, and no `lcars feedback` send-back explains it "
            "(no feedback.md). The claim and the record disagree and this verb "
            "reports the divergence rather than picking a side — a human "
            "reconciles it; this run cannot")


def _in_flight_veto(record, mission_dir):
    """A stage the RECORD says is running, CORROBORATED BY A LIVE PROCESS.

    ⛔ THE CORROBORATION IS NOT OPTIONAL AND IT IS WHY THIS CANNOT STALL A RUN.
    The first version held on the record alone. A stage killed hard — SIGKILL on
    the driver — writes no `error`, no `gate` and no `paused`, so its
    `stage_start` stays unterminated FOR EVER, and a hold on the record alone
    would have parked that Mission permanently. That is the stall this row is
    named after, built by the session written to stop it. So the hold needs a
    live process too, and when the process goes the hold lifts on the very next
    call, because nothing is remembered between calls.

    WHY IT IS STILL WORTH HAVING, and it is S312's own measured fault: `next`
    asks `driver_live`, which knows only the pid the ECH itself recorded in
    `autopilot.json`. A Mission advanced by `lcars respond … answer`, by
    `drive --step`, or by a delegate starts its own driver OUTSIDE that ledger
    and writes the MISSION's own `driver.lock`. The ECH's recorded pid is then a
    dead intermediate while a live worker holds the Mission, and `next` offers a
    drive straight into it. That is the worker fence, and this is the narrow,
    corroborated case where the board can see it.
    """
    running = record["inFlight"]
    if not running:
        return None
    pid = driver_pid(Path(mission_dir))
    if pid is None:
        return None
    return (f"events.jsonl records stage_start {running} with no event ending it, and "
            f"the Mission's own drive lock is held by a LIVE process (pid {pid}) — a "
            "stage is in flight whatever the ECH's own driver table says, and starting "
            "a second one writes Mission state under a running worker")


def record_incomplete(record, mission_dir):
    """→ a NOTE when the record says a stage started and nothing holds the
    Mission now. THE OTHER HALF OF THE SAME FACT, and it is a report rather than
    a hold: a stage that died without writing its end leaves exactly this shape,
    and re-driving the Mission is the correct move, not a refusal. Saying
    nothing would be the sixth instance of this row's own class — the factory
    capturing the signal that explains a failure and discarding it."""
    running = record["inFlight"]
    if not running or driver_pid(Path(mission_dir)) is not None:
        return None
    return (f"RECORD INCOMPLETE: events.jsonl records stage_start {running} with no "
            "event ending it, and nothing holds this Mission now — that stage ended "
            "without recording how")


def _gate_veto(mid, row, pending):
    if row["state"].get("awaitingHuman") is True:
        kind = str((pending or {}).get("kind") or "a question")
        return (f"Mission {mid} is behind an awaitingHuman gate ({kind}) — the "
                "gate names its owner and this verb never crosses one")
    return None


def _paused_veto(mid, row, mission_dir):
    if row["state"].get("paused") is True or (Path(mission_dir) / "xo-stop").exists():
        return (f"Mission {mid} is paused or stood down by Number One — a "
                "deliberate stop is not a stall")
    return None


def _driver_veto(mid, mission_dir):
    """⛔ THE WORKER FENCE WITHOUT THE RECORD'S HALF, AND IT IS NOT A DUPLICATE
    OF `build_plan`'s OLDER ARM — MEASURED.

    S466's own tester ablated this guard and NOTHING reddened, which is the
    definition of an unproven guard. The reason was that its answer was filed
    under kind `held`, which `HOLD_KINDS` excludes, so the loop never consumed
    it and only one unasserted report line changed. That was wrong, and the
    measurement that proves it is `driver_live` (ech.sh:1635): it reads
    `drivers.<id>.pid` out of `autopilot.json` — THE ECH'S OWN driver table —
    and nothing in `build_plan` has ever read the MISSION's own
    `driver.lock/pid`. So a Mission held by a live worker the ECH did not start
    (a `--step` resume, `lcars respond … answer`, a delegate's own drive) has no
    older arm at all, and `next` offers a drive straight into it.

    `_in_flight_veto` catches that case ONLY when the record also shows an
    unterminated `stage_start`. This one is the other half, and it now carries
    the `in-flight` kind so the loop actually consumes it — same fact, same way
    out (a pid exiting), reported in its own words.
    """
    pid = driver_pid(Path(mission_dir))
    if pid is not None:
        return (f"Mission {mid} already has a live recorded driver of its own "
                f"(driver.lock holds pid {pid}, which the ECH's own driver table "
                "does not know about) — it is moving, and a second pair of hands is "
                "the failure, not the repair. What settles it is that process "
                "exiting")
    return None


def _question_veto(job, mid):
    for key, question in sorted((job.get("questions") or {}).items()):
        if not isinstance(question, dict) or question.get("answeredAt") \
                or question.get("withdrawnAt"):
            continue
        if (question.get("mission") or "-") != mid:
            continue
        return (f"Mission {mid} is parked on an open question "
                f"[{question.get('id') or key}] — the captain owns it")
    return None


def derive(root):
    """THE WHOLE ANSWER, FROM DISK, AS A VALUE. Holds nothing; writes nothing."""
    root = Path(root)
    job = read(root / "autopilot.json")
    board = records(root, job)
    graph, problems = declared_graph(job)
    scope = [c for c in (job.get("scope") or []) if isinstance(c, str)]
    blocked_graph = unresolvable(graph, scope)
    members = chunk_of(job, board, graph)
    startable, held, divergent, finished, outside = [], [], [], [], []
    # ⛔ THE RUN'S OWN BOUNDARY. `--scope` is the captain's narrowing and
    # `build_plan` iterates exactly it, so a chunk outside it is one THIS RUN
    # cannot act on at all. The first version offered such a chunk as
    # `file <chunk>` STARTABLE while the loop could never print it — the verb
    # and the one surface a seat reads disagreeing about the same board.
    # Empty scope means "no narrowing recorded", not "nothing is in scope":
    # `build_plan` already refuses a run with no scope before it gets here.
    in_scope = set(scope)

    for cid in sorted(set(scope) | set(graph) | set(members)):
        mids = members.get(cid) or []
        root_id = root_mission(job, cid)
        if root_id and root_id not in mids:
            mids = [root_id] + mids
        if in_scope and cid not in in_scope:
            outside.append({"chunk": cid, "mission": (mids[0] if mids else "-"),
                            "why": f"chunk {cid} is declared in this run's work order "
                                   "but is NOT in its recorded scope, so this run "
                                   "neither starts nor advances it. It is reported "
                                   "here so the narrowing is visible; it is never "
                                   "held against the chunks that declare it"})
            continue
        if cid in blocked_graph:
            # ⚠ IT HOLDS THE MISSIONS, NOT JUST THE CHUNK. The first version
            # recorded one chunk-level row with mission `-`, so the loop's hold
            # set was EMPTY for it and `next` went on offering a drive on a
            # chunk whose recorded start order cannot be derived at all. A hold
            # nothing can key on is the signal-composed-but-not-delivered
            # defect in miniature.
            why = (f"chunk {cid} cannot be ordered: {blocked_graph[cid]}. A "
                   f"recorded order this verb cannot read is REPAIRED BY A HUMAN, "
                   f"never worked around — repair {GRAPH_FILE}")
            # ⛔ IT NEVER STRANDS FINISHED WORK. A hold is about STARTING, and
            # a Mission at `verify` has already been built — its gate is the
            # captain's review. Holding it would leave completed work with no
            # offered action at all, which is the stall this row exists to
            # stop, so only DRIVABLE stages are implicated.
            implicated = [mid for mid in mids
                          if (board.get(mid) or {}).get("kind") == "live"
                          and board[mid]["state"].get("stage") in DRIVABLE]
            for mid in implicated or ["-"]:
                held.append({"kind": "graph-unreadable", "chunk": cid,
                             "mission": mid, "why": why})
            continue
        dependency = _dependency_veto(job, board, cid, graph, in_scope)
        narrowed = dependencies_outside_scope(cid, graph, in_scope)
        if not mids:
            if dependency:
                held.append({"kind": dependency[0], "chunk": cid, "mission": "-",
                             "why": join_notes(dependency[1], narrowed)})
            else:
                startable.append({"action": "file", "chunk": cid, "mission": "-",
                                  "why": join_notes(
                                      f"chunk {cid} is not filed yet and every "
                                      "declared dependency this run owns is "
                                      "satisfied", narrowed)})
            continue
        for mid in mids:
            row = board.get(mid)
            if row is None:
                held.append({"kind": "no-record", "chunk": cid, "mission": mid,
                             "why": f"chunk {cid} names Mission {mid}, which has no "
                                    "record on the board"})
                continue
            if row["kind"] == "retired":
                finished.append({"chunk": cid, "mission": mid,
                                 "why": f"retired: {row['reason']}"})
                continue
            if row["kind"] == "broken":
                held.append({"kind": "broken-record", "chunk": cid, "mission": mid,
                             "why": f"Mission {mid} is BROKEN on the board "
                                    f"({row['reason']}) — a record is repaired by a "
                                    "human, never started"})
                continue
            stage = row["state"].get("stage")
            if stage == "done":
                finished.append({"chunk": cid, "mission": mid, "why": "at done"})
                continue
            mission_dir = root / "missions" / mid
            record = recorded(mission_dir)
            pending = {}
            if (mission_dir / "pending.json").exists():
                try:
                    pending = read(mission_dir / "pending.json")
                except (OSError, ValueError):
                    pending = {}
            # ⛔ THE GAP IS REPORTED ON EVERY ROW, NOT JUST THE STARTABLE ONES.
            # The first version computed `recorded()`'s `broken` count and the
            # incomplete-record note and then attached them ONLY on the
            # startable branches, so a HELD Mission's unreadable
            # `events.jsonl` lines were measured and thrown away — this row's
            # own class, inside the file whose docstring quotes the rule. They
            # are computed once here and carried into every branch below.
            extra = join_notes(
                wave_position(mission_dir),
                record_incomplete(record, mission_dir),
                sent_back_without_an_event(mission_dir, row["state"].get("stage"))
                if record["done"] == row["state"].get("stage") else None,
                (f"{record['broken']} unreadable events.jsonl line(s) — the record "
                 "is incomplete and that is a gap, not a pass")
                if record["broken"] else None)
            divergence = _divergence_veto(mid, row, record, mission_dir)
            if divergence:
                divergent.append({"chunk": cid, "mission": mid,
                                  "why": join_notes(divergence, extra)})
                continue
            # ⚠ EACH VETO CARRIES ITS OWN KIND. The first version derived the
            # kind by comparing the winning sentence back against the vetoes'
            # return values, which is the inference-over-record mistake
            # ORCHESTRATION.md's pre-flight names: the producer here is this
            # very loop, so it records which guard fired instead of working it
            # out again from the text afterwards.
            reason = kind = None
            for candidate, candidate_kind in (
                    (_paused_veto(mid, row, mission_dir), "held"),
                    (_gate_veto(mid, row, pending), "held"),
                    (_question_veto(job, mid), "held"),
                    (_in_flight_veto(record, mission_dir), "in-flight"),
                    # ⛔ `in-flight`, NOT `held` — see `_driver_veto`. Its old
                    # `held` kind is excluded from HOLD_KINDS, so the loop never
                    # consumed it and ablating the guard reddened nothing.
                    (_driver_veto(mid, mission_dir), "in-flight"),
                    # ⛔ THE SAME RULE, FOR THE SAME REASON: a declared
                    # dependency gates STARTING work, never reviewing work that
                    # is already built. At `verify` it is not applied, so a
                    # chunk driven ahead of its foundation still reaches the
                    # captain's gate instead of vanishing off the board.
                    ((dependency[1] if stage in DRIVABLE else None)
                     if dependency else None,
                     dependency[0] if dependency else "wait-dependency")):
                if candidate:
                    reason, kind = candidate, candidate_kind
                    break
            if reason:
                held.append({"kind": kind, "chunk": cid, "mission": mid,
                             "why": join_notes(reason, narrowed, extra)})
                continue
            if stage == "verify":
                startable.append({
                    "action": "verify-gate", "chunk": cid, "mission": mid,
                    "why": join_notes(f"chunk {cid} reached the Verify gate — Number "
                                      "One, then the live check", narrowed, extra)})
            elif stage in DRIVABLE:
                startable.append({
                    "action": "drive", "chunk": cid, "mission": mid,
                    "why": join_notes(f"chunk {cid} is at {stage} with no driver in "
                                      "flight, no gate and every declared dependency "
                                      "this run owns satisfied", narrowed, extra)})
            else:
                held.append({"kind": "unsupported-stage", "chunk": cid, "mission": mid,
                             "why": join_notes(f"Mission {mid} records stage={stage!r}, "
                                               "which is not a stage anything can be "
                                               "driven from", extra)})
    return {"root": str(root), "scope": scope, "graph": graph,
            "problems": problems, "startable": startable, "held": held,
            "divergent": divergent, "finished": finished, "outside": outside}


def account(answer):
    """⛔ EVERY CHUNK IN SCOPE LANDS IN EXACTLY ONE BUCKET WITH A REASON.

    An absence of evidence is a RED, not a pass. A chunk that reached neither
    bucket is a hole in this derivation, and a scheduler quietly dropping a
    chunk is indistinguishable from a chunk that is genuinely not startable —
    which is the exact confusion this row exists to stop.
    """
    # `outside` is deliberately NOT in this set: every row in it is a chunk
    # recorded scope does not contain, so it could never answer for one that is.
    seen = {row["chunk"] for bucket in ("startable", "held", "divergent", "finished")
            for row in answer[bucket]}
    return sorted(set(answer["scope"]) - seen)


def render(answer, stream=sys.stdout):
    """The readout. NO TIMESTAMP ANYWHERE, so two calls are byte-identical."""
    def line(value):
        print(sanitise(value), file=stream)

    for problem in answer["problems"]:
        line(f"WORK ORDER PROBLEM: {problem}")
    line(f"STARTABLE ({len(answer['startable'])})")
    for row in answer["startable"]:
        print("  " + columns(row["action"], row["chunk"], row["mission"],
                             row["why"]), file=stream)
    if not answer["startable"]:
        line("  nothing is startable right now. Every chunk in recorded scope is "
             "named below with its reason; this verb does not invent work.")
    line(f"NOT STARTABLE ({len(answer['held'])})")
    for row in answer["held"]:
        print("  " + columns(row["kind"], row["chunk"], row["mission"],
                             row["why"]), file=stream)
    if not answer["held"]:
        line("  none")
    line(f"DIVERGENCE ({len(answer['divergent'])})")
    for row in answer["divergent"]:
        print("  " + columns(row["chunk"], row["mission"], row["why"]), file=stream)
    if not answer["divergent"]:
        line("  none — every Mission's claim and record agree")
    line(f"FINISHED ({len(answer['finished'])})")
    for row in answer["finished"]:
        print("  " + columns(row["chunk"], row["mission"], row["why"]), file=stream)
    if not answer["finished"]:
        line("  none")
    # ⛔ ITS OWN SECTION, BECAUSE IT IS NEITHER STARTABLE NOR HELD. A chunk this
    # run's `--scope` does not name is work the run does not own; the first
    # version printed it as `file <chunk>` STARTABLE, which the loop could never
    # offer, so the verb and the plan disagreed about the same board.
    line(f"OUT OF SCOPE ({len(answer['outside'])})")
    for row in answer["outside"]:
        print("  " + columns(row["chunk"], row["mission"], row["why"]), file=stream)
    if not answer["outside"]:
        line("  none — every chunk the work order declares is in this run's scope")
    missing = account(answer)
    if missing:
        line("ACCOUNTING RED: these chunks are in recorded scope and reached no "
             "bucket at all, so this verb cannot say anything about them: "
             + ", ".join(missing))
    line("DERIVED FROM DISK THIS CALL: autopilot.json (scope, workOrder.fields.chunks, "
         "questions, drivers), each Mission's state.json (the claim), events.jsonl "
         "(the record), pending.json, waves.json. Nothing was remembered and nothing "
         "was written.")


# --- what the LOOP consumes. THE ANSWER HAS TO ARRIVE, NOT JUST BE COMPOSED. -
#
# ⛔ A SIGNAL COMPOSED AND NOT DELIVERED IS THE DEFECT WEARING A HAT — S465 paid
# a full tester cycle for exactly that, writing "Captain required" to a file
# whose only reader was unreachable in the scenario the session was written for.
# So `build_plan` CONSUMES this stream: `hold` rows name the Mission ids the
# loop must not offer, and `line` rows are plan rows it prints verbatim.
#
# ONLY THE CAUSES THIS SESSION ADDS ARE HELD HERE — the declared dependency (in
# its two forms), the claim/record divergence, a stage in flight per the record
# or under the Mission's own live driver, and a recorded order that cannot be
# read at all. Every other veto above already has its own, older handling in
# `build_plan` (its gate, question and done arms), and duplicating those would
# change the loop's behaviour on boards this session has no business touching.
#
# ⛔ EACH KIND IS ITS OWN PLAN KIND, AND THAT IS NOT COSMETIC. The first version
# emitted `wait-dependency` for ALL of them, so an in-flight hold was announced
# as `NEXT: wait-dependency c-one` and told "WHAT SETTLES IT: the chunk reaching
# done" when what settles it is a pid exiting, and an unreadable graph was told
# the run was "waiting on work that is already in flight or already gated" when
# it was waiting on a human to repair a file nothing named. A hold whose way out
# lies is the same defect as a hold that is wrong.
HOLD_KINDS = ("wait-dependency", "dependency-unreachable", "in-flight",
              "graph-unreadable")


def plan_arg(item):
    """THE ONE RULE FOR WHAT A PLAN ROW NAMES, stated here because the first
    version had two: held rows carried the CHUNK id and divergence rows the
    MISSION id, so the same surface meant different things on adjacent lines.

    A plan row names the MISSION the hold is about. A chunk with no Mission
    filed yet has no Mission id to name, so — and only then — it names the
    chunk. Either way the reason text names the chunk explicitly, so the row is
    never ambiguous about which chunk it is about.
    """
    mission = item.get("mission") or "-"
    return mission if mission != "-" else item["chunk"]


def plan_lines(answer, stream=sys.stdout):
    def row(*fields):
        print(columns(*fields), file=stream)

    said = set()
    for item in answer["divergent"]:
        row("hold", item["mission"])
        row("line", "divergence", plan_arg(item), item["why"])
    for item in answer["held"]:
        if item["kind"] not in HOLD_KINDS:
            continue
        if item["mission"] != "-":
            row("hold", item["mission"])
        else:
            # ⚠ AN UNFILED CHUNK IS HELD BY ITS CHUNK ID, because there is no
            # Mission id to hold it by yet and `build_plan`'s `file` arm runs
            # BEFORE its per-Mission arm. Without this the loop printed `file`
            # for a chunk and the reason it must wait on the very next line —
            # the one surface a seat reads for its next move contradicting
            # itself. Filing is not free: it runs the Align/Research grill and
            # produces a plan premised on a foundation that has not landed.
            row("hold-chunk", item["chunk"])
        key = (item["kind"], item["chunk"], item["mission"])
        if key in said:
            continue
        said.add(key)
        row("line", item["kind"], plan_arg(item), item["why"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("what", nargs="?", default="report",
                        choices=("report", "plan-lines"))
    args = parser.parse_args(argv)
    try:
        answer = derive(args.root)
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"lcars ech: startable: {error}", file=sys.stderr)
        return 1
    if args.what == "plan-lines":
        plan_lines(answer)
    else:
        render(answer)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
