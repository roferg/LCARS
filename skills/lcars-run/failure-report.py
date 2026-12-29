"""Declared runner adapters and lossless failed-test feedback."""
import json
import posixpath
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import xml.etree.ElementTree as ET


RAW_NOTICE = "failures could not be extracted; this is the raw tail."
# S468/F74: the names `failures()` gives its OWN synthetic records — the ones it
# adds for a report-level `errors[]` entry, a suite that died before registering
# a test, an unhandled rejection surfaced by the rerun reporter, and a runner the
# harness watched die. None of them is a test. They are the shape a GENUINE setup
# failure takes, and they carry no location because there is no test to locate.
SETUP_NAMES = ("runner setup", "suite setup", "runner unhandled error",
               "runner termination")
REPORTER_RUNNERS = ("playwright", "vitest", "jest", "pytest")
RUNNERS = (*REPORTER_RUNNERS, "node", "node:test")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
RUNNER_IMPORTS = (
    ("node", r"""(?:from\s*|require\s*\(|import\s*\()\s*['"]node:test['"]"""),
    ("vitest", r"""(?:from\s*|require\s*\()\s*['"]vitest['"]"""),
    ("playwright", r"""(?:from\s*|require\s*\()\s*['"](?:@playwright/test|playwright/test)['"]"""),
    ("jest", r"""(?:from\s*|require\s*\()\s*['"]@jest/globals['"]"""),
)


def assertion_kind(message, details=None):
    if details:
        return ("failure" if any(
            item.get("name") in ("AssertionError", "JestAssertionError")
            or item.get("code") == "ERR_ASSERTION"
            or isinstance(item.get("matcherResult"), dict)
            for item in details if isinstance(item, dict)) else "error")
    # Vitest's JSON report serializes the error type as the stack's prefix.
    # Source excerpts and arbitrary Error messages are not assertion identity.
    return ("failure" if re.match(
        r"^(?:AssertionError|JestAssertionError)(?: \[ERR_ASSERTION\])?:",
        ANSI.sub("", message).lstrip()) else "error")


def declaration(config, plan, ticket):
    value = (json.loads(Path(config).read_text()).get("testRunner", "")
             if Path(config).is_file() else "")
    if Path(plan).is_file():
        tickets = json.loads(Path(plan).read_text())
        if isinstance(tickets, dict):
            tickets = tickets.get("tickets", [])
        for item in tickets if isinstance(tickets, list) else []:
            if item.get("id") == ticket and "testRunner" in item:
                value = item["testRunner"]
                break
    return value if isinstance(value, str) else "invalid testRunner declaration"


def runner_warning(runner, plan, ticket, root, paths):
    if runner not in REPORTER_RUNNERS:
        return ""
    if Path(plan).is_file():
        items = json.loads(Path(plan).read_text())
        if isinstance(items, dict):
            items = items.get("tickets", [])
        if any(item.get("id") == ticket and "testRunner" in item for item in items):
            return ""
    conflicts = []
    root = Path(root)
    for path in paths.splitlines():
        file = root / path
        if not file.is_file():
            continue
        source = file.read_text(errors="replace")
        evidence = set()
        for name, pattern in RUNNER_IMPORTS:
            if re.search(pattern, source):
                evidence.add(name)
        directory = file.parent
        while directory != root.parent:
            manifest = directory / "package.json"
            if manifest.is_file():
                script = json.loads(manifest.read_text()).get("scripts", {}).get("test", "")
                observed = infer(script, str(root), "HEAD")
                if observed:
                    evidence.add(observed)
                break
            if directory == root:
                break
            directory = directory.parent
        if file.suffix == ".py" and re.search(r"\b(?:import pytest|def test_)", source):
            evidence.add("pytest")
        for observed in sorted(evidence - {runner}):
            conflicts.append(f"{path} declares {observed}")
    if not conflicts:
        return ""
    return (f"WARNING: TEST RUNNER MISMATCH: ticket {ticket} inherits "
            f"testRunner={runner or '(undeclared)'}; " + "; ".join(conflicts)
            + ". Reporter flags are still appended for the inherited runner. "
            "Declare the ticket's testRunner explicitly; a local reporter plugin "
            "can hide this mismatch, not make it safe.")


