import fnmatch
import importlib
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.loader import ROOT, load

fixtures = importlib.import_module("tests.ush-inventory.fixtures")
inventory = load("ush-inventory", "inventory")

CONTRACT = ROOT / "skills" / "ush-inventory" / "references" / "summary-contract.md"
UNREADABLE_WHEN_EMPTY = ("devices", "driver_packages", "vendor_folders", "capabilities",
                         "defender_exclusions")
NOT_READ_WHEN_EMPTY = ("driver_packages", "capabilities", "defender_exclusions")


def contract_keys():
    """The summary keys of summary-contract.md "Summary fields": the shared fields named
    in the parentheses after "Besides the shared fields" (quoted values skipped) and every
    backticked name in the first cell of each table row."""
    text = CONTRACT.read_text(encoding="utf-8")
    section = text.split("\n## Summary fields\n", 1)[1].split("\n#", 1)[0]
    shared = section.split("Besides the shared fields (", 1)[1].split(")", 1)[0]
    keys = {name for name in re.findall(r"`([^`]+)`", shared) if not name.startswith('"')}
    rows = [line for line in section.splitlines() if line.startswith("| `")]
    for row in rows:
        keys.update(re.findall(r"`([^`]+)`", row.split("|")[1]))
    return keys


def contract_sources():
    """The source names of summary-contract.md "Sources": the backticked name in the first
    cell of each row of its table, in order."""
    text = CONTRACT.read_text(encoding="utf-8")
    section = text.split("\n## Sources\n", 1)[1].split("\n#", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("| `")]
    return [re.findall(r"`([^`]+)`", row.split("|")[1])[0] for row in rows]


def statuses(summary):
    return {entry["name"]: entry["status"] for entry in summary["sources"]}


def not_checked_for(summary, name):
    return [entry for entry in summary["not_checked"] if entry["what"] == name]


def fail_machine(*args, **kwargs):
    raise AssertionError("the test reached the machine")


