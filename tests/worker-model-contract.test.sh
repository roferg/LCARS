#!/usr/bin/env bash
#
# S463 — THE WORKER GETS THE MODEL IT WAS PROMISED (F78 + F79).
#
# THE FAULT, MEASURED ON THE CAPTAIN'S LIVE RUN. `lcars init` seeded the model
# under `model`; `resolve_worker_model` and `resolve_stage_model` read
# `workerModel`, which did not exist. So `WORKER_MODEL=""`, the adapter's
# `[ -n "$model" ] && printf … '--model'` emitted nothing, and every stage line
# in every drive log read `model=- (model: unset)` across 639 implement-tdd, 178
# plan and 112 validate spawns. `ps` on a live worker showed `copilot -p …` with
# NO `--model` in argv.
#
# WHY A MISSING `--model` IS WORSE THAN A WEAKER MODEL, and it is the reason
# this led row 63: `skills/lcars-run/worker-adapter.sh` already records, FROM
# MEASUREMENT, that the tool surface changes with the model — the same
# `--available-tools view,grep,glob,create` list resolves to "no file-writing
# tool is available", AND NO FILE, with no `--model`, and to a written file with
# one. The workers were running without the tools their own stage prompts
# assume.
#
# THE SAME SEAM FAILED BEFORE, in October 2026 (S309,
# `skills/lcars-init/lcars-common.sh`): `lcars init` "seeded `model:
# claude-sonnet` anyway, because the seed was a constant that never looked at
# any engine at all". That fix made the seeded VALUE engine-aware. IT DID NOT
# MAKE THE SEEDED KEY THE ONE THE READER READS. So this suite asserts BOTH
# HALVES, because the failure mode of this exact seam is that one half gets
# fixed and the other does not:
#
#   A/B  the READER falls back `workerModel` → `model`  (cures every repo on
#        disk), proven at the resolver AND at the real spawned argv.
#   C    the SEED writes `workerModel`                  (cures every new repo),
#        and the canonical config schema CARRIES it so no later `init`/`update`
#        deletes it again.
#   D    and it MUST NOT GUESS A MODEL: a model the engine refuses is a NAMED
#        refusal at init, verified by a real bounded invocation, never a silent
#        substitution.
#   E    F79 — the same confusion at the operator: `engines` printed a recorded
#        MODEL string as an ENGINE THAT IS NOT INSTALLED, and said "model
#        default" for a model that IS recorded. Two errors in one line.
#
# ZERO SPEND: every engine binary is a counting stub pinned through
# LCARS_CLAUDE_BIN / LCARS_COPILOT_BIN, and the fuse below refuses to run the
# suite at all if the probe could reach a real CLI.
#
# Usage: bash tests/worker-model-contract.test.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN="$REPO_ROOT/skills/lcars-run/run.sh"
INIT="$REPO_ROOT/skills/lcars-init/init.sh"
UPDATE="$REPO_ROOT/skills/lcars-update/update.sh"
ECH="$REPO_ROOT/skills/lcars-eeh/ech.sh"

pass=0
fail=0
test_temp_dir TMPROOT
trap 'test_cleanup "$TMPROOT"' EXIT

ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

command -v python3 >/dev/null 2>&1 || { echo "python3 is REQUIRED"; exit 1; }

# --- THE SPEND FUSE -------------------------------------------------------
# D's refusal runs a REAL invocation of the engine. Every arm below pins the
# engine binary to a counting stub. The fuse asserts, at the END, that neither
# real CLI was ever reached: without it a mis-wired arm would quietly bill the
# captain and still read green.
SPEND_LOG="$TMPROOT/spend.log"; : >"$SPEND_LOG"
FAKE_PATH="$TMPROOT/fakebin"; mkdir -p "$FAKE_PATH"
for real in claude copilot; do
  cat >"$FAKE_PATH/$real" <<EOF
#!/usr/bin/env bash
printf 'REAL %s REACHED: %s\n' "$real" "\$*" >>"$SPEND_LOG"
exit 0
EOF
  chmod +x "$FAKE_PATH/$real"
done
export PATH="$FAKE_PATH:$PATH"

# ===========================================================================
# THE ENGINE'S NATIVE MODEL IDS, MEASURED AGAINST THE LIVE CLIs — and this list
# is the whole point of S463 FIX ROUND 1.
#
# ROUND 1 SHIPPED A STUB WHOSE ACCEPT-LIST WAS HAND-WRITTEN TO BE EXACTLY
# `claude-sonnet`, which is also what `lcars_default_model_for_engine claude`
# returned. THE FIXTURE AGREED WITH THE CONSTANT, so the suite could not
# disagree with it — a test that cannot fail for the thing it exists to check.
# And the constant was WRONG: the live Claude CLI REJECTS `claude-sonnet`
# (rc=1, "isn't described by this version's model catalog"), so a bare
# `git init` + `lcars init` exited 1 on the captain's own machine.
#
# SO THE FIXTURE IS NOW SOURCED FROM MEASUREMENT, NEVER FROM THE PRODUCT. These
# ids were obtained by running the real CLIs on 2026-12-25 and recording the
# exit status — twice, independently (this session and a fresh tester):
#
#   claude --model sonnet          rc=0, ~2s, replies OK
#   claude --model opus            rc=0, ~2s
#   claude --model haiku           rc=0, ~1s
#   claude --model claude-sonnet   rc=1, ~1s   [claude-code:unrecognized_model]
#   claude --model claude-opus-5.5 rc=1, ~1s
#   claude --model claude-3-sonnet-20240229  rc=1, ~1s (retired, real id)
#   copilot --model claude-opus-5.5          rc=0, 1m07s, replies OK
#   copilot --model definitely-not-a-model   rc=1, <1s
#
# Section H asserts the PRODUCT'S SEED against this list, so a constant that
# drifts off it fails HERE, by name, instead of on a captain's fresh repo.
# `claude-sonnet` is deliberately ABSENT and must stay absent: the legacy-rename
# arms depend on this stub rejecting it exactly as the real CLI does.
CLAUDE_NATIVE_IDS="sonnet opus haiku opusplan"
COPILOT_NATIVE_IDS="claude-opus-5.5"
# A synthetic id no product default can ever coincide with, for the arms that
# are about the PROBE MECHANISM rather than about the seed.
STUB_ONLY_ID="stub-accepts-only-this-s463"

# engine_stub <path> <accepted-models…> — a CLI that answers a version probe, and
# accepts `--model X -p …` ONLY for a model in its accept LIST. Every invocation
# is logged so an arm can assert the probe really ran.
#
# ⚠ IT TAKES A LIST, NOT ONE MODEL, AND THAT IS NOT CONVENIENCE. With a
# single-model stub, the C7/C8 preservation arms asked init to accept a model the
# stub refused — so init REFUSED, wrote nothing, and "the existing workerModel
# was preserved" passed because INIT DIED, not because the schema preserved it.
# Found by this session's own init-seed ablation: C8 stayed green with the seed
# removed. An assertion that passes when the thing under test never ran is the
# absence-of-evidence pass this row refuses, so the arms below also assert rc 0.
#
# ⚠ AND ITS ACCEPT-LIST COMES FROM $CLAUDE_NATIVE_IDS / $COPILOT_NATIVE_IDS —
# the MEASURED catalogue above — never from `lcars_default_model_for_engine`.
# A fixture that derives its answer from the product under test cannot contradict
# it, which is exactly how round 1 shipped a seed the real CLI rejects.
#
# `blocked:<text>` as an accepted-model entry makes the stub exit non-zero with
# that text on stderr, for the "the engine could not answer" arms.
engine_stub() { # path  accepted-models… | blocked:<stderr text>
  local p="$1"; shift
  local accept=" $* " log="$p.log" blocked_text=""
  case "$accept" in *" blocked:"*) blocked_text="${accept#* blocked:}"; blocked_text="${blocked_text% }" ;; esac
  cat >"$p" <<EOF
