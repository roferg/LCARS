#!/usr/bin/env bash
#
# tests/standup-money.test.sh — S421: a standup whose records carry money must
# render through the real LCARS template, with every money string intact.
#
# WHY THIS SUITE EXISTS, MEASURED (2026-12-17). The live Runway run (a money
# app) crashed `lcars standup` with `Invalid placeholder in string` on 58 of its
# 518 snapshots. In run mode the renderer spliced recorded mission titles such as
# `... silently enters $7,315.00` straight into the template TEXT, and
# `string.Template` reads `$7` as a malformed placeholder. Its ECH gave up on the
# LCARS page and hand-wrote a plain one for three days.
#
# The record is data; only the template holds placeholders. So this suite also
# guards the two wrong fixes: escaping/mangling the money (controls 3, 4) and
# silencing the template (control 5).
#
# Fast by construction (one repo, three renders). Run it directly:
#     bash tests/standup-money.test.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILL="${LCARS_STANDUP_DIR:-$REPO_ROOT/skills/lcars-standup}"

pass=0; fail=0
test_temp_dir TMPROOT
ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }
check(){ if eval "$2"; then ok "$1"; else bad "$1 ($2)"; fi; }

mkrepo() { # <dir>: a fresh repo with LCARS state and a copy of the skill
  repo="$1"; git init -q "$repo"
  data="$repo/.git/lcars"
  mkdir -p "$data/missions"
  cp -R "$SKILL" "$data/skill"
  printf '{"lcarsVersion":"2026.12.4","standup":"file"}\n' >"$data/config.json"
  printf '{"startedAt":1796590000,"scope":{"active":{}},"questions":{}}\n' >"$data/autopilot.json"
}
mkrepo "$TMPROOT/repo"

# The real shapes from the live run. One waiting (rendered in the waits table),
# the rest in flight; one with no title so the money reaches the page through
# its mission id (in-flight fallback and the scope list).
mission() { mkdir -p "$data/missions/$1"; printf '%s\n' "$2" >"$data/missions/$1/state.json"; }
mission wait-spent '{"id":"wait-spent","stage":"implement","awaitingHuman":true,"title":"Spent $1,785.71 this month"}'
mission fly-over   '{"id":"fly-over","stage":"implement","title":"Groceries -$50.00 over"}'
mission fly-more   '{"id":"fly-more","stage":"verify","title":"Paid $2,573.45 more than expected"}'
mission fly-zero   '{"id":"fly-zero","stage":"implement","title":"Balance reads $0.00"}'
mission 'refund_$9.99' '{"stage":"implement"}'
# A record whose text LOOKS like a template placeholder: it is data, so it must
# print verbatim and must NOT pull the figures section into the title.
mission fly-ph     '{"id":"fly-ph","stage":"implement","title":"Literal $figures and ${heading} in a title"}'
MONEY=('$1,785.71' '-$50.00' '$2,573.45' '$0.00' '$9.99')

standup() { # <skill dir> -> stdout+stderr; sets rc
  out="$(cd "$repo" && LCARS_WAIT_NOW=1796600000 PYTHONDONTWRITEBYTECODE=1 \
    python3 "$1/standup.py" --run </dev/null 2>&1)"; rc=$?
}

printf '\n== S421/1. a standup whose records carry money RENDERS ==\n'
standup "$data/skill"
page="$data/standups/latest/index.html"
# --run exits 2 when a human is waiting (the alarm); anything else is a crash.
check "standup --run exits 0 or 2, not a crash (rc=$rc)" "[ $rc -eq 0 ] || [ $rc -eq 2 ]"
check "no 'Invalid placeholder' error" "! grep -q 'Invalid placeholder' <<<\"\$out\""
check "index.html was written" "[ -s '$page' ]"
[ -s "$page" ] || { page="$TMPROOT/no-page.html"; : >"$page"; }
cp "$page" "$TMPROOT/run.html"; page="$TMPROOT/run.html"

printf '\n== S421/2. the page is the LCARS template, not a plain workaround ==\n'
check "carries the LCARS palette token --amber" "grep -q -- '--amber:#ffaa00' '$page'"
check "carries the LCARS title 'Ship's log'" "grep -q \"LCARS | Ship's log\" '$page'"
check "carries the run sections (Waiting on a human, In flight)" \
  "grep -q 'Waiting on a human' '$page' && grep -q 'In flight' '$page'"

