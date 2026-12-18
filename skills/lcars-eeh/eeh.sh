#!/usr/bin/env bash
#
# lcars eeh — the diagnostic collector behind the global "spin up an LCARS
# debugging EEH anywhere" skill.
#
# The captain is OFF in some other repo (groutwork, a game, …) driving a Mission,
# and LCARS itself misbehaves. They run `lcars eeh` right there. This script
# prints ONE brief that orients a fresh debugging session:
#
#   1. WHERE the LCARS source lives + its git state — the code we will fix.
#   2. Whether the INSTALLED skills actually point at that checkout — so a fix
#      the captain makes is the code that actually runs (the #1 live-debug trap).
#   3. The CURRENT repo's Mission state — config + each mission's stage, status,
#      and the last few events (the failing breadcrumb that triggered this).
#   4. Pointers to the source-of-truth docs + the build contract the EEH obeys.
#
# It is READ-ONLY: it scans and prints, changing nothing. SKILL.md tells the
# EEH what to do with the brief.
#
# Dependencies are env-injected so tests can stub them and never touch the real
# home dirs:
#   LCARS_REPO          the LCARS checkout to debug (default: resolved from this
#                       script's real path — works through the install symlink)
#   GIT_BIN             git binary                  (default: git)
#   LCARS_EEH_CWD     repo to inspect for missions (default: $PWD)
#   LCARS_SKILLS_DEST   Claude Code's skill farm     (default: $HOME/.claude/skills)
#   LCARS_COPILOT_PLUGINS_DIR  Copilot's plugin farm (default:
#                       $HOME/.copilot/installed-plugins/_direct)
#   LCARS_CLAUDE_BIN / LCARS_COPILOT_BIN  the "is that CLI installed?" probes
#
# TWO FARMS, NOT ONE (S277). `install.sh` populates a per-skill symlink farm for
# Claude Code AND a single plugin symlink for Copilot. Reading only the Claude
# one made this brief tell a Copilot-only captain "LCARS skills are not installed
# here — run ./install.sh" while they were installed, at the other mount. Each
# farm is now reported separately, and a farm belonging to a CLI that is not
# installed is "nothing to check", not a fault.
set -uo pipefail

GIT_BIN="${GIT_BIN:-git}"
CWD="${LCARS_EEH_CWD:-$PWD}"
# Remember whether the caller NAMED a farm before defaulting: an explicitly set
# dest is a farm the caller wants judged, installed CLI or not.
SKILLS_DEST_EXPLICIT=0; [ -n "${LCARS_SKILLS_DEST:-}" ] && SKILLS_DEST_EXPLICIT=1
SKILLS_DEST="${LCARS_SKILLS_DEST:-$HOME/.claude/skills}"
AGENTS_DEST="${LCARS_AGENTS_DEST:-${LCARS_INSTALL_PREFIX:+$LCARS_INSTALL_PREFIX/claude-agents}}"
AGENTS_DEST="${AGENTS_DEST:-$HOME/.claude/agents}"
COPILOT_PLUGINS_DIR="${LCARS_COPILOT_PLUGINS_DIR:-$HOME/.copilot/installed-plugins/_direct}"
CLAUDE_BIN="${LCARS_CLAUDE_BIN:-claude}"
COPILOT_BIN="${LCARS_COPILOT_BIN:-copilot}"

# --- locate the LCARS checkout --------------------------------------------
# This script ships at <repo>/skills/lcars-eeh/eeh.sh but is invoked through
# the install symlink (~/.claude/skills/lcars-eeh -> <repo>/skills/lcars-eeh).
# `pwd -P` resolves that symlinked dir to its PHYSICAL path, so ../.. lands on
# the real checkout no matter how it was called. An explicit LCARS_REPO wins.
SELF="${BASH_SOURCE[0]}"
SCRIPT_DIR="$(cd "$(dirname "$SELF")" && pwd -P)"
if [ "${1:-}" = probe ]; then
  shift
  exec "${LCARS_PYTHON_BIN:-python3}" -B "$SCRIPT_DIR/probe.py" "$@"
fi
DEFAULT_REPO="$(cd "$SCRIPT_DIR/../.." 2>/dev/null && pwd -P)"
REPO="${LCARS_REPO:-$DEFAULT_REPO}"

