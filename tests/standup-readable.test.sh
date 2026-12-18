#!/usr/bin/env bash
#
# tests/standup-readable.test.sh — S422: the run standup must be READABLE on a
# phone: a top-line banner first, a work breakdown by unit, and progress bars
# whose every figure comes from the record.
#
# WHY THIS SUITE EXISTS, MEASURED (2026-12-17). The live Runway run page carried
# 8,630 `class="fields"` rows (nearly all from 18 ECH escalations, each embedding
# a whole-run snapshot expanded into nested field lists), opened with two bare
# numbers, and had no unit view or progress. The captain: "hard to follow ...
# missing the top line info up top ... missing the work breakdown visualization
# and progress indicators".
#
# Controls guard the wrong fixes: an empty banner box when nothing waits (4), a
# made-up 0%/100% when the record has no total (5), and taming rows by deleting
# them (6).
#
# FIX ROUND 1: the headline counted ECH landings as the captain's (16 "on you",
# 4 his), a unit read 44/44 = 100% with two deferred Missions outstanding, an
# ambiguous record read as all-clear, and collapsed payloads lost "30m 0s"/"Yes".
# Controls: a captain-gated Mission at Verify still counts as his, a complete
# unit still reads 100%, and the genuinely empty case still says so plainly (4).
#
# Fast by construction (three repos, one render each). Run it directly:
#     bash tests/standup-readable.test.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILL="${LCARS_STANDUP_DIR:-$REPO_ROOT/skills/lcars-standup}"

pass=0; fail=0
test_temp_dir TMPROOT
ok()   { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }
# check <name> <python expression over: page, main, banner, units, members, rec>
check() {
  local verdict
  verdict="$(python3 "$TMPROOT/probe.py" "$page" "$data" "$2" 2>&1)"
  if [ "$verdict" = "True" ]; then ok "$1"; else bad "$1 => $verdict"; fi
}

cat >"$TMPROOT/probe.py" <<'PY'
import json, re, sys
from html import unescape
from pathlib import Path
page_path, data, expr = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
page = Path(page_path).read_text() if Path(page_path).is_file() else ""
m = re.search(r'<main class="col">(.*?)</main>', page, re.S)
main = m[1] if m else ""
b = re.search(r'(<section[^>]*\bdata-topline\b.*?</section>)', main, re.S)
banner = b[1] if b else ""
def attrs(tag):
    return {k: unescape(v) for k, v in re.findall(r'([\w-]+)="([^"]*)"', tag)}
def visible(html):
    html = re.sub(r"<details\b(?![^>]*\bopen\b)[^>]*>.*?</details>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", html))).strip()
# every unit group with its own meter
units = []
for tag, body in re.findall(r'(<section[^>]*\bdata-unit="[^"]*"[^>]*>)(.*?)</section>', main, re.S):
    meter = re.search(r'<div[^>]*\bdata-progress="group"[^>]*>', body)
    units.append({**attrs(tag), "meter": attrs(meter[0]) if meter else {},
                  "body": body, "text": visible(body)})
groups = re.findall(r'<section[^>]*\bdata-group\b[^>]*>', main)
members = [unescape(x) for x in re.findall(r'data-member="([^"]*)"', main)]
overall_tag = re.search(r'<div[^>]*\bdata-progress="overall"[^>]*>', banner)
overall = attrs(overall_tag[0]) if overall_tag else {}
# the record, read independently of the renderer
ap = json.loads((data / "autopilot.json").read_text())
scope = sorted(p.name for p in (data / "missions").iterdir() if p.is_dir())
states = {mid: json.loads((data / "missions" / mid / "state.json").read_text())
          for mid in scope if (data / "missions" / mid / "state.json").is_file()}
record_units = []
for key in (ap.get("scope") if isinstance(ap.get("scope"), list) else []) + \
        list(ap.get("missions", {})) + list(ap.get("units", {})):
    if key not in record_units:
        record_units.append(key)
