"""Optional last-hop publishers. The collector and renderer never choose an engine."""
import base64
from html import escape, unescape
import json
import mimetypes
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import urlopen


DESTINATIONS = ("off", "file", "gist", "artifact", "viewscreen")


def destination(root):
    run = read_object(root / "autopilot.json")
    value = run.get("report", {}).get("destination",
                read_object(root / "config.json").get("standup", "file"))
    if value not in DESTINATIONS:
        raise ValueError("invalid standup destination; use lcars update --standup "
                         "<off|file|gist|artifact|viewscreen>")
    if value == "off":
        raise ValueError("standups are off; use lcars update --standup file to enable")
    return value


def read_object(path):
    value = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain an object")
    return value


def write_object(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    os.replace(temporary, path)


def command(binary, *args):
    result = subprocess.run([binary, *map(str, args)], text=True, capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=60)
    if result.returncode:
        raise ValueError(f"{Path(binary).name}: {result.stderr.strip() or 'publisher failed'}")
    return result.stdout.strip()


def gist_files(directory):
    """Gists accept text only; package pictures only in the upload, never the render."""
    files = {}
    standups = directory.parent.resolve()
    snapshots = [directory.resolve()]
    for snapshot in snapshots:
        for page in snapshot.glob("*.html"):
            def link(match):
                attribute, original = match.groups()
                reference = unescape(original)
                if urlsplit(reference).scheme or reference.startswith(("/", "#")):
                    return match.group()
                path = (snapshot / reference).resolve()
                path.relative_to(standups)
                if path.suffix == ".html":
                    reference = path.parent.name + "-" + path.name
                elif path.parent == (snapshot / "img").resolve():
                    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                    reference = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode()
                return f'{attribute}="{escape(reference, quote=True)}"'
            content = re.sub(r'(href|src)="([^"]+)"', link, page.read_text())
            files[snapshot.name + "-" + page.name] = {"content": content}
            if snapshot == directory.resolve() and page.name == "index.html":
                files["index.html"] = {"content": content}
        previous = read_object(snapshot / "standup.json").get("previousStandup", {}).get("value")
        if previous:
            older = (snapshot / previous).resolve().parent
            older.relative_to(standups)
            if older not in snapshots:
                snapshots.append(older)
    return files


def gist(directory, previous):
    binary = os.environ.get("LCARS_GH_BIN", "gh")
    files = gist_files(directory)
    if previous:
        identity = previous["id"]
        privacy = json.loads(command(binary, "api", f"gists/{identity}"))
        if not isinstance(privacy, dict) or privacy.get("public") is not False:
            raise ValueError("recorded gist is not private; refusing to upload")
        payload = directory / "gist-update.json"
        payload.write_text(json.dumps({"files": files}))
        command(binary, "api", f"gists/{identity}", "--method", "PATCH", "--input", payload)
        return previous
    upload = directory / ".gist"
    upload.mkdir()
    paths = []
    for name, entry in files.items():
        path = upload / name
        path.write_text(entry["content"])
        paths.append(path)
    try:
        url = command(binary, "gist", "create", "--private", *paths)
    except ValueError as error:
        if "unknown flag: --private" not in str(error):
            raise
        print("lcars standup: gh lacks --private; using its secret-by-default create "
              "and verifying privacy", file=sys.stderr)
        url = command(binary, "gist", "create", *paths)
    parsed = urlsplit(url)
    identity = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    if parsed.scheme != "https" or parsed.hostname != "gist.github.com" \
            or not re.fullmatch(r"[a-fA-F0-9]+", identity):
        raise ValueError("gist create returned no valid gist URL")
    result = {"id": identity, "url": url}
    return result


def artifact(root, run, directory, previous):
    config = read_object(root / "config.json")
    engines = run.get("engines", {})
    if not isinstance(engines, dict) or not isinstance(engines.get("orchestrator", {}), dict):
        raise ValueError("recorded orchestrator must be an object in autopilot.json.engines")
    engine = engines.get("orchestrator", {}).get("engine") \
        or run.get("engine") or config.get("engine") or "unrecorded"
    if engine != "claude":
        raise ValueError(f"artifact requires a Claude orchestrator; recorded engine is {engine}")
    binary = os.environ.get("LCARS_ARTIFACT_BIN")
    if not binary:
        raise ValueError("Claude artifact publisher is unavailable (LCARS_ARTIFACT_BIN is unset)")
    args = ["update", previous["id"]] if previous else ["create"]
    result = json.loads(command(binary, *args, directory / "index.html"))
    if not isinstance(result, dict) or not isinstance(result.get("id"), str) \
            or not result["id"].strip() or not isinstance(result.get("url"), str) \
            or urlsplit(result["url"]).scheme not in ("https", "http"):
        raise ValueError("artifact publisher must return JSON with id and http(s) url")
    result = {"id": result["id"], "url": result["url"]}
    if previous and result != previous:
        raise ValueError("artifact publisher changed the recorded destination")
    return result


def viewscreen(root, directory):
    record = read_object(root / "viewscreen.json")
    base = record.get("url", "")
    if not isinstance(base, str):
        raise ValueError("existing viewscreen URL must be text")
    parsed = urlsplit(base)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("no existing viewscreen daemon recorded; start lcars viewscreen in a terminal")
    url = base.rstrip("/") + "/standup/latest/index.html"
    with urlopen(url, timeout=5) as response:
        if response.read() != (directory / "index.html").read_bytes():
            raise ValueError("existing viewscreen is not serving this standup")
    return {"id": "latest", "url": url}


def publish(root, mission, directory, target):
    try:
        run = read_object(root / "autopilot.json")
        if run.get("engines") or (root / "engine-spawns.jsonl").is_file():
            resolver = Path(__file__).parent / "../lcars-run/engine-resolver.py"
            engines = command(sys.executable, "-B", resolver, "report", root)
            (directory / "engine-report.txt").write_text(engines + "\n")
            page = directory / "index.html"
            panel = ('<section data-engine-report><h2><span class="k">Engine split</span>'
                     '<span class="b"></span><span class="n"></span></h2><pre>'
                     + escape(engines)
                     + '</pre><a href="engine-report.txt">Engine provenance</a></section>')
            page.write_text(page.read_text().replace("</main>", panel + "</main>", 1))
        scope = "run:" + str(run["startedAt"]) if "startedAt" in run else "mission:" + mission
        ledger = root / "standups/destinations.json"
        destinations = read_object(ledger)
        saved = destinations.setdefault(scope, {})
        if not isinstance(saved, dict):
            raise ValueError("recorded standup destinations must contain an object")
        previous = saved.get(target)
        if previous is not None and (not isinstance(previous, dict)
                                     or not isinstance(previous.get("id"), str)
                                     or not isinstance(previous.get("url"), str)):
            raise ValueError("recorded standup destination must contain id and url")
        if target == "file":
            result = {"id": "latest",
                      "url": (root.resolve() / "standups/latest/index.html").as_uri()}
        elif target == "gist":
            result = gist(directory, previous)
        elif target == "artifact":
            result = artifact(root, run, directory, previous)
        elif target == "viewscreen":
            result = viewscreen(root, directory)
        else:
            raise ValueError(f"{target} publisher is unavailable")
        saved[target] = result
        # Save before verification so an interrupted read-back cannot cause
        # the next invocation to create a second destination.
        write_object(ledger, destinations)
        if target == "gist":
            privacy = json.loads(command(os.environ.get("LCARS_GH_BIN", "gh"),
                                         "api", f"gists/{result['id']}"))
            if not isinstance(privacy, dict) or privacy.get("public") is not False:
                raise ValueError("gist privacy could not be verified")
        report = {"destination": target, "status": "published", "url": result["url"]}
        write_object(directory / "publish.json", report)
        print(result["url"])
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        report = {"destination": target, "status": "file", "reason": str(error)}
        (directory / "publish.json").write_text(json.dumps(report, indent=2) + "\n")
        print(f"lcars standup: {error}; kept file {directory / 'index.html'}", file=sys.stderr)
