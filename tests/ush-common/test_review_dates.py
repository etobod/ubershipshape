import contextlib
import importlib
import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from tests.loader import load

fixtures = importlib.import_module("tests.ush-common.fixtures")
review_dates = load("ush-common", "review_dates")

# An invented program name holding a character outside cp1250.
NAME = "Example \u0416 Tool"


def run_on_cp1250(main, argv):
    """``main(argv)`` with stdout a strict cp1250 text stream, as on a Polish console;
    returns ``(exit code, printed text, UnicodeEncodeError or None)``."""
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1250", errors="strict", newline="")
    error, code = None, None
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        try:
            code = main(argv)
        except UnicodeEncodeError as exc:
            error = exc
    out.flush()
    return code, raw.getvalue().decode("cp1250"), error


class TestConsole(unittest.TestCase):
    def test_list_on_cp1250(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        detail = Path(folder.name).absolute() / "runall-detail.json"
        detail.write_text(json.dumps({"review": [{
            "id": "r1", "kind": "program", "key": "win32:example", "name": NAME,
            "state": "due"}]}), encoding="utf-8")
        code, printed, error = run_on_cp1250(review_dates.main, [
            "--list", "--detail-file", str(detail)])
        self.assertIsNone(error)
        self.assertEqual(code, 0)
        listed = json.loads(printed)
        self.assertEqual(listed["items"], [{"id": "r1", "kind": "program", "name": NAME,
                                            "prefix": "win32:", "state": "due"}])


def run_quiet(main, argv):
    """``main(argv)`` with its output discarded; returns the exit code."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return main(argv)


def parsed(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


class TestWrites(unittest.TestCase):
    """AC-09 of loc/inbox/117-plan-1-medium-test-gaps-footprints-runme-writes.md, written
    by loc-qa."""

    def test_set_then_undo(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).absolute()
        data_dir = root / "data"
        path = data_dir / "state" / "review-dates.json"
        detail = fixtures.runall_review_detail(root, [fixtures.review_item(
            "r1", "win32:hklm64:ExampleTool", "Example Tool")])

        def set_period(period):
            return run_quiet(review_dates.main, ["--set", f"r1={period}", "--detail-file",
                                                 str(detail), "--data-dir", str(data_dir)])

        def entry(period, due):
            return {"kind": "program", "key": "win32:hklm64:ExampleTool",
                    "name": "Example Tool", "decided_on": "2026-03-10", "period": period,
                    "review_on": due}

        with mock.patch.object(review_dates, "local_date", lambda now: date(2026, 3, 10)):
            self.assertEqual(set_period("1y"), 0)
            first = parsed(path)
            self.assertEqual(first, {"schema_version": 1, "entries": [entry("1y", "2027-03-10")]})
            self.assertEqual(set_period("6m"), 0)
            self.assertEqual(parsed(path),
                             {"schema_version": 1, "entries": [entry("6m", "2026-09-10")]})
        code = run_quiet(review_dates.main, ["--undo", "--data-dir", str(data_dir)])
        self.assertEqual(code, 0)
        self.assertEqual(parsed(path), first)


if __name__ == "__main__":
    unittest.main()
