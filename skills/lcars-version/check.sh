#!/usr/bin/env bash
#
# check.sh — the ONE shared LCARS version check + ask-to-update helper.
#
# Interactive entry points (`lcars`, `lcars file`, the run start, the viewscreen
# launcher) call this in `ask` mode BEFORE their real work; headless paths
# (`run.sh drive`, `resolve-logs`) call it in `warn` mode. Either way it NEVER
# fails the calling verb — every path returns 0, and the callers guard it with
# `|| true` on top of that. The walk-away principle is inviolate: `warn` mode
# never prompts and never reads stdin.
#
# It is THROTTLED. A user-level stamp file records the last fetch epoch + the
# last-seen remote VERSION, so at most one `git fetch` runs per TTL window; a
# call inside the window reports from that cache with zero network. A fetch that
# cannot reach origin degrades to a one-line warning and continues.
#
# Verdicts (MULTIPLE can hold at once — every one that holds is emitted):
#   SOURCE_BEHIND  remote VERSION > running               → offer the full update
#   REPO_STALE     this repo's config lcarsVersion < running → offer `lcars update`.
#                  ALSO holds when the repo is LCARS-initialized but UNSTAMPED
#                  (no lcarsVersion key at all) — that repo predates versioning, so
#                  it definitely needs `lcars update` (REPO_PREDATES: a clean
#                  "predates" message, not "stamp () is behind"). A non-empty but
#                  MALFORMED stamp stays UNKNOWN (no nag); an uninitialized cwd is
#                  silent.
#   DRIFT          origin/main tip is ahead of the commit that last touched
#                  VERSION ("main has unversioned changes") → warn, name `lcars release`
#   CURRENT        none of the above                        → say nothing
#
# The full update touches ONLY the source's MAIN checkout, ONLY via
# `git pull --ff-only`, ONLY when it is on main AND clean AND fast-forwardable;
# every unsafe case (dirty / on a branch / a worktree holds main / diverged)
# prints a one-line reason and CONTINUES.
#
# Usage:  check.sh [ask|warn|report|update]   (default: warn — the safe one)
#   ask     terminal: prompt to update; otherwise report default No without reading
#   warn    headless: one human line per verdict, no prompt, no stdin
#   report  machine-readable KEY=VALUE verdict lines (the viewscreen daemon reads
#           these into meta.version); cache/throttle-identical to warn
#   update  run the update action non-interactively (the viewscreen button);
#           unsafe cases print their reason and exit 0
#
# Everything external is env-injected so tests stub every binary and pin time:
#   LCARS_VERSION_CHECK   "0" = global kill switch (no output, ZERO git calls)
#   LCARS_REPO            source root (default: resolved from this script's path)
#   LCARS_VERSION         running version (default: read $REPO/VERSION)
#   LCARS_VERSION_CWD     repo to inspect for its stamp (default: $PWD)
#   LCARS_GIT_BIN/GIT_BIN git binary                   (default: git)
#   LCARS_VERSION_STAMP   throttle stamp file  (default: $LCARS_INSTALL_PREFIX/version-check
#                         when that is set, else ~/.claude/lcars-version-check)
#   LCARS_VERSION_TTL     throttle window seconds       (default: 86400)
#   LCARS_NOW_EPOCH       "now" in epoch seconds        (default: date +%s)
#   LCARS_SESSION_ID      warning identity (else host/worker/terminal session,
#                         then the OS session id and its recorded start time)
#   LCARS_INSTALL_BIN     the installer            (default: $REPO/install.sh)
#   LCARS_UPDATE_BIN      the `lcars update` script (default: installed update.sh)
#   LCARS_GH_BIN          gh (forwarded to `lcars update`)
#
set -uo pipefail

MODE="${1:-warn}"
ASK_INTERACTIVE=0
[ -t 0 ] && ASK_INTERACTIVE=1

# --- global kill switch: zero output, ZERO git calls ----------------------
[ "${LCARS_VERSION_CHECK:-1}" = "0" ] && exit 0