def pct(done, total):
    return done * 100 // total
print(eval(expr))
PY

mkrepo() { # <dir>: a fresh repo with LCARS state and a copy of the skill
  repo="$1"; git init -q "$repo"
  data="$repo/.git/lcars"
  mkdir -p "$data/missions"
  cp -R "$SKILL" "$data/skill"; rm -rf "$data/skill/__pycache__"
  printf '{"lcarsVersion":"2026.12.4","standup":"file"}\n' >"$data/config.json"
}
mission() { mkdir -p "$data/missions/$1"; printf '%s\n' "$2" >"$data/missions/$1/state.json"; }
standup() {
  out="$(cd "$repo" && LCARS_WAIT_NOW=1796600000 PYTHONDONTWRITEBYTECODE=1 \
    python3 "$data/skill/standup.py" --run </dev/null 2>&1)"; rc=$?
  page="$TMPROOT/$(basename "$repo").html"
  cp "$data/standups/latest/index.html" "$page" 2>/dev/null || : >"$page"
}

# ── Repo 1: units, trees, a standalone, one Mission waiting, ECH escalations ──
mkrepo "$TMPROOT/main"
cat >"$data/autopilot.json" <<'JSON'
{"startedAt":1796590000,"scope":["U1","U2","U3","U4"],"questions":{},
 "missions":{"U1":{"id":"m-root"},"U2":{"id":"m-two"},"U3":{"id":"m-gone"}},
 "units":{"U1":{"id":"U1"},"U2":{"id":"U2"},"U3":{"id":"U3"},"U4":{"id":"U4"}}}
JSON
mission m-root    '{"id":"m-root","stage":"done","type":"feature","title":"Ship the ledger"}'
mission m-root-c1 '{"id":"m-root-c1","stage":"done","type":"bug","parentMission":"m-root","title":"Spent $1,785.71 reads wrong"}'
mission m-root-c2 '{"id":"m-root-c2","stage":"implement","type":"bug","parentMission":"m-root","title":"Fix the totals","awaitingHuman":true,"humanWaitStartedAt":1796599940}'
mission m-two     '{"id":"m-two","stage":"implement","type":"feature","title":"Ship the month screen"}'
mission m-two-c1  '{"id":"m-two-c1","stage":"done","type":"bug","parentMission":"m-two","title":"Month header clips"}'
mission s-1       '{"id":"s-1","stage":"done","type":"bug","title":"Standalone fix"}'
mission s-2       '{"id":"s-2","stage":"align","type":"feature","title":"Standalone idea"}'
python3 - "$data/decisions.jsonl" <<'PY'
import json, sys
snap = {"detection": "quiet", "missions": {
    f"m-{i}": {"commits": {f"t-{j:03}": "f" * 40 for j in range(12)},
               "tickets": {f"t-{j:03}": {"passed": True} for j in range(12)}}
    for i in range(6)}}
snap["missions"]["ghost-only-in-observed"] = {"stage": "verify"}
with open(sys.argv[1], "w") as f:
    for i in range(5):
        f.write(json.dumps({"what": "ech-escalation", "ts": 1796590000 + i, "rung": None,
                            "why": f"quiet for {i} watches", "cause": "c" * 64,
                            "observed": snap}) + "\n")
PY
standup
main_rc=$rc

printf '\n== S422/0. the run standup renders ==\n'
check "standup --run renders (rc=$main_rc)" "$main_rc in (0, 2) and bool(page)"

printf '\n== S422/1. a top-line banner leads the body and names the waiting count ==\n'
check "the banner exists" "bool(banner)"
check "the banner comes before the first detail section (<h2>)" \
  "bool(banner) and main.index(banner) < main.index('<h2')"
check "the banner's waiting count equals the record's (1)" \
  "'data-waiting=\"1\"' in banner and '1 Mission waiting on you' in visible(banner)"
