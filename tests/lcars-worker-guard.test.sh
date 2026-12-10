#!/usr/bin/env bash
#
# Tests for "`copilot` CAN NEVER BE VS CODE'S SHIM" (Session 217, part B).
#
# THE HAZARD (memory: copilot-shim-forkbomb-is-generic). VS Code ships its own
# `copilot` under .../github.copilot-chat/copilotCli/ — a /bin/sh launcher for
# copilotCLIShim.js, which re-invokes `copilot` BY NAME. Anything named
# `copilot` earlier on PATH and the shim then call each other until the machine
# cannot fork. It ate one night (2026-09-14) and came back through a SYMLINK
# (2026-09-18) after a one-file cure. So the cure here is ONE guard every place
# LCARS starts a worker CLI goes through:
#
#   skills/lcars-init/worker-guard.sh   — the bash rule (lcars_worker_bin_guard)
#   web/lcars_serve/worker_guard.py     — the daemon's copy of the SAME rule,
#                                         held to it by the parity checks below.
#
# ⚠ THIS FILE NEVER EXECUTES ANY COPILOT. Not the real one, not VS Code's shim.
# The shim fixtures below are harmless scripts that merely LIVE where the shim
# lives or CARRY its marker; if one were ever run it would drop a sentinel file,
# and the tests assert that sentinel never appears. The real shim and the real
# /opt/homebrew/bin/copilot are only ever RESOLVED (paths + reads), never run.
#
# Usage: bash tests/lcars-worker-guard.test.sh

source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
GUARD="$REPO_ROOT/skills/lcars-init/worker-guard.sh"
ADAPTER="$REPO_ROOT/skills/lcars-run/worker-adapter.sh"
PY="${LCARS_PYTHON_BIN:-python3}"

pass=0
fail=0
test_temp_dir TMPROOT
trap 'test_cleanup "$TMPROOT"' EXIT

ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

SENTINEL="$TMPROOT/A-SHIM-WAS-EXECUTED"

# The absolute-location FALLBACK (S231, below) would rescue a bare `copilot`
# that PATH resolves to the shim on any dev box that has a real
# /opt/homebrew/bin/copilot — flipping every REFUSAL row that follows from
# refuse to allow. Pin the fallback OFF for the whole file (set-but-empty =
# "no fallback locations") so each refusal row still measures the refusal, and
# so nothing here can ever reach the captain's real install. The S231 controls
# set it per-invocation. Production leaves it UNSET → the real locations.
export LCARS_WORKER_BIN_FALLBACKS=""

# A harmless stand-in: if anything ever RUNS it, the sentinel says so.
harmless() { # <path> [<extra line>]
  mkdir -p "$(dirname "$1")"
  printf '#!/bin/sh\n%s\n: >"%s"\nexit 99\n' "${2:-}" "$SENTINEL" >"$1"
  chmod +x "$1"
}

# 1. Lives where VS Code's shim lives (path shape; the space in the path too).
SHIM_DIR="$TMPROOT/Library/Application Support/Code/User/globalStorage/github.copilot-chat/copilotCli"
SHIM="$SHIM_DIR/copilot"
harmless "$SHIM"
# 2. An innocuous path, but it carries the shim's own marker (a copy / a
#    wrapper that hard-codes the shim).
MARKED="$TMPROOT/elsewhere/copilot"
harmless "$MARKED" '# exec "$HELPER" "/x/copilotCli/copilotCLIShim.js" "$@"'
# 3. A symlink named `copilot` on a scratch PATH dir pointing at the shim —
#    the exact 2026-09-18 route.
LINKBIN="$TMPROOT/scratch-bin"; mkdir -p "$LINKBIN"
ln -s "$SHIM" "$LINKBIN/copilot"
# 4. A symlink to a symlinked DIRECTORY holding the shim (two hops).
ln -s "$SHIM_DIR" "$TMPROOT/dirlink"
ln -s "$TMPROOT/dirlink/copilot" "$LINKBIN/copilot-via-dir"
# 5. A self-answering stub that records it ran (allowed).
STUB="$TMPROOT/stub-bin/copilot"
mkdir -p "$(dirname "$STUB")"
printf '#!/bin/sh\necho "stub ran" >"%s/stub-ran"\nexit 0\n' "$TMPROOT" >"$STUB"; chmod +x "$STUB"

# 6. A REAL (non-shim) copilot in its own PATH dir — what the refusal should
#    point at. Self-answering: never run by the guard, harmless if it were.
REALBIN="$TMPROOT/real-bin"; mkdir -p "$REALBIN"
printf '#!/bin/sh\necho "copilot 0.0 (stub)"\nexit 0\n' >"$REALBIN/copilot"; chmod +x "$REALBIN/copilot"

# guard <bin> [PATH] -> "rc<TAB>stderr" from the bash rule
guard_sh() { # <bin> [PATH] [hint]
  local p="${2:-$PATH}"
  PATH="$p" bash -c '. "$1"; lcars_worker_bin_guard "$2" "$3"' _ "$GUARD" "$1" "${3:-}" 2>&1 >/dev/null
  echo "rc=$?"
}
guard_py() { # <bin> [PATH] [hint]
  local p="${2:-$PATH}"
  PATH="$p" "$PY" -c 'import sys; sys.path.insert(0, sys.argv[1])
from lcars_serve.worker_guard import editor_shim_refusal
m = editor_shim_refusal(sys.argv[2], sys.argv[3])
print(m) if m else None
print("rc=%d" % (1 if m else 0))' "$REPO_ROOT/web" "$1" "${3:-}" 2>&1
}

echo "4. a bin that resolves under github.copilot-chat is refused, by name, with the fix"
out="$(guard_sh "$SHIM")"
check "4. refused (non-zero)" "printf '%s' \"\$out\" | grep 'rc=1' >/dev/null"
check "4. ONE sentence naming the path it found" \
  "[ \"\$(printf '%s\n' \"\$out\" | grep -vc '^rc=')\" = 1 ] && printf '%s' \"\$out\" | grep -qF \"$SHIM\""
check "4. …and a fix (the PATH fix, the one that works on every path)" \
  "printf '%s' \"\$out\" | grep -F 'ahead of it on PATH' >/dev/null || printf '%s' \"\$out\" | grep -F 'in place of' >/dev/null"
check "4. a script carrying the shim's own marker is refused too" \
  "guard_sh '$MARKED' | grep 'rc=1' >/dev/null"

echo "4b. the refusal happens BEFORE any spawn, at worker-adapter's one exec"
out="$(cd "$TMPROOT" && PATH="$REALBIN:/usr/bin:/bin" env -u LCARS_WORKER_BIN_INTERNAL LCARS_WORKER_BIN="$SHIM" bash "$ADAPTER" spawn copilot repo-read "$TMPROOT/out4" "hello" 2>&1)"; rc=$?
check "4b. worker-adapter spawn refuses (non-zero)" "[ $rc -ne 0 ]"
check "4b. …saying which path and the fix (the real CLI it found, and the variable that wins there)" \
  "printf '%s' \"\$out\" | grep -qF \"$SHIM\" && printf '%s' \"\$out\" | grep -F \"LCARS_WORKER_BIN=$REALBIN/copilot\" >/dev/null"

echo "5. a symlink named copilot on PATH that points at the shim"
check "5. bare \`copilot\` resolving through the symlink is refused" \
  "guard_sh copilot '$LINKBIN:/usr/bin:/bin' | grep 'rc=1' >/dev/null"
check "5. …and the sentence names the REAL path it resolved to, not just the link" \
  "guard_sh copilot '$LINKBIN:/usr/bin:/bin' | grep -F 'github.copilot-chat/copilotCli/copilot' >/dev/null"
check "5. a link through a symlinked DIRECTORY is followed too" \
  "guard_sh '$LINKBIN/copilot-via-dir' | grep 'rc=1' >/dev/null"
