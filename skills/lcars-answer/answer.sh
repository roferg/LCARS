#!/usr/bin/env bash
#
# lcars answer — the inbox. One list of every pending decision across ALL
# Missions, and one place to clear each. It adds NO stage logic; it lists the
# union and delegates each action to a script already built.
#
# The union of "what needs me" is two kinds of card:
#   • an escalation (awaitingHuman): Research >20, a Validate scope change, a
#     Plan-Review stand-off, a blocked Implement ticket — answered by recording
#     a free-form reply (delegate: respond.sh answer).
#   • the Verify gate (stage = verify): ship it (delegate: approve.sh) or send it
#     back with a note (delegate: feedback.sh).
#
# Subcommands:
#   list                          Every pending decision + its actions, followed
#                                 by one shared-policy abandoned-drive tick.
#                                 (the default — bare `lcars answer` lists.)
#   respond  [--mission <sel>] --answer "<text>"
#                                 Record the captain's answer to an escalation.
#   approve  [--mission <sel>]    Ship a Verify card — merge its open PR, mark Done.
#   send-back [--mission <sel>] --feedback "<text>"
#                                 Send a Verify card back to Research with a note.
#
# --mission is optional: with exactly one pending decision the resolver picks it;
# a partial id / title also resolves. Several → the resolver prints a picker.
#
# Dependencies are taken via env so tests can stub them:
#   LCARS_RESPOND_SCRIPT   respond.sh    default: ../lcars-respond/respond.sh
#   LCARS_APPROVE_SCRIPT   approve.sh    default: ../lcars-approve/approve.sh
#   LCARS_FEEDBACK_SCRIPT  feedback.sh   default: ../lcars-feedback/feedback.sh
#   LCARS_RESOLVE_SCRIPT   resolve.sh    default: ../lcars/resolve.sh
#
set -uo pipefail

SELF="${BASH_SOURCE[0]}"
SKILL_DIR="$(cd "$(dirname "$SELF")" && pwd)"
RESOLVE="${LCARS_RESOLVE_SCRIPT:-$SKILL_DIR/../lcars/resolve.sh}"
RESPOND_SCRIPT="${LCARS_RESPOND_SCRIPT:-$SKILL_DIR/../lcars-respond/respond.sh}"
APPROVE_SCRIPT="${LCARS_APPROVE_SCRIPT:-$SKILL_DIR/../lcars-approve/approve.sh}"
FEEDBACK_SCRIPT="${LCARS_FEEDBACK_SCRIPT:-$SKILL_DIR/../lcars-feedback/feedback.sh}"

die() { printf 'lcars answer: %s\n' "$1" >&2; exit 1; }

# --- tiny JSON readers (no jq; same decoding awk as status.sh / respond.sh) --
. "${LCARS_COMMON_LIB:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../lcars-init/lcars-common.sh}" || exit 1
json_raw() { sed -n "s/.*\"$2\"[[:space:]]*:[[:space:]]*\([^,}\"[:space:]]*\).*/\1/p" "$1" | head -1; }