# --- `lcars-eeh docs <name>` --------------------------------------------
# A PATH launcher cannot be read, and the two CLIs mount this skill at different
# absolute paths (~/.claude/skills/lcars-eeh for Claude Code,
# ~/.copilot/installed-plugins/_direct/lcars/skills/lcars-eeh for Copilot), so
# NO literal path can be written in the prose that resolves on both machines.
# This subcommand is the mount-independent way to reach the documents the prose
# tells the model to READ: it resolves them beside this script, whichever mount
# the script was invoked through (SCRIPT_DIR is already the PHYSICAL dir).
#   lcars-eeh docs                 list the documents
#   lcars-eeh docs orchestration   print ORCHESTRATION.md
#   lcars-eeh docs --path ech        print its absolute path only
#   lcars-eeh docs ech-verify      print ONE PART of the playbook
#
# --- THE PLAYBOOK IS ALSO READABLE IN PARTS, BY READER AND MOMENT --------
# HOLOGRAM-COMMAND-MODE.md is 1,512 lines, and a supervisor used to read all of
# them to learn the one thing it needed at the moment it needed it. The parts
# below cut it by READER AND MOMENT — what you need at preflight, at intake,
# while driving, at the verify gate, at land, while waiting, and when you report
# — so a seat standing at the gate can ask for the gate.
#
# IT IS A PARTITION, NOT A COPY, AND THE FILE IS NEVER EDITED. The parts are
# consecutive byte ranges of the ONE file, anchored to headings it already has,
# so THE PARTS CONCATENATED IN ORDER ARE BYTE-IDENTICAL TO IT — by construction,
# and asserted in tests/lcars-eeh.test.sh against a pinned sha256. That matters
# for two reasons:
#   1. THE REASONS SURVIVE. Most of those 1,512 lines are the REASON behind a
#      rule, and a rule without its reason gets undone here — with named
#      sessions as the evidence. A split that moves no bytes cannot lose one.
#   2. EVERY EXISTING READER STILL READS. Around twenty tracked readers grep the
#      playbook by its path, and two tracked guards (tests/delegation.test.sh
#      D10 and S354/10) exist precisely to fail if a line is removed from it or
#      the file is touched at all. Seven new files would have tripped both; a
#      resolver partition trips neither, and `docs ech` still prints the whole.
# Anchors are matched as WHOLE LINES and each appears exactly once, so renaming
# a part's heading breaks the part loudly rather than silently re-cutting it.
if [ "${1:-}" = "docs" ]; then
  shift
  want_path=0
  part_of=0
  # --part-of <a WHOLE line of the playbook> -> the name of the part that serves
  # it. THIS IS WHY ech.sh KEEPS NO MAPPING OF ITS OWN: the driver already knows
  # the heading it is citing, and asking here derives the part from the manifest
  # below. A second copy of that mapping in the driver is how the two drift, and
  # the drift would be silent — the driver would go on naming a part that moved.
  #
  # THE ARMS STAY ON ONE LINE, and that is load-bearing: `tests/lib/doc_claims.py`
  # models which flags this subcommand accepts by matching the literal
  # `in --path|-p)` in this source, so breaking the `case` across lines made it
  # read `docs` as taking NO flags and failed every `lcars-eeh docs --path`
  # written in DELEGATION.md and ORCHESTRATION.md. Measured, not predicted.
  case "${1:-}" in --path|-p) want_path=1; shift ;; --part-of) part_of=1; shift ;; esac
  name="${1:-}"
  # WHERE THE intake->drive CUT GOES, AND WHY IT IS § 4a AND NOT § 5. A seat
  # about to drive needs **Do not re-sequence stages yourself** — and that rule
  # lives in § 5's opening paragraph with no argument behind it. Its argument is
  # § 4a: the captain's 2026-10-13 ruling, the measured S291 evidence (five
  # worker-fence breaches in one run, across both engines) and the DO / DO-NOT
  # list. Anchored at § 5 this part served the rule and left the reason 427
  # lines away in `ech-intake`, which is the ONE failure mode this whole split
  # exists to avoid. THE AUTHOR'S OWN TYPOGRAPHY AGREES: every section break in
  # the playbook is marked with a `---`, and with the anchor at § 5 this was the
  # only cut of the six that did not land on one — it fell directly after § 4a's
  # closing blockquote, mid-block. At § 4a all six land on a break.
  # <part-name>\t<the WHOLE LINE in the playbook that opens it>, in document
  # order. Exhaustive: part N runs to the line before part N+1's anchor, and the
  # last part runs to EOF, which is what makes the concatenation the whole file.
  hcm_manifest() {
    cat <<'HCM_PARTS'
ech-preflight	# HOLOGRAM-COMMAND-MODE.md — how to run LCARS *for* the captain
ech-intake	## 1. The alignment round — one batch of questions, then walk away
ech-drive	## 4a. Drive through the HUMAN interfaces — never hand-step the stage machine
ech-verify	## 6. The Verify gate — Number One, then the live check
ech-land	## 7. Land it — approve, then the hygiene that always follows
ech-wait	## 8. Waiting, two missions at a time, and the crontab heartbeat
ech-supervise	## 8a. Top-ECH supervision and recovery ladder — wrong engine, repaired cause, human gates
ech-report	## 9. The interrupt budget — what actually reaches the captain
HCM_PARTS
  }
  hcm_part_names() { hcm_manifest | cut -f1 | tr '\n' ' ' | sed 's/ $//'; }
  hcm_is_part()    { hcm_manifest | cut -f1 | grep -qxF "$1"; }
  hcm_part_of() { # <a whole line of the playbook> -> the part serving it
    # The LAST anchor at or above the line wins, which is exactly the partition
    # the printer walks, so the two can never disagree. Whole-line equality, for
    # the same reason `hcm_print_part` uses it: an anchor carries `.`, `*` and
    # `—`, and a regex over those matches lines it was never meant to.
    awk -F'\t' -v target="$1" '
      NR == FNR { n += 1; pname[n] = $1; anchor[n] = $2; next }
      { for (i = 1; i <= n; i++) if ($0 == anchor[i]) cur = pname[i]
        if ($0 == target && cur != "") { print cur; found = 1; exit } }
      END { if (!found) exit 1 }
    ' <(hcm_manifest) "$SCRIPT_DIR/HOLOGRAM-COMMAND-MODE.md"
  }
  hcm_print_part() { # <part-name> -> that part's bytes, on stdout
    local start end
    start="$(hcm_manifest | awk -F'\t' -v n="$1" '$1 == n { print $2; exit }')"
    end="$(hcm_manifest | awk -F'\t' -v n="$1" 'f { print $2; exit } $1 == n { f = 1 }')"
    [ -n "$start" ] || return 1
    # Whole-line equality, not a regex: an anchor carries `.`, `*` and `—`, and
    # a regex over those would match lines it was never meant to.
    awk -v s="$start" -v e="$end" '
      on == 0 { if ($0 == s) { on = 1; print } ; next }
      e != "" && $0 == e { exit }
      { print }
    ' "$SCRIPT_DIR/HOLOGRAM-COMMAND-MODE.md"
  }

  if [ "$part_of" -eq 1 ]; then
    if [ -z "$name" ] || ! hcm_part_of "$name"; then
      echo "lcars eeh: --part-of needs a WHOLE heading line from the playbook; '${name}' is not one of its lines." >&2
      echo "  parts: $(hcm_part_names)" >&2
      exit 1
    fi
    exit 0
  fi

  resolve_doc() { # <name> -> filename beside this script, or empty
    case "$1" in
      orchestration|ORCHESTRATION|ORCHESTRATION.md) printf 'ORCHESTRATION.md\n' ;;
      ech|ECH|HOLOGRAM-COMMAND-MODE.md)             printf 'HOLOGRAM-COMMAND-MODE.md\n' ;;
      skill|SKILL|SKILL.md)                         printf 'SKILL.md\n' ;;
      bug-prd|bug-prd.md)                           printf 'bug-prd.md\n' ;;
      delegation|DELEGATION|DELEGATION.md)          printf 'DELEGATION.md\n' ;;
      delegate-brief|delegate-brief.md)             printf 'delegate-brief.md\n' ;;
      *) printf '\n' ;;
    esac
  }
  if [ -z "$name" ]; then
    echo "lcars-eeh docs <name> — print one of this skill's documents."
    echo "  names: orchestration | delegation | ech | skill | bug-prd | delegate-brief"
    # The playbook is 1,512 lines; these are its parts by READER AND MOMENT, so
    # a reader can load the moment it is at instead of the whole file. `ech`
    # still prints all of it, and the parts in this order ARE all of it.
    echo "  parts: $(hcm_part_names)"
    echo "  --path prints the resolved absolute path instead of the contents."
    echo "  --part-of <a WHOLE playbook line> names the part that serves it."
    echo "  resolved from: $SCRIPT_DIR"
    exit 0
  fi
  if hcm_is_part "$name"; then
    # --path on a PART answers with the playbook's own path, truthfully: that is
    # the file the part's bytes live in. A pointer printed here always opens.
    if [ "$want_path" -eq 1 ]; then
      printf '%s\n' "$SCRIPT_DIR/HOLOGRAM-COMMAND-MODE.md"
    else
      hcm_print_part "$name"
    fi
    exit 0
  fi
  file="$(resolve_doc "$name")"
  if [ -z "$file" ] || [ ! -f "$SCRIPT_DIR/$file" ]; then
    {
      echo "lcars eeh: no such document '$name'."
      echo "  names: orchestration | delegation | ech | skill | bug-prd | delegate-brief"
      echo "  parts: $(hcm_part_names)"
    } >&2
    exit 1
  fi
  if [ "$want_path" -eq 1 ]; then printf '%s\n' "$SCRIPT_DIR/$file"; else cat "$SCRIPT_DIR/$file"; fi
  exit 0
