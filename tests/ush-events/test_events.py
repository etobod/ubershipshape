import importlib
import json
import math
import re
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from tests.loader import ROOT, load

fixtures = importlib.import_module("tests.ush-events.fixtures")
events = load("ush-events", "events")

CONTRACT = ROOT / "skills" / "ush-events" / "references" / "summary-contract.md"
EMPTY_SOURCES = [("System", "A"), ("Application", "A"), ("System", "B")]


def contract_keys():
    """The summary keys of summary-contract.md "Summary fields": the shared fields named
    in the parentheses after "Besides the shared fields" and every backticked name in the
    first cell of each table row."""
    text = CONTRACT.read_text(encoding="utf-8")
    section = text.split("\n## Summary fields\n", 1)[1].split("\n#", 1)[0]
    shared = section.split("Besides the shared fields (", 1)[1].split(")", 1)[0]
    keys = set(re.findall(r"`([^`]+)`", shared))
    for row in (line for line in section.splitlines() if line.startswith("| `")):
        keys.update(re.findall(r"`([^`]+)`", row.split("|")[1]))
    return keys


def statuses(summary):
    return {(src["log"], src["pass"]): src["status"] for src in summary["sources"]}


def source(summary, log, pass_):
    [found] = [src for src in summary["sources"]
               if (src["log"], src["pass"]) == (log, pass_)]
    return found


def fail_machine(*args, **kwargs):
    raise AssertionError("the test reached the machine")


def new_data_dir(test):
    folder = tempfile.TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    return Path(folder.name).absolute()


