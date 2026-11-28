import collections
import importlib
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.loader import ROOT, load

fixtures = importlib.import_module("tests.ush-settings.fixtures")
settings = load("ush-settings", "settings")
check_report = load("ush-common", "check_report")

CONTRACT = ROOT / "skills" / "ush-settings" / "references" / "summary-contract.md"


def contract_section(heading):
    text = CONTRACT.read_text(encoding="utf-8")
    return text.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]


def contract_keys():
    """The top-level keys of summary-contract.md "Top-level fields": in each bullet, the
    backticked names outside parentheses and before the first ``:``."""
    section = contract_section("Top-level fields")
    bullets = re.split(r"\n- ", "\n" + section.strip())[1:]
    keys = set()
    for bullet in bullets:
        bare = re.sub(r"\([^)]*\)", "", bullet).split(":", 1)[0]
        keys.update(re.findall(r"`([^`]+)`", bare))
    return keys


def contract_sources():
    """The source names of summary-contract.md "Sources": the backticked names of the
    list after "is left out):", in order."""
    paragraph = contract_section("Sources").split("Besides", 1)[0]
    return re.findall(r"`([^`]+)`", paragraph.split("):", 1)[1])


def statuses(summary):
    return {entry["name"]: entry["status"] for entry in summary["sources"]}


def not_checked_for(summary, name):
    return [entry for entry in summary["not_checked"] if entry["what"] == name]


def detail_items(summary):
    return {item["entry"]: item
            for item in fixtures.read_json(summary["detail_file"])["settings"]}


def fail_machine(*args, **kwargs):
    raise AssertionError("the test reached the machine")


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.data_dir = self.new_dir()
        self.entries = settings.catalogue.load(settings.CATALOGUE_PATH)

    def new_dir(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name).absolute()

    def target_location(self, entry):
        """The location a block of ``entry`` writes to (``apply.location``)."""
        return fixtures.location_key(entry["read"]["locations"][entry["apply"]["location"]])

    def changed_runs(self, usage=()):
        """K5 of M1: two runs in ``self.data_dir`` with every registry location answered;
        E1 (the first registry entry with a numeric ``expected``) is in ``expected`` in
        the first run and outside it in the second. Returns ``(E1, first, second)``;
        ``usage`` rows are added to the second run."""
        entry = fixtures.numeric_registry_entry(self.entries)
        target = self.target_location(entry)
        inside, outside = entry["expected"][0], max(entry["expected"]) + 1
        first = fixtures.run_summary(self, settings, self.data_dir, fixtures.FakePs(
            self, {"registry_values": fixtures.registry_answer({target: inside})}))
        second = fixtures.run_summary(self, settings, self.data_dir, fixtures.FakePs(
            self, {"registry_values": fixtures.registry_answer({target: outside}),
                   "capability_usage": list(usage)}), now=fixtures.LATER)
        return entry, first, second