def infer(command, root, ref, directory=".", depth=0):
    """Resolve only named runners and package test scripts at promotion time."""
    if depth > 3:
        return ""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    tokens = list(lexer)
    if len(tokens) >= 4 and tokens[0] == "cd" and tokens[2] == "&&":
        directory = posixpath.normpath(posixpath.join(directory, tokens[1]))
        tokens = tokens[3:]
    if (not tokens or directory.startswith(("/", "../")) or directory == ".."
            or any(token in ("&&", "||", ";", "|") for token in tokens)):
        return ""
    executable = Path(tokens[0]).name
    if executable in REPORTER_RUNNERS:
        return executable
    if executable in ("python", "python3") and tokens[1:3] == ["-m", "pytest"]:
        return "pytest"
    if executable == "node" and len(tokens) > 1:
        if tokens[1] == "--test":
            return "node"
        paths = {
            "@playwright/test/cli.js": "playwright", "playwright/cli.js": "playwright",
            "vitest/vitest.mjs": "vitest", "jest/bin/jest.js": "jest",
        }
        for path, runner in paths.items():
            if tokens[1].endswith("/" + path):
                return runner
    if executable in ("npx", "pnpm", "yarn", "npm"):
        arguments = tokens[1:]
        explicit_exec = arguments[:1] in (["exec"], ["dlx"])
        if explicit_exec:
            arguments = arguments[1:]
        if (arguments and arguments[0] in REPORTER_RUNNERS
                and (executable != "npm" or explicit_exec)):
            return arguments[0]
        if executable != "npx" and (arguments[:1] == ["test"]
                                    or arguments[:2] == ["run", "test"]):
            path = posixpath.join(directory, "package.json")
            manifest = subprocess.run(
                ["git", "-C", root, "show", f"{ref}:{path}"],
                text=True, capture_output=True, check=False)
            if manifest.returncode:
                raise ValueError(f"could not read {path} at {ref}: {manifest.stderr.strip()}")
            script = json.loads(manifest.stdout).get("scripts", {}).get("test", "")
            return infer(script, root, ref, directory, depth + 1)
    return ""


def plan_runners(root, plan, config):
    root, plan = Path(root), Path(plan)
    tickets = json.loads(plan.read_text())
    changed = False
    for ticket in tickets:
        paths = [path for path in (ticket.get("testFiles") or [])
                 if re.search(r"\.spec\.[cm]?[jt]sx?$", path)]
        if not paths:
            continue
        if "testRunner" in ticket:
            if ticket["testRunner"] not in RUNNERS:
                raise ValueError(f"ticket {ticket.get('id')}: unknown testRunner "
                                 f"{ticket['testRunner']!r}; use {', '.join(RUNNERS)}")
            continue
        runners = set()
        for path in paths:
            file = root / path
            source = file.read_text(errors="replace") if file.is_file() else ""
            evidence = {name for name, pattern in RUNNER_IMPORTS
                        if re.search(pattern, source)}
            directory = file.parent
            while not evidence and directory != root and directory.is_relative_to(root):
                manifest = directory / "package.json"
                if manifest.is_file():
                    script = json.loads(manifest.read_text()).get("scripts", {}).get("test", "")
                    runner = infer(script, str(root), "HEAD",
                                   directory.relative_to(root).as_posix())
                    if runner:
                        evidence.add(runner)
                    break
                directory = directory.parent
            if len(evidence) != 1:
                raise ValueError(f"ticket {ticket.get('id')}: cannot infer testRunner "
                                 f"for spec {path}. Declare this ticket's testRunner "
                                 f"explicitly ({', '.join(RUNNERS)}); the repository "
                                 "default is not proof of this spec's runner.")
            runners.update(evidence)
        if len(runners) != 1:
            raise ValueError(f"ticket {ticket.get('id')}: specs use different runners; "
                             "split them into runner-local tickets with explicit testRunner.")
        ticket["testRunner"] = runners.pop()
        changed = True
    if changed:
        plan.write_text(json.dumps(tickets, indent=2) + "\n")


