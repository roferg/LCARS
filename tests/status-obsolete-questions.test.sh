#!/usr/bin/env bash
#
# tests/status-obsolete-questions.test.sh — `lcars-ech status` must not keep
# showing a question for a Mission that has already reached done.
# (skill source: skills/lcars-eeh/ech.sh — cmd_status, withdraw_obsolete.)
#
# WHAT IS UNDER TEST (S447 F4). `preflight`/`next`/`watch` all share
# `withdraw_obsolete` — a Mission that reached done or was retired has its
# question withdrawn with a reason (board.py's obsolete-questions is the
# reader). `status` read `open_questions` directly and never called it, so a
# run the captain only ever checks with `status` — a very normal thing to do
# — kept a dead question as his top item for ever, even after the Mission it
# named had already shipped.
#
# WHY THIS IS ITS OWN SUITE, NOT A BLOCK INSIDE tests/lcars-ech.test.sh.
# That suite's `cmd_init` calls have never carried `--work-order`, and
# `cmd_init` now refuses to create a job without one — measured cold:
# `bash tests/lcars-ech.test.sh` is 622-626 passed / 627-631 failed on
# current HEAD, entirely independent of this fix. A control that cannot run
# is decoration, not a control, so this suite is standalone: its own minimal
# setup, its own valid `--work-order` record, and it does not source or
# inherit anything from that broken suite.
#
# DEPENDENCIES ARE ENV-INJECTED (the lcars-init pattern), exactly as the ECH
# suite this was extracted from — see tests/lcars-ech.test.sh's own header
# for the full list. Nothing real is touched and nothing is spent.
#
# Usage: bash tests/status-obsolete-questions.test.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT="${LCARS_ECH_SCRIPT:-$REPO_ROOT/skills/lcars-eeh/ech.sh}"

pass=0
fail=0
test_temp_dir TMPROOT

# Every background process this suite (or the driver) starts is recorded so
# teardown can find it — S208/S209: a leaky suite left four daemons per run.
BG_PIDS=""
teardown() {
  local p
  for p in $BG_PIDS; do kill -9 "$p" 2>/dev/null || true; done
  # Anything the driver backgrounded is recorded in its own state files.
  local f
  for f in "$TMPROOT"/*/.git/lcars/autopilot.json; do
    [ -f "$f" ] || continue
    for p in $(sed -n 's/.*"pid"[[:space:]]*:[[:space:]]*\([0-9]*\).*/\1/p' "$f"); do
      kill -9 "$p" 2>/dev/null || true
    done
    for p in $(sed -n 's/.*"driverPid"[[:space:]]*:[[:space:]]*\([0-9]*\).*/\1/p' "$f"); do
      kill -9 "$p" 2>/dev/null || true
    done
  done
  test_cleanup "$TMPROOT"
}
trap teardown EXIT

ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

# qgrep: see tests/lcars-eeh.test.sh for the full reasoning. Draining stdin
# only when NO file operand was passed is what keeps `grep -q` from either
# SIGPIPE-ing a live producer or reading INHERITED stdin (which blocks forever
# from a terminal, and passes by accident when stdin is closed).
qgrep() {
  local _a _in _n=0 _opt=1
  for _a in "$@"; do
    if [ "$_opt" = 1 ] && [ "$_a" = "--" ]; then _opt=0; continue; fi
    if [ "$_opt" = 1 ] && [ "$_a" != "${_a#-}" ] && [ "$_a" != "-" ]; then continue; fi
    _n=$((_n + 1))
  done
  if [ "$_n" -ge 2 ]; then grep "$@"; return; fi
  _in="$(cat)"; grep "$@" <<<"$_in"
}

# ==========================================================================
# THE PATH SHIM — zero worker spend, pinned on PATH for BOTH CLIs
# ==========================================================================
# `command -v copilot` on a dev box resolves to VS Code's shim, at a path WITH
# SPACES. Prepending (not appending) is the whole point: the shim must win over
# every resolution path, including one that re-derives the binary from a
# persisted state.json.
SHIM_DIR="$DIR/lib/shims/deploy-watcher"
export LCARS_DRIVE_SHIM_LOG="$TMPROOT/worker-shim.log"
: >"$LCARS_DRIVE_SHIM_LOG"
PATH="$SHIM_DIR:$PATH"; export PATH

