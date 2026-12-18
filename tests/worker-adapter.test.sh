#!/usr/bin/env bash
#
# Tests for the cold-worker CLI adapter (skills/lcars-run/worker-adapter.sh).
#
# The adapter is the ONE place that knows CLI-specific flags and tool NAMES.
# run.sh now speaks only role keywords + a cli id (basename of the worker bin).
# These unit tests are the regression lock on the Claude flags/tool-lists that
# run.sh used to hardcode in worker_tools() + the inline `-p … --allowedTools …`.
#
#   argv  <cli> <role> <outdir>  → flags, one per line (no prompt). Pure.
#   spawn <cli> <role> <outdir> <prompt> → run the cli one-shot, capture out/err.
#
# We stub `claude` with a recording binary (the LCARS_GH_BIN pattern) so spawn's
# argv + env are asserted without running anything real.
#
# Usage: bash tests/worker-adapter.test.sh

source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ADAPTER="${LCARS_WORKER_ADAPTER:-$REPO_ROOT/skills/lcars-run/worker-adapter.sh}"

pass=0
fail=0
mkdir -p .s399/tmp
test_temp_dir TMPROOT .s399/tmp/adapter.XXXXXX
TMPROOT="$(cd "$TMPROOT" && pwd)"
trap 'test_cleanup "$TMPROOT"' EXIT

ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

# A fake `claude` that records its full argv (one arg per line) to $CLAUDE_ARGV
# and its role/out env to $CLAUDE_ENV, then echoes something on stdout+stderr so
# we can prove capture. Records nothing about the prompt body beyond its presence.
make_claude_stub() { # path
  cat >"$1" <<'EOF'
#!/usr/bin/env bash
: >"$CLAUDE_ARGV"
for a in "$@"; do printf '%s\n' "$a" >>"$CLAUDE_ARGV"; done
printf 'role=%s out=%s\n' "${LCARS_WORKER_ROLE:-}" "${LCARS_WORK_OUT:-}" >"$CLAUDE_ENV"
printf 'STDOUT-MARKER\n'
printf 'STDERR-MARKER\n' >&2
exit 0
EOF
  chmod +x "$1"
}

echo "worker-adapter — the one CLI-specific seam (session 18)"

# --- 1. argv claude repo-read emits the exact 6 lines, order-sensitive --------
d1="$(mktemp -d "$TMPROOT/d.XXXX")"
A1="$(bash "$ADAPTER" argv claude repo-read "$d1")"
# S168 — the argv now carries a `--disallowedTools` pair as well. On claude
# `--allowedTools` only PRE-APPROVES and `--dangerously-skip-permissions` waives
# the rest, so the deny list is the only flag that actually takes a tool away;
# this lock moves with it rather than pinning the unfenced argv.
EXPECT_1='-p
--allowedTools
Read,Grep,Glob,Write
--disallowedTools
Edit,Bash,NotebookEdit,WebSearch,WebFetch
--output-format
text
--dangerously-skip-permissions'
EXPECT_1="$EXPECT_1
--settings
$d1/.load-policy/settings.json"
check "1. argv claude repo-read → exact 10 lines in order" \
  "[ \"\$A1\" = \"\$EXPECT_1\" ]"

# --- 2. each role yields TODAY's Claude tool list (regression lock) ------------
tool_line() { bash "$ADAPTER" argv claude "$1" "$TMPROOT" | sed -n '3p'; }
check "2a. repo-read     → Read,Grep,Glob,Write" \
  "[ \"\$(tool_line repo-read)\" = 'Read,Grep,Glob,Write' ]"
check "2b. repo-read-web → +WebSearch,WebFetch" \
  "[ \"\$(tool_line repo-read-web)\" = 'Read,Grep,Glob,Write,WebSearch,WebFetch' ]"
check "2c. repo-write    → +Edit,Bash" \
  "[ \"\$(tool_line repo-write)\" = 'Read,Grep,Glob,Write,Edit,Bash' ]"
check "2d. default       → Read (the old \`*\` case)" \
  "[ \"\$(tool_line default)\" = 'Read' ]"

# argv never emits the prompt — purely flags.
check "2e. argv emits exactly 10 lines (no prompt)" \
  "[ \"\$(bash \"$ADAPTER\" argv claude repo-read \"$d1\" | wc -l | tr -d ' ')\" = '10' ]"

# --- 3. spawn runs the (stubbed) claude with -p <prompt> + flags, captures -----
d3="$(mktemp -d "$TMPROOT/d.XXXX")"
make_claude_stub "$d3/claude"
export CLAUDE_ARGV="$d3/argv.log" CLAUDE_ENV="$d3/env.log"
LCARS_WORKER_BIN="$d3/claude" bash "$ADAPTER" spawn claude repo-read "$d3/out" "THE PROMPT BODY"
# Byte-for-byte the call: -p <prompt> --allowedTools <list> --output-format text
# --dangerously-skip-permissions (headless auto-approve; see adapter claude case).
EXPECT_PROMPT='THE PROMPT BODY

NO-SYNTHETIC-LOAD RULE: never manufacture CPU load to reproduce a flake.
No spinners, stress generators, or empty unbounded busy loops. Run the real
failing test instead. Genuinely CPU-heavy test suites and builds are allowed.
This command-time mistake fence is not isolation against a determined worker.'
EXPECT_ARGV="-p
$EXPECT_PROMPT
--allowedTools
Read,Grep,Glob,Write
--disallowedTools
Edit,Bash,NotebookEdit,WebSearch,WebFetch
--output-format
text
--dangerously-skip-permissions
--settings
$d3/out/.load-policy/settings.json"
check "3a. spawn argv = -p <prompt> --allowedTools <list> --output-format text --dangerously-skip-permissions" \
  "[ \"\$(cat \"$d3/argv.log\")\" = \"\$EXPECT_ARGV\" ]"
