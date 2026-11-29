import importlib
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.loader import ROOT, load

fixtures = importlib.import_module("tests.ush-processes.fixtures")
processes = load("ush-processes", "processes")
check_report = load("ush-common", "check_report")

CONTRACT = ROOT / "skills" / "ush-processes" / "references" / "summary-contract.md"
NOT_FOUND_TEXT = ("No MSFT_NetTCPConnection objects found. "
                  "FullyQualifiedErrorId : CmdletizationQuery_NotFound_State")


def contract_text():
    return CONTRACT.read_text(encoding="utf-8")


def first_table_names(text):
    """The backticked names in the first cell of each row of the first table in
    ``text`` (header and separator rows left out)."""
    lines = text.splitlines()
    start = next(n for n, line in enumerate(lines) if line.startswith("|"))
    rows = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        rows.append(line)
    names = []
    for row in rows[2:]:
        cell = row.split("|")[1].strip()
        names.append(re.fullmatch(r"`([^`]+)`", cell).group(1))
    return names


def contract_keys():
    """The top-level keys of summary-contract.md: the key-shaped backticked tokens in the
    parenthesis after "Top level, besides the shared fields", then the first cells of the
    first table after it."""
    marker = "Top level, besides the shared fields ("
    after = contract_text().split(marker, 1)[1]
    parenthesis, rest = after.split(")", 1)
    shared = [token for token in re.findall(r"`([^`]+)`", parenthesis)
              if re.fullmatch(r"[a-z_]+", token)]
    return set(shared) | set(first_table_names(rest))


def contract_sources():
    """The source names of the first table of summary-contract.md "## Sources", in
    order."""
    section = contract_text().split("\n## Sources\n", 1)[1].split("\n## ", 1)[0]
    return first_table_names(section)


def statuses(summary):
    return {entry["name"]: entry["status"] for entry in summary["sources"]}


def not_checked_for(summary, name):
    return [entry for entry in summary["not_checked"] if entry["what"] == name]


def fail_machine(*args, **kwargs):
    raise AssertionError("the test reached the machine")


class ProcessesTest(unittest.TestCase):
    def setUp(self):
        self.data_dir = self.new_dir()

    def new_dir(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).absolute()

    def run_rows(self, rows, data_dir=None, now=fixtures.NOW, **jobs):
        """A run whose processes job gives ``rows``; returns the summary."""
        fake = fixtures.FakePs(self, {"processes": rows, **jobs})
        return fixtures.run_summary(self, processes, data_dir or self.data_dir, fake,
                                    now=now)