out="$(cd "$TMPROOT" && PATH="$LINKBIN:/usr/bin:/bin" env -u LCARS_WORKER_BIN bash "$ADAPTER" spawn copilot repo-read "$TMPROOT/out5" "hello" 2>&1)"; rc=$?
check "5. worker-adapter with no LCARS_WORKER_BIN (bin = \`copilot\` on PATH) refuses" "[ $rc -ne 0 ]"

echo "6. the real binary and the committed stubs are allowed"
if [ -e /opt/homebrew/bin/copilot ]; then
  check "6. /opt/homebrew/bin/copilot (a symlink to npm-loader.js) is ALLOWED — resolved only, never run" \
    "guard_sh /opt/homebrew/bin/copilot | grep 'rc=0' >/dev/null"
else
  printf '  (no /opt/homebrew/bin/copilot on this machine — skipped)\n'
fi
for s in tests/lib/shims/holodeck/copilot tests/lib/shims/deploy-watcher/copilot tests/lib/shims/align-heal-faultinj/copilot; do
  check "6. committed stub $s is allowed" "guard_sh '$REPO_ROOT/$s' | grep 'rc=0' >/dev/null"
done
check "6. a bin that is not on PATH at all is not the guard's to refuse (the spawn's own error says so)" \
  "guard_sh no-such-cli-s217 | grep 'rc=0' >/dev/null"
out="$(cd "$TMPROOT" && LCARS_WORKER_BIN="$STUB" bash "$ADAPTER" spawn copilot repo-read "$TMPROOT/out6" "hello" 2>&1)"; rc=$?
check "6. a self-answering stub still SPAWNS through worker-adapter" "[ -f '$TMPROOT/stub-ran' ]"

REAL_SHIM="$HOME/Library/Application Support/Code/User/globalStorage/github.copilot-chat/copilotCli/copilot"
if [ -e "$REAL_SHIM" ]; then
  check "4. the REAL VS Code shim on this machine is refused — by resolution only" \
    "guard_sh '$REAL_SHIM' | grep 'rc=1' >/dev/null"
  check "4. …and the daemon's copy refuses it too" \
    "guard_py '$REAL_SHIM' | grep 'rc=1' >/dev/null"
fi

echo "parity. the daemon's copy answers exactly as the bash rule does"
for b in "$SHIM" "$MARKED" "$LINKBIN/copilot-via-dir" "$STUB" \
         "$REPO_ROOT/tests/lib/shims/holodeck/copilot" no-such-cli-s217 /opt/homebrew/bin/copilot; do
  check "parity. $(basename "$(dirname "$b")")/$(basename "$b")" \
    "[ \"\$(guard_sh '$b')\" = \"\$(guard_py '$b')\" ]"
done
check "parity. bare \`copilot\` through the PATH symlink" \
  "[ \"\$(guard_sh copilot '$LINKBIN:/usr/bin:/bin')\" = \"\$(guard_py copilot '$LINKBIN:/usr/bin:/bin')\" ]"

echo "D2. the refusal's fix is TRUE on every path that emits it (fix round 1)"
# The old sentence advised LCARS_WORKER_BIN=/opt/homebrew/bin/copilot everywhere,
# but init resolves through LCARS_COPILOT_BIN/PATH and the daemon's picker
# outranks LCARS_WORKER_BIN — only the PATH fix works on every path. So the
# sentence LEADS with the PATH fix (the real CLI's own dir, found on PATH, never
# guessed when it can be found) and names a variable only where the CALLER says
# that variable wins.
out="$(guard_sh copilot "$LINKBIN:$REALBIN:/usr/bin:/bin")"
check "D2. leads with the PATH fix, naming the dir the REAL copilot was found in" \
  "printf '%s' \"\$out\" | grep -F \"put $REALBIN ahead of it on PATH\" >/dev/null"
check "D2. with no caller hint it names NO variable (none is known to win)" \
  "! printf '%s' \"\$out\" | grep -F 'LCARS_WORKER_BIN' >/dev/null"
out="$(guard_sh copilot "$LINKBIN:/usr/bin:/bin")"
check "D2. no real copilot findable on PATH → falls back to /opt/homebrew/bin" \
  "printf '%s' \"\$out\" | grep -F 'put /opt/homebrew/bin ahead of it on PATH' >/dev/null"
out="$(guard_sh copilot "$LINKBIN:$REALBIN:/usr/bin:/bin" LCARS_COPILOT_BIN)"
check "D2. a caller's variable hint names THAT variable, pointed at the real CLI" \
  "printf '%s' \"\$out\" | grep -F \"LCARS_COPILOT_BIN=$REALBIN/copilot\" >/dev/null && ! printf '%s' \"\$out\" | grep -F 'LCARS_WORKER_BIN' >/dev/null"
out="$(guard_sh copilot "$LINKBIN:$REALBIN:/usr/bin:/bin" 'restart the viewscreen')"
check "D2. a caller's plain hint is the sentence's last step" \
  "printf '%s' \"\$out\" | grep -F 'then restart the viewscreen.' >/dev/null"
out="$(guard_sh "$SHIM" "$REALBIN:/usr/bin:/bin")"
check "D2. an ABSOLUTE shim path: PATH order cannot cure it, so it says to use the real path in its place" \
  "printf '%s' \"\$out\" | grep -F \"$REALBIN/copilot in place of $SHIM\" >/dev/null && ! printf '%s' \"\$out\" | grep -F 'ahead of it on PATH' >/dev/null"
check "D2. FOLLOWING the PATH advice really cures it (real dir ahead of the shim link → allowed)" \
  "guard_sh copilot '$REALBIN:$LINKBIN:/usr/bin:/bin' | grep 'rc=0' >/dev/null"
for h in "" LCARS_COPILOT_BIN LCARS_WORKER_BIN 'restart the viewscreen'; do
  for p in "$LINKBIN:$REALBIN:/usr/bin:/bin" "$LINKBIN:/usr/bin:/bin" "$LINKBIN/:$REALBIN/:/usr/bin:/bin"; do
    check "D2 parity. copilot, hint='$h', PATH=${p//$TMPROOT/…}" \
      "[ \"\$(guard_sh copilot '$p' '$h')\" = \"\$(guard_py copilot '$p' '$h')\" ]"
  done
  check "D2 parity. absolute shim, hint='$h'" \
    "[ \"\$(guard_sh '$SHIM' '$REALBIN:/usr/bin:/bin' '$h')\" = \"\$(guard_py '$SHIM' '$REALBIN:/usr/bin:/bin' '$h')\" ]"
done

echo "D2. each call site names only the variable that wins THERE"
# init: resolves copilot through LCARS_COPILOT_BIN / PATH — never LCARS_WORKER_BIN.
IREPO="$TMPROOT/init-repo"; mkdir -p "$IREPO"; git -C "$IREPO" init -q
out="$(cd "$IREPO" && PATH="$LINKBIN:$REALBIN:/usr/bin:/bin" env -u LCARS_COPILOT_BIN -u LCARS_WORKER_BIN \
  LCARS_CLAUDE_BIN=no-such-claude-s217 LCARS_GH_BIN=no-such-gh-s217 bash "$REPO_ROOT/skills/lcars-init/init.sh" 2>&1)"; rc=$?
check "D2. init refuses the shim (non-zero)" "[ $rc -ne 0 ] && printf '%s' \"\$out\" | grep -F 'Refusing to start' >/dev/null"
check "D2. init's fix is the PATH fix + LCARS_COPILOT_BIN — never LCARS_WORKER_BIN (it does not win there)" \
  "printf '%s' \"\$out\" | grep -F \"put $REALBIN ahead of it on PATH\" >/dev/null && printf '%s' \"\$out\" | grep -F \"LCARS_COPILOT_BIN=$REALBIN/copilot\" >/dev/null && ! printf '%s' \"\$out\" | grep -F 'LCARS_WORKER_BIN' >/dev/null"
