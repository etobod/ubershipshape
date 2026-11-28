import unittest
from pathlib import Path

from tests.loader import load

datadir = load("ush-common", "datadir")


class SmokeTest(unittest.TestCase):
    def test_relative_data_dir_becomes_absolute(self):
        path = datadir.resolve("some-relative-dir", environ={}, default=None)
        self.assertEqual(path, Path.cwd().absolute() / "some-relative-dir")
        self.assertTrue(path.is_absolute())


if __name__ == "__main__":
    unittest.main()