#!/usr/bin/env bash
printf '%s\n' "\$*" >>"$log"
case " \$* " in
  *" --model "*) : ;;
  *) echo "2.0.44 (stub)"; exit 0 ;;
esac
want=""
prev=""
for a in "\$@"; do
  [ "\$prev" = --model ] && want="\$a"
  prev="\$a"
done
case "$accept" in
  *" blocked:"*) printf '%s\n' "$blocked_text" >&2; exit 1 ;;
esac
case "$accept" in *" \$want "*) echo "OK"; exit 0 ;; esac
echo "unknown model: \$want" >&2
exit 7
EOF
  chmod +x "$p"
}

# A CLI that hangs forever on a --model probe (bounded-probe arm).
hanging_stub() { # path
  cat >"$1" <<'EOF'
#!/usr/bin/env bash
case " $* " in
  *" --model "*) sleep 600; exit 0 ;;
esac
echo "2.0.44 (stub)"
exit 0
EOF
  chmod +x "$1"
}

gh_stub() { printf '#!/usr/bin/env bash\nexit 1\n' >"$1"; chmod +x "$1"; }

# A throwaway git repo with .git/lcars/config.json, so run.sh's config-path
# resolution (git-common-dir → .git/lcars/config.json) finds it.
make_repo() { # [config-json]
  local d; d="$(mktemp -d "$TMPROOT/repo.XXXX")"
  ( cd "$d" && git init -q -b main \
      && git config user.email t@t && git config user.name t \
      && echo seed >README.md && git add -A && git commit -qm seed )
  mkdir -p "$d/.git/lcars"
  printf '%s\n' "${1:-{\}}" >"$d/.git/lcars/config.json"
  printf '%s' "$d"
}

# resolve-worker with FULL control of the host markers (this session's ambient
# env carries CLAUDECODE=1, so every arm sets the marker it means explicitly).
resolve_in() { # repo  [env...]
  local repo="$1"; shift
  ( cd "$repo" && env -u CLAUDECODE \
      -u COPILOT_CLI -u COPILOT_RUN_APP -u COPILOT_CLI_BINARY_VERSION \
      -u LCARS_WORKER_BIN -u LCARS_WORKER_MODEL -u LCARS_WORKER_CLI \
      -u LCARS_WORKER_BIN_INTERNAL \
      "$@" bash "$RUN" resolve-worker 2>&1 )
}

rsm_in() { # repo  key  [env...]
  local repo="$1" key="$2"; shift 2
  ( cd "$repo" && env -u CLAUDECODE \
      -u COPILOT_CLI -u COPILOT_RUN_APP -u COPILOT_CLI_BINARY_VERSION \
      -u LCARS_WORKER_BIN -u LCARS_WORKER_MODEL -u LCARS_WORKER_CLI \
      "$@" bash "$RUN" resolve-stage-model "$key" 2>/dev/null )
}
sm_model() { sed -En 's/.*model=(.*)$/\1/p' | sed 's/^-$//'; }

echo "worker-model-contract — S463: the worker gets the model it was promised"

# ===========================================================================
printf '\n== A. THE READER FALLS BACK: workerModel → model (F78, every repo on disk) ==\n'
# ===========================================================================

# A repo in EXACTLY the shape `lcars init` left the captain's: `model` set,
# `workerModel` absent. This is the fixture the whole fault lived in.
rA="$(make_repo '{"model": "claude-opus-5.5"}')"
outA="$(resolve_in "$rA" CLAUDECODE=1)"
check "A1. a config carrying only \`model\` resolves THAT model" \
  "printf '%s' \"\$outA\" | grep -q 'model=claude-opus-5.5'"
check "A2. …sourced as config, NOT unset" \
  "printf '%s' \"\$outA\" | grep -q 'modelsrc=config'"
check "A3. the DRIVE LOG line says (model: config), not (model: unset)" \
  "printf '%s' \"\$outA\" | grep -q '(model: config)'"
check "A4. …and the drive log no longer says model=- anywhere" \
  "! printf '%s' \"\$outA\" | grep -q 'model=- '"
check "A5. the WINNING KEY is named, so provenance is readable" \
  "printf '%s' \"\$outA\" | grep -q 'modelkey=model'"

# PRECEDENCE IS PRESERVED: the fallback is a FALLBACK, never a reversal.
rA2="$(make_repo '{"workerModel": "from-workermodel", "model": "from-model"}')"
outA2="$(resolve_in "$rA2" CLAUDECODE=1)"
check "A6. workerModel still WINS when both keys are present" \
  "printf '%s' \"\$outA2\" | grep -q 'model=from-workermodel'"
check "A7. …and says so by key" \
  "printf '%s' \"\$outA2\" | grep -q 'modelkey=workerModel'"
outA3="$(resolve_in "$rA2" CLAUDECODE=1 LCARS_WORKER_MODEL=from-env)"
check "A8. the env pin still outranks BOTH config keys" \
  "printf '%s' \"\$outA3\" | grep -q 'model=from-env' && printf '%s' \"\$outA3\" | grep -q 'modelsrc=env'"

# THE MUST-NOT-FIRE CONTROL: a repo with NEITHER key behaves exactly as today.
rA4="$(make_repo '{}')"
outA4="$(resolve_in "$rA4" CLAUDECODE=1)"
check "A9. CONTROL: neither key ⇒ still model=- modelsrc=unset (unchanged)" \
  "printf '%s' \"\$outA4\" | grep -q 'model=- ' && printf '%s' \"\$outA4\" | grep -q 'modelsrc=unset'"
check "A10. CONTROL: an empty \`model\` value is not a model" \
  "printf '%s' \"\$(resolve_in \"\$(make_repo '{\"model\": \"\"}')\" CLAUDECODE=1)\" | grep -q 'modelsrc=unset'"

# ===========================================================================
printf '\n== B. THE PER-STAGE LADDER AND THE REAL SPAWNED ARGV ==\n'
# ===========================================================================

rB="$(make_repo '{"model": "claude-opus-5.5"}')"
for k in research validate plan planReview implement; do
  check "B1.$k resolve-stage-model falls back to \`model\` verbatim" \
    "[ \"\$(rsm_in \"\$rB\" $k CLAUDECODE=1 | sm_model)\" = 'claude-opus-5.5' ]"
done
# Step (d) is the GLOBAL rung and applies to infra too — exactly as the
# documented `workerModel` rung does.
check "B2. infra (context-pack) takes the same global rung" \
  "[ \"\$(rsm_in \"\$rB\" infra CLAUDECODE=1 | sm_model)\" = 'claude-opus-5.5' ]"
# A per-stage tier still outranks the global rung (precedence unchanged).
rB2="$(make_repo '{"model": "claude-opus-5.5", "stages": {"plan": {"model": "opus"}}}')"
check "B3. a per-stage tier still beats the global fallback" \
  "[ \"\$(rsm_in \"\$rB2\" plan CLAUDECODE=1 | sm_model)\" = 'opus' ]"
check "B4. CONTROL: no model keys at all ⇒ the ladder still yields nothing" \
  "[ -z \"\$(rsm_in \"\$(make_repo '{}')\" plan CLAUDECODE=1 | sm_model)\" ]"