fi

if [ "$#" -gt 0 ]; then
  printf "lcars-eeh: unknown subcommand '%s'.\n" "$1" >&2
  printf 'usage: lcars-eeh [docs [<name>] | probe <receipt.json>]\n' >&2
  exit 2
fi

# Validate it really is an LCARS checkout before we point an EEH at it.
is_lcars_checkout() { [ -f "$1/vision.md" ] && [ -f "$1/install.sh" ] && [ -d "$1/skills" ]; }
if ! is_lcars_checkout "$REPO"; then
  {
    echo "lcars eeh: '$REPO' is not an LCARS checkout (no vision.md / install.sh / skills/)."
    echo "  Set LCARS_REPO to your LCARS clone, e.g.:"
    echo "      LCARS_REPO=~/Projects/LCARS lcars eeh"
  } >&2
  exit 1
fi

# --- tiny JSON readers (mirror status.sh) ---------------------------------
# json_str reads the string body up to the closing quote, treating a
# backslash-escaped quote (\") as part of the value rather than its end, and
# decodes the common JSON escapes on the way out. This is not a corner case for
# the EEH: S148 makes every testCommand LCARS seeds QUOTE its $LCARS_TESTS_DIR
# scope, so a correctly-configured config.json ALWAYS carries \" — and the old
# naive [^"]* sed reader printed a TRUNCATED command, i.e. it misreported the
# one value a captain runs the EEH to check. A mission title containing a quote
# truncated the same way. POSIX awk only (no jq, no GNU-isms) so it runs on BSD
# awk; kept byte-identical to skills/lcars-status/status.sh so the two readers
# can never disagree — which is what this comment claimed all along.
# S207 R3 — SAY "UNSET", DON'T PRINT NOTHING. `json_str` returns an empty
# string for a key that is absent, for one set to `null`, and for one genuinely
# set to "" — three different facts, one blank. In this readout that printed
#
#     testCommand:
#
# a bare label with nothing after it, which reads as a rendering bug rather than
# as the answer to the question the EEH is here to answer (why does this repo
# have no test command?). The distinction that matters to a reader is
# "configured" vs "not configured", so that is what it prints. json_str itself
# is untouched: it is a value reader, and this is a RENDERING decision.
cfg_show() { # file key
  local v; v="$(json_str "$1" "$2")"
  if [ -n "$v" ]; then printf '%s' "$v"; else printf '(unset)'; fi
}

