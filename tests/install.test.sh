#!/usr/bin/env bash
#
# Tests for Session 79: install.sh puts `lcars-viewscreen` (+ `lcars-serve`
# alias) launchers on ~/.local/bin so the viewscreen is a real on-PATH command
# from any shell, on either CLI.
#
# The launchers are generated wrappers that `exec` the repo's real
# viewscreen.sh / serve.sh by ABSOLUTE path — so they survive viewscreen.sh's
# WEB_DIR trap (WEB_DIR = $SKILL_DIR/../../web) which a naive symlink would break.
#
# Everything is env-injected so tests use temp dirs only and NEVER touch the real
# ~/.local/bin, ~/.claude, or ~/.copilot:
#   LCARS_BIN_DEST              the PATH launcher dir   (default ~/.local/bin)   <-- NEW (S79)
#   LCARS_SKILLS_DEST           the ~/.claude/skills dest
#   LCARS_COPILOT_PLUGINS_DIR   the Copilot plugins dir
#   LCARS_COPILOT_CONFIG        the Copilot config.json
#   LCARS_COPILOT_BIN           the copilot binary (the "installed?" probe)
#
# Usage: bash tests/install.test.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

# qgrep: drain stdin fully before grepping (mirrors install-copilot.test.sh) so a
# piped `grep -q` never SIGPIPEs an upstream producer into a phantom failure under
# `set -o pipefail`.
# qgrep reads stdin ONLY when no FILE operand was given. Draining stdin first
# is what keeps a piped `grep -q` from SIGPIPE-ing a still-writing producer and
# flipping a genuine match into a phantom failure under `set -o pipefail`. But
# draining when a FILE was passed reads INHERITED stdin: from a terminal that
# blocks forever, and with stdin closed it silently returns empty and the
# assertion passes by accident. So count the non-option operands ("--" ends the
# options; no call site uses -e/-f, which take an argument) and hand the file
# form straight to grep. Output and exit status match grep in both shapes.
qgrep() {
  local _qg_a _qg_in _qg_n=0 _qg_opt=1
  for _qg_a in "$@"; do
    if [ "$_qg_opt" = 1 ] && [ "$_qg_a" = "--" ]; then _qg_opt=0; continue; fi
    if [ "$_qg_opt" = 1 ] && [ "$_qg_a" != "${_qg_a#-}" ] && [ "$_qg_a" != "-" ]; then continue; fi
    _qg_n=$((_qg_n + 1))
  done
  if [ "$_qg_n" -ge 2 ]; then grep "$@"; return; fi
  _qg_in="$(cat)"; grep "$@" <<<"$_qg_in"
}

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL="$REPO_ROOT/install.sh"
WEB_DIR="$REPO_ROOT/web"

pass=0
fail=0
test_temp_dir TMPROOT "${TMPDIR:-.}/lcars-install.XXXXXX"
TMPROOT="$(cd "$TMPROOT" && pwd)"
trap 'test_cleanup "$TMPROOT"' EXIT

ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

# Build a fresh isolated env: temp bin dest, temp claude dest, copilot ABSENT
# (so we exercise the graceful-degrade path and never touch a real copilot).
new_env() {
  local e; e="$(mktemp -d "$TMPROOT/env.XXXX")"
  mkdir -p "$e/bin" "$e/claude-skills" "$e/copilot/_direct"
  echo "$e"
}

# Run install.sh against an env dir. $2, if set, is an extra PATH value to expose
# (so we can control whether LCARS_BIN_DEST is on PATH for the hint test).
run_install() {
  local e="$1"; local extra_path="${2:-}"
  LCARS_INSTALL_PREFIX="$e/inst" \
  LCARS_BIN_DEST="$e/bin" \
  LCARS_SKILLS_DEST="$e/claude-skills" \
  LCARS_AGENTS_DEST="$e/claude-agents" \
  LCARS_COPILOT_PLUGINS_DIR="$e/copilot/_direct" \
  LCARS_COPILOT_CONFIG="$e/copilot/config.json" \
  LCARS_COPILOT_BIN="$e/definitely-no-copilot" \
  PATH="${extra_path:+$extra_path:}$PATH" \
    bash "$INSTALL" >"$e/out.txt" 2>&1
}