# worker-adapter: its bin IS ${LCARS_WORKER_BIN:-$cli}, so the variable wins —
# unless LCARS set it itself (approve / Number One re-pin: _INTERNAL=1), where a
# captain's prefix is overridden, so no variable is offered.
out="$(cd "$TMPROOT" && PATH="$LINKBIN:$REALBIN:/usr/bin:/bin" env -u LCARS_WORKER_BIN -u LCARS_WORKER_BIN_INTERNAL bash "$ADAPTER" spawn copilot repo-read "$TMPROOT/outd2a" "hello" 2>&1)"
check "D2. worker-adapter (bare copilot): PATH fix + LCARS_WORKER_BIN" \
  "printf '%s' \"\$out\" | grep -F \"put $REALBIN ahead of it on PATH\" >/dev/null && printf '%s' \"\$out\" | grep -F \"LCARS_WORKER_BIN=$REALBIN/copilot\" >/dev/null"
out="$(cd "$TMPROOT" && PATH="$LINKBIN:$REALBIN:/usr/bin:/bin" LCARS_WORKER_BIN=copilot LCARS_WORKER_BIN_INTERNAL=1 bash "$ADAPTER" spawn copilot repo-read "$TMPROOT/outd2b" "hello" 2>&1)"
check "D2. worker-adapter under LCARS's own re-pin (_INTERNAL=1): PATH fix only, no variable" \
  "printf '%s' \"\$out\" | grep -F \"put $REALBIN ahead of it on PATH\" >/dev/null && ! printf '%s' \"\$out\" | grep -F 'LCARS_WORKER_BIN=' >/dev/null"
# run.sh require_worker: the same rule as the adapter (external $LCARS_WORKER_BIN
# tops resolve_worker_bin; an _INTERNAL pin does not).
check "D2. run.sh require_worker passes the LCARS_WORKER_BIN hint only when not an internal pin" \
  "awk '/^require_worker\\(\\)/{on=1} on&&/lcars_worker_bin_guard \\\"\\\$WORKER_BIN\\\"/{print; exit}' '$REPO_ROOT/skills/lcars-run/run.sh' | grep -F 'hint' >/dev/null && grep -nE 'LCARS_WORKER_BIN_INTERNAL:-.*!= *\"?1|!= *\"1\".*LCARS_WORKER_BIN_INTERNAL' '$REPO_ROOT/skills/lcars-run/run.sh' | grep -F hint >/dev/null"
# daemon: the picker's engine outranks $LCARS_WORKER_BIN, so THAT variable is
# never offered — the PATH fix is the daemon's PATH, which means restarting the
# viewscreen. S238 FIX ROUND 1 (D2): the hint now ALSO names $LCARS_COPILOT_BIN,
# which does win at a daemon call site (the daemon swaps the picker's bare
# `copilot` for the file that variable names before anything spawns). Until then
# every daemon refusal sent the operator to reorder PATH and never mentioned the
# one variable that cures it, which he had no other way to discover.
dviol="$("$PY" - "$REPO_ROOT/web/lcars_serve/actions.py" "$REPO_ROOT/web" <<'PYEOF'
import ast, sys
src = open(sys.argv[1], encoding="utf-8").read()
bad = []
for n in ast.walk(ast.parse(src)):
    if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "editor_shim_refusal":
        args = n.args[1:] + [k.value for k in n.keywords]
        a = args[0] if args else None
        ok = (isinstance(a, ast.Constant) and "restart the viewscreen" in str(a.value)) or (
            isinstance(a, ast.Name) and a.id == "DAEMON_SHIM_HINT")
        if not ok:
            bad.append(str(n.lineno))
sys.path.insert(0, sys.argv[2])
from lcars_serve.worker_guard import DAEMON_HINT
if DAEMON_HINT != "LCARS_COPILOT_BIN restart the viewscreen":
    bad.append("DAEMON_HINT=%r" % DAEMON_HINT)
if "from .worker_guard import DAEMON_HINT as DAEMON_SHIM_HINT" not in src:
    bad.append("DAEMON_SHIM_HINT is not worker_guard.DAEMON_HINT")
print(" ".join(bad))
PYEOF
)"
check "D2. every daemon refusal ends 'then restart the viewscreen' and offers only LCARS_COPILOT_BIN ${dviol:+(lines: $dviol)}" "[ -z \"\$dviol\" ]"

# S218 — A RUN THE VIEWSCREEN STARTED. The daemon feeds the mission's persisted
# engine (often bare "copilot") to run.sh as $LCARS_WORKER_BIN, so a captain's
# `LCARS_WORKER_BIN=…` prefix can never reach it: the only fix that works is the
# daemon's PATH, which only a restart picks up. The daemon marks its children
# (LCARS_VIEWSCREEN_CHILD=1) and both bash call sites then give the daemon's
# sentence — PATH, then restart the viewscreen — and never name a variable.
echo "S218. a viewscreen-started run gets the daemon's fix, never a variable"
check "S218. the bash rule's daemon hint IS the daemon's (worker_guard.DAEMON_HINT)" \
  "[ \"\$(bash -c '. \"\$1\"; lcars_worker_bin_daemon_hint' _ '$GUARD')\" = \"\$(cd '$REPO_ROOT/web' && '$PY' -c 'from lcars_serve.worker_guard import DAEMON_HINT; print(DAEMON_HINT)')\" ]"
out="$(cd "$TMPROOT" && PATH="$LINKBIN:$REALBIN:/usr/bin:/bin" LCARS_WORKER_BIN=copilot LCARS_VIEWSCREEN_CHILD=1 env -u LCARS_WORKER_BIN_INTERNAL bash "$ADAPTER" spawn copilot repo-read "$TMPROOT/outs218a" "hello" 2>&1)"; rc=$?
check "S218. worker-adapter under the daemon: refused" "[ $rc -ne 0 ] && printf '%s' \"\$out\" | grep -F 'Refusing to start' >/dev/null"
check "S218. worker-adapter under the daemon: PATH fix, then restart the viewscreen" \
  "printf '%s' \"\$out\" | grep -F \"put $REALBIN ahead of it on PATH\" >/dev/null && printf '%s' \"\$out\" | grep -F 'then restart the viewscreen.' >/dev/null"
check "S218. worker-adapter under the daemon: never names a variable" \
  "! printf '%s' \"\$out\" | grep -F 'LCARS_WORKER_BIN=' >/dev/null"
# run.sh's require_worker — the Stage's own loud stop — on a real mission.
S218R="$TMPROOT/s218-repo"; mkdir -p "$S218R"
( cd "$S218R" && git init -q && git config user.email t@t && git config user.name t && git commit -q --allow-empty -m i )
mkdir -p "$S218R/.git/lcars/missions/m-1"
printf '{}\n' >"$S218R/.git/lcars/config.json"
printf '{ "id": "m-1", "type": "feature", "title": "t", "stage": "align" }\n' >"$S218R/.git/lcars/missions/m-1/state.json"
printf '# Mission\n' >"$S218R/.git/lcars/missions/m-1/prd.md"
printf '#!/bin/sh\nexit 0\n' >"$TMPROOT/gh-s218"; chmod +x "$TMPROOT/gh-s218"
out="$(cd "$S218R" && PATH="$LINKBIN:$REALBIN:/usr/bin:/bin" LCARS_WORKER_BIN=copilot LCARS_VIEWSCREEN_CHILD=1 \
  LCARS_GH_BIN="$TMPROOT/gh-s218" env -u LCARS_WORKER_BIN_INTERNAL bash "$REPO_ROOT/skills/lcars-run/run.sh" research --mission m-1 2>&1)"; rc=$?
check "S218. run.sh under the daemon: refused before any Stage work" "[ $rc -ne 0 ] && printf '%s' \"\$out\" | grep -F 'Refusing to start' >/dev/null"
check "S218. run.sh under the daemon: PATH fix, then restart the viewscreen, no variable" \
  "printf '%s' \"\$out\" | grep -F 'then restart the viewscreen.' >/dev/null && ! printf '%s' \"\$out\" | grep -F 'LCARS_WORKER_BIN=' >/dev/null"
out="$(cd "$S218R" && PATH="$LINKBIN:$REALBIN:/usr/bin:/bin" LCARS_WORKER_BIN=copilot \
  LCARS_GH_BIN="$TMPROOT/gh-s218" env -u LCARS_WORKER_BIN_INTERNAL -u LCARS_VIEWSCREEN_CHILD bash "$REPO_ROOT/skills/lcars-run/run.sh" research --mission m-1 2>&1)"