def adapted(runner, command, report, approved_proof=""):
    path = shlex.quote(report)
    if runner in ("node", "node:test") and approved_proof:
        observer = Path(__file__).with_name("proof-node.cjs").resolve()
        option = shlex.quote("--require=" + json.dumps(str(observer)))
        return ('export NODE_OPTIONS="${NODE_OPTIONS:+$NODE_OPTIONS }"' + option
                + f" LCARS_NODE_EXECUTION_REPORT={path}; {command}")
    if runner == "playwright":
        guard = shlex.quote(str(Path(__file__).with_name("webserver-reporter.cjs").resolve()))
        return (f"export PLAYWRIGHT_JSON_OUTPUT_NAME={path}; "
                f"{command} --reporter=line,json,{guard}")
    if runner == "vitest":
        history = shlex.quote(report + ".reruns.json")
        reporter = shlex.quote(str(Path(__file__).with_name("rerun-reporter.cjs").resolve()))
        return (f"export LCARS_RERUN_REPORT_FILE={history}; "
                f"{command} --includeTaskLocation --reporter=default "
                f"--reporter=json --outputFile.json={path} --reporter={reporter}")
    if runner == "jest":
        return f"{command} --testLocationInResults --json --outputFile={path}"
    if runner == "pytest":
        return f"{command} -o junit_family=xunit1 --junitxml={path}"
    return command


def executed(runner, report):
    if runner in ("node", "node:test"):
        counts = node_execution(report)
        return f"node {sum(counts.values())}" if counts is not None else ""
    if runner != "playwright" or not Path(report).is_file():
        return ""
    data = json.loads(Path(report).read_text())
    counts = [data.get("stats", {}).get(key)
              for key in ("expected", "unexpected", "flaky")]
    if any(type(value) is not int or value < 0 for value in counts):
        raise ValueError("Playwright report has no usable executed-test counts")
    return f"playwright {sum(counts)}"


def node_execution(report):
    report = Path(report)
    records = list(report.parent.glob(report.name + ".*.node.json"))
    if not records:
        return None
    counts = {}
    for record in records:
        data = json.loads(record.read_text())
        files = data.get("files")
        if (data.get("complete") is not True or not isinstance(files, dict)
                or any(type(value) is not int or value < 0 for value in files.values())):
            raise ValueError("Node report has no complete file-local execution evidence")
        for file, count in files.items():
            counts[file] = counts.get(file, 0) + count
    return counts


def executed_paths(runner, report, root, raw=None):
    if runner in ("node", "node:test"):
        counts = node_execution(report) or {}
        output = ANSI.sub("", Path(raw).read_text(errors="replace")) if raw else ""
        ignored = [re.search(rf"^[^\n]*?\b{kind} (\d+)\s*$", output, re.M)
                   for kind in ("skipped", "todo")]
        if not all(ignored):
            return ""
        # Completion events include skipped declarations. This lower bound
        # credits a file only if some completion cannot belong to a skip/todo.
        skipped = sum(int(match.group(1)) for match in ignored)
        counts = {file: max(0, count - skipped) for file, count in counts.items()}
    elif runner in ("vitest", "jest") and Path(report).is_file():
        data = json.loads(Path(report).read_text())
        counts = {
            suite["name"]: sum(test.get("status") in ("passed", "failed")
                               for test in suite.get("assertionResults", []))
            for suite in data.get("testResults", [])
        }
    else:
        return ""
    return "\n".join(relative_file(file, root) for file, count in counts.items() if count > 0)


def relative_file(file, root):
    if not file:
        return None
    path = Path(file)
    try:
        return str(path.relative_to(root)) if path.is_absolute() else str(path)
    except ValueError:
        return str(path)