# THE SPEND FUSE — the same one tests/lib/drive-rig.sh uses. Without it the
# zero-spend tally below is decoration: an empty shim dir puts the REAL `claude`
# back on PATH, a real `claude` never writes to $LCARS_DRIVE_SHIM_LOG, and the
# assertion still reads 0 — it cannot tell "nothing ran" from "the real thing
# ran and billed". A tripped fuse REFUSES to run the suite at all.
if [ ! -x "$SHIM_DIR/claude" ] || [ ! -x "$SHIM_DIR/copilot" ]; then
  printf 'SPEND FUSE TRIPPED: no counting claude/copilot at %s — REFUSING (would bill)\n' \
    "$SHIM_DIR" >&2
  exit 1
fi

# --- fixtures -------------------------------------------------------------

# new_repo — a real git repo, LCARS-shaped (.git/lcars/config.json), on main
# with one commit, plus a local bare "origin" so `push-gated` has something to
# push to for real.
new_repo() {
  # THE FENCE, MEASURED THE HARD WAY (S312 fix round 1). If $TMPROOT has gone —
  # a concurrently running suite sweeping $TMPDIR will do it — `mktemp -d` fails,
  # `$repo` is EMPTY, and every `git … "$repo"` below then operates on the CWD,
  # which is the LCARS CHECKOUT ITSELF: `git init --bare ""` made the real repo
  # bare, `git config user.email` overwrote the captain's identity in it, and
  # `git branch lcars/<id> main` left five junk refs. It happened. So an empty or
  # missing path is a REFUSAL, never a git command: no suite may write to the
  # repo it is testing.
  [ -n "${TMPROOT:-}" ] && [ -d "$TMPROOT" ] \
    || { echo "FENCE: TMPROOT is missing — refusing to run git with an empty path" >&2; exit 97; }
  local repo; repo="$(mktemp -d "$TMPROOT/repo.XXXXXX")" \
    || { echo "FENCE: mktemp failed under $TMPROOT — refusing" >&2; exit 97; }
  [ -n "$repo" ] && [ -d "$repo" ] \
    || { echo "FENCE: empty repo path from mktemp — refusing" >&2; exit 97; }
  local bare="$repo.git"
  git init -q --bare "$bare"
  git init -q -b main "$repo"
  git -C "$repo" config user.email t@example.com
  git -C "$repo" config user.name  Tester
  echo seed >"$repo/README.md"
  git -C "$repo" add -A
  git -C "$repo" commit -qm seed
  git -C "$repo" remote add origin "$bare"
  git -C "$repo" push -q -u origin main
  mkdir -p "$repo/.git/lcars/missions"
  cat >"$repo/.git/lcars/config.json" <<'JSON'
{
  "testCommand": "bash tests/run.sh",
  "engine": "copilot"
}
JSON
  echo "$repo"
}

# new_mission <repo> <id> <stage> [type] [parentMission]
new_mission() {
  local repo="$1" id="$2" stage="$3" type="${4:-feature}" parent="${5:-}"
  local d="$repo/.git/lcars/missions/$id"
  mkdir -p "$d"
  {
    printf '{\n'
    printf '  "id": "%s",\n' "$id"
    printf '  "stage": "%s",\n' "$stage"
    printf '  "type": "%s",\n' "$type"
    printf '  "title": "mission %s",\n' "$id"
    printf '  "branch": "lcars/%s",\n' "$id"
    [ -n "$parent" ] && printf '  "parentMission": "%s",\n' "$parent"
    printf '  "issue": "1"\n'
    printf '}\n'
  } >"$d/state.json"
  # A real branch for `worktree` to detach from.
  git -C "$repo" branch -q "lcars/$id" main 2>/dev/null || true
}

# A stub verb recorder. stub <path> <exit-code> [body]
stub() {
  local path="$1" rc="$2" body="${3:-}"
  mkdir -p "$(dirname "$path")"
  {
    printf '#!/usr/bin/env bash\n'
    printf 'printf "%%s\\n" "$0 $*" >> "$STUB_LOG"\n'
    [ -n "$body" ] && printf '%s\n' "$body"
    printf 'exit %s\n' "$rc"
  } >"$path"
  chmod +x "$path"
}

