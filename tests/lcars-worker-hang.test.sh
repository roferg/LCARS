#!/usr/bin/env bash
#
# Tests for BUG-076 — a hung `copilot -p` cold worker (0% CPU, never returns,
# produces no output) must be auto-killed and retried, while a SLOW-but-working
# worker (burning CPU and/or still producing output) is left alone.
#
# The guard `run_worker_hang_guarded` (skill source: skills/lcars-run/run.sh)
# wraps a cold-worker spawn: it launches the command as its OWN process-group
# leader (perl POSIX::setsid — same trick as run_with_watchdog / BUG-048) and,
# on an interval, polls (a) the process group's CPU% and (b) the growth of the
# worker's output files ($outdir/.worker.out / .worker.err). If CPU stays ~0%
# AND the output has not grown for a SUSTAINED window (LCARS_WORKER_HANG_SECS),
# it declares the worker HUNG, group-kills it, and returns a distinct sentinel
# (137) so the spawn_worker retry loop counts it as a FAILED try. A worker that
# is using CPU OR still producing output is never killed; the stagnation timer
# resets on either. LCARS_WORKER_HANG_SECS=0 disables the guard entirely.
#
# STANDALONE, STUB-ONLY: drives the extracted function with FAKE workers made of
# `sleep`/`echo` ONLY — NO model worker, NO claude/copilot, NO gh, NO network,
# ZERO tokens. Safe to run directly. Do NOT route through tests/run.sh.
#
# Usage: bash tests/lcars-worker-hang.test.sh

source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# S462: honour $LCARS_RUN_SCRIPT like every other suite. Without it an
# ablation of run.sh cannot reach this suite at all — measured: removing the
# reaper registration left this suite at 18 passed / 0 failed, so the S462
# assertions below could not be shown to discriminate.
RUN_SH="${LCARS_RUN_SCRIPT:-$REPO_ROOT/skills/lcars-run/run.sh}"

