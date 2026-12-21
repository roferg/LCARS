#!/bin/bash
# S439 differential, v2. Behavioural where it matters; source probes LABELLED.
# Usage: differential2.sh <worktree> <label>
WT="$1"; LABEL="$2"
PREFIX="$WT/.install"; SK="$PREFIX/claude-skills"
export LCARS_INSTALL_PREFIX="$PREFIX" LCARS_RUN_BIN="$SK/lcars-run/run.sh" PATH="$PREFIX/bin:$PATH"
say(){ printf '%-4s %-4s %-9s %s\n' "$LABEL" "$1" "$2" "$3"; }

# ---- shared disposable repo with a REAL opened run ----
T=$(mktemp -d); cd "$T" || exit 9
git init -q .; git commit -q --allow-empty -m base
git remote add origin https://example.invalid/t.git
mkdir -p docs bin; echo '<html>spec</html>' > docs/spec.html
printf '#!/bin/sh\nexit 0\n' > bin/launchctl; printf '#!/bin/sh\nexit 0\n' > bin/crontab; chmod +x bin/*
python3 - "$T" <<'PY'
import json,sys,pathlib
s=json.load(open('/Users/roganferguson/Projects/runway/.git/lcars/ui-pass-fields.work-order.json'))
s['report']={'destination':'file','pictures':False,'required':False}
s['repo']={'mode':'existing','name':'t','path':sys.argv[1]}
s['projects_dir']=str(pathlib.Path(sys.argv[1]).parent)
s['slice']="Capstone probe: the run must identify itself."
json.dump(s,open(sys.argv[1]+'/wo.json','w'),indent=2)
PY
export LCARS_LAUNCHAGENTS_DIR="$T/.agents" LCARS_LAUNCHCTL_BIN="$T/bin/launchctl" LCARS_CRONTAB_BIN="$T/bin/crontab"
mkdir -p "$T/.agents"
lcars-ech init --spec docs/spec.html --work-order wo.json --force >"$T/init.out" 2>&1
if grep -qi 'was NOT overwritten' "$T/init.out"; then
  say SKIP RIG "no run opened — every probe below would be meaningless"; cd /; rm -rf "$T"; exit 8
fi

# ---- A (S434) BEHAVIOURAL: a reasoned yes must let preflight proceed ----
QID=$(python3 -c "
import json
d=json.load(open('$T/.git/lcars/autopilot.json')); q=d.get('questions') or {}
hit=[k for k,v in q.items() if 'assess' in (str(v.get('why',''))+str(v.get('what',''))).lower()]
print(hit[0] if hit else '')" 2>/dev/null)
if [ -n "$QID" ]; then
  lcars-ech answered "$QID" "yes - proceed, granted in advance by the captain." >/dev/null 2>&1
  lcars-ech preflight >"$T/pf.out" 2>&1; PF=$?
  CLEAN=$(sed -E 's/\x1b\[[0-9;]*m//g' "$T/pf.out")
  if printf '%s' "$CLEAN" | grep -qi 'not a yes, so this run stays stopped'; then
    say FAIL A/434 "reasoned yes WEDGES the run (exit $PF)"
  elif printf '%s' "$CLEAN" | grep -qi 'Assessment accepted'; then
    say PASS A/434 "reasoned yes ACCEPTED by the assessment gate"
  else
    say SKIP A/434 "assessment gate not reached (exit $PF) — probe inconclusive"
  fi
else
  say SKIP A/434 "no preflight question was raised"
fi

# ---- C (S435) BEHAVIOURAL: real clock write refused, HOME redirected ----
H=$(mktemp -d); mkdir -p "$H/Library"
OUT=$(env -u LCARS_LAUNCHAGENTS_DIR -u LCARS_ALLOW_REAL_CLOCK_INSTALL HOME="$H" \
      python3 "$SK/lcars-eeh/heartbeat-clock.py" install launchagent "$T/.git/lcars" \
              "$T/.git/lcars/autopilot.json" "" 2>&1); Crc=$?
if [ -e "$H/Library/LaunchAgents" ]; then say FAIL C/435 "WROTE a real LaunchAgent with no permit"
elif printf '%s' "$OUT" | grep -qi 'refus'; then say PASS C/435 "refused by the guard, rc=$Crc"
else say FAIL C/435 "no write and no refusal — rc=$Crc: $(printf '%s' "$OUT" | head -1 | cut -c1-54)"; fi
rm -rf "$H"

# ---- E (S437) BEHAVIOURAL: the minted report must identify its run ----
bash "$SK/lcars-standup/standup.sh" --run >"$T/su.out" 2>&1
S=$(ls -dt "$T"/.git/lcars/standups/2026* 2>/dev/null | head -1)
IDV=$(python3 -c "
import json;d=json.load(open('$S/standup.json'));print(d.get('identity',{}).get('value',''))" 2>/dev/null)
case "$IDV" in
  run:*) say PASS E/437 "report identity is '$IDV'";;
  "")    say FAIL E/437 "no identity in the minted report";;
  *)     say FAIL E/437 "identity is '$IDV' — same on every report";;
esac

# ---- B, D, F: SOURCE probes, labelled as such ----
grep -q 'record questions\.' "$SK/lcars-eeh/ech.sh" 2>/dev/null \
  && say PASS B/434src "stop names the remedy that works" \
  || say FAIL B/434src "stop names 'answered', which a closed question refuses"
grep -q -- '--issue' "$SK/lcars-file/file.sh" 2>/dev/null \
  && say PASS D/436src "file --issue exists" \
  || say FAIL D/436src "no --issue: a filed issue must be duplicated"
grep -q 'engine != "claude"' "$SK/lcars-standup/publish.py" 2>/dev/null \
  && say FAIL F/438src "publishing gated on a Claude orchestrator" \
  || say PASS F/438src "publishing gated on a publisher, not an engine"
cd /; rm -rf "$T"