class TestContract(SettingsTest):
    def test_partial_injection(self):
        fake = fixtures.FakePs(self)
        with mock.patch.object(settings, "default_run_ps", fail_machine), \
                mock.patch.object(settings, "default_is_admin", fail_machine):
            with self.assertRaises(TypeError):
                settings.main(["--data-dir", str(self.data_dir)], run_ps=fake)
            with self.assertRaises(TypeError):
                settings.main(["--data-dir", str(self.data_dir)], is_admin=fail_machine)
        self.assertEqual(fake.calls, [])
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_empty_run(self):
        fake = fixtures.FakePs(self)
        code, printed, _ = fixtures.run_main(settings, self.data_dir, fake)
        self.assertEqual(code, 0)
        summary = json.loads(printed)
        stamp = fixtures.NOW.strftime("%Y%m%d-%H%M%S")
        summary_file = self.data_dir / "work" / f"settings-{stamp}.summary.json"
        self.assertEqual(fixtures.read_json(summary_file), summary)
        self.assertTrue(Path(summary["detail_file"]).is_file())

        self.assertEqual(set(summary), contract_keys())
        self.assertEqual(summary["skill"], "ush-settings")
        self.assertIs(summary["elevated"], False)
        sources = contract_sources()
        self.assertEqual([entry["name"] for entry in summary["sources"]], sources)
        self.assertEqual(statuses(summary),
                         {name: ("not_run" if name == "shadow_storage" else "empty")
                          for name in sources})
        self.assertEqual(len(not_checked_for(summary, "shadow_storage")), 1)
        self.assertEqual(len(not_checked_for(summary, "EditionID")), 1)

        items = detail_items(summary)
        registry = [entry["id"] for entry in self.entries
                    if entry["read"]["type"] == "registry"]
        self.assertEqual({items[entry_id]["state"] for entry_id in registry}, {"not_read"})
        by_state = summary["counts"]["by_state"]
        self.assertEqual(sum(by_state.values()), len(self.entries))
        listed = collections.Counter(item["state"] for item in items.values())
        self.assertEqual(by_state, {state: listed.get(state, 0) for state in by_state})
        self.assertEqual(set(summary["comparison"].values()), {"no_baseline"})
        self.assertEqual(summary["baseline"]["status"], "none")
        self.assertEqual(summary["truncated"], 0)
        self.assertNotIn("shadow_storage", fake.calls)

    def test_elevated_run(self):
        fake = fixtures.FakePs(self, admin=True)
        summary = fixtures.run_summary(self, settings, self.data_dir, fake, admin=True)
        self.assertIn("shadow_storage", fake.calls)
        self.assertIs(summary["elevated"], True)
        self.assertEqual(statuses(summary)["shadow_storage"], "empty")
        self.assertEqual(not_checked_for(summary, "shadow_storage"), [])

    def test_unreadable_source(self):
        empty = fixtures.run_summary(self, settings, self.new_dir(), fixtures.FakePs(self))
        error = "Get-Service : Access is denied (invented)"
        fake = fixtures.FakePs(self, {"services": fixtures.failed(1, error)})
        summary = fixtures.run_summary(self, settings, self.data_dir, fake)
        self.assertEqual(statuses(summary), {**statuses(empty), "services": "unreadable"})
        [source] = [entry for entry in summary["sources"] if entry["name"] == "services"]
        self.assertEqual(source["reason"], error)
        self.assertEqual(not_checked_for(summary, "services"),
                         [{"what": "services", "reason": error}])
        items = detail_items(summary)
        read_by_services = [entry["id"] for entry in self.entries
                            if settings.JOB_OF_TYPE.get(entry["read"]["type"]) == "services"]
        self.assertTrue(read_by_services)
        for entry_id in read_by_services:
            self.assertEqual(items[entry_id]["state"], "not_read")
            self.assertEqual(items[entry_id]["reason"], f"services was not read: {error}")

    def test_second_run_changes(self):
        entry, first, second = self.changed_runs()
        inside, outside = entry["expected"][0], max(entry["expected"]) + 1
        self.assertEqual(second["baseline"]["status"], "compared")
        self.assertEqual(second["comparison"]["settings"], "compared")
        e_id = detail_items(first)[entry["id"]]["id"]
        self.assertEqual(second["changes"], [{
            "id": "c1", "key": entry["id"], "change": "changed", "entry": entry["id"],
            "area": entry["area"], "title": entry["title"], "state": "differs",
            "before": inside, "after": outside}])
        self.assertEqual(detail_items(second)[entry["id"]]["id"], e_id)

        omit = {fixtures.location_key(location) for location in entry["read"]["locations"]}
        third = fixtures.run_summary(self, settings, self.data_dir, fixtures.FakePs(
            self, {"registry_values": fixtures.registry_answer(omit=omit)}),
            now=fixtures.LATEST)
        self.assertEqual(detail_items(third)[entry["id"]]["state"], "not_read")
        self.assertEqual([change for change in third["changes"]
                          if change["entry"] == entry["id"]], [])

    def test_detail_and_block_start_no_job(self):
        entry, _, second = self.changed_runs()
        items = detail_items(second)
        e_id = items[entry["id"]]["id"]
        detail_file = second["detail_file"]
        environ = {k: v for k, v in os.environ.items() if k != "USH_DATA_DIR"}
        fake = fixtures.FakePs(self)
        with mock.patch.dict(os.environ, environ, clear=True):
            code, printed, _ = fixtures.run_main(
                settings, None, fake, args=("--detail", e_id, "--detail-file", detail_file))
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(printed), items[entry["id"]])
            code, printed, _ = fixtures.run_main(
                settings, None, fake, args=("--block", e_id, "--detail-file", detail_file))
            self.assertEqual(code, 0)
            lines = printed.splitlines()
            target = entry["read"]["locations"][entry["apply"]["location"]]
            writes = [line for line in lines if line.startswith("New-ItemProperty ")
                      and target["path"] in line and f"'{target['name']}'" in line]
            apply = entry["apply"]
            self.assertIn(settings.HEADER_NORMAL, lines)
            self.assertIn(settings.HEADER_ROLLBACK_NORMAL, lines)
            change, rollback = writes
            self.assertLess(lines.index(settings.HEADER_NORMAL), lines.index(change))
            self.assertLess(lines.index(settings.HEADER_ROLLBACK_NORMAL),
                            lines.index(rollback))
            self.assertIn(f" -Value {apply['value']} -PropertyType {apply['kind']} ", change)
            outside = max(entry["expected"]) + 1
            self.assertIn(f" -Value {outside} -PropertyType DWord ", rollback)
            for option in ("--detail", "--block"):
                code, _, _ = fixtures.run_main(
                    settings, None, fake, args=(option, "e999", "--detail-file", detail_file))
                self.assertEqual(code, 1, option)
        self.assertEqual(fake.calls, [])

    def test_budget_cuts_usage_only(self):
        rows = [fixtures.usage_row(n) for n in range(400)]
        code, printed, _ = fixtures.run_main(settings, self.data_dir, fixtures.FakePs(
            self, {"registry_values": fixtures.registry_answer(),
                   "capability_usage": rows}))
        self.assertEqual(code, 0)
        printed = printed.rstrip("\n")
        self.assertLessEqual(len(printed), settings.SUMMARY_MAX_CHARS)
        summary = json.loads(printed)
        self.assertGreater(summary["truncated"], 0)
        detail = fixtures.read_json(summary["detail_file"])
        self.assertEqual(len(detail["usage"]), len(rows))
        self.assertEqual(len(summary["usage"]) + summary["truncated"], len(detail["usage"]))
        self.assertEqual([item["id"] for item in summary["settings"]],
                         [item["id"] for item in detail["settings"]
                          if item["state"] in settings.LISTED_STATES])