check "the banner says the captain is needed" "'data-needs=\"yes\"' in banner"
check "the banner states run health" "'Run health' in visible(banner)"
check "the banner names done vs outstanding (4 of 7 done, 3 outstanding)" \
  "'4 of 7 Missions done' in visible(banner) and '3 outstanding' in visible(banner)"

printf '\n== S422/2. the work breakdown lists every unit in the record ==\n'
check "a Work breakdown section with a heading" "'Work breakdown</span>' in main"
check "units in == units out ($(printf 'U1 U2 U3 U4'))" \
  "[u['data-unit'] for u in units if u['data-unit']] == record_units"
check "every Mission in scope sits in exactly one group (in == out)" \
  "sorted(members) == scope and len(members) == len(set(members))"
check "children sit under their parent's unit" \
  "all(f'data-member=\"{m}\"' in next(u['body'] for u in units if u['data-unit'] == 'U1') for m in ('m-root','m-root-c1','m-root-c2'))"
check "a Mission with no unit is still grouped (standalone)" \
  "any(f'data-member=\"s-2\"' in u['body'] for u in units if not u['data-unit'])"
check "each unit has a heading" "len(re.findall(r'<h3', main)) >= len(units) == len(groups)"
check "each group shows where its work sits (stage tally)" \
  "'implement 1' in next(u['text'] for u in units if u['data-unit'] == 'U1')"

printf '\n== S422/3. progress figures EQUAL the record ==\n'
check "overall meter: done/total from the record (4/7)" \
  "overall.get('data-done') == str(sum(s.get('stage') == 'done' for s in states.values())) and overall.get('data-total') == str(len(scope))"
check "overall meter: pct = floor(100*4/7) = 57, bar width matches" \
  "overall.get('data-pct') == str(pct(4, 7)) == '57' and bool(re.search(r'data-progress=\"overall\"[^>]*>\s*<i style=\"width:57%\"', banner))"
for spec in 'U1 2 3' 'U2 1 2'; do
  set -- $spec
  check "unit $1: $2 of $3 done, pct and width agree with the arithmetic" \
    "(lambda u: u['meter'].get('data-done') == '$2' and u['meter'].get('data-total') == '$3' and u['meter'].get('data-pct') == str(pct($2, $3)) and f'width:{pct($2, $3)}%' in u['body'] and '$2 of $3 done' in u['text'])(next(u for u in units if u['data-unit'] == '$1'))"
done
check "unit totals add up to the overall total" \
  "sum(int(u['meter']['data-total']) for u in units if u['meter'].get('data-total', 'unknown') != 'unknown') == len(scope)"

printf '\n== S422/5a. CONTROL: a unit whose total the record lacks is UNKNOWN ==\n'
for u in U3 U4; do
  check "unit $u reads unknown, not 0% or 100%" \
    "(lambda u: u['meter'].get('data-total') == 'unknown' and 'unknown' in u['text'] and '%' not in u['text'] and 'width:' not in u['body'])(next(u for u in units if u['data-unit'] == '$u'))"
done

printf '\n== S422/6. CONTROL: tamed, not deleted ==\n'
check "ECH escalations no longer expand into field rows (< 10 on the page)" \
  "page.count('class=\"fields\"') < 10"
check "every escalation is still on the page (5 entries)" \
  "main.count('data-decision') == 5"
check "the escalation payloads are collapsed, not visible" \
  "'ghost-only-in-observed' not in visible(main)"
check "every Mission id in the data is still findable in the page" \
  "all(mid in page for mid in [*scope, 'm-gone', 'ghost-only-in-observed', *[f'm-{i}' for i in range(6)]])"
check "money in a title survives verbatim in the breakdown" \
  "page.count('Spent \$1,785.71 reads wrong') >= 1 and '\$\$' not in page"

printf '\n== S422/7. still the LCARS template ==\n'
check "carries --amber and Ship's log" \
  "'--amber:#ffaa00' in page and \"LCARS | Ship's log\" in page"