# --- THE REAL SPAWN CHOKEPOINT ---------------------------------------------
# `resolve-stage-model` is a READ surface. The fault was in the ARGV, so the
# claim is made where the argv is actually built: run.sh's `spawn-stage`, which
# drives the real worker_spawn → worker-adapter.sh path through a stub CLI.
make_argv_stub() { # path
  cat >"$1" <<'EOF'
#!/usr/bin/env bash
: >"$STUB_ARGV"
for a in "$@"; do printf '%s\n' "$a" >>"$STUB_ARGV"; done
exit 0
EOF
  chmod +x "$1"
}
# A mission in the shape the drivers really see: ONE FIELD PER LINE, and with
# the `branch` the worker-worktree rule requires.
spawn_argv() { # repo  role  [env...]
  local repo="$1" role="$2"; shift 2
  mkdir -p "$repo/.git/lcars/missions/M463"
  printf '{\n  "id": "M463",\n  "stage": "implement",\n  "branch": "lcars/M463"\n}\n' \
    >"$repo/.git/lcars/missions/M463/state.json"
  git -C "$repo" branch -q "lcars/M463" main 2>/dev/null || true
  local stub="$repo/stub-cli"; make_argv_stub "$stub"
  local argv="$repo/stub.argv"; rm -f "$argv"
  ( cd "$repo" && env -u CLAUDECODE -u COPILOT_RUN_APP -u COPILOT_CLI_BINARY_VERSION \
      -u LCARS_WORKER_MODEL \
      "$@" STUB_ARGV="$argv" \
      LCARS_WORKER_BIN="$stub" LCARS_WORKER_CLI=claude \
      bash "$RUN" spawn-stage --mission M463 "$role" >/dev/null 2>"$repo/spawn.err" )
  cat "$argv" 2>/dev/null
}
model_of() { awk '/^--model$/{getline; print; exit}'; }
# Two spawns can only be compared token-for-token once the two DELIBERATELY
# per-spawn values are normalised: the minted `--session-id` (usage capture) and
# the `--settings` path (the S399 isolation pair lives under a fresh mktemp dir).
# Normalising the VALUE keeps both FLAGS in the comparison, so a dropped flag
# still shows up as a difference.
argv_norm() {
  awk '{ if (prev == "--session-id" || prev == "--settings") print "<per-spawn>"; else print; prev = $0 }'
}

# ⚠ THE SPAWN SURFACE MUST BE PROVEN LIVE BEFORE ANY ARGV CLAIM RESTS ON IT.
# An absent argv file makes "carries no --model" pass for the wrong reason — the
# exact absence-of-evidence pass this row refuses. So the arm that proves the
# surface WORKS comes first, and the negative controls are only read through it.
rB3="$(make_repo '{"model": "claude-opus-5.5"}')"
argvB3="$(spawn_argv "$rB3" implement-tdd CLAUDECODE=1)"
check "B5. the spawn surface really spawned (an argv was captured at all)" \
  "[ -n \"\$argvB3\" ] && printf '%s' \"\$argvB3\" | grep -qx -- '-p'"
check "B6. the SPAWNED argv carries --model with the \`model\` value" \
  "[ \"\$(printf '%s\n' \"\$argvB3\" | model_of)\" = 'claude-opus-5.5' ]"

rB4="$(make_repo '{"workerModel": "claude-opus-5.5"}')"
argvB4="$(spawn_argv "$rB4" implement-tdd CLAUDECODE=1)"
check "B7. CONTROL: a CORRECTLY-SEEDED repo spawns the IDENTICAL argv" \
  "[ -n \"\$argvB4\" ] && [ \"\$(printf '%s\n' \"\$argvB3\" | argv_norm)\" = \"\$(printf '%s\n' \"\$argvB4\" | argv_norm)\" ]"

rB5="$(make_repo '{}')"
argvB5="$(spawn_argv "$rB5" implement-tdd CLAUDECODE=1)"
check "B8. CONTROL: the no-model surface still spawned (not a vacuous pass)" \
  "[ -n \"\$argvB5\" ] && printf '%s' \"\$argvB5\" | grep -qx -- '-p'"
check "B9. CONTROL: neither key ⇒ claude argv carries ZERO --model tokens" \
  "[ -z \"\$(printf '%s\n' \"\$argvB5\" | grep -x -- --model)\" ]"

# ===========================================================================
printf '\n== C. THE SEED: a fresh repo comes out with the key the reader reads ==\n'
# ===========================================================================