check "S218. run.sh from a terminal: unchanged — the variable is still offered there" \
  "printf '%s' \"\$out\" | grep -F \"LCARS_WORKER_BIN=$REALBIN/copilot\" >/dev/null && ! printf '%s' \"\$out\" | grep -F 'restart the viewscreen' >/dev/null"
# …and the daemon really marks what it dispatches (the one shared env builder).
dmark="$(cd "$REPO_ROOT/web" && "$PY" -c 'import sys
from lcars_serve.actions import Actions
a = Actions(sys.argv[1], {"run": "/bin/true"}, worker_bin="copilot")
_, env = a._resolve_run("run", ["drive"], {"LCARS_WORKER_BIN": "copilot"})
print(env.get("LCARS_VIEWSCREEN_CHILD", ""))' "$S218R" 2>&1)"
check "S218. every skill the daemon dispatches carries LCARS_VIEWSCREEN_CHILD=1 (got: $dmark)" "[ \"\$dmark\" = 1 ]"

check "SAFETY. no shim fixture was ever executed by anything above" "[ ! -e '$SENTINEL' ]"

echo "7. every place LCARS starts a worker CLI goes through the one guard"
# (a) bash: a line that EXECUTES a worker binary — a worker-bin variable used
#     as a command with a flag after it, or `copilot` itself as a command —
#     may only live in a file that calls lcars_worker_bin_guard.
viol="$(cd "$REPO_ROOT" && grep -rnE \
  '^[[:space:]]*([A-Z_]+=[^[:space:]]+[[:space:]]+)*(exec[[:space:]]+)?"\$\{?(bin|ENGINE_BIN|WORKER_BIN|LCARS_WORKER_BIN|COPILOT_BIN|LCARS_COPILOT_BIN)\}?"[[:space:]]+-|\$\("\$\{?(bin|ENGINE_BIN|WORKER_BIN|LCARS_WORKER_BIN|COPILOT_BIN)\}?"[[:space:]]+-' \
  skills --include='*.sh' | cut -d: -f1 | sort -u \
  | while read -r f; do grep -q 'lcars_worker_bin_guard' "$f" || echo "$f"; done)"
check "7. every bash file that execs a worker bin calls lcars_worker_bin_guard ${viol:+(offenders: $viol)}" "[ -z \"\$viol\" ]"
bare="$(cd "$REPO_ROOT" && grep -rnE '(^|[;&|(]|\$\(|exec[[:space:]])[[:space:]]*copilot[[:space:]]+-' \
  skills web/lcars_serve install.sh --include='*.sh' --include='*.py' \
  | grep -vE '^[^:]+:[0-9]+:[[:space:]]*#')"
check "7. no bare \`copilot -…\` invocation anywhere in skills/ or the daemon ${bare:+(found: $bare)}" "[ -z \"\$bare\" ]"
check "7. worker-adapter's one exec is preceded by the guard in adapter_spawn" \
  "awk '/^adapter_spawn\\(\\)/{on=1} on&&/lcars_worker_bin_guard/{g=1} on&&/\"\\\$bin\" -p/{print (g?\"ok\":\"late\"); exit}' '$ADAPTER' | grep -q ok"
# (b) python: any argv list shaped like a worker turn — [<bin>, "-p", …] — or
#     a literal "copilot" argv[0] must sit in a function that calls the guard.
pyviol="$("$PY" - "$REPO_ROOT" <<'PYEOF'
import ast, os, sys
root = sys.argv[1]
bad = []
paths = []
for base in ("web/lcars_serve", "skills"):
    for d, _, fs in os.walk(os.path.join(root, base)):
        if "/tests" in d:
            continue
        paths += [os.path.join(d, f) for f in fs if f.endswith(".py")]
for p in paths:
    tree = ast.parse(open(p, encoding="utf-8").read())
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        spawns = []
        for n in ast.walk(fn):
            if isinstance(n, ast.List) and len(n.elts) >= 2:
                a, b = n.elts[0], n.elts[1]
                if isinstance(b, ast.Constant) and b.value == "-p" and not isinstance(a, ast.Constant):
                    spawns.append(n.lineno)
                if isinstance(a, ast.Constant) and a.value == "copilot":
                    spawns.append(n.lineno)
        if not spawns:
            continue
        guarded = any(isinstance(n, ast.Name) and n.id in ("editor_shim_refusal", "refuse_editor_shim")
                      or isinstance(n, ast.Attribute) and n.attr in ("editor_shim_refusal", "refuse_editor_shim")
                      for n in ast.walk(fn))
        if not guarded:
            bad.append("%s:%s %s" % (os.path.relpath(p, root), spawns[0], fn.name))
print("\n".join(bad))
PYEOF
)"
check "7. every daemon function that builds a worker argv calls the guard ${pyviol:+(offenders: $pyviol)}" "[ -z \"\$pyviol\" ]"

# ==========================================================================
# S222 — A PERSISTED ENGINE IS A PATH, NOT A NAME.
#
# THE DEFECT. `lcars file` writes the engine into a mission's state.json as a
# BARE NAME — `"workerBin": "copilot"` — and every later subprocess resolves
# that name through PATH. On any machine with the VS Code Copilot extension
# installed, `which copilot` IS the shim this file exists to refuse. So the
# guard correctly refuses, and what the captain sees is his mission failing,
# not his machine being saved. Measured 2026-09-20: a filed mission came back
# "⚠ estimator unavailable" with no cost pill; the same mission re-run by hand
# with the absolute path produced a valid estimate in one worker.
#
# THE CURE, AND ITS EXACT LIMITS. A name LCARS WROTE FOR ITSELF is normalised
# to the real CLI's absolute path — at filing time, and when a mission's
# PERSISTED engine is read. That is all. An engine the OPERATOR named (an
# explicit $LCARS_WORKER_BIN, config.json, the daemon's own hand-off) is left
# exactly as it was and the guard still refuses it, loudly, with its sentence
# — because refusing the fork bomb is right, and silently rewriting what a
# person typed would hide the one thing they need to fix.
# ==========================================================================
echo "S222. a persisted engine is normalised to the real CLI; typed ones are not"

prefer() { # <bin> [PATH]
  PATH="${2:-$PATH}" bash -c '. "$1"; lcars_worker_bin_prefer_real "$2"' _ "$GUARD" "$1"
}
check "S222. bare \`copilot\` that would hit the shim becomes the REAL absolute path" \
  "[ \"\$(prefer copilot '$LINKBIN:$REALBIN:/usr/bin:/bin')\" = '$REALBIN/copilot' ]"
check "S222. …and with no real copilot on PATH, the path the refusal names" \
  "[ \"\$(prefer copilot '$LINKBIN:/usr/bin:/bin')\" = '/opt/homebrew/bin/copilot' ]"
check "S222. a bare \`copilot\` that is ALREADY fine is left alone (no gratuitous rewrite)" \
  "[ \"\$(prefer copilot '$REALBIN:/usr/bin:/bin')\" = 'copilot' ]"
check "S222. an ABSOLUTE shim path is replaced too — PATH order cannot cure that one" \
  "[ \"\$(prefer '$SHIM' '$REALBIN:/usr/bin:/bin')\" = '$REALBIN/copilot' ]"
check "S222. \`claude\` is untouched" \
  "[ \"\$(prefer claude '$LINKBIN:$REALBIN:/usr/bin:/bin')\" = 'claude' ]"
check "S222. a bin that is nowhere on PATH is untouched (not this rule's to invent)" \
  "[ \"\$(prefer no-such-cli-s222 '$LINKBIN:/usr/bin:/bin')\" = 'no-such-cli-s222' ]"
check "S222. the empty string stays empty (callers use it to mean 'no engine')" \
  "[ -z \"\$(prefer '' '$LINKBIN:/usr/bin:/bin')\" ]"
check "S222. NOTHING was executed to work any of that out" "[ ! -e '$SENTINEL' ]"

