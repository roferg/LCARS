#!/usr/bin/env bash
# Callers provide lcars_json_string and host, the existing forge adapter.
parent_ride_reason() {
  local state="$1" pr info status
  [ "$(lcars_json_string "$state" stage)" != "done" ] || {
    echo "Parent has landed; there is no open Mission to ride."
    return 1
  }
  pr="$(lcars_json_string "$state" prUrl)"
  if [ -n "$pr" ] && [ "$pr" != "null" ]; then
    info="$(host pr-view "$pr")"
    status="$(printf '%s\n' "$info" | sed -n 's/^state	//p')"
    [ "$status" = "OPEN" ] || {
      echo "Parent PR is ${status:-unconfirmed}; an OPEN PR was not confirmed."
      return 1
    }
    echo "Parent PR is OPEN; fixes ride its branch and single Verify gate."
  else
    echo "Parent has not landed; no PR is recorded yet. Fixes ride its branch and future single Verify gate."
  fi
}
