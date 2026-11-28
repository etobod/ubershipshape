import importlib
import json
import re
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from tests.loader import ROOT, load

fixtures = importlib.import_module("tests.ush-health.fixtures")
health = load("ush-health", "health")

CONTRACT = ROOT / "skills" / "ush-health" / "references" / "summary-contract.md"
# The sources summary-contract.md marks "Needs administrator: yes".
ADMIN_SOURCES = ("disk_reliability", "restore_points", "winre")
NEEDS_ADMIN = "needs administrator"
# The sources a non-elevated run whose jobs all give no rows cannot call empty:
# pending_updates needs one search result object and antivirus a Defender status.
UNREADABLE_WHEN_EMPTY = ADMIN_SOURCES + ("pending_updates", "antivirus")


def contract_section(heading):
    """The text of summary-contract.md under ``## <heading>`` up to the next heading."""
    text = CONTRACT.read_text(encoding="utf-8")
    return text.split(f"\n## {heading}\n", 1)[1].split("\n#", 1)[0]


def table_rows(section):
    """The body rows of the first table of ``section`` (after its ``|---`` line)."""
    lines = section.splitlines()
    start = next(n for n, line in enumerate(lines) if line.startswith("|---")) + 1
    rows = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        rows.append(line)
    return rows


def contract_keys():
    """The summary keys of "Summary fields": the shared fields named in the parentheses
    after "Besides the shared fields" (quoted values skipped) and the backticked name in
    the first cell of each table row."""
    section = contract_section("Summary fields")
    shared = section.split("Besides the shared fields (", 1)[1].split(")", 1)[0]
    keys = {name for name in re.findall(r"`([^`]+)`", shared) if not name.startswith('"')}
    for row in table_rows(section):
        keys.update(re.findall(r"`([^`]+)`", row.split("|")[1]))
    return keys


def contract_sources():
    """The source names of "Sources": the backticked name in the first cell of each row
    of its table, in order."""
    return [re.findall(r"`([^`]+)`", row.split("|")[1])[0]
            for row in table_rows(contract_section("Sources"))]


def statuses(summary):
    return {entry["name"]: entry["status"] for entry in summary["sources"]}


def empty_statuses():
    """The status of each source in a non-elevated run whose jobs all give no rows."""
    return {name: ("unreadable" if name in UNREADABLE_WHEN_EMPTY else "empty")
            for name in contract_sources()}


def not_checked_for(summary, name):
    return [entry for entry in summary["not_checked"] if entry["what"] == name]


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def fail_machine(*args, **kwargs):
    raise AssertionError("the test reached the machine")


SENSOR = "ROOT\\EXAMPLE\\0001"
READER = "ROOT\\EXAMPLE\\0002"


def first_run(test):
    """A run with one disk D1 and one failing device P1 in ``test.data_dir``; returns its
    summary."""
    fake = fixtures.FakePs(test, {
        "physical_disks": [fixtures.disk_row("EXAMPLE-DISK-0001")],
        "devices": [fixtures.device_row(SENSOR, "Example Sensor")],
    })
    return fixtures.run_summary(test, health, test.data_dir, fake)