# THE LOAD-BEARING ROW. A mission ALREADY on disk carrying the bare name — the
# state every mission filed before tonight is in — must run. This is the whole
# reason the fix is in the READ path and not only in `lcars file`.
S222R="$TMPROOT/s222-repo"; mkdir -p "$S222R"
( cd "$S222R" && git init -q && git config user.email t@t && git config user.name t && git commit -q --allow-empty -m i )
mkdir -p "$S222R/.git/lcars/missions/m-1"
printf '{}\n' >"$S222R/.git/lcars/config.json"
printf '{ "id": "m-1", "type": "feature", "title": "t", "stage": "align", "workerBin": "copilot" }\n' \
  >"$S222R/.git/lcars/missions/m-1/state.json"
printf '# Mission\n' >"$S222R/.git/lcars/missions/m-1/prd.md"
printf '#!/bin/sh\nexit 0\n' >"$TMPROOT/gh-s222"; chmod +x "$TMPROOT/gh-s222"
# A REAL copilot that LEAVES A MARK. The run's own readout basenames the engine
# ("worker: copilot"), so it cannot tell a cured run from a broken one — only
# WHICH FILE ACTUALLY RAN can. This one records that it did.
S222BIN="$TMPROOT/s222-real-bin"; mkdir -p "$S222BIN"
printf '#!/bin/sh\n: >"%s/s222-real-ran"\necho "copilot 0.0 (stub)"\nexit 0\n' "$TMPROOT" \
  >"$S222BIN/copilot"; chmod +x "$S222BIN/copilot"
out="$(cd "$S222R" && PATH="$LINKBIN:$S222BIN:/usr/bin:/bin" LCARS_GH_BIN="$TMPROOT/gh-s222" \
  env -u LCARS_WORKER_BIN -u LCARS_WORKER_BIN_INTERNAL -u LCARS_VIEWSCREEN_CHILD \
  bash "$REPO_ROOT/skills/lcars-run/run.sh" research --mission m-1 2>&1)"
check "S222. an EXISTING mission recording bare \`copilot\` is no longer refused by the guard" \
  "! printf '%s' \"\$out\" | grep -F 'Refusing to start' >/dev/null"
check "S222. …and the file that actually RAN is the real CLI, not the shim" \
  "[ -f '$TMPROOT/s222-real-ran' ]"
check "S222. …and still nothing executed the shim" "[ ! -e '$SENTINEL' ]"

# THE OTHER DIRECTION, and it is the one that keeps this file honest: a shim
# the OPERATOR named is still refused, with the sentence it always gave. (The
# S218/D2 rows above already drive every wording of it; this row is here so a
# future reader of the S222 block sees both halves in one place.)
out="$(cd "$S222R" && PATH="$LINKBIN:$REALBIN:/usr/bin:/bin" LCARS_WORKER_BIN=copilot \
  LCARS_GH_BIN="$TMPROOT/gh-s222" env -u LCARS_WORKER_BIN_INTERNAL -u LCARS_VIEWSCREEN_CHILD \
  bash "$REPO_ROOT/skills/lcars-run/run.sh" research --mission m-1 2>&1)"
check "S222. an engine the OPERATOR typed is still refused, never silently rewritten" \
  "printf '%s' \"\$out\" | grep -F 'Refusing to start' >/dev/null"

# AND THE FILING HALF: a mission filed from now on records the path, not the name.
check "S222. file.sh normalises the engine it PERSISTS through the same one rule" \
  "grep -F 'lcars_worker_bin_prefer_real' '$REPO_ROOT/skills/lcars-file/file.sh' >/dev/null"

# ==========================================================================
# S231 — THE FALLBACK, NOT A WEAKENING.
#
# The VS Code Copilot extension puts its own `copilot` shim ON PATH, AHEAD of
# /opt/homebrew/bin. A bare `copilot` therefore PATH-resolves to the shim and
# the guard refuses it — CORRECTLY, the fork-bomb protection is right. But a
# GUI/editor PATH often does not include /opt/homebrew/bin at all, so the real
# CLI, sitting right there at a known absolute location, is never even looked
# for and Holodeck will not start.
#
# The cure is a FALLBACK, never a weakening: when the PATH-resolved `copilot`
# turns out to be the shim, look for a REAL CLI at the known absolute locations
# and hand back the first that resolves and is NOT itself a shim — on STDOUT,
# with one plain sentence naming it — so the caller runs THAT. Only when no real
# CLI can be found anywhere does it refuse, exactly as before. Resolution stays
# resolution: lcars_worker_bin_resolve + _lcars_worker_bin_is_shim, never a run.
# ==========================================================================
echo "S231. a shim-first PATH falls back to a real CLI at a known absolute location"

# A REAL (non-shim) copilot at a stand-in "absolute location" the test injects
# via $LCARS_WORKER_BIN_FALLBACKS — never the captain's real /opt/homebrew one.
# Self-answering: never run by the guard, harmless (no sentinel) if it were.
ABSREAL_DIR="$TMPROOT/abs-real"; mkdir -p "$ABSREAL_DIR"
ABSREAL="$ABSREAL_DIR/copilot"
printf '#!/bin/sh\necho "copilot 0.0 (stub)"\nexit 0\n' >"$ABSREAL"; chmod +x "$ABSREAL"

GOUT="$TMPROOT/g231.out"; GERR="$TMPROOT/g231.err"
# run_guard <bin> <PATH> <fallbacks> -> echoes rc; stdout→$GOUT, stderr→$GERR.
run_guard() {
  PATH="$2" LCARS_WORKER_BIN_FALLBACKS="$3" \
    bash -c '. "$1"; lcars_worker_bin_guard "$2"' _ "$GUARD" "$1" >"$GOUT" 2>"$GERR"
  echo "$?"
}

# --- unit: the fallback resolver itself -----------------------------------
fb() { PATH="/usr/bin:/bin" LCARS_WORKER_BIN_FALLBACKS="$1" \
        bash -c '. "$1"; lcars_worker_bin_fallback' _ "$GUARD"; }
check "S231. fallback returns the first real (non-shim) absolute CLI" \
  "[ \"\$(fb \"$SHIM $ABSREAL\")\" = '$ABSREAL' ]"
check "S231. fallback SKIPS a location that is itself the shim" \
  "[ \"\$(fb \"$SHIM\")\" = '' ] ; fb \"$SHIM\" >/dev/null ; [ \$? -ne 0 ]"
check "S231. fallback with no locations set fails (nothing to fall back to)" \
  "fb '' >/dev/null ; [ \$? -ne 0 ]"

# --- CONTROL (a): shim first on PATH AND a real CLI present → the REAL one ---
rc="$(run_guard copilot "$LINKBIN:/usr/bin:/bin" "$ABSREAL")"
check "S231(a). CURE — allowed (rc 0), does not refuse" "[ '$rc' = 0 ]"
check "S231(a). CURE — chose the real absolute CLI, on stdout for the caller to run" \
  "[ \"\$(cat '$GOUT')\" = '$ABSREAL' ]"
check "S231(a). CURE — said so in one plain sentence naming the binary it chose" \
  "grep -qF '$ABSREAL' '$GERR' && [ \"\$(grep -c . '$GERR')\" = 1 ]"
check "S231(a). CURE — and NOTHING executed the shim to work that out" "[ ! -e '$SENTINEL' ]"

# --- CONTROL (b): shim first AND no real CLI anywhere → STILL REFUSES --------
# THE MOST IMPORTANT CONTROL: the fork-bomb protection is intact.
rc="$(run_guard copilot "$LINKBIN:/usr/bin:/bin" "")"
check "S231(b). PROTECTION — with no real CLI anywhere it STILL REFUSES (rc 1)" "[ '$rc' = 1 ]"
check "S231(b). PROTECTION — with the same refusal sentence" \
  "grep -qF 'Refusing to start' '$GERR'"
check "S231(b). PROTECTION — it did not silently swap in anything (stdout empty)" \
  "[ -z \"\$(cat '$GOUT')\" ]"
