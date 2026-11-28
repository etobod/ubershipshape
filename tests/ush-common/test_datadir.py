import tempfile
import unittest
from pathlib import Path

from tests.loader import load

datadir = load("ush-common", "datadir")


class DataDirTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name).absolute()
        self.arg = root / "from-arg"
        self.env = root / "from-env"
        self.default = root / "from-default"

    def test_order(self):
        environ = {"USH_DATA_DIR": str(self.env)}
        cases = [
            (str(self.arg), environ, str(self.default), self.arg),
            (str(self.arg), {}, str(self.default), self.arg),
            (None, environ, str(self.default), self.env),
            (None, environ, None, self.env),
            (None, {}, str(self.default), self.default),
        ]
        for arg, env, default, expected in cases:
            with self.subTest(arg=arg, environ=env, default=default):
                self.assertEqual(datadir.resolve(arg, environ=env, default=default), expected)

    def test_errors(self):
        cases = {
            "relative USH_DATA_DIR": (None, {"USH_DATA_DIR": "relative-dir"}, str(self.default)),
            "empty --data-dir": ("", {}, str(self.default)),
            # Absolute, so only the ${ rule can reject it.
            "default holding ${": (None, {}, str(self.default / "${CLAUDE_PLUGIN_DATA}")),
            "none of the three": (None, {}, None),
        }
        for label, (arg, env, default) in cases.items():
            with self.subTest(label), self.assertRaises(datadir.DataDirError):
                datadir.resolve(arg, environ=env, default=default)


if __name__ == "__main__":
    unittest.main()