# ── Repo 2: CONTROL — nothing waiting ──
printf '\n== S422/4. CONTROL: nothing waiting says so plainly ==\n'
mkrepo "$TMPROOT/quiet"
printf '{"startedAt":1796590000,"questions":{}}\n' >"$data/autopilot.json"
mission q-1 '{"id":"q-1","stage":"done","type":"feature","title":"Done thing"}'
mission q-2 '{"id":"q-2","stage":"implement","type":"feature","title":"Busy thing"}'
standup
check "renders (rc=$rc)" "$rc == 0 and bool(page)"
check "the banner says nothing is waiting, in words" \
  "'Nothing is waiting on you' in visible(banner) and 'data-needs=\"no\"' in banner and 'data-waiting=\"0\"' in banner"
check "the banner is not an empty box (it carries the work and health lines)" \
  "'1 of 2 Missions done' in visible(banner) and 'Run health' in visible(banner)"
check "with no units recorded, every Mission is still in the breakdown" \
  "sorted(members) == scope"

# ── Repo 3: CONTROL — totals unknown ──
printf '\n== S422/5b. CONTROL: an unknown overall total reads UNKNOWN ==\n'
mkrepo "$TMPROOT/unknown"
printf '{"startedAt":1796590000,"questions":{}}\n' >"$data/autopilot.json"
mission k-1 '{"id":"k-1","stage":"done","type":"feature","title":"Done"}'
mission k-2 '{"id":"k-2","type":"feature","title":"Stage never recorded"}'
standup
check "renders (rc=$rc)" "$rc == 0 and bool(page)"
check "overall progress is unknown, never 0% or 100%" \
  "overall.get('data-done') == 'unknown' and 'unknown' in visible(banner) and '%' not in visible(banner) and 'width:' not in banner"
check "the group holding the unrecorded stage is unknown too" \
  "[u['meter'].get('data-done') == 'unknown' and '%' not in u['text'] for u in units if 'data-member=\"k-2\"' in u['body']] == [True]"
check "the Mission with no stage is still listed" "'k-2' in members"

printf '\n== S422r1/3a. a Mission with no recorded stage is not an all-clear ==\n'
check "the banner does not claim nothing is waiting" \
  "'Nothing is waiting on you' not in visible(banner) and 'data-needs=\"unknown\"' in banner"
check "the banner names the unclear Mission" \
  "'no recorded stage' in visible(banner) and 'k-2' in visible(banner)"

# ── Repo 4: who the record says each wait belongs to, deferred work, formatting ──
mkrepo "$TMPROOT/owners"
cat >"$data/autopilot.json" <<'JSON'
{"startedAt":1796590000,"scope":["U8","U9"],"questions":{},
 "missions":{"U8":{"id":"r8"},"U9":{"id":"r9"}},"units":{"U8":{"id":"U8"},"U9":{"id":"U9"}}}
JSON
mission r8     '{"id":"r8","stage":"done","type":"feature","title":"Complete unit"}'
mission r8-c   '{"id":"r8-c","stage":"done","type":"bug","parentMission":"r8","title":"Folded fix"}'
mission r9     '{"id":"r9","stage":"done","type":"feature","title":"Unit with deferred work"}'
mission r9-c   '{"id":"r9-c","stage":"done","type":"feature","parentMission":"r9","title":"Delivered child"}'
mission r9-d   '{"id":"r9-d","stage":"schedule","type":"feature","title":"Deferred ticket","awaitingHuman":true,"deferredFrom":{"ticketId":"t-005","fromMission":"r9-c","toMission":"r9-d"}}'
mission cap-v  '{"id":"cap-v","stage":"verify","type":"feature","title":"Re-verify gate","awaitingHuman":true,"humanWaitStartedAt":1796599000}'
mission cap-p  '{"id":"cap-p","stage":"align","type":"feature","title":"Parked PRD","prdPending":true,"created":"2026-12-07T00:46:58Z"}'
mission ech-1  '{"id":"ech-1","stage":"verify","type":"bug","title":"Landing one"}'
mission ech-2  '{"id":"ech-2","stage":"verify","type":"bug","title":"Landing two","humanWaitStartedAt":1796599900}'
printf '%s\n' '{"what":"ech-escalation","ts":1796590001,"why":"quiet","observed":{"progressSeconds":1800,"tickets":{"t-001":{"passed":true}}}}' \
  >"$data/decisions.jsonl"
