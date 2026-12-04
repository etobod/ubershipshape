import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from tests.loader import load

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


if __name__ == "__main__":
    unittest.main()
