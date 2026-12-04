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
dumps = load("ush-events", "dumps")


def new_folder(test):
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    return Path(folder.name).absolute()


class TestDumps(unittest.TestCase):
    def setUp(self):
        self.data_dir = new_folder(self)
        self.machine = fixtures.FakeMachine(new_folder(self))

    def run_dumps(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = dumps.main(["--data-dir", str(self.data_dir), *args], now=fixtures.NOW,
                              **self.machine.functions())
        return code, json.loads(out.getvalue())

    def test_partial_injection(self):
        given = self.machine.functions()
        missing = ("copy", "remove", "disk_usage")
        for name in missing:
            del given[name]
        with self.assertRaises(TypeError) as caught:
            dumps.main(["--data-dir", str(self.data_dir)], now=fixtures.NOW, **given)
        for name in missing:
            self.assertIn(name, str(caught.exception))
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_listing_is_read_only(self):
        code, printed = self.run_dumps()
        self.assertEqual(code, 0)
        self.assertEqual(set(printed), {"generated_at", "inventory"})
        self.assertEqual(printed["generated_at"], fixtures.NOW.isoformat())
        inventory = printed["inventory"]
        self.assertEqual(inventory["status"], "read")
        self.assertEqual(inventory["settings"],
                         {"crash_dump_enabled": 3, "minidump_dir": self.machine.minidump_dir,
                          "dump_file": self.machine.values["DumpFile"], "defaulted": []})
        [entry] = inventory["files"]
        self.assertEqual((entry["name"], entry["path"], entry["size"], entry["readable"]),
                         (fixtures.DUMP_NAME, self.machine.dump_path,
                          len(fixtures.DUMP_BYTES), True))
        self.assertEqual((self.machine.copies, self.machine.removed), ([], []))
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_bad_copy_keeps_source(self):
        self.machine = fixtures.FakeMachine(new_folder(self), copy_bytes=b"Other bytes.\n")
        code, printed = self.run_dumps("--copy", "--delete-source")
        self.assertEqual(code, 1)
        [result] = printed["results"]
        self.assertFalse(result["verified"])
        self.assertIn("did not match the source", result["reason"])
        self.assertEqual((result["source_deleted"], result["source_kept"]), (False, True))
        self.assertEqual(len(self.machine.copies), 1)
        self.assertEqual(self.machine.removed, [])
        dumps_dir = self.data_dir / "dumps"
        self.assertEqual([path.name for path in dumps_dir.iterdir()], [dumps.MANIFEST])
        [entry] = dumps.read_manifest(dumps_dir / dumps.MANIFEST)
        self.assertEqual((entry["copy"], entry["verified"], entry["source_deleted"]),
                         (None, False, False))

    def test_verified_copy_then_remove(self):
        self.machine.manifest = self.data_dir / "dumps" / dumps.MANIFEST
        code, printed = self.run_dumps("--copy", "--delete-source")
        self.assertEqual(code, 0)
        [result] = printed["results"]
        source_hash = hashlib.sha256(fixtures.DUMP_BYTES).hexdigest()
        self.assertEqual((result["status"], result["verified"], result["sha256"],
                          result["source_deleted"]), ("copied", True, source_hash, True))
        dumps_dir = self.data_dir / "dumps"
        copy = Path(result["copy"])
        self.assertEqual(copy.parent, dumps_dir)
        self.assertEqual(copy.read_bytes(), fixtures.DUMP_BYTES)
        self.assertEqual(sorted(path.name for path in dumps_dir.iterdir()),
                         sorted([copy.name, dumps.MANIFEST]))
        [entry] = dumps.read_manifest(dumps_dir / dumps.MANIFEST)
        self.assertEqual((entry["copy"], entry["sha256"], entry["verified"],
                          entry["source_deleted"]), (str(copy), source_hash, True, True))
        self.assertEqual(self.machine.removed, [self.machine.dump_path])
        # The verified copy is on record before the source goes.
        self.assertNotIn(None, self.machine.manifest_at_remove,
                         "the source was removed before the manifest was written")
        [[before]] = self.machine.manifest_at_remove
        self.assertEqual((before["copy"], before["sha256"], before["verified"],
                          before["source_deleted"]), (str(copy), source_hash, True, False))

    def test_copy_shows_progress(self):
        names = (fixtures.DUMP_NAME, fixtures.SECOND_DUMP_NAME)
        self.machine = fixtures.FakeMachine(new_folder(self), dump_names=names)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("progress.enabled", return_value=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = dumps.main(["--data-dir", str(self.data_dir), "--copy"], now=fixtures.NOW,
                              **self.machine.functions())
        self.assertEqual(code, 0)
        self.assertEqual(len(self.machine.copies), 2)
        lines = err.getvalue().splitlines()
        self.assertEqual(len(lines), 4, lines)
        # One line before and one after each dump's copy, counted n / total.
        for line, counter in zip(lines, ("1 / 2", "1 / 2", "2 / 2", "2 / 2")):
            self.assertIn(counter, line)
            other = "2 / 2" if counter == "1 / 2" else "1 / 2"
            self.assertNotIn(other, line)
        # The outcome only: no line names a dump or a path.
        named = [*names, *self.machine.dump_paths, self.machine.minidump_dir,
                 str(self.data_dir)]
        for line in lines:
            for text in named:
                self.assertNotIn(text, line)


if __name__ == "__main__":
    unittest.main()
