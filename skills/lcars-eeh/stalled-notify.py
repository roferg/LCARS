"""Deliver one Mission summary, remembering the producer's structured witnesses."""
import fcntl
from datetime import datetime
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys


def timestamp(value):
    try:
        result = float(value)
    except ValueError:
        try:
            date = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if date.tzinfo is None:
                return None
            result = date.timestamp()
        except (ValueError, OverflowError):
            return None
    return result if math.isfinite(result) and result >= 0 else None


def main():
    path, notify, config, now, *fields = sys.argv[1:]
    path = Path(path)
    now = int(now)
    count = sys.stdin.read()
    records = {fields[i]: fields[i + 1:i + 10] for i in range(0, len(fields), 10)}
    current = {key: value[:6] for key, value in records.items()}

    def witness(key):
        record = records[key]
        times = [(stamp, raw) for raw in (record[7], record[2])
                 if (stamp := timestamp(raw)) is not None]
        return min(times, key=lambda item: item[0], default=(math.inf, "unknown"))

    def urgency(key):
        return int(records[key][6]), witness(key)[0], key
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = json.loads(path.read_text()) if path.exists() else {}
        if not isinstance(previous, dict) or any(
                not isinstance(value, dict)
                or not isinstance(value.get("signature"), list)
                or len(value["signature"]) != 6
                or not all(isinstance(field, str) for field in value["signature"])
                or type(value.get("notifiedAt")) is not int
                for value in previous.values()):
            raise ValueError(f"{path}: invalid stalled notification tracking state; repair or remove it")
        # Tier contradictions ping once until resolved; ordinary stalls retain
        # their daily reminder. Report ages are not identities.
        changed = any(previous.get(key, {}).get("signature") != value
                      or (not key.startswith("tier:")
                          and now - previous[key]["notifiedAt"] >= 86400)
                      for key, value in current.items())
        if changed:
            environment = dict(os.environ, LCARS_CFG=config)
            selected = min(current, key=urgency)
            since, raw = witness(selected)
            elapsed = (f"{int(now - since)}s ({int(now - since) // 60}m)"
                       if math.isfinite(since) and since <= now else "unknown")
            context = f"Stage: {records[selected][0] or 'unknown'}. Since: {raw}; elapsed: {elapsed}."
            summary = count + "\n" + context + "\n" + records[selected][8]
            # A heartbeat must return promptly even if a hook or its children hang.
            with subprocess.Popen([notify, selected, "stalled", summary],
                                  env=environment, stdout=sys.stderr,
                                  start_new_session=True) as delivery:
                try:
                    status = delivery.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    os.killpg(delivery.pid, signal.SIGKILL)
                    delivery.wait()
                    raise
                if status:
                    raise subprocess.CalledProcessError(status, delivery.args)
        current = {key: {"signature": value, "notifiedAt": now} if changed
                   else previous[key] for key, value in current.items()}
        if current == previous:
            return
        pending = path.with_suffix(".new")
        try:
            pending.write_text(json.dumps(current) + "\n")
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"lcars ech: stalled notification/state error: {error}", file=sys.stderr)
        sys.exit(1)