SKILL_COUNT="$(find "$REPO_ROOT/skills" -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ')"

echo "install (PATH launchers)"

[ -f "$INSTALL" ] || { echo "install.sh not found at $INSTALL"; exit 1; }

# ==========================================================================
# Behaviour 1 + 2: launchers exist and are executable in the bin dest.
# ==========================================================================
e1="$(new_env)"
run_install "$e1"

check "1. lcars-viewscreen launcher exists in the bin dest" \
  "[ -f '$e1/bin/lcars-viewscreen' ]"
check "1. lcars-viewscreen launcher is executable" \
  "[ -x '$e1/bin/lcars-viewscreen' ]"
check "2. lcars-serve alias launcher exists in the bin dest" \
  "[ -f '$e1/bin/lcars-serve' ]"
check "2. lcars-serve alias launcher is executable" \
  "[ -x '$e1/bin/lcars-serve' ]"

# the launcher bakes the repo's ABSOLUTE script path (survives a pull / WEB_DIR trap)
check "1. lcars-viewscreen launcher execs the repo's viewscreen.sh by absolute path" \
  "qgrep -q -- '$REPO_ROOT/skills/lcars-viewscreen/viewscreen.sh' < '$e1/bin/lcars-viewscreen'"
check "2. lcars-serve launcher execs the repo's serve.sh by absolute path" \
  "qgrep -q -- '$REPO_ROOT/skills/lcars-viewscreen/serve.sh' < '$e1/bin/lcars-serve'"

# S128: `lcars launch` documents an escape hatch ($LCARS_WORKTREE_SETUP_CMD) that
# was UNREACHABLE from either surface a person uses — the viewscreen button runs
# in the daemon's own environment, and there was no shell command to set it on.
# A real on-PATH `lcars-launch` makes it reachable from any shell:
#   LCARS_WORKTREE_SETUP_CMD='pnpm install --no-frozen-lockfile' lcars-launch <id>
check "2b. lcars-launch launcher exists and is executable in the bin dest" \
  "[ -f '$e1/bin/lcars-launch' ] && [ -x '$e1/bin/lcars-launch' ]"
check "2b. lcars-launch launcher execs the repo's launch.sh by absolute path" \
  "qgrep -q -- '$REPO_ROOT/skills/lcars-launch/launch.sh' < '$e1/bin/lcars-launch'"

# S277: the EEH's three documents tell the MODEL to run a script by name, and
# they used to name `bash ~/.claude/skills/lcars-eeh/<script>`. That path is
# Claude Code's install location; a Copilot-only machine has no `~/.claude` at
# all. The S277 spike watched a real Copilot turn obey that prose literally,
# take exit 127, report the error and STOP — it never fell back to the
# `~/.copilot` plugin mount it had just loaded the skill from. So the prose now
# names on-PATH commands, and the commands have to exist.
check "2c. lcars-eeh launcher exists and is executable in the bin dest" \
  "[ -f '$e1/bin/lcars-eeh' ] && [ -x '$e1/bin/lcars-eeh' ]"
check "2c. lcars-eeh launcher execs the repo's eeh.sh by absolute path" \
  "qgrep -q -- '$REPO_ROOT/skills/lcars-eeh/eeh.sh' < '$e1/bin/lcars-eeh'"
check "2d. lcars-ech launcher exists and is executable in the bin dest" \
  "[ -f '$e1/bin/lcars-ech' ] && [ -x '$e1/bin/lcars-ech' ]"
check "2d. lcars-ech launcher execs the repo's ech.sh by absolute path" \
  "qgrep -q -- '$REPO_ROOT/skills/lcars-eeh/ech.sh' < '$e1/bin/lcars-ech'"

# S444: `lcars standup` is a CLI *skill* — it only runs with an assistant in the
# loop. A shell-driven ECH (a cron line, a headless driver, any program with no
# model in the loop) could not call it at all, so the themed "Ship's log" page
# — standup.py / publish.py / template.html, which already exist — never got
# emitted on that path; a human hand-composed a differently-shaped report every
# round instead. This on-PATH launcher is the same wrapper pattern as the five
# above, wired at the existing standup.sh shim, so the recorded page is one
# fixed format the captain can edit once and expect everywhere.
check "2e. lcars-standup launcher exists and is executable in the bin dest" \
  "[ -f '$e1/bin/lcars-standup' ] && [ -x '$e1/bin/lcars-standup' ]"
