import contextlib
import importlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tests.loader import load

fixtures = importlib.import_module("tests.ush-common.fixtures")
accepted = load("ush-common", "accepted")

# An invented autostart key holding a character outside cp1250.
KEY = "run:HKCU:Example \u0416"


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
    def test_accept_on_cp1250(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).absolute()
        data_dir = root / "data"
        inventory_detail = root / "inventory-detail.json"
        inventory_detail.write_text(json.dumps({"autostart": [{
            "id": "x1", "key": KEY, "source": "run_hkcu", "kind": "run",
            "command": "example.exe", "targets": [], "facts": []}]}), encoding="utf-8")
        runall_detail = root / "runall-detail.json"
        runall_detail.write_text(json.dumps({"children": [{
            "skill": "ush-inventory", "status": "ok",
            "summary": {"detail_file": str(inventory_detail)}}]}), encoding="utf-8")
        code, printed, error = run_on_cp1250(accepted.main, [
            "--accept", "ush-inventory x1", "--detail-file", str(runall_detail),
            "--data-dir", str(data_dir)])
        self.assertIsNone(error)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(printed), {
            "ok": True, "key": KEY, "kind": "autostart",
            "path": str(data_dir / "state" / "accepted.json")})


def run_quiet(main, argv):
    """``main(argv)`` with its output discarded; returns the exit code."""
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return main(argv)


def parsed(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


class TestWrites(unittest.TestCase):
    """AC-08 of loc/inbox/117-plan-1-medium-test-gaps-footprints-runme-writes.md, written
    by loc-qa."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).absolute()
        self.data_dir = self.root / "data"
        self.first = fixtures.accepted_entry("run:HKCU:Example One", "x1")
        self.second = fixtures.accepted_entry("run:HKCU:Example Two", "x2")

    def test_remove_then_undo(self):
        path = fixtures.write_accepted(self.data_dir, [self.first, self.second])
        both = {"schema_version": 1, "entries": [self.first, self.second]}
        self.assertEqual(parsed(path), both)
        detail = fixtures.runall_accepted_detail(self.root, [self.first, self.second])
        code = run_quiet(accepted.main, ["--remove", "ush-runall a1", "--detail-file",
                                         str(detail), "--data-dir", str(self.data_dir)])
        self.assertEqual(code, 0)
        self.assertEqual(parsed(path), {"schema_version": 1, "entries": [self.second]})
        self.assertEqual(parsed(self.data_dir / "state" / "accepted.previous.json"), both)
        code = run_quiet(accepted.main, ["--undo", "--data-dir", str(self.data_dir)])
        self.assertEqual(code, 0)
        self.assertEqual(parsed(path), both)

    def test_undo_without_previous(self):
        path = fixtures.write_accepted(self.data_dir, [self.first, self.second])
        before = path.read_bytes()
        code = run_quiet(accepted.main, ["--undo", "--data-dir", str(self.data_dir)])
        self.assertEqual(code, 1)
        self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
