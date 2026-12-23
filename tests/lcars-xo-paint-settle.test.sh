#!/usr/bin/env bash
#
# tests/lcars-xo-paint-settle.test.sh — S451: can the factory actually see?
#
# Source under test: skills/lcars-xo/xo-drive.js — `settle()`, `shoot()`, the
# new `shootSettled()`, and the Chrome stderr capture in `launchChrome()`.
#
# THE PREMISE THIS SESSION STARTED WITH ("a throwaway $HOME breaks Chrome's
# rendering") WAS WRONG, and this file is not about $HOME at all — a bisect
# with only $HOME changed, same Chrome binary, same flags, same page, came
# back byte-identical. This file proves what the orchestrator's bisect left
# unexplained: the harness can still hand back a FLAT/blank picture of a page
# that paints perfectly well, with NO $HOME involved, on ANY machine.
#
# THE MEASURED DEFECT. `settle()` returns the instant the live DOM has ANY
# text at all (or a named place is laid out) — it has never asked whether that
# text is the page's REAL content or a loading placeholder on its way to being
# replaced. A page that swaps a "Loading…" node for its real, richly-painted
# content a little later gets its round-0 picture taken of the "Loading…"
# node: FLAT, `distinctColours` in the low hundreds, `painted: false` — and
# the look is told the PRODUCT never rendered. Measured directly (scratch
# probe, not this file): identical outcome under a real $HOME and a throwaway
# one, byte-for-byte in timing and result. The trigger is a DOM race, not
# $HOME, and it is reproducible on every run, not a flake.
#
# THE FIX: `shootSettled()` — used ONLY for round 0's first picture, the one
# whose FLAT verdict used to exit the whole look — retries a FLAT shot a
# bounded number of times before it is allowed to read as the product's
# answer, re-reading the live DOM each time. Both the recovery and the
# genuine failure are said OUT LOUD in `notes`, never silent.
#
# BOTH DIRECTIONS, BOTH PROVEN:
#   D1  a page that is still rendering gets the time it needed — PASSES
#       (the capstone's fear: a blank capture must never be scored a pass —
#       answered here by D1 recovering to a GENUINELY painted picture, not a
#       guessed one: `distinctColours` actually rises past the floor).
#   D3  a page that NEVER finishes rendering still fails, loudly, however many
#       retries it is given — THE NEGATIVE CONTROL. Without this row the fix
#       is unfalsifiable: a version that always returns `painted: true` on the
#       Nth try would pass D1 too.
#   D2  the SAME hydrate-late page with retries disabled (LCARS_XO_PAINT_RETRIES=0)
#       reproduces the pre-fix defect exactly — the control that proves D1's
#       pass is the FIX moving, not the fixture being too easy.
#   D4  an already-painted page costs nothing extra — no retry note, same shot
#       numbering as before this session.
#   D5  Chrome's own stderr, discarded for this harness's entire life, is now
#       on disk beside the shots.
#
# WHY A REAL BROWSER. "Did this page actually paint" is answered from the
# PIXELS of a real screenshot; a stub of that layer would assert the very
# thing under test.
#
# ZERO SPEND. No worker CLI runs here at all.
#
# Usage: bash tests/lcars-xo-paint-settle.test.sh

source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DRIVER="$REPO_ROOT/skills/lcars-xo/xo-drive.js"
CAGE="$REPO_ROOT/tests/lib/cage.py"
PY="${LCARS_PYTHON_BIN:-python3}"

pass=0; fail=0
test_temp_dir TMPROOT
trap 'test_cleanup "$TMPROOT"' EXIT
ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

HAVE_NODE=0; command -v node >/dev/null 2>&1 && HAVE_NODE=1
HAVE_CHROME=0
for c in "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
         "/Applications/Chromium.app/Contents/MacOS/Chromium" \
         /usr/bin/google-chrome /usr/bin/chromium /usr/bin/chromium-browser; do
  [ -x "$c" ] && HAVE_CHROME=1
done
[ -n "${LCARS_BROWSER_CHROME:-}" ] && [ -x "${LCARS_BROWSER_CHROME:-}" ] && HAVE_CHROME=1

echo "lcars xo — the round-0 picture gets a second chance (S451)"

