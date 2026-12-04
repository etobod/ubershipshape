import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tests.loader import load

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


if __name__ == "__main__":
    unittest.main()
