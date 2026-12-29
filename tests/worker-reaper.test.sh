#!/usr/bin/env bash
#
# S462 / F68 — ABANDONED WORKERS ARE ORPHANED TO INIT AND NEVER REAPED
#
# MEASURED on the captain's live run, 2026-12-23 19:05Z: two `copilot -p`
# processes, PID 15806 and 32645, ELAPSED 04:40:47 and 04:41:46, PPID 1, cwd
# the target repository's SHARED working tree. No lock file in any live mission
# referenced either pid. They were abandoned when their parent implement-ticket
# moved on and ran four and a half hours producing output nobody could read.
#
# ⚠ THE CENTRAL HAZARD: A REAPER THAT KILLS A LIVE WORKER IS FAR WORSE THAN THE
# ORPHANS IT CLEANS UP. So this suite spends most of its assertions on the
# must-NOT-fire direction, and every one of them is proven on a DISPOSABLE
# target this suite started itself — never on anything it found.
#
# EVERY TARGET IN THIS SUITE IS A `sleep` THIS SUITE SPAWNED, in its own
# session, whose pid it holds. Nothing is ever selected by name or by pattern,
# here or in the code under test.
#
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REAPER="${LCARS_WORKER_REAPER:-$ROOT/skills/lcars-run/worker-reaper.py}"
RUN="${LCARS_RUN_SCRIPT:-$ROOT/skills/lcars-run/run.sh}"
ADAPTER="${LCARS_WORKER_ADAPTER:-$ROOT/skills/lcars-run/worker-adapter.sh}"
test_temp_dir TMP "${TMPDIR:-/tmp}/lcars-worker-reaper.XXXXXX"
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); echo "  ok   $1"; }
bad() { FAIL=$((FAIL+1)); echo "  FAIL $1"; }

[ -f "$REAPER" ] || { echo "  FAIL 0. worker-reaper.py is missing at $REAPER"; exit 1; }

# --- DISPOSABLE TARGETS, and the promise that we only ever kill our own -------
# Every pid this suite starts is appended here. The cleanup trap kills EXACTLY
# these pids and nothing else — never a pattern, never a sweep.
# THE LIST IS A FILE, NOT A VARIABLE, AND THAT IS NOT A STYLE CHOICE. The first
# version kept it in `$OURS` and appended inside spawn_target — which runs in a
# COMMAND SUBSTITUTION, so every pid it recorded was lost in a subshell and the
# cleanup kept a promise it could not keep. MEASURED: three `sleep 300` groups
# survived a run, PPID 1, for their full 300s. On a machine where a climbing
# process count is the early warning that is not cosmetic, and it is the same
# class of defect as F67 — a signal captured and then discarded, committed
# inside the session that exists to end it. A file is the one channel a subshell
# cannot eat.
OURSF="$TMP/ours.pids"
: > "$OURSF"
mine() { printf '%s\n' "$1" >> "$OURSF"; }
cleanup() {
  local p
  while read -r p; do
    [ -n "$p" ] || continue
    kill -KILL "-$p" 2>/dev/null || kill -KILL "$p" 2>/dev/null || true
  done < "$OURSF"
  test_cleanup "$TMP"
}
trap cleanup EXIT

# Start a disposable process-group leader with one child, exactly the shape
# run_worker_hang_guarded produces (perl POSIX::setsid + exec), so a group-kill
# has a tree to reap. Prints the leader pid (== its pgid).
# NOTE: the target's stdout/stderr MUST be redirected away from this function's
# command substitution. A backgrounded process that inherits the `$( )` pipe
# holds it open for its whole life, so `$(spawn_target)` would block for the
# target's full 300s — measured, the first time this suite was run.
spawn_target() {
  perl -e 'use POSIX qw(setsid); eval { setsid(); }; exec @ARGV' -- \
    /bin/sh -c 'sleep 300 & sleep 300' >/dev/null 2>&1 </dev/null &
  local p=$!
  mine "$p"
  # Wait until it really is its own group leader before anyone records it.
  local i
  for i in 1 2 3 4 5 6 7 8 9 10; do
    [ "$(ps -o pgid= -p "$p" 2>/dev/null | tr -d ' ')" = "$p" ] && break
    sleep 0.2
  done
  printf '%s' "$p"
}
alive() { ps -o pid= -p "$1" >/dev/null 2>&1; }

