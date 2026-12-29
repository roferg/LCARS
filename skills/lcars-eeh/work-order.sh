#!/usr/bin/env bash

LCARS_WORK_ORDER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

lcars_ech_caller() {
  printf '%s' "${LCARS_ECH_AS:-${LCARS_ECH_CALLER:-}}"
}

lcars_ech_authorize() { # action mission-directory
  local caller="${LCARS_ECH_AS:-${LCARS_ECH_CALLER:-}}"
  if [ -z "$caller" ]; then
    # S456/F58: hand the refusal the command the caller actually typed, so it
    # can print a runnable re-entry instead of a description of one. The
    # calling script records it in LCARS_ECH_REENTRY; an empty value still
    # earns the shape, never silence.
    "${LCARS_PYTHON_BIN:-python3}" "$LCARS_WORK_ORDER_DIR/work-order.py" \
      anonymous "$2" "${LCARS_ECH_REENTRY:-}"
    return $?
  fi
  if [ "$caller" != main ]; then
    . "$LCARS_WORK_ORDER_DIR/chunk-owners.sh" || return 1
    lcars_chunk_seat_open "$(dirname "$(dirname "$2")")" "$caller" || {
      printf 'ECH authority: seat %q is unknown or closed; nothing was changed.\n' "$caller" >&2
      return 1
    }
  fi
  "${LCARS_PYTHON_BIN:-python3}" "$LCARS_WORK_ORDER_DIR/work-order.py" check "$1" "$2" "$caller"
}

lcars_ech_bind_order() {
  "${LCARS_PYTHON_BIN:-python3}" "$LCARS_WORK_ORDER_DIR/work-order.py" bind "$1"
}

lcars_ech_pickup() {
  "${LCARS_PYTHON_BIN:-python3}" "$LCARS_WORK_ORDER_DIR/work-order.py" \
    pickup "$1" "${2-${LCARS_ECH_AS:-${LCARS_ECH_CALLER:-}}}"
}