pass=0; fail=0
test_temp_dir TMPROOT; trap 'test_cleanup "$TMPROOT"' EXIT
ok()  { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad() { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }

# --- extract the functions under test (mirror lcars-watchdog.test.sh) --------
HG_LIB="$TMPROOT/hangguard.lib.sh"
# S462: pid_alive moved OUT of run.sh into skills/lcars-run/driver-live.sh
# (run.sh sources it). Sliced from run.sh it comes back EMPTY, the `. "$HG_LIB"`
# then fails on an undefined function, and this whole suite died at "FATAL:
# could not extract pid_alive" — silently, for however long. Take it from the
# file that actually defines it, and from run.sh only if it ever moves back.
sed -n '/^pid_alive() {/,/^}/p' \
  "$(dirname "$RUN_SH")/driver-live.sh" "$RUN_SH" >"$HG_LIB"
sed -n '/^_pgid_cpu_sum() {/,/^}/p'             "$RUN_SH" >>"$HG_LIB"
sed -n '/^_file_size_mtime() {/,/^}/p'          "$RUN_SH" >>"$HG_LIB"
sed -n '/^_wait_for_exit_or_poll() {/,/^}/p'    "$RUN_SH" >>"$HG_LIB"
sed -n '/^run_worker_hang_guarded() {/,/^}/p'   "$RUN_SH" >>"$HG_LIB"
# shellcheck source=/dev/null
. "$HG_LIB"

for fn in pid_alive _pgid_cpu_sum _file_size_mtime _wait_for_exit_or_poll \
          run_worker_hang_guarded; do
  if ! type "$fn" >/dev/null 2>&1; then
    echo "FATAL: could not extract $fn from $RUN_SH" >&2
    exit 1
  fi
done

# === S462 / F68 FIX ROUND 1 — THE SUITE MUST NOT BE GREEN WHILE IT SCREAMS ====
# MEASURED BY THE TESTER: this suite reported 0 failed while emitting
# `worker_reaper: command not found` and `worker_reaper_sweep: command not
# found` on stderr — because it slices `run_worker_hang_guarded` out of run.sh
# WITHOUT the two functions S462 added inside it. Every line of the reaper
# wiring was therefore INERT in the only suites that pin that function, and
# nothing went red, because ok()/bad() print labels and nothing reads stderr.
#
# THAT IS INSTANCE #2 ON THIS SESSION'S OWN FOUR-ITEM LIST — a suite capturing
# the exact signal that explains the gap and printing only the label — committed
# inside the session whose stated purpose is to stop the class recurring. It is
# the FIFTH instance. Two things close it here:
#
#   1. THE FUNCTIONS ARE STUBBED AND THEIR CALLS ARE ASSERTED, so the wiring is
#      exercised rather than silently skipped; and
#   2. `command_not_found_handle` RECORDS every unresolved command and the suite
#      FAILS on a non-empty log AND PRINTS IT. A missing extraction can never
#      again be a green run — and the reason is read out, not summarised.
_CNF="$TMPROOT/command-not-found.log"
: > "$_CNF"
command_not_found_handle() { printf '%s\n' "$*" >> "$_CNF"; return 127; }
REAPER_CALLS="$TMPROOT/reaper.calls"
: > "$REAPER_CALLS"
worker_reaper()       { printf '%s\n' "$*" >> "$REAPER_CALLS"; return 0; }
worker_reaper_sweep() { printf 'sweep %s\n' "$*" >> "$REAPER_CALLS"; return 0; }

# Short, test-tuned window + fast poll so the suite runs in a few seconds.
export LCARS_WORKER_HANG_SECS=3
export LCARS_WORKER_HANG_POLL=1
export LCARS_WORKER_HANG_CPU_MIN=2

# === A. a HUNG worker (sleeps, 0% CPU, writes nothing) is KILLED + reaped ====
# Fake worker = a REAL executable (perl exec needs one): spawns a GRANDCHILD
# that also just sleeps (a TREE, like a real nested worker), writes NOTHING to
# .worker.out/.err, then sleeps long. CPU ~0, no output growth → HUNG.
A_OUT="$TMPROOT/a"; mkdir -p "$A_OUT"
A_GC="$TMPROOT/a.gc.pid"
HUNG="$TMPROOT/hung.sh"
cat >"$HUNG" <<EOF
#!/usr/bin/env bash
sleep 300 &
echo \$! >"$A_GC"
sleep 300
EOF
chmod +x "$HUNG"

rm -f "$A_GC"
t0=$(date +%s)
run_worker_hang_guarded "$A_OUT" "$HUNG"
rc=$?
t1=$(date +%s)
sleep 1   # let group-kill grace + reaping settle
gc="$(cat "$A_GC" 2>/dev/null || true)"
elapsed=$((t1 - t0))

if [ "$rc" -eq 137 ]; then
  ok "A1. hung worker returns the HUNG sentinel (137)"
else
  bad "A1. hung worker sentinel (expected 137, got $rc)"
fi
if [ "$elapsed" -lt 12 ]; then
  ok "A2. hung worker killed promptly after the window (${elapsed}s)"
else
  bad "A2. hung worker took too long to kill (${elapsed}s)"
fi
if [ -n "$gc" ] && ! pid_alive "$gc"; then
  ok "A3. grandchild ($gc) is DEAD (whole process group reaped)"
else
  bad "A3. grandchild ($gc) survived — group NOT reaped"
  [ -n "$gc" ] && kill -KILL "$gc" 2>/dev/null || true
fi

# === B. a WORKING worker (keeps appending output) is NOT killed =============
# Appends to .worker.out every second for ~6s (> the 3s window), THEN exits 0.
# Output keeps growing, so the stagnation timer never reaches the window.
B_OUT="$TMPROOT/b"; mkdir -p "$B_OUT"
WORKING="$TMPROOT/working.sh"
cat >"$WORKING" <<'EOF'
#!/usr/bin/env bash
# $LCARS_WORK_OUT is exported by the guard; fall back to argv if absent.
out="${LCARS_WORK_OUT:-$1}/.worker.out"
for i in 1 2 3 4 5 6; do
  printf 'progress %s\n' "$i" >>"$out"
  sleep 1
done
exit 0
EOF
chmod +x "$WORKING"

t0=$(date +%s)
run_worker_hang_guarded "$B_OUT" "$WORKING" "$B_OUT"
rc=$?
t1=$(date +%s)
elapsed=$((t1 - t0))

if [ "$rc" -eq 0 ]; then
  ok "B1. working worker runs to completion, returns its real rc (0)"
else
  bad "B1. working worker rc (expected 0, got $rc) — was it killed?"
fi
if [ "$elapsed" -ge 5 ]; then
  ok "B2. working worker ran the full ~6s (not killed early at ${elapsed}s)"
else
  bad "B2. working worker exited too early (${elapsed}s) — likely killed"
fi

# === C. stagnation timer RESETS on output growth ============================
# Quiet for ~2s (under the 3s window), then produces output, then quiet ~2s,
# then exits 0. Each quiet stretch is < the window, and the burst between them
# resets the timer, so it must SURVIVE. A non-resetting timer would kill it.
C_OUT="$TMPROOT/c"; mkdir -p "$C_OUT"
QUIET_BURST="$TMPROOT/quietburst.sh"
cat >"$QUIET_BURST" <<'EOF'
#!/usr/bin/env bash
out="${LCARS_WORK_OUT:-$1}/.worker.out"
sleep 2
printf 'burst\n' >>"$out"
sleep 2
exit 0
EOF
chmod +x "$QUIET_BURST"

run_worker_hang_guarded "$C_OUT" "$QUIET_BURST" "$C_OUT"
rc=$?
if [ "$rc" -eq 0 ]; then
  ok "C. timer resets on output growth — quiet/burst/quiet worker survives (rc 0)"
else
  bad "C. quiet/burst/quiet worker was killed (rc=$rc) — timer did not reset"
fi

# === D. LCARS_WORKER_HANG_SECS=0 DISABLES the guard ========================
# A would-be-hung worker that simply exits 9 quickly must round-trip its rc with
# the guard disabled (no kill, no sentinel).
D_OUT="$TMPROOT/d"; mkdir -p "$D_OUT"
RC9="$TMPROOT/rc9.sh"; printf '#!/usr/bin/env bash\nsleep 1\nexit 9\n' >"$RC9"; chmod +x "$RC9"
LCARS_WORKER_HANG_SECS=0 run_worker_hang_guarded "$D_OUT" "$RC9"
rc=$?
if [ "$rc" -eq 9 ]; then
  ok "D. HANG_SECS=0 disables the guard — worker runs unguarded, rc 9 round-trips"
else
  bad "D. HANG_SECS=0 disabled-guard rc (expected 9, got $rc)"
fi

# === E. a worker that exits CLEANLY before the window returns its rc =========
E_OUT="$TMPROOT/e"; mkdir -p "$E_OUT"
RC0="$TMPROOT/rc0.sh"; printf '#!/usr/bin/env bash\nsleep 1\nexit 0\n' >"$RC0"; chmod +x "$RC0"
run_worker_hang_guarded "$E_OUT" "$RC0"
rc=$?
if [ "$rc" -eq 0 ]; then
  ok "E. quick clean worker returns rc 0 (not flagged hung)"
else
  bad "E. quick clean worker rc (expected 0, got $rc)"
fi

# === F. the guard's DEFAULT window is 900s (S95 recalibration) ==============
# Regression guard: comprehension-heavy cold workers on modular repos are
# API-bound (near-0 LOCAL CPU) and buffer ALL stdout to end-of-turn, so a
# legitimate 4-8 min Test-Writer/Implementer turn shows as "idle+silent" and
# the OLD 240s window false-killed it. The default must now be 900s (15 min).
# Asserted structurally (no 900s wait): the extracted function body must carry
# the :-900 default and NO residual :-240 / non-numeric-fallback of 240.
HG_BODY="$(declare -f run_worker_hang_guarded)"
if grep -Eq ':-900' <<<"$HG_BODY"; then
  ok "F1. default LCARS_WORKER_HANG_SECS is 900 (:-900 present)"
else
  bad "F1. default window is not 900 (no ':-900' in run_worker_hang_guarded)"
fi
if ! grep -Eq ':-240|hang_secs=240' <<<"$HG_BODY"; then
  ok "F2. no residual 240s default/fallback remains in the guard"
else
  bad "F2. a 240s default/fallback still remains in the guard"
fi
# Behavioral: with the default UNSET and a fast-finishing (idle+silent) worker,
# the guard must NOT kill it — the legitimate long-turn-under-the-window path.
F_OUT="$TMPROOT/f"; mkdir -p "$F_OUT"
FQUICK="$TMPROOT/fquick.sh"; printf '#!/usr/bin/env bash\nsleep 1\nexit 0\n' >"$FQUICK"; chmod +x "$FQUICK"
( unset LCARS_WORKER_HANG_SECS; run_worker_hang_guarded "$F_OUT" "$FQUICK" )
rc=$?
if [ "$rc" -eq 0 ]; then
  ok "F3. default-window idle+silent worker finishing quickly is NOT killed (rc 0)"
else
  bad "F3. default-window quick worker rc (expected 0, got $rc)"
fi

# === G. A FINISHED WORKER IS NOT WAITED OUT (S224 fix round 2) ==============
# THE DEFECT. The loop slept the WHOLE poll interval before looking at the
# worker again, so a worker that exited a moment after a tick was still waited
# out for the rest of it. At the shipped poll of 15s that is up to 15 seconds
# of dead time on EVERY cold worker spawn in the harness. Measured on one
# `lcars xo evaluate`: 36.1s wall for two spawns, 31.5s of it this sleep,
# running on after both workers had exited and written their files — which is
# what broke `B24c. a hanging suite is killed at the bound, not waited out`
# the moment a second spawn (the criteria-free pass) joined the look. The hung
# suite itself was killed correctly at 2.1s throughout.
G_OUT="$TMPROOT/g"; mkdir -p "$G_OUT"
GQ="$TMPROOT/gquick.sh"; printf '#!/usr/bin/env bash\nexit 0\n' >"$GQ"; chmod +x "$GQ"
g0="$(date +%s)"
( LCARS_WORKER_HANG_POLL=20 run_worker_hang_guarded "$G_OUT" "$GQ" )
rc=$?
g1="$(date +%s)"
if [ "$rc" -eq 0 ] && [ "$(( g1 - g0 ))" -lt 5 ]; then
  ok "G1. a worker that has already exited is not slept over (poll 20s, back in $(( g1 - g0 ))s)"
else
  bad "G1. a finished worker was waited out (rc=$rc, $(( g1 - g0 ))s of a 20s poll)"
fi

# THE CONTROL — the wait is still a WAIT. A worker that takes four seconds must
# be waited FOR, and its real rc returned: an early return that fired while the
# worker was alive would be a far worse bug than the one above.
G2_OUT="$TMPROOT/g2"; mkdir -p "$G2_OUT"
GS="$TMPROOT/gslow.sh"; printf '#!/usr/bin/env bash\nsleep 4\nexit 7\n' >"$GS"; chmod +x "$GS"
h0="$(date +%s)"
( unset LCARS_WORKER_HANG_SECS; LCARS_WORKER_HANG_POLL=20 \
    run_worker_hang_guarded "$G2_OUT" "$GS" )
rc=$?
h1="$(date +%s)"
if [ "$rc" -eq 7 ] && [ "$(( h1 - h0 ))" -ge 3 ] && [ "$(( h1 - h0 ))" -lt 12 ]; then
  ok "G2. …but a working worker is still waited FOR, and its rc round-trips (7 after $(( h1 - h0 ))s)"
else
  bad "G2. slow worker (expected rc 7 in 3-12s, got rc=$rc in $(( h1 - h0 ))s)"
fi

# AND THE STAGNATION CLOCK STILL RUNS ON POLL INTERVALS. A quiet worker that
# outlives the window is still killed — the early return must not be able to
# keep resetting the timer by shortening the interval.
G3_OUT="$TMPROOT/g3"; mkdir -p "$G3_OUT"
GH="$TMPROOT/ghung.sh"; printf '#!/usr/bin/env bash\nsleep 60\n' >"$GH"; chmod +x "$GH"
LCARS_WORKER_HANG_SECS=2 LCARS_WORKER_HANG_POLL=1 \
  run_worker_hang_guarded "$G3_OUT" "$GH"
rc=$?
if [ "$rc" -eq 137 ]; then
  ok "G3. …and a quiet worker past its window is still killed (137)"
else
  bad "G3. quiet worker past its window was not killed (rc=$rc)"
fi


# --- S462 / F68: the reaper wiring inside run_worker_hang_guarded ------------
# Asserted here because this is the ONLY suite that drives that function.
if grep -q '^register ' "$REAPER_CALLS" 2>/dev/null; then
  ok "S462. run_worker_hang_guarded REGISTERS the worker's process group"
else
  bad "S462. no register call reached the reaper: $(tr '\n' '|' < "$REAPER_CALLS")"
fi
if grep -q '^clear ' "$REAPER_CALLS" 2>/dev/null; then
  ok "S462. …and clears the record when the worker exits"
else
  bad "S462. no clear call reached the reaper: $(tr '\n' '|' < "$REAPER_CALLS")"
fi
if grep -q '^sweep' "$REAPER_CALLS" 2>/dev/null; then
  ok "S462. …and sweeps before each spawn (the SIGKILLed-driver path)"
else
  bad "S462. no pre-spawn sweep reached the reaper"
fi
# THE GUARD THAT MAKES ALL OF THE ABOVE HONEST.
if [ -s "$_CNF" ]; then
  bad "S462. UNRESOLVED COMMANDS during this suite — the extraction is incomplete and every line that called them was INERT:"
  sed 's/^/        /' "$_CNF"
else
  ok "S462. no unresolved command ran during this suite (nothing sliced out of run.sh was missing)"
fi

# --- summary ----------------------------------------------------------------
echo
printf 'worker-hang guard: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