echo "worker-reaper — F68: an orphan dies, a worker with a live reader does not"

# =============================================================================
# 1. THE MUST-NOT-FIRE DIRECTION, FIRST AND AT LENGTH.
# =============================================================================
# 1a. A LIVE READER IS AN ABSOLUTE VETO. This suite's own pid is the reader.
T1="$(spawn_target)"
mkdir -p "$TMP/live"
python3 "$REAPER" register "$TMP/live" "$T1" "$$" "$TMP/live" >/dev/null
OUT1="$(python3 "$REAPER" reap "$TMP/live" 2>&1)"
if alive "$T1"; then
  ok "1a. a worker whose reader is ALIVE is NOT reaped (pid $T1 still running)"
else
  bad "1a. THE REAPER KILLED A LIVE WORKER — pid $T1 is gone. This is the fault."
fi
case "$OUT1" in
  *"THE READER IS ALIVE"*) ok "1b. …and it SAYS WHY it refused, naming the reader" ;;
  *) bad "1b. the refusal reason is missing or unnamed: $OUT1" ;;
esac
case "$OUT1" in
  *"0 worker group(s) reaped"*) ok "1c. …and the count it reports is zero" ;;
  *) bad "1c. the reap count is wrong: $OUT1" ;;
esac

# 1d. PID REUSE. The leader is alive and IS a group leader, but the recorded
# start time does not match — so this pid is NOT the process we started.
mkdir -p "$TMP/reuse"
python3 "$REAPER" register "$TMP/reuse" "$T1" 999999 "$TMP/reuse" >/dev/null
python3 - "$TMP/reuse/.worker.pgid" <<'PY'
import json, sys
p = sys.argv[1]
d = json.load(open(p))
d["leaderStart"] = "Mon Jan  1 00:00:00 1990"
json.dump(d, open(p, "w"))
PY
OUT="$(python3 "$REAPER" reap "$TMP/reuse" 2>&1)"
if alive "$T1"; then
  ok "1d. a pid whose start time does not match the record is NOT reaped (pid reuse)"
else
  bad "1d. the reaper killed a REUSED pid — pid $T1 is gone"
fi
case "$OUT" in
  *"PID HAS BEEN REUSED"*) ok "1e. …and the refusal names pid reuse as the reason" ;;
  *) bad "1e. the pid-reuse refusal is unnamed: $OUT" ;;
esac

# 1f. NOT A GROUP LEADER. A pid that is alive but whose pgid is something else
# was never the group this harness started.
mkdir -p "$TMP/notleader"
CHILD="$(/bin/sh -c 'sleep 300 >/dev/null 2>&1 </dev/null & echo $!' 2>/dev/null)"
mine "$CHILD"
python3 "$REAPER" register "$TMP/notleader" "$CHILD" 999999 "$TMP/notleader" >/dev/null
OUT="$(python3 "$REAPER" reap "$TMP/notleader" 2>&1)"
case "$OUT" in
  *"is NOT the group this harness started"*|*"not the group"*)
    ok "1f. a pid that is not its own group leader is refused, parentage unestablished" ;;
  *) bad "1f. a non-leader pid was not refused on parentage: $OUT" ;;
esac
alive "$CHILD" && ok "1g. …and that process is still running" \
               || bad "1g. the reaper killed a non-leader pid"

# 1h. THE DEGENERATE PGIDS. 1 is init; 0 is "this group"; the reaper's own group
# would take the driver down with it.
for degen in 1 0 -1; do
  mkdir -p "$TMP/degen$degen"
  # `outdir` must be the directory the record actually sits in: the provenance
  # check (fix round 1 / A-2) refuses a MOVED record before anything looks at
  # the pgid, so a fixture that lies about its own location would exercise that
  # refusal instead of the degenerate-pgid one it is here to test.
  python3 - "$TMP/degen$degen/.worker.pgid" "$degen" "$TMP/degen$degen" <<'PY'
