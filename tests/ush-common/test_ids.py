import tempfile
import unittest
from pathlib import Path

from tests.loader import load

ids = load("ush-common", "ids")

SKILL = "ush-test"
TODAY = "2026-03-10"
LATER = "2026-03-11"


def key_of(item):
    return item["key"]


def items(*keys):
    return [{"key": key} for key in keys]


class IdsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name).absolute()
        self.path = self.state / f"{SKILL}.ids.json"

    def first_run(self):
        """Assign keys a and b, save the map and return it as loaded back."""
        id_map, reason = ids.load_map(self.state, SKILL)
        self.assertEqual((id_map, reason), (ids.empty_map(SKILL), None))
        given = items("a", "b")
        self.assertEqual(ids.assign(id_map, "x", given, key_of, TODAY), [])
        self.assertEqual([item["id"] for item in given], ["x1", "x2"])
        self.assertIsNone(ids.save_map(self.state, SKILL, id_map, TODAY))
        return ids.load_map(self.state, SKILL)

    def test_ids_stable_across_runs(self):
        id_map, reason = self.first_run()
        self.assertIsNone(reason)
        given = items("b", "c", "a", "c")
        repeated = ids.assign(id_map, "x", given, key_of, LATER)
        self.assertEqual(repeated, ["c"])
        self.assertEqual([item["id"] for item in given], ["x2", "x3", "x1", "x4"])
        self.assertEqual(id_map["prefixes"]["x"], {
            "next": 5,
            "keys": {"a": {"n": 1, "seen": LATER}, "b": {"n": 2, "seen": LATER},
                     "c": {"n": 3, "seen": LATER}},
        })

    def test_foreign_map_not_replaced(self):
        self.first_run()
        saved = self.path.read_bytes()
        # A run that could not read the saved map started from an empty one.
        foreign = ids.empty_map(SKILL)
        ids.assign(foreign, "x", items("z"), key_of, LATER)
        reason = ids.save_map(self.state, SKILL, foreign, LATER)
        self.assertIsInstance(reason, str)
        self.assertTrue(reason.startswith(f"{SKILL}.ids.json "), reason)
        self.assertFalse(reason.startswith(ids.SAVED_BUT), reason)
        self.assertEqual(self.path.read_bytes(), saved)

    def test_bad_map_file(self):
        self.state.mkdir(parents=True, exist_ok=True)
        self.path.write_text("{not json", encoding="utf-8")
        before = self.path.read_bytes()
        id_map, reason = ids.load_map(self.state, SKILL)
        self.assertEqual(id_map, ids.empty_map(SKILL))
        self.assertIsInstance(reason, str)
        self.assertTrue(reason.startswith(f"{SKILL}.ids.json: "), reason)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.state.iterdir()), [f"{SKILL}.ids.json"])


if __name__ == "__main__":
    unittest.main()