check "2e. lcars-standup launcher execs the repo's standup.sh by absolute path" \
  "qgrep -q -- '$REPO_ROOT/skills/lcars-standup/standup.sh' < '$e1/bin/lcars-standup'"

# ==========================================================================
# Behaviour 3: running the launcher resolves WEB_DIR correctly — it reaches the
# repo's web/ dir, NOT a broken ../../bin/../web. Prove with a stubbed python
# that echoes its cwd + argv, LCARS_WEB_DIR UNSET, LCARS_SERVE_NO_OPEN=1.
# ==========================================================================
PYSTUB="$TMPROOT/py-echo"
cat >"$PYSTUB" <<'SH'
#!/usr/bin/env bash
printf 'CWD: %s\n' "$PWD"
printf 'ARGV: %s\n' "$*"
exit 0
SH
chmod +x "$PYSTUB"

# A repo to be "launched in" (so viewscreen.sh's git resolution has a tree).
LAUNCH_REPO="$TMPROOT/launchrepo"
mkdir -p "$LAUNCH_REPO/.git/lcars"
( cd "$LAUNCH_REPO" && git init -q 2>/dev/null )

# Invoke the INSTALLED launcher with LCARS_WEB_DIR unset; the stubbed python
# prints the cwd it was launched from, which must be the repo's web/ dir.
# LCARS_VIEWSCREEN_ALLOW_AI=1 is REQUIRED here, and its absence is why these two
# checks were red on main as well as on every branch: viewscreen.sh refuses to
# start the daemon inside a Claude Code / Copilot session (CLAUDECODE=1) and
# prints the "open a new Terminal" note instead, so the stubbed python never ran
# and no `CWD:` line was ever produced. viewscreen.sh documents this exact bypass
# for "headless automation that really wants the daemon here" — which is what a
# test is. The launcher's WEB_DIR resolution was never at fault: with the bypass
# set it prints `CWD: <repo>/web`, the value this check has always asserted.
runout="$(cd "$LAUNCH_REPO" && \
  LCARS_VIEWSCREEN_ALLOW_AI=1 \
  LCARS_PYTHON_BIN="$PYSTUB" LCARS_SERVE_NO_OPEN=1 \
  "$e1/bin/lcars-viewscreen" --open 2>&1)"
check "3. launcher resolves WEB_DIR to the repo's web/ (not a broken ../../web)" \
  "printf '%s' \"\$runout\" | qgrep -q -- 'CWD: $WEB_DIR'"
check "3. lcars-serve alias resolves WEB_DIR identically" \
  "[ \"\$(cd '$LAUNCH_REPO' && LCARS_VIEWSCREEN_ALLOW_AI=1 LCARS_PYTHON_BIN='$PYSTUB' LCARS_SERVE_NO_OPEN=1 '$e1/bin/lcars-serve' --open 2>&1 | grep -c -- 'CWD: $WEB_DIR')\" -ge 1 ]"
# CONTROL: without the bypass the launcher must REFUSE and say why — so the two
# checks above can never go green by the guard quietly disappearing.
check "3. CONTROL: without the bypass it refuses inside an AI session and says so" \
  "[ \"\${CLAUDECODE:-}\" != 1 ] || { out3c=\"\$(cd '$LAUNCH_REPO' && LCARS_PYTHON_BIN='$PYSTUB' LCARS_SERVE_NO_OPEN=1 '$e1/bin/lcars-viewscreen' --open 2>&1)\"; grep -qi 'NOT started' <<<\"\$out3c\" && ! grep -q 'CWD:' <<<\"\$out3c\"; }"

# ==========================================================================
# Behaviour 4: re-running install.sh is idempotent — launchers still point at the
# repo, no .bak churn (our own generated launchers are not treated as foreign).
# ==========================================================================
run_install "$e1"
baks="$(find "$e1/bin" -maxdepth 1 -name 'lcars-viewscreen.bak.*' | wc -l | tr -d ' ')"
check "4. re-install creates NO .bak churn for our own launcher" \
  "[ '$baks' -eq 0 ]"
