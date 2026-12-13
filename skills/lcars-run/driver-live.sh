#!/usr/bin/env bash

# Shared with permission migration: use the driver's own liveness rule.
pid_alive() { # pid
  local p="$1"
  case "$p" in ''|*[!0-9]*) return 1 ;; esac
  kill -0 "$p" 2>/dev/null
}

driver_lock_live() { # driver-lock-directory
  local owner=""; [ -f "$1/pid" ] && owner="$(cat "$1/pid" 2>/dev/null)"
  pid_alive "$owner"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  for mission in "$@"; do
    if driver_lock_live "$mission/driver.lock"; then
      printf 'a driver is running for %s; pause it and wait before migrating bindings.\n' "$mission" >&2
      exit 1
    fi
  done
fi