standup
check "renders (rc=$rc)" "$rc in (0, 2) and bool(page)"

printf '\n== S422r1/1. the headline counts only waits the record gives the captain ==\n'
check "headline: 3 Missions waiting on you (awaitingHuman x2 + prdPending)" \
  "'data-waiting=\"3\"' in banner and '3 Missions waiting on you' in visible(banner)"
check "CONTROL: a captain-gated Mission at Verify still counts as his (cap-v)" \
  "sum(r['waitingOn'] == 'captain' for r in json.loads((data/'standups/latest/standup.json').read_text())['rightNow']['humanWaits']['value']['missions'] if r['mission'] in ('cap-v','cap-p','r9-d')) == 3"
check "ECH landings are shown separately and labelled, not counted as his" \
  "'data-ech-waiting=\"2\"' in banner and '2 landings waiting on the ECH, not on you' in visible(banner)"
check "each wait row names who acts" \
  "main.count('Awaiting a landing — the ECH&#x27;s, not yours') == 2 and main.count('Awaiting a decision — yours') == 3"
check "every wait is still in the table (5 rows)" "main.count('<tr data-mission=') == 5"

printf '\n== S422r1/2. a deferred Mission counts against the unit it came from ==\n'
check "unit U9 holds its deferred Mission (r9-d)" \
  "'data-member=\"r9-d\"' in next(u['body'] for u in units if u['data-unit'] == 'U9')"
check "unit U9: 2 of 3 done, not 100%" \
  "(lambda u: u['meter'].get('data-done') == '2' and u['meter'].get('data-total') == '3' and u['meter'].get('data-pct') == '66')(next(u for u in units if u['data-unit'] == 'U9'))"
check "CONTROL: a genuinely complete unit still reads 100% (U8, 2 of 2)" \
  "(lambda u: u['meter'].get('data-pct') == '100' and '2 of 2 done' in u['text'])(next(u for u in units if u['data-unit'] == 'U8'))"

printf '\n== S422r1/4. collapsed payloads keep the human formatting ==\n'
check "seconds read as a duration (30m 0s), not 1800" \
  "'Progress time: <span data-duration>30m 0s</span>' in main and 'Progress seconds' not in main"
check "booleans read Yes, not true" "'Passed: Yes' in main and ': true' not in main"
check "ids used as keys stay verbatim" "'t-001:' in main"
check "and it stays collapsed, without field rows" \
  "'30m 0s' not in visible(main) and page.count('class=\"fields\"') < 10"

# ── Repo 5: a Mission marked done but still flagged awaiting a human ──
printf '\n== S422r1/3b. done-but-flagged is unclear, not all-clear ==\n'
mkrepo "$TMPROOT/flagged"
printf '{"startedAt":1796590000,"questions":{}}\n' >"$data/autopilot.json"
mission f-1 '{"id":"f-1","stage":"done","type":"feature","title":"Done thing"}'
mission f-2 '{"id":"f-2","stage":"done","type":"feature","title":"Done but flagged","awaitingHuman":true}'
standup
check "renders (rc=$rc)" "$rc == 0 and bool(page)"
check "the banner does not claim nothing is waiting" \
  "'Nothing is waiting on you' not in visible(banner) and 'data-needs=\"unknown\"' in banner"
check "the banner names the contradictory Mission" \
  "'marked done but still flagged awaiting a human' in visible(banner) and 'f-2' in visible(banner)"

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