# ap — run the driver against a repo with all deps stubbed.
#
# TMPDIR IS PINNED INSIDE $TMPROOT. `worktree` (and `live-check`, which reuses
# it) makes its detached worktree and throwaway HOME under ${TMPDIR:-/tmp}, so
# with the real TMPDIR every run of this suite left a pair of directories
# behind for ever — 151 of them on this box before the pin. Inside $TMPROOT
# they are removed by `teardown` along with the repos that registered them,
# which is the S208/S209 rule (a suite cleans up everything it starts) applied
# to directories instead of processes. No `rm -rf` with a pattern is involved.
ap() {
  local repo="$1"; shift
  mkdir -p "$TMPROOT/tmp"
  TMPDIR="$TMPROOT/tmp" \
  LCARS_ECH_CWD="$repo" \
  STUB_LOG="$STUB_LOG" \
  LCARS_RUN_SCRIPT="$STUBS/run.sh" \
  LCARS_APPROVE_SCRIPT="$STUBS/approve.sh" \
  LCARS_XO_SCRIPT="$STUBS/xo.sh" \
  LCARS_RESPOND_SCRIPT="$STUBS/respond.sh" \
  LCARS_LOG_SCRIPT="${LOG_STUB:-$STUBS/log.sh}" \
  LCARS_FILE_SCRIPT="$STUBS/file.sh" \
  LCARS_RESOLVE_LOGS_SCRIPT="$STUBS/resolve-logs.sh" \
  LCARS_NOTIFY="$STUBS/notify.sh" \
  LCARS_CRONTAB_BIN="$STUBS/crontab" \
  LCARS_GH_BIN="${PF_GH:-$PFGH_YES}" \
  COPILOT_ALLOW_ALL="${PF_ALLOW_ALL-true}" \
  bash "$SCRIPT" "$@" </dev/null
}