# …and a 'fallback location' that is itself a shim is no fallback at all.
rc="$(run_guard copilot "$LINKBIN:/usr/bin:/bin" "$SHIM")"
check "S231(b). PROTECTION — a fallback location that IS a shim is rejected → still refuses" \
  "[ '$rc' = 1 ]"
check "S231(b). PROTECTION — and nothing executed" "[ ! -e '$SENTINEL' ]"

# --- CONTROL (c): a real CLI already first on PATH → UNCHANGED ---------------
rc="$(run_guard copilot "$REALBIN:/usr/bin:/bin" "$ABSREAL")"
check "S231(c). UNCHANGED — a real CLI first on PATH is allowed (rc 0)" "[ '$rc' = 0 ]"
check "S231(c). UNCHANGED — no override emitted (stdout empty → original bin runs)" \
  "[ -z \"\$(cat '$GOUT')\" ]"
check "S231(c). UNCHANGED — and nothing is announced" "[ ! -s '$GERR' ]"

# --- REQ 4: an explicitly-set ABSOLUTE shim still wins, still shim-checked ---
# PATH order cannot cure a bin someone named by absolute path, so it is NOT
# rescued by the fallback — it goes straight to the refusal, loudly, so the
# person fixes it where they set it.
rc="$(run_guard "$SHIM" "$REALBIN:/usr/bin:/bin" "$ABSREAL")"
check "S231(req4). an ABSOLUTE shim path still REFUSES even when a fallback exists" "[ '$rc' = 1 ]"
check "S231(req4). …and was NOT silently swapped (stdout empty)" "[ -z \"\$(cat '$GOUT')\" ]"

# --- END-TO-END: worker-adapter actually SPAWNS the fallback, never the shim -
# A real fallback CLI that LEAVES A MARK when run — the only proof of WHICH file
# ran. If the shim ran instead, the sentinel would exist; it must not.
ABSMARK_DIR="$TMPROOT/abs-mark"; mkdir -p "$ABSMARK_DIR"
ABSMARK="$ABSMARK_DIR/copilot"
printf '#!/bin/sh\n: >"%s/absmark-ran"\nexit 0\n' "$TMPROOT" >"$ABSMARK"; chmod +x "$ABSMARK"
OUTE="$TMPROOT/out231-e2e"
( cd "$TMPROOT" && PATH="$LINKBIN:/usr/bin:/bin" LCARS_WORKER_BIN_FALLBACKS="$ABSMARK" \
  env -u LCARS_WORKER_BIN bash "$ADAPTER" spawn copilot repo-read "$OUTE" "hi" ) >/dev/null 2>&1
check "S231(a-e2e). worker-adapter ran the REAL fallback CLI, not the shim" \
  "[ -f '$TMPROOT/absmark-ran' ]"
check "S231(a-e2e). …and the shim was never executed" "[ ! -e '$SENTINEL' ]"

# ==========================================================================
# S238 (A2). THE REFUSAL NAMES THE FAILURE MODE THAT ACTUALLY HAPPENS
#
# MEASURED BY THE S238 GATING SPIKE, in the worst case anyone could build (no
# real copilot anywhere on PATH; brew/npm/curl/wget all stubbed to refuse):
# shim 0.0.394 does NOT loop. 0.1s, 1240 processes against a 1219 baseline, no
# recursion — because copilotCLIShim.js strips its own `__dirname` out of the
# child's PATH before it spawns bare `copilot`, so the child finds the REAL cli
# or nothing. The old sentence's mechanism ("calls `copilot` back by name until
# the machine runs out of processes") is therefore FALSE for this shim, and a
# refusal that states a mechanism nobody can reproduce is a refusal the next
# person disbelieves and disables.
#
# REFUSING IS STILL RIGHT, for the reason the spike DID find: with no real CLI
# behind it the shim prints an install prompt and — under the daemon's
# stdin=DEVNULL — exits 0 with no model output. A SILENT GARBAGE TURN, which is
# worse than a crash because every caller reads it as success.
echo "S238(A2). the refusal states the failure the spike measured, not the one it disproved"
out="$(guard_sh copilot "$LINKBIN:$REALBIN:/usr/bin:/bin")"
check "S238(A2). the disproved fork-bomb mechanism is GONE from the sentence" \
  "! printf '%s' \"\$out\" | grep -F 'out of processes' >/dev/null"
check "S238(A2). it says the shim EXITS 0" \
  "printf '%s' \"\$out\" | grep -F 'exits 0' >/dev/null"
check "S238(A2). …with no model output (the silent-success shape)" \
  "printf '%s' \"\$out\" | grep -F 'no model output' >/dev/null"
check "S238(A2). still ONE sentence" \
  "[ \"\$(printf '%s\n' \"\$out\" | grep -vc '^rc=')\" = 1 ]"
check "S238(A2). still names the path it resolved to" \
  "printf '%s' \"\$out\" | grep -F 'github.copilot-chat/copilotCli/copilot' >/dev/null"
check "S238(A2). still names the fix" \
  "printf '%s' \"\$out\" | grep -F \"put $REALBIN ahead of it on PATH\" >/dev/null"
check "S238(A2). BYTE-IDENTICAL in the daemon's copy" \
  "[ \"\$(guard_sh copilot '$LINKBIN:$REALBIN:/usr/bin:/bin')\" = \"\$(guard_py copilot '$LINKBIN:$REALBIN:/usr/bin:/bin')\" ]"
check "S238(A2). …and for the absolute-shim wording too" \
  "[ \"\$(guard_sh '$SHIM' '$REALBIN:/usr/bin:/bin')\" = \"\$(guard_py '$SHIM' '$REALBIN:/usr/bin:/bin')\" ]"

# ==========================================================================
# S238 (A1). AN EXPLICIT OVERRIDE WINS OVER A BARE ENGINE NAME
#
# THE REAL DEFECT THE SPIKE FOUND. The board always sends a BARE engine NAME
# ("copilot") in the POST body, and `_worker_turn` does `bin_ = engine or
# self.worker_bin` — so the picker's bare name outranks an operator's
# $LCARS_WORKER_BIN with NO effect and NO warning. An operator who points LCARS
# at a known-good binary and watches it be ignored in silence has no way to tell
# that from the binary being broken.
#
# The cure is engine-specific and ADDITIVE: when the resolved engine is a BARE
# NAME (no "/"), $LCARS_COPILOT_BIN stands in for it. A bin someone named by
# PATH is never rewritten (their path wins, and the shim guard still judges it),
# and an override that does not exist / is not executable is REFUSED BY NAME
# with the path quoted — never silently dropped back to PATH, which is the exact
# silence this fixes.
#
# NOTHING HERE EXECUTES ANYTHING either: isfile + access(X_OK) only.
echo "S238(A1). an explicit copilot override beats a bare engine name"
over_py() { # <bin> [LCARS_COPILOT_BIN] -> "chosen<NL>refusal..." then rc=
  local v="${2-}"
  if [ "$#" -lt 2 ]; then
    env -u LCARS_COPILOT_BIN "$PY" -c 'import sys; sys.path.insert(0, sys.argv[1])
from lcars_serve.worker_guard import explicit_override
b, m = explicit_override(sys.argv[2])
print("bin=%s" % b)
print("refusal=%s" % (m or ""))' "$REPO_ROOT/web" "$1" 2>&1
  else
    LCARS_COPILOT_BIN="$v" "$PY" -c 'import sys; sys.path.insert(0, sys.argv[1])
from lcars_serve.worker_guard import explicit_override
b, m = explicit_override(sys.argv[2])
print("bin=%s" % b)
print("refusal=%s" % (m or ""))' "$REPO_ROOT/web" "$1" 2>&1
  fi
}
OVREAL="$TMPROOT/override-bin/copilot"
mkdir -p "$(dirname "$OVREAL")"
printf '#!/bin/sh\necho "copilot 1.0.91 (stub)"\nexit 0\n' >"$OVREAL"; chmod +x "$OVREAL"
OVMISSING="$TMPROOT/override-bin/no-such-copilot"
OVNOTEXEC="$TMPROOT/override-bin/copilot-not-exec"
printf 'not a program\n' >"$OVNOTEXEC"; chmod 644 "$OVNOTEXEC"

