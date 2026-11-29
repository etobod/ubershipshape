import importlib
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.loader import ROOT, load

fixtures = importlib.import_module("tests.ush-runall.fixtures")
runall = load("ush-runall", "runall")

CONTRACT = ROOT / "skills" / "ush-runall" / "references" / "summary-contract.md"
INVENTORY, PROCESSES, HEALTH = "ush-inventory", "ush-processes", "ush-health"


def contract_keys():
    """The summary keys of summary-contract.md "Top-level fields": the backticked names
    of the shared-fields parenthesis (plain lower-case names only, so the quoted skill
    value is skipped) and the first cell of each table row."""
    text = CONTRACT.read_text(encoding="utf-8")
    section = text.split("\n## Top-level fields\n", 1)[1].split("\n## ", 1)[0]
    shared = section.split("Besides the shared fields (", 1)[1].split(")", 1)[0]
    keys = {name for name in re.findall(r"`([^`]+)`", shared)
            if re.fullmatch(r"[a-z_]+", name)}
    for row in section.splitlines():
        if row.startswith("| `"):
            keys.update(re.findall(r"`([^`]+)`", row.split("|")[1]))
    return keys


class Case(unittest.TestCase):
    def setUp(self):
        self.data_dir = self.new_folder()

    def new_folder(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).absolute()

    def run_pass(self, fake, data_dir=None):
        """A pass that must succeed; returns its summary as printed."""
        code, printed = fixtures.run_main(runall, data_dir or self.data_dir, fake)
        self.assertEqual(code, 0)
        return json.loads(printed)

    def detail_of(self, summary):
        return fixtures.read_json(summary["detail_file"])

    def firewall_pass(self, rules, local_ports=(8080,)):
        """A pass whose inventory has ``rules`` and whose processes listen on
        ``local_ports``; every other child prints a minimal summary."""
        fake = fixtures.FakeRunChild({
            INVENTORY: fixtures.child_with_detail(
                self.data_dir, INVENTORY, fixtures.inventory_detail(additions=rules)),
            PROCESSES: fixtures.child_with_detail(
                self.data_dir, PROCESSES, fixtures.processes_detail(local_ports)),
        })
        return self.run_pass(fake)