if [ "$HAVE_NODE" -ne 1 ] || [ "$HAVE_CHROME" -ne 1 ]; then
  printf '  (node or Chrome not available — this cannot be proved without a real browser; SKIPPED)\n'
  printf 'lcars xo-paint-settle: %d passed, %d failed\n' "$pass" "$fail"
  exit 0
fi

FX="$TMPROOT/fx"; mkdir -p "$FX"

# ── THE FIXTURES ───────────────────────────────────────────────────────────
# 1. HYDRATES LATE. A loading placeholder (laid-out text — `settle()`'s own
#    criterion is satisfied immediately) swapped at T+260ms for a richly
#    painted block. 260ms is INSIDE the small test retry budget below and
#    OUTSIDE the instant `settle()` returns at, so this fixture is useless
#    for the defect unless the retry actually waits.
cat >"$FX/hydrate-recovers.html" <<'HTML'
<!doctype html><html><head><title>Hydrates late</title></head>
<body style="margin:0;background:#fff">
<div id="root">Loading placeholder text so the DOM already has words</div>
<script>
setTimeout(function () {
  document.getElementById('root').outerHTML =
    '<div style="height:70px;background:linear-gradient(90deg,#ff0000,#ffff00)"></div>' +
    '<div style="height:70px;background:linear-gradient(90deg,#00ff00,#00ffff)"></div>' +
    '<div style="height:70px;background:linear-gradient(90deg,#0000ff,#ff00ff)"></div>' +
    '<div style="height:70px;background:radial-gradient(circle,#f80,#204)"></div>';
}, 260);
</script>
</body></html>
HTML

# 2. STUCK. The identical placeholder, but it never changes — forever. The
#    control for the direction that matters most: a retry budget must not be
#    able to manufacture a pass out of a page that truly never finishes.
cat >"$FX/stuck-loading.html" <<'HTML'
<!doctype html><html><head><title>Stuck loading</title></head>
<body style="margin:0;background:#fff">
<div id="root">Loading placeholder text so the DOM already has words</div>
</body></html>
HTML

# 3. ALREADY PAINTED. The control for cost: nothing here ever needs a retry.
cat >"$FX/already-painted.html" <<'HTML'
<!doctype html><html><head><title>Already painted</title></head>
<body style="margin:0">
<div style="height:70px;background:linear-gradient(90deg,#ff0000,#ffff00)"></div>
<div style="height:70px;background:linear-gradient(90deg,#00ff00,#00ffff)"></div>
<div style="height:70px;background:linear-gradient(90deg,#0000ff,#ff00ff)"></div>
<div style="height:70px;background:radial-gradient(circle,#f80,#204)"></div>
</body></html>
HTML

drive() { # <page> <outdir> [extra-env...] — prints the driver's exit code
  local page="$1" out="$2"; shift 2
  mkdir -p "$out"
  "$PY" "$CAGE" 40 env "$@" node "$DRIVER" --url "file://$FX/$page" --out "$out" \
    --walk-out "$out/walk.json" \
    >"$out/stdout.txt" 2>"$out/stderr.txt"
  sed -n 's/^ELAPSED .* EXIT \([0-9][0-9]*\)$/\1/p' "$out/stdout.txt" | head -1
}

# A small, fast, deterministic retry budget for the test: 6 tries x 150ms =
# 900ms, comfortably either side of the fixtures' 260ms hydrate delay and the
# fixtures' "never" delay. Env-injected (S451's own build contract: "tests
# can stub them") — nothing here waits on the shipped 4x400ms default.
RETRY_ENV=(LCARS_XO_PAINT_RETRIES=6 LCARS_XO_PAINT_RETRY_MS=150)

# ==========================================================================
# D1 — THE POSITIVE CASE: a page still rendering is NOT called a failure.
# ==========================================================================
printf '\n  -- D1: a page that hydrates late is looked at again before it is blamed --\n'
RD1="$(drive hydrate-recovers.html "$TMPROOT/d1" "${RETRY_ENV[@]}")"
check "D1a the look exits 0 once the real content has painted" "[ \"$RD1\" = '0' ]"
check "D1b …the FINAL picture is the painted one, not the placeholder" \
  "$PY -c \"
