import fnmatch
import importlib
import json
import re
import tempfile
import unittest
from datetime import datetime, timezone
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


PROFILE = ROOT / "skills" / "ush-inventory" / "data" / "report-profile.json"
VENDOR_ROOT = r"C:\Invented\Root0"
THIRD = datetime(2026, 3, 12, 9, 15, 0, tzinfo=timezone.utc)
BASE = fixtures.win32_row("Example Base", "ExampleBase")
NEW = fixtures.win32_row("Example New", "ExampleNew")
FOLDER = "Fresh Folder"


def footprint_trace(kind, key, linked_by, first_seen="2026-03-10"):
    """A present trace of ``state/footprints.json`` as a normal run saves it."""
    return {"kind": kind, "key": key, "linked_by": linked_by, "first_seen": first_seen,
            "present": True, "gone_since": None, "seen_elevated": False}


def contract_id_letters():
    """``{section: id letter}`` of summary-contract.md "Summary fields": each table row
    whose first cell is a backticked name and whose meaning says "ids `<letter>..`"."""
    section = CONTRACT.read_text(encoding="utf-8").split("\n## Summary fields\n", 1)[1]
    section = section.split("\n#", 1)[0]
    return {name: letter for line in section.splitlines()
            for name, letter in re.findall(r"^\| `(\w+)` \|.*\bids `([a-z])\.\.`", line)}


def saved_footprints(data_dir):
    return load_data(Path(data_dir) / "state" / "footprints.json")


def traces_by_program(data):
    return {entry["key"]: entry["traces"] for entry in data["entries"]}


def vendor_key(name):
    return "vendor_folder:" + f"{VENDOR_ROOT}\\{name}".casefold()


