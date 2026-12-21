"""The shared string-reader contract, including every legacy consumer."""
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from clock_harness import guard_clock_suite as setUpModule

ROOT = Path(__file__).resolve().parents[2]
CONSUMERS = {
    "lcars-answer/answer.sh": "json_str",
    "lcars-approve/approve.sh": "json_str",
    "lcars-feedback/feedback.sh": "json_str",
    "lcars-launch/launch.sh": "json_str",
    "lcars-log/log.sh": "json_str",
    "lcars-pause/pause.sh": "json_str",
    "lcars-respond/respond.sh": "json_str",
    "lcars-status/status.sh": "json_str",
    "lcars-resolve-logs/resolve-logs.sh": "json_str",
    "lcars-eeh/eeh.sh": "json_str",
    "lcars-run/run.sh": "json_str",
    "lcars/lcars.sh": "json_str",
    "lcars/resolve.sh": "_lr_json_str",
    "lcars-run/merge-guard.sh": "gate_json_str",
    "lcars-run/notify.sh": "cfg_str",
}


class JsonReader(unittest.TestCase):
    def check_value(self, value):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "state.json"
            path.write_text(json.dumps({"title": value}, ensure_ascii=True) + "\n")
            for consumer, old_name in CONSUMERS.items():
                with self.subTest(consumer=consumer):
                    source = (ROOT / "skills" / consumer).read_text()
                    old = re.search(
                        rf"^{old_name}\(\).*?(?:\n\}}|; \}})", source, re.M | re.S)
                    if old:
                        code = old.group()
                        call = f'{old_name} "$1" title'
                        if old_name == "cfg_str":
                            call = 'CFG="$1"; cfg_str title'
                    else:
                        self.assertIn("lcars_json_string", source)
                        self.assertIn("lcars-common.sh", source)
                        loader = re.search(
                            r'^\.\s+"\$\{LCARS_COMMON_LIB:.*\}\"\s*\|\| exit 1$',
                            source, re.M)
                        self.assertIsNotNone(loader, consumer)
                        code = ('LCARS_COMMON_LIB="$2/skills/lcars-init/lcars-common.sh"\n'
                                + loader.group())
                        call = 'lcars_json_string "$1" title'
                    result = subprocess.run(
                        ["bash", "-c", code + "\n" + call, "reader", str(path), str(ROOT)],
                        text=True, capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.rstrip("\n"), value)

    def test_escaped_quote_round_trips_every_consumer(self):
        self.check_value('The header says "Last backup today" for 2099')

    def test_backslash_newline_and_unicode_round_trip_every_consumer(self):
        self.check_value("Backup C:\\notes\ncafé — 東京")

    def test_no_private_string_readers_remain(self):
        copies = []
        for path in (ROOT / "skills").rglob("*"):
            if not path.is_file():
                continue
            for match in re.finditer(
                    r"^[ \t]*(?:function[ \t]+)?(?:\w*_)?(?:json_str|cfg_str)"
                    r"[ \t]*(?:\(\)|\{)",
                    path.read_text(errors="replace"), re.M):
                copies.append(str(path.relative_to(ROOT)) + ": " + match.group())
        self.assertEqual(copies, [], "\n".join(copies))


if __name__ == "__main__":
    unittest.main()