check "4. re-install: lcars-viewscreen still execs the repo viewscreen.sh" \
  "qgrep -q -- '$REPO_ROOT/skills/lcars-viewscreen/viewscreen.sh' < '$e1/bin/lcars-viewscreen'"
check "4. re-install: the two S277 EEH launchers are idempotent too" \
  "[ \"\$(find '$e1/bin' -maxdepth 1 -name 'lcars-eeh' | wc -l | tr -d ' ')\" -eq 1 ] && [ \"\$(find '$e1/bin' -maxdepth 1 -name 'lcars-ech' | wc -l | tr -d ' ')\" -eq 1 ] && [ \"\$(find '$e1/bin' -maxdepth 1 -name 'lcars-eeh.bak.*' -o -maxdepth 1 -name 'lcars-ech.bak.*' | wc -l | tr -d ' ')\" -eq 0 ]"
check "4. re-install: exactly one lcars-viewscreen + one lcars-serve in bin" \
  "[ \"\$(find '$e1/bin' -maxdepth 1 -name 'lcars-viewscreen' | wc -l | tr -d ' ')\" -eq 1 ] && [ \"\$(find '$e1/bin' -maxdepth 1 -name 'lcars-serve' | wc -l | tr -d ' ')\" -eq 1 ]"

# ==========================================================================
# Behaviour 5: a pre-existing NON-ours real file at the launcher path is backed
# up (.bak.$$), not clobbered.
# ==========================================================================
e5="$(new_env)"
printf '#!/bin/sh\necho i was here first\n' >"$e5/bin/lcars-viewscreen"
chmod +x "$e5/bin/lcars-viewscreen"
run_install "$e5"
check "5. a pre-existing foreign lcars-viewscreen is backed up (.bak.*)" \
  "[ \"\$(find '$e5/bin' -maxdepth 1 -name 'lcars-viewscreen.bak.*' | wc -l | tr -d ' ')\" -ge 1 ]"
check "5. the backed-up file preserved the original content" \
  "qgrep -q 'i was here first' < \"\$(find '$e5/bin' -maxdepth 1 -name 'lcars-viewscreen.bak.*' | head -1)\""
check "5. the launcher path now holds OUR generated wrapper" \
  "qgrep -q -- '$REPO_ROOT/skills/lcars-viewscreen/viewscreen.sh' < '$e5/bin/lcars-viewscreen'"

# ==========================================================================
# Behaviour 6: PATH hint printed only when LCARS_BIN_DEST is NOT on PATH.
# ==========================================================================
e6a="$(new_env)"
run_install "$e6a"   # bin dest NOT on PATH
check "6. prints add-to-PATH hint when bin dest is NOT on PATH" \
  "qgrep -qi 'PATH' < '$e6a/out.txt'"
check "6. the hint mentions the bin dest path" \
  "qgrep -q -- '$e6a/bin' < '$e6a/out.txt'"

e6b="$(new_env)"
run_install "$e6b" "$e6b/bin"   # bin dest IS on PATH (passed as extra_path)
# The pattern here must name the BIN-DEST hint SPECIFICALLY. It used to be
# `not on .*PATH`, which also matched install.sh's entirely correct and
# unrelated "Claude CLI not on PATH — install it before running lcars
# commands." So this check passed only on a machine that HAS an AI CLI
# installed, and went red on a clean runner — the exact property the CI gate
# exists to protect (found by S283's first real Actions run). "ACTION NEEDED"
# occurs once in install.sh, in the bin-dest block, and the dest path pins it
# to THIS install.
check "6. prints NO add-to-PATH hint when bin dest IS already on PATH" \
  "! qgrep -q 'ACTION NEEDED' < '$e6b/out.txt'"

# ==========================================================================
# Behaviour 7: the EXISTING claude symlink install + copilot-absent graceful
# path still pass (no regression to install.sh's current behaviour).
# ==========================================================================
e7="$(new_env)"
rc7=0
run_install "$e7" "$e7/bin" || rc7=$?
check "7. install still exits 0 with copilot absent" \
  "[ '$rc7' -eq 0 ]"
check "7. claude dest still has the lcars skill symlinked" \
  "[ -L '$e7/claude-skills/lcars' ]"