def failures(runner, report, root):
    found = []

    def add(name, file, line, error, kind="failure"):
        found.append({
            "name": name, "file": relative_file(file, root),
            "line": line, "error": ANSI.sub("", error), "kind": kind,
        })

    if runner == "pytest":
        for case in ET.parse(report).getroot().iter("testcase"):
            for failure in list(case.findall("failure")) + list(case.findall("error")):
                line = case.get("line")
                add(".".join(filter(None, [case.get("classname"), case.get("name")])),
                    case.get("file"), int(line) + 1 if line is not None else None,
                    failure.text or failure.get("message", ""), failure.tag)
        return found

    data = json.loads(Path(report).read_text())
    if runner == "playwright":
        identity = Path(report + ".assertions.json")
        assertions = (json.loads(identity.read_text()) if identity.is_file() else [])

        def suites(items, parents=()):
            for suite in items:
                titles = parents + ((suite["title"],) if suite.get("title") else ())
                for spec in suite.get("specs", []):
                    for test in spec.get("tests", []):
                        for result in test.get("results", []):
                            if result.get("status") not in ("failed", "timedOut", "interrupted"):
                                continue
                            errors = result.get("errors", [])
                            if not errors and result.get("error"):
                                errors = [result["error"]]
                            error = "\n".join(
                                item.get("message") or item.get("value") or item.get("stack", "")
                                for item in errors)
                            file = spec.get("file")
                            if file and not Path(file).is_absolute():
                                file = str(Path(data["config"]["rootDir"]) / file)
                            add(" > ".join(titles + (spec["title"],)),
                                file, spec.get("line"), error,
                                "error" if result.get("status") in
                                ("timedOut", "interrupted") else
                                "failure" if any(
                                    item["testId"] == spec.get("id")
                                    and item["retry"] == result.get("retry")
                                    and item["message"] == result.get("error", {}).get("message")
                                    for item in assertions) else assertion_kind(error))
                suites(suite.get("suites", []), titles)
        suites(data.get("suites", []))
    else:
        for suite in data.get("testResults", []):
            for test in suite.get("assertionResults", []):
                if test.get("status") != "failed":
                    continue
                location = test.get("location") or {}
                error = "\n".join(test.get("failureMessages", []))
                add(test.get("fullName") or test.get("title"),
                    suite.get("name"), location.get("line"),
                    error, assertion_kind(error, test.get("failureDetails")))
    for error in data.get("errors", []):
        add("runner setup", None, None,
            error.get("message") or error.get("stack") or str(error), "error")
    history = Path(report + ".reruns.json")
    if runner == "vitest" and history.is_file():
        for error in json.loads(history.read_text()).get("errors", []):
            add("runner unhandled error", None, None,
                error.get("stack") or error.get("message") or str(error), "error")
    for suite in data.get("testResults", []):
        if (suite.get("message") and not any(
                test.get("status") == "failed"
                for test in suite.get("assertionResults", []))):
            add("suite setup", suite.get("name"), None, suite["message"], "error")
    return found


def located(records):
    """The extracted records that are MEASUREMENTS OF A TEST, not of the runner.

    S468/F74 — THE FACT THE GATE WAS HOLDING AND THROWING AWAY. A record that
    carries a resolved `file`, a `line` and a test `name` describes a test the
    RUNNER CONSTRUCTED AND ATTRIBUTED A FAILURE TO. Whether it failed by
    asserting or by throwing is a fact about the product, not about the harness:
    `assertion_kind` reads the error's type, so a test whose body raises a plain
    `Error` is kinded `error` and a whole run in which EVERY failing case throws
    comes back `outcome: "error"` with nothing wrong with the run at all.

    WHAT THIS DOES **NOT** ESTABLISH, corrected in S468 fix round 1 because the
    claim that used to stand here — that a located record "describes a test that
    WAS CONSTRUCTED, WAS RUN AND FAILED" — IS FALSE. MEASURED on vitest 3.2.4: a
    `beforeEach` that throws is attributed to EACH TEST, with that test's own
    name, its own file and its DECLARATION line, while the test's BODY NEVER
    RUNS. The report is structurally identical to an in-body failure —
    `testResults[0].message` empty, one `assertionResults` entry with status
    `failed` and a line — whereas a `beforeAll` failure is separable (message
    present, tests reported `skipped`) and is refused by the outcome rule. So a
    located record proves the runner reached the test, NOT that the test's own
    assertions ran, and this function cannot and does not separate a
    behaviour red from an environment-caused per-test setup failure. The only
    text-level separator is the error string, which the row this was built under
    forbids as a basis for a verdict. The flip-flop gate closes the reachable
    case of that gap OUTSIDE this function, from the DIFF rather than from the
    report: see the `FF_IMPL_CHANGED` check in run.sh's `flip_flop_gate`, which
    refuses a `staged`-mode pass whose implementation diff is empty.

    MEASURED, 2026-12-26, with the real vitest this project ships (3.2.4):
      test('x', () => { throw new Error('boom') })  -> extracted / outcome error
          [{name: 'x', file: 't/throws.test.js', line: 2, kind: 'error'}]
      a module-level `throw`                       -> extracted / outcome error
          [{name: 'suite setup', file: 't/setup.test.js', line: None, ...}]
    The first is a measurement; the second is a runner that could not construct
    the run. They are the same `outcome`, and the LOCATION is what tells them
    apart — which is why this returns records and the callers count them.
    """
    return [record for record in records
            if isinstance(record, dict) and record.get("file")
            and record.get("line") is not None and record.get("name")
            and record["name"] not in SETUP_NAMES]


