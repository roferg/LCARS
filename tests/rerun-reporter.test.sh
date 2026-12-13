#!/usr/bin/env bash
#
# The rerun reporter had NO test at all, which is exactly how it shipped broken.
#
# Vitest renamed its end-of-run reporter hook: v3 and earlier call onFinished,
# v4+ call onTestRunEnd and never call onFinished. The reporter implemented only
# onFinished, so on the captain's installed vitest 5.1.2 it wrote NOTHING and
# every proof leg in his monorepo was recorded as UNMEASURED — a ticket could
# pass its tests 10/10 and still be marked ERROR, burning its retry cap.
#
# Measured, not inferred (2026-12-12): a probe reporter carrying both hooks was
# run under his installed vitest 5.1.2; onTestRunEnd fired and onFinished did
# not. onTaskUpdate still fires there and still carries retryCount (it saw
# retryCount=2 on a retrying test), so the COUNT was never wrong — only the
# write was missing.
#
# LIMIT, stated rather than implied: this suite exercises the reporter class
# directly. It cannot see a FUTURE vitest rename, because LCARS does not vendor
# vitest. What it does guarantee is that the write hook is never again present
# under only one of the two names.
set -uo pipefail
PASS=0; FAIL=0
ok()  { PASS=$((PASS+1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL+1)); printf '  FAIL %s\n' "$1"; }

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RPT="$DIR/skills/lcars-run/rerun-reporter.cjs"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

command -v node >/dev/null 2>&1 || { echo "rerun-reporter: node unavailable — SKIPPED"; exit 0; }

# 1. both hook names exist. This is the regression that actually bit.
for hook in onFinished onTestRunEnd onTaskUpdate; do
  if node -e "const R=require('$RPT');process.exit(typeof new R().$hook==='function'?0:1)"; then
    ok "1. the reporter implements $hook"
  else
    bad "1. the reporter does NOT implement $hook — a vitest version that calls it records every proof as unmeasured"
  fi
done

# 2. EACH hook alone writes the report, with the right rerun count.
for hook in onFinished onTestRunEnd; do
  out="$TMP/$hook.json"
  LCARS_RERUN_REPORT_FILE="$out" node -e "
    const R=require('$RPT'); const r=new R();
    r.onTaskUpdate([['t1',{retryCount:2}],['t2',{retryCount:1}]]);
    r.$hook([], []);
  " 2>/dev/null
  if [ -f "$out" ]; then
    got="$(node -e "console.log(require('$out').reruns)" 2>/dev/null)"
    [ "$got" = "3" ] && ok "2.$hook. writes the report, reruns=3" \
                     || bad "2.$hook. wrote reruns=$got, wanted 3"
  else
    bad "2.$hook. wrote NO report — proofs would be recorded as unmeasured"
  fi
done

# 3. a version that somehow called BOTH must not double-count.
out="$TMP/both.json"
LCARS_RERUN_REPORT_FILE="$out" node -e "
  const R=require('$RPT'); const r=new R();
  r.onTaskUpdate([['t1',{retryCount:2}]]);
  r.onTestRunEnd([], []); r.onFinished([], []);
" 2>/dev/null
got="$(node -e "console.log(require('$out').reruns)" 2>/dev/null)"
[ "$got" = "2" ] && ok "3. calling both hooks reports once, reruns=2" \
                 || bad "3. calling both hooks gave reruns=$got, wanted 2"

# 4. unhandled errors survive the rename — same role, different argument name.
out="$TMP/err.json"
LCARS_RERUN_REPORT_FILE="$out" node -e "
  const R=require('$RPT'); const r=new R();
  r.onTestRunEnd([], [Object.assign(new Error('boom'),{name:'E'})]);
" 2>/dev/null
n="$(node -e "console.log(require('$out').errors.length)" 2>/dev/null)"
[ "$n" = "1" ] && ok "4. onTestRunEnd carries unhandled errors through" \
               || bad "4. onTestRunEnd dropped unhandled errors (got $n)"

printf '\nrerun-reporter: %d passed, %d failed\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
