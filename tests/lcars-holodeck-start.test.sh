#!/usr/bin/env bash
#
# S448 F40/F44 — "a screens round starts and finishes on its own."
#
# `lcars-viewscreen`'s own headless gate (LCARS_VIEWSCREEN_ALLOW_AI, set in
# skills/lcars-viewscreen/viewscreen.sh) is UNTOUCHED by this suite and by the
# fix it proves: it still refuses to start inside an AI session unless that
# one var is set, and this suite's own CONTROL (D-control below) re-proves
# that refusal fires exactly as before.
#
# What is new is `lcars-ech holodeck-start`: it reads a GRANT the captain
# already reviewed and approved — `viewscreen_permit` / `viewscreen_permit_source`
# on the job's own recorded work order (skills/lcars-brief/brief.sh assembles
# them; skills/lcars-eeh/ech.sh records them under workOrder.fields at init)
# — and, ONLY when that recorded grant is exactly `true`, sets
# LCARS_VIEWSCREEN_ALLOW_AI=1 for the ONE viewscreen.sh process it starts.
# Nothing here ever exports that var to a caller's shell, and nothing here
# adds a second bypass: it is the SAME env var the existing gate already reads.
#
# Usage: bash tests/lcars-holodeck-start.test.sh
source "$(dirname "${BASH_SOURCE[0]}")/lib/temp.sh" || exit 1
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ECH="$REPO_ROOT/skills/lcars-eeh/ech.sh"
BRIEF="$REPO_ROOT/skills/lcars-brief/brief.sh"
VIEWSCREEN="$REPO_ROOT/skills/lcars-viewscreen/viewscreen.sh"

pass=0
fail=0
test_temp_dir TMPROOT
STARTED_PIDS=""
cleanup() {
  local p
  for p in $STARTED_PIDS; do
    kill "$p" 2>/dev/null
    wait "$p" 2>/dev/null
  done
  test_cleanup "$TMPROOT"
}
trap cleanup EXIT

ok()  { printf '  PASS %s\n' "$1"; pass=$((pass + 1)); }
bad() { printf '  FAIL %s (%s)\n' "$1" "$2"; fail=$((fail + 1)); }
check() { if eval "$2"; then ok "$1"; else bad "$1" "$2"; fi; }

free_port() {
  python3 - <<'PY'
import socket
s = socket.socket()
s.bind(("127.0.0.1", 0))
print(s.getsockname()[1])
s.close()
PY
}

bound_within() { # <port> <secs>
  python3 - "$1" "$2" <<'PY'
import socket, sys, time
port, secs = int(sys.argv[1]), float(sys.argv[2])
deadline = time.time() + secs
while time.time() < deadline:
    s = socket.socket(); s.settimeout(0.4)
    try:
        s.connect(("127.0.0.1", port)); sys.exit(0)
    except Exception:
        time.sleep(0.2)
    finally:
        s.close()
sys.exit(1)
PY
}

# new_job <dir> — a bare git repo with a product.md and nothing else.
new_job() {
  local dir="$1"
  mkdir -p "$dir"
  git init -q -b main "$dir"
  git -C "$dir" config user.email t@example.com
  git -C "$dir" config user.name Tester
  cat >"$dir/product.md" <<'MD'
# Two screens

## Editor
A notes editor screen.

## Second screen
A settings screen.

## Testing
Scoped tests <= 20 seconds.

## Safety
Never overwrite an existing note.

## Acceptance
Create and reload a note offline.
MD
  git -C "$dir" add product.md
  git -C "$dir" commit -qm seed
}