import json
d = json.load(open('$TMPROOT/d1/readout.json'))
px = (d['shots'][0] or {}).get('pixels') or {}
import sys
sys.exit(0 if px.get('painted') is True and px.get('distinctColours', 0) > 8 else 1)\""
check "D1c …and the recovery is SAID OUT LOUD, not silent" \
  "grep -q 'before it painted' '$TMPROOT/d1/readout.json'"
check "D1d …round 0 still wrote exactly ONE full-page file, not one per retry" \
  "[ \"\$(ls '$TMPROOT/d1'/shot-*.png 2>/dev/null | wc -l | tr -d ' ')\" = '1' ]"

# ==========================================================================
# D2 — THE CONTROL FOR D1: retries disabled reproduces the ORIGINAL defect on
# the exact same fixture, proving D1's pass is the fix moving and not the
# fixture being unable to fail.
# ==========================================================================
printf '\n  -- D2: CONTROL — the same page, with the retry switched off, fails exactly as before this session --\n'
RD2="$(drive hydrate-recovers.html "$TMPROOT/d2" LCARS_XO_PAINT_RETRIES=0)"
check "D2a with no second chance, the SAME build the product never changed reads as a PRODUCT failure" \
  "[ \"$RD2\" = '1' ]"
check "D2b …and the picture it filed is the placeholder, genuinely FLAT" \
  "$PY -c \"
import json
d = json.load(open('$TMPROOT/d2/readout.json'))
px = (d['shots'][0] or {}).get('pixels') or {}
import sys
sys.exit(0 if px.get('painted') is False else 1)\""

# ==========================================================================
# D3 — THE NEGATIVE CONTROL, and the one that matters most: a page that never
# finishes rendering still fails, however many retries it is given. A retry
# budget that could manufacture a pass here would BE the false-green this row
# exists to kill.
# ==========================================================================
printf '\n  -- D3: CONTROL — a page that never paints still fails, loudly, retries or not --\n'
RD3="$(drive stuck-loading.html "$TMPROOT/d3" "${RETRY_ENV[@]}")"
check "D3a a page that never renders its real content still exits 1" "[ \"$RD3\" = '1' ]"
check "D3b …the evidence is still the picture of the nothing, not a fabricated pass" \
  "$PY -c \"
import json
d = json.load(open('$TMPROOT/d3/readout.json'))
px = (d['shots'][0] or {}).get('pixels') or {}
import sys
sys.exit(0 if px.get('painted') is False else 1)\""
check "D3c …and it says plainly that it tried more than once and still failed" \
  "grep -q 'retried' '$TMPROOT/d3/readout.json' && grep -q 'never painted' '$TMPROOT/d3/readout.json'"

# ==========================================================================
# D4 — THE COST CONTROL: a page that was already painted triggers no retry
# and carries none of the new language.
# ==========================================================================
printf '\n  -- D4: CONTROL — an already-painted page costs nothing extra --\n'
RD4="$(drive already-painted.html "$TMPROOT/d4" "${RETRY_ENV[@]}")"
check "D4a an already-painted page still exits 0" "[ \"$RD4\" = '0' ]"
check "D4b …and NO retry language appears — it never needed one" \
  "! grep -q 'first paint check' '$TMPROOT/d4/readout.json'"

# ==========================================================================
# D5 — CHROME'S OWN STDERR, KEPT. For the entire life of this harness,
# `stdio: "ignore"` threw it away. Proven here on any one of the runs above.
# ==========================================================================
printf '\n  -- D5: Chrome'"'"'s own stderr is captured beside the shots --\n'
check "D5a chrome-stderr.log exists beside the shots" "[ -f '$TMPROOT/d1/chrome-stderr.log' ]"
check "D5b …and it is Chrome talking, not an empty file" \
  "grep -qi 'devtools listening' '$TMPROOT/d1/chrome-stderr.log'"
check "D5c …and it is EVIDENCE, never narration — this driver's own stdout says nothing about it" \
  "! grep -qi 'devtools listening' '$TMPROOT/d1/stdout.txt'"

printf '\n'
printf 'lcars xo-paint-settle: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
