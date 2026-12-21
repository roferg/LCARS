"""Resolve the engine for one spawn; never infer an engine from a model name."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


def read(path):
    value = json.loads(path.read_text()) if path.is_file() else {}
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain an object")
    return value


def root_dir(config=""):
    if config:
        return Path(config).parent
    result = subprocess.run(["git", "rev-parse", "--git-common-dir"],
                            text=True, capture_output=True)
    return Path(result.stdout.strip()) / "lcars" if result.returncode == 0 else None


def object_field(value, key):
    child = value.get(key, {})
    if not isinstance(child, dict):
        raise ValueError(f"{key} must contain an object")
    return child


def routed_engine(routing, role):
    routes = {}
    if isinstance(routing, dict):
        assignments = routing.items()
    elif isinstance(routing, str):
        assignments = []
        for clause in routing.split(";"):
            roles, separator, engine = clause.strip().partition(":")
            if not separator:
                raise ValueError(f"unrouted worker roles: {roles or role} (name Claude or Copilot after ':')")
            assignments.append((roles, engine))
    else:
        raise ValueError("engines.routing must be a role map or semicolon-separated role: engine text")
    for roles, engine in assignments:
        if not isinstance(engine, str) or engine.strip().lower() not in ("claude", "copilot"):
            raise ValueError(f"unrouted worker roles: {roles} (name Claude or Copilot after ':')")
        for name in re.split(r"\s*,\s*|\s+and\s+", roles.strip().lower()):
            if not name or (name in routes and routes[name] != engine.strip().lower()):
                raise ValueError(f"contradictory or unnamed engines.routing role: {name!r}")
            routes[name] = engine.strip().lower()
    category = {
        "research-questions": "research", "research-agent": "research",
        "research-grounding": "research", "implement-tdd": "implementation",
        "validate": "validation", "plan-review": "validation",
        "context-pack": "helpers",
    }.get(role, role)
    return routes.get(role) or routes.get(category) or routes.get("all other subordinate roles")


def resolve(role, fallback_bin, fallback_cli, config=""):
    override = os.environ.get("LCARS_WORKER_BIN")
    explicit = override and os.environ.get("LCARS_WORKER_BIN_INTERNAL") != "1"
    root = root_dir(config)
    declaration_key = "engines"
    try:
        run = read(root / "autopilot.json") if root else {}
        engines = object_field(run, "engines")
        brief = object_field(object_field(object_field(run, "workOrder"), "fields"), "engines")
        if "workers" not in engines and "workers" in brief:
            engines = brief
            declaration_key = "workOrder.fields.engines"
        workers = engines.get("workers")
        if workers is not None and workers not in ("claude", "copilot", "mix"):
            raise ValueError(f"unsupported {declaration_key}.workers: {workers!r}")
        declared = routed_engine(engines.get("routing", ""), role) if workers == "mix" else workers
    except (OSError, ValueError) as error:
        if not explicit:
            raise
        print(f"worker-adapter: LCARS_WORKER_BIN override; declaration unavailable: {error}",
              file=sys.stderr)
        run, engines, brief = {}, {}, {}
        workers = declared = None
    declaration_file = f"{root / 'autopilot.json'} {declaration_key}" if workers else "-"

    def answer(binary, engine, source):
        return (binary, engine, declared or "-", declaration_file, source, str(root) if root else "-")

    if explicit:
        return answer(override, fallback_cli, "env")
    if "workers" in brief and "workers" in run.get("engines", {}):
        brief_engine = (routed_engine(brief.get("routing", ""), role)
                        if brief["workers"] == "mix" else brief["workers"])
        if brief_engine != declared:
            raise ValueError(
                f"engine contradiction for role '{role}': "
                f"engines.workers={workers} ({declared}) in {root / 'autopilot.json'} "
                f"disagrees with workOrder.fields.engines.workers={brief['workers']} "
                f"({brief_engine}) in {root / 'autopilot.json'}; no worker spawned")
    if workers is None:
        if "engines" in run or brief:
            configured = read(root / "config.json").get("workerBin", "<unset>")
            raise ValueError(
                f"missing engines.workers in {root / 'autopilot.json'}; "
                f"workerBin={configured} in {root / 'config.json'} is not a worker declaration. "
                "Record engines.workers as claude, copilot or mix (with routing); no worker spawned")
        return answer(fallback_bin, fallback_cli, "legacy")
    if workers == "mix":
        engine = routed_engine(engines.get("routing", ""), role)
        if engine:
            return answer(engine, engine, declaration_key + ".routing")
        raise ValueError(f"unrouted worker role '{role}' in {root / 'autopilot.json'} engines.routing; no worker spawned")
    if workers not in ("claude", "copilot"):
        raise ValueError(f"unsupported engines.workers: {workers!r}")
    paths = [Path(config) if config else root / "config.json"]
    if os.environ.get("LCARS_WORKER_STATE"):
        paths.append(Path(os.environ["LCARS_WORKER_STATE"]))
    for path in paths:
        configured = read(path).get("workerBin")
        if configured and Path(configured).name != workers:
            raise ValueError(
                f"engine contradiction: {declaration_key}.workers={workers} in {root / 'autopilot.json'} "
                f"disagrees with workerBin={configured} in {path}; no worker spawned")
    return answer(workers, workers, declaration_key + ".workers")


def record(outdir, resolution, binary):
    _, engine, declared, declaration_file, source, root = resolution.split("\t")
    observation = {
        "role": os.environ.get("LCARS_WORKER_ROLE", os.environ["LCARS_TOOLSET_ROLE"]),
        "engine": engine, "binary": binary, "declared": declared,
        "declarationFile": declaration_file, "source": source,
        "mismatch": declared != "-" and declared != engine,
        "outdir": outdir, "recordedAt": time.time_ns(),
    }
    data = json.dumps(observation) + "\n"
    (Path(outdir) / ".worker.engine.json").write_text(data)
    if root != "-" and Path(root).is_dir():
        descriptor = os.open(Path(root) / "engine-spawns.jsonl",
                             os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(descriptor, data.encode())
        finally:
            os.close(descriptor)


def report(root):
    root = Path(root)
    run = read(root / "autopilot.json")
    order = run.get("workOrder", {})
    # Authority already reports malformed work orders; they declare no engines.
    brief = object_field(order, "fields").get("engines") if isinstance(order, dict) else None
    ledger = root / "engine-spawns.jsonl"
    if "engines" not in run and not brief and not ledger.is_file():
        return
    print("Engine split declared: " + json.dumps(run.get("engines", {}), sort_keys=True))
    if brief:
        print("Saved brief declared: " + json.dumps(brief, sort_keys=True))
    if not ledger.is_file():
        print("Engine split observed: no recorded spawns")
        return
    counts = {}
    for line in ledger.read_text().splitlines():
        row = json.loads(line)
        label = "ENGINE CONTRADICTION" if row["mismatch"] else "Engine spawn"
        summary = (f"{label}: role={row['role']} declared={row['declared']} "
                   f"observed={row['engine']} source={row['source']} "
                   f"declaration={row['declarationFile']} binary={row['binary']}")
        counts[summary] = counts.get(summary, 0) + 1
    for summary, count in counts.items():
        print(f"{summary} count={count}")


if __name__ == "__main__":
    try:
        if sys.argv[1] == "record":
            record(*sys.argv[2:])
        elif sys.argv[1] == "report":
            report(*sys.argv[2:])
        elif sys.argv[1] == "check-routing":
            value = sys.argv[2]
            routed_engine(json.loads(value) if value.lstrip().startswith("{") else value, "worker")
        else:
            print("\t".join(resolve(*sys.argv[1:])))
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"worker-adapter: REFUSING: {error}", file=sys.stderr)
        sys.exit(1)