json_str() { # file key
  [ -f "$1" ] || return 0
  awk -v k="$2" '
    done { next }
    {
      tok = "\"" k "\""
      p = index($0, tok)
      if (p == 0) next
      rest = substr($0, p + length(tok))
      if (match(rest, /^[ \t]*:[ \t]*"/) == 0) next   # not "key": "…", keep looking
      rest = substr(rest, RLENGTH + 1)                # now at the value body
      out = ""; i = 1; n = length(rest)
      while (i <= n) {
        c = substr(rest, i, 1)
        if (c == "\\") {                              # an escape sequence
          e = substr(rest, i + 1, 1)
          if      (e == "n") out = out "\n"
          else if (e == "t") out = out "\t"
          else               out = out e              # \" \\ \/ … → the bare char
          i += 2; continue
        }
        if (c == "\"") break                          # unescaped quote ends the value
        out = out c; i += 1
      }
      print out; done = 1
    }
  ' "$1" 2>/dev/null
}
json_raw() { sed -n "s/.*\"$2\"[[:space:]]*:[[:space:]]*\([^,}\"[:space:]]*\).*/\1/p" "$1" 2>/dev/null | head -1; }

hr() { printf -- '────────────────────────────────────────────────────────\n'; }

# ==========================================================================
# 1) THE LCARS SOURCE — what we will read and fix
# ==========================================================================
# The announcement. It is on STDOUT and stays there: this banner was already on
# stdout before the rename (it read "LCARS BUDDY — ride along…"), so moving it to
# stderr would be a behaviour change, not a rename. What it lacked was the ECH's
# courtesy — an off switch — so `LCARS_EEH_QUIET=1` now silences it for a human
# in a loop who is tired of reading it. A VALUE check, not a presence check:
# `=0` means "not quiet", the same idiom `LCARS_BASE_QUIET` uses.
if [ "${LCARS_EEH_QUIET:-0}" != "1" ]; then
  hr
  echo "LCARS EEH — the Emergency Engineering Hologram. Please state the nature of the engineering emergency."
fi
hr
echo "LCARS REPO: $REPO"
branch="$("$GIT_BIN" -C "$REPO" rev-parse --abbrev-ref HEAD 2>/dev/null)"
head="$("$GIT_BIN" -C "$REPO" rev-parse HEAD 2>/dev/null)"
echo "  branch: ${branch:-<unknown>}    HEAD: ${head:0:12}"
dirty="$("$GIT_BIN" -C "$REPO" status --short 2>/dev/null)"
if [ -n "$dirty" ]; then
  echo "  working tree has UNCOMMITTED changes:"
  printf '%s\n' "$dirty" | sed 's/^/    /'
else
  echo "  working tree: clean"
fi
echo "  recent commits:"
"$GIT_BIN" -C "$REPO" log --oneline -3 2>/dev/null | sed 's/^/    /'

# ==========================================================================
# 2) INSTALL SYNC — is the code you'll edit the code that actually runs?
# ==========================================================================
echo
echo "INSTALL SYNC — is the code you would edit the code that runs?"

# Compare the two paths PHYSICALLY and case-INSENSITIVELY. The old check was a
# case-SENSITIVE `case "$target" in "$REPO"/*)` string glob, and that is wrong on
# this machine: APFS is case-insensitive but `pwd -P` preserves the case you
# TYPED, so the install symlink reads /Users/…/Projects/LCARS/… while
# `LCARS_REPO=~/Projects/lcars` (or an EEH invoked through a lowercase path)
# resolves to /Users/…/Projects/lcars — the SAME directory, reported as STALE.
# This is the one line a captain runs the EEH in order to trust, so a false STALE
# sends them to re-install a perfectly good checkout, or teaches them to ignore
# the brief. Resolving both sides through `cd … && pwd -P` also collapses /tmp vs
# /private/tmp and any other symlinked ancestor; lowercasing then makes LCARS vs
# lcars read IN SYNC while a genuinely different checkout still reads STALE.
phys() { # path -> its physical path when it exists, else the path unchanged
  if [ -d "$1" ]; then (cd "$1" 2>/dev/null && pwd -P) || printf '%s\n' "$1"
  else printf '%s\n' "$1"; fi
}
lower() { printf '%s\n' "$1" | tr '[:upper:]' '[:lower:]'; }

# Is Claude Code's farm a thing to judge on THIS machine? A dest the caller
# named explicitly always is; otherwise the farm counts when it exists on disk
# or when the `claude` CLI is installed. On a Copilot-only laptop none of the
# three holds, and the honest answer is "nothing to check" — not the old
# "LCARS skills are not installed here", which was simply false there.
claude_in_scope=0
if [ "$SKILLS_DEST_EXPLICIT" -eq 1 ] || [ -d "$SKILLS_DEST" ]; then
  claude_in_scope=1
elif command -v "$CLAUDE_BIN" >/dev/null 2>&1; then
  claude_in_scope=1
fi

# Judge the verdict on EVERY installed skill, not one probe symlink. The old
# check read `lcars-run` ALONE, so a PARTIAL install — lcars-run linked here
# while the rest still point at another checkout — printed a confident "in sync".
# That is the one line a captain runs the EEH in order to trust before they start
# editing, and half a checkout running the old code is worse than all of it
# running the old code, because only some of their fixes take effect. So: IN SYNC
# only when every installed skill AGREES; when they disagree, say so and NAME one.
#
# DIRECTION IS ONLY HALF THE QUESTION. A verdict that asks only "does what IS
# here point at me?" is silent about what is NOT here: a dest holding a single,
# correctly-linked lcars-run read `in sync. (1 skill(s) checked)` while seventeen
# skills were missing — which is the ledgered defect in its original words ("a
# partial install where lcars-run is linked but others are not reads as fully in
# sync"). The count was printed but compared to NOTHING, so it could not falsify
# anything. The installed set is therefore measured against the skills this
# checkout actually SHIPS, and IN SYNC needs direction AND completeness.
#
# The glob is `lcars*`, not `lcars-*`: the bare one-word `lcars` skill — the verb
# the captain uses most — was globbed straight out, so seventeen lcars-* links
# aimed here plus a bare `lcars` aimed at a DIFFERENT checkout still read
# "in sync. (17 skill(s) checked)" with eighteen skills installed.

# What this checkout SHIPS — the denominator. Every directory under skills/ is a
# skill, the bare `lcars` included.
shipped=""
n_shipped=0
for d in "$REPO"/skills/*/; do
  [ -d "$d" ] || continue
  shipped="$shipped $(basename "$d")"
  n_shipped=$((n_shipped + 1))
done

r_cmp="$(lower "$(phys "$REPO")")"
n_match=0 n_other=0 n_notlink=0
first_other="" first_other_target="" first_notlink=""
installed_names=""
for entry in "$SKILLS_DEST"/lcars*; do
  # A broken symlink fails -e but passes -L, and is still an installed skill.
  [ -L "$entry" ] || [ -e "$entry" ] || continue
  name="$(basename "$entry")"
  if [ ! -L "$entry" ]; then
    n_notlink=$((n_notlink + 1))
    [ -n "$first_notlink" ] || first_notlink="$name"
    # It occupies the slot, so it counts as PRESENT for completeness — the
    # complaint about it is direction (it is not a link at all), not absence.
    installed_names="$installed_names $name"
    continue
  fi
  installed_names="$installed_names $name"
  if [ ! -e "$entry" ]; then
    echo "  DANGLING installed skill: $entry -> $(readlink "$entry")"
    n_other=$((n_other + 1))
    [ -n "$first_other" ] || { first_other="$name"; first_other_target="$(readlink "$entry")"; }
    continue
  fi
  target="$(readlink "$entry")"
  # A relative symlink target is relative to the LINK's directory, not our cwd.
  case "$target" in /*) ;; *) target="$SKILLS_DEST/$target" ;; esac
  t_cmp="$(lower "$(phys "$target")")"
  if [ "$t_cmp" = "$r_cmp" ] || [ "${t_cmp#"$r_cmp"/}" != "$t_cmp" ]; then
    n_match=$((n_match + 1))
  else
    n_other=$((n_other + 1))
    [ -n "$first_other" ] || { first_other="$name"; first_other_target="$target"; }
  fi
done
n_checked=$((n_match + n_other + n_notlink))

# COMPLETENESS: which shipped skills have no slot in the dest at all.
n_missing=0
first_missing=""
for name in $shipped; do
  case " $installed_names " in
    *" $name "*) ;;
    *) n_missing=$((n_missing + 1)); [ -n "$first_missing" ] || first_missing="$name" ;;
  esac
done

if [ "$claude_in_scope" -eq 0 ]; then
  # No farm, no CLI: say so without printing a path that does not exist here.
  echo "  Claude Code: not installed, nothing to check."
elif [ "$n_checked" -eq 0 ]; then
  echo "  Claude Code skills: ABSENT ($SKILLS_DEST)"
  # SCOPED TO THIS FARM, DELIBERATELY (S277 round 1). This line used to read
  # "LCARS skills are not installed here" — an UNSCOPED claim about the machine,
  # printed from a branch that knows about ONE mount. With Claude Code present
  # but its farm empty while Copilot's plugin pointed at this checkout, the brief
  # printed that sentence and then, one line below, "Copilot plugin: IN SYNC" —
  # two adjacent contradictory statements, and the pessimistic one first. The
  # comment at the TOP of this section already recorded that the sentence "was
  # simply false there" and the no-farm branch above was fixed for it; this
  # branch was not. Naming the farm makes the contradiction unconstructible:
  # every sentence here is about $SKILLS_DEST, and the Copilot verdict below is
  # about its own mount, so neither can speak for the other.
  echo "  ⚠ no LCARS skills are linked into Claude Code's farm — run \`./install.sh\` in $REPO."
elif [ "$n_other" -eq 0 ] && [ "$n_notlink" -eq 0 ] && [ "$n_missing" -eq 0 ]; then
  echo "  Claude Code skills: IN SYNC ($SKILLS_DEST)"
  # Unanimous AND complete. The count is printed as a FRACTION so a reader can
  # falsify "in sync" — a verdict from one symlink and a verdict from all
  # eighteen used to read identically.
  echo "  ✓ installed skills point at THIS checkout — in sync. ($n_checked of $n_shipped skills installed)"
elif [ "$n_other" -eq 0 ] && [ "$n_notlink" -eq 0 ]; then
  echo "  Claude Code skills: INCOMPLETE ($SKILLS_DEST)"
  # Every link that IS here is aimed correctly — but skills are MISSING, so this
  # is not a synced install: the absent ones are not running this checkout's code
  # at all, and if they are installed elsewhere on this machine they are running
  # that checkout's.
  echo "  ⚠ installed skills point at THIS checkout, but the install is INCOMPLETE — only $n_checked of $n_shipped skills installed."
  echo "    $n_missing missing, e.g. $first_missing."
  echo "    Run \`./install.sh\` in $REPO so every skill is linked."
elif [ "$n_match" -eq 0 ] && [ "$n_other" -eq 0 ]; then
  echo "  Claude Code skills: NOT A SYMLINK ($SKILLS_DEST)"
  echo "  ⚠ $SKILLS_DEST/$first_notlink exists but is not a symlink — run \`./install.sh\` in $REPO to (re)link."
elif [ "$n_match" -eq 0 ] && [ "$n_notlink" -eq 0 ]; then
  echo "  Claude Code skills: STALE ($SKILLS_DEST)"
  echo "  ⚠ installed skills point ELSEWHERE ($first_other_target) — they are STALE."
  echo "    Run \`./install.sh\` in $REPO so your fixes are what runs."
else
  echo "  Claude Code skills: PARTIAL ($SKILLS_DEST)"
  echo "  ⚠ installed skills DISAGREE — this is a PARTIAL install, not a synced one."
  detail="$n_match point at THIS checkout"
  [ "$n_other" -gt 0 ] && detail="$detail, $n_other point elsewhere"
  [ "$n_notlink" -gt 0 ] && detail="$detail, $n_notlink are not symlinks"
  echo "    of $n_checked skill(s) checked: $detail."
  [ "$n_missing" -gt 0 ] && \
    echo "    and only $n_checked of $n_shipped skills are installed at all ($n_missing missing, e.g. $first_missing)."
  [ -n "$first_other" ] && echo "    e.g. $first_other -> $first_other_target"
  [ -n "$first_notlink" ] && echo "    e.g. $first_notlink is not a symlink"
  echo "    Only SOME of your fixes would take effect. Run \`./install.sh\` in $REPO."
fi

# --- the OTHER farm: Copilot's single plugin symlink ----------------------
# install.sh links <plugins_dir>/lcars -> the REPO ROOT (one link for the whole
# plugin, not one per skill), so the question here is the same one, asked of a
# different mount: does the plugin Copilot loads point at THIS checkout?
# A link that is present is always judged — it is a fact on disk. Only when
# there is no link do we ask whether Copilot is installed at all, using
# install.sh's own rule (its CLI is on PATH).
cop_link="$COPILOT_PLUGINS_DIR/lcars"
if [ -L "$cop_link" ] || [ -e "$cop_link" ]; then
  [ -e "$cop_link" ] || echo "  DANGLING installed plugin: $cop_link -> $(readlink "$cop_link")"
  if [ -L "$cop_link" ]; then
    cop_target="$(readlink "$cop_link")"
    case "$cop_target" in /*) ;; *) cop_target="$COPILOT_PLUGINS_DIR/$cop_target" ;; esac
  else
    cop_target="$cop_link"
  fi
  c_cmp="$(lower "$(phys "$cop_target")")"
  if [ "$c_cmp" = "$r_cmp" ]; then
    echo "  Copilot plugin: IN SYNC ($cop_link -> this checkout)"
  else
    echo "  Copilot plugin: STALE ($cop_link -> $cop_target)"
    echo "  ⚠ Copilot loads a DIFFERENT checkout — run \`./install.sh\` in $REPO."
  fi
elif command -v "$COPILOT_BIN" >/dev/null 2>&1; then
  echo "  Copilot plugin: ABSENT (nothing linked at $cop_link)"
  echo "  ⚠ Copilot is installed but cannot load LCARS — run \`./install.sh\` in $REPO."
else
  echo "  Copilot: not installed, nothing to check."
fi

if [ -d "$AGENTS_DEST" ] || [ -L "$AGENTS_DEST" ] \
    || [ -n "${LCARS_AGENTS_DEST:-}${LCARS_INSTALL_PREFIX:-}" ] \
    || command -v "$CLAUDE_BIN" >/dev/null 2>&1; then
  echo "  AGENT LINKS: $AGENTS_DEST"
  for agent_link in "$AGENTS_DEST"/*; do
    [ -L "$agent_link" ] || continue
    if [ -e "$agent_link" ]; then
      echo "    RESOLVED: $agent_link"
    else
      echo "    DANGLING installed agent: $agent_link -> $(readlink "$agent_link") — reinstall from a durable checkout."
    fi
  done
else
  echo "  Claude Code agents: not installed, nothing to check."
fi

# ==========================================================================
# 3) THE CURRENT REPO — the Mission(s) that triggered this
# ==========================================================================
echo
echo "CURRENT REPO: $CWD"
lcars_dir="$CWD/.git/lcars"
missions_dir="$lcars_dir/missions"
if [ ! -d "$missions_dir" ]; then
  echo "  (not LCARS-initialized — no .git/lcars/missions/ here. That's fine: you"
  echo "   can still debug & fix the LCARS source above. Run \`lcars init\` to drive"
  echo "   a Mission from this repo.)"
else
  (cd "$CWD" && python3 "$SCRIPT_DIR/../lcars-status/merge-health.py" "$missions_dir") \
    || { printf 'LCARS EEH: could not check PR/Mission consistency.\n' >&2; exit 1; }
  cfg="$lcars_dir/config.json"
  if [ -f "$cfg" ]; then
    echo "  config:"
    echo "    testCommand:          $(cfg_show "$cfg" testCommand)"
    echo "    worktreeSetupCommand: $(cfg_show "$cfg" worktreeSetupCommand)"
    echo "    model: $(cfg_show "$cfg" model)    workerBin: $(cfg_show "$cfg" workerBin)"
  fi
  found=0
  for s in "$missions_dir"/*/state.json; do
    [ -f "$s" ] || continue
    found=1
    d="$(dirname "$s")"
    id="$(json_str "$s" id)"
    stage="$(json_str "$s" stage)"
    title="$(json_str "$s" title)"
    paused="$(json_raw "$s" paused)"
    awaiting="$(json_raw "$s" awaitingHuman)"
    worker="$(json_str "$s" workerBin)"
    status=""
    [ "$paused" = "true" ] && [ "$stage" != "done" ] && status="$status ⏸ paused"
    [ "$awaiting" = "true" ] && status="$status ⚠ awaiting-human"
    echo
    echo "  MISSION $id  [stage: $stage]$status"
    [ -n "$title" ] && echo "    title:  $title"
    [ -n "$worker" ] && echo "    engine: $worker"
    if [ -f "$d/events.jsonl" ]; then
      echo "    last events:"
      tail -5 "$d/events.jsonl" 2>/dev/null | sed 's/^/      /'
    fi
  done
  [ "$found" -eq 1 ] || echo "  (initialized, but no missions filed yet.)"
fi

# ==========================================================================
# 4) THE CONTRACT — how the EEH works on LCARS
# ==========================================================================
echo
echo "READ FIRST (source of truth, in $REPO):"
echo "  - CLAUDE.md   the build contract: skills live in skills/<name>/, TDD,"
echo "                ./install.sh symlinks them, fast scoped tests/<name>.test.sh."
echo "  - vision.md   the product design.    - CONTEXT.md  the domain glossary."
echo
# NOT A PATH. This line used to print `~/.claude/skills/lcars-eeh/
# ORCHESTRATION.md`, which is Claude Code's mount and does not exist on a
# Copilot-only machine — and the S277 spike proved a model obeys the path it is
# handed and stops at the error. The command below resolves the file from
# whichever mount this script was invoked through.
echo "HOW A FIX IS RUN: this skill's SKILL.md § 2, which follows ORCHESTRATION.md —"
echo "  print it with \`lcars-eeh docs orchestration\` (or \`bash $REPO/skills/lcars-eeh/eeh.sh docs orchestration\`)."
hr
exit 0