# --- locate the LCARS checkout (mirrors version.sh / eeh.sh) ------------
SELF="${BASH_SOURCE[0]}"
SCRIPT_DIR="$(cd "$(dirname "$SELF")" && pwd -P)"
DEFAULT_REPO="$(cd "$SCRIPT_DIR/../.." 2>/dev/null && pwd -P)"
REPO="${LCARS_REPO:-$DEFAULT_REPO}"

. "$SCRIPT_DIR/version-lib.sh"
COMMON="$REPO/skills/lcars-init/lcars-common.sh"
[ -f "$COMMON" ] && . "$COMMON"

GIT_BIN="${LCARS_GIT_BIN:-${GIT_BIN:-git}}"
CWD="${LCARS_VERSION_CWD:-$PWD}"
# The throttle stamp is the FIFTH $HOME destination, and LCARS_INSTALL_PREFIX did
# not cover it. install.sh's prefix redirected four destinations; this one still
# defaulted into $HOME, so under any isolated install or redirected $HOME the
# stamp was ALWAYS absent, the throttle never engaged, and every single call ran
# `git fetch origin main`. Where origin is a network remote that fetch blocks on a
# credential prompt even with stdin closed — measured at 600 s, a hung test run.
# Deriving it from the prefix is what makes an isolated install throttle like a
# real one. An explicit LCARS_VERSION_STAMP still wins, exactly as the other four
# destination variables override the prefix.
if [ -n "${LCARS_VERSION_STAMP:-}" ]; then
  STAMP="$LCARS_VERSION_STAMP"
elif [ -n "${LCARS_INSTALL_PREFIX:-}" ]; then
  STAMP="$LCARS_INSTALL_PREFIX/version-check"
else
  STAMP="$HOME/.claude/lcars-version-check"
fi
TTL="${LCARS_VERSION_TTL:-86400}"
NOW="${LCARS_NOW_EPOCH:-$(date +%s 2>/dev/null || echo 0)}"
INSTALL_BIN="${LCARS_INSTALL_BIN:-$REPO/install.sh}"
UPDATE_BIN="${LCARS_UPDATE_BIN:-$HOME/.claude/skills/lcars-update/update.sh}"

say() { printf '%s\n' "$1" >&"${2:-1}"; }
diagnostic() { say "$1" "${LCARS_VERSION_WARN_FD:-2}"; }

warn_drift() {
  local rc=0
  "${LCARS_PYTHON_BIN:-python3}" - "$STAMP" "$REPO" 2>&"${LCARS_VERSION_WARN_FD:-2}" <<'PY' || rc=$?
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

try:
    session = next((key + ":" + os.environ[key] for key in
                    ("LCARS_SESSION_ID", "LCARS_WORKER_SESSION_ID",
                     "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID",
                     "COPILOT_SESSION_ID", "TERM_SESSION_ID") if os.environ.get(key)), None)
    if session is None:
        sid = os.getsid(0)
        started = subprocess.check_output(
            ["ps", "-p", str(sid), "-o", "lstart="], text=True).strip()
        session = f"os-session:{sid}:{started}"
    source = str(Path(sys.argv[2]).resolve())
    directory = Path(sys.argv[1] + ".drift-warnings")
    directory.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256((source + "\0" + session).encode()).hexdigest()
    # Exclusive creation elects one emitter even across concurrent cold verbs.
    try:
        receipt = (directory / key).open("x")
    except FileExistsError:
        sys.exit(1)
    with receipt:
        json.dump({"source": source, "session": session}, receipt)
except (OSError, ValueError, subprocess.SubprocessError) as error:
    print(f"LCARS drift warning: cannot record session receipt: {error}", file=sys.stderr)
    sys.exit(2)
PY
  [ "$rc" = 1 ] || diagnostic "⚠ LCARS main has unversioned changes — see \`lcars release\`."
}