import json, sys
json.dump({"magic": "lcars-worker-reaper/1", "pgid": int(sys.argv[2]),
           "leaderStart": "x", "readerPid": 999999, "readerStart": "x",
           "cwd": "/", "outdir": sys.argv[3]}, open(sys.argv[1], "w"))
PY
  OUT="$(python3 "$REAPER" reap "$TMP/degen$degen" 2>&1)"
  case "$OUT" in
    *"not a usable process group"*) ok "1h. pgid $degen is refused as unusable" ;;
    *) bad "1h. pgid $degen was NOT refused: $OUT" ;;
  esac
done
MYPG="$(ps -o pgid= -p $$ | tr -d ' ')"
mkdir -p "$TMP/self"
python3 - "$TMP/self/.worker.pgid" "$MYPG" "$TMP/self" <<'PY'
import json, sys
json.dump({"magic": "lcars-worker-reaper/1", "pgid": int(sys.argv[2]),
           "leaderStart": "x", "readerPid": 999999, "readerStart": "x",
           "cwd": "/", "outdir": sys.argv[3]}, open(sys.argv[1], "w"))
PY
OUT="$(python3 "$REAPER" reap "$TMP/self" 2>&1)"
case "$OUT" in
  *"REAPER'S OWN process group"*) ok "1i. the reaper refuses its own process group" ;;
  *) bad "1i. the reaper did not refuse its own group ($MYPG): $OUT" ;;
esac

# 1j. A RECORD THIS REAPER DID NOT WRITE is never acted on. Record, don't infer.
mkdir -p "$TMP/foreign"
printf '{"pgid": %s, "readerPid": 999999}\n' "$T1" > "$TMP/foreign/.worker.pgid"
OUT="$(python3 "$REAPER" reap "$TMP/foreign" 2>&1)"
case "$OUT" in
  *"not written by this reaper"*) ok "1j. a record with no magic is refused outright" ;;
  *) bad "1j. a foreign record was accepted: $OUT" ;;
esac
alive "$T1" && ok "1k. …and the target it named is untouched" \
            || bad "1k. a foreign record got a real process killed"

# 1l. THE KILL SWITCH. LCARS_REAPER_DISABLE=1 turns every reap into a dry run.
mkdir -p "$TMP/switch"
python3 "$REAPER" register "$TMP/switch" "$T1" 999999 "$TMP/switch" >/dev/null
OUT="$(LCARS_REAPER_DISABLE=1 python3 "$REAPER" reap "$TMP/switch" 2>&1)"
if alive "$T1"; then
  ok "1m. LCARS_REAPER_DISABLE=1 signals nothing"
else
  bad "1m. the kill switch did not hold — pid $T1 is gone"
fi
case "$OUT" in
  *"DRY RUN"*) ok "1n. …and says so out loud" ;;
  *) bad "1n. the kill switch was silent: $OUT" ;;
esac

# =============================================================================
# 2. THE MUST-FIRE DIRECTION. Now, and only now, something actually dies.
# =============================================================================
# A reader that is genuinely gone: a process we start, record, and wait for.
/bin/sh -c 'exit 0' >/dev/null 2>&1 </dev/null &
DEADREADER=$!
wait "$DEADREADER" 2>/dev/null || true
T2="$(spawn_target)"
# The child of the group leader — the tree a group-kill has to reach.
sleep 0.4
# `ps -o ...` WITHOUT -ax lists only this terminal's processes, and a setsid'd
# group has no controlling terminal -- it would report no descendants at all and
# this control would pass vacuously. Measured, the first time this suite ran.
T2KIDS="$(ps -axo pid=,pgid= | awk -v g="$T2" '$2 == g && $1 != g {print $1}' | tr '\n' ' ')"
mkdir -p "$TMP/orphan"
python3 "$REAPER" register "$TMP/orphan" "$T2" "$DEADREADER" "$TMP/orphan" >/dev/null
OUT="$(python3 "$REAPER" reap "$TMP/orphan" 2>&1)"
sleep 0.5
if ! alive "$T2"; then
  ok "2a. a worker whose reader is GONE is reaped (pid $T2)"
