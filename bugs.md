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

## S431 inherited-defect ledger (baseline `88cd9da`)

S431 changes ruling delivery, explicit drop settlement, gate guidance and answer
recording/matching. It does not repair the inherited S429/S430 execution or
proof paths below. No application repo or real AI worker was used.

### Unified Implement equipment: 18 unchanged failing assertion identifiers

**CORRECTED AFTER THE FACT.** When S431 was built the checkout measured
**32 passed, 49 failed**, and this section was written against that. Those 31
extra failures were NOT inherited: they were a regression S430 shipped, closed
in `f575910`. On the repaired tree the suite measures **63 passed, 18 failed**
both before and after S431. The ordered sets of failing identifiers were
compared, not just totals; S431 introduces no new failures and makes none pass.
Evidence: `.s402/s431-unified-before.log`, `.s402/s431-unified-after.log` (taken
on the contaminated tree) and the post-fix re-measurement in the chain log.

**None of the eight requested section-3 assertions moved:** 3a, 3c, 3d, 3e,
3f, 3g, 3h and 3i still fail. The suite itself was not edited.

Inherited blockers observed in its retained fixtures:

- ~~The declared-edits gate reports `proof scope refused: string indices must be
  integers, not 'str'`.~~ **CLOSED in `f575910`.** This was S430's regression,
  not an inherited blocker: one reader was taught an object-wrapped plan shape
  that no other reader learned. Settled by counting the corpus — 181 real
  mission plans are bare lists, zero are object-wrapped, and all 117 wrapped
  files are hand-written fixtures. The readers now agree on the product shape.
- ~~Exhaustion's `defer-ticket.py` reader iterates an object-wrapped waves
  fixture as though it were a list, raising `TypeError`.~~ **CLOSED in
  `f575910`,** same cause.
- Direct re-entry reaches S429's already-ledgered wrong-checkout refusal:
  `re-open on the Mission branch tip, not another checkout`. The resumed worker
  is never hired, so assertions about its fourth captured prompt cannot pass.

Complete failing names (before and after):

- `1a. implement driver failed`
- `1b. spawn roles wrong`
- `1d. branch tip commit wrong`
- `1e. stage did not reach verify`
- `1g. flip_flop_pass event missing`
- `1h. ticket_test_edits event missing`
- `1i. ticket_green missing`
- `1j. proof-tests.sha256 missing`
- `1k. ticket_green detail carries a count`
- `1m. no sessions=1 in the ticket_green data`
- `1n. no iterations=2 in the ticket_green data`
- `1o. terminal echo still quotes a count`
- `2a. expected green after one bounce`
- `2b. session count 3 (wanted 2)`
- `2c. second prompt lacks the gate-signal block`
- `2e. no ticket_green after retry`
- `2f. stale gate-signal.txt left after green`
- `2g. wrong 2-hire green detail`
- `2h. no sessions=2`
- `2i. no iterations=1`
- `3a. exhaustion should exit 0`
- `3c. awaitingHuman not set`
- `3d. pending.json missing or lacks the verdict`
- `3e. ticket_flagged missing`
- `3f. no respond pointer`
- `3g. resume failed`
- `3h. answers.json not fed to the resumed worker`
- `3i. last gate verdict missing from the resumed prompt`
- `4a. logged bug failed`
- `4d. test-edits.json missing the declared edit`
- `6-pre. first build failed`
- `6a. re-run failed`
- `6b. spawn count 3 (wanted 2 - stale-contract reuse?)`
- `6c. no second flip_flop_pass`
- `6d. branch tip unchanged after the re-run`
- `7-pre. selfheal-feedback run failed`
- `8c. re-entry failed`
- `8d. re-entry count restarted`
- `8e. wrong sessions after re-entry`
- `9c. no sessions=3 on the exhaustion flag`
- `11c. expected two worker sessions, got 3`
- `11e. Python retry did not pass`
- `12b. Python happy path failed`
- `12e. Python proof did not establish the expected scoped red/green`
- `13b. stopped Python file was not identified by the real proof gate`
- `13c. stopped-test ticket did not park honestly`
- `14a. Node build path failed`
- `14b. generated Node bundle is missing or incorrect`
- `14c. Node flip-flop did not rebuild both sides`

### Saved-answer regression fixtures omit the required driving seat

The selected ceiling/release/saved-answer controls measure **13 passed, 2 failed**.
Both failures reproduce against untouched `88cd9da` skill sources:

- `test_driver_consumes_recorded_answer_instead_of_asking_again`
- `test_unrelated_answer_cannot_clear_gate_and_reason_is_one_line`

Both stop at `THE FIRST HOLOGRAM NEVER BUILDS: M0 has no open driving sub-ECH`,
before the matcher. Evidence: `.s402/s431-ceiling-authority-match.log` and
`.s402/s431-baseline-authority-match.log`. S431 updates the latter test's expected
report wording, not its staffing or the production authority rule.

### S430's previously documented proof residuals remain outside S431

S430's commit records that assertion weakening without reducing the executed
count is not detected, a deliberately accepted limitation already described in
`CONTEXT.md`. It also records that Vitest `if(false)` / early-return refusals can
say "could not measure" instead of naming the unexecuted file. Neither residual
was re-measured or changed in S431. The declared-edits purpose, correction
immutability, proof gates, worker fence and merge authority remain intact.
