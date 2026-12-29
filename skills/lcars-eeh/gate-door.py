"""The ONE text that names what actually clears a gate — or says nothing does.

WHY THIS FILE EXISTS (S456, row 62). On the night of 2026-12-22 a Validate scope
gate was described by every surface that offered a next step — the ECH authority
refusal, the Mission's own `pending.json`, `respond.sh show`, the captain's
`lcars answer` inbox and the progress alarms — and all of them named
`respond.sh answer`, which the escalation check in `work-order.py` refuses for
`escalationType=scope`. The door that WORKS, `run.sh validate-advance`, was named
nowhere. Three seats spent a run each on the refused command and seven chunks sat
parked for about nine hours. A refusal that names a cure which cannot work is
worse than one that names none: it buys a confident wrong answer.

SO THE TEXT LIVES HERE, ONCE. Several languages have to print it (the python
refusal, bash's `validate-pause` and `respond.sh show`, `answer.sh`'s inbox rows,
`watch-progress.py`'s alarms, the stage docs), and copies of a command line is
exactly how the WRONG remedy came to live in five places at once.

    gate-door.py remedy  <mission>                  the Validate scope cure
    gate-door.py cure    <mission> <kind> <stage>   the cure for ANY gate
    gate-door.py line    <mission> <kind> <stage>   the same, as ONE line

WHAT IT IS NOT. Nothing here authorises anything. A genuine scope question is
still the captain's and the escalation refusal is unchanged. What changed is that
the surfaces now say what is true.

AND IT REFUSES TO INVENT A CURE. A `scope` gate that is NOT at `validate` has no
agent-runnable command that clears it (see `blocked()`), and this file says so in
those words rather than reaching for the nearest command — which is the fault
S456 exists to fix, and inventing a cure for the other four refused types, or for
a scope gate at another stage, would be that same fault pointing the other way.
"""
import sys

# The four literal headings `cmd_validate_advance` greps for, in the order a plan
# file reads top to bottom, so a seat can check its own file against this list.
HEADINGS = ("# Validated Plan", "## Synthesis", "## Decisions", "## Rationale")

# WHO `respond.sh answer` REALLY FAILS FOR, stated accurately (S456 fix round 1,
# D5). The first draft of this file said it "cannot clear a scope gate for ANY
# caller, the captain included", and three documents repeated it. That is FALSE
# and a fresh tester refuted it on the box: `anonymous()` returns BEFORE
# `check()` ever runs, so the captain at a REAL TERMINAL, carrying no ECH
# identity, against a `merge_policy: wait` order whose binding matches, gets
# rc=0 and the gate cleared. Telling him his own working path cannot work is the
# same class of error as naming a command that cannot run.
WHO = ("`respond.sh answer` cannot clear a scope gate for any ECH or any seat. "
       "It works for the captain ONLY at a real terminal, with no ECH identity "
       "in the environment, against a `merge_policy: wait` work order — not "
       "from a script, a seat or the Hologram.")


def command(mission, plan="<plan.md>"):
    """The runnable command line, with the Mission already substituted."""
    return ("lcars-ech exec lcars-run/run.sh validate-advance "
            f"--mission {mission} --plan {plan}")


def remedy(mission):
    """The Validate scope gate's cure: the command, what its file must carry,
    and what it clears. Multi-line on purpose — a seat reads this and types it."""
    return "\n".join((
        "THE GATE IS NOT THE ARGUMENT. The question is still the captain's to "
        "answer; what clears the gate is DELIVERING THE SYNTHESIS that folds "
        "his answer in, not winning the right to record it. So once you have "
        "his answer, run this — not the answer verb:",
        "  " + command(mission),
        "The plan file must carry these four headings, literally and exactly: "
        + ", ".join(f"`{heading}`" for heading in HEADINGS) + ".",
        "That clears BOTH records for this gate — the Mission's pending.json "
        "and the run-level question raised against it.",
        WHO,
    ))


