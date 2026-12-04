import json
import tempfile
import unittest
from pathlib import Path

from tests.loader import load

psrun = load("ush-common", "psrun")

# The typographic single quotes PowerShell also reads as a quote character.
LEFT = "\u2018"
RIGHT = "\u2019"
LOW = "\u201a"
REVERSED = "\u201b"


class TestPsQuote(unittest.TestCase):
    def test_typographic_quotes_doubled(self):
        text = f"a'b{RIGHT}c{LEFT}d{LOW}e{REVERSED}f"
        expected = (f"'a''b{RIGHT}{RIGHT}c{LEFT}{LEFT}d{LOW}{LOW}"
                    f"e{REVERSED}{REVERSED}f'")
        self.assertEqual(psrun.ps_quote(text), expected)


def write_a(job, script, out_path):
    """A fake run_ps: the job wrote one object and exited 0."""
    Path(out_path).write_text(json.dumps({"a": 1}), encoding="utf-8")
    return 0, ""


class TestRunJob(unittest.TestCase):
    def test_load_hook(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        out_path = Path(folder.name) / "job.json"
        loaded = psrun.run_job(write_a, "job", "$result = 1", out_path,
                               load=lambda path: [{"b": 2}])
        self.assertEqual(loaded, {"status": "read", "reason": None, "rows": [{"b": 2}]})
        default = psrun.run_job(write_a, "job", "$result = 1", out_path)
        self.assertEqual(default, {"status": "read", "reason": None, "rows": [{"a": 1}]})


if __name__ == "__main__":
    unittest.main()