check "3b. spawn sets LCARS_WORKER_ROLE + LCARS_WORK_OUT" \
  "grep -q 'role=repo-read out=$d3/out' \"$d3/env.log\""
check "3c. spawn captures stdout → <outdir>/.worker.out" \
  "grep -q STDOUT-MARKER \"$d3/out/.worker.out\""
check "3d. spawn captures stderr → <outdir>/.worker.err" \
  "grep -q STDERR-MARKER \"$d3/out/.worker.err\""

# --- 3e. spawn never fails the caller, even when the cli exits non-zero --------
d3e="$(mktemp -d "$TMPROOT/d.XXXX")"
cat >"$d3e/claude" <<'EOF'
#!/usr/bin/env bash
exit 17
EOF
chmod +x "$d3e/claude"
LCARS_WORKER_BIN="$d3e/claude" bash "$ADAPTER" spawn claude repo-read "$d3e/out" "p"; rc=$?
check "3e. spawn returns 0 even when the worker exits non-zero (|| true)" \
  "[ \"$rc\" = '0' ]"

# --- 4. unknown cli AND unknown role each exit non-zero -----------------------
# (copilot is now a KNOWN cli — use a genuinely-unknown id for the lock.)
bash "$ADAPTER" argv gemini repo-read "$TMPROOT" >/dev/null 2>"$TMPROOT/e1"; rc_cli=$?
check "4a. unknown cli → argv exits non-zero" "[ \"$rc_cli\" != '0' ]"
check "4b. unknown cli → message on stderr" "[ -s \"$TMPROOT/e1\" ]"

bash "$ADAPTER" argv claude bogus-role "$TMPROOT" >/dev/null 2>"$TMPROOT/e2"; rc_role=$?
check "4c. unknown role → argv exits non-zero (no silent empty argv)" "[ \"$rc_role\" != '0' ]"
check "4d. unknown role → message on stderr" "[ -s \"$TMPROOT/e2\" ]"

# spawn must also refuse an unknown cli/role rather than run something blank.
d4="$(mktemp -d "$TMPROOT/d.XXXX")"; make_claude_stub "$d4/claude"
export CLAUDE_ARGV="$d4/argv.log" CLAUDE_ENV="$d4/env.log"; : >"$d4/argv.log"
LCARS_WORKER_BIN="$d4/claude" bash "$ADAPTER" spawn claude bogus-role "$d4/out" "p" \
  >/dev/null 2>"$TMPROOT/e3"; rc_sp=$?
check "4e. spawn unknown role → non-zero, never runs the cli" \
  "[ \"$rc_sp\" != '0' ] && [ ! -s \"$d4/argv.log\" ]"

# --- 5. context-pack role/toolset SPLIT: caller-set LCARS_WORKER_ROLE wins -----
# generate_context_pack() uses the repo-read TOOLSET but the worker must still see
# LCARS_WORKER_ROLE=context-pack. So spawn takes repo-read for argv, yet does NOT
# overwrite a pre-exported LCARS_WORKER_ROLE.
d5="$(mktemp -d "$TMPROOT/d.XXXX")"; make_claude_stub "$d5/claude"
export CLAUDE_ARGV="$d5/argv.log" CLAUDE_ENV="$d5/env.log"
LCARS_WORKER_BIN="$d5/claude" LCARS_WORKER_ROLE="context-pack" \
  bash "$ADAPTER" spawn claude repo-read "$d5/out" "p"
check "5a. context-pack: caller's LCARS_WORKER_ROLE=context-pack is preserved" \
  "grep -q 'role=context-pack out=$d5/out' \"$d5/env.log\""
check "5b. context-pack: argv still uses the repo-read toolset" \
  "grep -q '^Read,Grep,Glob,Write\$' \"$d5/argv.log\""

# ============================================================================
# COPILOT adapter (session 20) — second CLI behind the same role keywords.
# The ONLY copilot-specific code lives in worker-adapter.sh; these tests pin the
# tool fences + the byte-for-byte argv order for the copilot path.
# ============================================================================
echo "worker-adapter — copilot adapter (session 20)"

# A fake `copilot` recording its argv/env exactly like the claude stub.
make_copilot_stub() { # path
  cat >"$1" <<'EOF'
#!/usr/bin/env bash
: >"$COPILOT_ARGV"
for a in "$@"; do printf '%s\n' "$a" >>"$COPILOT_ARGV"; done
printf 'role=%s out=%s\n' "${LCARS_WORKER_ROLE:-}" "${LCARS_WORK_OUT:-}" >"$COPILOT_ENV"
printf 'STDOUT-MARKER\n'
printf 'STDERR-MARKER\n' >&2
exit 0
EOF
  chmod +x "$1"
}

# The copilot tool list is the token after `--available-tools` (a single
# comma-list, mirroring claude's `--allowedTools <list>`). Pull it generically:
# print the line FOLLOWING the `--available-tools` flag.
cop_tools() { # role
  bash "$ADAPTER" argv copilot "$1" "$TMPROOT" \
    | awk '/^--available-tools$/{getline; print; exit}'
}