check "7. claude dest has all skills linked (count matches)" \
  "[ \"\$(find '$e7/claude-skills' -maxdepth 1 -type l | wc -l | tr -d ' ')\" -eq '$SKILL_COUNT' ]"
check "7. still prints the copilot-skipped note (graceful degrade)" \
  "qgrep -qi 'copilot' < '$e7/out.txt'"
check "7. does NOT create a copilot symlink when copilot is absent" \
  "[ ! -L '$e7/copilot/_direct/lcars' ]"

# ==========================================================================
# Behaviour 8: LCARS_INSTALL_PREFIX — ONE variable gives a genuinely isolated
# install.
#
# install.sh writes to FOUR destinations and only one of them is obvious. On
# 2026-09-11 an "isolated" install that set only LCARS_SKILLS_DEST still
# rewrote the captain's three ~/.local/bin launchers to exec an unmerged
# worktree and repointed his ~/.copilot plugin at it; it had to be repaired by
# hand. LCARS_INSTALL_PREFIX derives ALL FOUR from one directory, so a session
# or test can install off a WIP branch without touching a live surface.
#
# HOME is redirected to an empty dir for the duration so this test can assert
# the real default paths are never created. LCARS_COPILOT_BIN is pointed at
# /usr/bin/true — a binary that exists and is never executed beyond
# `command -v` — so the copilot half runs deterministically whether or not the
# machine has Copilot installed. It is NOT one of the four destinations.
# ==========================================================================
pfx="$(mktemp -d "$TMPROOT/prefix.XXXX")/inst"
fakehome="$(mktemp -d "$TMPROOT/fakehome.XXXX")"
pout="$TMPROOT/prefix-out.txt"
rc8=0
env -u LCARS_SKILLS_DEST -u LCARS_AGENTS_DEST -u LCARS_BIN_DEST -u LCARS_COPILOT_PLUGINS_DIR \
    -u LCARS_COPILOT_CONFIG \
    HOME="$fakehome" \
    LCARS_INSTALL_PREFIX="$pfx" \
    LCARS_COPILOT_BIN=/usr/bin/true \
    bash "$INSTALL" >"$pout" 2>&1 || rc8=$?

check "8. a prefix-only install off PATH exits 1 and says NOT READY" \
  "[ '$rc8' -eq 1 ] && grep -q 'NOT READY' '$pout'"
check "8. skills land under the prefix (not ~/.claude/skills)" \
  "[ -L '$pfx/claude-skills/lcars' ]"
check "8. all skills are linked under the prefix (count matches)" \
  "[ \"\$(find '$pfx/claude-skills' -maxdepth 1 -type l | wc -l | tr -d ' ')\" -eq '$SKILL_COUNT' ]"
check "8. launchers land under the prefix (not ~/.local/bin)" \
  "[ -x '$pfx/bin/lcars-viewscreen' ] && [ -x '$pfx/bin/lcars-serve' ] && [ -x '$pfx/bin/lcars-launch' ]"
check "8. the agent symlink lands under the prefix and still resolves" \
  "[ -L '$pfx/claude-agents/ech.md' ] && cmp -s '$REPO_ROOT/agents/ech.md' '$pfx/claude-agents/ech.md'"
if command -v jq >/dev/null 2>&1; then
  check "8. the Copilot plugin symlink lands under the prefix" \
    "[ -L '$pfx/copilot-plugins/lcars' ]"
  check "8. the Copilot config lands under the prefix" \
    "[ -f '$pfx/copilot-config.json' ]"
else
  ok "8. (copilot plugin/config assertions skipped — no jq on PATH)"
  ok "8. (copilot config assertion skipped — no jq on PATH)"
fi

# …and NOTHING under the (fake) HOME: these are the four real default paths.
check "8. leaves \$HOME/.claude untouched" "[ ! -e '$fakehome/.claude' ]"
check "8. leaves \$HOME/.local/bin untouched" "[ ! -e '$fakehome/.local' ]"
check "8. leaves \$HOME/.copilot untouched (plugins dir AND config.json)" \
  "[ ! -e '$fakehome/.copilot' ]"