class TestContract(Case):
    def test_empty_pass(self):
        fake = fixtures.FakeRunChild()
        summary = self.run_pass(fake)
        stamp = fixtures.NOW.strftime("%Y%m%d-%H%M%S")
        summary_file = self.data_dir / "work" / f"runall-{stamp}.summary.json"
        self.assertEqual(fixtures.read_json(summary_file), summary)
        self.assertTrue(Path(summary["detail_file"]).is_file())

        self.assertEqual(set(summary), contract_keys())
        self.assertEqual(summary["skill"], "ush-runall")
        children = fixtures.children()
        self.assertEqual([(entry["name"], entry["status"]) for entry in summary["sources"]],
                         [(child["skill"], "read") for child in children])
        self.assertEqual(summary["counts"], {"ok": len(children)})
        self.assertEqual([(item["status"], item["exit_code"]) for item in summary["children"]],
                         [("ok", 0)] * len(children))
        self.assertIsNone(summary["firewall_ports"])
        self.assertIsNone(summary["driver_update_links"])
        for key in ("decisions", "accepted", "review"):
            self.assertEqual(summary[key], [], key)
        self.assertEqual(len(summary["not_checked"]), 2)

        self.assertEqual(len(fake.calls), len(children))
        for argv, child in zip(fake.calls, children):
            self.assertEqual(argv, [sys.executable, "-B", argv[2], "--data-dir",
                                    str(self.data_dir)])
            self.assertEqual(Path(argv[2]).parts[-3:],
                             (child["skill"], "scripts", child["script"]))

    def test_child_statuses(self):
        children = fixtures.children()
        timed_out, exited, other_skill, not_started = (child["skill"]
                                                       for child in children[:4])
        stderr = "first line (invented)\nlast error line (invented)\n"
        fake = fixtures.FakeRunChild({
            timed_out: subprocess.TimeoutExpired(["invented"], 1),
            exited: fixtures.exited(1, stderr),
            other_skill: fixtures.printed({"skill": "ush-elsewhere"}),
            not_started: OSError("invented start failure"),
        })
        summary = self.run_pass(fake)
        self.assertEqual(len(fake.calls), len(children))
        expected = {child["skill"]: "ok" for child in children}
        expected.update({timed_out: "timeout", exited: "failed",
                         other_skill: "bad_output", not_started: "failed"})
        self.assertEqual({item["skill"]: item["status"] for item in summary["children"]},
                         expected)
        self.assertEqual({entry["name"]: entry["status"] for entry in summary["sources"]},
                         {skill: "read" if status == "ok" else "unreadable"
                          for skill, status in expected.items()})
        reasons = {entry["name"]: entry["reason"] for entry in summary["sources"]}
        self.assertIn("code 1", reasons[exited])
        self.assertIn("last error line (invented)", reasons[exited])
        self.assertNotIn("first line (invented)", reasons[exited])
        self.assertIn("could not be run", reasons[not_started])
        self.assertEqual({entry["id"]: entry["status"] for entry in summary["not_checked"]
                          if "id" in entry},
                         {"h1": "timeout", "h2": "failed", "h3": "bad_output",
                          "h4": "failed"})
        self.assertEqual(list(summary["counts"].items()),
                         [("ok", len(children) - 4), ("failed", 2), ("timeout", 1),
                          ("bad_output", 1)])

    def test_firewall_clean(self):
        # Rule 1: the listening program on another port; rule 2: another program on the
        # listened port. A match on the port or on the path alone flags one of them.
        other = r"C:\Example Works\Other\example-other.exe"
        self.assertNotEqual(other.casefold(), fixtures.PROGRAM.casefold())
        summary = self.firewall_pass([fixtures.firewall_rule(1, "9090"),
                                      fixtures.firewall_rule(2, "8080", app=other)])
        self.assertEqual(summary["firewall_ports"], [])
        self.assertEqual(summary["firewall_ports_counts"],
                         {"inbound_rules": 2, "matched": 0, "not_listening": 2,
                          "not_compared": 0, "udp": 0, "other_protocol": 0,
                          "ports_without_path": 0})

    def test_firewall_match(self):
        summary = self.firewall_pass([fixtures.firewall_rule(1, "8080")])
        self.assertEqual(len(summary["firewall_ports"]), 1)
        [item] = summary["firewall_ports"]
        self.assertEqual((item["id"], item["rule"], item["program_path"]),
                         ("w1", f"{INVENTORY} x1", fixtures.PROGRAM))
        self.assertEqual([(port["port"], port["local_port"]) for port in item["listening"]],
                         [(f"{PROCESSES} t1", 8080)])
        self.assertEqual((summary["firewall_ports_counts"]["matched"],
                          summary["firewall_ports_counts"]["not_listening"]), (1, 0))

    def test_firewall_cut_at_limit(self):
        rules = [fixtures.firewall_rule(n, "8080") for n in range(1, 52)]
        summary = self.firewall_pass(rules)
        detail = self.detail_of(summary)
        self.assertEqual(len(detail["firewall_ports"]), 51)
        self.assertEqual(len(summary["firewall_ports"]), 50)
        self.assertEqual(summary["firewall_ports"], detail["firewall_ports"][:50])
        self.assertEqual([item["id"] for item in summary["firewall_ports"]],
                         [f"w{n}" for n in range(1, 51)])
        self.assertEqual(summary["truncated"], 1)

    def test_accepted_quiet_and_gone(self):
        rule = fixtures.firewall_rule(1, "9090")
        fixtures.write_accepted(self.data_dir, [
            fixtures.accepted_entry("firewall_rule", rule["key"], rule),
            fixtures.accepted_entry("firewall_rule", "firewall:example-rule-gone", rule),
        ])
        summary = self.firewall_pass([rule])
        self.assertEqual([(item["id"], item["key"], item["state"])
                          for item in summary["accepted"]],
                         [("a1", rule["key"], "quiet"),
                          ("a2", "firewall:example-rule-gone", "gone")])
        self.assertEqual(summary["accepted_counts"],
                         {"quiet": 1, "back": 0, "gone": 1, "not_checked": 0})

    def test_unusable_user_files_are_null(self):
        (self.data_dir / "decisions.json").write_text("{not json", encoding="utf-8")
        state = self.data_dir / "state"
        state.mkdir()
        (state / "review-dates.json").write_text("{not json", encoding="utf-8")
        fake = fixtures.FakeRunChild()
        summary = self.run_pass(fake)
        self.assertIsNone(summary["decisions"])
        self.assertIsNone(summary["review"])
        self.assertIsNone(summary["review_counts"])
        for name in ("decisions.json", "review-dates.json"):
            self.assertEqual(len([entry for entry in summary["not_checked"]
                                  if name in entry["what"]]), 1, name)
        children = fixtures.children()
        self.assertEqual([fixtures.skill_of(argv) for argv in fake.calls],
                         [child["skill"] for child in children])
        self.assertEqual(summary["counts"], {"ok": len(children)})

    def test_detail_and_bad_children_run_no_child(self):
        summary = self.run_pass(fixtures.FakeRunChild())
        detail_file = summary["detail_file"]
        [first] = [item for item in self.detail_of(summary)["children"] if item["id"] == "h1"]

        fake = fixtures.FakeRunChild()
        code, printed = fixtures.run_main(runall, self.data_dir, fake,
                                          ["--detail", "h1", "--detail-file", detail_file])
        self.assertEqual((code, json.loads(printed)), (0, first))
        code, printed = fixtures.run_main(runall, self.data_dir, fake,
                                          ["--detail", "h999", "--detail-file", detail_file])
        self.assertEqual(code, 1)
        self.assertEqual(fake.calls, [])
        with self.assertRaises(SystemExit) as raised:
            fixtures.run_main(runall, self.data_dir, fake, ["--detail-file", detail_file])
        self.assertEqual(raised.exception.code, 2)

        broken = fixtures.children()
        del broken[0]["script"]
        children_file = fixtures.write_json(self.new_folder() / "children.json", broken)
        empty = self.new_folder()
        with mock.patch.object(runall, "CHILDREN_FILE", children_file):
            code, printed = fixtures.run_main(runall, empty, fake)
        self.assertEqual((code, printed), (2, ""))
        self.assertEqual(fake.calls, [])
        self.assertFalse((empty / "work").exists())