else
  bad "2a. the orphan survived — pid $T2 is still running: $OUT"
fi
case "$OUT" in
  *"1 worker group(s) reaped"*) ok "2b. …and the reap is counted" ;;
  *) bad "2b. the reap count is wrong: $OUT" ;;
esac
case "$OUT" in
  *"nobody can ever read its output"*) ok "2c. …with the reason stated, not implied" ;;
  *) bad "2c. the reap reason is missing: $OUT" ;;
esac
# The WHOLE TREE, not just the leader: that is why the worker is setsid'd.
STILL=""
for k in $T2KIDS; do alive "$k" && STILL="$STILL $k"; done
[ -z "$STILL" ] && ok "2d. the GROUP died, not just its leader (kids: ${T2KIDS:-none})" \
                || bad "2d. descendants survived the group-kill:$STILL"
# The record is cleared, so a second sweep cannot re-signal a dead pgid.
[ ! -f "$TMP/orphan/.worker.pgid" ] \
  && ok "2e. the record is cleared after a reap — a dead pgid is never re-signalled" \
  || bad "2e. the record survived the reap"

# 2f. A worker that EXITED normally is not an orphan: `clear` removes it.
T3="$(spawn_target)"
mkdir -p "$TMP/done"
python3 "$REAPER" register "$TMP/done" "$T3" "$DEADREADER" "$TMP/done" >/dev/null
python3 "$REAPER" clear "$TMP/done" >/dev/null
OUT="$(python3 "$REAPER" reap "$TMP/done" 2>&1)"
if alive "$T3"; then
  ok "2f. a cleared record leaves nothing to reap"
else
  bad "2f. a cleared worker was reaped anyway"
fi

# 2g. --dry-run decides without signalling, so the reaper can be audited.
mkdir -p "$TMP/dry"
python3 "$REAPER" register "$TMP/dry" "$T3" "$DEADREADER" "$TMP/dry" >/dev/null
OUT="$(python3 "$REAPER" reap --dry-run "$TMP/dry" 2>&1)"
case "$OUT" in
  *"WOULD REAP"*) ok "2h. --dry-run prints the decision" ;;
  *) bad "2h. --dry-run printed no decision: $OUT" ;;
esac
alive "$T3" && ok "2i. …and signals nothing" || bad "2i. --dry-run killed pid $T3"

# `inspect` is the same decision with no sweep at all.
case "$(python3 "$REAPER" inspect "$TMP/dry" 2>&1)" in
  *"WOULD REAP"*) ok "2j. inspect reports the decision for one record" ;;
  *) bad "2j. inspect gave no decision" ;;
esac

# =============================================================================
# 2b. THE EXITING READER — and the proof it is not a blanket override.
#
# The driver reaps from its own EXIT/INT/TERM trap, and AT THAT MOMENT IT IS
# STILL ALIVE: it is the process running the trap. Without `--exiting-reader`
# the live-reader veto refuses every record the driver owns, in exactly the case
# the reaper was built for — a stage TERMed while blocked in
# run_worker_hang_guarded's `wait`. This was dead code before it shipped, and
# that is why both halves are pinned here.
# =============================================================================
T4="$(spawn_target)"
mkdir -p "$TMP/exiting"
python3 "$REAPER" register "$TMP/exiting" "$T4" "$$" "$TMP/exiting" >/dev/null
# (a) MUST FIRE: this process declares its OWN exit, about its OWN record.
OUT="$(python3 "$REAPER" reap --exiting-reader "$$" "$TMP/exiting" 2>&1)"
sleep 0.5
if ! alive "$T4"; then
  ok "2k. a reader declaring ITS OWN exit reaps its own worker (pid $T4)"
else
  bad "2k. the exit sweep left the worker behind — the driver's trap is dead code: $OUT"
fi
case "$OUT" in
  *"THIS PROCESS AND IT IS EXITING"*) ok "2l. …and says so, naming the mechanism" ;;
  *) bad "2l. the exiting-reader reason is missing: $OUT" ;;