# Read pending.json's questions, one per line (same line-oriented awk as respond.sh).
# S469 FIX ROUND 1 / F71b — AND IT DECODES `\n`, BECAUSE THE EVIDENCE HAS TO BE
# SOMETHING HE CAN READ (the captain's standing rule).
#
# MEASURED. F71b routes the ride-along coverage into this very record — it is
# APPENDED to the questions of the gate already standing, so it arrives in this
# inbox beside the captain's own question, verified end to end. But the coverage
# is a MULTI-LINE string, and this reader decoded only `\"` and `\\`. So what he
# actually saw was ONE long line with literal `\n` escapes in it, and the
# commands inside it (`lcars approve parent`, `lcars feedback …`) were buried
# mid-sentence instead of sitting on their own lines where they can be copied.
# Pre-existing renderer; newly routed through it by this session.
#
# A SINGLE LEFT-TO-RIGHT PASS, NOT A CHAIN OF gsubs. The old chain decoded `\\`
# after `\"`, which is fine for two escapes but cannot be extended: a `gsub` for
# `\n` added to it would also fire on the trailing `n` of a decoded `\\n`
# (JSON for a LITERAL backslash-n), turning text into a line break. The loop
# below consumes each escape exactly once, so `\\n` stays `\n` and only a real
# `\n` becomes a newline.
#
# THE MULTI-LINE SHAPE SURVIVES AS A TAB-MARKED CONTINUATION. Every caller reads
# this one line at a time with `read -r`, so a question that decodes to several
# lines is emitted as its first line plus continuation lines each prefixed with a
# TAB — a marker that cannot be confused with content, because `\t` is NOT
# decoded here and nothing in the record starts with a real tab. Callers render a
# tab-prefixed line as an indented continuation of the bullet above it.
read_questions() { # pending.json
  awk '
    function decode(s,   out, i, c, d, n) {
      out = ""; n = length(s)
      for (i = 1; i <= n; i++) {
        c = substr(s, i, 1)
        if (c == "\\" && i < n) {
          d = substr(s, i + 1, 1)
          if (d == "n")  { out = out "\n"; i++; continue }
          if (d == "\"") { out = out "\""; i++; continue }
          if (d == "\\") { out = out "\\"; i++; continue }
        }
        out = out c
      }
      return out
    }
    /"questions"[[:space:]]*:[[:space:]]*\[/ { inq=1; next }
    inq && /^[[:space:]]*\]/ { inq=0; next }
    inq {
      s=$0; sub(/^[[:space:]]*/,"",s); sub(/[[:space:]]*$/,"",s); sub(/,$/,"",s)
      sub(/^"/,"",s); sub(/"$/,"",s)
      s = decode(s)
      if (s != "") {
        parts = split(s, line, "\n")
        for (k = 1; k <= parts; k++) {
          if (k == 1) print line[k]; else printf "\t%s\n", line[k]
        }
      }
    }' "$1"
}

# ONE BULLET PER QUESTION, AND ITS CONTINUATION LINES INDENTED UNDER IT.
# `read_questions` marks a continuation with a leading TAB (see its header).
print_question_lines() { # indent  bullet-prefix  < lines
  local q
  while IFS= read -r q; do
    case "$q" in
      '') continue ;;
      $'\t'*) printf '%s%s\n' "$1" "${q#	}" ;;
      *)       printf '%s%s\n' "$2" "$q" ;;
    esac
  done
}