class TestContract(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data_dir = Path(folder.name).absolute()

    def test_partial_injection(self):
        fake = fixtures.FakePs(self)
        args = ["--data-dir", str(self.data_dir)]
        with mock.patch.object(health, "default_run_ps", fail_machine), \
                mock.patch.object(health, "default_is_admin", fail_machine):
            with self.assertRaises(TypeError):
                health.main(args, run_ps=fake)
            with self.assertRaises(TypeError):
                health.main(args, is_admin=lambda: False)
        self.assertEqual(fake.calls, [])
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_empty_run(self):
        fake = fixtures.FakePs(self)
        code, printed, _ = fixtures.run_main(health, self.data_dir, fake)
        self.assertEqual(code, 0)
        summary = json.loads(printed)
        stamp = fixtures.NOW.strftime("%Y%m%d-%H%M%S")
        summary_file = self.data_dir / "work" / f"health-{stamp}.summary.json"
        self.assertEqual(read_json(summary_file), summary)
        self.assertEqual(summary["summary_file"], str(summary_file))
        self.assertTrue(Path(summary["detail_file"]).is_file())

        self.assertEqual(set(summary), contract_keys())
        self.assertEqual(summary["skill"], "ush-health")
        self.assertIs(summary["elevated"], False)
        self.assertEqual([entry["name"] for entry in summary["sources"]], contract_sources())
        self.assertEqual(statuses(summary), empty_statuses())
        for name in ADMIN_SOURCES:
            self.assertEqual(not_checked_for(summary, name),
                             [{"what": name, "reason": NEEDS_ADMIN}])
        self.assertEqual([entry["what"] for entry in summary["not_checked"]],
                         ["disk_reliability", "tpm_wmi", "pending_updates", "defender",
                          "restore_points", "winre"])
        self.assertEqual((summary["disks"], summary["volumes"], summary["devices"],
                          summary["updates"]["failures"]), ([], [], [], []))
        self.assertEqual(summary["truncated"], 0)
        self.assertEqual(summary["comparison"],
                         dict.fromkeys(("disks", "volumes", "devices", "os"), "no_baseline"))
        self.assertEqual(summary["baseline"]["status"], "none")
        self.assertEqual([job for job in fake.calls if job in fixtures.ADMIN_JOBS], [])

    def test_elevated_run(self):
        fake = fixtures.FakePs(self, admin=True)
        summary = fixtures.run_summary(self, health, self.data_dir, fake, admin=True)
        self.assertEqual([job for job in fake.calls if job in fixtures.ADMIN_JOBS],
                         list(fixtures.ADMIN_JOBS))
        self.assertIs(summary["elevated"], True)
        self.assertEqual([statuses(summary)[name] for name in ("disk_reliability",
                                                               "restore_points")],
                         ["empty", "empty"])
        state = self.data_dir / "state"
        self.assertTrue((state / "ush-health.elevated.json").is_file())
        self.assertFalse((state / "ush-health.json").exists())

    def test_unreadable_source(self):
        error = "Get-PhysicalDisk : Access denied (invented)"
        fake = fixtures.FakePs(self, {"physical_disks": fixtures.failed(1, error)})
        summary = fixtures.run_summary(self, health, self.data_dir, fake)
        self.assertEqual(statuses(summary), {**empty_statuses(), "physical_disks": "unreadable"})
        self.assertEqual(not_checked_for(summary, "physical_disks"),
                         [{"what": "physical_disks", "reason": error}])
        self.assertIsNone(summary["disks"])

    def first_run(self):
        return first_run(self)

    def test_second_run_changes(self):
        first = self.first_run()
        [disk_before], [sensor_before] = first["disks"], first["devices"]
        # P2 comes first, so a numbering from scratch would give it P1's id.
        fake = fixtures.FakePs(self, {
            "physical_disks": [fixtures.disk_row("EXAMPLE-DISK-0001")],
            "devices": [fixtures.device_row(READER, "Example Reader"),
                        fixtures.device_row(SENSOR, "Example Sensor",
                                            problem="CM_PROB_DISABLED")],
        })
        summary = fixtures.run_summary(self, health, self.data_dir, fake, now=fixtures.LATER)
        self.assertEqual(summary["baseline"]["status"], "compared")
        self.assertEqual(summary["comparison"]["devices"], "compared")
        [disk_after] = summary["disks"]
        devices = {device["name"]: device["id"] for device in summary["devices"]}
        self.assertEqual(disk_after["id"], disk_before["id"])
        self.assertEqual(devices["Example Sensor"], sensor_before["id"])
        self.assertNotEqual(devices["Example Reader"], sensor_before["id"])
        self.assertEqual(summary["changes"], [
            {"id": "c1", "source": "devices", "kind": "changed",
             "item": sensor_before["id"], "name": "Example Sensor",
             "fields": {"problem": {"before": "CM_PROB_FAILED_START",
                                    "after": "CM_PROB_DISABLED"}}},
            {"id": "c2", "source": "devices", "kind": "added",
             "item": devices["Example Reader"], "name": "Example Reader", "fields": {}},
        ])

    def test_detail_starts_no_job(self):
        first = self.first_run()
        [sensor], detail_file = first["devices"], first["detail_file"]
        fake = fixtures.FakePs(self)
        code, printed, _ = fixtures.run_main(
            health, self.data_dir, fake,
            args=("--detail", sensor["id"], "--detail-file", detail_file))
        self.assertEqual(code, 0)
        self.assertEqual(fake.calls, [])
        self.assertEqual(json.loads(printed),
                         {"id": sensor["id"], "name": "Example Sensor", "class": "System",
                          "status": "Error", "problem": "CM_PROB_FAILED_START",
                          "instance_id": SENSOR})
        code, _, _ = fixtures.run_main(
            health, self.data_dir, fake,
            args=("--detail", "p999", "--detail-file", detail_file))
        self.assertEqual(code, 1)
        self.assertEqual(fake.calls, [])

    def test_budget_cuts_failures_only(self):
        rows = fixtures.failed_updates(300)
        fake = fixtures.FakePs(self, {"update_history": rows})
        code, printed, _ = fixtures.run_main(health, self.data_dir, fake)
        self.assertEqual(code, 0)
        text = printed.rstrip("\n")
        self.assertLessEqual(len(text), health.SUMMARY_MAX_CHARS)
        summary = json.loads(text)
        self.assertGreater(summary["truncated"], 0)
        detail = read_json(summary["detail_file"])["update_failures"]
        self.assertEqual(len(detail), len(rows))
        kept = summary["updates"]["failures"]
        self.assertGreater(len(kept), 0)
        self.assertEqual(len(kept) + summary["truncated"], len(detail))
        self.assertEqual(kept, detail[:len(kept)])
        self.assertEqual(not_checked_for(summary, "summary budget"), [])

        # The same run with no budget: only updates.failures and truncated differ.
        uncut_dir = self.data_dir / "uncut"
        with mock.patch.object(health, "SUMMARY_MAX_CHARS", 10 ** 9):
            uncut = fixtures.run_summary(self, health, uncut_dir,
                                         fixtures.FakePs(self, {"update_history": rows}))
        self.assertEqual(uncut["truncated"], 0)
        self.assertEqual(uncut["updates"]["failures"], detail)

        def rest(data, folder):
            text = json.dumps(data).replace(json.dumps(str(folder))[1:-1], "<data dir>")
            data = json.loads(text)
            del data["truncated"]
            del data["updates"]["failures"]
            return data

        self.assertEqual(rest(summary, self.data_dir), rest(uncut, uncut_dir))


PROFILE_FILE = ROOT / "skills" / "ush-health" / "data" / "report-profile.json"
CLEAN_TITLE = "Example Printer Driver Update for Example Device Family"
FAILED_AT = fixtures.NOW - timedelta(days=20)
SUCCEEDED_AT = fixtures.NOW - timedelta(days=10)


def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def resolve(data, dotted):
    for part in dotted.split("."):
        data = data[part]
    return data


def keys_at_any_depth(data):
    found = set()
    if isinstance(data, dict):
        found.update(data)
        for value in data.values():
            found |= keys_at_any_depth(value)
    elif isinstance(data, list):
        for value in data:
            found |= keys_at_any_depth(value)
    return found


def ids_in(data):
    """Every ``id`` value at any depth of ``data``."""
    found = []
    if isinstance(data, dict):
        if isinstance(data.get("id"), str):
            found.append(data["id"])
        for value in data.values():
            found += ids_in(value)
    elif isinstance(data, list):
        for value in data:
            found += ids_in(value)
    return found


class TestData(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data_dir = Path(folder.name).absolute()
        self.entries = fixtures.cumulative_entries()
        self.first = self.entries[0]

    def matches(self, title):
        return [entry["id"] for entry in self.entries if re.search(entry["pattern"], title)]

    def history_run(self, name, rows):
        """A run whose update history is ``rows``, in its own data folder ``name``."""
        fake = fixtures.FakePs(self, {"update_history": rows})
        return fixtures.run_summary(self, health, self.data_dir / name, fake)

    def line_of(self, entry, title):
        match = re.search(entry["pattern"], title)
        self.assertIsNotNone(match, title)
        return match.group("line")

    def test_cumulative_clean(self):
        self.assertEqual(self.matches(CLEAN_TITLE), [])
        for entry in self.entries:
            with self.subTest(entry=entry["id"]):
                other = fixtures.other_line_title(entry)
                self.assertNotEqual(self.line_of(entry, other),
                                    self.line_of(entry, entry["example"]))
                summary = self.history_run(entry["id"], [
                    fixtures.update_row(CLEAN_TITLE, 4, FAILED_AT, hresult=-2145124329),
                    fixtures.update_row(CLEAN_TITLE, 2, SUCCEEDED_AT),
                    fixtures.update_row(entry["example"], 4, FAILED_AT, hresult=-2145124329),
                    fixtures.update_row(other, 2, SUCCEEDED_AT),
                ])
                failures = summary["updates"]["failures"]
                self.assertEqual(sorted(group["title"] for group in failures),
                                 sorted([CLEAN_TITLE, entry["example"]]))
                self.assertEqual([group["superseded_by"] for group in failures], [None, None])
                self.assertEqual(summary["updates"]["superseded"], 0)

                # A success of the same line before the failure, at its time, or between
                # two failures of one group supersedes nothing: only a success later than
                # the group's last failure does.
                same = fixtures.same_line_title(entry)
                day = timedelta(days=1)
                cases = {
                    "earlier": ([FAILED_AT], FAILED_AT - day),
                    "same-time": ([FAILED_AT], FAILED_AT),
                    "between": ([FAILED_AT - 2 * day, FAILED_AT], FAILED_AT - day),
                }
                for case, (failed_at, succeeded_at) in cases.items():
                    rows = [fixtures.update_row(same, 2, succeeded_at)]
                    rows += [fixtures.update_row(entry["example"], 4, when,
                                                 hresult=-2145124329) for when in failed_at]
                    summary = self.history_run(f"{entry['id']}-{case}", rows)
                    self.assertEqual(
                        [(group["title"], group["count"])
                         for group in summary["updates"]["failures"]],
                        [(entry["example"], len(failed_at))], case)
                    self.assertEqual(summary["updates"]["superseded"], 0, case)

    def test_cumulative_match(self):
        for entry in self.entries:
            with self.subTest(entry=entry["id"]):
                later = fixtures.same_line_title(entry)
                self.assertNotEqual(later, entry["example"])
                self.assertEqual(self.line_of(entry, later),
                                 self.line_of(entry, entry["example"]))
                summary = self.history_run(entry["id"], [
                    fixtures.update_row(entry["example"], 4, FAILED_AT, hresult=-2145124329),
                    fixtures.update_row(later, 2, SUCCEEDED_AT),
                ])
                self.assertEqual(summary["updates"]["superseded"], 1)
                self.assertEqual(summary["updates"]["failures"], [])
                [group] = read_json(summary["detail_file"])["update_failures"]
                self.assertEqual(group["title"], entry["example"])
                self.assertEqual(group["superseded_by"]["title"], later)
                self.assertEqual(parse_time(group["superseded_by"]["date"]), SUCCEEDED_AT)

    def test_broken_cumulative_stops(self):
        broken = [dict(self.first, pattern="("), *self.entries[1:]]
        copy = self.data_dir / "broken-cumulative-updates.json"
        copy.write_text(json.dumps(broken), encoding="utf-8")
        fake = fixtures.FakePs(self)
        with mock.patch.object(health, "DEFAULT_CUMULATIVE_FILE", copy):
            code, printed, _ = fixtures.run_main(health, self.data_dir, fake)
        self.assertEqual(code, 1)
        self.assertEqual(fake.calls, [])
        self.assertEqual(printed, "")
        self.assertEqual(list(self.data_dir.rglob("health-*.summary.json")), [])

    def test_report_profile_matches(self):
        profile = read_json(PROFILE_FILE)
        first_run(self)
        fake = fixtures.FakePs(self, {
            "physical_disks": [fixtures.disk_row("EXAMPLE-DISK-0001")],
            "devices": [fixtures.device_row(READER, "Example Reader"),
                        fixtures.device_row(SENSOR, "Example Sensor",
                                            problem="CM_PROB_DISABLED")],
            "volumes": [fixtures.volume_row("E")],
            "encryption": [],
            "pending_updates": fixtures.pending_search(
                [fixtures.pending_update("Example Tool Update", "KB9900010")]),
            "update_history": [fixtures.update_row(CLEAN_TITLE, 4, FAILED_AT,
                                                   hresult=-2145124329)],
        })
        summary = fixtures.run_summary(self, health, self.data_dir, fake, now=fixtures.LATER)
        detail = read_json(summary["detail_file"])

        self.assertEqual(set(profile["detail_sections"]), set(health.DETAIL_SECTIONS))
        for section in profile["detail_sections"]:
            self.assertIn(section, detail)

        letters = {prefix for _, prefix, _ in health.STABLE_LISTS} | {"u", "c"}
        self.assertEqual(set(profile["id_letters"]), letters)
        seen = {re.match(r"[a-z]+", item_id).group() for item_id in ids_in(summary)}
        for letter in profile["id_letters"]:
            self.assertIn(letter, seen)

        for dotted in profile["required_lists"]:
            self.assertIsInstance(resolve(summary, dotted), list, dotted)
        for key in profile["required_keys"]:
            self.assertIn(key, summary)
        found = keys_at_any_depth(summary) | keys_at_any_depth(detail)
        for key in profile["path_keys"]:
            self.assertIn(key, found)
        self.assertEqual(profile["truncated"], {"list": "updates.failures", "prefix": "u"})


if __name__ == "__main__":
    unittest.main()
