#!/usr/bin/env bash
#
# tests/brief-counts.test.sh — F47/F9: the delegate gets the brief the ECH
# wrote, not one with its acceptance criteria's numbers removed.
#
# (skill source: skills/lcars-eeh/brief-counts.py `prose()`)
#
# THE BUG, MEASURED LIVE (2026-12-21). Delegate seat d32's minted BRIEF.md
# rendered the ECH's recorded tier reason as "undetermined mission,
# undetermined stylesheet, undetermined delegate". `prose(text, recorded=True)`
# decided whether to mask a LINE by whether the line MENTIONS an inventory noun
# (missions?|children|child|tickets?|backlog|rollback entries) — not by whether
# a given NUMBER on that line is bound to one. A tier reason that merely
# mentions "mission" anywhere on the line had every quantity on it destroyed,
# including "one stylesheet" and "one delegate", which were never Mission
# inventory at all. That is why F9 came back after an earlier fix narrowed the
# blast radius (matching fewer nouns) without changing the category error
# (deciding by co-occurrence instead of adjacency).
#
# THE FIX is adjacency: mask a quantity only when it is syntactically BOUND to
# the inventory noun it counts ("3 missions", "twelve tickets", "five child
# Missions"), never merely because the noun occurs elsewhere on the same line.
#
# Fast and SOURCE-ONLY: a direct pipe through brief-counts.py, no mission
# fixtures, no git repo, no worker spend. For the BEHAVIOURAL proof (a real
# `tier` + `delegate` mint through ech.sh, diffed by identifier) see the
# session's implementor report; that is not re-run here because
# tests/delegation.test.sh (the suite that exercises `delegate` end to end)
# measures ~73 minutes per run and this file's job is to be the fast, scoped
# control on the exact regex that broke twice.
#
# Usage: bash tests/brief-counts.test.sh
set -uo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$DIR/.." && pwd)"
PY="${LCARS_PYTHON_BIN:-python3}"
SCRIPT="$REPO_ROOT/skills/lcars-eeh/brief-counts.py"

pass=0
fail=0
ok()  { printf '  \033[32mPASS\033[0m %s\n' "$1"; pass=$((pass + 1)); }
bad() { printf '  \033[31mFAIL\033[0m %s\n' "$1"; fail=$((fail + 1)); }

# recorded <text> — runs the RECORDED branch (tierWhy/estimateShown's path).
recorded() { printf '%s' "$1" | "$PY" "$SCRIPT" --recorded-prose; }
# unrecorded <text> — the chunk-goal / captain-PRD-prose branch.
unrecorded() { printf '%s' "$1" | "$PY" "$SCRIPT" --prose; }

check() {
  local name="$1" got="$2" want="$3"
  if [ "$got" = "$want" ]; then
    ok "$name"
  else
    bad "$name — got: [$got] want: [$want]"
  fi
}

# ==========================================================================
# CONTROL 1 (non-negotiable) — the real d32 shape. A recorded tier reason
# mentioning "mission" must not destroy quantities belonging to something
# else on the same line. This is the exact case that shipped broken twice.
# ==========================================================================
d32_src="T0: a single look-only pass over one stylesheet, filed for one mission, handed to one delegate."
d32_got="$(recorded "$d32_src")"
check "F47 ctrl1a: non-inventory quantity (stylesheet) SURVIVES on a line mentioning 'mission'" \
  "$(printf '%s' "$d32_got" | grep -o 'over [a-z]* stylesheet')" \
  "over one stylesheet"
check "F47 ctrl1b: non-inventory quantity (delegate) SURVIVES on a line mentioning 'mission'" \
  "$(printf '%s' "$d32_got" | grep -o 'handed to [a-z]* delegate')" \
  "handed to one delegate"
check "F47 ctrl1c: the genuinely adjacent inventory count (one mission) IS masked" \
  "$(printf '%s' "$d32_got" | grep -o 'for [a-z]* mission')" \
  "for undetermined mission"

# The literal reported shape — a tier reason of exactly the kind d32 shipped
# ("one mission, one stylesheet, one delegate") must not come back as
# "undetermined mission, undetermined stylesheet, undetermined delegate".
literal_src="one mission, one stylesheet, one delegate"
literal_got="$(recorded "$literal_src")"
check "F47 ctrl1d: the literal d32 shape does not wipe every number on the line" \
  "$literal_got" \
  "undetermined mission, one stylesheet, one delegate"

# ==========================================================================
# CONTROL 2 — a genuine inventory count on a recorded line is STILL masked.
# Proves the guard was narrowed to adjacency, not switched off.
# ==========================================================================
check "F47 ctrl2a: '3 missions' is masked" \
  "$(recorded 'Mission count: 3 missions remain open.')" \
  "Mission count: undetermined missions remain open."
check "F47 ctrl2b: 'twelve tickets' is masked" \
  "$(recorded 'Backlog review: twelve tickets await triage.')" \
  "Backlog review: undetermined tickets await triage."
check "F47 ctrl2c: 'five child Missions' (one qualifier word) is masked" \
  "$(recorded 'Division plan: five child Missions opened under this unit.')" \
  "Division plan: undetermined child Missions opened under this unit."

# A richer, mixed line: numerals AND number-words, inventory AND
# non-inventory, in one recorded reason — the shape the real brief carries.
mixed_src="T1: 3 independent failure classes across one stylesheet; this mission has 2 active children but needs five more tickets closed."
mixed_got="$(recorded "$mixed_src")"
mixed_want="T1: 3 independent failure classes across one stylesheet; this mission has undetermined active children but needs undetermined more tickets closed."
check "F47 ctrl2d: mixed recorded line masks only the counts bound to an inventory noun" \
  "$mixed_got" "$mixed_want"

# ==========================================================================
# CONTROL 3 — the UNRECORDED (chunk-goal / captain-prose) path is UNCHANGED:
# every quantity is still masked, inventory or not. This branch must not move.
# ==========================================================================
check "F47 ctrl3: unrecorded prose still masks every quantity, inventory or not" \
  "$(unrecorded "$literal_src")" \
  "undetermined mission, undetermined stylesheet, undetermined delegate"
check "F47 ctrl3b: unrecorded prose still masks a bare non-inventory count" \
  "$(unrecorded 'pnpm test exits 0, with no package skipped.')" \
  "pnpm test exits undetermined, with no package skipped."

printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