esac
# (b) MUST NOT FIRE: the SAME flag must not touch a record owned by a DIFFERENT
# live reader. One process may declare its own exit and nobody else's.
T5="$(spawn_target)"
OTHER="$(/bin/sh -c 'sleep 60 >/dev/null 2>&1 </dev/null & echo $!' 2>/dev/null)"
mine "$OTHER"
mkdir -p "$TMP/other"
python3 "$REAPER" register "$TMP/other" "$T5" "$OTHER" "$TMP/other" >/dev/null
OUT="$(python3 "$REAPER" reap --exiting-reader "$$" "$TMP/other" 2>&1)"
sleep 0.3
if alive "$T5"; then
  ok "2m. --exiting-reader does NOT reap a worker owned by another LIVE reader"
else
  bad "2m. --exiting-reader became a blanket override of the veto: pid $T5 is gone"
fi
case "$OUT" in
  *"THE READER IS ALIVE"*) ok "2n. …the veto still holds, and still says why" ;;
  *) bad "2n. the veto reason went missing under --exiting-reader: $OUT" ;;
esac

# =============================================================================
# 2c. FIX ROUND 1 / A-1 — `--exiting-reader` IS A CLAIM, AND IT IS CHECKED.
#
# MEASURED BY THE TESTER AGAINST ROUND 1: `reap --dry-run --exiting-reader
# <some other LIVE pid>` printed WOULD REAP. The docstring said a process may
# declare its OWN exit and nobody else's; the code never checked.
# =============================================================================
T6="$(spawn_target)"
OTHER2="$(/bin/sh -c 'sleep 60 >/dev/null 2>&1 </dev/null & echo $!' 2>/dev/null)"
mine "$OTHER2"
mkdir -p "$TMP/claim"
python3 "$REAPER" register "$TMP/claim" "$T6" "$OTHER2" "$TMP/claim" >/dev/null
OUT="$(python3 "$REAPER" reap --exiting-reader "$OTHER2" "$TMP/claim" 2>&1)"
sleep 0.3
if alive "$T6"; then
  ok "2o. a process cannot declare ANOTHER live process's exit"
else
  bad "2o. an unchecked --exiting-reader claim killed pid $T6"
fi
case "$OUT" in
  *"not this process nor any of its ancestors"*)
    ok "2p. …and the refusal says the claim was not the caller's to make" ;;
  *) bad "2p. the refused claim is unexplained: $OUT" ;;
esac

# =============================================================================
# 2d. FIX ROUND 1 / A-2 — A MOVED RECORD NAMES A PGID IT CANNOT VOUCH FOR.
#    (The trust boundary is still the filesystem; the docstring says so. This
#    catches the ACCIDENT — a stale record copied somewhere else — not an
#    attacker.)
# =============================================================================
T7="$(spawn_target)"
mkdir -p "$TMP/orig" "$TMP/moved"
python3 "$REAPER" register "$TMP/orig" "$T7" 999999 "$TMP/orig" >/dev/null
cp "$TMP/orig/.worker.pgid" "$TMP/moved/.worker.pgid"
OUT="$(python3 "$REAPER" reap --dry-run "$TMP/moved" 2>&1)"
case "$OUT" in
  *"has been moved or copied"*) ok "2q. a record found somewhere other than its own outdir is refused" ;;
  *) bad "2q. a moved record was acted on: $OUT" ;;
esac
alive "$T7" && ok "2r. …and the process it named is untouched" \
             || bad "2r. a moved record got a real process killed"

# =============================================================================
# 2e. FIX ROUND 1 / ITEM 10 — THE GAP IN THE SAFE DIRECTION IS REPORTED.
#    A group whose LEADER has exited but whose children survive is LEFT, because
#    the leader's start time was the ownership proof. That is a real hole and it
#    must be visible rather than read as "already gone".
# =============================================================================
# A leader that exits immediately, leaving a child in its group.
perl -e 'use POSIX qw(setsid); eval { setsid(); }; exec @ARGV' -- \
  /bin/sh -c 'sleep 300 >/dev/null 2>&1 </dev/null & exit 0' >/dev/null 2>&1 </dev/null &