def path_value(data, dotted):
    """The value at a dotted path (``accepted_counts.quiet``), or a missing marker."""
    value = data
    for part in dotted.split("."):
        if not isinstance(value, dict) or part not in value:
            return KeyError
        value = value[part]
    return value


def keys_at_any_depth(value):
    if isinstance(value, dict):
        return set(value).union(*(keys_at_any_depth(item) for item in value.values()))
    if isinstance(value, list):
        return set().union(*(keys_at_any_depth(item) for item in value))
    return set()


class TestData(Case):
    PROVIDER = "Example Works Devices"
    OTHER_PROVIDER = "Example Other Devices"

    def setUp(self):
        super().setUp()
        aliases = fixtures.read_json(fixtures.ALIASES_FILE)
        self.line = aliases["classes"][0]
        self.update_class = self.line["windows_update"]
        self.inf_class = self.line["inf"][0]
        self.group = aliases["providers"][0]["names"]
        grouped = {name.casefold() for line in aliases["providers"] for name in line["names"]}
        # The invented names must stay outside the table, or the clean test means nothing.
        self.assertNotIn(self.PROVIDER.casefold(), grouped)
        self.assertNotIn(self.OTHER_PROVIDER.casefold(), grouped)
        self.assertNotEqual(self.inf_class.casefold(), self.update_class.casefold())

    def driver_pass(self, updates, packages):
        fake = fixtures.FakeRunChild({
            HEALTH: fixtures.child_with_detail(self.data_dir, HEALTH,
                                               fixtures.health_detail(updates)),
            INVENTORY: fixtures.child_with_detail(
                self.data_dir, INVENTORY, fixtures.inventory_detail(driver_packages=packages)),
        })
        return self.run_pass(fake)

    def links(self, summary):
        return [(link["id"], link["update"], link["package"], link["provider_via"],
                 link["class_via"]) for link in summary["driver_update_links"]]

    def matching_data(self):
        """K2's updates and packages: a class pair of the table, an equal class in
        another case, and a provider pair of the table."""
        updates = [fixtures.pending_update(1, self.PROVIDER, self.update_class),
                   fixtures.pending_update(2, self.group[0], "ExampleClass")]
        packages = [fixtures.driver_package(1, self.PROVIDER, self.inf_class),
                    fixtures.driver_package(2, self.PROVIDER, self.update_class.swapcase()),
                    fixtures.driver_package(3, self.group[1], "ExampleClass")]
        return updates, packages

    def test_aliases_clean(self):
        invented_class = "ExampleUnlistedClass"
        self.assertNotIn(invented_class.casefold(),
                         {name.casefold() for name in self.line["inf"]})
        summary = self.driver_pass(
            [fixtures.pending_update(1, self.PROVIDER, self.update_class)],
            [fixtures.driver_package(1, self.PROVIDER, invented_class),
             fixtures.driver_package(2, self.OTHER_PROVIDER, self.update_class),
             fixtures.driver_package(3, self.PROVIDER, self.update_class, "present")])
        self.assertEqual(summary["driver_update_links"], [])
        self.assertEqual(summary["link_counts"],
                         {"linked": 0, "updates_without_package": 1,
                          "packages_without_update": 2})

    def test_aliases_match(self):
        summary = self.driver_pass(*self.matching_data())
        self.assertEqual(self.links(summary), [
            ("y1", f"{HEALTH} u1", f"{INVENTORY} k1", "equal", "table"),
            ("y2", f"{HEALTH} u1", f"{INVENTORY} k2", "equal", "equal"),
            ("y3", f"{HEALTH} u2", f"{INVENTORY} k3", "table", "equal"),
        ])

    def test_broken_aliases_link_equal_only(self):
        aliases = fixtures.read_json(fixtures.ALIASES_FILE)
        aliases["providers"].append({"names": [self.group[0], "Example Twin Devices"]})
        broken = fixtures.write_json(self.new_folder() / fixtures.ALIASES_FILE.name, aliases)
        with mock.patch.object(runall, "ALIASES_FILE", broken):
            summary = self.driver_pass(*self.matching_data())
        self.assertEqual(self.links(summary),
                         [("y1", f"{HEALTH} u1", f"{INVENTORY} k2", "equal", "equal")])
        self.assertEqual(len([entry for entry in summary["not_checked"]
                              if fixtures.ALIASES_FILE.name in entry["what"]]), 1)

    def profile_pass(self):
        """A pass with a firewall match, a driver link, one accepted entry, one program
        review item, one decision and one failed child."""
        rule = fixtures.firewall_rule(1, "8080")
        inventory_detail = fixtures.inventory_detail(
            additions=[rule],
            driver_packages=[fixtures.driver_package(1, self.PROVIDER, self.update_class)],
            programs=[fixtures.program("win32:example-tool")],
            sources=("firewall_rules", "driver_packages", "devices", "win32_programs"))
        fixtures.write_accepted(self.data_dir,
                                [fixtures.accepted_entry("firewall_rule", rule["key"], rule)])
        fixtures.write_decisions(self.data_dir,
                                 [fixtures.vendor_decision("D1", "Example Absent Works")])
        used = {INVENTORY, PROCESSES, HEALTH}
        failing = next(child["skill"] for child in fixtures.children()
                       if child["skill"] not in used)
        fake = fixtures.FakeRunChild({
            INVENTORY: fixtures.child_with_detail(self.data_dir, INVENTORY, inventory_detail),
            PROCESSES: fixtures.child_with_detail(self.data_dir, PROCESSES,
                                                  fixtures.processes_detail()),
            HEALTH: fixtures.child_with_detail(
                self.data_dir, HEALTH, fixtures.health_detail(
                    [fixtures.pending_update(1, self.PROVIDER, self.update_class)])),
            failing: fixtures.exited(1, "invented failure"),
        })
        summary = self.run_pass(fake)
        return summary, self.detail_of(summary), fixtures.read_json(fixtures.PROFILE_FILE)

    def test_report_profile_matches(self):
        summary, detail, profile = self.profile_pass()
        self.assertEqual(set(profile["detail_sections"]), set(runall.DETAIL_SECTIONS))
        for section in profile["detail_sections"]:
            self.assertIn(section, detail)
        prefixes = {re.match(r"[a-z]+", item["id"]).group()
                    for value in summary.values() if isinstance(value, list)
                    for item in value if isinstance(item, dict) and "id" in item}
        self.assertEqual(prefixes, set(profile["id_letters"]))
        for path in profile["required_lists"]:
            self.assertIsInstance(path_value(summary, path), list, path)
        for key in profile["required_keys"]:
            self.assertIn(key, summary)
        found = keys_at_any_depth(summary) | keys_at_any_depth(detail)
        for key in profile["path_keys"]:
            self.assertIn(key, found)
        for entry in profile["truncated"]:
            self.assertIn(entry["list"], summary)
            self.assertIn(entry["count_key"], summary)

    def test_report_profile_counts(self):
        summary, _, profile = self.profile_pass()
        for path in profile["summary_counts"]:
            value = path_value(summary, path)
            self.assertTrue(isinstance(value, (int, float)) and not isinstance(value, bool),
                            f"{path}: {value!r}")
        for entry in profile["required_except"]:
            items = summary[entry["list"]]
            self.assertTrue(isinstance(items, list) and items, entry["list"])
            for item in items:
                self.assertIn(entry["field"], item)


if __name__ == "__main__":
    unittest.main()