out="$(over_py copilot "$OVREAL")"
check "S238(A1). a real override REPLACES the bare name" \
  "printf '%s' \"\$out\" | grep -qF \"bin=$OVREAL\""
check "S238(A1). …and is never refused" \
  "printf '%s' \"\$out\" | grep -qx 'refusal='"
out="$(over_py copilot "$OVMISSING")"
check "S238(A1). an override that is not there is REFUSED (not silently dropped)" \
  "printf '%s' \"\$out\" | grep -q 'refusal=Refusing to start'"
check "S238(A1). …naming the variable BY NAME" \
  "printf '%s' \"\$out\" | grep -qF 'LCARS_COPILOT_BIN'"
check "S238(A1). …and QUOTING the path it was pointed at" \
  "printf '%s' \"\$out\" | grep -qF \"\\\"$OVMISSING\\\"\""
check "S238(A1). …in ONE sentence" \
  "[ \"\$(printf '%s\n' \"\$out\" | grep -c '^refusal=.')\" = 1 ]"
out="$(over_py copilot "$OVNOTEXEC")"
check "S238(A1). a present but NON-EXECUTABLE override is refused too" \
  "printf '%s' \"\$out\" | grep -q 'refusal=Refusing to start'"
out="$(over_py "$REALBIN/copilot" "$OVREAL")"
check "S238(A1). a bin someone named BY PATH wins — the override never rewrites it" \
  "printf '%s' \"\$out\" | grep -qF \"bin=$REALBIN/copilot\" && printf '%s' \"\$out\" | grep -qx 'refusal='"
out="$(over_py claude "$OVREAL")"
check "S238(A1). it is ENGINE-SPECIFIC — a claude engine is untouched" \
  "printf '%s' \"\$out\" | grep -qx 'bin=claude' && printf '%s' \"\$out\" | grep -qx 'refusal='"
out="$(over_py copilot)"
check "S238(A1). with the variable UNSET nothing changes (additive)" \
  "printf '%s' \"\$out\" | grep -qx 'bin=copilot' && printf '%s' \"\$out\" | grep -qx 'refusal='"
out="$(over_py copilot "")"
check "S238(A1). set-but-EMPTY is 'no override', not a refusal" \
  "printf '%s' \"\$out\" | grep -qx 'bin=copilot' && printf '%s' \"\$out\" | grep -qx 'refusal='"
check "S238(A1). and nothing was executed to work any of that out" "[ ! -e '$SENTINEL' ]"

# ==========================================================================
# S238 FIX ROUND 1, DEFECT 1. THE TWO COPIES OF THE ONE RULE HAD DIVERGED IN
# BEHAVIOUR WHILE THE PARITY TEST HELD THE SENTENCE BYTE-IDENTICAL.
#
# MEASURED (S238 fix round 1, by the orchestrator, in the IDENTICAL shim-first
# PATH): bash returned rc 0 and printed /opt/homebrew/bin/copilot — the S231
# fallback, auto-repairing with zero configuration. Python REFUSED, with the
# PATH lecture, because it had no fallback at all: its FALLBACK_DIR only ever
# worded the refusal. So the daemon refused to spawn `run.sh` in exactly the
# case where run.sh itself would have shrugged and used the real CLI — a red
# failed card with `stageFailure=1` on the lane the captain actually uses
# (POST /api/mission/<id>/start), while POST /api/align/start worked.
#
# The parity loop above compares the SENTENCE. These rows compare the
# BEHAVIOUR — rc, the bin chosen on stdout, and the note on stderr — which is
# the gap the divergence shipped through.
echo "S238(FR1-D1). the daemon's copy has the bash copy's S231 fallback (BEHAVIOUR parity)"

PGOUT="$TMPROOT/g-fr1-py.out"; PGERR="$TMPROOT/g-fr1-py.err"
# run_guard_py <bin> <PATH> <fallbacks> [hint] -> echoes rc; the bash guard's
# three outputs, from the daemon's copy: stdout = the bin to start when it was
# substituted (empty otherwise), stderr = the one note/refusal sentence.
run_guard_py() {
  PATH="$2" LCARS_WORKER_BIN_FALLBACKS="$3" \
    "$PY" -c 'import sys; sys.path.insert(0, sys.argv[1])
from lcars_serve.worker_guard import editor_shim_refusal, shim_fallback
chosen, note = shim_fallback(sys.argv[2])
if note:
    sys.stdout.write(chosen); sys.stderr.write(note + "\n"); raise SystemExit(0)
m = editor_shim_refusal(sys.argv[2], sys.argv[3])
if m:
    sys.stderr.write(m + "\n"); raise SystemExit(1)
raise SystemExit(0)' "$REPO_ROOT/web" "$1" "${4:-}" >"$PGOUT" 2>"$PGERR"
  echo "$?"
}