class TestContract(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data_dir = Path(folder.name).absolute()

    def new_data_dir(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).absolute()

    def test_partial_injection(self):
        fake = fixtures.FakePs(self)
        with mock.patch.object(inventory, "default_run_ps", fail_machine), \
                mock.patch.object(inventory, "default_is_admin", fail_machine), \
                self.assertRaises(TypeError):
            inventory.main(["--data-dir", str(self.data_dir)], run_ps=fake)
        self.assertEqual(fake.calls, [])
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_empty_run(self):
        fake = fixtures.FakePs(self)
        code, printed = fixtures.run_main(inventory, self.data_dir, fake)
        self.assertEqual(code, 0)
        summary = json.loads(printed)
        stamp = fixtures.NOW.strftime("%Y%m%d-%H%M%S")
        summary_file = self.data_dir / "work" / f"inventory-{stamp}.summary.json"
        self.assertEqual(json.loads(summary_file.read_text(encoding="utf-8")), summary)
        self.assertEqual(summary["summary_file"], str(summary_file))
        self.assertTrue(Path(summary["detail_file"]).is_file())

        self.assertEqual(set(summary), contract_keys())
        self.assertEqual(summary["skill"], "ush-inventory")
        self.assertIs(summary["elevated"], False)
        truncated = {key: value for key, value in summary.items()
                     if key.startswith("truncated")}
        self.assertEqual(len(truncated), 9)
        self.assertEqual(set(truncated.values()), {0})
        self.assertEqual(summary["baseline"]["status"], "none")

        # portable_exists runs only for programs of a previous baseline, and there is none.
        expected = {name: ("unreadable" if name in UNREADABLE_WHEN_EMPTY else "empty")
                    for name in contract_sources() if name != "portable_exists"}
        self.assertEqual(statuses(summary), expected)
        for name in UNREADABLE_WHEN_EMPTY:
            self.assertEqual(len(not_checked_for(summary, name)), 1, name)
        self.assertEqual(summary["comparison"],
                         {name: ("not_read" if name in NOT_READ_WHEN_EMPTY else "no_baseline")
                          for name in inventory.SOURCES})
        self.assertNotIn("capabilities", fake.calls)
        self.assertNotIn("defender_exclusions", fake.calls)

    def test_unreadable_source(self):
        empty = fixtures.run_summary(self, inventory, self.new_data_dir(),
                                     fixtures.FakePs(self))
        error = "Get-CimInstance : Access denied (invented)"
        fake = fixtures.FakePs(self, {"services": fixtures.failed(1, error)})
        summary = fixtures.run_summary(self, inventory, self.data_dir, fake)
        self.assertEqual(statuses(summary), {**statuses(empty), "services": "unreadable"})
        self.assertEqual(not_checked_for(summary, "services"),
                         [{"what": "services", "reason": error}])

    def test_second_run_changes(self):
        first = fixtures.win32_row("Example Editor", "ExampleEditor")
        # Sorted before the first program, so a numbering from scratch would give it
        # the first program's id.
        added = fixtures.win32_row("Example Assistant", "ExampleAssistant")
        summary = fixtures.run_summary(
            self, inventory, self.data_dir,
            fixtures.FakePs(self, {"win32_programs": [first]}))
        [before] = summary["programs"]
        summary = fixtures.run_summary(
            self, inventory, self.data_dir,
            fixtures.FakePs(self, {"win32_programs": [first, added]}), now=fixtures.LATER)
        self.assertEqual(summary["comparison"],
                         {name: ("not_read" if name in NOT_READ_WHEN_EMPTY else "compared")
                          for name in inventory.SOURCES})
        self.assertEqual(len(summary["changes"]), 1)
        [change] = summary["changes"]
        self.assertEqual((change["source"], change["change"], change["name"]),
                         ("win32_programs", "added", "Example Assistant"))
        after = {program["name"]: program["id"] for program in summary["programs"]}
        self.assertEqual(after["Example Editor"], before["id"])
        self.assertNotEqual(after["Example Assistant"], before["id"])

    def test_detail_starts_no_job(self):
        row = fixtures.win32_row("Example Editor", "ExampleEditor")
        summary = fixtures.run_summary(self, inventory, self.data_dir,
                                       fixtures.FakePs(self, {"win32_programs": [row]}))
        [program] = summary["programs"]
        fake = fixtures.FakePs(self)
        code, printed = fixtures.run_main(
            inventory, self.data_dir, fake,
            args=("--detail", program["id"], "--detail-file", summary["detail_file"]))
        self.assertEqual(code, 0)
        self.assertEqual(fake.calls, [])
        item = json.loads(printed)
        self.assertEqual((item["id"], item["name"], item["key"]),
                         (program["id"], "Example Editor", "win32:hklm64:ExampleEditor"))
        code, _ = fixtures.run_main(
            inventory, self.data_dir, fake,
            args=("--detail", "a999", "--detail-file", summary["detail_file"]))
        self.assertEqual(code, 1)
        self.assertEqual(fake.calls, [])


def load_data(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def matches_inf(name, patterns):
    return any(fnmatch.fnmatchcase(name.casefold(), pattern) for pattern in patterns)


class TestOwnData(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data_dir = Path(folder.name).absolute()
        self.own = load_data(inventory.DEFAULT_OWN_FILE)

    def own_run(self, kind, inf_name, rule_name):
        """A run with one MSIX program, one driver and one firewall rule; returns the
        summary and the firewall rule's key."""
        builtin = self.own["firewall_builtin"]
        fake = fixtures.FakePs(self, {
            "msix_programs": [fixtures.msix_row("Example Viewer",
                                                "Example.Viewer_1a2b3c4d5e6f7", kind)],
            "drivers": [fixtures.driver_row("ROOT\\EXAMPLE\\0000", inf_name)],
            "firewall_rules": [fixtures.firewall_row([fixtures.firewall_rule(
                "{EXAMPLE-RULE-1}", rule_name, builtin["required_fields"])])],
        })
        return fixtures.run_summary(self, inventory, self.data_dir, fake), \
            "firewall:local:{EXAMPLE-RULE-1}"

    def test_windows_own_clean(self):
        kind = "Developer"
        self.assertNotIn(kind, self.own["msix_signature_kinds"])
        inf_name = self.own["driver_third_party_inf"][0].replace("*", "7").replace("?", "7")
        self.assertTrue(matches_inf(inf_name, self.own["driver_third_party_inf"]))
        rule_name = "Example Allow Rule"
        self.assertFalse(rule_name.startswith(self.own["firewall_builtin"]["name_prefix"]))
        summary, rule_key = self.own_run(kind, inf_name, rule_name)
        self.assertEqual([p["name"] for p in summary["programs"]], ["Example Viewer"])
        self.assertEqual([d["key"] for d in summary["drivers"]],
                         ["driver:ROOT\\EXAMPLE\\0000"])
        self.assertIn(rule_key, [a["key"] for a in summary["additions"]])
        counts = summary["own_counts"]
        self.assertEqual((counts["programs"], counts["drivers"]), (0, 0))
        self.assertEqual(counts["firewall_rules"],
                         dict.fromkeys(inventory.FIREWALL_STORES, 0))

    def test_windows_own_match(self):
        kind = self.own["msix_signature_kinds"][0]
        third_party = self.own["driver_third_party_inf"][0].replace("*", "7").replace("?", "7")
        inf_name = "example" + third_party
        self.assertFalse(matches_inf(inf_name, self.own["driver_third_party_inf"]))
        rule_name = self.own["firewall_builtin"]["name_prefix"] + "Example Rule"
        summary, rule_key = self.own_run(kind, inf_name, rule_name)
        self.assertEqual(summary["programs"], [])
        self.assertEqual(summary["drivers"], [])
        self.assertNotIn(rule_key, [a["key"] for a in summary["additions"]])
        counts = summary["own_counts"]
        self.assertEqual((counts["programs"], counts["drivers"]), (1, 1))
        self.assertEqual(counts["firewall_rules"],
                         {**dict.fromkeys(inventory.FIREWALL_STORES, 0), "local": 1})

    def firewall_runs(self, added_names):
        """A run with one plain firewall rule, then a run that adds ``added_names``;
        returns the second summary."""
        first = fixtures.firewall_rule("{EXAMPLE-RULE-0}", "Example Base Rule")
        added = [fixtures.firewall_rule(f"{{EXAMPLE-RULE-{n}}}", name)
                 for n, name in enumerate(added_names, 1)]
        fixtures.run_summary(self, inventory, self.data_dir, fixtures.FakePs(
            self, {"firewall_rules": [fixtures.firewall_row([first])]}))
        return fixtures.run_summary(
            self, inventory, self.data_dir,
            fixtures.FakePs(self, {"firewall_rules": [fixtures.firewall_row([first, *added])]}),
            now=fixtures.LATER)

    def test_collapsed_clean(self):
        rules = load_data(inventory.COLLAPSED_NAMES_FILE)
        name = "Example Sync Rule"
        self.assertFalse(any(name.lower().startswith(rule["prefix"].lower())
                             for rule in rules))
        summary = self.firewall_runs([name])
        self.assertEqual([(c.get("source"), c.get("change"), c.get("name"), "collapsed" in c)
                          for c in summary["changes"]],
                         [("firewall_rules", "added", name, False)])
        self.assertEqual(summary["collapsed_changes"], 0)

    def test_collapsed_match(self):
        rule = load_data(inventory.COLLAPSED_NAMES_FILE)[0]
        self.assertEqual(rule["source"], "firewall_rules")
        summary = self.firewall_runs([rule["prefix"] + "Example.One",
                                      rule["prefix"] + "Example.Two"])
        self.assertEqual(summary["changes"],
                         [{"collapsed": rule["collapsed"], "source": "firewall_rules",
                           "change": "added", "count": 2}])
        self.assertEqual(summary["collapsed_changes"], 2)

    def pair_run(self, suffix):
        rows = [fixtures.win32_row("Example Tool", "ExampleTool"),
                fixtures.win32_row("Example Tool" + suffix, "ExampleToolSuffixed",
                                   hive="hkcu")]
        summary = fixtures.run_summary(self, inventory, self.data_dir,
                                       fixtures.FakePs(self, {"win32_programs": rows}))
        return {p["name"]: p for p in summary["programs"]}

    def test_per_user_clean(self):
        suffix = " (Portable)"
        self.assertFalse(any(("Example Tool" + suffix).casefold().endswith(s.casefold())
                             for s in load_data(inventory.PER_USER_SUFFIXES_FILE)))
        programs = self.pair_run(suffix)
        self.assertEqual(len(programs), 2)
        for program in programs.values():
            self.assertNotIn("per_user_pair", program)

    def test_per_user_match(self):
        suffix = load_data(inventory.PER_USER_SUFFIXES_FILE)[0]
        programs = self.pair_run(suffix)
        plain, suffixed = programs["Example Tool"], programs["Example Tool" + suffix]
        self.assertEqual(plain.get("per_user_pair"),
                         [{"id": suffixed["id"], "name": suffixed["name"]}])
        self.assertEqual(suffixed.get("per_user_pair"),
                         [{"id": plain["id"], "name": plain["name"]}])


ENV_VARIABLE = re.compile(r"%([^%]+)%")


class TestFolderData(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name).absolute()
        self.data_dir = base / "data"
        self.data_dir.mkdir()
        self.machine = base / "machine"

    # --- driver-package-groups.json
    def package_run(self, provider, driver_class):
        """A run with one oem<n>.inf package in the store and a read device listing whose
        only device names another driver; returns the summary."""
        fake = fixtures.FakePs(self, {
            "driver_packages": [fixtures.driver_store([("oem7.inf", provider, driver_class)])],
            "devices": [fixtures.device_listing([("ROOT\\EXAMPLE\\0000", driver_class,
                                                  "Started", "oem1.inf")])],
        })
        return fixtures.run_summary(self, inventory, self.data_dir, fake)

    def test_driver_groups_clean(self):
        provider, driver_class = "Example Works", "ExampleSensor"
        for entry in load_data(inventory.DRIVER_PACKAGE_GROUPS_FILE):
            self.assertNotEqual(entry.get("provider", "").casefold(), provider.casefold())
            self.assertNotEqual(entry.get("class", "").casefold(), driver_class.casefold())
        summary = self.package_run(provider, driver_class)
        self.assertEqual([(p["published_name"], p["device_state"], p["group"],
                           p["no_device_by_nature"]) for p in summary["driver_packages"]],
                         [("oem7.inf", "no_device_found", "other", False)])
        self.assertEqual([(g["group"], g["count"]) for g in summary["driver_package_groups"]],
                         [("other", 1)])

    def test_driver_groups_match(self):
        entry = next(entry for entry in load_data(inventory.DRIVER_PACKAGE_GROUPS_FILE)
                     if "provider" in entry)
        summary = self.package_run(entry["provider"], "ExampleSensor")
        self.assertEqual([(p["published_name"], p["group"], p["no_device_by_nature"])
                          for p in summary["driver_packages"]],
                         [("oem7.inf", entry["group"], entry["no_device_by_nature"])])

    # --- portable-excluded.json
    def environ(self):
        """The run's environment: the variable of every excluded root, and the profile,
        set to folders under ``self.machine``."""
        roots = load_data(inventory.PORTABLE_EXCLUDED_FILE)["roots"]
        names = {name for root in roots for name in ENV_VARIABLE.findall(root)}
        environ = {name: str(self.machine / name) for name in sorted(names)}
        environ["USERPROFILE"] = str(self.machine / "Profile")
        return roots, environ

    def portable_run(self, environ, exe):
        """A run in which a process was started from ``exe``; returns the summary."""
        fake = fixtures.FakePs(self, {
            "file_facts": [fixtures.dir_row("ProgramFiles", self.machine / "ProgramFiles"),
                           fixtures.dir_row("SystemRoot", self.machine / "Windows")],
            "process_paths": [{"Path": str(exe)}],
        })
        with mock.patch.object(inventory, "ENVIRON", environ):
            return fixtures.run_summary(self, inventory, self.data_dir, fake)

    def test_portable_clean(self):
        _, environ = self.environ()
        folder = self.machine / "Apps" / "Example Portable"
        summary = self.portable_run(environ, folder / "example.exe")
        self.assertEqual([(p["source"], p["key"]) for p in summary["programs"]],
                         [("portable_programs", f"portable:{str(folder).casefold()}")])
        self.assertEqual(not_checked_for(summary, "portable-excluded.json"), [])

    def test_portable_match(self):
        roots, environ = self.environ()
        excluded = ENV_VARIABLE.sub(lambda m: environ[m.group(1)], roots[0])
        summary = self.portable_run(environ,
                                    Path(excluded) / "Example Portable" / "example.exe")
        self.assertEqual(summary["programs"], [])
        self.assertEqual(statuses(summary)["portable_programs"], "empty")

    # --- vendor-folders.json
    def vendor_run(self, names, programs=()):
        """A run whose first vendor root holds the child folders ``names``; returns the
        summary and that root."""
        root = self.machine / "Root0"
        fake = fixtures.FakePs(self, {"vendor_folders": fixtures.vendor_roots([(root, names)]),
                                      "win32_programs": list(programs)})
        return fixtures.run_summary(self, inventory, self.data_dir, fake), root

    def test_vendor_folders_clean(self):
        data = load_data(inventory.VENDOR_FOLDERS_FILE)
        name = "Example Leftovers"
        self.assertNotIn(name.casefold(), {n.casefold() for n in data["windows_names"]})
        self.assertNotIn(name.casefold(), {n.casefold() for n in data["vendors"]})
        summary, root = self.vendor_run([name])
        self.assertEqual([(f["key"], f["matched"]) for f in summary["vendor_folders"]],
                         [(f"vendor_folder:{str(root / name).casefold()}", False)])
        counts = summary["component_counts"]
        self.assertEqual((counts["vendor_folders_unmatched"], counts["vendor_folders_matched"]),
                         (1, 0))

    def test_vendor_folders_match(self):
        windows_name = load_data(inventory.VENDOR_FOLDERS_FILE)["windows_names"][0]
        root = self.machine / "Root0"
        program = fixtures.win32_row("Example Suite", "ExampleSuite",
                                     install_location=str(root / "Example Suite"))
        summary, _ = self.vendor_run([windows_name, "Example Suite"], [program])
        self.assertEqual(summary["vendor_folders"], [])
        counts = summary["component_counts"]
        self.assertEqual((counts["vendor_folders_matched"], counts["vendor_folders_unmatched"],
                          counts["vendor_folders_read"]), (1, 0, 1))


if __name__ == "__main__":
    unittest.main()