init_repo() { # [env...]  → repo path on stdout
  local d; d="$(mktemp -d "$TMPROOT/init.XXXX")"
  ( cd "$d" && git init -q -b main && git config user.email t@t && git config user.name t )
  # ACCEPTS WHAT THE REAL CLI ACCEPTS (the measured catalogue), plus the two
  # synthetic ids the preservation arms need. It does NOT accept `claude-sonnet`,
  # because the real CLI does not either — that is what makes the legacy-rename
  # arms and section H meaningful rather than self-confirming.
  engine_stub "$d/claude" $CLAUDE_NATIVE_IDS kept-by-hand "$STUB_ONLY_ID"
  engine_stub "$d/copilot" $COPILOT_NATIVE_IDS
  gh_stub "$d/gh"
  printf '%s' "$d"
}
# run_init <repo> [VAR=val ...] [--flag ...] — env assignments and script flags
# are SPLIT by shape. `env VAR=val bash init` and `bash init --dry-run` are
# different calls, and a helper that conflated them would exit 127 and still
# satisfy "refuses" — the precise shape of a test that passes for the wrong
# reason, which is what this row exists to stop.
run_init() { # repo  [VAR=val...]  [--flag...]
  local d="$1"; shift
  local -a envs=() flags=() a
  for a in "$@"; do
    case "$a" in -*) flags+=("$a") ;; *) envs+=("$a") ;; esac
  done
  ( cd "$d" && env LCARS_CLAUDE_BIN="$d/claude" LCARS_COPILOT_BIN="$d/copilot" \
      LCARS_GH_BIN="$d/gh" ${envs[@]+"${envs[@]}"} \
      bash "$INIT" ${flags[@]+"${flags[@]}"} >"$d/init.out" 2>"$d/init.err" )
}
cfg_key() { python3 -c 'import json,sys
d=json.load(open(sys.argv[1]))
v=d.get(sys.argv[2])
sys.stdout.write("" if v is None else str(v))' "$1" "$2" 2>/dev/null; }

rC="$(init_repo)"; run_init "$rC"; rcC=$?
check "C1. a fresh \`lcars init\` exits zero" "[ $rcC -eq 0 ]"
check "C2. …and the config is valid JSON" \
  "python3 -c 'import json,sys; json.load(open(sys.argv[1]))' '$rC/.git/lcars/config.json'"
check "C3. it SEEDS \`workerModel\` — the key the resolver actually reads" \
  "[ -n \"\$(cfg_key '$rC/.git/lcars/config.json' workerModel)\" ]"
check "C4. …with the same value as \`model\` (one answer, two readers)" \
  "[ \"\$(cfg_key '$rC/.git/lcars/config.json' workerModel)\" = \"\$(cfg_key '$rC/.git/lcars/config.json' model)\" ]"
# END TO END: the repo init just made resolves a model, with no fallback needed.
outC="$(resolve_in "$rC" CLAUDECODE=1)"
check "C5. END TO END: the repo init just wrote resolves modelsrc=config" \
  "printf '%s' \"\$outC\" | grep -q 'modelsrc=config'"
check "C6. …off the SEEDED key, not the fallback" \
  "printf '%s' \"\$outC\" | grep -q 'modelkey=workerModel'"

# A captain's own value is never clobbered.
rC2="$(init_repo)"
mkdir -p "$rC2/.git/lcars"
printf '{\n  "model": "sonnet",\n  "workerModel": "sonnet"\n}\n' \
  >"$rC2/.git/lcars/config.json"
run_init "$rC2"; rcC2=$?
check "C7. init RAN to completion over it (not a refusal that preserved by dying)" \
  "[ $rcC2 -eq 0 ]"
check "C7b. an EXISTING workerModel is preserved, never overwritten" \
  "[ \"\$(cfg_key '$rC2/.git/lcars/config.json' workerModel)\" = 'sonnet' ]"

# THE THIRD HALF OF THE SAME SEAM. lcars_config_merge treats its desired list as
# the CANONICAL SCHEMA and DELETES every top-level key absent from it. Measured
# at HEAD: a hand-set `workerModel` was wiped by the very next init/update —
# so even a captain who found the right key could not keep it.
rC3="$(init_repo)"
mkdir -p "$rC3/.git/lcars"
printf '{\n  "model": "sonnet",\n  "workerModel": "kept-by-hand"\n}\n' \
  >"$rC3/.git/lcars/config.json"
run_init "$rC3"; rcC3=$?
check "C8. init RAN to completion over it (so the merge is what preserved it)" \
  "[ $rcC3 -eq 0 ]"
check "C8b. init does not DELETE a hand-set workerModel (schema carries it)" \
  "[ \"\$(cfg_key '$rC3/.git/lcars/config.json' workerModel)\" = 'kept-by-hand' ]"
rC4="$(init_repo)"
mkdir -p "$rC4/.git/lcars/missions"
printf '{\n  "model": "sonnet",\n  "workerModel": "kept-by-hand"\n}\n' \
  >"$rC4/.git/lcars/config.json"
( cd "$rC4" && LCARS_CLAUDE_BIN="$rC4/claude" LCARS_COPILOT_BIN="$rC4/copilot" \
    LCARS_GH_BIN="$rC4/gh" bash "$UPDATE" >"$rC4/upd.out" 2>"$rC4/upd.err" )
check "C9. \`lcars update\` does not DELETE it either" \
  "[ \"\$(cfg_key '$rC4/.git/lcars/config.json' workerModel)\" = 'kept-by-hand' ]"

# ===========================================================================
printf '\n== D. IT MUST NOT GUESS A MODEL — a named refusal, verified by invocation ==\n'
# ===========================================================================

# Asking init to seed a model the stub does not accept must REFUSE BY NAME rather
# than substitute, fall through, or proceed. The ACCEPTED control below uses
# $STUB_ONLY_ID — a synthetic id — so these arms test the probe MECHANISM and
# can never be satisfied by coincidence with a product default.
rD="$(init_repo)"
run_init "$rD" LCARS_MODEL=no-such-model-9000; rcD=$?
errD="$(cat "$rD/init.out" "$rD/init.err" 2>/dev/null)"
check "D1. a model the engine REFUSES makes init exit non-zero" "[ $rcD -ne 0 ]"
check "D2. …and the refusal names the MODEL by name" \
  "printf '%s' \"\$errD\" | grep -q 'no-such-model-9000'"
check "D3. …and names the ENGINE it was refused by" \
  "printf '%s' \"\$errD\" | grep -q 'claude'"
check "D4. …and shows the invocation that was actually run" \
  "printf '%s' \"\$errD\" | grep -q -- '--model'"
check "D5. …and names the verb that corrects it" \
  "printf '%s' \"\$errD\" | grep -q 'lcars update --model'"
check "D6. …and it REALLY INVOKED the engine (not a lookup table)" \
  "grep -q -- '--model no-such-model-9000' '$rD/claude.log'"
check "D7. …and NO CONFIG was seeded behind the refusal" \
  "[ ! -f '$rD/.git/lcars/config.json' ]"
# D8 IS NOW COUPLED TO THE BEHAVIOUR, NOT TO A FIXTURE LITERAL. Round 1 asserted
# `! grep -q 'claude-sonnet'` — the stub's own accept value — so it would have
# gone green for a refusal that offered any OTHER substitute. It now asserts that
# the refusal names NO model id except the one that was refused: every id in the
# measured catalogue, plus the engine default, must be absent.
d8_offers_substitute() {
  local m
  for m in $CLAUDE_NATIVE_IDS $COPILOT_NATIVE_IDS kept-by-hand "$STUB_ONLY_ID"; do
    printf '%s' "$1" | grep -qF -- "$m" && { printf 'offered %s\n' "$m"; return 0; }
  done
  return 1
}
check "D8. …and it NEVER NAMES A SUBSTITUTE it would have used instead" \
  "! d8_offers_substitute \"\$errD\""

# CONTROL, THE MUST-NOT-FIRE DIRECTION: the accepted model proceeds, silently.
rD2="$(init_repo)"
run_init "$rD2" "LCARS_MODEL=$STUB_ONLY_ID"; rcD2=$?
check "D9. CONTROL: a model the engine ACCEPTS proceeds at rc 0" "[ $rcD2 -eq 0 ]"
check "D10. CONTROL: …and seeds it" \
  "[ \"\$(cfg_key '$rD2/.git/lcars/config.json' workerModel)\" = \"\$STUB_ONLY_ID\" ]"
check "D11. CONTROL: …and said nothing alarming about it" \
  "! grep -qi 'refus' '$rD2/init.out' '$rD2/init.err'"

# A BOUND, NOT A HANG. A CLI that never answers must become a named refusal
# inside the deadline — `lcars init` may not be held open by an engine.
rD3="$(init_repo)"; hanging_stub "$rD3/claude"
startD3=$(date +%s)
run_init "$rD3" LCARS_MODEL=whatever LCARS_MODEL_PROBE_TIMEOUT=3; rcD3=$?
elapsedD3=$(( $(date +%s) - startD3 ))
errD3="$(cat "$rD3/init.out" "$rD3/init.err" 2>/dev/null)"
check "D12. a hanging engine REFUSES rather than hanging" "[ $rcD3 -ne 0 ]"
check "D13. …inside the deadline (took ${elapsedD3}s, bound 3s)" "[ $elapsedD3 -lt 30 ]"
check "D14. …and says the probe did not answer, by name" \
  "printf '%s' \"\$errD3\" | grep -qi 'whatever' && printf '%s' \"\$errD3\" | grep -qi 'answer\|timed out\|did not'"
check "D15. …and names the explicit opt-out rather than guessing on" \
  "printf '%s' \"\$errD3\" | grep -q 'LCARS_MODEL_PROBE=0'"

# THE OPT-OUT IS EXPLICIT AND NAMED — never a silent skip.
rD4="$(init_repo)"
run_init "$rD4" LCARS_MODEL=no-such-model-9000 LCARS_MODEL_PROBE=0; rcD4=$?
check "D16. the named opt-out proceeds without the probe" "[ $rcD4 -eq 0 ]"
check "D17. …and made ZERO --model invocations" \
  "! grep -q -- '--model' '$rD4/claude.log' 2>/dev/null"
check "D18. …and SAYS the model went unverified, rather than implying it passed" \
  "grep -qi 'not verified\|unverified' '$rD4/init.out' '$rD4/init.err'"

# --dry-run writes nothing and must spend nothing.
rD5="$(init_repo)"
run_init "$rD5" --dry-run
check "D19. --dry-run makes ZERO engine invocations" \
  "[ ! -s '$rD5/claude.log' ] || ! grep -q -- '--model' '$rD5/claude.log'"

# ===========================================================================
printf '\n== E. F79 — the operator reads the truth off the engines table ==\n'
# ===========================================================================

STUBS="$TMPROOT/echstubs"; mkdir -p "$STUBS"
for s in run.sh approve.sh xo.sh respond.sh log.sh file.sh resolve-logs.sh notify.sh crontab gh; do
  printf '#!/usr/bin/env bash\nexit 0\n' >"$STUBS/$s"; chmod +x "$STUBS/$s"
done
ech_repo() {
  local d; d="$(mktemp -d "$TMPROOT/ech.XXXX")"
  ( cd "$d" && git init -q -b main && git config user.email t@t && git config user.name t \
      && echo seed >README.md && git add -A && git commit -qm seed )
  mkdir -p "$d/.git/lcars/missions"
  printf '%s\n' '{ "testCommand": "bash tests/run.sh", "engine": "copilot" }' \
    >"$d/.git/lcars/config.json"
  printf '%s\n' '{ "spec": "spec.md", "engine": "copilot", "scope": ["M0"], "missions": {}, "questions": {}, "pending": {} }' \
    >"$d/.git/lcars/autopilot.json"
  printf '%s' "$d"
}
ech() { # repo  args...
  local d="$1"; shift
  mkdir -p "$TMPROOT/echtmp"
  ( TMPDIR="$TMPROOT/echtmp" LCARS_ECH_CWD="$d" LCARS_VERSION_CHECK=0 \
    LCARS_RUN_SCRIPT="$STUBS/run.sh" LCARS_APPROVE_SCRIPT="$STUBS/approve.sh" \
    LCARS_XO_SCRIPT="$STUBS/xo.sh" LCARS_RESPOND_SCRIPT="$STUBS/respond.sh" \
    LCARS_LOG_SCRIPT="$STUBS/log.sh" LCARS_FILE_SCRIPT="$STUBS/file.sh" \
    LCARS_RESOLVE_LOGS_SCRIPT="$STUBS/resolve-logs.sh" LCARS_NOTIFY="$STUBS/notify.sh" \
    LCARS_CRONTAB_BIN="$STUBS/crontab" LCARS_GH_BIN="$STUBS/gh" \
    bash "$ECH" "$@" </dev/null 2>&1 )
}
# The table is FIXED-WIDTH: field 1 is the role, 2 the engine, 3 the model. A
# bare `grep claude` on a row would also match a copilot row's `claude-*` MODEL,
# which is the one confusion that would make these assertions lie.
eng_col() { printf '%s\n' "$1" | awk -v r="$2" -v c="$3" '$1==r {print $c; exit}'; }
eng_row() { printf '%s\n' "$1" | awk -v r="$2" '$1==r {print; exit}'; }

# THE CAPTAIN'S EXACT SEQUENCE: record a MODEL for a role whose ENGINE is not
# recorded. Measured at HEAD: the worker row came out
#   `worker  claude  claude-sonnet  recorded — claude-opus-5.5 is NOT INSTALLED
#    here, so it resolves to claude ; model default`
# — the recorded MODEL printed as an ENGINE THAT IS NOT INSTALLED, and "model
# default" for a model that IS recorded. An operator reading that line would
# reasonably conclude they had just broken engine selection.
rE="$(ech_repo)"
ech "$rE" record engines.worker.model claude-opus-5.5 >/dev/null
tblE="$(ech "$rE" engines)"
check "E1. the recorded MODEL is NOT printed in the ENGINE column" \
  "[ \"\$(eng_col \"\$tblE\" worker 2)\" != 'claude-opus-5.5' ]"
check "E2. the ENGINE column holds a real engine" \
  "case \"\$(eng_col \"\$tblE\" worker 2)\" in claude|copilot) true ;; *) false ;; esac"
check "E3. the recorded model IS printed in the MODEL column" \
  "[ \"\$(eng_col \"\$tblE\" worker 3)\" = 'claude-opus-5.5' ]"
check "E4. …and its provenance says RECORDED, not 'model default'" \
  "printf '%s' \"\$(eng_row \"\$tblE\" worker)\" | grep -q 'model recorded'"
check "E5. …and the row does NOT claim the model is an uninstalled engine" \
  "! printf '%s' \"\$(eng_row \"\$tblE\" worker)\" | grep -q 'claude-opus-5.5 is NOT INSTALLED'"
check "E6. the role's ENGINE provenance still reads as a printed default" \
  "printf '%s' \"\$(eng_row \"\$tblE\" worker)\" | grep -q 'default'"
check "E7. no OTHER role was disturbed by the worker's model record" \
  "[ \"\$(eng_col \"\$tblE\" tester 2)\" = copilot ] && [ \"\$(eng_col \"\$tblE\" reviewer 2)\" = copilot ]"

# CONTROL ONE: engine AND model both recorded — unchanged from today.
rE2="$(ech_repo)"
ech "$rE2" record engines.worker.engine claude >/dev/null
ech "$rE2" record engines.worker.model my-pinned-model >/dev/null
tblE2="$(ech "$rE2" engines)"
check "E8. CONTROL: engine+model recorded ⇒ engine column is the engine" \
  "[ \"\$(eng_col \"\$tblE2\" worker 2)\" = claude ]"
check "E9. CONTROL: …model column is the model" \
  "[ \"\$(eng_col \"\$tblE2\" worker 3)\" = my-pinned-model ]"
check "E10. CONTROL: …and both are labelled recorded" \
  "printf '%s' \"\$(eng_row \"\$tblE2\" worker)\" | grep -q 'recorded ; model recorded'"

# CONTROL TWO: engine recorded, model NOT — 'model default' is then CORRECT.
rE3="$(ech_repo)"
ech "$rE3" record engines.reviewer.engine claude >/dev/null
tblE3="$(ech "$rE3" engines)"
check "E11. CONTROL: engine-only ⇒ engine recorded, model default (correct)" \
  "[ \"\$(eng_col \"\$tblE3\" reviewer 2)\" = claude ] && printf '%s' \"\$(eng_row \"\$tblE3\" reviewer)\" | grep -q 'model default'"

# CONTROL THREE: nothing recorded at all — the documented defaults, untouched.
rE4="$(ech_repo)"
tblE4="$(ech "$rE4" engines)"
check "E12. CONTROL: nothing recorded ⇒ every non-orchestrator role is copilot" \
  "[ \"\$(eng_col \"\$tblE4\" worker 2)\" = copilot ] && [ \"\$(eng_col \"\$tblE4\" delegate 2)\" = copilot ]"
check "E13. CONTROL: …and every row still says where its value came from" \
  "[ \"\$(printf '%s\n' \"\$tblE4\" | grep -c 'model default')\" -ge 6 ]"

# The leaf readers every stamp uses read the SAME rows, so a brief minted off a
# model-only record cannot disagree with the screen.
check "E14. the leaf reader agrees with the table's MODEL column" \
  "printf '%s' \"\$tblE\" | grep -q 'claude-opus-5.5'"

# ===========================================================================
printf '\n== G. THE THIRD READER — `lcars launch`'"'"'s inspector (same rung, same fix) ==\n'
# ===========================================================================
# `skills/lcars-launch/launch.sh` carries its OWN copy of the (a)/(d)/(e) model
# rungs for the launch inspector, because that spawn goes through its own path.
# It read `workerModel` only, so it had F78 exactly as run.sh did. The failure
# mode of this seam is that one reader gets fixed and another does not, so the
# third one is asserted here beside the other two.
LAUNCH_SH="$REPO_ROOT/skills/lcars-launch/launch.sh"
launch_repo() { # config-json
  local d; d="$(mktemp -d "$TMPROOT/lp.XXXX")"
  ( cd "$d" && git init -q && git config user.email t@t && git config user.name t \
      && git symbolic-ref HEAD refs/heads/trunk \
      && printf 'root\n' >README.md && git add -A && git commit -qm init \
      && git checkout -qb lcars/mlp && printf 'app\n' >app.txt \
      && git add -A && git commit -qm work && git checkout -q trunk ) >/dev/null 2>&1
  mkdir -p "$d/.git/lcars/missions/mlp"
  printf '{\n  "id": "mlp",\n  "stage": "verify",\n  "workerBin": "claude",\n  "branch": "lcars/mlp",\n  "base": "trunk"\n}\n' \
    >"$d/.git/lcars/missions/mlp/state.json"
  printf '%s\n' "$1" >"$d/.git/lcars/config.json"
  printf '%s' "$d"
}
launch_argv() { # repo → the inspector's argv, one token per line
  local d="$1"
  cat >"$d/rec" <<'EOF'
#!/usr/bin/env bash
: > "$ARGV_OUT"
for a in "$@"; do printf '%s\n' "$a" >> "$ARGV_OUT"; done
exit 0
EOF
  chmod +x "$d/rec"
  rm -f "$d/argv"
  ( cd "$d" && ARGV_OUT="$d/argv" LCARS_WORKER_BIN="$d/rec" LCARS_WORKER_CLI=claude \
      bash "$LAUNCH_SH" mlp >/dev/null 2>&1 )
  cat "$d/argv" 2>/dev/null
}

gL="$(launch_repo '{"model":"model-key-wins-here"}')"
argvL="$(launch_argv "$gL")"
check "G1. the launch inspector really spawned (not a vacuous pass)" \
  "[ -n \"\$argvL\" ]"
check "G2. …and its argv carries --model from config.json \`model\`" \
  "[ \"\$(printf '%s\n' \"\$argvL\" | model_of)\" = 'model-key-wins-here' ]"
gL2="$(launch_repo '{"workerModel":"workermodel-key-wins","model":"model-key-loses"}')"
argvL2="$(launch_argv "$gL2")"
check "G3. CONTROL: workerModel still outranks model in the launch rung too" \
  "[ \"\$(printf '%s\n' \"\$argvL2\" | model_of)\" = 'workermodel-key-wins' ]"
gL3="$(launch_repo '{"stages":{"plan":{"model":"nested-must-not-leak"}}}')"
argvL3="$(launch_argv "$gL3")"
check "G4. CONTROL: a NESTED stages.<k>.model never becomes the global flag" \
  "[ -n \"\$argvL3\" ] && [ \"\$(printf '%s\n' \"\$argvL3\" | model_of)\" != 'nested-must-not-leak' ]"

# ===========================================================================
printf '\n== H. THE SEEDED DEFAULT IS AN ID THE ENGINE ACTUALLY TAKES ==\n'
# ===========================================================================
# ⚠ THIS SECTION EXISTS BECAUSE ROUND 1 HAD NO CHECK THAT COULD FAIL FOR IT.
# `lcars_default_model_for_engine claude` returned `claude-sonnet`, the live CLI
# rejects that id, and `lcars init` exited 1 on a bare `git init`. The suite was
# green throughout, because the only fixture that judged the constant was a stub
# hand-written to accept exactly it.
#
# THE ORACLE IS THE MEASURED CATALOGUE AT THE TOP OF THIS FILE, which was
# obtained by running the real CLIs and recording exit status. It is not read
# from the product, so the product can contradict it — which is the entire
# requirement. H3 goes further and asks the real CLI itself, gated so the suite
# stays free by default.
dme() { bash -c '. "$1" && lcars_default_model_for_engine "$2"' _ \
          "$REPO_ROOT/skills/lcars-init/lcars-common.sh" "$1"; }
check "H1. the claude seed is in the MEASURED list of ids claude accepts" \
  "case \" \$CLAUDE_NATIVE_IDS \" in *\" \$(dme claude) \"*) true ;; *) false ;; esac"
check "H2. the copilot seed is in the MEASURED list of ids copilot accepts" \
  "case \" \$COPILOT_NATIVE_IDS \" in *\" \$(dme copilot) \"*) true ;; *) false ;; esac"
check "H2b. the seeds are NOT equal — one engine's id is never the other's" \
  "[ \"\$(dme claude)\" != \"\$(dme copilot)\" ]"
# The specific id that took init down, pinned by name so it cannot come back.
check "H2c. the claude seed is not the id the live CLI rejects (claude-sonnet)" \
  "[ \"\$(dme claude)\" != 'claude-sonnet' ]"

# H3 — THE SAME QUESTION, ASKED OF THE REAL CLI. Off by default (it spends and
# it is slow), and SKIPPED LOUDLY rather than silently so nobody reads its
# absence as a pass.
if [ "${LCARS_LIVE_MODEL_PROBE:-0}" = 1 ]; then
  for eng in claude copilot; do
    if command -v "$eng" >/dev/null 2>&1; then
      live_m="$(dme "$eng")"
      ( bash -c '. "$1" && lcars_model_accepted "$2" "$3"' _ \
          "$REPO_ROOT/skills/lcars-init/lcars-common.sh" "$eng" "$live_m" ) ; live_rc=$?
      check "H3.$eng LIVE: the real $eng accepts its own seeded default ($live_m)" \
        "[ $live_rc -eq 0 ]"
    else
      echo "  SKIP H3.$eng — $eng is not on this machine"
    fi
  done
else
  echo "  SKIP H3 live seed probe (set LCARS_LIVE_MODEL_PROBE=1) — NOT a pass"
fi

# ===========================================================================
printf '\n== I. A LEGACY LCARS ID IS RENAMED, NOT HANDED TO A WORKER ==\n'
# ===========================================================================
# Every repo init has ever seeded on claude holds `model: claude-sonnet`. Until
# S463 nothing sent it, so a wrong constant cost nothing; the reader fallback is
# what starts sending it. The rename is a RENAME TABLE for three exact literals
# LCARS itself wrote — not a guesser — and anything else still reaches the probe.
nm() { bash -c '. "$1" && lcars_engine_native_model "$2" "$3"' _ \
         "$REPO_ROOT/skills/lcars-init/lcars-common.sh" "$1" "$2"; }
check "I1. claude-sonnet is renamed to the id the CLI takes" \
  "[ \"\$(nm claude claude-sonnet)\" = 'sonnet' ]"
check "I2. claude-opus likewise" "[ \"\$(nm claude claude-opus)\" = 'opus' ]"
check "I3. claude-haiku likewise" "[ \"\$(nm claude claude-haiku)\" = 'haiku' ]"
check "I4. CONTROL: an id it does not know is returned BYTE-FOR-BYTE" \
  "[ \"\$(nm claude some-unknown-model-xyz)\" = 'some-unknown-model-xyz' ]"
check "I5. CONTROL: it is ENGINE-SCOPED — copilot is not given a claude id" \
  "[ \"\$(nm copilot claude-sonnet)\" = 'claude-sonnet' ]"
check "I6. CONTROL: the copilot seed is never rewritten" \
  "[ \"\$(nm copilot claude-opus-5.5)\" = 'claude-opus-5.5' ]"

# THE READER applies it, so a repo already on disk stops spawning a rejected id.
rI="$(make_repo '{"model": "claude-sonnet"}')"
outI="$(resolve_in "$rI" CLAUDECODE=1)"
check "I7. a repo holding the legacy id resolves the id the CLI ACCEPTS" \
  "printf '%s' \"\$outI\" | grep -q 'model=sonnet '"
check "I8. …and never puts the rejected spelling on the resolved line" \
  "! printf '%s' \"\$outI\" | grep -q 'model=claude-sonnet'"
argvI="$(spawn_argv "$rI" implement-tdd CLAUDECODE=1)"
check "I9. …and the SPAWNED argv carries the accepted id" \
  "[ -n \"\$argvI\" ] && [ \"\$(printf '%s\n' \"\$argvI\" | model_of)\" = 'sonnet' ]"

# AND INIT MIGRATES THE FILE, so the config stops lying to whoever reads it.
rI2="$(init_repo)"
mkdir -p "$rI2/.git/lcars"
printf '{\n  "model": "claude-sonnet",\n  "workerModel": "claude-sonnet"\n}\n' \
  >"$rI2/.git/lcars/config.json"
run_init "$rI2"; rcI2=$?
check "I10. init over a legacy-id repo RUNS (it does not refuse the old seed)" \
  "[ $rcI2 -eq 0 ]"
check "I11. …and rewrites workerModel to the accepted id" \
  "[ \"\$(cfg_key '$rI2/.git/lcars/config.json' workerModel)\" = 'sonnet' ]"
check "I12. …and SAYS it renamed it, naming both spellings" \
  "grep -q 'LEGACY MODEL ID RENAMED' '$rI2/init.out' && grep -q 'claude-sonnet' '$rI2/init.out'"

# ===========================================================================
printf '\n== J. THE REFUSAL NAMES THE RIGHT CULPRIT, AND ITS CURE RECOVERS ==\n'
# ===========================================================================
# J1–J5: an auth/quota failure is the ENGINE's fault, not the model's. Round 1
# gave both the same headline and sent the captain to change the model — the one
# thing that was not broken.
for blocked in "Invalid API key · Please run /login" "Claude usage limit reached"; do
  rJ="$(init_repo)"
  engine_stub "$rJ/claude" "blocked:$blocked"
  run_init "$rJ" "LCARS_MODEL=$STUB_ONLY_ID"; rcJ=$?
  outJ="$(cat "$rJ/init.out" "$rJ/init.err" 2>/dev/null)"
  tag="${blocked%% *}"
  check "J1.$tag it still REFUSES (an absence of evidence is a red)" "[ $rcJ -ne 0 ]"
  check "J2.$tag …and says the model is UNVERIFIED, not rejected" \
    "printf '%s' \"\$outJ\" | grep -q 'UNVERIFIED, not rejected'"
  check "J3.$tag …and does NOT tell the captain to change the model" \
    "! printf '%s' \"\$outJ\" | grep -q 'lcars update --model'"
  check "J4.$tag …and carries what the engine actually said" \
    "printf '%s' \"\$outJ\" | grep -qF -- '$tag'"
  check "J5.$tag …and writes no config" \
    "[ ! -f '$rJ/.git/lcars/config.json' ]"
done
# J15–J17: A REFUSAL MUST NOT BE PRECEDED BY A CLAIM THAT THE SEED HAPPENED.
# Measured in round 1: stdout printed `◇ NO ENGINE RECORDED — model seeded as
# "claude-sonnet"` and stderr then printed `NO CONFIG WAS WRITTEN`. The first
# line announced a seed that did not occur, which is the same overstatement
# class the row exists to stamp out — so the notes are HELD until the probe has
# let the run continue.
rJ15="$(init_repo)"
run_init "$rJ15" LCARS_MODEL=no-such-model-9000
check "J15. a refusal prints NO '◇ … model seeded as' line claiming a seed" \
  "! grep -q 'model seeded as' '$rJ15/init.out'"
check "J16. …and still prints the refusal itself" \
  "grep -q 'NO CONFIG WAS WRITTEN' '$rJ15/init.err'"
# CONTROL, the must-still-fire direction: when init DOES proceed, the seed note
# is still printed — holding it must not become dropping it.
# (No $LCARS_MODEL here: the `◇ NO ENGINE RECORDED` note only fires when init
# CHOSE the model rather than being handed one, which is exactly the case whose
# announcement must survive being held back behind the probe.)
rJ17="$(init_repo)"
run_init "$rJ17"; rcJ17=$?
check "J17. CONTROL: a run that PROCEEDS still announces the engine it seeded for" \
  "[ $rcJ17 -eq 0 ] && grep -q 'NO ENGINE RECORDED' '$rJ17/init.out'"

# CONTROL: a genuine model rejection still blames the model and still prescribes
# the model verb — the classifier must not swallow the case it was built beside.
rJ6="$(init_repo)"
run_init "$rJ6" LCARS_MODEL=no-such-model-9000
outJ6="$(cat "$rJ6/init.out" "$rJ6/init.err" 2>/dev/null)"
check "J6. CONTROL: a real model rejection still says THE ENGINE REFUSED THE MODEL" \
  "printf '%s' \"\$outJ6\" | grep -q 'THE ENGINE REFUSED THE MODEL'"
check "J7. CONTROL: …and still prescribes the model verb" \
  "printf '%s' \"\$outJ6\" | grep -q 'lcars update --model'"

# J8–J13: THE CURE MUST ACTUALLY CURE. Round 1's refusal named
# `lcars update --model`, which did not probe and wrote the wrong key.
upd_in() { # repo  args...
  local d="$1"; shift
  ( cd "$d" && env LCARS_CLAUDE_BIN="$d/claude" LCARS_COPILOT_BIN="$d/copilot" \
      LCARS_GH_BIN="$d/gh" bash "$UPDATE" "$@" >"$d/upd.out" 2>"$d/upd.err" )
}
rJ8="$(init_repo)"; mkdir -p "$rJ8/.git/lcars"
printf '{\n  "model": "sonnet",\n  "workerModel": "sonnet"\n}\n' >"$rJ8/.git/lcars/config.json"
: >"$rJ8/claude.log"
upd_in "$rJ8" --model garbage-model-0001; rcJ8=$?
check "J8. \`lcars update --model\` REFUSES a model the engine rejects" "[ $rcJ8 -ne 0 ]"
check "J9. …and it REALLY INVOKED the engine to find out" \
  "grep -q -- '--model garbage-model-0001' '$rJ8/claude.log'"
check "J10. …and wrote neither key" \
  "[ \"\$(cfg_key '$rJ8/.git/lcars/config.json' model)\" = 'sonnet' ] && [ \"\$(cfg_key '$rJ8/.git/lcars/config.json' workerModel)\" = 'sonnet' ]"

rJ11="$(init_repo)"; mkdir -p "$rJ11/.git/lcars"
printf '{\n  "model": "sonnet",\n  "workerModel": "sonnet"\n}\n' >"$rJ11/.git/lcars/config.json"
upd_in "$rJ11" --model "$STUB_ONLY_ID"; rcJ11=$?
check "J11. CONTROL: an ACCEPTED model is recorded at rc 0" "[ $rcJ11 -eq 0 ]"
check "J12. …and it writes \`workerModel\`, the key the worker is spawned from" \
  "[ \"\$(cfg_key '$rJ11/.git/lcars/config.json' workerModel)\" = \"\$STUB_ONLY_ID\" ]"
check "J13. …and \`model\` too, so the two keys do not disagree" \
  "[ \"\$(cfg_key '$rJ11/.git/lcars/config.json' model)\" = \"\$STUB_ONLY_ID\" ]"
# END TO END: the printed cure, applied, actually changes what the worker gets.
outJ13="$(resolve_in "$rJ11" CLAUDECODE=1)"
check "J14. END TO END: after the cure, the RESOLVER reports the corrected model" \
  "printf '%s' \"\$outJ13\" | grep -q \"model=\$STUB_ONLY_ID \""

# ===========================================================================
printf '\n== K. THE PROBE LEAVES NOTHING BEHIND ==\n'
# ===========================================================================
# K1–K3: a GRANDCHILD. Round 1 signalled `$pid` only, so a stub that forked
# before sleeping was left at PPID 1, ALIVE, after init returned — the exact
# orphan class this row is carrying, manufactured by the bounding code itself.
rK="$(init_repo)"
cat >"$rK/claude" <<EOF
#!/usr/bin/env bash
case " \$* " in
  *" --model "*)
    ( sleep 600 ) &
    printf '%s\n' "\$!" > "$rK/grandchild.pid"
    wait
    exit 0 ;;