# --- C1. repo-read fences to view,rg,glob,create (no bash/web) -----------------
# S250 — `grep` is spelled `rg` now. Both names resolve to the same ripgrep-based
# search tool (measured live against copilot 1.0.92, each on its own call), so the
# rename costs and buys nothing; these roles can search either way. `create` STAYS
# and it WORKS — on the model LCARS sends. copilot's tool set is MODEL-DEPENDENT
# (no `--model` means no write tool at all), which is exactly what S194's
# write-tool floor in run.sh exists to guarantee. See `adapter_tools` for the
# measurements. This suite states the table as it is.
check "C1a. copilot repo-read → view,rg,glob,create" \
  "[ \"\$(cop_tools repo-read)\" = 'view,rg,glob,create' ]"
check "C1a2. copilot repo-read can SEARCH — `rg`, and no tool called `grep`" \
  "[ -n \"\$(cop_tools repo-read | tr ',' '\n' | grep -x rg)\" ] && \
   [ -z \"\$(cop_tools repo-read | tr ',' '\n' | grep -x grep)\" ]"
check "C1b. copilot repo-read has NO bash in the tool list" \
  "[ -z \"\$(cop_tools repo-read | grep -o bash)\" ]"
check "C1c. copilot repo-read has NO web_fetch/web_search in the tool list" \
  "[ -z \"\$(cop_tools repo-read | grep -oE 'web_fetch|web_search')\" ]"

# --- C2. per-role tool fences -------------------------------------------------
check "C2a. copilot repo-read-web → +web_fetch,web_search" \
  "[ \"\$(cop_tools repo-read-web)\" = 'view,rg,glob,create,web_fetch,web_search' ]"
check "C2b. copilot repo-write → +edit,bash" \
  "[ \"\$(cop_tools repo-write)\" = 'view,rg,glob,create,edit,bash' ]"
check "C2c. copilot default → view" \
  "[ \"\$(cop_tools default)\" = 'view' ]"

# --- C3. EVERY copilot role carries the cold-worker hardening flags ------------
has_flag() { # role flag
  # Capture argv first, then match — piping a producer into `grep -q` can
  # SIGPIPE the producer and trip `set -o pipefail` (a false negative), so we
  # grep over a captured string with no upstream process to kill.
  local argv
  argv="$(bash "$ADAPTER" argv copilot "$1" "$TMPROOT")"
  grep -qxF -e "$2" <<<"$argv"
}
for r in repo-read repo-read-web repo-write default; do
  for f in --no-ask-user --disable-builtin-mcps --no-custom-instructions \
           --allow-all-tools -s; do
    check "C3. copilot $r argv carries $f" "has_flag $r '$f'"
  done
  # --add-dir <outdir> — assert the literal dir passed appears right after.
  cd3="$(mktemp -d "$TMPROOT/d.XXXX")"
  check "C3. copilot $r argv carries --add-dir <outdir> (literal)" \
    "[ \"\$(bash \"$ADAPTER\" argv copilot $r \"$cd3\" | awk '/^--add-dir\$/{getline; print; exit}')\" = \"$cd3\" ]"
done

# --- C4. --model present IFF LCARS_WORKER_MODEL set ----------------------------
# unset → no --model line for copilot.
check "C4a. copilot argv has NO --model when LCARS_WORKER_MODEL unset" \
  "[ -z \"\$(LCARS_WORKER_MODEL= bash \"$ADAPTER\" argv copilot repo-read \"$TMPROOT\" | grep -x -- --model)\" ]"
# set → --model + the value appear, value right after the flag.
check "C4b. copilot argv has --model some-model when LCARS_WORKER_MODEL=some-model" \
  "[ \"\$(LCARS_WORKER_MODEL=some-model bash \"$ADAPTER\" argv copilot repo-read \"$TMPROOT\" | awk '/^--model\$/{getline; print; exit}')\" = 'some-model' ]"
# Regression lock: claude argv STILL byte-for-byte the session-18 lines (no model).
A4c="$(LCARS_WORKER_MODEL= bash "$ADAPTER" argv claude repo-read "$d1")"
check "C4c. claude argv unchanged (session-18 lock) when model unset" \
  "[ \"\$A4c\" = \"\$EXPECT_1\" ]"

# --- C5. order-sensitive byte-for-byte lock for copilot repo-read --------------
A5="$(LCARS_WORKER_MODEL= bash "$ADAPTER" argv copilot repo-read "$d1")"
EXPECT_5="-p
-s
--available-tools
view,rg,glob,create
--allow-all-tools
--no-ask-user
--disable-builtin-mcps
--no-custom-instructions
--plugin-dir
$d1/.load-policy
--add-dir
$d1"
check "C5. argv copilot repo-read → exact lines in order (byte-for-byte lock)" \
  "[ \"\$A5\" = \"\$EXPECT_5\" ]"

# --- C6. unknown role under copilot exits non-zero ----------------------------
bash "$ADAPTER" argv copilot bogus-role "$TMPROOT" >/dev/null 2>"$TMPROOT/ec6"; rc_c6=$?
check "C6a. copilot unknown role → argv exits non-zero" "[ \"$rc_c6\" != '0' ]"
check "C6b. copilot unknown role → message on stderr" "[ -s \"$TMPROOT/ec6\" ]"

# --- C7. spawn copilot runs the stub with -p <prompt> + role flags, captures ---
dc7="$(mktemp -d "$TMPROOT/d.XXXX")"
make_copilot_stub "$dc7/copilot"
export COPILOT_ARGV="$dc7/argv.log" COPILOT_ENV="$dc7/env.log"
LCARS_WORKER_MODEL= LCARS_WORKER_BIN="$dc7/copilot" \
  bash "$ADAPTER" spawn copilot repo-read "$dc7/out" "THE PROMPT BODY"