class TestContract(unittest.TestCase):
    def setUp(self):
        self.data_dir = new_data_dir(self)

    def test_partial_injection(self):
        fake = fixtures.FakePs(self)
        with mock.patch.object(events, "default_run_ps", fail_machine), \
                mock.patch.object(events, "default_read_dumps", fail_machine), \
                self.assertRaises(TypeError):
            events.main(["--data-dir", str(self.data_dir)], run_ps=fake, now=fixtures.NOW)
        self.assertEqual(fake.calls, [])
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_empty_run(self):
        fake, dumps = fixtures.FakePs(self), fixtures.FakeDumps()
        code, printed = fixtures.run_main(events, self.data_dir, fake, dumps)
        self.assertEqual(code, 0)
        self.assertEqual(fake.outside, [])
        summary = json.loads(printed)
        stamp = fixtures.NOW.strftime("%Y%m%d-%H%M%S")
        summary_file = self.data_dir / "work" / f"events-{stamp}.summary.json"
        self.assertEqual(fixtures.read_json(summary_file), summary)
        self.assertEqual(summary["summary_file"], str(summary_file))
        self.assertTrue(Path(summary["detail_file"]).is_file())

        self.assertEqual(set(summary), contract_keys())
        self.assertEqual(summary["skill"], "ush-events")
        self.assertEqual(summary["truncated"], 0)
        end = fixtures.NOW.isoformat()
        self.assertEqual(summary["window"],
                         {"start": fixtures.WINDOW_START.isoformat(), "end": end,
                          "days": fixtures.DAYS})
        self.assertEqual([(src["log"], src["pass"]) for src in summary["sources"]],
                         EMPTY_SOURCES)
        for src in summary["sources"]:
            self.assertEqual((src["status"], src["reason"], src["event_count"],
                              src["log_oldest_record"], src["coverage_start"]),
                             ("empty", None, 0, None, end), src)
        self.assertEqual(len(summary["not_checked"]), 2)
        for log in ("System", "Application"):
            self.assertEqual(len([item for item in summary["not_checked"]
                                  if log in item["what"]]), 1, log)
        for name in ("groups", "noise", "boots", "anomalies", "reliability_records"):
            self.assertEqual(summary[name], [], name)
        self.assertEqual((summary["reliability"]["status"],
                          summary["reliability"]["records_status"]), ("empty", "empty"))
        self.assertEqual(summary["dumps"]["status"], "empty")
        self.assertEqual(dumps.calls, 1)

    def test_unreadable_pass(self):
        empty = fixtures.run_summary(self, events, new_data_dir(self), fixtures.FakePs(self))
        app_error = "Get-WinEvent : Access to the invented log is denied"
        boot_error = "Get-WinEvent : The invented query failed"
        fake = fixtures.FakePs(self, {"A:Application": fixtures.failed(1, app_error),
                                      "B:System": fixtures.failed(1, boot_error)})
        summary = fixtures.run_summary(self, events, self.data_dir, fake)
        self.assertEqual(statuses(summary),
                         {**statuses(empty), ("Application", "A"): "unreadable",
                          ("System", "B"): "unreadable"})
        app = source(summary, "Application", "A")
        self.assertEqual((app["event_count"], app["reason"]), (0, app_error))
        [item] = [item for item in summary["not_checked"] if item["reason"] == app_error]
        self.assertIn("Application", item["what"])
        self.assertIn("pass A", item["what"])
        self.assertIsNone(summary["boots"])
        self.assertEqual(source(summary, "System", "A"), source(empty, "System", "A"))

    def test_no_match_is_empty(self):
        empty = fixtures.run_summary(self, events, new_data_dir(self), fixtures.FakePs(self))
        stderr = ("Get-WinEvent : No events were found that match the specified selection "
                  "criteria. FullyQualifiedErrorId : NoMatchingEventsFound,Example")
        fake = fixtures.FakePs(self, {"A:System": fixtures.failed(1, stderr)})
        summary = fixtures.run_summary(self, events, self.data_dir, fake)
        self.assertEqual(summary["sources"], empty["sources"])
        self.assertEqual(summary["not_checked"], empty["not_checked"])
        self.assertEqual([item for item in summary["not_checked"]
                          if "System" in item["what"] and "pass A" in item["what"]], [])

    def test_group_ids_stable(self):
        p1 = fixtures.event_row("Example-Provider-One", 101, record_id=10)
        first = fixtures.run_summary(self, events, self.data_dir,
                                     fixtures.FakePs(self, {"A:System": [p1]}))
        [before] = first["groups"]
        p2 = [fixtures.event_row("Example-Provider-Two", 202, record_id=n) for n in (11, 12)]
        second = fixtures.run_summary(self, events, self.data_dir,
                                      fixtures.FakePs(self, {"A:System": [p1, *p2]}),
                                      now=fixtures.LATER)
        ids = {group["provider"]: group["id"] for group in second["groups"]}
        self.assertEqual([group["provider"] for group in second["groups"]],
                         ["Example-Provider-Two", "Example-Provider-One"])
        self.assertEqual(ids["Example-Provider-One"], before["id"])
        self.assertNotEqual(ids["Example-Provider-Two"], before["id"])
        self.assertRegex(ids["Example-Provider-Two"], r"^g\d+$")

    def test_detail_starts_no_job(self):
        row = fixtures.event_row("Example-Provider-One", 101)
        summary = fixtures.run_summary(self, events, self.data_dir,
                                       fixtures.FakePs(self, {"A:System": [row]}))
        [group] = fixtures.read_json(summary["detail_file"])["groups"]
        fake, dumps = fixtures.FakePs(self), fixtures.FakeDumps()
        code, printed = fixtures.run_main(
            events, self.data_dir, fake, dumps,
            args=("--detail", group["id"], "--detail-file", summary["detail_file"]))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(printed), group)
        self.assertEqual((fake.calls, dumps.calls), ([], 0))
        code, _ = fixtures.run_main(
            events, self.data_dir, fake, dumps,
            args=("--detail", "g999", "--detail-file", summary["detail_file"]))
        self.assertEqual(code, 1)
        self.assertEqual((fake.calls, dumps.calls), ([], 0))

    def test_budget_cuts_groups_only(self):
        message = " ".join(["invented"] * 25)[:200]
        rows = [fixtures.event_row(f"Example-Provider-{n:03d}", 100, record_id=n,
                                   time=fixtures.NOW - timedelta(minutes=n), message=message)
                for n in range(1, 151)]
        noisy = events.load_noise()[0]
        noise_row = fixtures.event_row(noisy["provider"], noisy["event_id"], record_id=999)
        # The same run without the 150 groups: its noise and not_checked are the whole lists.
        code, printed = fixtures.run_main(events, new_data_dir(self),
                                          fixtures.FakePs(self, {"A:System": [noise_row]}),
                                          fixtures.FakeDumps())
        self.assertEqual(code, 0)
        small = json.loads(printed)
        self.assertEqual(len(small["noise"]), 1)
        self.assertGreater(len(small["not_checked"]), 0)
        fake = fixtures.FakePs(self, {"A:System": [*rows, noise_row]})
        code, printed = fixtures.run_main(events, self.data_dir, fake, fixtures.FakeDumps())
        self.assertEqual(code, 0)
        text = printed.rstrip("\n")
        self.assertLessEqual(len(text), events.SUMMARY_MAX_CHARS)
        summary = json.loads(text)
        self.assertGreater(summary["truncated"], 0)
        detail_groups = fixtures.read_json(summary["detail_file"])["groups"]
        self.assertEqual(len(detail_groups), 150)
        self.assertEqual(len(summary["groups"]) + summary["truncated"], len(detail_groups))
        self.assertEqual(summary["groups"], detail_groups[:len(summary["groups"])])
        self.assertEqual((summary["noise"], summary["not_checked"]),
                         (small["noise"], small["not_checked"]))