LEAD=$!
mine "$LEAD"
for i in 1 2 3 4 5 6 7 8 9 10; do
  [ "$(ps -o pgid= -p "$LEAD" 2>/dev/null | tr -d ' ')" = "$LEAD" ] && break
  sleep 0.2
done
mkdir -p "$TMP/orphankid"
python3 "$REAPER" register "$TMP/orphankid" "$LEAD" 999999 "$TMP/orphankid" >/dev/null
# let the leader exit
for i in 1 2 3 4 5 6 7 8 9 10; do alive "$LEAD" || break; sleep 0.3; done
OUT="$(python3 "$REAPER" reap "$TMP/orphankid" 2>&1)"
case "$OUT" in
  *"LEADER has exited but"*"remain in the group"*)
    ok "2s. a surviving child of a dead leader is LEFT, and the gap is REPORTED with a count" ;;
  *"already gone"*)
    bad "2s. a surviving child was reported as 'already gone' — the gap is invisible: $OUT" ;;
  *) echo "  skip 2s. the leader/child race did not set up (got: $OUT)" ;;
esac

# =============================================================================
# 3. THE WIRING. A reaper nothing calls is not a fix.
# =============================================================================
grep -q 'worker-reaper.py' "$RUN" \
  && ok "3a. run.sh calls worker-reaper.py" \
  || bad "3a. run.sh never calls worker-reaper.py — the reaper is dead code"
grep -q 'worker-reaper.py" register' "$RUN" || grep -q 'worker_reaper register' "$RUN" \
  && ok "3b. …it REGISTERS each worker's process group at spawn" \
  || bad "3b. nothing registers a worker, so nothing can ever be reaped"
grep -q 'worker_reaper clear' "$RUN" \
  && ok "3c. …and clears the record when the worker exits" \
  || bad "3c. the record is never cleared — a finished worker stays a reap candidate"
# The driver's own exit is the moment an orphan is created, so that is where a
# sweep has to happen.
RELEASE="$(grep -n 'release_driver_lock()' "$RUN" | head -1 | cut -d: -f1)"
RELBODY="$(sed -n "${RELEASE:-1},$(( ${RELEASE:-1} + 40 ))p" "$RUN" | grep -v '^[[:space:]]*#')"
case "$RELBODY" in
  *"worker_reaper_sweep --exiting"*)
    ok "3d. the driver sweeps its own workers on the way out, AS AN EXITING READER (release_driver_lock)" ;;
  *"worker_reaper"*)
    bad "3d. the exit sweep is there but not marked --exiting, so the live-reader veto refuses every record it owns" ;;
  *) bad "3d. nothing reaps on driver exit — the exact moment an orphan is made" ;;
esac

# NEVER BY NAME, NEVER BY PATTERN — asserted against the CODE, not the prose.
# (Grepping the file text would match the module docstring, which NAMES the
# forbidden tools in order to forbid them. So this parses the source and
# collects the binary of every subprocess call the reaper makes.)
BINS="$(python3 - "$REAPER" <<'XPYX'
import ast, sys
tree = ast.parse(open(sys.argv[1]).read())
bins = set()
for node in ast.walk(tree):
    if not isinstance(node, ast.Call):
        continue
    f = node.func
    name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
    if name not in ("run", "Popen", "check_output", "call", "system", "popen"):
        continue
    if not node.args:
        continue
    a = node.args[0]
    if isinstance(a, ast.List) and a.elts and isinstance(a.elts[0], ast.Constant):
        bins.add(str(a.elts[0].value))
    elif isinstance(a, ast.Constant):
        parts = str(a.value).split()
        bins.add(parts[0] if parts else "")
    else:
        bins.add("<dynamic>")
print(" ".join(sorted(bins)))
XPYX
)"
if [ "$BINS" = "ps" ]; then
  ok "3e. the ONLY process the reaper ever runs is \`ps\` on a pid it was handed (no pgrep/pkill/killall, and no dynamic command)"