def blocked(mission, stage):
    """A `scope` gate that is NOT a Validate gate.

    MEASURED, S456 fix round 1 (D3): `run.sh` writes `escalationType=scope` at
    `stage=implement` too, on the full-suite proof-scope refusal
    (`FULL_SUITE_SCOPE_REFUSAL`). That gate's own recorded summary tells the
    reader to "answer this gate to resume the Mission" — and the escalation check
    refuses exactly that, because the type is `scope`. So on this path the
    original fault is still live.

    THIS FUNCTION DOES NOT INVENT A DOOR FOR IT. `validate-advance` is NOT its
    door: it requires `stage=validate` and would refuse. `correct-ticket` repairs
    the proof scope the diagnosis names but does NOT clear `awaitingHuman` or
    remove `pending.json` — it writes the correction receipt and nothing else.
    There is, today, no agent-runnable command that clears a scope gate outside
    Validate, and saying so plainly is the only honest output. Naming a command
    that would be refused is the defect this file exists to remove.
    """
    return "\n".join((
        f"THIS IS A `scope` GATE AT STAGE `{stage}`, NOT A VALIDATE GATE, and it "
        "has NO agent-runnable cure. Do not guess one:",
        f"  `validate-advance` is NOT its door — it requires stage `validate` "
        f"and refuses at `{stage}`.",
        "  `correct-ticket` repairs a refused proof scope when the diagnosis "
        "names one, but it does NOT clear this gate — it writes the correction "
        "receipt and leaves `awaitingHuman` set.",
        WHO,
        "Read this gate's recorded `technicalDetail` for the diagnosis, make "
        f"the correction it names, and then STOP AND ASK — clearing a `scope` "
        f"gate at `{stage}` is the captain's, and no command here does it for "
        "you. Mission: " + mission,
    ))


def cure(mission, kind="", stage="", respond_command=""):
    """The cure for ANY gate, so every surface asks one question of one file.

    A non-scope gate keeps the answer verb, which is CORRECT for it: `cap`,
    `regression`, `environment` and a verify-stage send-back are all gates a work
    order may clear. Only `scope` is refused, and only `scope` is rerouted here.
    """
    if kind == "scope":
        return remedy(mission) if stage == "validate" else blocked(mission, stage)
    if respond_command:
        return "Answer with:\n  " + respond_command
    return ("Answer with:\n  lcars-ech exec lcars-respond/respond.sh answer "
            f"--mission {mission} --answer \"<your answer>\"")


# The sentinel a one-line caller tests for before prefixing its output with
# "Run:". It is part of this file's contract with `answer.sh` and
# `watch-progress.py`: a row that has no command must not be introduced as one.
NO_CURE = "NO RUNNABLE CURE"


def line(mission, kind="", stage="", respond_command=""):
    """ONE line, for a row in the captain's inbox or an alarm's `Clear it:`.

    The inbox prints one command per card. For a Validate scope gate that is the
    real command; for any other scope gate it is an explicit statement that there
    is none, because an inbox row that prints a refused command is precisely what
    the captain followed from his phone (F64).
    """
    if kind == "scope":
        if stage == "validate":
            return command(mission)
        return (f"{NO_CURE} — `scope` gate at `{stage}`; the answer verb "
                "is refused and `validate-advance` does not apply. Read its "
                "technicalDetail, correct what it names, then ask the captain.")
    if respond_command:
        return respond_command
    return ("lcars-ech exec lcars-respond/respond.sh answer "
            f"--mission {mission} --answer \"<your answer>\"")


if __name__ == "__main__":
    mode = sys.argv[1:2]
    if mode == ["remedy"]:
        print(remedy(sys.argv[2]))
    elif mode == ["command"]:
        print(command(*sys.argv[2:]))
    elif mode == ["cure"]:
        print(cure(*sys.argv[2:]))
    elif mode == ["line"]:
        print(line(*sys.argv[2:]))
    else:
        raise SystemExit("gate-door.py remedy|command|cure|line <mission> "
                         "[kind] [stage] [respond-command]")