DATA = ROOT / "skills" / "ush-events" / "data"


def by_key(items):
    keyed = {(item["provider"], item["event_id"]): item for item in items}
    if len(keyed) != len(items):
        raise AssertionError(f"two items share a provider and event id: {items}")
    return keyed


def halves(groups):
    """Keyed by provider alone: each trend case uses one provider and halves_rows' one event id."""
    by_name = {group["provider"]: (group["first_half"], group["second_half"], group["trend"])
               for group in groups}
    if len(by_name) != len(groups):
        raise AssertionError(f"two groups share a provider: {groups}")
    return by_name


class TestData(unittest.TestCase):
    def setUp(self):
        self.data_dir = new_data_dir(self)
        self.noise = events.load_noise()
        self.rule = events.load_trend()

    def summary_of(self, rows):
        jobs = {**fixtures.covered_jobs(), "A:System": rows}
        return fixtures.run_summary(self, events, self.data_dir, fixtures.FakePs(self, jobs))

    def assert_stopped(self, code, fake, dumps):
        self.assertEqual(code, 1)
        self.assertEqual((fake.calls, dumps.calls), ([], 0))
        self.assertEqual(list(self.data_dir.rglob("*.summary.json")), [])

    def test_boots_clean(self):
        # Ordinary boots. The first sleeps and wakes twice, then shuts down with a 6006. The
        # second ends with no 6006 (a Fast Startup shutdown) and a Fast Startup boot follows;
        # that one ends with no 6006 either and a cold boot reporting a good last shutdown
        # follows.
        markers = [("Microsoft-Windows-Kernel-General", 12, []), ("EventLog", 6009, []),
                   ("EventLog", 6005, []), ("Microsoft-Windows-Kernel-Boot", 27, ["0"]),
                   ("Microsoft-Windows-Kernel-Boot", 20, ["True"])]
        sleep = [("Microsoft-Windows-Kernel-Power", 506, []),
                 ("Microsoft-Windows-Kernel-Power", 507, [])]
        first = markers + sleep + sleep + [("EventLog", 6006, [])]
        fast = [("Microsoft-Windows-Kernel-Boot", 27, ["1"])]
        start = fixtures.NOW - timedelta(days=3)
        rows = []
        for n, (provider, event_id, properties) in enumerate(first + markers + fast + markers):
            row = fixtures.event_row(provider, event_id, level=4, record_id=500 + n,
                                     time=start + timedelta(hours=n))
            row["Properties"] = properties
            rows.append(row)
        jobs = {**fixtures.covered_jobs(), "B:System": rows}
        summary = fixtures.run_summary(self, events, self.data_dir, fixtures.FakePs(self, jobs))
        self.assertEqual(summary["anomalies"], [])
        self.assertEqual([(boot["boot_type"], boot["clean_shutdown"])
                          for boot in summary["boots"]],
                         [("cold", True), ("cold", None), ("fast_startup", None), ("cold", None)])
        self.assertEqual(summary["not_checked"], [])

    def test_noise_clean(self):
        first = self.noise[0]
        own_ids = {entry["event_id"] for entry in self.noise
                   if entry["provider"] == first["provider"]}
        other_id = next(n for n in range(1, 100000) if n not in own_ids)
        stranger = "Example-Provider-Clean"
        self.assertNotIn(stranger, {entry["provider"] for entry in self.noise})
        summary = self.summary_of([
            fixtures.event_row(first["provider"], other_id, record_id=1),
            fixtures.event_row(stranger, first["event_id"], record_id=2)])
        self.assertEqual(summary["noise"], [])
        self.assertEqual(set(by_key(summary["groups"])),
                         {(first["provider"], other_id), (stranger, first["event_id"])})

    def test_noise_match(self):
        first = self.noise[0]
        summary = self.summary_of([
            fixtures.event_row(first["provider"], first["event_id"], record_id=n)
            for n in (1, 2)])
        [item] = summary["noise"]
        self.assertEqual((item["provider"], item["event_id"], item["count"], item["reason"]),
                         (first["provider"], first["event_id"], 2, first["reason"]))
        self.assertNotIn((first["provider"], first["event_id"]),
                         by_key(summary["groups"]))

    def test_trend_clean(self):
        min_count, factor = math.ceil(self.rule["min_count"]), self.rule["factor"]
        delta = math.ceil(self.rule["min_delta"])
        # Preconditions on trend.json, not on the code: a new rule may need new cases here.
        self.assertGreater(factor, 1, "precondition on trend.json: factor above 1")
        self.assertGreaterEqual(min_count, 2, "precondition on trend.json: min_count 2+")
        even = math.ceil(min_count / 2)
        # A half `delta` above the other but below `factor` times it, at least min_count in all.
        low = max(math.floor(delta / (factor - 1)) + 1, min_count)
        # A half `factor` times the other but fewer than `delta` above it, at least min_count.
        small = next(n for n in range(1, min_count + 1) if n + math.ceil(factor * n) >= min_count)
        big = math.ceil(factor * small)
        self.assertLess(big - small, delta,
                        "precondition on trend.json: the factor-only case needs big - small < min_delta")
        midpoint = fixtures.NOW - timedelta(days=fixtures.DAYS / 2)
        rows = (fixtures.halves_rows("Example-Even", even, even, 1000)
                + fixtures.halves_rows("Example-Slow-Up", low, low + delta, 2000)
                + fixtures.halves_rows("Example-Slow-Down", low + delta, low, 3000)
                + fixtures.halves_rows("Example-Factor-Up", small, big, 4000)
                + fixtures.halves_rows("Example-Factor-Down", big, small, 5000)
                + fixtures.halves_rows("Example-Few", 0, min_count - 1, 6000)
                + [fixtures.event_row("Example-Midpoint", 100, record_id=7000, time=midpoint)])
        self.assertEqual(halves(self.summary_of(rows)["groups"]),
                         {"Example-Even": (even, even, "stable"),
                          "Example-Slow-Up": (low, low + delta, "stable"),
                          "Example-Slow-Down": (low + delta, low, "stable"),
                          "Example-Factor-Up": (small, big, "stable"),
                          "Example-Factor-Down": (big, small, "stable"),
                          "Example-Few": (0, min_count - 1, "too_few"),
                          "Example-Midpoint": (0, 1, "too_few")})

    def test_trend_match(self):
        high = max(math.ceil(self.rule["factor"]), 1 + math.ceil(self.rule["min_delta"]),
                   math.ceil(self.rule["min_count"]) - 1)
        rows = (fixtures.halves_rows("Example-Up", 1, high, 1000)
                + fixtures.halves_rows("Example-Down", high, 1, 2000))
        self.assertEqual(halves(self.summary_of(rows)["groups"]),
                         {"Example-Up": (1, high, "rising"),
                          "Example-Down": (high, 1, "falling")})

    def test_broken_trend_stops(self):
        broken = self.data_dir.parent / f"{self.data_dir.name}-trend.json"
        self.addCleanup(broken.unlink, missing_ok=True)
        broken.write_text(json.dumps({**self.rule, "min_count": -1}), encoding="utf-8")
        fake, dumps = fixtures.FakePs(self), fixtures.FakeDumps()
        code, _ = fixtures.run_main(events, self.data_dir, fake, dumps, trend_file=broken)
        self.assert_stopped(code, fake, dumps)

    def test_broken_noise_stops(self):
        broken = self.data_dir.parent / f"{self.data_dir.name}-noise.json"
        self.addCleanup(broken.unlink, missing_ok=True)
        entry = {key: value for key, value in self.noise[0].items() if key != "reason"}
        broken.write_text(json.dumps([entry]), encoding="utf-8")
        fake, dumps = fixtures.FakePs(self), fixtures.FakeDumps()
        with mock.patch.object(events, "DEFAULT_NOISE_FILE", broken):
            code, _ = fixtures.run_main(events, self.data_dir, fake, dumps)
        self.assert_stopped(code, fake, dumps)

    def test_report_profile_matches(self):
        profile = fixtures.read_json(DATA / "report-profile.json")
        self.assertEqual(set(profile["detail_sections"]), set(events.DETAIL_SECTIONS))
        self.assertEqual(set(profile["id_letters"]),
                         {name[0] for name in events.DETAIL_SECTIONS})
        first = self.noise[0]
        summary = self.summary_of([
            fixtures.event_row("Example-Provider-One", 101, record_id=1),
            fixtures.event_row(first["provider"], first["event_id"], record_id=2)])
        detail = fixtures.read_json(summary["detail_file"])
        for name in events.DETAIL_SECTIONS:
            self.assertIsInstance(detail[name], list, name)
        for name in ("groups", "noise"):
            [item] = detail[name]
            self.assertIn(name[0], profile["id_letters"])
            self.assertRegex(item["id"], rf"^{name[0]}\d+$")


class TestQuoting(unittest.TestCase):
    def test_out_path_quoted_once(self):
        # A data directory whose name holds a typographic quote, which PowerShell also reads
        # as a single quote: inside a '...' literal it must be doubled.
        folder = tempfile.TemporaryDirectory(prefix="ush\u2019events-")
        self.addCleanup(folder.cleanup)
        data_dir = Path(folder.name).absolute()
        self.assertIn("\u2019", data_dir.name)
        fake = fixtures.FakePs(self)
        code, _ = fixtures.run_main(events, data_dir, fake, fixtures.FakeDumps())
        self.assertEqual(code, 0)
        self.assertEqual(fake.outside, [])
        [(job, script, out_path), *_] = [call for call in fake.scripts
                                         if call[0].startswith("A:")]
        self.assertIn("\u2019", out_path)
        quoted = "'" + out_path.replace("\u2019", "\u2019\u2019") + "'"
        pattern = r"WriteAllText\(\s*" + re.escape(quoted)
        self.assertEqual(len(re.findall(pattern, script)), 1, job)


if __name__ == "__main__":
    unittest.main()