# fields_json <dir> <permit-true|permit-false|permit-absent> -> path
write_fields() {
  local dir="$1" mode="$2" out="$TMPROOT/fields-$mode-$$.json"
  "$PY_BIN" - "$dir" "$mode" "$out" <<'PY'
import json, sys
dir_, mode, out = sys.argv[1:4]
fields = {
    "spec": {"location": "product.md", "source": "product.md"},
    "slice": "Two screens round",
    "repo": {"mode": "existing", "name": "job", "path": dir_},
    "presence": "away",
    "working_hours": "Mon-Fri 09:00-17:00 America/Los_Angeles",
    "merge_policy": "wait",
    "ceiling_policy": "ask",
    "cadence": "30 minutes",
    "engines": {"orchestrator": "claude", "workers": "copilot"},
    "number_one": "off",
    "report": {"destination": "file"},
    "chunks": [
        {"id": "screen1", "title": "Editor screen", "depends_on": [],
         "source": "product.md#editor", "ui": True, "ui_source": "product.md#editor"},
        {"id": "screen2", "title": "Settings screen", "depends_on": ["screen1"],
         "source": "product.md#second-screen", "ui": True,
         "ui_source": "product.md#second-screen"},
    ],
    "test_budgets": [{"text": "Scoped tests <= 20 seconds.", "source": "product.md#testing"}],
    "guards": [{"text": "Never overwrite an existing note.", "source": "product.md#safety"}],
    "done_when": {"text": "Create and reload a note offline.",
                  "source": "product.md#acceptance"},
}
if mode == "permit-true":
    fields["viewscreen_permit"] = True
    fields["viewscreen_permit_source"] = "captain, approved in this work order"
elif mode == "permit-false":
    fields["viewscreen_permit"] = False
    fields["viewscreen_permit_source"] = "captain declined at brief time"
json.dump(fields, open(out, "w"))
print(out)
PY
}

PY_BIN="${LCARS_PYTHON_BIN:-python3}"

# init_job <dir> <mode> — assemble + init a fresh job, no permit var in env.
init_job() {
  local dir="$1" mode="$2" fields order
  fields="$(write_fields "$dir" "$mode")"
  order="${fields%.json}.work-order.json"
  ( cd "$dir" && env -u LCARS_VIEWSCREEN_ALLOW_AI bash "$BRIEF" assemble "$fields" ) \
    >"$TMPROOT/assemble-$mode.out" 2>"$TMPROOT/assemble-$mode.err"
  if [ "$mode" = permit-absent ]; then
    # S459 F56: `lcars brief` now REFUSES to assemble a ui slice that never
    # answered the permit question, so this shape can no longer come out of
    # the brief at all — which is the point of that session. It is written
    # straight to the record here because what THIS case proves is unchanged
    # and still owed: `init` and `holodeck-start` must keep handling the
    # captain's already-recorded live work orders, which predate the field.
    "$PY_BIN" - "$fields" "$order" <<'PY'
import json, sys
fields = json.load(open(sys.argv[1]))
fields["report"] = dict(fields.get("report", {}), pictures=True, required=True)
json.dump(fields, open(sys.argv[2], "w"), indent=2)
PY
  fi
  env -u LCARS_VIEWSCREEN_ALLOW_AI LCARS_ECH_CWD="$dir" \
    LCARS_LAUNCHAGENTS_DIR="$TMPROOT/launchagents-$mode" \
    bash "$ECH" init --spec product.md --work-order "$order" \
      --scope screen1,screen2 >"$TMPROOT/init-$mode.out" 2>&1 || true
  printf '%s' "$order"
}

echo "-- F40/F44: the holodeck permit is a declared, OPTIONAL work-order field --"

# ---------------------------------------------------------------------------
# D-control: the EXISTING guard, untouched. With NO caller env var, inside a
# simulated AI session, the bare documented command still exits 3 and binds
# NOTHING — this is the fault AS THE CAPTAIN HIT IT, unchanged by this fix.
# ---------------------------------------------------------------------------
CPORT="$(free_port)"
cout="$(env -u LCARS_VIEWSCREEN_ALLOW_AI CLAUDECODE=1 bash "$VIEWSCREEN" --port "$CPORT" 2>&1)"
crc=$?
check "D-control. bare lcars-viewscreen inside an AI session with no permit var exits 3" \
  "[ $crc -eq 3 ]"
check "D-control. …and binds nothing" \
  "! bound_within $CPORT 2"