# --- unit: the daemon's fallback resolver, the twin of lcars_worker_bin_fallback
fb_py() { PATH="/usr/bin:/bin" LCARS_WORKER_BIN_FALLBACKS="$1" \
  "$PY" -c 'import sys; sys.path.insert(0, sys.argv[1])
from lcars_serve.worker_guard import fallback_bin
sys.stdout.write(fallback_bin())' "$REPO_ROOT/web"; }
check "S238(FR1-D1). py fallback returns the first real (non-shim) absolute CLI" \
  "[ \"\$(fb_py \"$SHIM $ABSREAL\")\" = '$ABSREAL' ]"
check "S238(FR1-D1). py fallback SKIPS a location that is itself the shim" \
  "[ \"\$(fb_py \"$SHIM\")\" = '' ]"
check "S238(FR1-D1). py fallback with no locations set returns nothing" \
  "[ \"\$(fb_py '')\" = '' ]"
check "S238(FR1-D1). py fallback agrees with bash on all three" \
  "[ \"\$(fb_py \"$SHIM $ABSREAL\")\" = \"\$(fb \"$SHIM $ABSREAL\")\" ] && [ \"\$(fb_py \"$SHIM\")\" = \"\$(fb \"$SHIM\")\" ]"

# --- THE DEFECT ROW (a): shim first on PATH AND a real CLI present ------------
rcpy="$(run_guard_py copilot "$LINKBIN:/usr/bin:/bin" "$ABSREAL")"
check "S238(FR1-D1a). CURE — the daemon's copy ALLOWS it (rc 0), it does not refuse" \
  "[ '$rcpy' = 0 ]"
check "S238(FR1-D1a). CURE — it chose the real absolute CLI for the caller to start" \
  "[ \"\$(cat '$PGOUT')\" = '$ABSREAL' ]"
check "S238(FR1-D1a). CURE — and said so in ONE plain sentence naming that binary" \
  "grep -qF '$ABSREAL' '$PGERR' && [ \"\$(grep -c . '$PGERR')\" = 1 ]"
check "S238(FR1-D1a). CURE — nothing was executed to work that out" "[ ! -e '$SENTINEL' ]"

# --- CONTROL (b): no real CLI anywhere → the protection is INTACT ------------
rcpy="$(run_guard_py copilot "$LINKBIN:/usr/bin:/bin" "")"
check "S238(FR1-D1b). PROTECTION — with no real CLI anywhere the daemon STILL REFUSES" \
  "[ '$rcpy' = 1 ] && grep -qF 'Refusing to start' '$PGERR'"
check "S238(FR1-D1b). PROTECTION — and it swapped in nothing (stdout empty)" \
  "[ -z \"\$(cat '$PGOUT')\" ]"
rcpy="$(run_guard_py copilot "$LINKBIN:/usr/bin:/bin" "$SHIM")"
check "S238(FR1-D1b). PROTECTION — a fallback location that IS a shim is no fallback" \
  "[ '$rcpy' = 1 ]"

# --- CONTROL (c): a real CLI already first on PATH → UNCHANGED ---------------
rcpy="$(run_guard_py copilot "$REALBIN:/usr/bin:/bin" "$ABSREAL")"
check "S238(FR1-D1c). UNCHANGED — a real CLI first on PATH is allowed, silently" \
  "[ '$rcpy' = 0 ] && [ -z \"\$(cat '$PGOUT')\" ] && [ ! -s '$PGERR' ]"

# --- CONTROL (req4): an ABSOLUTE shim is never rescued, here either ----------
rcpy="$(run_guard_py "$SHIM" "$REALBIN:/usr/bin:/bin" "$ABSREAL")"
check "S238(FR1-D1req4). an ABSOLUTE shim path still REFUSES even with a fallback" \
  "[ '$rcpy' = 1 ] && [ -z \"\$(cat '$PGOUT')\" ]"

# --- THE PARITY THAT WAS MISSING: rc + stdout + stderr, not just the sentence -
# Each row is run through BOTH copies in the same PATH and the same fallback
# list, and all THREE outputs are compared. Row (a) is the one that was red.
beh_sh() { local rc; rc="$(run_guard "$1" "$2" "$3")"
  printf 'rc=%s|out=%s|err=%s' "$rc" "$(cat "$GOUT")" "$(cat "$GERR")"; }
beh_py() { local rc; rc="$(run_guard_py "$1" "$2" "$3")"
  printf 'rc=%s|out=%s|err=%s' "$rc" "$(cat "$PGOUT")" "$(cat "$PGERR")"; }
check "S238(FR1-D1). BEHAVIOUR parity (a) shim-first PATH + a real fallback" \
  "[ \"\$(beh_sh copilot '$LINKBIN:/usr/bin:/bin' '$ABSREAL')\" = \"\$(beh_py copilot '$LINKBIN:/usr/bin:/bin' '$ABSREAL')\" ]"
check "S238(FR1-D1). BEHAVIOUR parity (b) shim-first PATH + NO fallback" \
  "[ \"\$(beh_sh copilot '$LINKBIN:/usr/bin:/bin' '')\" = \"\$(beh_py copilot '$LINKBIN:/usr/bin:/bin' '')\" ]"
check "S238(FR1-D1). BEHAVIOUR parity (c) real CLI first on PATH" \
  "[ \"\$(beh_sh copilot '$REALBIN:/usr/bin:/bin' '$ABSREAL')\" = \"\$(beh_py copilot '$REALBIN:/usr/bin:/bin' '$ABSREAL')\" ]"
check "S238(FR1-D1). BEHAVIOUR parity (req4) an absolute shim + a real fallback" \
  "[ \"\$(beh_sh '$SHIM' '$REALBIN:/usr/bin:/bin' '$ABSREAL')\" = \"\$(beh_py '$SHIM' '$REALBIN:/usr/bin:/bin' '$ABSREAL')\" ]"
check "S238(FR1-D1). BEHAVIOUR parity — a fallback location that is itself a shim" \
  "[ \"\$(beh_sh copilot '$LINKBIN:/usr/bin:/bin' '$SHIM')\" = \"\$(beh_py copilot '$LINKBIN:/usr/bin:/bin' '$SHIM')\" ]"
# POSITIVE CONTROL for the comparison itself: a row whose two sides MUST differ
# would be caught. (a) above is allow-with-substitution; (b) is a refusal — if
# the comparator were blind, these two would compare equal.
check "S238(FR1-D1). CONTROL — the comparator can tell an allow from a refusal" \
  "[ \"\$(beh_py copilot '$LINKBIN:/usr/bin:/bin' '$ABSREAL')\" != \"\$(beh_py copilot '$LINKBIN:/usr/bin:/bin' '')\" ]"
check "S238(FR1-D1). and no shim fixture was executed by any of it" "[ ! -e '$SENTINEL' ]"

# ==========================================================================
# S238 FIX ROUND 1, DEFECT 2. THE REFUSAL NEVER NAMED THE CURE THIS ROUND BUILT.
#
# Every daemon-side refusal ended "…put /opt/homebrew/bin ahead of it on PATH …
# then restart the viewscreen" and NEVER mentioned $LCARS_COPILOT_BIN — the one
# variable S238 added for exactly this, and the one an operator cannot discover
# from the message. Words only: the guard's hint mechanism already knows how to
# name a variable, so the daemon's hint now names one AND keeps the restart.
echo "S238(FR1-D2). the daemon's refusal names LCARS_COPILOT_BIN, the cure that exists"
DHINT_SH="$(bash -c '. "$1"; lcars_worker_bin_daemon_hint' _ "$GUARD")"
check "S238(FR1-D2). the daemon hint names the variable" \
  "printf '%s' \"\$DHINT_SH\" | grep -qF 'LCARS_COPILOT_BIN'"
check "S238(FR1-D2). …and still ends with the restart (the daemon's PATH needs one)" \
  "printf '%s' \"\$DHINT_SH\" | grep -qF 'restart the viewscreen'"
out="$(guard_sh copilot "$LINKBIN:$REALBIN:/usr/bin:/bin" "$DHINT_SH")"
check "S238(FR1-D2). the sentence offers LCARS_COPILOT_BIN pointed at the real CLI" \
  "printf '%s' \"\$out\" | grep -qF \"LCARS_COPILOT_BIN=$REALBIN/copilot\""
check "S238(FR1-D2). …and still ends 'then restart the viewscreen.'" \
  "printf '%s' \"\$out\" | grep -qF 'then restart the viewscreen.'"
check "S238(FR1-D2). …in ONE sentence (one line, one full stop at the end)" \
  "[ \"\$(printf '%s\n' \"\$out\" | grep -vc '^rc=')\" = 1 ]"
check "S238(FR1-D2). …byte-identical in the daemon's own copy" \
  "[ \"\$(guard_sh copilot '$LINKBIN:$REALBIN:/usr/bin:/bin' \"\$DHINT_SH\")\" = \"\$(guard_py copilot '$LINKBIN:$REALBIN:/usr/bin:/bin' \"\$DHINT_SH\")\" ]"
# CONTROLS — the two original hint shapes are untouched.
out="$(guard_sh copilot "$LINKBIN:$REALBIN:/usr/bin:/bin" 'restart the viewscreen')"
check "S238(FR1-D2). CONTROL — a plain hint alone is still just ', then <hint>'" \
  "printf '%s' \"\$out\" | grep -qF 'then restart the viewscreen.' && ! printf '%s' \"\$out\" | grep -qF 'LCARS_COPILOT_BIN'"
out="$(guard_sh copilot "$LINKBIN:$REALBIN:/usr/bin:/bin" LCARS_COPILOT_BIN)"
check "S238(FR1-D2). CONTROL — a variable hint alone still names only the variable" \
  "printf '%s' \"\$out\" | grep -qF \"LCARS_COPILOT_BIN=$REALBIN/copilot\" && ! printf '%s' \"\$out\" | grep -qF ', then '"
for p in "$LINKBIN:$REALBIN:/usr/bin:/bin" "$LINKBIN:/usr/bin:/bin"; do
  check "S238(FR1-D2) parity. composed hint, PATH=${p//$TMPROOT/…}" \
    "[ \"\$(guard_sh copilot '$p' \"\$DHINT_SH\")\" = \"\$(guard_py copilot '$p' \"\$DHINT_SH\")\" ]"
done
check "S238(FR1-D2) parity. composed hint on an ABSOLUTE shim path" \
  "[ \"\$(guard_sh '$SHIM' '$REALBIN:/usr/bin:/bin' \"\$DHINT_SH\")\" = \"\$(guard_py '$SHIM' '$REALBIN:/usr/bin:/bin' \"\$DHINT_SH\")\" ]"
out="$(guard_sh "$SHIM" "$REALBIN:/usr/bin:/bin" "$DHINT_SH")"
check "S238(FR1-D2). an ABSOLUTE shim gets the variable AND the restart too" \
  "printf '%s' \"\$out\" | grep -F \"LCARS_COPILOT_BIN=$REALBIN/copilot, then restart the viewscreen.\" >/dev/null"

echo
printf 'lcars worker-guard: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