def validate_success(runner, report):
    """A zero exit is not evidence that the declared reporter completed."""
    if runner == "pytest":
        root = ET.parse(report).getroot()
        cases = list(root.iter("testcase"))
        if (root.tag not in ("testsuite", "testsuites") or not cases
                or any(case.find("failure") is not None
                       or case.find("error") is not None for case in cases)):
            raise ValueError("incomplete or unsuccessful pytest report")
        return
    data = json.loads(Path(report).read_text())
    if runner == "playwright":
        if (not isinstance(data["suites"], list)
                or not isinstance(data["errors"], list) or data["errors"]
                or not isinstance(data["stats"], dict)
                or data["stats"]["unexpected"] != 0):
            raise ValueError("incomplete or unsuccessful Playwright report")

        def tests(suites):
            for suite in suites:
                for spec in suite.get("specs", []):
                    yield from spec["tests"]
                yield from tests(suite.get("suites", []))

        results = list(tests(data["suites"]))
        if not results or not any(test["results"] for test in results):
            raise ValueError("Playwright report contains no test results")
        for test in results:
            if test["status"] not in ("expected", "flaky", "skipped"):
                raise ValueError("unsuccessful Playwright test result")
            for result in test["results"]:
                if result["status"] not in (
                        "passed", "failed", "timedOut", "skipped", "interrupted"):
                    raise ValueError("invalid Playwright attempt")
    else:
        if data["success"] is not True or not isinstance(data["testResults"], list):
            raise ValueError("incomplete or unsuccessful test report")
        tests = [test for suite in data["testResults"]
                 for test in suite["assertionResults"]]
        if not tests:
            raise ValueError("test report contains no test results")
        if any(test["status"] not in ("passed", "pending", "skipped", "todo")
               for test in tests):
            raise ValueError("unsuccessful test result")


def reruns(runner, report):
    if runner not in REPORTER_RUNNERS:
        return 0
    validate_success(runner, report)
    if runner == "pytest":
        return 0
    data = json.loads(Path(report).read_text())
    if runner == "vitest":
        history = json.loads(Path(report + ".reruns.json").read_text())
        if history.get("errors"):
            raise ValueError("runner reported unhandled errors")
        return history["reruns"]

    def walk(suites):
        return sum(
            max(0, len(test.get("results", [])) - 1)
            for suite in suites for spec in suite.get("specs", [])
            for test in spec.get("tests", [])
        ) + sum(walk(suite.get("suites", [])) for suite in suites)

    if runner == "playwright":
        return walk(data.get("suites", []))
    return sum(max(0, test.get("invocations", 1) - 1)
               for suite in data.get("testResults", [])
               for test in suite.get("assertionResults", []))