# ==========================================================================
# Behaviour 9: the four individual variables still work and still OVERRIDE the
# prefix (back-compat — every existing test and doc sets them directly).
# ==========================================================================
pfx9="$(mktemp -d "$TMPROOT/prefix9.XXXX")/inst"
e9="$(new_env)"
fakehome9="$(mktemp -d "$TMPROOT/fakehome9.XXXX")"
rc9=0
env HOME="$fakehome9" \
    LCARS_INSTALL_PREFIX="$pfx9" \
    LCARS_SKILLS_DEST="$e9/claude-skills" \
    LCARS_AGENTS_DEST="$e9/claude-agents" \
    LCARS_BIN_DEST="$e9/bin" \
    LCARS_COPILOT_PLUGINS_DIR="$e9/copilot/_direct" \
    LCARS_COPILOT_CONFIG="$e9/copilot/config.json" \
    LCARS_COPILOT_BIN=/usr/bin/true \
    bash "$INSTALL" >"$e9/out.txt" 2>&1 || rc9=$?
check "9. an explicit LCARS_SKILLS_DEST still wins over the prefix" \
  "[ -L '$e9/claude-skills/lcars' ] && [ ! -e '$pfx9/claude-skills' ]"
check "9. an explicit LCARS_AGENTS_DEST wins over the prefix and resolves" \
  "[ -L '$e9/claude-agents/ech.md' ] && cmp -s '$REPO_ROOT/agents/ech.md' '$e9/claude-agents/ech.md' && [ ! -e '$pfx9/claude-agents' ]"
check "9. an explicit LCARS_BIN_DEST still wins over the prefix" \
  "[ -x '$e9/bin/lcars-viewscreen' ] && [ ! -e '$pfx9/bin' ]"
if command -v jq >/dev/null 2>&1; then
  check "9. explicit Copilot dest vars still win over the prefix" \
    "[ -L '$e9/copilot/_direct/lcars' ] && [ -f '$e9/copilot/config.json' ] && [ ! -e '$pfx9/copilot-plugins' ] && [ ! -e '$pfx9/copilot-config.json' ]"
else
  ok "9. (explicit Copilot dest override skipped — no jq on PATH)"
fi
check "9. the override install also leaves \$HOME untouched" \
  "[ ! -e '$fakehome9/.claude' ] && [ ! -e '$fakehome9/.local' ] && [ ! -e '$fakehome9/.copilot' ]"

# ==========================================================================
# Behaviour 10: the header block NAMES all four destinations and says that
# setting only one of them does NOT isolate the install. A rule without its
# reason gets undone, and this one cost a hand repair.
# ==========================================================================
check "10. the header names all SIX destination variables" \
  "grep -q 'LCARS_SKILLS_DEST' '$INSTALL' && grep -q 'LCARS_AGENTS_DEST' '$INSTALL' && grep -q 'LCARS_BIN_DEST' '$INSTALL' && grep -q 'LCARS_COPILOT_PLUGINS_DIR' '$INSTALL' && grep -q 'LCARS_COPILOT_CONFIG' '$INSTALL' && grep -q 'LCARS_VERSION_STAMP' '$INSTALL'"
# S197 fix round: there was a FIFTH $HOME destination nobody had counted —
# skills/lcars-version/check.sh's throttle stamp, default
# $HOME/.claude/lcars-version-check. The prefix did not derive it, so under an
# isolated install the stamp was always absent, the throttle never engaged, and
# every call ran `git fetch origin main` — which BLOCKS on a credential prompt
# against a network origin, even with stdin closed (measured: 600 s hung). A
# header that says "four" is how a sixth one gets missed next time.
check "10. the header says SIX destinations, not four or five" \
  "grep -q 'WRITES TO SIX DESTINATIONS' '$INSTALL' && ! grep -qE 'WRITES TO (FOUR|FIVE) DESTINATIONS' '$INSTALL'"
check "10. the header says the prefix derives the version-check stamp too" \
  "grep -qE 'version-check' '$INSTALL'"
check "10. the header warns that setting only ONE does not isolate the install" \
  "grep -qi 'does NOT isolate' '$INSTALL'"
check "10. the header documents LCARS_INSTALL_PREFIX as the one-variable cure" \
  "grep -q 'LCARS_INSTALL_PREFIX' '$INSTALL'"