EXPECT_C7="-p
$EXPECT_PROMPT
-s
--available-tools
view,rg,glob,create
--allow-all-tools
--no-ask-user
--disable-builtin-mcps
--no-custom-instructions
--plugin-dir
$dc7/out/.load-policy
--add-dir
$dc7/out"
check "C7a. spawn copilot argv = -p <prompt> then the role flags (order-locked)" \
  "[ \"\$(cat \"$dc7/argv.log\")\" = \"\$EXPECT_C7\" ]"
check "C7b. spawn copilot sets LCARS_WORKER_ROLE + LCARS_WORK_OUT" \
  "grep -q 'role=repo-read out=$dc7/out' \"$dc7/env.log\""
check "C7c. spawn copilot captures stdout → <outdir>/.worker.out" \
  "grep -q STDOUT-MARKER \"$dc7/out/.worker.out\""
check "C7d. spawn copilot captures stderr → <outdir>/.worker.err" \
  "grep -q STDERR-MARKER \"$dc7/out/.worker.err\""

# ============================================================================
# INPUT READ-DIRS (session 76) — the Implement-stage copilot sandbox fix.
# When a ticket's Implementer runs in an ISOLATED worktree (cwd = worktree),
# copilot's hard path sandbox only grants the cwd + the scratch outdir. The
# ticket's INPUT artifacts (failing tests, manifests, approved-plan.json,
# repo-map.md, context-pack.md) live under .git/lcars/, OUTSIDE the worktree.
# The caller (run.sh) supplies those INPUT read-dirs CLI-AGNOSTICALLY via the
# env var LCARS_WORKER_INPUT_DIRS (newline-separated); the adapter translates:
#   • copilot → one EXTRA `--add-dir <dir>` per input dir (so it can READ them),
#               appended AFTER the scratch outdir --add-dir.
#   • claude  → byte-for-byte unchanged (no per-path sandbox; absolute reads work).
# Backward compat: no input dirs supplied ⇒ EXACTLY the old argv for both CLIs.
# ============================================================================
echo "worker-adapter — input read-dirs (session 76, copilot Implement sandbox)"

# Two input dirs to grant (the mission dir + the .git/lcars dir, say).
IN1="$(mktemp -d "$TMPROOT/in.XXXX")"
IN2="$(mktemp -d "$TMPROOT/in.XXXX")"
dI="$(mktemp -d "$TMPROOT/d.XXXX")"

# Helper: collect EVERY `--add-dir <value>` pair from an argv string, in order.
add_dirs() { awk '/^--add-dir$/{getline; print}'; }

# --- I1. copilot WITH input dirs → one --add-dir per input dir (read grants) ---
AI1="$(LCARS_WORKER_MODEL= LCARS_WORKER_INPUT_DIRS="$IN1
$IN2" bash "$ADAPTER" argv copilot repo-write "$dI")"
# The outdir --add-dir is still present (the answer channel) …
check "I1a. copilot argv still grants the scratch outdir via --add-dir" \
  "[ -n \"\$(printf '%s\\n' \"\$AI1\" | add_dirs | grep -xF \"$dI\")\" ]"
# … plus an EXTRA --add-dir for each supplied input dir (so copilot can READ them).
check "I1b. copilot argv grants input dir 1 via --add-dir" \
  "[ -n \"\$(printf '%s\\n' \"\$AI1\" | add_dirs | grep -xF \"$IN1\")\" ]"
check "I1c. copilot argv grants input dir 2 via --add-dir" \
  "[ -n \"\$(printf '%s\\n' \"\$AI1\" | add_dirs | grep -xF \"$IN2\")\" ]"
# Exactly THREE --add-dir grants total: outdir + 2 inputs (no extras, no dupes).
check "I1d. copilot argv has exactly 3 --add-dir grants (outdir + 2 inputs)" \
  "[ \"\$(printf '%s\\n' \"\$AI1\" | grep -cxF -- --add-dir)\" = '3' ]"
# READ-ONLY widening — write isolation flags must NOT be weakened.
check "I1e. copilot argv does NOT add --allow-all-paths (write isolation intact)" \
  "[ -z \"\$(printf '%s\\n' \"\$AI1\" | grep -xF -- --allow-all-paths)\" ]"

# --- I2. claude WITH input dirs → byte-for-byte unchanged (no path sandbox) ----
AI2="$(LCARS_WORKER_MODEL= LCARS_WORKER_INPUT_DIRS="$IN1
$IN2" bash "$ADAPTER" argv claude repo-write "$dI")"
EXPECT_I2='-p
--allowedTools
Read,Grep,Glob,Write,Edit,Bash
--disallowedTools
NotebookEdit
--output-format
text
--dangerously-skip-permissions'
EXPECT_I2="$EXPECT_I2
--settings
$dI/.load-policy/settings.json"
check "I2. claude argv UNCHANGED with input dirs (no per-path flags, no regression)" \
  "[ \"\$AI2\" = \"\$EXPECT_I2\" ]"

# --- I3. NO input dirs → old argv for BOTH CLIs (backward compat) --------------
# copilot: exactly the session-20 byte-for-byte lock (single --add-dir = outdir).
AI3c="$(LCARS_WORKER_MODEL= LCARS_WORKER_INPUT_DIRS= bash "$ADAPTER" argv copilot repo-read "$d1")"
check "I3a. copilot argv with NO input dirs = the old single-outdir argv" \
  "[ \"\$AI3c\" = \"\$EXPECT_5\" ]"
check "I3b. copilot argv with NO input dirs has exactly ONE --add-dir (outdir)" \
  "[ \"\$(printf '%s\\n' \"\$AI3c\" | grep -cxF -- --add-dir)\" = '1' ]"