# --- bounded ask-to-update read (a prompt nobody can answer must not wait) --
# `read -r` with no timeout blocks FOREVER when stdin is attached to a terminal
# or pipe that never delivers AND never closes — the `|| reply=""` fallback only
# fires on EOF, and an absent-but-inherited terminal is not EOF. Measured: a
# background `lcars file` sat 44 min inside this read, stopped, not slow.
#
# ASK mode checks stdin up front and never calls read_reply for non-terminal
# input: it reports No instead of printing a question nobody can answer.
# read_reply gets a terminal operator's answer WITHOUT ever blocking forever. Any answer
# that ARRIVES — typed at a real terminal, or piped/scripted in — is echoed
# verbatim on stdout and obeyed. When a terminal never answers it echoes "" (the [y/N]
# default = No) and explains on stderr, so an unattended run takes the documented
# safe default and continues.
#
# Two halves, per the fix brief:
#   * No terminal at all — knowable up front (`[ -t 0 ]` is false): there is no
#     interactive operator, so we cap the wait LOW. We still DRAIN a scripted
#     answer already queued in the pipe (so `echo y | lcars` and the suite's
#     scripted-"y" tests are honoured) — we do not skip the read outright, which
#     would discard that answer.
#   * A terminal that never answers (`[ -t 0 ]` is true): a real human gets a
#     GENEROUS but still bounded window to read the one-line prompt and reply;
#     if they never do, we default to No rather than block the calling verb.
# A closed/empty stdin is EOF and returns at once — already safe before this.
ASK_TIMEOUT="${LCARS_ASK_TIMEOUT:-60}"              # interactive: room to read + answer
ASK_TIMEOUT_NONTTY="${LCARS_ASK_TIMEOUT_NONTTY:-2}" # non-interactive: just drain a queued answer
read_reply() {
  local r="" t="$ASK_TIMEOUT"
  [ -t 0 ] || t="$ASK_TIMEOUT_NONTTY"
  if read -t "$t" -r r 2>/dev/null; then
    printf '%s' "$r"
  else
    printf ''
    if [ -t 0 ]; then
      printf '%s\n' "⚠ LCARS update prompt: no answer (timed out after ${t}s) — taking the default (No). Set LCARS_VERSION_CHECK=0 to silence." >&2
    else
      printf '%s\n' "⚠ LCARS update prompt: no operator to answer (no terminal / stdin never delivered) — taking the default (No). Set LCARS_VERSION_CHECK=0 to silence." >&2
    fi
  fi
}

# --- running version ------------------------------------------------------
if [ -n "${LCARS_VERSION:-}" ]; then
  RUNNING="$LCARS_VERSION"
else
  RUNNING="$(lcars_version_read_running "$REPO/VERSION")"
fi
# A missing/malformed running version can't anchor a comparison — degrade
# silently (a version check must NEVER be the thing that stops the verb).
version_valid "$RUNNING" || exit 0

# --- throttle: at most one `git fetch` per TTL window ---------------------
last_epoch=0; last_remote=""
if [ -f "$STAMP" ]; then
  last_epoch="$(sed -n '1p' "$STAMP" 2>/dev/null)"
  last_remote="$(sed -n '2p' "$STAMP" 2>/dev/null)"
  case "$last_epoch" in ''|*[!0-9]*) last_epoch=0 ;; esac
fi

REMOTE=""; FETCH_FAILED=0
age=$(( NOW - last_epoch ))
if [ -f "$STAMP" ] && [ "$age" -ge 0 ] && [ "$age" -lt "$TTL" ]; then
  # Fresh within the window — report from cache, NO fetch.
  REMOTE="$last_remote"