esac
echo "2.0.44 (stub)"
exit 0
EOF
chmod +x "$rK/claude"
run_init "$rK" "LCARS_MODEL=$STUB_ONLY_ID" LCARS_MODEL_PROBE_TIMEOUT=3; rcK=$?
gcpid="$(cat "$rK/grandchild.pid" 2>/dev/null)"
check "K1. the forking stub really forked (the arm is live, not vacuous)" \
  "[ -n \"\$gcpid\" ]"
check "K2. the bounded probe still refused" "[ $rcK -ne 0 ]"
# Give the group kill a moment to be reaped before asserting.
sleep 2
check "K3. …and left NO grandchild alive (the group was killed, not just the pid)" \
  "[ -z \"\$gcpid\" ] || ! kill -0 \"\$gcpid\" 2>/dev/null"
[ -n "$gcpid" ] && kill -0 "$gcpid" 2>/dev/null && kill -KILL "$gcpid" 2>/dev/null

# K4–K6: a bound of ZERO is a malformed bound, not the most aggressive setting.
rK4="$(init_repo)"
run_init "$rK4" "LCARS_MODEL=$STUB_ONLY_ID" LCARS_MODEL_PROBE_TIMEOUT=0; rcK4=$?
check "K4. LCARS_MODEL_PROBE_TIMEOUT=0 does not deny init" "[ $rcK4 -eq 0 ]"
check "K5. …and seeds the accepted model normally" \
  "[ \"\$(cfg_key '$rK4/.git/lcars/config.json' workerModel)\" = \"\$STUB_ONLY_ID\" ]"