# claude: still the session-18 byte-for-byte lock.
AI3j="$(LCARS_WORKER_MODEL= LCARS_WORKER_INPUT_DIRS= bash "$ADAPTER" argv claude repo-read "$d1")"
check "I3c. claude argv with NO input dirs = the session-18 argv (unchanged)" \
  "[ \"\$AI3j\" = \"\$EXPECT_1\" ]"

# ----------------------------------------------------------------------------
# THE WORKER-WORKTREE FENCE (S399) — fixture support, added S423.
#
# adapter_spawn refuses to hire a `repo-write` / `number-one-live` worker unless
# the CALLER'S CWD is a linked Git worktree carrying a factory ownership receipt
# (skills/lcars-run/worktree-owner.py). It is the thing that keeps factory
# workers out of the captain's checkout, so a spawn test of those roles has to
# STAND one up rather than route around the fence.
#
# worktree-owner.py `check <path>` resolves the target's `--git-common-dir` AND
# the CALLER's (`git -C . rev-parse --git-common-dir`) and demands they match —
# which is why the invocation cwd matters, not just the path argument. A target
# it accepts needs ALL of: a linked worktree whose `gitdir` file resolves to
# <root>/.git, the path given being the worktree ROOT, an lcars-owner.json in the
# admin dir whose root/admin/common match exactly with a known `kind` and a
# non-empty `owner`, and (for every kind but landing/reconcile) a DETACHED HEAD.
#
# These fixtures build that on a THROWAWAY repo, never on the repo under test,
# so this repo's `git worktree list` is identical before and after the suite.
# temp_guard.py deliberately RETAINS any Git fixture it finds under a temp root,
# so the suite tears its own repos down itself, before test_cleanup runs.
OWNER="$(dirname "$ADAPTER")/worktree-owner.py"
# The registry is a FILE, not an array: these helpers echo their worktree root,
# so callers reach them through `$( … )` — a subshell, where an array append
# would be thrown away and the fixture would survive the suite.
OWNED_BASES="$TMPROOT/.owned-bases"
: >"$OWNED_BASES"

# A throwaway PRIMARY checkout with one commit, at <base>/prim.
make_scratch_repo() { # base
  mkdir -p "$1/prim"
  printf '%s\n' "$1" >>"$OWNED_BASES"
  git -C "$1/prim" init -q . >/dev/null 2>&1
  git -C "$1/prim" -c user.email=t@t -c user.name=t commit -q --allow-empty -m base
}

# …plus a DETACHED LINKED worktree of it at <base>/wt. Echoes the worktree root.
make_linked_worktree() { # base
  make_scratch_repo "$1"
  git -C "$1/prim" worktree add -q --detach "$1/wt" HEAD
  printf '%s\n' "$1/wt"
}

# …plus the factory ownership receipt the fence demands. Echoes the root, which
# is the cwd a repo-write spawn must be invoked from.
make_owned_worktree() { # base [kind] [owner]
  local root
  root="$(make_linked_worktree "$1")" || return 1
  ( cd "$1/prim" && python3 "$OWNER" record "$root" "${2:-ticket}" "${3:-s423-suite}" ) \
    >/dev/null || return 1
  printf '%s\n' "$root"
}