printf '\n== S421/3. CONTROL: every money string survives character for character ==\n'
for m in "${MONEY[@]}"; do
  digits="${m#-}"; digits="${digits#\$}"
  n_money="$(grep -oF -- "$m" "$page" | wc -l | tr -d ' ')"
  # a bare amount: the digits with no '$' (or digit/','/'.') right before them
  n_bare="$(grep -oE -- "(^|[^0-9,.\$])${digits//./\\.}" "$page" | wc -l | tr -d ' ')"
  check "'$m' appears verbatim ($n_money time(s))" "[ $n_money -ge 1 ]"
  check "no bare '$digits' stripped of its '\$' ($n_bare found)" \
    "[ $n_money -ge 1 ] && [ $n_bare -eq 0 ]"
done
check "no doubled '\$\$' anywhere on the page" "[ -s '$page' ] && ! grep -qF '\$\$' '$page'"
want="$(printf '%s\n' "${MONEY[@]}" | sort -u)"
got="$(grep -oE -- '-?\$[0-9][0-9,]*(\.[0-9]+)?' "$page" | sort -u)"
check "money set in == money set out (diff empty)" "[ \"\$want\" = \"\$got\" ]"
[ "$want" = "$got" ] || diff <(printf '%s\n' "$want") <(printf '%s\n' "$got") | sed 's/^/      /'

printf '\n== S421/3b. CONTROL: money reaching the page as a substituted VALUE is intact ==\n'
# The run page splices records into the template; the mission page passes them
# as values. A blanket '$' -> '$$' escape survives the first and corrupts this.
printf '# Goal\n\nKeep the month at $1,785.71 and flag -$50.00 over.\n' >"$data/missions/fly-more/prd.md"
standup_mission() {
  out="$(cd "$repo" && LCARS_WAIT_NOW=1796600000 PYTHONDONTWRITEBYTECODE=1 \
    python3 "$data/skill/standup.py" --mission fly-more </dev/null 2>&1)"; rc=$?
}
standup_mission
mpage="$data/standups/latest/index.html"
check "standup --mission renders (rc=$rc)" "[ $rc -eq 0 ] && [ -s '$mpage' ]"
check "the goal's money prints verbatim" \
  "grep -qF 'Keep the month at \$1,785.71 and flag -\$50.00 over.' '$mpage'"
check "no doubled '\$\$' on the mission page" "[ -s '$mpage' ] && ! grep -qF '\$\$' '$mpage'"

printf '\n== S421/4. CONTROL: real template placeholders still substitute ==\n'
left="$(grep -oE '\$(figures|right_now|older|previous|feed|flow|work|stages|gates|suites|decisions|answers|questions|heading|goal|stage|links|waves|count|ids|rows)\b' "$page" | sort -u | tr '\n' ' ')"
check "no template placeholder left unsubstituted except the record's own text [$left]" \
  "[ \"\$left\" = '\$figures ' ]"
check "the record's own '\$figures and \${heading}' prints verbatim, as data" \
  "grep -qF 'Literal \$figures and \${heading} in a title' '$page'"
check "the template's own \$figures was replaced by the Shipped-so-far list" \
  "grep -q '<ul class=\"stand\">.*<li' '$page' || grep -A3 'Shipped so far' '$page' | grep -q '<li'"

printf '\n== S421/5. CONTROL: a genuinely malformed template still fails LOUDLY ==\n'
# A money-free repo, so the only thing that can fail is the broken template.
mkrepo "$TMPROOT/plain"
mission plain '{"id":"plain","stage":"implement","title":"No money here"}'
standup "$data/skill"
check "baseline: the money-free repo renders with the stock template (rc=$rc)" \
  "[ $rc -eq 0 ] || [ $rc -eq 2 ]"
for case in '$1broken|Invalid placeholder in string' '$nosuchplaceholder|KeyError.*nosuchplaceholder|nosuchplaceholder'; do
  bad_ph="${case%%|*}"; expect="${case#*|}"
  broke="$TMPROOT/broken-$RANDOM"; cp -R "$SKILL" "$broke"
  python3 - "$broke/template.html" "$bad_ph" <<'PY'
import sys; p, ph = sys.argv[1], sys.argv[2]
s = open(p).read(); assert s.count("</body>") == 1
open(p, "w").write(s.replace("</body>", ph + "</body>"))
PY
  standup "$broke"
  check "template with '$bad_ph' exits non-zero and not the wait alarm (rc=$rc)" \
    "[ $rc -ne 0 ] && [ $rc -ne 2 ]"
  check "  …and names the problem on stderr" \
    "grep -qE \"\$expect\" <<<\"\$out\""
done

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