else
  bad "3e. the reaper runs more than \`ps\`: '$BINS' — a name/pattern match may have crept in"
fi
if grep -q 'killpg' "$REAPER"; then
  ok "3f. the only signal path is os.killpg on a recorded group"
else
  bad "3f. the reaper does not use killpg"
fi

# =============================================================================
# 4. THE SECOND HALF OF F68 — THE CWD WAS THE SHARED WORKING TREE.
#    The adapter must run the worker in a worktree it was TOLD about, and
#    record where that was, instead of inheriting whatever the caller stood in.
# =============================================================================
grep -q 'LCARS_WORKER_CWD' "$ADAPTER" \
  && ok "4a. the adapter honours an explicit worker cwd (LCARS_WORKER_CWD)" \
  || bad "4a. the adapter still inherits the caller's cwd with no record of it"
grep -q 'LCARS_WORKER_CWD' "$RUN" \
  && ok "4b. …and run.sh hands it the worktree it has already validated" \
  || bad "4b. run.sh never names the worker's cwd"
grep -q '.worker.cwd' "$ADAPTER" \
  && ok "4c. the effective cwd is RECORDED, so an orphan's tree is traceable" \
  || bad "4c. the worker's cwd is not recorded anywhere"

# A REAL end-to-end: a stub 'claude' that prints its own cwd, spawned with
# LCARS_WORKER_CWD pointing at a linked worktree. It must run THERE.
WT_OK=0
if command -v git >/dev/null 2>&1; then
  mkdir -p "$TMP/e2e/repo"
  ( cd "$TMP/e2e/repo" && git init -q && git config user.email t@t \
      && git config user.name t && echo x > f && git add -A && git commit -qm base ) >/dev/null 2>&1
  ( cd "$TMP/e2e/repo" && git worktree add -q --detach "$TMP/e2e/wt" HEAD ) >/dev/null 2>&1
  [ -d "$TMP/e2e/wt" ] && WT_OK=1
fi
if [ "$WT_OK" = 1 ]; then
  mkdir -p "$TMP/e2e/bin" "$TMP/e2e/out"
  cat > "$TMP/e2e/bin/claude" <<'SH'
#!/usr/bin/env bash
pwd
SH
  chmod +x "$TMP/e2e/bin/claude"
  ( cd "$TMP/e2e/repo" && LCARS_WORKER_BIN="$TMP/e2e/bin/claude" \
      LCARS_WORKER_CWD="$TMP/e2e/wt" \
      bash "$ADAPTER" spawn claude repo-read "$TMP/e2e/out" "p" ) >/dev/null 2>&1
  GOT="$(tr -d '\n' < "$TMP/e2e/out/.worker.out" 2>/dev/null)"
  WANT="$(cd "$TMP/e2e/wt" && pwd -P)"
  [ "$GOT" = "$WANT" ] \
    && ok "4d. the worker really RAN in the named worktree, not the caller's cwd" \
    || bad "4d. the worker ran in '$GOT', expected '$WANT'"
  [ "$(tr -d '\n' < "$TMP/e2e/out/.worker.cwd" 2>/dev/null)" = "$WANT" ] \
    && ok "4e. …and that cwd is on disk beside its output" \
    || bad "4e. .worker.cwd does not record the tree the worker ran in"
  # A named cwd that is NOT a directory must REFUSE, never silently fall back to
  # the caller's tree — a silent fallback is the fault, restated.
  ( cd "$TMP/e2e/repo" && LCARS_WORKER_BIN="$TMP/e2e/bin/claude" \
      LCARS_WORKER_CWD="$TMP/e2e/nope" \
      bash "$ADAPTER" spawn claude repo-read "$TMP/e2e/out2" "p" ) >"$TMP/e2e/refuse.txt" 2>&1
  RC=$?
  [ "$RC" != 0 ] && ok "4f. an unusable named cwd REFUSES the spawn (rc=$RC)" \
                 || bad "4f. an unusable named cwd was silently ignored"
else
  echo "  skip 4d-4f. git worktree unavailable — the end-to-end cwd proof did not run"