check "D-control. …and names the SAME bypass var the fix also uses (no second one)" \
  "printf '%s' \"\$cout\" | grep -qF 'LCARS_VIEWSCREEN_ALLOW_AI=1'"

# ---------------------------------------------------------------------------
# No work order at all.
# ---------------------------------------------------------------------------
NOWO="$TMPROOT/job-nowo"
new_job "$NOWO"
NPORT="$(free_port)"
nout="$(env -u LCARS_VIEWSCREEN_ALLOW_AI LCARS_ECH_CWD="$NOWO" bash "$ECH" holodeck-start -- --port "$NPORT" 2>&1)"
nrc=$?
check "no work order at all: holodeck-start refuses (nonzero)" "[ $nrc -ne 0 ]"
check "  …and names the remedy (run init first)" \
  "printf '%s' \"\$nout\" | grep -qF 'init'"
check "  …and binds nothing" "! bound_within $NPORT 2"

# ---------------------------------------------------------------------------
# Work order recorded, but viewscreen_permit absent — the EXISTING shape.
# This is the regression guard for every one of the captain's live work
# orders, which predate this field entirely.
# ---------------------------------------------------------------------------
ABSENT="$TMPROOT/job-absent"
new_job "$ABSENT"
order_absent="$(init_job "$ABSENT" permit-absent)"
check "init (existing shape): S459 F56 — lcars brief REFUSES to assemble a ui slice with no permit answer, and says why" \
  "[ ! -s '$TMPROOT/assemble-permit-absent.out' ] \
   && grep -qF 'chunks build UI' '$TMPROOT/assemble-permit-absent.err' \
   && grep -qF 'can never be added once the run has started' '$TMPROOT/assemble-permit-absent.err'"
check "init (existing shape): autopilot.json recorded, viewscreen_permit absent" \
  "[ \"\$(python3 -c 'import json;print(json.load(open(\"$ABSENT/.git/lcars/autopilot.json\"))[\"workOrder\"][\"fields\"].get(\"viewscreen_permit\"))')\" = 'None' ]"
APORT="$(free_port)"
aout="$(env -u LCARS_VIEWSCREEN_ALLOW_AI LCARS_ECH_CWD="$ABSENT" bash "$ECH" holodeck-start -- --port "$APORT" 2>&1)"
arc=$?
check "existing-shape work order (no permit key): holodeck-start refuses (nonzero)" "[ $arc -ne 0 ]"
check "  …found: <absent> is named" "printf '%s' \"\$aout\" | grep -qF '<absent>'"
check "  …binds nothing" "! bound_within $APORT 2"

# ---------------------------------------------------------------------------
# Work order recorded with viewscreen_permit: false — explicit withholding.
# ---------------------------------------------------------------------------
DENY="$TMPROOT/job-deny"
new_job "$DENY"
order_deny="$(init_job "$DENY" permit-false)"
check "init (withheld): assembled text says WITHHELD, not GRANTED" \
  "grep -qF 'Viewscreen permit: WITHHELD' '$TMPROOT/assemble-permit-false.out' && ! grep -qF 'GRANTED' '$TMPROOT/assemble-permit-false.out'"
DPORT="$(free_port)"
dout="$(env -u LCARS_VIEWSCREEN_ALLOW_AI LCARS_ECH_CWD="$DENY" bash "$ECH" holodeck-start -- --port "$DPORT" 2>&1)"
drc=$?
check "viewscreen_permit:false: holodeck-start refuses (nonzero)" "[ $drc -ne 0 ]"
check "  …binds nothing" "! bound_within $DPORT 2"

# ---------------------------------------------------------------------------
# THE FIX: viewscreen_permit: true, granted in the work order the captain
# reviewed, and NO permit variable anywhere in the caller's environment —
# init through to a real bound holodeck daemon.
# ---------------------------------------------------------------------------
GRANT="$TMPROOT/job-grant"
new_job "$GRANT"
order_grant="$(init_job "$GRANT" permit-true)"
check "init (granted): assembled text says GRANTED, cites the source, names holodeck-start" \
  "grep -qF 'Viewscreen permit: GRANTED for this work order only [source: captain, approved in this work order]' '$TMPROOT/assemble-permit-true.out' && grep -qF 'holodeck-start' '$TMPROOT/assemble-permit-true.out'"