# ==========================================================================
# Behaviour 11 (S277): the launcher is a PASS-THROUGH, not a second
# implementation. `lcars-ech <verb>` must be byte-identical to
# `bash skills/lcars-eeh/ech.sh <verb>` — same stdout, same stderr,
# same exit code — because HOLOGRAM-COMMAND-MODE.md's headings are locked to the script's
# own output and a wrapper that reformatted anything would break that contract
# silently on the CLI that has no `~/.claude`.
# ==========================================================================
AP_REPO="$TMPROOT/ap-target"
mkdir -p "$AP_REPO"
( cd "$AP_REPO" && git init -q 2>/dev/null )
AP_SRC="$REPO_ROOT/skills/lcars-eeh/ech.sh"

# 11a. no autopilot.json yet — the refusal must match, exit code included.
direct_a="$(LCARS_ECH_CWD="$AP_REPO" bash "$AP_SRC" next 2>&1)"; drc_a=$?
launch_a="$(LCARS_ECH_CWD="$AP_REPO" "$e1/bin/lcars-ech" next 2>&1)"; lrc_a=$?
check "11a. lcars-ech next (no autopilot.json) is byte-identical to the script" \
  "[ \"\$direct_a\" = \"\$launch_a\" ] && [ $drc_a -eq $lrc_a ]"

# 11b. an initialised repo — the §-heading line `next` prints must come through
# the launcher unchanged (this is the line the model acts on).
printf 'a spec\n' >"$AP_REPO/spec.md"
# `init` refuses without BOTH an explicit work order — it records the operator's
# merge/ceiling permission, and nothing here is defaulted — and an installed
# heartbeat clock. The clock is ONE crontab line, so `crontab` is a STATEFUL
# FAKE backed by a file: a suite may not edit the captain's real crontab, and an
# exit-0 stub that forgets the line is not enough, because `init` verifies the
# clock by reading the table back.
export CRONFILE="$AP_REPO/crontab.txt"; : >"$CRONFILE"
cat >"$AP_REPO/crontab" <<'SH'
#!/usr/bin/env bash
if [ "${1:-}" = "-l" ]; then cat "$CRONFILE"; exit 0; fi
if [ "${1:-}" = "-" ]; then cat >"$CRONFILE"; exit 0; fi
if [ "${1:-}" = "-r" ]; then : >"$CRONFILE"; exit 0; fi
cat >"$CRONFILE"
SH
chmod +x "$AP_REPO/crontab"
cat >"$AP_REPO/fields.work-order.json" <<'WO'
{"schema": "lcars-work-order-v1", "id": "install-suite-job", "merge_policy": "wait", "ceiling_policy": "ask"}
WO
LCARS_CRONTAB_BIN="$AP_REPO/crontab" LCARS_ECH_CWD="$AP_REPO" \
  bash "$AP_SRC" heartbeat install >/dev/null 2>&1
LCARS_CRONTAB_BIN="$AP_REPO/crontab" LCARS_ECH_CWD="$AP_REPO" bash "$AP_SRC" init \
  --spec "$AP_REPO/spec.md" --scope M0 \
  --work-order "$AP_REPO/fields.work-order.json" >/dev/null 2>&1
direct_b="$(LCARS_ECH_CWD="$AP_REPO" bash "$AP_SRC" next 2>&1)"; drc_b=$?
launch_b="$(LCARS_ECH_CWD="$AP_REPO" "$e1/bin/lcars-ech" next 2>&1)"; lrc_b=$?
check "11b. lcars-ech next prints the PLAYBOOK heading, byte-identical" \
  "[ \"\$direct_b\" = \"\$launch_b\" ] && [ $drc_b -eq $lrc_b ] && printf '%s' \"\$launch_b\" | qgrep -q '^PLAYBOOK: ## '"

# 11c. and `lcars-eeh` is the brief, not a stub: run it through the launcher
# against a fixture checkout and confirm it is eeh.sh's own first line.
check "11c. lcars-eeh launcher prints eeh.sh's own brief header" \
  "LCARS_REPO='$REPO_ROOT' LCARS_EEH_CWD='$AP_REPO' LCARS_SKILLS_DEST='$e1/claude-skills' '$e1/bin/lcars-eeh' 2>&1 | qgrep -q 'LCARS EEH — the Emergency Engineering Hologram'"

# ==========================================================================
echo
printf 'install (PATH launchers): %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