fi

# =============================================================================
# 5. END TO END, ON THE REAL SPAWN PATH. Sections 1-4 prove the policy and the
#    wiring separately; this one proves the thing the fault is actually about:
#    A DRIVER THAT IS KILLED WHILE A WORKER IS RUNNING DOES NOT LEAVE IT BEHIND.
#
#    The functions are lifted out of run.sh by name (the technique
#    tests/lcars-watchdog.test.sh and tests/lcars-worker-hang.test.sh use), so
#    what runs here is the SHIPPED code, not a restatement of it. The "worker"
#    is a `sleep` this suite starts; nothing else is signalled.
# =============================================================================
E2E="$TMP/e2e-driver.sh"
LIB="$TMP/hangguard.lib.sh"
: > "$LIB"
# pid_alive lives in driver-live.sh (run.sh sources it), not in run.sh.
sed -n '/^pid_alive() {/,/^}/p' "$ROOT/skills/lcars-run/driver-live.sh" >> "$LIB"
for fn in _pgid_cpu_sum _file_size_mtime _wait_for_exit_or_poll \
          _liveness_output_bytes _liveness_write worker_reaper \
          worker_reaper_sweep run_worker_hang_guarded; do
  sed -n "/^$fn() {/,/^}/p" "$RUN" >> "$LIB"
done
cat > "$E2E" <<'DRV'
set -u
. "$1"                       # the functions lifted out of run.sh
SKILL_DIR="$2"
MISSION_DIR="$3"
mkdir -p "$MISSION_DIR"
# The driver's real trap shape (acquire_driver_lock arms EXIT INT TERM).
trap 'worker_reaper_sweep --exiting; exit 143' EXIT INT TERM
LCARS_WORKER_HANG_SECS=3600 LCARS_WORKER_HANG_POLL=1 \
  run_worker_hang_guarded "$4" /bin/sh -c 'sleep 300 & sleep 300'
DRV
MD="$TMP/e2e-mission"
OD="$TMP/e2e-out"
mkdir -p "$OD"
bash "$E2E" "$LIB" "$ROOT/skills/lcars-run" "$MD" "$OD" >/dev/null 2>&1 &
DRVPID=$!
mine "$DRVPID"
# Wait for the worker's process group to be registered on disk.
WPGID=""
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  if [ -f "$OD/.worker.pgid" ]; then
    WPGID="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["pgid"])' "$OD/.worker.pgid" 2>/dev/null)"
    [ -n "$WPGID" ] && break
  fi
  sleep 0.4
done
if [ -n "$WPGID" ]; then
  mine "$WPGID"
  ok "5a. the real spawn path REGISTERS the worker's process group (pgid $WPGID)"
  alive "$WPGID" && ok "5b. …and that worker is running" || bad "5b. the worker never started"
  REG="$MD/.workers/$WPGID.json"
  [ -f "$REG" ] && ok "5c. …and it is indexed under the mission, where the sweep looks" \
                || bad "5c. the mission-level registry entry is missing ($REG)"
  # NOW KILL THE DRIVER — the measured fault's exact shape.
  kill -TERM "$DRVPID" 2>/dev/null
  GONE=0
  for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
    alive "$WPGID" || { GONE=1; break; }
    sleep 0.5
  done
  if [ "$GONE" = 1 ]; then
    ok "5d. THE DRIVER WAS TERMED AND ITS WORKER DIED WITH IT — no PPID-1 orphan"
  else
    bad "5d. the worker SURVIVED its driver (pgid $WPGID) — F68 is not closed"
  fi
  KIDS="$(ps -axo pid=,pgid= | awk -v g="$WPGID" '$2 == g {print $1}' | tr '\n' ' ')"
  [ -z "$KIDS" ] && ok "5e. …and nothing in its group survived either" \
                 || bad "5e. descendants of the worker group are still running: $KIDS"
else
  bad "5a. the real spawn path never registered a process group (no $OD/.worker.pgid)"
  kill -TERM "$DRVPID" 2>/dev/null
fi

echo
echo "worker-reaper: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
