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


def bounded(body, count, cure):
    """Keep the count and the producer's complete cure, dropping middle detail."""
    data = body.encode("utf-8")
    if len(data) <= 1024:
        return body
    marker = "\n… [truncated] …\n"
    available = 1024 - len((marker + cure).encode("utf-8"))
    if available < len((count + "\n").encode("utf-8")):
        raise ValueError("stalled notification count and cure exceed the 1024-byte phone bound")
    return data[:available].decode("utf-8", "ignore") + marker + cure


def main():
    path, notify, config, now, *fields = sys.argv[1:]
    path = Path(path)
    now = int(now)
    count = sys.stdin.read()
    records = {fields[i]: fields[i + 1:i + 13] for i in range(0, len(fields), 13)}
    current = {key: value[:6] + [value[9]] for key, value in records.items()}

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
                or len(value["signature"]) not in (6, 7)
                or not all(isinstance(field, str) for field in value["signature"])
                or type(value.get("notifiedAt")) is not int
                or ("delivery" in value and (
                    not isinstance(value["delivery"], dict)
                    or not isinstance(value["delivery"].get("body"), str)
                    or type(value["delivery"].get("at")) is not int
                    or not isinstance(value["delivery"].get("changes"), str)))
                for value in previous.values()):
            raise ValueError(f"{path}: invalid stalled notification tracking state; repair or remove it")
        for value in previous.values():
            if len(value["signature"]) == 6:
                value["signature"].append("0")
        # Tier contradictions ping once until resolved; ordinary stalls retain
        # their daily reminder. Report ages are not identities.
        changed = [key for key, value in current.items()
                   if previous.get(key, {}).get("signature") != value]
        due = any(not key.startswith("tier:") and key in previous
                  and now - previous[key]["notifiedAt"] >= 86400
                  for key in current)
        deliveries = [value["delivery"] for value in previous.values() if "delivery" in value]
        delivery = max(deliveries, key=lambda value: value["at"], default=None)
        sent = False
        if changed or due:
            environment = dict(os.environ, LCARS_CFG=config)
            selected = min(current, key=urgency)
            since, raw = witness(selected)

            def visible_signature(key, signature):
                if key.startswith("tier:") or not signature[1]:
                    return signature
                # A failed-attempt headline does not report the ledger exit code.
                return signature[:5] + signature[6:]

            semantic_changes = [key for key in changed
                                if key not in previous or visible_signature(key, current[key])
                                != visible_signature(key, previous[key]["signature"])]
            changes = [key for key in semantic_changes if key != selected and previous]
            changed_context = ""
            if changes:
                changed_context = "Changed: " + ", ".join(changes) + ".\n"
                changed_context += "".join(records[key][11] + "\n"
                                           for key in changes if records[key][11])
                for key in changes:
                    record = records[key]
                    detail = (record[1].replace("\t", " / ") if record[1]
                              else f"exited={record[2]}; exit={record[5]}")
                    if key.startswith("tier:"):
                        detail = record[8]
                    changed_context += (
                        f"  {key}: stage={record[0] or 'unknown'}; since={witness(key)[1]}; "
                        f"failures={record[9]}; lock={record[4] or 'none'}; {detail}\n")
            if not semantic_changes and delivery and not due:
                changed_context = delivery["changes"]

            def render(clock):
                elapsed = (f"{int(clock - since)}s ({int(clock - since) // 60}m)"
                           if math.isfinite(since) and since <= clock else "unknown")
                context = f"Stage: {records[selected][0] or 'unknown'}. Since: {raw}; elapsed: {elapsed}."
                excerpt = records[selected][8]
                cure = records[selected][10]
                # Freeze only the producer's generated pickup clock when comparing
                # deliveries. Ages and acknowledgement clocks are not new work.
                if not records[selected][1] and records[selected][3]:
                    excerpt = excerpt.replace(
                        f"record drivers.{selected}.pickedUpAt {now}`",
                        f"record drivers.{selected}.pickedUpAt {clock}`")
                    cure = cure.replace(
                        f"record drivers.{selected}.pickedUpAt {now}`",
                        f"record drivers.{selected}.pickedUpAt {clock}`")
                return bounded(count + "\n" + changed_context + context + "\n" + excerpt, count, cure)

            summary = render(now)
            sent = due or delivery is None or render(delivery["at"]) != delivery["body"]
        if sent:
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
            delivery = {"body": summary, "at": now, "changes": changed_context}
        current = {key: dict(previous.get(key, {}), signature=value,
                             notifiedAt=now if sent else previous.get(key, {}).get("notifiedAt", now),
                             **({"delivery": delivery} if delivery is not None else {}))
                   for key, value in current.items()}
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
