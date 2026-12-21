"""Validate the single-package proof contract against workspace membership."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from importlib.util import module_from_spec, spec_from_file_location

spec = spec_from_file_location("work_order", Path(__file__).with_name("work-order.py"))
work_order = module_from_spec(spec)
spec.loader.exec_module(work_order)
spec = spec_from_file_location("failure_report", Path(__file__).with_name("failure-report.py"))
failure_report = module_from_spec(spec)
spec.loader.exec_module(failure_report)
spec = spec_from_file_location("data_repair", Path(__file__).with_name("data-repair.py"))
data_repair = module_from_spec(spec)
spec.loader.exec_module(data_repair)


class Refusal(ValueError):
    pass


def safe_path(value):
    return work_order.safe_path(value)


def package_metadata(manifest):
    try:
        data = json.loads(manifest.read_text())
    except (OSError, ValueError) as error:
        raise Refusal(f"malformed package metadata {manifest}: {error}. "
                      "Repair package.json and retry proof scope validation.") from error
    if not isinstance(data, dict):
        raise Refusal(f"malformed package metadata {manifest}: expected a JSON "
                      "object. Repair package.json and retry proof scope validation.")
    for field in ("dependencies", "devDependencies", "optionalDependencies",
                  "peerDependencies"):
        if field in data and not isinstance(data[field], dict):
            raise Refusal(f"malformed package metadata {manifest}: {field} must "
                          "be a JSON object. Repair package.json and retry "
                          "proof scope validation.")
    return data


def membership(root):
    manifest = root / "package.json"
    package = package_metadata(manifest) if manifest.is_file() else {}
    pnpm = (root / "pnpm-workspace.yaml").is_file()
    workspace = (pnpm or "workspaces" in package
                 or any((root / name).exists() for name in
                        ("nx.json", "lerna.json", "rush.json", "turbo.json")))
    if not workspace:
        return None
    if not pnpm:
        raise Refusal("unrecognised workspace tool: no pnpm-workspace.yaml; "
                      "LCARS cannot validate this package graph. No proof ran. "
                      "Use a supported pnpm workspace or add a graph adapter.")
    recovery = ("Could not read the workspace graph. Check that pnpm is on PATH; "
                "if workspace dependencies are not installed, run pnpm install "
                "from the workspace root. If the failure is transient, retry "
                "from that root: pnpm --recursive list --depth -1 --json.")
    try:
        result = subprocess.run(
            ["pnpm", "--recursive", "list", "--depth", "-1", "--json"],
            cwd=root, text=True, capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise Refusal(f"pnpm workspace graph unavailable: {error}. {recovery}") from error
    if result.returncode:
        detail = result.stderr.strip() or "no error output"
        raise Refusal(f"pnpm workspace graph failed: {detail}. {recovery}")
    nodes = json.loads(result.stdout)
    if not isinstance(nodes, list) or not nodes:
        raise Refusal("pnpm workspace graph returned no packages")
    graph = {}
    for node in nodes:
        if (not isinstance(node, dict) or not isinstance(node.get("path"), str)
                or not node["path"]):
            raise Refusal("malformed workspace graph: package path must be a "
                          "non-empty string. Repair workspace metadata and retry.")
        directory = Path(node["path"]).resolve()
        if not directory.is_relative_to(root):
            raise Refusal(f"workspace package outside repository: {directory}")
        data = package_metadata(directory / "package.json")
        name = data.get("name")
        if not isinstance(name, str) or not name or name in graph:
            raise Refusal("workspace graph requires unique non-empty package names")
        dependencies = set()
        for field in ("dependencies", "devDependencies", "optionalDependencies",
                      "peerDependencies"):
            dependencies.update(data.get(field, {}))
        graph[name] = (directory.relative_to(root).as_posix(), dependencies)
    return graph


# Captain's ruling, 2026-12-13: shared test data and decision notes that the REPO
# ROOT owns are not implementation and do not need a test that owns them.
#
# Why the rule existed and why it had to bend: the guard demands every changed
# package root be covered by the ticket's approved tests. A file outside every
# package.json directory is owned by ".", and a repo root with no test runner can
# NEVER be covered — so any ticket that also refreshed a shared fixture or wrote a
# decision record was unbuildable no matter how it was split. Measured three ways
# on the captain's monorepo: generator + generated fixtures REFUSED, the same cut
# without them PASSED, an ADR-only ticket proven by a real package test REFUSED.
# Seven tickets plus a whole Mission were stranded on it.
#
# He was offered three ways out and chose the narrowest. This is deliberately NOT
# a blanket root exemption: a root-owned SOURCE file is still charged, because
# that is real code whose change nothing would be proving. Only non-code the root
# owns is forgiven, and only at the root — inside a real package nothing changes.
CODE_SUFFIXES = frozenset({
    ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".go", ".rb", ".rs",
    ".java", ".kt", ".swift", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".php",
    ".sh", ".bash", ".zsh", ".sql", ".vue", ".svelte",
})


def charged(path, package):
    """Is this changed path one the approved tests must cover?"""
    if package != ".":
        return True                      # inside a real package: unchanged
    return Path(path).suffix.lower() in CODE_SUFFIXES


def owner(root, path):
    directory = (root / safe_path(path)).parent
    while directory != root:
        if (directory / "package.json").is_file():
            return directory.relative_to(root).as_posix()
        directory = directory.parent
    return "."


def validate(root, paths, graph, rollout=False):
    if not isinstance(paths, list) or not paths:
        raise Refusal("workspace tickets require non-empty testFiles at Plan time; "
                      "declare runnable tests, not fixtures")
    owners = {owner(root, path) for path in paths}
    if graph is not None:
        members = {value[0] for value in graph.values()} | {"."}
        missing = owners - members
        if missing:
            raise Refusal("testFiles name packages outside the pnpm workspace graph: "
                          + ", ".join(sorted(missing)))
    if len(owners) > 1 and not rollout:
        edges = [] if graph is None else [
            f"{name} -> {dep}" for name, (_, deps) in graph.items()
            for dep in sorted(deps) if dep in graph]
        raise Refusal("cross-package test declaration cannot run from one package root: "
                      + ", ".join(sorted(owners))
                      + ". Split the proof into package-local tickets; LCARS will not "
                      "strip a sibling path and accept an empty run."
                      + (" Workspace dependency edges: " + ", ".join(edges) if edges else ""))


def validate_runners(root, ticket, paths):
    observed = {}
    for path in paths:
        file = root / safe_path(path)
        if not file.is_file():
            continue
        source = file.read_text(errors="replace")
        runners = {name for name, pattern in failure_report.RUNNER_IMPORTS
                   if re.search(pattern, source)}
        if runners:
            observed[path] = runners
    if len(set().union(*observed.values())) > 1:
        detail = "; ".join(f"{path}: {', '.join(sorted(runners))}"
                           for path, runners in observed.items())
        raise Refusal("mixed-runner proof cannot run under one testRunner "
                      f"({ticket.get('testRunner', 'inherited')}): {detail}. "
                      "Split the proof into runner-local tickets.")


def git(root, *args):
    return subprocess.run(
        [os.environ.get("LCARS_GIT_BIN", "git"), "-C", str(root), *args],
        capture_output=True, check=True).stdout


def implementation_scope(root, paths, graph, mission, ticket, rollout,
                         parent=None, committed=False, planned=None, commit=None):
    if graph is None:
        return
    if planned is not None:
        changed = {safe_path(path) for path in planned}
        previous = None
        if rollout:
            return  # The approved plan's per-ticket surface was checked above.
    else:
        changed, previous = implementation_changes(
            root, mission, ticket, parent, committed, commit)
    if rollout:
        work_order.ticket_scope(mission, ticket, sorted(changed))
        return

    def previous_owner(path):
        if previous is None:
            return owner(root, path)
        return next((str(directory) for directory in Path(path).parents
                     if str(directory) in previous), ".")

    tested = {owner(root, path) for path in paths}
    changed_owners = {package for path in changed
                      for package in (owner(root, path), previous_owner(path))
                      if charged(path, package)}
    uncovered = changed_owners - tested
    if uncovered:
        raise Refusal("changed implementation package roots are not covered by "
                      "the approved tests: " + ", ".join(sorted(uncovered))
                      + ". Split the change into package-local tickets with "
                      "approved tests for each changed package.")


def implementation_changes(root, mission, ticket, parent, committed, commit=None):
    if not parent:
        proof = mission / "tickets" / ticket / "flip-flop.json"
        if proof.is_file():
            parent = work_order.load(proof).get("parentSha")
            if not isinstance(parent, str) or not parent.strip():
                raise Refusal("proof has no recorded parentSha; restore the proof "
                              "record or rerun the ticket proof")
        else:
            # Historical proof records predate parentSha. Committed checks must
            # still inspect the commit, not compare its tip with itself.
            parent = f"{commit or 'HEAD'}^" if committed else "HEAD"
    # A shared branch can contain later sibling Missions. Attribute ownership
    # to this ticket's recorded commit, while its tests still run at branch tip.
    candidate = [commit] if committed and commit else []
    changed = set(filter(None, git(
        root, "diff", "--no-renames", "--name-only", "-z", parent, *candidate, "--"
    ).decode().split("\0")))
    untracked = set() if candidate else set(filter(None, git(
        root, "ls-files", "--others", "--exclude-standard", "-z"
    ).decode().split("\0")))
    changed.update(path for path in untracked if not (root / path).is_symlink())
    # Keep deleted/renamed packages owned by their original package, even when
    # their manifest no longer exists in the candidate tree.
    previous = {str(Path(path).parent) for path in git(
        root, "ls-tree", "-r", "--name-only", "-z", parent
    ).decode().split("\0") if Path(path).name == "package.json"}

    return changed, previous


def main():
    action, directory, *args = sys.argv[1:]
    if action in ("committed", "edits"):
        repo = subprocess.run(
            [os.environ.get("LCARS_GIT_BIN", "git"), "-C", directory,
             "rev-parse", "--show-toplevel"],
            text=True, capture_output=True, check=True)
        root = Path(repo.stdout.strip()).resolve()
        paths = [path for path in sys.stdin.read().splitlines() if path]
        rollout = (work_order.approval(Path(args[0]))
                   if args else None)
        corrected = None
        if args:
            plan = work_order.load(Path(args[0]) / "approved-plan.json") \
                if (Path(args[0]) / "approved-plan.json").exists() else []
            ticket = next((t for t in plan if t["id"] == args[1]), None)
            if ticket:
                corrected = work_order.proof_scope_approval(Path(args[0]), ticket)
        graph = membership(root)
        # Edited tests need graph membership, but are not one runnable proof leg.
        validate(root, paths, graph, bool(rollout or corrected) or action == "edits")
        if args:
            work_order.ticket_scope(Path(args[0]), args[1], paths, tests_only=True,
                                    edits_only=action == "edits")
            # A caller holding the ticket's parent must pass it: without it the
            # fallback diffs HEAD^, which blames an uncommitted ticket for the
            # parent commit's own changes.
            parent = args[2] if len(args) > 2 and args[2] else None
            commit = args[3] if len(args) > 3 and args[3] else None
            proof = (work_order.proof_paths(Path(args[0]), args[1], paths)
                     if action == "edits" else paths)
            implementation_scope(root, proof, graph, Path(args[0]),
                                 args[1], rollout, parent, committed=True,
                                 commit=commit)
        return
    root = Path(directory).resolve()
    if action == "plan":
        graph = membership(root)
        plan = json.loads(Path(args[0]).read_text())
        mission = Path(args[1]) if len(args) > 1 else None
        rollout = work_order.approval(mission, plan) if mission else None
        for ticket in plan:
            paths = ticket.get("testFiles")
            data_repair.validate(root, ticket)
            corrected = work_order.proof_scope_approval(
                mission, ticket, os.environ.get("LCARS_PLAN_PROOF_CORRECTION"))
            reason = ticket.get("flipFlopReason")
            waived = (paths == [] and ticket.get("flipFlop") == "not-applicable"
                      and isinstance(reason, str) and bool(reason.strip()))
            if waived:
                continue
            if graph is not None or paths is not None:
                try:
                    if rollout:
                        work_order.ticket_scope(mission, ticket["id"], paths, plan)
                    validate(root, paths, graph, bool(rollout or corrected))
                    validate_runners(root, ticket, paths)
                    planned = ticket.get("relevantFiles")
                    if graph is not None and (
                            not isinstance(planned, list)
                            or (not planned and ticket.get("estimatedNewLoc") != 0)):
                        raise Refusal(
                            "cannot check implementation ownership: declare "
                            "non-empty relevantFiles naming the implementation "
                            "paths and matching package-local testFiles. A "
                            "test-only ticket must explicitly declare "
                            "relevantFiles: [] and estimatedNewLoc: 0.")
                    implementation_scope(
                        root, paths, graph, mission, ticket.get("id"), rollout,
                        planned=planned if planned is not None else [])
                except Refusal as error:
                    raise Refusal(f"ticket {ticket.get('id')}: {error}") from error
    elif action == "leg":
        paths = [path for path in sys.stdin.read().splitlines() if path]
        rollout = (work_order.approval(Path(args[0]))
                   if args else None)
        corrected = None
        if args and (Path(args[0]) / "approved-plan.json").exists():
            plan = work_order.load(Path(args[0]) / "approved-plan.json")
            ticket = next((t for t in plan if t["id"] == args[1]), None)
            if ticket:
                corrected = work_order.proof_scope_approval(Path(args[0]), ticket)
        graph = membership(root)
        validate(root, paths, graph, bool(rollout or corrected))
        if args:
            work_order.ticket_scope(Path(args[0]), args[1], paths, tests_only=True)
            source = Path(args[2]).resolve() if len(args) > 2 and args[2] else root
            parent = args[3] if len(args) > 3 else None
            implementation_scope(source, paths, graph, Path(args[0]), args[1],
                                 rollout, parent)
    else:
        raise Refusal(f"unknown workspace scope action: {action}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"proof scope refused: {error}", file=sys.stderr)
        sys.exit(1)