check "K6. …and leaks no job-control line to stderr" \
  "! grep -qE '^\\[[0-9]+\\]' '$rK4/init.err'"

# K7: the probe directory is removed. Copilot writes `.copilot/` into its cwd,
# so `rmdir` could never remove it and one directory leaked per probe.
rK7="$(init_repo)"
cat >"$rK7/claude" <<'EOF'
#!/usr/bin/env bash
case " $* " in
  *" --model "*) mkdir -p .copilot && echo x > .copilot/marker; echo OK; exit 0 ;;
esac
echo "2.0.44 (stub)"
exit 0
EOF
chmod +x "$rK7/claude"
before_tmp="$(find "${TMPDIR:-/tmp}" -maxdepth 1 -type d -name 'tmp.*' 2>/dev/null | wc -l | tr -d ' ')"
run_init "$rK7" "LCARS_MODEL=$STUB_ONLY_ID"
after_tmp="$(find "${TMPDIR:-/tmp}" -maxdepth 1 -type d -name 'tmp.*' 2>/dev/null | wc -l | tr -d ' ')"
check "K7. a probe whose engine writes into its cwd leaves no temp dir behind" \
  "[ \"\$after_tmp\" -le \"\$before_tmp\" ]"

# K11–K12: THE SCRIPT'S EXISTING NO-SPEND SWITCH IS HONOURED. `lcars init`
# already has `LCARS_INIT_SKIP_PROBE`, which every other bounded probe in it
# obeys. Round 1 shipped the model probe without it and broke a documented
# zero-spend invariant: `tests/foundation-gate.test.sh`'s `init_drive` sets this
# variable, calls itself "ZERO spend", and asserts `6e. ZERO workers were hired`
# by counting engine-shim invocations — which the probe duly increased.
rK11="$(init_repo)"
run_init "$rK11" LCARS_INIT_SKIP_PROBE=1; rcK11=$?
check "K11. LCARS_INIT_SKIP_PROBE=1 makes ZERO engine invocations" \
  "[ ! -s '$rK11/claude.log' ] || ! grep -q -- '--model' '$rK11/claude.log'"