locate_missions_dir() {
  local gitdir
  gitdir="$(git rev-parse --git-dir 2>/dev/null)" \
    || die "not inside a git repository — run this from a repo root."
  case "$gitdir" in /*) : ;; *) gitdir="$PWD/$gitdir" ;; esac
  MISSIONS_DIR="$gitdir/lcars/missions"
}

# Resolve a target Mission from the pending set (escalations + verify gates).
# Sets RESOLVED_MID and returns the resolver's rc — it must NOT exit/die here,
# because callers invoke it directly (not in $(...)), so a die/exit 2 inside a
# command substitution would only kill the subshell and let the caller exec the
# delegate with an empty --mission. The caller branches on the return code at the
# top level (see cmd_respond/cmd_approve/cmd_send_back).
#   0 → RESOLVED_MID set;  2 → picker printed to stderr;  3 → "none" printed.
RESOLVED_MID=""
resolve_pending() { # selector(optional)
  local out rc
  out="$(bash "$RESOLVE" --scope pending ${1:+--id "$1"})"; rc=$?
  case "$rc" in
    0) RESOLVED_MID="$out"; return 0 ;;
    2) echo "Several decisions match — pick one with --mission <id>:" >&2
       printf '%s\n' "$out" | while IFS=$'\t' read -r id title stage note; do
         printf '  %s  %s  (%s)\n' "$id" "$title" "$stage" >&2
       done
       return 2 ;;
    *) printf 'lcars answer: no pending decision%s — `lcars answer` to see the inbox.\n' \
         "${1:+ matches \"$1\"}" >&2
       return 3 ;;
  esac
}

# === subcommand: list =======================================================
cmd_list() {
  locate_missions_dir
  if [ ! -d "$MISSIONS_DIR" ]; then
    echo "Inbox empty — nothing is waiting on you."
    exit 0
  fi

  local found=0 s id title stage awaiting issue pend pq q pr_url parent
  python3 "$SKILL_DIR/../lcars-status/merge-health.py" "$MISSIONS_DIR" \
    || die "could not check PR/Mission consistency."
  shopt -s nullglob
  for s in "$MISSIONS_DIR"/*/state.json; do
    id="$(lcars_json_string "$s" id)"; [ -n "$id" ] || id="$(basename "$(dirname "$s")")"
    title="$(lcars_json_string "$s" title)"
    stage="$(lcars_json_string "$s" stage)"
    awaiting="$(json_raw "$s" awaitingHuman)"
    issue="$(json_raw "$s" githubIssue)"
    case "$issue" in ''|null) issue="-" ;; *) issue="#$issue" ;; esac
    pend="$(dirname "$s")/pending.json"

    if [ "$awaiting" = "true" ]; then
      # An escalation. pending.json holds the true in-flight stage + question(s).
      [ -f "$pend" ] && { pq="$(lcars_json_string "$pend" stage)"; [ -n "$pq" ] && stage="$pq"; }
      found=$((found + 1)); [ "$found" -eq 1 ] && echo "LCARS — Inbox (decisions waiting on you)"
      echo
      printf '  %s (%s) — %s, awaiting your answer\n' "$id" "$issue" "${stage:-unknown}"
      printf '    %s\n' "$title"
      if [ -f "$pend" ]; then
        print_question_lines "        " "      • " < <(read_questions "$pend")
      else
        pq="$(lcars_json_string "$s" pendingQuestion)"; [ -n "$pq" ] && echo "      • $pq"
      fi
      # S202 — NUMBER ONE ALREADY LOOKED AT THIS ONE. When the first officer
      # handed a gate back it recorded why, and what it would do. The inbox is
      # where the captain meets the gate, so it is where that has to be: without
      # it he reads "awaiting your answer" with no idea anyone had already read
      # the record. Both values are READ off state.numberOne — the inbox works
      # nothing out for itself.
      local xo_blk xo_status xo_note
      # S223: the JSON-aware reader — a `}` or `"` in the note is text.
      declare -F lcars_state_xo_block >/dev/null \
        || . "$SKILL_DIR/../lcars-init/lcars-state.sh"
      xo_blk="$(lcars_state_xo_block "$s")"
      xo_status="$(lcars_json1_get "$xo_blk" status)"
      xo_note="$(lcars_json1_get "$xo_blk" note)"
      if [ "$xo_status" = "escalated" ] && [ -n "$xo_note" ]; then
        printf '    ◈ Number One handed this one back to you: %s\n' "$xo_note"
      fi
      # S456 fix round 1, D4 — THE INBOX MUST NOT HAND HIM A REFUSED COMMAND.
      # This line printed `respond.sh answer` for EVERY gate, including an
      # `escalationType=scope` one that the escalation check refuses — and F64
      # records that this is the surface the captain answered from, twice, at 2am
      # and 4:45am, while nothing moved. The cure text comes from
      # `lcars-eeh/gate-door.py`, the same single source the refusal,
      # `validate-pause` and `respond.sh show` use, so the inbox cannot drift
      # from them. A non-scope gate still gets the answer verb, which is correct
      # for it.
      local esc="" cure_line="" cure_rc=0
      [ -f "$pend" ] && esc="$(lcars_json_string "$pend" escalationType)"
      if [ "$esc" = scope ]; then
        local pstage; pstage="$(lcars_json_string "$pend" stage)"
        cure_line="$("${LCARS_PYTHON_BIN:-python3}" \
          "$SKILL_DIR/../lcars-eeh/gate-door.py" line "$id" scope \
          "${pstage:-unknown}" 2>&1)" || cure_rc=$?
        if [ "$cure_rc" -ne 0 ] || [ -z "$cure_line" ]; then
          printf '    → SCOPE GATE — `answer` is refused for it, and its remedy could not be composed (%s). Restore skills/lcars-eeh/gate-door.py; do NOT run the answer verb on this one.\n' \
            "${cure_line:-gate-door.py could not be run}"
        elif [ "${cure_line#NO RUNNABLE CURE}" != "$cure_line" ]; then
          # gate-door.py's NO_CURE sentinel: there is no command, so this row
          # must not be introduced as one.
          printf '    → scope gate — `answer` is refused for it, and %s\n' "$cure_line"
        else
          printf '    → scope gate — do NOT use `answer`, it is refused for this type. Run: %s\n' "$cure_line"
        fi
      else
        printf '    → answer (lcars answer respond) — run: bash %q answer --mission %q --answer "<your answer>"\n' "$RESPOND_SCRIPT" "$id"
      fi
    elif [ "$stage" = "verify" ]; then
      [ -z "$(lcars_json_string "$s" verifyWith)" ] || continue
      # The Verify gate — ship or send back.
      found=$((found + 1)); [ "$found" -eq 1 ] && echo "LCARS — Inbox (decisions waiting on you)"
      echo
      printf '  %s (%s) — verify, ready for your review\n' "$id" "$issue"
      printf '    %s\n' "$title"
      pr_url="$(lcars_json_string "$s" prUrl)"
      case "$pr_url" in
        http*|*/pull/*)
          printf '    → approve (lcars approve %s) — run: bash %q --mission %q\n' "$id" "$APPROVE_SCRIPT" "$id" ;;
        *)
          parent="$(lcars_json_string "$s" parentMission)"
          if [ -n "$parent" ]; then
            printf '    → approve: unavailable — this logged bug ships via parent %s; gather the consolidated parent review — run: bash %q --parent %q\n' "$parent" "$SKILL_DIR/../lcars-resolve-logs/resolve-logs.sh" "$parent"
          else
            printf '    → approve: unavailable — no open PR recorded; retry Verify to open it — run: bash %q drive --mission %q\n' "$SKILL_DIR/../lcars-run/run.sh" "$id"
          fi ;;
      esac
      printf '    → send back (lcars answer send-back) — run: bash %q --mission %q --feedback "<what to change>"\n' "$FEEDBACK_SCRIPT" "$id"
    fi
  done
  shopt -u nullglob

  if [ "$found" -eq 0 ]; then
    echo "Inbox empty — nothing is waiting on you."
    exit 0
  fi
  echo
  exit 0
}

# === subcommand: respond ====================================================
cmd_respond() {
  [ -n "$ANSWER" ] || die "no answer — pass --answer \"<your answer>\"."
  resolve_pending "$MISSION_SEL" || exit $?
  authorize_action respond
  exec bash "$RESPOND_SCRIPT" answer --mission "$RESOLVED_MID" --answer "$ANSWER" \
    ${CHANGE_ARGS[@]+"${CHANGE_ARGS[@]}"}
}

# === subcommand: approve ====================================================
cmd_approve() {
  resolve_pending "$MISSION_SEL" || exit $?
  authorize_action approve
  exec bash "$APPROVE_SCRIPT" --mission "$RESOLVED_MID"
}

# === subcommand: send-back ==================================================
cmd_send_back() {
  [ -n "$FEEDBACK" ] || die "no feedback — pass --feedback \"<what to fix>\"."
  resolve_pending "$MISSION_SEL" || exit $?
  authorize_action feedback
  exec bash "$FEEDBACK_SCRIPT" --mission "$RESOLVED_MID" --feedback "$FEEDBACK"
}

authorize_action() {
  locate_missions_dir
  . "$SKILL_DIR/../lcars-eeh/work-order.sh" || die "the ECH authority library is missing."
  lcars_ech_authorize "$1" "$MISSIONS_DIR/$RESOLVED_MID" || exit 1
}

# --- dispatch --------------------------------------------------------------
SUB="${1:-list}"; [ $# -gt 0 ] && shift

MISSION_SEL=""; ANSWER=""; FEEDBACK=""; CHANGE_ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --mission)    MISSION_SEL="${2:-}"; shift 2 ;;
    --mission=*)  MISSION_SEL="${1#--mission=}"; shift ;;
    --answer)     ANSWER="${2:-}"; shift 2 ;;
    --answer=*)   ANSWER="${1#--answer=}"; shift ;;
    --changed)
      [ $# -ge 2 ] || die "--changed needs a sentence; use --no-change if nothing changed."
      CHANGE_ARGS=(--changed "$2"); shift 2 ;;
    --changed=*)  CHANGE_ARGS=(--changed "${1#--changed=}"); shift ;;
    --no-change)  CHANGE_ARGS=(--no-change); shift ;;
    --feedback)   FEEDBACK="${2:-}"; shift 2 ;;
    --feedback=*) FEEDBACK="${1#--feedback=}"; shift ;;
    *)            die "unknown argument: $1" ;;
  esac
done

case "$SUB" in
  list)
    cmd_list
    bash "$SKILL_DIR/../lcars-run/opportunistic.sh" || true ;;
  respond)          cmd_respond ;;
  approve)          cmd_approve ;;
  send-back|sendback) cmd_send_back ;;
  *) die "unknown subcommand '$SUB'. Usage: answer.sh list | respond --answer \"…\" | approve | send-back --feedback \"…\" (each with optional --mission <id>)." ;;
esac
