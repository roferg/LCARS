"""Declared runner adapters and lossless failed-test feedback."""
import json
from pathlib import Path
import re
import shlex
import sys
import xml.etree.ElementTree as ET


RAW_NOTICE = "failures could not be extracted; this is the raw tail."
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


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


def adapted(runner, command, report):
    path = shlex.quote(report)
    if runner == "playwright":
        return (f"export PLAYWRIGHT_JSON_OUTPUT_NAME={path}; "
                f"{command} --reporter=line,json")
    if runner == "vitest":
        return (f"{command} --includeTaskLocation --reporter=default "
                f"--reporter=json --outputFile.json={path}")
    if runner == "jest":
        return f"{command} --testLocationInResults --json --outputFile={path}"
    if runner == "pytest":
        return f"{command} -o junit_family=xunit1 --junitxml={path}"
    return command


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

    def add(name, file, line, error):
        found.append({
            "name": name, "file": relative_file(file, root),
            "line": line, "error": ANSI.sub("", error),
        })

    if runner == "pytest":
        for case in ET.parse(report).getroot().iter("testcase"):
            for failure in list(case.findall("failure")) + list(case.findall("error")):
                line = case.get("line")
                add(".".join(filter(None, [case.get("classname"), case.get("name")])),
                    case.get("file"), int(line) + 1 if line is not None else None,
                    failure.text or failure.get("message", ""))
        return found

    data = json.loads(Path(report).read_text())
    if runner == "playwright":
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
                                file, spec.get("line"), error)
                suites(suite.get("suites", []), titles)
        suites(data.get("suites", []))
    else:
        for suite in data.get("testResults", []):
            for test in suite.get("assertionResults", []):
                if test.get("status") != "failed":
                    continue
                location = test.get("location") or {}
                add(test.get("fullName") or test.get("title"),
                    suite.get("name"), location.get("line"),
                    "\n".join(test.get("failureMessages", [])))
    return found


def feedback(runner, report, root, raw, rc):
    if rc == 0:
        return {}
    reason = f"no structured reporter declared for {runner or 'this runner'}"
    if runner in ("playwright", "vitest", "jest", "pytest"):
        try:
            records = failures(runner, report, root)
        except (OSError, ValueError, ET.ParseError, KeyError, TypeError, AttributeError) as error:
            reason = f"structured report unavailable or invalid: {error}"
        else:
            if records and all(record["name"] and record["error"] for record in records):
                return {"status": "extracted", "runner": runner, "failures": records}
            reason = "structured report contained no usable failed-test records"
    return {
        "status": "raw", "runner": runner, "notice": RAW_NOTICE, "reason": reason,
        "rawTail": "\n".join(raw.splitlines()[-20:]),
    }


if __name__ == "__main__":
    action, *args = sys.argv[1:]
    if action == "declaration":
        try:
            print(declaration(*args))
        except (OSError, ValueError, TypeError, AttributeError) as error:
            print(f"unreadable testRunner declaration: {error}")
    elif action == "command":
        print(adapted(*args))
    elif action == "feedback":
        runner, report, root, raw, rc = args
        print(json.dumps(feedback(runner, report, root,
                                  Path(raw).read_text(errors="replace"), int(rc))))
    elif action == "raw":
        print(json.dumps(feedback("", "", "", sys.stdin.read(), int(args[0]))))
    elif action == "has-failures":
        data = json.load(sys.stdin)
        sys.exit(0 if data.get("status") == "extracted" and data.get("failures") else 1)
