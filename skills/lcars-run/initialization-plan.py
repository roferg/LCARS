"""Reject known unwaivable proof declarations before a plan is persisted."""
import json
import re
import shlex
import sys


def check(plan, mission_id, run_script):
    scaffold = plan[0]["id"]
    offenders = []
    for ticket in plan[1:]:
        if ticket.get("flipFlop") == "not-applicable":
            offenders.append((ticket["id"], 'declares flipFlop "not-applicable"'))
            continue
        text = json.dumps([ticket.get(key, "") for key in
                           ("title", "description", "acceptanceCriteria")])
        browser_only = ticket.get("estimatedNewLoc") == 0 and re.search(
            r"playwright|browser[ -](?:journey|test|smoke)|\be2e\b|end.to.end",
            text, re.IGNORECASE)
        reason = ticket.get("flipFlopReason")
        proof_planned = (ticket.get("flipFlop") == "expected"
                         and isinstance(reason, str) and bool(reason.strip()))
        if browser_only and not proof_planned:
            offenders.append((ticket["id"], "browser-only tests with no product "
                              "edits and no declared red-on-parent proof"))
    if not offenders:
        return 0
    print("lcars run: INITIALIZATION PLAN REFUSED before Plan Review/Schedule/Implement.",
          file=sys.stderr)
    for ticket_id, reason in offenders:
        print(f"  {ticket_id}: {reason}; it cannot waive the flip-flop.", file=sys.stderr)
    print(f"  Only the scaffold ticket ({scaffold}) may waive: it creates the test "
          "system. Every later ticket has a runner on its parent and must prove "
          "red on parent, green on tip.", file=sys.stderr)
    print("  Fold the tests into the ticket that changes the behaviour, or split "
          "this work into a follow-on normal mission after initialization. "
          "If browser-only tests genuinely flip, declare flipFlop \"expected\" "
          "and a nonblank flipFlopReason naming what fails on the parent. "
          "Do not merely relabel an unprovable ticket as expected.", file=sys.stderr)
    command = shlex.join(["bash", run_script, "defer-ticket",
                          "--mission", mission_id, "--ticket", offenders[0][0],
                          "--detail", "Move proof to a follow-on mission"])
    print("  Already at Implement only: defer an unlanded leaf with " + command +
          ". defer-ticket is not available at Plan; reshape the candidate plan now.",
          file=sys.stderr)
    return 1


if __name__ == "__main__":
    with open(sys.argv[1]) as source:
        plan = json.load(source)
    sys.exit(check(plan, sys.argv[2], sys.argv[3]))