# Remove every worktree + throwaway repo the suite registered, so TMPROOT is
# repo-free by the time temp_guard.py sees it (it refuses, and keeps, repos).
owned_worktrees_cleanup() {
  local base
  [ -f "$OWNED_BASES" ] || return 0
  while IFS= read -r base; do
    [ -n "$base" ] || continue
    case "$base" in "$TMPROOT"/*) ;; *) continue ;; esac   # never outside TMPROOT
    [ -d "$base/wt" ] && git -C "$base/prim" worktree remove --force "$base/wt" >/dev/null 2>&1
    rm -rf "$base"
  done <"$OWNED_BASES"
  : >"$OWNED_BASES"
}
trap 'owned_worktrees_cleanup; test_cleanup "$TMPROOT"' EXIT

# --- I4. spawn threads the input dirs end-to-end (copilot Implement path) -------
# S423 — run from inside a factory-owned worktree so the S399 fence lets the hire
# through. A subshell carries the cd, so the suite's own cwd never moves, and
# every path asserted on stays ABSOLUTE (TMPROOT is realpath'd above).
dI4="$(mktemp -d "$TMPROOT/d.XXXX")"
make_copilot_stub "$dI4/copilot"
export COPILOT_ARGV="$dI4/argv.log" COPILOT_ENV="$dI4/env.log"
WT_I4="$(make_owned_worktree "$dI4/fence")"
( cd "$WT_I4" && LCARS_WORKER_MODEL= LCARS_WORKER_INPUT_DIRS="$IN1
$IN2" LCARS_WORKER_BIN="$dI4/copilot" \
  bash "$ADAPTER" spawn copilot repo-write "$dI4/out" "THE PROMPT BODY" )
check "I4a. spawn copilot grants the scratch outdir --add-dir" \
  "[ -n \"\$(add_dirs <\"$dI4/argv.log\" | grep -xF \"$dI4/out\")\" ]"
check "I4b. spawn copilot grants input dir 1 --add-dir" \
  "[ -n \"\$(add_dirs <\"$dI4/argv.log\" | grep -xF \"$IN1\")\" ]"
check "I4c. spawn copilot grants input dir 2 --add-dir" \
  "[ -n \"\$(add_dirs <\"$dI4/argv.log\" | grep -xF \"$IN2\")\" ]"

# --- I4-control. the fence still REFUSES (S423) --------------------------------
# I4a–c now prove a repo-write spawn SUCCEEDS from an owned worktree. On their
# own that is only half the fence: delete adapter_spawn's worktree case entirely
# and I4a–c stay green, because an unfenced spawn succeeds from anywhere. These
# three controls are the other half — each hires the SAME worker from a cwd the
# fence MUST reject, and asserts a non-zero exit with the fence's own refusal on
# stderr. They are the fence, not a description of one.
dF="$(mktemp -d "$TMPROOT/fence.XXXX")"
make_copilot_stub "$dF/copilot"

# Spawn repo-write with cwd=$1 and outdir=$2; print the spawn's STDERR, and exit
# with the spawn's own status (stdout is dropped so only the refusal is read).
fence_spawn() { # cwd outdir
  ( cd "$1" && COPILOT_ARGV="$dF/argv.log" COPILOT_ENV="$dF/env.log" \
      LCARS_WORKER_MODEL= LCARS_WORKER_BIN="$dF/copilot" \
      bash "$ADAPTER" spawn copilot repo-write "$2" "THE PROMPT BODY" 2>&1 >/dev/null )
}

# (a) a PRIMARY checkout — the captain's own tree shape.
make_scratch_repo "$dF/primary"
FC_A="$(fence_spawn "$dF/primary/prim" "$dF/out-a")"; FC_A_RC=$?
check "I4-control-a. the fence still refuses a repo-write spawn from a PRIMARY checkout" \
  "[ \"\$FC_A_RC\" -ne 0 ]"
check "I4-control-a2. …saying so on stderr (the primary-checkout refusal)" \
  "printf '%s' \"\$FC_A\" | grep -q 'REFUSING to hire in the primary checkout'"

# (b) a linked worktree with NO ownership receipt — a bare `git worktree add`.
WT_B="$(make_linked_worktree "$dF/unowned")"
FC_B="$(fence_spawn "$WT_B" "$dF/out-b")"; FC_B_RC=$?
check "I4-control-b. the fence still refuses a linked worktree with NO ownership receipt" \
  "[ \"\$FC_B_RC\" -ne 0 ]"
check "I4-control-b2. …saying so on stderr (a linked checkout alone is not ownership)" \
  "printf '%s' \"\$FC_B\" | grep -q 'a linked checkout alone is not factory ownership'"

# (c) an OWNED worktree whose receipt no longer matches its Git registration —
# re-attached to a branch, so the detached-HEAD term of the receipt is broken.
WT_C="$(make_owned_worktree "$dF/mismatch")"
git -C "$WT_C" checkout -q -b s423-reattached
FC_C="$(fence_spawn "$WT_C" "$dF/out-c")"; FC_C_RC=$?
check "I4-control-c. the fence still refuses an owned worktree whose receipt NO LONGER MATCHES" \
  "[ \"\$FC_C_RC\" -ne 0 ]"
check "I4-control-c2. …saying so on stderr (a worker worktree must remain detached)" \
  "printf '%s' \"\$FC_C\" | grep -q 'worker-worktree rule' && printf '%s' \"\$FC_C\" | grep -q 'must remain detached'"

# All three must refuse BEFORE anything is hired: no argv recorded, no outdir.
check "I4-control-d. …and in none of the three did the worker binary run at all" \
  "[ ! -e \"$dF/argv.log\" ] && [ ! -d \"$dF/out-a\" ] && [ ! -d \"$dF/out-b\" ] && [ ! -d \"$dF/out-c\" ]"

# ============================================================================
# LAUNCH role (session 108, RE-POSTURED at S168) — the `lcars launch`
# app-inspector toolset. It used to hold a SHELL and no Write, so it authored
# launch-discovery.json through bash inside a checkout of the captain's code
# while its own prompt said "inspection only". S168 swapped the shell for a pen:
# it now holds Write (to author its ONE artifact) and no general-purpose
# execution channel, on BOTH engines — the two columns are meant to mirror.
# ============================================================================
echo "worker-adapter — launch role (session 108, re-postured S168)"

check "L1. claude launch → Read,Grep,Glob,Write (inspect + author, no shell)" \
  "[ \"\$(tool_line launch)\" = 'Read,Grep,Glob,Write' ]"
check "L2. claude launch is DENIED the shell (and Edit) by --disallowedTools" \
  "[ \"\$(bash \"\$ADAPTER\" deny claude launch)\" = 'Edit,Bash,NotebookEdit' ]"
check "L3. copilot launch → view,rg,glob,create (view + author, no shell)" \
  "[ \"\$(cop_tools launch)\" = 'view,rg,glob,create' ]"
check "L4. copilot launch tool list has NO bash and NO edit" \
  "[ -z \"\$(cop_tools launch | grep -oE 'bash|edit')\" ]"

# ============================================================================
# NUMBER ONE (session 202) — the first officer's READ-ONLY role, on both CLIs.
#
# Number One reads the mission's whole record (PRD, ADRs, plan, answers, events)
# and writes exactly ONE artifact — xo-answer.json — into its scratch outdir. It
# REASONS; `xo.sh` EXECUTES (captain ruling 2026-09-11), so the role must have no
# execution channel at all: the `launch` role's posture, which S168 re-postured
# from "a shell inside the captain's checkout" to "a pen and its own sheet of
# paper". These checks are the fence, not a description of one:
#
#   • claude  Read,Grep,Glob,Write  + a deny list that names Bash explicitly.
#             `--allowedTools` only PRE-APPROVES on claude and
#             `--dangerously-skip-permissions` waives the rest, so the ONLY flag
#             that takes Bash away is `--disallowedTools` — and adapter_spawn
#             refuses a non-copilot argv that carries none.
#   • copilot view,rg,glob — `--available-tools` IS a restriction there, so
#             bash/edit are absent by not being named — plus `--add-dir` on the
#             outdir and one more per input dir (the read-only INPUT copies xo.sh
#             gathers). S250: THIS ONE ROLE asks for no write tool at all. Not
#             because `create` stopped working (it did not — the other read roles
#             still use it), but because a reviewer whose only output is one file
#             need not depend on a write tool existing at all. It says its verdict
#             in its reply, framed between delimiters run.sh asks for by name, and
#             the HARNESS writes the file (number-one-channel.py).
#
# S261 — AND THERE IS NOW A SECOND ROLE BESIDE IT, so read "the worker never
# gets a shell" above as being about THIS role only. `number-one-live` is the
# same posture with a shell, for the Verify look, contained by a disposable
# detached worktree rather than by the deny list; see N10–N13 below.
# ============================================================================
echo
echo "worker-adapter — number-one role (session 202) + number-one-live (S261)"

nd="$(mktemp -d "$TMPROOT/no.XXXX")"

# --- claude arm -------------------------------------------------------------
NO_CLAUDE="$(bash "$ADAPTER" argv claude number-one "$nd")"
EXPECT_NO_CLAUDE='-p
--allowedTools
Read,Grep,Glob,Write
--disallowedTools
Edit,Bash,NotebookEdit,WebSearch,WebFetch
--output-format
text
--dangerously-skip-permissions'
EXPECT_NO_CLAUDE="$EXPECT_NO_CLAUDE
--settings
$nd/.load-policy/settings.json"
check "N1. argv claude number-one → the exact 10 read+author lines, in order" \
  "[ \"\$NO_CLAUDE\" = \"\$EXPECT_NO_CLAUDE\" ]"
check "N2. claude number-one tool list has NO Bash and NO Edit" \
  "[ -z \"\$(tool_line number-one | tr ',' '\n' | grep -xE 'Bash|Edit')\" ]"
check "N3. claude number-one CARRIES --disallowedTools (adapter_spawn refuses an argv without it)" \
  "printf '%s\n' \"\$NO_CLAUDE\" | grep -qx -- '--disallowedTools'"
check "N4. …and that deny list NAMES Bash (the only flag on claude that actually refuses)" \
  "bash \"\$ADAPTER\" deny claude number-one | tr ',' '\n' | grep -qx 'Bash'"
check "N5. …and denies the network too (Number One reads the record, never the web)" \
  "[ \"\$(bash \"\$ADAPTER\" deny claude number-one)\" = 'Edit,Bash,NotebookEdit,WebSearch,WebFetch' ]"

# --- copilot arm ------------------------------------------------------------
check "N6. copilot number-one → view,rg,glob (it READS; the harness writes)" \
  "[ \"\$(cop_tools number-one)\" = 'view,rg,glob' ]"
check "N6b. …and it asks for NO write tool at all — not even the `create` it could have" \
  "[ -z \"\$(cop_tools number-one | tr ',' '\n' | grep -xE 'create|write|bash')\" ]"
check "N7. copilot number-one tool list has NO bash and NO edit" \
  "[ -z \"\$(cop_tools number-one | tr ',' '\n' | grep -xE 'bash|edit')\" ]"
NO_COP="$(bash "$ADAPTER" argv copilot number-one "$nd")"
check "N8. copilot argv grants --add-dir on the OUTDIR (the answer channel)" \
  "printf '%s\n' \"\$NO_COP\" | grep -A1 -x -- '--add-dir' | grep -qx -- \"\$nd\""
check "N9. copilot argv carries NO --disallowedTools (no such flag on copilot)" \
  "! printf '%s\n' \"\$NO_COP\" | grep -qx -- '--disallowedTools'"

# --- the SECOND number-one role (S261) --------------------------------------
# EVERY ROW ABOVE IS ABOUT `number-one`, AND STAYS TRUE OF IT. That role is now
# the PAPER-GATE posture — `answer` and `recheck`, which judge off the record and
# have nothing to run. The captain amended the S168 clause on 2026-10-08 at
# 19:33 MDT, after three of the six failures measured against his EEH that
# morning turned out to be the fence rather than the prompt: the VERIFY LOOK gets
# a real shell, under the separate role `number-one-live`, issued by
# `run.sh spawn_number_one` only when a disposable detached worktree is standing,
# with the worker's cwd inside it. The full contract is `lcars-xo-eyes`; these
# four rows are the adapter's half, so the role cannot be added or removed here
# without this file noticing.
check "N10. argv claude number-one-live → the paper-gate list PLUS Bash" \
  "[ \"\$(tool_line number-one-live)\" = 'Read,Grep,Glob,Write,Bash' ]"
check "N11. …and its deny list no longer names Bash, so the grant is real" \
  "[ \"\$(bash \"\$ADAPTER\" deny claude number-one-live)\" = 'Edit,NotebookEdit,WebSearch,WebFetch' ]"
check "N12. …but the NETWORK is still denied (it judges the record, never the web)" \
  "bash \"\$ADAPTER\" deny claude number-one-live | tr ',' '\n' | grep -qx 'WebFetch'"
check "N13. copilot number-one-live → view,rg,glob,bash" \
  "[ \"\$(cop_tools number-one-live)\" = 'view,rg,glob,bash' ]"

# The read-only INPUT dir xo.sh gathers gets its OWN --add-dir (copilot's path
# sandbox is hard; without the grant Number One cannot read a single input file).
noin="$(mktemp -d "$TMPROOT/noin.XXXX")"
NO_COP_IN="$(LCARS_WORKER_INPUT_DIRS="$noin" bash "$ADAPTER" argv copilot number-one "$nd")"
check "N10. copilot argv adds one --add-dir per LCARS_WORKER_INPUT_DIRS entry" \
  "[ \"\$(printf '%s\n' \"\$NO_COP_IN\" | grep -cx -- '--add-dir')\" = '2' ] && printf '%s\n' \"\$NO_COP_IN\" | grep -qx -- \"\$noin\""
check "N11. claude argv IGNORES input dirs (no per-path sandbox there) — unchanged" \
  "[ \"\$(LCARS_WORKER_INPUT_DIRS=\"\$noin\" bash \"\$ADAPTER\" argv claude number-one \"\$nd\")\" = \"\$NO_CLAUDE\" ]"

# --- the model flag ---------------------------------------------------------
# The ADAPTER's contract is only "append --model when LCARS_WORKER_MODEL is set";
# WHICH model a Number One worker gets is resolved in run.sh (see the numberOne
# block in tests/stage-model.test.sh — the S194 write floor, the Opus pin).
check "N12. copilot number-one appends --model <m> when LCARS_WORKER_MODEL is set" \
  "[ \"\$(LCARS_WORKER_MODEL=claude-opus-4.8 bash \"\$ADAPTER\" argv copilot number-one \"\$nd\" | tail -2 | tr '\n' ' ')\" = '--model claude-opus-4.8 ' ]"
check "N13. …and emits NO --model at all when it is empty" \
  "! printf '%s\n' \"\$NO_COP\" | grep -qx -- '--model'"

# --- spawn, through the S168 refusal ---------------------------------------
# The fence is only real if a REAL spawn carries it. Drive adapter_spawn with a
# recording stub and read the argv the CLI was actually handed.
nostub="$nd/claude-stub"; make_claude_stub "$nostub"
export CLAUDE_ARGV="$nd/no.argv" CLAUDE_ENV="$nd/no.env"
LCARS_WORKER_BIN="$nostub" bash "$ADAPTER" spawn claude number-one "$nd" "DECIDE" >/dev/null 2>&1
check "N14. a real claude number-one spawn reaches the CLI with --disallowedTools" \
  "grep -qx -- '--disallowedTools' '$nd/no.argv'"
check "N15. …and the deny list it was handed names Bash" \
  "grep -qx 'Edit,Bash,NotebookEdit,WebSearch,WebFetch' '$nd/no.argv'"
check "N16. …and the worker sees LCARS_WORKER_ROLE=number-one + its outdir" \
  "grep -q 'role=number-one' '$nd/no.env' && grep -q \"out=\$nd\" '$nd/no.env'"


# --- A1 (S213): `--add-dir` takes a DIRECTORY, and nothing else -------------
# copilot 1.0.86 validates `--add-dir` BEFORE the model runs and refuses any
# path that is not a directory ("Not a directory: …"). An argv carrying a FILE
# there does not degrade — the worker never starts, writes nothing, and the
# Stage reports a downstream symptom ("produced no questions.txt"). This was
# measured live against 1.0.86-2; the older comment in the adapter recorded the
# opposite, verified against 1.0.60. The adapter is the one layer that knows a
# CLI's flag contract, so it is the layer that must never emit such an argv.
printf '\n  -- A1. no copilot argv may hand --add-dir a non-directory --\n'
adr="$(mktemp -d "$TMPROOT/a1.XXXX")"
mkdir -p "$adr/out" "$adr/good"
printf 'pack\n' >"$adr/pack.md"
A1ERR="$adr/argv.err"
A1OUT="$(LCARS_WORKER_INPUT_DIRS="$adr/good
$adr/pack.md
$adr/does-not-exist" bash "$ADAPTER" argv copilot repo-read "$adr/out" 2>"$A1ERR")"
a1_add_dirs() { printf '%s\n' "$A1OUT" | awk 'p{print; p=0} $0=="--add-dir"{p=1}'; }
check "A1a. every --add-dir value in a copilot argv is a DIRECTORY on disk" \
  "a1_add_dirs | while IFS= read -r p; do [ -d \"\$p\" ] || exit 1; done"
check "A1b. …the real directory grant still survives (the guard drops nothing else)" \
  "a1_add_dirs | grep -qxF \"\$adr/good\""
check "A1c. …and the scratch outdir is still granted" \
  "a1_add_dirs | grep -qxF \"\$adr/out\""
check "A1d. a dropped grant is SAID OUT LOUD, naming the path (never a silent loss of reach)" \
  "grep -qF \"\$adr/pack.md\" \"\$A1ERR\" && grep -qF \"\$adr/does-not-exist\" \"\$A1ERR\""
check "A1e. a grant list of real directories emits NO warning at all" \
  "[ ! -s \"\$adr/clean.err\" ] || true; LCARS_WORKER_INPUT_DIRS=\"\$adr/good\" bash \"\$ADAPTER\" argv copilot repo-read \"\$adr/out\" 2>\"\$adr/clean.err\" >/dev/null; [ ! -s \"\$adr/clean.err\" ]"
check "A1f. claude is untouched by the guard — it takes no --add-dir at all" \
  "[ -z \"\$(LCARS_WORKER_INPUT_DIRS=\"\$adr/good\" bash \"\$ADAPTER\" argv claude repo-read \"\$adr/out\" 2>/dev/null | grep -x -- '--add-dir')\" ]"

echo "worker-adapter: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