else
  # Stale (or first run) — fetch once, then restamp.
  # A VERSION CHECK MUST NEVER BE ABLE TO BLOCK A SESSION OR A TEST RUN.
  # With a network `origin` and no usable credential, `git fetch` asks for one —
  # and closing stdin is NOT a defence, because git never reads the prompt from
  # stdin. A tester measured 600.1 s hung against a GitHub origin under a fake
  # $HOME (where the throttle stamp is always absent, so every call fetches).
  #
  # Four routes have to be closed, and the obvious one is not the one that bites.
  # Traced on a real machine, the blocking call was:
  #   run_command: '/Applications/Visual Studio Code.app/.../git/dist/askpass.sh'
  #                'Username for https://github.com: '
  # i.e. $GIT_ASKPASS — an editor-supplied helper that waits forever for a GUI
  # answer. git PREFERS askpass over the terminal, so GIT_TERMINAL_PROMPT=0 alone
  # was never consulted and still hung (measured: 60 s, and 60 s again with
  # `-c credential.helper=` added). Emptying GIT_ASKPASS, SSH_ASKPASS (the same
  # trap for an ssh remote) and core.askPass (so a CONFIGURED helper cannot stand
  # in) makes git fall through to the terminal, which GIT_TERMINAL_PROMPT=0 then
  # refuses: 0.4 s, "could not read Username … terminal prompts disabled".
  #
  # An empty value is how git says "unset" for these, so this adds no helper.
  # Failing fast is the RIGHT degrade: the FETCH_FAILED branch below already
  # handles an unreachable origin as a one-line warning and continues. The
  # credential HELPER is deliberately left alone — it answers without prompting
  # when it has something, so clearing it would break legitimate private fetches
  # and buy nothing.
  if GIT_TERMINAL_PROMPT=0 GIT_ASKPASS= SSH_ASKPASS= \
     "$GIT_BIN" -C "$REPO" -c core.askPass= fetch origin main >/dev/null 2>&1; then
    REMOTE="$("$GIT_BIN" -C "$REPO" show origin/main:VERSION 2>/dev/null \
              | sed -n '/[^[:space:]]/{s/^[[:space:]]*//; s/[[:space:]]*$//; p; q;}')"
    mkdir -p "$(dirname "$STAMP")" 2>/dev/null || true
    printf '%s\n%s\n' "$NOW" "$REMOTE" >"$STAMP" 2>/dev/null || true
  else
    # Unreachable origin → degrade to a warning; fall back to any cached remote.
    FETCH_FAILED=1
    REMOTE="$last_remote"
  fi
fi

# --- verdicts (all that hold) ---------------------------------------------
SOURCE_BEHIND=0; DRIFT=0; REPO_STALE=0; REPO_PREDATES=0

if version_valid "$REMOTE" && [ "$(version_cmp "$REMOTE" "$RUNNING")" = "1" ]; then
  SOURCE_BEHIND=1
fi

# DRIFT: origin/main's tip is ahead of the commit that last touched VERSION —
# i.e. main moved without a version bump. Computed from the local origin/main ref
# (populated by the throttled fetch), so a cached call still evaluates it with no
# network. Skipped when origin/main is unknown.
if "$GIT_BIN" -C "$REPO" rev-parse --verify -q origin/main >/dev/null 2>&1; then
  vcommit="$("$GIT_BIN" -C "$REPO" rev-list -n1 origin/main -- VERSION 2>/dev/null)"
  if [ -n "$vcommit" ]; then
    # Count only REAL content commits since the last VERSION touch — `--no-merges`
    # excludes the PR merge commit itself, which always trails the bump under a
    # merge-commit workflow and would otherwise flag drift after EVERY merged PR.
    # Drift then means what it should: content landed on main without a bump.
    ahead="$("$GIT_BIN" -C "$REPO" rev-list --count --no-merges "${vcommit}..origin/main" 2>/dev/null)"
    case "$ahead" in ''|0|*[!0-9]*) : ;; *) DRIFT=1 ;; esac
  fi
fi

# REPO_STALE: this repo IS LCARS-initialized (config.json exists) but its stamp
# is behind — OR absent. An initialized repo whose config carries NO lcarsVersion
# key predates the versioning round, so it DEFINITELY needs `lcars update`
# (REPO_PREDATES → a clean "predates" message, not "stamp () is behind"). A
# non-empty but MALFORMED stamp stays UNKNOWN — never nag on garbage. An
# UNINITIALIZED cwd (no config.json) is silent (the `[ -f "$CONFIG" ]` guard).
STAMPED=""
CONFIG="$CWD/.git/lcars/config.json"
if [ -f "$CONFIG" ] && command -v lcars_config_get >/dev/null 2>&1; then
  STAMPED="$(lcars_config_get "$CONFIG" lcarsVersion)"
  if [ -z "$STAMPED" ]; then
    # initialized but never stamped ⇒ predates versioning ⇒ needs update.
    REPO_STALE=1; REPO_PREDATES=1
  elif version_valid "$STAMPED" && [ "$(version_cmp "$STAMPED" "$RUNNING")" = "-1" ]; then
    REPO_STALE=1
  fi
  # a non-empty but malformed stamp is intentionally left as unknown (no nag).
