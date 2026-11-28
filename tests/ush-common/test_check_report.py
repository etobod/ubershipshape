import contextlib
import importlib
import io
import tempfile
import unittest
from datetime import timedelta, timezone

from tests.loader import load

check_report = load("ush-common", "check_report")
fixtures = importlib.import_module("tests.ush-common.fixtures")


def fixed_local(moment):
    return moment.astimezone(timezone(timedelta(hours=1)))


class CheckReportTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.summary = fixtures.summary(self.folder.name)

    def run_check(self, body, **markers):
        path, lines = fixtures.report(self.folder.name, self.summary, body, **markers)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = check_report.main([str(path)], fixed_local)
        return code, out.getvalue().splitlines(), err.getvalue(), lines

    def test_correct_report_ok(self):
        code, out, err, _ = self.run_check(["- g1 alpha.exe: 512 MB", "- g2 beta.exe: 64 MB"])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out[0].startswith("OK: "), out)

    def test_unbacked_number(self):
        code, out, _, lines = self.run_check(
            ["- g1 alpha.exe: 512 MB, najwiekszy proces 300 MB", "- g2 beta.exe: 64 MB"])
        number = lines.index("- g1 alpha.exe: 512 MB, najwiekszy proces 300 MB") + 1
        self.assertNotEqual(code, 0)
        unbacked = [line for line in out if line.startswith("line ")]
        self.assertEqual(len(unbacked), 1, out)
        self.assertTrue(unbacked[0].startswith(f"line {number}: 300 "), unbacked)

    def test_detail_item_backs_number(self):
        code, out, err, _ = self.run_check(
            ["<!-- ush:detail g1 -->", "- g1 alpha.exe: 512 MB, najwiekszy proces 300 MB",
             "- g2 beta.exe: 64 MB"])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out[0].startswith("OK: "), out)

    def test_unnamed_item(self):
        code, out, _, _ = self.run_check(["- g1 alpha.exe: 512 MB"])
        self.assertNotEqual(code, 0)
        missing = [line for line in out if line.startswith("not named in the report: ")]
        self.assertEqual(len(missing), 1, out)
        self.assertRegex(missing[0], r"^not named in the report: g2\b")

    def test_missing_markers(self):
        body = ["- g1 alpha.exe: 512 MB", "- g2 beta.exe: 64 MB"]
        for markers in ({"summary_line": False}, {"not_checked": False}):
            with self.subTest(markers=markers):
                code, out, err, _ = self.run_check(body, **markers)
                self.assertNotEqual(code, 0)
                self.assertEqual(out, [])
                self.assertTrue(err.startswith("FAILED: "), err)


if __name__ == "__main__":
    unittest.main()