STUBS="$TMPROOT/stubs"
STUB_LOG="$TMPROOT/stub.log"
: >"$STUB_LOG"
mkdir -p "$STUBS"
stub "$STUBS/run.sh"          0
stub "$STUBS/approve.sh"      0
stub "$STUBS/xo.sh"           0
stub "$STUBS/respond.sh"      0
stub "$STUBS/log.sh"          0
stub "$STUBS/file.sh"         0
stub "$STUBS/resolve-logs.sh" 0
# APPROVE_MERGES — the stub body of an approve that GENUINELY merges. A real
# merge is observable in the mission's OWN state.json (stage -> done), which is
# what `land` must check: approve ALSO has an exit-0-did-NOT-merge outcome, and
# gating on its exit code alone reported that one as a landing.
APPROVE_MERGES='m=""
while [ $# -gt 0 ]; do case "$1" in --mission) m="$2"; shift ;; esac; shift; done
s="$LCARS_ECH_CWD/.git/lcars/missions/$m/state.json"
[ -f "$s" ] && python3 - "$s" <<PY
import json,sys
p=sys.argv[1]; d=json.load(open(p)); d["stage"]="done"; json.dump(d,open(p,"w"))
PY'
stub "$STUBS/notify.sh"       0
# THE FORGE-CLI STUBS (S300 fix1). `gh auth status` is a preflight check now —
# no login, no pull request — so the suite must declare which answer it is
# measuring. A real `gh` would make the arms depend on the machine that runs
# them, which is the opposite of a measurement.
PFGH_YES="$STUBS/gh-logged-in"; printf '#!/usr/bin/env bash\nexit 0\n' >"$PFGH_YES"
PFGH_NO="$STUBS/gh-logged-out"; printf '#!/usr/bin/env bash\nprintf "not logged in\\n" >&2\nexit 1\n' >"$PFGH_NO"
chmod +x "$PFGH_YES" "$PFGH_NO"
# A crontab stub backed by one file, so `install` / `remove` are observable.
CRONFILE="$TMPROOT/crontab.txt"
: >"$CRONFILE"
cat >"$STUBS/crontab" <<'SH'
#!/usr/bin/env bash
if [ "${1:-}" = "-l" ]; then cat "$CRONFILE"; exit 0; fi
if [ "${1:-}" = "-" ]; then cat >"$CRONFILE"; exit 0; fi
if [ "${1:-}" = "-r" ]; then : >"$CRONFILE"; exit 0; fi
cat >"$CRONFILE"
SH
chmod +x "$STUBS/crontab"
export CRONFILE

# jget <file> <python-expression-over-d>  — read a value out of the JSON record
jget() { python3 - "$1" "$2" <<'PY'
import json,sys
d=json.load(open(sys.argv[1]))
try:
    v=eval(sys.argv[2],{"d":d})
except Exception:
    v=None
print("" if v is None else (v if isinstance(v,str) else json.dumps(v)))
PY
}

echo "=== status-obsolete-questions ==="

# --- F4e: `status` must not keep showing a question for a Mission that has ---
# already reached done. `next`/`preflight`/`watch` all share `withdraw_obsolete`
# (see board.py's obsolete-questions), but `status` reads `open_questions`
# directly and never calls it — so a run that only ever runs `status` (a very
# normal thing to do) keeps a dead question as the captain's top item for ever,
# even though the very same Mission is already shipped.
PF4E="$(new_repo)"
printf '{"schema": "lcars-work-order-v1", "id": "job-f4e", "merge_policy": "wait", "ceiling_policy": "ask"}' \
  >"$TMPROOT/f4e-work-order.json"
ap "$PF4E" init --spec "$TMPROOT/spec.md" --work-order "$TMPROOT/f4e-work-order.json" --scope M0 >/dev/null 2>&1
AP4E="$PF4E/.git/lcars/autopilot.json"
new_mission "$PF4E" lcars-landed-1 verify
ap "$PF4E" record 'missions.M0.id' lcars-landed-1 >/dev/null 2>&1
# A question naming the Mission, exactly as `land`/`write_pending` would record
# one (an earlier refused merge, a blocked logged bug, …) — injected directly so
# this measurement does not depend on the work-order-authority plumbing `land`
# itself needs, which is unrelated to what F4e is about.
python3 - "$AP4E" <<'PY'
import json, sys
p = sys.argv[1]
d = json.load(open(p))
d["questions"] = {"q1": {"id": "q1", "mission": "lcars-landed-1",
                         "what": "lcars-landed-1 could not be merged — see PR #334.",
                         "raisedAt": 1700000000}}
d["pending"] = dict(d["questions"]["q1"])
json.dump(d, open(p, "w"))
PY
check "F4e setup: one open question names the Mission" \
  "[ \"\$(jget '$AP4E' 'len([q for q in d[\"questions\"].values() if not q.get(\"answeredAt\")])')\" = 1 ] && [ \"\$(jget '$AP4E' 'd[\"pending\"][\"mission\"]')\" = 'lcars-landed-1' ]"
# The Mission then reaches done through some OTHER route (the captain merged
# the PR himself; a later `land` succeeded in a way this scratch rig cannot
# simulate) — the only fact that matters is state.json now says done while
# the stale question from the earlier refusal is still sitting unanswered.
new_mission "$PF4E" lcars-landed-1 done
pf4e_status="$(ap "$PF4E" status 2>&1)"
check "F4e status must not surface a question for a Mission that is already done" \
  "printf '%s' \"\$pf4e_status\" | qgrep -q 'open questions for the captain: none'"
check "F4e the stale question is withdrawn on the record, not silently kept open" \
  "[ \"\$(jget '$AP4E' 'len([q for q in d[\"questions\"].values() if not q.get(\"answeredAt\")])')\" = 0 ]"
check "F4e it was withdrawn, never deleted" \
  "[ \"\$(jget '$AP4E' 'len(d[\"questions\"])')\" = 1 ] && [ -n \"\$(jget '$AP4E' 'next(iter(d[\"questions\"].values())).get(\"withdrawnAt\")')\" ]"


echo "=== status-obsolete-questions: $pass passed, $fail failed ==="
[ "$fail" -eq 0 ]