fi

# --- update actions (interactive only; each is a NO-FAIL, warn-and-continue) --
run_install() {
  say "  Reinstalling skills (./install.sh)…"
  if bash "$INSTALL_BIN" >/dev/null 2>&1; then
    say "  ✓ skills reinstalled."
  else
    say "  ⚠ install.sh failed — your skills may be stale; re-run ./install.sh by hand."
  fi
}

run_repo_update() {
  [ -d "$CWD/.git/lcars" ] || return 0
  say "  Restamping this repo (lcars update)…"
  if (
       cd "$CWD" || exit 1
       export LCARS_VERSION="$RUNNING"
       [ -n "${LCARS_GH_BIN:-}" ] && export LCARS_GH_BIN
       bash "$UPDATE_BIN" >/dev/null 2>&1
     ); then
    say "  ✓ repo restamped to $RUNNING."
  else
    say "  ⚠ lcars update failed — run \`lcars update\` here by hand."
  fi
}

do_full_update() {
  # The captain's clones are sacred: touch ONLY a clean main checkout, ONLY
  # fast-forward. Any unsafe state declines with a reason and continues.
  local branch dirty
  branch="$("$GIT_BIN" -C "$REPO" rev-parse --abbrev-ref HEAD 2>/dev/null)"
  if [ "$branch" != "main" ]; then
    say "  ⚠ source checkout is on '${branch:-?}', not main (main may be checked out in another worktree) — skipping the pull. Continuing on $RUNNING."
    return 0
  fi
  dirty="$("$GIT_BIN" -C "$REPO" status --porcelain 2>/dev/null)"
  if [ -n "$dirty" ]; then
    say "  ⚠ source main checkout is dirty — skipping the pull to protect your changes. Continuing on $RUNNING."
    return 0
  fi
  if ! "$GIT_BIN" -C "$REPO" merge-base --is-ancestor HEAD origin/main 2>/dev/null; then
    say "  ⚠ source main has diverged from origin (no fast-forward possible) — resolve it by hand. Continuing on $RUNNING."
    return 0
  fi
  say "  Pulling LCARS source (ff-only)…"
  if ! "$GIT_BIN" -C "$REPO" pull --ff-only origin main >/dev/null 2>&1; then
    say "  ⚠ git pull --ff-only failed — continuing on $RUNNING."
    return 0
  fi
  say "  ✓ source updated."
  # The pull moved the source forward, so the running version is now the remote
  # one — re-read it so the reinstall + repo restamp land on the NEW version.
  RUNNING="$(lcars_version_read_running "$REPO/VERSION")"
  version_valid "$RUNNING" || RUNNING="$REMOTE"
  run_install
  run_repo_update
}

# --- REPORT mode: machine-readable verdicts (the viewscreen daemon's source) --
# Cache/throttle semantics IDENTICAL to warn (no prompt, no stdin; the git fetch
# is bounded by the stamp file). Emits KEY=VALUE lines the daemon parses into
# meta.version — so the board's banner can NEVER drift from the CLI's verdicts,
# and the daemon never re-implements the check. Always exits 0.
if [ "$MODE" = "report" ]; then
  printf 'running=%s\n' "$RUNNING"
  [ -n "$REMOTE" ] && printf 'remote=%s\n' "$REMOTE"
  # the current repo's stamped LCARS version, so the banner can show from→to
  # (absent for an unstamped/predates repo — the banner treats that as "unstamped")
  [ -n "$STAMPED" ] && printf 'stamped=%s\n' "$STAMPED"
  [ "$FETCH_FAILED" = 1 ] && printf 'fetch_failed=1\n'
  [ "$SOURCE_BEHIND" = 1 ] && printf 'verdict=source_behind\n'
  if [ "$REPO_STALE" = 1 ]; then
    if [ "$REPO_PREDATES" = 1 ]; then printf 'verdict=repo_predates\n'
    else printf 'verdict=repo_stale\n'; fi
  fi
  [ "$DRIFT" = 1 ] && printf 'verdict=drift\n'
  exit 0
fi