class TestContract(ProcessesTest):
    def test_partial_injection(self):
        fake = fixtures.FakePs(self)
        with mock.patch.object(processes, "default_run_ps", fail_machine), \
                mock.patch.object(processes, "default_is_admin", fail_machine):
            with self.assertRaises(TypeError):
                processes.main(["--data-dir", str(self.data_dir)], run_ps=fake)
            with self.assertRaises(TypeError):
                processes.main(["--data-dir", str(self.data_dir)], is_admin=fail_machine)
        self.assertEqual(fake.calls, [])
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_empty_run(self):
        fake = fixtures.FakePs(self)
        code, printed, _ = fixtures.run_main(processes, self.data_dir, fake)
        self.assertEqual(code, 0)
        self.assertEqual(fake.outside, [])
        summary = json.loads(printed)
        stamp = fixtures.NOW.strftime("%Y%m%d-%H%M%S")
        summary_file = self.data_dir / "work" / f"processes-{stamp}.summary.json"
        self.assertEqual(fixtures.read_json(summary_file), summary)
        self.assertTrue(Path(summary["detail_file"]).is_file())

        self.assertEqual(set(summary), contract_keys())
        self.assertEqual(summary["skill"], "ush-processes")
        self.assertIs(summary["elevated"], False)
        sources = [name for name in contract_sources() if name != "image_paths"]
        self.assertEqual([entry["name"] for entry in summary["sources"]], sources)
        self.assertEqual(statuses(summary), dict.fromkeys(sources, "empty"))
        self.assertEqual(len(not_checked_for(summary, "ush-inventory baseline")), 1)
        self.assertEqual(summary["inventory"].get("status"), "none")
        self.assertTrue(summary["counts"])
        self.assertEqual(set(summary["counts"].values()), {0})
        self.assertEqual(summary["groups"], [])
        self.assertEqual(summary["ports"], [])
        self.assertEqual(summary["truncated"], 0)

    def test_unreadable_source(self):
        summary = self.run_rows(
            fixtures.failed(1, "Invented WMI failure 0x80041003"),
            tcp_listeners=fixtures.failed(1, NOT_FOUND_TEXT))
        self.assertEqual(statuses(summary).get("processes"), "unreadable")
        self.assertEqual([entry["reason"]
                          for entry in not_checked_for(summary, "job processes")],
                         ["Invented WMI failure 0x80041003"])
        self.assertEqual(summary["groups"], [])
        self.assertEqual(statuses(summary).get("tcp_listeners"), "empty")
        self.assertEqual(not_checked_for(summary, "job tcp_listeners"), [])

        other = self.run_rows(
            fixtures.failed(1, NOT_FOUND_TEXT), data_dir=self.new_dir(),
            udp_endpoints=fixtures.failed(1, "Invented CIM failure 0x80041010"))
        self.assertEqual(statuses(other).get("processes"), "unreadable")
        self.assertEqual(len(not_checked_for(other, "job processes")), 1)
        self.assertEqual(statuses(other).get("udp_endpoints"), "unreadable")
        self.assertEqual([entry["reason"]
                          for entry in not_checked_for(other, "job udp_endpoints")],
                         ["Invented CIM failure 0x80041010"])

    def test_elevated_reads_elevated_inventory(self):
        fixtures.write_inventory(self.data_dir)
        plain = self.run_rows([])
        self.assertIs(plain["elevated"], False)
        self.assertEqual(plain["inventory"].get("status"), "read")
        self.assertEqual(not_checked_for(plain, "ush-inventory baseline"), [])

        fake = fixtures.FakePs(self)
        elevated = fixtures.run_summary(self, processes, self.data_dir, fake, admin=True,
                                        now=fixtures.LATER)
        self.assertIs(elevated["elevated"], True)
        self.assertEqual(elevated["inventory"].get("status"), "none")
        self.assertEqual(len(not_checked_for(elevated, "ush-inventory baseline")), 1)

        fixtures.write_inventory(self.data_dir, elevated=True)
        fake = fixtures.FakePs(self)
        own = fixtures.run_summary(self, processes, self.data_dir, fake, admin=True,
                                   now=fixtures.LATEST)
        self.assertEqual(own["inventory"].get("status"), "read")
        self.assertEqual(not_checked_for(own, "ush-inventory baseline"), [])

    def two_runs(self):
        """K5: a run with paths A and B, then one with B and C in the same data folder.
        Returns ``(first, second, (A, B, C))``."""
        paths = tuple(fixtures.program_path(name) for name in ("alpha", "bravo", "charlie"))
        first = self.run_rows([fixtures.process(2100, "alpha.exe", paths[0]),
                               fixtures.process(2200, "bravo.exe", paths[1])])
        second = self.run_rows([fixtures.process(2200, "bravo.exe", paths[1]),
                                fixtures.process(2300, "charlie.exe", paths[2])],
                               now=fixtures.LATER)
        return first, second, paths

    def test_group_ids_stable(self):
        first, second, (_, path_b, path_c) = self.two_runs()
        first_ids = {group["id"] for group in first["groups"]}
        self.assertEqual(len(first_ids), 2)
        self.assertEqual(fixtures.group_with_path(second["groups"], path_b)["id"],
                         fixtures.group_with_path(first["groups"], path_b)["id"])
        self.assertNotIn(fixtures.group_with_path(second["groups"], path_c)["id"], first_ids)

    def test_detail_starts_no_job(self):
        path_b = fixtures.program_path("bravo")
        first = self.run_rows([fixtures.process(2100, "alpha.exe",
                                                fixtures.program_path("alpha")),
                               fixtures.process(2200, "bravo.exe", path_b)])
        group_b = fixtures.group_with_path(first["groups"], path_b)
        detail_file = first["detail_file"]

        fake = fixtures.FakePs(self)
        code, printed, _ = fixtures.run_main(
            processes, self.data_dir, fake,
            args=["--detail", group_b["id"], "--detail-file", detail_file])
        self.assertEqual(code, 0)
        shown = json.loads(printed)
        self.assertEqual((shown.get("id"), shown.get("path")), (group_b["id"], path_b))
        self.assertEqual(fake.calls, [])

        code, printed, _ = fixtures.run_main(processes, self.data_dir, fake,
                                             args=["--cut", "--detail-file", detail_file])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(printed).get("cut"), [])
        self.assertEqual(fake.calls, [])

        unknown = "g" + str(1 + max(int(group["id"][1:]) for group in first["groups"]))
        code, _, _ = fixtures.run_main(processes, self.data_dir, fake,
                                       args=["--detail", unknown, "--detail-file",
                                             detail_file])
        self.assertEqual(code, 1)
        self.assertEqual(fake.calls, [])

    def test_budget_cuts_groups_first(self):
        rows = [fixtures.process(3000 + 4 * n, f"tool{n:03d}.exe",
                                 fixtures.program_path(f"tool{n:03d}"),
                                 working_set=10_000_000 - n * 1000)
                for n in range(600)]
        fake = fixtures.FakePs(self, {"processes": rows,
                                      "tcp_listeners": [fixtures.tcp_listener(3000, 8443)]})
        code, printed, _ = fixtures.run_main(processes, self.data_dir, fake)
        self.assertEqual(code, 0)
        self.assertLessEqual(len(printed.rstrip("\n")), processes.SUMMARY_MAX_CHARS)
        summary = json.loads(printed)
        detail = fixtures.read_json(summary["detail_file"])
        self.assertGreater(summary["truncated"], 0)
        self.assertEqual(len(summary["groups"]) + summary["truncated"], len(detail["groups"]))
        kept = [group["id"] for group in summary["groups"]]
        self.assertEqual(kept, [group["id"] for group in detail["groups"]][:len(kept)])
        self.assertEqual([port["id"] for port in summary["ports"]],
                         [port["id"] for port in detail["ports"]])
        self.assertEqual(len(summary["ports"]), 1)


