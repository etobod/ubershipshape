import contextlib
import hashlib
import importlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.loader import load

fixtures = importlib.import_module("tests.ush-events.fixtures")
logs = load("ush-events", "logs")
dumps = load("ush-events", "dumps")

STATE = {"RecordCount": 5, "OldestRecordId": 11, "NewestRecordId": 15}
WHOLE = {"Count": 5, "Minimum": 11, "Maximum": 15}
GAP = {"Count": 4, "Minimum": 11, "Maximum": 15}
OUTPUT_KEYS = {"generated_at", "log", "exports_dir", "manifest", "clear_requested", "export",
               "clear", "error"}


class TestLogs(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data_dir = Path(folder.name).absolute()

    def run_logs(self, run, is_admin, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = logs.main(["--data-dir", str(self.data_dir), "--export", "System", *args],
                             run=run, is_admin=is_admin, now=fixtures.NOW)
        return code, json.loads(out.getvalue())

    def clear_jobs(self, run):
        return [job for job in run.jobs if job.startswith("clear:")]

    def test_partial_injection(self):
        run, is_admin = fixtures.FakeRun(self, STATE, WHOLE), fixtures.FakeIsAdmin(True)
        argv = ["--data-dir", str(self.data_dir), "--export", "System"]
        machine = mock.Mock(side_effect=AssertionError("the test reached the machine"))
        with mock.patch.multiple(logs, default_run=machine, default_is_admin=machine):
            for given in ({"run": run}, {"is_admin": is_admin}):
                expect = self.assertRaisesRegex(TypeError, "run and is_admin")
                with self.subTest(given=sorted(given)), expect:
                    logs.main(argv, now=fixtures.NOW, **given)
        machine.assert_not_called()
        self.assertEqual((run.jobs, is_admin.calls), ([], 0))
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_verified_export(self):
        run, is_admin = fixtures.FakeRun(self, STATE, WHOLE), fixtures.FakeIsAdmin(True)
        code, printed = self.run_logs(run, is_admin)
        self.assertEqual(code, 0)
        self.assertEqual(set(printed), OUTPUT_KEYS)
        export = printed["export"]
        self.assertEqual((export["verified"], export["reason"]), (True, None))
        self.assertEqual((export["record_count"], export["min_record_id"],
                          export["max_record_id"]), (5, 11, 15))
        self.assertIsNone(printed["clear"])
        exports = self.data_dir / "exports"
        self.assertEqual((printed["exports_dir"], printed["manifest"]),
                         (str(exports), str(exports / dumps.MANIFEST)))
        exported = Path(export["file"])
        self.assertEqual(exported.parent, exports)
        self.assertEqual(exported.name, f"System-{fixtures.NOW:%Y%m%d-%H%M%S}.evtx")
        self.assertEqual(export["sha256"], hashlib.sha256(exported.read_bytes()).hexdigest())
        self.assertEqual(run.jobs, ["state:System", "export:System", "read:export"])
        [entry] = dumps.read_manifest(Path(printed["manifest"]))
        self.assertEqual((entry["log"], entry["kind"], entry["file"], entry["verified"],
                          entry["sha256"]),
                         ("System", "export", export["file"], True, export["sha256"]))
        self.assertEqual(self.clear_jobs(run), [])

    def test_unverified_export_never_clears(self):
        run, is_admin = fixtures.FakeRun(self, STATE, GAP), fixtures.FakeIsAdmin(True)
        code, printed = self.run_logs(run, is_admin, "--clear")
        self.assertEqual(code, 1)
        self.assertFalse(printed["export"]["verified"])
        self.assertIn("records are missing", printed["export"]["reason"])
        self.assertIsNone(printed["clear"])
        self.assertEqual(is_admin.calls, 0)
        self.assertEqual(self.clear_jobs(run), [])

    def test_clear_needs_admin(self):
        run, is_admin = fixtures.FakeRun(self, STATE, WHOLE), fixtures.FakeIsAdmin(False)
        code, printed = self.run_logs(run, is_admin, "--clear")
        self.assertEqual(code, 1)
        self.assertTrue(printed["export"]["verified"])
        self.assertEqual(printed["clear"]["cleared"], False)
        self.assertEqual(is_admin.calls, 1)
        self.assertEqual(self.clear_jobs(run), [])


class TestQuoting(unittest.TestCase):
    def test_export_path_typographic_quote(self):
        # A data directory whose name holds a typographic quote, which PowerShell also reads
        # as a single quote: inside a '...' literal it must be doubled.
        folder = tempfile.TemporaryDirectory(prefix="ush\u2019logs-")
        self.addCleanup(folder.cleanup)
        data_dir = Path(folder.name).absolute()
        self.assertIn("\u2019", data_dir.name)
        run, is_admin = fixtures.FakeRun(self, STATE, WHOLE), fixtures.FakeIsAdmin(True)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = logs.main(["--data-dir", str(data_dir), "--export", "System"],
                             run=run, is_admin=is_admin, now=fixtures.NOW)
        self.assertEqual(code, 0)
        export_path = str(data_dir / "exports" / f"System-{fixtures.NOW:%Y%m%d-%H%M%S}.evtx")
        self.assertEqual(json.loads(out.getvalue())["export"]["file"], export_path)
        [command] = [command for job, command in run.commands if job == "read:export"]
        script = command if isinstance(command, str) else "\n".join(map(str, command))
        quoted = "'" + export_path.replace("\u2019", "\u2019\u2019") + "'"
        self.assertIn(quoted, script)
        self.assertNotIn(export_path, script)


if __name__ == "__main__":
    unittest.main()