check "init (granted): autopilot.json's recorded work order carries the grant" \
  "[ \"\$(python3 -c 'import json;print(json.load(open(\"$GRANT/.git/lcars/autopilot.json\"))[\"workOrder\"][\"fields\"][\"viewscreen_permit\"])')\" = 'True' ]"
check "init (granted): both ui:true chunks are on the record (the two-chunk screens round)" \
  "[ \"\$(python3 -c 'import json;d=json.load(open(\"$GRANT/.git/lcars/autopilot.json\"))[\"workOrder\"][\"fields\"][\"chunks\"];print([c[\"ui\"] for c in d])')\" = '[True, True]' ]"

GPORT="$(free_port)"
gout="$(env -u LCARS_VIEWSCREEN_ALLOW_AI LCARS_ECH_CWD="$GRANT" LCARS_SERVE_NO_OPEN=1 \
  LCARS_HOLODECK_HANDOFF_CHECK=0 bash "$ECH" holodeck-start -- --port "$GPORT" 2>&1)"
grc=$?
check "GRANTED: holodeck-start exits 0" "[ $grc -eq 0 ]"
check "  …says GRANTED and names the work order id" \
  "printf '%s' \"\$gout\" | grep -qF 'viewscreen permit: GRANTED by work order'"
check "  …never tells the CALLER to export the bypass var itself" \
  "! printf '%s' \"\$gout\" | grep -qE 'export LCARS_VIEWSCREEN_ALLOW_AI|LCARS_VIEWSCREEN_ALLOW_AI=1 lcars-viewscreen'"
GPID="$(printf '%s' "$gout" | sed -n 's/^HOLODECK: pid=\([0-9]*\).*/\1/p')"
[ -n "$GPID" ] && STARTED_PIDS="$STARTED_PIDS $GPID"
check "  …a real pid was printed" "[ -n '$GPID' ]"
check "  …and the daemon actually BINDS the port, with no permit var in this shell" \
  "bound_within $GPORT 10"
check "  …and it is reachable (GET /api/board answers)" \
  "curl -s -m 5 'http://127.0.0.1:$GPORT/api/board' | grep -qF '\"stages\"'"
check "  …decisions.jsonl records the grant's use" \
  "grep -qF 'viewscreen-permit-start' '$GRANT/.git/lcars/decisions.jsonl'"
check "  …recorded ledger entry cites the SAME work order id this job minted" \
  "python3 -c \"
import json
rows=[json.loads(l) for l in open('$GRANT/.git/lcars/decisions.jsonl')]
wo=json.load(open('$GRANT/.git/lcars/autopilot.json'))['workOrder']['id']
import sys
sys.exit(0 if any(r.get('kind')=='viewscreen-permit-start' and r.get('workOrder')==wo for r in rows) else 1)
\""
check "  …LCARS_VIEWSCREEN_ALLOW_AI was never set in THIS shell (only in the child)" \
  "[ -z \"\${LCARS_VIEWSCREEN_ALLOW_AI:-}\" ]"

# CONTROL for the granted case: the SAME job, same port family, but calling
# viewscreen.sh bypassed around holodeck-start (as if the guard had been
# weakened) must NOT be how this works — holodeck-start is a wrapper, not a
# rewritten gate. Prove the gate still fires for a raw call even with a valid
# grant recorded, when nobody routes through holodeck-start to use it.
RPORT="$(free_port)"
rout="$(env -u LCARS_VIEWSCREEN_ALLOW_AI LCARS_ECH_CWD="$GRANT" CLAUDECODE=1 bash "$VIEWSCREEN" --port "$RPORT" 2>&1)"
rrc=$?
check "CONTROL: a granted work order does NOT widen the raw guard itself" \
  "[ $rrc -eq 3 ] && ! bound_within $RPORT 2"

echo
printf 'lcars holodeck-start: %d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