# --- UPDATE mode: run the update action non-interactively (the board button) --
# Same actions the ask-mode 'y' path runs, but WITHOUT a prompt (the daemon
# already captured the captain's click). Unsafe cases (dirty / branched /
# diverged) print their one-line reason and exit 0, so the button surfaces the
# decline reason rather than failing. The captain's clones stay sacred.
if [ "$MODE" = "update" ]; then
  [ "$FETCH_FAILED" = 1 ] && \
    say "⚠ could not reach origin — continuing on the current version ($RUNNING)."
  if [ "$SOURCE_BEHIND" = 1 ]; then
    do_full_update
  elif [ "$REPO_STALE" = 1 ]; then
    run_repo_update
  else
    say "Already current ($RUNNING) — nothing to update."
  fi
  exit 0
fi

# --- report / act ---------------------------------------------------------
# A fetch failure is reported in BOTH modes (informational; never blocks).
[ "$FETCH_FAILED" = 1 ] && \
  diagnostic "⚠ LCARS version check: could not reach origin — continuing on the current version ($RUNNING)."

# CURRENT — nothing more to say.
if [ "$SOURCE_BEHIND" = 0 ] && [ "$REPO_STALE" = 0 ] && [ "$DRIFT" = 0 ]; then
  exit 0
fi

# --- WARN mode: one line per verdict, no prompt, no stdin -----------------
if [ "$MODE" != "ask" ]; then
  [ "$SOURCE_BEHIND" = 1 ] && \
    diagnostic "⚠ LCARS $REMOTE available (running $RUNNING) — run \`lcars\` interactively to update."
  if [ "$REPO_STALE" = 1 ]; then
    if [ "$REPO_PREDATES" = 1 ]; then
      diagnostic "⚠ this repo predates LCARS versioning — run \`lcars update\`."
    else
      diagnostic "⚠ this repo's LCARS stamp ($STAMPED) is behind the running version ($RUNNING) — run \`lcars update\`."
    fi
  fi
  [ "$DRIFT" = 1 ] && warn_drift
  exit 0
fi

# --- ASK mode: themed one-line prompt; default ENTER = No -----------------
# DRIFT is informational even here (the repair, `lcars release`, is manual — S130).
[ "$DRIFT" = 1 ] && warn_drift

if [ "$ASK_INTERACTIVE" = 0 ]; then
  if [ "$SOURCE_BEHIND" = 1 ]; then
    say "LCARS $REMOTE AVAILABLE — non-interactive stdin; taking the default (No). Holding at $RUNNING. Run \`lcars\` interactively to update."
  elif [ "$REPO_STALE" = 1 ]; then
    if [ "$REPO_PREDATES" = 1 ]; then
      say "LCARS REPO PREDATES VERSIONING — non-interactive stdin; taking the default (No). Holding this repo at unstamped. Run \`lcars update\`."
    else
      say "LCARS REPO STAMP $STAMPED BEHIND RUNNING $RUNNING — non-interactive stdin; taking the default (No). Holding this repo at $STAMPED. Run \`lcars update\`."
    fi
  fi
  exit 0
fi

if [ "$SOURCE_BEHIND" = 1 ]; then
  # The full update also restamps this repo, so it subsumes any REPO_STALE.
  printf 'LCARS %s AVAILABLE — ENGAGE UPDATE? [y/N] ' "$REMOTE"
  reply="$(read_reply)"
  case "$reply" in
    y|Y|yes|YES|Yes) do_full_update ;;
    *) say "Holding at $RUNNING." ;;
  esac
elif [ "$REPO_STALE" = 1 ]; then
  # Source is current; only this repo's stamp trails — offer JUST `lcars update`.
  if [ "$REPO_PREDATES" = 1 ]; then
    printf 'LCARS REPO PREDATES VERSIONING — RUN lcars update? [y/N] '
  else
    printf 'LCARS REPO STAMP %s BEHIND RUNNING %s — RUN lcars update? [y/N] ' "$STAMPED" "$RUNNING"
  fi
  reply="$(read_reply)"
  case "$reply" in
    y|Y|yes|YES|Yes) run_repo_update ;;
    *) say "Holding this repo at ${STAMPED:-unstamped}." ;;
  esac
fi

exit 0