DATA = ROOT / "skills" / "ush-processes" / "data"
PROFILE = DATA / "report-profile.json"


def group_of_pid(summary, pid):
    [group] = [group for group in summary["groups"] if pid in group["pids"]]
    return group


class TestData(ProcessesTest):
    def setUp(self):
        super().setUp()
        self.no_image = fixtures.read_json(DATA / "no-image-processes.json")
        self.launchers = fixtures.read_json(DATA / "launchers.json")["launchers"]
        # A pid neither listed nor a parent used here.
        self.free_pid = max(self.no_image["pids"]) + 9000

    def no_image_rows(self):
        """K2: a process with no path whose pid is listed, and one whose name is listed
        with parent pid 4. No start time, so no image_paths job is asked for."""
        return [
            fixtures.process(self.no_image["pids"][0], "Invented Idle", None, parent=0,
                             started=None),
            fixtures.process(self.free_pid, self.no_image["names_with_parent_4"][0], None,
                             parent=4, started=None),
        ]

    def test_no_image_clean(self):
        name = self.no_image["names_with_parent_4"][0]
        summary = self.run_rows([fixtures.process(self.free_pid, name, None,
                                                  parent=self.free_pid + 4, started=None)])
        group = group_of_pid(summary, self.free_pid)
        self.assertIs(group["path_read"], False)
        self.assertEqual(group["path_kind"], "file")
        self.assertEqual(summary["counts"]["no_image"], 0)

    def test_no_image_match(self):
        rows = self.no_image_rows()
        summary = self.run_rows(rows)
        for row in rows:
            group = group_of_pid(summary, row["ProcessId"])
            self.assertEqual((group["path_kind"], group["path_read"]), ("none", True))
        self.assertEqual(summary["counts"]["no_image"], 2)

    def autostart_of(self, path):
        """A run with an inventory baseline whose enabled run_keys item starts ``path``
        and a process with that path; returns ``(item key, group autostart)``."""
        key = "run_key:invented-autostart"
        fixtures.write_inventory(self.data_dir,
                                 sources={"run_keys": {key: fixtures.run_key_item(path)}})
        summary = self.run_rows([fixtures.process(2600, "starter.exe", path)])
        self.assertEqual(summary["inventory"].get("status"), "read")
        return key, fixtures.group_with_path(summary["groups"], path).get("autostart")

    def test_launchers_clean(self):
        key, autostart = self.autostart_of(fixtures.program_path("starter"))
        self.assertEqual([entry.get("key") for entry in autostart or []], [key])

    def test_launchers_match(self):
        path = "C:\\Invented\\launch\\" + self.launchers[0]
        _, autostart = self.autostart_of(path)
        self.assertEqual(autostart, [])

    def test_broken_no_image_named(self):
        broken = fixtures.broken_copy(processes.NO_IMAGE_FILE, self.new_dir())
        rows = self.no_image_rows()
        with mock.patch.object(processes, "NO_IMAGE_FILE", broken):
            summary = self.run_rows(rows)
        self.assertEqual(len(not_checked_for(summary, "no-image-processes.json")), 1)
        for row in rows:
            group = group_of_pid(summary, row["ProcessId"])
            self.assertEqual((group["path_kind"], group["path_read"]), ("file", False))
        self.assertEqual(summary["counts"]["no_image"], 0)

    def test_report_profile_matches(self):
        profile = check_report.load_profile("ush-processes")
        raw = fixtures.read_json(PROFILE)
        summary = self.run_rows([fixtures.process(2700, "server.exe",
                                                  fixtures.program_path("server"))],
                                tcp_listeners=[fixtures.tcp_listener(2700, 8080)])
        detail = fixtures.read_json(summary["detail_file"])
        self.assertEqual(set(profile.detail_sections), set(processes.DETAIL_SECTIONS))
        for section in profile.detail_sections:
            self.assertIn(section, detail)
        ids = [item_id for key in raw["id_keys"]
               for item_id in fixtures.values_of([summary, detail], key)
               if isinstance(item_id, str)]
        for item_id in ids:
            self.assertIsNotNone(profile.item_id.fullmatch(item_id), item_id)
        seen = {item_id[0] for item_id in ids}
        self.assertEqual(set(raw["id_letters"]), seen)
        self.assertEqual(seen, {"g", "p"})
        for path in profile.required_lists:
            self.assertIsInstance(check_report.dotted(summary, path), list, path)
        keys = fixtures.keys_at_any_depth([summary, detail])
        for key in raw["path_keys"] + raw["id_keys"]:
            self.assertIn(key, keys)
        [cut] = profile.truncated
        self.assertEqual((cut["list"], cut["prefix"]), ("groups", "g"))
        listed = check_report.dotted(summary, cut["list"])
        self.assertTrue(listed)
        self.assertTrue(all(item["id"].startswith(cut["prefix"]) for item in listed))


if __name__ == "__main__":
    unittest.main()