class TestFootprints(unittest.TestCase):
    """Criteria AC-01 to AC-06 and AC-11 to AC-13 of loc/inbox/117-plan-1-medium-test-gaps-footprints-runme-writes.md,
    written by loc-qa."""

    def setUp(self):
        self.data_dir = self.new_data_dir()

    def new_data_dir(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).absolute()

    def run_with(self, data_dir, programs=(), rules=(), folders=None, now=fixtures.NOW):
        """A run with the win32 ``programs``, the local firewall ``rules`` (their apps
        answered as written) and, when ``folders`` is given, the first vendor root
        ``VENDOR_ROOT`` holding those child folders; returns the summary."""
        jobs = {"win32_programs": list(programs)}
        if rules:
            jobs["firewall_rules"] = [fixtures.firewall_row(rules)]
            jobs["firewall_apps"] = fixtures.firewall_apps()
        if folders is not None:
            jobs["vendor_folders"] = fixtures.vendor_roots([(VENDOR_ROOT, folders)])
        return fixtures.run_summary(self, inventory, data_dir, fixtures.FakePs(self, jobs), now)

    def time_runs(self, data_dir, programs, folders):
        """A first run with ``BASE`` and an empty vendor root, then a second run a day
        later with ``programs`` and ``folders``; returns the second summary."""
        self.run_with(data_dir, [BASE], folders=())
        return self.run_with(data_dir, programs, folders=folders, now=fixtures.LATER)

    def test_firewall_links_by_longest_folder(self):
        programs = [
            fixtures.win32_row("Example Tool", "ExampleTool",
                               install_location=r"C:\Invented\Tool"),
            fixtures.win32_row("Example Tool Bin", "ExampleToolBin",
                               install_location=r"C:\Invented\Tool\bin"),
            fixtures.win32_row("Example Root", "ExampleRoot", install_location="C:\\"),
        ]
        rules = [
            fixtures.firewall_app_rule("{EXAMPLE-RULE-1}", "Example Bin Rule",
                                       r"C:\Invented\Tool\bin\t.exe"),
            fixtures.firewall_app_rule("{EXAMPLE-RULE-2}", "Example Sibling Rule",
                                       r"C:\Invented\Tool2\t.exe"),
            fixtures.firewall_app_rule("{EXAMPLE-RULE-3}", "Example Root Rule",
                                       r"C:\Elsewhere\e.exe"),
            fixtures.firewall_app_rule("{EXAMPLE-RULE-4}", "Example Unowned Rule",
                                       r"D:\Other\o.exe"),
        ]
        self.run_with(self.data_dir, programs, rules)
        data = saved_footprints(self.data_dir)
        self.assertEqual(traces_by_program(data), {
            "win32:hklm64:ExampleTool": [],
            "win32:hklm64:ExampleToolBin": [footprint_trace(
                "firewall_rules", "firewall:local:{EXAMPLE-RULE-1}", "path")],
            "win32:hklm64:ExampleRoot": [],
        })
        self.assertEqual(data["shared"], [])

    def test_vendor_folder_links_and_shared(self):
        names = ("Solo Vendor", "Twin Vendor")
        data = load_data(inventory.VENDOR_FOLDERS_FILE)
        for name in names:
            self.assertNotIn(name.casefold(), {n.casefold() for n in data["windows_names"]})
            self.assertNotIn(name.casefold(), {n.casefold() for n in data["vendors"]})
        solo, one, two = ("win32:hklm64:ExampleSolo", "win32:hklm64:ExampleTwinOne",
                          "win32:hklm64:ExampleTwinTwo")
        programs = [
            fixtures.win32_row("Example Solo", "ExampleSolo",
                               install_location=VENDOR_ROOT + r"\Solo Vendor\App"),
            fixtures.win32_row("Example Twin One", "ExampleTwinOne",
                               install_location=VENDOR_ROOT + r"\Twin Vendor\One"),
            fixtures.win32_row("Example Twin Two", "ExampleTwinTwo",
                               install_location=VENDOR_ROOT + r"\Twin Vendor\Two"),
        ]
        summary = self.run_with(self.data_dir, programs, folders=names)
        saved = saved_footprints(self.data_dir)
        self.assertEqual(traces_by_program(saved), {
            solo: [footprint_trace("vendor_folders", vendor_key("Solo Vendor"),
                                   "install_location")],
            one: [],
            two: [],
        })
        self.assertEqual(saved["shared"], [{
            "kind": "vendor_folders", "key": vendor_key("Twin Vendor"),
            "linked_by": "install_location", "programs": [one, two],
            "first_seen": "2026-03-10", "present": True, "gone_since": None,
            "seen_elevated": False}])
        self.assertEqual(summary["footprint_counts"]["shared"], 1)

    def test_time_link_then_explicit_link(self):
        base, new, folder_key = "win32:hklm64:ExampleBase", "win32:hklm64:ExampleNew", \
            vendor_key(FOLDER)
        summary = self.time_runs(self.data_dir, [BASE, NEW], [FOLDER])
        self.assertEqual(traces_by_program(saved_footprints(self.data_dir)), {
            base: [],
            new: [footprint_trace("vendor_folders", folder_key, "time", "2026-03-11")],
        })
        self.assertEqual(summary["footprint_time_links"], [{
            "id": "t1", "program": new, "name": "Example New", "kind": "vendor_folders",
            "trace_name": FOLDER, "first_seen": "2026-03-11"}])
        self.assertEqual(summary["footprint_counts"], {
            "programs": 2, "programs_gone": 0, "traces": 0, "traces_present": 0,
            "shared": 0, "gone_with_present_traces": 0, "time_links": 1,
            "time_links_present": 1})

        located = fixtures.win32_row("Example New", "ExampleNew",
                                     install_location=f"{VENDOR_ROOT}\\{FOLDER}\\App")
        summary = self.run_with(self.data_dir, [BASE, located], folders=[FOLDER], now=THIRD)
        # AC-11: the time trace goes; the explicit link keeps the day the trace appeared.
        self.assertEqual(traces_by_program(saved_footprints(self.data_dir)), {
            base: [],
            new: [footprint_trace("vendor_folders", folder_key, "install_location",
                                  "2026-03-11")],
        })
        self.assertEqual(summary["footprint_counts"], {
            "programs": 2, "programs_gone": 0, "traces": 1, "traces_present": 1,
            "shared": 0, "gone_with_present_traces": 0, "time_links": 0,
            "time_links_present": 0})
        self.assertEqual(summary["footprint_time_links"], [])

    def test_time_link_then_shared(self):
        # AC-13: a folder that is a time trace and later holds two programs' locations
        # is saved once in shared, with the date the folder appeared (the second run).
        base, new, folder_key = "win32:hklm64:ExampleBase", "win32:hklm64:ExampleNew", \
            vendor_key(FOLDER)
        self.time_runs(self.data_dir, [BASE, NEW], [FOLDER])
        self.assertEqual(traces_by_program(saved_footprints(self.data_dir))[new],
                         [footprint_trace("vendor_folders", folder_key, "time", "2026-03-11")])

        located = [
            fixtures.win32_row("Example Base", "ExampleBase",
                               install_location=f"{VENDOR_ROOT}\\{FOLDER}\\Base"),
            fixtures.win32_row("Example New", "ExampleNew",
                               install_location=f"{VENDOR_ROOT}\\{FOLDER}\\App"),
        ]
        self.run_with(self.data_dir, located, folders=[FOLDER], now=THIRD)
        saved = saved_footprints(self.data_dir)
        self.assertEqual(traces_by_program(saved), {base: [], new: []})
        self.assertEqual(saved["shared"], [{
            "kind": "vendor_folders", "key": folder_key, "linked_by": "install_location",
            "programs": [base, new], "first_seen": "2026-03-11", "present": True,
            "gone_since": None, "seen_elevated": False}])

    def test_time_link_clean(self):
        for label, programs, folders in (("folder only", [BASE], [FOLDER]),
                                         ("program only", [BASE, NEW], [])):
            with self.subTest(label):
                data_dir = self.new_data_dir()
                summary = self.time_runs(data_dir, programs, folders)
                traces = [t for e in saved_footprints(data_dir)["entries"] for t in e["traces"]]
                self.assertEqual(traces, [])
                self.assertEqual(summary["footprint_time_links"], [])

    def test_unreadable_footprints_left_as_they_were(self):
        for label, text in (("not JSON", '{"schema_version": 2, "entries": ['),
                            ("time trace in shared",
                             json.dumps(fixtures.footprints_time_in_shared()))):
            with self.subTest(label):
                data_dir = self.new_data_dir()
                path = fixtures.write_footprints(data_dir, text)
                before = path.read_bytes()
                summary = self.run_with(data_dir, [BASE])
                self.assertEqual((summary["footprint_counts"], summary["footprint_time_links"]),
                                 (None, None))
                self.assertEqual(len(not_checked_for(summary, "state/footprints.json")), 1)
                self.assertEqual(path.read_bytes(), before)

    def test_first_run_creates_footprints(self):
        path = self.data_dir / "state" / "footprints.json"
        self.assertFalse(path.exists())
        programs = [fixtures.win32_row("Example Tool", "ExampleTool",
                                       install_location=r"C:\Invented\Tool")]
        rules = [fixtures.firewall_app_rule("{EXAMPLE-RULE-1}", "Example Tool Rule",
                                            r"C:\Invented\Tool\t.exe")]
        summary = self.run_with(self.data_dir, programs, rules)
        self.assertTrue(path.is_file())
        self.assertEqual(traces_by_program(saved_footprints(self.data_dir)), {
            "win32:hklm64:ExampleTool": [footprint_trace(
                "firewall_rules", "firewall:local:{EXAMPLE-RULE-1}", "path")]})
        self.assertEqual(summary["footprint_counts"], {
            "programs": 1, "programs_gone": 0, "traces": 1, "traces_present": 1,
            "shared": 0, "gone_with_present_traces": 0, "time_links": 0,
            "time_links_present": 0})
        self.assertEqual(summary["footprint_time_links"], [])

    def test_report_profile_matches(self):
        profile = load_data(PROFILE)
        letters = contract_id_letters()
        self.assertEqual(set(profile["detail_sections"]), set(inventory.DETAIL_SECTIONS))
        self.assertEqual(set(letters), set(inventory.DETAIL_SECTIONS))
        # The profile pairs each detail section with the id letter at the same place.
        self.assertEqual(len(profile["id_letters"]), len(profile["detail_sections"]))
        self.assertEqual(dict(zip(profile["detail_sections"], profile["id_letters"])), letters)
        self.assertEqual([(cut["list"], cut["prefix"]) for cut in profile["truncated"]
                          if letters.get(cut["list"]) != cut["prefix"]], [])
        summary = self.run_with(self.data_dir, [BASE], folders=[FOLDER])
        self.assertEqual([key for key in profile["required_keys"] if key not in summary], [])
        # AC-12: each item id of a filled detail section is the profile's letter of that
        # section and a number; the program and the unowned folder fill two sections.
        detail = load_data(summary["detail_file"])
        letter_of = dict(zip(profile["detail_sections"], profile["id_letters"]))
        filled = {name: [item["id"] for item in detail[name]]
                  for name in inventory.DETAIL_SECTIONS if detail[name]}
        self.assertLessEqual({"programs", "vendor_folders"}, set(filled))
        self.assertEqual({name: [i for i in ids if not re.fullmatch(rf"{letter_of[name]}\d+", i)]
                          for name, ids in filled.items()},
                         {name: [] for name in filled})


if __name__ == "__main__":
    unittest.main()
