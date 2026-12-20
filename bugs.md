# S429 inherited defects

Baseline: `8669b52` on `fix/ech-walks-in`, before the S429 changes.
No live application repository was used. Evidence is in `.s402/s429-*.log`.

## INHERITED: implement-tdd still runs as repo-write

The unified worker receives `repo-write`. The worker-worktree fence is not a
hard sandbox against a determined worker, including writes to reachable Mission
records. This is the known, ledgered authority gap identified in the S429 work
order. It is explicitly OUT OF SCOPE here. The toolset, delegation limit,
worktree fence and proof-scope authority are unchanged.

## INHERITED: git commit errors remain warning-only

`commit_ticket` still converts a failing `git commit` into `COMMIT_NOTE` and
continues to record `HEAD`. S429 makes failure to write that record fatal, as
requested; it does not change this separate commit-command policy. Whether all
downstream proof gates reject such a failure was not established in this
session. The new door proves commit existence and Mission-branch reachability,
not that the recorded object contains a particular implementation.

## INHERITED: direct implement-ticket re-entry checks the wrong checkout

With an existing `.commit-base`, `cmd_implement_ticket` invokes
`work-order.py reopen` before entering the ticket's isolated worktree.
Releasing an otherwise valid parked ticket and directly invoking
`implement-ticket` from the captain checkout can therefore refuse with:

```
work order refused: re-open on the Mission branch tip, not another checkout
```

Observed in S429's disposable two-package fixture. Resuming through `implement`
works: the wave driver resets its transient ticket records before dispatch.
The S429 release control uses that normal stage driver. No reopen/immutability
rule was changed.

## INHERITED: ticket-park regression equipment is not worktree-compatible

Both unchanged HEAD and S429 report **6 passed, 4 failed, 1 error** for
`bash tests/ticket-park.test.sh`. The default mutation run does not start because
its prerequisite controls fail. Failure names:

- `test_answer_wrapper_and_omission_never_block`
- `test_committed_ticket_has_no_defer_exit`
- `test_lifetime_survives_answer_and_redrive`
- `test_named_exits_resolve`
- `test_change_records_and_retry_after_fix` (**ERROR**, missing `.git/fixed-retry`)

The fixture's plan omits the declared file surface now required by reopen.
Its worker also assumes `.git` is a directory in its cwd; linked worktrees have
a `.git` file. Do not loosen either production rule to satisfy this equipment.

Baseline reproduction used a disposable `git archive 8669b52 skills` extraction
and `LCARS_PARK_SKILLS=<extraction>/skills bash tests/ticket-park.test.sh`.
Evidence: `.s402/s429-baseline-ticket-park.log` and
`.s402/s429-ticket-park.log`.

## INHERITED: unified-implementer regression equipment has 18 failures

Both unchanged HEAD and S429 report **63 passed, 18 failed** for
`bash tests/unified-implementer.test.sh`. Identical failure names:

- `3a. exhaustion should exit 0`
- `3c. awaitingHuman not set`
- `3d. pending.json missing or lacks the verdict`
- `3e. ticket_flagged missing`
- `3f. no respond pointer`
- `3g. resume failed`
- `3h. answers.json not fed to the resumed worker`
- `3i. last gate verdict missing from the resumed prompt`
- `6a. re-run failed`
- `6b. spawn count 1 (wanted 2 - stale-contract reuse?)`
- `6c. no second flip_flop_pass`
- `6d. branch tip unchanged after the re-run`
- `8c. re-entry failed`
- `8d. re-entry count restarted`
- `8e. wrong sessions after re-entry`
- `9c. no sessions=3 on the exhaustion flag`
- `13c. stopped-test ticket did not park honestly`
- `14b. generated Node bundle is missing or incorrect`

Observed causes include a waves fixture whose shape makes `defer-ticket.py`
raise `TypeError: string indices must be integers, not 'str'`, direct re-entry
without the required declared surface, and checking for a generated bundle in
the primary checkout instead of the worker's isolated tree.

Baseline reproduction used
`LCARS_RUN_SCRIPT=<extraction>/skills/lcars-run/run.sh bash tests/unified-implementer.test.sh`.
Evidence: `.s402/s429-baseline-unified-implementer.log` and
`.s402/s429-unified-implementer.log`.

## INHERITED: worker-adapter test label executes a command substitution

`tests/worker-adapter.test.sh` prints `create: command not found` because its
N6b double-quoted description contains unescaped backticks around `create`.
All **109 controls pass**, including all seven S423 worker-worktree fence
controls. This is a label defect, not permission to change the fence.