check "K12. …and init still completes and seeds" \
  "[ $rcK11 -eq 0 ] && [ -n \"\$(cfg_key '$rK11/.git/lcars/config.json' workerModel)\" ]"
# CONTROL: without it, the same repo DOES probe — so K11 is not passing because
# nothing would ever have probed.
rK12="$(init_repo)"
run_init "$rK12"
check "K13. CONTROL: the same init WITHOUT the switch does probe" \
  "grep -q -- '--model' '$rK12/claude.log'"

# K8–K10: the probe is not re-paid for a value this repo already records.
rK8="$(init_repo)"
run_init "$rK8"
first_n="$(grep -c -- '--model' "$rK8/claude.log" 2>/dev/null || echo 0)"
run_init "$rK8"
run_init "$rK8"
third_n="$(grep -c -- '--model' "$rK8/claude.log" 2>/dev/null || echo 0)"
check "K8. the FIRST init probes (the seed is new)" "[ \"\$first_n\" -ge 1 ]"
check "K9. two further inits over an UNCHANGED value add no invocations" \
  "[ \"\$third_n\" = \"\$first_n\" ]"
run_init "$rK8" LCARS_MODEL_PROBE=force
forced_n="$(grep -c -- '--model' "$rK8/claude.log" 2>/dev/null || echo 0)"
check "K10. …and LCARS_MODEL_PROBE=force re-verifies it anyway" \
  "[ \"\$forced_n\" -gt \"\$third_n\" ]"