PROFILE = ROOT / "skills" / "ush-settings" / "data" / "report-profile.json"


class TestData(SettingsTest):
    def entry_runs(self, values):
        """A run on the real catalogue with every registry location answered (``values``
        set); returns ``(summary, detail items)``."""
        summary = fixtures.run_summary(self, settings, self.new_dir(), fixtures.FakePs(
            self, {"registry_values": fixtures.registry_answer(values)}))
        return summary, detail_items(summary)

    def test_catalogue_clean(self):
        entry = fixtures.numeric_registry_entry(self.entries, default_outside=True)
        preference = fixtures.role_location(entry, "preference")
        summary, items = self.entry_runs({preference: entry["expected"][0]})
        absent, _ = self.entry_runs({})
        self.assertEqual(items[entry["id"]]["state"], "matches")
        by_state = summary["counts"]["by_state"]
        self.assertEqual(by_state["matches"], absent["counts"]["by_state"]["matches"] + 1)
        self.assertEqual(by_state["matches"],
                         sum(1 for item in items.values() if item["state"] == "matches"))
        self.assertNotIn(entry["id"], [item["entry"] for item in summary["settings"]])

    def test_catalogue_match(self):
        entry = fixtures.numeric_registry_entry(self.entries, default_outside=True)
        summary, items = self.entry_runs({})
        self.assertEqual(items[entry["id"]]["state"], "differs")
        listed = summary["settings"]
        [item] = [item for item in listed if item["entry"] == entry["id"]]
        self.assertIs(item["has_block"], True)
        others = [n for n, other in enumerate(listed) if other["state"] != "differs"]
        self.assertTrue(others)
        self.assertLess(listed.index(item), min(others))

    def test_broken_catalogue_stops(self):
        broken = fixtures.broken_catalogue(settings.CATALOGUE_PATH, self.new_dir())
        fake = fixtures.FakePs(self)
        with mock.patch.object(settings, "CATALOGUE_PATH", broken):
            code, printed, error = fixtures.run_main(settings, self.data_dir, fake)
        self.assertEqual(code, 2)
        self.assertIn("nothing was read", error)
        self.assertEqual(printed, "")
        self.assertEqual(fake.calls, [])
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_report_profile_matches(self):
        profile = check_report.load_profile("ush-settings")
        raw = json.loads(PROFILE.read_text(encoding="utf-8"))
        _, _, summary = self.changed_runs(usage=[fixtures.usage_row(1)])
        detail = fixtures.read_json(summary["detail_file"])
        self.assertEqual(set(profile.detail_sections), set(settings.DETAIL_SECTIONS))
        for section in profile.detail_sections:
            self.assertIn(section, detail)
        ids = [item_id for key in raw["id_keys"]
               for item_id in fixtures.values_of([summary, detail], key)]
        for item_id in ids:
            self.assertIsNotNone(profile.item_id.fullmatch(item_id), item_id)
        seen = {item_id[0] for item_id in ids}
        self.assertEqual(set(raw["id_letters"]), seen)
        self.assertEqual(seen, {"e", "c", "u"})
        for path in profile.required_lists:
            self.assertIsInstance(check_report.dotted(summary, path), list, path)
        keys = fixtures.keys_at_any_depth([summary, detail])
        for key in raw["path_keys"]:
            self.assertIn(key, keys)
        self.assertEqual([(cut["list"], cut["prefix"]) for cut in profile.truncated],
                         [("usage", "u")])