def feedback(runner, report, root, raw, rc):
    signalled = rc < 0 or rc - 128 in signal.valid_signals()
    if rc == 0:
        try:
            count = reruns(runner, report)
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                raise ValueError("invalid rerun count")
        except (OSError, ValueError, TypeError, AttributeError, KeyError,
                ET.ParseError) as error:
            return {"status": "raw", "runner": runner, "outcome": "error",
                    "notice": RAW_NOTICE,
                    "reason": f"could not measure rerun history: {error}",
                    "rawTail": "\n".join(raw.splitlines()[-20:])}
        if count:
            return {"status": "extracted", "runner": runner, "outcome": "flaky",
                    "reruns": count, "reason": "passed only after rerun; not a clean pass"}
        return {}
    environment = Path(report + ".environment.json")
    if runner == "playwright" and environment.is_file():
        try:
            evidence = json.loads(environment.read_text())
            if not isinstance(evidence["reason"], str) or not evidence["reason"].strip():
                raise ValueError("invalid environment reason")
        except (OSError, ValueError, TypeError, KeyError):
            return {
                "status": "raw", "runner": runner, "notice": RAW_NOTICE,
                "reason": "runner environment evidence is unavailable or invalid; "
                          "inspect the raw output and rerun",
                "outcome": "error" if signalled else "unknown",
                "rawTail": "\n".join(raw.splitlines()[-20:]),
            }
        return {
            "status": "raw", "runner": runner, "notice": RAW_NOTICE,
            "reason": evidence["reason"], "environmentFailure": evidence,
            "outcome": "error",
            "rawTail": "\n".join(raw.splitlines()[-20:]),
        }
    reason = f"no structured reporter declared for {runner or 'this runner'}"
    if runner in REPORTER_RUNNERS:
        try:
            records = failures(runner, report, root)
        except (OSError, ValueError, ET.ParseError, KeyError, TypeError, AttributeError) as error:
            reason = f"structured report unavailable or invalid: {error}"
        else:
            if records and all(record["name"] and record["error"] for record in records):
                if signalled:
                    records.append({
                        "name": "runner termination", "file": None, "line": None,
                        "error": f"runner terminated abnormally (exit {rc})",
                        "kind": "error",
                    })
                outcome = ("error" if signalled else
                           "failure" if any(r["kind"] == "failure" for r in records)
                           else "error")
                # S468/F74: `measured` is ADDITIVE and is ALWAYS printed on an
                # extracted payload — how many of these records locate a test
                # that ran and failed. It is written verbatim into
                # flip-flop.json's `tip`/`parent` by run.sh's _ff_write_json, so
                # a reader never has to re-derive it, and the gate reads it with
                # the `measured` action below rather than guessing from
                # `outcome`. Zero means every record describes the RUNNER.
                return {"status": "extracted", "runner": runner, "failures": records,
                        "outcome": outcome, "measured": len(located(records))}
            reason = "structured report contained no usable failed-test records"
    if signalled:
        reason = f"runner terminated abnormally (exit {rc}); no complete assertion verdict"
    return {
        "status": "raw", "runner": runner, "notice": RAW_NOTICE, "reason": reason,
        "rawTail": "\n".join(raw.splitlines()[-20:]),
        "outcome": "error" if signalled else "unknown",
    }


if __name__ == "__main__":
    action, *args = sys.argv[1:]
    if action == "validate":
        if len(args) != 1 or args[0] not in RUNNERS:
            print(f"unknown test runner '{args[0] if args else ''}' — "
                  f"supported runners: {', '.join(RUNNERS)}", file=sys.stderr)
            sys.exit(1)
    elif action == "infer":
        try:
            print(infer(*args))
        except (OSError, ValueError, TypeError, AttributeError) as error:
            print(f"test runner inference unavailable: {error}", file=sys.stderr)
            sys.exit(1)
    elif action == "plan":
        try:
            plan_runners(*args)
        except (OSError, ValueError, TypeError, AttributeError) as error:
            print(f"plan runner refused: {error}", file=sys.stderr)
            sys.exit(1)
    elif action == "declaration":
        try:
            print(declaration(*args))
        except (OSError, ValueError, TypeError, AttributeError) as error:
            print(f"unreadable testRunner declaration: {error}")
    elif action == "command":
        print(adapted(*args))
    elif action in ("executed", "executed-paths"):
        try:
            print((executed if action == "executed" else executed_paths)(*args))
        except (OSError, ValueError, TypeError, AttributeError) as error:
            print(f"test count unavailable: {error}", file=sys.stderr)
            sys.exit(1)
    elif action == "warning":
        print(runner_warning(*args))
    elif action == "feedback":
        runner, report, root, raw, rc = args
        print(json.dumps(feedback(runner, report, root,
                                  Path(raw).read_text(errors="replace"), int(rc))))
    elif action == "raw":
        print(json.dumps(feedback("", "", "", sys.stdin.read(), int(args[0]))))
    elif action == "has-failures":
        data = json.load(sys.stdin)
        sys.exit(0 if data.get("outcome") == "failure" else 1)
    elif action == "outcome":
        print(json.load(sys.stdin).get("outcome", "unknown"))
    elif action == "measured":
        # S468/F74 — THE READER THE GATE USES. Prints the number of extracted
        # records that locate a failing TEST. Recomputed from `failures` rather
        # than trusting a `measured` key a stale artifact might carry, and 0 for
        # a raw payload (nothing was extracted, so nothing was measured).
        payload = json.load(sys.stdin)
        print(len(located(payload.get("failures") or []))
              if payload.get("status") == "extracted" else 0)
    elif action == "located":
        # The same records as identifiers, for a verdict a human reads:
        # "<file>:<line>  <test name>", one per line.
        payload = json.load(sys.stdin)
        for record in (located(payload.get("failures") or [])
                       if payload.get("status") == "extracted" else []):
            print(f"{record['file']}:{record['line']}  {record['name']}")