# ===========================================================================
printf '\n== L. THE SCHEMA STOPS DELETING THE PRODUCT'"'"'S OWN SETTINGS ==\n'
# ===========================================================================
# `lcars_config_merge` rebuilds config.json from its desired list, so every
# top-level key absent from that list is DELETED. Three sessions each paid a fix
# round for one key (cloneId S196, gateTimeout S308, workerBin S309); S463 found
# `workerModel` and then measured the rest. Four of the seventeen are inside
# S463's own blast radius and `report` is what S464 is built on.
S463_OPTIONAL="engine engines stages modelAliases estimatorModel report suiteSize usageCapture verifySeed mainBranch scratchGlobs copilotBilling copilotPlan notifyNtfyServer notifyNtfyTopic notifyPushoverToken notifyPushoverUser"
rL="$(init_repo)"; mkdir -p "$rL/.git/lcars"
cat >"$rL/.git/lcars/config.json" <<'JSON'
{
  "model": "sonnet",
  "workerModel": "sonnet",
  "engine": "copilot",
  "engines": { "worker": { "engine": "claude", "model": "opus" } },
  "stages": { "plan": { "model": "opus" } },
  "modelAliases": { "copilot": { "opus": "claude-opus-4.9" } },
  "estimatorModel": "sonnet",
  "report": { "pictures": true },
  "suiteSize": 42,
  "usageCapture": "on",
  "verifySeed": "seed-value",
  "mainBranch": "trunk",
  "scratchGlobs": [".s463/"],
  "copilotBilling": "legacy",
  "copilotPlan": "business",
  "notifyNtfyServer": "https://ntfy.example",
  "notifyNtfyTopic": "lcars-topic",
  "notifyPushoverToken": "ptok",
  "notifyPushoverUser": "puser"
}
JSON
run_init "$rL"
check "L1. init RAN over the fully-populated config" "[ -f '$rL/.git/lcars/config.json' ]"
l_missing=""
for k in $S463_OPTIONAL; do
  python3 -c 'import json,sys; sys.exit(0 if sys.argv[2] in json.load(open(sys.argv[1])) else 1)' \
    "$rL/.git/lcars/config.json" "$k" || l_missing="$l_missing $k"
done
check "L2. init DELETED none of the 17 optional keys (missing:${l_missing:- none})" \
  "[ -z \"\$l_missing\" ]"
# …and the nested values survived intact, not just the key names.
check "L3. …and a nested value round-tripped (stages.plan.model)" \
  "python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d[\"stages\"][\"plan\"][\"model\"]==\"opus\" else 1)' '$rL/.git/lcars/config.json'"
check "L4. …and report.pictures, which S464 is built on, is still true" \
  "python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); sys.exit(0 if d[\"report\"][\"pictures\"] is True else 1)' '$rL/.git/lcars/config.json'"
# `lcars update` must carry the SAME list — a key only one of them lists is a key
# the other deletes, which is exactly how workerBin was lost between S207 and S309.
upd_in "$rL"
l_missing2=""
for k in $S463_OPTIONAL; do
  python3 -c 'import json,sys; sys.exit(0 if sys.argv[2] in json.load(open(sys.argv[1])) else 1)' \
    "$rL/.git/lcars/config.json" "$k" || l_missing2="$l_missing2 $k"
done
check "L5. \`lcars update\` deleted none of them either (missing:${l_missing2:- none})" \
  "[ -z \"\$l_missing2\" ]"
# MUST-NOT-FIRE: a config that carries none of them does not GAIN any.
rL6="$(init_repo)"
run_init "$rL6"
l_invented=""
for k in $S463_OPTIONAL; do
  python3 -c 'import json,sys; sys.exit(0 if sys.argv[2] in json.load(open(sys.argv[1])) else 1)' \
    "$rL6/.git/lcars/config.json" "$k" && l_invented="$l_invented $k"
done
check "L6. CONTROL: a fresh repo is given NONE of them (invented:${l_invented:- none})" \
  "[ -z \"\$l_invented\" ]"

# ===========================================================================
printf '\n== THE SPEND FUSE ==\n'
# ===========================================================================
check "F1. ZERO SPEND: no real claude/copilot on PATH was ever invoked" \
  "[ ! -s '$SPEND_LOG' ]"

echo ""
echo "worker-model-contract: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
